"""FastAPI 依赖：读请求使用独立只读连接（P0 单写者模型）。"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator

from fastapi import Request


def read_conn(request: Request) -> Iterator[sqlite3.Connection]:
    conn = request.app.state.db.reader()
    try:
        yield conn
    finally:
        conn.close()
