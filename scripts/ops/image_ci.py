"""Scoped Buildx verification. No daemon is contacted on import."""

import json
import os
import platform
import re
import shutil
import sys
import tomllib
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from types import SimpleNamespace
from uuid import uuid4

from scripts.docker.images import (
    DIGEST,
    OWNER,
    REV,
    SOURCE,
    TARGETS,
    VARIANT,
    Build,
    encoded,
    git,
    sha,
)

from .core import Failure, execute, require
from .release import compare

IDENTITY = r"sha256:[0-9a-f]{64}"
PROBE = """
import hashlib, importlib.metadata as md, json, os, platform, subprocess, sys
from pathlib import Path
import fastapi, uvicorn, yaml
if sys.argv[1] != 'native':
    import nemoguardrails
if sys.argv[1] == 'evaluation':
    import httpx, evaluation
packages = sorted((d.name,d.version) for d in md.distributions())
files = {}
for f in [*(p for top in Path('.').iterdir() if top.name != '.venv'
            for p in [top,*top.rglob('*')]), *Path('/opt/securellm').rglob('*')]:
    if '.venv' in f.parts:
        continue
    if f.is_symlink():
        sys.exit(3)
    if f.is_file():
        files[str(f)] = hashlib.sha256(f.read_bytes()).hexdigest()
deb = subprocess.check_output(['dpkg-query','-W'],text=True).splitlines()
import ast
runtime, = [k.value.value for n in ast.walk(ast.parse(Path("app/factory.py").read_bytes()))
            if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=="FastAPI"
            for k in n.keywords if k.arg=="version" and isinstance(k.value,ast.Constant)]
print(json.dumps(dict(runtime=runtime,uid=os.getuid(),gid=os.getgid(),exe=sys.executable,
    python=platform.python_version(),packages=packages,deb=sorted(deb),files=files)))
"""


def docker(*args, timeout=30):
    try:
        return execute(["docker", *args], timeout=timeout)
    except Failure as e:
        raise Failure(e.code, f"Docker {' '.join(args[:2])} failed", e.raw) from e


def arch(name):
    return {"aarch64": "arm64", "arm64": "arm64", "amd64": "amd64", "x86_64": "amd64"}.get(name)


def preflight():
    system = platform.system()
    cpu = arch(platform.machine())
    require((system, cpu) in {("Linux", "amd64"), ("Darwin", "arm64")}, "Unsupported host")
    require(
        not any(os.getenv(v) for v in ("DOCKER_HOST", "BUILDKIT_HOST", "BUILDX_BUILDER")),
        "Unexpected daemon or builder override",
    )
    ctx = "default" if system == "Linux" else "desktop-linux"
    require(docker("context", "show") == ctx, "Unexpected Docker context")
    endpoint = docker("context", "inspect", ctx, "--format", "{{.Endpoints.docker.Host}}")
    expected = (
        "/var/run/docker.sock"
        if system == "Linux"
        else str(Path.home() / ".docker/run/docker.sock")
    )
    require(endpoint == "unix://" + expected, "Expected local engine socket")
    client, server, system_os, engine, cores, memory = (
        docker(
            "version",
            "--format",
            "{{.Client.Version}} {{.Server.Version}} {{.Server.Os}} {{.Server.Arch}}",
        ).split()
        + docker("info", "--format", "{{.NCPU}} {{.MemTotal}}").split()
    )
    require(system_os == "linux" and arch(engine) == cpu, "Wrong engine architecture")
    version = docker("buildx", "version").split()[1]
    builder = docker("buildx", "inspect", ctx)
    target = "linux/" + cpu
    require(
        re.match(r"v?\d+\.\d+", version)
        and re.search(r"(?m)^Driver:\s+docker\s*$", builder)
        and re.search(r"(?m)^Status:\s+running\s*$", builder)
        and re.search(r"(?m)^Endpoint:\s+" + re.escape(ctx) + r"\s*$", builder)
        and re.search(r"(?m)^Platforms:.*\b" + target + r"(?=[*,\s]|$)", builder),
        "Local Docker driver or target unavailable",
    )
    free = shutil.disk_usage(".").free
    require(
        free >= 4 * 1024**3 and int(memory) >= 2 * 1024**3,
        f"Need 4 GiB workspace and 2 GiB engine memory, found {free} / {memory} bytes",
    )
    return dict(
        host=system,
        platform=target,
        builder=ctx,
        client=client,
        server=server,
        buildx=version,
        driver="docker",
        workspace_free=free,
        cores=int(cores),
        memory=int(memory),
    )


