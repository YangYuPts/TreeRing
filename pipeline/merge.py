"""追问回答合并回原事件（PROJECT.md §7.4）。

回答本身照常落库、抽事件；这里再把「能补全旧事件」的部分写回旧事件：

- 只填空字段，不覆盖已有内容（用户手改过的事件因此不会被 AI 冲掉）；
- 合并同样写 `event_revisions`（changed_by='ai'），事件 `revision` +1；
- 只是补充说明、没有独立内容的新事件标为 `status='merged'`，从时间线隐藏，
  来源 entry 与实体改挂到原事件，仍可追溯。
"""

from __future__ import annotations

import json
from typing import Any

from app.ids import uuid7
from app.timeutil import to_utc_iso

MERGE_FIELDS = (
    "start_time",
    "end_time",
    "time_precision",
    "time_raw",
    "location",
    "description",
)
PRECISIONS = {"exact", "day", "month", "year", "range", "unknown"}
# 精度越细越能覆盖：只有回答给出的精度更细时，才允许改写已有的时间字段
_PRECISION_RANK = {"unknown": 0, "year": 1, "range": 2, "month": 2, "day": 3, "exact": 3}

PROMPT = """你在帮用户补全旧的事件记录。

旧事件（JSON 数组，字段 id/title/start_time/time_precision/location/description）：
{contexts}

这次回答抽出的新事件（JSON 数组）：
{new_events}

用户回答：
{answer}

只返回 JSON：
{{"merges": [{{"event_id": "旧事件 id",
  "patch": {{"start_time": "带时区的 ISO 8601",
             "time_precision": "exact|day|month|year|range",
             "time_raw": "原文时间", "location": "地点", "description": "补充描述"}},
  "reason": "一句话"}}],
 "drop_event_ids": ["被完全吸收的新事件 id"]}}

规则：
- 只补旧事件里缺的字段；旧事件已有值的字段不要返回。
- 新事件如果只是对旧事件的补充说明、没有独立内容，放进 drop_event_ids；有独立内容就保留。
- 没有可补的信息就返回空数组，不要编造。"""


def build_prompt(contexts: list[dict], new_events: list[dict], answer: str) -> str:
    return PROMPT.format(
        contexts=json.dumps(contexts, ensure_ascii=False),
        new_events=json.dumps(new_events, ensure_ascii=False),
        answer=answer,
    )


def _loads(raw: str) -> dict[str, Any]:
    text = (raw or "").strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("AI 合并结果不是 JSON 对象")
    data = json.loads(text[start : end + 1], strict=False)
    if not isinstance(data, dict):
        raise ValueError("AI 合并结果不是 JSON 对象")
    return data


def parse(
    raw: str, context_ids: set[str], new_ids: set[str]
) -> tuple[list[dict], set[str]]:
    """把 AI 输出限制在白名单内：字段、事件 id、精度都要合法。"""
    data = _loads(raw)
    merges: list[dict] = []
    seen: set[str] = set()
    for item in data.get("merges") or []:
        if not isinstance(item, dict):
            continue
        event_id = str(item.get("event_id") or "")
        patch_in = item.get("patch")
        if event_id not in context_ids or event_id in seen or not isinstance(patch_in, dict):
            continue
        patch: dict[str, str] = {}
        for field in MERGE_FIELDS:
            value = patch_in.get(field)
            if not isinstance(value, str) or not value.strip():
                continue
            patch[field] = value.strip()
        if patch:
            merges.append({"event_id": event_id, "patch": patch})
            seen.add(event_id)
    drops = {str(item) for item in data.get("drop_event_ids") or []} & new_ids
    return merges, drops


def apply(conn, merges: list[dict], now: str) -> list[dict]:
    """按「只填空字段」写入旧事件，返回真正被修改的事件列表。"""
    applied: list[dict] = []
    for item in merges:
        row = conn.execute(
            "SELECT * FROM events WHERE id = ?", (item["event_id"],)
        ).fetchone()
        if row is None or row["status"] in {"deleted", "merged"}:
            continue

        current = dict(row)
        current_precision = current.get("time_precision") or "unknown"
        patch_precision = item["patch"].get("time_precision") or current_precision
        finer = _PRECISION_RANK.get(patch_precision, 0) > _PRECISION_RANK.get(
            current_precision, 0
        )

        changes: dict[str, str] = {}
        for field, value in item["patch"].items():
            if field in {"start_time", "end_time"}:
                # 已有更细的时间就不覆盖；精度为空/更粗时允许用回答细化
                if current.get(field) and not finer:
                    continue
                try:
                    value = to_utc_iso(value)
                except ValueError:
                    continue
            elif field == "time_precision":
                if value not in PRECISIONS or not finer:
                    continue
            elif field == "time_raw":
                if current.get(field) and not finer:
                    continue
            else:
                if current.get(field):
                    continue
                value = value[:2000]
            changes[field] = value

        if not changes:
            continue

        conn.execute(
            "INSERT INTO event_revisions (id, event_id, snapshot, changed_by,"
            " created_at) VALUES (?, ?, ?, 'ai', ?)",
            (uuid7(), item["event_id"], json.dumps(current, ensure_ascii=False), now),
        )
        sets = ", ".join(f"{field} = ?" for field in changes)
        conn.execute(
            f"UPDATE events SET {sets}, revision = revision + 1, updated_at = ?"
            " WHERE id = ?",
            [*changes.values(), now, item["event_id"]],
        )
        applied.append({"event_id": item["event_id"], "fields": sorted(changes)})
    return applied
