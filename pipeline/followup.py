"""记录后追问引擎（PROJECT.md §7）。

事件抽取完成后：
1. 规则标记信息缺口（时间/地点/原因/实体/篇幅）；
2. AI 决定是否追问、问什么、什么时候停；
3. 一次只问一个，回答进入 entries 并走同一条抽取管道。
"""

from __future__ import annotations

import json
import logging
import sqlite3
from typing import Any

log = logging.getLogger(__name__)

MAX_QUESTIONS = 3
SHORT_ANSWER = 6
DECLINE_WORDS = ("算了", "不想聊", "不想说", "以后再说", "别问了", "不说了", "没意思")

JSON_ONLY = "只输出 JSON，不要解释、不要 Markdown 代码块。"


def loads(raw: str) -> dict | None:
    """尽力解析模型输出中的 JSON 对象。"""
    text = (raw or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:]
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        value = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def should_stop(answer: str) -> str | None:
    """用户明确表示不想继续时直接停止。"""
    text = (answer or "").strip()
    if any(word in text for word in DECLINE_WORDS):
        return "user_declined"
    return None


def load_events(conn: sqlite3.Connection, entry_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT e.* FROM events e JOIN event_entries ee ON ee.event_id = e.id"
        " WHERE ee.entry_id = ? AND e.status NOT IN ('deleted', 'merged')"
        " ORDER BY e.start_time",
        (entry_id,),
    ).fetchall()
    events: list[dict] = []
    for row in rows:
        events.append(
            {
                "id": row["id"],
                "title": row["title"],
                "description": row["description"],
                "start_time": row["start_time"],
                "time_precision": row["time_precision"],
                "time_raw": row["time_raw"],
                "location": row["location"],
                "entities": _entity_names(conn, row["id"]),
            }
        )
    return events


def recent_events(
    conn: sqlite3.Connection, exclude_ids: set[str], limit: int = 10
) -> list[dict]:
    rows = conn.execute(
        "SELECT id, title, start_time, time_precision FROM events"
        " WHERE status NOT IN ('deleted', 'merged') ORDER BY created_at DESC LIMIT ?",
        (limit + len(exclude_ids),),
    ).fetchall()
    result = []
    for row in rows:
        if row["id"] in exclude_ids:
            continue
        result.append(
            {
                "id": row["id"],
                "title": row["title"],
                "start_time": row["start_time"],
                "time_precision": row["time_precision"],
                "entities": _entity_names(conn, row["id"]),
            }
        )
        if len(result) >= limit:
            break
    return result


def _entity_names(conn: sqlite3.Connection, event_id: str) -> list[str]:
    rows = conn.execute(
        "SELECT en.name FROM event_entities ee JOIN entities en ON en.id = ee.entity_id"
        " WHERE ee.event_id = ?",
        (event_id,),
    ).fetchall()
    return [row["name"] for row in rows]


def gaps(events: list[dict]) -> list[str]:
    """规则层：标记明显的信息缺口，作为 AI 决策的提示。"""
    found: list[str] = []
    if not events:
        return ["no_events"]
    text = " ".join(str(event.get("title") or "") for event in events)
    if any(
        not event.get("start_time")
        or event.get("time_precision") in (None, "unknown", "year", "month")
        for event in events
    ):
        found.append("time_imprecise")
    if any(
        not event.get("location") and any(
            word in str(event.get("title") or "") + str(event.get("description") or "")
            for word in ("医院", "住院", "旅行", "搬家", "学校", "公司")
        )
        for event in events
    ):
        found.append("place_missing")
    if len(text) < 40:
        found.append("too_short")
    if not any(event.get("entities") for event in events):
        found.append("no_entities")
    return found


def _events_payload(events: list[dict]) -> str:
    return json.dumps(
        [
            {
                "title": event.get("title"),
                "description": event.get("description"),
                "start_time": event.get("start_time"),
                "time_precision": event.get("time_precision"),
                "time_raw": event.get("time_raw"),
                "location": event.get("location"),
                "entities": event.get("entities"),
            }
            for event in events
        ],
        ensure_ascii=False,
    )


async def assess(
    provider: Any,
    entry_text: str,
    events: list[dict],
    recent: list[dict],
) -> dict:
    """AI 决策：是否追问、问什么。调用失败时安全地返回不追问。"""
    flags = gaps(events)
    prompt = (
        "你是「人生记录」的追问助手。用户刚记录了一条经历，系统抽取出以下事件：\n"
        f"{_events_payload(events)}\n\n"
        f"最近的相关记录：\n{_events_payload(recent)}\n\n"
        f"规则标记：{', '.join(flags) or '无'}\n"
        "规则：\n"
        "- 信息已经足够（时间、地点、原因、人物都清楚）时不要追问。\n"
        "- 最多问 3 个问题，按重要性排序；问题必须具体、能引用本条内容，一次只问一个。\n"
        "- 不要问「能多说点吗」这类空问题，不要编造事实。\n"
        "- 如果用户明显已经不想继续，或信息已足够，continue 设为 false。\n"
        '输出 JSON：{"continue": bool, "reason": str, '
        '"questions": [{"text": str, "target": "time|place|cause|person|impact|feeling"}], '
        f'"closing": str|null}}。{JSON_ONLY}"'
    )
    raw = await provider.complete(
        [
            {"role": "system", "content": "你只输出 JSON。"},
            {"role": "user", "content": prompt},
        ],
        step="followup",
    )
    data = loads(raw)
    if data is None:
        log.info("追问决策解析失败，跳过")
        return {"continue": False, "reason": "parse_error", "questions": [], "closing": None}
    questions = []
    for item in data.get("questions") or []:
        if isinstance(item, dict) and str(item.get("text") or "").strip():
            questions.append(
                {
                    "text": str(item["text"]).strip()[:200],
                    "target": str(item.get("target") or "detail")[:20],
                }
            )
        elif isinstance(item, str) and item.strip():
            questions.append({"text": item.strip()[:200], "target": "detail"})
    return {
        "continue": bool(data.get("continue")),
        "reason": str(data.get("reason") or "")[:300],
        "questions": questions[:MAX_QUESTIONS],
        "closing": data.get("closing") or None,
    }


async def next_question(provider: Any, asked: list[dict], answer: str) -> dict:
    """根据用户最新回答决定下一个问题或收尾。"""
    prompt = (
        "你在继续一段关于人生经历的追问。\n"
        f"已经问过：{json.dumps(asked, ensure_ascii=False)}\n"
        f"用户最新回答：{answer}\n\n"
        "判断：用户是否还想继续聊？回答是否已经足够？\n"
        "- 用户明显拒绝、转移话题或连续敷衍时，continue=false，并给一句收尾。\n"
        "- 需要继续时，只问一个问题，要具体、能接住上面的回答。\n"
        '输出 JSON：{"continue": bool, "question": {"text": str, "target": str}|null, '
        f'"closing": str|null}}。{JSON_ONLY}'
    )
    raw = await provider.complete(
        [
            {"role": "system", "content": "你只输出 JSON。"},
            {"role": "user", "content": prompt},
        ],
        step="followup_next",
    )
    data = loads(raw) or {}
    question = data.get("question")
    if not isinstance(question, dict) or not str(question.get("text") or "").strip():
        question = None
    return {
        "continue": bool(data.get("continue")) and question is not None,
        "question": (
            {
                "text": str(question["text"]).strip()[:200],
                "target": str(question.get("target") or "detail")[:20],
            }
            if question
            else None
        ),
        "closing": data.get("closing") or None,
    }
