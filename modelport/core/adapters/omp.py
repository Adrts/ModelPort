"""Oh My Pi (OMP) adapter: writes ~/.omp/agent/models.yml providers."""
from __future__ import annotations

import os

from ..targets import target_metadata
from ..util import OrderedSet, js_truthy, js_trim
from ..yaml import parse_yaml, stringify_yaml
from .shared import PROTOCOLS, formatted_cost, merge_headers, resolve_model_limits, target_base_url


def _agent_dir(ctx):
    configured = (ctx.get("configPaths") or {}).get("omp")
    if configured and configured.get("dir"):
        return configured["dir"]
    return os.path.join(ctx.get("home") or ".", ".omp", "agent")


def _config_file_path(ctx):
    options = ctx.get("options") or {}
    if options.get("configPath"):
        return options["configPath"]
    directory = _agent_dir(ctx)
    omp_paths = (ctx.get("configPaths") or {}).get("omp") or {}
    yml = omp_paths.get("models") or os.path.join(directory, "models.yml")
    yaml_path = omp_paths.get("modelsYaml") or os.path.join(directory, "models.yaml")
    if not ctx["pathExists"](yml) and ctx["pathExists"](yaml_path):
        return yaml_path
    return yml


def _provider_key(entry):
    label = entry["connection"].get("label")
    label = js_trim(label) if isinstance(label, str) else ""
    return label or entry["providerId"]


def _resolve_provider_keys(entries, warnings):
    used = set()
    keys = []
    for entry in entries:
        base = _provider_key(entry)
        key = base
        n = 2
        while key.lower() in used:
            key = f"{base}-{n}"
            n += 1
        if key != base:
            warnings.add(f"提供商显示名称「{base}」重复，Oh My Pi 配置中改写作「{key}」（保留大小写）。")
        used.add(key.lower())
        keys.append(key)
    return keys


def _build_model(model, include_costs, limits):
    applied = resolve_model_limits(model, limits)
    entry = {"id": model["id"]}
    display_name = model.get("displayName")
    if isinstance(display_name, str) and display_name.strip():
        entry["name"] = display_name
    if isinstance(model.get("reasoning"), bool):
        entry["reasoning"] = model["reasoning"]
    if isinstance(model.get("vision"), bool):
        entry["input"] = ["text", "image"] if model["vision"] else ["text"]
    if isinstance(model.get("tools"), bool):
        entry["supportsTools"] = model["tools"]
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
    file_path = _config_file_path(ctx)
    cli_path = ctx["which"]("omp")
    return {
        "path": file_path,
        "exists": ctx["pathExists"](file_path),
        "installed": cli_path is not None,
        "cliPath": cli_path,
        "note": "配置目录 ~/.omp/agent（可用 PI_CONFIG_DIR / PI_CODING_AGENT_DIR / OMP_PROFILE 覆盖；暂不跟随 XDG 重定向）",
    }


def _build(ctx):
    warnings = OrderedSet()
    options = ctx.get("options") or {}
    capped_count = 0
    context_capped_count = 0
    file_path = _config_file_path(ctx)
    existing_text = ctx["readFile"](file_path) or ""
    doc = {}
    if existing_text.strip():
        parsed = parse_yaml(existing_text, label=file_path)
        if parsed["hadComments"]:
            warnings.add("重写 Oh My Pi 的 models.yml 会丢失原有 YAML 注释；其他设置与未知字段会保留。")
        doc = parsed["value"] if parsed["value"] is not None else {}
        if not isinstance(doc, dict):
            raise ValueError(f"{file_path} 的根节点必须是键值映射")
    if not isinstance(doc.get("providers"), dict):
        doc["providers"] = {}
    keys = _resolve_provider_keys(ctx["entries"], warnings)
    selected_keys = set(keys)
    for provider_key in list(doc["providers"].keys()):
        if provider_key not in selected_keys:
            del doc["providers"][provider_key]

    managed_headers = ctx.get("managedHeaders") or {}
    for entry, key in zip(ctx["entries"], keys):
        existing_raw = doc["providers"].get(key)
        existing = existing_raw if isinstance(existing_raw, dict) else {}
        provider = dict(existing)
        provider["baseUrl"] = target_base_url(entry["connection"]["protocol"], entry["connection"]["baseUrl"])
        provider["api"] = PROTOCOLS[entry["connection"]["protocol"]]["piApi"]

        key_mode = options.get("keyMode") or "literal"
        if key_mode == "env":
            provider["apiKey"] = entry["envVar"]
            warnings.add(
                f"环境变量 {entry['envVar']} 必须在启动 OMP 前设置且保持非空；models.yml 的 apiKey 会先按环境变量名解析，未设置或为空时会把变量名本身当作字面密钥。"
            )
        elif key_mode == "literal" and entry.get("apiKey"):
            provider["apiKey"] = entry["apiKey"]
            warnings.add(
                "API Key 会以明文写入 OMP 的 models.yml，请勿提交到公开仓库；OMP 会先尝试把该值当作环境变量名，若存在同名环境变量则使用其值。"
            )
        else:
            provider.pop("apiKey", None)
            if not js_truthy(provider.get("auth")) or provider.get("auth") == "apiKey":
                provider["auth"] = "none"
            if key_mode == "none" and entry.get("apiKey"):
                warnings.add(
                    "未写入 API Key；已确保该提供商可在缺少 apiKey 时加载（auth: none），OMP 仍会使用已保存的登录/环境凭据（如有）。"
                )
        if provider.get("apiKey"):
            if entry["connection"]["protocol"] == "anthropic" and (
                not js_truthy(provider.get("auth")) or provider.get("auth") == "none"
            ):
                provider["auth"] = "apiKey"
            elif provider.get("auth") == "none":
                provider.pop("auth", None)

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
        doc["providers"][key] = provider

    if context_capped_count:
        warnings.add(f"已按最大上下文上限 {(ctx.get('limits') or {}).get('maxContext')} 截断 {context_capped_count} 个模型的 contextWindow。")
    if capped_count:
        warnings.add(f"已按最大输出上限 {(ctx.get('limits') or {}).get('maxOutput')} 截断 {capped_count} 个模型的 maxTokens。")

    warning_list = warnings.list()
    return {
        "files": [
            {
                "path": file_path,
                "format": "yaml",
                "content": stringify_yaml(doc),
                "existing": existing_text,
                "warnings": list(warning_list),
                "notes": [
                    "只更新该 models.yml（或 models.yaml）的 providers；未选中的提供商和模型会被移除，其他顶层设置与未知字段保留，不改 config.yml 或默认模型。",
                    "重启 OMP 以加载新模型。",
                ],
            }
        ],
        "warnings": list(warning_list),
    }


omp_adapter = {
    **target_metadata("omp"),
    "detect": _detect,
    "build": _build,
}
