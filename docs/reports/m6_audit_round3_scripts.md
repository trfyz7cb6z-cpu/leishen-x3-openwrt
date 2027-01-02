# M6 #4 Round-3 只读复验报告 — scripts 线（`x3-mode` / `x3-ipv6` / 生命周期与配套脚本）

- **审计对象**：`<workspace>/m3-work/m6-rootfs`（下称 `M6`）
- **对照报告**：Round-2 `/tmp/m6audit_r2/scripts.md` 的 19 项（P1×4、P2×2、P3×6、P4×7）
- **真机记录**：`<workspace>/x3-owrt/reports/raw/m6_4_verify.txt`（574 行，只读核对，未连接真机）
- **约束遵守**：全程未修改 `m6-rootfs` 内任何被审文件（结束时 sha256 逐文件复核全部一致），未 SSH/adb 连接真机；全部实验均在 `/tmp/audit3_scripts_work/` 下的隔离沙箱（`unshare` user/mount/PID namespace + chroot + 真实 overlayfs 挂载）中完成。

---

## 0. 总结论（先读）

**`VERDICT: NO-GO`**（0 未闭环的 `GO` 条件未达到）。

Round-2 的 19 项中，**15 项已闭环**，**4 项未完全闭环**；此外发现 **1 项新增 P4 卫生问题**。未闭环/仍成立项按严重度排列如下：

| 编号 | 对应 R2 项 | 严重度 | 一句话问题 | 文件:行 |
|---|---|---|---|---|
| **R3-1** | `RES-P1-1` 未闭环 | **P1** | `restore_from_backup` 在 overlayfs（`redirect_dir=nofollow`）上对 merge `/etc/config` 的 `mv` 退化为 EXDEV 复制+逐文件删除（非原子）；`mv1` 中途失败直接 `rm -rf "$_new"` 丢弃新配置且不还原 `$_old`，mv1→mv2 间硬断电后 `/etc/config` 缺失（whiteout），之后每次开机的 `bootcheck`/`revert` 都因 `mv` 源目录不存在 + `write_default_ap` 找不到 `br-lan` 双失败而**永久无法自愈**（有有效备份也救不回来）；无 PENDING 时下次开机直接无 `/etc/config` 启动 | `usr/sbin/x3-mode:95-123`（核心 `:109-113`），关联 `:274-286`、`:360-374`、`:243-254` |
| **R3-2** | `NEW-7` 未闭环（新实现回归） | **P2** | ① `bootcheck` 子 shell 内 `echo $$ > "$TIMER_PIDFILE"` 写的是父 shell 死 PID，导致 `kill_pending_timer` 杀不到 timer；② `seen>=2` 分支 `sleep 5` 后**不检查 PENDING 是否存在/nonce**，用户执行 `x3-mode confirm` 显示“已确认”后仍被回退 AP 并重启；③ `seen` 每次调用 `bootcheck` 都 +1，无锁/无 per-boot 去重（注释声称按 pidfile 去重但代码未实现），同一次开机重复执行 `bootcheck` 会在**没有发生任何重启**的情况下触发立即回退；④ 写回 PENDING 的 `:384` 无 `\|\| true`，在 `set -e` 下若写盘失败会直接退出且不启动 timer | `usr/sbin/x3-mode:17`、`:209-217`、`:376-425`（`:384`、`:390`、`:392-397`）、`:432-436` |
| **R3-3** | `NEW-6` 主路径已闭环，残留降为 P4 | **P4** | 主路径（无原 `RA_SAVE`、nft 失败）回滚已正确；残留 3 个复合异常边界：① 进入前已有陈旧 `RA_SAVE` 时 apply 失败调 `router_prefer4_leave` 会按旧 `RA_SAVE` 恢复而非本次进入前状态；② `apply prefer4` 成功但 `write_mode prefer4` 失败时不回滚 nft 表与本机 RA（直到重启 S34 才自愈）；③ `router_prefer4_enter` 新建 `RA_SAVE` 后 `commit` 失败退出时不清理刚建的 `RA_SAVE` | `usr/sbin/x3-ipv6:88-108`、`:167-186` |
| **R3-4** | `RES-P4-2` 未闭环 | **P4** | `usage` 仍为 `sed -n '2,15p' "$0"`，但因第 10 行新增一行折行，`bootcheck` 注释已下移到**第 16 行**，实测 `x3-mode --help` 输出仍止于 `wwan-off`、漏印 `bootcheck` | `usr/sbin/x3-mode:16`、`:440` |
| **R3-5** | 本轮新增小问题 | **P4** | 切换/默认 AP 写入失败分支（尤其 `restore_from_backup` 也失败或 `write_default_ap` 中途失败时）不执行 `uci revert`，残留 `/tmp/.uci` staged delta（实测失败后 `uci get network.lan.ipaddr` 读到暂存的 `192.168.2.1` 而 flash 为 `192.168.1.13`；后续任意带包 `uci commit` 可将其落盘） | `usr/sbin/x3-mode:139-159`、`:249-254`、`:128-161` |

**明确结论**：其余 **15/19 项已确认闭环**，包括本轮重点改的 `x3-ipv6` 生命周期/`NEW-1`/`NEW-4`/`NEW-5` 与 `NEW-6` 主路径、`x3-wifi24` RAM-delta、`15_odhcpd`/`90-x3-wed`/`dhcp` 首启零写优化、`hotplug` 防抖与陈旧锁自愈、`zone_wan` 匿名/命名兼容、`do_router` 显式错误检查与不重启中止。只需修掉 **R3-1、R3-2** 两个阻断项（以及顺手修 R3-3/R3-4/R3-5 几行加固）并做一轮本地 overlay 断电/故障回归即可转 `GO`（**不要求对现网真机做破坏性注入**，理由与方法见第 5 节末尾）。

---

## 1. 审计文件指纹（Round-3 会话开始与结束两次核对一致）

| 文件（相对 `M6`） | sha256 | 大小 (B) | 与真机 `m6_4_verify.txt` 对应关系 |
|---|---|---|---|
| `usr/sbin/x3-mode` | `81b551a00f7279d9ec2c65d84bd13a63cf23639344b975e2eb6892484e1e32d2` | 16868 | 本轮重点改动（`restore_from_backup`、`write_default_ap`、`do_router`/`do_ap` 失败分支、`bootcheck`/`confirm`/`kill_pending_timer`、`zone_wan`） |
| `usr/sbin/x3-ipv6` | `f10dd9165f836ca52ced805c7e0613a590c781339e9dfa9f40de8602571dc29e` | 8423 | `x3-ipv6` 侧改动（`NEW-4/5/6`、`RES-P3-1`、`apply on` 单行 `destroy`） |
| `etc/init.d/x3-ipv6` | `db382c3ffb33a8325d70e01da2c29c627aebcb431f92915b05d0c08813f03669` | — | `START=34`、`stop`/`shutdown` 不写 mode；`etc/rc.d/S34x3-ipv6` 存在，旧 `S95x3-ipv6` 已删（真机日志 `:568` 亦确认） |
| `etc/init.d/x3-wifi24` | `115240a030d448df78282f7dc9a591e75d91a5a783e04040fc7aa2dc19931708` | — | RAM UCI delta 方式（真机日志 `:565-566` 确认 `/etc/config/wireless` 与 `/rom` sha 完全相同） |
| `etc/hotplug.d/net/30-x3-flowtable` | `80d6a291bd44fa75c692e52bb3e3eb8727e725748e529e2b80d38425c71d7594` | — | STA glob 排除 + `mkdir` 锁 + 2min 陈旧锁清理 + `EXIT`/信号 trap |
| `etc/config/dhcp` | `10867228fbc71bbeeb11c780f203e2cd644ad2608eb3c3cab24d86954e46d6df` | 2020 | `config odhcpd` 内预置 `piodir`/`hostsdir`，LAN `ra/dhcpv6=disabled`、`ignore=1` |
| `etc/config/firewall` | `82ee08ad0e2f…`（未改） | — | 未变 |
| `etc/uci-defaults/15_odhcpd` | `05d6453efe306566855393839a8de6945443d668e9fe3618177fcaa1e1db724c` | 2715 | 第 47 行顶层 `local` 改为普通赋值，`commit=0` |
| `etc/uci-defaults/90-x3-wed` | `a2e6c4cbcc058364f30201cf483a2f15c62c55d1d6f8582eef7658d0f493c74c` | 707 | 仅内容不匹配才 `sed` 写入，ROM 正确时零写 |
| `etc/uci-defaults/99_x3_setup` | `27babcac43c38930415caf3c79c437bab41635a90203c3edc8842558d9bda727` | — | 未变，回归核对正常 |
| `etc/init.d/x3-offloadd` | `a55ef0250c7db24286a9bea230d3e021ec1e022036f309ff0d61ddb6f9dfb38c` | — | 与真机日志 `:11` 一致；`ubus rc list` start=96（`S96x3-offloadd`，日志 `:552`、`:568`） |

公开仓库 `patches/rootfs/` 同步核对（仅作附注）：`x3-mode`、`x3-ipv6`、`x3-ipv6.init`、`x3-wifi24.init`、`30-x3-flowtable.hotplug`、`dhcp.config` 均与 `M6` 逐字节一致。

---

## 2. 复验方法与测试环境（为什么 R2 沙箱和真机正路径没发现 P1）

### 2.1 真实 overlayfs chroot 沙箱（不是 tmpfs `/etc`）

R2 自测（以及此前多轮脚本沙箱）把 `/etc` 作为普通目录（ext4 目录/tmpfs）测试，此时 `mv /etc/config /etc/.config.old.$$` 走的是 VFS 单次原子 `rename(2)`。而 **X3 真机根文件系统是 overlayfs**（`m6_4_verify.txt:449` 实测挂载行）：

```
overlayfs:/overlay / overlay rw,noatime,lowerdir=/,upperdir=/overlay/upper,workdir=/overlay/work 0 0
```

