/* Export-time capability overrides applied to plan-local model copies. */
export const CAPABILITY_MODE_KEYS = [
  "vision",
  "video",
  "pdf",
  "tools",
  "structuredOutput",
  "webSearch",
  "midConversationSystem",
];

const MODES = ["follow", "on", "off"];

export function normalizeCapabilityModes(input = {}) {
  const out = {};
  for (const key of CAPABILITY_MODE_KEYS) {
    const value = input?.[key];
    out[key] = MODES.includes(value) ? value : "follow";
  }
  return out;
}

export function applyCapabilityModes(model, modes = {}) {
  const next = { ...model };
  for (const key of CAPABILITY_MODE_KEYS) {
    if (modes[key] === "on") next[key] = true;
    else if (modes[key] === "off") next[key] = false;
  }
  return next;
}
