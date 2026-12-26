"""用户数据导入导出：入口在设置页「数据导出与导入」。"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from app.auth import require_token
from app.data_transfer import (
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
def export_data(request: Request) -> Response:
    """导出全部记忆数据（不含设置、API Key 与向量缓存）。"""
    payload = build_export(request.app.state.db)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    filename = f"treering-backup-{stamp}.json"
    body = json.dumps(payload, ensure_ascii=False, indent=2)
    return Response(
        content=body,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/import")
async def import_data(request: Request) -> dict:
    """覆盖导入：先校验 → 停 worker → 自动备份当前数据 → 事务替换 → 重启并后台重嵌入。"""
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
    try:
        tables = validate_export(db, payload)
    except ValueError as exc:
        raise api_error(400, "invalid_export", f"导入失败：{exc}") from None

    worker = app.state.worker
    await worker.stop()
    try:
        backup_file, _ = write_backup(db, app.state.settings)
        try:
            counts = replace_tables(db, tables)
        except sqlite3.Error as exc:
            raise api_error(
                400,
                "invalid_export",
                f"导入失败：数据存在冲突或引用缺失（{exc}），当前数据未改动",
            ) from None
    finally:
        await worker.start()

    schedule_reembed(app)
    return {
        "ok": True,
        "imported_at": now_iso(),
        "counts": counts,
        "backup_file": backup_file,
        "reembed": "started",
    }
