# ModelPort · 模型港

> 填一次地址和密钥，把模型接进你正在用的 AI 编程助手。

ModelPort 是一个**完全在本机运行的桌面软件**。给它一组 **Base URL + API Key**，它会自动发现该服务可用的模型，并为 **OpenCode、MiMo Code、Pi、Oh My Pi、ZCode、DeepSeek Harness、VS Code** 生成可直接读取的配置。

所有请求都直接从本机发往你填写的模型服务，不经过任何第三方服务器；密钥只保存在本机。桌面界面使用系统原生窗口（Python + Tkinter），不需要浏览器，也不需要安装任何 npm / pip 依赖。

## 它解决什么问题

各个 AI 编程助手使用不同的模型配置格式：

- OpenCode 用 `opencode.json(c)`；
- MiMo Code 用 `mimocode.json(c)`；
- Pi 用 `models.json`；
- Oh My Pi（OMP）用 `models.yml`；
- ZCode 用 `provider_config.json`；
- DeepSeek Harness 用 `cordis.patch.yml`；
- VS Code 用 `chatLanguageModels.json`（Custom Endpoint / BYOK 自定义端点）。

同一个模型服务往往要在几个工具里各填一遍，字段名、上下文写法、密钥格式都不一样；手写 JSON/YAML 还容易写坏。ModelPort 把这件事收敛成一次：

**填地址和 Key → 自动发现模型 → 勾选模型 → 选择助手 → 预览差异 → 写入（自动备份）**

写入前能看到每个文件的具体改动，预览中的密钥会自动打码；写坏了可以从备份一键恢复。它只处理「提供商 / 模型」这部分配置，**不会改动各助手的默认模型、思考等级、子代理等框架设置**。

## 功能一览

- **原生桌面工作台**：左侧提供商列表 + 右侧「模型选择 / 导出目标 / 预览与应用」三个步骤页签，底部状态栏；界面随系统 DPI 缩放，低分辨率屏幕也能正常使用。
- **自动发现模型**：支持 OpenAI Chat Completions、OpenAI Responses、Anthropic Messages 三种常见协议。
- **能力以提供商声明为准**：上下文、最大输出、图片输入、推理、工具调用只采用服务实际返回的数据；没声明的留空，不按模型名字猜测。
- **可以手动修正**：选中模型后点击「编辑能力…」或双击模型行，可修改上下文、最大输出和各项能力，也可以向提供商发一次最小请求实测对话或图片输入。
- **一次写入多个助手**：可以同时勾选多个目标；协议不兼容的目标会提前标出，不会被写入。
- **写前预览 + 自动备份 + 一键恢复**：支持差异 / 完整内容视图，可复制打码后的预览、临时显示真实密钥或导出完整配置。
- **提供商随时可改**：名称、地址、协议、密钥、请求头都能编辑；改协议或地址后需要重新发现模型。
- **纯本地**：界面和本地服务都在本机运行，不联网查询模型目录，密钥不上传。

## 支持的助手

> 表中的 `~` 表示当前用户主目录；Windows 下通常是 `C:\Users\<用户名>`。

| 助手 | 写入的配置文件 | 写入方式 | 密钥写法 |
| --- | --- | --- | --- |
| **OpenCode**（V2） | `~/.config/opencode/opencode.json(c)` | 用本次选中的提供商和模型替换 `providers`，其他设置保留 | 明文 / 环境变量 / 不写 |
| **MiMo Code** | `~/.config/mimocode/mimocode.json(c)`（或 `config.json`） | 用本次选中的提供商和模型替换 `provider`，其他设置保留 | 明文 / 环境变量 / 不写 |
| **Pi**（1.7+） | `~/.pi/agent/models.json` | 用本次选中的提供商和模型替换 `providers`，不改 `settings.json` | 明文 / 环境变量 / 不写 |
| **Oh My Pi**（OMP） | `~/.omp/agent/models.yml`（或已有的 `models.yaml`） | 用本次选中的提供商和模型替换 `providers`（键为连接显示名称，保留大小写），保留其他顶层设置与未知字段，不改 `config.yml` | 明文 / 环境变量 / 不写 |
| **ZCode** | `~/.zcode/v2/provider_config.json` | 用本次选中的提供商和模型替换自定义 `providerRules` 与模型规则；官方 builtin/account、bigmodel 条目保留 | 明文 / 不写 |
| **DeepSeek Harness** | `~/.dsh/profiles/<profile>/cordis.patch.yml` | 只改 `llm-pi-ai` 条目的 `providers`，未选中的模型会被移除 | 环境变量 / 不写 |
| **VS Code** | Windows `%APPDATA%\Code\User\chatLanguageModels.json`；macOS `~/Library/Application Support/Code/User/chatLanguageModels.json`；Linux `~/.config/Code/User/chatLanguageModels.json` | 用本次选中的提供商和模型替换 `vendor` 为 `customendpoint` 的分组，其他内置/扩展提供商分组原样保留 | 明文（写入模型级 `requestHeaders` 鉴权头）/ 不写 |

