"""时间工具：全库统一使用带时区的 ISO 8601 字符串；展示与分组按用户本地时区。"""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TZ = "Asia/Shanghai"


def now_iso() -> str:
    """服务端当前时间，例：2026-12-04T10:00:00.123+00:00。"""
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def to_utc_iso(value: str) -> str:
    """把带时区的 ISO 8601 统一成 UTC 字符串（保证字符串排序 = 时间排序）。"""
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("时间必须带时区")
    return parsed.astimezone(UTC).isoformat(timespec="seconds")


def tzinfo(name: str | None) -> ZoneInfo:
    """取时区；未知名称回退到默认时区。"""
    try:
        return ZoneInfo(name or DEFAULT_TZ)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TZ)


def local_year(value: str | None, name: str = DEFAULT_TZ) -> int | None:
    """ISO 时间在本地时区的年份。"""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(tzinfo(name)).year


def year_bounds_utc(year: int, name: str = DEFAULT_TZ) -> tuple[str, str]:
    """本地年份 [year-01-01, (year+1)-01-01) 对应的 UTC 边界。"""
    zone = tzinfo(name)
    start = datetime(year, 1, 1, tzinfo=zone)
    end = datetime(year + 1, 1, 1, tzinfo=zone)
    return (
        start.astimezone(UTC).isoformat(timespec="seconds"),
        end.astimezone(UTC).isoformat(timespec="seconds"),
    )
