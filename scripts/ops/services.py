"""Operations on the single manual Compose project. Caller holds the checkout lock."""

import json
import re
from collections import Counter
from time import monotonic

import httpx

from scripts.docker import catalog, runtime
from scripts.docker import compose_config as cfg
from scripts.docker import compose_gateway as gateway
from scripts.docker.compose import MANUAL
from scripts.docker.compose_project import Project

from .core import Failure, atomic, require, safe

MODES = ("native", "hybrid", "dual")
LABELS = {
    "authentication_decision",
    "rate_limit_decision",
    "security_decision",
    "security_check_failed",
    "request_completed",
    "authentication_failed",
    "rate_limit_failed",
}


def manager():
    if catalog.active():
        return "current-" + cfg.selected()["native"]["versioned_reference"].rsplit("-", 1)[1]
    return "ops-v1"


def dispatch(ctx, op, tail):
    """New launches select explicitly. Read/stop operations follow the manual record."""
    from . import release

    selected = op.startswith("up-current-")
    if not op.startswith("up") and safe(MANUAL).is_file():
        try:
            saved = json.loads(MANUAL.read_text())
            selected = isinstance(saved, dict) and str(saved.get("manager")).startswith(
                "current-"
            )
        except (ValueError, OSError):
            raise Failure(4, "Unreadable manual state") from None
    if not selected:
        return manage(ctx, op, tail)
    data = release.read(ctx, False) if op == "down" else release.resolve(ctx)
    with catalog.select(data["images"], cfg.PROFILES, cfg.target):
        return manage(ctx, op.replace("up-current-", "up-"), tail)


def current(ctx):
    safe(MANUAL)
    if not MANUAL.exists():
        return None
    try:
        data = json.loads(MANUAL.read_text())
        if (
            set(data) != {"run", "selection", "manager", "context"}
            or data["manager"] != manager()
        ):
            raise ValueError
        if (
            data["context"] != ctx
            or data["selection"] not in MODES
            or not re.fullmatch("[a-f0-9]{32}", data["run"])
        ):
            raise ValueError
    except (TypeError, KeyError, ValueError, OSError):
        raise Failure(
            4, "Unknown or legacy state. Check ownership or use the original launcher."
        ) from None
    return Project(ctx, cfg.modes(data["selection"]), data["run"])


def events(lines):
    counts = Counter()
    for line in lines.splitlines():
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(row, dict):
            event = row.get("event_type")
            if isinstance(event, str) and event in LABELS:
                counts[event] += 1
    return dict(counts)


def inventory(p):
    expected = {cfg.gateway(m) for m in p.profiles}
    resources = p.resources_now()
    require(
        not resources["volume"] and len(resources["network"]) <= 1,
        "Unexpected manual resources",
    )
    for network in resources["network"]:
        require(
            p.docker("network", "inspect", "--format", "{{.Name}}", network) == p.network,
            "Wrong network",
        )
    rows = {}
    for cid in sorted(resources["container"]):
        data = json.loads(
            p.docker(
                "container",
                "inspect",
                "--format",
                "[{{json .Config.Labels}},{{json .Image}},"
                "{{json .State.Status}},"
                '{{if .State.Health}}{{json .State.Health.Status}}{{else}}"none"{{end}},'
                "{{json .State.StartedAt}}]",
                cid,
            )
        )
        labels, image, state, health, started = data
        name = labels.get(cfg.SERVICE)
        require(
            name in expected
            and name not in rows
            and labels.get(cfg.PROJECT) == p.name
            and labels.get(cfg.LABEL) == p.name,
            "Unexpected project member",
        )
        ref = cfg.selected()[cfg.target(name)]
        require(image == ref["image_id"], "Unexpected gateway image")
        require(
            state
            in ("running", "created", "paused", "restarting", "exited", "dead", "removing")
            and health in ("healthy", "starting", "unhealthy", "none"),
            "Unknown Docker state",
        )
        row = dict(
            service=name,
            profile=cfg.target(name),
            container=cid,
            image=ref["versioned_reference"],
            state=state,
            health=health,
            started_at=started,
        )
        if state == "running":
            row["url"] = gateway.endpoint(p, cid)
            row["internal_port"] = 8000
        rows[name] = row
    return rows


def overall(rows, expected):
    if not rows:
        return "STALE"
    if len(rows) != expected:
        return "PARTIAL"
    live = [r for r in rows.values() if r["state"] == "running"]
    if not live:
        return "STOPPED"
    if len(live) != expected:
        return "PARTIAL"
    states = {r["health"] for r in live}
    if "unhealthy" in states:
        return "UNHEALTHY"
    if "starting" in states:
        return "STARTING"
    return "HEALTHY" if states == {"healthy"} else "RUNNING"


