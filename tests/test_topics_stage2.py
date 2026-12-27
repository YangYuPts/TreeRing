"""阶段二：数据驱动的话题候选、AI 归纳主题、状态推进与共享主动开场（§7）。"""

from __future__ import annotations

import time

import pytest

HEADERS = {"Authorization": "Bearer test-token"}


def _wait_task(client, task_id: str, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        payload = client.get(f"/api/v1/tasks/{task_id}", headers=HEADERS).json()
        if payload["status"] in {"done", "failed"}:
            return payload
        time.sleep(0.02)
    pytest.fail("任务未在超时内完成")


def _post_entry(client, content: str) -> dict:
    response = client.post("/api/v1/entries", json={"content": content}, headers=HEADERS)
    assert response.status_code == 202, response.text
    task = _wait_task(client, response.json()["task_id"])
    assert task["status"] == "done", task
    return response.json()


def _insert_event(db, event_id: str, title: str, start_time: str, precision: str) -> None:
    with db.write(immediate=True) as conn:
        conn.execute(
            "INSERT INTO events (id, title, description, start_time, end_time,"
            " time_precision, time_raw, location, status, confidence, created_at,"
            " updated_at, revision) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1)",
            (
                event_id,
                title,
                None,
                start_time,
                None,
                precision,
                None,
                None,
                "active",
                0.8,
                "2026-01-01T00:00:00+00:00",
                "2026-01-01T00:00:00+00:00",
            ),
        )


def test_ai_theme_suggestions_generated_dismissed_and_accepted(client):
    for index in range(3):
        _post_entry(client, f"第{index + 1}次去医院复查，身体慢慢好了起来")
    items = client.get("/api/v1/topics/suggestions", headers=HEADERS).json()["items"]
    themes = [item for item in items if item["kind"] == "ai_theme"]
    assert themes, items
    theme = themes[0]
    assert theme["event_count"] >= 1
    assert theme["event_ids"]

    dismissed = client.post(
        "/api/v1/topics/suggestions/dismiss",
        json={"name": theme["name"]},
        headers=HEADERS,
    )
    assert dismissed.status_code == 200, dismissed.text
    after = client.get("/api/v1/topics/suggestions", headers=HEADERS).json()["items"]
    assert all(item["name"] != theme["name"] for item in after)

    # 剩余 AI 主题：加入话题时带上关联事件
    other = next(item for item in after if item["kind"] == "ai_theme")
    created = client.post(
        "/api/v1/topics",
        json={
            "name": other["name"],
            "source": "ai_theme",
            "event_ids": other["event_ids"],
        },
        headers=HEADERS,
    )
    assert created.status_code == 200, created.text
    detail = created.json()
    assert detail["source"] == "ai_theme"
    assert {event["event_id"] for event in detail["events"]} >= set(other["event_ids"])

    # 忽略过的建议再次拉取也不再出现
    final = client.get("/api/v1/topics/suggestions", headers=HEADERS).json()["items"]
    assert all(item["name"] != theme["name"] for item in final)


def test_dismiss_suggestion_validation(client):
    response = client.post(
        "/api/v1/topics/suggestions/dismiss", json={}, headers=HEADERS
    )
    assert response.status_code == 400
    assert client.post("/api/v1/topics/suggestions/dismiss", json={"name": "x"}).status_code == 401


def test_time_gap_candidates_found(client):
    db = client.app.state.db
    _insert_event(db, "ev-2020", "搬去新城市", "2020-03-01T00:00:00+00:00", "year")
    _insert_event(db, "ev-2025", "换了新工作", "2025-06-01T00:00:00+00:00", "year")
    items = client.get("/api/v1/topics/suggestions", headers=HEADERS).json()["items"]
    gaps = [item for item in items if item["kind"] == "time_gap"]
    assert gaps
    assert gaps[0]["name"].endswith("年")
    assert gaps[0]["reason"]


def test_topic_status_advances_with_attached_events(client):
    db = client.app.state.db
    event_ids = [f"ev-{index}" for index in range(6)]
    for index, event_id in enumerate(event_ids):
        _insert_event(
            db, event_id, f"事件{index}", f"2024-01-0{index + 1}T00:00:00+00:00", "day"
        )

    created = client.post(
        "/api/v1/topics",
        json={"name": "健康", "event_ids": event_ids[:1]},
        headers=HEADERS,
    ).json()
    assert created["status"] == "partial"
    topic_id = created["id"]
    for event_id in event_ids[1:]:
        response = client.post(
            f"/api/v1/topics/{topic_id}/attach",
            json={"event_id": event_id},
            headers=HEADERS,
        )
        assert response.status_code == 200
    detail = response.json()
    assert detail["status"] == "covered"
    assert detail["coverage_score"] >= 0.6


def test_proactive_opening_uses_focus_and_respects_record_flag(client):
    opened = client.post(
        "/api/v1/chat/proactive", json={"record": False}, headers=HEADERS
    )
    assert opened.status_code == 200, opened.text
    data = opened.json()
    assert data["greeting"]
    assert data["question"] and data["question"]["text"]
    assert data["focus"] and data["focus"]["kind"]
    assert data["recorded"] is False
    messages = client.get("/api/v1/chat/messages", headers=HEADERS).json()["messages"]
    assert messages == []

    recorded = client.post(
        "/api/v1/chat/proactive", json={"record": True}, headers=HEADERS
    ).json()
    assert recorded["recorded"] is True
    messages = client.get("/api/v1/chat/messages", headers=HEADERS).json()["messages"]
    assert [message["role"] for message in messages] == ["assistant"]

    assert client.post("/api/v1/chat/proactive").status_code == 401


def test_open_returns_focus_direction(client):
    db = client.app.state.db
    _insert_event(db, "ev-gap", "毕业那年", "2020-06-01T00:00:00+00:00", "year")
    data = client.post("/api/v1/chat/open", headers=HEADERS).json()
    assert data["greeting"] and data["question"]
    assert data["focus"] is not None
    assert data["focus"]["kind"]
