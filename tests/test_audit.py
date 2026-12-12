"""Assert serialized event sequences, including early exits and overlapping requests."""

import asyncio
import json
import math
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient

from app.adapters import RetryableModelError
from app.observability.request_context import CHAT
from tests.identities import regression, regression_app

pytestmark = pytest.mark.anyio
EMAIL = "demo@example.com"
DETAIL = "SYNTHETIC_EXCEPTION_DETAIL"
CLIENT_ID = "00000000-0000-4000-8000-000000000001"
BASE = {
    "event_schema_version",
    "timestamp",
    "event_type",
    "request_id",
    "policy_version",
    "stage",
    "client_id",
}


def body(text="hello"):
    return {"messages": [{"role": "user", "content": text}]}


@pytest.fixture
async def gateway():
    model = AsyncMock()
    model.complete.return_value = "ok"
    lines = []
    app = regression_app(model, audit_sink=lines.append)
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={**regression.headers(), "X-Request-ID": CLIENT_ID},
    ) as client:
        yield client, model, lines


def assert_trace(response, lines, outcome, actions):
    rid = response.headers["X-Request-ID"]
    assert rid != CLIENT_ID and UUID(rid).version == 4
    if response.status_code == 200:
        assert response.json()["id"].startswith("chatcmpl-")
        assert rid not in response.json()["id"]
    events = list(map(json.loads, lines))
    assert len(events) == len(actions) + 3
    for event in events:
        assert event["event_schema_version"] == 2
        assert event["client_id"] == "client-a"
        assert event["request_id"] == rid
        assert datetime.fromisoformat(event["timestamp"]).utcoffset() == timedelta(0)
        assert event["policy_version"] == "1.0.0"
    auth, admit, *events = events
    assert (auth["stage"], auth["outcome"]) == ("AUTHENTICATION", "SUCCESS")
    assert (admit["stage"], admit["outcome"]) == ("RATE_LIMIT", "ALLOWED")
    for stage, event, action in zip(
        ("INPUT", "OUTPUT")[: len(actions)], events[:-1], actions, strict=True
    ):
        assert event["stage"] == stage
        if action == "FAILED":
            assert set(event) == BASE | {"reason_code"}
            assert event["event_type"] == "security_check_failed"
            assert event["reason_code"] == stage.lower() + "_check_failed"
        else:
            assert set(event) == BASE | {"action", "policy_ids", "reason_code"}
            assert event["event_type"] == "security_decision"
            assert event["action"] == action
            assert bool(event["policy_ids"]) == (action != "ALLOW")
            reason = {"ALLOW": "allowed", "MASK": "masked", "BLOCK": "policy_blocked"}[action]
            assert event["reason_code"] == stage.lower() + "_" + reason
    end = events[-1]
    assert set(end) == BASE | {"outcome", "status_code", "duration_ms"}
    assert end["event_type"] == "request_completed" and end["stage"] == "REQUEST"
    assert end["outcome"] == outcome and end["status_code"] == response.status_code
    assert math.isfinite(end["duration_ms"]) and end["duration_ms"] >= 0
    return events


@pytest.mark.parametrize(
    ("prompt", "reply", "actions", "ids"),
    [
        ("plain", "ok", ["ALLOW", "ALLOW"], [[], []]),
        (EMAIL, "ok", ["MASK", "ALLOW"], [["EMAIL_MASK"], []]),
        ("plain", EMAIL, ["ALLOW", "MASK"], [[], ["EMAIL_MASK"]]),
        (EMAIL, EMAIL, ["MASK", "MASK"], [["EMAIL_MASK"], ["EMAIL_MASK"]]),
        ("[DEMO_BLOCK]", "ok", ["BLOCK"], [["DEMO_BLOCK"]]),
        ("plain", "[DEMO_OUTPUT_BLOCK]", ["ALLOW", "BLOCK"], [[], ["DEMO_OUTPUT_BLOCK"]]),
        (
            "DEMO-PRIVATE-12345 " + EMAIL + " " + EMAIL,
            "ok",
            ["MASK", "ALLOW"],
            [["EMAIL_MASK", "PRIVATE_ID_MASK"], []],
        ),
    ],
)
async def test_decisions(gateway, prompt, reply, actions, ids):
    client, model, lines = gateway
    model.complete.return_value = reply
    response = await client.post(CHAT, json=body(prompt))
    blocked = "BLOCK" in actions
    assert response.status_code == (403 if blocked else 200)
    events = assert_trace(response, lines, "POLICY_BLOCKED" if blocked else "SUCCESS", actions)
    assert [e["policy_ids"] for e in events[:-1]] == ids
    assert model.complete.await_count == int(actions[0] != "BLOCK")


@pytest.mark.parametrize(
    ("data", "status", "outcome"),
    [
        (b'{"SYNTHETIC_FIELD":', 400, "INVALID_JSON"),
        (b'{"messages":[]}', 422, "INVALID_REQUEST"),
        (b'{"SYNTHETIC_FIELD":"private"}', 422, "INVALID_REQUEST"),
    ],
)
async def test_early_error(gateway, data, status, outcome):
    client, model, lines = gateway
    response = await client.post(
        CHAT, content=data, headers={"content-type": "application/json"}
    )
    assert response.status_code == status
    assert_trace(response, lines, outcome, [])
    assert "SYNTHETIC_FIELD" not in str(lines) + response.text
    model.complete.assert_not_called()


