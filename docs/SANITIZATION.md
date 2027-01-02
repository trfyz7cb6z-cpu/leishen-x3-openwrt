# 脱敏说明（SANITIZATION）

本仓库从内部工作区导出时做了统一脱敏（**2027-01-02 起已删除含旧历史提交的旧仓库；本仓库为重新发布的单提交、单分支快照**）。任何导出都在脱敏后跑敏感正则门禁（大小写不敏感），并额外检查工具脚本里的 32–64 位十六进制常量未被脱敏替换破坏。

## 占位规则

| 类别 | 占位值 |
|---|---|
| X3 br0/eth0 MAC | `f0:11:22:33:44:50` |
| X3 LAN MAC（lan1..4） | `f0:11:22:33:44:50` / `:51` / `:52` / `:53` |
| X3 WiFi BSSID（2.4G / 5G 主/访客） | `f0:11:22:33:44:60` / `:68`（访客 `:61/:62/:63`） |
| 原厂后门 key | `F01122334450`（= 占位 br0 MAC 大写去冒号） |
| X4 br0 MAC / key | `f0:11:22:33:55:90` / `F01122335590` |
| 原厂 telnet `admin` 口令 | `hg2x0334450`（= `hg2x0` + 占位 MAC 后 6 位） |
| 原厂 `su`/root 口令、OpenWrt root 口令 | `f1ber@dm!n334450` |
| X4 root 口令 | `f1ber@dm!n335590` |
| WiFi / LuCI `admin` 占位口令 | `change-me-wifi` |
| root 口令 md5-crypt | `$1$x3salt$TPw89o9hG3WUDpaSGla/50`（= `crypt('f1ber@dm!n334450')`） |
| X4 root 口令 md5-crypt | `$1$x3salt$JCqTgxG6/KCUa4PlcIi310`（= `crypt('f1ber@dm!n335590')`） |
| LuCI admin md5-crypt | `$1$x3admin$0eZtEkenXfACKQVtXWgfq1`（= `crypt('change-me-wifi')`） |
| `change-me-wifi` 的 md5-crypt | `$1$x3salt$wVuMYTyTp/o2iHhkED6f11` |
| `change-me-wifi` 的 sha512-crypt | `$6$x3salt$6eeS03m7bbWwF0tiy4OUKduOAYlIthMcbkLkPtXlBPAbfp3DXDTyhLJZcq.ZkN5T/n7fxQcVg8mvKFSwWvUdH0` |
| WiFi SSID | `X3`（2.4G）/ `X3_5G`（5G），访客 `X3-Guest` / `X3_5G-Guest` |
| 设备序列号 | `X3SN000000000000` / `X4SN000000000000` |
| 测试终端 / 主机 / 光猫 MAC | `02:aa:bb:cc:dd:ee` / `02:11:22:33:44:55` / `02:33:44:55:66:77` 等（`02:...` 为本地管理位测试 MAC）；其余未知真实 MAC 按确定性哈希映射为 `02:`+10 位十六进制 |
| MAC 简写/前缀 | 完整 6 字节 MAC 规则优先；其后已知 OUI 前缀（如 `ac:c4`/`ac:c5`/`24:1c`/`2a:e2` 等二/三字节前缀）映射为 `f0:11:22`/`02:11:22`/`02:aa:bb` 等；不带冒号的十六进制哈希/SHA 常量从不做片段替换 |
| SSH 公钥（`authorized_keys`） | `ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAA<REDACTED> <your-key-comment> <host>@nas`（私钥未导出；`SHA256:` 指纹替换为 `SHA256:<REDACTED>`） |
| 尾段/片段防重组 | 为防止由分离尾段重组口令/MAC，对无分隔符后缀片段与残留位做定点占位替换（仅 token 边界，不碰 32–64 位 SHA/hex 常量）：真实 br0 后缀数字串→`334450`、带冒号尾 `33:44:50` 等；MAC 前缀大写 hex→`F01122`；EUI-64 由真实 br0 派生的接口标识→占位 MAC 对应 EUI-64 `f211:22ff:fe33:4450`；已知 FOE/哈希输入中的 MAC hex 词（8 位词或 4 位半词如 `02aabbcc`/`5566`/`ddee`）→占位 8-hex/4-hex 词 | 仅保留上表占位哈希；任何非占位 md5-crypt/sha512-crypt 一律替换为对应占位哈希（`$1$x3salt$` 类→root 占位、`$1$x3admin$`→admin 占位、`$6$`→sha512 占位） |
| IPv6 前缀 | `2001:db8:...`（文档保留用途段）；ULA 前缀（含随机生成的真实 ULA 段）统一替换为 `fd00:db8:...`；客户端 IPv6 隐私 IID 替换为 `2001:db8:...` 文档段；避免非法三连冒号写法（IPv6 压缩仅用双冒号） |
| 主机/工作区/归档路径 | `<workspace>/...`、`<archive>/...`、`<archive-repair>/...`、`<vol1>`；构建目录里出现的扁平化卷名/用户路径段统一写为 `__workspace__`；裸工作区用户/共享目录名（含历史报告元描述中提及的）一律替换为 `ws`|

