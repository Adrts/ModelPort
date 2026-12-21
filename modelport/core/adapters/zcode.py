"""ZCode adapter: writes ~/.zcode/v2/provider_config.json providerRules."""
from __future__ import annotations

from typing import Any

from ..targets import target_metadata
from ..util import OrderedSet, js_json_dumps, js_str, js_trim, js_truthy, parse_jsonc
from .shared import (
    ZCODE_RESERVED_PROVIDER_ID,
    merge_headers,
    resolve_model_limits,
    target_base_url,
)

_API_TYPE_BY_PROTOCOL = {
    "openai-chat": "openai-chat-completions",
    "openai-responses": "openai-responses",
    "anthropic": "anthropic-messages",
}

_REASONING_MAP_BY_PROTOCOL = {
    "openai-chat": '{"reasoning_effort": reasoningLevel}',
    "openai-responses": '{"reasoning": {"effort": reasoningLevel}}',
    "anthropic": '{"output_config": {"effort": reasoningLevel}}',
}


def _as_object(value):
    return value if isinstance(value, dict) else {}


def _is_managed_rule(rule):
    value = _as_object(rule)
    provider_id = value.get("providerId") if isinstance(value.get("providerId"), str) else ""
    if not provider_id or ZCODE_RESERVED_PROVIDER_ID.search(provider_id):
        return False
    if isinstance(value.get("templateId"), str):
        return False
    group = _as_object(value.get("config")).get("group")
    return not js_truthy(group) or group == "standard-personal"


def _choose_path(ctx):
    options = ctx.get("options") or {}
    if options.get("configPath"):
        return options["configPath"]
    return ctx["configPaths"]["zcode"]["config"]


def _model_ids(entry):
    seen = set()
    ids = []
    for model in entry["models"]:
        model_id = js_trim(js_str(model.get("id") if js_truthy(model.get("id")) else ""))
        if not model_id or model_id in seen:
            continue
        seen.add(model_id)
        ids.append(model_id)
    return ids


def _input_format_of(model):
    fmt: dict[str, Any] = {}
    if isinstance(model.get("vision"), bool):
        fmt["supportsImage"] = model["vision"]
    else:
        raw_modalities = model.get("modalities")
        modalities = raw_modalities if isinstance(raw_modalities, dict) else {}
        raw_inputs = modalities.get("input")
        inputs = [str(value).lower() for value in raw_inputs] if isinstance(raw_inputs, list) else []
        if inputs:
            fmt["supportsImage"] = "image" in inputs
    return fmt


def _reasoning_levels_of(model):
    values = model.get("reasoningEfforts") if isinstance(model.get("reasoningEfforts"), list) else []
    levels = []
    for value in values:
        if isinstance(value, str) and js_trim(value) and value != "default" and value not in levels:
            levels.append(value)
    return levels


