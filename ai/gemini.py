"""Google Gemini 原生接口（Generative Language API）。

Key 通过查询参数 `?key=` 传递：
- `complete()` → `POST /v1beta/models/{model}:generateContent`
- `embed()`    → `POST /v1beta/models/{model}:embedContent`
"""

from __future__ import annotations

import httpx

DEFAULT_TIMEOUT = 120.0


class GeminiProvider:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        params: dict | None = None,
    ) -> None:
        self.base_url = (base_url or "https://generativelanguage.googleapis.com").rstrip("/")
        self.api_key = api_key
        self.model = model
        self.params = dict(params or {})
        self.timeout = httpx.Timeout(
            float(self.params.get("timeout") or DEFAULT_TIMEOUT), connect=10.0
        )

    def _url(self, action: str) -> str:
        base = self.base_url
        if not base.endswith("/v1beta"):
            base = f"{base}/v1beta"
        return f"{base}/models/{self.model}:{action}"

    def _check_key(self) -> str:
        if not self.api_key:
            raise RuntimeError("未配置 API Key：请到设置页填写并保存")
        return self.api_key

    async def complete(self, messages: list[dict], **kwargs) -> str:
        system_parts: list[str] = []
        contents: list[dict] = []
        for message in messages:
            role = message.get("role")
            text = str(message.get("content") or "")
            if role == "system":
                system_parts.append(text)
                continue
            contents.append(
                {
                    "role": "model" if role == "assistant" else "user",
                    "parts": [{"text": text}],
                }
            )
        payload: dict = {"contents": contents}
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        generation: dict = {}
        if self.params.get("temperature") is not None:
            generation["temperature"] = self.params["temperature"]
        if self.params.get("max_tokens") is not None:
            generation["maxOutputTokens"] = int(self.params["max_tokens"])
        if self.params.get("top_p") is not None:
            generation["topP"] = self.params["top_p"]
        if generation:
            payload["generationConfig"] = generation
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                self._url("generateContent"),
                json=payload,
                params={"key": self._check_key()},
            )
        resp.raise_for_status()
        candidates = resp.json().get("candidates") or []
        if not candidates:
            return ""
        parts = (candidates[0].get("content") or {}).get("parts") or []
        return "".join(str(part.get("text") or "") for part in parts)

    async def embed(self, text: str) -> list[float]:
        payload = {"content": {"parts": [{"text": text}]}}
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                self._url("embedContent"),
                json=payload,
                params={"key": self._check_key()},
            )
        resp.raise_for_status()
        values = ((resp.json().get("embedding") or {}).get("values")) or []
        return [float(x) for x in values]
