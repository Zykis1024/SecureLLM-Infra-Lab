"""Build selected files from a clean commit, using temporary local tags."""

import hashlib
import json
import os
import re
import subprocess
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

SOURCE = "https://github.com/Zykis1024/SecureLLM-Infra-Lab"
OWNER = "org.opencontainers.image.source"
REV = "org.opencontainers.image.revision"
VARIANT = "lab.securellm.variant"
DIGEST = "lab.securellm.inputs"
TARGETS = ("native", "hybrid", "evaluation")
# Compare single-platform images. CI records the build evidence separately.
LOCAL_EXPORT = ("--output=type=docker,rewrite-timestamp=true", "--provenance=false")
INPUTS = ("Dockerfile", ".dockerignore", "uv.lock", "pyproject.toml")
CONFIG = ("config/security.yaml", "config/nemo/markers.yaml")
DATA = ("datasets/security/v1/cases.jsonl", "datasets/security/v1/manifest.json")


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def git(*args):
    return subprocess.check_output(["git", *args], text=True, timeout=20).strip()


def tag(target, revision=None):
    require(target in TARGETS, "target")
    if revision is not None:
        require(re.fullmatch("[0-9a-f]{40}", revision) and int(revision, 16), "revision")
    if target == "evaluation":
        return "securellm-evaluation:" + (revision[:12] if revision else "latest")
    return "securellm-gateway:" + target + ("-" + revision[:12] if revision else "")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def inputs(target="native"):
    require(target in TARGETS, "target")
    files = [Path(s) for s in INPUTS + CONFIG] + sorted(Path("app").rglob("*.py"))
    if target == "evaluation":
        files.extend(Path(s) for s in DATA)
        files.extend(sorted(Path("evaluation").glob("*.py")))
        require(Path("evaluation/__main__.py") in files, "evaluation entry")
    require(Path("app/main.py") in files, "app entry")
    require(
        all(f.is_file() and not f.is_symlink() and f.resolve() == f.absolute() for f in files),
        "build inputs missing or indirect",
    )
    return {str(f): sha(f.read_bytes()) for f in files}


