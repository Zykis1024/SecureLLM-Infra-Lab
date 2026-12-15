"""Unit tests for the Compose contracts. No running daemon, ports or SDK required."""

import json
import subprocess
from unittest.mock import MagicMock, Mock

import httpx
import pytest
import yaml

from integration.compose import client
from scripts.docker import compose as cli
from scripts.docker import compose_config as cfg
from scripts.docker import compose_gateway as gw
from scripts.docker import compose_project as cp
from scripts.docker import compose_storage as storage


@pytest.fixture
def project():
    p = cp.Project("desktop-linux", ["native"])
    p.docker = Mock()
    return p


@pytest.mark.parametrize("target", sorted(cfg.HISTORY))
def test_pinned_input_manifest(target):
    row = cfg.HISTORY[target]
    assert cfg.sha(cfg.encoded(row["input_sha256"])) == row["inputs_digest"]
    assert row["build"]["input_sha256"] == row["inputs_digest"]


def test_runtime_rejects_changed_source(monkeypatch):
    def altered(target):
        return {**cfg.HISTORY[target]["input_sha256"], "app/main.py": "0" * 64}

    monkeypatch.setattr(cfg, "inputs", altered)
    with pytest.raises(RuntimeError, match="build inputs"):
        cfg.source()


def test_declared_profiles_and_source():
    # Inspect declarations independently of the historical gateway revision.
    services = cfg.source(check_inputs=False)["services"]
    assert {n: v["profiles"][0] for n, v in services.items()} == cfg.PROFILES
    assert services[cfg.WRITER]["image"] == services[cfg.CLIENT]["image"]


@pytest.mark.parametrize(
    "key,value",
    [
        ("user", "0:0"),
        ("privileged", True),
        ("read_only", False),
        ("cap_add", ["ALL"]),
        ("cap_drop", []),
        ("security_opt", []),
        ("tmpfs", []),
        ("cpus", 2),
        ("pids_limit", None),
        ("mem_limit", "1m"),
        ("init", True),
        ("stop_grace_period", "1s"),
        ("profiles", ["hybrid"]),
        ("restart", "always"),
        ("network_mode", "host"),
        ("networks", ["default"]),
        ("ports", ["8000:8000"]),
        ("volumes", [".:/app"]),
        ("image", "latest"),
        ("pull_policy", "always"),
        ("command", ["test"]),
        ("entrypoint", ["test"]),
        ("env_file", [".env"]),
        ("environment", {}),
        ("pid", "host"),
        ("ipc", "host"),
        ("healthcheck", {"disable": True}),
        ("depends_on", ["gateway-hybrid"]),
        ("build", "."),
        ("devices", ["other"]),
    ],
)
def test_service_drift(key, value):
    item = cfg.source(check_inputs=False)["services"]["gateway-native"]
    with pytest.raises(RuntimeError):
        cfg.check_service("gateway-native", {**item, key: value}, False)


@pytest.mark.parametrize(
    "service,key,bad",
    [
        (cfg.WRITER, "network_mode", None),
        (cfg.WRITER, "networks", ["default"]),
        (cfg.WRITER, "volumes", []),
        (cfg.READER, "volumes", [cfg.VOLUME + ":/var/tmp"]),
        (cfg.CLIENT, "ports", ["8000"]),
        (cfg.CLIENT, "volumes", []),
        (cfg.CLIENT, "environment", {"extra": "a"}),
        (cfg.CLIENT, "entrypoint", None),
        (cfg.CLIENT, "command", ["remote"]),
    ],
)
def test_job_drift(service, key, bad):
    item = cfg.source(check_inputs=False)["services"][service]
    with pytest.raises(RuntimeError):
        cfg.check_service(service, {**item, key: bad}, False)


def test_duplicate_declaration():
    with pytest.raises(RuntimeError):
        yaml.load("user: a\nuser: b", Loader=cfg.ComposeLoader)


@pytest.mark.parametrize(
    "value",
    ["", "native:8000", "../foo", "gateway-hybrid", "example.org", "dual", "http://localhost"],
)
def test_client_target_restriction(value):
    with pytest.raises(ValueError):
        client.address(value)


@pytest.mark.parametrize(
    "value", ["", "..", "A" * 32, "g" * 32, "a" * 31, "a" * 33, "other-project"]
)
def test_project_scope(value):
    with pytest.raises(RuntimeError):
        cp.Project("desktop-linux", ["native"], value)


@pytest.mark.parametrize(
    "value",
    [
        [],
        ["unknown"],
        ["up"],
        ["down", "native"],
        ["integration", "all"],
        ["test", "other"],
        ["test", "native", "hybrid"],
    ],
)
def test_invalid_cli(value):
    with pytest.raises(SystemExit) as exc:
        cli.parse(value)
    assert exc.value.code == 2


