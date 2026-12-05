"""设置页接口：默认值、热更新、密钥写 .env（不入库）。"""

from __future__ import annotations

import json
import sqlite3

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

HEADERS = {"Authorization": "Bearer test-token"}


def test_settings_defaults_are_fake(client) -> None:
    resp = client.get("/api/v1/settings", headers=HEADERS)
    assert resp.status_code == 200
    data = resp.json()
    assert data["primary"]["provider"] == "fake"
    assert data["fallback"] is None
    assert data["embedding"]["dim"] == 8
    assert data["api_key"] == {"configured": False, "hint": None}
    assert data["proactive"] == {"trigger": "on_open", "limit": 1}
    assert data["ui"] == {"confirm_delete": True}


def test_patch_confirm_delete_persists(client) -> None:
    resp = client.patch(
        "/api/v1/settings",
        json={"ui": {"confirm_delete": False}},
        headers=HEADERS,
    )
    assert resp.status_code == 200
    assert resp.json()["ui"]["confirm_delete"] is False
    again = client.get("/api/v1/settings", headers=HEADERS).json()
    assert again["ui"]["confirm_delete"] is False


def test_settings_requires_token(client) -> None:
    assert client.get("/api/v1/settings").status_code == 401


def test_patch_proactive_persists(client) -> None:
    resp = client.patch(
        "/api/v1/settings",
        json={"proactive": {"trigger": "weekly", "limit": 3}},
        headers=HEADERS,
    )
    assert resp.status_code == 200
    assert resp.json()["proactive"] == {"trigger": "weekly", "limit": 3}
    again = client.get("/api/v1/settings", headers=HEADERS).json()
    assert again["proactive"]["trigger"] == "weekly"


def test_patch_invalid_model_rejected(client) -> None:
    resp = client.patch(
        "/api/v1/settings",
        json={"primary": {"provider": "deepseek", "model": "", "base_url": ""}},
        headers=HEADERS,
    )
    assert resp.status_code == 400
    body = resp.json()
    assert body["error"]["code"] == "invalid_settings"


def test_embedding_dim_change_rebuilds_vec_table(client, tmp_path) -> None:
    resp = client.patch(
        "/api/v1/settings",
        json={"embedding": {"provider": "fake", "model": "", "base_url": "", "dim": 16}},
        headers=HEADERS,
    )
    assert resp.status_code == 200
    assert resp.json()["embedding"]["dim"] == 16

    db = sqlite3.connect(tmp_path / "test.db")
    sql = db.execute(
        "SELECT sql FROM sqlite_master WHERE name='vec_entries'"
    ).fetchone()[0]
    db.close()
    assert "FLOAT[16]" in sql


def test_models_endpoint_lists_deepseek(client) -> None:
    resp = client.get("/api/v1/settings/models", headers=HEADERS)
    assert resp.status_code == 200
    data = resp.json()
    models = [m["model"] for m in data["chat"] if m["provider"] == "deepseek"]
    assert "deepseek-chat" in models
    assert data["deepseek_key_configured"] is False


def test_api_key_written_to_env_not_db(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AI_API_KEY", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("AUTH_TOKEN=keep-me\n", encoding="utf-8")
    settings = Settings(
        auth_token="test-token",
        db_path=tmp_path / "t.db",
        embed_dim=8,
        log_level="WARNING",
        env_file_path=env_file,
    )
    with TestClient(create_app(settings)) as client:
        resp = client.patch(
            "/api/v1/settings",
            json={"api_key": "sk-test-1234567890"},
            headers=HEADERS,
        )
        assert resp.status_code == 200
        assert resp.json()["api_key"] == {"configured": True, "hint": "…7890"}
        fetched = client.get("/api/v1/settings", headers=HEADERS).json()
        assert "sk-test-1234567890" not in json.dumps(fetched)

    text = env_file.read_text(encoding="utf-8")
    assert "AUTH_TOKEN=keep-me" in text
    assert "AI_API_KEY=sk-test-1234567890" in text

    db = sqlite3.connect(tmp_path / "t.db")
    rows = db.execute("SELECT value FROM app_settings").fetchall()
    db.close()
    assert all("sk-test" not in row[0] for row in rows)
    monkeypatch.delenv("AI_API_KEY", raising=False)
