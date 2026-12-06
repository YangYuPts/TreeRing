"""进程内异步 Worker：202 之后在后台把 entry 抽取成 events / entities / 向量。

P0 约束：
- 单写者：所有写事务经 ``Database.lock`` + ``BEGIN IMMEDIATE`` 串行化；
- 任务持久化：``pipeline_jobs`` 表记录状态，重启后 running → queued；
- 失败按指数退避重试，超过上限标 failed，可手动重试；
- 核心写入（events/event_entries/event_entities/chapters）一个事务；
- 派生步骤（merge/embed/links/followup）幂等，失败让任务重试，避免半成品。
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from app import chapters
from app.ids import uuid7
from app.timeutil import DEFAULT_TZ, now_iso, to_utc_iso
from models.vector import pack
from pipeline import followup, links, merge
from pipeline.extractor import extract_events, parse_time

if TYPE_CHECKING:
    from models.db import Database

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
RETRY_BASE_SECONDS = 5
RETRY_MAX_SECONDS = 300
RETRY_POLL_SECONDS = 5


def _new_task_id() -> str:
    return "task_" + uuid7().replace("-", "")[:24]


def _retry_at(attempts: int) -> str:
    delay = min(RETRY_MAX_SECONDS, RETRY_BASE_SECONDS * (2 ** max(0, attempts - 1)))
    moment = datetime.now(UTC) + timedelta(seconds=delay)
    return moment.isoformat(timespec="seconds")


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
        tz_name: str = DEFAULT_TZ,
    ) -> None:
        self.db = db
        self.provider = provider
        self.concurrency = concurrency
        self.tz_name = tz_name
        self.queue: asyncio.Queue[str] = asyncio.Queue()
        self._workers: list[asyncio.Task] = []
        self._poller: asyncio.Task | None = None

    def set_provider(self, provider: Any) -> None:
        """设置页保存后热切换 provider，无需重启进程。"""
        self.provider = provider

    def set_timezone(self, tz_name: str) -> None:
        self.tz_name = tz_name

    # --- 生命周期 ---
    async def start(self) -> None:
        with self.db.write(immediate=True) as conn:
            conn.execute(
                "UPDATE pipeline_jobs SET status = 'queued', updated_at = ?"
                " WHERE status = 'running'",
                (now_iso(),),
            )
        for job_id in self._due_jobs():
            self.queue.put_nowait(job_id)
        for index in range(self.concurrency):
            self._workers.append(asyncio.create_task(self._loop(index)))
        self._poller = asyncio.create_task(self._poll())

    async def stop(self) -> None:
        tasks = [*self._workers]
        if self._poller is not None:
            tasks.append(self._poller)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._workers.clear()
        self._poller = None

    def _due_jobs(self) -> list[str]:
        now = now_iso()
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT id FROM pipeline_jobs WHERE status = 'queued'"
                " AND (next_retry_at IS NULL OR next_retry_at <= ?)"
                " ORDER BY created_at LIMIT 100",
                (now,),
            ).fetchall()
        return [row["id"] for row in rows]

    async def _poll(self) -> None:
        while True:
            await asyncio.sleep(RETRY_POLL_SECONDS)
            for job_id in self._due_jobs():
                self.queue.put_nowait(job_id)

    # --- 任务入口 ---
    def enqueue(self, entry_id: str, task_id: str | None = None) -> str:
        task_id = task_id or _new_task_id()
        now = now_iso()
        with self.db.write(immediate=True) as conn:
            conn.execute(
                "INSERT OR IGNORE INTO pipeline_jobs (id, entry_id, status, attempts,"
                " created_at, updated_at) VALUES (?,?,?,?,?,?)",
                (task_id, entry_id, "queued", 0, now, now),
            )
        self.queue.put_nowait(task_id)
        return task_id

    def retry(self, task_id: str) -> dict | None:
        """手动重试：重置为 queued 并立即入队。"""
        with self.db.write(immediate=True) as conn:
            row = conn.execute(
                "SELECT id FROM pipeline_jobs WHERE id = ?", (task_id,)
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE pipeline_jobs SET status = 'queued', next_retry_at = NULL,"
                " last_error = NULL, updated_at = ? WHERE id = ?",
                (now_iso(), task_id),
            )
        self.queue.put_nowait(task_id)
        return self.get_task(task_id)

    def get_task(self, task_id: str) -> dict | None:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM pipeline_jobs WHERE id = ?", (task_id,)
            ).fetchone()
        if row is None:
            return None
        return {
            "task_id": row["id"],
            "entry_id": row["entry_id"],
            "status": row["status"],
            "attempts": row["attempts"],
            "events_created": row["events_created"],
            "entities_created": row["entities_created"],
            "merged": row["merged_count"],
            "followup_id": row["followup_id"],
            "error": row["last_error"],
            "next_retry_at": row["next_retry_at"],
        }

    # --- 执行 ---
    async def _loop(self, index: int) -> None:
        while True:
            task_id = await self.queue.get()
            try:
                await self._run(task_id)
            finally:
                self.queue.task_done()

    async def _run(self, task_id: str) -> None:
        with self.db.write(immediate=True) as conn:
            cursor = conn.execute(
                "UPDATE pipeline_jobs SET status = 'running', attempts = attempts + 1,"
                " updated_at = ? WHERE id = ? AND status = 'queued'",
                (now_iso(), task_id),
            )
            claimed = cursor.rowcount == 1
        if not claimed:
            return
        job = self.get_task(task_id)
        if job is None:
            return
        try:
            result = await self._process_entry(job["entry_id"])
        except Exception as exc:  # noqa: BLE001 - Worker 不能因单条失败退出
            log.exception("管道处理失败 entry=%s", job["entry_id"])
            self._fail(task_id, job["entry_id"], exc)
        else:
            self._finish(task_id, result)

    def _finish(self, task_id: str, result: dict) -> None:
        with self.db.write(immediate=True) as conn:
            conn.execute(
                "UPDATE pipeline_jobs SET status = 'done', last_error = NULL,"
                " next_retry_at = NULL, events_created = ?, entities_created = ?,"
                " merged_count = ?, followup_id = ?, updated_at = ? WHERE id = ?",
                (
                    result.get("events_created", 0),
                    result.get("entities_created", 0),
                    result.get("merged", 0),
                    result.get("followup_id"),
                    now_iso(),
                    task_id,
                ),
            )

    def _fail(self, task_id: str, entry_id: str, exc: Exception) -> None:
        job = self.get_task(task_id) or {}
        attempts = int(job.get("attempts") or 1)
        status = "queued" if attempts < MAX_ATTEMPTS else "failed"
        with self.db.write(immediate=True) as conn:
            conn.execute(
                "UPDATE pipeline_jobs SET status = ?, last_error = ?,"
                " next_retry_at = ?, updated_at = ? WHERE id = ?",
                (
                    status,
                    str(exc)[:500],
                    _retry_at(attempts) if status == "queued" else None,
                    now_iso(),
                    task_id,
                ),
            )
            conn.execute(
                "INSERT INTO pipeline_failures (id, entry_id, stage, error, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (
                    uuid7(),
                    entry_id,
                    "pipeline",
                    json.dumps(str(exc)[:500]),
                    now_iso(),
                ),
            )

    # --- 主流程 ---
    async def _process_entry(self, entry_id: str) -> dict:
        entry = self._load_entry(entry_id)
        if entry is None:
            raise LookupError(f"entry 不存在: {entry_id}")

        existing = self._event_ids(entry_id)
        created = 0
        entities_created = 0
        if not existing:
            times = await parse_time(self.provider, entry["content"], entry["created_at"])
            drafts = await extract_events(self.provider, entry["content"], times)
            created, entities_created = self._insert_events(entry_id, drafts)

        events = self._event_summaries(entry_id)
        merged_ids, merged = await self._merge_into_context(entry, events)
        await self._embed_entry(entry_id, entry["content"])
        for event in events:
            if event["id"] in merged_ids:
                continue
            await self._embed_event(event["id"], event["text"])
        remaining = [event for event in events if event["id"] not in merged_ids]
        await self._propose_links(remaining, {event["id"] for event in remaining})
        followup_id = await self._start_followup(entry, [e["id"] for e in remaining])
        return {
            "events_created": created,
            "entities_created": entities_created,
            "merged": len(merged),
            "followup_id": followup_id,
        }

    def _load_entry(self, entry_id: str):
        with self.db.read() as conn:
            return conn.execute(
                "SELECT * FROM entries WHERE id = ? AND deleted_at IS NULL",
                (entry_id,),
            ).fetchone()

    def _event_ids(self, entry_id: str) -> list[str]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT ee.event_id FROM event_entries ee"
                " JOIN events e ON e.id = ee.event_id"
                " WHERE ee.entry_id = ? AND e.status NOT IN ('deleted', 'merged')",
                (entry_id,),
            ).fetchall()
        return [row["event_id"] for row in rows]

    def _event_summaries(self, entry_id: str) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT e.id, e.title, e.description, e.start_time, e.status"
                " FROM events e JOIN event_entries ee ON ee.event_id = e.id"
                " WHERE ee.entry_id = ? AND e.status NOT IN ('deleted', 'merged')",
                (entry_id,),
            ).fetchall()
            result = []
            for row in rows:
                entities = [
                    {"name": item["name"], "entity_type": item["entity_type"]}
                    for item in conn.execute(
                        "SELECT en.name, en.entity_type FROM event_entities ee"
                        " JOIN entities en ON en.id = ee.entity_id"
                        " WHERE ee.event_id = ?",
                        (row["id"],),
                    ).fetchall()
                ]
                result.append(
                    {
                        "id": row["id"],
                        "title": row["title"],
                        "start_time": row["start_time"],
                        "entities": entities,
                        "text": _event_text(
                            {"title": row["title"], "description": row["description"]}
                        ),
                    }
                )
        return result

    def _insert_events(self, entry_id: str, drafts: list[dict]) -> tuple[int, int]:
        """核心写入一个事务：事件、来源、实体、章节，失败整体回滚。"""
        now = now_iso()
        created = 0
        entities_created = 0
        with self.db.write(immediate=True) as conn:
            if conn.execute(
                "SELECT 1 FROM event_entries WHERE entry_id = ? LIMIT 1", (entry_id,)
            ).fetchone():
                return 0, 0
            for draft in drafts:
                time_candidate = draft.get("_time") or {}
                event_id = uuid7()
                start_time = _norm_time(time_candidate.get("start_time"))
                precision = time_candidate.get("time_precision", "unknown")
                conn.execute(
                    "INSERT INTO events (id, title, description, start_time, end_time,"
                    " time_precision, time_raw, location, status, confidence,"
                    " created_at, updated_at, revision)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1)",
                    (
                        event_id,
                        draft["title"],
                        draft.get("description"),
                        start_time,
                        _norm_time(time_candidate.get("end_time")),
                        precision,
                        time_candidate.get("time_raw"),
                        draft.get("location"),
                        "active",
                        draft.get("confidence"),
                        now,
                        now,
                    ),
                )
                conn.execute(
                    "INSERT INTO event_entries (event_id, entry_id) VALUES (?, ?)",
                    (event_id, entry_id),
                )
                entities = draft.get("entities") or []
                entities_created += self._link_entities(conn, event_id, entities, now)
                chapters.assign(
                    conn,
                    event_id,
                    start_time,
                    precision,
                    entities,
                    tz_name=self.tz_name,
                    now=now,
                )
                created += 1
        return created, entities_created

    def _link_entities(
        self,
        conn: Any,
        event_id: str,
        entities: list[dict],
        now: str,
    ) -> int:
        """按 (name, entity_type) 去重建实体并关联；返回新建实体数。"""
        created = 0
        for entity in entities:
            name = str(entity.get("name") or "").strip()
            if not name:
                continue
            entity_type = str(entity.get("entity_type") or "other")
            role = str(entity.get("role") or "participant")
            row = conn.execute(
                "SELECT id FROM entities WHERE name = ? AND entity_type = ? LIMIT 1",
                (name, entity_type),
            ).fetchone()
            if row is None:
                entity_id = uuid7()
                conn.execute(
                    "INSERT INTO entities (id, name, entity_type, aliases, description,"
                    " created_at) VALUES (?,?,?,?,?,?)",
                    (entity_id, name, entity_type, None, None, now),
                )
                created += 1
            else:
                entity_id = row["id"]
            conn.execute(
                "INSERT OR IGNORE INTO event_entities (event_id, entity_id, role)"
                " VALUES (?,?,?)",
                (event_id, entity_id, role),
            )
        return created

    async def _embed_entry(self, entry_id: str, content: str) -> None:
        if not self.db.vector_enabled:
            return
        vector = await self.provider.embed(content)
        with self.db.write(immediate=True) as conn:
            conn.execute("DELETE FROM vec_entries WHERE entry_id = ?", (entry_id,))
            conn.execute(
                "INSERT INTO vec_entries (entry_id, embedding) VALUES (?, ?)",
                (entry_id, pack(vector)),
            )

    async def _embed_event(self, event_id: str, text: str) -> None:
        if not self.db.vector_enabled or not text:
            return
        vector = await self.provider.embed(text)
        with self.db.write(immediate=True) as conn:
            conn.execute("DELETE FROM vec_events WHERE event_id = ?", (event_id,))
            conn.execute(
                "INSERT INTO vec_events (event_id, embedding) VALUES (?, ?)",
                (event_id, pack(vector)),
            )

    async def _propose_links(
        self, new_events: list[dict], new_ids: set[str]
    ) -> None:
        """AI 提议事件间关联（status=proposed，用户确认后才算数）。"""
        if not new_events:
            return
        with self.db.read() as conn:
            recent = followup.recent_events(conn, new_ids, limit=10)
            if not recent:
                return
            existing = {
                (row["from_event_id"], row["to_event_id"], row["relation_type"])
                for row in conn.execute(
                    "SELECT from_event_id, to_event_id, relation_type FROM timeline_links"
                ).fetchall()
            }
        proposals = await links.propose(self.provider, new_events, recent, existing)
        if not proposals:
            return
        now = now_iso()
        with self.db.write(immediate=True) as conn:
            for proposal in proposals:
                conn.execute(
                    "INSERT INTO timeline_links (id, from_event_id, to_event_id,"
                    " relation_type, description, evidence, confidence, status,"
                    " created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (
                        uuid7(),
                        proposal["from_event_id"],
                        proposal["to_event_id"],
                        proposal["relation"],
                        None,
                        proposal["evidence"],
                        proposal["confidence"],
                        "proposed",
                        "ai",
                        now,
                    ),
                )

    async def _merge_into_context(
        self, entry, new_events: list[dict]
    ) -> tuple[set[str], list[dict]]:
        """把追问回答补回原事件（只在有 session_id 的回答上触发）。"""
        if not entry["session_id"] or not new_events:
            return set(), []
        with self.db.read() as conn:
            session = conn.execute(
                "SELECT * FROM followup_sessions WHERE id = ?", (entry["session_id"],)
            ).fetchone()
            if session is None:
                return set(), []
            context_ids = json.loads(session["event_ids"] or "[]")
            if not context_ids:
                return set(), []
            placeholders = ",".join("?" for _ in context_ids)
            rows = conn.execute(
                f"SELECT * FROM events WHERE id IN ({placeholders})"
                " AND status NOT IN ('deleted', 'merged')",
                context_ids,
            ).fetchall()
        contexts = [dict(row) for row in rows]
        if not contexts:
            return set(), []

        raw = await self.provider.complete(
            [
                {
                    "role": "user",
                    "content": merge.build_prompt(
                        contexts, new_events, entry["content"]
                    ),
                }
            ],
            step="merge",
        )
        merges, drops = merge.parse(
            raw, {context["id"] for context in contexts}, {e["id"] for e in new_events}
        )
        if not merges:
            return set(), []

        now = now_iso()
        with self.db.write(immediate=True) as conn:
            applied = merge.apply(conn, merges, now)
            if not applied:
                return set(), []
            target = applied[0]["event_id"]
            conn.execute(
                "INSERT OR IGNORE INTO event_entries (event_id, entry_id) VALUES (?, ?)",
                (target, entry["id"]),
            )
            for merged_id in drops:
                conn.execute(
                    "UPDATE events SET status = 'merged', updated_at = ? WHERE id = ?",
                    (now, merged_id),
                )
                for row in conn.execute(
                    "SELECT entity_id, role FROM event_entities WHERE event_id = ?",
                    (merged_id,),
                ).fetchall():
                    conn.execute(
                        "INSERT OR IGNORE INTO event_entities"
                        " (event_id, entity_id, role) VALUES (?, ?, ?)",
                        (target, row["entity_id"], row["role"]),
                    )
                conn.execute(
                    "DELETE FROM event_entities WHERE event_id = ?", (merged_id,)
                )
                conn.execute(
                    "DELETE FROM event_chapters WHERE event_id = ?", (merged_id,)
                )
                conn.execute(
                    "DELETE FROM vec_events WHERE event_id = ?", (merged_id,)
                )
            chapters.recompute(conn, target, self.tz_name)
        return set(drops), applied

    async def _start_followup(self, entry, event_ids: list[str]) -> str | None:
        """抽取完成后由 AI 决定是否追问；追问回答本身（有 session_id）不再套娃。"""
        if not event_ids or entry["session_id"]:
            return None
        with self.db.read() as conn:
            existing = conn.execute(
                "SELECT id FROM followup_sessions WHERE entry_id = ? LIMIT 1",
                (entry["id"],),
            ).fetchone()
            if existing is not None:
                return existing["id"]
            events = followup.load_events(conn, entry["id"])
            recent = followup.recent_events(conn, set(event_ids))
        decision = await followup.assess(
            self.provider, entry["content"], events, recent
        )
        if not decision.get("continue") or not decision.get("questions"):
            return None
        session_id = uuid7()
        now = now_iso()
        with self.db.write(immediate=True) as conn:
            conn.execute(
                "INSERT INTO followup_sessions (id, entry_id, event_ids, questions,"
                " asked_count, short_answers, status, stop_reason, created_at,"
                " updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    session_id,
                    entry["id"],
                    json.dumps(event_ids),
                    json.dumps(decision["questions"], ensure_ascii=False),
                    0,
                    0,
                    "open",
                    None,
                    now,
                    now,
                ),
            )
        return session_id
