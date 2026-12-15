"""Exercise workload contracts without requiring Docker or a Kubernetes client."""

import copy
import json
from unittest.mock import Mock

import pytest
import yaml

from scripts.ops import workload_client as client
from scripts.ops import workload_config as cfg
from scripts.ops import workloads as ops
from scripts.ops.core import Failure


def read(rel):
    return yaml.safe_load((cfg.ROOT.parent / rel).read_text())


def objects(profile="dev"):
    # Project the small fixture from source YAML. Live tests use real kubectl kustomize.
    client = read("client/client.yaml")
    docs = [client]
    for mode in cfg.MODES:
        service = read("base/service.yaml")
        deployment = read("base/deployment.yaml")
        overlay = read(f"modes/{mode}/kustomization.yaml")
        selector = {"app": "gateway", **overlay["labels"][0]["pairs"]}
        name = "gateway" + overlay["nameSuffix"]
        deployment["metadata"]["name"] = service["metadata"]["name"] = name
        service["spec"]["selector"] = selector.copy()
        spec = deployment["spec"]
        spec["selector"]["matchLabels"] = selector.copy()
        spec["template"]["metadata"]["labels"] = selector.copy()
        c = spec["template"]["spec"]["containers"][0]
        c["image"] = overlay["images"][0]["newName"] + ":unbound"
        cm = "settings-" + mode + "-1234567890"
        c["envFrom"][0]["configMapRef"]["name"] = cm
        patch = yaml.safe_load(overlay["patches"][0]["patch"])
        c["env"][0]["valueFrom"]["secretKeyRef"]["name"] = patch[0]["value"]
        defaults = read("base/kustomization.yaml")["configMapGenerator"][0]["literals"]
        overrides = overlay["configMapGenerator"][0]["literals"]
        data = dict(entry.split("=", 1) for entry in defaults + overrides)
        if mode == "native" and profile == "tuned":
            change = read("overlays/tuned/kustomization.yaml")["patches"][0]
            data[cfg.LIMIT] = yaml.safe_load(change["patch"])[0]["value"]
        docs.extend(
            [
                deployment,
                service,
                dict(kind="ConfigMap", metadata=dict(name=cm), data=data, immutable=True),
            ]
        )
    for obj in docs:
        obj["metadata"]["namespace"] = cfg.NS
    return docs


@pytest.mark.parametrize("profile", cfg.PROFILES)
def test_binding(profile, monkeypatch):
    monkeypatch.setattr(cfg, "call", lambda *_: yaml.safe_dump_all(objects(profile)))
    images = {m: dict(versioned_reference=m + ":local") for m in cfg.MODES}
    data, refs = cfg.render(profile, {}, images)
    assert list(refs) == list(cfg.MODES)
    assert "unbound" not in json.dumps(data)
    assert "hybrid:local" in json.dumps(data)


@pytest.mark.parametrize(
    "case",
    [
        "namespace",
        "service",
        "selector",
        "duplicate",
        "pod",
        "secret",
        "pull",
        "identity",
        "volume",
        "probe",
        "registry",
        "profile",
        "client",
        "immutable",
        "digest",
        "capabilities",
        "cpu",
    ],
)
def test_reject_drift(case):
    docs = objects()
    pod = docs[1]["spec"]["template"]["spec"]
    c = pod["containers"][0]
    if case == "namespace":
        docs[2]["metadata"]["namespace"] = "default"
    if case == "service":
        docs[2]["spec"]["type"] = "NodePort"
    if case == "selector":
        docs[2]["spec"]["selector"]["mode"] = "hybrid"
    if case == "duplicate":
        docs.append(docs[1])
    if case == "pod":
        pod["hostNetwork"] = True
    if case == "secret":
        c["env"][0]["valueFrom"]["secretKeyRef"]["name"] = "other"
    if case == "pull":
        c["imagePullPolicy"] = "Always"
    if case == "identity":
        pod["securityContext"]["runAsUser"] = 0
    if case == "volume":
        pod["volumes"].clear()
    if case == "probe":
        c["readinessProbe"]["httpGet"]["path"] = "/"
    if case == "registry":
        c["env"][0]["value"] = "bad"
    if case == "profile":
        docs[3]["data"][cfg.LIMIT] = "0"
    if case == "client":
        docs[0]["spec"]["template"]["spec"]["containers"][0]["env"] = [{}]
    if case == "immutable":
        docs[3]["immutable"] = False
    if case == "digest":
        docs[3]["data"][cfg.REGISTRY] = "fake"
    if case == "capabilities":
        c["securityContext"]["capabilities"]["add"] = ["ALL"]
    if case == "cpu":
        del c["resources"]["requests"]["cpu"]
    with pytest.raises(Failure):
        cfg.validate(docs, "dev")


