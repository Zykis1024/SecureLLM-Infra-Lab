"""TLS client and the broker's fixed-format, one-use inference grants."""

import hashlib
import hmac
import re
import secrets
import ssl
import time
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

ROOT = Path("/identity/data")
HEX = r"^[0-9a-f]{64}$"
TOKEN = re.compile(
    r"ms1\.(east|west)\.[1-9][0-9]{0,18}\.[1-9][0-9]{0,18}\.[0-9a-f]{64}\.[0-9a-f]{64}"
)


class Binding(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    boot: str = Field(pattern=HEX)
    manifest: str = Field(pattern=HEX)
    digest: str = Field(pattern=HEX)
    request_id: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")
    timeout: int = Field(gt=0, le=15000)


def client(root=ROOT):
    ctx = ssl.create_default_context(cafile=str(root / "servers.crt"))
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.hostname_checks_common_name = False
    ctx.load_cert_chain(root / "client.crt", root / "client.key")
    return ctx


def issue(node, epoch, slot, binding, root=ROOT):
    # Each broker has only its own signing keys. Never accept a caller-supplied
    # certificate fingerprint, nonce, issuer name or clock.
    if (
        node not in ("east", "west")
        or slot not in ("a", "b", "c")
        or type(epoch) is not int
        or not 0 < epoch < 2**63
    ):
        raise ValueError("invalid_grant")
    key = (root / (slot + ".key")).read_bytes()
    pin = (root / "client.pin").read_text("ascii")
    if not re.fullmatch(HEX, pin) or not re.fullmatch(HEX.encode(), key):
        raise ValueError("invalid_grant_material")
    prefix = f"ms1.{node}.{epoch}.{int(time.time())}.{secrets.token_hex(32)}"
    transcript = "\n".join(
        (
            prefix,
            "POST",
            "/v1/chat/completions",
            slot,
            binding.boot,
            binding.manifest,
            pin,
            binding.request_id,
            str(binding.timeout),
            binding.digest,
        )
    )
    return prefix + "." + hmac.new(key, transcript.encode("ascii"), hashlib.sha256).hexdigest()
