# M4 审核修复轮（round 2）独立复核：内核补丁 + x3-offloadd + 脚本

- Auditor: `m4-fix-verify`（独立只读复核），2027-01-02 01:2x–01:4x (+08:00)
- 范围：`m4-kernel.patch` 终版（45,339B / 1,155 行，4 文件 581+/147-）对应的工作树源码；`/tmp/m3k/x3-offloadd.c`（37,075B，sha `542c87f0…`）；`m3-work/m4-rootfs` 全部脚本/配置；`out/build` 与 `m3-work/m4` 产物。
- 只读声明：未修改内核源码、daemon 源码、rootfs、仓库或设备；仅写入本报告。主机测试仅在 `/tmp/x3test` 下对源码**临时副本**做 mock/ASan/UBSan 测试；交叉编译产物写到 `/tmp/x3d_test*`；`/tmp/sqcheck_m4` 为 squashfs 只读解包比对。
- 对照基线：`audit_m4_kernel.md`、`audit_m4_daemon.md`、`reports/raw/m4_fix_verify.txt`（终版设备验证记录）、`M3_acceptance.md §25.10`。

## 结论

**GO（有条件：仅剩非目标 SoC 回归 1 项 P3 + 若干 P4；两轮报告中的 P0/P1/P2/P3 均已修复）**

- 两轮审核报告的 **P2 全部 9 项**（内核 4 + 守护 5）与 **P3 全部 14 项**（内核 8 + 守护 6）在终版代码中逐条核实为已修复。
- 发现 **1 个新 P3**（非目标 SoC EN7580 的 `TB_ENTRY_SIZE` 被同分支误清为 64B，与驱动 80B 语义不一致；不影响 X3/EN7523 发布目标）和若干 P4（见 §3）。
- 编译/产物：daemon 交叉编译 0 warning（额外 `-Wpedantic -Wshadow -Wformat=2 -Wundef` 也 0），strip 后 sha `cf5a62c2…` 与 rootfs/out/m4 二进制逐字节一致；`sh -n` 全过；`m4-kernel.patch` 反向 `git apply --check` 通过，与工作树 `git diff` 逐字节相同（sha `4510971d…`），`out/build`/`m4` 副本一致；squashfs 内 946 文件与 `m4-rootfs` 一致且含全部修复后脚本；kernel 对象/Image mtime 均在最终源码之后（`CONFIG_WERROR=y`），未重跑 make（无需改动构建树）。
- 主机 ASan+UBSan 测试（临时副本，56 项断言）全部通过；真实 `run_tc` 管道测试确认 stderr 排空、rc 保留（5KB stderr → rc=2、255B 截断；1MB → rc=3）。

严重度统计（本轮“仍存在/新发现”）：**P0: 0 · P1: 0 · P2: 0 · P3: 1 · P4: 11**（P4 含部分修复/文档/健壮性项）。

---

## 1. 第一轮报告逐条核验

### 1.1 内核（`audit_m4_kernel.md`：P2×4、P3×8、P4×6）

