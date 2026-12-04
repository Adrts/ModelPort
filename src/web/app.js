/* ModelPort frontend — no framework, no build step. */
import { capabilityBadges } from "./cap-badges.mjs";

const TOKEN = String(window.__AMC_TOKEN__ || "");
const VERSION = String(window.__AMC_VERSION__ || "0.1.1");
const STORAGE_KEY = "modelport.targets.v1";
const THEME_KEY = "modelport.theme";
const REASONING_MODE_KEY = "modelport.reasoning-mode.v1";
const REASONING_MODES = ["follow", "on", "off"];
const REASONING_MODE_LABELS = { follow: "跟随", on: "开启", off: "关闭" };
const DEFAULT_REASONING_MODE = "on";
const REASONING_MODE_TITLES = {
  follow: "跟随提供商的推理能力",
  on: "本次导出强制开启推理",
  off: "本次导出强制关闭推理",
};
const CAPABILITY_MODE_KEY = "modelport.capability-modes.v1";
const CAPABILITY_MODES = ["follow", "on", "off"];
const CAPABILITY_MODE_LABELS = { follow: "跟随", on: "开启", off: "关闭" };
const CAPABILITY_KEYS = [
  "vision",
  "video",
  "pdf",
  "tools",
  "structuredOutput",
  "webSearch",
  "midConversationSystem",
];
const CAPABILITY_LABELS = {
  vision: "图片输入",
  video: "视频输入",
  pdf: "文件输入",
  tools: "工具调用",
  structuredOutput: "结构化输出",
  webSearch: "原生联网",
  midConversationSystem: "对话中系统消息",
};
// 默认导出画像：常用能力强制开启，容易不兼容的能力默认关闭，输入模态跟随提供商。
const DEFAULT_CAPABILITY_MODES = {
  vision: "follow",
  video: "follow",
  pdf: "follow",
  tools: "on",
  structuredOutput: "off",
  webSearch: "off",
  midConversationSystem: "off",
};

const state = {
  server: null,
  connections: [],
  targets: [],
  protocols: [],
  settings: {},
  backups: { count: 0, latest: null },
  step: "connect",
  editingId: null,
  protocol: "openai-chat",
  activeConnectionId: null,
  selection: {},
  filters: { query: "", filter: "all", sort: "name" },
  expandedKey: null,
  targetOptions: loadTargetOptions(),
  reasoningMode: loadReasoningMode(),
  capabilityModes: loadCapabilityModes(),
  limits: { maxOutput: 0, contextMode: "input", contextIncludesOutput: true },
  preferencesInitialized: false,
  persistTimer: null,
  persistErrorShown: false,
  plan: null,
  planApplied: false,
  planGenerating: false,
  appliedResults: null,
  activeFileId: null,
  viewMode: "diff",
  busy: false,
};

/* ------------------------------------------------------------------ utils */
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function icon(name, cls = "") {
  return `<svg class="icon ${cls}" aria-hidden="true"><use href="#i-${name}"></use></svg>`;
}

function formatTokens(n) {
  if (!Number.isFinite(Number(n)) || Number(n) <= 0) return "—";
  return Number(n).toLocaleString("en-US");
}