R3 在 `/tmp/audit3_scripts_work/r3/ovlx_lib.sh` 搭建真实 overlayfs chroot：
- `lowerdir` = `m6-rootfs/etc`（只读参考层，模拟 ROM `/rom`），`upperdir`/`workdir` = 宿主机持久目录（模拟 JFFS2 `/overlay/upper`）。
- 挂载内核参数为默认 `redirect_dir=nofollow`（与 X3 内核 `target/linux/generic/config-6.18:4924` `# CONFIG_OVERLAY_FS_REDIRECT_DIR is not set` 一致；源码核对 `fs/overlayfs/params.c:120-125,659-663`、`overlayfs.h:628-631`、`dir.c:988-992,1154`）。
- **每次模拟一次“重启”都用新的 `unshare -rmpf` 命名空间重新挂载 overlay**，清空模拟 tmpfs（`$B/root/tmp`），保留持久 `upper_etc` 与 `/root`（`/var -> tmp` 按真机 `/etc/init.d/boot` 行为补 `mkdir -p /var/run`）。
- chroot 内直接运行从 `M6` 原样拷贝的 `/bin/busybox`（真机同款 busybox 1.38.0 ELF）、`/usr/bin/uci`（由 wrapper 转发到真 `uci.real`，故障注入**只匹配 `set/add_list/delete/rename` 写命令**，避免误伤 `uci get` 读取），以及未改一字的被审脚本 `x3-mode`、`x3-ipv6`、`init.d/*`、`uci-defaults/*`、`hotplug.d/*`。
- 断电模拟：在沙箱内部用标记文件精确对齐到指定 syscall 间隙（如 `mv1` 已真实执行完毕、`mv2` 尚未执行），宿主机侧直接向**内层 PID namespace 的 init 及整个进程组发送 `SIGKILL`**（不经任何 `sync`/cleanup/EXIT trap，等价于物理掉电），随后在新的 `unshare` 挂载上检查持久 `upper_etc` 与下次启动 `S99x3-mode boot` 的真实行为。

### 2.2 方法学边界说明（诚实区分沙箱伪影与真机共性）

- 在用户命名空间（`unshare -rm`）里做不带 `userxattr` 的 overlay 挂载时，内核无法写 `trusted.overlay.*` xattr，会进入 `noxattr` 分支，此时对 merge 目录删空内容后的 `rmdir` 返回 `EIO`（我们在直接 `syscall(SYS_unlinkat)`/`syscall(SYS_rmdir)` 新进程中验证：`noxattr` 下 `rmdir rc=-1 errno=5`，而 `userxattr` 挂载下 `rmdir rc=0`）。X3 真机 JFFS2 在 init_user_ns 以 root 挂载且 `CONFIG_JFFS2_FS_XATTR=y`，`trusted.overlay.*` xattr 可用，属于 xattr 可用路径。
- **因此本报告 P1（R3-1）的核心证据不依赖 `noxattr` 伪影**：在 `userxattr`（即 xattr 可用、语义等价真机 JFFS2）挂载下：
  - 目录级 `rename("/etc/config", "/etc/.config.old.$$")` **同样返回 `EXDEV`**（内核 `ovl_can_move` 只看 `redirect_dir` 模式与目录是否为 merge/lower 类型，与 xattr 无关）；
  - busybox `mv` 同样走 **复制树到 `_old` → 逐个 `unlink` `/etc/config/*`（产生文件级 whiteout）→ `rmdir /etc/config`**（syscall 跟踪实测记录到 `rename(...) -> errno=18` 后跟十余次 `unlink` 和一次 `rmdir`）；
  - mv1→mv2 断电窗口导致 `/etc/config` 在上层变为 **whiteout 字符设备（`0,0`）**，下次挂载合并视图下 `/etc/config` 完全不存在，后续自动回退同样 100% 无法恢复。
- 沙箱模拟首启后状态：`board-base.json` 已生成、`/etc/uci-defaults` 已被首启清理（在持久层表现为白化删除）、`99_x3_setup` 不会在后续开机重跑（`m6_4_verify.txt` 证实设备已过多轮重启）。

---

## 3. 真机日志 `m6_4_verify.txt` 交叉核对

- 真机已覆盖且通过的项：
  - `NEW-1`：`:216-228` `mode=prefer4 rules=4` 跨 `reboot` 保持，`mode_file=prefer4`（`K10` shutdown 未再把 mode 改回 `on`）。
  - `S34` 启动顺序与 `rc.d` 链接：`:568` `S34x3-bridge-ra S34x3-ipv6` 均存在、无 `S95x3-ipv6`，`K10x3-ipv6` 存在；`:543` `X3RCD=2` PASS。
  - `x3-wifi24` 不落盘：`:565-566` `/etc/config/wireless` 与 `/rom/etc/config/wireless` sha 均为 `f1d48382…`；`:557-561` `start=10 stop=98`；2.4G 延迟正常拉起（`:35`、`:172`、`:302`）。
  - 结束态干净：`:541` `X3MODE=模式: ap (pending=no)`，`:547` 最终 `POSTCHECK PASS (41/41)`（`pending=no`，无残留 PENDING 定时炸弹）。
  - 中间 `:338` 的 `POSTCHECK FAIL (39/41)` 由 `:571-573` 说明为重启后 2.4G 90s 延迟尚未到点（WLAN 两项未过），15:43 延迟结束后 41/41 PASS，非脚本回归，核对属实。
- 真机**未覆盖**的路径（因此正路径全绿不能证明闭环）：
  - `restore_from_backup` 的非正常路径/失败回滚路径/断电中断路径（真机只跑了成功完成的 `router`→`ap`/`ap --force`，没有断电打断，也没有注入写盘失败）。
  - 第二次未确认重启（`seen>=2`）分支的 `confirm` 取消逻辑（真机没测 `seen=1` 持久状态下再次重启后再 `confirm`）。

---

## 4. Round-2 全部 19 项逐项核销

