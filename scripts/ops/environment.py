"""Read-only prerequisite probes and pinned/local image selection."""

import os
import platform
import re
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .core import OUT, Failure, execute, require, safe
from .tasks import COMMANDS, NEMO, PY, RUFF


def docker():
    # Only affects this process and its children, like common.sh.
    if sys.platform != "darwin":
        raise Failure(
            3, "Managed Docker requires local macOS ARM64 Desktop. Use make platform."
        )
    if not shutil.which("docker"):
        os.environ["PATH"] = (
            "/Applications/Docker.app/Contents/Resources/bin:" + os.environ.get("PATH", "")
        )
    try:
        result = execute(
            [
                "/bin/bash",
                "-c",
                'here="$PWD/scripts/docker"; source "$here/common.sh"; preflight; echo "$ctx"',
            ],
            90,
        )
    except Failure as e:
        raise Failure(
            3,
            "Check local Docker Desktop and run make doctor-docker.",
            e.raw,
        ) from None
    ctx = result.splitlines()[-1]
    require(ctx in ("desktop-linux", "default"), "Unsupported Docker context", 3)
    return ctx, result


def images(ctx, op):
    from scripts.docker import compose_config as cfg
    from scripts.docker.hardening import Run
    from scripts.docker.images import TARGETS, Build, encoded, inputs, sha

    data = []
    targets = (op.split("-")[1],) if op.startswith(("build-", "inspect-")) else TARGETS
    for name in targets:
        lab = Run(ctx, name, "hardened")
        m = cfg.HISTORY[name]
        ref = m["versioned_reference"]
        digest = sha(encoded(inputs(name)))
        if op == "images":
            actual = lab.docker("image", "ls", "--no-trunc", "-q", ref)
            data.append(
                dict(
                    target=name,
                    reference=ref,
                    available=bool(actual),
                    id=actual or None,
                    matches=actual == m["image_id"] and digest == m["inputs_digest"],
                    expected_source=m["source_commit"],
                    input_digest=digest,
                )
            )
            continue
        lab.out = safe(OUT / lab.run_id)
        lab.out.mkdir(parents=True, mode=0o700)
        with lab.resources(), TemporaryDirectory(dir=lab.out) as folder:
            lab.stage = Path(folder)
            if op == "dev-check":
                build = Build(lab)
                with build.temporary() as temp:
                    build.stage(lab.stage)
                    build.make(lab.stage, temp, "development")
                    build.verify_source()
                    info = lab.inspect(temp)
                    lab.image = info["image_id"]
                    lab.validate(lab.image)
                    build.verify_source()
                status = "BUILT_AND_TESTED_TEMPORARILY"
            else:
                require(
                    digest == m["inputs_digest"]
                    and lab.docker("image", "ls", "--no-trunc", "-q", ref) == m["image_id"],
                    "Pinned artifact missing or changed. Use dev-check for current source.",
                    3,
                )
                info = lab.inspect(ref)
                require(
                    info["image_id"] == m["image_id"]
                    and info["source_commit"] == m["source_commit"],
                    "Wrong pinned image",
                )
                status = "REUSED" if op.startswith("build") else "INSPECTED"
            data.append(
                {
                    **{
                        k: info[k]
                        for k in (
                            "target",
                            "image_id",
                            "source_commit",
                            "architecture",
                            "os",
                            "image_size_bytes",
                            "package_count",
                        )
                    },
                    "python": info["runtime"]["python_version"],
                    "input_digest": digest,
                    "result": status,
                    "reference": ref if op != "dev-check" else "temporary",
                }
            )
    return data


def version(args):
    text = execute(args)
    match = re.search(r"\d+\.\d+[\d.]*", text)
    return match[0] if match else "unknown"


def doctor(op):
    info = dict(
        system=platform.system(),
        os=platform.mac_ver()[0] or platform.release(),
        machine=platform.machine(),
        cpus=os.cpu_count(),
        free_bytes=shutil.disk_usage(".").free,
        python=platform.python_version(),
        directory="repository root",
    )
    missing = []

    def probe(label, fn, required=True):
        try:
            info[label] = fn()
        except (Failure, OSError, RuntimeError, ImportError, SystemExit, ValueError):
            info[label] = "UNAVAILABLE"
            if required:
                missing.append(label)

    if sys.platform == "darwin":
        probe("ram_bytes", lambda: int(execute(["/usr/sbin/sysctl", "-n", "hw.memsize"])))
    for tool in ("make", "bash", "git", "uv"):
        probe(tool, lambda tool=tool: version([tool, "--version"]))
    probe("commit", lambda: execute(["git", "rev-parse", "HEAD"]))
    probe("branch", lambda: execute(["git", "branch", "--show-current"]))
    probe("clean", lambda: not bool(execute(["git", "status", "--porcelain"])))
    if op not in ("doctor-docker", "version"):
        for label, cmd in {
            "ruff": [RUFF, "--version"],
            "pytest": [PY, "-m", "pytest", "--version"],
            "default": [PY, "--version"],
            "enhanced": [NEMO, "--version"],
            "nemo": [
                NEMO,
                "-c",
                "from importlib.metadata import version;print(version('nemoguardrails'))",
            ],
        }.items():
            probe(label, lambda cmd=cmd: version(cmd))
        for k in ("lock", "deps", "deps-nemo"):
            probe(k, lambda k=k: execute(COMMANDS[k]) is not None)
    if op not in ("doctor-python", "version"):
        info["files"] = {
            p: Path(p).is_file()
            for p in ("Dockerfile", "compose.yaml", "config/docker/runtime.yaml")
        }
        if not all(info["files"].values()):
            missing.append("project inputs")

        def desktop():
            ctx, raw = docker()
            info["context"] = ctx
            info["manual_record"] = Path("artifacts/phase-3.5/manual.json").exists()
            info["engine"] = [
                line
                for line in raw.splitlines()
                if line.startswith(
                    (
                        "CLI ",
                        "CPUs ",
                        "Docker Compose ",
                        "github.com/docker/buildx ",
                        "BuildKit version:",
                    )
                )
            ]
            info["images"] = images(ctx, "images")
            if not all(row["matches"] for row in info["images"]):
                missing.append("pinned images")
            if op == "diagnose":
                from .services import manage

                probe("manual", lambda: manage(ctx, "status", 0))
            return "PASS"

        probe("docker", desktop)
    if missing:
        err = Failure(
            3, "Missing prerequisites. Check setup-all, local Desktop or image provenance."
        )
        err.details = dict(info, missing=missing)
        raise err
    return info
