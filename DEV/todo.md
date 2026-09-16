# 上游同步

先读 [README.md](README.md)、[resume.md](resume.md)、[ui.md](ui.md) 和 [settings.md](settings.md)，确认当前定制范围。

1. 检查远端、分支和工作区，保留用户未提交的修改，为 `dev` 创建备份分支。
2. 执行 `git fetch upstream --tags`，检查主线、发布分支与标签的变化。
3. 切换到 `main`，执行 `git merge --ff-only upstream/main`，再切回 `dev` 执行 `git rebase main`。
4. 冲突保留上游新结构，再接回文档列出的定制行为；上游接口变化时重新审核正确性和更低耦合方案。即使没有冲突，也复查本地 Resume 的账户过滤与维护锁顺序、metadata-only 用量重放、按 thread 保存的最新用量及回退失效、context 实际比例与等待状态、side 启动通知暂存、fullscreen 按键惰性上下文计算及 MCP 状态栏异步入口；定制代码继续复用上游布局、模型和 token usage 接口。
5. 静态检查：`git diff --check main..dev --`、`git ls-files -u`、`git status --porcelain`、`git merge-base --is-ancestor main dev`，并用 `git range-diff` 比较 rebase 前后的定制提交。
6. 按改动范围选择最小验证：TUI 使用 `cargo check --locked -p codex-tui --lib`；App Server 使用 `cargo check --locked -p codex-app-server --lib`，均在 `codex-rs` 目录执行。遵守 README 的测试和格式化限制。
7. 仅在用户要求推送时，确认结果后执行 `git push --force-with-lease origin dev`。

复查跨 Provider 恢复时，分别追踪命令行 `codex resume` 和界面内 `/resume`（`Navigate`）的请求。旧 Provider 定义已移除时，两条路径都应允许用当前 Provider 继续未加载的本地会话，并保留组织策略校验。

复查启动时，确认显式目录的首次按需加载、周期刷新、插件 Hooks 校验和同目录 Skills 预取仍按 [启动耗时](settings.md#启动耗时) 工作。复查 [文件搜索](ui.md#文件搜索) 时，核对紧凑路径在截取结果前的排序，以及异步文件结果返回后 `@` 弹窗的默认选中项。

结果只在对话中汇报，不创建 `upstream*.md` 或逐次同步报告。说明主要上游变化、冲突处理、定制兼容性和验证结果。

在 `DEV` 下使用 `just build` 和 `just run` 开发，使用 `just pack [版本号]` 打包 Debug 版。手动指定的包版本只对本次打包及其发布生效。Codex 与 Code Mode host 必须同时构建、同目录分发。同步后确认 [构建脚本](scripts/build.py) 仍能读取上游 V8 版本及校验信息，两个原生程序名称仍与 [启动器](launcher.py) 一致。

同步上游后，`just pack` 用本地版本号最高的上游 alpha 标签确定原生版本，去掉预发布后缀得到 Siph 包版本。核对两个 Python 文件、两个原生程序及两个平台入口 `codex.cmd` 和 `codex.sh`，详见[构建和分发](package.md)。仅在明确要求发布 Siph 包时执行 `just push [版本号]`。已打好包时可直接指定本次发布版本，无需修改 [siph.toml](siph.toml)。同步上游和 Git 推送均不自动发布。