> **重要：写入会替换提供商/模型列表。** OpenCode、MiMo Code、Pi、Oh My Pi、ZCode、DSH 和 VS Code 都会以本次选择为准，替换对应配置文件中的提供商和模型列表，未选中的提供商会从文件里移除。ZCode 的官方 builtin/account、bigmodel 等条目会原样保留；VS Code 只替换 `vendor` 为 `customendpoint` 的自定义端点分组，azure、openai、anthropic 等其他分组会原样保留。
>
> 如果原文件里还有需要保留的提供商，请先在 ModelPort 中把这些提供商也添加进来，并在第 1 步把它们的模型一起勾选；同时保持「写入前备份现有文件」开启。

## 支持的协议

| 协议 | 适合的服务 | Base URL 提示 |
| --- | --- | --- |
| **OpenAI Chat Completions** | 大多数 OpenAI 兼容服务、网关 | 通常以 `/v1` 结尾，例如 `https://api.example.com/v1` |
| **OpenAI Responses** | 明确提供 Responses API 的网关 | 通常以 `/v1` 结尾；并非所有兼容服务都实现 |
| **Anthropic Messages** | Claude / Anthropic 兼容服务 | 填主机根路径或 `/anthropic` 前缀，不要以 `/v1` 结尾 |

协议不确定时，先选 **OpenAI Chat Completions**。Gemini 等其他模型可以通过提供 OpenAI 兼容接口的网关接入。

## 开始使用

### 方式一：便携版（Windows / Linux）

- **Windows**：获取 `ModelPort-portable-win-x64.zip`，解压到任意目录，双击 `ModelPort.exe`。
- **Linux**：获取 `ModelPort-portable-linux-x64.tar.gz`，解压到任意目录，运行 `./ModelPort`。

便携版已自带 Python/Tkinter 桌面运行时和 Node.js 后端运行时，目标电脑不需要安装 Python 或 Node.js。

### 方式二：从源码运行

需要本机已有 **Node.js 20+** 和 **Python 3.10+（带 Tkinter，系统安装的 Python 默认自带）**：

```bash
python src/frontend/modelport.py
```

也可以使用启动脚本：

| 脚本 | 平台 | 用法 |
| --- | --- | --- |
| `start.cmd` | Windows | 双击，或在命令行运行 `start.cmd` |
| `start.ps1` | Windows | `powershell -ExecutionPolicy Bypass -File start.ps1` |
| `start.sh` | macOS / Linux | `./start.sh` 或 `sh start.sh` |

启动后会打开原生桌面窗口。桌面界面会自动在后台启动本地 Node 后端，两者只通过本机进程管道通信，不监听端口、不发网络请求；关闭窗口时后端也会自动退出。

## 使用步骤

### 1. 添加提供商

点击左侧「＋ 添加提供商」或菜单「文件 → 添加提供商…」，在对话框中填写名称、协议、Base URL、API Key。

- Base URL 一般以 `/v1` 结尾，例如 `https://api.example.com/v1`；Anthropic 协议填主机根路径或 `/anthropic` 前缀；
- API Key 留空表示使用无鉴权端点；保存后界面只显示是否已配置密钥，不展示密钥内容；
- 点击「测试并获取模型」会保存并立即发现模型；点击「仅保存」则只保存，稍后可在页面上点「重新发现」；
- 勾选「高级设置」可填写密钥环境变量名、自定义请求头和模型发现路径；
- 左侧提供商列表支持单击切换、双击编辑、右键菜单（编辑 / 重新发现模型 / 删除），也可在「1 模型选择」页顶部点击「重新发现」「编辑」「删除」。

### 2. 选择模型

在「1 模型选择」页签使用搜索、筛选（全部 / 多模态 / 推理 / 工具 / 未声明）和排序（按名称 / 按 ID / 按上下文 / 已选优先）找到需要的模型。

