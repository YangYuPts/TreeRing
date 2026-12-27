"""对话相关请求模型（PROJECT.md §5.2 chat）。"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ChatStart(BaseModel):
    entry_id: str = Field(min_length=1)


class ChatMessage(BaseModel):
    session_id: str = Field(min_length=1)
    content: str = Field(min_length=1, max_length=5000)


class ChatClose(BaseModel):
    session_id: str = Field(min_length=1)
    reason: str | None = Field(default=None, max_length=200)


class ChatSay(BaseModel):
    """聊天式入口：一句话就是一条记录。"""

    content: str = Field(min_length=1, max_length=5000)


class ChatProactive(BaseModel):
    """主动开场（网页 reopen 或 AstrBot 定时触发）：按当前最值得聊的方向开口。"""

    record: bool = True
