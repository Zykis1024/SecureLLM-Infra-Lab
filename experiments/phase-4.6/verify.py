"""Offline acceptance with the trusted delivery_record module."""

import hashlib
import runpy
from pathlib import Path

HERE = Path(__file__).resolve().parent
OPS = HERE.parents[1] / "scripts/ops"
PROOF = runpy.run_path(str(OPS / "delivery_record.py"))
need = PROOF["need"]
read = PROOF["read"]
names = {
    "mac.json",
    "linux.json",
    "run.json",
    "ci.json",
    "dl.json",
    "artifacts.json",
    "baseline.json",
    "regression.json",
    "README.md",
    "verify.py",
}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def verify(root=HERE):
    need(
        root.absolute() == root.resolve() and not any(p.is_symlink() for p in root.iterdir()),
        "archive location",
    )
    need({p.name for p in root.iterdir()} == names | {"manifest.json"}, "file set")
    manifest = read(root / "manifest.json")
    need(set(manifest) == names, "manifest")
    for name in names:
        path = root / name
        need(
            path.is_file()
            and path.stat().st_size <= 262144
            and manifest[name] == {"bytes": path.stat().st_size, "sha256": sha(path)},
            "file digest",
        )
    mac, linux, run, ci, dl, artifacts, base, tests = [
        read(root / (k + ".json"))
        for k in ("mac", "linux", "run", "ci", "dl", "artifacts", "baseline", "regression")
    ]
    for report in (mac, linux):
        PROOF["validate"](report)
    need(mac["platform"] == "linux/arm64" and linux["platform"] == "linux/amd64", "platform")
    need(
        base["head"] == "729ed27321671174b96c9ae7a232fac4c7eeac53"
        and base["tree"] == "a4605bd6e298b2067ca65faff4e1d66b8e33ea91"
        and base["base"] == "b9fae16cf90a4387f62a755d3f58643357711975"
        and base["refs"] == 21
        and base["ghcr"] == "BLOCKED",
        "baseline",
    )
    need(
        mac["source"] == dict(schema=1, checkout=base["head"], tree=base["tree"]), "mac source"
    )
    need(
        run["event"] == "pull_request"
        and run["head_sha"] == base["head"]
        and run["id"] == 49260817376
        and run["run_attempt"] == 1
        and run["path"] == ".github/workflows/ci.yml"
        and run["conclusion"] == "success",
        "run",
    )
    need(
        ci["pr"] == dict(number="21", head=base["head"], base=base["base"])
        and ci["repo"] == PROOF["REPO"]
        and ci["repository_id"] == "1493451478"
        and ci["workflow"] == "CI"
        and ci["event"] == run["event"]
        and ci["tree"] == base["tree"]
        and ci["run"] == str(run["id"])
        and ci["attempt"] == str(run["run_attempt"]),
        "CI origin",
    )
    need(
        dl["source"]
        == linux["source"]
        == dict(
            schema=1,
            checkout=ci["checkout"],
            tree=ci["tree"],
            run=ci["run"],
            attempt=ci["attempt"],
        )
        and dl["evidence"] == linux["evidence"] == ci["manifest"]
        and dl["digest"] == sha(root / "linux.json")
        and dl["version"] == "0.1.0",
        "receipts",
    )
    need(
        [x["id"] for x in artifacts] == [int(ci["artifact"]), int(dl["artifact"])],
        "artifact IDs",
    )
    for r, art in zip((ci, dl), artifacts, strict=True):
        need(
            art["digest"] == "sha256:" + r["archive"]
            and art["name"] == r["name"]
            and 0 < art["size_in_bytes"] < 6 * 1024**2,
            "archive binding",
        )
    jobs = {x["name"]: x for x in run["jobs"]}
    need(
        len(run["jobs"]) == 7
        and set(jobs)
        == {
            "check / fast",
            "check / default",
            "check / enhanced",
            "check / Python Quality Gate",
            "Docker Build CI",
            "Evidence Verification",
            "CI Quality Gate",
        },
        "job set",
    )
    for j in jobs.values():
        need(
            j["conclusion"] == "success"
            and all(
                s["conclusion"] == "success"
                or (
                    s["conclusion"] == "skipped"
                    and s["name"]
                    in {
                        "Diagnose unsuccessful job",
                        "Record failure",
                        "Save locked wheels",
                        "Save native dependency layers",
                        "Restore locked wheels",
                        "Restore native dependency layers",
                    }
                )
                for s in j["steps"]
            ),
            "job result",
        )
    for name in (
        "Rehearse isolated delivery and rollback",
        "Upload delivery record",
        "Verify version sets and fault recovery",
        "Require verified delivery from the same run",
    ):
        need(
            [s["conclusion"] for j in jobs.values() for s in j["steps"] if s["name"] == name]
            == ["success"],
            "delivery step",
        )
    for slot in "ab":
        for t, row in mac["sets"][slot]["rows"].items():
            other = linux["sets"][slot]["rows"][t]
            need(
                row["inputs"] == other["inputs"] and row["lock"] == other["lock"],
                "cross-platform",
            )
    need(mac["sets"]["b"]["rows"]["native"]["lock"] == ci["lock"], "lock")
    need(
        tests["counts"]
        == {"fast": 432, "default": 1014, "enhanced": 1032, "delivery": 86, "nemo": 18}
        and tests["external_publication"] == "NOT_TESTED"
        and tests["rollback_failed"] == "fixture"
        and tests["partial"] == "loopback",
        "regression",
    )
    return "PASS • two architectures, six images per platform, no external release"


if __name__ == "__main__":
    print(verify())
