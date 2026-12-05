"""设置存取：DB 覆盖 env，密钥只写 .env 不入库。

优先级：app_settings 表 > 环境变量/`.env` > 代码默认值。
本模块不校验 provider 是否可用（那是接口层的事），只负责合并与落盘。
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.timeutil import now_iso

if TYPE_CHECKING:
    from app.config import Settings
    from models.db import Database

log = logging.getLogger(__name__)

PROVIDERS = {"fake", "deepseek", "ollama", "openai_compat"}
TRIGGERS = {"on_open", "daily", "weekly", "off"}

DEFAULT_BASE_URL = {
    "deepseek": "https://api.deepseek.com",
    "ollama": "http://127.0.0.1:11434",
    "openai_compat": "",
    "fake": "",
}

ENV_KEY = "AI_API_KEY"


def _defaults(settings: Settings) -> dict[str, Any]:
    fake = bool(settings.fake_ai or settings.ai_provider == "fake")
    return {
        "primary": {
            "provider": "fake" if fake else settings.ai_provider,
            "model": "" if fake else settings.ai_model,
            "base_url": ""
            if fake
            else (settings.ai_base_url or DEFAULT_BASE_URL.get(settings.ai_provider, "")),
        },
        "fallback": None,
        "embedding": {
            "provider": "fake" if fake else "ollama",
            "model": "" if fake else settings.embed_model,
            "base_url": settings.embed_base_url or DEFAULT_BASE_URL["ollama"],
            "dim": settings.embed_dim,
        },
        "proactive": {"trigger": "on_open", "limit": 1},
        "trash": {"retention_days": 30},
        "ui": {"confirm_delete": True},
    }


class ConfigStore:
    def __init__(self, db: Database, settings: Settings, env_path: Path | None = None) -> None:
        self.db = db
        self.settings = settings
        self.env_path = Path(env_path or settings.env_file_path)

    # --- 读取 ---
    def effective(self) -> dict[str, Any]:
        merged = _defaults(self.settings)
        for row in self.db.conn.execute("SELECT key, value FROM app_settings"):
            value = json.loads(row["value"])
            if row["key"] in merged:
                merged[row["key"]] = value
        return merged

    def api_key(self) -> str:
        return os.environ.get(ENV_KEY) or self.settings.ai_api_key or ""

    def api_key_status(self) -> dict[str, Any]:
        key = self.api_key()
        if not key:
            return {"configured": False, "hint": None}
        return {"configured": True, "hint": "…" + key[-4:] if len(key) > 8 else "…"}

    # --- 写入 ---
    def patch(self, changes: dict[str, Any]) -> dict[str, Any]:
        """部分更新；`api_key` 单独处理（写 .env，不入库）。返回合并后的完整配置。"""
        cfg = self.effective()
        api_key = changes.get("api_key")
        now = now_iso()
        for key, value in changes.items():
            if key == "api_key":
                continue
            if key not in cfg:
                raise ValueError(f"未知设置项: {key}")
            cfg[key] = value
            self.db.conn.execute(
                "INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET "
                "value=excluded.value, updated_at=excluded.updated_at",
                (key, json.dumps(value, ensure_ascii=False), now),
            )
        if api_key:
            self._write_env_key(str(api_key))
        self.db.conn.commit()
        return cfg

    def _write_env_key(self, key: str) -> None:
        """把 AI_API_KEY 写进 .env（保留其它行与注释），并同步当前进程环境变量。"""
        key = key.strip()
        if not key:
            return
        lines: list[str] = []
        if self.env_path.exists():
            lines = self.env_path.read_text(encoding="utf-8").splitlines()
        target = f"{ENV_KEY}="
        replaced = False
        out: list[str] = []
        for line in lines:
            stripped = line.strip()
            if stripped.startswith(target) or stripped.startswith(f"# {ENV_KEY}="):
                out.append(f"{target}{key}")
                replaced = True
            else:
                out.append(line)
        if not replaced:
            out.append(f"{target}{key}")
        self.env_path.parent.mkdir(parents=True, exist_ok=True)
        self.env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
        os.environ[ENV_KEY] = key
        log.info("已更新 %s 中的 %s（值不落日志）", self.env_path.name, ENV_KEY)
