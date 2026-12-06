# 杭州百道定制版 / Hangzhou Baidao customization

本分支 (`baidao-custom-sos`，SOS 版) 为杭州百道定制版 RustDesk 客户端源码，基于
`rustdesk/rustdesk` 官方仓库 fork。

## 1. 中继服务器与端口

服务器常量位于 git 子模块 `libs/hbb_common/src/config.rs`（父仓库通过 submodule
引用 `rustdesk/hbb_common`，锁定 commit `4aa4ed26519b15ede45ca3fa5b955c687b4cd3ae`）。

| 常量 | 值 |
|---|---|
| `RENDEZVOUS_SERVERS` | `["wf.zonespace.dpdns.org:19996"]` |
| `RS_PUB_KEY` | `PZJirHNjsTBQZXeTwYjuWrgaHQnJAzbpBEH+e+mBnkU=` |
| `RENDEZVOUS_PORT` | `19996` |
| `RELAY_PORT` | `19997` |
| `WS_RENDEZVOUS_PORT` | `19998` |
| `WS_RELAY_PORT` | `19999` |

由于 `hbb_common` 是子模块，主仓库无法直接提交该文件；定制以补丁形式存放在
`.github/patches/hbb_common-config.patch`，由 CI 在 checkout 后应用。

## 2. 界面文案

修改文件：`src/lang/cn.rs`（本分支已直接提交定制后的源码）。

| 位置 | 原内容 | 新内容 |
|---|---|---|
| 首页标题 (`Your Desktop`) | 你的桌面 | 杭州百道 SOS版 |
| 副标题 (`desk_tip`) | 你的桌面可以通过下面的 ID 和密码访问。 | 杭州百道欢迎您,本设备可通过下面的 ID 和密码访问。 |
| 安装提示 | …将 RustDesk 安装到系统… | …将杭州百道远程协助安装到系统… |

对应补丁：`.github/patches/rustdesk-baidao-cn.patch`（用于从干净源码复现）。

> 注：上游当前源码中标题实际为 `("Your Desktop", "你的桌面")`，并非“你的桌面 SOS版”。

## 3. 构建方式

推送本分支或手动触发 `Flutter Tag Build` 工作流即可：

```bash
# GitHub Actions 自动完成，产物为 Windows 未签名构建
# 本地等价步骤：
git apply .github/patches/rustdesk-baidao-cn.patch
git apply .github/patches/hbb_common-config.patch
cd flutter && flutter build windows --release
```

`.github/workflows/flutter-build.yml` 的两个 Windows job 已内置
`Apply Hangzhou Baidao customization` 步骤：文案补丁幂等（源码已定制时跳过），
子模块补丁每次构建都应用。

## 4. 说明：本分支为 SOS 被控专用版

**分工**：`baidao-custom`（主定制版）供工程师使用，可主动连接客户；
`baidao-custom-sos`（本分支）供客户/被协助方使用，**只能被控，不能主动连接别人**。

定制差异（相对 `baidao-custom`）：

| 项 | 主定制版 | SOS 被控专用版 |
|---|---|---|
| 首页标题 | 杭州百道欢迎您 | 杭州百道 SOS版 |
| 连接方向 | 双向（可主控、可被控） | 仅入站（incoming-only） |
| 首页 | 左右双栏（含输入对方 ID 的连接面板） | 单栏，只显示本机 ID 与密码 |
| 主动外连 | 允许 | 拒绝（`src/client.rs` 的 `is_incoming_only()` 检查） |
| 被控服务 | 正常启动 | 正常启动（`core_main.rs` 无条件 `start_server`） |
| 设置项 | 完整 | 隐藏主控相关设置 |

**实现位置**：`src/common.rs` 的 `load_custom_client()` 开头写入
`HARD_SETTINGS["conn-type"] = "incoming"`，使
`hbb_common::config::is_incoming_only()` 返回 true。RustDesk 原生支持此模式；
官方 `custom.txt` 需 RustDesk 私钥签名，无法自行生成，故在源码启动时注入。

**复现补丁**：`.github/patches/incoming-only.patch`（上游同步后重新应用）。

**生效时点**：该改动已提交到本分支，但账号 Actions 额度已耗尽、冻结至
2027-01-01 额度重置，因此**当前已交付的 SOS 包仍是双向客户端**。
额度重置后重新编译本分支，产出的包才是被控专用版。

**客户侧使用方式**：解压后直接运行 `rustdesk.exe`，窗口只显示 ID 和密码；
把 ID 告知工程师，工程师用主定制版输入 ID 并填入默认远程密码即可连接。
无需点任何按钮，也无需安装（未安装版受 UAC 限制时可按提示安装）。

## 5. 已交付产物

最新一轮私有仓库重编由 GitHub Actions run `47604847494` 生成（2026-12-06），
三个 Windows 架构均 `success`，产物 6 个包已下载并通过逐项校验，见交付目录
`new-artifacts/` 与 `new-artifacts/verify.txt`：

- `rustdesk-sos-windows-x86_64.zip`（64 位，33.9 MB）
- `rustdesk-sos-windows-x86.zip`（32 位，18.5 MB）
- `rustdesk-sos-windows-aarch64.zip`（ARM64，32.3 MB）

> 注意：这批包编译于「被控专用」改动**之前**，因此仍是双向客户端。
> 被控专用版需等 2027-01-01 额度重置后重新编译。

产物为**未签名**构建，首次运行可能被 Windows SmartScreen 拦截，
选择「更多信息 → 仍要运行」即可。

## 6. 备注

如需让 `hbb_common` 的定制也以源码形式固化（而非构建时补丁），需另外 fork
`rustdesk/hbb_common`、修改其 `src/config.rs`，并调整本仓库 `.gitmodules` 与
submodule gitlink 指向该 fork。

## 7. 默认远程密码

定制版在**首次启动且从未设置过永久密码**时，会自动写入一个默认远程密码：

| 项目 | 值 |
|---|---|
| 默认远程密码 | `Rectrl#1109` |

实现方式：`src/server.rs` 的 `start_server()` 在 `is_server` 为真时调用
`ensure_default_permanent_password()`，通过 `Config::has_permanent_password()`
判断是否已存在密码；仅在不存在时调用 `Config::set_permanent_password()` 写入。

行为说明：

- 只在密码为空时写入，用户之后自行修改的密码不会被覆盖
- 密码以 RustDesk 自身的加盐哈希格式存储，不是明文
- 与 `baidao-custom` / `baidao-custom-sos` 无关，两个分支使用同一个默认密码
- 若客户端此前已设置过密码，升级后仍保留原密码

对应补丁：`.github/patches/default-password.patch`（用于从干净源码复现）。
