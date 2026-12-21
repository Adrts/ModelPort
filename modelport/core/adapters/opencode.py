"""OpenCode adapter: writes ~/.config/opencode/opencode.json(c) providers."""
from __future__ import annotations

from typing import Any

from ..targets import target_metadata
from ..util import OrderedSet, js_json_dumps, js_keys, js_values, parse_jsonc
from .shared import (
    PROTOCOLS,
    formatted_cost,
    merge_headers,
    opencode_capabilities,
    opencode_model_key,
    resolve_model_limits,
    target_base_url,
)


def _choose_path(ctx):
    options = ctx.get("options") or {}
    if options.get("configPath"):
        return options["configPath"]
    candidates = ctx["configPaths"]["opencode"]
    if ctx["pathExists"](candidates["json"]):
        return candidates["json"]
    if ctx["pathExists"](candidates["jsonc"]):
        return candidates["jsonc"]
    return candidates["json"]


def _build_provider(entry, options, include_costs, limits, warnings, managed_headers=None):
    protocol = PROTOCOLS[entry["connection"]["protocol"]]
    existing = entry.get("existingProvider") or {}
    settings = dict(existing.get("settings") or {})
    settings["baseURL"] = target_base_url(entry["connection"]["protocol"], entry["connection"]["baseUrl"])
    key_mode = options.get("keyMode")
    if key_mode == "env":
        settings["apiKey"] = "{env:" + entry["envVar"] + "}"
        warnings.add(f"环境变量 {entry['envVar']} 必须在启动 OpenCode 前设置，否则该提供商会不可用。")
    elif key_mode == "none" or not entry.get("apiKey"):
        settings.pop("apiKey", None)
    else:
        settings["apiKey"] = entry["apiKey"]
        warnings.add("API Key 会以明文写入 opencode.json，请勿把该文件提交到公开仓库。")
    provider = dict(existing)
    provider["name"] = entry["connection"]["label"]
    provider["package"] = protocol["opencodePackage"]
    provider["settings"] = settings
    headers = merge_headers(existing.get("headers"), entry["connection"].get("headers"), managed_headers)
    if headers:
        provider["headers"] = headers
    else:
        provider.pop("headers", None)
    if key_mode == "env":
        env = []
        existing_env = existing.get("env")
        if isinstance(existing_env, list):
            for item in existing_env:
                if item not in env:
                    env.append(item)
        if entry["envVar"] not in env:
            env.append(entry["envVar"])
        provider["env"] = env
    models = {}
    capped_count = 0
    context_capped_count = 0
    for model in entry["models"]:
        key = opencode_model_key(model["id"])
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
        nxt = {
            "modelID": model["id"],
            "name": model.get("displayName"),
            "limit": limit,
            "capabilities": opencode_capabilities(model),
        }
        if model.get("cost") and include_costs:
            cost = formatted_cost(model)
            if cost:
                nxt["cost"] = {"input": cost["input"], "output": cost["output"]}
                if cost["cacheRead"] or cost["cacheWrite"]:
                    nxt["cost"]["cache"] = {"read": cost["cacheRead"], "write": cost["cacheWrite"]}
        models[key] = nxt
    if context_capped_count:
        warnings.add(f"已按最大上下文上限 {(limits or {}).get('maxContext')} 截断 {context_capped_count} 个模型的 limit.context。")
    if capped_count:
        warnings.add(f"已按最大输出上限 {(limits or {}).get('maxOutput')} 截断 {capped_count} 个模型的 limit.output。")
    provider["models"] = models
    return provider


def _detect(ctx):
    path = _choose_path(ctx)
    cli_path = ctx["which"]("opencode")
    return {
        "path": path,
        "exists": ctx["pathExists"](path),
        "installed": cli_path is not None,
        "cliPath": cli_path,
        "note": "全局配置 ~/.config/opencode/opencode.json(c)",
    }


def _build(ctx):
    warnings = OrderedSet()
    options = ctx.get("options") or {}
    path = _choose_path(ctx)
    existing_text = ctx["readFile"](path)
    had_comments = False
    doc: dict[str, Any]
    if existing_text and existing_text.strip():
        parsed = parse_jsonc(existing_text, label=path)
        doc = parsed["value"]
        had_comments = parsed["hadComments"]
        if not isinstance(doc, dict):
            raise ValueError("OpenCode 配置文件根节点必须是 JSON 对象")
        if had_comments:
            warnings.add("原文件中的注释会在写入后丢失；其余未知配置会保留。")
    else:
        doc = {"$schema": "https://opencode.ai/config.json"}
    doc["$schema"] = doc.get("$schema") or "https://opencode.ai/config.json"
    if not isinstance(doc.get("providers"), dict):
        doc["providers"] = {}
    selected_ids = {entry["providerId"] for entry in ctx["entries"]}
    for provider_id in list(js_keys(doc["providers"])):
        if provider_id not in selected_ids:
            del doc["providers"][provider_id]
    for provider in js_values(doc["providers"]):
        if isinstance(provider, dict):
            provider["models"] = {}

    managed_headers = ctx.get("managedHeaders") or {}
    for entry in ctx["entries"]:
        entry["existingProvider"] = doc["providers"].get(entry["providerId"]) or {}
        doc["providers"][entry["providerId"]] = _build_provider(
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
                "notes": ["providers 与 models 只保留本次选中的提供商和模型，不修改 OpenCode 的默认模型等框架设置。"],
            }
        ],
        "warnings": list(warning_list),
    }


opencode_adapter = {
    **target_metadata("opencode"),
    "detect": _detect,
    "build": _build,
}
