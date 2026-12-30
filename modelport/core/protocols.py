"""Protocol metadata shared by core, targets and adapters."""
from __future__ import annotations

PROTOCOLS: dict[str, dict[str, str]] = {
    "openai-chat": {
        "id": "openai-chat",
        "label": "OpenAI Chat Completions",
        "short": "Chat",
        "hint": "大多数兼容服务；Base URL 通常以 /v1 结尾",
        "piApi": "openai-completions",
        "opencodePackage": "@opencode/ai/providers/openai-compatible",
    },
    "openai-responses": {
        "id": "openai-responses",
        "label": "OpenAI Responses",
        "short": "Responses",
        "hint": "适合需要 Responses API 的客户端；并非所有兼容网关都实现了它",
        "piApi": "openai-responses",
        "opencodePackage": "@opencode/ai/providers/openai-compatible/responses",
    },
    "anthropic": {
        "id": "anthropic",
        "label": "Anthropic Messages",
        "short": "Anthropic",
        "hint": "Anthropic Messages 协议；Base URL 填主机根路径或 /anthropic 前缀",
        "piApi": "anthropic-messages",
        "opencodePackage": "@opencode/ai/providers/anthropic-compatible",
    },
}
