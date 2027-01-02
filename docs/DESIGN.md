# ModelPort 设计文档

> 面向开发与维护者。普通用户使用说明见仓库根目录的 [README.md](../README.md)。

## 1. 目标与约束

ModelPort 是一个本地桌面工具：接收模型服务的 Base URL 与 API Key，自动发现模型，再把「提供商 + 模型」配置写入多个 AI 编程助手的用户级配置文件。

核心设计约束：

- **纯 Python、零第三方运行时依赖**：桌面界面与后端均使用 Python 标准库（Tkinter 仅用于界面），不需要 Node.js 或任何 pip 包。
- **纯本地**：不监听端口，不提供 HTTP 服务；前端在同一 Python 进程内直接调用后端 `dispatch()`。模型请求由本机直接发往用户填写的服务地址。
- **能力不臆测**：模型元数据只采用提供商响应里声明的字段，缺失保持空值，不按模型名猜测。
- **写入可回滚**：写前生成差异预览，默认备份原文件，支持从备份恢复。
- **路径受限**：所有配置写入路径必须在用户主目录（或 `AMC_HOME`）内，并限定允许的文件名。
- **输出与旧 Node 后端逐字节一致**：JSON 序列化、YAML 序列化、数字/换行/键顺序等细节都按原实现语义复刻，由基准配置对比与自动化测试保证。

## 2. 总体架构

```
┌────────────────────────────────────────┐
│ 桌面界面 (Python + Tkinter)             │
│ modelport/ui/main.py  (`python -m modelport`) │
│  app.py / page_*.py / dialogs.py       │
│  backend.py (Backend / ApiClient)      │
└────────────────┬───────────────────────┘
                 │ 同进程方法调用：get/post/put/patch/delete
┌────────────────▼───────────────────────┐
│ 本地 Python 后端                        │
│ modelport/api.py           create_core() │
│  dispatch(method, pathname, body)      │
│ modelport/core/*        领域逻辑        │
│ modelport/core/adapters/* 各助手导出    │
└────────────────┬───────────────────────┘
                 │ 直接读写文件 / urllib 请求
     ┌───────────┴───────────┐
     ▼                       ▼
 ~/.modelport/         各助手用户配置
 (state/config/key)    (opencode.json 等)
```

### 启动流程

1. 启动脚本或 `python -m modelport`（`modelport/__main__.py` → `modelport/ui/main.py`）启动 Tk 窗口。
2. `modelport.ui.backend.Backend.start()` 直接导入 `modelport.api.create_core()` 并在当前进程创建核心对象；不启动子进程。
3. `Backend` 返回 `info = {"type":"ready","protocol":1,"transport":"in-process"}`，前端构造 `MainApp`。
4. `MainApp.initial_load()` 调 `GET /api/state` 获取提供商、目标、偏好、协议与备份摘要。
5. 关闭主窗口时前端调用 `backend.close()`（仅标记关闭），窗口销毁即退出。

### 请求分发（`modelport/api.py`）

- `dispatch(method, pathname, body)` 返回 `{"status": int, "payload": ...}`，业务错误抛出 `modelport.core.util.UserError`（带 `status`、`code`、`details`）。
- 路由风格沿用原来的逻辑 HTTP 接口（`/api/state`、`/api/plan` 等），便于测试与前端复用。
- `modelport/ui/backend.py` 的 `ApiClient` 捕获 `UserError` 转成 `ApiError(message, status)`；未知异常打印堆栈并返回 500「服务器内部错误」。
- 网络发现/探测在工作线程中同步执行，不阻塞 Tk 主线程；`Store.mutate`、`Vault`、`Planner.plans` 与内部配置同步均有锁保护。
- 所有文件写入使用二进制安全的原子写入（临时文件 + `os.replace`，Windows 回退直接覆盖），强制 LF 换行，不随平台转换为 CRLF。

### 前端线程模型

- `MainApp.run_async(work, on_ok, on_err)` 启动 daemon 线程执行业务 API 调用，再用 `root.after(0, ...)` 回到 UI 线程更新控件。
- 偏好持久化（`PUT /api/preferences`）有防抖（默认 350ms）和进行中合并机制，状态栏显示「保存中… / 已同步 / 保存失败」。

## 3. 目录结构

