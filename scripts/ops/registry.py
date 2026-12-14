"""Round-trip through an owned loopback registry. No configurable remote destination."""

import http.client
import json
import re
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from scripts.docker.images import TARGETS, sha

from .core import require
from .image_ci import IDENTITY, docker, inspect_image, tag_id

DISTRIBUTION = (
    "docker.io/library/registry@sha256:"
    "478f5cb50b0be69cec368703677c25cfc92f69b47dc35ad0d79f797f461f00d2"
)
MEDIA = (
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
)
INDEX = (
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
)


def descriptor(row):
    require(
        type(row["size"]) is int
        and row["size"] > 0
        and re.fullmatch(IDENTITY, row["digest"])
        and not row.get("urls"),
        "Bad descriptor",
    )
    return row["digest"]


def platform_child(index, platform):
    require(index["mediaType"] in INDEX and index["schemaVersion"] == 2, "Invalid index")
    entries = [
        d
        for d in index["manifests"]
        if d.get("platform", {}).get("os") + "/" + d["platform"]["architecture"] == platform
        and d["platform"].get("variant", "")
        in (("", "v8") if platform == "linux/arm64" else ("",))
    ]
    require(len(entries) == 1, "Missing or ambiguous platform")
    descriptor(entries[0])
    return entries[0]