| # | 发现 | 状态 | 证据（终版 file:line） |
|---|---|---|---|
| P2-1 | 组播哈希缺 `V ^= 0xc0` | **已修复** | `airoha_ppe.c:3568-3580`：IPv6 判 `kw[4]`（= word[5] = `dest_ip[0]`，`0xff000000`）；IPv4 判 `kw[1]`（= word[2] = `orig_tuple.dest_ip`，`0xe0000000`）。已核对 `struct airoha_foe_ipv4_tuple`（src@w1, dst@w2, ports@w3）与 IPv6 断言（dst@w5），字偏移正确，`V ^ 0xc0` 仍在 0..0x1fc；候选过滤仍拒组播，纯防御。 |
| P2-2 | 同键比较忽略 UDP/VLAN/PPPoE 位 | **已修复** | `airoha_ppe.c:3588-3602`：比较 `PACKET_TYPE|UDP|PPPOE|VPM|VLAN_LAYER` + 3/9 字 key；不同签名槽不再被当同键覆盖，找不到同键时走 free→unbind→`-ENOSPC`。 |
| P2-3 | keepalive 丢弃不刷新 ts | **已修复** | `airoha_eth.c:2650-2671` 丢弃前调用 `airoha_ppe_7523_keepalive_refresh(&eth->ppe->dev, q->skb)`；`airoha_ppe.c:3689-3708` 在 `ppe_lock` 下按 tuple 找已绑定 5T 流、置 `BIND_KEEPALIVE` 并 `commit_entry`（更新 timestamp）；`airoha_ppe.c:3624` bind 置 `BIND_KEEPALIVE`。设备 76s 长流：entries 始终 BND、`ib1` ts 0x0d8→0x11b、`x3_ka_dropped` 893k（`raw/m4_fix_verify.txt:16`）。 |
| P2-4 | 7523 L2 bridge 分支未表征/泄漏 | **已修复** | `airoha_ppe.c:4140-4144` 对 7523 `BRIDGE` 返回 `-EOPNOTSUPP`（extack）；`insert_entry` 的 7523 L2 回退分支已删（`3793-3797` 直接 `goto unlock`）；`commit_subflow_entry` 仅 commit 成功后才 `hlist_add_head`（`2891-2903`），失败 `kfree(f)` 返回 err，调用方 `3834-3840` 记录 err。 |
| P3-1 | 非原子计数/done++/不可观测 | **已修复** | `airoha_eth.c:2351` `atomic_long_t x3_ka_dropped`（`airoha_eth.h:1876` extern）；`2660-2670` 原子自增、`done++` 计预算、不虚增 netdev rx_dropped；`airoha_ppe_debugfs.c:553-554` 在 `ppe/regs` 输出 `x3_ka_dropped=`。 |
| P3-2 | 参数校验/描述/READ_ONCE/门控 | **已修复** | `airoha_ppe.c:47-64` 注释+`MODULE_PARM_DESC`；`158-167` `airoha_ppe_7523_smac_id()` 钳位（0..15/0x10，其余→0x10）；所有读点均 `READ_ONCE`（grep 核对 59-64/164/3379/3553/3671/3757/4150）；`flow_offload_replace` 拒 IPv6 规则（4146-4154）、`check_lro` 跳过 IPv6 LRO（3375-3380）；`airoha_eth.c:2348-2350` `x3_drop_ka` 描述+`READ_ONCE`。残留 P4：`x3_ipv6_smac_id` 运行中改动只影响新规则（已由注释说明，未强制 flush）。 |
| P3-3 | SMAC_ID 语义文档/debugfs 假 MAC | **部分修复（P4 残留）** | `airoha_ppe.c:47-57` 已解释 0x10=own/ingress MAC、0x00-0x0f SMAC 表、0x11-0x1f 未定义；`airoha_ppe_debugfs.c:247-263, 283-286` 追加 `smac_id=%u pppoe=%u`（设备实测 `smac_id=16 pppoe=0`）。但 `debugfs.c:275` 仍把 `src_mac_hi` 写入 `h_source[0..3]`，`277-282` 仍以 `%pM` 打印 `eth=02:02:eb:4b:5d:03->…`，与其自身注释（“instead of being shown as a misleading 00:10… MAC”）矛盾——见 §3 P4-1。 |
| P3-4 | flush_sram 80B 步长 | **已修复** | `airoha_ppe.c:4599-4615`：`memset((u8 *)ppe->foe + i*PPE_ENTRY_SIZE_SOC, 0, PPE_ENTRY_SIZE_SOC)`；`commit_sram_entry` 也按 `SOC/4` 字；`get_entry_locked/commit_entry/read_entry_locked/hw_init/foe_size/v1_flush` 全部改为 `PPE_ENTRY_SIZE_SOC`（grep 核对）。 |
| P3-5 | 7523 提前 `state==BIND` 误跳过 | **已修复** | `airoha_ppe.c:3729-3735`：`if (state == BIND && !airoha_is(ppe->eth, 7523)) goto unlock;`。 |
| P3-6 | 过期头注释/断言/SoC 措辞 | **已修复** | `airoha_eth.h:704-712` 删除矛盾的 `en7523` 说明；`737-746` 新紧凑布局注释；`748-762` 补 `etype@0x32/dest_mac_hi@0x34/vlan2@0x38/dest_mac_lo@0x3a`、`ipv6.l2.src_mac_hi@0x38`、l2 结束 0x40、`sizeof(entry)==80`；`209-216` `PPE_ENTRY_SIZE` 注释改写为 “legacy 80-byte (AN7552 & V1/V2 non-EN7523)”。 |
| P3-7 | `find_bound_flow` 只扫 0x200 未说明 | **已修复** | `airoha_ppe.c:3654-3657` 注释说明 bind 仅选 <0x200，若将来加 DDR fallback 必须扩扫描；`keepalive_refresh:3700` 也校验 `e->hash < 0x200`。 |
| P3-8 | 0x13/0x14 魔数/仅 7523 | **已修复** | `airoha_eth.h:1415-1417` 命名常量 `KEEPALIVE_UNICAST_OLD_HDR/MCAST_NEW_HDR/DUP_OLD_HDR`；`airoha_eth.c:2656-2659` 用常量；7523-only 与 V1 行为在 `2331-2347` 注释说明。 |
| P4-1..P4-6 | 计数注释、格式、dead 分支、endian、文档等 | **大部分已修复；P4-4 未改** | `airoha_eth.c:2331-2350` 注释/描述补齐；`airoha_ppe.c:44-64` 去 `(M3o)`；`debugfs.c:12` 多余空行已去；`airoha_ppe.c:169-174` `(void)ppe`；`commit_subflow_entry` 死 IPv6 分支已删；参数文档在源码注释 + 描述。**P4-4（`airoha_eth.h:485-488` “BE/LE 同 bit 编号”+ `u16` 字段的 portability 说明）未修改**（记录为 P4 残留，非功能缺陷；ARM 目标 LE）。 |

