"""假 AI 实现：阶段零用它跑通全链路，不联网、结果确定。"""

from __future__ import annotations

import hashlib
import json
import re
import struct
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.config import Settings

_CN_PUNCT = "。！？!?\n"

_RELATIVE_YEAR = re.compile(r"(前年|去年|今年|明年)")
_MONTH = re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月")
_SEASON = re.compile(r"(春天|夏天|秋天|冬天|年初|年底|春节|暑假|寒假)")

# 关键词 → (规范名, 类型, 角色)；阶段零只做最简单的规则匹配。
_ENTITY_RULES = [
    (("医院",), "医院", "place", "location"),
    (("妈", "母亲"), "母亲", "person", "participant"),
    (("爸", "父亲"), "父亲", "person", "participant"),
    (("公司",), "公司", "org", "participant"),
]


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _year_candidate(year: int, raw: str) -> dict:
    return {
        "start_time": f"{year}-01-01T00:00:00+08:00",
        "end_time": f"{year}-12-31T23:59:59+08:00",
        "time_precision": "year",
        "time_raw": raw,
        "confidence": 0.8,
    }


class FakeProvider:
    """规则版假 AI：时间解析按中文相对时间，事件抽取按句子切分。"""

    def __init__(self, settings: Settings, dim: int | None = None) -> None:
        self.settings = settings
        self.dim = int(dim or settings.embed_dim)

    async def complete(self, messages: list[dict], **kwargs) -> str:
        text = self._user_text(messages)
        step = kwargs.get("step", "extract")
        if step == "time_parse":
            return json.dumps(self._time_candidates(text), ensure_ascii=False)
        if step == "followup":
            return json.dumps(
                {
                    "continue": True,
                    "reason": "具体时间还没说清楚",
                    "question": {
                        "text": "这件事具体发生在哪一天？",
                        "target": "time",
                    },
                    "closing": None,
                },
                ensure_ascii=False,
            )
        if step == "followup_next":
            return json.dumps(
                {
                    "continue": True,
                    "question": {
                        "text": "当时还有谁在场，和你是什么关系？",
                        "target": "person",
                    },
                    "closing": None,
                },
                ensure_ascii=False,
            )
        if step == "links":
            return json.dumps({"links": []}, ensure_ascii=False)
        if step == "topic_suggest":
            return json.dumps(self._topic_themes(text), ensure_ascii=False)
        if step == "chat_proactive":
            return json.dumps(self._chat_proactive(messages), ensure_ascii=False)
        if step == "chat_reply":
            return json.dumps(self._chat_reply(text), ensure_ascii=False)
        if step == "chat_open":
            return json.dumps(
                {
                    "greeting": "你回来了，最近有什么想记下来的吗？",
                    "question": {
                        "text": "上次之后，有什么新的事想说说吗？",
                        "target": "after",
                    },
                },
                ensure_ascii=False,
            )
        if step == "chat_resume":
            pending = ""
            for message in messages:
                content = message.get("content") or ""
                if "上次没答的问题：" in content:
                    pending = content.split("上次没答的问题：")[-1].strip()
            question = {"text": pending, "target": "after"} if pending else None
            return json.dumps(
                {"greeting": "上次你还没说完，我们接着聊：", "question": question},
                ensure_ascii=False,
            )
        if step == "merge":
            return json.dumps(
                self._merge_answer(text), ensure_ascii=False
            )
        if step == "story":
            return json.dumps(self._story(text), ensure_ascii=False)
        return json.dumps({"events": self._events(text)}, ensure_ascii=False)

    def _topic_themes(self, text: str) -> dict:
        """规则版话题归纳：取前两条事件的标题各生成一个主题建议。"""
        marker = "下面是他最近记录的事件："
        if marker not in text:
            return {"themes": []}
        payload = text.split(marker, 1)[1].split("\n\n请从", 1)[0].strip()
        try:
            events = json.loads(payload)
        except (TypeError, ValueError):
            return {"themes": []}
        themes = []
        for event in events[:2]:
            title = str(event.get("title") or "").strip()
            if not title or not event.get("id"):
                continue
            themes.append(
                {
                    "name": f"关于「{title[:8]}」",
                    "reason": f"你记录过「{title}」，可以再聊聊当时的细节。",
                    "event_ids": [event["id"]],
                }
            )
        return {"themes": themes}

    def _chat_proactive(self, messages: list[dict]) -> dict:
        """规则版主动开场：按系统给出的开场方向生成一句问候与一个问题。"""
        kind = name = year = ""
        for message in messages:
            content = message.get("content") or ""
            if "本次开场方向：" not in content:
                continue
            for line in content.splitlines():
                if line.startswith("来源："):
                    kind = line.split("：", 1)[1].strip()
                elif line.startswith("方向："):
                    name = line.split("：", 1)[1].strip()
                elif line.startswith("空白年份："):
                    year = line.split("：", 1)[1].replace("年", "").strip()
        if kind == "cold_start" or (not name and not year):
            return {
                "greeting": "好久不见，最近过得怎么样？",
                "question": {"text": "最近有什么想记下来的事吗？", "target": "story"},
            }
        if kind == "time_gap" or year:
            return {
                "greeting": "突然想起一件还没记下的事。",
                "question": {
                    "text": f"{year or name} 年那阵子，你都在忙些什么？",
                    "target": "time",
                },
            }
        if kind == "open_thread":
            return {
                "greeting": f"突然想起「{name}」。",
                "question": {"text": f"上次说到「{name}」，后来怎么样了？", "target": "after"},
            }
        return {
            "greeting": f"突然想起「{name}」。",
            "question": {"text": f"最近总想起「{name}」，愿意和我聊聊吗？", "target": "story"},
        }

    def _story(self, text: str) -> dict:
        """规则版叙事：把时间线逐条改成流水句。"""
        chapter = ""
        lines: list[str] = []
        for line in text.splitlines():
            if line.startswith("章节："):
                chapter = line[3:].strip()
            elif line.startswith("- "):
                lines.append(line[2:].strip())
        if not lines:
            return {"title": chapter or "故事", "narrative": "这一章还没有事件。"}
        sentences = []
        for entry in lines[:8]:
            when, _, rest = entry.partition("｜")
            rest = rest.replace("：", "，", 1)
            sentences.append(f"{when[:10]}，{rest}" if when else rest)
        narrative = "。".join(s.strip("。") for s in sentences) + "。"
        return {"title": chapter or "故事", "narrative": narrative}

    def _chat_reply(self, text: str) -> dict:
        """规则版聊天：接一句，再按内容问一个具体问题。"""
        if any(word in text for word in ("不想说", "别问了", "不想聊")):
            return {"reply": "好，那就先记着，想说了随时告诉我。", "question": None}
        reply = "我记下了，谢谢你愿意说这些。"
        if any(word in text for word in ("医院", "诊所", "住院")):
            question = {"text": "是在哪家医院？", "target": "place"}
        elif any(word in text for word in ("难受", "难过", "开心", "高兴", "紧张")):
            question = {"text": "当时心里是什么感觉？", "target": "feeling"}
        elif any(word in text for word in ("去年", "前年", "今年", "月", "号", "天")):
            question = {"text": "后来呢？", "target": "after"}
        else:
            question = {"text": "这件事大概发生在什么时候？", "target": "time"}
        return {"reply": reply, "question": question}

    @staticmethod
    def _user_text(messages: list[dict]) -> str:
        """去掉提示词前缀，只保留用户原文。"""
        text = messages[-1]["content"] if messages else ""
        marker = "原文："
        if marker in text:
            text = text.split(marker)[-1]
        return text.strip()

    async def embed(self, text: str) -> list[float]:
        """确定性伪向量：同一文本永远得到同一结果（P7 幂等要求）。"""
        dim = self.dim
        digest = hashlib.shake_256(text.encode("utf-8")).digest(dim * 4)
        values = struct.unpack(f"<{dim}f", digest)
        norm = sum(v * v for v in values) ** 0.5 or 1.0
        return [v / norm for v in values]

    # --- 内部规则 ---

    def _time_candidates(self, text: str) -> list[dict]:
        now = datetime.now(UTC)
        rel = _RELATIVE_YEAR.search(text)
        if rel:
            word = rel.group(1)
            delta = {"前年": -2, "去年": -1, "今年": 0, "明年": 1}[word]
            return [_year_candidate(now.year + delta, word)]

        month = _MONTH.search(text)
        if month:
            year, mon = int(month.group(1)), int(month.group(2))
            start = datetime(year, mon, 1, tzinfo=UTC)
            end = (
                datetime(year + 1, 1, 1, tzinfo=UTC)
                if mon == 12
                else datetime(year, mon + 1, 1, tzinfo=UTC)
            ) - timedelta(seconds=1)
            return [
                {
                    "start_time": _iso(start),
                    "end_time": _iso(end),
                    "time_precision": "month",
                    "time_raw": month.group(0),
                    "confidence": 0.85,
                }
            ]

        season = _SEASON.search(text)
        if season:
            return [
                {
                    "start_time": None,
                    "end_time": None,
                    "time_precision": "unknown",
                    "time_raw": season.group(1),
                    "confidence": 0.4,
                }
            ]

        return [
            {
                "start_time": None,
                "end_time": None,
                "time_precision": "unknown",
                "time_raw": None,
                "confidence": 0.3,
            }
        ]

    def _events(self, text: str) -> list[dict]:
        sentences = [part.strip() for part in re.split(f"[{_CN_PUNCT}]", text) if part.strip()]
        drafts: list[dict] = []
        for sentence in sentences[:5]:
            if len(sentence) < 4:
                continue
            drafts.append(
                {
                    "title": sentence[:20],
                    "description": sentence,
                    "location": None,
                    "confidence": 0.5,
                    "time_index": 0,
                    "entities": self._entities(sentence),
                }
            )
        return drafts

    @staticmethod
    def _entities(sentence: str) -> list[dict]:
        entities: list[dict] = []
        for keywords, name, entity_type, role in _ENTITY_RULES:
            if any(keyword in sentence for keyword in keywords):
                entities.append({"name": name, "entity_type": entity_type, "role": role})
        return entities

    def _merge_answer(self, prompt: str) -> dict:
        """规则版合并：回答里出现「十二月二十号」「XX 医院」就补回第一个旧事件。"""
        head = prompt.split("这次回答抽出的新事件")[0]
        tail = prompt.split("这次回答抽出的新事件")[-1]
        answer = prompt.split("用户回答：")[-1].strip()
        old_id = re.search(r'"id":\s*"([^"]+)"', head)
        new_ids = re.findall(r'"id":\s*"([^"]+)"', tail.split("用户回答：")[0])
        if old_id is None:
            return {"merges": [], "drop_event_ids": []}

        patch: dict[str, str] = {}
        day = _CN_DAY.search(answer)
        year = re.search(r'"start_time":\s*"(\d{4})-\d{2}-\d{2}T', head)
        if day and year:
            month, day_num = _cn_int(day.group(1)), _cn_int(day.group(2))
            if 1 <= month <= 12 and 1 <= day_num <= 31:
                patch["start_time"] = (
                    f"{int(year.group(1))}-{month:02d}-{day_num:02d}T00:00:00+08:00"
                )
                patch["time_precision"] = "day"
                patch["time_raw"] = day.group(0)

        place = _PLACE.search(answer)
        if place:
            patch["location"] = place.group(1)

        if not patch:
            return {"merges": [], "drop_event_ids": []}
        return {
            "merges": [
                {
                    "event_id": old_id.group(1),
                    "patch": patch,
                    "reason": "回答补全了时间与地点",
                }
            ],
            "drop_event_ids": new_ids,
        }


_CN_DAY = re.compile(
    r"([一二三四五六七八九十\d]{1,3})\s*月\s*([一二三四五六七八九十\d]{1,3})\s*[日号]"
)
_PLACE = re.compile(r"(?:在|于|到|去)?([\u4e00-\u9fa5]{2,10}(?:医院|诊所|学校|公司))")
_CN_DIGITS = {
    "零": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}


def _cn_int(text: str) -> int:
    """把「十二」「二十」「十二月」这类中文数词转成整数。"""
    if text.isdigit():
        return int(text)
    if "十" in text:
        left, _, right = text.partition("十")
        tens = _CN_DIGITS.get(left, 1) if left else 1
        ones = _CN_DIGITS.get(right, 0) if right else 0
        return tens * 10 + ones
    return _CN_DIGITS.get(text, 0)
