"""Offline release and failure-policy contracts. No engine, account or network."""

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from scripts.ops import delivery, upstream, versions
from scripts.ops import delivery_policy as policy
from scripts.ops import delivery_record as proof
from scripts.ops.core import Failure
from scripts.ops.registry import INDEX, platform_child

H = "a" * 64
G = "b" * 40
D = "sha256:" + H


@pytest.mark.parametrize("value", ["0.1.0", "1.20.0rc1", "10.0.0rc32", "99999999.2.0"])
def test_roundtrip(value):
    v = versions.version(value)
    assert versions.version(v["semver"], semver=True) == v
    assert v["proposed_git_tag"] == "v" + v["semver"]


@pytest.mark.parametrize(
    "value",
    [
        "0.0",
        "01.2.0",
        "v1.0.0",
        "1.0.0-rc.1",
        "1.2.3rc0",
        "1.2.3rc01",
        "1.2.3+local",
        "1.2.3.dev0",
        "1.2.3post1",
        "1.2.3\n",
        "１.2.3",
        "100000000.0.0",
        "-1.2.3",
        "",
    ],
)
def test_invalid(value):
    with pytest.raises(Failure):
        versions.version(value)


def test_projection():
    v = versions.check()
    assert versions.predecessor(v)["order"] < v["order"]
    assert versions.version("1.0.0rc9")["order"] < versions.version("1.0.0rc10")["order"]


@pytest.mark.parametrize("field", versions.FILES)
def test_drift(tmp_path, field):
    v = versions.check()
    for key in versions.FILES:
        path = tmp_path / key
        path.parent.mkdir(exist_ok=True)
        text = Path(key).read_text()
        if key == field:
            text = text.replace(v["python"], "12.34.56")
        path.write_text(text)
    with pytest.raises(Failure):
        versions.check(tmp_path)


def test_stale_preview():
    with pytest.raises(Failure):
        versions.preview("1.1.0", expected="invalid")
    with pytest.raises(Failure):
        versions.preview("0.0.0", expected=versions.check()["python"])


@pytest.fixture
def candidate():
    return dict(
        repo=policy.REPO,
        id=policy.RID,
        operation="a" * 32,
        intent="loopback",
        instance="sl46-" + "a" * 32,
        slot="a",
        platform="linux/amd64",
        source=dict(checkout=G, tree=G),
        version="0.1.0",
        config=H,
        evidence=H,
        targets={t: "sha256:" + str(i) * 64 for i, t in enumerate(policy.TARGETS)},
    )


@pytest.fixture
def server(candidate):
    return SimpleNamespace(name=candidate["instance"], owner=lambda: None)


@pytest.mark.parametrize(
    "key",
    "id repo instance operation intent slot platform source version "
    "config evidence targets".split(),
)
def test_no_writes_on_drift(candidate, server, key):
    permit = policy.Permit(candidate, server)
    with pytest.raises(Failure):
        permit.write(candidate | {key: "other"}, "native", D)
    assert not permit.done


@pytest.mark.parametrize(
    "status",
    [
        "expired",
        "revoked",
        "verified",
        "rejected",
        "blocked",
        "published_unverified",
        "planned",
        "rollback_pending",
    ],
)
def test_no_replay(candidate, server, status):
    permit = policy.Permit(candidate, server)
    permit.status = status
    with pytest.raises(Failure):
        permit.check(candidate)


@pytest.mark.parametrize(
    "key", ["repo", "intent", "targets", "instance", "id", "platform", "operation"]
)
def test_invalid_destination(candidate, server, key):
    with pytest.raises(Failure):
        policy.Permit(candidate | {key: {} if key == "targets" else "other"}, server)


def test_expiry_and_partial(candidate, server):
    permit = policy.Permit(candidate, server, clock=lambda: 5)
    server.deliver = lambda *args: ({"top": args[-1]}, "local", False)
    permit.write(candidate, "native", D)
    assert permit.status == "partial"
    with pytest.raises(Failure):
        permit.finish(candidate, permit.done)
    permit.clock = lambda: 1805
    with pytest.raises(Failure):
        permit.write(candidate, "hybrid", D)


@pytest.mark.parametrize("copies", [0, 1, 2])
def test_index(copies):
    obj = dict(
        mediaType=INDEX[0],
        schemaVersion=2,
        manifests=[dict(size=2, digest=D, platform=dict(os="linux", architecture="arm64"))]
        * copies,
    )
    if copies == 1:
        assert platform_child(obj, "linux/arm64")["digest"] == D
    else:
        with pytest.raises(Failure):
            platform_child(obj, "linux/arm64")


