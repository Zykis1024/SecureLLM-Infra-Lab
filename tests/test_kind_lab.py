"""Local cluster policy tests. These tests never contact a live cluster."""

import json
import subprocess

import pytest
import yaml

from scripts.ops import kind_lab as lab
from scripts.ops.core import Failure

NAME = "sl51-123456abcdef"


@pytest.mark.parametrize("client", ["v1.35.8", "v1.36.1", "v1.37.0"])
def test_client(client):
    lab.compatible(client, "v1.36.4")


@pytest.mark.parametrize(
    "client,server",
    [
        ("v1.34.9", "v1.36.4"),
        ("v1.38.1", "v1.36.4"),
        ("v1.36.1", "v1.36.3"),
        ("v1.36.1", "v1.36.4-dev"),
    ],
)
def test_wrong_versions(client, server):
    with pytest.raises(Failure):
        lab.compatible(client, server)


@pytest.mark.parametrize("key", ["image", "extraPortMappings", "extraMounts"])
def test_cluster_boundaries(key):
    obj = yaml.safe_load(lab.CLUSTER.read_text())
    lab.validate_cluster(obj)
    obj["nodes"][0][key] = "unexpected"
    with pytest.raises(Failure):
        lab.validate_cluster(obj)


def test_public_endpoint():
    obj = yaml.safe_load(lab.CLUSTER.read_text())
    obj["networking"]["apiServerAddress"] = "0.0.0.0"
    with pytest.raises(Failure):
        lab.validate_cluster(obj)


def test_isolated_context(tmp_path):
    args = lab.kubeargs(NAME, tmp_path / "temp")
    assert args[1:7] == [
        "--kubeconfig",
        str(tmp_path / "temp"),
        "--context",
        "kind-" + NAME,
        "--namespace",
        "sl-lab",
    ]
    with pytest.raises(Failure):
        lab.kubeargs("default", tmp_path)


def test_fixture():
    token = "x" * 43
    rendered = lab.render("gateway:trial", token)
    assert token not in json.dumps(rendered)
    config, secret, service, deploy, client = rendered["items"]
    assert secret["metadata"]["name"] == "lab-access"
    assert config["data"]["SECURELLM_RATE_LIMIT_REQUESTS"] == "60"
    assert service["spec"]["type"] == "ClusterIP"
    template = deploy["spec"]["template"]
    assert service["spec"]["selector"] == template["metadata"]["labels"]
    for pod in (template["spec"], client["spec"]):
        assert not pod["automountServiceAccountToken"]
        assert pod["securityContext"]["runAsNonRoot"]
        (c,) = pod["containers"]
        assert c["imagePullPolicy"] == "Never" and c["image"] == "gateway:trial"
        assert c["securityContext"]["readOnlyRootFilesystem"]
        assert c["securityContext"]["capabilities"]["drop"] == ["ALL"]
        assert set(c["resources"]) == {"requests", "limits"}
    assert "env" not in client["spec"]["containers"][0]
    for p in ("startupProbe", "livenessProbe", "readinessProbe"):
        assert template["spec"]["containers"][0][p]["httpGet"]["path"] == "/health"


@pytest.mark.parametrize(
    "uid,ready,ending,expected",
    [
        ("new", True, False, True),
        ("old", True, False, False),
        ("new", False, False, False),
        ("new", True, True, False),
    ],
)
def test_endpoint(uid, ready, ending, expected):
    ep = dict(conditions=dict(ready=ready, terminating=ending), targetRef=dict(uid=uid))
    assert lab.endpoint_ready(dict(items=[dict(endpoints=[ep])]), "new") is expected


def test_checksum(tmp_path):
    binary = tmp_path / "kind"
    binary.write_bytes(b"wrong")
    with pytest.raises(Failure):
        lab.check_binary(binary)


def test_cleanup_on_create_failure(monkeypatch, tmp_path):
    row = dict(
        versioned_reference="native:demo",
        source_commit="a" * 40,
        source_tree="b" * 40,
        image_id="mock",
        inputs_digest="c" * 64,
    )
    monkeypatch.setattr(lab.release, "resolve", lambda ctx: dict(images=dict(native=row)))
    from contextlib import nullcontext

    from scripts.ops import transport

    monkeypatch.setattr(
        transport, "frozen", lambda *_: nullcontext((b'{"config":{"digest":"fake"}}', {}))
    )
    seen = []

    def fake(args, env, stage, *rest, **kwargs):
        seen.append(args)
        if stage == "docker network" and "create" in args:
            return "networkid"
        if stage == "kind create":
            raise Failure(6, "timeout")
        if "ls" in args and not any("rm" in a for a in seen):
            return "networkid"
        return ""

    monkeypatch.setattr(lab, "call", fake)
    report = {}
    with pytest.raises(Failure, match="timeout"):
        lab.live("desktop-linux", {}, report, tmp_path / "config", NAME)
    assert report["cleaned"]
    assert any("delete" in a and NAME in a for a in seen)
    assert any(a[-2:] == ["rm", "networkid"] for a in seen)


def test_no_child_output(monkeypatch):
    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "example", stderr="synthetic-private")

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(Failure) as err:
        lab.call(["example"], {}, "probe")
    assert "synthetic-private" not in str(err.value)


def test_import_identity():
    config = "sha256:" + "3" * 64
    lab.check_import(config, dict(id=config))
    with pytest.raises(Failure):
        lab.check_import(config, dict(id="sha256:" + "4" * 64))


@pytest.mark.parametrize("condition", ["recovered", "unavailable", "wrong-address"])
def test_bounded_health_wait(condition, monkeypatch):
    from io import BytesIO

    from scripts.ops import kind_probe as probe

    calls = []

    def lookup(name):
        calls.append(name)
        if condition == "wrong-address":
            return "10.0.0.3"
        if condition == "unavailable" or len(calls) < 3:
            raise ConnectionRefusedError
        return "10.0.0.2"

    class Client:
        def request(self, method, path):
            assert (method, path) == ("GET", "/health")

        def getresponse(self):
            response = BytesIO(b'{"status":"ok"}')
            response.status = 200
            return response

        def close(self):
            pass

    monkeypatch.setattr(probe.socket, "gethostbyname", lookup)
    monkeypatch.setattr(probe.http.client, "HTTPConnection", lambda *args, **kwargs: Client())
    monkeypatch.setattr(probe.time, "sleep", lambda _: None)
    if condition == "recovered":
        assert probe.connect("10.0.0.2")[1] == 3
    else:
        with pytest.raises(RuntimeError):
            probe.connect("10.0.0.2")
        assert len(calls) == (1 if condition == "wrong-address" else 6)
