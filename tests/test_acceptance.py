"""Offline joint verification and the actual Actions shell gate."""

import json
import subprocess
from pathlib import Path

import pytest
import yaml

from scripts.ops import acceptance as a


def pair():
    report = json.loads(Path("experiments/phase-4.6/linux.json").read_bytes())
    ci = report["source"].copy()
    ci["manifest"] = report["evidence"]
    images = dict(
        host=report["tools"] | dict(platform=report["platform"]),
        sources={p: a.digest(Path(p).read_bytes()) for p in a.SOURCES},
        rows=[{}, {}, {}],
    )
    # Use current checkout inputs, independent of future application changes.
    report["config"] = a.dr.bound(images["sources"])
    current = report["sets"]["b"]
    current["candidate"]["version"] = a.versions.check()["python"]
    for target in a.TARGETS:
        item = current["rows"][target]
        item.update(
            inputs=a.dr.bound(a.inputs(target)), lock=a.digest(Path("uv.lock").read_bytes())
        )
        images["rows"].append(
            dict(
                target=target,
                round=2,
                source_commit=ci["checkout"],
                inputs=item["inputs"],
                lock=item["lock"],
                dependencies_sha256=item["dependencies"],
                files_sha256=item["files"],
            )
        )
    return ci, images, report


def test_independent_builds():
    result = a.correlate(*pair())
    assert list(result["targets"]) == list(a.TARGETS)
    assert len(set(result["targets"].values())) == 3


@pytest.mark.parametrize("field", "run attempt checkout tree manifest".split())
def test_wrong_source(field):
    ci, images, report = pair()
    ci[field] = "invalid"
    with pytest.raises(ValueError, match="Run mismatch"):
        a.correlate(ci, images, report)


@pytest.mark.parametrize("target", a.TARGETS)
@pytest.mark.parametrize(
    "field", "target round source_commit inputs lock dependencies_sha256 files_sha256".split()
)
def test_wrong_row(target, field):
    ci, images, report = pair()
    images["rows"][3 + a.TARGETS.index(target)][field] = "invalid"
    with pytest.raises(ValueError, match=target):
        a.correlate(ci, images, report)


@pytest.mark.parametrize("field", "config platform sdk version extra missing".split())
def test_wrong_contract(field):
    ci, images, report = pair()
    if field == "version":
        report["sets"]["b"]["candidate"]["version"] = "invalid"
    elif field == "sdk":
        report["tools"][field] = "invalid"
    elif field == "missing":
        images["rows"].pop()
    elif field == "extra":
        images["rows"].append({})
    else:
        report[field] = "invalid"
    with pytest.raises(ValueError):
        a.correlate(ci, images, report)


def test_history():
    assert a.history()["historical"] == [f"4.{k}" for k in range(1, 7)]


def test_one_bounded_archive(tmp_path):
    root = tmp_path.resolve()
    with pytest.raises(ValueError):
        a.download(root)
    (root / "a").write_bytes(b"x" * 9)
    source = a.download(root)
    with pytest.raises(ValueError):
        a.snapshot(source, root / "b", 8)
    dest = a.snapshot(source, root / "b", 9)
    source.write_bytes(b"changed")
    assert dest.read_bytes() == b"x" * 9
    with pytest.raises(ValueError):
        a.download(root)


@pytest.mark.parametrize(
    "change",
    [
        "valid",
        "absent",
        "GITHUB_RUN_ID",
        "GITHUB_RUN_ATTEMPT",
        "GITHUB_SHA",
        "MANIFEST",
        "DELIVERY",
    ],
)
def test_real_gate(change):
    jobs = yaml.safe_load(Path(".github/workflows/ci.yml").read_text())["jobs"]
    assert (
        jobs["verify"]["outputs"]["acceptance"] == "${{ steps.acceptance.outputs.acceptance }}"
    )
    (step,) = [s for s in jobs["quality"]["steps"] if "ACCEPTANCE" in s.get("env", {})]
    assert step["env"]["ACCEPTANCE"] == "${{ needs.verify.outputs.acceptance }}"
    env = dict(
        GITHUB_RUN_ID="12",
        GITHUB_RUN_ATTEMPT="3",
        GITHUB_SHA="c" * 40,
        MANIFEST="d" * 64,
        DELIVERY="e" * 64,
    )
    env["ACCEPTANCE"] = ".".join(env.values())
    if change == "absent":
        env["ACCEPTANCE"] = ""
    elif change != "valid":
        env[change] = "f" * len(env[change])
    result = subprocess.run(["/bin/bash", "-ec", step["run"]], env=env, timeout=5)
    assert (result.returncode == 0) == (change == "valid")
