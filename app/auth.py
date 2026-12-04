"""认证：所有 /api/v1 接口走 Bearer Token（AUTH_TOKEN）。"""

from __future__ import annotations

import secrets

from fastapi import Request

from .errors import api_error


def require_token(request: Request) -> None:
    """FastAPI 依赖：校验 Authorization: Bearer <AUTH_TOKEN>。"""
    settings = request.app.state.settings
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if (
        scheme.lower() != "bearer"
        or not token
        or not secrets.compare_digest(token, settings.auth_token)
    ):
        raise api_error(401, "unauthorized", "无效或缺失的 Bearer Token")
