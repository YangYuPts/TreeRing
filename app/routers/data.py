"""导出与导入：设置页入口「数据导出与导入」。

两种范围（参数 `scope`）：
- `data`：仅记忆数据；
- `full`：全部设置（含模型提供商）+ 全部记忆数据。

加密规则：
- 导出时由用户选择是否输入密码。**只有输入密码的导出才会整份加密，并在完整备份里
  带上 API Key**；不加密的导出（GET 接口，或 POST 不带密码）即使 `scope=full`
  也只含设置值，**绝不保存 API Key**。
- 导入时若文件是加密信封，必须在请求里带上同一个密码（`{"backup": 信封,
  "password": "..."}`）先解密再校验；密码错误或文件被改动返回 400，数据不动。
- 防猜密码：同一客户端连续输错 5 次后锁定 15 分钟（429 + Retry-After），
  期间即使密码正确也会被拒绝；成功解密或冷却期结束后计数清零。
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from ai.bundle import build_bundle
from app.attempt_limit import ImportPasswordLimiter
from app.auth import require_token
from app.backup_crypto import (
    BackupPasswordError,
    decrypt_backup,
    encrypt_backup,
    is_encrypted,
)
from app.data_transfer import (
    EXPORT_SCOPES,
    build_export,
    replace_tables,
    validate_export,
    write_backup,
)
from app.errors import api_error
from app.reembed import schedule_reembed
from app.timeutil import now_iso

router = APIRouter(
    prefix="/api/v1/data",
    tags=["data"],
    dependencies=[Depends(require_token)],
)

MAX_IMPORT_BYTES = 50 * 1024 * 1024


def _attachment(payload: dict, filename: str) -> Response:
    body = json.dumps(payload, ensure_ascii=False, indent=2)
    return Response(
        content=body,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _limiter(request: Request) -> ImportPasswordLimiter:
    """每个应用实例一份密码尝试限制器（按客户端 IP 计数）。"""
    limiter = getattr(request.app.state, "import_limiter", None)
    if limiter is None:
        limiter = ImportPasswordLimiter()
        request.app.state.import_limiter = limiter
    return limiter


def _client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _locked_error(retry_after: int):
    minutes = max(1, (retry_after + 59) // 60)
    return api_error(
        429,
        "too_many_attempts",
        f"导入失败：密码错误次数过多，请约 {minutes} 分钟后再试",
        headers={"Retry-After": str(retry_after)},
    )


@router.get("/export")
def export_data(
    request: Request, scope: Literal["data", "full"] = "data"
) -> Response:
    """不加密导出（不会包含 API Key）；需要携带密钥请用带密码的 POST 加密导出。"""
    db = request.app.state.db
    store = request.app.state.store if scope == "full" else None
    payload = build_export(db, store, include_secrets=False)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    prefix = "treering-full-backup" if scope == "full" else "treering-backup"
    return _attachment(payload, f"{prefix}-{stamp}.json")


@router.post("/export")
async def export_data_with_password(request: Request) -> Response:
    """带可选密码的导出：`{"scope": "data"|"full", "password": "..."}`。

    - 有密码：整份备份用 AES-256-GCM 加密（`treering-export-encrypted` 信封），
      `scope=full` 时包含 API Key；
    - 无密码（或空串）：等同 GET，不加密且不含 API Key。
    """
    raw = await request.body()
    try:
        body = json.loads(raw.decode("utf-8")) if raw else {}
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise api_error(400, "invalid_request", "导出失败：请求体不是合法的 JSON") from None
    if not isinstance(body, dict):
        raise api_error(400, "invalid_request", "导出失败：请求体必须是 JSON 对象")
    scope = body.get("scope", "data")
    if scope not in EXPORT_SCOPES:
        raise api_error(400, "invalid_request", f"导出失败：未知的备份范围：{scope!r}")
    password = body.get("password")
    if password is not None and not isinstance(password, str):
        raise api_error(400, "invalid_password", "导出失败：密码必须是文本")
    password = password or ""

    db = request.app.state.db
    store = request.app.state.store if scope == "full" else None
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    prefix = "treering-full-backup" if scope == "full" else "treering-backup"
    if password:
        try:
            envelope = encrypt_backup(build_export(db, store), password)
        except BackupPasswordError as exc:
            raise api_error(400, "invalid_password", f"导出失败：{exc}") from None
        return _attachment(
            envelope, f"{prefix}-{stamp}.encrypted.json"
        )
    payload = build_export(db, store, include_secrets=False)
    return _attachment(payload, f"{prefix}-{stamp}.json")


@router.post("/import")
async def import_data(
    request: Request, scope: Literal["data", "full"] = "data"
) -> dict:
    """覆盖导入：校验 → 停 worker → 自动备份当前状态 → 事务替换 → 重启并后台重嵌入。

    请求体可以是以下两种之一：
    - 备份文件内容本身（明文导出文件，或带 `password` 包装的加密信封）；
    - `{"backup": <备份文件内容>, "password": "<可选>"}`：加密备份必须这样带密码。

    `scope=full` 时同时恢复全部设置（备份里带密钥时一并恢复密钥，未带则保留当前
    API Key）；文件必须来自完整备份。`scope=data` 时只恢复记忆数据，设置与密钥
    保持不变（文件可以是任意一种备份，加密备份需密码解密）。
    """
    app = request.app
    limiter = _limiter(request)
    client_key = _client_key(request)
    wait = limiter.retry_after(client_key)
    if wait:
        raise _locked_error(wait)

    raw = await request.body()
    if len(raw) > MAX_IMPORT_BYTES:
        raise api_error(413, "payload_too_large", "导入失败：文件超过 50MB 上限")
    if not raw:
        raise api_error(400, "invalid_export", "导入失败：请求体为空")
    try:
        payload = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise api_error(
            400, "invalid_export", "导入失败：文件不是合法的 UTF-8 JSON"
        ) from None

    password: str | None = None
    if (
        isinstance(payload, dict)
        and "backup" in payload
        and "tables" not in payload
    ):
        wrapper = payload
        password = wrapper.get("password")
        if password is not None and not isinstance(password, str):
            raise api_error(400, "invalid_request", "导入失败：password 必须是文本")
        payload = wrapper.get("backup")

    if is_encrypted(payload):
        try:
            payload = decrypt_backup(payload, password or "")
        except BackupPasswordError as exc:
            remaining, locked = limiter.record_failure(client_key)
            if locked:
                raise _locked_error(locked) from None
            raise api_error(
                400,
                "invalid_backup_password",
                f"导入失败：{exc}（还可再试 {remaining} 次）",
            ) from None
        except ValueError as exc:
            raise api_error(400, "invalid_export", f"导入失败：{exc}") from None
        limiter.reset(client_key)

    db = app.state.db
    store = app.state.store
    try:
        tables = validate_export(db, payload)
    except ValueError as exc:
        raise api_error(400, "invalid_export", f"导入失败：{exc}") from None

    file_scope = payload.get("scope") or "data"
    if file_scope not in EXPORT_SCOPES:
        raise api_error(
            400, "invalid_export", f"导入失败：未知的备份范围：{file_scope!r}"
        )

    settings_values: dict | None = None
    secrets: dict[str, str] = {}
    if scope == "full":
        if file_scope != "full":
            raise api_error(
                400,
                "invalid_export",
                "导入失败：这份文件只包含数据、不含设置；请使用「仅导入数据」，"
                "或选择完整备份文件",
            )
        try:
            settings_values, secrets = store.validate_settings(payload.get("settings"))
        except ValueError as exc:
            raise api_error(400, "invalid_export", f"导入失败：{exc}") from None

    old_embedding = store.effective().get("embedding") or {}
    worker = app.state.worker
    await worker.stop()
    try:
        backup_file, _ = write_backup(
            db, app.state.settings, store if scope == "full" else None
        )
        try:
            counts = replace_tables(db, tables, settings_values=settings_values)
        except sqlite3.Error as exc:
            raise api_error(
                400,
                "invalid_export",
                f"导入失败：数据存在冲突或引用缺失（{exc}），当前数据未改动",
            ) from None
    finally:
        await worker.start()

    restored_settings = False
    secrets_restored = False
    if scope == "full":
        assert settings_values is not None
        if secrets:
            # 备份里没有密钥（例如未加密导出的完整备份）时，保留当前环境的 API Key
            store.write_secrets(secrets)
            secrets_restored = True
        cfg = store.effective()
        try:
            bundle = build_bundle(cfg, store, app.state.settings)
        except ValueError as exc:
            raise api_error(
                500,
                "invalid_settings",
                f"设置已恢复，但模型初始化失败：{exc}",
            ) from exc
        app.state.bundle = bundle
        worker.set_provider(bundle)
        worker.set_timezone(cfg["ui"].get("timezone") or "Asia/Shanghai")
        new_embedding = cfg.get("embedding") or {}
        new_dim = new_embedding.get("dim")
        new_model = new_embedding.get("model")
        if new_dim and (
            new_dim != old_embedding.get("dim")
            or new_model != old_embedding.get("model")
        ):
            # 维度或模型变了：vec 表是缓存，重建后由后台重新嵌入
            db.ensure_vec(int(new_dim), new_model)
        restored_settings = True

    schedule_reembed(app)
    return {
        "ok": True,
        "scope": scope,
        "file_scope": file_scope,
        "settings_restored": restored_settings,
        "secrets_restored": secrets_restored,
        "imported_at": now_iso(),
        "counts": counts,
        "backup_file": backup_file,
        "reembed": "started",
    }
