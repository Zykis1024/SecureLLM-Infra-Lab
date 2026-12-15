"""Pinned ARM64 tools and add-ons scoped to a disposable kind cluster."""

import base64
import hashlib
import json
import re
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from . import kind_lab as lab
from .core import require, safe

CACHE = Path("artifacts/phase-5.4")
HELM = CACHE / "helm"
MANIFEST = CACHE / "components.yaml"
HELM_SHA = "d8bc86d729fd64376d03108d6af581beae2b77d579fa5d849b3043ac5f149405"
TAR_SHA = "f9159afca8952e25e7fd4f9b74b07cb402b11a6c38c5366f930cfd2ef27f5462"
METRICS_SHA = "3c7f57cdbee0f57fb0259a150e8f6d6cb4f29d72d1aa5dce8803151dd6d4c2a1"
IMAGES = {
    "metrics": (
        "registry.k8s.io/metrics-server/metrics-server@sha256:4d400733c584c16d8208f565572e33114f3b8149bb6eb36d4712406be6065944",
        "sha256:9edf12f63afce0e3096abea21c17d02c8121c8af1cd08d52f97f927898b8d418",
    ),
    "router": (
        "docker.io/library/traefik@sha256:d7cc61a685c485ff47423c43c4408e9f21ff50225ab86e42e96190074d80541b",
        "sha256:917d1025cc244a06c5f69bc6b8bee4540a64465c0e2d6f3c9f14c982b182bfb7",
    ),
}


def check(path, digest):
    require(
        safe(path).is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest,
        "Missing or unexpected dependency: " + path.name,
    )


def prepare(ctx, env, fetch=False):
    safe(CACHE).mkdir(parents=True, exist_ok=True)
    if fetch:
        with TemporaryDirectory(dir=CACHE) as tmp:
            t = Path(tmp)
            if not safe(HELM).exists():
                tar = t / "helm.tgz"
                lab.call(
                    [
                        "curl",
                        "-fsSL",
                        "--retry",
                        "3",
                        "--max-time",
                        "160",
                        "https://get.helm.sh/helm-v4.3.3-darwin-arm64.tar.gz",
                        "-o",
                        str(tar),
                    ],
                    env,
                    "Helm download",
                    680,
                )
                check(tar, TAR_SHA)
                with tarfile.open(tar) as f:
                    (t / "helm").write_bytes(f.extractfile("darwin-arm64/helm").read())
                check(t / "helm", HELM_SHA)
                (t / "helm").chmod(0o700)
                (t / "helm").rename(HELM)
            if not safe(MANIFEST).exists():
                lab.call(
                    [
                        "gh",
                        "release",
                        "download",
                        "v0.9.1",
                        "--repo",
                        "kubernetes-sigs/metrics-server",
                        "--pattern",
                        "components.yaml",
                        "--dir",
                        tmp,
                    ],
                    env,
                    "Metrics Server download",
                    120,
                )
                check(t / MANIFEST.name, METRICS_SHA)
                (t / MANIFEST.name).rename(MANIFEST)
    check(HELM, HELM_SHA)
    check(MANIFEST, METRICS_SHA)
    docker = ["docker", "--context", ctx]
    for ref, _ in IMAGES.values():
        if fetch and not lab.call([*docker, "image", "ls", "-q", ref], env, "dependency cache"):
            lab.call(
                [*docker, "pull", "--platform", "linux/arm64", ref],
                env,
                "pull " + ref.split("@")[0],
                720,
            )
        info = lab.call(
            [*docker, "image", "inspect", "--format", "{{.Os}}/{{.Architecture}} {{.Id}}", ref],
            env,
            "run make kube-platform-prepare",
        )
        require(info == "linux/arm64 " + ref.split("@")[1], "Add-on platform or digest drift")
    return dict(helm="v4.3.3", metrics="v0.9.1", router="v3.8.2")


def imported(c, role):
    ref, digest = IMAGES[role]
    tag = f"securellm-{role}:" + c.name
    require(not c.docker("image", "ls", "-q", tag), "Tag exists")
    c.docker("tag", ref, tag)
    try:
        c.kind("load", "docker-image", tag)
        status = json.loads(c.docker("exec", c.node, "crictl", "inspecti", tag))["status"]
        lab.check_import(digest, status)
        return tag
    finally:
        require(
            c.docker("image", "inspect", "--format", "{{.Id}}", tag) == ref.split("@")[1],
            "Tag drift",
        )
        c.docker("image", "rm", tag)


