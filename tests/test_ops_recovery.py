"""Exercise real operation sequencing and journals with synthetic external boundaries."""

import hashlib
import json
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, call

import pytest

from scripts.docker.images import Build
from scripts.ops import core, delivery, kind_lab, observability, release, reliability, workloads


@pytest.fixture
def workspace(monkeypatch, tmp_path):
    root = tmp_path.resolve()
    monkeypatch.setattr(core, "ROOT", root)
    monkeypatch.delenv("CI", raising=False)
    return root


@pytest.mark.parametrize("transport", [None, 35, 28, 7, 22])
def test_kind_download_and_reuse(workspace, monkeypatch, transport):
    binary = workspace / "kind"
    data = b"verified synthetic release"
    monkeypatch.setattr(kind_lab, "CHECKSUM", hashlib.sha256(data).hexdigest())
    invoked = []

    def download(args, env, stage, timeout):
        invoked.append(args[0])
        assert timeout <= 400
        if args[0] == "curl":
            assert args[-1].endswith(f"/{kind_lab.VERSION}/kind-darwin-arm64")
            dest = Path(args[args.index("-o") + 1])
            if transport:
                dest.write_bytes(b"partial")
                raise core.Failure(6, stage, transport)
        else:
            assert args[:4] == ["gh", "release", "download", kind_lab.VERSION]
            assert env["GH_HOST"] == "github.com"
            assert "github.com/kubernetes-sigs/kind" in args
            dest = Path(args[-1]) / args[args.index("--pattern") + 1]
            assert not dest.exists()
        dest.write_bytes(data)

    monkeypatch.setattr(kind_lab, "call", download)
    kind_lab.ensure_kind(binary, {})
    kind_lab.ensure_kind(binary, {})
    assert invoked == (["curl", "gh"] if transport else ["curl"])
    assert list(workspace.iterdir()) == [binary]
    assert binary.stat().st_mode & 0o777 == 0o755
    assert binary.read_bytes() == data


@pytest.mark.parametrize("failure", ["checksum", "cached", "write", "fallback", "bad_release"])
def test_kind_fail_closed(workspace, monkeypatch, failure):
    path = workspace / "kind"
    if failure == "cached":
        path.write_bytes(b"preserve")

    def download(args, env, stage, timeout):
        if args[0] == "curl":
            if failure == "checksum":
                Path(args[args.index("-o") + 1]).write_bytes(b"bad")
                return
            raise core.Failure(6, stage, 23 if failure == "write" else 35)
        if failure == "bad_release":
            (Path(args[-1]) / "kind-darwin-arm64").write_bytes(b"bad")
            return
        raise core.Failure(6, stage, 1)

    invoke = Mock(side_effect=download)
    monkeypatch.setattr(kind_lab, "call", invoke)
    with pytest.raises(core.Failure):
        kind_lab.ensure_kind(path, {})
    assert invoke.call_count == {"cached": 0, "fallback": 2, "bad_release": 2}.get(failure, 1)
    if failure == "cached":
        assert path.read_bytes() == b"preserve"
    else:
        assert not list(workspace.iterdir())


def test_kind_verified_before_node_pull(monkeypatch, workspace):
    path = workspace / "kind"
    monkeypatch.setattr(kind_lab, "KIND", path)
    pull = Mock()
    monkeypatch.setattr(kind_lab, "call", pull)
    path.write_bytes(b"local")
    with pytest.raises(core.Failure):
        kind_lab.setup("desktop-linux", {})
    pull.assert_not_called()
    monkeypatch.setattr(kind_lab, "CHECKSUM", hashlib.sha256(b"local").hexdigest())
    kind_lab.setup("desktop-linux", {})
    pull.assert_called_once_with(
        [
            "docker",
            "--context",
            "desktop-linux",
            "pull",
            "--platform",
            "linux/arm64",
            kind_lab.NODE,
        ],
        {},
        "node pull",
        900,
    )


def test_stage_metadata_after_overlay(workspace):
    b = object.__new__(Build)
    b.epoch = "1700000000"
    sub = workspace / "app"
    sub.mkdir(mode=0o700)
    path = sub / "main.py"
    path.write_bytes(b"data")
    path.chmod(0o600)
    b.normalize_stage(workspace)
    assert all(x.stat().st_mtime_ns == int(b.epoch) * 10**9 for x in (workspace, sub, path))
    assert sub.stat().st_mode & 0o777 == 0o755
    assert path.stat().st_mode & 0o777 == 0o644
    assert path.read_bytes() == b"data"
    (sub / "other").symlink_to(path)
    with pytest.raises(RuntimeError):
        b.normalize_stage(workspace)


