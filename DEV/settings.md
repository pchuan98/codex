# Codex 启动设置

## 从哪里开始

源码运行、Windows 入口 [codex.cmd](codex.cmd) 和 Linux 入口 [codex.sh](codex.sh) 共用 [launcher.py](launcher.py) 和 [launcher_config.py](launcher_config.py)，仅使用 Python 3.11+ 标准库。配置入口统一为 `codex set`，保留已有的 `cpa.toml`。无需重新录入已保存的密钥。

| 操作 | 源码目录下 | Siph 安装后 |
| --- | --- | --- |
| 进入交互界面 | `just run` | `codex` |
| 选择历史会话 | `just run resume` | `codex resume` |
| 查看配置用法 | `just run set --help` | `codex set --help` |
| 查看 Siph 包版本 | `just run set --version` | `codex set --version` |
| 查看原生 Codex 版本 | `just run --version` | `codex --version` |

`codex --version` 显示原生程序的上游版本。源码下 `just run set --version` 根据本地版本号最高的上游 alpha 标签和 [siph.toml](siph.toml) 的同系列补丁号显示预计包版本。安装后 `codex set --version` 直接读取包内的 `manifest.json`，无需 Git。详见[版本说明](package.md#两个版本分别由谁管理)。

`set` 是启动器保留的第一个参数。其余命令交给 Codex 处理。想把单独的 `set` 当作提示词时用 `codex -- set`。配置命令不启动 Codex，也不需要编译。顶层帮助和版本查询无需密钥。

## Provider

启用 CPA Provider 时注入以下配置：

```toml
model_provider = "OpenAI"
experimental_realtime_ws_base_url = "https://cpr.pchuan.top/v1"

[model_providers.OpenAI]
name = "OpenAI"
base_url = "https://codex.pchuan.top/v1"
model_catalog_url = "https://cpr.pchuan.top/v1/models"
env_key = "CPA_API_KEY"
wire_api = "responses"
supports_websockets = true
requires_openai_auth = false

[model_providers.OpenAI.capabilities]
remote_compaction = "v2"

[model_providers.OpenAI.http_headers]
X-OpenAI-Actor-Authorization = "proxy-managed"

[features]
async_compaction = true
```

Provider ID 区分大小写。启动器用自定义的 `OpenAI`，上游内置 ID 为 `openai`。旧的 `[model_providers.cpa]` 仅适用于旧 ID。若有额外的个人 Provider 设置，请放在 `[model_providers.OpenAI]` 下。启动器仅在本次运行中覆盖上述同名字段，不改写个人配置。普通本地 `codex resume` 可按[跨 Provider 恢复规则](resume.md)继续旧的 `cpa` 会话。

启动器通过内部参数 `--cpa-provider` 选择默认 Provider，其他字段继续用 `-c` 注入。原生 CLI 先识别用户显式传入的配置，再补充默认 Provider。正常启动不会出现 `model_provider` 弃用提示。手动传入 `-c model_provider=...` 时仍以手动设置为准，并保留上游提示。直接启动 App Server 时，显式 `--model-provider` 也优先于启动器默认值。请配套更新启动器和原生程序。

推理和原生图片生成继续使用 `codex.pchuan.top`。模型目录和实时语音控制使用 `cpr.pchuan.top`，模型目录请求会携带 Provider 凭据。目录接口需返回 Codex 模型元数据。启动器不固定模型，未设置 `context_window` 时使用模型窗口，手动设置后以该值为准。

异步压缩默认开启，实际触发仍受上游自动压缩条件约束。可用 `codex --disable async_compaction` 临时关闭。关闭 CPA Provider 后，启动器不再注入上述配置。

原生图片工具使用独立的 `/v1/images/generations` 和 `/v1/images/edits` 接口。客户端会检查功能开关、账户、模型图片输入能力和 Provider 认证方式。代理还需支持相应接口及图片模型，普通对话成功无法确认图片服务可用。

## 启动耗时

内嵌 App Server 使用显式 `model_catalog_url` 时，首次 `model/list` 负责按需加载目录。后台维护任务等待一个正常刷新周期（270 秒）再开始，避免抢先持有目录锁。独立服务、托管 daemon 和未指定目录地址的 Provider 沿用上游调度。

本地模型缓存有效期为 300 秒。缓存过期、客户端版本或身份不匹配时仍需联网。多个版本共用同一 `CODEX_HOME` 时可能相互覆盖 `models_cache.json`，可核对文件中的 `client_version` 和 `fetched_at`。仍由上游处理组织策略、认证失败和缓存失效。

启动时列出 Hooks 只读取相关插件声明，仍逐文件计算信任校验所需的内容指纹。`DEV` 在 Windows 和 Linux 的 Debug 构建中单独为 `sha2` 开启编译优化。新建内嵌会话时，初始工作目录未变就复用后台强制刷新的 Skills 列表。切换目录、显式刷新和 Skills 变更通知仍会触发查询。

查看 `<CODEX_HOME>/log/tui/` 下最近的日志，搜索 `tui startup`。配置日志中的 `draft_ms` 表示进入启动流程到临时编辑器初始化完成。连接、模型目录、Hooks 和线程各有自己的 `duration_ms`，并行阶段不可相加。`initial frame scheduled` 从预加载阶段计时。`input ready` 从 TUI 启动作用域开始计时，表示首次通过提交条件；提前按 Enter 时，`queued_ms` 记录这次确认等待的时间。时间不含构建、外层启动器和模型首次回复，交互式选择或登录会计入等待。

## 配置

配置文件为 `<CODEX_HOME>/cpa.toml`，默认 `~/.codex/cpa.toml`：

```toml
provider_enabled = true
yolo_enabled = true
context_window = 256000
disabled_features = ["content_item_kinds"]
```

未设置时，Provider 和自动 `--yolo` 默认开启，上下文窗口与禁用列表使用 Codex 默认值。自动 `--yolo` 会跳过 Codex 的审批和沙箱限制。需要使用 Codex 常规审批设置时，首次启动前执行 `codex set yolo false`。

`CPA_API_KEY` 环境变量优先于配置中的 `api_key`。建议用 `codex set api-key` 在终端隐藏输入，避免把密钥写进命令历史。该命令将密钥保存到个人配置文件，POSIX 上使用 `0600` 权限。不要把个人配置放进分发包。

| 命令 | 用途 |
|---|---|
| `codex set api-key` | 隐藏输入并保存密钥 |
| `codex set provider true` / `false` | 开关 CPA Provider |
| `codex set yolo true` / `false` | 开关自动追加 `--yolo` |
| `codex set context 256k` | 设置上下文窗口，最大 872k，执行 `codex set context` 恢复默认 |
| `codex set show` | 查看配置，密钥脱敏 |
| `codex set path` | 查看配置路径 |

显式传入 `--yolo` 或 `--dangerously-bypass-approvals-and-sandbox` 时不重复追加，判断仅检查 `--` 之前的参数。启动器默认追加 `--no-daemon`，显式 `--remote` 时保留远程连接行为。遥测和日志通过 Codex 的 `config.toml` 配置，启动器不注入关闭参数。跨 Provider 恢复见 [resume.md](resume.md)。

## 持久化禁用功能

```cmd
codex set disable add content_item_kinds
codex set disable remove content_item_kinds
codex set disable list
codex set disable clear
```

禁用列表在启动时转换为 `--disable <FEATURE>`；可一次添加或删除多个名称。显式传入 `--enable <FEATURE>` 可临时覆盖，不修改已保存配置。`--` 后的参数不参与覆盖判断。

若服务端拒绝 `content_item_metadata`，可禁用 `content_item_kinds` 绕过；该开关同时关闭内容分类和来源元数据，保留消息正文。服务端兼容后移除对应禁用项。
