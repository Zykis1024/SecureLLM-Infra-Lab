"""No Docker, credentials, cloud access or model files required."""

import asyncio
import hashlib
import json
from unittest.mock import Mock
from uuid import UUID

import httpx
import pytest

from app.budget import Ledger
from app.deepseek import Provider
from app.modelshield import LIMIT, MODEL, ModelShield, configured
from app.observability.request_context import CHAT
from scripts.ops import deepseek_fixture
from tests.identities import regression, regression_app

pytestmark = pytest.mark.anyio


def prompt(text="hello", **fields):
    return {"model": MODEL, "messages": [{"role": "user", "content": text}], **fields}


def answer(text="ok", finish="stop"):
    return dict(
        model=MODEL,
        choices=[
            dict(index=0, message=dict(content=text, role="assistant"), finish_reason=finish)
        ],
    )


def reply(req, data, code=200):
    return httpx.Response(
        code, json=data, headers={"X-Request-ID": req.headers["X-Request-ID"]}
    )


def client(app):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://gateway",
        headers=regression.headers(),
    )


@pytest.fixture
def cloud(tmp_path):
    ledger = Ledger(tmp_path / "fixture.sqlite")
    ledger.reserve = Mock(wraps=ledger.reserve)
    ledger.settle = Mock(wraps=ledger.settle)
    provider = Provider(ledger, transport=httpx.ASGITransport(app=deepseek_fixture.app))
    yield provider
    # Except for the explicit cloud control below, no accounting path may run.
    assert (
        ledger.reserve.call_count == ledger.settle.call_count == provider.totals["calls"] == 0
    )


def gateway(handler, cloud=None, audit=None, **options):
    local = ModelShield("compose", "v1", httpx.MockTransport(handler), **options)
    return regression_app(
        local=local,
        provider=cloud,
        metrics_enabled=True,
        audit_sink=audit.append if audit is not None else lambda _: None,
    )


async def test_defaults_and_instance_scoping():
    assert configured({}) is None
    assert configured({"SECURELLM_MODELSHIELD": "loopback"}).mode == "loopback"
    with pytest.raises(ValueError):
        configured({"SECURELLM_MODELSHIELD": "https://untrusted.invalid"})
    enabled = gateway(lambda req: reply(req, answer()))
    disabled = regression_app()
    assert MODEL in json.dumps(enabled.openapi())
    assert hashlib.sha256(
        json.dumps(disabled.openapi(), sort_keys=True).encode()
    ).hexdigest() == ("755044591c4062a55a1190a2fb82bbb1a61217eddf7d137105ee81077aa34a52")
    async with client(disabled) as c:
        assert (await c.post(CHAT, json=prompt())).status_code == 422
        assert (await c.post(CHAT, json={"messages": prompt()["messages"]})).json()[
            "model"
        ] == "mock"


