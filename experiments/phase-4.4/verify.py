"""Offline verification of the Phase 4.4 tool snapshot. Run without -O."""

import hashlib
import json
import re
from pathlib import Path

if not __debug__:
    raise SystemExit("Assertions required")
ROOT = Path(__file__).resolve().parent
FILES = {
    "linux.json",
    "arm64.json",
    "failure-recovery.json",
    "regression.json",
    "README.md",
    "verify.py",
}
TARGETS = ["native", "hybrid", "evaluation"]
MODES = {"native": ["native"], "hybrid": ["hybrid"], "dual": ["native", "hybrid"]}
BATCH = {
    "native": ["native"],
    "hybrid": ["hybrid"],
    "first": TARGETS[:2],
    "second": TARGETS[:2],
}
BASE = "f3939e03f68a65b356c0eb8f5b590bc4677e85be"
CASES = {
    "native": "df1586b4d3466de4d2dd7c1759630c06b95afa569faf64a832fd9f2ea7c42322",
    "hybrid": "ffef1364fcf3dda9a885a97429207c79710f96935391a2a16b0c8d927aadb38f",
}
RESULTS = {
    "native": (50, 55, 0, "24f8d135d804e46d3fbec42889b2bee664ca653e43d8a647d05c54d46b88be15"),
    "hybrid": (60, 50, 100, "4b905a42e7d3ce1350343934850c29be176c80fa4adde607bb427176b7dc940a"),
}


def read(name):
    return json.loads((ROOT / name).read_bytes())


def hexid(value, size=64):
    assert re.fullmatch(rf"[a-f0-9]{{{size}}}", value)


def project(p, images, modes):
    assert p["cleaned"] is True and 0 <= p["cleanup_ms"] <= p["duration_ms"]
    assert all(
        j["oom_killed"] is False
        and type(j["exit_code"]) is int
        and j["exit_code"] == 0
        and j["duration_ms"] > 0
        for j in p["jobs"]
    )
    commands = [(j["service"], j["command"]) for j in p["jobs"]]
    if not modes:
        assert p["images"] == {
            s: images["evaluation"] for s in ("evaluation", "evaluation-reader")
        }
        expected = "validate run read run read run read read run read reproduce read".split()
        assert commands == [
            ("evaluation" if c in ("validate", "run") else "evaluation-reader", c)
            for c in expected
        ]
        assert p["retained"] is True and p["reproduced"] is True
        assert (
            p["dataset"] == "6f27470e6c9041f37e1dfa34194e14d0e3f6fc28537e01678dc7b719085d13a3"
        )
        hexid(p["manifest"])
        assert set(p["samples"]) == set(BATCH)
        ids = set()
        for group, wanted in BATCH.items():
            rows = p["samples"][group]
            assert [s["mode"] for s in rows] == wanted
            assert len({s["experiment_id"] for s in rows}) == 1
            for s in rows:
                assert s["valid"] == s["contract"] == 60
                assert (
                    s["correct"],
                    s["model_calls"],
                    s["nemo_events"],
                    s["results_sha256"],
                ) == RESULTS[s["mode"]]
                hexid(s["experiment_id"], 32)
                ids.add(s["experiment_id"])
        assert len(ids) == 4
        return ids
    gateways = {"gateway-" + m: images[m] for m in modes}
    assert p["images"] == gateways | {"integration-client": images["evaluation"]}
    assert set(p["exits"]) == set(gateways) and all(
        type(v) is int and v in (0, 143) for v in p["exits"].values()
    )
    assert set(p["ready"]) == set(modes)
    assert [q["mode"] for q in p["requests"]] == modes
    assert commands == [
        ("integration-client", m) for m in modes + (["native"] if len(modes) == 2 else [])
    ]
    assert type(p["dns"]) is int and p["dns"] == len(commands)
    if len(modes) == 2:
        assert (
            p["operations"] == ["stop", "start", "restart", "recreate"]
            and p["peer"] == "gateway-hybrid"
        )
        assert p["quota_within_window"] is (p["quota_elapsed_ms"] < 3000)
    for q in p["requests"]:
        m = q["mode"]
        ready = p["ready"][m]
        assert 0 <= ready["running_ms"] <= ready["http_ms"] <= ready["healthy_ms"]
        assert all(q[k + "_ms"] > 0 for k in ("host", "loopback", "internal"))
        expected = {
            k: v
            for v, keys in (
                (
                    200,
                    "/health /openapi.json /docs english chinese multi email identifiers "
                    "quota isolated recovered",
                ),
                (400, "malformed"),
                (401, "missing-auth"),
                (403, "input output"),
                (422, "empty missing model stream role length"),
                (429, "limited"),
            )
            for k in keys.split()
        }
        if m == "hybrid":
            expected.update({"nemo-input": 403, "nemo-output": 403})
        assert q["http"] == expected and q["cases"] == sorted(expected)
        assert q["total"] == q["matches"] == len(expected) and q["differences"] == []
        assert q["audit_groups"] == q["loopback_groups"] == len(expected) - 3
        assert q["host_sha256"] == q["loopback_sha256"] == q["internal_sha256"] == CASES[m]


