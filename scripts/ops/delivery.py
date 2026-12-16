"""Versioned delivery rehearsal. Every dependency with Docker/SDK imports is lazy."""

import json
import os
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from types import SimpleNamespace
from uuid import uuid4

from scripts.docker.images import TARGETS, Build, encoded, sha

from . import delivery_policy as policy
from . import delivery_record as proof
from . import image_ci as images
from . import transport, versions
from .core import Failure, atomic, require, safe
from .registry import Registry

BASE = Path("artifacts/phase-4.6/rehearsals")


def now():
    return datetime.now(UTC).isoformat()


def ms(start):
    return max(1, round((monotonic() - start) * 1000))


class CandidateBuild(Build):
    """A staged three-file RC projection or exact checkout; no in-place mutation."""

    def __init__(self, target, v, overlay):
        lab = SimpleNamespace(target=target)
        super().__init__(lab)
        self.original = Build(lab)
        self.delivery_version = v["semver"]
        self.overlay = overlay
        self.files.update({k: sha(b) for k, b in overlay.items()})
        self.digest = policy.bound(self.files)
        if self.extra:
            meta = json.loads(self.extra["build-source.json"])
            meta.update(inputs_sha256=self.digest, lock_sha256=self.files["uv.lock"])
            self.extra["build-source.json"] = encoded(meta)

    def stage(self, root):
        self.original.stage(root)
        for k, v in (self.overlay | self.extra).items():
            (root / k).write_bytes(v)
        if self.overlay or self.extra:
            self.normalize_stage(root)

    def verify_source(self):
        self.original.verify_source()
        require(
            self.original.rev == self.rev and self.digest == policy.bound(self.files),
            "Stale build snapshot",
        )


def prepare(stack, host, v, overlay):
    builds = {}
    for t in TARGETS:
        build = CandidateBuild(t, v, overlay)
        row = {}
        ref = images.build_one(build, host, row, 1, retain=stack)
        with transport.frozen(row["image_id"], host["platform"]) as (manifest, _):
            digest = "sha256:" + sha(manifest)
        builds[t] = (build, row, ref, digest)
    return builds


def reject(call, reason):
    try:
        call()
    except Failure as e:
        require(e.hint == reason, "Unexpected refusal")
        return
    raise Failure(6, "Expected policy rejection")


def distribute(server, root, report, slot, v, overlay, stack):
    host = report["platform"]
    builds = prepare(stack, report["_host"], v, overlay)
    candidate = dict(
        repo=policy.REPO,
        id=policy.RID,
        operation=uuid4().hex,
        intent="loopback",
        instance=server.name,
        slot=slot,
        source=report["source"],
        config=report["config"],
        platform=host,
        version=v["python"],
        evidence=report["evidence"],
        targets={k: r[3] for k, r in builds.items()},
    )
    atomic(root / (slot + "-candidate.json"), candidate)
    reject(lambda: policy.Permit(candidate | {"intent": "external"}, server), "Scope")
    permit = policy.Permit(candidate, server)
    reject(lambda: permit.check(candidate | {"slot": "other"}), "Approval drift")
    progress = root / (slot + "-progress.json")
    atomic(progress, dict(candidate=permit.digest, done={}))
    selection = {}
    rows = {}
    for t, (build, row, ref, digest) in builds.items():
        build.verify_source()
        image = row["image_id"]
        require(images.tag_id(ref) == image, "Candidate reference moved")
        start = monotonic()
        if slot == "b" and t == "native":
            reject(
                lambda t=t, image=image, digest=digest: server.deliver(
                    "a", t, image, host, digest
                ),
                "Tag collision",
            )
        got, alias, reused = permit.write(candidate, t, image)
        require(not reused, "Unexpected pre-existing object")
        snapshot = dict(candidate=permit.digest, done=permit.done)
        atomic(progress, snapshot)
        if t == "native":
            # Emulate a lost response after the first durable write. Reconcile by digest.
            server.remove(alias)
            require(
                permit.status == "partial" and proof.read(progress) == snapshot,
                "Partial checkpoint",
            )
            got, alias, reused = permit.write(
                proof.read(root / (slot + "-candidate.json")), t, image
            )
            require(reused, "Missing remote on retry")
        info = images.inspect_image(alias)
        require(
            info["RootFS.Layers"] == row["layers"]
            and images.config(build, report["_host"], info) == row["config"],
            "Consumer identity",
        )
        probe = images.probe(info["Id"], t)
        require(probe["runtime"] == v["python"], "Wrong embedded runtime version")
        verified = images.contents(build, probe)
        require(verified.items() <= row.items(), "Different consumer content")
        selection[t] = dict(
            versioned_reference=alias,
            image_id=info["Id"],
            inputs_digest=build.digest,
            source_commit=build.rev,
        )
        rows[t] = got | dict(
            target=t,
            inputs=build.digest,
            lock=row["lock"],
            diff_ids=row["layers"],
            files=row["files_sha256"],
            dependencies=row["dependencies_sha256"],
            image_bytes=row["size_bytes"],
            build_ms=max(1, round(row["build_ms"])),
            transfer_ms=ms(start),
            resumed=reused,
            runtime=probe["runtime"],
        )
    receipt = permit.finish(candidate, {k: r["top"] for k, r in rows.items()})
    reject(lambda: permit.check(candidate), "Inactive permit")
    report["sets"][slot] = dict(candidate=candidate, permit=receipt, rows=rows)
    return selection


