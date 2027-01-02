# M6 终版 #3 rootfs 自定义脚本 / init / UCI 生命周期复审报告（Round-2）

- 审计员：`audit3-scripts`（Round-2 独立脚本 / init / UCI 生命周期复审员）
- 审计对象：`<workspace>/m3-work/m6-rootfs`（共 946 个常规文件，已实测 `find -type f | wc -l = 946`）
- Round-1 对照报告：`/tmp/m5audit_r1/scripts_report.md`（M5 / `m5-rootfs` 基线）
- 状态：**COMPLETE（Round-2 复审完成）**
- 严格约束遵守声明：
  - **未连接真机**：全程 0 次 SSH / adb / ubus 远程访问；未对任何设备做写、重启或服务操作。
  - **未修改任何被审文件**：`m6-rootfs`、`m5-rootfs`、OpenWrt 源码/build_dir 全部只读使用；被审文件 SHA256 在审计前后核对一致（见文末完整性核对）。所有副本、编译产物、测试脚本与沙箱根文件系统均位于 `/tmp/audit3_scripts_work/`，报告写于 `/tmp/m6audit_r2/scripts.md`。
  - 沙箱内测试通过 Linux user+mount+PID namespace（`unshare -rmpf`）+ chroot 隔离执行：chroot 内的 `/sbin/reboot` 为仅写日志的 mock（**绝不触发宿主重启**），PID namespace 退出时内核自动回收其内部所有后台孤儿 `sleep`/定时器进程，无残留污染宿主。

---

## 一、被审文件指纹与“源码 ↔ 固件二进制”字节级对应关系（防止凭猜测下结论）

### 1.1 被审关键文件 sha256（审计前后核对不变）

| 文件（相对 `m6-rootfs`） | sha256（前 16 位与全长核对） | 大小 |
|---|---|---|
| `usr/sbin/x3-mode` | `32853d460c42ace4a0367c9f90c882eed811f94f1028de0af9d399888585c241` | 12967 B |
| `usr/sbin/x3-ipv6` | `6e549f68aaecfb5acb5486900220c1deb67f9fc84a86946447d996339e9d8798` | 7362 B |
| `etc/init.d/x3-ipv6` | `abf76c49c3e114cc04c70cec441e1faa574fe99544c84ecaef8b27326390d6f0` | 594 B |
| `etc/init.d/x3-wifi24` | `31a042f409ee805ebce8099fc6fc1eb2721cdb829dc1f03cb69a92c052c903d0` | 1455 B |
| `etc/init.d/x3-offloadd` | `a55ef0250c7db24286a9bea230d3e021ec1e022036f309ff0d61ddb6f9dfb38c` | 683 B |
| `etc/init.d/x3-bridge-ra` | `f7dd7f30e3129a0f85b3d05512857ff3fdeabb83c6ebb7ee6d4be6557ef6aebc` | 417 B |
| `etc/init.d/x3-mode` | `905c26ef004ba0119da14ba255b328f808b9151acebb3970801cebf37f69bbb3` | 242 B |
| `etc/config/dhcp` | `b2ff528a837f9b7191c154fbe0d63e32c960dff9b81e7d4d45c48959f811736a` | 1954 B |
| `etc/config/firewall` | `82ee08ad0e2f498c6cdbe627c4288049c97d2b4385335f43a3d751332b1a2c42` | 4056 B |

`x3-mode`（`32853d46…`）与 `x3-ipv6`（`6e549f68…`）与任务给定指纹完全一致。`m6-rootfs/etc/config/` 共 10 个 ROM 文件（`network`/`system`/`fstab` 与线上一致不在 ROM，由首启 `board.d`/`99_x3_setup` 生成到 overlay）。

### 1.2 关键系统二进制的源码出处（`ipkg` 打包产物 sha256 与 `m6-rootfs` 二进制逐字节相等）

| 组件 | build_dir 中 `ipkg-arm_cortex-a7/...` 打包文件 sha256 | 与 `m6-rootfs` 对应文件 | 结论 |
|---|---|---|---|
| busybox (`shell/ash.c`) | `0a7e8dc752ffaedb109e63a6a418d5135660453b13fbeed04a642ded4e09f7e3`（`busybox-1.38.0/ipkg-arm_cortex-a7/busybox/bin/busybox`） | `bin/busybox` 完全相等 | `busybox-1.38.0/shell/ash.c` 源码**直接约束**被审脚本解释行为 |
| procd (`rcS.c`/`state.c`/`inittab.c`/`service/instance.c`/`service/service.c`) | `a8577668ed3850358fc11dcd5a0894cf507f68eaa7671f6f8866af924c0affe5`（`procd-2026.11.03~fb611687`） | `sbin/procd` 完全相等 | procd C 源码结论**就是本固件 procd 行为** |
| rpcd (`rc.c`) | `56c748ef3e4e22d3132f51b24886b179550dd1084ba323e5dfab1eafeb3ad250`（`rpcd-2026.10.28~469d7852`） | `sbin/rpcd` 完全相等 | rpcd `rc list` 扫描逻辑**直接由该 `rc.c` 约束** |
| uci (`cli.c`/`libuci.c`/`file.c`) | `44300463ce83856a41d4903851fb20516f7dbd25adad060f24082c86c1a9d3db`（`uci-2025.12.02~66127cd7`） | `sbin/uci` 完全相等 | 在宿主 x86 用**同一份 `uci-2025.12.02` 源码**原生编译 `uci` CLI+`libuci` 做全部真实 UCI 测试 |
| odhcpd (`config.c`/`statefiles.c`) | `cd563ed31c44ab7dcf072bb3f90328ac010d6c7c0443447fe74b013b622e3811`（`odhcpd-2026.11.28~bbba3f7c` ipv6only 变体） | `usr/sbin/odhcpd` 完全相等 | `.config` 为 `CONFIG_PACKAGE_odhcpd-ipv6only=y`，二进制内 `dhcpv4.c` 字符串字面量 0 命中（确认不含 DHCPv4 server 代码） |

内核版本：`m6-rootfs/lib/modules/` = `6.18.64`，`target/linux/airoha/Makefile` `KERNEL_PATCHVER:=6.18`；对应 `m3-work/src/kernel-git`（6.18.64）`net/netfilter/nf_tables_api.c:1800-1803` 显式对 `NFT_MSG_DESTROYTABLE` 的 `-ENOENT` 返回 `0`，并在 `nf_tables_api.c:9936` 注册 `[NFT_MSG_DESTROYTABLE]`；`nftables-1.1.7/src/mnl.c:1188-1189` 将 `CMD_DESTROY` 映射为 `NFT_MSG_DESTROYTABLE`。（注：宿主自带 `nft` 是 1.0.6，尚不支持 `destroy` 语法，因此本轮对 `destroy` 的结论以 **nftables 1.1.7 源码 + 内核 6.18.64 源码**为据，Round-1 亦已在设备 nft 1.1.7 上验证 `nft -c` 语法通过；`on` 路径的 `nft list/delete table` 为通用老语法，另用状态化 mock 在 chroot 内做了全状态机测试。）

### 1.3 测试方法与证据位置

- 沙箱构建器与所有测试脚本、原始输出日志：
  - `/tmp/audit3_scripts_work/sbx_lib.sh`（构建隔离 chroot：真 `busybox` sh/ash/tar/find/cp 等、真 `m6-rootfs` 的 `rc.common`、`lib/functions.sh`、`lib/functions/*`、`etc/init.d/*`、`etc/rc.d` 软链、被审 `x3-mode`/`x3-ipv6` 原样字节副本；`uci` 用源码原生编译版；`reboot`/`logger`/`wifi`/`ubus`/`nft`/`sysctl`/`odhcpd` 为可观测、可故障注入的 mock；`uciw` 包装器记录每一次 `uci` 调用并支持按命令/子串注入一次性或持续性失败、`commit` 部分成功后失败、`cp -a` 部分拷贝后失败等）。
  - 沙箱 `chroot` 内挂载该 PID namespace 自己的 `proc`，因此 `x3-wifi24` 的 `/proc/$pid/cmdline` 与 PPID/存活检查完全真实。
- 结果日志：`/tmp/audit3_scripts_work/results/`（`t1.log`, `t1b.log`, `t2.log`, `t3.log`, `t34_extra.log`, `t3b2.log`, `t4.log`, `t4b.log`, `t4b2.log`, `t5.log`, `t6.log`, `t7.log`, `t8.log`, `t10.log`, `t11.log` 及补充实时命令输出记录）。
- 下文每条问题均标注证据文件或精确复现步骤。**故障注入结论只用于证明“当该步返回非零时脚本的控制流与状态一致性如何”**，并已单独核实该非零在真实二进制中的可达性（例如 busybox 1.38 `logger` 在 `-t` 参数下恒 `return EXIT_SUCCESS`（`sysklogd/logger.c:116,142`），因此注入 `logger` 失败不会计为实际缺陷）。

---

## 二、结论摘要（Executive Summary）

### 2.1 总体判断：**VERDICT: NO-GO**（P1 阻断项集中在 `x3-mode` 失败回退链与 `x3-ipv6` 模式持久化，非默认 AP 刷机断网）

**先说好消息（已确认安全且闭环的部分）**：
1. **默认全新刷机 AP 桥接的 DHCP/RA 安全性是过关的**：
   - ROM `etc/config/dhcp` 已直接带 `option ignore '1'`、`ra disabled`、`dhcpv6 disabled`，并新增 `config odhcpd 'odhcpd'`。
   - 在 chroot 里跑**真正的** `/etc/init.d/boot boot`（经真实 `rc.common` → `boot()` → `uci_apply_defaults()` → `( . "./15_odhcpd" )`）实测：`15_odhcpd` 走 46–88 行“已配置”分支，返回 0 并被 `boot` 正常删除，**不再覆写** `ra/dhcpv6`，只给 `odhcpd` 补上 `piodir`/`hostsdir`；随后 `99_x3_setup` 执行后 `ignore=1`、`ra/dhcpv6=disabled`、`flow_offloading=1`、`flow_offloading_hw=1` 均保持正确。
   - odhcpd 与 dnsmasq 对 `dhcpv4='server' + ignore='1'` 的处理经源码逐行核实**都不会误解**：dnsmasq 在 `ignore=1` 时生成 `no-dhcp-interface` 并在读 `dhcpv4` 前提前返回；odhcpd 是 `ipv6only` 变体且 `maindhcp=0` 强制 `dhcpv4=MODE_DISABLED`、`ra/dhcpv6` disabled 使其 `iface->ignore=true`（odhcpd 本身不读 `dhcp.lan.ignore`）。`x3-mode do_router` 改 `ignore='0'` 实测生效。
2. **K 链、`enabled()`、rpcd `rc list`（P2-6）、`procd` respawn `retry=0`、权限、语法、公开仓同步脱敏均合格**：
   - 5 个 x3 服务的 S/K 软链齐全且 K 编号与 `STOP=` 一致，`rc.common enabled()` 实测全部返回 0；rpcd `rc.c` 精确模拟全部输出 `enabled=true`（`x3-offloadd` 为 `start=96, stop=10, use_procd=1`）。
   - `procd_set_param respawn 3600 5 0` 经字节级对应的 procd 源码证实 **`retry=0` = 无限重试（每次固定间隔 5s）**，不是“不重试”（详见 P3-2 闭环条目）。
   - `etc/config/*` 644（`wireless`/`rpcd` 600）、`shadow` 600、各状态/配置文件 644、无 CRLF、全部脚本 busybox `ash -n` 通过、`etc/rc.d` 无断链；公开仓 `patches/rootfs/` 15 个文件与 `m6-rootfs` 逐字节一致且已脱敏、README 已标注旧 `.uc` 为历史参考。
3. **`x3-ipv6` `prefer4` 的 nft 单批原子替换（`destroy` + 建表）本身正确**：内核 6.18.64 + nft 1.1.7 支持表不存在时 `destroy` 不报错、失败保留旧表（源码 + chroot 状态机测试一致）。

**阻断发布的核心问题（均已实测复现）**：
- **`x3-ipv6 prefer4` 的“持久化”在任何一次正常关机/重启后都会被抹成 `on`（NEW-1 / P1）**：M6 新给 `init.d/x3-ipv6` 的 `stop()` 加了写 `on` 到 `/etc/x3-ipv6.mode`，又新增了 `K10x3-ipv6` 软链，而 procd 关机必走 `inittab` `shutdown` → `rcS K shutdown` → 执行 `K*` 的 `shutdown` → `rc.common` `shutdown()` 调 `stop()` → 把 `prefer4` 永久写回 `on`。这是 M5→M6 **纯新增回归**（M5 `stop()` 只删 nft 表且无 K 链）。
- **`x3-mode` 自动回退安全网在写盘/恢复异常路径仍会“半恢复/假成功、删 PENDING、重启进坏配置”（NEW-2 P1、NEW-3 P1，及 Round-1 P1-2 残留 `RES-P1-1` P1）**：
  - `do_router` 的 `if ! ( set -e ... )` 在 busybox ash 中因子 shell 继承 `EV_TESTED` 使内部 `set -e` **完全失效**：中途任一 `uci set` 失败仍继续执行并 `uci commit` 部分配置，`reboot` 时外层回滚根本不触发（实测 `network.lan.ipaddr` 失败后 `lan` 与 `wan` 同时是 `192.168.1.13`；`dhcp.lan.ignore` 失败后 `lan` 改 `192.168.2.1` 但 DHCPv4 仍 `ignore=1` 导致客户端拿不到地址）。
  - 即便外层捕获到 `uci commit` 失败，`uci revert` 只能撤未提交 delta，**撤不掉已落盘的 package**，却删掉 PENDING 并宣称“已回滚，保持 AP 模式”（实测 `/etc/config/network` 已含 `wan` 和 `192.168.2.1`、PENDING 已删、下次重启进残缺路由配置且永不自动回退）。
  - 恢复兜底函数 `write_default_ap()` 末尾无条件 `return 0`，忽略所有 `uci set`/`uci commit` 失败；`do_ap` 与 `revert_to_ap_and_reboot` 又在兜底写 AP **之前**先 `rm -f "$PENDING"`。实测 commit 失败时 `do_ap` 打印“已写回默认 AP 桥接配置”、删除 PENDING 并 `reboot`，而闪存 `/etc/config/network` 仍是路由配置。
  - `restore_from_backup()` 仍在 `cp -a` 前先 `rm -rf /etc/config` 且不检查 `rm`/`mkdir`、不在 `cp` 失败时回滚 `/tmp/x3-config-prev`（实测 `cp` 部分失败后 `/etc/config` 只剩 `network`，`dhcp`/`firewall`/`wireless`/`system`/`rpcd` 全丢，且 `write_default_ap` 修不回来——缺失 `dhcp` 文件时 4 次 `uci set dhcp.lan.*` 全部报 `Entry not found`，随后 `write_default_ap` 仍 `return 0` 并 `reboot`）。
- **`x3-ipv6` 路由模式 RA 保存/恢复存在两个 P2 逻辑错误（NEW-4、NEW-5）**：`leave` 先删 `RA_SAVE` 再 commit 且失败被吞导致 `mode=on` 但 RA 永久关闭无法重试恢复；`enter` 见 `RA_SAVE` 存在就直接跳过而不强制关 `ra/dhcpv6` 导致重复 `prefer4`/残留场景下本机 RA 仍在发。

**默认 AP 日常桥接使用本身不会因此断网或抢 DHCP**，但这些生命周期/回退缺陷违反了本轮修改想要保证的安全承诺，含 3 个 NEW P1 + 1 个 P1-2 残留 P1，因此给出 **NO-GO**（修完 P1/P2 并用沙箱回归通过后可转 GO；若发布流程只关注“全新刷机默认 AP 静态运行、不碰 `x3-mode`/`prefer4`”，静态风险可控，但作为“M6 终版”不应带着必现的 `prefer4` 重启丢失与损坏的回退安全网上线）。

### 2.2 问题计数口径（清晰区分新增与 Round-1 残留）

- **`NEW_ISSUES`（本文第四节的 `NEW-1`…`NEW-9`，即本轮新引入或 Round-1 未编号的新发现）**：**P0=0，P1=3，P2=2，P3=1，P4=3**（共 9 条）。
- **Round-1 未闭环的残留缺陷（`RES-*` 编号，在第六节 `ROUND1_CLOSURE` 内逐条详述，不重复计入 `NEW_ISSUES`）**：**P1=1，P2=0，P3=5，P4=4**（共 10 条待修残留）。另有 Round-1 已给出的设计/调优注记（`P3-6` 的 router ULA 无公网 IPv6 上游/WAN 静态 `.13`/`--wan-admin` 暴露面、`P3-8` 的 90s 与 5G DFS CAC 耦合）维持原注记性质，不重复算入待修残留计数。
- **两者合并去重后的全部待修项总数**：**P0=0，P1=4，P2=2，P3=6，P4=7**（合计 19 条）。完整对照总表见第五节/第六节与第八节。

---

## 三、对任务 9 个指定审查点的快速索引（详细证据见后文对应条目）

1. **`dhcp` / `15_odhcpd` / `ignore=1` + `dhcpv4=server` / `do_router` 改 `ignore=0`**：
   - `15_odhcpd` 已走“已配置”分支不动 `ra/dhcpv6`（真实 `/etc/init.d/boot boot` chroot 实测通过，见 `P2-9` 闭环）。
   - `dhcpv4='server' + ignore='1'` 对 odhcpd（ipv6only + `maindhcp=0` 双重保险）与 dnsmasq（`ignore` 早退）均不被误解（源码引用见 `P2-9`）。
   - `do_router` 设 `ignore='0'` 实测正常（`t1.log`）。但 `ensure_bridge_ra` 仍不兜底 `ignore` 的旧 overlay 升级路径残留为 P3（`RES-P3-1`）；`15_odhcpd` 顶层 `local` 在非函数上下文执行会失败的边缘提示见 `NEW-9`（P4，不影响正常首启）。
2. **`firewall` `flow_offloading*` 与 `99_x3_setup` 重复/冲突**：不冲突（同为 `'1'`，幂等）；ROM 直带后不再依赖首启写入，`99_x3_setup` 首启重复写同值无副作用（`t1.log` 实测），见 `P4-4` 闭环。
3. **`x3-mode` 备份/恢复、PENDING、子 shell `set -e` / 参数**：
   - `br_dev()` 匿名与命名 section 均**正确可用**（源码 + 真编译 uci 实测 `@device[0]`、`@device[1]`、`br_lan`，且 `uci` 对 `@device[N]` 与内部 `cfgXXXX` 的 `get/set/add_list` 都可用，见 `P2-1` 闭环）。
   - 备份/恢复原子性仍有 P1 缺口（`NEW-2`、`NEW-3`、`RES-P1-1`）；备份 `umask 077` + `chmod 600` 已覆盖 `do_router` 唯一备份写入路径（实测 600）。
   - PENDING 时间戳窗口：包含重启耗时（窗口从切换命令起算而非重启完成后起算）、`now<ts` 安全回退 300s（实测不误回退）、无 NTP 时跨断电重启累计时间失效（`RES-P3-2`）。
   - 重叠 timer 精确假设场景（`router→confirm→router` 旧 sleep 回退新 PENDING）在**纯 CLI 下不可达**（`do_router` 重启杀旧进程 + 第二次因 `cur_mode=router` 早退不产生新 PENDING，`t5.log` T5.3 实测）；但 timer 不绑定 `ts` 的隐患在“非重启替换 PENDING”下实测可提前误回退（T5.4），连同 `confirm` 遗留 sleep 列入 `NEW-7`（P4）。
   - `bootcheck` 后台子 shell **不会被启动收尾杀掉**：`trap '' HUP` + `>/dev/null 2>&1` 充分；源码上 procd `rcS` 对 `boot` 任务 `run_timeout=0`（`rcS.c:163-165` 仅 `stop`/`shutdown` 设 15s），`libubox/runqueue.c:259-264` 仅在直接子进程 `waitpid` 退出时回调完成（不等管道 EOF、不杀进程组，`rcS.c:108-120` 仅关闭 pipe fd）。`logger` 在真实 busybox 下恒返回 0（`logger.c:142`），故 `logger` 不会触发 `set -e` 中止回退（已排除误报）。
   - `do_router` 子 shell `set -e` 在 `if ! ( ... )` 下失效（`NEW-2` P1）；`zone_wan` 返回空时静默跳过 wan `input`（`RES-P3-4` P3）；`$1` 在无 `set -u`（全脚本仅 `set -e`）下安全（`ap`、`router --wan-admin`、无参 `wwan` 均实测正常，`t10.log`）；`do_ap`/`restore_from_backup` 调用点虽都有 `if`/`||` 保护不被 `set -e` 半途打断，但恰因保护 + `write_default_ap` 假返回 0 导致 `do_ap` 在 `/etc/config` 残缺时仍“成功”重启（`NEW-3`、`RES-P1-1`）。
4. **`x3-ipv6` 与 `init.d/x3-ipv6`**：
   - `nft` heredoc 单引号 + 硬编码 `bridge x3ipv6`（与 `$TBL` 一致）+ `return $?` 写法正确，原子批次在 nft 1.1.7 + 内核 6.18 成立（`P2-3` 闭环）。
   - `prefer4` 失败一致性：AP 桥接 `ensure_bridge_ra` 已执行属有意保留（提示里写明）；router 模式会把本机 `ra/dhcpv6` 关掉但 `mode` 仍为 `on`，状态不一致（`NEW-6` P3，可经 `x3-ipv6 on` 恢复）。
   - `RA_SAVE` 权限 644 内容仅 `server`/`disabled` 无敏感信息，去掉 `. "$RA_SAVE"` 改白名单 `case` 解析正确（防注入 ✓）；但 `leave` 在 commit 前 `rm -f "$RA_SAVE"` 且吞失败（`NEW-4` P2），`enter` 幂等早退跳过关 RA（`NEW-5` P2）。
   - `ensure_bridge_ra` 的 `is_router`（含 `wwan`）、`relay` 只关 `dhcpv6=server`、`uci revert` + `logger`、`pidof odhcpd` 均核实良好（`P2-4`/`P2-5`/`P4-2` 闭环）。
   - **`stop()` 把持久 mode 写成 `on` 在关机时会被执行并抹掉用户 `prefer4`**：`procd` 关机确实调用所有 `K*` 的 `shutdown`（`rc.common` 映射到 `stop`），已实锤为 `NEW-1`（P1）。其它 `stop()` 在关机副作用：`x3-wifi24` 不写 flash `disabled` ✓（好），但 K98 关机在 `K21wpad` 之后调 `/sbin/wifi down radio0` 的时序注记见 `P3-1` 末尾附记（P4）；procd `x3-offloadd` 在 K10 被 `service delete` → `instance_stop(in, true)` 优雅停止不再 respawn（好）。
