"""读取某个供应商当前账号可用的模型列表。

设置页在用户填好类型 / 地址 / Key 后调用，选择器里直接列出账号里的模型，
不用手写模型名。各协议的列模型接口不一样：

- OpenAI 兼容：`GET {base}/models`（Base 没带 `/v1` 时自动补一次）
- Ollama：`GET {base}/api/tags`
- Anthropic：`GET {base}/v1/models`（`x-api-key` + `anthropic-version`）
- Gemini：`GET {base}/v1beta/models?key=`（只保留支持 generateContent 的）
"""

from __future__ import annotations

import logging

import httpx

from app.vendors import VENDORS, protocol_of

log = logging.getLogger(__name__)

TIMEOUT = 20.0


def _model_entry(model_id: str, *, kind: str | None = None) -> dict:
    return {
        "id": model_id,
        "label": model_id,
        "kind": kind or ("embedding" if "embed" in model_id.lower() else "chat"),
    }


def _normalize_base(base_url: str, type_name: str) -> str:
    base = (base_url or "").strip().rstrip("/")
    if not base:
        base = str((VENDORS.get(type_name) or {}).get("base_url") or "").rstrip("/")
    return base


async def _openai_models(base: str, api_key: str) -> list[dict]:
    if not base:
        raise RuntimeError("请先填写 Base URL")
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        resp = await client.get(f"{base}/models", headers=headers)
        if resp.status_code == 404 and not base.endswith("/v1"):
            resp = await client.get(f"{base}/v1/models", headers=headers)
    resp.raise_for_status()
    data = resp.json().get("data") or []
    return [m for m in (_model_entry(str(item.get("id") or "")) for item in data) if m["id"]]


async def _ollama_models(base: str) -> list[dict]:
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        resp = await client.get(f"{base}/api/tags")
    resp.raise_for_status()
    models = []
    for item in resp.json().get("models") or []:
        name = str(item.get("name") or "")
        if name:
            models.append(_model_entry(name))
    return models


async def _anthropic_models(base: str, api_key: str) -> list[dict]:
    if not api_key:
        raise RuntimeError("请先填写 API Key")
    url = f"{base}/models" if base.endswith("/v1") else f"{base}/v1/models"
    headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01"}
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        resp = await client.get(url, headers=headers)
    resp.raise_for_status()
    data = resp.json().get("data") or []
    return [m for m in (_model_entry(str(item.get("id") or "")) for item in data) if m["id"]]


async def _gemini_models(base: str, api_key: str) -> list[dict]:
    if not api_key:
        raise RuntimeError("请先填写 API Key")
    url = f"{base}/models" if base.endswith("/v1beta") else f"{base}/v1beta/models"
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        resp = await client.get(url, params={"key": api_key})
    resp.raise_for_status()
    models = []
    for item in resp.json().get("models") or []:
        name = str(item.get("name") or "")
        methods = item.get("supportedGenerationMethods") or []
        if not name or "generateContent" not in methods:
            continue
        model_id = name.removeprefix("models/")
        models.append(_model_entry(model_id, kind="embedding" if "embed" in model_id else "chat"))
    return models


async def fetch_models(type_name: str, base_url: str, api_key: str) -> list[dict]:
    """返回 [{'id','label','kind'}]；网络/鉴权错误会向上抛，由路由转成错误文本。"""
    protocol = protocol_of(type_name)
    base = _normalize_base(base_url, type_name)
    if protocol == "fake":
        return list((VENDORS.get(type_name) or {}).get("models") or [])
    if protocol == "ollama":
        return await _ollama_models(base)
    if protocol == "anthropic":
        return await _anthropic_models(base, api_key)
    if protocol == "gemini":
        return await _gemini_models(base, api_key)
    return await _openai_models(base, api_key)
