"""检索接口：语义（向量，P7 缓存）+ 关键词（LIKE 兜底）。

P0：读一律走独立只读连接；检索结果排除 deleted/merged 事件。
"""

from __future__ import annotations

import logging
import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Request

from app.auth import require_token
from app.errors import api_error
from app.schemas.search import KeywordSearchIn, SemanticSearchIn
from models.vector import pack

log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/search",
    tags=["search"],
    dependencies=[Depends(require_token)],
)


def _knn(conn: Any, table: str, key: str, vector: list[float], limit: int) -> list:
    """KNN 查询；维度/扩展异常时降级为空结果而不是 500。"""
    try:
        return conn.execute(
            f"SELECT {key} AS item_id, distance FROM {table}"
            " WHERE embedding MATCH ? ORDER BY distance LIMIT ?",
            (pack(vector), limit),
        ).fetchall()
    except sqlite3.Error as exc:
        log.warning("KNN 查询失败 table=%s: %s", table, exc)
        return []


def _entry_item(conn: Any, entry_id: str, distance: float | None = None) -> dict | None:
    row = conn.execute(
        "SELECT id, content, created_at, source_channel FROM entries"
        " WHERE id = ? AND deleted_at IS NULL",
        (entry_id,),
    ).fetchone()
    if row is None:
        return None
    item = {
        "kind": "entry",
        "id": row["id"],
        "content": row["content"],
        "created_at": row["created_at"],
        "source_channel": row["source_channel"],
    }
    if distance is not None:
        item["distance"] = round(float(distance), 6)
    return item


def _event_item(conn: Any, event_id: str, distance: float | None = None) -> dict | None:
    row = conn.execute(
        "SELECT id, title, start_time, time_precision, status FROM events WHERE id = ?",
        (event_id,),
    ).fetchone()
    if row is None or row["status"] in {"deleted", "merged"}:
        return None
    item = {
        "kind": "event",
        "id": row["id"],
        "title": row["title"],
        "start_time": row["start_time"],
        "time_precision": row["time_precision"],
    }
    if distance is not None:
        item["distance"] = round(float(distance), 6)
    return item


@router.post("/semantic")
async def semantic_search(request: Request, body: SemanticSearchIn) -> dict:
    db = request.app.state.db
    if not db.vector_enabled:
        raise api_error(503, "vectors_unavailable", "向量检索不可用：sqlite-vec 未加载")
    try:
        vector = await request.app.state.bundle.embed(body.query)
    except Exception as exc:  # noqa: BLE001 - 嵌入式模型可能未启动
        raise api_error(502, "embedding_unavailable", f"embedding 调用失败：{exc}") from exc

    items: list[dict] = []
    with db.read() as conn:
        if body.scope in {"both", "entries"}:
            for row in _knn(conn, "vec_entries", "entry_id", vector, body.limit):
                item = _entry_item(conn, row["item_id"], row["distance"])
                if item is not None:
                    items.append(item)
        if body.scope in {"both", "events"}:
            for row in _knn(conn, "vec_events", "event_id", vector, body.limit):
                item = _event_item(conn, row["item_id"], row["distance"])
                if item is not None:
                    items.append(item)
    items.sort(key=lambda item: item.get("distance", 0.0))
    return {"query": body.query, "items": items[: body.limit]}


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.post("/keyword")
def keyword_search(request: Request, body: KeywordSearchIn) -> dict:
    db = request.app.state.db
    pattern = f"%{_escape_like(body.query)}%"
    items: list[dict] = []
    with db.read() as conn:
        for row in conn.execute(
            "SELECT id, content, created_at, source_channel FROM entries"
            " WHERE deleted_at IS NULL AND content LIKE ? ESCAPE '\\'"
            " ORDER BY created_at DESC LIMIT ?",
            (pattern, body.limit),
        ):
            item = _entry_item(conn, row["id"])
            if item is not None:
                items.append(item)
        for row in conn.execute(
            "SELECT id, title, start_time, time_precision FROM events"
            " WHERE status NOT IN ('deleted', 'merged') AND (title LIKE ? ESCAPE '\\'"
            " OR description LIKE ? ESCAPE '\\')"
            " ORDER BY start_time DESC LIMIT ?",
            (pattern, pattern, body.limit),
        ):
            item = _event_item(conn, row["id"])
            if item is not None:
                items.append(item)
    return {"query": body.query, "items": items[: body.limit]}
