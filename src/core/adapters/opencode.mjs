/*
 * OpenCode 适配器：写入 ~/.config/opencode/opencode.json(c) 的 providers。
 * 只替换选中的提供商及其模型，保留文件中的其他设置和未知字段。
 *
 * 生成结果示例（两个提供商，每个两个模型，列出全部可输出字段）：
 *
 * {
 *   "$schema": "https://opencode.ai/config.json",
 *   "providers": {
 *     "gateway-chat": {
 *       "name": "Gateway Chat",
 *       "package": "@opencode/ai/providers/openai-compatible",
 *       "settings": {
 *         "baseURL": "https://gateway.example/v1",
 *         "apiKey": "sk-literal-key"
 *       },
 *       "headers": { "X-Team": "infra" },
 *       "models": {
 *         "gpt-4o": {
 *           "modelID": "gpt-4o",
 *           "name": "GPT-4o",
 *           "limit": { "context": 128000, "output": 16384 },
 *           "capabilities": {
 *             "tools": true,
 *             "input": ["text", "image"],
 *             "output": ["text"],
 *             "reasoning": { "supported": true, "effort": ["low", "medium", "high"] }
 *           },
 *           "cost": { "input": 2.5, "output": 10, "cache": { "read": 1.25, "write": 1.25 } }
 *         },
 *         "gpt-4o-mini": {
 *           "modelID": "gpt-4o-mini",
 *           "name": "GPT-4o mini",
 *           "limit": { "context": 128000 },
 *           "capabilities": { "tools": false, "output": ["text"] }
 *         }
 *       }
 *     },
 *     "gateway-anthropic": {
 *       "name": "Gateway Anthropic",
 *       "package": "@opencode/ai/providers/anthropic-compatible",
 *       "settings": {
 *         "baseURL": "https://anthropic.example",
 *         "apiKey": "{env:GATEWAY_ANTHROPIC_API_KEY}"
 *       },
 *       "env": ["GATEWAY_ANTHROPIC_API_KEY"],
 *       "models": {
 *         "claude-sonnet-4-5": {
 *           "modelID": "claude-sonnet-4-5",
 *           "name": "Claude Sonnet 4.5",
 *           "limit": { "context": 200000, "output": 64000 },
 *           "capabilities": {
 *             "tools": true,
 *             "input": ["text", "image"],
 *             "output": ["text"],
 *             "reasoning": { "supported": true, "effort": ["low", "high"] }
 *           }
 *         },
 *         "claude-haiku-4-5": {
 *           "modelID": "claude-haiku-4-5",
 *           "name": "Claude Haiku 4.5",
 *           "limit": { "context": 200000, "output": 8192 },
 *           "capabilities": { "tools": true, "input": ["text"], "output": ["text"] }
 *         }
 *       }
 *     }
 *   }
 * }
 *
 * 字段与可选值：
 * - package：@opencode/ai/providers/openai-compatible（Chat）、
 *   @opencode/ai/providers/openai-compatible/responses（Responses）、
 *   @opencode/ai/providers/anthropic-compatible（Anthropic）。
 * - settings.apiKey：明文、{env:变量名}（环境变量引用）、省略（不写密钥）。
 * - headers / env：仅在连接带请求头或选用环境变量密钥时出现。
 * - limit.context / limit.output：仅在提供商或导出上限给出值时出现。
 * - capabilities.tools：仅当提供商声明布尔值时出现。
 * - capabilities.input：["text"] 或 ["text", "image"]；省略表示未声明。
 * - capabilities.output：固定 ["text"]。
 * - capabilities.reasoning：仅推理模型出现；effort 为提供商返回的等级，可能省略。
 * - cost：仅在“包含费用”开启且提供商返回价格时出现，cache 可能省略。
 */
import { targetMetadata } from "../targets.mjs";
import { parseJsonc } from "../util.mjs";
import {
  PROTOCOLS,
  formattedCost,
  mergeHeaders,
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

function buildProvider(entry, options, includeCosts, limits, warnings, managedHeaders = []) {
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
  const headers = mergeHeaders(existing.headers, entry.connection.headers, managedHeaders);
  if (Object.keys(headers).length) provider.headers = headers;
  else delete provider.headers;
  if (options.keyMode === "env") {
    const env = new Set(Array.isArray(existing.env) ? existing.env : []);
    env.add(entry.envVar);
    provider.env = [...env];
  }
  const models = {};
  let cappedCount = 0;
  let contextCappedCount = 0;
  for (const model of entry.models) {
    const key = opencodeModelKey(model.id);
    const applied = resolveModelLimits(model, limits);
    if (applied.capped) cappedCount += 1;
    if (applied.contextCapped) contextCappedCount += 1;
    const next = {
      modelID: model.id,
      name: model.displayName,
      limit: {
        ...(applied.contextWindow !== null ? { context: applied.contextWindow } : {}),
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

export const opencodeAdapter = {
  ...targetMetadata("opencode"),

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
      doc.providers[entry.providerId] = buildProvider(
        entry,
        ctx.options,
        ctx.includeCosts,
        ctx.limits,
        warnings,
        ctx.managedHeaders?.[entry.providerId],
      );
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
