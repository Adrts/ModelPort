"""Pi adapter: writes ~/.pi/agent/models.json providers."""
from __future__ import annotations

from typing import Any

from ..targets import target_metadata
from ..util import OrderedSet, js_json_dumps, js_keys, js_values, parse_jsonc
from .shared import PROTOCOLS, formatted_cost, merge_headers, resolve_model_limits, target_base_url


def _choose_paths(ctx):
    base = ctx["configPaths"]["pi"]
    options = ctx.get("options") or {}
    return {"models": options.get("configPath") or base["models"]}


def _build_model(model, include_costs, limits):
    applied = resolve_model_limits(model, limits)
    entry = {"id": model["id"], "name": model.get("displayName")}
    if isinstance(model.get("reasoning"), bool):
        entry["reasoning"] = model["reasoning"]
    if isinstance(model.get("vision"), bool):
        entry["input"] = ["text", "image"] if model["vision"] else ["text"]
    if applied["contextWindow"] is not None:
        entry["contextWindow"] = applied["contextWindow"]
    if applied["maxOutput"] is not None:
        entry["maxTokens"] = applied["maxOutput"]
    if include_costs and model.get("cost"):
        cost = formatted_cost(model)
        if cost:
            entry["cost"] = cost
    return {"entry": entry, "capped": applied["capped"], "contextCapped": applied["contextCapped"]}


def _detect(ctx):
    paths = _choose_paths(ctx)
    cli_path = ctx["which"]("pi")
    return {
        "path": paths["models"],
        "exists": ctx["pathExists"](paths["models"]),
        "installed": cli_path is not None,
        "cliPath": cli_path,
        "note": "配置目录 ~/.pi/agent（可用 PI_CODING_AGENT_DIR 覆盖）",
    }


def _build(ctx):
    warnings = OrderedSet()
    options = ctx.get("options") or {}
    capped_count = 0
    context_capped_count = 0
    paths = _choose_paths(ctx)
    existing_text = ctx["readFile"](paths["models"])
    models_doc: dict[str, Any] = {"$schema": "https://pi.dev/schemas/models.schema.json"}
    if existing_text and existing_text.strip():
        models_doc = parse_jsonc(existing_text, label=paths["models"])["value"]
        if not isinstance(models_doc, dict):
            raise ValueError("Pi models.json 根节点必须是 JSON 对象")
    models_doc["$schema"] = models_doc.get("$schema") or "https://pi.dev/schemas/models.schema.json"
    if not isinstance(models_doc.get("providers"), dict):
        models_doc["providers"] = {}
    selected_ids = {entry["providerId"] for entry in ctx["entries"]}
    for provider_id in list(js_keys(models_doc["providers"])):
        if provider_id not in selected_ids:
            del models_doc["providers"][provider_id]
    for provider in js_values(models_doc["providers"]):
        if isinstance(provider, dict):
            provider["models"] = []

    managed_headers = ctx.get("managedHeaders") or {}
    for entry in ctx["entries"]:
        existing = models_doc["providers"].get(entry["providerId"]) or {}
        provider = dict(existing)
        provider["name"] = entry["connection"]["label"]
        provider["baseUrl"] = target_base_url(entry["connection"]["protocol"], entry["connection"]["baseUrl"])
        provider["api"] = PROTOCOLS[entry["connection"]["protocol"]]["piApi"]
        key_mode = options.get("keyMode")
        if key_mode == "env":
            provider["apiKey"] = "$" + entry["envVar"]
            warnings.add(
                f"环境变量 {entry['envVar']} 必须在启动 Pi 前设置；models.json 中的 ${entry['envVar']} 会在请求时读取。"
            )
        elif key_mode == "none" or not entry.get("apiKey"):
            provider.pop("apiKey", None)
        else:
            provider["apiKey"] = entry["apiKey"]
            warnings.add("API Key 会以明文写入 Pi 的 models.json，请勿提交到公开仓库。")
        headers = merge_headers(
            existing.get("headers"),
            entry["connection"].get("headers"),
            managed_headers.get(entry["providerId"]),
        )
        if headers:
            provider["headers"] = headers
        else:
            provider.pop("headers", None)
        built_models = []
        for model in entry["models"]:
            built = _build_model(model, ctx.get("includeCosts"), ctx.get("limits"))
            if built["capped"]:
                capped_count += 1
            if built["contextCapped"]:
                context_capped_count += 1
            built_models.append(built["entry"])
        provider["models"] = built_models
        models_doc["providers"][entry["providerId"]] = provider

    if options.get("keyMode") == "literal" and any(entry.get("apiKey") for entry in ctx["entries"]):
        warnings.add("如果 Pi 的 auth.json 中保存了同一提供商的凭据，auth.json 会优先于 models.json 中的 apiKey。")
    if context_capped_count:
        warnings.add(f"已按最大上下文上限 {(ctx.get('limits') or {}).get('maxContext')} 截断 {context_capped_count} 个模型的 contextWindow。")
    if capped_count:
        warnings.add(f"已按最大输出上限 {(ctx.get('limits') or {}).get('maxOutput')} 截断 {capped_count} 个模型的 maxTokens。")

    warning_list = warnings.list()
    return {
        "files": [
            {
                "path": paths["models"],
                "format": "json",
                "content": js_json_dumps(models_doc, indent=2) + "\n",
                "existing": existing_text,
                "warnings": list(warning_list),
                "notes": [
                    "只更新 models.json；providers 与 models 只保留本次选中的提供商和模型，不修改 Pi 的 settings.json 等框架设置。",
                    "在 Pi 中执行 /reload，或重启 Pi 以加载新模型。",
                ],
            }
        ],
        "warnings": list(warning_list),
    }


pi_adapter = {
    **target_metadata("pi"),
    "detect": _detect,
    "build": _build,
}
