"""时间线分页与区间查询。"""

from __future__ import annotations

import time

HEADERS = {"Authorization": "Bearer test-token"}


def _seed(client, text: str) -> None:
    created = client.post("/api/v1/entries", json={"content": text}, headers=HEADERS).json()
    for _ in range(200):
        task = client.get(f"/api/v1/tasks/{created['task_id']}", headers=HEADERS).json()
        if task["status"] in {"done", "failed"}:
            return
        time.sleep(0.02)


def test_timeline_cursor_pagination(client):
    _seed(client, "2021年6月大学毕业")
    _seed(client, "2022年7月入职第一家公司")
    _seed(client, "2023年9月搬到杭州")

    first = client.get("/api/v1/timeline?limit=2", headers=HEADERS).json()
    assert len(first["items"]) == 2
    assert first["next_cursor"]
    assert first["total"] >= 3
    assert first["range"]["oldest"] and first["range"]["newest"]

    second = client.get(
        f"/api/v1/timeline?limit=2&cursor={first['next_cursor']}", headers=HEADERS
    ).json()
    assert second["items"]
    ids = {item["event_id"] for item in first["items"]} | {
        item["event_id"] for item in second["items"]
    }
    assert len(ids) == 3


def test_timeline_range(client):
    _seed(client, "2022年7月入职第一家公司")
    payload = client.get(
        "/api/v1/timeline/range?from=2022-01-01T00:00:00%2B08:00"
        "&to=2022-12-31T23:59:59%2B08:00",
        headers=HEADERS,
    ).json()
    assert any("入职" in item["title"] for item in payload["items"])


def test_invalid_cursor(client):
    response = client.get("/api/v1/timeline?cursor=%%%", headers=HEADERS)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_cursor"


def test_timeline_year_filter(client):
    _seed(client, "2021年6月大学毕业")
    _seed(client, "2023年9月搬到杭州")

    data = client.get("/api/v1/timeline?year=2021", headers=HEADERS).json()
    assert data["total"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["start_time"].startswith("2021")

    other = client.get("/api/v1/timeline?year=2022", headers=HEADERS).json()
    assert other["total"] == 0
    assert other["items"] == []


def test_timeline_chapter_filter(client):
    _seed(client, "去年冬天我妈住院那阵子，我每天下班都往医院跑")

    chapters = client.get("/api/v1/chapters", headers=HEADERS).json()["chapters"]
    theme = next(item for item in chapters if item["name"] == "健康")
    data = client.get(
        f"/api/v1/timeline?chapter_id={theme['id']}", headers=HEADERS
    ).json()
    assert data["total"] == 1
    assert data["items"][0]["title"].startswith("去年冬天")
    assert data["filters"]["chapter_id"] == theme["id"]


def test_timeline_entity_filter(client):
    _seed(client, "去年冬天我妈住院那阵子，我每天下班都往医院跑")

    event_id = client.get("/api/v1/timeline", headers=HEADERS).json()["items"][0][
        "event_id"
    ]
    event = client.get(f"/api/v1/events/{event_id}", headers=HEADERS).json()
    mother = next(item for item in event["entities"] if item["name"] == "母亲")

    data = client.get(
        f"/api/v1/timeline?entity_id={mother['id']}", headers=HEADERS
    ).json()
    assert data["total"] == 1
    assert data["items"][0]["event_id"] == event_id

    empty = client.get(
        "/api/v1/timeline?entity_id=does-not-exist", headers=HEADERS
    ).json()
    assert empty["total"] == 0