**内核补充核对（本轮新增/原 patch 中非第一轮条目）**
- 64B 槽位基础设施：`hw_to_sw_idx` 7523 → `sw_idx=hash`（`<0x8000`，`136-156`）；`sw_to_hw_idx` 恒等（`169-174`）；`get_total_num_entries` 7523=0x8000（`176-198`）；`TB_BASE` 7523 指向 `foe_dma + 0x4000*64`（1 MiB，`387-397`）；`foe_size`、`foe_flow`、`foe_check_time`、`read/commit` 全部按 0x8000×64 与 `SOC`（`2486-2541, 2659-2742, 6752-6793`）。与 `foe_dma` 的 DDR 表 `TB_BASE+(hash-0x4000)*64 == foe_dma+hash*64` 自洽。
- `hw_init` 7523 使用 stock `TB_CFG=0xef403fb4`（`TB_ENTRY_SIZE` bit3=0 → 64B）、`GLO_CFG=0x00038742`（EN 先清、循环后 “Enable PPE” 置位，`701-703`）、`L2B=0x001b077f`、`L2B_ETYPE=0x3f003f1b`、ethertype 表 `etbl[8]`（`604-626`）——均仅在 `V2 && !TUNNELS` 分支（7523/7580）并在设备终版验证（8 流 IPv4/IPv6 ~1000Mbps）。
- `commit_subflow_entry` 尾部（`2900-2903`）：`hlist_add_head` 先于 `f->type/f->hash` 赋值，但全程在 `ppe_lock` 内，`foe_flow_l2_entry_update` 同样持锁，安全。
- `flow_offload_replace` 的 `FLOW_DISSECTOR_KEY_ETH_ADDRS` 拷贝（`4088-4094`）与 `m3i-kernel.patch:543-548` 一致（M3i 已有，非本轮新引入）。

### 1.2 守护（`audit_m4_daemon.md`：P2×5、P3×6、P4×10）

