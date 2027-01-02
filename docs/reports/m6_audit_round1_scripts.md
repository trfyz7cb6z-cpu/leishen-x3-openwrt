# scripts 审计报告（状态: COMPLETE）

审计员: audit2-scripts (第 1 轮，脚本/init/UCI 生命周期)
审计对象: `<workspace>/m3-work/m5-rootfs/`（对应设备 192.168.1.13 当前 `/rom`）
设备只读核对: 已做 `sha256sum`、`cat /etc/config/*`、`uci show network`、`ps`、`tc qdisc/filter`、`nft list`、`logread`、`ubus call rc list`、`ls /etc/rc.d` 等，**未做任何写/restart/reboot**。
开始时间: 2027-01-02 10:28 CST（状态: 持续追加中）

## 已核实的对照结论（先记关键事实）

- **m5-rootfs 与线上 `/rom` 一致**：`etc/config/*`（m5-rootfs 10 个文件 vs live `/rom/etc/config` 10 个文件，diff 为空）、`etc/init.d/x3-*`、`usr/sbin/x3-*`、`usr/sbin/x3-offloadd`、`etc/x3-*`、`etc/rc.local`、`etc/hotplug.d/iface/90-x3-ipv6`、`etc/hotplug.d/net/30-x3-flowtable`、`etc/sysctl.d/80-x3-ipv6.conf`、`etc/modules.conf`、`etc/uci-defaults/99_x3_setup`、`90-x3-wed` 的 sha256 与 live `/rom` 完全一致。
- **`/rom/etc/config/` 不含 `network`、`system`、`fstab`、`ubihealthd`**（这 4 个是首次启动时由 `board.d/02_network` / `config_generate` / uci-defaults 生成到 overlay `/etc/config` 的）；live `/etc/config/` 是 overlay 版本，比 `/rom` 多了这些文件，并且 `dhcp` 多了 `ignore '1'` + `config odhcpd`、`firewall` 多了 `flow_offloading*`、`rpcd` 多了 admin login 段（均由 `/rom/etc/uci-defaults/15_odhcpd` + `99_x3_setup` 首次启动写入，之后 overlay 保留）。
- **`x3-mode bootcheck` 确实在开机链路里**：`/etc/inittab` 为 `::sysinit:/etc/init.d/rcS S boot`，`etc/init.d/x3-mode` 定义 `boot()` 调 `x3-mode bootcheck`（`rc.common` 默认 `boot() { start "$@"; }`，本脚本覆盖之）；live `/root` 当前为空（无 `x3-mode-backup.tar`/`PENDING` 残留）。**不是**通过 `etc/rc.local`（其内容只有注释 + `exit 0`）。
- **`live /etc/config/dhcp`（overlay）**：`dhcp.lan.ra='disabled'`、`dhcp.lan.dhcpv6='disabled'`、`dhcp.lan.ignore='1'`；live `dnsmasq` 实际配置含 `no-dhcp-interface=br-lan`（当前 AP 状态 IPv4/IPv6 DHCP 均未对外服务，OK）；`odhcpd` 进程存在但 `ubus call dhcp ipv6ra` = `{}`、`ipv6leases` = `{}`。
- **live `br-lan`**：`inet 192.168.1.13/24`，`default via 192.168.1.1 dev br-lan`，`/tmp/resolv.conf.d/resolv.conf.auto`：`nameserver 192.168.1.1`（gateway/dns 指向光猫在 AP 模式是正常且有必要的：NTP/诊断/自身 DNS 走光猫；`dnsmasq` 客户端查询也转发到 192.168.1.1）。
- **设备各 `x3-*` 的 `rc.d` 软链**：只有 S 链（`S10x3-wifi24`、`S34x3-bridge-ra`、`S95x3-ipv6`、`S96x3-offloadd`、`S99x3-mode`）+ `K99x3-mode`；**缺 `K10x3-offloadd`、`K10x3-ipv6`、`K98x3-wifi24`、`K99x3-bridge-ra`**（`etc/rc.d` 与 `/rom/etc/rc.d` 均缺）。
- **live 引导日志（monotonic 换算后）**：`sysfixtime` 先把时钟设到 `/etc` 最新 mtime 的旧时间（截至约 01:47:45），约 monotonic 52s 处 NTP 把墙钟前跳约 +10min 到 01:58:14，因此 `logread` 里早/晚消息墙钟不可直接与 monotonic 对比；`x3-wifi24` 的 `sleep 90` 实际睡在 monotonic ~33s→~123s，`phy0-ap0` 于 monotonic `124.0s` 加入 br-lan；`phy1-ap0`（5G HE160 ch36）在 monotonic ~52s 进入 DFS CAC，monotonic ~113s AP-ENABLED。
- **live `x3-offloadd`**：`ubus call service list` 显示运行中（pid 2655），`respawn: {threshold:3600, timeout:5, retry:5}`，`respawn_count: 0`，`incarnation: 13`；live `tc qdisc show` 有 `qdisc mq 0: dev eth0 root` + 8 个 `fq_codel` 子队列 + `qdisc clsact ffff: dev eth0 parent ffff:fff1`；`tc filter show dev eth0 ingress` 有 pref 200+ 的 flower 规则 + `mirred`。`/etc/x3-offloadd.conf` 为 diag=0。
- **live `nft`**：`nft list table bridge x3ipv6` 当前不存在（mode=on，正常；`/etc/x3-ipv6.mode` 为 `on`）。

---

## 一、P0 / P1 级（可能导致断网/抢 DHCP/启动配置损坏）

### [P1-1] `etc/config/dhcp`（ROM 与 m5-rootfs）AP 默认缺 `option ignore '1'`；`ensure_bridge_ra` 也不兜底 `ignore`，只靠首次启动 `99_x3_setup` 一次性写入
- 文件: `etc/config/dhcp:29-38`（ROM）；`usr/sbin/x3-ipv6:40-66`；`etc/uci-defaults/99_x3_setup:14-17`
- 现状:
  - `m5-rootfs/etc/config/dhcp`（与 live `/rom/etc/config/dhcp` 的 sha256 均为 `879e04bd...`）中 `config dhcp lan` 有 `option dhcpv4 server`、`option ra disabled`、`option dhcpv6 disabled`，**没有 `option ignore '1'`**（UCI 缺省 `ignore=0` = 开启 DHCPv4 server；`dnsmasq` 全局 `authoritative 1`）。
  - 该值目前只由 `/etc/uci-defaults/99_x3_setup` 首次启动执行 `uci set dhcp.lan.ignore='1'` 写入 overlay `/etc/config/dhcp`（live overlay 已有 `ignore '1'`，所以**当前线上运行态是安全的**）。
  - `x3-ipv6 ensure_bridge_ra` 只改 `dhcp.lan.ra`/`dhcp.lan.dhcpv6`，**完全不检查/不修正 `dhcp.lan.ignore` 或 `dhcpv4`**。
- 触发场景（为何仍列为 P1）:
  1. **保留配置升级/旧 overlay**：`99_x3_setup` 首次启动已执行并白化删除（live `/etc/uci-defaults` 为空）；若 sysupgrade 保留旧 overlay，`99_x3_setup` 不会重跑。若旧 overlay 的 `/etc/config/dhcp` 没有 `ignore=1`（M3/M4 早期版本或用户重置过该文件），升级 M5 后 `dhcp.lan.ignore` 仍缺省为 0，**X3 会在 AP 桥接 LAN 上与光猫 192.168.1.1 同时跑 DHCPv4 server（X3 192.168.1.13 为网关的 authoritative 租约）**；`x3-bridge-ra`/`x3-ipv6` 只修 RA/DHCPv6，不会修 IPv4。
  2. overlay 满/写失败（21MB overlay，当前 4% 使用）导致 `99_x3_setup` 的 `uci commit dhcp` 失败时，无第二道防线。
  3. 任何直接用 `/rom/etc/config/dhcp` 覆盖 overlay、或只跑 `15_odhcpd`（`S10boot` 的 `uci_apply_defaults` 会先执行 `15_odhcpd`，它看到 ROM 无 `config odhcpd` 会写 `dhcpv4=server`/`ra=server`/`dhcpv6=server`，且**不写 ignore**）而 `99_x3_setup` 失败/缺失的组合。
- 证据: live `dnsmasq` 启动参数生成 `/var/etc/dnsmasq.conf.*` 含 `no-dhcp-interface=br-lan`（源于 overlay `ignore=1`）；`/rom/etc/config/dhcp` 无 ignore。
- 修复建议（二选一或都做）:
  - 直接在 `etc/config/dhcp` 的 `config dhcp 'lan'` 加 `option ignore '1'`（ROM 默认即 AP 安全；`x3-mode do_router` 本来就会设 `ignore='0'`，不冲突）；
  - 同时 `ensure_bridge_ra` 增加：AP 判定成立且 `uci -q get dhcp.lan.ignore` != `1` 时 `uci set dhcp.lan.ignore='1'`（与 ra/dhcpv6 同批 commit），或在 `x3-bridge-ra` 中独立兜底。

### [P1-2] `x3-mode do_ap` / `bootcheck` 用 `rm -rf /etc/config` + `tar -xf` 破坏性恢复；备份损坏或解压中途失败会把 `/etc/config` 清半截（且 `/rom/etc/config` 没有 network/system/fstab/ubihealthd 可回退）
- 文件: `usr/sbin/x3-mode:97-100`（`do_ap`）、`194-212`（`bootcheck`）；`etc/config/*`（ROM 只有 10 个文件）
- 问题:
  1. `tar -tf "$BACKUP" >/dev/null 2>&1` 只验证“能列出目录项并返回 0”，**不校验完整解压**、不校验必需文件（`network/dhcp/firewall/wireless`）。BusyBox/GNU tar 对截断归档的 `-t` 行为在不同版本可能仅警告或返回 0（需实测归档截断场景），一旦 `tar -C / -xf` 中途失败（磁盘满、坏块、归档尾部损坏），`/etc/config` 已经被 `rm -rf` 删掉（overlayfs 的 whiteout 会遮住 `/rom/etc/config/*`），只剩半截文件。
  2. 关键：`/rom/etc/config/` **没有 `network`、`system`、`fstab`、`ubihealthd`**（live 已验证），恢复失败后即使 overlay 空、ROM 兜底，也不会自动重新生成完整网络配置：下次开机若 `/etc/config/network` 缺失，`board.d/02_network` / `config_generate` 会生成默认 `192.168.1.1` 的 LAN（与光猫冲突），且没有 `99_x3_setup`（已白化）修正——比原来更糟。
  3. `do_ap` 在 line 96 **先 `rm -f "$PENDING"`**，再 line 97-99 恢复；`set -e` 下若恢复失败，PENDING 已删、自动回退状态丢失。
  4. `bootcheck` 在备份无效分支（line 206-209）只删 PENDING 并保留 router 配置，**不写回默认 AP**（与 `do_ap` line 101-119 的 fallback 行为不一致）：5 分钟未确认 + 备份损坏 = 永久卡在未验证的 router 配置。
