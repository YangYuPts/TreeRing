"""回收站接口：列表、恢复、彻底删除、立即清理（PROJECT.md §5.2）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app import chapters, trash
from app.auth import require_token
from app.errors import api_error
from app.timeutil import now_iso
from models.vector import pack

router = APIRouter(
    prefix="/api/v1/trash",
    tags=["trash"],
    dependencies=[Depends(require_token)],
)


def _event_item(row, retention: int) -> dict:
    return {
        "event_id": row["id"],
        "title": row["title"],
        "start_time": row["start_time"],
        "time_precision": row["time_precision"],
        "deleted_at": row["deleted_at"],
        "days_left": trash.days_left(row["deleted_at"], retention),
    }


def _entry_item(row, retention: int) -> dict:
    content = row["content"] or ""
    return {
        "entry_id": row["id"],
        "content": content[:120] + ("…" if len(content) > 120 else ""),
        "source_channel": row["source_channel"],
        "deleted_at": row["deleted_at"],
        "days_left": trash.days_left(row["deleted_at"], retention),
    }


@router.get("")
def list_trash(request: Request) -> dict:
    db = request.app.state.db
    retention = trash.retention_days(request.app.state.store)
    events = db.conn.execute(
        "SELECT * FROM events WHERE status = 'deleted' AND deleted_at IS NOT NULL"
        " ORDER BY deleted_at DESC"
    ).fetchall()
    entries = db.conn.execute(
        "SELECT * FROM entries WHERE deleted_at IS NOT NULL"
        " ORDER BY deleted_at DESC"
    ).fetchall()
    return {
        "retention_days": retention,
        "events": [_event_item(row, retention) for row in events],
        "entries": [_entry_item(row, retention) for row in entries],
    }


@router.post("/events/{event_id}/restore")
async def restore_event(event_id: str, request: Request) -> dict:
    db = request.app.state.db
    row = db.conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
    if row is None or row["status"] != "deleted":
        raise api_error(404, "not_found", "回收站里没有这个事件")
    now = now_iso()
    db.conn.execute(
        "UPDATE events SET status = 'active', deleted_at = NULL, updated_at = ?"
        " WHERE id = ?",
        (now, event_id),
    )
    entities = [
        dict(item)
        for item in db.conn.execute(
            "SELECT en.name, en.entity_type FROM event_entities ee"
            " JOIN entities en ON en.id = ee.entity_id WHERE ee.event_id = ?",
            (event_id,),
        ).fetchall()
    ]
    chapters.assign(db.conn, event_id, row["start_time"], row["time_precision"], entities)
    db.conn.commit()

    if db.vector_enabled:
        text = f"{row['title']}\n{row['description'] or ''}".strip()
        try:
            vector = await request.app.state.bundle.embed(text)
            db.conn.execute("DELETE FROM vec_events WHERE event_id = ?", (event_id,))
            db.conn.execute(
                "INSERT INTO vec_events (event_id, embedding) VALUES (?, ?)",
                (event_id, pack(vector)),
            )
            db.conn.commit()
        except Exception:  # noqa: BLE001 - 向量只是缓存，失败不影响恢复
            pass
    return {"event_id": event_id, "status": "active"}


@router.post("/entries/{entry_id}/restore")
def restore_entry(entry_id: str, request: Request) -> dict:
    db = request.app.state.db
    row = db.conn.execute(
        "SELECT id FROM entries WHERE id = ? AND deleted_at IS NOT NULL", (entry_id,)
    ).fetchone()
    if row is None:
        raise api_error(404, "not_found", "回收站里没有这条记录")
    db.conn.execute("UPDATE entries SET deleted_at = NULL WHERE id = ?", (entry_id,))
    db.conn.commit()
    return {"entry_id": entry_id, "status": "active"}


@router.delete("/events/{event_id}")
def purge_event(event_id: str, request: Request) -> dict:
    db = request.app.state.db
    row = db.conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
    if row is None or row["status"] != "deleted":
        raise api_error(404, "not_found", "回收站里没有这个事件")
    trash.hard_delete_event(db.conn, event_id)
    db.conn.commit()
    return {"event_id": event_id, "status": "purged"}


@router.delete("/entries/{entry_id}")
def purge_entry(entry_id: str, request: Request) -> dict:
    db = request.app.state.db
    row = db.conn.execute(
        "SELECT id FROM entries WHERE id = ? AND deleted_at IS NOT NULL", (entry_id,)
    ).fetchone()
    if row is None:
        raise api_error(404, "not_found", "回收站里没有这条记录")
    trash.hard_delete_entry(db.conn, entry_id)
    db.conn.commit()
    return {"entry_id": entry_id, "status": "purged"}


@router.post("/purge")
def purge_now(request: Request) -> dict:
    """手动清理已过期内容（平时由后台任务每小时自动执行）。"""
    db = request.app.state.db
    retention = trash.retention_days(request.app.state.store)
    counts = trash.purge_expired(db, retention)
    return {"retention_days": retention, **counts}
