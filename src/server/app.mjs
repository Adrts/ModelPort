import { createServer } from "node:http";
import { randomBytes, timingSafeEqual } from "node:crypto";
import { readFileSync } from "node:fs";
import { mkdir, readFile, rename, stat } from "node:fs/promises";
import path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import { applyOverrides, validateOverrides } from "../core/enrich.mjs";
import { scanExistingConfigs } from "../core/importers.mjs";
import {
  configFromState,
  configPaths as configFilePaths,
  ensureSchemaFile,
  normalizePreferences,
  parseConfigText,
  readConfig,
  SCHEMA_FILENAME,
  stateFromConfig,
  writeConfig,
} from "../core/modelport-config.mjs";
import { configPaths, resolveDataDir, resolveHome } from "../core/paths.mjs";
import { Planner, targetSummaries } from "../core/planner.mjs";
import { Store } from "../core/store.mjs";
import { Vault } from "../core/vault.mjs";
import { normalizeBaseUrl, nowIso, slugify, UserError } from "../core/util.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const PUBLIC_DIR = path.join(ROOT, "src", "web");
const BUNDLED_DIR = path.join(ROOT, "src", "resources");
const APP_NAME = "ModelPort";
const APP_VERSION = JSON.parse(readFileSync(path.join(ROOT, "package.json"), "utf8")).version || "0.0.0";
const PROTOCOLS = new Set(["openai-chat", "openai-responses", "anthropic"]);
const RESERVED_PROVIDER_IDS = new Set([
  "openai",
  "ollama",
  "lmstudio",
  "amazon-bedrock",
  "amazon-bedrock-runtime",
  "gcp",
]);
const MAX_BODY = 8 * 1024 * 1024;
const IMPORT_CACHE_MS = 10 * 60 * 1000;

function json(res, status, payload) {
  const body = JSON.stringify(payload);
  res.writeHead(status, {
    "content-type": "application/json; charset=utf-8",
    "content-length": Buffer.byteLength(body),
    "cache-control": "no-store",
    "x-content-type-options": "nosniff",
  });
  res.end(body);
}

function errorResponse(res, error) {
  const status = error instanceof UserError ? error.status : 500;
  const payload = {
    error: {
      message: error.message || "服务器内部错误",
      code: error.code || "internal_error",
      ...(error.details ? { details: error.details } : {}),
    },
  };
  if (status >= 500) console.error(`[error] ${error.stack || error.message}`);
  json(res, status, payload);
}

async function readBody(req) {
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > MAX_BODY) throw new UserError("请求体过大。", { code: "body_too_large", status: 413 });
    chunks.push(chunk);
  }
  if (!chunks.length) return {};
  try {
    return JSON.parse(Buffer.concat(chunks).toString("utf8"));
  } catch {
    throw new UserError("请求体不是合法 JSON。", { code: "invalid_json" });
  }
}

function safeEqual(a, b) {
  const aa = Buffer.from(String(a));
  const bb = Buffer.from(String(b));
  if (aa.length !== bb.length) return false;
  return timingSafeEqual(aa, bb);
}

function validateProtocol(value) {
  if (!PROTOCOLS.has(value)) throw new UserError("不支持的协议类型。", { code: "invalid_protocol" });
  return value;
}

function validateProviderId(value, taken) {
  let id = slugify(value, "provider");
  if (RESERVED_PROVIDER_IDS.has(id)) id = `${id}-custom`;
  if (!/^[a-z0-9][a-z0-9-]{0,47}$/.test(id)) throw new UserError("提供商标识只能包含小写字母、数字和连字符。");
  let candidate = id;
  let n = 2;
  while (taken.has(candidate)) candidate = `${id}-${n++}`;
  return candidate;
}

