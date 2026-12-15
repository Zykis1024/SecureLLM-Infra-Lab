"""Offline checks for real rollout receipts and the synthetic traffic client."""

import json
from unittest.mock import Mock

import pytest
import yaml

from scripts.ops import reliability as lab
from scripts.ops import reliability_record as record
from scripts.ops import rollout_client as client
from scripts.ops.core import Failure


def samples(phase, n=10):
    start, end = record.TRANSITIONS[phase]
    rows = [
        [i * 250, i * 250 + 5, "chat" if i % 8 == 0 else "get", start if i < n // 2 else end]
        for i in range(n)
    ]
    rows[-1][2] = "chat"
    return rows


@pytest.mark.parametrize("phase", record.TRANSITIONS)
def test_accept_traffic(phase):
    rows = samples(phase)
    stats = record.metrics(rows)
    assert stats["max_gap_ms"] == 250 and stats["p95_ms"] == 5 and not stats["errors"]
    record.traffic(phase, dict(samples=rows, metrics=stats))


@pytest.mark.parametrize("n", [49, 50, 100])
def test_error_budget(n):
    rows = samples("recover", n)
    rows[3][-1] = "transport"
    entry = dict(samples=rows, metrics=record.metrics(rows))
    assert entry["metrics"]["max_gap_ms"] == 500
    if n == 49:
        with pytest.raises(Failure):
            record.traffic("recover", entry)
    else:
        record.traffic("recover", entry)


@pytest.mark.parametrize(
    "issue",
    [
        "bad",
        "http",
        "B",
        "clock",
        "gap",
        "counts",
        "start",
        "end",
        "few",
        "negative",
        "missing",
        "kind",
        "length",
        "all",
    ],
)
def test_reject_bad_observations(issue):
    rows = samples("failed", 100)
    if issue in ("bad", "http", "B"):
        rows[2][-1] = issue
    if issue == "clock":
        rows[1][0] = 4
    if issue == "gap":
        rows[-1][:2] = [28000, 28005]
    if issue == "start":
        rows[0][-1] = "transport"
    if issue == "end":
        rows[-1][2] = "get"
    if issue == "few":
        rows = rows[:3]
    if issue == "negative":
        rows[2][1] = -3
    if issue == "missing":
        rows[-1][-1] = ""
    if issue == "kind":
        rows[1][2] = "none"
    if issue == "length":
        rows = rows * 8
    if issue == "all":
        for row in rows:
            row[-1] = "transport"
    with pytest.raises(Failure):
        stats = record.metrics(rows)
        if issue == "counts":
            stats["samples"] -= 1
        record.traffic("failed", dict(samples=rows, metrics=stats))


@pytest.mark.parametrize(
    "field",
    [
        "replicas",
        "strategy",
        "minReadySeconds",
        "revisionHistoryLimit",
        "progressDeadlineSeconds",
        "template",
        "unknown",
    ],
)
def test_strategy(field):
    patch = yaml.safe_load((lab.LAB / "strategy.yaml").read_text())
    lab.validate_strategy(patch)
    patch["spec"][field] = None
    with pytest.raises(Failure):
        lab.validate_strategy(patch)


@pytest.mark.parametrize(
    "reason,status,expected",
    [
        ("ProgressDeadlineExceeded", "False", True),
        ("ProgressDeadlineExceeded", "True", False),
        ("ReplicaSetUpdated", "False", False),
    ],
)
def test_failure_reason(reason, status, expected):
    cond = dict(type="Progressing", status=status, reason=reason)
    assert lab.deadline({"status": {"conditions": [cond]}}) is expected


def test_route_filter():
    def ep(id_, ready, terminating):
        return dict(
            targetRef=dict(uid=id_), conditions=dict(ready=ready, terminating=terminating)
        )

    assert lab.routing(
        dict(
            items=[
                dict(endpoints=[ep("c", True, True), ep("a", False, False)]),
                dict(endpoints=[ep("b", True, False)]),
            ]
        )
    ) == ["b"]


@pytest.mark.parametrize("chat", [True, False])
@pytest.mark.parametrize("case", ["A", "B", "unknown", "timeout", "http", "wrong"])
def test_single_attempt(monkeypatch, chat, case):
    con = Mock()
    response = con.getresponse.return_value
    response.status = 503 if case == "http" else 200
    response.getheader.return_value = {"B": "candidate", "unknown": "other"}.get(case)
    if case == "timeout":
        con.request.side_effect = TimeoutError()
    value = (
        {"choices": [{"message": {"role": "assistant", "content": "Mock: sample"}}]}
        if chat
        else {"status": "ok"}
    )
    response.read.return_value = json.dumps(value if case != "wrong" else {}).encode()
    monkeypatch.setattr(client.http.client, "HTTPConnection", lambda *a, **kw: con)
    assert client.request("synthetic", chat) == {
        "unknown": "bad",
        "timeout": "transport",
        "wrong": "bad",
    }.get(case, case)
    assert con.request.call_count == 1 and con.close.call_count == 1


@pytest.mark.parametrize(
    "mutation",
    [
        "commit",
        "tree",
        "cleanup",
        "image",
        "endpoint",
        "replica",
        "target",
        "revision",
        "service",
        "runtime",
        "isolated",
        "failure",
        "deleted",
        "control",
        "phase",
        "restarts",
    ],
)
def test_receipt_mutations(mutation):
    from pathlib import Path

    row = json.loads(Path("experiments/phase-5.3/observations.json").read_bytes())
    head, tree = row["commit"], row["tree"]
    record.verify(row, head, tree)
    steps = row["steps"]
    first = row["initial"]
    if mutation in ("commit", "tree"):
        row[mutation] = "0" * 40
    elif mutation == "cleanup":
        row["cleaned"] = False
    elif mutation == "image":
        row["imports"]["B"] = row["imports"]["A"]
    elif mutation == "endpoint":
        first["endpoints"].pop()
    elif mutation == "replica":
        first["uids"].pop()
    elif mutation == "target":
        steps["recover"]["target"] = first["revision"]
    elif mutation == "revision":
        steps["upgrade"]["state"]["revision"] = first["revision"]
    elif mutation == "service":
        first["service"] = first["uids"][0]
    elif mutation == "runtime":
        steps["upgrade"]["state"]["runtime"] = first["runtime"]
    elif mutation == "isolated":
        steps["failed"]["unready"] = steps["failed"]["state"]["uids"][0]
    elif mutation == "failure":
        steps["failed"]["reason"] = "unknown"
    elif mutation == "deleted":
        steps["replace"]["deleted"] = first["uids"][0]
    elif mutation == "control":
        row["control"]["after"]["marker"] = 200
    elif mutation == "phase":
        del steps["failed"]
    elif mutation == "restarts":
        first["restarts"] = 1
    with pytest.raises(Failure):
        record.verify(row, head, tree)


def test_snapshot():
    assert set(record.snapshot()) == set(record.TRANSITIONS)


@pytest.mark.parametrize("after", [True, False])
def test_sampler_failure_never_skips_or_replays_rollback(monkeypatch, after):
    trial = lab.Trial(Mock(), {}, {})
    undo = Mock()
    monkeypatch.setattr(trial, "undo", undo)

    def fail(cluster, version, callback):
        if after:
            callback()
        raise Failure(6, "sampler")

    monkeypatch.setattr(lab, "measure", fail)
    with pytest.raises(Failure, match="sampler"):
        trial.restore("A", 4)
    undo.assert_called_once_with(4)


def test_operation_is_local(monkeypatch):
    monkeypatch.setenv("CI", "true")
    with pytest.raises(Failure, match="Local kind only"):
        lab.run()
