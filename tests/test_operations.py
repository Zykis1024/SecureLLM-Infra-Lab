"""Offline contract tests. No live Docker daemon or network required."""

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from scripts.ops import __main__ as cli
from scripts.ops import core, environment, services, tasks

ROOT = Path(__file__).resolve().parents[1]


def make(*args, root=ROOT):
    return subprocess.run(
        ["make", "-s", "-C", root, *args], capture_output=True, text=True, timeout=10
    )


def test_help_default_and_coverage(tmp_path):
    folder = tmp_path / "checkout with spaces"
    folder.mkdir()
    (folder / "Makefile").write_bytes((ROOT / "Makefile").read_bytes())
    (folder / "help").touch()
    output = make(root=folder)
    assert output.returncode == 0 and output.stdout == make("help", root=folder).stdout
    names = [s.split()[0] for s in output.stdout.splitlines() if s.startswith("  ")]
    assert set(names) == tasks.PUBLIC | {"help"} and len(names) == len(set(names))
    assert set(p.name for p in folder.iterdir()) == {"Makefile", "help"}
    assert make("not-a-command", root=folder).returncode != 0


def test_make_error_propagation(tmp_path):
    (tmp_path / "Makefile").write_bytes((ROOT / "Makefile").read_bytes())
    folder = tmp_path / "scripts/ops"
    folder.mkdir(parents=True)
    (folder / "run.sh").write_text('echo "$1"\nexit 7\n')
    result = make("-j2", "up", "down", root=tmp_path)
    assert result.returncode == 2 and result.stdout.splitlines() == ["up"]


def test_make_no_execute():
    result = make("-n", "up-dual")
    assert result.returncode == 0 and "scripts/ops/run.sh" in result.stdout


def test_plans_resolve():
    for stages in tasks.PLANS.values():
        assert set(
            stages
        ) <= tasks.COMMANDS.keys() | tasks.CI_CHECKS | tasks.IMAGES | tasks.PLATFORM | {
            "shell",
            "doctor",
            "doctor-python",
        }
        assert len(stages) == len(set(stages))
    assert not set(tasks.PLANS["verify-python"]) & set(tasks.DOCKER_SUITE)
    assert tasks.PLANS["verify"][-1] == "verify-compose"


def test_argv_separation():
    for name, command in tasks.COMMANDS.items():
        assert isinstance(command, list) and all(isinstance(item, str) for item in command)
        assert command[0] not in ("sh", "bash")
        if name.startswith("test"):
            assert "-W" in command and "error" in command


@pytest.mark.parametrize("value", ["0", "-1", "3.5", " 6", "201", "*", "01", "1000", "９"])
def test_invalid_tail(value):
    with pytest.raises(core.Failure) as error:
        cli.tail_value(value)
    assert error.value.code == 2


def test_tail_boundaries():
    assert cli.tail_value("1") == 1 and cli.tail_value("200") == 200


def test_sanitized_logs():
    line = json.dumps(
        {"event_type": "security_decision", "content": "PRIVATE", "trace": "PRIVATE"}
    )
    assert services.events(
        "\n".join(["PRIVATE", "[]", "{}", line, line, '{"event_type":["x"]}'])
    ) == {"security_decision": 2}


def test_error_hidden(monkeypatch):
    def crash(*args):
        print("PRIVATE")
        raise ValueError("PRIVATE")

    monkeypatch.setattr(cli, "dispatch", crash)
    result = cli.check("health", 50)
    assert result["code"] == 6 and "PRIVATE" not in str(result)


def test_execute_exit_code():
    with pytest.raises(core.Failure) as failure:
        core.execute([sys.executable, "-c", "raise SystemExit(7)"])
    assert failure.value.raw == 7


def test_execute_timeout():
    with pytest.raises(core.Failure) as failure:
        core.execute([sys.executable, "-c", "import time; time.sleep(5)"], timeout=0.15)
    assert failure.value.code == 124


def test_execute_missing():
    with pytest.raises(core.Failure) as exc:
        core.execute(["/not-a-real-command-for-ops"])
    assert exc.value.code == 3


def test_interruption():
    with pytest.raises(KeyboardInterrupt):
        cli.interrupt()


