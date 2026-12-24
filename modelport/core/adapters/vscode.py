"""VS Code adapter: writes the user's chatLanguageModels.json customendpoint groups."""
from __future__ import annotations

import math
import os
import re
from typing import Any, TypeGuard

from ..targets import target_metadata
from ..util import OrderedSet, js_items, js_json_dumps, js_str, js_trim, js_truthy, parse_jsonc
from .shared import resolve_model_limits, target_base_url

_API_TYPE_BY_PROTOCOL = {
    "openai-chat": "chat-completions",
    "openai-responses": "responses",
    "anthropic": "messages",
}

_DEFAULT_CONTEXT_WINDOW = 128000
_DEFAULT_MAX_OUTPUT_TOKENS = 16000

_VSCODE_RESERVED_HEADERS = {
    "accept-charset",
    "accept-encoding",
    "access-control-request-headers",
    "access-control-request-method",
    "connection",
    "content-length",
    "cookie",
    "date",
    "dnt",
    "expect",
    "host",
    "keep-alive",
    "origin",
    "permissions-policy",
    "referer",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
    "user-agent",
    "via",
    "forwarded",
    "x-forwarded-for",
    "x-forwarded-host",
    "x-forwarded-proto",
    "content-type",
    "openai-intent",
    "x-github-api-version",
    "x-initiator",
    "x-interaction-id",
    "x-interaction-type",
    "x-onbehalf-extension-id",
    "x-request-id",
    "x-vscode-user-agent-library-version",
}

_AUTH_HEADER_NAMES = {"api-key", "authorization", "x-api-key", "x-goog-api-key", "apikey"}

_VALID_HEADER_NAME = re.compile(r"^[!#$%&'*+\-.0-9A-Z^_`a-z|~]+$")
_FORBIDDEN_METHOD_HEADERS = {"x-http-method", "x-http-method-override", "x-method-override"}
_FORBIDDEN_METHODS = {"connect", "trace", "track"}


def _choose_path(ctx):
    options = ctx.get("options") or {}
    if options.get("configPath"):
        return options["configPath"]
    return ctx["configPaths"]["vscode"]["config"]


def _is_plain_object(value: object) -> TypeGuard[dict[str, Any]]:
    return isinstance(value, dict)


def _endpoint_url(protocol, base_url):
    base = re.sub(r"/+$", "", target_base_url(protocol, base_url))
    if protocol == "anthropic":
        return f"{base}/v1/messages"
    if protocol == "openai-responses":
        return f"{base}/responses"
    return f"{base}/chat/completions"


def _sanitize_header(name, value):
    if not isinstance(name, str) or not isinstance(value, str):
        return None
    header_name = js_trim(name)
    if not header_name or len(header_name) > 256 or not _VALID_HEADER_NAME.fullmatch(header_name):
        return None
    lower = header_name.lower()
    if lower in _VSCODE_RESERVED_HEADERS:
        return None
    if lower.startswith("proxy-") or lower.startswith("sec-"):
        return None
    header_value = js_trim(value)
    if len(header_value) > 8192:
        return None
    if re.search(r"[\x00-\x1F\x7F]", header_value) or re.search(r"[\u200B-\u200D\u202A-\u202E\uFEFF]", header_value):
        return None
    if lower in _FORBIDDEN_METHOD_HEADERS and header_value.lower() in _FORBIDDEN_METHODS:
        return None
    return {"name": header_name, "lower": lower, "value": header_value}


def _unique_group_names(entries, warnings):
    used = set()
    names = []
    for entry in entries:
        raw_label = entry["connection"].get("label")
        base = js_trim(js_str(raw_label if js_truthy(raw_label) else "")) or entry["providerId"] or "Custom Endpoint"
        name = base
        n = 2
        while name in used:
            name = f"{base} ({n})"
            n += 1
        if name != base:
            warnings.add(f"提供商显示名称「{base}」重复，VS Code 分组名已改为「{name}」。")
        used.add(name)
        names.append(name)
    return names


def _signed_header(protocol, api_key):
    if protocol == "anthropic":
        return {"name": "x-api-key", "value": api_key}
    return {"name": "Authorization", "value": f"Bearer {api_key}"}


def _build_request_headers(entry, ctx, state):
    connection = entry["connection"]
    connection_headers = connection.get("headers") if _is_plain_object(connection.get("headers")) else {}
    ordered = []
    seen = set()

    def add(raw_name, raw_value):
        header = _sanitize_header(raw_name, raw_value)
        if not header:
            if isinstance(raw_name, str) and js_trim(raw_name):
                state["skippedHeaders"].add(js_trim(raw_name))
            return
        if header["lower"] in seen:
            return
        seen.add(header["lower"])
        ordered.append(header)

    connection_entries = list(js_items(connection_headers))
    for name, value in connection_entries:
        if isinstance(name, str) and js_trim(name).lower() in _AUTH_HEADER_NAMES:
            add(name, value)
    has_connection_auth = len(ordered) > 0
    if not has_connection_auth and (ctx.get("options") or {}).get("keyMode") == "literal" and entry.get("apiKey"):
        auth = _signed_header(connection["protocol"], entry["apiKey"])
        add(auth["name"], auth["value"])
        if ordered:
            state["wroteLiteralKey"] = True
    for name, value in connection_entries:
        if not (isinstance(name, str) and js_trim(name).lower() in _AUTH_HEADER_NAMES):
            add(name, value)

    headers = {}
    for header in ordered[:20]:
        headers[header["name"]] = header["value"]
    for header in ordered[20:]:
        state["skippedHeaders"].add(header["name"])
    return headers


