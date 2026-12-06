"""故事视图：把章节里的事件合成一段叙事。

story_views 只是缓存（P7）：事件改过、章节换过，指纹就变，下次访问自动重写。
"""

from __future__ import annotations

import hashlib
import json
import logging

from app.errors import api_error
from app.ids import uuid7
from app.timeutil import now_iso

log = logging.getLogger(__name__)

STORY_PROMPT = """你是传记编辑，负责把一段时间线里的事件写成一章故事。

要求：
1. 只使用给定事件里的事实，不编造、不添加没有出现过的年份、地点或人物。
2. 按时间顺序叙述，句子之间自然衔接；同一时期的事件可以合并成一段。
3. 可以调整语序、补连接词、改标点，但事实、时间、地点、人物必须保持原样。
4. 3 到 6 段，第三人称平实叙述，不要「首先/然后/最后」式罗列，不要评价好坏。
5. 不要输出事件以外的内容，也不要把事件当成清单逐条复述。

严格返回 JSON：{"title": "章节标题（不超过 12 字）", "narrative": "叙事正文"}
"""


def chapter_events(conn, chapter_id: str) -> list:
    """章节里可见的事件，按时间正序（未知时间排最后）。"""
    return conn.execute(
        "SELECT e.id, e.title, e.description, e.start_time, e.time_precision,"
        " e.status, e.updated_at FROM events e"
        " JOIN event_chapters ec ON ec.event_id = e.id"
        " WHERE ec.chapter_id = ? AND e.status NOT IN ('deleted', 'merged')"
        " ORDER BY e.start_time IS NULL, e.start_time ASC",
        (chapter_id,),
    ).fetchall()


def _timeline_text(events: list) -> str:
    lines = []
    for event in events:
        when = event["start_time"] or "时间不详"
        detail = event["description"] or event["title"]
        lines.append(f"- {when}｜{event['title']}：{detail}")
    return "\n".join(lines)


def fingerprint(conn, chapter_id: str, events: list) -> str:
    """章节元数据（名称/类型/更新时间）+ 事件版本共同决定缓存是否有效。"""
    chapter = conn.execute(
        "SELECT name, kind, COALESCE(updated_at, '') AS updated_at"
        " FROM chapters WHERE id = ?",
        (chapter_id,),
    ).fetchone()
    digest = hashlib.sha256()
    if chapter is not None:
        digest.update(
            f"{chapter_id}|{chapter['name']}|{chapter['kind']}|{chapter['updated_at']}".encode()
        )
    for event in events:
        digest.update(
            f"|{event['id']}@{event['updated_at']}@{event['title']}".encode()
        )
    return digest.hexdigest()


def _fallback(chapter_name: str, events: list) -> dict:
    """模型不可用时的兜底：按时间把标题连起来，至少能读。"""
    parts = []
    for event in events:
        when = (event["start_time"] or "")[:10]
        parts.append(f"{when}，{event['title']}" if when else event["title"])
    return {"title": chapter_name, "narrative": "。".join(parts) + "。"}


async def build_story(provider, chapter_name: str, events: list) -> dict:
    messages = [
        {"role": "system", "content": STORY_PROMPT},
        {
            "role": "user",
            "content": f"章节：{chapter_name}\n\n事件：\n{_timeline_text(events)}",
        },
    ]
    raw = await provider.complete(messages, step="story")
    try:
        data = json.loads(raw)
    except ValueError:
        return {"title": chapter_name, "narrative": raw.strip()}
    title = str(data.get("title") or chapter_name).strip()[:40] or chapter_name
    narrative = str(data.get("narrative") or "").strip()
    if not narrative:
        raise ValueError("AI 返回的叙事为空")
    return {"title": title, "narrative": narrative}


def _event_view(event) -> dict:
    return {
        "event_id": event["id"],
        "title": event["title"],
        "summary": event["description"],
        "start_time": event["start_time"],
        "time_precision": event["time_precision"],
        "status": event["status"],
    }


def _story_view(row) -> dict:
    return {
        "id": row["id"],
        "chapter_id": row["chapter_id"],
        "event_ids": json.loads(row["event_ids"] or "[]"),
        "title": row["title"],
        "narrative": row["narrative"],
        "created_at": row["created_at"],
    }


async def get_story(
    db, bundle, chapter_id: str, refresh: bool = False
) -> dict:
    with db.read() as conn:
        chapter = conn.execute(
            "SELECT * FROM chapters WHERE id = ?", (chapter_id,)
        ).fetchone()
        if chapter is None:
            raise api_error(404, "not_found", "章节不存在")
        events = chapter_events(conn, chapter_id)
        events_view = [_event_view(event) for event in events]
        digest = fingerprint(conn, chapter_id, events)
        cached = None
        if not refresh:
            cached = conn.execute(
                "SELECT * FROM story_views WHERE fingerprint = ?", (digest,)
            ).fetchone()

    if cached is not None:
        return {
            "chapter": _chapter_view(chapter, len(events)),
            "story": _story_view(cached),
            "events": events_view,
            "cached": True,
        }

    if events:
        try:
            story = await build_story(bundle, chapter["name"], events)
        except Exception:  # noqa: BLE001 - 叙事失败不能影响浏览
            log.warning("章节叙事生成失败 chapter=%s", chapter_id)
            story = _fallback(chapter["name"], events)
    else:
        story = {"title": chapter["name"], "narrative": "这一章还没有事件，记几条再来。"}

    view_id = uuid7()
    created_at = now_iso()
    with db.write(immediate=True) as conn:
        conn.execute("DELETE FROM story_views WHERE fingerprint = ?", (digest,))
        conn.execute(
            "INSERT INTO story_views"
            " (id, chapter_id, event_ids, title, narrative, fingerprint, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                view_id,
                chapter_id,
                json.dumps([event["id"] for event in events], ensure_ascii=False),
                story["title"],
                story["narrative"],
                digest,
                created_at,
            ),
        )
    return {
        "chapter": _chapter_view(chapter, len(events)),
        "story": {
            "id": view_id,
            "chapter_id": chapter_id,
            "event_ids": [event["id"] for event in events],
            "title": story["title"],
            "narrative": story["narrative"],
            "created_at": created_at,
        },
        "events": events_view,
        "cached": False,
    }


def _chapter_view(row, event_count: int) -> dict:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "name": row["name"],
        "time_start": row["time_start"],
        "time_end": row["time_end"],
        "event_count": event_count,
    }
