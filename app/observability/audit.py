"""One bounded JSON line per event. Never pass bodies, exceptions or request objects."""

import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from app.access.authentication import ClientIdentity
from app.access.rate_limiter import RateLimitDecision
from app.observability.metrics import Metrics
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
    401: "UNAUTHENTICATED",
    409: "DUPLICATE_REQUEST",
    429: "RATE_LIMITED",
    403: "POLICY_BLOCKED",
    422: "INVALID_REQUEST",
    499: "CLIENT_DISCONNECTED",
    502: "MODEL_ERROR",
    503: "CHECK_UNAVAILABLE",
    504: "MODEL_TIMEOUT",
}


def stdout_line(line: str) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


@dataclass(slots=True)
class RequestAudit:
    request_id: UUID
    version: str
    sink: Sink
    identity: ClientIdentity | None = None
    rail_version: str | None = None
    unavailable: (
        Literal["AUTHENTICATION_UNAVAILABLE", "RATE_LIMIT_UNAVAILABLE", "MODEL_UNAVAILABLE"]
        | None
    ) = None

    metrics: Metrics | None = None
    invalid_key: bool = False

    def _emit(self, event_type: str, stage: str, **metadata: object) -> None:
        if self.metrics is not None and event_type == "security_decision":
            self.metrics.decision(stage, metadata.get("engine", "native"), metadata["action"])
        try:
            event = {
                "event_schema_version": 3 if self.rail_version else 2,
                "timestamp": datetime.now(UTC).isoformat(timespec="milliseconds"),
                "event_type": event_type,
                "request_id": str(self.request_id),
                "policy_version": self.version,
                "stage": stage,
                **metadata,
            }
            if self.rail_version:
                event["engine_mode"] = "hybrid"
                event["engine_config_version"] = self.rail_version
                if stage in ("INPUT", "OUTPUT"):
                    event.setdefault("engine", "native")
            if self.identity is not None:
                event["client_id"] = self.identity.client_id
            self.sink(json.dumps(event, separators=(",", ":"), allow_nan=False))
        except Exception:
            # Isolate encoding and output errors. Do not reuse the failing sink.
            try:
                sys.stderr.write("audit_write_failed\n")
            except Exception:
                pass

    def authentication(self, identity: ClientIdentity | None) -> None:
        self.identity = identity
        self._emit(
            "authentication_decision",
            "AUTHENTICATION",
            outcome="SUCCESS" if identity else "REJECTED",
            reason_code="authentication_succeeded" if identity else "authentication_rejected",
        )

    def idempotency(self, duplicate: bool) -> None:
        self.invalid_key = not duplicate
        self._emit(
            "rate_limit_decision",
            "RATE_LIMIT",
            outcome="REJECTED",
            reason_code="duplicate_request" if duplicate else "invalid_idempotency_key",
        )

    def admission(self, decision: RateLimitDecision) -> None:
        self._emit(
            "rate_limit_decision",
            "RATE_LIMIT",
            outcome="ALLOWED" if decision.allowed else "REJECTED",
            reason_code="rate_limit_allowed" if decision.allowed else "rate_limit_exceeded",
            limit=decision.limit,
            remaining=decision.remaining,
            window_seconds=decision.window_seconds,
            **(
                {}
                if decision.allowed
                else {"retry_after_seconds": decision.retry_after_seconds}
            ),
        )

    def access_failed(self, stage: Literal["AUTHENTICATION", "RATE_LIMIT"]) -> None:
        self.unavailable = (
            "AUTHENTICATION_UNAVAILABLE"
            if stage == "AUTHENTICATION"
            else "RATE_LIMIT_UNAVAILABLE"
        )
        self._emit(
            stage.lower() + "_failed",
            stage,
            outcome="COMPONENT_FAILED",
            reason_code=self.unavailable.lower(),
        )

    def decision(self, stage: Stage, action: Action, ids: tuple[str, ...]) -> None:
        self._emit(
            "security_decision",
            stage,
            action=action,
            policy_ids=[key for key in ids if key in RULE_IDS[stage]],
            reason_code=f"{stage.lower()}_{REASONS[action]}",
        )

    def rail_event(
        self, stage: Stage, action: Action | None, elapsed: float, timeout: bool = False
    ) -> None:
        metadata = {"engine": "nemo", "duration_ms": round(elapsed * 1000, 3)}
        if action is None:
            self._emit(
                "security_check_failed",
                stage,
                reason_code="nemo_check_timeout" if timeout else "nemo_check_failed",
                **metadata,
            )
        else:
            self._emit(
                "security_decision",
                stage,
                action=action,
                policy_ids=[f"NEMO_{stage}_REGEX"] if action is Action.BLOCK else [],
                reason_code=f"{stage.lower()}_{REASONS[action]}",
                **metadata,
            )

    def failed(self, stage: Stage) -> None:
        self._emit("security_check_failed", stage, reason_code=f"{stage.lower()}_check_failed")

    def local_call(self, version: str, outcome: str, elapsed: float) -> None:
        if outcome in (
            "model_busy",
            "model_not_ready",
            "model_unavailable",
            "runtime_untrusted",
        ):
            self.unavailable = "MODEL_UNAVAILABLE"
        if self.metrics is not None:
            self.metrics.local_call(outcome)
        self._emit(
            "local_inference",
            "MODEL",
            model="modelshield-local",
            model_version=version,
            outcome=outcome,
            duration_ms=round(elapsed * 1000, 3),
        )

    def completed(self, status: int, duration_ms: float) -> None:
        self._emit(
            "request_completed",
            "REQUEST",
            status_code=status,
            duration_ms=round(duration_ms, 3),
            outcome=self.unavailable
            if status == 503 and self.unavailable
            else "INVALID_IDEMPOTENCY_KEY"
            if status == 400 and self.invalid_key
            else OUTCOMES.get(status, "INTERNAL_ERROR"),
        )