| # | 发现 | 状态 | 证据（`/tmp/m3k/x3-offloadd.c` 行号） |
|---|---|---|---|
| P2-1 | 32 位时间溢出（24.85 天回跳） | **已修复** | `94` `int64_t last_tick_ms`；`103-108` `int64_t now_ms()`；`110-115` `now_s()` 直接取 `ts.tv_sec`；`1184-1188` `int64_t tms` 与 `tick((int)(tms/1000))`。主机编译 `-Wall -Wextra` 0 警告。 |
| P2-2 | 流表被微流填满 | **已修复** | `47` `SHORT_GC 5`；`983` 按 `bytes<THRESHOLD` 用 SHORT_GC；`610-626` `flow_evict_one()`（pass0 最旧未安装非 bulk → pass1 最旧未安装）；`703-710` 满表淘汰而非硬丢，仅无候选时 `n_full++`；`98/996/1062` 计数与 `state … full=… evict=…` 日志；`714` 新槽 `memset`。主机 test B1/B2/B3（2048 微流满表→新流准入、旧流淘汰、满表全 bulk 时 pass1 淘汰）通过。 |
| P2-3 | `dead=true` 永久拉黑 | **已修复** | `71-86` 删除 `dead` 字段（grep 无 `.dead`/`->dead` 引用）；`508-523` 失败 `tries++`，第 3 次 `tries=0; next_try=t+300; log "add backoff … retry in 300s"`；`784-787` 条件重试。主机 test F：t=100/120/140 三次失败 → `next_try=440`、t=200/439 不重试、t=440 tc 恢复后成功安装（`tries=0`）。 |
| P2-4 | `single=1` 守卫误报/语义不符 | **已修复** | `384-401` `refresh_sta` 不再写 `rx_bytes/rx_ts`（新 STA 从 0/0 起，跨 AP 按 MAC 结转两项）；`844-856` 仅 `rx_ts && dt>0` 且 `rx>=prev` 算 `mbps`，计数器回退 → `-1`；`875-889` `peak>=280 && mbps<120`（含 0）才 collapse，日志用 `flow_ips_disp`（IPv6 带方括号）；`x3-offloadd.conf:9-13` 注释同步改为“含 0；正常结束也删一次规则并冷却”。主机 test D/E：稳定 400Mbps 无误触；0Mbps 且 peak=400 正确 collapse；计数器回退不误触；peak<280 不 collapse；2 条 installed TCP 时不启用守卫；`refresh_sta` 不改 `rx_bytes/rx_ts`。设备 BFSU 单流真实坍缩 96Mbps(peak 490) 2s 回退、稳定本地 930Mbps 无误触（`raw/m4_fix_verify.txt:13`）。 |
| P2-5 | init `stop_service` grep 自匹配+中途重生 | **已修复** | `etc/init.d/x3-offloadd`：删除整个 `stop_service`（无 `ps|grep`、无手工 kill、无重复扫 pref）；`start_service` 增 `term_timeout 10`（`:33`）；注释说明 procd 生命周期（`:15-18`）；daemon 自清规则+自有 clsact（`1048-1064`）。设备 restart 0s、单实例、规则清干净（`raw/m4_fix_verify.txt:12`）。 |
| P3-1 | family/plen 长度校验与 uint16 回绕 | **已修复** | IPv4 `650-658`：`tot>=ihl*4+8`、`tot<=n-14`、`l4+4<=14+tot`；IPv6 `669-677`：`n>=62`、`plen==0`(jumbogram) 跳过、`uint32_t tot=plen+40`、`tot<=n-14`、`l4+4<=14+tot`、`iplen=tot`（u32）。主机 test A1-A12：padding 端口/tot=20、tot=65535、截断帧、plen=0/2/65535/65496 均拒；合法 42B/54B/带 IP options/带 padding 均收，字节按 tot/plen+40 计。 |
| P3-2 | IPv6 `plen+40` uint16 回绕/Jumbogram | **已修复** | `641` `uint32_t iplen`；`670-673` `plen==0` 直接 return 0；`tot=plen+40` u32 无回绕；主机 A10-A12 通过。 |
| P3-3 | IPv6 Fragment 首片被学习 | **已修复** | `585-606` `ipv6_l4_offset` 删除 `nh==44` 分支，44 落入 `else return 0`（注释说明与 tc-flower `FLOW_DIS_IS_FRAGMENT` 语义一致）；主机 A13（M=0/M=1/offset!=0 及带 Fragment 头）全部拒绝。 |
| P3-4 | 路由模式不恢复 RA/DHCPv6 | **已修复** | `usr/sbin/x3-mode:67-69` `do_router` 显式 `uci set dhcp.lan.ra='server'`、`dhcpv6='server'`；`112-114` `do_ap` 无备份兜底置 `disabled`。 |
| P3-5 | `relay` 被覆盖/幂等只看 ra/判据不一致 | **已修复** | `usr/sbin/x3-ipv6:40-65`：路由判据同时查 `network.wan` 与 `lan.ipaddr=192.168.2.1`（与 `x3-mode cur_mode` 一致）；`46-54` `relay|disabled` 保持不动（relay 直接 return，不覆盖）；`50` 两项都 disabled 才早退。 |
| P3-6 | 旧 overlay 升级 S35→S95 RA 窗口 | **已修复** | 新增 `etc/init.d/x3-bridge-ra`（`START=34`，`etc/rc.d/S34x3-bridge-ra` 在 `S35odhcpd` 之前）；`ensure_bridge_ra` 仅当 odhcpd 正在运行才 restart（`x3-ipv6:61-64`），S34 时只 commit，S35 直接读新配置。设备旧 overlay `ra=server` 场景 reboot 后 `ra=disabled`（`raw/m4_fix_verify.txt:10`）。 |
| P4-1 | collapse 日志 IPv6 恒 0.0.0.0 | **已修复** | `882-885` 用 `flow_ips_disp`。 |
| P4-2 | IPv6 日志无方括号 | **已修复** | `442-455` `flow_ips_disp`；add/del/collapse 各日志均用（`486-487, 535-537, 552-571`）。 |
| P4-3 | 扩展头循环 off-by-one（仅 3 个） | **已修复** | `590` `for (i=0;i<6;i++)`，可跳 5 个扩展头；注释 `583` 写明 “At most 5”；主机 A14（5 个头收、6 个头拒）通过。 |
| P4-4 | 流键不含 dmac | **已修复** | `138` 哈希加 `dmac`；`156` 相等比较加 `dmac`；`716, 720` 新流写入。主机 test C：同五元组不同 dmac = 两条流。 |
| P4-5 | UDP 非活跃也装/pref 不足不设 next_try | **已修复** | `759-767` 计数要求 active（TCP/UDP 同）；`784-787` 安装要求候选自身 active；`464-481` pref 不足两处均设 `next_try=t+5`。 |
| P4-6 | RA 脚本错误处理/原子性/模式文件 | **大部分修复；nft 非原子残留** | `x3-ipv6:25-34` `read_mode` 校验 on/prefer4（空/非法→on）、`write_mode` tmp+mv 原子；`55-64` 检查 uci set/commit 返回码、失败告警、函数显式 `return 0`；`90` apply 失败提示说明 RA 已处理；init `x3-ipv6:8-9` 校验模式。**P4-6 子项 5（`apply()` 多条 nft 非原子提交，`x3-ipv6:68-78`）未改**（见 §3 P4-2）。 |
| P4-7 | run_tc/管道/fd/SIGPIPE/clsact | **已修复** | `244-259` 循环排空 stderr（5KB 实测 rc=2、err 255B 截断；1MB rc=3 无死锁，不再 SIGPIPE 变 rc=1）；`233-237` 子进程 `close(dn)`；`1116` `signal(SIGPIPE,SIG_IGN)`；`337-347` AP 名白名单 `[A-Za-z0-9_.-]`；`1133/1143-1144` socket/bind 失败调 `cleanup()`；`1040-1044, 1055-1061` `clsact_owned` 仅删自建 qdisc。 |
| P4-8 | MAX_STA=64/容量说明 | **已修复** | `57` `MAX_STA 256`；`struct sta newsta[256]` 栈约 10KB；`bulk_*[256]` 按 `nsta` 清零。pref 200–247 独占说明在 conf/注释。 |
| P4-9 | 死代码/初始化/配置解析等 | **基本修复** | 死 `n<34` 删除；重复 `!l4` 删除；`714` `memset` 全清零；`320` `memset(cur,0)`；`1093-1098` 值裁 `\n`、`single/diag` 仅 `iv>0`；`303-407` 刷新逻辑重写。**残留**：`384` 注释仍写 “(same AP)” 但 `387-391` 只按 MAC 结转（P4 注释不符，见 §3 P4-3）；`rate_check:825` 仍未加 `cmd_out_truncated(slen)` 保护（P2-4 的子建议）。 |
| P4-10 | 注释过时（M3l/IPv4/“IPv6 不能硬件转发”） | **已修复** | 守护头 `1-10` 改 M4 双栈；`etc/init.d/x3-offloadd:2-18` 改 IPv4/IPv6 并说明 procd 停止/term_timeout/clsact；`x3-ipv6:7-17` 说明 M4 IPv6_5T ~1010Mbps、prefer4 新定位、x3_ipv6_offload 参数、bridge-ra；`x3-offloadd.conf:4-13` 双栈/含 0 语义准确。 |

### 1.3 脚本/rootfs 额外核对

