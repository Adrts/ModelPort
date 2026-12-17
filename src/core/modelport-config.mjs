import { mkdir, readFile } from "node:fs/promises";
import path from "node:path";
import { applyOverrides, validateOverrides } from "./enrich.mjs";
import { prettyModelName } from "./heuristics.mjs";
import { clampInt, normalizeBaseUrl, nowIso, parseJsonc, slugify, UserError, writeFileAtomic } from "./util.mjs";
import { defaultAgentOptions, PROTOCOL_VALUES } from "./targets.mjs";

export const CONFIG_VERSION = 2;
export const CONFIG_FILENAME = "modelport.json";
export const SCHEMA_FILENAME = "modelport.schema.json";
export const CONFIG_SCHEMA_REF = `./${SCHEMA_FILENAME}`;
export { PROTOCOL_VALUES };

export const DEFAULT_LIMITS = {
  maxOutput: 0,
  maxContext: 0,
  contextMode: "input",
  contextIncludesOutput: true,
};

/** 与模型上下文的钳制上限保持一致，避免内部配置写入异常大的 Token 值。 */
const MAX_LIMIT_TOKENS = 20_000_000;

export function normalizeLimits(input = {}, warnings = []) {
  const limits = { ...DEFAULT_LIMITS };
  if (input == null) return limits;
  if (typeof input !== "object" || Array.isArray(input)) {
    warnings.push("limits 必须是对象，已使用默认值。");
    return limits;
  }
  const cap = Number(input.maxOutput);
  if (Number.isFinite(cap) && cap >= 0) limits.maxOutput = Math.min(Math.round(cap), MAX_LIMIT_TOKENS);
  const contextCap = Number(input.maxContext);
  if (Number.isFinite(contextCap) && contextCap >= 0) limits.maxContext = Math.min(Math.round(contextCap), MAX_LIMIT_TOKENS);
  if (input.contextMode === "input" || input.contextMode === "window") limits.contextMode = input.contextMode;
  if (typeof input.contextIncludesOutput === "boolean") limits.contextIncludesOutput = input.contextIncludesOutput;
  return limits;
}

export const DEFAULT_AGENT_OPTIONS = defaultAgentOptions();

function clone(value) {
  return JSON.parse(JSON.stringify(value));
}

export function normalizeAgentOptions(input = {}, warnings = []) {
  const out = clone(DEFAULT_AGENT_OPTIONS);
  if (input == null) return out;
  if (typeof input !== "object" || Array.isArray(input)) {
    warnings.push("agents 必须是对象，已使用默认值。");
    return out;
  }
  for (const [id, raw] of Object.entries(input)) {
    if (!out[id]) {
      warnings.push(`未知的导出目标 agents.${id}，已忽略。`);
      continue;
    }
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) continue;
    const target = out[id];
    if (typeof raw.enabled === "boolean") target.enabled = raw.enabled;
    if (["literal", "env", "none"].includes(raw.keyMode)) target.keyMode = raw.keyMode;
    if (typeof raw.configPath === "string") target.configPath = raw.configPath.trim();
  }
  return out;
}