@pytest.mark.parametrize("field", ["layers", "image_id"])
def test_strict_independent_rebuild(field):
    row = dict.fromkeys(
        (
            "source_commit",
            "platform",
            "dependencies_sha256",
            "files_sha256",
            "layers",
            "image_id",
        ),
        "original",
    )
    assert all(release.compare(row, row.copy(), strict=True).values())
    other = row | {field: "changed"}
    assert not release.compare(row, other)[field]
    with pytest.raises(core.Failure):
        release.compare(row, other, strict=True)


def selector_report():
    return dict(
        sets={slot: dict(permit=dict(digest=slot * 64)) for slot in "ab"},
        config="cfg",
        events=[],
    )


def test_delivery_journal_and_recovery(workspace):
    report = selector_report()
    observed = []

    def activate(slot, fault):
        state = delivery.proof.read(workspace / "state.json")
        observed.append((state["status"], slot, fault))
        assert state["pending"] == slot * 64
        if len(observed) == 5:
            assert state["failure"] == 6 and state["active"] == "a" * 64
        return dict(code=6 if fault else 0)

    delivery.switches(workspace, report, activate)
    assert observed == [
        ("checking", "a", False),
        ("checking", "b", False),
        ("restoring", "a", False),
        ("checking", "b", True),
        ("restoring", "a", False),
    ]
    state = delivery.proof.read(workspace / "state.json")
    assert state == report["final"]
    assert state["status"] == "rolled_back" and state["pending"] is None
    assert delivery.proof.read(workspace / "events.json") == report["events"]


@pytest.mark.parametrize("index", range(5))
def test_delivery_interruption_is_durable(workspace, index):
    report = selector_report()

    def interrupt(slot, fault):
        if len(report["events"]) == index:
            raise KeyboardInterrupt
        return dict(code=6 if fault else 0)

    with pytest.raises(KeyboardInterrupt):
        delivery.switches(workspace, report, interrupt)
    state = delivery.proof.read(workspace / "state.json")
    assert state["status"] == ("rollback_failed" if index in (2, 4) else "verification_failed")
    assert state["pending"] == "ababa"[index] * 64
    assert len(report["events"]) == index and "final" not in report


def test_delivery_journal_external_update(workspace):
    path = workspace / "state.json"

    def concurrent_update(slot, fault):
        core.atomic(path, dict(operation="changed"))
        return dict(code=0)

    with pytest.raises(core.Failure):
        delivery.switches(workspace, selector_report(), concurrent_update)
    assert delivery.proof.read(path) == dict(operation="changed")


def test_delivery_rejects_unexpected_failure(workspace):
    with pytest.raises(core.Failure):
        delivery.switches(workspace, selector_report(), lambda *args: dict(code=6))
    state = delivery.proof.read(workspace / "state.json")
    assert state["status"] == "verification_failed" and state["active"] is None


@pytest.fixture
def cluster(workspace):
    c = workloads.DevCluster(workspace / "dev", "lab", {})
    c.bind("sl52-" + "1" * 12)
    c.root.mkdir()
    c.config.write_text("synthetic")
    c.config.chmod(0o600)
    c.state = dict(
        schema=1,
        context=c.ctx,
        name=c.name,
        network="e" * 64,
        node="f" * 64,
        kube_sha=workloads.fingerprint(c.config),
        namespace="ns",
        server="test",
    )
    core.atomic(c.file, c.state)
    c.k = Mock(return_value={"metadata": {"uid": "ns"}})
    c.docker = Mock(return_value=c.state["network"])
    c.nodes = Mock(return_value=c.state["node"])
    c.kind = Mock()
    return c


@pytest.mark.parametrize("drift", ["node", "network", "namespace", "kubeconfig", None])
def test_cluster_reload_keeps_owner_checks(cluster, drift):
    if drift == "node":
        cluster.nodes.return_value = "other"
    if drift == "network":
        cluster.docker.return_value = "other"
    if drift == "namespace":
        cluster.k.return_value = {"metadata": {"uid": "other"}}
    if drift == "kubeconfig":
        cluster.config.write_text("changed")
    cluster.state = {}
    if drift:
        with pytest.raises(core.Failure):
            cluster.load()
        cluster.kind.assert_not_called()
        assert cluster.file.exists()
    else:
        cluster.load()
        assert cluster.state["namespace"] == "ns"
        assert cluster.env["KUBECONFIG"] == str(cluster.config)


