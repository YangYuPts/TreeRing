"""话题：候选来源 + AI 归纳主题 + 聚合浏览 + 主动选择（PROJECT.md §7）。

话题只做「把事件聚在一起看 / 给主动提问挑方向」，不改写事件本身。
候选来源（阶段二）：
- 未完成的线索：事件信息缺口、还没聊完的追问会话；
- AI 归纳主题：从最近事件里归纳、存为建议，用户加入才成为话题；
- 时间空白：已有记录年份之间/之后的空白年份；
- 数据里的结构：实体、章节主题、关键词（保留原 MVP 规则）；
- 冷启动：一条记录都没有时，给一个宽泛的开口。
用户忽略过的建议不会再出现（topic_suggestions.status = 'dismissed'）。
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from app.ids import uuid7
from app.timeutil import now_iso
from pipeline import followup

log = logging.getLogger(__name__)

# 规则关键词：出现即算一个候选。刻意保持短小，避免把常用词都变成话题。
LIFE_KEYWORDS = (
    "童年",
    "小学",
    "中学",
    "高中",
    "大学",
    "毕业",
    "军训",
    "考试",
    "工作",
    "求职",
    "跳槽",
    "创业",
    "恋爱",
    "失恋",
    "结婚",
    "孩子",
    "父母",
    "生病",
    "住院",
    "去世",
    "搬家",
    "旅行",
    "买房",
    "宠物",
    "朋友",
)

EVENT_FILTER = "e.status NOT IN ('deleted', 'merged')"

# 建议排序（越小越靠前）
SOURCE_PRIORITY = {
    "open_thread": 0,
    "ai_theme": 1,
    "time_gap": 2,
    "entity": 3,
    "chapter": 4,
    "keyword": 5,
    "cold_start": 6,
}

# 冷启动种子：只给很宽泛的开口，不做固定问卷。
COLD_START_SEEDS = (
    {
        "name": "最近的生活",
        "reason": "还没有记录，可以先聊聊最近发生过什么",
        "source": "cold_start",
        "event_ids": [],
    },
    {
        "name": "家人和朋友",
        "reason": "聊聊最近一次和家人或朋友相处的事",
        "source": "cold_start",
        "event_ids": [],
    },
    {
        "name": "一个难忘的瞬间",
        "reason": "想起哪件事，就从哪件事说起",
        "source": "cold_start",
        "event_ids": [],
    },
)


def entity_candidates(conn) -> list[dict]:
    rows = conn.execute(
        "SELECT en.name, en.entity_type, COUNT(DISTINCT ee.event_id) AS n"
        " FROM entities en JOIN event_entities ee ON ee.entity_id = en.id"
        " JOIN events e ON e.id = ee.event_id"
        f" WHERE {EVENT_FILTER}"
        " GROUP BY en.id ORDER BY n DESC, en.name LIMIT 40"
    ).fetchall()
    return [
        {
            "name": row["name"],
            "reason": f"实体（{row['entity_type']}）",
            "event_count": row["n"],
            "source": "entity",
            "kind": "entity",
            "event_ids": [],
        }
        for row in rows
        if row["entity_type"] in {"person", "place", "org", "object"}
    ]


def chapter_candidates(conn) -> list[dict]:
    rows = conn.execute(
        "SELECT c.name, COUNT(DISTINCT ec.event_id) AS n FROM chapters c"
        " JOIN event_chapters ec ON ec.chapter_id = c.id"
        " JOIN events e ON e.id = ec.event_id"
        f" WHERE c.kind = 'theme' AND {EVENT_FILTER}"
        " GROUP BY c.id ORDER BY n DESC LIMIT 20"
    ).fetchall()
    return [
        {
            "name": row["name"],
            "reason": "章节主题",
            "event_count": row["n"],
            "source": "chapter",
            "kind": "chapter",
            "event_ids": [],
        }
        for row in rows
    ]


def keyword_candidates(conn) -> list[dict]:
    result = []
    for word in LIFE_KEYWORDS:
        rows = conn.execute(
            "SELECT COUNT(*) AS n FROM events e"
            f" WHERE {EVENT_FILTER} AND (e.title LIKE ? OR e.description LIKE ?)",
            (f"%{word}%", f"%{word}%"),
        ).fetchone()
        if rows is not None and rows["n"]:
            result.append(
                {
                    "name": word,
                    "reason": "关键词",
                    "event_count": rows["n"],
                    "source": "keyword",
                    "kind": "keyword",
                    "event_ids": [],
                }
            )
    return result


def _event_title(event: dict) -> str:
    return str(event.get("title") or "").strip() or "一段经历"


def open_thread_candidates(conn, limit: int = 10) -> list[dict]:
    """未完成的线索：事件还有缺口，或追问会话还没聊完。"""
    rows = conn.execute(
        "SELECT e.id FROM events e WHERE " + EVENT_FILTER
        + " ORDER BY COALESCE(e.created_at, e.start_time) DESC LIMIT ?",
        (max(limit * 2, 10),),
    ).fetchall()
    event_ids = [row["id"] for row in rows]
    events = followup.load_events_by_ids(conn, event_ids)
    open_event_ids: set[str] = set()
    for row in conn.execute(
        "SELECT event_ids FROM followup_sessions WHERE status = 'open'"
    ).fetchall():
        try:
            open_event_ids.update(json.loads(row["event_ids"] or "[]"))
        except (TypeError, ValueError):
            continue

    result: list[dict] = []
    for event in events:
        gaps: list[str] = []
        items = followup.missing_fields([event])
        if items:
            gaps = list(items[0].get("missing") or [])
        has_open = event["id"] in open_event_ids
        if not gaps and not has_open:
            continue
        title = _event_title(event)
        labels = [
            followup.GAP_HINTS[field].split("：")[0]
            for field in gaps
            if field in followup.GAP_HINTS
        ]
        if has_open:
            reason = "上次还没聊完，可以接着说说"
        else:
            reason = f"还缺{'、'.join(labels)}，可以接着聊"
        result.append(
            {
                "name": title[:20],
                "reason": reason,
                "event_count": 1,
                "source": "open_thread",
                "kind": "open_thread",
                "event_ids": [event["id"]],
                "event_title": title,
                "gaps": gaps,
            }
        )
        if len(result) >= limit:
            break
    return result


def time_gap_candidates(conn, limit: int = 5) -> list[dict]:
    """已有记录年份之间（以及到今年为止）还没有记录的年份。"""
    rows = conn.execute(
        "SELECT substr(e.start_time, 1, 4) AS y, COUNT(*) AS n FROM events e"
        f" WHERE {EVENT_FILTER} AND e.start_time IS NOT NULL"
        " AND substr(e.start_time, 1, 4) GLOB '[0-9][0-9][0-9][0-9]'"
        " GROUP BY y ORDER BY y"
    ).fetchall()
    years = {}
    for row in rows:
        try:
            years[int(row["y"])] = int(row["n"])
        except (TypeError, ValueError):
            continue
    if not years:
        return []
    current = datetime.now(UTC).year
    first = min(years)
    last = max(max(years), current)
    gaps = [year for year in range(first, last + 1) if not years.get(year)]
    gaps = sorted(gaps, reverse=True)[:limit]
    return [
        {
            "name": f"{year} 年",
            "reason": "这一年还没有记录，那阵子在忙些什么？",
            "event_count": 0,
            "source": "time_gap",
            "kind": "time_gap",
            "event_ids": [],
            "year": year,
        }
        for year in gaps
    ]


def ai_theme_candidates(conn, limit: int = 10) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM topic_suggestions WHERE kind = 'ai_theme'"
        " AND status = 'pending' ORDER BY created_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    result = []
    for row in rows:
        try:
            event_ids = json.loads(row["event_ids"] or "[]")
        except (TypeError, ValueError):
            event_ids = []
        result.append(
            {
                "id": row["id"],
                "name": row["name"],
                "reason": row["reason"] or "从你最近的事件里归纳出的话题",
                "event_count": len(event_ids),
                "source": "ai_theme",
                "kind": "ai_theme",
                "event_ids": event_ids,
            }
        )
    return result


def _event_payload(events: list[dict]) -> str:
    return json.dumps(
        [
            {
                "id": event.get("id"),
                "title": event.get("title"),
                "description": event.get("description"),
                "start_time": event.get("start_time"),
                "time_precision": event.get("time_precision"),
                "time_raw": event.get("time_raw"),
            }
            for event in events
        ],
        ensure_ascii=False,
    )


THEME_PROMPT = (
    "你在帮一个人整理他的人生时间线。下面是他最近记录的事件：\n{payload}\n\n"
    "请从这些事件里归纳 3–5 个值得继续聊下去的话题：可以是反复出现的人、地点、"
    "关系、人生阶段，也可以是提到过但还没展开的事。\n"
    "要求：\n"
    "1. 名字简短口语（不超过 12 个字），像朋友会提起的事，不要用「人生意义」这类大词；\n"
    "2. 每个话题给一句推荐理由，说明为什么值得从这个话题聊起；\n"
    "3. 相关事件 id 只能用上面给出的 id；\n"
    "4. 只基于这些记录，不编造；话题之间不重复；没有合适的话题就返回空数组。\n"
    '输出 JSON：{{"themes": [{{"name": str, "reason": str, "event_ids": [str]}}]}}。'
    "只输出 JSON，不要解释、不要 Markdown 代码块。"
)


async def generate_theme_candidates(
    provider: Any, db: Any, min_events: int = 3, limit: int = 30
) -> list[dict]:
    """AI 从最近事件归纳话题建议，存为 pending（不直接建话题）。失败返回空。"""
    with db.read() as conn:
        rows = conn.execute(
            "SELECT e.id, e.title, e.description, e.start_time, e.time_precision,"
            " e.time_raw FROM events e"
            f" WHERE {EVENT_FILTER} ORDER BY COALESCE(e.created_at, e.start_time)"
            " DESC LIMIT ?",
            (limit,),
        ).fetchall()
        events = [dict(row) for row in rows]
        if len(events) < min_events:
            return []
        known = {
            row["name"] for row in conn.execute("SELECT name FROM topics").fetchall()
        }
        known.update(
            row["name"]
            for row in conn.execute(
                "SELECT name FROM topic_suggestions WHERE status IN ('dismissed','accepted')"
            ).fetchall()
        )
        known.update(
            row["name"]
            for row in conn.execute(
                "SELECT name FROM topic_suggestions WHERE kind = 'ai_theme'"
                " AND status = 'pending'"
            ).fetchall()
        )

    prompt = THEME_PROMPT.format(payload=_event_payload(events))
    try:
        raw = await provider.complete(
            [
                {"role": "system", "content": "你只输出 JSON。"},
                {"role": "user", "content": prompt},
            ],
            step="topic_suggest",
        )
    except Exception:  # noqa: BLE001 - 话题建议是增强步骤，失败不影响入库
        log.warning("话题建议生成失败", exc_info=True)
        return []
    data = followup.loads(raw) or {}
    themes = data.get("themes")
    if not isinstance(themes, list):
        return []
    valid_ids = {event["id"] for event in events}
    now = now_iso()
    created: list[dict] = []
    with db.write(immediate=True) as conn:
        for item in themes:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()[:30]
            if not name or name in known:
                continue
            event_ids = [
                event_id
                for event_id in (item.get("event_ids") or [])
                if isinstance(event_id, str) and event_id in valid_ids
            ]
            suggestion_id = uuid7()
            conn.execute(
                "INSERT INTO topic_suggestions (id, name, kind, reason, source,"
                " event_ids, status, created_at, decided_at)"
                " VALUES (?,?,?,?,?,?,?,?,NULL)",
                (
                    suggestion_id,
                    name,
                    "ai_theme",
                    str(item.get("reason") or "").strip()[:200] or None,
                    "ai",
                    json.dumps(event_ids, ensure_ascii=False),
                    "pending",
                    now,
                ),
            )
            known.add(name)
            created.append(
                {"id": suggestion_id, "name": name, "event_ids": event_ids}
            )
    return created


def suggestions(conn, limit: int = 30) -> list[dict]:
    existing = {
        row["name"] for row in conn.execute("SELECT name FROM topics").fetchall()
    }
    decided = {
        row["name"]
        for row in conn.execute(
            "SELECT name FROM topic_suggestions WHERE status IN ('dismissed','accepted')"
        ).fetchall()
    }
    merged: dict[str, dict] = {}
    for candidate in (
        open_thread_candidates(conn)
        + ai_theme_candidates(conn)
        + time_gap_candidates(conn)
        + entity_candidates(conn)
        + chapter_candidates(conn)
        + keyword_candidates(conn)
    ):
        name = str(candidate.get("name") or "").strip()
        if not name or name in existing or name in decided:
            continue
        item = merged.get(name)
        if item is None:
            merged[name] = {
                **candidate,
                "name": name,
                "event_ids": list(dict.fromkeys(candidate.get("event_ids") or [])),
            }
            continue
        if SOURCE_PRIORITY.get(candidate["source"], 99) < SOURCE_PRIORITY.get(
            item["source"], 99
        ):
            item["reason"] = candidate["reason"]
            item["source"] = candidate["source"]
            item["kind"] = candidate.get("kind", candidate["source"])
            if candidate.get("id"):
                item["id"] = candidate["id"]
        item["event_count"] = max(
            int(item.get("event_count") or 0), int(candidate.get("event_count") or 0)
        )
        for event_id in candidate.get("event_ids") or []:
            if event_id not in item["event_ids"]:
                item["event_ids"].append(event_id)
    ordered = sorted(
        merged.values(),
        key=lambda item: (
            SOURCE_PRIORITY.get(item["source"], 99),
            -int(item.get("event_count") or 0),
            item["name"],
        ),
    )
    return ordered[:limit]


def _status_from_counts(count: int, paused: bool) -> tuple[str, float]:
    coverage = min(1.0, count / 10.0)
    if paused:
        return "paused", coverage
    if count == 0:
        return "unexplored", coverage
    if coverage >= 0.6:
        return "covered", coverage
    return "partial", coverage


def recompute_status(conn, topic_id: str) -> None:
    """按挂接事件数推进话题状态：0 未探索 / 1–5 部分 / 6+ 已覆盖 / 手动暂停。"""
    count_row = conn.execute(
        "SELECT COUNT(*) AS n FROM topic_events te"
        " JOIN events e ON e.id = te.event_id"
        f" WHERE te.topic_id = ? AND {EVENT_FILTER}",
        (topic_id,),
    ).fetchone()
    count = int(count_row["n"]) if count_row else 0
    row = conn.execute(
        "SELECT metadata FROM topics WHERE id = ?", (topic_id,)
    ).fetchone()
    paused = False
    if row is not None:
        try:
            paused = bool(json.loads(row["metadata"] or "{}").get("paused"))
        except (TypeError, ValueError):
            paused = False
    status, coverage = _status_from_counts(count, paused)
    conn.execute(
        "UPDATE topics SET status = ?, coverage_score = ? WHERE id = ?",
        (status, coverage, topic_id),
    )


def create(conn, name: str, source: str = "user", event_ids: list[str] | None = None) -> str:
    topic_id = uuid7()
    now = now_iso()
    conn.execute(
        "INSERT INTO topics (id, name, parent_id, status, coverage_score,"
        " last_probed_at, metadata, created_at) VALUES (?,?,?,?,?,?,?,?)",
        (
            topic_id,
            name,
            None,
            "unexplored",
            0,
            None,
            json.dumps({"source": source}, ensure_ascii=False),
            now,
        ),
    )
    # 同名建议（AI 归纳）标记为已采纳
    conn.execute(
        "UPDATE topic_suggestions SET status = 'accepted', decided_at = ?"
        " WHERE name = ? AND status = 'pending'",
        (now, name),
    )
    for event_id in event_ids or []:
        attach(conn, topic_id, event_id)
    recompute_status(conn, topic_id)
    return topic_id


def attach(conn, topic_id: str, event_id: str, source: str = "user") -> bool:
    exists = conn.execute("SELECT 1 FROM topics WHERE id = ?", (topic_id,)).fetchone()
    if exists is None:
        return False
    event = conn.execute(
        "SELECT 1 FROM events e WHERE e.id = ? AND" + f" {EVENT_FILTER}", (event_id,)
    ).fetchone()
    if event is None:
        return False
    conn.execute(
        "INSERT OR IGNORE INTO topic_events (topic_id, event_id, source, created_at)"
        " VALUES (?,?,?,?)",
        (topic_id, event_id, source, now_iso()),
    )
    recompute_status(conn, topic_id)
    return True


def dismiss_suggestion(
    conn, name: str | None = None, suggestion_id: str | None = None
) -> dict | None:
    """忽略一条建议：已落库的 AI 主题改状态；规则候选记一条 dismissed 防重复提示。"""
    now = now_iso()
    row = None
    if suggestion_id:
        row = conn.execute(
            "SELECT * FROM topic_suggestions WHERE id = ?", (suggestion_id,)
        ).fetchone()
    elif name:
        row = conn.execute(
            "SELECT * FROM topic_suggestions WHERE name = ? AND status = 'pending'"
            " ORDER BY created_at DESC LIMIT 1",
            (name.strip(),),
        ).fetchone()
    if row is not None:
        conn.execute(
            "UPDATE topic_suggestions SET status = 'dismissed', decided_at = ?"
            " WHERE id = ?",
            (now, row["id"]),
        )
        return {"id": row["id"], "name": row["name"], "status": "dismissed"}
    cleaned = (name or "").strip()
    if not cleaned:
        return None
    suggestion_id = uuid7()
    conn.execute(
        "INSERT INTO topic_suggestions (id, name, kind, reason, source, event_ids,"
        " status, created_at, decided_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (
            suggestion_id,
            cleaned,
            "dismissed",
            None,
            "rule",
            "[]",
            "dismissed",
            now,
            now,
        ),
    )
    return {"id": suggestion_id, "name": cleaned, "status": "dismissed"}


def record_probe(conn, topic_id: str, question: str) -> None:
    """记录一次围绕话题的主动提问（用于避免重复与计算覆盖）。"""
    if not question:
        return
    now = now_iso()
    conn.execute(
        "INSERT INTO topic_probes (id, topic_id, question, asked_at, answered, entry_id)"
        " VALUES (?,?,?,?,0,NULL)",
        (uuid7(), topic_id, question[:500], now),
    )
    conn.execute(
        "UPDATE topics SET last_probed_at = ? WHERE id = ?", (now, topic_id)
    )


def _recently_probed(conn, topic_id: str, hours: int = 12) -> bool:
    row = conn.execute(
        "SELECT last_probed_at FROM topics WHERE id = ?", (topic_id,)
    ).fetchone()
    if row is None or not row["last_probed_at"]:
        return False
    try:
        last = datetime.fromisoformat(row["last_probed_at"])
    except ValueError:
        return False
    if last.tzinfo is None:
        last = last.replace(tzinfo=UTC)
    return datetime.now(UTC) - last < timedelta(hours=hours)


def select_next(conn) -> dict | None:
    """为主动开场挑一个方向：未完成线索 > AI 主题 > 已建话题 > 时间空白 > 规则候选 > 冷启动。"""
    candidates: list[dict] = []
    for item in open_thread_candidates(conn, limit=5):
        candidates.append({**item, "score": 90})
    for item in ai_theme_candidates(conn, limit=5):
        candidates.append({**item, "score": 80})
    for item in time_gap_candidates(conn):
        candidates.append({**item, "score": 60})
    for row in conn.execute(
        "SELECT t.*, (SELECT COUNT(*) FROM topic_events te"
        " JOIN events e ON e.id = te.event_id"
        f" WHERE te.topic_id = t.id AND {EVENT_FILTER}) AS event_count"
        " FROM topics t WHERE t.status != 'covered'"
        " ORDER BY t.coverage_score ASC, t.last_probed_at IS NOT NULL,"
        " t.last_probed_at, t.created_at LIMIT 10"
    ).fetchall():
        if _recently_probed(conn, row["id"]):
            continue
        source = row["status"]
        candidates.append(
            {
                "name": row["name"],
                "reason": "这个话题还没聊透，可以接着说说",
                "event_count": row["event_count"],
                "source": "topic",
                "kind": "topic",
                "topic_id": row["id"],
                "event_ids": [],
                "score": 75 if source == "unexplored" else 70,
            }
        )
    for item in (
        entity_candidates(conn) + chapter_candidates(conn) + keyword_candidates(conn)
    ):
        candidates.append({**item, "score": 40})
    if not candidates:
        seed = COLD_START_SEEDS[0]
        return {
            **seed,
            "kind": "cold_start",
            "topic_id": None,
            "score": 10,
        }
    candidates.sort(
        key=lambda item: (
            -int(item["score"]),
            SOURCE_PRIORITY.get(item["source"], 99),
            item["name"],
        )
    )
    return candidates[0]


def list_topics(conn) -> list[dict]:
    rows = conn.execute(
        "SELECT t.*, (SELECT COUNT(*) FROM topic_events te"
        " JOIN events e ON e.id = te.event_id"
        f" WHERE te.topic_id = t.id AND {EVENT_FILTER}) AS event_count"
        " FROM topics t ORDER BY event_count DESC, t.name"
    ).fetchall()
    return [
        {
            "id": row["id"],
            "name": row["name"],
            "status": row["status"],
            "coverage_score": row["coverage_score"],
            "last_probed_at": row["last_probed_at"],
            "event_count": row["event_count"],
            "source": _source(row),
        }
        for row in rows
    ]


def _source(row) -> str | None:
    try:
        metadata = json.loads(row["metadata"] or "{}")
    except (TypeError, ValueError):
        return None
    return metadata.get("source")


def topic_detail(conn, topic_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM topics WHERE id = ?", (topic_id,)).fetchone()
    if row is None:
        return None
    events = conn.execute(
        "SELECT e.id, e.title, e.description, e.start_time, e.time_precision,"
        " e.time_raw, e.status FROM events e JOIN topic_events te ON te.event_id = e.id"
        f" WHERE te.topic_id = ? AND {EVENT_FILTER}"
        " ORDER BY e.start_time IS NULL, e.start_time",
        (topic_id,),
    ).fetchall()
    probes = conn.execute(
        "SELECT question, asked_at FROM topic_probes WHERE topic_id = ?"
        " ORDER BY asked_at DESC LIMIT 5",
        (topic_id,),
    ).fetchall()
    return {
        "id": row["id"],
        "name": row["name"],
        "status": row["status"],
        "coverage_score": row["coverage_score"],
        "source": _source(row),
        "last_probed_at": row["last_probed_at"],
        "probes": [
            {"question": probe["question"], "asked_at": probe["asked_at"]}
            for probe in probes
        ],
        "events": [
            {
                "event_id": event["id"],
                "title": event["title"],
                "summary": (event["description"] or "")[:80],
                "start_time": event["start_time"],
                "time_precision": event["time_precision"],
                "time_raw": event["time_raw"],
            }
            for event in events
        ],
    }
