"""Recompute client percentiles and reconcile them with independent observations."""

import hashlib
import json
import math
from pathlib import Path

from .core import require
from .obs_probe import LEVELS, MARKERS, MODES, REQUESTS, ROUNDS


def digest(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def percentile(samples, q):
    require(samples and 0 < q <= 100, "Invalid quantile input")
    return round(sorted(samples)[math.ceil(q * len(samples) / 100) - 1] / 1e6, 4)


def check_samples(samples, expected):
    require(len(samples) == len(expected), "Incomplete client samples")
    for (status, ns), code in zip(samples, expected, strict=True):
        require(
            status == code and type(ns) is int and ns > 0, "Unexpected response or duration"
        )


def validate_panels(raw, mode):
    panels = raw["panels"]
    require(set(panels) == {str(i) for i in range(1, 15)}, "Missing panel")
    for key, rows in panels.items():
        require(set(rows) == set(MODES), "Missing target")
        values = rows[mode]
        require(
            len(values) > 0
            and (key in ("10", "11") or len(values) == 1)
            and all(type(x) in (int, float) and math.isfinite(x) and x >= 0 for x in values),
            "Empty, negative or invalid sample",
        )

    def first(n):
        return panels[str(n)][mode][0]

    end = raw["after"]
    require(first(1) == 1 and first(4) == 1, "Target health or alert mismatch")
    require(
        first(2) == end["histogram"][mode] == sum(panels["11"][mode]), "Panel count mismatch"
    )
    require(
        first(3) == end["blocks"][mode] + end["masks"][mode] == sum(panels["10"][mode]),
        "Policy panel mismatch",
    )
    require(
        0 < first(5) <= first(6)
        and first(7) > 0
        and first(8) == 0
        and 0 < first(9) < 1
        and first(12) > 0
        and first(13) > 0,
        "Rate or resource mismatch",
    )


def summarize(raw):
    require(
        raw["recovered"] is True and 0 < raw["start"] < raw["fired"] < raw["resolved"],
        "Missing alert transition",
    )
    plan = [
        (m, n)
        for i in range(ROUNDS)
        for n in LEVELS
        for m in (MODES if i % 2 == 0 else MODES[::-1])
    ]
    require([(r["mode"], r["workers"]) for r in raw["runs"]] == plan, "Unexpected load plan")
    require(
        [(r["mode"], r["workers"]) for r in raw["warmup"]] == [(m, 1) for m in MODES],
        "Missing warm-up",
    )
    for group, count in [(raw["warmup"], 8), (raw["runs"], REQUESTS)]:
        for r in group:
            check_samples(r["samples"], [200] * count)
            require(
                type(r["wall_ns"]) is int
                and r["wall_ns"] >= max(s[1] for s in r["samples"])
                and sum(s[1] for s in r["samples"]) <= r["workers"] * r["wall_ns"],
                "Invalid makespan",
            )
    results = []
    total = 0
    for mode in MODES:
        hybrid = int(mode == "hybrid")
        check_samples(raw["policy"][mode], [s for _, s in MARKERS] * 2 + [403] * hybrid)
        ok = ROUNDS * len(LEVELS) * REQUESTS + 8 + 2
        blocks = 4 + hybrid
        expected = dict(
            ok=ok,
            rejected=blocks,
            failures=0,
            histogram=ok + blocks,
            blocks=blocks,
            masks=2,
            nemo=hybrid,
        )
        for key, n in expected.items():
            start = raw["before"][key][mode]
            end = raw["after"][key][mode]
            require(0 <= start <= end and end - start == n, "Scrape mismatch: " + key)
        validate_panels(raw, mode)
        total += ok + blocks
        for workers in LEVELS:
            runs = [r for r in raw["runs"] if r["mode"] == mode and r["workers"] == workers]
            values = [ns for r in runs for _, ns in r["samples"]]
            results.append(
                dict(
                    mode=mode,
                    workers=workers,
                    count=len(values),
                    rps=round(len(values) * 1e9 / sum(r["wall_ns"] for r in runs), 2),
                    p50_ms=percentile(values, 50),
                    p95_ms=percentile(values, 95),
                    p99_ms=percentile(values, 99),
                )
            )
    return dict(requests=total, panels=len(raw["panels"]), recovered=True, results=results)


def receipt(raw, source):
    summary = summarize(raw)
    return dict(
        schema=1, source=source, raw=raw, summary=summary, sha256=digest([source, raw, summary])
    )


def verify(data, commit=None, tree=None):
    source = data["source"]
    if commit is not None:
        require(source["commit"] == commit and source["tree"] == tree, "Wrong source")
    require(data == receipt(data["raw"], source), "Invalid evidence")
    return data["summary"]


if __name__ == "__main__":
    import sys

    print(json.dumps(verify(json.loads(Path(sys.argv[1]).read_bytes())), indent=2))
