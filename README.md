# ModelPort · 模型港

> 一次接入，处处可用。把任意模型提供商接进你的智能体。

ModelPort 是一个本地运行的图形界面工具：填一个 **Base URL + API Key + 协议**，它会自动拉取模型列表，补齐**显示名称、上下文长度、多模态、推理、工具调用**等能力信息，然后为 **OpenCode、Pi、DeepSeek Harness（DSH）** 生成可直接使用的配置文件。写入前可以逐文件看差异、自动备份，并随时恢复。

提供商可以随时编辑；修改协议或 Base URL 会清空已发现模型。

## 它解决什么

现在每个 Coding Agent 都有自己的配置文件格式：

- OpenCode 用 `opencode.json(c)`，V2 的 `providers` 结构与 V1 完全不同；
- Pi 用 `models.json`，模型能力字段是一套独立 schema；
- DeepSeek Harness 用 profile 的 `cordis.patch.yml`，模型和提供商都在 `llm-pi-ai` 条目里。

同一个模型服务往往要重复配置几遍，而且每个字段的含义、上下文格式、密钥写法都不一样。ModelPort 把“连接 → 发现 → 能力识别 → 多目标生成”做成一条流水线，并保留人工修正的入口。

## 功能

- **自动发现模型**：支持 OpenAI Chat Completions、OpenAI Responses、Anthropic Messages 三种协议。
- **能力只取提供商声明**：以提供商 `/models` 返回的元数据为准；未声明的字段留空，不做名称推断。
- **识别“假上下文”网关**：如果大量模型返回同一个上下文值（常见于某些中转/聚合网关），会给出提示，但仍按提供商返回的原值保存，可由用户手动修正。
- **逐项修正**：上下文、最大输出、多模态、推理、工具、显示名称都可以在模型行展开后修改，修改会保存在本机。
- **可选实测**：对单个模型发一次最小请求，验证对话接口或图片输入是否真的可用（会产生极少量费用）。
- **多提供商、多模型**：可以同时选多个提供商的模型；不再设置默认模型，默认选择交给各智能体自己。
- **只改模型配置文件**：每个框架只写它配置模型/提供商的那一个文件，不生成或修改其他文件。
- **多目标生成**：一次生成多个智能体的配置，协议不兼容的目标会被明确标出。
- **输出上限**：三个框架都把 `context` 当作总窗口（输入 + 输出），导出时上下文直接写提供商原值，输出单独写；可设置统一输出上限，模型自身输出低于上限时保留原值。
- **推理导出模式**：目标页可全局选择「跟随提供商 / 全开推理 / 全不开推理」；`on/off` 只影响本次导出，不改动模型原始元数据或逐模型覆盖项。DSH 例外：始终关闭推理，不受该模式影响。
- **可读的内部配置**：所有提供商、模型、选择项和各目标导出选项都维护在一份 `modelport.json` 中；导出时才转换成各智能体格式。
- **按选中清单重建提供商**：保留现有配置里的未知字段和框架设置；providers 只保留本次选中的提供商，每个提供商的 models 只保留本次选中的模型，其余全部移除。DSH 只动 `llm-pi-ai` 条目的 `providers`。
- **写前预览 + 备份 + 恢复**：预览中的密钥自动打码；写入前备份原文件，备份页可一键恢复。
- **导入现有配置**：从本机已有的 OpenCode / Pi 配置中读取提供商和模型，不用重新填 Key。
- **零依赖**：只需要 Node.js，不需要安装任何 npm 包，也不依赖任何在线模型目录。
- **提供商可编辑**：地址、协议、名称、密钥都可以随时修改；改协议或地址会清空已发现模型，需要重新发现。
- **只改模型配置**：不会修改各智能体的默认模型、思考等级、effort、子代理模型、超时等框架设置。

## 内部配置：单一事实来源

ModelPort 不把“某个智能体的配置文件”当成数据源，而是维护一份人类可读的 **`~/.modelport/modelport.json`**。所有发现到的提供商、模型能力、默认选择和各目标导出选项都写在这里；OpenCode / Pi / DeepSeek Harness 的配置文件只在导出/应用时生成。

