"""Fixed synthetic requests for the local Compose network or disposable kind namespace."""

import http.client
import json
import math
import sys
import time
from contextlib import closing
from urllib.parse import urlencode

MODES = ("native", "hybrid")
MODEL = "deepseek-flash"


def check(valid):
    if not valid:
        raise ValueError("provider contract")


def get(host, path):
    with closing(http.client.HTTPConnection(host, timeout=6)) as conn:
        conn.request("GET", path)
        r = conn.getresponse()
        check(r.status == 200)
        return json.load(r)


def exercise(host, token):
    rows = []
    for prompt, stream, status, expected in [
        ("hello", False, 200, "Hello from fixture"),
        ("hello", True, 200, "Hello from fixture"),
        ("demo@example.com", False, 200, "masked upstream"),
        ("redact", True, 200, "[EMAIL]"),
        ("policy", True, 403, "output_policy_blocked"),
        ("[DEMO_BLOCK]", False, 403, "input_policy_blocked"),
        ("throttle", False, 503, "model_throttled"),
    ]:
        with closing(http.client.HTTPConnection(host, 8000, timeout=8)) as conn:
            body = dict(
                model=MODEL, messages=[dict(role="user", content=prompt)], stream=stream
            )
            conn.request(
                "POST",
                "/v1/chat/completions",
                json.dumps(body),
                {"Content-Type": "application/json", "Authorization": "Bearer " + token},
            )
            r = conn.getresponse()
            text = r.read().decode()
            check(r.status == status and expected in text and "private-trace" not in text)
            check("demo@example.com" not in text and "[DEMO_OUTPUT_BLOCK]" not in text)
            if status == 200:
                if stream:
                    check(text.endswith("data: [DONE]\n\n"))
                    record = json.loads(text.split("\n\n")[-3][6:])
                else:
                    record = json.loads(text)
                check(record["usage"]["total_tokens"] == 14)
            rows.append(r.status)
    with closing(http.client.HTTPConnection(host, 8000, timeout=4)) as conn:
        conn.request("GET", "/metrics")
        r = conn.getresponse()
        lines = r.read().decode().splitlines()
    metrics = {}
    for line in lines:
        if line.startswith("securellm_llm_"):
            check('backend="fixture"' in line)
            metrics[line.partition("{")[0].removeprefix("securellm_llm_")] = float(
                line.split()[-1]
            )
    check(metrics["input_tokens_total"] == 50 and metrics["output_tokens_total"] == 20)
    check(metrics["calls_total"] == 6 and metrics["failed_total"] == 1)
    check(math.isclose(metrics["estimated_yuan_total"], 0.0002404))
    return dict(statuses=rows, metrics=metrics)


def dashboard():
    host = "grafana:3000"
    board = get(host, "/api/dashboards/uid/sl-provider")["dashboard"]
    check(len(board["panels"]) == 12)
    rows = {}
    for panel in board["panels"]:
        target = panel["targets"][0]
        check(target["datasource"]["uid"] == "securellm-prom")
        path = "/api/datasources/proxy/uid/securellm-prom/api/v1/query?"
        result = get(host, path + urlencode({"query": target["expr"]}))["data"]["result"]
        values = {r["metric"]["mode"]: float(r["value"][1]) for r in result}
        check(len(result) == 2 and set(values) == set(MODES))
        check(all(math.isfinite(v) for v in values.values()))
        rows[str(panel["id"])] = values
    return rows


if __name__ == "__main__":
    payload = json.load(sys.stdin)
    prefix = "gateway-" if payload["kind"] else ""
    for i in range(10):
        try:
            check(get("probe:18080", "/health") == {"status": "ok"})
            for mode in MODES:
                check(get(prefix + mode + ":8000", "/health") == {"status": "ok"})
            break
        except OSError:
            if i == 9:
                raise
            time.sleep(1)
    data = {m: exercise(prefix + m, payload["keys"][m]) for m in MODES}
    if not prefix:
        for _ in range(12):
            panels = dashboard()
            if set(panels["1"].values()) == {6}:
                data["panels"] = panels
                break
            time.sleep(1)
        check("panels" in data)
    print(json.dumps(data, allow_nan=False))
