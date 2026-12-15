"""Observe the HPA control loop through Kubernetes APIs. Never write a scale subresource."""

import json
import re
import subprocess
from decimal import Decimal
from pathlib import Path
from time import monotonic, sleep

from .core import Failure, require
from .reliability import routing
from .workloads import NS

METRICS = "/apis/metrics.k8s.io/v1beta1"
CLIENT = Path(__file__).with_name("autoscale_client.py")


def quantity(value, cpu):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([a-zA-Z]*)", value)
    factors = (
        {"n": 1, "u": 1000, "m": 1000000, "": 1000000000}
        if cpu
        else {
            "": 1,
            "Ki": 1024,
            "Mi": 1024**2,
            "Gi": 1024**3,
            "K": 1000,
            "M": 1000000,
            "G": 1000000000,
        }
    )
    require(match and match[2] in factors, "Unknown metric units")
    return int(Decimal(match[1]) * factors[match[2]])


def active(hpa):
    return any(
        c["type"] == "ScalingActive" and c["status"] == "True"
        for c in (hpa.get("conditions") or [])
    )


def sample(c, phase, start):
    hpa = c.k("get", "hpa/gateway-native", read=True)
    status = hpa.get("status") or {}
    dep = c.k("get", "deployment/gateway-native", read=True)
    endpoints = routing(
        c.k(
            "get",
            "endpointslices",
            "-l",
            "kubernetes.io/service-name=gateway-native",
            read=True,
        )
    )
    usage = json.loads(c.k("get", "--raw=" + METRICS + "/namespaces/sl-dev/pods"))
    native = []
    for pod in usage["items"] or []:
        if pod["metadata"]["name"].startswith("gateway-native-"):
            (container,) = pod["containers"]
            u = container["usage"]
            native.append(
                dict(
                    name=pod["metadata"]["name"],
                    time=pod["timestamp"],
                    cpu_n=quantity(u["cpu"], True),
                    memory_bytes=quantity(u["memory"], False),
                )
            )
    current = next(
        (
            m["resource"]["current"].get("averageUtilization")
            for m in (status.get("currentMetrics") or [])
            if (m.get("resource") or {}).get("name") == "cpu"
        ),
        None,
    )
    return dict(
        ms=round((monotonic() - start) * 1000),
        phase=phase,
        active=active(status),
        cpu_pct=current,
        desired=status.get("desiredReplicas", 0),
        actual=dep["spec"]["replicas"],
        ready=dep["status"].get("readyReplicas", 0),
        endpoints=endpoints,
        metrics=native,
    )


def settled(row, n):
    return (
        row["active"]
        and row["cpu_pct"] is not None
        and row["desired"]
        == row["actual"]
        == row["ready"]
        == len(set(row["endpoints"]))
        == len(row["metrics"])
        == n
    )


def exercise(c):
    h = c.k("get", "hpa/gateway-native", read=True)
    uid = h["metadata"]["uid"]
    require(
        h["spec"]["scaleTargetRef"]["name"] == "gateway-native"
        and h["spec"]["minReplicas"] == 1
        and h["spec"]["maxReplicas"] == 3
        and h["spec"]["metrics"][0]["resource"]["target"]["averageUtilization"] == 30,
        "HPA settings",
    )
    rows = []
    start = monotonic()

    def wait(phase):
        deadline = monotonic() + 180
        consecutive = 0
        while monotonic() < deadline:
            row = sample(c, phase, start)
            rows.append(row)
            consecutive = consecutive + 1 if settled(row, 1) and row["cpu_pct"] < 30 else 0
            if consecutive >= 2:
                return
            sleep(5)
        raise Failure(6, "HPA did not settle: " + phase)

    wait("idle")
    cmd = [
        "kubectl",
        "--kubeconfig",
        str(c.config),
        "--context",
        "kind-" + c.name,
        "--namespace",
        NS,
        "exec",
        "deployment/client",
        "--",
        "python",
        "-c",
        CLIENT.read_text(),
    ]
    load_start = monotonic()
    with subprocess.Popen(
        cmd, env=c.env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as proc:
        try:
            while proc.poll() is None:
                require(monotonic() - load_start < 135, "Bounded workload timeout")
                rows.append(sample(c, "load", start))
                sleep(4)
            require(proc.returncode == 0, "Synthetic workload failed")
            load = json.loads(proc.stdout.read())
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=10)
    wait("cool")
    events = c.k("get", "events", "--field-selector", "involvedObject.uid=" + uid, read=True)
    sizes = [
        int(m[1])
        for e in events["items"]
        if e.get("reason") == "SuccessfulRescale"
        and (m := re.search(r"New size: (\d+)", e["message"]))
    ]
    node = json.loads(c.k("get", "--raw=" + METRICS + "/nodes/" + c.node))["usage"]
    return dict(
        samples=rows,
        load=load,
        scales=sorted(set(sizes)),
        node=dict(
            cpu_n=quantity(node["cpu"], True), memory_bytes=quantity(node["memory"], False)
        ),
    )
