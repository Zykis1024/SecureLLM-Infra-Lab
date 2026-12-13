"""Offline contracts for the actual aggregate and the scoped live coordinator."""

import json
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts.ops import container_ci as ci
from scripts.ops.core import Failure
from tests.test_image_ci import HASH, HOST, IMAGE, SHA, decide, records


@pytest.mark.parametrize(
    "key,value",
    [
        ("config", ""),
        ("evidence", None),
        ("first", [HASH] * 2),
        ("selected_round", 1),
        ("links", {}),
        ("counts", {}),
        ("dns", [True, 1, 3]),
        ("operations", ["stop"]),
        ("peer", "gateway-native"),
        ("samples", {}),
        ("persisted", "true"),
        ("reproduced", False),
        ("cleaned", ["dual", "volume"]),
    ],
)
def test_refuse_partial_receipt(tmp_path, key, value):
    py, record = records()
    record[key] = value
    assert decide(tmp_path, py, record) != 0


@pytest.mark.parametrize("service", ci.cfg.PROFILES)
def test_refuse_different_consumer(tmp_path, service):
    py, record = records()
    record["links"][service] = IMAGE
    assert decide(tmp_path, py, record) != 0


@pytest.mark.parametrize("index", range(4))
def test_refuse_missed_comparison(tmp_path, index):
    py, record = records()
    record["counts"]["dual/hybrid"][index] -= 1
    assert decide(tmp_path, py, record) != 0


def test_interpreter_contract(monkeypatch):
    monkeypatch.setattr(ci.sys, "prefix", str(Path(".venv").resolve()))
    with pytest.raises(Failure):
        ci.preflight()


def test_no_compose_feature(monkeypatch):
    monkeypatch.setattr(ci.sys, "prefix", str(Path(".venv-nemo").resolve()))
    monkeypatch.setattr(ci, "version", lambda _: "0.25.0")
    monkeypatch.setattr(ci.images, "preflight", lambda: HOST)
    monkeypatch.setattr(ci.images, "docker", lambda *_: "2.35.1")
    with pytest.raises(Failure, match="Compose capability"):
        ci.preflight()


def test_no_selection_fallback():
    p = ci.ScopedProject("default", ["native"], {})
    with pytest.raises(Failure, match="catalog"):
        p.compose("create")


def test_changed_reference(monkeypatch):
    selection = {k: dict(versioned_reference=k, image_id=IMAGE) for k in ci.TARGETS}
    monkeypatch.setattr(ci.images, "tag_id", lambda tag: IMAGE if tag != "evaluation" else "")
    with pytest.raises(Failure, match="evaluation"):
        ci.verify_refs(selection)


@pytest.mark.parametrize("error", [ValueError, KeyboardInterrupt, TimeoutError])
@pytest.mark.parametrize("cleanup", [True, False])
def test_primary_failure_retained(error, cleanup):
    project = Mock(spec=ci.Project, report={"cleanup": cleanup})
    project.resources_now.return_value = {}
    if not cleanup:
        project.cleanup.side_effect = RuntimeError("cleanup")
    record = {}
    with pytest.raises(error), ci.owned_project(project, record):
        raise error
    project.cleanup.assert_called_once()
    assert record["cleaned"] is cleanup
    assert ("cleanup_error" in record) is not cleanup


def test_never_remove_existing_project():
    p = Mock(spec=ci.Project)
    p.assert_fresh.side_effect = Failure(4, "conflict")
    with pytest.raises(Failure), ci.owned_project(p, {}):
        pytest.fail("collision")
    p.cleanup.assert_not_called()


def test_residual_volume_fails():
    p = Mock(spec=ci.Project, report={"cleanup": True})
    p.resources_now.return_value = {"volume": {"owned"}}
    with pytest.raises(Failure), ci.owned_project(p, {}):
        pass


@pytest.mark.parametrize("reason", ["OOMKilled", "Status"])
def test_exited_before_ready(reason):
    p = Mock()
    p.docker.side_effect = lambda *args: (
        "true" if reason == "OOMKilled" else ("exited" if "Status" in args[-2] else "false")
    )
    with pytest.raises(RuntimeError, match="gateway exited"):
        ci.gateway.ready(p, "id", 0)


