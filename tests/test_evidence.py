"""Offline tests exercise the actual gate and data-only bundle reader."""

import json
import re
import zipfile

import pytest

from scripts.ops import cache_ci as c
from scripts.ops import evidence as e
from scripts.ops.core import Failure
from tests.test_image_ci import HASH, decide, records, workflow

ENV = dict(
    GITHUB_REPOSITORY=c.REPO,
    GITHUB_REPOSITORY_ID="1493451478",
    GITHUB_REF="refs/pull/21/merge",
    HEAD_REPO=c.REPO,
    GITHUB_HEAD_REF=c.PR_BRANCH,
    GITHUB_BASE_REF="main",
    GITHUB_EVENT_NAME="pull_request",
)


@pytest.mark.parametrize("key", list(ENV))
def test_scope(key):
    assert c.scope(ENV) == "trial-21" and c.scope(ENV | {key: "other"}) == "off"
    assert c.scope(ENV | dict(GITHUB_REF="refs/heads/main", GITHUB_EVENT_NAME="push")) == "main"


@pytest.mark.parametrize("key", ["uv.lock", "pyproject.toml", "Dockerfile", ".dockerignore"])
def test_inputs(key):
    inputs = dict.fromkeys(["uv.lock", "pyproject.toml", "Dockerfile", ".dockerignore"], HASH)
    base = c.keys("main", ["amd64"], inputs)
    assert c.keys("main", ["amd64"], inputs | {key: "different"})["layer"] != base["layer"]
    for zone, version in [("trial-1", "amd64"), ("main", "arm64")]:
        other = c.keys(zone, [version], inputs)
        assert all(base[k] != other[k] for k in base)
    with pytest.raises(Failure):
        c.keys("main", [], inputs | {key: ""})


@pytest.mark.parametrize("flag", ["false", "", "true", "unknown"])
def test_restore_match(flag, monkeypatch):
    monkeypatch.setenv("LAYER_HIT", flag)
    monkeypatch.setenv("LAYER_MATCH", "unexpected")
    if flag in ("", "false"):
        assert not c.hit("layer")
    else:
        with pytest.raises(Failure):
            c.hit("layer")


def test_observation(tmp_path):
    assert set(c.selected()) == set(c.WHEELS)
    prefix = "#1 [native-builder 1/1] RUN --mount=type=cache uv sync --locked --no-dev"
    assert c.imported_native("importing cache manifest\n" + prefix + "\n#1 CACHED")
    assert not c.imported_native(prefix + "\n#1 CACHED")
    assert not c.imported_native("importing cache manifest\n" + prefix + "\n#2 CACHED")
    (tmp_path / "foreign").write_text("x")
    with pytest.raises(Failure):
        c.layer_size(tmp_path)


def test_export_boundary(tmp_path):
    src, dst = tmp_path / "raw", tmp_path / "published"
    blobs = src / "blobs/sha256"
    blobs.mkdir(parents=True)
    for name in ("index.json", "oci-layout"):
        (src / name).write_bytes(b"{}")
    (src / "cache.lock").touch()
    (src / "ingest-locks").mkdir()
    (src / "ingest-locks" / HASH).touch()
    (blobs / c.sha(b"layer")).write_bytes(b"layer")
    assert c.publish_layers(src, dst) == 9
    assert {path.name for path in dst.iterdir()} == {"index.json", "oci-layout", "blobs"}
    (dst / "blobs/sha256" / c.sha(b"layer")).write_bytes(b"changed")
    with pytest.raises(Failure):
        c.layer_size(dst)


def test_workflow_contract():
    jobs = workflow()["jobs"]
    assert jobs["verify"]["needs"] == "docker-build"
    for job in ("docker-build", "verify"):
        for step in jobs[job]["steps"]:
            if "uses" in step:
                assert re.fullmatch("actions/[a-z/-]+@[a-f0-9]{40}", step["uses"])
    upload = next(s for s in jobs["docker-build"]["steps"] if s.get("id") == "upload")
    assert upload["with"]["path"] == "${{ runner.temp }}/sl45/bundle"
    assert upload["with"]["if-no-files-found"] == "error"
    assert upload["with"]["include-hidden-files"] == upload["with"]["overwrite"] == "false"
    download = next(
        s for s in jobs["verify"]["steps"] if "download-artifact" in s.get("uses", "")
    )
    assert download["with"]["skip-decompress"] == "true"
    assert download["with"]["digest-mismatch"] == "error"
    assert download["with"]["artifact-ids"] == "${{ needs.docker-build.outputs.artifact }}"


@pytest.mark.parametrize(
    "key",
    (
        "artifact manifest archive repo repository_id event workflow attempt run "
        "tree checkout role schema name lock python_digest python_record evidence "
        "images config"
    ).split(),
)
def test_final_binding(tmp_path, key):
    assert decide(tmp_path, *records(), alter={key: "wrong"}) != 0


@pytest.mark.parametrize("state", ["missing", "invalid", "skipped", "cancelled", "failure"])
def test_final_verify_state(tmp_path, state):
    assert decide(tmp_path, *records(), job="verify", state=state) != 0