- 证据: 当前 `/root` 为空（live `ls -la /root` 无备份、无 PENDING）；`m5-rootfs/etc/config` 与 live `/rom/etc/config` 均只有 `dhcp dropbear firewall luci luci_plugins maofan radius rpcd uhttpd wireless` 10 个文件。
- 修复建议:
  - 备份先写 `.tmp` + 校验 `tar -tf` 完整性（或 `tar -xOf` 解到临时目录）再 `mv` 原子替换；`do_router` 同样处理（避免 ENOSPC 留下截断备份覆盖旧备份）。
  - 恢复流程：`mkdir -p /tmp/x3-restore && tar -C /tmp/x3-restore -xf "$BACKUP"` 成功且校验 `/tmp/x3-restore/etc/config/{network,dhcp,firewall,wireless}` 存在后，再 `rm -rf /etc/config && cp -a /tmp/x3-restore/etc/config /etc/config`（或 `mv /etc/config /etc/config.old && mv ...` 保留 `.old` 便于人工挽救）；失败则不动 `/etc/config` 并保留 `$BACKUP`。
  - `do_ap` 把 `rm -f "$PENDING"` 移到恢复成功之后；`bootcheck` 备份无效时走与 `do_ap` 相同的默认 AP fallback（或至少 logger 告警并保留 PENDING/重试）。

### [P1-3] `x3-mode do_router` 无原子性：`set -e` 中途失败会留下“已写 router 配置但未创建 PENDING/未重启”的悬挂状态；`PENDING` 无绝对 deadline，重启循环可无限延长自动回退
- 文件: `usr/sbin/x3-mode:48-88`（`do_router`）、`194-212`（`bootcheck`）、`16`（`set -e`）
- 问题:
  1. `uci commit` 在 line 83，`touch "$PENDING"` 在 line 84，`sync; reboot` 在 line 87。若 line 51 `tar`、line 53-82 任一 `uci set/delete/add_list` 或 line 83 `uci commit` 失败，`set -e` 直接退出：
     - `/etc/config` 已经被部分/全部提交为 router 配置（`uci commit` 无参数是逐 package 写，不是跨 package 原子），但运行态仍是 AP、`PENDING` 不存在、也不 reboot；下次开机 `bootcheck` 见无 PENDING 不会回退 → 设备直接以未经验证的 router 配置启动（若 `network.wan` 没设成、lan 已改 192.168.2.1 而 br-lan 端口被删错等，可能失联）。
  2. `tar -C / -cf "$BACKUP" etc/config`（line 51）直接原地覆盖旧备份；若 overlay 满/写失败产生截断备份，唯一可用回退点被破坏（且当前 `do_router` 没有校验 `tar -tf`）。
  3. `bootcheck` 以 `PENDING` 文件“是否存在”作为唯一判据，`sleep 300` 从本次开机算起：测试者反复 <5 分钟断电/重启时，每次开机重新 `sleep 300`，**永远不会触发回退**（没有记录首次切换时间戳/次数）。应把首次切换时间写入 PENDING（如 `date +%s` 或启动计数），bootcheck 比较 `now - ts >= 300` 或计数 >= 1。
  4. `confirm`（line 219）只 `rm -f "$PENDING"`，后台 `sleep 300` 进程仍在进程表睡满 5 分钟（无害但累积；可写 pid 文件并在 confirm 时 kill）。
- 修复建议: `do_router` 先 `touch "$PENDING"`（并写入 deadline/计数）再改 UCI；备份先写 `.tmp` 校验后 `mv`；`uci commit` 按 package 检查返回并回滚（`uci revert network dhcp firewall` + 删 PENDING + 报错退出）；`confirm` 杀 timer pid；`bootcheck` 用绝对 deadline 判断。

---

## 二、P2 级

### [P2-1] `x3-mode` `br_dev` 不兼容命名 device section，fallback `@device[0]` 可能删错 bridge 端口
- 文件: `usr/sbin/x3-mode:24-26, 52-54, 103-105`
- 现状: `br_dev()` 的 sed 只匹配 `network.@device[N].name='br-lan'`。当前 live `uci show network` 为 `network.@device[0].name='br-lan'`，所以**目前能用**；但若管理员在 LuCI/CLI 把 `config device` 改成命名 section（`config device 'br_lan'` → `network.br_lan.name='br-lan'`）或前面新增别的 device，`br_dev()` 返回空 → fallback `@device[0]` 可能是别的 bridge/device，`uci -q delete network.@device[0].ports` 会删错目标，lan1-3 不会进 br-lan 或误入别的 bridge，导致 br-lan 丢端口/断网。
- 修复: `br_dev() { uci show network 2>/dev/null | sed -n "s/^network\.\([^.=]*\)\.name='br-lan'$/\1/p" | head -1; }`（通配命名与匿名 section）；fallback 前校验 `[ "$(uci -q get network.$dev.name)" = "br-lan" ]`，否则报错退出。

### [P2-2] `x3-wifi24` 的 `stop()` 会把 `wireless.radio0.disabled='1'` 持久化写入 UCI（并把 2.4G 关掉），停服务/重启服务等于永久关 2.4G（若之后 disable 服务则重启也不恢复）
- 文件: `etc/init.d/x3-wifi24:28-34`
- 现状: `stop()` 执行 `kill $(cat /var/run/x3-wifi24.pid)`、`uci -q set wireless.radio0.disabled='1'`、`uci -q commit wireless`、`/sbin/wifi down radio0`。手工 `/etc/init.d/x3-wifi24 stop` 或 `restart`（`rc.common restart` = stop+start）都会把 `disabled=1` 写进 flash/overlay：2.4G 立即关闭；若用户随后 `disable` 该服务（删除 S 链）或故障进入不跑 S10 的状态，重启后 2.4G 永远不开。`restart` 还会重新等 90s（对想重启服务的运维是意外行为）。
- 另: `start()` 每次开机写 flash 两次（S10 写 `disabled=1`，T+90s 写 `disabled=0`），增加 JFFS2 磨损与掉电窗口；若在 T+90s 的前一次 commit(disabled=1) 之后掉电，overlay 里 `radio0.disabled=1` 会被下次 S10 再写一次并 90s 后恢复（自愈），但若用户 disabled 服务则不恢复。
- 修复: `stop()` 不要改 `wireless.radio0.disabled`（只杀 delay timer + `wifi down radio0` 或保持现状）；delay 结束的 `uci commit` 与用户并发改 wireless 有覆盖竞态，至少用 `uci -q get` 检查/或者不要持久化 disabled，而是用运行时 ubus `wifi down/up radio0` 或 `uci -q set` 仅内存？OpenWrt 无内存 UCI；可改用 `/var/run` 标记 + netifd 启动后 `wifi down radio0`；若保留 UCI 方案，`stop()` 应写回 `disabled='0'`/不写。

### [P2-3] `x3-ipv6 apply()` 非原子替换 + 错误吞掉：`on` 模式 `nft delete` 失败仍返回 0；`prefer4` 删旧表后新表失败则 mode 文件与运行态不一致
- 文件: `usr/sbin/x3-ipv6:68-84, 90-99`
- 问题:
  1. `on` 模式：`nft delete table bridge $TBL 2>/dev/null` 的返回码被丢弃，随后 `[ "$1" = "prefer4" ] || return 0` 无条件返回 0；若 `nft` 不可用/删除失败（非“表不存在”），`on` 仍报“已生效”并写 `mode=on`，但实际 `prefer4` 表可能仍在 → IPv6 仍被 drop，mode 与 nft 状态相反。
  2. `prefer4` 模式：line 69 先删旧表，line 72-82 另起一次 `nft -f -` 建新表；若新表创建失败（nft 语法/内存错误），旧表已删、新表未建，`apply` 返回非 0 → `write_mode` 不执行（`mode` 文件保持旧值）。例如旧 mode 就是 `prefer4` 时，失败后文件仍写 `prefer4` 但规则为空（`status` 显示 `mode=prefer4 rules=0`），无自动修复；且删/建之间有短暂无过滤窗口。
- 修复: 用单次原子 `nft -f -` 批次（nft v1.1.7 支持 `destroy`）：
  ```
  destroy table bridge x3ipv6
  table bridge x3ipv6 { ... }
  ```
  （`on` 也同一批次只 `destroy table`，删除不存在的表 `destroy` 不报错；若 nft 版本不兼容则 `nft list table ... && nft delete ...` 检查 rc）；`on` 路径检查删除结果：`if nft list table bridge $TBL >/dev/null 2>&1; then nft delete table bridge $TBL || return 1; fi`。

### [P2-4] `x3-ipv6 ensure_bridge_ra` 忽略 `uci set` 失败并遗留 staged UCI delta；`uci commit` 失败告警被 init 重定向吞掉
- 文件: `usr/sbin/x3-ipv6:55-60`；`etc/init.d/x3-ipv6:7,10`；`etc/init.d/x3-bridge-ra:7`
- 问题: line 55 `uci -q set dhcp.lan.ra='disabled' || return 0`、line 56 `uci -q set dhcp.lan.dhcpv6='disabled' || return 0`：若 line 55 成功、line 56 失败，直接返回 0 不 `uci revert dhcp`，把 `ra=disabled` 留在 `/tmp/.uci/dhcp` 未提交 delta；之后任何其他 `uci commit`（LuCI、其他脚本）可能只提交半个改动（ra disabled 但 dhcpv6 仍 server）。line 57-60 commit 失败只写到 stderr 并 `return 0`；调用者 `init.d/x3-ipv6` line 7/10 与 `x3-bridge-ra` line 7 都把 stdout/stderr 重定向到 `/dev/null`，**开机时该错误彻底不可见**（日志无痕）。
- 修复: 失败时 `uci -q revert dhcp; logger -t x3-ipv6 ...; return 0`；commit 失败 `logger -t x3-ipv6 "uci commit dhcp failed: ..."` 并返回非 0（或至少记录）。

### [P2-5] `x3-ipv6 ensure_bridge_ra` 路由器模式判定过窄 / `ra=relay` 语义与注释不符
- 文件: `usr/sbin/x3-ipv6:41-54`
- 问题:
  1. 路由器模式只检查 `network.wan` 存在或 `network.lan.ipaddr == 192.168.2.1`。如果用 `x3-mode wwan`（仅无线 STA 上行，`network.wwan`，无 `network.wan`）且管理员自定义了 LAN IP（非 192.168.2.1），`ensure_bridge_ra` 会误判为 AP 桥接，把 router LAN 的 `ra`/`dhcpv6` 关成 disabled。建议用与 `x3-mode cur_mode`/`network.wwan` 一致的判定（或 `network.lan.gateway`/`proto` 组合），至少增加 `network.wwan` 检查。
  2. `ra=relay` 时直接 `return 0`，不检查 `dhcpv6`；注释“仅当其 dhcpv6 也是 server 时不动它”自相矛盾（实际是无论 dhcpv6 是什么都不动）。AP 桥接下若用户设 `ra=relay` 且 `dhcpv6=server`，odhcpd 会做 DHCPv6 server（可能发本机 ULA 地址）——需明确策略：要么 relay 时也把 `dhcpv6` 关成 disabled（推荐，避免本机发地址），要么注释写清“relay 完全保留用户配置”。
- 修复: 判定加 `uci -q get network.wwan`；relay 分支按策略处理并修正注释。

---

## 三、P3 级