def test_context_and_configuration_isolation(project, monkeypatch):
    monkeypatch.setenv("COMPOSE_FILE", "ignored")
    monkeypatch.setenv("COMPOSE_PROFILES", "unrelated")
    monkeypatch.setenv("SECURELLM_GUARDRAILS_MODE", "hybrid")
    run = Mock(return_value=subprocess.CompletedProcess([], 0, "ok", ""))
    monkeypatch.setattr(cp.subprocess, "run", run)
    assert project.compose("config", entry_profiles=[]) == "ok"
    command = run.call_args.args[0]
    assert command[:4] == ["docker", "--context", "desktop-linux", "compose"]
    assert "--profile" not in command and project.name in command and "/dev/null" in command
    kwargs = run.call_args.kwargs
    assert not any(k.startswith("COMPOSE_") for k in kwargs["env"])
    assert "SECURELLM_GUARDRAILS_MODE" not in kwargs["env"]
    assert cfg.REGISTRY in kwargs["env"] and kwargs["env"][cfg.REGISTRY] not in str(command)
    assert kwargs["timeout"] > 0


def test_nonzero_cli_redaction(project, monkeypatch, capsys):
    monkeypatch.setattr(
        cp.subprocess,
        "run",
        Mock(return_value=subprocess.CompletedProcess([], 1, "private", "private")),
    )
    with pytest.raises(RuntimeError):
        project.compose("config")
    assert "private" not in str(capsys.readouterr())


def test_external_timeout(project, monkeypatch):
    monkeypatch.setattr(
        cp.subprocess, "run", Mock(side_effect=subprocess.TimeoutExpired("docker", 1))
    )
    with pytest.raises(subprocess.TimeoutExpired):
        project.compose("up")


@pytest.mark.parametrize("kind", ["volume", "container", "network"])
def test_owner_disagreement(project, kind):
    project.docker.side_effect = ["a", "b"]
    with pytest.raises(RuntimeError, match="owner"):
        project.ids(kind)


def test_unexpected_volume(project):
    project.docker.return_value = "other"
    with pytest.raises(RuntimeError, match="volume name"):
        project.ids("volume")


def test_refuse_collision(project):
    project.resources_now = Mock(return_value={"container": {"existing"}})
    project.cleanup = Mock()
    with pytest.raises(RuntimeError, match="collision"), project.isolated():
        pytest.fail("entered project")
    project.cleanup.assert_not_called()


@pytest.mark.parametrize("exc", [KeyboardInterrupt(), RuntimeError(), SystemExit(130)])
def test_failed_run_is_cleaned(project, exc):
    project.assert_fresh = Mock()
    project.cleanup = Mock()
    with pytest.raises(type(exc)), project.isolated():
        raise exc
    project.cleanup.assert_called_once()


def test_idempotent_stop_without_resources(project):
    project.compose = Mock()
    project.docker.return_value = ""
    project.down()
    project.down()
    project.compose.assert_not_called()


def test_stale_container_rejected(project):
    project.compose = Mock(return_value="stale")
    project.docker.return_value = "new"
    with pytest.raises(RuntimeError):
        project.service_id("gateway-native")


@pytest.mark.parametrize(
    "value", ["0.0.0.0:8000", "[::]:8000", "127.0.0.1:65536", "127.0.0.1:0", ""]
)
def test_port_scope(project, value):
    project.docker.return_value = value
    with pytest.raises(RuntimeError):
        gw.endpoint(project, "cid")


def test_readonly_export(project, tmp_path):
    project.job = Mock(return_value=json.dumps({"a/item": "ok\n"}))
    receipt = storage.export(project, "/var/tmp/example", tmp_path / "out")
    assert receipt == {"a/item": cfg.sha(b"ok\n")}
    assert project.job.call_args.args[0] == cfg.READER
    with pytest.raises(FileExistsError):
        storage.export(project, "/var/tmp/example", tmp_path / "out")


@pytest.mark.parametrize("name", ["../example", "/outside", "sub/../../outside"])
def test_export_scope(project, name, tmp_path):
    project.job = Mock(return_value=json.dumps({name: "data"}))
    with pytest.raises(RuntimeError):
        storage.export(project, "/var/tmp/example", tmp_path / "out")


def test_dns_match_required(project):
    project.job = Mock(
        return_value=json.dumps({"service": "gateway-native", "ip": "192.0.2.1"})
    )
    with pytest.raises(RuntimeError, match="DNS"):
        gw.internal(project, "native", "192.0.2.2", False)


