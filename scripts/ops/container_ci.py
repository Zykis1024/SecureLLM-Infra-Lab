"""One local engine owns the two build rounds, live projects and cleanup."""

import json
import os
import re
import subprocess
import sys
from contextlib import ExitStack, contextmanager
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from types import SimpleNamespace

from scripts.docker import catalog, compose
from scripts.docker import compose_config as cfg
from scripts.docker import compose_gateway as gateway
from scripts.docker import compose_storage as storage
from scripts.docker.compose_project import Project
from scripts.docker.images import TARGETS, Build, encoded, sha
from scripts.docker.runtime import elapsed

from . import image_ci as images
from .core import Failure, require

TOPOLOGIES = ("native", "hybrid", "dual")
HISTORY = Path("experiments/phase-3.4/behavior-parity.json")


def preflight():
    require(
        __debug__ and Path(sys.prefix).resolve() == Path(".venv-nemo").resolve(),
        "Run make setup-all and use the enhanced interpreter",
        3,
    )
    require(version("nemoguardrails") == "0.25.0", "Wrong NeMo SDK")
    host = images.preflight()
    if os.getenv("GITHUB_ACTIONS") == "true":
        require(host["platform"] == "linux/amd64", "Expected hosted AMD64")
    v = images.docker("compose", "version", "--short")
    require(re.fullmatch(r"v?[2-9]\.\d+\.\d+[\w.-]*", v), "Compose plugin unavailable")
    for command, flag in (("up", "--wait-timeout"), ("run", "--pull"), ("config", "--format")):
        require(
            flag in images.docker("compose", command, "--help"), "Missing Compose capability"
        )
    cfg.source(check_inputs=False)
    return host | dict(compose=v, sdk=version("nemoguardrails"))


def verify_refs(selection):
    require(set(selection) == set(TARGETS), "Incomplete selection")
    for name, item in selection.items():
        require(
            images.tag_id(item["versioned_reference"]) == item["image_id"],
            f"Reference changed for {name}",
        )


class ScopedProject(Project):
    """Require the selected catalog at every operation that creates a consumer."""

    def __init__(self, ctx, profiles, selection):
        super().__init__(ctx, profiles)
        self.selection = selection

    def compose(self, *args, **kwargs):
        require(cfg.selected() is self.selection, "Lost catalog selection")
        if args[0] in {"create", "start", "up", "restart", "run"}:
            verify_refs(self.selection)
        try:
            return super().compose(*args, **kwargs)
        except subprocess.TimeoutExpired:
            raise Failure(124, "Compose timeout", 124) from None


@contextmanager
def owned_project(project, record):
    project.assert_fresh()
    record["cleaned"] = False
    start = monotonic()
    try:
        yield project
    finally:
        pending = sys.exc_info()[0] is not None
        cleanup = monotonic()
        try:
            project.cleanup()
            require(
                project.report["cleanup"] and not any(project.resources_now().values()),
                "Residual project resources",
            )
            record["cleaned"] = True
        except BaseException as err:
            record["cleanup_error"] = type(err).__name__
            if not pending:
                raise
        finally:
            record.update(duration_ms=elapsed(start), cleanup_ms=elapsed(cleanup))


def inspected(project, required):
    checks = project.report["checks"]
    require({c["service"] for c in checks} == set(required), "Unexpected service set")
    result = {}
    for c in checks:
        service = c["service"]
        expected = project.selection[cfg.target(service)]["image_id"]
        require(c["matched"]["Image"] == expected, "Unexpected service image")
        result[service] = expected
    jobs = project.report["jobs"]
    require(
        {j["container"] for j in jobs} == {c["container"] for c in checks if not c["process"]}
        and all(j["exit_code"] == 0 and j["oom_killed"] is False for j in jobs),
        "Short job coverage",
    )
    return dict(
        images=result,
        jobs=[
            {k: j[k] for k in ("service", "command", "exit_code", "oom_killed", "duration_ms")}
            for j in jobs
        ],
        checks=len(checks),
    )


