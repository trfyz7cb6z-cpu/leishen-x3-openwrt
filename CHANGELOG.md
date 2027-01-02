# 变更日志（CHANGELOG）—— 雷神 X3（SR3101FA / EN7523）OpenWrt 移植

> 版本按实际刷入/验证顺序。每个版本都在 B 槽上机验证（A 槽保留原厂）；"five" 是 `tclinux_info B` 的五元组（postcheck 校验用）。
> 详细验收：`docs/reports/M3_acceptance.md`（§28=M6、§27/§26=M5、§25=M4、§24=M3l）；上机日志 `docs/reports/flash_exec_log.md`；独立审核 `docs/reports/*audit*.md`。
> 当前运行 = **M6 #5**（2027-01-02 19:2x 刷入验证，five `0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742`；此前 M6 #4 15:1x、M6 #1–#3 11:4x–13:1x、M5 终版 03:4x、M4 终版 01-02 01:5x 均为历史，快照见 `out-m5-20270102/`、`release/M5/`、`out-m4-20270102/`、`release/M4/` 等）。

| 版本 | 时间 | 主题 | five | 关键点 |
|---|---|---|---|---|
| M2 | 12-31 05:5x | 最小 OpenWrt 可启动 | `0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52` | 内核 6.18.64 fork、rootfs、串口/网口、策略路由、LuCI Maofan |
| M3 | 12-31 07:0x | WiFi 通 | `0x455..` | mt7916 DTS/固件/EEPROM（原厂 4K 校准）；2.4G+5G AP |
| M3b | 12-31 08:0x | ssh/console 细节、WiFi 稳定性 | — | 掉 Wi-Fi 修复、bootcheck 清 /root、Console 显示/权重修复 |
| M3c | 12-31 11:0x | WiFi 掉线根因（RAM overlay、radio 挂载） | — | `09_ramoverlay`、PSK 清除、mt7916 EEPROM 4K |
| M3d | 12-31 12:1x | 900Mbps 第一版（本地） | `0x4546xx` | 5G ch36 160MHz；tc-flower→PPE 硬件转发 |
| M3e | 12-31 16:4x | 组网 `x3-mode` | `0x45436c..0x5ca71e` | AP↔路由 NAT、wwan STA、访客 4 BSS、5 分钟自动回退 |
| M3f | 01-01 03:1x | 900 达成（PPE ethertype 走查表 + 64B 条目 + TB_CFG） | `0x45437c..0x5c9e2a` | 补 ethtype 表 + FOE 64B + 提交槽位 |
| M3h | 01-01 04:0x | IPv6/NAT（accept_ra=2、全锥 NAT） | `0x454474..0x5c9e4a` | 控制台 IPv6 GUA + 公网 IPv4 |
| M3i | 01-01 05:0x | 第一轮全面审核修复 | `0x454560,0x6d5c,0x44d48f,0xcc,0x5c6a3a` | 修 `ppe/{bind,entries,raw}` 越界 panic、64B 槽保护 |
| M3j v6 | 01-01 13:48 | ucode 守护终版（已被 C 版取代） | `0x454560,0x6d5c,0x44d48f,0xcc,0x5c572a` | `sta_raw` hex key、tick 1s、离线删规则重试 |
| M3k | 01-01 15:2x / 16:1x | C 版守护 + UDP offload + 自愈 | `0x454560,0x6d5c,0x44d48f,0xcc,0x5cc9fa` | 守护重写 C（78,632B 静态）；AF_PACKET 8MB |
| M3l | 01-01 17:2x / 18:1x | 9 项问题清单收口 | `0x454560,0x6d5c,0x44d48f,0xcc,0x5cd836` | 单流守卫/diag/IPv4 优先/2.4G 延迟 |
| M4 | 01-01 15:1x 首刷 / **01-02 01:5x 终版** | IPv6 硬件 offload 突破 + RA 修复 | `0x456f04,0x6d5c,0x44fe32,0xcc,0x5ce232` | `IPv6_5T` 64B 紧凑布局、keepalive 副本丢弃、RA 竞争修复 |
| M5 | 01-02 03:4x 终版 | 单流 TCP 默认 offload + 抗抖动守卫；单流/UDP 根因纠正 | `0x456890,0x6d5c,0x44f7bf,0xcc,0x5ce1ee` | `min_tcp=1 single=1`、内核同 M4 #4、daemon v6.3 |
| M6 #1–#3 | 01-02 11:4x–13:1x（历史） | 全面体检修复 Round-1 121 项（内核/守护 v6.4/脚本/配置） | #3: `0x4573d0,0x6d5c,0x4502ff,0xcc,0x5d3a0a` | Round-1 修复迭代；被 #4 取代（详细演进见 `pack.log` / `flash_exec_log.md`） |
| M6 #4 | 01-02 15:1x（历史） | Round-2 五路独立复审全量整改（内核 flowtable 超时/owner 隔离/VLAN 拒绝；守护 v6.5 handle/fd/守卫重武装；脚本原子恢复/prefer4 持久；脱敏/工具/归档） | `0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2` | `postcheck 41/41`；`x3-offloadd v6.5 b935efef`；详见 `M3_acceptance §28.5` |
| **M6 #5** | **01-02 19:2x（当前）** | **Round-3 复验剩余项全量整改（内核 R3-1/2/3；守护 v6.6 两遍合并/冲突跳过/help 锁前/cleanup 快清；脚本逐文件原子恢复/boot_id 计时器/恢复锁/V5 收尾；公开仓深度脱敏；归档一致）** | **`0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742`** | `postcheck 41/41`；`x3-offloadd v6.6 1898d5b1`；真实互联网多流 986/972 Mbps（lan4 1G 上限）；详见 `M3_acceptance §28.6` |

