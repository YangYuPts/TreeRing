from __future__ import annotations

import pytest

from ai.anthropic import AnthropicProvider
from ai.bundle import build_provider
from ai.gemini import GeminiProvider
from app.settings_store import normalize_provider

HEADERS = {"Authorization": "Bearer test-token"}


def test_vendors_cover_common_providers(client) -> None:
    data = client.get("/api/v1/settings", headers=HEADERS).json()
    vendors = {item["type"]: item for item in data["vendors"]}
    for key in (
        "deepseek",
        "openai",
        "anthropic",
        "gemini",
        "moonshot",
        "qwen",
        "zhipu",
        "siliconflow",
        "openrouter",
        "ollama",
        "openai_compat",
    ):
        assert key in vendors, key
    assert vendors["anthropic"]["protocol"] == "anthropic"
    assert vendors["gemini"]["protocol"] == "gemini"
    assert vendors["openai"]["base_url"] == "https://api.openai.com/v1"
    assert vendors["deepseek"]["models"][0]["id"] == "deepseek-chat"


def test_model_listing_fake_returns_presets(client) -> None:
    resp = client.post(
        "/api/v1/settings/models/available", headers=HEADERS, json={"type": "fake"}
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["protocol"] == "fake"
    assert data["models"][0]["id"] == "fake"


def test_model_listing_unknown_type_is_rejected(client) -> None:
    resp = client.post(
        "/api/v1/settings/models/available",
        headers=HEADERS,
        json={"type": "not-a-vendor"},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "invalid_settings"


def test_default_base_url_comes_from_vendor_preset(settings) -> None:
    provider = normalize_provider(
        {"id": "oa", "kind": "chat", "type": "openai", "model": "gpt-4o"}
    )
    assert provider["base_url"] == "https://api.openai.com/v1"


def test_build_provider_dispatches_by_protocol(settings) -> None:
    anthropic = build_provider(
        {
            "type": "anthropic",
            "kind": "chat",
            "model": "claude-sonnet-4-5",
            "base_url": "",
        },
        "k",
        settings,
    )
    assert isinstance(anthropic, AnthropicProvider)
    assert anthropic.base_url == "https://api.anthropic.com"

    gemini = build_provider(
        {"type": "gemini", "kind": "chat", "model": "gemini-2.5-flash", "base_url": ""},
        "k",
        settings,
    )
    assert isinstance(gemini, GeminiProvider)


def test_anthropic_rejects_embedding_role(settings) -> None:
    with pytest.raises(ValueError):
        build_provider(
            {"type": "anthropic", "kind": "embedding", "model": "claude", "base_url": ""},
            "k",
            settings,
        )


def test_anthropic_payload_moves_system_and_maps_params(settings) -> None:
    provider = AnthropicProvider(
        base_url="https://api.anthropic.com",
        api_key="k",
        model="claude-sonnet-4-5",
        params={"max_tokens": 100, "temperature": 0.2},
    )
    payload = provider._payload(
        [
            {"role": "system", "content": "你是朋友"},
            {"role": "user", "content": "你好"},
        ]
    )
    assert payload["system"] == "你是朋友"
    assert payload["messages"] == [{"role": "user", "content": "你好"}]
    assert payload["max_tokens"] == 100
    assert payload["temperature"] == 0.2
    assert provider._url() == "https://api.anthropic.com/v1/messages"


def test_gemini_urls_include_version_and_model(settings) -> None:
    provider = GeminiProvider(
        base_url="https://generativelanguage.googleapis.com",
        api_key="k",
        model="gemini-2.5-flash",
    )
    assert provider._url("generateContent") == (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-2.5-flash:generateContent"
    )


def test_settings_accepts_native_provider_types(client) -> None:
    providers = client.get("/api/v1/settings", headers=HEADERS).json()["providers"]
    providers.append(
        {
            "id": "claude-main",
            "kind": "chat",
            "type": "anthropic",
            "name": "Claude",
            "base_url": "https://api.anthropic.com",
            "model": "claude-sonnet-4-5",
            "enabled": True,
            "params": {},
            "note": "",
        }
    )
    resp = client.patch("/api/v1/settings", headers=HEADERS, json={"providers": providers})
    assert resp.status_code == 200, resp.text
    saved = {item["id"]: item for item in resp.json()["providers"]}
    assert saved["claude-main"]["type"] == "anthropic"
    assert saved["claude-main"]["type_label"] == "Anthropic Claude"
