"""Bounded DeepSeek JSON and SSE. Only checked content can go back downstream."""

import json
from dataclasses import dataclass
from time import monotonic

import httpx
from starlette.responses import StreamingResponse

from app.budget import MAX_OUTPUT, Usage

LIMIT = 256 * 1024


@dataclass(frozen=True, repr=False)
class Completion:
    content: str
    usage: Usage
    finish: str
    first: float | None


def parse_usage(row):
    usage = Usage(
        row["prompt_tokens"], row["completion_tokens"], row.get("prompt_cache_hit_tokens", 0)
    )
    if row["total_tokens"] != usage.prompt_tokens + usage.completion_tokens:
        raise ValueError("total")
    if (
        row.get("prompt_cache_miss_tokens", usage.prompt_tokens - usage.prompt_cache_hit_tokens)
        + usage.prompt_cache_hit_tokens
        != usage.prompt_tokens
    ):
        raise ValueError("cache")
    return usage


async def read(response: httpx.Response, stream: bool, start: float) -> Completion:
    media = response.headers.get("content-type", "").partition(";")[0].strip().lower()
    if media != ("text/event-stream" if stream else "application/json"):
        raise ValueError("media")
    size = 0
    data = b""
    parts = []
    first = finish = usage = None
    done = False
    async for block in response.aiter_bytes():
        size += len(block)
        if size > LIMIT:
            raise ValueError("response size")
        data += block
        while stream and b"\n" in data:
            line, _, data = data.partition(b"\n")
            line = line.strip()
            if not line or line.startswith(b":"):
                continue
            if done or not line.startswith(b"data:"):
                raise ValueError("event")
            chunk = line[5:].strip()
            if chunk == b"[DONE]":
                done = True
                continue
            if finish is not None:
                raise ValueError("extra event")
            obj = json.loads(chunk)
            (choice,) = obj["choices"]
            delta = choice["delta"]
            if choice.get("index") != 0 or delta.get("tool_calls"):
                raise ValueError("choice")
            content = delta.get("content")
            if content is not None:
                if not isinstance(content, str):
                    raise ValueError("delta")
                if content and first is None:
                    first = monotonic() - start
                parts.append(content)
            finish = choice.get("finish_reason")
            if finish is not None:
                usage = parse_usage(obj["usage"])
    if stream:
        if not done or data.strip() or first is None:
            raise ValueError("incomplete stream")
        text = "".join(parts)
    else:
        obj = json.loads(data)
        (choice,) = obj["choices"]
        message = choice["message"]
        if (
            choice.get("index") != 0
            or message["role"] != "assistant"
            or message.get("tool_calls")
        ):
            raise ValueError("choice")
        text = message["content"]
        finish = choice["finish_reason"]
        usage = parse_usage(obj["usage"])
    if (
        finish not in ("stop", "length")
        or not isinstance(text, str)
        or not text.strip()
        or len(text.encode()) > 32768
        or usage is None
        or usage.completion_tokens > MAX_OUTPUT
    ):
        raise ValueError("unsupported completion")
    return Completion(text, usage, finish, first)


def buffered_sse(metadata, text, finish, usage):
    """Never forward upstream bytes or reasoning. Reframe the approved reply."""

    def frame(delta, reason=None):
        obj = {
            **metadata,
            "object": "chat.completion.chunk",
            "choices": [dict(index=0, delta=delta, finish_reason=reason)],
        }
        if reason:
            obj["usage"] = usage
        return "data: " + json.dumps(obj, ensure_ascii=False) + "\n\n"

    async def events():
        yield frame({"role": "assistant"})
        for i in range(0, len(text), 32):
            yield frame({"content": text[i : i + 32]})
        yield frame({}, finish)
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