function normalizeModel(raw, providerId, warnings) {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    warnings.push(`${providerId}: 忽略了无效的模型条目。`);
    return null;
  }
  const id = String(raw.id ?? raw.modelID ?? "").trim();
  if (!id) {
    warnings.push(`${providerId}: 模型缺少 id，已跳过。`);
    return null;
  }
  const name = String(raw.name ?? "").trim() || prettyModelName(id);
  const contextWindow = clampInt(
    raw.contextWindow,
    { min: 1000, max: 20_000_000, fallback: null },
  );
  const output = clampInt(
    raw.maxOutput,
    { min: 128, max: 20_000_000, fallback: null },
  );
  const maxOutput = contextWindow !== null && output !== null
    ? Math.min(output, Math.max(1024, Math.floor(contextWindow / 2)))
    : output;

  // 能力字段平铺在模型对象上；只读取当前格式。
  const vision = typeof raw.vision === "boolean" ? raw.vision : undefined;
  const reasoning = typeof raw.reasoning === "boolean" ? raw.reasoning : undefined;
  const tools = typeof raw.tools === "boolean" ? raw.tools : undefined;

  const readList = (key) => {
    const value = Array.isArray(raw[key]) ? raw[key] : null;
    return value ? [...new Set(value.filter((x) => typeof x === "string"))] : null;
  };
  const input = readList("input");
  const outputModalities = readList("output");
  const reasoningEfforts = Array.isArray(raw.reasoningEfforts)
    ? [...new Set(raw.reasoningEfforts.filter((x) => typeof x === "string"))]
    : [];

  return {
    id,
    name,
    ...(contextWindow !== null ? { contextWindow } : {}),
    ...(maxOutput !== null ? { maxOutput } : {}),
    ...(vision !== undefined ? { vision } : {}),
    ...(reasoning !== undefined ? { reasoning } : {}),
    ...(tools !== undefined ? { tools } : {}),
    ...(input ? { input } : {}),
    ...(outputModalities ? { output: outputModalities } : {}),
    ...(reasoningEfforts.length ? { reasoningEfforts } : {}),
  };
}

function normalizeProvider(raw, usedIds, warnings) {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    warnings.push("忽略了无效的 provider 条目。");
    return null;
  }
  const requestedId = String(raw.id ?? raw.providerId ?? raw.name ?? "").trim();
  let id = slugify(requestedId, "provider");
  if (!/^[a-z0-9][a-z0-9-]{0,47}$/.test(id)) {
    throw new UserError(`提供商 id 不合法：${requestedId}`);
  }
  if (usedIds.has(id)) {
    let n = 2;
    while (usedIds.has(`${id}-${n}`)) n += 1;
    warnings.push(`提供商 id ${id} 重复，已重命名为 ${id}-${n}。`);
    id = `${id}-${n}`;
  }
  usedIds.add(id);
  const name = String(raw.name ?? raw.label ?? id).trim() || id;
  const protocol = String(raw.protocol ?? "").trim();
  if (!PROTOCOL_VALUES.includes(protocol)) {
    throw new UserError(`提供商 ${id} 的 protocol 必须是 ${PROTOCOL_VALUES.join(" / ")}。`);
  }
  if (!raw.baseUrl) throw new UserError(`提供商 ${id} 缺少 baseUrl。`);
  const baseUrl = normalizeBaseUrl(raw.baseUrl);
  if (raw.apiKey) {
    throw new UserError(`提供商 ${id} 的配置里出现了明文 apiKey。请改用 apiKeyEnv，或在界面里填写密钥。`);
  }
  const apiKeyEnv = String(raw.apiKeyEnv ?? "").trim();
  if (apiKeyEnv && !/^[A-Za-z_][A-Za-z0-9_]*$/.test(apiKeyEnv)) {
    throw new UserError(`提供商 ${id} 的 apiKeyEnv 不合法。`);
  }
  const headers = {};
  if (raw.headers != null) {
    if (typeof raw.headers !== "object" || Array.isArray(raw.headers)) {
      throw new UserError(`提供商 ${id} 的 headers 必须是对象。`);
    }
    for (const [key, value] of Object.entries(raw.headers)) {
      if (typeof value !== "string") throw new UserError(`提供商 ${id} 的请求头 ${key} 必须是字符串。`);
      headers[key] = value;
    }
  }
  const models = [];
  const seenModels = new Set();
  for (const model of Array.isArray(raw.models) ? raw.models : []) {
    const normalized = normalizeModel(model, id, warnings);
    if (!normalized) continue;
    if (seenModels.has(normalized.id)) {
      warnings.push(`${id}: 模型 ${normalized.id} 重复，保留第一次出现的条目。`);
      continue;
    }
    seenModels.add(normalized.id);
    models.push(normalized);
  }
  const baseModels = [];
  const seenBaseModels = new Set();
  for (const model of Array.isArray(raw.baseModels) ? raw.baseModels : []) {
    const normalized = normalizeModel(model, id, warnings);
    if (!normalized) continue;
    if (seenBaseModels.has(normalized.id)) continue;
    seenBaseModels.add(normalized.id);
    baseModels.push(normalized);
  }
  const discoverPath = typeof raw.discoverPath === "string" ? raw.discoverPath.trim() : "";
  if (discoverPath && !/^https?:\/\//i.test(discoverPath) && !discoverPath.startsWith("/")) {
    throw new UserError(`提供商 ${id} 的 discoverPath 必须以 / 开头，或是一个完整 URL。`);
  }
  const rawOverrides = validateOverrides(raw.overrides);
  const overrides = {};
  for (const [modelId, patch] of Object.entries(rawOverrides)) {
    if (!seenModels.has(modelId)) continue;
    if (Object.keys(patch).length) overrides[modelId] = patch;
  }
  return {
    id,
    name,
    protocol,
    baseUrl,
    ...(discoverPath ? { discoverPath } : {}),
    ...(apiKeyEnv ? { apiKeyEnv } : {}),
    ...(Object.keys(headers).length ? { headers } : {}),
    models,
    ...(Object.keys(overrides).length ? { overrides } : {}),
    ...(baseModels.length ? { baseModels } : {}),
  };
}

