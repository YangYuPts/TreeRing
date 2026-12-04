"""AI 管道：时间解析 → 事件抽取 → 实体/关系 → 向量化 → 话题。"""

from __future__ import annotations

import json
import logging

from ai.provider import AIProvider

log = logging.getLogger(__name__)

TIME_PROMPT = (
    "你是时间解析器。根据原文与当前时间，输出 JSON 数组，"
    "每项包含 start_time、end_time、time_precision、time_raw、confidence。"
)
EVENT_PROMPT = (
    "你是事件抽取器。从原文中抽取事件，只使用原文出现的信息，"
    "输出 JSON 对象 {\"events\": [...]}，每个事件包含 title、description、"
    "location、confidence、time_index。"
)


def _load_json(raw: str):
    text = raw.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text
        text = text.rsplit("```", 1)[0]
    return json.loads(text)


async def parse_time(provider: AIProvider, content: str, created_at: str) -> list[dict]:
    messages = [
        {"role": "system", "content": TIME_PROMPT},
        {"role": "user", "content": f"当前时间：{created_at}\n原文：{content}"},
    ]
    raw = await provider.complete(messages, step="time_parse")
    try:
        candidates = _load_json(raw)
    except json.JSONDecodeError:
        log.warning("时间解析返回非 JSON，降级为 unknown")
        return [
            {
                "start_time": None,
                "end_time": None,
                "time_precision": "unknown",
                "time_raw": None,
                "confidence": 0.0,
            }
        ]
    return candidates if isinstance(candidates, list) else []


async def extract_events(
    provider: AIProvider, content: str, times: list[dict]
) -> list[dict]:
    messages = [
        {"role": "system", "content": EVENT_PROMPT},
        {"role": "user", "content": f"原文：{content}"},
    ]
    raw = await provider.complete(messages, step="extract")
    try:
        payload = _load_json(raw)
    except json.JSONDecodeError:
        log.warning("事件抽取返回非 JSON")
        return []
    drafts = payload.get("events", []) if isinstance(payload, dict) else []
    for draft in drafts:
        index = draft.get("time_index", 0)
        if isinstance(index, int) and 0 <= index < len(times):
            draft["_time"] = times[index]
        else:
            draft["_time"] = times[0] if times else None
    return drafts
