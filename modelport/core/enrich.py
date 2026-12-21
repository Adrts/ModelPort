"""Model capability enrichment and manual override handling."""
from __future__ import annotations

import math
import re

from .heuristics import is_chat_model, pretty_model_name
from .util import clamp_int, is_finite_number, js_str, js_trim


def detect_uniform(models):
    contexts = [m.get("contextWindow") for m in models if is_finite_number(m.get("contextWindow")) and m.get("contextWindow") > 0]
    outputs = [m.get("maxOutput") for m in models if is_finite_number(m.get("maxOutput")) and m.get("maxOutput") > 0]

    def stats(values):
        if len(values) < 5:
            return {"suspicious": False, "value": None, "count": len(values), "matches": 0}
        counts = {}
        for value in values:
            counts[value] = counts.get(value, 0) + 1
        best = None
        best_count = 0
        for value, count in counts.items():
            if count > best_count:
                best = value
                best_count = count
        return {
            "suspicious": best_count / len(values) >= 0.7,
            "value": best,
            "count": len(values),
            "matches": best_count,
        }

    return {"context": stats(contexts), "output": stats(outputs)}


def _clean_display_name(value, model_id):
    if not isinstance(value, str) or not value:
        return None
    name = js_trim(value)
    if not name or len(name) > 90:
        return None
    if name.lower() == js_str(model_id).lower():
        return None
    return name


_NON_CHAT_TYPE_HINT = re.compile(r"embed|rerank|transcri|speech|tts|image|audio|moderation")


def enrich_model(raw):
    sources = {}
    confidence = {}
    warnings = []

    context_window = None
    raw_context = raw.get("contextWindow")
    if is_finite_number(raw_context) and raw_context > 0:
        context_window = clamp_int(raw_context, min_value=1000, max_value=20_000_000)
        sources["contextWindow"] = "provider"
        confidence["contextWindow"] = "high"

    max_output = None
    raw_output = raw.get("maxOutput")
    if is_finite_number(raw_output) and raw_output > 0:
        max_output = clamp_int(raw_output, min_value=128, max_value=20_000_000)
        sources["maxOutput"] = "provider"
        confidence["maxOutput"] = "high"
    if context_window is not None and max_output is not None and max_output > context_window:
        max_output = min(max_output, max(1024, math.floor(context_window / 2)))

    vision = None
    if isinstance(raw.get("vision"), bool):
        vision = raw["vision"]
        sources["vision"] = "provider"
        confidence["vision"] = "high"

    reasoning = None
    if isinstance(raw.get("reasoning"), bool):
        reasoning = raw["reasoning"]
        sources["reasoning"] = "provider"
        confidence["reasoning"] = "high"

    tools = None
    if isinstance(raw.get("tools"), bool):
        tools = raw["tools"]
        sources["tools"] = "provider"
        confidence["tools"] = "high"

    cleaned_name = _clean_display_name(raw.get("displayName"), raw.get("id"))
    display_name = cleaned_name or pretty_model_name(raw.get("id"))
    display_name_source = "provider" if cleaned_name else "derived"

    type_hint = js_str(raw.get("rawType") or "").lower()
    non_chat_hint = _NON_CHAT_TYPE_HINT.search(type_hint) is not None
    model_type = "chat" if is_chat_model(raw.get("id")) and not non_chat_hint else "other"
    if model_type == "other":
        warnings.append("这可能不是对话模型，默认不会勾选。")

    efforts_raw = raw.get("reasoningEfforts")
    reasoning_efforts = (
        [value for value in efforts_raw if isinstance(value, str)]
        if isinstance(efforts_raw, list) and efforts_raw
        else []
    )

    result = {
        "id": raw.get("id"),
        "displayName": display_name,
        "displayNameSource": display_name_source,
        "type": model_type,
        "canonicalId": raw.get("id"),
        "contextWindow": context_window,
        "maxOutput": max_output,
        "vision": vision,
        "reasoning": reasoning,
        "reasoningEfforts": reasoning_efforts,
        "tools": tools,
        "modalities": raw.get("modalities") or None,
        "cost": None,
        "createdAt": raw.get("created") or None,
        "ownedBy": raw.get("ownedBy") or None,
        "sources": sources,
        "confidence": confidence,
        "estimated": [],
        "warnings": warnings,
    }
    if raw.get("rawType"):
        result["raw"] = {"type": raw["rawType"]}
    return result


_OVERRIDE_FIELDS = ["displayName", "contextWindow", "maxOutput", "vision", "reasoning", "tools"]
_BOOLEAN_OVERRIDE_FIELDS = ["vision", "reasoning", "tools"]


def validate_overrides(input_value):
    if input_value is None:
        return {}
    if not isinstance(input_value, dict):
        return {}
    out = {}
    for model_id, patch in input_value.items():
        if not isinstance(patch, dict):
            continue
        if not isinstance(model_id, str) or len(model_id) > 200:
            continue
        clean = {}
        if isinstance(patch.get("displayName"), str) and patch["displayName"].strip():
            clean["displayName"] = patch["displayName"].strip()[:120]
        if patch.get("contextWindow") is None and "contextWindow" in patch:
            clean["contextWindow"] = None
        else:
            ctx = clamp_int(patch.get("contextWindow"), min_value=1000, max_value=20_000_000, fallback=None)
            if ctx:
                clean["contextWindow"] = ctx
        if patch.get("maxOutput") is None and "maxOutput" in patch:
            clean["maxOutput"] = None
        else:
            out_max = clamp_int(patch.get("maxOutput"), min_value=128, max_value=20_000_000, fallback=None)
            if out_max:
                clean["maxOutput"] = out_max
        for key in _BOOLEAN_OVERRIDE_FIELDS:
            if isinstance(patch.get(key), bool):
                clean[key] = patch[key]
        if clean:
            out[model_id] = clean
    return out


def apply_overrides(model, patch):
    if not patch:
        return model
    nxt = dict(model)
    nxt["sources"] = dict(model.get("sources") or {})
    nxt["confidence"] = dict(model.get("confidence") or {})
    for key in _OVERRIDE_FIELDS:
        if key not in patch:
            continue
        nxt[key] = patch[key]
        nxt["sources"][key] = "manual"
        nxt["confidence"][key] = "high"
        nxt["estimated"] = [field for field in (nxt.get("estimated") or []) if field != key]
    if patch.get("contextWindow") and nxt.get("maxOutput") is not None and nxt["maxOutput"] > patch["contextWindow"]:
        nxt["maxOutput"] = max(1024, math.floor(patch["contextWindow"] / 2))
    nxt["hasOverrides"] = True
    return nxt