@pytest.mark.parametrize(
    ("failure", "status", "outcome"),
    [(RuntimeError, 502, "MODEL_ERROR"), (TimeoutError, 504, "MODEL_TIMEOUT")],
)
async def test_model_error(gateway, failure, status, outcome):
    client, model, lines = gateway
    model.complete.side_effect = failure(DETAIL)
    response = await client.post(CHAT, json=body())
    assert response.status_code == status
    assert_trace(response, lines, outcome, ["ALLOW"])
    assert DETAIL not in str(lines) + response.text


@pytest.mark.parametrize("stage", ["input", "output"])
async def test_check_error(gateway, monkeypatch, stage):
    client, model, lines = gateway
    monkeypatch.setattr(
        f"app.security.pipeline.check_{stage}", Mock(side_effect=RuntimeError(DETAIL))
    )
    response = await client.post(CHAT, json=body())
    assert response.status_code == 503
    actions = ["FAILED"] if stage == "input" else ["ALLOW", "FAILED"]
    assert_trace(response, lines, "CHECK_UNAVAILABLE", actions)
    assert DETAIL not in str(lines) + response.text
    assert model.complete.await_count == int(stage == "output")


async def test_retry(gateway):
    client, model, lines = gateway
    model.complete.side_effect = [RetryableModelError(DETAIL), EMAIL]
    response = await client.post(CHAT, json=body(EMAIL))
    assert model.complete.await_count == 2
    assert_trace(response, lines, "SUCCESS", ["MASK", "MASK"])


async def test_internal_error_and_next_request(gateway, monkeypatch, capsys):
    client, _, lines = gateway
    with monkeypatch.context() as patch:
        patch.setattr("app.factory.ChatResponse", Mock(side_effect=RuntimeError(DETAIL)))
        response = await client.post(CHAT, json=body())
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert_trace(response, lines, "INTERNAL_ERROR", ["ALLOW", "ALLOW"])
    assert DETAIL not in str(lines) + response.text + str(capsys.readouterr())
    lines.clear()
    healthy = await client.post(CHAT, json=body())
    assert_trace(healthy, lines, "SUCCESS", ["ALLOW", "ALLOW"])
    assert healthy.headers["x-request-id"] != response.headers["x-request-id"]


async def test_openapi_and_non_chat_routes(gateway):
    client, _, lines = gateway
    spec = (await client.get("/openapi.json")).json()
    responses = spec["paths"][CHAT]["post"]["responses"]
    for status in ("200", "400", "403", "422", "500", "502", "503", "504"):
        assert responses[status]["headers"]["X-Request-ID"]["schema"]["format"] == "uuid"
    assert (await client.get("/health")).json() == {"status": "ok"}
    assert lines == []


async def test_mixed_concurrency(gateway):
    client, model, lines = gateway
    cases = [
        ("normal", 200, "SUCCESS", ["ALLOW", "ALLOW"]),
        (EMAIL, 200, "SUCCESS", ["MASK", "ALLOW"]),
        ("[DEMO_BLOCK]", 403, "POLICY_BLOCKED", ["BLOCK"]),
        ("mask", 200, "SUCCESS", ["ALLOW", "MASK"]),
        ("block", 403, "POLICY_BLOCKED", ["ALLOW", "BLOCK"]),
        ("error", 502, "MODEL_ERROR", ["ALLOW"]),
        ("timeout", 504, "MODEL_TIMEOUT", ["ALLOW"]),
        ("", 422, "INVALID_REQUEST", []),
    ]
    barrier = asyncio.Barrier(6)

    async def complete(messages):
        await asyncio.wait_for(barrier.wait(), timeout=2)
        prompt = messages[-1].content
        if prompt == "error":
            raise RuntimeError(DETAIL)
        if prompt == "timeout":
            raise TimeoutError(DETAIL)
        return {"mask": EMAIL, "block": "[DEMO_OUTPUT_BLOCK]"}.get(prompt, "ok")

    model.complete.side_effect = complete
    replies = await asyncio.gather(*(client.post(CHAT, json=body(c[0])) for c in cases))
    ids = {r.headers["x-request-id"] for r in replies}
    assert len(ids) == len(cases)
    assert {json.loads(line)["request_id"] for line in lines} == ids
    for response, (_, status, outcome, actions) in zip(replies, cases, strict=True):
        assert response.status_code == status
        group = [
            line
            for line in lines
            if json.loads(line)["request_id"] == response.headers["x-request-id"]
        ]
        events = assert_trace(response, group, outcome, actions)
        for event in events[:-1]:
            if event.get("action") == "MASK":
                assert event["policy_ids"] == ["EMAIL_MASK"]


