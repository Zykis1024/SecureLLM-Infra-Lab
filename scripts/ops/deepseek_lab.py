"""No paid traffic. Reuse the same build for Compose and an isolated kind cluster."""

import json
import math
import os
import secrets
import subprocess
from pathlib import Path
from uuid import uuid4

import yaml

from . import environment, kind_lab, release
from . import observability as obs
from .core import atomic, require, safe
from .obs_record import digest
from .workload_config import MODES, render
from .workloads import DevCluster, local_env

ROOT = Path("artifacts/phase-7")
DEPLOY = Path("deploy/deepseek")
FIXTURE = Path("scripts/ops/deepseek_fixture.py")
CLIENT = Path("scripts/ops/deepseek_client.py")
COMMAND = [
    "python",
    "-m",
    "uvicorn",
    "deepseek_fixture:app",
    "--app-dir",
    "/fixture",
    "--host",
    "0.0.0.0",
    "--port",
    "18080",
    "--no-access-log",
]


def verify(data):
    for platform in ("compose", "kind"):
        for mode in MODES:
            row = data[platform][mode]
            require(
                row["statuses"] == [200, 200, 200, 200, 403, 403, 503], "Unexpected responses"
            )
            m = row["metrics"]
            expected = dict(
                calls_total=6,
                success_total=5,
                failed_total=1,
                input_tokens_total=50,
                output_tokens_total=20,
                cached_tokens_total=10,
                streams_total=3,
                estimated_yuan_total=0.0002404,
                daily_remaining_yuan=0.9997596,
                remaining_yuan=9.9997596,
                daily_committed_yuan=0.0002404,
                circuit_open=0,
                retries_total=0,
                in_flight=0,
                rejected_total=0,
            )
            require(
                all(math.isclose(m[k], v) for k, v in expected.items())
                and 0 < m["first_content_seconds_total"] < 135,
                "Provider counters",
            )
            values = [
                6,
                20,
                0.2,
                0.0002404,
                0.9997596,
                9.9997596,
                m["first_content_seconds_total"] / 3,
                50,
                0,
                0.0002404,
                1,
                0,
            ]
            if platform == "compose":
                panels = data[platform]["panels"]
                require(
                    len(panels) == len(values)
                    and all(
                        math.isclose(panels[str(i)][mode], value)
                        for i, value in enumerate(values, 1)
                    ),
                    "Dashboard drift",
                )
    return dict(requests=28, provider_calls=24, panels=12, paid_calls=0)


def compose(ctx, source, uid, images):
    token = secrets.token_urlsafe(32)
    stack = obs.Stack(ctx, dict(id=uid, trial=True, source=source, images=images, key=token))
    stack.argv.extend(["-f", str(DEPLOY / "fixture.yaml")])
    stack.start()
    try:
        cid = stack.call("ps", "-q", "probe")
        args = obs.docker(ctx, "exec", "-i", cid, "python", "/fixture/check.py")
        result = subprocess.run(
            args,
            input=json.dumps(dict(kind=False, keys=dict.fromkeys(MODES, token))).encode(),
            capture_output=True,
            timeout=120,
            check=False,
        )
        require(result.returncode == 0, "Compose provider verification", 6)
        return json.loads(result.stdout)
    finally:
        stack.down()


def add_fixture(spec):
    for obj in spec["items"]:
        if obj["kind"] != "Deployment":
            continue
        pod = obj["spec"]["template"]["spec"]
        (container,) = pod["containers"]
        if obj["metadata"]["name"] == "client":
            container.update(
                command=COMMAND,
                volumeMounts=[dict(name="fixture", mountPath="/fixture", readOnly=True)],
            )
            pod["volumes"] = [dict(name="fixture", configMap=dict(name="fixture"))]
            container["readinessProbe"] = dict(
                httpGet=dict(path="/health", port=18080), periodSeconds=2
            )
        else:
            container["env"].extend(
                [
                    dict(name="SECURELLM_PROVIDER", value="fixture"),
                    dict(name="SECURELLM_METRICS", value="1"),
                ]
            )
    spec["items"].extend(
        [
            dict(
                apiVersion="v1",
                kind="ConfigMap",
                metadata=dict(name="fixture"),
                immutable=True,
                data={FIXTURE.name: FIXTURE.read_text()},
            ),
            yaml.safe_load((DEPLOY / "probe.yaml").read_text()),
        ]
    )
    return spec


def cluster(ctx, env, uid, images):
    c = DevCluster(ROOT / uid, ctx, env)
    c.create()
    try:
        c.import_images(dict(images=images))
        spec, _ = render("dev", c.env, images)
        body = json.dumps(add_fixture(spec))
        c.k("apply", "--dry-run=server", "-f", "-", data=body)
        c.k("apply", "-f", "-", data=body)
        for name in ("client", "gateway-native", "gateway-hybrid"):
            c.k("rollout", "status", "deployment/" + name, "--timeout=160s")
        c.owner()
        result = c.k(
            "exec",
            "-i",
            "deployment/client",
            "--",
            "python",
            "-c",
            CLIENT.read_text(),
            data=json.dumps(dict(kind=True, keys=json.loads(c.keys.read_bytes()))),
        )
        return json.loads(result)
    finally:
        c.remove()


def run():
    require(not os.environ.get("CI"), "Local labs only")
    ctx, _ = environment.docker()
    env = local_env(ctx)
    kind_lab.preflight(ctx, env)
    source = release.identity()
    obs.ensure_images(ctx)
    uid = uuid4().hex
    images = {}
    safe(ROOT).mkdir(parents=True, exist_ok=True)
    try:
        release.produce(ctx, source, uid, images)
        data = dict(
            commit=source["source_commit"],
            tree=source["source_tree"],
            compose=compose(ctx, source, uid, images),
            kind=cluster(ctx, env, uid, images),
        )
    finally:
        release.remove(ctx, images)
    require(release.identity() == source, "Source changed during integration")
    summary = verify(data)
    path = ROOT / ("offline-" + uid + ".json")
    atomic(path, dict(data=data, sha256=digest(data), summary=summary))
    return dict(receipt=str(path), summary=summary, cleaned=True)
