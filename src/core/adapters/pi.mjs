import { parseJsonc } from "../util.mjs";
import { PROTOCOLS, formattedCost, resolveModelLimits, targetBaseUrl } from "./shared.mjs";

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
    ...(applied.rawContext !== null ? { contextWindow: applied.rawContext } : {}),
    ...(applied.maxOutput !== null ? { maxTokens: applied.maxOutput } : {}),
  };
  if (includeCosts && model.cost) {
    const cost = formattedCost(model);
    if (cost) entry.cost = cost;
  }
  return { entry, capped: applied.capped };
}

export const piAdapter = {
  id: "pi",
  name: "Pi",
  short: "Pi",
  description: "极简、可扩展的终端 Agent（earendil-works/pi）。",
  homepage: "https://pi.dev",
  compatibleProtocols: Object.keys(PROTOCOLS),
  cliNames: ["pi"],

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
      if (Object.keys(entry.connection.headers || {}).length) {
        provider.headers = { ...(existing.headers || {}), ...entry.connection.headers };
      }
      const byId = new Map();
      const existingModels = Array.isArray(existing.models) ? existing.models : [];
      for (const model of existingModels) {
        if (model && typeof model.id === "string") byId.set(model.id, model);
      }
      for (const model of entry.models) {
        const built = buildModel(model, ctx.includeCosts, ctx.limits);
        if (built.capped) cappedCount += 1;
        byId.set(model.id, { ...(byId.get(model.id) || {}), ...built.entry });
      }
      provider.models = [...byId.values()];
      modelsDoc.providers[entry.providerId] = provider;
    }

    if (ctx.options.keyMode === "literal") {
      warnings.add("如果 Pi 的 auth.json 中保存了同一提供商的凭据，auth.json 会优先于 models.json 中的 apiKey。");
    }
    if (cappedCount) {
      warnings.add(
        `已按最大输出上限 ${ctx.limits?.maxOutput} 截断 ${cappedCount} 个模型；Pi 的 contextWindow 按${ctx.limits?.contextMode === "window" ? "整体窗口" : "最大输入"}写入。`,
      );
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