function formatTime(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("zh-CN", { hour12: false, month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
  } catch {
    return String(iso);
  }
}

function timeAgo(iso) {
  if (!iso) return "从未";
  const diff = Date.now() - new Date(iso).getTime();
  if (!Number.isFinite(diff) || diff < 0) return formatTime(iso);
  const minutes = Math.floor(diff / 60000);
  if (minutes < 1) return "刚刚";
  if (minutes < 60) return `${minutes} 分钟前`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} 小时前`;
  return `${Math.floor(hours / 24)} 天前`;
}

function protocolMeta(protocol) {
  return state.protocols.find((p) => p.id === protocol) || null;
}

function protocolShort(protocol) {
  return protocolMeta(protocol)?.short || protocol;
}

function protocolLabel(protocol) {
  return protocolMeta(protocol)?.label || protocol;
}

function basename(file) {
  return String(file || "").split(/[\\/]/).pop() || file;
}

/* ------------------------------------------------------------------ api */
async function api(path, { method = "GET", body } = {}) {
  const headers = { "x-amc-token": TOKEN, accept: "application/json" };
  if (body !== undefined) headers["content-type"] = "application/json";
  const response = await fetch(path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  let payload = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  if (!response.ok) {
    const message = payload?.error?.message || `请求失败（HTTP ${response.status}）`;
    const error = new Error(message);
    error.payload = payload;
    error.status = response.status;
    throw error;
  }
  return payload;
}

/* ------------------------------------------------------------------ toast */
function toast(message, { type = "success", title = "", duration = 4600 } = {}) {
  const root = $("#toastRoot");
  const node = document.createElement("div");
  node.className = `toast ${type}`;
  node.innerHTML = `${icon(type === "error" ? "warning" : "check")}<div>${title ? `<b>${esc(title)}</b>` : ""}<span>${esc(message)}</span></div>`;
  root.appendChild(node);
  const remove = () => {
    node.style.opacity = "0";
    node.style.transform = "translateY(6px)";
    node.style.transition = "all .2s";
    setTimeout(() => node.remove(), 220);
  };
  const timer = setTimeout(remove, duration);
  node.addEventListener("click", () => {
    clearTimeout(timer);
    remove();
  });
}

function withBusy(button, label, task) {
  if (!button) return task();
  const original = button.innerHTML;
  button.disabled = true;
  button.classList.add("loading");
  button.innerHTML = `<span class="spinner"></span><span>${esc(label)}</span>`;
  return Promise.resolve()
    .then(task)
    .finally(() => {
      button.disabled = false;
      button.classList.remove("loading");
      button.innerHTML = original;
    });
}

/* ------------------------------------------------------------------ theme */
function applyTheme(theme) {
  const value = theme || localStorage.getItem(THEME_KEY) || (window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
  document.documentElement.dataset.theme = value;
  const button = $("#themeToggle");
  if (button) button.innerHTML = icon(value === "dark" ? "sun" : "moon");
}

function toggleTheme() {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  localStorage.setItem(THEME_KEY, next);
  applyTheme(next);
}

/* ------------------------------------------------------------- reasoning mode */
function loadReasoningMode() {
  try {
    const mode = localStorage.getItem(REASONING_MODE_KEY);
    return REASONING_MODES.includes(mode) ? mode : DEFAULT_REASONING_MODE;
  } catch {
    return DEFAULT_REASONING_MODE;
  }
}

function saveReasoningMode() {
  try {
    localStorage.setItem(REASONING_MODE_KEY, state.reasoningMode);
  } catch {
    /* ignore */
  }
}

/* ----------------------------------------------------------- capability modes */
function loadCapabilityModes() {
  let raw = {};
  try {
    raw = JSON.parse(localStorage.getItem(CAPABILITY_MODE_KEY) || "{}");
  } catch {
    raw = {};
  }
  const modes = {};
  for (const key of CAPABILITY_KEYS) {
    modes[key] = CAPABILITY_MODES.includes(raw?.[key])
      ? raw[key]
      : DEFAULT_CAPABILITY_MODES[key] || "follow";
  }
  return modes;
}

function saveCapabilityModes() {
  try {
    localStorage.setItem(CAPABILITY_MODE_KEY, JSON.stringify(state.capabilityModes));
  } catch {
    /* ignore */
  }
}

/* ------------------------------------------------------------------ target options */
function targetDefaults() {
  return Object.fromEntries(state.targets.map((target) => [target.id, { ...(target.defaults || {}) }]));
}

function loadTargetOptions() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}");
  } catch {
    return {};
  }
}

function saveTargetOptions() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(state.targetOptions));
  } catch {
    /* ignore */
  }
}

function optionsFor(targetId) {
  if (!state.targetOptions[targetId]) {
    const target = state.targets.find((t) => t.id === targetId);
    state.targetOptions[targetId] = target ? { ...(target.defaults || {}) } : {};
  }
  return state.targetOptions[targetId];
}

function normalizeUiLimits(input = state.limits) {
  const maxOutput = Number(input?.maxOutput);
  return {
    maxOutput: Number.isFinite(maxOutput) && maxOutput > 0 ? Math.min(Math.round(maxOutput), 20_000_000) : 0,
    contextMode: input?.contextMode === "window" ? "window" : "input",
    contextIncludesOutput: input?.contextIncludesOutput !== false,
  };
}

function effectiveLimits(model) {
  const rawContext = Number(model.contextWindow);
  const rawOutput = Number(model.maxOutput);
  const context = Number.isFinite(rawContext) && rawContext > 0 ? rawContext : null;
  const output = Number.isFinite(rawOutput) && rawOutput > 0 ? rawOutput : null;
  const cap = Number(state.limits.maxOutput) || 0;
  const hasCap = cap > 0;
  const maxOutput = output === null ? (hasCap ? cap : null) : hasCap ? Math.min(output, cap) : output;
  return {
    rawContext: context,
    maxOutput,
    capped: maxOutput !== null && output !== null && maxOutput < output,
  };
}

function applyServerPreferences(preferences = {}) {
  const nextSelection = {};
  for (const [providerId, ids] of Object.entries(preferences.selection || {})) {
    const connection = state.connections.find((c) => c.providerId === providerId || c.id === providerId);
    if (!connection || !Array.isArray(ids)) continue;
    const available = new Set((connection.models || []).filter((m) => m.type === "chat").map((m) => m.id));
    const set = new Set(ids.filter((id) => available.has(id)));
    if (set.size) nextSelection[connection.id] = set;
  }
  state.selection = nextSelection;

  const defaults = targetDefaults();
  for (const [targetId, targetDefaultsValue] of Object.entries(defaults)) {
    const saved = preferences.agents?.[targetId];
    state.targetOptions[targetId] = { ...targetDefaultsValue, ...(saved && typeof saved === "object" ? saved : {}) };
  }

  state.limits = normalizeUiLimits(preferences.limits || state.limits);
  state.preferencesInitialized = true;
  saveTargetOptions();
}

function schedulePersistPreferences(delay = 350) {
  if (!state.preferencesInitialized) return;
  clearTimeout(state.persistTimer);
  state.persistTimer = setTimeout(() => {
    persistPreferences().catch(() => {});
  }, delay);
}

async function persistPreferences() {
  if (!state.preferencesInitialized) return;
  const selection = {};
  for (const [connectionId, set] of Object.entries(state.selection)) {
    const connection = state.connections.find((c) => c.id === connectionId);
    if (!connection || !set?.size) continue;
    selection[connection.providerId] = [...set];
  }
  const agents = {};
  for (const target of state.targets) {
    agents[target.id] = { ...optionsFor(target.id) };
  }
  try {
    await api("/api/preferences", { method: "PUT", body: { selection, agents, limits: state.limits } });
    state.persistErrorShown = false;
  } catch (error) {
    if (!state.persistErrorShown) {
      state.persistErrorShown = true;
      toast(`内部配置同步失败：${error.message}`, { type: "error" });
    }
  }
}

/* ------------------------------------------------------------------ selection */
function selectedSet(connectionId) {
  if (!state.selection[connectionId]) state.selection[connectionId] = new Set();
  return state.selection[connectionId];
}

function selectedModels() {
  const out = [];
  for (const connection of state.connections) {
    const set = state.selection[connection.id];
    if (!set?.size) continue;
    for (const model of connection.models || []) {
      if (set.has(model.id) && model.type === "chat") out.push({ connection, model });
    }
  }
  return out;
}

function selectionTotal() {
  return selectedModels().length;
}

function ensureActiveConnection() {
  if (state.activeConnectionId && state.connections.some((c) => c.id === state.activeConnectionId)) return;
  const withModels = state.connections.find((c) => (c.models || []).length);
  state.activeConnectionId = (withModels || state.connections[0])?.id || null;
}

function pruneSelection() {
  const valid = new Map();
  for (const connection of state.connections) {
    valid.set(connection.id, new Set((connection.models || []).filter((m) => m.type === "chat").map((m) => m.id)));
  }
  for (const [connectionId, set] of Object.entries(state.selection)) {
    if (!valid.has(connectionId)) {
      delete state.selection[connectionId];
      continue;
    }
    for (const id of [...set]) {
      if (!valid.get(connectionId).has(id)) set.delete(id);
    }
  }
}

function toggleModel(connectionId, modelId, checked) {
  const set = selectedSet(connectionId);
  if (checked) set.add(modelId);
  else set.delete(modelId);
  invalidatePlan();
  schedulePersistPreferences();
}

/* ------------------------------------------------------------------ state refresh */
/* Connection display order: alphabetical by label, shared by the provider
   cards on step 1 and the provider tabs on step 2 (and everywhere else). */
function sortConnections(list) {
  return [...(list || [])].sort(
    (a, b) => String(a.label || "").localeCompare(String(b.label || ""), "zh-CN") || String(a.id).localeCompare(String(b.id)),
  );
}

async function refreshState({ render = true, applyPreferences = false } = {}) {
  const data = await api("/api/state");
  state.server = data.app;
  state.connections = sortConnections(data.connections);
  state.targets = data.targets || [];
  state.protocols = data.protocols || [];
  state.settings = data.settings || {};
  state.backups = data.backups || { count: 0, latest: null };
  state.config = data.config || null;
  state.serverPreferences = data.preferences || null;
  if (!state.preferencesInitialized || applyPreferences) applyServerPreferences(data.preferences || {});
  pruneSelection();
  ensureActiveConnection();
  if (render) renderAll();
}

function invalidatePlan() {
  state.plan = null;
  state.planApplied = false;
  state.appliedResults = null;
  state.activeFileId = null;
  if (state.step === "review") renderReview();
}

/* ------------------------------------------------------------------ render all */
function renderAll() {
  renderRail();
  renderConnect();
  renderModels();
  renderTargets();
  renderLimits();
  renderReview();
  $("#backupCount").textContent = String(state.backups?.count || 0);
  $("#versionLabel").textContent = `v${VERSION}`;
}

function renderRail() {
  $$(".step").forEach((button) => {
    const step = button.dataset.step;
    button.classList.toggle("active", step === state.step);
  });
  const done = {
    connect: state.connections.length > 0,
    models: selectionTotal() > 0,
    targets: Boolean(state.plan),
    review: Boolean(state.appliedResults),
  };
  for (const [step, isDone] of Object.entries(done)) {
    const el = $(`[data-step-state="${step}"]`);
    if (el) el.parentElement.classList.toggle("done", isDone);
  }
  const crumbs = { connect: "连接提供商", models: "挑选模型", targets: "选择目标", review: "预览并写入" };
  $("#crumbCurrent").textContent = crumbs[state.step] || "";
}

function renderConnect() {
  $("#connectionCount").textContent = String(state.connections.length);
  $("#connectionsSub").textContent = state.connections.length
    ? `${state.connections.length} 个提供商，点击卡片继续配置`
    : "还没有提供商，从上面开始。";

  const list = $("#connectionsList");
  if (!state.connections.length) {
    list.innerHTML = `<div class="empty-mini">填写名称、Base URL 与 API Key 即可开始。<br />也支持从已有的 OpenCode / MiMo Code / Pi 配置导入。</div>`;
  } else {
    list.innerHTML = state.connections
      .map((connection) => {
        const count = (connection.models || []).length;
        const selected = state.selection[connection.id]?.size || 0;
        return `<div class="connection-item" data-connection-id="${esc(connection.id)}">
          <span class="connection-dot"></span>
          <div class="connection-main">
            <div class="connection-title">
              <b>${esc(connection.label)}</b>
              <span class="chip">${esc(protocolShort(connection.protocol))}</span>
              ${connection.hasKey ? `<span class="chip">key ${esc(connection.keyHint || "")}</span>` : `<span class="chip amber">无 Key</span>`}
              ${selected ? `<span class="chip green">已选 ${selected}</span>` : ""}
            </div>
            <div class="connection-meta">${esc(connection.providerId)} · ${esc(connection.baseUrl)} · ${count ? `${count} 个模型` : "尚未发现模型"} · ${connection.lastDiscovery ? timeAgo(connection.lastDiscovery.at) : "未测试"}</div>
          </div>
          <div class="connection-actions">
            <button type="button" class="icon-btn" data-action="discover" title="重新发现模型" aria-label="重新发现模型">${icon("refresh")}</button>
            <button type="button" class="icon-btn" data-action="edit" title="编辑" aria-label="编辑">${icon("settings")}</button>
            <button type="button" class="icon-btn" data-action="delete" title="删除" aria-label="删除">${icon("trash")}</button>
          </div>
        </div>`;
      })
      .join("");
  }
  syncFormChrome();
}

function syncFormChrome() {
  const editing = Boolean(state.editingId);
  $("#formTitle").textContent = editing ? "编辑提供商" : "新建提供商";
  $("#formSubtitle").textContent = editing
    ? "修改连接信息；更改协议或地址会清空已发现的模型。"
    : "密钥只保存在本机，不会上传到任何 ModelPort 服务。";
  $("#formModeChip").textContent = editing ? "EDIT" : "NEW";
  $("#cancelEdit").hidden = !editing;
  const meta = protocolMeta(state.protocol) || protocolMeta("openai-chat") || { hint: "" };
  $("#protocolHint").textContent = meta.hint;
  $$(".protocol-btn").forEach((button) => button.classList.toggle("active", button.dataset.protocol === state.protocol));
  $("#keyOptional").textContent = editing ? "留空保持不变" : "必填";
  const urlHint = state.protocol === "anthropic" ? "主机根路径或 /anthropic 前缀，不要以 /v1 结尾" : "请填写包含版本路径的地址，例如 https://api.openai.com/v1";
  $("#urlHint").textContent = urlHint;
}

function resetForm() {
  state.editingId = null;
  state.protocol = "openai-chat";
  $("#connectionForm").reset();
  $("#connApiKey").type = "password";
  $("#toggleKey").innerHTML = icon("eye");
  $("#connApiKey").placeholder = "sk-…";
  $("#connApiKey").disabled = false;
  $("#formError").hidden = true;
  syncFormChrome();
  const hint = $("#discoveryHint");
  if (hint) hint.remove();
}

function fillForm(connection) {
  state.editingId = connection.id;
  state.protocol = connection.protocol;
  $("#connLabel").value = connection.label || "";
  $("#connBaseUrl").value = connection.baseUrl || "";
  $("#connKeyEnv").value = connection.keyEnv || "";
  $("#connHeaders").value = connection.headers && Object.keys(connection.headers).length ? JSON.stringify(connection.headers, null, 2) : "";
  $("#connDiscoverPath").value = connection.discoverPath || "";
  $("#connApiKey").value = "";
  $("#connApiKey").type = "password";
  $("#toggleKey").innerHTML = icon("eye");
  $("#connApiKey").placeholder = connection.hasKey ? `已保存 ${connection.keyHint || ""}，留空保持不变` : "sk-…";
  $("#formError").hidden = true;
  syncFormChrome();
  $("#page-connect").scrollIntoView({ behavior: "smooth", block: "start" });
  setTimeout(() => $("#connLabel").focus(), 250);
}

function collectForm() {
  const label = $("#connLabel").value.trim();
  const baseUrl = $("#connBaseUrl").value.trim();
  if (!label) throw new Error("请填写提供商名称。");
  if (!baseUrl) throw new Error("请填写 Base URL。");
  let headers = {};
  const headerText = $("#connHeaders").value.trim();
  if (headerText) {
    try {
      headers = JSON.parse(headerText);
    } catch {
      throw new Error("自定义请求头不是合法 JSON。");
    }
    if (!headers || typeof headers !== "object" || Array.isArray(headers)) throw new Error("自定义请求头必须是 JSON 对象。");
    for (const [key, value] of Object.entries(headers)) {
      if (typeof value !== "string") throw new Error(`请求头 ${key} 的值必须是字符串。`);
    }
  }
  return {
    label,
    protocol: state.protocol,
    baseUrl,
    keyEnv: $("#connKeyEnv").value.trim(),
    headers,
    discoverPath: $("#connDiscoverPath").value.trim(),
    apiKey: $("#connApiKey").value,
  };
}

async function saveConnection({ discover, button }) {
  $("#formError").hidden = true;
  let body;
  try {
    body = collectForm();
    if (state.editingId && !body.apiKey) delete body.apiKey;
  } catch (error) {
    showFormError(error.message);
    return;
  }
  const run = async () => {
    const editing = state.editingId;
    const saved = editing
      ? await api(`/api/connections/${editing}`, { method: "PATCH", body })
      : await api("/api/connections", { method: "POST", body });
    const connection = saved.connection;
    await refreshState({ render: false });
    state.activeConnectionId = connection.id;
    if (discover) {
      try {
        const result = await api(`/api/connections/${connection.id}/discover`, { method: "POST", body: {} });
        await refreshState({ render: false });
        state.activeConnectionId = connection.id;
        renderAll();
        goStep("models");
        toast(`发现 ${result.count} 个模型`, { title: connection.label });
        if (result.warnings?.length) toast(result.warnings[0], { type: "error", title: "发现提示" });
        return;
      } catch (error) {
        renderAll();
        goStep("connect");
        toast(error.message, { type: "error", title: "已保存，但发现模型失败" });
        return;
      }
    }
    renderAll();
    toast(editing ? "连接已更新" : "连接已保存", { title: connection.label });
    resetForm();
    goStep("models");
  };
  try {
    await withBusy(button, discover ? "正在发现…" : "正在保存…", run);
  } catch (error) {
    if (state.step === "connect") showFormError(error.message);
    toast(error.message, { type: "error" });
  }
}

function showFormError(message) {
  const box = $("#formError");
  box.textContent = message;
  box.hidden = false;
}

async function discoverConnection(connection, button) {
  try {
    const result = await withBusy(button, "发现中…", () => api(`/api/connections/${connection.id}/discover`, { method: "POST", body: {} }));
    await refreshState({ render: false });
    state.activeConnectionId = connection.id;
    renderAll();
    goStep("models");
    toast(`发现 ${result.count} 个模型`, { title: connection.label });
    if (result.warnings?.length) toast(result.warnings[0], { type: "error", title: "目录提示" });
  } catch (error) {
    toast(error.message, { type: "error", title: "发现失败" });
  }
}

async function deleteConnection(connection) {
  const ok = await confirmDialog({
    title: "删除提供商？",
    message: `将从 ModelPort 中移除「${connection.label}」及其本机保存的 Key。不会修改任何智能体配置文件。`,
    confirmText: "删除",
    danger: true,
  });
  if (!ok) return;
  try {
    await api(`/api/connections/${connection.id}`, { method: "DELETE" });
    if (state.editingId === connection.id) resetForm();
    await refreshState({ render: false });
    ensureActiveConnection();
    renderAll();
    toast("已删除连接", { title: connection.label });
  } catch (error) {
    toast(error.message, { type: "error" });
  }
}

/* ------------------------------------------------------------------ models */
function renderModels() {
  const tabs = $("#providerTabs");
  if (!state.connections.length) {
    tabs.innerHTML = "";
  } else {
    ensureActiveConnection();
    tabs.innerHTML =
      state.connections
        .map((connection) => {
          const selected = state.selection[connection.id]?.size || 0;
          return `<button type="button" class="provider-tab ${connection.id === state.activeConnectionId ? "active" : ""}" data-connection-id="${esc(connection.id)}">
            <b>${esc(connection.label)}</b>
            <span class="count">${selected ? `已选 ${selected} / ` : ""}${(connection.models || []).length} 个</span>
          </button>`;
        })
        .join("") + `<button type="button" class="provider-tab add" data-action="add-connection">${icon("plug")} 添加提供商</button>`;
  }
  renderModelsTable();
  const total = selectionTotal();
  $("#selectionSummary").innerHTML = total
    ? `已选 <b>${total}</b> 个模型 · 来自 ${new Set(selectedModels().map((x) => x.connection.id)).size} 个提供商`
    : "尚未选择模型";
  $("#toTargetsBtn").disabled = total === 0;
}

function activeConnection() {
  return state.connections.find((c) => c.id === state.activeConnectionId) || null;
}

function filterModels(connection) {
  const { query, filter, sort } = state.filters;
  let models = (connection.models || []).filter((m) => m.type === "chat");
  const q = query.trim().toLowerCase();
  if (q) models = models.filter((m) => m.id.toLowerCase().includes(q) || (m.displayName || "").toLowerCase().includes(q));
  if (filter === "vision") models = models.filter((m) => m.vision);
  else if (filter === "video") models = models.filter((m) => m.video);
  else if (filter === "pdf") models = models.filter((m) => m.pdf);
  else if (filter === "reasoning") models = models.filter((m) => m.reasoning);
  else if (filter === "tools") models = models.filter((m) => m.tools);
  else if (filter === "structured") models = models.filter((m) => m.structuredOutput);
  else if (filter === "web") models = models.filter((m) => m.webSearch);
  else if (filter === "missing") {
    models = models.filter((m) =>
      [m.contextWindow, m.maxOutput, m.vision, m.reasoning, m.tools].some((value) => value == null),
    );
  }
  if (sort === "context") models.sort((a, b) => (b.contextWindow || 0) - (a.contextWindow || 0) || a.id.localeCompare(b.id));
  else if (sort === "selected") {
    const set = state.selection[connection.id] || new Set();
    models.sort((a, b) => Number(set.has(b.id)) - Number(set.has(a.id)) || a.id.localeCompare(b.id));
  } else models.sort((a, b) => a.id.localeCompare(b.id));
  return models;
}

function sourceInfo(model) {
  if (model.hasOverrides) return { cls: "manual", label: "手动" };
  const sources = model.sources ? Object.values(model.sources) : [];
  if (!sources.length) return { cls: "", label: "未提供" };
  if (sources.some((source) => source === "manual")) return { cls: "manual", label: "手动" };
  const hasProvider = sources.some((source) => source === "provider" || source === "config");
  if (hasProvider) return { cls: "provider", label: "提供商" };
  return { cls: "", label: "未提供" };
}

function renderModelsTable() {
  const wrap = $("#modelsTableWrap");
  const connection = activeConnection();
  if (!connection) {
    wrap.innerHTML = `<div class="table-empty">${icon("plug")}<b>先接入一个提供商</b>填写 API Key 与地址后，这里会出现可选的模型。<br /><button class="btn ghost sm" style="margin-top:14px" data-action="add-connection">去连接</button></div>`;
    $("#modelsSummary").textContent = "";
    return;
  }
  if (!(connection.models || []).length) {
    wrap.innerHTML = `<div class="table-empty">${icon("spark")}<b>还没有模型数据</b>点击下方按钮从提供商拉取模型列表，ModelPort 会自动补齐能力与上下文。<br /><button class="btn ghost sm" style="margin-top:14px" data-action="discover-active">${icon("refresh")} 发现模型</button></div>`;
    $("#modelsSummary").textContent = `${connection.label} · 尚未发现模型`;
    return;
  }
  const allChat = (connection.models || []).filter((m) => m.type === "chat");
  const visible = filterModels(connection);
  const selected = state.selection[connection.id] || new Set();
  const vision = allChat.filter((m) => m.vision).length;
  const missing = allChat.filter((m) =>
    [m.contextWindow, m.maxOutput, m.vision, m.reasoning, m.tools].some((value) => value == null),
  ).length;
  $("#modelsSummary").innerHTML = `${esc(connection.label)} · ${allChat.length} 个对话模型 · ${vision} 个多模态 · ${missing} 个有未声明字段${allChat.length !== (connection.models || []).length ? ` · 已隐藏 ${(connection.models || []).length - allChat.length} 个非对话模型` : ""}`;

  if (!visible.length) {
    wrap.innerHTML = `<div class="table-empty">${icon("cpu")}<b>没有匹配的模型</b>换一个搜索词或筛选条件试试。</div>`;
    return;
  }

  const rows = visible
    .map((model) => {
      const key = `${connection.id}::${model.id}`;
      const isSelected = selected.has(model.id);
      const expanded = state.expandedKey === key;
      const src = sourceInfo(model);
      const confidence = model.confidence?.contextWindow || "";
      const applied = effectiveLimits(model);
      return `<tr class="model-row ${isSelected ? "selected" : ""} ${expanded ? "expanded" : ""}" data-row-key="${esc(key)}">
        <td><input type="checkbox" class="checkbox model-check" data-conn="${esc(connection.id)}" data-model="${esc(model.id)}" ${isSelected ? "checked" : ""} aria-label="选择 ${esc(model.displayName || model.id)}" /></td>
        <td class="model-name">
          <b>${esc(model.displayName || model.id)}${(model.warnings || []).length ? `<span class="model-warning" title="${esc(model.warnings[0])}">${icon("warning")}</span>` : ""}</b>
          <span class="model-id" title="${esc(model.id)}">${esc(model.id)}</span>
        </td>
        <td><span class="confidence-dot ${confidence}" title="${esc(confidence)}"></span><span class="num-cell">${formatTokens(model.contextWindow)}</span></td>
        <td><span class="num-cell">${formatTokens(applied.maxOutput)}${applied.capped ? `<span class="est" title="已按最大输出上限 ${formatTokens(state.limits.maxOutput)} 截断">↓</span>` : ""}</span></td>
        <td><div class="cap-badges">${capabilityBadges(model)
          .map((badge) => `<span class="cap ${badge.cls}" title="${esc(badge.title)}">${badge.label}</span>`)
          .join("")}</div></td>
        <td><span class="source-chip ${src.cls}">${esc(src.label)}</span></td>
        <td><div class="row-actions">
          <button type="button" class="icon-btn" data-row-action="expand" title="查看与修改能力" aria-label="查看与修改能力">${icon("chevron")}</button>
        </div></td>
      </tr>
      ${
        expanded
          ? `<tr class="expanded"><td colspan="7"><div class="model-detail">
              <div class="model-detail-grid" data-detail="${esc(key)}">
                <div class="detail-field"><label>显示名称</label><input class="input" data-field="displayName" value="${esc(model.displayName || "")}" /></div>
                <div class="detail-field"><label>上下文 tokens</label><input class="input mono" data-field="contextWindow" type="number" min="1000" value="${esc(model.contextWindow || "")}" /></div>
                <div class="detail-field"><label>最大输出</label><input class="input mono" data-field="maxOutput" type="number" min="128" value="${esc(model.maxOutput || "")}" /></div>
                <div class="detail-field" style="grid-column:1 / -1"><label>能力</label><div class="toggle-line">
                  <label class="toggle-check"><input type="checkbox" data-field="vision" ${model.vision ? "checked" : ""}/>图片</label>
                  <label class="toggle-check"><input type="checkbox" data-field="video" ${model.video ? "checked" : ""}/>视频</label>
                  <label class="toggle-check"><input type="checkbox" data-field="pdf" ${model.pdf ? "checked" : ""}/>文件</label>
                  <label class="toggle-check"><input type="checkbox" data-field="reasoning" ${model.reasoning ? "checked" : ""}/>推理</label>
                  <label class="toggle-check"><input type="checkbox" data-field="tools" ${model.tools ? "checked" : ""}/>工具</label>
                  <label class="toggle-check"><input type="checkbox" data-field="structuredOutput" ${model.structuredOutput ? "checked" : ""}/>结构化</label>
                  <label class="toggle-check"><input type="checkbox" data-field="webSearch" ${model.webSearch ? "checked" : ""}/>联网</label>
                  <label class="toggle-check"><input type="checkbox" data-field="midConversationSystem" ${model.midConversationSystem ? "checked" : ""}/>系统消息</label>
                </div></div>
                <div class="detail-actions">
                  <button type="button" class="btn ghost xs" data-row-action="reset-override">恢复自动</button>
                  <button type="button" class="btn primary xs" data-row-action="save-override">保存</button>
                </div>
              </div>
              <div class="detail-warnings">${(model.warnings || []).map((w) => `<div>${icon("warning")}<span>${esc(w)}</span></div>`).join("")}</div>
              <div class="detail-notes">导出限制：上下文 ${formatTokens(applied.rawContext)}（提供商原值） / 输出 ${formatTokens(applied.maxOutput)}</div>
              <div class="probe-result" data-probe-result="${esc(key)}"></div>
              <div class="detail-actions" style="margin-top:8px">
                <button type="button" class="btn ghost xs" data-row-action="probe-chat">测试对话</button>
                <button type="button" class="btn ghost xs" data-row-action="probe-vision">测试视觉</button>
                <span class="option-hint">会向提供商发送一次最小请求，可能产生少量费用。</span>
              </div>
            </div></td></tr>`
          : ""
      }`;
    })
    .join("");

  wrap.innerHTML = `<table class="models-table">
    <thead><tr><th></th><th>模型</th><th>上下文</th><th>输出</th><th>能力</th><th>能力来源</th><th></th></tr></thead>
    <tbody>${rows}</tbody>
  </table>`;
}

async function saveOverride(connection, model, detail, button) {
  const read = (field) => detail.querySelector(`[data-field="${field}"]`);
  const readNumber = (field) => {
    const value = read(field).value.trim();
    return value ? Number(value) : null;
  };
  const patch = {
    displayName: read("displayName").value.trim(),
    contextWindow: readNumber("contextWindow"),
    maxOutput: readNumber("maxOutput"),
    vision: read("vision").checked,
    video: read("video").checked,
    pdf: read("pdf").checked,
    reasoning: read("reasoning").checked,
    tools: read("tools").checked,
    structuredOutput: read("structuredOutput").checked,
    webSearch: read("webSearch").checked,
    midConversationSystem: read("midConversationSystem").checked,
  };
  const overrides = { ...(connection.overrides || {}), [model.id]: patch };
  try {
    await withBusy(button, "保存中…", () =>
      api(`/api/connections/${connection.id}/overrides`, { method: "PUT", body: { overrides } }),
    );
    await refreshState({ render: false });
    renderAll();
    toast("能力值已保存", { title: model.displayName || model.id });
  } catch (error) {
    toast(error.message, { type: "error" });
  }
}

async function resetOverride(connection, model, button) {
  const overrides = { ...(connection.overrides || {}) };
  delete overrides[model.id];
  try {
    await withBusy(button, "恢复中…", () =>
      api(`/api/connections/${connection.id}/overrides`, { method: "PUT", body: { overrides } }),
    );
    await refreshState({ render: false });
    renderAll();
    toast("已恢复自动识别", { title: model.displayName || model.id });
  } catch (error) {
    toast(error.message, { type: "error" });
  }
}

async function probeModel(connection, model, kind, button) {
  const resultBox = $(`[data-probe-result="${CSS.escape(`${connection.id}::${model.id}`)}"]`);
  try {
    const result = await withBusy(button, "请求中…", () =>
      api(`/api/connections/${connection.id}/probe`, { method: "POST", body: { modelId: model.id, kind } }),
    );
    const r = result.result;
    if (resultBox) {
      resultBox.className = `probe-result ${r.ok && r.supported !== false ? "ok" : "bad"}`;
      resultBox.textContent = `${kind === "vision" ? "视觉测试" : "对话测试"}：${r.message}（${r.latencyMs}ms${r.status ? ` · HTTP ${r.status}` : ""}）`;
    }
  } catch (error) {
    if (resultBox) {
      resultBox.className = "probe-result bad";
      resultBox.textContent = `测试失败：${error.message}`;
    }
  }
}

/* ------------------------------------------------------------------ targets */
function targetProtocols() {
  return new Set(selectedModels().map((x) => x.connection.protocol));
}

function targetCompatibility(target) {
  const protocols = targetProtocols();
  const matched = target.compatibleProtocols.filter((p) => protocols.has(p));
  const skipped = [...protocols].filter((p) => !target.compatibleProtocols.includes(p));
  return { compatible: matched.length > 0 && protocols.size > 0, matched, skipped };
}

function targetEnabled(target) {
  const compat = targetCompatibility(target);
  return Boolean(optionsFor(target.id).enabled && compat.compatible);
}

function renderLimits() {
  const capInput = $("#maxOutputLimit");
  if (capInput && document.activeElement !== capInput) capInput.value = state.limits.maxOutput || "";
  const preview = $("#limitsPreview");
  if (!preview) return;
  const cap = state.limits.maxOutput > 0 ? formatTokens(state.limits.maxOutput) : "不限制";
  preview.textContent = `输出 ≤ ${cap} · 上下文按提供商原值写入`;
}

function renderTargets() {
  const selected = selectedModels();
  const protocols = targetProtocols();
  $("#selectedModelCount").textContent = String(selected.length);
  const summary = selected.length
    ? `<span class="chip">已选 ${selected.length} 个模型</span>${[...protocols].map((p) => `<span class="chip blue">${esc(protocolLabel(p))}</span>`).join("")}`
    : `<span class="chip amber">还没有选择模型</span> 先回到第二步挑选模型。`;
  $("#targetSummary").innerHTML = summary;
  $("#reasoningModeControl").innerHTML = REASONING_MODES
    .map((mode) => `<button type="button" class="chip filter ${state.reasoningMode === mode ? "active" : ""}" data-reasoning-mode="${mode}" title="${esc(REASONING_MODE_TITLES[mode])}">${esc(REASONING_MODE_LABELS[mode])}</button>`)
    .join("");
  $("#capabilityModeControls").innerHTML = CAPABILITY_KEYS
    .map((key) => `<div class="limit-field">
      <span>${esc(CAPABILITY_LABELS[key])}</span>
      <div class="diff-toggle" data-capability-key="${key}">
        ${CAPABILITY_MODES.map((mode) => `<button type="button" class="chip filter ${state.capabilityModes[key] === mode ? "active" : ""}" data-capability-mode="${mode}">${esc(CAPABILITY_MODE_LABELS[mode])}</button>`).join("")}
      </div>
    </div>`)
    .join("");

  const grid = $("#targetGrid");
  grid.innerHTML = state.targets
    .map((target) => {
      const compat = targetCompatibility(target);
      const options = optionsFor(target.id);
      const enabled = Boolean(options.enabled && compat.compatible);
      const mark = target.mark || target.short.slice(0, 2).toUpperCase();
      const keyModeOptions = (target.keyModes || [])
        .map((mode) => `<option value="${esc(mode)}" ${options.keyMode === mode ? "selected" : ""}>${esc(target.keyModeLabels?.[mode] || mode)}</option>`)
        .join("");
      const skippedText = compat.skipped.length
        ? `已选提供商中的 ${compat.skipped.map((p) => protocolShort(p)).join(" / ")} 协议无法写入此目标。`
        : "";
      return `<div class="target-card ${enabled ? "enabled" : ""} ${compat.compatible ? "" : "incompatible"}" data-target-id="${esc(target.id)}">
        <div class="target-head">
          <div class="target-mark ${esc(target.id)}">${esc(mark)}</div>
          <div class="target-title">
            <h3>${esc(target.name)}
              <span class="chip ${target.installed ? "green" : "amber"}">${target.installed ? "CLI 已安装" : "未检测到 CLI"}</span>
              <span class="chip ${target.exists ? "blue" : ""}">${target.exists ? "配置已存在" : "新建配置"}</span>
            </h3>
            <p>${esc(target.description)}</p>
          </div>
          <label class="switch" title="启用此目标"><input type="checkbox" data-target-toggle ${enabled ? "checked" : ""} ${compat.compatible && selected.length ? "" : "disabled"} /><span></span></label>
        </div>
        <div class="target-meta">
          <div class="target-path">${icon("file")}<code title="${esc(target.path)}">${esc(target.displayPath || target.path || "未检测到默认路径")}</code></div>
          <div class="target-status">
            <span class="chip">支持 ${esc(target.compatibleProtocols.map(protocolShort).join(" / "))}</span>
            ${target.cliPath ? `<span class="chip">${esc(basename(target.cliPath))}</span>` : ""}
          </div>
        </div>
        ${compat.compatible ? "" : `<div class="target-incompatible-note">${icon("warning")}<span>${selected.length ? `已选协议不兼容：${esc(skippedText || target.protocolLabels.join(" / ") + " 之外没有可写连接")}` : "先选择模型后才能判断兼容性。"}</span></div>`}
        <div class="target-options">
          <div class="option-grid">
            <div class="option-field"><label>密钥写法</label>
              <select class="select" data-target-option="keyMode" ${enabled ? "" : "disabled"}>
                ${keyModeOptions}
              </select>
            </div>
            <div class="option-field" style="grid-column:1/-1"><label>自定义配置路径（可选）</label><input class="input mono" data-target-option="configPath" value="${esc(options.configPath || "")}" placeholder="${esc(target.displayPath || target.path)}" ${enabled ? "" : "disabled"} /></div>
          </div>
          <div class="option-foot">
            <span class="option-hint">${esc(target.hint || "")}</span>
            <span class="chip ${enabled ? "green" : ""}">${enabled ? "将写入" : "未启用"}</span>
          </div>
        </div>
      </div>`;
    })
    .join("");

  const enabledCount = state.targets.filter((t) => targetEnabled(t)).length;
  $("#compatSummary").innerHTML = selected.length
    ? `${enabledCount} 个目标将被写入 · 协议不兼容的目标不会改动任何文件`
    : "选择模型后才能生成目标配置";
  $("#toReviewBtn").disabled = !selected.length || enabledCount === 0;
}

/* ------------------------------------------------------------------ review */
function activeFile() {
  return state.plan?.files?.find((f) => f.id === state.activeFileId) || state.plan?.files?.[0] || null;
}

function renderReview() {
  renderApplyResult();
  const summary = $("#planSummary");
  if (!state.plan) {
    summary.innerHTML = `<div class="summary-tile">先生成预览，再写入配置。</div>`;
    $("#fileList").innerHTML = `<div class="empty-mini">还没有生成计划。<br />回到第三步选择目标，然后点击“生成配置预览”。</div>`;
    $("#planWarnings").innerHTML = "";
    $("#previewPath").textContent = "—";
    $("#codePreview").innerHTML = `<span class="muted">生成预览后显示…</span>`;
    $("#previewNotes").innerHTML = "";
    $("#previewWarning").hidden = true;
    $("#applyBtn").disabled = true;
    $("#applyNote").textContent = "尚未生成计划";
    return;
  }
  const plan = state.plan;
  const files = plan.files || [];
  if (!state.activeFileId || !files.some((f) => f.id === state.activeFileId)) state.activeFileId = files[0]?.id || null;
  summary.innerHTML = [
    `<div class="summary-tile"><b>${plan.summary.total}</b>个文件</div>`,
    `<div class="summary-tile green"><b>${plan.summary.new}</b>新建</div>`,
    `<div class="summary-tile amber"><b>${plan.summary.update}</b>更新</div>`,
    `<div class="summary-tile"><b>${plan.summary.unchanged}</b>无变化</div>`,
    plan.summary.errors ? `<div class="summary-tile red"><b>${plan.summary.errors}</b>目标失败</div>` : "",
  ].join("");

  $("#fileList").innerHTML = files
    .map(
      (file) => `<button type="button" class="file-item ${file.id === state.activeFileId ? "active" : ""}" data-file-id="${esc(file.id)}">
        <span class="file-dot ${esc(file.status)}"></span>
        <span class="file-copy"><b>${esc(file.targetName)} · ${esc(basename(file.path))}</b><small title="${esc(file.path)}">${esc(file.displayPath)}</small></span>
        <span class="file-status ${esc(file.status)}">${file.status === "new" ? "新建" : file.status === "update" ? "更新" : file.status === "unchanged" ? "无变化" : esc(file.status)}</span>
      </button>`,
    )
    .join("") || `<div class="empty-mini">没有可写入的文件。请检查目标兼容性与路径。</div>`;
  $("#fileListSub").textContent = `${files.length} 个文件 · 预览中的密钥已打码`;

  const warnings = [];
  for (const target of plan.targets || []) {
    if (target.error) warnings.push(`${target.name}：${target.error}`);
    for (const skipped of target.skipped || []) warnings.push(`${target.name}：跳过 ${skipped.label} — ${skipped.reason}`);
    for (const warning of target.warnings || []) warnings.push(`${target.name}：${warning}`);
  }
  $("#planWarnings").innerHTML = [...new Set(warnings)]
    .slice(0, 30)
    .map((warning) => `<div>${icon("warning")}<span>${esc(warning)}</span></div>`)
    .join("");

  const file = activeFile();
  $("#previewPath").textContent = file?.displayPath || "—";
  $("#previewPath").title = file?.path || "";
  const fileWarnings = file?.warnings || [];
  const warningBox = $("#previewWarning");
  if (fileWarnings.length) {
    warningBox.hidden = false;
    warningBox.innerHTML = fileWarnings.slice(0, 4).map((w) => `<div>${esc(w)}</div>`).join("");
  } else {
    warningBox.hidden = true;
    warningBox.innerHTML = "";
  }
  renderPreviewCode(file);
  $("#previewNotes").innerHTML = file
    ? [...(file.notes || []), `大小 ${(file.size / 1024).toFixed(1)} KB · 格式 ${file.format}`].map((note) => `<div>${icon("check")}<span>${esc(note)}</span></div>`).join("")
    : "";
  const pending = files.filter((f) => f.status !== "unchanged").length;
  $("#applyBtn").disabled = pending === 0 || state.planApplied;
  $("#applyBtn").textContent = state.planApplied ? "已应用" : `应用 ${pending} 个文件`;
  $("#applyNote").textContent = state.planApplied ? "本次计划已写入；重新生成可再次应用。" : `将写入 ${pending} 个文件${$("#backupToggle").checked ? "，并备份现有文件" : "，不备份"}`;
}

function renderPreviewCode(file) {
  const pre = $("#codePreview");
  if (!file) {
    pre.innerHTML = `<span class="muted">选择一个文件查看内容…</span>`;
    return;
  }
  const text = state.viewMode === "diff" ? file.diff : file.contentMasked;
  if (!text) {
    pre.innerHTML = `<span class="muted">${state.viewMode === "diff" ? "内容与原文件一致，没有差异。" : "（空文件）"}</span>`;
    return;
  }
  pre.innerHTML = text
    .split("\n")
    .map((line) => {
      let cls = "diff-line";
      if (state.viewMode === "diff") {
        if (line.startsWith("+++") || line.startsWith("---")) cls += " header";
        else if (line.startsWith("@@")) cls += " hunk";
        else if (line.startsWith("+")) cls += " add";
        else if (line.startsWith("-")) cls += " del";
      }
      return `<span class="${cls}">${line ? esc(line) : " "}</span>`;
    })
    .join("");
}

function renderApplyResult() {
  const box = $("#applyResult");
  if (!state.appliedResults) {
    box.innerHTML = "";
    return;
  }
  const results = state.appliedResults.results || [];
  const applied = results.filter((r) => r.applied);
  const failed = results.filter((r) => r.error || (!r.applied && r.reason !== "内容未变化"));
  const backups = applied.filter((r) => r.backup);
  box.innerHTML = `<div class="success-panel">${icon("check")}<div>
    <b>已写入 ${applied.length} 个文件</b>${failed.length ? ` · ${failed.length} 个失败` : ""}
    ${backups.length ? `<br /><span class="muted">备份：${backups.slice(0, 3).map((r) => esc(r.backup.displayPath || r.backup.originalPath)).join("、")}${backups.length > 3 ? " 等" : ""}</span>` : "<br /><span class=\"muted\">未开启备份或没有已存在的文件。</span>"}
    ${failed.length ? `<br /><span class="muted">失败：${failed.slice(0, 3).map((r) => esc(r.error || "未知错误")).join("；")}</span>` : ""}
    <br /><span class="muted">多数智能体会在下次启动或 /reload 后读取新配置。</span>
  </div></div>`;
}

/* ------------------------------------------------------------------ plan / apply */
async function createPlan(button) {
  if (!selectionTotal()) {
    toast("请先选择至少一个模型。", { type: "error" });
    goStep("models");
    return;
  }
  const selections = Object.entries(state.selection)
    .map(([connectionId, set]) => ({ connectionId, modelIds: [...set] }))
    .filter((selection) => selection.modelIds.length);
  const targets = state.targets.map((target) => ({
    id: target.id,
    enabled: targetEnabled(target),
    options: { ...optionsFor(target.id) },
  }));
  if (!targets.some((t) => t.enabled)) {
    toast("没有启用的、协议兼容的目标。", { type: "error" });
    return;
  }
  try {
    const data = await withBusy(button, "生成中…", () =>
      api("/api/plan", {
        method: "POST",
        body: { selections, targets, includeCosts: false, limits: state.limits, reasoningMode: state.reasoningMode, capabilityModes: state.capabilityModes },
      }),
    );
    state.plan = data.plan;
    state.planApplied = false;
    state.appliedResults = null;
    state.activeFileId = data.plan.files?.[0]?.id || null;
    renderReview();
    renderRail();
    renderTargets();
    goStep("review");
    toast(`已生成 ${data.plan.summary.total} 个文件的预览`);
  } catch (error) {
    toast(error.message, { type: "error", title: "生成失败" });
  }
}

async function applyPlan(button) {
  if (!state.plan) return;
  try {
    const result = await withBusy(button, "正在写入…", () =>
      api("/api/apply", {
        method: "POST",
        body: { planId: state.plan.id, backup: $("#backupToggle").checked },
      }),
    );
    state.appliedResults = result;
    state.planApplied = true;
    renderReview();
    await refreshState({ render: false });
    renderAll();
    renderReview();
    const applied = (result.results || []).filter((r) => r.applied).length;
    toast(`已写入 ${applied} 个配置文件`, { title: "完成" });
  } catch (error) {
    toast(error.message, { type: "error", title: "写入失败" });
  }
}

/* ------------------------------------------------------------------ modal */
function openModal({ title, subtitle = "", body = "", footer = "", wide = false }) {
  const overlay = document.createElement("div");
  overlay.className = "modal-overlay";
  overlay.innerHTML = `<div class="modal ${wide ? "wide" : ""}" role="dialog" aria-modal="true">
    <div class="modal-head"><div><h2>${esc(title)}</h2>${subtitle ? `<p>${esc(subtitle)}</p>` : ""}</div><button type="button" class="icon-btn" data-modal-close aria-label="关闭">${icon("close")}</button></div>
    <div class="modal-body"></div>
    <div class="modal-foot"></div>
  </div>`;
  $("#modalRoot").appendChild(overlay);
  const bodyEl = $(".modal-body", overlay);
  const footEl = $(".modal-foot", overlay);
  if (typeof body === "string") bodyEl.innerHTML = body;
  else if (body instanceof Node) bodyEl.appendChild(body);
  if (typeof footer === "string") footEl.innerHTML = footer;
  const close = () => {
    overlay.remove();
    document.removeEventListener("keydown", onKey);
  };
  const onKey = (event) => {
    if (event.key === "Escape") close();
  };
  document.addEventListener("keydown", onKey);
  overlay.addEventListener("click", (event) => {
    if (event.target === overlay) close();
  });
  $$("[data-modal-close]", overlay).forEach((button) => button.addEventListener("click", close));
  setTimeout(() => overlay.querySelector("button, input, select")?.focus(), 60);
  return { overlay, bodyEl, footEl, close };
}

function confirmDialog({ title, message, confirmText = "确认", danger = false }) {
  return new Promise((resolve) => {
    const modal = openModal({ title, body: `<p class="muted" style="line-height:1.7;margin:0">${esc(message)}</p>` });
    modal.footEl.innerHTML = `<button type="button" class="btn ghost" data-cancel>取消</button><button type="button" class="btn ${danger ? "danger" : "primary"}" data-confirm>${esc(confirmText)}</button>`;
    let settled = false;
    const finish = (value) => {
      if (settled) return;
      settled = true;
      modal.close();
      resolve(value);
    };
    $("[data-cancel]", modal.footEl).addEventListener("click", () => finish(false));
    $("[data-confirm]", modal.footEl).addEventListener("click", () => finish(true));
    modal.overlay.addEventListener("click", (event) => {
      if (event.target === modal.overlay) finish(false);
    });
  });
}

/* ------------------------------------------------------------------ internal config modal */
async function openConfigModal() {
  let loaded;
  try {
    loaded = await api("/api/config");
  } catch (error) {
    toast(error.message, { type: "error", title: "无法读取内部配置" });
    return;
  }
  const modal = openModal({
    title: "内部配置",
    subtitle: "人类可读的单一事实来源。导出时再转换成 OpenCode / MiMo Code / Pi / ZCode / DeepSeek Harness 的格式。",
    body: `<div class="config-meta">
        <div><span>配置文件</span><code>${esc(loaded.path)}</code></div>
        <div><span>Schema</span><code>${esc(loaded.schemaPath)}</code></div>
      </div>
      <div class="warning-box">${icon("shield")}<div>这里不保存 API Key。密钥在本机凭据库中，或由 <code>apiKeyEnv</code> 指向的环境变量提供；自定义请求头会原样保存，请不要把密钥放进 header。修改后先点“保存”或“重新加载”，再导出。</div></div>
      ${loaded.error ? `<div class="error-panel">${icon("warning")}<span>${esc(loaded.error)}</span></div>` : ""}
      <textarea class="config-editor mono" spellcheck="false"></textarea>`,
    footer: `<button type="button" class="btn ghost" data-copy-path>${icon("copy")} 复制路径</button><button type="button" class="btn ghost" data-reload>${icon("refresh")} 重新加载磁盘文件</button><button type="button" class="btn primary" data-save>${icon("check")} 保存</button><button type="button" class="btn ghost" data-modal-close>关闭</button>`,
    wide: true,
  });
  const editor = $(".config-editor", modal.bodyEl);
  editor.value = loaded.text || JSON.stringify({ $schema: "./modelport.schema.json", version: 2, providers: [], limits: { maxOutput: 0, contextMode: "input", contextIncludesOutput: true }, selection: {}, agents: {} }, null, 2);
  $("[data-copy-path]", modal.footEl).addEventListener("click", async () => {
    await copyText(loaded.path);
    toast("配置路径已复制");
  });
  $("[data-reload]", modal.footEl).addEventListener("click", async (event) => {
    try {
      await withBusy(event.currentTarget, "读取中…", () => api("/api/config/reload", { method: "POST", body: {} }));
      modal.close();
      state.preferencesInitialized = false;
      await refreshState({ applyPreferences: true });
      invalidatePlan();
      renderAll();
      toast("已从磁盘重新加载内部配置");
    } catch (error) {
      toast(error.message, { type: "error", title: "重新加载失败" });
    }
  });
  $("[data-save]", modal.footEl).addEventListener("click", async (event) => {
    try {
      await withBusy(event.currentTarget, "保存中…", () => api("/api/config", { method: "PUT", body: { text: editor.value } }));
      modal.close();
      state.preferencesInitialized = false;
      await refreshState({ applyPreferences: true });
      invalidatePlan();
      renderAll();
      toast("内部配置已保存，后续导出会使用新配置");
    } catch (error) {
      toast(error.message, { type: "error", title: "配置未保存" });
    }
  });
}

/* ------------------------------------------------------------------ import modal */
async function openImportModal() {
  const modal = openModal({
    title: "导入现有配置",
    subtitle: "从本机已有的 OpenCode / MiMo Code / Pi / ZCode 配置中读取提供商与模型。不会修改原文件。",
    body: `<div class="empty-mini">正在扫描本机配置…</div>`,
    wide: true,
  });
  modal.footEl.innerHTML = `<button type="button" class="btn ghost" data-rescan>${icon("refresh")} 重新扫描</button><button type="button" class="btn primary" data-import disabled>导入选中</button>`;
  const load = async () => {
    modal.bodyEl.innerHTML = `<div class="empty-mini">正在扫描本机配置…</div>`;
    $("[data-import]", modal.footEl).disabled = true;
    try {
      const data = await api("/api/import/scan");
      if (!data.candidates?.length) {
        modal.bodyEl.innerHTML = `<div class="table-empty">${icon("box")}<b>没有发现可导入的配置</b>${data.warnings?.map((w) => esc(w)).join("<br />") || "配置路径下没有找到提供商。你也可以直接新建连接。"}</div>`;
        return;
      }
      modal.bodyEl.innerHTML = `${data.warnings?.length ? `<div class="warning-box">${icon("warning")}<div>${data.warnings.map((w) => esc(w)).join("<br />")}</div></div>` : ""}
        <div class="import-list">${data.candidates
          .map(
            (candidate) => `<label class="import-item ${candidate.existingId ? "disabled" : ""}">
              <input type="checkbox" class="checkbox" value="${esc(candidate.id)}" ${candidate.existingId ? "disabled" : "checked"} />
              <div class="import-copy">
                <b>${esc(candidate.label)}</b>
                <small>${esc(candidate.baseUrl)}</small>
                <div class="import-tags">
                  <span class="chip">${esc(protocolShort(candidate.protocol))}</span>
                  <span class="chip">${candidate.modelCount} 个模型</span>
                  ${candidate.hasKey ? `<span class="chip green">${esc(candidate.keyHint)}</span>` : `<span class="chip amber">无 Key</span>`}
                  ${candidate.existingId ? `<span class="chip blue">已存在</span>` : `<span class="chip">来自 ${esc(candidate.source)}</span>`}
                </div>
                <small style="margin-top:5px">${esc(candidate.sourcePath)}</small>
              </div>
              <span class="file-status">${candidate.existingId ? "跳过" : "可导入"}</span>
            </label>`,
          )
          .join("")}</div>`;
      const boxes = $$('input[type="checkbox"]', modal.bodyEl);
      const sync = () => {
        const count = boxes.filter((box) => box.checked && !box.disabled).length;
        const button = $("[data-import]", modal.footEl);
        button.disabled = count === 0;
        button.textContent = `导入 ${count} 个提供商`;
      };
      boxes.forEach((box) => box.addEventListener("change", sync));
      sync();
    } catch (error) {
      modal.bodyEl.innerHTML = `<div class="error-panel">${icon("warning")}<span>${esc(error.message)}</span></div>`;
    }
  };
  $("[data-rescan]", modal.footEl).addEventListener("click", load);
  $("[data-import]", modal.footEl).addEventListener("click", async (event) => {
    const ids = $$('input[type="checkbox"]', modal.bodyEl)
      .filter((box) => box.checked && !box.disabled)
      .map((box) => box.value);
    if (!ids.length) return;
    const button = event.currentTarget;
    try {
      const result = await withBusy(button, "导入中…", () => api("/api/import", { method: "POST", body: { ids } }));
      modal.close();
      await refreshState({ render: false });
      if (result.imported?.length) {
        state.activeConnectionId = result.imported[0].id;
        ensureActiveConnection();
        renderAll();
        toast(`导入了 ${result.imported.length} 个提供商`, { title: "从现有配置导入" });
        goStep(result.imported.some((c) => (c.models || []).length) ? "models" : "connect");
      } else {
        renderAll();
        toast(result.skipped?.[0]?.reason || "没有新的提供商可导入", { type: "error" });
      }
    } catch (error) {
      toast(error.message, { type: "error" });
    }
  });
  await load();
}

/* ------------------------------------------------------------------ backups modal */
async function openBackupsModal() {
  const modal = openModal({
    title: "配置备份",
    subtitle: "每次写入前自动备份；恢复会先把当前文件再备份一次。",
    body: `<div class="empty-mini">加载中…</div>`,
    wide: true,
  });
  modal.footEl.innerHTML = `<button type="button" class="btn ghost" data-modal-close>关闭</button>`;
  try {
    const data = await api("/api/backups");
    if (!data.backups?.length) {
      modal.bodyEl.innerHTML = `<div class="table-empty">${icon("refresh")}<b>还没有备份</b>应用配置时勾选“写入前备份现有文件”即可生成。</div>`;
      return;
    }
    modal.footEl.innerHTML = `<button type="button" class="btn danger" data-clear-backups>${icon("trash")} 清空备份</button><button type="button" class="btn ghost" data-modal-close>关闭</button>`;
    $("[data-clear-backups]", modal.footEl).addEventListener("click", async () => {
      const ok = await confirmDialog({
        title: "清空全部备份？",
        message: `将永久删除 ${data.backups.length} 个备份文件（约 ${(data.backups.reduce((sum, b) => sum + (b.size || 0), 0) / 1024).toFixed(1)} KB）。现有配置文件不受影响，但之后无法再恢复到历史版本。`,
        confirmText: "清空",
        danger: true,
      });
      if (!ok) return;
      try {
        const result = await withBusy($("[data-clear-backups]", modal.footEl), "清空中…", () =>
          api("/api/backups", { method: "DELETE", body: {} }),
        );
        await refreshState();
        toast(`已清空 ${result.removed} 个备份`);
        modal.close();
      } catch (error) {
        toast(error.message, { type: "error", title: "清空失败" });
      }
    });
    modal.bodyEl.innerHTML = `<div class="backup-list">${data.backups
      .map(
        (backup) => `<div class="backup-item">
          <span class="chip">${esc(backup.targetName || backup.targetId)}</span>
          <div class="backup-copy"><b>${esc(backup.displayPath || backup.originalPath)}</b><small>${esc(backup.backupPath)}</small>
            <div class="backup-meta"><span class="chip">${esc(formatTime(backup.createdAt))}</span><span class="chip">${(backup.size / 1024).toFixed(1)} KB</span></div>
          </div>
          <button type="button" class="btn ghost xs" data-restore="${esc(backup.id)}">恢复</button>
        </div>`,
      )
      .join("")}</div>`;
    $$("[data-restore]", modal.bodyEl).forEach((button) => {
      button.addEventListener("click", async () => {
        const backup = data.backups.find((b) => b.id === button.dataset.restore);
        const ok = await confirmDialog({
          title: "恢复备份？",
          message: `将把 ${backup.displayPath || backup.originalPath} 覆盖为 ${formatTime(backup.createdAt)} 的备份内容。当前文件会先再次备份。`,
          confirmText: "恢复",
          danger: true,
        });
        if (!ok) return;
        try {
          await withBusy(button, "恢复中…", () => api(`/api/backups/${backup.id}/restore`, { method: "POST", body: {} }));
          await refreshState();
          toast("备份已恢复", { title: backup.targetName });
          modal.close();
        } catch (error) {
          toast(error.message, { type: "error" });
        }
      });
    });
  } catch (error) {
    modal.bodyEl.innerHTML = `<div class="error-panel">${icon("warning")}<span>${esc(error.message)}</span></div>`;
  }
}

/* ------------------------------------------------------------------ reveal / copy */
async function revealActiveFile() {
  const file = activeFile();
  if (!file || !state.plan) return;
  try {
    const data = await api(`/api/plan/${state.plan.id}/reveal`, { method: "POST", body: { fileId: file.id } });
    const modal = openModal({
      title: "完整配置（含真实密钥）",
      subtitle: `${file.displayPath} · 请勿把内容粘贴到公开位置`,
      body: `<pre class="reveal-box"></pre>`,
      footer: `<button type="button" class="btn ghost" data-copy>${icon("copy")} 复制</button><button type="button" class="btn primary" data-modal-close>关闭</button>`,
      wide: true,
    });
    $(".reveal-box", modal.bodyEl).textContent = data.content;
    $("[data-copy]", modal.footEl).addEventListener("click", async () => {
      await copyText(data.content);
      toast("已复制完整配置");
    });
  } catch (error) {
    toast(error.message, { type: "error" });
  }
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const area = document.createElement("textarea");
    area.value = text;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    document.execCommand("copy");
    area.remove();
  }
}

async function downloadActiveFile() {
  const file = activeFile();
  if (!file || !state.plan) return;
  try {
    const data = await api(`/api/plan/${state.plan.id}/reveal`, { method: "POST", body: { fileId: file.id } });
    const blob = new Blob([data.content], { type: "text/plain;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = basename(file.path);
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 2000);
    toast("已下载配置文件", { title: basename(file.path) });
  } catch (error) {
    toast(error.message, { type: "error" });
  }
}

/* ------------------------------------------------------------------ navigation */
function canOpenStep(step) {
  if (step === "targets" && selectionTotal() === 0) return "先在第二步选择至少一个模型。";
  return "";
}

function goStep(step, { push = true } = {}) {
  if (!["connect", "models", "targets", "review"].includes(step)) return;
  const reason = canOpenStep(step);
  if (reason) {
    toast(reason, { type: "error" });
    return;
  }
  // Entering review without a plan (e.g. clicking step 04 in the rail or a
  // #review deep link) generates one from the current selection instead of
  // blocking; createPlan navigates here again once it succeeds.
  if (step === "review" && !state.plan && !state.planGenerating) {
    state.planGenerating = true;
    Promise.resolve(createPlan(null)).finally(() => {
      state.planGenerating = false;
    });
    return;
  }
  state.step = step;
  $$(".page").forEach((page) => page.classList.toggle("active", page.id === `page-${step}`));
  renderRail();
  if (push) history.replaceState(null, "", `#${step}`);
  $("#scrollArea").scrollTo({ top: 0, behavior: "smooth" });
  if (step === "connect") renderConnect();
  if (step === "models") renderModels();
  if (step === "targets") renderTargets();
  if (step === "review") renderReview();
}

