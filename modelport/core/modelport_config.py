"""Internal configuration v2: normalization, state conversion and persistence."""
from __future__ import annotations

import os
import re
from typing import Any

from .enrich import apply_overrides, validate_overrides
from .heuristics import pretty_model_name
from .targets import PROTOCOL_VALUES, default_agent_options
from .util import (
    UserError,
    clamp_int,
    dedupe_slug,
    is_finite_number,
    js_json_dumps,
    js_number,
    js_round,
    js_str,
    js_trim,
    js_truthy,
    normalize_base_url,
    now_iso,
    parse_jsonc,
    read_text,
    slugify,
    write_file_atomic,
)

CONFIG_VERSION = 2
CONFIG_FILENAME = "modelport.json"
SCHEMA_FILENAME = "modelport.schema.json"
CONFIG_SCHEMA_REF = f"./{SCHEMA_FILENAME}"

DEFAULT_LIMITS = {
    "maxOutput": 0,
    "maxContext": 0,
    "contextMode": "input",
    "contextIncludesOutput": True,
}

_MAX_LIMIT_TOKENS = 20_000_000
_HEADER_NAME = re.compile(r"[A-Za-z0-9!#$%&'*+.^_`|~-]+")


def validate_headers(input_value, label=""):
    """Validate custom HTTP headers; shared by the API and internal-config paths."""
    if input_value is None:
        return {}
    if not isinstance(input_value, dict):
        raise UserError(f"{label}自定义请求头必须是对象。")
    out = {}
    for key, value in input_value.items():
        if not isinstance(key, str) or not _HEADER_NAME.fullmatch(key):
            raise UserError(f"{label}非法请求头名称：{key}")
        if not isinstance(value, str) or len(value) > 1000:
            raise UserError(f"{label}请求头 {key} 的值必须是字符串。")
        if re.search(r"[\r\n\x00]", value):
            raise UserError(f"{label}请求头 {key} 的值不能包含换行或空字符。")
        out[key] = value
    return out


def normalize_limits(input_value=None, warnings=None):
    warnings = warnings if warnings is not None else []
    limits = dict(DEFAULT_LIMITS)
    if input_value is None:
        return limits
    if not isinstance(input_value, dict):
        warnings.append("limits 必须是对象，已使用默认值。")
        return limits
    cap = js_number(input_value.get("maxOutput"))
    if is_finite_number(cap) and cap >= 0:
        limits["maxOutput"] = min(js_round(cap), _MAX_LIMIT_TOKENS)
    context_cap = js_number(input_value.get("maxContext"))
    if is_finite_number(context_cap) and context_cap >= 0:
        limits["maxContext"] = min(js_round(context_cap), _MAX_LIMIT_TOKENS)
    if input_value.get("contextMode") in ("input", "window"):
        limits["contextMode"] = input_value["contextMode"]
    if isinstance(input_value.get("contextIncludesOutput"), bool):
        limits["contextIncludesOutput"] = input_value["contextIncludesOutput"]
    return limits


DEFAULT_AGENT_OPTIONS: dict[str, dict[str, Any]] = default_agent_options()


