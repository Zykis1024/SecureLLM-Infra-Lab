"""Manage one persistent kind development environment and separate disposable rehearsals."""

import hashlib
import json
import os
import re
import secrets
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

import yaml

from . import environment, release
from . import kind_lab as lab
from .core import Failure, atomic, require, safe
from .workload_config import (
    LIMIT,
    MODE,
    MODES,
    NS,
    PROFILES,
    WINDOW,
    registry,
    render,
    settings,
)

ROOT = Path("artifacts/phase-5.2")
CLIENT = Path(__file__).with_name("workload_client.py")
FLAGS = ["apply", "--server-side", "--field-manager=securellm-dev"]


def fingerprint(path):
    require(safe(path).is_file() and path.stat().st_mode & 0o077 == 0, "Private file required")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_identity(state, ctx):
    require(
        state["context"] == ctx
        and state["schema"] == 1
        and re.fullmatch("sl52-[0-9a-f]{12}", state["name"])
        and all(
            re.fullmatch("[0-9a-f]{64}", state[k]) for k in ("network", "node", "kube_sha")
        ),
        "Unexpected local owner record",
    )


def check_transition(before, after, change):
    for mode in MODES:
        expected = change and mode == "native"
        old, new = before[mode], after[mode]
        require(
            (old["uid"] != new["uid"]) == expected
            and (old["config"] != new["config"]) == expected
            and old["runtime"] == new["runtime"]
            and old["service"] == new["service"],
            "Unexpected rollout scope: " + mode,
        )


