"""Live local acceptance. Shared by gateway targets and profiles."""

import csv
import re
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep
from uuid import uuid4

import httpx

from app.access.config import LIMIT, REGISTRY
from app.security.pipeline import MODE
from scripts.docker.native import require
from scripts.docker.parity import ALLOW, WINDOW, Suite, compare, host, identities, payload
from scripts.docker.probe import released


def until(check, seconds=20):
    deadline = monotonic() + seconds
    while monotonic() < deadline:
        if check():
            return
        sleep(0.1)
    raise TimeoutError("readiness")


def ready(client):
    try:
        r = client.get("/health", timeout=1)
        return r.status_code == 200 and r.json() == {"status": "ok"}
    except httpx.TransportError:
        return False


def size(text):
    value, unit = re.fullmatch(r"([\d.]+)\s*([A-Za-z]+)", text.strip()).groups()
    power = ("B", "kB", "MB", "GB", "TB").index(unit.replace("Ki", "k").replace("i", ""))
    return round(float(value) * (1024 if "i" in unit else 1000) ** power)


def sample(lab, cid, stage):
    fmt = "{{.CPUPerc}}|{{.MemUsage}}|{{.NetIO}}|{{.BlockIO}}|{{.PIDs}}"
    line = lab.docker("stats", "--no-stream", "--format", fmt, cid)
    cpu, mem, net, block, pids = line.split("|")
    usage, limit = map(size, mem.split("/"))
    rx, tx = map(size, net.split("/"))
    read, write = map(size, block.split("/"))
    return dict(
        run_id=lab.run_id,
        observation_stage=stage,
        cpu_percent=float(cpu.strip("%")),
        memory_usage_bytes=usage,
        memory_limit_bytes=limit,
        network_rx_bytes=rx,
        network_tx_bytes=tx,
        block_read_bytes=read,
        block_write_bytes=write,
        pids=int(pids),
    )


def export(path, rows):
    with path.open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def create(lab, image, settings, publish=True):
    options = ["-p", "127.0.0.1::8000"] if publish else ["--network=none"]
    if lab.profile:
        options = lab.policy.options(lab.target, lab.profile, publish)
    else:
        options.extend(["--pull=never", "--memory", "1g", "--cpus", "1"])
    for key in settings:
        options.extend(["-e", key])
    cid = lab.docker(
        "create",
        "--label",
        lab.label,
        "--name",
        lab.target + "-" + uuid4().hex,
        *options,
        image,
        env=settings,
    )
    require(bool(re.fullmatch("[a-f0-9]{64}", cid)), "invalid container id")
    return cid


def state(lab, cid, fmt):
    return lab.docker("container", "inspect", "--format", fmt, cid)


def start(lab, cid, t0):
    d = lab.docker
    d("start", cid)
    assert state(
        lab,
        cid,
        "{{.State.Running}} {{len .Mounts}} {{.HostConfig.Privileged}}"
        " {{.State.Health.Status}}",
    ) in ("true 0 false starting", "true 0 false healthy")
    timing = {"container_running_ms": elapsed(t0)}
    port = int(re.fullmatch(r"127\.0\.0\.1:(\d+)", d("port", cid, "8000/tcp"))[1])
    url = f"http://127.0.0.1:{port}"
    with httpx.Client(base_url=url, trust_env=False) as client:
        until(lambda: ready(client))
        timing["http_ready_ms"] = elapsed(t0)
        until(lambda: state(lab, cid, "{{.State.Health.Status}}") == "healthy")
        timing["docker_healthy_ms"] = elapsed(t0)
    if lab.profile:
        lab.verify(cid)
    return url, port, timing


def elapsed(t0):
    return round(1000 * (monotonic() - t0), 3)


def logs(lab, cid):
    # Docker separates stdout (structured events) and stderr (Uvicorn).
    stdout = lab.docker("logs", cid)
    both = lab.docker("logs", cid, both=True)
    return stdout, both.removeprefix(stdout)


def stop(lab, cid, port, suite):
    stopping = monotonic()
    lab.docker("stop", "-t", str(lab.stop_seconds), cid, timeout=lab.stop_seconds + 10)
    suite.stop_ms = elapsed(stopping)
    result = state(lab, cid, "{{.State.Status}} {{.State.OOMKilled}} {{.State.ExitCode}}")
    assert result in ("exited false 0", "exited false 143")
    stdout, err = logs(lab, cid)
    assert "Application shutdown complete" in err and "Traceback" not in err
    assert released(port) == 0
    suite.audit(stdout, err)
    return int(result.split()[-1])


