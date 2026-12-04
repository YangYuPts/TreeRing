"""时间工具：全库统一使用带时区的 ISO 8601 字符串。"""

from __future__ import annotations

from datetime import UTC, datetime


def now_iso() -> str:
    """服务端当前时间，例：2026-12-04T10:00:00.123+00:00。"""
    return datetime.now(UTC).isoformat(timespec="milliseconds")
