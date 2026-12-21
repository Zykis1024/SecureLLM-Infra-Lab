"""Run an isolated real Redis / HTTP experiment. Only aggregate results go to stdout."""

import hashlib
import json
import os
import platform
import secrets
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def source_digest():
    files = [
        *ROOT.joinpath("app").rglob("*.py"),
        *ROOT.joinpath("config").rglob("*.yaml"),
        *(p for p in HERE.iterdir() if p.suffix in (".py", ".yaml", ".yml", ".json")),
        *(
            ROOT / path
            for path in (
                "Dockerfile",
                ".dockerignore",
                "pyproject.toml",
                "uv.lock",
                "scripts/ops/deepseek_fixture.py",
                "deploy/observability/datasource.yaml",
                "deploy/observability/provider.yaml",
            )
        ),
    ]
    digest = hashlib.sha256()
    for file in sorted(files):
        digest.update(file.relative_to(ROOT).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(file.read_bytes()).digest())
    return digest.hexdigest()


def main():
    project = "quota-" + secrets.token_hex(6)
    keys = {
        name: secrets.token_urlsafe(32)
        for name in ("one", "two", "four", "burst", "bill", "new")
    }
    env = dict(
        os.environ,
        QUOTA_IMAGE=f"securellm-gateway:{project}",
        QUOTA_DIGESTS=json.dumps(
            {k: hashlib.sha256(v.encode()).hexdigest() for k, v in keys.items()}
        ),
    )
    compose = ["docker", "compose", "-p", project, "-f", str(HERE / "compose.yaml")]

    def run(*args, probe=False):
        result = subprocess.run(
            args,
            env=env,
            cwd=ROOT,
            check=True,
            text=True,
            timeout=360,
            stdout=subprocess.PIPE if probe else sys.stderr,
            input=json.dumps(keys) if probe else None,
        )
        if probe:
            return json.loads(result.stdout)

    def verify(mode, n=4):
        return run(
            *compose,
            "exec",
            "-T",
            "probe",
            "python",
            "-m",
            "quota_probe",
            mode,
            str(n),
            probe=True,
        )

    source = source_digest()
    run("docker", "build", "--target", "native", "-t", env["QUOTA_IMAGE"], ".")
    results = {"concurrency": 24, "limit": 100, "window_seconds": 60, "runs": []}
    try:
        run(*compose, "up", "-d", "--wait", "redis", "probe", "prometheus", "grafana")
        run(*compose, "exec", "-T", "probe", "python", "-m", "app.access.shared", "init")
        for n, name in [(1, "one"), (2, "two"), (4, "four")]:
            run(*compose, "up", "-d", "--wait", "--scale", f"gateway={n}", "gateway")
            results["runs"].append(verify(name, n))
        results["burst"] = verify("burst")
        results["accounting"] = verify("accounting")
        run(*compose, "stop", "-t", "3", "redis")
        results["outage"] = verify("down")
        start = time.monotonic()
        run(*compose, "up", "-d", "--wait", "redis")
        results["recovered"] = verify("recovered")
        results["restart_and_check_seconds"] = round(time.monotonic() - start, 3)
        results["observability"] = verify("observe")
        # Stop all ordinary writers before obtaining the final replication watermark.
        run(*compose, "stop", "-t", "3", "gateway")
        run(*compose, "up", "-d", "--wait", "standby")
        checkpoint = verify("checkpoint")
        run(*compose, "stop", "-t", "3", "redis")
        keys.update(checkpoint)
        results["promotion"] = verify("promote")
        if source_digest() != source:
            raise RuntimeError("Experiment inputs changed during the run")
        results.update(source_sha256=source, host=f"{platform.system()}-{platform.machine()}")
        print(json.dumps(results, indent=2))
    finally:
        run(*compose, "down", "-t", "3", "-v")
        run("docker", "image", "rm", env["QUOTA_IMAGE"])


if __name__ == "__main__":
    main()
