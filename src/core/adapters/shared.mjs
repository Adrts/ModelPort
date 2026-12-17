import { ensureOpenAiBase, stripVersionSuffix } from "../util.mjs";

export const PROTOCOLS = {
  "openai-chat": {
    id: "openai-chat",
    label: "OpenAI Chat Completions",
    short: "Chat",
    hint: "大多数兼容服务；Base URL 通常以 /v1 结尾",
    piApi: "openai-completions",
    opencodePackage: "@opencode/ai/providers/openai-compatible",
  },
  "openai-responses": {
    id: "openai-responses",
    label: "OpenAI Responses",
    short: "Responses",
    hint: "适合需要 Responses API 的客户端；并非所有兼容网关都实现了它",
    piApi: "openai-responses",
    opencodePackage: "@opencode/ai/providers/openai-compatible/responses",
  },
  anthropic: {
    id: "anthropic",
    label: "Anthropic Messages",
    short: "Anthropic",
    hint: "Anthropic Messages 协议；Base URL 填主机根路径或 /anthropic 前缀",
    piApi: "anthropic-messages",
    opencodePackage: "@opencode/ai/providers/anthropic-compatible",
  },
};

export function protocolLabel(protocol) {
  return PROTOCOLS[protocol]?.label || protocol;
}

// ZCode 把这两个前缀留给内置模板与登录账号，自定义提供商不能占用。
// 适配器 build 与导入扫描共用一份，避免两处正则漂移。
export const ZCODE_RESERVED_PROVIDER_ID = /^(builtin:|account:)/;

export function envVarName(entry) {
  if (entry.envVar) return entry.envVar;
  return `${entry.providerId.toUpperCase().replace(/[^A-Z0-9]+/g, "_").replace(/^_+|_+$/g, "") || "PROVIDER"}_API_KEY`;
}

export function opencodeModelKey(id) {
  return String(id).replace(/[#\s]+/g, "-").trim() || "model";
}

/**
 * Merge provider headers while dropping header names that ModelPort wrote on
 * the previous apply and the user has since removed from the connection.
 * Headers that were never managed by ModelPort are preserved.
 */
export function mergeHeaders(existingHeaders, currentHeaders, managedNames = []) {
  const out = existingHeaders && typeof existingHeaders === "object" && !Array.isArray(existingHeaders)
    ? { ...existingHeaders }
    : {};
  const managed = new Set((Array.isArray(managedNames) ? managedNames : []).map((name) => String(name).toLowerCase()));
  if (managed.size) {
    for (const name of Object.keys(out)) {
      if (managed.has(name.toLowerCase())) delete out[name];
    }
  }
  for (const [name, value] of Object.entries(currentHeaders || {})) out[name] = value;
  return out;
}

export function targetBaseUrl(protocol, baseUrl) {
  if (protocol === "anthropic") return stripVersionSuffix(baseUrl, ["v1"]);
  return ensureOpenAiBase(baseUrl);
}

/**
 * Apply the user's export limits. Both contextWindow and maxOutput are written
 * as the effective values: a cap fills in missing metadata and clamps declared
 * values that exceed it, while smaller provider values are preserved.
 */
export function resolveModelLimits(model, limits = {}) {
  const context = Number(model.contextWindow);
  const output = Number(model.maxOutput);
  // DSH（llm-pi-ai）要求容量是正整数；其他目标同样按 token 计数导出。
  const rawContext = Number.isFinite(context) && context > 0 ? Math.round(context) : null;
  const rawOutput = Number.isFinite(output) && output > 0 ? Math.round(output) : null;
  const contextCap = Number(limits?.maxContext);
  const hasContextCap = Number.isFinite(contextCap) && contextCap > 0;
  const contextCapValue = hasContextCap ? Math.round(contextCap) : null;
  const contextWindow = rawContext === null
    ? contextCapValue
    : hasContextCap
      ? Math.min(rawContext, contextCapValue)
      : rawContext;
  const cap = Number(limits?.maxOutput);
  const hasCap = Number.isFinite(cap) && cap > 0;
  const capValue = hasCap ? Math.round(cap) : null;
  const maxOutput = rawOutput === null
    ? capValue
    : hasCap
      ? Math.min(rawOutput, capValue)
      : rawOutput;
  return {
    rawContext,
    contextWindow,
    rawOutput,
    maxOutput,
    contextCapped: contextWindow !== null && rawContext !== null && contextWindow < rawContext,
    capped: maxOutput !== null && rawOutput !== null && maxOutput < rawOutput,
  };
}

export function formattedCost(model) {
  const c = model.cost;
  if (!c || !Number.isFinite(c.input) || !Number.isFinite(c.output)) return null;
  return {
    input: c.input,
    output: c.output,
    cacheRead: Number.isFinite(c.cacheRead) ? c.cacheRead : 0,
    cacheWrite: Number.isFinite(c.cacheWrite) ? c.cacheWrite : 0,
  };
}

export function opencodeCapabilities(model) {
  const caps = {};
  if (typeof model.tools === "boolean") caps.tools = model.tools;
  if (typeof model.vision === "boolean") caps.input = model.vision ? ["text", "image"] : ["text"];
  caps.output = ["text"];
  if (model.reasoning === true) {
    const reasoning = { supported: true };
    if (Array.isArray(model.reasoningEfforts) && model.reasoningEfforts.length) {
      const efforts = model.reasoningEfforts.filter((x) => typeof x === "string" && x !== "none" && x !== "default");
      if (efforts.length) reasoning.effort = efforts;
    }
    caps.reasoning = reasoning;
  }
  return caps;
}


