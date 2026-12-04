/*
 * ZCode 适配器：写入 ~/.zcode/v2/provider_config.json 的 providerRules，
 * 并把选中模型的上下文窗口与最大输出写入 modelConfigRules.providerModelRules。
 * 用本次选择替换 ModelPort 管理的自定义提供商和模型规则；官方 builtin/account、
 * bigmodel 等条目以及默认模型选择保留。
 *
 * 生成结果示例（两个提供商，每个两个模型；enabled/logo/visibility、
 * inputFormat/reasoningLevel、defaultModelSelection 为已有值时原样保留）：
 *
 * {
 *   "schemaVersion": 1,
 *   "config": {
 *     "providerOrder": ["gateway-chat", "gateway-anthropic"],
 *     "providerConfigRules": {
 *       "providerRules": [
 *         {
 *           "providerId": "gateway-chat",
 *           "providerName": "Gateway Chat",
 *           "enabled": true,
 *           "config": {
 *             "group": "standard-personal",
 *             "logo": "https://gateway.example/logo.png",
 *             "visibility": "visible",
 *             "access": { "type": "api-key", "apiKey": "sk-literal-key" },
 *             "api": {
 *               "type": "openai-chat-completions",
 *               "baseUrl": "https://gateway.example/v1",
 *               "headers": { "X-Team": "infra" }
 *             },
 *             "personalModelIds": ["gpt-4o", "gpt-4o-mini"],
 *             "modelOrder": ["gpt-4o", "gpt-4o-mini"]
 *           }
 *         },
 *         {
 *           "providerId": "gateway-anthropic",
 *           "providerName": "Gateway Anthropic",
 *           "config": {
 *             "group": "standard-personal",
 *             "access": { "type": "api-key", "apiKey": "sk-anthropic-key" },
 *             "api": {
 *               "type": "anthropic-messages",
 *               "baseUrl": "https://anthropic.example"
 *             },
 *             "personalModelIds": ["claude-sonnet-4-5", "claude-haiku-4-5"],
 *             "modelOrder": ["claude-sonnet-4-5", "claude-haiku-4-5"]
 *           }
 *         }
 *       ]
 *     },
 *     "modelConfigRules": {
 *       "providerModelRules": [
 *         {
 *           "modelId": "gpt-4o",
 *           "config": {
 *             "properties": {
 *               "contextWindow": 128000,
 *               "inputFormat": { "supportsImage": true, "supportsVideo": false, "supportsPdf": false },
 *               "supportsJsonSchemaOutput": true,
 *               "supportsNativeWebSearch": true,
 *               "supportsMidConversationSystem": true
 *             },
 *             "optionSpecs": {
 *               "reasoningLevel": { "values": ["low", "high"], "map": "{\"reasoning_effort\": reasoningLevel}" },
 *               "maxOutputTokens": { "max": 16384 }
 *             }
 *           },
 *           "providerId": "gateway-chat"
 *         },
 *         {
 *           "modelId": "gpt-4o-mini",
 *           "config": {
 *             "properties": { "contextWindow": 128000 },
 *             "optionSpecs": { "maxOutputTokens": { "max": 16384 } }
 *           },
 *           "providerId": "gateway-chat"
 *         },
 *         {
 *           "modelId": "claude-sonnet-4-5",
 *           "config": {
 *             "properties": { "contextWindow": 200000 },
 *             "optionSpecs": { "maxOutputTokens": { "max": 64000 } }
 *           },
 *           "providerId": "gateway-anthropic"
 *         },
 *         {
 *           "modelId": "claude-haiku-4-5",
 *           "config": {
 *             "properties": { "contextWindow": 200000 },
 *             "optionSpecs": { "maxOutputTokens": { "max": 8192 } }
 *           },
 *           "providerId": "gateway-anthropic"
 *         }
 *       ],
 *       "manualProviderModelRules": []
 *     },
 *     "defaultModelSelection": { "providerId": "gateway-chat", "modelId": "gpt-4o" }
 *   }
 * }
 *
 * 字段与可选值：
 * - schemaVersion：固定 1；其他版本会拒绝写入。
 * - api.type：openai-chat-completions、openai-responses、anthropic-messages 三选一。
 * - access.type：固定 api-key；apiKey 只能是明文，没有环境变量引用写法。
 *   “不写密钥”时只保留 { "type": "api-key" }。
 * - visibility：visible 或 hidden（原样保留，hidden 会给出提醒）。
 * - enabled：布尔值（原样保留，false 会给出提醒）。
 * - logo：已有值原样保留。
 * - api.headers：仅在连接带请求头或已有配置带请求头时出现。
 * - personalModelIds / modelOrder：本次选中的模型 ID，两者顺序一致。
 * - providerModelRules：按选中的模型写 contextWindow 与 maxOutputTokens.max；
 *   已有规则里的其他 Smart 配置字段原样保留。
 * - inputFormat：由提供商的 architecture.input_modalities 推导
 *   supportsImage / supportsVideo / supportsPdf；未声明的项不写。
 * - supportsJsonSchemaOutput / supportsNativeWebSearch：由 supported_parameters
 *   里的 structured_outputs / web_search_options 推导。
 * - supportsMidConversationSystem：提供商接口通常不声明，由 ModelPort 的手动
 *   能力开关或逐模型设置写入。
 * - reasoningLevel：仅在提供商返回 reasoning_efforts / reasoning_options 时写，
 *   map 按协议取 ZCode 内置写法；已有自定义 map 优先保留。
 * - manualProviderModelRules：原样保留；同一模型不能同时出现在两个列表，
 *   手动配置优先（此时 ModelPort 不写自动规则）。
 * - defaultModelSelection：原样保留。
 * - ZCode 对没有内置规则的模型默认按 1M 上下文处理，写入实际值后容量与
 *   自动压缩时机才正确；maxOutputTokens.max 为单次回复的输出上限。
 * - 最大输出为 0 且提供商未声明时，清掉旧的 maxOutputTokens 并交给 ZCode
 *   推荐值（与 Pi/DSH 省略 maxTokens 一致）；规则里已无其他字段时整条移除。
 */
