"""Ollama 原生接口：/api/chat 对话、/api/embed 向量。

不依赖 ollama Python 包，直接用 HTTP，方便跨机器指向服务器上的 Ollama。
"""

from __future__ import annotations

import httpx

TIMEOUT = httpx.Timeout(300.0, connect=10.0)


class OllamaChatProvider:
    def __init__(self, *, base_url: str, model: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model

    async def complete(self, messages: list[dict], **kwargs) -> str:
        payload = {"model": self.model, "messages": messages, "stream": False}
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            resp = await client.post(f"{self.base_url}/api/chat", json=payload)
        resp.raise_for_status()
        data = resp.json()
        return str(data["message"]["content"])

    async def embed(self, text: str) -> list[float]:
        raise RuntimeError("OllamaChatProvider 不负责 embedding，请检查设置")


class OllamaEmbedProvider:
    def __init__(self, *, base_url: str, model: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model

    async def complete(self, messages: list[dict], **kwargs) -> str:
        raise RuntimeError("OllamaEmbedProvider 不负责对话，请检查设置")

    async def embed(self, text: str) -> list[float]:
        payload = {"model": self.model, "input": text}
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            resp = await client.post(f"{self.base_url}/api/embed", json=payload)
        resp.raise_for_status()
        data = resp.json()
        return [float(x) for x in data["embeddings"][0]]
