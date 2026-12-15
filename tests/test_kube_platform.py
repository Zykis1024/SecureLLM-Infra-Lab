"""Offline Kubernetes contracts. No Docker daemon, external tools or cluster required."""

import copy
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

from scripts.ops import (
    autoscale,
    cluster_addons,
    kube_platform,
    platform_network,
    platform_record,
)
from scripts.ops.core import Failure


@pytest.mark.parametrize(
    "value,n", [("100m", 10**8), ("8u", 8000), ("4n", 4), ("0.2", 2 * 10**8), ("1", 10**9)]
)
def test_cpu(value, n):
    assert autoscale.quantity(value, True) == n


@pytest.mark.parametrize(
    "value,n", [("1Ki", 1024), ("1Mi", 2**20), ("2Gi", 2**31), ("12M", 12000000), ("43", 43)]
)
def test_memory(value, n):
    assert autoscale.quantity(value, False) == n


@pytest.mark.parametrize(
    "unit,cpu",
    [
        ("1m", False),
        ("Mi", False),
        ("-3", False),
        ("3Mi", True),
        ("3.5%", True),
        ("NaN", True),
        ("1GiB", False),
    ],
)
def test_unexpected_unit(unit, cpu):
    with pytest.raises(Failure):
        autoscale.quantity(unit, cpu)


@pytest.mark.parametrize(
    "status",
    [
        None,
        {},
        {"currentMetrics": None, "conditions": None},
        {"currentMetrics": [{"type": "Resource"}]},
    ],
)
def test_metrics_warmup(status):
    c = Mock()
    c.k.side_effect = [
        dict(status=status),
        dict(spec=dict(replicas=1), status={}),
        dict(items=[]),
        '{"items":null}',
    ]
    row = autoscale.sample(c, "idle", 0)
    assert row["cpu_pct"] is None and not autoscale.settled(row, 1)


@pytest.mark.parametrize("op", ["kube-platform-prepare", "kube-platform-verify"])
def test_local_only(op, monkeypatch):
    monkeypatch.setenv("CI", "true")
    with pytest.raises(Failure, match="Local lab only"):
        kube_platform.run(op)


def test_limit_and_quota():
    limit, quota = yaml.safe_load_all(platform_network.BUDGET.read_text())
    assert quota["spec"]["hard"] == platform_record.HARD
    (rule,) = limit["spec"]["limits"]
    assert rule["default"] == platform_record.DEFAULT["limits"]
    assert rule["defaultRequest"] == platform_record.DEFAULT["requests"]
    assert all(d["metadata"]["namespace"] == "sl-dev" for d in (limit, quota))


def test_scoped_router():
    docs = list(yaml.safe_load_all((platform_network.ROOT / "network/router.yaml").read_text()))
    assert all(d["metadata"]["namespace"] == "sl-dev" for d in docs)
    assert {d["kind"] for d in docs} == {
        "Role",
        "RoleBinding",
        "Deployment",
        "ServiceAccount",
        "Service",
    }
    assert docs[-2]["spec"]["type"] == "ClusterIP"
    assert all(set(r["verbs"]) == {"list", "watch", "get"} for r in docs[1]["rules"])


def test_values():
    chart = kube_platform.CHART
    dev, tuned, scale = [
        yaml.safe_load((chart / name).read_text())
        for name in ["values.yaml", "values-tuned.yaml", "values-scale.yaml"]
    ]
    assert set(dev["gateways"]) == {"native", "hybrid"}
    assert tuned == {"gateways": {"native": {"requestsPerMinute": 30}}}
    assert not dev["autoscaling"]["enabled"] and scale == {"autoscaling": {"enabled": True}}
    assert dev["autoscaling"]["maxReplicas"] == 3
    assert dev["autoscaling"]["targetCPU"] == 30


@pytest.mark.parametrize("name", ["router", "metrics"])
def test_pinned(name):
    ref, digest = cluster_addons.IMAGES[name]
    assert "@sha256:" in ref and len(ref.split("@")[1]) == len(digest) == 71
    assert ref.split("@")[1] != digest


@pytest.fixture
def observation():
    return json.loads(Path("experiments/phase-5.7/observations.json").read_bytes())


