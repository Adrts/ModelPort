import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { enrichModel } from "./enrich.mjs";
import { ZCODE_RESERVED_PROVIDER_ID } from "./adapters/shared.mjs";
import { configPaths } from "./paths.mjs";
import { parseJsonc } from "./util.mjs";
import { parseYaml } from "./yaml.mjs";

function readOptional(file) {
  try {
    return readFileSync(file, "utf8");
  } catch {
    return null;
  }
}

function resolveKey(value) {
  if (typeof value !== "string" || !value) return { apiKey: "", keyEnv: "" };
  const braced = /^\$\{([A-Za-z_][A-Za-z0-9_]*)\}$/.exec(value.trim());
  const dollar = /^\$([A-Za-z_][A-Za-z0-9_]*)$/.exec(value.trim());
  const opencodeEnv = /^\{env:([A-Za-z_][A-Za-z0-9_]*)\}$/.exec(value.trim());
  const name = braced?.[1] || dollar?.[1] || opencodeEnv?.[1] || "";
  // 环境变量引用只保留变量名：导入后继续在运行时读取，避免把当前值快照进 Vault。
  if (name) return { apiKey: "", keyEnv: name };
  if (value.startsWith("!") || value.startsWith("$$")) return { apiKey: "", keyEnv: "" };
  return { apiKey: value, keyEnv: "" };
}

export function protocolFromPackage(pkg = "", npm = "") {
  const value = `${pkg} ${npm}`.toLowerCase();
  if (value.includes("anthropic")) return "anthropic";
  if (value.includes("google") || value.includes("gemini") || value.includes("vertex")) return null;
  if (value.includes("openai-compatible/responses")) return "openai-responses";
  if (value.includes("openai-compatible")) return "openai-chat";
  if (value.includes("/openai/chat")) return "openai-chat";
  if (value.includes("/openai/responses") || value.trim().endsWith("/openai")) return "openai-responses";
  if (value.includes("responses")) return "openai-responses";
  return "openai-chat";
}

function protocolFromPiApi(api) {
  if (api === "anthropic-messages") return "anthropic";
  if (api === "google-generative-ai" || api === "google-vertex") return null;
  if (api === "openai-responses" || api === "openai-codex-responses") return "openai-responses";
  return "openai-chat";
}

function rawFromOpencodeModel(key, model) {
  const caps = model.capabilities || {};
  const input = Array.isArray(caps.input) ? caps.input : undefined;
  return {
    id: model.modelID || key,
    displayName: model.name || null,
    contextWindow: model.limit?.context,
    maxOutput: model.limit?.output,
    vision: input ? input.includes("image") : undefined,
    reasoning: caps.reasoning && typeof caps.reasoning === "object" ? Boolean(caps.reasoning.supported) : undefined,
    tools: typeof caps.tools === "boolean" ? caps.tools : undefined,
    modalities: input ? { input, output: Array.isArray(caps.output) ? caps.output : ["text"] } : undefined,
  };
}

function rawFromPiModel(model) {
  return {
    id: model.id,
    displayName: model.name || null,
    contextWindow: model.contextWindow,
    maxOutput: model.maxTokens,
    vision: Array.isArray(model.input) ? model.input.includes("image") : undefined,
    reasoning: typeof model.reasoning === "boolean" ? model.reasoning : undefined,
    modalities: Array.isArray(model.input) ? { input: model.input, output: ["text"] } : undefined,
  };
}

function rawFromOmpModel(model) {
  const input = Array.isArray(model.input) ? model.input.filter((value) => typeof value === "string") : undefined;
  return {
    id: model.id,
    displayName: typeof model.name === "string" ? model.name : null,
    contextWindow: model.contextWindow,
    maxOutput: model.maxTokens,
    vision: input ? input.includes("image") : undefined,
    reasoning: typeof model.reasoning === "boolean" ? model.reasoning : undefined,
    tools: typeof model.supportsTools === "boolean" ? model.supportsTools : undefined,
    modalities: input ? { input, output: ["text"] } : undefined,
  };
}

