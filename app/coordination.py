"""Private admission broker and operator-only etcd transactions.

Run one broker per gateway on isolated networks. Only the operator CLI can
acquire leadership or publish a preverified trust snapshot.
"""

import asyncio
import base64
import os
import sys
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app import data_plane
from app.control_kv import execute, positive_int, transaction, txn_revision
from app.control_tls import require_peer
from app.modelshield import SLOTS
from app.replica_pool import HEX, LABEL, number, parse_snapshot, read_snapshot, require


def encode(value):
    return base64.b64encode(value.encode() if isinstance(value, str) else value).decode()


def compare(key, target, value):
    return key, target.lower(), value


def put(key, value, lease=None):
    return key, encode(value), lease


class Quorum:
    def __init__(self, instance, model, node, transport=None):
        require(HEX.fullmatch(instance) and LABEL.fullmatch(model) and node in ("east", "west"))
        self.instance, self.model, self.node = instance, model, node
        self.transport = transport
        self.nodes = ("kv1", "kv2", "kv3") if node == "east" else ("kv2", "kv3", "kv1")
        self.active = self.key("release")
        self.leader = self.key("controller")
        self.pending = self.key("pending")

    def key(self, name):
        return f"/modelshield/v1/{self.instance}/{self.model}/{name}"

    async def rpc(self, *args, stdin=None):
        # An ambiguous mutation must never be replayed.
        reading = args[0] == "get"
        async with asyncio.timeout(2.6):
            for node in self.nodes:
                try:
                    async with asyncio.timeout(0.72 if reading else 2):
                        result = await (self.transport or execute)(node, args, stdin)
                except (OSError, TimeoutError, ValueError):
                    if reading:
                        continue
                    raise
                if reading:
                    self.nodes = (node, *(n for n in self.nodes if n != node))
                return result
        raise ValueError("no_quorum")

    async def txn(self, conditions, operations):
        data = await self.rpc("txn", stdin=transaction(conditions, operations))
        return txn_revision(data)

    async def current(self):
        result = await self.rpc("get", self.active, "--consistency=l")
        rows = result.get("kvs")
        require(isinstance(rows, list) and len(rows) == 1)
        row = rows[0]
        require(isinstance(row, dict) and row.get("key") == encode(self.active))
        raw = base64.b64decode(base64.b64decode(row["value"], validate=True), validate=True)
        return (
            positive_int(row["mod_revision"]),
            raw,
            parse_snapshot(raw, self.instance, self.model),
        )

    async def elect(self, ttl):
        require(type(ttl) is int and 3 <= ttl <= 180)
        lease = await self.rpc("lease", "grant", str(ttl))
        positive_int(lease["ID"])
        require(positive_int(lease["TTL"]) >= ttl)
        return await self.txn(
            [compare(self.leader, "CREATE", 0)],
            [put(self.leader, self.node, lease["ID"])],
        )

    def fence(self, token):
        require(type(token) is int and token > 0)
        return [
            compare(self.leader, "CREATE", token),
            compare(self.leader, "VALUE", encode(self.node)),
        ]

    async def publish(self, token, epoch, raw, base, pin):
        target = parse_snapshot(raw, self.instance, self.model)
        require(pin == target.manifest and target.keys)
        checks = [*self.fence(token), compare(self.pending, "CREATE", 0)]
        changes = [put(self.active, raw)]
        if epoch == 0:
            require(base == "-")
            marker = self.key("initialized")
            checks.extend([compare(marker, "CREATE", 0), compare(self.active, "CREATE", 0)])
            changes.append(put(marker, "1"))
        else:
            actual, _, old = await self.current()
            if actual != epoch or base != old.checksum:
                return 0
            if target.sequence <= old.sequence or target.revision <= old.revision:
                return 0
            checks.append(compare(self.active, "MOD", epoch))
            changes.append(put(self.pending, str(epoch)))
        return await self.txn(checks, changes)

    def slot(self, epoch, slot, owner=None):
        require(type(epoch) is int and epoch > 0 and slot in SLOTS)
        return self.key(f"held/{owner or self.node}/{epoch}/{slot}")

    async def claim(self, epoch, slot, nonce):
        key = self.slot(epoch, slot)
        return await self.txn(
            [
                compare(self.active, "MOD", epoch),
                *(
                    compare(self.slot(epoch, slot, side), "CREATE", 0)
                    for side in ("east", "west")
                ),
            ],
            [put(key, self.node + "/" + nonce)],
        )

    async def permit(self, epoch, slot, nonce, binding):
        current, _, floor = await self.current()
        if epoch != current or floor.manifest != binding.manifest or not floor.keys:
            return None
        key = self.slot(epoch, slot)
        marker = key + "/issued"
        committed = await self.txn(
            [
                compare(self.active, "MOD", epoch),
                compare(key, "VALUE", encode(self.node + "/" + nonce)),
                compare(marker, "CREATE", 0),
            ],
            [put(marker, "1")],
        )
        if not committed:
            return None
        return await data_plane.issue(self.node, epoch, slot, binding)

    async def release(self, epoch, slot, nonce):
        key = self.slot(epoch, slot)
        return await self.txn(
            [compare(key, "VALUE", encode(self.node + "/" + nonce))],
            [(key, None, None), (key + "/issued", None, None)],
        )

    async def drain(self, token, current, previous):
        require(0 < previous < current)
        checks = [
            *self.fence(token),
            compare(self.active, "MOD", current),
            compare(self.pending, "VALUE", encode(str(previous))),
            *(
                compare(self.slot(previous, s, owner), "CREATE", 0)
                for s in SLOTS
                for owner in ("east", "west")
            ),
        ]
        return await self.txn(
            checks,
            [
                (self.pending, None, None),
                put(self.key("drained"), str(previous)),
            ],
        )