5. **`x3-wifi24` ash `trap EXIT` / SIGTERM / cmdline / pid 复用**（实测 `t7.log`）：
   - 后台子 shell 的 `/proc/<pid>/cmdline` 实测为 `/bin/sh /etc/rc.common /etc/init.d/x3-wifi24 start`，包含 `x3-wifi24` ✓，经符号链接 `S10x3-wifi24` 调用也含 `x3-wifi24` ✓；PID 复用校验有效（无关 `sleep` pid 不被杀，`t7.log` T7-C）。
   - **busybox ash 中未 trap TERM 的后台子 shell 收到 SIGTERM 会立即死亡且不执行 EXIT trap**（实测），孤儿 `sleep` 变为 `ppid=1` 继续睡到自然醒后退出，**不会再执行任何 `uci set`**（因为执行它的父 shell 已死）——所以 pid 文件靠 `stop()` 第 39 行清理，功能安全 ✓。
   - 正常到期时 EXIT trap 清理 pid 文件 ✓（T7-A 实测）。
   - 仍存 P3 级闪存持久化窗口/双写 JFFS2 问题（`start()` 每 boot 两次 `commit wireless`、窗口内 `stop()` 后 flash 留 `disabled=1`，若随后 disable 服务则 2.4G 不恢复），见 `RES-P3-3`（Round-1 `P2-2` 残留降级为 P3）。
6. **`etc/init.d/x3-offloadd` rpcd 窗口与 `respawn 3600 5 0`**：
   - `START=96` 在第 5 行、字节偏移 **243–251**（`head -c 254` 内可见完整 `START=96`），既满足“前 255 字节”说法也满足真实的“前 11 行”规则 → `P2-6` 已闭环。
   - `respawn 3600 5 0` 第三参 `retry=0` 语义已用与固件二进制 sha 完全相等的 procd C 源码查证为**“无限重试”**，崩溃后固定间隔 5s 重新拉起（不是不重拉！），详见 `P3-2` 闭环条目。
7. **`30-x3-flowtable` 锁与子 shell 存活**：
   - hotplug 退出后子 shell **不会被 SIGHUP 杀掉**（procd `hotplug-dispatch.c:93-146` 为每个脚本 fork `/bin/sh -c ". /lib/functions.sh\n. <script>\n"`、`patch_stdio("/dev/null")`，`hotplug_done` 仅在直接子进程退出 50ms 后调度下一个脚本，**不发 HUP、不杀进程组**；procd 无控制终端）。chroot 实测正常流程：脚本 0s 返回、锁目录在 debounce 期存在、并发第二事件被去重、15s 后恰好执行 1 次 `firewall reload` 并由 EXIT trap 清理锁目录 ✓（`t8.log` T8.5）。
   - 残留锁风险（`SIGKILL`/未 trap TERM 的 SIGTERM 致死时 EXIT trap 不运行）与 `phy*-ap[0-9]*` 误匹配 `.sta` 见 `NEW-8`（P4，已实测复现）。
8. **`rc.d` K 链与 `enabled()`**：`K` 编号与 `STOP=` 全部匹配，`rc.common enabled()` 实测 5 个 x3 服务全部 rc=0，`rpcd` 模拟全部 `enabled=true`（`P3-1`、`P2-6` 闭环）。
9. **权限**：`etc/config/*` 为 644（`wireless`/`rpcd` 600），`shadow` 600，`x3-ipv6.mode`/`x3-wifi24.delay`/`x3-offloadd.conf`/`sysctl.d/80-x3-ipv6.conf` 均 644，脚本 755，无 CRLF，`ash -n` 全过，`etc/rc.d` 无断链（`P4-1` 闭环）。

---

## 四、Round-2 新增问题清单（`NEW_ISSUES` 统计范围：`NEW-1`…`NEW-9`）

> 每条首行严格按 `[P0–P4] 标题 | 文件:行号 | 问题 | 证据/复现 | 修复建议` 格式给出，下面附关键代码/日志与根因。

### [P1] NEW-1 `init.d/x3-ipv6` `stop()` 在系统关机/重启时被新增 `K10x3-ipv6` 调用，把持久化的 `prefer4` 永久覆写为 `on`
- **标准条目**：
  - `[P1] NEW-1 init.d/x3-ipv6 stop() 关机时重置持久 prefer4 为 on | etc/init.d/x3-ipv6:12-16（及:4 STOP=10）、etc/rc.d/K10x3-ipv6、etc/inittab:2、etc/rc.common:34-36、usr/sbin/x3-ipv6:23 | 用户 x3-ipv6 prefer4 写入的 /etc/x3-ipv6.mode=prefer4 在每次正常 reboot/poweroff 时被 K10x3-ipv6 的 stop() 覆写成 on，下次开机恢复 IPv6 直通，持久化机制失效 | 源码链 procd state.c:122-126,179-185,224-231 → inittab.c:272-279,177-187,316-326 → rcS.c:189-206 执行 K10x3-ipv6 shutdown；chroot 实测 K10x3-ipv6 shutdown 及完整 K* shutdown 序列后 mode 文件由 prefer4 变 on | stop()/shutdown() 只删运行态 nft 表、不要写 MODE_FILE；持久 mode 只由 CLI x3-ipv6 on/prefer4 修改（可单独 override shutdown() 仅删 nft 表）`
- **影响面**：`usr/sbin/x3-ipv6:23` 明确写明“持久化：`/etc/x3-ipv6.mode`（on|prefer4）；开机由 `/etc/init.d/x3-ipv6` 应用”，注释第 9-10 行说明保留 `prefer4` 是为了“某些客户端/上游 IPv6 路径异常时强制走 IPv4”。用户因上游 IPv6 异常开启 `prefer4` 后，只要设备正常 `reboot`（包括 `x3-mode router` 切换时的 `reboot`）或 `poweroff`，`prefer4` 就被静默改回 `on`，重启后上游异常 IPv6 重新直通到客户端。手工 `/etc/init.d/x3-ipv6 stop` 也会改持久文件（若确需“手动 stop 也恢复 on”可用显式 `reset` 命令，绝不能在通用 `stop()` 里改持久配置）。
- **M5→M6 回归铁证**：
  - `diff m5-rootfs/etc/init.d/x3-ipv6 m6-rootfs/etc/init.d/x3-ipv6`：M5 的 `stop()` 只有一行 `stop() { nft delete table bridge x3ipv6 2>/dev/null; }`（不写 mode 文件），且 M5 无 `K10x3-ipv6`；Round-1 `P3-1` 当时就记录“`x3-ipv6` 非 procd，无 K 链其 `stop()` 永不在关机调用”。
  - M6 同时给 `stop()` 增加了写 `on` 并新增了 `K10x3-ipv6`，两个改动叠加导致每次关机必执行该覆写。
- **源码级关机调用链（逐步核实，均为与固件 sha 一致的源码）**：
  1. `reboot`/`poweroff` → procd `procd_shutdown()`（`state.c:224-231`）置 `state = STATE_SHUTDOWN` 进入 `state_enter()`。
  2. `state.c:179-185` `STATE_SHUTDOWN`：调用 `procd_inittab_stop(state_shutdown_run)`，结束后回调 `state_shutdown_run`（`state.c:122-126`）：执行 `procd_inittab_run("shutdown")` 与 `sync()`。
  3. `procd_inittab_run`（`inittab.c:316-326`）匹配 inittab 第 2 字段（`TAG_ACTION`）为 `"shutdown"` 的项 → `handlers[]` 中 `.name = "shutdown", .cb = runrc`（`inittab.c:277-278`）。
  4. `runrc`（`inittab.c:177-187`）：校验 `a->argv[1]`、`a->argv[2]` 后调用 `rcS("K", "shutdown", rcdone)`（对应 `/etc/inittab:2` `::shutdown:/etc/init.d/rcS K shutdown`）。
  5. `rcS("K","shutdown",…)`（`rcS.c:180-206`）：`glob("/etc/rc.d/K*", GLOB_NOESCAPE|GLOB_MARK, …)` 按字典序加入 runqueue，`max_running_tasks=1` 串行执行，参数 `param = "shutdown"`（`rcS.c:167-170` 给 `stop`/`shutdown` 各设 `run_timeout=15000`、`cancel_timeout=10000`）。
  6. `/etc/rc.d/K10x3-ipv6` → `#!/bin/sh /etc/rc.common`：`action = shutdown` → `rc.common:189-190` 执行 `shutdown` → `rc.common:34-36` 默认 `shutdown() { stop; }` → 调用 `x3-ipv6` 的 `stop()`（第 15 行 `printf 'on\n' > /etc/x3-ipv6.mode.tmp && mv … /etc/x3-ipv6.mode`）。
  7. `K10` 排在最前面（在 `K90network`/`K90umount`/`STATE_HALT` 的 remount-ro 之前很久），overlay JFFS2 完全可写；随后 `state.c:125` 与 `STATE_HALT`（`state.c:190-196`）多次 `sync()` 将 `on` 落盘到闪存。
- **chroot 实测证据**（`results/t6.log` T6.1）：
  ```
  before K10 shutdown: mode_file=prefer4, nft_table_exists=yes
  K10x3-ipv6 shutdown rc=0
  AFTER K10 shutdown: mode_file=on (... RESET-TO-ON), nft_table_exists=no
  ... 遍历 /etc/rc.d/K* 中全部 x3 K 链执行 shutdown 后:
  mode file after full K* shutdown pass (starting from prefer4): on
  ```
  （测试调用的是沙箱内逐字节未改的 `etc/rc.d/K10x3-ipv6` 软链、`etc/rc.common`、`etc/init.d/x3-ipv6`，仅 `nft` 为状态 mock 不影响第 15 行写文件逻辑。）
- **修复建议**：
  1. 最简方案：`stop()` 只清理运行时状态，**绝不写 `MODE_FILE`**：
     ```sh
     stop() {
         nft delete table bridge x3ipv6 2>/dev/null || true
     }
     shutdown() {
         nft delete table bridge x3ipv6 2>/dev/null || true
     }
     ```
     （持久 mode 只由 `/usr/sbin/x3-ipv6 on|prefer4` 的 `write_mode` 修改；LuCI/服务页若调用 stop/start 重载服务，重启后仍保持用户 mode，符合 daemon 语义。）
  2. 若产品坚持“手动 `stop` 视为关闭本功能并记为 `on`”，则至少覆盖 `shutdown()` 仅做运行态清理、不写 `MODE_FILE`，确保系统关机/重启不改 flash 配置。
  3. 同法自查其它非 procd init `stop()`：已核 `x3-wifi24` `stop()` 不写 flash `disabled` ✓、`x3-mode` `stop()` 为 `:` ✓、`x3-bridge-ra` 无自定义 `stop()`（默认 `return 0`）✓。

---

### [P1] NEW-2 `x3-mode do_router` 原子性承诺失效：子 shell 内 `set -e` 被 busybox ash 的 `EV_TESTED` 完全屏蔽；且部分 `uci commit` 已写闪存时外层 `uci revert` 回滚不了已落盘 package 却删 PENDING 声称“已回滚”
- **标准条目**：
  - `[P1] NEW-2 do_router 原子提交与回滚双重失效 | usr/sbin/x3-mode:16,164-204（及:153 PENDING、:211 reboot） | (1) if ! ( set -e; ... ) 中子 shell 继承 EV_TESTED，ash.c checkexit=~flags&EV_TESTED 恒 0 使内层 set -e 完全无效，中途 uci set/add_list 失败仍继续执行并 uci commit 部分配置、返回 0 触发 reboot；(2) 即便 uci commit 非零进入回滚分支，uci revert 只撤未提交 delta，已落盘 package 留在闪存，却 rm PENDING 并打印已回滚，下次重启进残缺路由配置且无自动回退 | busybox-1.38.0 ash.c:9711,9752,9963-9988 源码 + 宿主 busybox ash 实测；chroot 真 uci 实测 network.wan.proto/network.lan.ipaddr/dhcp.lan.ignore 单次失败后 rc=0 继续 commit 并 reboot（lan 与 wan 同为 192.168.1.13；或 lan=192.168.2.1 而 dhcp.lan.ignore=1）；部分 commit 失败后 /etc/config/network 仍是路由配置而 PENDING 已删 | 每个 uci 命令显式 || exit 1（显式 exit 抛异常不受 EV_TESTED 抑制），勿依赖子 shell 内 set -e 或 uci batch（uci cli.c:588-610 uci_batch 忽略逐行错误恒 return 0）；外层任何失败一律用切换前已验证的 $BACKUP 做完整配置回滚（恢复 /etc/config）并校验网络关键值成功后再删 PENDING，否则保留 PENDING 由 bootcheck 兜底回退`
- **根因 A 源码证据（busybox 1.38.0 `shell/ash.c`，其打包二进制与 `m6-rootfs/bin/busybox` sha 完全一致）**：
  - `ash.c:9752`：`case NIF: status = evaltree(n->nif.test, EV_TESTED);` —— `if` 条件被传 `EV_TESTED`（`!` 即 `NNOT` 同样传 `EV_TESTED`）。
  - `ash.c:9963-9988` `evalsubshell()`：前台子 shell（`( ... )`）在 `forkshell` 子进程中执行 `flags |= EV_EXIT;`（`if (backgnd) flags &= ~EV_TESTED;` 只对后台 `&` 清 `EV_TESTED`），随后带着 **`EV_TESTED` 仍在** 的 `flags` 调 `evaltreenr(n->nredir.n, flags)`。
  - 子 shell 内每条 `NCMD` 走 `ash.c:9711`：`checkexit = ~flags & EV_TESTED;` → 因 `flags & EV_TESTED` 非零，`checkexit = 0`。
  - 命令返回非零时走到 `ash.c:9780-9805`：`if (checkexit && status) { … if (eflag) goto exexit; }` —— `checkexit` 为 0，**即使 `set -e` 把全局 `eflag` 设成了 1，也永远不会 `goto exexit`**！
  - 同理 `do_router` 内 `for p in ...; do uci add_list ...; done` 与多层函数调用都在该子 shell 内共享被抑制的 `checkexit`。
- **宿主同系 busybox ash 直接验证**：
  ```
  $ busybox ash -c 'if ! ( set -e; echo before; false; echo AFTER_FALSE; true ); then echo caught; else echo saw_SUCCESS; fi'
  before
  AFTER_FALSE
  saw_SUCCESS
  ```
  而显式 `exit` 走异常 longjmp 不受 `EV_TESTED` 影响，实测：
  ```
  $ busybox ash -c 'if ! ( false || { exit 1; }; echo step2 ); then echo CAUGHT; fi'
  CAUGHT        # step2 未打印
  ```
- **额外排雷（防止修复时误用 `uci batch`）**：我们用同源码编译的真 `uci` 实测 `uci batch` 中途 `set network.nonexistent_section_xyz.proto=...` 报 `Invalid argument` 后**仍继续执行后面的 `set` 和 `commit`，整体退出码仍为 0**！源码 `uci-2025.12.02/cli.c:588-610` 的 `uci_batch()`：`while (!feof(input)) { ret = uci_batch_cmd(); … } … return 0;` —— **末尾硬编码 `return 0` 丢弃所有非 254/255 的行错误**。因此修复绝不能只靠 `uci batch`，必须用显式 `|| exit 1`（或逐条检查 `rc`）。
- **chroot 真 `uci` 复现（`results/t3.log`、`results/t3b2.log`、`results/t34_extra.log`）**：
  1. **注入一次性 `set network.wan.proto=static` 失败**（`t3.log` SUBCASE 1）：
     - `x3-mode router` 退出码 **0**，输出“已切换到路由模式…正在重启”，调用了 `reboot`，`PENDING` 存在，`uci revert` 调用次数 **0**。
     - `/tmp/uci_calls.log` 显示失败后脚本继续执行了 `network.wan.ipaddr`、`netmask`、`gateway`、`dns`、`dhcp.lan.ignore=0`、`ra=server`、`dhcpv6=server`、`firewall.@zone[1].input=REJECT`，最后执行了 `uci commit`。
     - 落盘 `/etc/config/network` 里 `config interface 'wan'` **没有 `option proto`**（有 `device lan4`、`ipaddr 192.168.1.13`），netifd 无 proto 无法拉起 WAN → 重启后 WAN 断网。
  2. **注入一次性 `set network.lan.ipaddr=192.168.2.1` 失败**（`t3b2.log`）：
     - `x3-mode router` 返回 0 并 `reboot`；落盘 `lan.ipaddr` 保持 `192.168.1.13`，而 `wan` 的 `ipaddr` 被写成 `192.168.1.13` → **LAN（br-lan）与 WAN（lan4）同时配置为 `192.168.1.13/24`** 同一网段重复 IP（lan4 物理接光猫 192.168.1.x 网络），ARP/路由冲突。
  3. **注入一次性 `set dhcp.lan.ignore='0'` 失败**（`t34_extra.log` T3C）：
     - `x3-mode router` 返回 0 并 `reboot`；落盘 `network.lan.ipaddr='192.168.2.1'`，但 `dhcp.lan.ignore` 仍为 **`1`**（dnsmasq `no-dhcp-interface` 关闭 LAN DHCPv4）→ 客户端在 `192.168.1.x` 收不到新网段 DHCP，静态配旧 IP 也跨网段失联（典型客户端锁死窗口，只能靠 PENDING 到期回退救命）。
  4. **注入部分 `uci commit` 失败（`network` 已真实写入 `/etc/config/network`，随后返回 1）**（`t3.log` SUBCASE 2）：
     ```
     x3-mode router EXIT CODE = 1
     stderr: x3-mode: 写入路由配置失败，已回滚，保持 AP 模式
     reboot happened? NO reboot
     PENDING exists? NO PENDING
     on-flash /etc/config/network: 含 option ipaddr '192.168.2.1' 与 config interface 'wan' device 'lan4'（router 配置！）
     on-flash /etc/config/dhcp: option ignore 1（dhcp 未提交）
     ```
     外层执行了 `uci revert network dhcp firewall`，但 `network` 已在子 shell 的 `uci commit` 内写入 `/etc/config/network`，`uci revert` 只清 `/tmp/.uci/network` 未提交 delta，**不会把已落盘的文件改回去**。脚本却删掉了 PENDING、退出 1、不重启并宣称“已回滚，保持 AP 模式”：内存里暂时还是旧 AP 网络（掩盖了问题），**下次任何原因重启就直接以“`network` 路由配置 + `dhcp` AP 配置”的混搭启动，且 PENDING 已不存在、`bootcheck` 不会回退**。若混搭导致失联则永久锁死在坏配置上。
- **关于现实触发概率的客观说明**：所有 `uci set` 的字面值本身合法，单条失败多见于 `/tmp/.uci` tmpfs 写入失败/内存不足/临时性 I/O 异常或并发 uci 写入冲突；而这类“资源紧张/写入异常”恰恰就是设计原子回滚要防的场景。当前实现恰恰在这类场景下把“可回滚的中途失败”变成“已部分提交”。原 Round-1 `P1-3` 即因半提交风险定级 P1，本项为其核心未闭环点，维持 **P1**。

---

### [P1] NEW-3 `write_default_ap()` 无条件 `return 0` 吞掉所有 `uci`/`commit` 失败，且 `do_ap` / `revert_to_ap_and_reboot` 在兜底写 AP 前先删 PENDING → 写盘失败仍 `reboot` 进未确认的旧路由配置并永久丢失自动回退
- **标准条目**：
  - `[P1] NEW-3 write_default_ap 假成功 + 兜底前删 PENDING 导致失败后重启进旧路由配置 | usr/sbin/x3-mode:120-137（:136-137）、:225-233（:226,:231）、:318-323（:319） | write_default_ap 对所有 uci set/add_list/commit 不检查返回码且最后无条件 return 0；do_ap 与 revert_to_ap_and_reboot 在调用 write_default_ap 之前先 rm -f PENDING。当备份缺失/损坏且 overlay 写失败/满导致 commit 失败时，write_default_ap 仍返回 0，调用方打印已写回默认 AP 并 reboot，闪存里仍是旧 router 配置且 PENDING 已删，后续开机不再回退 | chroot 故障注入 uci commit 失败 + 无备份跑 x3-mode ap --force：实测退出 0、输出“已写回默认 AP 桥接配置”、PENDING 不存在、/etc/config/network 仍为 lan 192.168.2.1 + wan、mock reboot 被调用（t4.log CASE 3）；bootcheck 超时回退路径同构（revert_to_ap_and_reboot） | write_default_ap 用显式 && / || return 1 串联所有 uci 写并检查 uci commit network/dhcp/firewall 成功后才 return 0；把 rm -f "$PENDING" 移到确认配置已成功写盘后（或保留 PENDING 直到 sync 后 reboot 前且仅在写入成功分支删）；写入失败绝不 reboot 进已知坏状态，保留 PENDING 并 logger 高优先级告警`
- **相关代码**（`usr/sbin/x3-mode`）：
  - `write_default_ap`（120-137 行）：
    - 全部 `uci set` / `uci add_list` 未检查失败（`delete` 有 `|| true`，`set`/`add_list` 连 `|| return 1` 都没有）；
    - 第 135 行 `[ -n "$z" ] && uci set firewall.@zone[$z].input='REJECT'` 若 `z` 为空返回 1，随后第 136 行 `uci commit` 与第 137 行 `return 0` —— **无论前面任何命令或 `uci commit` 是否失败，第 137 行都无条件返回 0**。
  - `do_ap`（220-234 行）：
    - 221-223 行：`restore_from_backup` 成功分支在成功后 `rm -f "$PENDING"` ✓（这部分对）。
    - 225-229 行（备份损坏分支）：第 **226 行先 `rm -f "$PENDING"`**，第 227 行 `write_default_ap || { … exit 1; }` —— `write_default_ap` 因无条件 `return 0` 永远不会进 `||` 块。
    - 230-234 行（无备份分支）：同样第 **231 行先 `rm -f "$PENDING"`**，第 232 行 `write_default_ap || …` 失效。
    - 235 行：`sync; reboot` 直接执行。
  - `revert_to_ap_and_reboot`（311-327 行，`bootcheck` 超时回退用）：
    - 第 **319 行 `rm -f "$PENDING"`** 在 `write_default_ap`（320 行）之前；
    - `if write_default_ap; then sync; reboot; return 0; fi`（320-323）：`write_default_ap` 恒真 → 走到 `reboot`；只有非零时才走 325-326 `logger` + `exit 1`（死代码式保护，对 `uci` 写失败完全失效）。