def summarize_gateway(project, topology):
    r = project.report
    modes = cfg.modes(topology)
    names = [cfg.gateway(m) for m in modes]
    data = inspected(project, [*names, cfg.CLIENT])
    require(
        set(r["exit_codes"]) == set(names)
        and all(code in (0, 143) for code in r["exit_codes"].values()),
        "Gateway shutdown",
    )
    require([req["mode"] for req in r["requests"]] == list(modes), "Missing HTTP suite")
    history = json.loads(HISTORY.read_text())
    ready = {}
    for req in r["requests"]:
        mode = req["mode"]
        expected = history[mode]["hardened"][0]
        count = expected["total"]
        require(
            req["total"] == req["matches"] == count
            and not req["differences"]
            and req["cases"] == sorted(expected["cases"]) == sorted(req["http"])
            and set(req["http"].values()) == {200, 400, 401, 403, 422, 429}
            and req["audit_groups"] == req["loopback_groups"] == count - 3
            and req["host_sha256"]
            == req["loopback_sha256"]
            == req["internal_sha256"]
            == expected["observations_sha256"],
            "HTTP or audit mismatch",
        )
        service = cfg.gateway(mode)
        timings = r["services"][service]
        require(
            0 <= timings["running_ms"] <= timings["http_ms"] <= timings["healthy_ms"],
            "Invalid readiness timing",
        )
        ready[mode] = {k: timings[k] for k in ("running_ms", "http_ms", "healthy_ms")}
    dns = [(d["service"], d["health_only"]) for d in r["dns"] if d["match"]]
    wanted = [(n, False) for n in names]
    if topology == "dual":
        wanted.append((names[0], True))
        events = r["lifecycle"]
        require(
            [x["operation"] for x in events] == ["stop", "start", "restart", "recreate"]
            and all(
                (x["before"] != x["after"]) == (x["operation"] == "recreate") for x in events
            )
            and r["peers_unchanged"] == names[1:],
            "Lifecycle incomplete",
        )
        data.update(
            operations=[x["operation"] for x in events],
            peer=r["peers_unchanged"][0],
            quota_elapsed_ms=r["quota_elapsed_ms"],
            quota_within_window=r["quota_elapsed_ms"] < 3000,
        )
    require(dns == wanted and len(r["dns"]) == len(wanted) == len(data["jobs"]), "DNS coverage")
    return data | dict(
        requests=r["requests"],
        ready=ready,
        dns=len(dns),
        timings=r["timings"],
        exits=r["exit_codes"],
    )


def summarize_volume(project):
    r = project.report
    data = inspected(project, [cfg.WRITER, cfg.READER])
    require(r["retained_after_down"] is True and r["reproduced"] is True, "Volume verification")
    expected = {
        "native": ["native"],
        "hybrid": ["hybrid"],
        "first": ["native", "hybrid"],
        "second": ["native", "hybrid"],
    }
    require(set(r["manifest"]) == set(r["results"]) == set(expected), "Missing batch output")
    samples = {}
    for name, modes in expected.items():
        rows = r["results"][name]
        require(
            [s["mode"] for s in rows] == modes and r["manifest"][name], "Batch mode coverage"
        )
        for s in rows:
            require(
                s["valid"] == s["contract"] == s["historical_matches"] == 60, "Dataset mismatch"
            )
        samples[name] = [
            {
                k: s[k]
                for k in (
                    "mode",
                    "valid",
                    "contract",
                    "correct",
                    "model_calls",
                    "nemo_events",
                    "results_sha256",
                    "experiment_id",
                )
            }
            for s in rows
        ]
    return data | dict(
        retained=r["retained_after_down"],
        reproduced=r["reproduced"],
        dataset=r["dataset_sha256"],
        samples=samples,
        manifest=sha(encoded(r["manifest"])),
    )


def source():
    paths = [cfg.FILE, Path("config/docker/runtime.yaml"), *map(Path, cfg.MOUNTS)]
    require(all(p.is_file() and p.resolve() == p.absolute() for p in paths), "Indirect input")
    return {str(p): sha(p.read_bytes()) for p in paths}


