import { readdirSync, statSync } from "node:fs";
import path from "node:path";
import { updateDshProviders } from "../yaml-edit.mjs";
import { PROTOCOLS, resolveModelLimits, targetBaseUrl } from "./shared.mjs";

const API_BY_PROTOCOL = {
  "openai-chat": "openai-completions",
  "openai-responses": "openai-responses",
  anthropic: "anthropic-messages",
};

function profileRoot(ctx) {
  const home = ctx.home || process.env.USERPROFILE || process.env.HOME || ".";
  return path.join(home, ".dsh", "profiles");
}

function pickProfileDir(ctx) {
  if (ctx.env.DSH_PROFILE_DIR) return ctx.env.DSH_PROFILE_DIR;
  const root = profileRoot(ctx);
  const preferred = ctx.env.DSH_PROFILE || "desktop";
  const preferredDir = path.join(root, preferred);
  const preferredFile = path.join(preferredDir, "cordis.patch.yml");
  if (ctx.pathExists(preferredFile)) return preferredDir;
  // Fall back to the first profile that already has a patch file.
  try {
    for (const name of readdirSync(root)) {
      const dir = path.join(root, name);
      try {
        if (!statSync(dir).isDirectory()) continue;
      } catch {
        continue;
      }
      if (ctx.pathExists(path.join(dir, "cordis.patch.yml"))) return dir;
    }
  } catch {
    /* no profiles yet */
  }
  return preferredDir;
}

function patchPath(ctx) {
  if (ctx.options?.configPath) return ctx.options.configPath;
  const configured = ctx.configPaths?.dsh?.patch;
  if (configured && ctx.pathExists(configured)) return configured;
  return path.join(pickProfileDir(ctx), "cordis.patch.yml");
}

function reasoningEffortsFor(model) {
  const source = Array.isArray(model.reasoningEfforts) ? model.reasoningEfforts : [];
  const levels = source
    .map((value) => String(value).toLowerCase())
    .filter((value) => value && !["off", "none", "default"].includes(value));
  if (!levels.length) return null;
  const map = {};
  for (const level of levels) map[level] = level;
  return map;
}

export const dshAdapter = {
  id: "dsh",
  name: "DeepSeek Harness",
  short: "DSH",
  description: "DeepSeek Harness 的模型/提供商配置（profile 的 cordis.patch.yml）。",
  homepage: "https://github.com/deepseek-ai/deepseek-harness",
  compatibleProtocols: Object.keys(PROTOCOLS),
  cliNames: ["dsh"],

  detect(ctx) {
    const file = patchPath(ctx);
    return {
      path: file,
      exists: ctx.pathExists(file),
      installed: ctx.pathExists(path.dirname(file)),
      cliPath: ctx.which("dsh"),
      note: "~/.dsh/profiles/<profile>/cordis.patch.yml 的 llm-pi-ai 条目",
    };
  },

  build(ctx) {
    const warnings = new Set();
    const file = patchPath(ctx);
    const existingText = ctx.readFile(file) || "";
    const providers = [];
    let cappedCount = 0;

    for (const entry of ctx.entries) {
      const api = API_BY_PROTOCOL[entry.connection.protocol];
      if (!api) {
        warnings.add(`DSH 不支持 ${entry.connection.protocol} 协议，已跳过 ${entry.connection.label}。`);
        continue;
      }
      const models = entry.models.map((model) => {
        const applied = resolveModelLimits(model, ctx.limits);
        if (applied.capped) cappedCount += 1;
        const efforts = reasoningEffortsFor(model);
        return {
          id: model.id,
          name: model.displayName,
          // All three targets treat context as the combined request+response window.
          ...(applied.rawContext !== null ? { contextWindow: applied.rawContext } : {}),
          ...(applied.maxOutput !== null ? { maxTokens: applied.maxOutput } : {}),
          ...(typeof model.vision === "boolean" ? { input: model.vision ? ["text", "image"] : ["text"] } : {}),
          ...(efforts ? { reasoningEfforts: efforts } : {}),
        };
      });
      providers.push({
        id: entry.providerId,
        displayName: entry.connection.label,
        api,
        baseURL: targetBaseUrl(entry.connection.protocol, entry.connection.baseUrl),
        apiKeyEnv: ctx.options.keyMode === "none" ? undefined : entry.envVar,
        headers: entry.connection.headers && Object.keys(entry.connection.headers).length ? entry.connection.headers : undefined,
        models,
      });
      if (ctx.options.keyMode === "literal") {
        warnings.add(
          `DSH 的模型配置只接受凭据引用，不会写入明文 Key；请在 DSH 设置/凭据或环境变量中提供 ${entry.envVar}。`,
        );
      }
    }

    if (cappedCount) {
      warnings.add(`已按最大输出上限 ${ctx.limits?.maxOutput} 截断 ${cappedCount} 个模型的 maxTokens。`);
    }

    let content;
    try {
      content = updateDshProviders(existingText, providers);
    } catch (error) {
      throw new Error(`无法修改 DSH 配置：${error.message}`);
    }
    const lines = content.split("\n");
    const looksValid = lines.some((line) => line.includes("@deepseek-ai/dsh-llm-pi-ai")) && lines.some((line) => /^\s*providers:\s*$/.test(line));
    if (!looksValid) warnings.add("生成的 DSH 配置未包含预期的 llm-pi-ai providers 结构，请人工检查。");

    return {
      files: [
        {
          path: file,
          format: "yaml",
          content,
          existing: existingText,
          warnings: [...warnings],
          notes: [
            "只修改该 profile 的 cordis.patch.yml 中 llm-pi-ai 条目的 providers；未选中的模型会被移除，保留其他插件、注释和字段。",
            "DSH 会在下一次请求时读取新配置，通常不需要重启。",
          ],
        },
      ],
      warnings: [...warnings],
    };
  },
};
