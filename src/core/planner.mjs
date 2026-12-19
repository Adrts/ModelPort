import { createHash, randomUUID } from "node:crypto";
import { copyFile, chmod, mkdir, rm, rmdir } from "node:fs/promises";
import {
  readFileSync,
  readdirSync,
  statSync,
  unlinkSync,
  existsSync,
} from "node:fs";
import path from "node:path";
import { adapters, getAdapter } from "./adapters/index.mjs";
import { PROTOCOLS, envVarName } from "./adapters/shared.mjs";
import { applyOverrides } from "./enrich.mjs";
import { applyCapabilityModes, normalizeCapabilityModes } from "./capability-modes.mjs";
import { applyReasoningMode, normalizeReasoningMode } from "./reasoning-mode.mjs";
import { normalizeLimits } from "./modelport-config.mjs";
import { configPaths, isPathInside, validateConfigPath } from "./paths.mjs";
import { allowedBasenames, defaultTargetOptions, keyModesFor } from "./targets.mjs";
import { unifiedDiff } from "./diff.mjs";
import { maskSecretText, nowIso, UserError, writeFileAtomic } from "./util.mjs";

const PLAN_TTL_MS = 30 * 60 * 1000;

function contentHash(text) {
  return text == null ? null : createHash("sha256").update(text, "utf8").digest("hex");
}

function readCurrentContent(filePath) {
  try {
    return readFileSync(filePath, "utf8");
  } catch (error) {
    if (error.code === "ENOENT") return null;
    throw error;
  }
}

function connectionSnapshot(connection, apiKey) {
  return JSON.stringify({
    providerId: connection.providerId,
    label: connection.label,
    protocol: connection.protocol,
    baseUrl: connection.baseUrl,
    headers: connection.headers || {},
    discoverPath: connection.discoverPath || "",
    keyEnv: connection.keyEnv || "",
    apiKey: apiKey || "",
    models: connection.models || [],
    overrides: connection.overrides || {},
  });
}

function whichSync(command, env = process.env) {
  const pathValue = env.PATH || env.Path || "";
  const dirs = pathValue.split(path.delimiter).filter(Boolean);
  const exts =
    process.platform === "win32"
      ? (env.PATHEXT || ".EXE;.CMD;.BAT;.COM").split(";").filter(Boolean)
      : [""];
  for (const dir of dirs) {
    for (const ext of exts) {
      const candidate = path.join(dir, `${command}${ext}`);
      try {
        if (existsSync(candidate) && statSync(candidate).isFile()) return candidate;
      } catch {
        /* keep looking */
      }
    }
  }
  return null;
}

function displayPath(file, home) {
  if (!file) return "";
  if (isPathInside(file, home)) {
    const rel = path.relative(home, file);
    return rel ? `~${path.sep}${rel}` : "~";
  }
  return file;
}

export function targetSummaries({ home, env, configPaths: paths }) {
  const ctx = {
    home,
    env,
    configPaths: paths,
    options: {},
    pathExists: (p) => existsSync(p),
    which: (cmd) => whichSync(cmd, env),
    readFile: (p) => {
      try {
        return readFileSync(p, "utf8");
      } catch {
        return null;
      }
    },
  };
  return adapters.map((adapter) => {
    let detected;
    try {
      detected = adapter.detect(ctx);
    } catch (error) {
      detected = { path: "", exists: false, installed: false, error: error.message };
    }
    return {
      id: adapter.id,
      name: adapter.name,
      short: adapter.short,
      mark: adapter.mark,
      description: adapter.description,
      homepage: adapter.homepage,
      compatibleProtocols: adapter.compatibleProtocols,
      protocolLabels: adapter.compatibleProtocols.map((p) => PROTOCOLS[p]?.label || p),
      keyModes: adapter.keyModes,
      keyModeLabels: adapter.keyModeLabels,
      hint: adapter.hint,
      defaults: defaultTargetOptions(adapter.id),
      ...detected,
      displayPath: displayPath(detected.path, home),
    };
  });
}

function sanitizeOptions(adapterId, options = {}) {
  const base = { ...defaultTargetOptions(adapterId), ...(options || {}) };
  const keyModes = keyModesFor(adapterId);
  let keyMode = base.keyMode;
  if (!keyModes.includes(keyMode)) {
    // 目标不支持环境变量引用时绝不静默升级为明文：优先回退到“不写密钥”。
    keyMode = keyMode === "env" && keyModes.includes("none") ? "none" : keyModes[0];
  }
  return {
    keyMode,
    configPath: typeof base.configPath === "string" && base.configPath.trim() ? path.resolve(base.configPath.trim()) : null,
  };
}