import { parseJsonc } from "../util.mjs";
import { targetMetadata } from "../targets.mjs";
import { resolveModelLimits, targetBaseUrl, ZCODE_RESERVED_PROVIDER_ID } from "./shared.mjs";

// ModelPort 协议 → ZCode 个人配置里的 config.api.type。
const API_TYPE_BY_PROTOCOL = {
  "openai-chat": "openai-chat-completions",
  "openai-responses": "openai-responses",
  "anthropic": "anthropic-messages",
};

function asObject(value) {
  return value && typeof value === "object" && !Array.isArray(value) ? value : {};
}

/**
 * ModelPort 管理的自定义提供商规则：非内置/登录账号、无模板、group 为
 * standard-personal（或缺省）。官方 builtin/account、bigmodel 等条目属于
 * ZCode 自身设置，写入时保留。
 */
function isManagedRule(rule) {
  const value = asObject(rule);
  const providerId = typeof value.providerId === "string" ? value.providerId : "";
  if (!providerId || ZCODE_RESERVED_PROVIDER_ID.test(providerId)) return false;
  if (typeof value.templateId === "string") return false;
  const group = asObject(value.config).group;
  return !group || group === "standard-personal";
}

function choosePath(ctx) {
  if (ctx.options?.configPath) return ctx.options.configPath;
  return ctx.configPaths.zcode.config;
}

/** 模型 id 列表：去重、保序。 */
function modelIds(entry) {
  const seen = new Set();
  const ids = [];
  for (const model of entry.models) {
    const id = String(model.id || "").trim();
    if (!id || seen.has(id)) continue;
    seen.add(id);
    ids.push(id);
  }
  return ids;
}

// ZCode 内置的推理参数映射，按协议各取一份；仅在提供商明确给出推理等级时使用。
const REASONING_MAP_BY_PROTOCOL = {
  "openai-chat": '{"reasoning_effort": reasoningLevel}',
  "openai-responses": '{"reasoning": {"effort": reasoningLevel}}',
  "anthropic": '{"output_config": {"effort": reasoningLevel}}',
};

/** 提供商声明的输入模态 → ZCode 的 inputFormat；未声明的项不写，保留 Smart 配置。 */
function inputFormatOf(model) {
  const inputs = Array.isArray(model.modalities?.input)
    ? model.modalities.input.map((value) => String(value).toLowerCase())
    : [];
  const format = {};
  if (typeof model.vision === "boolean") format.supportsImage = model.vision;
  else if (inputs.length) format.supportsImage = inputs.includes("image");
  if (typeof model.video === "boolean") format.supportsVideo = model.video;
  else if (inputs.length) format.supportsVideo = inputs.includes("video");
  if (typeof model.pdf === "boolean") format.supportsPdf = model.pdf;
  else if (inputs.length) format.supportsPdf = inputs.includes("pdf") || inputs.includes("file");
  return format;
}

