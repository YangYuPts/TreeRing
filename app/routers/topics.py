"""话题 MVP 接口：列表、详情、候选建议、创建、挂事件（D074）。"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from app import topics as topics_service
from app.auth import require_token
from app.dbaccess import read_conn
from app.errors import api_error

router = APIRouter(
    prefix="/api/v1/topics", tags=["topics"], dependencies=[Depends(require_token)]
)


class TopicCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    source: str = Field(default="user", max_length=20)
    event_ids: list[str] = Field(default_factory=list)


class TopicAttach(BaseModel):
    event_id: str


class SuggestionDismiss(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    suggestion_id: str | None = None


@router.get("")
def list_topics(conn: Annotated[sqlite3.Connection, Depends(read_conn)]) -> dict:
    return {"items": topics_service.list_topics(conn)}


@router.get("/suggestions")
def suggestions(
    conn: Annotated[sqlite3.Connection, Depends(read_conn)],
    limit: int = Query(default=30, ge=1, le=100),
) -> dict:
    return {"items": topics_service.suggestions(conn, limit)}


@router.post("/suggestions/dismiss")
def dismiss_suggestion(payload: SuggestionDismiss, request: Request) -> dict:
    """忽略一条话题建议：之后不再出现（阶段二 D060）。"""
    name = (payload.name or "").strip() or None
    if not name and not payload.suggestion_id:
        raise api_error(400, "invalid_request", "需要 name 或 suggestion_id")
    with request.app.state.db.write(immediate=True) as conn:
        result = topics_service.dismiss_suggestion(conn, name, payload.suggestion_id)
    if result is None:
        raise api_error(404, "not_found", "建议不存在")
    return {"ok": True, **result}


@router.post("")
def create_topic(payload: TopicCreate, request: Request) -> dict:
    with request.app.state.db.write(immediate=True) as conn:
        if conn.execute(
            "SELECT 1 FROM topics WHERE name = ?", (payload.name.strip(),)
        ).fetchone():
            raise api_error(409, "topic_exists", "同名话题已存在")
        topic_id = topics_service.create(
            conn, payload.name.strip(), payload.source, payload.event_ids
        )
        detail = topics_service.topic_detail(conn, topic_id)
    return detail or {}


@router.get("/{topic_id}")
def topic_detail(
    topic_id: str, conn: Annotated[sqlite3.Connection, Depends(read_conn)]
) -> dict:
    detail = topics_service.topic_detail(conn, topic_id)
    if detail is None:
        raise api_error(404, "not_found", "话题不存在")
    return detail


@router.post("/{topic_id}/attach")
def attach(topic_id: str, payload: TopicAttach, request: Request) -> dict:
    with request.app.state.db.write(immediate=True) as conn:
        ok = topics_service.attach(conn, topic_id, payload.event_id)
        if not ok:
            raise api_error(404, "not_found", "话题或事件不存在")
        detail = topics_service.topic_detail(conn, topic_id)
    return detail or {}