def bases(platform_name):
    refs = [
        line.split()[1]
        for line in Path("Dockerfile").read_text().splitlines()
        if line.startswith(("FROM python:", "FROM ghcr.io/"))
    ]
    require(
        len(refs) == 2
        and refs[0].startswith("ghcr.io/astral-sh/uv:0.13.1@")
        and refs[1].startswith("python:3.12-slim-bookworm@"),
        "Unexpected base images",
    )
    result = []
    for ref in refs:
        require(re.fullmatch(IDENTITY, ref.split("@")[-1]), "Missing base digest")
        index = json.loads(docker("buildx", "imagetools", "inspect", "--raw", ref, timeout=90))
        children = [
            m["digest"]
            for m in index["manifests"]
            if [m["platform"]["os"], m["platform"]["architecture"]] == platform_name.split("/")
        ]
        require(
            len(children) == 1 and re.fullmatch(IDENTITY, children[0]),
            "Missing platform manifest",
        )
        result.append(dict(index=ref, child=children[0]))
    return result


def labels(build):
    values = {OWNER: SOURCE, REV: build.rev, VARIANT: build.target, DIGEST: build.digest}
    if hasattr(build, "delivery_version"):
        values["org.opencontainers.image.version"] = build.delivery_version
    return values


def arguments(build, host, root, tag):
    cpu = host["platform"].split("/")[1]
    args = [
        "buildx",
        "build",
        "--builder",
        host.get("cache_builder", host["builder"]),
        "--progress=plain",
        "--platform",
        host["platform"],
        "--target",
        build.target,
        "--output=type=docker,rewrite-timestamp=true",
        "--tag",
        tag,
        "--build-arg",
        "SOURCE_DATE_EPOCH=" + build.epoch,
        "--build-arg",
        f"CACHE_ID=securellm-uv-linux-{cpu}-py312",
    ]
    for key, value in labels(build).items():
        args.extend(["--label", key + "=" + value])
    return [*args, str(root)]


def stage(build, root):
    build.verify_source()
    build.stage(root)
    actual = {}
    for f in root.rglob("*"):
        require(not f.is_symlink(), "Indirect build input")
        if f.is_file():
            actual[str(f.relative_to(root))] = sha(f.read_bytes())
    require(
        actual == build.files | {k: sha(v) for k, v in build.extra.items()}, "Staging drift"
    )


def inspect_image(ref):
    fields = (
        "Id",
        "Os",
        "Architecture",
        "Size",
        "RootFS.Layers",
        "Config.Labels",
        "Config.User",
        "Config.WorkingDir",
        "Config.Cmd",
        "Config.Entrypoint",
        "Config.ExposedPorts",
        "Config.Healthcheck",
    )

    def project(field):
        if field.startswith("Config."):
            return '{{json (index .Config "' + field.split(".")[1] + '")}}'
        return "{{json ." + field + "}}"

    fmt = "[" + ",".join(map(project, fields)) + "]"
    data = dict(
        zip(fields, json.loads(docker("image", "inspect", ref, "--format", fmt)), strict=True)
    )
    # Select the one application setting instead of printing all image variables.
    mode = (
        "{{range .Config.Env}}"
        '{{if eq (index (split . "=") 0) "SECURELLM_GUARDRAILS_MODE"}}{{.}}{{end}}{{end}}'
    )
    data["mode"] = docker("image", "inspect", data["Id"], "--format", mode)
    return data


