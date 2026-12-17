# ModelPort · 模型港

> 填一次地址和密钥，把模型接进你正在用的 AI 编程助手。

ModelPort 是一个**完全在本机运行的桌面软件**。给它一组 **Base URL + API Key**，它会自动发现该服务可用的模型，并为 **OpenCode、MiMo Code、Pi、Oh My Pi、ZCode、DeepSeek Harness** 生成可直接读取的配置。它不需要安装任何 npm 依赖，也不会上传你的密钥。

桌面界面使用本机原生窗口（Python + Tkinter），不再通过浏览器打开。界面只与本机启动的 Node.js 后端通信，所有模型请求都直接从本机发往你填写的模型服务。

适合同时使用多个 AI 编程助手、又不想反复手写提供商配置的开发者。

## 它解决什么问题

AI 编程助手各自使用不同的模型配置格式：

- OpenCode 用 `opencode.json(c)`；
- MiMo Code 用 `mimocode.json(c)`；
- Pi 用 `models.json`；
- Oh My Pi（OMP）用 `models.yml`；
- ZCode 用 `provider_config.json`；
- DeepSeek Harness 用 `cordis.patch.yml`。

同一个模型服务，往往要在几个工具里各填一遍。字段名、上下文窗口写法、密钥格式都不一样；换一个服务，又得全部重来；手写 JSON/YAML 还容易写坏，出了问题也不容易看出改了什么。

ModelPort 把这件事收敛成一次：

**填地址和 Key → 自动发现模型 → 勾选模型 → 选择助手 → 预览差异 → 写入（自动备份）**

写入前能看到每个文件的具体改动，预览中的密钥会自动打码；写坏了可以从备份一键恢复。它只处理“提供商 / 模型”这部分配置，不会改动各助手的默认模型、思考等级、子代理等框架设置。

## 功能一览

- **原生三栏桌面工作台**：左侧提供商列表、中间模型工作区、右侧导出目标清单；`Ctrl+K` 命令面板与状态栏。
- **按 DPI 原生渲染**：声明 Windows DPI 感知并缩放界面，启动先显示窗口并后台连接本地服务；默认窗口按屏幕工作区适配，低分辨率屏幕也能正常使用。
- **局部增量刷新**：切换模型只更新对应行和目标汇总，搜索防抖，预览代码区按需刷新；模型表格与预览文件列表均带横向滚动条。
- **自动发现模型**：支持 OpenAI Chat Completions、OpenAI Responses、Anthropic Messages 三种常见协议。
- **能力来自提供商声明**：上下文、输出上限、图片输入、推理、工具调用等字段只采用服务实际返回的数据；没声明的留空，不按模型名字猜。
- **可以手动修正**：选中模型后点击「编辑能力…」或双击模型行，在对话框中修改上下文、最大输出和各项能力，也可以向提供商发一次最小请求实测。
- **一次写入多个助手**：可以同时勾选 OpenCode / MiMo Code / Pi / Oh My Pi / ZCode / DeepSeek Harness；协议不兼容的目标会提前标出。
- **写前预览 + 自动备份 + 一键恢复**：支持差异/完整视图、原生导出文件，预览中的密钥自动打码。
- **从现有配置导入**：读取本机已有的 OpenCode / MiMo Code / Pi / Oh My Pi / ZCode 配置，不用重新填 Key。
- **提供商随时可改**：名称、地址、协议、密钥、请求头都能编辑；改协议或地址后需要重新发现模型。
- **纯本地**：界面和本地服务都在本机运行，不联网查模型目录，密钥不上传。

## 运行环境

从源码运行时需要：

- **Node.js 20+**：用于本地模型发现与配置导出后端。
- **Python 3.10+（带 Tkinter）**：用于显示原生桌面窗口。系统安装 Python 时默认自带 Tkinter。
- 不使用任何 npm / pip 第三方包。