class Ticket(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    epoch: int = Field(gt=0, lt=2**63)
    slot: str = Field(pattern="^[abc]$")
    nonce: str = Field(pattern="^[0-9a-f]{64}$")


class Permission(Ticket):
    binding: data_plane.Binding


def configured():
    return Quorum(
        os.environ["SECURELLM_TRUST_INSTANCE"],
        os.environ["SECURELLM_MODEL_ID"],
        os.environ["CONTROL_NODE"],
    )


def broker():
    control = configured()
    api = FastAPI(
        dependencies=[Depends(require_peer)], docs_url=None, redoc_url=None, openapi_url=None
    )

    async def call(operation):
        try:
            return await operation
        except (KeyError, TypeError, ValueError, TimeoutError, OSError):
            raise HTTPException(status_code=503, detail="control_unavailable") from None

    @api.get("/current")
    async def current():
        epoch, raw, _ = await call(control.current())
        return {"epoch": epoch, "snapshot": encode(raw)}

    @api.post("/claim")
    async def claim(ticket: Ticket):
        return {"ok": bool(await call(control.claim(**ticket.model_dump())))}

    @api.post("/permit")
    async def permit(ticket: Permission):
        token = await call(
            control.permit(ticket.epoch, ticket.slot, ticket.nonce, ticket.binding)
        )
        if not token:
            raise HTTPException(status_code=403, detail="grant_refused")
        return {"grant": token}

    @api.post("/release")
    async def release(ticket: Ticket):
        return {"ok": bool(await call(control.release(**ticket.model_dump())))}

    return api


def candidate(folder, instance, model):
    require(HEX.fullmatch(folder))
    path = Path("/catalog") / folder / "trust.state"
    raw = read_snapshot(path)
    require(parse_snapshot(raw, instance, model).manifest == folder)
    return raw


async def operator(args):
    control = configured()
    match args:
        case ["elect", ttl]:
            return await control.elect(number(ttl))
        case ["publish", token, epoch, base, pin]:
            raw = candidate(pin, control.instance, control.model)
            return await control.publish(number(token), number(epoch, 0), raw, base, pin)
        case ["drain", token, current, previous]:
            return await control.drain(number(token), number(current), number(previous))
        case ["current"]:
            return (await control.current())[0]
        case _:
            raise ValueError("invalid_operation")


if __name__ == "__main__":
    try:
        print(asyncio.run(operator(sys.argv[1:])))
    except (ValueError, OSError, KeyError, TimeoutError):
        sys.exit("control_unavailable")
