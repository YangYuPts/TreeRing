"""模型与管道设置：界面填写 → 写库/.env → 热重建 provider，无需重启。

v2 结构（参考 AstrBot 的服务提供商页）：
- `providers`：用户可增删改的模型服务列表（对话/嵌入），每条带类型、地址、模型、参数；
- `roles`：主对话、备用对话（可多级）、嵌入；
- 每个 provider 的 Key 单独写 `.env` 的 `TREERING_KEY_<ID>`，接口只回显末四位。
"""

from __future__ import annotations

from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from ai.bundle import build_bundle, build_provider
from app.auth import require_token
from app.errors import api_error
from app.model_listing import fetch_models
from app.models_catalog import catalog
from app.settings_store import (
    TYPE_LABELS,
    ConfigStore,
    normalize_provider,
    provider_key_env,
)
from app.vendors import VENDORS, protocol_of

router = APIRouter(
    prefix="/api/v1/settings",
    tags=["settings"],
    dependencies=[Depends(require_token)],
)


class ProviderIn(BaseModel):
    id: str = Field(
        min_length=1,
        max_length=32,
        pattern=r"^[a-z0-9][a-z0-9_-]*$",
        description="小写字母/数字/-/_，最长 32",
    )
    kind: Literal["chat", "embedding"] = "chat"
    type: str = Field(default="deepseek", max_length=40)
    name: str = Field(default="", max_length=60)
    base_url: str = Field(default="", max_length=500)
    model: str = Field(default="", max_length=200)
    enabled: bool = True
    dim: int | None = Field(default=None, ge=8, le=16384)
    note: str = Field(default="", max_length=200)
    params: dict[str, Any] = Field(default_factory=dict)


class RolesIn(BaseModel):
    chat_primary: str | None = None
    chat_fallbacks: list[str] = Field(default_factory=list)
    embedding: str | None = None


class ProactiveSpec(BaseModel):
    trigger: Literal["on_open", "daily", "weekly", "off"] = "on_open"
    limit: int = Field(default=1, ge=1, le=5)


class TrashSpec(BaseModel):
    retention_days: int = Field(default=30, ge=0, le=3650)


class UiSpec(BaseModel):
    confirm_delete: bool = True
    timezone: str | None = Field(default=None, max_length=64)


class SettingsPatch(BaseModel):
    providers: list[ProviderIn] | None = None
    roles: RolesIn | None = None
    proactive: ProactiveSpec | None = None
    trash: TrashSpec | None = None
    ui: UiSpec | None = None
    provider_keys: dict[str, str] | None = None
    api_key: str | None = Field(default=None, max_length=500)


class TestRequest(BaseModel):
    provider_id: str | None = None


class ModelListIn(BaseModel):
    type: str = Field(default="deepseek", max_length=40)
    base_url: str = Field(default="", max_length=500)
    api_key: str | None = Field(default=None, max_length=500)
    provider_id: str | None = None


def _view(store: ConfigStore, cfg: dict) -> dict:
    providers = []
    for provider in cfg["providers"]:
        item = dict(provider)
        item["key"] = store.key_status(provider["id"])
        item["type_label"] = TYPE_LABELS.get(provider["type"], provider["type"])
        providers.append(item)
    return {
        "providers": providers,
        "roles": cfg["roles"],
        "primary": cfg["primary"],
        "fallback": cfg["fallback"],
        "embedding": cfg["embedding"],
        "proactive": cfg["proactive"],
        "trash": cfg["trash"],
        "ui": cfg["ui"],
        "api_key": store.api_key_status(),
        "types": [{"type": key, "label": meta["label"]} for key, meta in VENDORS.items()],
        "vendors": [
            {
                "type": key,
                "label": meta["label"],
                "protocol": meta["protocol"],
                "base_url": meta["base_url"],
                "note": meta.get("note") or "",
                "models": meta.get("models") or [],
            }
            for key, meta in VENDORS.items()
        ],
    }


@router.post("/models/available")
async def available_models(body: ModelListIn, request: Request) -> dict:
    """用当前表单里的类型 / 地址 / Key 现场读取该账号可用的模型。"""
    store: ConfigStore = request.app.state.store
    if body.type not in VENDORS:
        raise api_error(400, "invalid_settings", f"未知的供应商类型：{body.type!r}")
    api_key = (body.api_key or "").strip()
    if not api_key and body.provider_id:
        api_key = store.key_for(body.provider_id)
    try:
        models = await fetch_models(body.type, body.base_url, api_key)
    except Exception as exc:  # noqa: BLE001 - 网络/鉴权错误要回显给用户
        return {"models": [], "error": f"{type(exc).__name__}: {exc}"}
    return {"models": models, "protocol": protocol_of(body.type)}


@router.get("")
def read_settings(request: Request) -> dict:
    store = request.app.state.store
    return _view(store, store.effective())


@router.get("/models")
async def read_models(request: Request) -> dict:
    store = request.app.state.store
    return await catalog(store.effective(), store, request.app.state.settings)


