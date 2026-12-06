"""常见 AI 供应商预设：类型 → 显示名、协议、默认地址、常见模型。

新增供应商只需要在这里加一行；`settings_store`、provider 工厂与模型列表接口
都从这里读取元数据，前端也通过 `/api/v1/settings` 的 `vendors` 字段渲染下拉框。
"""

from __future__ import annotations

VENDORS: dict[str, dict] = {
    "deepseek": {
        "label": "DeepSeek",
        "protocol": "openai",
        "base_url": "https://api.deepseek.com",
        "note": "对话与推理；OpenAI 兼容",
        "models": [
            {"id": "deepseek-chat", "label": "DeepSeek Chat（V3，日常）", "kind": "chat"},
            {"id": "deepseek-reasoner", "label": "DeepSeek Reasoner（R1，推理）", "kind": "chat"},
        ],
    },
    "openai": {
        "label": "OpenAI",
        "protocol": "openai",
        "base_url": "https://api.openai.com/v1",
        "note": "官方 API",
        "models": [
            {"id": "gpt-4o", "label": "GPT-4o", "kind": "chat"},
            {"id": "gpt-4o-mini", "label": "GPT-4o mini", "kind": "chat"},
            {"id": "gpt-4.1", "label": "GPT-4.1", "kind": "chat"},
            {"id": "o3-mini", "label": "o3-mini（推理）", "kind": "chat"},
            {"id": "text-embedding-3-small", "label": "embedding-3-small", "kind": "embedding"},
            {"id": "text-embedding-3-large", "label": "embedding-3-large", "kind": "embedding"},
        ],
    },
    "anthropic": {
        "label": "Anthropic Claude",
        "protocol": "anthropic",
        "base_url": "https://api.anthropic.com",
        "note": "Claude 原生协议；不提供嵌入接口",
        "models": [
            {"id": "claude-sonnet-4-5", "label": "Claude Sonnet 4.5", "kind": "chat"},
            {"id": "claude-opus-4-1", "label": "Claude Opus 4.1", "kind": "chat"},
            {"id": "claude-haiku-4-5", "label": "Claude Haiku 4.5", "kind": "chat"},
        ],
    },
    "gemini": {
        "label": "Google Gemini",
        "protocol": "gemini",
        "base_url": "https://generativelanguage.googleapis.com",
        "note": "Gemini 原生协议；Key 走查询参数",
        "models": [
            {"id": "gemini-2.5-pro", "label": "Gemini 2.5 Pro", "kind": "chat"},
            {"id": "gemini-2.5-flash", "label": "Gemini 2.5 Flash", "kind": "chat"},
            {"id": "gemini-2.0-flash", "label": "Gemini 2.0 Flash", "kind": "chat"},
            {"id": "text-embedding-004", "label": "text-embedding-004", "kind": "embedding"},
        ],
    },
    "moonshot": {
        "label": "Moonshot Kimi",
        "protocol": "openai",
        "base_url": "https://api.moonshot.cn/v1",
        "note": "OpenAI 兼容",
        "models": [
            {"id": "kimi-k2-0711-preview", "label": "Kimi K2", "kind": "chat"},
            {"id": "moonshot-v1-128k", "label": "Moonshot v1 128k", "kind": "chat"},
            {"id": "moonshot-v1-32k", "label": "Moonshot v1 32k", "kind": "chat"},
        ],
    },
    "qwen": {
        "label": "阿里云百炼（通义千问）",
        "protocol": "openai",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "note": "OpenAI 兼容模式",
        "models": [
            {"id": "qwen-max", "label": "Qwen Max", "kind": "chat"},
            {"id": "qwen-plus", "label": "Qwen Plus", "kind": "chat"},
            {"id": "qwen-turbo", "label": "Qwen Turbo", "kind": "chat"},
            {"id": "text-embedding-v4", "label": "text-embedding-v4", "kind": "embedding"},
        ],
    },
    "zhipu": {
        "label": "智谱 GLM",
        "protocol": "openai",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "note": "OpenAI 兼容",
        "models": [
            {"id": "glm-4-plus", "label": "GLM-4 Plus", "kind": "chat"},
            {"id": "glm-4-flash", "label": "GLM-4 Flash（免费）", "kind": "chat"},
            {"id": "embedding-3", "label": "embedding-3", "kind": "embedding"},
        ],
    },
    "siliconflow": {
        "label": "硅基流动 SiliconFlow",
        "protocol": "openai",
        "base_url": "https://api.siliconflow.cn/v1",
        "note": "聚合开源模型",
        "models": [
            {"id": "deepseek-ai/DeepSeek-V3", "label": "DeepSeek V3", "kind": "chat"},
            {"id": "Qwen/Qwen3-235B-A22B", "label": "Qwen3 235B", "kind": "chat"},
            {"id": "BAAI/bge-m3", "label": "BGE-M3（嵌入）", "kind": "embedding"},
        ],
    },
    "openrouter": {
        "label": "OpenRouter",
        "protocol": "openai",
        "base_url": "https://openrouter.ai/api/v1",
        "note": "多模型聚合网关",
        "models": [
            {"id": "anthropic/claude-sonnet-4.5", "label": "Claude Sonnet 4.5", "kind": "chat"},
            {"id": "openai/gpt-4o", "label": "GPT-4o", "kind": "chat"},
            {"id": "deepseek/deepseek-chat", "label": "DeepSeek Chat", "kind": "chat"},
        ],
    },
    "groq": {
        "label": "Groq",
        "protocol": "openai",
        "base_url": "https://api.groq.com/openai/v1",
        "note": "低延迟推理",
        "models": [
            {"id": "llama-3.3-70b-versatile", "label": "Llama 3.3 70B", "kind": "chat"},
            {"id": "qwen/qwen3-32b", "label": "Qwen3 32B", "kind": "chat"},
        ],
    },
    "xai": {
        "label": "xAI Grok",
        "protocol": "openai",
        "base_url": "https://api.x.ai/v1",
        "note": "OpenAI 兼容",
        "models": [
            {"id": "grok-4", "label": "Grok 4", "kind": "chat"},
            {"id": "grok-3-mini", "label": "Grok 3 mini", "kind": "chat"},
        ],
    },
    "mistral": {
        "label": "Mistral",
        "protocol": "openai",
        "base_url": "https://api.mistral.ai/v1",
        "note": "OpenAI 兼容",
        "models": [
            {"id": "mistral-large-latest", "label": "Mistral Large", "kind": "chat"},
            {"id": "mistral-small-latest", "label": "Mistral Small", "kind": "chat"},
            {"id": "mistral-embed", "label": "Mistral Embed", "kind": "embedding"},
        ],
    },
    "ollama": {
        "label": "Ollama（本机 / 局域网）",
        "protocol": "ollama",
        "base_url": "http://127.0.0.1:11434",
        "note": "本地模型；无需 Key",
        "models": [
            {
                "id": "qwen3-embedding:0.6b",
                "label": "qwen3-embedding:0.6b（嵌入，1024 维）",
                "kind": "embedding",
            },
            {"id": "nomic-embed-text", "label": "nomic-embed-text（嵌入）", "kind": "embedding"},
        ],
    },
    "lmstudio": {
        "label": "LM Studio（本机）",
        "protocol": "openai",
        "base_url": "http://127.0.0.1:1234/v1",
        "note": "本地 OpenAI 兼容服务；Key 随便填",
        "models": [{"id": "local-model", "label": "当前已加载模型", "kind": "chat"}],
    },
    "openai_compat": {
        "label": "自定义 OpenAI 兼容",
        "protocol": "openai",
        "base_url": "",
        "note": "任意兼容 /chat/completions 的网关",
        "models": [],
    },
    "fake": {
        "label": "假模型（仅开发）",
        "protocol": "fake",
        "base_url": "",
        "note": "FAKE_AI=1 时的确定性假模型",
        "models": [{"id": "fake", "label": "fake", "kind": "chat"}],
    },
}


def vendor(type_name: str) -> dict | None:
    return VENDORS.get(type_name)


def protocol_of(type_name: str) -> str:
    meta = VENDORS.get(type_name) or {}
    return str(meta.get("protocol") or "openai")
