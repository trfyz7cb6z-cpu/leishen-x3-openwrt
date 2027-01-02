# M3h 运行态与端到端功能 独立审核（live device）

- 审核人：audit-m3h-runtime（独立；不改代码/镜像；SSH 只读 + 验收式测试：postcheck、NAT 探测、device_save、900 iperf3 + tc；设备侧除下面的测试外无写入）
- 时间：2027-01-01 03:54–04:3x（Asia/Shanghai）= 2026-12-31 19:54–20:3x UTC（设备时钟为 UTC）
- 设备：FiberHome SR3101FA（Leishen X3，EN7523 + 2×MT7916），**M3h**（B 槽运行）
  - `root=/dev/mtdblock9 ro`、`bootflag=1`、`tclinux_info` B = `0x453ab0,0x6d5c,0x44c9de,0xcc,0x5cf64a`
  - kernel `6.18.64 #26 SMP Wed Dec 30 16:00:57 2026`（M3f 同一 Image；`/proc/version`）；rootfs 937 文件
  - `/usr/lib/ucode/socket.so` 71,456 B sha256 `13f93bd893ecbc5237d729322341ebb6c32450652ad4be39255bed0e448739ac`
  - `/etc/sysctl.d/80-x3-ipv6.conf` sha256 `1f4b269c690c004f1dc808e1fdd5e67def999b86e8deb4c596a45521673ab495`
- 连接方式：`ssh -i /tmp/x3_ssh_key root@192.168.1.13`（从 192.168.1.15）；测试平板 adb `TABLET-SERIAL`（审核开始时 `adb devices` 为空，19:5x UTC 重新出现在 2.4G；为 900 测试临时切 5G，测后切回 2.4G，见 §3/§8）
- 方法：`/proc`、sysfs、`ubus`、`iw`、`nft`、`tc`、`logread`、`dmesg`、`/sys/kernel/debug/ppe/{flows,regs,whnat}`（**只读这三个**）、`/sys/kernel/debug/pstore`（不存在）、host 侧 `curl -6`、adb、iperf3、`x3_flash.py postcheck`。**未读 `ppe/{bind,entries,raw}`**（除复现 P0 的那一次，见 R-P0-1）。
- 约束/限制（如实）：
  - 审核期间设备发生 **2 次重启**（19:56:26、19:58:41 UTC）——均为 **P0-1 的实战复现**（不是自发重启、不是电源/用户操作）：重启①=audit-m3h-gaps 的 `head -c 800 /sys/kernel/debug/ppe/bind`，重启②=本审核的 `head -20 /sys/kernel/debug/ppe/entries`。重启后全部关键项已重新核验；最终态以 19:58:41 启动的这次 boot（至 20:26 UTC 未再重启）为准。
  - 未做：router 模式、`x3-mode wwan`、上行/2.4G 吞吐、IPv6 吞吐、UI 人眼点击（`device_save` 用 ubus 直调 rpcd 验证）、stock A 的 1.14 在线 UI（不可达，见 R-P3-5）、"空闲>60s 再续传"（代码审核 P1-2 的老化重绑问题，本轮 20s 连续测试未覆盖）。
  - 平板：审核开始不在线；重新出现时为 2.4G（MAC `02:02:02:fe:ef:f2`，IP 192.168.1.183）。为跑标准 900 测试把它临时接到 `X3_5G`（2401 Mbps，MAC `02:aa:bb:cc:dd:ee`，IP 192.168.1.143），测后已切回 `X3`（2.4G，192.168.1.183）。IPv6 排查时临时删过它路由表里的 X3 默认路由，已通过重连恢复（现仅光猫默认；X3 的 RA 默认路由会在后续 RA 重新加入）。
  - 测试残留已清：tc 规则/qdisc 删除并 `rmmod`（mods=0）、NAT 探测无 nft 残留、`device_save` 测试记录删除且 `/etc/config/maofan` 逐字节恢复（sha `069bf737…` 与测试前一致）、平板已复原、host `/tmp` 草稿已删。

---

## 0. 结论摘要

| 级别 | 数量 | 条目 |
|---|---|---|
| **P0** | 1 | `cat/head /sys/kernel/debug/ppe/{entries,bind,raw}` → data abort → panic → 重启（**本轮复现 2 次**；任何 head/wc 都不能规避） |
| **P1** | 1 | IPv6 转发在 M3h 上**没有硬件卸载路径**：16 条 IPv6 5T 流全部 `hash=ffff`（pending 未绑定）；经 X3 的 IPv6 转发只能走 CPU（运行态证据；根因=代码审核 P1-1：76B IPv6 条目装不进 64B 槽） |
| **P2** | 4 | ① M3h 后 X3 向 LAN 通告 2408 GUA 前缀+默认路由 → 客户端会把 X3 当 IPv6 默认网关（多一跳且 CPU；文档未提）；② 控制台"硬件加速"取自 fw4 配置而非实际命中（`hw_flows=false`；无 tc 规则时 5G 下行实测 **414 Mbps** CPU）；③ VFP 版 `maofan-stun` 仍留在 rootfs → 每次 NAT 探测 2 次 SIGILL + 临时 nft 规则加/删（结果正确、无残留）；④ 验收覆盖缺口：M3h 验收未重跑 900（**本轮补测：稳态 941–942 ≥900 ✓**）、`postcheck 41/41` 不含 M3h 新项（socket.so/accept_ra/GUA/NAT） |
| **P3** | 6 | 首启 tc 模块残留（refcount 0，重启后消失）；`PPE0 SRAM size mismatch` 每次 setup 一条 dev_err；odhcpd 启动瞬时 `ra_lifetime=0` 警告；`eeprom load fail, use default bin`（已知）；`192.168.1.14` 当前不可达（A 槽未运行，A 槽完好改由 mtd hash 证明）；平板 IPv6 上公网失败（经 X3 与经光猫均失败 → 环境/光猫侧，非 X3） |

**一句话**：M3h 的控制台修复（IPv6/公网 IPv4/NAT 类型/设备名）与 900 下行在本轮实测全部成立、`postcheck 41/41`；真正需要修的运行态问题是 fork 的 `ppe/{entries,bind,raw}` 一读就重启（P0），以及"IPv6 无硬件卸载 + X3 变成客户端 IPv6 默认网关"应在文档/控制台如实体现（P1/P2）。

---

## 1. 发现表

