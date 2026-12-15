"""Join independently verified CI and rehearsal records against this checkout."""

import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.docker.images import TARGETS, inputs

from . import delivery_record as dr
from . import evidence as e
from . import versions
from .evidence import digest, need

SOURCES = (
    "compose.yaml",
    "config/docker/runtime.yaml",
    "integration/compose/client.py",
    "scripts/docker/parity.py",
)
LEGACY = {
    "4.1": "52f418079a3124fcc2c16ee0d1e506f4cf9ff24324e66bfe8fbb0212a3c376fb",
    "4.2": "113733a0ebc8a3e10b93b5141aa077137ff5af2efd55513f5cc6dd2896f0ae6c",
}


def history():
    """Use frozen hashes for pre-verifier records and run later native verifiers."""
    phases = []
    for phase, expected in LEGACY.items():
        root = Path("experiments/phase-" + phase)
        hashes = {
            f.name: digest(f.read_bytes()) for f in root.iterdir() if not f.name.startswith(".")
        }
        need(digest(e.encode(hashes)) == expected, "Historical drift " + phase)
        phases.append(phase)
    for phase in ("4.3", "4.4", "4.5", "4.6"):
        subprocess.run(
            [sys.executable, "-I", "-B", f"experiments/phase-{phase}/verify.py"],
            check=True,
            capture_output=True,
            timeout=60,
        )
        phases.append(phase)
    return {"historical": phases}


def correlate(ci, images, report):
    source = {"schema": 1, **{k: ci[k] for k in ("checkout", "tree", "run", "attempt")}}
    need(report["source"] == source and report["evidence"] == ci["manifest"], "Run mismatch")
    sources = {p: digest(Path(p).read_bytes()) for p in SOURCES}
    need(
        images["sources"] == sources and report["config"] == dr.bound(sources), "Configuration"
    )
    host = images["host"]
    need(
        report["tools"] == {k: host[k] for k in ("buildx", "compose", "server", "sdk")}
        and host["platform"] == report["platform"] == "linux/amd64",
        "Toolchain",
    )
    current = report["sets"]["b"]
    version = versions.check()["python"]
    need(version == current["candidate"]["version"], "Version")
    lock = digest(Path("uv.lock").read_bytes())
    stable = {}
    # Independent rebuilds can have different layer timestamps and image IDs.
    for target, row in zip(TARGETS, images["rows"][3:], strict=True):
        other = current["rows"][target]
        need(
            row["round"] == 2
            and row["target"] == other["target"] == target
            and row["source_commit"] == source["checkout"]
            and row["lock"] == other["lock"] == lock
            and row["inputs"] == other["inputs"] == dr.bound(inputs(target))
            and row["dependencies_sha256"] == other["dependencies"]
            and row["files_sha256"] == other["files"],
            "Content mismatch " + target,
        )
        stable[target] = dr.bound(
            {k: other[k] for k in ("lock", "inputs", "dependencies", "files")}
        )
    return dict(
        source=source,
        version=version,
        targets=stable,
        manifest=ci["manifest"],
        config=report["config"],
        platform=report["platform"],
    )


def snapshot(path, dest, limit):
    need(path.is_file() and path.absolute() == path.resolve(), "Direct archive required")
    with path.open("rb") as src:
        data = src.read(limit + 1)
    need(0 < len(data) <= limit, "Archive size")
    dest.write_bytes(data)
    return dest


def verify_pair(ci_path, dl_path, env, *, hosted=False):
    need(__debug__, "Optimized interpreter")
    for field in ("MANIFEST", "ARCHIVE", "DELIVERY_SHA256", "DELIVERY_ARCHIVE"):
        e.hexid(env[field])
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        c = snapshot(ci_path, root / "ci.zip", 6 * e.MIB)
        d = snapshot(dl_path, root / "delivery.zip", dr.LIMIT)
        ci = e.verify(c, env["MANIFEST"], archive=env["ARCHIVE"], env=env if hosted else None)
        dr.verify(d, env["DELIVERY_SHA256"], env["DELIVERY_ARCHIVE"])
        with zipfile.ZipFile(d) as z:
            report = dr.parse(z.read("delivery.json"))
        record = correlate(ci, e.parse(e.files(c)["images.json"]), report)
    return record | dict(
        delivery=env["DELIVERY_SHA256"],
        archive=env["ARCHIVE"],
        delivery_archive=env["DELIVERY_ARCHIVE"],
    )


def download(folder):
    paths = [f for f in folder.rglob("*") if f.is_file()]
    need(len(paths) == 1, "Expected one download")
    return paths[0]


def hosted(env):
    root = Path(env["RUNNER_TEMP"])
    result = verify_pair(
        download(root / "sl45/download"), download(root / "sl46/download"), env, hosted=True
    )
    identity = result["source"]
    token = ".".join(
        (
            identity["run"],
            identity["attempt"],
            identity["checkout"],
            result["manifest"],
            result["delivery"],
        )
    )
    with Path(env["GITHUB_OUTPUT"]).open("a") as output:
        print("acceptance=" + token, file=output)
    print("ACCEPTANCE_RECORD=" + json.dumps(result, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    need(sys.argv[1:] == ["--hosted"], "Use make ci-acceptance for local verification")
    hosted(os.environ)
