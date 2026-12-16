"""Exercise real CI aggregation logic without connecting to a Docker daemon."""

import hashlib
import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from scripts.ops import image_ci as ci
from scripts.ops.core import Failure

SHA = "a" * 40
TREE = "b" * 40
HASH = "c" * 64
IMAGE = "sha256:" + HASH
HOST = dict(builder="default", platform="linux/amd64")


def workflow(name="ci"):
    return yaml.load(Path(f".github/workflows/{name}.yml").read_text(), Loader=yaml.BaseLoader)


def test_dag():
    caller = workflow()
    jobs = caller["jobs"]
    assert set(jobs) == {"check", "docker-build", "verify", "quality"}
    assert caller["permissions"] == {"contents": "read"}
    docker = jobs["docker-build"]
    assert docker["needs"] == "check" and "if" not in docker
    assert docker["runs-on"] == "ubuntu-24.04" and int(docker["timeout-minutes"]) <= 40
    assert docker["steps"][0]["with"]["persist-credentials"] == "false"
    assert all(len(s["uses"].split("@")[1]) == 40 for s in docker["steps"] if "uses" in s)
    step = next(s for s in docker["steps"] if s.get("id") == "build")
    assert step["run"] == "make ci-container-integration"
    import inspect

    from scripts.ops import cache_ci

    assert any("scripts.ops.cache_ci prepare" in s.get("run", "") for s in docker["steps"])
    assert '["make", "setup-all"]' in inspect.getsource(cache_ci.main)
    assert "needs.check.outputs.receipt" in step["env"]["PYTHON_RECEIPT"]
    assert "steps.build.outputs.receipt" in docker["outputs"]["receipt"]
    py = workflow("platform-compatibility")
    assert (
        "jobs.gate.outputs.receipt" in py["on"]["workflow_call"]["outputs"]["receipt"]["value"]
    )
    assert "steps.validate.outputs.receipt" in py["jobs"]["gate"]["outputs"]["receipt"]
    assert py["jobs"]["gate"]["steps"][0]["id"] == "validate"
    gate = jobs["quality"]
    assert (
        set(gate["needs"]) == {"check", "docker-build", "verify"} and "always()" in gate["if"]
    )
    assert not gate["permissions"] and not any("uses" in s for s in gate["steps"])
    for word in (
        "continue-on-error",
        "--push",
        "docker login",
        "packages: write",
        "pull_request_target",
        "secrets.",
        "overwrite: true",
    ):
        assert word not in json.dumps(caller)


def records():
    common = dict(schema=1, run="12", attempt="1", checkout=SHA, tree=TREE)
    rows = [
        dict(
            target=t, inputs=HASH, image_id="sha256:" + str(i) * 64, status="PASS", cleaned=True
        )
        for i, t in enumerate(ci.TARGETS, 1)
    ]
    return (
        dict(common, role="python", digest=HASH),
        dict(
            common,
            role="docker",
            platform=HOST["platform"],
            targets=rows,
            lock=HASH,
            config=HASH,
            evidence=HASH,
            selected_round=2,
            first=[HASH] * 3,
            links={
                "gateway-native": rows[0]["image_id"],
                "gateway-hybrid": rows[1]["image_id"],
                **dict.fromkeys(
                    ["evaluation", "evaluation-reader", "integration-client"],
                    rows[2]["image_id"],
                ),
            },
            counts={
                "native/native": [22, 22, 19, 19],
                "hybrid/hybrid": [24, 24, 21, 21],
                "dual/native": [22, 22, 19, 19],
                "dual/hybrid": [24, 24, 21, 21],
            },
            dns=[1, 1, 3],
            operations=["stop", "start", "restart", "recreate"],
            peer="gateway-hybrid",
            samples={"native": [60], "hybrid": [60], "first": [60, 60], "second": [60, 60]},
            persisted=True,
            reproduced=True,
            cleaned=["dual", "hybrid", "native", "volume"],
        ),
    )


