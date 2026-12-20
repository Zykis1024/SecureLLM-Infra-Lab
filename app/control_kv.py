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
    try:
        out, _ = await proc.communicate(stdin or b"")
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()
    if proc.returncode:
        raise ValueError("kv_failure")
    row = json.loads(out, object_pairs_hook=unique)
    if not isinstance(row, dict) or "error" in row:
        raise ValueError("invalid_receipt")
    return row
