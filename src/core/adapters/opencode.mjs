import { parseJsonc } from "../util.mjs";
import {
  PROTOCOLS,
  formattedCost,
  opencodeCapabilities,
  opencodeModelKey,
  resolveModelLimits,
  targetBaseUrl,
} from "./shared.mjs";

function choosePath(ctx) {
  if (ctx.options?.configPath) return ctx.options.configPath;
  const candidates = ctx.configPaths.opencode;
  if (ctx.pathExists(candidates.json)) return candidates.json;
  if (ctx.pathExists(candidates.jsonc)) return candidates.jsonc;
  return candidates.json;
}

function buildProvider(entry, options, includeCosts, limits, warnings) {
  const protocol = PROTOCOLS[entry.connection.protocol];
  const existing = entry.existingProvider || {};
  const settings = { ...(existing.settings || {}) };
  settings.baseURL = targetBaseUrl(entry.connection.protocol, entry.connection.baseUrl);
  if (options.keyMode === "env") {
    settings.apiKey = `{env:${entry.envVar}}`;
    warnings.add(`环境变量 ${entry.envVar} 必须在启动 OpenCode 前设置，否则该提供商会不可用。`);
  } else if (options.keyMode === "none" || !entry.apiKey) {
    delete settings.apiKey;
  } else {
    settings.apiKey = entry.apiKey;
    warnings.add("API Key 会以明文写入 opencode.json，请勿把该文件提交到公开仓库。");
  }
  const provider = {
    ...existing,
    name: entry.connection.label,
    package: protocol.opencodePackage,
    settings,
  };
  if (Object.keys(entry.connection.headers || {}).length) {
    provider.headers = { ...(existing.headers || {}), ...entry.connection.headers };
  }
  if (options.keyMode === "env") {
    const env = new Set(Array.isArray(existing.env) ? existing.env : []);
    env.add(entry.envVar);
    provider.env = [...env];
  }
  const models = { ...(existing.models || {}) };
  let cappedCount = 0;
  for (const model of entry.models) {
    const key = opencodeModelKey(model.id);
    const prev = models[key] || {};
    const applied = resolveModelLimits(model, limits);
    if (applied.capped) cappedCount += 1;
    const next = {
      ...prev,
      modelID: model.id,
      name: model.displayName,
      limit: {
        ...(applied.rawContext !== null ? { context: applied.rawContext } : {}),
        ...(applied.maxOutput !== null ? { output: applied.maxOutput } : {}),
      },
      capabilities: opencodeCapabilities(model),
    };
    if (model.cost && includeCosts) {
      const cost = formattedCost(model);
      if (cost) next.cost = { input: cost.input, output: cost.output };
      if (cost && (cost.cacheRead || cost.cacheWrite)) {
        next.cost.cache = { read: cost.cacheRead, write: cost.cacheWrite };
      }
    }
    models[key] = next;
    entry.modelKeys.set(model.id, key);
  }
  if (cappedCount) {
    warnings.add(
      `已按最大输出上限 ${limits?.maxOutput} 截断 ${cappedCount} 个模型；OpenCode 同时写入 limit.context（整体窗口）与 limit.input（最大输入）。`,
    );
  }
  provider.models = models;
  return provider;
}

export const opencodeAdapter = {
  id: "opencode",
  name: "OpenCode",
  short: "OpenCode",
  description: "开源终端 Coding Agent，支持最广的提供商协议。",
  homepage: "https://opencode.ai",
  compatibleProtocols: Object.keys(PROTOCOLS),
  cliNames: ["opencode"],

  detect(ctx) {
    const path = choosePath(ctx);
    return {
      path,
      exists: ctx.pathExists(path),
      installed: ctx.which("opencode") !== null,
      cliPath: ctx.which("opencode"),
      note: "全局配置 ~/.config/opencode/opencode.json(c)",
    };
  },

  build(ctx) {
    const warnings = new Set();
    let path = choosePath(ctx);
    const existingText = ctx.readFile(path);
    let doc;
    let hadComments = false;
    if (existingText?.trim()) {
      const parsed = parseJsonc(existingText, { label: path });
      doc = parsed.value;
      hadComments = parsed.hadComments;
      if (!doc || typeof doc !== "object" || Array.isArray(doc)) {
        throw new Error("OpenCode 配置文件根节点必须是 JSON 对象");
      }
      if (hadComments) warnings.add("原文件中的注释会在写入后丢失；其余未知配置会保留。");
    } else {
      doc = { $schema: "https://opencode.ai/config.json" };
    }
    doc.$schema = doc.$schema || "https://opencode.ai/config.json";
    if (!doc.providers || typeof doc.providers !== "object" || Array.isArray(doc.providers)) doc.providers = {};
    const selectedIds = new Set(ctx.entries.map((entry) => entry.providerId));
    for (const providerId of Object.keys(doc.providers)) {
      if (!selectedIds.has(providerId)) delete doc.providers[providerId];
    }
    for (const provider of Object.values(doc.providers)) {
      if (provider && typeof provider === "object" && !Array.isArray(provider)) provider.models = {};
    }

    for (const entry of ctx.entries) {
      entry.existingProvider = doc.providers[entry.providerId] || {};
      entry.modelKeys = new Map();
      doc.providers[entry.providerId] = buildProvider(entry, ctx.options, ctx.includeCosts, ctx.limits, warnings);
    }

    const ordered = { $schema: doc.$schema, ...doc };
    delete ordered.$schema;
    const content = `${JSON.stringify({ $schema: doc.$schema, ...ordered }, null, 2)}\n`;
    return {
      files: [
        {
          path,
          format: "jsonc",
          content,
          existing: existingText,
          warnings: [...warnings],
          notes: ["providers 与 models 只保留本次选中的提供商和模型，不修改 OpenCode 的默认模型等框架设置。"],
        },
      ],
      warnings: [...warnings],
    };
  },
};
