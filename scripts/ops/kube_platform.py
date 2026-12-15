"""One isolated kind lifecycle for metrics, admission, routing, releases and recovery."""

import json
import os
from pathlib import Path
from time import monotonic
from uuid import uuid4

from . import autoscale, environment, platform_network, release, reliability
from . import cluster_addons as addons
from . import kind_lab as lab
from .core import atomic, require, safe
from .workload_config import MODES, NS, render, settings
from .workloads import DevCluster, check_transition, local_env

CHART = Path("deploy/helm/securellm")
ROOT = Path("artifacts/phase-5.7")


def chart(c, op, *args):
    env = {k: v for k, v in c.env.items() if not k.startswith("HELM_")}
    for key in ("CACHE_HOME", "CONFIG_HOME", "DATA_HOME"):
        env["HELM_" + key] = str((c.root.parent / ("helm-" + key.lower())).absolute())
    env["HELM_NO_PLUGINS"] = "1"
    options = [
        "--kubeconfig",
        str(c.config),
        "--kube-context",
        "kind-" + c.name,
        "--namespace",
        NS,
    ]
    return lab.call([str(addons.HELM), op, *args, *options], env, "Helm " + op, 240)


def wait(c, profile):
    refs = {}
    for mode in MODES:
        name = "deployment/gateway-" + mode
        c.k("rollout", "status", name, "--timeout=150s")
        obj = c.k("get", name, read=True)
        container = obj["spec"]["template"]["spec"]["containers"][0]
        config = container["envFrom"][0]["configMapRef"]["name"]
        actual = c.k("get", "configmap/" + config, read=True)
        require(
            actual["data"] == settings(mode, profile) and actual["immutable"],
            "Helm configuration",
        )
        refs[mode] = config
    c.state.update(profile=profile, configs=refs)
    return c.smoke()


def deploy(c, images):
    package = c.root / "securellm-0.1.0.tgz"
    try:
        return deploy_chart(c, images, package)
    finally:
        package.unlink(missing_ok=True)


def deploy_chart(c, images, package):
    c.owner()
    c.state["refs"] = {m: images[m]["versioned_reference"] for m in MODES}
    imports = c.import_images(dict(images=images))
    docs, _ = render("dev", c.env, images)
    (client,) = [d for d in docs["items"] if d["metadata"]["name"] == "client"]
    addons.create(c, [client])
    c.k("rollout", "status", "deployment/client", "--timeout=120s")
    chart(c, "lint", "--strict", str(CHART))
    chart(c, "package", str(CHART), "--destination", str(c.root))
    refs = []
    for mode in MODES:
        refs += ["--set-string", f"gateways.{mode}.image=" + c.state["refs"][mode]]

    def apply(op, overlay=None):
        opts = ["-f", str(CHART / overlay)] if overlay else []
        chart(c, op, "sl", str(package), *refs, *opts, "--wait=legacy", "--timeout=180s")

    def rollback():
        chart(c, "rollback", "sl", "1", "--wait=legacy", "--timeout=180s")
        return wait(c, "dev")

    apply("install")
    initial = wait(c, "dev")
    routes = platform_network.routes(c)
    visitor = platform_network.isolation(c, client)
    apply("upgrade", "values-tuned.yaml")
    tuned = wait(c, "tuned")
    check_transition(initial, tuned, True)
    restored = rollback()
    check_transition(tuned, restored, True)
    apply("upgrade", "values-scale.yaml")
    scale = autoscale.exercise(c)
    atomic(c.root.parent / (c.root.name + "-scale.json"), scale)
    final = rollback()
    require(not c.k("get", "hpa", read=True)["items"], "HPA still present")
    after = platform_network.routes(c)
    history = [int(r["revision"]) for r in json.loads(chart(c, "history", "sl", "-o", "json"))]
    require(history == [1, 2, 3, 4, 5], "Release history")
    return dict(
        initial=initial,
        tuned=tuned,
        restored=restored,
        final=final,
        imports=imports,
        history=history,
        routes=routes,
        visitor=visitor,
        after=after,
        scale=scale,
    )


def remove_chart(c):
    c.owner()
    chart(c, "uninstall", "sl", "--wait=legacy", "--timeout=120s")
    for kind in ("deployments", "services", "ingress", "networkpolicy", "configmaps", "hpa"):
        names = {d["metadata"]["name"] for d in c.k("get", kind, read=True)["items"]}
        require(
            not any(n.startswith(("gateway", "settings-")) for n in names), "Chart remnants"
        )
    require(not json.loads(chart(c, "list", "-o", "json")), "Release remains")
    return True


def exercise(c, images, source):
    admission = platform_network.budget(c)
    addons.install(c)
    result = deploy(c, images)
    initial = result["initial"]
    base = c.state["refs"]["native"]
    before = reliability.control(c)
    with reliability.candidate(c, base, c.root.name) as (ref, digest):
        ids = {"A": result["imports"]["native"], "B": digest}
        trial = reliability.Trial(c, {"A": base, "B": ref}, ids)
        rollout = trial.execute()
    after = reliability.control(c)
    require(before == after and initial["hybrid"]["uid"] == after["uid"], "Hybrid drift")
    removed = remove_chart(c)
    return dict(
        **result,
        admission=admission,
        removed=removed,
        rollout=dict(
            schema=1,
            commit=source["source_commit"],
            tree=source["source_tree"],
            server=c.state["server"],
            imports=ids,
            cluster=c.name,
            control=dict(before=before, after=after),
            **rollout,
        ),
    )


def run(op):
    require(not os.environ.get("CI"), "Local lab only")
    ctx, _ = environment.docker()
    env = local_env(ctx)
    lab.preflight(ctx, env)
    tools = addons.prepare(ctx, env, op == "kube-platform-prepare")
    if op == "kube-platform-prepare":
        return tools
    require(op == "kube-platform-verify", "Invalid operation")
    start = monotonic()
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
            observed = exercise(cluster, images, source)
        finally:
            cluster.remove()
    finally:
        release.remove(ctx, images)
    observed["rollout"]["cleaned"] = True
    data = dict(
        schema=1,
        commit=source["source_commit"],
        tree=source["source_tree"],
        cluster=cluster.name,
        tools=tools,
        cleaned=True,
        ms=round((monotonic() - start) * 1000),
        **observed,
    )
    path = root / (run_id + ".json")
    atomic(path, data)
    require(release.identity() == source, "Source changed")
    from .platform_record import verify

    result = verify(data, data["commit"], data["tree"])
    return dict(receipt=path.name, summary=result, cluster=cluster.name, cleaned=True)
