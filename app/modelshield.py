"""One non-streaming exchange with a deployment-selected local inference service."""

import asyncio
import json
import os
import re
import ssl
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from time import monotonic

import httpx
from starlette.types import Receive

from app import data_plane
from app.observability.audit import RequestAudit
from app.schemas import Message

MODEL = "modelshield-local"
HOSTS = {"compose": "modelshield", "loopback": "127.0.0.1"}
SLOTS = {"a": "modelshield", "b": "modelshield-b", "c": "modelshield-c"}
PIN = "X-ModelShield-Manifest"
LIMIT = 128 * 1024
ERRORS = {
    (403, "runtime_untrusted"): "runtime_untrusted",
    (422, "invalid_input"): "invalid_request",
    (422, "invalid_request"): "invalid_request",
    (503, "model_not_ready"): "model_not_ready",
    (503, "runtime_untrusted"): "runtime_untrusted",
    (503, "model_busy"): "model_busy",
    (503, "generation_cancelled"): "model_unavailable",
    (504, "generation_timeout"): "model_timeout",
}
STATUS = {
    "invalid_request": 422,
    "model_not_ready": 503,
    "runtime_untrusted": 503,
    "model_busy": 503,
    "model_unavailable": 503,
    "model_timeout": 504,
    "model_error": 502,
    "client_disconnected": 499,
}


