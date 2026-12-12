"""Request-local ASGI state covers validation errors as well as the chat handler."""

from time import perf_counter
from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.observability.audit import RequestAudit, Sink

CHAT = "/v1/chat/completions"


class ChatContext:
    def __init__(self, app: ASGIApp, *, version: str, sink: Sink):
        self.app = app
        self.version = version
        self.sink = sink

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or scope["path"] not in (CHAT, scope.get("root_path", "").rstrip("/") + CHAT)
        ):
            return await self.app(scope, receive, send)

        start = perf_counter()
        audit = RequestAudit(uuid4(), self.version, self.sink)
        state = {**scope.get("state", {}), "audit": audit}
        status = None

        async def correlated_send(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = str(audit.request_id)
            await send(message)

        try:
            await self.app({**scope, "state": state}, receive, correlated_send)
        except Exception:
            if status is not None:
                raise
            response = JSONResponse(
                {"error": {"code": "internal_error", "message": "Internal error."}},
                status_code=500,
            )
            await response(scope, receive, correlated_send)

        if status is not None:
            audit.completed(status, (perf_counter() - start) * 1000)