| ID | 级别 | 问题 | 证据（本轮实测） | 建议修复 / 验证 |
|---|---|---|---|---|
| **R-P0-1** | **P0** | **读取 `/sys/kernel/debug/ppe/entries`、`bind` 或 `raw` 会立刻让设备 data abort → panic → 重启**（`head`/`wc` 无法规避） | ① **重启①19:56:26 UTC**：audit-m3h-gaps 在 ~19:55:55–19:56:05 UTC 发出 `ls /sys/kernel/debug/ppe/; cat ppe/flows \| head -40; head -c 800 /sys/kernel/debug/ppe/bind; …`，**无输出、ssh 挂死**；设备 19:56:26 重启（此前 uptime 14 min；`/proc/stat btime=1798746986`；19:57:35 uptime 1 min）。② **重启②19:58:41 UTC**：本审核 19:58:26 UTC 执行 `head -20 /sys/kernel/debug/ppe/entries`（同批 `flows`/`regs` 已正常返回），命令挂 10 min；boot=20:12:39−838 s=19:58:41；20:26:13 uptime 1652 s 仍为该 boot。③ 机制（与代码审核 P0-1 一致）：内置 vmlinux DWARF 实测 `sizeof(struct airoha_foe_entry)=80`（`airoha_foe_ipv6=76`；`words=64`、`data=64`）而 `PPE_ENTRY_SIZE=64`（`airoha_eth.h:209`）；`airoha_ppe_foe_read_entry_locked()` 按 `sizeof(*entry)` 从 64B 步长槽 `memcpy` 80B；`entries/bind/raw` 的 `show()` 循环 `i=0..0x7fff` 且**不检查 `seq_has_overflowed()`**（`head -1` 也会走完整循环）→ slot `0x7fff` 读 `0x83ffffc0..0x84000010`，跨入 `npu-binary@84000000`（dmesg：`OF: reserved mem: 0x84000000..0x843fffff (4096 KiB) nomap non-reusable npu-binary@84000000`）→ 持 `spin_lock_bh` 的 data abort；设备 `panic_on_oops=1`、`panic=3`（本轮读取）；无 pstore（`/sys/fs/pstore` 不存在），重启后 dmesg 干净（`Unable to handle`=0、oops=0），故**旧 boot 的 oops 不可见**。④ 影响：每次重启 WiFi/LAN 中断约 50–70 s（SSH 约 55 s 后可用，hostapd 重新关联、在线客户端掉线）；任何管理员/脚本执行这个"看 PPE 表"的常规命令都会把路由器重启。 | ① 代码：`static_assert(sizeof(struct airoha_foe_entry)==PPE_ENTRY_SIZE)`；把结构体做成 64B（或 `read_entry_locked` 改 `memset+memcpy(entry,hwe,PPE_ENTRY_SIZE)`）；`entries/bind/raw` 只遍历合法范围（或 7523 干脆不建这三个文件），并跳过 0x7fff；show() 内检查 `seq_has_overflowed()` 提前退出。② 文档/验收：修复前明确"**禁止读取 ppe/bind、entries、raw**（flows/regs/whnat 安全）"；验收加一条 `cat ppe/entries` 后 `uptime` 不归零的回归。③ 已记录的两个复现命令作为修复验证用例。与 `audit_m3h_code.md` P0-1 完全一致（本审核提供 2 次实机复现与时间线）。 |
| **R-P1-1** | **P1** | **IPv6 转发没有硬件卸载路径（M3f 64B 表限制），经 X3 的 IPv6 流量只能走 CPU；运行态已确认** | ① 19:58:26 UTC（重启①后 uptime 2 min，`offload_setup_done=1`）：`/sys/kernel/debug/ppe/flows` **16 条全部**为 `IPv6 5T ... hash=ffff ... ib1=6b000000`；`regs: flows=16`。`ib1=6b000000` 的 BND 只是 `airoha_ppe_foe_entry_prepare()` 写入的初值，`hash=ffff` 表示从未提交（pending）。示例：`cookie=c801de94 hash=ffff BND IPv6 5T flow_type=0 orig=2001:db8:8728:46e0:0020:...:0075:8529->2001:db8:1:2::1 ib1=6b000000 ib2=00000260 data=007f3000 fp=3 fqos=1 fast=0 nbq=0 ch=6 qid=0`；反向 `ib2=00000224 fp=1 … nbq=4`。② 同一批流在 19:55:40 UTC（重启前）仅 2 条：一条 `hash=ffff`，另一条 `hash=76f7`（0x4000..0x7fff = DDR hash 区槽，不是硬件 IPv6 查表槽）→ 即使绑定也不会命中。③ `/proc/net/nf_conntrack` 中 `[HW_OFFLOAD]`=0、`[OFFLOAD]`=0；snapshot `features.offload.hw_flows=false`。④ 这些流由 fw4 的 `flowtable ft`（`devices=lan1..4,phy0-ap0,phy1-ap0`，`flags offload`）在 forward 链 `meta l4proto { tcp, udp } flow add @ft` 创建，经 WED/WiFi 入口到达驱动（这解释了 `offload_setup_done=1` 在 boot+76.8 s/136.8 s 被触发）；IPv4 因为 AP 桥接是 L2 桥接、不经过 forward 链，所以平时 `flows` 里只有 IPv6。⑤ 根因（`audit_m3h_code.md` P1-1）：EN7523 IPv6 条目 76B > 64B 槽（DMAC/SMAC/PPPoE 在 offset 64..79 被截断）；ht0 槽 V 只对 IPv4 HNAPT 重算；`hw_to_sw_idx` 接受 0x200..0x3fff/0x7fff；HW IPv6 5T 查表槽与 IPv4 ht0 不同。 | ① 文档明确："M3f/M3h 硬件 offload = **仅 IPv4 5T（且需 tc/nft 卸载触发）**；IPv6 5T/3T、L2B、DSLITE、3T 流走 CPU"。② 代码：`flow_offload_replace` 在 `PPE_ENTRY_SIZE==64 && addr_type != IPV4` 时返回 `-EOPNOTSUPP`（不再"假绑定"与截断写入）；`hw_to_sw_idx` 拒绝 0x200..0x3fff/0x7fff；`flows` 对 `hash==0xffff` 打印 `PENDING` 而非 `BND`。③ 若要 IPv6 卸载：先定义 64B 的 IPv6 条目布局并另解 IPv6 查表槽（stock 64B 表内确有活跃 IPv6 条目，见代码审核）；再做 tc/nft IPv6 规则 + `irq`/`flows` 命中验证。④ 运行态验证口径：IPv6 流出现后 `hw_flows` 应仍为 false（当前现状）。 |
| **R-P2-1** | **P2** | **M3h 之后 X3 会向 LAN 通告 2408 GUA 前缀 + 默认路由 → 客户端把 X3 当作 IPv6 默认网关（多一跳，且经 X3 的 IPv6 转发只能 CPU）；文档只说"X3 取得 GUA、控制台显示"，未提这一行为变化** | ① `dhcp.lan.ra='server'`（odhcpd 在 br-lan 发 RA）；`/tmp/odhcpd-piodir/odhcpd.pio.br-lan` = `{"slaac":[{"prefix":"fd00:db8:1::","length":64},{"prefix":"2001:db8:1:2::","length":64}]}`（M3h 后含 2408 前缀，此前只有 ULA）。② 平板（2.4G，重连前）路由表 1015 有**两条 default**：`via fe80::f211:22ff:fe33:4450`（X3，expires 2625s）与 `via fe80::1`（光猫，1725s）；`ip -6 route get 2001:db8:8::1` → **via fe80::f211…（X3）**，src=平板临时 GUA。③ host 默认路由 4 个 nexthop：fe80::1 ×2 + fe80::f211:22ff:fe33:4450（X3）×2（`route get` 选 fe80::1，故 host 实际走光猫）。④ 19:58:26 的 16 条 IPv6 流（src=某客户端隐私 GUA `2001:db8:9::108`，20:12 快照中已离线）即经 X3 的 IPv6 TCP 流。⑤ odhcpd 在 19:59:36（GUA 到达前）打印 `A default route is present but there is no public prefix on lan thus we announce no default route by setting ra_lifetime to 0!`；GUA 到达后 piofile 更新、默认路由/前缀正常宣告（平板/host 均收到）。 | ① 文档（M3_acceptance §20 / RE_X3 §14 / out 说明）补一句："accept_ra=2 后 X3 自身取得 GUA 并（因 odhcpd ra=server）把 2408 前缀与默认路由一起发给 LAN，客户端可能把 X3 选为 IPv6 默认网关；经 X3 转发的 IPv6 无硬件卸载（见 R-P1-1），是 CPU 转发；如不希望客户端绕行 X3，可在 odhcpd/`dhcp.lan` 关闭 RA 默认路由或前缀宣告（或仅保留 X3 自身 accept_ra）"。② 若产品目标是"旁路由只是显示 IPv6、客户端 IPv6 直走光猫"，建议实测 `ra=disabled`/`ra_default` 组合后的客户端行为；③ 加验收项：`ip -6 route get` on 客户端 / `ip -6 route` 是否出现 X3 nexthop，并记录期望。 |
| **R-P2-2** | **P2** | **控制台"硬件加速"名不副实：徽标取自 fw4 `flow_offloading_hw=1` 配置，不是实际命中；AP 桥接下普通 IPv4 转发是 CPU（本轮实测 414 Mbps），900 只在"手工逐连接 tc-flower 规则"下成立** | ① snapshot：`"offload": {"enabled": true, "mode": "hw", "label": "硬件加速", "hw_flows": false}`；主题 `www/luci-static/resources/maofan/dashboard.js:3479`：`hasBypassAccel = offFeat.mode === 'hw' \|\| offFeat.mode === 'sfe' \|\| !!offFeat.hw_flows` → 只看 `mode` 即认为已加速。`mode=hw` 来源=`firewall.@defaults[0].flow_offloading_hw='1'`（`snapshot.uc` `collect_features()`）；`hw_flows` 才是 conntrack 是否出现 `[HW_OFFLOAD]`（实际命中）。② 运行时：`/proc/net/nf_conntrack` 的 `[HW_OFFLOAD]` 恒 0；`nft list flowtables` 的 ft 只有 `devices=…, flags offload`，无命中计数可见；`flows` 在无 tc 规则时仅 IPv6 pending（见 R-P1-1）。③ 同条件 5G 下行（平板 5G HE160 2401 Mbps，iperf3 -R 20 s）**不加 tc 规则：414 Mbps**（每 2 s：325/403/404/414/453/433/468/431/402/407；重传 2040）。④ 加标准 tc-flower 规则后才到 941–942（§3）。 | ① 控制台：`hw_flows=false` 时不要显示"硬件加速已启用"；可显示"加速：未命中/仅配置开启"或直接以 `hw_flows` 为准（`mode` 仅作"配置"）。② 文档写清：AP/旁路由下 IPv4 转发是 L2 桥接，fw4 flowtable 不参与；"900"需要手工 `tc filter … flower …`（含 MAC 匹配、逐连接、`skip_sw`）——`benchmark.md §11` 的规则文本已含 MAC 匹配，但最好把"为什么必须含 MAC / 为什么必须逐连接"写在同一处。③ 不要再把"控制台显示硬件加速"当作 900 的证据；应同时看 `hw_flows` 或 `ppe/flows` 的 `hash=<V> BND IPv4 5T`。 |
| **R-P2-3** | **P2** | **VFP/NEON 版 `/usr/libexec/maofan-stun` 仍在 rootfs：每次 NAT 探测先跑它 2 次（`-V` + 正式探测）都 SIGILL，再回退 ucode；且 `run_native_stun` 在其返回前会临时加/删 `maofan-stun-tmp` nft 规则** | ① `/usr/libexec/maofan-stun -V` → `Illegal instruction`，rc=132（本轮直接执行验证）；dmesg 无 trap/oops（静默）。② `ucode -e 'require("socket")'` → 正常（`socket_okobject`），回退链路可用。③ `ubus call maofan nat_start` → 12 s 内完成；`/tmp/maofan-nat.json`：`type=full-cone`、`public_ip=203.0.113.103`、`public_port=57351`、`method=ucode-stun`、`resolved_ip=1.15.12.228`、`server=stun6.gou.fan`；`/tmp/maofan-nat.log` 同内容；`nft list ruleset \| grep maofan-stun-tmp`=0（无残留）。④ 代码（`usr/share/maofan/stun.uc`）：`has_bin=fs.access(STUN_BIN,'x')` → 先 `probe_via_binary()`；`run_native_stun()` 在 `!bin_has_pinhole && !is_public4(wan_ip)` 时先 `add_stun_nft_pinhole(wan_dev, wan_ip, null)`（`udp dport 1024-65535` 临时放行）再执行二进制、随后删除；二进制无输出 → `probe_via_ucode()`。⑤ 与 `audit_m3h_code.md` P2-3 一致：功能可用，但每次探测多 2 次崩溃 exec + 临时 nft 加删，语义混乱。 | 做法同代码审核：删除或改名 `maofan-stun`（如 `maofan-stun.vfp-disabled`）→ `has_bin=false` → 直接 `probe_via_ucode()`，不再有 SIGILL 与临时 pinhole；`if (!has_bin && !sock)` 不会触发（socket.so 在）。验证：`nat_start` 后 `dmesg`/`logread` 无异常、`nft list ruleset \| grep maofan-stun-tmp` 为空、结果仍 `full-cone`、探测耗时下降。 |
| **R-P2-4** | **P2** | **验收覆盖缺口：M3h 交付时未重跑 900（平板不在线）；`postcheck 41/41` 的 41 项不含任何 M3h 新特性（socket.so / accept_ra / GUA / NAT / 设备名），单凭 41/41 不能证明 M3h 控制台修复生效** | ① `M3_acceptance §20` 自述"刷完时 adb 平板不在线 → 未重跑 900"；本轮平板重新出现后补测（§3）：稳态 **941/942 Mbps**（≥900 ✓），20 s 平均 787（前 ~8 s 爬坡），tc 规则触发 `hash=000c BND IPv4 5T`。② `x3_flash.py postcheck` 的 41 项止于 M3e（wpa_supplicant/x3-mode/guest/kv…）；M3h 的 IPv6/NAT 验收是手工读（`M3_acceptance §20` 也这么写）。③ 另外 `postcheck` 默认 `--tclinux` 仍是 M2 值（不显式传参必 FAIL 一项）——代码审核 P2-8。 | ① 把 900 补测结果写进 `M3_acceptance §20` / `benchmark.md`（本报告 §3 可直接引用）。② `postcheck` 增加 M3h 项（只读、安全）：`test -f /usr/lib/ucode/socket.so`、`ucode -e 'require("socket")'`、`accept_ra==2`、`ip -6 addr show br-lan \| grep -q '2001:db8:'`、`cat /tmp/maofan-nat.json \| grep -q '"type": "full-cone"'`、`grep -q 'ucode-stun'`；默认 tclinux 改为当前 M3h 值或从 `out/` 读取。③ 验收清单里把"900 稳态 + tc 规则 + flows 绑定"作为 M3h 的必跑项（本报告 §3 的命令可复用）。 |
| **R-P3-1** | P3 | **M3h 首启（19:40:45 启动的那次 boot）后 tc 三模块已在 `lsmod`**（refcount 0，qdisc/filter 已清）：`M3_acceptance §20` 写"无 tc 残留（测试后已清）"只对规则成立，模块未卸 | 19:55:03 UTC：`lsmod \| grep -E 'act_mirred\|cls_flower\|sch_ingress'` → `act_mirred 16384 0`、`cls_flower 49152 0`、`sch_ingress 12288 0`；同时 `tc qdisc show dev eth0` 只有 mq+fq_codel、`tc filter show dev eth0 ingress` 为空（无 clsact）。rootfs 无自动加载引用：`etc/modules.d/` 无三模块、`etc/rc.local` 空、`usr/share/maofan`/`usr/libexec` 无 tc 调用。重启②后（19:58:41 boot）`lsmod` 三模块=0；本轮测试加载后已 `rmmod`（20:20:09，mods=0）。 | 验收里加 `rmmod cls_flower act_mirred sch_ingress`（或注明"模块可留、重启即清"）；或把"M3h 首启无 tc 残留"改成"无 tc 规则/qdisc；三模块曾被加载（refcount 0）"。 |
| **R-P3-2** | P3 | 每次 PPE offload setup 打印一条 `dev_err`：`EN7523 PPE0 SRAM size mismatch: wrote 7, read 6, TB_CFG=e670fffc`（随后被 `0xef403fb4` 覆盖，最终值正确）；排障时易误判为故障 | 两次 boot 的 dmesg 均在 `PPE offload setup completed successfully` 之前出现该行（boot1 76.7 s、boot2 136.7 s）；最终 `regs: TB_CFG=ef403fb4`、`FLOW_CFG=06bbf7c0`、`GLO_CFG=00038743`、`TB_BASE=83f00000`、`TB_USED=0`。与代码审核 P2-5/P3-2 一致。 | `hw_init` 对 7523 跳过 80B 的 TB_CFG rmw 与读回检查（或把 64B 写入提前）；改日志措辞（`NPU not attached` 同样误导）。 |
| **R-P3-3** | P3 | 每次启动 odhcpd 有一条 `daemon.warn`：`A default route is present but there is no public prefix on lan thus we announce no default route by setting ra_lifetime to 0!`（19:59:36，GUA 到达前的瞬时状态；随后 piofile 更新为含 2408 前缀并正常宣告） | `logread` 时间线：19:59:36 该 warn + `rfc9096: br-lan: piofile updated`；`/tmp/odhcpd-piodir/odhcpd.pio.br-lan` 含 `2001:db8:1:2::/64`；host/平板均收到 X3 的默认路由（见 R-P2-1）。 | 可忽略；若做验收脚本，不要把该 warn 当失败；如需消掉，可在 GUA 就绪后再起 odhcpd/调整 `ra` 配置。 |
| **R-P3-4** | P3 | `dmesg`: `mt7915e 0000:01:00.0: eeprom load fail, use default bin`（已知/预期：无 per-board EEPROM，用 rootfs 的 `mt7916_eeprom.bin` 默认 bin；M2/M3 相同） | boot dmesg 1 条；AP 正常起（2.4G/5G，MAC 正确 `f0:11:22:33:44:60/.38`）；`iw dev` 正常。见 `audit_4_addendum7.md`。 | 无需修；文档/验收已知项。 |
| **R-P3-5** | P3 | **`192.168.1.14`（stock A）当前不可达**：与任务前提"stock A 在 1.14 可达"不符；原因是当前 X3 运行在 B 槽（同一台设备 A/B 互斥，A 槽原厂只在 `flag=A` 时启动并占 1.14）。A 槽完好性改由 mtd 哈希证明（OK） | host：`curl http://192.168.1.14/` → `http=000`（3.06 s 超时）；`ip neigh` → `192.168.1.14 … FAILED`。X3：`ping -c2 192.168.1.14` → 100% loss；`ip neigh show 192.168.1.14` → `INCOMPLETE`。A 槽哈希（只读）：`/dev/mtd3ro`=`e4df7f7d58bc61729ee345910af2473dd82fef1b6596576a2f59f62ed12eaf66`（= stock `SHA_KERNELA`）、`/dev/mtd6ro`=`f9891045787195ce40c64cec4efcfa2e5465864e2af3c10a04a1b1ad78526a08`（= stock `SHA_ROOTFSA`）✓；`flagA/flagB`=`40e51ca7…`（B）✓。`postcheck --mode openwrt` 代码不访问 1.14（只有 `--mode stock/auto` 才走 telnet 后门），本次 41/41 与此无关。 | 报告/验收措辞改为"A 槽完好性 = mtd3ro/mtd6ro 哈希与 stock 一致；1.14 仅在恢复 A 槽后可达"；若要现场验证 stock UI，需临时 rollback（不属本次范围）。 |
| **R-P3-6** | P3（观察，非 X3 缺陷） | **平板 IPv6 上不了公网**（IPv4 正常；LAN 内 IPv6 可达）：经 X3 与经光猫两条默认路由都失败 → 非 X3 转发问题，倾向光猫 IPv6 LAN 策略/客户端，建议另查 | 平板（2.4G，GUA `2001:db8:…:2001:db8:9::108` + 临时 `…:2001:db8:9::108`）：`ping6 2001:db8:8::1` 100% loss（默认经 X3 时）；**手动删掉 X3 默认路由（仅留 `via fe80::1`）后仍 100% loss**；`curl -6 http://[2001:db8:8::1]/` 超时；`curl -6 https://www.qq.com` 解析失败；`ping6 fe80::1`（光猫 link-local）失败；但 `ping6` X3 GUA、host GUA/ULA、另一客户端 GUA 均通；IPv4 `ping 192.168.1.1` / `223.5.5.5`、`curl -4 https://www.qq.com`（http=501）正常。对照：X3 自身 `ping6 2001:db8:8::1` 2/2（37.6 ms）、`ping6 fe80::1%br-lan` 2/2（0.9 ms）；host `curl -6` 正常（http 501/404，remote 2001:db8:8756:f50:2002::13 / 2001:db8:8::1）。 | 不归 M3h；建议另查光猫（IPv6 防火墙/ND/前缀策略）或平板 IPv6 配置；可在验收里注明"客户端 GUA 获取正常；客户端 IPv6 上公网未在本轮确认（平板经 X3、经光猫均不通；host 与 X3 通）"。 |
| **R-P3-7** | P3（说明） | `device_save` 保存会经 `uci commit` 规范化 `/etc/config/maofan`：丢掉 3 个空 option（`brand_title ''`、`rate_device ''`、`wallpaper_url ''`）并重排（语义等价）；本审核测后已把文件逐字节写回原样（sha 恢复） | 测试前 sha=`069bf737…`（458 B，含 3 个空 option）；`device_save` 后 uci 重写为 13 个非空 option；删除测试记录后仍缺 3 个空 option；本审核按原字节恢复并核对 sha=`069bf737…`（458 B）、`uci show` 无 `d_*`、snapshot 无 `audit-test`。 | 无需修；若在意可让 `settings_save`/`device_save` 不丢空值，或在验收里说明"首次保存后 config 字节会变、语义不变"。 |

