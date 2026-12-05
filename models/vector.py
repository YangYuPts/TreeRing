"""sqlite-vec 向量表：可丢弃缓存（P7），维度由 EMBED_DIM 决定。

向量以紧凑 float32 二进制写入（比 JSON 文本节省一半空间，sqlite-vec 原生支持）。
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


def ensure_schema(conn: sqlite3.Connection, dim: int) -> bool:
    """按配置维度与距离度量创建向量表；不匹配时丢弃重建（P7）。"""
    if not load_extension(conn):
        return False
    for table, key in VEC_TABLES.items():
        sql = _table_sql(conn, table)
        current = _current_dim(conn, table)
        mismatch = current is not None and (current != dim or sql is None or METRIC not in sql)
        if mismatch and sql is not None:
            log.warning("向量表 %s 与配置不符（dim=%s -> %s），丢弃重建", table, current, dim)
            conn.execute(f"DROP TABLE {table}")
        conn.execute(
            f"CREATE VIRTUAL TABLE IF NOT EXISTS {table} USING vec0("
            f"{key} TEXT PRIMARY KEY, embedding FLOAT[{dim}] distance_metric={METRIC})"
        )
    conn.commit()
    return True