- **chroot 实测复现**（`results/t4.log` CASE 3）：
  - 前置：闪存 `/etc/config/network` 为 `lan.ipaddr='192.168.2.1'` + `wan 192.168.1.13`，`/root/x3-mode-pending` 存在，`/root/x3-mode-backup.tar` 不存在；注入 `uci commit` 失败（`uci set` 仍可写 `/tmp/.uci` delta）。
  - 实测输出：
    ```
    do_ap exit code = 0
    stdout: 已写回默认 AP 桥接配置
    fault.log: INJECTED commit failure
    PENDING exists after failed write_default_ap? NO (deleted!)
    /etc/config/network on flash: option ipaddr '192.168.2.1' / option ipaddr '192.168.1.13'（仍是路由配置！）
    reboot called: reboot at epoch=1798868960
    ```
  - `revert_to_ap_and_reboot` 走完全相同的 `rm -f "$PENDING"` → `write_default_ap`（恒返 0）→ `sync; reboot` 序列（319-322 行），故 `bootcheck` 5 分钟超时回退在 overlay 写失败时也会同样假成功重启进未确认路由配置并丢掉 PENDING。此外 `revert_to_ap_and_reboot` 在 312 行 `if [ -f "$BACKUP" ] && restore_from_backup; then` 条件中调用 `restore_from_backup`（继承 `EV_TESTED`），函数内部 `rm -rf`/`mkdir` 不会因 `set -e` 早退（这点是侥幸正确，因为脚本写了显式 `if cp -a` 判断 `_rc`）。
- **修复建议**：
  1. `write_default_ap` 所有 `uci` 写操作用 `|| return 1`（或放在不用 `set -e` 依赖的显式 `&&` 链里），最后分别检查 `uci commit network && uci commit dhcp && uci commit firewall || return 1`，通过后才 `return 0`；对 `zone_wan` 找不到也应给出明确处理（至少 `logger` 告警，不要静默跳过或污染 `$?`）。
  2. **绝不提前删 PENDING**：只有在 `restore_from_backup` 成功、或 `write_default_ap` 真实校验 commit 成功后，才 `rm -f "$PENDING"`；若写入失败，保留 `$PENDING`（使下次开机 `bootcheck` 仍能再次尝试回退）并 `logger -p daemon.err` 高优先级告警，**不要 `reboot` 进已知未恢复的坏配置**（或 reboot 进安全模式/failsafe 前确保 PENDING 保留）。
  3. 与 `RES-P1-1`（`restore_from_backup` 原子目录交换）一起修，避免 `restore_from_backup` 把 `/etc/config` 删残后再把烂摊子交给 `write_default_ap`。

---

### [P2] NEW-4 `router_prefer4_leave()` 在 `uci commit` 前先 `rm -f "$RA_SAVE"`，且失败被吞：`x3-ipv6 on` 仍写 `mode=on`、删 nft 表并报成功，`RA_SAVE` 已丢导致之后重试也永远恢复不了原 `ra/dhcpv6`
- **标准条目**：
  - `[P2] NEW-4 router_prefer4_leave 提前删 RA_SAVE 且失败被吞导致 RA 永久无法恢复 | usr/sbin/x3-ipv6:115-130（:121 rm RA_SAVE、:124-129 失败分支）、:172-179 | leave 在 uci commit 成功前先 rm -f RA_SAVE，失败分支只 uci revert + logger（函数最终返回 logger 的状态 0），调用处 if is_router; then router_prefer4_leave; fi 不检查返回值，随后 apply on 删表成功并 write_mode on，最终打印 on 已生效退出 0；结果闪存 ra/dhcpv6 仍是 disabled、RA_SAVE 已删，清障后重跑 x3-ipv6 on 也因 RA_SAVE 不存在而直接跳过恢复，路由器 LAN 的 RA/DHCPv6 永久关闭却显示 mode=on | chroot 实测（t6.log T6.3）：先成功 prefer4（RA_SAVE=server/server, ra=disabled），注入 commit 失败后执行 x3-ipv6 on 返回 0 并打印“on 已生效”，mode=on、RA_SAVE 不存在、ra/dhcpv6 仍 disabled；清除 commit 故障后重跑 x3-ipv6 on 返回 0 但 ra/dhcpv6 依然 disabled | router_prefer4_leave 改为：先 uci set + uci commit dhcp 成功后再 rm -f RA_SAVE；失败时保留 RA_SAVE、logger 告警并 return 1；主流程根据恢复结果决定：恢复失败则不得 write_mode on、返回非零报错（或先完成 UCI 侧恢复成功后再 apply on 删表写 mode）`
- **代码定位**：
  - `usr/sbin/x3-ipv6:115-130`：第 118-120 行解析 `ra`/`v6`；第 **121 行 `rm -f "$RA_SAVE"` 在任何 `uci` 操作之前**；124-129 行失败时 `uci -q revert dhcp` + `logger ...`，`logger` 返回 0，因此函数返回 **0**。
  - `usr/sbin/x3-ipv6:172-179`：
    ```sh
    else
        ensure_bridge_ra
        if is_router; then
            router_prefer4_leave
        fi
    fi
    if apply "$1"; then
        write_mode "$1" || ...
    ```
    `router_prefer4_leave` 没有返回值检查；`apply on` 只检查 nft 表删除（与 UCI `ra/dhcpv6` 无关），只要 nft 删表正常就写 `mode=on` 并 `echo "x3-ipv6: on 已生效…"`。
- **chroot 实测（`results/t6.log` T6.3 原文）**：
  ```
  after successful prefer4: mode=prefer4, ra=disabled, RA_SAVE=ra=server v6=server
  first 'x3-ipv6 on' rc=0
  x3-ipv6: on 已生效（正常 IPv6：上游 RA/DHCPv6 直通）
    MODE_FILE=on, nft_table_exists=no
    dhcp.lan.ra=disabled, dhcp.lan.dhcpv6=disabled (still disabled?)
    RA_SAVE exists after failed restore? NO-DELETED
  retry 'x3-ipv6 on' after commit fault cleared rc=0
    MODE_FILE=on, dhcp.lan.ra=disabled, dhcp.lan.dhcpv6=disabled  <-- STILL DISABLED permanently!
  ```
- **修复建议**：`RA_SAVE` 的删除必须是 `uci commit dhcp` 成功之后的收尾动作；恢复失败时 `return 1` 并让 `on` 主流程中止或明确报错、不写 `mode=on`（推荐顺序：先恢复 UCI `ra/dhcpv6` 成功 → 再 `apply on` 删 nft 表 → 最后 `write_mode on`，保持三者一致）。同理 `router_prefer4_enter` 失败时也应返回非零供调用者决定是否继续应用 nft 规则（见 NEW-6）。

---

### [P2] NEW-5 `router_prefer4_enter()` 见 `RA_SAVE` 已存在就直接 `return 0`，跳过重强制 `ra/dhcpv6=disabled` → 重复 `prefer4` / `init` restart / 跨模式残留 `RA_SAVE` 时，router `prefer4` 本机仍在发 RA/DHCPv6
- **标准条目**：
  - `[P2] NEW-5 router_prefer4_enter 因 RA_SAVE 存在而跳过禁用本机 RA/DHCPv6 | usr/sbin/x3-ipv6:100-106（:101 早退）、:167-171、etc/init.d/x3-ipv6:8-10、usr/sbin/x3-mode:214-236 | router_prefer4_enter 首行 if [ -f RA_SAVE ]; then return 0; fi 把“备份文件已存在”误当成“UCI 已经处于 disabled 且当前偏好已生效”；当 RA_SAVE 存在但当前 dhcp.lan.ra/dhcpv6 为 server 时（用户中途改过 UCI、上次 leave 失败前状态、跨模式切换 RA_SAVE 残留于 /etc 等），重跑 prefer4 或重启 S95 应用 mode 都直接跳过 UCI 禁用，本机 odhcpd 继续发 RA/DHCPv6（走 NF_BR_LOCAL_OUT 不被 bridge forward 链拦截），prefer4 在 router 下失效 | chroot 实测（t6.log T6.4）：router 下 prefer4 后手工/外部把 ra/dhcpv6 改回 server，再跑 x3-ipv6 prefer4 返回 0、mode=prefer4，但 dhcp.lan.ra 与 dhcpv6 仍为 server；RA_SAVE 在 /etc 持久存留跨重启不失 | router_prefer4_enter 只在 [ -f "$RA_SAVE" ] 时不覆盖保存旧值（保护原始备份），但无论 RA_SAVE 是否存在都必须执行“确保当前 ra/dhcpv6 为 disabled 并 commit”（仅在当前值不是 disabled 时才 set+commit+重启 odhcpd）；幂等判断应基于 UCI 当前值而非 RA_SAVE 文件是否存在`
- **代码与场景说明**：
  - 当前代码（`x3-ipv6:101-105`）：`if [ -f "$RA_SAVE" ]; then return 0; fi` 意图是防止重复 `prefer4` 覆盖掉首次保存的 `server` 原值（这个“不覆盖备份”意图是对的），但它连带跳过了 106-112 行的 `uci set ... disabled` 执行。
  - **纯 CLI/现实可达路径举例**：
    1. 在 router 下运行 `x3-ipv6 prefer4` → 生成 `/etc/x3-ipv6.ra.save`（在 `/etc` 下，不在 `/etc/config` 里）。
    2. 执行 `x3-mode ap` 切回 AP：恢复 `/etc/config` 备份并 reboot，**`x3-mode` 不删也不清 `/etc/x3-ipv6.ra.save`**（`do_ap` 只处理 `/etc/config` 和 `/root/x3-mode-*`）。
    3. 之后再次执行 `x3-mode router`：`do_router` 强制写 `dhcp.lan.ra='server'`、`dhcp.lan.dhcpv6='server'` 并重启。
    4. 重启后 `S95x3-ipv6` 读 `MODE_FILE`（若仍为 `prefer4`）调用 `x3-ipv6 prefer4` → `is_router` 为真调 `router_prefer4_enter` → 看到旧 `RA_SAVE` 直接 `return 0` → `ra/dhcpv6` 保持 `server`，本机 odhcpd 发 RA，router `prefer4` 名不副实。
    同理管理员在 prefer4 期间用 LuCI 改了 LAN IPv6 设置后重跑 `x3-ipv6 prefer4` 或 `init.d/x3-ipv6 restart` 也会触发。
- **chroot 实测（`results/t6.log` T6.4）**：
  ```
  before re-running prefer4: ra=server, RA_SAVE exists=yes
  re-run x3-ipv6 prefer4 rc=0 mode=prefer4
    dhcp.lan.ra=server, dhcp.lan.dhcpv6=server <-- still server (local RA NOT suppressed despite prefer4 active)
  ```
- **修复建议**：
  ```sh
  router_prefer4_enter() {
      if [ ! -f "$RA_SAVE" ]; then
          # 仅首次保存原值（原值为空时记录默认 server 更贴近语义）
          _ra=$(uci -q get dhcp.lan.ra 2>/dev/null); [ -n "$_ra" ] || _ra=server
          _v6=$(uci -q get dhcp.lan.dhcpv6 2>/dev/null); [ -n "$_v6" ] || _v6=server
          { printf 'ra=%s\n' "$_ra"; printf 'v6=%s\n' "$_v6"; } > "$RA_SAVE.tmp" && mv "$RA_SAVE.tmp" "$RA_SAVE" || { rm -f "$RA_SAVE.tmp"; return 1; }
      fi
      _c_ra=$(uci -q get dhcp.lan.ra 2>/dev/null)
      _c_v6=$(uci -q get dhcp.lan.dhcpv6 2>/dev/null)
      if [ "$_c_ra" = "disabled" ] && [ "$_c_v6" = "disabled" ]; then return 0; fi
      if uci -q set dhcp.lan.ra='disabled' && uci -q set dhcp.lan.dhcpv6='disabled' && uci -q commit dhcp; then
          restart_odhcpd_if_running
          return 0
      fi
      uci -q revert dhcp 2>/dev/null
      logger -t x3-ipv6 "router prefer4: failed to disable local ra/dhcpv6"
      return 1
  }
  ```
  （注意：若 `uci commit` 失败时是否删除本次新建的 `RA_SAVE` 要谨慎——如果本次新建后设置失败，`RA_SAVE` 存的是 `server`，删掉它或不删都可以重试，但绝不能在下次 `on` 时误删后丢值，与 NEW-4 的“成功后删”规则保持一致即可。）

---

### [P3] NEW-6 router 模式 `prefer4` 先改 UCI 禁本机 RA/DHCPv6 再执行 nft `apply`：nft 失败时 `mode` 文件仍为 `on`、`status` 报 `mode=on`，但本机 `ra/dhcpv6` 已变成 `disabled`（且报错文案误导为 AP 桥接）
- **标准条目**：
  - `[P3] NEW-6 x3-ipv6 prefer4 在 nft apply 失败时 mode 文件与本机 RA 状态不一致 | usr/sbin/x3-ipv6:167-188（:168-171 先 ensure_bridge_ra/router_prefer4_enter，:178 apply，:186-187 失败提示） | prefer4 分支先执行 router_prefer4_enter 提交 ra/dhcpv6=disabled 并重启 odhcpd，然后才执行 apply(nft)；nft 失败时 exit 1 且不更新 MODE_FILE（保持旧值 on），造成 /etc/x3-ipv6.mode=on、nft 无 x3ipv6 表，但路由器本机 ra/dhcpv6=disabled 被关闭；且失败 stderr 只提“AP 桥接 RA 去竞争已执行”，在 router 模式下描述错误 | chroot 实测（t6.log T6.2）：router 网络下 mode=on，注入 nft -f 失败运行 x3-ipv6 prefer4 返回 1，MODE_FILE=on、status 输出 mode=on rules=0 topo=router，而 uci get dhcp.lan.ra/dhcpv6 均为 disabled，RA_SAVE=server/server 已写入，odhcpd 已被 restart | 调整顺序或回滚副作用：apply(nft) 与 UCI 变更尽量做成“任一步失败可逆”——可在 apply 前先记录 UCI 变更标记，apply 失败时若执行过 router_prefer4_enter 则调用恢复逻辑回滚 ra/dhcpv6（或仅当 apply 成功后再执行 router_prefer4_enter，并在 nft 已生效但 UCI 失败时回删 nft 表或明确告警并写一致状态）；报错文案按 is_router 区分 router 与 AP 说明`
- **chroot 实测（`results/t6.log` T6.2）**：
  ```
  x3-ipv6 prefer4 rc=1 (expected non-zero)
  x3-ipv6: nft 规则应用失败（nft 不可用？mode 仍为 on；注意 AP 桥接 RA 去竞争已执行）
  MODE_FILE content = on
  dhcp.lan.ra = disabled, dhcp.lan.dhcpv6 = disabled  <-- local RA disabled although mode=on!
  RA_SAVE exists? YES, content: ra=server v6=server
  x3-ipv6 status output: mode=on rules=0 topo=router
  ```
- **为什么定 P3 而不是 P2/P1**：该路径要求 `nft -f` 失败（正常固件 nft 1.1.7 + 内核 6.18.64 下语法/规则均合法，概率低）；且 `RA_SAVE` 文件仍在，用户执行一次 `x3-ipv6 on`（或下次非关机中断的启动 `S95` 读 `mode=on` 调 `x3-ipv6 on`）会走 `router_prefer4_leave` 把 `ra/dhcpv6` 恢复为 `server/server`（在 NEW-4 修复后能可靠恢复）。但它在本会话内确实造成了用户可见的 `status mode=on` 与实际 LAN 无 IPv6 RA 不一致，且提示文案把 router 用户误导成“AP 桥接去竞争”。修复顺序即可低成本消除。
- **AP 模式同类情况说明**：AP 下 `prefer4` 失败时 `ensure_bridge_ra` 已经把 `ra/dhcpv6` 关为 `disabled` 并保留——这是**有意的安全策略**（AP 本就不该发竞争 RA，失败提示也明确写出了“注意 AP 桥接 RA 去竞争已执行”），属合理设计，不计缺陷。

---

### [P4] NEW-7 `x3-mode` 定时器未绑定 PENDING 时间戳身份、`confirm` 不清理后台 timer、`bootcheck` 无防重入：非重启替换 PENDING 或并发重复 `bootcheck` 时旧 timer 可提前回退新状态/并发恢复竞争（附：任务所述纯 CLI 假设场景经实测不可达的澄清）
- **标准条目**：
  - `[P4] NEW-7 bootcheck timer 身份不绑定与 confirm/bootcheck 并发清理缺失 | usr/sbin/x3-mode:343-350（:346 仅查 -e）、:358（confirm 仅 rm PENDING）、:80-106（restore 无锁） | (a) 后台 timer 只检查 [ -e "$PENDING" ] 而不核对 PENDING 内 ts 是否仍是启动时那个 ts；confirm 只删 PENDING 不杀 timer 进程，bootcheck 重复调用会叠加多个 timer；(b) 正常 CLI “router→confirm→router” 不会产生旧 timer 杀新 PENDING（首次 router 已 reboot 杀旧 timer；重启后第二次 router 因 cur_mode=router 在第 141 行早退“已是路由模式”不写新 PENDING 也不 reboot——已实测确认）；但若 PENDING 在不重启的情况下被替换为新 ts（如人工维护、外部脚本重标记、reboot 失败后重建）或旧 timer 尚在时又发生 bootcheck，旧 timer 到点只看文件存在而提前回退新窗口，多个 timer 并发还可能同时进入 restore_from_backup 竞争 rm/cp /etc/config | t5.log T5.3 实测第二次 router 输出“已是路由模式”且不重启不建 PENDING；T5.4 实测旧 timer（剩 2s）在 PENDING 被改写为新 ts 后第 3s 触发回退（reboot、删新 PENDING），新 300s 窗口被提前终止；t5b 实测 confirm 后 sleep 200 进程仍在跑 | timer 子 shell 启动时记录 my_ts=$(cat "$PENDING")，到点先核对 [ -e "$PENDING" ] && [ "$(cat "$PENDING" 2>/dev/null)" = "$my_ts" ] 再回退；confirm 读取并 kill 保存的 timer pid（/var/run/x3-mode-timer.pid）并 rm pidfile；bootcheck 用 mkdir 原子锁去重防多 timer 并存；restore_from_backup 加 mkdir 锁防止并发恢复`
- **对任务具体疑问的正面回答（区分可达与不可达，避免虚报）**：
  1. **任务问**：`do_router` 把 PENDING 写在 uci 改动前、成功后 reboot 不删 PENDING → `bootcheck` 从切换时刻算 `300 - elapsed`（含重启耗时），重启花 ~120s 就只剩 ~180s，是否符合预期？
     - 代码实测（`t5.log` T5.1）确实如此：`bootcheck` 用 `now - ts` 计算已过去秒数，`wait_s = 300 - elapsed`（下限 0，超过 300 立即回退），窗口起点是 `x3-mode router` 写 PENDING 的时刻而非重启完成/用户可 SSH 的时刻。
     - **利弊评价**：绝对截止时间能严格防“用户切换后一直拖着、5 分钟必回退”，重启耗时 1–2 分钟时确认窗口缩短到约 3–4 分钟；这本身可以是一种合理的安全设计（保守回退优于变砖），**但建议把提示文案写清楚**——当前 `do_router` 打印“5 分钟内执行 'x3-mode confirm' 确认”（第 210 行）和 usage 第 9 行容易让用户以为是从“重启完成”后算 5 分钟。建议提示改为“自切换起总计 5 分钟有效（重启占用部分时间，上线后请尽快 confirm）”或在 PENDING 里改为“首次 bootcheck 完成时刻 + 固定 confirm 窗口 + 重启超时上限”两段式策略（二选一，记录为设计说明，不单列缺陷）。
  2. **任务问**：`confirm` 删 PENDING 后后台 sleep 子 shell 仍在跑，`[ -e "$PENDING" ]` 检查能否避免误回退？
     - 实测（`t5.log` T5.2）：`confirm` 后即使等过原截止时间也**没有触发回退**（`reboot.log` 为空），`[ -e "$PENDING" ]` 检查对“单纯删 PENDING 的 confirm”有效 ✓。只是 timer 子 shell / `sleep` 进程会继续睡到原截止时刻才退出（T5b 实测 `confirm` 前后 `sleep 200` pid 不变仍在进程表）。
  3. **任务问**：用户先 `router` 又很快 `confirm` 然后再次 `router`，旧 sleep 看到新 PENDING 而提前回退新切换？
     - **纯 CLI 精确序列实测不可达**（`t5.log` T5.3）：
       - 第一次 `x3-mode router` 会执行 `reboot`（第 211 行），**重启会杀掉此前所有后台 sleep 子 shell**，旧 timer 不可能跨重启存活。
       - 重启进入路由配置后 `network.wan` 和 `lan.ipaddr=192.168.2.1` 已在闪存，用户 `confirm` 只删 PENDING 不改回网络配置；紧接着第二次 `x3-mode router` 命中第 141 行 `[ "$(cur_mode)" = "router" ] && { echo "已是路由模式"; exit 0; }` → 实测输出 `已是路由模式`、退出 0、**不创建新 PENDING、不 reboot**（T5.3 输出 `second router rc=0`、`PENDING after second router? NO`、`reboot count 0`）。
     - **但底层缺陷（timer 只认文件名不认 `ts` 身份）是真实存在的**（`t5.log` T5.4）：模拟旧 PENDING（剩 2s）启动 `bootcheck` 后，在不重启的情况下把 PENDING 改写为新 `ts`（新 300s 窗口），旧 timer 到点仅查 `[ -e "$PENDING" ]` 为真 → 立即回退并删掉新 PENDING，实测第 3s 即触发 `reboot` 和 `new mode not confirmed... reverting`。触发条件是需要“不重启而替换 PENDING”（如外部脚本/运维手工重建 PENDING、`reboot` 命令异常失败后的二次操作、或并发脚本调用）；因此定 **P4 加固项**而非 P1/P2。另外若两次 `bootcheck` 并发（如手工再次执行 `/etc/init.d/x3-mode boot` 或 `/etc/init.d/x3-mode start` 被改过——当前 `start()` 是 `:` 只 `boot()` 调 `bootcheck`），两个 timer 到期同时进入 `restore_from_backup` 会对 `/etc/config` 与 `/tmp/x3-config-prev` 并发 `rm -rf`/`cp -a` 形成竞争，加锁可一并消除。
  4. **`bootcheck` 全局 `set -e` 与 `logger`**：第 347 行 `logger` 在 `if [ -e "$PENDING" ]` 的**循环体内部**（非条件位置，`EV_TESTED` 不生效），所以 `set -e` 对 347 行生效——如果 `logger` 失败确实会在 348 行 `revert_to_ap_and_reboot` 之前中止子 shell。我们专门核查了 `busybox-1.38.0/sysklogd/logger.c`（二进制与固件 sha 一致）：`logger_main` 对 `-t x3-mode "msg"`（不带 `-p`）走 `openlog`→`syslog`→`closelog`→第 142 行 **`return EXIT_SUCCESS;`**，写 syslog 失败不影响退出码，因此真实环境 `logger` 恒返回 0，**不会因此漏回退**（我们注入了 mock `logger` 失败能阻断回退，但已明确这是人为注入、真实 busybox 不可达，不计为缺陷；仍建议把 `logger ... || true` 写上以彻底免疫未来替换日志工具）。

