/*
 * Oh My Pi（OMP）适配器：写入 ~/.omp/agent/models.yml（或已有的 models.yaml）的
 * providers，不修改 config.yml。用本次选中的提供商和模型替换 providers，保留
 * 其他顶层设置和未知字段。
 *
 * 生成结果示例（providers 的键使用连接显示名称，保留大小写；两个提供商，每个两个模型，列出全部可输出字段）：
 *
 * providers:
 *   Gateway Chat:
 *     baseUrl: https://gateway.example/v1
 *     api: openai-completions
 *     apiKey: sk-literal-key
 *     headers:
 *       X-Team: infra
 *     models:
 *       - id: gpt-4o
 *         name: GPT-4o
 *         reasoning: true
 *         input: [text, image]
 *         supportsTools: true
 *         contextWindow: 128000
 *         maxTokens: 16384
 *         cost:
 *           input: 2.5
 *           output: 10
 *           cacheRead: 1.25
 *           cacheWrite: 1.25
 *       - id: gpt-4o-mini
 *         name: GPT-4o mini
 *         reasoning: false
 *         input: [text]
 *         contextWindow: 128000
 *   Gateway Anthropic:
 *     baseUrl: https://anthropic.example
 *     api: anthropic-messages
 *     apiKey: GATEWAY_ANTHROPIC_API_KEY
 *     models:
 *       - id: claude-sonnet-4-5
 *         name: Claude Sonnet 4.5
 *         reasoning: true
 *         input: [text, image]
 *         contextWindow: 200000
 *         maxTokens: 64000
 *
 * 字段与可选值：
 * - baseUrl / api：每个自定义提供商必填；api 为 openai-completions、
 *   openai-responses 或 anthropic-messages。
 * - apiKey：OMP 先把它当作环境变量名，变量未设置或为空时才当作字面密钥。
 *   env 模式写入裸变量名，literal 写入明文，none 省略并确保 auth: none/oauth
 *   能让提供商通过校验。
 * - headers：仅当连接带请求头或原配置已有请求头时出现。
 * - reasoning：仅当提供商声明布尔值时出现。
 * - input：["text"] 或 ["text", "image"]；省略表示未声明。
 * - supportsTools：仅当提供商声明布尔值时出现。
 * - contextWindow / maxTokens：仅在提供商或导出上限给出值时出现，必须为正数。
 * - cost：仅在“包含费用”开启且提供商返回价格时出现。
 */
import path from "node:path";
import { targetMetadata } from "../targets.mjs";
import { parseYaml, stringifyYaml } from "../yaml.mjs";
import { PROTOCOLS, formattedCost, mergeHeaders, resolveModelLimits, targetBaseUrl } from "./shared.mjs";

function agentDir(ctx) {
  const configured = ctx.configPaths?.omp;
  if (configured?.dir) return configured.dir;
  return path.join(ctx.home || ".", ".omp", "agent");
}

function configFilePath(ctx) {
  if (ctx.options?.configPath) return ctx.options.configPath;
  const dir = agentDir(ctx);
  const yml = ctx.configPaths?.omp?.models || path.join(dir, "models.yml");
  const yaml = ctx.configPaths?.omp?.modelsYaml || path.join(dir, "models.yaml");
  // OMP 优先读取 models.yml；仅当它不存在而用户已有 models.yaml 时写回该文件。
  if (!ctx.pathExists(yml) && ctx.pathExists(yaml)) return yaml;
  return yml;
}

function providerKey(entry) {
  const label = typeof entry.connection?.label === "string" ? entry.connection.label.trim() : "";
  return label || entry.providerId;
}

function resolveProviderKeys(entries, warnings) {
  const used = new Set();
  const keys = new Map();
  for (const entry of entries) {
    const base = providerKey(entry);
    let key = base;
    let n = 2;
    while (used.has(key.toLowerCase())) key = `${base}-${n++}`;
    if (key !== base) {
      warnings.add(`提供商显示名称「${base}」重复，Oh My Pi 配置中改写作「${key}」（保留大小写）。`);
    }
    used.add(key.toLowerCase());
    keys.set(entry, key);
  }
  return keys;
}

function buildModel(model, includeCosts, limits) {
  const applied = resolveModelLimits(model, limits);
  const entry = { id: model.id };
  if (typeof model.displayName === "string" && model.displayName.trim()) entry.name = model.displayName;
  if (typeof model.reasoning === "boolean") entry.reasoning = model.reasoning;
  if (typeof model.vision === "boolean") entry.input = model.vision ? ["text", "image"] : ["text"];
  if (typeof model.tools === "boolean") entry.supportsTools = model.tools;
  if (applied.contextWindow !== null) entry.contextWindow = applied.contextWindow;
  if (applied.maxOutput !== null) entry.maxTokens = applied.maxOutput;
  if (includeCosts && model.cost) {
    const cost = formattedCost(model);
    if (cost) entry.cost = cost;
  }
  return { entry, capped: applied.capped, contextCapped: applied.contextCapped };
}

