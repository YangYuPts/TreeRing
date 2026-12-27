"""TreeRing × AstrBot：把聊天消息记进人生时间线。

两条通道：
- 指令：/记 <内容>、/查 <关键词>、/最近，普通私聊消息也会静默记录；
- 记忆桥：注册为「我会永远陪着你」(astrbot_plugin_private_companion) 的外部记忆
  provider，回复和主动联系前把时间线片段注入它的上下文；它的日记、梦境和主动
  消息也会写回 TreeRing。另外提供 LLM 工具，其他会用工具的插件也能检索/记录。

插件只调用 TreeRing 的 REST API，不做 AI 分析。
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import aiohttp
from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

DEFAULT_BASE = "http://127.0.0.1:8000"
WAIT_TASK_SECONDS = 10.0
COMMAND_PREFIXES = ("/记", "!记")
COMPANION_PLUGINS = ("astrbot_plugin_private_companion",)
MEMORY_API_VERSION = "companion.external-memory.v1"
PROVIDER_ID = "treering.memory"
BRIDGE_RETRY_SECONDS = 30.0
MAX_SEEN = 500
COARSE_PRECISIONS = ("unknown", "year", "month")
PROACTIVE_CHECK_SECONDS = 600.0
PROACTIVE_STATE_FILE = Path(__file__).resolve().parent / "proactive_state.json"
DECLINE_WORDS = ("不想聊", "不想说", "算了", "别问了", "以后再说", "不说了", "没意思")


def _fmt_time(value: str | None, precision: str | None) -> str:
    """按精度截断 ISO 时间，未知就标出来。"""
    if not value:
        return "时间未知"
    if precision == "year":
        return value[:4]
    if precision == "month":
        return value[:7]
    return value[:10]


@register(
    "treering",
    "YangYuPts",
    "把消息记进 TreeRing 人生时间线，并接入陪伴插件做记忆与主动提问",
    "0.2.0",
)
class TreeRingPlugin(Star):
    """TreeRing 的记录、检索与记忆桥。"""

    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config
        self._companion_api: Any = None
        self._registration: Any = None
        self._bridge_task: asyncio.Task | None = None
        self._proactive_task: asyncio.Task | None = None
        self._seen_memory: set[str] = set()

    # ---- 每次现读配置，面板改完 reload 即可生效 ----

    @property
    def base_url(self) -> str:
        return str(self.config.get("base_url") or DEFAULT_BASE).rstrip("/")

    @property
    def token(self) -> str:
        return str(self.config.get("token") or "")

    @property
    def record_all(self) -> bool:
        return bool(self.config.get("record_all", True))

    @property
    def record_group(self) -> bool:
        return bool(self.config.get("record_group", False))

    @property
    def bridge_enabled(self) -> bool:
        return bool(self.config.get("enable_memory_bridge", True))

    @property
    def tools_enabled(self) -> bool:
        return bool(self.config.get("enable_tools", True))

    @property
    def proactive_enabled(self) -> bool:
        return bool(self.config.get("proactive_enabled", False))

    @property
    def proactive_session(self) -> str:
        return str(self.config.get("proactive_session") or "").strip()

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }

    @staticmethod
    def _group_id(event: AstrMessageEvent) -> str:
        getter = getattr(event, "get_group_id", None)
        return str(getter() or "") if callable(getter) else ""

    async def _request(
        self, method: str, path: str, payload: dict | None = None, timeout: float | None = None
    ) -> dict:
        if not self.token:
            raise RuntimeError("还没有配置 TreeRing 的 AUTH_TOKEN")
        limit = timeout if timeout is not None else float(self.config.get("timeout", 15) or 15)
        client_timeout = aiohttp.ClientTimeout(total=limit)
        url = f"{self.base_url}{path}"
        async with (
            aiohttp.ClientSession(timeout=client_timeout) as session,
            session.request(
                method, url, json=payload, headers=self._headers()
            ) as resp,
        ):
            text = await resp.text()
            if resp.status >= 400:
                raise RuntimeError(f"TreeRing 返回 {resp.status}：{text[:200]}")
            return json.loads(text) if text else {}

    # ---- 记忆桥：注册为陪伴插件的外部记忆 provider ----

    async def initialize(self) -> None:
        self._start_bridge_loop()
        self._start_proactive_loop()

    def _start_bridge_loop(self) -> None:
        """有 context 才启动后台重连循环；测试里直接构造插件时跳过。"""
        if not self.bridge_enabled or not getattr(self.context, "get_all_stars", None):
            return
        if self._bridge_task is not None and not self._bridge_task.done():
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._bridge_task = loop.create_task(self._bridge_forever())

    async def _bridge_forever(self) -> None:
        while True:
            try:
                await self._connect_bridge()
            except Exception as exc:  # noqa: BLE001
                logger.warning("TreeRing 连接陪伴插件失败：%s", exc)
            await asyncio.sleep(BRIDGE_RETRY_SECONDS)

    def _find_companion_api(self) -> Any:
        getter = getattr(self.context, "get_all_stars", None)
        if not callable(getter):
            return None
        try:
            stars = getter()
        except Exception:  # noqa: BLE001
            return None
        if asyncio.iscoroutine(stars):  # 文档里的接口是同步的
            return None
        for star in stars or []:
            names = (
                str(getattr(star, "root_dir_name", "") or ""),
                str(getattr(star, "name", "") or ""),
            )
            if not any(name in COMPANION_PLUGINS for name in names):
                continue
            if not getattr(star, "activated", True):
                continue
            api = getattr(getattr(star, "star_cls", None), "extension_api", None)
            if getattr(api, "memory_provider_api_version", None) != MEMORY_API_VERSION:
                continue
            return api
        return None

    async def _connect_bridge(self) -> bool:
        if not self.bridge_enabled:
            return False
        api = self._find_companion_api()
        if api is None:
            self._companion_api = None
            self._registration = None
            return False
        if api is self._companion_api and self._registration is not None:
            return True
        old_api = self._companion_api
        if old_api is not None and self._registration is not None:
            with contextlib.suppress(Exception):
                old_api.unregister_memory_provider(self._registration)
        self._companion_api = api
        result = api.register_memory_provider(
            PROVIDER_ID,
            plugin=self,
            display_name="TreeRing 人生时间线",
            read=self.memory_read,
            write=self.memory_write,
            is_active=self._bridge_active,
            priority=int(self.config.get("bridge_priority", 0) or 0),
            timeout_seconds=float(self.config.get("bridge_timeout", 5) or 5),
        )
        self._registration = await result if asyncio.iscoroutine(result) else result
        logger.info("TreeRing 已注册为陪伴插件的外部记忆 provider")
        return True

    def _bridge_active(self) -> bool:
        return self.bridge_enabled and bool(self.token)

    async def _unregister_bridge(self) -> None:
        api = self._companion_api
        registration = self._registration
        if api is not None and registration is not None:
            with contextlib.suppress(Exception):
                api.unregister_memory_provider(registration)
        self._companion_api = None
        self._registration = None

    async def terminate(self) -> None:
        for task in (self._bridge_task, self._proactive_task):
            if task is not None:
                task.cancel()
        self._bridge_task = None
        self._proactive_task = None
        await self._unregister_bridge()

    # ---- 外部记忆回调 ----

    async def memory_read(self, request: dict) -> dict:
        """陪伴插件在回复/主动联系前调用：返回和这句话相关的时间线片段。"""
        if not self.token:
            return {"items": []}
        query = str(request.get("query") or "").strip()
        limit = max(1, min(int(request.get("limit") or 6), 8))
        max_chars = max(200, int(request.get("max_chars") or 2400))
        items: list[dict] = []
        if query:
            items.extend(await self._memory_from_search(query, limit))
        if len(items) < min(limit, 3):
            items.extend(await self._memory_from_timeline(limit - len(items)))
        if len(items) < limit:
            items.extend(await self._memory_gaps(limit - len(items)))
        return {"items": self._trim_items(items, limit, max_chars)}

    async def _memory_from_search(self, query: str, limit: int) -> list[dict]:
        try:
            data = await self._request(
                "POST", "/api/v1/search/semantic", {"query": query, "limit": limit}, timeout=4
            )
        except Exception:  # noqa: BLE001
            return []
        items = []
        for item in data.get("items") or []:
            if item.get("kind") != "event" or not item.get("id"):
                continue
            items.append(
                {
                    "id": f"event:{item['id']}",
                    "content": self._event_line(
                        item.get("title") or "",
                        item.get("start_time"),
                        item.get("time_precision"),
                    ),
                    "occurred_at": item.get("start_time") or None,
                    "source": "treering",
                }
            )
        return items[:limit]

    async def _memory_from_timeline(self, limit: int) -> list[dict]:
        if limit <= 0:
            return []
        try:
            data = await self._request("GET", f"/api/v1/timeline?limit={limit}", timeout=4)
        except Exception:  # noqa: BLE001
            return []
        items = []
        for item in data.get("items") or []:
            if not item.get("event_id"):
                continue
            items.append(
                {
                    "id": f"event:{item['event_id']}",
                    "content": self._event_line(
                        item.get("title") or "",
                        item.get("start_time"),
                        item.get("time_precision"),
                    ),
                    "occurred_at": item.get("start_time") or None,
                    "source": "treering",
                }
            )
        return items[:limit]

    async def _memory_gaps(self, limit: int) -> list[dict]:
        """把时间不精确的近期经历做成「可以追问」的线索，喂给主动联系。"""
        if limit <= 0:
            return []
        try:
            data = await self._request("GET", "/api/v1/timeline?limit=8", timeout=4)
        except Exception:  # noqa: BLE001
            return []
        items = []
        for item in data.get("items") or []:
            precision = item.get("time_precision") or "unknown"
            if precision not in COARSE_PRECISIONS or not item.get("event_id"):
                continue
            when = _fmt_time(item.get("start_time"), precision)
            title = item.get("title") or ""
            items.append(
                {
                    "id": f"gap:{item['event_id']}",
                    "content": (
                        f"{when}｜{title}：时间只记到大概，"
                        "可以顺口问问具体是哪天、在哪里、当时还有谁"
                    ),
                    "occurred_at": None,
                    "source": "treering-gap",
                }
            )
            if len(items) >= limit:
                break
        return items

    @staticmethod
    def _event_line(title: str, start_time: str | None, precision: str | None) -> str:
        when = _fmt_time(start_time, precision)
        return f"{when}｜{title}" if title else when

    @staticmethod
    def _trim_items(items: list[dict], limit: int, max_chars: int) -> list[dict]:
        result: list[dict] = []
        used = 0
        for item in items:
            text = str(item.get("content") or "")
            if not text.strip():
                continue
            size = len(text)
            if used + size > max_chars:
                continue
            result.append(item)
            used += size
            if len(result) >= limit:
                break
        return result

    async def memory_write(self, record: dict) -> str | None:
        """陪伴插件把日记、梦境、主动消息写回 TreeRing。"""
        memory_id = str(record.get("memory_id") or "")
        if memory_id and memory_id in self._seen_memory:
            return memory_id
        content = str(record.get("content") or "").strip()
        if not content:
            return None
        metadata = {
            "kind": record.get("kind"),
            "memory_id": memory_id,
            "source_plugin": record.get("source_plugin"),
            "occurred_at": record.get("occurred_at"),
            "tags": record.get("tags"),
            "scope": record.get("scope"),
            "confidence": record.get("confidence"),
        }
        try:
            await self._request(
                "POST",
                "/api/v1/entries",
                {"content": content, "source_channel": "astrbot", "metadata": metadata},
                timeout=6,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("TreeRing 写入陪伴记录失败：%s", exc)
            return None
        if memory_id:
            self._seen_memory.add(memory_id)
            if len(self._seen_memory) > MAX_SEEN:
                self._seen_memory = set(list(self._seen_memory)[-MAX_SEEN:])
        return memory_id or content[:32]


    # ---- 主动提问：限频、免打扰、拒绝退避、只对授权会话 ----

    def _start_proactive_loop(self) -> None:
        if not self.proactive_enabled or not self.proactive_session or not self.token:
            return
        if self._proactive_task is not None and not self._proactive_task.done():
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._proactive_task = loop.create_task(self._proactive_forever())

    async def _proactive_forever(self) -> None:
        while True:
            try:
                await self._maybe_proactive()
            except Exception as exc:  # noqa: BLE001
                logger.warning("TreeRing 主动提问失败：%s", exc)
            await asyncio.sleep(PROACTIVE_CHECK_SECONDS)

    def _load_state(self) -> dict:
        try:
            return json.loads(PROACTIVE_STATE_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_state(self, state: dict) -> None:
        try:
            PROACTIVE_STATE_FILE.write_text(
                json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError as exc:  # noqa: BLE001
            logger.warning("TreeRing 主动提问状态保存失败：%s", exc)

    def proactive_gate(self, now: datetime, state: dict) -> tuple[bool, str]:
        """判断此刻能不能主动开口；返回 (是否发送, 原因)。"""
        if not self.proactive_enabled:
            return False, "disabled"
        if not self.proactive_session:
            return False, "no_session"
        if not self.token:
            return False, "no_token"
        start = int(self.config.get("proactive_quiet_start", 22) or 0)
        end = int(self.config.get("proactive_quiet_end", 8) or 0)
        hour = now.hour
        quiet = hour >= start or hour < end if start > end else start <= hour < end
        if quiet:
            return False, "quiet_hours"

        today = now.date().isoformat()
        if state.get("day") != today:
            state["day"] = today
            state["count"] = 0
        max_per_day = max(1, int(self.config.get("proactive_max_per_day", 2) or 2))
        if int(state.get("count") or 0) >= max_per_day:
            return False, "daily_limit"

        try:
            backoff = datetime.fromisoformat(str(state.get("backoff_until") or ""))
        except ValueError:
            backoff = None
        if backoff is not None and now < backoff:
            return False, "backoff"

        try:
            last = datetime.fromisoformat(str(state.get("last_sent") or ""))
        except ValueError:
            last = None
        min_gap = float(self.config.get("proactive_min_gap_hours", 6) or 0)
        if last is not None and now - last < timedelta(hours=min_gap):
            return False, "min_gap"
        return True, "ok"

    async def _maybe_proactive(self) -> None:
        state = self._load_state()
        now = datetime.now()
        allowed, reason = self.proactive_gate(now, state)
        if not allowed:
            self._save_state(state)
            return
        question = await self._pick_proactive_question()
        await self._send_proactive(question)
        state["last_sent"] = now.isoformat(timespec="seconds")
        state["day"] = now.date().isoformat()
        state["count"] = int(state.get("count") or 0) + 1
        self._save_state(state)
        await self._record_proactive(question, state["count"])

    async def _pick_proactive_question(self) -> str:
        """优先用 TreeRing 的阶段二方向选择（/chat/proactive），失败回退时间线规则。"""
        try:
            data = await self._request(
                "POST", "/api/v1/chat/proactive", {"record": False}, timeout=8
            )
            greeting = str(data.get("greeting") or "").strip()
            question = data.get("question")
            text = ""
            if isinstance(question, dict):
                text = str(question.get("text") or "").strip()
            message = "\n".join(part for part in (greeting, text) if part)
            if message:
                return message
        except Exception:  # noqa: BLE001
            logger.info("chat/proactive 不可用，回退到时间线挑选", exc_info=True)
        try:
            data = await self._request("GET", "/api/v1/timeline?limit=10", timeout=5)
        except Exception:  # noqa: BLE001
            data = {}
        return self.proactive_question(data.get("items") or [])

    @staticmethod
    def proactive_question(items: list[dict]) -> str:
        """挑一件近期、时间只记到大概的事来问；没有就问最近过得怎么样。"""
        for item in items:
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            precision = item.get("time_precision") or "unknown"
            if not item.get("start_time"):
                return f"想起你提过「{title}」，这件事大概发生在什么时候？"
            if precision in COARSE_PRECISIONS:
                return f"想起你提过「{title}」，后来还记得是哪个月吗？"
        return "好像有一阵子没记下什么了，最近过得怎么样？"

    async def _send_proactive(self, text: str) -> None:
        umo = self.proactive_session
        chain: Any = text
        try:
            from astrbot.api.message_components import MessageChain  # noqa: PLC0415

            with contextlib.suppress(Exception):
                chain = MessageChain().message(text)
        except ImportError:
            pass
        await self.context.send_message(umo, chain)

    async def _record_proactive(self, text: str, slot: int) -> None:
        """把主动问题记进时间线，幂等 key 防止重试时重复记录。"""
        if not self.token:
            return
        key = f"proactive:{self.proactive_session}:{datetime.now().date().isoformat()}:{slot}"
        payload = {
            "content": text,
            "source_channel": "astrbot",
            "idempotency_key": key,
            "metadata": {"kind": "proactive_message", "session": self.proactive_session},
        }
        with contextlib.suppress(Exception):
            await self._request("POST", "/api/v1/entries", payload, timeout=6)

    @staticmethod
    def is_decline(text: str) -> bool:
        return any(word in text for word in DECLINE_WORDS)

    # ---- 指令 ----

    async def _record(self, content: str) -> str:
        data = await self._request(
            "POST",
            "/api/v1/entries",
            {"content": content, "source_channel": "astrbot"},
        )
        task_id = data.get("task_id")
        done = await self._wait_task(task_id) if task_id else {}
        if done.get("status") == "failed":
            return "已记下，但这次抽取失败了，可以到网页里补一下。"
        created = int(done.get("events_created") or 0)
        if created:
            return f"已记下，整理出 {created} 个事件。"
        return "已记下。"

    async def _wait_task(self, task_id: str) -> dict:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + WAIT_TASK_SECONDS
        while loop.time() < deadline:
            data = await self._request("GET", f"/api/v1/tasks/{task_id}")
            if data.get("status") in ("done", "failed"):
                return data
            await asyncio.sleep(0.6)
        return {"status": "pending"}

    async def _search(self, query: str) -> str:
        limit = int(self.config.get("search_limit", 5) or 5)
        data = await self._request(
            "POST",
            "/api/v1/search/semantic",
            {"query": query, "limit": limit},
        )
        items = data.get("items") or []
        if not items:
            return f"「{query}」没找到相关的记录。"
        lines = [f"「{query}」找到 {len(items)} 条："]
        for index, item in enumerate(items[:limit], 1):
            kind = "事件" if item.get("kind") == "event" else "记录"
            title = item.get("title") or str(item.get("content") or "")[:40]
            when = _fmt_time(item.get("start_time"), item.get("time_precision"))
            lines.append(f"{index}. [{kind}] {when} {title}")
        return "\n".join(lines)

    async def _recent(self) -> str:
        data = await self._request("GET", "/api/v1/timeline?limit=10")
        items = data.get("items") or []
        if not items:
            return "时间线还是空的，先记一条吧。"
        lines = ["最近的记录："]
        for item in items:
            when = _fmt_time(item.get("start_time"), item.get("time_precision"))
            title = item.get("title") or ""
            lines.append(f"- {when} {title}".rstrip())
        return "\n".join(lines)

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def on_message(self, event: AstrMessageEvent):
        self._start_bridge_loop()
        text = str(getattr(event, "message_str", "") or "").strip()
        if not text:
            return
        try:
            self._note_decline(text)
            if text.startswith(COMMAND_PREFIXES):
                event.stop_event()
                content = text[2:].strip()
                if not content:
                    yield event.plain_result("用法：/记 今天干了什么")
                    return
                yield event.plain_result(await self._record(content))
            elif text.startswith("/查"):
                event.stop_event()
                query = text[2:].strip()
                if not query:
                    yield event.plain_result("用法：/查 关键词")
                    return
                yield event.plain_result(await self._search(query))
            elif text.startswith("/最近"):
                event.stop_event()
                yield event.plain_result(await self._recent())
            elif text.startswith("/桥接"):
                event.stop_event()
                yield event.plain_result(self._bridge_status())
            elif (
                self.record_all
                and not text.startswith("/")
                and (self.record_group or not self._group_id(event))
            ):
                # 静默记录，不打断 AstrBot 自己的对话
                await self._record(text)
        except Exception as exc:  # noqa: BLE001
            logger.error("TreeRing 插件出错：%s", exc)
            yield event.plain_result(f"TreeRing 出错了：{exc}")

    def _bridge_status(self) -> str:
        if not self.bridge_enabled:
            return "记忆桥已在配置里关闭。"
        if self._registration is None:
            return "还没有连上「我会永远陪着你」：确认它已安装并启用，然后稍等 30 秒再试。"
        return "已连上「我会永远陪你」，回复和主动联系会带上你的时间线。"


    def _note_decline(self, text: str) -> None:
        """用户刚被主动问过就不想聊：进入退避，过一阵再试。"""
        if not self.is_decline(text):
            return
        state = self._load_state()
        try:
            last = datetime.fromisoformat(str(state.get("last_sent") or ""))
        except ValueError:
            return
        if datetime.now() - last > timedelta(hours=6):
            return
        hours = float(self.config.get("proactive_backoff_hours", 48) or 0)
        state["backoff_until"] = (datetime.now() + timedelta(hours=hours)).isoformat(
            timespec="seconds"
        )
        self._save_state(state)

    # ---- LLM 工具：让其他会用工具的插件也能检索/记录 ----

    @filter.llm_tool(name="treering_search_timeline")
    async def tool_search_timeline(self, event: AstrMessageEvent, query: str) -> str:
        """检索用户的人生时间线。当用户提到过去的经历、想回忆某段日子，或需要了解用户的过去时使用。

        Args:
            query(string): 检索词，比如「住院」「大学」「第一份工作」
        """
        if not self.tools_enabled:
            return "时间线工具已关闭。"
        return await self._search(query)

    @filter.llm_tool(name="treering_remember")
    async def tool_remember(self, event: AstrMessageEvent, content: str) -> str:
        """把用户刚说的一段个人经历写进人生时间线。只在用户讲述自己的经历、回忆时调用。

        Args:
            content(string): 用户的原话，或整理后的一句话
        """
        if not self.tools_enabled:
            return "时间线工具已关闭。"
        return await self._record(content)
