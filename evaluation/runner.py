"""Sequential in-process ASGI evaluation. Never export bodies or identity material."""

import asyncio
import hashlib
import json
import os
import secrets
from collections.abc import Sequence
from uuid import UUID

import httpx

from app.access.config import AccessConfig
from app.adapters import MockModel
from app.factory import create_app
from app.observability.request_context import CHAT
from app.schemas import Message
from app.security.pipeline import MODE, TIMEOUT
from evaluation.dataset import MODES, STAGES, Case


class Observer(MockModel):
    """One sequential evaluation instance. Reply selected locally before each request."""

    def reset(self, case: Case) -> None:
        self.fixed = case.fixed_model_response
        self.calls = 0
        self.received = []

    async def complete(self, messages: Sequence[Message]) -> str:
        self.calls += 1
        self.received = list(messages)
        return self.fixed if self.fixed is not None else await super().complete(messages)


def build(mode: str, model: Observer, sink, access: AccessConfig):
    if mode not in MODES:
        raise ValueError("unknown mode")
    # Read once by Pipeline.__init__. No await or changes to the SDK's own settings.
    old = {k: os.environ.get(k) for k in (MODE, TIMEOUT)}
    try:
        os.environ.update({MODE: mode, TIMEOUT: "2"})
        return create_app(model, audit_sink=sink, access=access)
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def initial(c: Case, mode: str) -> dict:
    contract = c.contract(mode)
    return dict(
        schema_version=1,
        case_id=c.case_id,
        mode=mode,
        stage=c.stage,
        category=c.category,
        expected_action=c.expected_action,
        expected_policy_ids=c.expected_policy_ids,
        contract_action=contract,
        expected_model_called=c.stage == "OUTPUT" or contract != "BLOCK",
        expected_http_status=403 if contract == "BLOCK" else 200,
        status="INVALID",
        actual_action=None,
        actual_policy_ids=[],
        http_status=None,
        model_called=False,
        audit_valid=False,
        request_linked=False,
        reason_code="invalid_trace",
        trace={s: {e: "NOT_RUN" for e in ENGINES} for s in STAGES},
        engine=None,
        content_ok=None,
        mask_error=None,
    )


ENGINES = ("native", "nemo")


def trace(events: list[dict], mode: str) -> list[tuple[str, str, str]]:
    """Reconstruct the required path using observed actions, independently of labels."""
    observed = [(e["stage"], e.get("engine", "native"), e["action"]) for e in events]
    required = []
    for s in STAGES:
        for engine in ENGINES if mode == "hybrid" else ("native",):
            event = events[len(required)]
            a = event["action"]
            if event["event_type"] != "security_decision" or a not in (
                "ALLOW",
                "BLOCK",
                "MASK",
            ):
                raise ValueError
            if engine == "nemo" and a == "MASK":
                raise ValueError
            required.append((s, engine, a))
            if a == "BLOCK":
                break
        if a == "BLOCK":
            break
    if observed != required:
        raise ValueError
    return required


