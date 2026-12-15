"""Render only the reviewed Kustomize resources, then bind current gateway images."""

import hashlib
import json
import re
from pathlib import Path

import yaml

from .core import require
from .kind_lab import call

NS = "sl-dev"
MODES = ("native", "hybrid")
PROFILES = ("dev", "tuned")
ROOT = Path("deploy/kubernetes/overlays")
MODE = "SECURELLM_GUARDRAILS_MODE"
LIMIT = "SECURELLM_RATE_LIMIT_REQUESTS"
WINDOW = "SECURELLM_RATE_LIMIT_WINDOW_SECONDS"
REGISTRY = "SECURELLM_API_KEY_DIGESTS"


def settings(mode, profile):
    require(mode in MODES and profile in PROFILES, "Unknown profile")
    return {
        MODE: mode,
        LIMIT: "30" if (mode, profile) == ("native", "tuned") else "60",
        WINDOW: "60",
    }


def pod_policy(spec, mode):
    client = mode == "client"
    require(
        spec["automountServiceAccountToken"] is False
        and not any(
            spec.get(k) for k in ("hostNetwork", "hostPID", "hostIPC", "initContainers")
        ),
        "Pod isolation",
    )
    security = spec["securityContext"]
    require(
        security["runAsNonRoot"] is True
        and security["runAsUser"] == 65532
        and security["runAsGroup"] == 65532
        and security["seccompProfile"]["type"] == "RuntimeDefault",
        "Pod identity",
    )
    (c,) = spec["containers"]
    s = c["securityContext"]
    require(
        s["readOnlyRootFilesystem"] is True
        and s["allowPrivilegeEscalation"] is False
        and s["capabilities"] == {"drop": ["ALL"]}
        and not s.get("privileged"),
        "Container isolation",
    )
    image = "native" if client else mode
    require(
        c["imagePullPolicy"] == "Never"
        and c["image"] == f"local.invalid/{image}:unbound"
        and not any(p.get("hostPort") for p in c.get("ports", [])),
        "Local images only",
    )
    require(
        all(set(c["resources"][key]) == {"cpu", "memory"} for key in ("requests", "limits")),
        "Resources",
    )
    if client:
        require(
            not any(c.get(k) for k in ("env", "envFrom", "volumeMounts"))
            and not spec.get("volumes"),
            "Client isolation",
        )
    else:
        require(
            spec["volumes"]
            == [dict(name="scratch", emptyDir=dict(medium="Memory", sizeLimit="64Mi"))]
            and c["volumeMounts"] == [dict(name="scratch", mountPath="/tmp")],
            "Scratch volume",
        )
        for key in ("startupProbe", "readinessProbe", "livenessProbe"):
            require(c[key]["httpGet"] == dict(path="/health", port="http"), "Probe")
        require(
            c["env"]
            == [
                dict(
                    name=REGISTRY,
                    valueFrom=dict(
                        secretKeyRef=dict(name="lab-access-" + mode, key="registry")
                    ),
                )
            ],
            "Mode registry",
        )
    return c


def validate(docs, profile):
    objects = {(d["kind"], d["metadata"]["name"]): d for d in docs}
    require(
        len(objects) == len(docs) == 7 and all(d["metadata"]["namespace"] == NS for d in docs),
        "Expected seven distinct namespaced resources",
    )
    configs = {}
    for mode in (*MODES, "client"):
        name = "client" if mode == "client" else "gateway-" + mode
        item = objects["Deployment", name]["spec"]
        template = item["template"]
        labels = {"app": "client"} if mode == "client" else dict(app="gateway", mode=mode)
        require(
            item["replicas"] == 1
            and item["selector"]["matchLabels"] == labels
            and template["metadata"]["labels"] == labels,
            "Selector mismatch",
        )
        c = pod_policy(template["spec"], mode)
        if mode == "client":
            continue
        svc = objects["Service", name]["spec"]
        require(
            svc["selector"] == labels
            and svc["type"] == "ClusterIP"
            and not svc.get("externalIPs")
            and svc["ports"] == [dict(name="http", port=8000, targetPort="http")],
            "Service isolation",
        )
        (ref,) = c["envFrom"]
        cm = ref["configMapRef"]["name"]
        require(re.fullmatch(f"settings-{mode}-[a-z0-9]{{10}}", cm), "ConfigMap revision")
        obj = objects["ConfigMap", cm]
        require(
            obj["immutable"] is True and obj["data"] == settings(mode, profile),
            "Configuration drift",
        )
        configs[mode] = cm
    return configs


def render(profile, env, images=None):
    require(profile in PROFILES, "Unknown overlay")
    raw = call(["kubectl", "kustomize", str(ROOT / profile)], env, "render " + profile)
    docs = list(yaml.safe_load_all(raw))
    configs = validate(docs, profile)
    if images is not None:
        for obj in docs:
            if obj["kind"] == "Deployment":
                c = obj["spec"]["template"]["spec"]["containers"][0]
                mode = c["image"].split("/")[1].split(":")[0]
                c["image"] = images[mode]["versioned_reference"]
    return dict(apiVersion="v1", kind="List", items=docs), configs


def registry(mode, key):
    require(mode in MODES and re.fullmatch("[a-zA-Z0-9_-]{43}", key), "Synthetic key format")
    return dict(
        apiVersion="v1",
        kind="Secret",
        metadata=dict(name="lab-access-" + mode, namespace=NS),
        immutable=True,
        stringData=dict(
            registry=json.dumps({"dev-" + mode: hashlib.sha256(key.encode()).hexdigest()})
        ),
    )
