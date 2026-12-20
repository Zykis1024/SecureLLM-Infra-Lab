"""Private software signer. Only a pinned local broker can request a bounded grant."""

import hmac
import json
import os
import secrets
import ssl
import time
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app.control_tls import PIN, AdmissionProtocol, side
from app.data_plane import Binding

ROOT = Path("/identity")


class Grant(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    epoch: int = Field(gt=0, lt=2**63)
    slot: str = Field(pattern=r"^[abc]$")
    binding: Binding


def authorized(peer, node, pin, now):
    if not peer or not PIN.fullmatch(pin):
        return False
    names, digest, begin, end = peer
    return (
        names == (("URI", "urn:broker:" + side(node)),) and digest == pin and begin <= now < end
    )


def sign(node, grant, root=ROOT):
    # The controller publishes one immutable view via atomic rename.
    ring = json.loads((root / "ring").read_bytes())
    binding = grant.binding
    pin = binding.credential
    now = int(time.time())
    if not isinstance(ring, dict) or not 1 <= len(ring) <= 2 or pin not in ring:
        raise ValueError("inactive_version")
    entry = ring[pin]
    if entry["side"] != side(node) or not entry["start"] <= now < entry["expires"]:
        raise ValueError("invalid_version")
    key = entry["keys"][grant.slot]
    if not PIN.fullmatch(key):
        raise ValueError("invalid_key")
    prefix = f"ms1.{node}.{grant.epoch}.{now}.{secrets.token_hex(32)}"
    transcript = "\n".join(
        (
            prefix,
            "POST",
            "/v1/chat/completions",
            grant.slot,
            binding.boot,
            binding.manifest,
            pin,
            binding.request_id,
            str(binding.timeout),
            binding.digest,
        )
    )
    return (
        prefix
        + "."
        + hmac.digest(key.encode("ascii"), transcript.encode("ascii"), "sha256").hex()
    )


def service():
    node = side(os.environ["CONTROL_NODE"])
    expected = (ROOT / "broker.pin").read_text("ascii")
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @api.post("/sign")
    def issue(grant: Grant, request: Request):
        peer = request.scope.get("state", {}).get("verified_peer")
        if not authorized(peer, node, expected, time.time()):
            raise HTTPException(status_code=403, detail="broker_denied")
        try:
            return {"grant": sign(node, grant)}
        except (OSError, ValueError, KeyError, TypeError):
            raise HTTPException(status_code=403, detail="version_denied") from None

    return api


def main():
    config = uvicorn.Config(
        service(),
        host="0.0.0.0",
        port=8091,
        http=AdmissionProtocol,
        proxy_headers=False,
        access_log=False,
        ws="none",
        ssl_cert_reqs=ssl.CERT_REQUIRED,
        ssl_keyfile=str(ROOT / "server.key"),
        ssl_certfile=str(ROOT / "server.crt"),
        ssl_ca_certs=str(ROOT / "brokers.crt"),
    )
    config.load()
    config.ssl.minimum_version = ssl.TLSVersion.TLSv1_3
    config.ssl.num_tickets = 0
    uvicorn.Server(config).run()


if __name__ == "__main__":
    main()