class LocalFailure(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code
        self.status = STATUS[code]


def configured(env: Mapping[str, str] = os.environ):
    mode = env.get("SECURELLM_MODELSHIELD", "off")
    if mode == "off":
        return None
    if mode == "consensus":
        from app.distributed import DistributedPool

        return DistributedPool(
            env.get("SECURELLM_TRUST_INSTANCE", ""),
            env.get("SECURELLM_MODEL_ID", ""),
            node=env.get("CONTROL_NODE", ""),
        )
    if mode == "pool":
        from app.replica_pool import ReplicaPool

        return ReplicaPool(
            env.get("SECURELLM_TRUST_INSTANCE", ""), env.get("SECURELLM_MODEL_ID", "")
        )
    return ModelShield(mode, env.get("SECURELLM_MODELSHIELD_VERSION", "unknown"))


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate response field")
    return result


def parse(status: int, body: bytearray) -> tuple[str, str]:
    data = json.loads(body.decode("utf-8"), object_pairs_hook=unique)
    if status != 200:
        err = data["error"]
        if (
            set(data) != {"error"}
            or set(err) != {"code", "message"}
            or not isinstance(err["message"], str)
        ):
            raise ValueError("invalid error")
        raise LocalFailure(ERRORS.get((status, err["code"]), "model_error"))
    if set(data) != {"model", "choices"} or data["model"] != MODEL:
        raise ValueError("invalid model")
    (choice,) = data["choices"]
    reply, finish = choice["message"], choice["finish_reason"]
    text = reply["content"]
    if (
        set(choice) != {"index", "message", "finish_reason"}
        or type(choice["index"]) is not int
        or choice["index"] != 0
        or finish not in ("stop", "length")
        or set(reply) != {"role", "content"}
        or reply["role"] != "assistant"
        or not isinstance(text, str)
        or not text.strip()
        or "\0" in text
    ):
        raise ValueError("invalid completion")
    text.encode("utf-8")  # Reject lone surrogates before policy or response serialization.
    return text, finish


async def disconnected(receive: Receive):
    # FastAPI has already consumed the complete request body.
    while (await receive())["type"] != "http.disconnect":
        continue


@dataclass(frozen=True, slots=True)
class ModelShield:
    mode: str
    version: str
    transport: httpx.AsyncBaseTransport | None = None
    generation_ms: int = 15000
    grace_ms: int = 1500
    slot: str = ""
    manifest: str = ""
    secure: bool = False
    boot: str = ""
    tls: ssl.SSLContext | None = field(default=None, repr=False, compare=False)
    grant: str = field(default="", repr=False)

    @staticmethod
    def payload(messages, max_tokens):
        return json.dumps(
            dict(
                model=MODEL,
                messages=[m.model_dump() for m in messages],
                max_tokens=max_tokens,
                stream=False,
            ),
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode()

    @property
    def scheme(self):
        return "https" if self.secure else "http"

    def verification(self):
        if self.secure and self.tls is not None:
            return self.tls
        return data_plane.client() if self.secure and self.transport is None else True

    @property
    def host(self) -> str:
        return SLOTS[self.slot] if self.slot else HOSTS[self.mode]

    def __post_init__(self):
        if (
            self.mode not in HOSTS
            or (self.slot and (self.slot not in SLOTS or self.mode != "compose"))
            or (
                self.manifest
                and (not self.slot or not re.fullmatch("[0-9a-f]{64}", self.manifest))
            )
            or not re.fullmatch(
                r"[A-Za-z0-9_.-]{1,64}" if self.slot else r"[A-Za-z0-9_.-]{1,48}", self.version
            )
            or not 1 <= self.generation_ms <= 15000
            or not 1 <= self.grace_ms <= 5000
        ):
            raise ValueError("invalid_modelshield_configuration")

    async def exchange(self, payload: bytes, request_id: str) -> tuple[str, str]:
        if len(payload) > LIMIT:
            raise LocalFailure("invalid_request")
        headers = {
            "X-Request-ID": request_id,
            "X-Timeout-Ms": str(self.generation_ms),
            "Content-Type": "application/json",
            "Accept-Encoding": "identity",
        }
        if self.manifest:
            headers[PIN] = self.manifest
        if self.secure:
            if not data_plane.TOKEN.fullmatch(self.grant):
                raise LocalFailure("runtime_untrusted")
            headers["X-ModelShield-Grant"] = self.grant
        url = f"{self.scheme}://{self.host}:8080/v1/chat/completions"
        async with httpx.AsyncClient(
            transport=self.transport,
            verify=self.verification(),
            trust_env=False,
            follow_redirects=False,
            timeout=httpx.Timeout(None, connect=1),
        ) as client:
            async with client.stream("POST", url, content=payload, headers=headers) as r:
                if (
                    r.headers.get("x-request-id") != request_id
                    or r.headers.get("content-type", "").split(";")[0].strip()
                    != "application/json"
                    or r.headers.get("content-encoding", "identity") != "identity"
                ):
                    raise ValueError("invalid response headers")
                body = bytearray()
                async for block in r.aiter_bytes():
                    if len(body) + len(block) > LIMIT:
                        raise ValueError("response too large")
                    body.extend(block)
                parsed = parse(r.status_code, body)
                if self.manifest and r.headers.get(PIN) != self.manifest:
                    raise LocalFailure("runtime_untrusted")
                return parsed

    async def complete(
        self,
        messages: Sequence[Message],
        max_tokens: int,
        audit: RequestAudit,
        receive: Receive,
    ) -> tuple[str, str]:
        started = monotonic()
        outcome = "cancelled"
        payload = self.payload(messages, max_tokens)
        call = asyncio.create_task(self.exchange(payload, str(audit.request_id)))
        watch = asyncio.create_task(disconnected(receive))
        try:
            async with asyncio.timeout((self.generation_ms + self.grace_ms) / 1000):
                done, _ = await asyncio.wait((call, watch), return_when=asyncio.FIRST_COMPLETED)
                if watch in done:
                    watch.result()
                    raise LocalFailure("client_disconnected")
                text, outcome = call.result()
                return text, outcome
        except LocalFailure as exc:
            outcome = exc.code
            raise
        except (httpx.TimeoutException, TimeoutError):
            outcome = "model_timeout"
            raise LocalFailure(outcome) from None
        except httpx.NetworkError:
            outcome = "model_unavailable"
            raise LocalFailure(outcome) from None
        except Exception:
            outcome = "model_error"
            raise LocalFailure(outcome) from None
        finally:
            call.cancel()
            watch.cancel()
            await asyncio.gather(call, watch, return_exceptions=True)
            audit.local_call(self.version, outcome, monotonic() - started)
