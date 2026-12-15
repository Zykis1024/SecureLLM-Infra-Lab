"""No internet or real key required. Exercise both HTTP boundaries and accounting."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock

import httpx
import pytest

from app import budget, deepseek
from app.budget import YUAN, Exhausted, Ledger, Usage
from app.deepseek import Provider, Unavailable
from app.deepseek_protocol import LIMIT
from app.observability.request_context import CHAT
from app.schemas import Message
from scripts.ops import deepseek_fixture as fake
from tests.identities import regression, regression_app

FLASH = "deepseek-flash"
TURN = Message(role="user", content="hello")
pytestmark = pytest.mark.anyio


@pytest.fixture
def ledger(tmp_path):
    return Ledger(tmp_path / "budget.db")


def client(provider=None, audit=None):
    app = regression_app(
        provider=provider,
        metrics_enabled=True,
        audit_sink=audit.append if audit is not None else lambda _: None,
    )
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://local",
        headers=regression.headers(),
    )


def request(text="hello", stream=False, model=FLASH):
    return dict(model=model, messages=[dict(role="user", content=text)], stream=stream)


def service(ledger):
    return Provider(ledger, transport=httpx.ASGITransport(app=fake.app))


def response():
    return dict(
        choices=[
            dict(index=0, finish_reason="stop", message=dict(role="assistant", content="ok"))
        ],
        usage=dict(fake.USAGE),
    )


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize(
    ("text", "expected", "status"),
    [
        ("hello", "Hello from fixture", 200),
        ("demo@example.com", "masked upstream", 200),
        ("redact", "[EMAIL]", 200),
        ("policy", "output_policy_blocked", 403),
        ("[DEMO_BLOCK]", "input_policy_blocked", 403),
        ("throttle", "model_throttled", 503),
    ],
)
async def test_full_path(ledger, stream, text, expected, status):
    audit = []
    provider = service(ledger)
    async with client(provider, audit) as c:
        r = await c.post(CHAT, json=request(text, stream))
        assert r.status_code == status and expected in r.text
        if stream and status == 200:
            assert r.headers["content-type"].startswith("text/event-stream")
            assert r.text.endswith("data: [DONE]\n\n")
            chunks = [
                json.loads(line[6:])
                for line in r.text.splitlines()
                if line.startswith("data: {")
            ]
            assert chunks[-1]["usage"]["total_tokens"] == 14
            assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
        elif status == 200:
            assert r.json()["usage"]["total_tokens"] == 14
        else:
            assert "[DONE]" not in r.text
        metrics = (await c.get("/metrics")).text
        all_text = r.text + metrics + str(audit)
        regression.check_private(all_text)
        assert all(
            s not in all_text
            for s in (
                "demo@example.com",
                "[DEMO_OUTPUT_BLOCK]",
                "private-trace",
                "fixture-only",
            )
        )
        assert f'="{text}"' not in metrics
        assert provider.totals["calls"] == int(text != "[DEMO_BLOCK]")
        assert ledger.snapshot()[0] == (0 if text in ("throttle", "[DEMO_BLOCK]") else 48080)
        assert "securellm_llm_daily_remaining_yuan{" in metrics


@pytest.mark.parametrize("model", [FLASH, "deepseek-v4-pro"])
async def test_explicit_enablement(model):
    async with client() as c:
        spec = (await c.get("/openapi.json")).json()
        assert model not in json.dumps(spec)
        assert (
            "text/event-stream"
            not in spec["paths"][CHAT]["post"]["responses"]["200"]["content"]
        )
        r = await c.post(CHAT, json=request(model=model))
        assert (
            r.status_code == 422
            and r.json()["error"]["message"] == "Only model 'mock' is supported."
        )
        r = await c.post(CHAT, json=request(stream=True, model="mock"))
        assert (
            r.status_code == 422
            and r.json()["error"]["message"] == "Only stream=false is supported."
        )


async def test_no_fallback_or_bad_model(ledger):
    p = service(ledger)
    async with client(p) as c:
        spec = (await c.get("/openapi.json")).text
        assert FLASH in spec and "deepseek-v4-pro" not in spec and "text/event-stream" in spec
        r = await c.post(CHAT, json=request(model="mock"))
        assert r.json()["choices"][0]["message"]["content"] == "Mock: hello"
        assert "usage" not in r.json()
        assert (await c.post(CHAT, json=request(model="deepseek-v4-pro"))).status_code == 422
    assert p.totals["calls"] == 0


async def test_cloud_wire_contract_without_network(ledger):
    def handle(r):
        assert str(r.url) == deepseek.ENDPOINT
        assert r.headers["authorization"] == "Bearer synthetic"
        obj = json.loads(r.content)
        assert obj["model"] == "deepseek-v4-pro" and obj["max_tokens"] == 512
        assert obj["thinking"] == {"type": "disabled"}
        assert obj["messages"] == [dict(role="user", content="[EMAIL]")]
        return httpx.Response(200, json=response())

    p = Provider(
        ledger, key="synthetic", model="deepseek-v4-pro", transport=httpx.MockTransport(handle)
    )
    async with client(p) as c:
        assert (
            await c.post(CHAT, json=request("a@example.org", model=p.model))
        ).status_code == 200
        assert "synthetic" not in (await c.get("/metrics")).text
    assert ledger.snapshot()[0] == 180600


@pytest.mark.parametrize("code", [301, 400, 401, 402, 429, 500, 503])
async def test_failures_do_not_replay(ledger, code):
    handler = AsyncMock(return_value=httpx.Response(code, text="upstream detail"))
    p = Provider(ledger, transport=httpx.MockTransport(handler))
    async with client(p) as c:
        r = await c.post(CHAT, json=request())
        assert r.status_code == 503 and "upstream detail" not in r.text
    assert handler.await_count == 1 and (ledger.snapshot()[0] == 0) == (code in (401, 402, 429))


@pytest.mark.parametrize(
    "exc,count,status",
    [
        (httpx.ConnectTimeout, 2, 504),
        (httpx.ConnectError, 2, 502),
        (httpx.ReadTimeout, 1, 504),
        (httpx.WriteError, 1, 502),
    ],
)
async def test_retries_only_before_send(ledger, exc, count, status):
    handler = AsyncMock(side_effect=exc("internal"))
    p = Provider(ledger, transport=httpx.MockTransport(handler))
    async with client(p) as c:
        r = await c.post(CHAT, json=request())
        assert r.status_code == status and "internal" not in r.text
    assert handler.await_count == count and p.active == 0
    assert (ledger.snapshot()[0] == 0) == (count == 2)


async def test_connect_recovery(ledger):
    handler = AsyncMock(
        side_effect=[httpx.ConnectError("connect"), httpx.Response(200, json=response())]
    )
    p = Provider(ledger, transport=httpx.MockTransport(handler))
    assert (await p.complete([TURN], False)).content == "ok"
    assert p.totals["retries"] == 1 and ledger.snapshot()[0] == 48080


@pytest.mark.parametrize(
    "bad", ["total", "negative", "missing", "bool", "cache", "empty", "tool", "size"]
)
async def test_untrusted_json(ledger, bad):
    obj = response()
    row = obj["usage"]
    if bad == "total":
        row["total_tokens"] = 0
    if bad == "negative":
        row["completion_tokens"] = -1
    if bad == "missing":
        del obj["usage"]
    if bad == "bool":
        row["prompt_tokens"] = False
    if bad == "cache":
        row["prompt_cache_hit_tokens"] = 11
    if bad == "empty":
        obj["choices"][0]["message"]["content"] = " "
    if bad == "tool":
        obj["choices"][0]["finish_reason"] = "tool_calls"
    if bad == "size":
        obj["choices"][0]["message"]["content"] = "x" * LIMIT
    p = Provider(ledger, transport=httpx.MockTransport(lambda _: httpx.Response(200, json=obj)))
    async with client(p) as c:
        assert (await c.post(CHAT, json=request())).status_code == 502
    assert ledger.snapshot()[0] > 0


@pytest.mark.parametrize(
    "tail", ["", "data: [DONE]\n\n", "data: {bad}\n\n", "event: error\n\n"]
)
async def test_truncated_sse_cannot_leak(ledger, tail):
    body = 'data: {"choices":[{"index":0,"delta":{"content":"private"}}]}\n\n' + tail

    def handler(_):
        return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})

    async with client(Provider(ledger, transport=httpx.MockTransport(handler))) as c:
        r = await c.post(CHAT, json=request(stream=True))
        assert r.status_code == 502 and "private" not in r.text


async def test_breaker_and_recovery(ledger, monkeypatch):
    p = service(ledger)
    for _ in range(3):
        with pytest.raises(Unavailable):
            await p.complete([Message(role="user", content="throttle")], False)
    with pytest.raises(Unavailable, match="circuit"):
        await p.complete([TURN], False)
    monkeypatch.setattr(deepseek, "monotonic", lambda: p.until + 1)
    await p.complete([TURN], False)
    assert p.failures == 0 and p.until == 0


async def test_concurrency_cancel(ledger):
    entered = asyncio.Event()

    async def block(*args):
        if p.active == 2:
            entered.set()
        await asyncio.Event().wait()

    p = service(ledger)
    p.exchange = block
    jobs = [asyncio.create_task(p.complete([TURN], False)) for _ in range(2)]
    await asyncio.wait_for(entered.wait(), 1)
    with pytest.raises(Unavailable, match="busy"):
        await p.complete([TURN], False)
    for job in jobs:
        job.cancel()
    await asyncio.gather(*jobs, return_exceptions=True)
    assert p.active == 0 and ledger.snapshot()[0] > 0


def test_atomic_persistent_budget(tmp_path):
    path = tmp_path / "db"
    ledger = Ledger(path, daily=100, total=130)

    def reserve(_):
        try:
            return ledger.reserve(30)
        except Exhausted:
            return None

    with ThreadPoolExecutor(4) as pool:
        ids = [x for x in pool.map(reserve, range(10)) if x]
    assert len(ids) == 3 and ledger.snapshot() == (90, 10, 40)
    ledger.settle(ids[0], 10)
    with pytest.raises(ValueError):
        ledger.settle(ids[0], 0)
    assert Ledger(path, 100, 130).snapshot() == (70, 30, 60)


def test_day_and_lifetime(ledger, monkeypatch):
    ledger.reserve(YUAN)
    with pytest.raises(Exhausted):
        ledger.reserve(1)
    monkeypatch.setattr(budget, "today", lambda: "2099-03-03")
    assert ledger.snapshot() == (0, YUAN, 9 * YUAN)
    assert Usage(10, 4, 2).cost(FLASH) == 48080


async def test_reject_before_payment(ledger):
    p = service(ledger)
    ledger.reserve(YUAN)
    async with client(p) as c:
        assert (await c.post(CHAT, json=request())).status_code == 503
        obj = request("x" * 4096)
        obj["messages"] *= 6
        assert (await c.post(CHAT, json=obj)).status_code == 422
    assert p.totals["calls"] == 0


@pytest.mark.parametrize("var", ["CI", "GITHUB_ACTIONS"])
def test_ci_disabled(var):
    assert deepseek.configured({}) is None
    with pytest.raises(ValueError):
        deepseek.configured({"SECURELLM_PROVIDER": "deepseek", var: "true"})


def test_local_key_config(tmp_path):
    key = tmp_path / "test"
    key.write_text("synthetic" * 3)
    cfg = dict(
        SECURELLM_PROVIDER="deepseek",
        DEEPSEEK_API_KEY_FILE=str(key),
        SECURELLM_BUDGET_DB=str(tmp_path / "db"),
    )
    assert deepseek.configured(cfg).model == FLASH
    with pytest.raises(ValueError):
        deepseek.configured(cfg | {"SECURELLM_DEEPSEEK_MODEL": "other"})


def test_local_server_lifecycle(monkeypatch, tmp_path, ledger):
    import uvicorn

    from scripts.ops import deepseek_local

    monkeypatch.setattr(deepseek_local, "HOME", tmp_path)
    backend = service(ledger)
    monkeypatch.setattr(deepseek_local, "provider", lambda: backend)
    path = tmp_path / "gateway.key"

    def check_server(app, *, host, port, access_log):
        assert (host, port, access_log) == ("127.0.0.1", 8017, False)
        assert path.stat().st_mode & 0o777 == 0o600
        asyncio.run(check_requests(app))
        raise RuntimeError("server stopped")

    async def check_requests(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://local"
        ) as c:
            assert (await c.post(CHAT, json=request())).status_code == 401
            headers = {"Authorization": "Bearer " + path.read_text()}
            assert (
                await c.post(CHAT, headers=headers, json=request(model="mock"))
            ).status_code == 200
            assert backend.totals["calls"] == 0
            assert (await c.post(CHAT, headers=headers, json=request())).status_code == 200
            assert backend.totals["calls"] == 1

    monkeypatch.setattr(uvicorn, "run", check_server)
    with pytest.raises(RuntimeError, match="server stopped"):
        deepseek_local.serve()
    assert not path.exists()
    path.write_text("existing")
    with pytest.raises(FileExistsError):
        deepseek_local.serve()
    assert path.read_text() == "existing"


def test_archive():
    from pathlib import Path

    from scripts.ops.core import Failure
    from scripts.ops.deepseek_lab import digest, verify

    source = Path("experiments/phase-7")
    preview = json.loads((source / "preview.json").read_text())
    data = preview["data"]
    assert digest(data) == preview["sha256"]
    assert verify(data) == preview["summary"]
    data["kind"]["native"]["statuses"][0] = 500
    with pytest.raises(Failure):
        verify(data)
    live = json.loads((source / "flash.json").read_text())
    assert [x["stream"] for x in live["requests"]] == [False, True]
    total = 0
    for record in live["requests"]:
        usage = record["usage"].copy()
        assert usage.pop("total_tokens") == usage["prompt_tokens"] + usage["completion_tokens"]
        total += Usage(**usage).cost(live["provider"])
    assert total / YUAN == live["peak_estimate_yuan"]
