"""Exercise the Bash entry points with a fake CLI. No live Docker or network needed."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from scripts.docker import probe

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts/docker"

# Only implement the operations up to an intentional failure. Unexpected commands fail.
FAKE_CLI = r"""
echo "$*" >> "$HOME/calls"
case "$*" in
  'context show') echo desktop-linux; exit 0 ;;
  'context inspect '*)
    if [[ "$MODE" == remote ]]; then echo 'tcp://example.invalid:2376'
    else echo "unix://$HOME/.docker/run/docker.sock"; fi
    exit 0 ;;
esac
[[ "$1 $2" == '--context desktop-linux' ]] || exit 93
shift 2
case "$*" in
    'info --format {{.OperatingSystem}}'*) [[ "$MODE" != engine ]] || exit 1
        echo 'Docker Desktop linux aarch64' ;;
    'info --format '*|'version --format '*) echo OK ;;
    'compose version') [[ "$MODE" != compose ]] || exit 1 ;;
    'buildx version') [[ "$MODE" != buildx ]] || exit 1 ;;
    'buildx inspect desktop-linux') echo 'Driver: docker  linux/arm64' ;;
    *' ls -q --filter label='*) ;;
    'container ls -aq --filter label='*) if [[ -f "$HOME/created" ]]; then echo owned; fi ;;
    'container rm -f owned') unlink "$HOME/created" ;;
    'image ls -q '*)
        if [[ "$4" == *:probe ]]; then echo unrelated; else echo present; fi ;;
    'image inspect --format {{.Os}}'*) echo linux/arm64 ;;
    'image inspect --format {{.Id}}'*) echo test ;;
    'run --rm '*hello-world:latest)
        touch "$HOME/created"
        if [[ "$MODE" == start ]]; then exit 37; fi
        echo 'Hello from Docker!' ;;
    'run --rm '*alpine:3.22*) echo 'Linux aarch64' ;;
    'run --rm '*python:3.12-slim-bookworm*) ;;
    'compose --project-name '*config*) ;;
    *) exit 94 ;;
esac
"""


@pytest.fixture
def tools(tmp_path):
    root = tmp_path / "project with spaces"
    folder = root / "scripts/docker"
    shutil.copytree(SCRIPTS, folder)
    binary = tmp_path / "bin"
    binary.mkdir()
    for program, body in {
        "uname": "echo Darwin arm64",
        "sysctl": "echo 1",
        "sw_vers": "echo fixture",
        "docker": FAKE_CLI,
    }.items():
        file = binary / program
        file.write_text("#!/bin/bash\n" + body)
        file.chmod(0o755)
    (binary / "python3").symlink_to(sys.executable)

    def run(mode, entry="check-environment.sh"):
        # Override the CLI lookup only for the missing-tool case. Never call real Docker.
        shell = 'if [[ "$MODE" == missing ]]; then type() { return 1; }; fi; source "$0"'
        return subprocess.run(
            ["/bin/bash", "-c", shell, str(folder / entry)],
            env={
                "HOME": str(tmp_path),
                "PATH": f"{binary}:/usr/bin:/bin",
                "MODE": mode,
                "DOCKER_HOST": "tcp://example.invalid" if mode == "override" else "",
            },
            cwd=tmp_path,
            text=True,
            capture_output=True,
            timeout=30,
            check=False,
        )

    return run


@pytest.mark.parametrize(
    "mode", ["missing", "engine", "compose", "buildx", "remote", "override"]
)
def test_blocked_preflight(tools, tmp_path, mode):
    result = tools(mode, "smoke-test.sh")
    assert result.returncode == 2
    assert "[BLOCKED]" in result.stderr
    log = tmp_path / "calls"
    calls = log.read_text() if log.exists() else ""
    assert " run " not in calls
    if mode in {"remote", "override", "missing"}:
        assert "info" not in calls


def test_read_only_repeat(tools, tmp_path):
    for _ in range(2):
        result = tools("ok")
        assert result.returncode == 0, result.stderr
        assert "[SKIP] AMD64" in result.stdout
    assert not list(tmp_path.rglob("checks.jsonl"))


@pytest.mark.parametrize(
    ("mode", "code", "step"), [("start", 37, "hello"), ("collision", 1, "buildkit")]
)
def test_failure_preserves_status_and_only_removes_owned_resources(
    tools, tmp_path, mode, code, step
):
    result = tools(mode, "smoke-test.sh")
    assert result.returncode == code, result.stderr
    calls = (tmp_path / "calls").read_text()
    assert "container rm -f owned" in calls and "image rm" not in calls
    assert "buildx build" not in calls
    assert not (tmp_path / "created").exists()
    (log,) = tmp_path.rglob("checks.jsonl")
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    assert rows[-2]["test"] == step and rows[-2]["exit_code"] == code
    assert rows[-1]["test"] == "cleanup" and rows[-1]["status"] == "PASS"


@pytest.mark.parametrize(
    ("status", "body", "code"), [(200, b"OK", 0), (200, b"wrong", 1), (500, b"OK", 1)]
)
def test_http_content(monkeypatch, status, body, code):
    response = MagicMock(status=status)
    response.read.return_value = body
    connection = MagicMock()
    connection.return_value.getresponse.return_value = response
    monkeypatch.setattr(probe.http.client, "HTTPConnection", connection)
    assert probe.check_http(1234, "OK") == code


def test_http_timeout(monkeypatch):
    connection = MagicMock()
    connection.return_value.request.side_effect = TimeoutError
    monkeypatch.setattr(probe.http.client, "HTTPConnection", connection)
    assert probe.check_http(1234, "OK", wait=0) == 124


def test_deadline():
    assert probe.bounded(0, [sys.executable, "-c", "import time; time.sleep(10)"]) == 124


@pytest.mark.parametrize("mode", ["missing", "engine", "remote"])
def test_native_preflight_from_outside_project(tools, mode):
    result = tools(mode, "test-native.sh")
    assert result.returncode == 2
    assert "[BLOCKED]" in result.stderr
    assert "Evidence:" not in result.stdout
