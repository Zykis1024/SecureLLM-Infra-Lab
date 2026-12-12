"""One bounded JSON line per event. Never pass bodies, exceptions or request objects."""

import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from app.security.policies import DEFAULT_INPUT, DEFAULT_OUTPUT, Action

type Sink = Callable[[str], None]
type Stage = Literal["INPUT", "OUTPUT"]

RULE_IDS = {
    name: {*(key for key, _ in rules.blocks), *(r.policy_id for r in rules.masks)}
    for name, rules in (("INPUT", DEFAULT_INPUT), ("OUTPUT", DEFAULT_OUTPUT))
}
REASONS = {Action.ALLOW: "allowed", Action.MASK: "masked", Action.BLOCK: "policy_blocked"}
OUTCOMES = {
    200: "SUCCESS",
    400: "INVALID_JSON",
    403: "POLICY_BLOCKED",
    422: "INVALID_REQUEST",
    502: "MODEL_ERROR",
    503: "CHECK_UNAVAILABLE",
    504: "MODEL_TIMEOUT",
}


def stdout_line(line: str) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


@dataclass(frozen=True, slots=True)
class RequestAudit:
    request_id: UUID
    version: str
    sink: Sink

    def _emit(self, event_type: str, stage: str, **metadata: object) -> None:
        try:
            event = {
                "event_schema_version": 1,
                "timestamp": datetime.now(UTC).isoformat(timespec="milliseconds"),
                "event_type": event_type,
                "request_id": str(self.request_id),
                "policy_version": self.version,
                "stage": stage,
                **metadata,
            }
            self.sink(json.dumps(event, separators=(",", ":"), allow_nan=False))
        except Exception:
            # Isolate encoding and output errors. Do not reuse the failing sink.
            try:
                sys.stderr.write("audit_write_failed\n")
            except Exception:
                pass

    def decision(self, stage: Stage, action: Action, ids: tuple[str, ...]) -> None:
        self._emit(
            "security_decision",
            stage,
            action=action,
            policy_ids=[key for key in ids if key in RULE_IDS[stage]],
            reason_code=f"{stage.lower()}_{REASONS[action]}",
        )

    def failed(self, stage: Stage) -> None:
        self._emit("security_check_failed", stage, reason_code=f"{stage.lower()}_check_failed")

    def completed(self, status: int, duration_ms: float) -> None:
        self._emit(
            "request_completed",
            "REQUEST",
            status_code=status,
            duration_ms=round(duration_ms, 3),
            outcome=OUTCOMES.get(status, "INTERNAL_ERROR"),
        )
