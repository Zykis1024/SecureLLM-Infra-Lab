"""Multi-worker admission. No KV credentials or administrative RPCs at the edge."""

import asyncio
import base64
import hashlib
import secrets
from dataclasses import replace

import httpx

from app import control_tls, data_plane
from app.modelshield import LocalFailure
from app.replica_pool import ReplicaPool, parse_snapshot, require
from app.wire_json import decode_response


class DistributedPool(ReplicaPool):
    secure = True

    def __init__(self, instance, model, *, node="east", transport=None):
        super().__init__(instance, model, transport=transport)
        self.node = control_tls.side(node)
        self.identity_errors = 0
        self.permit_failures = 0
        self.epoch = 0
        self.tickets = {}
        self.pending = {}
        self.failures = 0
        self.quarantined = set()

    async def request(self, path, data=None):
        try:
            async with (
                asyncio.timeout(2.9),
                httpx.AsyncClient(
                    transport=self.transport,
                    trust_env=False,
                    verify=control_tls.client() if self.transport is None else True,
                ) as client,
                client.stream(
                    "GET" if data is None else "POST",
                    f"https://control-{self.node}:8090/" + path,
                    json=data,
                    headers={"Accept-Encoding": "identity"},
                ) as response,
            ):
                if response.status_code == 403:
                    self.identity_errors += 1
                require(response.status_code == 200)
                require(response.headers.get("content-encoding", "identity") == "identity")
                raw = bytearray()
                async for block in response.aiter_bytes():
                    require(len(raw) + len(block) <= 45056)
                    raw.extend(block)
                row = decode_response(raw)
                require(isinstance(row, dict))
                if path == "current":
                    require(row.keys() == {"epoch", "snapshot"})
                    revision = row["epoch"]
                    require(
                        type(revision) is int and self.epoch <= revision < 2**63 and revision
                    )
                    floor = parse_snapshot(
                        base64.b64decode(row["snapshot"], validate=True),
                        self.instance,
                        self.model,
                    )
                    if self.epoch == revision:
                        require(self.last.checksum == floor.checksum)
                    self.accept(floor)
                    self.epoch = revision
                    return floor, revision
                if path == "permit":
                    require(
                        row.keys() == {"grant"} and data_plane.TOKEN.fullmatch(row["grant"])
                    )
                    require(row["grant"].startswith(f"ms1.{self.node}.{data['epoch']}."))
                    return row["grant"]
                require(row.keys() == {"ok"} and type(row["ok"]) is bool)
                return row["ok"]
        except (ValueError, RecursionError, TypeError, OSError, httpx.HTTPError) as exc:
            if isinstance(exc, (OSError, httpx.ConnectError)):
                self.identity_errors += 1
            self.failures += 1
            raise LocalFailure("runtime_untrusted") from None

    async def observe(self):
        return await self.request("current")

    async def claim(self, epoch, slot):
        if slot in self.tickets or slot in self.pending:
            return False
        ticket = {"slot": slot, "epoch": epoch, "nonce": secrets.token_hex(32)}
        self.tickets[slot] = ticket
        admitted = False
        try:
            admitted = await self.request("claim", ticket)
            return admitted
        except BaseException:
            # No POST was sent. Only this exact nonce may be retired.
            self.pending[slot] = ticket
            raise
        finally:
            if not admitted:
                self.tickets.pop(slot)

    async def authorize(self, local, messages, max_tokens, audit):
        # Capture the exact identity used for the POST before requesting its grant.
        try:
            pin, context = data_plane.snapshot()
        except (OSError, ValueError):
            self.identity_errors += 1
            raise LocalFailure("runtime_untrusted") from None
        binding = dict(
            credential=pin,
            boot=local.boot,
            manifest=local.manifest,
            request_id=str(audit.request_id),
            timeout=local.generation_ms,
            digest=hashlib.sha256(local.payload(messages, max_tokens)).hexdigest(),
        )
        try:
            grant = await self.request(
                "permit", self.tickets[local.slot] | {"binding": binding}
            )
        except LocalFailure:
            self.permit_failures += 1
            raise
        return replace(local, grant=grant, tls=context)

    async def uncertain(self, slot):
        # Cancellation or a broken stream is not proof that generation ended.
        # Retain the durable ticket until offline reconciliation.
        self.active.discard(slot)
        self.quarantined.add(slot)

    async def release(self, slot):
        self.active.discard(slot)
        self.pending[slot] = self.tickets.pop(slot)
        await self.flush(slot, self.pending[slot])

    async def flush(self, slot, ticket):
        try:
            # A second delete is safe. The key may already have a new owner.
            await self.request("release", ticket)
        except LocalFailure:
            return
        if self.pending.get(slot) is ticket:
            self.pending.pop(slot)

    async def reserve(self):
        if self.pending:
            await asyncio.gather(*(self.flush(k, t) for k, t in tuple(self.pending.items())))
        return await super().reserve()

    async def read(self):
        return "\n".join(
            [
                await super().read(),
                data_plane.metrics(),
                f"securellm_workload_permit_failures_total {self.permit_failures}",
                f"securellm_control_quarantined {len(self.quarantined)}",
                f"securellm_control_connection_denials_total {self.identity_errors}",
                f"securellm_control_revision {self.epoch}",
                f"securellm_control_failures_total {self.failures}",
                f"securellm_control_pending_releases {len(self.pending)}",
            ]
        )
