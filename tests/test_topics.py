"""话题 MVP：建议、创建、详情、挂事件（D074）。"""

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


def _seed(client) -> str:
    response = client.post("/api/v1/entries", json={"content": CONTENT}, headers=HEADERS)
    assert response.status_code == 202, response.text
    task = _wait_task(client, response.json()["task_id"])
    assert task["status"] == "done", task
    items = client.get("/api/v1/timeline?limit=5", headers=HEADERS).json()["items"]
    return items[0]["event_id"]


def test_suggestions_cover_entities_chapters_and_keywords(client):
    _seed(client)
    response = client.get("/api/v1/topics/suggestions", headers=HEADERS)
    assert response.status_code == 200
    items = response.json()["items"]
    assert items
    names = {item["name"] for item in items}
    assert "医院" in names or "母亲" in names
    assert any(score >= 1 for score in (item["event_count"] for item in items))


def test_create_list_detail_and_duplicate(client):
    event_id = _seed(client)

    created = client.post(
        "/api/v1/topics",
        json={"name": "健康", "source": "user", "event_ids": [event_id]},
        headers=HEADERS,
    )
    assert created.status_code == 200, created.text
    detail = created.json()
    topic_id = detail["id"]
    assert detail["name"] == "健康"
    assert [event["event_id"] for event in detail["events"]] == [event_id]

    duplicate = client.post("/api/v1/topics", json={"name": "健康"}, headers=HEADERS)
    assert duplicate.status_code == 409

    listing = client.get("/api/v1/topics", headers=HEADERS).json()["items"]
    assert any(item["id"] == topic_id and item["event_count"] == 1 for item in listing)

    fetched = client.get(f"/api/v1/topics/{topic_id}", headers=HEADERS)
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "健康"

    assert client.get("/api/v1/topics/nope", headers=HEADERS).status_code == 404


def test_attach_event(client):
    event_id = _seed(client)
    created = client.post(
        "/api/v1/topics", json={"name": "住院", "source": "user"}, headers=HEADERS
    )
    assert created.status_code == 200, created.text
    topic_id = created.json()["id"]
    assert created.json()["events"] == []

    attached = client.post(
        f"/api/v1/topics/{topic_id}/attach", json={"event_id": event_id}, headers=HEADERS
    )
    assert attached.status_code == 200, attached.text
    assert [event["event_id"] for event in attached.json()["events"]] == [event_id]

    missing = client.post(
        f"/api/v1/topics/{topic_id}/attach",
        json={"event_id": "does-not-exist"},
        headers=HEADERS,
    )
    assert missing.status_code == 404


def test_topics_require_token(client):
    assert client.get("/api/v1/topics").status_code == 401
    assert client.get("/api/v1/topics/suggestions").status_code == 401
