"""Check the compact, reviewed A/B observations offline with CPython 3.12."""

import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILES = {"README.md", "verify.py"} | {
    n + ".json"
    for n in (
        "baseline regression cache-comparison "
        "artifact-roundtrip build-evidence failure-recovery"
    ).split()
}
HEAD = "ed5f02108e63e0c6ba7eee570e8185610d69abc4"
BASE = "6e989d1712ffaac875db3ad2389ca3bbb8ab881a"
TREE = "e15da52b416787b8a623daa0e0ed948fdd40ce87"
TARGETS = ["native", "hybrid", "evaluation"]
LABELS = ["cold", "warm"]


def unique(items):
    assert len(dict(items)) == len(items)
    return dict(items)


def read(name):
    return json.loads((ROOT / (name + ".json")).read_bytes(), object_pairs_hook=unique)


def check():
    assert {p.name for p in ROOT.iterdir()} == FILES | {"manifest.json"}
    assert all(
        p.is_file() and not p.is_symlink() and p.stat().st_nlink == 1 for p in ROOT.iterdir()
    )
    m = read("manifest")
    assert m["schema"] == 1 and m["tool"] == HEAD and set(m["files"]) == FILES
    for k in FILES:
        assert m["files"][k] == sha256((ROOT / k).read_bytes()).hexdigest()
    base = read("baseline")
    assert base["base"] == BASE and base["remote_caches_before"] == 0
    reg = read("regression")
    assert reg["head"] == HEAD and reg["tests"]["test-ci-evidence"] == 72
    assert {"PASS verify-current", "PASS verify-historical"} <= set(
        reg["current_and_historical"]
    )
    assert (
        reg["independent"] == ["PASS setup-all", "PASS ci-full"]
        and "PASS ci-full" in reg["checks"]
    )
    assert set(reg["mac"]) == {"fixed.mac", "fixed.fresh.mac"}
    for mac in reg["mac"].values():
        assert (
            mac["checkout"] == HEAD
            and mac["platform"] == "linux/arm64"
            and mac["checks"][-1] == "PASS ci-container-integration"
        )
    bad = read("failure-recovery")
    assert bad["early"]["conclusion"] == "failure" and bad["repair"] == HEAD
    assert bad["repacked"] == bad["cold_recovery"] == "PASS"
    assert set(bad["controlled"]) == set(
        "byte missing rehash wrong_transport extra cross_attempt".split()
    )
    assert bad["controlled"]["rehash"] == "AssertionError"
    comp = read("cache-comparison")
    art = read("artifact-roundtrip")
    build = read("build-evidence")
    runs = comp["runs"]
    assert set(runs) == set(build) == set(art) == set(LABELS) and comp["pairs"] == 1
    jobs = set()
    for number, label in enumerate(LABELS, 1):
        r = runs[label]
        run = r["run"]
        assert (
            run["attempt"] == number
            and run["headSha"] == HEAD
            and run["conclusion"] == "success"
        )
        assert r["host"]["platform"] == "linux/amd64"
        assert set(r["jobs"]) == {
            "check / " + n for n in ["fast", "default", "enhanced", "Python Quality Gate"]
        } | {"Evidence Verification", "Docker Build CI", "CI Quality Gate"}
        jobs.update(j["job"] for j in r["jobs"].values())
        assert (
            r["metrics"]["wall_s"]
            == (
                datetime.fromisoformat(run["updatedAt"])
                - datetime.fromisoformat(run["startedAt"])
            ).total_seconds()
            > 0
        )
        c = r["cache"]
        assert c["zone"] == "trial-20" and c["buildkit"]["removed"] is True
        assert {o["key"] for o in r["objects"]} == {c["wheel"], c["layer"]}
        assert all(
            o["ref"] == "refs/pull/20/merge" and o["size_in_bytes"] > 0 for o in r["objects"]
        )
        for backend in ["uv", "buildkit"]:
            assert c[backend]["restore"] == ("miss" if number == 1 else "exact")
            assert c[backend]["consumed"] is (number == 2)
        a = art[label]
        p = a["receipt"]
        x = a["platform"]
        assert p["run"] == str(run["databaseId"]) == "49070704713" and p["attempt"] == str(
            number
        )
        assert p["pr"] == dict(base=BASE, head=HEAD, number="20") and p["tree"] == TREE
        assert p["repo"] == "Zykis1024/SecureLLM-Infra-Lab" and p["event"] == "pull_request"
        assert a["offline"] == "PASS" and p["archive"] == a["download_sha256"] == x[
            "digest"
        ].removeprefix("sha256:")
        assert p["manifest"] == a["manifest_sha256"] and str(x["id"]) == p["artifact"]
        assert x["name"] == p["name"] == "sl45-v1-49070704713-" + str(number)
        assert set(a["files"]) == {"summary.md"} | {
            k + ".json" for k in "cache images integration evaluation python timings".split()
        }
        identity = {
            k: p[k]
            for k in "repo repository_id workflow event run attempt checkout tree pr".split()
        }
        original = dict(schema=1, role="execution", identity=identity, files=a["files"])
        assert (
            sha256(
                json.dumps(original, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            == p["manifest"]
        )
        b = build[label]
        assert (
            b["selected_round"] == 2
            and b["checkout"] == p["checkout"]
            and b["tree"] == TREE
            and b["attempt"] == p["attempt"]
        )
        assert b["roles"] == dict(fast=346, default=928, enhanced=946)
        assert (
            b["paired"]["historical_match"]
            and b["paired"]["modes"]["hybrid"]["sdk_events"] == 100
        )
        rows = b["rows"]
        assert [z["target"] for z in rows] == TARGETS * 2
        for idx, z in enumerate(rows):
            assert z["round"] == idx // 3 + 1 and z["cleaned"] is True and z["status"] == "PASS"
            assert z["lock"] == p["lock"] and re.fullmatch("sha256:[0-9a-f]{64}", z["image_id"])
            for k in ["inputs", "config", "files_sha256", "dependencies_sha256"]:
                assert z[k] == rows[idx % 3][k]
        assert [row["image_id"] for row in rows[3:]] == p["images"] and len(
            set(p["images"])
        ) == 3
        n, h, e = p["images"]
        assert b["reproduced"] and b["operations"] == ["stop", "start", "restart", "recreate"]
        groups = b["projects"]
        assert set(groups) == {"dual", "native", "hybrid", "volume"}
        for k, v in groups.items():
            assert v["cleaned"] is True and v["duration_ms"] >= v["cleanup_ms"] >= 0
            if k == "volume":
                assert v["images"] == {"evaluation": e, "evaluation-reader": e}
                continue
            modes = ["native", "hybrid"] if k == "dual" else [k]
            assert v["images"] == {"integration-client": e} | {
                "gateway-" + mode: n if mode == "native" else h for mode in modes
            }
            assert v["requests"] == [
                [mode, 22, 19] if mode == "native" else [mode, 24, 21] for mode in modes
            ]
    assert len(jobs) == 14
    for field in ["artifact", "manifest", "archive"]:
        assert art["cold"]["receipt"][field] != art["warm"]["receipt"][field]
    assert art["cold"]["receipt"]["checkout"] == art["warm"]["receipt"]["checkout"]
    assert {x["id"] for x in runs["cold"]["objects"]} == {
        x["id"] for x in runs["warm"]["objects"]
    }
    for k, v in runs["cold"]["metrics"].items():
        delta = runs["warm"]["metrics"][k] - v
        assert comp["comparison"][k] == {
            "delta": round(delta, 3),
            "percent": round(delta * 100 / v, 2) if v else None,
        }


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    check()
    print("PASS Phase 4.5: A/B reuse, receipts, round two and recovery")
