"""Read-only admission checks for a *specific* GitHub API observation. No publishing."""

from datetime import UTC, datetime

from .core import require
from .delivery_policy import REPO, RID

REQUIRED = {
    **{
        "check / " + n: {"Run required ci-" + n + " plan"}
        for n in ("fast", "default", "enhanced")
    },
    "check / Python Quality Gate": {"Require every result and matching checkout evidence"},
    "Docker Build CI": {
        "Build twice and verify live gateways, internal clients and offline volumes",
        "Validate and assemble execution evidence",
        "Upload reviewed data only",
        "Rehearse isolated delivery and rollback",
        "Upload delivery record",
    },
    "Evidence Verification": {
        "Verify transport, content, identity and observed behavior",
        "Download delivery by ID",
        "Correlate CI images and delivery contents",
        "Verify version sets and fault recovery",
    },
    "CI Quality Gate": {
        "Require same-attempt Python and image receipts",
        "Require verified delivery from the same run",
        "Require joint acceptance for this checkout",
    },
}
OPTIONAL = {
    "Diagnose unsuccessful job",
    "Record failure",
    "Save locked wheels",
    "Save native dependency layers",
    "Restore locked wheels",
    "Restore native dependency layers",
}


def jobs(rows, attempt):
    require(
        len(rows) == len(REQUIRED) and {j["name"] for j in rows} == REQUIRED.keys(), "Job set"
    )
    for job in rows:
        require(job["run_attempt"] == attempt and job["conclusion"] == "success", "Job result")
        steps = job["steps"]
        for name in REQUIRED[job["name"]]:
            require(
                [s["conclusion"] for s in steps if s["name"] == name] == ["success"],
                "Missing or duplicate step",
            )
        for s in steps:
            require(
                s["conclusion"] == "success"
                or (s["conclusion"] == "skipped" and s["name"] in OPTIONAL),
                "Unexpected skip",
            )


def admit(run, rows, head, tree, ci, delivery, *, now=None, visibility="private"):
    """Inputs must come from authenticated live reads and both offline verifiers."""
    now = now or datetime.now(UTC)
    # Visibility is a maintainer expectation, never inferred from the run being evaluated.
    require(visibility in ("private", "public"), "Unknown expected visibility")
    for repo in (run["repository"], run["head_repository"]):
        require(
            repo["full_name"] == REPO
            and str(repo["id"]) == RID
            and repo.get("private") is (visibility == "private")
            and repo.get("visibility", visibility) == visibility,
            "Repository mismatch",
        )
    require(
        run["path"] == ".github/workflows/ci.yml"
        and run["name"] == "CI"
        and run["event"] == "push"
        and run["status"] == "completed"
        and run["head_branch"] == "main"
        and run["head_sha"] == head
        and run["conclusion"] == "success",
        "Unqualified upstream",
    )
    age = now - datetime.fromisoformat(run["updated_at"])
    require(0 <= age.total_seconds() <= 86400, "Stale run")
    attempt = run["run_attempt"]
    jobs(rows, attempt)
    source = dict(checkout=head, tree=tree, run=str(run["id"]), attempt=str(attempt))
    require(all(j["run_id"] == run["id"] and j["head_sha"] == head for j in rows), "Job origin")
    require(
        source.items() <= ci.items()
        and delivery["source"] == source | {"schema": 1}
        and ci["manifest"] == delivery["evidence"]
        and ci["event"] == "push"
        and ci["repo"] == REPO
        and ci["repository_id"] == RID,
        "Stale evidence",
    )
    return dict(
        source=source, ci=ci["manifest"], delivery=delivery["digest"], publication="BLOCKED"
    )
