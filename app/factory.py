"""FastAPI entry point. Request bodies and backend errors stay out of logs."""

from http import HTTPStatus
from pathlib import Path
from time import time
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.exceptions import HTTPException

from app.access.authentication import Authenticator
from app.access.config import AccessConfig, load_access
from app.access.rate_limiter import RateLimiter, SlidingWindow
from app.access.shared import QuotaUnavailable, SharedQuota, configured, idempotency
from app.adapters import MockModel, ModelAdapter, complete_with_timeout
from app.budget import Exhausted
from app.deepseek import Provider, Unavailable
from app.deepseek_protocol import buffered_sse
from app.modelshield import LocalFailure, ModelShield
from app.observability.audit import RequestAudit, Sink, stdout_line
from app.observability.metrics import Metrics
from app.observability.request_context import CHAT, ChatContext
from app.observability.runtime import RuntimeProbe
from app.replica_pool import ReplicaPool
from app.schemas import (
    ChatRequest,
    ChatResponse,
    Choice,
    ErrorDetail,
    ErrorResponse,
    FlashRequest,
    LocalRequest,
    LocalResponse,
    ProRequest,
    ProviderChoice,
    ProviderResponse,
    Reply,
)
from app.security.nemo import MARKERS, EngineError
from app.security.pipeline import Pipeline, Rail
from app.security.policy_loader import DEFAULT_PATH, load_security_policy


def error(status: int, code: str, message: str) -> JSONResponse:
    body = ErrorResponse(error=ErrorDetail(code=code, message=message))
    return JSONResponse(status_code=status, content=body.model_dump())


def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Never expose Pydantic's input, arbitrary field names or validator context.
    issue = exc.errors()[0]
    if issue["type"] == "json_invalid":
        return error(400, "invalid_json", "Malformed JSON body.")
    if issue["type"] == "extra_forbidden":
        return error(422, "invalid_request", "Unsupported field in request.")
    cloud = request.app.state.cloud
    hints = {
        "model": "Unsupported text model."
        if cloud or request.app.state.local
        else "Only model 'mock' is supported.",
        "stream": "Invalid stream option." if cloud else "Only stream=false is supported.",
        "messages": "Send 1 to 32 messages ending with a user message.",
        "role": "Role must be system, user or assistant.",
        "content": "Content must be nonblank text of at most 4096 characters.",
    }
    hint = hints.get(issue["loc"][-1], "Expected a JSON object with a messages list.")
    return error(422, "invalid_request", hint)


