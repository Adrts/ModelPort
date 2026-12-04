# ModelPort · 模型港

> 填一次地址和密钥，把模型接进你正在用的 AI 编程助手。

ModelPort 是一个在本地运行的图形界面小工具：给它一个 **Base URL + API Key**，它会自动获取该服务下的模型，并生成 **OpenCode、MiMo Code、Pi、ZCode、DeepSeek Harness** 需要的配置文件。不需要安装 npm 依赖，密钥只留在你自己的电脑上。

## 它解决什么问题

每个 AI 编程助手都有自己的配置格式：

- OpenCode 用 `opencode.json(c)`；
- MiMo Code 用 `mimocode.json(c)`；
- Pi 用 `models.json`；
- ZCode 用 `~/.zcode/v2/provider_config.json`；
- DeepSeek Harness 用 `cordis.patch.yml`。

同一个模型服务往往要在几个地方各填一遍，字段名、上下文写法、密钥格式还都不一样。手写容易出错，换一个服务又要全部重来。

ModelPort 把它变成一次：

**填地址和 Key → 自动发现模型 → 勾选模型 → 选择助手 → 预览并写入**

写入前能看到每个文件的具体改动，并自动备份；写坏了可以一键恢复。它只改“模型/提供商”这部分配置，不会动各助手的默认模型、思考等级、子代理等设置。

## 功能一览

- **自动发现模型**：支持 OpenAI Chat Completions、OpenAI Responses、Anthropic Messages 三种常见协议。
- **能力来自提供商声明**：上下文、输出、多模态、推理、工具调用等字段只采用服务实际返回的值；没声明的留空，不按模型名字瞎猜。
- **可以手动修正**：展开模型行就能改上下文、最大输出、是否支持图片输入等，修改保存在本机。
- **一次写入多个助手**：可以同时选中 OpenCode / MiMo Code / Pi / ZCode / DeepSeek Harness，协议不兼容的组合会提前标出。
- **写前预览 + 自动备份 + 一键恢复**：预览中的密钥会自动打码。
- **从现有配置导入**：读取本机已有的 OpenCode / MiMo Code / Pi / ZCode 配置，不用重新填 Key。
- **提供商随时可改**：名称、地址、协议、密钥都能编辑；改协议或地址后需要重新发现模型。
- **零依赖、纯本地**：只需要 Node.js，不联网查模型目录，密钥不上传。

## 支持哪些助手

| 助手 | 写入的配置文件 | 说明 |
| --- | --- | --- |
| **OpenCode**（V2） | `~/.config/opencode/opencode.json(c)` | 只更新 `providers`，保留其他设置 |
| **MiMo Code** | `~/.config/mimocode/mimocode.json(c)` | 只更新 `provider`，保留其他设置 |
| **Pi**（1.7+） | `~/.pi/agent/models.json` | 不修改 `settings.json` |
| **ZCode** | `~/.zcode/v2/provider_config.json` | 新增/更新选中提供商的 `providerRules` 及模型的 `modelConfigRules.providerModelRules`；不动默认模型，也不删除其他条目（含官方 zai/bigmodel） |
| **DeepSeek Harness** | `~/.dsh/profiles/<profile>/cordis.patch.yml` | 只更新 `llm-pi-ai` 条目的 `providers` |

支持的协议：OpenAI Chat Completions、OpenAI Responses、Anthropic Messages。Gemini 等其他模型可以通过提供 OpenAI 兼容接口的网关接入。

> ZCode 的密钥只支持明文写入（`access.apiKey` 是普通字符串，没有环境变量引用写法）。ModelPort 会登记模型 ID，并把上下文窗口、最大输出、输入类型（图片/视频/PDF）、结构化输出/联网搜索能力以及提供商声明的推理等级写入 `modelConfigRules.providerModelRules`（不写显示名）；提供商未声明的项留空，由 ZCode 沿用推荐配置。ZCode 对没有内置规则的模型默认按 1M 上下文处理，写入实际值后容量与自动压缩时机才正确。文件不存在时 ModelPort 会直接创建；版本号不是 1 时拒绝写入，以免写坏整份配置。
>
> 旧版 ZCode 曾把提供商写在 `~/.zcode/cli/config.json`，该格式官方文档已不再收录，ModelPort 不再读写它。

## 快速开始

### 方式一：便携版（无需安装 Node.js，Windows）

1. 下载或自行打包 `ModelPort-portable-win-x64.zip`；
2. 解压到任意目录；
3. 双击 `start.cmd`。

打包方法见下文「打包便携版」。

### 方式二：已安装 Node.js 20+

```bash
node src/cli.mjs --open
```

也可以使用启动脚本（行为一致，按平台选一个）：

