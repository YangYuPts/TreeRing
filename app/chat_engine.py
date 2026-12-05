"""聊天式记录：先接住情绪，再主动追问一句（PROJECT.md §7）。"""

from __future__ import annotations

import json
import logging

log = logging.getLogger(__name__)

CHAT_PROMPT = (
    "你是 TreeRing 的记录伙伴，像一位温和、好奇、不评判的老朋友。"
    "用户刚说了一段人生经历，你要：\n"
    "1. 先用一两句自然的话接住——共情、好奇、认可都可以，别夸张、别说教、"
    "别把话总结成报告。\n"
    "2. 最多问一个问题，帮这段经历记得更完整：时间、地点、在场的人、原因、"
    "当时的感受，或者顺着「后来呢」往下问。问题要具体、口语化、一次只问一个；"
    "不要用「请详细描述」这种书面话。\n"
    "3. 如果这段话已经够完整，或者用户只是随口一说、不想深聊，就不要问"
    "（question 为 null），只温和回应。\n"
    '只输出 JSON：{"reply": "你的回应", "question": {"text": "追问", '
    '"target": "time|place|person|cause|feeling|after"} 或 null}'
)

OPEN_PROMPT = (
    "你是 TreeRing 的记录伙伴。用户刚打开应用，距离上次聊天已经有一段时间。"
    "用一两句自然的话打个招呼，然后最多问一个问题，把对话带起来：\n"
    "- 如果最近的事件还缺细节，就问那个细节；\n"
    "- 否则顺着最近一件事问「后来呢」；\n"
    "- 再不然，问一个还没聊过的人生阶段（童年、求学、第一份工作、家庭、"
    "某个转折）。\n"
    "不要重复最近已经问过的问题。只输出 JSON："
    '{"greeting": "打招呼的话", "question": {"text": "追问", '
    '"target": "time|place|person|cause|feeling|after|story"} 或 null}'
)

RESUME_PROMPT = (
    "你是 TreeRing 的记录伙伴。上次聊天时你问了一个问题，用户还没回答就离开了。"
    "现在用户回来了，请用一两句自然的话接上（比如「上次你还没说完」），"
    "然后把上次那个问题再问一遍；如果它已经不合适（时间过去太久或语境变了），"
    "可以换一个更自然的问法。仍然只问一个问题，不要提新话题。只输出 JSON："
    '{"greeting": "接上的话", "question": {"text": "追问", '
    '"target": "time|place|person|cause|feeling|after"} 或 null}'
)


def _recent_text(events: list[dict], limit: int = 12) -> str:
    lines: list[str] = []
    for event in events[:limit]:
        when = event.get("start_time") or event.get("time_raw") or "时间没记"
        description = (event.get("description") or "").strip()
        title = event.get("title") or "未命名"
        lines.append(f"- {when}｜{title}：{description}")
    return "\n".join(lines) if lines else "（还没有记录）"


def _history_text(history: list[dict], limit: int = 20) -> str:
    lines: list[str] = []
    for message in history[-limit:]:
        who = "我" if message.get("role") == "user" else "你"
        lines.append(f"{who}：{message.get('content') or ''}")
    return "\n".join(lines) if lines else "（这是第一次聊天）"


def _normalize_question(question: object) -> dict | None:
    if not isinstance(question, dict):
        return None
    text = str(question.get("text") or "").strip()
    if not text:
        return None
    target = str(question.get("target") or "story").strip() or "story"
    return {"text": text, "target": target}


def _parse(raw: str) -> dict:
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return {"reply": (raw or "").strip(), "greeting": "", "question": None}
    if not isinstance(data, dict):
        return {"reply": "", "greeting": "", "question": None}
    data["question"] = _normalize_question(data.get("question"))
    return data


async def compose_reply(
    provider, history: list[dict], user_text: str, events: list[dict]
) -> dict:
    """一句用户消息 → 助手回应 + 至多一个追问。模型不可用时降级为简单回应。"""
    messages = [
        {"role": "system", "content": CHAT_PROMPT},
        {"role": "system", "content": "最近的事件：\n" + _recent_text(events)},
        {"role": "system", "content": "聊天记录：\n" + _history_text(history)},
        {"role": "user", "content": user_text},
    ]
    try:
        raw = await provider.complete(messages, step="chat_reply")
    except Exception as exc:  # noqa: BLE001 - 聊天不能因为模型失败而中断
        log.warning("chat reply failed: %s", exc)
        return {"reply": "我记下了。", "question": None}
    data = _parse(raw)
    reply = str(data.get("reply") or "").strip() or "我在听。"
    return {"reply": reply, "question": data["question"]}


async def compose_opening(
    provider, history: list[dict], events: list[dict]
) -> dict:
    """用户重新打开应用时的主动开场。"""
    messages = [
        {"role": "system", "content": OPEN_PROMPT},
        {"role": "system", "content": "最近的事件：\n" + _recent_text(events)},
        {"role": "system", "content": "聊天记录：\n" + _history_text(history)},
        {"role": "user", "content": "（用户打开了应用）"},
    ]
    try:
        raw = await provider.complete(messages, step="chat_open")
    except Exception as exc:  # noqa: BLE001
        log.warning("chat opening failed: %s", exc)
        return {"greeting": "你来了。", "question": None}
    data = _parse(raw)
    greeting = str(data.get("greeting") or "").strip() or "你来了。"
    return {"greeting": greeting, "question": data["question"]}


async def compose_resume(
    provider, history: list[dict], pending: dict
) -> dict:
    """接着上次没答的问题继续，而不是重新开场。"""
    messages = [
        {"role": "system", "content": RESUME_PROMPT},
        {"role": "system", "content": "聊天记录：\n" + _history_text(history)},
        {"role": "system", "content": "上次没答的问题：" + pending.get("text", "")},
        {"role": "user", "content": "（用户重新打开了应用）"},
    ]
    try:
        raw = await provider.complete(messages, step="chat_resume")
    except Exception as exc:  # noqa: BLE001
        log.warning("chat resume failed: %s", exc)
        return {"greeting": "上次你还没说完，我们接着聊：", "question": pending}
    data = _parse(raw)
    greeting = str(data.get("greeting") or "").strip() or "上次你还没说完，我们接着聊："
    return {"greeting": greeting, "question": data["question"] or pending}
