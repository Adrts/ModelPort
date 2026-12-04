/*
 * ZCode 适配器：写入 ~/.zcode/v2/provider_config.json 的 providerRules。
 * 只新增/更新选中的提供商及其模型 ID，保留其他提供商、模型规则和默认模型。
 *
 * 生成结果示例（两个提供商，每个两个模型；enabled/logo/visibility、
 * modelConfigRules、defaultModelSelection 为已有值时原样保留）：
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
 *           "providerId": "gateway-chat",
 *           "modelId": "gpt-4o",
 *           "config": { "properties": { "contextWindow": 128000 } }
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
 * - modelConfigRules / defaultModelSelection：ModelPort 不生成，原样保留。
 */
import { parseJsonc } from "../util.mjs";
import { targetMetadata } from "../targets.mjs";
import { targetBaseUrl, ZCODE_RESERVED_PROVIDER_ID } from "./shared.mjs";

// ModelPort 协议 → ZCode 个人配置里的 config.api.type。
const API_TYPE_BY_PROTOCOL = {
  "openai-chat": "openai-chat-completions",
  "openai-responses": "openai-responses",
  "anthropic": "anthropic-messages",
};

function asObject(value) {
  return value && typeof value === "object" && !Array.isArray(value) ? value : {};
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

    const existingRules = asObject(source.providerConfigRules).providerRules;
    const rules = Array.isArray(existingRules) ? [...existingRules] : [];
    const order = Array.isArray(source.providerOrder) ? [...source.providerOrder] : [];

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
    }

    const modelRules = source.modelConfigRules;
    const next = {
      schemaVersion: 1,
      config: {
        providerOrder: order,
        providerConfigRules: { providerRules: rules },
        modelConfigRules:
          modelRules && typeof modelRules === "object" && !Array.isArray(modelRules)
            ? modelRules
            : { providerModelRules: [], manualProviderModelRules: [] },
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
            "只新增/更新 providerRules 中本次选中的提供商及其模型 ID；其他提供商（含官方 zai/bigmodel 的覆盖规则）、模型规则与默认模型选择保持不变。",
            "ZCode 每秒检查一次这个文件，应用后自动生效，不需要重启；在模型选择器里选择对应模型即可。",
          ],
        },
      ],
      warnings: [...warnings],
    };
  },
};
