"""Local-only image management. Invoke through the preflighted Bash entry points."""

import hashlib
import json
import os
import re
import signal
import subprocess
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

TAG = "securellm-gateway:native"
SOURCE = "https://github.com/Zykis1024/SecureLLM-Infra-Lab"
OWNER = "org.opencontainers.image.source"
REV = "org.opencontainers.image.revision"
LABEL = "lab.securellm.phase32"
INPUTS = ("Dockerfile", ".dockerignore", "uv.lock", "pyproject.toml")
CONFIG = ("config/security.yaml", "config/nemo/markers.yaml")
COMMAND = (
    "python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-access-log --workers 1"
)
PROBE = """
import hashlib, json, platform, sys, os
from pathlib import Path
from importlib.metadata import distributions
import fastapi, uvicorn, yaml, pydantic, app.factory
print(json.dumps(dict(
    python_version=platform.python_version(), architecture=platform.machine(),
    packages={d.name.lower():d.version for d in distributions()},
    paths=sorted(p.name for p in Path.cwd().iterdir()),
    files={str(p):hashlib.sha256(p.read_bytes()).hexdigest()
           for base in ('app','config') for p in Path(base).rglob('*') if p.is_file()},
    uid=os.getuid(), prefix=sys.prefix)))
"""


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def inputs():
    files = [Path(s) for s in INPUTS + CONFIG] + sorted(Path("app").rglob("*.py"))
    require(Path("app/main.py") in files, "app entry")
    require(
        all(f.is_file() and not f.is_symlink() and f.resolve() == f.absolute() for f in files),
        "build inputs missing or indirect",
    )
    return {str(f): hashlib.sha256(f.read_bytes()).hexdigest() for f in files}


def git(*args):
    return subprocess.check_output(["git", *args], text=True, timeout=20).strip()


