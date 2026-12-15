"""Offline consistency checks for a trusted Phase 5.2 snapshot."""

import hashlib
import json
import re
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parent
HEAD = "b070c91ca7eb1d315f0882ac00a4d01597fda33b"
TREE = "47bceaa53700e8cd3a378ae2701b27c86ef4c076"
MODES = ("native", "hybrid")


def need(value, reason):
    if not value:
        raise ValueError(reason)


def check_step(step, tuned):
    need(set(step) == set(MODES), "modes")
    for mode in MODES:
        row = step[mode]
        need(UUID(row["uid"]) != UUID(row["service"]), "service")
        need(re.fullmatch(f"settings-{mode}-[a-z0-9]{{10}}", row["config"]), "binding")
        need(row["limit"] == (30 if mode == "native" and tuned else 60), "quota")
        need(
            row["chat"] == 200 and row["marker"] == (403 if mode == "hybrid" else 200),
            "response",
        )
        need(row["restarts"] == 0 and 1 <= row["attempts"] <= 6, "health")
        need(len(row["connects"]) == 2 and all(1 <= n <= 6 for n in row["connects"]), "connect")
        need(re.search("sha256:[0-9a-f]{64}$", row["runtime"]), "image")
    for key in ("uid", "service", "runtime", "config"):
        need(step["native"][key] != step["hybrid"][key], "isolation")


def series(steps, expected_ids):
    for n, row in enumerate(steps):
        check_step(row, n == 2)
    for mode in MODES:
        for field in ("service", "runtime"):
            need(len({s[mode][field] for s in steps}) == 1, "stable routing and image")
        need(
            len({s[mode]["config"] for i, s in enumerate(steps) if mode == "hybrid" or i != 2})
            == 1,
            "configuration restored",
        )
    need(steps[2]["native"]["config"] != steps[0]["native"]["config"], "tuned config")
    need(len({s["hybrid"]["uid"] for s in steps}) == 1, "hybrid isolation")
    ids = [s["native"]["uid"] for s in steps]
    need(
        len(set(ids)) == len(set(expected_ids))
        and all(ids[i] == ids[j] for i, j in enumerate(expected_ids)),
        "native lifecycle",
    )


def check(data, head=HEAD, tree=TREE):
    need(
        data["commit"] == head and data["tree"] == tree and data["server"] == "v1.36.4",
        "source",
    )
    need(data["cleaned"] is True and data["ms"] > 0, "cleanup")
    need(
        set(data["imports"]) == set(MODES) and len(set(data["imports"].values())) == 2,
        "imports",
    )
    for digest in data["imports"].values():
        need(re.fullmatch("sha256:[0-9a-f]{64}", digest), "digest")
    series(
        [data[k] for k in ("initial", "repeat", "tuned", "restored", "recovered")],
        [0, 0, 2, 3, 4],
    )


def verify():
    raw = (ROOT / "observations.json").read_bytes()
    need(
        hashlib.sha256(raw).hexdigest() == (ROOT / "observations.sha256").read_text().strip(),
        "checksum",
    )
    data = json.loads(raw)
    check(data["rehearsal"])
    fault = data["fault"]
    need(fault["blocked"] is True, "controlled failure")
    series(
        [fault[k] for k in ("before", "before", "tuned", "restored", "after")], [0, 0, 2, 3, 3]
    )
    need(
        fault["before"]["native"]["service"]
        != data["rehearsal"]["initial"]["native"]["service"],
        "independent environments",
    )
    need(
        data["dev"]["cluster"] != data["rehearsal"]["cluster"]
        and data["dev"]["cleanup"] == ["removed", "absent"],
        "lifecycle",
    )
    check_step(data["dev"]["before"], False)
    check_step(data["dev"]["after"], False)
    check_transition = [data["dev"][k] for k in ("before", "after")]
    need(
        all(
            s["native"]["service"] == fault["before"]["native"]["service"]
            for s in check_transition
        ),
        "dev continuity",
    )
    for mode in MODES:
        need(
            data["dev"]["before"][mode]["uid"] == data["dev"]["after"][mode]["uid"],
            "dev unaffected by rehearsal",
        )
    print("PASS dual services, configuration rollback, fault recovery and scoped cleanup")


if __name__ == "__main__":
    verify()