function validateHeaders(input) {
  if (input == null) return {};
  if (typeof input !== "object" || Array.isArray(input)) throw new UserError("自定义请求头必须是对象。");
  const out = {};
  for (const [key, value] of Object.entries(input)) {
    if (!/^[A-Za-z0-9!#$%&'*+.^_`|~-]+$/.test(key)) throw new UserError(`非法请求头名称：${key}`);
    if (typeof value !== "string" || value.length > 1000) throw new UserError(`请求头 ${key} 的值必须是字符串。`);
    out[key] = value;
  }
  return out;
}

function validateKeyEnv(value) {
  if (!value) return "";
  if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(value)) throw new UserError("环境变量名不合法。");
  return value;
}

function normalizeConnectionInput(body, { isCreate }) {
  const label = String(body.label ?? "").trim();
  if (isCreate && !label) throw new UserError("请填写提供商名称。");
  if (label.length > 80) throw new UserError("提供商名称过长。");
  const protocol = validateProtocol(body.protocol);
  const baseUrl = normalizeBaseUrl(body.baseUrl);
  if (!baseUrl) throw new UserError("请填写提供商 Base URL。");
  const headers = validateHeaders(body.headers);
  const discoverPath = typeof body.discoverPath === "string" ? body.discoverPath.trim() : "";
  if (discoverPath && !/^https?:\/\//i.test(discoverPath) && !discoverPath.startsWith("/")) {
    throw new UserError("发现路径必须以 / 开头，或是一个完整 URL。");
  }
  return {
    label,
    protocol,
    baseUrl,
    headers,
    discoverPath,
    keyEnv: validateKeyEnv(body.keyEnv),
    requestedProviderId: body.providerId ? slugify(body.providerId) : "",
  };
}

function serializeConnection(connection, vault, env = process.env) {
  const overrides = connection.overrides || {};
  const models = (connection.models || []).map((model) => applyOverrides(model, overrides[model.id]));
  const envKey = connection.keyEnv ? env[connection.keyEnv] || "" : "";
  const stored = vault.has(connection.id);
  return {
    id: connection.id,
    label: connection.label,
    providerId: connection.providerId,
    protocol: connection.protocol,
    baseUrl: connection.baseUrl,
    headers: connection.headers || {},
    discoverPath: connection.discoverPath || "",
    keyEnv: connection.keyEnv || "",
    hasKey: stored || Boolean(envKey),
    keyHint: stored ? vault.hint(connection.id) : envKey ? `$${connection.keyEnv}` : "",
    source: connection.source || "manual",
    createdAt: connection.createdAt,
    updatedAt: connection.updatedAt,
    lastDiscovery: connection.lastDiscovery || null,
    overrides,
    models,
    modelCount: models.length,
  };
}

function connectionMatches(connection, candidate) {
  return (
    connection.protocol === candidate.protocol &&
    normalizeBaseUrl(connection.baseUrl).toLowerCase() === normalizeBaseUrl(candidate.baseUrl).toLowerCase()
  );
}

async function staticFile(res, file, contentType, { noStore = false } = {}) {
  try {
    const info = await stat(file);
    if (!info.isFile()) throw Object.assign(new Error("not found"), { code: "ENOENT" });
    const body = await readFile(file);
    res.writeHead(200, {
      "content-type": contentType,
      "content-length": body.length,
      "cache-control": noStore ? "no-store" : "no-cache",
      "x-content-type-options": "nosniff",
      "x-frame-options": "DENY",
      "content-security-policy": "frame-ancestors 'none'",
      "referrer-policy": "no-referrer",
    });
    res.end(body);
  } catch {
    res.writeHead(404, { "content-type": "text/plain; charset=utf-8" });
    res.end("Not found");
  }
}

export async function startServer({ port = 3789, open = false, host = "127.0.0.1" } = {}) {
  const env = process.env;
  const home = resolveHome(env);
  const dataDir = resolveDataDir(home, env);
  await mkdir(dataDir, { recursive: true });
  await mkdir(path.join(dataDir, "backups"), { recursive: true });

  const store = await new Store(dataDir).load();
  const vault = await new Vault(dataDir).load();
  const paths = configPaths(home, env);
  const cfgPaths = configFilePaths(dataDir);
  await ensureSchemaFile(dataDir, path.join(BUNDLED_DIR, SCHEMA_FILENAME));
  let configError = null;
  let configMeta = {
    path: cfgPaths.path,
    schemaPath: cfgPaths.schemaPath,
    exists: false,
    updatedAt: null,
    error: null,
  };

  async function moveVaultKey(oldId, newId) {
    if (!oldId || !newId || oldId === newId) return;
    if (vault.has(newId)) {
      if (vault.has(oldId)) await vault.delete(oldId);
      return;
    }
    if (vault.has(oldId)) {
      await vault.set(newId, vault.get(oldId));
      await vault.delete(oldId);
    }
  }

  async function applyLoadedConfig(config, { write = false } = {}) {
    const hydrated = stateFromConfig(config);
    const previous = store.get().connections;
    for (const connection of hydrated.connections) {
      const old = previous.find((item) => item.providerId === connection.providerId || item.id === connection.id);
      if (old && old.id !== connection.id) await moveVaultKey(old.id, connection.id);
    }
    await store.mutate((state) => {
      state.connections = hydrated.connections;
      state.preferences = hydrated.preferences;
    });
    if (write) {
      const result = await writeConfig(dataDir, config);
      configMeta = { ...configMeta, exists: true, updatedAt: nowIso(), error: null };
      return result;
    }
    return null;
  }

  async function normalizeConnectionIds() {
    const state = store.get();
    for (const connection of state.connections) {
      const newId = connection.providerId || connection.id;
      if (!newId || newId === connection.id) continue;
      await moveVaultKey(connection.id, newId);
      if (state.preferences.selection?.[connection.id]) {
        state.preferences.selection[newId] = state.preferences.selection[connection.id];
        delete state.preferences.selection[connection.id];
      }
      if (state.preferences.defaultModel?.provider === connection.id) {
        state.preferences.defaultModel.provider = newId;
      }
      connection.id = newId;
    }
    await store.save();
  }

  async function syncConfig() {
    try {
      await writeConfig(dataDir, configFromState(store.get()));
      configError = null;
      configMeta = { ...cfgPaths, exists: true, updatedAt: nowIso(), error: null };
    } catch (error) {
      configError = error.message;
      configMeta = { ...configMeta, exists: true, error: error.message };
      console.warn(`[config] 无法写入内部配置：${error.message}`);
    }
  }

  async function initializeConfig() {
    const loaded = await readConfig(dataDir);
    if (loaded.exists && loaded.error) {
      const backup = `${cfgPaths.path}.invalid-${new Date().toISOString().replace(/[:.]/g, "-")}`;
      await rename(cfgPaths.path, backup).catch(() => {});
      configError = `${loaded.error}（原文件已备份为 ${backup}）`;
    }
    if (loaded.exists && !loaded.error) {
      await applyLoadedConfig(loaded.config);
      configMeta = {
        path: loaded.path,
        schemaPath: loaded.schemaPath,
        exists: true,
        updatedAt: nowIso(),
        error: null,
      };
      return;
    }
    await normalizeConnectionIds();
    await writeConfig(dataDir, configFromState(store.get()));
    configMeta = { ...cfgPaths, exists: true, updatedAt: nowIso(), error: configError };
  }

  await initializeConfig();
  const planner = new Planner({ home, env, dataDir, store, vault });
  const serialize = (connection) => serializeConnection(connection, vault, env);
  const apiKeyFor = (connection) =>
    vault.get(connection.id) || (connection.keyEnv ? env[connection.keyEnv] || "" : "");
  const token = randomBytes(24).toString("hex");
  let actualPort = Number(port) || 3789;
  let importCache = null;

  const app = createServer(async (req, res) => {
    const started = Date.now();
    const url = new URL(req.url || "/", `http://${req.headers.host || `${host}:${actualPort}`}`);
    const pathname = decodeURIComponent(url.pathname);
    try {
      const origin = req.headers.origin;
      const hostHeader = req.headers.host || "";
      const allowedHosts = [`127.0.0.1:${actualPort}`, `localhost:${actualPort}`, `[::1]:${actualPort}`];
      if (!allowedHosts.includes(hostHeader)) {
        throw new UserError("非法的 Host。", { code: "bad_host", status: 403 });
      }
      if (origin) {
        let originHost = "";
        try {
          originHost = new URL(origin).host;
        } catch {
          throw new UserError("非法的 Origin。", { code: "bad_origin", status: 403 });
        }
        if (!allowedHosts.includes(originHost)) {
          throw new UserError("跨站请求已被拒绝。", { code: "bad_origin", status: 403 });
        }
      }

      if (pathname === "/" || pathname === "/index.html") {
        const template = await readFile(path.join(PUBLIC_DIR, "index.html"), "utf8");
        const html = template
          .replaceAll("%%AMC_TOKEN%%", token)
          .replaceAll("%%AMC_VERSION%%", APP_VERSION);
        res.writeHead(200, {
          "content-type": "text/html; charset=utf-8",
          "cache-control": "no-store",
          "x-content-type-options": "nosniff",
          "x-frame-options": "DENY",
          "content-security-policy": "frame-ancestors 'none'",
          "referrer-policy": "no-referrer",
        });
        res.end(html);
        return;
      }
      const staticMap = {
        "/app.js": ["app.js", "text/javascript; charset=utf-8"],
        "/styles.css": ["styles.css", "text/css; charset=utf-8"],
        "/favicon.svg": ["favicon.svg", "image/svg+xml"],
        "/manifest.webmanifest": ["manifest.webmanifest", "application/manifest+json"],
      };
      if (staticMap[pathname]) {
        await staticFile(res, path.join(PUBLIC_DIR, staticMap[pathname][0]), staticMap[pathname][1]);
        return;
      }

      if (!pathname.startsWith("/api/")) {
        res.writeHead(404, { "content-type": "text/plain; charset=utf-8" });
        res.end("Not found");
        return;
      }

      const headerToken = req.headers["x-amc-token"];
      if (!headerToken || !safeEqual(headerToken, token)) {
        throw new UserError("本地会话令牌无效，请刷新页面。", { code: "unauthorized", status: 401 });
      }

      const method = req.method || "GET";
      const segments = pathname.split("/").filter(Boolean); // ["api", ...]

      if (method === "GET" && pathname === "/api/state") {
        json(res, 200, {
          app: {
            name: APP_NAME,
            version: APP_VERSION,
            home,
            dataDir,
            platform: process.platform,
            runtime: process.version,
          },
          connections: store.get().connections.map((c) => serialize(c)),
          targets: planner.listTargets(),
          settings: store.get().settings,
          preferences: store.get().preferences,
          config: configMeta,
          backups: {
            count: store.get().backups.length,
            latest: store.get().backups.at(-1) || null,
          },
          protocols: [
            { id: "openai-chat", label: "OpenAI Chat Completions", hint: "大多数兼容服务；Base URL 通常以 /v1 结尾" },
            { id: "openai-responses", label: "OpenAI Responses", hint: "适合需要 Responses API 的客户端；并非所有兼容网关都实现了它" },
            { id: "anthropic", label: "Anthropic Messages", hint: "Anthropic Messages 协议；Base URL 填主机根路径或 /anthropic 前缀" },
          ],
        });
        return;
      }

      if (method === "GET" && pathname === "/api/targets") {
        json(res, 200, { targets: planner.listTargets() });
        return;
      }

      if (method === "POST" && pathname === "/api/connections") {
        const body = await readBody(req);
        const input = normalizeConnectionInput(body, { isCreate: true });
        const taken = new Set(store.get().connections.map((c) => c.providerId));
        const providerId = validateProviderId(input.requestedProviderId || input.label, taken);
        const id = providerId;
        const now = nowIso();
        const connection = {
          id,
          label: input.label,
          providerId,
          protocol: input.protocol,
          baseUrl: input.baseUrl,
          headers: input.headers,
          discoverPath: input.discoverPath,
          keyEnv: input.keyEnv,
          source: "manual",
          createdAt: now,
          updatedAt: now,
          models: [],
          overrides: {},
          lastDiscovery: null,
        };
        if (typeof body.apiKey === "string" && body.apiKey.trim()) await vault.set(id, body.apiKey.trim());
        await store.mutate((state) => {
          state.connections.push(connection);
        });
        await syncConfig();
        json(res, 201, { connection: serialize(connection) });
        return;
      }

      if (segments[1] === "connections" && segments[2]) {
        const connection = store.connection(segments[2]);
        if (!connection) throw new UserError("提供商不存在。", { code: "not_found", status: 404 });
        const rest = segments[3];

        if (method === "PATCH" && !rest) {
          const body = await readBody(req);
          const input = normalizeConnectionInput(
            { ...connection, ...body, protocol: body.protocol ?? connection.protocol },
            { isCreate: false },
          );
          const taken = new Set(store.get().connections.filter((c) => c.id !== connection.id).map((c) => c.providerId));
          const providerId =
            body.providerId && body.providerId !== connection.providerId
              ? validateProviderId(body.providerId, taken)
              : connection.providerId;
          const endpointChanged =
            input.protocol !== connection.protocol ||
            input.baseUrl !== connection.baseUrl ||
            input.discoverPath !== connection.discoverPath;
          const newId = providerId;
          if (newId !== connection.id) await moveVaultKey(connection.id, newId);
          await store.mutate((state) => {
            const item = state.connections.find((c) => c.id === connection.id);
            Object.assign(item, {
              id: newId,
              label: input.label,
              providerId,
              protocol: input.protocol,
              baseUrl: input.baseUrl,
              headers: input.headers,
              discoverPath: input.discoverPath,
              keyEnv: input.keyEnv,
              updatedAt: nowIso(),
            });
            if (newId !== connection.id) {
              const selection = state.preferences.selection || {};
              if (selection[connection.id]) {
                selection[newId] = selection[connection.id];
                delete selection[connection.id];
              }
            }
            if (endpointChanged) {
              item.models = [];
              item.lastDiscovery = null;
              item.overrides = {};
              delete state.preferences.selection?.[newId];
            }
          });
          if (body.apiKey !== undefined) {
            if (body.apiKey === null || body.apiKey === "") await vault.delete(newId);
            else if (typeof body.apiKey === "string") await vault.set(newId, body.apiKey.trim());
          }
          await syncConfig();
          json(res, 200, { connection: serialize(store.connection(newId)) });
          return;
        }

        if (method === "DELETE" && !rest) {
          await store.mutate((state) => {
            state.connections = state.connections.filter((c) => c.id !== connection.id);
            delete state.preferences.selection?.[connection.id];
          });
          await vault.delete(connection.id);
          await syncConfig();
          json(res, 200, { ok: true });
          return;
        }

        if (method === "POST" && rest === "discover") {
          const apiKey = apiKeyFor(connection);
          const result = await discoverForConnection({ connection, apiKey });
          await store.mutate((state) => {
            const item = state.connections.find((c) => c.id === connection.id);
            item.models = result.models;
            item.lastDiscovery = {
              at: result.fetchedAt,
              endpoint: result.endpoint,
              count: result.count,
              warnings: result.warnings,
            };
            item.updatedAt = nowIso();
          });
          await syncConfig();
          json(res, 200, {
            connection: serialize(store.connection(connection.id)),
            endpoint: result.endpoint,
            count: result.count,
            warnings: result.warnings,
          });
          return;
        }

        if (method === "PUT" && rest === "overrides") {
          const body = await readBody(req);
          const overrides = validateOverrides(body.overrides);
          await store.mutate((state) => {
            const item = state.connections.find((c) => c.id === connection.id);
            item.overrides = overrides;
            item.updatedAt = nowIso();
          });
          await syncConfig();
          json(res, 200, { connection: serialize(store.connection(connection.id)) });
          return;
        }

        if (method === "POST" && rest === "probe") {
          const body = await readBody(req);
          const model = (connection.models || []).find((m) => m.id === body.modelId);
          if (!model) throw new UserError("模型不存在。", { code: "not_found", status: 404 });
          const { probeModel } = await import("../core/discovery.mjs");
          const result = await probeModel({
            connection,
            apiKey: apiKeyFor(connection),
            model,
            kind: body.kind === "vision" ? "vision" : "chat",
          });
          json(res, 200, { result });
          return;
        }
      }

      if (method === "POST" && pathname === "/api/plan") {
        const body = await readBody(req);
        const plan = await planner.createPlan(body);
        json(res, 200, { plan });
        return;
      }

      if (method === "POST" && segments[1] === "plan" && segments[2] && segments[3] === "reveal") {
        const body = await readBody(req);
        const file = planner.reveal(segments[2], body.fileId);
        json(res, 200, { fileId: file.id, content: file.content });
        return;
      }

      if (method === "POST" && pathname === "/api/apply") {
        const body = await readBody(req);
        if (!body.planId) throw new UserError("缺少 planId。");
        const result = await planner.apply(body.planId, {
          targetIds: Array.isArray(body.targetIds) ? body.targetIds : null,
          backup: body.backup !== false,
        });
        json(res, 200, result);
        return;
      }

      if (method === "POST" && pathname === "/api/export") {
        const body = await readBody(req);
        const exported = planner.exportPlan(body.planId);
        json(res, 200, exported);
        return;
      }

      if (method === "GET" && pathname === "/api/backups") {
        json(res, 200, { backups: planner.listBackups(100), home });
        return;
      }

      if (method === "POST" && segments[1] === "backups" && segments[2] && segments[3] === "restore") {
        const result = await planner.restoreBackup(segments[2]);
        json(res, 200, result);
        return;
      }

      if (method === "GET" && pathname === "/api/config") {
        const loaded = await readConfig(dataDir);
        json(res, 200, {
          path: loaded.path,
          schemaPath: loaded.schemaPath,
          exists: loaded.exists,
          text: loaded.text,
          error: loaded.error,
          warnings: loaded.warnings,
          updatedAt: configMeta.updatedAt,
        });
        return;
      }

      if (method === "PUT" && pathname === "/api/config") {
        const body = await readBody(req);
        if (typeof body.text !== "string") throw new UserError("缺少配置文本。");
        const normalized = parseConfigText(body.text, configFilePaths(dataDir).path);
        await applyLoadedConfig(normalized.config, { write: true });
        configMeta = { ...configMeta, exists: true, updatedAt: nowIso(), error: null };
        configError = null;
        json(res, 200, { ok: true, warnings: normalized.warnings, config: configMeta });
        return;
      }

      if (method === "POST" && pathname === "/api/config/reload") {
        const loaded = await readConfig(dataDir);
        if (loaded.error) throw new UserError(`内部配置无法读取：${loaded.error}`, { code: "config_invalid" });
        await applyLoadedConfig(loaded.config);
        configMeta = {
          path: loaded.path,
          schemaPath: loaded.schemaPath,
          exists: true,
          updatedAt: nowIso(),
          error: null,
        };
        configError = null;
        json(res, 200, { ok: true, warnings: loaded.warnings, config: configMeta });
        return;
      }

      if (method === "PUT" && pathname === "/api/preferences") {
        const body = await readBody(req);
        const current = configFromState(store.get());
        const normalized = normalizePreferences(body, current);
        await store.mutate((state) => {
          state.preferences = normalized.preferences;
        });
        await syncConfig();
        json(res, 200, {
          preferences: normalized.preferences,
          warnings: normalized.warnings,
          config: configMeta,
        });
        return;
      }

      if (method === "GET" && pathname === "/api/import/scan") {
        const scanned = scanExistingConfigs({ home, env });
        importCache = { at: Date.now(), candidates: scanned.candidates };
        const existing = store.get().connections;
        json(res, 200, {
          warnings: scanned.warnings,
          candidates: scanned.candidates.map((candidate) => ({
            id: candidate.id,
            source: candidate.source,
            sourcePath: candidate.sourcePath,
            sourceLabel: candidate.sourceLabel,
            label: candidate.label,
            providerId: candidate.providerId,
            protocol: candidate.protocol,
            baseUrl: candidate.baseUrl,
            keyHint: candidate.keyHint,
            keyEnv: candidate.keyEnv,
            hasKey: candidate.hasKey,
            modelCount: candidate.models.length,
            models: candidate.models.slice(0, 200),
            warnings: candidate.warnings,
            existingId: existing.find((c) => connectionMatches(c, candidate))?.id || null,
          })),
          targets: targetSummaries({ home, env, configPaths: paths }),
        });
        return;
      }

      if (method === "POST" && pathname === "/api/import") {
        if (!importCache || Date.now() - importCache.at > IMPORT_CACHE_MS) {
          throw new UserError("扫描结果已过期，请重新扫描。", { code: "scan_expired", status: 409 });
        }
        const body = await readBody(req);
        const ids = Array.isArray(body.ids) ? new Set(body.ids) : null;
        if (!ids || !ids.size) throw new UserError("请选择要导入的提供商。");
        const imported = [];
        const skipped = [];
        for (const candidate of importCache.candidates) {
          if (!ids.has(candidate.id)) continue;
          const existing = store.get().connections.find((c) => connectionMatches(c, candidate));
          if (existing) {
            skipped.push({ id: candidate.id, label: candidate.label, reason: "已存在相同地址与协议的提供商", existingId: existing.id });
            continue;
          }
          const taken = new Set(store.get().connections.map((c) => c.providerId));
          const providerId = validateProviderId(candidate.providerId || candidate.label, taken);
          const id = providerId;
          const now = nowIso();
          const connection = {
            id,
            label: candidate.label,
            providerId,
            protocol: candidate.protocol,
            baseUrl: normalizeBaseUrl(candidate.baseUrl),
            headers: candidate.headers || {},
            discoverPath: "",
            keyEnv: candidate.keyEnv || "",
            source: candidate.source,
            createdAt: now,
            updatedAt: now,
            models: candidate.models || [],
            overrides: {},
            lastDiscovery: {
              at: now,
              endpoint: candidate.sourcePath,
              count: (candidate.models || []).length,
              warnings: ["从现有配置导入；建议重新发现以刷新元数据。"],
            },
          };
          if (candidate.apiKey) await vault.set(id, candidate.apiKey);
          await store.mutate((state) => {
            state.connections.push(connection);
          });
          imported.push(serialize(connection));
        }
        await syncConfig();
        json(res, 200, { imported, skipped });
        return;
      }

      throw new UserError(`未知接口：${method} ${pathname}`, { code: "not_found", status: 404 });
    } catch (error) {
      errorResponse(res, error);
    } finally {
      const ms = Date.now() - started;
      if (ms > 1500) console.log(`[slow] ${req.method} ${pathname} ${ms}ms`);
    }
  });

  // Bind, walking forward on EADDRINUSE.
  const listen = (p) =>
    new Promise((resolve, reject) => {
      const onError = (error) => {
        app.off("error", onError);
        reject(error);
      };
      app.once("error", onError);
      app.listen(p, host, () => {
        app.off("error", onError);
        resolve(p);
      });
    });
  let boundPort = null;
  for (let i = 0; i < 20; i += 1) {
    try {
      boundPort = await listen(actualPort + i);
      break;
    } catch (error) {
      if (error.code !== "EADDRINUSE") throw error;
    }
  }
  if (!boundPort) throw new Error("无法找到可用端口（3789-3808 均被占用）");
  actualPort = boundPort;
  const url = `http://${host}:${actualPort}`;

  if (open) {
    try {
      if (process.platform === "win32") {
        spawn("cmd.exe", ["/c", "start", "", url], { detached: true, stdio: "ignore" }).unref();
      } else if (process.platform === "darwin") {
        spawn("open", [url], { detached: true, stdio: "ignore" }).unref();
      } else {
        spawn("xdg-open", [url], { detached: true, stdio: "ignore" }).unref();
      }
    } catch {
      /* opening the browser is best effort */
    }
  }

  console.log(`${APP_NAME} ${APP_VERSION}`);
  console.log(`  UI:   ${url}`);
  console.log(`  数据: ${dataDir}`);
  console.log(`  目标: ${home}`);

  return {
    url,
    port: actualPort,
    token,
    server: app,
    store,
    vault,
    planner,
    close: () =>
      new Promise((resolve) => {
        app.close(() => resolve());
      }),
  };
}

async function discoverForConnection({ connection, apiKey }) {
  const { discoverModels } = await import("../core/discovery.mjs");
  return discoverModels({ connection, apiKey });
}
