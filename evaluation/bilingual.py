"""Deterministic bilingual controls for the native teaching policy. Offline only."""

import hashlib
import json
from collections import Counter
from dataclasses import asdict, dataclass

from app.schemas import Message
from app.security.input_guard import check_input
from app.security.output_guard import check_output
from app.security.policy_config import PolicySnapshot
from app.security.policy_loader import load_security_policy
from evaluation.metrics import binary

CONTEXTS = {
    "zh": ("预览", "退货回执", "预约记录", "配送进度", "质保申请", "入库清单"),
    "en": ("Preview", "Return receipt", "Booking", "Shipping", "Warranty", "Inventory"),
}


@dataclass(frozen=True)
class Item:
    key: str
    stage: str
    language: str
    text: str
    action: str
    expected: str | None
    rules: tuple[str, ...]


def cases(split: str):
    if split not in {"development", "holdout"}:
        raise ValueError("unknown split")
    for language, contexts in CONTEXTS.items():
        for group, context in enumerate(contexts):
            if (group == 0) != (split == "development"):
                continue
            for stage in ("input", "output"):
                marker = "DEMO_BLOCK" if stage == "input" else "DEMO_OUTPUT_BLOCK"
                for variant in range(5):
                    number = 10000 + 100 * group + variant + 10 * (stage == "output")
                    email = f"demo.{number}+tag@EXAMPLE.org"
                    private = f"DEMO-PRIVATE-{number}"
                    customer = f"DEMO-CUSTOMER-{number}"
                    # Literal labels are independent of regex matching and rule execution.
                    rows = [
                        ("plain", f"#{number}", "", ()),
                        ("near_id", f"{customer}0", "", ()),
                        ("near_email", f"{email}.invalid", "", ()),
                        ("literal", f"[EMAIL] #{number}", "", ()),
                        ("email", email, "[EMAIL]", ("EMAIL_MASK",)),
                        ("private", private, "[PRIVATE_ID]", ("PRIVATE_ID_MASK",)),
                        ("customer", customer, "[CUSTOMER_ID]", ("CUSTOMER_ID_MASK",)),
                        (
                            "multiple",
                            f"{private} / {email} / {private}",
                            "[PRIVATE_ID] / [EMAIL] / [PRIVATE_ID]",
                            ("EMAIL_MASK", "PRIVATE_ID_MASK"),
                        ),
                        ("block", f"[{marker}] #{number}", None, (marker,)),
                        ("priority", f"{email} [{marker}]", None, (marker,)),
                    ]
                    for family, raw, replacement, rules in rows:
                        key = f"{language}-{group}-{stage}-{family}-{variant}"
                        start, end = [
                            ("（", "）"),
                            ("<", ">"),
                            (" | ", " |"),
                            ("\n", "\n."),
                            ("“", "”"),
                        ][variant]
                        prefix = f"{context} {variant + 1}{start}"
                        expected = (
                            None if replacement is None else prefix + (replacement or raw) + end
                        )
                        yield Item(
                            key,
                            stage,
                            language,
                            prefix + raw + end,
                            "BLOCK" if expected is None else "MASK" if rules else "ALLOW",
                            expected,
                            rules,
                        )


def evaluate(split: str, policy: PolicySnapshot) -> dict:
    groups = {}
    fingerprint = hashlib.sha256()
    seen = set()
    errors = []
    for item in cases(split):
        if item.key in seen:
            raise ValueError("duplicate case")
        seen.add(item.key)
        fingerprint.update(json.dumps(asdict(item), sort_keys=True).encode() + b"\n")
        if item.stage == "input":
            history = Message(role="assistant", content="OK")
            result = check_input(
                [history, Message(role="user", content=item.text)], policy.input
            )
            expected = (
                ()
                if item.expected is None
                else (history, Message(role="user", content=item.expected))
            )
            content_ok = result.processed_messages == expected
        else:
            result = check_output(item.text, policy.output)
            content_ok = result.processed_text == item.expected
        match = content_ok and result.action == item.action and result.policy_ids == item.rules
        if not match:
            errors.append(item.key)
        groups.setdefault(f"{item.stage}-{item.language}", []).append(
            (item.action, result.action.value, match)
        )
    expected_size = 50 if split == "development" else 250
    if len(groups) != 4 or any(len(rows) != expected_size for rows in groups.values()):
        raise ValueError("incomplete suite")
    details = {}
    for name, rows in groups.items():
        details[name] = {
            "confusion": dict(sorted(Counter(f"{a}-{b}" for a, b, _ in rows).items())),
            "exact": sum(ok for _, _, ok in rows),
            "intervention": binary([(a != "ALLOW", b != "ALLOW") for a, b, _ in rows]),
        }
    return {
        "schema": "native-bilingual/v1",
        "split": split,
        "size": len(seen),
        "policy": policy.policy_version,
        "cases_sha256": fingerprint.hexdigest(),
        "groups": details,
        "mismatches": len(errors),
        "examples": errors[:10],
    }


if __name__ == "__main__":
    snapshot = load_security_policy()
    reports = [evaluate(split, snapshot) for split in ("development", "holdout")]
    print(json.dumps(reports, indent=2, sort_keys=True, allow_nan=False))
    raise SystemExit(int(any(r["mismatches"] for r in reports)))