---

### [P4] NEW-8 `30-x3-flowtable` 锁目录在后台子 shell 被 SIGKILL / 未 trap TERM 的 SIGTERM 终止时残留并永久阻断后续 reload；`phy*-ap[0-9]*` glob 误匹配 `.sta` 接口与注释不符
- **标准条目**：
  - `[P4] NEW-8 flowtable hotplug 锁目录非崩溃安全与 STA glob 误匹配 | etc/hotplug.d/net/30-x3-flowtable:8-10（phy*-ap[0-9]*）、:12-18（LOCK mkdir 与 EXIT trap） | (a) LOCK 在 /tmp（tmpfs，重启清空），后台子 shell 若被 SIGKILL 杀掉或未捕获的 SIGTERM 杀死时 busybox ash 不执行 EXIT trap，锁目录残留至重启，此后所有 phy*-ap* add 事件都在 mkdir LOCK 失败后 exit 0，永久不再重载 fw4 flowtable（直到重启或人工删锁/reload）；(b) shell glob 末尾 * 会匹配 .sta1 等后缀，phy0-ap0.sta1/phy1-ap1.sta2 均命中 case，与第 5-6 行注释“Only primary AP interfaces… STA interfaces do not…”矛盾，STA 接口 add 时会额外触发一次延时 fw4 reload | chroot 实测（t8.log T8.3/T8.4/T8.5）：正常 add 脚本 0s 返回、15s 后恰好 1 次 firewall reload 且锁被清理；模拟 kill -9 后台子 shell 后锁目录仍在，随后触发 phy1-ap0 add 返回 0 且不调度 reload；case 实测 phy0-ap0.sta1 与 phy1-ap1.sta2 均 MATCHES；另实测 busybox ash 后台子 shell 无 TERM trap 时 SIGTERM 立即死且不跑 EXIT trap | 锁目录内写入 $$ 子 shell pid，mkdir 失败时读取旧 pid 并检查 /proc/<pid> 是否存在（或记录锁创建 epoch，超过例如 120s 判陈旧），若陈旧则 rm -rf 旧锁并重试一次 mkdir（注意检查重试 mkdir 仍须成功才继续，保持原子互斥）；若希望 TERM 时也立即清锁可用“trap 'exit 1' TERM INT HUP”配合 sleep 15 & wait $!（已实测可立即中断等待执行 EXIT trap），但最关键的是陈旧锁自愈；匹配规则先排除含点接口：case "$INTERFACE" in *.*) exit 0 ;; phy*-ap[0-9]*) ;; *) exit 0 ;; esac 并修正注释`
- **核实结论（已排除“未 trap HUP 会被 SIGHUP 杀掉”的担忧）**：
  - procd `hotplug-dispatch.c:93-146`：对每个 hotplug 脚本 `fork` 后子进程 `patch_stdio("/dev/null")` 再 `execve("/bin/sh", ["-c", ". /lib/functions.sh\n. <script>\n"], envp)`；`hotplug_done` 在直接子进程退出后设 50ms 定时器调度下一个脚本（`queue` 或直接 glob 逐个执行，源码无 `killpg`/`kill(pid, SIGHUP)`）。脚本的后台子 shell 用 `>/dev/null 2>&1` 重定向（第 18 行），不持有父进程任何管道/控制台 fd，因此父脚本退出后子 shell 安然跑满 15s 完成 reload（`t8.log` T8.5 实测 16s 后 `firewall_reload.log` 恰好 1 条且锁目录已被清理）。Round-1 线上 `flowtable ft` 已含双频 AP 也佐证链路正常。
- **定 P4 理由**：`/tmp` 是 tmpfs，重启自动清空；正常 shutdown 不会只杀这个子 shell 而留着整机继续运行（`STATE_HALT` `kill(-1, SIGKILL)` 后紧接 reboot/halt）。要造成长期残留需要系统在运行中对该子 shell 恰好 `kill -9`（如人工排障误杀或 OOM killer 选中），概率低，影响也只是新 AP netdev 不再自动加入 hw flowtable（性能/卸载覆盖问题，可手工 `/etc/init.d/firewall reload` 或重启恢复，不断网）。sta 后缀误匹配仅多触发一次幂等 `firewall reload`（fw4 重读真实桥端口，不会把 STA 错塞进桥），属卫生项。

---

### [P4] NEW-9 `15_odhcpd` 第 47 行顶层 `local` 依赖“调用者必须在函数内”：正常首启已实测安全，但手工 `sh` 直接执行会 rc=2 中止且不被 `boot` 删除；建议 ROM `config odhcpd` 顺手补齐 `piodir`/`hostsdir` 使首启零改动
- **标准条目**：
  - `[P4] NEW-9 15_odhcpd 顶层 local 的非函数上下文脆弱性与 ROM odhcpd 段可补 piodir/hostsdir | etc/uci-defaults/15_odhcpd:46-48,85-88（:47 local 在 if 顶层而非函数内）、etc/init.d/boot:14-19、etc/config/dhcp:49-53 | stock 15_odhcpd 第 47 行 local commit hostsfile piodir piofolder 位于脚本顶层 if 块内而非函数内：busybox ash 在 localvar_stack 为空时报 local: not in a function 并以 rc=2 立即终止脚本（即使无 set -e）。正常首启由 boot()→uci_apply_defaults() 函数内 source 执行，localvar_stack 非空故实测成功并删除；但若在首启删除前被非函数上下文直接执行（如管理员手工 sh /etc/uci-defaults/15_odhcpd，或自定义非函数 uci-defaults runner）则 rc=2 失败，而 boot 第 15 行 ( . ... ) && applied=... 只记录 rc=0 的文件导致该脚本永不被删（每次开机重复失败）；M5 因 ROM 无 odhcpd 段走 90-139 无 local 分支不会触发，M6 加 config odhcpd 段后使该分支成为必经路径 | 实测 busybox ash -c 'local a b' -> rc=2；直接顶层 source 实测 15_odhcpd rc=2 且保留在 uci-defaults；chroot 跑真 /etc/init.d/boot boot 实测 rc=0、自动补 piodir=/tmp/odhcpd-piodir 和 hostsdir=/tmp/hosts 并删除 15_odhcpd、lan ra/dhcpv6 保持 disabled（t1.log 顶层反例 vs t1b.log 真 boot 正例） | ROM etc/config/dhcp 的 config odhcpd 'odhcpd' 段直接补上 option piodir '/tmp/odhcpd-piodir' 与 option hostsdir '/tmp/hosts'（与 15_odhcpd 默认值一致）：这样首启时 15_odhcpd 计算 commit=0、不执行 uci commit dhcp 修改 lan 文件、直接 exit 0 被删除；日常切勿手工以非函数上下文直接 sh 15_odhcpd（或在排障脚本里包一层函数调用 source）`
- **为什么正常首启完全没问题（避免误读为 P1/P2）**：
  - 我们先用顶层脚本片段直接复刻 `boot` 的 for 循环（不在函数里）跑 `15_odhcpd`，得到 `local: line 47: not in a function`、`rc=2`、未被删除（`results/t1.log`）——这促使我们核查 `boot` 的真实调用栈。
  - 随后 chroot 内运行**原封不动**的 `/etc/init.d/boot boot`（`rc.common` 顶层 `$action "$@"` → 函数 `boot()` → 函数 `uci_apply_defaults()` → 第 15 行 `( . "./15_odhcpd" )`）：`localvar_stack` 在函数 `boot`/`uci_apply_defaults` 调用帧里非空，实测 `15_odhcpd` 完整跑完、返回 0、被 `boot` 第 19 行 `rm -f` 删除，`piodir`/`hostsdir` 被正确写入，`ra/dhcpv6/dhcpv4/ignore` 保持不变（`results/t1b.log`）。
  - 查 `busybox-1.38.0/shell/ash.c`：进入任意函数时压入 `localvar_list` 帧（`ash.c:10275-10292`），`local` 仅当 `!localvar_stack` 时报错（`10443-10444` `ash_msg_and_raise_error("not in a function")`）——与上述正反两次实测完全吻合。
  - 因此正常刷机/启动链路**不会触发**该失败，列为 P4 健壮性提示；同时建议 ROM `config odhcpd` 补齐 `piodir`/`hostsdir` 让首启该段变成纯只读检查（`commit=0`）减少一次对 `/etc/config/dhcp` 的 `uci commit` 写。

---

### 本节新增计数核对
- P0：0
- P1：3（NEW-1、NEW-2、NEW-3）
- P2：2（NEW-4、NEW-5）
- P3：1（NEW-6）
- P4：3（NEW-7、NEW-8、NEW-9）
- 合计 9 条，与文末 `NEW_ISSUES: P0=0 P1=3 P2=2 P3=1 P4=3` 严格一致。

---

## 五、Round-1 未闭环残留项详录（`RES-*` 编号；用于 `ROUND1_CLOSURE` 交叉引用，不计入 `NEW_ISSUES`）

> 为避免把 Round-1 已编号问题的残余部分与“新增问题”重复计数，这里把 M6 修完后仍存在的 Round-1 残留按严重度单列为 `RES-*`（共 10 条：P1=1、P2=0、P3=5、P4=4）。每条均给出 `[P?] ... | 文件:行号 | 问题 | 证据/复现 | 修复建议`。

### [P1] RES-P1-1（Round-1 `P1-2` 核心残留）`restore_from_backup()` 仍用 `rm -rf /etc/config` 破坏性目录替换且 `rm`/`mkdir`/`cp` 失败无回滚，失败后 `do_ap` 仍可能在只剩残缺文件的 `/etc/config` 上“假成功”重启（与 `NEW-3` 叠加）

- **标准条目**：
  - `[P1] RES-P1-1 restore_from_backup 非原子目录替换无回滚 | usr/sbin/x3-mode:80-106（:96 rm -rf /etc/config，:97 mkdir 未查 rc，:94-95 /tmp 备份从不用于恢复，:104 return 1 后调用方行为） | restore_from_backup 虽先在 /tmp 解压校验，但第 96 行直接 rm -rf /etc/config（返回码不查），97 行 mkdir -p /etc/config（返回码不查），98 行 cp -a 失败时仅 return 1 而不把已备份的 /tmp/x3-config-prev 拷回；在 OpenWrt overlayfs 上 rm -rf /etc/config 会在 upperdir 留下 .wh.* whiteout 遮蔽 ROM /etc/config/*，且正常重启 /etc/board-base.json 已存在时 lib/preinit/82_config_generate 不再调 config_generate，丢失的 network/dhcp/wireless 不会自动重建 | chroot 实测（results/t4b2.log）：注入 cp -a 拷完 network 后失败，do_ap 进入 write_default_ap 兜底；因 /etc/config/dhcp 已不存在（且有 whiteout 同理遮蔽 ROM），write_default_ap 的 4 次 uci set dhcp.lan.* 全部报 Entry not found，最终 do_ap 退出 0、输出“已写回默认 AP 桥接配置”、删除 PENDING、调用 reboot，而 /etc/config 只有 network（dhcp/firewall/wireless/system/rpcd 全 MISSING）。另 t4.log CASE 2 拷贝即失败时 /etc/config 变完全空目录、do_ap 虽 exit 1 打印“保持现配置不变”但目录已被清空 | 在 /etc 同一文件系统内做原子目录交换而非 rm 目录本身：把归档解到 /etc 下临时目录（mktemp -d /etc/.x3restore.XXXXXX，避免跨文件系统 mv 退化为复制）并校验 4 必需文件与非空；然后 mv /etc/config /etc/.config.bak.$$ 成功后再 mv 新目录为 /etc/config（两次同文件系统 rename 原子操作），若第二步失败立即 mv /etc/.config.bak.$$ /etc/config 回滚；成功后清理备份目录，绝不用 rm -rf /etc/config 或残留 .wh 目录；或在 cp 失败分支立即用 cp -a /tmp/x3-config-prev/. /etc/config/ 恢复并校验`
- **源码细节补充**：
  - `usr/sbin/x3-mode:94-95`：`rm -rf /tmp/x3-config-prev; cp -a /etc/config /tmp/x3-config-prev 2>/dev/null || true` —— 注释写着“Keep a RAM copy of the current config for manual recovery, then swap”，但**全脚本没有任何一行在失败时从 `/tmp/x3-config-prev` 恢复**，纯属人工救火遗留，自动路径无保护。
  - 第 96 行 `rm -rf /etc/config` 和第 97 行 `mkdir -p /etc/config` 都没有 `|| return 1`（虽然 `restore_from_backup` 被 `do_ap` 和 `revert_to_ap_and_reboot` 放在 `if` 条件里从而屏蔽了 `set -e`，不会中途意外退出脚本——但代价正是 `rm`/`mkdir` 失败也会继续往下走，靠最后 `_rc` 判断 `cp` 结果）。
  - **真实 OpenWrt overlayfs 语义放大后果**：`/rom/etc/config` 里有 `dhcp`、`wireless`、`firewall`、`dropbear`、`uhttpd`、`rpcd` 等 10 个文件。`rm -rf /etc/config` 删除的是 overlay 合并视图，内核 overlayfs 在 upperdir 为每个 lower 文件留下 `.wh.<name>` 字符设备白化文件；随后 `mkdir -p /etc/config` 并不会清掉 upperdir 里残留的 `.wh.*`（白化文件属于隐藏 upper 条目，`ls` 看不见但仍在目录里）。所以本 chroot（无 overlayfs、直接物理缺文件）复现出的“`dhcp` 等文件缺失、`uci set dhcp.lan.*` 报 Entry not found”在真机 overlayfs 上**同样成立**（因为 `.wh.dhcp` 依然把 `/rom/etc/config/dhcp` 遮住，路径 `/etc/config/dhcp` 依然不存在）。
  - 重启后能不能靠 OpenWrt 自动生成救回来？我们核实了调用链：只有 `/lib/preinit/82_config_generate:4-15` 调 `/bin/config_generate`，且条件是 `[ -s /etc/board-base.json ] || generate=1`。`board_detect` 会在首启把 `/etc/board-base.json` 写到 overlay `/etc` 持久保存（`/bin/board_detect:3 BASE_CFG=/etc/board-base.json`），因此正常二次开机 `generate` 为空，**不会调用 `config_generate`**；`/bin/config_generate:14` 即便被调用也只补 `network`/`system`，绝不会补 `wireless` 或用户的 `dhcp`/`rpcd` 自定义。若丢的是 `network` 则 netifd 起来没有任何 `config interface`（除手动预置外无 LAN），若像 T4B2 那样 `network` 还在但 `wireless`/`dhcp`/`firewall` 丢失，则机器无 WiFi、DNS/DHCP 配置与防火墙规则全无 → 严重失联。
- **修复要点补充**：`mktemp -d` 默认建在 `/tmp`（tmpfs），跨文件系统 `mv /tmp/... /etc/config` 不是原子 rename 而是复制+删除，所以临时解压目录应建在 `/etc` 所在 overlay 文件系统下（例如 `mktemp -d /etc/.x3restore.XXXXXX`，体积仅几十 KB，解压失败或校验失败在动现有 `/etc/config` 前清理即可），再 `mv` 交换。若坚持用 `/tmp` 解压 + `cp -a`，至少必须：检查 `mkdir`、把新配置先 `cp -a` 到 `/etc/.config.new.$$`（同分区 staging 目录）成功后再 `mv /etc/config /etc/.config.old.$$ && mv /etc/.config.new.$$ /etc/config`（失败回滚 `mv`），绝不在 `cp` 成功前删 `/etc/config`。

---

### [P3] RES-P3-1（Round-1 `P1-1` 残留）`ensure_bridge_ra` 在 AP 模式仍不兜底 `dhcp.lan.ignore='1'`，保留旧/自定义/受损 overlay 升级时 ROM 的 `ignore 1` 与已白化的 `99_x3_setup` 均不会补写

- **标准条目**：
  - `[P3] RES-P3-1 ensure_bridge_ra 不兜底 dhcp.lan.ignore | usr/sbin/x3-ipv6:61-96（仅处理 ra/dhcpv6，从不检查 ignore）、etc/init.d/x3-bridge-ra:7、etc/uci-defaults/99_x3_setup:14-17 | M6 已在 ROM etc/config/dhcp:41 写入 option ignore 1（全新刷机安全），do_router/do_ap 也会正确切换 ignore=0/1；但 sysupgrade 保留 overlay 时 /etc/uci-defaults 已被上次启动删除并在 overlay 留下 whiteout，99_x3_setup 与 15_odhcpd 都不会再跑，overlay 里旧 /etc/config/dhcp 若是缺少 ignore=1 的版本（早期 M3/M4、用户改过或备份覆盖）则 ignore 保持缺省 0；AP 唯一开机会跑的 S34 bridge-ra 只关 ra/dhcpv6 不补 ignore | chroot 实测（t6.log T6.7）：AP 下 uci -q delete dhcp.lan.ignore && uci commit dhcp 后执行 x3-ipv6 bridge-ra，返回后 dhcp.lan.ignore 仍为空（未设=0），ra=relay/disabled 被处理但 IPv4 DHCPv4 不会被 dnsmasq 关闭（dnsmasq init:542 检查 ignore） | 在 ensure_bridge_ra 的 AP 分支把 ignore=1 纳入幂等条件与同一批 uci set / commit：早退条件改为 cur_ra、cur_v6 均 disabled 且 uci get dhcp.lan.ignore 已为 1；否则同一批 uci set dhcp.lan.ra='disabled'、dhcp.lan.dhcpv6='disabled'、dhcp.lan.ignore='1' 后 uci commit dhcp（失败同样 revert + logger）`
- **定级说明（从 Round-1 P1 降为残留 P3）**：Round-1 把主风险定 P1 是因为 ROM 默认没有 `ignore=1`，全新刷机也依赖首启脚本；现在 ROM 默认已有 `ignore=1` 且 `99_x3_setup` 正常执行、当前线上 overlay 也已有 `ignore=1`（Round-1 已实测 live），因此**当前这台设备升级与所有全新刷机都已安全**。残余触发条件收窄为“overlay 里 `/etc/config/dhcp` 恰好缺 `ignore=1` 且保留配置升级”或人为删 `ignore` 的异常场景，因此降定残留 P3；加一行 `uci set` 进现有幂等块即可彻底归零。

---

### [P3] RES-P3-2（Round-1 `P1-3` 第 3 点残留边界）无 RTC 电池且无 NTP 校时时，`sysfixtime` 把墙钟拨回 `/etc` 最新 mtime（≈切换 commit 时刻），跨断电重启的 `now - ts` 几乎不增长，反复 <5 分钟断电重启仍可能永不触发回退

- **标准条目**：
  - `[P3] RES-P3-2 PENDING 时间戳方案在无 NTP/RTC 时的断电重启循环边界 | usr/sbin/x3-mode:153（date +%s 写 PENDING）、:331-342（bootcheck 用 now-ts 计算 elapsed）、etc/init.d/sysfixtime（boot 内 find_max_time 扫 /etc 最新 mtime date -s） | PENDING 写 epoch 秒并按绝对截止时间计算剩余窗口，在“开机到 S99 前 NTP 已把墙钟校准到真实时间”或“设备有 RTC 持久时间”时可跨断电累计真实时间；但 X3 若无有效 RTC，S00sysfixtime 每次开机把钟拨回 /etc 下最新文件 mtime（do_router 的 uci commit 刚更新 /etc/config/*，其 mtime≈PENDING ts），若上游光猫断网/无 NTP 导致 NTP 无法校时，则每次 <5min 断电重启后 bootcheck 算出的 now-ts 仍只有几秒，elapsed 永不累积到 300s，未确认路由配置可跨多次掉电重启一直存活而不自动回退 | 源码证据：etc/init.d/sysfixtime boot() maxtime=$(find_max_time)（find /etc -type f 最新 mtime，不含 /root/PENDING）且 curtime<maxtime 时 date -s @maxtime；x3-mode bootcheck:335 仅当 now>=ts 才累计 elapsed=now-ts。有 NTP 时正常路径与边界均安全（实测 now<ts 时走 wait_s=300 不立即回退也不睡负数，t11c 验证） | PENDING 除首切 epoch 外，再记录“首次进入 bootcheck 的启动标识/开机次数或单调确认窗口起点”——更稳妥做法是用两次机制结合：PENDING 记录切换 epoch ts（用于有校时后的绝对窗口）+ 首次启动后记录 boot 计数器（/etc 或 /root 持久化的尝试次数 n），bootcheck 若 n>=2 且经过若干分钟仍未 confirm 或连续 N 次重启未确认则直接回退；或在确认窗口计时上同时约束‘自首次切换以来最多允许 K 次未确认重启’（Round-1 P1-3 建议的启动计数方案）`
- **客观评价（窗口长短本身非缺陷，见 NEW-7 说明）**：在有 NTP 或 RTC 的正常环境下，`do_router` 写 `ts` → 重启耗时计入窗口 → 剩约 `300 - 重启至 S99 秒数` 的确认时间，这是**固定 5 分钟切换期限**设计，能防反复重启拖延，我们认可其安全取向（只建议文案讲明窗口起点）。残余仅在于 **X3 无 RTC 供电保持 + 无网络 NTP 校时** 这两个条件同时成立时的时钟回拨边界（`sysfixtime` 用的是 `/etc` mtime，而 `PENDING` 写在 `/root` 不贡献 `find_max_time`）。定残留 P3，用持久化启动计数兜底即可彻底闭合。