```json
{
  "$schema": "./modelport.schema.json",
  "version": 1,
  "providers": [
    {
      "id": "my-gateway",
      "name": "My Gateway",
      "protocol": "openai-responses",
      "baseUrl": "https://api.example.com/v1",
      "apiKeyEnv": "MY_GATEWAY_API_KEY",
      "models": [
        {
          "id": "vendor/model-pro",
          "name": "Model Pro",
          "contextWindow": 1000000,
          "maxOutput": 128000,
          "vision": true,
          "reasoning": true,
          "tools": true
        }
      ]
    }
  ],
  "limits": {
    "maxOutput": 32000,
    "contextMode": "input",
    "contextIncludesOutput": true
  },
  "selection": {
    "my-gateway": ["vendor/model-pro"]
  },
  "agents": {
    "opencode": { "enabled": true, "keyMode": "env" },
    "pi": { "enabled": true, "keyMode": "literal" },
    "dsh": { "enabled": true, "keyMode": "env" }
  }
}
```

规则：

- `protocol` 只允许 `openai-chat`、`openai-responses`、`anthropic`。
- 提供商可以随时编辑；修改协议或 Base URL 会清空该提供商已发现的模型，需要重新发现。
- 不再有默认模型：`defaultModel` 已移除，旧配置中的该字段会被忽略。
- Key **不写入这个文件**。优先使用本机凭据库；如果要让配置文件自包含，用 `apiKeyEnv` 指向环境变量。
- `headers` 会原样保存，请只放非敏感的网关标记；不要把 API Key 放进自定义请求头。确实需要鉴权头时，使用 `apiKeyEnv` + 对应目标的环境变量写法。
- `selection` 决定默认勾选哪些模型；`agents` 保存各目标的导出选项（是否启用、密钥写法、鉴权头、自定义路径）。
- 导出时只改“模型/提供商配置”，不改智能体框架本身的行为设置（默认模型、思考等级、effort、子代理模型、超时等）。
- `limits` 控制导出时的统一限制：`maxOutput` 是输出上限（0 = 不限制；模型未声明输出时按此上限写入，自身输出更小时保留自身值）。上下文按提供商返回的原值直接写入，三个框架都把它当作总窗口（输入 + 输出）。
- 同目录会生成 `modelport.schema.json`，VS Code / JetBrains 可以据此校验和补全。
- 手工编辑建议在 ModelPort 停止时进行，或编辑后立刻点右上角 **内部配置** → **重新加载磁盘文件**；运行中的 UI 勾选变化也会写回文件，可能覆盖未保存的手工修改。
- 应用配置时，ModelPort 以这份文件为输入，转换成目标格式；它不会把内部配置直接交给任何智能体。

## 导出限制：输出上限

OpenCode 的 `limit.context`、Pi 和 DSH 的 `contextWindow` 都表示**总上下文窗口**（输入 + 输出），所以 ModelPort 直接写提供商返回的原值，不再从中扣减输出；输出上限单独写：

```
输出上限 = 模型最大输出 < 全局上限 ? 模型最大输出 : 全局上限
上下文   = 提供商返回的 contextWindow（原值）
```

- 输出上限是可选的：`maxOutput: 0` 表示不限制，此时有效输出就是模型自身输出；模型未声明输出时留空。
- OpenCode 写 `limit.context` 和 `limit.output`，不写 `limit.input`。
- Pi 写 `contextWindow` 和 `maxTokens`；DSH 写 `contextWindow` 和 `maxTokens`，语义与总窗口一致。

> 三个框架都支持总窗口字段，因此不需要在配置里写"最大输入"；这样不会缩小框架感知到的窗口，也不会把输出预算从上下文里重复扣掉。

多模态（是否接受图片输入）在模型行展开后的「能力」里修改。

## 支持矩阵

