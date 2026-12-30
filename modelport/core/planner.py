"""Plan generation, preview diffing, apply, backup and restore."""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import threading
import time
import uuid

from typing import Any

from .adapters import adapters, get_adapter
from .adapters.shared import PROTOCOLS, env_var_name
from .capability_modes import apply_capability_modes, normalize_capability_modes
from .diff import unified_diff
from .enrich import apply_overrides
from .modelport_config import normalize_limits
from .paths import config_paths, is_path_inside, platform_name, validate_config_path
from .reasoning_mode import apply_reasoning_mode, normalize_reasoning_mode
from .targets import allowed_basenames, default_target_options, key_modes_for
from .util import (
    UserError,
    iso_from_epoch_ms,
    js_json_dumps,
    js_keys,
    js_str,
    js_truthy,
    mask_secret_text,
    now_iso,
    read_text,
    read_text_or_none,
    write_file_atomic,
)

PLAN_TTL_MS = 30 * 60 * 1000


def content_hash(text):
    if text is None:
        return None
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _read_current_content(file_path):
    try:
        return read_text(file_path)
    except FileNotFoundError:
        return None


def connection_snapshot(connection, api_key):
    payload = {
        "providerId": connection.get("providerId"),
        "label": connection.get("label"),
        "protocol": connection.get("protocol"),
        "baseUrl": connection.get("baseUrl"),
        "headers": connection.get("headers") or {},
        "discoverPath": connection.get("discoverPath") or "",
        "keyEnv": connection.get("keyEnv") or "",
        "apiKey": api_key or "",
        "models": connection.get("models") or [],
        "overrides": connection.get("overrides") or {},
    }
    return js_json_dumps(payload)


def _which_sync(command, env=None):
    env = os.environ if env is None else env
    path_value = env.get("PATH") or env.get("Path") or ""
    dirs = [part for part in path_value.split(os.pathsep) if part]
    if platform_name() == "win32":
        exts = [part for part in (env.get("PATHEXT") or ".EXE;.CMD;.BAT;.COM").split(";") if part]
    else:
        exts = [""]
    for directory in dirs:
        for ext in exts:
            candidate = os.path.join(directory, f"{command}{ext}")
            try:
                if os.path.exists(candidate) and os.path.isfile(candidate):
                    return candidate
            except OSError:
                pass
    return None


def display_path(file_path, home):
    if not file_path:
        return ""
    if is_path_inside(file_path, home):
        rel = os.path.relpath(os.path.abspath(file_path), os.path.abspath(home))
        if rel and rel != ".":
            return f"~{os.sep}{rel}"
        return "~"
    return file_path


def target_summaries(home, env, paths):
    ctx = {
        "home": home,
        "env": env,
        "configPaths": paths,
        "options": {},
        "pathExists": lambda p: os.path.exists(p),
        "which": lambda cmd: _which_sync(cmd, env),
        "readFile": lambda p: read_text_or_none(p),
    }
    summaries = []
    for adapter in adapters:
        try:
            detected = adapter["detect"](ctx)
        except Exception as error:  # noqa: BLE001
            detected = {"path": "", "exists": False, "installed": False, "error": str(error)}
        summary = {
            "id": adapter["id"],
            "name": adapter["name"],
            "short": adapter["short"],
            "mark": adapter["mark"],
            "description": adapter["description"],
            "homepage": adapter["homepage"],
            "compatibleProtocols": adapter["compatibleProtocols"],
            "protocolLabels": [
                (PROTOCOLS.get(p) or {}).get("label") or p for p in adapter["compatibleProtocols"]
            ],
            "keyModes": adapter["keyModes"],
            "keyModeLabels": adapter["keyModeLabels"],
            "hint": adapter["hint"],
            "defaults": default_target_options(adapter["id"]),
        }
        summary.update(detected)
        summary["displayPath"] = display_path(detected.get("path"), home)
        summaries.append(summary)
    return summaries


