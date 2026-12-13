"""Local observations. Runner hints never select commands or relax the Docker gate."""

import os
import platform
import re
import shutil
import sys
from pathlib import Path

from .core import Failure, execute
from .tasks import COMMANDS, NEMO, PY, RUFF

ARCH = {
    "arm64": "arm64",
    "aarch64": "arm64",
    "amd64": "amd64",
    "x86_64": "amd64",
    "x64": "amd64",
}
SYSTEM = {"darwin": "macos", "linux": "linux"}


def architecture(value):
    return ARCH.get(value.strip().lower(), "unknown")


def optional(fn):
    try:
        return fn()
    except (OSError, Failure, ValueError, RuntimeError, ImportError, KeyError, IndexError):
        return None


def positive(value):
    return value if value and value > 0 else None


def resources(system):
    data = dict(
        cpu_total=optional(os.cpu_count),
        cpu_affinity=None,
        physical_bytes=None,
        available_bytes=None,
        cgroup_limit_bytes=None,
        free_disk_bytes=optional(lambda: shutil.disk_usage(".").free),
    )
    if system == "macos":
        data["physical_bytes"] = optional(
            lambda: positive(int(execute(["/usr/sbin/sysctl", "-n", "hw.memsize"])))
        )
    elif system == "linux":
        if hasattr(os, "sched_getaffinity"):
            data["cpu_affinity"] = optional(lambda: len(os.sched_getaffinity(0)))
        mem = optional(lambda: Path("/proc/meminfo").read_text()) or ""
        for label, field in (
            ("MemTotal", "physical_bytes"),
            ("MemAvailable", "available_bytes"),
        ):
            match = re.search(rf"^{label}:\s+(\d+)\s+kB$", mem, re.M)
            if match:
                data[field] = positive(int(match[1]) * 1024)
        # Only report the cgroup v2 limit when the process belongs to the visible root.
        if optional(lambda: Path("/proc/self/cgroup").read_text().strip()) == "0::/":
            data["cgroup_limit_bytes"] = optional(
                lambda: positive(int(Path("/sys/fs/cgroup/memory.max").read_text()))
            )
    return data


def observed():
    system = SYSTEM.get(platform.system().lower(), "unknown")
    arch = architecture(platform.machine())
    runner_os = SYSTEM.get(os.getenv("RUNNER_OS", "").lower(), "unknown")
    runner_arch = architecture(os.getenv("RUNNER_ARCH", ""))
    gha = os.getenv("GITHUB_ACTIONS", "").lower() == "true"
    ci = os.getenv("CI", "").lower() == "true"
    distro = optional(platform.freedesktop_os_release) if system == "linux" else None
    return dict(
        distribution=(distro or {}).get("ID"),
        os_version=(distro or {}).get("VERSION_ID")
        if system == "linux"
        else platform.mac_ver()[0] or None,
        os=system,
        architecture=arch,
        python=platform.python_version(),
        kernel=platform.release(),
        python_platform=sys.platform,
        execution="github-actions" if gha else "ci" if ci else "local",
        runner_os=runner_os,
        runner_arch=runner_arch,
        mismatch=gha
        and (
            (runner_os != "unknown" and runner_os != system)
            or (runner_arch != "unknown" and runner_arch != arch)
        ),
        resources=resources(system),
    )


def version(args):
    raw = optional(lambda: execute(args, timeout=10)) or ""
    match = re.search(r"(?<![0-9])\d+\.\d+(?:\.\d+)?", raw)
    return match[0] if match else None


def state(value):
    return "AVAILABLE" if value else "UNAVAILABLE"