def _reasoning_efforts_of(model):
    if model.get("reasoning") is False or not isinstance(model.get("reasoningEfforts"), list):
        return []
    efforts = []
    for value in model["reasoningEfforts"]:
        if not isinstance(value, str):
            continue
        trimmed = js_trim(value)
        if trimmed and trimmed not in ("default", "none") and trimmed not in efforts:
            efforts.append(trimmed)
    return efforts


def _build_model(model, entry, ctx, headers, state):
    applied = resolve_model_limits(model, ctx.get("limits"))
    context_window = applied["contextWindow"]
    max_output = applied["maxOutput"]
    if context_window is None:
        context_window = _DEFAULT_CONTEXT_WINDOW
        state["synthesizedContext"] += 1
    if max_output is None:
        max_output = min(_DEFAULT_MAX_OUTPUT_TOKENS, max(1, math.floor(context_window / 2)))
        state["synthesizedOutput"] += 1
    if max_output > context_window:
        max_output = context_window
        state["outputClamped"] += 1
    protocol = entry["connection"]["protocol"]
    out: dict[str, Any] = {
        "id": js_str(model.get("id")),
        "name": js_str(model.get("displayName") or model.get("id")),
        "url": _endpoint_url(protocol, entry["connection"]["baseUrl"]),
        "toolCalling": model.get("tools") is True,
        "vision": model.get("vision") is True,
        "contextWindow": context_window,
        "maxOutputTokens": max_output,
    }
    if model.get("reasoning") is True:
        out["thinking"] = True
    efforts = _reasoning_efforts_of(model)
    if efforts:
        out["supportsReasoningEffort"] = efforts
        out["reasoningEffortFormat"] = _API_TYPE_BY_PROTOCOL[protocol]
    if protocol == "openai-responses":
        out["statefulResponses"] = False
    if headers:
        out["requestHeaders"] = dict(headers)
    return {"entry": out, "capped": applied["capped"], "contextCapped": applied["contextCapped"]}


def _detect(ctx):
    file_path = _choose_path(ctx)
    cli_path = ctx["which"]("code")
    return {
        "path": file_path,
        "exists": ctx["pathExists"](file_path),
        "installed": cli_path is not None or ctx["pathExists"](os.path.dirname(file_path)),
        "cliPath": cli_path,
        "note": "VS Code 用户配置目录的 chatLanguageModels.json（Custom Endpoint / BYOK 自定义端点）",
    }