### [P3-1] `rc.d` 缺 K 软链：`rc.common enabled()` 对所有 `STOP=` 已声明的 x3 服务返回 false；`x3-offloadd` 关机无 `K10` 优雅清理（已由追加证实：`ubus rc list` 的 `enabled:false` 根因是 P2-6 的 rpcd 11 行扫描）
- 文件: `etc/rc.d/`（缺 `K10x3-offloadd`、`K10x3-ipv6`、`K98x3-wifi24`、`K99x3-bridge-ra`）；各 init 脚本 `STOP=` 声明
- 证据: live `/etc/init.d/x3-offloadd enabled` → rc=1；`x3-ipv6`/`x3-bridge-ra`/`x3-wifi24` → rc=1；`x3-mode` → rc=0（唯一有 K99x3-mode 的）；`maofan-collector` 同样 rc=1。`rc.common:60-63` `enabled()` 要求 `S${START}` 与 `K${STOP}` 双方都存在（`STOP` 非空时）。
- 说明/修正:
  - `rpcd` 的 `ubus rc list` 的 `enabled` 只看 `S%02d%s` 软链（反编译 `FUN_000193ec`），不看 K 链；`maofan-collector` 无 K 链但 `rc list` enabled:true 证明。`x3-offloadd` 显示 `{"enabled":false}` 的真正原因是 P2-6（START 在第 19 行，超出 rpcd 只扫 11 行上限）。
  - 缺 K 链的后果：`/etc/init.d/<x3> enabled`（rc.common）返回 false（与 rpcd/LuCI 口径不一致，`service` 脚本、脚本判断 `enabled`、`rc.common disable` 行为可能意外）；关机时 `rcS K shutdown` 只跑 `/etc/rc.d/K*`，`x3-offloadd` 无 `K10x3-offloadd` 只能等 procd 在全部 K 脚本跑完后的 SIGTERM 阶段退出（`cleanup()` 晚于 `K90network` 的 ifdown；重启内核会清 tc，不致命）；`x3-ipv6` 非 procd，无 K 链其 `stop()` 永不在关机调用（nft 随重启消失，不影响）。
  - 原厂脚本（`led`、`packet_steering`、`ubihealthd` 等）同样只有 S 链 → 缺 K 链在 OpenWrt 里是常态，故降为 P4 级卫生项；**但 `x3-wifi24` 若补 `K98x3-wifi24` 会触发 `stop()` 写 `radio0.disabled=1` 的副作用（P2-2），需先修 `stop()` 再补 K 链**。`x3-bridge-ra` 无 `stop()`，可去掉 `STOP=99` 或保留无害。
- 修复: 若要保持 `rc.common enabled()` 为真，用 `rc.common enable` 生成 S/K 链（并修 `x3-wifi24 stop`）；否则去掉无意义的 `STOP=` 声明，避免 `enabled` 口径不一致。

### [P3-2] `x3-offloadd`：SIGKILL→procd respawn 后 `clsact_owned` 归零，空 clsact 永久残留；`cleanup()` 删 clsact 会连带删除挂在 clsact 上的用户/其他工具 filter
- 文件: `etc/init.d/x3-offloadd:23-36`（`respawn 3600 5 5`）；`/tmp/m3k/x3-offloadd.c:1065-1069, 1072-1088`（注: C 源与 m5-rootfs 二进制对应，二进制 sha `70c73e95...`）
- 分析:
  - SIGKILL（或崩溃）不会走 `cleanup()`：eth0 `clsact` qdisc 与 pref 200-247 的 flower/mirred 规则留在内核；procd 5s 后拉起新实例（正常 restart 实测已证实 procd 会等旧进程退出后再拉起新实例，见 P3-7 补充；SIGKILL 是异常退出，procd 按 respawn 计时拉起）。
  - 新实例 `setup()` 中 `tc qdisc add dev eth0 clsact` 因已存在而失败 → `clsact_owned` 保持 0（line 1066-1067 仅 rc==0 才置 1）；随后 `sweep_prefs()`（line 1069）把 pref 200-247 残留规则清掉（这是好事，残留 redirect 最多存在 ~5s+启动时间，期间若 STA 已漫游可能打错口）。
  - 因为 `clsact_owned=0`，该实例之后正常 `SIGTERM/stop` 时 `cleanup()` 不会删 `clsact`（line 1081-1085）→ 留下空 `clsact`（性能影响可忽略，但状态不自洽；与 audit2-runtime 源码结论一致；其 `restart` 实测（0.12–0.18s、正常 cleanup 删 clsact 后重建）已同步见 P3-7/3-2 补充，SIGKILL 分支未实测）。
  - 反过来，若 `clsact_owned=1` 且管理员用 `tc filter add dev eth0 ingress fingerprint...`（或 egress，挂在 clsact 的 ffff: 上）加了其它 filter，`cleanup()` 的 `tc qdisc del dev eth0 clsact` 会**连带删掉这些 filter**——注释 line 1079-1080 只保证了不删 root qdisc（实测 live 上 `mq 0:`+8 个 `fq_codel` 与 `clsact ffff:` 共存；`tc qdisc del clsact` 不会动 root qdisc 及其子队列），但**不能保护挂在 clsact 上的其他 filter**。
  - `setup()` 对 `qdisc add` 失败完全不记录（`run_tc(..., NULL, 0)` 丢弃 stderr）；若真正失败（如 tc 模块未加载/权限），守护无日志继续跑、所有规则 add 失败。建议记录 stderr 并通过 `logger/syslog` 打出。
  - `respawn 3600 5 5` 第三参 `retry=5`：procd 语义为 3600s 内最多拉起 5 次，超过后不再拉起（实测 live `ubus call service list` 确认 `{"threshold":3600,"timeout":5,"retry":5}`）。即 1 小时内崩 5 次后 x3-offloadd 就永久停了，直到手动重启/重启机；文档若宣称“procd 5s 自动拉起”需注明上限。建议 `respawn 3600 5 0`（retry=0 不限）或说明。
- 修复建议: `clsact_owned` 改为状态探测（若 `tc qdisc show dev eth0 | grep -q clsact` 且无他人标记，则可考虑复用 + 仅在自己创建时删除；或明确“只清理自己 pref 范围的 filter，不删 clsact 除非确认无其他 filter”——读 `tc filter show dev eth0 ingress/egress` 除 pref 200-247 外无规则才删）；`setup()` qdisc 失败时 log 错误；文档注明 respawn retry 上限。

### [P3-3] `x3-wifi24` pid 文件不清理、stop 杀不到子 sleep 只留孤儿；`x3-wifi24.delay` 生效时序与 5G DFS CAC 相互影响
- 文件: `etc/init.d/x3-wifi24:19-26, 28-34`；`etc/x3-wifi24.delay`（90）
- 问题:
  - `/var/run/x3-wifi24.pid` 在 delay 正常结束后不删除；长时间运行后 `stop()` `kill $(cat ...)` 可能命中被系统复用的无关 PID（理论风险）。
  - `kill` 只杀 subshell，`sleep "$D"` 变孤儿继续睡完剩余时间（无后续命令，无害）。
  - 实测引导时序：`S10` 时（monotonic ~33s）启动 90s 计时；`S20network` 后 `phy1-ap0`（5G，HE160 ch36）在 monotonic ~52s 进 DFS CAC 60s，**~113s 才 AP-ENABLED**；`phy0-ap0`（2.4G）在 monotonic `124.0s` 加入 br-lan（sleep 90 到点）。即 5G 可用与 2.4G 出现的实际间隔只有 **~10s**。若 5G 因雷达检测 CAC 更久/或换到无 DFS 信道（如 149），90s 延迟可能过短或白等。录为调优风险：delay 应基于 `phy1-ap0` AP-ENABLED 事件（hotplug）后再延时，而非固定从 S10 起算。
  - 开机前 90s 只有 `phy1-ap0` 在 offload 范围（`x3-offloadd` start 日志 `aps=phy1-ap0`），但 `refresh_sta()` 每 `STA_INTERVAL=10s` 重建 `ap_list`（`x3-offloadd.c:312-366, 978-979`），`phy0-ap0` 出现后 ≤10s 即被识别，**2.4G 不会永久漏掉 offload**（比“记录即可”更精确：延迟仅 ~≤10s 刷新间隔）。`x3-offloadd` 启动早于 2.4G（monotonic ~55s vs 124s），期间仅 5G STA 流量走 offload，符合预期。

### [P3-4] 固件/备份中的敏感信息与公开仓同步缺失/旧文件
- 文件: `etc/uci-defaults/99_x3_setup:4,30-42`（含明文 root 口令注释 `f1ber@dm!n334450`、`change-me-wifi`、md5-crypt hash）；`etc/config/wireless`（明文 PSK `change-me-wifi`、SSID `X3`、真实 MAC）；`etc/config/rpcd`（admin hash）；`/root/x3-mode-backup.tar`（`tar -cf` 默认 umask 生成，可能 0644 含 PSK/admin hash）
- 说明: 这是工作副本/固件内部，不是公开仓；`leishen-x3-openwrt/patches/rootfs/` 当前只有 10 个文件（`x3-bridge-ra.init x3-ipv6 x3-ipv6.init x3-mode x3-mode.init x3-offloadd.c x3-offloadd.conf x3-offloadd.init x3-offloadd.uc x3-wifi24.init`），与 m5-rootfs 对应脚本 diff 为空，**已正确脱敏**（public `x3-mode` / init 里未见真实口令/MAC）。
- 待同步/确认的对应关系（尚未在公开仓出现）：`etc/init.d/maofan-collector`、`etc/init.d/wpad`、`etc/hotplug.d/iface/90-x3-ipv6`、`etc/hotplug.d/net/30-x3-flowtable`、`etc/sysctl.d/80-x3-ipv6.conf`、`etc/uci-defaults/90-x3-wed`、`etc/uci-defaults/99_x3_setup`、`etc/modules.conf`、`etc/modules.d/mt7915e`、`etc/board.d/02_network`、`etc/config/*`、`etc/x3-ipv6.mode`、`etc/x3-wifi24.delay`、`etc/rc.local`。其中 `etc/config/wireless`、`99_x3_setup`、`rpcd` 若公开必须走脱敏（`x3-openwrt-release-build.py` 的 `san()` 已覆盖口令/MAC/SSID，但 m3-x3.config 等构建脚本是否会同步 rootfs 文件需 build 流程审计员确认）。
- 公开仓 `patches/rootfs/x3-offloadd.uc`（16KB，Jan 2 00:00）是 M3 旧 ucode 版守护，已不在 m5-rootfs 中；应确认 README/CHANGELOG 标注为历史/废弃，避免误用（低危）。
- `/etc/config/*` 权限在 m5-rootfs/设备均为 **755**（`-rwxr-xr-x`），`/etc/x3-wifi24.delay`、`/etc/x3-ipv6.mode` 也 755；`wireless` 含 PSK 却全局可读（设备上唯一普通用户是 dnsmasq/ntp，风险低但不符合最小权限）；建议 644/600（`wireless`、`rpcd`、`shadow` 600；`x3-mode-backup.tar` 600）。

### [P3-5] `/etc/config/dhcp` 与 `15_odhcpd` 首次启动互相覆盖：`15_odhcpd` 会把 ROM 的 `ra=disabled/dhcpv6=disabled` 改回 `server`，仅靠 `S34x3-bridge-ra` 在 S35 前补救（已追加源码级证实并升级为 P2-9，详见 P2-9 节）
- 文件: `etc/config/dhcp:29-38`；`etc/uci-defaults/15_odhcpd:46-88, 124-138`；`etc/init.d/x3-bridge-ra`（S34）；`etc/init.d/odhcpd`（S35）
- 核心事实（详见 P2-9）: odhcpd 2026.11.28 不读 `dhcp.lan.ignore`；ROM 缺 `config odhcpd` 导致 `15_odhcpd` 首次启动把 `ra/dhcpv6/dhcpv4` 覆写成 `server`；`99_x3_setup` 只设 `ignore=1`；唯一把 `ra/dhcpv6` 改回 disabled 的是 `S34x3-bridge-ra`（早于 `S35odhcpd`，当前实测有效）。**修复优先**：ROM 直接带 `config odhcpd 'odhcpd'` 段（使 `15_odhcpd` 走 46-88 行分支，不再覆写 ra/dhcpv6/dhcpv4），并/或在 `99_x3_setup` 同时写 `ra=disabled`/`dhcpv6=disabled`。
- 另: `x3-bridge-ra` 保留为旧 overlay 升级兜底（升级保留配置时 whiteout 使 `99_x3_setup` 不再重跑，仅 S34 能修复旧 `ra=server`）——设计意图正确；但当前失败无任何日志（`>/dev/null 2>&1`），建议加自检告警。