def _build_model_rule(entry, model, limits, existing_rule):
    applied = resolve_model_limits(model, limits)
    existing_rule_obj = existing_rule if isinstance(existing_rule, dict) else {}
    existing_config = _as_object(existing_rule_obj.get("config"))
    config: dict[str, Any] = dict(existing_config)

    properties: dict[str, Any] = dict(_as_object(existing_config.get("properties")))
    properties.pop("supportsMidConversationSystem", None)
    properties.pop("supportsJsonSchemaOutput", None)
    properties.pop("supportsNativeWebSearch", None)
    if applied["contextWindow"] is not None:
        properties["contextWindow"] = applied["contextWindow"]
    input_format = _input_format_of(model)
    existing_input_format = dict(_as_object(properties.get("inputFormat")))
    existing_input_format.pop("supportsVideo", None)
    existing_input_format.pop("supportsPdf", None)
    merged_input_format = dict(existing_input_format)
    merged_input_format.update(input_format)
    if merged_input_format:
        properties["inputFormat"] = merged_input_format
    else:
        properties.pop("inputFormat", None)
    if properties:
        config["properties"] = properties
    else:
        config.pop("properties", None)

    option_specs: dict[str, Any] = dict(_as_object(existing_config.get("optionSpecs")))
    if applied["maxOutput"] is not None:
        max_output_tokens = dict(_as_object(option_specs.get("maxOutputTokens")))
        max_output_tokens["max"] = applied["maxOutput"]
        option_specs["maxOutputTokens"] = max_output_tokens
    else:
        option_specs.pop("maxOutputTokens", None)
    levels = _reasoning_levels_of(model)
    if levels:
        existing_level = _as_object(option_specs.get("reasoningLevel"))
        existing_map = existing_level.get("map")
        option_specs["reasoningLevel"] = {
            "values": levels,
            "map": existing_map
            if isinstance(existing_map, str) and existing_map.strip()
            else _REASONING_MAP_BY_PROTOCOL.get(entry["connection"]["protocol"], _REASONING_MAP_BY_PROTOCOL["openai-chat"]),
        }
    elif model.get("reasoning") is False:
        option_specs.pop("reasoningLevel", None)
    if option_specs:
        config["optionSpecs"] = option_specs
    else:
        config.pop("optionSpecs", None)

    if not config:
        return {"rule": None, "remove": js_truthy(existing_rule), "capped": False, "contextCapped": False}
    return {
        "rule": {
            "modelId": js_str(model.get("id")),
            "config": config,
            "providerId": entry["providerId"],
        },
        "remove": False,
        "capped": applied["capped"],
        "contextCapped": applied["contextCapped"],
    }


def _build_rule(entry, options, warnings, existing_rule, managed_headers=None):
    api_key = None if options.get("keyMode") == "none" or not entry.get("apiKey") else entry["apiKey"]
    if not api_key:
        warnings.add(
            "未写入 apiKey：ZCode 的自定义提供商需要密钥才能调用，请在 ZCode 的模型设置里补填，或保存该提供商的密钥后重新应用。"
        )
    else:
        warnings.add("API Key 会以明文写入 ZCode 的 provider_config.json，请勿把该文件提交到公开仓库或分享给他人。")

    existing_rule_obj = existing_rule if isinstance(existing_rule, dict) else {}
    existing_config = _as_object(existing_rule_obj.get("config"))
    config: dict[str, Any] = {"group": "standard-personal"}
    if js_truthy(existing_config.get("logo")):
        config["logo"] = existing_config["logo"]
    if isinstance(existing_config.get("visibility"), str):
        config["visibility"] = existing_config["visibility"]
    config["access"] = {"type": "api-key"}
    if api_key:
        config["access"]["apiKey"] = api_key

    existing_api = _as_object(existing_config.get("api"))
    api: dict[str, Any] = {
        "type": _API_TYPE_BY_PROTOCOL.get(entry["connection"]["protocol"], "openai-chat-completions"),
        "baseUrl": target_base_url(entry["connection"]["protocol"], entry["connection"]["baseUrl"]),
    }
    headers = merge_headers(
        existing_api.get("headers"),
        entry["connection"].get("headers"),
        managed_headers,
    )
    if headers:
        api["headers"] = headers
    config["api"] = api

    ids = _model_ids(entry)
    config["personalModelIds"] = ids
    config["modelOrder"] = list(ids)

    if existing_rule_obj.get("enabled") is False:
        warnings.add(
            f"提供商 {entry['providerId']} 在 ZCode 配置里是停用状态（enabled: false），已原样保留；若写入后用不了，请在 ZCode 的模型设置里启用它。"
        )
    if existing_config.get("visibility") == "hidden":
        warnings.add(
            f"提供商 {entry['providerId']} 在 ZCode 配置里是隐藏状态（visibility: hidden），已原样保留；若模型选择器里看不到，请在 ZCode 的模型设置里取消隐藏。"
        )

    label = js_trim(js_str(entry["connection"].get("label") if js_truthy(entry["connection"].get("label")) else ""))
    rule: dict[str, Any] = {"providerId": entry["providerId"]}
    if label:
        rule["providerName"] = label
    if isinstance(existing_rule_obj.get("enabled"), bool):
        rule["enabled"] = existing_rule_obj["enabled"]
    rule["config"] = config
    return rule