## M6 #5（2027-01-02 19:2x 刷入验证）— Round-3 复验剩余项全量整改终版

- **流程**：Round-1 五路深审 121 项 → M6 #1–#3 → Round-2 五路独立复审 → M6 #4 → **Round-3 原 5 位复审员逐项复验**；按复验结果整改为 **M6 #5**。kernel（`m6_audit_round3_kernel*.md`）、daemon（`..._daemon*.md`）、scripts（`..._scripts*.md`）均已 **GO**；repo/archive 整改后最终复验（报告见 `m6_audit_round3_{repo,archive}*.md`）。详表 `M3_acceptance.md §28.6`。
- **内核（`m6-kernel.patch` 81,656B，1084+/254-，`b5c323da…`；`Image` 14,778,880B `9f9e6e66…`，6.18.64 `#50`，0 warning）**：R3-1 `flow_offload_stats` 恢复 `hash != 0xffff` 计数条件（非 7523 `sw_idx>=0x200` 不再漏计）且 `idle` 与 `hash/state` 同锁内同 `ib1` 快照；R3-2 7523 `insert_entry` 单次解析 tuple + 前置 candidate 过滤 + 空 pending 短路 + 复用 tuple 做 bound 重学 + `neg_scan` 注释改准 50/s；R3-3 `flush_owner` OOM 走统一非分配循环兜底（不提前解锁返回），删除死包装；TTL=0 影响文档化（卸载路由流不递减 TTL → traceroute 少一跳 / TTL=1 防环不覆盖 HW 流）。
- **守护 `x3-offloadd` v6.6（1898d5b1… 103,560B；源 66,401B `621b4030…`；conf `748f17fe…` 2,240B）**：`ap_miss/merged_miss[MAX_APS]` 越界修复；grace/dump-fail 两遍合并（fresh 永远优先，与 `iw` 顺序无关）；pref 冲突识别含目标 tc 的 `Invalid argument`/`does not match`（排除无 qdisc）+ `File exists`/`mismatch`，跳过 20s 并 1s 换 pref，全占 streak≥48 退避 10s；`--help` 移锁前；`prefs[16]`；cleanup 在 `clsact_owned` 时先一次 `qdisc del`；`sig_count` volatile；`log_aps` 512 缓冲；conf 注释补 handle/旧版规则策略（升级先 stop 或重启）与 clsact 所有权。
- **rootfs 脚本**：`x3-mode` R3-1 改**逐文件同目录原子替换**（不再 `mv /etc/config` 目录，规避 overlayfs `redirect_dir=nofollow` EXDEV 白化；`/etc/config` 始终可见、持锁串行、20s 超时不裸奔、`/etc/config` 缺失/白化可重建 + 缺配置文件种子 + `br_lan` 创建）；R3-2 `make_pending` 3 行(nonce/seen/boot_id)、`bootcheck` 拿锁后复查 PENDING/nonce、`boot_id` per-boot 去重、timer pidfile 用 `$!`、`seen>=2` 复核守卫、写盘失败仍起 timer；R3-4 `--help` awk 动态输出含 bootcheck；R3-5 `abort_uci_delta` 清失败残留 + 成功清 `.x3new`/旧 `.config.old/new`；`x3-ipv6` R3-3：`enter` commit 失败清本次新 RA_SAVE、`prefer4` 按本次进入前值 `rollback_ra_to`、`write_mode` 失败回滚 nft+RA、双故障保留 RA_SAVE 并如实提示。
- **M6 #5 产物**：`root.squashfs` 6,117,186B `f9b6b5f7…`（946 文件）；`KernelB.bin` 4,541,008B `f7f4a29f…`/pad `0db99339…`；`RootfsB.bin` 6,118,070B `07f35d73…`/pad `b8449de3…`；five `0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742`；`x3-ipv6` 10,720B `502ef7c5…`；`x3-mode` 23,045B `e2cbfd3e…`；`x3_verify_release.py` OK - 0 issues。
- **上机实测**（`raw/m6_5_verify.txt`、`flash_exec_log.md` M6 #5 节）：`postcheck 41/41`；`x3-offloadd 6.6`；`--help` 持锁可输出；AP 下载 daemon tc `handle 0x100+`、`fw4 reload` 后保持；路由 NAT `-R -P1` 923/922、`-P4` 933/925 Mbps 0 retr；UDP 单向 300M 0.0037% loss + 停流后 conntrack timeout→0→GONE（~3min）自动回收；`x3-ipv6 prefer4`→reboot 持久→`on` 恢复；`x3-mode router`→PENDING 3 行/timer pidfile 活→`confirm`；`x3-mode ap --force` 逐文件原子恢复成功；**真实互联网 IPv4 多流 986（AP）/972（NAT）Mbps**（X3 `lan4=1000M` 上行物理上限 ~940–990）；全球网测 App 经 X3 630–666 Mbps（光猫 WiFi 直连 1200；已定位：非服务器/非 offload/非 CPU 瓶颈，为 App 8 条窗口受限 TCP 流 + X3 WiFi6 跳 RTT + 1G 上行上限；详见 §28.6）。
## M6 #4（2027-01-02 15:1x 刷入验证）— Round-2 五路独立复审全量整改终版

