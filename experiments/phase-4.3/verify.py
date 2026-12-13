"""Check the frozen evidence from the repository root, offline."""

import hashlib
import json
from pathlib import Path


def check(ok, label):
    if not ok:
        raise ValueError(label)


root = Path(__file__).resolve().parent
manifest = json.loads((root / "manifest.json").read_text())
files = {"arm64.json", "linux.json", "faults.json", "regression.json"}
check(manifest["schema"] == 1 and set(manifest["files"]) == files, "schema or file list")
check({p.name for p in root.glob("*.json")} == files | {"manifest.json"}, "unexpected data")
data = {}
for name in files:
    raw = (root / name).read_bytes()
    check(hashlib.sha256(raw).hexdigest() == manifest["files"][name], name)
    data[name] = json.loads(raw)

linux = data["linux.json"]
run = linux["run"]
check(run["event"] == "pull_request" and run["conclusion"] == "success", "event")
check(len(run["jobs"]) == 6 and all(j["conclusion"] == "success" for j in run["jobs"]), "jobs")
ident = linux["docker"]["details"]["identity"]
check(ident["run"] == str(run["databaseId"]) and ident["attempt"] == str(run["attempt"]), "run")
check(sorted(p["role"] for p in linux["python"]) == ["default", "enhanced", "fast"], "roles")
for p in linux["python"]:
    check(
        all(p[k] == ident[k] for k in ("checkout", "tree", "run", "attempt")), "Python identity"
    )
    check(p["counts"]["complete"] and p["counts"]["passed"] > 0, "Python checks")
mac = data["arm64.json"]
check(mac["docker"]["details"]["identity"]["checkout"] == run["headSha"], "PR head")
for obj, platform in ((linux, "linux/amd64"), (mac, "linux/arm64")):
    details = obj["docker"]["details"]
    check(details["identity"]["tree"] == ident["tree"], "tree")
    rows = details["rows"]
    check([r["target"] for r in rows] == ["native", "hybrid", "evaluation"] * 2, "targets")
    for r in rows:
        check(r["cleaned"] and r["status"] == "PASS" and r["platform"] == platform, "build")
        check(r["source_commit"] == details["identity"]["checkout"], "revision")
    for a, b in zip(rows[:3], rows[3:], strict=True):
        for key in ("dependencies_sha256", "files_sha256", "inputs", "lock", "config"):
            check(a[key] == b[key], key)
diag = mac["diagnostic"]
check(len(diag) == 6, "diagnostic")
for i in range(0, 6, 2):
    check(diag[i]["arm_id"] == diag[i + 1]["arm_id"], "ARM platform identity")
faults = data["faults.json"]
for stage in ("build/load", "inspect"):
    first, *rest = faults[stage]["details"]["rows"]
    check(faults[stage]["code"] and first["cleaned"] and first["step"] == stage, stage)
    check(all(r["status"] == "NOT_TESTED" for r in rest), "downstream")
check(faults["recovery"]["status"] == "PASS", "recovery")
for k in ("fixed_history", "current"):
    checks = data["regression.json"][k]
    check(len(checks) == 18 and all(r["status"] == "PASS" for r in checks), k)
print("PASS: Phase 4.3 evidence")
