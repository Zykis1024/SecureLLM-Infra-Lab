"""Disposable, local-only rolling release and recovery experiment."""

import json
import os
import select
import subprocess
from contextlib import contextmanager
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

import yaml

from . import environment, release
from . import kind_lab as lab
from .core import Failure, atomic, require, safe
from .reliability_record import metrics, verify
from .transport import frozen
from .workloads import NS, DevCluster, fingerprint, local_env

ROOT = Path("artifacts/phase-5.3")
LAB = Path("deploy/kubernetes/reliability")
DEP = "deployment/gateway-native"
SELECT = "app=gateway,mode=native"
PROBE = Path(__file__).with_name("rollout_client.py")


@contextmanager
def candidate(cluster, base, run_id):
    name = "securellm-rollout:trial-" + run_id
    d = cluster.docker
    require(not d("image", "ls", "-q", name), "Unexpected candidate tag")
    label = "lab.securellm.trial"
    try:
        lab.call(
            [
                "docker",
                "--context",
                cluster.ctx,
                "build",
                "--pull=false",
                "--network=none",
                "--build-arg",
                "BASE=" + base,
                "--label",
                label + "=" + run_id,
                "-t",
                name,
                str(LAB),
            ],
            cluster.env,
            "candidate build",
            180,
        )
        iid = d("image", "inspect", "--format", "{{.Id}}", name)
        with frozen(iid, "linux/arm64") as (manifest, _):
            digest = json.loads(manifest)["config"]["digest"]
        cluster.kind("load", "docker-image", name)
        actual = json.loads(d("exec", cluster.node, "crictl", "inspecti", name))["status"]
        lab.check_import(digest, actual)
        yield name, digest
    finally:
        if d("image", "ls", "-q", name):
            labels = json.loads(
                d("image", "inspect", "--format", "{{json .Config.Labels}}", name)
            )
            require(labels.get(label) == run_id, "Candidate identity changed")
            d("image", "rm", name)
            require(not d("image", "ls", "-q", name), "Candidate remains")


def measure(cluster, expected, action):
    fingerprint(cluster.keys)
    key = json.loads(cluster.keys.read_bytes())["native"]
    cmd = [
        "kubectl",
        "--kubeconfig",
        str(cluster.config),
        "--context",
        "kind-" + cluster.name,
        "--namespace",
        NS,
        "exec",
        "-i",
        "deployment/client",
        "--",
        "python",
        "-u",
        "-c",
        PROBE.read_text(),
    ]
    with subprocess.Popen(
        cmd,
        env=cluster.env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as proc:
        try:
            proc.stdin.write((key + "\n").encode())
            proc.stdin.flush()
            require(
                select.select([proc.stdout], [], [], 15)[0]
                and proc.stdout.readline().strip() == expected.encode(),
                "Sampler did not start",
            )
            result = action()
            # Collect a short tail and a final chat against the converged version.
            sleep(1)
            out, _ = proc.communicate(b"stop\n", timeout=15)
            require(proc.returncode == 0, "Sampler incomplete")
            rows = json.loads(out)
            return dict(**result, samples=rows, metrics=metrics(rows))
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=10)


def revision(dep):
    return int(dep["metadata"]["annotations"]["deployment.kubernetes.io/revision"])


def deadline(dep):
    return any(
        c["type"] == "Progressing"
        and c["status"] == "False"
        and c.get("reason") == "ProgressDeadlineExceeded"
        for c in dep["status"].get("conditions", [])
    )


def validate_strategy(patch):
    s = patch["spec"]
    require(
        set(s)
        == {
            "replicas",
            "minReadySeconds",
            "progressDeadlineSeconds",
            "revisionHistoryLimit",
            "strategy",
            "template",
        }
        and s["replicas"] == 2
        and s["minReadySeconds"] == 3
        and s["progressDeadlineSeconds"] == 20
        and s["revisionHistoryLimit"] == 4
        and s["strategy"]
        == dict(type="RollingUpdate", rollingUpdate=dict(maxSurge=1, maxUnavailable=0))
        and s["template"]
        == {
            "spec": {
                "containers": [
                    {
                        "name": "gateway",
                        "lifecycle": {
                            "preStop": {
                                "exec": {
                                    "command": ["python", "-c", "import time; time.sleep(4)"]
                                }
                            }
                        },
                    }
                ]
            }
        }
        and set(patch) == {"spec"},
        "Unexpected rollout policy",
    )


