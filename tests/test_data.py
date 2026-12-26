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
    assert payload["scope"] == "data"
    assert "settings" not in payload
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


def _fake_providers(dim: int = 8) -> list[dict]:
    return [
        {
            "id": "fake-chat",
            "kind": "chat",
            "type": "fake",
            "name": "Fake Chat",
            "model": "fake-chat",
        },
        {
            "id": "fake-embed",
            "kind": "embedding",
            "type": "fake",
            "name": "Fake Embed",
            "model": "fake-embed",
            "dim": dim,
        },
    ]


def _full_settings_payload() -> dict:
    return {
        "providers": _fake_providers(),
        "roles": {
            "chat_primary": "fake-chat",
            "chat_fallbacks": [],
            "embedding": "fake-embed",
        },
        "trash": {"retention_days": 11},
        "ui": {"confirm_delete": False, "timezone": "Asia/Tokyo"},
        "proactive": {"trigger": "off", "limit": 3},
    }


def test_full_backup_without_password_omits_secrets(
    client, settings, monkeypatch
) -> None:
    monkeypatch.delenv("TREERING_KEY_FAKE_CHAT", raising=False)
    monkeypatch.delenv("AI_API_KEY", raising=False)
    patched = client.patch(
        "/api/v1/settings",
        json={**_full_settings_payload(), "provider_keys": {"fake-chat": "sk-full-secret-123456"}},
        headers=HEADERS,
    )
    assert patched.status_code == 200, patched.text
    _add_entry(client, CONTENT_A)
    _add_entry(client, CONTENT_B)

    # 仅数据导出：不含设置与密钥
    data_only = client.get("/api/v1/data/export", headers=HEADERS)
    assert data_only.status_code == 200
    assert "sk-full-secret-123456" not in data_only.text
    assert "settings" not in data_only.json()

    # 完整导出（GET 或 POST 不带密码）：带设置值，但绝不带 API Key
    exported_resp = client.get("/api/v1/data/export?scope=full", headers=HEADERS)
    assert exported_resp.status_code == 200
    assert "treering-full-backup-" in exported_resp.headers["content-disposition"]
    assert ".encrypted." not in exported_resp.headers["content-disposition"]
    exported = exported_resp.json()
    assert exported["scope"] == "full"
    assert "secrets" not in exported["settings"]
    assert exported["settings"]["values"]["trash"]["retention_days"] == 11
    assert exported["settings"]["values"]["ui"]["timezone"] == "Asia/Tokyo"
    assert "sk-full-secret-123456" not in exported_resp.text
    assert "app_settings" not in exported["tables"]
    event_count = len(exported["tables"]["events"])

    no_password = client.post(
        "/api/v1/data/export",
        json={"scope": "full", "password": ""},
        headers=HEADERS,
    )
    assert no_password.status_code == 200
    assert "secrets" not in no_password.json()["settings"]
    assert "sk-full-secret-123456" not in no_password.text

    # 改掉设置、换掉 Key、再加一条记录
    changed = client.patch(
        "/api/v1/settings",
        json={
            **_full_settings_payload(),
            "trash": {"retention_days": 2},
            "ui": {"confirm_delete": True, "timezone": "Asia/Shanghai"},
            "proactive": {"trigger": "on_open", "limit": 1},
            "provider_keys": {"fake-chat": "sk-changed-999999"},
        },
        headers=HEADERS,
    )
    assert changed.status_code == 200, changed.text
    _add_entry(client, CONTENT_C)
    assert len(_entries(client)) == 3

    # 用「仅导入数据」恢复完整备份：数据恢复，设置与 Key 保持改动后的值
    data_restore = client.post(
        "/api/v1/data/import?scope=data", json=exported, headers=HEADERS
    )
    assert data_restore.status_code == 200, data_restore.text
    assert data_restore.json()["settings_restored"] is False
    assert data_restore.json()["secrets_restored"] is False
    kept = client.get("/api/v1/settings", headers=HEADERS).json()
    assert kept["trash"]["retention_days"] == 2
    assert kept["ui"]["timezone"] == "Asia/Shanghai"
    assert sorted(item["content"] for item in _entries(client)) == sorted(
        [CONTENT_A, CONTENT_B]
    )

    # 完整导入未加密备份：设置恢复，密钥因备份里没有而保留当前环境的 Key
    response = client.post(
        "/api/v1/data/import?scope=full", json=exported, headers=HEADERS
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["scope"] == "full"
    assert result["settings_restored"] is True
    assert result["secrets_restored"] is False
    assert result["counts"]["entries"] == 2
    assert result["reembed"] == "started"

    cfg = client.get("/api/v1/settings", headers=HEADERS).json()
    assert cfg["trash"]["retention_days"] == 11
    assert cfg["ui"] == {"confirm_delete": False, "timezone": "Asia/Tokyo"}
    assert cfg["proactive"] == {"trigger": "off", "limit": 3}
    assert cfg["roles"]["chat_primary"] == "fake-chat"
    assert cfg["roles"]["embedding"] == "fake-embed"
    primary = next(p for p in cfg["providers"] if p["id"] == "fake-chat")
    assert primary["key"] == {"configured": True, "hint": "…9999"}
    env_text = settings.env_file_path.read_text(encoding="utf-8")
    assert "TREERING_KEY_FAKE_CHAT=sk-changed-999999" in env_text
    assert "sk-full-secret-123456" not in env_text

    backup_path = settings.db_path.parent / result["backup_file"]
    backup = json.loads(backup_path.read_text(encoding="utf-8"))
    assert backup["scope"] == "full"
    assert backup["settings"]["secrets"]["TREERING_KEY_FAKE_CHAT"] == "sk-changed-999999"
    assert len(backup["tables"]["entries"]) == 2

    assert sorted(item["content"] for item in _entries(client)) == sorted(
        [CONTENT_A, CONTENT_B]
    )
    _wait_vectors(client, 2, event_count)


def test_encrypted_backup_roundtrip_with_password(
    client, settings, monkeypatch
) -> None:
    monkeypatch.delenv("TREERING_KEY_FAKE_CHAT", raising=False)
    monkeypatch.delenv("AI_API_KEY", raising=False)
    patched = client.patch(
        "/api/v1/settings",
        json={
            **_full_settings_payload(),
            "provider_keys": {"fake-chat": "sk-encrypted-secret-7890"},
        },
        headers=HEADERS,
    )
    assert patched.status_code == 200, patched.text
    _add_entry(client, CONTENT_A)
    _add_entry(client, CONTENT_B)
    data_export = client.get("/api/v1/data/export", headers=HEADERS).json()
    event_count = len(data_export["tables"]["events"])

    # 密码太短被拒绝
    short = client.post(
        "/api/v1/data/export",
        json={"scope": "full", "password": "123"},
        headers=HEADERS,
    )
    assert short.status_code == 400
    assert short.json()["error"]["code"] == "invalid_password"

    # 加密导出完整备份：整份是信封，不含明文字段、表数据与 Key
    exported_resp = client.post(
        "/api/v1/data/export",
        json={"scope": "full", "password": "correct-horse-1"},
        headers=HEADERS,
    )
    assert exported_resp.status_code == 200, exported_resp.text
    assert "treering-full-backup-" in exported_resp.headers["content-disposition"]
    assert exported_resp.headers["content-disposition"].endswith('.encrypted.json"')
    envelope = exported_resp.json()
    assert envelope["format"] == "treering-export-encrypted"
    assert envelope["version"] == 1
    assert envelope["cipher"] == "aes-256-gcm"
    assert envelope["kdf"] == "pbkdf2-sha256"
    assert envelope["iterations"] >= 600_000
    assert "tables" not in envelope
    assert "settings" not in envelope
    assert "sk-encrypted-secret-7890" not in exported_resp.text

    # 加密的仅数据备份：解密后不含设置；不能用于完整导入
    data_encrypted = client.post(
        "/api/v1/data/export",
        json={"scope": "data", "password": "correct-horse-1"},
        headers=HEADERS,
    ).json()
    assert data_encrypted["format"] == "treering-export-encrypted"
    reject = client.post(
        "/api/v1/data/import?scope=full",
        json={"backup": data_encrypted, "password": "correct-horse-1"},
        headers=HEADERS,
    )
    assert reject.status_code == 400
    assert "不含设置" in reject.json()["error"]["message"]

    # 改设置、换 Key、加一条记录
    changed = client.patch(
        "/api/v1/settings",
        json={
            **_full_settings_payload(),
            "trash": {"retention_days": 2},
            "provider_keys": {"fake-chat": "sk-new-key-1111"},
        },
        headers=HEADERS,
    )
    assert changed.status_code == 200, changed.text
    _add_entry(client, CONTENT_C)
    entries_before = _entries(client)
    settings_before = client.get("/api/v1/settings", headers=HEADERS).json()
    env_before = settings.env_file_path.read_text(encoding="utf-8")

    # 未提供密码、密码错误：拒绝且数据与设置都不动
    missing = client.post(
        "/api/v1/data/import?scope=full", json=envelope, headers=HEADERS
    )
    assert missing.status_code == 400
    assert missing.json()["error"]["code"] == "invalid_backup_password"
    wrong = client.post(
        "/api/v1/data/import?scope=full",
        json={"backup": envelope, "password": "wrong-password"},
        headers=HEADERS,
    )
    assert wrong.status_code == 400
    assert wrong.json()["error"]["code"] == "invalid_backup_password"
    assert _entries(client) == entries_before
    assert client.get("/api/v1/settings", headers=HEADERS).json() == settings_before
    assert settings.env_file_path.read_text(encoding="utf-8") == env_before

    # 仅导入数据（加密完整备份需带密码）：数据恢复，设置与 Key 保持改动后的值
    data_restore = client.post(
        "/api/v1/data/import?scope=data",
        json={"backup": envelope, "password": "correct-horse-1"},
        headers=HEADERS,
    )
    assert data_restore.status_code == 200, data_restore.text
    assert data_restore.json()["settings_restored"] is False
    assert data_restore.json()["secrets_restored"] is False
    kept = client.get("/api/v1/settings", headers=HEADERS).json()
    assert kept["trash"]["retention_days"] == 2
    assert sorted(item["content"] for item in _entries(client)) == sorted(
        [CONTENT_A, CONTENT_B]
    )

    # 完整导入（带密码）：设置、密钥与数据全部恢复
    response = client.post(
        "/api/v1/data/import?scope=full",
        json={"backup": envelope, "password": "correct-horse-1"},
        headers=HEADERS,
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["scope"] == "full"
    assert result["settings_restored"] is True
    assert result["secrets_restored"] is True
    assert result["counts"]["entries"] == 2
    assert result["reembed"] == "started"

    cfg = client.get("/api/v1/settings", headers=HEADERS).json()
    assert cfg["trash"]["retention_days"] == 11
    assert cfg["ui"] == {"confirm_delete": False, "timezone": "Asia/Tokyo"}
    primary = next(p for p in cfg["providers"] if p["id"] == "fake-chat")
    assert primary["key"] == {"configured": True, "hint": "…7890"}
    env_text = settings.env_file_path.read_text(encoding="utf-8")
    assert "TREERING_KEY_FAKE_CHAT=sk-encrypted-secret-7890" in env_text
    assert "sk-new-key-1111" not in env_text

    # 导入前自动备份的是当时的完整状态（含当时的 Key）
    backup_path = settings.db_path.parent / result["backup_file"]
    backup = json.loads(backup_path.read_text(encoding="utf-8"))
    assert backup["scope"] == "full"
    assert backup["settings"]["secrets"]["TREERING_KEY_FAKE_CHAT"] == "sk-new-key-1111"

    assert sorted(item["content"] for item in _entries(client)) == sorted(
        [CONTENT_A, CONTENT_B]
    )
    _wait_vectors(client, 2, event_count)


def test_import_wrong_password_attempts_are_limited(client, monkeypatch) -> None:
    monkeypatch.delenv("AI_API_KEY", raising=False)
    _add_entry(client, CONTENT_A)
    envelope = client.post(
        "/api/v1/data/export",
        json={"scope": "data", "password": "correct-horse-1"},
        headers=HEADERS,
    ).json()
    assert envelope["format"] == "treering-export-encrypted"

    def attempt(password: str):
        return client.post(
            "/api/v1/data/import?scope=data",
            json={"backup": envelope, "password": password},
            headers=HEADERS,
        )

    # 连续错 2 次（提示剩余次数），之后输对一次：计数清零
    first = attempt("wrong-password")
    assert first.status_code == 400
    assert first.json()["error"]["code"] == "invalid_backup_password"
    assert "还可再试 4 次" in first.json()["error"]["message"]
    second = attempt("wrong-password")
    assert second.status_code == 400
    assert "还可再试 3 次" in second.json()["error"]["message"]
    ok = attempt("correct-horse-1")
    assert ok.status_code == 200, ok.text
    assert ok.json()["counts"]["entries"] == 1
    # 清零后再错一次又是 4 次机会
    after_reset = attempt("wrong-password")
    assert after_reset.status_code == 400
    assert "还可再试 4 次" in after_reset.json()["error"]["message"]

    # 再错 3 次到 4 次，第 5 次错误触发锁定（429 + Retry-After）
    for _ in range(3):
        assert attempt("wrong-password").status_code == 400
    locked = attempt("wrong-password")
    assert locked.status_code == 429
    body = locked.json()["error"]
    assert body["code"] == "too_many_attempts"
    assert "分钟后再试" in body["message"]
    retry_after = int(locked.headers["Retry-After"])
    assert 0 < retry_after <= 900
    # 锁定期间即使密码正确也拒绝
    still_locked = attempt("correct-horse-1")
    assert still_locked.status_code == 429
    assert still_locked.json()["error"]["code"] == "too_many_attempts"

    # 冷却期结束后恢复尝试，正确密码可以导入
    limiter = client.app.state.import_limiter
    limiter.clock = lambda: 10**12
    unlocked = attempt("correct-horse-1")
    assert unlocked.status_code == 200, unlocked.text
    assert unlocked.json()["ok"] is True


def test_full_import_rejects_data_only_and_invalid_settings(
    client, settings, monkeypatch
) -> None:
    monkeypatch.delenv("TREERING_KEY_FAKE_CHAT", raising=False)
    _add_entry(client, CONTENT_A)
    data_export = client.get("/api/v1/data/export", headers=HEADERS).json()
    _add_entry(client, CONTENT_B)
    entries_before = sorted(item["content"] for item in _entries(client))
    settings_before = client.get("/api/v1/settings", headers=HEADERS).json()

    # 仅数据文件不能用于完整导入
    response = client.post(
        "/api/v1/data/import?scope=full", json=data_export, headers=HEADERS
    )
    assert response.status_code == 400
    assert "不含设置" in response.json()["error"]["message"]

    full = client.get("/api/v1/data/export?scope=full", headers=HEADERS).json()

    # 设置项取值不合法
    bad = json.loads(json.dumps(full))
    bad["settings"]["values"]["trash"] = {"retention_days": 99999}
    response = client.post("/api/v1/data/import?scope=full", json=bad, headers=HEADERS)
    assert response.status_code == 400
    assert "回收站" in response.json()["error"]["message"]

    # 设置项名称未知
    bad = json.loads(json.dumps(full))
    bad["settings"]["values"]["server_command"] = "rm -rf /"
    response = client.post("/api/v1/data/import?scope=full", json=bad, headers=HEADERS)
    assert response.status_code == 400
    assert "未知配置项" in response.json()["error"]["message"]

    # 只允许 AI 密钥变量，不能借备份改写 AUTH_TOKEN 等
    bad = json.loads(json.dumps(full))
    bad["settings"]["secrets"] = {"AUTH_TOKEN": "hijacked"}
    response = client.post("/api/v1/data/import?scope=full", json=bad, headers=HEADERS)
    assert response.status_code == 400
    assert "变量名" in response.json()["error"]["message"]

    # 提供商类型未知
    bad = json.loads(json.dumps(full))
    bad["settings"]["values"]["providers"] = [
        *_fake_providers(),
        {"id": "weird", "kind": "chat", "type": "nope", "model": "x"},
    ]
    bad["settings"]["values"]["roles"] = {
        "chat_primary": "fake-chat",
        "chat_fallbacks": [],
        "embedding": "fake-embed",
    }
    response = client.post("/api/v1/data/import?scope=full", json=bad, headers=HEADERS)
    assert response.status_code == 400
    assert (
        "nope" in response.json()["error"]["message"]
        or "类型" in response.json()["error"]["message"]
    )

    # 未知备份范围
    bad = json.loads(json.dumps(full))
    bad["scope"] = "everything"
    response = client.post("/api/v1/data/import?scope=full", json=bad, headers=HEADERS)
    assert response.status_code == 400
    assert "备份范围" in response.json()["error"]["message"]

    # 以上失败都不改动任何数据与设置
    assert sorted(item["content"] for item in _entries(client)) == entries_before
    assert client.get("/api/v1/settings", headers=HEADERS).json() == settings_before
    assert not (settings.db_path.parent / "backups").exists()