class DevCluster:
    def __init__(self, root, ctx, env):
        self.root = safe(root)
        self.ctx = ctx
        self.env = env.copy()
        self.file = root / "owner.json"
        self.config = root / "kubeconfig"
        self.keys = root / "clients.json"
        self.state = {}

    def bind(self, name):
        self.name = name
        self.node = name + "-control-plane"
        self.network = name + "-net"
        self.env.update(
            KUBECONFIG=str(self.config.absolute()),
            KIND_EXPERIMENTAL_PROVIDER="docker",
            KIND_EXPERIMENTAL_DOCKER_NETWORK=self.network,
        )

    def docker(self, *args):
        return lab.call(["docker", "--context", self.ctx, *args], self.env, "docker " + args[0])

    def kind(self, *args):
        return lab.call(
            [str(lab.KIND), *args, "--name", self.name], self.env, "kind " + args[0], 360
        )

    def k(self, *args, read=False, ns=NS, data=None):
        cmd = [
            "kubectl",
            "--kubeconfig",
            str(self.config),
            "--context",
            "kind-" + self.name,
            "--namespace",
            ns,
            "--request-timeout=210s",
            *args,
        ]
        if read:
            cmd += ["-o", "json"]
        result = lab.call(cmd, self.env, " ".join(args[:2]), 230, data)
        return json.loads(result) if read else result

    def nodes(self):
        return self.docker(
            "ps", "-aq", "--no-trunc", "--filter", "label=io.x-k8s.kind.cluster=" + self.name
        )

    def owner(self):
        check_identity(self.state, self.ctx)
        require(
            self.state["node"] == self.nodes()
            and self.state["network"]
            == self.docker("network", "inspect", self.network, "--format", "{{.Id}}")
            and self.state["kube_sha"] == fingerprint(self.config),
            "Cluster ownership changed",
        )
        require(
            self.k("get", "namespace", NS, read=True)["metadata"]["uid"]
            == self.state["namespace"],
            "Namespace ownership changed",
        )

    def load(self):
        fingerprint(self.file)
        self.state = json.loads(self.file.read_bytes())
        check_identity(self.state, self.ctx)
        self.bind(self.state["name"])
        self.owner()

    def create(self):
        require(not self.root.exists(), "Development state already exists")
        self.bind("sl52-" + uuid4().hex[:12])
        require(
            not self.nodes()
            and not self.docker(
                "network", "ls", "-q", "--filter", "name=^" + self.network + "$"
            ),
            "Unexpected existing resources",
        )
        self.root.mkdir(mode=0o700)
        try:
            net = self.docker(
                "network", "create", "--label", "sl.lab=" + self.name, self.network
            )
        except BaseException:
            self.root.rmdir()
            raise
        self.state = dict(schema=1, name=self.name, context=self.ctx, network=net)
        try:
            self.kind(
                "create",
                "cluster",
                "--config",
                str(lab.CLUSTER),
                "--kubeconfig",
                str(self.config),
                "--wait",
                "150s",
            )
            safe(self.config).chmod(0o600)
            network_ids = json.loads(
                self.docker(
                    "inspect", "--format", "{{json .NetworkSettings.Networks}}", self.node
                )
            )
            require(network_ids[self.network]["NetworkID"] == net, "Unexpected node network")
            local = self.k("config", "view", "--minify", read=True)
            require(
                local["current-context"] == "kind-" + self.name
                and re.fullmatch(
                    r"https://127\.0\.0\.1:[0-9]+", local["clusters"][0]["cluster"]["server"]
                ),
                "Unexpected API endpoint",
            )
            require(self.k("get", "--raw=/readyz") == "ok", "API readiness")
            self.k("wait", "--for=condition=Ready", "node", "--all", "--timeout=120s")
            (node,) = self.k("get", "nodes", read=True)["items"]
            info = lab.validate_node(node)
            v = self.k("version", read=True)
            server = v["serverVersion"]["gitVersion"]
            lab.compatible(v["clientVersion"]["gitVersion"], server)
            require(info["kubeletVersion"] == server, "Kubelet version")
            self.k(
                "rollout", "status", "deployment/coredns", "--timeout=150s", ns="kube-system"
            )
            namespace = self.k("create", "namespace", NS, read=True)["metadata"]["uid"]
            self.state.update(
                node=self.nodes(),
                kube_sha=fingerprint(self.config),
                namespace=namespace,
                server=server,
            )
            keys = {mode: secrets.token_urlsafe(32) for mode in MODES}
            atomic(self.keys, keys)
            for mode in MODES:
                self.k("create", "-f", "-", data=json.dumps(registry(mode, keys[mode])))
            self.owner()
            atomic(self.file, self.state)
        except BaseException:
            self.remove()
            raise

    def remove(self):
        # Existing environments are validated by load(). New ones are unique to this invocation.
        net = self.state["network"]
        try:
            self.kind("delete", "cluster", "--kubeconfig", str(self.config))
        finally:
            require(not self.nodes(), "Cluster removal incomplete")
            if net in self.docker("network", "ls", "--no-trunc", "-q").split():
                self.docker("network", "rm", net)
            require(
                net not in self.docker("network", "ls", "--no-trunc", "-q").split(),
                "Network remains",
            )
        for f in (self.config, self.keys, self.file):
            safe(f).unlink(missing_ok=True)
        self.root.rmdir()

    def import_images(self, source):
        from .transport import frozen

        ids = {}
        for mode in MODES:
            row = source["images"][mode]
            ref = row["versioned_reference"]
            with frozen(row["image_id"], "linux/arm64") as (manifest, _):
                expected = json.loads(manifest)["config"]["digest"]
            self.kind("load", "docker-image", ref)
            actual = json.loads(self.docker("exec", self.node, "crictl", "inspecti", ref))[
                "status"
            ]
            lab.check_import(expected, actual)
            ids[mode] = expected
        return ids

    def apply(self, profile, source):
        spec, configs = render(profile, self.env, source["images"])
        refs = {m: source["images"][m]["versioned_reference"] for m in MODES}
        previous = self.state.copy()
        unchanged = (
            previous.get("refs") == refs
            and previous.get("commit") == source["source"]["source_commit"]
        )
        imports = previous["imports"] if unchanged else self.import_images(source)
        body = json.dumps(spec)
        self.k(*FLAGS, "--dry-run=server", "-f", "-", data=body)
        self.state.update(
            profile=profile,
            configs=configs,
            refs=refs,
            imports=imports,
            commit=source["source"]["source_commit"],
        )
        try:
            result = self.deploy(body)
            atomic(self.file, self.state)
            return result
        except Exception as original:
            self.state = previous
            # Only compensate changes between the two known profiles of one release.
            if unchanged and profile != previous["profile"]:
                self.owner()
                baseline, old = render(previous["profile"], self.env, source["images"])
                require(old == previous["configs"], "Recovery baseline changed")
                try:
                    self.deploy(json.dumps(baseline))
                except Exception as error:
                    raise Failure(
                        6, "Profile restoration failed. Inspect kube-status."
                    ) from error
                raise Failure(
                    6, "Update failed. Previous profile restored and verified."
                ) from original
            raise

    def deploy(self, body):
        self.k(*FLAGS, "-f", "-", data=body)
        for name in ("client", "gateway-native", "gateway-hybrid"):
            self.k("rollout", "status", "deployment/" + name, "--timeout=180s")
        return self.smoke()

    def status(self):
        items = self.k("get", "deployments", read=True)["items"]
        active = {}
        for obj in items:
            name = obj["metadata"]["name"]
            if name in ("gateway-native", "gateway-hybrid"):
                container = obj["spec"]["template"]["spec"]["containers"][0]
                active[name.removeprefix("gateway-")] = container["envFrom"][0]["configMapRef"][
                    "name"
                ]
        return dict(
            name=self.name,
            server=self.state["server"],
            commit=self.state.get("commit"),
            last_verified_profile=self.state.get("profile"),
            config_references_match=active == self.state.get("configs"),
            ready={
                x["metadata"]["name"]: x.get("status", {}).get("readyReplicas", 0)
                for x in items
            },
        )

    def observe(self, mode):
        name = "gateway-" + mode
        service = self.k("get", "service", name, read=True)
        spec = service["spec"]
        require(
            spec["type"] == "ClusterIP"
            and spec["selector"] == dict(app="gateway", mode=mode)
            and not spec.get("externalIPs"),
            "Service drift",
        )
        deadline = monotonic() + 150
        while monotonic() < deadline:
            pods = self.k("get", "pods", "-l", "app=gateway,mode=" + mode, read=True)["items"]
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
                endpoints = self.k(
                    "get",
                    "endpointslices",
                    "-l",
                    "kubernetes.io/service-name=" + name,
                    read=True,
                )
                if lab.endpoint_ready(endpoints, uid):
                    break
            sleep(2)
        else:
            raise Failure(6, "Missing ready endpoint for " + mode)
        (c,) = pod["spec"]["containers"]
        (status,) = pod["status"]["containerStatuses"]
        config = self.state["configs"][mode]
        require(
            c["envFrom"][0]["configMapRef"]["name"] == config
            and c["image"] == self.state["refs"][mode]
            and status["ready"],
            "Pod drift: " + mode,
        )
        pod_name = pod["metadata"]["name"]
        values = self.k("exec", pod_name, "--", "printenv", MODE, LIMIT, WINDOW).splitlines()
        require(
            values == list(settings(mode, self.state["profile"]).values()),
            "Process config drift",
        )
        marker = yaml.safe_load(Path("config/nemo/markers.yaml").read_text())["input_marker"]
        fingerprint(self.keys)
        key = json.loads(self.keys.read_bytes())[mode]
        probe = self.k(
            "exec",
            "-i",
            "deployment/client",
            "--",
            "python",
            "-c",
            CLIENT.read_text(),
            data=json.dumps(dict(mode=mode, key=key, marker=marker, address=spec["clusterIP"])),
            read=False,
        )
        result = json.loads(probe)
        require(
            result["chat"] == 200
            and result["marker"] == (403 if mode == "hybrid" else 200)
            and 1 <= result["health_attempts"] <= 6
            and len(result["connects"]) == 2
            and all(1 <= n <= 6 for n in result["connects"]),
            "Client contract",
        )
        return dict(
            uid=uid,
            service=service["metadata"]["uid"],
            config=config,
            runtime=status["imageID"],
            restarts=status["restartCount"],
            limit=int(values[1]),
            chat=result["chat"],
            marker=result["marker"],
            attempts=result["health_attempts"],
            connects=result["connects"],
        )

    def smoke(self):
        return {m: self.observe(m) for m in MODES}