| R2 项 | 原级别 | R3 结论 | 证据摘要与说明 |
|---|---|---|---|
| **NEW-1** `init.d/x3-ipv6` stop/shutdown 改 mode | P1 | **已闭环** | `etc/init.d/x3-ipv6:13-20` `stop()`/`shutdown()` 只做 `nft delete table bridge x3ipv6 … \|\| true` + `return 0`，不再写 `mode`；`START=34`。实测 `K10x3-ipv6 shutdown`/`stop` 后 `mode` 仍为 `prefer4`、nft 表清除，`S34x3-ipv6 start` 恢复应用 `prefer4`（`rules=4`）；真机 `:216-228` 跨重启保持通过。 |
| **NEW-2** `do_router` 应用失败检查与回滚 | P1 | **已闭环（脚本控制流）** | `apply_router_uci`（`:165-207`）所有 `uci set/add_list/delete` 及 3 次 `uci commit` 均显式 `\|\| return 1`（幂等项 `\|\| true`）。fresh sandbox 独立注入 6 组故障：① `network.wan.proto` set 失败、② `network.lan.ipaddr` set 失败、③ `dhcp.lan.ignore` set 失败、④ network 已部分提交但 commit 返回失败（partial commit）、⑤ network commit 成功而 dhcp commit 失败、⑥ 无 wan firewall zone（`:175` 在改 UCI 前就 `return 1`）——结果**全部 `rc=1`、`reboot=NO`、`PENDING` 成功回滚后删除、`network/dhcp` 文件 sha 与切换前完全一致、`lan.ipaddr=192.168.1.13`、`dhcp.lan.ignore=1`**（`results/fresh_matrix.log`）。`apply` 与 `restore` 双失败时保留 PENDING、不重启（实测通过）。注：其回滚所依赖的 `restore_from_backup` 自身在 overlay 异常/断电下有 P1 缺陷，单独计为 R3-1（`RES-P1-1`）。 |
| **NEW-3** `write_default_ap` 假成功与提前删 PENDING | P1 | **已闭环** | `write_default_ap`（`:128-161`）所有 UCI 写入与 commit 均 `\|\| return 1`。实测损坏/截断备份 tar 时 `do_ap` 回退到默认 AP 成功才重启；备份损坏 + `uci commit` 注入失败时 `do_ap` `rc=1`、不重启、不删 PENDING、配置仍在（`results/router_matrix_clean2.log` MATRIX 3）；`revert_to_ap_and_reboot` 同样只在恢复或默认 AP 写成功后删 PENDING 并重启。失败分支遗留 `/tmp/.uci` delta 另记 P4（R3-5）。 |
| **RES-P1-1** 备份恢复非原子/异常安全 | P1 | **未闭环（P1，见 R3-1）** | 见第 5 节 R3-1 完整证据。正常 merge overlay 下首次 `mv /etc/config …` 非原子，部分失败/掉电后不可自愈。 |
| **NEW-4** `router_prefer4_leave` 提前删 `RA_SAVE`、吞错 | P2 | **已闭环** | `usr/sbin/x3-ipv6:113-128` 先 `uci commit dhcp` 成功后才 `rm -f "$RA_SAVE"`；失败 `uci revert` + logger + `return 1`。调用处 `:194-197` `on` 遇 leave 失败立即 `exit 1`（不 apply、不写 mode）。实测注入 commit 失败：`rc=1`、`mode=prefer4`、`RA_SAVE` 保留、`nft` 表未动；清除故障后重跑 `x3-ipv6 on`：`rc=0`、`mode=on`、`ra=server/dhcpv6=server`、`RA_SAVE` 删除、nft 表清空（`results/ipv6_suite_clean.log` IPV6-3）。 |
| **NEW-5** `router_prefer4_enter` 有 `RA_SAVE` 就跳过关闭 RA | P2 | **已闭环** | `usr/sbin/x3-ipv6:97-105` 无论 `RA_SAVE` 是否已存在都检查当前 `ra`/`dhcpv6`，非全 `disabled` 就执行 set+commit，失败返回 1。实测预置 `RA_SAVE` 后把 `ra` 改回 `server` 再跑 `prefer4`，结果 `ra=disabled` 且 `RA_SAVE` 保留原保存值（`results/ipv6_suite_clean.log` IPV6-4）。 |
| **NEW-6** `prefer4` nft 失败不回滚 RA | P3 | **主路径已闭环；残留 P4（见 R3-3）** | 常规场景（原本无 `RA_SAVE`，`ra/dhcpv6=server/server`）注入 `nft` batch 失败：`rc=1`，`mode` 仍为 `on`，`ra=server`、`dhcpv6=server` 已恢复，`RA_SAVE` 已删，nft 表不存在（`:175-180` 调用 `router_prefer4_leave` 回滚成功，`results/ipv6_suite_clean.log` IPV6-5 Case A）。复合异常残留见 R3-3（P4）。 |
| **RES-P3-1** `ensure_bridge_ra` 不补 `ignore=1` | P3 | **已闭环** | `usr/sbin/x3-ipv6:56-83` AP 分支一次性设置 `ra=disabled, dhcpv6=disabled, ignore=1` 并单次 commit；relay 分支在 `dhcpv6!=disabled` 或 `ignore!=1` 时设置 `dhcpv6=disabled, ignore=1` 并 commit（保留 `ra=relay`）。实测 AP 补 `ignore=1`、relay 补 `dhcpv6=disabled/ignore=1` 且已满足时 0 次 commit/0 次 odhcpd restart（`results/ipv6_suite_clean.log` IPV6-2）。 |
| **RES-P3-2** 无 RTC 跨重启计时永不达 300s | P3 | **已闭环（跨重启计数逻辑本身）** | 新 PENDING 格式 `nonce\nseen`（初始 `0`，存于持久 `/root` 非 tmpfs），`bootcheck` 将 `seen` 加 1 写回：`seen=0→1` 走 60×`sleep 5` 单调循环（实测窗口内保持、满 60 轮后自动回退 AP `192.168.1.13` 并 `reboot`，`results/` `run_seen_test2.py` 输出），跨真实重启（PENDING 落盘）第二次开机 `seen=1→2` 立即进入回退分支。RTC 跳变不再影响 300s 单调窗口。`confirm`/重复调用缺陷归 `NEW-7`（R3-2）。 |
| **RES-P3-3** `x3-wifi24` 多次写 flash、掉电留 `disabled=1` | P3 | **已闭环** | `etc/init.d/x3-wifi24:10-44` 全程不 `commit wireless`：`start` 仅 RAM delta 设 `disabled=1`（不 commit）并后台 `sleep D` 后 `delete` delta + `wifi up radio0`；`stop` 杀 pid、清 pidfile、删 delta + `wifi down radio0`；`D<=0` 直接删 delta + `wifi up`。实测（补 `/var/run` 后，与真机 `/etc/init.d/boot` 一致）`start` rc=0、pidfile 指向存活子 shell、窗口内 `disabled` 读为 1 而 flash sha 不变；到期后 delta 删除、pidfile 自删、`wifi up` 执行一次、flash sha 不变；中途 `stop` 后子 shell 死亡（无迟到 `wifi up`）、pidfile/delta 清除、flash sha 不变。真机 `:565-566` flash sha 亦验证不变。 |
| **RES-P3-4** `zone_wan` 不支持命名 wan zone | P3 | **已闭环** | `zone_wan`（`:24-27`）返回 `@zone[N]` 或 section 名，所有调用处统一用 `firewall.$z`（`apply_router_uci:174,199,201`、`write_default_ap:138,155`、`do_wwan:320,323-324`、`do_wwan_off:340,343,346-347`）。实测匿名 `@zone[1]` 与命名 `config zone 'wan'` 均正确改 `input=REJECT`；无 wan zone 时 `do_router` 在写任何 UCI 前失败并安全退出（rc=1、不重启、配置不变）。专项边界分析见第 6 节问题③。 |
| **RES-P3-5** 跨模式 `x3-ipv6.mode`/nft/`RA_SAVE` 与启动顺序不同步 | P3 | **已闭环** | `do_router` 成功后（`:256-258`）删除 `RA_SAVE` 并把 `/etc/x3-ipv6.mode` 原子写为 `on`；`init.d/x3-ipv6` `START=34`（`S34x3-ipv6` 在 `S35odhcpd` 之前，`S34x3-bridge-ra` 字典序也在其前，procd `rcS` 串行执行）；`start()` 直接调用 `/usr/sbin/x3-ipv6 "$M"`（内部已按模式调 `ensure_bridge_ra`/`router_prefer4_leave` 并清理/安装 nft）。router `mode=on` 时 S34 先执行 `apply on` 清理可能残留的 prefer4 nft 表且保留 `ra=server`，S35 odhcpd 启动即可正确发 RA；router `prefer4` 时 S34 关本机 RA 并装 nft 均早于 S35 odhcpd，消除了原来 S35→S95 窗口。 |
| **RES-P4-1** `apply on` 用 `nft list` 判表是否存在 | P4 | **已闭环** | `usr/sbin/x3-ipv6:132-140` 使用 `nft -f -` 单行 `destroy table bridge x3ipv6`（表不存在时亦 rc=0），仅依据 `nft -f` 返回码判失败。 |
| **RES-P4-2** usage 漏印 `bootcheck` | P4 | **未闭环（见 R3-4）** | 改成了 `2,15p`，但行号因折行下移至 16，实测仍漏印。 |
| **RES-P4-3** S34 重复调用 `ensure_bridge_ra` | P4 | **已闭环** | `init.d/x3-ipv6:10` `start()` 只调用一次 `/usr/sbin/x3-ipv6 "$M"`（内部对 AP `on` 调一次 `ensure_bridge_ra`，router `on` 不重复调）；与 S34 `x3-bridge-ra` 合计至多幂等调用 2 次且都早于 S35 odhcpd，无冗余重启。 |
| **RES-P4-4** `90-x3-wed` 每次启动写 overlay | P4 | **已闭环** | 实测真 `/etc/init.d/boot boot`（含 `boot` 函数上下文）在 `m6-rootfs` 原始正确 `modules.conf` 下运行：`90-x3-wed` 被首启正常消费删除，且持久 overlay `upper_etc/modules.conf` **未生成**（0 拷贝 0 写入）；模拟旧 overlay 存在 `wed_enable=0 npu_rx=1` 时仍能正确改为 `wed_enable=1 npu_rx=0`。 |
| **NEW-7** timer 身份绑定 / `confirm` 清理 / `bootcheck` 去重 | P4 | **未闭环（升级为 P2，见 R3-2）** | `confirm` 杀不到 timer（`$$` 写错 PID），`seen>=2` 分支不复核 PENDING/nonce，重复 `bootcheck` 无去重会误回退。实测后果直接违背 `confirm` 承诺，严重度升为 **P2**。 |
| **NEW-8** flowtable hotplug 锁与 STA 接口误触发 | P4 | **已闭环** | 目标 busybox `.config` 含 `CONFIG_FEATURE_FIND_MMIN=y`（沙箱实测 `find -maxdepth 0 -mmin +2` 正常匹配）。隔离沙箱实测：① 仅 `phy0-ap0.sta0`/`phy1-ap1.sta2` 事件 → 0 次 `firewall reload`、不建锁；② 0.5s 内 `phy1-ap0`+`phy0-ap0` 两次事件 → 仅 1 次 `firewall reload`，15s 后锁目录清理；③ mtime 为 2020 年的陈旧锁 → 下次事件自动清除并新建锁，reload 完成后正常 `rmdir` 清锁（`SIGKILL` 残留锁也不会永久卡死防抖）。 |
| **NEW-9** `15_odhcpd` 顶层 `local` 在非函数调用下报错 | P4 | **已闭环** | 第 47 行已改为普通赋值。实测：`sh /etc/uci-defaults/15_odhcpd` 独立执行 rc=0；顶层 `. ./15_odhcpd` source rc=0；`dhcp` 文件 sha 保持 `10867228…` 与 ROM 完全一致，且在纯 ROM lower `dhcp` 场景下**不会生成任何 `upper` overlay 副本**（`commit=0` 确实零写）；完整 `/etc/init.d/boot boot` 首启流程 rc=0，`15_odhcpd`/`99_x3_setup`/`90-x3-wed` 均正常消费删除，LAN 保持 `ra=disabled/dhcpv6=disabled/ignore=1/dhcpv4=server`。 |

---

## 5. 仍成立项的详细证据、根因与修复建议（附文件:行）

### R3-1【P1，`RES-P1-1` 未闭环】`restore_from_backup` 目录交换在 OpenWrt overlayfs 上非原子，部分失败或断电窗口后 `/etc/config` 永久丢失且自动回退无法自愈

**位置**
- `usr/sbin/x3-mode:95-123`（`restore_from_backup`）：
  - `:109` `if ! mv /etc/config "$_old" 2>/dev/null; then`
  - `:110-111` `rm -rf "$_new" "$_tmp"; return 1`
  - `:113` `if ! mv "$_new" /etc/config 2>/dev/null; then`
  - `:120-123` `mv "$_old" /etc/config`（仅当 `mv1` **返回 0** 且 `mv2` 失败时才走得到）
- 依赖它的三条路径：
  - `do_router` 失败回滚：`:243-254`
  - `do_ap`：`:274-286`（备份恢复失败后转 `write_default_ap`，再失败 `exit 1`）
  - 自动回退 `revert_to_ap_and_reboot`：`:360-374`（备份恢复失败后转 `write_default_ap`，再失败 logger + `exit 1` 保留 PENDING）

**根因（内核源码 + busybox 源码 + 真机参数双重印证）**

