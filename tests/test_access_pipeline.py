"""End-to-end access controls with isolated generated identities and actual audit lines."""

import asyncio
import json
from collections import Counter
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient

from app.access.authentication import Authenticator
from app.access.config import load_access
from app.access.rate_limiter import SlidingWindow
from app.adapters import RetryableModelError
from app.factory import create_app
from app.observability.request_context import CHAT
from tests.identities import Identities

pytestmark = pytest.mark.anyio
BODY = {"messages": [{"role": "user", "content": "hello"}]}
A = "client-a"
B = "client-b"


class Lab:
    def __init__(self, limit=3, sink=None):
        self.keys = Identities(A, B)
        self.config = load_access(self.keys.settings(limit, 60))
        self.model = AsyncMock()
        self.model.complete.return_value = "ok"
        self.lines = []
        self.gate = SlidingWindow(self.config, lambda: 123.5)
        self.gate.admit = AsyncMock(wraps=self.gate.admit)
        self.app = create_app(
            self.model,
            access=self.config,
            limiter=self.gate,
            audit_sink=sink or self.lines.append,
        )

    def client(self, root=""):
        return AsyncClient(
            transport=ASGITransport(app=self.app, root_path=root), base_url="http://test"
        )

    def trace(self, response, client, stages):
        rid = response.headers["x-request-id"]
        assert UUID(rid).version == 4
        self.keys.check_private(str(self.lines) + str(response.headers) + response.text)
        events = [event for event in map(json.loads, self.lines) if event["request_id"] == rid]
        assert [e["stage"] for e in events] == [*stages, "REQUEST"]
        assert all(
            e["event_schema_version"] == 2 and e["policy_version"] == "1.0.0" for e in events
        )
        assert all(e.get("client_id") == client for e in events)
        if client is None:
            assert all("client_id" not in e for e in events)
        assert events[-1]["status_code"] == response.status_code
        assert events[-1]["event_type"] == "request_completed"
        assert events[-1]["duration_ms"] >= 0
        return events


@pytest.mark.parametrize(
    "case",
    [
        "missing",
        "empty",
        "scheme",
        "incomplete",
        "spaces",
        "too-long",
        "non-ascii",
        "unregistered",
        "duplicate",
    ],
)
async def test_rejected_before_body_or_quota(case, monkeypatch, caplog):
    lab = Lab()
    other = Identities("outside")
    values = {
        "missing": [],
        "empty": [b""],
        "scheme": [b"Basic sample"],
        "incomplete": [b"Bearer"],
        "spaces": [b"Bearer  "],
        "too-long": [b"Bearer " + b"z" * 129],
        "non-ascii": [b"Bearer " + b"\xff" * 43],
        "unregistered": [other.headers("outside")["authorization"].encode()],
        "duplicate": [lab.keys.headers()["authorization"].encode()] * 2,
    }
    headers = [(b"authorization", v) for v in values[case]]
    headers.append((b"x-client-id", b"client-b"))
    guard = Mock()
    monkeypatch.setattr("app.security.pipeline.check_input", guard)
    async with lab.client() as c:
        r = await c.post(CHAT, headers=headers, content=b"{")
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"
    assert "x-ratelimit-limit" not in r.headers
    assert r.json() == {
        "error": {
            "code": "invalid_api_key",
            "message": "Authentication required or invalid API key.",
        }
    }
    auth, end = lab.trace(r, None, ["AUTHENTICATION"])
    assert auth["outcome"] == "REJECTED" and end["outcome"] == "UNAUTHENTICATED"
    for keys in (lab.keys, other):
        keys.check_private(caplog.text + str(lab.lines) + r.text + str(r.headers))
    guard.assert_not_called()
    lab.model.complete.assert_not_called()
    lab.gate.admit.assert_not_called()


