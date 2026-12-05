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

_CN_PUNCT = "。！？!?；;\n"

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

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def complete(self, messages: list[dict], **kwargs) -> str:
        text = self._user_text(messages)
        step = kwargs.get("step", "extract")
        if step == "time_parse":
            return json.dumps(self._time_candidates(text), ensure_ascii=False)
        if step == "followup":
            return json.dumps(
                {
                    "continue": True,
                    "reason": "时间与细节还可以更具体",
                    "questions": [
                        {"text": "这件事具体发生在哪一天？", "target": "time"},
                        {"text": "当时还有谁在场？", "target": "person"},
                    ],
                    "closing": None,
                },
                ensure_ascii=False,
            )
        if step == "followup_next":
            return json.dumps(
                {
                    "continue": True,
                    "question": {"text": "后来呢？", "target": "impact"},
                    "closing": None,
                },
                ensure_ascii=False,
            )
        if step == "links":
            return json.dumps({"links": []}, ensure_ascii=False)
        return json.dumps({"events": self._events(text)}, ensure_ascii=False)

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
        dim = self.settings.embed_dim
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
