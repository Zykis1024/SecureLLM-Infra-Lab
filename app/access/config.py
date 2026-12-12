"""Parse the three access settings once. Only fixed error codes leave this module."""

import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field

REGISTRY = "SECURELLM_API_KEY_DIGESTS"
LIMIT = "SECURELLM_RATE_LIMIT_REQUESTS"
WINDOW = "SECURELLM_RATE_LIMIT_WINDOW_SECONDS"
MAX_CLIENTS = 128
MAX_TIMESTAMPS = 100_000


class AccessConfigError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class AccessConfig:
    registry: tuple[tuple[str, str], ...] = field(repr=False)
    limit: int = 60
    window: int = 60

    def __post_init__(self) -> None:
        if not isinstance(self.registry, tuple) or len(self.registry) > MAX_CLIENTS:
            raise AccessConfigError("auth_config_invalid")
        if not self.registry:
            raise AccessConfigError("auth_registry_empty")
        clients = set()
        digests = set()
        for item in self.registry:
            if not isinstance(item, tuple) or len(item) != 2:
                raise AccessConfigError("auth_config_invalid")
            client, digest = item
            if (
                not isinstance(client, str)
                or not re.fullmatch(r"[a-z0-9_-]{1,64}", client)
                or not isinstance(digest, str)
                or not re.fullmatch(r"[0-9a-f]{64}", digest)
                or client in clients
                or digest in digests
            ):
                raise AccessConfigError("auth_config_invalid")
            clients.add(client)
            digests.add(digest)
        if (
            type(self.limit) is not int
            or not 1 <= self.limit <= 10_000
            or type(self.window) is not int
            or not 1 <= self.window <= 86_400
            or self.limit * len(clients) > MAX_TIMESTAMPS
        ):
            raise AccessConfigError("rate_limit_config_invalid")


def _integer(value: str) -> int:
    if not isinstance(value, str) or not re.fullmatch("[1-9][0-9]{0,4}", value):
        raise AccessConfigError("rate_limit_config_invalid")
    return int(value)


def load_access(env: Mapping[str, str] = os.environ) -> AccessConfig:
    raw = env.get(REGISTRY)
    if raw is None:
        raise AccessConfigError("auth_config_missing")
    if not isinstance(raw, str) or len(raw) > 32_768:
        raise AccessConfigError("auth_config_invalid")
    try:
        # Preserve pairs, including duplicate IDs, until the registry has been validated.
        pairs = json.loads(raw, object_pairs_hook=tuple)
    except (ValueError, RecursionError):
        raise AccessConfigError("auth_config_invalid") from None
    return AccessConfig(pairs, _integer(env.get(LIMIT, "60")), _integer(env.get(WINDOW, "60")))
