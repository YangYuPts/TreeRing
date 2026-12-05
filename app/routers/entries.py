"""记录接口：手写 SQL 迁移 + 软删除。"""

from __future__ import annotations

import json
from contextlib import suppress
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.auth import require_token
from app.errors import api_error
from app.ids import uuid7
from app.schemas.entries import EntryCreate
from app.timeutil import now_iso

router = APIRouter(
    prefix="/api/v1/entries",
    tags=["entries"],
    dependencies=[Depends(require_token)],
)


def _entry_dict(row) -> dict:
    data = dict(row)
    if data.get("metadata"):
        with suppress(json.JSONDecodeError):
            data["metadata"] = json.loads(data["metadata"])
    return data


@router.post("", status_code=202)
def create_entry(body: EntryCreate, request: Request) -> dict:
    db = request.app.state.db
    entry_id = uuid7()
    metadata = (
        json.dumps(body.metadata, ensure_ascii=False)
        if body.metadata is not None
        else None
    )
    db.conn.execute(
        "INSERT INTO entries (id, content, created_at, source_channel, session_id,"
        " device_id, metadata) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            entry_id,
            body.content,
            now_iso(),
            body.source_channel,
            body.session_id,
            body.device_id,
            metadata,
        ),
    )
    db.conn.commit()
    task_id = request.app.state.worker.enqueue(entry_id)
    return {"entry_id": entry_id, "task_id": task_id, "status": "accepted"}


@router.get("")
def list_entries(
    request: Request,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    source_channel: str | None = None,
) -> dict:
    db = request.app.state.db
    where = "WHERE deleted_at IS NULL"
    params: list = []
    if source_channel:
        where += " AND source_channel = ?"
        params.append(source_channel)

    total = db.conn.execute(
        f"SELECT COUNT(*) FROM entries {where}", params
    ).fetchone()[0]
    rows = db.conn.execute(
        f"SELECT * FROM entries {where} ORDER BY created_at DESC, id DESC"
        " LIMIT ? OFFSET ?",
        [*params, limit, offset],
    ).fetchall()
    return {"items": [_entry_dict(row) for row in rows], "total": total}


@router.get("/{entry_id}")
def get_entry(entry_id: str, request: Request) -> dict:
    db = request.app.state.db
    row = db.conn.execute(
        "SELECT * FROM entries WHERE id = ? AND deleted_at IS NULL", (entry_id,)
    ).fetchone()
    if row is None:
        raise api_error(404, "not_found", "记录不存在")
    event_ids = [
        r["event_id"]
        for r in db.conn.execute(
            "SELECT ee.event_id FROM event_entries ee JOIN events e"
            " ON e.id = ee.event_id"
            " WHERE ee.entry_id = ? AND e.status NOT IN ('deleted', 'merged')",
            (entry_id,),
        ).fetchall()
    ]
    return {**_entry_dict(row), "event_ids": event_ids}


@router.delete("/{entry_id}")
def delete_entry(entry_id: str, request: Request) -> dict:
    db = request.app.state.db
    row = db.conn.execute(
        "SELECT id FROM entries WHERE id = ? AND deleted_at IS NULL", (entry_id,)
    ).fetchone()
    if row is None:
        raise api_error(404, "not_found", "记录不存在")
    db.conn.execute(
        "UPDATE entries SET deleted_at = ? WHERE id = ?", (now_iso(), entry_id)
    )
    db.conn.commit()
    return {"status": "deleted", "entry_id": entry_id}
