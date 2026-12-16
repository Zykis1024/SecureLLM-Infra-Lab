"""Offline contracts for the two homepages and release preparation materials."""

import csv
import hashlib
import json
import re
import struct
import tomllib
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
import yaml

from docs.demo import report
from scripts.ops import versions

PAGES = ("README.md", "README.en.md")


@pytest.mark.parametrize("page", PAGES)
def test_homepage_entry_points(page):
    text = Path(page).read_text()
    other = next(path for path in PAGES if path != page)
    assert f"]({other})" in text
    for shared in (
        "docs/media/gateway.png",
        "docs/demo/README.md",
        "docs/system-design.md",
        "experiments/README.md",
        "RELEASE_NOTES.md",
    ):
        assert f"]({shared})" in text
    assert ".venv/bin/python -B -m docs.demo.report" in text


def test_release_version_matches_code():
    tag = versions.check()["proposed_git_tag"]
    notes = Path("RELEASE_NOTES.md").read_text()
    assert tag in notes.splitlines()[0]
    for page in PAGES:
        assert tag.removeprefix("v") in Path(page).read_text()


def test_review_inventory_covers_locked_packages():
    lock = tomllib.loads(Path("uv.lock").read_text())
    expected = sorted(
        (p["name"], p["version"])
        for p in lock["package"]
        if "virtual" not in p.get("source", {})
    )
    with Path("docs/release/python-packages.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert sorted((row["package"], row["locked_version"]) for row in rows) == expected
    assert all(row["review"] and row["direct_groups"] for row in rows)


def test_demo_validates_current_gateway_and_archived_measurements(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "DEST", tmp_path)
    monkeypatch.setenv("SECURELLM_GUARDRAILS_MODE", "hybrid")
    report.main()
    results = (tmp_path / "gateway.html").read_text()
    for expected in ("Mock: hello", "Mock: [EMAIL]", "input_policy_blocked", "403"):
        assert expected in results
    assert "Bearer " not in results
    assert 'type="password"' not in results
    plot = (tmp_path / "latency.html").read_text()
    assert "ARCHIVED" in plot and "1,440" in plot
    assert plot.count('class="series ') == 6
    assert "$body" not in plot + results


@pytest.mark.parametrize("name", ["latency", "gateway"])
def test_documented_capture_size(name):
    image = Path(f"docs/media/{name}.png").read_bytes()
    assert image.startswith(b"\x89PNG\r\n\x1a\n")
    assert struct.unpack(">II", image[16:24]) == (1280, 610)


def test_original_baseline_is_explicitly_scoped():
    data = json.loads(Path("experiments/phase-9/baseline.json").read_bytes())
    assert data["commit"].startswith("d872645")
    assert data["tree"] == data["isolated_builds"]["source"]["tree"]
    assert data["results"]["deepseek-verify"]["summary"]["paid_calls"] == 0
    assert all(job["conclusion"] == "success" for job in data["ci"]["jobs"])


def test_publication_paths_resolve():
    pages = [
        *PAGES,
        "docs/learning-center.md",
        "docs/release/maintainers.md",
        "docs/release-approval.md",
        "CONTRIBUTING.md",
        "CODE_OF_CONDUCT.md",
        "SECURITY.md",
        "CHANGELOG.md",
        "docs/README.md",
        "experiments/README.md",
        "docs/system-design.md",
        "docs/project-brief.md",
        "docs/demo/README.md",
        "docs/release/README.md",
        "docs/release/privacy.md",
        "THIRD_PARTY.md",
        "RELEASE_NOTES.md",
        "REFERENCE.md",
    ]
    for page in map(Path, pages):
        for ref in re.findall(r"\[[^\]]*\]\(([^) ]+)\)", page.read_text()):
            target = urlsplit(ref)
            if target.scheme:
                assert target.scheme in {"http", "https"}
                continue
            if target.path:
                p = (page.parent / unquote(target.path)).resolve()
                assert p.is_relative_to(Path.cwd()) and p.exists(), (page, ref)


def test_source_license():
    meta = tomllib.loads(Path("pyproject.toml").read_text())["project"]
    assert meta["license"] == "Apache-2.0"
    assert "LICENSE" in meta["license-files"]
    # Official Apache text with LF endings. Keep upstream wording intact.
    digest = hashlib.sha256(Path("LICENSE").read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    assert digest == "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
    for name in PAGES + ("CONTRIBUTING.md", "RELEASE_NOTES.md"):
        assert "[Apache-2.0](LICENSE)" in Path(name).read_text()


@pytest.mark.parametrize("form", ["bug_report", "feature_request"])
def test_community_forms(form):
    data = yaml.safe_load(Path(f".github/ISSUE_TEMPLATE/{form}.yml").read_text())
    assert data["name"] and data["description"]
    fields = [row for row in data["body"] if row["type"] != "markdown"]
    assert len({row["id"] for row in fields}) == len(fields)
    assert sum(row.get("validations", {}).get("required") is True for row in fields) >= 2
    assert all(row["attributes"]["label"] for row in fields)


def test_community_routing():
    config = yaml.safe_load(Path(".github/ISSUE_TEMPLATE/config.yml").read_text())
    assert config["blank_issues_enabled"] is False
    assert config["contact_links"][0]["url"].endswith("/SecureLLM-Infra-Lab/security/policy")
    assert "* @Zykis1024" in Path(".github/CODEOWNERS").read_text().splitlines()
    assert "Apache-2.0" in Path(".github/PULL_REQUEST_TEMPLATE.md").read_text()


def test_share_card():
    data = Path("docs/media/social-preview.png").read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    assert struct.unpack(">II", data[16:24]) == (1280, 640)
    assert len(data) < 1_000_000


def test_review_workflow_is_read_only():
    for filename in ("ci.yml", "platform-compatibility.yml"):
        data = yaml.load(
            Path(".github/workflows", filename).read_text(), Loader=yaml.BaseLoader
        )
        assert data["permissions"] == {"contents": "read"}
        assert "pull_request_target" not in data["on"]
        for job in data["jobs"].values():
            assert job.get("permissions", {}) in ({}, {"contents": "read"})
            for step in job.get("steps", []):
                action = step.get("uses", "")
                if action:
                    assert re.fullmatch(r"[^@]+@[0-9a-f]{40}", action)
                if action.startswith("actions/checkout@"):
                    assert step["with"]["persist-credentials"] == "false"