- **流程**：Round-1 五路深审 121 项 → 全修并迭代 M6 #1–#3 → **Round-2 五位新独立复审员**（kernel/daemon/scripts/repo/archive）→ 全部 NEW/RES/P0–P4 全量整改为 **M6 #4** → 上机实测 → Round-3 原复审员复验（进行中；结论见 `docs/reports/M3_acceptance.md §28.6`）。详表见 `docs/reports/M3_acceptance.md §28.5`。
- **内核（`m6-kernel.patch` 80,455B，4 文件 1069+/252-，`Image` 14,778,880B `9f4194fe…`，0 warning）**：
  - 未绑定方向 `flow_offload_stats` 不报 `lastused=jiffies`（修复 nft flowtable 永不超时）；仅 BIND/FIN 更新 lastused 并钳位回卷；实测单向 UDP 停流 ~184s 自动回收。
  - flow block owner per-block（Path A cb_priv / Path B priv），`fw4 reload` 与 `clsact` UNBIND 互不误清对方规则/流（AP 与路由模式均实测通过）。
  - 7523 非 xPON VLAN-tagged 规则按 rule keys/actions 真实拒绝（实测 `-EOPNOTSUPP`）；IPv6_5T 端口 mangle 一律拒绝；`flush_owner` 单遍收集；非 7523/7552 恢复 M5 行为；stats 锁内快照；7523 `foe_flow` 512 桶；HNAPT 仅 orig_tuple + 4 桶查询；keepalive GEM 参数与限频；`compare_entry` 增加 PPPoE/VPM/VLAN_LAYER；`check_lro` 清理；TTL=0 like stock 文档化。
- **守护 `x3-offloadd` v6.5（103,560B `b935efef…`；源 63,316B `0cf62701…`；conf `c8f14160…`）**：
  - 规则使用专属 `handle 0x100+(pref-200)`，删除/对账/清理只针对自有 handle（不影响同 pref 外部规则）；grace 不覆盖 fresh STA；roam del 失败节流；clsact 三态（show 失败不清状态、File exists 成功）；unlock 后 12s 驻留+peak 预置+STA 基线重置；`--version` 在锁前；`run_capture` fd≥10 重定向+POLLNVAL+超时 -1+cleanup 3s 预算；仅删自建 clsact；空参数/未知选项告警；`MAX_APS=16`；roam 重装用当前 `sta_ap`。
- **rootfs 脚本**：`x3-mode` 显式检查每步 uci、同分区 `mv` 原子恢复备份、PENDING nonce+seen 计时（第二次启动立即回退）、默认 AP 失败不删 PENDING 不 reboot；`x3-ipv6` 单批 `nft destroy table`、prefer4 幂等关 RA 且失败回滚不写 mode、on 失败保留 `RA_SAVE`、AP `ensure_bridge_ra` 兜底 `ignore=1`、`S34x3-ipv6` 先于 odhcpd S35 且 stop/shutdown 不写 mode（prefer4 跨重启持久已实测）；`x3-wifi24` 仅用 RAM uci delta；`30-x3-flowtable` 排除 `.sta*`+陈旧锁清理；`dhcp` 补 odhcpd `piodir/hostsdir`；`90-x3-wed` 幂等；`99_x3_setup` 口令注释修正。
- **产物与实测**：`root.squashfs` 6,112,946B `4fccb879…`（946 文件）；`KernelB.bin` 4,544,896B `edf472c3…`/pad `d9b52573…`；`RootfsB.bin` 6,113,830B `02936916…`/pad `a0c22916…`；five `0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2`。实测：路由 NAT `-R -P1` 923/921（0 重传）、`-P4` 948/940 Mbps；`prefer4` 重启持久；`postcheck 41/41`；`x3_verify_release.py` OK - 0 issues。
- **历史**：M6 #1–#3 为 Round-1 修复后的中间构建（#3 five `0x4573d0,0x6d5c,0x4502ff,0xcc,0x5d3a0a`），已被 #4 取代；其参数与实测保留在 `pack.log`、`build-m6.log`、`flash_exec_log.md` 与 `M3_acceptance.md §28.1–28.4`。
