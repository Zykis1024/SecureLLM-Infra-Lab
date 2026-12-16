"""Offline contracts for the two homepages and release preparation materials."""

import csv
import json
import re
import struct
import tomllib
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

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
