"""章节故事：叙事缓存命中、事件变化后重写、重新生成。"""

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


def _record(client) -> str:
    response = client.post("/api/v1/entries", json={"content": CONTENT}, headers=HEADERS)
    assert response.status_code == 202, response.text
    task = _wait_task(client, response.json()["task_id"])
    assert task["status"] == "done", task
    return response.json()["entry_id"]


def _period_chapter(client) -> dict:
    chapters = client.get("/api/v1/chapters?kind=period", headers=HEADERS).json()["chapters"]
    assert chapters, "应该有时期章节"
    return chapters[0]


def test_story_is_generated_and_cached(client):
    _record(client)
    chapter = _period_chapter(client)

    first = client.get(f"/api/v1/chapters/{chapter['id']}/story", headers=HEADERS)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["cached"] is False
    assert body["story"]["narrative"]
    assert "医院" in body["story"]["narrative"]
    assert len(body["events"]) == 1
    assert body["chapter"]["event_count"] == 1

    second = client.get(f"/api/v1/chapters/{chapter['id']}/story", headers=HEADERS).json()
    assert second["cached"] is True
    assert second["story"]["id"] == body["story"]["id"]


def test_story_rewrites_after_event_edit(client):
    _record(client)
    chapter = _period_chapter(client)
    first = client.get(f"/api/v1/chapters/{chapter['id']}/story", headers=HEADERS).json()

    event_id = first["events"][0]["event_id"]
    patch = client.patch(
        f"/api/v1/events/{event_id}",
        json={"description": "母亲住院期间，我每天下班都去医院陪护。"},
        headers=HEADERS,
    )
    assert patch.status_code == 200, patch.text

    second = client.get(f"/api/v1/chapters/{chapter['id']}/story", headers=HEADERS).json()
    assert second["cached"] is False
    assert second["story"]["id"] != first["story"]["id"]
    assert "陪护" in second["story"]["narrative"]


def test_story_refresh_regenerates(client):
    _record(client)
    chapter = _period_chapter(client)
    first = client.get(f"/api/v1/chapters/{chapter['id']}/story", headers=HEADERS).json()
    again = client.get(
        f"/api/v1/chapters/{chapter['id']}/story?refresh=true", headers=HEADERS
    ).json()
    assert again["cached"] is False
    assert again["story"]["id"] != first["story"]["id"]


def test_story_missing_chapter_is_404(client):
    response = client.get("/api/v1/chapters/nope/story", headers=HEADERS)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_story_requires_auth(client):
    assert client.get("/api/v1/chapters/whatever/story").status_code == 401


def test_chapter_page_is_served(client):
    response = client.get("/chapter")
    assert response.status_code == 200
    assert "章节故事" in response.text