def sanitize_options(adapter_id, options=None):
    base = default_target_options(adapter_id)
    if isinstance(options, dict):
        base.update(options)
    key_modes = key_modes_for(adapter_id)
    key_mode = base.get("keyMode")
    if key_mode not in key_modes:
        key_mode = "none" if key_mode == "env" and "none" in key_modes else key_modes[0]
    raw_config_path = base.get("configPath")
    config_path = (
        os.path.abspath(raw_config_path.strip())
        if isinstance(raw_config_path, str) and raw_config_path.strip()
        else None
    )
    return {"keyMode": key_mode, "configPath": config_path}


class Planner:
    def __init__(self, home, env, data_dir, store, vault):
        self.home = home
        self.env = env
        self.data_dir = data_dir
        self.store = store
        self.vault = vault
        self.paths = config_paths(home, env)
        self.plans = {}
        self._lock = threading.RLock()

    def list_targets(self):
        return target_summaries(self.home, self.env, self.paths)

    def _entry_for(self, connection, model_ids, reasoning_mode="follow", capability_modes=None) -> dict[str, Any] | None:
        wanted = set(model_ids)
        models = []
        overrides = connection.get("overrides") or {}
        for model in connection.get("models") or []:
            if model.get("id") not in wanted:
                continue
            effective = apply_overrides(model, overrides.get(model.get("id")))
            effective = apply_capability_modes(effective, capability_modes or {})
            effective = apply_reasoning_mode(effective, reasoning_mode)
            models.append(effective)
        if not models:
            return None
        provider_id = connection.get("providerId")
        return {
            "connection": connection,
            "providerId": provider_id,
            "models": models,
            "apiKey": self.vault.resolve(connection, self.env),
            "envVar": env_var_name({"providerId": provider_id, "envVar": connection.get("keyEnv")}),
        }

    def validate_selections(self, body):
        reasoning_mode = normalize_reasoning_mode(body.get("reasoningMode"))
        capability_modes = normalize_capability_modes(body.get("capabilityModes"))
        selections = body.get("selections") if isinstance(body.get("selections"), list) else []
        if not selections:
            raise UserError("请先选择至少一个提供商和模型。", code="no_selection")
        entries = []
        for selection in selections:
            connection_id = selection.get("connectionId") if isinstance(selection, dict) else None
            connection = self.store.connection(connection_id)
            if not connection:
                raise UserError(f"提供商不存在：{js_str(connection_id)}", code="unknown_connection")
            if not isinstance(connection.get("models"), list) or not connection["models"]:
                raise UserError(f"提供商「{connection.get('label')}」还没有发现模型。", code="no_models")
            raw_ids = selection.get("modelIds") if isinstance(selection, dict) else None
            ids = []
            if isinstance(raw_ids, list):
                for item in raw_ids:
                    if item not in ids:
                        ids.append(item)
            if not ids:
                continue
            entry = self._entry_for(connection, ids, reasoning_mode, capability_modes)
            if not entry:
                raise UserError(f"模型不属于提供商「{connection.get('label')}」。", code="unknown_model")
            if any(model.get("type") != "chat" for model in entry["models"]):
                raise UserError("只能把对话模型写入智能体配置。", code="non_chat_model")
            entries.append(entry)
        if not entries:
            raise UserError("请至少勾选一个模型。", code="no_models")
        seen = set()
        for entry in entries:
            if entry["providerId"] in seen:
                raise UserError(f"提供商标识重复：{entry['providerId']}，请在设计连接时修改。", code="duplicate_provider")
            seen.add(entry["providerId"])
        return {"entries": entries}

    def create_plan(self, body):
        entries = self.validate_selections(body)["entries"]
        reasoning_mode = normalize_reasoning_mode(body.get("reasoningMode"))
        requested_targets = body.get("targets") if isinstance(body.get("targets"), list) else []
        if not requested_targets:
            raise UserError("请选择至少一个目标智能体。", code="no_targets")
        preferences = self.store.get().get("preferences") or {}
        limits_input = body.get("limits") if "limits" in body else preferences.get("limits")
        limits = normalize_limits(limits_input)
        plan_id = str(uuid.uuid4())
        created_at = now_iso()
        created_at_ms = int(time.time() * 1000)
        expires_at = iso_from_epoch_ms(created_at_ms + PLAN_TTL_MS)
        targets = []
        files = []
        header_ownership = {}
        source_fingerprint = {
            entry["connection"]["id"]: content_hash(connection_snapshot(entry["connection"], entry["apiKey"]))
            for entry in entries
        }
        used_paths = {}

        for requested in requested_targets:
            if not isinstance(requested, dict):
                continue
            adapter = get_adapter(requested.get("id"))
            if not adapter:
                continue
            enabled = requested.get("enabled") is not False
            if not enabled:
                targets.append(
                    {"id": adapter["id"], "name": adapter["name"], "enabled": False, "ok": True, "files": [], "warnings": []}
                )
                continue
            options = sanitize_options(adapter["id"], requested.get("options"))
            try:
                if options["configPath"]:
                    options["configPath"] = validate_config_path(
                        options["configPath"],
                        self.home,
                        allowed_basenames(adapter["id"]),
                    )
            except Exception as error:  # noqa: BLE001
                targets.append(
                    {
                        "id": adapter["id"],
                        "name": adapter["name"],
                        "enabled": True,
                        "ok": False,
                        "error": str(error),
                        "files": [],
                        "warnings": [],
                    }
                )
                continue

            compatible = [
                entry for entry in entries if entry["connection"]["protocol"] in adapter["compatibleProtocols"]
            ]
            skipped = []
            for entry in entries:
                if entry["connection"]["protocol"] in adapter["compatibleProtocols"]:
                    continue
                protocol = entry["connection"]["protocol"]
                protocol_label = (PROTOCOLS.get(protocol) or {}).get("label") or protocol
                supported = " / ".join(
                    (PROTOCOLS.get(p) or {}).get("short") or p for p in adapter["compatibleProtocols"]
                )
                skipped.append(
                    {
                        "connectionId": entry["connection"]["id"],
                        "label": entry["connection"]["label"],
                        "protocol": protocol,
                        "reason": f"{protocol_label} 不兼容 {adapter['name']}（仅支持 {supported}）",
                    }
                )
            if not compatible:
                accepted = "、".join(
                    (PROTOCOLS.get(p) or {}).get("label") or p for p in adapter["compatibleProtocols"]
                )
                targets.append(
                    {
                        "id": adapter["id"],
                        "name": adapter["name"],
                        "enabled": True,
                        "ok": False,
                        "error": f"{len(entries)} 个已选提供商都不兼容：{adapter['name']} 仅接受 {accepted}。",
                        "files": [],
                        "warnings": [],
                        "skipped": skipped,
                    }
                )
                continue

            target_entries = []
            for entry in compatible:
                copied = dict(entry)
                copied["models"] = list(entry["models"])
                target_entries.append(copied)
            header_ownership[adapter["id"]] = {}
            for entry in target_entries:
                headers = entry["connection"].get("headers")
                header_ownership[adapter["id"]][entry["providerId"]] = js_keys(headers) if isinstance(headers, dict) else []

            read_cache = {}

            def read_file_cached(file_path, cache=read_cache):
                if file_path in cache:
                    return cache[file_path]
                value = read_text_or_none(file_path)
                cache[file_path] = value
                return value

            include_costs_raw = (
                body.get("includeCosts")
                if "includeCosts" in body and body.get("includeCosts") is not None
                else (self.store.get().get("settings") or {}).get("includeCosts")
            )
            ctx = {
                "home": self.home,
                "env": self.env,
                "configPaths": self.paths,
                "pathExists": lambda p: os.path.exists(p),
                "which": lambda cmd: _which_sync(cmd, self.env),
                "readFile": read_file_cached,
                "entries": target_entries,
                "managedHeaders": (self.store.get().get("headerOwnership") or {}).get(adapter["id"]) or {},
                "options": options,
                "limits": limits,
                "reasoningMode": reasoning_mode,
                "includeCosts": js_truthy(include_costs_raw),
            }

            try:
                built = adapter["build"](ctx)
            except Exception as error:  # noqa: BLE001
                targets.append(
                    {
                        "id": adapter["id"],
                        "name": adapter["name"],
                        "enabled": True,
                        "ok": False,
                        "error": str(error),
                        "files": [],
                        "warnings": [],
                        "skipped": skipped,
                    }
                )
                continue

            target_files = []
            target_warnings = list(built.get("warnings") or [])
            for file in built.get("files") or []:
                file_path = file["path"]
                if not is_path_inside(file_path, self.home):
                    target_warnings.append(f"拒绝写入 {file_path}：路径不在用户目录内。")
                    continue
                if file_path in used_paths:
                    target_warnings.append(f"路径冲突：{file_path} 已被 {used_paths[file_path]} 使用。")
                    continue
                used_paths[file_path] = adapter["name"]
                existing = read_file_cached(file_path)
                keys = [e["apiKey"] for e in target_entries if e.get("apiKey")]
                existing_masked = mask_secret_text(existing or "", keys)
                masked = mask_secret_text(file["content"], keys)
                diff = unified_diff(
                    existing_masked,
                    masked,
                    old_label=display_path(file_path, self.home),
                    new_label="生成",
                )
                if not existing:
                    status = "new"
                elif existing == file["content"]:
                    status = "unchanged"
                else:
                    status = "update"
                warning_list = []
                for warning in [*(file.get("warnings") or []), *target_warnings]:
                    if warning not in warning_list:
                        warning_list.append(warning)
                record = {
                    "id": f"{adapter['id']}:{os.path.basename(file_path)}:{len(target_files)}",
                    "targetId": adapter["id"],
                    "targetName": adapter["name"],
                    "path": file_path,
                    "displayPath": display_path(file_path, self.home),
                    "format": file.get("format") or "text",
                    "status": status,
                    "exists": bool(existing),
                    "baselineHash": content_hash(existing),
                    "content": file["content"],
                    "contentMasked": masked,
                    "diff": diff,
                    "size": len(file["content"].encode("utf-8")),
                    "warnings": warning_list,
                    "notes": file.get("notes") or [],
                }
                target_files.append(record)
                files.append(record)
            targets.append(
                {
                    "id": adapter["id"],
                    "name": adapter["name"],
                    "enabled": True,
                    "ok": len(target_files) > 0,
                    "error": None if target_files else "没有可写入的文件",
                    "files": [f["id"] for f in target_files],
                    "warnings": list(dict.fromkeys(target_warnings)),
                    "skipped": skipped,
                }
            )

        if not any(t["enabled"] and t["ok"] and t["files"] for t in targets):
            raise UserError(
                "没有可生成的目标配置：请检查协议兼容性或路径设置。",
                code="no_writable_targets",
                details={"targets": targets},
            )

        summary = {
            "total": len(files),
            "new": sum(1 for f in files if f["status"] == "new"),
            "update": sum(1 for f in files if f["status"] == "update"),
            "unchanged": sum(1 for f in files if f["status"] == "unchanged"),
            "errors": sum(1 for t in targets if t["enabled"] and not t["ok"]),
        }
        public_files = [
            {key: value for key, value in file.items() if key not in ("content", "baselineHash")} for file in files
        ]
        plan = {
            "id": plan_id,
            "createdAt": created_at,
            "expiresAt": expires_at,
            "targets": targets,
            "files": public_files,
            "summary": summary,
            "home": self.home,
        }
        with self._lock:
            self.plans[plan_id] = {
                **plan,
                "files": files,
                "headerOwnership": header_ownership,
                "sourceFingerprint": source_fingerprint,
                "createdAtMs": created_at_ms,
                "consumedAt": None,
            }
            self._prune_plans()
        return plan

    def _prune_plans(self):
        cutoff = int(time.time() * 1000) - PLAN_TTL_MS
        for plan_id in list(self.plans.keys()):
            if self.plans[plan_id]["createdAtMs"] < cutoff:
                del self.plans[plan_id]

    def get_plan(self, plan_id):
        with self._lock:
            plan = self.plans.get(plan_id)
            if not plan:
                raise UserError("预览已过期，请重新生成。", code="plan_expired", status=410)
            if plan["createdAtMs"] + PLAN_TTL_MS < int(time.time() * 1000):
                del self.plans[plan_id]
                raise UserError("预览已过期，请重新生成。", code="plan_expired", status=410)
            return plan

    def reveal(self, plan_id, file_id):
        plan = self.get_plan(plan_id)
        file = next((f for f in plan["files"] if f["id"] == file_id), None)
        if not file:
            raise UserError("文件不存在。", code="unknown_file", status=404)
        return file

    def apply(self, plan_id, target_ids=None, backup=True):
        with self._lock:
            return self._apply(plan_id, target_ids, backup)

    def _apply(self, plan_id, target_ids=None, backup=True):
        plan = self.get_plan(plan_id)
        if plan.get("consumedAt"):
            raise UserError(
                "该预览已经应用过，请重新生成预览后再试。",
                code="plan_consumed",
                status=409,
            )
        for connection_id, expected in (plan.get("sourceFingerprint") or {}).items():
            connection = self.store.connection(connection_id)
            current = (
                content_hash(connection_snapshot(connection, self.vault.resolve(connection, self.env)))
                if connection
                else None
            )
            if not connection or current != expected:
                raise UserError(
                    "提供商配置在生成预览后已发生变化，请重新生成配置预览后再应用。",
                    code="plan_stale",
                    status=409,
                    details={"connectionId": connection_id},
                )
        allowed_targets = set(target_ids) if target_ids is not None else None
        selected_files = [
            file
            for file in plan["files"]
            if allowed_targets is None or file["targetId"] in allowed_targets
        ]
        for file in selected_files:
            try:
                current = _read_current_content(file["path"])
            except Exception as error:  # noqa: BLE001
                raise UserError(
                    f"无法检查文件 {file.get('displayPath') or file['path']}：{error}",
                    code="plan_stale",
                    status=409,
                ) from None
            if content_hash(current) != file["baselineHash"]:
                raise UserError(
                    f"文件在生成预览后已发生变化：{file.get('displayPath') or file['path']}。请重新生成配置预览后再应用。",
                    code="plan_stale",
                    status=409,
                    details={"fileId": file["id"], "path": file["path"]},
                )
        results = []
        backup_records = []
        for file in selected_files:
            if file["status"] == "unchanged":
                results.append({**file, "applied": False, "reason": "内容未变化"})
                continue
            try:
                backup_record = None
                if file.get("exists") and backup:
                    backup_record = self._backup_file(file, plan["id"])
                    backup_records.append(backup_record)
                write_file_atomic(file["path"], file["content"], mode=0o600)
                results.append({**file, "applied": True, "backup": backup_record, "reason": None})
            except Exception as error:  # noqa: BLE001
                results.append({**file, "applied": False, "error": str(error)})
        plan["consumedAt"] = now_iso()
        applied_targets = {result["targetId"] for result in results if result.get("applied")}
        if backup_records or applied_targets:
            def mutate(state):
                if backup_records:
                    state["backups"].extend(backup_records)
                    state["backups"] = state["backups"][-200:]
                if not isinstance(state.get("headerOwnership"), dict):
                    state["headerOwnership"] = {}
                for target_id in applied_targets:
                    if (plan.get("headerOwnership") or {}).get(target_id):
                        state["headerOwnership"][target_id] = plan["headerOwnership"][target_id]

            self.store.mutate(mutate)
            if backup_records:
                self._prune_backup_files()
        return {
            "planId": plan_id,
            "appliedAt": now_iso(),
            "results": [
                {
                    key: value
                    for key, value in result.items()
                    if key not in ("content", "contentMasked", "diff", "baselineHash")
                }
                for result in results
            ],
        }

    def _backup_file(self, file, plan_id):
        stamp = re.sub(r"[:.]", "-", now_iso())
        backup_id = str(uuid.uuid4())
        backup_dir = os.path.join(self.data_dir, "backups", f"{stamp}-{backup_id[:8]}")
        os.makedirs(backup_dir, exist_ok=True)
        backup_path = os.path.join(backup_dir, os.path.basename(file["path"]))
        shutil.copyfile(file["path"], backup_path)
        try:
            os.chmod(backup_path, 0o600)
        except OSError:
            pass
        info = os.stat(backup_path)
        return {
            "id": backup_id,
            "planId": plan_id,
            "targetId": file.get("targetId"),
            "targetName": file.get("targetName"),
            "originalPath": file["path"],
            "displayPath": file.get("displayPath"),
            "backupPath": backup_path,
            "createdAt": now_iso(),
            "size": info.st_size,
        }

    def _prune_backup_files(self):
        records = self.store.get().get("backups") or []
        root = os.path.join(self.data_dir, "backups")
        if not os.path.exists(root):
            return
        for directory in os.listdir(root):
            full = os.path.join(root, directory)
            try:
                if not os.path.isdir(full):
                    continue
                keep_dir = False
                for record in records[-200:]:
                    if is_path_inside(record.get("backupPath") or "", full):
                        keep_dir = True
                if not keep_dir:
                    for child in os.listdir(full):
                        try:
                            os.unlink(os.path.join(full, child))
                        except OSError:
                            pass
            except OSError:
                pass

    def restore_backup(self, backup_id):
        record = next((b for b in self.store.get().get("backups") or [] if b.get("id") == backup_id), None)
        if not record:
            raise UserError("备份不存在。", code="unknown_backup", status=404)
        if not is_path_inside(record.get("originalPath") or "", self.home):
            raise UserError("备份目标不在用户目录内，已拒绝恢复。", code="unsafe_path", status=403)
        backup_path = record.get("backupPath") or ""
        if not is_path_inside(backup_path, os.path.join(self.data_dir, "backups")):
            raise UserError("备份文件路径不在数据目录内，已拒绝恢复。", code="unsafe_path", status=403)
        if not os.path.isfile(backup_path):
            raise UserError("备份文件不存在或已被删除。", code="unknown_backup", status=404)
        content = read_text(backup_path)
        safety = None
        if os.path.exists(record["originalPath"]):
            file = {
                "path": record["originalPath"],
                "displayPath": display_path(record["originalPath"], self.home),
                "targetId": record.get("targetId"),
                "targetName": record.get("targetName"),
            }
            safety = self._backup_file(file, f"restore:{backup_id}")
        write_file_atomic(record["originalPath"], content, mode=0o600)

        def mutate(state):
            if safety:
                state["backups"].append(safety)
                state["backups"] = state["backups"][-200:]
            if isinstance(state.get("headerOwnership"), dict):
                state["headerOwnership"].pop(record.get("targetId"), None)

        self.store.mutate(mutate)
        return {"restored": record, "safety": safety}

    def list_backups(self, limit=50):
        return list(reversed(self.store.get().get("backups") or []))[:limit]

    def clear_backups(self):
        records = list(self.store.get().get("backups") or [])
        root = os.path.join(self.data_dir, "backups")
        for record in records:
            backup_path = record.get("backupPath")
            if not backup_path or not is_path_inside(backup_path, root):
                continue
            try:
                os.remove(backup_path)
            except OSError:
                pass
        try:
            for directory in os.listdir(root):
                full = os.path.join(root, directory)
                try:
                    if not os.path.isdir(full):
                        continue
                    if not os.listdir(full):
                        os.rmdir(full)
                except OSError:
                    pass
        except OSError:
            pass

        def mutate(state):
            state["backups"] = []

        self.store.mutate(mutate)
        return {"removed": len(records)}
