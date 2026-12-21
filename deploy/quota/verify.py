"""In-network probe. Exercise every replica directly, independent of load balancer affinity."""

import asyncio
import hashlib
import json
import math
import secrets
import socket
import sys
import time
from collections import Counter
from dataclasses import replace

import httpx
from redis.asyncio import Redis

from app.access.config import load_access
from app.access.ledger import review
from app.access.shared import Duplicate, QuotaUnavailable, SharedQuota, configured
from app.budget import Exhausted


async def expect(error, operation):
    try:
        await operation
    except error:
        return
    raise AssertionError(error.__name__)


async def transactions(client):
    legacy = SharedQuota(client, load_access(), "migration")
    await legacy.initialize()
    assert (await legacy.admit("one", b"persist")).allowed
    ticket = await legacy.reserve(77)
    await legacy.dispatch(ticket)
    book = legacy.prefix + "book"
    assert await legacy.outstanding() == 1
    await legacy.settle(ticket, 11)
    await client.hset(book, "config", "v1:" + legacy.config[3:])
    await client.hdel(book, "outstanding")
    plan = await review(legacy)
    assert plan["migratable"] and plan["counts"] == {"paid": 1}
    await expect(ValueError, review(legacy, "0" * 64))
    await client.hincrby(book, "total", 1)
    await expect(ValueError, review(legacy, plan["sha256"]))
    await client.hincrby(book, "total", -1)
    assert (await review(legacy, plan["sha256"]))["applied"]
    assert (await review(legacy))["total"] == 11
    await expect(ValueError, review(legacy, plan["sha256"]))
    await expect(Duplicate, legacy.admit("one", b"persist"))
    settings = replace(load_access(), limit=1, window=1)
    q = SharedQuota(client, settings, "edge", daily=100, total=150, lease_ms=800)
    await expect(QuotaUnavailable, q.admit("one"))
    await q.initialize()
    await q.initialize()
    other = SharedQuota(client, settings, "edge")
    await expect(QuotaUnavailable, other.initialize())
    await expect(QuotaUnavailable, other.admit("one"))
    drift = SharedQuota(
        client,
        replace(settings, registry=settings.registry[:1]),
        "edge",
        daily=100,
        total=150,
        lease_ms=800,
    )
    await expect(QuotaUnavailable, drift.admit("one"))
    assert (await q.admit("one", b"first")).allowed
    assert not (await q.admit("one")).allowed
    assert (await q.admit("two", b"first")).allowed
    offers = await asyncio.gather(*(q.reserve(20) for _ in range(16)), return_exceptions=True)
    assert sum(isinstance(x, Exhausted) for x in offers) == 11
    a, b, c, d, e = [x for x in offers if isinstance(x, str)]
    assert await q.snapshot() == (100, 0, 50)
    await asyncio.gather(q.cancel(a), q.cancel(a))
    await q.dispatch(b)
    await expect(QuotaUnavailable, q.dispatch(b))
    await expect(QuotaUnavailable, q.cancel(b))
    await asyncio.gather(q.settle(b, 7), q.settle(b, 7))
    await expect(QuotaUnavailable, q.settle(b, 8))
    await q.dispatch(c)
    await q.dispatch(d)
    await q.settle(d, 0)
    await asyncio.sleep(1.05)
    await expect(QuotaUnavailable, q.dispatch(e))
    assert await q.snapshot() == (27, 73, 123)
    # Fast-forward receipt expiry in this disposable namespace, including sent c.
    await client.zadd(q.prefix + "deadlines", {"t:" + c: 1, "t:" + b: 1})
    assert await q.snapshot() == (27, 73, 123)
    await expect(QuotaUnavailable, q.settle(c, 0))
    await expect(QuotaUnavailable, q.settle(b, 7))
    assert q.events["expired"] == 1 and q.events["replayed"] == 2
    assert (await q.admit("one", b"second")).allowed
    await expect(Duplicate, q.admit("one", b"first"))
    # Simulate UTC+8 midnight by moving the isolated test ledger to yesterday.
    book = q.prefix + "book"
    yesterday = int(await client.hget(book, "day")) - 1
    await client.hset(book, "day", yesterday)
    assert await q.snapshot() == (0, 100, 123)
    t = await q.reserve(100)
    await q.dispatch(t)
    await q.settle(t, 100)
    await client.hset(book, "day", yesterday)
    await expect(Exhausted, q.reserve(24))
    assert await q.snapshot() == (0, 100, 23)
    # Inject the outstanding cap without creating thousands of real reservations.
    held = await q.reserve(1)
    await client.hset(book, "outstanding", 4096)
    await expect(QuotaUnavailable, q.dispatch(held))
    await q.cancel(held)
    # Losing state must never initialize a fresh quota during a live request.
    await client.delete(book)
    await expect(QuotaUnavailable, q.admit("one"))
    await expect(QuotaUnavailable, q.reserve(1))
    return {
        "holds": 5,
        "exhausted": 11,
        "unissued_expired": q.events["expired"],
        "duplicate_transitions": q.events["replayed"],
        "lifetime_left": 23,
    }


