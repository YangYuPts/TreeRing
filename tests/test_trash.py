"""回收站：软删除、恢复、过期清理、彻底删除。"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

HEADERS = {"Authorization": "Bearer test-token"}
CONTENT = "去年冬天我妈住院那阵子，我每天下班都往医院跑"


def _create_entry(client) -> dict:
    response = client.post(
        "/api/v1/entries", json={"content": CONTENT}, headers=HEADERS
    )
    assert response.status_code == 202, response.text
    body = response.json()
    for _ in range(250):
        task = client.get(f"/api/v1/tasks/{body['task_id']}", headers=HEADERS).json()
        if task["status"] in {"done", "failed"}:
            break
        time.sleep(0.02)
    return body


def _first_event(client) -> dict:
    _create_entry(client)
    items = client.get("/api/v1/timeline", headers=HEADERS).json()["items"]
    assert items, "管道未产出事件"
    return items[0]


def _trash(client) -> dict:
    response = client.get("/api/v1/trash", headers=HEADERS)
    assert response.status_code == 200, response.text
    return response.json()


def _set_retention(client, days: int) -> None:
    response = client.patch(
        "/api/v1/settings",
        json={"trash": {"retention_days": days}},
        headers=HEADERS,
    )
    assert response.status_code == 200, response.text


def _age_event(client, event_id: str, days: int) -> None:
    old = (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="milliseconds")
    db = client.app.state.db
    db.conn.execute(
        "UPDATE events SET deleted_at = ? WHERE id = ?", (old, event_id)
    )
    db.conn.commit()


def test_deleted_event_goes_to_trash_and_restores(client):
    event = _first_event(client)
    assert client.delete(
        f"/api/v1/events/{event['event_id']}", headers=HEADERS
    ).status_code == 200

    trash = _trash(client)
    assert trash["retention_days"] == 30
    ids = [item["event_id"] for item in trash["events"]]
    assert event["event_id"] in ids
    item = trash["events"][ids.index(event["event_id"])]
    assert item["days_left"] is not None and 0 <= item["days_left"] <= 30

    # 时间线里已经看不到
    timeline = client.get("/api/v1/timeline", headers=HEADERS).json()["items"]
    assert event["event_id"] not in {row["event_id"] for row in timeline}

    restored = client.post(
        f"/api/v1/trash/events/{event['event_id']}/restore", headers=HEADERS
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["status"] == "active"

    timeline = client.get("/api/v1/timeline", headers=HEADERS).json()["items"]
    assert event["event_id"] in {row["event_id"] for row in timeline}
    assert _trash(client)["events"] == []


def test_expired_trash_is_purged(client):
    event = _first_event(client)
    client.delete(f"/api/v1/events/{event['event_id']}", headers=HEADERS)
    _set_retention(client, 1)
    _age_event(client, event["event_id"], 5)

    result = client.post("/api/v1/trash/purge", headers=HEADERS).json()
    assert result["events"] >= 1
    assert client.get(
        f"/api/v1/events/{event['event_id']}", headers=HEADERS
    ).status_code == 404
    db = client.app.state.db
    row = db.conn.execute(
        "SELECT id FROM events WHERE id = ?", (event["event_id"],)
    ).fetchone()
    assert row is None


def test_retention_zero_keeps_everything(client):
    event = _first_event(client)
    client.delete(f"/api/v1/events/{event['event_id']}", headers=HEADERS)
    _set_retention(client, 0)
    _age_event(client, event["event_id"], 400)

    trash = _trash(client)
    assert trash["retention_days"] == 0
    assert trash["events"][0]["days_left"] is None
    result = client.post("/api/v1/trash/purge", headers=HEADERS).json()
    assert result["events"] == 0
    assert _trash(client)["events"], "保留 0 天时不应自动清理"


def test_deleted_entry_can_be_restored_or_purged(client):
    created = _create_entry(client)
    entry_id = created["entry_id"]
    assert client.delete(
        f"/api/v1/entries/{entry_id}", headers=HEADERS
    ).status_code == 200

    trash = _trash(client)
    assert entry_id in {item["entry_id"] for item in trash["entries"]}

    restored = client.post(
        f"/api/v1/trash/entries/{entry_id}/restore", headers=HEADERS
    )
    assert restored.status_code == 200
    assert client.get(f"/api/v1/entries/{entry_id}", headers=HEADERS).status_code == 200

    client.delete(f"/api/v1/entries/{entry_id}", headers=HEADERS)
    purged = client.delete(
        f"/api/v1/trash/entries/{entry_id}", headers=HEADERS
    )
    assert purged.status_code == 200
    db = client.app.state.db
    row = db.conn.execute(
        "SELECT id FROM entries WHERE id = ?", (entry_id,)
    ).fetchone()
    assert row is None


def test_trash_requires_auth(client):
    assert client.get("/api/v1/trash").status_code == 401
