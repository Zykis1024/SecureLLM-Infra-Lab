"""Operator-only Redis inventory and compare-and-set v1 upgrade."""

import argparse
import asyncio
import hashlib
import json
import re
from collections import Counter

from app.access.config import load_access
from app.access.shared import configured

CAP = 20_000


def require(ok):
    if not ok:
        raise ValueError("ledger_inconsistent")


def inspect(book, deadlines, config):
    require(config.startswith("v2:"))
    legacy = book.get("config") == "v1:" + config[3:]
    require(legacy or book.get("config") == config)
    meta = {"config", "day", "daily", "total"}
    if not legacy:
        meta.add("outstanding")
    require(meta <= book.keys() and len(book) <= CAP)
    for field in meta - {"config"}:
        require(re.fullmatch(r"0|[1-9]\d{0,15}", book[field], re.ASCII))
        require(int(book[field]) <= 2**53 - 1)
    total, daily, day = (int(book[name]) for name in ("total", "daily", "day"))
    require(total >= daily)
    pending, current = 0, 0
    states = Counter()
    proofs, expected = set(), set()
    for name in book.keys() - meta:
        if name.startswith("proof:"):
            require(re.fullmatch("[a-f0-9]{64}", book[name]))
            continue
        require(re.fullmatch("t:[a-f0-9]{32}", name))
        match = re.fullmatch(
            r"(held|sent|paid|cancelled|review|resolved):([0-9]{1,13}):([0-9]{1,9})",
            book[name],
        )
        require(match)
        phase, amount, origin = match.groups()
        value = int(amount)
        require(int(origin) <= day and value <= 10**12)
        require(phase != "cancelled" or value == 0)
        require(phase not in ("held", "sent", "review") or value > 0)
        require(not legacy or phase not in ("review", "resolved"))
        states[phase] += 1
        pending += value
        if int(origin) == day:
            current += value
        if phase != "review":
            expected.add(name)
        if phase == "resolved":
            proofs.add("proof:" + name)
    require(proofs == {name for name in book if name.startswith("proof:")})
    require(
        expected == deadlines.keys() and all(0 < v <= 2**53 - 1 for v in deadlines.values())
    )
    require(total >= pending and daily >= current)
    outstanding = states["sent"] + states["review"]
    require(legacy or outstanding == int(book["outstanding"]) <= 4096)
    canonical = json.dumps([book, deadlines], sort_keys=True, separators=(",", ":"))
    return dict(
        version=1 if legacy else 2,
        daily=daily,
        total=total,
        day=day,
        counts=dict(states),
        outstanding=outstanding,
        migratable=legacy and not (states["held"] or outstanding),
        sha256=hashlib.sha256(canonical.encode()).hexdigest(),
    )


async def review(q, pin=None):
    book, index = (q.prefix + suffix for suffix in ("book", "deadlines"))
    async with q.client.pipeline(transaction=True) as pipe:
        await pipe.watch(book, index)
        require(await pipe.hlen(book) <= CAP and await pipe.zcard(index) <= CAP)
        fields = {
            k.decode("ascii"): v.decode("ascii") for k, v in (await pipe.hgetall(book)).items()
        }
        scores = await pipe.zrange(index, 0, CAP, withscores=True)
        require(all(score.is_integer() for _, score in scores))
        deadlines = {key.decode("ascii"): int(score) for key, score in scores}
        result = inspect(fields, deadlines, q.config)
        if pin is not None:
            require(result["migratable"] and result["sha256"] == pin)
        pipe.multi()
        if pin is not None:
            pipe.hset(book, mapping={"config": q.config, "outstanding": 0})
        else:
            pipe.hlen(book)
        await pipe.execute()
        return dict(result, applied=pin is not None)


async def main(pin):
    q = configured(load_access())
    require(q is not None)
    try:
        print(json.dumps(await review(q, pin), sort_keys=True))
    finally:
        await q.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply-v1", metavar="REVIEW_SHA256")
    asyncio.run(main(parser.parse_args().apply_v1))
