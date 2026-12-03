import { ensureOpenAiBase, slugify, stripVersionSuffix } from "../util.mjs";

export const PROTOCOLS = {
  "openai-chat": {
    id: "openai-chat",
    label: "OpenAI Chat Completions",
    short: "Chat",
    piApi: "openai-completions",
    opencodePackage: "@opencode/ai/providers/openai-compatible",
  },
  "openai-responses": {
    id: "openai-responses",
    label: "OpenAI Responses",
    short: "Responses",
    piApi: "openai-responses",
    opencodePackage: "@opencode/ai/providers/openai-compatible/responses",
  },
  anthropic: {
    id: "anthropic",
    label: "Anthropic Messages",
    short: "Anthropic",
    piApi: "anthropic-messages",
    opencodePackage: "@opencode/ai/providers/anthropic-compatible",
  },
};

export function protocolLabel(protocol) {
  return PROTOCOLS[protocol]?.label || protocol;
}

export function envVarName(entry) {
  if (entry.envVar) return entry.envVar;
  return `${entry.providerId.toUpperCase().replace(/[^A-Z0-9]+/g, "_").replace(/^_+|_+$/g, "") || "PROVIDER"}_API_KEY`;
}

export function opencodeModelKey(id) {
  return String(id).replace(/[#\s]+/g, "-").trim() || "model";
}

export function profileName(providerId, modelId) {
  const suffix = slugify(String(modelId).split("/").pop() || modelId, "model").slice(0, 40);
  return `${providerId}-${suffix}`;
}

export function targetBaseUrl(protocol, baseUrl) {
  if (protocol === "anthropic") return stripVersionSuffix(baseUrl, ["v1"]);
  return ensureOpenAiBase(baseUrl);
}

/**
 * Apply the user's export limits.
 * - maxOutput is capped globally, but a smaller model output is preserved.
 * - Some frameworks' "context" field means max input, not total window.
 *   When the provider's context includes output, max input = context - output.
 */
export function resolveModelLimits(model, limits = {}) {
  const context = Number(model.contextWindow);
  const output = Number(model.maxOutput);
  const rawContext = Number.isFinite(context) && context > 0 ? context : null;
  const rawOutput = Number.isFinite(output) && output > 0 ? output : null;
  const cap = Number(limits?.maxOutput);
  const hasCap = Number.isFinite(cap) && cap > 0;
  const capValue = hasCap ? Math.round(cap) : null;
  const maxOutput = rawOutput === null
    ? capValue
    : hasCap
      ? Math.min(rawOutput, capValue)
      : rawOutput;
  const contextIncludesOutput = limits?.contextIncludesOutput !== false;
  // Without a declared output there is nothing to subtract/add: write the
  // provider's context as-is instead of dropping it entirely.
  const effectiveOutput = maxOutput ?? 0;
  const maxInput =
    rawContext === null ? null : Math.max(1, contextIncludesOutput ? rawContext - effectiveOutput : rawContext);
  const totalContext = rawContext === null ? null : contextIncludesOutput ? rawContext : rawContext + effectiveOutput;
  const contextMode = limits?.contextMode === "window" ? "window" : "input";
  return {
    rawContext,
    rawOutput,
    totalContext,
    maxOutput,
    maxInput,
    exportContext: contextMode === "window" ? totalContext : maxInput,
    contextMode,
    contextIncludesOutput,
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

export function sortEntries(entries) {
  return [...entries].sort((a, b) => a.providerId.localeCompare(b.providerId));
}