---

## 2. 已验证 OK（逐项 + 证据）

### 2.1 身份/槽位/持久化
- `root=/dev/mtdblock9 ro`、`bootflag=1`、`tclinux_info` B=`0x453ab0,0x6d5c,0x44c9de,0xcc,0x5cf64a`（`/proc/cmdline`）。
- `/proc/mtd` 13 个分区与 M3e 验收一致（mtd7 KernelB / mtd9 RootfsB_Data / mtd10 RootfsB / mtd11 rootfs_data）；`overlayfs:/overlay` + jffs2；`/overlay` 21 MB 用 840 K（4%）；`/overlay/upper` 20 K。
- `flagA=flagB=40e51ca7…`（B）；`mtd3ro/mtd6ro` = stock A 哈希（见 R-P3-5）✓。
- `/root` 空（`ls -A /root` 0 项，两次 boot 均如此）；无 `/tmp/x3reg.ko`、`/tmp/rw.sh`、`/etc/_wtest`、`/etc/_m3dmarker`；`/tmp` 只有正常运行时文件（`maofan-{ct-scan,daily,history,nat.json,nat.log,wallpapers}.json`、`luci-indexcache` 等）。
- 无残留模块/规则（最终态）：`tc qdisc show dev eth0` 仅 mq+fq_codel；`tc filter show dev eth0 ingress` 0 行；`clsact`=0；`lsmod` 三模块=0。

