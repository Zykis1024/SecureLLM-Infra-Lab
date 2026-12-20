"""Bounded control-plane receipts, including real subprocess cancellation."""

import asyncio
import sys

import pytest

from app.control_kv import MAX_RECEIPT, exchange, txn_revision

pytestmark = pytest.mark.anyio


async def start(script):
    return await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        "-c",
        script,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )


@pytest.mark.parametrize("value", [True, -1, 0, "42", 1.5, 2**63, None])
async def test_invalid_revision_is_not_a_lost_race(value):
    for status in (True, False):
        with pytest.raises(ValueError):
            txn_revision({"header": {"revision": value}, "succeeded": status})


async def test_negative_receipt():
    header = {"header": {"revision": 7}}
    assert txn_revision(header) == txn_revision(header | {"succeeded": False}) == 0
    assert txn_revision(header | {"succeeded": True}) == 7
    for bad in ({}, {"header": None}, {"succeeded": 1}, {"error": ""}):
        with pytest.raises(ValueError):
            txn_revision(header | bad if bad else bad)


async def test_exchange_boundary():
    async with asyncio.timeout(8):
        proc = await start("import sys;sys.stdout.buffer.write(sys.stdin.buffer.read())")
        assert await exchange(proc, b"{}".ljust(MAX_RECEIPT)) == {}
        proc = await start("import time;print('X'*1000000,flush=True);time.sleep(60)")
        with pytest.raises(ValueError, match="receipt_limit"):
            await exchange(proc, None)
        assert proc.returncode is not None


async def test_cancel_reaps_child():
    async with asyncio.timeout(8):
        proc = await start("import time;time.sleep(60)")
        task = asyncio.create_task(exchange(proc, None))
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert proc.returncode is not None


async def test_invalid_output_is_never_a_receipt():
    for raw in (b'{"ok":true,"ok":false}', b"[" * 4000, b"[]", b'{"error":"x"}', b"\xff"):
        proc = await start("import sys;sys.stdout.buffer.write(sys.stdin.buffer.read())")
        with pytest.raises(ValueError):
            await exchange(proc, raw)
