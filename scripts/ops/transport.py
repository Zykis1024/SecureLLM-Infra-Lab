"""Local OCI distribution client: engine save -> registry -> digest fetch -> engine load."""

import gzip
import hashlib
import http.client
import io
import json
import re
import shutil
import tarfile
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from scripts.docker.images import encoded, sha

from .core import require
from .image_ci import IDENTITY, docker, inspect_image

MIB = 1024**2
BUDGET = 3 * 1024 * MIB
OCI = "application/vnd.oci.image."
MANIFEST = OCI + "manifest.v1+json"


def checksum(stream):
    return "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()


def put(port, method, path, body, media, status):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=180)
    try:
        size = len(body) if isinstance(body, bytes) else Path(body.name).stat().st_size
        conn.request(method, path, body, {"Content-Type": media, "Content-Length": str(size)})
        response = conn.getresponse()
        require(response.status == status, "Registry " + method + " " + str(response.status))
        return response.headers
    finally:
        conn.close()


def upload(port, repo, desc, file):
    prefix = "/v2/" + repo + "/blobs/uploads/"
    hdr = put(port, "POST", prefix, b"", "application/octet-stream", 202)
    loc = urlsplit(hdr["Location"])
    require(
        loc.path.startswith(prefix) and re.fullmatch("[a-fA-F0-9-]+", loc.path[len(prefix) :]),
        "Unexpected upload path",
    )
    path = loc.path + "?" + (loc.query + "&" if loc.query else "") + "digest=" + desc["digest"]
    with file.open("rb") as src:
        response = put(port, "PUT", path, src, "application/octet-stream", 201)
    require(response["Docker-Content-Digest"] == desc["digest"], "Blob receipt mismatch")


def file_info(p, media):
    with p.open("rb") as f:
        return dict(mediaType=OCI + media, size=p.stat().st_size, digest=checksum(f))


def member(t, name):
    obj = t.getmember(name)
    require(obj.isfile() and 0 < obj.size < BUDGET, "Archive member")
    return t.extractfile(obj)


@contextmanager
def frozen(image, platform):
    require(re.fullmatch(IDENTITY, image), "Expected local image ID")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        archive = root / "in.tar"
        docker("image", "save", "--output", str(archive), image, timeout=300)
        require(archive.stat().st_size <= BUDGET, "Image export budget")
        config = root / "config"
        with tarfile.open(archive) as t:
            rows = json.load(member(t, "manifest.json"))
            require(len(rows) == 1, "Expected one locally built image")
            row = rows[0]
            config.write_bytes(member(t, row["Config"]).read(2 * MIB))
            data = json.loads(config.read_bytes())
            require(data["os"] + "/" + data["architecture"] == platform, "Export platform")
            ids = data["rootfs"]["diff_ids"]
            require(ids == inspect_image(image)["RootFS.Layers"], "Source layers")
            inputs = {config: file_info(config, "config.v1+json")}
            layers = []
            for i, (path, expected) in enumerate(zip(row["Layers"], ids, strict=True)):
                f = root / str(i)
                src = member(t, path)
                if src.peek(2)[:2] == b"\x1f\x8b":
                    with f.open("wb") as dest:
                        shutil.copyfileobj(src, dest, MIB)
                else:
                    with (
                        f.open("wb") as dest,
                        gzip.GzipFile(
                            fileobj=dest, filename="", mode="wb", mtime=0, compresslevel=1
                        ) as gz,
                    ):
                        shutil.copyfileobj(src, gz, MIB)
                with gzip.open(f, "rb") as decoded:
                    require(checksum(decoded) == expected, "Export diff ID")
                inputs[f] = file_info(f, "layer.v1.tar+gzip")
                layers.append(inputs[f])
        archive.unlink()
        manifest = encoded(
            dict(schemaVersion=2, mediaType=MANIFEST, config=inputs[config], layers=layers)
        )
        require(sum(v["size"] for v in inputs.values()) < BUDGET, "Transfer budget")
        yield manifest, inputs


def fetch(port, path, desc, dest):
    require(
        0 < desc["size"] <= BUDGET and re.fullmatch(IDENTITY, desc["digest"]), "Blob limits"
    )
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=180)
    try:
        conn.request("GET", path + desc["digest"])
        response = conn.getresponse()
        require(
            response.status == 200
            and int(response.getheader("Content-Length")) == desc["size"],
            "Blob size or status",
        )
        with dest.open("xb") as file:
            shutil.copyfileobj(response, file, MIB)
        with dest.open("rb") as file:
            require(
                dest.stat().st_size == desc["size"] and checksum(file) == desc["digest"],
                "Blob mismatch",
            )
    finally:
        conn.close()


def load(port, repo, manifest, alias):
    """Only accept a previously frozen manifest. Never extract incoming tar paths."""
    data = json.loads(manifest)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        path = root / "consumer.tar"
        with tarfile.open(path, "w") as t:
            layers = []
            for i, desc in enumerate([data["config"], *data["layers"]]):
                f = root / "blob"
                fetch(port, "/v2/" + repo + "/blobs/", desc, f)
                if i == 0:
                    config = desc["digest"][7:] + ".json"
                    ids = json.loads(f.read_bytes())["rootfs"]["diff_ids"]
                    t.add(f, arcname=config)
                else:
                    name = f"{i}/layer.tar"
                    layers.append(name)
                    layer = root / "layer"
                    with gzip.open(f, "rb") as source, layer.open("wb") as dest:
                        shutil.copyfileobj(source, dest, MIB)
                    with layer.open("rb") as src:
                        require(checksum(src) == ids[i - 1], "Downloaded diff ID")
                    t.add(layer, arcname=name)
                    layer.unlink()
                f.unlink()
            raw = encoded([dict(Config=config, RepoTags=[alias], Layers=layers)])
            obj = tarfile.TarInfo("manifest.json")
            obj.size = len(raw)
            t.addfile(obj, io.BytesIO(raw))
        docker("image", "load", "--input", str(path), timeout=300)
        info = inspect_image(alias)
        require(info["RootFS.Layers"] == ids, "Consumer layer mismatch")
        # Different engines can use the manifest or the config as the image ID.
        if info["Id"] != data["config"]["digest"]:
            path.unlink()
            docker("image", "save", "--output", str(path), alias, timeout=300)
            with tarfile.open(path) as t:
                (row,) = json.load(member(t, "manifest.json"))
                require(
                    "sha256:" + sha(member(t, row["Config"]).read())
                    == data["config"]["digest"],
                    "Loaded config changed",
                )
        return info["Id"]