| 脚本 | 平台 | 用法 |
| --- | --- | --- |
| `start.cmd` | Windows | 双击即可 |
| `start.ps1` | Windows | `powershell -ExecutionPolicy Bypass -File start.ps1` |
| `start.sh` | macOS / Linux | `./start.sh` 或 `sh start.sh` |

启动后浏览器会自动打开 `http://127.0.0.1:3789`。如果没打开，手动访问终端里显示的地址即可；端口被占用时会自动往后找。

> 启动脚本优先使用同目录的 `runtime/node`（便携版自带），找不到才用系统 PATH 里的 `node`。

### 第一次使用：四步

1. **添加提供商**：点「添加提供商」，填写名称、协议、Base URL、API Key，然后点「测试并获取模型」。
   - 协议不确定时，先选「OpenAI Chat Completions」；
   - Base URL 一般以 `/v1` 结尾，例如 `https://api.example.com/v1`。

2. **挑选模型**：搜索、筛选并勾选要用的模型。展开某一行可以修改能力值，或发一次最小请求实测。

3. **选择写入目标**：勾选你正在使用的助手。协议不兼容的目标会显示提示，不会被写入。

4. **预览并应用**：检查差异，保持「写入前备份」勾选，点击「应用配置」。之后重启助手；Pi 可以执行 `/reload`，ZCode 约一秒内自动生效，DSH 下次请求会自动读取新配置。

> ModelPort 不会替你设置默认模型。写入完成后，请在各个助手内选择要用的模型。

## 常见问题

| 现象 | 处理 |
| --- | --- |
| `HTTP 401/403` | Key 错误或没有该模型的权限；确认 Key 没有多余空格。 |
| `HTTP 404` | Base URL 多半多了或少了 `/v1`；改地址后重新发现。 |
| 发现到 0 个模型 | 服务可能没有实现 `GET /models`；在高级设置里填「模型发现路径」，或先保存连接。 |
| 提供商填错了 | 点提供商卡片上的编辑按钮修改；改协议或地址后需要重新发现模型。 |
| DSH 卡片不可选 | 确认 `~/.dsh/profiles/<profile>/cordis.patch.yml` 存在，或用「自定义配置路径」指向它。 |
| DSH 提示缺少凭据 | DSH 只接受环境变量引用；在 DSH 设置或环境变量中提供对应变量。 |
| 上下文明显不对 | 展开模型行手动修改；ModelPort 不会用第三方目录覆盖提供商返回的值。 |
| 写入后不生效 | 重启智能体；Pi 可执行 `/reload`；ZCode 约一秒内自动生效；DSH 下一次请求会读取新配置。 |
| ZCode 里看不到写入的模型 | ZCode 约一秒检查一次 `provider_config.json`，文件内容有误会暂时忽略整份个人配置；可在 ZCode 的模型设置里确认提供商是否存在、是否被停用或隐藏。 |
| ZCode 提示需要登录 | 写入的提供商密钥是明文保存的；若仍出现登录门，请在 ZCode 内完成一次登录，或把默认模型切换为写入的 `<提供商>/<模型>`。 |
| 公司代理 | 设置 `HTTPS_PROXY`，并用 Node 24+ 的 `NODE_USE_ENV_PROXY=1` 启动。 |

## 数据与安全

- 所有请求都从本机直接发往你填写的模型服务，不经过任何 ModelPort 服务。
- API Key 保存在 `~/.modelport/credentials.json`（POSIX 下权限 600），不会上传。
- 服务只监听 `127.0.0.1`，并校验会话令牌与 Host / Origin，避免局域网访问和跨站请求。
- 预览中的 Key 会打码；备份文件可能包含旧配置里的 Key，请妥善保管 `~/.modelport`。
- 密钥写法按目标可选：明文写入、环境变量引用、不写。DSH 只接受环境变量引用，不会写明文 Key。

## 进阶

### 内部配置

ModelPort 用一份人类可读的 `~/.modelport/modelport.json` 作为唯一数据源，应用时才转换成各助手的配置格式；同目录会生成 `modelport.schema.json`，编辑器可据此校验。手工编辑建议在程序停止时进行，或改完点右上角「内部配置 → 重新加载磁盘文件」。

模型条目按“值 + 能力分组”书写，提供商未声明的字段直接省略，不再写 `null`：

```json
{
  "id": "gpt-4o",
  "name": "GPT-4o",
  "contextWindow": 128000,
  "maxOutput": 16000,
  "capabilities": { "vision": true, "reasoning": true, "tools": true, "structuredOutput": true },
  "modalities": { "input": ["text", "image"], "output": ["text"] },
  "reasoningEfforts": ["low", "high"],
  "nativeVision": true,
  "provenance": { "capabilities": { "vision": "manual" } }
}
```

`provenance` 只记录非提供商来源（`manual` / `config`）；未列出的字段视为来自提供商。配置文件当前版本为 `2`。

