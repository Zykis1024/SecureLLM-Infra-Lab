"""Contracts for instrumentation, live checks and the local experiment."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
import yaml

from app.observability.metrics import BUCKETS, Metrics
from app.observability.request_context import CHAT
from app.security.policies import Action
from scripts.ops import obs_probe, obs_record
from scripts.ops import observability as lab
from scripts.ops.core import Failure
from tests.identities import regression, regression_app

DATA = Path("experiments/phase-6/preview.json")


def client(**kw):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=regression_app(**kw)), base_url="http://lab"
    )


def body(text):
    return {"messages": [{"role": "user", "content": text}]}


@pytest.mark.anyio
@pytest.mark.parametrize("active", [True, False])
async def test_exposure_and_isolation(active):
    async with client(metrics_enabled=active) as c:
        assert "/metrics" not in (await c.get("/openapi.json")).json()["paths"]
        await c.get("/health")
        await c.get("/not-a-chat")
        response = await c.get("/metrics")
        assert response.status_code == (200 if active else 404)
        if active:
            assert response.headers["content-type"].startswith("text/plain; version=0.0.4")
            assert "securellm_request_duration_seconds_count 0\n" in response.text
            assert response.text.endswith("\n")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("text", "code", "stage", "action"),
    [
        ("hello", 200, None, None),
        ("[DEMO_BLOCK]", 403, "INPUT", "BLOCK"),
        ("[DEMO_OUTPUT_BLOCK]", 403, "OUTPUT", "BLOCK"),
        ("test@example.com", 200, "INPUT", "MASK"),
    ],
)
async def test_policy_and_no_identifiers(text, code, stage, action):
    async with client(metrics_enabled=True) as c:
        r = await c.post(CHAT, json=body(text), headers=regression.headers())
        assert r.status_code == code
        lines = (await c.get("/metrics")).text
        assert f'securellm_requests_total{{result="{code // 100}xx"}} 1\n' in lines
        assert "securellm_in_flight 0\n" in lines
        assert "securellm_request_duration_seconds_count 1\n" in lines
        assert all(s not in lines for s in (text, r.headers["x-request-id"], "client-a"))
        regression.check_private(lines)
        hits = [
            s
            for s in lines.splitlines()
            if s.startswith("securellm_policy_hits_total") and s.endswith(" 1")
        ]
        assert len(hits) == int(bool(action))
        if action:
            assert f'stage="{stage}",engine="native",action="{action}"' in hits[0]


@pytest.mark.anyio
async def test_invalid_and_unavailable():
    adapter = AsyncMock()
    adapter.complete.side_effect = RuntimeError("not a label")
    async with client(adapter=adapter, metrics_enabled=True) as c:
        assert (await c.post(CHAT)).status_code == 401
        assert (await c.post(CHAT, headers=regression.headers(), json={})).status_code == 422
        r = await c.post(CHAT, headers=regression.headers(), json=body("ok"))
        assert r.status_code >= 500
        text = (await c.get("/metrics")).text
        assert 'result="4xx"} 2\n' in text and 'result="5xx"} 1\n' in text
        assert "not a label" not in text


@pytest.mark.anyio
async def test_cancellation_balances_gauge():
    entered = asyncio.Event()

    async def pending(messages):
        entered.set()
        await asyncio.Event().wait()

    adapter = AsyncMock()
    adapter.complete.side_effect = pending
    async with client(adapter=adapter, metrics_enabled=True) as c:
        t = asyncio.create_task(c.post(CHAT, headers=regression.headers(), json=body("ok")))
        await asyncio.wait_for(entered.wait(), 2)
        assert "securellm_in_flight 1\n" in (await c.get("/metrics")).text
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t
        text = (await c.get("/metrics")).text
        assert "securellm_in_flight 0\n" in text
        assert 'result="aborted"} 1\n' in text


def test_threaded_histogram():
    metrics = Metrics()

    def work(x):
        metrics.start()
        metrics.decision("INPUT", "nemo", Action.BLOCK)
        metrics.decision("invalid", "unknown", Action.BLOCK)
        metrics.finish(200, BUCKETS[x % len(BUCKETS)])

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(work, range(10 * len(BUCKETS))))
    text = metrics.scrape().body.decode()
    assert "unknown" not in text
    assert f'engine="nemo",action="BLOCK"}} {10 * len(BUCKETS)}\n' in text
    for i, b in enumerate(BUCKETS, 1):
        assert f'_bucket{{le="{b}"}} {10 * i}\n' in text
    assert f'_bucket{{le="+Inf"}} {10 * len(BUCKETS)}\n' in text


@pytest.mark.parametrize("states", [[], ["hybrid"], ["hybrid", "native"], ["native", "hybrid"]])
def test_both_modes_must_fire(monkeypatch, states):
    alerts = [dict(state="firing", labels=dict(mode=m)) for m in states]
    monkeypatch.setattr(obs_probe, "rule", lambda: dict(alerts=alerts))
    assert obs_probe.firing() == (len(states) == 2)


def test_stack_boundaries():
    config = yaml.safe_load((lab.CONFIG / "compose.yaml").read_text())
    assert config["networks"]["metrics"]["internal"]
    assert set(config["services"]) == lab.SERVICES
    for name, service in config["services"].items():
        assert service["read_only"] and service["cap_drop"] == ["ALL"]
        if name == "grafana":
            assert len(service["ports"]) == 1 and service["ports"][0].startswith("127.0.0.1:")
            assert service["environment"]["GF_AUTH_ANONYMOUS_ORG_ROLE"] == "Viewer"
        else:
            assert "ports" not in service and service["networks"] == ["metrics"]
        if name in ("grafana", "prometheus"):
            assert service["image"] in lab.external()


@pytest.mark.parametrize("value", ["", "a" * 31, "A" * 32, "../../", "a" * 33])
def test_project_scope(value):
    with pytest.raises(Failure):
        lab.project({"id": value})


def test_archive():
    result = obs_record.verify(json.loads(DATA.read_bytes()))
    assert len(result["results"]) == 6
    assert result["requests"] == 1469 and result["panels"] == 14 and result["recovered"]


@pytest.mark.parametrize(
    "key",
    [
        "count",
        "latency",
        "code",
        "workers",
        "missing",
        "nan",
        "counter",
        "alert",
        "rss",
        "order",
        "summary",
        "sha",
        "source",
        "recovered",
    ],
)
def test_fail_closed(key):
    data = json.loads(DATA.read_bytes())
    r = data["raw"]
    row = r["runs"][0]
    panels = r["panels"]
    if key == "count":
        row["samples"].pop()
    elif key == "latency":
        row["samples"][0][1] = -1
    elif key == "code":
        row["samples"][0][0] = 503
    elif key == "workers":
        row["workers"] = 9
    elif key == "missing":
        panels.pop("9")
    elif key == "nan":
        panels["6"]["native"] = [float("nan")]
    elif key == "counter":
        r["after"]["histogram"]["native"] += 1
    elif key == "alert":
        panels["4"]["native"] = [0]
    elif key == "rss":
        panels["13"]["hybrid"] = [0]
    elif key == "order":
        r["resolved"] = r["fired"]
    elif key == "recovered":
        r["recovered"] = False
    elif key == "source":
        data["source"]["fingerprint"] = "other"
    elif key == "summary":
        data["summary"]["results"][0]["rps"] = 42
    else:
        data["sha256"] = "x"
    with pytest.raises(Failure):
        if key not in ("source", "summary", "sha"):
            obs_record.summarize(r)
        else:
            obs_record.verify(data)


@pytest.mark.parametrize(("q", "expected"), [(1, 1), (50, 10), (95, 19), (99, 20), (100, 20)])
def test_nearest_rank(q, expected):
    assert obs_record.percentile([i * 1_000_000 for i in range(20, 0, -1)], q) == expected
