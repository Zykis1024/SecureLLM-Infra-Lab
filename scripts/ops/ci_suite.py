"""Run one pytest collection and export only counts and digests."""

import hashlib
import importlib.util
import json
import re
import sys
from collections import Counter
from pathlib import Path

import pytest

INVENTORY = Path(__file__).with_name("ci_inventory.json")
FAST = (
    "tests/test_platform.py",
    "tests/test_operations.py",
    "tests/test_ci.py",
    "tests/test_image_ci.py",
    "tests/test_container_ci.py",
    "tests/test_evidence.py",
    "tests/test_delivery.py",
    "tests/test_acceptance.py",
)
TARGETS = {
    "fast": FAST,
    "default": ("tests",),
    "enhanced": ("tests", "integration"),
    "ci": (
        "tests/test_ci.py",
        "tests/test_image_ci.py",
        "tests/test_container_ci.py",
        "tests/test_evidence.py",
        "tests/test_delivery.py",
        "tests/test_acceptance.py",
    ),
}


def digest(ids):
    return hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()


class Collection:
    def __init__(self):
        self.first_failure = None
        self.ids = set()
        self.nemo = set()
        self.passed = set()
        self.counts = dict.fromkeys(
            (
                "collected",
                "passed",
                "failed",
                "errors",
                "skipped",
                "xfailed",
                "xpassed",
                "deselected",
            ),
            0,
        )

    def pytest_collection_finish(self, session):
        self.counts["collected"] = len(session.items)
        self.ids = {item.nodeid for item in session.items}
        self.nemo = {item.nodeid for item in session.items if item.get_closest_marker("nemo")}

    def pytest_deselected(self, items):
        self.counts["deselected"] += len(items)

    def pytest_collectreport(self, report):
        if report.failed:
            self.counts["errors"] += 1
        elif report.skipped:
            self.counts["skipped"] += 1

    def pytest_runtest_logreport(self, report):
        if hasattr(report, "wasxfail"):
            key = "xfailed" if report.skipped else "xpassed"
        elif report.failed:
            key = "failed" if report.when == "call" else "errors"
        elif report.skipped:
            key = "skipped"
        elif report.when == "call" and report.passed:
            key = "passed"
            self.passed.add(report.nodeid)
        else:
            return
        self.counts[key] += 1
        if key != "passed" and not self.first_failure:
            # Exclude parametrization values, absolute paths and failure text.
            name = report.nodeid.split("[", 1)[0]
            if re.fullmatch(r"(?:tests|integration)/[a-zA-Z0-9_./:]+", name):
                self.first_failure = name

    def report(self, suite, required):
        counts = Counter(node.split("::", 1)[0] for node in self.ids)
        roots = TARGETS[suite]
        expected = {
            path: minimum
            for path, minimum in required.items()
            if any(path == root or path.startswith(root + "/") for root in roots)
        }
        default = {node for node in self.ids if node.startswith("tests/")}
        integration = self.ids - default
        # An unreviewed surplus leaves room for silent deletions in the next PR.
        # Keep the existing receipt field so archived evidence remains readable.
        deficits = sorted(
            path
            for path in counts.keys() | expected.keys()
            if path not in expected
            or type(expected[path]) is not int
            or expected[path] < 1
            or counts[path] != expected[path]
        )
        complete = (
            bool(expected)
            and not deficits
            and bool(default)
            and self.ids == self.passed
            and len(self.ids) == self.counts["collected"] == self.counts["passed"]
            and not any(v for k, v in self.counts.items() if k not in ("collected", "passed"))
            and (bool(integration) == (suite == "enhanced"))
            and self.nemo == integration
        )
        return dict(
            **self.counts,
            complete=complete,
            first_failure=self.first_failure,
            deficient_files=deficits,
            default_digest=digest(default),
            suite_digest=digest(self.ids),
            nemo_passed=len(self.nemo & self.passed),
            files=len(counts),
        )


def main(suite, destination):
    if suite in ("fast", "default") and importlib.util.find_spec("nemoguardrails") is not None:
        return 3
    result = Collection()
    code = pytest.main(["-q", "-W", "error", "--tb=short", *TARGETS[suite]], plugins=[result])
    data = result.report(suite, json.loads(INVENTORY.read_text()))
    Path(destination).write_text(json.dumps(data))
    return int(code) or (0 if data["complete"] else 6)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
