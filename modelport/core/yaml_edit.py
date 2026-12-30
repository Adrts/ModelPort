"""Minimal YAML block editor for DSH's cordis.patch.yml."""
from __future__ import annotations

import re
from typing import Any

from .util import is_finite_number, is_js_integer, js_items, js_json_string, js_number_to_string, js_str

PLUGIN_NAME = "@deepseek-ai/dsh-llm-pi-ai"


def _indent_of(line):
    match = re.match(r"^( *)", line)
    return len(match.group(1)) if match else 0


def _is_blank_or_comment(line):
    trimmed = line.strip()
    return trimmed == "" or trimmed.startswith("#")


def yaml_scalar(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if is_finite_number(value):
        return js_number_to_string(value)
    text = js_str("" if value is None else value)
    if text == "":
        return '""'
    reserved = re.fullmatch(r"(?:true|false|null|yes|no|on|off|~)", text, flags=re.IGNORECASE)
    numeric = re.fullmatch(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?", text, flags=re.IGNORECASE | re.ASCII)
    if not reserved and not numeric and not text.startswith("@") and re.fullmatch(r"[A-Za-z0-9_./:@+-]+", text):
        return text
    return js_json_string(text)


def _render_provider_block(provider, indent):
    pad = " " * indent
    child = " " * (indent + 2)
    lines = [f"{pad}{provider['id']}:"]
    if provider.get("displayName"):
        lines.append(f"{child}displayName: {yaml_scalar(provider['displayName'])}")
    lines.append(f"{child}api: {yaml_scalar(provider.get('api'))}")
    lines.append(f"{child}baseURL: {yaml_scalar(provider.get('baseURL'))}")
    if provider.get("apiKeyEnv"):
        lines.append(f"{child}apiKeyEnv: {yaml_scalar(provider['apiKeyEnv'])}")
    headers = provider.get("headers")
    if isinstance(headers, dict) and headers:
        lines.append(f"{child}headers:")
        for key, value in js_items(headers):
            lines.append(f"{child}  {yaml_scalar(key)}: {yaml_scalar(value)}")
    models = provider.get("models") or []
    lines.append(f"{child}models:{'' if models else ' []'}")
    for model in models:
        lines.append(f"{child}  - id: {yaml_scalar(model['id'])}")
        if model.get("name"):
            lines.append(f"{child}    name: {yaml_scalar(model['name'])}")
        context_window = model.get("contextWindow")
        if is_js_integer(context_window) and context_window > 0:
            lines.append(f"{child}    contextWindow: {js_number_to_string(context_window)}")
        max_tokens = model.get("maxTokens")
        if is_js_integer(max_tokens) and max_tokens > 0:
            lines.append(f"{child}    maxTokens: {js_number_to_string(max_tokens)}")
        model_input = model.get("input")
        if isinstance(model_input, list) and model_input and not (len(model_input) == 1 and model_input[0] == "text"):
            lines.append(f"{child}    input:")
            for modality in model_input:
                lines.append(f"{child}      - {yaml_scalar(modality)}")
        efforts = model.get("reasoningEfforts")
        if efforts is False:
            lines.append(f"{child}    reasoningEfforts: false")
        elif isinstance(efforts, dict) and efforts:
            lines.append(f"{child}    reasoningEfforts:")
            for level, wire in js_items(efforts):
                lines.append(f"{child}      {level}: {'null' if wire is None else yaml_scalar(wire)}")
    return lines


def _find_entry(lines):
    starts = []
    for i, line in enumerate(lines):
        if _indent_of(line) == 0 and re.match(r"^\s*-\s+", line):
            starts.append(i)
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(lines)
        pattern = re.compile(
            r'name:\s*["\']?' + re.escape(PLUGIN_NAME) + r'["\']?\s*(?:#.*)?$'
        )
        for i in range(start, end):
            if pattern.search(lines[i]):
                return {"start": start, "end": end}
    return None


def _find_child_block(lines, start, end, key, indent) -> dict[str, Any] | None:
    for i in range(start, end):
        if _indent_of(lines[i]) != indent:
            continue
        match = re.match(r"^\s*" + re.escape(key) + r":\s*(.*)$", lines[i])
        if not match:
            continue
        if match.group(1).strip() != "":
            return {"line": i, "inline": match.group(1).strip()}
        block_end = i + 1
        while block_end < end and (_is_blank_or_comment(lines[block_end]) or _indent_of(lines[block_end]) > indent):
            block_end += 1
        return {"line": i, "inline": None, "blockEnd": block_end}
    return None


def _render_providers(provider_map, indent):
    lines = [" " * indent + "providers:"]
    for provider in provider_map.values():
        lines.extend(_render_provider_block(provider, indent + 2))
    return lines


def _finish(lines):
    return re.sub(r"\n+$", "", "\n".join(lines)) + "\n"


def update_dsh_providers(text, providers) -> str:
    source = js_str("" if text is None else text).replace("\r\n", "\n")
    lines = source.split("\n") if source else []
    entry = _find_entry(lines)
    provider_map = {}
    for provider in providers:
        provider_map[provider["id"]] = provider
    if not entry:
        provider_indent = 4
        appended = [
            "- id: llm-pi-ai",
            f'  name: "{PLUGIN_NAME}"',
            "  config:",
            *_render_providers(provider_map, provider_indent),
        ]
        while lines and lines[-1].strip() == "":
            lines.pop()
        return "\n".join([*lines, *appended]) + "\n"

    config = _find_child_block(lines, entry["start"], entry["end"], "config", 2)
    if not config:
        base = entry["end"]
        while base > entry["start"] and lines[base - 1].strip() == "":
            lines.pop(base - 1)
            base -= 1
        insert = ["  config:", *_render_providers(provider_map, 4)]
        lines[base:base] = insert
        return _finish(lines)
    if config["inline"]:
        raise ValueError("DSH 的 config 使用了内联写法（包括 config: {}），暂不支持自动修改；请改为块状写法后重试。")
    config_start = config["line"] + 1
    config_end = config["blockEnd"] if config.get("blockEnd") is not None else entry["end"]
    providers_block = _find_child_block(lines, config_start, config_end, "providers", 4)

    if not providers_block:
        insert = _render_providers(provider_map, 4)
        lines[config_start:config_start] = insert
        return _finish(lines)

    block_start = providers_block["line"]
    block_end = providers_block["blockEnd"] if providers_block.get("blockEnd") is not None else config_end
    if providers_block["inline"]:
        raise ValueError("DSH 的 providers 使用了内联写法（包括 providers: {}），暂不支持自动修改；请改为块状写法后重试。")

    rendered = _render_providers(provider_map, 4)
    lines[block_start:block_end] = rendered
    return _finish(lines)
