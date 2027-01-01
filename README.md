# ModelPort · 模型港

> 填一次地址和密钥，把模型接进你正在用的 AI 编程助手。

ModelPort 是一个在本机运行的桌面工具。填入一组 **Base URL + API Key**，它会自动发现可用模型，并为 **OpenCode、MiMo Code、Pi、Oh My Pi、ZCode、DeepSeek Harness、VS Code** 生成对应的模型配置。

所有模型请求都直接从本机发往你填写的服务，不经过第三方服务器；密钥只保存在本机。

## 使用流程

**填地址和 Key → 自动发现模型 → 勾选模型 → 选择助手 → 预览差异 → 写入（自动备份）**

写入前可以查看每个文件的具体改动，预览中的密钥会自动打码；写入后如果出问题，可以从备份恢复。ModelPort 只处理「提供商 / 模型」相关配置，不改动各助手的默认模型、思考等级、子代理等设置。

## 开始使用

### 便携版（推荐）

- **Windows**：解压 `ModelPort-portable-win-x64.zip`，双击 `ModelPort.exe`。
- **Linux**：解压 `ModelPort-portable-linux-x64.tar.gz`，运行 `./ModelPort`。

便携版无需安装 Python 或其他运行环境。

### 从源码运行

需要本机有 Python 3.10+（带 Tkinter）：

```bash
python -m modelport
```

Windows 也可以双击 `start.cmd`，macOS / Linux 可以运行 `./start.sh`。关闭窗口即退出。

## 使用步骤

### 1. 添加提供商

点击左侧「＋ 添加提供商」或菜单「文件 → 添加提供商…」，填写名称、协议、Base URL 和 API Key。

- Base URL 按服务商文档填写；
- API Key 留空表示无鉴权端点；
- 点击「测试并获取模型」会保存并立即发现模型；点击「仅保存」则稍后再发现；
- 「高级设置」可填写密钥环境变量名、自定义请求头和模型发现路径；
- 左侧列表支持单击切换、双击编辑、右键菜单（编辑 / 重新发现 / 删除）。

### 2. 选择模型

在「1 模型选择」页签可以搜索、筛选和排序模型。

- 点击模型行第一列或按空格键勾选 / 取消；
- 「全选」「取消全选」可批量选择当前提供商下的对话模型；
- 双击模型行或点击「编辑能力…」可以修改显示名称、上下文（总窗口）、最大输出和能力，也可以测试对话或图片输入（可能产生少量费用）；上下文与最大输出支持常用档位下拉或手动输入，留空（或选「跟随提供商」）表示仅该字段跟随提供商，最大输出不能超过上下文窗口；
- 「恢复自动」会还原为提供商声明的值。

完成后点击「下一步：导出目标 →」。

### 3. 配置导出目标与限制

在「2 导出目标」页签：

- **导出限制**：设置上下文 / 输出上限（0 或留空表示不限制，可直接输入或从常用档位下拉选择），以及推理、图片输入、工具调用的「跟随 / 开启 / 关闭」。这些调整只影响导出结果；
- **写入目标**：勾选要写入的助手，不兼容的目标会被标出且不会写入；
- **密钥写法**：选择明文写入、环境变量引用或不写密钥（不同助手支持情况见下表）；
- **自定义路径**：配置文件不在默认位置时填写，留空使用默认路径。

点击页底「生成配置预览」。

### 4. 预览并应用

在「3 预览与应用」页签：

- 左侧是即将写入的文件列表，右侧可在「差异」和「完整内容」之间切换；
- 「复制」复制打码后的预览，「显示密钥」临时查看真实密钥，「导出」保存完整配置；
- 保持「写入前备份现有文件」勾选，点击「应用配置」。

应用后重启对应助手或重新加载配置。**ModelPort 不会替你设置默认模型**，请在助手里自行选择要使用的模型。

## 支持的助手

| 助手 | 配置文件 | 密钥写法 |
| --- | --- | --- |
| **OpenCode**（V2） | `~/.config/opencode/opencode.json(c)` | 明文 / 环境变量 / 不写 |
| **MiMo Code** | `~/.config/mimocode/mimocode.json(c)`（或 `config.json`） | 明文 / 环境变量 / 不写 |
| **Pi**（1.7+） | `~/.pi/agent/models.json` | 明文 / 环境变量 / 不写 |
| **Oh My Pi**（OMP） | `~/.omp/agent/models.yml`（或已有的 `models.yaml`） | 明文 / 环境变量 / 不写 |
| **ZCode** | `~/.zcode/v2/provider_config.json` | 明文 / 不写 |
| **DeepSeek Harness** | `~/.dsh/profiles/<profile>/cordis.patch.yml` | 环境变量 / 不写 |
| **VS Code** | Windows `%APPDATA%\Code\User\chatLanguageModels.json`；macOS `~/Library/Application Support/Code/User/chatLanguageModels.json`；Linux `~/.config/Code/User/chatLanguageModels.json` | 明文（写入模型请求头）/ 不写 |

> **注意：写入会替换提供商 / 模型列表。** 未选中的提供商会从对应配置文件中移除（ZCode 的官方条目和 VS Code 的其他端点分组除外）。如果原文件里还有要保留的提供商，请先添加到 ModelPort 并一起勾选，同时保持写入前备份开启。

