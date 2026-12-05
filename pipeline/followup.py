"""记录后追问引擎（PROJECT.md §7）。

事件抽取完成后：
1. 规则层找出信息缺口（时间/地点/人物/原因/结果，只做检测，不排优先级）；
2. AI 自己判断先问哪个缺口，只问**一个**，问题必须引用用户原话、指向缺口；
3. 回答进入 entries 走同一条抽取管道，回答后由下一轮决策接着问或收尾。

原则：一次一问、每问都基于最新回答；缺口清单只是事实提示，
由模型结合上下文自己决定优先级，不设固定顺序。
不拿其他记录当提问素材（避免「AI 扯到别处」）。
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
TARGETS = {"time", "place", "person", "cause", "impact"}
JSON_ONLY = "只输出 JSON，不要解释、不要 Markdown 代码块。"

# 缺口 → 给模型的说明（只描述含义，不暗示先后）
GAP_HINTS = {
    "time": "时间：具体是哪一年、哪个季节或哪一天",
    "place": "地点：具体是哪里（哪家医院、哪座城市、哪个地方）",
    "person": "人物：当时有谁在场、和你是什么关系",
    "cause": "原因：为什么会发生这件事",
    "impact": "结果或感受：这件事后来怎样、对你有什么影响",
}
CAUSE_WORDS = ("住院", "生病", "去世", "结婚", "离婚", "辞职", "吵架")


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


def _event_view(conn: sqlite3.Connection, row) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "description": row["description"],
        "start_time": row["start_time"],
        "time_precision": row["time_precision"],
        "time_raw": row["time_raw"],
        "location": row["location"],
        "entities": _entity_names(conn, row["id"]),
    }


def load_events(conn: sqlite3.Connection, entry_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT e.* FROM events e JOIN event_entries ee ON ee.event_id = e.id"
        " WHERE ee.entry_id = ? AND e.status NOT IN ('deleted', 'merged')"
        " ORDER BY e.start_time",
        (entry_id,),
    ).fetchall()
    return [_event_view(conn, row) for row in rows]


def load_events_by_ids(
    conn: sqlite3.Connection, event_ids: list[str]
) -> list[dict]:
    if not event_ids:
        return []
    placeholders = ",".join("?" for _ in event_ids)
    rows = conn.execute(
        f"SELECT * FROM events WHERE id IN ({placeholders})"
        " AND status NOT IN ('deleted', 'merged') ORDER BY start_time",
        event_ids,
    ).fetchall()
    return [_event_view(conn, row) for row in rows]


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


def missing_fields(events: list[dict]) -> list[dict]:
    """规则层：列出每条事件缺什么（仅检测事实缺口，不排序）。"""
    items: list[dict] = []
    for event in events:
        text = f"{event.get('title') or ''} {event.get('description') or ''}"
        missing: list[str] = []
        if event.get("time_precision") in (None, "unknown", "year", "month"):
            missing.append("time")
        if not event.get("location"):
            missing.append("place")
        if not event.get("entities"):
            missing.append("person")
        if any(word in text for word in CAUSE_WORDS) and "cause" not in missing:
            missing.append("cause")
        if missing:
            items.append({"title": event.get("title"), "missing": missing})
    return items


def _missing_text(events: list[dict]) -> str:
    items = missing_fields(events)
    if not items:
        return "没有明显缺口，信息比较完整。"
    lines = []
    for item in items:
        labels = [GAP_HINTS[field].split("：")[0] for field in item["missing"]]
        lines.append(f"- 《{str(item['title'])[:24]}》：缺 {'、'.join(labels)}")
    return "\n".join(lines)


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


def _clean_question(item: Any) -> dict | None:
    if isinstance(item, dict):
        text = str(item.get("text") or "").strip()
        target = str(item.get("target") or "detail")[:20]
    elif isinstance(item, str):
        text, target = item.strip(), "detail"
    else:
        return None
    if not text:
        return None
    if target not in TARGETS:
        target = "detail"
    return {"text": text[:200], "target": target}


async def assess(
    provider: Any,
    entry_text: str,
    events: list[dict],
    recent: list[dict],  # 保留参数以兼容调用方；绝不作为提问素材
) -> dict:
    """AI 决策：是否追问、问哪一个（一次只问一个）。失败时安全地不追问。"""
    prompt = (
        "你是「人生记录」的追问助手。用户刚写下一条经历：\n"
        f"{entry_text[:500]}\n\n"
        "系统从中抽取出的事件：\n"
        f"{_events_payload(events)}\n\n"
        "这条经历还缺的信息（只是事实清单，不代表重要性，先后由你判断）：\n"
        f"{_missing_text(events)}\n\n"
        "规则：\n"
        "1. 一次只问一个问题。你自己判断哪个缺口最值得先问——考虑用户刚说的话、"
        "哪一项对还原这段经历最关键、哪一项用户最容易回答；不要机械按固定顺序。\n"
        "2. 问题必须具体，并尽量引用用户原话里的片段。例如：\n"
        "   - 时间：「'去年冬天'大概能具体到哪个月吗？」\n"
        "   - 地点：「是哪家医院？在哪个城市？」\n"
        "   - 人物：「当时医院里是谁在陪你？」\n"
        "   - 原因：「当时是因为什么住院的？」\n"
        "3. 事件里已经能读出的信息不要再问。\n"
        "4. 不要问「能多说点吗」「这件事对你有什么意义」这类空泛问题，"
        "不要提及其他记录，不要编造事实。\n"
        "5. 如果时间、地点、人物、原因都已经清楚，continue 设为 false。\n"
        '输出 JSON：{"continue": bool, "reason": str, '
        '"question": {"text": str, "target": "time|place|person|cause|impact"}|null, '
        f'"closing": str|null}}。{JSON_ONLY}'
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
        return {
            "continue": False,
            "reason": "parse_error",
            "questions": [],
            "question": None,
            "closing": None,
        }

    question = _clean_question(data.get("question"))
    if question is None:
        raw_questions = data.get("questions") or []
        for item in raw_questions:
            question = _clean_question(item)
            if question is not None:
                break

    # 有缺口时提问；没有任何缺口或模型说停，就不打扰
    if question is None or not data.get("continue"):
        return {
            "continue": False,
            "reason": str(data.get("reason") or "")[:300],
            "questions": [],
            "question": None,
            "closing": data.get("closing") or None,
        }
    return {
        "continue": True,
        "reason": str(data.get("reason") or "")[:300],
        "questions": [question],
        "question": question,
        "closing": data.get("closing") or None,
    }


async def next_question(
    provider: Any,
    events: list[dict],
    asked: list[dict],
    answers: list[str],
    answer: str,
) -> dict:
    """基于最新回答，决定下一个具体问题或收尾。"""
    transcript = "\n".join(
        f"问：{item.get('text')}\n答：{answers[index] if index < len(answers) else '（未答）'}"
        for index, item in enumerate(asked)
    )
    prompt = (
        "你在继续一段关于人生经历的追问，目标是补全下面这条经历。\n"
        "经历与已有事件：\n"
        f"{_events_payload(events)}\n\n"
        "仍然缺的信息（只是事实清单，不代表重要性）：\n"
        f"{_missing_text(events)}\n\n"
        f"之前的问答：\n{transcript or '（还没有）'}\n\n"
        f"用户最新回答：{answer}\n\n"
        "规则：\n"
        "1. 先判断这次回答补上了什么；如果还有别的缺口，你自己选最值得问的下一个"
        "（考虑回答内容、语气和哪一项最能还原经历），不要机械按固定顺序；"
        "问题要具体，能接住回答。\n"
        "2. 不要重复问过的问题，不要问已经能从回答里读出的信息。\n"
        "3. 用户敷衍、明确拒绝或表示不想继续，continue 设为 false，并给一句温和的收尾。\n"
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
    question = _clean_question(data.get("question"))
    return {
        "continue": bool(data.get("continue")) and question is not None,
        "question": question,
        "closing": data.get("closing") or None,
    }
