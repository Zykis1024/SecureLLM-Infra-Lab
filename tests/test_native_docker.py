"""Native tooling contracts without a live daemon, published port or network."""

import json
import subprocess
from contextlib import nullcontext
from time import time
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest

from scripts.docker import images, native, parity, runtime


@pytest.fixture
def lab(tmp_path, monkeypatch):
    item = native.Local("desktop-linux")
    item.out = tmp_path
    monkeypatch.setattr(item, "docker", Mock())
    return item


@pytest.mark.parametrize("name", ["Dockerfile", "uv.lock", ".dockerignore"])
def test_missing_input(tmp_path, monkeypatch, name):
    monkeypatch.chdir(tmp_path)
    for path in set(native.INPUTS + images.CONFIG + ("app/main.py",)) - {name}:
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.touch()
    with pytest.raises(RuntimeError, match="inputs"):
        native.inputs()


def test_collision(lab):
    lab.docker.side_effect = ["exists", json.dumps({native.OWNER: "another"})]
    with pytest.raises(RuntimeError, match="conflict"):
        lab.protect(native.TAG)
    assert all(c.args[0] == "image" for c in lab.docker.call_args_list)


def test_build_failure(lab, monkeypatch):
    monkeypatch.setattr(images, "git", Mock(side_effect=["", "1" * 40, "1"]))
    monkeypatch.setattr(images.Build, "stage", lambda self, root: None)
    lab.docker.side_effect = ["", "", "", SystemExit(42), ""]
    with pytest.raises(SystemExit) as problem:
        lab.build()
    assert problem.value.code == 42
    cmd = lab.docker.call_args_list[-2].args
    assert cmd[:2] == ("buildx", "build")
    assert not native.Path(cmd[-1]).exists()


@pytest.mark.parametrize("code", [37, 130, 143])
def test_cleanup_preserves_primary_failure(lab, code):
    lab.docker.side_effect = ["", "owned", "", ""]
    with pytest.raises(SystemExit) as failure, lab.resources():
        raise SystemExit(code)
    assert failure.value.code == code
    calls = [c.args for c in lab.docker.call_args_list]
    assert calls[2] == ("container", "rm", "-f", "owned")
    assert all(c[-1] == "label=" + lab.label for c in (calls[0], calls[1], calls[3]))


def test_cli_error_hidden_and_exit_code(monkeypatch, capsys):
    monkeypatch.setattr(
        subprocess,
        "run",
        Mock(return_value=subprocess.CompletedProcess([], 43, "private", "private")),
    )
    with pytest.raises(SystemExit) as failure:
        native.Local("desktop-linux").inspect()
    assert failure.value.code == 43
    assert "private" not in capsys.readouterr().err


def test_start_failure(lab):
    lab.docker.side_effect = SystemExit(41)
    with pytest.raises(SystemExit) as problem:
        runtime.start(lab, "owned", 0)
    assert problem.value.code == 41


def test_runtime_settings_transient(lab):
    lab.docker.return_value = "d" * 64
    keys = parity.identities()
    settings = keys.settings()
    runtime.create(lab, "image", settings)
    call = lab.docker.call_args
    keys.check_private(str(call.args))
    assert call.kwargs["env"] == settings
    assert lab.label in call.args and "127.0.0.1::8000" in call.args
    assert not list(lab.out.iterdir())


@pytest.mark.parametrize("healthy", [False, True])
def test_readiness_timeout(healthy, lab, monkeypatch):
    monkeypatch.setattr(runtime, "ready", lambda _: healthy)
    monkeypatch.setattr(runtime.httpx, "Client", lambda **kw: nullcontext())
    monkeypatch.setattr(runtime, "monotonic", Mock(side_effect=[0, 0, 1, 2, 3, 4, 99]))
    monkeypatch.setattr(runtime, "sleep", lambda _: None)
    lab.docker.side_effect = lambda *a: {
        "start": "owned",
        "port": "127.0.0.1:4321",
        "container": "true 0 false starting" if "Running" in str(a) else "unhealthy",
    }[a[0]]
    with pytest.raises(TimeoutError):
        runtime.start(lab, "owned", 0)


def test_bad_health_body():
    client = Mock()
    client.get.return_value = httpx.Response(200, json={"status": "other"})
    assert not runtime.ready(client)


def test_normalize_and_compare():
    def chat():
        return dict(
            id="chatcmpl-" + uuid4().hex,
            created=int(time()),
            object="chat.completion",
            model="mock",
            choices=[
                dict(
                    index=0,
                    message=dict(role="assistant", content="Mock: ok"),
                    finish_reason="stop",
                )
            ],
        )

    a = parity.normalized(chat(), 200, "ok")
    b = parity.normalized(chat(), 200, "ok")
    assert parity.compare({"a": a}, {"a": b})["matches"] == 1
    assert parity.compare({"a": a, "b": b}, {"a": "other"})["differences"] == ["a", "b"]
    for patch in ({"id": "bad"}, {"created": 0}, {"model": "other"}):
        with pytest.raises((AssertionError, ValueError)):
            parity.normalized({**chat(), **patch}, 200, "ok")


def test_audit_privacy():
    keys = parity.identities()
    with pytest.raises(AssertionError):
        parity.Suite(keys).audit("", keys.headers("quota")["Authorization"])


def test_resource_units():
    assert runtime.size("1.5KiB") == 1536
    assert runtime.size("1.5kB") == 1500
    assert runtime.size("512MiB") == 536870912
