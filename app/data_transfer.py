"""用户数据导入导出：完整记忆数据快照（P6 用户数据可带走）。

两种范围：
- `data`（仅数据）：记录、事件、实体、关联、章节、话题、追问/聊天、故事视图等用户数据；
  不包含模型设置（app_settings）、API Key（.env）、向量缓存、任务队列状态。
- `full`（设置 + 数据）：在 `data` 之上附带 `settings`（app_settings 原样）；
  只有用户输入密码、整份加密的导出才把 AI 密钥写进 `settings.secrets`（见
  `app/backup_crypto.py`），不加密的导出绝不包含密钥。

导入为「整体覆盖」：先校验整份文件，再在一个事务里替换对应数据；
替换前把当前数据（full 时含设置与密钥）自动备份到数据库同目录的 backups/ 下。
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app import __version__
from app.timeutil import now_iso

if TYPE_CHECKING:
    from app.config import Settings
    from app.settings_store import ConfigStore
    from models.db import Database

EXPORT_FORMAT = "treering-export"
EXPORT_VERSION = 1
EXPORT_SCOPES = ("data", "full")

# 顺序：父表在前、子表在后（同时用于删除时的逆序）。
EXPORT_TABLES: tuple[str, ...] = (
    "entries",
    "entities",
    "events",
    "chapters",
    "event_chapters",
    "event_entries",
    "event_entities",
    "event_revisions",
    "timeline_links",
    "topics",
    "topic_events",
    "topic_probes",
    "followup_sessions",
    "chat_messages",
    "story_views",
)
SELF_REF_TABLES = frozenset({"chapters", "topics"})
DELETE_ORDER: tuple[str, ...] = tuple(reversed(EXPORT_TABLES))
VECTOR_TABLES = ("vec_entries", "vec_events")
PIPELINE_TABLES = ("pipeline_jobs", "pipeline_failures")


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    """表白名单来自这里，只接受真实存在的列名，避免拼出未知字段。"""
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return [row["name"] for row in rows]


def build_export(
    db: Database, store: ConfigStore | None = None, *, include_secrets: bool = True
) -> dict[str, Any]:
    """只读快照：同一读事务内导出全部用户数据表。

    传入 `store` 时额外附带应用设置（`scope = "full"`）；不传则只导出数据
    （`scope = "data"`）。`include_secrets=False` 时完整备份**不含 API Key**
    （用于不加密的导出；携带密钥的备份必须先整份加密）。
    """
    tables: dict[str, list[dict[str, Any]]] = {}
    with db.read() as conn:
        conn.execute("BEGIN")
        try:
            for table in EXPORT_TABLES:
                rows = conn.execute(
                    f"SELECT * FROM {table} ORDER BY rowid"
                ).fetchall()
                tables[table] = [dict(row) for row in rows]
        finally:
            conn.rollback()
    payload: dict[str, Any] = {
        "format": EXPORT_FORMAT,
        "version": EXPORT_VERSION,
        "scope": "full" if store is not None else "data",
        "exported_at": now_iso(),
        "app_version": __version__,
        "tables": tables,
    }
    if store is not None:
        payload["settings"] = store.export_settings(include_secrets=include_secrets)
    return payload


def validate_export(db: Database, payload: Any) -> dict[str, list[dict[str, Any]]]:
    """校验整份导入文件；任何问题都抛 ValueError（调用方转 400，数据不动）。"""
    if not isinstance(payload, dict):
        raise ValueError("备份文件内容不是 JSON 对象")
    if payload.get("format") != EXPORT_FORMAT:
        raise ValueError("这不是 TreeRing 导出的备份文件")
    version = payload.get("version")
    if not isinstance(version, int) or isinstance(version, bool):
        raise ValueError("备份文件缺少版本号")
    if version < 1:
        raise ValueError("备份文件版本号无效")
    if version > EXPORT_VERSION:
        raise ValueError(f"备份文件版本过新（v{version}），当前仅支持 v{EXPORT_VERSION}")
    raw_tables = payload.get("tables")
    if not isinstance(raw_tables, dict):
        raise ValueError("备份文件缺少 tables 数据")

    with db.read() as conn:
        allowed_by_table = {table: set(_columns(conn, table)) for table in EXPORT_TABLES}

    result: dict[str, list[dict[str, Any]]] = {}
    for table in EXPORT_TABLES:
        if table not in raw_tables:
            raise ValueError(f"备份文件缺少数据表：{table}")
        rows = raw_tables[table]
        if not isinstance(rows, list):
            raise ValueError(f"数据表 {table} 格式不正确")
        allowed = allowed_by_table[table]
        cleaned: list[dict[str, Any]] = []
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                raise ValueError(f"数据表 {table} 第 {index + 1} 行格式不正确")
            unknown = [key for key in row if key not in allowed]
            if unknown:
                raise ValueError(
                    f"数据表 {table} 含未知字段：{', '.join(map(str, unknown[:3]))}"
                )
            for key, value in row.items():
                if value is not None and not isinstance(value, (str, int, float)):
                    raise ValueError(f"数据表 {table}.{key} 的值必须是文本/数字/空值")
            cleaned.append(dict(row))
        result[table] = cleaned
    return result


def _order_self_ref(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """把 parent_id 引用的行排在父行之后；环或悬空引用交给外键报错。"""
    placed: set[Any] = set()
    ordered: list[dict[str, Any]] = []
    remaining = list(rows)
    while remaining:
        progressed = False
        still: list[dict[str, Any]] = []
        for row in remaining:
            parent = row.get("parent_id")
            if parent is None or parent in placed:
                ordered.append(row)
                placed.add(row.get("id"))
                progressed = True
            else:
                still.append(row)
        remaining = still
        if not progressed:
            ordered.extend(remaining)
            break
    return ordered


def replace_tables(
    db: Database,
    tables: dict[str, list[dict[str, Any]]],
    settings_values: dict[str, Any] | None = None,
) -> dict[str, int]:
    """单写事务内整体替换用户数据。

    传入 `settings_values` 时同时整体替换 app_settings（完整备份导入）；
    否则设置、迁移记录与向量元数据保持不动。
    """
    counts: dict[str, int] = {}
    with db.write(immediate=True) as conn:
        for table in DELETE_ORDER:
            if table in SELF_REF_TABLES:
                # 自引用外键：先删子行，再删父行
                conn.execute(f"DELETE FROM {table} WHERE parent_id IS NOT NULL")
            conn.execute(f"DELETE FROM {table}")
        for table in PIPELINE_TABLES:
            conn.execute(f"DELETE FROM {table}")
        for table in VECTOR_TABLES:
            # 向量扩展不可用时本来就没有缓存
            with contextlib.suppress(sqlite3.OperationalError):
                conn.execute(f"DELETE FROM {table}")
        for table in EXPORT_TABLES:
            rows = tables.get(table, [])
            if table in SELF_REF_TABLES:
                rows = _order_self_ref(rows)
            for row in rows:
                if not row:
                    continue
                cols = list(row.keys())
                col_sql = ", ".join(f'"{col}"' for col in cols)
                placeholders = ", ".join("?" for _ in cols)
                conn.execute(
                    f"INSERT INTO {table} ({col_sql}) VALUES ({placeholders})",
                    [row[col] for col in cols],
                )
            counts[table] = len(rows)
        if settings_values is not None:
            conn.execute("DELETE FROM app_settings")
            now = now_iso()
            for key, value in settings_values.items():
                conn.execute(
                    "INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?)",
                    (key, json.dumps(value, ensure_ascii=False), now),
                )
    return counts


def write_backup(
    db: Database, settings: Settings, store: ConfigStore | None = None
) -> tuple[str, str]:
    """导入前把当前状态写到数据库同目录的 backups/，返回 (相对路径, 绝对路径)。

    传入 `store` 时备份为完整备份（含设置与密钥），与即将进行的完整导入对应。
    """
    backup_dir = Path(settings.db_path).parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path = backup_dir / f"pre-import-{stamp}.json"
    payload = build_export(db, store)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return f"backups/{path.name}", str(path)