class Local:
    def __init__(self, ctx):
        self.ctx = ctx
        self.run_id = uuid4().hex
        self.label = f"{LABEL}={self.run_id}"
        self.out = Path("artifacts/phase-3.2") / self.run_id

    def save(self, name, value):
        (self.out / f"{name}.json").write_text(
            json.dumps(value, indent=2, sort_keys=True) + "\n"
        )

    def docker(self, *args, env=None, timeout=30, both=False):
        # -e NAME pulls only explicitly supplied settings from this process environment.
        child = {k: v for k, v in os.environ.items() if not k.startswith("SECURELLM_")}
        p = subprocess.run(
            ["docker", "--context", self.ctx, *args],
            capture_output=True,
            text=True,
            env={**child, **(env or {})},
            timeout=timeout,
        )
        if p.returncode:
            print("Docker operation failed:", args[0], p.returncode, file=sys.stderr)
            raise SystemExit(p.returncode)
        return (p.stdout + p.stderr if both else p.stdout).strip()

    def owned(self):
        return self.docker(
            "container", "ls", "-aq", "--no-trunc", "--filter", "label=" + self.label
        ).splitlines()

    @contextmanager
    def resources(self):
        require(not self.owned(), "run id collision")
        try:
            yield
        finally:
            failed = sys.exc_info()[0] is not None
            try:
                for cid in self.owned():
                    self.docker("container", "rm", "-f", cid)
                require(not self.owned(), "cleanup incomplete")
                print("[PASS] No remaining containers for run", self.run_id)
            except BaseException:
                print("[FAIL] Check cleanup for", self.label, file=sys.stderr)
                if not failed:
                    raise

    def protect(self, tag, revision=None):
        if self.docker("image", "ls", "-q", tag):
            labels = (
                json.loads(
                    self.docker("image", "inspect", "--format", "{{json .Config.Labels}}", tag)
                )
                or {}
            )
            require(
                labels.get(OWNER) == SOURCE
                and labels.get("lab.securellm.variant") == "native"
                and (not revision or labels.get(REV) == revision),
                "image tag conflict",
            )

    def inspect(self, ref=TAG):
        raw = json.loads(self.docker("image", "inspect", ref))[0]
        c = raw["Config"]
        labels = c["Labels"] or {}
        require(
            labels.get(OWNER) == SOURCE and labels.get("lab.securellm.variant") == "native",
            "image ownership",
        )
        require((raw["Os"], raw["Architecture"]) == ("linux", "arm64"), "image platform")
        require(
            c["Cmd"] == COMMAND.split()
            and not c.get("Entrypoint")
            and c["WorkingDir"] == "/app"
            and c["User"] == "65532:65532"
            and not c.get("Volumes")
            and sorted(c["ExposedPorts"]) == ["8000/tcp"],
            "runtime settings",
        )
        require(
            [e for e in c["Env"] if e.startswith("SECURELLM_")]
            == ["SECURELLM_GUARDRAILS_MODE=native"],
            "unexpected application environment",
        )
        health = c["Healthcheck"]
        require(
            health["Test"][:3] == ["CMD", "python", "-c"]
            and "/health" in health["Test"][3]
            and health["Retries"] == 3,
            "health probe",
        )
        data = json.loads(
            self.docker(
                "run",
                "--rm",
                "--pull=never",
                "--network=none",
                "--label",
                self.label,
                raw["Id"],
                "python",
                "-c",
                PROBE,
            )
        )
        expected = {k: v for k, v in inputs().items() if k not in INPUTS}
        require(
            data["paths"] == [".venv", "app", "config", "pyproject.toml", "uv.lock"]
            and data["files"] == expected,
            "image files",
        )
        require(
            data["uid"] == 65532
            and data["python_version"].startswith("3.12.")
            and data["prefix"] == "/app/.venv"
            and data["architecture"] == "aarch64",
            "image interpreter",
        )
        packages = set(data["packages"])
        require(
            {"uvicorn", "fastapi", "pydantic", "pyyaml"} <= packages
            and not packages.intersection({"pytest", "ruff", "httpx", "nemoguardrails", "uv"}),
            "runtime packages",
        )
        result = dict(
            reference=ref,
            image_id=raw["Id"],
            source_commit=labels[REV],
            os=raw["Os"],
            architecture=raw["Architecture"],
            image_size_bytes=raw["Size"],
            layer_count=len(raw["RootFS"]["Layers"]),
            user=c["User"],
            workdir=c["WorkingDir"],
            cmd=c["Cmd"],
            healthcheck=health,
            ports=sorted(c["ExposedPorts"]),
            runtime=data,
        )
        self.save("image-inspection", result)
        print(
            "[PASS]",
            ref,
            raw["Id"],
            raw["Size"],
            "bytes",
            data["python_version"],
            data["packages"],
        )
        return result

    def build(self):
        hashes = inputs()
        require(not git("status", "--porcelain"), "clean checkout required")
        rev = git("rev-parse", "HEAD")
        require(
            set(git("ls-files", "--", *hashes).splitlines()) == set(hashes), "untracked input"
        )
        version = f"{TAG}-{rev[:12]}"
        self.protect(TAG)
        self.protect(version, rev)
        dockerfile = Path("Dockerfile").read_text()
        base, digest = dockerfile.split()[1].split("@")
        uv = re.search(r"from=(ghcr.io/astral-sh/uv:[^,]+)", dockerfile)[1]
        builder = self.docker("buildx", "inspect", self.ctx)
        kit = re.search(r"BuildKit version:\s+(\S+)", builder)[1]
        values = []
        # Export only approved inputs, even if a developer has ignored local files.
        with TemporaryDirectory() as scratch:
            for name, sha in hashes.items():
                content = Path(name).read_bytes()
                require(hashlib.sha256(content).hexdigest() == sha, "input changed")
                target = Path(scratch) / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
            for i in range(2):
                start = monotonic()
                output = self.docker(
                    "buildx",
                    "build",
                    "--builder",
                    self.ctx,
                    "--platform",
                    "linux/arm64",
                    "--load",
                    "--progress=plain",
                    "--label",
                    f"{OWNER}={SOURCE}",
                    "--label",
                    f"{REV}={rev}",
                    "--label",
                    "lab.securellm.variant=native",
                    "-t",
                    version,
                    scratch,
                    timeout=600,
                    both=True,
                )
                elapsed = round(monotonic() - start, 3)
                iid = self.docker("image", "inspect", "--format", "{{.Id}}", version)
                values.append(
                    dict(
                        attempt=i + 1,
                        duration_seconds=elapsed,
                        image_id=iid,
                        exit_code=0,
                        cached_steps=output.count(" CACHED"),
                    )
                )
                print(values[-1], flush=True)
        result = self.inspect(version)
        require(
            result["source_commit"] == rev
            and hashes == inputs()
            and not git("status", "--porcelain"),
            "build drift",
        )
        self.protect(TAG)
        self.docker("tag", result["image_id"], TAG)
        require(
            self.docker("image", "inspect", "--format", "{{.Id}}", TAG) == result["image_id"],
            "alias mismatch",
        )
        self.save(
            "build-manifest",
            dict(
                schema_version="1.0",
                phase="3.2",
                source_commit=rev,
                built_at=datetime.now(UTC).isoformat(),
                working_tree_clean=True,
                driver="docker",
                buildkit=kit,
                build_platform="linux/arm64",
                base_image=base,
                base_image_digest=digest,
                uv_image=uv,
                uv_version=uv.split(":")[1].split("@")[0],
                input_sha256=hashes,
                context_file_bytes=sum(Path(n).stat().st_size for n in hashes),
                python_version=result["runtime"]["python_version"],
                image_id=result["image_id"],
                image_size_bytes=result["image_size_bytes"],
                layer_count=result["layer_count"],
                references=[version, TAG],
                published_registry_digest=None,
                builds=values,
            ),
        )


def interrupt(signum, frame):
    raise SystemExit(128 + signum)


def main():
    if not __debug__:
        raise RuntimeError("Verification requires assertions")
    signal.signal(signal.SIGTERM, interrupt)
    signal.signal(signal.SIGINT, interrupt)
    ctx, action = sys.argv[1:]
    require(ctx in {"desktop-linux", "default"}, "context")
    lab = Local(ctx)
    lab.out.mkdir(mode=0o700, parents=True)
    print("Evidence:", lab.out, flush=True)
    with lab.resources():
        if action == "build":
            lab.build()
        elif action == "inspect":
            lab.inspect()
        elif action == "test":
            from .runtime import validate

            validate(lab, lab.inspect()["image_id"])
        else:
            raise SystemExit(2)


if __name__ == "__main__":
    try:
        main()
    except subprocess.TimeoutExpired:
        print("[FAIL] operation timed out", file=sys.stderr)
        sys.exit(124)
    except Exception as exc:
        # Report locations, never response bodies, process arguments or environment values.
        import traceback

        for frame in traceback.extract_tb(exc.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        print("[FAIL]", type(exc).__name__, file=sys.stderr)
        sys.exit(1)
