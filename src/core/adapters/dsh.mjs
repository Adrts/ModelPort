/*
 * DeepSeek Harness 适配器：写入 ~/.dsh/profiles/<profile>/cordis.patch.yml
 * 中 @deepseek-ai/dsh-llm-pi-ai 条目的 providers，保留其他插件、注释和字段。
 *
 * 生成结果示例（两个提供商，每个两个模型，列出全部可输出字段）：
 *
 * - id: llm-pi-ai
 *   name: "@deepseek-ai/dsh-llm-pi-ai"
 *   config:
 *     providers:
 *       gateway-chat:
 *         displayName: Gateway Chat
 *         api: openai-completions
 *         baseURL: https://gateway.example/v1
 *         apiKeyEnv: GATEWAY_CHAT_API_KEY
 *         headers:
 *           X-Team: infra
 *         models:
 *           - id: gpt-4o
 *             name: GPT-4o
 *             contextWindow: 128000
 *             maxTokens: 16384
 *             input:
 *               - text
 *               - image
 *             reasoningEfforts: false
 *           - id: gpt-4o-mini
 *             name: GPT-4o mini
 *             contextWindow: 128000
 *             maxTokens: 16384
 *             reasoningEfforts: false
 *       gateway-anthropic:
 *         displayName: Gateway Anthropic
 *         api: anthropic-messages
 *         baseURL: https://anthropic.example
 *         apiKeyEnv: GATEWAY_ANTHROPIC_API_KEY
 *         models:
 *           - id: claude-sonnet-4-5
 *             name: Claude Sonnet 4.5
 *             contextWindow: 200000
 *             maxTokens: 64000
 *             input:
 *               - text
 *               - image
 *             reasoningEfforts: false
 *           - id: claude-haiku-4-5
 *             name: Claude Haiku 4.5
 *             contextWindow: 200000
 *             maxTokens: 8192
 *             reasoningEfforts: false
 *
 * 字段与可选值：
 * - api：openai-completions、openai-responses、anthropic-messages 三选一。
 * - apiKeyEnv：环境变量名；选用“不写密钥”时整个字段省略。
 * - headers：仅在连接带请求头时出现。
 * - contextWindow / maxTokens：可选，必须是正整数；省略时由 DSH 回退到路由的
 *   defaultContextWindow（1,000,000）和 defaultMaxTokens（128,000）。
 * - input：可选，只接受 text / image；省略时回退到 [text]。
 * - reasoningEfforts：ModelPort 固定写 false（非推理模型）；该字段也接受
 *   等级映射，例如 { off: null, low: low, high: high }。
 */
import { readdirSync, statSync } from "node:fs";
import path from "node:path";
import { updateDshProviders } from "../yaml-edit.mjs";
import { PROTOCOLS, resolveModelLimits, targetBaseUrl } from "./shared.mjs";
import { targetMetadata } from "../targets.mjs";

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

export const dshAdapter = {
  ...targetMetadata("dsh"),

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
    let contextCappedCount = 0;

    for (const entry of ctx.entries) {
      const api = PROTOCOLS[entry.connection.protocol]?.piApi;
      if (!api) {
        warnings.add(`DSH 不支持 ${entry.connection.protocol} 协议，已跳过 ${entry.connection.label}。`);
        continue;
      }
      const models = entry.models.map((model) => {
        const applied = resolveModelLimits(model, ctx.limits);
        if (applied.capped) cappedCount += 1;
        if (applied.contextCapped) contextCappedCount += 1;
        return {
          id: model.id,
          name: model.displayName,
          // All three targets treat context as the combined request+response window.
          ...(applied.contextWindow !== null ? { contextWindow: applied.contextWindow } : {}),
          ...(applied.maxOutput !== null ? { maxTokens: applied.maxOutput } : {}),
          ...(typeof model.vision === "boolean" ? { input: model.vision ? ["text", "image"] : ["text"] } : {}),
          // DSH always disables reasoning. Omitting the field keeps llm-pi-ai's
          // installed catalog capability, so it must be set to false explicitly.
          reasoningEfforts: false,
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
    }

    if (contextCappedCount) {
      warnings.add(`已按最大上下文上限 ${ctx.limits?.maxContext} 截断 ${contextCappedCount} 个模型的 contextWindow。`);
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