- `etc/init.d/x3-ipv6` 与 `etc/init.d/x3-bridge-ra` 已**无 `USE_PROCD`**（`rc.common:121` 以 `[ -n "$USE_PROCD" ]` 判定，字符串 "0" 仍为真 → 曾覆盖 `start()`；已修）。`x3-offloadd` 保持 `USE_PROCD=1`、无自定义 `stop_service`，`rc.common:156-163` 默认 `stop()` 先空 `stop_service` 再 `procd_kill`（procd 先置 halt 再 SIGTERM）——逻辑成立。
- `ensure_bridge_ra`（`x3-ipv6:40-65`）：router 跳过（wan 或 lan.ipaddr=192.168.2.1）；`relay`/`disabled` 不动；其余（含未设→server）置 `ra=disabled`+`dhcpv6=disabled`；仅两项都 disabled 才早退；uci 返回码检查；仅 odhcpd 运行才 restart；`ps | grep -q "[o]dhcpd"` 用 `[o]` 规避自匹配。
- `S34x3-bridge-ra` < `S35odhcpd` 顺序正确；`S95x3-ipv6`、`S96x3-offloadd` 保留。
- rootfs `etc/config/dhcp`: `ra disabled` / `dhcpv4 server` / `dhcpv6 disabled`；`etc/x3-ipv6.mode` = `on\n`；`x3-mode`: `do_router` 置 server、`do_ap` 兜底置 disabled。

---

## 2. 新代码/回归审查（重点项逐项）

1. **keepalive refresh 锁/生命周期/重提交**：
   - 调用点在 `airoha_qdma_rx_process` 完成整帧组装后、`eth_type_trans` 已把 `skb->data` 拉到 L3、`whnat` push ETH_HLEN 之前（`airoha_eth.c:2656`），与 `airoha_ppe_check_xpon_skb` 的 skb 状态一致；`skb_find_tuple` 的 fixed offsets/brute scan 可找 IP 头。
   - `ppe_lock` 下遍历 `foe_flow[0..0x1ff]`；`flow_offload_destroy`→`remove_entry` 也在 `ppe_lock` 下摘链并置 INVALID，之后才 `kfree(e)`（`airoha_ppe.c:2837-2853, 4455-4475`），不存在 UAF；`commit_entry` 在 `ppe_lock` 内调用与 `insert_entry`/`check_lro` 相同，7523 下 `flow_stats_update` 因 `CONFIG_NET_AIROHA_FLOW_STATS` 未开（且 7523 `ppe_stats_entries=0`）立即返回；`commit_sram_entry` 的 `read_poll_timeout_atomic(..., false)` 为原子等待（≤100us），softirq 内安全。性能上每 keepalive 包做 512 桶扫描 + 16 次 MMIO + SRAM commit（设备 11.5k/s 实测稳定、吞吐 1010-1035Mbps），属 P4 可优化项（可先按 hash V 直接定位桶，或按 RX hash 缓存）。
   - **残留（P4）**：refresh 只 `|= KEEPALIVE`，未像 bind 那样强制 `state=BIND/TTL=0`；正常 bind 后 `e->data.ib1` 已是 BIND，但若 `flow_entry_update` 曾同步到 UNBIND 状态，极端时序下会以 UNBIND 状态重提交（硬件本来也已 UNBIND，不构成回退）。另外 `find_bound_flow` 在 refresh 中固定 `gem=AIROHA_PPE_RX_GEM_NONE`，对 xPON 且有 VLAN path 的流（`vlan_match` 要求 `ingress_xpon==from_xpon`）不会刷新；X3 为以太/AP 桥接，非 xPON 场景无影响（`airoha_ppe.c:3699`）。
