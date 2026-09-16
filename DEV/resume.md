# 本地会话恢复

## 行为

- 本地 Resume picker、按名称恢复和 `--last` 可发现不同 Provider、登录方式创建的历史。
- 历史 Provider 与当前 Provider 不同时，使用当前配置的 Provider、模型和 Reasoning 继续旧聊天，包含显式 `-m` 的情况。
- 从界面内的 `/resume`、历史列表或任务列表打开未加载的本地会话时，同样执行跨 Provider 恢复。例如切换到 `OpenAI` 后，即使已移除 `cpa` 定义，也可继续原会话。切换时只覆盖 Provider、模型和 Reasoning，保留上游的目录选择和权限恢复规则。
- 同 Provider 沿用上游恢复优先级：保留历史模型，显式模型参数可以覆盖。历史模型不可用时，用 `resume <id> -m <可用模型>` 或恢复后 `/model` 切换。
- 远程、Cloud、Fork、侧聊天和已加载会话重连的 Provider、模型选择沿用上游规则。
- 不改写历史文件或持久化 Provider 配置；读取失败时保留错误。
- Resume、Fork 和分页子会话恢复后重放已有 token usage；不加载历史正文的路径也保留用量恢复。发生回退后，App Server 在收到下一条有效用量前阻止重连重放旧快照。旧格式历史逆序查找用量时也在回退处停止。界面用量归属与百分比规则见 [ui.md](ui.md)。

模型与 Reasoning 的显式覆盖使用上游独立字段：同 Provider 只指定模型时不覆盖历史 Reasoning，只指定 Reasoning 时不覆盖历史模型；跨 Provider 才同时使用当前配置的两个值。

## 实现

| 位置 | 职责 |
|---|---|
| `tui/src/app_server_session/resume_provider.rs` | 为本地启动恢复和界面内切换（`Navigate`）解析当前目标 Provider |
| `tui/src/app_server_session/rollout_history.rs` | 保留维护锁和 unread 清除顺序，复用锁后的单次元数据读取判断跨 Provider，并明确写入请求 |
| `tui/src/resume_picker.rs`、`tui/src/lib.rs` | 仅本地 Resume 关闭 `current_account_only`；列表 Provider 查询复用上游 `ProviderFilter::All` |
| `app-server/src/resume_provider.rs` | 本地服务允许显式覆盖到当前有效 Provider |
| `app-server/src/config_manager.rs` | 调用策略后完整执行上游配置和组织策略校验 |
| `core/src/session/restored_token_usage.rs` | 从分页会话已加载的 rollout 中恢复最新用量及其所属 turn，复用 turn 生命周期和压缩后保留的 `TurnContext` |
| `app-server/src/request_processors/token_usage_replay.rs` | 连接恢复时重放运行时保留的用量和 turn ID。分页会话归属不明时保持未知；旧格式会话继续沿用原有历史重建 |
| `app-server/src/request_processors/thread_processor.rs`、`thread_lifecycle.rs` | 保持响应先于用量通知的顺序，接回冷恢复、已加载会话和派生会话的用量重放 |

表中路径均相对 `codex-rs/`。App Server 的本地策略只在进程内服务和本地 managed daemon 开启；独立 stdio、WebSocket 服务保持上游策略。

Provider 查询的空数组表示全部，省略则使用服务端默认值。跨 Provider 请求必须明确写目标 Provider，才能使用当前模型和 Reasoning 而不回填历史设置。

## 维护边界

账户、后端归属和组织策略检查继续生效。本地切换 Provider 时，历史和目标 Provider 都必须符合组织策略。普通本地配置可移除已经停用的历史 Provider 定义。启用上游跨账户恢复检查后，不符合条件的历史仍可能只能查看。

上游修改 Provider 查询语义、`thread/read` 元数据或恢复优先级时，检查上述接线。列表分页、范围、搜索、预览、归档和权限流程继续复用上游。
