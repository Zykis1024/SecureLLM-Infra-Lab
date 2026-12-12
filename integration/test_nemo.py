"""Explicit integration suite. Missing SDK is a failure, never a conditional skip."""

import asyncio
import json
import logging
import os
import subprocess
import sys
from importlib.metadata import version
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from app.access.config import load_access
from app.factory import create_app
from app.observability.request_context import CHAT
from app.security.nemo import MARKERS, SDK_VERSION, EngineError, NemoAdapter
from app.security.pipeline import MODE
from app.security.policies import Action
from tests.identities import Identities, regression, regression_app

pytestmark = [pytest.mark.anyio, pytest.mark.nemo]
IN = "[DEMO_NEMO_INPUT_BLOCK]"
OUT = "[DEMO_NEMO_OUTPUT_BLOCK]"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def hybrid(monkeypatch, caplog):
    monkeypatch.setenv(MODE, "hybrid")
    caplog.set_level(logging.DEBUG)


@pytest.mark.parametrize(
    "stage,role,marker", [("input", "user", IN), ("output", "assistant", OUT)]
)
async def test_real_engine_raw_contract(stage, role, marker, caplog):
    adapter = NemoAdapter()
    from nemoguardrails.rails.llm.options import RailType

    assert version("nemoguardrails") == SDK_VERSION
    assert os.environ["NEMO_GUARDRAILS_NO_USAGE_STATS"] == "1"
    assert adapter.sdk.use_iorails_engine
    assert type(adapter.sdk.rails_engine).__name__ == "IORails"
    await adapter.startup()
    try:
        for text, expected in [
            ("SYNTHETIC_MESSAGE", "passed"),
            (marker, "blocked"),
            ("SYNTHETIC_AFTER", "passed"),
        ]:
            messages = [{"role": role, "content": text}]
            result = await adapter.sdk.check_async(
                messages=messages, rail_types=[RailType(stage)]
            )
            assert result.status.value == expected
            assert result.rail == (f"regex check {stage}" if expected == "blocked" else None)
        assert "SYNTHETIC_" not in caplog.text and marker not in caplog.text
    finally:
        await adapter.shutdown()
    assert not adapter.sdk.rails_engine.is_running


async def test_config_snapshot_and_instance_isolation(tmp_path):
    new = tmp_path / "markers.yaml"
    new.write_text(MARKERS.read_text())
    a = NemoAdapter(new)
    new.write_text(
        new.read_text()
        .replace("INPUT_BLOCK", "INPUT_OTHER")
        .replace("OUTPUT_BLOCK", "OUTPUT_OTHER")
        .replace("1.0.0", "1.0.1")
    )
    b = NemoAdapter(new)
    assert (a.version, b.version) == ("1.0.0", "1.0.1")
    assert a.sdk is not b.sdk
    await a.startup()
    await b.startup()
    try:
        for stage, role, marker in [("input", "user", IN), ("output", "assistant", OUT)]:
            for content, expected in [
                (marker, [Action.BLOCK, Action.ALLOW]),
                (marker.replace("BLOCK", "OTHER"), [Action.ALLOW, Action.BLOCK]),
            ]:
                pair = await asyncio.gather(
                    *(
                        rail.check(stage, [{"role": role, "content": content}])
                        for rail in (a, b)
                    )
                )
                assert pair == expected
    finally:
        await asyncio.gather(a.shutdown(), b.shutdown())


@pytest.mark.parametrize("where", ["user", "assistant", "system", "last", "native"])
async def test_turn_coverage_and_masking(where, caplog):
    rail = NemoAdapter()
    model = AsyncMock()
    model.complete.return_value = "demo@example.com"
    rail.sdk.check_async = AsyncMock(wraps=rail.sdk.check_async)
    logs = []
    app = regression_app(model, rail=rail, audit_sink=logs.append)
    turns = [
        {"role": r, "content": IN if r == where else "SYNTHETIC_TURN"}
        for r in ("system", "user", "assistant")
    ]
    if where == "native":
        turns[0]["content"] = "[DEMO_BLOCK]"
    turns.append({"role": "user", "content": IN if where == "last" else "demo@example.com"})
    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers=regression.headers(),
        ) as client,
    ):
        response = await client.post(CHAT, json={"messages": turns})
    calls = rail.sdk.check_async.await_args_list
    if where in ("native", "last"):
        assert response.status_code == 403 and len(calls) == int(where == "last")
        model.complete.assert_not_called()
    else:
        assert len(calls) == 2 and response.status_code == 200
        assert calls[0].kwargs["messages"] == turns[:-1] + [
            {"role": "user", "content": "[EMAIL]"}
        ]
        assert calls[1].kwargs["messages"] == [{"role": "assistant", "content": "[EMAIL]"}]
        assert model.complete.await_args.args[0][-1].content == "[EMAIL]"
        assert turns[-1]["content"] == "demo@example.com"
    for value in ("demo@example.com", "SYNTHETIC_TURN", IN):
        assert value not in str(logs) + caplog.text