使用打包好的便携版时，目标电脑**不需要安装 Python 和 Node.js**：桌面可执行文件已内嵌 Python + Tkinter 运行时，`runtime/` 已自带 Node.js 运行时（Windows 为 `runtime\node.exe`，Linux 为 `runtime/node`）。

## 支持哪些助手

> 表中的 `~` 表示当前用户主目录；Windows 下通常是 `C:\Users\<用户名>`。

| 助手 | 写入的配置文件 | 写入方式 | 密钥写法 |
| --- | --- | --- | --- |
| **OpenCode**（V2） | `~/.config/opencode/opencode.json(c)` | 用本次选中的提供商和模型替换 `providers`，其他设置保留 | 明文 / 环境变量 / 不写 |
| **MiMo Code** | `~/.config/mimocode/mimocode.json(c)`（或 `config.json`） | 用本次选中的提供商和模型替换 `provider`，其他设置保留 | 明文 / 环境变量 / 不写 |
| **Pi**（1.7+） | `~/.pi/agent/models.json` | 用本次选中的提供商和模型替换 `providers`，不改 `settings.json` | 明文 / 环境变量 / 不写 |
| **Oh My Pi**（OMP） | `~/.omp/agent/models.yml`（或 `models.yaml`） | 用本次选中的提供商和模型替换 `providers`（键为连接显示名称，保留大小写），保留其他顶层设置与未知字段，不改 `config.yml` | 明文 / 环境变量 / 不写 |
| **ZCode** | `~/.zcode/v2/provider_config.json` | 用本次选中的提供商和模型替换自定义 `providerRules` 与模型规则；官方 builtin/account、bigmodel 条目保留 | 明文 / 不写 |
| **DeepSeek Harness** | `~/.dsh/profiles/<profile>/cordis.patch.yml` | 只改 `llm-pi-ai` 条目的 `providers`，未选中的模型会被移除 | 环境变量 / 不写 |

> **重要：写入会替换提供商/模型列表。** OpenCode、MiMo Code、Pi、Oh My Pi、ZCode 和 DSH 都会以本次选择为准，替换对应配置文件中的提供商和模型列表；未选中的提供商会从这些文件里移除。ZCode 的官方 builtin/account、bigmodel 等条目属于框架设置，会原样保留。如果原文件里还有要保留的提供商，请先把它们导入 ModelPort（DSH 暂不支持导入），并在第二步一起勾选；同时保持「写入前备份现有文件」开启。

### 支持的协议

| 协议 | 适合的服务 | Base URL 提示 |
| --- | --- | --- |
| **OpenAI Chat Completions** | 大多数 OpenAI 兼容服务、网关 | 通常以 `/v1` 结尾，例如 `https://api.example.com/v1` |
| **OpenAI Responses** | 明确提供 Responses API 的网关 | 通常以 `/v1` 结尾；并非所有兼容服务都实现 |
| **Anthropic Messages** | Claude / Anthropic 兼容服务 | 填主机根路径或 `/anthropic` 前缀 |

协议不确定时，先选 **OpenAI Chat Completions**。Gemini 等其他模型可以通过提供 OpenAI 兼容接口的网关接入。

### 各助手的补充说明

