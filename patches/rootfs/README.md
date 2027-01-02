# patches/rootfs/ — 当前 rootfs 自定义文件清单（M6 #5）

下表给出本目录文件与目标 rootfs 路径（`/usr/sbin`、`/etc/init.d` 等）的一一对应。全部来自当前 `out/build/`（M6 #5）。

| 本目录文件 | 目标路径（rootfs 内） | 说明 |
|---|---|---|
| `x3-offloadd.c` | `/usr/sbin/x3-offloadd`（由本文件编译） | **v6.6** C 守护源码（66,401B，`621b4030…`）；`arm-openwrt-linux-muslgnueabi-gcc -Os -static -Wall -Wextra` + `strip`（103,560B `1898d5b1…`）。专属 `handle 0x100..0x12f` 只操作自有规则、grace/dump-fail 两遍合并（fresh 优先、与 `iw` 顺序无关）、冲突 pref 识别跳过（含目标 tc `Invalid argument`/`does not match`，无 qdisc 除外；20s 跳过+1s 换 pref、全占 10s 退避）、`--help`/`--version` 锁前、fd 安全 `run_capture`、cleanup 在自建 clsact 时先执行 `tc qdisc del`、仅删自建/自有规则 |
| `x3-offloadd.init` | `/etc/init.d/x3-offloadd` | procd 守护服务；START=96/STOP=10，respawn retry=0（`a55ef025…`） |
| `x3-offloadd.conf` | `/etc/x3-offloadd.conf` | 守护配置 7 项（`min_tcp=1 min_udp=1 single=1 collapse_mbps=120 collapse_secs=3 cooldown_secs=60 diag=0`，`748f17fe…`）；`collapse_mbps` 允许 10..179 |
| `x3-ipv6` | `/usr/sbin/x3-ipv6` | IPv6 模式开关（on/prefer4/bridge-ra；`nft destroy` 单批、router prefer4 幂等关 RA+按本次前值回滚（双故障保留 RA_SAVE）、on 失败保留 RA_SAVE、`enter` 失败清理本次新建 RA_SAVE、AP 兜底 `ignore=1`、status 含 rules/topo，`502ef7c5…`） |
| `x3-ipv6.init` | `/etc/init.d/x3-ipv6` | 开机应用 IPv6 模式：**START=34**（先于 odhcpd S35）、STOP=10；`stop()/shutdown()` 只拆 nft 表、**不改持久化 `/etc/x3-ipv6.mode`**（`db382c3f…`） |
| `x3-mode` | `/usr/sbin/x3-mode` | AP↔路由/wwan 管理：逐文件同目录原子恢复（不 mv/rmdir `/etc/config` 目录，避免 overlayfs 白化；目录白化/缺配置可重建默认 AP；恢复锁超时不裸奔）、PENDING 3 行 `nonce/seen/boot_id`、bootcheck 拿锁复查、`boot_id` per-boot 去重、timer pidfile 用 `$!`、`seen>=2` 守卫（窗口内 `confirm` 可取消，二次重启立即回退）、失败清 uci delta、默认 AP 失败不删 PENDING 不重启、router 切模式写 `mode=on` 清 RA_SAVE、`zone_wan` 支持匿名/命名（`e2cbfd3e…`） |
| `x3-mode.init` | `/etc/init.d/x3-mode` | S99/K99；`boot()` 调 `/usr/sbin/x3-mode bootcheck` |
| `x3-wifi24.init` | `/etc/init.d/x3-wifi24` | 2.4G 延迟启动：**仅 uci RAM delta（不写 flash）**，到点清 delta 并 `wifi up radio0`；`stop()` 清 delta（`115240a0…`） |
| `x3-bridge-ra.init` | `/etc/init.d/x3-bridge-ra` | S34：odhcpd 启动前关闭本机 RA/DHCPv6 去竞争 |
| `dhcp.config` | `/etc/config/dhcp` | ROM 默认：lan `ignore=1`、`ra/dhcpv6=disabled`、`config odhcpd` 段含 `piodir`/`hostsdir`（首启 `15_odhcpd` 零写入；`10867228…`） |
| `firewall.config` | `/etc/config/firewall` | ROM 默认：`flow_offloading=1`、`flow_offloading_hw=1`（`82ee08ad…`） |
| `80-x3-ipv6.conf` | `/etc/sysctl.d/80-x3-ipv6.conf` | `net.ipv6.conf.br-lan.accept_ra=2` 等 |
| `90-x3-ipv6.hotplug` | `/etc/hotplug.d/iface/90-x3-ipv6` | lan 接口重配后保证 `accept_ra=2` |
| `30-x3-flowtable.hotplug` | `/etc/hotplug.d/net/30-x3-flowtable` | 主 AP（`phy*-ap[0-9]*`，排除 `.sta*`）出现后 15s 防抖 reload fw4 以纳入 flowtable devices（`80d6a291…`） |
| `x3-ipv6.mode` | `/etc/x3-ipv6.mode` | 默认内容 `on` |
| `x3-wifi24.delay` | `/etc/x3-wifi24.delay` | 默认延迟秒数 `90` |
| `x3-offloadd.uc` | `（不安装；历史参考）` | M3j 时期 ucode 守护历史参考版本，已由 C 守护取代，勿当现行版本使用 |

开机启用链接（`/etc/rc.d`）：`S96x3-offloadd`/`K10x3-offloadd`、**`S34x3-ipv6`/`K10x3-ipv6`**、`S99x3-mode`/`K99x3-mode`、`S10x3-wifi24`/`K98x3-wifi24`、`S34x3-bridge-ra`/`K99x3-bridge-ra`。`S34x3-bridge-ra` 与 `S34x3-ipv6` 均先于 `S35odhcpd`。

> rootfs 还需覆盖 `etc/init.d/wpad`（AP + STA 双启；见 `patches/openwrt/wifi-ap-only/`）与 `lib/netifd/wireless/mac80211.sh`（`supplicant.setup` 守卫）；`etc/uci-defaults/99_x3_setup`、`90-x3-wed`、`15_odhcpd`、`99_x3_setup` 等见 `patches/openwrt/m3-x3-fork-changes.patch`。完整构建清单见 `docs/BACKUP.md §3`。