| 目标 | 支持协议 | 默认配置路径 | 说明 |
| --- | --- | --- | --- |
| **OpenCode**（V2） | Chat / Responses / Anthropic | `~/.config/opencode/opencode.json(c)` | 只写 `providers`，保留默认模型等现有设置 |
| **Pi**（1.7+） | Chat / Responses / Anthropic | `~/.pi/agent/models.json` | 只改 `models.json`，不碰 `settings.json` |
| **DeepSeek Harness** | Chat / Responses / Anthropic | `~/.dsh/profiles/<profile>/cordis.patch.yml` | 只改 `llm-pi-ai` 条目的 `providers`，保留其他插件、注释和字段 |

> 不再内置 Google Gemini 原生协议。Gemini 模型可以通过提供 OpenAI Chat Completions 兼容接口的网关接入。

## 快速开始

### 环境要求

- Windows 10/11、macOS 或 Linux
- Node.js **20+**（推荐 22+）

### 启动

双击 `start.ps1`（Windows）或执行 `start.sh`（macOS / Linux），或在项目目录执行：

```bash
node bin/modelport.mjs --open
```

浏览器会打开 `http://127.0.0.1:3789`。如果没有自动打开，手动访问终端里打印的地址。

| 参数 / 环境变量 | 作用 |
| --- | --- |
| `--port 3789` / `AMC_PORT` | 指定端口；被占用时会自动向后寻找 |
| `--open` / `AMC_OPEN=1` | 启动后打开浏览器 |
| `--offline` / `AMC_OFFLINE=1` | 跳过所有在线请求（当前仅保留该开关以兼容旧启动脚本） |
| `AMC_HOME` | 覆盖“用户主目录”，主要用于测试 |
| `AMC_DATA_DIR` | 覆盖 ModelPort 数据目录 |
| `XDG_CONFIG_HOME` | 覆盖 OpenCode 配置根 |
| `PI_CODING_AGENT_DIR` | 覆盖 Pi agent 目录 |
| `DSH_PROFILE_DIR` | 覆盖 DSH profile 目录（默认 `~/.dsh/profiles/<profile>`） |
| `DSH_PROFILE` | 选择 DSH profile 名称（默认 `desktop`） |

本机数据默认保存在 `~/.modelport/`：

```
~/.modelport/
├── modelport.json       # 人类可读的内部配置（提供商、模型、选择、导出选项）
├── modelport.schema.json # 内部配置的 JSON Schema
├── state.json           # 运行时缓存与备份索引（不含 Key）
├── credentials.json     # API Key，文件权限 600
└── backups/             # 写入前备份
```

## 使用流程

1. **连接提供商**：填名称、协议、Base URL、API Key，点击「测试并获取模型」。也可以从已有的 OpenCode / Pi 配置导入。
2. **挑选模型**：搜索、筛选（多模态/推理/工具/待核对），勾选模型。每行的「多模态」开关可以直接切换图片输入能力。展开行可以修改更多能力值，或做一次实测。勾选和目标选项会自动写回 `modelport.json`（编辑该文件时请先参考上一节的手工编辑说明）。
3. **选择目标**：决定写入哪些智能体。协议不兼容的目标会显示“已选协议不兼容”，不会写任何东西。
4. **预览并写入**：检查差异，决定是否备份，点击「应用配置」。写入后重启智能体或执行 `/reload`。这一步就是把内部配置转换为目标智能体格式。

## 能力识别是怎么做的

每个字段只取提供商实际声明的值：

1. **提供商声明**：`/models` 响应里的 `context_length`、`input_modalities`、`supported_parameters`、`display_name` 等，原样采用。
2. **未声明就留空**：不按模型名称猜测上下文、输出、多模态、推理或工具能力。
3. **手工修正**：在模型行展开后保存，优先级最高，并持久化到本机。

不再从 models.dev / OpenRouter 等模型信息网站取数或做比对：提供商返回多少就写多少。

UI 里的「能力来源」表示值的来源：

- **提供商**：提供商自己声明的值；
- **手动**：你改过的值；
- **未提供**：提供商没有声明该值，界面留空，导出配置也不写该字段。

