"""Anthropic Claude 原生接口（Messages API）。

OpenAI 兼容网关不覆盖 Claude 的协议，这里单独实现最小闭环：
- `complete()` 走 `POST /v1/messages`，`x-api-key` + `anthropic-version`；
- Anthropic 不提供嵌入接口，`embed()` 直接抛错。
"""

from __future__ import annotations

import httpx

DEFAULT_TIMEOUT = 120.0
ANTHROPIC_VERSION = "2023-06-01"
DEFAULT_MAX_TOKENS = 4096


class AnthropicProvider:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        params: dict | None = None,
    ) -> None:
        self.base_url = (base_url or "https://api.anthropic.com").rstrip("/")
        self.api_key = api_key
        self.model = model
        self.params = dict(params or {})
        self.timeout = httpx.Timeout(
            float(self.params.get("timeout") or DEFAULT_TIMEOUT), connect=10.0
        )

    def _url(self) -> str:
        if self.base_url.endswith("/v1"):
            return f"{self.base_url}/messages"
        return f"{self.base_url}/v1/messages"

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            raise RuntimeError("未配置 API Key：请到设置页填写并保存")
        return {
            "x-api-key": self.api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }

    def _payload(self, messages: list[dict]) -> dict:
        system_parts: list[str] = []
        converted: list[dict] = []
        for message in messages:
            role = message.get("role")
            content = str(message.get("content") or "")
            if role == "system":
                system_parts.append(content)
            else:
                converted.append(
                    {"role": "assistant" if role == "assistant" else "user", "content": content}
                )
        payload: dict = {
            "model": self.model,
            "max_tokens": int(self.params.get("max_tokens") or DEFAULT_MAX_TOKENS),
            "messages": converted,
        }
        if system_parts:
            payload["system"] = "\n\n".join(system_parts)
        if self.params.get("temperature") is not None:
            payload["temperature"] = self.params["temperature"]
        if self.params.get("top_p") is not None:
            payload["top_p"] = self.params["top_p"]
        extra = self.params.get("extra_body") or {}
        if isinstance(extra, dict):
            payload.update(extra)
        return payload

    async def complete(self, messages: list[dict], **kwargs) -> str:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                self._url(), json=self._payload(messages), headers=self._headers()
            )
        resp.raise_for_status()
        blocks = resp.json().get("content") or []
        texts = [str(block.get("text") or "") for block in blocks if block.get("type") == "text"]
        return "".join(texts)

    async def embed(self, text: str) -> list[float]:
        raise RuntimeError("Anthropic 不提供 embedding 接口：请单独配置一个嵌入模型")