---

### [P3] RES-P3-3（Round-1 `P2-2` 第 2 段残留；主问题 `stop()` 写 `disabled=1` 已闭环）`x3-wifi24` `start()` 每次开机仍对 flash 做两次 `commit wireless`，且窗口内 `stop()`/掉电会把 `radio0.disabled='1'` 留在持久配置里（随后 disable 服务则不恢复）

- **标准条目**：
  - `[P3] RES-P3-3 x3-wifi24 延迟窗口仍持久化写 flash disabled=1 且每次开机双 commit | etc/init.d/x3-wifi24:13-24（:15 D<=0 commit，:18-19 写 disabled=1 并 commit，:23-24 T+D 写 disabled=0 并 commit）、:31-43（stop 不写 disabled） | stop() 已移除持久化写 disabled（原 P2 主问题已闭环）；但 start() 在 D>0 时仍在 S10 把 wireless.radio0.disabled='1' commit 进 overlay flash，T+D 再 commit 回 '0'，每次正常开机多写 2 次 JFFS2 且 T+D 的无条件 uci commit wireless 会把管理员/其他脚本在窗口内暂存的无关 wireless delta 一并提交；若在 T+D 前执行 x3-wifi24 stop（例如手工 stop、或服务管理调用）或窗口内断电，持久 /etc/config/wireless 里保留的是 disabled='1'：只要下次开机服务仍 enabled 会在 T+D 自愈，但若用户随后 disable 了 x3-wifi24（删 S10 链），下次启动没人再把它改回 0，2.4G 被持久关闭 | chroot 真 rc.common+真 uci 实测（t7.log）：T7-A 正常 delay=2 跑完，grep 统计 commit wireless 共 2 次，pidfile 被 EXIT trap 清理、radio0.disabled 最终 0、wifi up radio0 被调；T7-B 设 delay=30，start 后 stop：子 shell 立即死、pid 文件已删、wifi down radio0 被调，但 uci -q get wireless.radio0.disabled 为 1，/etc/config/wireless 第 10 行 option disabled '1'；模拟 rm S10x3-wifi24 后下次启动 radio0 保持 disabled=1 | 延迟机制全程只改内存 UCI delta、不写 flash：S10 执行 uci -q set wireless.radio0.disabled='1' 但不 commit（libuci 默认读取合并 /tmp/.uci delta，S20 network/wifi 与 hostapd 生成配置时都会看到 disabled=1，而 /etc/config/wireless 文件不变）；T+D 子 shell 执行 uci -q set wireless.radio0.disabled='0'（同样不 commit，覆盖内存 delta 为 0）后执行 /sbin/wifi up radio0。这样 flash 始终是原始 disabled='0'，任何时刻断电/重启/stop/disable 服务都不会留下持久关闭的 2.4G，也不存在把他人 staged delta 误提交的问题；若担心残留 delta 可用 uci -q changes wireless.radio0.disabled 精确清理本键`
- **已验证的正向改进**：
  - `stop()` 只 kill 自己且 cmdline 含 `x3-wifi24` 的 pid（T7-C 实测无关 `sleep` pid 不被误杀）、删除 pidfile、运行时 `wifi down radio0`，不写 UCI `disabled` → Round-1 `P2-2` 的“手工 stop / restart 永久关 2.4G”已解决。
  - `D=0` 时（T7-D 实测）写 `disabled='0'` commit 并直接返回不启 timer；注意若此处 `uci commit` 失败，第 16 行 `return 0` 也会掩盖返回码（`t7` 未注入，代码 13-17 行可见）——若采用上述“全程不 commit”方案，S10 直接 `uci -q set ...` 检查失败可 `logger` 告警即可一并简化。
  - 与首启 `99_x3_setup` 的启动顺序：`S10boot`（内含 `uci_apply_defaults`）与 `S10x3-wifi24` 同 START=10，procd `rcS.c:187` `glob()` 默认按**字典序**排序，`S10boot` < `S10system` < `S10x3-wifi24`（`'b'<'s'<'x'`），所以首启 `uci-defaults` 先于 `x3-wifi24` 完成，两者不会交错覆盖 wireless 文件（无首启竞争）。

---

### [P3] RES-P3-4（Round-1 `P3-9` 残留）`zone_wan()` 未随 `br_dev()` 一起泛化，仍只匹配匿名 `@zone[N]`；对命名 `config zone 'wan'` 返回空并**静默跳过** `wan` zone `input` 策略与 `wwan` 入 zone

- **标准条目**：
  - `[P3] RES-P3-4 zone_wan 不支持命名 zone 且空值静默跳过安全策略 | usr/sbin/x3-mode:21-23（zone_wan 正则）、:134-135、:188-195、:270-275、:291-299 | br_dev 已改为匹配任意 section 引用，但 zone_wan 仍为 sed -n "s/^firewall\.@zone\[\([0-9]*\)\]\.name='wan'$/\1/p" 只返回匿名索引；当管理员把 wan 防火墙 zone 改为命名段 config zone 'wan'（或 LuCI 保存后生成命名段）时 zone_wan 返回空串：do_router 第 189 行 if [ -n "$z" ] 直接跳过设置 wan input（若原 input 为 ACCEPT 如曾开 --wan-admin 或手工设过，就保持 ACCEPT 暴露在 WAN，无任何警告）、write_default_ap 同样不恢复 REJECT、do_wwan 不把 wwan 加进 wan zone（无线 STA 上行缺 NAT/masq 和防火墙策略导致 wwan 上网不通） | chroot 实测（results/t2.log CASE C）：/etc/config/firewall 写 config zone 'wan' option input 'ACCEPT'，执行 /usr/sbin/x3-mode router 返回 0 打印成功，查询 uci get firewall.wan.input 仍为 ACCEPT（未改 REJECT），stdout/stderr 均无 zone 相关告警 | 统一让 zone_wan 返回完整 section 引用并同步修改所有调用点去掉 @zone[...] 包装：zone_wan() { uci show firewall 2>/dev/null | sed -n "s/^firewall\.\([^.=]*\)\.name='wan'$/\1/p" | head -1; }；调用处把 firewall.@zone[$z] 全改为 firewall.$z（例如 uci set firewall.$z.input='REJECT'、uci add_list firewall.$z.network='wwan'，配合真实 uci 验证对匿名与命名引用均有效）；并在 do_router/write_default_ap 中若 z 为空应 stderr + logger 告警（涉及 wan input 安全策略未写入）`
- **实测佐证**（我们已用原生编译的真 `uci` 额外验证 `firewall.$z` 对 `@zone[1]` 和命名 `wan` 引用都能正确解析——`uci` 的 section 引用语法本身接受 `@type[idx]` 与普通命名，因此改成返回完整引用是干净修法；如果只最小改动保留返回索引，则可用 `uci show firewall | sed -n "s/^firewall\.\(@zone\[[0-9]*\]\)\.name='wan'$/\1/p"` 返回含 `@zone[...]` 的完整引用再直接 `firewall.$z`）。

---

### [P3] RES-P3-5（Round-1 `P4-7` 主项未闭环且因 M6 `prefer4` 关本机 RA 而后果加重，建议由 P4 升为 P3）`x3-mode` 跨模式切换仍不同步 `/etc/x3-ipv6.mode` / nft `x3ipv6` 表 / `RA_SAVE`：AP 下持久 `prefer4` 会把 `do_router` 刚设的 `ra=server/dhcpv6=server` 在重启后又关掉，且开机 `S35`→`S95` 之间存在本机 RA “先开后关”窗口

- **标准条目**：
  - `[P3] RES-P3-5 x3-mode 与 x3-ipv6.mode 跨模式状态冲突及启动期 RA 窗口 | usr/sbin/x3-mode:140-236（do_router/do_ap 全文无 x3-ipv6.mode/RA_SAVE/nft 处理）、etc/init.d/x3-bridge-ra:5-7（S34）、etc/init.d/odhcpd:3（S35）、etc/init.d/x3-ipv6:3,5-11（S95）、usr/sbin/x3-ipv6:169-171 | x3-mode router 强制把 dhcp.lan.ra/dhcpv6 设为 server，但不清除既有持久 prefer4 或 nft x3ipv6 表；重启后 S34 x3-bridge-ra 调 ensure_bridge_ra 遇 is_router=true 直接 return 0，S35 odhcpd 按闪存 ra=server/dhcpv6=server 启动并开始发本机 RA（S34→S35 无法拦截）；直到 S95 x3-ipv6 按持久 MODE_FILE=prefer4 调 router_prefer4_enter 才关闭 ra/dhcpv6 并重启 odhcpd。结果：(a) 路由模式 LAN 客户端在 odhcpd 启动到 S95 之间的数十秒窗口能收到 X3 的 RA（RA 生命周期通常为数百秒以上，即使 S95 后关掉了客户端仍保留旧路由/地址），而稳定态 RA 又被关（与 do_router 的 IPv6 server 意图和提示信息冲突）；(b) 跨模式残留的 RA_SAVE（/etc/x3-ipv6.ra.save 不在 /etc/config 内，do_ap 恢复备份或重启都不清理）还会触发 NEW-5 的跳过禁用 | 代码 grep 证实 m6 usr/sbin/x3-mode 不含 x3-ipv6 字符串；启动顺序 S34 < S35(odhcpd) < S95(x3-ipv6) 由 rc.d 软链名与 START=34/35/95 决定；usr/sbin/x3-ipv6:18-20 注释确认 router prefer4 靠关闭本机 UCI ra/dhcpv6，而 S34 bridge-ra 在 router 模式不动作（x3-ipv6:62） | 明确产品语义并二选一：(1) 路由模式默认开 IPv6 服务：在 do_router 成功提交配置阶段（或 S34 前）显式执行 x3-ipv6 on（恢复 RA_SAVE、删除 nft prefer4 表、写 MODE_FILE=on 并 rm RA_SAVE）或清掉持久 prefer4；(2) 若保留用户 prefer4 跨模式意图，则应在 S34（S35 odhcpd 启动前）不只调 bridge-ra，而是直接按 MODE_FILE 应用完整策略（例如 S34 调 /usr/sbin/x3-ipv6 "$(cat /etc/x3-ipv6.mode)"，由 x3-ipv6 内部对 router prefer4 在 odhcpd 启动前就关掉 ra/dhcpv6，这样 odhcpd 首次启动就读 disabled，彻底消除 S35→S95 窗口）；do_ap 也明确清理跨模式 RA_SAVE 残留`
- **评估说明**：Round-1 `P4-7` 时 `prefer4` 在 router 模式只挂 bridge forward nft 规则、不影响本机 RA，所以当时只是 nft 残留观感问题（P4）。M6 给 `prefer4` 增加了 router 模式下主动改 `dhcp.lan.ra/dhcpv6=disabled` 的行为，使旧的“跨模式不同步 `mode`”问题升级为**直接改写路由模式 IPv6 服务状态与启动顺序窗口冲突**，因此建议升为 P3（已在合并待修表中按 P3 计）。注：如果把上面第 (2) 条“S34 直接应用完整持久 `x3-ipv6` mode”落实，还能把 S35 odhcpd 首次启动读到的 `ra` 直接变成正确值，连窗口都不产生。

---

### [P4] RES-P4-1（Round-1 `P2-3` 残留窄边缘）`apply on` 用 `nft list table` 判断存在性时，未区分“表不存在”与 `nft list` 本身的执行错误，导致表仍在却写 `mode=on`

- **标准条目**：
  - `[P4] RES-P4-1 apply on 对 nft list 非不存在错误静默跳过 | usr/sbin/x3-ipv6:134-141（:135 if nft list table bridge "$TBL" ...; then ... fi; return 0） | on 分支改为先 nft list 判断存在再 nft delete（delete 失败会 return 1，比 M5 有改进），但如果 nft list 因非 ENOENT 原因失败（例如瞬时 netlink 错误 ENOBUFS、nft 库异常退出码 2）条件为假会直接落到 return 0，随后 write_mode 写 on 并打印已生效，而 bridge x3ipv6 表和 drop 规则实际还在运行 | chroot 状态机实测（t6.log T6.6）：先 prefer4 使表存在且 mode=prefer4，注入 nft list 返回 2 模拟非 ENOENT 错误后执行 x3-ipv6 on，实测 rc=0、mode 变为 on，但 nft 表仍存在（table_exists=yes）。注：此错误非真实常态故障，为窄边缘错误路径，故定 P4 | 最简洁彻底方案是利用已验证内核 6.18.64 支持 NFT_MSG_DESTROYTABLE 且 ENOENT 返回 0：on 分支也用单条原子 nft -f 批次只做一行 destroy table bridge x3ipv6（与 prefer4 同一 heredoc 风格，无 list 预查、表不存在也成功、删除失败真实返回非零）；或者不用 -f 时用 nft delete table bridge "$TBL" 直接调用并对不存在错误做明确识别，避免 list 与 delete 两步竞态`
- **评价**：`destroy` 已在 `prefer4` 批次中使用且内核源码确认支持，因此 `on` 用同样的单行 `destroy table bridge x3ipv6` 批处理（`nft -f -`）不仅消除 list/delete 两步之间的 TOCTOU 窗口，还顺带解决非 ENOENT 判定混淆，实现只需 4 行，强烈推荐顺手统一。

---

### [P4] RES-P4-2（Round-1 `P4-7` 子项残留）`x3-mode` `usage` 仍用 `sed -n '2,14p'`，漏印第 15 行的 `x3-mode bootcheck` 说明

- **标准条目**：
  - `[P4] RES-P4-2 usage 少印一行 | usr/sbin/x3-mode:362（sed -n '2,14p'） | 帮助范围写死第 2..14 行，而注释第 15 行才是 x3-mode bootcheck（内部）说明，--help/无参输出末尾停在 wwan-off | chroot 实测 t10.log：/usr/sbin/x3-mode --help 输出最后一条用法为 x3-mode wwan-off，无 bootcheck 行，rc=1（bootcheck 内部命令标为内部不印出实际也可接受，仅为与 Round-1 记录对齐） | 若希望保持不对外暴露内部 bootcheck 可维持现状并在 Round-1 关闭说明；若希望完整打印注释头则改 sed -n '2,15p'（纯帮助文案，不影响任何运行逻辑）`
- **说明**：由于第 15 行标的是 `(内部) 开机检查 pending`，不印在对外帮助里其实有合理性；此处仅记录与 Round-1 `P4-7` 子项的精确核对结果（未改代码，但影响可忽略）。

### [P4] RES-P4-3（Round-1 `P4-2` 子项残留）每次开机仍运行 3 次 `ensure_bridge_ra`（幂等早退，仅冗余无功能错误）

- **标准条目**：
  - `[P4] RES-P4-3 ensure_bridge_ra 开机执行 3 次的微小冗余 | etc/init.d/x3-bridge-ra:7（S34 一次）、etc/init.d/x3-ipv6:7,10（S95 start 先 bridge-ra 再调 x3-ipv6 on/prefer4 内部又调 ensure_bridge_ra，见 usr/sbin/x3-ipv6:168,173） | 每次开机 S34、S95 start line 7、S95 x3-ipv6 内部共 3 次调用 ensure_bridge_ra | 源码逐行确认（x3-ipv6:7 与 :10 在 M=on/prefer4 时必走两条路径；x3-ipv6:168/173 内再调一次）。因第 79 行 ra 与 dhcpv6 均 disabled 即早退（幂等无副作用），且 restart_odhcpd_if_running 有 pidof odhcpd 守卫，S34 在 odhcpd(S35) 前不会误把 odhcpd 拉起（这是好改进），实际只在首次改动时做一次 uci commit | 非阻断项；如要精简可删 etc/init.d/x3-ipv6 start 第 7 行的 bridge-ra 预调用（因为紧跟的第 10 行 x3-ipv6 on/prefer4 内部必然先调 ensure_bridge_ra，且 S34 已更早做过一次），保留 S34 与 S95 主体即可从 3 次降为 2 次`
- **说明**：`S34` 那次必须保留（它在 odhcpd `S35` 前兜底旧 overlay 的 `ra=server`）。`init.d/x3-ipv6` line 7 那次完全多余（line 10 内部已包含同样 `ensure_bridge_ra`）。删 line 7 属于顺手的 1 行清理。

### [P4] RES-P4-4（Round-1 `P4-3` 子项残留）`90-x3-wed` 在首启 `kmodloader` 之后才执行 `sed` 更新 `/etc/modules.conf`（ROM 已自带正确参数，仅旧 overlay 首启当次生效时序问题）

- **标准条目**：
  - `[P4] RES-P4-4 90-x3-wed 执行时序在 kmodloader 之后 | etc/init.d/boot:49-53（:51 /sbin/kmodloader，:53 uci_apply_defaults）、etc/uci-defaults/90-x3-wed:6-8、etc/modules.conf | 首启/升级首启时 mt7915e 在 kmodloader 已用旧 /etc/modules.conf 加载，90-x3-wed 随后才 sed 改为 wed_enable=1 npu_rx=0，新参数要下次重启才生效 | m6-rootfs/etc/modules.conf 本身已是 options mt7915e wed_enable=1 npu_rx=0（ROM 自带正确值，全新刷机本次就正确）；只有从很早期 overlay（modules.conf 为旧值）保留配置升级的首启会当次沿用旧参数、第二次重启才纠正 | ROM modules.conf 已保证全新刷机无问题；对保留旧 modules.conf 升级的场景可在 90-x3-wed 若发生 sed 改动后记录提示或（由模块维护者评估）重新加载 mt7915e——考虑到改驱动参数重载无线有扰动，通常保留下次重启生效并在文档注明即可，非本轮阻断项`
- **评价**：与 Round-1 `P4-3` 结论一致，属极低优先级的文档/升级说明项。

---

## 六、`ROUND1_CLOSURE`：对照 Round-1 全部编号与补充批次逐条核销

> Round-1 原报告的编号说明（我们逐字核对过原文件 `/tmp/m5audit_r1/scripts_report.md`）：
> - **P0 = 0**。
> - **P1 = 3**：`P1-1`、`P1-2`、`P1-3`。
> - **P2 = 8**：编号实际是 `P2-1, P2-2, P2-3, P2-4, P2-5, P2-6, P2-8, P2-9` —— **原报告没有 `P2-7`**（从 `P2-6` 直接跳到 `P2-8`，中间插有 `P2-6 补充` 两小节、`更正与补充 P3-1 / P4-5`）。因此 8 条为上述 8 个编号，另将补充小节一并核对。
> - **P3 = 6**：原报告最终计数（第 358 行）取 `P3-2, P3-3, P3-4, P3-6, P3-8, P3-9` 共 6 条；另有 `P3-1`（缺 K 链，原报告正文已降为 P4 卫生项）、`P3-5`（已升级为 `P2-9`）、`P3-7`（经 runtime 实测关闭为 P4）单独说明。我们把这 3 个编号也全部列出，确保零遗漏。
> - **P4 = 9**：原报告最终计数（第 359 行）列的是 `P4-1, P4-2, P4-3, P4-4, P4-5, P4-6, P4-7, P4-8`（8 个 `P4-x`）加上第 9 个条目写的是 `P3-7（restart 生命周期实测汇总…）`（即把降级到 P4 的 `P3-7` 计作了第 9 个 P4）。我们按 `P4-1`…`P4-8` 八项 + `P3-7` + `P3-1` 降级说明逐项给出状态。

### 6.1 P1 × 3（全部部分闭环或带残留；其中 1 个残留 P1 与 2 个相关 NEW P1 见明细）

| Round-1 编号 | 原问题摘要 | Round-2 状态 | 闭环证据 / 剩余问题与去向 |
|---|---|---|---|
| **P1-1** | ROM `dhcp` 缺 `ignore=1`，`ensure_bridge_ra` 不兜底 ignore | **部分闭环（ROM 已闭环，升级兜底残留 P3 → `RES-P3-1`）** | ROM `etc/config/dhcp:41` 已写 `option ignore '1'`；`write_default_ap`（`x3-mode:128`）也设 `ignore=1`；首启 `15_odhcpd` 不再覆盖（见 `P2-9`）。**残留**：`ensure_bridge_ra` 仍不补 `ignore`（`t6.log` T6.7 实测删掉 `ignore` 后跑 `bridge-ra` 仍为空），保留旧/异常 overlay 升级路径有 DHCPv4 抢跑风险（当前线上 overlay 已有 `ignore=1` 故当前设备安全），详见 `RES-P3-1`。 |
| **P1-2** | 破坏性 `rm -rf /etc/config` + `tar -xf` 恢复；备份校验弱；`do_ap` 先删 PENDING；`bootcheck` 坏备份不 fallback | **部分闭环（仍有 P1 级非原子替换残留 `RES-P1-1` 与 NEW-3）** | **已闭环部分**：`backup_valid`/`restore_from_backup` 先解到 `/tmp` 临时目录并验证 `network/dhcp/firewall/wireless` 4 个必需文件存在后才动 `/etc/config`；实测截断 tar 的 `tar -tf` 返回 **0**（busybox tar 确实会漏报截断！），但 `tar -C "$_tmp" -xf` 返回 **1** 且缺 `firewall`/`wireless`，双重检查成功拒绝，未让坏备份直接覆盖 `/etc/config`（`t11` 实测）；`do_ap` 在 `restore_from_backup` 成功分支改为先恢复成功再 `rm -f PENDING`（`221-222`）；`revert_to_ap_and_reboot` 在备份无效时新增了 `write_default_ap` fallback（`318-324`）。**残留**：① `restore_from_backup` 第 96 行仍 `rm -rf /etc/config` 且部分 `cp` 失败不回滚 → 丢 `wireless/dhcp/firewall` 后 `write_default_ap` 修不回（`RES-P1-1`，P1）；② fallback 前仍先删 PENDING 且 `write_default_ap` 假成功导致失败后 reboot 进旧 router 配置（`NEW-3`，P1）。 |
| **P1-3** | `do_router` 无原子性、PENDING 后置、备份原地覆盖、无绝对 deadline 可无限延长回退、`confirm` 孤儿 sleep | **部分闭环（备份原子写/PENDING 前置/deadline 已闭环；`do_router` 半提交仍 P1 见 NEW-2；无 NTP 重启循环边界 P3 见 RES-P3-2；孤儿 sleep P4 见 NEW-7）** | **已闭环**：`PENDING` 提前到改 UCI 前写入（`153`）且内容为 epoch 时间戳；备份写 `$BACKUP.tmp` 后经 `backup_valid` 校验再 `mv -f` 原子替换（`144-149`），截断写不再直接破坏旧备份；`bootcheck` 按 `now - ts` 算剩余秒数且 `now<ts`/非法 `ts` 安全回退为 300s（`331-342`，`t11c` 实测不误立即回退），`confirm` 删 PENDING 后不会误回退（`t5` T5.2）。**残留**：① `do_router` 内层 `set -e` 被 `EV_TESTED` 屏蔽 + `uci revert` 撤不掉部分已提交 package → 半提交后仍 reboot 或删 PENDING（`NEW-2`，P1）；② 无 RTC + 无 NTP 时 `sysfixtime` 回拨墙钟削弱跨断电累计（`RES-P3-2`，P3）；③ `confirm` 不杀 timer，`sleep` 睡到原截止时刻（实测无害但驻留，`NEW-7`，P4）。 |

