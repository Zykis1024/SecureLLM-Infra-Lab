"""Admission against the atomic MS-TRUST-1 snapshot, one event loop per gateway."""

import asyncio
import hashlib
import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

import httpx

from app.modelshield import SLOTS, LocalFailure, ModelShield, unique
from app.observability.runtime import RuntimeProbe

HEX = re.compile("[a-f0-9]{64}")
LABEL = re.compile("[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}")


def require(ok):
    if not ok:
        raise ValueError("invalid_release_state")


def number(text, minimum=1):
    require(re.fullmatch("0|[1-9][0-9]{0,19}", text))
    value = int(text)
    require(minimum <= value < 2**64)
    return value


@dataclass(frozen=True)
class Floor:
    revision: int
    sequence: int
    manifest: str
    keys: frozenset[tuple[str, str]]
    checksum: str


def read_snapshot(path: Path) -> bytes:
    # Pin the inode across a concurrent rename. The directory is a trusted RO bind.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid())
        require(stat.S_IMODE(info.st_mode) == 0o600 and 0 < info.st_size <= 32768)
        raw = stream.read(32769)
    require(len(raw) == info.st_size)
    return raw


def snapshot(path: Path, instance: str, model: str) -> Floor:
    return parse_snapshot(read_snapshot(path), instance, model)


def parse_snapshot(raw, instance, model):
    require(0 < len(raw) <= 32768)
    body, separator, trailer = raw.rpartition(b"checksum ")
    checksum = hashlib.sha256(body).hexdigest()
    require(separator and trailer == checksum.encode() + b"\n" and body.endswith(b"\n"))
    head, *rows = body[:-1].decode("ascii").split("\n")
    magic, store, name, recovery, minimum, high, manifest, revision, count = head.split(" ")
    require(magic == "MS-TRUST-1" and store == instance and name == model)
    require(HEX.fullmatch(recovery) and HEX.fullmatch(manifest))
    require(number(high) >= number(minimum))
    history = number(count, 0)
    require(history <= 16 and 1 <= len(rows) - history <= 128)
    previous = 0
    for row in rows[:history]:
        serial, ticket, source, target = row.split(" ")
        require(previous < number(serial) <= number(revision) and LABEL.fullmatch(ticket))
        require(HEX.fullmatch(source) and HEX.fullmatch(target))
        previous = number(serial)
    active = set()
    last = ""
    for row in rows[history:]:
        key, publisher, revoked = row.split(" ")
        require(HEX.fullmatch(key) and key > last and LABEL.fullmatch(publisher))
        require(revoked in ("0", "1"))
        if revoked == "0":
            active.add((key, publisher))
        last = key
    return Floor(number(revision), number(high), manifest, frozenset(active), checksum)


async def inspect_release(client, host, scheme="http"):
    try:
        async with (
            asyncio.timeout(0.65),
            client.stream("GET", f"{scheme}://{host}:8080/releasez") as response,
        ):
            require(response.status_code == 200)
            require(
                response.headers.get("content-type", "").split(";")[0] == "application/json"
            )
            require(response.headers.get("content-encoding", "identity") == "identity")
            body = bytearray()
            async for block in response.aiter_bytes():
                require(len(body) + len(block) <= 1024)
                body.extend(block)
            data = json.loads(body.decode(), object_pairs_hook=unique)
            fields = {"model", "version", "key_id", "publisher", "manifest", "sequence", "busy"}
            if scheme == "https":
                fields.add("boot")
            require(isinstance(data, dict) and data.keys() == fields)
            require(type(data["sequence"]) is int and type(data["busy"]) is bool)
            require(all(isinstance(data[k], str) for k in fields - {"sequence", "busy"}))
            require(LABEL.fullmatch(data["version"]))
            require(scheme != "https" or HEX.fullmatch(data["boot"]))
            return data
    except (ValueError, RecursionError, TimeoutError, httpx.HTTPError):
        return None