class Registry:
    def __init__(self, ctx):
        self.ctx = ctx
        self.name = "sl46-" + uuid4().hex
        self.local = {}
        self.cid = None

    def owner(self):
        require(
            self.cid
            and docker(
                "inspect",
                "--format",
                '{{.Id}} {{index .Config.Labels "lab.securellm.delivery"}}',
                self.name,
            )
            == self.cid + " " + self.name,
            "Registry ownership changed",
        )
        require(docker("port", self.cid, "5000/tcp") == self.addr, "Registry binding changed")

    def read(self, path, missing=False):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=12)
        try:
            conn.request("GET", "/v2/" + path, headers={"Accept": ", ".join(MEDIA + INDEX)})
            r = conn.getresponse()
            if missing and r.status == 404:
                return None
            require(r.status == 200, "Registry read failed")
            data = r.read(2**20 + 1)
            require(len(data) <= 2**20, "Oversized registry response")
            digest = "sha256:" + sha(data)
            require(
                r.getheader("Docker-Content-Digest", digest) == digest,
                "Registry digest mismatch",
            )
            return data, digest
        finally:
            conn.close()

    def resolve(self, repo, ref, image, platform):
        data, top = self.read(repo + "/manifests/" + ref)
        obj = json.loads(data)
        media = obj["mediaType"]
        manifest = top
        if media in INDEX:
            item = platform_child(obj, platform)
            data, manifest = self.read(repo + "/manifests/" + item["digest"])
            require(manifest == item["digest"] and len(data) == item["size"], "Index mismatch")
            obj = json.loads(data)
        require(obj["schemaVersion"] == 2 and obj["mediaType"] in MEDIA, "Not an image")
        config = descriptor(obj["config"])
        require(config == image, "Unverified image")
        data, digest = self.read(repo + "/blobs/" + config)
        require(config == digest and len(data) == obj["config"]["size"], "Config mismatch")
        cfg = json.loads(data)
        require(cfg["os"] + "/" + cfg["architecture"] == platform, "Image platform")
        layers = [descriptor(x) for x in obj["layers"]]
        require(layers and len(layers) == len(cfg["rootfs"]["diff_ids"]), "Layer set")
        return dict(
            top=top,
            media=media,
            manifest=manifest,
            config=config,
            layers=layers,
            sizes=[obj["config"]["size"], *[x["size"] for x in obj["layers"]]],
            blob_bytes=sum(x["size"] for x in obj["layers"]),
        )

    def deliver(self, slot, target, image, platform, expected):
        from . import transport as o

        require(
            slot in ("a", "b") and target in TARGETS and re.fullmatch(IDENTITY, image), "Target"
        )
        repo = f"{self.name}/{target}"
        self.owner()
        with o.frozen(image, platform) as (manifest, blobs):
            top = "sha256:" + sha(manifest)
            require(top == expected, "Frozen candidate changed")
            cfg = json.loads(manifest)["config"]["digest"]
            existing = self.read(repo + "/manifests/" + slot, missing=True)
            if existing is None:
                for f, desc in blobs.items():
                    o.upload(self.port, repo, desc, f)
                self.owner()
                require(
                    o.put(
                        self.port,
                        "PUT",
                        "/v2/" + repo + "/manifests/" + slot,
                        manifest,
                        o.MANIFEST,
                        201,
                    )["Docker-Content-Digest"]
                    == top,
                    "Manifest receipt",
                )
            else:
                require(existing[1] == top, "Tag collision")
        result = self.resolve(repo, slot, cfg, platform)
        require(
            result["top"] == top and self.read(repo + "/manifests/" + top)[0] == manifest,
            "Immutable manifest mismatch",
        )
        alias = "securellm-ci:download-" + uuid4().hex
        require(not tag_id(alias), "Alias exists")
        try:
            loaded = o.load(self.port, repo, manifest, alias)
        except BaseException:
            if tag_id(alias):
                before = inspect_image(image)
                after = inspect_image(alias)
                if all(before[k] == after[k] for k in ("RootFS.Layers", "Config.Labels")):
                    self.local[alias] = after["Id"]
            raise
        self.local[alias] = loaded
        result.update(source_id=image, consumer=loaded)
        return result, alias, existing is not None

    def remove(self, ref):
        require(inspect_image(ref)["Id"] == self.local[ref], "Changed local reference")
        docker("image", "rm", ref, timeout=90)
        del self.local[ref]

    @contextmanager
    def serving(self):
        with TemporaryDirectory() as root:
            cid = Path(root).resolve() / "cid"
            try:
                # A first pull emits progress to stderr. Never parse the merged CLI stream.
                docker(
                    "run",
                    "--cidfile",
                    str(cid),
                    "-d",
                    "--name",
                    self.name,
                    "--label",
                    "lab.securellm.delivery=" + self.name,
                    "--publish",
                    "127.0.0.1::5000",
                    "--memory",
                    "768m",
                    "--pids-limit",
                    "128",
                    "--security-opt",
                    "no-new-privileges",
                    "--cap-drop",
                    "ALL",
                    "--env",
                    "REGISTRY_HTTP_ADDR=0.0.0.0:5000",
                    DISTRIBUTION,
                    timeout=180,
                )
                value = cid.read_text().strip()
                require(re.fullmatch("[a-f0-9]{64}", value), "Registry identity")
                self.cid = value
                self.addr = docker("port", self.cid, "5000/tcp")
                require(re.fullmatch(r"127\.0\.0\.1:[1-9]\d{0,4}", self.addr), "Not loopback")
                self.port = int(self.addr.split(":")[1])
                self.owner()
                for i in range(30):
                    try:
                        self.read("")
                        break
                    except OSError:
                        if i == 29:
                            raise
                        time.sleep(0.25)
                yield self
            finally:
                try:
                    for ref in list(self.local):
                        self.remove(ref)
                finally:
                    found = docker(
                        "ps",
                        "-aq",
                        "--no-trunc",
                        "--filter",
                        "label=lab.securellm.delivery=" + self.name,
                    )
                    if found:
                        require(
                            found == self.cid
                            or (not self.cid and re.fullmatch("[a-f0-9]{64}", found)),
                            "Registry identity changed",
                        )
                        docker("rm", "-fv", found, timeout=90)
                    require(
                        not docker(
                            "ps", "-aq", "--filter", "label=lab.securellm.delivery=" + self.name
                        ),
                        "Registry retained",
                    )
