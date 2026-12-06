"""回收站接口：列表、恢复、彻底删除、立即清理（PROJECT.md §5.2）。

P0：读走只读连接，写走单写者事务；恢复后的向量写入单独短事务。
"""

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
    with db.read() as conn:
        events = conn.execute(
            "SELECT * FROM events WHERE status = 'deleted' AND deleted_at IS NOT NULL"
            " ORDER BY deleted_at DESC"
        ).fetchall()
        entries = conn.execute(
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
    now = now_iso()
    with db.write(immediate=True) as conn:
        row = conn.execute(
            "SELECT * FROM events WHERE id = ?", (event_id,)
        ).fetchone()
        if row is None or row["status"] != "deleted":
            raise api_error(404, "not_found", "回收站里没有这个事件")
        conn.execute(
            "UPDATE events SET status = 'active', deleted_at = NULL, updated_at = ?"
            " WHERE id = ?",
            (now, event_id),
        )
        entities = [
            dict(item)
            for item in conn.execute(
                "SELECT en.name, en.entity_type FROM event_entities ee"
                " JOIN entities en ON en.id = ee.entity_id WHERE ee.event_id = ?",
                (event_id,),
            ).fetchall()
        ]
        chapters.assign(conn, event_id, row["start_time"], row["time_precision"], entities)

    if db.vector_enabled:
        text = f"{row['title']}\n{row['description'] or ''}".strip()
        try:
            vector = await request.app.state.bundle.embed(text)
            with db.write() as conn:
                conn.execute("DELETE FROM vec_events WHERE event_id = ?", (event_id,))
                conn.execute(
                    "INSERT INTO vec_events (event_id, embedding) VALUES (?, ?)",
                    (event_id, pack(vector)),
                )
        except Exception:  # noqa: BLE001 - 向量只是缓存，失败不影响恢复
            pass
    return {"event_id": event_id, "status": "active"}


@router.post("/entries/{entry_id}/restore")
def restore_entry(entry_id: str, request: Request) -> dict:
    db = request.app.state.db
    with db.write(immediate=True) as conn:
        row = conn.execute(
            "SELECT id FROM entries WHERE id = ? AND deleted_at IS NOT NULL",
            (entry_id,),
        ).fetchone()
        if row is None:
            raise api_error(404, "not_found", "回收站里没有这条记录")
        conn.execute("UPDATE entries SET deleted_at = NULL WHERE id = ?", (entry_id,))
    return {"entry_id": entry_id, "status": "active"}


@router.delete("/events/{event_id}")
def purge_event(event_id: str, request: Request) -> dict:
    db = request.app.state.db
    with db.write(immediate=True) as conn:
        row = conn.execute(
            "SELECT * FROM events WHERE id = ?", (event_id,)
        ).fetchone()
        if row is None or row["status"] != "deleted":
            raise api_error(404, "not_found", "回收站里没有这个事件")
        trash.hard_delete_event(conn, event_id)
    return {"event_id": event_id, "status": "purged"}


@router.delete("/entries/{entry_id}")
def purge_entry(entry_id: str, request: Request) -> dict:
    db = request.app.state.db
    with db.write(immediate=True) as conn:
        row = conn.execute(
            "SELECT id FROM entries WHERE id = ? AND deleted_at IS NOT NULL",
            (entry_id,),
        ).fetchone()
        if row is None:
            raise api_error(404, "not_found", "回收站里没有这条记录")
        trash.hard_delete_entry(conn, entry_id)
    return {"entry_id": entry_id, "status": "purged"}


@router.post("/purge")
def purge_now(request: Request) -> dict:
    """手动清理已过期内容（平时由后台任务每小时自动执行）。"""
    db = request.app.state.db
    retention = trash.retention_days(request.app.state.store)
    counts = trash.purge_expired(db, retention)
    return {"retention_days": retention, **counts}