def bad_configs(lab, image):
    keys = identities()
    valid = keys.settings()
    rows = []
    for name, settings, reason in (
        ("absent", {}, "auth_config_missing"),
        ("empty", {REGISTRY: "{}"}, "auth_registry_empty"),
        ("malformed", {REGISTRY: "{"}, "auth_config_invalid"),
        ("invalid-limit", {**valid, LIMIT: "0"}, "rate_limit_config_invalid"),
        (
            ("hybrid", {**valid, MODE: "hybrid"}, "nemo_dependency_missing")
            if lab.target == "native"
            else ("mode", {**valid, MODE: "invalid"}, "guardrails_mode_invalid")
        ),
    ):
        t0 = monotonic()
        cid = create(lab, image, settings, False)
        lab.docker("start", cid)
        code = int(lab.docker("wait", cid, timeout=20))
        both = lab.docker("logs", cid, both=True)
        keys.check_private(both)
        assert code != 0 and reason in both and "Application startup complete" not in both
        assert state(lab, cid, "{{.State.OOMKilled}}") == "false"
        lab.docker("rm", cid)
        rows.append(
            dict(
                case=name,
                status="PASS",
                expected=reason,
                observed=reason,
                duration_ms=elapsed(t0),
                exit_code=code,
            )
        )
        print("[PASS]", name, reason, code, flush=True)
    return rows


def lifecycle(lab, image):
    keys = identities()
    suite = Suite(keys, window=180, mode=lab.target)
    t0 = monotonic()
    cid = create(lab, image, keys.settings(limit=1, window=180))
    created = elapsed(t0)
    url, port, timing = start(lab, cid, t0)
    stats = [sample(lab, cid, "idle")]
    with httpx.Client(base_url=url, trust_env=False) as c, ThreadPoolExecutor(1) as pool:
        during = pool.submit(sample, lab, cid, "during")
        for n in range(10):
            suite.post(c, f"ordinary-{n}", payload(), 200, "SYNTHETIC_CHAT", ALLOW)
            sleep(0.18)
        stats.append(during.result())
        stats.append(sample(lab, cid, "after"))
        before = monotonic()
        suite.post(c, "first", payload(), 200, "SYNTHETIC_CHAT", ALLOW, "restart")
        suite.post(c, "exhausted", payload(), 429, "rate_limit_exceeded", who="restart")
    code = stop(lab, cid, port, suite)
    timing["stop_ms"] = suite.stop_ms
    url, port, restart = start(lab, cid, monotonic())
    with httpx.Client(base_url=url, trust_env=False) as c:
        suite.post(c, "after-restart", payload(), 200, "SYNTHETIC_CHAT", ALLOW, "restart")
        assert monotonic() - before < 180
    restart["exit_code"] = stop(lab, cid, port, suite)
    lab.docker("rm", cid)
    restart["stop_ms"] = suite.stop_ms
    return dict(create_ms=created, **timing, exit_code=code), restart, stats, suite.timings


def validate(lab, image):
    rounds = []
    rows = []
    requests = []
    for n in (1, 2):
        keys = identities()
        baseline = host(keys, lab.target)
        suite = Suite(keys, mode=lab.target)
        t0 = monotonic()
        cid = create(lab, image, keys.settings(limit=1, window=WINDOW))
        created = elapsed(t0)
        url, port, timing = start(lab, cid, t0)
        with httpx.Client(base_url=url, trust_env=False) as client:
            suite.run(client)
        code = stop(lab, cid, port, suite)
        lab.docker("rm", cid)
        rows.append(dict(create_ms=created, **timing, stop_ms=suite.stop_ms, exit_code=code))
        result = compare(baseline, suite.records)
        assert result["total"] == (24 if lab.target == "hybrid" else 22)
        rounds.append(dict(round=n, **result))
        requests.append(suite.timings)
        lab.save(
            "behavior-parity",
            dict(
                version=1,
                mode=lab.target,
                image_id=image,
                limit=1,
                window_seconds=WINDOW,
                rounds=rounds,
            ),
        )
        print(
            "Round",
            n,
            result["matches"],
            "/",
            result["total"],
            result["differences"],
            flush=True,
        )
    extra, restart, stats, traffic = lifecycle(lab, image)
    rows.append(extra)
    for n, row in enumerate(rows, 1):
        row.update(run_id=f"{lab.run_id}-{n}", image_id=image, status="PASS", oom_killed=False)
    export(lab.out / "startup-measurements.csv", rows)
    export(lab.out / "resource-observations.csv", stats)
    errors = bad_configs(lab, image)
    assert not lab.owned()
    lab.save(
        "application-validation",
        dict(
            image_id=image,
            rounds=requests,
            invalid_config=errors,
            lifecycle=traffic,
            restart=restart,
            quota_reset_within_180s=True,
            containers_remaining=0,
            ports_released=True,
            mounts=0,
        ),
    )
    assert all(not r["differences"] for r in rounds)
    print("[PASS] restart, port release, recreation, audit and privacy checks")
