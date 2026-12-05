"""按设置组装 provider 组合：主对话 / 回退对话 / embedding。

管道只依赖 `complete()` 与 `embed()`；主对话失败时自动尝试回退模型。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ai.ollama import OllamaChatProvider, OllamaEmbedProvider
from ai.openai_compat import OpenAICompatProvider

if TYPE_CHECKING:
    from app.config import Settings

log = logging.getLogger(__name__)

DEFAULT_BASE = {
    "deepseek": "https://api.deepseek.com",
    "ollama": "http://127.0.0.1:11434",
    "openai_compat": "",
    "fake": "",
}


@dataclass(frozen=True)
class ChatTarget:
    provider: str
    model: str
    base_url: str


class ProviderBundle:
    def __init__(
        self,
        *,
        primary: Any = None,
        fallback: Any = None,
        embedder: Any = None,
    ) -> None:
        self.primary = primary
        self.fallback = fallback
        self.embedder = embedder

    @property
    def primary_label(self) -> str:
        if self.primary is None:
            return "未配置"
        return getattr(self.primary, "model", None) or type(self.primary).__name__

    async def complete(self, messages: list[dict], **kwargs) -> str:
        if self.primary is None:
            raise RuntimeError("未配置主对话模型：请到设置页选择并保存")
        try:
            return await self.primary.complete(messages, **kwargs)
        except Exception as exc:  # noqa: BLE001 - 回退策略需要吞掉一切主模型错误
            if self.fallback is None:
                raise
            log.warning("主对话模型失败（%s），尝试回退模型：%s", type(exc).__name__, exc)
            return await self.fallback.complete(messages, **kwargs)

    async def embed(self, text: str) -> list[float]:
        if self.embedder is None:
            raise RuntimeError("未配置 embedding 模型：请到设置页选择并保存")
        return await self.embedder.embed(text)


def _resolve_base(spec: dict, provider: str) -> str:
    return (spec.get("base_url") or DEFAULT_BASE.get(provider, "")).strip()


def _build_chat(spec: dict | None, api_key: str, settings: Settings) -> Any:
    if not spec:
        return None
    provider = spec.get("provider", "")
    model = (spec.get("model") or "").strip()
    if provider == "fake":
        from fakes.fake_provider import FakeProvider

        return FakeProvider(settings)
    if not model:
        return None
    base = _resolve_base(spec, provider)
    if provider == "ollama":
        return OllamaChatProvider(base_url=base, model=model)
    if provider in {"deepseek", "openai_compat"}:
        return OpenAICompatProvider(base_url=base, api_key=api_key, model=model, provider=provider)
    raise ValueError(f"未知的对话 provider: {provider}")


def _build_embedder(spec: dict | None, api_key: str, settings: Settings) -> Any:
    if not spec:
        return None
    provider = spec.get("provider", "")
    model = (spec.get("model") or "").strip()
    if provider == "fake":
        from fakes.fake_provider import FakeProvider

        return FakeProvider(settings)
    if not model:
        return None
    base = _resolve_base(spec, provider)
    if provider == "ollama":
        return OllamaEmbedProvider(base_url=base, model=model)
    if provider in {"deepseek", "openai_compat"}:
        return OpenAICompatProvider(base_url=base, api_key=api_key, model=model, provider=provider)
    raise ValueError(f"未知的 embedding provider: {provider}")


def build_bundle(cfg: dict, api_key: str, settings: Settings) -> ProviderBundle:
    return ProviderBundle(
        primary=_build_chat(cfg.get("primary"), api_key, settings),
        fallback=_build_chat(cfg.get("fallback"), api_key, settings),
        embedder=_build_embedder(cfg.get("embedding"), api_key, settings),
    )