def volume(ci, project, lock, platform):
    from scripts.docker import batch
    from scripts.docker import compose_storage as storage

    path = "/var/tmp/" + project.run_id + "/both"
    project.job(ci.cfg.WRITER, ["run", "--mode", "both", "--output", path])
    with TemporaryDirectory() as tmp:
        dest = Path(tmp) / "export"
        storage.export(project, path, dest)
        arch = "aarch64" if platform == "linux/arm64" else "x86_64"
        return [
            batch.compare(
                dest / m,
                m,
                project.selection["evaluation"]["source_commit"],
                architecture=arch,
                expected_lock=lock,
            )["contract"]
            for m in ("native", "hybrid")
        ]


def activate(ci, server, report, selection, slot, fault):
    import httpx

    cfg = ci.cfg
    validate = report["sets"][slot]
    expected = validate["candidate"]["version"]
    start = monotonic()
    event = dict(
        slot=slot, started=now(), observed={}, images={}, digest=validate["permit"]["digest"]
    )
    require(policy.bound(ci.source()) == report["config"], "Incompatible configuration")
    ci.verify_refs(selection)
    server.owner()
    for t, row in validate["rows"].items():
        repo = server.name + "/" + t
        actual = server.resolve(repo, row["top"], row["config"], report["platform"])
        require(
            actual.items() <= row.items() and row["consumer"] == selection[t]["image_id"],
            "Set no longer available",
        )
    ctx = report["_host"]["builder"]
    with ci.catalog.select(selection, cfg.PROFILES, cfg.target):
        p = ci.ScopedProject(ctx, list(cfg.modes("dual")), selection)
        with ci.owned_project(p, {}):
            services = ci.gateway.start_services(p, "dual")
            event["healthy_ms"] = ms(start)
            for m in cfg.modes("dual"):
                url = services[cfg.gateway(m)]["url"]
                with httpx.Client(base_url=url, trust_env=False, timeout=10) as client:
                    res = client.get("/openapi.json")
                    res.raise_for_status()
                    actual = res.json()["info"]["version"]
                    event["observed"][m] = actual
                    require(actual == expected, "Runtime version mismatch")
                    ci.gateway.replacement_probe(client, p.keys, m)
            event["business_ms"] = ms(start)
            event["images"].update(ci.inspected(p, services)["images"])
        p = ci.ScopedProject(ctx, ["evaluation", "review"], selection)
        with ci.owned_project(p, {}):
            event["samples"] = volume(
                ci, p, validate["rows"]["evaluation"]["lock"], report["platform"]
            )
            event["images"].update(ci.inspected(p, [cfg.WRITER, cfg.READER])["images"])
    wanted = report["sets"]["a"]["candidate"]["version"] if fault else expected
    event.update(
        elapsed_ms=ms(start),
        expected=wanted,
        cleaned=True,
        code=0 if all(v == wanted for v in event["observed"].values()) else 6,
    )
    require(event["code"] == (6 if fault else 0), "Unexpected probe verdict")
    return event


