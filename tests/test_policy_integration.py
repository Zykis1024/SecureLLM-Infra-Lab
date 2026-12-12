"""Application instances keep their own validated snapshots across requests."""

import asyncio
import json
from unittest.mock import AsyncMock

import pytest
import yaml
from httpx import ASGITransport, AsyncClient

from app.observability.request_context import CHAT
from app.security.policy_loader import DEFAULT_PATH
from tests.identities import regression, regression_app

pytestmark = pytest.mark.anyio
EMAIL = "demo@example.com"
CUSTOMER = "DEMO-CUSTOMER-12345"


def make_app(tmp_path, changes, backend, lines):
    config = yaml.safe_load(DEFAULT_PATH.read_text())
    config["policy_version"] = "2.0.1"
    for stage, name, update in changes:
        config["policies"][stage][name].update(update)
    file = tmp_path / "test.yaml"
    file.write_text(yaml.safe_dump(config, sort_keys=True))
    app = regression_app(backend, policy_path=file, audit_sink=lines.append)
    file.unlink()  # No request may depend on a later read.
    return app


async def chat(app, content):
    payload = {
        "messages": [
            {"role": "system", "content": "demo"},
            {"role": "user", "content": content},
        ]
    }
    async with AsyncClient(
        headers=regression.headers(), transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.post(CHAT, json=payload)


@pytest.mark.parametrize("stage", ["input", "output"])
@pytest.mark.parametrize(
    ("key", "text"),
    [
        ("EMAIL_MASK", EMAIL),
        ("CUSTOMER_ID_MASK", CUSTOMER),
        ("PRIVATE_ID_MASK", "DEMO-PRIVATE-12345"),
    ],
)
async def test_block_precedes_other_masks_and_is_stage_local(tmp_path, stage, key, text):
    lines = []
    model = AsyncMock()
    model.complete.return_value = f"{EMAIL} {CUSTOMER} {text}"
    app = make_app(tmp_path, [(stage, key, {"action": "BLOCK"})], model, lines)
    response = await chat(app, f"{EMAIL} {CUSTOMER} {text}")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == f"{stage}_policy_blocked"
    assert model.complete.await_count == (0 if stage == "input" else 1)
    events = list(map(json.loads, lines))
    assert events[-2]["policy_ids"] == [key]
    assert events[-2]["stage"] == stage.upper()
    assert all(e["policy_version"] == "2.0.1" for e in events)


async def test_disabled_rule_only_affects_one_stage(tmp_path):
    lines = []
    model = AsyncMock()
    model.complete.return_value = EMAIL
    app = make_app(tmp_path, [("input", "EMAIL_MASK", {"enabled": False})], model, lines)
    response = await chat(app, EMAIL)
    assert model.complete.await_args.args[0][-1].content == EMAIL
    assert response.json()["choices"][0]["message"]["content"] == "[EMAIL]"
    assert [json.loads(line)["action"] for line in lines[2:-1]] == ["ALLOW", "MASK"]


async def test_multiple_blocks_use_registry_order(tmp_path):
    lines = []
    app = make_app(
        tmp_path,
        [("input", key, {"action": "BLOCK"}) for key in ("CUSTOMER_ID_MASK", "EMAIL_MASK")],
        AsyncMock(),
        lines,
    )
    assert (await chat(app, CUSTOMER + " " + EMAIL)).status_code == 403
    assert json.loads(lines[2])["policy_ids"] == ["EMAIL_MASK"]


async def test_two_apps_do_not_share_policy_or_audit_state(tmp_path):
    lines = []
    model = AsyncMock()
    model.complete.return_value = "ok"
    strict = make_app(tmp_path, [("input", "EMAIL_MASK", {"action": "BLOCK"})], model, lines)
    default = regression_app(audit_sink=lines.append)
    responses = await asyncio.gather(*(chat(app, EMAIL) for app in (strict, default) * 3))
    assert [r.status_code for r in responses] == [403, 200] * 3
    events = list(map(json.loads, lines))
    assert len(events) == 27
    for response in responses:
        group = [e for e in events if e["request_id"] == response.headers["x-request-id"]]
        assert {e["policy_version"] for e in group} == (
            {"2.0.1"} if response.status_code == 403 else {"1.0.0"}
        )
    model.complete.assert_not_called()
