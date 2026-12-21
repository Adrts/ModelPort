"""Export-time reasoning override applied to plan-local model copies."""
from __future__ import annotations


def normalize_reasoning_mode(value):
    return value if value in ("on", "off", "follow") else "follow"


def apply_reasoning_mode(model, mode):
    normalized = normalize_reasoning_mode(mode)
    if normalized == "follow":
        return model
    if normalized == "on":
        nxt = dict(model)
        nxt["reasoning"] = True
        return nxt
    nxt = dict(model)
    nxt["reasoning"] = False
    nxt.pop("reasoningEfforts", None)
    return nxt
