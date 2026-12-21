/*
 * VS Code 适配器：写入 VS Code 用户配置目录的 chatLanguageModels.json，
 * 用本次选中的提供商和模型替换 vendor === "customendpoint" 的自定义端点分组，
 * 其他内置/扩展提供商分组（azure、openai、anthropic 等）原样保留。
 *
 * 生成结果示例（两个提供商，每个两个模型，列出全部可输出字段）：
 *
 * [
 *   {
 *     "name": "Gateway Chat",
 *     "vendor": "customendpoint",
 *     "apiType": "chat-completions",
 *     "models": [
 *       {
 *         "id": "gpt-4o",
 *         "name": "GPT-4o",
 *         "url": "https://gateway.example/v1/chat/completions",
 *         "toolCalling": true,
 *         "vision": true,
 *         "contextWindow": 128000,
 *         "maxOutputTokens": 16000,
 *         "thinking": true,
 *         "supportsReasoningEffort": ["low", "high"],
 *         "reasoningEffortFormat": "chat-completions",
 *         "requestHeaders": {
 *           "Authorization": "Bearer sk-literal-key",
 *           "X-Team": "infra"
 *         }
 *       },
 *       {
 *         "id": "gpt-4o-mini",
 *         "name": "GPT-4o mini",
 *         "url": "https://gateway.example/v1/chat/completions",
 *         "toolCalling": false,
 *         "vision": false,
 *         "contextWindow": 128000,
 *         "maxOutputTokens": 16000
 *       }
 *     ]
 *   },
 *   {
 *     "name": "Gateway Anthropic",
 *     "vendor": "customendpoint",
 *     "apiType": "messages",
 *     "models": [
 *       {
 *         "id": "claude-sonnet-4-5",
 *         "name": "Claude Sonnet 4.5",
 *         "url": "https://anthropic.example/v1/messages",
 *         "toolCalling": true,
 *         "vision": true,
 *         "contextWindow": 200000,
 *         "maxOutputTokens": 64000,
 *         "thinking": true,
 *         "requestHeaders": { "x-api-key": "sk-anthropic-key" }
 *       }
 *     ]
 *   }
 * ]
 *
 * 字段与约定：
 * - 根节点是分组数组；分组由 (vendor, name) 唯一标识。只管理 vendor 为 customendpoint
 *   的分组，其他 vendor 的分组和未知分组字段原样保留。
 * - apiType：chat-completions、responses 或 messages（分组级）。
 * - url：完整端点地址。chat-completions：<base>/chat/completions；
 *   responses：<base>/responses；messages（Anthropic）：<base>/v1/messages。
 * - apiKey：VS Code 的 customendpoint 配置里 apiKey 是密钥字段，只接受 VS Code 自己
 *   密钥库中的 ${input:chat.lm.secret.…} 引用，直接写明文不会被使用。因此：
 *   - 「明文写入」把密钥写入模型级 requestHeaders 的鉴权头：Chat Completions /
 *     Responses 用 Authorization: Bearer <key>，Anthropic Messages 用 x-api-key: <key>；
 *     这些已知鉴权头会抑制 VS Code 默认用 apiKey 生成的鉴权头。
 *   - 「不写密钥」省略 apiKey 与鉴权头（连接自带的自定义请求头仍会写入）。
 * - toolCalling / vision：VS Code 必填布尔值；提供商未声明时写 false，不按模型名猜测。
 * - contextWindow / maxOutputTokens：写出完整上下文窗口与最大输出，VS Code 会用
 *   contextWindow - maxOutputTokens 推导最大输入（maxInputTokens 可省略）。
 *   未声明时用默认值补齐并给出提醒；maxOutputTokens 超过上下文窗口时截断为上下文窗口。
 * - thinking：仅在提供商声明支持推理时写 true。
 * - supportsReasoningEffort / reasoningEffortFormat：仅当提供商返回推理等级时写。
 * - statefulResponses：Responses 协议固定写 false，兼容不保留响应状态的网关。
 * - requestHeaders：模型级自定义请求头，VS Code 会忽略的保留头/非法头会被跳过并提醒。
 */
