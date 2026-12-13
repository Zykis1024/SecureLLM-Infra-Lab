"""Scoped, exact-key cache experiment on the hosted Docker job only."""

import hashlib
import json
import os
import platform
import re
import shutil
import sys
import tempfile
import time
import tomllib
from contextlib import contextmanager
from pathlib import Path

from .core import execute, require

REPO = "Zykis1024/SecureLLM-Infra-Lab"
BUILDKIT = (
    "moby/buildkit@sha256:806a47f64ca083ba5729962932a9a5221cce2caf09948e20e671161835091f0c"
)
PR_BRANCH = "ci/cache-artifacts-evidence"
WHEELS = ("pydantic-core", "ruff")
MIB = 1024**2


def scope(env):
    if env.get("GITHUB_REPOSITORY") != REPO or env.get("GITHUB_REPOSITORY_ID") != "1493451478":
        return "off"
    if env.get("GITHUB_EVENT_NAME") == "push" and env.get("GITHUB_REF") == "refs/heads/main":
        return "main"
    if (
        env.get("GITHUB_EVENT_NAME") == "pull_request"
        and env.get("HEAD_REPO") == REPO
        and env.get("GITHUB_HEAD_REF") == PR_BRANCH
        and env.get("GITHUB_BASE_REF") == "main"
        and re.fullmatch(r"refs/pull/[1-9]\d*/merge", env.get("GITHUB_REF", ""))
    ):
        return "trial-" + env["GITHUB_REF"].split("/")[2]
    return "off"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def keys(zone, versions, files):
    require(
        all(files.get(n) for n in ("uv.lock", "pyproject.toml", "Dockerfile", ".dockerignore")),
        "Missing input",
    )

    def key(role, extra):
        data = json.dumps([versions, extra], sort_keys=True).encode()
        return f"sl45-v1-{zone}-{role}-{sha(data)}"

    return {
        "wheel": key(
            "wheel", [WHEELS, files["uv.lock"], files["pyproject.toml"], "default+nemo"]
        ),
        "layer": key(
            "native",
            [files, BUILDKIT, "native-builder", "linux/amd64", "locked,no-dev,no-build"],
        ),
    }


def plan(env):
    zone = scope(env)
    files = {}
    for name in ("uv.lock", "pyproject.toml", "Dockerfile", ".dockerignore"):
        raw = Path(name).read_bytes()
        require(raw, "Empty key input")
        files[name] = sha(raw)
    versions = [
        platform.system(),
        platform.machine(),
        platform.python_version(),
        execute(["uv", "--version"]),
    ]
    if zone != "off":
        require(
            versions[:2] == ["Linux", "x86_64"] and versions[2].startswith("3.12."),
            "Runner mismatch",
        )
    return dict(zone=zone, **keys(zone, versions, files))


def root():
    p = Path(os.environ["RUNNER_TEMP"])
    require(p.is_absolute() and p.resolve() == p and p.is_dir(), "Invalid runner root")
    return p / "sl45"


def selected():
    packages = tomllib.loads(Path("uv.lock").read_text())["package"]
    result = {}
    for package in packages:
        if package["name"] not in WHEELS:
            continue
        candidates = [
            w
            for w in package["wheels"]
            if re.fullmatch(
                r"https://files\.pythonhosted\.org/packages/[a-f0-9/]+/[\w.-]+-(?:py3-none|cp312-cp312)-manylinux[\w.]+_x86_64\.whl",
                w["url"],
            )
        ]
        require(len(candidates) == 1, "Ambiguous wheel")
        w = candidates[0]
        require(
            re.fullmatch("sha256:[0-9a-f]{64}", w["hash"]) and 0 < w["size"] < 32 * MIB,
            "Wheel metadata",
        )
        result[package["name"]] = (package["version"], w)
    require(set(result) == set(WHEELS), "Incomplete selection")
    return result


