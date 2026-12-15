"""Fixed local targets. Executed from a separate unprivileged client container."""

import json
import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path
from threading import Barrier
from urllib.parse import urlencode

MODES = ("native", "hybrid")
GRAFANA = "grafana:3000"
PROM = "prometheus:9090"
PROXY = "/api/datasources/proxy/uid/securellm-prom/api/v1/"
BOARD = "/api/dashboards/uid/securellm"
MARKERS = (
    ("[DEMO_BLOCK]", 403),
    ("[DEMO_OUTPUT_BLOCK]", 403),
    ("demo@example.com", 200),
)
REQUESTS = 80
LEVELS = (1, 4, 8)
ROUNDS = 3


def check(ok, step):
    if not ok:
        raise ValueError(step)


def get(host, path):
    connection = HTTPConnection(host, timeout=4)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        check(response.status == 200, "GET " + path.split("?")[0])
        return json.load(response)
    finally:
        connection.close()


def query(expr, proxy=False):
    host, path = (GRAFANA, PROXY) if proxy else (PROM, "/api/v1/")
    data = get(host, path + "query?" + urlencode({"query": expr}))
    check(data["status"] == "success", "PromQL")
    return data["data"]["result"]


def vector(expr):
    rows = query(expr)
    result = {r["metric"]["mode"]: float(r["value"][1]) for r in rows}
    check(len(result) == len(rows), "duplicate target")
    return result


def wait(fn, timeout=45):
    deadline = time.monotonic() + timeout
    while True:
        try:
            if value := fn():
                return value
        except (OSError, ValueError, KeyError):
            pass
        if time.monotonic() >= deadline:
            raise TimeoutError(fn.__name__)
        time.sleep(1)


def ready():
    if vector('up{job="gateway"}') != dict.fromkeys(MODES, 1):
        return False
    local = json.loads(Path("/dashboard.json").read_text())
    remote = get(GRAFANA, BOARD)["dashboard"]
    check(remote["uid"] == local["uid"], "board")
    check(get(GRAFANA, "/api/health")["database"] == "ok", "database")
    panels = {p["id"]: p["targets"][0] for p in remote["panels"]}
    check(len(panels) == len(local["panels"]) == 14, "panel count")
    for panel in local["panels"]:
        target = panels[panel["id"]]
        check(target["expr"] == panel["targets"][0]["expr"], "provisioned expression")
        check(target["datasource"]["uid"] == "securellm-prom", "provisioned datasource")
    check(len(query('up{job="gateway"}', True)) == 2, "proxy")
    return panels


def post(conn, key, text):
    data = json.dumps({"messages": [{"role": "user", "content": text}]})
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + key}
    t0 = time.perf_counter_ns()
    conn.request("POST", "/v1/chat/completions", data, headers)
    result = conn.getresponse()
    body = result.read()
    ns = time.perf_counter_ns() - t0
    if result.status == 200 and text == "sample":
        check(
            json.loads(body)["choices"][0]["message"]["content"] == "Mock: sample",
            "unexpected reply",
        )
    return result.status, ns


def batch(mode, key, workers, size):
    start = Barrier(workers + 1, timeout=10)

    def client():
        conn = HTTPConnection(mode, 8000, timeout=5)
        try:
            start.wait()
            return [post(conn, key, "sample") for _ in range(size // workers)]
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(client) for _ in range(workers)]
        t0 = time.perf_counter_ns()
        start.wait()
        samples = [sample for f in futures for sample in f.result()]
        return dict(
            mode=mode, workers=workers, wall_ns=time.perf_counter_ns() - t0, samples=samples
        )


def rule():
    groups = get(PROM, "/api/v1/rules")["data"]["groups"]
    rows = {r["name"]: r for g in groups for r in g["rules"]}
    check(
        set(rows) == {"GatewayUnavailable", "GatewayServerErrors", "PolicyBurst"}, "alert rules"
    )
    check(all(r["health"] == "ok" for r in rows.values()), "rule errors")
    check(
        all(rows[k]["state"] == "inactive" for k in rows if k != "PolicyBurst"),
        "gateway unhealthy",
    )
    return rows["PolicyBurst"]


def idle():
    return rule()["state"] == "inactive"


def firing():
    alerts = rule()["alerts"]
    return sorted(a["labels"]["mode"] for a in alerts if a["state"] == "firing") == sorted(
        MODES
    )


def counters():
    return {
        name: vector("sum by(mode) (" + expr + ")")
        for name, expr in {
            "ok": 'securellm_requests_total{result="2xx"}',
            "rejected": 'securellm_requests_total{result="4xx"}',
            "failures": 'securellm_requests_total{result=~"5xx|aborted|3xx"}',
            "histogram": "securellm_request_duration_seconds_count",
            "blocks": 'securellm_policy_hits_total{action="BLOCK"}',
            "masks": 'securellm_policy_hits_total{action="MASK"}',
            "nemo": 'securellm_policy_hits_total{engine="nemo"}',
        }.items()
    }


def benchmark(key):
    panels = wait(ready, 100)
    wait(idle)

    # A stable baseline must precede the burst even on a cold start.
    def baseline():
        counts = vector('count_over_time(up{job="gateway"}[15s])')
        return all(counts.get(m, 0) >= 2 for m in MODES)

    wait(baseline)
    before = counters()
    start = time.time()
    warmup = [batch(m, key, 1, 8) for m in MODES]
    runs = []
    for i in range(ROUNDS):
        for n in LEVELS:
            for mode in MODES if i % 2 == 0 else MODES[::-1]:
                runs.append(batch(mode, key, n, REQUESTS))
    policy = {}
    for mode in MODES:
        conn = HTTPConnection(mode, 8000, timeout=5)
        try:
            cases = list(MARKERS) * 2
            if mode == "hybrid":
                cases.append(("[DEMO_NEMO_INPUT_BLOCK]", 403))
            policy[mode] = [post(conn, key, text) for text, _ in cases]
        finally:
            conn.close()
    wait(firing, 18)
    fired = time.time()
    values = {}
    for pid, target in panels.items():
        rows = query(target["expr"], True)
        out = {m: [] for m in MODES}
        for row in rows:
            value = float(row["value"][1])
            check(math.isfinite(value), "nonfinite panel " + str(pid))
            out[row["metric"]["mode"]].append(value)
        check(all(out.values()), "no panel samples " + str(pid))
        values[str(pid)] = out
    wait(idle, 35)
    return dict(
        start=start,
        fired=fired,
        resolved=time.time(),
        warmup=warmup,
        runs=runs,
        policy=policy,
        before=before,
        after=counters(),
        panels=values,
        recovered=not query('ALERTS{alertstate="firing",alertname="PolicyBurst"}'),
    )


if __name__ == "__main__":
    if sys.argv[1] == "status":
        print(json.dumps({"targets": list(MODES), "panels": len(wait(ready, 100))}))
    else:
        print(json.dumps(benchmark(sys.stdin.readline().strip()), allow_nan=False))