def test_retention_and_order(monkeypatch):
    seen = []
    live = set()
    report = dict(host=HOST, identity={}, rows=[])
    monkeypatch.setattr(ci.images, "identity", lambda: {})
    monkeypatch.setattr(ci.images, "bases", lambda _: [])
    monkeypatch.setattr(
        ci, "Build", lambda obj: SimpleNamespace(target=obj.target, rev=SHA, digest=HASH)
    )

    @contextmanager
    def hold(name, row):
        live.add(name)
        try:
            yield
        finally:
            live.remove(name)
            row["cleaned"] = True

    def build(b, host, row, turn, retain):
        seen.append((turn, b.target))
        if turn == 2:
            retain.enter_context(hold(b.target, row))
        else:
            assert retain is None
            row["cleaned"] = True
        row.update(image_id=b.target, status="PASS")
        return b.target

    monkeypatch.setattr(ci.images, "build_one", build)
    monkeypatch.setattr(ci.images, "repeat", lambda a, b: a["target"] == b["target"])
    monkeypatch.setattr(ci.images, "tag_id", lambda tag: tag if tag in live else None)

    def exercise(report, selection):
        assert set(selection) == live == set(ci.TARGETS)
        assert all(x["comparison"] for x in report["rows"][3:])
        raise Failure(6, "integration")

    monkeypatch.setattr(ci, "exercise", exercise)
    with pytest.raises(Failure, match="integration"):
        ci.run_all(report)
    assert seen == [(turn, t) for turn in [1, 2] for t in ci.TARGETS]
    assert not live and all(r["cleaned"] for r in report["rows"])


@pytest.mark.parametrize(
    "key", ["audit_groups", "loopback_groups", "internal_sha256", "cases", "dns"]
)
def test_gateway_evidence(key, monkeypatch):
    baseline = json.loads(ci.HISTORY.read_text())["native"]["hardened"][0]
    digest = baseline["observations_sha256"]
    request = dict(
        mode="native",
        total=22,
        matches=22,
        cases=baseline["cases"],
        differences=[],
        http=dict(
            zip(baseline["cases"], [200, 400, 401, 403, 422, 429] + [200] * 16, strict=True)
        ),
        internal_sha256=digest,
        loopback_sha256=digest,
        host_sha256=digest,
        audit_groups=19,
        loopback_groups=19,
    )
    report = dict(
        requests=[request],
        services={"gateway-native": dict(running_ms=1, http_ms=2, healthy_ms=3)},
        exit_codes={"gateway-native": 0},
        dns=[dict(match=True, service="gateway-native", health_only=False)],
        timings={},
    )
    monkeypatch.setattr(ci, "inspected", lambda *_: {"jobs": [{}]})
    project = SimpleNamespace(report=report)
    assert ci.summarize_gateway(project, "native")["dns"] == 1
    if key == "dns":
        report["dns"][0]["match"] = False
    else:
        request[key] = [] if key == "cases" else 0
    with pytest.raises(Failure):
        ci.summarize_gateway(project, "native")


@pytest.mark.parametrize("field", ["retained_after_down", "reproduced"])
def test_volume_requires_both_checks(monkeypatch, field):
    monkeypatch.setattr(ci, "inspected", lambda *_: {})
    report = dict(retained_after_down=True, reproduced=True)
    report[field] = False
    with pytest.raises(Failure):
        ci.summarize_volume(SimpleNamespace(report=report))


def test_no_success_on_timeout(monkeypatch):
    monkeypatch.setattr(ci.images, "identity", lambda: {})
    monkeypatch.setattr(ci, "preflight", lambda: HOST)
    monkeypatch.setattr(
        ci, "run_all", Mock(side_effect=ci.subprocess.TimeoutExpired("build", 1))
    )
    sent = []
    monkeypatch.setattr(ci, "publish", lambda report, record=None: sent.append(record))
    with pytest.raises(Failure) as exc:
        ci.run("ci-container-integration")
    assert sent == [None] and exc.value.raw == 124


@pytest.mark.parametrize(
    "options,rendered,valid",
    [
        (None, True, True),
        ({}, True, True),
        ({"create_host_path": False}, True, True),
        (None, False, False),
        ({}, False, False),
        ({"create_host_path": True}, True, False),
        ({"create_host_path": 0}, True, False),
        ({"other": True}, True, False),
    ],
)
def test_bind_representation(options, rendered, valid):
    item = {} if options is None else {"bind": options}
    assert ci.cfg.valid_bind(item, rendered) is valid


def test_replacement_probe_does_not_consume_first_traffic_quota(monkeypatch):
    post = Mock()
    monkeypatch.setattr(ci.gateway.parity.Suite, "post", post)
    ci.gateway.replacement_probe(Mock(), ci.gateway.parity.identities(), "native")
    assert post.call_args.args[1] == "replaced"
    assert post.call_args.args[6] == "restart"
