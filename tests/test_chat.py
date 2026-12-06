"""记录后追问：chat/start → chat/message → 停止与收尾。"""

from __future__ import annotations

import time

import pytest

HEADERS = {"Authorization": "Bearer test-token"}
CONTENT = "去年冬天我妈住院那阵子，我每天下班都往医院跑"


def _wait_task(client, task_id: str, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        payload = client.get(f"/api/v1/tasks/{task_id}", headers=HEADERS).json()
        if payload["status"] in {"done", "failed"}:
            return payload
        time.sleep(0.02)
    pytest.fail("任务未在超时内完成")


def _post_entry(client, content: str = CONTENT) -> dict:
    response = client.post(
        "/api/v1/entries", json={"content": content}, headers=HEADERS
    )
    assert response.status_code == 202, response.text
    body = response.json()
    task = _wait_task(client, body["task_id"])
    assert task["status"] == "done", task
    return body


def _start(client, entry_id: str) -> dict:
    response = client.post(
        "/api/v1/chat/start", json={"entry_id": entry_id}, headers=HEADERS
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_followup_session_created_after_extraction(client):
    created = _post_entry(client)
    body = _start(client, created["entry_id"])
    assert body["status"] == "open"
    assert body["question"]
    assert body["context_event_ids"]
    session_id = body["session_id"]

    # 同一个 entry 的会话复用，不重复生成
    again = _start(client, created["entry_id"])
    assert again["session_id"] == session_id

    db = client.app.state.db
    row = db.conn.execute(
        "SELECT * FROM followup_sessions WHERE id = ?", (session_id,)
    ).fetchone()
    assert row is not None and row["status"] == "open"


def test_answer_is_recorded_and_next_question_returned(client):
    created = _post_entry(client)
    session_id = _start(client, created["entry_id"])["session_id"]

    response = client.post(
        "/api/v1/chat/message",
        json={"session_id": session_id, "content": "在市中心医院"},
        headers=HEADERS,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "open"
    assert body["question"]
    assert body["reply_to"]

    db = client.app.state.db
    answered = db.conn.execute(
        "SELECT * FROM entries WHERE id = ?", (body["reply_to"],)
    ).fetchone()
    assert answered["session_id"] == session_id
    assert answered["source_channel"] == "web"


def test_declining_stops_followup(client):
    created = _post_entry(client)
    session_id = _start(client, created["entry_id"])["session_id"]

    body = client.post(
        "/api/v1/chat/message",
        json={"session_id": session_id, "content": "算了，不想聊了"},
        headers=HEADERS,
    ).json()
    assert body["status"] == "closed"
    assert body["question"] is None

    db = client.app.state.db
    row = db.conn.execute(
        "SELECT status, stop_reason FROM followup_sessions WHERE id = ?",
        (session_id,),
    ).fetchone()
    assert row["status"] == "closed"
    assert row["stop_reason"] == "user_declined"

    again = client.post(
        "/api/v1/chat/message",
        json={"session_id": session_id, "content": "再问一个？"},
        headers=HEADERS,
    )
    assert again.status_code == 409


def test_followup_closes_after_max_questions(client):
    created = _post_entry(client)
    session_id = _start(client, created["entry_id"])["session_id"]

    statuses = []
    for answer in ("在市中心医院", "我妹妹也在", "后来就出院了"):
        body = client.post(
            "/api/v1/chat/message",
            json={"session_id": session_id, "content": answer},
            headers=HEADERS,
        ).json()
        statuses.append(body["status"])
    assert statuses[-1] == "closed"


def test_chat_requires_auth_and_unknown_entry(client):
    assert client.post(
        "/api/v1/chat/start", json={"entry_id": "missing"}
    ).status_code == 401
    response = client.post(
        "/api/v1/chat/start", json={"entry_id": "missing"}, headers=HEADERS
    )
    assert response.status_code == 404


def _timeline(client) -> list[dict]:
    return client.get("/api/v1/timeline", headers=HEADERS).json()["items"]


def test_answer_merges_back_into_original_event(client):
    created = _post_entry(client)
    items = _timeline(client)
    assert len(items) == 1
    event_id = items[0]["event_id"]
    # 原事件是「去年冬天」→ 年精度，规范到该年 1 月 1 日（UTC 上是上一年 12 月 31 日）
    before = client.get(f"/api/v1/events/{event_id}", headers=HEADERS).json()
    base_year = int(before["start_time"][:4])

    session_id = _start(client, created["entry_id"])["session_id"]
    body = client.post(
        "/api/v1/chat/message",
        json={"session_id": session_id, "content": "在市中心医院，十二月二十号左右"},
        headers=HEADERS,
    ).json()
    assert body["status"] == "open"
    task = _wait_task(client, body["task_id"])
    assert task["status"] == "done", task
    assert task["merged"] == 1

    detail = client.get(f"/api/v1/events/{event_id}", headers=HEADERS).json()
    assert detail["start_time"] == f"{base_year}-12-19T16:00:00+00:00"
    assert detail["time_precision"] == "day"
    assert detail["location"] == "市中心医院"
    assert detail["revision"] == 2
    assert detail["revisions"][0]["changed_by"] == "ai"
    assert len(detail["entries"]) == 2

    # 时间线不重复：回答抽出的新事件被折叠，只剩原事件
    assert [item["event_id"] for item in _timeline(client)] == [event_id]


def test_answer_without_details_leaves_original_untouched(client):
    created = _post_entry(client)
    event_id = _timeline(client)[0]["event_id"]

    session_id = _start(client, created["entry_id"])["session_id"]
    body = client.post(
        "/api/v1/chat/message",
        json={"session_id": session_id, "content": "我妹妹也在"},
        headers=HEADERS,
    ).json()
    task = _wait_task(client, body["task_id"])
    assert task["merged"] == 0

    detail = client.get(f"/api/v1/events/{event_id}", headers=HEADERS).json()
    assert detail["revision"] == 1
    assert detail["start_time"] is not None


def test_entry_no_longer_creates_followup_session_automatically(client):
    created = _post_entry(client)
    db = client.app.state.db
    rows = db.conn.execute(
        "SELECT COUNT(*) AS n FROM followup_sessions WHERE entry_id = ?",
        (created["entry_id"],),
    ).fetchone()
    assert rows["n"] == 0

    body = _start(client, created["entry_id"])
    assert body["status"] == "open"
    again = client.app.state.db.conn.execute(
        "SELECT COUNT(*) AS n FROM followup_sessions WHERE entry_id = ? AND status = 'open'",
        (created["entry_id"],),
    ).fetchone()
    assert again["n"] == 1


def test_next_question_is_never_empty_after_answering(client):
    created = _post_entry(client)
    session_id = _start(client, created["entry_id"])["session_id"]

    body = client.post(
        "/api/v1/chat/message",
        json={"session_id": session_id, "content": "在市中心医院"},
        headers=HEADERS,
    ).json()
    assert body["status"] in {"open", "closed"}
    if body["status"] == "open":
        assert body["question"], "答完第一问后应给出下一问，而不是空问题"
