"""系统元信息：版本与 AI/embedding 配置状态。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app import __version__
from app.auth import require_token

router = APIRouter(
    prefix="/api/v1",
    tags=["meta"],
    dependencies=[Depends(require_token)],
)


@router.get("/meta")
def meta(request: Request) -> dict:
    settings = request.app.state.settings
    db = request.app.state.db
    return {
        "name": "treering",
        "version": __version__,
        "ai": {
            "provider": "fake" if settings.fake_ai else settings.ai_provider,
            "model": settings.ai_model or None,
        },
        "embedding": {
            "model": settings.embed_model,
            "dim": settings.embed_dim,
        },
        "vector_enabled": bool(getattr(db, "vector_enabled", False)),
    }
