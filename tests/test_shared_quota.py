"""Default suite tests Redis boundaries without a daemon. Real Lua tests in deploy/quota."""

import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from redis.exceptions import RedisError

from app.access import shared, transactions
from app.access.config import load_access
from app.budget import Exhausted
from app.deepseek import Provider
from app.observability.request_context import CHAT
from app.schemas import Message
from scripts.ops import deepseek_fixture
from tests.identities import regression, regression_app

SETTINGS = load_access(regression.settings())
ENV = {
    "SECURELLM_QUOTA_BACKEND": "redis",
    "SECURELLM_REDIS_URL": "redis://redis:6379",
    "SECURELLM_QUOTA_NAMESPACE": "test-1",
}
TURN = Message(role="user", content="hello")
BODY = {"model": "deepseek-flash", "messages": [TURN.model_dump()]}
KEY = "opaque-key-397"
pytestmark = pytest.mark.anyio


@pytest.fixture
def quota():
    return shared.SharedQuota(AsyncMock(), SETTINGS, "test-1")


@pytest.mark.parametrize(
    "value",
    [
        {"SECURELLM_QUOTA_BACKEND": "unknown"},
        {"SECURELLM_QUOTA_NAMESPACE": "x}:bad"},
        {"SECURELLM_QUOTA_NAMESPACE": "a" * 49},
        {"SECURELLM_REDIS_URL": "redis://private:secret@host"},
        {"SECURELLM_REDIS_URL": "redis://host?password=secret"},
        {"SECURELLM_REDIS_URL": "redis://host/1"},
        {"SECURELLM_REDIS_URL": "redis://host:65536"},
        {"SECURELLM_REDIS_URL": "http://host"},
        {"SECURELLM_REDIS_PASSWORD_FILE": "secret"},
    ],
)
async def test_bad_config_never_falls_back(value):
    with pytest.raises(ValueError, match="^quota_configuration$"):
        shared.configured(SETTINGS, ENV | value)


async def test_explicit_backend_and_capacity():
    assert shared.configured(SETTINGS, {}) is None
    with pytest.raises(ValueError, match="quota_configuration"):
        shared.configured(load_access(regression.settings(1000, 1)), ENV)
    q = shared.configured(SETTINGS, ENV)
    assert q.prefix == "securellm:{test-1}:"
    await q.close()


@pytest.mark.parametrize("keys", [["x", "x"], [""], ["a" * 129], ["a b"], ["x/y"]])
async def test_keys_rejected_after_auth_before_body(quota, keys):
    events = []
    api = regression_app(limiter=quota, audit_sink=events.append)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=api), base_url="http://test"
    ) as http:
        headers = [("idempotency-key", x) for x in keys]
        assert (await http.post(CHAT, headers=headers)).status_code == 401
        r = await http.post(
            CHAT, headers=[*headers, *regression.headers().items()], content="bad"
        )
        assert r.status_code == 400 and "invalid_idempotency_key" in r.text
    assert json.loads(events[-1])["outcome"] == "INVALID_IDEMPOTENCY_KEY"
    quota.client.eval.assert_not_awaited()


@pytest.mark.parametrize(
    ("reply", "status"),
    [
        ([True, 0], 503),
        ([1, False], 503),
        ([2, 1], 503),
        (None, 503),
        ([1], 503),
        ([2, 0], 409),
        ([0, 1], 429),
        ([-1, 0], 503),
        ([0, 0], 503),
        ([1, 60], 503),
        (RedisError("sensitive"), 503),
        (TimeoutError("sensitive"), 503),
    ],
)
async def test_reject_without_provider_or_key_disclosure(quota, reply, status):
    events = []
    provider = Provider(None)
    provider.complete = AsyncMock()
    quota.client.eval.side_effect = [reply]
    api = regression_app(limiter=quota, provider=provider, audit_sink=events.append)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=api),
        base_url="http://test",
        headers=regression.headers(),
    ) as http:
        r = await http.post(CHAT, json=BODY, headers={"Idempotency-Key": KEY})
        assert r.status_code == status
        assert ("retry-after" in r.headers) == (status == 429)
    provider.complete.assert_not_awaited()
    script, _, *args = quota.client.eval.await_args.args
    assert script == transactions.ADMIT and "client-a" not in repr(args)
    text = r.text + repr(events) + repr(args)
    assert KEY not in text and "sensitive" not in text
    regression.check_private(text)


