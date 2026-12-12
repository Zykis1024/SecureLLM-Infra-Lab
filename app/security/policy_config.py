"""Validate the entire document before compiling immutable, ordered stage rules."""

from dataclasses import dataclass
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.security.policies import DEFAULT_INPUT, DEFAULT_OUTPUT, Action, StageRules


class StrictConfig(BaseModel):
    model_config = ConfigDict(
        strict=True, frozen=True, extra="forbid", hide_input_in_errors=True
    )


class RuleConfig(StrictConfig):
    enabled: bool
    action: Literal["BLOCK", "MASK"]


def validate_stage(default: StageRules, settings: dict[str, RuleConfig]) -> None:
    marker = default.blocks[0][0]
    if settings.keys() != {marker, *(r.policy_id for r in default.masks)}:
        raise ValueError("Unexpected rule set")
    if settings[marker].action != Action.BLOCK:
        raise ValueError("Unsupported marker action")


def compile_rules(default: StageRules, settings: dict[str, RuleConfig]) -> StageRules:
    marker, pattern = default.blocks[0]
    blocks = [(marker, pattern)] if settings[marker].enabled else []
    masks = []
    for rule in default.masks:
        setting = settings[rule.policy_id]
        if not setting.enabled:
            continue
        if setting.action == Action.BLOCK:
            blocks.append((rule.policy_id, rule.pattern))
        else:
            masks.append(rule)
    return StageRules(tuple(blocks), tuple(masks))


class Stages(StrictConfig):
    input: dict[str, RuleConfig]
    output: dict[str, RuleConfig]

    @model_validator(mode="after")
    def validate_rules(self) -> Self:
        validate_stage(DEFAULT_INPUT, self.input)
        validate_stage(DEFAULT_OUTPUT, self.output)
        return self


@dataclass(frozen=True, slots=True)
class PolicySnapshot:
    schema_version: int
    policy_version: str
    input: StageRules
    output: StageRules


class SecurityPolicyConfig(StrictConfig):
    schema_version: int = Field(ge=1, le=1)
    policy_version: str = Field(max_length=32, pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$")
    policies: Stages

    def snapshot(self) -> PolicySnapshot:
        return PolicySnapshot(
            self.schema_version,
            self.policy_version,
            compile_rules(DEFAULT_INPUT, self.policies.input),
            compile_rules(DEFAULT_OUTPUT, self.policies.output),
        )
