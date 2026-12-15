"""Reconstruct the observed CI manifest from reviewed JSON without using GitHub."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from scripts.ops import delivery_record as dr  # noqa: E402
from scripts.ops import evidence as e  # noqa: E402
from scripts.ops import upstream  # noqa: E402
from scripts.ops.evidence import need  # noqa: E402

HEAD = "8a11fab0072fab91949fc2e94f8c03767dbc5f04"
BASE = "d6108bc12116dd3fb22946e0656cca1a4bba88b2"
TREE = "6625a5599060bc53c65a2342719a755787e009c4"
FILES = "run ci dl artifacts joint documents mac linux negative regression".split()


def verify(root=HERE):
    need(__debug__ and root.resolve() == root.absolute())
    entries = {k + ".json" for k in FILES} | {"README.md", "verify.py"}
    need({f.name for f in root.iterdir()} == entries | {"manifest.json"})
    for path in root.iterdir():
        need(not path.is_symlink() and path.is_file() and path.stat().st_size <= 262144)
    index = e.parse((root / "manifest.json").read_bytes())
    need(index == {f: e.digest((root / f).read_bytes()) for f in entries}, "Snapshot drift")
    run, ci, dl, artifacts, joint, docs, mac, linux, negative, tests = [
        e.parse((root / (k + ".json")).read_bytes()) for k in FILES
    ]
    need(
        run["id"] == 49449454097
        and run["event"] == "pull_request"
        and run["conclusion"] == "success"
        and run["head_sha"] == HEAD
        and run["run_attempt"] == 1
    )
    upstream.jobs(run["jobs"], run["run_attempt"])
    identity = {
        k: ci[k]
        for k in (
            "repo",
            "repository_id",
            "workflow",
            "event",
            "tree",
            "checkout",
            "run",
            "attempt",
            "pr",
        )
    }
    e.check_id(identity)
    need(
        identity["tree"] == TREE
        and identity["run"] == str(run["id"])
        and identity["event"] == run["event"]
        and identity["attempt"] == "1"
        and identity["pr"] == dict(number="22", head=HEAD, base=BASE)
    )
    manifest = e.digest(e.build(identity, docs)["manifest.json"])
    need(manifest == ci["manifest"] == dl["evidence"] == linux["evidence"] == joint["manifest"])
    need(e.contents(identity, docs).items() <= ci.items())
    for role, count in (("fast", 474), ("default", 1056), ("enhanced", 1074)):
        suite = docs["python"]["reports"][role]["counts"]
        need(suite["passed"] == count == tests["counts"][role] and suite["skipped"] == 0)
    need(docs["python"]["reports"]["enhanced"]["counts"]["nemo_passed"] == 18)
    for item in (mac, linux):
        dr.validate(item)
    need(
        mac["source"] == dict(schema=1, checkout=HEAD, tree=TREE)
        and mac["platform"] == "linux/arm64"
    )
    need(
        linux["source"]
        == joint["source"]
        == dl["source"]
        == dict(schema=1, checkout=ci["checkout"], tree=TREE, run=ci["run"], attempt="1")
    )
    need(e.digest((root / "linux.json").read_bytes()) == dl["digest"] == joint["delivery"])
    need(len({v["id"] for v in artifacts}) == 2)
    for art, receipt, key in zip(
        artifacts, (ci, dl), ("archive", "delivery_archive"), strict=True
    ):
        need(str(art["id"]) == receipt["artifact"] and art["name"] == receipt["name"])
        need(
            art["digest"] == "sha256:" + receipt["archive"] and receipt["archive"] == joint[key]
        )
    images = docs["images"]
    need(joint["config"] == linux["config"] == dr.bound(images["sources"]))
    need(
        joint["version"]
        == dl["version"]
        == linux["sets"]["b"]["candidate"]["version"]
        == "0.1.0"
    )
    need(joint["platform"] == linux["platform"] == "linux/amd64")
    need(
        linux["tools"] == {k: images["host"][k] for k in ("buildx", "compose", "server", "sdk")}
    )
    need(set(joint["targets"]) == set(dr.TARGETS))
    for target, row in zip(dr.TARGETS, images["rows"][3:], strict=True):
        other = linux["sets"]["b"]["rows"][target]
        content = dict(
            inputs=row["inputs"],
            lock=row["lock"],
            files=row["files_sha256"],
            dependencies=row["dependencies_sha256"],
        )
        need(row["target"] == target and row["round"] == 2 and content.items() <= other.items())
        need(joint["targets"][target] == dr.bound(content))
    failures = set(dr.TARGETS) | {
        "previous_run",
        "truncated",
        "MANIFEST",
        "ARCHIVE",
        "DELIVERY_SHA256",
        "DELIVERY_ARCHIVE",
    }
    need(negative == {"control": 0, **dict.fromkeys(failures, 2)})
    need(
        set(tests["ms"])
        == set(
            "build-current doctor-current doctor-historical verify-current "
            "verify-historical setup-all ci-full test-ci test-acceptance test-delivery "
            "test-nemo ci-history ci-container-integration delivery-rehearsal".split()
        )
    )
    need(all(e.numeric(ms) and ms > 0 for ms in tests["ms"].values()))
    need(
        tests["container"]
        == dict(
            platform="linux/arm64", builds=6, projects=["dual", "hybrid", "native", "volume"]
        )
    )
    print("PASS Phase 4.7 | 7 jobs | 3 targets | 2 architectures | 9 rejection cases")


if __name__ == "__main__":
    verify()