### 关于“聚合网关的上下文”

很多中转网关会给所有模型返回同一个 `context_length`（例如全部 1,015,296）。ModelPort 会检测到这种“整齐划一”并提示，但**仍按提供商返回的原值保存**；如果与实际不符，请在模型行展开后手动修改。

### 多模态能力

展开模型行后，在「能力」里勾选该模型是否接受图片输入：

- 提供商未声明视觉能力时默认不勾选；手动勾选会写入该模型的覆盖项（`vision`）。

「能力」列固定显示 **多模态 / 推理 / 工具** 三个标签，靠高亮颜色表示能力是否可用，具体状态见鼠标悬停提示：

- **多模态**（绿色高亮）：原生支持；
- **多模态**（琥珀色高亮）：提供商未声明支持，由用户手动打开；
- **多模态**（灰色）：原生支持但被手动关闭、明确不支持，或提供商未声明；
- **推理**（紫色高亮）/ **工具**（绿色高亮）：声明支持；灰色表示不支持或未声明。

### 成本与价格

不再从模型信息网站获取价格，导出的配置也不写价格字段。

## 密钥与安全

- API Key 只保存在本机 `~/.modelport/credentials.json`（POSIX 下权限 600），不会上传到任何 ModelPort 服务。
- 所有提供商请求都从本机直接发出，不访问任何第三方模型目录，不携带你的 Key。
- 预览中的 Key 会被替换成 `••••`。应用配置时才写入真实值；“显示密钥”按钮会在本地弹窗展示完整内容。
- 服务只监听 `127.0.0.1`，所有 API 都需要页面内的一次性会话令牌，并校验 Host / Origin，避免局域网访问和跨站请求。
- 备份文件可能包含旧配置里的 Key，位于 `~/.modelport/backups/`，写入时会尽量设置为 600。不要在公开仓库或共享目录里保存 `~/.modelport`。
- 支持三种密钥写法（按目标）：
  - **明文写入配置**：OpenCode / Pi 可以直接把 Key 写进配置；
  - **环境变量引用**：OpenCode 写 `{env:VAR}`、Pi 写 `$VAR`、DSH 写 `apiKeyEnv: VAR`；
  - **不写密钥**：由已有的环境变量或登录态提供。

> DSH 的模型配置只接受凭据引用（`apiKeyEnv`），ModelPort 不会把明文 Key 写入 `cordis.patch.yml`；请在 DSH 设置/凭据或环境变量中提供对应的变量。

## 各目标的具体行为

### OpenCode

- 只修改 `~/.config/opencode/opencode.json(c)` 这一个文件。
- 自动检测 `opencode.json` 和 `opencode.jsonc`，优先使用已存在的文件。
- V2 `providers.<id>`：
  - Chat：`@opencode/ai/providers/openai-compatible`
  - Responses：`@opencode/ai/providers/openai-compatible/responses`
  - Anthropic：`@opencode/ai/providers/anthropic-compatible`
- 模型写 `modelID`、`name`、`limit.context/output`（不写 `limit.input`）、`capabilities.tools/input/output/reasoning`。
  - `limit.context` 是提供商返回的整体窗口（输入 + 输出）；`limit.output` 是有效最大输出。
- **不写**顶层 `model` 等 OpenCode 框架设置，已有默认模型保持不变。
- 保留文件中已有未知字段和框架设置；providers 只保留本次选中的提供商和模型；注释会在写入后丢失（UI 会提示）。

### Pi

- 只修改 `~/.pi/agent/models.json` 这一个文件。
- 写 `providers.<id>`；`models` 是数组，只保留本次选中的模型。
- `api` 自动映射；Base URL 按协议去掉/补齐版本路径。
- `contextWindow` 写提供商返回的整体窗口原值；`maxTokens` 写有效最大输出。
- **不写** `settings.json`，默认模型/思考等级等 Pi 框架设置保持不变。
- 如果 `auth.json` 中已有同提供商凭据，Pi 会优先使用 `auth.json`，UI 会提示。

### DeepSeek Harness（DSH）

