import { isChatModel, prettyModelName } from "./heuristics.mjs";
import { clampInt } from "./util.mjs";

/** Detect providers that report one flat context/output value for almost every model. */
export function detectUniform(models) {
  const contexts = models.map((m) => m.contextWindow).filter((n) => Number.isFinite(n) && n > 0);
  const outputs = models.map((m) => m.maxOutput).filter((n) => Number.isFinite(n) && n > 0);
  const stats = (values) => {
    if (values.length < 5) return { suspicious: false, value: null, count: values.length, matches: 0 };
    const counts = new Map();
    for (const v of values) counts.set(v, (counts.get(v) || 0) + 1);
    let best = null;
    let bestCount = 0;
    for (const [v, c] of counts) {
      if (c > bestCount) {
        best = v;
        bestCount = c;
      }
    }
    return {
      suspicious: bestCount / values.length >= 0.7,
      value: best,
      count: values.length,
      matches: bestCount,
    };
  };
  return { context: stats(contexts), output: stats(outputs) };
}

function cleanDisplayName(value, id) {
  if (!value || typeof value !== "string") return null;
  const name = value.trim();
  if (!name || name.length > 90) return null;
  if (name.toLowerCase() === String(id).toLowerCase()) return null;
  return name;
}

/**
 * Use exactly what the provider reports. Fields the provider does not expose
 * stay empty (null); no name-based capability guessing is performed.
 */
export function enrichModel(raw) {
  const sources = {};
  const confidence = {};
  const warnings = [];

  let contextWindow = null;
  if (Number.isFinite(raw.contextWindow) && raw.contextWindow > 0) {
    contextWindow = clampInt(raw.contextWindow, { min: 1000, max: 20_000_000 });
    sources.contextWindow = "provider";
    confidence.contextWindow = "high";
  }

  let maxOutput = null;
  if (Number.isFinite(raw.maxOutput) && raw.maxOutput > 0) {
    maxOutput = clampInt(raw.maxOutput, { min: 128, max: 20_000_000 });
    sources.maxOutput = "provider";
    confidence.maxOutput = "high";
  }
  if (contextWindow !== null && maxOutput !== null && maxOutput > contextWindow) {
    maxOutput = Math.min(maxOutput, Math.max(1024, Math.floor(contextWindow / 2)));
  }

  let vision = null;
  if (typeof raw.vision === "boolean") {
    vision = raw.vision;
    sources.vision = "provider";
    confidence.vision = "high";
  }

  let reasoning = null;
  if (typeof raw.reasoning === "boolean") {
    reasoning = raw.reasoning;
    sources.reasoning = "provider";
    confidence.reasoning = "high";
  }

  let tools = null;
  if (typeof raw.tools === "boolean") {
    tools = raw.tools;
    sources.tools = "provider";
    confidence.tools = "high";
  }

  let video = null;
  if (typeof raw.video === "boolean") {
    video = raw.video;
    sources.video = "provider";
    confidence.video = "high";
  }

  let pdf = null;
  if (typeof raw.pdf === "boolean") {
    pdf = raw.pdf;
    sources.pdf = "provider";
    confidence.pdf = "high";
  }

  let structuredOutput = null;
  if (typeof raw.structuredOutput === "boolean") {
    structuredOutput = raw.structuredOutput;
    sources.structuredOutput = "provider";
    confidence.structuredOutput = "high";
  }

  let webSearch = null;
  if (typeof raw.webSearch === "boolean") {
    webSearch = raw.webSearch;
    sources.webSearch = "provider";
    confidence.webSearch = "high";
  }

  let midConversationSystem = null;
  if (typeof raw.midConversationSystem === "boolean") {
    midConversationSystem = raw.midConversationSystem;
    sources.midConversationSystem = "provider";
    confidence.midConversationSystem = "high";
  }

  const displayName = cleanDisplayName(raw.displayName, raw.id) || prettyModelName(raw.id);
  const displayNameSource = cleanDisplayName(raw.displayName, raw.id) ? "provider" : "derived";

  const typeHint = String(raw.rawType || "").toLowerCase();
  const nonChatHint = /embed|rerank|transcri|speech|tts|image|audio|moderation/.test(typeHint);
  const type = isChatModel(raw.id) && !nonChatHint ? "chat" : "other";
  if (type === "other") warnings.push("这可能不是对话模型，默认不会勾选。");

  const reasoningEfforts = Array.isArray(raw.reasoningEfforts) && raw.reasoningEfforts.length
    ? raw.reasoningEfforts.filter((value) => typeof value === "string")
    : [];

  return {
    id: raw.id,
    displayName,
    displayNameSource,
    type,
    canonicalId: raw.id,
    contextWindow,
    maxOutput,
    vision,
    nativeVision: vision,
    reasoning,
    reasoningEfforts,
    tools,
    video,
    pdf,
    structuredOutput,
    webSearch,
    midConversationSystem,
    temperature: true,
    modalities: raw.modalities || null,
    cost: null,
    costSource: null,
    createdAt: raw.created || null,
    ownedBy: raw.ownedBy || null,
    sources,
    confidence,
    estimated: [],
    warnings,
    raw: raw.rawType ? { type: raw.rawType } : undefined,
  };
}

const OVERRIDE_FIELDS = [
  "displayName",
  "contextWindow",
  "maxOutput",
  "vision",
  "video",
  "pdf",
  "reasoning",
  "tools",
  "structuredOutput",
  "webSearch",
  "midConversationSystem",
];

const BOOLEAN_OVERRIDE_FIELDS = [
  "vision",
  "video",
  "pdf",
  "reasoning",
  "tools",
  "structuredOutput",
  "webSearch",
  "midConversationSystem",
];

export function validateOverrides(input) {
  if (input == null) return {};
  if (typeof input !== "object" || Array.isArray(input)) return {};
  const out = {};
  for (const [id, patch] of Object.entries(input)) {
    if (!patch || typeof patch !== "object") continue;
    if (id.length > 200) continue;
    const clean = {};
    if (typeof patch.displayName === "string" && patch.displayName.trim()) clean.displayName = patch.displayName.trim().slice(0, 120);
    if (patch.contextWindow === null) clean.contextWindow = null;
    else {
      const ctx = clampInt(patch.contextWindow, { min: 1000, max: 20_000_000, fallback: null });
      if (ctx) clean.contextWindow = ctx;
    }
    if (patch.maxOutput === null) clean.maxOutput = null;
    else {
      const outMax = clampInt(patch.maxOutput, { min: 128, max: 20_000_000, fallback: null });
      if (outMax) clean.maxOutput = outMax;
    }
    for (const key of BOOLEAN_OVERRIDE_FIELDS) {
      if (typeof patch[key] === "boolean") clean[key] = patch[key];
    }
    if (Object.keys(clean).length) out[id] = clean;
  }
  return out;
}

export function applyOverrides(model, patch) {
  if (!patch) return model;
  const next = { ...model, sources: { ...model.sources }, confidence: { ...model.confidence } };
  for (const key of OVERRIDE_FIELDS) {
    if (patch[key] === undefined) continue;
    next[key] = patch[key];
    next.sources[key] = "manual";
    next.confidence[key] = "high";
    next.estimated = (next.estimated || []).filter((field) => field !== key);
  }
  if (patch.contextWindow && next.maxOutput != null && next.maxOutput > patch.contextWindow) {
    next.maxOutput = Math.max(1024, Math.floor(patch.contextWindow / 2));
  }
  next.hasOverrides = true;
  return next;
}
