"""Host-only, versioned Docker profiles. No arbitrary flags or mount paths."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .images import TARGETS, require, sha

POLICY = Path("config/docker/runtime.yaml")
TMP = "/tmp:rw,nosuid,nodev,noexec,size=64m,mode=1777"


class StrictLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        mapping = {}
        for key, value in self.construct_pairs(node, deep):
            if not isinstance(key, str) or key in mapping:
                raise ValueError("duplicate or invalid field")
            mapping[key] = value
        return mapping


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, frozen=True, hide_input_in_errors=True
    )


class Profile(Strict):
    read_only: bool
    cap_drop: list[Literal["ALL"]]
    no_new_privileges: bool
    tmpfs: str | None
    pids_limit: int | None = Field(ge=32, le=512)
    stop_seconds: int = Field(ge=5, le=30)


class Gateway(Strict):
    network: Literal["bridge"]
    port: Literal["127.0.0.1::8000"]
    configuration: Literal["synthetic-env"]
    hardened_output: None


class Job(Strict):
    network: Literal["none"]
    port: None
    configuration: Literal["offline"]
    hardened_output: Literal["/results"]


class Policy(Strict):
    schema_version: int = Field(ge=1, le=1)
    user: Literal["65532:65532"]
    cpu_millis: int = Field(ge=250, le=2000)
    memory_mib: int = Field(ge=512, le=2048)
    init: bool
    baseline: Profile
    hardened: Profile
    native: Gateway
    hybrid: Gateway
    evaluation: Job

    @model_validator(mode="after")
    def constraints(self):
        for p, enabled in ((self.baseline, False), (self.hardened, True)):
            if (
                p.read_only is not enabled
                or p.no_new_privileges is not enabled
                or p.cap_drop != (["ALL"] if enabled else [])
                or p.tmpfs != (TMP if enabled else None)
                or (p.pids_limit is not None) is not enabled
                or self.init
            ):
                raise ValueError("profile violates version 1 contract")
        return self

    def select(self, target, profile):
        require(target in TARGETS and profile in ("baseline", "hardened"), "invalid selection")
        return getattr(self, target), getattr(self, profile)

    def options(self, target, profile, publish=True):
        goal, p = self.select(target, profile)
        service = publish and goal.port is not None
        args = [
            "--pull=never",
            "--cpus",
            str(self.cpu_millis / 1000),
            "--memory",
            f"{self.memory_mib}m",
            "--stop-timeout",
            str(p.stop_seconds),
            "--network",
            goal.network if service else "none",
        ]
        if service:
            args.extend(["-p", goal.port])
        if profile == "hardened":
            args.extend(
                [
                    "--user",
                    self.user,
                    "--cap-drop=ALL",
                    "--security-opt=no-new-privileges=true",
                    "--read-only",
                    "--tmpfs",
                    p.tmpfs,
                    "--pids-limit",
                    str(p.pids_limit),
                ]
            )
        return args


def load(path=POLICY):
    data = path.read_bytes()
    try:
        if len(data) > 16384 or any(
            isinstance(t, (yaml.tokens.AliasToken, yaml.tokens.AnchorToken))
            for t in yaml.scan(data)
        ):
            raise ValueError("unsupported policy")
        return Policy.model_validate(yaml.load(data, Loader=StrictLoader)), sha(data)
    except (TypeError, ValueError, yaml.YAMLError) as exc:
        raise ValueError("invalid runtime policy") from exc