- **OpenCode**：写入 V2 的 `providers` 格式；仍在使用 V1 `provider` 结构的配置，请先按官方指南迁移到 V2。导入功能可以读取旧配置，但写入使用 V2 结构。
- **Oh My Pi**：写入默认 profile 的 `~/.omp/agent/models.yml`（或已有的 `models.yaml`），命名 profile 位于 `~/.omp/profiles/<name>/agent/`；`PI_CONFIG_DIR` 改配置根目录名，`PI_CODING_AGENT_DIR` 覆盖默认 profile 的 agent 目录，`OMP_PROFILE`（兼容 `PI_PROFILE`）选择命名 profile，暂不跟随 Linux/macOS 的 XDG 重定向。`providers` 的键使用连接的显示名称并保留大小写（OMP 用该键作为提供商名称；重名时自动加后缀并提示），导入时也会保留原配置中的大小写名称。密钥写法中「环境变量引用」写入裸变量名：OMP 会先把 `apiKey` 当环境变量名，未设置或为空时才把变量名本身当字面密钥，所以必须在启动 OMP 前设置该变量；「不写密钥」会写入 `auth: none` 并保留已有 `oauth` 登录设置；写入密钥的 Anthropic Messages 提供商会显式写入 `auth: apiKey`，避免 OMP 对自定义 Anthropic 模型默认按 OAuth 风格发包。写回 YAML 会丢失原文件注释（预览会提示），锚点、别名和标签会被拒绝写入。
- **ZCode**：密钥只能明文写入；配置的 `schemaVersion` 不是 1 时会拒绝写入，以免写坏整份配置。写入实际上下文后，ZCode 的容量判断和自动压缩时机才准确。应用后约一秒自动生效，不需要重启；会移除未选中的自定义提供商和模型规则，官方 builtin/account、bigmodel 等条目原样保留。
- **DeepSeek Harness**：只接受环境变量引用（`apiKeyEnv`），不会写入明文 Key；请在 DSH 设置/凭据或环境变量中提供对应变量。默认优先使用 `desktop` profile；不存在时会选择第一个已有 `cordis.patch.yml` 的 profile。配置会在下一次请求时读取。

## 快速开始

### 方式一：免安装便携版（Windows / Linux）

**Windows**：获取 `ModelPort-portable-win-x64.zip`（发布包或自行打包，见文末），解压到任意目录，双击 `ModelPort.exe`。

**Linux**：获取 `ModelPort-portable-linux-x64.tar.gz`，解压到任意目录，运行 `./ModelPort`。

便携版同时自带 Python/Tkinter 桌面运行时和 Node.js 后端运行时，目标电脑不需要安装 Python 或 Node.js。

### 方式二：从源码运行

需要本机已有 Node.js 20+ 和 Python 3.10+：

```bash
python src/frontend/modelport.py
```

也可以使用启动脚本（行为一致，按平台选一个）：

| 脚本 | 平台 | 用法 |
| --- | --- | --- |
| `start.cmd` | Windows | 双击即可 |
| `start.ps1` | Windows | `powershell -ExecutionPolicy Bypass -File start.ps1` |
| `start.sh` | macOS / Linux | `./start.sh` 或 `sh start.sh` |

启动脚本会直接打开原生桌面窗口，不再打开浏览器；脚本启动窗口后立即退出，不占用终端。桌面界面会自动在后台启动本地 Node 后端，前后端通过本机子进程的标准输入/输出（stdio）收发 JSON 消息，不监听端口、不发网络请求、不需要会话令牌。关闭窗口时后端进程也会自动退出。

## 第一次使用：桌面工作台流程

### 1. 添加提供商

点击左侧「添加提供商」或菜单「文件 → 添加提供商…」，在弹出对话框中填写名称、协议、Base URL、API Key，然后点击「测试并获取模型」。

- 协议不确定时先选「OpenAI Chat Completions」；
- Base URL 一般以 `/v1` 结尾，例如 `https://api.example.com/v1`；
- API Key 留空表示使用无鉴权端点；保存后界面只显示是否已配置密钥，不展示密钥内容；
- 勾选「高级设置」可以填写密钥环境变量名、自定义请求头和模型发现路径；
- 左侧提供商列表支持单击切换、双击编辑、右键菜单，也可在中间顶部点击「编辑」「重新发现」「删除」。

### 2. 挑选模型

在中间的模型工作区使用搜索、筛选和排序找到需要的模型。点击每行第一列的方框即可勾选；选中某一行后点击下方「编辑能力…」或直接双击模型行，会打开模型能力对话框：

