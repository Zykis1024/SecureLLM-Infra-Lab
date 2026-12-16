"""Hermetic tests for target boundaries, provenance and experiment accounting."""

import json
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

from evaluation import source
from scripts.docker import batch, benchmark, images, native, parity

REV = "a" * 40


@pytest.mark.parametrize("target", images.TARGETS)
def test_boundaries(target):
    files = images.inputs(target)
    assert set(images.CONFIG + images.INPUTS) <= files.keys()
    assert not any(f.startswith((".git/", ".venv/", "tests/", "experiments/")) for f in files)
    assert ("evaluation/runner.py" in files) == (target == "evaluation")
    assert (set(images.DATA) <= files.keys()) == (target == "evaluation")
    assert images.tag(target) != images.tag(target, REV)
    assert images.tag(target, REV).endswith(REV[:12])


@pytest.mark.parametrize(
    "target,revision",
    [
        ("prod", REV),
        ("native", "0" * 40),
        ("native", "xx"),
        ("hybrid", "A" * 40),
        ("evaluation", "a" * 41),
    ],
)
def test_invalid_reference(target, revision):
    with pytest.raises(RuntimeError):
        images.tag(target, revision)


@pytest.mark.parametrize("missing", [*images.CONFIG, *images.DATA])
def test_missing_material(tmp_path, monkeypatch, missing):
    files = images.inputs("evaluation")
    monkeypatch.chdir(tmp_path)
    for name in files:
        if name != missing:
            p = Path(name)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.touch()
    with pytest.raises(RuntimeError):
        images.inputs("evaluation")
    if missing in images.DATA:
        assert "app/main.py" in images.inputs()


def test_indirect_input(tmp_path, monkeypatch):
    files = images.inputs()
    monkeypatch.chdir(tmp_path)
    for name in files:
        p = Path(name)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.touch()
    Path("app/indirect.py").symlink_to("main.py")
    with pytest.raises(RuntimeError):
        images.inputs()


@pytest.fixture
def batch_build(monkeypatch):
    monkeypatch.setattr(images, "git", Mock(side_effect=["", REV, "9999"]))
    return images.Build(native.Local("desktop-linux", "evaluation"))


def test_image_metadata_without_git(batch_build, tmp_path, monkeypatch):
    monkeypatch.setattr(subprocess, "check_output", Mock(side_effect=AssertionError))
    record = tmp_path / "record"
    record.write_bytes(batch_build.extra["build-source.json"])
    data = source.image_source(record)
    assert data["git_commit"] == REV and data["git_worktree_dirty"] is False
    assert data["build_inputs_sha256"] == batch_build.digest


@pytest.mark.parametrize(
    "key,value",
    [
        ("clean", False),
        ("revision", "0" * 40),
        ("revision", "bad"),
        ("inputs_sha256", "0" * 64),
        ("schema", 2),
        ("lock_sha256", "b" * 64),
    ],
)
def test_reject_bad_source(batch_build, tmp_path, key, value):
    record = tmp_path / "record"
    with pytest.raises(FileNotFoundError):
        source.image_source(record)
    raw = json.loads(batch_build.extra["build-source.json"])
    raw[key] = value
    record.write_text(json.dumps(raw))
    with pytest.raises(ValueError):
        source.image_source(record)


def test_dirty_source(monkeypatch):
    monkeypatch.setattr(images, "git", lambda *a: " M app/main.py")
    with pytest.raises(RuntimeError, match="clean"):
        images.Build(native.Local("desktop-linux"))


def test_source_drift(batch_build, tmp_path, monkeypatch):
    monkeypatch.setattr(subprocess, "check_output", lambda *args, **kwargs: b"changed")
    with pytest.raises(RuntimeError, match="drift"):
        batch_build.stage(tmp_path)


def test_variant_conflict():
    lab = native.Local("desktop-linux", "hybrid")
    lab.docker = Mock(
        side_effect=[
            "exists",
            json.dumps({images.OWNER: images.SOURCE, images.VARIANT: "native"}),
        ]
    )
    with pytest.raises(RuntimeError, match="conflict"):
        lab.protect("example")


def test_comparison_levels():
    first = {"image_id": "a", "layers": ["x"], "behavior": "ok"}
    assert benchmark.compare(first, {**first, "image_id": "b"}) == {
        "image_id": False,
        "layers": True,
        "behavior": True,
    }
    assert not benchmark.compare(first, {**first, "layers": ["y"]})["layers"]


def test_incomplete_parity():
    a = {"x": {"http": 200}}
    assert parity.compare(a, {})["matches"] == 0
    with pytest.raises(AssertionError):
        parity.compare({}, {})


def test_batch_failure_code():
    lab = native.Local("desktop-linux", "evaluation")
    lab.docker = Mock(side_effect=["cid", "", "5", "false 0"])
    with pytest.raises(SystemExit) as failure:
        batch.job(lab, "iid", "validate", "validate")
    assert failure.value.code == 5
    assert "--network=none" in lab.docker.call_args_list[0].args


def test_wrong_batch_conditions(monkeypatch):
    meta, rows = batch.read(batch.HISTORY / "native")
    changed = {**meta, "conditions": {**meta["conditions"], "timeout_seconds": 99}}
    monkeypatch.setattr(batch, "read", Mock(side_effect=[(changed, rows), (meta, rows)]))
    with pytest.raises(AssertionError):
        batch.compare(batch.HISTORY / "native", "native", REV)


def test_build_ref_collision(batch_build):
    batch_build.lab.docker = Mock(return_value="other")
    with pytest.raises(RuntimeError, match="conflict"), batch_build.temporary():
        pytest.fail("must not overwrite a collision")
    assert batch_build.lab.docker.call_count == 1


def test_build_trace(batch_build, tmp_path):
    lab = batch_build.lab

    def fake(*args, **kwargs):
        if args[0] == "image":
            labels = dict(
                s.split("=", 1) for i, s in enumerate(cmd) if i and cmd[i - 1] == "--label"
            )
            return json.dumps([{"Id": "local", "Size": 100, "Config": {"Labels": labels}}])
        cmd.extend(args)
        return "#7 [builder 1/1] RUN uv sync --locked\n#7 CACHED"

    cmd = []
    lab.docker = fake
    result = batch_build.make(tmp_path, "trial", "warm")
    assert result["cached_steps"] == 1 and result["uv_step"] == "cached"
    assert (
        "--output=type=docker,rewrite-timestamp=true" in cmd
        and "--provenance=false" in cmd
        and "--push" not in cmd
        and "linux/arm64" in cmd
    )


def test_cli_rejects_bad_target(tmp_path):
    entry = Path(__file__).resolve().parents[1] / "scripts/docker/build-images.sh"
    p = subprocess.run(["/bin/bash", entry, "wrong"], cwd=tmp_path, capture_output=True)
    assert p.returncode == 2 and not p.stdout
