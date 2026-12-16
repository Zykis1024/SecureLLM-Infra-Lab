"""Exercise the actual workflow decision and the CLI evidence contracts offline."""

import json
import os
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

from scripts.ops import __main__ as cli
from scripts.ops import ci_checks, ci_report, ci_suite, core, sdk_evidence, tasks

SHA = "a" * 40
TREE = "b" * 40
DIGEST = "c" * 64


def workflow():
    return yaml.load(
        Path(".github/workflows/platform-compatibility.yml").read_text(), Loader=yaml.BaseLoader
    )


def jobs():
    return {
        role: {
            "result": "success",
            "outputs": {
                "receipt": json.dumps(
                    dict(
                        role=role,
                        tree=TREE,
                        checkout=SHA,
                        digest=DIGEST,
                        run="101",
                        attempt="2",
                    )
                )
            },
        }
        for role in ci_report.ROLES
    }


def decide(needs, folder):
    job = workflow()["jobs"]["gate"]
    assert set(job["needs"]) == set(ci_report.ROLES)
    assert job["if"] == "${{ always() }}"
    (step,) = job["steps"]
    assert step["env"] == {"RESULTS": "${{ toJSON(needs) }}"}
    summary = folder / "summary"
    # No inherited credentials or environment, only the inputs used by the real gate.
    result = subprocess.run(
        ["/bin/bash", "-eo", "pipefail", "-c", step["run"]],
        cwd=folder,
        capture_output=True,
        text=True,
        timeout=10,
        env=dict(
            PATH=os.environ["PATH"],
            RESULTS=json.dumps(needs),
            GITHUB_SHA=SHA,
            GITHUB_RUN_ID="101",
            GITHUB_RUN_ATTEMPT="2",
            GITHUB_STEP_SUMMARY=str(summary),
            GITHUB_OUTPUT=str(folder / "out"),
        ),
    )
    assert summary.is_file()
    assert ("PASS:" in summary.read_text()) == (result.returncode == 0)
    return result.returncode


def test_success(tmp_path):
    assert decide(jobs(), tmp_path) == 0
    record = json.loads((tmp_path / "out").read_text().removeprefix("receipt="))
    assert record == dict(
        schema=1,
        reports={k: json.loads(v["outputs"]["receipt"]) for k, v in jobs().items()},
        role="python",
        run="101",
        attempt="2",
        checkout=SHA,
        tree=json.loads(jobs()["fast"]["outputs"]["receipt"])["tree"],
        digest=DIGEST,
    )


@pytest.mark.parametrize("role", ci_report.ROLES)
@pytest.mark.parametrize(
    "status", ["failure", "skipped", "cancelled", "timed_out", "unknown", None]
)
def test_incomplete(tmp_path, role, status):
    data = jobs()
    data[role]["result"] = status
    assert decide(data, tmp_path) != 0


@pytest.mark.parametrize("key", ["role", "checkout", "tree", "digest", "run", "attempt"])
def test_stale_receipt(tmp_path, key):
    data = jobs()
    outputs = data["enhanced"]["outputs"]
    receipt = json.loads(outputs["receipt"])
    receipt[key] = "d" * len(receipt[key])
    outputs["receipt"] = json.dumps(receipt)
    assert decide(data, tmp_path) != 0


@pytest.mark.parametrize("missing", ["job", "output", "empty", "broken", "unexpected"])
def test_evidence_gaps(tmp_path, missing):
    data = jobs()
    if missing == "job":
        del data["fast"]
    elif missing == "output":
        del data["default"]["outputs"]
    elif missing == "unexpected":
        data["other"] = data["fast"]
    else:
        data["fast"]["outputs"]["receipt"] = "" if missing == "empty" else "{"
    assert decide(data, tmp_path) != 0


def test_ci_plans():
    assert set(tasks.CI_PLANS["ci-fast"]).isdisjoint(
        {"doctor-python", "paired", "suite-enhanced"}
    )
    assert not set(tasks.CI_PLANS["ci-full"]) & tasks.IMAGES
    assert set(tasks.CI_PLANS["ci-full"]) == set().union(
        *(tasks.CI_PLANS["ci-" + name] for name in ci_report.ROLES)
    )
    assert set(tasks.QUALITY) <= set(tasks.FAST)
    assert tasks.EVALUATION == ["dataset", "reproduce", "paired"]
    assert tasks.CI_PLANS["ci-enhanced"][-3:] == tasks.EVALUATION


def test_report_validation():
    row = dict(
        complete=True,
        passed=10,
        collected=10,
        default_digest=DIGEST,
        failed=0,
        errors=0,
        skipped=0,
        deselected=0,
        xpassed=0,
        xfailed=0,
    )
    data = dict(
        operation="ci-default",
        phase="4.2",
        code=0,
        status="PASS",
        source_tree=TREE,
        source_commit=SHA,
        working_tree_clean=True,
        checks=[
            dict(code=0, status="PASS", name=n, details=row)
            for n in tasks.CI_PLANS["ci-default"]
        ],
    )
    ci_report.validate(data, "ci-default", SHA, TREE)
    for patch in (
        dict(checks=[]),
        dict(working_tree_clean=False),
        dict(source_tree=SHA),
        dict(source_commit=TREE),
        dict(operation="ci-fast"),
        dict(code=6),
    ):
        with pytest.raises(core.Failure):
            ci_report.validate(data | patch, "ci-default", SHA, TREE)
    row["skipped"] = 1
    with pytest.raises(core.Failure):
        ci_report.validate(data, "ci-default", SHA, TREE)