### 2.2 标准验收 `postcheck`（41 项）
命令（host）：
```
python3 x3-owrt/tools/x3_flash.py postcheck --mode openwrt --tclinux 0x453ab0,0x6d5c,0x44c9de,0xcc,0x5cf64a
```
结果：**`POSTCHECK PASS (41/41)`**（20:15 UTC 左右，重启②后）。全部 PASS，无 FAIL。其中与 M3h 相关的：`root=/dev/mtdblock9 & bootflag=1`、`tclinux_info B`、`overlayfs:/overlay + jffs2`、`etc_writable`、`B-flag sha`、`LuCI root/admin 登录`、`M3 kernel 6.18.64`、`NPU fw version`、`WED 注册`、`PPE offload setup completed successfully`、`flowtable ft flags offload`、`thermal 46900 mC`、`WiFi 2.4G 40MHz / 5G 160MHz`、`x3-mode ap`、`guest disabled`、`802.11k/v`、`无 stale STA` 等。
说明：postcheck 不检查 M3h 两个新文件/NAT/accept_ra（见 R-P2-4）；41/41 之外由本报告 §2.3–2.5、§3 补齐。

### 2.3 IPv6（X3 自身 + 客户端 GUA）
- `sysctl net.ipv6.conf.br-lan.accept_ra` = **2**；`net.ipv6.conf.all.forwarding=1`、`br-lan/forwarding=1`、`accept_ra_defrtr=1`。
- `ip -6 addr show br-lan`：**`2001:db8:1:2:f211:22ff:fe33:4450/64 scope global dynamic`**（+ ULA `fd00:db8:1::1/60` + fe80）。
- `ip -6 route`：`2001:db8:1:2::/64 dev br-lan`、`default via fe80::1 dev br-lan`（光猫 `02:33:44:55:66:77`，`ip -6 neigh` REACHABLE）、`fe80::/64 dev eth0/br-lan`。
- `ping6 -c 2 -W 2 2001:db8:8::1`（X3 本机）：**2/2，0% loss，37.589/37.620/37.652 ms** → X3 自身 IPv6 上网正常。
- `ubus call maofan snapshot`：`wan.ipv6` = `wan.ipv6_addr` = `2001:db8:1:2:f211:22ff:fe33:4450`（`ipv6_prefix: null`——旁路由没有 PD，控制台用地址字段，显示正常）；`wans[0].ipv6` 同。
- LAN 客户端 GUA：`ip -6 neigh` 有 `2001:db8:9::108`（5G 手机 02:55…）、`…:2001:db8:9::108`（02:88…）、`…:2001:db8:9::108`（aa:d1…）等；host `enp4s0` 有 GUA `2001:db8:…:2001:db8:9::108/64`（+ `::d2f/128`）+ ULA；平板有 GUA `2001:db8:…:2001:db8:9::108` + 临时地址；`getHostHints` 各客户端 `ip6addrs` 列有 GUA；snapshot 客户端 `ipv6` 字段有 GUA ✓。
- 说明：`ipv6` 字段取的是 br-lan 的 GUA（M3h 生效）；`accept_ra=2` 由 `/etc/hotplug.d/net/00-sysctl` 在 br-lan 创建时应用（代码审核 P2-2 的机制说明），`logread` 有 `user.notice sysctl: net.ipv6.conf.br-lan.accept_ra = 2`（19:41:48）。本轮未做 `ip link del br-lan` 类的破坏性持久性复测。

