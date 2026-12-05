"""追问 prompt：缺口只做事实提示，不暗示固定优先级（D051）。"""

from __future__ import annotations

import asyncio
import json

from pipeline import followup

EVENTS = [
    {
        "id": "e1",
        "title": "母亲住院",
        "description": "每天下班去医院",
        "start_time": "2024-12-31T16:00:00+00:00",
        "time_precision": "year",
        "time_raw": "去年冬天",
        "location": None,
        "entities": ["母亲"],
    }
]


class CaptureProvider:
    def __init__(self) -> None:
        self.prompts: list[str] = []
        self.reply = json.dumps(
            {
                "continue": True,
                "question": {"text": "是哪家医院？", "target": "place"},
                "closing": None,
            },
            ensure_ascii=False,
        )

    async def complete(self, messages, **kwargs):
        self.prompts.append(messages[-1]["content"])
        return self.reply


def test_assess_prompt_leaves_priority_to_model():
    provider = CaptureProvider()
    result = asyncio.run(
        followup.assess(provider, "去年冬天我妈住院那阵子", EVENTS, [])
    )
    prompt = provider.prompts[0]
    assert "不代表重要性" in prompt
    assert "不要机械按固定顺序" in prompt
    assert "时间 → 地点" not in prompt
    assert result["continue"] is True
    assert result["question"] == {"text": "是哪家医院？", "target": "place"}


def test_next_question_prompt_leaves_priority_to_model():
    provider = CaptureProvider()
    result = asyncio.run(
        followup.next_question(
            provider,
            EVENTS,
            [{"text": "具体是哪个月？", "target": "time"}],
            ["十二月二十号左右"],
            "十二月二十号左右",
        )
    )
    prompt = provider.prompts[0]
    assert "不代表重要性" in prompt
    assert "不要机械按固定顺序" in prompt
    assert "时间 → 地点" not in prompt
    assert result["continue"] is True
