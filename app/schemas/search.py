"""检索请求体。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class SemanticSearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=10, ge=1, le=50)
    scope: Literal["both", "entries", "events"] = "both"


class KeywordSearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=20, ge=1, le=100)