def create_app(
    adapter: ModelAdapter | None = None,
    *,
    timeout_seconds: float = 2,
    policy_path: Path = DEFAULT_PATH,
    audit_sink: Sink = stdout_line,
    access: AccessConfig | None = None,
    limiter: RateLimiter | None = None,
    rail: Rail | None = None,
    provider: Provider | None = None,
    local: ModelShield | ReplicaPool | None = None,
    metrics_enabled: bool = False,
    nemo_path: Path = MARKERS,
) -> FastAPI:
    policy = load_security_policy(policy_path)
    settings = load_access() if access is None else access
    backend = MockModel() if adapter is None else adapter
    pipeline = Pipeline(policy, rail=rail, path=nemo_path)
    if limiter is None:
        limiter = configured(settings) or SlidingWindow(settings)
    shared = limiter if isinstance(limiter, SharedQuota) else None
    if shared and provider is not None:
        provider.ledger = shared

    api = FastAPI(title="SecureLLM-Infra-Lab", version="0.1.0", lifespan=pipeline.lifespan)
    metrics = Metrics(provider, local is not None) if metrics_enabled else None
    if metrics is not None:
        probe = (
            local if isinstance(local, ReplicaPool) else RuntimeProbe(local) if local else None
        )

        async def scrape():
            balances = backlog = None
            if shared is not None:
                try:
                    balances = await shared.snapshot()
                    backlog = await shared.outstanding()
                except QuotaUnavailable:
                    pass
            runtime = await probe.read() if probe else ""
            return metrics.scrape(runtime, shared=shared, balances=balances, backlog=backlog)

        api.add_api_route("/metrics", scrape, methods=["GET"], include_in_schema=False)
    api.add_middleware(
        ChatContext,
        metrics=metrics,
        version=policy.policy_version,
        rail_version=pipeline.rail.version if pipeline.rail is not None else None,
        sink=audit_sink,
        authenticator=Authenticator(settings),
        limiter=limiter,
    )
    api.add_exception_handler(RequestValidationError, invalid_request)

    @api.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        response = error(exc.status_code, "http_error", HTTPStatus(exc.status_code).phrase)
        if exc.headers:
            response.headers.update(exc.headers)
        return response

    @api.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    headers = {
        "X-Request-ID": {
            "description": "Server-generated request correlation ID.",
            "schema": {"type": "string", "format": "uuid"},
        }
    }
    quota_headers = {
        **headers,
        "X-RateLimit-Limit": {
            "description": "Requests per window",
            "schema": {"type": "integer"},
        },
        "X-RateLimit-Remaining": {
            "description": "Remaining after admission",
            "schema": {"type": "integer"},
        },
    }
    response_headers = {
        401: {
            **headers,
            "WWW-Authenticate": {"schema": {"type": "string", "example": "Bearer"}},
        },
        429: {
            **quota_headers,
            "Retry-After": {
                "description": "Seconds until next available slot",
                "schema": {"type": "integer", "minimum": 1},
            },
        },
    }
    errors = {
        401: "Bearer authentication required: invalid_api_key.",
        429: "Request quota exhausted: rate_limit_exceeded.",
        400: "Malformed JSON: invalid_json.",
        403: "Rejected: input_policy_blocked or output_policy_blocked.",
        422: "Validation failed: invalid_request.",
        500: "Internal error: internal_error.",
        502: "Backend error: model_error.",
        503: (
            "Component failure: authentication_unavailable, rate_limit_unavailable, "
            "input_check_failed or output_check_failed. Quota headers follow admission only."
        ),
        504: "Backend timeout: model_timeout.",
    }

    operation = {"security": [{"BearerAuth": []}]}
    if shared:
        response_headers[409] = headers
        operation["parameters"] = [
            {
                "name": "Idempotency-Key",
                "in": "header",
                "required": False,
                "description": "Required for provider calls. Duplicate keys return 409.",
                "schema": {"type": "string", "pattern": "^[A-Za-z0-9_.:-]{1,128}$"},
            }
        ]
        errors[409] = "Duplicate Idempotency-Key within the retention interval."
        errors[400] += " Invalid or missing required Idempotency-Key."
        errors[503] += " Shared quota unavailable or budget exhausted."

    # Advertise only the contract available on this instance.
    api.state.cloud = provider is not None
    api.state.local = local is not None
    request_schema = ChatRequest
    response_schema = ChatResponse
    success = {"headers": quota_headers}
    if provider is not None:
        request_schema = {"deepseek-flash": FlashRequest, "deepseek-v4-pro": ProRequest}[
            provider.model
        ]
        response_schema = ProviderResponse
        success["content"] = {"text/event-stream": {}}

    if local is not None:
        request_schema = request_schema | LocalRequest
        if provider is None:
            response_schema = LocalResponse
        errors[503] += " Local inference may be busy, not ready or unreachable."

    @api.post(
        CHAT,
        response_model=response_schema,
        response_model_exclude_none=True,
        openapi_extra=operation,
        responses={
            200: success,
            **{
                status: {
                    "model": ErrorResponse,
                    "description": detail,
                    "headers": response_headers.get(status, quota_headers),
                }
                for status, detail in errors.items()
            },
        },
    )
    async def chat(
        request: Request, payload: request_schema
    ) -> ChatResponse | JSONResponse | StreamingResponse:
        """Check all input messages before generation and mask or block the final reply."""
        audit: RequestAudit = request.state.audit
        is_local = isinstance(payload, LocalRequest)
        external = provider is not None and payload.model == provider.model
        if payload.model != "mock" and not (is_local or external):
            return error(422, "invalid_request", "Model is not enabled.")
        try:
            clean = await pipeline.input(payload.messages, audit)
        except Exception as exc:
            if not isinstance(exc, EngineError):
                audit.failed("INPUT")
            return error(503, "input_check_failed", "Input check unavailable.")
        if clean is None:
            return error(403, "input_policy_blocked", "Request blocked by input policy.")

        if shared and external and idempotency(request.scope["headers"]) is None:
            audit.invalid_key = True
            return error(400, "idempotency_key_required", "Idempotency key required.")
        usage = None
        finish = "stop"
        try:
            if is_local:
                text, finish = await local.complete(
                    clean, payload.max_tokens, audit, request.receive
                )
            elif external:
                result = await provider.complete(clean, payload.stream)
                text = result.content
                finish = result.finish
                usage = result.usage.public()
            else:
                text = await complete_with_timeout(backend, clean, timeout_seconds)
        except LocalFailure as exc:
            return error(exc.status, exc.code, "Local inference request failed.")
        except Exhausted:
            return error(503, "budget_exhausted", "Request exceeds the configured budget.")
        except QuotaUnavailable:
            return error(503, "budget_unavailable", "Budget service unavailable.")
        except Unavailable as exc:
            if exc.reason == "size":
                return error(422, "invalid_request", "Model input too large.")
            return error(503, "model_" + exc.reason, "Model temporarily unavailable.")
        except TimeoutError:
            return error(504, "model_timeout", "Model response timed out.")
        except Exception:
            return error(502, "model_error", "Model request failed.")

        # A policy decision must never trigger another generation attempt.
        try:
            checked = await pipeline.output(text, audit)
        except Exception as exc:
            if not isinstance(exc, EngineError):
                audit.failed("OUTPUT")
            return error(503, "output_check_failed", "Output check unavailable.")
        if checked is None:
            return error(403, "output_policy_blocked", "Response blocked by output policy.")
        meta = dict(id=f"chatcmpl-{uuid4().hex}", created=int(time()), model=payload.model)
        if payload.stream:
            return buffered_sse(meta, checked, finish, usage)
        if is_local:
            return LocalResponse(
                **meta,
                choices=[ProviderChoice(message=Reply(content=checked), finish_reason=finish)],
            )
        if not external:
            return ChatResponse(**meta, choices=[Choice(message=Reply(content=checked))])
        return ProviderResponse(
            **meta,
            usage=usage,
            choices=[ProviderChoice(message=Reply(content=checked), finish_reason=finish)],
        )

    # Document the ASGI check without asking FastAPI to authenticate a second time.
    api.openapi()["components"].setdefault("securitySchemes", {})["BearerAuth"] = {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "API Key",
    }
    return api