- 点击模型行第一列的选择框，或选中行后按空格键，即可勾选 / 取消；
- 「全选」「取消全选」可一次选中或清空当前提供商下的所有对话模型；
- 选中某一行后点击下方「编辑能力…」，或直接双击模型行，会打开模型能力对话框：
  - 可修改显示名称、上下文 tokens、最大输出和图片输入 / 推理 / 工具调用能力；
  - 「恢复自动」还原为提供商声明的值；
  - 「测试对话」「测试视觉」会向提供商发一次最小请求（可能产生少量费用）。

完成后点击右下角「下一步：导出目标 →」。

### 3. 配置导出目标与限制

在「2 导出目标」页签：

- **导出限制**：设置上下文上限、输出上限（0 或留空表示不限制），以及推理能力、图片输入、工具调用的「跟随 / 开启 / 关闭」三态。默认推理和工具调用为「开启」，图片输入为「跟随」。这里的调整只影响导出结果，不会改动模型的原始数据。
- **写入目标**：勾选要写入的助手；状态列会显示「将写入」「不兼容」等。不兼容的目标不会被写入。
- **密钥写法**：每个目标单独选择明文写入、环境变量引用或不写密钥。ZCode 只支持明文 / 不写，DSH 只支持环境变量 / 不写。
- **自定义路径**：配置文件不在默认位置时，在对应目标的「自定义路径」中填写；留空使用默认路径。

上下文窗口按模型当前生效的值写出（默认采用提供商原值，手动修改后以修改值为准），各目标都把它当作输入 + 输出的总窗口。上下文和最大输出都可以被统一封顶：模型自身值更低时保留原值，未声明时按上限写入，0 表示不限制。模型表格和详情中带 `↓` 的数值表示已被上限截断。

点击页底「生成配置预览」。

### 4. 预览并应用

在「3 预览与应用」页签：

- 左侧是即将写入的文件列表（状态 / 目标 / 文件名），右侧可在「差异」和「完整内容」之间切换；
- 右上角「复制」复制打码后的预览，「显示密钥」临时查看含真实密钥的完整内容，「导出」把完整配置保存到任意路径；
- 「提示与说明」会列出该文件的警告和补充说明（例如明文密钥提醒、注释丢失提醒）；
- 保持「写入前备份现有文件」勾选，点击「应用配置」（按钮会显示将写入的文件数）。

应用后重启对应助手，或在助手内重新加载配置（见下方各助手说明）。**ModelPort 不会替你设置默认模型**，写入完成后请在各个助手里选择要使用的模型。

## 各助手使用说明

- **OpenCode**：写入 V2 的 `providers` 格式。仍在使用 V1 `provider` 结构的配置，请先按官方指南迁移到 V2。使用环境变量写法时，启动 OpenCode 前需设置对应变量。
- **MiMo Code**：写入 `provider` 格式（沿用 OpenCode V1 结构），只更新提供商和模型。重新打开 MiMo Code 后生效，在里面执行 `/models` 选择模型。
- **Pi**：只写 `models.json`，不改 `settings.json`。如果 Pi 的 `auth.json` 里保存了同一提供商的凭据，它会优先于 `models.json` 中的 `apiKey`；请更新或移除该凭据，或改用环境变量写法。写完后在 Pi 中执行 `/reload` 或重启。
- **Oh My Pi**：写入默认 profile 的 `models.yml`（若已有 `models.yaml` 则写回该文件），不改 `config.yml`。`providers` 的键使用连接显示名称并保留大小写；重名时自动加后缀并提示。环境变量写法写入**裸变量名**：OMP 先把它当环境变量名，变量未设置或为空时会把变量名本身当字面密钥，所以必须在启动 OMP 前设置该变量并保持非空。「不写密钥」会写入 `auth: none` 并保留已有 `oauth` 登录设置。Anthropic Messages 提供商写密钥时会显式写入 `auth: apiKey`。写回 YAML 会丢失原文件注释（预览会提示）。命名 profile 位于 `~/.omp/profiles/<name>/agent/`，可用 `OMP_PROFILE`（兼容 `PI_PROFILE`）选择；写完后需要重启 OMP。
- **ZCode**：密钥只能明文写入。仅支持 `schemaVersion` 为 1 的个人配置，版本不符时会拒绝写入。写入实际上下文后，ZCode 的容量判断和自动压缩时机才准确。应用后约一秒自动生效，不需要重启；会移除未选中的自定义提供商和模型规则。
- **DeepSeek Harness**：只接受环境变量引用（`apiKeyEnv`），不会写入明文 Key；请在 DSH 设置 / 凭据或环境变量中提供对应变量。默认优先写 `desktop` profile，不存在时选择第一个已有 `cordis.patch.yml` 的 profile。配置会在下一次请求时读取。
- **VS Code**：写入用户配置目录的 `chatLanguageModels.json`（`vendor` 为 `customendpoint` 的自定义端点分组），只替换自定义端点分组。VS Code 的 `apiKey` 字段只接受其密钥库引用，不会读取环境变量，因此：
  - 「明文写入」会把密钥写到每个模型的 `requestHeaders` 鉴权头（Chat Completions / Responses 用 `Authorization: Bearer …`，Anthropic Messages 用 `x-api-key`）。该文件可能被 Settings Sync 同步，请谨慎使用；如果之后在 VS Code 里用 Update API Key 设置了密钥，请改选「不写密钥」重新应用或手动移除鉴权头；
  - 「不写密钥」则省略鉴权头和 `apiKey`。
  - 模型必须支持工具调用才会出现在 Agent 模型选择器中；提供商未声明的工具调用 / 图片输入能力会按 `false` 写入，可在 ModelPort 中编辑能力或使用导出限制里的能力开关；
  - 未声明的上下文 / 输出会用保守默认值补齐并提醒；
  - 写完后如模型未出现，重新加载 VS Code 窗口；使用 Copilot harness 时还需启用实验性设置 `chat.agentHost.byokModels.enabled`，或使用 Local harness。

