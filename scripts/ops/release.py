"""Local, checkout-scoped three-image releases. No pulls or tag changes for history."""

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from scripts.docker import catalog, inventory
from scripts.docker import compose_config as cfg
from scripts.docker.compose import MANUAL
from scripts.docker.hardening import Run
from scripts.docker.images import (
    DIGEST,
    OWNER,
    REV,
    SOURCE,
    TARGETS,
    VARIANT,
    Build,
    encoded,
    git,
    inputs,
    sha,
)

from .core import Failure, atomic, require, safe

ROOT = Path("artifacts/phase-3.7")
STATE = ROOT / "current.json"
POLICY = Path("config/docker/runtime.yaml")


def reference(target, revision, release):
    require(
        target in TARGETS
        and re.fullmatch("[a-f0-9]{40}", revision)
        and re.fullmatch("[a-f0-9]{32}", release),
        "Invalid local image identity",
    )
    repo = "evaluation" if target == "evaluation" else "gateway"
    return f"securellm-{repo}:current-{target}-{revision[:12]}-{release}"


def identity():
    require(not git("status", "--porcelain"), "Commit or set aside local changes first.")
    return dict(
        source_commit=git("rev-parse", "HEAD"),
        source_tree=git("rev-parse", "HEAD^{tree}"),
        runtime_policy_sha256=sha(POLICY.read_bytes()),
        compose_sha256=sha(cfg.FILE.read_bytes()),
        dockerfile_sha256=sha(Path("Dockerfile").read_bytes()),
        lock_sha256=sha(Path("uv.lock").read_bytes()),
    )


def validate(data, ctx, strict=True):
    try:
        require(
            data["schema"] == 1 and data["mode"] == "current" and data["context"] == ctx,
            "Unknown current image record or context",
        )
        require(set(data["images"]) == set(TARGETS), "Incomplete current release")
        if strict:
            require(data["source"] == identity(), "Source changed. Run make build-current.")
        for name, row in data["images"].items():
            rev = data["source"]["source_commit"]
            ref = reference(name, rev, data["release"])
            require(
                row["versioned_reference"] == ref
                and row["source_commit"] == rev
                and re.fullmatch(r"sha256:[0-9a-f]{64}", row["image_id"])
                and row["platform"] == "linux/arm64"
                and row["target"] == name
                and row["inputs_digest"] == sha(encoded(row["inputs"]))
                and row["source_tree"] == data["source"]["source_tree"]
                and (not strict or row["inputs"] == inputs(name)),
                "Invalid current image record",
            )
    except (KeyError, TypeError, ValueError, AttributeError):
        raise Failure(4, "Malformed current image record") from None
    return data


def read(ctx, strict=True):
    require(safe(STATE).is_file(), "No current release. Run make build-current.", 3)
    try:
        return validate(json.loads(STATE.read_text()), ctx, strict)
    except ValueError:
        raise Failure(4, "Unreadable current image record") from None


def probe(lab, row, missing_ok=False):
    ref = row["versioned_reference"]
    found = lab.docker("image", "ls", "--no-trunc", "-q", ref)
    if not found and missing_ok:
        return False
    require(found, "Current tag missing. Run make build-current.", 3)
    require(found == row["image_id"], "Current image identity mismatch")
    query = "[{{json .Id}},{{json .Os}},{{json .Architecture}},{{json .Config.Labels}}]"
    iid, system, arch, labels = json.loads(
        lab.docker("image", "inspect", "--format", query, ref)
    )
    require(
        iid == found
        and (system, arch) == ("linux", "arm64")
        and labels[OWNER] == SOURCE
        and labels[VARIANT] == lab.target
        and labels[REV] == row["source_commit"]
        and labels[DIGEST] == row["inputs_digest"],
        "Current image provenance mismatch",
    )
    return True


def resolve(ctx):
    item = read(ctx)
    for name, row in item["images"].items():
        probe(Run(ctx, name, "hardened"), row)
    return item


def compact(data, status):
    return dict(
        result=status,
        release=data["release"],
        source=data["source"],
        images={
            n: {
                k: r[k]
                for k in (
                    "image_id",
                    "versioned_reference",
                    "inputs_digest",
                    "platform",
                    "package_count",
                    "size_bytes",
                    "python",
                )
            }
            for n, r in data["images"].items()
        },
    )


def remove(ctx, images):
    owned = []
    for name, row in images.items():
        lab = Run(ctx, name, "hardened")
        if probe(lab, row, missing_ok=True):
            owned.append((lab, row))
    for lab, row in owned:
        ref = row["versioned_reference"]
        probe(lab, row)
        lab.docker("image", "rm", ref)
        require(not lab.docker("image", "ls", "-q", ref), "Current cleanup incomplete", 7)
    return len(owned)


def clean(ctx):
    require(not safe(MANUAL).exists(), "Stop the manual project before releasing images")
    if not safe(STATE).exists():
        return {"removed": 0}
    data = read(ctx, False)
    count = remove(ctx, data["images"])
    STATE.unlink()
    return {"removed": count}


def snapshot(lab, ref, revision):
    info = lab.inspect(ref)
    require(info["source_commit"] == revision, "Wrong revision")
    lab.image = info["image_id"]
    bases = [
        line.split()[1]
        for line in Path("Dockerfile").read_text().splitlines()
        if line.startswith("FROM python:") and "@sha256:" in line
    ]
    require(len(bases) == 1, "Expected one pinned Python base")
    inventory.collect(
        lab,
        info,
        dict(
            versioned_reference=ref,
            base_image=bases[0],
            installed_package_count=info["package_count"],
        ),
    )
    packages = json.loads((lab.out / "inventory.json").read_text())
    return dict(
        image_id=lab.image,
        target=lab.target,
        source_commit=revision,
        platform=info["os"] + "/" + info["architecture"],
        python=info["runtime"]["python_version"],
        size_bytes=info["image_size_bytes"],
        package_count=info["package_count"],
        dependencies_sha256=sha(
            encoded([packages[k] for k in ("python", "debian", "python_version")])
        ),
        files_sha256=sha(encoded(info["runtime"]["files"])),
        layers=info["layers"],
    )


