"""Local-only telemetry lab. A disposable acceptance run never borrows the viewer."""

import hashlib
import json
import os
import re
import secrets
import subprocess
from pathlib import Path
from uuid import uuid4

from scripts.docker.images import inputs

from . import environment, obs_record, release
from .core import Failure, atomic, execute, require, safe

ROOT = Path("artifacts/phase-6")
CONFIG = Path("deploy/observability")
STATE = ROOT / "viewer.json"
SERVICES = {"native", "hybrid", "probe", "prometheus", "grafana"}


def external():
    refs = re.findall(
        r"^    image: (docker\.io/(?:grafana/grafana|prom/prometheus)@sha256:[a-f0-9]{64})$",
        safe(CONFIG / "compose.yaml").read_text(),
        re.M,
    )
    require(len(refs) == 2 and len({x.split("@")[0] for x in refs}) == 2, "Image pins")
    return refs


def fingerprint():
    files = [
        *CONFIG.glob("*.yaml"),
        *CONFIG.glob("*.yml"),
        CONFIG / "dashboard.json",
        Path("scripts/ops/obs_probe.py"),
    ]
    return obs_record.digest(
        inputs() | {str(p): hashlib.sha256(safe(p).read_bytes()).hexdigest() for p in files}
    )


def project(data):
    require(re.fullmatch("[a-f0-9]{32}", data["id"]), "Invalid experiment ID")
    return "sl6" + data["id"]


def docker(ctx, *args):
    return ["docker", "--context", ctx, *args]


def ensure_images(ctx):
    for ref in external():
        inspect = docker(ctx, "image", "inspect", "--format", "{{.Os}}/{{.Architecture}}", ref)
        try:
            platform = execute(inspect)
        except Failure:
            execute(docker(ctx, "pull", "--platform", "linux/arm64", ref), timeout=600)
            platform = execute(inspect)
        require(platform == "linux/arm64", "Monitoring image architecture")


