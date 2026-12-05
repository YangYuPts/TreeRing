"""系统元信息：版本与当前生效的 AI/embedding 配置。"""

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
    cfg = request.app.state.store.effective()
    db = request.app.state.db
    primary = cfg.get("primary") or {}
    embedding = cfg.get("embedding") or {}
    return {
        "name": "treering",
        "version": __version__,
        "ai": {
            "provider": primary.get("provider"),
            "model": primary.get("model") or None,
        },
        "embedding": {
            "provider": embedding.get("provider"),
            "model": embedding.get("model") or None,
            "dim": embedding.get("dim"),
        },
        "vector_enabled": bool(getattr(db, "vector_enabled", False)),
    }