def test_unavailable_docker(monkeypatch):
    monkeypatch.setattr(environment, "execute", Mock(side_effect=core.Failure(6, "error")))
    with pytest.raises(core.Failure) as err:
        environment.docker()
    assert err.value.code == 3


def test_wrong_context(monkeypatch):
    monkeypatch.setattr(environment, "execute", Mock(return_value="remote"))
    with pytest.raises(core.Failure):
        environment.docker()


def test_python_doctor_runs_without_engine(monkeypatch):
    probe = Mock(side_effect=AssertionError)
    monkeypatch.setattr(environment, "docker", probe)
    monkeypatch.setattr(environment, "execute", Mock(return_value="312"))
    assert "python" in environment.doctor("doctor-python")
    probe.assert_not_called()


def test_missing_python_dependencies(monkeypatch):
    monkeypatch.setattr(environment, "execute", Mock(side_effect=core.Failure(3, "missing")))
    with pytest.raises(core.Failure) as exc:
        environment.doctor("doctor-python")
    assert {"nemo", "deps", "pytest"} <= set(exc.value.details["missing"])


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(core, "ROOT", Path.cwd())
    monkeypatch.setattr(services, "MANUAL", Path("manual.json"))
    return Path.cwd()


def test_atomic_replacement(repo):
    core.atomic(services.MANUAL, {"run": "old"})
    core.atomic(services.MANUAL, {"run": "new"})
    assert json.loads(services.MANUAL.read_text()) == {"run": "new"}
    assert len(list(repo.iterdir())) == 1


def test_invalid_write_keeps_old_state(repo):
    core.atomic(services.MANUAL, {"run": "old"})
    with pytest.raises(ValueError):
        core.atomic(services.MANUAL, {"value": float("nan")})
    assert "old" in services.MANUAL.read_text()


def test_scope_and_symlinks(repo):
    (repo / "link").symlink_to(repo.parent, target_is_directory=True)
    for bad in (repo, repo.parent, repo / "link" / "cache"):
        with pytest.raises(core.Failure):
            core.safe(bad)


def test_lock_timeout_and_release(repo):
    with pytest.raises(KeyboardInterrupt), core.lock():
        with pytest.raises(core.Failure):
            with core.lock(0):
                pytest.fail("Should not enter")
        raise KeyboardInterrupt
    with core.lock(0):
        assert core.OUT.exists()


def test_independent_process_lock(repo):
    code = (
        "from scripts.ops import core; from pathlib import Path; "
        "core.ROOT=Path.cwd()\nwith core.lock(0): print('acquired')"
    )

    def attempt():
        return subprocess.run(
            [sys.executable, "-B", "-c", code],
            capture_output=True,
            timeout=5,
            env={**os.environ, "PYTHONPATH": str(ROOT)},
        )

    with core.lock():
        assert b"Operation busy" in attempt().stderr
    assert attempt().stdout.strip() == b"acquired"


def test_cleanup_selection(repo, monkeypatch):
    monkeypatch.setattr(core, "execute", Mock(return_value="app/item.py\0"))
    cache = Path("app/__pycache__")
    cache.mkdir(parents=True)
    Path("app/item.py").touch()
    approved = cache / "item.cpython-312.pyc"
    approved.touch()
    protected = [cache / "untracked.cpython-312.pyc", cache / "item.cpython-unknown.pyc"]
    for name in (".git", ".venv", ".venv-nemo", "datasets", "experiments", "artifacts"):
        p = Path(name) / "test.pyc"
        p.parent.mkdir()
        protected.append(p)
    for p in protected:
        p.touch()
    assert core.cleanup(False)["count"] == 1 and approved.exists()
    assert core.cleanup(True)["count"] == 1
    assert core.cleanup(True)["count"] == 0
    assert all(p.exists() for p in protected)


def test_cleanup_rejects_symlink(repo, monkeypatch):
    monkeypatch.setattr(core, "execute", Mock(return_value="app/item.py\0"))
    Path("app").mkdir()
    Path("app/item.py").touch()
    Path("app/__pycache__").symlink_to(repo, target_is_directory=True)
    with pytest.raises(core.Failure):
        core.cleanup(True)


