"""Local demo policy definitions, ordered by masking precedence."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum


class Action(StrEnum):
    ALLOW = "ALLOW"
    MASK = "MASK"
    BLOCK = "BLOCK"


@dataclass(frozen=True)
class MaskRule:
    policy_id: str
    pattern: re.Pattern[str]
    replacement: str


BLOCK_MARKER = "[DEMO_BLOCK]"
OUTPUT_BLOCK_MARKER = "[DEMO_OUTPUT_BLOCK]"
MASK_RULES = (
    MaskRule(
        "EMAIL_MASK",
        re.compile(
            r"(?<![\w.+-])[\w+-]+(?:\.[\w+-]+)*@example\.(?:com|org|net)(?![\w-]|\.\w)",
            re.ASCII | re.IGNORECASE,
        ),
        "[EMAIL]",
    ),
    MaskRule(
        "CUSTOMER_ID_MASK",
        re.compile(r"(?<!\w)DEMO-CUSTOMER-[0-9]{5}(?!\w)", re.ASCII),
        "[CUSTOMER_ID]",
    ),
    MaskRule(
        "PRIVATE_ID_MASK",
        re.compile(r"(?<!\w)DEMO-PRIVATE-[0-9]{5}(?!\w)", re.ASCII),
        "[PRIVATE_ID]",
    ),
)


@dataclass(frozen=True, slots=True)
class StageRules:
    blocks: tuple[tuple[str, re.Pattern[str]], ...]
    masks: tuple[MaskRule, ...]

    def first_block(self, texts: Sequence[str]) -> str | None:
        for policy_id, pattern in self.blocks:
            if any(pattern.search(text) for text in texts):
                return policy_id
        return None


DEFAULT_INPUT = StageRules((("DEMO_BLOCK", re.compile(re.escape(BLOCK_MARKER))),), MASK_RULES)
DEFAULT_OUTPUT = StageRules(
    (("DEMO_OUTPUT_BLOCK", re.compile(re.escape(OUTPUT_BLOCK_MARKER))),), MASK_RULES
)


def mask_text(
    text: str, rules: tuple[MaskRule, ...] = MASK_RULES
) -> tuple[str, tuple[str, ...]]:
    """Replace all matching fields and report each matching rule once in policy order."""
    hits = []
    for rule in rules:
        text, count = rule.pattern.subn(rule.replacement, text)
        if count:
            hits.append(rule.policy_id)
    return text, tuple(hits)
