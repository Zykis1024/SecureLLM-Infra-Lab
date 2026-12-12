"""Optional offline NeMo boundary. Never import the SDK on the native path."""

import logging
import os
import re
import sys
import warnings
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from app.security.policies import Action
from app.security.policy_loader import MAX_BYTES, PolicyLoader

MARKERS = Path(__file__).resolve().parents[2] / "config/nemo/markers.yaml"
SDK_VERSION = "0.25.0"


class EngineError(RuntimeError):
    """Only fixed, non-sensitive categories cross the framework boundary."""


class Markers(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    version: str = Field(pattern=r"^[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}$")
    input_marker: str = Field(pattern=r"^\[DEMO_NEMO_INPUT_[A-Z0-9_]{1,40}\]$")
    output_marker: str = Field(pattern=r"^\[DEMO_NEMO_OUTPUT_[A-Z0-9_]{1,40}\]$")

    def config(self) -> dict:
        # Only allow escaped literals, no user-defined code, model or endpoint settings.
        patterns = {
            direction: {"patterns": [re.escape(marker)]}
            for direction, marker in (
                ("input", self.input_marker),
                ("output", self.output_marker),
            )
        }
        return {
            "models": [],
            "rails": {
                "config": {"regex_detection": patterns},
                "input": {"flows": ["regex check input"]},
                "output": {"flows": ["regex check output"]},
            },
        }


def read_markers(path: Path) -> Markers:
    try:
        with path.open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError
        return Markers.model_validate(yaml.load(data.decode("utf-8"), Loader=PolicyLoader))
    except (OSError, yaml.YAMLError, ValueError, OverflowError):
        raise EngineError("nemo_config_invalid") from None


def _sdk_notice(record: logging.LogRecord) -> bool:
    # Sanitize at the source before handlers or propagation can observe SDK arguments.
    if record.levelno < logging.WARNING:
        return False
    record.msg = "nemo_component_warning"
    record.args = ()
    record.exc_info = record.exc_text = record.stack_info = None
    return True


def _prepare_sdk():
    os.environ["NEMO_GUARDRAILS_NO_USAGE_STATS"] = "1"
    logging.getLogger("nemoguardrails").setLevel(logging.WARNING)


def _protect_sdk_logs() -> None:
    # A child named a.b.c may have no logger named a.b. Ancestor filters do not apply.
    # Include lazy regex modules before the first check, and any loaded SDK modules.
    names = {"nemoguardrails", "nemoguardrails.library.regex.actions"}
    names.update(name for name in tuple(sys.modules) if name.startswith("nemoguardrails."))
    for name in names:
        logging.getLogger(name).addFilter(_sdk_notice)


def _build(markers: Markers):
    if version("nemoguardrails") != SDK_VERSION:
        raise EngineError("nemo_version_unsupported")
    _prepare_sdk()
    from nemoguardrails import Guardrails, RailsConfig
    from nemoguardrails.guardrails.iorails import IORails

    _protect_sdk_logs()
    # 0.25.0 reads its own deprecated default during validation (no NIM configured).
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message=(
                r"^Use 'nim_base_url' instead\. "
                r"This field will be removed in a future version\.$"
            ),
            category=DeprecationWarning,
            module=r"^nemoguardrails\.library\.jailbreak_detection\.rail_config$",
        )
        config = RailsConfig.from_content(config=markers.config())
    sdk = Guardrails(config, require_iorails=True)
    _protect_sdk_logs()
    if not isinstance(sdk.rails_engine, IORails):
        raise EngineError("nemo_engine_unsupported")
    return sdk


class NemoAdapter:
    def __init__(self, path: Path = MARKERS):
        markers = read_markers(path)
        self.version = markers.version
        try:
            self.sdk = _build(markers)
        except EngineError:
            raise
        except (ImportError, PackageNotFoundError):
            raise EngineError("nemo_dependency_missing") from None
        except Exception:
            raise EngineError("nemo_initialization_failed") from None
        self.ready = False

    async def startup(self):
        try:
            await self.sdk.startup()
        except Exception:
            raise EngineError("nemo_start_failed") from None
        _protect_sdk_logs()
        self.ready = True

    async def shutdown(self):
        self.ready = False
        try:
            await self.sdk.shutdown()
        except Exception:
            raise EngineError("nemo_shutdown_failed") from None

    async def check(self, direction: str, messages: list[dict[str, str]]) -> Action:
        from nemoguardrails.rails.llm.options import RailsResult, RailStatus, RailType

        if not self.ready or direction not in ("input", "output"):
            raise EngineError("nemo_unavailable")
        result = await self.sdk.check_async(messages=messages, rail_types=[RailType(direction)])
        if isinstance(result, RailsResult) and not result.tool_violations:
            if (
                result.status is RailStatus.PASSED
                and result.content == messages[-1]["content"]
                and result.rail is None
                and result.reason is None
            ):
                return Action.ALLOW
            name = f"regex check {direction}"
            if result.status is RailStatus.BLOCKED and result.rail == result.reason == name:
                return Action.BLOCK
        # Unexpected rewrites, component errors and unknown outcomes cannot allow content.
        raise EngineError("nemo_result_invalid")
