"""Native etcd v3 client via the pinned member image's etcdctl.

Only fixed operations and validated key names / base64 values enter the txn
grammar. No shell, inherited ETCDCTL_* variables, passwords or HTTP gateway.
"""

import asyncio
import json
import re

from app.modelshield import unique


def key(name):
    if not re.fullmatch(r"/[A-Za-z0-9./_-]+", name):
        raise ValueError("invalid_key")
    return name


def value(data):
    if not re.fullmatch("[A-Za-z0-9+/]+={0,2}", data):
        raise ValueError("invalid_value")
    return data


def transaction(checks, changes):
    lines = []
    for name, target, expected in checks:
        if target not in ("create", "mod", "value"):
            raise ValueError("invalid_comparison")
        test = value(expected) if target == "value" else str(int(expected))
        lines.append(f'{target}("{key(name)}") = "{test}"')
    lines.append("")
    for name, data, lease in changes:
        if data is None:
            lines.append(f"del {key(name)}")
        else:
            option = f" --lease={int(lease):x}" if lease else ""
            lines.append(f"put {key(name)} {value(data)}{option}")
    return ("\n".join(lines) + "\n\n\n").encode()


# One 32 KiB trust snapshot, double base64 encoding and the etcd header.
MAX_RECEIPT = 96 * 1024


def positive_int(value):
    if type(value) is not int or not 0 < value < 2**63:
        raise ValueError("invalid_receipt")
    return value


def txn_revision(receipt):
    # protobuf JSON omits false. Only a well-formed negative receipt permits
    # the gateway to forget an uncertain release, never a corrupt response.
    if not isinstance(receipt, dict) or "error" in receipt:
        raise ValueError("invalid_receipt")
    header = receipt.get("header")
    success = receipt.get("succeeded", False)
    if not isinstance(header, dict) or type(success) is not bool:
        raise ValueError("invalid_receipt")
    revision = positive_int(header.get("revision"))
    return revision if success else 0


async def exchange(proc, stdin):
    try:
        if stdin:
            proc.stdin.write(stdin)
            await proc.stdin.drain()
        proc.stdin.close()
        out = bytearray()
        while block := await proc.stdout.read(16384):
            if len(out) + len(block) > MAX_RECEIPT:
                raise ValueError("receipt_limit")
            out.extend(block)
        if await proc.wait():
            raise ValueError("kv_failure")
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            # A paused pipe can otherwise keep wait() blocked after kill().
            while await proc.stdout.read(16384):
                pass
            await proc.wait()
    try:
        row = json.loads(out.decode("utf-8"), object_pairs_hook=unique)
    except RecursionError:
        raise ValueError("invalid_receipt") from None
    if not isinstance(row, dict) or "error" in row:
        raise ValueError("invalid_receipt")
    return row


async def execute(host, args, stdin):
    proc = await asyncio.create_subprocess_exec(
        "/usr/local/bin/etcdctl",
        "--insecure-transport=false",
        "--cacert=/identity/kv-ca.crt",
        "--cert=/identity/kv.crt",
        "--key=/identity/kv.key",
        "--write-out=json",
        "--dial-timeout=550ms",
        "--command-timeout=1500ms",
        f"--endpoints=https://{host}:2379",
        *args,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env={"HOME": "/tmp", "GOMAXPROCS": "2"},
    )
    return await exchange(proc, stdin)
