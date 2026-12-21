/* Single source of truth for target metadata shared by core, server and UI. */
import { PROTOCOLS } from "./adapters/shared.mjs";

export const PROTOCOL_VALUES = Object.keys(PROTOCOLS);

const KEY_MODE_LABELS = {
  literal: "明文写入配置",
  env: "环境变量引用",
  none: "不写密钥",
};

export const TARGETS = {
  opencode: {
    id: "opencode",
    name: "OpenCode",
    short: "OpenCode",
    mark: "OC",
    description: "开源终端 Coding Agent，支持最广的提供商协议。",
    homepage: "https://opencode.ai",
    compatibleProtocols: PROTOCOL_VALUES,
    cliNames: ["opencode"],
    allowedBasenames: ["opencode.json", "opencode.jsonc"],
    keyModes: ["literal", "env", "none"],
    keyModeLabels: { ...KEY_MODE_LABELS },
    defaults: { enabled: true, keyMode: "literal", configPath: "" },
    hint: "只更新 providers 与 models，不改默认模型。",
  },
  mimo: {
    id: "mimo",
    name: "MiMo Code",
    short: "MiMo",
    mark: "MiMo",
    description: "小米推出的终端 Coding Agent，配置文件沿用 OpenCode V1 的 provider 格式。",
    homepage: "https://mimo.xiaomi.com/mimocode",
    compatibleProtocols: PROTOCOL_VALUES,
    cliNames: ["mimo"],
    allowedBasenames: ["mimocode.json", "mimocode.jsonc", "config.json"],
    keyModes: ["literal", "env", "none"],
    keyModeLabels: { ...KEY_MODE_LABELS },
    defaults: { enabled: true, keyMode: "literal", configPath: "" },
    hint: "只更新 provider 与 models，不改默认模型。",
  },
  pi: {
    id: "pi",
    name: "Pi",
    short: "Pi",
    mark: "π",
    description: "极简、可扩展的终端 Agent（earendil-works/pi）。",
    homepage: "https://pi.dev",
    compatibleProtocols: PROTOCOL_VALUES,
    cliNames: ["pi"],
    allowedBasenames: ["models.json"],
    keyModes: ["literal", "env", "none"],
    keyModeLabels: { ...KEY_MODE_LABELS },
    defaults: { enabled: true, keyMode: "literal", configPath: "" },
    hint: "只更新 Pi 的 models.json，不改 settings.json。",
  },
  omp: {
    id: "omp",
    name: "Oh My Pi",
    short: "OMP",
    mark: "OMP",
    description: "Pi 的社区增强分支（can1357/oh-my-pi），模型与提供商配置为 models.yml。",
    homepage: "https://omp.sh",
    compatibleProtocols: PROTOCOL_VALUES,
    cliNames: ["omp"],
    allowedBasenames: ["models.yml", "models.yaml"],
    keyModes: ["literal", "env", "none"],
    keyModeLabels: { ...KEY_MODE_LABELS, env: "写入环境变量名" },
    defaults: { enabled: true, keyMode: "literal", configPath: "" },
    hint: "只更新 models.yml 的 providers，不改 config.yml 或默认模型。",
  },
  zcode: {
    id: "zcode",
    name: "ZCode",
    short: "ZCode",
    mark: "Z",
    description: "智谱 ZCode 的自定义提供商配置（~/.zcode/v2/provider_config.json 的 providerRules，三种协议都支持）。",
    homepage: "https://zcode.z.ai",
    compatibleProtocols: PROTOCOL_VALUES,
    cliNames: ["zcode"],
    allowedBasenames: ["provider_config.json"],
    keyModes: ["literal", "none"],
    keyModeLabels: { ...KEY_MODE_LABELS },
    defaults: { enabled: true, keyMode: "literal", configPath: "" },
    hint: "只新增/更新选中的提供商及其模型 ID，不改默认模型，也不删除已有条目（含官方 zai/bigmodel）。",
  },
  dsh: {
    id: "dsh",
    name: "DeepSeek Harness",
    short: "DSH",
    mark: "DSH",
    description: "DeepSeek Harness 的模型/提供商配置（profile 的 cordis.patch.yml）。",
    homepage: "https://github.com/deepseek-ai/deepseek-harness",
    compatibleProtocols: PROTOCOL_VALUES,
    cliNames: ["dsh"],
    allowedBasenames: ["cordis.patch.yml"],
    keyModes: ["env", "none"],
    keyModeLabels: { ...KEY_MODE_LABELS, env: "写入 apiKeyEnv 引用" },
    defaults: { enabled: true, keyMode: "env", configPath: "" },
    hint: "只改 profile 的 cordis.patch.yml 中 llm-pi-ai 的 providers；密钥通过 apiKeyEnv 引用。",
  },
  vscode: {
    id: "vscode",
    name: "VS Code",
    short: "VS Code",
    mark: "VS",
    description: "Visual Studio Code 的 BYOK 自定义端点配置（用户配置目录的 chatLanguageModels.json，三种协议都支持）。",
    homepage: "https://code.visualstudio.com/docs/agent-customization/model-providers",
    compatibleProtocols: PROTOCOL_VALUES,
    cliNames: ["code"],
    allowedBasenames: ["chatLanguageModels.json"],
    keyModes: ["literal", "none"],
    keyModeLabels: { ...KEY_MODE_LABELS, literal: "明文写入请求头" },
    defaults: { enabled: true, keyMode: "literal", configPath: "" },
    hint: "只替换 vendor 为 customendpoint 的自定义端点分组，保留其他提供商分组。",
  },
};

export const TARGET_IDS = Object.keys(TARGETS);

/** Metadata exposed to adapters and to the /api/targets response. */
export function targetMetadata(id) {
  const target = TARGETS[id];
  if (!target) return null;
  const { id: targetId, name, short, mark, description, homepage, compatibleProtocols, cliNames, keyModes, keyModeLabels, hint } = target;
  return { id: targetId, name, short, mark, description, homepage, compatibleProtocols, cliNames, keyModes, keyModeLabels, hint };
}

export function defaultTargetOptions(id) {
  const target = TARGETS[id];
  return target ? { ...target.defaults } : {};
}

export function defaultAgentOptions() {
  return Object.fromEntries(TARGET_IDS.map((id) => [id, defaultTargetOptions(id)]));
}

export function allowedBasenames(id) {
  return TARGETS[id]?.allowedBasenames || [];
}

export function keyModesFor(id) {
  return TARGETS[id]?.keyModes || ["literal", "env", "none"];
}
