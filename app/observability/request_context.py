"""Assign request metadata and admit chat traffic before any body parsing."""

from time import perf_counter
from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.access.authentication import Authenticator
from app.access.rate_limiter import RateLimitDecision, RateLimiter
from app.access.shared import Duplicate, SharedQuota, idempotency
from app.observability.audit import RequestAudit, Sink
from app.observability.metrics import Metrics

CHAT = "/v1/chat/completions"


def rejected(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


class ChatContext:
    def __init__(
        self,
        app: ASGIApp,
        *,
        version: str,
        sink: Sink,
        authenticator: Authenticator,
        limiter: RateLimiter,
        metrics: Metrics | None = None,
        rail_version: str | None = None,
    ):
        self.app = app
        self.metrics = metrics
        self.rail_version = rail_version
        self.version = version
        self.sink = sink
        self.authenticator = authenticator
        self.limiter = limiter

    async def _admit(
        self, scope: Scope, audit: RequestAudit
    ) -> RateLimitDecision | JSONResponse:
        try:
            identity = self.authenticator.authenticate(scope["headers"])
        except Exception:
            audit.access_failed("AUTHENTICATION")
            return rejected(503, "authentication_unavailable", "Authentication unavailable.")
        audit.authentication(identity)
        if identity is None:
            response = rejected(
                401, "invalid_api_key", "Authentication required or invalid API key."
            )
            response.headers["WWW-Authenticate"] = "Bearer"
            return response

        try:
            if isinstance(self.limiter, SharedQuota):
                try:
                    key = idempotency(scope["headers"])
                except ValueError:
                    audit.idempotency(False)
                    return rejected(400, "invalid_idempotency_key", "Invalid idempotency key.")
                decision = await self.limiter.admit(identity.client_id, key)
            else:
                decision = await self.limiter.admit(identity.client_id)
        except Duplicate:
            audit.idempotency(True)
            return rejected(409, "duplicate_request", "Request already admitted.")
        except Exception:
            audit.access_failed("RATE_LIMIT")
            return rejected(503, "rate_limit_unavailable", "Rate limiting service unavailable.")
        audit.admission(decision)
        return decision

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan" and isinstance(self.limiter, SharedQuota):
            try:
                return await self.app(scope, receive, send)
            finally:
                await self.limiter.close()
        if (
            scope["type"] != "http"
            or scope["method"].upper() != "POST"
            or scope["path"] not in (CHAT, scope.get("root_path", "").rstrip("/") + CHAT)
        ):
            return await self.app(scope, receive, send)

        start = perf_counter()
        audit = RequestAudit(
            uuid4(),
            self.version,
            self.sink,
            metrics=self.metrics,
            rail_version=self.rail_version,
        )
        status = None
        quota: RateLimitDecision | None = None

        async def correlated_send(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = str(audit.request_id)
                if quota is not None:
                    headers["X-RateLimit-Limit"] = str(quota.limit)
                    headers["X-RateLimit-Remaining"] = str(quota.remaining)
                    if quota.retry_after_seconds is not None:
                        headers["Retry-After"] = str(quota.retry_after_seconds)
            await send(message)

        async def admitted_request() -> None:
            nonlocal quota
            try:
                result = await self._admit(scope, audit)
                if isinstance(result, JSONResponse):
                    await result(scope, receive, correlated_send)
                else:
                    quota = result
                    if not result.allowed:
                        response = rejected(
                            429, "rate_limit_exceeded", "Too many requests. Please retry later."
                        )
                        await response(scope, receive, correlated_send)
                    else:
                        state = {
                            **scope.get("state", {}),
                            "audit": audit,
                            "identity": audit.identity,
                        }
                        headers = [
                            (k, v) for k, v in scope["headers"] if k.lower() != b"authorization"
                        ]
                        await self.app(
                            {**scope, "state": state, "headers": headers},
                            receive,
                            correlated_send,
                        )
            except Exception:
                if status is not None:
                    raise
                response = rejected(500, "internal_error", "Internal error.")
                await response(scope, receive, correlated_send)

        if self.metrics is not None:
            self.metrics.start()
        complete = False
        try:
            await admitted_request()
            complete = True
        finally:
            if self.metrics is not None:
                self.metrics.finish(status if complete else None, perf_counter() - start)

        if status is not None:
            audit.completed(status, (perf_counter() - start) * 1000)