@pytest.mark.parametrize(
    ("content", "finish", "code", "expected"),
    [
        ("reply@example.com", "stop", 200, "[EMAIL]"),
        ("safe", "length", 200, "safe"),
        ("[DEMO_OUTPUT_BLOCK]", "stop", 403, "output_policy_blocked"),
    ],
)
async def test_double_check_and_request_boundary(content, finish, code, expected, cloud):
    seen, audit = [], []

    def respond(req):
        if req.method == "GET":
            return httpx.Response(200, json=dict(status="verified", reason="none", checks=8))
        seen.append(req)
        return reply(req, answer(content, finish))

    payload = prompt(max_tokens=7)
    payload["messages"] = [
        dict(role=r, content=t)
        for r, t in (
            ("system", "a@example.com"),
            ("user", "b@example.com"),
            ("assistant", "hello"),
            ("user", "ok"),
        )
    ]
    async with client(gateway(respond, cloud, audit)) as c:
        res = await c.post(
            CHAT, json=payload, headers={"X-Request-ID": "caller", "Cookie": "private"}
        )
        assert res.status_code == code and expected in res.text
        if code == 200:
            assert res.json()["choices"][0]["finish_reason"] == finish
            assert "usage" not in res.json()
        metrics = (await c.get("/metrics")).text
        assert f'securellm_local_inference_total{{outcome="{finish}"}} 1' in metrics
    (req,) = seen
    rid = res.headers["X-Request-ID"]
    assert req.headers["X-Request-ID"] == str(UUID(rid)) != "caller"
    assert req.headers["X-Timeout-Ms"] == "15000"
    assert "authorization" not in req.headers and "cookie" not in req.headers
    assert str(req.url) == "http://modelshield:8080" + CHAT
    body = json.loads(req.content)
    assert set(body) == {"model", "messages", "max_tokens", "stream"}
    assert body["max_tokens"] == 7 and body["stream"] is False and body["model"] == MODEL
    assert [m["content"] for m in body["messages"]] == ["[EMAIL]", "[EMAIL]", "hello", "ok"]
    events = [json.loads(line) for line in audit]
    assert {e["request_id"] for e in events} == {rid}
    assert [e["stage"] for e in events][-4:] == ["INPUT", "MODEL", "OUTPUT", "REQUEST"]
    assert events[-3]["model_version"] == "v1"
    assert "@example.com" not in str(audit) + res.text
    assert rid not in metrics and content not in str(audit)
    regression.check_private(str(audit))


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (prompt("[DEMO_BLOCK]"), 403),
        (prompt(stream=True), 422),
        (prompt(stream=0), 422),
        (prompt(max_tokens=True), 422),
        (prompt(max_tokens=129), 422),
        (prompt(max_tokens=0), 422),
        (prompt("x\0"), 422),
        (prompt(path="/other"), 422),
        (prompt(model="other"), 422),
        (prompt(model="mock", max_tokens=1), 422),
        (prompt(messages=prompt()["messages"] * 2), 422),
        (prompt(messages=[{"role": "assistant", "content": "no"}, *prompt()["messages"]]), 422),
        (
            prompt(
                messages=[
                    dict(role=r, content="测" * 4096)
                    for _ in range(7)
                    for r in ("user", "assistant")
                ]
                + prompt()["messages"]
            ),
            422,
        ),
    ],
)
async def test_rejected_before_upstream(data, code, cloud):
    handler = Mock()
    async with client(gateway(handler, cloud)) as c:
        assert (await c.post(CHAT, json=data)).status_code == code
    handler.assert_not_called()


@pytest.mark.parametrize(
    ("status", "reason", "expected", "public"),
    [
        (503, "model_not_ready", 503, "model_not_ready"),
        (503, "runtime_untrusted", 503, "runtime_untrusted"),
        (503, "model_busy", 503, "model_busy"),
        (503, "generation_cancelled", 503, "model_unavailable"),
        (504, "generation_timeout", 504, "model_timeout"),
        (422, "invalid_input", 422, "invalid_request"),
        (500, "inference_failed", 502, "model_error"),
        (503, "injected", 502, "model_error"),
        (302, "model_busy", 502, "model_error"),
    ],
)
async def test_no_retry_or_fallback(status, reason, expected, public, cloud):
    handler = Mock(
        side_effect=lambda r: reply(r, dict(error=dict(code=reason, message="PRIVATE")), status)
    )
    async with client(gateway(handler, cloud)) as c:
        res = await c.post(CHAT, json=prompt())
        assert res.status_code == expected and res.json()["error"]["code"] == public
        assert "PRIVATE" not in res.text
    assert handler.call_count == 1


@pytest.mark.parametrize(
    "bad",
    [
        b"{",
        b'{"model":"other","model":"modelshield-local","choices":[]}',
        b"X" * (LIMIT + 1),
        {**answer(), "model": "other"},
        {**answer(), "choices": []},
        answer(""),
        answer("x", "tool"),
        {**answer(), "choices": answer()["choices"] * 2},
        dict(model=MODEL, choices=[{**answer()["choices"][0], "index": False}]),
        dict(
            model=MODEL,
            choices=[{**answer()["choices"][0], "message": {"role": "user", "content": "x"}}],
        ),
        "wrong_id",
        "wrong_type",
        "encoding",
        "connect",
        "timeout",
    ],
)
async def test_malformed_or_unreachable(bad, cloud):
    def handle(req):
        if bad == "connect":
            raise httpx.ConnectError("PRIVATE")
        if bad == "timeout":
            raise httpx.ReadTimeout("PRIVATE")
        body = (
            bad
            if isinstance(bad, bytes)
            else json.dumps(bad if isinstance(bad, dict) else answer()).encode()
        )
        headers = {
            "X-Request-ID": "wrong" if bad == "wrong_id" else req.headers["x-request-id"],
            "Content-Type": "text/plain" if bad == "wrong_type" else "application/json",
        }
        if bad == "encoding":
            headers["Content-Encoding"] = "identity, identity"
        return httpx.Response(200, content=body, headers=headers)

    handler = Mock(side_effect=handle)
    async with client(gateway(handler, cloud)) as c:
        res = await c.post(CHAT, json=prompt())
    assert res.status_code == (503 if bad == "connect" else 504 if bad == "timeout" else 502)
    assert "PRIVATE" not in res.text and handler.call_count == 1


