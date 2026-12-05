"""OpenAI 兼容接口：DeepSeek 官方 API 与任意兼容网关都可以用。

参数（温度、最大 token、top_p、超时、自定义请求体）从设置页透传：
- 常见参数映射到 `chat/completions` 的顶层字段；
- `extra_body` 原样合并进请求体，便于接各种中转网关的自定义参数。
"""

from __future__ import annotations

import httpx

DEFAULT_TIMEOUT = 120.0


class OpenAICompatProvider:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        provider: str = "deepseek",
        params: dict | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.provider = provider
        self.params = dict(params or {})
        self.timeout = httpx.Timeout(
            float(self.params.get("timeout") or DEFAULT_TIMEOUT), connect=10.0
        )

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            raise RuntimeError("未配置 API Key：请到设置页填写并保存")
        return {"Authorization": f"Bearer {self.api_key}"}

    def _extra(self) -> dict:
        extra = self.params.get("extra_body") or {}
        return dict(extra) if isinstance(extra, dict) else {}

    def _chat_payload(self, messages: list[dict]) -> dict:
        payload: dict = {"model": self.model, "messages": messages, "stream": False}
        for key in ("temperature", "max_tokens", "top_p"):
            if self.params.get(key) is not None:
                payload[key] = self.params[key]
        payload.update({k: v for k, v in self._extra().items() if k != "stream"})
        return payload

    async def complete(self, messages: list[dict], **kwargs) -> str:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                f"{self.base_url}/chat/completions",
                json=self._chat_payload(messages),
                headers=self._headers(),
            )
        resp.raise_for_status()
        data = resp.json()
        return str(data["choices"][0]["message"]["content"])

    async def embed(self, text: str) -> list[float]:
        payload: dict = {"model": self.model, "input": text}
        payload.update(self._extra())
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                f"{self.base_url}/embeddings", json=payload, headers=self._headers()
            )
        resp.raise_for_status()
        return [float(x) for x in resp.json()["data"][0]["embedding"]]
