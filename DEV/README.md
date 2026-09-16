# 开发入口

本 fork 保留上游目录结构，定制 CPA 启动、跨 Provider 恢复和 TUI 状态栏。

## 当前功能

- CPA：统一 npm 与开发启动入口，管理密钥、上下文窗口和禁用功能；同时构建、分发 Codex 与 Code Mode host。
- 会话恢复：本地历史跨 Provider、登录方式可见；跨 Provider 恢复使用当前 Provider、模型和 Reasoning，同 Provider 保留上游恢复优先级。
- TUI：输入区透明背景、固定状态栏、工作区 Git 统计、估算输出速度和实际 context 占用比例。
- 输入与复制：减少 fullscreen 按键分发中的重复扫描，隐藏 transcript 复制成功提示，保留进行中和失败反馈。
- 用量恢复：resume、fork 和 side 重放已有用量；每个会话独立保留最新状态，切换窗格不依赖历史事件缓冲区。

图片粘贴继续使用上游处理路径。未聚焦侧栏复用上游保留的实时会话视图，包括 reasoning 和工具进度。本机 Windows Terminal 设置不属于 fork 的分发内容。

## 约束

- 不新增或修改测试、快照；禁止测试、formatter 和 snapshot 命令，包括 `cargo test`、nextest、`cargo fmt`、`rustfmt`、`cargo insta`。
- 只使用 `DEV/justfile` 的 run、pack、publish 入口及静态检查，不运行其他 just 命令。
- Rust 验证限于相关 crate 的最小范围 `cargo check` 或文档允许的 `cargo build`。
- 功能变更同步更新对应说明；定制逻辑优先放独立文件，减少上游接线。
- 同步上游使用 rebase，流程见 [todo.md](todo.md)。

## 常用命令

需要 PowerShell 7.4+、Node/npm 和 just。Windows 使用本机 MSVC Rust 工具链；Linux 使用同架构 Docker 构建环境。在 `DEV` 目录执行：

| 命令 | 用途 |
|---|---|
| `just run [Codex 参数...]` | 编译 Debug Codex 和 Code Mode host，通过 CPA 启动 |
| `just pack` | 打包本机 Debug 版本 |
| `just pack --release` | 打包本机 Release 版本 |
| `just publish npm` | 发布当前打包结果到 npm |
| `just publish gitea` | 发布当前打包结果到 Gitea |

例如 `just run resume <id>`、`just run -C <目录>`。运行目录为 `DEV`；`tui_workspace` 已由上游稳定默认启用，无需额外传入 `--enable`。

## 说明

- [package.md](package.md)：构建、产物和发布。
- [cpa.md](cpa.md)：CPA 地址、密钥及启动设置。
- [resume.md](resume.md)：跨 Provider 恢复规则与实现位置。
- [ui.md](ui.md)：输入区和固定状态栏。

`upstream` 为 `https://github.com/openai/codex.git`，`origin` 为 `https://github.com/pchuan98/codex.git`。本地 `main` 跟踪 `upstream/main`，定制提交保留在 `dev`，不使用 `origin/main` 作为上游基线。