> 说明：
> - X4（另一台设备，雷神 X4 / SR5301ZA）的 MAC/口令在少量报告里出现，已按同一规则替换（`f0:11:22:33:55:90` / `F01122335590` / `f1ber@dm!n335590` / `$1$x3salt$JCqTgxG6/KCUa4PlcIi310`）。
> - 若你在报告里看到 `f1ber@dm!n334450` / `f1ber@dm!n335590` / `hg2x0334450` / `F01122334450` / `change-me-wifi` 等，请按上表理解；**它们都是占位值，不是你设备的实际口令**。
> - 真实设备上的原厂 Web/telnet admin 与 su/root 是两套不同口令；OpenWrt LuCI admin 是独立设置的第三套口令。

## 未导出的内容

- **二进制镜像**（`release/*/KernelB.pad`、`RootfsB.pad`、`flag-*.bin` 与 `out/`）：不随公开仓库分发（rootfs 内含 WiFi 默认 SSID/口令配置与口令哈希等可提取信息）。
- 原厂固件/分区备份（原厂 `mtd0..mtd14`；OpenWrt `mtd0..mtd12`）、原厂镜像模板。
- 原厂 WiFi EEPROM 校准（`mt7916_eeprom*.bin` 等）、OpenNPU 固件、MaoFan 主题 ipk（`patches/maofan/` 仅含哈希清单）。
- SSH 私钥、设备 `reports/raw/` 原始 dump、`reports/m5_aux/`。
- **仅私有归档、不随公开仓分发的报告（共 3 份）**：`audit_m4_round2_docs.md`、`audit_m4_round3.md`、`m6_audit_round1_docs.md`（正文引用门禁样例串/含元描述，二次脱敏会破坏语境；公开文档中引用处已标注“仅私有归档，未导出”）。
- 第三方源码树（OpenWrt/kernel 完整树）：按 `docs/reports/port_build.md` / `patches/*/README.md` 自取基线。

## 对工具与脚本的影响（公开版使用必读）

- **`tools/x3_flash.py`**：公开版不内置真实口令/后门 key/宿主机 IP，使用前按需设环境变量：
  - `X3_HOST` / `--host`（默认自动探测 `192.168.1.13`/`192.168.1.14`）
  - `X3_STOCK_ADMIN_PW`、`X3_STOCK_ROOT_PW`（原厂 telnet admin / su 口令；缺省回退 `X3_ADMIN_PW`/`X3_ROOT_PW`）
  - `X3_ROOT_PW`、`X3_ADMIN_PW`（OpenWrt postcheck 依赖密码的检查；**未设时这 3 项会打印 SKIP，此时总项数为 38 而非 41**）
  - `X3_SSH_KEY`（OpenWrt SSH 私钥，默认 `/tmp/x3_ssh_key`）
  - `X3_TELNET_KEY`（原厂后门 key；未设时从本机 ARP 邻居表读取目标 MAC 大写去冒号；也无则提示先打开一次设备网页或手动设置）
  - `X3_HTTP_IP` / `--http-ip` 或 `X3_HTTP_BASE` / `--http-base`（宿主 HTTP 服务地址；默认按访问设备的路由出口 IP 自动探测）
  - `X3_LAN_MAC`（可选：要求 postcheck 输出中包含该 MAC，否则只校验存在合法 `link/ether` 并打印实际值）
  - 注意：公开版 `SHA_A_FLAG_FULL` 等镜像/分区 sha256 常量与工作区**逐字节一致**（有门禁保证）。脱敏只针对口令/序列号/MAC/路径。
- **`tools/x3_shell_lib.py`**：不内置口令，必须设 `X3_STOCK_ADMIN_PW`/`X3_STOCK_ROOT_PW`（或 `X3_ADMIN_PW`/`X3_ROOT_PW`）与可选 `X3_HOST`。
- **`tools/x3_bench.py`**：`--x3ip` / `X3_HOST` 指定设备（默认自动探测 `.13/.14`）；`X3_SSH_KEY`/`KEY` 指定私钥；`stock_shell()` 用 `x3_flash.py` 的 `enable_telnet` 思路 + `x3_shell_lib.RootShell`。
- **`tools/x3_regression.sh`**：SSH 不可达时立即退出 2（不产生假 PASS）；`ADB` 指定平板序列号（未设时取第一台在线 adb）；`S`/`KEY`/`NAS`/`URL` 可覆盖；`-h|--help` 打印用法。
- **`patches/openwrt/m3-x3-fork-changes.patch`** 里的默认 MAC/SSID/口令/`authorized_keys`/shadow 哈希都是占位值：**刷你自己的机器前请改成你自己的**（或刷后用 LuCI/uci 修改）。公开补丁里占位 hash 经 crypt 验证与占位口令对应。
- **`patches/experiments/*.sh`**：`ADB_SERIAL`、`X3_HOST`、`X3_SSH_KEY` 覆盖目标；仅 `ab.sh` 使用 `SRC_MAC`/`DST_MAC`（占位默认）；`fewrite.sh`/`fewtest.sh` 的 L2B 词表是占位 8-hex 词，需按你的 MAC 重算。详见 `patches/experiments/README.md`。

| 局部尾段映射补充 | 除上述片段外，带时间样式尾部的末 2 位、无冒号 6 位后缀、已知 MAC 末 4 hex（`…` 缩略处）、已知客户端隐私 IPv6 IID 前两组以及畸形 IPv6 压缩尾段也按定点映射替换为占位尾段或文档段；本行说明仅作映射说明。 |

