"""进程内异步 Worker：202 之后在后台把 entry 抽取成 events。

阶段零：单进程 asyncio 队列 + 内存任务表；失败写入 pipeline_failures。
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING, Any

from app.ids import uuid7
from app.timeutil import now_iso, to_utc_iso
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
                created = await self._process_entry(entry_id)
                self._update(task_id, status="done", events_created=created)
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

    async def _process_entry(self, entry_id: str) -> int:
        row = self.db.conn.execute(
            "SELECT * FROM entries WHERE id = ? AND deleted_at IS NULL", (entry_id,)
        ).fetchone()
        if row is None:
            raise LookupError(f"entry 不存在: {entry_id}")

        times = await parse_time(self.provider, row["content"], row["created_at"])
        drafts = await extract_events(self.provider, row["content"], times)

        created = 0
        now = now_iso()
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
            created += 1
        self.db.conn.commit()
        return created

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