export const ompAdapter = {
  ...targetMetadata("omp"),

  detect(ctx) {
    const file = configFilePath(ctx);
    return {
      path: file,
      exists: ctx.pathExists(file),
      installed: ctx.which("omp") !== null,
      cliPath: ctx.which("omp"),
      note: "配置目录 ~/.omp/agent（可用 PI_CONFIG_DIR / PI_CODING_AGENT_DIR / OMP_PROFILE 覆盖；暂不跟随 XDG 重定向）",
    };
  },

  build(ctx) {
    const warnings = new Set();
    let cappedCount = 0;
    let contextCappedCount = 0;
    const file = configFilePath(ctx);
    const existingText = ctx.readFile(file) || "";
    let doc = {};
    if (existingText.trim()) {
      const parsed = parseYaml(existingText, { label: file });
      if (parsed.hadComments) {
        warnings.add("重写 Oh My Pi 的 models.yml 会丢失原有 YAML 注释；其他设置与未知字段会保留。");
      }
      doc = parsed.value ?? {};
      if (typeof doc !== "object" || Array.isArray(doc)) {
        throw new Error(`${file} 的根节点必须是键值映射`);
      }
    }
    if (!doc.providers || typeof doc.providers !== "object" || Array.isArray(doc.providers)) {
      doc.providers = {};
    }
    const keys = resolveProviderKeys(ctx.entries, warnings);
    const selectedKeys = new Set(keys.values());
    for (const providerKey of Object.keys(doc.providers)) {
      if (!selectedKeys.has(providerKey)) delete doc.providers[providerKey];
    }

    for (const entry of ctx.entries) {
      const key = keys.get(entry);
      const existingRaw = doc.providers[key];
      const existing = existingRaw && typeof existingRaw === "object" && !Array.isArray(existingRaw) ? existingRaw : {};
      const provider = { ...existing };
      provider.baseUrl = targetBaseUrl(entry.connection.protocol, entry.connection.baseUrl);
      provider.api = PROTOCOLS[entry.connection.protocol].piApi;

      const keyMode = ctx.options?.keyMode || "literal";
      if (keyMode === "env") {
        provider.apiKey = entry.envVar;
        warnings.add(
          `环境变量 ${entry.envVar} 必须在启动 OMP 前设置且保持非空；models.yml 的 apiKey 会先按环境变量名解析，未设置或为空时会把变量名本身当作字面密钥。`,
        );
      } else if (keyMode === "literal" && entry.apiKey) {
        provider.apiKey = entry.apiKey;
        warnings.add(
          "API Key 会以明文写入 OMP 的 models.yml，请勿提交到公开仓库；OMP 会先尝试把该值当作环境变量名，若存在同名环境变量则使用其值。",
        );
      } else {
        delete provider.apiKey;
        if (!provider.auth || provider.auth === "apiKey") provider.auth = "none";
        if (keyMode === "none" && entry.apiKey) {
          warnings.add(
            "未写入 API Key；已确保该提供商可在缺少 apiKey 时加载（auth: none），OMP 仍会使用已保存的登录/环境凭据（如有）。",
          );
        }
      }
      if (provider.apiKey) {
        // Anthropic Messages 在省略 auth 时按 OAuth 风格发包；显式 apiKey 时固定为普通 API Key 写法。
        if (entry.connection.protocol === "anthropic" && (!provider.auth || provider.auth === "none")) {
          provider.auth = "apiKey";
        } else if (provider.auth === "none") {
          delete provider.auth;
        }
      }

      const headers = mergeHeaders(
        existing.headers,
        entry.connection.headers,
        ctx.managedHeaders?.[entry.providerId],
      );
      if (Object.keys(headers).length) provider.headers = headers;
      else delete provider.headers;

      provider.models = entry.models.map((model) => {
        const built = buildModel(model, ctx.includeCosts, ctx.limits);
        if (built.capped) cappedCount += 1;
        if (built.contextCapped) contextCappedCount += 1;
        return built.entry;
      });
      doc.providers[key] = provider;
    }

    if (contextCappedCount) {
      warnings.add(`已按最大上下文上限 ${ctx.limits?.maxContext} 截断 ${contextCappedCount} 个模型的 contextWindow。`);
    }
    if (cappedCount) {
      warnings.add(`已按最大输出上限 ${ctx.limits?.maxOutput} 截断 ${cappedCount} 个模型的 maxTokens。`);
    }

    return {
      files: [
        {
          path: file,
          format: "yaml",
          content: stringifyYaml(doc),
          existing: existingText,
          warnings: [...warnings],
          notes: [
            "只更新该 models.yml（或 models.yaml）的 providers；未选中的提供商和模型会被移除，其他顶层设置与未知字段保留，不改 config.yml 或默认模型。",
            "重启 OMP 以加载新模型。",
          ],
        },
      ],
      warnings: [...warnings],
    };
  },
};
