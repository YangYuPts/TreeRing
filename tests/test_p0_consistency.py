"""P0 数据可信性：幂等、任务持久化、派生数据一致、时区、向量失效、设置原子性。"""

from __future__ import annotations

import time

from app.ids import uuid7
from app.timeutil import now_iso
from pipeline.worker import PipelineWorker

HEADERS = {"Authorization": "Bearer test-token"}
ENTRY = "去年冬天我妈住院那阵子，我每天下班都往医院跑"


def _wait(client, task_id: str, timeout: float = 10.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = client.get(f"/api/v1/tasks/{task_id}", headers=HEADERS).json()
        if body.get("status") in {"done", "failed"}:
            return body
        time.sleep(0.05)
    raise AssertionError(f"任务超时：{task_id}")


def _insert_event(client, *, start_time, precision="day", title="手工事件") -> str:
    db = client.app.state.db
    event_id = uuid7()
    now = now_iso()
    with db.write(immediate=True) as conn:
        conn.execute(
            "INSERT INTO events (id, title, description, start_time, time_precision,"
            " status, created_at, updated_at, revision)"
            " VALUES (?,?,?,?,?,'active',?,?,1)",
            (event_id, title, None, start_time, precision, now, now),
        )
    return event_id


def test_post_entry_is_idempotent(client) -> None:
    body = {
        "content": ENTRY,
        "source_channel": "web",
        "idempotency_key": "astrbot-msg-1",
    }
    first = client.post("/api/v1/entries", json=body, headers=HEADERS)
    second = client.post("/api/v1/entries", json=body, headers=HEADERS)
    assert first.status_code == second.status_code == 202
    assert first.json()["entry_id"] == second.json()["entry_id"]
    assert client.get("/api/v1/entries", headers=HEADERS).json()["total"] == 1


def test_job_survives_worker_restart(client) -> None:
    task_id = client.post(
        "/api/v1/entries",
        json={"content": ENTRY, "source_channel": "web"},
        headers=HEADERS,
    ).json()["task_id"]
    assert _wait(client, task_id)["status"] == "done"

    db = client.app.state.db
    # 新 worker 实例（模拟进程重启后重新读取任务表）
    fresh = PipelineWorker(db, client.app.state.bundle)
    task = fresh.get_task(task_id)
    assert task is not None
    assert task["status"] == "done"
    assert task["entry_id"]


def test_failed_job_can_be_retried(client) -> None:
    task_id = client.post(
        "/api/v1/entries",
        json={"content": ENTRY, "source_channel": "web"},
        headers=HEADERS,
    ).json()["task_id"]
    assert _wait(client, task_id)["status"] == "done"

    db = client.app.state.db
    with db.write(immediate=True) as conn:
        conn.execute(
            "UPDATE pipeline_jobs SET status = 'failed', attempts = 5,"
            " last_error = 'boom' WHERE id = ?",
            (task_id,),
        )
    resp = client.post(f"/api/v1/tasks/{task_id}/retry", headers=HEADERS)
    assert resp.status_code == 200
    _wait(client, task_id)
    # 抽取是幂等的：重试不会重复写事件
    events = client.get("/api/v1/timeline", headers=HEADERS).json()["items"]
    assert len(events) == 1


def test_patch_event_recomputes_chapters(client) -> None:
    task_id = client.post(
        "/api/v1/entries",
        json={"content": ENTRY, "source_channel": "web"},
        headers=HEADERS,
    ).json()["task_id"]
    _wait(client, task_id)
    item = client.get("/api/v1/timeline", headers=HEADERS).json()["items"][0]
    event_id = item["event_id"]

    resp = client.patch(
        f"/api/v1/events/{event_id}",
        json={"start_time": "2020-05-01T00:00:00+08:00", "time_precision": "day"},
        headers=HEADERS,
    )
    assert resp.status_code == 200, resp.text
    db = client.app.state.db
    with db.read() as conn:
        names = [
            row["name"]
            for row in conn.execute(
                "SELECT c.name FROM event_chapters ec JOIN chapters c"
                " ON c.id = ec.chapter_id WHERE ec.event_id = ?",
                (event_id,),
            ).fetchall()
        ]
    assert any(name.startswith("2020") for name in names)


def test_merge_removes_merged_event_vectors(client) -> None:
    task_id = client.post(
        "/api/v1/entries",
        json={"content": ENTRY, "source_channel": "web"},
        headers=HEADERS,
    ).json()["task_id"]
    _wait(client, task_id)
    entry_id = client.get("/api/v1/entries", headers=HEADERS).json()["items"][0]["id"]

    started = client.post(
        "/api/v1/chat/start", json={"entry_id": entry_id}, headers=HEADERS
    ).json()
    answer = client.post(
        "/api/v1/chat/message",
        json={
            "session_id": started["session_id"],
            "content": "在市中心医院，十二月二十号左右",
        },
        headers=HEADERS,
    )
    assert answer.status_code == 200, answer.text
    db = client.app.state.db
    with db.read() as conn:
        merged = [
            row["id"]
            for row in conn.execute(
                "SELECT id FROM events WHERE status = 'merged'"
            ).fetchall()
        ]
        assert merged
        for event_id in merged:
            row = conn.execute(
                "SELECT COUNT(*) FROM vec_events WHERE event_id = ?", (event_id,)
            ).fetchone()
            assert row[0] == 0


def test_same_dim_new_model_rebuilds_vectors(client) -> None:
    task_id = client.post(
        "/api/v1/entries",
        json={"content": ENTRY, "source_channel": "web"},
        headers=HEADERS,
    ).json()["task_id"]
    _wait(client, task_id)

    settings = client.get("/api/v1/settings", headers=HEADERS).json()
    providers = []
    for provider in settings["providers"]:
        if provider["id"] == "fake-embedding":
            provider = {**provider, "model": "fake-embedding-v2"}
        providers.append(provider)
    resp = client.patch(
        "/api/v1/settings",
        json={"providers": providers, "roles": settings["roles"]},
        headers=HEADERS,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["vector"]["rebuilt"] is True
    assert resp.json()["vector"]["model"] == "fake-embedding-v2"

    db = client.app.state.db
    with db.read() as conn:
        count = conn.execute("SELECT COUNT(*) FROM vec_entries").fetchone()[0]
    assert count == 0  # 旧模型向量不能继续被检索到


def test_year_filter_uses_local_timezone(client) -> None:
    # UTC 2024-12-31 16:30 = 上海 2025-01-01 00:30
    event_id = _insert_event(
        client, start_time="2024-12-31T16:30:00+00:00", precision="day"
    )
    in_2025 = client.get("/api/v1/timeline?year=2025", headers=HEADERS).json()
    in_2024 = client.get("/api/v1/timeline?year=2024", headers=HEADERS).json()
    assert any(item["event_id"] == event_id for item in in_2025["items"])
    assert all(item["event_id"] != event_id for item in in_2024["items"])
    assert in_2025["timezone"] == "Asia/Shanghai"


def test_event_without_time_is_not_lost(client) -> None:
    event_id = _insert_event(
        client, start_time=None, precision="unknown", title="没有时间的往事"
    )
    body = client.get("/api/v1/timeline", headers=HEADERS).json()
    item = next(i for i in body["items"] if i["event_id"] == event_id)
    assert item["time_unknown"] is True


def test_settings_patch_is_atomic_on_invalid_timezone(client) -> None:
    before = client.get("/api/v1/settings", headers=HEADERS).json()
    resp = client.patch(
        "/api/v1/settings", json={"ui": {"timezone": "Not/AZone"}}, headers=HEADERS
    )
    assert resp.status_code == 400
    after = client.get("/api/v1/settings", headers=HEADERS).json()
    assert after["ui"] == before["ui"] == {
        "confirm_delete": True,
        "timezone": "Asia/Shanghai",
    }
