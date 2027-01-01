"""Core application state, routing and dispatch (pure Python backend)."""
from __future__ import annotations

import os
import platform as _platform
import re
import sys
import threading

from modelport import (
    APP_AUTHOR,
    APP_DESCRIPTION,
    APP_HOMEPAGE,
    APP_LICENSE,
    APP_NAME,
    APP_VERSION,
    resource_path,
)
from modelport.core.adapters.shared import PROTOCOLS
from modelport.core.discovery import discover_models, probe_model
from modelport.core.enrich import apply_overrides, validate_overrides
from modelport.core.modelport_config import (
    SCHEMA_FILENAME,
    config_from_state,
    config_paths as config_file_paths,
    ensure_schema_file,
    normalize_preferences,
    parse_config_text,
    read_config,
    state_from_config,
    validate_headers,
    write_config,
)
from modelport.core.paths import platform_name, resolve_data_dir, resolve_home
from modelport.core.planner import Planner
from modelport.core.store import Store
from modelport.core.util import (
    UserError,
    dedupe_slug,
    js_trim,
    js_truthy,
    normalize_base_url,
    now_iso,
    slugify,
)
from modelport.core.vault import Vault

RESERVED_PROVIDER_IDS = {
    "openai",
    "ollama",
    "lmstudio",
    "amazon-bedrock",
    "amazon-bedrock-runtime",
    "gcp",
}


def _validate_protocol(value):
    if not isinstance(value, str) or value not in PROTOCOLS:
        raise UserError("不支持的协议类型。", code="invalid_protocol")
    return value


def _validate_provider_id(value, taken):
    provider_id = slugify(value, "provider")
    if provider_id in RESERVED_PROVIDER_IDS:
        provider_id = f"{provider_id}-custom"
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,47}", provider_id):
        raise UserError("提供商标识只能包含小写字母、数字和连字符。")
    return dedupe_slug(provider_id, taken)


def _validate_key_env(value):
    if not js_truthy(value):
        return ""
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
        raise UserError("环境变量名不合法。")
    return value


def _normalize_connection_input(body, is_create):
    raw_label = body.get("label")
    label = js_trim("" if raw_label is None else raw_label)
    if is_create and not label:
        raise UserError("请填写提供商名称。")
    if len(label) > 80:
        raise UserError("提供商名称过长。")
    protocol = _validate_protocol(body.get("protocol"))
    base_url = normalize_base_url(body.get("baseUrl"))
    if not base_url:
        raise UserError("请填写提供商 Base URL。")
    headers = validate_headers(body.get("headers"))
    discover_path = js_trim(body.get("discoverPath")) if isinstance(body.get("discoverPath"), str) else ""
    if discover_path and not re.match(r"^https?://", discover_path, flags=re.IGNORECASE) and not discover_path.startswith("/"):
        raise UserError("发现路径必须以 / 开头，或是一个完整 URL。")
    requested_provider_id = slugify(body.get("providerId")) if js_truthy(body.get("providerId")) else ""
    return {
        "label": label,
        "protocol": protocol,
        "baseUrl": base_url,
        "headers": headers,
        "discoverPath": discover_path,
        "keyEnv": _validate_key_env(body.get("keyEnv")),
        "requestedProviderId": requested_provider_id,
    }


def _serialize_connection(connection, vault, env):
    overrides = connection.get("overrides") or {}
    models = [
        apply_overrides(model, overrides.get(model.get("id"))) for model in (connection.get("models") or [])
    ]
    key_env = connection.get("keyEnv")
    env_key = (env.get(key_env) or "") if key_env else ""
    stored = vault.has(connection.get("id"))
    return {
        "id": connection.get("id"),
        "label": connection.get("label"),
        "providerId": connection.get("providerId"),
        "protocol": connection.get("protocol"),
        "baseUrl": connection.get("baseUrl"),
        "headers": connection.get("headers") or {},
        "discoverPath": connection.get("discoverPath") or "",
        "keyEnv": key_env or "",
        "hasKey": stored or bool(env_key),
        "keyHint": vault.hint(connection.get("id")) if stored else (f"${key_env}" if env_key else ""),
        "createdAt": connection.get("createdAt"),
        "updatedAt": connection.get("updatedAt"),
        "lastDiscovery": connection.get("lastDiscovery") or None,
        "overrides": overrides,
        "models": models,
        "modelCount": len(models),
    }


