"""Export-time capability overrides applied to plan-local model copies."""
from __future__ import annotations

CAPABILITY_MODE_KEYS = ["vision", "tools"]
_MODES = ["follow", "on", "off"]


def normalize_capability_modes(input_value=None):
    out = {}
    source = input_value if isinstance(input_value, dict) else {}
    for key in CAPABILITY_MODE_KEYS:
        value = source.get(key)
        out[key] = value if value in _MODES else "follow"
    return out


def apply_capability_modes(model, modes=None):
    modes = modes if isinstance(modes, dict) else {}
    nxt = dict(model)
    for key in CAPABILITY_MODE_KEYS:
        if modes.get(key) == "on":
            nxt[key] = True
        elif modes.get(key) == "off":
            nxt[key] = False
    return nxt
