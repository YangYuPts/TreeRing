"""应用配置：全部来自环境变量 / .env（密钥不落代码）。"""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- 服务 ---
    host: str = "127.0.0.1"
    port: int = 8080
    log_level: str = "INFO"

    # --- 认证（P1：所有 /api/v1 走 Bearer Token）---
    auth_token: str = "change-me"

    # --- 存储 ---
    db_path: Path = Path("./data/life.db")
    # 设置页把用户在界面填写的密钥写回此文件（只写 AI_API_KEY，不写其它项）
    env_file_path: Path = Path(".env")

    # --- AI（阶段零全部走 FakeProvider，不联网）---
    fake_ai: bool = True
    ai_provider: str = "fake"
    ai_base_url: str = ""
    ai_api_key: str = ""
    ai_model: str = ""
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = ""

    # --- Embedding ---
    embed_base_url: str = ""
    embed_model: str = "Qwen3-Embedding-8B"
    embed_dim: int = 4096


def get_settings() -> Settings:
    return Settings()