def create_core():
    env = dict(os.environ)
    home = resolve_home(env)
    data_dir = resolve_data_dir(home, env)
    os.makedirs(data_dir, exist_ok=True)
    os.makedirs(os.path.join(data_dir, "backups"), exist_ok=True)

    store = Store(data_dir).load()
    vault = Vault(data_dir).load()
    cfg_paths = config_file_paths(data_dir)
    ensure_schema_file(data_dir, resource_path(SCHEMA_FILENAME))
    config_meta = {
        "path": cfg_paths["path"],
        "schemaPath": cfg_paths["schemaPath"],
        "exists": False,
        "updatedAt": None,
        "error": None,
    }
    config_lock = threading.RLock()

    def move_vault_key(old_id, new_id):
        if not old_id or not new_id or old_id == new_id:
            return
        if vault.has(new_id):
            if vault.has(old_id):
                vault.delete(old_id)
            return
        if vault.has(old_id):
            vault.set(new_id, vault.get(old_id))
            vault.delete(old_id)

    def migrate_connection_id(old_id, new_id):
        if not old_id or not new_id or old_id == new_id:
            return
        move_vault_key(old_id, new_id)
        state = store.get()
        selection = (state.get("preferences") or {}).get("selection")
        if isinstance(selection, dict) and old_id in selection:
            selection[new_id] = selection[old_id]
            del selection[old_id]
        ownership = state.get("headerOwnership")
        if isinstance(ownership, dict):
            for target_entries in ownership.values():
                if not isinstance(target_entries, dict) or old_id not in target_entries:
                    continue
                if new_id not in target_entries:
                    target_entries[new_id] = target_entries[old_id]
                del target_entries[old_id]

    def apply_loaded_config(config, write=False):
        nonlocal config_meta
        with config_lock:
            hydrated = state_from_config(config)
            previous = store.get().get("connections") or []
            for connection in hydrated["connections"]:
                old = next(
                    (
                        item
                        for item in previous
                        if item.get("providerId") == connection.get("providerId")
                        or item.get("id") == connection.get("id")
                    ),
                    None,
                )
                if old and old.get("id") != connection.get("id"):
                    move_vault_key(old.get("id"), connection.get("id"))

            def mutate(state):
                state["connections"] = hydrated["connections"]
                state["preferences"] = hydrated["preferences"]

            store.mutate(mutate)
            if write:
                result = write_config(data_dir, config)
                config_meta = {**config_meta, "exists": True, "updatedAt": now_iso(), "error": None}
                return result
            return None

    def normalize_connection_ids():
        state = store.get()
        for connection in state.get("connections") or []:
            new_id = connection.get("providerId") or connection.get("id")
            if not new_id or new_id == connection.get("id"):
                continue
            migrate_connection_id(connection.get("id"), new_id)
            connection["id"] = new_id
        store.save()

    def sync_config():
        nonlocal config_meta
        with config_lock:
            try:
                write_config(data_dir, config_from_state(store.get()))
                config_meta = {**cfg_paths, "exists": True, "updatedAt": now_iso(), "error": None}
            except Exception as error:  # noqa: BLE001
                config_meta = {**config_meta, "exists": True, "error": str(error)}
                print(f"[config] 无法写入内部配置：{error}", file=sys.stderr)

    def initialize_config():
        nonlocal config_meta
        config_error = None
        loaded = read_config(data_dir)
        if loaded["exists"] and loaded["error"]:
            backup = f"{cfg_paths['path']}.invalid-{re.sub(r'[:.]', '-', now_iso())}"
            try:
                os.rename(cfg_paths["path"], backup)
            except OSError:
                pass
            config_error = f"{loaded['error']}（原文件已备份为 {backup}）"
        if loaded["exists"] and not loaded["error"]:
            apply_loaded_config(loaded["config"])
            config_meta = {
                "path": loaded["path"],
                "schemaPath": loaded["schemaPath"],
                "exists": True,
                "updatedAt": now_iso(),
                "error": None,
            }
            return
        normalize_connection_ids()
        write_config(data_dir, config_from_state(store.get()))
        config_meta = {**cfg_paths, "exists": True, "updatedAt": now_iso(), "error": config_error}

    initialize_config()
    planner = Planner(home, env, data_dir, store, vault)

    def serialize(connection):
        return _serialize_connection(connection, vault, env)

    def api_key_for(connection):
        return vault.resolve(connection, env)

    def dispatch(method, pathname, request_body=None):
        body = {} if request_body is None else request_body
        payload = None
        segments = [segment for segment in pathname.split("/") if segment]

        if method == "GET" and pathname == "/api/state":
            backups = store.get().get("backups") or []
            payload = {
                "app": {
                    "name": APP_NAME,
                    "version": APP_VERSION,
                    "description": APP_DESCRIPTION,
                    "author": APP_AUTHOR,
                    "license": APP_LICENSE,
                    "homepage": APP_HOMEPAGE,
                    "home": home,
                    "dataDir": data_dir,
                    "platform": platform_name(),
                    "runtime": f"Python {_platform.python_version()}",
                },
                "connections": [serialize(c) for c in store.get().get("connections") or []],
                "targets": planner.list_targets(),
                "settings": store.get().get("settings"),
                "preferences": store.get().get("preferences"),
                "config": config_meta,
                "backups": {
                    "count": len(backups),
                    "latest": backups[-1] if backups else None,
                },
                "protocols": [
                    {"id": p["id"], "label": p["label"], "short": p["short"], "hint": p["hint"]}
                    for p in PROTOCOLS.values()
                ],
            }
            return {"status": 200, "payload": payload}

        if method == "GET" and pathname == "/api/targets":
            return {"status": 200, "payload": {"targets": planner.list_targets()}}

        if method == "POST" and pathname == "/api/connections":
            input_data = _normalize_connection_input(body, is_create=True)
            taken = {c.get("providerId") for c in store.get().get("connections") or []}
            provider_id = _validate_provider_id(input_data["requestedProviderId"] or input_data["label"], taken)
            connection_id = provider_id
            now = now_iso()
            connection = {
                "id": connection_id,
                "label": input_data["label"],
                "providerId": provider_id,
                "protocol": input_data["protocol"],
                "baseUrl": input_data["baseUrl"],
                "headers": input_data["headers"],
                "discoverPath": input_data["discoverPath"],
                "keyEnv": input_data["keyEnv"],
                "createdAt": now,
                "updatedAt": now,
                "models": [],
                "overrides": {},
                "lastDiscovery": None,
            }
            api_key = body.get("apiKey")
            if isinstance(api_key, str) and api_key.strip():
                vault.set(connection_id, api_key.strip())
            store.mutate(lambda state: state["connections"].append(connection))
            sync_config()
            return {"status": 201, "payload": {"connection": serialize(connection)}}

        if len(segments) > 2 and segments[1] == "connections" and segments[2]:
            connection = store.connection(segments[2])
            if not connection:
                raise UserError("提供商不存在。", code="not_found", status=404)
            current_id = connection.get("id")
            rest = segments[3] if len(segments) > 3 else None

            if method == "PATCH" and not rest:
                merged = {**connection, **body}
                merged["protocol"] = (
                    body.get("protocol") if body.get("protocol") is not None else connection.get("protocol")
                )
                input_data = _normalize_connection_input(merged, is_create=False)
                if not input_data["label"]:
                    raise UserError("请填写提供商名称。")
                taken = {
                    c.get("providerId")
                    for c in store.get().get("connections") or []
                    if c.get("id") != connection.get("id")
                }
                provider_id = (
                    _validate_provider_id(body.get("providerId"), taken)
                    if js_truthy(body.get("providerId")) and body.get("providerId") != connection.get("providerId")
                    else connection.get("providerId")
                )
                endpoint_changed = (
                    input_data["protocol"] != connection.get("protocol")
                    or input_data["baseUrl"] != connection.get("baseUrl")
                    or input_data["discoverPath"] != connection.get("discoverPath")
                )
                api_key_action = None
                if "apiKey" in body:
                    api_key = body.get("apiKey")
                    if api_key is None or api_key == "":
                        api_key_action = ("delete", None)
                    elif isinstance(api_key, str):
                        trimmed_key = api_key.strip()
                        if not trimmed_key:
                            raise UserError("API Key 不能只包含空白字符；如需删除请传空字符串或 null。")
                        api_key_action = ("set", trimmed_key)
                    else:
                        raise UserError("API Key 必须是字符串。")
                new_id = provider_id
                migrate_connection_id(current_id, new_id)

                def mutate(state):
                    item = next((c for c in state["connections"] if c.get("id") == current_id), None)
                    if item is None:
                        return
                    item.update(
                        {
                            "id": new_id,
                            "label": input_data["label"],
                            "providerId": provider_id,
                            "protocol": input_data["protocol"],
                            "baseUrl": input_data["baseUrl"],
                            "headers": input_data["headers"],
                            "discoverPath": input_data["discoverPath"],
                            "keyEnv": input_data["keyEnv"],
                            "updatedAt": now_iso(),
                        }
                    )
                    if endpoint_changed:
                        item["models"] = []
                        item["lastDiscovery"] = None
                        item["overrides"] = {}
                        selection = (state.get("preferences") or {}).get("selection")
                        if isinstance(selection, dict):
                            selection.pop(new_id, None)

                store.mutate(mutate)
                if api_key_action:
                    action, key_value = api_key_action
                    if action == "delete":
                        vault.delete(new_id)
                    else:
                        vault.set(new_id, key_value)
                sync_config()
                return {"status": 200, "payload": {"connection": serialize(store.connection(new_id))}}

            if method == "DELETE" and not rest:
                def mutate(state):
                    state["connections"] = [c for c in state["connections"] if c.get("id") != current_id]
                    selection = (state.get("preferences") or {}).get("selection")
                    if isinstance(selection, dict):
                        selection.pop(current_id, None)
                    ownership = state.get("headerOwnership")
                    if isinstance(ownership, dict):
                        for target_entries in ownership.values():
                            if isinstance(target_entries, dict):
                                target_entries.pop(current_id, None)

                store.mutate(mutate)
                vault.delete(current_id)
                sync_config()
                return {"status": 200, "payload": {"ok": True}}

            if method == "POST" and rest == "discover":
                api_key = api_key_for(connection)
                result = discover_models(connection=connection, api_key=api_key)

                def mutate(state):
                    item = next((c for c in state["connections"] if c.get("id") == current_id), None)
                    if item is None:
                        return
                    item["models"] = result["models"]
                    item["lastDiscovery"] = {
                        "at": result["fetchedAt"],
                        "endpoint": result["endpoint"],
                        "count": result["count"],
                        "warnings": result["warnings"],
                    }
                    item["updatedAt"] = now_iso()

                store.mutate(mutate)
                sync_config()
                return {
                    "status": 200,
                    "payload": {
                        "connection": serialize(store.connection(current_id)),
                        "endpoint": result["endpoint"],
                        "count": result["count"],
                        "warnings": result["warnings"],
                    },
                }

            if method == "PUT" and rest == "overrides":
                overrides = validate_overrides(body.get("overrides"))

                def mutate(state):
                    item = next((c for c in state["connections"] if c.get("id") == current_id), None)
                    if item is None:
                        return
                    item["overrides"] = overrides
                    item["updatedAt"] = now_iso()

                store.mutate(mutate)
                sync_config()
                return {"status": 200, "payload": {"connection": serialize(store.connection(current_id))}}

            if method == "POST" and rest == "probe":
                model = next(
                    (m for m in connection.get("models") or [] if m.get("id") == body.get("modelId")),
                    None,
                )
                if not model:
                    raise UserError("模型不存在。", code="not_found", status=404)
                result = probe_model(
                    connection,
                    api_key_for(connection),
                    model,
                    kind="vision" if body.get("kind") == "vision" else "chat",
                )
                return {"status": 200, "payload": {"result": result}}

        if method == "POST" and pathname == "/api/plan":
            plan = planner.create_plan(body)
            return {"status": 200, "payload": {"plan": plan}}

        if method == "POST" and len(segments) > 3 and segments[1] == "plan" and segments[2] and segments[3] == "reveal":
            file = planner.reveal(segments[2], body.get("fileId"))
            return {"status": 200, "payload": {"fileId": file["id"], "content": file["content"]}}

        if method == "POST" and pathname == "/api/apply":
            if not body.get("planId"):
                raise UserError("缺少 planId。")
            result = planner.apply(
                body["planId"],
                target_ids=body.get("targetIds") if isinstance(body.get("targetIds"), list) else None,
                backup=body.get("backup") is not False,
            )
            return {"status": 200, "payload": result}

        if method == "GET" and pathname == "/api/backups":
            return {"status": 200, "payload": {"backups": planner.list_backups(100), "home": home}}

        if method == "DELETE" and pathname == "/api/backups":
            return {"status": 200, "payload": planner.clear_backups()}

        if method == "POST" and len(segments) > 3 and segments[1] == "backups" and segments[2] and segments[3] == "restore":
            return {"status": 200, "payload": planner.restore_backup(segments[2])}

        if method == "GET" and pathname == "/api/config":
            loaded = read_config(data_dir)
            return {
                "status": 200,
                "payload": {
                    "path": loaded["path"],
                    "schemaPath": loaded["schemaPath"],
                    "exists": loaded["exists"],
                    "text": loaded["text"],
                    "error": loaded["error"],
                    "warnings": loaded["warnings"],
                    "updatedAt": config_meta.get("updatedAt"),
                },
            }

        if method == "PUT" and pathname == "/api/config":
            config_text = body.get("text")
            if not isinstance(config_text, str):
                raise UserError("缺少配置文本。")
            normalized = parse_config_text(config_text, config_file_paths(data_dir)["path"])
            apply_loaded_config(normalized["config"], write=True)
            config_meta.update({"exists": True, "updatedAt": now_iso(), "error": None})
            return {
                "status": 200,
                "payload": {"ok": True, "warnings": normalized["warnings"], "config": config_meta},
            }

        if method == "POST" and pathname == "/api/config/reload":
            loaded = read_config(data_dir)
            if not loaded["exists"]:
                raise UserError(
                    f"内部配置不存在：{loaded['path']}。可在「内部配置」对话框中保存后重试。",
                    code="config_missing",
                    status=404,
                )
            if loaded["error"]:
                raise UserError(f"内部配置无法读取：{loaded['error']}", code="config_invalid")
            apply_loaded_config(loaded["config"])
            config_meta.update(
                {
                    "path": loaded["path"],
                    "schemaPath": loaded["schemaPath"],
                    "exists": True,
                    "updatedAt": now_iso(),
                    "error": None,
                }
            )
            return {"status": 200, "payload": {"ok": True, "warnings": loaded["warnings"], "config": config_meta}}

        if method == "PUT" and pathname == "/api/preferences":
            current = config_from_state(store.get())
            normalized = normalize_preferences(body, current)
            store.mutate(lambda state: state.__setitem__("preferences", normalized["preferences"]))
            sync_config()
            return {
                "status": 200,
                "payload": {
                    "preferences": normalized["preferences"],
                    "warnings": normalized["warnings"],
                    "config": config_meta,
                },
            }

        raise UserError(f"未知接口：{method} {pathname}", code="not_found", status=404)

    return {
        "dispatch": dispatch,
        "store": store,
        "vault": vault,
        "planner": planner,
        "home": home,
        "dataDir": data_dir,
    }