@pytest.mark.parametrize("root", ["", "/gateway"])
async def test_authorized_request_and_spoofed_metadata(root):
    lab = Lab()
    async with lab.client(root) as c:
        headers = lab.keys.headers(B)
        headers.update(
            {"X-Client-ID": A, "X-RateLimit-Remaining": "500", "X-Request-ID": "untrusted"}
        )
        r = await c.post(root + CHAT, headers=headers, json=BODY)
    assert r.status_code == 200 and r.headers["x-ratelimit-remaining"] == "2"
    events = lab.trace(r, B, ["AUTHENTICATION", "RATE_LIMIT", "INPUT", "OUTPUT"])
    assert events[0]["outcome"] == "SUCCESS"
    assert events[1]["outcome"] == "ALLOWED" and events[1]["remaining"] == 2
    assert "untrusted" not in str(events)
    lab.gate.admit.assert_awaited_once_with(B)
    lab.model.complete.assert_awaited_once()


async def test_public_routes_and_schema():
    lab = Lab()
    async with lab.client() as c:
        for path in ["/health", "/docs", "/redoc", "/openapi.json"]:
            response = await c.get(path)
            assert response.status_code == 200 and "x-ratelimit-limit" not in response.headers
        spec = response.json()
        assert "security" not in spec["paths"]["/health"]["get"]
        assert spec["components"]["securitySchemes"]["BearerAuth"]["scheme"] == "bearer"
        operation = spec["paths"][CHAT]["post"]
        assert operation["security"] == [{"BearerAuth": []}]
        responses = operation["responses"]
        assert "WWW-Authenticate" in responses["401"]["headers"]
        assert "Retry-After" in responses["429"]["headers"]
        assert "X-RateLimit-Remaining" in responses["200"]["headers"]
        assert "authentication_unavailable" in responses["503"]["description"]
        assert (await c.get(CHAT)).status_code == 405
        assert (await c.post("/unknown")).status_code == 404
    lab.gate.admit.assert_not_called()
    assert not lab.lines


@pytest.mark.parametrize(
    ("case", "status", "calls"),
    [
        ("success", 200, 1),
        ("syntax", 400, 0),
        ("schema", 422, 0),
        ("input", 403, 0),
        ("output", 403, 1),
        ("retry", 200, 2),
        ("timeout", 504, 1),
        ("failure", 502, 1),
        ("check", 503, 0),
    ],
)
async def test_exactly_one_quota_slot_even_on_failure_or_retry(
    case, status, calls, monkeypatch
):
    lab = Lab(1)
    kwargs = {"json": BODY}
    if case == "syntax":
        kwargs = {"content": b"{", "headers": {"content-type": "application/json"}}
    if case == "schema":
        kwargs = {"json": {}}
    if case == "input":
        kwargs = {"json": {"messages": [{"role": "user", "content": "[DEMO_BLOCK]"}]}}
    if case == "output":
        lab.model.complete.return_value = "[DEMO_OUTPUT_BLOCK]"
    if case == "retry":
        lab.model.complete.side_effect = [RetryableModelError(), "ok"]
    if case == "timeout":
        lab.model.complete.side_effect = TimeoutError()
    if case == "failure":
        lab.model.complete.side_effect = RuntimeError()
    if case == "check":
        monkeypatch.setattr(
            "app.security.pipeline.check_input", Mock(side_effect=RuntimeError())
        )
    async with lab.client() as c:
        c.headers.update(lab.keys.headers())
        first = await c.post(CHAT, **kwargs)
        again = await c.post(CHAT, content=b"{", headers={"content-type": "application/json"})
    assert first.status_code == status and first.headers["x-ratelimit-remaining"] == "0"
    assert "retry-after" not in first.headers
    assert again.status_code == 429 and again.headers["retry-after"] == "60"
    assert again.json()["error"]["code"] == "rate_limit_exceeded"
    assert lab.model.complete.await_count == calls
    assert lab.gate.admit.await_count == 2
    auth, rate, end = lab.trace(again, A, ["AUTHENTICATION", "RATE_LIMIT"])
    assert auth["outcome"] == "SUCCESS" and end["outcome"] == "RATE_LIMITED"
    assert rate["outcome"] == "REJECTED" and rate["retry_after_seconds"] == 60
    assert rate["remaining"] == 0 and rate["limit"] == 1
    assert Counter(e["stage"] for e in map(json.loads, lab.lines))["AUTHENTICATION"] == 2


