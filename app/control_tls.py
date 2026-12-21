"""Admission mTLS. Peer identity comes exclusively from the TLS transport."""

import hashlib
import json
import logging
import os
import re
import ssl
import time
from pathlib import Path

import uvicorn
from fastapi import HTTPException, Request
from uvicorn.protocols.http.h11_impl import H11Protocol

ROOT = Path("/identity")
LOG = logging.getLogger("uvicorn.error")
PIN = re.compile("[0-9a-f]{64}")


def side(value):
    if value not in ("east", "west"):
        raise ValueError("invalid_identity")
    return value


def generation(root, name):
    # Read one selector per connection. Generation directories are immutable.
    version = (root / "current").read_text("ascii")
    if not PIN.fullmatch(version):
        raise ValueError("invalid_selector")
    folder = root / version
    cert = folder / (name + ".crt")
    der = ssl.PEM_cert_to_DER_cert(cert.read_text("ascii"))
    if hashlib.sha256(der).hexdigest() != version:
        raise ValueError("wrong_generation")
    return cert, folder / (name + ".key")


def client(root=ROOT):
    cert, key = generation(root, "client")
    ctx = ssl.create_default_context(cafile=str(root / "ca.crt"))
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.hostname_checks_common_name = False
    ctx.load_cert_chain(cert, key)
    return ctx


def peer(session):
    cert = session.getpeercert()
    return (
        cert.get("subjectAltName"),
        hashlib.sha256(session.getpeercert(binary_form=True)).hexdigest(),
        ssl.cert_time_to_seconds(cert["notBefore"]),
        ssl.cert_time_to_seconds(cert["notAfter"]),
    )


class AdmissionProtocol(H11Protocol):
    def connection_made(self, transport):
        super().connection_made(transport)
        session = transport.get_extra_info("ssl_object")
        if not session or session.version() != "TLSv1.3":
            transport.abort()
            return
        # Uvicorn shares lifespan state between connections. Never mutate it.
        self.app_state = {**self.app_state, "verified_peer": peer(session)}


def authorized(identity, instance, node, now, root=ROOT):
    if not identity:
        return False
    names, digest, begin, end = identity
    if names != (("URI", f"urn:modelshield:{instance}:gateway:{side(node)}"),):
        return False
    try:
        pins = (root / "accepted").read_text("ascii").splitlines()
    except (OSError, UnicodeError):
        return False
    return (
        begin <= now < end
        and 1 <= len(pins) <= 2
        and len(set(pins)) == len(pins)
        and all(PIN.fullmatch(p) for p in pins)
        and digest in pins
    )


def require_peer(request: Request):
    node = os.environ["CONTROL_NODE"]
    identity = request.scope.get("state", {}).get("verified_peer")
    if not authorized(identity, os.environ["SECURELLM_TRUST_INSTANCE"], node, time.time()):
        LOG.warning(json.dumps(dict(event="admission_denied", node=node)))
        raise HTTPException(status_code=403, detail="untrusted_peer")


def reload_server(session, _name, _initial):
    # The shared context is never modified while another handshake is in flight.
    try:
        cert, key = generation(ROOT, "server")
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_3
        context.num_tickets = 0
        context.verify_mode = ssl.CERT_REQUIRED
        context.load_verify_locations(cafile=str(ROOT / "ca.crt"))
        context.load_cert_chain(cert, key)
        session.context = context
    except (OSError, ValueError):
        LOG.warning("invalid_server_generation")
        return ssl.ALERT_DESCRIPTION_INTERNAL_ERROR
    return None


def serve():
    cert, key = generation(ROOT, "server")
    config = uvicorn.Config(
        "app.coordination:broker",
        factory=True,
        host="0.0.0.0",
        port=8090,
        http=AdmissionProtocol,
        ws="none",
        access_log=False,
        proxy_headers=False,
        ssl_certfile=str(cert),
        ssl_keyfile=str(key),
        ssl_ca_certs=str(ROOT / "ca.crt"),
        ssl_cert_reqs=ssl.CERT_REQUIRED,
    )
    config.load()
    config.ssl.minimum_version = ssl.TLSVersion.TLSv1_3
    config.ssl.num_tickets = 0
    config.ssl.sni_callback = reload_server
    uvicorn.Server(config).run()


if __name__ == "__main__":
    serve()
