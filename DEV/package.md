# 构建和分发 Codex

所有命令在 `DEV` 下执行。准备好 Python 3.11+、Just、Siph 1.1.2 或更新版本和本机编译环境后，用 `just pack` 生成 Debug 包。需要发布时再执行 `just push`。第一次安装可按 [README](README.md) 从构建走到本地试装。

## 哪些修改需要重新编译

| 变化 | 下一步 |
| --- | --- |
| 只需要本机原生程序 | `just build` 同时编译并暂存两个 Debug 程序 |
| 修改 Rust、启动脚本或入口配置 | `just pack` 增量编译、暂存并打包，无需提前执行 `just build` |
| 指定本次本地包版本 | `just pack 0.180.1` 生成 0.180.1 的包，后续直接用 `just push` 发布 |
| 使用原包版本发布 | `just push` 发布上一次成功打好的本地包 |
| 已打好包，只想指定本次发布版本 | `just push 0.180.1` 复用现有包，上传中断时用同一条命令重试 |
| 只调整个人密钥、Provider 或窗口大小 | 运行 `codex set` 相应命令，个人配置与安装包分开保存 |
| 只想从源码启动 | `just run` 自动增量编译，直接运行 Cargo 输出，不会刷新打包目录 |

`just build` 调用 [scripts/build.py](scripts/build.py)，优先使用 `CARGO_TARGET_DIR`，未设置时使用 `codex-rs/target`。两个程序都生成后才更新 `DEV/native/`。这个目录由构建脚本管理，不要放其他文件。

- Windows x64 使用 `codex-rs/rust-toolchain.toml` 指定的 Rust 和 MSVC，产物在 `debug/`。脚本读取工作区固定的 V8 版本，检查本地绑定和本地压缩库的 SHA-256。缺少绑定时下载，缺少本地压缩库时沿用 `RUSTY_V8_ARCHIVE` 或配置上游制品地址。
- Linux x64、ARM64 使用 [Docker 构建脚本](scripts/linux/build.sh)，在同架构机器生成静态 musl 程序。默认编译并行度为 2，可设置 `CARGO_BUILD_JOBS`。产物在 `<架构>-unknown-linux-musl/debug/`，构建后检查 ELF 动态依赖。
- 复用本 fork 既有 SQL 迁移换行约定，Windows 使用 CRLF，Linux 使用 LF，避免改变已有数据库识别的迁移校验值。

## 两个版本分别由谁管理

| 版本 | 来源 | 查看命令 |
| --- | --- | --- |
| Codex 和 Code Mode host | [版本脚本](scripts/versioning.py) 取本地版本号最高的上游 alpha 标签，去掉 `rust-v` 前缀 | `codex --version` |
| Siph 包 | 默认去掉同一标签的 `-alpha.*` 后缀，同系列可在 [siph.toml](siph.toml) 中提高补丁号 | 打包前用 `just run set --version`，安装后用 `codex set --version` 或 `siph list` |

Git 按版本号的数字段降序排列标签，脚本取第一个符合 `rust-vX.Y.Z-alpha.N` 或多段 alpha 编号的标签。例如 `0.180.0-alpha.2` 优先于后来补发的 `0.179.0-alpha.5.1`，同系列中 `alpha.10` 优先于 `alpha.9`。原生版本保留完整的 `0.180.0-alpha.2`，默认 Siph 包版本为 `0.180.0`。包中仍是当前源码构建的 Debug 程序。

`just build`、`just run` 和 `just pack` 编译当前源码，不切换分支。同步上游时用 `git fetch upstream --tags` 更新标签。编译时脚本临时将上游版本注入 Rust 工作区及对应的本地锁文件条目，使用 `cargo build --locked`，结束后恢复原内容。日期、历史打包次数和仓库里的版本都不参与原生版本计算。

`just pack 0.180.1` 直接指定本次 Siph 包版本，格式为 `主版本.次版本.补丁号`。打包记录会额外保存指定版本，供 `just push` 定位原包。原生版本仍跟随上游 alpha 标签。下次无参数打包恢复自动计算。

`just pack` 只在 `siph pack` 执行期间临时写入包版本，结束后恢复 `siph.toml`。直接运行 `siph pack` 只会读取文件里的版本。需要持续提高自动版本的补丁号时，可修改 `[package].version`。只有主、次版本一致且补丁号更高时才采用该值，切换到 `0.181.0-alpha.1` 后会自动打成 `0.181.0`。

若已打好 `0.180.0`，只需以 `0.180.1` 发布，直接执行 `just push 0.180.1`。参数使用 `主版本.次版本.补丁号` 格式。脚本校验原包清单后，在临时目录中仅调整清单的版本，优先用硬链接复用已压缩的文件，文件系统不支持时复制。发布结束后清理临时目录，保留原包、打包记录和 `siph.toml`。这次发布的安装包中 `codex set --version` 显示 `0.180.1`，`codex --version` 仍显示原生版本。下次无参数执行 `just push` 仍使用原包的 `0.180.0`。

