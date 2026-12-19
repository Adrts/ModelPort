/*
 * Pi 适配器：写入 ~/.pi/agent/models.json 的 providers（不碰 settings.json）。
 *
 * 生成结果示例（两个提供商，每个两个模型，列出全部可输出字段）：
 *
 * {
 *   "$schema": "https://pi.dev/schemas/models.schema.json",
 *   "providers": {
 *     "gateway-chat": {
 *       "name": "Gateway Chat",
 *       "baseUrl": "https://gateway.example/v1",
 *       "api": "openai-completions",
 *       "apiKey": "sk-literal-key",
 *       "headers": { "X-Team": "infra" },
 *       "models": [
 *         {
 *           "id": "gpt-4o",
 *           "name": "GPT-4o",
 *           "reasoning": true,
 *           "input": ["text", "image"],
 *           "contextWindow": 128000,
 *           "maxTokens": 16384,
 *           "cost": { "input": 2.5, "output": 10, "cacheRead": 1.25, "cacheWrite": 1.25 }
 *         },
 *         {
 *           "id": "gpt-4o-mini",
 *           "name": "GPT-4o mini",
 *           "reasoning": false,
 *           "input": ["text"],
 *           "contextWindow": 128000
 *         }
 *       ]
 *     },
 *     "gateway-anthropic": {
 *       "name": "Gateway Anthropic",
 *       "baseUrl": "https://anthropic.example",
 *       "api": "anthropic-messages",
 *       "apiKey": "$GATEWAY_ANTHROPIC_API_KEY",
 *       "models": [
 *         {
 *           "id": "claude-sonnet-4-5",
 *           "name": "Claude Sonnet 4.5",
 *           "reasoning": true,
 *           "input": ["text", "image"],
 *           "contextWindow": 200000,
 *           "maxTokens": 64000
 *         },
 *         {
 *           "id": "claude-haiku-4-5",
 *           "name": "Claude Haiku 4.5",
 *           "reasoning": false,
 *           "input": ["text"],
 *           "contextWindow": 200000,
 *           "maxTokens": 8192
 *         }
 *       ]
 *     }
 *   }
 * }
 *
 * 字段与可选值：
 * - api：openai-completions、openai-responses、anthropic-messages 三选一。
 * - apiKey：明文、$变量名（环境变量引用）、省略（不写密钥）。
 * - headers：仅在连接带请求头时出现。
 * - reasoning：仅当提供商声明布尔值时出现。
 * - input：["text"] 或 ["text", "image"]；省略表示未声明。
 * - contextWindow / maxTokens：仅在提供商或导出上限给出值时出现。
 * - cost：仅在“包含费用”开启且提供商返回价格时出现。
 */
import { parseJsonc } from "../util.mjs";
import { targetMetadata } from "../targets.mjs";
import { PROTOCOLS, formattedCost, mergeHeaders, resolveModelLimits, targetBaseUrl } from "./shared.mjs";

function choosePaths(ctx) {
  const base = ctx.configPaths.pi;
  return { models: ctx.options?.configPath || base.models };
}

function buildModel(model, includeCosts, limits) {
  const applied = resolveModelLimits(model, limits);
  const entry = {
    id: model.id,
    name: model.displayName,
    ...(typeof model.reasoning === "boolean" ? { reasoning: model.reasoning } : {}),
    ...(typeof model.vision === "boolean" ? { input: model.vision ? ["text", "image"] : ["text"] } : {}),
    ...(applied.contextWindow !== null ? { contextWindow: applied.contextWindow } : {}),
    ...(applied.maxOutput !== null ? { maxTokens: applied.maxOutput } : {}),
  };
  if (includeCosts && model.cost) {
    const cost = formattedCost(model);
    if (cost) entry.cost = cost;
  }
  return { entry, capped: applied.capped, contextCapped: applied.contextCapped };
}

