"""Local Compose entry point. Invoke via compose.sh."""

import json
import signal
import subprocess
import sys
import traceback
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from uuid import uuid4

from . import compose_config as cfg
from . import compose_gateway as gw
from . import compose_storage as store
from . import (
    parity,
    runtime,
)
from .compose_project import Project
from .hardening import Run, summary
from .images import encoded, git, require, sha
from .native import interrupt
from .runtime import elapsed

MANUAL = cfg.ROOT / "manual.json"
SINGLE = (
    "validate",
    "status",
    "down",
    "verify",
    "compare",
    "benchmark",
    "lifecycle",
    "evaluate",
    "storage-test",
)
SELECT = ("test", "integration", "inspect", "up")


def parse(args):
    if len(args) == 1 and args[0] in SINGLE:
        return args[0], "dual"
    if len(args) == 2 and args[0] in SELECT and args[1] in (*cfg.TARGETS, "dual", "all"):
        if args[1] == "all" and args[0] != "inspect":
            raise SystemExit(2)
        return args[0], "dual" if args[1] == "all" else args[1]
    raise SystemExit(2)


def validate(ctx):
    cfg.source()
    project = Project(ctx, ["*"])
    start = monotonic()
    safe = cfg.effective(
        json.loads(project.compose("config", "--format", "json")), project.name
    )
    matrix = {}
    for modes, expected in [
        ([], []),
        (["native"], ["gateway-native"]),
        (["hybrid"], ["gateway-hybrid"]),
        (["native", "hybrid"], ["gateway-native", "gateway-hybrid"]),
        (["evaluation"], [cfg.WRITER]),
        (["integration"], [cfg.CLIENT]),
        (["review"], [cfg.READER]),
    ]:
        got = project.compose("config", "--services", entry_profiles=modes).splitlines()
        require(sorted(got) == sorted(expected), "profiles")
        matrix["+".join(modes) or "default"] = sorted(got)
    print("[PASS] compose config and profiles", flush=True)
    return dict(
        services=safe,
        profile_matrix=matrix,
        validation_ms=elapsed(start),
        effective_sha256=sha(encoded(safe)),
        policy_sha256=cfg.POLICY_SHA,
        compose_sha256=sha(cfg.FILE.read_bytes()),
        client_inputs={p: sha(Path(p).read_bytes()) for p in cfg.MOUNTS},
    )


def manual(ctx, action, selection):
    if action == "up":
        require(not MANUAL.exists(), "manual project already active")
        project = Project(ctx, cfg.modes(selection))
        project.assert_fresh()
        with MANUAL.open("x") as f:
            json.dump(dict(run=project.run_id, selection=selection), f)
        try:
            rows = gw.start_services(project, selection)
            for name, row in rows.items():
                gw.internal(project, cfg.target(name), row["ip"], True)
                print(name, row["url"], "healthy, synthetic contract passed")
        except BaseException:
            project.down()
            MANUAL.unlink()
            raise
    else:
        if not MANUAL.exists():
            print("No manual project")
            return
        require(MANUAL.absolute() == MANUAL.resolve(), "manual state")
        info = json.loads(MANUAL.read_text())
        require("manager" not in info, "Use make status or make down for managed operations")
        project = Project(ctx, cfg.modes(info["selection"]), info["run"])
        if action == "down":
            project.down()
            MANUAL.unlink()
        else:
            for cid in project.ids("container"):
                print(
                    project.name,
                    cid[:12],
                    runtime.state(project, cid, "{{.State.Status}}"),
                    gw.endpoint(project, cid),
                )


def reference(ctx, mode, out):
    lab = Run(ctx, mode, "hardened")
    lab.out = out / lab.run_id
    lab.out.mkdir(mode=0o700)
    lab.image = cfg.selected()[mode]["image_id"]
    keys = parity.identities()
    with lab.resources():
        t = monotonic()
        cid = runtime.create(lab, lab.image, keys.settings(limit=1, window=parity.WINDOW))
        create = elapsed(t)
        _, port, timing = runtime.start(lab, cid, t)
        suite = parity.Suite(keys, mode=mode)
        code = runtime.stop(lab, cid, port, suite)
        lab.docker("container", "rm", cid)
        return dict(
            target=mode,
            run_id=lab.run_id,
            create_ms=create,
            **timing,
            stop_ms=suite.stop_ms,
            exit_code=code,
        )