各助手简要说明：

- **OpenCode**：写入 V2 `providers` 格式；V1 旧配置请先按官方指南迁移。使用环境变量写法时，启动前需设置对应变量。
- **MiMo Code**：写入 `provider` 格式，重新打开后在 `/models` 中选择模型。
- **Pi**：只写 `models.json`，不改 `settings.json`。如果 `auth.json` 中保存了同一提供商的凭据，会优先于 `models.json` 的 `apiKey`；写完后执行 `/reload` 或重启。
- **Oh My Pi**：写入 `models.yml`，不改 `config.yml`；环境变量写法写入裸变量名，必须在启动 OMP 前设置且非空。写回 YAML 会丢失注释；包含锚点、别名或标签的 YAML 会被拒绝写入。写完后重启 OMP。
- **ZCode**：仅支持明文密钥和 `schemaVersion` 为 1 的个人配置；应用后约一秒自动生效，无需重启。
- **DeepSeek Harness**：只写环境变量引用（`apiKeyEnv`），不会写入明文 Key；配置会在下一次请求时读取。
- **VS Code**：只替换 `vendor` 为 `customendpoint` 的自定义端点分组。模型必须支持工具调用才会出现在 Agent 模型选择器中；未声明的上下文 / 输出会用保守默认值补齐。写完后重新加载 VS Code 窗口；使用 Copilot harness 时还需启用 `chat.agentHost.byokModels.enabled`。

## 支持的协议

| 协议 | 适合的服务 | Base URL 提示 |
| --- | --- | --- |
| **OpenAI Chat Completions** | 大多数 OpenAI 兼容服务、网关 | 按服务商要求填写，常见如 `https://api.example.com/v1` |
| **OpenAI Responses** | 明确提供 Responses API 的网关 | 通常以 `/v1` 结尾 |
| **Anthropic Messages** | Claude / Anthropic 兼容服务 | 主机根路径或 `/anthropic` 前缀，不要以 `/v1` 结尾 |

不确定时先选 **OpenAI Chat Completions**。Gemini 等其他模型可通过提供 OpenAI 兼容接口的网关接入。

## 常见问题

| 现象 | 处理 |
| --- | --- |
| `HTTP 401/403` | API Key 错误或没有模型权限；确认 Key 没有多余空格。 |
| `HTTP 404` | Base URL 可能多了或少了 `/v1`；改地址后重新发现。 |
| 发现到 0 个模型 | 服务可能没有实现 `GET /models`；在高级设置里填写模型发现路径，或先「仅保存」后手动补充模型。 |
| 写入后不生效 | 重启对应助手；Pi 可执行 `/reload`；VS Code 重新加载窗口。 |
| Pi 的 Key 不生效 | 检查 `auth.json` 中是否有同一提供商的凭据，更新或移除它，或改用环境变量写法。 |
| OMP 提示缺少密钥 | 环境变量写法需要启动前设置并保持非空；也可改用明文写法。 |
| OMP / DSH 写到了错误的 profile | 在「导出目标」中填写自定义路径，或设置对应环境变量。 |
| VS Code 里看不到模型 | 确认模型支持工具调用，并在 ModelPort 中将工具调用设为开启；重新加载窗口。 |
| VS Code 模型 401 | 明文模式会在模型请求头中写密钥，覆盖密钥库设置；改选「不写密钥」重新应用，再在 VS Code 中设置 Key。 |
| 恢复写坏的配置 | 菜单「文件 → 配置备份…」选择历史备份后点「恢复所选」。 |
| 使用公司代理 | 设置 `HTTPS_PROXY` / `HTTP_PROXY` 后启动 ModelPort。 |

## 数据与隐私

- 模型请求直接从本机发往你填写的服务，不经过 ModelPort 第三方服务。
- API Key 保存在 `~/.modelport/credentials.json`，不会上传。
- 预览中的密钥会自动打码；「显示密钥」「导出完整配置」和备份文件可能包含真实密钥，请妥善保管 `~/.modelport`。
- 明文写入目标配置时密钥会保存在对应配置文件中；VS Code 的明文写法会写入模型级请求头，可能被 Settings Sync 同步，请谨慎使用。

## 已知限制

- 暂不支持 Codex 与 Claude Code。
- 只支持上述三种协议，不直接支持 Google Gemini 原生协议。
- 只写入对话模型和用户级配置，不写项目级配置。
- 模型能力不按名称推断，缺少的字段留空，可手动补全；VS Code 必填字段会用保守默认值补齐并提醒。
- 写入 OpenCode / MiMo Code 的 JSONC 或 Oh My Pi 的 YAML 会丢失原文件注释。
- 备份与凭据都是本机明文文件，不是加密保险库。

## 开发者文档与许可

架构、内部配置格式、适配器实现、构建打包与测试说明见 [docs/DESIGN.md](docs/DESIGN.md)。

本项目使用 GPL-3.0-or-later 许可，详见 [LICENSE](LICENSE)。

---

**ModelPort** 不隶属于 OpenAI、Anthropic、OpenCode、MiMo、Pi、Oh My Pi、Z.ai/ZCode、DeepSeek 或 Microsoft/VS Code 项目。所有产品名和商标归其各自所有者。
