"""对话追问的请求模型（PROJECT.md §5.2 chat）。"""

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