def statistics(reports, direct):
    output = {}
    for mode in (*cfg.TARGETS, "dual"):
        rows = [r for r in reports if r.get("selection") == mode]
        if not rows:
            continue
        metrics = {}
        for key in ("create_ms", "ready_ms", "stop_ms", "down_ms", "restart_ms", "recreate_ms"):
            values = [r["timings"][key] for r in rows if key in r["timings"]]
            if values:
                metrics[key] = summary(values)
        for key in ("running_ms", "http_ms", "healthy_ms"):
            metrics[key] = summary([max(s[key] for s in r["services"].values()) for r in rows])
        controls = [d for d in direct if d["target"] == mode]
        if controls:
            for k, ref in (
                ("create_ms", "create_ms"),
                ("running_ms", "container_running_ms"),
                ("http_ms", "http_ready_ms"),
                ("healthy_ms", "docker_healthy_ms"),
                ("stop_ms", "stop_ms"),
            ):
                a = summary([d[ref] for d in controls])
                diff = metrics[k]["median"] - a["median"]
                metrics[k].update(
                    docker=a,
                    delta_ms=round(diff, 4),
                    change_percent=round(100 * diff / a["median"], 3) if a["median"] else None,
                )
        output[mode] = metrics
    return output


def main(ctx, args):
    if not __debug__ or ctx not in ("desktop-linux", "default"):
        raise SystemExit(2)
    action, selection = parse(args)
    require(cfg.ROOT.absolute() == cfg.ROOT.resolve(), "indirect output")
    cfg.ROOT.mkdir(exist_ok=True, parents=True)
    if action in ("status", "down"):
        cfg.source()
        manual(ctx, action, selection)
        return
    config = validate(ctx)
    if action == "validate":
        return
    run_id = uuid4().hex
    out = cfg.ROOT / run_id
    out.mkdir(mode=0o700)
    print("Evidence:", out, flush=True)
    rev = git("rev-parse", "HEAD")
    clean = not git("status", "--porcelain")
    reports = []
    direct = []
    result = dict(
        schema_version=1,
        run_id=run_id,
        action=action,
        recorded_at=datetime.now(UTC).isoformat(),
        source_commit=rev,
        clean=clean,
        configuration=config,
        projects=reports,
        docker=direct,
    )

    def save():
        (out / "observations.json").write_text(json.dumps(result, indent=2) + "\n")

    needed = set(cfg.modes(selection)) | {cfg.WRITER}
    if action in ("evaluate", "storage-test"):
        needed = {cfg.WRITER}
    for mode in sorted(needed):
        lab = Run(ctx, mode, "hardened")
        lab.out = out / mode
        lab.out.mkdir()
        info = cfg.selected()[mode]
        with lab.resources():
            require(
                lab.inspect(info["versioned_reference"])["image_id"] == info["image_id"],
                "image mismatch",
            )
    if action == "up":
        manual(ctx, action, selection)
        return
    if action not in ("evaluate", "storage-test"):
        benchmark = action in ("verify", "benchmark")
        count = 3 if benchmark else 2 if action in ("compare", "test", "integration") else 1
        selections = (
            (*cfg.TARGETS, "dual")
            if action in ("verify", "compare", "benchmark")
            else (selection,)
        )
        for number in range(1, count + 1):
            for choice in selections:
                single = choice != "dual"
                if benchmark and single and number % 2:
                    direct.append(reference(ctx, choice, out))
                with Project(ctx, cfg.modes(choice)).isolated() as p:
                    print("Compose", choice, number, p.name, flush=True)
                    p.report.update(selection=choice, round=number)
                    reports.append(p.report)
                    full = number <= 2 and action in (
                        "verify",
                        "compare",
                        "test",
                        "integration",
                    )
                    cycle = action == "lifecycle" or (benchmark and number == 3)
                    gw.exercise(p, choice, number, full, cycle)
                if benchmark and single and not number % 2:
                    direct.append(reference(ctx, choice, out))
                save()
    if action in ("evaluate", "storage-test", "verify"):
        with Project(ctx, ["evaluation", "review"]).isolated() as p:
            reports.append(p.report)
            print("Offline evaluation", p.name, flush=True)
            (out / "reports").mkdir()
            store.evaluate(p, out / "reports")
    require(
        rev == git("rev-parse", "HEAD")
        and config["compose_sha256"] == sha(cfg.FILE.read_bytes())
        and cfg.load()[1] == cfg.POLICY_SHA
        and all(sha(Path(f).read_bytes()) == v for f, v in config["client_inputs"].items()),
        "source drift",
    )
    result.update(
        clean=clean and not git("status", "--porcelain"),
        metrics=statistics(reports, direct),
        passed=True,
    )
    save()
    print("[PASS]", action, len(reports), "projects", flush=True)
    return result


if __name__ == "__main__":
    signal.signal(signal.SIGINT, interrupt)
    signal.signal(signal.SIGTERM, interrupt)
    try:
        main(sys.argv[1], sys.argv[2:])
    except subprocess.TimeoutExpired:
        raise SystemExit(124) from None
    except Exception as exc:
        for frame in traceback.extract_tb(exc.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        print("[FAIL]", type(exc).__name__, file=sys.stderr)
        raise SystemExit(1) from None
