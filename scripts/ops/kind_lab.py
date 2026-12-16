"""Ephemeral single-node compatibility checks for local Apple Silicon Docker Desktop."""

import hashlib
import json
import os
import re
import secrets
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import uuid4

import yaml

from . import environment, release
from .core import Failure, atomic, require, safe

OUT = Path("artifacts/phase-5.1")
KIND = OUT / "kind"
VERSION = "v0.33.0"
CHECKSUM = "0c8c7dbe5e23594a198b786c4bc13dacc101fa6196b0cb0b23a1ca44e61f4b4f"
NODE = (
    "kindest/node:v1.36.4@sha256:"
    "099e049362a1526b2db71494e1947aae99bd16290d7c895f2b7ea312e3cbfaed"
)
CLUSTER = Path("deploy/kind/cluster.yaml")
GATEWAY = CLUSTER.with_name("gateway.yaml")
CLIENT = Path(__file__).with_name("kind_probe.py")
NS = "sl-lab"


def validate_cluster(value):
    require(
        value
        == dict(
            kind="Cluster",
            apiVersion="kind.x-k8s.io/v1alpha4",
            networking=dict(apiServerAddress="127.0.0.1", apiServerPort=0),
            nodes=[dict(role="control-plane", image=NODE)],
        ),
        "Unexpected kind topology",
    )


def compatible(client, server):
    def parts(version):
        require(re.fullmatch(r"v1\.\d+\.\d+", version), "Unexpected Kubernetes version")
        return int(version.split(".")[1])

    require(
        abs(parts(client) - parts(server)) <= 1 and server == NODE.split("@")[0].split(":")[1],
        "Client/server version mismatch",
    )


def validate_node(node):
    info = node["status"]["nodeInfo"]
    require(
        info["architecture"] == "arm64"
        and info["operatingSystem"] == "linux"
        and info["containerRuntimeVersion"].startswith("containerd://")
        and not node["spec"].get("unschedulable")
        and [x["status"] for x in node["status"]["conditions"] if x["type"] == "Ready"]
        == ["True"],
        "Expected one ready schedulable ARM64 node",
    )
    return info


def kubeargs(name, path):
    require(re.fullmatch("sl51-[0-9a-f]{12}", name), "Unexpected cluster")
    return [
        "kubectl",
        "--kubeconfig",
        str(path),
        "--context",
        "kind-" + name,
        "--namespace",
        NS,
        "--request-timeout=170s",
    ]


def render(image, token):
    config, service, deploy = yaml.safe_load_all(GATEWAY.read_text())
    template = deploy["spec"]["template"]
    (container,) = template["spec"]["containers"]
    container["image"] = image
    digest = hashlib.sha256(token.encode()).hexdigest()
    secret = dict(
        apiVersion="v1",
        kind="Secret",
        metadata=dict(name="lab-access"),
        stringData=dict(registry=json.dumps({"kind-test": digest})),
    )
    # Independent client has no gateway environment or service account credentials.
    client = dict(
        apiVersion="v1",
        kind="Pod",
        metadata=dict(name="client"),
        spec={
            "automountServiceAccountToken": False,
            "restartPolicy": "Never",
            "securityContext": template["spec"]["securityContext"],
            "containers": [
                dict(
                    name="client",
                    image=image,
                    imagePullPolicy="Never",
                    command=["python", "-c", "import time;time.sleep(600)"],
                    securityContext=container["securityContext"],
                    resources=dict(
                        requests=dict(cpu="10m", memory="32Mi"),
                        limits=dict(cpu="250m", memory="128Mi"),
                    ),
                )
            ],
        },
    )
    return dict(apiVersion="v1", kind="List", items=[config, secret, service, deploy, client])


