"""Opt-in shared admission and accounting. No fallback to per-worker state."""

import asyncio
import hashlib
import os
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from app.access import transactions as tx
from app.access.config import MAX_TIMESTAMPS, AccessConfig, load_access
from app.access.rate_limiter import RateLimitDecision
from app.budget import YUAN, Exhausted


class QuotaUnavailable(Exception):
    pass


class Duplicate(Exception):
    pass


def idempotency(headers: list[tuple[bytes, bytes]]) -> bytes | None:
    values = [v for k, v in headers if k.lower() == b"idempotency-key"]
    if not values:
        return None
    if len(values) != 1 or not re.fullmatch(rb"[A-Za-z0-9_.:-]{1,128}", values[0]):
        raise ValueError("invalid_idempotency_key")
    return values[0]


def configured(settings: AccessConfig, env=os.environ):
    mode = env.get("SECURELLM_QUOTA_BACKEND", "local")
    if mode == "local":
        return None
    try:
        url = urlsplit(env["SECURELLM_REDIS_URL"])
        namespace = env["SECURELLM_QUOTA_NAMESPACE"]
        if (
            mode != "redis"
            or url.scheme not in ("redis", "rediss")
            or not url.hostname
            or url.username is not None
            or url.port == 0
            or url.path not in ("", "/")
            or url.query
            or url.fragment
            or not re.fullmatch("[a-z0-9_-]{1,48}", namespace)
        ):
            raise ValueError
        password = None
        if "SECURELLM_REDIS_PASSWORD_FILE" in env:
            path = Path(env["SECURELLM_REDIS_PASSWORD_FILE"])
            if not path.is_absolute() or not path.is_file() or path.stat().st_size > 512:
                raise ValueError
            password = path.read_text().strip()
            if not password:
                raise ValueError
        client = Redis(
            host=url.hostname,
            port=url.port or 6379,
            ssl=url.scheme == "rediss",
            password=password,
            max_connections=64,
            socket_connect_timeout=0.4,
            socket_timeout=0.6,
            retry=Retry(NoBackoff(), 0),
        )
        return SharedQuota(client, settings, namespace)
    except (KeyError, OSError, ValueError):
        raise ValueError("quota_configuration") from None


