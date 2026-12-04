"""AI 提供商抽象层（P13：管道只依赖协议，不绑厂商 SDK）。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from app.config import Settings


class AIProvider(Protocol):
    async def complete(self, messages: list[dict], **kwargs) -> str: ...

    async def embed(self, text: str) -> list[float]: ...


def get_provider(settings: Settings) -> AIProvider:
    if settings.fake_ai or settings.ai_provider == "fake":
        from fakes.fake_provider import FakeProvider

        return FakeProvider(settings)
    if settings.ai_provider == "ollama":
        raise NotImplementedError("OllamaProvider 尚未实现（阶段一）")
    if settings.ai_provider in {"openai", "openai_compat"}:
        raise NotImplementedError("OpenAICompatProvider 尚未实现（阶段一）")
    raise ValueError(f"未知的 AI_PROVIDER: {settings.ai_provider}")
