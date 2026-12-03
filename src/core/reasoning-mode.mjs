/* Export-time reasoning override applied to plan-local model copies. */
export function normalizeReasoningMode(value) {
  return value === "on" || value === "off" || value === "follow" ? value : "follow";
}

export function applyReasoningMode(model, mode) {
  const normalized = normalizeReasoningMode(mode);
  if (normalized === "follow") return model;
  if (normalized === "on") return { ...model, reasoning: true };
  const next = { ...model, reasoning: false };
  delete next.reasoningEfforts;
  return next;
}