def config(build, host, info):
    require(
        re.fullmatch(IDENTITY, info["Id"])
        and info["Size"] > 0
        and info["RootFS.Layers"]
        and all(re.fullmatch(IDENTITY, x) for x in info["RootFS.Layers"])
        and info["Os"] + "/" + info["Architecture"] == host["platform"],
        "Invalid image identity",
    )
    require(labels(build).items() <= info["Config.Labels"].items(), "Incorrect provenance")
    require(
        info["Config.User"] == "65532:65532" and info["Config.WorkingDir"] == "/app",
        "Wrong image user or workdir",
    )
    cmd = info["Config.Cmd"]
    entry = info["Config.Entrypoint"]
    ports = info["Config.ExposedPorts"]
    health = info["Config.Healthcheck"]
    if build.target == "evaluation":
        require(
            entry == ["python", "-m", "evaluation"]
            and cmd == ["--help"]
            and not ports
            and not health
            and not info["mode"],
            "Unexpected CLI configuration",
        )
    else:
        require(
            not entry
            and cmd
            == [
                "python",
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "0.0.0.0",
                "--port",
                "8000",
                "--no-access-log",
                "--workers",
                "1",
            ]
            and ports == {"8000/tcp": {}}
            and info["mode"] == "SECURELLM_GUARDRAILS_MODE=" + build.target
            and health
            and health["Test"][:3] == ["CMD", "python", "-c"]
            and "/health" in health["Test"][3]
            and "127.0.0.1" in health["Test"][3]
            and "8000" in health["Test"][3]
            and "r.status==200" in health["Test"][3]
            and health["Retries"] == 3,
            "Incorrect gateway configuration",
        )
    return sha(
        encoded({k: v for k, v in info.items() if k.startswith("Config.") or k == "mode"})
    )


def contents(build, data):
    require(
        data["uid"] == data["gid"] == 65532
        and data["exe"] == "/app/.venv/bin/python"
        and data["python"].startswith("3.12.")
        and data["deb"],
        "Unexpected interpreter or UID",
    )
    expected = {
        k: v
        for k, v in build.files.items()
        if k not in ("Dockerfile", ".dockerignore", "pyproject.toml", "uv.lock")
    }
    if build.target == "evaluation":
        expected["uv.lock"] = build.files["uv.lock"]
        expected["/opt/securellm/build-source.json"] = sha(build.extra["build-source.json"])
    require(data["files"] == expected, "Application file set or content changed")

    def canonical(s):
        return re.sub(r"[-_.]+", "-", s).lower()

    locked = {
        (canonical(p["name"]), p.get("version"))
        for p in tomllib.loads(Path("uv.lock").read_text())["package"]
    }
    installed = {canonical(k): v for k, v in data["packages"]}
    require(
        len(installed) == len(data["packages"]) and installed.items() <= locked,
        "Unpinned package",
    )
    require(
        {"fastapi", "pydantic", "pyyaml", "uvicorn"} <= installed.keys()
        and not {"pytest", "ruff"} & installed.keys()
        and (
            ("nemoguardrails" not in installed)
            if build.target == "native"
            else installed.get("nemoguardrails") == "0.25.0"
        )
        and "httpx" in installed,
        "Wrong dependency profile",
    )
    return dict(
        package_count=len(installed),
        python=data["python"],
        dependencies_sha256=sha(encoded([installed, data["deb"], data["python"]])),
        files_sha256=sha(encoded(expected)),
    )