@router.patch("")
async def update_settings(body: SettingsPatch, request: Request) -> dict:
    store: ConfigStore = request.app.state.store
    settings = request.app.state.settings
    changes = body.model_dump(exclude_unset=True)
    old = store.effective()

    def precheck(candidate: dict, keys: dict[str, str]) -> None:
        """P0：先把候选设置构建成 provider，成功才落库。"""
        zone = (candidate.get("ui") or {}).get("timezone") or "Asia/Shanghai"
        try:
            ZoneInfo(zone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"时区名称不合法：{zone!r}") from exc
        by_id = {p["id"]: p for p in candidate["providers"]}
        roles = candidate["roles"]
        for provider_id in [
            roles["chat_primary"],
            *roles["chat_fallbacks"],
            roles["embedding"],
        ]:
            if not provider_id:
                continue
            spec = by_id[provider_id]
            key = keys.get(provider_id) or store.key_for(provider_id)
            build_provider(spec, key, settings)

    try:
        cfg = store.patch(changes, precheck=precheck)
    except ValueError as exc:
        raise api_error(400, "invalid_settings", str(exc)) from exc
    try:
        bundle = build_bundle(cfg, store, settings)
    except ValueError as exc:
        raise api_error(400, "invalid_settings", str(exc)) from exc

    request.app.state.bundle = bundle
    request.app.state.worker.set_provider(bundle)
    request.app.state.worker.set_timezone(cfg["ui"].get("timezone") or "Asia/Shanghai")
    db = request.app.state.db
    old_embedding = old.get("embedding") or {}
    new_embedding = cfg.get("embedding") or {}
    new_dim = new_embedding.get("dim")
    new_model = new_embedding.get("model")
    rebuilt = False
    if new_dim and (
        new_dim != old_embedding.get("dim")
        or new_model != old_embedding.get("model")
    ):
        # 维度或模型变了：vec 表是缓存（P7/H0），重建后需要重新嵌入
        rebuilt = db.ensure_vec(int(new_dim), new_model)
    view = _view(store, cfg)
    view["vector"] = {
        "model": db.embed_model,
        "dim": db.embed_dim,
        "rebuilt": rebuilt,
    }
    return view


def _provider_for_test(request: Request, provider_id: str) -> tuple[dict, Any]:
    store: ConfigStore = request.app.state.store
    cfg = store.effective()
    spec = next((p for p in cfg["providers"] if p["id"] == provider_id), None)
    if spec is None:
        raise api_error(404, "provider_not_found", f"没有这个提供商：{provider_id}")
    try:
        instance = build_provider(spec, store.key_for(provider_id), request.app.state.settings)
    except ValueError as exc:
        raise api_error(400, "invalid_settings", str(exc)) from exc
    return spec, instance


@router.post("/test-chat")
async def test_chat(request: Request, body: TestRequest | None = None) -> dict:
    messages: list[dict] = [{"role": "user", "content": "请只回复两个字：你好"}]
    try:
        if body and body.provider_id:
            spec, instance = _provider_for_test(request, body.provider_id)
            if spec["kind"] != "chat":
                raise api_error(400, "invalid_settings", "该提供商不是对话类型")
            sample = await instance.complete(messages, step="test")
            label = spec["id"]
        else:
            bundle = request.app.state.bundle
            sample = await bundle.complete(messages, step="test")
            label = bundle.primary_label
    except Exception as exc:  # noqa: BLE001 - 任何失败都要回显给设置页
        if isinstance(exc, StarletteHTTPException):
            raise
        raise api_error(502, "chat_unavailable", f"{type(exc).__name__}: {exc}") from exc
    return {"ok": True, "sample": sample[:200], "model": label}


@router.post("/test-embedding")
async def test_embedding(request: Request, body: TestRequest | None = None) -> dict:
    try:
        if body and body.provider_id:
            spec, instance = _provider_for_test(request, body.provider_id)
            if spec["kind"] != "embedding":
                raise api_error(400, "invalid_settings", "该提供商不是嵌入类型")
            vector = await instance.embed("TreeRing 向量连通性测试")
            label = spec["id"]
        else:
            bundle = request.app.state.bundle
            vector = await bundle.embed("TreeRing 向量连通性测试")
            label = None
    except Exception as exc:  # noqa: BLE001
        if isinstance(exc, StarletteHTTPException):
            raise
        raise api_error(502, "embedding_unavailable", f"{type(exc).__name__}: {exc}") from exc
    return {"ok": True, "dim": len(vector), "model": label}


@router.get("/env-name")
def embedding_env_name(provider_id: str) -> dict:
    """给前端展示：该 provider 的 Key 写进哪个环境变量。"""
    return {"env": provider_key_env(provider_id)}


def _normalize_preview(provider: dict) -> dict:
    """给测试页用的预览：清洗后的 provider（不落库）。"""
    return normalize_provider(provider)