function reasoningLevelsOf(model) {
  const values = Array.isArray(model.reasoningEfforts) ? model.reasoningEfforts : [];
  return [...new Set(values.filter((value) => typeof value === "string" && value.trim() && value !== "default"))];
}

/**
 * providerModelRules 里的单模型规则。官方只要求写想覆盖的字段，所以保留
 * 已有规则里的其他 Smart 配置，只覆盖 ModelPort 能从提供商拿到的部分：
 * 上下文窗口、最大输出、输入类型、模型能力和推理等级。最大输出为空时
 * 清掉旧值，让 ZCode 回退到推荐配置，与 Pi/DSH 省略 maxTokens 的行为一致。
 */
function buildModelRule(entry, model, limits, existingRule) {
  const applied = resolveModelLimits(model, limits);
  const existingConfig = asObject(existingRule?.config);
  const config = { ...existingConfig };

  const properties = { ...asObject(existingConfig.properties) };
  if (applied.rawContext !== null) properties.contextWindow = applied.rawContext;
  const inputFormat = inputFormatOf(model);
  if (Object.keys(inputFormat).length) {
    properties.inputFormat = { ...asObject(properties.inputFormat), ...inputFormat };
  }
  if (typeof model.structuredOutput === "boolean") {
    properties.supportsJsonSchemaOutput = model.structuredOutput;
  }
  if (typeof model.webSearch === "boolean") {
    properties.supportsNativeWebSearch = model.webSearch;
  }
  if (typeof model.midConversationSystem === "boolean") {
    properties.supportsMidConversationSystem = model.midConversationSystem;
  }
  if (Object.keys(properties).length) config.properties = properties;
  else delete config.properties;

  const optionSpecs = { ...asObject(existingConfig.optionSpecs) };
  if (applied.maxOutput !== null) {
    optionSpecs.maxOutputTokens = { ...asObject(optionSpecs.maxOutputTokens), max: applied.maxOutput };
  } else {
    delete optionSpecs.maxOutputTokens;
  }
  const levels = reasoningLevelsOf(model);
  if (levels.length) {
    const existingLevel = asObject(optionSpecs.reasoningLevel);
    optionSpecs.reasoningLevel = {
      values: levels,
      map:
        typeof existingLevel.map === "string" && existingLevel.map.trim()
          ? existingLevel.map
          : REASONING_MAP_BY_PROTOCOL[entry.connection.protocol] ?? REASONING_MAP_BY_PROTOCOL["openai-chat"],
    };
  } else if (model.reasoning === false) {
    delete optionSpecs.reasoningLevel;
  }
  if (Object.keys(optionSpecs).length) config.optionSpecs = optionSpecs;
  else delete config.optionSpecs;

  if (!Object.keys(config).length) {
    return { rule: null, remove: Boolean(existingRule), capped: false };
  }
  return {
    rule: { modelId: String(model.id), config, providerId: entry.providerId },
    remove: false,
    capped: applied.capped,
  };
}

/**
 * 个人配置里该提供商的 providerRule。官方手册要求规则与 config 的字段集合严格对齐，
 * 多写一个未知键 ZCode 就会忽略整份个人配置，所以这里刻意不透传已有规则中的未知字段。
 */