@pytest.mark.parametrize("fault", ["dry_run", "restore", "rollout", "ownership", None])
def test_profile_transaction(cluster, monkeypatch, fault):
    source = dict(
        source=dict(source_commit="s"),
        images={m: dict(versioned_reference=m) for m in workloads.MODES},
    )
    monkeypatch.setattr(
        workloads,
        "render",
        lambda profile, *a: (dict(profile=profile), dict(native=profile, hybrid="stable")),
    )
    cluster.import_images = Mock(return_value={"native": "i", "hybrid": "j"})
    cluster.smoke = Mock(return_value="ready")
    assert cluster.apply("dev", source) == "ready"
    previous = json.loads(cluster.file.read_bytes())
    cluster.k.reset_mock()
    if fault == "dry_run":
        cluster.k.side_effect = RuntimeError("check")
        with pytest.raises(RuntimeError):
            cluster.apply("tuned", source)
        assert cluster.k.call_count == 1
    elif fault:
        if fault == "ownership":
            cluster.nodes.return_value = "different"
        cluster.smoke.side_effect = [
            RuntimeError("rollout"),
            RuntimeError("restore") if fault == "restore" else "ready",
        ]
        with pytest.raises(core.Failure) as exc:
            cluster.apply("tuned", source)
        assert {
            "ownership": "ownership changed",
            "restore": "restoration failed",
            "rollout": "restored and verified",
        }[fault] in exc.value.hint
        if fault != "ownership":
            assert any(
                c.kwargs.get("data") == json.dumps({"profile": "dev"})
                for c in cluster.k.call_args_list
            )
    else:
        assert cluster.apply("tuned", source) == "ready"
        assert json.loads(cluster.file.read_bytes())["profile"] == "tuned"
    if fault:
        assert cluster.state == previous == json.loads(cluster.file.read_bytes())
    cluster.import_images.assert_called_once_with(source)


@pytest.mark.parametrize("fault", ["node", "network", None])
def test_teardown_checks_residual_resources(cluster, fault):
    net = cluster.state["network"]
    cluster.nodes.return_value = "left" if fault == "node" else ""
    cluster.docker.side_effect = [net, "", net if fault == "network" else ""]
    if fault:
        with pytest.raises(core.Failure):
            cluster.remove()
        assert cluster.file.exists()
        if fault == "node":
            cluster.docker.assert_not_called()
    else:
        cluster.remove()
        assert not cluster.root.exists()
        assert call("network", "rm", net) in cluster.docker.call_args_list


@pytest.mark.parametrize("existing", [False, True])
def test_failed_up_only_removes_new_cluster(workspace, monkeypatch, existing):
    monkeypatch.setattr(workloads, "ROOT", workspace / "state")
    monkeypatch.setattr(workloads.environment, "docker", lambda: ("lab", {}))
    monkeypatch.setattr(kind_lab, "check_binary", Mock())
    monkeypatch.setattr(kind_lab, "KIND", workspace / "kind")
    monkeypatch.setattr(kind_lab, "preflight", Mock())
    monkeypatch.setattr(release, "resolve", lambda ctx: {})
    c = Mock()
    c.root = workloads.ROOT / "dev"
    if existing:
        c.root.mkdir(parents=True)
    c.apply.side_effect = RuntimeError("failed deploy")
    monkeypatch.setattr(workloads, "DevCluster", Mock(return_value=c))
    with pytest.raises(RuntimeError):
        workloads.run("kube-up")
    assert c.create.called == c.remove.called == (not existing)
    assert c.load.called == existing
    if not existing:
        assert workloads.run("kube-down") == workloads.run("kube-down") == dict(status="absent")


