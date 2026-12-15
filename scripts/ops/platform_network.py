"""Internal routing and namespace admission checks for the disposable platform."""

import copy
import json
import subprocess
from pathlib import Path
from time import sleep

import yaml

from .cluster_addons import create
from .core import Failure, require
from .workloads import NS, fingerprint

ROOT = Path("deploy/kubernetes")
BUDGET = ROOT / "autoscaling/budget.yaml"


def dry_run(c, containers, reason=None):
    pod = dict(
        apiVersion="v1",
        kind="Pod",
        metadata=dict(name="sl-admission", namespace=NS),
        spec=dict(automountServiceAccountToken=False, containers=containers),
    )
    cmd = [
        "kubectl",
        "--kubeconfig",
        str(c.config),
        "--context",
        "kind-" + c.name,
        "-n",
        NS,
        "create",
        "--dry-run=server",
        "-f",
        "-",
        "-o",
        "json",
    ]
    p = subprocess.run(
        cmd, input=json.dumps(pod), text=True, env=c.env, capture_output=True, timeout=25
    )
    if reason:
        require(
            p.returncode == 1 and "Forbidden" in p.stderr and reason in p.stderr,
            "Unexpected resource admission: " + reason,
        )
        return True
    require(p.returncode == 0, "Resource defaulting failed")
    return json.loads(p.stdout)["spec"]["containers"][0]["resources"]


def budget(c):
    docs = list(yaml.safe_load_all(BUDGET.read_text()))
    create(c, docs)
    for _ in range(25):
        hard = (
            c.k("get", "resourcequota/gateway-budget", read=True).get("status", {}).get("hard")
        )
        if hard == docs[1]["spec"]["hard"]:
            break
        sleep(1)
    else:
        raise Failure(6, "ResourceQuota synchronization")
    one = dict(name="sample", image="local.invalid/probe:never", imagePullPolicy="Never")
    default = dry_run(c, [one])
    over = dict(one, resources=dict(requests=dict(cpu="100m"), limits=dict(cpu="2")))
    unit = dict(one, resources=dict(requests=dict(cpu="400m"), limits=dict(cpu="500m")))
    return dict(
        default=default,
        hard=hard,
        limit_rejected=dry_run(c, [over], "maximum cpu usage"),
        quota_rejected=dry_run(
            c, [unit, dict(unit, name="second")], "exceeded quota: gateway-budget"
        ),
    )


ROUTE_CLIENT = Path(__file__).with_name("ingress_client.py").read_text()

ISOLATION = Path(__file__).with_name("visitor_client.py").read_text()


def routes(c):
    router = c.k("get", "service/sl-router", read=True)["spec"]
    require(router["type"] == "ClusterIP" and not router.get("externalIPs"), "Router scope")
    fingerprint(c.keys)
    payload = json.loads(c.keys.read_bytes())
    payload["marker"] = yaml.safe_load(Path("config/nemo/markers.yaml").read_text())[
        "input_marker"
    ]
    result = json.loads(
        c.k(
            "exec",
            "-i",
            "deployment/client",
            "--",
            "python",
            "-c",
            ROUTE_CLIENT,
            data=json.dumps(payload),
        )
    )
    return result


def isolation(c, client):
    spec = copy.deepcopy(client["spec"]["template"]["spec"])
    spec["restartPolicy"] = "Never"
    pod = dict(
        apiVersion="v1",
        kind="Pod",
        metadata=dict(name="visitor", namespace=NS, labels=dict(app="visitor")),
        spec=spec,
    )
    create(c, [pod])
    try:
        c.k("wait", "--for=condition=Ready", "pod/visitor", "--timeout=60s")
        result = json.loads(c.k("exec", "visitor", "--", "python", "-c", ISOLATION))
        require(result == ["blocked", "blocked"], "Visitor policy not enforced")
        return result
    finally:
        c.k("delete", "pod/visitor", "--grace-period=1", "--timeout=60s")