| 路径 | 作用 |
| --- | --- |
| `modelport/__init__.py` | 包元数据（`APP_NAME`、`APP_VERSION`）与 `resource_path()` 资源定位 |
| `modelport/__main__.py` | 模块入口：支持 `python -m modelport` |
| `modelport/ui/main.py` | 桌面入口：DPI 感知、加载窗口、启动后端、进入 `MainApp` |
| `modelport/ui/backend.py` | 加载进程内 Python 后端并实现 `ApiClient` 门面 |
| `modelport/ui/app.py` | 主窗口：三页签 Notebook、侧栏、菜单、状态栏、全局状态与异步刷新 |
| `modelport/ui/page_models.py` | 「1 模型选择」：提供商卡片、搜索/筛选/排序、Treeview 模型表、详情条 |
| `modelport/ui/page_targets.py` | 「2 导出目标」：导出限制卡片、目标清单（启用/密钥写法/自定义路径） |
| `modelport/ui/page_review.py` | 「3 预览与应用」：文件列表、差异/完整视图、复制/显示密钥/导出、应用栏 |
| `modelport/ui/dialogs.py` | 内部配置、配置备份、密钥查看、提示与说明、关于、提供商编辑、模型能力 |
| `modelport/ui/theme.py` | 调色板、DPI 缩放（`init_scale`/`px`）、ttk 样式、自绘复选框图标、Tooltip |
| `modelport/ui/util.py` | token/时间/大小格式化、剪贴板 |
| `modelport/api.py` | 应用 API 层：`create_core()` 加载状态与内部配置同步，`dispatch()` 路由 |
| `modelport/core/util.py` | JS 兼容语义工具（JSON/YAML 输出、数字/字符串/换行、原子写、密钥打码等）与 `UserError` |
| `modelport/core/protocols.py` | 三种协议元数据（Chat / Responses / Anthropic） |
| `modelport/core/discovery.py` | 模型发现（OpenAI / Anthropic）、归一化、最小探测请求 |
| `modelport/core/enrich.py` | 模型能力补全、统一值检测（`detect_uniform`）、覆盖项校验与应用 |
| `modelport/core/modelport_config.py` | 内部配置 v2 的归一化、状态双向转换、读写 |
| `modelport/core/planner.py` | 目标汇总、生成计划、预览差异、预检、应用、备份/恢复 |
| `modelport/core/adapters/` | 7 个目标适配器、共享工具（`shared.py`）、注册表（`__init__.py`） |
| `modelport/core/targets.py` | 目标元数据单一来源（协议兼容、密钥模式、允许文件名） |
| `modelport/core/paths.py` | 各助手默认配置路径、环境变量覆盖、路径安全校验 |
| `modelport/core/store.py` | `state.json` 读写与串行化变更 |
| `modelport/core/vault.py` | `credentials.json` 密钥仓库（mode 0600） |
| `modelport/core/diff.py` | LCS 行级差异（大文件退化为整体替换，避免内存爆炸） |
| `modelport/core/yaml.py` | OMP 用的 YAML 子集解析/序列化（拒绝锚点/别名/标签） |
| `modelport/core/yaml_edit.py` | DSH `cordis.patch.yml` 的局部块编辑，保留其他行 |
| `modelport/core/capability_modes.py` / `reasoning_mode.py` | 导出期的能力/推理三态覆盖 |
| `modelport/resources/` | 包内资源：`icon.png` 应用图标、`modelport.schema.json` 内部配置 JSON Schema（draft 2020-12） |
| `build.ps1` / `build.sh` | Windows / Linux x64 便携版打包脚本（PyInstaller） |
| `start.cmd` / `start.ps1` / `start.sh` | 各平台启动器（保持行为一致） |
| `tests/` | Python `unittest`（unit + e2e）与测试支持（mock provider、UI fixture） |
| `pyproject.toml` | 项目元数据与依赖声明（名称、版本、Python 版本要求、依赖） |

## 4. 数据与存储

默认数据目录 `~/.modelport/`（可用 `AMC_DATA_DIR` 覆盖）：

| 文件 | 内容 |
| --- | --- |
| `modelport.json` | 唯一的可读内部配置（提供商、模型、覆盖项、选区、导出选项、限制） |
| `modelport.schema.json` | 启动时从 `modelport/resources` 复制，供编辑器校验 |
| `state.json` | 运行时缓存：`connections`、`backups`、`preferences`、`settings`、`headerOwnership` |
| `credentials.json` | API Key 映射（`{version, updatedAt, keys}`），POSIX 权限 0600 |
| `backups/<时间戳>-<短id>/` | 写入前复制的目标文件（0600，最多保留 200 条记录） |
| `ui.json` | 桌面端 UI 偏好（`reasoningMode`、`capabilityModes`） |

桌面端 UI 偏好（`reasoningMode`、`capabilityModes`）保存在数据目录下的 `ui.json`，与其他配置统一存放；旧位置 `%APPDATA%/ModelPort/ui.json`（非 Windows 为 `~/.config/modelport/ui.json`）会在启动时自动迁移并清理。

### 内部配置（版本 2）

```jsonc
{
  "$schema": "./modelport.schema.json",
  "version": 2,
  "providers": [
    {
      "id": "my-gateway",              // 小写字母数字连字符
      "name": "My Gateway",
      "protocol": "openai-chat",       // openai-chat | openai-responses | anthropic
      "baseUrl": "https://api.example.com/v1",
      "discoverPath": "",              // 可选，以 / 开头或完整 URL
      "apiKeyEnv": "MY_GATEWAY_API_KEY", // 可选，不保存明文 Key
      "headers": { "X-Team": "infra" },
      "models": [ { "id": "gpt-4o", "name": "GPT-4o", "contextWindow": 128000 } ],
      "overrides": { "gpt-4o": { "maxOutput": 8192 } },
      "baseModels": [ /* 被覆盖前原值，用于“恢复自动” */ ]
    }
  ],
  "limits": { "maxOutput": 0, "maxContext": 0, "contextMode": "input", "contextIncludesOutput": true },
  "selection": { "my-gateway": ["gpt-4o"] },
  "agents": {
    "opencode": { "enabled": true, "keyMode": "literal", "configPath": "" }
  }
}
```