## 菜单

顶部菜单提供「文件」「编辑」「视图」「操作」「帮助」：

- **文件**：添加提供商、内部配置、配置备份、退出；
- **编辑**：编辑当前提供商、重新发现当前提供商、删除当前提供商；
- **视图**：在「模型选择」「导出目标」「预览与应用」之间切换；
- **操作**：打开导出目标与限制、生成配置预览、应用配置；
- **帮助**：关于 ModelPort。

## 常见问题

| 现象 | 处理 |
| --- | --- |
| 启动时提示找不到 Python | 源码运行需安装 Python 3.10+（带 Tkinter）；便携版已内嵌运行时，请确认解压完整。 |
| 启动时提示找不到 Node.js | 源码运行需安装 Node.js 20+；便携版请确认 `runtime\node.exe`（Windows）或 `runtime/node`（Linux）与 `ModelPort` 可执行文件位于同一目录。 |
| `HTTP 401/403` | API Key 错误或没有该模型的权限；确认 Key 没有多余空格。 |
| `HTTP 404` | Base URL 多半多了或少了 `/v1`；改地址后重新发现。 |
| 发现到 0 个模型 | 服务可能没有实现 `GET /models`；在高级设置里填「模型发现路径」，或换用支持模型列表的网关。也可以先「仅保存」，再通过「文件 → 内部配置」手动补充模型。 |
| 提供商填错了 | 在左侧列表选中后点页面顶部「编辑」，或双击 / 右键编辑；改协议或地址后需要重新发现模型。 |
| 上下文明显不对 | 选中模型后点击「编辑能力…」手动修改。 |
| 写入后不生效 | 重启智能体；Pi 可执行 `/reload`；OMP 需要重启；ZCode 约一秒自动生效；DSH 下一次请求会自动读取；VS Code 请重新加载窗口。 |
| Pi 的 Key 不生效 | 检查 Pi 的 `auth.json` 中是否保存了同一提供商的凭据（会优先于 `models.json`）；更新或移除该凭据，或改用环境变量写法。 |
| OMP 提示缺少密钥或 Key 不生效 | 环境变量写法写入的是裸变量名；请确保启动 OMP 前该环境变量已设置且非空，否则 OMP 会把变量名当字面密钥。也可改用明文写法或通过 OMP 自身登录。 |
| OMP 写到了错误的 profile | 在「导出目标」页对应目标的自定义路径中填写，或设置 `PI_CONFIG_DIR` / `PI_CODING_AGENT_DIR` / `OMP_PROFILE`（兼容 `PI_PROFILE`）。 |
| OMP 的 YAML 注释不见了 | 写回 `models.yml` 会重新序列化 YAML，注释会丢失（预览会提示）；其他顶层设置与未知字段会保留。包含锚点、别名或标签的 YAML 会被拒绝写入。 |
| DSH 写到了错误的 profile | 在「导出目标」页对应目标的自定义路径中填写，或设置 `DSH_PROFILE` / `DSH_PROFILE_DIR`。 |
| DSH 提示缺少凭据 | DSH 只接受环境变量引用；请在 DSH 设置 / 凭据或环境变量中提供对应变量。 |
| ZCode 里看不到写入的模型 | ZCode 约一秒检查一次 `provider_config.json`，文件内容有误会暂时忽略整份个人配置；可在 ZCode 的模型设置里确认提供商是否存在、是否被停用或隐藏。 |
| ZCode 提示需要登录 | 写入的提供商密钥是明文保存的；若仍出现登录门，请在 ZCode 内完成一次登录，或把默认模型切换为写入的 `<提供商>/<模型>`。 |
| VS Code 里看不到写入的模型 | 模型必须支持工具调用才会出现在 Agent 模型选择器中；可在 ModelPort 编辑能力或把「工具调用」设为开启。然后重新加载 VS Code 窗口；Copilot harness 下还需启用实验性设置 `chat.agentHost.byokModels.enabled`。使用 Insiders、便携版、自定义 profile 或远程环境时，请在目标的「自定义路径」里填写实际配置文件位置。 |
| VS Code 模型 401，或在 Update API Key 后仍用旧密钥 | 明文模式把密钥写在模型级 `requestHeaders`，会覆盖 VS Code 密钥库里的 `apiKey`；请改选「不写密钥」重新应用，再在 VS Code 里用 Update API Key 设置密钥。 |
| 恢复写坏的配置 | 菜单「文件 → 配置备份…」，选择历史备份后点「恢复所选」。恢复前会先把当前文件再备份一次。 |
| 公司代理 | 设置 `HTTPS_PROXY`，并使用 Node 24+ 以 `NODE_USE_ENV_PROXY=1` 启动（从源码运行时由你的启动环境提供）。 |

