"""No sleeps. Each window is (now - window, now]."""

import asyncio

import pytest

from app.access.config import load_access
from app.access.rate_limiter import SlidingWindow
from tests.identities import Identities

pytestmark = pytest.mark.anyio


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


def build(limit=3, window=10):
    clock = Clock()
    config = load_access(Identities("a", "b").settings(limit, window))
    return SlidingWindow(config, clock), clock


async def test_window_progression():
    gate, clock = build()
    for now, allowed, remaining, wait in [
        (0, True, 2, None),
        (1, True, 1, None),
        (2, True, 0, None),
        (3, False, 0, 7),
        (9.99, False, 0, 1),
        (10, True, 0, None),
        (10, False, 0, 1),
        (12, True, 1, None),
        (1000, True, 2, None),
    ]:
        clock.now = now
        d = await gate.admit("a")
        assert (d.allowed, d.remaining, d.retry_after_seconds) == (allowed, remaining, wait)
        assert d.limit == 3 and d.window_seconds == 10


@pytest.mark.parametrize(
    ("elapsed", "retry"), [(0, 10), (0.1, 10), (1, 9), (8.99, 2), (9, 1), (9.99, 1)]
)
async def test_rounding_and_single_slot(elapsed, retry):
    gate, clock = build(1)
    assert (await gate.admit("a")).allowed
    clock.now = elapsed
    assert (await gate.admit("a")).retry_after_seconds == retry
    clock.now = 10
    assert (await gate.admit("a")).allowed


async def test_fractional_start_expires_all_simultaneous_arrivals():
    gate, clock = build()
    clock.now = 0.1
    for _ in range(3):
        assert (await gate.admit("a")).allowed
    for _ in range(20):
        assert not (await gate.admit("a")).allowed
    assert len(gate._logs["a"]) == 3
    assert (await gate.admit("b")).remaining == 2
    clock.now = 10.1
    assert (await gate.admit("a")).remaining == 2


async def test_invalid_clock_cannot_corrupt_quota_or_hold_lock():
    gate, clock = build()
    clock.now = 10
    await gate.admit("a")
    for bad in (9, float("inf"), float("nan")):
        clock.now = bad
        with pytest.raises(ValueError):
            await gate.admit("a")
    clock.now = 11
    assert (await asyncio.wait_for(gate.admit("a"), 1)).remaining == 1


async def test_unknown_client_does_not_allocate_state():
    gate, _ = build()
    with pytest.raises(KeyError):
        await gate.admit("unregistered")
    assert set(gate._logs) == {"a", "b"}


async def test_repeated_rollovers_against_reference():
    gate, clock = build(5, 7)
    accepted = []
    for t in range(90):
        clock.now = t
        for _ in range(t % 4):
            before = sum(previous > t - 7 for previous in accepted)
            result = await gate.admit("a")
            assert result.allowed == (before < 5)
            if result.allowed:
                accepted.append(t)
            assert result.remaining == max(0, 4 - before)
            assert len(gate._logs["a"]) <= 5


async def test_concurrent_frozen_clock_then_recover():
    gate, clock = build(5)
    for t in (0, 10):
        clock.now = t
        results = await asyncio.gather(*(gate.admit("a") for _ in range(12)))
        assert sorted(d.remaining for d in results if d.allowed) == [0, 1, 2, 3, 4]
        assert [d.retry_after_seconds for d in results if not d.allowed] == [10] * 7
