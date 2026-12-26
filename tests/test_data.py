"""用户数据导入导出：导出快照、覆盖导入、导入前自动备份、非法文件不动数据。"""

from __future__ import annotations

import json
import time

HEADERS = {"Authorization": "Bearer test-token"}
CONTENT_A = "去年冬天我妈住院那阵子，我每天下班都往医院跑"
CONTENT_B = "2023 年夏天我换了工作，去了另一家公司"
CONTENT_C = "2024 年春天我学会了游泳"


def _wait_task(client, task_id: str, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        payload = client.get(f"/api/v1/tasks/{task_id}", headers=HEADERS).json()
        if payload["status"] in {"done", "failed"}:
            return payload
        time.sleep(0.02)
    raise AssertionError("任务未在超时内完成")


def _add_entry(client, content: str) -> str:
    response = client.post(
        "/api/v1/entries", json={"content": content}, headers=HEADERS
    )
    assert response.status_code == 202, response.text
    task = _wait_task(client, response.json()["task_id"])
    assert task["status"] == "done", task
    return response.json()["entry_id"]


def _entries(client) -> list[dict]:
    response = client.get("/api/v1/entries?limit=100", headers=HEADERS)
    assert response.status_code == 200
    return response.json()["items"]


def _wait_vectors(client, entries: int, events: int, timeout: float = 8.0) -> dict:
    deadline = time.time() + timeout
    last: dict = {}
    while time.time() < deadline:
        meta = client.get("/api/v1/meta", headers=HEADERS).json()
        last = meta.get("vectors") or {}
        tables = last.get("tables") or {}
        got_entries = (tables.get("vec_entries") or {}).get("count")
        got_events = (tables.get("vec_events") or {}).get("count")
        if got_entries == entries and got_events == events:
            return last
        time.sleep(0.02)
    raise AssertionError(f"向量未在超时内重建：{last}")


def test_export_requires_token_and_contains_user_data(client) -> None:
    assert client.get("/api/v1/data/export").status_code == 401
    _add_entry(client, CONTENT_A)

    response = client.get("/api/v1/data/export", headers=HEADERS)
    assert response.status_code == 200
    disposition = response.headers["content-disposition"]
    assert "attachment" in disposition
    assert "treering-backup-" in disposition
    payload = response.json()
    assert payload["format"] == "treering-export"
    assert payload["version"] == 1
    tables = payload["tables"]
    assert len(tables["entries"]) == 1
    assert len(tables["events"]) >= 1
    assert len(tables["entities"]) >= 1
    # 设置、密钥、任务队列与向量缓存不进备份
    for excluded in ("app_settings", "pipeline_jobs", "vec_entries", "vec_events"):
        assert excluded not in tables
    assert "test-token" not in response.text


def test_import_restores_export_backup_and_reembeds(client, settings) -> None:
    _add_entry(client, CONTENT_A)
    _add_entry(client, CONTENT_B)
    exported = client.get("/api/v1/data/export", headers=HEADERS).json()
    event_count = len(exported["tables"]["events"])
    assert len(exported["tables"]["entries"]) == 2

    # 改设置 + 再加一条：导入后设置保留、新增的第三条被覆盖
    patched = client.patch(
        "/api/v1/settings",
        json={"trash": {"retention_days": 7}},
        headers=HEADERS,
    )
    assert patched.status_code == 200, patched.text
    _add_entry(client, CONTENT_C)
    assert len(_entries(client)) == 3

    response = client.post("/api/v1/data/import", json=exported, headers=HEADERS)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["ok"] is True
    assert result["counts"]["entries"] == 2
    assert result["counts"]["events"] == event_count
    assert result["reembed"] == "started"
    assert result["backup_file"].startswith("backups/pre-import-")

    backup_path = settings.db_path.parent / result["backup_file"]
    assert backup_path.exists()
    backup = json.loads(backup_path.read_text(encoding="utf-8"))
    assert len(backup["tables"]["entries"]) == 3
    assert any(
        CONTENT_C in (row.get("content") or "")
        for row in backup["tables"]["entries"]
    )

    contents = [item["content"] for item in _entries(client)]
    assert sorted(contents) == sorted([CONTENT_A, CONTENT_B])
    cfg = client.get("/api/v1/settings", headers=HEADERS).json()
    assert cfg["trash"]["retention_days"] == 7

    # 向量缓存被清空后由后台任务重建
    vectors = _wait_vectors(client, 2, event_count)
    assert vectors["tables"]["vec_entries"]["count"] == 2
    assert vectors["tables"]["vec_events"]["count"] == event_count


def test_invalid_import_keeps_existing_data(client) -> None:
    _add_entry(client, CONTENT_A)
    exported = client.get("/api/v1/data/export", headers=HEADERS).json()

    bad_body = client.post(
        "/api/v1/data/import",
        content=b"not json",
        headers={**HEADERS, "Content-Type": "application/json"},
    )
    assert bad_body.status_code == 400
    assert bad_body.json()["error"]["code"] == "invalid_export"

    missing = json.loads(json.dumps(exported))
    del missing["tables"]["topics"]
    response = client.post("/api/v1/data/import", json=missing, headers=HEADERS)
    assert response.status_code == 400
    assert "topics" in response.json()["error"]["message"]

    unknown = json.loads(json.dumps(exported))
    unknown["tables"]["entries"][0]["evil"] = "x"
    response = client.post("/api/v1/data/import", json=unknown, headers=HEADERS)
    assert response.status_code == 400
    assert "evil" in response.json()["error"]["message"]

    # 引用缺失：事件来源指向不存在的 entry → 写入事务失败并回滚
    broken = json.loads(json.dumps(exported))
    broken["tables"]["entries"] = []
    response = client.post("/api/v1/data/import", json=broken, headers=HEADERS)
    assert response.status_code == 400
    assert "未改动" in response.json()["error"]["message"]

    assert [item["content"] for item in _entries(client)] == [CONTENT_A]
