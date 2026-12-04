# ModelPort · 模型港

> 填一次地址和密钥，把模型接进你正在用的 AI 编程助手。

ModelPort 是一个完全在本机运行的图形化配置工具。给它一组 **Base URL + API Key**，它会自动发现该服务可用的模型，并为 **OpenCode、MiMo Code、Pi、ZCode、DeepSeek Harness** 生成可直接读取的配置。它不需要安装任何 npm 依赖，也不会上传你的密钥。

适合同时使用多个 AI 编程助手、又不想反复手写提供商配置的开发者。

## 它解决什么问题

AI 编程助手各自使用不同的模型配置格式：

- OpenCode 用 `opencode.json(c)`；
- MiMo Code 用 `mimocode.json(c)`；
- Pi 用 `models.json`；
- ZCode 用 `provider_config.json`；
- DeepSeek Harness 用 `cordis.patch.yml`。

同一个模型服务，往往要在几个工具里各填一遍。字段名、上下文窗口写法、密钥格式都不一样；换一个服务，又得全部重来；手写 JSON/YAML 还容易写坏，出了问题也不容易看出改了什么。

ModelPort 把这件事收敛成一次：

**填地址和 Key → 自动发现模型 → 勾选模型 → 选择助手 → 预览差异 → 写入（自动备份）**

写入前能看到每个文件的具体改动，预览中的密钥会自动打码；写坏了可以从备份一键恢复。它只处理“提供商 / 模型”这部分配置，不会改动各助手的默认模型、思考等级、子代理等框架设置。

## 功能一览

- **自动发现模型**：支持 OpenAI Chat Completions、OpenAI Responses、Anthropic Messages 三种常见协议。
- **能力来自提供商声明**：上下文、输出上限、图片/视频/文件输入、推理、工具调用、结构化输出、原生联网等字段只采用服务实际返回的数据；没声明的留空，不按模型名字猜。
- **可以手动修正**：展开模型行即可修改上下文、最大输出和各项能力，也可以向提供商发一次最小请求实测。
- **一次写入多个助手**：可以同时勾选 OpenCode / MiMo Code / Pi / ZCode / DeepSeek Harness；协议不兼容的目标会提前标出。
- **写前预览 + 自动备份 + 一键恢复**：支持差异/完整视图，预览中的密钥自动打码。
- **从现有配置导入**：读取本机已有的 OpenCode / MiMo Code / Pi / ZCode 配置，不用重新填 Key。
- **提供商随时可改**：名称、地址、协议、密钥、请求头都能编辑；改协议或地址后需要重新发现模型。
- **零依赖、纯本地**：只需要 Node.js 20+，不联网查模型目录，密钥不上传。

## 支持哪些助手

> 表中的 `~` 表示当前用户主目录；Windows 下通常是 `C:\Users\<用户名>`。

| 助手 | 写入的配置文件 | 写入方式 | 密钥写法 |
| --- | --- | --- | --- |
| **OpenCode**（V2） | `~/.config/opencode/opencode.json(c)` | 用本次选中的提供商和模型替换 `providers`，其他设置保留 | 明文 / 环境变量 / 不写 |
| **MiMo Code** | `~/.config/mimocode/mimocode.json(c)`（或 `config.json`） | 用本次选中的提供商和模型替换 `provider`，其他设置保留 | 明文 / 环境变量 / 不写 |
| **Pi**（1.7+） | `~/.pi/agent/models.json` | 用本次选中的提供商和模型替换 `providers`，不改 `settings.json` | 明文 / 环境变量 / 不写 |
| **ZCode** | `~/.zcode/v2/provider_config.json` | 用本次选中的提供商和模型替换自定义 `providerRules` 与模型规则；官方 builtin/account、bigmodel 条目保留 | 明文 / 不写 |
| **DeepSeek Harness** | `~/.dsh/profiles/<profile>/cordis.patch.yml` | 只改 `llm-pi-ai` 条目的 `providers`，未选中的模型会被移除 | 环境变量 / 不写 |

> **重要：写入会替换提供商/模型列表。** OpenCode、MiMo Code、Pi、ZCode 和 DSH 都会以本次选择为准，替换对应配置文件中的提供商和模型列表；未选中的提供商会从这些文件里移除。ZCode 的官方 builtin/account、bigmodel 等条目属于框架设置，会原样保留。如果原文件里还有要保留的提供商，请先把它们导入 ModelPort（DSH 暂不支持导入），并在第二步一起勾选；同时保持「写入前备份现有文件」开启。

