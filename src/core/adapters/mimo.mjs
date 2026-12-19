/*
 * MiMo Code 适配器：写入 ~/.config/mimocode/mimocode.json(c) 的 provider。
 * 沿用 OpenCode V1 的提供商结构，只替换选中的提供商及其模型。
 *
 * 生成结果示例（两个提供商，每个两个模型，列出全部可输出字段）：
 *
 * {
 *   "$schema": "https://mimo.xiaomi.com/mimocode/config.json",
 *   "provider": {
 *     "gateway-chat": {
 *       "name": "Gateway Chat",
 *       "npm": "@ai-sdk/openai-compatible",
 *       "options": {
 *         "baseURL": "https://gateway.example/v1",
 *         "apiKey": "sk-literal-key",
 *         "headers": { "X-Team": "infra" }
 *       },
 *       "models": {
 *         "gpt-4o": {
 *           "name": "GPT-4o",
 *           "limit": { "context": 128000, "output": 16384 },
 *           "tool_call": true,
 *           "attachment": true,
 *           "reasoning": true,
 *           "cost": { "input": 2.5, "output": 10, "cache_read": 1.25, "cache_write": 1.25 }
 *         },
 *         "gpt-4o-mini": {
 *           "name": "GPT-4o mini",
 *           "limit": { "context": 128000, "output": 16384 },
 *           "tool_call": true,
 *           "attachment": false,
 *           "reasoning": false
 *         }
 *       }
 *     },
 *     "gateway-anthropic": {
 *       "name": "Gateway Anthropic",
 *       "npm": "@ai-sdk/anthropic",
 *       "options": {
 *         "baseURL": "https://anthropic.example/v1",
 *         "apiKey": "{env:GATEWAY_ANTHROPIC_API_KEY}"
 *       },
 *       "models": {
 *         "claude-sonnet-4-5": {
 *           "name": "Claude Sonnet 4.5",
 *           "limit": { "context": 200000, "output": 64000 },
 *           "tool_call": true,
 *           "attachment": true,
 *           "reasoning": true
 *         },
 *         "claude-haiku-4-5": {
 *           "name": "Claude Haiku 4.5",
 *           "limit": { "context": 200000, "output": 8192 },
 *           "tool_call": true,
 *           "attachment": false,
 *           "reasoning": false
 *         }
 *       }
 *     }
 *   }
 * }
 *
 * 字段与可选值：
 * - npm：@ai-sdk/openai-compatible（Chat）、@ai-sdk/openai（Responses）、
 *   @ai-sdk/anthropic（Anthropic）。
 * - options.apiKey：明文、{env:变量名}（环境变量引用）、省略（不写密钥）。
 * - options.headers：仅在连接带请求头时出现。
 * - limit.context / limit.output：仅在提供商或导出上限给出值时出现。
 * - tool_call / attachment / reasoning：仅当提供商声明布尔值时出现，
 *   attachment 表示图片输入。
 * - cost：仅在“包含费用”开启且提供商返回价格时出现。
 */
import { targetMetadata } from "../targets.mjs";
import { parseJsonc } from "../util.mjs";
import {
  formattedCost,
  mergeHeaders,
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

function buildProvider(entry, options, includeCosts, limits, warnings, managedHeaders = []) {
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
  const headers = mergeHeaders(existing.options?.headers, entry.connection.headers, managedHeaders);
  if (Object.keys(headers).length) settings.headers = headers;
  else delete settings.headers;
  const provider = {
    ...existing,
    name: entry.connection.label,
    npm: NPM_BY_PROTOCOL[entry.connection.protocol],
    options: settings,
  };
  const models = {};
  let cappedCount = 0;
  let contextCappedCount = 0;
  for (const model of entry.models) {
    const key = opencodeModelKey(model.id);
    const prev = models[key] || {};
    const applied = resolveModelLimits(model, limits);
    if (applied.capped) cappedCount += 1;
    if (applied.contextCapped) contextCappedCount += 1;
    const next = {
      ...prev,
      name: model.displayName,
      limit: {
        ...(applied.contextWindow !== null ? { context: applied.contextWindow } : {}),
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
  }
  if (contextCappedCount) {
    warnings.add(
      `已按最大上下文上限 ${limits?.maxContext} 截断 ${contextCappedCount} 个模型的 limit.context。`,
    );
  }
  if (cappedCount) {
    warnings.add(
      `已按最大输出上限 ${limits?.maxOutput} 截断 ${cappedCount} 个模型的 limit.output。`,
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
      doc.provider[entry.providerId] = buildProvider(
        entry,
        ctx.options,
        ctx.includeCosts,
        ctx.limits,
        warnings,
        ctx.managedHeaders?.[entry.providerId],
      );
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