- 配置里禁止出现明文 `apiKey` 字段；归一化时遇到会报错。
- `modelport.json` 是启动时的数据源：存在则据此重建内存状态（`state_from_config`）；不存在则从 `state.json` 生成（`config_from_state`）。每次状态变更后 `sync_config()` 回写。
- 配置文件损坏时重命名为 `modelport.json.invalid-<时间戳>` 并在状态中保留错误提示。
- 「文件 → 内部配置」可编辑文本；保存调用 `PUT /api/config`（归一化后重建状态并写盘），「重新加载磁盘文件」调用 `POST /api/config/reload`。

### 限制字段语义

- `maxOutput` / `maxContext`：统一封顶，0 表示不限制。模型自身值更低时保留原值；未声明时按上限填入。发现模型与读取内部配置时还会把 `maxOutput` 压到不超过上下文的一半（至少 1024）；`resolve_model_limits()` 只应用这里配置的封顶。
- `contextMode` / `contextIncludesOutput` 当前保留在配置中并透传，但现有适配器均把上下文写成输入 + 输出的总窗口，界面也不暴露这两个开关。

## 5. 核心流程

### 5.1 发现（`discovery.py`）

- URL 拼接：OpenAI 类默认 `<base>/models`（若 base 只有根路径则补 `/v1/models`，已是 `/vN` 结尾则加 `/models`）；Anthropic 为 `<root>/v1/models` 并分页（`limit=1000`、`after_id`，最多 10 页）。自定义 `discoverPath` 优先。
- OpenAI 类在无自定义路径时会在 404 后回退尝试 `<origin>/models`。
- 限制：响应体 32MB、模型数量 5000、单请求超时 45s（探测 60s）。
- 错误映射：401/403 提示检查 Key；404 提示 `/v1`；429 限流；非 JSON 提示地址不是 API 根路径。响应内容中出现的 Key 会被 `mask_secret_text` 打码。
- 模型归一化：兼容多种字段名（`context_length`、`context_window`、`max_output_tokens`、`architecture.input_modalities`、`supported_parameters`、`reasoning_efforts` 等），生成 `{id, displayName, type, contextWindow, maxOutput, vision, reasoning, tools, reasoningEfforts, modalities, sources, confidence, warnings}`。
- `enrich_model` 不按名称推断能力或过滤模型；仅当提供商标记的 `rawType`（embed / rerank / whisper / tts / image / audio 等）表明为非对话类型时才标记为 `other`。模型显示名直接使用服务商提供的名称，未提供时回退为模型 ID，不做自动美化。
- `detect_uniform` 在 ≥5 个模型中某值占比 ≥70% 时给出「提供商标称一致，请核对」的警告。
- `probe_model` 发最小请求：Chat `max_tokens: 16`、Responses `max_output_tokens: 16`、Anthropic `max_tokens: 8`；推理端点若拒绝 `max_tokens` 会重试 `max_completion_tokens`。视觉探测使用 1×1 PNG；若错误信息命中 image/vision/unsupported 等字样则报告 `supported: false`。
- HTTP 请求使用 `urllib.request`，自动遵循系统/环境代理（`HTTPS_PROXY` / `HTTP_PROXY`）。

### 5.2 覆盖项（`enrich.py`）

- 可覆盖字段：`displayName`、`contextWindow`、`maxOutput`、`vision`、`reasoning`、`tools`。
- 覆盖值写入 `connection.overrides[modelId]`；原始值保留在 `baseModels`，`state_from_config` 恢复时以 `baseModels` 为基底再应用覆盖项。
- 前端「模型能力」对话框保存时提交完整覆盖对象；「恢复自动」删除该模型的覆盖键。
- 弹窗的上下文（总窗口）与最大输出使用可编辑下拉框（常用档位预设在 `ui/util.py`），支持手输逗号分隔整数；留空（或选「跟随提供商」）时保存逻辑从该模型的 patch 中省略对应 key（不写 `null`），只恢复该字段跟随提供商原值而不影响其它覆盖项；若两者均填写且 `maxOutput > contextWindow`，前端拦截保存并提示，避免后端静默压到上下文的一半。「导出限制预览」提示随输入实时刷新。导出限制页的「上下文上限 / 输出上限」同样为可编辑下拉框，选中档位即提交，0、留空或「不限制」均表示不限制。

### 5.3 计划生成（`planner.create_plan`）

输入（`POST /api/plan`）：

```json
{
  "selections": [{ "connectionId": "my-gateway", "modelIds": ["gpt-4o"] }],
  "targets": [{ "id": "opencode", "enabled": true, "options": { "keyMode": "literal", "configPath": "" } }],
  "limits": { "maxOutput": 0, "maxContext": 0 },
  "reasoningMode": "on",
  "capabilityModes": { "vision": "follow", "tools": "on" },
  "includeCosts": false
}
```

步骤：