export class Planner {
  constructor({ home, env, dataDir, store, vault }) {
    this.home = home;
    this.env = env;
    this.dataDir = dataDir;
    this.store = store;
    this.vault = vault;
    this.paths = configPaths(home, env);
    this.plans = new Map();
  }

  listTargets() {
    return targetSummaries({ home: this.home, env: this.env, configPaths: this.paths });
  }

  #entryFor(connection, modelIds, reasoningMode = "follow", capabilityModes = {}) {
    const wanted = new Set(modelIds);
    const models = (connection.models || [])
      .filter((m) => wanted.has(m.id))
      .map((model) =>
        applyReasoningMode(
          applyCapabilityModes(applyOverrides(model, connection.overrides?.[model.id]), capabilityModes),
          reasoningMode,
        ),
      );
    if (!models.length) return null;
    const providerId = connection.providerId;
    return {
      connection,
      providerId,
      models,
      apiKey: this.vault.resolve(connection, this.env),
      envVar: envVarName({ providerId, envVar: connection.keyEnv }),
    };
  }

  validateSelections(body) {
    const reasoningMode = normalizeReasoningMode(body.reasoningMode);
    const capabilityModes = normalizeCapabilityModes(body.capabilityModes);
    const selections = Array.isArray(body.selections) ? body.selections : [];
    if (!selections.length) throw new UserError("请先选择至少一个提供商和模型。", { code: "no_selection" });
    const entries = [];
    for (const selection of selections) {
      const connection = this.store.connection(selection.connectionId);
      if (!connection) throw new UserError(`提供商不存在：${selection.connectionId}`, { code: "unknown_connection" });
      if (!Array.isArray(connection.models) || !connection.models.length) {
        throw new UserError(`提供商「${connection.label}」还没有发现模型。`, { code: "no_models" });
      }
      const ids = Array.isArray(selection.modelIds) ? [...new Set(selection.modelIds)] : [];
      if (!ids.length) continue;
      const entry = this.#entryFor(connection, ids, reasoningMode, capabilityModes);
      if (!entry) throw new UserError(`模型不属于提供商「${connection.label}」。`, { code: "unknown_model" });
      if (entry.models.some((m) => m.type !== "chat")) {
        throw new UserError("只能把对话模型写入智能体配置。", { code: "non_chat_model" });
      }
      entries.push(entry);
    }
    if (!entries.length) throw new UserError("请至少勾选一个模型。", { code: "no_models" });
    const seen = new Set();
    for (const entry of entries) {
      if (seen.has(entry.providerId)) {
        throw new UserError(`提供商标识重复：${entry.providerId}，请在设计连接时修改。`, { code: "duplicate_provider" });
      }
      seen.add(entry.providerId);
    }
    return { entries };
  }

  async createPlan(body) {
    const { entries } = this.validateSelections(body);
    const reasoningMode = normalizeReasoningMode(body.reasoningMode);
    const requestedTargets = Array.isArray(body.targets) ? body.targets : [];
    if (!requestedTargets.length) throw new UserError("请选择至少一个目标智能体。", { code: "no_targets" });
    const limits = normalizeLimits(body.limits !== undefined ? body.limits : this.store.get().preferences?.limits);
    const planId = randomUUID();
    const createdAt = nowIso();
    const targets = [];
    const files = [];
    const headerOwnership = {};
    const sourceFingerprint = Object.fromEntries(
      entries.map((entry) => [
        entry.connection.id,
        contentHash(connectionSnapshot(entry.connection, entry.apiKey)),
      ]),
    );
    const usedPaths = new Map();

    for (const requested of requestedTargets) {
      const adapter = getAdapter(requested.id);
      if (!adapter) continue;
      const enabled = requested.enabled !== false;
      if (!enabled) {
        targets.push({ id: adapter.id, name: adapter.name, enabled: false, ok: true, files: [], warnings: [] });
        continue;
      }
      const options = sanitizeOptions(adapter.id, requested.options);
      try {
        if (options.configPath) {
          options.configPath = await validateConfigPath(
            options.configPath,
            this.home,
            allowedBasenames(adapter.id),
          );
        }
      } catch (error) {
        targets.push({
          id: adapter.id,
          name: adapter.name,
          enabled: true,
          ok: false,
          error: error.message,
          files: [],
          warnings: [],
        });
        continue;
      }

      const compatible = entries.filter((entry) => adapter.compatibleProtocols.includes(entry.connection.protocol));
      const skipped = entries
        .filter((entry) => !adapter.compatibleProtocols.includes(entry.connection.protocol))
        .map((entry) => ({
          connectionId: entry.connection.id,
          label: entry.connection.label,
          protocol: entry.connection.protocol,
          reason: `${PROTOCOLS[entry.connection.protocol]?.label || entry.connection.protocol} 不兼容 ${adapter.name}（仅支持 ${adapter.compatibleProtocols.map((p) => PROTOCOLS[p]?.short || p).join(" / ")}）`,
        }));
      if (!compatible.length) {
        targets.push({
          id: adapter.id,
          name: adapter.name,
          enabled: true,
          ok: false,
          error: `${entries.length} 个已选提供商都不兼容：${adapter.name} 仅接受 ${adapter.compatibleProtocols.map((p) => PROTOCOLS[p]?.label || p).join("、")}。`,
          files: [],
          warnings: [],
          skipped,
        });
        continue;
      }

      const targetEntries = compatible.map((entry) => ({ ...entry, models: [...entry.models] }));
      headerOwnership[adapter.id] = Object.fromEntries(
        targetEntries.map((entry) => [entry.providerId, Object.keys(entry.connection.headers || {})]),
      );

      const readCache = new Map();
      const ctx = {
        home: this.home,
        env: this.env,
        configPaths: this.paths,
        pathExists: (p) => existsSync(p),
        which: (cmd) => whichSync(cmd, this.env),
        readFile: (p) => {
          if (readCache.has(p)) return readCache.get(p);
          let value = null;
          try {
            value = readFileSync(p, "utf8");
          } catch {
            value = null;
          }
          readCache.set(p, value);
          return value;
        },
        entries: targetEntries,
        managedHeaders: this.store.get().headerOwnership?.[adapter.id] || {},
        options,
        limits,
        reasoningMode,
        includeCosts: Boolean(body.includeCosts ?? this.store.get().settings.includeCosts),
      };

      let built;
      try {
        built = adapter.build(ctx);
      } catch (error) {
        targets.push({
          id: adapter.id,
          name: adapter.name,
          enabled: true,
          ok: false,
          error: error.message,
          files: [],
          warnings: [],
          skipped,
        });
        continue;
      }

      const targetFiles = [];
      const targetWarnings = [...(built.warnings || [])];
      for (const file of built.files) {
        if (!isPathInside(file.path, this.home)) {
          targetWarnings.push(`拒绝写入 ${file.path}：路径不在用户目录内。`);
          continue;
        }
        if (usedPaths.has(file.path)) {
          targetWarnings.push(`路径冲突：${file.path} 已被 ${usedPaths.get(file.path)} 使用。`);
          continue;
        }
        usedPaths.set(file.path, adapter.name);
        const existing = ctx.readFile(file.path);
        const keys = targetEntries.map((e) => e.apiKey).filter(Boolean);
        const existingMasked = maskSecretText(existing || "", keys);
        const masked = maskSecretText(file.content, keys);
        const diff = unifiedDiff(existingMasked, masked, {
          oldLabel: displayPath(file.path, this.home),
          newLabel: "生成",
        });
        const status = !existing ? "new" : existing === file.content ? "unchanged" : "update";
        const record = {
          id: `${adapter.id}:${path.basename(file.path)}:${targetFiles.length}`,
          targetId: adapter.id,
          targetName: adapter.name,
          path: file.path,
          displayPath: displayPath(file.path, this.home),
          format: file.format || "text",
          status,
          exists: Boolean(existing),
          baselineHash: contentHash(existing),
          content: file.content,
          contentMasked: masked,
          diff,
          size: Buffer.byteLength(file.content, "utf8"),
          warnings: [...new Set([...(file.warnings || []), ...targetWarnings])],
          notes: file.notes || [],
        };
        targetFiles.push(record);
        files.push(record);
      }
      targets.push({
        id: adapter.id,
        name: adapter.name,
        enabled: true,
        ok: targetFiles.length > 0,
        error: targetFiles.length ? null : "没有可写入的文件",
        files: targetFiles.map((f) => f.id),
        warnings: [...new Set(targetWarnings)],
        skipped,
      });
    }

    if (!targets.some((t) => t.enabled && t.ok && t.files.length)) {
      throw new UserError("没有可生成的目标配置：请检查协议兼容性或路径设置。", {
        code: "no_writable_targets",
        details: { targets },
      });
    }

    const summary = {
      total: files.length,
      new: files.filter((f) => f.status === "new").length,
      update: files.filter((f) => f.status === "update").length,
      unchanged: files.filter((f) => f.status === "unchanged").length,
      errors: targets.filter((t) => t.enabled && !t.ok).length,
    };
    const plan = {
      id: planId,
      createdAt,
      expiresAt: new Date(Date.now() + PLAN_TTL_MS).toISOString(),
      targets,
      files: files.map(({ content, baselineHash, ...rest }) => rest),
      summary,
      home: this.home,
    };
    this.plans.set(planId, {
      ...plan,
      files,
      headerOwnership,
      sourceFingerprint,
      createdAtMs: Date.now(),
      consumedAt: null,
    });
    this.#prunePlans();
    return plan;
  }

  #prunePlans() {
    const cutoff = Date.now() - PLAN_TTL_MS;
    for (const [id, plan] of this.plans) {
      if (plan.createdAtMs < cutoff) this.plans.delete(id);
    }
  }

  getPlan(planId) {
    const plan = this.plans.get(planId);
    if (!plan) throw new UserError("预览已过期，请重新生成。", { code: "plan_expired", status: 410 });
    if (plan.createdAtMs + PLAN_TTL_MS < Date.now()) {
      this.plans.delete(planId);
      throw new UserError("预览已过期，请重新生成。", { code: "plan_expired", status: 410 });
    }
    return plan;
  }

  reveal(planId, fileId) {
    const plan = this.getPlan(planId);
    const file = plan.files.find((f) => f.id === fileId);
    if (!file) throw new UserError("文件不存在。", { code: "unknown_file", status: 404 });
    return file;
  }

  async apply(planId, { targetIds = null, backup = true } = {}) {
    const plan = this.getPlan(planId);
    if (plan.consumedAt) {
      throw new UserError("该预览已经应用过，请重新生成预览后再试。", {
        code: "plan_consumed",
        status: 409,
      });
    }
    for (const [connectionId, expected] of Object.entries(plan.sourceFingerprint || {})) {
      const connection = this.store.connection(connectionId);
      const current = connection && contentHash(connectionSnapshot(connection, this.vault.resolve(connection, this.env)));
      if (!connection || current !== expected) {
        throw new UserError("提供商配置在生成预览后已发生变化，请重新生成配置预览后再应用。", {
          code: "plan_stale",
          status: 409,
          details: { connectionId },
        });
      }
    }
    const allowedTargets = targetIds ? new Set(targetIds) : null;
    const selectedFiles = plan.files.filter((file) => !allowedTargets || allowedTargets.has(file.targetId));
    // Preflight every selected file before touching any of them, so a stale
    // file cannot leave a half-applied set of configs behind.
    for (const file of selectedFiles) {
      let current;
      try {
        current = readCurrentContent(file.path);
      } catch (error) {
        throw new UserError(`无法检查文件 ${file.displayPath || file.path}：${error.message}`, {
          code: "plan_stale",
          status: 409,
        });
      }
      if (contentHash(current) !== file.baselineHash) {
        throw new UserError(`文件在生成预览后已发生变化：${file.displayPath || file.path}。请重新生成配置预览后再应用。`, {
          code: "plan_stale",
          status: 409,
          details: { fileId: file.id, path: file.path },
        });
      }
    }
    const results = [];
    const backupRecords = [];
    for (const file of selectedFiles) {
      if (file.status === "unchanged") {
        results.push({ ...file, applied: false, reason: "内容未变化" });
        continue;
      }
      try {
        let backupRecord = null;
        if (file.exists && backup) {
          backupRecord = await this.#backupFile(file, plan.id);
          backupRecords.push(backupRecord);
        }
        await writeFileAtomic(file.path, file.content, { mode: 0o600 });
        results.push({ ...file, applied: true, backup: backupRecord, reason: null });
      } catch (error) {
        results.push({ ...file, applied: false, error: error.message });
      }
    }
    plan.consumedAt = nowIso();
    const appliedTargets = new Set(results.filter((result) => result.applied).map((result) => result.targetId));
    if (backupRecords.length || appliedTargets.size) {
      await this.store.mutate((state) => {
        if (backupRecords.length) {
          state.backups.push(...backupRecords);
          state.backups = state.backups.slice(-200);
        }
        if (!state.headerOwnership || typeof state.headerOwnership !== "object") state.headerOwnership = {};
        for (const targetId of appliedTargets) {
          if (plan.headerOwnership?.[targetId]) state.headerOwnership[targetId] = plan.headerOwnership[targetId];
        }
      });
      if (backupRecords.length) this.#pruneBackupFiles();
    }
    return {
      planId,
      appliedAt: nowIso(),
      results: results.map(({ content, contentMasked, diff, baselineHash, ...rest }) => rest),
    };
  }

  async #backupFile(file, planId) {
    const stamp = new Date().toISOString().replace(/[:.]/g, "-");
    const id = randomUUID();
    const backupDir = path.join(this.dataDir, "backups", `${stamp}-${id.slice(0, 8)}`);
    await mkdir(backupDir, { recursive: true });
    const backupPath = path.join(backupDir, path.basename(file.path));
    await copyFile(file.path, backupPath);
    try {
      await chmod(backupPath, 0o600);
    } catch {
      /* Windows ignores POSIX modes */
    }
    const info = statSync(backupPath);
    return {
      id,
      planId,
      targetId: file.targetId,
      targetName: file.targetName,
      originalPath: file.path,
      displayPath: file.displayPath,
      backupPath,
      createdAt: nowIso(),
      size: info.size,
    };
  }

  #pruneBackupFiles() {
    const records = this.store.get().backups;
    const root = path.join(this.dataDir, "backups");
    if (!existsSync(root)) return;
    for (const dir of readdirSync(root)) {
      const full = path.join(root, dir);
      try {
        if (!statSync(full).isDirectory()) continue;
        let keepDir = false;
        for (const record of records.slice(-200)) {
          if (isPathInside(record.backupPath, full)) keepDir = true;
        }
        if (!keepDir) {
          for (const child of readdirSync(full)) {
            try {
              unlinkSync(path.join(full, child));
            } catch {
              /* ignore */
            }
          }
        }
      } catch {
        /* ignore */
      }
    }
  }

  async restoreBackup(backupId) {
    const record = this.store.get().backups.find((b) => b.id === backupId);
    if (!record) throw new UserError("备份不存在。", { code: "unknown_backup", status: 404 });
    if (!isPathInside(record.originalPath, this.home)) {
      throw new UserError("备份目标不在用户目录内，已拒绝恢复。", { code: "unsafe_path", status: 403 });
    }
    const content = await readFileSync(record.backupPath, "utf8");
    let safety = null;
    if (existsSync(record.originalPath)) {
      const file = {
        path: record.originalPath,
        displayPath: displayPath(record.originalPath, this.home),
        targetId: record.targetId,
        targetName: record.targetName,
      };
      safety = await this.#backupFile(file, `restore:${backupId}`);
    }
    await writeFileAtomic(record.originalPath, content, { mode: 0o600 });
    await this.store.mutate((state) => {
      if (safety) {
        state.backups.push(safety);
        state.backups = state.backups.slice(-200);
      }
      // The restored content may contain arbitrary headers; stop treating the
      // previous ModelPort-owned header names as removable until the next apply.
      if (state.headerOwnership && typeof state.headerOwnership === "object") {
        delete state.headerOwnership[record.targetId];
      }
    });
    return { restored: record, safety };
  }

  listBackups(limit = 50) {
    return [...this.store.get().backups].reverse().slice(0, limit);
  }

  /** Delete every backup file on disk and drop all backup records. */
  async clearBackups() {
    const records = [...this.store.get().backups];
    const root = path.join(this.dataDir, "backups");
    for (const record of records) {
      // Defense in depth: never delete outside the backups directory.
      if (!record.backupPath || !isPathInside(record.backupPath, root)) continue;
      try {
        await rm(record.backupPath, { force: true });
      } catch {
        /* keep clearing the rest */
      }
    }
    try {
      for (const dir of readdirSync(root)) {
        const full = path.join(root, dir);
        try {
          if (!statSync(full).isDirectory()) continue;
          if (!readdirSync(full).length) await rmdir(full);
        } catch {
          /* ignore */
        }
      }
    } catch {
      /* no backups directory */
    }
    await this.store.mutate((state) => {
      state.backups = [];
    });
    return { removed: records.length };
  }
}