- 可修改显示名称、上下文、最大输出和各项能力；
- 「恢复自动」还原为提供商声明的值；
- 「测试对话」「测试视觉」会发一次最小请求（可能产生少量费用）；
- 表格列超出可视宽度时可使用底部横向滚动条查看。

### 3. 配置导出目标

右侧「导出目标」面板始终可见，点击目标行即可启用/停用。协议不兼容的目标会显示「不兼容」，不会被写入。

点击「导出限制与目标选项…」可以设置：

- **密钥写法**：明文写入、环境变量引用或不写密钥；ZCode 只支持明文/不写，DSH 只支持环境变量/不写；OMP 的环境变量写法写入裸变量名，需在启动 OMP 前设置且保持非空；
- **自定义配置路径**：配置文件不在默认位置时使用；
- **导出限制**：最大上下文上限与最大输出上限（0 表示不限制），以及推理、图片输入和工具调用的「跟随 / 开启 / 关闭」三态。这里的调整只影响导出结果，不改动模型原始元数据或逐模型设置。

上下文窗口按模型当前生效的值写入（默认采用提供商原值，手动修改后以修改值为准）；各目标都把它当作输入+输出的总窗口。上下文与最大输出都可以被统一封顶：模型自身值更低时保留原值，未声明时按上限写入，0 表示不限制。

### 4. 预览并写入

点击右侧「生成配置预览」后进入「预览与应用」工作区，检查差异，保持「写入前备份现有文件」勾选，点击「应用配置」。

- 左侧是即将写入的文件列表，右侧可以在「差异 / 完整」之间切换；
- 可以复制打码后的预览、临时显示真实密钥，或把完整配置导出到任意路径；
- 「返回模型工作区」可随时回到前面的配置界面，已选模型和目标不会丢失；
- 写入后重启对应助手；Pi 可以执行 `/reload`，OMP 需要重启，ZCode 约一秒内自动生效，DSH 下一次请求会自动读取新配置。

> ModelPort 不会替你设置默认模型。写入完成后，请在各个助手内选择要用的模型。

## 菜单与快捷键

顶部菜单提供「文件」「编辑」「视图」「操作」「帮助」，常用操作都有快捷键：

| 快捷键 | 作用 |
| --- | --- |
| `Ctrl + K` | 打开命令面板（搜索并执行命令、切换提供商） |
| `Ctrl + 1` | 返回模型工作区 |
| `Ctrl + 2` | 打开「预览与应用」工作区 |
| `Ctrl + N` | 添加提供商 |
| `Ctrl + I` | 导入现有配置 |
| `F5` | 刷新状态并重新发现当前提供商 |
| `Ctrl + Enter` | 在预览工作区应用配置 |
| `Esc` | 关闭当前对话框 |

## 从现有配置导入

点击菜单「文件 → 导入现有配置」（`Ctrl+I`），ModelPort 会扫描本机已有的 OpenCode / MiMo Code / Pi / Oh My Pi / ZCode 配置，并列出可导入的提供商。

- 相同协议和 Base URL 的提供商会自动跳过；
- 导入后建议点一次「重新发现模型」，刷新模型元数据；
- Oh My Pi 的 `!command` 密钥命令不会被导入或执行，需要导入后手动填写 Key；导入扫描只读取 `models.yml` / `models.yaml`，不读取待迁移的旧 `models.json`；
- DSH 配置暂不支持导入；请手动添加提供商，并在目标卡片里指定它的 `cordis.patch.yml`。

## 常见问题

