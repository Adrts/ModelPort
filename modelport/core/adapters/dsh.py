"""DeepSeek Harness adapter: edits the llm-pi-ai providers block in cordis.patch.yml."""
from __future__ import annotations

import os
import re

from ..targets import target_metadata
from ..util import OrderedSet, js_str, js_truthy
from ..yaml_edit import update_dsh_providers
from .shared import PROTOCOLS, resolve_model_limits, target_base_url


def _profile_root(ctx):
    home = ctx.get("home") or ctx["env"].get("USERPROFILE") or ctx["env"].get("HOME") or "."
    return os.path.join(home, ".dsh", "profiles")


def _pick_profile_dir(ctx):
    env = ctx["env"]
    if js_truthy(env.get("DSH_PROFILE_DIR")):
        return env["DSH_PROFILE_DIR"]
    root = _profile_root(ctx)
    preferred = env.get("DSH_PROFILE") or "desktop"
    preferred_dir = os.path.join(root, preferred)
    preferred_file = os.path.join(preferred_dir, "cordis.patch.yml")
    if ctx["pathExists"](preferred_file):
        return preferred_dir
    try:
        for name in os.listdir(root):
            directory = os.path.join(root, name)
            try:
                if not os.path.isdir(directory):
                    continue
            except OSError:
                continue
            if ctx["pathExists"](os.path.join(directory, "cordis.patch.yml")):
                return directory
    except OSError:
        pass
    return preferred_dir


def _patch_path(ctx):
    options = ctx.get("options") or {}
    if options.get("configPath"):
        return options["configPath"]
    configured = ((ctx.get("configPaths") or {}).get("dsh") or {}).get("patch")
    if configured and ctx["pathExists"](configured):
        return configured
    return os.path.join(_pick_profile_dir(ctx), "cordis.patch.yml")


def _detect(ctx):
    file_path = _patch_path(ctx)
    cli_path = ctx["which"]("dsh")
    return {
        "path": file_path,
        "exists": ctx["pathExists"](file_path),
        "installed": ctx["pathExists"](os.path.dirname(file_path)),
        "cliPath": cli_path,
        "note": "~/.dsh/profiles/<profile>/cordis.patch.yml 的 llm-pi-ai 条目",
    }


def _build(ctx):
    warnings = OrderedSet()
    options = ctx.get("options") or {}
    file_path = _patch_path(ctx)
    existing_text = ctx["readFile"](file_path) or ""
    providers = []
    capped_count = 0
    context_capped_count = 0

    for entry in ctx["entries"]:
        api = (PROTOCOLS.get(entry["connection"]["protocol"]) or {}).get("piApi")
        if not api:
            warnings.add(f"DSH 不支持 {entry['connection']['protocol']} 协议，已跳过 {entry['connection']['label']}。")
            continue
        models = []
        for model in entry["models"]:
            applied = resolve_model_limits(model, ctx.get("limits"))
            if applied["capped"]:
                capped_count += 1
            if applied["contextCapped"]:
                context_capped_count += 1
            item = {"id": model["id"], "name": model.get("displayName")}
            if applied["contextWindow"] is not None:
                item["contextWindow"] = applied["contextWindow"]
            if applied["maxOutput"] is not None:
                item["maxTokens"] = applied["maxOutput"]
            if isinstance(model.get("vision"), bool):
                item["input"] = ["text", "image"] if model["vision"] else ["text"]
            item["reasoningEfforts"] = False
            models.append(item)
        provider = {
            "id": entry["providerId"],
            "displayName": entry["connection"]["label"],
            "api": api,
            "baseURL": target_base_url(entry["connection"]["protocol"], entry["connection"]["baseUrl"]),
        }
        if options.get("keyMode") != "none":
            provider["apiKeyEnv"] = entry["envVar"]
        headers = entry["connection"].get("headers")
        if isinstance(headers, dict) and headers:
            provider["headers"] = headers
        provider["models"] = models
        providers.append(provider)

    if context_capped_count:
        warnings.add(f"已按最大上下文上限 {(ctx.get('limits') or {}).get('maxContext')} 截断 {context_capped_count} 个模型的 contextWindow。")
    if capped_count:
        warnings.add(f"已按最大输出上限 {(ctx.get('limits') or {}).get('maxOutput')} 截断 {capped_count} 个模型的 maxTokens。")

    try:
        content = update_dsh_providers(existing_text, providers)
    except Exception as error:  # noqa: BLE001
        raise ValueError(f"无法修改 DSH 配置：{error}") from None
    lines = content.split("\n")
    looks_valid = any("@deepseek-ai/dsh-llm-pi-ai" in line for line in lines) and any(
        re.match(r"^\s*providers:\s*$", line) for line in lines
    )
    if not looks_valid:
        warnings.add("生成的 DSH 配置未包含预期的 llm-pi-ai providers 结构，请人工检查。")

    warning_list = warnings.list()
    return {
        "files": [
            {
                "path": file_path,
                "format": "yaml",
                "content": content,
                "existing": existing_text,
                "warnings": list(warning_list),
                "notes": [
                    "只修改该 profile 的 cordis.patch.yml 中 llm-pi-ai 条目的 providers；未选中的模型会被移除，保留其他插件、注释和字段。",
                    "DSH 会在下一次请求时读取新配置，通常不需要重启。",
                ],
            }
        ],
        "warnings": list(warning_list),
    }


dsh_adapter = {
    **target_metadata("dsh"),
    "detect": _detect,
    "build": _build,
}