### 支持的协议

| 协议 | 适合的服务 | Base URL 提示 |
| --- | --- | --- |
| **OpenAI Chat Completions** | 大多数 OpenAI 兼容服务、网关 | 通常以 `/v1` 结尾，例如 `https://api.example.com/v1` |
| **OpenAI Responses** | 明确提供 Responses API 的网关 | 通常以 `/v1` 结尾；并非所有兼容服务都实现 |
| **Anthropic Messages** | Claude / Anthropic 兼容服务 | 填主机根路径或 `/anthropic` 前缀 |

协议不确定时，先选 **OpenAI Chat Completions**。Gemini 等其他模型可以通过提供 OpenAI 兼容接口的网关接入。

### 各助手的补充说明

- **OpenCode**：写入 V2 的 `providers` 格式；仍在使用 V1 `provider` 结构的配置，请先按官方指南迁移到 V2。导入功能可以读取旧配置，但写入使用 V2 结构。
- **ZCode**：密钥只能明文写入；配置的 `schemaVersion` 不是 1 时会拒绝写入，以免写坏整份配置。ModelPort 会登记提供商和模型 ID，并写入上下文窗口、最大输出、输入类型（图片/视频/PDF）、结构化输出/联网等能力以及提供商声明的推理等级；提供商未声明的元数据项留空，由 ZCode 使用推荐值。写入实际上下文后，ZCode 的容量判断和自动压缩时机才准确。应用后约一秒自动生效，不需要重启；会移除未选中的自定义提供商和模型规则，官方 builtin/account、bigmodel 等条目原样保留。
- **DeepSeek Harness**：只接受环境变量引用（`apiKeyEnv`），不会写入明文 Key；请在 DSH 设置/凭据或环境变量中提供对应变量。默认优先使用 `desktop` profile；不存在时会选择第一个已有 `cordis.patch.yml` 的 profile。配置会在下一次请求时读取。

## 快速开始

### 方式一：便携版（Windows，无需安装 Node.js）

1. 获取 `ModelPort-portable-win-x64.zip`（发布包或自行打包，见文末）；
2. 解压到任意目录；
3. 双击 `start.cmd`。

### 方式二：已安装 Node.js 20+

在项目目录运行：

```bash
node src/cli.mjs --open
```

也可以使用启动脚本（行为一致，按平台选一个）：

| 脚本 | 平台 | 用法 |
| --- | --- | --- |
| `start.cmd` | Windows | 双击即可 |
| `start.ps1` | Windows | `powershell -ExecutionPolicy Bypass -File start.ps1` |
| `start.sh` | macOS / Linux | `./start.sh` 或 `sh start.sh` |

启动脚本默认会打开浏览器；直接运行 `node src/cli.mjs` 时加上 `--open` 即可。地址一般是 `http://127.0.0.1:3789`；端口被占用时会自动往后找。如果浏览器没有自动打开，手动访问终端里显示的地址。

> 启动脚本优先使用同目录的 `runtime/node`（便携版自带），找不到才用系统 PATH 里的 `node`。

## 第一次使用：四步

### 1. 添加提供商

点「添加提供商」，填写名称、协议、Base URL、API Key，然后点「测试并获取模型」。

- 协议不确定时先选「OpenAI Chat Completions」；
- Base URL 一般以 `/v1` 结尾，例如 `https://api.example.com/v1`；
- API Key 留空表示使用无鉴权端点；保存后界面只显示掩码；
- 需要时展开「高级设置」，可以填写密钥环境变量名、自定义请求头和模型发现路径。

### 2. 挑选模型

搜索、筛选并勾选要用的模型。可以按图片、视频、文件、推理、工具、结构化输出、联网等能力筛选，也可以只看“未声明”的模型。

展开某一行可以：

- 修改上下文、最大输出和各项能力；
- 点「恢复自动」还原为提供商声明的值；
- 发一次最小请求测试对话或图片输入（可能产生少量费用）。

### 3. 选择写入目标

勾选你正在使用的助手。协议不兼容的目标会显示提示，不会被写入。

