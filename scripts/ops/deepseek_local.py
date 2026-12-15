"""Local credential installation and a small, explicit, synthetic paid smoke test."""

import asyncio
import getpass
import hashlib
import json
import os
import re
import secrets
import sys
from pathlib import Path
from time import monotonic

import httpx

from app.access.config import AccessConfig
from app.deepseek import configured
from app.factory import create_app

from .core import atomic, require

HOME = Path.home() / ".config" / "securellm-lab"
KEY = HOME / "deepseek.key"
DATABASE = HOME / "deepseek.sqlite"
ROOT = Path("artifacts/phase-7")


def private_home():
    require(not os.getenv("CI") and not os.getenv("GITHUB_ACTIONS"), "Local use only")
    require(HOME.resolve() == HOME, "Indirect credential directory")
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(
        HOME.stat().st_uid == os.getuid() and HOME.stat().st_mode & 0o077 == 0,
        "Private local directory required",
    )


def install():
    private_home()
    require(sys.stdin.isatty() and not KEY.exists(), "Requires a terminal and a new key file")
    value = getpass.getpass("DeepSeek API key (hidden): ").strip()
    require(re.fullmatch("[A-Za-z0-9_-]{16,200}", value), "Invalid key format")
    fd = os.open(KEY, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(value)
    print("Installed locally. No network request made.")


def provider():
    private_home()
    require(
        KEY.is_file()
        and not KEY.is_symlink()
        and KEY.stat().st_mode & 0o077 == 0
        and KEY.stat().st_uid == os.getuid(),
        "Run make deepseek-key in your terminal",
    )
    return configured(
        {
            "SECURELLM_PROVIDER": "deepseek",
            "DEEPSEEK_API_KEY_FILE": str(KEY),
            "SECURELLM_BUDGET_DB": str(DATABASE),
        }
    )


def serve():
    """Manual loopback server. The local client never needs the upstream credential."""
    import uvicorn

    backend = provider()
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    app = create_app(
        provider=backend,
        access=AccessConfig((("local", digest),)),
        metrics_enabled=True,
    )
    path = HOME / "gateway.key"
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    identity = os.fstat(fd)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(token)
        uvicorn.run(app, host="127.0.0.1", port=8017, access_log=False)
    finally:
        try:
            if os.path.samestat(identity, path.lstat()):
                path.unlink()
        except FileNotFoundError:
            pass


async def smoke():
    backend = provider()
    backend.connect_retries = 0
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    app = create_app(
        provider=backend,
        access=AccessConfig((("local", digest),)),
        metrics_enabled=True,
        audit_sink=lambda _: None,
    )
    summary = []
    path = ROOT / ("live-" + secrets.token_hex(8) + ".json")
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://local", trust_env=False
        ) as c,
    ):
        for stream in (False, True):
            start = monotonic()
            reply = await c.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer " + token},
                json={
                    "model": "deepseek-flash",
                    "stream": stream,
                    "messages": [
                        {"role": "user", "content": "Reply with only the word READY."}
                    ],
                },
            )
            elapsed = round((monotonic() - start) * 1000, 3)
            if reply.status_code != 200:
                code = reply.json()["error"]["code"]
                atomic(path, dict(requests=summary, failed=code, stream=stream))
                require(False, f"Flash call {len(summary) + 1} stopped: {code}")
            if stream:
                chunks = [
                    line[6:] for line in reply.text.splitlines() if line.startswith("data: ")
                ]
                require(chunks[-1] == "[DONE]", "Missing SSE completion")
                parts = [json.loads(x) for x in chunks[:-1]]
                content = "".join(p["choices"][0]["delta"].get("content", "") for p in parts)
                usage = parts[-1]["usage"]
            else:
                content = reply.json()["choices"][0]["message"]["content"]
                usage = reply.json()["usage"]
            require(content.strip().upper().rstrip(".") == "READY", "Unexpected smoke reply")
            summary.append(dict(stream=stream, usage=usage, elapsed_ms=elapsed))
    result = dict(
        provider="deepseek-flash",
        requests=summary,
        peak_estimate_yuan=backend.totals["estimated_yuan"],
    )
    result["upstream_first_ms"] = round(backend.totals["first_content_seconds"] * 1000, 3)
    atomic(path, result)
    return result


def run():
    return asyncio.run(smoke())


if __name__ == "__main__":
    install()
