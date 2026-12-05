"""TreeRing × AstrBot：把聊天消息记进人生时间线。

插件只负责调用 TreeRing 的 REST API，不做 AI 分析：
- /记 <内容>：写入一条原始记录，等抽取完成回执；
- /查 <关键词>：语义检索时间线；
- /最近：最近 10 条事件；
- 普通消息：默认也自动记录（可在配置里关闭），但不会打断 AstrBot 自己的对话。
"""

from __future__ import annotations

import asyncio
import json

import aiohttp
from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

DEFAULT_BASE = "http://127.0.0.1:8000"
WAIT_TASK_SECONDS = 10.0
COMMAND_PREFIXES = ("/记", "!记")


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
    "把消息记进 TreeRing 人生时间线，并支持语义查询",
    "0.1.0",
)
class TreeRingPlugin(Star):
    """TreeRing 的记录与检索入口。"""

    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config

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
        self, method: str, path: str, payload: dict | None = None
    ) -> dict:
        if not self.token:
            raise RuntimeError("还没有配置 TreeRing 的 AUTH_TOKEN")
        timeout = float(self.config.get("timeout", 15) or 15)
        client_timeout = aiohttp.ClientTimeout(total=timeout)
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
        text = str(getattr(event, "message_str", "") or "").strip()
        if not text:
            return
        try:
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
