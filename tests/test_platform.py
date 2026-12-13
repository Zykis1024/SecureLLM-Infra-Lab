"""Offline tests exercise simulated environments, never a live Docker context."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

from scripts.ops import __main__ as cli
from scripts.ops import core, environment, tasks
from scripts.ops import platform_info as p


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("ARM64", "arm64"),
        ("aarch64", "arm64"),
        ("x86_64", "amd64"),
        ("AMD64", "amd64"),
        ("X64", "amd64"),
        ("riscv64", "unknown"),
        ("", "unknown"),
    ],
)
def test_architecture(value, expected):
    assert p.architecture(value) == expected


def test_linux_memory_and_limits(monkeypatch):
    monkeypatch.setattr(p, "execute", Mock(side_effect=AssertionError))
    files = {
        "meminfo": "MemTotal: 100 kB\nMemAvailable: 40 kB\n",
        "cgroup": "0::/\n",
        "memory.max": "3000",
    }
    monkeypatch.setattr(Path, "read_text", lambda path: files[path.name])
    result = p.resources("linux")
    assert (
        result["physical_bytes"],
        result["available_bytes"],
        result["cgroup_limit_bytes"],
    ) == (102400, 40960, 3000)


def test_unreadable_resources(monkeypatch):
    monkeypatch.setattr(Path, "read_text", Mock(side_effect=PermissionError))
    monkeypatch.setattr(p.shutil, "disk_usage", Mock(side_effect=OSError))
    monkeypatch.setattr(p.os, "cpu_count", lambda: None)
    r = p.resources("linux")
    assert all(
        r[k] is None
        for k in (
            "cpu_total",
            "physical_bytes",
            "available_bytes",
            "free_disk_bytes",
            "cgroup_limit_bytes",
        )
    )


def test_mac_no_proc(monkeypatch):
    monkeypatch.setattr(Path, "read_text", Mock(side_effect=AssertionError))
    cmd = Mock(return_value="200")
    monkeypatch.setattr(p, "execute", cmd)
    assert p.resources("macos")["physical_bytes"] == 200
    cmd.assert_called_once_with(["/usr/sbin/sysctl", "-n", "hw.memsize"])


def test_unknown_platform_not_accepted(monkeypatch):
    monkeypatch.setattr(p.platform, "system", lambda: "other")
    monkeypatch.setattr(p, "execute", Mock(return_value="GNU Make 4.4"))
    with pytest.raises(core.Failure) as err:
        p.inspect("doctor-platform")
    assert "os" in err.value.details["missing"]


def test_hints_cannot_change_host(monkeypatch):
    monkeypatch.setenv("RUNNER_OS", "macOS")
    monkeypatch.setenv("RUNNER_ARCH", "X64")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("UNRELATED", "private-test-marker")
    monkeypatch.setattr(p.platform, "system", lambda: "Linux")
    monkeypatch.setattr(p.platform, "machine", lambda: "aarch64")
    r = p.observed()
    assert r["mismatch"] and r["architecture"] == "arm64" and r["os"] == "linux"
    assert "private-test-marker" not in json.dumps(r)


def test_plain_ci_no_claim_of_github(monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setenv("CI", "true")
    assert p.observed()["execution"] == "ci"


@pytest.fixture
def tools(monkeypatch):
    monkeypatch.setattr(p, "docker_info", Mock(side_effect=AssertionError))
    monkeypatch.setattr(
        p, "observed", lambda: dict(os="linux", architecture="amd64", mismatch=False)
    )

    def call(args, *unused, **kw):
        if args[0] == "make":
            return "GNU Make 4.3"
        if args[0] == "git" and "rev-parse" in args:
            return "a" * 40
        if args[0] == tasks.PY and args[1] == "--version":
            return "Python 3.12.16"
        return "1.2.3"

    monkeypatch.setattr(p, "execute", call)
    return call


def test_ci_without_docker_or_nemo(tools):
    r = p.inspect("doctor-ci")
    assert "docker" not in r and "enhanced" not in r["capabilities"]
    assert set(r["capabilities"].values()) == {"AVAILABLE"}


@pytest.mark.parametrize(
    ("absent", "expected"),
    [
        ("uv", "uv"),
        ("bash", "bash"),
        ("git", "checkout"),
        ("make", "gnu_make"),
        (tasks.PY, "default"),
        (tasks.RUFF, "ruff"),
    ],
)
def test_required_tool_missing(monkeypatch, tools, absent, expected):
    def call(args, *pos, **kw):
        if args[0] == absent:
            raise core.Failure(3, "missing")
        return tools(args, *pos, **kw)

    monkeypatch.setattr(p, "execute", call)
    with pytest.raises(core.Failure) as err:
        p.inspect("doctor-ci")
    assert err.value.code == 3 and expected in err.value.details["missing"]


def test_missing_checkout_files(tmp_path, monkeypatch, tools):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(core.Failure) as err:
        p.inspect("doctor-platform")
    assert "project" in err.value.details["missing"]


def test_unsupported_python(monkeypatch, tools):
    monkeypatch.setattr(p.sys, "version_info", (3, 11, 1))
    with pytest.raises(core.Failure) as err:
        p.inspect("doctor-ci")
    assert "python" in err.value.details["missing"]


@pytest.fixture
def docker(monkeypatch):
    for k in ("DOCKER_HOST", "BUILDKIT_HOST", "BUILDX_BUILDER", "DOCKER_CONFIG"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(p.shutil, "which", lambda *a, **kw: "docker")
    return dict(os="linux", architecture="amd64")


def test_no_client(monkeypatch, docker):
    monkeypatch.setattr(p.shutil, "which", lambda *a: None)
    monkeypatch.setattr(p, "execute", Mock(side_effect=AssertionError))
    assert p.docker_info(docker)["cli"] == "UNAVAILABLE"


def test_explicit_override_is_not_contacted(monkeypatch, docker):
    monkeypatch.setenv("DOCKER_HOST", "test-override")
    monkeypatch.setattr(p, "execute", Mock(side_effect=AssertionError))
    assert p.docker_info(docker)["engine"] == "UNKNOWN"


@pytest.mark.parametrize("responses", [["unexpected"], ["default", "unverified"]])
def test_context_check(monkeypatch, docker, responses):
    called = Mock(side_effect=responses)
    monkeypatch.setattr(p, "execute", called)
    assert p.docker_info(docker)["engine"] == "UNKNOWN"
    assert called.call_count == len(responses)


@pytest.mark.parametrize("engine", ["linux x86_64", core.Failure(3, "offline")])
def test_local_engine_does_not_authorize_linux_workflow(monkeypatch, docker, engine):
    monkeypatch.setattr(
        p,
        "execute",
        Mock(side_effect=["default", "unix:///var/run/docker.sock", "2.0", "1.0", engine]),
    )
    r = p.docker_info(docker, True)
    assert r["desktop_workflow"] == "UNSUPPORTED"
    assert r["engine"] == ("AVAILABLE" if isinstance(engine, str) else "UNAVAILABLE")


def test_linux_desktop_gate(monkeypatch):
    monkeypatch.setattr(environment.sys, "platform", "linux")
    monkeypatch.setattr(environment, "execute", Mock(side_effect=AssertionError))
    with pytest.raises(core.Failure, match="macOS"):
        environment.docker()


def test_platform_summary_on_failure(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    Path("compose.yaml").touch()
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "execute", Mock(return_value=""))
    monkeypatch.setattr(
        cli,
        "dispatch",
        Mock(side_effect=[{"host": {"os": "linux"}}, core.Failure(3, "missing"), {}]),
    )
    assert cli.run("verify-platform", True) == 3
    data = json.loads(capsys.readouterr().out)
    assert data["platform"]["os"] == "linux" and data["summary"]["UNAVAILABLE"] == 1
    dest = Path("artifacts/phase-4.1") / data["run_id"] / "summary.json"
    assert json.loads(dest.read_text()) == data


def test_workflow():
    root = Path(".github/workflows")
    ci = yaml.load((root / "ci.yml").read_text(), Loader=yaml.BaseLoader)
    doc = yaml.load((root / "platform-compatibility.yml").read_text(), Loader=yaml.BaseLoader)
    assert set(ci["on"]) == {"pull_request", "push", "workflow_dispatch"}
    assert ci["on"]["push"]["branches"] == ["main"]
    assert not ci["on"]["pull_request"]
    assert ci["jobs"]["check"]["uses"] == "./.github/workflows/platform-compatibility.yml"
    assert set(doc["on"]) == {"workflow_call", "workflow_dispatch"}
    assert ci["permissions"] == doc["permissions"] == {"contents": "read"}
    assert doc["defaults"]["run"]["shell"] == "bash"
    assert set(doc["jobs"]) == {"fast", "default", "enhanced", "gate"}
    for name, job in doc["jobs"].items():
        assert job["runs-on"] == "ubuntu-24.04" and 0 < int(job["timeout-minutes"]) <= 20
        steps = job["steps"]
        assert "continue-on-error" not in job
        assert all("continue-on-error" not in s for s in steps)
        if name == "gate":
            continue
        assert job.get("needs") == (None if name == "fast" else "fast")
        assert steps[0]["with"]["persist-credentials"] == "false"
        assert steps[1]["with"]["python-version"] == "3.12"
        actions = [s["uses"] for s in steps if "uses" in s]
        assert [a.split("@")[0] for a in actions] == [
            "actions/checkout",
            "actions/setup-python",
        ]
        assert all(len(a.split("@")[1]) == 40 and int(a.split("@")[1], 16) for a in actions)
        commands = "\n".join(s.get("run", "") for s in steps)
        for expected in (
            "git rev-parse HEAD",
            "GITHUB_SHA",
            "uv==0.13.1",
            "make setup-all" if name == "enhanced" else "make setup",
            "scripts.ops.ci_report " + name,
        ):
            assert expected in commands
        assert "receipt" in job["outputs"]


def test_optional_components_not_needed_for_default(monkeypatch, tools):
    monkeypatch.setattr(p, "docker_info", lambda *a: {})

    def call(args, *pos, **kw):
        if args[0] == tasks.NEMO:
            raise core.Failure(3, "no SDK")
        return tools(args, *pos, **kw)

    monkeypatch.setattr(p, "execute", call)
    result = p.inspect("capabilities")
    assert result["capabilities"]["enhanced"] == "UNAVAILABLE"
    assert result["capabilities"]["default"] == "AVAILABLE"


def test_reject_runner_mismatch(monkeypatch, tools):
    monkeypatch.setattr(
        p, "observed", lambda: dict(os="linux", architecture="amd64", mismatch=True)
    )
    with pytest.raises(core.Failure) as err:
        p.inspect("doctor-ci")
    assert err.value.details["missing"] == ["runner_hints"]


def test_nonzero_and_timeout():
    with pytest.raises(core.Failure) as error:
        core.execute(["/bin/bash", "-c", "exit 11"])
    assert error.value.raw == 11
    with pytest.raises(core.Failure) as error:
        core.execute(["/bin/bash", "-c", "exec sleep 10"], timeout=0.1)
    assert error.value.code == 124


def test_interrupt_is_not_missing_capability():
    with pytest.raises(KeyboardInterrupt):
        p.optional(Mock(side_effect=KeyboardInterrupt))


def test_plugin_version_with_v_prefix(monkeypatch):
    monkeypatch.setattr(p, "execute", Mock(return_value="Docker Compose version v5.8.1"))
    assert p.version(["docker", "compose", "version"]) == "5.8.1"


def test_evidence_write_failure(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("compose.yaml").touch()
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "execute", Mock(return_value=""))
    monkeypatch.setattr(cli, "dispatch", Mock(return_value={}))
    monkeypatch.setattr(cli, "atomic", Mock(side_effect=PermissionError))
    with pytest.raises(PermissionError):
        cli.run("verify-platform", True)