function normalizeSelection(input, providers, warnings) {
  if (input == null) return {};
  if (typeof input !== "object" || Array.isArray(input)) {
    warnings.push("selection 必须是对象；示例：{\"provider\":[\"model\"]}。");
    return {};
  }
  const byProvider = new Map(providers.map((p) => [p.id, new Set(p.models.map((m) => m.id))]));
  const out = {};
  for (const [providerId, ids] of Object.entries(input)) {
    const available = byProvider.get(providerId);
    if (!available) {
      warnings.push(`selection 引用了不存在的提供商 ${providerId}，已忽略。`);
      continue;
    }
    if (!Array.isArray(ids)) {
      warnings.push(`selection.${providerId} 必须是数组，已忽略。`);
      continue;
    }
    const next = [];
    for (const id of ids) {
      if (typeof id !== "string" || !available.has(id)) {
        warnings.push(`selection.${providerId} 引用了不存在的模型 ${String(id)}，已忽略。`);
        continue;
      }
      if (!next.includes(id)) next.push(id);
    }
    if (next.length) out[providerId] = next;
  }
  return out;
}

export function normalizeConfig(input) {
  if (!input || typeof input !== "object" || Array.isArray(input)) {
    throw new UserError("内部配置必须是 JSON 对象。");
  }
  const warnings = [];
  if (input.version != null && input.version !== CONFIG_VERSION) {
    warnings.push(`配置版本 ${input.version} 与当前版本 ${CONFIG_VERSION} 不一致，已按当前版本处理。`);
  }
  if (!Array.isArray(input.providers)) throw new UserError("内部配置缺少 providers 数组。");
  if (input.defaultModel != null) {
    warnings.push("已移除默认模型配置，defaultModel 会被忽略。");
  }
  const usedIds = new Set();
  const providers = [];
  for (const raw of input.providers) {
    const provider = normalizeProvider(raw, usedIds, warnings);
    if (provider) providers.push(provider);
  }
  const selection = normalizeSelection(input.selection, providers, warnings);
  const agents = normalizeAgentOptions(input.agents, warnings);
  const limits = normalizeLimits(input.limits, warnings);
  return {
    config: {
      $schema: CONFIG_SCHEMA_REF,
      version: CONFIG_VERSION,
      providers,
      limits,
      selection,
      agents,
    },
    warnings,
  };
}

export function preferencesFromConfig(config) {
  return {
    selection: clone(config.selection || {}),
    agents: normalizeAgentOptions(config.agents),
    limits: normalizeLimits(config.limits),
  };
}