def probe(ref, target):
    nonce = uuid4().hex
    with TemporaryDirectory() as d:
        cid = Path(d) / "cid"
        try:
            raw = docker(
                "run",
                "--rm",
                "--cidfile",
                str(cid),
                "--label",
                "lab.securellm.probe=" + nonce,
                "--network=none",
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--memory=1g",
                "--pids-limit=128",
                "--cpus=1",
                "--no-healthcheck",
                "--pull=never",
                "--tmpfs",
                "/tmp:rw,noexec,nosuid,nodev,size=64m",
                "--entrypoint",
                "python",
                ref,
                "-B",
                "-c",
                PROBE,
                target,
                timeout=90,
            )
            return json.loads(raw.splitlines()[-1])
        finally:
            if cid.exists():
                key = cid.read_text().strip()
                if (
                    re.fullmatch("[a-f0-9]{64}", key)
                    and key
                    in docker(
                        "ps",
                        "-aq",
                        "--no-trunc",
                        "--filter",
                        "label=lab.securellm.probe=" + nonce,
                    ).splitlines()
                ):
                    docker("container", "rm", "-f", key)


def tag_id(tag):
    value = docker("image", "ls", "--no-trunc", "-q", tag)
    require(not value or re.fullmatch(IDENTITY, value), "Ambiguous tag")
    return value


@contextmanager
def temporary_tag(build, report, sequence):
    tag = f"securellm-ci:{build.target}-{sequence}-{uuid4().hex}"
    require(not tag_id(tag), "Tag in use")
    owned = {}
    try:
        yield tag, owned
    finally:
        pending = sys.exc_info()[0] is not None
        try:
            current = tag_id(tag)
            if current:
                image = inspect_image(tag)
                require(
                    current == image["Id"] == owned.get("id", current)
                    and labels(build).items() <= image["Config.Labels"].items(),
                    "Temporary image changed, refusing cleanup",
                )
                docker("image", "rm", tag)
                require(not tag_id(tag), "Temporary image retained")
            report["cleaned"] = True
        except BaseException:
            report["cleaned"] = False
            if not pending:
                raise


def build_one(build, host, row, sequence, *, retain=None):
    row.update(
        target=build.target,
        platform=host["platform"],
        source_commit=build.rev,
        inputs=build.digest,
        lock=build.files["uv.lock"],
        step="staging",
    )
    with TemporaryDirectory() as directory, ExitStack() as local:
        tag, owned = (retain if retain is not None else local).enter_context(
            temporary_tag(build, row, sequence)
        )
        root = Path(directory)
        stage(build, root)
        row["step"] = "build/load"
        start = monotonic()
        args = arguments(build, host, root, tag)
        if sequence == 1 and build.target == "native" and "cache_builder" in host:
            from . import cache_ci

            if cache_ci.hit("layer"):
                args[-1:-1] = [
                    "--cache-from",
                    "type=local,src=" + str(cache_ci.root() / "layer"),
                ]
            log = docker(*args, timeout=900)
            row["external_native"] = cache_ci.imported_native(log)
        else:
            docker(*args, timeout=900)
        row["build_ms"] = round((monotonic() - start) * 1000, 2)
        start = monotonic()
        row["step"] = "inspect"
        info = inspect_image(tag)
        owned["id"] = info["Id"]
        row["config"] = config(build, host, info)
        row.update(image_id=info["Id"], size_bytes=info["Size"], layers=info["RootFS.Layers"])
        row["step"] = "probe"
        row.update(contents(build, probe(info["Id"], build.target)))
        require(tag_id(tag) == info["Id"], "Image moved")
        build.verify_source()
        row["check_ms"] = round((monotonic() - start) * 1000, 2)
        row["step"] = "cleanup"
    row.update(step="done", status="PASS")
    return tag


def repeat(a, b):
    require(
        all(a[k] == b[k] for k in ("target", "config", "inputs", "lock")),
        "Configuration or build inputs changed",
    )
    return compare(a, b, strict=True)