import path from "node:path";
import { parseJsonc } from "../util.mjs";
import { targetMetadata } from "../targets.mjs";
import { resolveModelLimits, targetBaseUrl } from "./shared.mjs";

const API_TYPE_BY_PROTOCOL = {
  "openai-chat": "chat-completions",
  "openai-responses": "responses",
  anthropic: "messages",
};

const DEFAULT_CONTEXT_WINDOW = 128000;
const DEFAULT_MAX_OUTPUT_TOKENS = 16000;

// VS Code Custom Endpoint 会忽略的保留请求头（api-key / authorization 允许覆盖，不在列表里）。
// 取自 Copilot Chat 扩展的 OpenAIEndpoint 保留头列表；proxy-* / sec-* 另行按前缀过滤。
const VSCODE_RESERVED_HEADERS = new Set([
  "accept-charset",
  "accept-encoding",
  "access-control-request-headers",
  "access-control-request-method",
  "connection",
  "content-length",
  "cookie",
  "date",
  "dnt",
  "expect",
  "host",
  "keep-alive",
  "origin",
  "permissions-policy",
  "referer",
  "te",
  "trailer",
  "transfer-encoding",
  "upgrade",
  "user-agent",
  "via",
  "forwarded",
  "x-forwarded-for",
  "x-forwarded-host",
  "x-forwarded-proto",
  "content-type",
  "openai-intent",
  "x-github-api-version",
  "x-initiator",
  "x-interaction-id",
  "x-interaction-type",
  "x-onbehalf-extension-id",
  "x-request-id",
  "x-vscode-user-agent-library-version",
]);

// 出现这些鉴权头时，VS Code 不再发送由 apiKey 推导出的默认鉴权头。
const AUTH_HEADER_NAMES = new Set(["api-key", "authorization", "x-api-key", "x-goog-api-key", "apikey"]);