def docker_info(host, images=False):
    cli = shutil.which("docker")
    if not cli and host["os"] == "macos":
        cli = shutil.which("docker", path="/Applications/Docker.app/Contents/Resources/bin")
    local = host["os"] == "macos" and host["architecture"] == "arm64"
    status = "UNKNOWN" if local else "UNSUPPORTED"
    info = dict(
        cli=state(cli),
        engine="UNKNOWN",
        compose="UNKNOWN",
        buildx="UNKNOWN",
        engine_os=None,
        engine_arch=None,
        desktop_workflow=status,
        current_images=status,
        historical_images=status,
    )
    if (
        host["os"] not in ("macos", "linux")
        or not cli
        or any(
            os.getenv(k)
            for k in ("DOCKER_HOST", "BUILDKIT_HOST", "BUILDX_BUILDER", "DOCKER_CONFIG")
        )
    ):
        return info
    ctx = optional(lambda: execute([cli, "context", "show"], 10))
    allowed = ("default", "desktop-linux") if local else ("default",)
    if ctx not in allowed:
        return info
    endpoint = optional(
        lambda: execute(
            [cli, "context", "inspect", ctx, "--format", "{{.Endpoints.docker.Host}}"], 10
        )
    )
    sockets = {"unix:///var/run/docker.sock"}
    if local:
        sockets.add("unix://" + str(Path.home() / ".docker/run/docker.sock"))
    if endpoint not in sockets:
        return info
    cmd = [cli, "--context", ctx]
    info["compose_version"] = version([*cmd, "compose", "version"])
    info["compose"] = state(info["compose_version"])
    info["buildx_version"] = version([*cmd, "buildx", "version"])
    info["buildx"] = state(info["buildx_version"])
    engine = optional(
        lambda: execute([*cmd, "info", "--format", "{{.OSType}} {{.Architecture}}"], 10)
    )
    info["engine"] = state(engine)
    if engine and len(engine.split()) == 2:
        system, arch = engine.split()
        info.update(engine_os=SYSTEM.get(system, "unknown"), engine_arch=architecture(arch))
    if local and engine and images:
        from . import environment

        def current():
            from . import release

            return release.resolve(ctx)

        ready = optional(environment.docker)
        info["desktop_workflow"] = state(ready)
        if ready and ready[0] == ctx:
            info["current_images"] = state(optional(current))
            history = optional(lambda: environment.images(ctx, "images"))
            info["historical_images"] = state(history and all(r["matches"] for r in history))
    return info


def inspect(op):
    host = observed()
    tools = {tool: version([tool, "--version"]) for tool in ("git", "bash", "make", "uv")}
    caps = {k: state(v) for k, v in tools.items()}
    caps.update(
        os="UNSUPPORTED" if host["os"] == "unknown" else "AVAILABLE",
        architecture="UNSUPPORTED" if host["architecture"] == "unknown" else "AVAILABLE",
        python=state(sys.version_info[:2] == (3, 12)),
        gnu_make=state("GNU Make" in (optional(lambda: execute(["make", "--version"])) or "")),
        checkout=state(optional(lambda: execute(["git", "rev-parse", "--verify", "HEAD"]))),
        project=state(
            all(
                Path(f).is_file()
                for f in ("pyproject.toml", "uv.lock", "Makefile", "scripts/ops/run.sh")
            )
        ),
    )
    required = list(caps)
    result = dict(schema_version=1, host=host, tools=tools, capabilities=caps)
    if op in ("platform", "capabilities"):
        result["docker"] = docker_info(host, op == "capabilities")
    if op in ("capabilities", "doctor-ci"):
        for name, cmd in (
            ("default", [PY, "--version"]),
            ("pytest", [PY, "-m", "pytest", "--version"]),
            ("ruff", [RUFF, "--version"]),
        ):
            tools[name] = version(cmd)
            caps[name] = state(
                (tools[name] or "").startswith("3.12.") if name == "default" else tools[name]
            )
            required.append(name)
        for k in ("lock", "deps"):
            caps[k] = state(optional(lambda k=k: execute(COMMANDS[k])) is not None)
            required.append(k)
        caps["runner_hints"] = state(not host["mismatch"])
        required.append("runner_hints")
        if op == "capabilities":
            tools["enhanced"] = version([NEMO, "--version"])
            tools["nemo"] = version(
                [
                    NEMO,
                    "-c",
                    "from importlib.metadata import version;print(version('nemoguardrails'))",
                ]
            )
            caps["enhanced"] = state(
                (tools["enhanced"] or "").startswith("3.12.")
                and tools["nemo"]
                and optional(lambda: execute(COMMANDS["deps-nemo"])) is not None
            )
            caps["evaluation"] = state(
                optional(lambda: execute(COMMANDS["dataset"])) is not None
            )
    missing = [k for k in required if caps[k] != "AVAILABLE"]
    if op.startswith("doctor") and missing:
        err = Failure(
            3, "Check platform, checkout and prerequisites. For doctor-ci run make setup."
        )
        err.details = dict(result, missing=missing)
        raise err
    return result