### 6.2 P2 × 8（及 P2-6 补充）逐条核销（`P2-7` 原报告不存在）

| Round-1 编号 | 原问题摘要 | Round-2 状态 | 闭环证据 / 剩余问题与去向 |
|---|---|---|---|
| **P2-1** | `br_dev` 不兼容命名 device section，fallback `@device[0]` 可能删错 bridge | **已闭环** | `x3-mode:27` 改为 `s/^network\.\([^.=]*\)\.name='br-lan'$/\1/p`。我们用同源码原生编译的真 `uci` 验证：`cli.c:685` 默认 `flags = CLI_FLAG_SHOW_EXT`（`94` 行未开时才用 `s->e.name`，111-128 行在 `s->anonymous` 时格式化 `@%s[%d]`），故默认 `uci show network` 输出 **`network.@device[0].name='br-lan'`**（内部 `cfg020f15` 只在 `uci -X show` 时出现，且实测 `network.cfg020f15` 传给 `uci get/set/add_list` 同样可用）。`br_dev` 正则 `[^.=]*` 能完整匹配 `@device[0]` 与命名 `br_lan`。chroot 实测 `br-lan` 在 `@device[1]` 时 `router` 只改 `@device[1]` 的 ports 为 `lan1 lan2 lan3`、不动 `@device[0]`（`ethX` 原样保留，`t2.log` CASE A）；命名 `br_lan` 也正确（CASE B）；fallback `@device[0]` 在采用前先验证 `uci -q get network.@device[0].name = br-lan`，否则报错退出并清理 PENDING（`111-119, 155-162`）。 |
| **P2-2** | `x3-wifi24 stop()` 持久写 `radio0.disabled='1'` 永久关 2.4G（及每次开机两次写 flash） | **主项已闭环；第 2 段持久化窗口/双 commit 残留降为 P3（`RES-P3-3`）** | `stop()`（31-43 行）已不再 set/commit `wireless`（`t7.log` 实测 `stop` 后不再新增 `commit wireless`，只 `wifi down` 运行时关闭并删 pidfile）。残留：S10 与 T+D 仍各 `commit wireless` 一次写 flash（T7-A 实测计数=2），窗口内 `stop()` 后闪存留 `disabled=1`，随后 `disable` 服务会导致下次开机 2.4G 保持关闭（T7-B 实测），详见 `RES-P3-3`。 |
| **P2-3** | `x3-ipv6 apply` 非原子替换 + `on` 吞 `nft delete` 错误；`prefer4` 删旧建新之间有失败空窗 | **基本闭环（残留 P4 窄边缘 `RES-P4-1`）** | `prefer4` 改为单次 `nft -f -` 批次：`destroy table bridge x3ipv6` + `table bridge x3ipv6 { … }`（144-155 行），单引号 `<<'NFTEOF'` 防 shell 展开、内部硬编码 `bridge x3ipv6` 与 `TBL=x3ipv6`（26 行）一致、`return $?` 紧接 heredoc 下一行直接取 `nft` 退出码 ✓。源码验证 nftables 1.1.7 `mnl.c:1188-1189` 发 `NFT_MSG_DESTROYTABLE`，内核 6.18.64 `nf_tables_api.c:1800-1803` 对表不存在 `-ENOENT` 返回 0 → 表不存在也能原子建表，批次失败保留旧表（`t6.log` T6.5 实测注入 batch 失败 `rc=1`、旧表仍在、`mode` 不变）。`on` 分支 `nft delete` 失败现在会 `logger` 并 `return 1`（136-139 行）✓。仅剩 `nft list` 非“表不存在”错误被误当表不存在的小边缘（T6.6 实测，`RES-P4-1` P4，附赠一行 `destroy` 统一修法）。 |
| **P2-4** | `ensure_bridge_ra` 忽略 `uci set` 失败遗留 staged delta；commit 失败告警被 init `>/dev/null` 吞掉 | **已闭环** | `usr/sbin/x3-ipv6:80-93`：第二次 `uci set` 失败执行 `uci -q revert dhcp` 并 `logger`（84-88）；`uci commit` 失败执行 `uci -q revert dhcp` 并 `logger -t x3-ipv6 "write /etc/config/dhcp failed..."`（89-92）。`logger` 走 libc `syslog()` 写 `/dev/log` socket，**不经过 stdout/stderr**，因此即使 `init.d/x3-ipv6:7,10` 和 `x3-bridge-ra:7` 把 stdout/stderr 重定向到 `/dev/null`，告警也会进 syslog（`t6.log` 我们的 logger mock 同样捕获到调用）。首条 `set ra` 失败（80-83）尚未产生本次 staged 改动，不留半 delta；relay 分支同样 revert + `logger`（70-73）。 |
| **P2-5** | `ensure_bridge_ra` 路由器判定过窄（漏 `wwan`）及 `ra=relay` 语义与注释不符 | **已闭环** | `is_router()`（43-48 行）已增加 `uci -q get network.wwan` 检查（45 行），并保留 `network.wan` 与 `192.168.2.1`；`ensure_bridge_ra`（62 行）与 `is_router` 共用同一判定。`relay` 分支（66-75 行）现在在 `ra=relay` 且 `dhcpv6=server` 时把 `dhcpv6` 设为 `disabled`（保留 `ra=relay`），注释 57-59 已同步改写得与实际行为一致；`t6.log` T6.7 实测 `ra=relay, dhcpv6=server` 执行 `bridge-ra` 后变为 `ra=relay, dhcpv6=disabled` ✓。注：若用户在 AP 手工设 `ra=relay` 且 `prefer4`，odhcpd relay 本机发出的 RA 走 `NF_BR_LOCAL_OUT` 不经 bridge forward（`P2-8` 已述物理事实），这是保留 relay 策略本身的语义边界（非默认 ROM 配置）。 |
| **P2-6**（含两处 `P2-6 补充`） | `x3-offloadd` 前 18 行注释把 `START=96` 挤到第 19 行，超出 rpcd 前 11 行扫描上限 → `ubus rc list` / LuCI 误报 `enabled:false` 且无 `running` | **已闭环** | `etc/init.d/x3-offloadd` 的 `START=96`/`STOP=10`/`USE_PROCD=1` 现位于第 **5/6/7** 行，`START=96` 字节偏移 **243**（行区间 243–251，在 `head -c 254` 内，`t8.log` 已打印前 250 字节确认包含完整 `START=96`）。用与固件二进制 sha 完全一致的 `rpcd-2026.10.28~469d7852/rc.c` 逐行复刻模拟（`fgets(line,255)`、`count<=10`、`beginning` 换行判断、`S%02d` 软链及 `S_IXUSR` 检查）：`x3-offloadd` 解析结果为 `start=96, stop=10, use_procd=1, enabled=True`（`use_procd=1` 时 rpcd 还会执行子进程输出 `running` 字段）；其余全部 `x3-*` 也均 `enabled=True` 且 `start/stop` 正确。**附注（P4 文案）**：init 第 3-4 行注释写“only reads the first 255 bytes”在字面上不精确——真实规则是**最多 11 个完整行**、每行 `fgets` 最多 254 字节（所以 `x3-wifi24` 的 `START` 在字节偏移 406 但第 7 行仍正确解析为 `start=10`）。`x3-offloadd` 当前两种口径都满足，仅注释措辞小瑕疵，不扣分。 |
| **P2-7** | （无此编号） | **原报告不存在此编号** | Round-1 报告 P2 编号为 `1,2,3,4,5,6,8,9`（从 `P2-6 补充` 直接进入 `P2-8`），汇总表“P2: 8”正是这 8 项。此处明确标注防止漏查。 |
| **P2-8** | `prefer4` 只用 bridge `forward` 链，拦不住 router/relay 下本机 odhcpd RA（走 `NF_BR_LOCAL_OUT`） | **部分闭环（router 关本机 UCI RA 主机制已加，但因新增实现 bug 存在失效路径，见 NEW-1/4/5/6；relay 保留语义见说明）** | M6 在 `usr/sbin/x3-ipv6:18-20` 注释与 169-176、100-130 行新增了 router 模式处理：进入 `prefer4` 且 `is_router` 时调 `router_prefer4_enter` 将本机 `dhcp.lan.ra/dhcpv6` 设为 `disabled` 并重启 odhcpd（使本机 odhcpd 根本不发 RA，从源头上消除了 `NF_BR_LOCAL_OUT` 绕过问题——正是 Round-1 推荐的“最干净按模式设 UCI”方案），切回 `on` 时调 `router_prefer4_leave` 从 `RA_SAVE` 恢复原值。正常无故障路径下该机制能关闭 router 本机 RA ✓。**残留失效路径全部已单列编号**：关机 `stop()` 把持久 `prefer4` 抹成 `on`（`NEW-1` P1）；`RA_SAVE` 已存在时 `enter` 跳过关 RA（`NEW-5` P2）；`leave` 先删 `RA_SAVE` 致恢复失败后无法重试（`NEW-4` P2）；nft apply 失败致 `mode` 与 RA 状态不一致（`NEW-6` P3）。另：AP 若手工设为 `ra=relay`，relay 发出的 RA 仍是本机产生不经 forward 链（当前脚本保留 `ra=relay` 为有意设计，注释已说明），仅作已知边界备注。 |
| **P2-9**（含原 `P3-5` 升级并入） | odhcpd 2026.11.28 不读 `dhcp.lan.ignore`；`15_odhcpd` 首启把 ROM `ra/dhcpv6` 覆写成 `server`，仅靠 S34 单点兜底 | **已闭环（正常首启路径源码+chroot 真 boot 双重证实）** | ROM `etc/config/dhcp:49-53` 新增 `config odhcpd 'odhcpd'`（`maindhcp 0`、`leasefile`、`leasetrigger`、`loglevel 4`）。在 chroot 跑**真实未改**的 `/etc/init.d/boot boot` 完整首启默认值链路：`15_odhcpd` 走 `if [ -n "$(uci -q get dhcp.odhcpd)" ]`（第 46 行）分支，只补 `piodir`/`hostsdir` 后 `exit 0`（87 行），返回 0 并被 `boot` 第 19 行删除；`dhcp.lan` 保持 `ra='disabled'`、`dhcpv6='disabled'`、`dhcpv4='server'`、`ignore='1'`，随后 `99_x3_setup` 跑完亦不变（`results/t1b.log`）。`S34x3-bridge-ra`（早于 `S35odhcpd`）仍保留作为保留旧 overlay 时的兜底，失败有 `logger`（见 `P2-4`），不再是唯一单点。**补充核实任务问的 `dhcpv4='server' + ignore='1'` 是否被误解**：① odhcpd：固件装的是 `odhcpd-ipv6only`（`.config` `CONFIG_PACKAGE_odhcpd-ipv6only=y`、二进制不含 `dhcpv4.c` 代码），`dhcpv4` 根本不生效；即便 full 版，`config.c:1321` `iface->dhcpv4 = config.main_dhcpv4 ? mode : MODE_DISABLED` 在 `maindhcp='0'`（`461-462`）下也强制 `MODE_DISABLED`；odhcpd `iface` 属性表（`config.c:147-196`）没有 `"ignore"` 键，不读 `dhcp.lan.ignore`；`set_interface_defaults` 设 `iface->ignore=true`（310），只有 `ra/dhcpv4/dhcpv6/ndp` 非 disabled 才清 false（1306-1350）→ AP 下 `ra`/`dhcpv6` 均 disabled 时 odhcpd 在 `lan` 完全不动。② dnsmasq：`etc/init.d/dnsmasq:542-546` 先 `append_bool "$cfg" ignore "--no-dhcp-interface=$ifname" && { …; return 0; }`，在 `579` 行读取 `dhcpv4` 之前就带 `--no-dhcp-interface` 返回 → `dhcpv4=server` 被完全忽略。③ `x3-mode do_router` 设 `ignore='0'` 后 dnsmasq 正常生成 DHCP 配置（UCI 实测 `t1.log` 末段 `ignore=0 ra=server dhcpv6=server`）。 |

### 6.3 P3 × 6（外加 `P3-1`、`P3-5`、`P3-7` 特殊状态项）逐条核销

| Round-1 编号 | 原问题摘要 | Round-2 状态 | 闭环证据 / 剩余问题与去向 |
|---|---|---|---|
| **P3-1**（正文已降为 P4 卫生项） | `rc.d` 缺 K 软链 → `rc.common enabled()` false；关机无 `K10x3-offloadd` 优雅清理 | **已闭环（但补 K 链引出 NEW-1 的 `x3-ipv6` 关机副作用）** | M6 新增 `K10x3-offloadd`、`K10x3-ipv6`、`K98x3-wifi24`、`K99x3-bridge-ra`，连同原 `K99x3-mode`，5 个 x3 服务 K 编号与 `STOP=` 完全一致（10/10, 10/10, 98/98, 99/99, 99/99）。chroot 内跑真 `rc.common` 的 `enabled()`：5 个服务 **全部返回 rc=0**（`t8.log` T8.2）。`etc/rc.d` 全部相对软链指向存在的 `../init.d/*`，无断链无孤儿（宿主直接遍历检查 0 断链）。关机时 `K10x3-offloadd shutdown` → `rc.common` `shutdown`→procd `stop`（156-163）→ `procd_kill` → `procd.sh:581-589` `_procd_ubus_call delete` → procd `service.c:253-264,130` `service_delete` → `instance_stop(in_o, true)` → `instance.c:1548-1561` `in->halt=true; in->restart=in->respawn=false; SIGTERM + term_timeout(10s)` → **在 `K90network` 之前干净停掉 `x3-offloadd` 且不会 respawn**（优于 Round-1 只能等 STATE_HALT SIGTERM）。附记（P4 小提示）：① `x3-wifi24` 的 `K98` 在关机 `K21wpad` 之后才调 `/sbin/wifi down radio0`（`wifi_updown` 发 `ubus call network.wireless down`，K98 有 15s `run_timeout` 保护），不会写 flash 但给关机链增加了一次非必要 ubus 调用；如需最简可给 `x3-wifi24` 单独写 `shutdown()` 只 kill timer + rm pid 不调 `wifi down`（不影响启动态，`stop()` 继续保留给手动停服务用）。② 非 x3 的 `maofan-collector` 仍只有 `S95` 无 K 链（`STOP=10`），`enabled()` 返回 false（与 M5 一致，非本轮 x3 范围，顺带记录）。③ `x3-ipv6` 补 K10 的关机副作用已单列为 `NEW-1`（P1）。 |
| **P3-2** | `x3-offloadd` C daemon `clsact_owned`/SIGKILL 残留/cleanup 连带删 clsact 用户 filter；及 `respawn 3600 5 5` 上限 | **脚本层 `respawn` 子项已闭环（retry=0 确认为无限重试）；C daemon 内部 `clsact` 项不在脚本复审改动范围（移交 daemon 复审线）** | **重点查证任务问的 `procd_set_param respawn 3600 5 0` 第三参 `retry=0` 到底是“无限重试”还是“不重试”**：结论——**`retry=0` 是无限重试（永不停拉），每次间隔固定 5 秒**！证据链（全部有 sha 对应的真源码）：① chroot 跑 `init.d/x3-offloadd` 的真实 `start_service` 抓到的 `procd_set_param` 参数为 `respawn 3600 5 0`（另 `term_timeout 10`、`stdout 0`、`stderr 0`，`t8.log` T8.1）。② 真实 `procd.sh`（`m6-rootfs/lib/functions/procd.sh:254-256,262-275`）对 `respawn` 调 `_procd_add_array` 存为字符串数组，对 `term_timeout` 存整数、`stdout/stderr` 存 boolean。③ 与 `m6-rootfs/sbin/procd` **sha256 完全相等**的打包二进制所属源码 `procd-2026.11.03~fb611687/service/instance.c:2113-2125` 解析数组：`vals[i]=atoi(blobmsg_get_string(cur2))` → `respawn_threshold=vals[0]=3600`、`respawn_timeout=vals[1]=5`、`respawn_retry=vals[2]=0`、`respawn_max=vals[1]=5`。④ `instance.c:913` 退出重拉判断：`if (in->respawn_count > in->respawn_retry && in->respawn_retry > 0)` —— 当 `respawn_retry=0` 时 `respawn_retry > 0` **恒为假**，所以**永远不会触发 `in->respawn=0` 放弃重拉分支**；而旧 `retry=5` 满足条件时达到 5 次就会放弃。⑤ `instance.c:881-892` `instance_respawn_delay`：`d = respawn_timeout*1000 = 5000ms`，`max = respawn_max*1000 = 5000ms`，循环 `while (n < respawn_count && d < max)` 因 `d < max` 为假不倍增 → **固定 5 秒间隔**重试（无指数退避增长）。⑥ `instance_respawn_reset`（895-901）运行时长 ≥3600s 则重置 `respawn_count`。因此 M6 改 `retry=0` 完全实现了 init 注释 13-14 行“keep respawning forever after unexpected exits”的目标，Round-1 P3-2 的 retry 上限顾虑已解决。运维提示（非缺陷）：若 daemon 因某种确定性原因每次启动秒崩，procd 会每 5s 无限拉起且 `retry>0` 的 “crash loop” 放弃日志（`instance.c:914`）也不会打印，排障时可看 `ubus service list` 的 `incarnation` 增长（另外 `pidof x3-offloadd` 在 fork 未 exec `tc` 瞬间可能瞬时多命中，Postcheck 需采样稳定值，沿用 Round-1 `P3-7` 结论）。`clsact_owned`/SIGKILL/用户 filter 属 C 守护内部实现，建议由本轮 daemon 审计员针对 M6 新 `usr/sbin/x3-offloadd`（99312 B）对应的新 C 源码确认。 |
| **P3-3** | `x3-wifi24` pid 文件不清理、stop 杀不到子 sleep 只留孤儿、时序与 DFS 耦合 | **pid 清理与误杀防护已闭环；孤儿 sleep 实测无害；时序见 P3-8** | `t7.log` 真 `rc.common`+`/proc` 实测：正常到期后 EXIT trap 删除 pidfile（`T7-A`）；`stop()` 在窗口内 kill 子 shell 后，虽然子 shell 的 EXIT trap 因未 trap TERM 而未执行（busybox ash 实测行为），但 `stop()` 第 39 行 `rm -f` 已把 pidfile 删除（T7-B `pidfile still exists? NO-REMOVED`）。PID 复用校验实测 `cmdline` 含 `x3-wifi24` 才 kill，无关 `sleep` pid 未被杀（T7-C）。被 kill 后残留的孤儿 `sleep` 实测变为 `ppid=1` 继续睡到自然醒（T7-B），但因 fork 它的子 shell 已经死亡，**没有任何后续脚本代码会随它执行**（`uci set`/`commit`/`wifi up` 都在死去的父 shell 脚本流里，不在 `sleep` 进程里），故对系统完全无害，可保留或在 `stop()` 顺手杀其子 `sleep`（纯洁癖 P4，不计入缺陷）。 |
| **P3-4** | 固件敏感信息权限、公开仓同步清单与旧 `x3-offloadd.uc` | **已闭环（公开仓同步与脱敏、权限均达标）** | `m6-rootfs` 权限：`wireless` 600、`rpcd` 600、`shadow` 600（其余 config 644）。公开仓 `<workspace>/leishen-x3-openwrt/patches/rootfs/` 已同步更新：15 个对应文件（`x3-mode`/`x3-ipv6`/全部 init/hotplug/sysctl/dhcp.config/firewall.config/mode/delay/offloadd.conf）与 `m6-rootfs` `cmp` **逐字节 IDENTICAL**；grep 全部公开 `patches/rootfs/*` 不含 `change-me-wifi`/`f1ber`/`IQG6Chpb`/`x3salt`/真实 MAC（0 命中），也未把 `wireless`、`99_x3_setup`、`rpcd` 放进公开目录；`README.md` 第 23 行明确列出 `x3-offloadd.uc` 为“（不安装；历史参考）M3j 时期 ucode 守护历史参考版本，已由 C 守护取代，勿当现行版本使用”。（公开仓 `README.md` 与 `x3-offloadd.c` 在工作副本文件系统 mode 是 600/700，git 仅记录可执行位非执行即 100644，不影响仓库权限。） |
| **P3-5** | （已升级为 P2-9） | **随 `P2-9` 闭环** | 见上表 `P2-9`。`99_x3_setup` 里未加 `ra=disabled` 也不需要加了，因为 ROM `dhcp` 自带 `ra/dhcpv6=disabled` 且 `15_odhcpd` 不再覆写；`S34` 继续兜底旧 overlay 升级 ✓。 |
| **P3-6** | `x3-mode` 备份权限 0644、`--wan-admin` 同时开 SSH/Web/DNS、router ULA/DHCPv6 无 IPv6 上游、WAN 静态 `.13`、`cur_mode` 判定 | **部分闭环（备份权限已闭环；其余属保留的设计/文档注记，维持原注记性质）** | **已闭环**：`do_router` 第 142 行 `umask 077`、备份先写 `.tmp` 再 `chmod 600 "$BACKUP"`（`144-150`）——全脚本创建备份 tar 的唯一路径就是这里，权限覆盖完整；实测 `/root/x3-mode-backup.tar` 为 **600**（`t4.log` CASE 1），`PENDING` 同为 600，`BACKUP.tmp` 无残留。`RA_SAVE`（`/etc/x3-ipv6.ra.save`）内容是 `server/disabled` 无密码，644 可接受（若要最小权限也可在 `x3-ipv6` 开头设 `umask 077`，可选 P4 非必须）。**保留的设计/运维注记（不计入待修缺陷数，维持 Round-1 判断）**：① `--wan-admin` 把 wan zone `input` 设 `ACCEPT` 会同时开放 SSH/Web 与直连网段 DNS（`uhttpd`/`dropbear`/`dnsmasq` 监听 `0.0.0.0`）；脚本第 208 行已打印明确警告“仅测试用，事后请 x3-mode ap 切回”（`t10.log` 实测 `--wan-admin` 正确设 `ACCEPT` 并打印提醒），属预期调试功能。② router 模式 `do_router` 设 `ra/dhcpv6=server` 且 LAN 保留 ULA `fdab:.../48`/`ip6assign 60`，但 WAN 是 `proto='static'` 无 IPv6 也无 DHCPv6-PD 前缀获取 → LAN 客户端只能拿到 ULA/本地 IPv6 而无公网 IPv6 前缀（多数客户端 Happy Eyeballs 回落 IPv4，但纯 IPv6 尝试会有超时或异常）。建议产品明确 router 模式 IPv6 策略（例如在 router 下仅做 RA 但不启 stateful DHCPv6/或文档注明路由模式 IPv6 仅本地，或支持 WAN DHCPv6-PD），这是 Round-1 遗留的设计注记而非 M6 新回归。③ WAN 静态写死 `192.168.1.13`（与 AP 管理 IP 相同）：切换脚本逻辑上是把 AP 管理 IP 挪给 WAN 并让 LAN 换 `192.168.2.1`，切换前 `/etc/config` 已备份、正常场景不冲突；若上游光猫 DHCP 池覆盖 `.13` 理论上存在与租约地址冲突可能（无预探测），维持 Round-1 低概率提示。 |
| **P3-7**（实测后降级为 P4，被原报告计入第 9 个 P4） | `x3-offloadd` restart 异步完成 / cleanup 耗时 / `pidof` 瞬时多进程 Postcheck | **维持 Round-1 已关闭结论（P4 运维注记）** | M6 `init.d/x3-offloadd` 的 `term_timeout 10` 保持不变；`START` 上移、`insmod` 三行删除、`respawn` 改 `3600 5 0` 不影响 restart 流程（`procd` 在实例退出前不会并发拉起第二实例，`instance.c` 与 Round-1 runtime 实测一致）。运维脚本/自检继续遵循 Round-1 建议：`restart` CLI 返回 0 只代表 procd 受理，应轮询收敛判断规则数与实例稳定；勿在重启后立即用单次 `pidof` 多命中断言多实例。 |
| **P3-8** | `x3-wifi24` 固定 90s 延迟与 5G DFS CAC 强耦合；`delay=0` 会先起 2.4G | **未改动机制，维持 Round-1 调优注记（不计入新增/残留待修缺陷）** | `etc/x3-wifi24.delay` 仍为 `90`，`start()` 仍是从 S10 起固定 `sleep "$D"`（未改为监听 `phy1-ap0` AP-ENABLED 事件）；注释已写明 `0 = 立即起 2.4G，等同关闭本机制`（T7-D 实测 `delay=0` 立即把 `radio0.disabled` 置 0，由后续 S20 network 拉起）。Round-1 实测 5G HE160 ch36 需 60s DFS CAC 导致 5G 与 2.4G 实际可用间隔仅约 11s 的事实不变；仍建议后续版本改事件触发或调整 5G 信道策略（非本轮阻断项）。 |
| **P3-9** | `zone_wan`/`br_dev` 解析依赖匿名 section 文本 | **部分闭环（`br_dev` 已修好并实测通过；`zone_wan` 未改，残留 P3 → `RES-P3-4`）** | `br_dev` 已闭环（见 `P2-1`）。`zone_wan`（`x3-mode:22`）仍只匹配 `firewall\.@zone\[N\]`，命名 `config zone 'wan'` 时返回空并静默跳过 wan `input` 安全策略与 `wwan` 入 zone（T2 Case C 实测 `ACCEPT` 保持 `ACCEPT` 无告警）。详见 `RES-P3-4`。 |

