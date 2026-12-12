"""Check a completed non-streaming reply before constructing the API response."""

from dataclasses import dataclass, field

from app.security.policies import OUTPUT_BLOCK_MARKER, Action, mask_text


@dataclass(frozen=True)
class OutputGuardResult:
    action: Action
    policy_ids: tuple[str, ...]
    reason_code: str
    processed_text: str | None = field(repr=False)
    stage: str = field(default="OUTPUT", init=False)


def check_output(text: str) -> OutputGuardResult:
    """Keep whitespace intact, including empty replies. Never retain blocked text."""
    if OUTPUT_BLOCK_MARKER in text:
        return OutputGuardResult(
            Action.BLOCK, ("DEMO_OUTPUT_BLOCK",), "output_policy_blocked", None
        )

    processed, ids = mask_text(text)
    if ids:
        return OutputGuardResult(Action.MASK, ids, "output_masked", processed)
    return OutputGuardResult(Action.ALLOW, (), "output_allowed", processed)