- 只修改当前 profile 的 `cordis.patch.yml`（默认 `~/.dsh/profiles/desktop/cordis.patch.yml`）。
- 只更新 `@deepseek-ai/dsh-llm-pi-ai` 条目下的 `config.providers`，保留其他插件条目、注释、`retryPolicy` 等字段。
- 每个提供商写：
  - `displayName`
  - `api`：Chat → `openai-completions`；Responses → `openai-responses`；Anthropic → `anthropic-messages`
  - `baseURL`
  - `apiKeyEnv`：凭据引用，不写明文 Key
  - `models[]`：`id`、`name`、`contextWindow`、`maxTokens`、`input`、`reasoningEfforts`
- `contextWindow` 是 DSH 的“请求 + 响应总上下文”，因此始终写整体窗口；`maxTokens` 写有效输出上限。
- DSH 统一关闭推理：无论全局推理模式或模型是否声明推理，`models[]` 都写 `reasoningEfforts: false`。不能省略该字段——`llm-pi-ai` 会把「字段缺失」理解为保留已安装目录的推理能力。
- 不写 `agent-default-model` 等其他条目；默认模型请在 DSH 内选择。

## 导入现有配置

点击右上角「导入现有配置」，会只读扫描：

- `~/.config/opencode/opencode.json(c)`（V2 `providers`，兼容 V1 `provider`）
- `~/.pi/agent/models.json`

解析出的提供商、Base URL、协议、Key（如果能在配置里直接读到）和模型会显示在弹窗里。确认导入后写入内部配置和本机凭据库；**不会修改原文件**。如果同一地址 + 协议已经存在，会跳过。

## 备份与恢复

- 每次应用配置时，如果目标文件已存在且勾选了「写入前备份」，会先复制到 `~/.modelport/backups/<时间>-<id>/`。
- 右上角「备份」可以看到记录并恢复；恢复前会把当前文件再备份一次。
- 备份只保留最近 200 条记录对应的文件（更早的文件会自动清理）。

## 开发

```bash
# 运行测试（Node 20+）
npm test

# 在受限沙箱里跳过子进程隔离（Node 22+）
npm run test:fast

# 或者直接跑某个测试文件
node test/unit/util.test.mjs
node test/e2e/api.test.mjs
```

项目结构：

```
bin/
  modelport.mjs            CLI 入口与启动参数
src/
  server/
    app.mjs                HTTP API、静态页、会话令牌
  core/
    discovery.mjs          三种协议的模型发现与实测
    modelport-config.mjs   内部配置的读写、校验、与运行时状态互转
    enrich.mjs             能力来源标记、手工修正、统一网关检测
    heuristics.mjs         模型 ID 分类与显示名称格式化
    importers.mjs          从现有配置导入
    planner.mjs            预览、路径校验、备份、应用、恢复
    adapters/              OpenCode / Pi / DeepSeek Harness 生成器
    yaml-edit.mjs          DSH cordis.patch.yml 的定向块编辑
    diff.mjs               行级 diff
    vault.mjs              本机凭据库
  web/                     原生 HTML/CSS/SVG 前端（无构建步骤）
  resources/               内部配置的 JSON Schema
test/
  unit/                    单元测试
  e2e/                     端到端测试
  support/                 模拟提供商与 UI 夹具
.tmp/                      本地测试临时产物（Git 忽略）
```

图片策略：仓库只保留文本资源（SVG 图标、Logo）；页面截图等位图不入库、不被工程引用，本地截图与测试产物统一放在被忽略的 `.tmp/` / `.screenshots/` 目录。

### 添加一个新目标

先在 `src/core/targets.mjs` 的 `TARGETS` 中加一条 descriptor：名称、标记、描述、协议、默认选项、允许的文件名、密钥模式与提示文案都只在这里定义一次。

然后在 `src/core/adapters/` 新建模块，导出：