## 数据与隐私

- 所有模型请求都从本机直接发往你填写的模型服务，不经过任何 ModelPort 第三方服务，也不联网查询模型目录。
- API Key 保存在 `~/.modelport/credentials.json`（POSIX 系统下权限为 600），不会上传；内部配置和状态文件里不保存 Key。
- 桌面界面只通过本机子进程管道与 Node 后端通信，不启动 HTTP 服务、不监听端口。
- 预览中的密钥会自动打码；「显示密钥」「导出完整配置」和备份文件可能包含真实密钥，请妥善保管 `~/.modelport`，不要粘贴到公开位置或提交到仓库。
- 密钥写法按目标可选：明文写入、环境变量引用、不写。ZCode 只能明文写入；DSH 只写环境变量引用；VS Code 的明文写法写入模型级请求头。
- 所有写入路径都限制在当前用户主目录内。

## 已知限制

- 暂不支持 Codex 与 Claude Code。
- 只支持上述三种通用协议，不直接支持 Google Gemini 原生协议；Gemini 可通过 OpenAI 兼容网关接入。
- 只写入对话模型；发现到的非对话模型不会写入智能体配置。
- 只写用户级配置，不自动写项目级配置（如 `.opencode/`、`.mimocode/`、`.pi/`、`.omp/`）。
- 模型能力不按名称推断，缺少的字段留空，可手动补全；VS Code 的必填字段会用保守默认值补齐并给出提醒。
- 写入 OpenCode / MiMo Code 的 JSONC 配置会丢失原文件注释，其余设置会保留。
- 写入 Oh My Pi 的 YAML 会丢失原文件注释；包含锚点、别名或标签的 YAML 会被拒绝写入；暂不支持 OMP 在 Linux/macOS 上的 XDG 目录重定向。
- 写入 ZCode 的 `provider_config.json` 后，未知字段不会被保留。
- VS Code 默认只指向稳定版默认用户配置目录；Insiders、便携版、自定义 profile 或远程环境需填写自定义路径。
- 备份与凭据都是本机明文文件（权限受控），不是加密保险库。

## 开发者文档与许可

架构、内部配置格式、适配器实现、构建打包、环境变量与测试说明见 [docs/DESIGN.md](docs/DESIGN.md)。

本项目使用 GPL-3.0-or-later 许可，详见 [LICENSE](LICENSE)。

---

**ModelPort** 不隶属于 OpenAI、Anthropic、OpenCode、MiMo、Pi、Oh My Pi、Z.ai/ZCode、DeepSeek 或 Microsoft/VS Code 项目。所有产品名和商标归其各自所有者。