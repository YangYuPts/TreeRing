"""时间线接口：cursor 分页（P2：时间线是数据层原生结构）。"""

from __future__ import annotations

import base64
import json
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request

from app import chapters
from app.auth import require_token
from app.errors import api_error
from app.timeutil import to_utc_iso

router = APIRouter(
    prefix="/api/v1/timeline",
    tags=["timeline"],
    dependencies=[Depends(require_token)],
)

_ITEM_SQL = (
    "SELECT e.id AS event_id, e.title, e.start_time, e.time_precision,"
    " e.description, e.status,"
    " (SELECT group_concat(et.name, ',') FROM event_entities ee"
    "   JOIN entities et ON et.id = ee.entity_id"
    "   WHERE ee.event_id = e.id) AS entity_names"
    " FROM events e"
    " WHERE e.status NOT IN ('deleted', 'merged') AND e.start_time IS NOT NULL"
)


def _encode_cursor(start_time: str, event_id: str) -> str:
    raw = json.dumps({"t": start_time, "id": event_id}, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")


def _decode_cursor(cursor: str) -> tuple[str, str]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii"))
        data = json.loads(raw)
        return str(data["t"]), str(data["id"])
    except (ValueError, KeyError, TypeError) as exc:
        raise api_error(400, "invalid_cursor", "cursor 无效") from exc


def _filters(
    year: int | None, chapter_id: str | None, entity_id: str | None
) -> tuple[list[str], list]:
    """筛选条件：年份（UTC 边界）、章节归属、实体关联。"""

    clauses: list[str] = []
    params: list = []
    if year is not None:
        clauses.append("e.start_time >= ? AND e.start_time < ?")
        params.extend(
            [
                f"{year:04d}-01-01T00:00:00+00:00",
                f"{year + 1:04d}-01-01T00:00:00+00:00",
            ]
        )
    if chapter_id:
        clauses.append(
            "e.id IN (SELECT event_id FROM event_chapters WHERE chapter_id = ?)"
        )
        params.append(chapter_id)
    if entity_id:
        clauses.append(
            "e.id IN (SELECT event_id FROM event_entities WHERE entity_id = ?)"
        )
        params.append(entity_id)
    return clauses, params


def _item(row, chapter_map: dict[str, list[dict]]) -> dict:
    names = row["entity_names"]
    description = row["description"] or ""
    return {
        "event_id": row["event_id"],
        "title": row["title"],
        "start_time": row["start_time"],
        "time_precision": row["time_precision"],
        "summary": description[:80],
        "entity_names": names.split(",") if names else [],
        "chapters": chapter_map.get(row["event_id"], []),
    }


@router.get("")
def timeline(
    request: Request,
    order: Annotated[Literal["desc", "asc"], Query()] = "desc",
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    year: Annotated[int | None, Query(ge=1900, le=2200)] = None,
    chapter_id: str | None = None,
    entity_id: str | None = None,
) -> dict:
    db = request.app.state.db
    clauses, filter_params = _filters(year, chapter_id, entity_id)
    sql = _ITEM_SQL
    params: list = list(filter_params)
    if clauses:
        sql += " AND " + " AND ".join(clauses)
    if cursor:
        start_time, event_id = _decode_cursor(cursor)
        operator = "<" if order == "desc" else ">"
        sql += f" AND (e.start_time, e.id) {operator} (?, ?)"
        params.extend([start_time, event_id])
    direction = "DESC" if order == "desc" else "ASC"
    sql += f" ORDER BY e.start_time {direction}, e.id {direction} LIMIT ?"
    params.append(limit + 1)

    rows = db.conn.execute(sql, params).fetchall()
    has_more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = (
        _encode_cursor(rows[-1]["start_time"], rows[-1]["event_id"])
        if has_more and rows
        else None
    )
    chapter_map = chapters.for_events(
        db.conn, [row["event_id"] for row in rows]
    )
    overview_sql = (
        "SELECT COUNT(*) AS total, MIN(e.start_time) AS oldest,"
        " MAX(e.start_time) AS newest, MAX(e.updated_at) AS updated"
        " FROM events e WHERE e.status NOT IN ('deleted', 'merged')"
    )
    if clauses:
        overview_sql += " AND " + " AND ".join(clauses)
    overview = db.conn.execute(overview_sql, filter_params).fetchone()
    return {
        "items": [_item(row, chapter_map) for row in rows],
        "next_cursor": next_cursor,
        "total": overview["total"],
        "range": {"oldest": overview["oldest"], "newest": overview["newest"]},
        "updated_at": overview["updated"],
        "filters": {
            "year": year,
            "chapter_id": chapter_id,
            "entity_id": entity_id,
        },
    }


@router.get("/range")
def timeline_range(
    request: Request,
    start: Annotated[str, Query(alias="from")],
    end: Annotated[str, Query(alias="to")],
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> dict:
    db = request.app.state.db
    try:
        start_iso, end_iso = to_utc_iso(start), to_utc_iso(end)
    except ValueError as exc:
        raise api_error(400, "invalid_time", "时间必须是带时区的 ISO 8601") from exc
    if start_iso > end_iso:
        raise api_error(400, "invalid_range", "from 不能晚于 to")

    rows = db.conn.execute(
        _ITEM_SQL + " AND e.start_time >= ? AND e.start_time <= ?"
        " ORDER BY e.start_time ASC, e.id ASC LIMIT ?",
        (start_iso, end_iso, limit),
    ).fetchall()
    chapter_map = chapters.for_events(
        db.conn, [row["event_id"] for row in rows]
    )
    return {"items": [_item(row, chapter_map) for row in rows]}
