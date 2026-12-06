"""sqlite-vec 向量表：可丢弃缓存（P7）。

P0：向量表同时记录「embedding 模型 + 维度」，同维度换模型也必须重建，
避免检索混用新旧模型的向量。
"""

from __future__ import annotations

import logging
import sqlite3
import struct

log = logging.getLogger(__name__)

VEC_TABLES: dict[str, str] = {
    "vec_entries": "entry_id",
    "vec_events": "event_id",
}

# 统一用 cosine：embedding 模型输出未归一化，点积/欧氏距离会偏向长文本。
METRIC = "cosine"


def pack(vector: list[float]) -> bytes:
    """把向量打包成 sqlite-vec 接受的 float32 小端二进制。"""
    return struct.pack(f"<{len(vector)}f", *vector)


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


def _table_sql(conn: sqlite3.Connection, table: str) -> str | None:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    return row[0] if row is not None and row[0] else None


def _current_dim(conn: sqlite3.Connection, table: str) -> int | None:
    sql = _table_sql(conn, table)
    if sql is None:
        return None
    marker = "FLOAT["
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


def _meta(conn: sqlite3.Connection) -> dict[str, tuple[str | None, int | None]]:
    try:
        rows = conn.execute("SELECT kind, model, dim FROM vec_meta").fetchall()
    except sqlite3.OperationalError:
        return {}
    return {row["kind"]: (row["model"], row["dim"]) for row in rows}


def ensure_schema(
    conn: sqlite3.Connection, dim: int, model: str | None = None
) -> tuple[bool, bool]:
    """按配置模型与维度建表；不匹配时丢弃重建。

    返回 ``(可用, 是否重建)``。重建意味着旧向量已被清空，需要重新嵌入。
    """
    if not load_extension(conn):
        return False, False
    meta = _meta(conn)
    rebuilt = False
    for table, key in VEC_TABLES.items():
        sql = _table_sql(conn, table)
        current = _current_dim(conn, table)
        recorded_model, recorded_dim = meta.get(table, (None, None))
        mismatch = (
            sql is None
            or current is None
            or current != dim
            or METRIC not in sql
            or recorded_model != model
            or recorded_dim != dim
        )
        if mismatch and sql is not None:
            log.warning(
                "向量表 %s 与配置不符（model=%s/%s dim=%s/%s），丢弃重建",
                table,
                recorded_model,
                model,
                current,
                dim,
            )
            conn.execute(f"DROP TABLE {table}")
            rebuilt = True
        conn.execute(
            f"CREATE VIRTUAL TABLE IF NOT EXISTS {table} USING vec0("
            f"{key} TEXT PRIMARY KEY, embedding FLOAT[{dim}] distance_metric={METRIC})"
        )
        conn.execute(
            "INSERT INTO vec_meta (kind, model, dim, indexed_at) VALUES (?,?,?,"
            " strftime('%Y-%m-%dT%H:%M:%f+00:00','now'))"
            " ON CONFLICT(kind) DO UPDATE SET model=excluded.model,"
            " dim=excluded.dim, indexed_at=excluded.indexed_at",
            (table, model, dim),
        )
    conn.commit()
    return True, rebuilt


def stats(
    conn: sqlite3.Connection, model: str | None = None, dim: int | None = None
) -> dict:
    """当前向量缓存状态，供 /meta 与重嵌入入口使用。"""
    meta = _meta(conn)
    result: dict = {"enabled": True, "tables": {}, "needs_reembed": False}
    for table, _key in VEC_TABLES.items():
        recorded_model, recorded_dim = meta.get(table, (None, None))
        count = 0
        try:
            count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        except sqlite3.Error:
            result["enabled"] = False
        result["tables"][table] = {
            "model": recorded_model,
            "dim": recorded_dim,
            "count": count,
        }
        if count and (
            recorded_model != model
            or recorded_dim != dim
            or (recorded_model is None and count)
        ):
            result["needs_reembed"] = True
    return result