导出的上下文按提供商返回的原值写入（各目标都把它当作输入 + 输出的总窗口）；输出上限可以统一设置，模型自身输出更低时保留原值。

### 命令行参数与环境变量

| 参数 / 环境变量 | 作用 |
| --- | --- |
| `--port 3789` / `AMC_PORT` | 指定端口；被占用时自动向后寻找 |
| `--open` / `AMC_OPEN=1` | 启动后打开浏览器（默认行为） |
| `--no-open` | 启动后不打开浏览器 |
| `AMC_HOME` | 覆盖“用户主目录”，主要用于测试 |
| `AMC_DATA_DIR` | 覆盖 ModelPort 数据目录 |
| `XDG_CONFIG_HOME` | 覆盖 OpenCode / MiMo Code 配置根 |
| `MIMOCODE_HOME` | 覆盖 MiMo Code profile 根（全局配置在其 `config/` 下） |
| `PI_CODING_AGENT_DIR` | 覆盖 Pi agent 目录 |
| `DSH_PROFILE_DIR` | 覆盖 DSH profile 目录 |
| `DSH_PROFILE` | 选择 DSH profile（默认 `desktop`） |
| `ZCODE_PERSONAL_PROVIDER_CONFIG_FILE` | 覆盖 ZCode 个人配置（`provider_config.json`）的位置，与 ZCode 自身的同名变量一致 |

本机数据默认保存在：

```
~/.modelport/
├── modelport.json        # 内部配置（提供商、模型、选择、导出选项）
├── modelport.schema.json # 配置的 JSON Schema
├── state.json            # 运行时缓存与备份索引（不含 Key）
├── credentials.json      # API Key（权限 600）
└── backups/              # 写入前备份
```

### 打包便携版

ModelPort 零 npm 依赖，便携包只需带上 Node 运行时：

```powershell
powershell -ExecutionPolicy Bypass -File build-portable.ps1
```

生成 `dist/ModelPort-portable-win-x64.zip`（约 37 MB），目标电脑解压后双击 `start.cmd` 即可，不用安装 Node.js。固定 Node 版本用 `-NodeVersion 22.11.0`，使用本地离线包用 `-NodeZip C:\path\node.zip`。目前只打 `win-x64`。

### 开发

```bash
# 运行测试（Node 20+）
npm test

# 在受限沙箱里跳过子进程隔离（Node 22+）
npm run test:fast
```

项目结构：

```
start.cmd / start.ps1 / start.sh   启动器
build-portable.ps1                 打包便携版
src/
  cli.mjs                          启动入口与参数解析
  server/app.mjs                   HTTP API、静态页、会话令牌
  core/                            模型发现、配置、生成器、备份等
  core/adapters/                   OpenCode / MiMo Code / Pi / ZCode / DSH 适配器
  web/                             前端页面（原生 HTML/CSS/JS）
  resources/                       配置 JSON Schema
test/
  unit/                            单元测试
  e2e/                             端到端测试
  support/                         模拟提供商与测试夹具
```

新增一个助手目标：在 `src/core/targets.mjs` 注册描述信息，在 `src/core/adapters/` 实现适配器，然后在 `src/core/adapters/index.mjs` 注册。

### 已知限制

- 暂不支持 Codex 与 Claude Code。
- 只支持上述三种通用协议，不直接支持 Google Gemini 原生协议。
- 模型能力不按名称推断，缺少的字段留空，可手动补全。
- 只写用户级配置，不自动写项目级配置（如 `.opencode/`、`.mimocode/`、`.pi/`）。
- 为安全起见，写入路径必须在当前用户主目录（或 `AMC_HOME`）内。
- 备份与凭据都是本机明文（权限受控），不是加密保险库。

## 参考

- OpenCode：[Providers](https://opencode.ai/docs/providers/)、[Migrate from V1](https://opencode.ai/docs/migrate-v1/)、[Models](https://opencode.ai/docs/models/)
- MiMo Code：[配置文件](https://mimo.xiaomi.com/zh/mimocode/config-files)、[模型与提供商](https://mimo.xiaomi.com/zh/mimocode/models-provider)
- Pi 1.7：[Models](https://pi.dev/docs/models)、[Providers](https://pi.dev/docs/providers)、[pi 仓库](https://github.com/earendil-works/pi)
- ZCode：[文档](https://zcode.z.ai)、[配置说明](https://zcode.z.ai/docs/configuration)
- DeepSeek Harness：[仓库](https://github.com/deepseek-ai/deepseek-harness)、`@deepseek-ai/dsh-llm-pi-ai`

## License

GPL-3.0-or-later。详见 [LICENSE](LICENSE)。

---

**ModelPort** 不隶属于 OpenAI、Anthropic、OpenCode、MiMo、Pi、Z.ai/ZCode 或 DeepSeek 项目。所有产品名和商标归其各自所有者。