class ReplicaPool:
    secure = False

    def __init__(self, instance, model, *, path=Path("/authority/trust.state"), transport=None):
        require(HEX.fullmatch(instance) and LABEL.fullmatch(model))
        self.instance, self.model, self.path = instance, model, path
        self.transport = transport
        self.last = None
        self.cursor = 0
        self.active = set()
        self.probes = [
            RuntimeProbe(ModelShield("compose", "probe", transport, slot=k, secure=self.secure))
            for k in SLOTS
        ]

    def accept(self, new):
        try:
            if self.last:
                require(
                    new.sequence >= self.last.sequence and new.revision >= self.last.revision
                )
                if new.revision == self.last.revision:
                    require(new.checksum == self.last.checksum)
                if new.sequence == self.last.sequence:
                    require(new.manifest == self.last.manifest)
        except (OSError, ValueError):
            raise LocalFailure("runtime_untrusted") from None
        self.last = new
        return new

    def floor(self):
        try:
            return self.accept(snapshot(self.path, self.instance, self.model))
        except (OSError, ValueError):
            raise LocalFailure("runtime_untrusted") from None

    async def observe(self):
        return self.floor(), None

    async def claim(self, epoch, slot):
        return True

    async def release(self, slot):
        self.active.discard(slot)

    async def uncertain(self, slot):
        await self.release(slot)

    async def authorize(self, local, messages, max_tokens, audit):
        return local

    async def reserve(self):
        profile = self.probes[0].local
        try:
            verification = profile.verification()
        except (ValueError, OSError):
            raise LocalFailure("runtime_untrusted") from None
        async with httpx.AsyncClient(
            verify=verification,
            trust_env=False,
            transport=self.transport,
            headers={"Accept-Encoding": "identity"},
        ) as client:
            rows = await asyncio.gather(
                *(inspect_release(client, host, profile.scheme) for host in SLOTS.values())
            )
        # Local claims do not yield. Distributed claims recheck the exact epoch
        # in the same etcd transaction that records the reservation.
        floor, epoch = await self.observe()
        busy = False
        for step in range(len(rows)):
            index = (self.cursor + step) % len(rows)
            data = rows[index]
            slot = tuple(SLOTS)[index]
            if (
                not data
                or data["model"] != self.model
                or data["sequence"] != floor.sequence
                or data["manifest"] != floor.manifest
                or (data["key_id"], data["publisher"]) not in floor.keys
            ):
                continue
            if slot in self.active or data["busy"]:
                busy = True
                continue
            local = ModelShield(
                "compose",
                data["version"],
                self.transport,
                slot=slot,
                manifest=floor.manifest,
                secure=self.secure,
                boot=data.get("boot", ""),
            )
            if not await self.claim(epoch, slot):
                busy = True
                continue
            self.active.add(slot)
            self.cursor = (index + 1) % len(rows)
            return local
        raise LocalFailure("model_busy" if busy else "model_unavailable")

    async def complete(self, messages, max_tokens, audit, receive):
        started = monotonic()
        try:
            local = await self.reserve()
            try:
                local = await self.authorize(local, messages, max_tokens, audit)
            except BaseException:
                # No generation was dispatched. Retire the exact ticket.
                await self.release(local.slot)
                raise
        except LocalFailure as exc:
            audit.local_call("unassigned", exc.code, monotonic() - started)
            raise
        try:
            # Exactly one POST, even on timeouts and ambiguous transport failures.
            result = await local.complete(messages, max_tokens, audit, receive)
        except BaseException:
            await self.uncertain(local.slot)
            raise
        await self.release(local.slot)
        return result

    async def validity(self):
        try:
            async with asyncio.timeout(0.85):
                await self.observe()
            return 1
        except (LocalFailure, TimeoutError):
            return 0

    async def read(self):
        valid, *rows = await asyncio.gather(
            self.validity(), *(probe.read() for probe in self.probes)
        )
        rows.append(f"securellm_pool_authority_valid {valid}")
        rows.extend(
            f'securellm_pool_active{{slot="{k}"}} {int(k in self.active)}' for k in SLOTS
        )
        return "\n".join(rows)