| 现象 | 处理 |
| --- | --- |
| 启动时提示找不到 Python | 源码运行需安装 Python 3.10+（带 Tkinter）；打包后的便携版已内嵌 Python/Tkinter，不需要另装。 |
| 启动时提示找不到 Node.js | 源码运行需安装 Node.js 20+；便携版请确认 `runtime\node.exe`（Windows）或 `runtime/node`（Linux）与 `ModelPort` 可执行文件位于同一目录。 |
| `HTTP 401/403` | API Key 错误或没有该模型的权限；确认 Key 没有多余空格。 |
| `HTTP 404` | Base URL 多半多了或少了 `/v1`；改地址后重新发现。 |
| 发现到 0 个模型 | 服务可能没有实现 `GET /models`；在高级设置里填「模型发现路径」，或换用支持模型列表的网关。实在没有列表接口时，可先「仅保存」，再到「内部配置」手动补充模型。 |
| 提供商填错了 | 在左侧列表选中后点中间顶部「编辑」，或直接双击/右键编辑；改协议或地址后需要重新发现模型。 |
| DSH 写到了错误的 profile | 在目标卡片里填写自定义配置路径，或设置 `DSH_PROFILE` / `DSH_PROFILE_DIR`。 |
| OMP 写到了错误的 profile | 在目标卡片里填写自定义配置路径，或设置 `PI_CONFIG_DIR` / `PI_CODING_AGENT_DIR` / `OMP_PROFILE`（兼容 `PI_PROFILE`）。 |
| OMP 提示缺少密钥或 Key 不生效 | OMP 会先把 `apiKey` 当环境变量名：环境变量写法必须保证启动 OMP 前该变量已设置且非空，否则 OMP 会把变量名本身当字面密钥；可改用明文写法，或通过 OMP 自身登录。 |
| OMP 的 YAML 注释不见了 | 写回 `models.yml` 会重新序列化 YAML，注释会丢失（预览会提示）；其他顶层设置与未知字段会保留。 |
| DSH 提示缺少凭据 | DSH 只接受环境变量引用；在 DSH 设置/凭据或环境变量中提供对应变量。 |
| 上下文明显不对 | 选中模型后点击「编辑能力…」手动修改；ModelPort 不会用第三方目录覆盖提供商返回的值。 |
| 写入后不生效 | 重启智能体；Pi 可执行 `/reload`，OMP 需要重启，ZCode 约一秒内自动生效，DSH 下一次请求会读取新配置。 |
| Pi 的 Key 不生效 | 如果 Pi 的 `auth.json` 里保存了同一提供商的凭据，它会优先于 `models.json` 中的 `apiKey`；请更新或移除该凭据，或改用环境变量写法。 |
| ZCode 里看不到写入的模型 | ZCode 约一秒检查一次 `provider_config.json`，文件内容有误会暂时忽略整份个人配置；可在 ZCode 的模型设置里确认提供商是否存在、是否被停用或隐藏。 |
| ZCode 提示需要登录 | 写入的提供商密钥是明文保存的；若仍出现登录门，请在 ZCode 内完成一次登录，或把默认模型切换为写入的 `<提供商>/<模型>`。 |
| 公司代理 | 设置 `HTTPS_PROXY`，并用 Node 24+ 的 `NODE_USE_ENV_PROXY=1` 启动。 |

## 数据与安全

- 所有请求都从本机直接发往你填写的模型服务，不经过任何第三方 ModelPort 服务。
- API Key 保存在 `~/.modelport/credentials.json`（POSIX 下权限 600），不会上传；内部配置和状态文件里不保存 Key。
- 桌面界面只通过本机子进程标准输入/输出（stdio）与 Node 后端通信，JSON 行协议按请求 id 多路复用；不启动 HTTP 服务、不监听 TCP 端口，也不存在本地接口被局域网访问或跨站请求的问题。
- 预览中的 Key 会打码；备份文件可能包含旧配置里的 Key，请妥善保管 `~/.modelport`。
- 密钥写法按目标可选：明文写入、环境变量引用、不写。DSH 只接受环境变量引用，不会写明文 Key；ZCode 的密钥只能明文写入。OMP 的环境变量写法写入裸变量名，未设置或为空时 OMP 会把变量名当字面密钥。

## 已知限制

