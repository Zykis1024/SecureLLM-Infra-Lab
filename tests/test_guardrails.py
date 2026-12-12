"""Default installation tests. Inject only the secondary rail, never the gateway."""

import asyncio
import json
import subprocess
import sys
from contextlib import asynccontextmanager
from importlib.metadata import PackageNotFoundError
from importlib.util import find_spec
from unittest.mock import AsyncMock, Mock

import pytest
from httpx import ASGITransport, AsyncClient

from app.adapters import RetryableModelError
from app.observability.request_context import CHAT
from app.security import nemo
from app.security.nemo import MARKERS, EngineError
from app.security.pipeline import MODE, TIMEOUT
from app.security.policies import Action
from tests.identities import regression, regression_app

pytestmark = pytest.mark.anyio
BODY = {"messages": [{"role": "user", "content": "SYNTHETIC_BODY"}]}


@pytest.mark.parametrize("mode", ["", " ", "unknown", "nemo", "HYBRID"])
def test_invalid_mode(monkeypatch, mode):
    monkeypatch.setenv(MODE, mode)
    with pytest.raises(EngineError, match="guardrails_mode_invalid"):
        regression_app()


@pytest.mark.parametrize("value", ["", "x", "0", "-1", "inf", "nan", "61"])
def test_invalid_timeout(monkeypatch, value):
    monkeypatch.setenv(TIMEOUT, value)
    with pytest.raises(EngineError, match="guardrails_timeout_invalid"):
        regression_app()


@pytest.mark.parametrize("mode", [None, "native"])
def test_native_does_not_import_sdk(mode):
    env = regression.child_env()
    if mode:
        env[MODE] = mode
    result = subprocess.run(
        [
            sys.executable,
            "-W",
            "error",
            "-c",
            "import sys, app.main; assert 'nemoguardrails' not in sys.modules",
        ],
        env=env,
        capture_output=True,
        timeout=10,
    )
    assert result.returncode == 0
    if find_spec("nemoguardrails") is None:
        env[MODE] = "hybrid"
        failure = subprocess.run(
            [sys.executable, "-c", "import app.main"],
            env=env,
            capture_output=True,
            timeout=10,
            text=True,
        )
        regression.check_private(failure.stdout + failure.stderr)
        assert failure.returncode != 0 and "nemo_dependency_missing" in failure.stderr


@pytest.mark.parametrize("issue", ["missing", "version", "initialization"])
def test_hybrid_no_fallback(monkeypatch, issue):
    monkeypatch.setenv(MODE, "hybrid")
    expected = {
        "missing": "nemo_dependency_missing",
        "version": "nemo_version_unsupported",
        "initialization": "nemo_initialization_failed",
    }
    if issue == "missing":
        monkeypatch.setattr(nemo, "version", Mock(side_effect=PackageNotFoundError()))
    if issue == "version":
        monkeypatch.setattr(nemo, "version", lambda _: "0.0")
    if issue == "initialization":
        monkeypatch.setattr(nemo, "_build", Mock(side_effect=RuntimeError("SYNTHETIC_DETAIL")))
    with pytest.raises(EngineError) as exc:
        regression_app()
    assert str(exc.value) == expected[issue]


@pytest.mark.parametrize(
    "change",
    ["missing", "duplicate", "extra", "broken", "type", "regex", "large", "bad_version"],
)
def test_reject_bad_markers(tmp_path, change, monkeypatch):
    monkeypatch.setenv(MODE, "hybrid")
    path = tmp_path / "markers.yaml"
    base = MARKERS.read_text()
    if change != "missing":
        path.write_text(
            {
                "duplicate": base + "version: '1.0.1'",
                "extra": base + "unknown: SYNTHETIC_DETAIL",
                "broken": "version: [",
                "type": base.replace('"1.0.0"', "123"),
                "regex": base.replace("INPUT_BLOCK", "INPUT_.*"),
                "large": " " * 20000,
                "bad_version": base.replace("1.0.0", "current"),
            }[change]
        )
    with pytest.raises(EngineError, match="^nemo_config_invalid$"):
        regression_app(nemo_path=path)


@pytest.fixture
def components(monkeypatch):
    monkeypatch.setenv(MODE, "hybrid")
    rail = AsyncMock(version="1.0.0")
    rail.check.return_value = Action.ALLOW
    model = AsyncMock()
    model.complete.return_value = "SYNTHETIC_REPLY"
    return rail, model, []


@asynccontextmanager
async def running(components, **kwargs):
    rail, model, logs = components
    app = regression_app(model, rail=rail, audit_sink=logs.append, **kwargs)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers=regression.headers(),
        ) as client,
    ):
        yield client


