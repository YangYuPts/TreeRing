"""进程内异步 Worker：202 之后在后台把 entry 抽取成 events / entities / 向量。

阶段零：单进程 asyncio 队列 + 内存任务表；失败写入 pipeline_failures。
向量化是缓存步骤（P7）：失败只记日志，不影响事件入库。
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING, Any

from app.ids import uuid7
from app.timeutil import now_iso, to_utc_iso
from models.vector import pack
from pipeline.extractor import extract_events, parse_time

if TYPE_CHECKING:
    from models.db import Database

log = logging.getLogger(__name__)


def _new_task_id() -> str:
    return "task_" + uuid7().replace("-", "")[:24]


def _norm_time(value: str | None) -> str | None:
    if not value:
        return value
    try:
        return to_utc_iso(value)
    except ValueError:
        return value


def _event_text(draft: dict) -> str:
    parts = [str(draft.get("title") or "").strip()]
    description = str(draft.get("description") or "").strip()
    if description:
        parts.append(description)
    return "\n".join(part for part in parts if part)


class PipelineWorker:
    def __init__(
        self,
        db: Database,
        provider: Any,
        *,
        concurrency: int = 2,
    ) -> None:
        self.db = db
        self.provider = provider
        self.concurrency = concurrency
        self.queue: asyncio.Queue[tuple[str, str]] = asyncio.Queue()
        self.tasks: dict[str, dict] = {}
        self._workers: list[asyncio.Task] = []

    def set_provider(self, provider: Any) -> None:
        """设置页保存后热切换 provider，无需重启进程。"""
        self.provider = provider

    async def start(self) -> None:
        for index in range(self.concurrency):
            self._workers.append(asyncio.create_task(self._loop(index)))

    async def stop(self) -> None:
        for task in self._workers:
            task.cancel()
        await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()

    def enqueue(self, entry_id: str) -> str:
        task_id = _new_task_id()
        self.tasks[task_id] = {
            "task_id": task_id,
            "entry_id": entry_id,
            "status": "queued",
            "events_created": 0,
            "entities_created": 0,
            "error": None,
        }
        self.queue.put_nowait((task_id, entry_id))
        return task_id

    def get_task(self, task_id: str) -> dict | None:
        return self.tasks.get(task_id)

    async def _loop(self, index: int) -> None:
        while True:
            task_id, entry_id = await self.queue.get()
            self._update(task_id, status="running")
            try:
                result = await self._process_entry(entry_id)
                self._update(task_id, status="done", **result)
            except Exception as exc:  # noqa: BLE001 - Worker 不能因单条失败退出
                log.exception("管道处理失败 entry=%s", entry_id)
                self._record_failure(entry_id, exc)
                self._update(task_id, status="failed", error=str(exc))
            finally:
                self.queue.task_done()

    def _update(self, task_id: str, **fields) -> None:
        task = self.tasks.get(task_id)
        if task is not None:
            task.update(fields)

    async def _process_entry(self, entry_id: str) -> dict:
        row = self.db.conn.execute(
            "SELECT * FROM entries WHERE id = ? AND deleted_at IS NULL", (entry_id,)
        ).fetchone()
        if row is None:
            raise LookupError(f"entry 不存在: {entry_id}")

        times = await parse_time(self.provider, row["content"], row["created_at"])
        drafts = await extract_events(self.provider, row["content"], times)

        created = 0
        entities_created = 0
        now = now_iso()
        event_texts: list[tuple[str, str]] = []
        for draft in drafts:
            time_candidate = draft.get("_time") or {}
            event_id = uuid7()
            self.db.conn.execute(
                "INSERT INTO events (id, title, description, start_time, end_time,"
                " time_precision, time_raw, location, status, confidence,"
                " created_at, updated_at, revision)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1)",
                (
                    event_id,
                    draft["title"],
                    draft.get("description"),
                    _norm_time(time_candidate.get("start_time")),
                    _norm_time(time_candidate.get("end_time")),
                    time_candidate.get("time_precision", "unknown"),
                    time_candidate.get("time_raw"),
                    draft.get("location"),
                    "active",
                    draft.get("confidence"),
                    now,
                    now,
                ),
            )
            self.db.conn.execute(
                "INSERT INTO event_entries (event_id, entry_id) VALUES (?, ?)",
                (event_id, entry_id),
            )
            entities_created += self._link_entities(
                event_id, draft.get("entities") or [], now
            )
            event_texts.append((event_id, _event_text(draft)))
            created += 1
        self.db.conn.commit()

        await self._embed_entry(entry_id, row["content"])
        for event_id, text in event_texts:
            await self._embed_event(event_id, text)
        return {"events_created": created, "entities_created": entities_created}

    def _link_entities(self, event_id: str, entities: list[dict], now: str) -> int:
        """按 (name, entity_type) 去重建实体并关联；返回新建实体数。"""
        created = 0
        for entity in entities:
            name = str(entity.get("name") or "").strip()
            if not name:
                continue
            entity_type = str(entity.get("entity_type") or "other")
            role = str(entity.get("role") or "participant")
            row = self.db.conn.execute(
                "SELECT id FROM entities WHERE name = ? AND entity_type = ? LIMIT 1",
                (name, entity_type),
            ).fetchone()
            if row is None:
                entity_id = uuid7()
                self.db.conn.execute(
                    "INSERT INTO entities (id, name, entity_type, aliases, description,"
                    " created_at) VALUES (?,?,?,?,?,?)",
                    (entity_id, name, entity_type, None, None, now),
                )
                created += 1
            else:
                entity_id = row["id"]
            self.db.conn.execute(
                "INSERT OR IGNORE INTO event_entities (event_id, entity_id, role)"
                " VALUES (?,?,?)",
                (event_id, entity_id, role),
            )
        return created

    async def _embed_entry(self, entry_id: str, content: str) -> None:
        if not self.db.vector_enabled:
            return
        try:
            vector = await self.provider.embed(content)
        except Exception:  # noqa: BLE001 - 向量是缓存，失败不影响主流程
            log.warning("entry 向量化失败 entry=%s", entry_id, exc_info=True)
            return
        try:
            self.db.conn.execute("DELETE FROM vec_entries WHERE entry_id = ?", (entry_id,))
            self.db.conn.execute(
                "INSERT INTO vec_entries (entry_id, embedding) VALUES (?, ?)",
                (entry_id, pack(vector)),
            )
            self.db.conn.commit()
        except Exception:  # noqa: BLE001
            log.warning("entry 向量写入失败 entry=%s", entry_id, exc_info=True)

    async def _embed_event(self, event_id: str, text: str) -> None:
        if not self.db.vector_enabled or not text:
            return
        try:
            vector = await self.provider.embed(text)
        except Exception:  # noqa: BLE001
            log.warning("event 向量化失败 event=%s", event_id, exc_info=True)
            return
        try:
            self.db.conn.execute("DELETE FROM vec_events WHERE event_id = ?", (event_id,))
            self.db.conn.execute(
                "INSERT INTO vec_events (event_id, embedding) VALUES (?, ?)",
                (event_id, pack(vector)),
            )
            self.db.conn.commit()
        except Exception:  # noqa: BLE001
            log.warning("event 向量写入失败 event=%s", event_id, exc_info=True)

    def _record_failure(self, entry_id: str, exc: Exception) -> None:
        try:
            self.db.conn.execute(
                "INSERT INTO pipeline_failures (id, entry_id, stage, error, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (uuid7(), entry_id, "extract", json.dumps(str(exc)), now_iso()),
            )
            self.db.conn.commit()
        except Exception:  # noqa: BLE001 - 记录失败不能再抛
            log.exception("写入 pipeline_failures 失败")