1. 校验选区、提供商与模型存在且为对话模型、提供商 id 不重复。
2. 对每个启用的目标：校验自定义路径（文件名必须在 `allowedBasenames` 内且解析后位于 `home` 内）；按 `compatibleProtocols` 过滤不兼容提供商并记录 `skipped`。
3. 调用适配器 `build(ctx)` 得到待写文件；拒绝 `home` 之外的路径；同一路径冲突时跳过并警告。
4. 用 `mask_secret_text` 打码现有内容与生成内容，计算 `unified_diff`；为每个文件生成 `id`（`<target>:<basename>:<序号>`）、`status`（`new`/`update`/`unchanged`）、`baselineHash`、`content`、`contentMasked`、`diff`、`size`、`warnings`、`notes`。
5. 保存计划到内存 `Map`，TTL 30 分钟；同时记录 `headerOwnership`（每个提供商本次管理的请求头名）和 `sourceFingerprint`（提供商配置快照哈希）。

返回给前端的计划不包含完整明文 `content` 与 `baselineHash`；需要查看明文时调用 `POST /api/plan/:id/reveal`。

### 5.4 应用（`planner.apply`）

1. 计划必须存在、未过期且未消费。
2. 重新计算每个提供商的快照哈希，与 `sourceFingerprint` 不一致则 409 `plan_stale`。
3. 对每个待写文件做预检：当前文件哈希必须等于 `baselineHash`（先全部预检再写入，避免部分应用）。
4. `status === "unchanged"` 跳过；其余：若原文件存在且 `backup !== false`，先复制到 `backups/`；再通过 `write_file_atomic`（临时文件 + rename，Windows 遇占用时回退直接覆盖）写入，mode 0600。
5. 更新 `state.backups`（保留最近 200 条，并清理磁盘上无记录引用的目录）与 `headerOwnership`；标记计划已消费（不可重复应用）。
6. 返回每个文件的 `applied` / `backup` / `reason` / `error`。

### 5.5 备份与恢复

- `GET /api/backups`：列出最近 100 条（新的在前），附 `home`。
- `POST /api/backups/:id/restore`：校验 `originalPath` 仍在 `home` 内；若目标当前存在则先做一次安全备份（`planId: "restore:<id>"`）；写入备份内容；清除该目标的 `headerOwnership`（恢复内容里的请求头不再按 ModelPort 管理规则删除）。
- `DELETE /api/backups`：删除 `backups/` 下受记录管理的文件并清空记录。

### 5.6 请求头管理

`state.headerOwnership[targetId][providerId]` 记录上次应用时由 ModelPort 写入的请求头名。适配器调用 `merge_headers(existing, current, managedNames)`：先删除已管理但用户这次移除的头，再合并当前连接请求头，保留从未被管理的头。

## 6. 适配器

适配器统一接口（`modelport/core/adapters/__init__.py`）：

```python
adapter = {
    **target_metadata("id"),  # id/name/short/mark/description/homepage/compatibleProtocols/keyModes/keyModeLabels/hint
    "detect": detect,         # {path, exists, installed, cliPath, note}
    "build": build,           # {files: [{path, format, content, existing, warnings, notes}], warnings}
}
```

`ctx` 由 `planner` 构造：`home`、`env`、`configPaths`、`pathExists`、`which`、`readFile`（带缓存）、`entries`（每个含 `connection`、`providerId`、`models`、`apiKey`、`envVar`）、`managedHeaders`、`options`（`keyMode`、`configPath`）、`limits`、`reasoningMode`、`includeCosts`。

`entry.envVar`：若连接配置了 `keyEnv` 则用之，否则 `<PROVIDER_ID>_API_KEY`。

公共工具（`shared.py`）：`PROTOCOLS` 映射（各协议对应的 Pi `api` 值与 OpenCode 包名）、`target_base_url`（Anthropic 去掉 `/v1`，OpenAI 类确保有基路径）、`resolve_model_limits`、`formatted_cost`、`opencode_capabilities`、`opencode_model_key`、`merge_headers`。

### 6.1 目标一览

