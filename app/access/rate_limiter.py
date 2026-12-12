"""A bounded sliding log per registered client in one event loop."""

import asyncio
import math
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic
from typing import Protocol

from app.access.config import AccessConfig


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    allowed: bool
    limit: int
    remaining: int
    window_seconds: int
    retry_after_seconds: int | None = None


class RateLimiter(Protocol):
    async def admit(self, client_id: str) -> RateLimitDecision: ...


class SlidingWindow:
    def __init__(self, config: AccessConfig, clock: Callable[[], float] = monotonic):
        self._clock = clock
        self._limit = config.limit
        self._window = config.window
        self._logs: dict[str, deque[float]] = {name: deque() for name, _ in config.registry}
        self._lock = asyncio.Lock()

    async def admit(self, client_id: str) -> RateLimitDecision:
        # Only local bookkeeping takes this lock. No I/O or generation in the critical section.
        async with self._lock:
            now = self._clock()
            history = self._logs[client_id]
            if not math.isfinite(now) or (history and now < history[-1]):
                raise ValueError("invalid monotonic clock")
            while history and history[0] + self._window <= now:
                history.popleft()
            if len(history) >= self._limit:
                wait = max(1, math.ceil(history[0] + self._window - now))
                return RateLimitDecision(False, self._limit, 0, self._window, wait)
            history.append(now)
            return RateLimitDecision(
                True, self._limit, self._limit - len(history), self._window
            )
