"""MiMo Code adapter: writes ~/.config/mimocode/mimocode.json(c) provider."""
from __future__ import annotations

import re
from typing import Any

from ..targets import target_metadata
from ..util import OrderedSet, js_json_dumps, js_keys, js_values, parse_jsonc
from .shared import (
    formatted_cost,
    merge_headers,
    opencode_model_key,
    resolve_model_limits,
    target_base_url,
)

_NPM_BY_PROTOCOL = {
    "openai-chat": "@ai-sdk/openai-compatible",
    "openai-responses": "@ai-sdk/openai",
    "anthropic": "@ai-sdk/anthropic",
}


def _choose_path(ctx):
    options = ctx.get("options") or {}
    if options.get("configPath"):
        return options["configPath"]
    candidates = ctx["configPaths"]["mimo"]
    for key in ("jsonc", "json", "config"):
        if ctx["pathExists"](candidates[key]):
            return candidates[key]
    return candidates["json"]


def _mimo_base_url(protocol, base_url):
    if protocol != "anthropic":
        return target_base_url(protocol, base_url)
    clean = re.sub(r"/+$", "", "" if base_url is None else str(base_url))
    return clean if re.search(r"/v1$", clean, flags=re.IGNORECASE) else f"{clean}/v1"


def _build_provider(entry, options, include_costs, limits, warnings, managed_headers=None):
    existing: dict[str, Any] = entry.get("existingProvider") or {}
    raw_options = existing.get("options")
    existing_options: dict[str, Any] = raw_options if isinstance(raw_options, dict) else {}
    settings: dict[str, Any] = dict(existing_options)
    settings["baseURL"] = _mimo_base_url(entry["connection"]["protocol"], entry["connection"]["baseUrl"])
    key_mode = options.get("keyMode")
    if key_mode == "env":
        settings["apiKey"] = "{env:" + entry["envVar"] + "}"
        warnings.add(f"环境变量 {entry['envVar']} 必须在启动 MiMo Code 前设置，否则该提供商会不可用。")
    elif key_mode == "none" or not entry.get("apiKey"):
        settings.pop("apiKey", None)
    else:
        settings["apiKey"] = entry["apiKey"]
        warnings.add("API Key 会以明文写入 mimocode.json，请勿把该文件提交到公开仓库。")
    headers = merge_headers(existing_options.get("headers"), entry["connection"].get("headers"), managed_headers)
    if headers:
        settings["headers"] = headers
    else:
        settings.pop("headers", None)
    provider = dict(existing)
    provider["name"] = entry["connection"]["label"]
    provider["npm"] = _NPM_BY_PROTOCOL.get(entry["connection"]["protocol"])
    provider["options"] = settings
    models = {}
    capped_count = 0
    context_capped_count = 0
    for model in entry["models"]:
        key = opencode_model_key(model["id"])
        prev = models.get(key) or {}
        applied = resolve_model_limits(model, limits)
        if applied["capped"]:
            capped_count += 1
        if applied["contextCapped"]:
            context_capped_count += 1
        limit = {}
        if applied["contextWindow"] is not None:
            limit["context"] = applied["contextWindow"]
        if applied["maxOutput"] is not None:
            limit["output"] = applied["maxOutput"]
        nxt = dict(prev)
        nxt["name"] = model.get("displayName")
        nxt["limit"] = limit
        if isinstance(model.get("tools"), bool):
            nxt["tool_call"] = model["tools"]
        if isinstance(model.get("vision"), bool):
            nxt["attachment"] = model["vision"]
        if isinstance(model.get("reasoning"), bool):
            nxt["reasoning"] = model["reasoning"]
        if model.get("cost") and include_costs:
            cost = formatted_cost(model)
            if cost:
                nxt["cost"] = {
                    "input": cost["input"],
                    "output": cost["output"],
                    "cache_read": cost["cacheRead"],
                    "cache_write": cost["cacheWrite"],
                }
        models[key] = nxt
    if context_capped_count:
        warnings.add(f"已按最大上下文上限 {(limits or {}).get('maxContext')} 截断 {context_capped_count} 个模型的 limit.context。")
    if capped_count:
        warnings.add(f"已按最大输出上限 {(limits or {}).get('maxOutput')} 截断 {capped_count} 个模型的 limit.output。")
    provider["models"] = models
    return provider


def _detect(ctx):
    path = _choose_path(ctx)
    cli_path = ctx["which"]("mimo")
    return {
        "path": path,
        "exists": ctx["pathExists"](path),
        "installed": cli_path is not None,
        "cliPath": cli_path,
        "note": "全局配置 ~/.config/mimocode/mimocode.json(c)；MIMOCODE_HOME 决定 profile 根",
    }


def _build(ctx):
    warnings = OrderedSet()
    options = ctx.get("options") or {}
    path = _choose_path(ctx)
    existing_text = ctx["readFile"](path)
    had_comments = False
    if existing_text and existing_text.strip():
        parsed = parse_jsonc(existing_text, label=path)
        doc = parsed["value"]
        had_comments = parsed["hadComments"]
        if not isinstance(doc, dict):
            raise ValueError("MiMo Code 配置文件根节点必须是 JSON 对象")
        if had_comments:
            warnings.add("原文件中的注释会在写入后丢失；其余未知配置会保留。")
    else:
        doc = {}
    doc["$schema"] = doc.get("$schema") or "https://mimo.xiaomi.com/mimocode/config.json"
    if not isinstance(doc.get("provider"), dict):
        doc["provider"] = {}
    selected_ids = {entry["providerId"] for entry in ctx["entries"]}
    for provider_id in list(js_keys(doc["provider"])):
        if provider_id not in selected_ids:
            del doc["provider"][provider_id]
    for provider in js_values(doc["provider"]):
        if isinstance(provider, dict):
            provider["models"] = {}

    managed_headers = ctx.get("managedHeaders") or {}
    for entry in ctx["entries"]:
        entry["existingProvider"] = doc["provider"].get(entry["providerId"]) or {}
        doc["provider"][entry["providerId"]] = _build_provider(
            entry,
            options,
            ctx.get("includeCosts"),
            ctx.get("limits"),
            warnings,
            managed_headers.get(entry["providerId"]),
        )

    ordered = {"$schema": doc["$schema"]}
    for key in js_keys(doc):
        if key != "$schema":
            ordered[key] = doc[key]
    content = js_json_dumps(ordered, indent=2) + "\n"
    warning_list = warnings.list()
    return {
        "files": [
            {
                "path": path,
                "format": "jsonc",
                "content": content,
                "existing": existing_text,
                "warnings": list(warning_list),
                "notes": [
                    "只更新 provider 与 models，只保留本次选中的提供商和模型，不修改 MiMo Code 的默认模型等框架设置。",
                    "重新打开 MiMo Code 后生效；模型选择在 MiMo Code 的 /models 中完成。",
                ],
            }
        ],
        "warnings": list(warning_list),
    }


mimo_adapter = {
    **target_metadata("mimo"),
    "detect": _detect,
    "build": _build,
}