function buildRule(entry, options, warnings, existingRule) {
  const apiKey = options.keyMode === "none" || !entry.apiKey ? null : entry.apiKey;
  if (!apiKey) {
    warnings.add(
      "未写入 apiKey：ZCode 的自定义提供商需要密钥才能调用，请在 ZCode 的模型设置里补填，或保存该提供商的密钥后重新应用。",
    );
  } else {
    warnings.add("API Key 会以明文写入 ZCode 的 provider_config.json，请勿把该文件提交到公开仓库或分享给他人。");
  }

  const existingConfig = asObject(existingRule?.config);
  const config = { group: "standard-personal" };
  if (existingConfig.logo) config.logo = existingConfig.logo;
  if (typeof existingConfig.visibility === "string") config.visibility = existingConfig.visibility;
  // 与 ZCode 自己的写法一致：没有密钥时只写 type，由 ZCode 在设置里提示补填。
  config.access = { type: "api-key", ...(apiKey ? { apiKey } : {}) };

  // 已有的请求头（可能是用户在 ZCode 内设置的）原样保留，本次连接的请求头覆盖同名项。
  const existingApi = asObject(existingConfig.api);
  const api = {
    // planner 已按 compatibleProtocols 过滤，理论上不会缺表；兜底为 ZCode 的默认类型。
    type: API_TYPE_BY_PROTOCOL[entry.connection.protocol] ?? "openai-chat-completions",
    baseUrl: targetBaseUrl(entry.connection.protocol, entry.connection.baseUrl),
  };
  const headers = { ...asObject(existingApi.headers), ...(entry.connection.headers || {}) };
  if (Object.keys(headers).length) api.headers = headers;
  config.api = api;

  const ids = modelIds(entry);
  config.personalModelIds = ids;
  config.modelOrder = ids;

  // 停用与隐藏是用户在 ZCode 里做的选择，不替他们改，但要提醒这可能正是“看不到模型”的原因。
  if (existingRule?.enabled === false) {
    warnings.add(`提供商 ${entry.providerId} 在 ZCode 配置里是停用状态（enabled: false），已原样保留；若写入后用不了，请在 ZCode 的模型设置里启用它。`);
  }
  if (existingConfig.visibility === "hidden") {
    warnings.add(`提供商 ${entry.providerId} 在 ZCode 配置里是隐藏状态（visibility: hidden），已原样保留；若模型选择器里看不到，请在 ZCode 的模型设置里取消隐藏。`);
  }

  const label = String(entry.connection.label || "").trim();
  return {
    providerId: entry.providerId,
    ...(label ? { providerName: label } : {}),
    ...(typeof existingRule?.enabled === "boolean" ? { enabled: existingRule.enabled } : {}),
    config,
  };
}