def routing(slices):
    return sorted(
        ep["targetRef"]["uid"]
        for item in slices["items"]
        for ep in item.get("endpoints", [])
        if ep["conditions"].get("ready") is True and not ep["conditions"].get("terminating")
    )


class Trial:
    def __init__(self, cluster, refs, ids):
        self.cluster = cluster
        self.k = cluster.k
        self.refs = refs
        self.ids = ids

    def deployment(self):
        return self.k("get", DEP, read=True)

    def pods(self):
        return [
            p
            for p in self.k("get", "pods", "-l", SELECT, read=True)["items"]
            if not p["metadata"].get("deletionTimestamp")
        ]

    def stable(self, version, failed=False):
        stop = monotonic() + 35
        while monotonic() < stop:
            dep = self.deployment()
            ds = dep["status"]
            pods = self.pods()
            ready = [
                p
                for p in pods
                if any(
                    c["type"] == "Ready" and c["status"] == "True"
                    for c in p["status"].get("conditions", [])
                )
            ]
            endpoints = routing(
                self.k(
                    "get",
                    "endpointslices",
                    "-l",
                    "kubernetes.io/service-name=gateway-native",
                    read=True,
                )
            )
            uids = sorted(p["metadata"]["uid"] for p in ready)
            if (
                ds.get("observedGeneration") == dep["metadata"]["generation"]
                and ds.get("availableReplicas") == 2
                and ds.get("readyReplicas") == 2
                and len(pods) == 2 + int(failed)
                and len(uids) == 2
                and endpoints == uids
            ):
                break
            sleep(0.5)
        else:
            raise Failure(6, "Native replicas or endpoints did not converge")
        require(
            dep["spec"]["replicas"] == 2
            and deadline(dep) == failed
            and dep["spec"]["template"]["spec"]["containers"][0]["image"]
            == self.refs["B" if failed else version],
            "Unexpected deployment state",
        )
        statuses = []
        for pod in ready:
            (container,) = pod["spec"]["containers"]
            (status,) = pod["status"]["containerStatuses"]
            require(
                container["image"] == self.refs[version] and status["ready"],
                "Image or readiness drift",
            )
            statuses.append(status)
        (runtime,) = {s["imageID"] for s in statuses}
        service = self.k("get", "service/gateway-native", read=True)
        require(
            service["spec"]["type"] == "ClusterIP"
            and service["spec"]["selector"] == dict(app="gateway", mode="native"),
            "Service drift",
        )
        return dict(
            version=version,
            revision=revision(dep),
            uids=uids,
            endpoints=endpoints,
            image=self.ids[version],
            runtime=runtime,
            service=service["metadata"]["uid"],
            restarts=sum(s["restartCount"] for s in statuses),
        )

    def wait(self):
        self.k("rollout", "status", DEP, "--timeout=75s")

    def prepare(self):
        patch = yaml.safe_load((LAB / "strategy.yaml").read_text())
        validate_strategy(patch)
        self.k("patch", DEP, "--type=strategic", "-p", json.dumps(patch))
        self.wait()
        return self.stable("A")

    def upgrade(self):
        self.k("set", "image", DEP, "gateway=" + self.refs["B"])
        self.wait()
        return dict(state=self.stable("B"))

    def undo(self, target):
        self.cluster.owner()
        require(0 < target < revision(self.deployment()), "Unsafe rollback revision")
        self.k("rollout", "undo", DEP, "--to-revision=" + str(target))
        self.wait()
        return dict(state=self.stable("A"), target=target)

    def bad_release(self):
        # Wrong readiness path, confined to one surge Pod in the disposable cluster.
        c = dict(
            name="gateway",
            image=self.refs["B"],
            readinessProbe={"httpGet": {"path": "/lab-not-ready"}},
        )
        patch = {"spec": {"template": {"spec": {"containers": [c]}}}}
        self.k("patch", DEP, "--type=strategic", "-p", json.dumps(patch))
        try:
            self.wait()
        except Failure as exc:
            require(exc.raw == 1 and deadline(self.deployment()), "Unexpected rollout failure")
        else:
            raise Failure(6, "Unready release was accepted")
        state = self.stable("A", failed=True)
        (extra,) = [p for p in self.pods() if p["metadata"]["uid"] not in state["uids"]]
        (c,) = extra["spec"]["containers"]
        (status,) = extra["status"]["containerStatuses"]
        require(
            c["image"] == self.refs["B"]
            and c["readinessProbe"]["httpGet"]["path"] == "/lab-not-ready"
            and not status["ready"]
            and "running" in status["state"]
            and status["restartCount"] == 0,
            "Failure is not the expected readiness case",
        )
        return dict(
            state=state,
            reason="ProgressDeadlineExceeded",
            unready=extra["metadata"]["uid"],
            unready_image=self.ids["B"],
        )

    def replace(self, previous):
        self.cluster.owner()
        first, second = self.pods()
        require(
            {p["metadata"]["uid"] for p in (first, second)} == set(previous["uids"]),
            "Unexpected replacement",
        )
        self.k("delete", "pod", first["metadata"]["name"], "--wait=false")
        return dict(deleted=first["metadata"]["uid"], state=self.stable("A"))

    def restore(self, version, target):
        started = False

        def rollback():
            nonlocal started
            started = True
            return self.undo(target)

        try:
            return measure(self.cluster, version, rollback)
        finally:
            # An unavailable sampler must not prevent the recovery operation.
            if not started:
                rollback()

    def execute(self):
        initial = self.prepare()
        steps = {}
        try:
            steps["upgrade"] = measure(self.cluster, "A", self.upgrade)
        finally:
            if revision(self.deployment()) > initial["revision"]:
                steps["undo"] = self.restore("B", initial["revision"])
        require("undo" in steps, "Missing revision rollback")
        baseline = steps["undo"]["state"]
        try:
            steps["failed"] = measure(self.cluster, "A", self.bad_release)
        finally:
            if revision(self.deployment()) > baseline["revision"]:
                steps["recover"] = self.restore("A", baseline["revision"])
        require("recover" in steps, "No automatic recovery")
        current = steps["recover"]["state"]
        steps["replace"] = measure(self.cluster, "A", lambda: self.replace(current))
        return dict(initial=initial, steps=steps)


