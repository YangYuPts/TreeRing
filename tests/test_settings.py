"""设置页接口 v2：多提供商、角色绑定、逐提供商 Key 写 .env（不入库）。"""

from __future__ import annotations

import json
import sqlite3

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

HEADERS = {"Authorization": "Bearer test-token"}


def _fake_providers(dim: int = 8) -> list[dict]:
    return [
        {"id": "fake-chat", "kind": "chat", "type": "fake", "name": "Fake 对话", "model": ""},
        {"id": "fake-embed", "kind": "embedding", "type": "fake", "name": "Fake 嵌入", "dim": dim},
    ]


def test_settings_defaults_are_fake(client) -> None:
    resp = client.get("/api/v1/settings", headers=HEADERS)
    assert resp.status_code == 200
    data = resp.json()
    assert data["roles"]["chat_primary"] == "fake-chat"
    assert data["roles"]["embedding"] == "fake-embedding"
    ids = {p["id"] for p in data["providers"]}
    assert {"fake-chat", "fake-embedding"} <= ids
    assert data["embedding"]["dim"] == 8
    assert data["proactive"] == {"trigger": "on_open", "limit": 1}
    assert data["ui"] == {"confirm_delete": True}
    assert any(t["type"] == "deepseek" for t in data["types"])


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


def test_patch_confirm_delete_persists(client) -> None:
    resp = client.patch(
        "/api/v1/settings",
        json={"ui": {"confirm_delete": False}},
        headers=HEADERS,
    )
    assert resp.status_code == 200
    assert resp.json()["ui"]["confirm_delete"] is False


def test_providers_and_roles_roundtrip(client) -> None:
    payload = {
        "providers": _fake_providers(),
        "roles": {"chat_primary": "fake-chat", "chat_fallbacks": [], "embedding": "fake-embed"},
    }
    resp = client.patch("/api/v1/settings", json=payload, headers=HEADERS)
    assert resp.status_code == 200
    data = resp.json()
    assert {p["id"] for p in data["providers"]} == {"fake-chat", "fake-embed"}
    assert data["roles"]["chat_primary"] == "fake-chat"
    assert data["embedding"]["dim"] == 8

    # 删除一个提供商后，引用它的角色应被清空，否则报错
    resp = client.patch(
        "/api/v1/settings",
        json={
            "providers": [_fake_providers()[0]],
            "roles": {"chat_primary": "fake-chat", "embedding": None},
        },
        headers=HEADERS,
    )
    assert resp.status_code == 200
    assert [p["id"] for p in resp.json()["providers"]] == ["fake-chat"]


def test_roles_reference_missing_provider_rejected(client) -> None:
    resp = client.patch(
        "/api/v1/settings",
        json={"roles": {"chat_primary": "does-not-exist"}},
        headers=HEADERS,
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "invalid_settings"


def test_duplicate_provider_rejected(client) -> None:
    providers = _fake_providers()
    providers[1]["id"] = "fake-chat"
    resp = client.patch("/api/v1/settings", json={"providers": providers}, headers=HEADERS)
    assert resp.status_code == 400


def test_embedding_dim_change_rebuilds_vec_table(client, tmp_path) -> None:
    resp = client.patch(
        "/api/v1/settings",
        json={
            "providers": _fake_providers(dim=16),
            "roles": {"chat_primary": "fake-chat", "embedding": "fake-embed"},
        },
        headers=HEADERS,
    )
    assert resp.status_code == 200
    assert resp.json()["embedding"]["dim"] == 16

    db = sqlite3.connect(tmp_path / "test.db")
    sql = db.execute("SELECT sql FROM sqlite_master WHERE name='vec_entries'").fetchone()[0]
    db.close()
    assert "FLOAT[16]" in sql


def test_models_endpoint_lists_deepseek(client) -> None:
    resp = client.get("/api/v1/settings/models", headers=HEADERS)
    assert resp.status_code == 200
    data = resp.json()
    models = [m["model"] for m in data["chat"] if m["provider"] == "deepseek"]
    assert "deepseek-chat" in models
    assert data["deepseek_key_configured"] is False


def test_test_chat_with_explicit_provider(client) -> None:
    resp = client.post(
        "/api/v1/settings/test-chat",
        json={"provider_id": "fake-chat"},
        headers=HEADERS,
    )
    assert resp.status_code == 200
    assert resp.json()["ok"] is True
    assert resp.json()["sample"]


def test_test_chat_unknown_provider(client) -> None:
    resp = client.post(
        "/api/v1/settings/test-chat",
        json={"provider_id": "nope"},
        headers=HEADERS,
    )
    assert resp.status_code == 404


def test_provider_key_written_to_env_not_db(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("TREERING_KEY_MY_DS", raising=False)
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
            json={
                "providers": [
                    {
                        "id": "my-ds",
                        "kind": "chat",
                        "type": "deepseek",
                        "name": "DeepSeek",
                        "model": "deepseek-chat",
                    }
                ],
                "roles": {"chat_primary": "my-ds"},
                "provider_keys": {"my-ds": "sk-test-1234567890"},
            },
            headers=HEADERS,
        )
        assert resp.status_code == 200
        provider = resp.json()["providers"][0]
        assert provider["key"] == {"configured": True, "hint": "…7890"}
        fetched = client.get("/api/v1/settings", headers=HEADERS).json()
        assert "sk-test-1234567890" not in json.dumps(fetched)

    text = env_file.read_text(encoding="utf-8")
    assert "AUTH_TOKEN=keep-me" in text
    assert "TREERING_KEY_MY_DS=sk-test-1234567890" in text

    db = sqlite3.connect(tmp_path / "t.db")
    rows = db.execute("SELECT value FROM app_settings").fetchall()
    db.close()
    assert all("sk-test" not in row[0] for row in rows)
    monkeypatch.delenv("TREERING_KEY_MY_DS", raising=False)