export const zcodeAdapter = {
  ...targetMetadata("zcode"),

  detect(ctx) {
    const path = choosePath(ctx);
    const cliPath = ctx.which("zcode");
    return {
      path,
      exists: ctx.pathExists(path),
      installed: cliPath !== null || ctx.pathExists(ctx.configPaths.zcode.credentials),
      cliPath,
      note: "个人配置 ~/.zcode/v2/provider_config.json（可用 ZCODE_PERSONAL_PROVIDER_CONFIG_FILE 覆盖）",
    };
  },

  build(ctx) {
    const warnings = new Set();
    const path = choosePath(ctx);
    const existingText = ctx.readFile(path);
    let source = {};
    if (existingText?.trim()) {
      const doc = parseJsonc(existingText, { label: path }).value;
      if (!doc || typeof doc !== "object" || Array.isArray(doc)) {
        throw new Error("ZCode 配置文件根节点必须是 JSON 对象");
      }
      // 版本对不上时绝不改写：按旧结构写回去可能丢字段，而字段一错 ZCode 就会忽略整份个人配置。
      if (doc.schemaVersion !== 1) {
        throw new Error(
          `ZCode 配置的 schemaVersion 为 ${doc.schemaVersion ?? "缺失"}，ModelPort 目前只支持 1，已拒绝写入以免写坏配置。`,
        );
      }
      source = asObject(doc.config);
    }

    const existingRules = Array.isArray(asObject(source.providerConfigRules).providerRules)
      ? asObject(source.providerConfigRules).providerRules
      : [];
    const selectedIds = new Set(ctx.entries.map((entry) => entry.providerId));
    const managedIds = new Set(
      existingRules.filter(isManagedRule).map((rule) => asObject(rule).providerId),
    );
    const nonManagedIds = new Set(
      existingRules.filter((rule) => !isManagedRule(rule)).map((rule) => asObject(rule).providerId),
    );
    // 与 OpenCode / Pi / DSH 一致：用本次选择替换自定义提供商列表。
    const rules = existingRules.filter(
      (rule) => !isManagedRule(rule) || selectedIds.has(asObject(rule).providerId),
    );
    const order = (Array.isArray(source.providerOrder) ? source.providerOrder : []).filter(
      (id) => !managedIds.has(id) || selectedIds.has(id),
    );

    const selectedModelKeys = new Set();
    for (const entry of ctx.entries) {
      for (const id of modelIds(entry)) selectedModelKeys.add(`${entry.providerId}\u0000${id}`);
    }
    const keepModelRule = (rule) => {
      const value = asObject(rule);
      const providerId = typeof value.providerId === "string" ? value.providerId : "";
      const modelId = typeof value.modelId === "string" ? value.modelId : "";
      if (!providerId || !modelId) return true;
      if (nonManagedIds.has(providerId) || ZCODE_RESERVED_PROVIDER_ID.test(providerId)) return true;
      return selectedModelKeys.has(`${providerId}\u0000${modelId}`);
    };

    // providerModelRules 只覆盖想改的字段；manualProviderModelRules 是 ZCode
    // 里关闭 Smart 配置后的完整模型参数，两者不能同时出现同一个模型。
    const modelRules = asObject(source.modelConfigRules);
    const providerModelRules = (Array.isArray(modelRules.providerModelRules) ? modelRules.providerModelRules : [])
      .filter(keepModelRule);
    const manualModelRules = (Array.isArray(modelRules.manualProviderModelRules) ? modelRules.manualProviderModelRules : [])
      .filter(keepModelRule);
    const manualModelKeys = new Set();
    for (const manualRule of manualModelRules) {
      const item = asObject(manualRule);
      if (typeof item.providerId === "string" && typeof item.modelId === "string") {
        manualModelKeys.add(`${item.providerId}\u0000${item.modelId}`);
      }
    }
    let cappedCount = 0;

    for (const entry of ctx.entries) {
      if (ZCODE_RESERVED_PROVIDER_ID.test(entry.providerId)) {
        warnings.add(
          `已跳过 ${entry.providerId}：ZCode 把 builtin:/account: 前缀留给内置提供商与登录账号，请在 ModelPort 里换一个提供商标识。`,
        );
        continue;
      }
      const index = rules.findIndex((rule) => asObject(rule).providerId === entry.providerId);
      const rule = buildRule(entry, ctx.options, warnings, index >= 0 ? rules[index] : null);
      if (index >= 0) rules[index] = rule;
      else rules.push(rule);
      if (!order.includes(entry.providerId)) order.push(entry.providerId);

      for (const model of entry.models) {
        const modelId = String(model.id || "").trim();
        if (!modelId) continue;
        const key = `${entry.providerId}\u0000${modelId}`;
        const ruleIndex = providerModelRules.findIndex((item) => {
          const value = asObject(item);
          return value.providerId === entry.providerId && value.modelId === modelId;
        });
        if (manualModelKeys.has(key)) {
          // 官方手册：同一模型不能同时出现在智能与手动两个列表，手动值优先。
          if (ruleIndex >= 0) providerModelRules.splice(ruleIndex, 1);
          warnings.add(
            `模型 ${entry.providerId}/${modelId} 在 ZCode 里是手动配置（manualProviderModelRules），已保留手动值，未写入上下文与输出上限。`,
          );
          continue;
        }
        const { rule: modelRule, remove, capped } = buildModelRule(
          entry,
          model,
          ctx.limits,
          ruleIndex >= 0 ? providerModelRules[ruleIndex] : null,
        );
        if (capped) cappedCount += 1;
        if (remove) {
          if (ruleIndex >= 0) providerModelRules.splice(ruleIndex, 1);
          continue;
        }
        if (!modelRule) continue;
        if (ruleIndex >= 0) providerModelRules[ruleIndex] = modelRule;
        else providerModelRules.push(modelRule);
      }
    }

    if (cappedCount) {
      warnings.add(`已按最大输出上限 ${ctx.limits?.maxOutput} 截断 ${cappedCount} 个模型的 maxOutputTokens.max。`);
    }

    const next = {
      schemaVersion: 1,
      config: {
        providerOrder: order,
        providerConfigRules: { providerRules: rules },
        modelConfigRules: {
          providerModelRules,
          manualProviderModelRules: manualModelRules,
        },
        ...(source.defaultModelSelection !== undefined ? { defaultModelSelection: source.defaultModelSelection } : {}),
      },
    };

    return {
      files: [
        {
          path,
          format: "json",
          content: `${JSON.stringify(next, null, 2)}\n`,
          existing: existingText,
          warnings: [...warnings],
          notes: [
            "用本次选中的提供商和模型替换自定义 providerRules / providerModelRules；官方 builtin/account、bigmodel 等条目和默认模型选择保持不变。",
            "ZCode 每秒检查一次这个文件，应用后自动生效，不需要重启；在模型选择器里选择对应模型即可。",
          ],
        },
      ],
      warnings: [...warnings],
    };
  },
};