def control(cluster):
    row = cluster.observe("hybrid")
    return {
        k: row[k] for k in ("uid", "service", "config", "runtime", "chat", "marker", "restarts")
    }


def run():
    require(not os.environ.get("CI"), "Local kind only")
    ctx, _ = environment.docker()
    env = local_env(ctx)
    lab.preflight(ctx, env)
    root = safe(ROOT)
    root.mkdir(parents=True, exist_ok=True)
    run_id = uuid4().hex
    cluster = DevCluster(root / run_id, ctx, env)
    source = release.identity()
    images = {}
    try:
        release.produce(ctx, source, run_id, images)
        cluster.create()
        try:
            cluster.apply("dev", dict(images=images, source=source))
            base = cluster.state["refs"]["native"]
            before = control(cluster)
            with candidate(cluster, base, run_id) as (ref, digest):
                ids = {"A": cluster.state["imports"]["native"], "B": digest}
                require(ids["A"] != digest, "Candidate identical to baseline")
                trial = Trial(cluster, {"A": base, "B": ref}, ids)
                observations = trial.execute()
            data = dict(
                schema=1,
                commit=source["source_commit"],
                tree=source["source_tree"],
                server=cluster.state["server"],
                cluster=cluster.name,
                imports=ids,
                control=dict(before=before, after=control(cluster)),
                **observations,
            )
        finally:
            cluster.remove()
    finally:
        release.remove(ctx, images)
    data["cleaned"] = True
    require(source == release.identity(), "Checkout changed during experiment")
    path = root / (run_id + ".json")
    atomic(path, data)
    summary = verify(data, source["source_commit"], source["source_tree"])
    return dict(
        receipt=path.name,
        cluster=data["cluster"],
        commit=data["commit"],
        summary=summary,
        cleaned=True,
    )