function configModelFromState(model) {
  const input = Array.isArray(model.modalities?.input) ? model.modalities.input : null;
  const output = Array.isArray(model.modalities?.output) ? model.modalities.output : null;
  return {
    id: model.id,
    name: model.displayName || prettyModelName(model.id),
    ...(model.contextWindow != null ? { contextWindow: model.contextWindow } : {}),
    ...(model.maxOutput != null ? { maxOutput: model.maxOutput } : {}),
    ...(typeof model.vision === "boolean" ? { vision: model.vision } : {}),
    ...(typeof model.reasoning === "boolean" ? { reasoning: model.reasoning } : {}),
    ...(typeof model.tools === "boolean" ? { tools: model.tools } : {}),
    ...(input ? { input } : {}),
    ...(output ? { output } : {}),
    ...(Array.isArray(model.reasoningEfforts) && model.reasoningEfforts.length
      ? { reasoningEfforts: model.reasoningEfforts }
      : {}),
  };
}

export function configFromState(state) {
  const preferences = state.preferences || {};
  const providers = [];
  for (const connection of state.connections || []) {
    const providerId = connection.providerId || connection.id;
    const models = [];
    const baseModels = [];
    const connectionOverrides = connection.overrides || {};
    const overrides = {};
    for (const raw of connection.models || []) {
      if (raw.type && raw.type !== "chat") continue;
      const patch = connectionOverrides[raw.id];
      const model = applyOverrides(raw, patch);
      models.push(configModelFromState(model));
      if (patch && Object.keys(patch).length) {
        overrides[raw.id] = patch;
        baseModels.push(configModelFromState(raw));
      }
    }
    providers.push({
      id: providerId,
      name: connection.label,
      protocol: connection.protocol,
      baseUrl: connection.baseUrl,
      ...(connection.discoverPath ? { discoverPath: connection.discoverPath } : {}),
      ...(connection.keyEnv ? { apiKeyEnv: connection.keyEnv } : {}),
      ...(connection.headers && Object.keys(connection.headers).length ? { headers: connection.headers } : {}),
      models,
      ...(Object.keys(overrides).length ? { overrides } : {}),
      ...(baseModels.length ? { baseModels } : {}),
    });
  }
  const providerIds = new Set(providers.map((p) => p.id));
  const selection = {};
  for (const [connectionId, ids] of Object.entries(preferences.selection || {})) {
    const connection = (state.connections || []).find((c) => c.id === connectionId);
    const providerId = connection?.providerId || connectionId;
    if (!providerIds.has(providerId) || !Array.isArray(ids) || !ids.length) continue;
    selection[providerId] = [...ids];
  }
  return {
    $schema: CONFIG_SCHEMA_REF,
    version: CONFIG_VERSION,
    providers,
    limits: normalizeLimits(preferences.limits || state.limits),
    selection,
    agents: normalizeAgentOptions(preferences.agents),
  };
}

