"""Offline contract shared by the live check and the committed integration snapshot."""

import hashlib
import json
from datetime import datetime
from pathlib import Path
from uuid import UUID

from . import reliability_record
from .autoscale import settled
from .core import require

HARD = {
    "pods": "6",
    "requests.cpu": "600m",
    "requests.memory": "1280Mi",
    "limits.cpu": "6",
    "limits.memory": "7Gi",
}
DEFAULT = {
    "limits": {"cpu": "500m", "memory": "512Mi"},
    "requests": {"cpu": "100m", "memory": "128Mi"},
}
ROUTES = {"native": [200, 200], "hybrid": [200, 403], "unknown": 404}


def check_scale(scale):
    rows = scale["samples"]
    load = scale["load"]
    require(
        load["errors"] == 0
        and 1000 <= load["requests"] <= 21000
        and 99000 <= load["ms"] <= 110000,
        "Missing or failed bounded workload",
    )
    require(scale["node"]["cpu_n"] > 0 and scale["node"]["memory_bytes"] > 0, "Node metrics")
    phases = {"idle": [], "load": [], "cool": []}
    prior = -1
    times = set()
    for row in rows:
        require(row["phase"] in phases and row["ms"] > prior, "Sample timeline")
        prior = row["ms"]
        require(
            1 <= row["actual"] <= 3 and 0 <= row["ready"] <= 3 and 0 <= row["desired"] <= 3,
            "Replica envelope",
        )
        require(
            len({UUID(uid) for uid in row["endpoints"]}) == len(row["endpoints"]),
            "Duplicate endpoints",
        )
        require(
            len({m["name"] for m in row["metrics"]}) == len(row["metrics"]), "Duplicate metrics"
        )
        for m in row["metrics"]:
            require(
                m["name"].startswith("gateway-native-")
                and m["cpu_n"] >= 0
                and m["memory_bytes"] > 0
                and datetime.fromisoformat(m["time"]).tzinfo is not None,
                "Pod metrics",
            )
            if row["phase"] == "load":
                times.add(m["time"])
        phases[row["phase"]].append(row)
    idle, busy, cool = phases.values()
    require(
        rows == idle + busy + cool
        and len(idle) >= 2
        and len(busy) >= 8
        and len(cool) >= 2
        and len(times) >= 3
        and cool[0]["ms"] - busy[0]["ms"] >= 95000,
        "Phase coverage",
    )
    require(
        all(settled(r, 1) and r["cpu_pct"] < 30 for r in idle[-2:] + cool[-2:]), "Idle recovery"
    )
    high = [r for r in busy if r["cpu_pct"] is not None and r["cpu_pct"] > 30 and r["active"]]
    require(
        high and max(sum(m["cpu_n"] for m in r["metrics"]) for r in busy) > 30000000,
        "No sustained CPU demand",
    )
    expanded = [
        r
        for r in busy
        if r["actual"] >= 2 and settled(r, r["actual"]) and r["ms"] >= high[0]["ms"]
    ]
    require(expanded, "No ready expanded replicas during load")
    peak = max(r["actual"] for r in expanded)
    require(
        1 in scale["scales"] and peak in scale["scales"] and set(scale["scales"]) <= {1, 2, 3},
        "Missing HPA controller events",
    )
    return dict(
        requests=load["requests"],
        errors=load["errors"],
        peak_ready=peak,
        peak_cpu_pct=max(r["cpu_pct"] for r in high),
        peak_aggregate_mcpu=round(
            max(sum(m["cpu_n"] for m in r["metrics"]) for r in busy) / 1e6, 2
        ),
        peak_pod_mib=round(
            max(m["memory_bytes"] for r in busy for m in r["metrics"]) / 2**20, 2
        ),
        expanded_ms=expanded[0]["ms"] - busy[0]["ms"],
        settled_ms=cool[-1]["ms"] - cool[0]["ms"],
    )


def verify(data, commit, tree):
    require(
        data["schema"] == 1
        and data["commit"] == commit
        and data["tree"] == tree
        and data["ms"] > 0
        and data["cleaned"] is True
        and data["removed"] is True,
        "Source or cleanup",
    )
    require(
        data["tools"] == dict(helm="v4.3.3", metrics="v0.9.1", router="v3.8.2"), "Toolchain"
    )
    require(
        data["admission"]
        == dict(default=DEFAULT, hard=HARD, quota_rejected=True, limit_rejected=True),
        "Resource admission",
    )
    require(
        data["history"] == [1, 2, 3, 4, 5]
        and data["routes"] == data["after"] == ROUTES
        and data["visitor"] == ["blocked", "blocked"],
        "Helm, ingress or policy",
    )
    first = data["initial"]
    for key in ("initial", "tuned", "restored", "final"):
        step = data[key]
        for mode in ("native", "hybrid"):
            r = step[mode]
            original = first[mode]
            changed = key == "tuned" and mode == "native"
            require(
                r["service"] == original["service"]
                and r["runtime"] == original["runtime"]
                and r["restarts"] == 0
                and r["limit"] == (30 if changed else 60)
                and (r["config"] != original["config"]) == changed
                and [r["chat"], r["marker"]] == ROUTES[mode],
                "Service or configuration drift",
            )
            if mode == "hybrid":
                require(r["uid"] == original["uid"], "Control restarted")
    require(
        len({data[k]["native"]["uid"] for k in ("initial", "tuned", "restored")}) == 3,
        "Helm revision scope",
    )
    rollout = data["rollout"]
    require(
        data["cluster"] == rollout["cluster"]
        and data["imports"]["native"] == rollout["imports"]["A"]
        and data["imports"]["hybrid"] != data["imports"]["native"]
        and rollout["initial"]["service"] == first["native"]["service"]
        and rollout["control"]["before"]["uid"] == first["hybrid"]["uid"],
        "Cross-run mismatch",
    )
    stats = reliability_record.verify(rollout, commit, tree)
    return dict(
        scale=check_scale(data["scale"]),
        history=data["history"],
        routes=data["routes"],
        samples=sum(r["samples"] for r in stats.values()),
        failures=sum(r["errors"] for r in stats.values()),
        max_gap_ms=max(r["max_gap_ms"] for r in stats.values()),
    )


def snapshot():
    folder = Path("experiments/phase-5.7")
    raw = (folder / "observations.json").read_bytes()
    require(
        hashlib.sha256(raw).hexdigest() == (folder / "observations.sha256").read_text().strip(),
        "Checksum",
    )
    data = json.loads(raw)
    return verify(
        data,
        "41b009abcfb1657f2143e54776e5aced64ecb953",
        "e4ed46ce7cd689fb99c7ad016ac864b95f01d591",
    )


if __name__ == "__main__":
    print(json.dumps(snapshot(), indent=2))
