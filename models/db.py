"""SQLite 连接与迁移管理。

单进程内共享一个连接（阶段零：FastAPI + 进程内 Worker 同事件循环）。
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

from app.timeutil import now_iso

from . import vector

log = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


class Database:
    def __init__(self, path: Path, *, embed_dim: int = 4096) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._configure()
        self.migrate()
        self.vector_enabled = vector.ensure_schema(self.conn, embed_dim)

    def _configure(self) -> None:
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA busy_timeout=5000")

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

    def ensure_vec(self, dim: int) -> bool:
        """按 embedding 维度建/重建 vec 缓存表（P7：维度变化即可丢弃重建）。"""
        self.vector_enabled = vector.ensure_schema(self.conn, dim)
        return self.vector_enabled

    def close(self) -> None:
        self.conn.close()
