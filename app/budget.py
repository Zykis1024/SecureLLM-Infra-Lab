"""Conservative local yuan accounting. SQLite is shared by workers on one volume."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

YUAN = 10**9
# Nanoyuan per token at peak rates, 2026-12-15. See docs/deepseek.md.
RATES = {"deepseek-flash": (40, 2000, 8000), "deepseek-v4-pro": (300, 9000, 27000)}
MAX_OUTPUT = 512


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int
    completion_tokens: int
    prompt_cache_hit_tokens: int = 0

    def __post_init__(self):
        if not all(
            type(x) is int and 0 <= x <= 10**6
            for x in (self.prompt_tokens, self.completion_tokens, self.prompt_cache_hit_tokens)
        ):
            raise ValueError("usage")
        if self.prompt_cache_hit_tokens > self.prompt_tokens or not self.completion_tokens:
            raise ValueError("usage")

    def cost(self, model):
        hit, miss, out = RATES[model]
        cached = self.prompt_cache_hit_tokens
        return (
            cached * hit + (self.prompt_tokens - cached) * miss + self.completion_tokens * out
        )

    def public(self):
        return dict(
            prompt_tokens=self.prompt_tokens,
            completion_tokens=self.completion_tokens,
            total_tokens=self.prompt_tokens + self.completion_tokens,
            prompt_cache_hit_tokens=self.prompt_cache_hit_tokens,
        )


class Exhausted(Exception):
    pass


def today():
    return (datetime.now(UTC) + timedelta(hours=8)).date().isoformat()


class Ledger:
    """A reservation survives interruption. Unknown outcomes remain fully reserved."""

    def __init__(self, path: Path, daily=YUAN, total=10 * YUAN):
        if not 0 < daily <= total <= 10 * YUAN or daily > YUAN:
            raise ValueError("limits")
        self.path = path
        self.daily = daily
        self.total = total
        with closing(self.connect()) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS calls("
                "id INTEGER PRIMARY KEY, day TEXT NOT NULL, held INTEGER NOT NULL,"
                "paid INTEGER, CHECK(held>0 AND (paid IS NULL OR paid>=0)))"
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=0.25)

    def balances(self, db, day):
        used, all_used = db.execute(
            "SELECT coalesce(sum(CASE WHEN day=? THEN coalesce(paid,held) END),0),"
            "coalesce(sum(coalesce(paid,held)),0) FROM calls",
            (day,),
        ).fetchone()
        return used, all_used

    def snapshot(self):
        with closing(self.connect()) as db:
            used, all_used = self.balances(db, today())
            return used, max(0, self.daily - used), max(0, self.total - all_used)

    def reserve(self, amount):
        day = today()
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            used, all_used = self.balances(db, day)
            if used + amount > self.daily or all_used + amount > self.total:
                raise Exhausted
            return db.execute(
                "INSERT INTO calls(day,held) VALUES(?,?)", (day, amount)
            ).lastrowid

    def settle(self, ticket, amount):
        with closing(self.connect()) as db, db:
            changed = db.execute(
                "UPDATE calls SET paid=? WHERE id=? AND paid IS NULL", (amount, ticket)
            ).rowcount
            if changed != 1:
                raise ValueError("unknown reservation")
