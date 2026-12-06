"""事件关联的确认闭环：提议 → 用户确认/忽略（D073）。

关联由管道写入 `timeline_links`（status='proposed'），这里只负责查询与
确认；拒绝过的关联不会被再次提示（管道按 from/to/relation 去重）。
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.auth import require_token
from app.dbaccess import read_conn
from app.errors import api_error
from app.timeutil import now_iso

router = APIRouter(
    prefix="/api/v1/links", tags=["links"], dependencies=[Depends(require_token)]
)

STATUSES = {"proposed", "confirmed", "rejected"}


def _link_view(row) -> dict:
    return {
        "id": row["id"],
        "from": {
            "event_id": row["from_event_id"],
            "title": row["from_title"],
            "start_time": row["from_start"],
            "time_precision": row["from_precision"],
        },
        "to": {
            "event_id": row["to_event_id"],
            "title": row["to_title"],
            "start_time": row["to_start"],
            "time_precision": row["to_precision"],
        },
        "relation_type": row["relation_type"],
        "description": row["description"],
        "evidence": row["evidence"],
        "confidence": row["confidence"],
        "status": row["status"],
        "created_by": row["created_by"],
        "created_at": row["created_at"],
        "decided_at": row["decided_at"],
    }


_LINK_SQL = """
SELECT l.*,
       f.title AS from_title, f.start_time AS from_start, f.time_precision AS from_precision,
       t.title AS to_title, t.start_time AS to_start, t.time_precision AS to_precision
  FROM timeline_links l
  JOIN events f ON f.id = l.from_event_id
  JOIN events t ON t.id = l.to_event_id
 WHERE l.status = ?
   AND f.status NOT IN ('deleted', 'merged')
   AND t.status NOT IN ('deleted', 'merged')
 ORDER BY l.confidence DESC, l.created_at DESC
 LIMIT ?
"""


@router.get("")
def list_links(
    conn: Annotated[sqlite3.Connection, Depends(read_conn)],
    status: str = Query(default="proposed"),
    limit: int = Query(default=20, ge=1, le=100),
) -> dict:
    if status not in STATUSES:
        raise api_error(400, "invalid_status", f"未知状态：{status}")
    rows = conn.execute(_LINK_SQL, (status, limit)).fetchall()
    return {"items": [_link_view(row) for row in rows], "status": status}


def _decide(conn, link_id: str, status: str) -> dict:
    row = conn.execute("SELECT * FROM timeline_links WHERE id = ?", (link_id,)).fetchone()
    if row is None:
        raise api_error(404, "not_found", "关联不存在")
    if row["status"] != "proposed":
        raise api_error(409, "already_decided", "这条关联已经确认或忽略过了")
    conn.execute(
        "UPDATE timeline_links SET status = ?, decided_at = ? WHERE id = ?",
        (status, now_iso(), link_id),
    )
    row = conn.execute(
        "SELECT l.*, f.title AS from_title, f.start_time AS from_start,"
        " f.time_precision AS from_precision, t.title AS to_title,"
        " t.start_time AS to_start, t.time_precision AS to_precision"
        " FROM timeline_links l JOIN events f ON f.id = l.from_event_id"
        " JOIN events t ON t.id = l.to_event_id WHERE l.id = ?",
        (link_id,),
    ).fetchone()
    assert row is not None
    return _link_view(row)


@router.post("/{link_id}/accept")
def accept(link_id: str, request: Request) -> dict:
    with request.app.state.db.write(immediate=True) as conn:
        return _decide(conn, link_id, "confirmed")


@router.post("/{link_id}/reject")
def reject(link_id: str, request: Request) -> dict:
    with request.app.state.db.write(immediate=True) as conn:
        return _decide(conn, link_id, "rejected")