@pytest.mark.parametrize(
    "value",
    [
        "{",
        "null",
        "[]",
        '{"run":"legacy"}',
        '{"run":false,"selection":"native","manager":"ops-v1","context":"default"}',
    ],
)
def test_bad_state_preserved(value, repo):
    services.MANUAL.write_text(value)
    with pytest.raises(core.Failure):
        services.current("default")
    assert services.MANUAL.read_text() == value


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        ([], "STALE"),
        (["healthy"], "PARTIAL"),
        (["healthy", "starting"], "STARTING"),
        (["healthy", "unhealthy"], "UNHEALTHY"),
        (["healthy", "healthy"], "HEALTHY"),
        (["healthy", "none"], "RUNNING"),
        (["exited", "exited"], "STOPPED"),
        (["healthy", "exited"], "PARTIAL"),
    ],
)
def test_aggregate_status(states, expected):
    rows = {
        i: dict(state="exited" if h == "exited" else "running", health=h)
        for i, h in enumerate(states)
    }
    assert services.overall(rows, 2) == expected


def test_no_project(repo, monkeypatch):
    monkeypatch.setattr(services.cfg, "source", Mock())
    for action in ("status", "down", "down"):
        assert services.manage("default", action, 10)["project_state"] == "NOT_STARTED"
    with pytest.raises(core.Failure):
        services.manage("default", "health", 10)


@pytest.mark.parametrize("mode", ["native", "hybrid", "dual"])
def test_mode_selection(mode, repo, monkeypatch):
    monkeypatch.setattr(services.cfg, "source", Mock())
    monkeypatch.setattr(services, "activate", Mock(return_value=True))
    assert services.manage("default", "up-" + mode, 1)
    services.activate.assert_called_once_with("default", mode)


def test_mode_conflict_and_reuse(monkeypatch):
    p = Mock(profiles=("native",))
    monkeypatch.setattr(services.cfg, "source", Mock())
    monkeypatch.setattr(services, "current", lambda ctx: p)
    monkeypatch.setattr(services, "inventory", Mock(return_value={}))
    monkeypatch.setattr(services, "describe", Mock(return_value="existing"))
    assert services.manage("default", "up", 50) == "existing"
    with pytest.raises(core.Failure):
        services.manage("default", "up-dual", 50)
    p.compose.assert_not_called()


def test_docker_port_not_reference_log():
    p = Mock()
    p.docker.return_value = "127.0.0.1:63579"
    assert services.gateway.endpoint(p, "actual") == "http://127.0.0.1:63579"
    p.docker.assert_called_once_with("port", "actual", "8000/tcp")
    p.docker.return_value = "access 127.0.0.1:63609"
    with pytest.raises(RuntimeError):
        services.gateway.endpoint(p, "actual")


def test_inventory_foreign_volume():
    p = Mock(profiles=("native",))
    p.resources_now.return_value = {"volume": {"unexpected"}}
    with pytest.raises(core.Failure):
        services.inventory(p)


def test_inventory_foreign_member():
    p = Mock(profiles=("native",))
    p.resources_now.return_value = {"volume": set(), "network": set(), "container": {"c"}}
    p.docker.return_value = json.dumps([{}, "x", "running", "healthy", "today"])
    with pytest.raises(core.Failure):
        services.inventory(p)


@pytest.mark.parametrize("ok", [True, False])
def test_readiness_is_checked(monkeypatch, ok):
    p = Mock(profiles=("native",))
    rows = {
        "gateway-native": dict(
            state="running", health="healthy", url="http://127.0.0.1:1", container="fake"
        )
    }
    monkeypatch.setattr(services.runtime, "ready", lambda c: ok)
    if ok:
        assert services.describe(p, rows, "health", 1)["services"][0]["http_ok"]
    else:
        with pytest.raises(core.Failure) as exc:
            services.describe(p, rows, "health", 1)
        assert exc.value.code == 5


def test_json_command_report(monkeypatch, capsys):
    monkeypatch.setattr(cli, "dispatch", Mock(side_effect=core.Failure(6, "summary", 9)))
    assert cli.run("test", True) == 6
    report = json.loads(capsys.readouterr().out)
    assert report["checks"][0]["raw_exit"] == 9 and report["status"] == "FAIL"


