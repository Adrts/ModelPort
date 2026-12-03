import { mkdir, readFile, rename, stat, writeFile } from "node:fs/promises";
import { dirname } from "node:path";

export class UserError extends Error {
  constructor(message, { status = 400, code = "bad_request", details } = {}) {
    super(message);
    this.name = "UserError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function nowIso() {
  return new Date().toISOString();
}

export function slugify(input, fallback = "provider") {
  const ascii = String(input ?? "")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 48);
  return ascii || fallback;
}

export function uniqueId(base, taken) {
  let id = base;
  let n = 2;
  while (taken.has(id)) {
    id = `${base}-${n}`;
    n += 1;
  }
  return id;
}

export function keyHint(key) {
  if (!key) return "";
  if (key.length <= 9) return "•".repeat(Math.min(key.length, 8));
  const prefix = key.length > 24 ? 6 : 4;
  return `${key.slice(0, prefix)}…${key.slice(-4)}`;
}

export function maskSecretText(text, secrets = []) {
  let out = String(text ?? "");
  for (const secret of secrets) {
    if (!secret || secret.length < 6) continue;
    out = out.split(secret).join("••••••••••••");
  }
  const placeholder = /^(?:\{env:[A-Za-z_][A-Za-z0-9_]*\}|\$\{?[A-Za-z_][A-Za-z0-9_]*\}?|)$/;
  return out
    .replace(/\bsk-[A-Za-z0-9_-]{12,}\b/g, "sk-••••••••••••")
    .replace(/\b(?:Bearer|token)\s+[A-Za-z0-9._-]{16,}\b/gi, (m) => m.replace(/[A-Za-z0-9._-]{16,}$/, "••••••••••••"))
    .replace(
      /("(?:apiKey|api_key|authToken|accessToken|token|ANTHROPIC_AUTH_TOKEN|ANTHROPIC_API_KEY|x-api-key|authorization)"\s*:\s*")([^"]*)(")/gi,
      (match, prefix, value, suffix) => (placeholder.test(value) ? match : `${prefix}••••••••••••${suffix}`),
    )
    .replace(/(experimental_bearer_token\s*=\s*")[^"]*(")/gi, "$1••••••••••••$2");
}

/** Strip // and block comments from JSONC while preserving strings and newlines. */
export function stripJsonComments(input) {
  const src = String(input ?? "");
  let out = "";
  let inString = false;
  let escaped = false;
  let hadComments = false;
  for (let i = 0; i < src.length; i += 1) {
    const ch = src[i];
    const next = src[i + 1];
    if (inString) {
      out += ch;
      if (escaped) escaped = false;
      else if (ch === "\\") escaped = true;
      else if (ch === '"') inString = false;
      continue;
    }
    if (ch === '"') {
      inString = true;
      out += ch;
      continue;
    }
    if (ch === "/" && next === "/") {
      hadComments = true;
      out += "  ";
      i += 2;
      while (i < src.length && src[i] !== "\n") {
        out += " ";
        i += 1;
      }
      if (i < src.length) out += "\n";
      continue;
    }
    if (ch === "/" && next === "*") {
      hadComments = true;
      out += "  ";
      i += 2;
      while (i < src.length && !(src[i] === "*" && src[i + 1] === "/")) {
        out += src[i] === "\n" ? "\n" : " ";
        i += 1;
      }
      out += "  ";
      i += 1;
      continue;
    }
    out += ch;
  }
  return { text: out, hadComments };
}

export function stripTrailingCommas(input) {
  const src = String(input ?? "");
  let out = "";
  let inString = false;
  let escaped = false;
  for (let i = 0; i < src.length; i += 1) {
    const ch = src[i];
    if (inString) {
      out += ch;
      if (escaped) escaped = false;
      else if (ch === "\\") escaped = true;
      else if (ch === '"') inString = false;
      continue;
    }
    if (ch === '"') {
      inString = true;
      out += ch;
      continue;
    }
    if (ch === ",") {
      let j = i + 1;
      while (j < src.length && /\s/.test(src[j])) j += 1;
      if (src[j] === "}" || src[j] === "]") continue;
    }
    out += ch;
  }
  return out;
}

export function parseJsonc(text, { label = "JSON" } = {}) {
  const source = String(text ?? "").replace(/^\uFEFF/, "");
  const { text: withoutComments, hadComments } = stripJsonComments(source);
  const cleaned = stripTrailingCommas(withoutComments);
  try {
    return { value: JSON.parse(cleaned), hadComments };
  } catch (error) {
    const match = /position (\d+)/.exec(error.message);
    let hint = "";
    if (match) {
      const pos = Number(match[1]);
      const before = cleaned.slice(0, pos);
      const line = before.split("\n").length;
      const column = pos - before.lastIndexOf("\n");
      hint = `（第 ${line} 行第 ${column} 列）`;
    }
    throw new UserError(`${label} 解析失败${hint}：${error.message}`, { code: "invalid_json" });
  }
}

export async function readTextFile(path, { optional = true } = {}) {
  try {
    return await readFile(path, "utf8");
  } catch (error) {
    if (optional && error.code === "ENOENT") return null;
    throw error;
  }
}

export async function pathExists(path) {
  try {
    await stat(path);
    return true;
  } catch {
    return false;
  }
}

export async function writeFileAtomic(path, content, { mode = 0o644 } = {}) {
  await mkdir(dirname(path), { recursive: true });
  const tmp = `${path}.tmp-${process.pid}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  await writeFile(tmp, content, { encoding: "utf8", mode });
  try {
    await rename(tmp, path);
  } catch (error) {
    // Windows can refuse replacing an existing file if another process holds it open.
    try {
      await writeFile(path, content, { encoding: "utf8", mode });
    } finally {
      try {
        const { unlink } = await import("node:fs/promises");
        await unlink(tmp);
      } catch {
        /* ignore */
      }
    }
    if (error.code !== "EEXIST" && error.code !== "EPERM" && error.code !== "EACCES") throw error;
  }
  return path;
}

export function deepClone(value) {
  return value == null ? value : JSON.parse(JSON.stringify(value));
}

/** Merge patch into base. Objects merge recursively; arrays and scalars replace. */
export function deepMerge(base, patch) {
  if (patch === undefined) return deepClone(base);
  if (base === null || typeof base !== "object" || Array.isArray(base)) return deepClone(patch);
  if (patch === null || typeof patch !== "object" || Array.isArray(patch)) return deepClone(patch);
  const out = { ...base };
  for (const [key, value] of Object.entries(patch)) {
    out[key] = key in out ? deepMerge(out[key], value) : deepClone(value);
  }
  return out;
}

export function normalizeBaseUrl(input) {
  let raw = String(input ?? "").trim();
  if (!raw) return "";
  if (!/^https?:\/\//i.test(raw)) {
    const host = raw.split("/")[0].split(":")[0].toLowerCase();
    const local =
      host === "localhost" ||
      host === "0.0.0.0" ||
      host === "[::1]" ||
      host === "::1" ||
      /^127\./.test(host) ||
      /^10\./.test(host) ||
      /^192\.168\./.test(host) ||
      /^172\.(1[6-9]|2\d|3[01])\./.test(host);
    raw = `${local ? "http" : "https"}://${raw}`;
  }
  let url;
  try {
    url = new URL(raw);
  } catch {
    throw new UserError(`提供商地址不是合法 URL：${input}`, { code: "invalid_url" });
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    throw new UserError("提供商地址只支持 http:// 或 https://", { code: "invalid_url" });
  }
  let path = url.pathname.replace(/\/+$/, "");
  path = path.replace(/\/(chat\/completions|completions|responses|messages|models)$/i, "");
  path = path.replace(/\/+$/, "");
  url.pathname = path || "/";
  url.search = "";
  url.hash = "";
  const rendered = url.toString().replace(/\/$/, "");
  return rendered.endsWith("/") ? rendered.slice(0, -1) : rendered;
}

export function stripVersionSuffix(base, versions = ["v1", "v1beta"]) {
  let out = String(base ?? "").replace(/\/+$/, "");
  for (const v of versions) {
    if (out.toLowerCase().endsWith(`/${v}`)) {
      out = out.slice(0, -(v.length + 1));
      break;
    }
  }
  return out.replace(/\/+$/, "");
}

export function ensureOpenAiBase(base) {
  const clean = String(base ?? "").replace(/\/+$/, "");
  try {
    const url = new URL(clean);
    if (!url.pathname || url.pathname === "/") return `${clean}/v1`;
  } catch {
    return clean;
  }
  return clean;
}

export function discoveryUrl(protocol, base, customPath) {
  const clean = String(base ?? "").replace(/\/+$/, "");
  if (customPath) {
    if (/^https?:\/\//i.test(customPath)) return customPath;
    return `${clean}${customPath.startsWith("/") ? "" : "/"}${customPath}`;
  }
  if (protocol === "anthropic") {
    const root = stripVersionSuffix(clean, ["v1"]);
    return `${root}/v1/models`;
  }
  if (clean.endsWith("/models")) return clean;
  try {
    const url = new URL(clean);
    if (!url.pathname || url.pathname === "/") return `${clean}/v1/models`;
    if (/\/v\d+(?:beta|alpha)?$/i.test(url.pathname)) return `${clean}/models`;
  } catch {
    /* fall through */
  }
  return `${clean}/models`;
}

export function clampInt(value, { min = 1, max = 100_000_000, fallback = null } = {}) {
  if (value === null || value === undefined || value === "") return fallback;
  const n = Number(value);
  if (!Number.isFinite(n)) return fallback;
  return Math.min(max, Math.max(min, Math.round(n)));
}

export function formatTokens(n) {
  if (!Number.isFinite(n) || n <= 0) return "—";
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(n % 1_000_000 === 0 ? 0 : 1)}M`;
  if (n >= 1_000) return `${Math.round(n / 1_000)}K`;
  return String(n);
}

export function compareIso(a, b) {
  return String(a ?? "").localeCompare(String(b ?? ""));
}

export function isPlainObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

export function pickDefined(obj) {
  const out = {};
  for (const [key, value] of Object.entries(obj)) {
    if (value !== undefined) out[key] = value;
  }
  return out;
}