### 6.4 P4 × 8（加 P3-1/P3-7 归属说明已在上文）逐条核销

| Round-1 编号 | 原问题摘要 | Round-2 状态 | 闭环证据 / 剩余问题与去向 |
|---|---|---|---|
| **P4-1** | 权限、`/etc/config/*` 755 偏宽、CRLF、`sh -n` | **已闭环** | 实测权限：`etc/config/` 中 `rpcd` 600、`wireless` 600，其余 8 个全 **644**（无 755）；`etc/shadow` **600**；`etc/x3-ipv6.mode`、`etc/x3-wifi24.delay`、`etc/x3-offloadd.conf`、`etc/sysctl.d/80-x3-ipv6.conf` 全 **644**；`etc/init.d/x3-*`、`usr/sbin/x3-mode`、`usr/sbin/x3-ipv6`、两个 hotplug 与 `uci-defaults` 脚本均 755（可执行脚本正常）。CRLF 检查 `grep -rl $'\r'` 覆盖脚本/config/hotplug/uci-defaults：**0 个文件含 CR**。用 busybox `ash -n` 检查全部 11 个脚本（5 个 init + `x3-mode` + `x3-ipv6` + 2 个 hotplug + `99_x3_setup` + `90-x3-wed`）：**全部通过**。`etc/rc.d` 内所有符号链接目标存在（无断链）、`ls /etc/rc.d` 无孤儿链接。 |
| **P4-2** | `x3-ipv6` `ps|grep` 误判 `odhcpd`；开机 `ensure_bridge_ra` 跑 3 次；`status` 计数与 `write_mode` tmp 细节 | **基本闭环（`pidof` 已改；3 次幂等调用保留为 P4 小冗余 → `RES-P4-3`）** | `restart_odhcpd_if_running`（50-54 行）已改用 `pidof odhcpd >/dev/null 2>&1 || return 0`（52 行），不再用 `ps|grep` 匹配任意含 `odhcpd` 字样的进程（如 `tail -f /tmp/odhcpd.leases`）✓；同时 `pidof` 守卫保证 S34 阶段 odhcpd 未运行时不会去启动它。每次开机 3 次幂等 `ensure_bridge_ra` 仍在（见 `RES-P4-3`，P4 一行可精简）。`status` 的 `grep -c 'drop'` 在表不存在时返回 `0` 正常；`write_mode` 用同目录 `.tmp`+`mv` 原子替换，若写 `.tmp` 失败不会走到 `mv`（`&&` 短路），主流程检查 `write_mode` 失败会 `exit 1` 并打 `logger`（179 行）✓（仅失败时可能留一个空的 `.tmp` 文件，下次写入会覆盖，忽略）。 |
| **P4-3** | 真实凭据/MAC 与公开仓脱敏；`90-x3-wed` 在 `kmodloader` 后执行 | **公开仓脱敏闭环（同 P3-4）；`90-x3-wed` 时序保留 P4 注记（`RES-P4-4`）** | 公开仓脱敏已核实（见 `P3-4`）。`90-x3-wed` 仍在 `S10boot` 的 `kmodloader`（`boot:51`）之后由 `uci_apply_defaults`（`boot:53`）运行；ROM `/etc/modules.conf` 自带 `options mt7915e wed_enable=1 npu_rx=0`，故全新刷机本次即正确，仅老 overlay 首次升级当次沿用旧参数、下次重启生效（`RES-P4-4` P4）。 |
| **P4-4** | `etc/config/firewall` ROM 缺 `flow_offloading`/`flow_offloading_hw`（依赖 `99_x3_setup`） | **已闭环** | `etc/config/firewall:6-7` 的 `config defaults` 已直接写入 `option flow_offloading 1` 和 `option flow_offloading_hw 1`。与 `99_x3_setup:25-29` 的同值写入不冲突（幂等设 `'1'`，`t1b.log` 真 `boot` 跑完后两项均为 `1`）。`x3-mode do_router`/`write_default_ap` 不改这两项，路由模式同样保留流卸载配置；AP 下配合未改且线上已验证的 `30-x3-flowtable`（phy AP 出现后延时 reload fw4 使 flowtable `ft` 解析到无线桥口）工作。注：任务提到“AP 桥接实测不抢流、路由模式可用”属于线上运行观测，本复审按约束未连真机，静态配置与首启逻辑核查一致。 |
| **P4-5** | 待补查项（原报告已核实：启动噪声/守护时序/maofan 共存等） | **无需闭环动作（保持已核实结论）** | 复核启动顺序：`S95done`（跑 `rc.local`，仅 `exit 0`）/ `S95maofan-collector` / `S95x3-ipv6` 字典序 `S95done` < `S95maofan-collector` < `S95x3-ipv6`，互不冲突；`m6-rootfs` 无 `.uc` 旧守护、无 `x3-perf`/`x3-bench` 残留；`usr/sbin/x3-offloadd` 为当前 C 守护二进制。 |
| **P4-6** | `x3-offloadd` init 里三行 `insmod` 与 C daemon `setup()` 重复导致启动日志 `module is already loaded` 噪声 | **已闭环** | M6 `etc/init.d/x3-offloadd` 的 `start_service` 内已没有任何 `insmod` 行，只剩注释说明 tc 模块由 daemon 自行 quiet insmod（`t8.log` T8.1 抓取的 `procd` 配置及脚本全文证实）。启动时 kmodloader 的重复模块报错日志源（init 里手动调 `/sbin/insmod`→kmodloader）已消除，仅靠 C daemon 内部静默加载。 |
| **P4-7** | cross-mode 不同步/复位 `/etc/x3-ipv6.mode`（`prefer4` 与 `router` 混搭）；`usage` 少一行 | **主项未闭环且后果加重（建议升 P3 → `RES-P3-5`）；usage 子项未改（P4 → `RES-P4-2`）** | `m6/usr/sbin/x3-mode` 全文件 grep 不含 `x3-ipv6`（也不清理 `x3ipv6` nft 表或 `/etc/x3-ipv6.ra.save`）。M6 `prefer4` 新增 router 关本机 RA 后，跨模式残留 `prefer4` 会在重启后先让 `S35odhcpd` 按 `ra=server` 发一段 RA、到 `S95` 再关掉，且残留 `RA_SAVE` 跨模式留存（叠加 `NEW-5` 可致不关机）。详见 `RES-P3-5`（P3）。`usage` 仍为 `sed -n '2,14p'`（`t10.log` 实测输出止于 `wwan-off`），见 `RES-P4-2`（P4）。 |
| **P4-8** | 细项核对正常项（AP gateway/dns 合理、`do_router` DNS/路由 metric、`firewall` wan zone 默认、`x3-offloadd` 10s 纳入新 AP、hotplug 生效） | **维持正常结论（未发现回归）** | 复核 M6 `x3-mode` 在这些方面的逻辑未退化：`do_router` 删 `lan.gateway`/`lan.dns`（170-171）避免双默认路由，设 `network.wan.ipaddr/gateway/dns` 正确；若已有 `wwan` 则 `do_router` 将其 `metric=10` 并保留默认路由（184-187），有线 `wan` 默认 metric 0 优先、无线备援逻辑成立（`do_wwan` 在 router 下同样 `metric=10` 与 `AP` 下 `defaultroute=0` 分开，261-269 行合理）。`zone_wan` 在默认匿名配置下能找到 `@zone[1]`（wan zone 默认 `masq=1`、`input=REJECT`、`forward=DROP`、`list network 'wan'`，见 `firewall:16-24`），`--wan-admin` 实测能改对应 zone（`t10.log`）。`90-x3-ipv6` 的 `INTERFACE=lan` 与 `/proc/.../accept_ra` 存在性双重守卫（第 7-8 行）安全，`sysctl -e -w` 只作用于 `br-lan`（`t8.log` T8.6 验证 `wan` 事件直接退出不写 sysctl）。 |

### 6.5 Round-1 闭环统计汇总（口径与计数自洽）

按 Round-1 原报告最终计数的编号口径（外加单独点名的补充编号）：

- **P1（共 3 条：`P1-1`/`P1-2`/`P1-3`）**：完全闭环 **0**，部分闭环 **3**（残留分别见 `RES-P3-1`；`RES-P1-1`+`NEW-3`；`NEW-2`+`RES-P3-2`+`NEW-7`）。
- **P2（共 8 条：`P2-1,2,3,4,5,6,8,9`）**：完全闭环 **5**（`P2-1`、`P2-4`、`P2-5`、`P2-6`（含补充）、`P2-9`（含 `P3-5`））；基本闭环（仅剩窄边缘 P4 残留）**1**（`P2-3` → `RES-P4-1`）；部分闭环 **2**（`P2-2` 主项闭环/持久窗口残留降 P3 → `RES-P3-3`；`P2-8` 主机制已落地但失效路径见 `NEW-1/4/5/6` 与 relay 保留语义）。
- **P3（原报告计数的 6 条：`P3-2,3,4,6,8,9`）**：完全闭环 **1**（`P3-4`）；脚本子项完全闭环 / C 项移交 daemon 审计 **1**（`P3-2` 的 respawn 子项闭环）；pid 主题闭环 **1**（`P3-3`，其时序耦合归 `P3-8` 注记）→ 即按原意可计 **2 条闭环**（`P3-3`、`P3-4`）+ **1 条脚本部分闭环**（`P3-2`）+ **1 条部分闭环/设计注记保留**（`P3-6`）+ **1 条维持调优注记**（`P3-8`）+ **1 条部分闭环有 P3 残留**（`P3-9`），合计 6。另有原单列编号：`P3-1`（已降 P4）**已闭环**、`P3-5` 随 `P2-9` **已闭环**、`P3-7` **维持 Round-1 已关闭**。
- **P4（原报告计 9 项 = `P4-1`…`P4-8` 八个编号 + 作为第 9 项列入的已降级 `P3-7`）**：完全闭环 **3**（`P4-1`、`P4-4`、`P4-6`）；基本闭环/部分子项残留 P4 **2**（`P4-2`、`P4-3`）；已核实正常/维持正常项 **2**（`P4-5`、`P4-8`）；未闭环且主项建议升 P3 **1**（`P4-7`）；维持已关闭 **1**（计入第 9 项的 `P3-7`）。合计 9。

---

## 七、全部待修问题合并总表（去重后：新增 9 条 + Round-1 残留 10 条 = 19 条）

> 下表汇总所有需要改代码/配置的待修项；纯设计/调优注记（`P3-6` 的 ULA/WAN 静态 `.13`/`--wan-admin` 与 `P3-8` 的 90s DFS 耦合）保持文档跟踪，不在此表重复计数。

| 编号 | 等级 | 类别 | 一句话问题 | 位置（文件:行号） | 出处交叉引用 |
|---|---|---|---|---|---|
| `NEW-1` | **P1** | 新增 | `x3-ipv6` 新增 `stop()` 写 `mode=on` 被新增 `K10x3-ipv6` 在每次关机/重启执行 → `prefer4` 持久设置 100% 被抹成 `on` | `etc/init.d/x3-ipv6:4,12-16`；`etc/rc.d/K10x3-ipv6` | NEW P1；关联 `P2-8`/`P4-7` |
| `NEW-2` | **P1** | 新增（P1-3 核心未闭环实现） | `do_router` `if ! ( set -e ... )` 子 shell 内 `set -e` 被 busybox `EV_TESTED` 屏蔽；部分 `uci commit` 落盘后 `uci revert` 无法回滚已提交 package 却删 PENDING 报“已回滚” → 半路由配置落盘并 reboot / 下次重启失联且无 PENDING | `usr/sbin/x3-mode:164-204` | NEW P1；对应 `P1-3` 未闭环主体 |
| `NEW-3` | **P1** | 新增（P1-2 兜底新函数缺陷） | `write_default_ap` 无条件 `return 0` 吞掉所有 `uci`/`commit` 失败；`do_ap` 与 `revert_to_ap_and_reboot` 先删 PENDING 再写兜底 → 写盘失败仍“成功”reboot 进旧 router 配置且永久丢自动回退 | `usr/sbin/x3-mode:120-137,225-233,318-323` | NEW P1；关联 `P1-2` |
| `RES-P1-1` | **P1** | Round-1 `P1-2` 残留 | `restore_from_backup` 仍 `rm -rf /etc/config` 后 `mkdir`/`cp -a`（`rm`/`mkdir` 不查 rc、`cp` 失败不回滚 `/tmp/x3-config-prev`）；overlay whiteout 遮蔽 ROM config → 部分 `cp` 失败后 `do_ap` 只剩残缺配置仍重启 | `usr/sbin/x3-mode:80-106` | Round-1 `P1-2` 残留 |
| `NEW-4` | **P2** | 新增 | `router_prefer4_leave` 先 `rm -f "$RA_SAVE"` 再 commit 且失败返回 0 被忽略 → `mode=on` 但 `ra/dhcpv6` 仍 disabled，`RA_SAVE` 已丢致重试也无法恢复 | `usr/sbin/x3-ipv6:115-130,173-179` | NEW P2；关联 `P2-8` |
| `NEW-5` | **P2** | 新增 | `router_prefer4_enter` 见 `RA_SAVE` 存在即 `return 0` 跳过强制关 `ra/dhcpv6` → 残留/重复 prefer4 下 router 本机 RA 仍发，`prefer4` 失效 | `usr/sbin/x3-ipv6:101,169-171` | NEW P2；关联 `P2-8` |
| `RES-P3-1` | P3 | `P1-1` 残留（降级） | `ensure_bridge_ra` 在 AP 下仍不兜底 `dhcp.lan.ignore='1'`（旧/自定义 overlay 保留升级路径缺第二防线） | `usr/sbin/x3-ipv6:61-96` | Round-1 `P1-1` 残留 |
| `RES-P3-2` | P3 | `P1-3` 边界残留 | 无 RTC + 无 NTP 时 `sysfixtime` 把钟拨回 `/etc` mtime（≈切换 ts），跨断电重启 `now-ts` 不累计，反复 <5min 断电可仍不回退 | `usr/sbin/x3-mode:153,331-342`；`etc/init.d/sysfixtime` | Round-1 `P1-3` 残留 |
| `RES-P3-3` | P3 | `P2-2` 残留（降级） | `x3-wifi24` `start()` 仍每 boot 两次 `commit wireless` 写 JFFS2（并会顺带提交他人 staged delta），窗口内 `stop()`/掉电留 flash `disabled=1`，随后 disable 服务则 2.4G 不恢复 | `etc/init.d/x3-wifi24:13-24,31-43` | Round-1 `P2-2` 残留 |
| `RES-P3-4` | P3 | `P3-9` 残留 | `zone_wan` 不支持命名 `config zone 'wan'`，返回空时静默跳过 wan `input` 策略（`ACCEPT` 可残留）与 `wwan` 入 wan zone | `usr/sbin/x3-mode:21-23,134-135,188-195,270-275` | Round-1 `P3-9` 残留 |
| `RES-P3-5` | P3 | `P4-7` 未闭环且建议升级 | `x3-mode` 跨模式不同步 `x3-ipv6.mode`/nft/`RA_SAVE` → 持久 `prefer4` 与 `do_router` `ra=server` 冲突，且开机 `S35`→`S95` 存在本机 RA 先开后关窗口 | `usr/sbin/x3-mode:140-236`；`etc/init.d/x3-ipv6`/`x3-bridge-ra` | Round-1 `P4-7` 残留（升 P3） |
| `NEW-6` | P3 | 新增 | router `prefer4` 先改 UCI 关 RA 再 `apply(nft)`：nft 失败时 `mode` 仍 `on`、`status` 报 `mode=on`，但本机 `ra/dhcpv6` 已被关 disabled（且报错文案误写 AP 桥接） | `usr/sbin/x3-ipv6:167-188` | NEW P3；关联 `P2-3`/`P2-8` |
| `RES-P4-1` | P4 | `P2-3` 残留 | `apply on` 的 `nft list` 若因非“表不存在”错误失败，静默跳过删除返回 0 → `mode=on` 但 prefer4 表仍在（建议 `on` 也用单行 `destroy`） | `usr/sbin/x3-ipv6:134-141` | Round-1 `P2-3` 残留 |
| `RES-P4-2` | P4 | `P4-7` 子项残留 | `x3-mode` `usage` 为 `sed -n '2,14p'`，不印第 15 行 `bootcheck`（内部命令，影响极小） | `usr/sbin/x3-mode:362` | Round-1 `P4-7` 子项 |
| `RES-P4-3` | P4 | `P4-2` 子项残留 | 开机仍跑 3 次幂等 `ensure_bridge_ra`（`init.d/x3-ipv6:7` 与 `:10` 内部重复，可删 line 7） | `etc/init.d/x3-ipv6:7,10` | Round-1 `P4-2` 子项 |
| `RES-P4-4` | P4 | `P4-3` 子项残留 | `90-x3-wed` 在首启 `kmodloader` 之后才 sed `/etc/modules.conf`（ROM 已正确，仅很旧 overlay 首启当次延迟到下次重启） | `etc/init.d/boot:51-53`；`etc/uci-defaults/90-x3-wed` | Round-1 `P4-3` 子项 |
| `NEW-7` | P4 | 新增 | timer 只查 PENDING 存在不核对 `ts` 身份；`confirm` 不杀 timer；`bootcheck` 无去重锁 → 非重启替换 PENDING 时旧 timer 提前回退新窗口（纯 CLI `router→confirm→router` 已实测不可达） | `usr/sbin/x3-mode:343-350,358` | NEW P4；关联 `P1-3` |
| `NEW-8` | P4 | 新增 | `30-x3-flowtable` 锁目录在 SIGKILL/SIGTERM 杀子 shell 时残留阻断后续 reload（重启自愈）；`phy*-ap[0-9]*` 误匹配 `.sta` 触发额外 reload | `etc/hotplug.d/net/30-x3-flowtable:8-19` | NEW P4 |
| `NEW-9` | P4 | 新增 | `15_odhcpd` 第 47 行顶层 `local` 在非函数上下文直接执行会 rc=2 且不被 `boot` 删除（正常 `boot()` 函数栈内已实测正常）；ROM `odhcpd` 段可补 `piodir`/`hostsdir` 免首启写 | `etc/uci-defaults/15_odhcpd:46-48`；`etc/config/dhcp:49-53` | NEW P4；关联 `P2-9` |