@pytest.mark.parametrize("fault", ["repeat", "tuned", "recover", None])
def test_workload_rehearsal_always_cleans(fault):
    c = Mock()
    c.name = "trial"
    c.state = dict(server="s", imports={})

    def pair(uid, config):
        row = dict(uid=uid, config=config, runtime="r", service="s")
        return {"native": row, "hybrid": row | dict(uid="h", config="h")}

    initial = pair("one", "dev")
    restored = pair("three", "dev")
    c.apply.side_effect = [
        initial,
        pair("oops", "dev") if fault == "repeat" else initial,
        initial if fault == "tuned" else pair("two", "tuned"),
        restored,
    ]
    c.smoke.return_value = restored if fault == "recover" else pair("four", "dev")
    source = dict(source=dict(source_commit="rev", source_tree="tree"))
    if fault:
        with pytest.raises(core.Failure):
            workloads.rehearse(c, source)
    else:
        assert workloads.rehearse(c, source)["cleaned"]
    c.remove.assert_called_once_with()


@pytest.mark.parametrize("fault", ["upgrade", "bad_release", "unchanged", None])
def test_trial_restores_changed_revision_even_on_interruption(monkeypatch, fault):
    c = Mock()
    trial = reliability.Trial(c, {"A": "old", "B": "new"}, {})
    rev = 1

    def operation(name):
        nonlocal rev
        if fault != "unchanged":
            rev += 1
        if fault == name:
            raise KeyboardInterrupt
        return dict(state=dict(revision=rev))

    def deployment():
        return {"metadata": {"annotations": {"deployment.kubernetes.io/revision": str(rev)}}}

    trial.deployment = deployment
    trial.prepare = lambda: dict(revision=rev)
    trial.upgrade = lambda: operation("upgrade")
    trial.bad_release = lambda: operation("bad_release")
    trial.replace = Mock(return_value={})
    trial.undo = Mock(side_effect=lambda target: operation("undo"))
    monkeypatch.setattr(reliability, "measure", lambda c, v, action: action())
    if fault:
        with pytest.raises(core.Failure if fault == "unchanged" else KeyboardInterrupt):
            trial.execute()
        trial.replace.assert_not_called()
    else:
        assert set(trial.execute()["steps"]) == {
            "upgrade",
            "undo",
            "failed",
            "recover",
            "replace",
        }
        trial.replace.assert_called_once_with({"revision": 5})
    assert trial.undo.call_args_list == {"upgrade": [call(1)], "unchanged": []}.get(
        fault, [call(1), call(3)]
    )


@pytest.mark.parametrize("started", [True, False])
def test_sampler_failure_never_duplicates_undo(monkeypatch, started):
    trial = reliability.Trial(Mock(), {}, {})
    trial.undo = Mock()

    def sample(c, version, action):
        if started:
            action()
        raise TimeoutError

    monkeypatch.setattr(reliability, "measure", sample)
    with pytest.raises(TimeoutError):
        trial.restore("A", 7)
    trial.undo.assert_called_once_with(7)


@pytest.mark.parametrize("stage", ["build", "create", "apply", "trial"])
def test_reliability_partial_failure_cleanup(monkeypatch, workspace, stage):
    c = Mock()
    c.state = dict(refs={"native": "a"}, imports={"native": "i"})
    monkeypatch.setattr(reliability, "ROOT", workspace / "trial")
    monkeypatch.setattr(reliability.environment, "docker", lambda: ("lab", {}))
    monkeypatch.setattr(reliability, "DevCluster", Mock(return_value=c))
    monkeypatch.setattr(reliability, "control", lambda c: {})
    monkeypatch.setattr(reliability, "candidate", lambda *args: nullcontext(("b", "j")))
    monkeypatch.setattr(kind_lab, "preflight", Mock())
    monkeypatch.setattr(release, "identity", lambda: {})

    def build(ctx, source, uid, images):
        images.update(native="partial")
        if stage == "build":
            raise TimeoutError

    monkeypatch.setattr(release, "produce", build)
    remove = Mock()
    monkeypatch.setattr(release, "remove", remove)
    if stage in ("create", "apply"):
        getattr(c, stage).side_effect = TimeoutError
    monkeypatch.setattr(reliability.Trial, "execute", Mock(side_effect=TimeoutError))
    with pytest.raises(TimeoutError):
        reliability.run()
    remove.assert_called_once_with("lab", dict(native="partial"))
    assert c.remove.called == (stage in ("apply", "trial"))
    assert not list(reliability.ROOT.glob("*.json"))


