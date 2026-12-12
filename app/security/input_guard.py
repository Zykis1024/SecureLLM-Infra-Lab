"""Check the entire validated conversation before any model attempt."""

from collections.abc import Sequence
from dataclasses import dataclass, field

from app.schemas import Message
from app.security.policies import BLOCK_MARKER, MASK_RULES, Action, mask_text


@dataclass(frozen=True)
class GuardResult:
    action: Action
    policy_ids: tuple[str, ...]
    reason_code: str
    processed_messages: tuple[Message, ...] = field(repr=False)
    stage: str = field(default="INPUT", init=False)


def check_input(messages: Sequence[Message]) -> GuardResult:
    if any(BLOCK_MARKER in message.content for message in messages):
        return GuardResult(Action.BLOCK, ("DEMO_BLOCK",), "input_policy_blocked", ())

    hits: set[str] = set()
    processed = []
    for message in messages:
        text, ids = mask_text(message.content)
        hits.update(ids)
        processed.append(Message(role=message.role, content=text))

    if hits:
        ids = tuple(rule.policy_id for rule in MASK_RULES if rule.policy_id in hits)
        return GuardResult(Action.MASK, ids, "input_masked", tuple(processed))
    return GuardResult(Action.ALLOW, (), "input_allowed", tuple(processed))
