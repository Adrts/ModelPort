"""Shared adapter helpers (protocol metadata, limits, headers, capabilities)."""
from __future__ import annotations

import re
from typing import Any

from ..protocols import PROTOCOLS
from ..util import (
    is_finite_number,
    js_round,
    js_str,
    js_trim,
    strip_version_suffix,
)


def protocol_label(protocol):
    return PROTOCOLS.get(protocol, {}).get("label") or protocol


ZCODE_RESERVED_PROVIDER_ID = re.compile(r"^(builtin:|account:)")


def env_var_name(entry):
    if entry.get("envVar"):
        return entry["envVar"]
    provider_id = js_str(entry.get("providerId") or "")
    derived = re.sub(r"[^A-Z0-9]+", "_", provider_id.upper(), flags=re.ASCII)
    derived = re.sub(r"^_+|_+$", "", derived)
    return f"{derived or 'PROVIDER'}_API_KEY"


def opencode_model_key(model_id) -> str:
    text = re.sub(r"[#\s]+", "-", js_str(model_id))
    return js_trim(text) or "model"


def merge_headers(existing_headers, current_headers, managed_names=None):
    if isinstance(existing_headers, dict):
        out = dict(existing_headers)
    else:
        out = {}
    managed = set()
    if isinstance(managed_names, list):
        for name in managed_names:
            managed.add(js_str(name).lower())
    if managed:
        for name in list(out.keys()):
            if name.lower() in managed:
                del out[name]
    if isinstance(current_headers, dict):
        for name, value in current_headers.items():
            out[name] = value
    return out


def target_base_url(protocol, base_url):
    if protocol == "anthropic":
        return strip_version_suffix(base_url, ["v1"])
    return re.sub(r"/+$", "", js_str("" if base_url is None else base_url))


def resolve_model_limits(model, limits=None):
    limits = limits if isinstance(limits, dict) else {}
    from ..util import js_number

    context = js_number(model.get("contextWindow"))
    output = js_number(model.get("maxOutput"))
    raw_context = js_round(context) if is_finite_number(context) and context > 0 else None
    raw_output = js_round(output) if is_finite_number(output) and output > 0 else None
    context_cap = js_number(limits.get("maxContext"))
    has_context_cap = is_finite_number(context_cap) and context_cap > 0
    context_cap_value = js_round(context_cap) if has_context_cap else None
    if raw_context is None:
        context_window = context_cap_value
    elif has_context_cap and context_cap_value is not None:
        context_window = min(raw_context, context_cap_value)
    else:
        context_window = raw_context
    cap = js_number(limits.get("maxOutput"))
    has_cap = is_finite_number(cap) and cap > 0
    cap_value = js_round(cap) if has_cap else None
    if raw_output is None:
        max_output = cap_value
    elif has_cap and cap_value is not None:
        max_output = min(raw_output, cap_value)
    else:
        max_output = raw_output
    return {
        "rawContext": raw_context,
        "contextWindow": context_window,
        "rawOutput": raw_output,
        "maxOutput": max_output,
        "contextCapped": context_window is not None and raw_context is not None and context_window < raw_context,
        "capped": max_output is not None and raw_output is not None and max_output < raw_output,
    }


def formatted_cost(model):
    cost = model.get("cost")
    if not isinstance(cost, dict):
        return None
    if not is_finite_number(cost.get("input")) or not is_finite_number(cost.get("output")):
        return None
    return {
        "input": cost["input"],
        "output": cost["output"],
        "cacheRead": cost["cacheRead"] if is_finite_number(cost.get("cacheRead")) else 0,
        "cacheWrite": cost["cacheWrite"] if is_finite_number(cost.get("cacheWrite")) else 0,
    }


def opencode_capabilities(model):
    caps: dict[str, Any] = {}
    if isinstance(model.get("tools"), bool):
        caps["tools"] = model["tools"]
    if isinstance(model.get("vision"), bool):
        caps["input"] = ["text", "image"] if model["vision"] else ["text"]
    caps["output"] = ["text"]
    if model.get("reasoning") is True:
        reasoning: dict[str, Any] = {"supported": True}
        efforts_raw = model.get("reasoningEfforts")
        if isinstance(efforts_raw, list) and efforts_raw:
            efforts = [x for x in efforts_raw if isinstance(x, str) and x not in ("none", "default")]
            if efforts:
                reasoning["effort"] = efforts
        caps["reasoning"] = reasoning
    return caps