2. **`flow_evict_one` / `flow_count` / 哈希链**：仅选 `!installed`；最多 48 条 installed（pref 200..247），满表 2048 必有 ≥2000 可淘汰；`flow_release` 先 `flow_unlink`（用未清零字段算桶）再 memset、`pref=-1, chain=-1`、`flow_count--`；随后 `flow_alloc`+`flow_link`+`flow_count++` 保持 2048；`n_evict/n_full` 语义正确。主机 test B 全过（含 pass0/pass1）。`flow_evict_one` 淘汰非 installed 流不触碰任何 pref/规则，安全。
3. **速率守卫语义 vs conf**：实现 `mbps<120`（含 0）且 `peak>=280` 才 collapse，与更新后的 `x3-offloadd.conf:9-13` 一致；`mbps=-1`（首拍/回退/重置）不更新 peak、不 collapse；`rate_peak` 仅在 `n==1`（该 STA 仅 1 条 installed TCP）时更新。主机 test E 五种场景全过；设备 BFSU 真坍缩捕获 + 稳定本地流无误触。**注意**：round-1 报告建议的“rx==prev 时清 peak 且不 collapse”未被采纳，改为文档明确“含 0，正常结束删一次并冷却 300s”——属显式设计决策，非缺陷。
4. **IPv4/IPv6 长度校验**：合法帧（min 42B、带 padding、带 IP options、TCP/UDP 任意 0..1500 payload）均接受；padding 端口/tot 伪造/截断/jumbogram/plen 回绕均拒。**轻微不对称（P4）**：IPv4 要求声明 L4 ≥8B（`tot >= ihl*4+8`），IPv6 只要求端口 4B 在声明载荷内（`l4+4 <= 14+tot`），故 `plen=4`、`n=62` 的畸形帧会被学习（主机 A9 实测 handle_frame=1）；不越界、无安全影响（规则仍只重定向到该 STA 的 AP）。
5. **IPv6 扩展头循环**：`i<6` 实际支持 5 个扩展头，与注释一致；每步 `n<off+2`/`off<=l3+40+128`/`n<off` 边界完整；AH/ESP/ICMPv6/NoNext/44 全部拒绝；`l4+4<=14+tot<=n` 保证端口读取不越界。主机 A13-A17 通过。
6. **`flow_offload_replace` 7523 拒绝项**：`BRIDGE`（`4140-4144`）与 `!x3_ipv6_offload` 的 `IPv6_ROUTE_5T`（`4149-4154`）均在 action/prepare 前返回 `-EOPNOTSUPP` 并带 extack；`insert_entry`/`find_bound_flow`/`check_lro`/`keepalive_refresh` 均按参数门控，无漏网路径（grep 核对全部 `READ_ONCE(x3_ipv6_offload)` 点）。
7. **`check_lro` 门控**：`airoha_ppe.c:3375-3380` 在 prepare 前跳过；IPv4 LRO 不受影响（`x3_ipv6_offload` 仅 7523 IPv6）。
8. **`commit_subflow_entry` 调用方**：仅 `insert_entry` 非 7523 路径（`3834-3841`）；返回 err 被记录 `dev_dbg`；`f` 仅在 commit 成功后挂链；`e->type != FLOW_TYPE_L2`/`type != BRIDGE` 均早退并 `kfree(f)`。
9. **`clsact_owned` + init 不再预加 clsact**：daemon `setup()` 自行 `tc qdisc add` 并记 `clsact_owned`（成功才置 1）；`cleanup()` 仅自建才删；若 qdisc 已存在（上次 kill -9/用户自建）→ `owned=0` 保留（不误删用户 qdisc；残留空 clsact 无害，P4 备注）。init 无任何 `tc qdisc add`（已核对）。
10. **`run_tc` 排空**：循环读至 EOF；`errlen` 满后走 sink 继续排空；子进程 rc 保留；无 EINTR 重试（P4：SIGTERM 打断 read 时日志截断，不影响退出流程）。
11. **多播哈希计算**：IPv6 `kw[4]` = `dest_ip[0]`（0xff…），IPv4 `kw[1]` = `dest_ip`（0xe…）；与 `stock_foe_entries.csv` 18/18、12/12 结论一致；实测源码枚举核对无误。

---

## 3. 仍存在 / 新发现问题清单

### P3（新，非目标 SoC 回归）

- **P3-1 EN7580 共享 7523 stock 分支被误清 `TB_ENTRY_SIZE`（64B vs 驱动 80B）**
  - 位置：`drivers/net/ethernet/airoha/airoha_ppe.c:507-520, 584-590`（`else if (ppe_version & AIROHA_FOE_V2)` 分支同时覆盖 EN7523 与 EN7580：`airoha_en7523_soc_data`=V2|NPU、`econet_en7580_soc_data`=V2，仅有 TUNNELS 的 7552/7581/7583 走另一分支）。
  - 问题：修复轮删除了原先 `airoha_fe_set(eth, REG_PPE_TB_CFG(i), PPE_TB_ENTRY_SIZE_MASK)`（强制 80B），使 `TB_CFG=0xef403fb4`（bit3=0）保持 64B；该修改对 7523 正确，但 7580 的 `PPE_ENTRY_SIZE_SOC()` 仍返回 80、`get_total_num_entries`/`foe_size`/`hw_to_sw_idx` 全按 80B 布局，硬件会按 64B 索引而软件按 80B 写 → 7580 offload 失效（无内存破坏；仅非目标 SoC，X3/EN7523 不受影响）。
  - 建议：改为 `if (!airoha_is(eth, 7523)) airoha_fe_set(eth, REG_PPE_TB_CFG(i), PPE_TB_ENTRY_SIZE_MASK);`（或仅对 7523 写 stock 64B 寄存器组）。

### P4（残留/新发现，低危）