1. **X3 overlay 的 `redirect_dir` 模式为 `nofollow`，merge 目录上的 `rename(2)` 必返回 `EXDEV`**：
   - X3 内核配置 `target/linux/generic/config-6.18:4924`：`# CONFIG_OVERLAY_FS_REDIRECT_DIR is not set`；rootfs 与挂载参数（`m6_4_verify.txt:449`）均无 `redirect_dir=on`。
   - 内核源码：`fs/overlayfs/params.c:120-125`（`redirect_dir` 模块参数字符串非 `"on"` 时 `redirect_mode != OVL_REDIRECT_ON`）、`overlayfs.h:628-631`（`ovl_redirect_dir()` 仅在 `redirect_mode == OVL_REDIRECT_ON` 时返回 true）、`fs/overlayfs/util.c:226-241`（只要目录同时有 lower 与 upper 且非 opaque 就带 `__OVL_PATH_MERGE`）、`fs/overlayfs/dir.c:988-992`：
     ```c
     static bool ovl_can_move(struct dentry *dentry) {
         return ovl_redirect_dir(OVL_FS(dentry->d_sb)) ||
                !d_is_dir(dentry) || !ovl_type_merge_or_lower(dentry);
     }
     ```
     对 merge 目录 `ovl_can_move()` 为 false，`dir.c:1154` 直接返回 `-EXDEV`。
   - `/etc/config` 在正常 X3 上**正是 merge 目录**：lower（`/rom/etc/config`）含 `dhcp/firewall/wireless/luci/dropbear/…` 10 个 ROM 文件，upper（`/overlay/upper/etc/config`）含首启 `uci commit` 写出的 `network/system/fstab/dhcp/firewall/rpcd`。`write_default_ap` 只是往已有目录里写文件，也仍是 merge 目录。
   - 所以**每台设备第一次 `restore_from_backup`（切回 AP 或路由切换失败回滚或首次自动回退）走的都不是原子 rename**。沙箱 syscall 跟踪实测记录（真实 `/etc/config` merge 目录）：
     ```
     rename(/etc/config, /etc/.config.old.91) -> rc=-1 errno=18 (EXDEV)
     unlink(/etc/config/rpcd) -> rc=0
     ...（依次 unlink 其余 12 个文件，产生文件 whiteout）...
     rmdir(/etc/config) -> ...
     rename(/etc/.config.new.91, /etc/config) -> ...
     ```
2. **busybox 1.38 `mv` 收到 `EXDEV` 后退化为“复制目录树 + 递归删除源目录”**：
   - busybox 1.38 `coreutils/mv.c:137-172`：`errno == EXDEV` 时执行 `copy_file(source, dest, ...)` 再 `remove_file(source, ...)`；两者都成功 `mv` 才返回 0。
   - `libbb/remove_file.c:40-85`：逐个 `unlink` 子文件，**某个文件 `unlink` 失败会记录 `status = -1` 并继续删其他文件**，最后跳过 `rmdir` 返回 `-1`。
   - 这意味着：
     - **只要 `mv1` 最终返回非 0**（某次 unlink 失败、rmdir 失败、写 whiteout 的 flash 空间不足等），`x3-mode:109-112` 的错误分支执行 `rm -rf "$_new" "$_tmp"; return 1` —— **把刚准备好、已完整落盘的 `$_new` 直接删掉，也没有把 `$_old` 移回 `/etc/config`**！而此刻 `mv` 已经把 `/etc/config` 里能删的文件删得七零八落（甚至只剩 1 个文件或空目录），还留下覆盖 ROM lower 的 whiteout。
     - **即使 `mv1` 与 `mv2` 都返回 0**，两次 `mv` 之间 `/etc/config` 也完全不存在，窗口不是单个原子 `rename` 的纳秒级，而是**复制 13 个文件 + 写十余个 JFFS2 whiteout + `rmdir` + 目录 rename** 的数十至数百毫秒窗口。

**实测复现（真实内核 overlayfs，未改一字 `x3-mode`）**

- **(A) 正常路径基准（确认修复在健康路径工作，但与真机正路径一致）**：
  `b_ovl1` 在 overlay `/etc` 下连续跑两次 `x3-mode router` → `x3-mode ap`：恢复后 13 个文件 sha 与基线完全一致、无 `.config.*` 残留、输出“已从备份恢复 AP 桥接配置”。`write_default_ap` 与 `x3-mode ap` 在健康无故障/不断电时可用。这解释了 `m6_4_verify.txt` 里为什么成功路径通过。
- **(B) 断电发生在 `mv1` 完成与 `mv2` 执行之间（无软件故障注入，宿主机 SIGKILL 模拟硬断电）**：
  - 复现手法：Boot1 执行 `/usr/sbin/x3-mode router`（生成有效 AP 备份 `/root/x3-mode-backup.tar`、`PENDING=(nonce,0)`，flash 进入 router）。Boot2 先执行 `S99x3-mode boot`（PENDING `seen` 0→1），再执行 `x3-mode ap`；仅在 `mv` 包装器检测到 `$1=/etc/config`（即 `mv1`）时先调用真 busybox `mv` 完成，然后写标记文件并 `sleep 5`，宿主机一见到标记立即 `SIGKILL` 内层 PID namespace 与全部进程。
  - 断电瞬间持久层状态（实测 `b_concl_SCENARIO_A` / `results/conclusive_pc.log`）：
    - `upper_etc/.config.new.<pid>`：**13 个文件完整**（AP 备份内容）
    - `upper_etc/.config.old.<pid>`：**13 个文件完整**（断电前的 router 配置）
    - `upper_etc/config`：变为 whiteout 字符设备（`0,0`），**合并视图下 `/etc/config` 不存在**
    - `/root/x3-mode-pending` 存在（`nonce` 未变）。
  - 下次上电（新 overlay 挂载）实测结果（完整日志见 `results/clean_next_A.log`）：
    - `/etc/config` 不存在，`network/dhcp/firewall/wireless/system` **全部 MISSING**；`board-base.json` 已存在、`uci-defaults` 剩余 0 个（所以 OpenWrt 既不会跑 `config_generate`（`82_config_generate:4` 看到 `board-base.json` 非空就不设 `generate=1`），也不会重跑 `99_x3_setup`）。
    - 跑真 `/etc/rc.d/S99x3-mode boot` 执行 `bootcheck`：当 `seen` 已到 2 时 5s 后进入 `revert_to_ap_and_reboot`，写出三条日志：
      ```
      logger -t x3-mode another reboot while mode unconfirmed; reverting immediately
      logger -t x3-mode backup invalid/unavailable at revert; trying default AP config
      logger -p daemon.err -t x3-mode default AP write also failed at revert; keeping config and PENDING (no reboot)
      ```
      （第一条 backup 失败日志文案还误导性地写成“备份无效”，实际备份 tar 完好，是 `mv /etc/config "$_old"` 因源目录不存在而失败。）
    - **两条恢复路径为何必然同时失败**：
      1. `restore_from_backup` 第 109 行 `mv /etc/config "$_old"`：`/etc/config` 已被 whiteout 抹掉，源不存在 → `mv` 返回非 0 → `:110-111` **把完整的新备份 `$_new` 删掉并 `return 1`**，根本不进入 `:113` 把备份移入 `/etc/config`！
      2. 兜底 `write_default_ap`：`br_dev`（`:29-31`）靠 `uci show network` 找 `br-lan` 桥接口，`:131` 再查 `network.@device[0].name`，而 `network` 配置文件已不存在 → `_dev` 为空 → 打印 `x3-mode: 找不到 br-lan 设备段，无法写回默认 AP 配置` 并 `return 1`（`:134-135`）。
    - 结果：**PENDING 永远保留，`/etc/config` 永远缺失**（后续每次启动重复上述失败，不重装系统/不进 failsafe 手工修就无法恢复网络配置，`results/postcut_verify.log` 另测缺 `/etc/config` 时手工跑 `x3-mode ap --force` 同样 `rc=1` 救不回来）。
  - 若断电发生在 `/etc/.config.old.$$` 目录被移走之前或 mv1 部分删除中途（如复制/删除阶段直接断电，以及 `bootcheck` 300s 窗口后 `seen=1` 时的自动回退被断电打断）：下次启动若 PENDING `seen=0`（断电发生在 `S99` 之前或切换阶段），`bootcheck` 还会**先让缺 `/etc/config` 的系统裸跑满 300s 无网络配置窗口**（`postcut_verify.log` 实测 `seen=0→1` 后 300s 内 `/etc/config` 一直不存在），300s 后触发回退仍然因上述两因失败。
  - **无 PENDING 场景（更彻底失联）**：AP 下或手动执行 `x3-mode ap --force` 时 PENDING 本来就不存在。在 mv1→mv2 间隙硬断电后下次开机（`results/clean_next_C.log`）：PENDING=NO，`bootcheck` 第 377 行直接退出，`/etc/config` 永久不存在（`network/dhcp/firewall/wireless` 全无），不重启也不恢复。
- **(C) 非断电的 `mv1` 失败（已用 xattr 可用 `userxattr` 模式下的 LD_PRELOAD `unlink`/`rmdir` 故障验证）**：
  - 注入对 `/etc/config/luci`（或相对路径后缀匹配 `etc/config/luci`）的 `unlink` 返回 `ENOSPC`：busybox `mv` 删掉其余文件后返回 1，`x3-mode:110-111` 删掉 `$_new` 返回 1；`/etc/config` 只剩残缺的少数文件（甚至空目录），下层 ROM 文件被 whiteout 遮住；随后 `write_default_ap` 因 `network` 已丢失且 `dhcp` 配置段不完整失败。留下与 (B) 完全相同的不可恢复状态。
  - 在非 `userxattr` 挂载（userns `noxattr` 分支）下甚至**不加任何故障注入**，busybox `mv1` 的 `rmdir` 返回 `EIO`，同样走到 `rm -rf "$_new"; return 1` 留下空 `/etc/config`。如第 2.2 节说明，这一 EIO 本身属于 userns `noxattr` 特性，但即便不考虑它，(B) 和 (C) 的 `userxattr` 断电/故障证据已独立充分证明 P1。

**修复建议（已在 overlayfs 上验证核心机制可行）**

**绝对不要 rename/`rmdir` `/etc/config` 这个目录本身**（它是 overlay 挂载点下的 merge 目录，rename 必 EXDEV 退化为整目录清空）。改用“**在 `/etc/config` 内部做逐文件同目录原子 rename**”：