若强制关闭终端导致临时修改残留，下次构建会检查 `DEV/.codex-restore/` 里的恢复记录。只有文件仍与临时版本完全一致时才会自动恢复。如果期间有人修改了文件，脚本会停止并提示人工核对。恢复记录的第一行是临时版本的 SHA-256，后续内容是原文件。

## Debug 包的内容

`just pack` 调用 `siph pack` 生成临时包，核对包名、版本、平台、入口和文件清单后，放入 `dist/debug/`。重复打包只替换该目录下同版本、同平台的包，保留其他版本以及 `dist/` 下手动创建的包。以 Windows x64 为例：

```text
dist/debug/codex-0.180.0-windows-x86_64.siph/
├── manifest.json
└── files/
    ├── launcher.py
    ├── launcher_config.py
    ├── codex.cmd
    ├── codex.sh
    └── native/
        ├── codex.exe
        └── codex-code-mode-host.exe
```

在交互终端中，`just pack` 直接展示 Siph 的压缩进度。完成后显示包目录、打包耗时、原始大小、存储大小和节省比例。打包耗时从暂存完成后开始计算。非交互环境下显示逐行日志。

`files/` 中的文件名保留原样，内容可能已压缩。Siph 根据文件头为 x86/x64 程序启用 LZMA2 + BCJ2，其他文件使用 LZMA2 或原样存储。清单里的 `size` 和 `sha256` 描述原始文件，`blob` 记录存储编码、大小及校验值。请先用 `siph install` 解包，不能直接运行离线包内的入口。

配置中的 `native/codex*` 同时匹配有和没有 `.exe` 后缀的程序。两个平台共用文件清单，包含 `codex.cmd`、`codex.sh`、两个 Python 文件和两个对应平台的原生程序。确认文件清单不包含个人配置、编译缓存、调试符号或凭据。安装端需要 Siph、Python 3.11+ 和适用平台的包，Linux 还需要 PATH 中有 `sh`。

包里有原生程序，Windows 和 Linux 分别在对应机器构建。同一个 Siph 包版本可以分别发布。打包、仓库和安装端都要使用支持新脚本入口的 Siph。不要使用 `--target any`。

## 各平台如何启动

[siph.toml](siph.toml) 中的两个平台配置共用命令名 `codex`。Siph 打包时按目标平台选择一项写入 `manifest.json`。

| 平台 | 包内命令入口 | 启动顺序 |
| --- | --- | --- |
| Windows | `codex.cmd` | Siph → `codex.cmd` → Python → `launcher.py` |
| Linux | `codex.sh` | Siph → `sh codex.sh` → Python 3 → `launcher.py` |

- [codex.sh](codex.sh) 由 `sh` 读取，无需额外设置执行权限。完成 `just build` 后，在 `DEV` 下可以运行 `sh ./codex.sh --version`。脚本通过自身路径定位启动器，保留调用方工作目录和参数。
- [codex.cmd](codex.cmd) 用自身所在目录定位 `launcher.py`。完成 `just build` 后，在 `DEV` 下可以直接运行 `.\codex.cmd --version`。它不会修改当前目录，进入 Python 后显式启动同目录下的 `native/codex.exe`，避免递归调用 PATH 中的同名命令。
- `siph install` 后由 Siph 注册 `%USERPROFILE%\.siph\bin\codex.exe`，启动包内的 `codex.cmd`。切换到其他目录后执行 `where codex` 核对顺序，日常直接使用 `codex`、`codex resume` 和 `codex set --help`。批处理的参数遵循 CMD 引号规则，复杂的多行提示可通过标准输入传给 `codex exec -`。

## 试装和发布

1. 已安装仓库版时先按 [README](README.md#在本机试装) 设置独立的 `SIPH_HOME`。使用 `siph install .\dist\debug\codex-0.180.0-windows-x86_64.siph`。实际路径以 `just pack` 输出为准。用 `siph list` 确认 `~local/codex` 已激活。
2. 用 `siph registry list` 确认默认仓库和登录状态。执行 `just push` 会立即调用 `siph publish <包目录>`。Siph 校验存储对象和解压后的文件，只上传缺失的对象。打包后对源码或 `native/` 的修改不会进入这次发布。
3. 以名为 `team` 的仓库为例，执行 `siph install team/codex` 安装最新稳定包。若已有本地试装版本，先确认可以删除该来源的全部试装版本，再用 `siph uninstall ~local/codex` 解除命令冲突。
4. 发布 `0.180.1` 后，用 `siph update team/codex` 升级。每个包在本机只保留一个版本。需要回退时，执行 `siph install team/codex@0.180.0` 从仓库重新安装指定版本。离线试装时可重新安装保留的旧包目录。

`just pack` 开始时会清除当前平台的打包记录，成功后将包清单的 SHA-256 和上游标签写入 `dist/debug/.<平台>.sha256`。`just push` 使用记录里的标签，打包后获取新标签不会改变待发包。打包失败、记录缺少标签、补丁版本不匹配或清单变化时，推送会停止。重新执行 `just pack` 即可更新记录。

同一平台已发布的版本不可覆盖。清单相同时可用原发布命令补传。清单不同时，用 `just push <新版本号>` 选择尚未使用的版本。
