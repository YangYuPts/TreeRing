"""跨事件关联提议（PROJECT.md §7.6）。

AI 只提议 `timeline_links`（status=proposed），用户确认后才算数；
证据（evidence）必须能引用原话。
"""

from __future__ import annotations

import json
import logging
from typing import Any

from pipeline.followup import JSON_ONLY, loads

log = logging.getLogger(__name__)

RELATIONS = ("caused", "precedes", "part_of", "contrast", "related")
MIN_CONFIDENCE = 0.5


def _payload(events: list[dict]) -> str:
    return json.dumps(
        [
            {
                "id": event["id"],
                "title": event.get("title"),
                "start_time": event.get("start_time"),
                "entities": event.get("entities") or [],
            }
            for event in events
        ],
        ensure_ascii=False,
    )


async def propose(
    provider: Any,
    new_events: list[dict],
    recent_events: list[dict],
    existing: set[tuple[str, str, str]],
) -> list[dict]:
    """向模型要一批关联提议；失败返回空列表。"""
    if not new_events or not recent_events:
        return []
    prompt = (
        "你在整理一个人的生命时间线。下面是刚记录的事件，以及他最近的事件：\n\n"
        f"新事件：{_payload(new_events)}\n\n"
        f"近期事件：{_payload(recent_events)}\n\n"
        "判断新事件和近期事件之间是否存在：\n"
        "caused（因果）、precedes（先后）、part_of（从属）、contrast（对照）、related（主题相关）。\n"
        "只提议有明确依据的关系，证据必须引用用户记录里出现过的内容；不确定就不要提。\n"
        "输出 JSON：{\"links\": [{\"to_event_id\": str, \"relation\": str, "
        f"\"evidence\": str, \"confidence\": 0-1}}]。{JSON_ONLY}"
    )
    try:
        raw = await provider.complete(
            [
                {"role": "system", "content": "你只输出 JSON。"},
                {"role": "user", "content": prompt},
            ],
            step="links",
        )
    except Exception:  # noqa: BLE001 - 关联是增强步骤，失败不影响入库
        log.warning("关联提议失败", exc_info=True)
        return []
    data = loads(raw) or {}
    allowed_ids = {event["id"] for event in recent_events}
    result: list[dict] = []
    for item in data.get("links") or []:
        if not isinstance(item, dict):
            continue
        to_id = str(item.get("to_event_id") or "")
        relation = str(item.get("relation") or "")
        if to_id not in allowed_ids or relation not in RELATIONS:
            continue
        try:
            confidence = float(item.get("confidence") or 0)
        except (TypeError, ValueError):
            continue
        if confidence < MIN_CONFIDENCE:
            continue
        for new_event in new_events:
            key = (new_event["id"], to_id, relation)
            if key in existing:
                continue
            result.append(
                {
                    "from_event_id": new_event["id"],
                    "to_event_id": to_id,
                    "relation": relation,
                    "evidence": str(item.get("evidence") or "")[:500],
                    "confidence": min(confidence, 1.0),
                }
            )
            existing.add(key)
    return result[:10]