### 2.4 NAT / 公网 IPv4（`maofan` 控制台数据）
- `ubus call maofan nat_start` → `{"started":true}`；~10 s 后 `/tmp/maofan-nat.json`（745 B）与 `/tmp/maofan-nat.log`（746 B）：
  `"type": "full-cone"`、`"public_ip": "203.0.113.103"`、`"public_port": 57351`（每次重测会变，首启自动探测为 57249/57676）、`"method": "ucode-stun"`、`"actual_server": "stun6.gou.fan"`、`"resolved_ip": "1.15.12.228"`、`"wan_ip": "192.168.1.13"`、`"device": "br-lan"`、`"note": "NAT1（全锥形）：映射一致，允许任意外部主机主动回连"`；`wans.lan` 同。
- snapshot：`nat`/`wans[0].nat` 同字段；`nat_running: null`；`/tmp/maofan-nat.json` 每次 boot 由 collector（`auto_nat=1`）自动跑一次（19:59:35）；本轮 `nat_start` 重测成功、`maofan-nat.lock` 已释放、`nft` 无 `maofan-stun-tmp` 残留、dmesg 无 trap。
- `full-cone` 判定的真实性（读 `/usr/share/maofan/stun.uc` `probe_via_ucode`）：**不是"拿到公网 IP 就假定全锥"**，而是 RFC 5780 式的两步判定：
  1. **映射行为**：同一 socket 先向主服务器 Binding 得到 XOR-MAPPED-ADDRESS（`public_ip/public_port`）；若 `public_ip==wan_ip && public_port==本地端口` → `open`；否则向服务器返回的 **OTHER-ADDRESS（0x802c / CHANGED-ADDRESS）** 再发一次，映射改变 → `symmetric`；映射一致 → 进入过滤测试。
  2. **过滤行为**：新建 socket B（新源端口），`add_stun_nft_pinhole(wan_dev, wan_ip, sb_port)` 在 X3 的 `inet fw4 input` 临时放行 `iifname br-lan ip daddr 192.168.1.13 udp dport <sb_port>`（否则 X3 自己的 input 链会拦掉回包）；发 **CHANGE-REQUEST change=6**（换 IP+端口），若收到来自"非原服务器地址/端口"的回包 → **`full-cone`**；否则 change=2（只换端口）且收到同 IP 不同端口 → `restricted`；否则 `port-restricted`；探测结束删除 pinhole（`cleanup_stale_stun_nft()` 也清残留）。
  - **结论**：这是真实的 RFC5780 风格判定（映射 + 过滤，带 CHANGE-REQUEST/OTHER-ADDRESS），本轮确实走完了第 3 步才得出 full-cone（服务器 `stun6.gou.fan:3478` 支持 OTHER-ADDRESS 与 change 请求；若服务器不支持，会停在 `type=unknown` + note，不会误报）。**简化/边界**：① 只测 UDP，不测 TCP；② 测的是 X3 出口第一跳 NAT（光猫）对 X3 socket 的行为——旁路由模式下这正是"上游 NAT"；X3 本地 input 链用临时 pinhole 排除，故测的是光猫的过滤行为；③ "full-cone" 只代表探测当时的光猫 UDP 映射/过滤行为（光猫升级/配置/上游 CGNAT 变化都会变）；④ `is_public4()` 只按地址段排除私网/保留段，不检测 CGNAT 之外的"假公网"（`203.0.113.103` 属公网段）；⑤ 不涉及 IPv6 NAT/防火墙。
- 失败路径（本轮未触发但代码可见）：若 maofan-stun 与 socket.so 都不可用 → `die('缺少 maofan-stun 工具或 ucode-mod-socket…')` → `type` 保持 `unknown`、`note=无法完整判定 NAT 类型`、带 `error`；`probe_single_wan` 会在同一 WAN IP 下保留上次有效缓存（`MAOFAN nat cache`），避免瞬时失败把显示清空——但 `/tmp` 重启即清，重启后第一次探测失败就没有缓存。