export function stateFromConfig(config) {
  const normalized = config.$schema && config.version === CONFIG_VERSION ? config : normalizeConfig(config).config;
  const now = nowIso();
  const connections = normalized.providers.map((provider) => {
    const overrides = provider.overrides || {};
    const baseById = new Map((provider.baseModels || []).map((model) => [model.id, model]));
    const models = provider.models.map((effectiveModel) => {
      const model = overrides[effectiveModel.id] && baseById.has(effectiveModel.id)
        ? baseById.get(effectiveModel.id)
        : effectiveModel;
      const sources = {};
      const confidence = {};
      const mark = (key, hasValue) => {
        if (!hasValue) return;
        sources[key] = "config";
        confidence[key] = "high";
      };
      mark("contextWindow", model.contextWindow != null);
      mark("maxOutput", model.maxOutput != null);
      mark("vision", typeof model.vision === "boolean");
      mark("reasoning", typeof model.reasoning === "boolean");
      mark("tools", typeof model.tools === "boolean");
      return {
        id: model.id,
        displayName: model.name || prettyModelName(model.id),
        displayNameSource: "config",
        type: "chat",
        canonicalId: model.id,
        contextWindow: model.contextWindow ?? null,
        maxOutput: model.maxOutput ?? null,
        vision: model.vision ?? null,
        reasoning: model.reasoning ?? null,
        reasoningEfforts: model.reasoningEfforts || [],
        tools: model.tools ?? null,
        modalities: model.input || model.output
          ? {
              ...(model.input ? { input: model.input } : {}),
              ...(model.output ? { output: model.output } : {}),
            }
          : null,
        cost: null,
        createdAt: null,
        ownedBy: null,
        sources,
        confidence,
        estimated: [],
        warnings: [],
        hasOverrides: false,
      };
    });
    return {
      id: provider.id,
      providerId: provider.id,
      label: provider.name,
      protocol: provider.protocol,
      baseUrl: provider.baseUrl,
      headers: provider.headers || {},
      discoverPath: provider.discoverPath || "",
      keyEnv: provider.apiKeyEnv || "",
      source: "config",
      createdAt: now,
      updatedAt: now,
      models,
      overrides,
      lastDiscovery: {
        at: null,
        endpoint: provider.baseUrl,
        count: models.length,
        warnings: ["来自内部配置文件"],
      },
    };
  });
  return {
    connections,
    preferences: preferencesFromConfig(normalized),
    config: normalized,
  };
}

export function configPaths(dataDir) {
  return {
    path: path.join(dataDir, CONFIG_FILENAME),
    schemaPath: path.join(dataDir, SCHEMA_FILENAME),
  };
}

export async function readConfig(dataDir) {
  const paths = configPaths(dataDir);
  let text;
  try {
    text = await readFile(paths.path, "utf8");
  } catch (error) {
    if (error.code === "ENOENT") return { exists: false, path: paths.path, schemaPath: paths.schemaPath, text: null, config: null, error: null, warnings: [] };
    return { exists: true, path: paths.path, schemaPath: paths.schemaPath, text: null, config: null, error: error.message, warnings: [] };
  }
  try {
    const normalized = parseConfigText(text, paths.path);
    return {
      exists: true,
      path: paths.path,
      schemaPath: paths.schemaPath,
      text,
      config: normalized.config,
      error: null,
      warnings: normalized.warnings,
    };
  } catch (error) {
    return { exists: true, path: paths.path, schemaPath: paths.schemaPath, text, config: null, error: error.message, warnings: [] };
  }
}

export function parseConfigText(text, label = "内部配置") {
  const parsed = parseJsonc(text, { label });
  return normalizeConfig(parsed.value);
}

export async function writeConfig(dataDir, config) {
  const normalized = normalizeConfig(config).config;
  const paths = configPaths(dataDir);
  await mkdir(dataDir, { recursive: true });
  const text = `${JSON.stringify(normalized, null, 2)}\n`;
  await writeFileAtomic(paths.path, text, { mode: 0o644 });
  return { path: paths.path, schemaPath: paths.schemaPath, text, config: normalized, warnings: normalizeConfig(config).warnings };
}

export async function ensureSchemaFile(dataDir, schemaSourcePath) {
  const paths = configPaths(dataDir);
  const schema = await readFile(schemaSourcePath, "utf8");
  await mkdir(dataDir, { recursive: true });
  await writeFileAtomic(paths.schemaPath, schema, { mode: 0o644 });
  return paths.schemaPath;
}

export function normalizePreferences(input, config) {
  if (!input || typeof input !== "object") throw new UserError("preferences 必须是对象。");
  const merged = normalizeConfig({
    ...config,
    selection: input.selection !== undefined ? input.selection : config.selection,
    agents: input.agents !== undefined ? input.agents : config.agents,
    limits: input.limits !== undefined ? input.limits : config.limits,
  });
  return { preferences: preferencesFromConfig(merged.config), warnings: merged.warnings };
}