def decide(tmp_path, py, image, job="check", state="success", alter=None):
    needs = {
        name: dict(result="success", outputs=dict(receipt=json.dumps(value)))
        for name, value in [("check", py), ("docker-build", image)]
    }
    outputs = needs["docker-build"]["outputs"]
    outputs.update(tree=TREE, artifact="456", name="sl45-v1-12-1", archive=HASH, manifest=HASH)
    proof = dict(
        schema=1,
        role="verification",
        tree=TREE,
        checkout=SHA,
        run="12",
        attempt="1",
        event="push",
        workflow="CI",
        repo="Zykis1024/SecureLLM-Infra-Lab",
        repository_id="1493451478",
        artifact="456",
        name="sl45-v1-12-1",
        archive=HASH,
        manifest=HASH,
        lock=HASH,
        config=HASH,
        evidence=HASH,
        images=[f"sha256:{str(i) * 64}" for i in (1, 2, 3)],
        python_digest=HASH,
        python_record=hashlib.sha256(
            json.dumps(py, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
    )
    if alter:
        proof.update(alter)
    needs["verify"] = dict(result="success", outputs=dict(receipt=json.dumps(proof)))
    if state == "missing":
        del needs[job]
    elif state == "invalid":
        needs[job]["outputs"]["receipt"] = "{"
    else:
        needs[job]["result"] = state
    step = workflow()["jobs"]["quality"]["steps"][0]
    assert "toJSON(needs)" in step["env"]["RESULTS"]
    summary = tmp_path / "summary"
    result = subprocess.run(
        ["/bin/bash", "-eo", "pipefail", "-c", step["run"]],
        cwd=tmp_path,
        env=dict(
            PATH=os.environ["PATH"],
            RESULTS=json.dumps(needs),
            GITHUB_SHA=SHA,
            GITHUB_EVENT_NAME="push",
            GITHUB_REPOSITORY="Zykis1024/SecureLLM-Infra-Lab",
            GITHUB_REPOSITORY_ID="1493451478",
            GITHUB_RUN_ID="12",
            GITHUB_RUN_ATTEMPT="1",
            GITHUB_STEP_SUMMARY=str(summary),
        ),
        timeout=10,
        capture_output=True,
    )
    assert ("PASS:" in summary.read_text()) == (result.returncode == 0)
    return result.returncode


def test_success(tmp_path):
    assert decide(tmp_path, *records()) == 0


@pytest.mark.parametrize("job", ["check", "docker-build"])
@pytest.mark.parametrize(
    "state", ["failure", "cancelled", "skipped", "timed_out", "missing", "invalid"]
)
def test_refuse_job(tmp_path, job, state):
    assert decide(tmp_path, *records(), job, state) != 0


@pytest.mark.parametrize(
    "key,value",
    [
        ("checkout", TREE),
        ("tree", SHA),
        ("role", "python"),
        ("schema", True),
        ("run", "13"),
        ("attempt", "2"),
        ("platform", "linux/arm64"),
        ("lock", ""),
        ("targets", []),
    ],
)
def test_refuse_other_results(tmp_path, key, value):
    py, image = records()
    image[key] = value
    assert decide(tmp_path, py, image) != 0


@pytest.mark.parametrize(
    "key,value",
    [
        ("target", "hybrid"),
        ("status", "FAIL"),
        ("cleaned", False),
        ("image_id", "sha256:" + "2" * 64),
        ("inputs", None),
    ],
)
def test_wrong_target(tmp_path, key, value):
    py, image = records()
    image["targets"][0][key] = value
    assert decide(tmp_path, py, image) != 0


def build(target="native"):
    return SimpleNamespace(
        target=target, rev=SHA, digest=HASH, epoch="100", files={"uv.lock": HASH}
    )


@pytest.mark.parametrize("target", ci.TARGETS)
def test_arguments(target, tmp_path):
    args = ci.arguments(build(target), HOST, tmp_path, "temp")
    assert args[args.index("--target") + 1] == target
    assert "linux/amd64" in args and "CACHE_ID=securellm-uv-linux-amd64-py312" in args
    assert (
        "SOURCE_DATE_EPOCH=100" in args
        and "--output=type=docker,rewrite-timestamp=true" in args
        and "--provenance=false" in args
        and "--push" not in args
    )
    assert args[-1] == str(tmp_path) and "default" in args


@pytest.mark.parametrize("bad", ["unexpected", "link", "missing", "modified"])
def test_bad_staging(tmp_path, bad):
    b = build()
    b.verify_source = lambda: None
    b.extra = {}
    b.files = {"source": ci.sha(b"ok")}

    def populate(root):
        f = root / "source"
        if bad == "missing":
            return
        if bad == "link":
            f.symlink_to(tmp_path.parent)
            return
        f.write_bytes(b"other" if bad == "modified" else b"ok")
        if bad == "unexpected":
            (root / "other").touch()

    b.stage = populate
    with pytest.raises(Failure):
        ci.stage(b, tmp_path)


@pytest.mark.parametrize("failure", ["host", "endpoint", "builder", "disk", "engine", "daemon"])
def test_preflight(monkeypatch, failure):
    monkeypatch.setattr(ci.platform, "system", lambda: "Linux")
    monkeypatch.setattr(ci.platform, "machine", lambda: "x86_64")
    for key in ("DOCKER_HOST", "BUILDKIT_HOST", "BUILDX_BUILDER"):
        monkeypatch.delenv(key, raising=False)
    answers = {
        "context show": "default",
        "context inspect": "unix:///var/run/docker.sock",
        "version --format": "29 29 linux amd64",
        "info --format": "2 8000000000",
        "buildx version": "buildx v0.30.1",
        "buildx inspect": "Driver: docker\n"
        "Endpoint: default\nStatus: running\nPlatforms: linux/amd64",
    }
    monkeypatch.setattr(ci, "docker", lambda *args: answers[" ".join(args[:2])])
    monkeypatch.setattr(ci.shutil, "disk_usage", lambda _: SimpleNamespace(free=10**10))
    assert ci.preflight()["platform"] == "linux/amd64"
    if failure == "host":
        monkeypatch.setenv("DOCKER_HOST", "unexpected")
    if failure == "endpoint":
        answers["context inspect"] = "remote"
    if failure == "builder":
        answers["buildx inspect"] = "Platforms: linux/arm64"
    if failure == "disk":
        monkeypatch.setattr(ci.shutil, "disk_usage", lambda _: SimpleNamespace(free=1))
    if failure == "engine":
        answers["version --format"] = "29 29 linux arm64"
    if failure == "daemon":

        def unavailable(*args):
            raise Failure(3, "Unavailable")

        monkeypatch.setattr(ci, "docker", unavailable)
    with pytest.raises(Failure):
        ci.preflight()


@pytest.mark.parametrize(
    "key,value",
    [
        ("Os", "other"),
        ("Architecture", "arm64"),
        ("Config.User", "0"),
        ("Config.Labels", {}),
        ("Config.Entrypoint", ["other"]),
        ("Config.Healthcheck", {"Test": []}),
        ("mode", "native"),
        ("Config.Cmd", []),
    ],
)
def test_wrong_image(key, value):
    b = build("evaluation")
    data = {
        "Id": IMAGE,
        "Size": 1,
        "RootFS.Layers": [IMAGE],
        "Os": "linux",
        "Architecture": "amd64",
        "Config.User": "65532:65532",
        "Config.WorkingDir": "/app",
        "Config.Labels": ci.labels(b),
        "Config.Entrypoint": ["python", "-m", "evaluation"],
        "Config.Cmd": ["--help"],
        "Config.ExposedPorts": None,
        "Config.Healthcheck": None,
        "mode": "",
    }
    assert ci.config(b, HOST, data)
    data[key] = value
    with pytest.raises(Failure):
        ci.config(b, HOST, data)


@pytest.mark.parametrize(
    "changed",
    ["files_sha256", "dependencies_sha256", "config", "lock", "target", "layers", "image_id"],
)
def test_rebuild(changed):
    row = dict.fromkeys(
        [
            "target",
            "inputs",
            "lock",
            "config",
            "source_commit",
            "platform",
            "layers",
            "image_id",
            "dependencies_sha256",
            "files_sha256",
        ],
        "same",
    )
    assert all(ci.repeat(row, row.copy()).values())
    with pytest.raises(Failure):
        ci.repeat(row, row | {changed: "new"})


def test_refuse_changed_owner(monkeypatch):
    b = build()
    ids = iter(["", IMAGE])
    monkeypatch.setattr(ci, "tag_id", lambda _: next(ids))
    monkeypatch.setattr(ci, "inspect_image", lambda _: {"Id": IMAGE, "Config.Labels": {}})
    monkeypatch.setattr(ci, "docker", lambda *_: pytest.fail("must not remove changed tag"))
    report = {}
    with pytest.raises(Failure), ci.temporary_tag(b, report, 0):
        pass
    assert report["cleaned"] is False


@pytest.mark.parametrize("target", ci.TARGETS)
@pytest.mark.parametrize("code", [6, 124])
def test_stop_on_failure(monkeypatch, target, code):
    monkeypatch.setattr(ci, "identity", lambda: {})
    monkeypatch.setattr(ci, "preflight", lambda: HOST)
    monkeypatch.setattr(ci, "Build", lambda lab: build(lab.target))
    monkeypatch.setattr(ci, "bases", lambda _: [])
    published = []
    monkeypatch.setattr(ci, "publish", lambda _, ok: published.append(ok))
    calls = []

    def fail(b, host, row, turn):
        calls.append(b.target)
        if b.target == target:
            raise Failure(code, "expected", code)
        row["status"] = "PASS"

    monkeypatch.setattr(ci, "build_one", fail)
    with pytest.raises(Failure) as failure:
        ci.run("ci-docker-repro")
    assert failure.value.raw == code and published == [False]
    assert calls == list(ci.TARGETS[: ci.TARGETS.index(target) + 1])


@pytest.mark.parametrize(
    "mistake", ["nemo", "version", "uid", "file", "missing", "dev", "httpx"]
)
def test_image_contents(mistake):
    b = build()
    locked = {
        p["name"]: p.get("version")
        for p in ci.tomllib.loads(Path("uv.lock").read_text())["package"]
    }
    packages = {k: locked[k] for k in ("fastapi", "pydantic", "uvicorn", "pyyaml", "httpx")}
    info = dict(
        uid=65532,
        gid=65532,
        exe="/app/.venv/bin/python",
        python="3.12.1",
        deb=["pkg"],
        files={},
        packages=list(packages.items()),
    )
    assert ci.contents(b, info)["package_count"] == 5
    if mistake == "nemo":
        packages["nemoguardrails"] = "0.25.0"
    elif mistake == "version":
        packages["uvicorn"] = "not-locked"
    elif mistake == "uid":
        info["uid"] = 0
    elif mistake == "file":
        info["files"]["extra"] = HASH
    elif mistake == "missing":
        packages.pop("pyyaml")
    elif mistake == "httpx":
        packages.pop("httpx")
    else:
        packages["pytest"] = locked["pytest"]
    info["packages"] = list(packages.items())
    with pytest.raises(Failure):
        ci.contents(b, info)


def test_upstream_required_before_docker(monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_SHA", SHA)
    monkeypatch.setenv("GITHUB_RUN_ID", "12")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    monkeypatch.setattr(
        ci, "git", lambda *args: {"HEAD": SHA, "HEAD^{tree}": TREE, "--porcelain": ""}[args[-1]]
    )
    upstream = records()[0]
    monkeypatch.setenv("PYTHON_RECEIPT", json.dumps(upstream))
    assert ci.identity()["tree"] == TREE
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    with pytest.raises(Failure):
        ci.identity()