- 上表等级合计校验：P0=0；P1 = `NEW-1/2/3` + `RES-P1-1` = **4**；P2 = `NEW-4/5` = **2**；P3 = `NEW-6` + `RES-P3-1…5`（5 个） = **6**；P4 = `NEW-7/8/9`（3 个） + `RES-P4-1…4`（4 个） = **7**；4+2+6+7 = **19** 条 ✓。
- 其中属于本轮**新增**的 9 条（`NEW-1`…`NEW-9`）：P0=0、P1=3、P2=2、P3=1、P4=3。

---

## 八、修复优先级建议与复验路径（给修复方与 lead 的最短行动清单）

### 8.1 达到 GO 的最低必改项（P1 × 4 + 建议连带修的 P2 × 2）

1. **`init.d/x3-ipv6`（NEW-1，最省事、3 行改动）**：删掉 `stop()` 里写 `on` 到 `/etc/x3-ipv6.mode` 的两行（保留或加 `|| true` 的 `nft delete table bridge x3ipv6 2>/dev/null || true`），并显式加 `shutdown() { nft delete table bridge x3ipv6 2>/dev/null || true; }`（或直接让 `shutdown` 调不写文件的 `stop`）。修复后 `prefer4` 才能跨正常重启保持。
2. **`x3-mode` `do_router`（NEW-2）**：
   - 子 shell 内每条 `uci` 写命令用显式 `|| exit 1`（`for` 循环里也写 `uci add_list ... || exit 1`），**不要**依赖 `set -e`，也**不要**改用 `uci batch`（`uci` 1.1 源码 `cli.c:609` 恒返回 0）；
   - 外层 `then` 失败分支（以及任何提前失败退出点）回滚方式改为从刚验证过的 `$BACKUP` 做可靠恢复（或至少 `uci revert` 后重新 `restore_from_backup` 确保已落盘的 `network`/`dhcp`/`firewall` 文件本身也回到备份状态），**在确认闪存配置已恢复之前不要 `rm -f "$PENDING"`**，不要打“已回滚”的假成功提示。
3. **`x3-mode` `write_default_ap` 与 PENDING 顺序（NEW-3）**：`write_default_ap` 所有 `uci` 写与 `uci commit network/dhcp/firewall` 任一失败都 `return 1`（不再无条件 `return 0`）；`do_ap` 与 `revert_to_ap_and_reboot` 把 `rm -f "$PENDING"` 移到确认恢复/写入成功之后；失败保留 PENDING 并 `logger -p daemon.err` 告警、不重启进坏配置。
4. **`x3-mode` `restore_from_backup`（RES-P1-1）**：废弃 `rm -rf /etc/config` 后原地 `cp` 的做法，改为在 `/etc` 同分区建临时目录解包校验后 `mv` 目录交换（旧目录先 `mv` 为 `.bak` 保留到交换全部成功，失败立即 `mv` 回滚），同时保证 `/etc/config` 目录的属主/权限（root:root 0755）正确。
5. **强烈建议同批修掉的两个 P2（`NEW-4`、`NEW-5`，否则 router `prefer4` 仍不可靠）**：
   - `router_prefer4_leave`：先 `uci set` + `uci commit` 成功后再 `rm -f "$RA_SAVE"`，失败保留 `RA_SAVE` 并 `return 1`；主流程检查恢复成功再 `apply on` / `write_mode on`。
   - `router_prefer4_enter`：只在缺 `RA_SAVE` 时写备份，但**每次都检查当前 `ra`/`dhcpv6` 是否已是 disabled，不是则 set+commit**；同时顺手落实 `RES-P3-5` 的 S34 提前应用或 `do_router` 显式 `x3-ipv6 on`，消除跨模式与启动窗口冲突。

### 8.2 本地沙箱一键回归建议（不碰真机即可验证上述修复）

本轮所有测试脚本都在 `/tmp/audit3_scripts_work/`：
- 用 `sbx_lib.sh` 里的 `make_sbx <新目录>` 把修复后的 `m6-rootfs` 重新拷进沙箱（注意 `make_sbx` 会从当前 `m6-rootfs` 复制最新脚本）。
- 重跑以下场景即可自动验证闭环：
  - `prefer4` 持久性：设 `/etc/x3-ipv6.mode=prefer4`，执行 `/etc/rc.d/K10x3-ipv6 shutdown` → 断言文件仍为 `prefer4`；随后模拟新一次 `boot` 跑 `/etc/init.d/x3-ipv6 start` → 断言 `x3-ipv6` 应用 `prefer4`（nft 表存在且 `mode=prefer4`）。
  - `do_router` 中途失败：在 `/tmp/fault_set_match` 分别写 `network.wan.proto`、`network.lan.ipaddr`、`dhcp.lan.ignore` 并 `touch /tmp/fault_once` → 断言修复后 `x3-mode router` 返回非零、**不调用 `reboot`**、`/etc/config/network` 与 `/etc/config/dhcp` 完全回到备份内容。
  - 部分 `commit` 失败：`touch /tmp/fault_partial_commit` → 断言返回非零且 `/etc/config/network` **不残留** router `wan`/`192.168.2.1`（真正从备份恢复），未成功恢复前 PENDING 不被静默清掉。
  - `write_default_ap` commit 失败：`touch /tmp/fault_commit` + 无备份跑 `x3-mode ap --force` → 断言不打印“已写回默认 AP”、**不调用 `reboot`**、PENDING 保留。
  - `restore` 部分 `cp` 失败：`echo partial_net > /tmp/fault_cp_partial` → 断言 `restore_from_backup` 回滚成功，`/etc/config` 13 个原文件完整（`sha256sum` 与操作前一致）。
  - `x3-ipv6` `leave` commit 失败：注入 `/tmp/fault_commit` 跑 `x3-ipv6 on` → 断言返回非零、`mode` 不写 `on` 或明确报错、`RA_SAVE` 保留；清故障后重跑 `x3-ipv6 on` → 断言 `ra/dhcpv6` 恢复 `server`。
  - `x3-ipv6` `enter` 幂等：预置 `RA_SAVE` 且 `dhcp.lan.ra=server` 跑 `x3-ipv6 prefer4` → 断言 `ra` 变为 `disabled` 且 `RA_SAVE` 内容未被覆盖。

---

## 九、合规与完整性最终核验

1. **被审文件未改动证明**（2027-01-02 14:01:58 CST 复核，与审计开始时读到的 sha256 逐一相等）：
   ```
   32853d460c42ace4a0367c9f90c882eed811f94f1028de0af9d399888585c241  usr/sbin/x3-mode
   6e549f68aaecfb5acb5486900220c1deb67f9fc84a86946447d996339e9d8798  usr/sbin/x3-ipv6
   abf76c49c3e114cc04c70cec441e1faa574fe99544c84ecaef8b27326390d6f0  etc/init.d/x3-ipv6
   31a042f409ee805ebce8099fc6fc1eb2721cdb829dc1f03cb69a92c052c903d0  etc/init.d/x3-wifi24
   a55ef0250c7db24286a9bea230d3e021ec1e022036f309ff0d61ddb6f9dfb38c  etc/init.d/x3-offloadd
   f7dd7f30e3129a0f85b3d05512857ff3fdeabb83c6ebb7ee6d4be6557ef6aebc  etc/init.d/x3-bridge-ra
   905c26ef004ba0119da14ba255b328f808b9151acebb3970801cebf37f69bbb3  etc/init.d/x3-mode
   b2ff528a837f9b7191c154fbe0d63e32c960dff9b81e7d4d45c48959f811736a  etc/config/dhcp
   82ee08ad0e2f498c6cdbe627c4288049c97d2b4385335f43a3d751332b1a2c42  etc/config/firewall
   ```
2. **真机零接触证明**：本复审全程没有执行任何 `ssh`、`adb`、远程 `ubus`、网络扫描或重启命令；所有命令仅在宿主 `/tmp/audit3_scripts_work` 与隔离 namespace chroot 内执行。宿主 `/etc/config` 不存在，宿主系统配置未被任何测试写入（早先一次外层 heredoc 分隔符嵌套笔误导致几行测试片段在宿主 shell 回显尝试运行，所有目标均返回 `No such file or directory` 或 `command not found (rc=127)`，未创建/修改任何宿主文件，随后全部测试均改用 `write` 工具写入独立脚本文件并在带完整性检查守卫的 chroot 沙箱内执行）。为透明与严谨，特此如实备注这一无影响的测试操作插曲。
3. **证据文件索引**（均保留在 `/tmp/audit3_scripts_work/` 供复查）：
   - `results/t1b.log`：真实 `/etc/init.d/boot boot` 跑 `15_odhcpd` + `99_x3_setup`（闭环 `P2-9`/`P1-1`/`P4-4` 的主证据）。
   - `results/t2.log`：`br_dev` 匿名 `@device[1]`、命名 `br_lan`、命名 `zone_wan` `ACCEPT` 残留（`P2-1` 闭环、`RES-P3-4`）。
   - `results/t3.log`, `t3b2.log`, `t34_extra.log`：`do_router` `set -e` `EV_TESTED` 屏蔽（3 种中途失败）、部分 commit 回滚失败（`NEW-2`）。
   - `results/t4.log`, `t4b.log`, `t4b2.log`：备份 600 权限、`restore` 部分 `cp` 失败清残 `/etc/config`、`write_default_ap` 假成功 reboot（`RES-P1-1`、`NEW-3`）。
   - `results/t5.log` 及 T5b/T11c 实测输出：正常 `bootcheck` 非阻塞回退、`confirm` 防回退、纯 CLI `router→confirm→router` 不可达澄清、`now<ts` 安全、非重启替换 PENDING 时旧 timer 提前回退（`NEW-7`）。
   - `results/t6.log`：`K10x3-ipv6 shutdown` 把 `prefer4` 改成 `on`、router nft 失败 `mode` 不一致、`leave` 删 `RA_SAVE` 不可恢复、`enter` 幂等跳过关 RA、AP nft 批次内容与保留旧表、`nft list` 错误边缘、`relay`/`ignore` 行为（`NEW-1/4/5/6`、`RES-P4-1`、`RES-P3-1`）。
   - `results/t7.log`：`x3-wifi24` 正常 timer、pidfile EXIT trap 清理、cmdline 含 `x3-wifi24`、`stop` 杀子 shell 留孤儿 `sleep` 与 flash 留 `disabled=1`、PID 复用不误杀、`delay=0`（`P3-3` 闭环、`RES-P3-3`）。
   - `results/t8.log`：`x3-offloadd` `procd_set_param` 参数与 `START` 字节偏移/首 250 字节、5 个 x3 服务 `enabled()` 全 0、flowtable glob STA 误匹配、SIGKILL 锁泄漏阻断后续 reload、正常 15s debounce 恰好 1 次 reload 并清锁、`90-x3-ipv6` 守卫。
   - `results/t10.log`：`x3-mode` 无 `set -u` 参数安全、`--wan-admin`、usage 少一行。
   - Python 精确复刻 rpcd `rc.c` 扫描结果输出（正文 6.2 `P2-6` 已引用，对应命令记录在本会话审计日志）。
   - 宿主 busybox ash `if ! ( set -e ... )` / `EXIT` trap on SIGTERM / `local` 函数外 / `sleep & wait` trap 即时性等基础实验输出记录于本会话审计日志（关键片段已贴入对应条目正文）。

---

# 最终裁定与规定汇总字段

## 裁定理由简述
- **默认全新刷机 AP 桥接配置安全**：ROM `ignore=1`、`ra/dhcpv6=disabled`、`config odhcpd` 使 `15_odhcpd` 不再覆写 RA/DHCPv6，`flow_offloading` 直带 ROM，`x3-offloadd` 的 `START` 位置与 `respawn retry=0` 无限重试均正确，K/S 链与权限齐全。因此不存在“刷机后默认 AP 就抢 DHCP/断网”的 P0 级问题。
- 但本轮修改的核心目标（自动回退安全网与 IPv6 模式持久化）仍存在 **必现的持久化丢失回归**（`NEW-1`：`prefer4` 每次干净重启都被改回 `on`）和 **多处失败路径下半配置/假成功回滚并删 PENDING 的 P1 级问题**（`NEW-2`、`NEW-3`、`RES-P1-1`），外加 router `prefer4` 保存/恢复的两个 P2 逻辑错误（`NEW-4`、`NEW-5`）。
- 按“存在未闭环 P1 即不予放行（NO-GO）；P1 清零后剩余 P2 可视风险给 GO-with-fixes”的标准，M6 终版 #3 脚本部分裁定 **NO-GO**。完成第 8.1 节 P1 修复（强烈建议连同两个 P2 一起修）并通过 8.2 本地沙箱回归后，可复审升级为 **GO**。

VERDICT: NO-GO

ROUND1_CLOSURE:
- P1-1: 部分闭环（ROM `etc/config/dhcp` 已带 `option ignore '1'`、`write_default_ap` 设 `ignore=1`；残留 `ensure_bridge_ra` 不兜底 `ignore`，旧/自定义 overlay 保留升级路径风险降 P3 见 `RES-P3-1`）
- P1-2: 部分闭环（临时目录解压+4 必需文件校验已拦截截断/坏 tar，实测 `tar -tf` 返回 0 但 `tar -xf` 返回 1 被正确拒绝；`restore` 成功路径先恢复后删 PENDING、`bootcheck` 增加默认 AP fallback；仍残留非原子 `rm -rf /etc/config` 与 `cp` 失败无回滚 P1 → `RES-P1-1`，及兜底前删 PENDING + `write_default_ap` 假成功 → `NEW-3` P1）
- P1-3: 部分闭环（PENDING 前移到 UCI 前并写 epoch、备份 `.tmp`+校验+`mv`+600 已闭环、绝对 deadline 与 `now<ts` 保护有效；残留 `do_router` 子 shell `set -e` 被 `EV_TESTED` 屏蔽且 `uci revert` 撤不掉已提交 package 导致半提交/丢 PENDING → `NEW-2` P1；无 RTC/NTP 时钟回拨边界残留 P3 → `RES-P3-2`；`confirm` 孤儿 timer sleep 残留 P4 → `NEW-7`）
- P2-1: 已闭环（`br_dev` 正则兼容 `@device[N]` 与命名 section；真编译 uci 验证 `uci show` 默认输出 `@device[N]` 而非 cfg id，且两种引用 `set/add_list` 均正常；多 device 与命名 `br_lan` chroot 实测改对端口，fallback 有 `name=br-lan` 校验）
- P2-2: 主项已闭环，残留降 P3（`stop()` 已不再持久写 `radio0.disabled=1`，cmdline 防 PID 复用误杀；但 `start()` 仍每 boot 两次 `commit wireless` 写 flash，窗口内 stop/掉电留 `disabled=1` 在服务被 disable 时不自愈 → `RES-P3-3` P3）
- P2-3: 基本闭环，残留 P4 边缘（`prefer4` 已改单批 `destroy`+建表原子替换、`return $?` 正确，内核 6.18 `NFT_MSG_DESTROYTABLE` ENOENT=0 源码证实，失败保留旧表；`on` 的 `nft delete` 失败会返回 1；仅 `nft list` 非不存在错误被误当表不存在残留 P4 → `RES-P4-1`）
- P2-4: 已闭环（`ensure_bridge_ra` `uci set`/`commit` 失败均 `uci revert dhcp` 并用 `logger` 记 syslog，不受 init stdout/stderr 重定向吞没影响）
- P2-5: 已闭环（`is_router()` 已纳入 `network.wwan` 并与 `bridge-ra` 一致；`ra=relay` 且 `dhcpv6=server` 时只把 `dhcpv6` 关为 `disabled`，注释同步一致，chroot 实测通过）
- P2-6（含 P2-6 补充）: 已闭环（`START=96`/`STOP=10`/`USE_PROCD=1` 在第 5/6/7 行，`START` 字节偏移 243；用 sha 与固件二进制一致的 rpcd `rc.c` 精确模拟 `x3-offloadd` 为 `start=96, stop=10, use_procd=1, enabled=true`，其余 x3 均 `enabled=true`；附注 init 注释“255 字节”实为“最多 11 行、每行 254 字节”的小措辞偏差，不影响本文件）
- P2-7: 原 Round-1 报告不存在该编号（P2 编号为 1,2,3,4,5,6,8,9 共 8 条，特此说明未遗漏）
- P2-8: 部分闭环（已新增 `router_prefer4_enter/leave` 按 Round-1 推荐用 UCI 关 router 本机 `ra/dhcpv6` 的源码级主机制；但存在失效实现缺陷与关机回归，已单列 NEW-1 P1、NEW-5 P2、NEW-4 P2、NEW-6 P3；`ra=relay` 保留策略下中继 RA 走本机 OUT 链不经过 bridge forward，作为非默认手工 relay 的已知边界记录）
- P2-9（含并入的原 P3-5）: 已闭环（ROM `dhcp` 新增 `config odhcpd` 段使 `15_odhcpd` 走已配置分支；chroot 真 `/etc/init.d/boot boot` 实测 `15_odhcpd` rc=0 被删、`ra/dhcpv6` 保持 `disabled`、`piodir`/`hostsdir` 正常补齐；源码证实 odhcpd ipv6only + `maindhcp=0` 不处理 `dhcpv4`、不读 `ignore`，dnsmasq `ignore=1` 在读取 `dhcpv4` 前 `no-dhcp-interface` 早退；`do_router` `ignore=0` 正常；S34 继续兜底旧 overlay）
- P3-1（原降 P4 卫生项）: 已闭环（4 个新 K 链已补且编号与 `STOP=` 全匹配，5 个 x3 服务 `rc.common enabled()` 实测全 rc=0；`K10x3-offloadd` 经 `procd service delete` → `instance_stop(in,true)` 在 `K90network` 前优雅停守护且不 respawn；补 `K10x3-ipv6` 引起的 `stop()` 关机副作用另见 `NEW-1`）
- P3-2: 脚本层 `respawn` 子项已闭环（经与固件 `sbin/procd` sha 完全一致的 procd 源码核实 `respawn 3600 5 0` 的 `retry=0` 在 `instance.c:913` 表示无限重试、固定 5s 间隔，非“不重试”）；其余 `clsact_owned`/SIGKILL/cleanup 连带删除 filter 属 C daemon 内部项，移交 daemon 复审线核对 M6 新二进制对应 C 源码
- P3-3: pid 与误杀子项已闭环（正常到期 EXIT trap 删 pidfile；被 `stop()` SIGTERM 杀时 ash 不跑 EXIT trap 但 `stop()` 自己 `rm -f` 删 pid；cmdline 校验防误杀实测有效；孤儿 `sleep` 只睡到自然醒不执行任何后续命令，无害；DFS 时序部分归 `P3-8`）
- P3-4: 已闭环（`wireless`/`rpcd`/`shadow` 600；公开仓 `patches/rootfs/` 15 个文件与 m6 逐字节一致、无真实凭据/PSK/hash/MAC；README 第 23 行已注明 `x3-offloadd.uc` 为不安装的历史参考）
- P3-5: 已随 `P2-9` 闭环（并入 `P2-9` 处理）
- P3-6: 部分闭环（备份 `umask 077`+`chmod 600` 实测闭环；`--wan-admin` 管理面暴露已有明确脚本提示属调试设计注记；router ULA/DHCPv6 无公网 IPv6 上游（WAN 静态无 PD）与 WAN 静态 `.13` 未改动，保留原 P3 级设计/文档注记性质，不计入新增缺陷）
- P3-7（原报告实测后降级并入 P4 第 9 项）: 维持已关闭（`term_timeout 10` 充足、procd 无并发双实例；保留 restart 异步返回需轮询收敛、Postcheck 勿凭瞬时 `pidof` 多命中的运维注记）
- P3-8: 未改动机制，维持原调优注记（仍固定从 S10 `sleep 90`，`delay=0` 立即关延迟语义清晰；与 5G DFS CAC 耦合的非根治方案保持 Round-1 调优建议，不计入新增/阻断缺陷）
- P3-9: 部分闭环（`br_dev` 已修好并实测；`zone_wan` 未泛化，命名 `zone 'wan'` 时返回空并静默跳过 wan `input` 与 `wwan` 入 zone → `RES-P3-4` P3）
- P4-1: 已闭环（`etc/config/*` 644 且 `wireless`/`rpcd` 600，`shadow` 600，`x3-*` 配置与 sysctl 文件 644；无 CRLF；全部 11 个脚本 busybox `ash -n` 通过；`etc/rc.d` 无断链无孤儿）
- P4-2: 基本闭环（已改 `pidof odhcpd` 消除 grep 误判，且 `pidof` 守卫避免 S34 提前拉起 odhcpd；残留每次开机 3 次幂等 `ensure_bridge_ra` 小冗余为 P4 → `RES-P4-3`）
- P4-3: 公开仓脱敏部分已闭环（见 `P3-4`）；`90-x3-wed` 在 `kmodloader` 后执行未改，ROM `modules.conf` 已正确故仅旧 overlay 首启时序残留 P4 → `RES-P4-4`
- P4-4: 已闭环（ROM `firewall` defaults 已带 `flow_offloading '1'` 与 `flow_offloading_hw '1'`，与 `99_x3_setup` 幂等同值不冲突，首启实测均为 1）
- P4-5: 维持已核实正常项（`S95` 字母序 `done < maofan-collector < x3-ipv6` 无冲突，无废弃 `.uc`/`x3-perf` 残留）
- P4-6: 已闭环（`init.d/x3-offloadd` 已删除三行重复 `insmod`，消除启动 `module is already loaded` 噪声）
- P4-7: 主项未闭环且后果加重（`x3-mode` 仍不同步 `x3-ipv6.mode`/nft/`RA_SAVE`，持久 `prefer4` 与 router `ra=server` 冲突且开机 S35→S95 有 RA 先开后关窗口，建议升 P3 → `RES-P3-5`）；usage 少一行未改 P4 → `RES-P4-2`
- P4-8: 维持正常项（AP gateway/dns 合理性、`do_router` 默认路由/metric 设计、默认 wan zone `masq/input=REJECT`、hotplug 守卫逻辑均复核无回归）
- （原报告第 9 个 P4 计数即上列 `P3-7`；补充批次 `P2-6 补充`、`P3-2 补充实测`、`P3-7 补充` 已分别并入对应主条目的源码与实测复核中）

NEW_ISSUES: P0=0 P1=3 P2=2 P3=1 P4=3

（补充对照口径，便于汇总：`RES-*` 的 Round-1 待修残留为 P0=0 P1=1 P2=0 P3=5 P4=4；`NEW_ISSUES` 与 `RES` 合并去重后全部待修项为 P0=0 P1=4 P2=2 P3=6 P4=7，详见第七节总表。）