- 暂不支持 Codex 与 Claude Code。
- 只支持上述三种通用协议，不直接支持 Google Gemini 原生协议；Gemini 可通过 OpenAI 兼容网关接入。
- 只写入对话模型；发现到的非对话模型不会写入智能体配置。
- 只写用户级配置，不自动写项目级配置（如 `.opencode/`、`.mimocode/`、`.pi/`、`.omp/`）。
- 为安全起见，写入路径必须在当前用户主目录（或 `AMC_HOME`）内。
- 模型能力不按名称推断，缺少的字段留空，可手动补全。
- 写入 OpenCode / MiMo Code 的 JSONC 配置时，原文件中的注释会丢失；其余设置会保留。
- 写入 Oh My Pi 的 `models.yml` 时会重新序列化 YAML，原文件注释会丢失；包含锚点、别名或标签的 YAML 会被拒绝写入；暂不支持 OMP 在 Linux/macOS 上的 XDG 目录重定向。
- 备份与凭据都是本机明文文件（权限受控），不是加密保险库。

## 进阶

### 启动参数

启动脚本（`start.cmd` / `start.ps1` / `start.sh`）支持以下参数：

| 参数 | 作用 |
| --- | --- |
| `-h`, `--help` | 显示启动脚本的帮助 |

直接运行 `python src/frontend/modelport.py` 效果相同。

`src/cli.mjs` 只负责桌面端的 stdio 后端通道，通常由桌面界面自动拉起；调试时可以手动运行：

```bash
node src/cli.mjs --backend
```

它会先输出一行 `{"type":"ready",...}` 就绪消息，然后等待标准输入中的 JSON 请求行。

### 环境变量

| 环境变量 | 作用 |
| --- | --- |
| `AMC_DATA_DIR` | 覆盖 ModelPort 数据目录（默认 `~/.modelport`） |
| `AMC_HOME` | 覆盖“用户主目录”，主要用于测试或特殊安装 |
| `XDG_CONFIG_HOME` | 覆盖 OpenCode / MiMo Code 的配置根 |
| `MIMOCODE_HOME` | 覆盖 MiMo Code profile 根（全局配置在其 `config/` 下） |
| `PI_CODING_AGENT_DIR` | 覆盖 Pi 的 agent 目录，以及 OMP 默认 profile 的 agent 目录（默认 `~/.omp/agent`） |
| `PI_CONFIG_DIR` | 覆盖 OMP 配置根目录名（默认 `.omp`） |
| `OMP_PROFILE` / `PI_PROFILE` | 选择 OMP 命名 profile（位于 `<root>/profiles/<name>/agent/`；`OMP_PROFILE` 优先） |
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

桌面界面的小部分偏好（如推理/能力导出开关）保存在用户配置目录的 `ModelPort/ui.json` 中。

### 内部配置

菜单「文件 → 内部配置」可以查看和编辑 `~/.modelport/modelport.json`。它是 ModelPort 的唯一数据源，导出时再转换成各助手的配置格式；同目录的 `modelport.schema.json` 可供编辑器校验。

内部配置里不保存 API Key：密钥保存在本机凭据库中，或由 `apiKeyEnv` 指向的环境变量提供。手工编辑建议在程序停止时进行；如果程序正在运行，改完点「重新加载磁盘文件」。

### 备份与恢复

每次应用配置前默认会备份现有文件。菜单「文件 → 配置备份」可以查看历史记录并一键恢复；恢复前会先把当前文件再备份一次。也可以在这里清空全部备份记录。

### 自行打包便携版

打包脚本会把桌面界面用 PyInstaller 打成可执行文件（内嵌 Python + Tkinter），并把 Node.js 运行时与后端源码一起放入包中。目标电脑无需安装 Python 或 Node.js。

**Windows x64**（在 Windows 上执行；构建机需要 Python 3.10+ 带 Tkinter）：

```powershell
powershell -ExecutionPolicy Bypass -File build-portable.ps1
```