### [P3-6] `x3-mode` 备份文件权限/遗留与 `--wan-admin`、router IPv6 ULA 语义
- 文件: `usr/sbin/x3-mode:17, 51, 77-81, 85-87, 67-69`
- 问题:
  - `tar -C / -cf "$BACKUP" etc/config` 未设 umask，`/root/x3-mode-backup.tar` 可能 0644（含 `/etc/config/rpcd` admin hash、`/etc/config/wireless` PSK、`dropbear` 等），建议 `umask 077`/`chmod 600`；测试后未清理会长期留在 `/root`（当前 live 无残留，OK）。
  - `--wan-admin` 在 router 模式把 `firewall.@zone[wan].input='ACCEPT'`，同时 `uhttpd` 监听 `0.0.0.0:80/443`、dropbear 22 在 `wan` 口也监听（lan4=WAN 是物理可达的测试/接入网）；用后忘记 `x3-mode ap` 会持续暴露管理面（`do_ap` 会恢复 REJECT，但需人工切回）。属文档/提醒项。
  - `do_router` 设 `dhcp.lan.ra='server', dhcpv6='server'`，但 LAN 保留 `ip6assign '60'` + `ula_prefix`（`fdab:.../48`），WAN 无 IPv6/无 WAN6 → LAN 客户端会拿到 ULA + managed-config/DHCPv6，但无法通过 IPv6 出公网（Happy Eyeballs 一般回落 IPv4，但可能产生异常/延迟）；需明确 router 模式 IPv6 策略（关闭或文档说明）。
  - `do_router` WAN 静态 IP 写死 `192.168.1.13/24`（与 AP 管理 IP 相同），若光猫 DHCP 池覆盖 .13 有地址冲突可能（当前 `.13` 在常见池外，但无检测）；建议 `.250` 以上或先 DHCP 探测。
  - `x3-mode status`/`cur_mode` 用 `network.lan.ipaddr == 192.168.2.1` 作为 router 标志之一，若用户改 LAN IP 会误判（非 x3-mode 路径改的）；建议也检查 `network.wan` 存在或写入私有标记。

---

## 四、P4 级 / 卫生与记录

### [P4-1] 配置/脚本权限与 CRLF/语法
- 全部 `x3-*` 脚本、`rc.local`、`hotplug.d` 两个 x3 脚本、`uci-defaults/90-x3-wed`、`99_x3_setup`、`sysctl.d/80-x3-ipv6.conf` 均为 755；`x3-offloadd.conf`/`modules.conf` 644；`/etc/config/*` 为 755（建议 644/600）；无 CRLF；`sh -n` 全部通过（12 个脚本）。`etc/sysctl.d/80-x3-ipv6.conf` 755（配置文 644 更合适）。
- `etc/rc.d` 软链均为相对 `../init.d/...`，无断链（已遍历验证）；`etc/rc.d` 无孤儿软链。

### [P4-2] `x3-ipv6` 细节
- `ps | grep -q "[o]dhcpd"` 会匹配任意 cmdline 含 `odhcpd` 的进程（如 `tail -f /tmp/odhcpd.leases`、`odhcpd-update`、编辑器）；建议 `pidof odhcpd >/dev/null`。
- `S34` 调 `x3-ipv6 bridge-ra`、`S95x3-ipv6` 又调 `bridge-ra` + `on/prefer4`（后者内部还调一次 `ensure_bridge_ra`），每次开机跑 3 次 `ensure_bridge_ra`（幂等早退，开销小但冗余，可让 `x3-ipv6 on|prefer4` 单次完成）。
- `x3-ipv6 status` 的 `N=$(nft list table bridge $TBL | grep -c 'drop')` 统计 drop 规则数（当前 4 条）；若 nft 报错（表不存在）输出空，`grep -c` 返回 0（显示 `rules=0`），合理。
- `write_mode` 使用 `$MODE_FILE.tmp` + `mv` 原子替换（好）；但 `printf ... > "$MODE_FILE.tmp"` 未检查/清理失败残留；`mv` 跨overlay同目录原子，OK。

### [P4-3] `etc/config/wireless` / `etc/uci-defaults` 与公开仓
- `etc/config/wireless`、`99_x3_setup`、`etc/config/rpcd` 含真实口令/MAC/SSID；public `patches/rootfs/` 目前只有脚本且已脱敏（diff 结果为空，无真实凭据）；如后续把 `etc/config/*`、`99_x3_setup` 加入公开仓必须走 `x3-openwrt-release-build.py` 的 `san()`（覆盖 MAC/SSID/口令/hash），否则泄露 PSK/管理员 hash。
- `etc/uci-defaults/90-x3-wed` 在 `S10boot` 里 `kmodloader`（line 51）之后才跑 `uci_apply_defaults`（line 53）：首次启动/升级时对 `/etc/modules.conf` 的 `sed` 更新在**本次开机加载 mt7915e 之后**才发生，新选项下次重启才生效（旧 overlay 从旧 modules.conf 升级时首启可能仍用旧参数；ROM 已自带新 options 则无影响）。

### [P4-4] `etc/config/firewall` ROM 缺 `flow_offloading`/`flow_offloading_hw`（同 P1-1 依赖 `99_x3_setup`）
- `m5-rootfs/etc/config/firewall`（与 live `/rom/etc/config/firewall` 一致）的 `config defaults` 无 `flow_offloading='1'`/`flow_offloading_hw='1'`；live overlay（由 `99_x3_setup` 写入）有；若 `99_x3_setup` 未在升级后重跑（旧 overlay 保留）则 sw/hw flow offload 不启用，性能下降（不致断网）；与 `99_x3_setup:25-29` 的依赖链同 P1-1。建议 ROM 直接带这两个 option（`x3-mode` 不修改它们）。
- `live` `/rom/etc/config/dhcp` 与 m5-rootfs `etc/config/dhcp` 的注释格式（`option filterwin2k 0  # ...`）经 libuci 解析后值正确（live overlay 显示 `'0'`），无问题。

### [P4-5] 待补查项（已全部核实，结论见后文追加章节）
- `x3-offloadd` diag/`sysntpd`/`ubihealthd` 与 `procd` 启动顺序对 `x3-wifi24` 的影响（当前 live 已确认 5G phy1-ap0 在 mono ~51.8s 建立、CAC 60s、2.4G mono 124s 建立）。
- `m5-rootfs` 内是否还有其它 M3 废弃脚本（如 `.uc` 旧 offloadd 是否在 rootfs——不在；`x3-perf/x3-bench` 不存在）。
- `maofan`/`collector.uc` 与 `x3-*` 是否有冲突（S95 同在 S95 排序：`S95maofan-collector` < `S95x3-ipv6`；`S95done` < `S95maofan-collector` < `S95x3-ipv6`；`done` S95 会跑 `/etc/rc.local`；顺序无冲突）。
- 公开仓 `patches/rootfs/` 与 release 流程：`x3-openwrt-release-build.py` 当前只复制 `patches`/`tools`/`docs`，未见复制 `et/config` 等；待确认 build 打包脚本是否从 m5-rootfs 取文件。

---

## 五、已检查正常项
- `etc/init.d/x3-*`、`usr/sbin/x3-ipv6`、`usr/sbin/x3-mode` 等 12 个脚本 `sh -n` 全部通过；无 CRLF；文件属主一致（<user> 工作副本）。
- `etc/rc.d` 软链相对路径正确、无断链；`S` 链均指向对应 init 脚本。
- `START/STOP` 顺序无死锁冲突：`S10x3-wifi24`（与 S10boot/S10system 同 START，字母序在 `S10boot` 之后）→ S19wpad/S19dnsmasq → S20network → S34x3-bridge-ra（早于 S35odhcpd，符合注释目的）→ S95maofan-collector/S95done/S95x3-ipv6 → S96led/S96x3-offloadd → S98sysntpd → S99ubihealthd/S99urandom_seed/S99x3-mode（最后 S99，bootcheck 后台 sleep 300）。
- live `/etc/config/dhcp` 运行值正确：`ra disabled`、`dhcpv6 disabled`、`ignore 1`；live `dnsmasq` `no-dhcp-interface=br-lan`；live `odhcpd` 无 RA/DHCPv6 lease。
- live `nft list table bridge x3ipv6` 不存在（mode=on）；`/etc/x3-ipv6.mode` 内容 `on`；`link` 无异常。
- `x3-offloadd` 运行中、`respawn_count:0`、`tc` 规则（pref 200 flower + mirred 到 phy1-ap0）工作；`x3-offloadd.conf` 与 public 版一致（sha 262eb4ed…）。
- `etc/rc.local` 仅 `exit 0`；`etc/board.d/02_network` 对 `leishen,sr3101fa` 设 LAN `lan1 lan2 lan3 lan4`、无独立 WAN，与 AP 桥接设计一致。
- `etc/modules.conf` = `options mt7915e wed_enable=1 npu_rx=0`；live `/etc/modules.conf` 一致，fboot 日志 `mt7915e ... NPU RX: model 3...` 加载正常；`mt7915e` 模块加载期间 `x3-wifi24` 已设置 radio0 disabled（当前 boot 实测 `phy0-ap0` 直到 mono 124s 才出现，且 `radio0` 实际未被启用）。
- `etc/config/network` 不在 ROM 属正常（由 `board.d`/preinit 生成）；live 当前 `br-lan` 含 lan1-lan4、`192.168.1.13/24`、gw/dns 192.168.1.1、`ula_prefix fd00:db8:2::/48`、`ip6assign 60`。
- `hotplug.d/iface/90-x3-ipv6` + `sysctl.d/80-x3-ipv6.conf` 生效：live `sysctl net.ipv6.conf.br-lan.accept_ra = 2`。
- `hotplug.d/net/30-x3-flowtable` 生效：live fw4 `flowtable ft devices = {lan1,lan2,lan3,lan4,phy0-ap0,phy1-ap0}`，`flags offload`。

（状态: 进行中；继续核 rpcd `rc list` 对 x3-offloadd enabled=false 的具体逻辑、`odhcpd` ignore 字符串、archived 脚本清理、公开仓同步映射、等 runtime SIGKILL 实测后补充。）

---

## 追加核实发现（第二轮深入确认）