- 原理：内核 `dir.c:991` `ovl_can_move()` 对 **非目录（普通文件）恒为 true**（`!d_is_dir(dentry)`），普通文件在同目录下 `rename` 不受 `redirect_dir=nofollow` 限制，**是真原子单次 syscall**，且每装一个文件该文件名立即可用，绝不会出现 `/etc/config` 目录或 `network` 文件整体缺失的白化窗口！
- 已实测验证：在非 `userxattr` 的普通 overlay merge `/etc/config` 下逐文件 `cp` 到 `/etc/config/.x3new.$$.<f>` 再 `mv` 到 `/etc/config/<f>`（并清除不在备份中的多余文件），结果与备份集合 **exact match = True**，`/etc/config` 目录 inode 与可见性始终完好。
- 建议的 `restore_from_backup` 骨架（替换 `:95-123`，保持函数名与返回值约定不变）：
  1. 锁与解包校验沿用现有逻辑（`mkdir /tmp/x3restore.lock.$$` 或 `mkdir` 互斥锁防止并发 `bootcheck` timer 与手工 `ap` 同时恢复；解 tar 到 `/tmp/x3restore.XXXX`，校验 `network dhcp firewall wireless` 非空，失败清理并 `return 1`）。
  2. `mkdir -p /etc/config`（即使之前处于缺目录状态也能重建入口），先把所有备份文件 `cp -p` 到 `/etc/config/.x3new.$$.$_f`；任何一步 `cp` 失败立即 `rm -f /etc/config/.x3new.$$.*`、清理 `$_tmp` 并 `return 1`（此时 `/etc/config` 完全未被动过！）。
  3. 全部暂存成功后，先把 `network dhcp firewall wireless` 用 `mv -f /etc/config/.x3new.$$.$_f /etc/config/$_f` 逐个原子替换，再把备份内其余文件同样 `mv -f` 替换；然后把 `/etc/config/` 下**不在备份中**的多余普通文件逐个 `rm -f`（只删单个文件 whiteout，不动目录）。
  4. 清理剩余 `.x3new.$$.*` 与 `$_tmp`，执行 `uci -q revert network/dhcp/firewall`（顺带清掉旧 staged delta，解决 R3-5），`sync`，返回 0。
  5. 即使第 3 步中途个别 `mv` 失败（极罕见），`/etc/config` 目录和大部分配置文件仍存在，`$_tmp` 在确认全部成功前**不要删除**（或失败后立即重试/从 `$BACKUP` 再补一次）；因为每个文件都是原子 rename，掉电后文件内容也只会是完整的旧版或新版，`bootcheck`/下一次 `restore_from_backup` 重跑就能收敛到完整备份，**天然支持断电重入恢复**（注意同时清理历史遗留的 `/etc/.config.old.*` / `/etc/.config.new.*` 目录以免堆积占 flash）。
- 同步加固 `write_default_ap`（`x3-mode:128-161`）：把 `_dev` 找不到时不要直接 `return 1` 放弃（`:135`），在 `/etc/config/network` 缺失的极端情况下至少能 `uci -q set network.br_lan=device` / 用已知 `br-lan` 保底写一个最小可用 AP `network`（含 `lan` static `192.168.1.13`），作为最后一道防线。

---

### R3-2【P2，`NEW-7` 未闭环】`bootcheck`/`confirm` timer 管理缺陷：`confirm` 无法取消立即回退；同一次开机重复 `bootcheck` 导致无重启误回退

**位置**
- `usr/sbin/x3-mode:209-217` `kill_pending_timer`
- `usr/sbin/x3-mode:376-425` `bootcheck`：
  - `:378-384` 无条件把 `_seen` 加 1 并写回 `$PENDING.tmp`（共享固定 tmp 文件名，无锁，无 `\|\| true`）
  - `:385-386` 注释写 `# Deduplicate timers of the same boot via pidfile ...`，**下面代码没有任何检查已有 pidfile/已有 timer 的逻辑**
  - `:390` `echo $$ > "$TIMER_PIDFILE" 2>/dev/null`
  - `:392-397` `if [ "$_seen" -ge 2 ]; then logger ...; sleep 5; revert_to_ap_and_reboot`（sleep 后无 `[ -e "$PENDING" ]` 与 nonce 校验）
- `usr/sbin/x3-mode:432-436` `confirm`（调用 `kill_pending_timer` 后 `rm -f "$PENDING"`，打印“已确认（取消自动回退）”）
- 全局 `set -e` 位于 `:17`。

**三个相互叠加的确定性缺陷（均有实测）**

#### ① `echo $$` 写进 pidfile 的是父 shell PID（且父 shell 随即退出），`kill_pending_timer` 永远杀不到 timer
- busybox 1.38 ash 源码 `shell/ash.c:7765`（`case '$'`：`num = rootpid;`）与 `ash.c:15076`（`rootpid = getpid()` 仅在主 shell 初始化赋值一次，子 shell 不更新）。因此在 `( ... ) &` 子 shell 内 `$$` 展开为**启动 `x3-mode` 的外层 shell PID**，不是 timer 子 shell 的真实 PID。
- 实测（`results/timer_final_proof.log` PART 1）：
  - `/etc/rc.d/S99x3-mode boot` 返回后，`/var/run/x3-mode-timer.pid` 内容是 `34`，而 `/proc/34` **已不存在**；真正的 timer 子 shell 是 PID `43`（`cmdline=/bin/sh /usr/sbin/x3-mode bootcheck`，PPID=1），它的子进程是 `sleep 5`（PID 49）。
  - `kill_pending_timer`（`:212` `[ -d "/proc/$_tp" ]`）对这个死 PID 判断为不存在，**从不执行 `kill`**。
- 对比验证：`x3-wifi24:29` 用的是**在子 shell 外部**写 `echo $! > /var/run/x3-wifi24.pid`，实测 pidfile 指向真实存活子 shell PID，`stop` 能正确杀掉子 shell（R3 测试证实）。把 `echo $$` 换成子 shell 外的 `$!` 即可解决“杀不到”的根因。

#### ② `seen>=2` 分支 `sleep 5` 后不检查 PENDING/nonce，用户在 5 秒缓冲内 `confirm` 成功仍会被回退并重启
- 代码 `x3-mode:392-397`：timer 子 shell `sleep 5` 后直接调 `revert_to_ap_and_reboot`，**既不查 `[ -e "$PENDING" ]` 也不核对 `nonce`**（对比 `seen=1` 的循环分支 `:402-414` 每轮都查 PENDING 与 nonce，所以 `seen=1` 时 `confirm` 删了 PENDING 仍能在 5s 内让 timer 自行退出——实测 `timer_final_proof.log` PART 2 证实 `seen=1` 时 `confirm` 后未发生额外重启）。
- 跨真实重启命名空间、走真 `/etc/rc.d/S99x3-mode boot` 复现（`results/timer_final_proof.log` PART 1）：
  1. 前置 `PENDING` 为 `(nonce, 1)`（模拟第一次切 router 后尚未 `confirm` 就再次发生重启，或窗口内掉电后第二次上电）。
  2. `/etc/rc.d/S99x3-mode boot` → `seen` 变为 2，后台 timer 进入 `sleep 5`。
  3. `t=1s` 用户执行 `x3-mode confirm` → 输出 **`已确认（取消自动回退）`**，rc=0，`PENDING` 已删除。
  4. `t=6s`（原本 5s sleep 结束点）：`lan.ipaddr` 从 `192.168.2.1` 变成 **`192.168.1.13`（已从备份恢复成 AP 配置）**，且 `reboot` 被调用（`reboot.log` 记录 `reboot ... pid=78`）。
- 触发时机在现实开机中完全可发生：`dropbear`（S19）与 `network`（S20）远早于 `S99x3-mode` 启动，`S99x3-mode` 启动后台 timer 后 procd 很快进入运行态；管理员或自动化脚本 SSH 一连上就敲 `confirm`（或串口一直挂着 `confirm`）极易落在这 5 秒内。用户得到明确“已确认”承诺后配置仍被覆盖回滚。
- 同类缺陷（nonce 不校验）：`results/pending_clean.log` 第 D 项实测，在 `seen>=2` timer 的 `sleep 5` 期间把 PENDING 替换成**不同 nonce**（代表新一轮切换窗口），旧 timer 醒来后依然把新 PENDING 删掉并执行回退重启（旧循环分支 `:409` 有 nonce 比对，`seen>=2` 分支没有）。

#### ③ `seen` 在同一启动内重复调用 `bootcheck` 会多计，导致“没重启也回退”（回答 lead 问题②）
- `:382` 每次调用都把 `_seen` 加 1，既不检查本次开机是否已经跑过 `bootcheck`，也不检查已有 timer 是否存活（注释撒谎），且用固定名 `$PENDING.tmp`（并发写同一 tmp 文件本身也有内容交错风险）。
- 实测（`timer_retest.sh` TEST B / `timer_tests.log` TEST B）：同一次开机（无任何重启）连续执行两次 `/usr/sbin/x3-mode bootcheck`（间隔 0.2s）：
  - 第一次后 `seen=1`，第二次后 `seen=2`；
  - 约 6s 后未发生任何重启，`lan.ipaddr` 已被改回 `192.168.1.13`（AP 配置被恢复），并调用 `reboot`！
- 触发方式很日常：排障人员或脚本手工执行一次 `x3-mode bootcheck`（或 `/etc/init.d/x3-mode boot`），或在启动后再次触发 `boot()`，就会把一次启动计成两次启动，触发“窗口内二次重启立即回退”。此外两个并发 timer 退出时都会执行 `rm -f "$TIMER_PIDFILE"`（`:405`/`:423`），互相删对方 pidfile（且 `:411` nonce 不符提前 `exit 0` 时反而不删 pidfile，残留旧 pidfile）。

#### ④ 附带确定性健壮性问题：`:384` 写回 PENDING 未加 `|| true`，在 `set -e` 下写盘失败会让 `bootcheck` 直接退出、不启动任何 timer
- `x3-mode:384` 是顶层列表命令 `printf ... > "$PENDING.tmp" 2>/dev/null && mv -f "$PENDING.tmp" "$PENDING" 2>/dev/null`，没有 `|| true`。
- `bootcheck` 由 `case "$1" in ... bootcheck) bootcheck ;;` 在 `:439` 顶层调用，`:17` 的全局 `set -e` 生效。
- 实测（`edge2.sh`，注入对 `$PENDING.tmp` 的 `mv` 失败）：`bootcheck` **立即 `rc=1` 中止**，PENDING 仍为旧 `seen=0`，`timer subshell spawned? NONE-SPAWNED`——本次开机完全没有 300s 自动回退保护（安全网静默失效，而 PENDING 文件残留会让运维误以为保护生效）。

