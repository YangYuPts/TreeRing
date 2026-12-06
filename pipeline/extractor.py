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
    '输出 JSON 对象 {"events": [...]}，每个事件包含 title、description、'
    "location、confidence、time_index、entities。\n"
    "拆分规则（重要）：\n"
    "1. 默认整段话就是一个事件。只有原文明确写到另一件互不相关的事"
    "（换了时间点、换了地点，或用「后来」「第二天」「之后」引出新阶段）才拆成多个事件。\n"
    "2. 同一件事的补充说明——谁在场、在哪、为什么、感受、持续多久——"
    "都写进同一个事件的 description，不要为了多列事件而拆开。\n"
    "3. 「去年冬天」「那阵子」这类背景修饰不构成拆分理由；一句话里用逗号或分号连接的"
    "多个动作，只要属于同一段经历，就保留为一个事件。\n"
    "4. 宁可合并，不要过度拆分；拿不准时算一个事件。\n"
    "entities 是数组中的人物/地点/物品/组织，每项包含 name、entity_type"
    "（person|place|object|org|other）、role（participant|location|subject|other）；"
    "没有实体时给空数组。"
)

ENTITY_TYPES = {"person", "place", "object", "org", "other"}
ENTITY_ROLES = {"participant", "location", "subject", "other"}


def _normalize_entities(raw: object) -> list[dict]:
    if not isinstance(raw, list):
        return []
    entities: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        entity_type = str(item.get("entity_type") or item.get("type") or "other")
        if entity_type not in ENTITY_TYPES:
            entity_type = "other"
        role = str(item.get("role") or "participant")
        if role not in ENTITY_ROLES:
            role = "other"
        key = (name[:100], entity_type)
        if key in seen:
            continue
        seen.add(key)
        entities.append({"name": name[:100], "entity_type": entity_type, "role": role})
    return entities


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


def _time_hints(times: list[dict]) -> str:
    """把时间解析结果变成抽取提示，避免模型只靠 time_index 猜。"""
    if not times:
        return "（没有解析出时间）"
    lines: list[str] = []
    for index, item in enumerate(times):
        start = item.get("start_time") or "未知"
        precision = item.get("time_precision") or "unknown"
        raw = item.get("time_raw") or ""
        lines.append(f"[{index}] {start}（精度：{precision}）{raw}".rstrip())
    return "\n".join(lines)


async def extract_events(
    provider: AIProvider, content: str, times: list[dict]
) -> list[dict]:
    messages = [
        {"role": "system", "content": EVENT_PROMPT},
        {
            "role": "user",
            "content": (
                "已解析的时间线索（time_index 指向这里，start_time 以它为准）：\n"
                f"{_time_hints(times)}\n\n原文：{content}"
            ),
        },
    ]
    raw = await provider.complete(messages, step="extract")
    try:
        payload = _load_json(raw)
    except json.JSONDecodeError:
        log.warning("事件抽取返回非 JSON")
        return []
    drafts = payload.get("events", []) if isinstance(payload, dict) else []
    for draft in drafts:
        if not isinstance(draft, dict):
            continue
        draft["entities"] = _normalize_entities(draft.get("entities"))
        index = draft.get("time_index", 0)
        if isinstance(index, int) and 0 <= index < len(times):
            draft["_time"] = times[index]
        else:
            draft["_time"] = times[0] if times else None
    return drafts
