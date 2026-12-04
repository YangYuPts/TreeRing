"""事件修正与修正历史（P3）。"""

from __future__ import annotations

import time

HEADERS = {"Authorization": "Bearer test-token"}


def _first_event(client) -> dict:
    created = client.post(
        "/api/v1/entries",
        json={"content": "2024年3月和团队去杭州出差，顺便看了西湖"},
        headers=HEADERS,
    ).json()
    for _ in range(200):
        task = client.get(f"/api/v1/tasks/{created['task_id']}", headers=HEADERS).json()
        if task["status"] in {"done", "failed"}:
            break
        time.sleep(0.02)
    events = client.get("/api/v1/events", headers=HEADERS).json()["items"]
    assert events, "管道未产出事件"
    return events[0]


def test_patch_event_creates_revision(client):
    event = _first_event(client)
    response = client.patch(
        f"/api/v1/events/{event['id']}",
        json={"title": "杭州出差", "start_time": "2024-03-01T00:00:00+08:00",
              "time_precision": "month"},
        headers=HEADERS,
    )
    assert response.status_code == 200
    updated = response.json()
    assert updated["title"] == "杭州出差"
    assert updated["status"] == "user_edited"
    assert updated["revision"] == event["revision"] + 1
    assert updated["start_time"] == "2024-02-29T16:00:00+00:00"

    detail = client.get(f"/api/v1/events/{event['id']}", headers=HEADERS).json()
    assert len(detail["revisions"]) == 1
    assert detail["revisions"][0]["snapshot"]["title"] == event["title"]
    assert detail["revisions"][0]["changed_by"] == "user"


def test_event_context(client):
    event = _first_event(client)
    response = client.get(f"/api/v1/events/{event['id']}/context", headers=HEADERS)
    assert response.status_code == 200
    payload = response.json()
    assert payload["event"]["id"] == event["id"]