```js
import { targetMetadata } from "../targets.mjs";

export const myAdapter = {
  ...targetMetadata("myagent"),
  detect(ctx) { /* 返回 { path, exists, installed, cliPath, note } */ },
  build(ctx) { /* 返回 { files: [{ path, content, format, existing, warnings, notes }], warnings } */ },
};
```

最后在 `src/core/adapters/index.mjs` 注册。服务端与前端都从 `/api/targets` 读取 descriptor，不需要再改 `planner.mjs`、前端常量或样式。

### Windows 沙箱提示

如果在本会话的受限沙箱里运行 `npm test` 报 `spawn EPERM`，这是 Windows 命名管道限制，不是测试失败。用：

```bash
node --test --test-isolation=none test/unit/util.test.mjs test/e2e/api.test.mjs
```

或者逐个直接运行测试文件。

## 常见问题

| 现象 | 处理 |
| --- | --- |
| `HTTP 401/403` | Key 错误或没有该模型的权限；确认 Key 没有多余空格。 |
| `HTTP 404` | Base URL 多半少了 `/v1` 或多了 `/v1`；改地址后重新发现。 |
| 发现到 0 个模型 | 该服务可能没有实现 `GET /models`；在高级设置里填「模型发现路径」，或先保存连接。 |
| 提供商填错了 | 点提供商卡片上的编辑按钮修改；改协议或地址后需要重新发现模型。 |
| DSH 卡片不可选 / 不出现 | 确认 `~/.dsh/profiles/<profile>/cordis.patch.yml` 存在，或用「自定义配置路径」指向它。 |
| DSH 提示缺少凭据 | DSH 只接受 `apiKeyEnv` 引用；在 DSH 设置/凭据或环境变量中提供该变量。 |
| 上下文明显不对 | 展开模型行手动修改；ModelPort 不会用第三方目录覆盖提供商返回的值。 |
| 写入后不生效 | 重启智能体；Pi 可执行 `/reload`；DSH 下一次请求会读取新配置。 |
| 公司代理 | 设置 `HTTPS_PROXY` 后使用 Node 24+ 的 `NODE_USE_ENV_PROXY=1` 启动。 |

## 已知限制

- 暂不支持 Codex 与 Claude Code；需要时可在 `src/core/adapters/` 重新添加。
- 仅支持三种通用协议；不直接支持 Google Gemini 原生 `generateContent`，Gemini 模型请通过 OpenAI Chat Completions 兼容网关接入。
- 上下文/输出/多模态/推理/工具完全来自提供商 `/models` 返回值或现有配置；缺少的字段留空，不做名称推断，可用手工修正补全。
- 不处理 Azure OpenAI 的 deployment / `api-version` 特殊路径；可以用自定义 Base URL + 请求头手工适配。
- DSH 的模型配置只接受凭据引用，ModelPort 不写明文 Key 到 `cordis.patch.yml`。
- 目前只写用户级配置，不自动写项目级 `.opencode/`、`.pi/`。
- 为避免越权写入，生成文件和自定义路径都必须位于当前用户主目录（或 `AMC_HOME`）内；把 `DSH_PROFILE_DIR` / `PI_CODING_AGENT_DIR` 指到其他盘符时，需要相应调整 `AMC_HOME`。
- 备份/凭据都是本机明文（权限受控），不是加密保险库；请保护你的 Windows 账户。

## 参考

- OpenCode V2 配置：[Providers](https://opencode.ai/docs/providers/)、[Migrate from V1](https://opencode.ai/docs/migrate-v1/)、[Models](https://opencode.ai/docs/models/)
- Pi 1.7：[Models configuration](https://pi.dev/docs/models)、[Providers](https://pi.dev/docs/providers)、[pi 仓库](https://github.com/earendil-works/pi)
- DeepSeek Harness：[DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness)、`@deepseek-ai/dsh-llm-pi-ai` 的 README 与 `docs/config-catalog.md`

## License

GPL-3.0-or-later。详见 [LICENSE](LICENSE)。

---

**ModelPort** 不隶属于 OpenAI、Anthropic、OpenCode、Pi 或 DeepSeek 项目。所有产品名和商标归其各自所有者。
