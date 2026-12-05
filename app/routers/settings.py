"""模型与管道设置：界面填写 → 写库/.env → 热重建 provider，无需重启。"""

from __future__ import annotations

import copy
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from ai.bundle import build_bundle
from app.auth import require_token
from app.errors import api_error
from app.models_catalog import catalog
from app.settings_store import PROVIDERS, TRIGGERS

router = APIRouter(
    prefix="/api/v1/settings",
    tags=["settings"],
    dependencies=[Depends(require_token)],
)


class ModelSpec(BaseModel):
    provider: Literal["fake", "deepseek", "ollama", "openai_compat"]
    model: str = Field(default="", max_length=200)
    base_url: str = Field(default="", max_length=500)


class EmbeddingSpec(ModelSpec):
    dim: int = Field(default=4096, ge=8, le=16384)


class ProactiveSpec(BaseModel):
    trigger: Literal["on_open", "daily", "weekly", "off"] = "on_open"
    limit: int = Field(default=1, ge=1, le=5)


class TrashSpec(BaseModel):
    retention_days: int = Field(default=30, ge=0, le=3650)


class UiSpec(BaseModel):
    confirm_delete: bool = True


class SettingsPatch(BaseModel):
    primary: ModelSpec | None = None
    fallback: ModelSpec | None = None
    embedding: EmbeddingSpec | None = None
    proactive: ProactiveSpec | None = None
    trash: TrashSpec | None = None
    ui: UiSpec | None = None
    api_key: str | None = Field(default=None, max_length=500)


def _validate(cfg: dict) -> None:
    for name, required in (("primary", True), ("fallback", False)):
        spec = cfg.get(name)
        if spec is None:
            if required:
                raise ValueError("主对话模型不能为空")
            continue
        if spec.get("provider") not in PROVIDERS:
            raise ValueError(f"{name}: 未知 provider {spec.get('provider')!r}")
        if spec.get("provider") != "fake" and not spec.get("model", "").strip():
            raise ValueError(f"{name}: 请选择具体模型")
        base = spec.get("base_url") or ""
        if base and not base.startswith(("http://", "https://")):
            raise ValueError(f"{name}: base_url 需要 http(s) 前缀")
    emb = cfg.get("embedding")
    if emb is not None:
        if emb.get("provider") not in PROVIDERS:
            raise ValueError("embedding: 未知 provider")
        if emb.get("provider") != "fake" and not emb.get("model", "").strip():
            raise ValueError("embedding: 请选择具体模型")
    proactive = cfg.get("proactive") or {}
    if proactive.get("trigger") not in TRIGGERS:
        raise ValueError("proactive: 未知触发策略")


def _view(store, cfg: dict) -> dict:
    return {**cfg, "api_key": store.api_key_status()}


@router.get("")
def read_settings(request: Request) -> dict:
    store = request.app.state.store
    return _view(store, store.effective())


@router.get("/models")
async def read_models(request: Request) -> dict:
    store = request.app.state.store
    return await catalog(store.effective(), store.api_key(), request.app.state.settings)


@router.patch("")
async def update_settings(body: SettingsPatch, request: Request) -> dict:
    store = request.app.state.store
    settings = request.app.state.settings
    changes = body.model_dump(exclude_unset=True)
    old = store.effective()

    merged = copy.deepcopy(old)
    for key, value in changes.items():
        if key != "api_key":
            merged[key] = value
    try:
        _validate(merged)
        cfg = store.patch(changes)
        bundle = build_bundle(cfg, store.api_key(), settings)
    except ValueError as exc:
        raise api_error(400, "invalid_settings", str(exc)) from exc

    db = request.app.state.db
    request.app.state.bundle = bundle
    request.app.state.worker.set_provider(bundle)
    if cfg["embedding"]["dim"] != old["embedding"]["dim"]:
        # 维度变了：vec 表是缓存（P7），直接重建；旧向量需后续 reembed_all 补齐
        db.ensure_vec(cfg["embedding"]["dim"])
    return _view(store, cfg)


@router.post("/test-chat")
async def test_chat(request: Request) -> dict:
    bundle = request.app.state.bundle
    messages: list[dict] = [{"role": "user", "content": "请只回复两个字：你好"}]
    try:
        sample = await bundle.complete(messages, step="test")
    except Exception as exc:  # noqa: BLE001 - 任何失败都要回显给设置页
        raise api_error(502, "chat_unavailable", f"{type(exc).__name__}: {exc}") from exc
    return {"ok": True, "sample": sample[:200]}


@router.post("/test-embedding")
async def test_embedding(request: Request) -> dict:
    bundle = request.app.state.bundle
    try:
        vector = await bundle.embed("TreeRing 向量连通性测试")
    except Exception as exc:  # noqa: BLE001
        raise api_error(502, "embedding_unavailable", f"{type(exc).__name__}: {exc}") from exc
    return {"ok": True, "dim": len(vector)}
