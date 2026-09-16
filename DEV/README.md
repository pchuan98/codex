# Codex 定制版

本 fork 保留上游目录结构，定制 CPA 启动、跨 Provider 恢复和 TUI 状态栏。Python 负责构建调度、启动和设置管理，Rust 编译 Codex 与 Code Mode host，Siph 分发整套工具。包名和安装后的命令名均为 `codex`。

## 从源码开始

开发机准备 Python 3.11+ 和 Just。Windows x64 使用 MSVC Rust 工具链，Linux x64 和 ARM64 使用同架构 Docker 环境。打包和安装另需 Siph 1.1.2 或更新版本。以下命令从 Windows CMD 执行。

```cmd
cd /d D:\.codex\codex\DEV
just build
just run --version
```

[justfile](justfile) 统一使用 Debug 构建。`just pack` 用本地版本号最高的上游 alpha 标签确定原生版本和 Siph 包版本。例如 `rust-v0.180.0-alpha.2` 对应原生版本 `0.180.0-alpha.2` 和包版本 `0.180.0`。构建和打包不查询 Siph 仓库。

| 命令 | 行为 |
| --- | --- |
| `just build` | 编译两个程序，一起复制到 `DEV/native/`，供本地运行和打包 |
| `just run [参数...]` | 增量编译后通过 Python 启动器运行，直接使用 Cargo 输出。传入 `set` 时只管理配置，跳过编译 |
| `just pack [版本号]` | 编译并暂存两个 Debug 程序，生成当前平台的 Siph 包到 `DEV/dist/debug/`，例如 `just pack 0.180.1` |
| `just push [版本号]` | 向 Siph 默认仓库发布当前平台已打好的包，省略版本号时使用原包版本 |

例如 `just run set --help`、`just run set api-key`、`just run resume`、`just run -C "D:\项目目录"`。开发运行的默认目录是 `DEV`。安装后直接使用 `codex`，工作目录跟随调用方。

## 打包和发布

同步上游标签后，包版本会自动跟随。用 `just run set --version` 查看预计包版本，确认已登录目标默认仓库（`siph registry list`），再在 `DEV` 下依次运行以下命令。只需本地包时执行第一条即可。

```cmd
just pack
just push
```

直接运行 `just pack 0.180.1` 可指定本次包版本，随后 `just push` 发布该版本。原生程序版本不变，下次无参数打包恢复自动版本。打包时显示逐文件压缩进度，完成后显示最终路径、用时和压缩前后大小。

如果包已经打好，但原版本已被不同内容占用，可直接执行 `just push 0.180.1`。指定版本只对本次发布生效，无需重新编译或打包，原包和 [siph.toml](siph.toml) 保持不变。发布中断时用相同命令重试，保留指定的版本号。详见[版本和打包规则](package.md#两个版本分别由谁管理)。

## 在本机试装

完成 `just build` 后，Windows 下执行 `.\codex.cmd --version`，Linux 下执行 `sh ./codex.sh --version`。两个入口都直接运行暂存的程序，不会触发编译。

完成 `just pack` 后可离线试装。若已安装仓库版 Codex，请用独立的 `SIPH_HOME` 试装，避免命令冲突。以下示例在新的 Windows CMD 窗口执行，关闭窗口后恢复原环境。包路径以本次打包输出为准。

```cmd
cd /d D:\.codex\codex\DEV
set "SIPH_HOME=%TEMP%\codex-siph-%RANDOM%-%RANDOM%"
siph install .\dist\debug\codex-0.180.0-windows-x86_64.siph
siph list
cd /d "%USERPROFILE%"
"%SIPH_HOME%\bin\codex.exe" --version
"%SIPH_HOME%\bin\codex.exe" set --version
```

试装数据保留在临时目录。日常使用时，在默认环境的 `DEV` 目录之外检查 `where codex` 的第一项，避免当前目录的 `codex.cmd` 抢先匹配。如果旧启动器排在前面，本窗口可执行 `set "PATH=%USERPROFILE%\.siph\bin;%PATH%"`，再用 `where codex` 核对，正常时第一项为 `%USERPROFILE%\.siph\bin\codex.exe`。首次配置、打包规则和仓库发布见 [启动设置](settings.md) 与 [构建和分发](package.md)。

## 当前功能

- Windows 入口为 `codex.cmd`，Linux 入口为 `codex.sh`。两者共用 Python 启动逻辑，沿用原来的 `cpa.toml`。
- 会话恢复：本地历史跨 Provider、登录方式可见；跨 Provider 恢复使用当前 Provider、模型和 Reasoning，同 Provider 保留上游恢复优先级。
- TUI：输入区透明背景、固定状态栏、工作区 Git 统计、估算输出速度和实际 context 占用比例。
- 输入与复制：减少 fullscreen 按键分发中的重复扫描，隐藏 transcript 复制成功提示，保留进行中和失败反馈。
- 文件引用：`@` 搜索优先显示文件系统结果，输入 `@devtodomd` 可以直接选择 `DEV/todo.md`。见 [文件搜索](ui.md#文件搜索)。
- 启动：内嵌服务优先复用显式模型目录的有效缓存，按需加载插件 Hooks，复用同目录首次 Skills 查询。见 [启动耗时](settings.md#启动耗时)。
- 用量恢复：resume、fork 和 side 重放已有用量；每个会话独立保留最新状态，切换窗格不依赖历史事件缓冲区。

图片粘贴继续使用上游处理路径。未聚焦侧栏复用上游保留的实时会话视图，包括 reasoning 和工具进度。本机 Windows Terminal 设置不属于 fork 的分发内容。

## 约束

- 不新增或修改测试、快照；禁止测试、formatter 和 snapshot 命令，包括 `cargo test`、nextest、`cargo fmt`、`rustfmt`、`cargo insta`。
- 只使用 `DEV/justfile` 的 `build`、`run`、`pack`、`push` 入口及静态检查。分发由 Siph 负责，发布前先确认目标仓库和版本。
- Rust 验证限于相关 crate 的最小范围 `cargo check` 或文档允许的 `cargo build`。
- 功能变更同步更新对应说明；定制逻辑优先放独立文件，减少上游接线。
- 同步上游使用 rebase，流程见 [todo.md](todo.md)。

## 说明

- [package.md](package.md)：构建、产物和发布。
- [settings.md](settings.md)：CPA 地址、密钥及启动设置。
- [resume.md](resume.md)：跨 Provider 恢复规则与实现位置。
- [ui.md](ui.md)：输入区和固定状态栏。

`upstream` 为 `https://github.com/openai/codex.git`，`origin` 为 `https://github.com/pchuan98/codex.git`。本地 `main` 跟踪 `upstream/main`，定制提交保留在 `dev`，不使用 `origin/main` 作为上游基线。
