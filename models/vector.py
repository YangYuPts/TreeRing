"""sqlite-vec 向量表：可丢弃缓存（P7），维度由 EMBED_DIM 决定。"""

from __future__ import annotations

import logging
import sqlite3

log = logging.getLogger(__name__)

VEC_TABLES: dict[str, str] = {
    "vec_entries": "entry_id",
    "vec_events": "event_id",
}


def load_extension(conn: sqlite3.Connection) -> bool:
    """加载 sqlite-vec 扩展；失败时降级（不阻塞主流程）。"""
    try:
        import sqlite_vec

        conn.enable_load_extension(True)
        try:
            sqlite_vec.load(conn)
        finally:
            conn.enable_load_extension(False)
        return True
    except Exception:  # noqa: BLE001 - 扩展缺失属于可降级情况
        log.warning("sqlite-vec 扩展加载失败，向量检索不可用", exc_info=True)
        return False


def _current_dim(conn: sqlite3.Connection, table: str) -> int | None:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    if row is None or not row[0]:
        return None
    marker = "FLOAT["
    sql = row[0]
    idx = sql.find(marker)
    if idx == -1:
        return None
    rest = sql[idx + len(marker) :]
    end = rest.find("]")
    if end == -1:
        return None
    try:
        return int(rest[:end])
    except ValueError:
        return None


def ensure_schema(conn: sqlite3.Connection, dim: int) -> bool:
    """按配置维度创建向量表；维度变化时丢弃重建（P7）。"""
    if not load_extension(conn):
        return False
    for table, key in VEC_TABLES.items():
        current = _current_dim(conn, table)
        if current is not None and current != dim:
            log.warning("向量表 %s 维度 %s -> %s，丢弃重建", table, current, dim)
            conn.execute(f"DROP TABLE {table}")
        conn.execute(
            f"CREATE VIRTUAL TABLE IF NOT EXISTS {table} USING vec0("
            f"{key} TEXT PRIMARY KEY, embedding FLOAT[{dim}])"
        )
    conn.commit()
    return True