def exercise(report, selection):
    ctx = report["host"]["builder"]
    before = source()
    require(catalog.active() is None, "Unexpected catalog")
    with catalog.select(selection, cfg.PROFILES, cfg.target):
        report["step"] = "compose-config"
        config = compose.validate(ctx)
        for service, row in config["services"].items():
            target = cfg.target(service)
            require(row["image"] == selection[target]["versioned_reference"], "Override drift")
            row["image"] = selection[target]["image_id"]
        report.update(sources=before, config=sha(encoded(config["services"])))
        for topology in (*TOPOLOGIES, "volume"):
            report["step"] = topology
            volume = topology == "volume"
            profiles = ["evaluation", "review"] if volume else list(cfg.modes(topology))
            project = ScopedProject(ctx, profiles, selection)
            record = report["projects"][topology] = {}
            with owned_project(project, record):
                if volume:
                    arch = {"linux/amd64": "x86_64", "linux/arm64": "aarch64"}[
                        report["host"]["platform"]
                    ]
                    with TemporaryDirectory() as tmp:
                        storage.evaluate(project, Path(tmp), architecture=arch)
                    record.update(summarize_volume(project))
                else:
                    gateway.exercise(project, topology, 1, True, topology == "dual")
                    record.update(summarize_gateway(project, topology))
        verify_refs(selection)
    require(catalog.active() is None and before == source(), "Catalog or source drift")


def run_all(report):
    host = report["host"]
    report["step"] = "base manifests"
    report["bases"] = images.bases(host["platform"])
    builds = [Build(SimpleNamespace(target=t)) for t in TARGETS]
    selection = {}
    rows = report["rows"]
    with ExitStack() as retained:
        for turn in (1, 2):
            batch = [dict(target=t, round=turn, status="NOT_TESTED") for t in TARGETS]
            rows.extend(batch)
            for i, (build, row) in enumerate(zip(builds, batch, strict=True)):
                report["step"] = f"build-{turn}-{build.target}"
                row["status"] = "FAIL"
                tag = images.build_one(
                    build, host, row, turn, retain=retained if turn == 2 else None
                )
                if turn == 2:
                    row["comparison"] = images.repeat(rows[i], row)
                    selection[build.target] = dict(
                        versioned_reference=tag,
                        image_id=row["image_id"],
                        inputs_digest=build.digest,
                        source_commit=build.rev,
                    )
        verify_refs(selection)
        exercise(report, selection)
        report["step"] = "release images"
    require(all(r["cleaned"] is True and r["status"] == "PASS" for r in rows), "Image cleanup")
    require(images.identity() == report["identity"], "Checkout changed")
    report["step"] = "complete"


def receipt(report):
    projects = report["projects"]
    rows = report["rows"]
    require(
        [r["target"] for r in rows] == list(TARGETS) * 2
        and all(
            r["round"] == 1 + i // 3
            and r["status"] == "PASS"
            and r["cleaned"] is True
            and r["source_commit"] == report["identity"]["checkout"]
            and r["lock"] == rows[0]["lock"]
            for i, r in enumerate(rows)
        ),
        "Incomplete build",
    )
    require(
        set(projects) == {*TOPOLOGIES, "volume"}
        and all(p["cleaned"] is True for p in projects.values()),
        "Incomplete cleanup",
    )
    selected = {r["target"]: r["image_id"] for r in rows[3:]}
    links = {}
    for project in projects.values():
        for service, actual in project["images"].items():
            require(selected[cfg.target(service)] == actual, "Consumer identity mismatch")
            links[service] = actual
    require(set(links) == set(cfg.PROFILES), "Missing consumer")
    counts = {}
    for name in TOPOLOGIES:
        p = projects[name]
        for q in p["requests"]:
            counts[name + "/" + q["mode"]] = [
                q["total"],
                q["matches"],
                q["audit_groups"],
                q["loopback_groups"],
            ]
    volume = projects["volume"]
    dual = projects["dual"]
    return report["identity"] | dict(
        role="docker",
        platform=report["host"]["platform"],
        lock=rows[0]["lock"],
        targets=[
            {k: r[k] for k in ("target", "image_id", "inputs", "status", "cleaned")}
            for r in rows[3:]
        ],
        first=[r["inputs"] for r in rows[:3]],
        selected_round=2,
        links=links,
        config=report["config"],
        counts=counts,
        dns=[projects[t]["dns"] for t in TOPOLOGIES],
        operations=dual["operations"],
        peer=dual["peer"],
        samples={k: [s["contract"] for s in v] for k, v in volume["samples"].items()},
        persisted=volume["retained"],
        reproduced=volume["reproduced"],
        cleaned=sorted(projects),
        evidence=sha(encoded(projects)),
    )


