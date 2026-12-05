"""事件抽取：默认一个事件，不要按逗号/分号拆散同一段经历。"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from fakes.fake_provider import FakeProvider
from pipeline.extractor import EVENT_PROMPT, extract_events

TIMES = [
    {
        "start_time": "2024-01-01T00:00:00+08:00",
        "end_time": "2024-12-31T23:59:59+08:00",
        "time_precision": "year",
        "time_raw": "去年冬天",
        "confidence": 0.8,
    }
]


class CaptureProvider:
    def __init__(self) -> None:
        self.messages: list[dict] = []

    async def complete(self, messages, **kwargs):
        self.messages = messages
        return json.dumps({"events": []}, ensure_ascii=False)


def test_prompt_keeps_one_episode_as_one_event():
    assert "默认整段话就是一个事件" in EVENT_PROMPT
    assert "宁可合并" in EVENT_PROMPT
    assert "description" in EVENT_PROMPT


def test_extract_sends_single_event_prompt():
    provider = CaptureProvider()
    asyncio.run(extract_events(provider, "去年冬天我妈住院那阵子，我每天下班都往医院跑", TIMES))
    system = provider.messages[0]["content"]
    assert "默认整段话就是一个事件" in system


def test_fake_extractor_keeps_comma_sentence_as_one_event():
    provider = FakeProvider(SimpleNamespace(embed_dim=8))
    events = asyncio.run(
        extract_events(provider, "去年冬天我妈住院那阵子，我每天下班都往医院跑", TIMES)
    )
    assert len(events) == 1
    assert "医院" in events[0]["description"]


def test_fake_extractor_keeps_semicolon_sentence_as_one_event():
    provider = FakeProvider(SimpleNamespace(embed_dim=8))
    events = asyncio.run(
        extract_events(provider, "我妈住院那阵子；我每天下班去医院", TIMES)
    )
    assert len(events) == 1