async def observe(http, count):
    for _ in range(25):
        try:
            board = (
                await http.get("http://grafana:3000/api/dashboards/uid/shared-quota")
            ).json()["dashboard"]
            rules = (await http.get("http://prometheus:9090/api/v1/rules")).json()
            names = {
                rule["name"] for group in rules["data"]["groups"] for rule in group["rules"]
            }
            series = []
            for panel in board["panels"]:
                result = (
                    await http.get(
                        "http://prometheus:9090/api/v1/query",
                        params={"query": panel["targets"][0]["expr"]},
                    )
                ).json()["data"]["result"]
                series.append([float(x["value"][1]) for x in result])
            if (
                {"SharedLedgerBacklog", "SharedLedgerCapacity"} <= names
                and len(series) == 4
                and series[0] == [1.0] * count
                and series[1]
                and series[2] == [0.00004808]
                and series[3] == [9.99995192]
            ):
                return {"workers": count, "verified_panels": len(series)}
        except (KeyError, httpx.HTTPError, ValueError):
            pass
        await asyncio.sleep(1)
    raise AssertionError("Dashboard or shared balances not ready")


async def cutover(mode, keys):
    standby = Redis(host="standby", socket_timeout=5)
    settings = load_access()
    quota = SharedQuota(standby, settings, "promotion", daily=100, total=150)
    try:
        if mode == "checkpoint":
            async with Redis(host="redis", socket_timeout=8) as primary:
                q = SharedQuota(primary, settings, "promotion", daily=100, total=150)
                await q.initialize()
                assert (await q.admit("one", b"fixed")).allowed
                ticket = await q.reserve(80)
                await q.dispatch(ticket)
                await primary.zadd(q.prefix + "deadlines", {"t:" + ticket: 1})
                assert await q.snapshot() == (80, 20, 70)
                await expect(QuotaUnavailable, q.reconcile(ticket, 75, 11, "a" * 64))
                for _ in range(200):
                    if (await standby.info("replication"))["master_link_status"] == "up":
                        break
                    await asyncio.sleep(0.1)
                else:
                    raise RuntimeError("replication timeout")
                marker = secrets.token_hex(32)
                async with primary.client() as conn:
                    await conn.set(q.prefix + "checkpoint", marker)
                    await conn.set(q.prefix + "barrier", marker)
                    assert await conn.wait(1, 4000) == 1
                    await conn.execute_command("CLIENT", "PAUSE", 60000, "WRITE")
                    state = await conn.info("replication")
                    offset = state["master_repl_offset"]
                    for _ in range(50):
                        replica = await standby.info("replication")
                        if replica["slave_repl_offset"] >= offset:
                            break
                        await asyncio.sleep(0.05)
                    else:
                        raise RuntimeError("replica behind")
                return dict(
                    ticket=ticket, marker=marker, offset=offset, lineage=state["master_replid"]
                )

        async def promote(marker, offset, lineage):
            state = await standby.info("replication")
            if (
                state["role"] != "slave"
                or state["master_link_status"] != "down"
                or state["master_replid"] != lineage
                or state["slave_repl_offset"] < offset
                or await standby.get(quota.prefix + "barrier") != marker.encode()
                or await standby.get(quota.prefix + "checkpoint") != marker.encode()
            ):
                raise QuotaUnavailable
            await standby.execute_command("REPLICAOF", "NO", "ONE")

        lineage = keys["lineage"]
        await expect(QuotaUnavailable, promote("wrong", keys["offset"], lineage))
        await expect(QuotaUnavailable, promote(keys["marker"], 2**62, lineage))
        await expect(QuotaUnavailable, promote(keys["marker"], keys["offset"], "wrong"))
        await promote(keys["marker"], keys["offset"], lineage)
        assert (await standby.info("replication"))["role"] == "master"
        ticket = keys["ticket"]
        assert await quota.snapshot() == (80, 20, 70)
        assert (await review(quota))["counts"]["review"] == 1
        await expect(Duplicate, quota.admit("one", b"fixed"))
        await expect(QuotaUnavailable, quota.dispatch(ticket))
        await asyncio.gather(*(quota.reconcile(ticket, 80, 11, "a" * 64) for _ in range(8)))
        await expect(QuotaUnavailable, quota.reconcile(ticket, 80, 11, "b" * 64))
        await expect(QuotaUnavailable, quota.reconcile(ticket, 80, 10, "a" * 64))
        assert await quota.snapshot() == (11, 89, 139)
        assert quota.events["replayed"] == 7
        assert (await review(quota))["counts"]["resolved"] == 1
        assert await standby.hget(quota.prefix + "book", "outstanding") == b"0"
        return dict(preserved=True, stale_rejected=3, reconciled=1, replays=7, charged=11)
    finally:
        await standby.aclose()


