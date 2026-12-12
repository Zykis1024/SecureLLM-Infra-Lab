"""The supported, non-streaming subset of chat completions."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=4096)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: Literal["mock"] = "mock"
    messages: list[Message] = Field(min_length=1, max_length=32)
    stream: Literal[False] = False

    @field_validator("messages")
    @classmethod
    def require_user_turn(cls, messages: list[Message]) -> list[Message]:
        if messages[-1].role != "user":
            raise ValueError("The final message must have role user.")
        return messages

    @field_validator("stream", mode="before")
    @classmethod
    def non_streaming_only(cls, value: object) -> bool:
        if value is not False:
            raise ValueError("Only stream=false is supported.")
        return False


class Reply(BaseModel):
    role: Literal["assistant"] = "assistant"
    content: str


class Choice(BaseModel):
    index: int = 0
    message: Reply
    finish_reason: Literal["stop"] = "stop"


class ChatResponse(BaseModel):
    id: str
    object: Literal["chat.completion"] = "chat.completion"
    created: int
    model: str
    choices: list[Choice]


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail
