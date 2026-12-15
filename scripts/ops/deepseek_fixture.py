"""Offline HTTP contract service. No credentials or forwarding. Mounted only by the lab."""

import json

from fastapi import FastAPI, Request
from starlette.responses import JSONResponse, StreamingResponse

app = FastAPI()
USAGE = dict(
    prompt_tokens=10,
    completion_tokens=4,
    total_tokens=14,
    prompt_cache_hit_tokens=2,
    prompt_cache_miss_tokens=8,
)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/chat/completions")
async def completion(request: Request):
    payload = await request.json()
    if (
        request.headers.get("authorization")
        or payload["thinking"] != {"type": "disabled"}
        or payload["max_tokens"] != 512
        or payload["model"] != "deepseek-flash"
    ):
        return JSONResponse({}, 400)
    prompt = payload["messages"][-1]["content"]
    if prompt == "throttle":
        return JSONResponse({"error": "fixture-only"}, 429)
    if prompt == "[EMAIL]":
        answer = "masked upstream"
    elif prompt == "policy":
        answer = "[DEMO_OUTPUT_BLOCK]"
    elif prompt == "redact":
        answer = "demo@example.com"
    elif prompt == "hello":
        answer = "Hello from fixture"
    else:
        return JSONResponse({}, 400)
    if not payload["stream"]:
        msg = dict(role="assistant", content=answer, reasoning_content="private-trace")
        return {"choices": [dict(index=0, message=msg, finish_reason="stop")], "usage": USAGE}

    async def chunks():
        yield ": keep-alive\n\n"
        for text in [answer[:6], answer[6:], None]:
            choice = dict(
                index=0,
                delta=dict(content=text),
                finish_reason="stop" if text is None else None,
            )
            yield (
                "data: "
                + json.dumps(dict(choices=[choice], usage=USAGE if text is None else None))
                + "\n\n"
            )
        yield "data: [DONE]\n\n"

    return StreamingResponse(chunks(), media_type="text/event-stream")