def call(args, env, stage, timeout=40, data=None):
    try:
        proc = subprocess.run(
            args,
            env=env,
            input=data or "",
            text=True,
            capture_output=True,
            timeout=timeout,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as err:
        raise Failure(
            6, "Check Kubernetes stage: " + stage, getattr(err, "returncode", None)
        ) from None
    return proc.stdout.strip()


def ensure_kind(path, env):
    """Install a verified release without replacing an existing file."""
    if not path.exists():
        with TemporaryDirectory(dir=path.parent) as td:
            name = "kind-darwin-arm64"
            url = f"https://github.com/kubernetes-sigs/kind/releases/download/{VERSION}/{name}"
            temp = Path(td) / "download"
            try:
                call(
                    [
                        "curl",
                        "--disable",
                        "--fail",
                        "--location",
                        "--proto",
                        "=https",
                        "--proto-redir",
                        "=https",
                        "--retry",
                        "2",
                        "--connect-timeout",
                        "15",
                        "--max-time",
                        "120",
                        "-o",
                        str(temp),
                        url,
                    ],
                    env,
                    "kind download",
                    400,
                )
            except Failure as err:
                # Transport failures only. Do not retry local write or integrity failures.
                if err.raw not in (None, 5, 6, 7, 18, 22, 28, 35, 52, 55, 56, 92):
                    raise
                temp = Path(td) / name
                call(
                    [
                        "gh",
                        "release",
                        "download",
                        VERSION,
                        "--repo",
                        "github.com/kubernetes-sigs/kind",
                        "--pattern",
                        name,
                        "--dir",
                        td,
                    ],
                    env | {"GH_PROMPT_DISABLED": "1", "GH_HOST": "github.com"},
                    "kind release fallback (check gh and network)",
                    240,
                )
            check_binary(temp)
            temp.chmod(0o755)
            os.link(temp, path)
    check_binary(path)


def setup(ctx, env):
    ensure_kind(safe(KIND), env)
    call(
        ["docker", "--context", ctx, "pull", "--platform", "linux/arm64", NODE],
        env,
        "node pull",
        900,
    )


def check_binary(path):
    require(
        path.is_file()
        and not path.is_symlink()
        and path.stat().st_size < 64 * 1024 * 1024
        and hashlib.sha256(path.read_bytes()).hexdigest() == CHECKSUM,
        "Missing or unexpected kind binary. Check make kube-prepare.",
    )


def preflight(ctx, env):
    check_binary(safe(KIND))
    validate_cluster(yaml.safe_load(CLUSTER.read_text()))
    require(
        call([str(KIND), "version"], env, "kind version").split()[1] == VERSION, "kind version"
    )
    version = json.loads(
        call(["kubectl", "version", "--client", "-o", "json"], env, "kubectl client")
    )["clientVersion"]
    require(version["platform"] == "darwin/arm64", "Native kubectl required")
    compatible(version["gitVersion"], "v1.36.4")
    docker = ["docker", "--context", ctx]
    arch = call(
        [*docker, "image", "inspect", "--format", "{{.Os}}/{{.Architecture}}", NODE],
        env,
        "node image (make kube-prepare)",
    )
    require(arch == "linux/arm64", "Unexpected node platform")
    cpus, ram, engine = call(
        [*docker, "info", "--format", "{{.NCPU}} {{.MemTotal}} {{.ServerVersion}}"],
        env,
        "engine",
    ).split()
    require(int(cpus) >= 2 and int(ram) >= 4 * 1024**3, "Lab budget requires 2 CPUs and 4 GiB")
    return dict(
        kind=VERSION,
        kubectl=version["gitVersion"],
        engine=engine,
        cpus=int(cpus),
        ram=int(ram),
        platform=arch,
        node_image=NODE,
    )


def endpoint_ready(slices, uid):
    ready = [
        ep["targetRef"]["uid"]
        for item in slices["items"]
        for ep in item.get("endpoints", [])
        if ep["conditions"].get("ready") is True and not ep["conditions"].get("terminating")
    ]
    return ready == [uid]


def observe(k, service, token, old=None):
    deadline = monotonic() + 155
    while monotonic() < deadline:
        pods = k("get", "pods", "-l", "app=gateway", read=True)["items"]
        ready = [
            p
            for p in pods
            if not p["metadata"].get("deletionTimestamp")
            and any(
                c["type"] == "Ready" and c["status"] == "True"
                for c in p["status"].get("conditions", [])
            )
        ]
        if len(ready) == 1:
            pod = ready[0]
            uid = pod["metadata"]["uid"]
            if uid != old and endpoint_ready(
                k(
                    "get",
                    "endpointslices",
                    "-l",
                    "kubernetes.io/service-name=gateway",
                    read=True,
                ),
                uid,
            ):
                break
        sleep(2)
    else:
        raise Failure(6, "Timed out waiting for replacement and ready EndpointSlice")
    result = k(
        "exec",
        "-i",
        "client",
        "--",
        "python",
        "-c",
        CLIENT.read_text(),
        data=service + "\n" + token + "\n",
    )
    if re.fullmatch(r"failed (uid|address|health|transport|chat|response)", result):
        raise Failure(6, "Service probe " + result)
    require(re.fullmatch(r"dns health chat [1-6]", result), "Service probe")
    verdict, attempts = result.rsplit(" ", 1)
    (status,) = pod["status"]["containerStatuses"]
    require(status["ready"] and status["restartCount"] == 0, "Gateway restarted")
    return pod, dict(
        uid=uid,
        probe=verdict,
        health_attempts=int(attempts),
        ready=True,
        restarts=0,
        revision=pod["metadata"]
        .get("annotations", {})
        .get("lab.securellm/revision", "initial"),
        image_id=status["imageID"],
    )


def exercise(name, path, env, image, report):
    def k(*args, read=False, data=None):
        cmd = kubeargs(name, path) + list(args)
        if read:
            cmd += ["-o", "json"]
        result = call(cmd, env, " ".join(args[:2]), 180, data)
        return json.loads(result) if read else result

    cfg = k("config", "view", "--minify", read=True)
    require(
        cfg["current-context"] == "kind-" + name
        and re.fullmatch(
            r"https://127\.0\.0\.1:[0-9]+", cfg["clusters"][0]["cluster"]["server"]
        ),
        "Unexpected API endpoint",
    )
    require(k("get", "--raw=/readyz") == "ok", "API server not ready")
    server = k("version", read=True)["serverVersion"]["gitVersion"]
    compatible(report["kubectl"], server)
    k("wait", "--for=condition=Ready", "node", "--all", "--timeout=120s")
    (node,) = k("get", "nodes", read=True)["items"]
    info = validate_node(node)
    require(info["kubeletVersion"] == server, "Kubelet version")
    report.update(
        server=server,
        runtime=info["containerRuntimeVersion"],
        ready=True,
        allocatable=node["status"]["allocatable"],
    )
    call(
        [
            *kubeargs(name, path)[:5],
            "-n",
            "kube-system",
            "rollout",
            "status",
            "deployment/coredns",
            "--timeout=120s",
        ],
        env,
        "CoreDNS",
        145,
    )
    k("create", "namespace", NS)
    token = secrets.token_urlsafe(32)
    k("create", "-f", "-", data=json.dumps(render(image, token)))
    k("wait", "--for=condition=Ready", "pod/client", "--timeout=120s")
    service = k("get", "service", "gateway", read=True)["spec"]
    require(
        service["type"] == "ClusterIP" and not service.get("externalIPs"), "Internal service"
    )
    addr = service["clusterIP"]
    observations = []
    report["checks"] = observations
    old = None
    previous = None
    for action in ("initial", "replace", "rollout", "undo"):
        report["action"] = action
        started = monotonic()
        if action == "replace":
            require(previous, "Missing original pod")
            k("delete", "pod", previous, "--wait=false")
        elif action == "rollout":
            patch = {
                "spec": {
                    "template": {"metadata": {"annotations": {"lab.securellm/revision": "2"}}}
                }
            }
            k("patch", "deployment/gateway", "--type=merge", "-p", json.dumps(patch))
        elif action == "undo":
            k("rollout", "undo", "deployment/gateway", "--to-revision=1")
        k("rollout", "status", "deployment/gateway", "--timeout=150s")
        pod, row = observe(k, addr, token, old)
        require(
            row["revision"] == ("2" if action == "rollout" else "initial"), "Revision drift"
        )
        require(pod["spec"]["containers"][0]["image"] == image, "Image drift")
        old = row["uid"]
        previous = pod["metadata"]["name"]
        observations.append(
            dict(action=action, ms=round((monotonic() - started) * 1000), **row)
        )
    require(
        len({r["uid"] for r in observations}) == 4
        and len({r["image_id"] for r in observations}) == 1,
        "Pod identity",
    )
    report.pop("action")


def check_import(expected, status):
    require(
        re.fullmatch(r"sha256:[a-f0-9]{64}", expected) and status["id"] == expected,
        "Imported configuration differs",
    )


def live(ctx, env, report, path, name):
    from .transport import frozen

    row = release.resolve(ctx)["images"]["native"]
    image = row["versioned_reference"]
    # Docker Desktop may identify an OCI index. CRI reports the selected config digest.
    with frozen(row["image_id"], "linux/arm64") as (manifest, _):
        config_id = json.loads(manifest)["config"]["digest"]
    report["config_id"] = config_id
    report.update(
        commit=row["source_commit"],
        tree=row["source_tree"],
        image=row["image_id"],
        inputs=row["inputs_digest"],
        cluster=name,
    )

    def docker(*args):
        return call(["docker", "--context", ctx, *args], env, "docker " + args[0])

    def kind(*args, timeout=240):
        return call([str(KIND), *args, "--name", name], env, "kind " + args[0], timeout)

    def nodes():
        return docker("ps", "-aq", "--filter", "label=io.x-k8s.kind.cluster=" + name)

    network = name + "-net"
    env.update(
        KUBECONFIG=str(path),
        KIND_EXPERIMENTAL_PROVIDER="docker",
        KIND_EXPERIMENTAL_DOCKER_NETWORK=network,
    )
    require(
        not nodes()
        and name not in call([str(KIND), "get", "clusters"], env, "existing clusters").split(),
        "Cluster name collision",
    )
    net = docker("network", "create", "--label", "sl.lab=" + name, network)
    try:
        kind(
            "create",
            "cluster",
            "--config",
            str(CLUSTER),
            "--kubeconfig",
            str(path),
            "--wait",
            "150s",
            timeout=360,
        )
        require(path.is_file() and not path.is_symlink(), "Missing isolated kubeconfig")
        network_ids = json.loads(
            docker(
                "inspect",
                "--format",
                "{{json .NetworkSettings.Networks}}",
                name + "-control-plane",
            )
        )
        require(network_ids[network]["NetworkID"] == net, "Unexpected node network")
        kind("load", "docker-image", image)
        inspect = json.loads(
            docker("exec", name + "-control-plane", "crictl", "inspecti", image)
        )
        check_import(config_id, inspect["status"])
        report["imported_id"] = inspect["status"]["id"]
        exercise(name, path, env, image, report)
    finally:
        try:
            kind("delete", "cluster", "--kubeconfig", str(path), timeout=120)
        finally:
            require(not nodes(), "Cluster cleanup incomplete")
            if net in docker("network", "ls", "--no-trunc", "-q").split():
                docker("network", "rm", net)
            require(
                net not in docker("network", "ls", "--no-trunc", "-q").split(),
                "Isolated network still present",
            )
            report["cleaned"] = True


def run(op):
    ctx, _ = environment.docker()
    root = safe(OUT)
    root.mkdir(parents=True, exist_ok=True)
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("KUBE", "KIND", "SECURELLM_", "PYTHON", "COMPOSE_", "DOCKER_"))
    }
    env.update(DOCKER_CONTEXT=ctx)
    if op == "kube-prepare":
        setup(ctx, env)
    info = preflight(ctx, env)
    if op != "kube-verify":
        return info
    require(not os.environ.get("CI"), "Run locally only")
    name = "sl51-" + uuid4().hex[:12]
    report = dict(schema=1, status="FAIL", cleaned=False, **info)
    started = monotonic()
    receipt = root / (name + ".json")
    try:
        with TemporaryDirectory(prefix=name + "-") as temp:
            path = Path(temp).resolve() / "config"
            live(ctx, env, report, path, name)
        require(not path.exists() and report["cleaned"], "Cleanup incomplete")
        report["status"] = "PASS"
    except Failure as exc:
        report["stage"] = exc.hint
        raise
    finally:
        report["elapsed_ms"] = round((monotonic() - started) * 1000)
        atomic(receipt, report)
    return dict(receipt=str(receipt), **report)