@pytest.fixture
def sample():
    d = json.loads((e.OLD / "linux.json").read_bytes())["integration"]["details"]
    i = {k: d["identity"][k] for k in e.FIELDS}
    py = dict(**i, role="python", schema=1, digest=HASH, reports={})
    for role in e.ROLES:
        enhanced = role == "enhanced"
        count = 118 if enhanced else 100
        counts = dict(
            collected=count,
            passed=count,
            failed=0,
            skipped=0,
            errors=0,
            xfailed=0,
            xpassed=0,
            deselected=0,
            complete=True,
            first_failure=None,
            deficient_files=[],
            default_digest=HASH,
            suite_digest=HASH,
            nemo_passed=18 if enhanced else 0,
            files=5,
        )
        paired = dict(
            historical_match=True,
            sdk="0.25.0",
            modes=dict(
                native=dict(samples=60, calls=55, sdk_events=0),
                hybrid=dict(samples=60, calls=50, sdk_events=100),
            ),
        )
        py["reports"][role] = dict(
            **i,
            role=role,
            digest=HASH,
            lock=d["rows"][0]["lock"],
            ms=10,
            counts=counts,
            checks=dict.fromkeys(e.PLANS[role].split(), 2),
            python="3.12.15",
            uv="0.13.1",
            paired=paired if enhanced else None,
        )
    i.update(event="push", repo=c.REPO, repository_id="1493451478", workflow="CI")
    cache = dict(
        zone="off",
        uv=None,
        buildkit=None,
        setup_ms=3,
        save="disabled",
        wheel="sl45-v1-off-wheel-" + HASH,
        layer="sl45-v1-off-native-" + HASH,
    )
    projects = d["projects"]
    return i, dict(
        images={k: d[k] for k in ("rows", "host", "sources", "config", "bases")},
        python=py,
        cache=cache,
        evaluation=projects.pop("volume"),
        integration=projects,
        timings=dict(integration_ms=10),
    )


def test_roundtrip(sample, tmp_path):
    i, docs = sample
    src = tmp_path / "测试 input.json"
    src.write_bytes(e.encode(dict(identity=i, documents=docs)))
    dest = tmp_path / "data"
    report = e.pack(src, dest)
    archive = tmp_path / "case.zip"
    with zipfile.ZipFile(archive, "w") as z:
        for p in dest.iterdir():
            z.write(p, p.name)
    assert report == e.verify(
        archive, report["manifest"], archive=e.digest(archive.read_bytes())
    )
    with pytest.raises(ValueError):
        e.verify(archive, report["manifest"], archive=HASH)
    with pytest.raises(ValueError):
        e.verify(archive, HASH)


@pytest.mark.parametrize("error", ["missing", "extra", "link", "altered", "directory"])
def test_directory_failure(sample, tmp_path, error):
    dest = tmp_path / "bundle"
    report = e.write_bundle(*sample, dest)
    p = dest / "summary.md"
    if error == "extra":
        (dest / "hidden").touch()
    elif error == "altered":
        p.write_text("edited")
    else:
        p.unlink()
        if error == "link":
            p.symlink_to(dest / "images.json")
        if error == "directory":
            p.mkdir()
    with pytest.raises(ValueError):
        e.verify(dest, report["manifest"])


@pytest.mark.parametrize(
    "wrong", ["../summary.md", "/summary.md", "folder\\summary.md", "SUMMARY.MD", "other"]
)
def test_archive_names(sample, tmp_path, wrong):
    data = e.build(*sample)
    data[wrong] = data.pop("summary.md")
    with zipfile.ZipFile(tmp_path / "a.zip", "w") as z:
        for k, v in data.items():
            z.writestr(k, v)
    with pytest.raises(ValueError):
        e.files(tmp_path / "a.zip")


@pytest.mark.parametrize(
    "path,value",
    [
        ("images.rows.2.round", 2),
        ("images.rows.0.cleaned", False),
        ("images.host.extra", "PRIVATE_MARKER"),
        ("integration.native.images.gateway-native", "wrong"),
        ("integration.dual.requests.0.matches", 0),
        ("integration.hybrid.requests.0.audit_groups", 0),
        ("evaluation.reproduced", False),
        ("evaluation.jobs.0.oom_killed", True),
        ("python.reports.default.counts.skipped", False),
        ("python.reports.enhanced.counts.nemo_passed", 0),
        ("python.reports.fast.tree", "a" * 40),
        ("cache.zone", "unknown"),
        ("cache.save", "saved"),
        ("timings.integration_ms", -1),
    ],
)
def test_semantic_rejection(sample, path, value):
    i, docs = sample
    parent = docs
    for k in path.split(".")[:-1]:
        parent = parent[int(k)] if k.isdigit() else parent[k]
    parent[path.split(".")[-1]] = value
    with pytest.raises((ValueError, AssertionError)):
        e.build(i, docs)


@pytest.mark.parametrize("raw", ['{"a":1,"a":2}', "NaN", "-1", "Infinity"])
def test_parse(raw):
    with pytest.raises(ValueError):
        e.parse(raw)