def _build(ctx):
    warnings = OrderedSet()
    file_path = _choose_path(ctx)
    existing_text = ctx["readFile"](file_path)
    existing = []
    if existing_text and existing_text.strip():
        doc = parse_jsonc(existing_text, label=file_path)["value"]
        if not isinstance(doc, list):
            raise ValueError("VS Code 配置文件 chatLanguageModels.json 的根节点必须是 JSON 数组")
        existing = doc

    entries = ctx.get("entries") if isinstance(ctx.get("entries"), list) else []
    names = _unique_group_names(entries, warnings)

    existing_custom = [
        group for group in existing if _is_plain_object(group) and group.get("vendor") == "customendpoint"
    ]
    existing_by_name = {}
    for group in existing_custom:
        name = group.get("name") if isinstance(group.get("name"), str) else ""
        if name not in existing_by_name:
            existing_by_name[name] = group
    selected_names = set(names)
    removed = [
        name
        for group in existing_custom
        for name in [group.get("name") if isinstance(group.get("name"), str) else ""]
        if name and name not in selected_names
    ]
    if removed:
        warnings.add(
            f"已移除未选中的 VS Code 自定义端点分组：{'、'.join(removed)}；其他内置/扩展提供商分组保持不变。"
        )

    state = {
        "capped": 0,
        "contextCapped": 0,
        "synthesizedContext": 0,
        "synthesizedOutput": 0,
        "outputClamped": 0,
        "wroteLiteralKey": False,
        "skippedHeaders": OrderedSet(),
    }
    built_groups = {}
    used_responses = False

    for index, entry in enumerate(entries):
        name = names[index]
        protocol = entry["connection"]["protocol"]
        api_type = _API_TYPE_BY_PROTOCOL.get(protocol)
        if not api_type:
            warnings.add(f"VS Code 不支持 {protocol} 协议，已跳过 {entry['connection']['label']}。")
            continue
        if protocol == "openai-responses":
            used_responses = True

        existing_group = existing_by_name.get(name)
        if existing_group and isinstance(existing_group.get("apiKey"), str) and existing_group["apiKey"].strip():
            warnings.add(
                f"分组「{name}」原有的 apiKey 已被移除：VS Code 的 apiKey 只接受其密钥库引用，ModelPort 在「明文写入」时把密钥写入模型级 requestHeaders，「不写密钥」时省略。"
            )

        headers = _build_request_headers(entry, ctx, state)
        models = []
        for model in entry["models"]:
            built = _build_model(model, entry, ctx, headers, state)
            if built["capped"]:
                state["capped"] += 1
            if built["contextCapped"]:
                state["contextCapped"] += 1
            models.append(built["entry"])

        group = {"name": name, "vendor": "customendpoint", "apiType": api_type}
        if _is_plain_object(existing_group):
            for key, value in js_items(existing_group):
                if key in ("name", "vendor", "apiType", "apiKey", "url", "models"):
                    continue
                group[key] = value
        group["models"] = models
        built_groups[name] = group

    next_list = []
    placed = set()
    for group in existing:
        if not _is_plain_object(group) or group.get("vendor") != "customendpoint":
            next_list.append(group)
            continue
        name = group.get("name") if isinstance(group.get("name"), str) else ""
        if name not in built_groups or name in placed:
            continue
        placed.add(name)
        next_list.append(built_groups[name])
    for name, group in built_groups.items():
        if name not in placed:
            next_list.append(group)

    limits = ctx.get("limits") or {}
    if state["contextCapped"]:
        warnings.add(f"已按最大上下文上限 {js_str(limits.get('maxContext'))} 截断 {state['contextCapped']} 个模型的 contextWindow。")
    if state["capped"]:
        warnings.add(f"已按最大输出上限 {js_str(limits.get('maxOutput'))} 截断 {state['capped']} 个模型的 maxOutputTokens。")
    if state["synthesizedContext"] or state["synthesizedOutput"]:
        missing = []
        if state["synthesizedContext"]:
            missing.append(f"{state['synthesizedContext']} 个模型未声明上下文窗口")
        if state["synthesizedOutput"]:
            missing.append(f"{state['synthesizedOutput']} 个模型未声明最大输出")
        warnings.add(
            f"VS Code 要求每个模型提供上下文与输出上限：{'、'.join(missing)}，已按默认值补齐（上下文 {_DEFAULT_CONTEXT_WINDOW}，输出取 {_DEFAULT_MAX_OUTPUT_TOKENS} 与上下文窗口一半中的较小值）；可在 ModelPort 中编辑能力或设置导出上限。"
        )
    if state["outputClamped"]:
        warnings.add(
            f"有 {state['outputClamped']} 个模型的 maxOutputTokens 超过上下文窗口，已截断为与 contextWindow 相同以满足 VS Code 约束。"
        )
    if len(state["skippedHeaders"]):
        warnings.add(
            f"以下请求头会被 VS Code 忽略或不符合其限制，已跳过：{'、'.join(state['skippedHeaders'].list())}。"
        )
    if state["wroteLiteralKey"]:
        warnings.add(
            "API Key 会以明文写入 VS Code 的 chatLanguageModels.json（模型级 requestHeaders），请勿提交到公开仓库或启用同步；如之后在 VS Code 中改用 Update API Key，请改选「不写密钥」重新应用或手动移除鉴权头。"
        )

    notes = [
        "只替换 vendor 为 customendpoint 的分组（models 按本次选择生成），其他内置/扩展提供商分组原样保留。",
        "VS Code 的 apiKey 字段只接受其密钥库引用（${input:chat.lm.secret.…}）；「明文写入」把密钥写入模型级 requestHeaders 的鉴权头（Authorization: Bearer … 或 x-api-key）。",
        "模型必须支持工具调用才会出现在 Agent 模型选择器中；提供商未声明的 toolCalling / vision 会写入 false，可在 ModelPort 中编辑能力或设置导出能力开关。",
        "保存后如模型未立即出现，请重新加载 VS Code 窗口；Copilot harness 下还需启用 chat.agentHost.byokModels.enabled（实验性）。",
    ]
    if used_responses:
        notes.append(
            "Responses 协议的模型写入 statefulResponses: false（每次发送完整历史），以兼容不保留响应状态的网关；使用 OpenAI 官方 stateful Responses 时可手动删除该字段。"
        )

    warning_list = warnings.list()
    return {
        "files": [
            {
                "path": file_path,
                "format": "json",
                "content": js_json_dumps(next_list, indent=2) + "\n",
                "existing": existing_text,
                "warnings": list(warning_list),
                "notes": notes,
            }
        ],
        "warnings": list(warning_list),
    }


vscode_adapter = {
    **target_metadata("vscode"),
    "detect": _detect,
    "build": _build,
}