### [P2-6] `x3-offloadd` init 头注释 22 行 → `START=96` 落在第 19 行，超出 `rpcd` `rc list` 只扫前 11 行的限制：设备 `ubus call rc list` 误报 `x3-offloadd` 为 `{"enabled": false}` 且无 `running` 字段
- 文件: `etc/init.d/x3-offloadd:1-21`（`START=` 在字节偏移 1174、第 19 行）
- 根因（已用 Ghidra 反编译本机 `m5-rootfs/sbin/rpcd` 实锤，非猜测）:
  - `rpcd` 内建 ubus `rc` 插件的扫描函数 `FUN_00018e90`：对 `/etc/init.d/<name>` 用 `fgets(buf, 0xff, fp)` 读取，循环条件含 `iVar3 != 0xb`（`bVar1` 仅当该行含 `\n` 时自增）——**最多只解析前 11 个完整行**（找 `START=`、`STOP=`、`USE_PROCD=`）。
  - 回调 `FUN_000193ec`：仅当 `start >= 0` 时才 `stat("/etc/rc.d/S%02d%s")` 置 `enabled`；`enabled` 初始为 0（`memset` 清零），因此一旦 `START=` 在第 12 行之后，`start=-1` → 输出的对象**只有 `{"enabled": false}`**（无 start/stop、无 running）。另外 procd 判定 `USE_PROCD` 也受限，非 procd 时 `rc.common` 层面 `enabled()` 同样受影响（见下）。
  - `x3-offloadd` 第 1–18 行全是注释，`START=96` 在第 19 行，超过 11 行上限。
  - 对照：`maofan-collector`（`START` 第 3 行）、`x3-bridge-ra`（第 5 行）、`x3-ipv6`（第 3 行）、`x3-mode`（第 3 行）、`x3-wifi24`（第 7 行）都在前 11 行，所以它们的 `rc list` 正常；连 `maofan-collector`（也无 K 链）在 `rc list` 里也是 `{"start":95,"stop":10,"enabled":true,"running":true}` —— 证明 `rpcd` 的 `enabled` 只看 S 软链、不看 K 软链。
- 设备实测证据:
  - `ubus call rc list '{"name":"x3-offloadd"}'` → `{ "x3-offloadd": { "enabled": false } }`（无 start/stop/running），而实际进程 pid 2655 正在运行、`S96x3-offloadd -> ../init.d/x3-offloadd` 存在。
  - `ubus call rc list '{"name":"maofan-collector"}'` → `{"start":95,"stop":10,"enabled":true,"running":true}`（同样无 K 链但显示 enabled:true）。
- 影响:
  - LuCI「系统 → 启动项/服务」和任何调 `ubus call rc list` 的工具会把 **正在运行且开机自启正常** 的 `x3-offloadd` 显示为 **disabled / 未运行**（误导运维去 enable 或以为守护挂了）；通过 LuCI 停启状态判断异常。
  - 且 `rc.common` 的 `enabled()`（`etc/rc.common:60-63`）要求 S 与 K 链同时存在，而 K 链缺失 → `/etc/init.d/x3-offloadd enabled` 返回 1；两条判定链口径不一致（一个因头行数超限误判，一个因缺 K 链判 disabled）。
- 修复建议:
  - 立刻把 `START=96`、`STOP=10`、`USE_PROCD=1` 放到文件**前 5 行**（`#!/bin/sh /etc/rc.common` 后紧跟），长注释移到 `USE_PROCD=1` 之后；
  - 同时补齐 `K10x3-offloadd`（`../init.d/x3-offloadd`）等 K 软链（或在 init 里去掉不需要的 `STOP=`，使其与 K 一致），保证 `rc.common enabled()` 与 `rpcd rc list` 都为 true。

### [P2-6 补充] `rpcd` 解析细节与修复后行为（已反编译核实）
- `FUN_00018e90`（rpcd 内建 `rc list`）：`while (((start < 0 || stop < 0) || (skip == 0 && use_procd == 0)) && iVar3 != 0xb && fgets(buf, 0xff, fp))`；`iVar3` 仅在上一行以 `\n` 结束时自增（`bVar1` 逻辑）。`x3-offloadd` 的 `START=96`（第 19 行）、`STOP=10`（第 20 行）、`USE_PROCD=1`（第 21 行）都在前 11 行之外；前 18 行注释都 <254 字节且带换行，所以只扫了前 11 行就停 → `start=-1, stop=-1, use_procd=0`。
- 回调 `FUN_000193ec`：`start/stop` 仅当 `>=0` 才输出；`enabled` 仅在 `start>=0` 且 `/etc/rc.d/S%02d%s` 存在且可执行位（`stat` mode & 0x40）时置 1；`running` 仅当 `use_procd != 0` 时输出（经子进程 `/etc/init.d/<name> running` 退出码）。所以 `x3-offloadd` 输出恰好是 `{"enabled":false}`，`running` 也缺失。
- 对照：`maofan-collector`（`START=95` 第 3 行）→ `{"start":95,"stop":10,"enabled":true,"running":true}`，证明 `rc list` 不检查 K 链、且对 `START` 在前 11 行内的 procd 服务正常。
- 修复：把 `START=96`/`STOP=10`/`USE_PROCD=1` 提到脚本前 3 行（shebang 后），长注释移到后面；此时 `rc list` 会输出 `start:96, stop:10, enabled:true, running:true`。`rc.common enabled()` 仍会因缺 `K10x3-offloadd` 返回 1，需同时补 K 链或删除 `STOP=10`。

### [更正与补充 P3-1 / P4-5]
- `rpcd` `rc list` 的 `enabled` 只检查 `S%02d%s` 软链存在性（不看 K 链）；K 链缺失主要影响：`rc.common enabled()` 返回 false（x3-offloadd/x3-ipv6/x3-wifi24/x3-bridge-ra/maofan-collector 实测 `enabled rc=1`），以及关机 `rcS K shutdown` 不会执行非 `K*` 项（`maofan-collector`、`led`、`packet_steering` 等原厂脚本同样只有 S 链、是 OpenWrt 常态）。因此 K 链缺失本身在 OpenWrt procd 下不算严重 bug，降为 P4（但 `x3-wifi24` 若补 K 链必须先修 `stop()` 写 `disabled=1` 的问题）。真正导致 `x3-offloadd` 显示 disabled 的是 P2-6（头注释超 11 行）。
- `m5-rootfs/usr/sbin/x3-offloadd` 的 sha256 = `70c73e95c4c6fc72e00b382cd8274d27ba07fc23dcae1dca7425fb59f145cf2c`，与 `/tmp/m3k/x3-offloadd.strip.final` 完全一致（也与设备 `/rom/usr/sbin/x3-offloadd` sha 完全一致）；`/tmp/m3k/x3-offloadd.c` 与公开仓 `patches/rootfs/x3-offloadd.c` 字节一致 → **审的 C 源码、二进制、公开仓 C 源码三者对应无误**。
- `m5-rootfs` 无 `x3-perf`/`x3-bench`、无 `x3-offloadd.uc`、无 `.bak`/`.orig`/`test` 残留，`root/`、`tmp/`、`overlay/`、`mnt/` 全空；旧 ucode 版 `x3-offloadd.uc` 只存在于公开仓 `patches/rootfs/x3-offloadd.uc`（见 P3-4）。
- `m5-rootfs/etc/config/wireless` 与 live `/rom/etc/config/wireless` 完全一致（diff 为空，仅 live overlay `/etc/config/wireless` 末尾多一空行，wireless SSID/PSK/MAC 相同）；之前 m5-rootfs `wireless` 与 live overlay diff 多出的 1 行只是 uci commit 末尾空行。

### [核实-正常项] `x3-mode bootcheck` 的 `boot()` 在 `rcS S boot` 链路调用（不是缺陷；纠正任务假设：不在 `etc/rc.local`）
- 已验证: `/etc/inittab` 只有 `::sysinit:/etc/init.d/rcS S boot`；procd 二进制内嵌 `valid format is rcS <S|K> <param>`（procd 自带 rcS 逻辑执行 `/etc/rc.d/S*`）。`S99x3-mode -> ../init.d/x3-mode` 存在且 `boot()` 直接同步调用 `/usr/sbin/x3-mode bootcheck`（`x3-mode` line 195-196 立即 `[ -e "$PENDING" ] || exit 0` 返回，后台 `( sleep 300; ... ) &` 不阻塞开机，**这一点是好的**）。`rc.local` 为空不影响 PENDING 回退（纠正 task 里的假设：bootcheck 不在 rc.local，而在 `init.d/x3-mode boot()` 经 S99x3-mode 调用，是通的）。

### [P3-7 → 实测关闭为 P4] `x3-offloadd` restart 耗时实测 & `term_timeout 10` / `sweep_prefs` 48×2 次 tc fork 开销
- 文件: `etc/init.d/x3-offloadd:32-33`（`procd_set_param respawn 3600 5 5`、`procd_set_param term_timeout 10`）；`x3-offloadd.c:1030-1038, 1072-1088`
- **audit2-runtime 实测（2027-01-02，`runtime_raw/t1/diag1_restart.txt`、`diag0_restore_restart.txt`；已写入 `runtime_report.md`）**:
  - 第 1 次 `restart`（改 diag=1，停止时 rules=0）：X3 uptime 前后差 **0.180s**（3939.60→3939.78）；日志 `stop (add=415 del=415 fail=0 full=0 evict=0)`（procd SIGTERM，正常走 `cleanup()`，无 respawn 竞争）+ 新实例 `start ... aps=phy1-ap0,phy0-ap0 ... diag=1`；
  - 第 2 次 `restart`（恢复 diag=0）：uptime 差 **0.120s**（3962.44→3962.56）；日志 `stop (add=0 del=0 ...)` + 新实例 `start ... diag=0`；
  - 两次 restart 后 `tc qdisc show dev eth0` 均有 `qdisc clsact ffff:`（cleanup 删除旧 clsact，新实例 setup 重新 add）；`tc filter show dev eth0 ingress` 均 0 条。
- 结论: 量化后 **term_timeout 10s 充足**——开机空载下整个 stop（含 48 次 sweep_prefs 的 `tc filter del`）+ start 仅 0.12–0.18s（48×2 次 fork+exec tc 约 0.06–0.09s/组，单次 <2ms，本机 `/usr/sbin/tc` 为动态 309KB 但启动很快）；原 P3-7 的“可能接近 10s”不成立（除非极端 CPU 饥饿，正常压测场景不触发）。仍可优化（例如 `sweep_prefs` 先 `tc filter show dev eth0 ingress` 判断是否有 pref 200-247 规则再删，或保留当前简单实现）；`respawn 3600 5 5` 的 retry=5 上限仍按 P3-2 记录。
- 补充（audit2-runtime 观察事实）: 正常 `restart` 的 `stop` 删除 clsact、`start` 重建 clsact → `clsact_owned=1` 恢复；SIGKILL 分支未实测（`clsact_owned` 不持久化→SIGKILL 后 clsact 残留为空，之后正常 stop 不删它），与本审计 P3-2 代码级结论一致。

