import asyncio
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app, create_app

pytestmark = pytest.mark.anyio
CHAT = "/v1/chat/completions"
TURN = {"role": "user", "content": "你好"}
BODY = {"messages": [TURN]}


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def test_health(client):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_chat_contract(client):
    payload = {
        "model": "mock",
        "stream": False,
        "messages": [
            {"role": "system", "content": "example"},
            {"role": "user", "content": "first"},
            {"role": "assistant", "content": "reply"},
            {"role": "user", "content": "  你好  "},
        ],
    }
    response = await client.post(CHAT, json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["id"].startswith("chatcmpl-")
    assert data["created"] > 0
    assert data["object"] == "chat.completion"
    assert data["model"] == "mock"
    assert data["choices"] == [
        {
            "index": 0,
            "message": {"role": "assistant", "content": "Mock: 你好"},
            "finish_reason": "stop",
        }
    ]
    again = (await client.post(CHAT, json=BODY)).json()
    assert again["id"] != data["id"]
    assert again["choices"] == data["choices"]


async def test_inclusive_limits(client):
    full_turn = dict(TURN, content="x" * 4096)
    response = await client.post(CHAT, json={"messages": [full_turn] * 32})
    assert response.status_code == 200
    assert response.json()["choices"][0]["message"]["content"] == "Mock: " + "x" * 4096


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"messages": []},
        {"messages": [TURN] * 33},
        {"messages": [dict(TURN, content=" \t ")]},
        {"messages": [dict(TURN, content="x" * 4097)]},
        {"messages": [dict(TURN, content=123)]},
        {"messages": [dict(TURN, role="tool")]},
        {"messages": [dict(TURN, role="assistant")]},
        {"messages": [dict(TURN, name="extra")]},
        dict(BODY, model="unsupported"),
        dict(BODY, stream=True),
        dict(BODY, stream=0),
        dict(BODY, temperature=1),
    ],
)
async def test_invalid_request(client, payload):
    response = await client.post(CHAT, json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"
    assert response.json()["error"]["message"]


async def test_invalid_json(client):
    response = await client.post(
        CHAT, content=b'{"messages":', headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_json"


async def test_invalid_input_stays_private_and_skips_model(caplog):
    model = AsyncMock()
    transport = ASGITransport(app=create_app(model))
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        response = await c.post(CHAT, json={"messages": [{"content": "SYNTHETIC_PRIVATE"}]})
    assert response.status_code == 422
    assert "SYNTHETIC_PRIVATE" not in response.text + caplog.text
    model.complete.assert_not_awaited()


@pytest.mark.parametrize(
    ("failure", "status", "code"),
    [(TimeoutError, 504, "model_timeout"), (RuntimeError, 502, "model_error")],
)
async def test_backend_error_is_sanitized(failure, status, code, caplog):
    model = AsyncMock()
    model.complete.side_effect = failure("SYNTHETIC_DETAIL")
    transport = ASGITransport(app=create_app(model))
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        response = await c.post(CHAT, json=BODY)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert "SYNTHETIC_DETAIL" not in response.text + caplog.text


async def test_http_errors(client):
    response = await client.get(CHAT)
    assert response.status_code == 405
    assert response.headers["allow"] == "POST"
    assert response.json()["error"]["code"] == "http_error"
    assert (await client.get("/unknown")).status_code == 404


async def test_openapi_describes_error_responses(client):
    spec = (await client.get("/openapi.json")).json()
    responses = spec["paths"][CHAT]["post"]["responses"]
    assert {"200", "400", "422", "502", "504"} <= responses.keys()
    assert responses["422"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/ErrorResponse"
    )


async def test_independent_replies_and_no_prompt_logging(client, caplog):
    texts = [f"SYNTHETIC_TURN_{i}" for i in range(5)]
    replies = await asyncio.gather(
        *(client.post(CHAT, json={"messages": [dict(TURN, content=t)]}) for t in texts)
    )
    assert len({r.json()["id"] for r in replies}) == len(texts)
    for text, response in zip(texts, replies, strict=True):
        assert response.json()["choices"][0]["message"]["content"] == f"Mock: {text}"
        assert text not in caplog.text
