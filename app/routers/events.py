"""事件接口：列表、详情、用户修正（P3 快照）、上下文、软删除。"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app import chapters
from app.auth import require_token
from app.dbaccess import read_conn
from app.errors import api_error
from app.schemas.events import EventPatch
from app.timeutil import now_iso, to_utc_iso

router = APIRouter(
    prefix="/api/v1/events",
    tags=["events"],
    dependencies=[Depends(require_token)],
)

_TIME_FIELDS = {"start_time", "end_time"}


def _event_dict(row) -> dict:
    return dict(row)


def _fetch_event(conn, event_id: str):
    row = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
    if row is None or row["status"] == "deleted":
        raise api_error(404, "not_found", "事件不存在")
    return row


@router.get("")
def list_events(
    conn: Annotated[sqlite3.Connection, Depends(read_conn)],
    start_after: str | None = None,
    start_before: str | None = None,
    entity_id: str | None = None,
    status: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    clauses = ["1=1"]
    params: list = []
    if start_after:
        clauses.append("e.start_time >= ?")
        params.append(to_utc_iso(start_after))
    if start_before:
        clauses.append("e.start_time <= ?")
        params.append(to_utc_iso(start_before))
    if entity_id:
        clauses.append(
            "e.id IN (SELECT event_id FROM event_entities WHERE entity_id = ?)"
        )
        params.append(entity_id)
    if status:
        clauses.append("e.status = ?")
        params.append(status)
    else:
        clauses.append("e.status NOT IN ('deleted', 'merged')")

    where = " AND ".join(clauses)
    total = conn.execute(
        f"SELECT COUNT(*) FROM events e WHERE {where}", params
    ).fetchone()[0]
    rows = conn.execute(
        f"SELECT e.* FROM events e WHERE {where}"
        " ORDER BY e.start_time DESC NULLS LAST, e.id DESC LIMIT ? OFFSET ?",
        [*params, limit, offset],
    ).fetchall()
    return {"items": [_event_dict(row) for row in rows], "total": total}


@router.get("/{event_id}")
def get_event(
    event_id: str, conn: Annotated[sqlite3.Connection, Depends(read_conn)]
) -> dict:
    row = _fetch_event(conn, event_id)
    entries = [
        dict(r)
        for r in conn.execute(
            "SELECT en.* FROM entries en"
            " JOIN event_entries ee ON ee.entry_id = en.id"
            " WHERE ee.event_id = ? ORDER BY en.created_at",
            (event_id,),
        ).fetchall()
    ]
    entities = [
        dict(r)
        for r in conn.execute(
            "SELECT et.*, ee.role FROM entities et"
            " JOIN event_entities ee ON ee.entity_id = et.id"
            " WHERE ee.event_id = ?",
            (event_id,),
        ).fetchall()
    ]
    revisions = [
        {**dict(r), "snapshot": json.loads(r["snapshot"])}
        for r in conn.execute(
            "SELECT * FROM event_revisions WHERE event_id = ?"
            " ORDER BY created_at DESC",
            (event_id,),
        ).fetchall()
    ]
    return {
        **_event_dict(row),
        "entries": entries,
        "entities": entities,
        "revisions": revisions,
        "chapters": chapters.for_events(conn, [event_id]).get(event_id, []),
    }


@router.patch("/{event_id}")
def patch_event(event_id: str, body: EventPatch, request: Request) -> dict:
    db = request.app.state.db
    changes = body.model_dump(exclude_unset=True)
    for field in _TIME_FIELDS & changes.keys():
        if changes[field] is not None:
            changes[field] = to_utc_iso(changes[field])
    with db.write(immediate=True) as conn:
        row = _fetch_event(conn, event_id)
        if not changes:
            return _event_dict(row)
        # 用户修正默认标记 user_edited（P3）
        changes.setdefault("status", "user_edited")
        conn.execute(
            "INSERT INTO event_revisions (id, event_id, snapshot, changed_by,"
            " created_at) VALUES (?, ?, ?, 'user', ?)",
            (
                uuid.uuid4().hex,
                event_id,
                json.dumps(_event_dict(row), ensure_ascii=False),
                now_iso(),
            ),
        )
        sets = ", ".join(f"{field} = ?" for field in changes)
        conn.execute(
            f"UPDATE events SET {sets}, revision = revision + 1, updated_at = ?"
            " WHERE id = ?",
            [*changes.values(), now_iso(), event_id],
        )
        # 时间/状态变化后重算章节归属（P0）
        chapters.recompute(conn, event_id)
    with db.read() as read:
        return _event_dict(_fetch_event(read, event_id))


@router.get("/{event_id}/context")
def event_context(
    event_id: str, conn: Annotated[sqlite3.Connection, Depends(read_conn)]
) -> dict:
    current = _fetch_event(conn, event_id)
    start = current["start_time"]

    previous = None
    following = None
    if start is not None:
        previous = conn.execute(
            "SELECT * FROM events WHERE status NOT IN ('deleted', 'merged')"
            " AND start_time IS NOT NULL AND (start_time, id) < (?, ?)"
            " ORDER BY start_time DESC, id DESC LIMIT 1",
            (start, event_id),
        ).fetchone()
        following = conn.execute(
            "SELECT * FROM events WHERE status NOT IN ('deleted', 'merged')"
            " AND start_time IS NOT NULL AND (start_time, id) > (?, ?)"
            " ORDER BY start_time ASC, id ASC LIMIT 1",
            (start, event_id),
        ).fetchone()
    return {
        "event": _event_dict(current),
        "previous": _event_dict(previous) if previous else None,
        "next": _event_dict(following) if following else None,
    }


@router.delete("/{event_id}")
def delete_event(event_id: str, request: Request) -> dict:
    """软删除事件：从时间线、章节、语义检索里消失，原始记录仍保留。"""
    db = request.app.state.db
    now = now_iso()
    with db.write(immediate=True) as conn:
        _fetch_event(conn, event_id)
        conn.execute(
            "UPDATE events SET status = 'deleted', deleted_at = ?, updated_at = ?"
            " WHERE id = ?",
            (now, now, event_id),
        )
        conn.execute("DELETE FROM event_chapters WHERE event_id = ?", (event_id,))
        if db.vector_enabled:
            conn.execute("DELETE FROM vec_events WHERE event_id = ?", (event_id,))
    return {"event_id": event_id, "status": "deleted"}
