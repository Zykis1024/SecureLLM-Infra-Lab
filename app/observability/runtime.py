"""Private ModelShield probe. No model input, client headers or authentication forwarded."""

import asyncio
import json
from time import monotonic

import httpx

from app.modelshield import ModelShield, unique

DRIFT = ("cpu", "memory", "swap", "pids", "capabilities", "seccomp")
FAULTS = (*DRIFT, "pressure", "monitor", "stale")


def decode(body: bytes) -> tuple[str, int]:
    data = json.loads(body.decode("utf-8"), object_pairs_hook=unique)
    if not isinstance(data, dict) or data.keys() != {"status", "reason", "checks"}:
        raise ValueError
    status, reason, checks = data["status"], data["reason"], data["checks"]
    if type(checks) is not int or not 0 <= checks < 2**53:
        raise ValueError
    if status == "starting" and reason == "none" and checks == 0:
        return status, checks
    if status == "verified" and reason == "none" and checks:
        return status, checks
    if status == "quarantined" and reason in FAULTS and checks:
        return reason, checks
    raise ValueError


class RuntimeProbe:
    """Coalesce concurrent scrapes, including timeouts. Never authorize from this cache."""

    def __init__(self, local: ModelShield):
        self.local = local
        self.lock = asyncio.Lock()
        self.until = 0.0
        self.cached = ""

    async def fetch(self) -> tuple[str, int]:
        async with (
            asyncio.timeout(0.55),
            httpx.AsyncClient(
                transport=self.local.transport, trust_env=False, follow_redirects=False
            ) as client,
        ):
            url = f"http://{self.local.host}:8080/runtimez"
            async with client.stream("GET", url, headers={"Accept-Encoding": "identity"}) as r:
                if (
                    r.status_code != 200
                    or r.headers.get("content-type", "").split(";")[0] != "application/json"
                    or r.headers.get("content-encoding", "identity") != "identity"
                ):
                    raise ValueError
                body = bytearray()
                async for block in r.aiter_bytes():
                    if len(body) + len(block) > 512:
                        raise ValueError
                    body.extend(block)
                return decode(body)

    async def read(self) -> str:
        async with self.lock:
            if monotonic() < self.until:
                return self.cached
            try:
                state, checks = await self.fetch()
            except (httpx.HTTPError, TimeoutError, ValueError, RecursionError):
                state, checks = "unreachable", 0
            name = "securellm_runtime"
            lines = [
                f"# TYPE {name}_checks_total counter",
                f"{name}_checks_total {checks}",
                f"# TYPE {name}_state gauge",
            ]
            for key in ("starting", "verified", "unreachable", *FAULTS):
                lines.append(f'{name}_state{{reason="{key}"}} {int(key == state)}')
            if self.local.slot:
                label = 'slot="' + self.local.slot + '"'
                lines[1] = f"{name}_checks_total{{{label}}} {checks}"
                lines[3:] = [
                    line.replace("{reason=", "{" + label + ",reason=") for line in lines[3:]
                ]
                if self.local.slot != "a":
                    lines = [line for line in lines if not line.startswith("#")]
            self.cached = "\n".join(lines)
            self.until = monotonic() + 0.5
            return self.cached
