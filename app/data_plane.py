"""TLS client and the broker's fixed-format, one-use inference grants."""

import asyncio
import re
import ssl
from pathlib import Path

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.control_tls import generation, side

ROOT = Path("/identity/data")
HEX = r"^[0-9a-f]{64}$"
TOKEN = re.compile(
    r"ms1\.(east|west)\.[1-9][0-9]{0,18}\.[1-9][0-9]{0,18}\.[0-9a-f]{64}\.[0-9a-f]{64}"
)


class Binding(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    credential: str = Field(pattern=HEX)
    boot: str = Field(pattern=HEX)
    manifest: str = Field(pattern=HEX)
    digest: str = Field(pattern=HEX)
    request_id: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")
    timeout: int = Field(gt=0, le=15000)


def context(root, cert, key):
    ctx = ssl.create_default_context(cafile=str(root / "servers.crt"))
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.hostname_checks_common_name = False
    ctx.load_cert_chain(cert, key)
    return ctx


def snapshot(root=ROOT):
    cert, key = generation(root, "client")
    return cert.parent.name, context(root, cert, key)


def client(root=ROOT):
    return snapshot(root)[1]


def metrics(root=ROOT):
    try:
        cert, _ = generation(root, "client")
        expiry = int((cert.parent / "expires").read_text("ascii"))
        failures = int((root / "renewal_failures").read_text("ascii"))
        if not 0 < expiry < 2**53 or not 0 <= failures < 2**53:
            raise ValueError
    except (OSError, ValueError):
        expiry, failures = 0, 0
    return (
        f"securellm_workload_expiry_seconds {expiry}\n"
        f"securellm_workload_renewal_failures_total {failures}"
    )


async def issue(node, epoch, slot, binding, root=ROOT):
    """The broker never reads a grant key. One attempt after the etcd commit."""
    host = "vault-" + side(node)
    try:
        ctx = context(root, root / "client.crt", root / "client.key")
        async with (
            asyncio.timeout(1.2),
            httpx.AsyncClient(verify=ctx, trust_env=False, follow_redirects=False) as http,
        ):
            reply = await http.post(
                f"https://{host}:8091/sign",
                json=dict(epoch=epoch, slot=slot, binding=binding.model_dump()),
            )
            if reply.status_code == 200 and len(reply.content) < 256:
                token = reply.json()["grant"]
                if TOKEN.fullmatch(token) and token.startswith(f"ms1.{node}.{epoch}."):
                    return token
    except (httpx.HTTPError, KeyError, TypeError, ValueError, OSError):
        pass
    raise ValueError("signer_unavailable")