@pytest.mark.parametrize("disconnect", [True, False])
async def test_cancel_and_join_inflight(disconnect, cloud):
    opened, closed = asyncio.Event(), asyncio.Event()

    async def wait(req):
        opened.set()
        try:
            await asyncio.Event().wait()
        finally:
            closed.set()

    app = gateway(wait, cloud, generation_ms=50, grace_ms=100)
    sent = []

    async def send(message):
        sent.append(message)

    async def receive():
        if not opened.is_set() and not delivered:
            delivered.append(True)
            return {"type": "http.request", "body": json.dumps(prompt()).encode()}
        await opened.wait()
        if not disconnect:
            await asyncio.Event().wait()
        return {"type": "http.disconnect"}

    delivered = []
    scope = dict(
        type="http",
        method="POST",
        path=CHAT,
        query_string=b"",
        scheme="http",
        headers=[*regression.headers().raw, (b"content-type", b"application/json")],
    )
    async with asyncio.timeout(2):
        await app(scope, receive, send)
    assert sent[0]["status"] == (499 if disconnect else 504)
    assert closed.is_set()


@pytest.mark.parametrize("model", ["deepseek-flash", "deepseek-v4-pro"])
async def test_explicit_three_way_routing(tmp_path, model):
    ledger = Ledger(tmp_path / "mock.db")

    def respond(req):
        assert json.loads(req.content)["model"] == model
        return httpx.Response(200, json={**answer(), "usage": deepseek_fixture.USAGE})

    provider = Provider(ledger, model=model, transport=httpx.MockTransport(respond))
    handler = Mock(side_effect=lambda r: reply(r, answer("local", "length")))
    app = gateway(handler, provider)
    schema = json.dumps(app.openapi())
    assert MODEL in schema and model in schema
    assert ("deepseek-flash" if model.endswith("pro") else "deepseek-v4-pro") not in schema
    async with client(app) as c:
        assert (await c.post(CHAT, json=prompt())).json()["choices"][0][
            "finish_reason"
        ] == "length"
        assert (await c.post(CHAT, json=prompt(model="mock"))).json()["model"] == "mock"
        assert provider.totals["calls"] == 0
        res = await c.post(CHAT, json=prompt(model=model))
        assert res.status_code == 200 and res.json()["usage"]
        assert provider.totals["calls"] == 1 and ledger.snapshot()[0] > 0
    assert handler.call_count == 1


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (b'{"status":"starting","reason":"none","checks":0}', "starting"),
        (b'{"status":"verified","reason":"none","checks":5}', "verified"),
        (b'{"status":"quarantined","reason":"cpu","checks":5}', "cpu"),
        (b'{"status":"quarantined","reason":"pressure","checks":5}', "pressure"),
        (b'{"status":"verified","reason":"none","checks":true}', "unreachable"),
        (b'{"status":"verified","reason":"none","checks":1,"checks":1}', "unreachable"),
        (b'{"status":"quarantined","reason":"PRIVATE","checks":2}', "unreachable"),
        (b'{"status":"verified","reason":"cpu","checks":5}', "unreachable"),
        (b"PRIVATE" * 100, "unreachable"),
        (None, "unreachable"),
    ],
)
async def test_runtime_metrics(body, reason):
    seen = []

    async def respond(req):
        seen.append(req)
        if body is None:
            await asyncio.sleep(2)
        return httpx.Response(200, content=body, headers={"content-type": "application/json"})

    async with client(gateway(respond)) as c, asyncio.timeout(1.5):
        responses = await asyncio.gather(*(c.get("/metrics") for _ in range(6)))
    (req,) = seen
    assert str(req.url) == "http://modelshield:8080/runtimez"
    assert not {"authorization", "cookie", "x-request-id"}.intersection(req.headers)
    for response in responses:
        assert response.status_code == 200 and "PRIVATE" not in response.text
        active = [
            line
            for line in response.text.splitlines()
            if line.startswith("securellm_runtime_state{") and line.endswith(" 1")
        ]
        assert active == [f'securellm_runtime_state{{reason="{reason}"}} 1']
