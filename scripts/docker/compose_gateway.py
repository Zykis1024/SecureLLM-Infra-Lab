"""Dual-service readiness, HTTP contracts, DNS and lifecycle measurements."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import monotonic, sleep

import httpx

from . import compose_config as cfg
from . import parity, runtime
from .images import encoded, require, sha
from .probe import released
from .runtime import elapsed


def endpoint(project, cid):
    mapped = project.docker("port", cid, "8000/tcp")
    match = re.fullmatch(r"127\.0\.0\.1:([0-9]+)", mapped)
    require(match and 0 < int(match[1]) <= 65535, "loopback publication")
    return "http://" + mapped


def ready(project, cid, start):
    def state(field):
        return runtime.state(project, cid, "{{.State." + field + "}}")

    def alive():
        if state("OOMKilled") == "true" or state("Status") in {"dead", "exited", "restarting"}:
            raise RuntimeError("gateway exited")
        return state("Running") == "true"

    runtime.until(alive)
    running = elapsed(start)
    url = endpoint(project, cid)
    with httpx.Client(base_url=url, trust_env=False, timeout=8) as client:
        runtime.until(lambda: alive() and runtime.ready(client))
        http = elapsed(start)
    runtime.until(lambda: alive() and state("Health.Status") == "healthy", 35)
    return dict(cid=cid, url=url, running_ms=running, http_ms=http, healthy_ms=elapsed(start))


def start_services(project, selection):
    names = [cfg.gateway(m) for m in cfg.modes(selection)]
    start = monotonic()
    project.compose("create", "--no-build", "--pull", "never")
    created = elapsed(start)
    project.compose("start")
    cids = {n: project.service_id(n) for n in names}
    require(
        set(cids.values()) == project.ids("container")
        and len(set(cids.values())) == len(names),
        "service set",
    )
    with ThreadPoolExecutor(len(names)) as pool:
        running = dict(
            zip(
                names,
                pool.map(lambda cid: ready(project, cid, start), cids.values()),
                strict=True,
            )
        )
    require(len({r["url"] for r in running.values()}) == len(names), "duplicate endpoints")
    for name, row in running.items():
        row["ip"] = cfg.inspect_service(project, name, row["cid"], process=True)
    project.report["services"] = running
    project.report["timings"].update(
        create_ms=created, ready_ms=max(r["healthy_ms"] for r in running.values())
    )
    return running


def traffic(project, services):
    def sample(name, stage):
        r = runtime.sample(project, services[name]["cid"], stage)
        project.report["samples"].append(dict(service=name, **r))

    def exercise(name):
        with httpx.Client(base_url=services[name]["url"], trust_env=False, timeout=8) as c:
            suite = parity.Suite(project.keys, mode=cfg.target(name))
            for i in range(10):
                suite.post(
                    c, f"load-{i}", parity.payload(), 200, "SYNTHETIC_CHAT", parity.ALLOW
                )
                sleep(0.18)

    with ThreadPoolExecutor(2 * len(services)) as pool:
        list(pool.map(lambda n: sample(n, "idle"), services))
        jobs = [pool.submit(sample, n, "during") for n in services]
        list(pool.map(exercise, services))
        for task in jobs:
            task.result()
        list(pool.map(lambda n: sample(n, "after"), services))


def internal(project, mode, ip, full):
    # Only synthetic test values for this gateway contract are sent on stdin.
    identities = project.keys
    allowed = ["quota", "isolated", *(f"case-{i}" for i in range(3, 21))]
    keys = (
        {k: identities.headers(k)["Authorization"].split()[1] for k in allowed} if full else {}
    )
    raw = project.job(cfg.CLIENT, [mode], stdin=json.dumps(keys))
    identities.check_private(raw)
    result = json.loads(raw)
    require(result["service"] == cfg.gateway(mode) and ip and result["ip"] == ip, "DNS mapping")
    project.report.setdefault("dns", []).append(
        dict(
            service=result["service"],
            match=True,
            health_only=not full,
            address_sha256=sha(ip.encode()),
        )
    )
    suite = parity.Suite(identities, mode=mode)
    suite.records = result["records"]
    suite.expected = result["expected"]
    return suite


def contracts(project, mode, row, round_number):
    cid = row["cid"]
    suite = parity.Suite(project.keys, mode=mode)
    started = monotonic()
    with httpx.Client(base_url=row["url"], trust_env=False, timeout=8) as client:
        suite.run(client)
    stdout, stderr = runtime.logs(project, cid)
    suite.audit(stdout, stderr)
    # This independent Python host process also lets the previous quota expire.
    last = monotonic()
    loopback_ms = elapsed(started)
    host = parity.host(project.keys, mode)
    host_ms = elapsed(last)
    sleep(max(0, parity.WINDOW + 0.1 - (monotonic() - last)))
    started = monotonic()
    remote = internal(project, mode, row["ip"], True)
    after, stderr = runtime.logs(project, cid)
    require(after.startswith(stdout), "audit continuity")
    remote.audit(after[len(stdout) :].strip(), stderr)
    expected = json.loads(Path("experiments/phase-3.4/behavior-parity.json").read_text())[mode][
        "hardened"
    ][round_number - 1]
    require(len(host) == expected["matches"] == expected["total"], "case count")
    digest = sha(encoded(host))
    require(digest == expected["observations_sha256"], "historical parity")
    for sample in (suite, remote):
        require(encoded(host) == encoded(sample.records), "HTTP or audit mismatch")
    project.report["requests"].append(
        dict(
            mode=mode,
            round=round_number,
            total=len(host),
            loopback_ms=loopback_ms,
            host_ms=host_ms,
            internal_ms=elapsed(started),
            matches=len(host),
            differences=[],
            host_sha256=digest,
            loopback_sha256=sha(encoded(suite.records)),
            internal_sha256=sha(encoded(remote.records)),
            cases=sorted(host),
            audit_groups=len(remote.expected),
            loopback_groups=len(suite.expected),
            http={key: value["http"] for key, value in suite.records.items()},
        )
    )
    print("[PASS] HTTP", mode, round_number, len(host), flush=True)


def stopped(project, cid, url):
    state = runtime.state(
        project, cid, "{{.State.Status}} {{.State.OOMKilled}} {{.State.ExitCode}}"
    )
    require(state in ("exited false 0", "exited false 143"), "stop failed")
    require(released(url.split(":")[-1]) == 0, "port still bound")
    _, err = runtime.logs(project, cid)
    require("Application shutdown complete" in err and "Traceback" not in err, "shutdown")
    return int(state.split()[-1])


def replacement_probe(client, identities, mode):
    # A separate synthetic identity keeps the later traffic suite's quota intact.
    parity.Suite(identities, mode=mode).post(
        client, "replaced", parity.payload(), 200, "SYNTHETIC_CHAT", parity.ALLOW, "restart"
    )


def lifecycle(project, services):
    timings = project.report["timings"]
    events = project.report["lifecycle"]

    def event(name, before, after, ms):
        events.append(dict(operation=name, before=before, after=after, duration_ms=ms))

    start = monotonic()
    project.compose(
        "up", "-d", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "35"
    )
    for n, r in services.items():
        require(project.service_id(n) == r["cid"], "unexpected recreation")
    timings["repeat_up_ms"] = elapsed(start)
    name = next(iter(services))
    mode = cfg.target(name)
    original = services[name]["cid"]
    peers = {
        n: runtime.state(project, r["cid"], "{{.State.StartedAt}}")
        for n, r in services.items()
        if n != name
    }
    t = monotonic()
    project.compose("stop", name)
    duration = elapsed(t)
    stopped(project, original, services[name]["url"])
    event("stop", original, original, duration)
    for peer in peers:
        with httpx.Client(base_url=services[peer]["url"], trust_env=False) as c:
            require(runtime.ready(c), "peer lost")
    quota_start = None
    for action in ("start", "restart", "recreate"):
        t = monotonic()
        if action == "recreate":
            project.compose(
                "up",
                "--no-build",
                "--pull",
                "never",
                "--force-recreate",
                "--no-deps",
                "-d",
                name,
            )
        else:
            project.compose(action, name)
        cid = project.service_id(name)
        require((cid != original) == (action == "recreate"), "container identity")
        current = ready(project, cid, t)
        timings[action + "_ms"] = elapsed(t)
        event(action, original, cid, timings[action + "_ms"])
        ip = cfg.inspect_service(project, name, cid, process=True)
        if action == "recreate":
            internal(project, mode, ip, False)
            with httpx.Client(base_url=current["url"], trust_env=False, timeout=8) as c:
                replacement_probe(c, project.keys, mode)
        if action in ("start", "restart"):
            suite = parity.Suite(project.keys, mode=mode)
            with httpx.Client(base_url=current["url"], trust_env=False, timeout=8) as c:
                if action == "start":
                    quota_start = monotonic()
                suite.post(
                    c, "fresh", parity.payload(), 200, "SYNTHETIC_CHAT", parity.ALLOW, "restart"
                )
                suite.post(
                    c, "limited", parity.payload(), 429, "rate_limit_exceeded", who="restart"
                )
        if action == "restart":
            project.report["quota_elapsed_ms"] = elapsed(quota_start)
        if action == "start":
            for peer in peers:
                with httpx.Client(base_url=services[peer]["url"], trust_env=False) as c:
                    parity.Suite(project.keys, mode=cfg.target(peer)).post(
                        c,
                        "independent",
                        parity.payload(),
                        200,
                        "SYNTHETIC_CHAT",
                        parity.ALLOW,
                        "restart",
                    )
    for n, since in peers.items():
        with httpx.Client(base_url=services[n]["url"], trust_env=False, timeout=8) as c:
            require(runtime.ready(c), "peer unavailable after replacement")
        require(
            project.service_id(n) == services[n]["cid"]
            and runtime.state(project, services[n]["cid"], "{{.State.StartedAt}}") == since,
            "peer changed",
        )
    project.report["peers_unchanged"] = list(peers)
    project.report["replacement"] = dict(**current, service=name)
    return {**services, name: current}


def exercise(project, selection, number, full, cycle):
    running = start_services(project, selection)
    if full:
        for name, row in running.items():
            contracts(project, cfg.target(name), row, number)
    if cycle:
        running = lifecycle(project, running)
    if not full:
        traffic(project, running)
    start = monotonic()
    project.compose("stop")
    project.report["timings"]["stop_ms"] = elapsed(start)
    project.report["exit_codes"] = {
        n: stopped(project, r["cid"], r["url"]) for n, r in running.items()
    }
