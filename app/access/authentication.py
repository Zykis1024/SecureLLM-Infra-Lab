"""Authenticate only machine-generated URL-safe bearer keys for this local service."""

import hashlib
import hmac
import re
from dataclasses import dataclass

from app.access.config import AccessConfig


@dataclass(frozen=True, slots=True)
class ClientIdentity:
    client_id: str


class Authenticator:
    def __init__(self, config: AccessConfig):
        self._registry = config.registry

    def authenticate(self, headers: list[tuple[bytes, bytes]]) -> ClientIdentity | None:
        values = [v for k, v in headers if k.lower() == b"authorization"]
        if len(values) != 1 or len(values[0]) > 135:
            return None
        match = re.fullmatch(rb"(?i:bearer) ([A-Za-z0-9_-]{43,128})", values[0])
        if match is None:
            return None
        digest = hashlib.sha256(match[1]).hexdigest()
        identity = None
        for client, expected in self._registry:
            if hmac.compare_digest(expected, digest):
                identity = ClientIdentity(client)
        return identity
