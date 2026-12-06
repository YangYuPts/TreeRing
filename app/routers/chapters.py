"""章节浏览：/api/v1/chapters（时期 + 主题）与章节故事。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from app.auth import require_token
from app.errors import api_error
from app.story import get_story

router = APIRouter(
    prefix="/api/v1/chapters",
    tags=["chapters"],
    dependencies=[Depends(require_token)],
)


@router.get("")
def list_chapters(
    request: Request, kind: str | None = Query(default=None, pattern="^(period|theme)$")
) -> dict:
    db = request.app.state.db
    sql = (
        "SELECT c.*,"
        " (SELECT COUNT(*) FROM event_chapters ec"
        "   JOIN events e ON e.id = ec.event_id"
        "   WHERE ec.chapter_id = c.id"
        "     AND e.status NOT IN ('deleted', 'merged')) AS event_count,"
        " (SELECT e.title FROM event_chapters ec"
        "   JOIN events e ON e.id = ec.event_id"
        "   WHERE ec.chapter_id = c.id"
        "     AND e.status NOT IN ('deleted', 'merged')"
        "   ORDER BY e.start_time DESC NULLS LAST LIMIT 1) AS preview"
        " FROM chapters c"
    )
    params: list = []
    if kind:
        sql += " WHERE c.kind = ?"
        params.append(kind)
    sql += " ORDER BY c.kind, c.time_start DESC"
    with db.read() as conn:
        rows = conn.execute(sql, params).fetchall()
    return {
        "chapters": [
            {
                "id": row["id"],
                "kind": row["kind"],
                "name": row["name"],
                "time_start": row["time_start"],
                "time_end": row["time_end"],
                "summary": row["summary"],
                "preview": row["preview"],
                "coverage_score": row["coverage_score"],
                "event_count": row["event_count"],
            }
            for row in rows
        ]
    }


@router.get("/{chapter_id}/story")
async def chapter_story(
    chapter_id: str, request: Request, refresh: bool = Query(default=False)
) -> dict:
    """章节故事（叙事缓存）。refresh=true 时无视缓存重写。"""
    return await get_story(
        request.app.state.db,
        request.app.state.bundle,
        chapter_id,
        refresh=refresh,
    )


@router.get("/{chapter_id}")
def get_chapter(chapter_id: str, request: Request) -> dict:
    db = request.app.state.db
    with db.read() as conn:
        row = conn.execute(
            "SELECT * FROM chapters WHERE id = ?", (chapter_id,)
        ).fetchone()
        if row is None:
            raise api_error(404, "not_found", "章节不存在")
        events = conn.execute(
            "SELECT e.id, e.title, e.description, e.start_time, e.time_precision,"
            " e.status FROM events e JOIN event_chapters ec ON ec.event_id = e.id"
            " WHERE ec.chapter_id = ? AND e.status NOT IN ('deleted', 'merged')"
            " ORDER BY e.start_time ASC",
            (chapter_id,),
        ).fetchall()
    return {
        "id": row["id"],
        "kind": row["kind"],
        "name": row["name"],
        "time_start": row["time_start"],
        "time_end": row["time_end"],
        "summary": row["summary"],
        "coverage_score": row["coverage_score"],
        "events": [
            {
                "event_id": event["id"],
                "title": event["title"],
                "summary": event["description"],
                "start_time": event["start_time"],
                "time_precision": event["time_precision"],
                "status": event["status"],
            }
            for event in events
        ],
    }
