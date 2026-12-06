"""章节：时期与主题的自动归属。"""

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


def _post(client, content: str) -> dict:
    response = client.post(
        "/api/v1/entries", json={"content": content}, headers=HEADERS
    )
    assert response.status_code == 202, response.text
    body = response.json()
    task = _wait_task(client, body["task_id"])
    assert task["status"] == "done", task
    return body


def test_event_gets_period_and_theme_chapters(client):
    created = _post(client, "去年冬天我妈住院那阵子，我每天下班都往医院跑")

    chapters = client.get("/api/v1/chapters", headers=HEADERS).json()["chapters"]
    kinds = {item["kind"] for item in chapters}
    names = {item["name"] for item in chapters}
    assert kinds == {"period", "theme"}
    assert "家庭" in names  # 母亲 -> person -> 家庭
    assert all("preview" in item for item in chapters)
    assert any(item["preview"] for item in chapters)
    assert "健康" in names  # 医院 -> place -> 健康
    assert all(item["event_count"] >= 1 for item in chapters)

    theme = next(item for item in chapters if item["name"] == "家庭")
    detail = client.get(
        f"/api/v1/chapters/{theme['id']}", headers=HEADERS
    ).json()
    assert detail["events"]
    assert detail["events"][0]["event_id"]

    timeline = client.get("/api/v1/timeline", headers=HEADERS).json()
    item = timeline["items"][0]
    assert any(chapter["name"] == "家庭" for chapter in item["chapters"])

    # 同一个 entry 只会在时间线上出现，章节是索引而不是新事件
    events = client.get("/api/v1/events", headers=HEADERS).json()
    assert len(events["items"]) >= 1
    assert created["entry_id"]


def test_chapters_require_auth(client):
    assert client.get("/api/v1/chapters").status_code == 401