@pytest.mark.parametrize("component", ["authentication", "rate_limit"])
async def test_component_failure_isolated(component, monkeypatch, caplog, capsys):
    lab = Lab()
    secret_error = RuntimeError(lab.keys.headers()["authorization"])
    if component == "authentication":
        monkeypatch.setattr(Authenticator, "authenticate", Mock(side_effect=secret_error))
    else:
        lab.gate.admit.side_effect = secret_error
    async with lab.client() as c:
        r = await c.post(CHAT, json=BODY, headers=lab.keys.headers())
    assert r.status_code == 503
    assert r.json()["error"]["code"] == component + "_unavailable"
    assert "x-ratelimit-limit" not in r.headers
    failed_auth = component == "authentication"
    events = lab.trace(
        r,
        None if failed_auth else A,
        ["AUTHENTICATION"] + ([] if failed_auth else ["RATE_LIMIT"]),
    )
    assert events[-2]["event_type"] == component + "_failed"
    assert events[-1]["outcome"] == component.upper() + "_UNAVAILABLE"
    lab.keys.check_private(caplog.text + str(capsys.readouterr()))
    assert lab.gate.admit.await_count == int(not failed_auth)
    lab.model.complete.assert_not_called()


@pytest.mark.parametrize("fail_stage", ["AUTHENTICATION", "RATE_LIMIT", "REQUEST"])
async def test_sink_failure_is_not_admission(fail_stage, capsys):
    seen = []

    def sink(line):
        event = json.loads(line)
        seen.append(event)
        if event["stage"] == fail_stage:
            raise OSError("SYNTHETIC_FAILURE")

    lab = Lab(1, sink)
    async with lab.client() as c:
        unauthorized = await c.post(CHAT, json=BODY)
        allowed = await c.post(CHAT, json=BODY, headers=lab.keys.headers())
        denied = await c.post(CHAT, json=BODY, headers=lab.keys.headers())
    assert [r.status_code for r in (unauthorized, allowed, denied)] == [401, 200, 429]
    lab.model.complete.assert_awaited_once()
    assert lab.gate.admit.await_count == 2
    assert len(seen) == 10
    assert capsys.readouterr().err.splitlines() == ["audit_write_failed"] * (
        2 if fail_stage == "RATE_LIMIT" else 3
    )


@pytest.mark.parametrize(("count", "limit", "clients"), [(12, 5, [A]), (5, 3, [A, B])])
async def test_concurrent_windows_and_independent_ids(count, limit, clients):
    lab = Lab(limit)
    requests = clients * count
    barrier = asyncio.Barrier(len(requests))
    async with lab.client() as c:

        async def send(name):
            await asyncio.wait_for(barrier.wait(), timeout=3)
            return await c.post(CHAT, json=BODY, headers=lab.keys.headers(name))

        replies = await asyncio.gather(*(send(name) for name in requests))
    assert len({r.headers["x-request-id"] for r in replies}) == len(requests)
    for name in clients:
        group = [r for n, r in zip(requests, replies, strict=True) if n == name]
        assert Counter(r.status_code for r in group) == {200: limit, 429: count - limit}
        for response in group:
            stages = ["AUTHENTICATION", "RATE_LIMIT"]
            if response.status_code == 200:
                stages += ["INPUT", "OUTPUT"]
            lab.trace(response, name, stages)
    assert lab.model.complete.await_count == limit * len(clients)
    assert lab.gate.admit.await_count == len(requests)


async def test_different_apps_have_independent_windows():
    lab = Lab(1)
    other = create_app(access=lab.config)
    async with (
        lab.client() as c,
        AsyncClient(transport=ASGITransport(app=other), base_url="http://test") as d,
    ):
        for client, status in [(c, 200), (c, 429), (d, 200)]:
            r = await client.post(CHAT, json=BODY, headers=lab.keys.headers())
            assert r.status_code == status