| 目标 | 默认路径（`paths.py`） | 允许文件名 | 密钥模式 | 写入策略 |
| --- | --- | --- | --- | --- |
| `opencode` | `<XDG_CONFIG_HOME 或 ~/.config>/opencode/opencode.json(c)` | `opencode.json`, `opencode.jsonc` | literal/env/none | 读写 JSONC；保留未知顶层字段，删除未选中的 `providers`，保留选中提供商已有的其他字段并覆盖 `models`；env 写 `{env:VAR}` 并写入 `env` 数组；`apiKey` 为空或 none 时省略 |
| `mimo` | `MIMOCODE_HOME/config` 或 `<xdg>/mimocode`；`mimocode.jsonc` > `mimocode.json` > `config.json` > 默认 `mimocode.json` | `mimocode.json(c)`, `config.json` | literal/env/none | 结构同 OpenCode V1：`provider.<id>.options/npm/models`；Anthropic 的 baseURL 自动补 `/v1` |
| `pi` | `PI_CODING_AGENT_DIR` 或 `~/.pi/agent/models.json` | `models.json` | literal/env/none | `providers.<id>` 用 `baseUrl`/`api`/`apiKey`/`headers`/`models`；env 写 `$VAR`；保留已有提供商字段；删除未选中提供商 |
| `omp` | `~/.omp/agent/models.yml`（存在 `models.yaml` 时写回它）；支持 `PI_CONFIG_DIR`、`PI_CODING_AGENT_DIR`、`OMP_PROFILE`/`PI_PROFILE` | `models.yml`, `models.yaml` | literal/env/none（env 标签为「写入环境变量名」） | 解析 YAML 子集后重新序列化；`providers` 键为显示名称（大小写不敏感去重加 `-2` 后缀）；env 写裸变量名；literal 写入明文并提示 OMP 可能把值当环境变量名；none 写 `auth: none`（保留 oauth）；Anthropic literal/env 时 `auth: apiKey`；有注释会警告；锚点/别名/标签直接报错 |
| `zcode` | `ZCODE_PERSONAL_PROVIDER_CONFIG_FILE` 或 `~/.zcode/v2/provider_config.json` | `provider_config.json` | literal/none | 只接受 `schemaVersion === 1`；管理 `group` 为空或 `standard-personal` 且无 `templateId`、非 `builtin:`/`account:` 的规则；保留官方规则、`defaultModelSelection`、已有 `enabled`/`logo`/`visibility`/请求头；写 `providerOrder`、`providerConfigRules.providerRules`、`modelConfigRules.providerModelRules`（上下文、输出上限、图片输入、推理等级），清理旧版遗留字段；手动规则优先不覆盖 |
| `dsh` | `DSH_PROFILE_DIR` 或 `<DSH_HOME 或 ~/.dsh>/profiles/<DSH_PROFILE 或 desktop>/cordis.patch.yml`；不存在时回退到首个已有 patch 文件的 profile | `cordis.patch.yml` | env/none | 用 `yaml_edit.py` 只替换 `@deepseek-ai/dsh-llm-pi-ai` 条目 `config.providers` 块；`apiKeyEnv` 引用环境变量（none 时省略）；模型写 `contextWindow`/`maxTokens`/`input`/`reasoningEfforts: false`；`config` 或 `providers` 为内联写法时报错 |
| `vscode` | Windows：`APPDATA`（须在 home 内，否则 `~/AppData/Roaming`）+ `Code/User`；macOS：`~/Library/Application Support/Code/User`；Linux：`<xdg>/Code/User`；文件 `chatLanguageModels.json` | `chatLanguageModels.json` | literal/none | 根节点必须为数组；只替换 `vendor === "customendpoint"` 的分组（按分组名匹配，未选中的自定义分组移除），其他分组原样保留；`apiType` 映射 `chat-completions`/`responses`/`messages`；`url` 为完整端点；literal 把 Key 写入模型级 `requestHeaders`（`Authorization: Bearer` 或 `x-api-key`），none 省略；请求头经 VS Code 保留头/非法头过滤，最多 20 个；`toolCalling`/`vision` 未声明写 `false`；上下文/输出未声明时补 128000 / 16000 并提醒；Responses 写 `statefulResponses: false` |

说明：

- 所有目标只写用户级配置，不触碰框架默认模型、子代理等设置（VS Code 仅管理 `vendor: customendpoint` 分组）。
- 目标元数据集中在 `modelport/core/targets.py`；前端通过 `/api/targets` 获取 `keyModes`、`keyModeLabels`、`compatibleProtocols`、文件检测结果（`path`、`displayPath`、`exists`、`installed`、`cliPath`）。
- `sanitize_options` 会纠正目标不支持的密钥模式：不支持 `env` 时优先回退到 `none`，不会静默升级为明文。
- 适配器使用的 `ctx.options.configPath` 已由 planner 校验并解析为绝对路径。

### 6.1.1 各助手使用注意事项

- **OpenCode**：写入 V2 `providers` 格式；V1 旧配置请先按官方指南迁移。使用环境变量写法时，启动前需设置对应变量。
- **MiMo Code**：写入 `provider` 格式，重新打开后在 `/models` 中选择模型。
- **Pi**：只写 `models.json`，不改 `settings.json`。如果 `auth.json` 中保存了同一提供商的凭据，会优先于 `models.json` 的 `apiKey`；写完后执行 `/reload` 或重启。
- **Oh My Pi**：写入 `models.yml`，不改 `config.yml`；环境变量写法写入裸变量名，必须在启动 OMP 前设置且非空。写回 YAML 会丢失注释；包含锚点、别名或标签的 YAML 会被拒绝写入。写完后重启 OMP。
- **ZCode**：仅支持明文密钥和 `schemaVersion` 为 1 的个人配置；应用后约一秒自动生效，无需重启。
- **DeepSeek Harness**：只写环境变量引用（`apiKeyEnv`），不会写入明文 Key；配置会在下一次请求时读取。
- **VS Code**：只替换 `vendor` 为 `customendpoint` 的自定义端点分组。模型必须支持工具调用才会出现在 Agent 模型选择器中；未声明的上下文 / 输出会用保守默认值补齐。写完后重新加载 VS Code 窗口；使用 Copilot harness 时还需启用 `chat.agentHost.byokModels.enabled`。

### 6.2 添加新适配器

