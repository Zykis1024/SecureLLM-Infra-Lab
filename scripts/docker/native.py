"""Local-only image management. Invoke through the preflighted Bash entry points."""

import json
import os
import re
import signal
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from .images import (
    DIGEST,
    INPUTS,
    OWNER,
    REV,
    SOURCE,
    TARGETS,
    VARIANT,
    Build,
    encoded,
    inputs,
    require,
    sha,
    tag,
)

TAG = tag("native")
LABEL = "lab.securellm.phase33"
COMMAND = (
    "python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-access-log --workers 1"
)
PROBE = """
import hashlib, json, platform, sys, os
from pathlib import Path
from importlib.metadata import distributions
import fastapi, uvicorn, yaml, pydantic, app.factory, shutil
if "nemoguardrails" in {d.name.lower() for d in distributions()}:
    from app.security.nemo import NemoAdapter
    import asyncio
    async def check():
        rail=NemoAdapter()
        await rail.startup()
        assert rail.ready
        await rail.shutdown()
    asyncio.run(check())
batch=Path("evaluation").exists()
if batch:
    from evaluation.source import image_source
    source=image_source()
def bytes_under(folder):
    return sum(p.stat().st_size for p in Path(folder).rglob("*")
               if p.is_file() and not p.is_symlink())

print(json.dumps(dict(
    python_version=platform.python_version(), architecture=platform.machine(),
    packages={d.name.lower():d.version for d in distributions()},
    source=source if batch else None, uv=bool(shutil.which("uv")),
    bytes={x:bytes_under(x) for x in (".venv","app","config","datasets","evaluation")},
    paths=sorted(p.name for p in Path.cwd().iterdir()),
    files={str(p):hashlib.sha256(p.read_bytes()).hexdigest()
           for base in ('app','config','datasets','evaluation')
           for p in Path(base).rglob('*') if p.is_file()},
    uid=os.getuid(), prefix=sys.prefix)))
"""


class Local:
    profile = None
    stop_seconds = 10

    def __init__(self, ctx, target="native"):
        self.target = target
        self.ctx = ctx
        self.run_id = uuid4().hex
        self.label = f"{LABEL}={self.run_id}"
        self.out = Path("artifacts/phase-3.3") / self.run_id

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
                and labels.get(VARIANT) == self.target
                and (
                    not revision
                    or (labels.get(REV) or labels.get("lab.securellm.parent")) == revision
                ),
                "image tag conflict",
            )

    def inspect(self, ref=None):
        ref = ref or tag(self.target)
        self.protect(ref)
        raw = json.loads(self.docker("image", "inspect", ref))[0]
        c = raw["Config"]
        labels = c["Labels"]
        files = inputs(self.target)
        require(
            labels[OWNER] == SOURCE
            and labels[VARIANT] == self.target
            and labels[DIGEST] == sha(encoded(files))
            and re.fullmatch("[a-f0-9]{40}", labels[REV]),
            "image origin or input drift",
        )
        require((raw["Os"], raw["Architecture"]) == ("linux", "arm64"), "platform")
        require(
            c["User"] == "65532:65532" and c["WorkingDir"] == "/app" and not c.get("Volumes"),
            "runtime",
        )
        batch = self.target == "evaluation"
        health = c.get("Healthcheck")
        ports = sorted(c.get("ExposedPorts") or {})
        settings = [x for x in c["Env"] if x.startswith("SECURELLM_")]
        if batch:
            require(
                not health
                and not ports
                and not settings
                and c["Cmd"] == ["--help"]
                and c["Entrypoint"] == ["python", "-m", "evaluation"],
                "batch contract",
            )
        else:
            require(
                c["Cmd"] == COMMAND.split()
                and not c.get("Entrypoint")
                and ports == ["8000/tcp"]
                and settings == ["SECURELLM_GUARDRAILS_MODE=" + self.target]
                and health["Test"][:3] == ["CMD", "python", "-c"]
                and "/health" in health["Test"][3]
                and health["Retries"] == 3,
                "gateway contract",
            )
        data = json.loads(
            self.docker(
                "run",
                "--rm",
                "--pull=never",
                "--network=none",
                "--memory",
                "1g",
                "--cpus",
                "1",
                "--label",
                self.label,
                "--entrypoint",
                "python",
                raw["Id"],
                "-c",
                PROBE,
                timeout=60,
            )
        )
        expected = {k: v for k, v in files.items() if k not in INPUTS}
        paths = {".venv", "app", "config"}
        if batch:
            paths.update(("datasets", "evaluation", "uv.lock"))
            require(
                data["source"]["git_commit"] == labels[REV]
                and data["source"]["build_inputs_sha256"] == labels[DIGEST],
                "source record",
            )
        require(set(data["paths"]) == paths and data["files"] == expected, "image files")
        require(
            data["uid"] == 65532
            and data["python_version"].startswith("3.12.")
            and data["prefix"] == "/app/.venv"
            and data["architecture"] == "aarch64"
            and not data["uv"],
            "interpreter",
        )
        packages = data["packages"]
        require(
            {"uvicorn", "fastapi", "pydantic", "pyyaml"} <= packages.keys()
            and not {"pytest", "ruff", "uv"}.intersection(packages),
            "packages",
        )
        if self.target == "native":
            require(
                "httpx" in packages and "nemoguardrails" not in packages, "native isolation"
            )
        else:
            require(packages["nemoguardrails"] == "0.25.0", "SDK")
        if batch:
            require("httpx" in packages, "batch dependencies")
        result = dict(
            target=self.target,
            reference=ref,
            image_id=raw["Id"],
            source_commit=labels[REV],
            os=raw["Os"],
            architecture=raw["Architecture"],
            image_size_bytes=raw["Size"],
            layers=raw["RootFS"]["Layers"],
            user=c["User"],
            workdir=c["WorkingDir"],
            cmd=c["Cmd"],
            entrypoint=c.get("Entrypoint"),
            healthcheck=health,
            ports=ports,
            package_count=len(packages),
            runtime=data,
        )
        self.save("image-inspection", result)
        print(
            "[PASS]", self.target, raw["Id"], raw["Size"], len(packages), "packages", flush=True
        )
        return result

    def build(self):
        Build(self).deliver()

    def validate(self, image):
        if self.target == "evaluation":
            from .batch import validate
        else:
            from .runtime import validate
        validate(self, image)


def interrupt(signum, frame):
    raise SystemExit(128 + signum)


def main():
    if not __debug__:
        raise RuntimeError("Verification requires assertions")
    signal.signal(signal.SIGTERM, interrupt)
    signal.signal(signal.SIGINT, interrupt)
    ctx, action, target = sys.argv[1:]
    require(
        ctx in {"desktop-linux", "default"} and target in (*TARGETS, "all"), "context/target"
    )
    for choice in TARGETS if target == "all" else (target,):
        lab = Local(ctx, choice)
        lab.out.mkdir(mode=0o700, parents=True)
        print(choice, "Evidence:", lab.out, flush=True)
        with lab.resources():
            if action == "build":
                lab.build()
            elif action == "inspect":
                lab.inspect()
            elif action == "test":
                lab.validate(lab.inspect()["image_id"])
            elif action in ("benchmark", "reproduce"):
                from .benchmark import measure

                measure(lab, action)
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
