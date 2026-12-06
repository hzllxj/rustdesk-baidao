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

## 4. 说明：本分支为 SOS 版

与 `baidao-custom` 相比，仅首页标题不同（`杭州百道 SOS版`），
服务器、公钥、端口、副标题、安装提示完全一致。

## 5. 已交付产物

GitHub Actions run `47519069012` 生成并已验证（二进制内含新服务器、新公钥与
定制文案，旧服务器 `rs-ny.rustdesk.com` 已不存在）：

- `rustdesk-unsigned-windows-x86_64.zip`
- `rustdesk-unsigned-windows-x86.zip`
- `rustdesk-unsigned-windows-aarch64.zip`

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