def test_summary_remains_failed_after_success(monkeypatch, repo, capsys):
    monkeypatch.setattr(cli, "ROOT", repo)
    Path("compose.yaml").touch()
    monkeypatch.setattr(cli, "execute", Mock(return_value=""))
    monkeypatch.setattr(cli, "dispatch", Mock(side_effect=[core.Failure(6, "failed", 1), {}]))
    assert cli.run("test-all", True) == 6
    info = json.loads(capsys.readouterr().out)
    assert info["summary"] == {"PASS": 1, "FAIL": 1, "SKIP": 0, "UNAVAILABLE": 0}


def test_cleanup_failure_preserves_record(repo, monkeypatch):
    p = Mock()
    p.down.side_effect = RuntimeError
    monkeypatch.setattr(services, "current", lambda ctx: p)
    monkeypatch.setattr(services, "inventory", lambda p: {})
    monkeypatch.setattr(services.cfg, "source", Mock())
    services.MANUAL.touch()
    with pytest.raises(core.Failure) as err:
        services.manage("default", "down", 50)
    assert err.value.code == 7 and services.MANUAL.exists()


def test_start_failure_unwinds(repo, monkeypatch):
    project = Mock(run_id="c" * 32, unsafe=True)
    monkeypatch.setattr(services, "Project", Mock(return_value=project))
    monkeypatch.setattr(services.gateway, "start_services", Mock(side_effect=KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        services.activate("default", "native")
    project.down.assert_called_once_with()
    assert not services.MANUAL.exists()


@pytest.mark.parametrize(("op", "new_id"), [("restart", "abc"), ("recreate", "new")])
def test_rotation(op, new_id, monkeypatch):
    p = Mock(profiles=("native",))
    p.service_id.return_value = new_id
    n = "gateway-native"
    rows = {n: dict(container="abc", started_at="previous")}
    monkeypatch.setattr(services.gateway, "ready", Mock())
    internal = Mock()
    monkeypatch.setattr(services.gateway, "internal", internal)
    monkeypatch.setattr(services.cfg, "inspect_service", Mock(return_value="private"))
    monkeypatch.setattr(
        services, "inventory", lambda p: {n: dict(container=new_id, started_at="current")}
    )
    monkeypatch.setattr(services, "describe", Mock())
    services.change(p, rows, op)
    internal.assert_called_once_with(p, "native", "private", op == "recreate")


def test_bootstrap_prefers_managed_python(tmp_path):
    folder = tmp_path / "checkout with spaces" / "scripts" / "ops"
    folder.mkdir(parents=True)
    script = folder / "run.sh"
    script.write_bytes((ROOT / "scripts/ops/run.sh").read_bytes())
    uv = folder / "uv"
    uv.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
    uv.chmod(0o700)
    result = subprocess.run(
        ["/bin/bash", script, "setup-all"],
        env={"PATH": f"{folder}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    assert result.stdout.splitlines() == [
        "run",
        "--offline",
        "--no-project",
        "--python",
        "3.12",
        "python",
        "-B",
        "-m",
        "scripts.ops",
        "setup-all",
    ]


@pytest.mark.parametrize("problem", ["timeout", "status", "malformed", "incorrect"])
def test_health_rejects_bad_response(problem, monkeypatch):
    client = Mock()
    if problem == "timeout":
        client.get.side_effect = services.httpx.ReadTimeout("test timeout")
    else:
        response = client.get.return_value
        response.status_code = 503 if problem == "status" else 200
        if problem == "malformed":
            response.json.side_effect = ValueError
        else:
            response.json.return_value = {"status": "bad" if problem == "incorrect" else "ok"}
    factory = Mock()
    factory.return_value.__enter__ = Mock(return_value=client)
    factory.return_value.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(services.httpx, "Client", factory)
    row = {"url": "http://127.0.0.1:1"}
    assert not services.check_http(row)
    client.get.assert_called_once_with("/health", timeout=1)
    assert row["http_ok"] is False and row["http_ms"] >= 0


def test_pipeline_failure_is_not_hidden():
    with pytest.raises(core.Failure) as error:
        core.execute(["/bin/bash", "-o", "pipefail", "-c", "exit 9 | cat"])
    assert error.value.raw == 9
