"""Offline checks for runtime profiles. No Docker daemon or network required."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from scripts.docker import batch, hardening, inventory, runtime
from scripts.docker import runtime_inspection as ri
from scripts.docker import runtime_policy as policy
from scripts.docker.images import TARGETS, inputs, sha
from scripts.docker.parity import identities


@pytest.mark.parametrize(
    "old,new",
    [
        ("schema_version: 1", "schema_version: 2"),
        ("schema_version: 1", "schema_version: true"),
        ("schema_version: 1", "schema_version: 1\nschema_version: 1"),
        ("schema_version: 1", "extra: hidden-value\nschema_version: 1"),
        ("65532:65532", "0:0"),
        ("65532:65532", "65532:0"),
        ("cpu_millis: 1000", "cpu_millis: 0"),
        ("cpu_millis: 1000", 'cpu_millis: "1000"'),
        ("cpu_millis: 1000", "cpu_millis: 1000.5"),
        ("memory_mib: 1024", "memory_mib: 1g"),
        ("memory_mib: 1024", "memory_mib: 4096"),
        ("init: false", "init: true"),
        ("baseline:", "baseline: &base"),
        ("cap_drop: []", "cap_drop: [ALL]"),
        ("cap_drop: [ALL]", "cap_drop: []"),
        ("cap_drop: [ALL]", "cap_drop: [ALL, ALL]"),
        ("cap_drop: [ALL]", "cap_drop: [invalid]"),
        ("read_only: true", "read_only: false"),
        ("no_new_privileges: true", "no_new_privileges: false"),
        ("pids_limit: 128", "pids_limit: -1"),
        ("pids_limit: 128", "pids_limit: null"),
        ("pids_limit: null", "pids_limit: 128"),
        ("stop_seconds: 15", "stop_seconds: 0"),
        ("stop_seconds: 10", "stop_seconds: 60"),
        ("network: none", "network: bridge"),
        ("network: bridge", "network: host"),
        ("127.0.0.1::8000", "0.0.0.0::8000"),
        ("port: null", "port: 8000"),
        ("configuration: offline", "configuration: synthetic-env"),
        ("hardened_output: /results", "hardened_output: /app"),
        ("/tmp:rw", "/app:rw"),
        ("size=64m", "size=0"),
        ("evaluation:", "other:"),
        ("hardened:", "broken: ["),
        ("  stop_seconds: 15", "  stop_seconds: 15\n  stop_seconds: 20"),
    ],
)
def test_reject_profile(tmp_path, old, new):
    doc = policy.POLICY.read_text()
    assert old in doc
    f = tmp_path / "policy"
    f.write_text(doc.replace(old, new, 1))
    with pytest.raises(ValueError, match="invalid runtime policy") as exc:
        policy.load(f)
    assert "hidden-value" not in str(exc.value)


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("profile", ["baseline", "hardened"])
def test_command_contract(target, profile):
    model, digest = policy.load()
    assert digest == sha(policy.POLICY.read_bytes())
    assert str(policy.POLICY) not in inputs(target)
    args = model.options(target, profile)
    assert "--privileged" not in args and "--pull=never" in args
    assert args[args.index("--cpus") + 1] == "1.0"
    assert args[args.index("--memory") + 1] == "1024m"
    assert ("-p" in args) == (target != "evaluation")
    assert ("127.0.0.1::8000" in args) == (target != "evaluation")
    assert args[args.index("--network") + 1] == ("none" if target == "evaluation" else "bridge")
    for flag in (
        "--read-only",
        "--user",
        "--cap-drop=ALL",
        "--pids-limit",
        "--tmpfs",
        "--security-opt=no-new-privileges=true",
    ):
        assert (flag in args) == (profile == "hardened")
    isolated = model.options(target, profile, publish=False)
    assert "none" in isolated and "-p" not in isolated


@pytest.mark.parametrize("target,profile", [("demo", "baseline"), ("native", "default")])
def test_selection(target, profile):
    with pytest.raises(RuntimeError):
        policy.load()[0].options(target, profile)


@pytest.fixture
def run(tmp_path):
    lab = hardening.Run("desktop-linux", "evaluation", "hardened")
    lab.out = tmp_path
    lab.stage = tmp_path / "staging"
    lab.stage.mkdir()
    lab.image = "example"
    lab.docker = Mock()
    return lab


def test_output_once(run):
    paths, args = run.storage("first", ("--output", "/tmp/report"), True, False)
    assert args == ("--output", "/results/report")
    assert Path(paths["/results"]) == run.stage / "first"
    with pytest.raises(FileExistsError):
        run.storage("first", args, True, False)
    with pytest.raises(RuntimeError):
        run.storage("../elsewhere", args, True, False)


def test_restore_sources(run):
    for n in ["first", "second"]:
        (run.out / n).mkdir()
    paths, args = run.storage("reproduce", ("/tmp/first", "/tmp/second"), False, True)
    assert args == ("/first", "/second") and set(paths) == set(args)


def test_restore_indirect(run):
    (run.out / "first").symlink_to(run.stage)
    with pytest.raises(RuntimeError):
        run.storage("reproduce", (), False, True)


def test_profile_env(run):
    run.target = "native"
    keys = identities()
    run.docker.return_value = "a" * 64
    runtime.create(run, run.image, keys.settings())
    cmd = run.docker.call_args.args
    keys.check_private(str(cmd))
    assert run.label in cmd and "--read-only" in cmd


def test_not_owned(run):
    run.docker.return_value = ""
    with pytest.raises(RuntimeError, match="outside run"):
        run.verify("other")
    assert run.docker.call_count == 1


def test_batch_missing_export(run, monkeypatch):
    monkeypatch.setattr(batch, "observe", lambda lab, cid: None)
    run.verify = Mock()
    run.docker.side_effect = ["cid", "", "0", "false 1"]
    with pytest.raises(AssertionError):
        batch.job(run, run.image, "first", "run", export=True)
    assert not (run.out / "first").exists()


def test_manifest_not_accepted_on_failed_export(run):
    rows = hardening.read(hardening.HISTORY / "evaluation-comparison.json")
    run.save("evaluation-comparison", rows)
    with pytest.raises(RuntimeError, match="export file set"):
        run.verify_results()


@pytest.mark.parametrize(
    "field,bad",
    [
        ("Image", "different"),
        ("Config.User", "other"),
        ("HostConfig.Privileged", True),
        ("HostConfig.ReadonlyRootfs", False),
        ("HostConfig.PidsLimit", None),
        ("HostConfig.NetworkMode", "other"),
        ("HostConfig.CapDrop", []),
        ("HostConfig.SecurityOpt", []),
        ("HostConfig.Memory", "1073741824"),
        ("HostConfig.NanoCpus", False),
        ("mounts", [["unexpected", "bind", True]]),
        ("ports", ["unexpected"]),
        ("healthcheck", 0),
        ("sources_match", False),
    ],
)
def test_mismatch_redacted(run, field, bad):
    want = ri.expected(run.policy, run.target, run.profile, run.image, (), [])
    got = {**want, field: bad, "Env": "hidden-value"}
    rows = ri.checks(want, got)
    assert [x["check_id"] for x in rows if x["status"] == "FAIL"] == [field]
    assert "hidden-value" not in json.dumps(rows)
    assert ".Env" not in ri.FORMAT


def test_missing_field():
    with pytest.raises(RuntimeError):
        ri.normalize({}, {})
    assert ri.checks({"field": None}, {})[0]["status"] == "FAIL"


def test_mount_and_port_normalization():
    raw = dict.fromkeys(ri.FIELDS)
    raw["Mounts"] = [dict(Type="bind", Destination="/results", Source="/local", RW=True)]
    raw["HostConfig.PortBindings"] = {"8000/tcp": [dict(HostIp="127.0.0.1", HostPort="")]}
    parsed = ri.normalize(raw, {"/results": "/local"})
    assert parsed["ports"] == ["127.0.0.1::8000"]
    assert parsed["mounts"] == [["/results", "bind", True]]
    assert parsed["sources_match"] and not ri.normalize(raw, {})["sources_match"]


def test_cleanup_on_exception(run):
    run.owned = Mock(side_effect=[[], ["test-id"], []])
    with pytest.raises(SystemExit) as exc, run.resources():
        raise SystemExit(13)
    assert exc.value.code == 13
    run.docker.assert_called_once_with("container", "rm", "-f", "test-id")


def test_cleanup_collision(run):
    run.owned = Mock(return_value=["other-id"])
    with pytest.raises(RuntimeError, match="collision"), run.resources():
        pytest.fail("collision")
    run.docker.assert_not_called()


def test_compare_rejects_drift(run, monkeypatch):
    other = Mock(image=run.image, policy_digest=run.policy_digest)
    monkeypatch.setattr(hardening, "stable", Mock(side_effect=[[1, 2], [1, 3]]))
    with pytest.raises(RuntimeError, match="parity"):
        hardening.compare_profiles(run, other)
    other.save.assert_not_called()


def test_stats():
    assert hardening.summary([9, 1, 3]) == dict(count=3, minimum=1, median=3, maximum=9)


def test_inventory_sorted():
    line = "installed\tz\t1\tarm64\n"
    rows = inventory.installed(line * 2 + "installed\ta\t2\tall\nconfig-files\tb\t3\tall")
    assert [r["name"] for r in rows] == ["a", "z"]


@pytest.mark.parametrize(
    "text", ["", "broken", "installed\ta\t\tall", "installed\ta\t1\tall\ninstalled\ta\t2\tall"]
)
def test_reject_incomplete_inventory(text):
    with pytest.raises((RuntimeError, ValueError)):
        inventory.installed(text)


def test_cyclonedx():
    record = dict(
        target="native",
        python={"anyio": "4"},
        python_version="3.12",
        debian=[dict(name="base", version="1", architecture="arm64")],
        image_source_commit="d" * 40,
        image_id="sha256:" + "e" * 64,
        image_reference="demo",
        recorded_at="2026-12-12T00:00:00Z",
    )
    data = inventory.bom(record)
    assert data["bomFormat"] == "CycloneDX" and data["specVersion"] == "1.6"
    assert data["metadata"]["component"]["version"] == record["image_id"]
    assert len(data["components"]) == 4
    record["debian"] *= 2
    with pytest.raises(RuntimeError):
        inventory.bom(record)
