"""Explicit cloud opt-in, separate from both Mock and the loopback contract fixture."""

import asyncio
import json
import os
import re
from pathlib import Path
from threading import Lock
from time import monotonic

import httpx

from app.access.shared import QuotaUnavailable, SharedQuota
from app.budget import MAX_OUTPUT, RATES, YUAN, Ledger, Usage
from app.deepseek_protocol import read

ENDPOINT = "https://api.deepseek.com/chat/completions"
FIXTURE = "http://probe:18080/chat/completions"


class Unavailable(Exception):
    def __init__(self, reason):
        self.reason = reason


def configured(env=os.environ):
    mode = env.get("SECURELLM_PROVIDER", "mock")
    if mode == "mock":
        return None
    shared = env.get("SECURELLM_QUOTA_BACKEND") == "redis"
    if mode == "fixture":
        return Provider(None if shared else Ledger(Path("/tmp/fixture-budget.sqlite")))
    if mode != "deepseek" or env.get("CI") or env.get("GITHUB_ACTIONS"):
        raise ValueError("provider_disabled")
    path = Path(env["DEEPSEEK_API_KEY_FILE"])
    ledger = None if shared else Path(env["SECURELLM_BUDGET_DB"])
    model = env.get("SECURELLM_DEEPSEEK_MODEL", "deepseek-flash")
    if (
        not path.is_absolute()
        or not path.is_file()
        or path.stat().st_size > 256
        or (
            ledger is not None
            and (
                not ledger.is_absolute()
                or ledger.is_symlink()
                or ledger.resolve() == path.resolve()
            )
        )
        or model not in RATES
    ):
        raise ValueError("provider_configuration")
    key = path.read_text().strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{16,200}", key):
        raise ValueError("provider_key")
    return Provider(Ledger(ledger) if ledger else None, model=model, key=key)


class Provider:
    def __init__(self, ledger, *, model="deepseek-flash", key=None, transport=None):
        if model not in RATES:
            raise ValueError("provider_model")
        self.ledger = ledger
        self.model = model
        self._key = key
        self.transport = transport
        self.connect_retries = 1
        self.active = 0
        self.failures = 0
        self.until = 0.0
        self.lock = Lock()
        self.totals = dict.fromkeys(
            (
                "calls",
                "success",
                "failed",
                "retries",
                "rejected",
                "input_tokens",
                "output_tokens",
                "cached_tokens",
                "first_content_seconds",
                "streams",
                "estimated_yuan",
            ),
            0,
        )

    def add(self, **deltas):
        with self.lock:
            for k, v in deltas.items():
                self.totals[k] += v

    def exposition(self, balances=None):
        with self.lock:
            counters = self.totals.copy()
        gauges = dict(in_flight=self.active, circuit_open=int(self.until > monotonic()))
        if not isinstance(self.ledger, SharedQuota):
            balances = self.ledger.snapshot()
        if balances is not None:
            used, left, remaining = balances
            gauges.update(
                daily_committed_yuan=used / YUAN,
                daily_remaining_yuan=left / YUAN,
                remaining_yuan=remaining / YUAN,
            )
        backend = "deepseek" if self._key else "fixture"
        lines = []
        for kind, values in (("counter", counters), ("gauge", gauges)):
            for key, value in values.items():
                name = "securellm_llm_" + key + ("_total" if kind == "counter" else "")
                lines.extend(
                    [
                        f"# TYPE {name} {kind}",
                        f'{name}{{backend="{backend}",model="{self.model}"}} {value}',
                    ]
                )
        return lines

    async def exchange(self, payload, start):
        headers = {"Accept-Encoding": "identity"}
        if self._key:
            headers["Authorization"] = "Bearer " + self._key
        url = ENDPOINT if self._key else FIXTURE
        async with httpx.AsyncClient(
            transport=self.transport,
            trust_env=False,
            follow_redirects=False,
            timeout=httpx.Timeout(35, connect=4),
        ) as client:
            for attempt in range(1 + self.connect_retries):
                try:
                    async with client.stream("POST", url, json=payload, headers=headers) as r:
                        if r.status_code != 200:
                            reason = {401: "credentials", 402: "balance", 429: "throttled"}.get(
                                r.status_code, "upstream"
                            )
                            raise Unavailable(reason)
                        return await read(r, payload["stream"], start)
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    # Only retry before a connection was established.
                    if attempt >= self.connect_retries:
                        raise
                    self.add(retries=1)
                    await asyncio.sleep(0.15)
        raise Unavailable("upstream")

    async def _reserve(self, amount):
        if not isinstance(self.ledger, SharedQuota):
            return self.ledger.reserve(amount)
        ticket = await self.ledger.reserve(amount)
        try:
            await self.ledger.dispatch(ticket)
        except (QuotaUnavailable, asyncio.CancelledError):
            # A lost dispatch reply may already have marked this ticket sent.
            # Only an undispatched hold can be cancelled. Otherwise fail closed.
            try:
                await self.ledger.cancel(ticket)
            except QuotaUnavailable:
                pass
            raise
        return ticket

    async def _settle(self, ticket, amount):
        if isinstance(self.ledger, SharedQuota):
            await self.ledger.settle(ticket, amount)
        else:
            self.ledger.settle(ticket, amount)

    async def complete(self, messages, stream):
        if self.until > monotonic() or self.active >= (1 if self.until else 2):
            self.add(rejected=1)
            raise Unavailable("circuit" if self.until else "busy")
        payload = dict(
            model=self.model,
            messages=[m.model_dump() for m in messages],
            stream=stream,
            thinking={"type": "disabled"},
            max_tokens=MAX_OUTPUT,
        )
        if stream:
            payload["stream_options"] = {"include_usage": True}
        size = len(json.dumps(payload, ensure_ascii=False).encode())
        if size > 16384:
            self.add(rejected=1)
            raise Unavailable("size")
        # Conservative headroom for the server's chat template and tokenization.
        reserve = Usage(size + 2048, MAX_OUTPUT).cost(self.model)
        # Claim the local concurrency slot before the first Redis await.
        self.active += 1
        try:
            ticket = await self._reserve(reserve)
        except (Exception, asyncio.CancelledError):
            self.active -= 1
            self.add(rejected=1)
            raise
        self.add(calls=1)
        try:
            async with asyncio.timeout(45):
                reply = await self.exchange(payload, monotonic())
            u = reply.usage
            cost = u.cost(self.model)
            await self._settle(ticket, cost)
            self.add(
                success=1,
                input_tokens=u.prompt_tokens,
                output_tokens=u.completion_tokens,
                cached_tokens=u.prompt_cache_hit_tokens,
                estimated_yuan=cost / YUAN,
                first_content_seconds=reply.first or 0,
                streams=int(stream),
            )
            self.failures = 0
            self.until = 0.0
            return reply
        except (Exception, asyncio.CancelledError) as exc:
            self.add(failed=1)
            self.failures += 1
            if self.failures >= 3 or self.until:
                self.until = monotonic() + 30
            if isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout)) or (
                isinstance(exc, Unavailable)
                and exc.reason in ("balance", "credentials", "throttled")
            ):
                await self._settle(ticket, 0)
            if isinstance(exc, httpx.TimeoutException):
                raise TimeoutError from None
            raise
        finally:
            self.active -= 1