**修复建议（可直接落地，简单可靠）**

1. **正确记录 timer PID**：把 pidfile 写入移到子 shell **外部**，用 `$!`：
   ```sh
   ( ... timer body ... ) >/dev/null 2>&1 &
   echo $! > "$TIMER_PIDFILE" 2>/dev/null || true
   ```
   （并在 `kill_pending_timer` 杀死后等一小下或 `kill -0` 确认，保留现有 `cmdline` 含 `x3-mode` 校验即可。）
2. **`seen>=2` 分支在 `sleep 5` 之后补上与循环分支一致的守卫**：
   ```sh
   [ -e "$PENDING" ] || exit 0
   _cur=$(sed -n '1p' "$PENDING" 2>/dev/null | tr -d ' \t\r\n')
   [ -n "$_nonce" ] && [ "$_cur" != "$_nonce" ] && exit 0
   ```
   或更干净：两处共用同一段“检查 PENDING 存在且 nonce 未变才 revert”的函数，任何 timer 触发回退前都过同一守卫。同时清理 pidfile 时只删“内容等于自己 PID”的 pidfile（或改为按 PENDING/nonce 存在性驱动 timer 自退，`confirm` 以删 PENDING + 核对杀 `$!` 双保险）。
3. **`seen` 按真实内核启动去重（解决重复调用/并发多计）**：
   - 在 PENDING 增加第 3 行记录“上次计数的 `boot_id`”（读取 `/proc/sys/kernel/random/boot_id`，每次内核启动唯一、与 RTC 无关）：`bootcheck` 中若第 3 行已等于当前 `boot_id`，说明**本次内核启动已经计过数**，直接不增加 `seen` 也不重复起 timer，立即 `exit 0`。
   - 注意：在宿主机 namespace 沙箱里模拟“重启”时，`boot_id` 是宿主机内核的不会变（这不代表真机不变，真机每次重启内核必换 `boot_id`）；lead 本地沙箱若用 namespace 模拟多次启动，可在 `/tmp` 挂一个模拟 `boot_id` 文件替代 `/proc/sys/kernel/random/boot_id` 路径测试。
   - 另加 `mkdir` 原子锁（例如 `/tmp/x3-bootcheck.lock`，存在则直接退出或等 1s 再试，属临时运行态锁，重启自动消失）包住读取/递增/原子写回 PENDING 的临界区；所有写 PENDING 的临时文件改用唯一名（如 `"$PENDING.tmp.$$"`，`make_pending` 的 `:223` 也建议一并改），避免 `make_pending` 与 `bootcheck`/并发实例共用 `$PENDING.tmp`。
4. **第 384 行写回加上 `|| true`（并保证 `set -e` 不会吞掉 timer 启动）**：
   - 写回 `seen` 失败时记录 `logger` 告警但**仍要继续启动 timer**，用内存中的 `_seen` 跑本次保护逻辑；或者将 PENDING 写到 `/tmp` 冗余一份防止 `/root` overlay 满导致保护失效。

---

### R3-3【P4，`NEW-6` 主路径已闭环后的残留边界】`prefer4` 回滚基于 `RA_SAVE` 而非本次进入前状态；`write_mode` 失败不回滚已生效的 nft/RA

**位置**
- `usr/sbin/x3-ipv6:87-108`（`router_prefer4_enter`：`:88-96` 只在 `RA_SAVE` 不存在时写 `RA_SAVE`；`:102-108` commit 失败时 `revert` 但**不删除本次新建的 `RA_SAVE`**）
- `usr/sbin/x3-ipv6:165-186`（`prefer4` 主流程：`:167-174` 只要 `router_prefer4_enter` 返回 0 就 `entered=1`；`:177` apply 失败时调 `router_prefer4_leave || true`；`:182-186` `write_mode` 失败直接 `exit 1`）

**已验证正常工作的部分**
- 原先没有 `RA_SAVE`（router 原配置 `ra=server/dhcpv6=server`）时，注入 `nft` batch 失败：脚本调用 `leave` 恢复原 `ra/dhcpv6`、删除本次创建的 `RA_SAVE`，`MODE_FILE` 保持 `on`，返回 1，nft 表未残留。lead 重点问的“若 apply 失败且原本没有 RA_SAVE”这一场景**回答：处理正确**（见第 6 节④）。

**仍成立的 P4 残留（实测复现）**
1. **陈旧 `RA_SAVE` 干扰回滚**：若在调用 `prefer4` 之前 `/etc/x3-ipv6.ra.save` 已存在（例如先前一次 `write_mode` 失败留下、或 `prefer4` 写 mode 失败后用户手工改了 `dhcp.lan.ra`），`enter` 不会覆盖它；当 `apply prefer4` 失败时 `:177` 调 `router_prefer4_leave` 会恢复**旧 `RA_SAVE` 里的值**并删除 `RA_SAVE`，而不是本次 `prefer4` 开始前的 UCI 值。
   - 实测（`results/ipv6_suite_clean.log` IPV6-5 Case B）：预先放置 `RA_SAVE` 为 `ra=relay/v6=server`，当前 UCI `ra=server/dhcpv6=server`，`MODE_FILE=on`；注入 nft 失败后 `prefer4` `rc=1`，结果 `mode=on` 但 `ra` 变成 **`relay`**（stderr 仍宣称“已回滚本次 RA 改动”）。
2. **`write_mode` 失败不回滚已生效的运行态**：`:182-186` 在 `apply prefer4` 成功（nft 表已建）和 `router_prefer4_enter` 成功（router 本机 RA 已关）之后，若写 `/etc/x3-ipv6.mode` 失败，直接 `exit 1` 不撤销运行态改动。
   - 实测（`results/ipv6_suite_clean.log` IPV6-6，注入 `.mode.tmp` 的 `mv` 失败）：`rc=1`，`MODE_FILE` 仍是 `on`，但 nft 表 `PRESENT`、本机 `ra=disabled`（期间 `status` 会显示 `mode=on rules=4`）。
   - 缓解因素：下次重启 S34 会按 `MODE_FILE=on` 执行 `x3-ipv6 on` 把 `RA_SAVE` 恢复、删除 nft 表（实测 `after S34 start` 后完全回到一致 `mode=on`）。故降为 P4（仅存储写失败时出现，且重启即自愈）。
3. **`router_prefer4_enter` 自身半失败残留 `RA_SAVE`**：`:89-95` 刚写好 `RA_SAVE`，若随后 `:102` `uci commit` 失败，`:106-108` 只 revert UCI 并 `return 1`，留下刚创建的 `RA_SAVE`（此时 `MODE_FILE` 并未改成 `prefer4`）。下次 router `on` 或 S34 `on` 时 `router_prefer4_leave` 会按它恢复一次（若保存值正确一般无害，但属于状态残留）。

**修复建议**
- 进入 `prefer4`（`:168`）前先记录本次进入前的真实 UCI 值与 `RA_SAVE` 是否本已存在：
  ```sh
  _pre_ra=$(uci -q get dhcp.lan.ra 2>/dev/null)
  _pre_v6=$(uci -q get dhcp.lan.dhcpv6 2>/dev/null)
  _had_save=0; [ -f "$RA_SAVE" ] && _had_save=1
  ```
- 定义局部回滚辅助：仅在本次确实修改了 RA 时，把 `ra/dhcpv6` 恢复为 `_pre_ra`/`_pre_v6`（校验属于 `server|relay|disabled`）并 commit；`rm -f "$RA_SAVE"` 仅在 `_had_save=0` 时执行（原本就有 `RA_SAVE` 时保留原文件内容不动）。
- `apply prefer4` 失败或 `write_mode prefer4` 失败都调用上述回滚（`write_mode` 失败时若之前模式是 `on`，额外调 `apply on` 清掉刚装的 prefer4 nft 表），并在 stderr/logger 中如实区分“回滚成功”与“回滚失败”。
- `router_prefer4_enter` 在 `:102` commit 失败分支里，若 `RA_SAVE` 是本次调用新建的（`_had_save=0`），顺手删除它（或把写 `RA_SAVE` 挪到 UCI commit 成功之后，但要保证 commit 成功后即使写 `RA_SAVE` 失败也有回退逻辑，推荐前者：commit 成功后再原子写 `RA_SAVE` 失败时先回滚 UCI 再报错）。

---

### R3-4【P4，`RES-P4-2` 未闭环】`usage` 行范围仍是 `2,15`，漏印第 16 行 `bootcheck`

**位置与证据**
- `usr/sbin/x3-mode:16`：`#   x3-mode bootcheck               (内部) 开机检查 pending，超时自动回退`
- `usr/sbin/x3-mode:440`：`sed -n '2,15p' "$0"`（Lead 原说明为“usage 改到 `2,15p` 含 `bootcheck` 行”，但因为 `:10` 新增了折行 `（确认窗口内若再次发生重启/断电则立即回退）`，`bootcheck` 已从原第 15 行顺延到第 **16** 行）。
- 实测在沙箱直接运行 `/usr/sbin/x3-mode --help`：最后一行输出为
  `  x3-mode wwan-off                删除 STA/wwan（会重启 wpad 清理残留 STA 接口）`（第 15 行），第 16 行 `bootcheck` **未输出**（grep 验证 `bootcheck` 计数为 0）。

**修复建议（一次性防漂移）**
- 直接改为 `sed -n '2,16p' "$0"`，或者更稳妥地用终止模式匹配而不是硬编码行号，例如：
  ```sh
  sed -n '2,/^set -e$/p' "$0" | sed '/^set -e$/d; s/^# \{0,1\}//'
  ```
  （或 awk `NR>1 && /^#/{sub(/^# ?/,""); print; next} NR>1{exit}' "$0"`），以后再增删说明文字都不会错位。

---