@pytest.mark.parametrize(
    "fault",
    [
        "duration",
        "empty",
        "timeout",
        "metric",
        "node",
        "resource",
        "phase",
        "timeline",
        "duplicate",
        "endpoints",
        "cool",
        "active",
        "utilization",
        "bound",
        "event",
        "desired",
        "stale",
        "memory",
        "missing_load",
        "actual",
        "sample_count",
    ],
)
def test_requires_live_scaling(observation, fault):
    data = observation["scale"]
    platform_record.check_scale(data)
    rows = data["samples"]
    load = [r for r in rows if r["phase"] == "load"]
    peak = max(load, key=lambda r: len(r["metrics"]))
    if fault == "duration":
        data["load"]["ms"] = 6000
    elif fault == "empty":
        data["load"]["requests"] = 0
    elif fault == "timeout":
        data["load"]["errors"] = 1
    elif fault == "metric":
        peak["metrics"][0]["name"] = "wrong"
    elif fault == "node":
        data["node"]["cpu_n"] = 0
    elif fault == "resource":
        for row in load:
            for pod in row["metrics"]:
                pod["cpu_n"] = 0
    elif fault == "phase":
        rows[-1]["phase"] = "idle"
    elif fault == "timeline":
        rows[-1]["ms"] = rows[-2]["ms"]
    elif fault == "duplicate":
        peak["metrics"].append(copy.deepcopy(peak["metrics"][0]))
    elif fault == "endpoints":
        rows[-1]["endpoints"] *= 2
    elif fault == "cool":
        rows[-1]["ready"] = 2
    elif fault == "active":
        for row in load:
            row["active"] = False
    elif fault == "utilization":
        for row in load:
            row["cpu_pct"] = 20
    elif fault == "bound":
        peak["ready"] = 4
    elif fault == "event":
        data["scales"] = [1]
    elif fault == "desired":
        for row in load:
            row["desired"] = 1
    elif fault == "stale":
        for row in load:
            for pod in row["metrics"]:
                pod["time"] = "2026-12-15T00:00:00Z"
    elif fault == "memory":
        peak["metrics"][0]["memory_bytes"] = 0
    elif fault == "missing_load":
        data["samples"] = [r for r in rows if r["phase"] != "load"]
    elif fault == "actual":
        for row in load:
            row["actual"] = 1
    elif fault == "sample_count":
        data["samples"] = [r for r in rows if r["phase"] != "load" or r in load[:3]]
    with pytest.raises(Failure):
        platform_record.check_scale(data)


@pytest.mark.parametrize(
    "fault",
    [
        "commit",
        "tree",
        "tools",
        "removed",
        "cleaned",
        "limit",
        "quota",
        "default",
        "hard",
        "history",
        "routes",
        "after",
        "visitor",
        "config",
        "scope",
        "marker",
        "hybrid",
        "restarts",
        "cluster",
        "rollout",
        "sample",
        "image",
        "runtime",
        "revision",
        "control",
        "duration",
    ],
)
def test_integration_contract(observation, fault):
    data = observation
    head, tree = data["commit"], data["tree"]
    platform_record.verify(data, head, tree)
    adm = data["admission"]
    if fault in ("commit", "tree"):
        data[fault] = "changed"
    elif fault == "tools":
        data["tools"]["helm"] = "unknown"
    elif fault in ("removed", "cleaned"):
        data[fault] = False
    elif fault in ("limit", "quota"):
        adm[fault + "_rejected"] = False
    elif fault == "default":
        adm["default"]["limits"]["cpu"] = "4"
    elif fault == "hard":
        adm["hard"]["pods"] = "25"
    elif fault == "history":
        data["history"].pop()
    elif fault in ("routes", "after"):
        data[fault]["hybrid"] = [200, 200]
    elif fault == "visitor":
        data["visitor"][0] = "direct"
    elif fault == "config":
        data["tuned"]["native"]["config"] = data["initial"]["native"]["config"]
    elif fault == "scope":
        data["tuned"]["hybrid"]["limit"] = 30
    elif fault == "marker":
        data["final"]["native"]["marker"] = 403
    elif fault == "hybrid":
        data["tuned"]["hybrid"]["uid"] = data["initial"]["native"]["uid"]
    elif fault == "restarts":
        data["restored"]["native"]["restarts"] = 1
    elif fault == "cluster":
        data["cluster"] = "other"
    elif fault == "rollout":
        data["rollout"]["cleaned"] = False
    elif fault == "sample":
        data["rollout"]["steps"]["replace"]["samples"] = []
    elif fault == "image":
        data["imports"]["native"] = data["imports"]["hybrid"]
    elif fault == "runtime":
        data["final"]["native"]["runtime"] = "other"
    elif fault == "revision":
        data["rollout"]["steps"]["undo"]["target"] = 55
    elif fault == "control":
        data["rollout"]["control"]["after"]["chat"] = 403
    elif fault == "duration":
        data["ms"] = 0
    with pytest.raises(Failure):
        platform_record.verify(data, head, tree)


def test_snapshot():
    summary = platform_record.snapshot()
    assert summary["scale"]["peak_ready"] >= 2
    assert summary["routes"]["unknown"] == 404