def _clone(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _clone(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clone(item) for item in value]
    return value


def normalize_agent_options(input_value=None, warnings=None):
    warnings = warnings if warnings is not None else []
    out: dict[str, dict[str, Any]] = _clone(DEFAULT_AGENT_OPTIONS)
    if input_value is None:
        return out
    if not isinstance(input_value, dict):
        warnings.append("agents 必须是对象，已使用默认值。")
        return out
    for target_id, raw in input_value.items():
        if target_id not in out:
            warnings.append(f"未知的导出目标 agents.{target_id}，已忽略。")
            continue
        if not isinstance(raw, dict):
            continue
        target = out[target_id]
        if isinstance(raw.get("enabled"), bool):
            target["enabled"] = raw["enabled"]
        if raw.get("keyMode") in ("literal", "env", "none"):
            target["keyMode"] = raw["keyMode"]
        if isinstance(raw.get("configPath"), str):
            target["configPath"] = raw["configPath"].strip()
    return out


def _normalize_model(raw, provider_id, warnings):
    if not isinstance(raw, dict):
        warnings.append(f"{provider_id}: 忽略了无效的模型条目。")
        return None
    raw_id = raw.get("id") if raw.get("id") is not None else raw.get("modelID")
    model_id = js_trim("" if raw_id is None else raw_id)
    if not model_id:
        warnings.append(f"{provider_id}: 模型缺少 id，已跳过。")
        return None
    raw_name = raw.get("name")
    name = js_trim("" if raw_name is None else raw_name) or pretty_model_name(model_id)
    context_window = clamp_int(raw.get("contextWindow"), min_value=1000, max_value=20_000_000, fallback=None)
    output = clamp_int(raw.get("maxOutput"), min_value=128, max_value=20_000_000, fallback=None)
    max_output = (
        min(output, max(1024, context_window // 2))
        if context_window is not None and output is not None
        else output
    )

    vision = raw["vision"] if isinstance(raw.get("vision"), bool) else None
    reasoning = raw["reasoning"] if isinstance(raw.get("reasoning"), bool) else None
    tools = raw["tools"] if isinstance(raw.get("tools"), bool) else None

    def read_list(key):
        value = raw.get(key)
        if not isinstance(value, list):
            return None
        seen = []
        for item in value:
            if isinstance(item, str) and item not in seen:
                seen.append(item)
        return seen

    input_modalities = read_list("input")
    output_modalities = read_list("output")
    efforts_raw = raw.get("reasoningEfforts")
    if isinstance(efforts_raw, list):
        reasoning_efforts = []
        for item in efforts_raw:
            if isinstance(item, str) and item not in reasoning_efforts:
                reasoning_efforts.append(item)
    else:
        reasoning_efforts = []

    model: dict[str, Any] = {"id": model_id, "name": name}
    if context_window is not None:
        model["contextWindow"] = context_window
    if max_output is not None:
        model["maxOutput"] = max_output
    if vision is not None:
        model["vision"] = vision
    if reasoning is not None:
        model["reasoning"] = reasoning
    if tools is not None:
        model["tools"] = tools
    if input_modalities is not None:
        model["input"] = input_modalities
    if output_modalities is not None:
        model["output"] = output_modalities
    if reasoning_efforts:
        model["reasoningEfforts"] = reasoning_efforts
    return model


def _normalize_provider(raw, used_ids, warnings):
    if not isinstance(raw, dict):
        warnings.append("忽略了无效的 provider 条目。")
        return None
    raw_id = raw.get("id")
    if raw_id is None:
        raw_id = raw.get("providerId")
    if raw_id is None:
        raw_id = raw.get("name")
    requested_id = js_trim("" if raw_id is None else raw_id)
    provider_id = slugify(requested_id, "provider")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,47}", provider_id):
        raise UserError(f"提供商 id 不合法：{requested_id}")
    deduped_id = dedupe_slug(provider_id, used_ids)
    if deduped_id != provider_id:
        warnings.append(f"提供商 id {provider_id} 重复，已重命名为 {deduped_id}。")
        provider_id = deduped_id
    used_ids.add(provider_id)
    raw_name = raw.get("name") if raw.get("name") is not None else raw.get("label")
    if raw_name is None:
        raw_name = provider_id
    name = js_trim(raw_name) or provider_id
    protocol = js_trim(raw.get("protocol") if raw.get("protocol") is not None else "")
    if protocol not in PROTOCOL_VALUES:
        raise UserError(f"提供商 {provider_id} 的 protocol 必须是 {' / '.join(PROTOCOL_VALUES)}。")
    if not js_truthy(raw.get("baseUrl")):
        raise UserError(f"提供商 {provider_id} 缺少 baseUrl。")
    base_url = normalize_base_url(raw["baseUrl"])
    if js_truthy(raw.get("apiKey")):
        raise UserError(f"提供商 {provider_id} 的配置里出现了明文 apiKey。请改用 apiKeyEnv，或在界面里填写密钥。")
    api_key_env = js_trim(raw.get("apiKeyEnv") if raw.get("apiKeyEnv") is not None else "")
    if api_key_env and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", api_key_env):
        raise UserError(f"提供商 {provider_id} 的 apiKeyEnv 不合法。")
    headers = validate_headers(raw.get("headers"), f"提供商 {provider_id} 的")
    models = []
    seen_models = set()
    raw_models = raw.get("models")
    for model in raw_models if isinstance(raw_models, list) else []:
        normalized = _normalize_model(model, provider_id, warnings)
        if not normalized:
            continue
        if normalized["id"] in seen_models:
            warnings.append(f"{provider_id}: 模型 {normalized['id']} 重复，保留第一次出现的条目。")
            continue
        seen_models.add(normalized["id"])
        models.append(normalized)
    base_models = []
    seen_base_models = set()
    raw_base_models = raw.get("baseModels")
    for model in raw_base_models if isinstance(raw_base_models, list) else []:
        normalized = _normalize_model(model, provider_id, warnings)
        if not normalized:
            continue
        if normalized["id"] in seen_base_models:
            continue
        seen_base_models.add(normalized["id"])
        base_models.append(normalized)
    discover_path = js_trim(raw["discoverPath"]) if isinstance(raw.get("discoverPath"), str) else ""
    if discover_path and not re.match(r"^https?://", discover_path, flags=re.IGNORECASE) and not discover_path.startswith("/"):
        raise UserError(f"提供商 {provider_id} 的 discoverPath 必须以 / 开头，或是一个完整 URL。")
    raw_overrides = validate_overrides(raw.get("overrides"))
    overrides = {}
    for model_id, patch in raw_overrides.items():
        if model_id not in seen_models:
            continue
        if patch:
            overrides[model_id] = patch
    provider: dict[str, Any] = {
        "id": provider_id,
        "name": name,
        "protocol": protocol,
        "baseUrl": base_url,
    }
    if discover_path:
        provider["discoverPath"] = discover_path
    if api_key_env:
        provider["apiKeyEnv"] = api_key_env
    if headers:
        provider["headers"] = headers
    provider["models"] = models
    if overrides:
        provider["overrides"] = overrides
    if base_models:
        provider["baseModels"] = base_models
    return provider


def _normalize_selection(input_value, providers, warnings):
    if input_value is None:
        return {}
    if not isinstance(input_value, dict):
        warnings.append('selection 必须是对象；示例：{"provider":["model"]}。')
        return {}
    by_provider = {provider["id"]: {m["id"] for m in provider["models"]} for provider in providers}
    out = {}
    for provider_id, ids in input_value.items():
        available = by_provider.get(provider_id)
        if available is None:
            warnings.append(f"selection 引用了不存在的提供商 {provider_id}，已忽略。")
            continue
        if not isinstance(ids, list):
            warnings.append(f"selection.{provider_id} 必须是数组，已忽略。")
            continue
        nxt = []
        for model_id in ids:
            if not isinstance(model_id, str) or model_id not in available:
                warnings.append(f"selection.{provider_id} 引用了不存在的模型 {js_str(model_id)}，已忽略。")
                continue
            if model_id not in nxt:
                nxt.append(model_id)
        if nxt:
            out[provider_id] = nxt
    return out


def normalize_config(input_value):
    if not isinstance(input_value, dict):
        raise UserError("内部配置必须是 JSON 对象。")
    warnings = []
    version = input_value.get("version")
    if version is not None and (not isinstance(version, (int, float)) or isinstance(version, bool) or version != CONFIG_VERSION):
        warnings.append(f"配置版本 {js_str(version)} 与当前版本 {CONFIG_VERSION} 不一致，已按当前版本处理。")
    raw_providers = input_value.get("providers")
    if not isinstance(raw_providers, list):
        raise UserError("内部配置缺少 providers 数组。")
    if input_value.get("defaultModel") is not None:
        warnings.append("已移除默认模型配置，defaultModel 会被忽略。")
    used_ids = set()
    providers = []
    for raw in raw_providers:
        provider = _normalize_provider(raw, used_ids, warnings)
        if provider:
            providers.append(provider)
    selection = _normalize_selection(input_value.get("selection"), providers, warnings)
    agents = normalize_agent_options(input_value.get("agents"), warnings)
    limits = normalize_limits(input_value.get("limits"), warnings)
    return {
        "config": {
            "$schema": CONFIG_SCHEMA_REF,
            "version": CONFIG_VERSION,
            "providers": providers,
            "limits": limits,
            "selection": selection,
            "agents": agents,
        },
        "warnings": warnings,
    }


def preferences_from_config(config):
    return {
        "selection": _clone(config.get("selection") or {}),
        "agents": normalize_agent_options(config.get("agents")),
        "limits": normalize_limits(config.get("limits")),
    }


def _config_model_from_state(model):
    modalities = model.get("modalities") if isinstance(model.get("modalities"), dict) else {}
    input_modalities = modalities.get("input") if isinstance(modalities.get("input"), list) else None
    output_modalities = modalities.get("output") if isinstance(modalities.get("output"), list) else None
    result = {
        "id": model.get("id"),
        "name": model.get("displayName") or pretty_model_name(model.get("id")),
    }
    if model.get("contextWindow") is not None:
        result["contextWindow"] = model["contextWindow"]
    if model.get("maxOutput") is not None:
        result["maxOutput"] = model["maxOutput"]
    if isinstance(model.get("vision"), bool):
        result["vision"] = model["vision"]
    if isinstance(model.get("reasoning"), bool):
        result["reasoning"] = model["reasoning"]
    if isinstance(model.get("tools"), bool):
        result["tools"] = model["tools"]
    if input_modalities is not None:
        result["input"] = input_modalities
    if output_modalities is not None:
        result["output"] = output_modalities
    efforts = model.get("reasoningEfforts")
    if isinstance(efforts, list) and efforts:
        result["reasoningEfforts"] = efforts
    return result


def config_from_state(state):
    preferences = state.get("preferences") or {}
    providers = []
    for connection in state.get("connections") or []:
        provider_id = connection.get("providerId") or connection.get("id")
        models = []
        base_models = []
        connection_overrides = connection.get("overrides") or {}
        overrides = {}
        for raw in connection.get("models") or []:
            if raw.get("type") and raw.get("type") != "chat":
                continue
            patch = connection_overrides.get(raw.get("id"))
            model = apply_overrides(raw, patch)
            models.append(_config_model_from_state(model))
            if patch:
                overrides[raw.get("id")] = patch
                base_models.append(_config_model_from_state(raw))
        provider = {
            "id": provider_id,
            "name": connection.get("label"),
            "protocol": connection.get("protocol"),
            "baseUrl": connection.get("baseUrl"),
        }
        if connection.get("discoverPath"):
            provider["discoverPath"] = connection["discoverPath"]
        if connection.get("keyEnv"):
            provider["apiKeyEnv"] = connection["keyEnv"]
        if connection.get("headers"):
            provider["headers"] = connection["headers"]
        provider["models"] = models
        if overrides:
            provider["overrides"] = overrides
        if base_models:
            provider["baseModels"] = base_models
        providers.append(provider)
    provider_ids = {provider["id"] for provider in providers}
    selection = {}
    for connection_id, ids in (preferences.get("selection") or {}).items():
        connection = next((c for c in (state.get("connections") or []) if c.get("id") == connection_id), None)
        provider_id = (connection.get("providerId") if connection else None) or connection_id
        if provider_id not in provider_ids or not isinstance(ids, list) or not ids:
            continue
        selection[provider_id] = list(ids)
    limits_input = preferences.get("limits") if preferences.get("limits") is not None else state.get("limits")
    return {
        "$schema": CONFIG_SCHEMA_REF,
        "version": CONFIG_VERSION,
        "providers": providers,
        "limits": normalize_limits(limits_input),
        "selection": selection,
        "agents": normalize_agent_options(preferences.get("agents")),
    }


def state_from_config(config):
    normalized = (
        config
        if js_truthy(config.get("$schema")) and config.get("version") == CONFIG_VERSION and not isinstance(config.get("version"), bool)
        else normalize_config(config)["config"]
    )
    now = now_iso()
    connections = []
    for provider in normalized["providers"]:
        overrides = provider.get("overrides") or {}
        base_by_id = {model["id"]: model for model in (provider.get("baseModels") or [])}
        models = []
        for effective_model in provider["models"]:
            if overrides.get(effective_model["id"]) and effective_model["id"] in base_by_id:
                model = base_by_id[effective_model["id"]]
            else:
                model = effective_model
            sources = {}
            confidence = {}

            def mark(key, has_value):
                if not has_value:
                    return
                sources[key] = "config"
                confidence[key] = "high"

            mark("contextWindow", model.get("contextWindow") is not None)
            mark("maxOutput", model.get("maxOutput") is not None)
            mark("vision", isinstance(model.get("vision"), bool))
            mark("reasoning", isinstance(model.get("reasoning"), bool))
            mark("tools", isinstance(model.get("tools"), bool))
            has_input = model.get("input") is not None
            has_output = model.get("output") is not None
            modalities = None
            if has_input or has_output:
                modalities = {}
                if has_input:
                    modalities["input"] = model["input"]
                if has_output:
                    modalities["output"] = model["output"]
            models.append(
                {
                    "id": model["id"],
                    "displayName": model.get("name") or pretty_model_name(model["id"]),
                    "displayNameSource": "config",
                    "type": "chat",
                    "canonicalId": model["id"],
                    "contextWindow": model.get("contextWindow"),
                    "maxOutput": model.get("maxOutput"),
                    "vision": model.get("vision"),
                    "reasoning": model.get("reasoning"),
                    "reasoningEfforts": model.get("reasoningEfforts") or [],
                    "tools": model.get("tools"),
                    "modalities": modalities,
                    "cost": None,
                    "createdAt": None,
                    "ownedBy": None,
                    "sources": sources,
                    "confidence": confidence,
                    "estimated": [],
                    "warnings": [],
                    "hasOverrides": False,
                }
            )
        connections.append(
            {
                "id": provider["id"],
                "providerId": provider["id"],
                "label": provider["name"],
                "protocol": provider["protocol"],
                "baseUrl": provider["baseUrl"],
                "headers": provider.get("headers") or {},
                "discoverPath": provider.get("discoverPath") or "",
                "keyEnv": provider.get("apiKeyEnv") or "",
                "source": "config",
                "createdAt": now,
                "updatedAt": now,
                "models": models,
                "overrides": overrides,
                "lastDiscovery": {
                    "at": None,
                    "endpoint": provider["baseUrl"],
                    "count": len(models),
                    "warnings": ["来自内部配置文件"],
                },
            }
        )
    return {
        "connections": connections,
        "preferences": preferences_from_config(normalized),
        "config": normalized,
    }


def config_paths(data_dir):
    return {
        "path": os.path.join(data_dir, CONFIG_FILENAME),
        "schemaPath": os.path.join(data_dir, SCHEMA_FILENAME),
    }


def read_config(data_dir):
    paths = config_paths(data_dir)
    try:
        text = read_text(paths["path"])
    except FileNotFoundError:
        return {
            "exists": False,
            "path": paths["path"],
            "schemaPath": paths["schemaPath"],
            "text": None,
            "config": None,
            "error": None,
            "warnings": [],
        }
    except OSError as error:
        return {
            "exists": True,
            "path": paths["path"],
            "schemaPath": paths["schemaPath"],
            "text": None,
            "config": None,
            "error": str(error),
            "warnings": [],
        }
    try:
        normalized = parse_config_text(text, paths["path"])
        return {
            "exists": True,
            "path": paths["path"],
            "schemaPath": paths["schemaPath"],
            "text": text,
            "config": normalized["config"],
            "error": None,
            "warnings": normalized["warnings"],
        }
    except Exception as error:  # noqa: BLE001
        return {
            "exists": True,
            "path": paths["path"],
            "schemaPath": paths["schemaPath"],
            "text": text,
            "config": None,
            "error": str(error),
            "warnings": [],
        }


def parse_config_text(text, label="内部配置"):
    parsed = parse_jsonc(text, label=label)
    return normalize_config(parsed["value"])


def write_config(data_dir, config):
    normalized = normalize_config(config)["config"]
    paths = config_paths(data_dir)
    os.makedirs(data_dir, exist_ok=True)
    text = js_json_dumps(normalized, indent=2) + "\n"
    write_file_atomic(paths["path"], text, mode=0o644)
    return {
        "path": paths["path"],
        "schemaPath": paths["schemaPath"],
        "text": text,
        "config": normalized,
        "warnings": normalize_config(config)["warnings"],
    }


def ensure_schema_file(data_dir, schema_source_path):
    paths = config_paths(data_dir)
    schema = read_text(schema_source_path)
    os.makedirs(data_dir, exist_ok=True)
    write_file_atomic(paths["schemaPath"], schema, mode=0o644)
    return paths["schemaPath"]


def normalize_preferences(input_value, config):
    if not isinstance(input_value, dict):
        raise UserError("preferences 必须是对象。")
    merged_input = dict(config)
    merged_input["selection"] = input_value["selection"] if "selection" in input_value else config.get("selection")
    merged_input["agents"] = input_value["agents"] if "agents" in input_value else config.get("agents")
    merged_input["limits"] = input_value["limits"] if "limits" in input_value else config.get("limits")
    merged = normalize_config(merged_input)
    return {"preferences": preferences_from_config(merged["config"]), "warnings": merged["warnings"]}