每个目标可以设置：

- **密钥写法**：明文写入、环境变量引用或不写密钥；ZCode 只支持明文/不写，DSH 只支持环境变量/不写；
- **自定义配置路径**：配置文件不在默认位置时使用；
- **导出限制**：最大输出上限（0 表示不限制），以及推理和各能力的「跟随 / 开启 / 关闭」三态。这里的调整只影响导出结果，不改动模型原始元数据或逐模型设置。

上下文窗口按模型当前生效的值写入（默认采用提供商原值，手动修改后以修改值为准）；各目标都把它当作输入+输出的总窗口。最大输出可以被统一封顶，模型自身输出更低时保留原值。

### 4. 预览并应用

检查差异，保持「写入前备份」勾选，点击「应用配置」。

- 可以在「差异 / 完整」之间切换，也可以复制或下载预览；
- 预览中的密钥默认打码，需要时可以临时显示；
- 写入后重启对应助手；Pi 可以执行 `/reload`，ZCode 约一秒内自动生效，DSH 下一次请求会自动读取新配置。

> ModelPort 不会替你设置默认模型。写入完成后，请在各个助手内选择要用的模型。

## 从现有配置导入

点击右上角「导入现有配置」，ModelPort 会扫描本机已有的 OpenCode / MiMo Code / Pi / ZCode 配置，并列出可导入的提供商。

- 相同协议和 Base URL 的提供商会自动跳过；
- 导入后建议点一次「重新发现模型」，刷新模型元数据；
- DSH 配置暂不支持导入；请手动添加提供商，并在目标卡片里指定它的 `cordis.patch.yml`。

## 常见问题

| 现象 | 处理 |
| --- | --- |
| `HTTP 401/403` | API Key 错误或没有该模型的权限；确认 Key 没有多余空格。 |
| `HTTP 404` | Base URL 多半多了或少了 `/v1`；改地址后重新发现。 |
| 发现到 0 个模型 | 服务可能没有实现 `GET /models`；在高级设置里填「模型发现路径」，或换用支持模型列表的网关。实在没有列表接口时，可先「仅保存」，再到「内部配置」手动补充模型。 |
| 提供商填错了 | 点提供商卡片上的编辑按钮修改；改协议或地址后需要重新发现模型。 |
| DSH 写到了错误的 profile | 在目标卡片里填写自定义配置路径，或设置 `DSH_PROFILE` / `DSH_PROFILE_DIR`。 |
| DSH 提示缺少凭据 | DSH 只接受环境变量引用；在 DSH 设置/凭据或环境变量中提供对应变量。 |
| 上下文明显不对 | 展开模型行手动修改；ModelPort 不会用第三方目录覆盖提供商返回的值。 |
| 写入后不生效 | 重启智能体；Pi 可执行 `/reload`；ZCode 约一秒内自动生效；DSH 下一次请求会读取新配置。 |
| Pi 的 Key 不生效 | 如果 Pi 的 `auth.json` 里保存了同一提供商的凭据，它会优先于 `models.json` 中的 `apiKey`；请更新或移除该凭据，或改用环境变量写法。 |
| ZCode 里看不到写入的模型 | ZCode 约一秒检查一次 `provider_config.json`，文件内容有误会暂时忽略整份个人配置；可在 ZCode 的模型设置里确认提供商是否存在、是否被停用或隐藏。 |
| ZCode 提示需要登录 | 写入的提供商密钥是明文保存的；若仍出现登录门，请在 ZCode 内完成一次登录，或把默认模型切换为写入的 `<提供商>/<模型>`。 |
| 公司代理 | 设置 `HTTPS_PROXY`，并用 Node 24+ 的 `NODE_USE_ENV_PROXY=1` 启动。 |

## 数据与安全

- 所有请求都从本机直接发往你填写的模型服务，不经过任何 ModelPort 服务。
- API Key 保存在 `~/.modelport/credentials.json`（POSIX 下权限 600），不会上传；内部配置和状态文件里不保存 Key。
- 服务只监听 `127.0.0.1`，并校验会话令牌与 Host / Origin，避免局域网访问和跨站请求。
- 预览中的 Key 会打码；备份文件可能包含旧配置里的 Key，请妥善保管 `~/.modelport`。
- 密钥写法按目标可选：明文写入、环境变量引用、不写。DSH 只接受环境变量引用，不会写明文 Key；ZCode 的密钥只能明文写入。