### [P3-7 补充: 35 条已装规则下 restart 实测（重要生命周期/Postcheck 事实）] CLI 0.45s 返回 ≠ 重启完成；procd 串行化无并发双实例，cleanup 耗时 ~1.5–2s，端到端恢复 ~3s
- 实测来源: `audit2-runtime` `/tmp/m5audit_r1/runtime_raw/t6/restart_under_load.txt`、`restart_under_load_logs.txt`（同步见 `runtime_report.md`）
- 条件: restart 前 `mirred=35`（31 平板 + 4 环境），`clsact` 存在，旧 pid 23066；执行后新守护 pid 25685，`incarnation` → 19，`respawn_count: 0`。
- 时间线实测:
  - `start_u=4770.61` 发出 `/etc/init.d/x3-offloadd restart`，CLI 于 `end_u=4771.06` 返回（**0.45s，返回码 0**）——**但此刻旧进程 `23066` 还没退出**（`pidof x3-offloadd` 同时列出 `25582 23066`：`25582` 是旧进程 fork 出来准备 exec `/usr/sbin/tc` 的子进程，execve 前 `comm`/cmdline 仍是 `x3-offloadd`，所以瞬时会被 `pidof` 扫到）。
  - 旧进程 `23066` 继续 `cleanup()` 约 **1.5–2 秒**（35 条 `del pref=... (shutdown)`），`stop (add=207 del=207 ...)` 打印在 monotonic **4772**；`t0_after`（CLI 刚返回）仍有 **10 条 mirred 规则残留**、`clsact` 在。
  - procd 等旧进程退出后才拉起**真正的唯一新守护 `25685`**（monotonic **4773**，日志 `03:16:53`）——**实测证明 procd 内部串行化：不会并发启动第二个守护实例**（与之前“担心并发双实例”无关）。`t2s_after` 时旧规则已删完、新守护刚起（`tc filter` 短暂 0 条），再过 **0.5–1s** 新守护把 20+ 活跃流重新 add 回来，`clsact` 仍在，最终稳定单实例。
  - **端到端从发出 restart 到规则完全恢复 ≈ 3 秒**（cleanup ~1.5–2s + procd 拉起新进程 ~0.5–1s + 新守护学习/重装 ~0.5–1s）。
- 影响与建议（纳入脚本生命周期/运维注意项）:
  1. `/etc/init.d/x3-offloadd restart` 的 `rc.common` `stop()`（procd `service delete`）+ `start()` 在 procd 侧是**异步触发**：`restart` 返回 0 仅说明 procd 已受理服务切换，**不代表旧 cleanup 完成/新守护已装好规则**。运维脚本/自检不要在 `restart` 返回后立即断言“规则为 0”或“已恢复”，应轮询收敛（如循环 5–10 次每次 sleep 0.5–1s，检查规则数与状态稳定）。据此 `term_timeout 10s` 对 35 条规则（cleanup ~1.5–2s）仍有 >4 倍裕量，48 条满配推算 ~2–3s，P3-7 维持 P4 关闭（`respawn retry=5` 上限提示见 P3-2）。
  2. **单实例 Postcheck 注意**：`pidof x3-offloadd` 在守护大量 fork `tc` 子进程未 exec 的瞬间会返回 >1（子进程 exec 前 `comm` 与 cmdline 都继承父进程 `x3-offloadd`），`pgrep -f` 同样有此窗口。稳妥做法：连续多次采样取稳定值、或轮询直到稳定单实例（或按进程启动时间/父子关系过滤，勿以 restart 刚返回那一刻的 `pidof` 计数判“多实例故障”）。同理 `init.d/x3-offloadd` 头部注释“Do not send SIGTERM by hand here: procd would respawn the daemon during the stop”依旧成立（直接 `kill` 不带 `stop` 会触发 respawn）。

---

## 追加核实发现（第三轮：内核/odhcpd 源码级验证）

### [P2-8] `x3-ipv6 prefer4` 只用 bridge `forward` 链：拦不住本机 odhcpd 发出的 RA/DHCPv6（router 模式 / ra=relay 下失效）；AP 模式有效是靠 `ensure_bridge_ra` 先把本机 ra/dhcpv6 关了
- 文件: `usr/sbin/x3-ipv6:68-84, 90-98, 40-66`
- 内核源码验证（本机 `m3-work/src/kernel-git`）:
  - `net/bridge/br_device.c:92-110`：从 bridge master（如 `br-lan`）本机发出的帧调用 `br_flood(..., local_orig=true)` / `br_forward(..., local_orig=true)`。
  - `net/bridge/br_forward.c:73-118`：`__br_forward()` 中 `local_orig=true` → `br_hook = NF_BR_LOCAL_OUT`；只有 `local_orig=false`（从某 bridge port 进入再转出）才走 `NF_BR_FORWARD`。
  - `net/bridge/br_input.c:226-229`：从 port 进入的帧（如光猫 RA 从 lan4 进入、转出 phy1-ap0；或客户端 RS/DHCPv6 从 phy1-ap0 进入、转出 lan4）才走 `br_forward/br_flood` 的 `NF_BR_FORWARD`，即 `x3-ipv6` 的 bridge `forward` 链。
  - odhcpd 源码 `router.c:112,120,631,1149,1216,1213`：RA 用 `socket(AF_INET6, SOCK_RAW, IPPROTO_ICMPV6)` + `SO_BINDTODEVICE` 在本接口（netifd `lan` → `br-lan`）发出 → 本机 L3 出包 → `br_dev_xmit` → `local_orig=true` → 走 `NF_BR_LOCAL_OUT`（`x3ipv6` 表无 output 链），**不经过 `forward` 链**。
  - 另：`nft -c --debug=netlink` 验证 bridge family 下 `icmpv6 type nd-router-advert` 编码为 `payload load 2b @ link header +12 == 0x86dd` + `meta l4proto == 0x3a` + `payload transport+0 == 0x86/0x85`；`udp dport/sport 547` 用 `meta l4proto == 0x11` + transport offset。`nft_chain_filter.c:215-231` 的 `nft_do_chain_bridge()` 对 ETH_P_IPV6 调 `nft_set_pktinfo_ipv6_validate()`（`nf_tables_ipv6.h:45-72` 设置 `NFT_PKTINFO_L4PROTO` 和 `tprot`/`thoff`），因此**转发方向的 bridge forward 匹配本身是有效/可用的**（`icmpv6` 匹配还带 Ethernet type 0x86dd 条件，不会误伤 IPv4；`udp dport 547` 只匹配 UDP 547）。
- 结论/缺陷:
  1. **AP 桥接默认模式**：`ensure_bridge_ra` 把 `dhcp.lan.ra/dhcpv6` 设为 `disabled`，odhcpd 在 `lan` 上不启 RA/DHCPv6（live `ubus call dhcp ipv6ra` 返回 `{"interfaces":{}}` 印证），因此 `prefer4` 能有效拦住光猫→无线客户端的 RA/RS/DHCPv6 转发（`local_orig=false` 路径）。本机 X3 自身 IPv6 走 input/output，不受影响（与脚本注释一致）。
  2. **router 模式**（`network.wan` 存在，`do_router` 设 `ra=server, dhcpv6=server`）：`ensure_bridge_ra` 第 42 行直接 `return 0`，本机 odhcpd 继续在 `br-lan` 发 RA/应答 DHCPv6（走 `NF_BR_LOCAL_OUT`），`prefer4` 的 `forward` 链完全拦不住 → 客户端仍从 X3 获得 IPv6/默认路由，`prefer4` 在 router 模式下**名不副实**。
  3. **`ra=relay`**：`ensure_bridge_ra` 第 51-53 行直接 `return 0`；odhcpd relay 转发/发出的 RA 同样是本机生成（`NF_BR_LOCAL_OUT`），`prefer4` 拦不住本机 relay 发出的 RA（只能拦客户端转发出去的 RS 与部分 DHCPv6 转发）。
  4. 另：`prefer4` 表在 `on` 时只是删表，无法阻止 router 模式下本机 odhcpd 的 RA；若产品语义只要求 AP 桥接模式，建议：
     - 在 `x3-ipv6` 里明确：`prefer4` 仅在 AP 桥接模式（无 `network.wan` 且非 relay）下保证 IPv4 优先；router 模式/`ra=relay` 时应报错拒绝或自动在 `dhcp.lan` 上把 `ra/dhcpv6` 关为 disabled（并重启 odhcpd）；
     - 或者给 `x3ipv6` 表也加 `chain output { type filter hook output priority -150; ... icmpv6 type nd-router-advert drop ... }`（bridge output hook 对本地发出到 bridge port 的帧生效）——但需回归测试对 X3 自身 RA/RS 的影响，且 router 模式若要保留 LAN IPv6 则不能这么干；最干净的是按模式设置 UCI `ra/dhcpv6`。
- 记录一个跨模块事实：**`x3-offloadd` 不可能绕过 `prefer4` 的 RA 拦截**——`x3-offloadd` 只学习 TCP/UDP 5T 且需达到 256KiB 阈值（`THRESHOLD 262144ULL`），ICMPv6 RA/RS 不学、DHCPv6 报文远小于阈值；硬件 foE 只会绑定 `x3-offloadd` 安装的 tc-flower 规则或 fw4 `flowtable ft` 的 `inet forward`（L3 路由流），纯 L2 桥接 ICMPv6 不会进入 PPE 5T 卸载，仍走 Linux bridge `forward` 链。

### [P2-9] odhcpd 2026.11.28 不读 `dhcp.lan.ignore`；首次启动 `15_odhcpd` 会把 ROM 的 `ra/dhcpv6=disabled` 覆盖成 `server`，**`S34x3-bridge-ra` 是唯一防线**（单点依赖）
- 源文件: `m3-work/openwrt/build_dir/target-arm_cortex-a7_musl_eabi/odhcpd-ipv6only/odhcpd-2026.11.28~bbba3f7c/src/config.c:310-314, 1306-1350`、`statefiles.c:488`、`ubus.c:408,450`
- 事实:
  - `iface->ignore` 在 odhcpd 中默认 `true`，仅在 `ra/dhcpv4/dhcpv6/ndp` 任一 != MODE_DISABLED 时置 `false`；它**不从 UCI `dhcp.lan.ignore` 读取**（该字段只影响 odhcpd 的 `statefiles`/`ubus` 输出过滤，不阻止 RA/DHCPv6）。
  - 因此 `dhcp.lan.ignore='1'` 只对 dnsmasq 的 DHCPv4 生效；对 odhcpd 的 RA/DHCPv6，真正生效的是 `dhcp.lan.ra='disabled'` 与 `dhcp.lan.dhcpv6='disabled'`。
  - 当前 ROM `etc/config/dhcp` 已写 `ra=disabled, dhcpv6=disabled`，但**缺少 `config odhcpd` 段**；首次启动 `S10boot` 的 `uci_apply_defaults` 按字典序先跑 `15_odhcpd`：因 `uci -q get dhcp.odhcpd` 为空，走 fallback 分支（`15_odhcpd:90-139`），`V4MODE=server, V6MODE=server`（`/usr/sbin/dnsmasq` 存在 + `/proc/sys/net/ipv6` 存在 + `board.json` lan protocol=static）→ `uci batch` 写 **`dhcp.lan.ra='server'`、`dhcp.lan.dhcpv6='server'`、`dhcp.lan.dhcpv4='server'`**，覆盖 ROM 的 disabled；之后 `99_x3_setup` 只设 `ignore=1`（不修 ra/dhcpv6）。
  - 之后 `S34x3-bridge-ra`（`START=34`）调用 `/usr/sbin/x3-ipv6 bridge-ra` → `ensure_bridge_ra` 把 `ra/dhcpv6` 改回 disabled 并 commit；`S35odhcpd` 才启动并读 UCI → 正确 disabled。**如果 S34 软链缺失/脚本失败/`ensure_bridge_ra` 判定为 router（例如 `network.wan` 残留或 `lan.ipaddr` 被改成 192.168.2.1）→ odhcpd 会以 `ra=server, dhcpv6=server` 启动**，X3 会在 br-lan 上发 ULA RA（`fdab:.../60`，`ra_flags` 含 `managed-config`/`other-config`）并与光猫 RA 竞争，客户端可能选 X3 作默认路由却无 IPv6 出口（M3 时期的老问题）。
