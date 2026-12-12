"""Read one small, local, mapping-only policy document at app construction."""

from pathlib import Path

import yaml
from yaml.events import AliasEvent, SequenceStartEvent

from app.security.policy_config import PolicySnapshot, SecurityPolicyConfig

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "config" / "security.yaml"
MAX_BYTES = 16 * 1024


class PolicyConfigurationError(Exception):
    """Only stable error categories may leave the configuration boundary."""


class PolicyLoader(yaml.SafeLoader):
    depth = 0

    def compose_node(self, parent, index):
        event = self.peek_event()
        if (
            self.depth >= 8
            or isinstance(event, (AliasEvent, SequenceStartEvent))
            or event.anchor is not None
            or event.tag is not None
        ):
            raise yaml.YAMLError("Unsupported YAML structure")
        self.depth += 1
        try:
            return super().compose_node(parent, index)
        finally:
            self.depth -= 1

    def construct_mapping(self, node, deep=False):
        result = {}
        for key, value in node.value:
            if key.tag != "tag:yaml.org,2002:str" or key.value in result or key.value == "<<":
                raise yaml.YAMLError("Invalid or duplicate key")
            result[key.value] = self.construct_object(value, deep=True)
        return result

    def construct_scalar(self, node):
        if node.tag not in {"tag:yaml.org,2002:" + t for t in ("str", "int", "bool")}:
            raise yaml.YAMLError("Unsupported scalar")
        if node.tag == "tag:yaml.org,2002:bool" and node.value not in ("true", "false"):
            raise yaml.YAMLError("Expected true or false")
        return super().construct_scalar(node)


def load_security_policy(path: Path = DEFAULT_PATH) -> PolicySnapshot:
    category = "policy_read_failed"
    try:
        with path.open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise PolicyConfigurationError("policy_too_large")
        category = "policy_yaml_invalid"
        document = yaml.load(data.decode("utf-8"), Loader=PolicyLoader)
        category = "policy_schema_invalid"
        return SecurityPolicyConfig.model_validate(document).snapshot()
    except (OSError, yaml.YAMLError, ValueError, OverflowError):
        raise PolicyConfigurationError(category) from None
