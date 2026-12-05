"""OpenAI 兼容接口：DeepSeek 官方 API 与任意兼容网关都可以用。"""

from __future__ import annotations

import httpx

TIMEOUT = httpx.Timeout(120.0, connect=10.0)


class OpenAICompatProvider:
    def __init__(
        self, *, base_url: str, api_key: str, model: str, provider: str = "deepseek"
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.provider = provider

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            raise RuntimeError("未配置 API Key：请到设置页填写并保存")
        return {"Authorization": f"Bearer {self.api_key}"}

    async def complete(self, messages: list[dict], **kwargs) -> str:
        payload = {"model": self.model, "messages": messages, "stream": False}
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            resp = await client.post(
                f"{self.base_url}/chat/completions", json=payload, headers=self._headers()
            )
        resp.raise_for_status()
        data = resp.json()
        return str(data["choices"][0]["message"]["content"])

    async def embed(self, text: str) -> list[float]:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            resp = await client.post(
                f"{self.base_url}/embeddings",
                json={"model": self.model, "input": text},
                headers=self._headers(),
            )
        resp.raise_for_status()
        return [float(x) for x in resp.json()["data"][0]["embedding"]]