1. 在 `modelport/core/targets.py` 增加目标元数据（含 `allowedBasenames`、`keyModes`、`compatibleProtocols`、`defaults`、`hint`）。
2. 在 `modelport/core/paths.py` 的 `config_paths()` 增加默认路径（支持环境变量覆盖）。
3. 新建 `modelport/core/adapters/<id>.py`，实现 `detect` 与 `build`，复用 `shared.py` 的工具。
4. 在 `modelport/core/adapters/__init__.py` 注册。
5. 在 `modelport/resources/modelport.schema.json` 的 `agents.properties` 增加该目标（使内部配置校验完整）。
6. 如涉及新协议或新格式解析器，补充 `tests/unit` 或 `tests/e2e` 用例；PyInstaller 通过 `--collect-submodules modelport` 自动收集新模块。

## 7. 后端 API 路由

由 `modelport/api.py` 的 `dispatch(method, pathname, body)` 处理：

| 方法与路径 | 说明 |
| --- | --- |
| `GET /api/state` | 启动全量状态：应用信息、序列化后的连接（含 `hasKey`/`keyHint`）、目标、设置、偏好、配置元数据、备份摘要、协议元数据 |
| `GET /api/targets` | 仅目标列表 |
| `POST /api/connections` | 创建提供商（`label` 必填；`providerId` 可指定；`apiKey` 可选）；返回 201 |
| `PATCH /api/connections/:id` | 更新提供商；协议/地址/发现路径变更时清空模型、覆盖项和选区；`apiKey` 传空或 `null` 删除 |
| `DELETE /api/connections/:id` | 删除提供商、Key 与选区 |
| `POST /api/connections/:id/discover` | 发现模型并保存 |
| `PUT /api/connections/:id/overrides` | 替换该提供商的手动覆盖项 |
| `POST /api/connections/:id/probe` | `{ modelId, kind: "chat" | "vision" }` 最小请求测试 |
| `POST /api/plan` | 生成预览计划 |
| `POST /api/plan/:id/reveal` | `{ fileId }` 返回含真实密钥的完整内容 |
| `POST /api/apply` | `{ planId, targetIds?, backup? }` 应用计划 |
| `GET /api/backups` / `DELETE /api/backups` | 列出 / 清空备份 |
| `POST /api/backups/:id/restore` | 恢复备份 |
| `GET /api/config` / `PUT /api/config` | 读取 / 保存内部配置文本（JSONC） |
| `POST /api/config/reload` | 从磁盘重新加载内部配置 |
| `PUT /api/preferences` | 保存选区、目标选项与限制 |

`UserError` 带 `status` 与 `code`，由前端 `ApiClient` 转为 `ApiError`；非 `UserError` 返回 500 并记录堆栈。

保留提供商 id：`openai`、`ollama`、`lmstudio`、`amazon-bedrock`、`amazon-bedrock-runtime`、`gcp`；重名时自动追加 `-2`、`-3`… 或 `-custom`。

### 路由与状态补充

- 提供商 id 由 `slugify()` 生成（小写字母数字连字符，≤48 字符）；改名迁移 `credentials.json` 与选区键。
- `normalize_base_url()`：缺协议时本地/私有地址补 `http://`，其余补 `https://`；去掉结尾斜杠；去掉误填的 `/chat/completions`、`/responses`、`/messages`、`/models` 后缀。
- 请求头校验：名称需符合 RFC 7230 token 字符，值必须是 ≤1000 字符的字符串。
- `keyEnv` 必须是合法环境变量名。

## 8. 前端交互细节

- 三页签（`ttk.Notebook`）：`1 模型选择`、`2 导出目标`、`3 预览与应用`；菜单与页签操作都通过 `show_workspace_view()` / `show_targets_view()` / `action_open_preview()` 切换。
- 切换到「预览与应用」时，若尚未生成计划且已有模型与可用目标，会调用 `_auto_preview_if_ready()` 自动生成预览。
- 任何影响计划的修改（勾选模型、目标开关、密钥写法、自定义路径、限制、能力/推理三态、提供商改名/改地址/删除、模型能力保存、恢复备份、清空备份）都会调用 `invalidate_plan()`，丢弃旧计划并返回模型选择页。
- 选区与目标选项保存在 `self.selection` / `self.target_options`，通过防抖 `PUT /api/preferences` 持久化；`apply_server_preferences()` 只接受提供商当前存在且为对话模型的 id。
- 模型表按需增量更新（`_models_row_cache` 比较值、tags、选中态），搜索 150ms 防抖；切换模型仅刷新对应行、目标页脚与侧栏计数。
- 「导出目标」页：目标状态为「未启用 / 待选模型 / 不兼容 / 将写入」；模型表带 `↓` 表示被全局上限截断。
- 「预览与应用」页：左文件树（状态色：new 蓝、update 橙、unchanged 蓝、error 红），右代码区按行着色（新增/删除/块头）；`显示密钥` 调用 reveal 接口后打开 `RevealDialog`；`导出` 使用保存对话框直接写入所选路径（前端本地写文件）。
- 主题：默认使用系统 ttk 主题（Windows `vista`/`winnative`，其他 `aqua`/`clam`），支持 DPI 缩放（`theme.init_scale`、`theme.px`）；Windows 入口调用 `SetProcessDpiAwareness(2)`。
- 对话框按 `Escape` 关闭；提供商对话框按 `Enter` 等同于「测试并获取模型」。

