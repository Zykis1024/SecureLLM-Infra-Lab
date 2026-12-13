"""Execute a fixed Make target and bind validated results to one Actions checkout."""

import hashlib
import json
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

from . import tasks
from .core import Failure, execute, require, safe

ROLES = ("fast", "default", "enhanced")


def validate(data, target, commit, tree):
    require(
        data["source_commit"] == commit
        and data["source_tree"] == tree
        and data["working_tree_clean"] is True,
        "Wrong source",
    )
    require(
        data["operation"] == target
        and data["phase"] == "4.2"
        and data["status"] == "PASS"
        and data["code"] == 0,
        "Incomplete plan",
    )
    checks = data["checks"]
    require([c["name"] for c in checks] == tasks.CI_PLANS[target], "Wrong check list")
    require(
        all(c["code"] == 0 and c["status"] == "PASS" for c in checks), "Required check failed"
    )
    details = {r["name"]: r["details"] for r in checks}
    counts = details["suite-" + target.removeprefix("ci-")]
    require(
        counts["complete"] is True
        and counts["passed"] == counts["collected"] > 0
        and all(
            counts[k] == 0
            for k in ("errors", "failed", "skipped", "xfailed", "xpassed", "deselected")
        )
        and re.fullmatch("[a-f0-9]{64}", counts["default_digest"]),
        "Invalid collection",
    )
    if target == "ci-enhanced":
        require(
            counts["nemo_passed"] > 0 and details["paired"]["historical_match"] is True,
            "Missing NeMo execution",
        )
    return details, counts


def append(key, line):
    with Path(os.environ[key]).open("a", encoding="utf-8") as out:
        print(line, file=out)


def report(role):
    require(role in ROLES, "Invalid CI role")
    target = "ci-" + role
    commit = execute(["git", "rev-parse", "HEAD"])
    tree = execute(["git", "rev-parse", "HEAD^{tree}"])
    env = os.environ
    require(
        commit == env["GITHUB_SHA"]
        and platform.system() == "Linux"
        and platform.machine() == "x86_64",
        "Unexpected checkout or platform",
    )
    run, attempt = env["GITHUB_RUN_ID"], env["GITHUB_RUN_ATTEMPT"]
    require(run.isdigit() and attempt.isdigit(), "Invalid run")
    append("GITHUB_STEP_SUMMARY", f"### {target} · {commit} / {tree} · {run}.{attempt}")
    # Make owns timeouts for each command. The job bounds the complete invocation.
    result = subprocess.run(["make", "-s", target], capture_output=True, text=True)
    if result.returncode:
        first = "plan or evidence"
        for line in result.stdout.splitlines():
            if line.startswith("{"):
                row = json.loads(line)
                if row.get("name") in tasks.CI_PLANS[target] and row.get("code"):
                    first = row["name"]
                    failed = row.get("details", {}).get("first_failure")
                    if failed and re.fullmatch(
                        r"(?:tests|integration)/[a-zA-Z0-9_./:]+", failed
                    ):
                        first += " / " + failed
                    break
        append("GITHUB_STEP_SUMMARY", f"FAIL · {first} · reproduce with make {target}")
        print("Failed:", first)
        return result.returncode
    matches = re.findall(
        r"^Evidence (artifacts/phase-4\.2/[a-f0-9]{32}/summary.json)$", result.stdout, re.M
    )
    require(len(matches) == 1, "Missing or duplicate evidence")
    data = json.loads(safe(Path(matches[0])).read_text())
    details, counts = validate(data, target, commit, tree)
    require(not execute(["git", "status", "--porcelain"]), "Unexpected changes")
    receipt = dict(
        role=role,
        checkout=commit,
        tree=tree,
        run=run,
        attempt=attempt,
        digest=counts["default_digest"],
    )
    record = dict(
        **receipt,
        lock=hashlib.sha256(Path("uv.lock").read_bytes()).hexdigest(),
        ms=data["duration_ms"],
        counts=counts,
        checks={r["name"]: r["duration_ms"] for r in data["checks"]},
        python=platform.python_version(),
        uv=execute(["uv", "--version"]).split()[1],
        paired=details.get("paired"),
    )
    print("CI_RECORD=" + json.dumps(record, sort_keys=True))
    append(
        "GITHUB_STEP_SUMMARY",
        f"Required · Ubuntu AMD64 · Python {record['python']} · "
        f"uv {record['uv']} · {record['ms']} ms · clean · make {target}\n\n"
        + "\n".join(f"- {name} · PASS · {ms} ms" for name, ms in record["checks"].items())
        + "\n\n```json\n"
        + json.dumps({"tests": counts, "evaluation": record["paired"]}, indent=2)
        + "\n```",
    )
    append("GITHUB_OUTPUT", "receipt=" + json.dumps(record, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(report(sys.argv[1]))
    except (Failure, KeyError, OSError, ValueError, TypeError, IndexError):
        sys.exit("CI environment or evidence invalid. Reproduce the named Make plan locally.")
