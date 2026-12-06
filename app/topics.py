"""话题 MVP：候选生成 + 聚合浏览（D074）。

话题只做「把事件聚在一起看」，不改写事件本身。候选来源三种：
人物/地点/组织等实体、主题章节、若干人生关键词（规则匹配）。
"""

from __future__ import annotations

import json

from app.ids import uuid7
from app.timeutil import now_iso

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


def _events(conn) -> list:
    return conn.execute(
        "SELECT e.id, e.title, e.description, e.start_time FROM events e"
        f" WHERE {EVENT_FILTER} ORDER BY e.start_time"
    ).fetchall()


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
        {"name": row["name"], "reason": "章节主题", "event_count": row["n"], "source": "chapter"}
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
                {"name": word, "reason": "关键词", "event_count": rows["n"], "source": "keyword"}
            )
    return result


def suggestions(conn, limit: int = 30) -> list[dict]:
    existing = {
        row["name"] for row in conn.execute("SELECT name FROM topics").fetchall()
    }
    merged: dict[str, dict] = {}
    for candidate in (
        entity_candidates(conn) + chapter_candidates(conn) + keyword_candidates(conn)
    ):
        name = candidate["name"].strip()
        if not name or name in existing:
            continue
        item = merged.get(name)
        if item is None:
            merged[name] = {**candidate, "name": name}
        else:  # 同一名字多个来源时取事件数多的那个理由
            if candidate["event_count"] > item["event_count"]:
                item["reason"] = candidate["reason"]
                item["source"] = candidate["source"]
            item["event_count"] += 0
    ordered = sorted(merged.values(), key=lambda item: -item["event_count"])
    return ordered[:limit]


def create(conn, name: str, source: str = "user", event_ids: list[str] | None = None) -> str:
    topic_id = uuid7()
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
            now_iso(),
        ),
    )
    for event_id in event_ids or []:
        attach(conn, topic_id, event_id)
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
    conn.execute(
        "UPDATE topics SET coverage_score = ("
        " SELECT MIN(1.0, COUNT(*) / 10.0) FROM topic_events WHERE topic_id = ?"
        ") WHERE id = ?",
        (topic_id, topic_id),
    )
    return True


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
    return {
        "id": row["id"],
        "name": row["name"],
        "status": row["status"],
        "coverage_score": row["coverage_score"],
        "source": _source(row),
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
