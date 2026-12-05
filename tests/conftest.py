from __future__ import annotations

import uuid
from pathlib import Path
from typing import Annotated

import pytest
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient

from app.auth import require_token
from app.config import Settings
from app.main import create_app

TMP_BASE = Path(__file__).resolve().parent.parent / ".tmp" / "runs"


@pytest.fixture()
def tmp_path() -> Path:
    """仓库内临时目录（禁用 pytest 内置 tmpdir 后自备，避免 0o700 在沙箱下不可写）。"""
    TMP_BASE.mkdir(mode=0o777, parents=True, exist_ok=True)
    path = TMP_BASE / f"t-{uuid.uuid4().hex[:12]}"
    path.mkdir(mode=0o777)
    return path


@pytest.fixture()
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,  # 隔离开发机真实 .env（含用户的 API Key）
        auth_token="test-token",
        db_path=tmp_path / "test.db",
        embed_dim=8,
        log_level="WARNING",
        env_file_path=tmp_path / ".env",
    )


@pytest.fixture()
def app(settings: Settings):
    application = create_app(settings)

    # 仅用于测试认证依赖的受保护路由
    probe = APIRouter()

    @probe.get("/api/v1/_probe")
    def _probe(_: Annotated[None, Depends(require_token)]) -> dict[str, bool]:
        return {"ok": True}

    application.include_router(probe)
    return application


@pytest.fixture()
def client(app):
    with TestClient(app) as test_client:
        yield test_client
