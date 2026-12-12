"""Model interface and a deterministic local implementation."""

import asyncio
from collections.abc import Sequence
from typing import Protocol

from app.schemas import Message


class ModelAdapter(Protocol):
    async def complete(self, messages: Sequence[Message]) -> str: ...


class MockModel:
    async def complete(self, messages: Sequence[Message]) -> str:
        return f"Mock: {messages[-1].content}"


class RetryableModelError(Exception):
    """The adapter guarantees that repeating the request is safe."""


async def complete_with_timeout(
    adapter: ModelAdapter, messages: Sequence[Message], timeout_seconds: float
) -> str:
    async def attempt() -> str:
        async with asyncio.timeout(timeout_seconds):
            return await adapter.complete(messages)

    try:
        return await attempt()
    except RetryableModelError:
        return await attempt()
