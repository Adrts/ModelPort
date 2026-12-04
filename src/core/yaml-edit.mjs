/**
 * Minimal YAML block editor for DSH's cordis.patch.yml.
 *
 * The patch file is human-maintained: it holds other plugins, comments, and
 * `!!js` expressions we must not rewrite. This module therefore edits only the
 * `providers` mapping inside the `@deepseek-ai/dsh-llm-pi-ai` entry, preserving
 * every other line verbatim.
 */

const PLUGIN_NAME = "@deepseek-ai/dsh-llm-pi-ai";

function indentOf(line) {
  const match = /^( *)/.exec(line);
  return match ? match[1].length : 0;
}

function isBlankOrComment(line) {
  const trimmed = line.trim();
  return trimmed === "" || trimmed.startsWith("#");
}

function unquoteKey(key) {
  return key.replace(/^["']|["']$/g, "");
}

export function yamlScalar(value) {
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  if (typeof value === "boolean") return value ? "true" : "false";
  const text = String(value ?? "");
  if (text === "") return '""';
  const reserved = /^(?:true|false|null|yes|no|on|off|~)$/i.test(text);
  const numeric = /^[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?$/i.test(text);
  if (!reserved && !numeric && /^[A-Za-z0-9_./:@+-]+$/.test(text)) return text;
  return JSON.stringify(text);
}

function renderProviderBlock(provider, indent) {
  const pad = " ".repeat(indent);
  const child = " ".repeat(indent + 2);
  const lines = [`${pad}${provider.id}:`];
  if (provider.displayName) lines.push(`${child}displayName: ${yamlScalar(provider.displayName)}`);
  lines.push(`${child}api: ${yamlScalar(provider.api)}`);
  lines.push(`${child}baseURL: ${yamlScalar(provider.baseURL)}`);
  if (provider.apiKeyEnv) lines.push(`${child}apiKeyEnv: ${yamlScalar(provider.apiKeyEnv)}`);
  if (provider.headers && Object.keys(provider.headers).length) {
    lines.push(`${child}headers:`);
    for (const [key, value] of Object.entries(provider.headers)) {
      lines.push(`${child}  ${yamlScalar(key)}: ${yamlScalar(value)}`);
    }
  }
  lines.push(`${child}models:${provider.models.length ? "" : " []"}`);
  for (const model of provider.models) {
    lines.push(`${child}  - id: ${yamlScalar(model.id)}`);
    if (model.name) lines.push(`${child}    name: ${yamlScalar(model.name)}`);
    // DSH 把这些字段当作可选容量：省略时回退到路由默认值，但写成
    // `undefined` 会变成字符串 "undefined" 并让整条 provider 校验失败。
    if (Number.isInteger(model.contextWindow) && model.contextWindow > 0) {
      lines.push(`${child}    contextWindow: ${model.contextWindow}`);
    }
    if (Number.isInteger(model.maxTokens) && model.maxTokens > 0) {
      lines.push(`${child}    maxTokens: ${model.maxTokens}`);
    }
    if (Array.isArray(model.input) && model.input.length && !(model.input.length === 1 && model.input[0] === "text")) {
      lines.push(`${child}    input:`);
      for (const modality of model.input) lines.push(`${child}      - ${yamlScalar(modality)}`);
    }
    if (model.reasoningEfforts === false) {
      lines.push(`${child}    reasoningEfforts: false`);
    } else if (model.reasoningEfforts && Object.keys(model.reasoningEfforts).length) {
      lines.push(`${child}    reasoningEfforts:`);
      for (const [level, wire] of Object.entries(model.reasoningEfforts)) {
        lines.push(`${child}      ${level}: ${wire === null ? "null" : yamlScalar(wire)}`);
      }
    }
  }
  return lines;
}

/** Find the top-level list item that mounts the pi-ai adapter. */
function findEntry(lines) {
  const starts = [];
  for (let i = 0; i < lines.length; i += 1) {
    if (indentOf(lines[i]) === 0 && /^\s*-\s+/.test(lines[i])) starts.push(i);
  }
  for (let s = 0; s < starts.length; s += 1) {
    const start = starts[s];
    const end = s + 1 < starts.length ? starts[s + 1] : lines.length;
    for (let i = start; i < end; i += 1) {
      if (new RegExp(`name:\\s*["']?${PLUGIN_NAME.replace(/[/.]/g, "\\$&")}["']?\\s*(?:#.*)?$`).test(lines[i])) {
        return { start, end };
      }
    }
  }
  return null;
}

function findChildBlock(lines, start, end, key, indent) {
  for (let i = start; i < end; i += 1) {
    if (indentOf(lines[i]) !== indent) continue;
    const match = new RegExp(`^\\s*${key}:\\s*(.*)$`).exec(lines[i]);
    if (!match) continue;
    if (match[1].trim() !== "") return { line: i, inline: match[1].trim() };
    let blockEnd = i + 1;
    while (blockEnd < end && (isBlankOrComment(lines[blockEnd]) || indentOf(lines[blockEnd]) > indent)) blockEnd += 1;
    return { line: i, inline: null, blockEnd };
  }
  return null;
}

function renderProviders(providerMap, indent) {
  const lines = [" ".repeat(indent) + "providers:"];
  for (const provider of providerMap.values()) lines.push(...renderProviderBlock(provider, indent + 2));
  return lines;
}

/**
 * Replace the providers block with exactly the selected providers.
 * `providers` is an array of { id, displayName, api, baseURL, apiKeyEnv, headers?, models: [...] }.
 */
export function updateDshProviders(text, providers) {
  const source = String(text ?? "").replace(/\r\n/g, "\n");
  const lines = source.length ? source.split("\n") : [];
  const entry = findEntry(lines);
  if (!entry) {
    const configIndent = 2;
    const providerIndent = 4;
    const appended = [
      "- id: llm-pi-ai",
      `  name: "${PLUGIN_NAME}"`,
      "  config:",
      ...renderProviders(new Map(providers.map((p) => [p.id, p])), providerIndent),
    ];
    while (lines.length && lines[lines.length - 1].trim() === "") lines.pop();
    return `${[...lines, ...appended].join("\n")}\n`;
  }

  // config: block inside the entry
  const config = findChildBlock(lines, entry.start, entry.end, "config", 2);
  if (!config) {
    const base = entry.end;
    while (base > entry.start && lines[base - 1].trim() === "") lines.splice(base - 1, 1);
    const insert = ["  config:", ...renderProviders(new Map(providers.map((p) => [p.id, p])), 4)];
    lines.splice(entry.end, 0, ...insert);
    return `${lines.join("\n").replace(/\n+$/, "")}\n`;
  }
  if (config.inline && config.inline !== "{}") {
    throw new Error("DSH 的 config 使用了内联写法，暂不支持自动修改；请改为块状写法后重试。");
  }
  const configStart = config.line + 1;
  const configEnd = config.blockEnd ?? entry.end;
  const providersBlock = findChildBlock(lines, configStart, configEnd, "providers", 4);
  const providerMap = new Map(providers.map((p) => [p.id, p]));

  if (!providersBlock) {
    // Insert providers as the first key of config.
    const insert = renderProviders(providerMap, 4);
    lines.splice(configStart, 0, ...insert);
    return `${lines.join("\n").replace(/\n+$/, "")}\n`;
  }

  const blockStart = providersBlock.line;
  const blockEnd = providersBlock.blockEnd ?? configEnd;
  if (providersBlock.inline && providersBlock.inline !== "{}") {
    throw new Error("DSH 的 providers 使用了内联写法，暂不支持自动修改；请改为块状写法后重试。");
  }

  const rendered = renderProviders(providerMap, 4);
  lines.splice(blockStart, blockEnd - blockStart, ...rendered);
  return `${lines.join("\n").replace(/\n+$/, "")}\n`;
}