1. **P4-1（P3-3 部分修复）debugfs 仍打印假 MAC**：`airoha_ppe_debugfs.c:251-256, 275-282` 先把 `h_source[4..5]=0`、随后 `*(__be32*)h_source = cpu_to_be32(l2->src_mac_hi)`，对 7523 IPv6 仍输出 `eth=02:02:eb:4b:5d:03->…`（再追加 `smac_id=16 pppoe=0`），与注释声称“不再显示假 MAC”不符；建议 7523 IPv6 省略 `eth=%pM` 的源 MAC（或输出 `smac_id/pppoe` 替代）。
2. **P4-2（P4-6 子项 5 未修）`x3-ipv6 apply()` nft 多命令非原子**：`usr/sbin/x3-ipv6:68-78` 依次 `nft add table/chain/4 rules`；中途失败可能留下半套表，`status` 以 `grep -c drop` 计数会显示 1..3。建议 `nft -f -` 单批提交或临时表名构建后 swap。
3. **P4-3（P4-9 子项）`refresh_sta` 注释与代码不符**：`x3-offloadd.c:384` 写 “(same AP)”，`387-391` 实际只按 MAC 结转（跨 AP 漫游继续沿用采样，行为更优但注释误导）。
4. **P4-4 `rate_check` 未加截断保护**：`x3-offloadd.c:825` 未检查 `cmd_out_truncated(slen)`（`refresh_sta:366` 有）；MAX_STA=256 时 `iw station dump` 接近/超过 256KiB 上限会被截断，仅导致本轮部分 STA 无采样（下一拍 dt=2 仍可算），无安全影响。
5. **P4-5 IPv6 声明载荷最小长度只校验 4B**：`x3-offloadd.c:676` `l4+4 <= 14+tot`；IPv4 `:655` 要求 `ihl*4+8`。`plen=4..7` 的畸形 IPv6 UDP/TCP 会从截断的 L4 头读端口并学习（主机 A9：`plen=4, n=62 → handle_frame=1`）；建议改为 `l4+8 <= 14+tot`（或按 L4 最小头）。
6. **P4-6 `x3_ipv6_offload` 仅启动时读取一次**：`x3-offloadd.c:1117-1128`。运行中 `echo 0 > param` 后，守护仍会为 IPv6 流尝试 `tc filter add`（内核 `flow_offload_replace` 现会 `-EOPNOTSUPP` 拒绝），导致每流每 300s 一次 `add pref=… failed`/`add backoff` 重试与日志，直到守护重启；若用户不重启，现有 IPv6 规则 TTL 60s 后自然回落 CPU。内核侧行为一致且设备验证 `x3_ipv6_offload=0` 启动日志 `ipv6=0` 无规则/条目；建议 `rate_check`/`tick` 周期性重读参数或文档明确“改参数后需重启守护”。
7. **P4-7 `setup()` 残留死局部变量/错误路径**：`x3-offloadd.c:1016-1018, 1035-1038` `args`/`err` 未使用仅 `(void)`；`int st` 未初始化（waitpid 失败时不用，但不清）；`fork()<0` 时仍 `waitpid(pid=-1,...)` 等任意子进程；`pipe(pfd)` 失败静默跳过模块加载。建议清理。
8. **P4-8 `ipv6_l4_offset` 注释重复**：`x3-offloadd.c:577-584` 旧两行注释未删，紧接新注释块（同一函数两段说明）。
9. **P4-9 `run_tc` read 未处理 EINTR**：`x3-offloadd.c:249-255` `read` 返回 -1/EINTR 即 break；SIGTERM 打断时 stderr 截断（不影响 stop 清理）。可加 `if (r < 0 && errno == EINTR) continue;`。
10. **P4-10 内核 `hw_init` memset 覆盖一半**：`airoha_ppe.c:378` 7523 `memset(ppe->foe, 0, 16384*64=1MiB)`，只覆盖 SRAM 影子+未用洞 `0x000..0x3fff`，实际 DDR 影子 `[1MiB,2MiB)` 依赖 `dmam_alloc_coherent` 零页（round-1 已核实 ARM32 DMA 清零，当前设备正常）。建议改为 `memset(ppe->foe, 0, foe_size)`（`2MiB`）以防未来换分配路径。
11. **P4-11 产物/脚本小项**：
    - `out/build/SHA256SUMS.txt` 中 `./build-m4.log` 校验失败（日志在生成 SHA256SUMS 后追加了刷写/postcheck 记录），其余 33 项 `OK`；建议重生成或从清单移除该日志。
    - `etc/init.d/x3-bridge-ra` 声明 `STOP=99`、`x3-offloadd`/`x3-ipv6` 声明 `STOP=10`，但 `etc/rc.d` 无对应 `K*` 链接（`x3-offloadd`/`x3-ipv6` 为 M3l 既有；关机由 procd 结束进程，无功能影响）。
    - `x3-ipv6:51-54` relay 分支注释“仅当其 dhcpv6 也是 server 时不动它”表述混乱（代码对 relay 无条件返回）；`x3-ipv6:14` 注释未提 `lan.ipaddr=192.168.2.1` 路由判据。
    - 慢/附带：`hw_init` stock 寄存器组（含新 L2B/etbl/TB_ENTRY_SIZE）在 7523/7580 共享分支，除 P3-1 外均为第一轮前的既有设计；若未来维护 7580 应整体按 SoC 拆分。
    - `x3-offloadd.c:905` `(void)t;`（reconcile 未用参数）、`on_sig` `(void)sig` 为可接受风格项；`struct flow.first` 只写不读（既有）。

---

## 4. 编译与产物一致性（实测）

