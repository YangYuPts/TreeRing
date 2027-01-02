"""阶段零验收：提交记录 → 后台抽取 → 时间线可见。"""

from __future__ import annotations

import time
from datetime import UTC, datetime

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


def test_post_entry_creates_event_and_timeline(client):
    response = client.post(
        "/api/v1/entries",
        json={"content": "去年冬天我妈住院那阵子，我每天下班都往医院跑"},
        headers=HEADERS,
    )
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "accepted"
    assert body["entry_id"]

    task = _wait_task(client, body["task_id"])
    assert task["status"] == "done", task
    assert task["events_created"] >= 1

    timeline = client.get("/api/v1/timeline", headers=HEADERS).json()
    titles = [item["title"] for item in timeline["items"]]
    assert any("妈" in title or "医院" in title for title in titles)
    # FakeProvider 把「去年」解析为 now.year-1 年的年初（+08:00），转 UTC 落在再前一年的 12-31 16:00
    expected = f"{datetime.now(UTC).year - 2}-12-31T16:00:00"
    assert timeline["items"][0]["start_time"].startswith(expected)


def test_entries_require_auth(client):
    response = client.post("/api/v1/entries", json={"content": "x"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_entry_soft_delete(client):
    created = client.post(
        "/api/v1/entries", json={"content": "一条将被删除的记录"}, headers=HEADERS
    ).json()
    _wait_task(client, created["task_id"])

    deleted = client.delete(f"/api/v1/entries/{created['entry_id']}", headers=HEADERS)
    assert deleted.status_code == 200
    assert client.get(
        f"/api/v1/entries/{created['entry_id']}", headers=HEADERS
    ).status_code == 404
    listing = client.get("/api/v1/entries", headers=HEADERS).json()
    assert created["entry_id"] not in [item["id"] for item in listing["items"]]
