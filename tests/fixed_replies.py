"""Loopback smoke-test applications. Select the fixed reply at startup only."""

from collections.abc import Sequence
from dataclasses import dataclass, field

from app.factory import create_app
from app.schemas import Message


@dataclass(frozen=True)
class FixedResponseModel:
    reply: str = field(repr=False)

    async def complete(self, messages: Sequence[Message]) -> str:
        return self.reply


masked_app = create_app(
    FixedResponseModel("测试邮箱 demo@example.com，\n客户编号 DEMO-CUSTOMER-12345。")
)
blocked_app = create_app(FixedResponseModel("合成回复 [DEMO_OUTPUT_BLOCK] demo@example.com"))
