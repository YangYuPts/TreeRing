"""回收站：软删除事件的恢复、过期清理。

删除不再是「立刻消失」：事件/记录先标记 `deleted`/`deleted_at`，
在保留期内可以恢复；超过保留天数由后台任务物理删除。
保留天数存在 app_settings 的 `trash.retention_days`，0 表示永不自动清理。
"""

from __future__ import annotations

import logging
import math
import sqlite3
from datetime import UTC, datetime, timedelta

log = logging.getLogger(__name__)

RETENTION_KEY = "trash.retention_days"
DEFAULT_RETENTION_DAYS = 30
MAX_RETENTION_DAYS = 3650


def retention_days(store) -> int:
    try:
        value = int(
            store.effective().get("trash", {}).get(
                "retention_days", DEFAULT_RETENTION_DAYS
            )
        )
    except (TypeError, ValueError):
        value = DEFAULT_RETENTION_DAYS
    return max(0, min(value, MAX_RETENTION_DAYS))


def days_left(deleted_at: str | None, retention: int) -> int | None:
    """距离物理删除还有几天；`None` 表示不自动删除。"""
    if retention <= 0 or not deleted_at:
        return None
    try:
        when = datetime.fromisoformat(deleted_at)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    deadline = when + timedelta(days=retention)
    remaining = (deadline - datetime.now(UTC)).total_seconds() / 86400
    return max(0, math.ceil(remaining))


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name = ?",
        (name,),
    ).fetchone()
    return row is not None


def hard_delete_event(conn: sqlite3.Connection, event_id: str) -> None:
    """物理删除事件及其关联（向量、章节、实体链接、来源链接、修正、关系）。"""
    for table in ("event_chapters", "event_entities", "event_entries", "event_revisions"):
        conn.execute(f"DELETE FROM {table} WHERE event_id = ?", (event_id,))
    conn.execute(
        "DELETE FROM timeline_links WHERE from_event_id = ? OR to_event_id = ?",
        (event_id, event_id),
    )
    if _table_exists(conn, "vec_events"):
        conn.execute("DELETE FROM vec_events WHERE event_id = ?", (event_id,))
    conn.execute("DELETE FROM events WHERE id = ?", (event_id,))


def hard_delete_entry(conn: sqlite3.Connection, entry_id: str) -> None:
    """物理删除原始记录及其关联（向量、事件来源链接、提问记录）。"""
    if _table_exists(conn, "vec_entries"):
        conn.execute("DELETE FROM vec_entries WHERE entry_id = ?", (entry_id,))
    conn.execute("DELETE FROM event_entries WHERE entry_id = ?", (entry_id,))
    for table in ("topic_probes", "followup_sessions"):
        if _table_exists(conn, table):
            conn.execute(f"DELETE FROM {table} WHERE entry_id = ?", (entry_id,))
    conn.execute("DELETE FROM entries WHERE id = ?", (entry_id,))


def purge_expired(db, retention: int) -> dict[str, int]:
    """删除超过保留期的事件与记录，返回清理数量（单写者事务）。"""
    if retention <= 0:
        return {"events": 0, "entries": 0}
    cutoff = (datetime.now(UTC) - timedelta(days=retention)).isoformat(
        timespec="milliseconds"
    )
    with db.read() as conn:
        event_ids = [
            row["id"]
            for row in conn.execute(
                "SELECT id FROM events WHERE status = 'deleted'"
                " AND deleted_at IS NOT NULL AND deleted_at < ?",
                (cutoff,),
            ).fetchall()
        ]
        entry_ids = [
            row["id"]
            for row in conn.execute(
                "SELECT id FROM entries WHERE deleted_at IS NOT NULL AND deleted_at < ?",
                (cutoff,),
            ).fetchall()
        ]
    if not event_ids and not entry_ids:
        return {"events": 0, "entries": 0}
    with db.write(immediate=True) as conn:
        for event_id in event_ids:
            hard_delete_event(conn, event_id)
        for entry_id in entry_ids:
            hard_delete_entry(conn, entry_id)
    log.info(
        "回收站清理：事件 %d 条、记录 %d 条（保留 %d 天）",
        len(event_ids),
        len(entry_ids),
        retention,
    )
    return {"events": len(event_ids), "entries": len(entry_ids)}