class SharedQuota:
    def __init__(
        self, client, settings, namespace, *, daily=YUAN, total=10 * YUAN, lease_ms=10_000
    ):
        if not 0 < daily <= total <= 10 * YUAN or daily > YUAN or not 1 <= lease_ms <= 60_000:
            raise ValueError("quota_limits")
        self.retention = max(120, settings.window)
        periods = (self.retention + settings.window - 1) // settings.window
        if periods * settings.limit * len(settings.registry) > MAX_TIMESTAMPS:
            raise ValueError("quota_retention_capacity")
        self.client = client
        self.prefix = f"securellm:{{{namespace}}}:"
        self.limit = settings.limit
        self.window = settings.window
        self.daily = daily
        self.total = total
        self.lease = lease_ms * 1000
        # Bind the policy to the registered identity set. Rotating a bearer
        # secret for an existing identity must preserve its window.
        names = sorted(name for name, _ in settings.registry)
        registry = hashlib.sha256("\n".join(names).encode()).hexdigest()
        self.config = f"v2:{self.limit}:{self.window}:{daily}:{total}:{self.lease}:{registry}"
        self.events = Counter()

    async def _eval(self, script, keys, *args):
        try:
            async with asyncio.timeout(1):
                return await self.client.eval(script, len(keys), *keys, self.config, *args)
        except (RedisError, OSError, TimeoutError):
            self.events["unavailable"] += 1
            raise QuotaUnavailable from None

    def _receipt(self, reply, size):
        if (
            type(reply) is not list
            or len(reply) != size
            or any(type(value) is not int for value in reply)
        ):
            self.events["unavailable"] += 1
            raise QuotaUnavailable
        return reply

    async def initialize(self):
        result = await self._eval(tx.INIT, [self.prefix + "book"])
        if type(result) is not int or result not in (0, 1):
            raise QuotaUnavailable

    async def admit(self, client_id: str, key: bytes | None = None) -> RateLimitDecision:
        member = hashlib.sha256(key or uuid4().bytes).hexdigest()
        client = hashlib.sha256(client_id.encode()).hexdigest()
        reply = await self._eval(
            tx.ADMIT,
            [self.prefix + "book", self.prefix + "log:" + client],
            self.limit,
            self.window * 1_000_000,
            self.retention * 1_000_000,
            member,
        )
        code, n = self._receipt(reply, 2)
        if code == 2 and n == 0:
            self.events["duplicate"] += 1
            raise Duplicate
        if code == 0 and 0 < n <= self.window:
            self.events["limited"] += 1
            return RateLimitDecision(False, self.limit, 0, self.window, n)
        if code != 1 or not 0 <= n < self.limit:
            raise QuotaUnavailable
        self.events["admitted"] += 1
        return RateLimitDecision(True, self.limit, n, self.window)

    async def _change(self, action, ticket="", amount=0, *evidence):
        reply = await self._eval(
            tx.BUDGET,
            [self.prefix + "book", self.prefix + "deadlines"],
            action,
            "t:" + ticket,
            amount,
            self.daily,
            self.total,
            self.lease,
            *evidence,
        )
        code, day, total, expired = self._receipt(reply, 4)
        if (
            not 0 <= day <= total
            or not 0 <= expired <= 128
            or (code == 2 and action not in ("cancel", "settle", "reconcile"))
            or (action == "reserve" and code == 1 and (day > self.daily or total > self.total))
        ):
            self.events["unavailable"] += 1
            raise QuotaUnavailable
        self.events["expired"] += expired
        if code == 0 and action == "reserve":
            self.events["exhausted"] += 1
            raise Exhausted
        if code not in (1, 2):
            self.events["conflict"] += 1
            raise QuotaUnavailable
        if action != "snapshot":
            self.events[action if code == 1 else "replayed"] += 1
        return day, max(0, self.daily - day), max(0, self.total - total)

    async def reserve(self, amount):
        if type(amount) is not int or not 0 < amount <= 10**12:
            raise ValueError("invalid_reservation")
        ticket = uuid4().hex
        await self._change("reserve", ticket, amount)
        return ticket

    async def dispatch(self, ticket):
        await self._change("dispatch", ticket)

    async def cancel(self, ticket):
        await self._change("cancel", ticket)

    async def settle(self, ticket, amount):
        if type(amount) is not int or not 0 <= amount <= 10**12:
            raise ValueError("invalid_settlement")
        await self._change("settle", ticket, amount)

    async def reconcile(self, ticket: str, reserved: int, actual: int, receipt_sha256: str):
        """Operator only. Verify provider evidence outside the gateway before calling."""
        if (
            not isinstance(ticket, str)
            or not re.fullmatch("[0-9a-f]{32}", ticket)
            or type(reserved) is not int
            or not 0 < reserved <= 10**12
            or type(actual) is not int
            or not 0 <= actual <= 10**12
            or not isinstance(receipt_sha256, str)
            or not re.fullmatch("[0-9a-f]{64}", receipt_sha256)
        ):
            raise ValueError("invalid_reconciliation")
        proof = hashlib.sha256(f"{ticket}:{reserved}:{actual}:{receipt_sha256}".encode())
        return await self._change("reconcile", ticket, actual, proof.hexdigest(), reserved)

    async def snapshot(self):
        return await self._change("snapshot")

    async def outstanding(self):
        result = await self._eval(
            tx.CLOCK + "return tonumber(redis.call('HGET', KEYS[1], 'outstanding'))",
            [self.prefix + "book"],
        )
        if type(result) is not int or not 0 <= result <= 4096:
            raise QuotaUnavailable
        return result

    async def close(self):
        await self.client.aclose()


async def bootstrap():
    quota = configured(load_access())
    if quota is None:
        raise ValueError("redis_backend_required")
    try:
        await quota.initialize()
    finally:
        await quota.close()


if __name__ == "__main__":
    import sys

    if sys.argv[1:] != ["init"]:
        raise SystemExit("usage: python -m app.access.shared init")
    asyncio.run(bootstrap())