class Build:
    def __init__(self, lab):
        self.lab = lab
        self.target = lab.target
        self.files = inputs(self.target)
        require(not git("status", "--porcelain"), "clean checkout required")
        self.rev = git("rev-parse", "HEAD")
        self.version = tag(self.target, self.rev)
        self.epoch = git("show", "-s", "--format=%ct", self.rev)
        require(self.epoch.isdecimal(), "commit time")
        self.digest = sha(encoded(self.files))
        self.extra = {}
        if self.target == "evaluation":
            self.extra["build-source.json"] = encoded(
                dict(
                    schema=1,
                    revision=self.rev,
                    clean=True,
                    inputs_sha256=self.digest,
                    lock_sha256=self.files["uv.lock"],
                )
            )
        self.alias = tag(self.target)

    def stage(self, root):
        for name, checksum in self.files.items():
            # Read commit bytes directly, rejecting ignored/untracked or dirty inputs.
            data = subprocess.check_output(
                ["git", "show", f"{self.rev}:{name}"], timeout=15, stderr=subprocess.DEVNULL
            )
            require(sha(data) == checksum, "source drift")
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        for name, data in self.extra.items():
            (root / name).write_bytes(data)

        self.normalize_stage(root)

    def normalize_stage(self, root):
        # All build inputs are regular data files read from Git or generated above.
        epoch = int(self.epoch)
        for item in root.rglob("*"):
            require(not item.is_symlink(), "Indirect build input")
            item.chmod(0o755 if item.is_dir() else 0o644)
            os.utime(item, (epoch, epoch))
        os.utime(root, (epoch, epoch))

    def verify_source(self):
        require(
            self.rev == git("rev-parse", "HEAD")
            and not git("status", "--porcelain")
            and self.files == inputs(self.target),
            "source changed during run",
        )

    @contextmanager
    def temporary(self):
        ref = self.alias.split(":")[0] + ":trial-" + uuid4().hex
        lab = self.lab
        require(not lab.docker("image", "ls", "-q", ref), "temporary tag conflict")
        try:
            yield ref
        finally:
            failed = sys.exc_info()[0] is not None
            try:
                if lab.docker("image", "ls", "-q", ref):
                    lab.protect(ref, self.rev)
                    lab.docker("image", "rm", ref)
                    require(not lab.docker("image", "ls", "-q", ref), "trial tag cleanup")
            except BaseException:
                print("Check trial tag cleanup", ref, file=sys.stderr)
                if not failed:
                    raise

    def make(self, root, ref, scenario, *options, variant=None):
        inventory = dict(self.files)
        if variant:
            inventory["app/main.py"] = sha((root / "app/main.py").read_bytes())
        labels = {
            OWNER: SOURCE,
            REV: self.rev,
            VARIANT: self.target,
            DIGEST: sha(encoded(inventory)),
            "lab.securellm.phase": "3.3",
            "org.opencontainers.image.title": self.target,
            "org.opencontainers.image.description": "SecureLLM local ARM64 " + self.target,
            "org.opencontainers.image.version": self.rev[:12],
        }
        if variant:
            labels["lab.securellm.experiment"] = variant
            labels.pop(REV)
            labels["lab.securellm.parent"] = self.rev
        args = [s for key, value in labels.items() for s in ("--label", f"{key}={value}")]
        t0 = monotonic()
        output = self.lab.docker(
            "buildx",
            "build",
            "--builder",
            self.lab.ctx,
            "--platform",
            "linux/arm64",
            "--target",
            self.target,
            *LOCAL_EXPORT,
            "--progress=plain",
            "--build-arg",
            f"SOURCE_DATE_EPOCH={self.epoch}",
            *args,
            *options,
            "-t",
            ref,
            str(root),
            timeout=900,
            both=True,
        )
        ms = round((monotonic() - t0) * 1000, 3)
        info = json.loads(self.lab.docker("image", "inspect", ref))[0]
        require(all(info["Config"]["Labels"].get(k) == v for k, v in labels.items()), "labels")
        cached = set(re.findall(r"^#(\d+) CACHED", output, re.M))
        sync = set(re.findall(r"^#(\d+) \[.*?\] RUN .*uv sync", output, re.M))
        row = dict(
            run_id=self.lab.run_id,
            target=self.target,
            scenario=scenario,
            source_commit=self.rev,
            modified_input=bool(variant),
            input_sha256=labels[DIGEST],
            duration_ms=ms,
            cached_steps=len(cached),
            uv_step="cached" if cached & sync else ("executed" if sync else "unknown"),
            image_id=info["Id"],
            image_size_bytes=info["Size"],
            exit_code=0,
            status="PASS",
        )
        print(self.target, scenario, ms, "ms", row["uv_step"], info["Id"][:19], flush=True)
        return row

    def deliver(self):
        lab = self.lab
        lab.protect(self.alias)
        lab.protect(self.version, self.rev)
        with TemporaryDirectory() as folder, self.temporary() as ref:
            root = Path(folder)
            self.stage(root)
            row = self.make(root, ref, "delivery")
            inspection = lab.inspect(ref)
            iid = row["image_id"]
            require(inspection["image_id"] == iid, "image changed")
            with lab.resources():
                lab.validate(iid)
            self.verify_source()
            lab.protect(self.version, self.rev)
            lab.protect(self.alias)
            # Preserve any previously accepted version when rebuilding the same commit.
            if lab.docker("image", "ls", "-q", self.version):
                prior = lab.inspect(self.version)
                if prior["image_id"] != iid:
                    with lab.resources():
                        lab.validate(prior["image_id"])
                    iid = prior["image_id"]
                    inspection = prior
            else:
                lab.docker("tag", iid, self.version)
            lab.docker("tag", iid, self.alias)
            for name in (self.version, self.alias):
                require(
                    lab.docker("image", "inspect", "--format", "{{.Id}}", name) == iid,
                    "tag mismatch",
                )
            inspection["reference"] = self.version
            lab.save("image-inspection", inspection)
            dockerfile = (root / "Dockerfile").read_text()
            base = re.search(r"FROM (python:\S+)", dockerfile)[1]
            uv = re.search(r"FROM (ghcr.io/astral-sh/uv:\S+)", dockerfile)[1]
            kit = re.search(
                r"BuildKit version:\s+(\S+)", lab.docker("buildx", "inspect", lab.ctx)
            )[1]
            lab.save(
                "build-manifest",
                dict(
                    phase="3.3",
                    target=self.target,
                    source_commit=self.rev,
                    source_date_epoch=self.epoch,
                    built_at=datetime.now(UTC).isoformat(),
                    working_tree_clean=True,
                    driver="docker",
                    buildkit=kit,
                    platform="linux/arm64",
                    base_image=base,
                    uv_image=uv,
                    uv_version=uv.split(":")[1].split("@")[0],
                    input_sha256=self.files,
                    inputs_digest=self.digest,
                    generated={k: sha(v) for k, v in self.extra.items()},
                    context_file_count=len(self.files) + len(self.extra),
                    context_file_bytes=sum(
                        p.stat().st_size for p in root.rglob("*") if p.is_file()
                    ),
                    image_id=iid,
                    layer_count=len(inspection["layers"]),
                    image_size_bytes=inspection["image_size_bytes"],
                    references=[self.version, self.alias],
                    build=row,
                    published_registry_digest=None,
                ),
            )
            print("Verified", self.alias, self.version, iid, flush=True)