def member(node, i):
    return hashlib.sha256(f"{node}-{i}".encode()).hexdigest()


async def verify(http, keys, mode, n):
    if mode in {"checkpoint", "promote"}:
        return await cutover(mode, keys)
    if mode == "import":
        q = configured(load_access())
        try:
            receipt = keys["restore"]
            if receipt is None:
                return {}
            seconds, usec = await q.client.time()
            now = seconds * 10**6 + usec
            day = (seconds + 28800) // 86400
            assert receipt["day"] == day and receipt["total"] == 72 * 48080
            scores = receipt["scores"]
            assert len(scores) == 72 and all(
                type(t) is int and now - 3600 * 10**6 < t <= now for t in scores
            )
            assert scores == sorted(scores)
            book = q.prefix + "book"
            log = q.prefix + "log:" + hashlib.sha256(b"bill").hexdigest()
            async with q.client.pipeline(transaction=True) as pipe:
                await pipe.watch(book, log)
                assert await pipe.hget(book, "total") == b"0" and not await pipe.exists(log)
                pipe.multi()
                pipe.hset(
                    book,
                    mapping={"day": day, "daily": receipt["total"], "total": receipt["total"]},
                )
                pipe.zadd(log, {member(keys["node"], i): t for i, t in enumerate(scores)})
                pipe.expire(log, 3601)
                await pipe.execute()
            assert (await review(q))["total"] == receipt["total"]
            return {"restored": 72}
        finally:
            await q.close()
    hosts = sorted({x[4][0] for x in socket.getaddrinfo("gateway", 8000, socket.AF_INET)})
    assert len(hosts) == n
    roots = [f"http://{host}:8000" for host in hosts]
    concurrency = 96 if mode == "burst" else 24
    gate = asyncio.Semaphore(concurrency)

    async def post(i, actor, key, model="mock"):
        headers = {"Authorization": "Bearer " + keys[actor], "Idempotency-Key": key}
        payload = {"model": model, "messages": [{"role": "user", "content": "hello"}]}
        async with gate:
            start = time.perf_counter()
            r = await http.post(
                roots[i % n] + "/v1/chat/completions", json=payload, headers=headers
            )
            return r, (time.perf_counter() - start) * 1000

    if mode in ("active", "survivor"):
        node = keys["node"]
        start = (72 if keys["restore"] else 0) + 24 * keys["cycle"]
        start += 12 if mode == "survivor" else 0
        if start:
            for i in range(n):
                for index in (0, start - 1):
                    response, _ = await post(i, "bill", f"{node}-{index}", "deepseek-flash")
                    assert response.status_code == 409
        for i in range(start, start + 12):
            response, _ = await post(i, "bill", f"{node}-{i}", "deepseek-flash")
            assert response.status_code == 200
            await asyncio.sleep(0.25)
        q = configured(load_access())
        try:
            state = await review(q)
            assert (
                state["outstanding"] == 0
                and state["daily"] == state["total"] == (start + 12) * 48080
            )
            log = q.prefix + "log:" + hashlib.sha256(b"bill").hexdigest()
            entries = dict(await q.client.zrange(log, 0, -1, withscores=True))
            assert len(entries) == start + 12
            scores = [int(entries[member(node, i).encode()]) for i in range(start + 12)]
            return dict(day=state["day"], total=state["total"], scores=scores)
        finally:
            await q.close()
    if mode in ("one", "two", "four", "burst"):
        requests = 1200 if mode == "burst" else 400
        q = configured(load_access())
        try:
            before = await q.client.time()
            start = time.perf_counter()
            batch = await asyncio.gather(*(post(i, mode, f"run-{i}") for i in range(requests)))
            elapsed = time.perf_counter() - start
            after = await q.client.time()
        finally:
            await q.close()
        begin = before[0] * 10**6 + before[1]
        end = after[0] * 10**6 + after[1]
        assert 0 < end - begin < 60_000_000
        statuses = Counter(r.status_code for r, _ in batch)
        assert statuses == {200: 100, 429: requests - 100} and elapsed < 60, statuses
        remaining = [
            int(r.headers["x-ratelimit-remaining"]) for r, _ in batch if r.status_code == 200
        ]
        assert sorted(remaining) == list(range(100))
        assert all(
            1 <= int(r.headers["retry-after"]) <= 60
            and r.headers["x-ratelimit-remaining"] == "0"
            for r, _ in batch
            if r.status_code == 429
        )
        ms = sorted(t for _, t in batch)
        return {
            "replicas": n,
            "concurrency": concurrency,
            "redis_start_us": begin,
            "redis_end_us": end,
            "accepted_per_worker": [
                sum(r.status_code == 200 for r, _ in batch[i::n]) for i in range(n)
            ],
            "statuses": dict(sorted(statuses.items())),
            "over_admitted": max(0, statuses[200] - 100),
            "requests_per_second": round(requests / elapsed, 2),
            **{
                f"p{p}_ms": round(ms[math.ceil(p * len(ms) / 100) - 1], 2) for p in (50, 95, 99)
            },
        }
    if mode == "down":
        for i, root in enumerate(roots):
            r, _ = await post(i, "new", "after")
            assert r.status_code == 503 and "rate_limit_unavailable" in r.text
            assert (await http.get(root + "/health")).status_code == 200
            metrics = (await http.get(root + "/metrics")).text
            assert "securellm_shared_quota_up 0" in metrics
            assert "securellm_llm_daily_committed_yuan" not in metrics
        return {"closed_503": n, "live_200": n}
    if mode == "rerouted":
        async with Redis(host="standby", socket_timeout=5) as writer:
            q = SharedQuota(writer, load_access(), "lab")
            before = await q.snapshot()
            duplicates = await asyncio.gather(
                *(post(i, "bill", "once", "deepseek-flash") for i in range(n))
            )
            assert all(r.status_code == 409 for r, _ in duplicates)
            assert await q.snapshot() == before
            race = await asyncio.gather(
                *(post(i, "bill", "post-promotion", "deepseek-flash") for i in range(24))
            )
            codes = Counter(r.status_code for r, _ in race)
            assert codes == {200: 1, 409: 23}, codes
            assert (await q.snapshot())[0] == before[0] + 48080
            return dict(replicas=n, duplicates=n, new_charges=1, nanoyuan=48080)
    if mode == "observe":
        return await observe(http, n)
    q = configured(load_access())
    try:
        if mode == "accounting":
            race = await asyncio.gather(
                *(post(i, "bill", "once", "deepseek-flash") for i in range(24))
            )
            codes = Counter(r.status_code for r, _ in race)
            assert codes == {200: 1, 409: 23}, codes
            result = {
                "race": dict(sorted(codes.items())),
                "ledger": await transactions(q.client),
            }
        elif mode == "recovered":
            assert (await post(0, "four", "overflow"))[0].status_code == 429
            assert (await post(1, "bill", "once", "deepseek-flash"))[0].status_code == 409
            assert (await post(2, "new", "after"))[0].status_code == 200
            result = {"saturated": 429, "duplicate": 409, "fresh": 200}
        else:
            raise ValueError("mode")
        calls = 0
        for root in roots:
            metrics = (await http.get(root + "/metrics")).text
            calls += sum(
                int(x.split()[-1])
                for x in metrics.splitlines()
                if x.startswith("securellm_llm_calls_total{")
            )
        assert calls == 1, calls
        used, _, left = await q.snapshot()
        assert used == 48080 and left == 10**10 - 48080, (used, left)
        return {**result, "provider_calls": calls, "nanoyuan": used}
    finally:
        await q.close()


async def main():
    if not __debug__:
        raise RuntimeError("acceptance requires assertions")
    async with httpx.AsyncClient(trust_env=False, timeout=8) as http:
        print(
            json.dumps(await verify(http, json.load(sys.stdin), sys.argv[1], int(sys.argv[2])))
        )


if __name__ == "__main__":
    asyncio.run(main())