@pytest.mark.parametrize("stop", ["build", "start", "source", "benchmark", "down", None])
def test_ephemeral_observability_never_adopts_viewer(workspace, monkeypatch, stop):
    state = workspace / "viewer.json"
    state.write_text("existing")
    monkeypatch.setattr(observability, "STATE", state)
    monkeypatch.setattr(observability, "ensure_images", Mock())
    monkeypatch.setattr(observability, "fingerprint", lambda: "inputs")
    monkeypatch.setattr(observability.environment, "docker", lambda: ("lab", {}))
    monkeypatch.setattr(
        release,
        "identity",
        Mock(side_effect=[{}, dict(change=True) if stop == "source" else {}]),
    )

    def produce(ctx, source, uid, images):
        images["native"] = "trial"
        if stop == "build":
            raise TimeoutError

    monkeypatch.setattr(release, "produce", produce)
    remove = Mock()
    monkeypatch.setattr(release, "remove", remove)
    stack = Mock()
    stack.benchmark.return_value = dict(receipt="verified")
    if stop in ("start", "benchmark", "down"):
        getattr(stack, stop).side_effect = TimeoutError
    monkeypatch.setattr(observability, "Stack", Mock(return_value=stack))
    if stop:
        with pytest.raises(core.Failure if stop == "source" else TimeoutError):
            observability.run("obs-verify")
    else:
        assert observability.run("obs-verify") == dict(receipt="verified", cleaned=True)
    assert stack.down.called == (stop not in ("start", "build"))
    remove.assert_called_once_with("lab", dict(native="trial"))
    assert state.read_text() == "existing"


@pytest.mark.parametrize("failure", ["collision", "up", "rules", "status", None])
def test_viewer_start_cleanup_boundary(failure):
    stack = object.__new__(observability.Stack)
    stack.data = {}
    stack.resources = Mock(
        return_value={"container": ["other"] if failure == "collision" else []}
    )
    stack.owned = Mock()
    stack.call = Mock()
    stack.down = Mock()
    stack.status = Mock(return_value="ready")
    if failure == "up":
        stack.call.side_effect = TimeoutError
    if failure == "rules":
        stack.call.side_effect = [None, TimeoutError]
    if failure == "status":
        stack.status.side_effect = TimeoutError
    if failure:
        with pytest.raises(core.Failure if failure == "collision" else TimeoutError):
            stack.start()
    else:
        assert stack.start() == "ready"
    assert stack.down.called == (failure not in (None, "collision"))


@pytest.mark.parametrize("failure", ["owner", "missing", "version", "fault", None])
def test_activation_checks_references_before_switching(monkeypatch, failure):
    import httpx

    ci = Mock()
    ci.source.return_value = {"config": "test"}
    ci.cfg.modes.return_value = ("native", "hybrid")
    ci.cfg.gateway.side_effect = lambda m: m
    ci.catalog.select.return_value = nullcontext()
    ci.owned_project.side_effect = lambda *_: nullcontext()
    ci.gateway.start_services.return_value = {
        m: {"url": "http://fixture.invalid"} for m in ci.cfg.modes.return_value
    }
    ci.inspected.return_value = {"images": {}}
    server = Mock()
    server.name = "loopback"
    server.resolve.return_value = {"top": "unknown" if failure == "missing" else "top"}
    if failure == "owner":
        server.owner.side_effect = RuntimeError
    report = selector_report()
    report.update(
        config=delivery.policy.bound(ci.source()),
        platform="linux/arm64",
        _host={"builder": "lab"},
    )
    for slot in "ab":
        report["sets"][slot].update(
            candidate={"version": slot},
            rows={"evaluation": dict(top="top", config="id", consumer="image", lock="lock")},
        )
    client = Mock()
    client.get.return_value.json.return_value = {
        "info": {"version": "x" if failure == "version" else "b"}
    }
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: nullcontext(client))
    monkeypatch.setattr(delivery, "volume", Mock(return_value=60))
    selection = {"evaluation": {"image_id": "image"}}
    if failure in ("owner", "missing", "version"):
        with pytest.raises(RuntimeError if failure == "owner" else core.Failure):
            delivery.activate(ci, server, report, selection, "b", False)
        if failure != "version":
            ci.catalog.select.assert_not_called()
        delivery.volume.assert_not_called()
    else:
        event = delivery.activate(ci, server, report, selection, "b", failure == "fault")
        assert event["cleaned"] and event["samples"] == 60
        assert event["code"] == (6 if failure == "fault" else 0)
        assert ci.gateway.replacement_probe.call_count == 2
