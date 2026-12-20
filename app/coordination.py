"""Private admission broker and operator-only etcd transactions.

Run one broker per gateway on isolated networks. Only the operator CLI can
acquire leadership or publish a preverified trust snapshot.
"""

import asyncio
import base64
import json
import os
import sys
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.modelshield import SLOTS, unique
from app.replica_pool import HEX, LABEL, number, parse_snapshot, read_snapshot, require


def encode(value):
    return base64.b64encode(value.encode() if isinstance(value, str) else value).decode()


def compare(key, target, value):
    field = {"MOD": "mod_revision", "CREATE": "create_revision", "VALUE": "value"}[target]
    return {"key": key, "target": target, "result": "EQUAL", field: str(value)}


def put(key, value, lease=None):
    fields = {"key": key, "value": encode(value)}
    if lease:
        fields["lease"] = str(lease)
    return {"request_put": fields}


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
        return encode(f"/modelshield/v1/{self.instance}/{self.model}/{name}")

    async def rpc(self, name, payload):
        # Only a read may move to another member after an ambiguous response.
        reading = name == "kv/range"
        async with (
            asyncio.timeout(2.5),
            httpx.AsyncClient(transport=self.transport, trust_env=False, timeout=1.7) as client,
        ):
            for node in self.nodes:
                try:
                    response = await client.post(
                        f"http://{node}:2379/v3/{name}",
                        json=payload,
                        timeout=0.65 if reading else 1.7,
                    )
                    response.raise_for_status()
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    continue
                except httpx.HTTPError:
                    if reading:
                        continue
                    raise
                data = json.loads(response.content, object_pairs_hook=unique)
                require("error" not in data and isinstance(data.get("header"), dict))
                if reading:
                    self.nodes = (node, *(n for n in self.nodes if n != node))
                return data
        raise ValueError("no_quorum")

    async def txn(self, conditions, operations):
        data = await self.rpc("kv/txn", {"compare": conditions, "success": operations})
        if data.get("succeeded") is not True:
            return 0
        return number(data["header"]["revision"])

    async def current(self):
        result = await self.rpc("kv/range", {"key": self.active, "serializable": False})
        (row,) = result.get("kvs", [])
        require(row["key"] == self.active)
        raw = base64.b64decode(row["value"], validate=True)
        return number(row["mod_revision"]), raw, parse_snapshot(raw, self.instance, self.model)

    async def elect(self, ttl):
        require(3 <= ttl <= 180)
        lease = await self.rpc("lease/grant", {"TTL": str(ttl)})
        require(int(lease["ID"]) != 0 and int(lease["TTL"]) >= ttl)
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

    def slot(self, epoch, slot):
        require(type(epoch) is int and epoch > 0 and slot in SLOTS)
        return self.key(f"held/{epoch}/{slot}")

    async def claim(self, epoch, slot, nonce):
        key = self.slot(epoch, slot)
        return await self.txn(
            [compare(self.active, "MOD", epoch), compare(key, "CREATE", 0)],
            [put(key, self.node + "/" + nonce)],
        )

    async def release(self, epoch, slot, nonce):
        key = self.slot(epoch, slot)
        return await self.txn(
            [compare(key, "VALUE", encode(self.node + "/" + nonce))],
            [{"request_delete_range": {"key": key}}],
        )

    async def drain(self, token, current, previous):
        require(0 < previous < current)
        checks = [
            *self.fence(token),
            compare(self.active, "MOD", current),
            compare(self.pending, "VALUE", encode(str(previous))),
            *(compare(self.slot(previous, s), "CREATE", 0) for s in SLOTS),
        ]
        return await self.txn(
            checks,
            [
                {"request_delete_range": {"key": self.pending}},
                put(self.key("drained"), str(previous)),
            ],
        )


class Ticket(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    epoch: int = Field(gt=0, lt=2**63)
    slot: str = Field(pattern="^[abc]$")
    nonce: str = Field(pattern="^[0-9a-f]{64}$")


def configured():
    return Quorum(
        os.environ["SECURELLM_TRUST_INSTANCE"],
        os.environ["SECURELLM_MODEL_ID"],
        os.environ["CONTROL_NODE"],
    )


def broker():
    control = configured()
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    async def call(operation):
        try:
            return await operation
        except (KeyError, TypeError, ValueError, TimeoutError, httpx.HTTPError):
            raise HTTPException(status_code=503, detail="control_unavailable") from None

    @api.get("/current")
    async def current():
        epoch, raw, _ = await call(control.current())
        return {"epoch": epoch, "snapshot": encode(raw)}

    @api.post("/claim")
    async def claim(ticket: Ticket):
        return {"ok": bool(await call(control.claim(**ticket.model_dump())))}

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
    except (ValueError, OSError, KeyError, TimeoutError, httpx.HTTPError):
        sys.exit("control_unavailable")