@pytest.mark.parametrize(
    "raw", [b'{"x":1,"x":2}', b"NaN", b"Infinity", b"0.5", b"[]" * proof.LIMIT]
)
def test_json(raw):
    with pytest.raises(ValueError):
        proof.parse(raw)


def test_unsafe_path(tmp_path):
    path = tmp_path / "- 测试.json"
    path.write_bytes(b"{}")
    indirect = tmp_path / "other"
    indirect.symlink_to(path)
    for p in [path, indirect, tmp_path]:
        with pytest.raises(ValueError):
            proof.verify(p, proof.digest(b"{}"))


def test_failed_recovery(tmp_path):
    state = dict(config=H, sets={k: {"permit": {"digest": k * 64}} for k in "ab"}, events=[])

    def exercise(slot, fault):
        if len(state["events"]) == 4:
            raise Failure(6, "no healthy service")
        return dict(code=6 if fault else 0)

    folder = tmp_path / "state"
    # Use a file writer scoped to the test, outside the repository in most CI environments.
    folder.mkdir()
    with pytest.MonkeyPatch.context() as patch:
        import json

        patch.setattr(delivery, "atomic", lambda p, data: p.write_text(json.dumps(data)))
        with pytest.raises(Failure):
            delivery.switches(folder, state, exercise)
    after = proof.read(folder / "state.json")
    assert (
        after["status"] == "rollback_failed"
        and after["active"] == "a" * 64
        and after["failure"] == 6
    )


@pytest.mark.parametrize(
    "change",
    [
        "none",
        "workflow",
        "branch",
        "pr",
        "old",
        "cancel",
        "skip",
        "missing",
        "duplicate",
        "attempt",
        "head",
        "tree",
        "mixed",
        "expired",
        "repo",
        "public",
        "fork",
        "mixed_visibility",
        "unexpected_private",
        "missing_private",
        "malformed",
        "wrong_id",
        "wrong_name",
        "unknown",
        "inconsistent",
    ],
)
def test_upstream(change):
    repo = dict(full_name=policy.REPO, id=int(policy.RID), private=True)
    now = datetime.now(UTC)
    run = dict(
        repository=repo,
        head_repository=repo,
        path=".github/workflows/ci.yml",
        name="CI",
        event="push",
        status="completed",
        head_branch="main",
        head_sha=G,
        conclusion="success",
        updated_at=now.isoformat(),
        run_attempt=1,
        id=1,
    )
    rows = [
        dict(
            name=k,
            run_id=1,
            run_attempt=1,
            head_sha=G,
            conclusion="success",
            steps=[dict(name=s, conclusion="success") for s in steps],
        )
        for k, steps in upstream.REQUIRED.items()
    ]
    source = dict(checkout=G, tree=G, run="1", attempt="1")
    ci = dict(**source, manifest=H, event="push", repo=policy.REPO, repository_id=policy.RID)
    receipt = dict(source=source | dict(schema=1), evidence=H, digest=H)
    public_cases = {
        "public": {},
        "fork": {"full_name": "other/fork", "id": 1},
        "mixed_visibility": {"private": True, "visibility": "private"},
        "malformed": {"private": 0},
        "wrong_id": {"id": 1},
        "wrong_name": {"full_name": "other/name"},
        "inconsistent": {"visibility": "private"},
        "missing_private": {},
    }
    if change in public_cases:
        repo.update(private=False, visibility="public")
        run["head_repository"] = repo | public_cases[change]
        if change == "missing_private":
            run["head_repository"].pop("private")
    if change == "public":
        result = upstream.admit(run, rows, G, G, ci, receipt, visibility="public")
        assert result["publication"] == "BLOCKED"
        return
    if change in public_cases or change in {"unknown", "unexpected_private"}:
        expected = "internal" if change == "unknown" else "public"
        with pytest.raises(Failure):
            upstream.admit(run, rows, G, G, ci, receipt, visibility=expected)
        return
    if change == "none":
        assert upstream.admit(run, rows, G, G, ci, receipt)["publication"] == "BLOCKED"
        return
    run.update(
        {
            "workflow": {"path": "other"},
            "branch": {"head_branch": "other"},
            "pr": {"event": "pull_request"},
            "cancel": {"conclusion": "cancelled"},
            "old": {"head_sha": "0" * 40},
            "attempt": {"run_attempt": 2},
            "expired": {"updated_at": "2020-01-01T00:00:00Z"},
        }.get(change, {})
    )
    if change == "head":
        rows[0]["head_sha"] = "0" * 40
    if change == "tree":
        ci["tree"] = "0" * 40
    if change == "mixed":
        receipt["evidence"] = "0" * 64
    if change == "skip":
        rows[0]["steps"][0]["conclusion"] = "skipped"
    if change == "missing":
        rows.pop()
    if change == "duplicate":
        rows.append(rows[0])
    if change == "repo":
        repo["private"] = False
    with pytest.raises(Failure):
        upstream.admit(run, rows, G, G, ci, receipt)