async def test_api_and_lifespan(quota):
    provider = Provider(None)
    quota.client.eval.side_effect = [[1, 59], RedisError()]
    api = regression_app(
        limiter=quota, provider=provider, metrics_enabled=True, audit_sink=lambda _: None
    )
    operation = api.openapi()["paths"][CHAT]["post"]
    assert "409" in operation["responses"]
    assert operation["parameters"][0]["name"] == "Idempotency-Key"
    incoming = asyncio.Queue()
    for event in ("lifespan.startup", "lifespan.shutdown"):
        incoming.put_nowait({"type": event})
    await api({"type": "lifespan", "state": {}}, incoming.get, AsyncMock())
    quota.client.aclose.assert_awaited_once()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=api),
        base_url="http://test",
        headers=regression.headers(),
    ) as http:
        r = await http.post(CHAT, json=BODY)
        assert r.status_code == 400 and "idempotency_key_required" in r.text
        assert provider.totals["calls"] == 0
        metrics = (await http.get("/metrics")).text
        assert "securellm_shared_quota_up 0" in metrics
        assert "daily_remaining_yuan" not in metrics


@pytest.mark.parametrize(
    ("fault", "exception"),
    [
        ([0, 0, 0, 0], Exhausted),
        (RedisError(), shared.QuotaUnavailable),
        (asyncio.CancelledError(), asyncio.CancelledError),
    ],
)
async def test_reserve_failure_releases_concurrency(quota, fault, exception):
    p = Provider(quota)
    quota.client.eval.side_effect = [fault]
    with pytest.raises(exception):
        await p.complete([TURN], False)
    assert p.active == p.totals["calls"] == 0


async def test_dispatch_loss_attempts_conditional_cancel_only(quota):
    quota.client.eval.side_effect = [[1, 1, 1, 0], TimeoutError(), [-1, 1, 1, 0]]
    p = Provider(quota)
    with pytest.raises(shared.QuotaUnavailable):
        await p.complete([TURN], False)
    assert p.active == p.totals["calls"] == 0
    assert [c.args[5] for c in quota.client.eval.await_args_list] == [
        "reserve",
        "dispatch",
        "cancel",
    ]


@pytest.mark.parametrize("failure", [TimeoutError(), asyncio.CancelledError()])
async def test_uncertain_upstream_keeps_reservation(quota, failure):
    quota.client.eval.side_effect = [[1, 1, 1, 0], [1, 1, 1, 0]]
    p = Provider(quota)
    p.exchange = AsyncMock(side_effect=failure)
    with pytest.raises(type(failure)):
        await p.complete([TURN], True)
    assert quota.client.eval.await_count == 2
    assert p.active == 0 and p.totals["failed"] == 1


@pytest.mark.parametrize("stream", [True, False])
async def test_lost_settlement_does_not_reissue_or_refund(quota, stream):
    quota.client.eval.side_effect = [[1, 1, 1, 0], [1, 1, 1, 0], RedisError()]
    provider = Provider(quota, transport=httpx.ASGITransport(app=deepseek_fixture.app))
    with pytest.raises(shared.QuotaUnavailable):
        await provider.complete([TURN], stream)
    assert provider.active == 0 and provider.totals["calls"] == 1
    assert quota.client.eval.await_count == 3
    assert quota.client.eval.await_args.args[7] == 48080


@pytest.mark.parametrize(
    "reply",
    [[1, 0, 0], [1, 0, 0, 129], [1, 2, 1, 0], [1, -1, 0, 0], [True, 0, 0, 0], [2, 0, 0, 0]],
)
async def test_untrusted_ledger_receipts(quota, reply):
    quota.client.eval.return_value = reply
    with pytest.raises(shared.QuotaUnavailable):
        await quota.reserve(1)
    assert quota.events["unavailable"] == 1
    assert quota.events["reserve"] == quota.events["replayed"] == 0


async def test_runtime_probe_survives_ledger_failure(quota):
    from app.modelshield import ModelShield

    local = ModelShield("compose", "v1", httpx.MockTransport(lambda _: httpx.Response(503)))
    api = regression_app(local=local, limiter=quota, metrics_enabled=True)
    quota.client.eval.side_effect = [RedisError(), [1, 0, 0, 0], 3]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=api), base_url="http://test"
    ) as client:
        for expected in (0, 1):
            result = await client.get("/metrics")
            assert result.status_code == 200
            assert 'securellm_runtime_state{reason="unreachable"} 1' in result.text
            assert f"securellm_shared_quota_up {expected}" in result.text
            assert ("securellm_shared_quota_outstanding 3" in result.text) == bool(expected)


async def test_operator_reconciliation(quota):
    ticket, digest = "a" * 32, "b" * 64
    for args in [
        ("bad", 1, 0, digest),
        (ticket, 0, 0, digest),
        (ticket, 1, True, digest),
        (ticket, 1, 0, "bad"),
    ]:
        with pytest.raises(ValueError):
            await quota.reconcile(*args)
    quota.client.eval.assert_not_awaited()
    quota.client.eval.return_value = [2, 11, 11, 0]
    assert (await quota.reconcile(ticket, 80, 11, digest))[0] == 11
    assert quota.events["replayed"] == 1