@pytest.mark.parametrize(
    ("scenario", "status", "stages", "calls"),
    [
        ("ok", 200, ["input", "output"], 1),
        ("masked", 200, ["input", "output"], 1),
        ("native_input", 403, [], 0),
        ("native_output", 403, ["input"], 1),
        ("nemo_input", 403, ["input"], 0),
        ("nemo_output", 403, ["input", "output"], 1),
        ("bad_json", 400, [], 0),
        ("invalid", 422, [], 0),
        ("retry", 200, ["input", "output"], 2),
        ("model_failure", 502, ["input"], 1),
        ("model_timeout", 504, ["input"], 1),
    ],
)
async def test_stage_order(components, scenario, status, stages, calls, caplog):
    rail, model, logs = components
    data = BODY
    if scenario == "masked":
        data = {
            "messages": [
                {"role": r, "content": "demo@example.com"}
                for r in ("system", "assistant", "user")
            ]
        }
        model.complete.return_value = "DEMO-PRIVATE-12345"
    if scenario == "native_input":
        data = {"messages": [{"role": "user", "content": "[DEMO_BLOCK]"}]}
    if scenario == "native_output":
        model.complete.return_value = "[DEMO_OUTPUT_BLOCK]"
    if scenario == "nemo_input":
        rail.check.return_value = Action.BLOCK
    if scenario == "nemo_output":
        rail.check.side_effect = [Action.ALLOW, Action.BLOCK]
    if scenario == "retry":
        model.complete.side_effect = [RetryableModelError(), "ok"]
    if scenario in ("model_failure", "model_timeout"):
        model.complete.side_effect = (
            TimeoutError() if scenario == "model_timeout" else ValueError()
        )
    async with running(components) as client:
        if scenario == "bad_json":
            r = await client.post(
                CHAT, content=b"{", headers={"content-type": "application/json"}
            )
        else:
            r = await client.post(CHAT, json={} if scenario == "invalid" else data)
    assert r.status_code == status and r.headers["x-ratelimit-remaining"] == "59"
    assert [c.args[0] for c in rail.check.await_args_list] == stages
    assert model.complete.await_count == calls
    events = list(map(json.loads, logs))
    assert sum(e["stage"] == "REQUEST" for e in events) == 1
    assert [e["stage"].lower() for e in events if e.get("engine") == "nemo"] == stages
    assert all(e["request_id"] == r.headers["x-request-id"] for e in events)
    assert all(e["client_id"] == "client-a" and e["event_schema_version"] == 3 for e in events)
    assert "SYNTHETIC_" not in str(logs) + caplog.text
    if scenario == "masked":
        before, after = rail.check.await_args_list
        assert before.args[1] == [
            {"role": r, "content": "[EMAIL]"} for r in ("system", "assistant", "user")
        ]
        assert all(m.content == "[EMAIL]" for m in model.complete.await_args.args[0])
        assert data["messages"][0]["content"] == "demo@example.com"
        assert after.args[1] == [{"role": "assistant", "content": "[PRIVATE_ID]"}]
        assert r.json()["choices"][0]["message"]["content"] == "[PRIVATE_ID]"
    if status == 403:
        assert r.json()["error"]["code"] == scenario.split("_")[1] + "_policy_blocked"
    rail.startup.assert_awaited_once()
    rail.shutdown.assert_awaited_once()


@pytest.mark.parametrize("stage", ["input", "output"])
@pytest.mark.parametrize("kind", ["exception", "timeout", "unknown", "cancel"])
async def test_failure_and_recovery(components, monkeypatch, stage, kind, caplog):
    rail, model, logs = components
    monkeypatch.setenv(TIMEOUT, "0.04")

    async def check(direction, messages):
        if direction != stage:
            return Action.ALLOW
        if kind == "cancel":
            raise asyncio.CancelledError
        if kind == "timeout":
            await asyncio.Event().wait()
        if kind == "unknown":
            return "unexpected"
        raise RuntimeError("SYNTHETIC_DETAIL")

    rail.check.side_effect = check
    async with running(components) as client:
        if kind == "cancel":
            with pytest.raises(asyncio.CancelledError):
                await client.post(CHAT, json=BODY)
        else:
            r = await client.post(CHAT, json=BODY)
            assert r.status_code == 503 and r.json()["error"]["code"] == stage + "_check_failed"
            assert "SYNTHETIC" not in r.text
            failed, end = map(json.loads, logs[-2:])
            assert failed["stage"] == stage.upper() and failed["engine"] == "nemo"
            reason = "nemo_check_timeout" if kind == "timeout" else "nemo_check_failed"
            assert failed["reason_code"] == reason and end["outcome"] == "CHECK_UNAVAILABLE"
        assert model.complete.await_count == int(stage == "output")
        assert "SYNTHETIC" not in str(logs) + caplog.text
        rail.check.side_effect = None
        recovered = await client.post(CHAT, json=BODY)
        assert recovered.status_code == 200
        assert recovered.headers["x-ratelimit-remaining"] == "58"


async def test_failed_start_releases_resources(components, monkeypatch):
    sdk = AsyncMock()
    sdk.startup.side_effect = RuntimeError("SYNTHETIC_DETAIL")
    monkeypatch.setattr(nemo, "_build", lambda _: sdk)
    app = regression_app()
    with pytest.raises(EngineError, match="^nemo_start_failed$"):
        async with app.router.lifespan_context(app):
            pytest.fail("startup should stop")
    sdk.shutdown.assert_awaited_once()


async def test_sink_failure_preserves_rejection(components, capsys):
    rail, model, _ = components
    rail.check.return_value = Action.BLOCK
    app = regression_app(model, rail=rail, audit_sink=Mock(side_effect=ValueError()))
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        response = await client.post(CHAT, headers=regression.headers(), json=BODY)
    assert response.status_code == 403
    model.complete.assert_not_called()
    assert "audit_write_failed" in capsys.readouterr().err