async def test_real_concurrency_and_admission(caplog):
    keys = Identities("client-a", "client-b")
    rail = NemoAdapter()
    rail.sdk.check_async = AsyncMock(wraps=rail.sdk.check_async)
    logs = []
    model = AsyncMock()

    async def answer(messages):
        return messages[-1].content

    model.complete.side_effect = answer
    app = create_app(
        model, rail=rail, access=load_access(keys.settings(limit=5)), audit_sink=logs.append
    )
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        no_auth = await client.post(CHAT, content=b"{")
        assert no_auth.status_code == 401
        rail.sdk.check_async.assert_not_called()

        async def run(i):
            name = "client-a" if i % 2 else "client-b"
            content = f"SYNTHETIC_{i}"
            r = await client.post(
                CHAT,
                json={"messages": [{"role": "user", "content": content}]},
                headers=keys.headers(name),
            )
            assert (
                r.status_code == 200 and r.json()["choices"][0]["message"]["content"] == content
            )
            return r.headers["x-request-id"], name

        jobs = await asyncio.gather(*(run(i) for i in range(10)))
        limited = await client.post(CHAT, content=b"{", headers=keys.headers())
        assert limited.status_code == 429
    assert model.complete.await_count == 10 and rail.sdk.check_async.await_count == 20
    assert len(dict(jobs)) == 10
    events = list(map(json.loads, logs))
    for rid, name in jobs:
        group = [e for e in events if e["request_id"] == rid]
        assert len(group) == 7 and all(e["client_id"] == name for e in group)
    keys.check_private(caplog.text + str(logs))
    assert "SYNTHETIC_" not in caplog.text + str(logs)


@pytest.mark.parametrize("kind", ["unknown", "missing", "modified", "mismatch", "failure"])
async def test_bad_sdk_result_is_failure(kind):
    rail = NemoAdapter()
    from nemoguardrails.rails.llm.options import RailsResult

    bad = {
        "unknown": {"status": "allow"},
        "missing": None,
        "modified": RailsResult(status="modified", content="other"),
        "mismatch": RailsResult(status="passed", content="other"),
        "failure": RailsResult(
            status="blocked", rail="regex check input", reason="component error", content=""
        ),
    }
    rail.sdk.check_async = AsyncMock(return_value=bad[kind])
    await rail.startup()
    try:
        with pytest.raises(EngineError, match="nemo_result_invalid"):
            await rail.check("input", [{"role": "user", "content": "SYNTHETIC"}])
    finally:
        await rail.shutdown()


def test_no_external_socket_during_initialization_and_checks():
    # Fresh interpreter, no SDK already in memory. Scope is Python audit events only.
    code = """
import sys,asyncio
attempts=[]
def deny(event,args):
    if event in ("socket.connect","socket.getaddrinfo","socket.sendto"):
        attempts.append(event)
        raise PermissionError
sys.addaudithook(deny)
from app.security.nemo import NemoAdapter
async def exercise():
    rail=NemoAdapter()
    await rail.startup()
    try:
        for direction,role in (("input","user"),("output","assistant")):
            marker="[DEMO_NEMO_"+direction.upper()+"_BLOCK]"
            for text,action in (("ok","ALLOW"),(marker,"BLOCK")):
                result=await rail.check(direction,[dict(role=role,content=text)])
                assert result.value==action
    finally:
        await rail.shutdown()
asyncio.run(exercise())
assert not attempts
"""
    proc = subprocess.run(
        [sys.executable, "-W", "error", "-c", code],
        env=regression.child_env(),
        capture_output=True,
        text=True,
        timeout=20,
    )
    regression.check_private(proc.stdout + proc.stderr)
    assert proc.returncode == 0


async def test_mixed_requests_cancel_and_reuse(caplog):
    rail = NemoAdapter()
    entered = asyncio.Event()
    release = asyncio.Event()
    logs = []
    model = AsyncMock()

    async def answer(messages):
        text = messages[-1].content
        if text == "SYNTHETIC_WAIT":
            entered.set()
            await release.wait()
        return OUT if text == "SYNTHETIC_FIXED" else text

    model.complete.side_effect = answer
    keys = Identities("client-a", "client-b")
    app = create_app(
        model, rail=rail, access=load_access(keys.settings(limit=1)), audit_sink=logs.append
    )
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):

        async def send(text, name=None):
            return await client.post(
                CHAT,
                headers=keys.headers(name) if name else {},
                json={"messages": [{"role": "user", "content": text}]},
            )

        waiting = asyncio.create_task(send("SYNTHETIC_WAIT", "client-a"))
        await asyncio.wait_for(entered.wait(), 2)
        try:
            group = await asyncio.gather(
                send("SYNTHETIC_WAIT", "client-a"),
                send(IN),
                send("SYNTHETIC_FIXED", "client-b"),
            )
            assert [r.status_code for r in group] == [429, 401, 403]
            assert group[2].json()["error"]["code"] == "output_policy_blocked"
            assert OUT not in group[2].text
        finally:
            waiting.cancel()
            with pytest.raises(asyncio.CancelledError):
                await waiting
    # A new application must have independent queues and engine lifetime.
    next_app = regression_app(audit_sink=logs.append)
    async with (
        next_app.router.lifespan_context(next_app),
        AsyncClient(transport=ASGITransport(app=next_app), base_url="http://test") as client,
    ):

        async def post(text):
            return await client.post(
                CHAT,
                headers=regression.headers(),
                json={"messages": [{"role": "user", "content": text}]},
            )

        batch = await asyncio.gather(
            *(post(text) for text in ("[DEMO_BLOCK]", IN, OUT, "SYNTHETIC_OK"))
        )
        assert [r.status_code for r in batch] == [403, 403, 403, 200]
        assert len({r.headers["x-request-id"] for r in batch}) == 4
    assert "SYNTHETIC_" not in str(logs) + caplog.text


def test_sdk_log_redaction(caplog):
    NemoAdapter()
    log = logging.getLogger("nemoguardrails.guardrails.iorails")
    log.debug("SYNTHETIC_DEBUG")
    log.warning("SYNTHETIC_SDK_WARNING")
    assert "SYNTHETIC_" not in caplog.text
    assert caplog.text.count("nemo_component_warning") == 1