/** OMP 的 apiKey 先按环境变量名解析；未设置或为空时才当作字面密钥。 */
function resolveOmpKey(value, env = {}) {
  if (typeof value !== "string" || !value) return { apiKey: "", keyEnv: "" };
  if (value.startsWith("!")) return { apiKey: "", keyEnv: "" };
  if (/^[A-Za-z_][A-Za-z0-9_]*$/.test(value)) {
    // 与 OMP 的 $envExact 一致：Windows 上变量名大小写也必须完全匹配。
    const exact = Object.keys(env || {}).includes(value);
    const resolved = exact ? env[value] : undefined;
    if (typeof resolved === "string" && resolved !== "") return { apiKey: "", keyEnv: value };
  }
  return { apiKey: value, keyEnv: "" };
}

function protocolFromZcodeApiType(type = "") {
  const value = String(type).toLowerCase();
  if (value === "anthropic-messages") return "anthropic";
  if (value === "openai-responses") return "openai-responses";
  // openai-chat-completions 是 ZCode 的默认类型。
  return "openai-chat";
}

function candidateId(source, sourcePath, providerKey) {
  return createHash("sha1").update(`${source}|${sourcePath}|${providerKey}`).digest("hex").slice(0, 12);
}

function enrichCandidateModels(candidate) {
  const raw = candidate.rawModels || [];
  if (!raw.length) return [];
  return raw.map((model) => enrichModel(model));
}

function makeCandidate({ source, sourcePath, providerKey, label, providerId, protocol, baseUrl, keyInfo, rawModels, headers, warnings }) {
  return {
    id: candidateId(source, sourcePath, providerKey),
    source,
    sourcePath,
    sourceLabel: path.basename(sourcePath),
    providerKey,
    label,
    providerId,
    protocol,
    baseUrl,
    apiKey: keyInfo.apiKey,
    keyEnv: keyInfo.keyEnv,
    hasKey: Boolean(keyInfo.apiKey || keyInfo.keyEnv),
    keyHint: keyInfo.apiKey ? `${keyInfo.apiKey.slice(0, 4)}…${keyInfo.apiKey.slice(-4)}` : keyInfo.keyEnv ? `$${keyInfo.keyEnv}` : "",
    headers: headers || {},
    rawModels: rawModels || [],
    warnings: warnings || [],
  };
}

