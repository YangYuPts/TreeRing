"""可用模型清单：DeepSeek 静态列表 + 各 Ollama 地址上已拉取的模型。

前端设置页用这份数据渲染候选模型下拉框；embedding 候选项顺带查询维度。
地址来自用户已配置的 provider（type=ollama），不再只看旧的三件套配置。
"""

from __future__ import annotations

import asyncio
import logging

import httpx

log = logging.getLogger(__name__)

DEEPSEEK_MODELS = [
    {
        "provider": "deepseek",
        "model": "deepseek-chat",
        "label": "DeepSeek Chat（V3，日常通用）",
        "kind": "chat",
    },
    {
        "provider": "deepseek",
        "model": "deepseek-reasoner",
        "label": "DeepSeek Reasoner（R1，推理）",
        "kind": "chat",
    },
]


async def _ollama_tags(base_url: str) -> list[dict]:
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.get(f"{base_url.rstrip('/')}/api/tags")
    resp.raise_for_status()
    items = []
    for item in resp.json().get("models", []):
        name = str(item.get("name") or "")
        if not name:
            continue
        items.append(
            {
                "provider": "ollama",
                "model": name,
                "label": name,
                "kind": "embedding" if "embed" in name.lower() else "chat",
                "size": item.get("size"),
            }
        )
    return items


async def _ollama_embed_dim(base_url: str, model: str) -> int | None:
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(f"{base_url.rstrip('/')}/api/show", json={"model": model})
        if resp.status_code != 200:
            return None
        info = resp.json().get("model_info") or {}
        for key, value in info.items():
            if key.endswith(".embedding_length") and isinstance(value, int):
                return value
    except httpx.HTTPError:
        return None
    return None


async def catalog(cfg: dict, store: object, settings: object) -> dict:
    bases: list[str] = []
    for provider in cfg.get("providers") or []:
        if provider.get("type") == "ollama" and provider.get("base_url"):
            bases.append(str(provider["base_url"]))
    default_base = str(getattr(settings, "ollama_base_url", "") or "http://127.0.0.1:11434")
    if default_base not in bases:
        bases.append(default_base)

    ollama_models: list[dict] = []
    ollama_online = False
    for base in bases:
        try:
            ollama_models = await _ollama_tags(base)
            ollama_online = True
            break
        except Exception as exc:  # noqa: BLE001 - Ollama 未启动是常态
            log.debug("Ollama 不可达 %s: %s", base, exc)

    embedding = [m for m in ollama_models if m["kind"] == "embedding"]
    embed_base = bases[0] if bases else default_base
    dims = await asyncio.gather(
        *(_ollama_embed_dim(embed_base, m["model"]) for m in embedding[:10])
    )
    for model, dim in zip(embedding, dims, strict=False):
        model["dim"] = dim

    deepseek_configured = any(
        provider.get("type") == "deepseek" and store.key_status(provider["id"])["configured"]
        for provider in cfg.get("providers") or []
    )

    return {
        "chat": DEEPSEEK_MODELS + [m for m in ollama_models if m["kind"] == "chat"],
        "embedding": embedding,
        "deepseek_key_configured": deepseek_configured,
        "ollama_online": ollama_online,
        "ollama_bases": bases,
    }
