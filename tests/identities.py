"""Process-local synthetic identities. Keep cleartext in the test client only."""

import hashlib
import json
import os
import secrets

import httpx

from app.access.config import LIMIT, REGISTRY, WINDOW, load_access
from app.factory import create_app


class Identities:
    def __init__(self, *clients: str):
        self._keys = {name: secrets.token_urlsafe(32) for name in clients}
        self._digests = {
            k: hashlib.sha256(v.encode()).hexdigest() for k, v in self._keys.items()
        }

    def headers(self, name="client-a"):
        return httpx.Headers({"Authorization": "Bearer " + self._keys[name]})

    def settings(self, limit=60, window=60):
        return {REGISTRY: json.dumps(self._digests), LIMIT: str(limit), WINDOW: str(window)}

    def child_env(self, **kwargs):
        # No inherited application settings or credentials.
        return {
            **{k: os.environ[k] for k in ("PATH", "LANG", "TMPDIR") if k in os.environ},
            **self.settings(**kwargs),
        }

    def check_private(self, text):
        if any(value in text for value in (*self._keys.values(), *self._digests.values())):
            raise AssertionError("Unexpected authentication material in output")


# Shared test client for the pre-existing policy regression suites. Each app has its own quota.
regression = Identities("client-a")


def regression_app(*args, **kwargs):
    return create_app(*args, access=load_access(regression.settings()), **kwargs)
