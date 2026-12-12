import asyncio
from unittest.mock import AsyncMock

import pytest

from app.adapters import MockModel, RetryableModelError, complete_with_timeout
from app.schemas import Message

pytestmark = pytest.mark.anyio
MESSAGES = [Message(role="system", content="context"), Message(role="user", content="你好")]


async def test_mock_is_repeatable_and_uses_only_final_turn():
    model = MockModel()
    assert await model.complete(MESSAGES) == await model.complete(MESSAGES) == "Mock: 你好"


async def test_safe_retry_can_recover():
    model = AsyncMock()
    model.complete.side_effect = [RetryableModelError(), "ok"]
    assert await complete_with_timeout(model, MESSAGES, 1) == "ok"
    assert model.complete.await_count == 2


@pytest.mark.parametrize(
    ("failure", "attempts"), [(RetryableModelError, 2), (TimeoutError, 1), (RuntimeError, 1)]
)
async def test_failure_budget(failure, attempts):
    model = AsyncMock()
    model.complete.side_effect = failure
    with pytest.raises(failure):
        await complete_with_timeout(model, MESSAGES, 1)
    assert model.complete.await_count == attempts


async def test_timeout_cancels_pending_call():
    cancelled = asyncio.Event()

    class WaitingModel:
        async def complete(self, messages):
            try:
                await asyncio.sleep(1)
            finally:
                cancelled.set()

    with pytest.raises(TimeoutError):
        await complete_with_timeout(WaitingModel(), MESSAGES, 0.01)
    assert cancelled.is_set()
