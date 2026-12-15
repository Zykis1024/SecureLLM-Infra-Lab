"""Recompute the rollout contract from sanitized observations, without Docker or kubectl."""

import hashlib
import json
import math
import re
from pathlib import Path
from uuid import UUID

from .core import require

TRANSITIONS = {
    "upgrade": ("A", "B"),
    "undo": ("B", "A"),
    "failed": ("A", "A"),
    "recover": ("A", "A"),
    "replace": ("A", "A"),
}


def metrics(rows):
    require(isinstance(rows, list) and 4 <= len(rows) <= 750, "Insufficient samples")
    end = 0
    successes = []
    latencies = []
    for t, finish, kind, result in rows:
        require(
            type(t) is int
            and type(finish) is int
            and end <= t <= finish <= 185000
            and kind in ("chat", "get")
            and result in ("A", "B", "transport", "bad", "http"),
            "Invalid sample",
        )
        require(t - end <= 1000, "Sampling stalled")
        end = finish
        if result in ("A", "B"):
            successes.append(finish)
            latencies.append(finish - t)
    require(len(successes) >= 2, "No successful interval")
    return dict(
        samples=len(rows),
        chats=sum(r[2] == "chat" for r in rows),
        errors=len(rows) - len(successes),
        a=sum(r[-1] == "A" for r in rows),
        b=sum(r[-1] == "B" for r in rows),
        elapsed_ms=end,
        p95_ms=sorted(latencies)[math.ceil(len(latencies) * 0.95) - 1],
        max_gap_ms=max(b - a for a, b in zip(successes, successes[1:], strict=False)),
    )


def traffic(phase, entry):
    rows = entry["samples"]
    stats = metrics(rows)
    start, end = TRANSITIONS[phase]
    require(stats == entry["metrics"] and stats["elapsed_ms"] >= 750, "Sampling mismatch")
    require(
        rows[0][0] <= 10
        and rows[0][2:] == ["chat", start]
        and rows[-1][2:] == ["chat", end]
        and stats["chats"] >= 2
        and stats["chats"] < len(rows),
        "Traffic did not bracket the action",
    )
    require(
        all(r[-1] in (start, end, "transport") for r in rows)
        and stats["max_gap_ms"] <= 2000
        and stats["errors"] * 100 <= len(rows) * 2,
        "Service continuity budget exceeded",
    )


def verify(data, commit, tree):
    require(
        data["schema"] == 1
        and data["commit"] == commit
        and data["tree"] == tree
        and all(re.fullmatch("[0-9a-f]{40}", s) for s in (commit, tree))
        and data["cleaned"] is True
        and data["server"] == "v1.36.4",
        "Source, server or cleanup mismatch",
    )
    ids = data["imports"]
    require(
        set(ids) == {"A", "B"}
        and len(set(ids.values())) == 2
        and all(re.fullmatch("sha256:[0-9a-f]{64}", x) for x in ids.values()),
        "Image versions",
    )
    steps = data["steps"]
    require(set(steps) == set(TRANSITIONS), "Incomplete experiment")
    initial = data["initial"]
    previous = set()
    revision = 0
    runtimes = {}
    for phase in ("initial", *TRANSITIONS):
        if phase == "initial":
            state = initial
            version = "A"
        else:
            step = steps[phase]
            traffic(phase, step)
            version = TRANSITIONS[phase][1]
            state = step["state"]
        pods = {UUID(p) for p in state["uids"]}
        require(
            len(pods) == len(state["uids"]) == 2
            and sorted(state["uids"]) == sorted(state["endpoints"])
            and state["service"] == initial["service"]
            and UUID(state["service"]) not in pods
            and state["version"] == version
            and state["image"] == ids[version]
            and state["restarts"] == 0,
            "Replica or endpoint drift",
        )
        require(
            re.search("sha256:[0-9a-f]{64}$", state["runtime"])
            and runtimes.setdefault(version, state["runtime"]) == state["runtime"],
            "Runtime drift",
        )
        require(type(state["revision"]) is int and state["revision"] > 0, "Invalid revision")
        if phase == "replace":
            require(
                revision == state["revision"]
                and len(previous & pods) == 1
                and previous - pods == {UUID(step["deleted"])},
                "Replacement scope",
            )
        else:
            require(state["revision"] > revision, "Stale revision")
            require(
                len(previous & pods) == (2 if phase in ("failed", "recover") else 0),
                "Rollout scope",
            )
        if phase in ("undo", "recover"):
            require(
                step["target"]
                == (initial if phase == "undo" else steps["undo"]["state"])["revision"],
                "Rollback target",
            )
        if phase == "failed":
            require(
                step["reason"] == "ProgressDeadlineExceeded"
                and step["unready_image"] == ids["B"]
                and UUID(step["unready"]) not in pods
                and step["metrics"]["elapsed_ms"] >= 19000,
                "Missing failed rollout",
            )
        previous, revision = pods, state["revision"]
    require(runtimes["A"] != runtimes["B"], "Indistinguishable builds")
    control = data["control"]
    require(
        set(control["before"])
        == {"uid", "service", "config", "runtime", "chat", "marker", "restarts"}
        and control["before"] == control["after"]
        and control["after"]["chat"] == 200
        and control["after"]["marker"] == 403
        and control["after"]["restarts"] == 0,
        "Hybrid control drift",
    )
    return {k: steps[k]["metrics"] for k in TRANSITIONS}


def snapshot():
    folder = Path("experiments/phase-5.3")
    raw = (folder / "observations.json").read_bytes()
    require(
        hashlib.sha256(raw).hexdigest() == (folder / "observations.sha256").read_text().strip(),
        "Checksum",
    )
    data = json.loads(raw)
    return verify(
        data,
        "c1a9503e5d2c689a064f6f45e745cd2a4b3a790d",
        "52163cc9e9b5ce968b14392c1549d7f6ed7d2837",
    )


if __name__ == "__main__":
    print(json.dumps(snapshot(), indent=2))