def serving_ca(c):
    with TemporaryDirectory(dir=c.root) as tmp:
        t = Path(tmp)
        name = "metrics-server.kube-system.svc"
        conf = t / "openssl.cnf"
        conf.write_text(
            f"[req]\ndistinguished_name=dn\nx509_extensions=ext\nprompt=no\n"
            f"[dn]\nCN={name}\n[ext]\nsubjectAltName=DNS:{name}\nbasicConstraints=CA:TRUE\n"
        )
        cert = t / "endpoint.crt"
        key = t / "endpoint.key"
        lab.call(
            [
                "openssl",
                "req",
                "-new",
                "-x509",
                "-nodes",
                "-newkey",
                "rsa:2048",
                "-days",
                "1",
                "-config",
                str(conf),
                "-keyout",
                str(key),
                "-out",
                str(cert),
            ],
            c.env,
            "local serving certificate",
        )
        c.k(
            "create",
            "secret",
            "tls",
            "sl-metrics-tls",
            "--cert",
            str(cert),
            "--key",
            str(key),
            ns="kube-system",
        )
        return base64.b64encode(cert.read_bytes()).decode()


def metrics(c):
    check(MANIFEST, METRICS_SHA)
    docs = list(yaml.safe_load_all(MANIFEST.read_text()))
    node = c.k("get", "node", c.node, read=True)
    (ip,) = [a["address"] for a in node["status"]["addresses"] if a["type"] == "InternalIP"]
    public = c.docker("exec", c.node, "cat", "/var/lib/kubelet/pki/kubelet.crt")
    require(
        re.fullmatch(
            r"(?:-----BEGIN CERTIFICATE-----[a-zA-Z0-9/+=\s]+-----END CERTIFICATE-----\s*)+",
            public,
        ),
        "Unexpected kubelet certificate format",
    )
    cm = dict(
        apiVersion="v1",
        kind="ConfigMap",
        metadata=dict(name="sl-kubelet-ca", namespace="kube-system"),
        data={"ca.crt": public + "\n"},
    )
    (deployment,) = [d for d in docs if d["kind"] == "Deployment"]
    spec = deployment["spec"]["template"]["spec"]
    (con,) = spec["containers"]
    con["image"] = imported(c, "metrics")
    con["imagePullPolicy"] = "Never"
    con["args"] = [
        v for v in con["args"] if not v.startswith("--kubelet-preferred-address-types=")
    ] + [
        "--kubelet-preferred-address-types=Hostname",
        "--kubelet-certificate-authority=/node/ca.crt",
        "--tls-cert-file=/serving/tls.crt",
        "--tls-private-key-file=/serving/tls.key",
    ]
    spec["hostAliases"] = [dict(ip=ip, hostnames=[c.node])]
    spec["volumes"] += [
        dict(name="ca", configMap=dict(name="sl-kubelet-ca")),
        dict(name="tls", secret=dict(secretName="sl-metrics-tls")),
    ]
    con["volumeMounts"] += [
        dict(name="ca", mountPath="/node", readOnly=True),
        dict(name="tls", mountPath="/serving", readOnly=True),
    ]
    (api,) = [d["spec"] for d in docs if d["kind"] == "APIService"]
    api.pop("insecureSkipTLSVerify")
    api["caBundle"] = serving_ca(c)
    create(c, [cm, *docs], "kube-system")


def create(c, docs, ns="sl-dev"):
    # Mixed-scope upstream objects are pre-pinned by checksum.
    c.k(
        "create",
        "-f",
        "-",
        ns=ns,
        data=json.dumps(dict(apiVersion="v1", kind="List", items=docs)),
    )


def install(c):
    c.owner()
    metrics(c)
    docs = list(yaml.safe_load_all(Path("deploy/kubernetes/network/router.yaml").read_text()))
    spec = docs[-1]["spec"]["template"]["spec"]
    spec["containers"][0]["image"] = imported(c, "router")
    create(c, docs)
    c.k("rollout", "status", "deployment/sl-router", "--timeout=90s")
    c.k("rollout", "status", "deployment/metrics-server", "--timeout=100s", ns="kube-system")
    c.k(
        "wait",
        "--for=condition=Available",
        "apiservice/v1beta1.metrics.k8s.io",
        "--timeout=75s",
    )
    c.k("get", "--raw=/apis/metrics.k8s.io/v1beta1/nodes")
