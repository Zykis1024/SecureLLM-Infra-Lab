"""Exercise both guards against model replies independent of the request."""

import asyncio
from unittest.mock import AsyncMock, Mock

import pytest
from httpx import ASGITransport, AsyncClient

from app.adapters import RetryableModelError
from app.schemas import Message
from app.security.output_guard import check_output
from app.security.policies import DEFAULT_OUTPUT
from tests.identities import regression, regression_app

pytestmark = pytest.mark.anyio
CHAT = "/v1/chat/completions"
PROMPT = "请返回一条模拟客户信息"
MASKED_REPLY = "测试客户的邮箱为 demo@example.com。"
BLOCKED_REPLY = "SYNTHETIC_PREFIX [DEMO_OUTPUT_BLOCK] demo@example.com"


@pytest.fixture
def model():
    return AsyncMock()


@pytest.fixture
def output_check(monkeypatch):
    spy = Mock(wraps=check_output)
    monkeypatch.setattr("app.security.pipeline.check_output", spy)
    return spy


@pytest.fixture
async def client(model):
    transport = ASGITransport(app=regression_app(model))
    async with AsyncClient(
        headers=regression.headers(), transport=transport, base_url="http://test"
    ) as c:
        yield c


async def chat(client, content=PROMPT):
    return await client.post(CHAT, json={"messages": [{"role": "user", "content": content}]})


@pytest.mark.parametrize(
    ("prompt", "forwarded"),
    [(PROMPT, PROMPT), ("客户 DEMO-CUSTOMER-12345", "客户 [CUSTOMER_ID]")],
)
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("普通回复", "普通回复"),
        (MASKED_REPLY, "测试客户的邮箱为 [EMAIL]。"),
        (BLOCKED_REPLY, None),
    ],
)
async def test_both_stages(
    client, model, output_check, caplog, prompt, forwarded, raw, expected
):
    model.complete.return_value = raw
    response = await chat(client, prompt)
    model.complete.assert_awaited_once_with((Message(role="user", content=forwarded),))
    output_check.assert_called_once_with(raw, DEFAULT_OUTPUT)
    if expected is None:
        assert response.status_code == 403
        assert response.json() == {
            "error": {
                "code": "output_policy_blocked",
                "message": "Response blocked by output policy.",
            }
        }
    else:
        assert response.status_code == 200
        assert response.json()["choices"][0]["message"] == {
            "role": "assistant",
            "content": expected,
        }
    for original in ("demo@example.com", "DEMO-CUSTOMER-12345", "SYNTHETIC_PREFIX", PROMPT):
        assert original not in response.text + caplog.text
    assert raw not in caplog.text


@pytest.mark.parametrize("broken", [False, True])
async def test_input_stop_skips_both_model_and_output(
    client, model, output_check, monkeypatch, broken
):
    if broken:
        monkeypatch.setattr(
            "app.security.pipeline.check_input", Mock(side_effect=RuntimeError())
        )
    response = await chat(client, "[DEMO_BLOCK]")
    assert response.status_code == (503 if broken else 403)
    model.complete.assert_not_called()
    output_check.assert_not_called()


@pytest.mark.parametrize(
    ("failure", "status", "code"),
    [(TimeoutError, 504, "model_timeout"), (RuntimeError, 502, "model_error")],
)
async def test_failed_model_skips_output(
    client, model, output_check, caplog, failure, status, code
):
    model.complete.side_effect = failure(MASKED_REPLY)
    response = await chat(client)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    output_check.assert_not_called()
    assert "demo@example.com" not in response.text + caplog.text


async def test_output_failure_does_not_regenerate_or_leak(client, model, output_check, caplog):
    model.complete.return_value = MASKED_REPLY
    output_check.side_effect = RetryableModelError("SYNTHETIC_EXCEPTION " + MASKED_REPLY)
    response = await chat(client)
    assert response.status_code == 503
    assert response.json() == {
        "error": {"code": "output_check_failed", "message": "Output check unavailable."}
    }
    output_check.assert_called_once_with(MASKED_REPLY, DEFAULT_OUTPUT)
    model.complete.assert_awaited_once()
    for original in ("SYNTHETIC_EXCEPTION", "demo@example.com", MASKED_REPLY):
        assert original not in response.text + caplog.text


async def test_retry_checks_only_final_success(client, model, output_check):
    model.complete.side_effect = [RetryableModelError(), MASKED_REPLY]
    response = await chat(client, "DEMO-PRIVATE-00001")
    assert response.status_code == 200
    assert response.json()["choices"][0]["message"]["content"] == "测试客户的邮箱为 [EMAIL]。"
    assert model.complete.await_count == 2
    for call in model.complete.await_args_list:
        assert call.args[0] == (Message(role="user", content="[PRIVATE_ID]"),)
    output_check.assert_called_once_with(MASKED_REPLY, DEFAULT_OUTPUT)


async def test_concurrent_output_isolation(client, model, caplog):
    async def reply(messages):
        await asyncio.sleep(0)
        return {"A": "reply A", "B": MASKED_REPLY, "C": BLOCKED_REPLY}[messages[-1].content]

    model.complete.side_effect = reply
    responses = await asyncio.gather(*(chat(client, key) for key in "ABCABC"))
    assert [r.status_code for r in responses] == [200, 200, 403] * 2
    successes = [r.json() for r in responses if r.status_code == 200]
    assert len({r["id"] for r in successes}) == 4
    assert [r["choices"][0]["message"]["content"] for r in successes] == [
        "reply A",
        "测试客户的邮箱为 [EMAIL]。",
    ] * 2
    for original in ("demo@example.com", "SYNTHETIC_PREFIX"):
        assert original not in caplog.text + "".join(r.text for r in responses)


async def test_openapi_distinguishes_input_and_output_errors(client):
    spec = (await client.get("/openapi.json")).json()
    responses = spec["paths"][CHAT]["post"]["responses"]
    for stage in ("input", "output"):
        assert f"{stage}_policy_blocked" in responses["403"]["description"]
        assert f"{stage}_check_failed" in responses["503"]["description"]