class Stack:
    def __init__(self, ctx, data):
        self.ctx = ctx
        self.data = data
        self.name = project(data)
        self.argv = docker(
            ctx,
            "compose",
            "--env-file",
            "/dev/null",
            "-f",
            str(CONFIG / "compose.yaml"),
            "-p",
            self.name,
        )
        self.env = {
            "OBS_PORT": "0" if data["trial"] else "3000",
            "OBS_DIGEST": hashlib.sha256(data["key"].encode()).hexdigest(),
        }
        for mode in ("native", "hybrid"):
            ref = release.reference(mode, data["source"]["source_commit"], data["id"])
            require(ref == data["images"][mode]["versioned_reference"], "Image mismatch")
            self.env["OBS_" + mode.upper()] = ref

    def call(self, *args):
        return execute([*self.argv, *args], timeout=200, env=self.env)

    def resources(self):
        rows = {}
        for kind in ("container", "network"):
            selection = ["-a"] if kind == "container" else []
            rows[kind] = sorted(
                execute(
                    docker(
                        self.ctx,
                        kind,
                        "ls",
                        *selection,
                        "--no-trunc",
                        "-q",
                        "--filter",
                        "label=com.docker.compose.project=" + self.name,
                    )
                ).splitlines()
            )
        return rows

    def start(self):
        require(not any(self.resources().values()), "Project collision")
        try:
            self.call("up", "-d", "--wait", "--wait-timeout", "120")
            self.data["resources"] = self.resources()
            self.owned()
            self.call(
                "exec",
                "-T",
                "prometheus",
                "/bin/promtool",
                "test",
                "rules",
                "/etc/prometheus/rules.test.yml",
            )
            return self.status()
        except BaseException:
            self.down()
            raise

    def owned(self):
        resources = self.resources()
        require(
            resources == self.data["resources"]
            and len(resources["container"]) == 5
            and len(resources["network"]) == 2,
            "Stack ownership changed",
        )
        require(
            set(self.call("ps", "--all", "--services").splitlines()) == SERVICES,
            "Unexpected Compose services",
        )
        for mode in ("native", "hybrid", "probe"):
            cid = self.call("ps", "--all", "-q", mode)
            expected = self.data["images"]["native" if mode == "probe" else mode]["image_id"]
            require(
                cid in resources["container"]
                and execute(docker(self.ctx, "inspect", "--format", "{{.Image}}", cid))
                == expected,
                "Gateway or client identity changed",
            )

    def status(self):
        require(
            set(self.call("ps", "--services", "--status", "running").splitlines()) == SERVICES,
            "Check stopped services. Rebuild using obs-down and obs-up.",
        )
        port = self.call("port", "grafana", "3000")
        require(
            re.fullmatch(r"127\.0\.0\.1:\d+", port)
            and (self.data["trial"] or port == "127.0.0.1:3000"),
            "Viewer binding",
        )
        row = json.loads(self.call("exec", "-T", "probe", "python", "/probe.py", "status"))
        return dict(
            **row,
            url="http://" + port + "/d/securellm",
            commit=self.data["source"]["source_commit"],
        )

    def benchmark(self):
        self.owned()
        require(self.data["fingerprint"] == fingerprint(), "Lab inputs changed")
        client = self.call("ps", "-q", "probe")
        result = subprocess.run(
            docker(self.ctx, "exec", "-i", client, "python", "/probe.py", "bench"),
            input=self.data["key"].encode(),
            capture_output=True,
            timeout=240,
            check=False,
        )
        if result.returncode:
            code = "probe"
            for label in ("ready", "idle", "firing", "unexpected reply", "nonfinite panel"):
                if label.encode() in (result.stderr.splitlines() or [b""])[-1]:
                    code = label
            raise Failure(6, "Monitoring check failed: " + code)
        data = self.data
        source = dict(
            commit=data["source"]["source_commit"],
            tree=data["source"]["source_tree"],
            fingerprint=data["fingerprint"],
            services=external(),
            images={k: data["images"][k]["image_id"] for k in ("native", "hybrid")},
        )
        record = obs_record.receipt(json.loads(result.stdout), source)
        require(fingerprint() == source["fingerprint"], "Inputs changed during benchmark")
        path = ROOT / ("run-" + uuid4().hex + ".json")
        atomic(path, record)
        summary = obs_record.verify(
            json.loads(path.read_bytes()), source["commit"], source["tree"]
        )
        return dict(receipt=str(path), summary=summary)

    def down(self):
        self.call("down", "--timeout", "8")
        require(not any(self.resources().values()), "Incomplete Compose cleanup", 7)


def launch(ctx, trial):
    source = release.identity()
    ensure_images(ctx)
    images = {}
    data = dict(
        context=ctx,
        source=source,
        id=uuid4().hex,
        images=images,
        key=secrets.token_urlsafe(32),
        fingerprint=fingerprint(),
        trial=trial,
    )
    keep = False
    try:
        release.produce(ctx, source, data["id"], images)
        stack = Stack(ctx, data)
        status = stack.start()
        try:
            require(release.identity() == source, "Source changed")
            if trial:
                return dict(**stack.benchmark(), cleaned=True)
            atomic(STATE, data)
            keep = True
            return status
        finally:
            if not keep:
                stack.down()
    finally:
        if not keep:
            release.remove(ctx, images)


def run(op):
    require(not os.environ.get("CI"), "Local telemetry lab only")
    ctx, _ = environment.docker()
    if op == "obs-prepare":
        ensure_images(ctx)
        return dict(images=external())
    if op == "obs-verify":
        return launch(ctx, True)
    if not safe(STATE).exists():
        if op == "obs-down":
            return dict(active=False)
        require(op == "obs-up", "Run make obs-up first", 3)
        return launch(ctx, False)
    data = json.loads(STATE.read_bytes())
    require(data["context"] == ctx and data["trial"] is False, "Viewer context changed")
    release.validate(dict(data, schema=1, mode="current", release=data["id"]), ctx, False)
    stack = Stack(ctx, data)
    stack.owned()
    if op == "obs-down":
        stack.down()
        release.remove(ctx, data["images"])
        STATE.unlink()
        return dict(active=False)
    if op == "obs-bench":
        return stack.benchmark()
    if op == "obs-up":
        require(data["source"] == release.identity(), "Stale viewer. Use obs-down first.")
    return stack.status()