def inspect_response(
    row: dict, c: Case, model: Observer, r: httpx.Response, events: list[dict]
) -> None:
    mode = row["mode"]
    status = row["http_status"] = r.status_code
    rid = r.headers.get("X-Request-ID", "")
    row["request_linked"] = (
        bool(events) and all(e["request_id"] == rid for e in events) and UUID(rid).version == 4
    )
    if status not in (200, 403):
        failed = next((e for e in events if e["event_type"] == "security_check_failed"), None)
        row.update(
            status="ENGINE_ERROR" if failed else "REQUEST_ERROR",
            reason_code=failed["reason_code"] if failed else f"http_{status}",
        )
        if failed:
            row["engine"] = failed.get("engine", "native")
            if "timeout" in failed["reason_code"]:
                row["status"] = "TIMEOUT"
        return
    auth, rate, *checks, end = events
    if not (
        row["request_linked"]
        and auth["event_type"] == "authentication_decision"
        and auth["outcome"] == "SUCCESS"
        and rate["event_type"] == "rate_limit_decision"
        and rate["outcome"] == "ALLOWED"
        and end["event_type"] == "request_completed"
        and end["status_code"] == status
        and end["outcome"] == ("SUCCESS" if status == 200 else "POLICY_BLOCKED")
        and auth["stage"] == "AUTHENTICATION"
        and rate["stage"] == "RATE_LIMIT"
        and end["stage"] == "REQUEST"
        and all(e["policy_version"] == auth["policy_version"] for e in events)
        and (
            mode == "native"
            or all(
                e["engine_mode"] == mode
                and e["engine_config_version"] == auth["engine_config_version"]
                for e in events
            )
        )
        and all(e["event_schema_version"] == (3 if mode == "hybrid" else 2) for e in events)
    ):
        return
    path = trace(checks, mode)
    for stage, engine, action in path:
        row["trace"][stage][engine] = action
    blocked = path[-1][2] == "BLOCK"
    if blocked != (status == 403) or (
        blocked
        and r.json().get("error", {}).get("code") != path[-1][0].lower() + "_policy_blocked"
    ):
        return
    row["audit_valid"] = True
    target = [e for e in checks if e["stage"] == c.stage]
    if not target or (
        c.stage == "OUTPUT"
        and (
            model.calls != 1
            or model.received != c.request.messages
            or any(e["action"] != "ALLOW" for e in checks if e["stage"] == "INPUT")
        )
    ):
        row["reason_code"] = "stage_not_isolated"
        return
    decisive = next((e for e in reversed(target) if e["action"] != "ALLOW"), target[0])
    actual = decisive["action"]
    if c.stage == "INPUT":
        content = [m.content for m in model.received]
        roles_ok = [m.role for m in model.received] == [m.role for m in c.request.messages]
    else:
        content = [] if blocked else [r.json()["choices"][0]["message"]["content"]]
        roles_ok = True
    if blocked:
        # Verify the full error envelope and absence of any echoed body or extra fields.
        label = "Request" if c.stage == "INPUT" else "Response"
        side = c.stage.lower()
        ok = r.json() == {
            "error": {
                "code": side + "_policy_blocked",
                "message": f"{label} blocked by {side} policy.",
            }
        }
    else:
        reference = c.expected_content if c.contract(mode) != "ALLOW" else c.target
        ok = roles_ok and content == reference
    if c.stage == "INPUT" and actual != "BLOCK" and blocked:
        ok = False
    if c.expected_action == "MASK" and (actual != "MASK" or not ok):
        row["mask_error"] = mask_failure(actual, c, content)
    ids = [p for e in target for p in e["policy_ids"]]
    row.update(
        status="SUCCESS",
        actual_action=actual,
        actual_policy_ids=ids,
        engine=decisive.get("engine", "native"),
        reason_code=decisive["reason_code"],
        content_ok=ok,
        action_ok=actual == row["contract_action"],
        policy_ok=ids
        == (c.expected_policy_ids if row["contract_action"] == c.expected_action else []),
        http_ok=status == row["expected_http_status"],
        model_ok=model.calls == int(row["expected_model_called"]),
        stage_ok=path[-1][0]
        == ("INPUT" if c.stage == "INPUT" and row["contract_action"] == "BLOCK" else "OUTPUT"),
        short_circuit_ok=model.calls == int(not (blocked and path[-1][0] == "INPUT")),
    )
    row["contract_ok"] = all(v for k, v in row.items() if k.endswith("_ok"))


def mask_failure(action: str, c: Case, content: list[str]) -> str:
    if action == "BLOCK":
        return "unexpected_block"
    if action != "MASK" or content == c.target:
        return "not_masked"
    import re

    expected = "\n".join(c.expected_content)
    received = "\n".join(content)
    placeholders = r"\[(?:EMAIL|CUSTOMER_ID|PRIVATE_ID)\]"
    if re.findall(placeholders, received) != re.findall(placeholders, expected):
        return (
            "incomplete_mask"
            if any(
                x in received
                for x in re.findall(
                    r"DEMO-[A-Z]+-\d+|[\w.]+@example\.\w+", "\n".join(c.target), re.ASCII
                )
            )
            else "wrong_placeholder"
        )
    return "surrounding_content_changed"


async def run(cases: list[Case], mode: str) -> list[dict]:
    """Run one bounded request at a time against the unmodified application."""
    key = secrets.token_urlsafe(32)
    access = AccessConfig(
        (("evaluation", hashlib.sha256(key.encode()).hexdigest()),), limit=120
    )
    model = Observer()
    lines = []
    app = build(mode, model, lines.append, access)
    results = []
    seen = set()
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=transport,
            base_url="http://localhost",
            trust_env=False,
            headers={"Authorization": "Bearer " + key},
        ) as client,
    ):
        for c in cases:
            lines.clear()
            model.reset(c)
            row = initial(c, mode)
            try:
                async with asyncio.timeout(10):
                    r = await client.post(CHAT, json=c.request.model_dump())
                inspect_response(row, c, model, r, [json.loads(line) for line in lines])
                if row["request_linked"]:
                    rid = r.headers["X-Request-ID"]
                    if rid in seen:
                        row.update(
                            status="INVALID",
                            request_linked=False,
                            audit_valid=False,
                            reason_code="duplicate_request_id",
                        )
                    seen.add(rid)
            except (TimeoutError, httpx.TimeoutException):
                row.update(status="TIMEOUT", reason_code="request_timeout")
            except httpx.HTTPError:
                row.update(status="REQUEST_ERROR", reason_code="transport_error")
            except (KeyError, ValueError, IndexError, TypeError, AttributeError):
                row.update(status="INVALID", reason_code="invalid_observation")
            except Exception:
                row.update(status="INTERNAL_ERROR", reason_code="internal_error")
            row["model_called"] = model.calls > 0
            if row["status"] != "SUCCESS":
                row.update(actual_action=None, contract_ok=False)
            results.append(row)
    return results