def test_generated_registry():
    secret = cfg.registry("native", "a" * 43)
    assert secret["immutable"] and "a" * 43 not in json.dumps(secret)
    assert secret["metadata"]["name"] == "lab-access-native"


@pytest.mark.parametrize("key", ["", "a" * 42, "a" * 44, " " * 43])
def test_wrong_test_key(key):
    with pytest.raises(Failure):
        cfg.registry("native", key)


@pytest.mark.parametrize("key", ["context", "schema", "network", "name", "node", "kube_sha"])
def test_reject_other_owner(key):
    state = dict(
        context="desktop-linux",
        schema=1,
        network="a" * 64,
        name="sl52-" + "1" * 12,
        node="b" * 64,
        kube_sha="c" * 64,
    )
    ops.check_identity(state, "desktop-linux")
    state[key] = "other"
    with pytest.raises(Failure):
        ops.check_identity(state, "desktop-linux")


@pytest.mark.parametrize("mode", cfg.MODES)
@pytest.mark.parametrize("field", ["uid", "config", "service", "runtime"])
def test_rollout_drift(mode, field):
    old = {m: dict(uid="a", config="b", service="c", runtime="d") for m in cfg.MODES}
    new = copy.deepcopy(old)
    ops.check_transition(old, new, False)
    new["native"].update(uid="new", config="new")
    ops.check_transition(old, new, True)
    new[mode][field] = (
        old[mode][field] if mode == "native" and field in ("uid", "config") else "x"
    )
    with pytest.raises(Failure):
        ops.check_transition(old, new, True)


def test_cleanup_on_workload_failure():
    class Broken:
        name = "isolated"
        state = {"server": "mock"}

        def create(self):
            self.removed = False

        def apply(self, *args):
            raise Failure(6, "synthetic")

        def remove(self):
            self.removed = True

    lab = Broken()
    with pytest.raises(Failure):
        ops.rehearse(lab, dict(source=dict(source_commit="a", source_tree="b")))
    assert lab.removed


@pytest.mark.parametrize("fault", ["rollout", "restore", "preflight", "owner", "release"])
def test_profile_recovery_boundaries(monkeypatch, fault):
    cluster = object.__new__(ops.DevCluster)
    refs = dict(native="n", hybrid="h")
    cluster.state = dict(refs=refs, commit="current", profile="dev", imports={}, configs="dev")
    cluster.env = {}
    source = dict(
        images={k: dict(versioned_reference=v) for k, v in refs.items()},
        source=dict(source_commit="changed" if fault == "release" else "current"),
    )
    applied = []

    def deploy(body):
        applied.append(json.loads(body))
        if len(applied) == 1 or fault == "restore":
            raise Failure(6, "rollout")

    def owner():
        if fault == "owner":
            raise Failure(6, "owner")

    def preflight(*args, **kwargs):
        assert "--dry-run=server" in args
        if fault == "preflight":
            raise Failure(6, "preflight")

    monkeypatch.setattr(ops, "render", lambda profile, *_: (profile, profile))
    monkeypatch.setattr(cluster, "deploy", deploy)
    monkeypatch.setattr(cluster, "owner", owner)
    monkeypatch.setattr(cluster, "k", preflight)
    monkeypatch.setattr(cluster, "import_images", lambda _: {})
    match = dict(
        rollout="restored and verified",
        restore="restoration failed",
        owner="owner",
        preflight="preflight",
        release="rollout",
    )
    with pytest.raises(Failure, match=match[fault]):
        cluster.apply("tuned", source)
    assert cluster.state["profile"] == "dev"
    expected = {"owner": ["tuned"], "preflight": [], "release": ["tuned"]}
    assert applied == expected.get(fault, ["tuned", "dev"])


@pytest.mark.parametrize("stage", ["connect", "exhausted", "send", "receive"])
def test_chat_never_replays(monkeypatch, stage):
    connection = Mock()
    connection.getresponse.return_value.status = 200
    connection.getresponse.return_value.read.return_value = b"{}"
    monkeypatch.setattr(client.http.client, "HTTPConnection", Mock(return_value=connection))
    monkeypatch.setattr(client.time, "sleep", lambda _: None)
    if stage == "connect":
        connection.connect.side_effect = [TimeoutError(), None]
        assert client.post("service", "{}", {}) == (200, {}, 2)
    else:
        method = {"exhausted": "connect", "send": "request", "receive": "getresponse"}[stage]
        getattr(connection, method).side_effect = TimeoutError()
        with pytest.raises(TimeoutError):
            client.post("service", "{}", {})
    assert connection.request.call_count == int(stage != "exhausted")
    assert connection.connect.call_count == {"connect": 2, "exhausted": 6}.get(stage, 1)
    assert connection.close.call_count == connection.connect.call_count
