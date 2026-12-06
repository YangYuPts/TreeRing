"""健康检查（无需认证，供容器/探针使用）。"""

from __future__ import annotations

from fastapi import APIRouter, Request

from .. import __version__

router = APIRouter(tags=["health"])


@router.get("/health")
@router.get("/healthz")
def healthz(request: Request) -> dict[str, str]:
    db = request.app.state.db
    with db.read() as conn:
        conn.execute("SELECT 1")
    return {"status": "ok", "name": "treering", "version": __version__}
