"""Model name heuristics and display-name formatting."""
from __future__ import annotations

import re

_NON_CHAT_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"embed",
        r"(^|[/_.-])bge([/_.-]|$)",
        r"(^|[/_.-])gte([/_.-]|$)",
        r"(^|[/_.-])e5([/_.-]|$)",
        r"rerank",
        r"whisper",
        r"asr",
        r"speech-recognition",
        r"tts",
        r"text-to-speech",
        r"speech",
        r"transcri",
        r"voice",
        r"gsr",
        r"dall-?e",
        r"stable-diffusion",
        r"sdxl",
        r"(^|[/_.-])flux([/_.-]|$)",
        r"kolors",
        r"image",
        r"captioner",
        r"ocr",
        r"moderation",
        r"(^|[/_.-])audio([/_.-]|$)",
        r"(^|[/_.-])realtime([/_.-]|$)",
        r"(^|[/_.-])realtime",
    )
]

_BRANDS = {
    "deepseek": "DeepSeek",
    "qwen": "Qwen",
    "glm": "GLM",
    "gpt": "GPT",
    "claude": "Claude",
    "gemini": "Gemini",
    "llama": "Llama",
    "mistral": "Mistral",
    "ernie": "ERNIE",
    "kimi": "Kimi",
    "minimax": "MiniMax",
    "mimo": "MiMo",
    "hunyuan": "Hunyuan",
    "step": "Step",
    "grok": "Grok",
    "ovis": "Ovis",
    "internvl": "InternVL",
    "pixtral": "Pixtral",
    "llava": "LLaVA",
    "vl": "VL",
}

_UPPER_WORDS = re.compile(r"^(ai|api|moe|llm|tts|ocr|omni)$", re.IGNORECASE)


def is_chat_model(model_id) -> bool:
    text = str(model_id or "")
    return not any(pattern.search(text) for pattern in _NON_CHAT_PATTERNS)


def pretty_model_name(model_id) -> str:
    raw = str(model_id or "")
    parts = raw.split("/")
    s = parts[-1] if parts[-1] else raw
    s = re.sub(r":(free|nitro)$", "", s, flags=re.IGNORECASE)
    s = re.sub(r"[-_]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    words = []
    for part in s.split(" "):
        if not part:
            words.append(part)
            continue
        key = part.lower()
        if key in _BRANDS:
            words.append(_BRANDS[key])
        elif _UPPER_WORDS.match(part):
            words.append(part.upper())
        else:
            words.append(part[0].upper() + part[1:])
    return " ".join(words)
