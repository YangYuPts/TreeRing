"""Ollama 原生接口：/api/chat 对话、/api/embed 向量。

不依赖 ollama Python 包，直接用 HTTP，方便跨机器指向服务器上的 Ollama。
参数透传：temperature / top_p 进 `options`，max_tokens 映射为 `num_predict`，
`extra_body` 原样合并进请求体。
"""

from __future__ import annotations

import httpx

DEFAULT_TIMEOUT = 300.0


def _options(params: dict) -> dict:
    options: dict = {}
    if params.get("temperature") is not None:
        options["temperature"] = params["temperature"]
    if params.get("top_p") is not None:
        options["top_p"] = params["top_p"]
    if params.get("max_tokens") is not None:
        options["num_predict"] = params["max_tokens"]
    return options


class OllamaChatProvider:
    def __init__(self, *, base_url: str, model: str, params: dict | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.params = dict(params or {})
        self.timeout = httpx.Timeout(
            float(self.params.get("timeout") or DEFAULT_TIMEOUT), connect=10.0
        )

    async def complete(self, messages: list[dict], **kwargs) -> str:
        payload: dict = {"model": self.model, "messages": messages, "stream": False}
        options = _options(self.params)
        if options:
            payload["options"] = options
        extra = self.params.get("extra_body") or {}
        if isinstance(extra, dict):
            payload.update({k: v for k, v in extra.items() if k != "stream"})
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(f"{self.base_url}/api/chat", json=payload)
        resp.raise_for_status()
        data = resp.json()
        return str(data["message"]["content"])

    async def embed(self, text: str) -> list[float]:
        raise RuntimeError("OllamaChatProvider 不负责 embedding，请检查设置")


class OllamaEmbedProvider:
    def __init__(self, *, base_url: str, model: str, params: dict | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.params = dict(params or {})
        self.timeout = httpx.Timeout(
            float(self.params.get("timeout") or DEFAULT_TIMEOUT), connect=10.0
        )

    async def complete(self, messages: list[dict], **kwargs) -> str:
        raise RuntimeError("OllamaEmbedProvider 不负责对话，请检查设置")

    async def embed(self, text: str) -> list[float]:
        payload: dict = {"model": self.model, "input": text}
        extra = self.params.get("extra_body") or {}
        if isinstance(extra, dict):
            payload.update({k: v for k, v in extra.items() if k != "stream"})
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(f"{self.base_url}/api/embed", json=payload)
        resp.raise_for_status()
        data = resp.json()
        return [float(x) for x in data["embeddings"][0]]