async def test_rejections_never_read_body():
    lab = Lab(1)
    async with lab.client() as c:
        await c.post(CHAT, json=BODY, headers=lab.keys.headers())
    for headers, status in [([], 401), (lab.keys.headers().raw, 429)]:
        receive = AsyncMock(side_effect=AssertionError())
        send = AsyncMock()
        await lab.app(
            {"type": "http", "method": "POST", "path": CHAT, "headers": headers}, receive, send
        )
        receive.assert_not_called()
        assert send.await_args_list[0].args[0]["status"] == status
        assert send.await_count == 2


async def test_overlapping_clients_and_rejections_do_not_share_identity():
    lab = Lab(2)
    entered = asyncio.Barrier(2)

    async def overlap(messages):
        await asyncio.wait_for(entered.wait(), timeout=2)
        return "ok"

    lab.model.complete.side_effect = overlap
    outside = Identities("other")
    blocked = {"messages": [{"role": "user", "content": "[DEMO_BLOCK]"}]}
    cases = [
        (lab.keys.headers(A), BODY, 200, A),
        (lab.keys.headers(B), BODY, 200, B),
        ({}, BODY, 401, None),
        (outside.headers("other"), BODY, 401, None),
        (lab.keys.headers(A), blocked, 403, A),
    ]
    async with lab.client() as c:
        replies = await asyncio.gather(
            *(c.post(CHAT, headers=h, json=b) for h, b, _, _ in cases)
        )
    assert len({r.headers["x-request-id"] for r in replies}) == len(cases)
    assert lab.gate.admit.await_count == 3 and lab.model.complete.await_count == 2
    for response, (_, _, status, identity) in zip(replies, cases, strict=True):
        assert response.status_code == status
        stages = ["AUTHENTICATION"]
        if identity:
            stages.extend(["RATE_LIMIT", "INPUT"])
        if status == 200:
            stages.append("OUTPUT")
        lab.trace(response, identity, stages)
    outside.check_private(str(lab.lines))


async def test_access_event_allowlist_and_downstream_metadata():
    from app.observability.request_context import ChatContext

    lab = Lab(1)
    observed = []

    async def downstream(scope, receive, send):
        assert all(name.lower() != b"authorization" for name, _ in scope["headers"])
        identity = scope["state"]["identity"]
        observed.append(identity.client_id)
        lab.keys.check_private(repr(identity) + repr(scope["state"]["audit"]))
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    handler = ChatContext(
        downstream,
        version="1.0.0",
        sink=lab.lines.append,
        authenticator=Authenticator(lab.config),
        limiter=lab.gate,
    )
    for _ in range(2):
        await handler(
            {"type": "http", "method": "POST", "path": CHAT, "headers": lab.keys.headers().raw},
            AsyncMock(),
            AsyncMock(),
        )
    assert observed == [A]
    auth, rate, done, auth2, denied, done2 = map(json.loads, lab.lines)
    base = {
        "event_schema_version",
        "timestamp",
        "request_id",
        "event_type",
        "policy_version",
        "stage",
        "client_id",
        "outcome",
    }
    assert set(auth) == set(auth2) == base | {"reason_code"}
    assert set(rate) == set(auth) | {"remaining", "limit", "window_seconds"}
    assert set(denied) == set(rate) | {"retry_after_seconds"}
    assert set(done) == set(done2) == base | {"duration_ms", "status_code"}


async def test_factory_reads_environment_once(monkeypatch):
    lab = Lab()
    for name, value in lab.keys.settings(limit=1).items():
        monkeypatch.setenv(name, value)
    app = create_app()
    for name in lab.keys.settings():
        monkeypatch.delenv(name)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.post(CHAT, json=BODY, headers=lab.keys.headers())
        assert r.status_code == 200 and r.headers["x-ratelimit-limit"] == "1"