@pytest.mark.parametrize(
    "field", ["failed", "errors", "skipped", "xfailed", "xpassed", "deselected"]
)
def test_unexpected_outcomes(field):
    c = ci_suite.Collection()
    c.ids = c.passed = {"tests/test_unit.py::test_ok"}
    c.counts.update(passed=1, collected=1)
    required = {"tests/test_unit.py": 1}
    assert c.report("default", required)["complete"]
    c.counts[field] = 1
    assert not c.report("default", required)["complete"]


def test_nemo_coverage():
    c = ci_suite.Collection()
    c.ids = c.passed = {"tests/test_a.py::test_ok", "integration/test_b.py::test_sdk"}
    c.counts.update(passed=2, collected=2)
    required = {"tests/test_a.py": 1, "integration/test_b.py": 1}
    assert not c.report("enhanced", required)["complete"]
    c.nemo = {"integration/test_b.py::test_sdk"}
    assert c.report("enhanced", required)["complete"]
    required["integration/test_b.py"] = 2
    assert not c.report("enhanced", required)["complete"]


def test_default_leak(monkeypatch, tmp_path):
    monkeypatch.setattr(ci_suite.importlib.util, "find_spec", lambda _: object())
    assert ci_suite.main("default", tmp_path / "unused") == 3


def test_observation_difference():
    with pytest.raises(RuntimeError, match="differs"):
        sdk_evidence.compare_v1("hybrid", [])


def test_missing_events(monkeypatch):
    monkeypatch.setattr(sdk_evidence, "main", lambda _: 0)
    monkeypatch.setattr(
        sdk_evidence,
        "read",
        lambda _: ({}, [dict(contract_ok=True, model_called=True, trace={})] * 60),
    )
    with pytest.raises(RuntimeError, match="SDK contract"):
        sdk_evidence.measure()


def test_missing_output(monkeypatch):
    monkeypatch.setattr(ci_checks, "execute", Mock(return_value=""))
    with pytest.raises(core.Failure, match="evidence"):
        ci_checks.suite("default")


@pytest.mark.parametrize(("first", "expected"), [(0, 7), (6, 6), (124, 124)])
def test_write_error_preserves_failure(monkeypatch, first, expected):
    monkeypatch.setattr(cli, "execute", Mock(return_value=""))
    monkeypatch.setattr(cli, "atomic", Mock(side_effect=PermissionError))
    monkeypatch.setattr(
        cli, "check", Mock(return_value=dict(status="FAIL" if first else "PASS", code=first))
    )
    assert cli.run("ci-default", True) == expected


def test_skipped_required_step(monkeypatch):
    monkeypatch.setattr(cli, "execute", Mock(return_value=""))
    monkeypatch.setattr(cli, "atomic", Mock())
    monkeypatch.setattr(cli, "check", Mock(return_value=dict(status="SKIP", code=0)))
    assert cli.run("ci-default", True) != 0


def test_compile_rechecks_same_timestamp_and_size(tmp_path):
    # A timestamp-based pyc can otherwise hide a syntax error in a rapid rewrite.
    source = tmp_path / "example.py"
    command = tasks.COMMANDS["compile"][: -len(tasks.SOURCE)]
    for content, expected in [("x = 1", 0), ("x = )", 1)]:
        source.write_text(content)
        os.utime(source, (1600000000, 1600000000))
        result = subprocess.run([*command, source], capture_output=True, timeout=10)
        assert result.returncode == expected


@pytest.mark.parametrize("size", [48, 49, 50, 51])
def test_deepseek_collection_contract(size):
    path = "tests/test_deepseek.py"
    expected = json.loads(ci_suite.INVENTORY.read_text())[path]
    assert expected >= 50
    c = ci_suite.Collection()
    c.ids = c.passed = {f"{path}::test_{i}" for i in range(size)}
    c.counts.update(passed=size, collected=size)
    report = c.report("default", {path: expected})
    assert report["complete"] == (size == expected)
    assert report["deficient_files"] == ([] if size == expected else [path])


def test_inventory_requires_explicit_review_for_added_or_missing_modules():
    c = ci_suite.Collection()
    c.ids = c.passed = {"tests/test_one.py::test_ok", "tests/test_two.py::test_ok"}
    c.counts.update(passed=2, collected=2)
    report = c.report("default", {"tests/test_one.py": 1, "tests/test_old.py": 1})
    assert not report["complete"]
    assert report["deficient_files"] == ["tests/test_old.py", "tests/test_two.py"]