const VALID_HEADER_NAME = /^[!#$%&'*+\-.0-9A-Z^_`a-z|~]+$/;
const FORBIDDEN_METHOD_HEADERS = new Set(["x-http-method", "x-http-method-override", "x-method-override"]);
const FORBIDDEN_METHODS = new Set(["connect", "trace", "track"]);

function choosePath(ctx) {
  if (ctx.options?.configPath) return ctx.options.configPath;
  return ctx.configPaths.vscode.config;
}

function isPlainObject(value) {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function endpointUrl(protocol, baseUrl) {
  const base = targetBaseUrl(protocol, baseUrl).replace(/\/+$/, "");
  if (protocol === "anthropic") return `${base}/v1/messages`;
  if (protocol === "openai-responses") return `${base}/responses`;
  return `${base}/chat/completions`;
}

/** VS Code 对自定义请求头的清洗规则；不合法或会被忽略时返回 null。 */
function sanitizeHeader(name, value) {
  if (typeof name !== "string" || typeof value !== "string") return null;
  const headerName = name.trim();
  if (!headerName || headerName.length > 256 || !VALID_HEADER_NAME.test(headerName)) return null;
  const lower = headerName.toLowerCase();
  if (VSCODE_RESERVED_HEADERS.has(lower)) return null;
  if (lower.startsWith("proxy-") || lower.startsWith("sec-")) return null;
  const headerValue = value.trim();
  if (headerValue.length > 8192) return null;
  if (/[\x00-\x1F\x7F]/.test(headerValue) || /[\u200B-\u200D\u202A-\u202E\uFEFF]/.test(headerValue)) return null;
  if (FORBIDDEN_METHOD_HEADERS.has(lower) && FORBIDDEN_METHODS.has(headerValue.toLowerCase())) return null;
  return { name: headerName, lower, value: headerValue };
}

/** 每个提供商的显示名称即 VS Code 分组名，重名时自动加后缀。 */
function uniqueGroupNames(entries, warnings) {
  const used = new Set();
  return entries.map((entry) => {
    const base = String(entry.connection?.label || "").trim() || entry.providerId || "Custom Endpoint";
    let name = base;
    let n = 2;
    while (used.has(name)) name = `${base} (${n++})`;
    if (name !== base) warnings.add(`提供商显示名称「${base}」重复，VS Code 分组名已改为「${name}」。`);
    used.add(name);
    return name;
  });
}

function signedHeader(protocol, apiKey) {
  if (protocol === "anthropic") return { name: "x-api-key", value: apiKey };
  return { name: "Authorization", value: `Bearer ${apiKey}` };
}

/**
 * 组装模型级 requestHeaders：连接自带的鉴权头优先，否则按密钥写法写入密钥；
 * 再合并其余连接请求头，按 VS Code 的限制过滤并最多保留 20 个。
 */
function buildRequestHeaders(entry, ctx, state) {
  const connectionHeaders = isPlainObject(entry.connection.headers) ? entry.connection.headers : {};
  const ordered = [];
  const seen = new Set();
  const add = (rawName, rawValue) => {
    const header = sanitizeHeader(rawName, rawValue);
    if (!header) {
      if (typeof rawName === "string" && rawName.trim()) state.skippedHeaders.add(rawName.trim());
      return;
    }
    if (seen.has(header.lower)) return;
    seen.add(header.lower);
    ordered.push(header);
  };

  const connectionEntries = Object.entries(connectionHeaders);
  // 已知鉴权头放在最前面，避免被 20 个请求头的上限挤掉。
  for (const [name, value] of connectionEntries) {
    if (AUTH_HEADER_NAMES.has(String(name).trim().toLowerCase())) add(name, value);
  }
  const hasConnectionAuth = ordered.length > 0;
  if (!hasConnectionAuth && ctx.options.keyMode === "literal" && entry.apiKey) {
    const auth = signedHeader(entry.connection.protocol, entry.apiKey);
    add(auth.name, auth.value);
    if (ordered.length) state.wroteLiteralKey = true;
  }
  for (const [name, value] of connectionEntries) {
    if (!AUTH_HEADER_NAMES.has(String(name).trim().toLowerCase())) add(name, value);
  }

  const headers = {};
  for (const header of ordered.slice(0, 20)) headers[header.name] = header.value;
  for (const header of ordered.slice(20)) state.skippedHeaders.add(header.name);
  return headers;
}

function reasoningEffortsOf(model) {
  if (model.reasoning === false || !Array.isArray(model.reasoningEfforts)) return [];
  return [
    ...new Set(
      model.reasoningEfforts
        .filter((value) => typeof value === "string")
        .map((value) => value.trim())
        .filter((value) => value && value !== "default" && value !== "none"),
    ),
  ];
}

function buildModel(model, entry, ctx, headers, state) {
  const applied = resolveModelLimits(model, ctx.limits);
  let contextWindow = applied.contextWindow;
  let maxOutput = applied.maxOutput;
  if (contextWindow === null) {
    contextWindow = DEFAULT_CONTEXT_WINDOW;
    state.synthesizedContext += 1;
  }
  if (maxOutput === null) {
    maxOutput = Math.min(DEFAULT_MAX_OUTPUT_TOKENS, Math.max(1, Math.floor(contextWindow / 2)));
    state.synthesizedOutput += 1;
  }
  if (maxOutput > contextWindow) {
    maxOutput = contextWindow;
    state.outputClamped += 1;
  }
  const protocol = entry.connection.protocol;
  const out = {
    id: String(model.id),
    name: String(model.displayName || model.id),
    url: endpointUrl(protocol, entry.connection.baseUrl),
    toolCalling: model.tools === true,
    vision: model.vision === true,
    contextWindow,
    maxOutputTokens: maxOutput,
  };
  if (model.reasoning === true) out.thinking = true;
  const efforts = reasoningEffortsOf(model);
  if (efforts.length) {
    out.supportsReasoningEffort = efforts;
    out.reasoningEffortFormat = API_TYPE_BY_PROTOCOL[protocol];
  }
  if (protocol === "openai-responses") out.statefulResponses = false;
  if (Object.keys(headers).length) out.requestHeaders = { ...headers };
  return {
    entry: out,
    capped: applied.capped,
    contextCapped: applied.contextCapped,
  };
}

export const vscodeAdapter = {
  ...targetMetadata("vscode"),

  detect(ctx) {
    const file = choosePath(ctx);
    const cliPath = ctx.which("code");
    return {
      path: file,
      exists: ctx.pathExists(file),
      installed: cliPath !== null || ctx.pathExists(path.dirname(file)),
      cliPath,
      note: "VS Code 用户配置目录的 chatLanguageModels.json（Custom Endpoint / BYOK 自定义端点）",
    };
  },

  build(ctx) {
    const warnings = new Set();
    const file = choosePath(ctx);
    const existingText = ctx.readFile(file);
    let existing = [];
    if (existingText?.trim()) {
      const doc = parseJsonc(existingText, { label: file }).value;
      if (!Array.isArray(doc)) {
        throw new Error("VS Code 配置文件 chatLanguageModels.json 的根节点必须是 JSON 数组");
      }
      existing = doc;
    }

    const entries = Array.isArray(ctx.entries) ? ctx.entries : [];
    const names = uniqueGroupNames(entries, warnings);

    const existingCustom = existing.filter((group) => isPlainObject(group) && group.vendor === "customendpoint");
    const existingByName = new Map();
    for (const group of existingCustom) {
      const name = typeof group.name === "string" ? group.name : "";
      if (!existingByName.has(name)) existingByName.set(name, group);
    }
    const selectedNames = new Set(names);
    const removed = existingCustom
      .map((group) => (typeof group.name === "string" ? group.name : ""))
      .filter((name) => name && !selectedNames.has(name));
    if (removed.length) {
      warnings.add(`已移除未选中的 VS Code 自定义端点分组：${removed.join("、")}；其他内置/扩展提供商分组保持不变。`);
    }

    const state = {
      capped: 0,
      contextCapped: 0,
      synthesizedContext: 0,
      synthesizedOutput: 0,
      outputClamped: 0,
      wroteLiteralKey: false,
      skippedHeaders: new Set(),
    };
    const builtGroups = new Map();
    let usedResponses = false;

    for (let index = 0; index < entries.length; index += 1) {
      const entry = entries[index];
      const name = names[index];
      const apiType = API_TYPE_BY_PROTOCOL[entry.connection.protocol];
      if (!apiType) {
        warnings.add(`VS Code 不支持 ${entry.connection.protocol} 协议，已跳过 ${entry.connection.label}。`);
        continue;
      }
      if (entry.connection.protocol === "openai-responses") usedResponses = true;

      const existingGroup = existingByName.get(name);
      if (existingGroup && typeof existingGroup.apiKey === "string" && existingGroup.apiKey.trim()) {
        warnings.add(
          `分组「${name}」原有的 apiKey 已被移除：VS Code 的 apiKey 只接受其密钥库引用，ModelPort 在「明文写入」时把密钥写入模型级 requestHeaders，「不写密钥」时省略。`,
        );
      }

      const headers = buildRequestHeaders(entry, ctx, state);
      const models = entry.models.map((model) => {
        const built = buildModel(model, entry, ctx, headers, state);
        if (built.capped) state.capped += 1;
        if (built.contextCapped) state.contextCapped += 1;
        return built.entry;
      });

      // 保留原有分组里 ModelPort 不管理的字段（如 settings）；apiKey、url 与 models 由 ModelPort 接管：
      // 分组级 url 会让 VS Code 改为自动发现模型，必须移除才能使用显式 models 列表。
      const group = { name, vendor: "customendpoint", apiType };
      if (isPlainObject(existingGroup)) {
        for (const [key, value] of Object.entries(existingGroup)) {
          if (["name", "vendor", "apiType", "apiKey", "url", "models"].includes(key)) continue;
          group[key] = value;
        }
      }
      group.models = models;
      builtGroups.set(name, group);
    }

    const next = [];
    const placed = new Set();
    for (const group of existing) {
      if (!isPlainObject(group) || group.vendor !== "customendpoint") {
        next.push(group);
        continue;
      }
      const name = typeof group.name === "string" ? group.name : "";
      if (!builtGroups.has(name) || placed.has(name)) continue;
      placed.add(name);
      next.push(builtGroups.get(name));
    }
    for (const [name, group] of builtGroups) {
      if (!placed.has(name)) next.push(group);
    }

    if (state.contextCapped) {
      warnings.add(`已按最大上下文上限 ${ctx.limits?.maxContext} 截断 ${state.contextCapped} 个模型的 contextWindow。`);
    }
    if (state.capped) {
      warnings.add(`已按最大输出上限 ${ctx.limits?.maxOutput} 截断 ${state.capped} 个模型的 maxOutputTokens。`);
    }
    if (state.synthesizedContext || state.synthesizedOutput) {
      const missing = [];
      if (state.synthesizedContext) missing.push(`${state.synthesizedContext} 个模型未声明上下文窗口`);
      if (state.synthesizedOutput) missing.push(`${state.synthesizedOutput} 个模型未声明最大输出`);
      warnings.add(
        `VS Code 要求每个模型提供上下文与输出上限：${missing.join("、")}，已按默认值补齐（上下文 ${DEFAULT_CONTEXT_WINDOW}，输出取 ${DEFAULT_MAX_OUTPUT_TOKENS} 与上下文窗口一半中的较小值）；可在 ModelPort 中编辑能力或设置导出上限。`,
      );
    }
    if (state.outputClamped) {
      warnings.add(`有 ${state.outputClamped} 个模型的 maxOutputTokens 超过上下文窗口，已截断为与 contextWindow 相同以满足 VS Code 约束。`);
    }
    if (state.skippedHeaders.size) {
      warnings.add(`以下请求头会被 VS Code 忽略或不符合其限制，已跳过：${[...state.skippedHeaders].join("、")}。`);
    }
    if (state.wroteLiteralKey) {
      warnings.add(
        "API Key 会以明文写入 VS Code 的 chatLanguageModels.json（模型级 requestHeaders），请勿提交到公开仓库或启用同步；如之后在 VS Code 中改用 Update API Key，请改选「不写密钥」重新应用或手动移除鉴权头。",
      );
    }

    const notes = [
      "只替换 vendor 为 customendpoint 的分组（models 按本次选择生成），其他内置/扩展提供商分组原样保留。",
      "VS Code 的 apiKey 字段只接受其密钥库引用（${input:chat.lm.secret.…}）；「明文写入」把密钥写入模型级 requestHeaders 的鉴权头（Authorization: Bearer … 或 x-api-key）。",
      "模型必须支持工具调用才会出现在 Agent 模型选择器中；提供商未声明的 toolCalling / vision 会写入 false，可在 ModelPort 中编辑能力或设置导出能力开关。",
      "保存后如模型未立即出现，请重新加载 VS Code 窗口；Copilot harness 下还需启用 chat.agentHost.byokModels.enabled（实验性）。",
    ];
    if (usedResponses) {
      notes.push("Responses 协议的模型写入 statefulResponses: false（每次发送完整历史），以兼容不保留响应状态的网关；使用 OpenAI 官方 stateful Responses 时可手动删除该字段。");
    }

    return {
      files: [
        {
          path: file,
          format: "json",
          content: `${JSON.stringify(next, null, 2)}\n`,
          existing: existingText,
          warnings: [...warnings],
          notes,
        },
      ],
      warnings: [...warnings],
    };
  },
};
