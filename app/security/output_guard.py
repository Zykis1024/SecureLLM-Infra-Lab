"""Check a completed non-streaming reply before constructing the API response."""

from dataclasses import dataclass, field

from app.security.policies import DEFAULT_OUTPUT, Action, StageRules, mask_text


@dataclass(frozen=True)
class OutputGuardResult:
    action: Action
    policy_ids: tuple[str, ...]
    reason_code: str
    processed_text: str | None = field(repr=False)
    stage: str = field(default="OUTPUT", init=False)


def check_output(text: str, rules: StageRules = DEFAULT_OUTPUT) -> OutputGuardResult:
    """Keep whitespace intact, including empty replies. Never retain blocked text."""
    if blocked := rules.first_block((text,)):
        return OutputGuardResult(Action.BLOCK, (blocked,), "output_policy_blocked", None)

    processed, ids = mask_text(text, rules.masks)
    if ids:
        return OutputGuardResult(Action.MASK, ids, "output_masked", processed)
    return OutputGuardResult(Action.ALLOW, (), "output_allowed", processed)
