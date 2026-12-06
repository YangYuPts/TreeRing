"""按设置组装 provider 组合：对话链（主 + 备用）与 embedding。

管道只依赖 `complete()` 与 `embed()`。对话链按角色顺序逐个尝试，
前一个失败（网络、限流、鉴权）就自动换下一个，全部失败才抛最后一个错误。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ai.anthropic import AnthropicProvider
from ai.gemini import GeminiProvider
from ai.ollama import OllamaChatProvider, OllamaEmbedProvider
from ai.openai_compat import OpenAICompatProvider
from app.vendors import protocol_of

if TYPE_CHECKING:
    from app.config import Settings
    from app.settings_store import ConfigStore

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChatTarget:
    id: str
    provider: str
    model: str
    base_url: str


class ProviderBundle:
    def __init__(
        self,
        *,
        chain: list[Any] | None = None,
        embedder: Any = None,
        settings: Settings | None = None,
    ) -> None:
        self.chain = [provider for provider in (chain or []) if provider is not None]
        self.embedder = embedder
        self.settings = settings

    @property
    def primary(self) -> Any:
        return self.chain[0] if self.chain else None

    @property
    def fallback(self) -> Any:
        return self.chain[1] if len(self.chain) > 1 else None

    @property
    def primary_label(self) -> str:
        if not self.chain:
            return "未配置"
        first = self.chain[0]
        return getattr(first, "model", None) or type(first).__name__

    async def complete(self, messages: list[dict], **kwargs) -> str:
        if not self.chain:
            raise RuntimeError("未配置对话模型：请到设置页添加并选择主模型")
        last_error: Exception | None = None
        for index, provider in enumerate(self.chain):
            try:
                return await provider.complete(messages, **kwargs)
            except Exception as exc:  # noqa: BLE001 - 回退策略需要吞掉一切模型错误
                last_error = exc
                if index == len(self.chain) - 1:
                    break
                log.warning(
                    "对话模型 %s 失败（%s），尝试下一个：%s",
                    getattr(provider, "model", type(provider).__name__),
                    type(exc).__name__,
                    exc,
                )
        assert last_error is not None
        raise last_error

    async def embed(self, text: str) -> list[float]:
        if self.embedder is None:
            raise RuntimeError("未配置 embedding 模型：请到设置页添加并选择")
        return await self.embedder.embed(text)


def build_provider(spec: dict, api_key: str, settings: Settings) -> Any:
    """按一条 provider 配置创建实例；未知类型抛 ValueError。"""
    provider_type = spec.get("type", "")
    kind = spec.get("kind", "chat")
    params = spec.get("params") or {}
    model = (spec.get("model") or "").strip()
    base_url = (spec.get("base_url") or "").strip().rstrip("/")

    if provider_type == "fake":
        from fakes.fake_provider import FakeProvider

        return FakeProvider(settings, dim=spec.get("dim") or None)

    protocol = protocol_of(provider_type)
    if protocol == "ollama":
        if kind == "embedding":
            return OllamaEmbedProvider(base_url=base_url, model=model, params=params)
        return OllamaChatProvider(base_url=base_url, model=model, params=params)
    if protocol == "anthropic":
        if kind == "embedding":
            raise ValueError("Anthropic 不提供 embedding 模型，请另选嵌入供应商")
        return AnthropicProvider(
            base_url=base_url, api_key=api_key, model=model, params=params
        )
    if protocol == "gemini":
        return GeminiProvider(base_url=base_url, api_key=api_key, model=model, params=params)
    if protocol == "openai":
        return OpenAICompatProvider(
            base_url=base_url,
            api_key=api_key,
            model=model,
            provider=provider_type,
            params=params,
        )
    raise ValueError(f"未知的 provider 类型：{provider_type!r}")


def build_bundle(cfg: dict, store: ConfigStore, settings: Settings) -> ProviderBundle:
    providers = cfg.get("providers") or []
    roles = cfg.get("roles") or {}
    by_id = {p["id"]: p for p in providers}

    chain: list[Any] = []
    order = [roles.get("chat_primary"), *(roles.get("chat_fallbacks") or [])]
    for provider_id in order:
        spec = by_id.get(provider_id)
        if not spec or not spec.get("enabled") or spec.get("kind") != "chat":
            continue
        chain.append(build_provider(spec, store.key_for(provider_id), settings))

    embedder = None
    embedding_id = roles.get("embedding")
    embedding_spec = by_id.get(embedding_id) if embedding_id else None
    if (
        embedding_spec
        and embedding_spec.get("enabled")
        and embedding_spec.get("kind") == "embedding"
    ):
        embedder = build_provider(embedding_spec, store.key_for(embedding_id), settings)

    return ProviderBundle(chain=chain, embedder=embedder, settings=settings)
