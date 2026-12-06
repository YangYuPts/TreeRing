"""SQLite 连接与迁移管理。

P0：单写者模型——一个进程内只有一条写连接，所有写操作经 ``Database.lock``
串行化；读请求使用独立只读连接（WAL 下读写互不阻塞）。
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app.timeutil import now_iso

from . import vector

log = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


class Database:
    def __init__(
        self,
        path: Path,
        *,
        embed_dim: int = 4096,
        embed_model: str | None = None,
    ) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(
            self.path, check_same_thread=False, isolation_level=None
        )
        self.conn.row_factory = sqlite3.Row
        self._configure(self.conn)
        self.migrate()
        # 向量表不在构造时创建：只有拿到「生效配置」的调用方（lifespan、
        # 设置接口、reembed 脚本）才知道正确的模型与维度，构造时用默认值
        # 建表会在配置不同的情况下误删已有向量。
        self.vector_enabled = False
        self.vector_rebuilt = False
        self.embed_dim = embed_dim
        self.embed_model = embed_model

    def ensure_vec(self, dim: int, model: str | None = None) -> bool:
        """按 embedding 模型与维度建/重建 vec 缓存表（P7：可丢弃重建）。"""
        self.embed_dim = dim
        self.embed_model = model
        self.vector_enabled, self.vector_rebuilt = vector.ensure_schema(
            self.conn, dim, model
        )
        return self.vector_rebuilt

    def _configure(self, conn: sqlite3.Connection) -> None:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")

    # --- 连接 ---
    def reader(self) -> sqlite3.Connection:
        """开一条独立的只读连接；调用方负责关闭。"""
        conn = sqlite3.connect(self.path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=5000")
        if getattr(self, "vector_enabled", False):
            vector.load_extension(conn)
        conn.execute("PRAGMA query_only=ON")
        return conn

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        conn = self.reader()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def write(self, *, immediate: bool = False) -> Iterator[sqlite3.Connection]:
        """单写者事务：同一时刻只有一个写事务在跑（BEGIN IMMEDIATE 抢写锁）。"""
        with self.lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self.conn
            except BaseException:
                self.conn.rollback()
                raise
            else:
                self.conn.commit()

    # --- 迁移 ---
    def migrate(self) -> None:
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_version ("
            "version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        applied = {
            row[0]
            for row in self.conn.execute("SELECT version FROM schema_version")
        }
        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            version = int(path.name.split("_", 1)[0])
            if version in applied:
                continue
            log.info("应用迁移 %s", path.name)
            self.conn.executescript(path.read_text(encoding="utf-8"))
            self.conn.execute(
                "INSERT INTO schema_version (version, applied_at) VALUES (?, ?)",
                (version, now_iso()),
            )
            self.conn.commit()

    def close(self) -> None:
        with self.lock:
            self.conn.close()
