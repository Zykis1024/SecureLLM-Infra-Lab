"""FastAPI entry point. Request bodies and backend errors stay out of logs."""

from http import HTTPStatus
from time import time
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.adapters import MockModel, ModelAdapter, complete_with_timeout
from app.schemas import ChatRequest, ChatResponse, Choice, ErrorDetail, ErrorResponse, Reply
from app.security.input_guard import check_input
from app.security.output_guard import check_output
from app.security.policies import Action


def error(status: int, code: str, message: str) -> JSONResponse:
    body = ErrorResponse(error=ErrorDetail(code=code, message=message))
    return JSONResponse(status_code=status, content=body.model_dump())


def invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
    # Never expose Pydantic's input, arbitrary field names or validator context.
    issue = exc.errors()[0]
    if issue["type"] == "json_invalid":
        return error(400, "invalid_json", "Malformed JSON body.")
    if issue["type"] == "extra_forbidden":
        return error(422, "invalid_request", "Unsupported field in request.")
    hints = {
        "model": "Only model 'mock' is supported.",
        "stream": "Only stream=false is supported.",
        "messages": "Send 1 to 32 messages ending with a user message.",
        "role": "Role must be system, user or assistant.",
        "content": "Content must be nonblank text of at most 4096 characters.",
    }
    hint = hints.get(issue["loc"][-1], "Expected a JSON object with a messages list.")
    return error(422, "invalid_request", hint)


def create_app(adapter: ModelAdapter | None = None, *, timeout_seconds: float = 2) -> FastAPI:
    backend = MockModel() if adapter is None else adapter
    api = FastAPI(title="SecureLLM-Infra-Lab", version="0.1.0")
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

    @api.post(
        "/v1/chat/completions",
        response_model=ChatResponse,
        responses={
            **{status: {"model": ErrorResponse} for status in (400, 422, 502, 504)},
            403: {
                "model": ErrorResponse,
                "description": "Rejected: input_policy_blocked or output_policy_blocked.",
            },
            503: {
                "model": ErrorResponse,
                "description": "Check unavailable: input_check_failed or output_check_failed.",
            },
        },
    )
    async def chat(payload: ChatRequest) -> ChatResponse | JSONResponse:
        """Check all input messages before generation and mask or block the final reply."""
        try:
            result = check_input(payload.messages)
        except Exception:
            # Never forward unverified messages or expose the exception text.
            return error(503, "input_check_failed", "Input check unavailable.")
        if result.action is Action.BLOCK:
            return error(403, result.reason_code, "Request blocked by input policy.")

        try:
            text = await complete_with_timeout(
                backend, result.processed_messages, timeout_seconds
            )
        except TimeoutError:
            return error(504, "model_timeout", "Model response timed out.")
        except Exception:
            return error(502, "model_error", "Model request failed.")

        # A policy decision must never trigger another generation attempt.
        try:
            output = check_output(text)
            if output.action is Action.BLOCK:
                return error(403, output.reason_code, "Response blocked by output policy.")
            if output.processed_text is None:
                raise ValueError("Missing checked reply")
            reply = Reply(content=output.processed_text)
        except Exception:
            return error(503, "output_check_failed", "Output check unavailable.")

        return ChatResponse(
            id=f"chatcmpl-{uuid4().hex}",
            created=int(time()),
            model=payload.model,
            choices=[Choice(message=reply)],
        )

    return api


app = create_app()
