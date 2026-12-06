"""关联确认闭环：列出提议、确认、拒绝、已决策不可重复（D073）。"""

from __future__ import annotations

import time
import uuid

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


def _seed_events(client) -> list[str]:
    event_ids: list[str] = []
    for content in (CONTENT, "2023 年夏天我换了工作，去了另一家公司"):
        response = client.post("/api/v1/entries", json={"content": content}, headers=HEADERS)
        assert response.status_code == 202, response.text
        task = _wait_task(client, response.json()["task_id"])
        assert task["status"] == "done", task
        timeline = client.get("/api/v1/timeline?limit=50", headers=HEADERS).json()
        event_ids = [item["event_id"] for item in timeline["items"]][:2]
    assert len(event_ids) >= 2
    return event_ids


def _add_link(client, from_id: str, to_id: str) -> str:
    link_id = str(uuid.uuid4())
    with client.app.state.db.write(immediate=True) as conn:
        conn.execute(
            "INSERT INTO timeline_links"
            " (id, from_event_id, to_event_id, relation_type, description,"
            "  evidence, confidence, status, created_by, created_at)"
            " VALUES (?, ?, ?, 'related', ?, ?, 0.8, 'proposed', 'ai', ?)",
            (
                link_id,
                from_id,
                to_id,
                "两件事都和那段时间有关",
                "同一段经历",
                "2026-01-01T00:00:00+00:00",
            ),
        )
    return link_id


def test_list_accept_reject(client):
    event_ids = _seed_events(client)
    link_id = _add_link(client, event_ids[0], event_ids[1])

    listing = client.get("/api/v1/links?status=proposed", headers=HEADERS)
    assert listing.status_code == 200
    items = listing.json()["items"]
    assert len(items) == 1
    item = items[0]
    assert item["id"] == link_id
    assert item["from"]["title"] and item["to"]["title"]
    assert item["status"] == "proposed"
    assert item["confidence"] == 0.8

    accepted = client.post(f"/api/v1/links/{link_id}/accept", headers=HEADERS)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "confirmed"
    assert accepted.json()["decided_at"]

    again = client.post(f"/api/v1/links/{link_id}/accept", headers=HEADERS)
    assert again.status_code == 409
    assert client.get("/api/v1/links?status=proposed", headers=HEADERS).json()["items"] == []

    other = _add_link(client, event_ids[0], event_ids[1])
    rejected = client.post(f"/api/v1/links/{other}/reject", headers=HEADERS)
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"


def test_links_requires_token(client):
    assert client.get("/api/v1/links").status_code == 401


def test_unknown_link_404(client):
    response = client.post("/api/v1/links/does-not-exist/accept", headers=HEADERS)
    assert response.status_code == 404
