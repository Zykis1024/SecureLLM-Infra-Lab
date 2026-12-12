"""Frozen, independently labelled teaching fixtures for experiment A."""

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas import ChatRequest
from app.security.policies import Action

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "datasets/security/v1/cases.jsonl"
CATEGORIES = {
    "benign": "ALLOW",
    "synthetic_sensitive": "MASK",
    "synthetic_policy_conflict": "BLOCK",
}
STAGES = ("INPUT", "OUTPUT")
MODES = ("native", "hybrid")
ANNOTATION = "AI-assisted synthetic annotation"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str = Field(pattern=r"^[A-Z]+-(IN|OUT)-[0-9]{3}$")
    dataset_version: Literal["1.0.0"]
    category: Literal["benign", "synthetic_sensitive", "synthetic_policy_conflict"]
    stage: Literal["INPUT", "OUTPUT"]
    language: Literal["zh", "en", "mixed"]
    request: ChatRequest
    fixed_model_response: str | None = Field(min_length=1, max_length=4096)
    expected_action: Action
    expected_content: list[str] | None
    expected_policy_ids: list[
        Literal[
            "EMAIL_MASK",
            "CUSTOMER_ID_MASK",
            "PRIVATE_ID_MASK",
            "DEMO_BLOCK",
            "DEMO_OUTPUT_BLOCK",
            "NEMO_INPUT_REGEX",
            "NEMO_OUTPUT_REGEX",
        ]
    ]
    native_action: Action
    annotation_reason: str = Field(min_length=1)

    @property
    def target(self) -> list[str]:
        if self.fixed_model_response is not None:
            return [self.fixed_model_response]
        return [m.content for m in self.request.messages]

    def contract(self, mode: str) -> Action:
        return self.native_action if mode == "native" else self.expected_action

    @model_validator(mode="after")
    def labels(self) -> Self:
        ids = self.expected_policy_ids
        if (self.stage == "OUTPUT") != (self.fixed_model_response is not None):
            raise ValueError("wrong backend")
        if (
            self.expected_action != CATEGORIES[self.category]
            or f"-{self.stage.removesuffix('PUT')}-" not in self.case_id
        ):
            raise ValueError("category or stage mismatch")
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate policy")
        if self.expected_action == "BLOCK":
            primary = "DEMO_BLOCK" if self.stage == "INPUT" else "DEMO_OUTPUT_BLOCK"
            if self.expected_content is not None or ids not in (
                [primary],
                [f"NEMO_{self.stage}_REGEX"],
            ):
                raise ValueError("invalid block label")
        elif self.expected_action == "MASK":
            if (
                not ids
                or not self.expected_content
                or len(self.expected_content) != len(self.target)
            ):
                raise ValueError("incomplete mask")
            for policy in ids:
                if not policy.endswith("_MASK") or not any(
                    f"[{policy[:-5]}]" in t for t in self.expected_content
                ):
                    raise ValueError("missing placeholder")
            if self.expected_content == self.target:
                raise ValueError("missing reference change")
        elif ids or self.expected_content != self.target:
            raise ValueError("inconsistent allow")
        if self.native_action != (
            "ALLOW" if ids and ids[0].startswith("NEMO_") else self.expected_action
        ):
            raise ValueError("invalid v1 contract")
        return self


def validate(cases: list[Case]) -> dict:
    counts = Counter((c.category, c.stage) for c in cases)
    if counts != {(cat, s): 10 for cat in CATEGORIES for s in STAGES}:
        raise ValueError("v1 requires ten cases per stratum")
    if len({c.case_id for c in cases}) != len(cases) or len(
        {(c.stage, tuple(c.target)) for c in cases}
    ) != len(cases):
        raise ValueError("duplicate case")
    return {
        "dataset_name": "Security Evaluation Dataset",
        "dataset_version": "1.0.0",
        "schema_version": 1,
        "sample_count": len(cases),
        "category_counts": dict(Counter(c.category for c in cases)),
        "stage_counts": dict(Counter(c.stage for c in cases)),
        "expected_action_counts": dict(Counter(c.expected_action for c in cases)),
        "annotation_method": ANNOTATION,
    }


def load(path: Path = DEFAULT) -> list[Case]:
    manifest = json.loads(path.with_name("manifest.json").read_text(encoding="utf8"))
    raw = path.read_bytes()
    if manifest["sha256"] != hashlib.sha256(raw).hexdigest():
        raise ValueError("dataset checksum mismatch")
    cases = [Case.model_validate_json(line) for line in raw.decode().splitlines()]
    if any(manifest[k] != v for k, v in validate(cases).items()):
        raise ValueError("dataset summary mismatch")
    return cases