def _detect(ctx):
    path = _choose_path(ctx)
    cli_path = ctx["which"]("zcode")
    credentials = ctx["configPaths"]["zcode"]["credentials"]
    return {
        "path": path,
        "exists": ctx["pathExists"](path),
        "installed": cli_path is not None or ctx["pathExists"](credentials),
        "cliPath": cli_path,
        "note": "个人配置 ~/.zcode/v2/provider_config.json（可用 ZCODE_PERSONAL_PROVIDER_CONFIG_FILE 覆盖）",
    }


def _build(ctx):
    warnings = OrderedSet()
    options = ctx.get("options") or {}
    path = _choose_path(ctx)
    existing_text = ctx["readFile"](path)
    source = {}
    if existing_text and existing_text.strip():
        doc = parse_jsonc(existing_text, label=path)["value"]
        if not isinstance(doc, dict):
            raise ValueError("ZCode 配置文件根节点必须是 JSON 对象")
        schema_version = doc.get("schemaVersion")
        if isinstance(schema_version, bool) or schema_version != 1:
            version_text = "缺失" if schema_version is None else js_str(schema_version)
            raise ValueError(
                f"ZCode 配置的 schemaVersion 为 {version_text}，ModelPort 目前只支持 1，已拒绝写入以免写坏配置。"
            )
        source = _as_object(doc.get("config"))

    raw_provider_rules = _as_object(source.get("providerConfigRules")).get("providerRules")
    existing_rules = raw_provider_rules if isinstance(raw_provider_rules, list) else []
    selected_ids = {entry["providerId"] for entry in ctx["entries"]}
    managed_ids = {_as_object(rule).get("providerId") for rule in existing_rules if _is_managed_rule(rule)}
    non_managed_ids = {_as_object(rule).get("providerId") for rule in existing_rules if not _is_managed_rule(rule)}
    rules = [
        rule
        for rule in existing_rules
        if not _is_managed_rule(rule) or _as_object(rule).get("providerId") in selected_ids
    ]
    raw_order = source.get("providerOrder")
    order = [
        provider_id
        for provider_id in (raw_order if isinstance(raw_order, list) else [])
        if provider_id not in managed_ids or provider_id in selected_ids
    ]

    selected_model_keys = set()
    for entry in ctx["entries"]:
        for model_id in _model_ids(entry):
            selected_model_keys.add(f"{entry['providerId']}\x00{model_id}")

    def keep_model_rule(rule):
        value = _as_object(rule)
        provider_id = value.get("providerId") if isinstance(value.get("providerId"), str) else ""
        model_id = value.get("modelId") if isinstance(value.get("modelId"), str) else ""
        if not provider_id or not model_id:
            return True
        if provider_id in non_managed_ids or ZCODE_RESERVED_PROVIDER_ID.search(provider_id):
            return True
        return f"{provider_id}\x00{model_id}" in selected_model_keys

    model_rules = _as_object(source.get("modelConfigRules"))
    raw_provider_model_rules = model_rules.get("providerModelRules")
    provider_model_rules = [
        rule for rule in (raw_provider_model_rules if isinstance(raw_provider_model_rules, list) else []) if keep_model_rule(rule)
    ]
    raw_manual_model_rules = model_rules.get("manualProviderModelRules")
    manual_model_rules = [
        rule for rule in (raw_manual_model_rules if isinstance(raw_manual_model_rules, list) else []) if keep_model_rule(rule)
    ]
    manual_model_keys = set()
    for manual_rule in manual_model_rules:
        item = _as_object(manual_rule)
        if isinstance(item.get("providerId"), str) and isinstance(item.get("modelId"), str):
            manual_model_keys.add(f"{item['providerId']}\x00{item['modelId']}")
    capped_count = 0
    context_capped_count = 0
    managed_headers = ctx.get("managedHeaders") or {}

    for entry in ctx["entries"]:
        if ZCODE_RESERVED_PROVIDER_ID.search(entry["providerId"]):
            warnings.add(
                f"已跳过 {entry['providerId']}：ZCode 把 builtin:/account: 前缀留给内置提供商与登录账号，请在 ModelPort 里换一个提供商标识。"
            )
            continue
        index = next(
            (i for i, rule in enumerate(rules) if _as_object(rule).get("providerId") == entry["providerId"]),
            -1,
        )
        rule = _build_rule(
            entry,
            options,
            warnings,
            rules[index] if index >= 0 else None,
            managed_headers.get(entry["providerId"]),
        )
        if index >= 0:
            rules[index] = rule
        else:
            rules.append(rule)
        if entry["providerId"] not in order:
            order.append(entry["providerId"])

        for model in entry["models"]:
            model_id = js_trim(js_str(model.get("id") if js_truthy(model.get("id")) else ""))
            if not model_id:
                continue
            key = f"{entry['providerId']}\x00{model_id}"
            rule_index = next(
                (
                    i
                    for i, item in enumerate(provider_model_rules)
                    if _as_object(item).get("providerId") == entry["providerId"]
                    and _as_object(item).get("modelId") == model_id
                ),
                -1,
            )
            if key in manual_model_keys:
                if rule_index >= 0:
                    provider_model_rules.pop(rule_index)
                warnings.add(
                    f"模型 {entry['providerId']}/{model_id} 在 ZCode 里是手动配置（manualProviderModelRules），已保留手动值，未写入上下文与输出上限。"
                )
                continue
            built = _build_model_rule(
                entry,
                model,
                ctx.get("limits"),
                provider_model_rules[rule_index] if rule_index >= 0 else None,
            )
            if built["capped"]:
                capped_count += 1
            if built["contextCapped"]:
                context_capped_count += 1
            if built["remove"]:
                if rule_index >= 0:
                    provider_model_rules.pop(rule_index)
                continue
            if not built["rule"]:
                continue
            if rule_index >= 0:
                provider_model_rules[rule_index] = built["rule"]
            else:
                provider_model_rules.append(built["rule"])

    if context_capped_count:
        warnings.add(f"已按最大上下文上限 {(ctx.get('limits') or {}).get('maxContext')} 截断 {context_capped_count} 个模型的 contextWindow。")
    if capped_count:
        warnings.add(f"已按最大输出上限 {(ctx.get('limits') or {}).get('maxOutput')} 截断 {capped_count} 个模型的 maxOutputTokens.max。")

    config_out = {
        "providerOrder": order,
        "providerConfigRules": {"providerRules": rules},
        "modelConfigRules": {
            "providerModelRules": provider_model_rules,
            "manualProviderModelRules": manual_model_rules,
        },
    }
    if "defaultModelSelection" in source:
        config_out["defaultModelSelection"] = source["defaultModelSelection"]
    next_doc: dict[str, Any] = {"schemaVersion": 1, "config": config_out}
    warning_list = warnings.list()
    return {
        "files": [
            {
                "path": path,
                "format": "json",
                "content": js_json_dumps(next_doc, indent=2) + "\n",
                "existing": existing_text,
                "warnings": list(warning_list),
                "notes": [
                    "用本次选中的提供商和模型替换自定义 providerRules / providerModelRules；官方 builtin/account、bigmodel 等条目和默认模型选择保持不变。",
                    "ZCode 每秒检查一次这个文件，应用后自动生效，不需要重启；在模型选择器里选择对应模型即可。",
                ],
            }
        ],
        "warnings": list(warning_list),
    }


zcode_adapter = {
    **target_metadata("zcode"),
    "detect": _detect,
    "build": _build,
}
