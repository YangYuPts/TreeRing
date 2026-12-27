"""聊天式记录与追问：say | messages | open | start | message | close（§5.2、§7）。

P0：所有读走独立只读连接，所有写走单写者事务（db.write），AI 调用前一律先关事务。
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query, Request

from app import chat_engine
from app import topics as topics_service
from app.auth import require_token
from app.errors import api_error
from app.ids import uuid7
from app.schemas.chat import ChatClose, ChatMessage, ChatProactive, ChatSay, ChatStart
from app.timeutil import now_iso
from pipeline import followup

router = APIRouter(
    prefix="/api/v1/chat", tags=["chat"], dependencies=[Depends(require_token)]
)

MAX_QUESTIONS = 3  # 单次会话最多追问 3 轮，避免打扰
SHORT_ANSWER = 6


def _clean_questions(raw) -> list[dict]:
    """只保留有非空 text 的问题（AI 偶尔会返回空问题，不能塞给前端）。"""
    result = []
    for item in raw or []:
        if isinstance(item, str):
            text, target = item.strip(), None
        elif isinstance(item, dict):
            text = str(item.get("text") or "").strip()
            target = item.get("target")
        else:
            continue
        if text:
            result.append({"text": text, "target": target})
    return result


def _row_to_view(row) -> dict:
    questions = _clean_questions(json.loads(row["questions"] or "[]"))
    asked = int(row["asked_count"] or 0)
    current = questions[asked] if asked < len(questions) else None
    status = row["status"]
    if status == "open" and current is None:
        # 没有可问的问题就不该继续显示「进行中」，前端收到 closed 会自行收尾。
        status = "closed"
    return {
        "session_id": row["id"],
        "status": status,
        "question": current["text"] if current else None,
        "questions": questions[asked:],
        "context_event_ids": json.loads(row["event_ids"] or "[]"),
        "stop_reason": row["stop_reason"],
        "closing": None,
    }


def _closed_view(session_id: str | None, closing: str | None) -> dict:
    return {
        "session_id": session_id,
        "status": "closed",
        "question": None,
        "questions": [],
        "context_event_ids": [],
        "closing": closing,
    }


def _load_entry(conn, entry_id: str):
    row = conn.execute(
        "SELECT * FROM entries WHERE id = ? AND deleted_at IS NULL", (entry_id,)
    ).fetchone()
    if row is None:
        raise api_error(404, "not_found", "记录不存在")
    return row


def _load_session(conn, session_id: str):
    row = conn.execute(
        "SELECT * FROM followup_sessions WHERE id = ?", (session_id,)
    ).fetchone()
    if row is None:
        raise api_error(404, "not_found", "会话不存在")
    return row


def _session_answers(conn, session_id: str) -> list[str]:
    """本会话里已经回答过的内容（不含刚刚这条，调用时它已入库）。"""
    rows = conn.execute(
        "SELECT content FROM entries WHERE session_id = ?"
        " ORDER BY created_at, rowid",
        (session_id,),
    ).fetchall()
    return [row["content"] for row in rows][:-1]


def _close(conn, session_id: str, reason: str) -> None:
    conn.execute(
        "UPDATE followup_sessions SET status = 'closed', stop_reason = ?,"
        " updated_at = ? WHERE id = ?",
        (reason, now_iso(), session_id),
    )


@router.post("/start")
async def start(payload: ChatStart, request: Request) -> dict:
    db = request.app.state.db
    worker = request.app.state.worker
    with db.read() as conn:
        entry = _load_entry(conn, payload.entry_id)
        row = conn.execute(
            "SELECT * FROM followup_sessions WHERE entry_id = ? AND status = 'open'"
            " ORDER BY created_at DESC LIMIT 1",
            (payload.entry_id,),
        ).fetchone()
        if row is not None:
            return _row_to_view(row)
        events = followup.load_events(conn, payload.entry_id)
        recent = followup.recent_events(conn, {event["id"] for event in events})

    decision = await followup.assess(
        worker.provider, entry["content"], events, recent
    )
    questions = _clean_questions(decision.get("questions"))
    if not decision.get("continue") or not questions:
        return _closed_view(
            None, decision.get("closing") or "这条记录已经比较完整了，先记在这里。"
        )

    now = now_iso()
    session_id = uuid7()
    try:
        with db.write(immediate=True) as conn:
            conn.execute(
                "INSERT INTO followup_sessions (id, entry_id, event_ids, questions,"
                " asked_count, short_answers, status, stop_reason, created_at, updated_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    session_id,
                    entry["id"],
                    json.dumps([event["id"] for event in events]),
                    json.dumps(questions, ensure_ascii=False),
                    0,
                    0,
                    "open",
                    None,
                    now,
                    now,
                ),
            )
    except sqlite3.IntegrityError:
        # 唯一索引保证一个 entry 只有一个 open 会话；并发时返回已存在的那个。
        with db.read() as conn:
            row = conn.execute(
                "SELECT * FROM followup_sessions WHERE entry_id = ? AND status = 'open'"
                " ORDER BY created_at DESC LIMIT 1",
                (entry["id"],),
            ).fetchone()
        if row is None:
            raise
        return _row_to_view(row)
    with db.read() as conn:
        row = _load_session(conn, session_id)
    view = _row_to_view(row)
    view["closing"] = None
    return view


@router.post("/message")
async def message(payload: ChatMessage, request: Request) -> dict:
    db = request.app.state.db
    worker = request.app.state.worker
    with db.read() as conn:
        row = _load_session(conn, payload.session_id)
        if row["status"] != "open":
            raise api_error(409, "session_closed", "这个追问会话已经结束")
        questions = _clean_questions(json.loads(row["questions"] or "[]"))
        asked = int(row["asked_count"] or 0)
        short_answers = int(row["short_answers"] or 0)

    answer = payload.content.strip()
    stop_reason = followup.should_stop(answer)
    if stop_reason:
        with db.write() as conn:
            _close(conn, row["id"], stop_reason)
        return _closed_view(row["id"], "好，这段先记着，以后想补充随时告诉我。")

    now = now_iso()
    entry_id = uuid7()
    with db.write(immediate=True) as conn:
        conn.execute(
            "INSERT INTO entries (id, content, created_at, source_channel, session_id,"
            " device_id, metadata, deleted_at) VALUES (?,?,?,?,?,?,?,NULL)",
            (entry_id, answer, now, "web", row["id"], None, None),
        )
    task_id = worker.enqueue(entry_id)

    asked += 1
    short_answers = short_answers + 1 if len(answer) < SHORT_ANSWER else 0
    closing = "好，先记到这里；有新的细节随时再聊。"

    if short_answers >= 2:
        with db.write() as conn:
            _close(conn, row["id"], "short_answers")
        return {**_closed_view(row["id"], closing), "reply_to": entry_id}
    if asked >= MAX_QUESTIONS:
        with db.write() as conn:
            _close(conn, row["id"], "max_questions")
        return {**_closed_view(row["id"], closing), "reply_to": entry_id}

    if asked < len(questions):
        question = questions[asked]
    else:
        with db.read() as conn:
            events = followup.load_events_by_ids(
                conn, json.loads(row["event_ids"] or "[]")
            )
            answers = _session_answers(conn, row["id"])
        try:
            decision = await followup.next_question(
                worker.provider, events, questions[:asked], answers, answer
            )
        except Exception:  # noqa: BLE001 - 模型不可用时不再追加问题
            decision = {"continue": False, "question": None, "closing": None}
        next_items = _clean_questions([decision.get("question")])
        if not decision.get("continue") or not next_items:
            with db.write() as conn:
                _close(conn, row["id"], "ai_closed")
            return {
                **_closed_view(row["id"], decision.get("closing") or closing),
                "reply_to": entry_id,
            }
        question = next_items[0]
        questions.append(question)

    with db.write() as conn:
        conn.execute(
            "UPDATE followup_sessions SET questions = ?, asked_count = ?,"
            " short_answers = ?, updated_at = ? WHERE id = ?",
            (
                json.dumps(questions, ensure_ascii=False),
                asked,
                short_answers,
                now,
                row["id"],
            ),
        )
    return {
        "session_id": row["id"],
        "status": "open",
        "question": question["text"],
        "questions": questions[asked:],
        "context_event_ids": json.loads(row["event_ids"] or "[]"),
        "reply_to": entry_id,
        "task_id": task_id,
        "closing": None,
    }


@router.post("/close")
async def close(payload: ChatClose, request: Request) -> dict:
    db = request.app.state.db
    with db.read() as conn:
        row = _load_session(conn, payload.session_id)
    if row["status"] == "open":
        with db.write() as conn:
            _close(conn, row["id"], payload.reason or "user_closed")
    return _closed_view(row["id"], None)


# --- 聊天式记录：一句话进来，AI 接住并主动追问 -------------------------------

OPEN_AFTER_HOURS = 6  # 离开超过这么久，重新打开时才主动开场
HISTORY_LIMIT = 40


def _history(conn, limit: int = HISTORY_LIMIT) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM chat_messages ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()
    return [dict(row) for row in reversed(rows)]


def _recent_events(conn, limit: int = 10) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM events WHERE status NOT IN ('deleted', 'merged')"
        " ORDER BY COALESCE(start_time, created_at) DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]


def _store_message(
    conn, role: str, content: str, question: dict | None = None, entry_id: str | None = None
) -> None:
    conn.execute(
        "INSERT INTO chat_messages (id, role, content, question, entry_id, created_at)"
        " VALUES (?,?,?,?,?,?)",
        (
            uuid7(),
            role,
            content,
            json.dumps(question, ensure_ascii=False) if question else None,
            entry_id,
            now_iso(),
        ),
    )


def _message_view(row) -> dict:
    return {
        "id": row["id"],
        "role": row["role"],
        "content": row["content"],
        "question": json.loads(row["question"]) if row["question"] else None,
        "entry_id": row["entry_id"],
        "created_at": row["created_at"],
    }


def _last_message_at(conn) -> datetime | None:
    row = conn.execute(
        "SELECT created_at FROM chat_messages ORDER BY created_at DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return None
    try:
        return datetime.fromisoformat(row["created_at"])
    except ValueError:
        return None


def _pending_question(conn) -> dict | None:
    """最后一条是助手消息且带着问题 → 用户没答就走了。"""
    row = conn.execute(
        "SELECT role, question FROM chat_messages"
        " ORDER BY created_at DESC, rowid DESC LIMIT 1"
    ).fetchone()
    if row is None or row["role"] != "assistant" or not row["question"]:
        return None
    try:
        question = json.loads(row["question"])
    except ValueError:
        return None
    return question if isinstance(question, dict) and question.get("text") else None


@router.post("/say")
async def say(payload: ChatSay, request: Request) -> dict:
    """聊天入口：落一条记录、入队抽取，并立即给出回应与追问。"""
    db = request.app.state.db
    worker = request.app.state.worker
    content = payload.content.strip()
    with db.read() as conn:
        history = _history(conn)
    now = now_iso()
    entry_id = uuid7()
    with db.write(immediate=True) as conn:
        conn.execute(
            "INSERT INTO entries (id, content, created_at, source_channel, session_id,"
            " device_id, metadata, deleted_at) VALUES (?,?,?,?,?,?,?,NULL)",
            (entry_id, content, now, "web", None, None, None),
        )
        _store_message(conn, "user", content, entry_id=entry_id)
    task_id = worker.enqueue(entry_id)

    with db.read() as conn:
        recent = _recent_events(conn)
    result = await chat_engine.compose_reply(worker.provider, history, content, recent)
    with db.write() as conn:
        _store_message(conn, "assistant", result["reply"], result["question"])
    return {
        "entry_id": entry_id,
        "task_id": task_id,
        "reply": result["reply"],
        "question": result["question"],
        "created_at": now_iso(),
    }


@router.get("/messages")
def messages(request: Request, limit: int = Query(default=50, ge=1, le=200)) -> dict:
    db = request.app.state.db
    with db.read() as conn:
        rows = conn.execute(
            "SELECT * FROM chat_messages ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return {"messages": [_message_view(row) for row in reversed(rows)]}


def _focus_view(focus: dict | None) -> dict | None:
    if not focus:
        return None
    return {
        "kind": focus.get("kind") or focus.get("source"),
        "name": focus.get("name"),
        "reason": focus.get("reason"),
        "topic_id": focus.get("topic_id"),
        "event_ids": focus.get("event_ids") or [],
        "event_title": focus.get("event_title"),
        "year": focus.get("year"),
        "source": focus.get("source"),
    }


def _record_focus_probe(db, focus: dict | None, question: dict | None) -> None:
    if not focus or not focus.get("topic_id") or not question:
        return
    with db.write() as conn:
        topics_service.record_probe(conn, focus["topic_id"], question["text"])


@router.post("/open")
async def opening(request: Request) -> dict:
    """用户重新打开应用时的主动开场；刚聊过则不打扰。

    如果上次的问题还没回答，就接着那个问题问，而不是重新打招呼；
    否则按当前最值得聊的方向（未完成线索 / AI 主题 / 话题 / 空白年份）开口。
    """
    db = request.app.state.db
    worker = request.app.state.worker
    with db.read() as conn:
        last = _last_message_at(conn)
        if last is not None:
            if last.tzinfo is None:
                last = last.replace(tzinfo=UTC)
            if datetime.now(UTC) - last < timedelta(hours=OPEN_AFTER_HOURS):
                return {"greeting": None, "question": None, "recent": True}
        pending = _pending_question(conn)
        history = _history(conn)
        recent = _recent_events(conn)
        focus = None if pending is not None else topics_service.select_next(conn)

    if pending is not None:
        result = await chat_engine.compose_resume(worker.provider, history, pending)
    else:
        result = await chat_engine.compose_opening(
            worker.provider, history, recent, focus
        )
    with db.write() as conn:
        _store_message(conn, "assistant", result["greeting"], result["question"])
    _record_focus_probe(db, focus, result["question"])
    return {
        "greeting": result["greeting"],
        "question": result["question"],
        "resumed": pending is not None,
        "focus": _focus_view(focus),
    }


@router.post("/proactive")
async def proactive(request: Request, payload: ChatProactive | None = None) -> dict:
    """按当前最值得聊的方向生成一次主动开场（AstrBot 定时触发，或手动调用）。

    record=false 时不写入网页聊天记录，避免外部渠道的主动消息干扰网页会话。
    """
    body = payload or ChatProactive()
    db = request.app.state.db
    worker = request.app.state.worker
    with db.read() as conn:
        history = _history(conn)
        recent = _recent_events(conn)
        focus = topics_service.select_next(conn)
    result = await chat_engine.compose_opening(
        worker.provider, history, recent, focus
    )
    if body.record:
        with db.write() as conn:
            _store_message(conn, "assistant", result["greeting"], result["question"])
    _record_focus_probe(db, focus, result["question"])
    return {
        "greeting": result["greeting"],
        "question": result["question"],
        "focus": _focus_view(focus),
        "resumed": False,
        "recorded": body.record,
    }