def identity():
    checkout = git("rev-parse", "HEAD")
    tree = git("rev-parse", "HEAD^{tree}")
    require(not git("status", "--porcelain"), "Clean checkout required")
    result = dict(schema=1, checkout=checkout, tree=tree)
    if os.getenv("GITHUB_ACTIONS") == "true":
        env = os.environ
        rec = json.loads(env.get("PYTHON_RECEIPT") or "{}")
        result.update(run=env["GITHUB_RUN_ID"], attempt=env["GITHUB_RUN_ATTEMPT"])
        require(
            env["GITHUB_SHA"] == checkout
            and rec.get("role") == "python"
            and result.items() <= rec.items()
            and re.fullmatch(r"[0-9a-f]{64}", rec.get("digest", ""))
            and all(result[k].isdigit() for k in ("run", "attempt")),
            "Python evidence mismatch",
        )
    return result


def publish(report, ok):
    if os.getenv("GITHUB_ACTIONS") != "true":
        return
    rows = report["rows"]
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as out:
        print(
            "### Docker Build CI", os.environ["GITHUB_SHA"], "PASS" if ok else "FAIL", file=out
        )
        print(
            "Run",
            os.environ["GITHUB_RUN_ID"],
            "attempt",
            os.environ["GITHUB_RUN_ATTEMPT"],
            os.environ["GITHUB_EVENT_NAME"],
            "·",
            report["step"],
            file=out,
        )
        print(
            "\n|Target|Step|Result|MiB|Build+load ms|Check ms|Cleaned|",
            "\n|---|---|---|---|---|---|---|",
            file=out,
        )
        for row in rows:
            print(
                "|",
                row["target"],
                "|",
                row.get("step", "-"),
                "|",
                row["status"],
                "|",
                round(row.get("size_bytes", 0) / 2**20, 2),
                "|",
                row.get("build_ms", "-"),
                "|",
                row.get("check_ms", "-"),
                "|",
                row.get("cleaned", "-"),
                "|",
                file=out,
            )
        if "host" in report:
            h = report["host"]
            print(
                "Platform",
                h["platform"],
                "engine",
                h["server"],
                "Buildx",
                h["buildx"],
                file=out,
            )
        for row in rows[:3]:
            if "inputs" in row:
                print("- ", row["target"], row["inputs"], row.get("image_id", "-"), file=out)
        print("\nReproduce with make setup and make ci-docker-repro.", file=out)
    if ok and rows:
        receipt = report["identity"] | dict(
            role="docker",
            platform=report["host"]["platform"],
            lock=rows[0]["lock"],
            targets=[
                {k: r[k] for k in ("target", "image_id", "inputs", "status", "cleaned")}
                for r in rows[:3]
            ],
        )
        with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
            print("receipt=" + encoded(receipt).decode(), file=out)


def run(name):
    report = dict(step="identity", rows=[])
    try:
        report["identity"] = identity()
        report["step"] = "preflight"
        host = report["host"] = preflight()
        if os.getenv("GITHUB_ACTIONS") == "true":
            require(host["platform"] == "linux/amd64", "AMD64 required in Actions")
        builds = [Build(SimpleNamespace(target=t)) for t in TARGETS]
        if name != "ci-docker-preflight":
            report["step"] = "base manifests"
            report["bases"] = bases(host["platform"])
            for turn in range(2 if name == "ci-docker-repro" else 1):
                batch = [dict(target=t, status="NOT_TESTED") for t in TARGETS]
                report["rows"].extend(batch)
                for build, row in zip(builds, batch, strict=True):
                    report["step"] = build.target
                    row["status"] = "FAIL"
                    build_one(build, host, row, turn)
                    if turn:
                        row["comparison"] = repeat(
                            report["rows"][TARGETS.index(build.target)], row
                        )
            require(identity() == report["identity"], "Source drift")
            report["free_after"] = shutil.disk_usage(".").free
        report["step"] = "complete"
    except Exception as exc:
        error = (
            exc
            if isinstance(exc, Failure)
            else Failure(6, "Invalid build data: " + type(exc).__name__)
        )
        error.details = report
        publish(report, False)
        if error is exc:
            raise
        raise error from exc
    publish(report, True)
    return report
