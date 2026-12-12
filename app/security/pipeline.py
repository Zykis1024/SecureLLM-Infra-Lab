"""Compose the existing native policy with an optional, deny-only second check."""

import asyncio
import math
import os
from contextlib import asynccontextmanager
from pathlib import Path
from time import perf_counter
from typing import Protocol

from app.observability.audit import RequestAudit, Stage
from app.schemas import Message
from app.security.input_guard import check_input
from app.security.nemo import MARKERS, EngineError, NemoAdapter
from app.security.output_guard import check_output
from app.security.policies import Action
from app.security.policy_config import PolicySnapshot

MODE = "SECURELLM_GUARDRAILS_MODE"
TIMEOUT = "SECURELLM_GUARDRAILS_TIMEOUT_SECONDS"


class Rail(Protocol):
    version: str

    async def startup(self) -> None: ...
    async def shutdown(self) -> None: ...
    async def check(self, direction: str, messages: list[dict[str, str]]) -> Action: ...


class Pipeline:
    def __init__(
        self, policy: PolicySnapshot, *, rail: Rail | None = None, path: Path = MARKERS
    ):
        mode = os.environ.get(MODE, "native")
        if mode not in ("native", "hybrid") or (rail is not None and mode != "hybrid"):
            raise EngineError("guardrails_mode_invalid")
        try:
            self.timeout = float(os.environ.get(TIMEOUT, "2"))
        except ValueError:
            raise EngineError("guardrails_timeout_invalid") from None
        if not math.isfinite(self.timeout) or not 0 < self.timeout <= 60:
            raise EngineError("guardrails_timeout_invalid")
        self.policy = policy
        self.rail = rail
        if mode == "hybrid" and rail is None:
            self.rail = NemoAdapter(path)

    @asynccontextmanager
    async def lifespan(self, app):
        if self.rail is None:
            yield
            return
        try:
            async with asyncio.timeout(self.timeout):
                await self.rail.startup()
            yield
        finally:
            await self.rail.shutdown()

    async def _allowed(
        self, stage: Stage, messages: list[dict[str, str]], audit: RequestAudit
    ) -> bool:
        assert self.rail is not None
        start = perf_counter()
        try:
            async with asyncio.timeout(self.timeout):
                action = await self.rail.check(stage.lower(), messages)
            if action is not Action.ALLOW and action is not Action.BLOCK:
                raise EngineError("nemo_result_invalid")
        except Exception as exc:
            audit.rail_event(stage, None, perf_counter() - start, isinstance(exc, TimeoutError))
            raise EngineError("nemo_check_failed") from None
        audit.rail_event(stage, action, perf_counter() - start)
        return action is Action.ALLOW

    async def input(
        self, messages: list[Message], audit: RequestAudit
    ) -> tuple[Message, ...] | None:
        result = check_input(messages, self.policy.input)
        audit.decision("INPUT", result.action, result.policy_ids)
        if result.action is Action.BLOCK:
            return None
        clean = result.processed_messages
        if self.rail is not None:
            # The SDK gets a private copy. Its input regex inspects the last user turn.
            copied = [{"role": m.role, "content": m.content} for m in clean]
            if not await self._allowed("INPUT", copied, audit):
                return None
        return clean

    async def output(self, text: str, audit: RequestAudit) -> str | None:
        result = check_output(text, self.policy.output)
        clean = result.processed_text
        if result.action is not Action.BLOCK and not isinstance(clean, str):
            raise ValueError("invalid_checked_output")
        audit.decision("OUTPUT", result.action, result.policy_ids)
        if result.action is Action.BLOCK:
            return None
        if self.rail is not None:
            reply = [{"role": "assistant", "content": clean}]
            if not await self._allowed("OUTPUT", reply, audit):
                return None
        return clean