### 2.5 设备名 / 手动编辑路径
- `ubus call luci-rpc getHostHints`：8 个条目，均只有 `ipaddrs`/`ip6addrs`，**没有 `name`**；snapshot `clients` 7 个在线 + 1 离线，`name`=`hostname`=MAC、`custom_name`=null。**符合预期**（旁路由 DHCP 在光猫 192.168.1.1，X3 无租约；连 192.168.1.15 有线主机也只有 MAC）。
- 主题入口：`www/luci-static/resources/maofan/overlays.js:2031` `editBtn`（title/aria-label=`编辑名称、接入方式与图标`）、`mf-dr-edit-btn`；rpcd `maofan device_save` 在 `luci-app-maofan.json` 的 write 列表；`/usr/libexec/rpcd/maofan` list/call 分发到 `device_save.uc`。
- **实测**（`ubus call maofan device_save`）：
  - `{"mac":"02:00:00:00:00:01","name":"audit-test","icon":"laptop","access":"wifi"}` → `{"ok":true,…}`；写入 UCI：`maofan.d_020000000001=device` + `mac/name/icon/access`（`/etc/config/maofan` 新增 `config device 'd_020000000001'`）✓（fake MAC 不进 snapshot 客户端列表，符合预期）。
  - `{"mac":"02:02:02:6c:f4:14","name":"audit-test","icon":"laptop","access":"wifi"}`（真实客户端，host 的 eno1）→ snapshot 该客户端 `name="audit-test"`、`custom_name="audit-test"`、`custom_access="wifi"`、`icon="laptop"`、`access="Wi-Fi"` ✓（显示链路生效）。
  - 删除：对两 MAC 各发 `{"mac":…}`（空 name、无 icon/access）→ `device_save.uc` `cfg.delete('maofan', section_id)` → `{"ok":true,"name":null,…}`；`uci show maofan | grep d_`=0；snapshot 无 `audit-test`、该客户端 `custom_name=null` ✓；`/etc/config/maofan` 已逐字节恢复（458 B，sha `069bf737…`）。
- 结论：**旁路由下设备名只能手动编辑；该路径从 rpcd→UCI→snapshot 显示实测可用**；测试记录已清（R-P3-7 的 uci 规范化说明见上）。

### 2.6 WiFi / 组网 / 服务
- `x3-mode status`：`模式: ap (pending=no)`；`br-lan: 192.168.1.13/24 gw=192.168.1.1`；`wpa_supplicant ubus: 1`；`guest SSID: X3-Guest(disabled=1) X3_5G-Guest(disabled=1)`；`wireless: X3 X3_5G`；无 STA 接口（`iw dev` 只有 phy0-ap0、phy1-ap0）。
- `iw dev`：`phy0-ap0` SSID `X3`，ch9 2452 MHz，**HE40 / 40 MHz**，MAC `f0:11:22:33:44:60`；`phy1-ap0` SSID `X3_5G`，ch36 5180 MHz，**HE160 / 160 MHz**，MAC `f0:11:22:33:44:68`。
- br-lan 成员：`lan1,lan2,lan3,lan4,phy0-ap0,phy1-ap0`（`bridge link show`）；`ip route`：`default via 192.168.1.1 dev br-lan`、`192.168.1.0/24 dev br-lan`。
- 客户端：2.4G 3 个（平板 `02:02:02:fe:ef:f2` RSSI −43/573 Mbps HE40、`02:88:99:aa:bb:cc`、`02:99:aa:bb:cc:dd`）；5G 1 个（`02:55:66:77:88:99`，RSSI −42，**1201 Mbps / 80MHz HE-MCS11 NSS2**——该手机只协商 80MHz；平板在 5G 时协商 **2401 Mbps / 160MHz**，说明 5G HE160 正常）；有线：host 192.168.1.15、host eno1 192.168.1.248、光猫 192.168.1.1（均显示"有线／待识别"）。**5G 有客户端**（非平板）；平板审核开始不在线。
- 进程/服务：`procd/ubusd/rpcd/dropbear/hostapd/wpa_supplicant/netifd/odhcpd/uhttpd/ucode collector.uc/dnsmasq/ntpd/logd/askfirst/urngd`；`/etc/rc.d/S95maofan-collector`、`/etc/init.d/x3-mode`；**没有 zuwang 守护进程**（组网逻辑在 `x3-mode` 脚本；无 STA 时无服务）；唯一"陌生"进程是 NAT 探测的守卫 `(sleep 60; kill …)`（`maofan-run` 的 60 s 上限，PPid=procd，60 s 后自行退出）——正常。
- `dmesg` 全量过滤 `error|fail|warn|panic|oops|bug|timeout`：只有 `check access for rdinit=/init failed: -2, ignoring`（boot）与 `mt7915e … eeprom load fail, use default bin`（已知）；`dmesg | grep -c 'Unable to handle'`=**0**、oops/panic/call trace=**0**、`vfp`=**0**（M3f 内核无 VFP 代码，`VFP support` 行不再出现）、`x3l2dbg`=**0**。
- `logread`：无 error/segfault/illegal；仅已知 warn（mtdblock NAND 提示、启动早期 dnsmasq `no servers found`、odhcpd 瞬时 warn、hostapd `Can't set DFS state for freq 5180..5240`（非 DFS 信道正常提示）、`EN7523 PPE0 SRAM size mismatch` 一条）。
- 温度/频率：`thermal_zone0` 46.9 °C（postcheck；snapshot 46.3 °C，wifi 50 °C）；`cpufreq` 存在（800 MHz–1 GHz）；load 0.2–0.8；内存 ~326 MB free / 456 MB total。
- `nft`：`flowtable ft`（hook ingress priority filter，devices=lan1..4 + phy0-ap0/phy1-ap0 + `.sta*`，flags offload，counter）；`forward` 链：`meta l4proto { tcp, udp } flow add @ft` → `ct state vmap {established,related: accept}` → `forward_lan` → `accept_to_wan`（空链，wan/wan6 不存在）→ `accept_to_lan`（`oifname br-lan accept`，转发计数在涨）；`input_lan`/`accept_from_lan`（`iifname br-lan accept`）。无 `maofan-stun-tmp` 规则残留。

### 2.7 PPE/offload 状态（最终态，20:21–20:26 UTC）
- `regs`：`flows=0`（空闲；IPv6 流已老化；`/proc/net/nf_conntrack` 里 `[HW_OFFLOAD]`=0、`[OFFLOAD]`=0）；`offload_setup_done=1`；`foe_dma=0x83e00000`、`foe_entries=32768`、`ppe_count=1`、`sram_entries_per_ppe=512`；`GLO_CFG=00038743`、`FLOW_CFG=06bbf7c0`、`IP_PROTO_CHK=000f000f`、`TB_CFG=ef403fb4`、`TB_BASE=83f00000`、`TB_USED=0`、`BIND_RATE=001e001e`、`BIND_LIMIT0/1=0`、`KEEPALIVE=01010001`、`UNBIND_AGE=0001001e`、`BND_AGE0=003c003c`、`BND_AGE1=0001003c`、`HASH_SEED=12345678`、`TB_HASH_CFG=31003001`、`VPM_TPID=8100`、`RAM_CTRL=8001ff02`、`GDM1_FWD_CFG=07f04444`、`GDM2=17f15555`、`GDM3=17f14444`（与 M3f 验收值一致；`offload_setup_done` 在 boot+76.8 s（重启①）/136.8 s（重启②）由 `PPE offload setup completed successfully` 置位，boot 后 ~1 min 内为 0/空 flows 属正常）。
- `whnat`：`supported=1 active=0 wed_users=1 handed=0 completed=0 returned=0 downstream=0 tx_direct=0 fallback=0 vif[0]=phy0-ap0 vif[1]=phy1-ap0`（vendor WiFi HNAT 未启用，WED 在用）。
- IPv4 5T 绑定的直接证据（900 测试期间，见 §3）：`cookie=c19f8800 hash=000c BND IPv4 5T flow_type=0 orig=192.168.1.15:5201->192.168.1.143:51566 new=192.168.1.15:5201->192.168.1.143:51566 ib1=200004e8 ib2=00000261 data=007f3800 fp=3 fqos=1 fast=0 nbq=1 ch=7 qid=0`；`regs flows=1`。→ M3f 的 ht0 槽 V（0x000c）绑定/命中路径在 M3h 上正常。
- IPv6 5T：见 R-P1-1（全部 `hash=ffff`，pending）。