## 9. 环境变量

| 变量 | 作用 |
| --- | --- |
| `AMC_HOME` | 覆盖“用户主目录”，主要用于测试或特殊安装；同时约束所有写入路径 |
| `AMC_DATA_DIR` | 覆盖 ModelPort 数据目录（默认 `~/.modelport`） |
| `XDG_CONFIG_HOME` | 覆盖 OpenCode / MiMo Code / VS Code（Linux）配置根 |
| `MIMOCODE_HOME` | 覆盖 MiMo Code profile 根（全局配置在其 `config/` 下） |
| `PI_CODING_AGENT_DIR` | 覆盖 Pi 的 agent 目录；也作为 OMP 默认 profile 的 agent 目录 |
| `PI_CONFIG_DIR` | 覆盖 OMP 配置根目录名（默认 `.omp`） |
| `OMP_PROFILE` / `PI_PROFILE` | 选择 OMP 命名 profile（`<root>/profiles/<name>/agent/`）；`OMP_PROFILE` 优先；非法或 `default` 回退默认 profile |
| `DSH_HOME` / `DSH_PROFILE` / `DSH_PROFILE_DIR` | DSH 配置根、profile 名或 profile 目录 |
| `ZCODE_PERSONAL_PROVIDER_CONFIG_FILE` | 覆盖 ZCode 个人配置位置（与 ZCode 同名变量一致） |
| `APPDATA` | Windows 下 VS Code 用户配置根（需位于 home 内） |
| `HTTPS_PROXY` / `HTTP_PROXY` | `urllib` 默认读取环境/系统代理配置 |

注意：`config_paths()` 在创建核心时读取一次环境；测试或便携启动前设置才有效。

## 10. 安全模型

- 信任边界为当前操作系统账户；`credentials.json`、备份文件与写入的配置文件在 POSIX 下使用 0600。
- 所有目标路径必须位于 `home` 内；`is_path_inside` 会解析真实路径（含符号链接 / 目录联接）防止逃逸，自定义路径还要匹配允许文件名（如只能写 `cordis.patch.yml`，`validate_config_path`）。
- 生成计划与恢复备份都会再次校验 `is_path_inside`。
- 模型请求仅跟随 `http/https` 重定向；跨域或 HTTPS→HTTP 降级时清除鉴权与自定义请求头，避免密钥泄露。
- 响应预览与错误消息中的密钥会被打码；`reveal` 是显式接口，仅用于用户主动查看/导出。
- 前端不监听端口，不存在本地 HTTP 被局域网访问或跨站请求的攻击面。
- 明文密钥可能出现在 OpenCode/MiMo/Pi/OMP/ZCode 配置、VS Code `requestHeaders`、备份文件与「显示密钥」/「导出」结果中；预览和界面会提醒用户不要提交或公开。VS Code 的明文写法会把密钥写入模型级请求头，可能被 Settings Sync 同步，请谨慎使用。

## 11. 构建与打包

### Windows x64（`build.ps1`）

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

脚本无参数：优先使用项目 `.venv` 中的 Python，否则使用 `python`；需预先安装 PyInstaller（`pip install pyinstaller`）。流程：校验 `PyInstaller`/`tkinter` → PyInstaller `--windowed --name ModelPort` 打包 `modelport/__main__.py`（`--paths <项目根>`、`--add-data modelport/resources;modelport/resources`、`--collect-submodules modelport`）→ 组装 `ModelPort.exe` + `_internal/`（含 `modelport` 包、UI、后端与资源）+ `README.md/LICENSE` → 输出 `dist/ModelPort-portable-win-x64.zip`。

### Linux x64（`build.sh`）

```bash
./build.sh
```

脚本无参数：优先使用 `.venv/bin/python`，否则 `python3`；需预先安装 PyInstaller。产物 `ModelPort` + `_internal/`（含 `modelport` 包与资源）+ `README.md/LICENSE`，输出 `dist/ModelPort-portable-linux-x64.tar.gz`。仅支持 Linux x86_64；PyInstaller 依赖构建机 glibc。

### 运行时查找规则

`Backend.start()` 直接导入 `modelport.api.create_core()`（同一进程内）；模块缺失会抛出带中文说明的 `RuntimeError`。`modelport.resource_path()` 在源码运行时读取 `modelport/resources/`，PyInstaller 运行时读取 `<_MEIPASS>/modelport/resources/`（打包时由 `--add-data` 放入）。

两个平台不能交叉打包；首次构建需要联网安装 PyInstaller（或复用已有 `.venv`）。

## 12. 测试