def verify_run(r, platform, commit, tree):
    assert r["status"] == "PASS" and r["code"] == 0 and r["duration_ms"] > 0
    d = r["details"]
    assert (
        d["step"] == "complete"
        and d["host"]["platform"] == platform
        and d["host"]["sdk"] == "0.25.0"
    )
    assert d["identity"]["checkout"] == commit and d["identity"]["tree"] == tree
    hexid(d["config"])
    assert set(d["sources"]) == {
        "compose.yaml",
        "config/docker/runtime.yaml",
        "integration/compose/client.py",
        "scripts/docker/parity.py",
    }
    for x in d["sources"].values():
        hexid(x)
    rows = d["rows"]
    assert [b["target"] for b in rows] == TARGETS * 2
    for i, b in enumerate(rows):
        assert (
            b["round"] == i // 3 + 1
            and b["source_commit"] == commit
            and b["platform"] == platform
        )
        assert b["cleaned"] is True and b["status"] == "PASS" and b["size_bytes"] > 0
        assert re.fullmatch("sha256:[a-f0-9]{64}", b["image_id"])
        for k in ("inputs", "lock", "config", "files_sha256", "dependencies_sha256"):
            hexid(b[k])
            assert b[k] == rows[i % 3][k]
    images = {b["target"]: b["image_id"] for b in rows[3:]}
    assert len(set(images.values())) == 3
    assert set(d["projects"]) == set(MODES) | {"volume"}
    for name, modes in MODES.items():
        project(d["projects"][name], images, modes)
    return project(d["projects"]["volume"], images, None)


def main():
    m = read("manifest.json")
    assert m["schema"] == 1 and m["base"] == BASE and m["selected_round"] == 2
    assert {x.name for x in ROOT.iterdir() if x.name != "__pycache__"} == FILES | {
        "manifest.json"
    }
    assert set(m["files"]) == FILES
    for name, digest in m["files"].items():
        p = ROOT / name
        assert (
            p.is_file()
            and not p.is_symlink()
            and hashlib.sha256(p.read_bytes()).hexdigest() == digest
        )
    tool, tree = m["tool"], m["tree"]
    for x in (tool, tree, m["merge_test"]):
        hexid(x, 40)
    linux, mac, fault, reg = [
        read(x + ".json") for x in ("linux", "arm64", "failure-recovery", "regression")
    ]
    for r in (linux, mac, fault, reg):
        assert r["schema"] == 1 and r["tool"] == tool and r["tree"] == tree
    run = linux["run"]
    assert (
        run["event"] == "pull_request"
        and run["headSha"] == tool
        and run["conclusion"] == "success"
    )
    assert len(run["jobs"]) == 6 and all(j["conclusion"] == "success" for j in run["jobs"])
    assert {j["name"].split(" / ")[-1] for j in run["jobs"]} == {
        "fast",
        "default",
        "enhanced",
        "Python Quality Gate",
        "Docker Build CI",
        "CI Quality Gate",
    }
    assert run["url"] == "https://github.com/Zykis1024/SecureLLM-Infra-Lab/actions/runs/" + str(
        run["databaseId"]
    )
    data = linux["integration"]["details"]
    for k, v in (("run", "databaseId"), ("attempt", "attempt")):
        assert data["identity"][k] == str(run[v])
    ids = verify_run(linux["integration"], "linux/amd64", m["merge_test"], tree)
    assert set(mac["runs"]) == {"workspace", "fresh", "recovery"}
    for r in mac["runs"].values():
        assert r["details"]["sources"] == data["sources"]
        assert r["details"]["rows"][0]["lock"] == data["rows"][0]["lock"]
        separate = verify_run(r, "linux/arm64", tool, tree)
        assert ids.isdisjoint(separate)
        ids.update(separate)
    assert len(fault["real"]) == 2
    for f, scenario, code in zip(
        fault["real"],
        ["stop-ready-native", "temporary-wrong-parity-digest"],
        [6, 4],
        strict=True,
    ):
        assert (
            f["scenario"] == scenario
            and f["status"] == "FAIL"
            and f["code"] == code
            and f["step"] == "native"
        )
        assert (
            f["checkout"] == tool and f["project_cleaned"] is True and f["images_cleaned"] == 6
        )
        assert f["blocked"] == ["hybrid", "dual", "volume", "receipt"]
    assert fault["recovery"] == "arm64.json#recovery"
    assert reg["before"] == [220, 802, 820] and reg["after"] == reg["fresh"] == linux[
        "passed"
    ] == [274, 856, 874]
    assert reg["special"]["test-container-ci"] == 54 and reg["special"]["test-nemo"] == 18
    assert reg["managed"] == {"verify-current": "PASS", "verify-historical": "PASS"}
    print(
        "PASS Phase 4.4",
        tool,
        "4 runs / 24 builds / 16 projects / 16 independent experiment IDs",
    )


if __name__ == "__main__":
    main()