---

## 3. 900 Mbps 下行实测（M3h；本轮补齐 M3h 验收未跑的 900）

**环境**：平板 小米 Pad 6S（adb `TABLET-SERIAL`）；测试前平板在 2.4G → 临时 `cmd wifi connect-network X3_5G wpa2 change-me-wifi` → 5G：SSID `X3_5G`，BSSID `f0:11:22:33:44:68`，MAC `02:aa:bb:cc:dd:ee`，IP `192.168.1.143`，**Link 2401 Mbps（160MHz）**，RSSI −20 dBm。host：iperf3 3.12 `-s`（`/usr/bin/iperf3`，本就在跑），192.168.1.15，enp4s0 MAC `02:11:22:33:44:55`。X3 上 `eth0` ingress + `mirred egress redirect dev phy1-ap0`。

命令（平板）：
```
cd /data/local/tmp && ./ld-musl-arm.so.1 --library-path /data/local/tmp ./iperf3 -c 192.168.1.15 -t 20 -P 1 -R -i 2
```
X3 规则（iperf 启动后 ~2.7 s 加；dport 从 host `ss -tn` 中 `192.168.1.15:5201 → 192.168.1.143:<dport>` 取）：
```
/usr/sbin/tc qdisc add dev eth0 clsact
/usr/sbin/tc filter add dev eth0 ingress protocol ip pref 1 flower indev eth0 skip_sw \
  src_mac 02:11:22:33:44:55 dst_mac 02:aa:bb:cc:dd:ee ip_proto tcp \
  src_ip 192.168.1.15 dst_ip 192.168.1.143 src_port 5201 dst_port <dport> \
  action mirred egress redirect dev phy1-ap0
```
`tc filter show` 回读：`in_hw in_hw_count 1`、`mirred (Egress Redirect to device phy1-ap0) stolen` → 规则确实进硬件。

**A. 不加规则（CPU 路径；同条件，20 s）**：`0.00-20.01 sec 991 MBytes 416 Mbits/sec sender / 988 MBytes 414 Mbits/sec receiver；Retr 2040`；每 2 s：325 / 403 / 404 / 414 / 453 / 433 / 468 / 431 / 402 / 407 Mbps。→ **AP 桥接普通转发 = CPU ≈ 414 Mbps**（与既有 M3e 400–640 一致）。

**B. 加规则（tc-flower 卸载；标准口径）**：
| 区间 | 2 s 窗口速率 |
|---|---|
| 0–2 s | 351 Mbps（规则尚未加，CPU） |
| 2–4 s | 538 |
| 4–6 s | 704 |
| 6–8 s | 790 |
| 8–10 s | 855 |
| 10–12 s | 892 |
| 12–14 s | 919 |
| 14–16 s | 933 |
| 16–18 s | **942** |
| 18–20 s | **941** |
| 合计 | 1.83 GBytes，**787 Mbps 均值**（receiver）/ 788（sender），Retr 177 |

- **稳态 941–942 Mbps ≥ 900 ✓**（与 M3f 的 940–942 一致；M3h 内核=M3f 同一 Image，rootfs 只加 2 文件，无回归）。
- 均值 787 被前 ~8 s 的 CPU 阶段拖低：规则在启动后 2.7 s 才加上（SSH 往返 + 取 dport），流绑定后速率才爬升；`benchmark.md §11` 的"30 s 均值 809 / 24 s 均值 854"同因。
- 绑定证据：规则加上 ~1.5 s 后 `flows` = 1 条 `hash=000c BND IPv4 5T`（见 §2.7）；规则删除/流老化后 `flows=0`。**绑定槽 0x000c 符合 ht0 槽公式（V=4*fold7(...)）**。
- 中断：`/proc/interrupts` 的 WLAN 中断是 **42**（`GICv3 99 Level mt7915e`；45/46 `mt7915-npu-rx` 计数 0，`npu_rx=N`）——**不是** M3e/M3f 报告里写的 irq36（编号随构建/内核变；以 flows 绑定 + 速率为主证据，不做 irq 对比结论）。本轮观测：irq42 在 A 轮 20 s 内 1,131,366→1,201,404（+70,038 ≈ 3.8k/s，含 2.5 s 时 6.1k/s 的 CPU 峰值）；B 轮 1,222,071→1,317,394（+95,323 ≈ 4.7k/s，含 CPU 爬坡；B 轮速率是 A 的 2.3×，ACK 数同比增加，故 irq42 不是干净标量，不据此下"下降"结论）。
- 清理（20:20:09 UTC）：`tc filter del dev eth0 ingress` + `tc qdisc del dev eth0 clsact` → `clsact=0 filters=0`；`rmmod cls_flower act_mirred sch_ingress` → `mods=0`；`flows=0`；dmesg 仅 `[1258.005373] Mirror/redirect action on`（act_mirred 正常日志）。未留任何 tc 规则/模块。
- 结论：**M3h 900 稳态达标（941–942）**；但"900"的成立条件与 M3f 相同：**手工、逐连接、含 MAC 匹配的 tc-flower 规则**；普通转发/不加规则 ~414 Mbps。`M3_acceptance §20` 的"900 未重跑"缺口由本轮补齐。

---

## 4. 重启事件时间线（附录 A；用于 P0-1 与"设备是否稳定"）

| UTC | 事件 |
|---|---|
| ~19:40:45 | M3h 刷入后首次启动（M3h boot #1）；19:54:45 uptime 14 min |
| 19:55:03 | 本审核 batch1：root=/dev/mtdblock9/bootflag=1；tc 仅默认 qdisc；**三 tc 模块已加载（refcount 0）**；`/root` 空；`flows`=10（动态） |
| ~19:55:40 | batch2：`flows`=2（`hash=ffff` + `hash=76f7` 各一条 IPv6 5T）；`regs`: flows=2、offload_setup_done=1、TB_CFG=ef403fb4… |
| ~19:55:55–19:56:05 | audit-m3h-gaps 的只读批量 `… cat ppe/flows \| head -40; head -c 800 /sys/kernel/debug/ppe/bind; …` 发出；**无输出、ssh 挂死** |
| **19:56:26** | **重启①**（`btime=1798746986`；19:57:35 uptime 1 min）；~19:57:1x LAN/WiFi 恢复（hostapd 重新关联、dropbear 可用） |
| ~19:57:20–30 | 本审核 batch（post-reboot#1，uptime ~55 s）：`flows` 空、`offload_setup_done=0`（PPE offload setup 要到 boot+76.8 s 才完成 → **属正常**，不是故障） |
| 19:57:43–46 | dmesg：`NPU not attached, setting up offload`（76.76 s）→ `PPE offload setup completed successfully`（76.85 s）；19:57:46 uptime 80 s |
| 19:58:26 | 本审核 batch：`regs` flows=16、offload_setup_done=1；**16 条 IPv6 5T 全 `hash=ffff`**；`whnat`；随后 `head -20 /sys/kernel/debug/ppe/entries` → 挂死（直到 600 s 工具超时） |
| **19:58:41** | **重启②**（boot=20:12:39−838 s；20:26:13 uptime 1652 s 仍为该 boot）；~19:59:3x LAN/WiFi/SSH 恢复 |
| 19:59:35–36 | 本 boot 首次自动 NAT 探测（`/tmp/maofan-nat.json`：full-cone/203.0.113.103/ucode-stun）；odhcpd 瞬时 warn；`rfc9096 piofile updated` |
| 20:00:57 | 本 boot `PPE offload setup completed successfully`（136.76 s；`SRAM size mismatch` 一条） |
| 20:15 前后 | `postcheck` → **41/41 PASS**；`nat_start` 重测 → full-cone/57351/ucode-stun；`device_save` 测试 + 清理 + 恢复 |
| 20:19:36–20:19:56 | 900 测试（A：CPU 414；B：tc 规则，稳态 941–942，均值 787） |
| 20:20:09 | tc/模块清理完成（clsact=0、filters=0、mods=0、flows=0） |
| 20:21–20:26 | 最终态核验（§2.7/§8）：无重启、无 oops、`/root` 空、`accept_ra=2`、GUA 在、NAT full-cone、`dmesg Unable=0` |