def test_delivery_workflow():
    raw = Path(".github/workflows/ci.yml").read_text()
    jobs = yaml.load(raw, Loader=yaml.BaseLoader)["jobs"]
    assert "packages: write" not in raw and "environment:" not in raw
    for name in ("docker-build", "verify", "quality"):
        job = jobs[name]
        for step in upstream.REQUIRED[job["name"]]:
            (matched,) = [s for s in job["steps"] if s.get("name") == step]
            assert "if" not in matched and "continue-on-error" not in matched
    assert (
        jobs["quality"]["steps"][-1]["env"]["DELIVERY"]
        == "${{ needs.verify.outputs.delivery }}"
    )


@pytest.mark.parametrize("fault", ["none", "lock", "inputs", "files", "dependencies"])
def test_shared_sources(fault):
    sets = {
        s: dict(
            rows={
                t: dict(inputs=s + str(t == "evaluation"), files=s, dependencies=t, lock=s)
                for t in policy.TARGETS
            }
        )
        for s in "ab"
    }
    if fault == "none":
        proof.check_inputs(sets)
        return
    other = "native" if fault == "dependencies" else "hybrid"
    sets["b"]["rows"]["hybrid"][fault] = sets["a"]["rows"][other][fault]
    with pytest.raises(ValueError):
        proof.check_inputs(sets)


@pytest.mark.parametrize("fault", ["blob", "config"])
def test_manifest_rehash(fault):
    from scripts.ops import transport

    row = dict(media=transport.MANIFEST, sizes=[12, 8], config=D, layers=[D], blob_bytes=8)
    manifest = dict(
        schemaVersion=2,
        mediaType=transport.MANIFEST,
        config=dict(mediaType=transport.OCI + "config.v1+json", size=12, digest=D),
        layers=[dict(mediaType=transport.OCI + "layer.v1.tar+gzip", size=8, digest=D)],
    )
    row["top"] = "sha256:" + proof.bound(manifest)
    proof.verify_manifest(row)
    if fault == "blob":
        row["layers"][0] = "sha256:" + "5" * 64
    else:
        row["config"] = "sha256:" + "6" * 64
    with pytest.raises(ValueError):
        proof.verify_manifest(row)


def test_frozen_preview_is_repeatable(monkeypatch):
    before = {f: Path(f).read_bytes() for f in versions.FILES}
    checks = []
    original = versions.execute

    def observe(args, **kw):
        checks.append(args[1])
        assert "--offline" in args
        assert ("--frozen" if args[1] == "version" else "--check") in args
        return original(args, **kw)

    monkeypatch.setattr(versions, "execute", observe)
    v = versions.check()
    a = versions.predecessor(v)["python"]
    one = versions.preview(a, expected=v["python"], rehearsal=True)
    assert one == versions.preview(a, expected=v["python"], rehearsal=True)
    assert checks == ["version", "lock"] * 2
    assert all(before[f] == Path(f).read_bytes() != one[f] for f in versions.FILES)


def test_first_pull_noise(monkeypatch):
    from scripts.ops import registry

    cid = "7" * 64
    server = registry.Registry("local")
    removed = []

    def fake(*args, **kwargs):
        if args[0] == "run":
            Path(args[args.index("--cidfile") + 1]).write_text(cid)
            return "Downloading a cold image\n" + cid
        if args[0] == "port":
            return "127.0.0.1:32123"
        if args[0] == "inspect":
            return cid + " " + server.name
        if args[0] == "ps":
            return "" if removed else cid
        assert args == ("rm", "-fv", cid)
        removed.append(cid)

    monkeypatch.setattr(registry, "docker", fake)
    monkeypatch.setattr(server, "read", lambda _: None)
    with server.serving():
        assert server.cid == cid and server.port == 32123
    assert removed == [cid]
