"""entries 相关模型。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

SourceChannel = Literal["web", "harmony", "astrbot"]


class EntryCreate(BaseModel):
    content: str = Field(min_length=1, max_length=20000)
    source_channel: SourceChannel = "web"
    session_id: str | None = None
    client_created_at: str | None = None
    device_id: str | None = None
    metadata: dict[str, Any] | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)
