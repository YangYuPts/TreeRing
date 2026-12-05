"""阶段一：实体抽取与关联、语义检索、关键词检索。"""

from __future__ import annotations

import time

HEADERS = {"Authorization": "Bearer test-token"}


def _submit(client, content: str) -> tuple[dict, dict]:
    created = client.post(
        "/api/v1/entries", json={"content": content}, headers=HEADERS
    ).json()
    deadline = time.time() + 5.0
    while time.time() < deadline:
        task = client.get(
            f"/api/v1/tasks/{created['task_id']}", headers=HEADERS
        ).json()
        if task["status"] in {"done", "failed"}:
            assert task["status"] == "done", task
            return created, task
        time.sleep(0.02)
    raise AssertionError("任务未在超时内完成")


def test_entities_extracted_and_linked(client):
    content = "去年冬天我妈住院那阵子，我每天下班都往医院跑"
    _, task = _submit(client, content)
    assert task["entities_created"] >= 1

    timeline = client.get("/api/v1/timeline", headers=HEADERS).json()
    names = {name for item in timeline["items"] for name in item["entity_names"]}
    assert "医院" in names
    assert "母亲" in names

    event_id = timeline["items"][0]["event_id"]
    event = client.get(f"/api/v1/events/{event_id}", headers=HEADERS).json()
    entity_names = {entity["name"] for entity in event["entities"]}
    assert {"医院", "母亲"} <= entity_names


def test_semantic_search_hits_source_entry(client):
    content = "去年冬天我妈住院那阵子，我每天下班都往医院跑"
    created, _ = _submit(client, content)

    body = client.post(
        "/api/v1/search/semantic",
        json={"query": content, "limit": 5},
        headers=HEADERS,
    ).json()
    assert body["items"], body
    top = body["items"][0]
    assert top["kind"] == "entry"
    assert top["id"] == created["entry_id"]
    assert top["distance"] <= 1e-3


def test_semantic_search_scope_events(client):
    content = "去年冬天我妈住院那阵子，我每天下班都往医院跑"
    _submit(client, content)

    body = client.post(
        "/api/v1/search/semantic",
        json={"query": "住院", "scope": "events", "limit": 5},
        headers=HEADERS,
    ).json()
    assert body["items"], body
    assert all(item["kind"] == "event" for item in body["items"])


def test_keyword_search_matches_entries_and_events(client):
    content = "去年冬天我妈住院那阵子，我每天下班都往医院跑"
    _submit(client, content)

    body = client.post(
        "/api/v1/search/keyword", json={"query": "医院"}, headers=HEADERS
    ).json()
    kinds = {item["kind"] for item in body["items"]}
    assert kinds == {"entry", "event"}
    assert any("医院" in item.get("content", "") for item in body["items"])


def test_search_requires_auth(client):
    assert (
        client.post("/api/v1/search/semantic", json={"query": "x"}).status_code == 401
    )
    assert client.post("/api/v1/search/keyword", json={"query": "x"}).status_code == 401


def test_vec_table_rebuilt_when_metric_changes(tmp_path):
    from models.db import Database

    db = Database(tmp_path / "vec.db", embed_dim=8)
    try:
        db.ensure_vec(8)
        db.conn.execute("DROP TABLE vec_entries")
        db.conn.execute(
            "CREATE VIRTUAL TABLE vec_entries USING vec0("
            "entry_id TEXT PRIMARY KEY, embedding FLOAT[8])"
        )
        db.ensure_vec(8)  # 没有 cosine 时应当丢弃重建
        sql = db.conn.execute(
            "SELECT sql FROM sqlite_master WHERE name = 'vec_entries'"
        ).fetchone()[0]
        assert "cosine" in sql
        assert "FLOAT[8]" in sql
    finally:
        db.close()
