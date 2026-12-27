"""AstrBot 插件的离线测试。

用最小桩替代 astrbot / aiohttp，不需要安装 AstrBot 就能验证：
- 指令解析与回复格式；
- /记 之后轮询任务并回执；
- 私聊自动记录、群聊默认不记录；
- 与「我会永远陪着你」的记忆桥注册与读写。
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

    @staticmethod
    def llm_tool(name=None):
        def wrapper(func):
            func._tool_name = name
            return func

        return wrapper


def _install_stubs() -> None:
    """注册 astrbot 与 aiohttp 的桩模块。"""
    if "astrbot" in sys.modules:
        return

    astrbot = types.ModuleType("astrbot")
    api = types.ModuleType("astrbot.api")
    api.AstrBotConfig = dict
    api.logger = types.SimpleNamespace(
        error=lambda *a, **k: None,
        warning=lambda *a, **k: None,
        info=lambda *a, **k: None,
        debug=lambda *a, **k: None,
    )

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

    async def fake_request(method, path, payload=None, **kwargs):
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

    async def fake_request(method, path, payload=None, **kwargs):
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

    async def fake_request(method, path, payload=None, **kwargs):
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


class FakeCompanionApi:
    memory_provider_api_version = "companion.external-memory.v1"

    def __init__(self):
        self.registered = []

    def register_memory_provider(self, provider_id, **kwargs):
        self.registered.append((provider_id, kwargs))
        return "cred-1"

    def unregister_memory_provider(self, registration):
        self.registered = []


class FakeContext:
    def __init__(self, api):
        self._api = api

    def get_all_stars(self):
        star_cls = types.SimpleNamespace(extension_api=self._api)
        return [
            types.SimpleNamespace(
                root_dir_name="astrbot_plugin_private_companion",
                name="private_companion",
                activated=True,
                star_cls=star_cls,
            )
        ]


def test_bridge_registers_with_companion():
    module = _load_plugin()
    api = FakeCompanionApi()
    plugin = module.TreeRingPlugin(FakeContext(api), {"token": "t"})
    ok = asyncio.run(plugin._connect_bridge())

    assert ok is True
    provider_id, kwargs = api.registered[0]
    assert provider_id == "treering.memory"
    assert kwargs["display_name"] == "TreeRing 人生时间线"
    assert kwargs["is_active"]() is True
    assert "已连上" in plugin._bridge_status()


def test_memory_read_mixes_search_timeline_and_gaps():
    module = _load_plugin()
    plugin = module.TreeRingPlugin(None, {"token": "t"})

    async def fake_request(method, path, payload=None, **kwargs):
        if path == "/api/v1/search/semantic":
            return {
                "items": [
                    {
                        "kind": "event",
                        "id": "ev1",
                        "title": "我妈住院",
                        "start_time": "2024-12-31T16:00:00+00:00",
                        "time_precision": "year",
                    }
                ]
            }
        return {
            "items": [
                {
                    "event_id": "ev2",
                    "title": "换工作",
                    "start_time": "2023-05-01T00:00:00+00:00",
                    "time_precision": "month",
                }
            ]
        }

    plugin._request = fake_request
    result = asyncio.run(plugin.memory_read({"query": "医院", "limit": 3, "max_chars": 500}))
    contents = [item["content"] for item in result["items"]]

    assert contents[0] == "2024｜我妈住院"
    assert any("2023-05｜换工作" in line for line in contents)
    assert any("可以顺口问问具体是哪天" in line for line in contents)


def test_memory_write_writes_entry_and_dedupes():
    module = _load_plugin()
    plugin = module.TreeRingPlugin(None, {"token": "t"})
    posts = []

    async def fake_request(method, path, payload=None, **kwargs):
        posts.append((path, payload))
        return {"entry_id": "e1", "task_id": "t1", "status": "accepted"}

    plugin._request = fake_request
    record = {
        "memory_id": "diary-1",
        "kind": "persona_life",
        "content": "今天想起小时候的院子",
        "source_plugin": "astrbot_plugin_private_companion",
    }
    first = asyncio.run(plugin.memory_write(record))
    second = asyncio.run(plugin.memory_write(record))

    assert first == "diary-1" and second == "diary-1"
    assert len(posts) == 1
    assert posts[0][0] == "/api/v1/entries"
    assert posts[0][1]["source_channel"] == "astrbot"
    assert posts[0][1]["metadata"]["kind"] == "persona_life"


# ---- 主动提问：限频、免打扰、退避、幂等 ----

from datetime import datetime, timedelta  # noqa: E402


def test_proactive_gate_respects_quiet_hours_and_session(monkeypatch, tmp_path):
    module = _load_plugin()
    monkeypatch.setattr(module, "PROACTIVE_STATE_FILE", tmp_path / "state.json")
    config = {
        "token": "t",
        "proactive_enabled": True,
        "proactive_session": "umo",
        "proactive_quiet_start": 22,
        "proactive_quiet_end": 8,
    }
    plugin = module.TreeRingPlugin(None, config)
    night = datetime(2026, 1, 1, 23, 0)
    assert plugin.proactive_gate(night, {})[1] == "quiet_hours"
    noon = datetime(2026, 1, 1, 12, 0)
    assert plugin.proactive_gate(noon, {}) == (True, "ok")

    plugin = module.TreeRingPlugin(None, {**config, "proactive_session": ""})
    assert plugin.proactive_gate(noon, {})[1] == "no_session"


def test_proactive_gate_daily_limit_and_backoff(monkeypatch, tmp_path):
    module = _load_plugin()
    monkeypatch.setattr(module, "PROACTIVE_STATE_FILE", tmp_path / "state.json")
    plugin = module.TreeRingPlugin(
        None,
        {
            "token": "t",
            "proactive_enabled": True,
            "proactive_session": "umo",
            "proactive_quiet_start": 0,
            "proactive_quiet_end": 0,
            "proactive_max_per_day": 2,
        },
    )
    now = datetime(2026, 1, 1, 12, 0)
    state = {"day": now.date().isoformat(), "count": 2}
    assert plugin.proactive_gate(now, state)[1] == "daily_limit"

    backoff = (now + timedelta(hours=2)).isoformat(timespec="seconds")
    state = {"backoff_until": backoff}
    assert plugin.proactive_gate(now, state)[1] == "backoff"


def test_proactive_question_picks_coarse_event():
    module = _load_plugin()
    items = [
        {"title": "我妈住院", "start_time": "2024-12-31T16:00:00+00:00", "time_precision": "year"},
        {"title": "换工作", "start_time": "2023-06-01T00:00:00+00:00", "time_precision": "day"},
    ]
    question = module.TreeRingPlugin.proactive_question(items)
    assert "我妈住院" in question and "哪个月" in question
    assert "最近过得怎么样" in module.TreeRingPlugin.proactive_question([])


def test_proactive_send_records_entry_with_idempotency_key(monkeypatch, tmp_path):
    module = _load_plugin()
    monkeypatch.setattr(module, "PROACTIVE_STATE_FILE", tmp_path / "state.json")

    class Sender:
        def __init__(self):
            self.sent = []

        async def send_message(self, umo, chain):
            self.sent.append((umo, chain))

    sender = Sender()
    plugin = module.TreeRingPlugin(
        sender,
        {
            "token": "t",
            "proactive_enabled": True,
            "proactive_session": "umo",
            "proactive_quiet_start": 0,
            "proactive_quiet_end": 0,
            "proactive_min_gap_hours": 0,
            "proactive_max_per_day": 3,
        },
    )
    recorded = []

    async def fake_request(method, path, payload=None, **kwargs):
        if method == "GET" and path.startswith("/api/v1/timeline"):
            items = [{"title": "我妈住院", "start_time": None, "time_precision": "unknown"}]
            return {"items": items}
        if method == "POST" and path == "/api/v1/entries":
            recorded.append(payload)
            return {"entry_id": "e1", "task_id": "t1", "status": "accepted"}
        return {}

    plugin._request = fake_request
    asyncio.run(plugin._maybe_proactive())

    assert sender.sent and sender.sent[0][0] == "umo"
    assert recorded, "主动提问应写入时间线"
    payload = recorded[0]
    assert payload["idempotency_key"].startswith("proactive:umo:")
    assert payload["metadata"]["kind"] == "proactive_message"
    assert "什么时候" in payload["content"]


def test_pick_proactive_question_prefers_chat_proactive(monkeypatch, tmp_path):
    module = _load_plugin()
    calls = []
    plugin = module.TreeRingPlugin(
        None, {"token": "t", "proactive_session": "umo", "base_url": "http://x"}
    )

    async def fake_request(method, path, payload=None, **kwargs):
        calls.append((method, path, payload))
        if method == "POST" and path == "/api/v1/chat/proactive":
            return {
                "greeting": "突然想起一件事。",
                "question": {"text": "去年搬家的那天，后来怎么样了？", "target": "after"},
            }
        raise AssertionError(f"不应回退到旧路径：{method} {path}")

    plugin._request = fake_request
    text = asyncio.run(plugin._pick_proactive_question())
    assert calls == [("POST", "/api/v1/chat/proactive", {"record": False})]
    assert "突然想起一件事。" in text
    assert "后来怎么样了" in text


def test_decline_word_triggers_backoff(monkeypatch, tmp_path):
    module = _load_plugin()
    state_file = tmp_path / "state.json"
    monkeypatch.setattr(module, "PROACTIVE_STATE_FILE", state_file)
    plugin = module.TreeRingPlugin(None, {"token": "t", "proactive_backoff_hours": 12})
    state_file.write_text(
        module.json.dumps(
            {"last_sent": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False
        ),
        encoding="utf-8",
    )
    plugin._note_decline("算了，不想聊了")
    saved = module.json.loads(state_file.read_text(encoding="utf-8"))
    assert "backoff_until" in saved
