"""Local demo policy definitions, ordered by masking precedence."""

import re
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


def mask_text(text: str) -> tuple[str, tuple[str, ...]]:
    """Replace all matching fields and report each matching rule once in policy order."""
    hits = []
    for rule in MASK_RULES:
        text, count = rule.pattern.subn(rule.replacement, text)
        if count:
            hits.append(rule.policy_id)
    return text, tuple(hits)
