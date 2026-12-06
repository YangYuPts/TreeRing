"""系统元信息：版本与当前生效的 AI/embedding 配置。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app import __version__
from app.auth import require_token
from models.vector import stats

router = APIRouter(
    prefix="/api/v1",
    tags=["meta"],
    dependencies=[Depends(require_token)],
)


@router.get("/meta")
def meta(request: Request) -> dict:
    cfg = request.app.state.store.effective()
    db = request.app.state.db
    roles = cfg.get("roles") or {}
    providers = {p["id"]: p for p in cfg.get("providers") or []}
    chat = providers.get(roles.get("chat_primary")) or {}
    embedding = providers.get(roles.get("embedding")) or {}
    with db.read() as conn:
        vector_stats = stats(conn, db.embed_model, db.embed_dim)
    return {
        "name": "treering",
        "version": __version__,
        "timezone": (cfg.get("ui") or {}).get("timezone"),
        "ai": {
            "provider": chat.get("id"),
            "type": chat.get("type"),
            "model": chat.get("model") or None,
            "fallbacks": roles.get("chat_fallbacks") or [],
        },
        "embedding": {
            "provider": embedding.get("id"),
            "type": embedding.get("type"),
            "model": embedding.get("model") or None,
            "dim": embedding.get("dim"),
        },
        "vector_enabled": bool(getattr(db, "vector_enabled", False)),
        "vectors": vector_stats,
    }