def rehearse(cluster, source):
    cluster.create()
    try:
        report = dict(
            cluster=cluster.name,
            server=cluster.state["server"],
            commit=source["source"]["source_commit"],
            tree=source["source"]["source_tree"],
        )
        first = cluster.apply("dev", source)
        cluster.load()
        again = cluster.apply("dev", source)
        check_transition(first, again, False)
        tuned = cluster.apply("tuned", source)
        check_transition(again, tuned, True)
        restored = cluster.apply("dev", source)
        check_transition(tuned, restored, True)
        require(restored["native"]["config"] == first["native"]["config"], "Restore mismatch")
        cluster.k("delete", "pods", "-l", "app=gateway,mode=native", "--wait=true")
        recovered = cluster.smoke()
        require(
            recovered["native"]["uid"] != restored["native"]["uid"]
            and recovered["hybrid"]["uid"] == restored["hybrid"]["uid"],
            "Recovery mismatch",
        )
        report.update(
            initial=first,
            repeat=again,
            tuned=tuned,
            restored=restored,
            recovered=recovered,
            imports=cluster.state["imports"],
        )
    finally:
        cluster.remove()
    return dict(**report, cleaned=True)


def local_env(ctx):
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("KUBE", "KIND", "SECURELLM_", "PYTHON", "COMPOSE_", "DOCKER_"))
    }
    env["DOCKER_CONTEXT"] = ctx
    return env


def run(op):
    require(not os.environ.get("CI"), "Local development operations only")
    ctx, _ = environment.docker()
    env = local_env(ctx)
    root = safe(ROOT)
    root.mkdir(parents=True, exist_ok=True)
    if op == "kube-down" and not (root / "dev").exists():
        return dict(status="absent")
    lab.check_binary(safe(lab.KIND))
    if op != "kube-down":
        lab.preflight(ctx, env)
    if op == "kube-render":
        return {profile: render(profile, env)[1] for profile in PROFILES}
    if op == "kube-rehearse":
        started = monotonic()
        run_id = uuid4().hex
        report = rehearse(DevCluster(root / run_id, ctx, env), release.resolve(ctx))
        report["ms"] = round(1000 * (monotonic() - started))
        atomic(root / (run_id + ".json"), report)
        return dict(receipt=run_id + ".json", **report)
    cluster = DevCluster(root / "dev", ctx, env)
    exists = cluster.root.exists()
    if exists:
        cluster.load()
    else:
        require(op == "kube-up", "Run make kube-up first")
    if op == "kube-down":
        cluster.remove()
        return dict(status="removed")
    if op == "kube-status":
        return cluster.status()
    if op == "kube-smoke":
        return cluster.smoke()
    require(op in ("kube-up", "kube-tune"), "Unknown operation")
    source = release.resolve(ctx)
    if not exists:
        cluster.create()
    try:
        return cluster.apply("tuned" if op == "kube-tune" else "dev", source)
    except BaseException:
        if not exists:
            cluster.remove()
        raise