def hit(kind):
    flag = os.environ.get(kind.upper() + "_HIT", "")
    require(flag in ("true", "", "false"), "Unknown cache result")
    if flag == "true":
        require(os.environ.get(kind.upper() + "_MATCH") == plan(os.environ)[kind], "Wrong key")
    return flag == "true"


def wheels():
    # Keep the transport limited to public, lock-identified wheels. No uv metadata.
    start = time.monotonic()
    cache = root() / "wheel"
    restored = hit("wheel")
    chosen = selected()
    specs = [f"{name}=={v}" for name, (v, w) in chosen.items()]
    names = {Path(w["url"]).name: w for v, w in chosen.values()}
    if not restored:
        require(not cache.exists(), "Unexpected partial wheel cache")
        cache.mkdir()
        execute(
            [
                sys.executable,
                "-m",
                "pip",
                "download",
                "--no-cache-dir",
                "--disable-pip-version-check",
                "--only-binary=:all:",
                "--no-deps",
                "--dest",
                str(cache),
                *[w["url"] for w in names.values()],
            ],
            timeout=150,
        )
    require(
        not cache.is_symlink() and {p.name for p in cache.iterdir()} == set(names), "Wheel set"
    )
    for name, w in names.items():
        p = cache / name
        require(
            p.is_file()
            and not p.is_symlink()
            and p.stat().st_nlink == 1
            and p.stat().st_size == w["size"]
            and "sha256:" + sha(p.read_bytes()) == w["hash"],
            "Wheel integrity",
        )
    for target in (".venv", ".venv-nemo"):
        require(not Path(target).exists(), "Expected fresh environment")
        execute(["uv", "venv", "--offline", "--python", sys.executable, target])
        python = target + "/bin/python"
        execute(
            [
                "uv",
                "pip",
                "install",
                "--python",
                python,
                "--offline",
                "--no-cache",
                "--no-index",
                "--no-deps",
                "--find-links",
                str(cache),
                *specs,
            ],
            timeout=60,
        )
        check_installed(python, chosen)
    return dict(
        restore="exact" if restored else "miss",
        consumed=restored,
        bytes=sum(w["size"] for w in names.values()),
        ms=elapsed(start),
    )


def check_installed(python, chosen):
    code = (
        "import importlib.metadata as m; print(' '.join(map(m.version, " + repr(WHEELS) + ")))"
    )
    require(
        execute([python, "-I", "-c", code]).split() == [chosen[n][0] for n in WHEELS],
        "Seed drift",
    )


def elapsed(t):
    return round((time.monotonic() - t) * 1000, 3)


def layer_size(folder):
    require(folder.is_dir() and not folder.is_symlink(), "Layer root")
    size = 0
    for p in folder.rglob("*"):
        require(not p.is_symlink(), "Indirect cache")
        if p.is_dir():
            continue
        require(p.is_file() and p.stat().st_nlink == 1, "Invalid cache entry")
        size += p.stat().st_size
        require(size <= 256 * MIB, "Cache budget")
        if p.parent == folder and p.name in {"oci-layout", "index.json"}:
            continue
        require(
            p.parent == folder / "blobs/sha256"
            and re.fullmatch("[a-f0-9]{64}", p.name)
            and digest_file(p) == p.name,
            "Invalid cache blob",
        )
    require(
        (folder / "oci-layout").is_file() and (folder / "index.json").is_file() and size > 0,
        "Incomplete cache",
    )
    return size