- 建议:
  - ROM `etc/config/dhcp` 直接板载 `config odhcpd 'odhcpd'` 段（含 `maindhcp 0`、`leasefile`、`leasetrigger`、`loglevel`、`piodir`、`hostsdir`），使 `15_odhcpd` 走 46-88 行“仅补字段”分支而不覆盖 `ra/dhcpv6/dhcpv4`；或 `99_x3_setup` 里同时 `uci set dhcp.lan.ra='disabled'`/`dhcpv6='disabled'`；
  - `x3-bridge-ra` 失败时应在日志/led 上可见（当前错误被 `>/dev/null 2>&1` 吞掉，且 `ensure_bridge_ra` 内部失败也返回 0）；
  - 保留 S34→S35 顺序作为升级旧 overlay 的兜底（现有设计正确），但需加自检（如 `ensure_bridge_ra` 后 `uci -q get dhcp.lan.ra` 校验 != disabled 则 `logger -p daemon.err` 告警）。

### [P3-8] `x3-wifi24` 延迟值 90s 与 5G DFS CAC 强耦合；`/etc/x3-wifi24.delay=0` 会让 2.4G 比 5G 先出现
（另见 audit2-runtime 在 `runtime_report.md` 对 `x3-offloadd`「aps=phy1-ap0,phy0-ap0」在 2.4G 起来后的 restart 观测，与本报告 P3-3/3-8 一致）
- 文件: `etc/init.d/x3-wifi24:9-27`；`etc/config/wireless:2-10, 34-41`（radio1 5G：channel 36 + HE160 + CN → 60s DFS CAC）
- 实测引导时间线（live `dmesg` 单调时钟 + `logread` 换算）:
  - mono ~33–35s：`S10x3-wifi24` 执行，设 `radio0.disabled=1` 并起 `sleep 90`；
  - mono ~48–52s：`S20network` 起 netifd，radio1（5G）启动，`phy1-ap0` 于 `[51.79s]` 进入 br-lan；随即 `HT_SCAN→DFS`，`DFS-CAC-START ... cac_time=60s`（`[52s]`）；
  - mono ~55s：`S96x3-offloadd` 启动，日志 `aps=phy1-ap0`（只有 5G）；
  - mono ~113s：`phy1-ap0` DFS-CAC 完成 `AP-ENABLED`（logread `01:59:11/12`）；
  - mono ~123s：`sleep 90` 到点，`2.4G radio0 up after 90s delay`；`phy0-ap0` 于 `[124.0s]` 进 br-lan。
- 结论: 当前 5G 实际可用时间（~113s）与 2.4G（~124s）只差 **~11s**；机制按设计工作，但几乎被 60s DFS CAC 吃掉。`x3-wifi24.delay` 设为 60 或 0 时，2.4G 会在 5G 之前出现（~93s / ~55s），违背“先 5G 后 2.4G”的目标。`delay=0` 的语义“立即起 2.4G，等同关闭机制”本身正确，但文档/提示应说明当前 5G DFS CAC 需要 delay ≥ ~80s。
- 建议: 把机制从固定 `sleep D` 改为监听 `phy1-ap0` `AP-ENABLED`/hostapd 事件后再延时几秒（或至少文档标注“当前 5G 配 HE160 ch36 时 90s 是下限”）；或把 5G 主信道改为非 DFS（HE80 ch149 等）以缩短 5G 启动到 <10s，再配合 delay 30–60s。
- `x3-offloadd` 的 `refresh_sta()` 每 10s 重建 `ap_list`（`x3-offloadd.c:312-366, 978-979`），`phy0-ap0` 在 mono 124s 出现后 ≤10s 即被纳入，2.4G 不会永久漏 offload；开机前 ~90s 仅 5G STA offload 符合预期（记录即可）。

---

## 追加核实发现（第四轮：tc 语义实测 + 启动噪声/细节）

### [P3-2 补充实测] `tc qdisc del dev eth0 clsact` 只删 clsact 及其 ingress/egress filter，不动 root qdisc 与 root 上的 filter
- 本机 netns 实测（不触碰设备；`unshare -rn` + dummy 网卡）：
  - 配置：`prio` root qdisc（handle `1:`）+ root filter（`parent 1: pref 5 u32 ...`）+ `clsact`（`ffff:`）+ ingress filter pref 200 + egress filter pref 201；
  - 执行 `tc qdisc del dev d0 clsact` 后：`prio 1: root` 与 `parent 1: pref 5` root filter **完整保留**；ingress/egress 的 clsact filters（pref 200/201）全部消失。
  - X3 live 现状对比：`eth0` 同时有 `qdisc mq 0: root`（8 个 `fq_codel` 子队列）+ `qdisc clsact ffff: parent ffff:fff1`，与实测语义一致。
- 结论:
  - x3-offloadd `cleanup()` 的 `tc qdisc del dev eth0 clsact`（x3-offloadd.c:1081-1085）**不会**影响 root 上的 `mq`/`fq_codel`/CAKE/HTB 以及 root 级 filter；但会**连带删除挂在 clsact 上的其它 filter**（任何 `tc filter add dev eth0 ingress|egress` 的规则，包括管理员/SQM/BPF 工具挂在 clsact 的规则）——只要 `clsact_owned=1`（即 clsact 是 x3-offloadd 启动时创建的）。若管理员先创建了 clsact，则 x3-offloadd `qdisc add` 失败、`clsact_owned=0`，永不删 clsact（不会误删），但 x3-offloadd 之前/之后的其它实例也如此。
  - `sweep_prefs()`（C:1030-1038）固定 `tc filter del dev eth0 ingress pref 200..247` 共 48 次；若有管理员把其它工具 filter 放进 pref 200-247，会在启动/停止时被删（注释只说明了“sweeps its pref range 200-247”，属预留空间，建议文档注明或避开）。
  - SIGKILL→respawn 的 `clsact_owned` 归零分析见 P3-2 正文；`setup()` qdisc add 失败时未记录错误（`run_tc(..., NULL, 0)` 丢弃 stderr）建议至少 `logger` 一次。

### [P4-6] `x3-offloadd` init 的 `insmod` 与 C daemon `setup()` 重复；kmodloader 的 "already loaded" 走 syslog 导致启动日志出现 3 条 `daemon.err insmod: module is already loaded`
- 文件: `etc/init.d/x3-offloadd:26-28`；`/tmp/m3k/x3-offloadd.c:1042-1063`；`/sbin/insmod -> /sbin/kmodloader`
- 证据: live boot log `01:48:04 daemon.err insmod: module is already loaded - act_mirred` / `- cls_flower` / `- sch_ingress`；`insmod` 实为 kmodloader（其错误经 syslog 发出，无法用 `2>/dev/null` 屏蔽），而 C daemon `setup()` 也 `fork/exec /sbin/insmod`（stderr 到 /dev/null）；init 脚本的三行可删（依赖 C 自己 insmod）或保留但接受启动噪声。不是故障（模块已加载，返回非 0 被忽略）。

### [P4-7] `x3-mode` 未在 cross-mode 时同步/复位 `/etc/x3-ipv6.mode`；`prefer4` 与 `router` 模式语义冲突
- `x3-mode router` 设 `ra=server/dhcpv6=server`，但不会把 `/etc/x3-ipv6.mode`（若之前是 `prefer4`）复位为 `on`，也不会删除 `nft table bridge x3ipv6`；重启后 `S95x3-ipv6` 仍按 `prefer4` 应用 bridge forward drop（只影响桥接转发，不阻止本机 odhcpd RA，见 P2-8），造成“IPv4 优先”配置残留到 router 模式（与 `do_router` 的 IPv6 server 意图混搭）。建议 `do_router`/`do_ap` 里明确处理 `x3-ipv6` 状态或打印提示。
- `x3-mode` usage 帮助 `sed -n '2,14p' "$0"`（line 223）未包含第 15 行 `x3-mode bootcheck`（仅 `--help` 输出少一行，不影响功能）。

### [P3-9] `x3-mode` 依赖 `zone_wan`/`br_dev` 的 `uci show` 匿名 section 文本解析，对命名 section 不兼容
- 文件: `usr/sbin/x3-mode:20-26`
- `zone_wan()` 只匹配 `firewall.@zone[N].name='wan'`；`br_dev()` 只匹配 `network.@device[N].name='br-lan'`。当前 live 均为匿名 section（`@zone[1]`、`@device[0]`）→ 正常；若管理员在 LuCI/CLI 把 zone/device 改成命名 section（`config zone 'wan'` / `config device 'br_lan'`），两者都返回空：
  - `br_dev` 空 → fallback `@device[0]` 可能不是 br-lan（删错 ports，见 P2-1）；
  - `zone_wan` 空 → `do_router` 不修正 wan zone `input`（沿用可能是 `ACCEPT` 的旧值，--wan-admin 风险）；`do_wwan` 不把 `wwan` 加入 wan zone（STA 上行不被 NAT/防火墙按 wan 处理）；`do_wwan_off` 跳过清理。
- 建议统一解析：`uci show firewall | sed -n "s/^firewall\.\([^.=]*\)\.name='wan'$/\1/p"` 并在缺失时告警；`br_dev` 同理（已在 P2-1 给出）。

### [P4-8] 细项核对结论（无问题项）
- AP 模式下 `network.lan.gateway='192.168.1.1'`、`dns='192.168.1.1'`：**正常且合理**。live 实测 `/tmp/resolv.conf.d/resolv.conf.auto` 为 `# Interface lan / nameserver 192.168.1.1 / search lan`（X3 自身及 dnsmasq 上游指向光猫 192.168.1.1），`/etc/resolv.conf -> /tmp/resolv.conf` 指向 dnsmasq 的 `127.0.0.1/::1`；`default via 192.168.1.1 dev br-lan`。AP 模式下 X3 需要网关/DNS 用于 NTP（`ntpd` 在跑，live 对时正常）、LuCI 诊断与自身管理；客户端 DHCP/DNS 由光猫负责（`dhcp.lan.ignore=1` + `dnsmasq no-dhcp-interface=br-lan`），不会形成环。
- `x3-mode do_router` DNS：`network.wan.dns='192.168.1.1'` → netifd 写入 `resolv.conf.auto`；dnsmasq 上游使用 `resolv.conf.auto`（`resolvfile`），LAN 客户端经 `br-lan` 的 dnsmasq 转发到 192.168.1.1，正常。dnsmasq `nonwildcard=1` → `--bind-dynamic`，开机时 `BOOT` 未设/后由 netdev trigger 重载，实际绑定会根据 DHCP section 和动态接口；**router 模式下 dnsmasq 也会绑定到 `wan`(lan4)**，WAN 侧默认 `firewall wan input=REJECT` 拦截；但用 `--wan-admin` 把 wan input 放开后，WAN 侧（192.168.1.0/24 直连网段，符合 `--local-service` 的直连判定）可访问 dnsmasq DNS → 见 P3-6，`--wan-admin` 实际同时开放 SSH/Web/DNS，仅应调试用。
- `x3-mode do_router` 未显式设 `network.wan.metric`：默认 metric 0；`do_router` 删了 `lan.gateway/dns`，`lan` 无默认路由，不存在双默认路由；若已有 `wwan`，`do_router` 设 `wwan.metric=10` 并删 `defaultroute`，`wan`(0) < `wwan`(10)，有线优先、拔线落无线成立。
- `do_router` `firewall` 默认 `wan` zone 在 ROM 已含 `list network 'wan'`、`masq 1`、`forward DROP`、`input REJECT`，`zone_wan` 找到 `@zone[1]`，NAT 配置齐全（live 当前 AP 模式下 `wan` zone 存在）。
- `x3-offloadd` 在 `S96` 启动时 `phy1-ap0` 已存在（mono 52s 创建），`phy0-ap0` 在 mono 124s 创建；`refresh_sta()` 每 10s 重建 `ap_list`，所以 2.4G 仅延迟 ≤10s 被纳入 offload（非永久遗漏）。`x3-offloadd` 启动日志 `aps=phy1-ap0` 与 live 一致。
- `maofan-collector`（S95）独立于 x3 流程；`collector.uc` 未审（不在脚本生命周期范围），`/etc/config/maofan` collector=1、interval=5、历史 15min。
- `etc/hotplug.d/net/30-x3-flowtable` 工作正常：live fw4 `flowtable ft devices = {lan1,lan2,lan3,lan4,phy0-ap0,phy0-ap0.sta*,phy1-ap0,phy1-ap0.sta*}`、`flags offload`；每次 AP netdev add 后 15s reload fw4（boot 共 2 次：phy1 后、phy0 后），最终包含双频 AP。
- `etc/hotplug.d/iface/90-x3-ipv6` 工作正常：live `sysctl net.ipv6.conf.br-lan.accept_ra=2`、`forwarding=1`；`ip -6 route` 有 `default via fe80::1 dev br-lan`、全局 `2001:db8:1:3::/64` 与 `fd00:db8:2::/60`，X3 自身 IPv6 正常。