说明：重启①/② 的**唯一**已知触发路径就是 P0-1（`ppe/{bind,entries,raw}` 的 0x7fff 越界读 + `panic_on_oops=1` + `panic=3`）；本审核开始时（19:54:45–19:55:40）只读了 `flows/whnat/regs`，未读危险文件。没有 pstore（`/sys/fs/pstore` 不存在），旧 boot 的 dmesg/oops 不可追；但两次复现与代码/DWARF 证据闭环，不必假设"自发重启"。

---

## 5. 清理与残留核对（最终态，20:26:13 UTC，uptime 1652 s，boot 19:58:41）

- `tc`：`clsact=0`、`filters=0`、`mods=0`（`act_mirred/cls_flower/sch_ingress` 不在 `lsmod`）；`tc qdisc show dev eth0` 仅 mq+fq_codel。
- `ppe/flows`=0；`regs`: `offload_setup_done=1`、`TB_CFG=ef403fb4`、`FLOW_CFG=06bbf7c0`、`GLO_CFG=00038743`、`TB_BASE=83f00000`。
- `dmesg`：`Unable to handle`=0、oops/panic/call trace=0、`vfp`=0、`x3l2dbg`=0。
- `/root`：0 文件；`/etc/_wtest`、`/etc/_m3dmarker`、`/tmp/_luci_pc.html`、`/tmp/maofan-nat.lock` 均不存在；`/tmp` 只有正常 `maofan-*`/`luci-indexcache` 等；`/tmp` 无 `x3reg.ko`/`rw.sh`。
- `nft`：`maofan` 相关规则=0（无 `maofan-stun-tmp`）。
- `/etc/config/maofan`：sha `069bf737301281d1b592b6fdb4ad48c6a1b5ac99969499aa8f6be8730f2ff160`（= 测试前原字节，458 B）；`uci show maofan | grep d_`=0；snapshot 无 `audit-test`。
- 平板：adb 仍在线；`connected to "X3"`（2.4G），IP 192.168.1.183，链路 573 Mbps；IPv6 默认仅 `via fe80::1`（光猫）；5G 网络仍保存（下次可自动/手动切回）。
- host：仅保留/改动了本报告文件；`/tmp` 草稿（`x3_900.sh`、`iperf3_900*.out`、`tabping6.out`、`kdiff.txt`、`maofan.orig`）已删；host 上原有 `iperf3 -s -D`（审核开始前就在跑，pid 565273）未动。
- 设备侧写入仅：两次重启（无持久化影响，重启后 `/tmp` 重建）、`device_save` 测试 2 条记录（已删、config 已逐字节恢复）、`postcheck` 的 `touch /etc/_wtest && rm`、`nat_start` 的临时 nft pinhole（已删）、tc 规则（已删并卸模块）、`maofan-stun -V`（用户态非法指令，无状态）。

---

## 6. 与代码审核（`audit_m3h_code.md`）的对应

- **P0-1**：本审核 = 2 次实机复现（`bind`、`entries`）+ 时间线 + `panic_on_oops=1/panic=3` + 无 pstore + 内置 vmlinux DWARF（entry=80、ipv6=76、words=64、data=64）→ 与代码审核的 80 vs 64 越界读结论完全一致。**注意 `head -c 800` / `head -20` 均不能规避**（seq_file 首次填充即跑完整 0..0x7fff show 循环）。
- **P1-1**：本审核提供运行态证据（16 条 IPv6 5T `hash=ffff`；一条 `hash=76f7` 的 DDR 区绑定样品；`hw_flows=false`；conntrack 无 OFFLOAD）→ IPv6 卸载不可用成立；同时补了"X3 成为客户端 IPv6 默认网关"的行为证据（R-P2-1）。
- **P1-3**（900 依赖手工 tc-flower/MAC 匹配）：本轮实测复现：无 MAC 匹配的规则会 `-EINVAL`（未在本轮重试，代码审核已证）；带 MAC 匹配规则 `in_hw in_hw_count 1`、`hash=000c BND`、稳态 942；普通转发 414 Mbps。
- **P2-2**（accept_ra 由 hotplug 00-sysctl 应用）：本审核确认 `accept_ra=2` 生效且 `logread` 有 `sysctl: …=2`（19:41:48）；未做 `ip link del` 破坏性复测。
- **P2-3**（VFP 二进制残留）：本审核实测 `-V` rc=132、ucode 回退成功、无 nft 残留（R-P2-3）。
- **P2-5/P3-2**（NPU 80B 语义、SRAM size mismatch 噪声）：本审核两次 boot 的 dmesg 均见该 dev_err；最终寄存器正确（R-P3-2）。
- **P2-9**（x3l2dbg 打印残留）：设备 `dmesg | grep -c x3l2dbg`=0（无 L2 规则时）；代码层仍在（代码审核）。
- 未重复：镜像/归档/文档一致性（image/docs 审核）、rootfs/补丁静态检查（code 审核）。

---

## 7. 给 lead 的结论（供汇总）

1. **M3h 功能面：全部成立**——postcheck 41/41；IPv6（accept_ra=2 / GUA `2001:db8:…:4450` / 默认 fe80::1 / ping6 通 37.6 ms / snapshot ipv6 / 客户端 GUA）；NAT（full-cone / 203.0.113.103 / ucode-stun / 真实 RFC5780 式判定）；设备名（旁路由下 MAC-only 属预期，`device_save` 实测可用并已清）；900 稳态 941–942 Mbps（tc-flower IPv4 5T 在 ht0 槽 `0x000c` 绑定；普通转发 CPU 414 Mbps）。
2. **必须修（P0）**：`ppe/{entries,bind,raw}` 一读就重启（本轮 2 次实机复现；`head`/`wc` 不可规避）；修复前文档/验收应禁止这三个 debugfs。
3. **应写清（P1/P2）**：IPv6 无硬件卸载（16 条 IPv6 5T 全 `hash=ffff` pending）；M3h 后 X3 会通告 GUA 前缀+默认路由 → 客户端可能把 X3 当 IPv6 默认网关（多跳+CPU）；控制台"硬件加速"应以 `hw_flows` 为准（当前 `hw_flows=false` 仍显示加速）；VFP `maofan-stun` 建议移除/改名；M3h 验收补 900 与 M3h 专属 postcheck 项。
4. **环境/说明**：`192.168.1.14` 当前不可达（X3 在 B 槽；A 槽 mtd3/mtd6 哈希=stock 完好）；平板 IPv6 上公网失败（经 X3 与经光猫均失败，IPv4 正常）→ 非 X3 缺陷，另查光猫/客户端。