### R3-5【P4，本轮新增】失败分支残留 `/tmp/.uci` staged delta，影响后续 UCI 读取并可能被后续 commit 误写

**位置**
- `do_router` 失败且 `restore_from_backup` 失败分支：`usr/sbin/x3-mode:248-253`（`exit 1` 前未 `uci -q revert`）
- `write_default_ap` 各 `return 1` 分支：`usr/sbin/x3-mode:135,141,144-158`（`return 1` 前未 `uci -q revert`）；调用处 `do_ap:283-285` 双失败退出时也未 revert。

**实测证据**
- 在 `apply_router_uci` 中途失败且 `restore_from_backup` 的 `cp` 也失败时（`edge2.sh`/`dp2.sh`）：`do_router` 返回 `rc=1`，未重启，flash `/etc/config/network` 仍是 `192.168.1.13`，但 `/tmp/.uci/network` 存在，合并 UCI 视图里 `uci get network.lan.ipaddr` 返回的是已暂存的 **`192.168.2.1`**（`network` 的 `ports`/`wan` 等部分 delta 同样残留在 RAM）。
- `write_default_ap` 注入 commit 失败（`edge_tests.sh` EDGE 3）：返回 `1` 后 `/tmp/.uci` 下残留 `network`、`dhcp` 两个 delta 文件，`uci changes network` 能看到未提交的一批 `ports`/`ipaddr` 变更。
- 风险说明：这些 delta 在 `/tmp`（RAM）中，重启会消失；但当前不重启分支里，后续若用户执行 LuCI 保存网络/其他脚本对同一包做 `uci commit`（或执行不带包名的 `uci commit`），就会把这次已明确中止的路由/默认 AP 半套改动一并写进 flash。

**修复建议**
- 在 `do_router` 的“恢复也失败”退出分支前（`:251-252`）以及 `write_default_ap` 每个失败返回路径（可在 `write_default_ap` 内部包一层清理或使用子函数统一出口），加上：
  ```sh
  uci -q revert network 2>/dev/null || true
  uci -q revert dhcp 2>/dev/null || true
  uci -q revert firewall 2>/dev/null || true
  ```
  保证“失败保留现配置”时，UCI 合并视图与 flash 现配置也一致。

---

## 6. Lead 五个重点问题专项回答

### ① 新实现的原子交换在 OpenWrt overlayfs 上行为如何？失败/回滚路径是否需要真机注入验证？

- **正常成功路径**：在 overlay `/etc` 下可用，连续多次 `router`↔`ap` 往返均能精确恢复备份（13 文件 sha 一致）且不残留 `.config.*`。真机 `m6_4_verify.txt` 的 `x3-mode ap` 成功也与此一致。
- **机制真相**：`mv /etc/config /etc/.config.old.$$` 在 merge `/etc/config` 上**不是原子 rename**：内核因 `redirect_dir=nofollow`（`CONFIG_OVERLAY_FS_REDIRECT_DIR` 未开）返回 `EXDEV`，busybox `mv` 改为 **复制目录到 `_old` → 逐个 unlink `/etc/config` 文件（产生 whiteout）→ `rmdir /etc/config`**，然后再执行 `mv2`。第一次恢复后 `/etc/config` 会变成带 opaque 的纯 upper 目录（后续 `rename` 才可能原子），但只要中途失败回退走了 `write_default_ap` 或首次使用，它仍是 merge 目录；而且 `mv1` 删除源目录白化到 `mv2` 移入之间的非原子窗口不可消除。`mv2` 本身（把 `/etc` 下纯 upper 的 `_new` 目录 rename 到 `/etc/config`）在 `_new` 无 lower 对应项时可以是原子 rename，问题集中在 `mv1` 的 EXDEV 退化删除与两者之间 `/etc/config` 的空窗。
- **失败与断电后果**：见 R3-1，已在真实 overlayfs 上 100% 复现“`/etc/config` 缺失/残缺 + PENDING 自动回退每次开机也恢复失败”的永久失联。`bootcheck` 的日志 `backup invalid/unavailable` 具误导性（备份 tar 完全有效，失败的是目录 `mv`）。
- **是否需要真机破坏性注入（只读/填充 flash/物理断电）**：
  - **定位与确认缺陷：完全不需要在真机做破坏性注入。** 我们已经用与真机同一份 `/bin/busybox` 二进制、同一份未改动的 `x3-mode`、同版本内核 overlayfs 机制和真实持久 upper 目录复现，并找到了纯源码根因（不依赖 userns 特有 `noxattr`）。
  - **修复后验证（R4 建议）**：修复成“逐文件原子 rename 且不删除 `/etc/config` 目录”后，正常路径、部分写失败回滚、残留清理都可以在本地 overlay 沙箱完整回归（修复后的原型在正常路径已验证 13/13 文件 sha 完全一致且无临时文件残留）。
  - 若 lead 仍希望补一次**真实 JFFS2 断电正路径确认**，安全方法（按推荐顺序）：
    1. **串口 console + 可恢复断电手段**：给 X3 接 TTL 串口（记录全程日志并可用于进 failsafe 恢复）并接可控智能插座/USB 继电器或现场人工拔插电源；用串口脚本在标记时间（例如修复后方案仍保留了极短窗口，或直接用 `dd` 写大文件压力期间断电压测上层 overlay 可靠性）断电，随后从串口确认自动恢复成功。不要用纯 SSH 发 `reboot -f` 来冒充断电（`reboot -f` 会走内核 reboot notifier/sync 部分路径，且脚本回滚时已自行 `sync`）。
    2. 断电时机建议选在 `x3-mode ap`（或修复后版本恢复）执行的一秒内连续拉电测试 2~3 次，重点看 `/etc/config/network` 与 `/etc/config/wireless` 始终存在、机器能自动恢复网络。测试前确保手边有串口/failsafe 救砖预案，且不要在唯一生产路由节点上测。

### ② PENDING `seen` 计数在 `bootcheck` 并发/重复调用下是否会多计（是否需要 `mkdir` 锁）？

- **会多计，实测已导致无重启误回退**（见 R3-2 第③点）：当前实现按“`bootcheck` 被调用次数”计数，而不是按“内核启动次数”计数。同一次开机调用两次 `bootcheck`（间隔 0.2s，无重启）即 `seen` 0→1→2，第二个 timer 在 5s 后直接回退到 AP 并 `reboot`；并发调用时读-改-写非原子（共享同一个 `$PENDING.tmp` 文件名），还会互相覆盖 pidfile。
- 默认 procd 启动链里 `S99x3-mode` 的 `boot()` 每次开机只跑一次（`start()` 为 `:`，不会触发 `bootcheck`），所以**正常单次冷启动不会多计**；风险来自手工/脚本重复执行 `x3-mode bootcheck`、重复调用 init `boot` 动作或并发调用。
- **是否需 `mkdir` 锁**：需要防并发，但**仅有 `mkdir` 锁还不够**——`mkdir` 锁只能防止两个 `bootcheck` 同时读改写同一时刻的数值，两次**先后串行**执行 `bootcheck` 仍会依次把 `seen` 加到 2。必须配合 **per-boot 身份去重**（推荐 PENDING 第 3 行存 `/proc/sys/kernel/random/boot_id`，本次 `boot_id` 已记录过就不再递增、不重复起 timer）+ 原子 `mkdir` 锁 + 唯一 tmp 文件名。并同步修掉 R3-2 的 `$$` pidfile 与 `seen>=2` 不查 PENDING 的问题，否则即使计数修好，`confirm` 在 `seen>=2` 分支照样取消失败。

### ③ `zone_wan` 同时存在匿名+命名同名 `wan`、或命名 section 含特殊字符时的行为？

- **命名 section 特殊字符问题基本不存在于合法 UCI**：
  - 实测目标 UCI：`-dash`、`dot.name` 均被拒绝（`uci.real: Invalid argument`）；`123wan`、`123bad`、`abc_def`、`ABC123` 等字母数字下划线组合合法。
  - `zone_wan` 的正则 `s/^firewall\.\([^.=]*\)\.name='wan'$/\1/p`（`x3-mode:26`）排除 `.` 和 `=`，恰好覆盖全部合法 UCI section 名（合法 section 名不含 `.`/`=`/空格/引号），并且命名 section 名在 UCI 里不能含单引号或 `.` 所以不会截断 sed 表达式；返回字符串直接拼到 `firewall.$z` 传给 `uci`（`uci` 接收单个参数，无 `eval`），无命令注入/通配符风险。
  - 实测命名 `'123wan'` 时 `zone_wan` 返回 `123wan`，`uci set firewall.123wan.input=REJECT` 成功（rc=0）。
- **匿名与命名混合/多个 `option name 'wan'` zone 同时存在**：
  - `zone_wan` 用 `head -1` 只取 UCI 配置文件中**顺序最靠前**的那个匹配 section。实测同时存在匿名 `config zone`（`name='wan'`, `input='ACCEPT'`）和命名 `config zone 'wan2'`（`name='wan'`）时：匿名在前则 `zone_wan` 返回 `@zone[0]` 并把 `@zone[0].input` 改为 `REJECT`；若匿名区 `input` 本来就是 `ACCEPT`，`apply_router_uci` 中 `uci -q get "firewall.$_z.input" = 'ACCEPT'` 时会按逻辑改为 `REJECT`（或 `--wan-admin` 时不改）——只处理第一个。
  - 边界后果：如果存在**第二个** `option name 'wan'` 的 zone 且它的 `input` 是 `ACCEPT`，`zone_wan` 不会去改它，理论上仍可能留下一个 `ACCEPT` 的 wan 同名 zone。不过 fw4 的 zone 按 `option name` 作为唯一标识（`usr/share/ucode/fw4.uc:2170` `name: ["identifier", null, REQUIRED]`，状态按 `zone.name` 索引），同名 zone 本身就是非标准的错误配置，OpenWrt 默认配置或 LuCI/常规脚本不会产生两个同名 `wan` zone。
  - 结论：正常配置（匿名 `@zone[1]` 或命名 `'wan'` 二者居其一）**已完全修好**；多同名 zone 场景属畸形配置边界（P4 提示，可不改，若求更稳可把 `zone_wan` 返回的多个匹配行循环全部设为期望 `input` 并去重判断）。