| 检查 | 结果 |
|---|---|
| daemon 交叉编译 `arm-openwrt-linux-muslgnueabi-gcc -Os -static -Wall -Wextra -o /tmp/x3d_test /tmp/m3k/x3-offloadd.c` | **exit 0，0 warning**；加 `-Wpedantic -Wshadow -Wformat=2 -Wundef -fsyntax-only` 也 0 warning |
| `strip` 后 sha256 | `/tmp/x3d_test.strip` = `cf5a62c217deef93f5c687d05996750911eeaff00d95aa7be2093b6a93678a91`（82,732B）= `m4-rootfs/usr/sbin/x3-offloadd` = `out/build/x3-offloadd` = `m3-work/m4/x3-offloadd` = `/tmp/m3k/x3-offloadd.strip` |
| 源文件一致性 | `/tmp/m3k/x3-offloadd.c` = `out/build/x3-offloadd.c` = `m3-work/m4/x3-offloadd.c`，sha `542c87f0…`，37,075B；`/tmp/m3k/x3-offloadd.c.m4`（第一轮审核源码）sha `ad80a3ed…`，本报告 diff 基于二者 |
| `sh -n` | `etc/init.d/x3-offloadd`, `x3-ipv6`, `x3-bridge-ra`, `x3-mode`, `x3-wifi24`, `odhcpd`, `etc/rc.common`, `usr/sbin/x3-ipv6`, `x3-mode` 全过 |
| `m4-kernel.patch` 与工作树 | `git apply --check -R out/build/m4-kernel.patch` **OK**；`git diff`（4 文件）与 `out/build/m4-kernel.patch`、`m3-work/m4/m4-kernel.patch` **逐字节相同**，sha `4510971d…`，1,155 行，45,339B |
| 内核构建一致性 | 未重跑 make（避免改动构建树）。对象 mtime：`airoha_eth.o` 00:21:12 > `airoha_eth.c` 00:18:18、`airoha_eth.h` 00:18:02；`airoha_ppe_debugfs.o` 00:21:06 > `airoha_ppe_debugfs.c` 00:21:02；`airoha_ppe.o` 00:57:22 > `airoha_ppe.c` 00:57:04；`vmlinux` 00:57:32.645 < `Image` 00:57:32.857；`kernel.config` `CONFIG_WERROR=y`、`CONFIG_NET_AIROHA=y`；`build-m4.log` 记载 `Image 2e3d197d…` |
| rootfs/out/m4 一致性 | `out/build/{x3-bridge-ra.init,x3-ipv6,x3-ipv6.init,x3-mode,x3-mode.init,x3-offloadd,x3-offloadd.c,x3-offloadd.conf,x3-offloadd.init,x3-wifi24.init,m4-kernel.patch}` 与 `m4-rootfs` 对应文件（或 `/tmp/m3k`）全部 `cmp` 相同；`Image` 2e3d197d…、`root.squashfs` 8ecb79e2… 在 `out/build`、`m3-work/m4` 一致 |
| squashfs 内容 | `unsquashfs4` 解包 946 文件 == `m4-rootfs` 946 文件；`etc/init.d/{x3-offloadd,x3-ipv6,x3-bridge-ra}`, `usr/sbin/{x3-ipv6,x3-mode,x3-offloadd}`, `etc/x3-offloadd.conf`, `etc/config/dhcp`, `etc/x3-ipv6.mode`, `rc.d/{S34x3-bridge-ra,S95x3-ipv6,S96x3-offloadd}` 与 `m4-rootfs` 逐字节相同 |
| `SHA256SUMS.txt` | 34 项中 33 项 OK，仅 `./build-m4.log` FAILED（日志后追加内容所致，见 P4-11） |

---

## 5. 主机动态测试（临时副本，未改源码）

- **ASan+UBSan mock harness**（`/tmp/x3test/harness.c` include 源码副本，仅 mock `run_tc`/`run_cmd_capture`）：**56 PASS / 0 FAIL**，覆盖：
  - IPv4/IPv6 长度校验（A1-A20：合法 min/options/padding 收；padding 端口、tot=20、tot=65535、截断、plen=0/2/65535/65496、Fragment M=0/M=1/offset、6 个扩展头、AH/ESP/ICMPv6、VLAN、非 STA dmac 拒；5 个扩展头收；`ipv6_enabled=0` 跳过）；
  - 满表淘汰（B1-B3：2048 微流→新流准入且淘汰最旧；全 bulk-uninstalled 满表→pass1 淘汰最旧 bulk）；
  - dmac 键（C1）；`refresh_sta` 不改 `rx_bytes/rx_ts`、新 STA 从 0/0 起（D1-D2）；
  - single 守卫（E0-E15：稳定 400Mbps 无误触；0Mbps+peak400 正确 collapse 并冷却 300s；计数器回退 `-1` 不误触；peak<280 不 collapse；2 条 installed TCP 不启用）；
  - 失败长退避（F1-F6：3 次失败→`next_try=t+300`、`tries=0`；期内不重试；到期 tc 恢复后成功安装，无永久 dead）。
- **真实 `run_tc` 管道测试**（仅将副本 `TC_PATH` 指向假 `tc`）：5KB stderr + exit 2 → `rc=2`、`err` 255B 截断（旧版 rc=1/23B）；1MB stderr + exit 3 → `rc=3`、无死锁/无 SIGPIPE 杀子进程。
- **限制**：无设备连接，未复跑真机 76s keepalive 长流/`single` 回归/x3-mode 切换；上述结论以 `raw/m4_fix_verify.txt` 终版设备记录与代码静态核对为准。`x3-mode`/`x3-ipv6` 脚本未做真机 `reboot` 验证（仅有报告中的 #2/#3 刷写记录）。

---

## 6. 建议（发布前，均为小改/可选）

1. **修 P3-1**：`airoha_ppe.c:589-590` 对 `!airoha_is(eth, 7523)` 恢复 `TB_ENTRY_SIZE=1`（或整个 stock 寄存器组按 SoC 拆分），避免 EN7580 语义错位。
2. 可选 P4 快修：debugfs 7523 IPv6 不再打印假源 MAC（P4-1）；`rate_check` 增 `cmd_out_truncated`（P4-4）；IPv6 L4 最小 8B（P4-5）；`x3-ipv6 apply()` 改 `nft -f -`（P4-2）；清理 `setup()` `(void)args/err` 与重复注释（P4-7/8）；重生成 `SHA256SUMS.txt` 或移除 `build-m4.log`（P4-11）；`hw_init` memset 用 `foe_size`（P4-10）。
3. 文档：`x3_ipv6_offload` 运行期修改需重启守护（P4-6）；`refresh_sta` “(same AP)” 注释（P4-3）；`x3-ipv6` relay 注释（P4-11）。

（报告完。所有临时文件位于 `/tmp/x3test`、`/tmp/x3d_test*`、`/tmp/sqcheck_m4`；未改动被审源码/rootfs/仓库/设备。）