/* ------------------------------------------------------------------ events */
function bindEvents() {
  $$(".step").forEach((button) => button.addEventListener("click", () => goStep(button.dataset.step)));
  $("#themeToggle").addEventListener("click", toggleTheme);
  $("#importBtn").addEventListener("click", openImportModal);
  $("#configBtn").addEventListener("click", openConfigModal);
  $("#backupsBtn").addEventListener("click", openBackupsModal);

  $("#protocolGroup").addEventListener("click", (event) => {
    const button = event.target.closest("[data-protocol]");
    if (!button) return;
    state.protocol = button.dataset.protocol;
    syncFormChrome();
  });

  $("#toggleKey").addEventListener("click", () => {
    const input = $("#connApiKey");
    input.type = input.type === "password" ? "text" : "password";
    $("#toggleKey").innerHTML = icon(input.type === "password" ? "eye" : "eye-off");
  });

  $("#saveAndDiscover").addEventListener("click", (event) => saveConnection({ discover: true, button: event.currentTarget }));
  $("#saveOnly").addEventListener("click", (event) => saveConnection({ discover: false, button: event.currentTarget }));
  $("#cancelEdit").addEventListener("click", resetForm);

  $("#baseReset")?.addEventListener("click", resetForm);

  $("#connectionsList").addEventListener("click", async (event) => {
    const item = event.target.closest("[data-connection-id]");
    if (!item) return;
    const connection = state.connections.find((c) => c.id === item.dataset.connectionId);
    if (!connection) return;
    const action = event.target.closest("[data-action]")?.dataset.action;
    if (action === "discover") return discoverConnection(connection, event.target.closest("button"));
    if (action === "edit") return fillForm(connection);
    if (action === "delete") return deleteConnection(connection);
    state.activeConnectionId = connection.id;
    renderModels();
    goStep("models");
  });

  $("#providerTabs").addEventListener("click", (event) => {
    const add = event.target.closest('[data-action="add-connection"]');
    if (add) {
      goStep("connect");
      setTimeout(() => $("#connLabel").focus(), 250);
      return;
    }
    const tab = event.target.closest("[data-connection-id]");
    if (!tab) return;
    state.activeConnectionId = tab.dataset.connectionId;
    state.expandedKey = null;
    renderModels();
  });

  $("#modelSearch").addEventListener("input", (event) => {
    state.filters.query = event.target.value;
    renderModelsTable();
  });

  $("#modelFilters").addEventListener("click", (event) => {
    const button = event.target.closest("[data-filter]");
    if (!button) return;
    state.filters.filter = button.dataset.filter;
    $$("#modelFilters .filter").forEach((b) => b.classList.toggle("active", b === button));
    renderModelsTable();
  });

  $("#modelSort").addEventListener("change", (event) => {
    state.filters.sort = event.target.value;
    renderModelsTable();
  });

  $("#selectVisibleBtn").addEventListener("click", () => {
    const connection = activeConnection();
    if (!connection) return;
    for (const model of filterModels(connection)) selectedSet(connection.id).add(model.id);
    invalidatePlan();
    schedulePersistPreferences();
    renderModels();
    renderRail();
  });

  $("#clearSelectionBtn").addEventListener("click", () => {
    state.selection = {};
    invalidatePlan();
    schedulePersistPreferences(0);
    renderModels();
    renderRail();
    renderTargets();
  });

  $("#modelsTableWrap").addEventListener("change", (event) => {
    const checkbox = event.target.closest(".model-check");
    if (!checkbox) return;
    toggleModel(checkbox.dataset.conn, checkbox.dataset.model, checkbox.checked);
    const row = checkbox.closest("tr");
    row?.classList.toggle("selected", checkbox.checked);
    renderRail();
    renderTargets();
    $("#selectionSummary").innerHTML = selectionTotal()
      ? `已选 <b>${selectionTotal()}</b> 个模型 · 来自 ${new Set(selectedModels().map((x) => x.connection.id)).size} 个提供商`
      : "尚未选择模型";
    $("#toTargetsBtn").disabled = selectionTotal() === 0;
    renderModelsTable();
  });

  $("#modelsTableWrap").addEventListener("click", async (event) => {
    const actionEl = event.target.closest("[data-row-action]");
    if (!actionEl) return;
    const action = actionEl.dataset.rowAction;
    const connection = activeConnection();
    if (!connection) return;
    if (action === "probe-chat" || action === "probe-vision") {
      const key = actionEl.closest("tr")?.previousElementSibling?.dataset.rowKey || state.expandedKey;
      const modelId = key?.split("::").slice(1).join("::");
      const model = connection.models.find((m) => m.id === modelId);
      if (model) await probeModel(connection, model, action === "probe-vision" ? "vision" : "chat", actionEl);
      return;
    }
    const row = actionEl.closest("tr.model-row");
    const key = row?.dataset.rowKey || actionEl.closest("[data-detail]")?.dataset.detail || state.expandedKey;
    const modelId = key?.split("::").slice(1).join("::");
    const model = connection.models.find((m) => m.id === modelId);
    if (!model) return;
    if (action === "expand") {
      state.expandedKey = state.expandedKey === key ? null : key;
      renderModelsTable();
      return;
    }
    if (action === "save-override") {
      const detail = actionEl.closest(".model-detail-grid");
      if (detail) await saveOverride(connection, model, detail, actionEl);
      return;
    }
    if (action === "reset-override") {
      await resetOverride(connection, model, actionEl);
      return;
    }
  });

  $("#modelsTableWrap").addEventListener("click", (event) => {
    const active = event.target.closest('[data-action="discover-active"]');
    if (active && activeConnection()) discoverConnection(activeConnection(), active);
  });

  $("#modelsTableWrap").addEventListener("click", (event) => {
    const add = event.target.closest('[data-action="add-connection"]');
    if (add) goStep("connect");
  });

  $("#toTargetsBtn").addEventListener("click", () => goStep("targets"));
  $("#toReviewBtn").addEventListener("click", (event) => createPlan(event.currentTarget));

  const updateLimits = () => {
    const cap = Number($("#maxOutputLimit").value);
    state.limits = normalizeUiLimits({ maxOutput: Number.isFinite(cap) && cap > 0 ? cap : 0 });
    invalidatePlan();
    schedulePersistPreferences();
    renderLimits();
    renderModelsTable();
  };
  $("#maxOutputLimit").addEventListener("change", updateLimits);
  $("#regenerateBtn").addEventListener("click", () => {
    state.plan = null;
    state.planApplied = false;
    state.appliedResults = null;
    goStep("targets");
  });

  $("#reasoningModeControl").addEventListener("click", (event) => {
    const button = event.target.closest("[data-reasoning-mode]");
    if (!button) return;
    const mode = button.dataset.reasoningMode;
    if (!REASONING_MODES.includes(mode) || mode === state.reasoningMode) return;
    state.reasoningMode = mode;
    saveReasoningMode();
    invalidatePlan();
    renderTargets();
    toast(`推理能力：${REASONING_MODE_LABELS[mode]}`);
  });

  $("#capabilityModeControls").addEventListener("click", (event) => {
    const button = event.target.closest("[data-capability-mode]");
    if (!button) return;
    const key = button.closest("[data-capability-key]")?.dataset.capabilityKey;
    const mode = button.dataset.capabilityMode;
    if (!CAPABILITY_KEYS.includes(key) || !CAPABILITY_MODES.includes(mode)) return;
    if (state.capabilityModes[key] === mode) return;
    state.capabilityModes[key] = mode;
    saveCapabilityModes();
    invalidatePlan();
    renderTargets();
    toast(`${CAPABILITY_LABELS[key]}：${CAPABILITY_MODE_LABELS[mode]}`);
  });

  $("#targetGrid").addEventListener("change", (event) => {
    const card = event.target.closest("[data-target-id]");
    if (!card) return;
    const targetId = card.dataset.targetId;
    const options = optionsFor(targetId);
    if (event.target.matches("[data-target-toggle]")) {
      options.enabled = event.target.checked;
      saveTargetOptions();
      invalidatePlan();
      schedulePersistPreferences();
      renderTargets();
      return;
    }
    const field = event.target.closest("[data-target-option]");
    if (!field) return;
    const name = field.dataset.targetOption;
    options[name] = field.type === "checkbox" ? field.checked : field.value;
    saveTargetOptions();
    invalidatePlan();
    schedulePersistPreferences();
    if (name === "configPath") return;
    renderTargets();
  });

  $("#fileList").addEventListener("click", (event) => {
    const item = event.target.closest("[data-file-id]");
    if (!item) return;
    state.activeFileId = item.dataset.fileId;
    renderReview();
  });

  $$(".diff-toggle [data-view]").forEach((button) => {
    button.addEventListener("click", () => {
      state.viewMode = button.dataset.view;
      $$(".diff-toggle [data-view]").forEach((b) => b.classList.toggle("active", b === button));
      renderPreviewCode(activeFile());
    });
  });

  $("#copyPreviewBtn").addEventListener("click", async () => {
    const file = activeFile();
    if (!file) return;
    await copyText(file.contentMasked);
    toast("已复制预览内容（密钥已打码）");
  });
  $("#revealBtn").addEventListener("click", revealActiveFile);
  $("#downloadBtn").addEventListener("click", downloadActiveFile);
  $("#applyBtn").addEventListener("click", (event) => applyPlan(event.currentTarget));
  $("#backupToggle").addEventListener("change", () => {
    const pending = (state.plan?.files || []).filter((f) => f.status !== "unchanged").length;
    $("#applyNote").textContent = `将写入 ${pending} 个文件${$("#backupToggle").checked ? "，并备份现有文件" : "，不备份"}`;
  });

  window.addEventListener("hashchange", () => {
    const step = location.hash.replace("#", "");
    if (step && step !== state.step) goStep(step, { push: false });
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !$(".modal-overlay")) {
      if (state.step !== "connect") goStep("connect");
    }
  });
}

/* ------------------------------------------------------------------ init */
async function init() {
  applyTheme();
  bindEvents();
  if (!TOKEN || TOKEN.includes("__AMC_TOKEN__")) {
    document.body.innerHTML = `<div style="padding:40px;font-family:system-ui;color:#eee;background:#0b1016;min-height:100vh">
      <h2>请通过本地服务打开 ModelPort</h2><p>直接打开 index.html 无法连接本地 API。请在项目目录运行 <code>node src/cli.mjs --open</code>。</p></div>`;
    return;
  }
  try {
    await refreshState({ render: true });
    if (state.config?.error) toast(state.config.error, { type: "error", title: "内部配置已重建" });
    const hash = location.hash.replace("#", "");
    if (hash && ["connect", "models", "targets", "review"].includes(hash) && !canOpenStep(hash)) goStep(hash, { push: false });
    else goStep("connect", { push: false });
  } catch (error) {
    document.body.innerHTML = `<div style="padding:40px;font-family:system-ui;color:#eee;background:#0b1016;min-height:100vh">
      <h2>ModelPort 无法启动</h2><p>${esc(error.message)}</p><p>请确认本地服务仍在运行，或刷新页面重试。</p></div>`;
  }
}

init();