def digest_file(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def imported_native(log):
    steps = re.findall(r"(?m)^(#\d+) \[native-builder [^]]+\] RUN .*uv sync .*--no-dev", log)
    return bool(
        steps
        and re.search(r"(?m)^" + re.escape(steps[-1]) + r" CACHED\s*$", log)
        and "importing cache manifest" in log
    )


def publish_layers(source, dest):
    """Move only portable OCI data out of the private exporter scratch directory."""
    require(not source.is_symlink() and source.is_dir(), "Export root")
    dest.mkdir(mode=0o700)
    for name in ("oci-layout", "index.json", "blobs"):
        entry = source / name
        require(not entry.is_symlink(), "Indirect export")
        entry.rename(dest / name)
    return layer_size(dest)


def export(docker, name, epoch):
    out = root() / "layer"
    require(not out.exists(), "Unexpected layer output")
    with tempfile.TemporaryDirectory(dir=out.parent) as scratch:
        tmp = Path(scratch) / "context"
        tmp.mkdir()
        raw = Path(scratch) / "export"
        for file in ("Dockerfile", ".dockerignore", "pyproject.toml", "uv.lock"):
            shutil.copyfile(file, Path(tmp) / file)
        docker(
            "buildx",
            "build",
            "--builder",
            name,
            "--platform",
            "linux/amd64",
            "--target",
            "native-builder",
            "--build-arg",
            "CACHE_ID=securellm-uv-linux-amd64-py312",
            "--build-arg",
            "SOURCE_DATE_EPOCH=" + epoch,
            "--output=type=cacheonly",
            "--cache-to",
            f"type=local,dest={raw},mode=min",
            tmp,
            timeout=240,
        )
        return publish_layers(raw, out)


@contextmanager
def builder(report, docker):
    if os.getenv("SL45_ACTIVE") != "yes" or scope(os.environ) == "off":
        yield
        return
    require(
        os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("SL45_RUNNER") == "github-hosted"
        and report["host"]["platform"] == "linux/amd64"
        and report["host"]["builder"] == "default",
        "Expected hosted default engine",
    )
    restored = hit("layer")
    folder = root() / "layer"
    info = report["layer_cache"] = dict(
        restore="exact" if restored else "miss", consumed=False, bytes=0
    )
    if restored:
        info["bytes"] = layer_size(folder)
    else:
        require(not folder.exists(), "Unexpected partial layer cache")
    name = "sl45-" + os.urandom(12).hex()
    start = time.monotonic()
    docker(
        "buildx",
        "create",
        "--name",
        name,
        "--driver",
        "docker-container",
        "--driver-opt",
        "image=" + BUILDKIT,
        "default",
        timeout=60,
    )
    try:
        details = docker("buildx", "inspect", name, "--bootstrap", timeout=160)
        require(
            re.search(r"(?m)^Driver:\s+docker-container\s*$", details)
            and re.search(
                r"(?m)^Endpoint:\s+(default|unix:///var/run/docker.sock)\s*$", details
            )
            and "linux/amd64" in details,
            "Unexpected isolated builder",
        )
        report["host"]["cache_builder"] = name
        info["setup_ms"] = elapsed(start)
        yield
        if not restored:
            start = time.monotonic()
            info["bytes"] = export(
                docker, name, execute(["git", "show", "-s", "--format=%ct", "HEAD"])
            )
            info["export_ms"] = elapsed(start)
        else:
            info["consumed"] = report["rows"][0].get("external_native", False)
    finally:
        report["host"].pop("cache_builder", None)
        active = sys.exc_info()[0] is not None
        try:
            docker("buildx", "rm", name, timeout=90)
            require(
                name not in docker("buildx", "ls", "--format", "{{.Name}}").splitlines(),
                "Builder remains",
            )
            info["removed"] = True
        except Exception:
            info["removed"] = False
            if not active:
                raise


def main():
    value = plan(os.environ)
    action = sys.argv[1]
    if action == "plan":
        root().mkdir()
        with Path(os.environ["GITHUB_OUTPUT"]).open("a") as f:
            for k, v in value.items():
                print(f"{k}={v}", file=f)
    elif action == "prepare":
        info = wheels() if value["zone"] != "off" else None
        start = time.monotonic()
        execute(["make", "setup-all"], timeout=900, env={"GITHUB_ACTIONS": "true"})
        if info:
            for target in (".venv", ".venv-nemo"):
                check_installed(target + "/bin/python", selected())
        (root() / "setup.json").write_text(
            json.dumps(dict(**value, uv=info, setup_ms=elapsed(start)))
        )
    else:
        raise ValueError("Unknown action")


if __name__ == "__main__":
    main()