export function scanExistingConfigs({ home, env }) {
  const paths = configPaths(home, env);
  const candidates = [];
  const warnings = [];

  // -------- opencode --------
  try {
    const file = [paths.opencode.json, paths.opencode.jsonc].find((p) => existsSync(p));
    if (file) {
      const parsed = parseJsonc(readOptional(file) || "", { label: file }).value || {};
      if (parsed.providers && typeof parsed.providers === "object") {
        for (const [key, provider] of Object.entries(parsed.providers)) {
          if (!provider || typeof provider !== "object") continue;
          const protocol = protocolFromPackage(provider.package);
          if (!protocol) {
            warnings.push(`OpenCode 提供商 ${key} 使用已不支持的 Gemini 协议，已跳过。`);
            continue;
          }
          const baseUrl = provider.settings?.baseURL || provider.baseURL || provider.settings?.baseUrl;
          if (!baseUrl) continue;
          const keyInfo = resolveKey(provider.settings?.apiKey || provider.apiKey);
          const rawModels = Object.entries(provider.models || {}).map(([modelKey, model]) =>
            rawFromOpencodeModel(modelKey, model || {}),
          );
          candidates.push(
            makeCandidate({
              source: "opencode",
              sourcePath: file,
              providerKey: key,
              label: provider.name || key,
              providerId: key,
              protocol,
              baseUrl,
              keyInfo,
              rawModels,
              headers: provider.headers,
            }),
          );
        }
      } else if (parsed.provider && typeof parsed.provider === "object") {
        // opencode v1 (legacy) shape
        for (const [key, provider] of Object.entries(parsed.provider)) {
          if (!provider || typeof provider !== "object") continue;
          const protocol = protocolFromPackage(provider.npm, "");
          if (!protocol) {
            warnings.push(`OpenCode 提供商 ${key} 使用已不支持的 Gemini 协议，已跳过。`);
            continue;
          }
          const baseUrl = provider.options?.baseURL || provider.options?.baseUrl;
          if (!baseUrl) continue;
          const keyInfo = resolveKey(provider.options?.apiKey || provider.apiKey);
          const rawModels = Object.entries(provider.models || {}).map(([modelKey, model]) => ({
            id: model.id || modelKey,
            displayName: model.name || null,
            contextWindow: model.limit?.context,
            maxOutput: model.limit?.output,
            vision: typeof model.attachment === "boolean" ? model.attachment : undefined,
            reasoning: typeof model.reasoning === "boolean" ? model.reasoning : undefined,
            tools: typeof model.tool_call === "boolean" ? model.tool_call : undefined,
          }));
          candidates.push(
            makeCandidate({
              source: "opencode",
              sourcePath: file,
              providerKey: key,
              label: provider.name || key,
              providerId: key,
              protocol,
              baseUrl,
              keyInfo,
              rawModels,
            }),
          );
        }
      }
    }
  } catch (error) {
    warnings.push(`读取 OpenCode 配置失败：${error.message}`);
  }

  // -------- mimo (OpenCode V1 风格的 provider 字段) --------
  try {
    const merged = new Map();
    for (const file of [paths.mimo.config, paths.mimo.json, paths.mimo.jsonc]) {
      if (!existsSync(file)) continue;
      const parsed = parseJsonc(readOptional(file) || "", { label: file }).value || {};
      if (!parsed.provider || typeof parsed.provider !== "object") continue;
      for (const [key, provider] of Object.entries(parsed.provider)) {
        if (!provider || typeof provider !== "object") continue;
        merged.set(key, { provider, file });
      }
    }
    for (const [key, { provider, file }] of merged) {
      const protocol = protocolFromPackage(provider.npm, "");
      if (!protocol) {
        warnings.push(`MiMo Code 提供商 ${key} 使用已不支持的 Gemini 协议，已跳过。`);
        continue;
      }
      const baseUrl = provider.options?.baseURL || provider.options?.baseUrl;
      if (!baseUrl) continue;
      const keyInfo = resolveKey(provider.options?.apiKey);
      const rawModels = Object.entries(provider.models || {}).map(([modelKey, model]) => {
        const entry = model && typeof model === "object" ? model : {};
        return {
          id: entry.id || modelKey,
          displayName: entry.name || null,
          contextWindow: entry.limit?.context,
          maxOutput: entry.limit?.output,
          vision: typeof entry.attachment === "boolean" ? entry.attachment : undefined,
          reasoning: typeof entry.reasoning === "boolean" ? entry.reasoning : undefined,
          tools: typeof entry.tool_call === "boolean" ? entry.tool_call : undefined,
        };
      });
      candidates.push(
        makeCandidate({
          source: "mimo",
          sourcePath: file,
          providerKey: key,
          label: provider.name || key,
          providerId: key,
          protocol,
          baseUrl,
          keyInfo,
          rawModels,
          headers: provider.options?.headers,
        }),
      );
    }
  } catch (error) {
    warnings.push(`读取 MiMo Code 配置失败：${error.message}`);
  }

  // -------- pi --------
  try {
    const file = paths.pi.models;
    if (existsSync(file)) {
      const parsed = parseJsonc(readOptional(file) || "", { label: file }).value || {};
      for (const [key, provider] of Object.entries(parsed.providers || {})) {
        if (!provider || typeof provider !== "object" || !provider.baseUrl) continue;
        const protocol = protocolFromPiApi(provider.api);
        if (!protocol) {
          warnings.push(`Pi 提供商 ${key} 使用已不支持的 Gemini 协议，已跳过。`);
          continue;
        }
        const keyInfo = resolveKey(provider.apiKey);
        const rawModels = (provider.models || []).filter((m) => m && m.id).map(rawFromPiModel);
        candidates.push(
          makeCandidate({
            source: "pi",
            sourcePath: file,
            providerKey: key,
            label: provider.name || key,
            providerId: key,
            protocol,
            baseUrl: provider.baseUrl,
            keyInfo,
            rawModels,
            headers: provider.headers,
          }),
        );
      }
    }
  } catch (error) {
    warnings.push(`读取 Pi 配置失败：${error.message}`);
  }

  // -------- oh-my-pi（OMP 的 models.yml / models.yaml） --------
  try {
    const file = [paths.omp.models, paths.omp.modelsYaml].find((p) => existsSync(p));
    if (file) {
      const parsed = parseYaml(readOptional(file) || "", { label: file }).value || {};
      const providers = parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed.providers : null;
      if (providers && typeof providers === "object" && !Array.isArray(providers)) {
        for (const [key, provider] of Object.entries(providers)) {
          if (!provider || typeof provider !== "object" || Array.isArray(provider) || !provider.baseUrl) continue;
          const models = Array.isArray(provider.models) ? provider.models : [];
          const modelApi = models.find((m) => m && typeof m === "object" && typeof m.api === "string" && m.api)?.api;
          // 与 OMP 的 resolveProviderApi 一致：显式 api 优先，其次声明了 type 时按 openai-completions。
          const protocol = protocolFromPiApi(provider.api || (provider.type ? "openai-completions" : modelApi));
          if (!protocol) {
            warnings.push(`Oh My Pi 提供商 ${key} 使用已不支持的 Gemini 协议，已跳过。`);
            continue;
          }
          const rawModels = models.filter((m) => m && typeof m === "object" && m.id).map(rawFromOmpModel);
          candidates.push(
            makeCandidate({
              source: "omp",
              sourcePath: file,
              providerKey: key,
              label: key,
              providerId: key,
              protocol,
              baseUrl: provider.baseUrl,
              keyInfo: resolveOmpKey(provider.apiKey, env),
              rawModels,
              headers: provider.headers,
            }),
          );
        }
      }
    }
  } catch (error) {
    warnings.push(`读取 Oh My Pi 配置失败：${error.message}`);
  }

  // -------- zcode（个人配置 provider_config.json 的 providerRules） --------
  try {
    const file = paths.zcode.config;
    if (existsSync(file)) {
      const parsed = parseJsonc(readOptional(file) || "", { label: file }).value || {};
      const rules = parsed?.config?.providerConfigRules?.providerRules;
      if (Array.isArray(rules)) {
        for (const rule of rules) {
          if (!rule || typeof rule !== "object") continue;
          const providerId = typeof rule.providerId === "string" ? rule.providerId.trim() : "";
          // 与 ZCode 自身一致：只认个人自定义提供商，跳过内置模板与登录账号。
          if (!providerId || ZCODE_RESERVED_PROVIDER_ID.test(providerId)) continue;
          if (rule.config?.group && rule.config.group !== "standard-personal") continue;
          const api = rule.config?.api && typeof rule.config.api === "object" ? rule.config.api : {};
          if (!api.baseUrl) continue;
          const access = rule.config?.access && typeof rule.config.access === "object" ? rule.config.access : {};
          if (access.type && access.type !== "api-key") continue;
          const modelIds = Array.isArray(rule.config?.personalModelIds)
            ? rule.config.personalModelIds.filter((id) => typeof id === "string" && id.trim())
            : [];
          candidates.push(
            makeCandidate({
              source: "zcode",
              sourcePath: file,
              providerKey: providerId,
              label: rule.providerName || providerId,
              providerId,
              protocol: protocolFromZcodeApiType(api.type),
              baseUrl: api.baseUrl,
              keyInfo: resolveKey(access.apiKey),
              rawModels: modelIds.map((id) => ({ id, displayName: null })),
              headers: api.headers,
            }),
          );
        }
      }
    }
  } catch (error) {
    warnings.push(`读取 ZCode 配置失败：${error.message}`);
  }

  return { candidates: candidates.map((c) => ({ ...c, models: enrichCandidateModels(c) })), warnings };
}