def evidence(lab):
    lab.out = safe(ROOT / lab.run_id)
    lab.out.mkdir(parents=True, mode=0o700)
    return lab.run_id


def produce(ctx, source, release, images):
    for name in TARGETS:
        lab = Run(ctx, name, "hardened")
        key = evidence(lab)
        build = Build(lab)
        require(build.rev == source["source_commit"], "Source changed")
        ref = reference(name, build.rev, release)
        with (
            lab.resources(),
            TemporaryDirectory(dir=lab.out) as folder,
            build.temporary() as trial,
        ):
            stage = Path(folder)
            build.stage(stage)
            timing = build.make(stage, trial, "current")
            build.verify_source()
            require(not lab.docker("image", "ls", "-q", ref), "Tag already exists")
            row = dict(
                versioned_reference=ref,
                inputs=build.files,
                inputs_digest=build.digest,
                source_tree=source["source_tree"],
                source_commit=build.rev,
                image_id=timing["image_id"],
                build=timing,
                evidence=key,
            )
            lab.docker("tag", row["image_id"], ref)
            images[name] = row
            probe(lab, row)
            row.update(snapshot(lab, ref, build.rev))
            probe(lab, row)
            build.verify_source()


def build_current(ctx):
    require(not safe(MANUAL).exists(), "Stop manual services before building")
    source = identity()
    old = read(ctx, False) if safe(STATE).exists() else None
    if old:
        present = [probe(Run(ctx, n, "hardened"), r, True) for n, r in old["images"].items()]
        if old["source"] == source and all(present):
            return compact(validate(old, ctx), "REUSED")
    data = dict(
        schema=1,
        mode="current",
        context=ctx,
        release=uuid4().hex,
        source=source,
        created_at=datetime.now(UTC).isoformat(),
        images={},
    )
    try:
        produce(ctx, source, data["release"], data["images"])
        validate(data, ctx)
        atomic(STATE, data)
    except BaseException:
        if data["images"]:
            remove(ctx, data["images"])
        raise
    if old:
        atomic(ROOT / ("retired-" + old["release"] + ".json"), old)
        remove(ctx, old["images"])
    return compact(data, "BUILT")


def compare(row, other, *, strict=False):
    fields = (
        "source_commit",
        "platform",
        "dependencies_sha256",
        "files_sha256",
        "layers",
        "image_id",
    )
    matches = {k: other[k] == row[k] for k in fields}
    require(
        all(matches[k] for k in fields[:4]), "Source, platform, dependency or file mismatch", 6
    )
    if strict:
        require(matches["layers"], "Independent rebuild changed filesystem layers", 6)
        require(matches["image_id"], "Independent rebuild changed image ID", 6)
    return matches


def exercise(ctx, release, rebuild):
    results = {}
    for name, row in release["images"].items():
        lab = Run(ctx, name, "hardened")
        evidence(lab)
        with lab.resources(), TemporaryDirectory(dir=lab.out) as folder:
            lab.stage = Path(folder)
            ref = row["versioned_reference"]

            def validate_run(ref, lab=lab, row=row):
                other = snapshot(lab, ref, row["source_commit"])
                match = compare(row, other, strict=rebuild)
                lab.validate(lab.image)
                if lab.target == "evaluation":
                    lab.verify_results()
                return dict(
                    evidence=lab.run_id, image_id=lab.image, matches=match, behavior="PASS"
                )

            if rebuild:
                build = Build(lab)
                with build.temporary() as temp, TemporaryDirectory(dir=lab.out) as staging:
                    root = Path(staging)
                    build.stage(root)
                    timing = build.make(root, temp, "independent", "--no-cache")
                    results[name] = validate_run(temp)
                    results[name]["build"] = timing
                    build.verify_source()
            else:
                results[name] = validate_run(ref)
                require(results[name]["matches"]["image_id"], "Unexpected image")
        require(not lab.stage.exists() and not lab.owned(), "Unclean run", 7)
    require(resolve(ctx) == release, "Release changed during acceptance")
    return results


def operate(ctx, name):
    if name == "build-current":
        return build_current(ctx)
    if name == "clean-current":
        return clean(ctx)
    release = resolve(ctx)
    if name == "doctor-current":
        return compact(release, "VALIDATED")
    if name in ("runtime-current", "rebuild-current"):
        return exercise(ctx, release, name == "rebuild-current")
    from scripts.docker import compose

    actions = {
        "compose-current": ["verify"],
        "evaluate-current": ["evaluate"],
        "integration-current": ["integration", "dual"],
    }
    with catalog.select(release["images"], cfg.PROFILES, cfg.target):
        result = compose.main(ctx, actions[name])
    ps = result["projects"]
    require(
        result["passed"]
        and result["clean"]
        and ps
        and all(p["cleanup"] for p in ps)
        and resolve(ctx) == release,
        "Incomplete current verification",
        6,
    )
    return dict(
        evidence=result["run_id"],
        release=release["release"],
        projects=len(ps),
        cleaned=True,
        http_matches=sum(q["matches"] for p in ps for q in p["requests"]),
        dns=sum(len(p.get("dns", [])) for p in ps),
        reproduced=any(p.get("reproduced") for p in ps),
    )
