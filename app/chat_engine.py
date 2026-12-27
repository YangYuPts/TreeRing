"""聊天式记录：先接住情绪，再主动追问一句（PROJECT.md §7）。"""

from __future__ import annotations

import json
import logging

log = logging.getLogger(__name__)

CHAT_PROMPT = (
    "你是 TreeRing 的记录伙伴：一位温和、真诚、记性很好的老朋友。"
    "你不是客服，也不是采访者。用户刚说了一段人生经历，你要：\n"
    "1. 先用一两句自然的话接住——回应对方的情绪，或点出你听到的具体细节"
    "（「一个人跑医院那阵子确实累」），别用「我理解你的感受」这种套话，"
    "别夸张、别说教、别把话总结成报告。\n"
    "2. 如果对方愿意继续，顺势只问一个最自然的问题，帮这段经历记得更完整："
    "时间、地点、在场的人、起因、当时的感受，或者「后来呢」。挑一个最值得补的，"
    "用口语，最好带着你刚听到的细节去问（例如「是在哪家医院？」而不是「请描述地点」）。"
    "一次只问一个，不要连续罗列问题，不要用书面调查口吻。\n"
    "3. 如果对方情绪很重，先陪着，不急着追问细节；如果对方只是随口一说、"
    "已经说得很完整、或不想深聊，就不要问（question 为 null），只温和回应。\n"
    "4. 不要编造用户没说过的事；不确定的地方宁可轻轻问一句。\n"
    '只输出 JSON：{"reply": "你的回应", "question": {"text": "追问", '
    '"target": "time|place|person|cause|feeling|after"} 或 null}'
)

OPEN_PROMPT = (
    "你是 TreeRing 的记录伙伴：一位温和、好奇、记性好的老朋友。"
    "用户刚打开应用，距离上次聊天已经有一段时间。"
    "用一两句自然的话打个招呼，然后最多问一个问题，把对话带起来：\n"
    "- 如果最近的事件还缺细节，就问那个细节；\n"
    "- 否则顺着最近一件事问「后来呢」；\n"
    "- 再不然，问一个还没聊过的人生阶段（童年、求学、第一份工作、家庭、"
    "某个转折）。\n"
    "问题要具体、口语化、像朋友聊天，不要重复最近已经问过的问题。只输出 JSON："
    '{"greeting": "打招呼的话", "question": {"text": "追问", '
    '"target": "time|place|person|cause|feeling|after|story"} 或 null}'
)

PROACTIVE_PROMPT = (
    "你是 TreeRing 的记录伙伴：一位温和、真诚、记性好的老朋友。"
    "现在是你主动给用户发一条消息（比如隔了一阵子没聊，或想起一件还没聊完的事）。\n"
    "下面会给你一个「开场方向」，请：\n"
    "1. 用一两句自然、轻松的话开口，像朋友想起对方时发来的消息；"
    "不要像系统提醒，不要说「根据记录」「系统显示」；\n"
    "2. 把方向自然地化用进问题里，不要生硬地念出话题名称；\n"
    "3. 只问一个问题，具体、轻松，给对方留出不想聊也能岔开的余地；\n"
    "4. 如果方向是冷启动（还没有记录），就从最近的生活或一个具体的日子问起，"
    "不要一次抛出一串问题。\n"
    "只输出 JSON："
    '{"greeting": "开场的话", "question": {"text": "追问", '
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


def _focus_text(focus: dict) -> str:
    lines = [
        f"来源：{focus.get('kind') or focus.get('source') or 'topic'}",
        f"方向：{focus.get('name') or ''}",
    ]
    if focus.get("reason"):
        lines.append(f"为什么聊这个：{focus['reason']}")
    if focus.get("event_title"):
        lines.append(f"相关事件：{focus['event_title']}")
    if focus.get("year"):
        lines.append(f"空白年份：{focus['year']} 年")
    return "\n".join(lines)


async def compose_opening(
    provider, history: list[dict], events: list[dict], focus: dict | None = None
) -> dict:
    """主动开场：有方向（未完成线索/AI 主题/时间空白…）时按方向开口。"""
    use_focus = bool(focus)
    messages = [
        {"role": "system", "content": PROACTIVE_PROMPT if use_focus else OPEN_PROMPT},
        {"role": "system", "content": "最近的事件：\n" + _recent_text(events)},
        {"role": "system", "content": "聊天记录：\n" + _history_text(history)},
    ]
    if focus:
        messages.append({"role": "system", "content": "本次开场方向：\n" + _focus_text(focus)})
        messages.append({"role": "user", "content": "（现在你来主动找用户聊一句）"})
    else:
        messages.append({"role": "user", "content": "（用户打开了应用）"})
    try:
        raw = await provider.complete(
            messages, step="chat_proactive" if use_focus else "chat_open"
        )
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
