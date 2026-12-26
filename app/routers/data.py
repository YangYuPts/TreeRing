"""导出与导入：设置页入口「数据导出与导入」。

两种范围（参数 `scope`）：
- `data`：仅记忆数据；
- `full`：全部设置（含模型提供商与 API Key）+ 全部记忆数据。
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from ai.bundle import build_bundle
from app.auth import require_token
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


@router.get("/export")
def export_data(
    request: Request, scope: Literal["data", "full"] = "data"
) -> Response:
    """导出记忆数据；`scope=full` 时附带全部设置与 AI 密钥（明文）。"""
    db = request.app.state.db
    store = request.app.state.store if scope == "full" else None
    payload = build_export(db, store)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    prefix = "treering-full-backup" if scope == "full" else "treering-backup"
    filename = f"{prefix}-{stamp}.json"
    body = json.dumps(payload, ensure_ascii=False, indent=2)
    return Response(
        content=body,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/import")
async def import_data(
    request: Request, scope: Literal["data", "full"] = "data"
) -> dict:
    """覆盖导入：校验 → 停 worker → 自动备份当前状态 → 事务替换 → 重启并后台重嵌入。

    `scope=full` 时同时恢复全部设置与密钥（文件必须来自完整备份）；
    `scope=data` 时只恢复记忆数据，设置与密钥保持不变（文件可以是任意一种备份）。
    """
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

    app = request.app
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
    secrets: dict[str, str] | None = None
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
    if scope == "full":
        assert secrets is not None
        store.write_secrets(secrets)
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
        "imported_at": now_iso(),
        "counts": counts,
        "backup_file": backup_file,
        "reembed": "started",
    }