def test_client_response_checks(monkeypatch):
    monkeypatch.setattr(client.socket, "gethostbyname", lambda n: "192.0.2.1")
    http = MagicMock()
    monkeypatch.setattr(client.httpx, "Client", http)
    reply = http.return_value.__enter__.return_value.get
    reply.return_value = httpx.Response(200, json={"status": "ok"})
    result = client.execute("native", {}, gw.parity.Suite)
    assert result["ip"] == "192.0.2.1"
    assert http.call_args.kwargs["base_url"] == "http://gateway-native:8000"
    assert not http.call_args.kwargs["trust_env"]
    reply.return_value = httpx.Response(503)
    with pytest.raises(RuntimeError):
        client.execute("hybrid", {}, gw.parity.Suite)
    reply.return_value = httpx.Response(200, text="bad JSON")
    with pytest.raises(ValueError):
        client.execute("hybrid", {}, gw.parity.Suite)
    for error in (httpx.ConnectError, httpx.ReadTimeout):
        reply.side_effect = error("test")
        with pytest.raises(error):
            client.execute("native", {}, gw.parity.Suite)


def test_client_privacy():
    keys = client.ClientKeys({"case": "demo-private"})
    with pytest.raises(ValueError):
        keys.check_private("contains demo-private")


def test_config_projection_does_not_preserve_credentials(project):
    base = cfg.source(check_inputs=False)
    entry = base["services"]["gateway-native"]
    entry["environment"][cfg.REGISTRY] = "hidden-value"
    entry["mem_limit"] = "1073741824"
    entry["ports"] = [dict(target=8000, protocol="tcp", host_ip="127.0.0.1")]
    entry["labels"] = {cfg.LABEL: project.name}
    doc = {"name": project.name, "services": {"gateway-native": entry}}
    for category, k in (("networks", cfg.NETWORK), ("volumes", cfg.VOLUME)):
        doc[category] = {k: dict(labels=entry["labels"], name=project.name + "_" + k)}
    doc["networks"][cfg.NETWORK]["driver"] = "bridge"
    with pytest.MonkeyPatch.context() as m:
        m.setattr(cfg, "PROFILES", {"gateway-native": "native"})
        assert "hidden-value" not in json.dumps(cfg.effective(doc, project.name))
        doc["volumes"][cfg.VOLUME]["external"] = True
        with pytest.raises(RuntimeError):
            cfg.effective(doc, project.name)


def test_lifecycle_replaces_only_target(project):
    project.compose = Mock()
    project.service_id = Mock(side_effect=["original", "peer", "changed"])
    services = {
        "gateway-native": {"cid": "original", "url": "http://127.0.0.1:1"},
        "gateway-hybrid": {"cid": "peer", "url": "http://127.0.0.1:2"},
    }
    with pytest.MonkeyPatch.context() as m:
        m.setattr(gw, "stopped", Mock())
        m.setattr(gw.runtime, "ready", Mock(return_value=True))
        with pytest.raises(RuntimeError, match="identity"):
            gw.lifecycle(project, services)


def test_read_job_exit_failure(project, monkeypatch):
    project.compose = Mock(return_value="")
    project.docker.side_effect = ["job-id", "exited false 1"]
    monkeypatch.setattr(cfg, "inspect_service", Mock())
    with pytest.raises(RuntimeError, match="job exit"):
        project.job(cfg.READER, ["reproduce"])
    assert not project.report["jobs"]


def test_volume_never_removed_by_gateway_project(project):
    project.down = Mock()
    project.ids = Mock(return_value={project.volume})
    with pytest.raises(RuntimeError, match="volume outside"):
        project.cleanup()
    project.docker.assert_not_called()


def test_statistics_no_missing_values_filled_in():
    reports = [
        dict(
            selection="native",
            timings={"create_ms": v},
            services={"gateway-native": dict(running_ms=11, http_ms=12, healthy_ms=13)},
        )
        for v in [7, 3, 4]
    ]
    metrics = cli.statistics(reports, [])["native"]
    assert metrics["create_ms"] == dict(count=3, minimum=3, median=4, maximum=7)
    assert "restart_ms" not in metrics


def test_missing_identity_is_not_persisted(tmp_path, monkeypatch):
    state = tmp_path / "manual.json"
    monkeypatch.setattr(cli, "MANUAL", state)
    monkeypatch.setattr(cp.Project, "assert_fresh", Mock())
    monkeypatch.setattr(gw, "start_services", Mock(return_value={}))
    cli.manual("desktop-linux", "up", "dual")
    assert set(json.loads(state.read_text())) == {"run", "selection"}
    with pytest.raises(RuntimeError, match="already active"):
        cli.manual("desktop-linux", "up", "dual")