生成 `dist\ModelPort-portable-win-x64.zip`，解压后双击 `ModelPort.exe` 即可。

可选参数：

- `-NodeVersion 24.11.0`：固定 Node.js 版本；
- `-NodeZip C:\path\node-vX-win-x64.zip`：使用本地离线 Node 压缩包；
- `-Python C:\Python312\python.exe`：指定构建用 Python。

**Linux x64**（在 Linux 上执行；构建机需要 Python 3.10+ 带 Tkinter、`tar`/`xz`）：

```bash
chmod +x build-portable.sh
./build-portable.sh
```

生成 `dist\ModelPort-portable-linux-x64.tar.gz`，解压后运行 `./ModelPort`。

可选参数：

- `--node-version 24.11.0`：固定 Node.js 版本；
- `--node-archive /path/node-vX-linux-x64.tar.xz`：使用本地离线 Node 压缩包；
- `--python /path/to/python3`：指定构建用 Python。

打包说明：

- 首次打包会在项目目录创建隔离的构建虚拟环境（`.venv/`）并安装 PyInstaller；应用本身仍然零 pip 依赖，PyInstaller 只在构建期使用。
- 包布局：`ModelPort.exe` / `ModelPort` + `_internal/`（Python/Tkinter 运行时）+ `runtime/node.exe` / `runtime/node` + `src/`（Node 后端）+ `package.json`。
- 两个平台不能交叉打包：Windows 包在 Windows 上打，Linux 包在 Linux 上打；目前均只支持 x64。
- Linux 包请在目标发行版所用或更老的 glibc 环境上构建（PyInstaller 产物依赖构建机的 glibc）；Node.js 官方 Linux 二进制要求 glibc 2.28+。
- 首次打包需要联网下载 Node.js（或通过参数指定本地压缩包）和 PyInstaller。

### 开发与测试

项目零 npm 依赖。运行测试：

```bash
npm test
```

在受限沙箱里可以跳过子进程隔离（Node 22+）：

```bash
npm run test:fast
```

源码结构：

- `src/frontend/`：Tkinter 原生桌面界面（`modelport.py` 入口、`app.py`、`page_*.py`、`dialogs.py` 等）；
- `src/core/`：模型发现、覆盖项、各助手适配器与规划器；
- `src/server/app.mjs`：与传输方式无关的本地核心逻辑（API 分发）；
- `src/server/rpc.mjs`：桌面端与 Node 后端之间的 stdio JSON 行通信通道；
- `src/resources/`：内置 JSON Schema 等资源。

## 参考

- OpenCode：[Providers](https://opencode.ai/docs/providers/)、[Migrate from V1](https://opencode.ai/docs/migrate-v1/)、[Models](https://opencode.ai/docs/models/)
- MiMo Code：[配置文件](https://mimo.xiaomi.com/zh/mimocode/config-files)、[模型与提供商](https://mimo.xiaomi.com/zh/mimocode/models-provider)
- Pi 1.7：[Models](https://pi.dev/docs/models)、[Providers](https://pi.dev/docs/providers)、[pi 仓库](https://github.com/earendil-works/pi)
- Oh My Pi：[官网](https://omp.sh)、[仓库](https://github.com/can1357/oh-my-pi)、[模型与提供商配置](https://github.com/can1357/oh-my-pi/blob/main/docs/models.md)
- ZCode：[文档](https://zcode.z.ai)、[配置说明](https://zcode.z.ai/docs/configuration)
- DeepSeek Harness：[仓库](https://github.com/deepseek-ai/deepseek-harness)、`@deepseek-ai/dsh-llm-pi-ai`

## License

GPL-3.0-or-later。详见 [LICENSE](LICENSE)。

---

**ModelPort** 不隶属于 OpenAI、Anthropic、OpenCode、MiMo、Pi、Oh My Pi、Z.ai/ZCode 或 DeepSeek 项目。所有产品名和商标归其各自所有者。