async def test_task_cancellation_propagates(gateway):
    client, model, lines = gateway
    model.complete.side_effect = asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        await client.post(CHAT, json=body())
    assert [json.loads(line)["stage"] for line in lines] == [
        "AUTHENTICATION",
        "RATE_LIMIT",
        "INPUT",
    ]
    model.complete.side_effect = None
    response = await asyncio.wait_for(client.post(CHAT, json=body()), timeout=2)
    assert response.status_code == 200
    assert response.headers["x-ratelimit-remaining"] == "58"
    assert response.headers["x-request-id"] != json.loads(lines[0])["request_id"]


@pytest.mark.parametrize(
    ("prompt", "reply", "status", "attempts"),
    [
        ("plain", "ok", 200, 1),
        ("[DEMO_BLOCK]", "ok", 403, 0),
        (EMAIL, "[DEMO_OUTPUT_BLOCK]", 403, 1),
        (EMAIL, None, 503, 1),
    ],
)
async def test_sink_failure_preserves_result(prompt, reply, status, attempts, capsys):
    model = AsyncMock()
    model.complete.return_value = reply
    sink = Mock(side_effect=OSError(DETAIL))
    app = regression_app(model, audit_sink=sink)
    async with AsyncClient(
        headers=regression.headers(), transport=ASGITransport(app=app), base_url="http://test"
    ) as c:
        response = await c.post(CHAT, json=body(prompt))
    assert response.status_code == status
    assert model.complete.await_count == attempts
    captured = capsys.readouterr()
    assert captured.err.splitlines() == ["audit_write_failed"] * (4 if attempts == 0 else 5)
    assert sink.call_count == len(captured.err.splitlines())
    for value in (EMAIL, DETAIL, "[DEMO_OUTPUT_BLOCK]"):
        assert value not in str(captured) + response.text


async def test_serializer_failure(gateway, monkeypatch, capsys):
    client, _, lines = gateway
    encoder = Mock(side_effect=ValueError(DETAIL))
    monkeypatch.setattr("app.observability.audit.json", SimpleNamespace(dumps=encoder))
    response = await client.post(CHAT, json=body("[DEMO_BLOCK]"))
    assert response.status_code == 403 and not lines
    assert encoder.call_count == 4
    assert capsys.readouterr().err.splitlines() == ["audit_write_failed"] * 4


async def test_default_sink_real_lines_and_privacy(capsys):
    model = AsyncMock()
    model.complete.return_value = "SYNTHETIC_MODEL_OUTPUT\n" + EMAIL
    for _ in range(2):
        app = regression_app(model)
        async with AsyncClient(
            headers=regression.headers(),
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as c:
            response = await c.post(
                CHAT + "?q=SYNTHETIC_QUERY",
                json=body("合成正文\nSYNTHETIC_PRIVATE_CONTENT DEMO-PRIVATE-12345 " + EMAIL),
                headers={"X-Request-ID": CLIENT_ID, "X-Demo": "SYNTHETIC_HEADER"},
            )
        captured = capsys.readouterr()
        assert_trace(response, captured.out.splitlines(), "SUCCESS", ["MASK", "MASK"])
        for item in (
            "SYNTHETIC_",
            "合成正文",
            EMAIL,
            "DEMO-PRIVATE-12345",
            CLIENT_ID,
            "[EMAIL]",
        ):
            assert item not in captured.out + captured.err


async def test_completion_write_fails_after_send(capsys):
    seen = []

    def sink(line):
        event = json.loads(line)
        seen.append(event["event_type"])
        if event["event_type"] == "request_completed":
            raise OSError(DETAIL)

    model = AsyncMock()
    model.complete.return_value = EMAIL
    app = regression_app(model, audit_sink=sink)
    async with AsyncClient(
        headers=regression.headers(), transport=ASGITransport(app=app), base_url="http://test"
    ) as c:
        response = await c.post(CHAT, json=body())
    assert response.status_code == 200
    assert response.json()["choices"][0]["message"]["content"] == "[EMAIL]"
    assert seen == [
        "authentication_decision",
        "rate_limit_decision",
        "security_decision",
        "security_decision",
        "request_completed",
    ]
    model.complete.assert_awaited_once()
    assert capsys.readouterr().err == "audit_write_failed\n"


async def test_transport_failure_never_sends_a_second_response():
    lines = []
    app = regression_app(audit_sink=lines.append)
    sent = []

    async def receive():
        return {"type": "http.request", "body": json.dumps(body()).encode()}

    async def send(message):
        sent.append(message["type"])
        if message["type"] == "http.response.body":
            raise OSError("transport closed")

    scope = {
        "type": "http",
        "method": "POST",
        "path": CHAT,
        "headers": [*regression.headers().raw, (b"content-type", b"application/json")],
        "query_string": b"",
        "scheme": "http",
        "http_version": "1.1",
    }
    with pytest.raises(OSError, match="transport closed"):
        await app(scope, receive, send)
    assert sent == ["http.response.start", "http.response.body"]
    assert [json.loads(line)["stage"] for line in lines] == [
        "AUTHENTICATION",
        "RATE_LIMIT",
        "INPUT",
        "OUTPUT",
    ]