### ④ `prefer4` 顺序（`enter` → `apply` → `write_mode`）与失败回滚是否正确（含原本没有 `RA_SAVE` 的情况）？

- **顺序本身**：先 `router_prefer4_enter`（关本机 RA）再 `apply prefer4`（下 nft）再 `write_mode prefer4` 是合理的，避免了先下 nft 后关 RA 之间本机 RA 与转发拦截不一致的窗口，也优于先写 mode 后执行（避免 mode 已持久化为 prefer4 但 nft 还没生效）。
- **“apply 失败且原本没有 `RA_SAVE`”场景（lead 点名问的）**：**回滚正确，实测通过**。
  - 流程：`router_prefer4_enter` 本次新建 `RA_SAVE`（记录原 `ra`/`dhcpv6`，例如 `server/server`）并关本机 RA（`entered=1`）→ `apply prefer4` 失败 → `:177` 调用 `router_prefer4_leave`：`uci commit` 恢复原 `ra/dhcpv6` 成功后才删除 `RA_SAVE`，`mode` 文件未动仍为 `on`。
  - 实测结果：`rc=1`，`mode=on`，`ra=server`，`dhcpv6=server`，`RA_SAVE` 已删除，nft 表不存在，输出提示“mode 仍为 on”（`results/ipv6_suite_clean.log` IPV6-5 Case A）。
- **两个次要的回滚准确性边角（已按复合异常概率降为 P4，列于 R3-3）**：
  1. 若**原本就已存在 `RA_SAVE`**（非本次创建），`apply` 失败回滚会调用 `leave` 恢复旧 `RA_SAVE` 里的值并把它删掉，而非恢复到本次进入前的 UCI 值。
  2. 若 `apply prefer4` 成功、但最后的 `write_mode prefer4` 写盘失败，当前代码不回滚 nft 表与本机 RA（到下次开机 S34 才按持久 `mode=on` 自愈）。
  另外建议把 stderr 里“已回滚本次 RA 改动”的措辞与 `leave` 实际返回值挂钩（目前 `router_prefer4_leave || true` 吞掉失败后仍打印“已回滚”）。

### ⑤ 是否还有漏掉的 P4（usage 行数、注释、`x3-mode status` 文案等）？

逐项核查结论：
- **usage 行数**：**确有漏改（R3-4）**。`sed -n '2,15p'` 没跟上第 16 行的 `bootcheck`，实测 `--help` 输出不含 `bootcheck`（这是 R2 `RES-P4-2` 唯一没真正闭环的项）。
- **`x3-mode status` / `mode` 文案**：`:51-59` `status()` 首行输出 `模式:        $(cur_mode)  (pending=yes/no)`（附带 `br-lan` IP/gw、`wan`、`wwan`、STA/wpa_supplicant 状态摘要），另有 `mode)` 输出 `cur_mode`。真机 `:541` 实测 `X3MODE=模式: ap (pending=no)`。文案与实际状态一致、无误导（仅非阻断微建议：`pending=yes` 时可顺带提示“窗口内再次重启将立即回退”，非必须）。
- **其他已核实的注释/细节（均不影响功能，不计入未闭环，列出来供你决定是否顺手清理）**：
  - `x3-mode:385` 注释 `# Deduplicate timers of the same boot via pidfile` 与实现不符（代码未按 pidfile 去重）——此点与 R3-2 计数缺陷合并处理，改代码时同步改注释。
  - `etc/uci-defaults/15_odhcpd:47-49` 第 47 行已含 `commit=0`，第 49 行又重复赋值一次 `commit=0`（无害冗余，可留可删）。
  - `etc/hotplug.d/net/30-x3-flowtable:3` 注释写的是 `Only primary AP interfaces (phy*-ap[0-9]*)`（若口头理解为“尾部要求数字结尾”，实际 `:8` 写法是 `phy*-ap[0-9]*)`，`[0-9]` 后带 `*`，因此理论上 `phy0-ap0x` 也会匹配；实测 `phy0-ap0x` 匹配而 `phy0-apfoo` 不匹配）。实际内核/mac80211 生成的 AP 接口名固定为 `phy<phy>-ap<idx>`（STA 为 `.sta*` 已被 `:7` 排除），无实际误触发，仅注释/glob 精确度小注记，可不处理。
  - `x3-ipv6` `write_mode`（`:37-39`）：每次 S34 `start` 调用 `x3-ipv6 on`/`prefer4` 时即使 `MODE_FILE` 内容已经相同也会重写一次 `.tmp` + `mv`（每次开机多一次极小 overlay 写，flash 损耗可忽略，非问题；若在意可加 `[ "$(read_mode)" = "$1" ] || write_mode "$1"`）。
  - `etc/init.d/x3-offloadd:3-4` 头注释关于读取字节数的描述为纯注释问题（daemon 逻辑线范畴，不影响脚本执行）。

---

## 7. 关键实验证据索引（便于复核，均在 `/tmp/audit3_scripts_work/r3/` 下）

| 证据内容 | 文件路径 |
|---|---|
| 真机验证日志（只读核对，547/547 PASS 等） | `<workspace>/x3-owrt/reports/raw/m6_4_verify.txt` |
| 正常路径与故障注入 `do_router` 独立沙箱矩阵 | `results/fresh_matrix.log`、`results/router_matrix_clean2.log` |
| P1 `restore_from_backup` 掉电场景 A/B/C 与下轮启动恢复尝试 | `results/conclusive_pc.log`、`results/clean_next_A.log`、`results/clean_next_C.log`、`results/postcut_verify.log` |
| P2 timer pidfile 死 PID / `confirm` 后仍回退重启 / 同 boot 重复 `bootcheck` 误回退 / nonce 替换 | `results/timer_final_proof.log`、`results/pending_clean.log`、以及 `b_timer_tests`/`b_timer_fix` 运行日志（`timer_tests.log`） |
| `bootcheck` 写回失败在 `set -e` 下不启动 timer | `results/edge2_sete.log`（实测 `bootcheck rc=1 ... NONE-SPAWNED`） |
| `seen=0→1` 完整 300 轮窗口与到期自动回退验证 | `results/seen_window.log` |
| `x3-ipv6` NEW-4/5/6、S34、`RA_SAVE`、apply/write_mode 失败矩阵 | `results/ipv6_suite_clean.log` |
| `15_odhcpd`/`90-x3-wed`/首启 `boot boot` 零写验证 | 沙箱 `b_15only`、`b_15pure`、`b_firstboot_py` 实测（见本报告正文引用值） |
| hotplug 隔离沙箱测试（debounce=1、STA=0、陈旧锁自愈） | 本轮隔离运行输出（`b_hp_iso_debounce_two_aps`、`b_hp_iso_sta_excluded`） |
| 推荐的逐文件原子恢复核心机制验证（overlay merge `/etc/config`） | `ovl_perfile_proof/run.py`（非 userxattr overlay 下 exact match=True）及原型沙箱正常恢复 13/13 sha 验证 |

---

## 8. 闭环统计与后续 `GO` 条件

- **Round-2 共 19 项**：
  - **已闭环：15 项**
    - P1（3/4）：`NEW-1`、`NEW-2`、`NEW-3`
    - P2（2/2）：`NEW-4`、`NEW-5`
    - P3（5/6）：`RES-P3-1`、`RES-P3-2`、`RES-P3-3`、`RES-P3-4`、`RES-P3-5`
    - P4（5/7）：`RES-P4-1`、`RES-P4-3`、`RES-P4-4`、`NEW-8`、`NEW-9`
  - **未闭环 / 部分闭环：4 项**
    - P1（1 项）：`RES-P1-1`（未闭环，见 R3-1）
    - P2/P3（1 项）：`NEW-6`（主路径已闭环，残留 P4，见 R3-3）
    - P4（2 项）：`NEW-7`（未闭环且新实现产生 P2 级后果，见 R3-2）、`RES-P4-2`（未闭环 P4，见 R3-4）
- **Round-3 新增问题：1 项 P4**（R3-5 失败分支残留 `/tmp/.uci` staged delta）。
- **阻断 `GO` 的未闭环项清单**：
  1. `RES-P1-1` / **R3-1（P1）** — `usr/sbin/x3-mode:109-113` overlayfs 非原子目录 mv 与失败/断电不可自愈（严重度 **P1**）。
  2. `NEW-7` / **R3-2（P2）** — `usr/sbin/x3-mode:384`、`:390`、`:392-397`、`:209-217`（`confirm` 杀不掉 timer 且不查 PENDING/nonce；同 boot 重复 `bootcheck` 多计 `seen` 无锁无去重；`:384` `set -e` 中止 timer 启动）。
  - 其余 R3-3（P4）、R3-4（P4）、R3-5（P4）为非阻断或低风险改进项，建议与上述两处一并顺手修掉。

**建议的 R4 放行标准（达到即可 `VERDICT: GO`，无需真机破坏性注入）**：
1. `restore_from_backup` 改为在 `/etc/config` 目录内部逐文件原子 rename（永不删除/重命名 `/etc/config` 目录本身，并 `mkdir -p /etc/config` 兼容恢复缺目录现场；失败路径清理临时文件与 `uci revert`）；在真实 overlay 沙箱通过“正常多次往返 + mv1 失败注入 + 恢复过程中途硬断电后自动/手动恢复收敛到完整 AP 配置”测试。
2. 修正 `bootcheck` timer pidfile（外部 `echo $!`）、`seen>=2` 分支 sleep 后校验 PENDING 存在与 nonce、`seen` 增加 per-boot（`boot_id`）去重和互斥锁、`:384` 加 `|| true`；在沙箱验证“`seen>=2` sleep 期间 `confirm` 不触发回退”、“同 boot 调 2 次 `bootcheck` 只计 1 次、不回退”。
3. `usage` 包含 `bootcheck` 行；R3-3/R3-5 加固完成并回归 `ash -n`、S34/首启零写与现有正路径。

`VERDICT: NO-GO`