def switches(root, report, exercise):
    path = root / "state.json"
    keys = {s: v["permit"]["digest"] for s, v in report["sets"].items()}
    require(
        set(keys) == {"a", "b"} and len(set(keys.values())) == 2, "Two validated sets required"
    )
    state = dict(
        schema=1,
        operation=root.name,
        sets=keys,
        config=report["config"],
        active=None,
        previous=None,
        pending=None,
        status="ready",
        updated=now(),
    )
    atomic(path, state)
    for i, slot in enumerate("ababa"):
        require(proof.read(path) == state, "State drift")
        if i == 2:
            require(state["previous"] == keys[slot], "Rollback target mismatch")
        state.update(
            pending=keys[slot], status="restoring" if i in (2, 4) else "checking", updated=now()
        )
        atomic(path, state)
        try:
            event = exercise(slot, i == 3)
            report["events"].append(event)
            atomic(root / "events.json", report["events"])
            require(proof.read(path) == state, "Selector changed during activation")
            if event["code"]:
                require(
                    i == 3 and state["active"] == keys["a"], "Unexpected activation failure"
                )
                state.update(status="rollback_pending", failure=event["code"])
            else:
                state.update(
                    active=keys[slot],
                    previous=state["active"],
                    pending=None,
                    status="rolled_back" if i in (2, 4) else "active",
                )
        except BaseException:
            state.update(status="rollback_failed" if i in (2, 4) else "verification_failed")
            if proof.read(path) == state | {
                "status": "restoring" if i in (2, 4) else "checking"
            }:
                atomic(path, state)
            raise
        state.update(updated=now())
        atomic(path, state)
    require(state["status"] == "rolled_back" and state["failure"] == 6, "Recovery missing")
    report["final"] = state


def rehearse(ci, host):
    root = safe(BASE / uuid4().hex)
    root.mkdir(parents=True)
    start = monotonic()
    identity = images.identity()
    v = versions.check()
    old = versions.predecessor(v)
    overlay = versions.preview(old["python"], expected=v["python"], rehearsal=True)
    evidence = os.environ["SL46_EVIDENCE"] if "run" in identity else policy.bound(identity)
    report = dict(
        schema=1,
        started=now(),
        source=identity,
        evidence=evidence,
        config=policy.bound(ci.source()),
        platform=host["platform"],
        sets={},
        events=[],
        _host=host,
        ghcr="BLOCKED",
    )
    with ExitStack() as stack:
        server = stack.enter_context(Registry(host["builder"]).serving())
        choices = {
            k: distribute(server, root, report, k, ver, data, stack)
            for k, ver, data in [("a", old, overlay), ("b", v, {})]
        }
        full = dict(host=host, projects={})
        ci.exercise(full, choices["b"])
        projects = full["projects"]
        require(all(r["cleaned"] for r in projects.values()), "Integration cleanup")
        report["integration"] = dict(
            digest=policy.bound(projects),
            topologies=sorted(projects),
            dual=projects["dual"]["images"],
            volume=projects["volume"]["images"],
            reproduced=projects["volume"]["reproduced"],
            persisted=projects["volume"]["retained"],
        )
        switches(
            root,
            report,
            lambda slot, fault: activate(ci, server, report, choices[slot], slot, fault),
        )
    require(images.identity() == identity and not server.local, "Source drift or residual refs")
    report.update(
        elapsed_ms=ms(start),
        cleaned=True,
        tools={k: host[k] for k in ("server", "compose", "buildx", "sdk")},
    )
    del report["_host"]
    proof.validate(report)
    path = root / "delivery.json"
    atomic(path, report)
    digest = sha(path.read_bytes())
    if "run" in identity:
        proof.hosted_export(path, digest, v["semver"], identity)
    return dict(
        record=str(path), digest=digest, elapsed_ms=report["elapsed_ms"], ghcr="BLOCKED"
    )


def run(name):
    if name == "delivery-verify":
        return proof.verify(Path(os.environ["DELIVERY_FILE"]), os.environ["DELIVERY_SHA256"])
    v = versions.check()
    if name == "version-check":
        return v
    if name in {"release-plan", "rollback-plan"}:
        plan = policy.private_plan(images.identity(), v)
        if name == "rollback-plan":
            return dict(
                scope="throwaway Compose only",
                from_version=v,
                to=versions.predecessor(v),
                impact="serial downtime; dynamic loopback ports; synthetic volumes discarded",
                requires="matching config, verified previous set, live registry",
            )
        if "NEXT_VERSION" in os.environ:
            data = versions.preview(os.environ["NEXT_VERSION"], expected=v["python"])
            plan.update(
                next_version=versions.version(os.environ["NEXT_VERSION"]),
                changes={f: sha(b) for f, b in data.items()},
            )
        return plan
    from . import container_ci as ci

    host = ci.preflight()
    require(host["workspace_free"] >= 6 * 1024**3, "Need 6 GiB free")
    if name == "delivery-preflight":
        return host | dict(ghcr="BLOCKED")
    require(name in {"delivery-rehearsal", "rollback-rehearsal"}, "Unknown action")
    return rehearse(ci, host)