def publish(report, record=None):
    if os.getenv("GITHUB_ACTIONS") != "true":
        return
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as out:
        print(
            "### Container integration",
            os.environ["GITHUB_EVENT_NAME"],
            os.environ["GITHUB_SHA"],
            "PASS" if record else "FAIL",
            report["step"],
            file=out,
        )
        if report.get("location"):
            print("Failure location", *report["location"], file=out)
        if "host" in report:
            h = report["host"]
            print(
                h["platform"],
                "Docker",
                h["server"],
                "Buildx",
                h["buildx"],
                "Compose",
                h["compose"],
                file=out,
            )
        print("\n|Round|Image|State|Build ms|Check ms|Removed|", file=out)
        print("|---|---|---|---|---|---|", file=out)
        for row in report["rows"]:
            print(
                "|",
                row["round"],
                "|",
                row["target"],
                "|",
                row["status"],
                "|",
                row.get("build_ms", "-"),
                "|",
                row.get("check_ms", "-"),
                "|",
                row.get("cleaned", "-"),
                "|",
                file=out,
            )
        print("\nSelected round 2. Actual service image IDs (prefix):", file=out)
        for name, p in report["projects"].items():
            for service, image in p.get("images", {}).items():
                print("\n-", name, service, image[:19], file=out)
            print(
                "\n- ", name, "ms", p.get("duration_ms"), "cleanup", p.get("cleaned"), file=out
            )
            for req in p.get("requests", []):
                mode = req["mode"]
                print(
                    "  -",
                    mode,
                    "healthy ms",
                    p["ready"][mode]["healthy_ms"],
                    "matched",
                    req["matches"],
                    "audit groups per path",
                    req["audit_groups"],
                    "DNS observations",
                    p["dns"],
                    file=out,
                )
            if name == "volume":
                print(
                    "  - persisted",
                    p.get("retained"),
                    "reproduced",
                    p.get("reproduced"),
                    file=out,
                )
        print(
            "\nRun make setup-all then make ci-container-integration on a clean checkout.",
            file=out,
        )
    if record:
        with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
            print("receipt=" + encoded(record).decode(), file=out)


def run(name):
    report = dict(step="identity", projects={}, rows=[])
    try:
        report["identity"] = images.identity()
        report["step"] = "preflight"
        report["host"] = preflight()
        if name == "ci-container-preflight":
            return report
        from . import cache_ci

        start = monotonic()
        with cache_ci.builder(report, images.docker):
            run_all(report)
        record = receipt(report)
        if os.getenv("SL45_ACTIVE") == "yes":
            with (cache_ci.root() / "observed.json").open("x") as out:
                json.dump(
                    dict(duration_ms=elapsed(start), details=report), out, allow_nan=False
                )
    except (Exception, SystemExit) as exc:
        raw = getattr(exc, "returncode", getattr(exc, "code", None))
        if isinstance(exc, subprocess.TimeoutExpired):
            raw = 124
        failure = (
            exc
            if isinstance(exc, Failure)
            else Failure(
                124 if raw == 124 else 6,
                f"Integration {report['step']} failed ({type(exc).__name__})",
                raw if isinstance(raw, int) else None,
            )
        )
        import traceback

        report["location"] = [
            f"{Path(f.filename).name}:{f.lineno}"
            for f in traceback.extract_tb(exc.__traceback__)[-4:]
        ]
        failure.details = report
        try:
            publish(report)
        except OSError:
            report["summary_error"] = True
        if failure is exc:
            raise
        raise failure from exc
    publish(report, record)
    return report
