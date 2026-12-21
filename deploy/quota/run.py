"""Run an isolated real Redis / HTTP experiment. Only aggregate results go to stdout."""

import hashlib
import json
import os
import platform
import secrets
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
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


def experiment(node=None, restore=None):
    project = "quota-" + secrets.token_hex(6)
    keys = {
        name: secrets.token_urlsafe(32)
        for name in ("one", "two", "four", "burst", "bill", "new")
    }
    env = dict(
        os.environ,
        QUOTA_WRITER="redis",
        QUOTA_WINDOW="3600" if node else "60",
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

    def output(*args):
        return subprocess.check_output(args, env=env, cwd=ROOT, text=True, timeout=30).strip()

    def supervise(container):
        # The Docker daemon is the exclusive fence in this disposable Compose project.
        if output("docker", "wait", container) != "137":
            raise RuntimeError("unexpected writer exit")
        info = json.loads(output("docker", "inspect", container))[0]
        labels = info["Config"]["Labels"]
        if (
            info["Id"] != container
            or labels["com.docker.compose.project"] != project
            or labels["com.docker.compose.service"] != "redis"
            or info["State"]["Status"] != "exited"
            or info["HostConfig"]["RestartPolicy"]["Name"] not in ("", "no")
        ):
            raise RuntimeError("writer not fenced")
        run("docker", "rm", container)
        if output(*compose, "ps", "-aq", "redis"):
            raise RuntimeError("unexpected replacement")
        results["closed"] = verify("down")
        results["promotion"] = verify("promote")
        env["QUOTA_WRITER"] = "standby"
        run(*compose, "up", "-d", "--wait", "--no-deps", "--scale", "gateway=4", "gateway")
        results["rerouted"] = verify("rerouted")

    source = source_digest()
    run("docker", "build", "--target", "native", "-t", env["QUOTA_IMAGE"], ".")
    results = {"concurrency": 24, "limit": 100, "window_seconds": 60, "runs": []}
    try:
        if node:
            keys.update(node=node, restore=restore)
            run(*compose, "up", "-d", "--wait", "redis", "probe")
            run(*compose, "exec", "-T", "probe", "python", "-m", "app.access.shared", "init")
            results = verify("import", 0)
            for cycle in range(1 if restore else 3):
                run(*compose, "up", "-d", "--wait", "--scale", "gateway=2", "gateway")
                keys["cycle"] = cycle
                verify("active", 2)
                victim = output(*compose, "ps", "-q", "gateway").splitlines()
                if len(victim) != 2:
                    raise RuntimeError("missing gateway")
                run("docker", "kill", "--signal", "KILL", victim[0])
                results = verify("survivor", 1)
            run(*compose, "stop", "-t", "3", "gateway")
            if source_digest() != source:
                raise RuntimeError("node input drift")
            return dict(results, node=node, source=source)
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
        run(*compose, "up", "-d", "--wait", "standby")
        container = output(*compose, "ps", "-q", "redis")
        if len(container) != 64 or not container.isalnum():
            raise RuntimeError("expected one primary")
        keys.update(verify("checkpoint"))
        with ThreadPoolExecutor(max_workers=1) as pool:
            monitor = pool.submit(supervise, container)
            started = time.monotonic()
            run("docker", "kill", "--signal", "KILL", container)
            monitor.result(timeout=180)
            results["failover_seconds"] = round(time.monotonic() - started, 3)
        if source_digest() != source:
            raise RuntimeError("Experiment inputs changed during the run")
        results.update(source_sha256=source, host=f"{platform.system()}-{platform.machine()}")
        print(json.dumps(results, indent=2))
    finally:
        run(*compose, "down", "-t", "3", "-v")
        run("docker", "image", "rm", env["QUOTA_IMAGE"])


if __name__ == "__main__":
    experiment()
