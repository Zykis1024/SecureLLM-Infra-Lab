"""The supported text subset of chat completions."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=4096)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: Literal["mock", "deepseek-flash", "deepseek-v4-pro"] = "mock"
    messages: list[Message] = Field(min_length=1, max_length=32)
    stream: StrictBool = False

    @field_validator("messages")
    @classmethod
    def require_user_turn(cls, messages: list[Message]) -> list[Message]:
        if messages[-1].role != "user":
            raise ValueError("The final message must have role user.")
        return messages

    @model_validator(mode="after")
    def supported_stream(self):
        if self.stream and self.model == "mock":
            raise ValueError("Mock does not support streaming.")
        return self


class Reply(BaseModel):
    role: Literal["assistant"] = "assistant"
    content: str


class Choice(BaseModel):
    index: int = 0
    message: Reply
    finish_reason: Literal["stop", "length"] = "stop"


class ChatResponse(BaseModel):
    id: str
    object: Literal["chat.completion"] = "chat.completion"
    created: int
    model: str
    choices: list[Choice]
    usage: dict[str, int] | None = None


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail
