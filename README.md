# ModelPort · 模型港

> 填一次地址和密钥，把模型接进你正在用的 AI 编程助手。

[![Platform](https://img.shields.io/badge/platform-Windows%20%2F%20Linux-blue)](#快速开始)
[![Stack](https://img.shields.io/badge/stack-Python%203.10%2B%20%2F%20Tkinter-blue)](#快速开始)
[![License](https://img.shields.io/badge/license-GPL--3.0--or--later-lightgrey)](./LICENSE)
[![GitHub](https://img.shields.io/badge/github-Adrts%2FModelPort-181717)](https://github.com/Adrts/ModelPort)

ModelPort 是一个在本机运行的桌面工具。填入一组 **Base URL + API Key**，它会自动发现可用模型，并为多个 AI 编程助手生成对应的模型配置。

目前支持 **OpenCode、MiMo Code、Pi、Oh My Pi、ZCode、DeepSeek Harness、VS Code**。

每个 AI 编程助手的配置文件位置、格式与密钥写法各不相同，手动维护多套自定义模型既繁琐又容易出错。

ModelPort 把「发现模型 → 勾选模型 → 选择助手 → 预览差异 → 写入（自动备份）」收敛到一个界面里；所有模型请求都从本机直接发往你填写的服务，不经过第三方服务器，密钥只保存在本机。

## 特性

| 特性 | 说明 |
| --- | --- |
| 三种协议 | 支持 OpenAI Chat Completions、OpenAI Responses 与 Anthropic Messages。 |
| 自动发现模型 | 自动归一化上下文、最大输出、视觉、推理与工具调用等能力字段。 |
| 7 个导出目标 | 覆盖 OpenCode、MiMo Code、Pi、Oh My Pi、ZCode、DeepSeek Harness、VS Code。 |
| 能力可核对 | 不按模型名猜测能力，缺失字段留空；可手动修改并测试对话或图片输入。 |
| 预览与备份 | 写入前查看差异与完整内容，密钥自动打码，支持备份与恢复。 |
| 纯本地运行 | 桌面界面与后端仅用 Python 标准库，不监听端口、不提供 HTTP 服务。 |

## 快速开始

### 环境要求

- **便携版**：Windows x64 或 Linux x64，无需安装 Python 或其他运行环境。
- **源码运行**：Python 3.10+（含 Tkinter），无需安装任何第三方包。

### 运行

便携版（推荐）：

- **Windows**：解压 `ModelPort-portable-win-x64.zip`，双击 `ModelPort.exe`。
- **Linux**：解压 `ModelPort-portable-linux-x64.tar.gz`，运行 `./ModelPort`。

从源码运行：

```bash
git clone https://github.com/Adrts/ModelPort.git
cd ModelPort
python -m modelport
```

Windows 可双击 `start.cmd` 或运行 `start.ps1`；macOS / Linux 运行 `./start.sh`。

启动脚本会自动寻找可用的 Python 3.10+（含 Tkinter）；关闭窗口即退出。

### 构建便携版

需要 Python 3.10+（含 Tkinter）和 PyInstaller（`pip install pyinstaller`）：

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

```bash
./build.sh
```

产物位于 `dist/`：

- Windows：`ModelPort-portable-win-x64.zip`
- Linux：`ModelPort-portable-linux-x64.tar.gz`（仅 x86_64）

两个平台不能交叉打包。

## 使用

整体流程：**填地址和 Key → 自动发现模型 → 勾选模型 → 选择助手 → 预览差异 → 写入（自动备份）**。

1. **添加提供商**：点击「＋ 添加提供商」，填写名称、协议、Base URL 与 API Key。
2. **选择模型**：在「1 模型选择」筛选并勾选模型；双击模型可修改能力或测试对话 / 图片输入。
3. **配置导出目标**：在「2 导出目标」设置上下文 / 输出上限、能力三态、写入助手与密钥写法。
4. **预览并应用**：在「3 预览与应用」核对差异后点击「应用配置」，写入前默认备份原文件。

「测试并获取模型」会保存并立即发现模型。

「高级设置」可填写密钥环境变量名、自定义请求头与模型发现路径。

「恢复自动」会还原提供商声明的值；应用后请重启对应助手或重新加载配置。

ModelPort 不会替你设置默认模型，请在助手里自行选择。

### 支持的助手

| 助手 | 配置文件 | 密钥写法 |
| --- | --- | --- |
| **OpenCode**（V2） | `~/.config/opencode/opencode.json(c)` | 明文 / 环境变量 / 不写 |
| **MiMo Code** | `~/.config/mimocode/mimocode.json(c)`（或 `config.json`） | 明文 / 环境变量 / 不写 |
| **Pi**（1.7+） | `~/.pi/agent/models.json` | 明文 / 环境变量 / 不写 |
| **Oh My Pi**（OMP） | `~/.omp/agent/models.yml`（或已有的 `models.yaml`） | 明文 / 环境变量 / 不写 |
| **ZCode** | `~/.zcode/v2/provider_config.json` | 明文 / 不写 |
| **DeepSeek Harness** | `~/.dsh/profiles/<profile>/cordis.patch.yml` | 环境变量 / 不写 |
| **VS Code** | Windows `%APPDATA%\Code\User\chatLanguageModels.json`；macOS `~/Library/Application Support/Code/User/chatLanguageModels.json`；Linux `~/.config/Code/User/chatLanguageModels.json` | 明文（写入模型请求头）/ 不写 |

> **注意：写入会替换提供商 / 模型列表。** 未选中的提供商会从对应配置文件中移除（ZCode 官方条目与 VS Code 其他端点分组除外）。
>
> 如果原文件里还有要保留的提供商，请先添加到 ModelPort 并一起勾选，同时保持写入前备份开启。各助手注意事项见 [docs/DESIGN.md](docs/DESIGN.md)。

### 支持的协议

| 协议 | 适合的服务 | Base URL 提示 |
| --- | --- | --- |
| **OpenAI Chat Completions** | 大多数 OpenAI 兼容服务、网关 | 按服务商要求填写，常见如 `https://api.example.com/v1` |
| **OpenAI Responses** | 明确提供 Responses API 的网关 | 通常以 `/v1` 结尾 |
| **Anthropic Messages** | Claude / Anthropic 兼容服务 | 主机根路径或 `/anthropic` 前缀，不要以 `/v1` 结尾 |

不确定时先选 **OpenAI Chat Completions**；Gemini 等其他模型可通过提供 OpenAI 兼容接口的网关接入。

## 配置

- **数据目录**：默认 `~/.modelport/`，可用 `AMC_DATA_DIR` 覆盖；保存配置、密钥、备份与界面偏好。
- **环境变量**：完整列表与路径规则见 [docs/DESIGN.md](docs/DESIGN.md)。
- **数据与隐私**：模型请求直连你填写的服务；API Key 只保存在本机，不会上传。
- **密钥提示**：预览中的密钥会自动打码；「显示密钥」、导出与备份文件可能包含真实密钥。

## 目录结构

```text
ModelPort/
├── modelport/
│   ├── __main__.py        # python -m modelport 入口
│   ├── api.py             # 应用 API 层（dispatch 路由）
│   ├── core/              # 发现、能力补全、计划与备份、存储、协议
│   │   └── adapters/      # 7 个助手适配器与共享工具
│   ├── ui/                # Tkinter 主窗口、三个页签、对话框、主题
│   └── resources/         # 应用图标与内部配置 JSON Schema
├── tests/                 # unittest（unit + e2e）、mock provider、UI fixture
├── docs/DESIGN.md         # 架构、数据格式、适配器实现、构建与测试
├── build.ps1 / build.sh   # Windows / Linux 便携版打包
├── start.cmd / start.ps1 / start.sh
└── pyproject.toml
```

## 开发与测试

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

- 仅依赖 Python 标准库（Python 3.10+），无需安装第三方包。
- 架构、内部配置格式、各助手适配规则与测试说明见 [docs/DESIGN.md](docs/DESIGN.md)。

## 常见问题

| 问题 | 解答 |
| --- | --- |
| `HTTP 401/403` | API Key 错误或没有模型权限；确认 Key 没有多余空格。 |
| `HTTP 404` | Base URL 可能多了或少了 `/v1`；改地址后重新发现。 |
| 发现到 0 个模型 | 服务可能未实现 `GET /models`；可在高级设置填写发现路径，或手动补充模型。 |
| 写入后不生效 | 重启对应助手；Pi 可执行 `/reload`；VS Code 重新加载窗口。 |
| 恢复写坏的配置 | 菜单「文件 → 配置备份…」选择历史备份，再点「恢复所选」。 |
| 使用公司代理 | 设置 `HTTPS_PROXY` / `HTTP_PROXY` 后启动 ModelPort。 |

更多报错处理与各助手注意事项见 [docs/DESIGN.md](docs/DESIGN.md)。

## 许可证

本项目使用 GPL-3.0-or-later 许可，详见 [LICENSE](LICENSE)。

**ModelPort** 不隶属于 OpenAI、Anthropic、OpenCode、MiMo、Pi、Oh My Pi、Z.ai/ZCode、DeepSeek 或 Microsoft/VS Code 项目。所有产品名和商标归其各自所有者。

## AI 使用声明

本仓库的源码与文档由 AI 辅助生成，作者做体验式审核：只保证功能正常，不保证代码合理性。AI 生成内容仍可能有疏漏，使用前请自行评估。

机器可读：`# SPDX-AI-Disclosure: ai-generated`