export const piAdapter = {
  ...targetMetadata("pi"),

  detect(ctx) {
    const paths = choosePaths(ctx);
    return {
      path: paths.models,
      exists: ctx.pathExists(paths.models),
      installed: ctx.which("pi") !== null,
      cliPath: ctx.which("pi"),
      note: "配置目录 ~/.pi/agent（可用 PI_CODING_AGENT_DIR 覆盖）",
    };
  },

  build(ctx) {
    const warnings = new Set();
    let cappedCount = 0;
    let contextCappedCount = 0;
    const paths = choosePaths(ctx);
    const existingModelsText = ctx.readFile(paths.models);
    let modelsDoc = { $schema: "https://pi.dev/schemas/models.schema.json" };
    if (existingModelsText?.trim()) {
      modelsDoc = parseJsonc(existingModelsText, { label: paths.models }).value;
      if (!modelsDoc || typeof modelsDoc !== "object" || Array.isArray(modelsDoc)) {
        throw new Error("Pi models.json 根节点必须是 JSON 对象");
      }
    }
    modelsDoc.$schema = modelsDoc.$schema || "https://pi.dev/schemas/models.schema.json";
    if (!modelsDoc.providers || typeof modelsDoc.providers !== "object" || Array.isArray(modelsDoc.providers)) {
      modelsDoc.providers = {};
    }
    const selectedIds = new Set(ctx.entries.map((entry) => entry.providerId));
    for (const providerId of Object.keys(modelsDoc.providers)) {
      if (!selectedIds.has(providerId)) delete modelsDoc.providers[providerId];
    }
    for (const provider of Object.values(modelsDoc.providers)) {
      if (provider && typeof provider === "object" && !Array.isArray(provider)) provider.models = [];
    }

    for (const entry of ctx.entries) {
      const existing = modelsDoc.providers[entry.providerId] || {};
      const provider = {
        ...existing,
        name: entry.connection.label,
        baseUrl: targetBaseUrl(entry.connection.protocol, entry.connection.baseUrl),
        api: PROTOCOLS[entry.connection.protocol].piApi,
      };
      if (ctx.options.keyMode === "env") {
        provider.apiKey = `$${entry.envVar}`;
        warnings.add(`环境变量 ${entry.envVar} 必须在启动 Pi 前设置；models.json 中的 $${entry.envVar} 会在请求时读取。`);
      } else if (ctx.options.keyMode === "none" || !entry.apiKey) {
        delete provider.apiKey;
      } else {
        provider.apiKey = entry.apiKey;
        warnings.add("API Key 会以明文写入 Pi 的 models.json，请勿提交到公开仓库。");
      }
      const headers = mergeHeaders(
        existing.headers,
        entry.connection.headers,
        ctx.managedHeaders?.[entry.providerId],
      );
      if (Object.keys(headers).length) provider.headers = headers;
      else delete provider.headers;
      provider.models = entry.models.map((model) => {
        const built = buildModel(model, ctx.includeCosts, ctx.limits);
        if (built.capped) cappedCount += 1;
        if (built.contextCapped) contextCappedCount += 1;
        return built.entry;
      });
      modelsDoc.providers[entry.providerId] = provider;
    }

    if (ctx.options.keyMode === "literal" && ctx.entries.some((entry) => entry.apiKey)) {
      warnings.add("如果 Pi 的 auth.json 中保存了同一提供商的凭据，auth.json 会优先于 models.json 中的 apiKey。");
    }
    if (contextCappedCount) {
      warnings.add(`已按最大上下文上限 ${ctx.limits?.maxContext} 截断 ${contextCappedCount} 个模型的 contextWindow。`);
    }
    if (cappedCount) {
      warnings.add(`已按最大输出上限 ${ctx.limits?.maxOutput} 截断 ${cappedCount} 个模型的 maxTokens。`);
    }

    return {
      files: [
        {
          path: paths.models,
          format: "json",
          content: `${JSON.stringify(modelsDoc, null, 2)}\n`,
          existing: existingModelsText,
          warnings: [...warnings],
          notes: [
            "只更新 models.json；providers 与 models 只保留本次选中的提供商和模型，不修改 Pi 的 settings.json 等框架设置。",
            "在 Pi 中执行 /reload，或重启 Pi 以加载新模型。",
          ],
        },
      ],
      warnings: [...warnings],
    };
  },
};