- 运行：`python -m unittest discover -s tests -p "test_*.py" -v`（或分别运行 `python tests/unit/test_util.py`、`python tests/e2e/test_api.py`）。当前共 77 个用例（33 unit + 44 e2e），全部通过。
- `tests/unit/test_util.py`：纯函数测试——限制解析、URL 归一化、JSONC、diff、配置转换、DSH YAML 块编辑、YAML 解析/序列化、密钥打码、模型命名/过滤、覆盖模式、`merge_headers`、`config_paths`（OMP 与 VS Code 路径）。
- `tests/e2e/test_api.py`：通过 `create_core()` 与临时 `AMC_HOME`/`AMC_DATA_DIR` 走完整流程，覆盖发现/探测、各适配器输出、覆盖项、限制封顶、迁移/编辑、备份恢复、计划过期与陈旧检测、请求头管理、VS Code 适配器等。
- `tests/support/mock_provider.py`：本地 HTTP mock，提供 OpenAI `/v1/models`、`/v1/chat/completions`、`/v1/responses`、Anthropic `/anthropic/v1/models`、`/anthropic/v1/messages`，以及超多模型、异常时间戳、能力声明等分支（鉴权 Key 为 `test-key` / `anthropic-key`）。
- `tests/support/ui_fixture.py`：在 `.tmp/ui-fixture` 生成临时 home/data 与 mock 提供商，打印路径供手动启动桌面界面做视觉检查（通过 `AMC_HOME`/`AMC_DATA_DIR` 指向）。
- 运行环境：Python 3.10+（当前环境 3.14），仅标准库。

### 基准配置一致性验证

纯 Python 迁移前后，使用当前系统内真实配置的副本做了逐字节对比：先留档 `~/.modelport` 与 7 个助手配置文件，运行旧 Node 后端生成计划并应用，保存全部预览内容与写入结果；再用 Python 后端对同一份留档配置副本执行相同流程，比较 `GET /api/state`、`POST /api/plan`（除随机 id/时间戳外）、`reveal` 明文内容、`apply` 结果以及最终 7 个配置文件字节与 `modelport.json`。结果全部一致。

## 13. 已知技术债与注意事项

- `targets.py` 中 ZCode 的 `hint` 仍写「不删除已有条目」，与实际行为（替换未选中的自定义规则、保留官方规则）不一致，描述文案需要同步。
- `contextMode` / `contextIncludesOutput` 字段当前无实际适配器差异；如需支持「输入窗口 vs 总窗口」转换，应在 `resolve_model_limits` 或适配器层实现。
- `includeCosts`（默认 `false`）和 `backupBeforeWrite`（默认 `true`）存在 `state.settings` 中，但前端未暴露开关：计划请求 `includeCosts` 硬编码为 `false`，备份开关由预览页复选框控制并随 `/api/apply` 传递。
- 适配器输出的是纯文本；JSONC 写回通过对象序列化（注释丢失），OMP 通过 YAML 子集重新序列化（注释丢失），DSH 使用局部行编辑（保留注释）。
- ZCode 对未知字段要求严格，适配器刻意不透传已有规则中的未知字段；若 ZCode 更新字段集合需同步 `zcode.py`。
- VS Code 适配器仅管理 `vendor: "customendpoint"` 分组；路径计算依赖 `home` 与 `APPDATA` 的关系，在 `AMC_HOME` 指向非默认目录时需显式提供 `APPDATA` 或使用自定义配置路径。
- Python 实现为逐字节复刻旧 Node 输出，`modelport/core/util.py` 内保留了 `js_json_dumps`、JS 数字/真值/舍入语义等兼容层；修改序列化逻辑时需同步更新单元测试与基准对比。
- 产品范围限制：暂不支持 Codex 与 Claude Code；只支持 OpenAI Chat Completions / OpenAI Responses / Anthropic Messages 三种协议，不直接支持 Google Gemini 原生协议（可经提供 OpenAI 兼容接口的网关接入）；只写入对话模型和用户级配置，不写项目级配置。
- 模型能力不按名称推断，缺少的字段留空，可手动补全；VS Code 必填字段会用保守默认值补齐并提醒。
- 备份与凭据都是本机明文文件，不是加密保险库。

## 14. 外部参考

- OpenCode：[Providers](https://opencode.ai/docs/providers/)、[Migrate from V1](https://opencode.ai/docs/migrate-v1/)、[Models](https://opencode.ai/docs/models/)
- MiMo Code：[配置文件](https://mimo.xiaomi.com/zh/mimocode/config-files)、[模型与提供商](https://mimo.xiaomi.com/zh/mimocode/models-provider)
- Pi 1.7：[Models](https://pi.dev/docs/models)、[Providers](https://pi.dev/docs/providers)、[pi 仓库](https://github.com/earendil-works/pi)
- Oh My Pi：[官网](https://omp.sh)、[仓库](https://github.com/can1357/oh-my-pi)、[模型与提供商配置](https://github.com/can1357/oh-my-pi/blob/main/docs/models.md)
- ZCode：[文档](https://zcode.z.ai)、[配置说明](https://zcode.z.ai/docs/configuration)
- DeepSeek Harness：[仓库](https://github.com/deepseek-ai/deepseek-harness)、`@deepseek-ai/dsh-llm-pi-ai`
- VS Code：[Add model providers and local models](https://code.visualstudio.com/docs/agent-customization/model-providers)、[AI language models in VS Code](https://code.visualstudio.com/docs/copilot/customization/language-models)

## 附录：常见问题（FAQ）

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
