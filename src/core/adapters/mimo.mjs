import { targetMetadata } from "../targets.mjs";
import { parseJsonc } from "../util.mjs";
import {
  formattedCost,
  opencodeModelKey,
  resolveModelLimits,
  targetBaseUrl,
} from "./shared.mjs";

const NPM_BY_PROTOCOL = {
  "openai-chat": "@ai-sdk/openai-compatible",
  "openai-responses": "@ai-sdk/openai",
  anthropic: "@ai-sdk/anthropic",
};

function choosePath(ctx) {
  if (ctx.options?.configPath) return ctx.options.configPath;
  const candidates = ctx.configPaths.mimo;
  // 多个文件按 config.json → mimocode.json → mimocode.jsonc 合并，后者覆盖前者；
  // 写入已存在的最高优先级文件，避免改动被后续文件覆盖。
  for (const file of [candidates.jsonc, candidates.json, candidates.config]) {
    if (ctx.pathExists(file)) return file;
  }
  return candidates.json;
}

/** MiMo Code 的 @ai-sdk/anthropic 会把请求拼到 `${baseURL}/messages`，baseURL 需带 /v1。 */
function mimoBaseUrl(protocol, baseUrl) {
  if (protocol !== "anthropic") return targetBaseUrl(protocol, baseUrl);
  const clean = String(baseUrl ?? "").replace(/\/+$/, "");
  return /\/v1$/i.test(clean) ? clean : `${clean}/v1`;
}

function buildProvider(entry, options, includeCosts, limits, warnings) {
  const existing = entry.existingProvider || {};
  const settings = { ...(existing.options || {}) };
  settings.baseURL = mimoBaseUrl(entry.connection.protocol, entry.connection.baseUrl);
  if (options.keyMode === "env") {
    settings.apiKey = `{env:${entry.envVar}}`;
    warnings.add(`环境变量 ${entry.envVar} 必须在启动 MiMo Code 前设置，否则该提供商会不可用。`);
  } else if (options.keyMode === "none" || !entry.apiKey) {
    delete settings.apiKey;
  } else {
    settings.apiKey = entry.apiKey;
    warnings.add("API Key 会以明文写入 mimocode.json，请勿把该文件提交到公开仓库。");
  }
  if (Object.keys(entry.connection.headers || {}).length) {
    settings.headers = { ...(existing.options?.headers || {}), ...entry.connection.headers };
  }
  const provider = {
    ...existing,
    name: entry.connection.label,
    npm: NPM_BY_PROTOCOL[entry.connection.protocol],
    options: settings,
  };
  const models = {};
  let cappedCount = 0;
  for (const model of entry.models) {
    const key = opencodeModelKey(model.id);
    const prev = models[key] || {};
    const applied = resolveModelLimits(model, limits);
    if (applied.capped) cappedCount += 1;
    const next = {
      ...prev,
      name: model.displayName,
      limit: {
        ...(applied.rawContext !== null ? { context: applied.rawContext } : {}),
        ...(applied.maxOutput !== null ? { output: applied.maxOutput } : {}),
      },
      ...(typeof model.tools === "boolean" ? { tool_call: model.tools } : {}),
      ...(typeof model.vision === "boolean" ? { attachment: model.vision } : {}),
      ...(typeof model.reasoning === "boolean" ? { reasoning: model.reasoning } : {}),
    };
    if (model.cost && includeCosts) {
      const cost = formattedCost(model);
      if (cost) {
        next.cost = {
          input: cost.input,
          output: cost.output,
          cache_read: cost.cacheRead,
          cache_write: cost.cacheWrite,
        };
      }
    }
    models[key] = next;
    entry.modelKeys.set(model.id, key);
  }
  if (cappedCount) {
    warnings.add(
      `已按最大输出上限 ${limits?.maxOutput} 截断 ${cappedCount} 个模型；limit.context 写提供商原值，limit.output 写有效输出。`,
    );
  }
  provider.models = models;
  return provider;
}

export const mimoAdapter = {
  ...targetMetadata("mimo"),

  detect(ctx) {
    const path = choosePath(ctx);
    return {
      path,
      exists: ctx.pathExists(path),
      installed: ctx.which("mimo") !== null,
      cliPath: ctx.which("mimo"),
      note: "全局配置 ~/.config/mimocode/mimocode.json(c)；MIMOCODE_HOME 决定 profile 根",
    };
  },

  build(ctx) {
    const warnings = new Set();
    const path = choosePath(ctx);
    const existingText = ctx.readFile(path);
    let doc;
    let hadComments = false;
    if (existingText?.trim()) {
      const parsed = parseJsonc(existingText, { label: path });
      doc = parsed.value;
      hadComments = parsed.hadComments;
      if (!doc || typeof doc !== "object" || Array.isArray(doc)) {
        throw new Error("MiMo Code 配置文件根节点必须是 JSON 对象");
      }
      if (hadComments) warnings.add("原文件中的注释会在写入后丢失；其余未知配置会保留。");
    } else {
      doc = {};
    }
    doc.$schema = doc.$schema || "https://mimo.xiaomi.com/mimocode/config.json";
    if (!doc.provider || typeof doc.provider !== "object" || Array.isArray(doc.provider)) doc.provider = {};
    const selectedIds = new Set(ctx.entries.map((entry) => entry.providerId));
    for (const providerId of Object.keys(doc.provider)) {
      if (!selectedIds.has(providerId)) delete doc.provider[providerId];
    }
    for (const provider of Object.values(doc.provider)) {
      if (provider && typeof provider === "object" && !Array.isArray(provider)) provider.models = {};
    }

    for (const entry of ctx.entries) {
      entry.existingProvider = doc.provider[entry.providerId] || {};
      entry.modelKeys = new Map();
      doc.provider[entry.providerId] = buildProvider(entry, ctx.options, ctx.includeCosts, ctx.limits, warnings);
    }

    const content = `${JSON.stringify({ $schema: doc.$schema, ...doc }, null, 2)}\n`;
    return {
      files: [
        {
          path,
          format: "jsonc",
          content,
          existing: existingText,
          warnings: [...warnings],
          notes: [
            "只更新 provider 与 models，只保留本次选中的提供商和模型，不修改 MiMo Code 的默认模型等框架设置。",
            "重新打开 MiMo Code 后生效；模型选择在 MiMo Code 的 /models 中完成。",
          ],
        },
      ],
      warnings: [...warnings],
    };
  },
};