def check_http(row):
    start = monotonic()
    try:
        with httpx.Client(
            base_url=row["url"], trust_env=False, follow_redirects=False, timeout=3
        ) as client:
            ok = runtime.ready(client)
    except (httpx.HTTPError, ValueError):
        ok = False
    row.update(http_ok=ok, http_ms=runtime.elapsed(start))
    return ok


def describe(p, rows, op, tail):
    state = overall(rows, len(p.profiles))
    report = dict(
        project=p.name, network=p.network, project_state=state, services=list(rows.values())
    )
    if op == "status":
        return report
    require(
        state in ("RUNNING", "STARTING", "UNHEALTHY", "HEALTHY"),
        "Project incomplete. Inspect make status.",
        5,
    )
    for r in rows.values():
        cid = r["container"]
        if op == "ports":
            r["endpoints"] = [
                r["url"] + path
                for path in ("/health", "/docs", "/openapi.json", "/v1/chat/completions")
            ]
        elif op == "logs":
            r["events"] = events(p.docker("logs", "--tail", str(tail), cid))
        elif op == "stats":
            sample = runtime.sample(p, cid, "snapshot")
            r["stats"] = sample
            if sample["memory_limit_bytes"]:
                sample["memory_percent"] = round(
                    100 * sample["memory_usage_bytes"] / sample["memory_limit_bytes"], 3
                )
        elif op == "health":
            check_http(r)
    if op == "health" and (state != "HEALTHY" or not all(r["http_ok"] for r in rows.values())):
        error = Failure(5, "Health check failed. Inspect status and logs.")
        error.details = report
        raise error
    return report


def activate(ctx, selection):
    safe(MANUAL).parent.mkdir(parents=True, exist_ok=True)
    p = Project(ctx, cfg.modes(selection))
    p.assert_fresh()
    require(not MANUAL.exists(), "Manual state changed")
    atomic(MANUAL, dict(run=p.run_id, selection=selection, manager=manager(), context=ctx))
    try:
        services = gateway.start_services(p, selection)
        for name, row in services.items():
            gateway.internal(p, cfg.target(name), row["ip"], True)
        return describe(p, inventory(p), "health", 0)
    except BaseException:
        try:
            p.down()
            MANUAL.unlink()
        except BaseException:
            raise Failure(
                7, "Startup failed and cleanup incomplete. Inspect make status."
            ) from None
        raise


def change(p, rows, op):
    require(len(rows) == len(p.profiles), "Incomplete project. Check make status.")
    start = monotonic()
    if op == "restart":
        p.compose("restart")
    else:
        p.compose("up", "-d", "--no-build", "--pull", "never", "--force-recreate")
    for name, old in rows.items():
        cid = p.service_id(name)
        require(
            (old["container"] != cid) == (op == "recreate"),
            "Unexpected identity after operation",
        )
        gateway.ready(p, cid, start)
        ip = cfg.inspect_service(p, name, cid, process=True)
        gateway.internal(p, cfg.target(name), ip, op == "recreate")
    result = inventory(p)
    require(
        set(result) == set(rows)
        and all(r["started_at"] != rows[n]["started_at"] for n, r in result.items()),
        "Start time unchanged",
    )
    return describe(p, result, "health", 0)


def manage(ctx, op, tail):
    cfg.source(check_inputs=False) if op == "down" and catalog.active() else cfg.source()
    p = current(ctx)
    if op.startswith("up"):
        selection = op.partition("-")[2] or "native"
        if p is None:
            return activate(ctx, selection)
        require(
            p.profiles == cfg.modes(selection),
            "Mode conflict. Stop the current project explicitly.",
        )
        return describe(p, inventory(p), "health", tail)
    if p is None:
        require(op in ("down", "status"), "No managed service. Use make up.", 5)
        return dict(project_state="NOT_STARTED", services=[])
    rows = inventory(p)
    if op == "down":
        ports = [int(r["url"].rsplit(":", 1)[1]) for r in rows.values() if "url" in r]
        try:
            p.down()
            require(all(not runtime.released(port) for port in ports), "Port still bound", 7)
        except (RuntimeError, SystemExit):
            raise Failure(7, "Shutdown incomplete. Retain state and retry make down.") from None
        MANUAL.unlink()
        return dict(project_state="NOT_STARTED", released=len(ports))
    if op in ("restart", "recreate"):
        return change(p, rows, op)
    return describe(p, rows, op, tail)
