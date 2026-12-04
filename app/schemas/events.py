"""events 相关模型。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

TimePrecision = Literal["exact", "day", "month", "year", "range", "unknown"]
EventStatus = Literal["active", "user_edited", "merged", "deleted"]


class EventPatch(BaseModel):
    """PATCH 为部分字段更新：未出现的字段不修改。"""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    start_time: str | None = None
    end_time: str | None = None
    time_precision: TimePrecision | None = None
    time_raw: str | None = None
    location: str | None = None
    status: EventStatus | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