## 已知限制

- 暂不支持 Codex 与 Claude Code。
- 只支持上述三种通用协议，不直接支持 Google Gemini 原生协议；Gemini 可通过 OpenAI 兼容网关接入。
- 只写入对话模型；发现到的非对话模型不会写入智能体配置。
- 只写用户级配置，不自动写项目级配置（如 `.opencode/`、`.mimocode/`、`.pi/`）。
- 为安全起见，写入路径必须在当前用户主目录（或 `AMC_HOME`）内。
- 模型能力不按名称推断，缺少的字段留空，可手动补全。
- 写入 OpenCode / MiMo Code 的 JSONC 配置时，原文件中的注释会丢失；其余设置会保留。
- 备份与凭据都是本机明文文件（权限受控），不是加密保险库。

## 进阶

### 启动参数

启动脚本（`start.cmd` / `start.ps1` / `start.sh`）支持以下参数：

| 参数 | 作用 |
| --- | --- |
| `--port 3789` | 指定端口；被占用时自动向后寻找 |
| `--open` | 启动后打开浏览器（启动脚本默认行为） |
| `--no-open` | 启动后不打开浏览器 |
| `-h`, `--help` | 显示启动脚本的帮助 |

直接运行 `node src/cli.mjs` 时，可以使用 `--port` 和 `--open`。

### 环境变量

| 环境变量 | 作用 |
| --- | --- |
| `AMC_DATA_DIR` | 覆盖 ModelPort 数据目录（默认 `~/.modelport`） |
| `AMC_HOME` | 覆盖“用户主目录”，主要用于测试或特殊安装 |
| `XDG_CONFIG_HOME` | 覆盖 OpenCode / MiMo Code 的配置根 |
| `MIMOCODE_HOME` | 覆盖 MiMo Code profile 根（全局配置在其 `config/` 下） |
| `PI_CODING_AGENT_DIR` | 覆盖 Pi agent 目录 |
| `DSH_HOME` / `DSH_PROFILE` / `DSH_PROFILE_DIR` | DSH 配置根、profile 名或 profile 目录 |
| `ZCODE_PERSONAL_PROVIDER_CONFIG_FILE` | 覆盖 ZCode 个人配置（`provider_config.json`）的位置，与 ZCode 自身的同名变量一致 |

### 数据目录

默认保存在：

```
~/.modelport/
├── modelport.json        # 内部配置（提供商、模型、选择、导出选项）
├── modelport.schema.json # 配置的 JSON Schema
├── state.json            # 运行时缓存与备份索引（不含 Key）
├── credentials.json      # API Key（权限 600）
└── backups/              # 写入前备份
```

### 内部配置

界面右上角的「内部配置」可以查看和编辑 `~/.modelport/modelport.json`。它是 ModelPort 的唯一数据源，导出时再转换成各助手的配置格式；同目录的 `modelport.schema.json` 可供编辑器校验。

内部配置里不保存 API Key：密钥保存在本机凭据库中，或由 `apiKeyEnv` 指向的环境变量提供。手工编辑建议在程序停止时进行；如果程序正在运行，改完点「重新加载磁盘文件」。

### 备份与恢复

每次应用配置前默认会备份现有文件。点击右上角「备份」可以查看历史记录并一键恢复；恢复前会先把当前文件再备份一次。也可以在这里清空全部备份记录。

### 自行打包便携版

ModelPort 零 npm 依赖，便携包只需带上 Node 运行时：

```powershell
powershell -ExecutionPolicy Bypass -File build-portable.ps1
```

生成 `dist/ModelPort-portable-win-x64.zip`，目标电脑解压后双击 `start.cmd` 即可，不用安装 Node.js。固定 Node 版本用 `-NodeVersion 22.11.0`，使用本地离线包用 `-NodeZip C:\path\node.zip`。目前只打 `win-x64`。

### 开发与测试

项目零 npm 依赖。运行测试：

```bash
npm test
```

在受限沙箱里可以跳过子进程隔离（Node 22+）：

```bash
npm run test:fast
```

源码在 `src/`，各助手适配器在 `src/core/adapters/`。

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
