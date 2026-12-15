"""Offline replay of the Phase 5.1 observations with Python 3.12."""

import hashlib
import json
import re
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parent
HEAD = "c0c937644451c738b3e084798acf6431b116743e"
TREE = "9033dce92e5172c04731a1a8b4bd41a028dd2f97"
NODE = (
    "kindest/node:v1.36.4@sha256:"
    "099e049362a1526b2db71494e1947aae99bd16290d7c895f2b7ea312e3cbfaed"
)
ACTIONS = ["initial", "replace", "rollout", "undo"]


def require(value, stage):
    if not value:
        raise ValueError(stage)


def check(runs, head=HEAD, tree=TREE, n=3):
    require(len(runs) == n and len({r["cluster"] for r in runs}) == n, "cluster reuse")
    uids = set()
    for r in runs:
        require(r["schema"] == 1 and r["commit"] == head and r["tree"] == tree, "source")
        require(
            r["status"] == "PASS" and r["ready"] is True and r["cleaned"] is True, "lifecycle"
        )
        require(
            r["platform"] == "linux/arm64"
            and r["kind"] == "v0.33.0"
            and r["server"] == "v1.36.4"
            and r["kubectl"] == "v1.36.1"
            and r["runtime"].startswith("containerd://")
            and r["node_image"] == NODE,
            "platform",
        )
        require(
            r["config_id"] == r["imported_id"]
            and all(re.fullmatch("sha256:[0-9a-f]{64}", r[k]) for k in ("image", "config_id")),
            "image",
        )
        rows = r["checks"]
        require([row["action"] for row in rows] == ACTIONS, "sequence")
        require(len({row["image_id"] for row in rows}) == 1, "runtime image")
        require(
            [row["revision"] for row in rows] == ["initial", "initial", "2", "initial"],
            "revision",
        )
        for row in rows:
            uid = UUID(row["uid"])
            require(uid not in uids and row["ready"] is True and row["restarts"] == 0, "pod")
            uids.add(uid)
            require(
                row["probe"] == "dns health chat"
                and type(row["health_attempts"]) is int
                and 1 <= row["health_attempts"] <= 6,
                "probe",
            )
            require(type(row["ms"]) is int and row["ms"] > 0, "time")
        require(r["elapsed_ms"] >= sum(row["ms"] for row in rows), "elapsed")
    for key in ("inputs", "config_id", "image"):
        require(len({r[key] for r in runs}) == 1, "source drift")


def verify():
    data = (ROOT / "runs.json").read_bytes()
    require(
        hashlib.sha256(data).hexdigest() == (ROOT / "runs.sha256").read_text().strip(),
        "snapshot bytes",
    )
    check(json.loads(data))
    print("PASS 3 clusters, 12 distinct Pods, 12 service checks, 3 cleanups")


if __name__ == "__main__":
    verify()