---

## 六、尚待补齐/外部确认
- `audit2-runtime` 已提供 `restart` 计时与 clsact/filter 观测（见 P3-7/P3-2 补充）；`SIGKILL` 分支其未实测（避免干扰并发审计），代码级结论（P3-2）已完整，不阻塞主结论。
- 构建/发布链路（`m3-x3-config-seed`、镜像打包脚本是否将 m5-rootfs 文件同步进 squashfs、公开仓 `patches/rootfs` 是否补录 `etc/config/*`/`uci-defaults`）属构建审计范围，本报告只列映射清单（P3-4）。

---

# 状态: COMPLETE

## 结论
m5-rootfs 与线上 `/rom` 字节级一致；当前设备运行态（AP 桥接）在 DHCP/RA/DNS/offload 上**未发现正在发生的断网故障**（live `/etc/config/dhcp` 有 `ignore=1`、`ra/dhcpv6=disabled`，`dnsmasq no-dhcp-interface=br-lan`，`ubus call dhcp ipv6ra` 为空，`x3-offloadd` 运行中 rc 规则正常，X3 自身 IPv6/默认路由正常）。风险集中在：**① ROM 默认配置依赖首次启动 `uci-defaults`/`S34` 兜底（dhcp/ignore、firewall flow_offloading、ra/dhcpv6 被 `15_odhcpd` 覆盖）；② `x3-mode` 的备份/恢复与 PENDING 回退在异常/断电/重启循环下不安全；③ `x3-ipv6 prefer4` 在 router/relay 模式下拦不住本机 odhcpd RA；④ `x3-offloadd` 的 rc 元数据因 init 头注释 22 行被 `rpcd` 截断而在 LuCI/`ubus rc list` 显示 disabled；⑤ `x3-wifi24` 的 `stop()` 会持久化关闭 2.4G，且 90s 延迟与 5G DFS CAC 强耦合。**

## 计数
- **P0: 0**
- **P1: 3** — P1-1（ROM dhcp 缺 `ignore=1` + ensure_bridge_ra 不兜底 ignore/dhcpv4，升级/写失败路径 X3 与光猫抢 DHCPv4）、P1-2（`x3-mode` `rm -rf /etc/config` + `tar -xf` 非原子恢复，坏备份/半解压会留下残缺 config 且 ROM 无 network/system/fstab；bootcheck 坏备份不 fallback）、P1-3（`do_router` `set -e` 半提交 + PENDING 后置 + 备份非原子覆盖 + 重启循环无限延长 5min 回退 + confirm 孤儿 sleep + `do_ap` 先删 PENDING）
- **P2: 8** — P2-1（br_dev 命名 section/`@device[0]` fallback 风险）、P2-2（x3-wifi24 `stop()` 持久化 `radio0.disabled=1`）、P2-3（x3-ipv6 apply 非原子 + on 吞错误）、P2-4（ensure_bridge_ra 失败留 staged delta + commit 告警被静默）、P2-5（ensure_bridge_ra router 判定过窄 + relay 语义）、P2-6（rpcd 前 11 行扫描 → x3-offloadd `ubus rc list`/LuCI 显示 disabled 且无 running）、P2-8（prefer4 仅 bridge forward，router/relay 模式下拦不住本机 odhcpd RA）、P2-9（odhcpd 不读 ignore；15_odhcpd 首启覆盖 ra/dhcpv6；S34 单点）
- **P3: 6** — P3-2（x3-offloadd clsact_owned/SIGKILL 残留/清理会删挂 clsact 的用户 filter/pref 200-247；normal restart 实测 0.12–0.18s 正常）、P3-3（x3-wifi24 pid/孤儿 sleep/时序）、P3-4（敏感信息与公开仓同步清单/旧 x3-offloadd.uc）、P3-6（x3-mode 备份 0644、--wan-admin 同时开 DNS、router ULA/DHCPv6 无 IPv6 上游、WAN 静态 .13）、P3-8（90s delay 与 5G DFS CAC 强耦合、delay=0 会先起 2.4G）、P3-9（zone_wan/br_dev uci show 匿名 section 解析）；原 P3-7（cleanup 48×tc 耗时）经 runtime 实测 0.12–0.18s 关闭为 P4
- **P4: 9** — P4-1（权限/CRLF/sh -n，config 755 建议收紧）、P4-2（x3-ipv6 细节 ps grep、重复 ensure_bridge_ra 3 次）、P4-3（无线/uci-defaults 与公开仓脱敏）、P4-4（firewall ROM 缺 flow_offloading）、P4-5（已核实，见各节）、P4-6（x3-offloadd init insmod 与 C 重复/日志噪声）、P4-7（cross-mode x3-ipv6.mode 未复位、usage 少一行）、P4-8（AP 模式 gateway/dns/DNS 转发/其它核对正常项）、P3-7（restart 生命周期实测汇总：空载 0.12–0.18s、35 规则时 CLI 0.45s 异步返回而 cleanup ~1.5–2s / 端到端 ~3s；procd 无并发双实例；`pidof` 瞬时多命中为 fork 未 exec 子进程，postcheck 需轮询收敛）
- 说明: P3-1 为卫生项（缺 K 链，已并入 P4 讨论），P3-5 已升级并入 P2-9；"核实-正常项" 不计入缺陷。

## Top 5
1. **P1-2** `x3-mode` 恢复在 `rm -rf /etc/config` 后才解压且 `tar -tf` 不验完整；备份截断/解压失败即留下无 `network/system/fstab` 的残缺 config（ROM 里本就没有这些文件），需改临时目录解压+校验+原子替换。
2. **P2-6** `x3-offloadd` init 头注释 22 行把 `START=96` 挤到第 19 行，超出 `rpcd` `rc list` 只扫前 11 行/`fgets(0xff)` 的解析上限 → 线上 `ubus call rc list` 误报它为 `{"enabled": false}` 且无 running，LuCI/任何服务管理工具显示未启用；把 START/STOP/USE_PROCD 移前 3 行即修复。
3. **P2-8** `x3-ipv6 prefer4` 只在 bridge `forward` 链丢 RA/RS/DHCPv6（已用内核 `br_forward.c`/`nft_chain_filter.c`/`odhcpd router.c` 源码证实）：AP 模式下有效是靠 `ensure_bridge_ra` 先把本机 odhcpd ra/dhcpv6 关掉；router 模式（有 `network.wan`）或 `ra=relay` 时本机 odhcpd 的 RA 走 `NF_BR_LOCAL_OUT`，`prefer4` 完全拦不住。
4. **P2-9 / P1-1** 首次启动 `15_odhcpd` 因 ROM 缺 `config odhcpd` 段会把 `ra/dhcpv6=server` 写回（且 odhcpd 2026.11 不读 `dhcp.lan.ignore`）；仅靠 `S34x3-bridge-ra` 在 `S35odhcpd` 前把 ra/dhcpv6 改回 disabled（当前 live 实测成立）；ROM `etc/config/dhcp` 还缺 `ignore '1'`，升级/写失败时 dnsmasq 会在 LAN 开 DHCPv4 与光猫抢。建议 ROM 直接带 `config odhcpd` 段 + `ignore='1'` + `ra/dhcpv6=disabled`。
5. **P1-3 / P2-2** `x3-mode` `set -e` 下 `PENDING` 在 `uci commit` 之后才创建（中途失败=已改配置但无自动回退），`PENDING` 无绝对 deadline（<5min 反复断电/重启可无限延长回退），`do_ap` 先 `rm PENDING` 再恢复；另 `x3-wifi24 stop()` 会把 `wireless.radio0.disabled='1'` 写进 flash（停服务/重启服务即关 2.4G，若再 disable 服务则重启也不恢复）。

## 已检查正常项（摘要，详见正文）
- 12 个 x3 相关脚本 `sh -n` 全过、无 CRLF、无 `x3-perf/x3-bench/x3-offloadd.uc` 残留、`/root` 无备份/PENDING、`etc/rc.d` 相对软链无断链、`S*` 顺序无冲突（`S34x3-bridge-ra` 早于 `S35odhcpd`；`S99x3-mode` 最后且 `boot()` 正确调用 `x3-mode bootcheck`——开机回退链路成立，不在 rc.local）。
- 当前 live AP 态：`/etc/config/dhcp` overlay 有 `ignore=1`、`ra/dhcpv6=disabled`、`dnsmasq no-dhcp-interface=br-lan`、`odhcpd ipv6ra={}`；`br-lan=192.168.1.13/24`、gw/dns=192.168.1.1（AP 模式正常）；`accept_ra=2` 热插拔生效；`flowtable ft` 含双频 AP；`x3-offloadd` 正常跑且 2.4G 出现后 ≤10s 经 `refresh_sta` 纳入；`m5-rootfs` 与 live `/rom` 一致；公开仓 `patches/rootfs/` 10 个脚本与 m5-rootfs 一致且已脱敏。
- `x3-offloadd` 源码/二进制/公开仓 C 源码三方 sha 对应一致（`70c73e95…` / `/tmp/m3k/x3-offloadd.strip.final` / `x3-offloadd.c` 与 public 一致）；`tc qdisc del clsact` 不影响 root qdisc 及 root filter（netns 实测）；`nft -c -f -` 实测单批 `destroy table bridge x3ipv6` + 建表语法在设备 nft 1.1.7 可行（修复方案可落地）。
- audit2-runtime 已提供空载 `restart`（0.12–0.18s）与 **35 规则负载 `restart`**（CLI 0.45s 异步返回、cleanup ~1.5–2s、端到端恢复 ~3s、procd 串行无并发双实例、`pidof` 因 fork 未 exec 子进程瞬时误报 2）实测并同步进本报告 P3-7/P3-2；SIGKILL 分支其未实测（避免干扰并发审计），P3-2 的 SIGKILL 结论仍为源码级分析（`clsact_owned` 不持久化→clsact 残留为空、后续 stop 不删）。

