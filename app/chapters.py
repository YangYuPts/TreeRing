"""章节：时期（period）与主题（theme）的索引层。

事件是唯一存储单位；章节只是给事件加一层可浏览的索引（PROJECT.md §4.2）。
时期按用户本地时区推导（P0），主题由实体类型启发式映射；事件的时间、地点、
实体或状态变化后必须重算归属，避免索引与实际数据脱节。
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any

from app.ids import uuid7
from app.timeutil import DEFAULT_TZ, now_iso, tzinfo

SEASON_BY_MONTH = {
    1: "冬",
    2: "冬",
    3: "春",
    4: "春",
    5: "春",
    6: "夏",
    7: "夏",
    8: "夏",
    9: "秋",
    10: "秋",
    11: "秋",
    12: "冬",
}

# 实体类型 -> 主题章节（默认映射，后续可由用户调整）
THEME_BY_ENTITY_TYPE = {
    "person": "家庭",
    "org": "职业",
}

# 地点名词里出现这些词时归入「健康」主题
HEALTH_KEYWORDS = ("医院", "病", "诊所", "手术", "住院", "急诊", "体检")


def period_name(
    start_time: str | None,
    precision: str | None,
    tz_name: str = DEFAULT_TZ,
) -> str | None:
    """从事件时间推导时期章节名：'2024 年' / '2024 年冬'（按本地时区）。"""
    if not start_time:
        return None
    try:
        parsed = datetime.fromisoformat(str(start_time))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    local = parsed.astimezone(tzinfo(tz_name))
    year = local.year
    if precision in ("year", "unknown", None):
        return f"{year} 年"
    month = local.month
    season = SEASON_BY_MONTH.get(month)
    if season is None:
        return f"{year} 年"
    # 1、2 月的冬天属于上一年
    season_year = year - 1 if season == "冬" and month in (1, 2) else year
    return f"{season_year} 年{season}"


def themes_for_entities(entities: list[dict[str, Any]]) -> list[str]:
    themes: list[str] = []
    for entity in entities:
        name = str(entity.get("name") or "")
        entity_type = str(entity.get("entity_type") or "other")
        if entity_type in THEME_BY_ENTITY_TYPE:
            themes.append(THEME_BY_ENTITY_TYPE[entity_type])
        elif entity_type == "place" and any(word in name for word in HEALTH_KEYWORDS):
            themes.append("健康")
    # 去重，保持稳定顺序
    return list(dict.fromkeys(themes))


def _ensure_chapter(
    conn: sqlite3.Connection, kind: str, name: str, now: str
) -> str:
    row = conn.execute(
        "SELECT id FROM chapters WHERE kind = ? AND name = ? LIMIT 1", (kind, name)
    ).fetchone()
    if row is not None:
        conn.execute(
            "UPDATE chapters SET updated_at = ? WHERE id = ?", (now, row["id"])
        )
        return row["id"]
    chapter_id = uuid7()
    conn.execute(
        "INSERT INTO chapters (id, kind, name, time_start, time_end, summary,"
        " coverage_score, status, created_at, updated_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)",
        (chapter_id, kind, name, None, None, None, 0.0, "active", now, now),
    )
    return chapter_id


def _widen_period(
    conn: sqlite3.Connection, chapter_id: str, start_time: str | None, now: str
) -> None:
    if not start_time:
        return
    conn.execute(
        "UPDATE chapters SET"
        " time_start = CASE WHEN time_start IS NULL OR time_start > ? THEN ? ELSE time_start END,"
        " time_end   = CASE WHEN time_end   IS NULL OR time_end   < ? THEN ? ELSE time_end   END,"
        " updated_at = ?"
        " WHERE id = ?",
        (start_time, start_time, start_time, start_time, now, chapter_id),
    )


def assign(
    conn: sqlite3.Connection,
    event_id: str,
    start_time: str | None,
    precision: str | None,
    entities: list[dict[str, Any]],
    *,
    tz_name: str = DEFAULT_TZ,
    now: str | None = None,
) -> list[str]:
    """重算事件归属：先清空旧归属，再挂时期章节与主题章节。"""
    now = now or now_iso()
    conn.execute("DELETE FROM event_chapters WHERE event_id = ?", (event_id,))
    chapter_ids: list[str] = []

    period = period_name(start_time, precision, tz_name)
    if period:
        chapter_id = _ensure_chapter(conn, "period", period, now)
        conn.execute(
            "INSERT OR IGNORE INTO event_chapters (event_id, chapter_id, role)"
            " VALUES (?,?,?)",
            (event_id, chapter_id, "period"),
        )
        _widen_period(conn, chapter_id, start_time, now)
        chapter_ids.append(chapter_id)

    for theme in themes_for_entities(entities):
        chapter_id = _ensure_chapter(conn, "theme", theme, now)
        conn.execute(
            "INSERT OR IGNORE INTO event_chapters (event_id, chapter_id, role)"
            " VALUES (?,?,?)",
            (event_id, chapter_id, "theme"),
        )
        chapter_ids.append(chapter_id)

    return chapter_ids


def recompute(
    conn: sqlite3.Connection, event_id: str, tz_name: str = DEFAULT_TZ
) -> list[str]:
    """按数据库当前状态重算单个事件的章节（时间/实体/状态变化后调用）。"""
    row = conn.execute(
        "SELECT start_time, time_precision, status FROM events WHERE id = ?",
        (event_id,),
    ).fetchone()
    if row is None:
        return []
    if row["status"] in ("deleted", "merged"):
        conn.execute("DELETE FROM event_chapters WHERE event_id = ?", (event_id,))
        return []
    entities = [
        {"name": entity["name"], "entity_type": entity["entity_type"]}
        for entity in conn.execute(
            "SELECT e.name, e.entity_type FROM event_entities ee"
            " JOIN entities e ON e.id = ee.entity_id WHERE ee.event_id = ?",
            (event_id,),
        ).fetchall()
    ]
    return assign(
        conn,
        event_id,
        row["start_time"],
        row["time_precision"],
        entities,
        tz_name=tz_name,
    )


def for_events(conn: sqlite3.Connection, event_ids: list[str]) -> dict[str, list[dict]]:
    """批量取事件的章节信息；只返回未删除、未合并事件。"""
    if not event_ids:
        return {}
    placeholders = ",".join("?" for _ in event_ids)
    rows = conn.execute(
        "SELECT ec.event_id, c.id, c.kind, c.name FROM event_chapters ec"
        " JOIN chapters c ON c.id = ec.chapter_id"
        " JOIN events e ON e.id = ec.event_id"
        f" WHERE ec.event_id IN ({placeholders})"
        " AND e.status NOT IN ('deleted', 'merged')",
        event_ids,
    ).fetchall()
    result: dict[str, list[dict]] = {}
    for row in rows:
        result.setdefault(row["event_id"], []).append(
            {"id": row["id"], "kind": row["kind"], "name": row["name"]}
        )
    return result
