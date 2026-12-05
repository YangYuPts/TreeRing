"""AstrBot 插件的离线测试。

用最小桩替代 astrbot / aiohttp，不需要安装 AstrBot 就能验证：
- 指令解析与回复格式；
- /记 之后轮询任务并回执；
- 私聊自动记录、群聊默认不记录。
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import types
from pathlib import Path

PLUGIN_PATH = (
    Path(__file__).resolve().parents[1]
    / "integrations"
    / "astrbot"
    / "astrbot_plugin_treering"
    / "main.py"
)


class _Filter:
    class EventMessageType:
        ALL = "all"

    @staticmethod
    def event_message_type(_kind):
        def wrapper(func):
            return func

        return wrapper


def _install_stubs() -> None:
    """注册 astrbot 与 aiohttp 的桩模块。"""
    if "astrbot" in sys.modules:
        return

    astrbot = types.ModuleType("astrbot")
    api = types.ModuleType("astrbot.api")
    api.AstrBotConfig = dict
    api.logger = types.SimpleNamespace(error=lambda *a, **k: None)

    event_mod = types.ModuleType("astrbot.api.event")
    event_mod.filter = _Filter()
    event_mod.AstrMessageEvent = object

    star_mod = types.ModuleType("astrbot.api.star")
    star_mod.Context = object

    class Star:
        def __init__(self, context):
            self.context = context

    star_mod.Star = Star
    star_mod.register = lambda *a, **k: (lambda cls: cls)

    aiohttp = types.ModuleType("aiohttp")
    aiohttp.ClientTimeout = lambda **k: None
    aiohttp.ClientSession = object

    sys.modules.update(
        {
            "astrbot": astrbot,
            "astrbot.api": api,
            "astrbot.api.event": event_mod,
            "astrbot.api.star": star_mod,
            "aiohttp": aiohttp,
        }
    )


def _load_plugin():
    _install_stubs()
    spec = importlib.util.spec_from_file_location("treering_astrbot_plugin", PLUGIN_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeEvent:
    def __init__(self, text: str, group: str = ""):
        self.message_str = text
        self._group = group
        self.stopped = False

    def get_group_id(self):
        return self._group

    def stop_event(self):
        self.stopped = True

    def plain_result(self, text):
        return text


def _collect(plugin, event):
    async def drain():
        return [item async for item in plugin.on_message(event)]

    return asyncio.run(drain())


def test_command_record_reports_events():
    module = _load_plugin()
    plugin = module.TreeRingPlugin(None, {"token": "t", "base_url": "http://x"})
    calls = []

    async def fake_request(method, path, payload=None):
        calls.append((method, path, payload))
        if path == "/api/v1/entries":
            return {"entry_id": "e1", "task_id": "task_1", "status": "accepted"}
        return {"status": "done", "events_created": 2}

    plugin._request = fake_request
    event = FakeEvent("/记 去年冬天我妈住院了")
    replies = _collect(plugin, event)

    assert event.stopped is True
    assert calls[0][0] == "POST" and calls[0][1] == "/api/v1/entries"
    assert calls[0][2]["source_channel"] == "astrbot"
    assert replies == ["已记下，整理出 2 个事件。"]


def test_command_search_formats_items():
    module = _load_plugin()
    plugin = module.TreeRingPlugin(None, {"token": "t"})

    async def fake_request(method, path, payload=None):
        assert path == "/api/v1/search/semantic"
        return {
            "items": [
                {
                    "kind": "event",
                    "title": "我妈住院",
                    "start_time": "2024-12-31T16:00:00+00:00",
                    "time_precision": "year",
                }
            ]
        }

    plugin._request = fake_request
    replies = _collect(plugin, FakeEvent("/查 医院"))
    assert replies == ["「医院」找到 1 条：\n1. [事件] 2024 我妈住院"]


def test_plain_message_private_is_recorded_group_is_not():
    module = _load_plugin()
    plugin = module.TreeRingPlugin(None, {"token": "t"})
    recorded = []

    async def fake_request(method, path, payload=None):
        if path == "/api/v1/entries":
            recorded.append(payload["content"])
            return {"task_id": "task"}
        return {"status": "done", "events_created": 1}

    plugin._request = fake_request
    assert _collect(plugin, FakeEvent("今天加班到十点")) == []
    assert _collect(plugin, FakeEvent("群里随便聊聊", group="123")) == []
    assert recorded == ["今天加班到十点"]


def test_missing_token_is_reported():
    module = _load_plugin()
    plugin = module.TreeRingPlugin(None, {"token": ""})
    replies = _collect(plugin, FakeEvent("/最近"))
    assert replies and "AUTH_TOKEN" in replies[0]
