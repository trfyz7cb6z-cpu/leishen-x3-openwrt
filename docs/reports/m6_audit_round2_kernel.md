# M6 终版 #3 内核/PPE 补丁独立复审（Round-2）

- 复审员：audit3-kernel（独立内核/PPE 复审）
- 被审对象：`<workspace>/m3-work/src/kernel-git` 的 `git diff`（相对 HEAD `90c10c1bc`），与
  `<workspace>/x3-owrt/out/build/m6-kernel.patch` **逐字节一致**
  （sha256 `0aad78036b10dca00cca389abd9f218937ec2f5511f4d1ca9f7c83dd0b371b96`，66,894 B，4 文件 891+/182-）。
- 基线说明（重要）：
  - HEAD `90c10c1bc` == R1 审计的 M5 源码（与 `/tmp/m5audit_r1/kernel/orig/*` 逐字节一致；已核对 `airoha_eth.c`、`airoha_ppe.c`）。
  - `/tmp/m6plan/*.before_m6` **不是 M5 基线**，而是一个中途 M6 快照（11:23，已含 7523 64B/ETBL/stock 寄存器等改动，但尚无 `foe_bind` 摘链、`keepalive_refresh` 限频、`flush_owner`、`flow_stats_update` 等）。本报告所有 "R1/M5 原行为" 均以 `git show HEAD:<file>` 为准，不以 `before_m6` 为准。
- 范围：4 个改动文件全量 diff 逐块审查 + R1 22 项逐条核对 + 并发/锁/生命周期/32 位回卷/字节序/统计语义专项。未修改任何被审文件；未 ssh/adb 真机。工作产物在 `/tmp/audit3_kernel_work/`。
- 结论先行（详见文末结构化总结）：**NO-GO**（新增 2 项 P1：未绑定/掉绑流致 nft flowtable 永不超时；flow block owner 用 netdev 指针导致 nft flowtable 与 tc flower 互相误清流；另有 R1 P2-6 未闭环、P2-5 改法错误等）。

---

## 0. 关键机制核对（先给结论，证据在后文）

### 0.1 `flow_stats_update` 语义（任务书第 3 项）
内核 `include/net/flow_offload.h:553-569`（本树）：
```c
static inline void flow_stats_update(struct flow_stats *flow_stats,
                                     u64 bytes, u64 pkts, u64 drops,
                                     u64 lastused, enum flow_action_hw_stats used_hw_stats)
{
    flow_stats->pkts  += pkts;
    flow_stats->bytes += bytes;
    flow_stats->drops += drops;
    flow_stats->lastused = max_t(u64, flow_stats->lastused, lastused);
    WARN_ON(used_hw_stats == FLOW_ACTION_HW_STATS_ANY);
    flow_stats->used_hw_stats |= used_hw_stats;
    flow_stats->used_hw_stats_valid = true;
}
```
- 参数顺序是 **(bytes, pkts, drops, lastused, flags)**；M6 调用 `flow_stats_update(&f->stats, db, dp, 0, ...)` 中 `db=bytes 增量`、`dp=packets 增量`，顺序正确。
- `f->stats` 在 `nf_flow_offload_tuple()` 里由 `struct flow_cls_offload cls_flow = {};`（`net/netfilter/nf_flow_table_offload.c:931`）零初始化后传入，`flow_stats_update` 是**累加**语义；驱动算的是自上次查询以来的增量（`stats.packets - e->stats.packets`），所以 nft 侧 `flow_offload_work_stats()`（`nf_flow_table_offload.c:1032-1046`）拿到的 pkts/bytes 就是增量，再 `nf_ct_acct_add()` 加到 ct，**不会重复累加**；与 M5 的 `f->stats.pkts += delta` 等价。
- `FLOW_ACTION_HW_STATS_DELAYED` 是单 bit（`flow_offload.h:212-220`），不是 `ANY`，不会触发 `WARN_ON`；`used_hw_stats_valid=true` 是期望行为。
- `flow->timeout` 更新链（`nf_flow_table_offload.c:1038-1042`）：
  ```c
  lastused = max_t(u64, stats[0].lastused, stats[1].lastused);
  offload->flow->timeout = max_t(u64, offload->flow->timeout,
                                 lastused + flow_offload_get_timeout(offload->flow));
  ```
  `flow->timeout` 是 `u32`（`include/net/netfilter/nf_flow_table.h:192`），`nf_flowtable_time_stamp = (u32)jiffies`；`offload_timeout` 默认 30s（`nf_conntrack_proto_tcp.c:1658`、`udp.c:278`）。**`lastused` 实际按 jiffies 低 32 位使用**（取 max 后在赋值 u32 时截断，模 2^32 语义自洽）。
- 因此本项“调用本身的参数/累加语义”**正确**；真正的问题在于未绑定分支把 `lastused` 报成 `jiffies`（见 NEW-1）。

### 0.2 `flush_owner` 的 rhashtable 迭代器用法（任务书第 3 项）
本树 `lib/rhashtable.c:657-959`：
- `rhashtable_walk_enter()` 把 `iter->walker` 挂到当前 `tbl->walkers`；`walk_start` 取 RCU、把 walker 从 walkers 摘除；`walk_next` 在表 resize 时返回 `ERR_PTR(-EAGAIN)` 并把 `walker.tbl` 指向 future_tbl/slot=0，**下一次调用即从新表继续**；`walk_stop` 在 table 未进入 `call_rcu` 释放时把它挂回 `walkers` 并 `rcu_read_unlock`；`walk_exit` 摘链。
- M6 `flush_owner`（`airoha_ppe.c:4650-4689`）每轮 `enter→start→next...→stop→exit` 成对调用，遇 `IS_ERR(e)`（仅 -EAGAIN）置 NULL 后继续下一次 `walk_next`，**迭代器配对/重试语义正确**；`rhashtable_walk_*` 不分配内存、不睡眠（只取内部 spinlock/RCU），`kfree`/`mutex_lock` 在无 spinlock 持有下调用。
- 正确性问题不在 walker API，而在 **owner 选择与并发保护域**（NEW-2）以及 O(n²) 遍历（NEW-5）。

---

## 1. Round-1 22 项逐条闭环核对（先给表，证据见 §2 对应条目）

| 编号 | R1 概要 | 状态 | 说明/证据 |
|---|---|---|---|
| P1-1 | keepalive 刷新风暴（每副本 512 桶+16 MMIO+100µs） | **已闭环** | `eth.c:2656-2672` 每副本仅原子计数+`dev_dbg`+free；`ppe.c:3765-3807` 改为全局 `ka_last_try` ≤20 次/s（`HZ/20`）+每流 `last_ka` ≤1 次/20s + FE 读回核对；`eth.c:22-41`/`ppe.c:3750-3764` 注释按原厂“不写表/硬件自刷时间戳”更正。代价：20 次/s × ~150µs ≈ 0.3% CPU，可接受。残余：xPON 入向流 refresh 永不命中（NEW-4，P3）。 |
| P1-2 | `e->hash` 不核对槽归属即整槽覆盖/清 INVALID、`flow_entry_update` 置 hash 不摘链 | **已闭环（7523）** | keepalive 读回核对 state+compare（`ppe.c:3787-3804`）；remove_flow 清槽前核对（`ppe.c:2817-2836`）；entry_update 7523/7552 UNBIND/INVALID/失配→hash=0xffff+state=BIND+摘链挂 pending（`ppe.c:4082-4097`）；`foe_bind` 读实时 SRAM 4 槽 + 选槽后摘走同槽旧主（`ppe.c:3624-3682`）。残余：`compare_entry` 不比较 PPPoE/VPM/VLAN_LAYER（P4-新）；非 7523/7552 SoC 未改。 |
| P1-3 | 未绑定流 `jiffies - idle*HZ` 下溢致 nft 立即过期 | **部分闭环（下溢消除，但引入 NEW-1）** | `ppe.c:4729-4741` 对 `e->hash==0xffff` 直接报 `jiffies`；绑定流 `idle` 钳位 `<= (u32)jiffies/HZ`（`ppe.c:4742-4759`）。但未绑定分支 `lastused=jiffies` 使 nft `flow->timeout` 每次 stats 都被续到 `now+30s`，空闲/掉绑流**永不超时**（NEW-1，P1）。 |
| P2-1 | 7523 用 RX hash 做 100ms 节流键导致饥饿 | **已闭环** | `ppe.c:5016-5023` 7523 跳过 `foe_check_time`；节流改为 `insert_entry` 内每流 `last_rebind` 0.5s（`ppe.c:3839-3849、3894-3902`），带 `!=0` 守卫避开 INITIAL_JIFFIES 负窗口。 |
| P2-2 | UNBIND 8 位时间戳 mod256 使 lastused 回卷变新 | **已闭环** | `ppe.c:4750-4752` 非 BIND/FIN 且 idle<256 → idle=256；更关键是 `flo_entry_update` 不再把 UNBIND/INVALID state 写入 `e->data.ib1`（`ppe.c:4082-4097`），UNBIND 8 位时间戳不再参与计算。 |
| P2-3 | packets/bytes=0 根因确认（非越界；监控面） | **未闭环（仅监控面，可接受取舍）** | 根因仍为 `CONFIG_NET_AIROHA_FLOW_STATS` 未开且 7523 无 stats 表（`ppe.c:93-102、2395-2405`；`kernel.config` 已核对未开）；debugfs 仍打印 `packets=%llu bytes=%llu`（`airoha_ppe_debugfs.c:284-287`），未按 K7 加 `n/a` 标注。非功能缺陷，但建议一行注释/标注；见 §2 P2-3。 |
| P2-4 | 7523 开启 LRO 时 `check_lro` 用 RX hash 写槽/污染 DDR | **已闭环** | `ppe.c:3395-3399` 7523 直接 return；`eth.c:8571-8574` 7523 从 `hw_features` 去掉 `NETIF_F_GRO_HW`（且 `AIROHA_HW_FEATURES` 不含它，默认/用户都无法开启）。残余：`check_lro` 内 7523 死分支、`eth.c:2606-2610` 仍每包调用后立刻返回（P4）。 |
| P2-5 | 非 v1 IPv6 端口 mangle 被静默忽略仍报 in_hw | **未闭环（且 M6 改法方向错误）** | M6 在 mangle 循环后新增 `set_ipv6_tuple` 回填（`ppe.c:4524-4531`），但 IPv6_5T 64B 条目**没有 `new_tuple` 改写区**（`airoha_eth.h:664-724`），唯一的 `ports` 字就是匹配键；把改写后端口写回键 = 改了匹配端口，硬件既匹配不到原端口也不可能做端口改写。正确修复仍是 R1 建议：IPv6_5T 上 TCP/UDP mangle 一律 `-EOPNOTSUPP`。见 NEW-3。 |
| P2-6 | 非 xPON VLAN 规则丢 tag 匹配/剥离（VLAN_POP 空操作） | **未闭环（新增的拒绝守卫是死代码）** | `ppe.c:4392-4403` 的守卫条件依赖 `vlan_path.match_tagged/output_tagged/logical_vlan_pop`；但 `airoha_ppe_vlan_path()` 在 `!airoha_ppe_vlan_affected(path)`（= 非 xPON ingress 且非 xPON egress，`ppe.c:919-922、1087-1088`）时**提前 return 0**，上述字段在非 xPON 场景恒为 false；`FLOW_DISSECTOR_KEY_VLAN` 解析与 VLAN_POP/PUSH 动作循环都在该 return 之后。→ 非 xPON tagged 规则仍被放行；`FLOW_ACTION_VLAN_POP` 仍 `break` 空操作（`ppe.c:4333-4334`）。见 NEW-4。 |
| P3-1 | 部分掩码 mangle/未验全 1 匹配掩码 | **已闭环（7523）** | `mangle_ports` 校验 mask∈{0x0000ffff,0xffff0000,0xffffffff}（`ppe.c:782-812`）；`mangle_ipv4` 仅接受 raw mask 0/0xffffffff（`ppe.c:815-825`）；7523 的 basic/ports/IPv4/IPv6 精确掩码校验（`ppe.c:4207-4213、4426-4434、4447-4455、4467-4475`）。非 7523 非 v1 SoC 仍未校验（范围外残余）。 |
| P3-2 | 非 v1 未强制 redirect（odev==NULL → PSE_PORT=0） | **已闭环（7523）** | `ppe.c:4369-4376` 7523 非 bridge 且 `!odev` → `-EOPNOTSUPP`。 |
| P3-3 | 非 v1 `FLOW_BLOCK_UNBIND` 不清旧 flow block 的流 | **部分闭环（有严重副作用 NEW-2）** | 新增 `e->owner`（`eth.h:918；ppe.c:4539`）与 `flush_owner`（`ppe.c:4650-4689`），在 `eth.c:7986-7995` 与 `ppe.c:6864-6872` 的 UNBIND 调用。功能存在但：① Path A owner 用 netdev 指针 → 同 netdev 上 nft flowtable 与 tc flower（及多 block/multi-flowtable）owner 冲突、互相误清（NEW-2，P1）；② 每删一条重新 walk，O(n²)（NEW-5，P3）；③ 非 7523/7552 流被 entry_update 移到 pending 的回归（NEW-6，P3）。 |
| P3-4 | 7523 `foe_bind` 无条件清 TTL bit，路由不递减 TTL | **未修** | `ppe.c:3692` 仍 `e->data.ib1 &= ~AIROHA_FOE_IB1_BIND_TTL; /* TTL=0 like stock */`（HNAPT 与 IPv6_5T 一律）。可接受为“stock 对齐取舍”但需书面说明；否则按 P3 待修。 |
| P3-5 | HNAPT `match_skb_tuple` 同时看 new_tuple 可绑非当前 skb 键 | **未修** | `ppe.c:3513-3537` 未改，HNAPT 仍 `orig || new`。M6 新 `find_bound_flow`/keepalive 继承该行为；现 `foe_bind` 始终用 `e->data`（orig 键）提交、keepalive 有 compare 兜底，故影响限于错误 e 被重复重绑/占槽，不再跨流覆盖；建议 7523 只按 orig 匹配。 |
| P3-6 | `x3_ipv6_smac_id` `&0x1f` 折返 | **已闭环** | `ppe.c:159-174` `v<0 || v>0x10 → 0x10`，无位掩码。 |
| P4-1 | 过时/误导注释（hw_init 80B、keepalive 原厂行为） | **部分闭环** | `ppe.c:3749-3764` keepalive 注释已更正为“原厂不写表”；但 `eth.c:2337` 新注释仍写 “PpeKeepAliveHandler refreshes the FoE timestamp first”（与 R1 反汇编及 `ppe.c:3770-3772` 自相矛盾）；`ppe.c:582-584` 旧 80B 注释仍在（与 `ppe.c:585-588`/`604-609` 新 NOTE 矛盾）。 |
| P4-2 | `x3_drop_ka=0` 语义提示 | **已闭环** | `eth.c:2350` MODULE_PARM_DESC 已明示 “0 = A/B diagnostic, lets duplicates reach the stack”。 |
| P4-3 | 7523 `foe_flow` 分配 128 KiB(order-5) 只用前 512 桶 | **未修（128 KiB，order-5）** | `ppe.c:7010-7013` 仍 `devm_kcalloc(eth->dev, ppe_num_entries=0x8000, sizeof(struct hlist_head))`；ARM32 上 `hlist_head`=4B → 128 KiB（order-5 连续页）；`foe_bind`/`find_bound_flow` 仍只用 0..0x1ff（实际 2 KiB）。可用 `kvmalloc_array` 或仅分配 512 桶（pending 用独立链表）。 |
| P4-4 | `flow_offload_stats` 未用 `flow_stats_update` | **已闭环** | 两个分支都改用 `flow_stats_update`（`ppe.c:4739-4740、4767-4768`）。 |
| P4-5 | debugfs IPv6 分支覆盖范围说明 | **已闭环（说明）** | `airoha_ppe_debugfs.c:248-266` 新增 7523 64B 紧凑 IPv6 布局说明与 `smac_id/pppoe` 打印；对非 7523 的 3T/6RD 仍按旧布局 `hwe->ipv6.l2`（原 3T/6RD 条目在 7523 不会绑定，非 7523 SoC 无 64B 布局，原 `en7523` 成员已删）。 |
| P4-6 | 非 WED/非 DSA 有线出口 `etype=ETH_P_IP` 观察项 | **未改（观察项，可接受）** | `ppe.c:2198` 仍 `l2->etype = ETH_P_IP`；R1 已判定不影响匹配/实测正常；保留为观察项。 |
| P4-7 | deinit `rhashtable_destroy` 不逐个释放 | **未修（可接受：内置 =y，仅卸载/错误路径）** | `ppe.c:7171-7174` 附近未变；正常 `DESTROY`/`flush_owner` 已释放。 |

统计（准确计数见文末 §5）：
- **已闭环 11 项**：P1-1、P1-2、P2-1、P2-2、P2-4、P3-1、P3-2、P3-6、P4-2、P4-4、P4-5
- **可接受取舍（不改代码，需书面注明）3 项**：P2-3（监控面）、P4-6（观察项）、P4-7（内置模块不卸载）
- **部分闭环 3 项**：P1-3（下溢消除但引入 NEW-1）、P3-3（flush 已加但 owner 冲突 NEW-2 + O(n²) NEW-5 + 非 7523 回归 NEW-6）、P4-1（注释部分更正）
- **未闭环 5 项**：P2-5（改法错误，NEW-3）、P2-6（守卫死代码，NEW-4）、P3-4（TTL 仍旧清）、P3-5（HNAPT 仍匹配 new_tuple）、P4-3（foe_flow 仍 order-5 128 KiB）
- 合计 11+3+3+5 = 22。

---

## 2. 新增问题（M6 引入或改法错误）+ 未闭环 R1 项的详细证据

> 级别沿用 R1 口径：P0=崩溃/内存破坏；P1=严重功能/状态一致性缺陷（跨流/跨流表误删、资源无限增长、GC 失效等）；P2=功能缺陷（特定规则/配置下错误）；P3=边界/性能/非目标 SoC 回归；P4=注释/显示/观察项。

### NEW-1 [P1] `flow_offload_stats` 对 `e->hash == 0xffff` 返回 `lastused = jiffies`，使 nft flowtable 超时被无限续期：所有未绑定方向/已掉绑流永不回收

- **位置**：`drivers/net/ethernet/airoha/airoha_ppe.c:4729-4741`（`airoha_ppe_flow_offload_stats()` 的 unbound 分支）；下游证据 `net/netfilter/nf_flow_table_offload.c:1032-1046`、`net/netfilter/nf_flow_table_core.c:584-642`、`net/netfilter/nf_flow_table_offload.c:1150-1163`。
- **机制（逐行可复现的推演）**：
  1. `nf_flow_offload_stats()`（`nf_flow_table_offload.c:1150-1163`）在 `delta < 9/10 * offload_timeout`（默认 `offload_timeout=30*HZ`，即 flow 创建后约 3s 起、之后每 ~3s）时排 `FLOW_CLS_STATS` 工作。
  2. `flow_offload_work_stats()`（`:1032-1046`）对 `ORIGINAL`/`REPLY` 两方向分别查询后：
     `flow->timeout = max_t(u64, flow->timeout, max(lastused[0],lastused[1]) + flow_offload_get_timeout(flow));`
  3. M6 对任何 `e->hash == 0xffff` 的软件流（`pending_flows` 里从未绑定的流，或刚被 `flow_entry_update` 从 UNBIND/失配槽摘回 pending 的流）返回 `flow_stats_update(&f->stats, 0,0,0, jiffies, DELAYED)` → `lastused = jiffies` → `flow->timeout = now + 30s`。
  4. 下一次 GC（`HZ` 周期）在 `delta` 降到 27s 以下时再次触发 stats → 再次 `now + 30s`。循环往复，`nf_flow_has_expired()` **永远为 false**。
- **为什么是常态而非边角**：
  - nft flowtable 的双向 flow 中，若某一方向没有实际报文（典型：单向 UDP/QUIC 流、只有请求/响应的 TCP 半开、或某方向因槽满 `-ENOSPC`/VLAN 不匹配/`xpon_vlan_updating` 未能绑定），该方向的 `e` 永远停在 `pending_flows`（`e->hash=0xffff`）。`flow_offload_rule_add()` 只要任一方 replace 成功就置 `IPS_HW_OFFLOAD_BIT` 并保留 `NF_FLOW_HW`，GC 就会对该 flow 两方向都发 `FLOW_CLS_STATS`（靠 `flow->tuplehash[dir].tuple` 的 cookie 找到各自 `e`）。于是 **只要存在一个 pending 方向，整个 flow 的 `flow->timeout` 就永不下降**。
  - 硬件 60s 空闲老化（V2 `BND_AGE0/1`：NON_L4/UDP/TCP=60，`airoha_ppe.c:408-421`）即使先发生，GC 仍因 pending 方向报 `now` 而保留该 flow；`flow_entry_update` 把已老化方向移到 pending 后，更坐实“永久 pending”。
  - 后果：① `pending_flows` 链表（`find_pending_flow_by_skb`，`ppe.c:3541-3565`）**只增不减**，后续每条未绑定流/CPU 路径报文的匹配都线性扫描全部历史 pending 条目（软中断上下文）；② `eth->flow_table`（rhashtable）与 `struct airoha_flow_table_entry`、对应 `nf_flow`/`nf_conn`（`flow_offload_add()` 里 `nf_ct_refresh(ct, NF_CT_DAY)`，`nf_flow_table_core.c:340`）长期占用；③ 与 `v1` 分支自己的注释直接矛盾（`ppe.c:4718-4722`：“A statistics query is not traffic: reporting jiffies here renewed every flow forever”），v1 已按 `v1_lastused` 修掉，非 v1 反而新引入同一问题。
- **验证/复现**：无需真机即可在源码级闭环；真机可观察 `/sys/kernel/debug/ppe/regs` 的 `flows=` 与 `nft list flowtable inet fw4 ft` 在一条单向 UDP 流停止后 60s+ 仍不下降（M6 现有 `m6_router_hw_final.txt` 的单向 UDP 只测到 t=30s，恰好还看不到 30s 后是否过期；建议延长到 90s 观察 conntrack/flowtable 是否被回收）。
- **修复建议**：
  - 对 `e->hash == 0xffff` **不要**调用以 `jiffies` 为 lastused 的 `flow_stats_update`；最简单是直接 `return 0;`（保持 `f->stats.lastused=0`；nft 端 `max(0, 0+30s)` 不会超过已存在的 `flow->timeout`，让 flow 按既有超时自然过期）。若要保留“CPU 路径活跃流不误杀”，应在 `insert_entry()` 里对每个命中 `pending`/`bound` 的 `e` 记录 `e->last_cpu = jiffies`（需 `README` 同步），stats 里报 `e->last_cpu ? e->last_cpu : 0`；不要用“查询时刻”冒充流量时间。
  - 注意 v1 分支同样的原则已正确实现（`ppe.c:4696-4727` 传 `lastused` 而非 `jiffies`）。
- **备注**：这会改变 R1 P1-3 的结论——下溢（立即过期）已消除，但替换成了“永不超时”；必须修后 R1 P1-3 才算闭环。

### NEW-2 [P1] `e->owner` 在 Path A 用 netdev 指针：同一 netdev 上的 nft flowtable 与 tc flower（以及多 block/多 flowtable）owner 相同，任一 block 的 `FLOW_BLOCK_UNBIND` 会通过 `flush_owner` 误删另一 block 的全部流

- **位置**：
  - `airoha_eth.c:7960-7995`：`FLOW_BLOCK_BIND` 用 `flow_block_cb_alloc(cb, dev, dev, NULL)`，`cb_ident=cb_priv=dev`（`struct net_device *`）；`airoha_dev_setup_tc_block_cb()` 把 `netdev` 作为 `owner` 传给 `airoha_ppe_setup_tc_block_cb_owner()`（`eth.c:7939-7945`），`FLOW_BLOCK_UNBIND` 调 `airoha_ppe_flush_owner(eth, dev)`（`eth.c:7986-7995`）。
  - `airoha_ppe.c:4650-4689`：`flush_owner()` 按 `e->owner == owner` 精确删除流。
  - 另一路径 `airoha_ppe.c:6805-6879`（`airoha_ppe_setup_tc_block`，供 `airoha_ppe_dev`/WED 使用）用的 owner 是每 block `kzalloc` 的 `priv`，是唯一的；**两条路径 owner 语义不一致**。
- **冲突场景（M6 真实部署即触发，已核对 X3 拓扑）**：
  - X3（`leishen,sr3101fa`）只有 MT7530 交换机的 `lan1..lan4`（`m6-rootfs/etc/board.d/02_network`），其 DSA conduit 就是 airoha gdm netdev **`eth0`**（`airoha_eth.c:8549-8556` gdm 命名 `eth%d`；`net/dsa/user.c:1738-1747` `dsa_user_setup_ft_block()` 把 `lan*` 的 `TC_SETUP_FT` 转发到 conduit `eth0` 的 `ndo_setup_tc(conduit, TC_SETUP_FT, ...)`）。`fw4` 的 flowtable devices 是 `br-lan` 的 lower（`lan1..lan4`、AP netdev），经 DSA 转发后 **全部落到 `eth0` 的 `airoha_dev_setup_tc_block()`**（`airoha_eth.c:8187-8208` → `8203-8205`）。
  1. nft flowtable BIND：`f->block`=flowtable block，dev=eth0 → 建一个 block_cb（`eth.c:7969` `cb_ident=cb_priv=dev=eth0`）；随后 replace 时 `owner = netdev = eth0`（`eth.c:7942-7943`）。
  2. `x3-offloadd` 的 tc flower 规则也在 `eth0` 上：`out/build/x3-offloadd.c:43 #define IFACE "eth0"`、`:709-724` `tc filter add dev eth0 ingress ... flower ... action mirred egress redirect dev phy*-ap*` → 走 `eth.c:7954-7980` 的 `airoha_dev_setup_tc_block(dev=eth0)`，**这些流的 `e->owner` 同样是 eth0 指针**。日志实证 `m6_wifi_reload_test.txt:20`：`start v6.4 iface=eth0 aps=phy1-ap0,phy0-ap0 ...`。
  3. 因此 nft flowtable 的 block 与 daemon 的 tc block 虽然 `f->block` 不同、block_cb 不同，但 `e->owner` 都是同一个 `eth0` 指针，`flush_owner(eth, eth0)` 无法区分。
  2. 触发 A：`/etc/init.d/firewall reload`（AP 热插拔 `30-x3-flowtable.hotplug` 会触发）/ 规则变更 → nft 对旧 flowtable 发 `FLOW_BLOCK_UNBIND` → `eth0` 设备的 UNBIND → `flush_owner(eth, eth0)` → **把 x3-offloadd 装在 eth0 的所有 tc flower 流一并删掉**（软件 `e` kfree、硬件槽按 `remove_flow` 清 INVALID），而 daemon 仍认为这些规则 `installed`、`tc filter show` 仍显示 `in_hw`；直到 daemon 的 TTL/重装逻辑才可能恢复。
  3. 触发 B：`x3-offloadd` 停止/清理（`tc qdisc del dev eth0 clsact`，`x3-offloadd.c:1639-1641`，或外部删 clsact）→ `FLOW_BLOCK_UNBIND` → `flush_owner(eth, eth0)` → **把 eth0 的 nft flowtable 卸载流一并删掉**（所有 owner=eth0 的流），nft 侧仍置 `NF_FLOW_HW`；后续 stats 返回 `-ENOENT`、硬件流量回 CPU，直到 flow 过期或 nft 重新 replace。
  4. 同理：同一 netdev 上多个 nft flowtable、tc + iptables 等任何两个 block 都会互相误清；`flush_owner` 无法区分 block。
- **验证/复现**：静态可证明；真机可 `tc filter show dev eth0 ingress` 记下 daemon 规则 → `fw4 reload`（或 `rmmod`？不）后观察 daemon 流在 `tc -s` 的 `in_hw`/包计数是否停止增长/`/sys/kernel/debug/ppe/entries` 对应 5T 是否消失；反向：删 clsact 后 nft 流是否掉出硬件。
- **修复建议**：owner 必须标识**block**而非 netdev：
  - Path A BIND 用 `f->block`（`struct flow_block *`，nft 的 `&flowtable->flow_block` 或 tc 的 `tcf_block`）同时作为 `cb_ident` 与 `cb_priv`：`flow_block_cb_alloc(cb, f->block, f->block, NULL)`，`flow_block_cb_lookup(f->block, cb, f->block)`；回调里 `owner = cb_priv`（= `f->block`）；UNBIND 时 `owner = flow_block_cb_priv(block_cb)`（在 `flow_block_cb_remove` 前取，之后仍有效），再 `airoha_ppe_flush_owner(eth, owner)`。`f->block` 在 `FLOW_BLOCK_UNBIND` 期间有效，且不同 block/flowtable 唯一（nft flowtable 的多个 lan* 设备经 DSA 转发到同一 conduit 时共享同一 `f->block`，正确；daemon 的 clsact 是另一个 `tcf_block`，owner 不同）。
  - 或统一改成 Path B 那样每 block 分配 `priv` 作为 `cb_priv` 与 owner（但 Path A 的 `flow_block_cb_alloc` release 需要 free）。
  - 若担心 `f->block` 地址复用（旧流 owner 指针碰巧等于新 block）：Flow 在 block 存活期建立并应在其 UNBIND 时清掉；对“reload 期间新旧 flowtable 并存”场景，`f->block` 不同，正好能区分。

### NEW-3 [P2]（R1 P2-5 未闭环且改法错误）IPv6 5T 端口 mangle 后被重新写入 `hwe.ipv6.ports`——这是唯一匹配键、不是改写区；应直接拒绝而非“回填”

- **位置**：`airoha_ppe.c:4524-4531`（mangle 循环后新增 `set_ipv6_tuple` 回填）；`airoha_ppe.c:4488-4499`（mangle 循环仍允许非 v1 的 `FLOW_ACT_MANGLE_HDR_TYPE_TCP/UDP` 进入 `mangle_ports`）；布局证据 `airoha_eth.h:664-724`（`struct airoha_foe_ipv6`：`src_ip[4]`、`dst_ip[4]`、单个 `ports`、`data`、`ib2`、`l2`；无 `new_tuple`）。
- **机制**：
  - nft 的 `flow_offload_port_snat/dnat`（`nf_flow_table_offload.c:497-580`）以 TCP/UDP `htype` + offset 0 + 半字 mask 生成端口 mangle；对 IPv6 带端口映射（`snat to ip6:port` / `dnat to [ip6]:port`，或 tc pedit 改端口），`data.src_port/dst_port` 被改成新端口。
  - M6 的 `set_ipv6_tuple` 把 `data.src_port/dst_port` 写进 `hwe->ipv6.ports`。该字段同时被 `airoha_ppe_7523_foe_bind()` 的 `kw[9]`（`ppe.c:3610-3622`、`memcpy(kw, &e->data.words[1], 9*4)`）和硬件哈希/查表当作**按键**使用；硬件没有第二个端口字可做 rewrite。
  - 结果：a) 原方向入包端口仍是旧值 P，硬件按键为 Q → 不命中，流量回 CPU（`in_hw` 却为真）；b) 若某报文恰为 Q 会错误命中并原样转发（端口未改写）；c) 纯 IP 的 IPv6 SNAT/DNAT 因 IP6 mangle 在 `default: -EOPNOTSUPP` 已被拒，唯一漏网的就是仅端口 mangle 场景；这仍与 R1 P2-5 描述一致。
- **修复建议**：按 R1：在 `replace` 的 TCP/UDP mangle 分支里对 IPv6 一律拒绝（`if (addr_type == FLOW_DISSECTOR_KEY_IPV6_ADDRS) return -EOPNOTSUPP;`，不限 v1），并删除 `ppe.c:4524-4531` 的回填；仅对 IPv4（有 `new_tuple`）保留 `set_ipv4_tuple(egress=true)` 回填。

### NEW-4 [P2]（R1 P2-6 未闭环）7523 非 xPON VLAN 拒绝守卫是死代码：`vlan_path` 在非 xPON 下提前返回且全零

- **位置**：`airoha_ppe.c:4392-4403`（新增守卫）；`airoha_ppe.c:1087-1088`（`if (!airoha_ppe_vlan_affected(path)) return 0;`）；`airoha_ppe.c:919-922`（`vlan_affected = ingress_xpon || egress_xpon`）；`airoha_ppe.c:1089-1180`（`FLOW_DISSECTOR_KEY_VLAN` 解析与 VAN_POP/PUSH 动作循环都在该 return 之后）；`airoha_ppe.c:4333-4334`（`FLOW_ACTION_VLAN_POP: break;` 仍空操作）。
- **证明**：当且仅当 `ingress_xpon || egress_xpon` 为真时 `vlan_path` 各字段才可能被填；而守卫条件要求 `!vlan_path.ingress_xpon` 且 `(match_tagged||output_tagged||logical_vlan_pop)`。两种情形：
  - 双非 xPON（普通 eth0/lan/eth0.100 VLAN 路由/桥接）：`vlan_affected=false` → 全零 → 守卫恒 false，**不拒绝**；`FLOW_DISSECTOR_KEY_VLAN` 未解析、VLAN_POP 被忽略、VLAN_PUSH 只在 replace 动作循环里改 `data.vlan`（可能把 VPM/VLAN_LAYER 设成 1 而匹配侧无 tag 校验）。R1 P2-6 的两种坏场景原样保留。
  - ingress 非 xPON 且 egress xPON：`vlan_affected=true`，字段可能被填 → 只有这一种会触发守卫；这不是主要场景。
- **修复建议**：不要依赖 `vlan_path` 判断；在 `flow_offload_replace`（7523、非 bridge、非 xPON）直接检查：
  - `flow_rule_match_key(rule, FLOW_DISSECTOR_KEY_VLAN)` 或 `FLOW_DISSECTOR_KEY_CVLAN` → `-EOPNOTSUPP`；
  - 动作里出现 `FLOW_ACTION_VLAN_POP` / `FLOW_ACTION_VLAN_PUSH` → `-EOPNOTSUPP`；
  - 除非 `airoha_ppe_xpon_port(eth)` 存在且 ingress/egress 为 xPON 路径（即真正走 xPON VLAN 处理，`vlan_affected=true`）。等价实现：在 `airoha_ppe_vlan_path()` 里把 VLAN 解析/动作扫描移到 `!vlan_affected` 提前返回之前，或在 `replace` 中单独扫描。

### NEW-5 [P3] `flush_owner` 每删一条重新 `walk_enter/start/next/stop/exit`，最坏 O(k·n)（k=owner 流数，n=总流数）；fw4 reload 大量流时在 RTNL 下长时间占锁

- **位置**：`airoha_ppe.c:4650-4689`；`rhashtable_walk_enter()` 每次都要取 `ht->lock` 并挂到 `tbl->walkers`（`lib/rhashtable.c:677-691`），`walk_exit` 再取锁摘链；每次 `walk_next` 从桶 0 线性扫描到下一个 owner 匹配项。
- **影响**：n 条流全属同一 owner 时扫描量 ≈ n+(n-1)+…≈n²/2 次迭代；实测/估算每迭代 ~20-50ns，n=5000 时 ~0.1-0.3s，且持有 `flow_offload_mutex` 且在 `rtnl_lock`（tc/nft reload）下执行；`nf_flow_table_offload` 的 `fw4 reload` 会被拖慢，并阻塞其它 flow replace/destroy/stats 与 debugfs。
- **修复建议**：单次遍历把 `e->owner == owner` 的节点收集到临时数组/链表（`kvmalloc` 或先计数再分配），`walk_stop/exit` 后统一 `remove_entry` + `rhashtable_remove_fast` + kfree；或使用 `rhashtable_walk` 的暂停/继续（删除当前项后不要 restart）。注意不要持 `ppe_lock` 分配内存。
- **正确性**：当前实现功能上可用（见 §0.2 对 walker 配对/`-EAGAIN` 的核对），只是复杂度/持锁时间问题。

### NEW-6 [P3] 非 7523/7552 的 V2 SoC（7580/7581/7583）行为改变且未验证：`flow_entry_update` 把流移入 `pending_flows`（该 SoC 的 `insert_entry` 不再扫描它）；`commit_subflow_entry` 不再合并硬件学习到的 type/键且只收 BRIDGE 父流

- **位置**：`airoha_ppe.c:4098-4106`（第二分支 `!compare`：`e->hash=0xffff` + 摘链挂 `pending_flows`，对所有非 v1/非 7523/非 7552 生效）；`airoha_ppe.c:3919-3938`（`insert_entry` 中只有 7523/7552 分支扫 `find_pending_flow_by_skb`/`find_bound_flow`；7580 走 `foe_flow[index]` 扫描）；`airoha_ppe.c:2907-2944`（`commit_subflow_entry` 重写）。
- **影响**：
  - 7580 系列流一旦 `flow_entry_update` 判定槽失配/UNBIND/INVALID，节点被挂到 `pending_flows`；后续 `insert_entry` 只按 `hwe` 的 `index = get_entry_hash(hwe)` 扫 `foe_flow[index]`，**再也不会看到该 e** → 软件流永久脱离硬件（只能等规则删除）。M5 时 e 仍留在 `foe_flow[old]`，若哈希桶相同仍有找回机会。
  - 7552/7580 的 L2 子流：M5 读硬件槽 `hwe`、保留其 `PACKET_TYPE|UDP` 与键，仅用父 `e->data.bridge` 的 l2/ib2/data（即把当前学习的 5T 槽转成带 bridge 重写的条目）；M6 只允许 `e->type == FLOW_TYPE_L2` 且 `type == BRIDGE`，提交父 `e->data`（BRIDGE 类型、无 5T 键）到 `sw_idx`。两种语义差异大，M6 未对 7552/7580 做实测；`check_skb_gem`/`insert_entry` 的 7552 路径仍保留，但 `commit_subflow_entry` 行为已变。
  - 另外 `remove_flow`（`ppe.c:2817-2836`）对所有 SoC 增加一次 FE 窗口读+compare，非 7523 的 80B 路径可工作（`read_entry_locked` 用 runtime size），但增加删除时延。
- **修复建议**：把 7523 专属的 `flow_entry_update` 列表迁移用 `airoha_is(ppe->eth, 7523)` 收窄（7552 原有行为是否保留需确认；7580 不应改）；`commit_subflow_entry` 的分支按 SoC 区分（7523 不走 L2；7552/7580 保留 M5 语义或单独验证后再改）。若明确 M6 只支持 7523，建议对非 7523 路径保持 `git show HEAD` 原样，减少回归面。

### NEW-7 [P3] `keepalive_refresh` 硬编码 `AIROHA_PPE_RX_GEM_NONE`：xPON 入向（`vlan_path.ingress_xpon`）的已绑流永远匹配不到，限频刷新静默失效

- **位置**：`airoha_ppe.c:3784`（`airoha_ppe_7523_find_bound_flow(ppe, skb, AIROHA_PPE_RX_GEM_NONE)`）；`airoha_ppe.c:1504-1507`（`vlan_match` 要求 `path->ingress_xpon == from_xpon`，`from_xpon = gem != NONE`）；调用点 `eth.c:2656-2671` 未传入 `msg0` 里的 gem。
- **影响**：仅影响 xPON 入向 + 7523 的绑定流；非 xPON（GDM 以太）不受影响（`vlan_affected=false` → `vlan_match` 返回 `!from_xpon = true`）。因硬件本身按 R1 结论会刷新时间戳，软件 refresh 只是保险，故评级 P3。若 M6 目标含 7523+xPON，建议：让 `keepalive_refresh(dev, skb, ingress_gem)` 传入调用点可得的 `gem`（`eth.c` 在 gpon 且 managed 时解析 `EN7523_QDMA_ETH_RXMSG_GEM_MASK`），或从 `e->vlan_path.ingress_xpon` 侧按 `skb->dev` 推断；至少在注释写明 xPON 不参与软件刷新。

### NEW-8 [P3] `flow_offload_stats` 在 `ppe_lock` 之外读取/使用 `e->data.ib1`、`e->hash`，与 NAPI 路径（`insert_entry`/`foe_bind`/`keepalive_refresh`/`flow_entry_update`）存在数据竞争

- **位置**：`airoha_ppe.c:4736-4744`（`state` 取自无锁 `e->data.ib1`）、`:4762-4766`（`e->hash` 读两次：`get_stats` 与前面 `e->hash==0xffff` 检查）、`:4741`（`airoha_ppe_entry_idle_time` 内部持锁 update 后返回无锁 `e->data.ib1`）；写侧：`foe_bind`（`ppe.c:3683-3705`，改 `e->hash/e->data.ib1/list`，仅持 `ppe_lock`）、`flow_entry_update`（`:4069-4110`，持 `ppe_lock`）、`keepalive_refresh`（`:3790-3805`，持 `ppe_lock`）。
- **分析**：`flow_offload_stats` 只持 `flow_offload_mutex`（由调用者 `setup_tc_block_cb_owner`/`flow_offload_cmd` 保证），NAPI 路径仅持 `ppe_lock`，二者互不排斥 → 对 `e->data.ib1`（u32）、`e->hash`（u32）、`e->last_*` 存在并发读写（ARM32 对齐 32 位读原子，不会撕裂；但 KCSAN 会报 data race，且语义上 stats 可能读到 `hash` 从 P→0xffff→Q 的中间态）。
- **实际风险**：`get_stats(ppe, e->hash)` 若读到 `0xffff`，`get_flow_stats_index`/`index>=num` 有界检查（`ppe.c:2380-2411`）→ 安全；7523 无 stats 表直接返回。`state` 与 `idle` 可能来自不同时刻的 `e->data.ib1`，只影响 lastused 精度。**无内存破坏/UAF**（`e` 的生命周期由 `flow_offload_mutex` 串行：`destroy`/`flush_owner` 都在该 mutex 下，NAPI 不释放 e）。
- **修复建议**：在 `flow_offload_stats` 里用一次 `spin_lock_bh(&ppe_lock)` 快照 `hash`、`ib1`、`stats` 基准（或把 `state` 计算移到 `entry_idle_time` 内部同锁完成），避免读两次；至少用 `READ_ONCE`/`WRITE_ONCE` 标注热字段。

### NEW-12 [P2] 7523 取消 100ms 节流后，每个 CPU 路径 TCP/UDP 报文都在软中断内做两次 tuple 解析 + 全 pending 链表扫描 + 512 桶扫描；与 NEW-1 的 pending 增长叠加会放大为每包 O(N_pending+512)

- **位置**：`airoha_ppe.c:5016-5023`（`check_skb_gem()` 7523 直接 `insert_entry`，无任何负匹配节流）；`airoha_ppe.c:3815-3905`（`insert_entry` 7523 路径依次调 `find_pending_flow_by_skb()` 和 `find_bound_flow()`）；`airoha_ppe.c:3542-3566`、`:3714-3750`（两者各自 `airoha_ppe_skb_find_tuple()` + candidate，再分别扫 `pending_flows` 与 `for (i=0;i<0x200;i++) hlist_for_each_entry`）；触发点 `airoha_eth.c:2678-2690`（`airoha_qdma_should_check_ppe_skb()` 对 `FOE_UNHIT(0x0d)`/`HIT_UNBIND(0x0e)`/`HIT_UNBIND_RATE_REACHED(0x0f)` 为真，`eth.c:2353-2364`）。
- **为什么是常态**：`FOE_UNHIT` 是所有未命中 FoE 的 TCP/UDP 报文的默认 CPU reason（非卸载流、绑定失败流、AP 模式下 M6 已拒绝硬件 L2 bridge 的所有桥接流量、被 flush 后的流、NAT 之前/之后未建条目的包等）。M5 的 `foe_check_time[RX hash]` 100ms 节流至少把这类“无匹配”处理压到每 RX hash 10 次/s；M6 对 7523 删除该节流后，**每个**这样的 CPU 报文都执行：
  1. `find_pending_flow_by_skb`：`airoha_ppe_skb_find_tuple()`（`ppe.c:3126-3160`：4 个固定偏移 + `skb_network_offset` + 最后 0..min(len,96) 逐字节偏移各试 IPv4/IPv6 解析；正常 IPv4 在 ETH_HLEN 命中，非 IP/带标签帧最多约 100×2 次解析）→ 若无匹配，遍历整个 `pending_flows` 链表并逐项 `match_skb_tuple`；
  2. `find_bound_flow`：**再完整解析一次** skb tuple → 无论如何遍历 `foe_flow[0..0x1ff]` 512 个桶头（每桶至少读 `first` 指针 + 空链判断）。
- **量级**：无 pending 泄漏时约 0.5-1.5 µs/包（2×tuple 解析 + 512 桶）；在 `FOE_UNHIT` 占主导的场景（大量非卸载小流、AP 桥接、路由器自身流量）50k pps 即约 3-8% 单核软中断；若 NEW-1 使 `pending_flows` 累积到 1000+ 条，每次负匹配还要扫完整个 pending 链表（~10 µs/包 量级），50k pps 可吃满一个核 → 软中断饿死/丢包/延迟尖峰。
- **修复建议**：
  1. 在 `insert_entry` 入口只解析一次 tuple 并下传；对 HNAPT/5T，用 tuple 计算 `V=4*fold7(0x34567812^XOR(kw))`，`find_bound_flow` **只扫 `V..V+3` 四个槽**（与 `foe_bind` 同一函数；键就是 `orig_tuple`，与 skb tuple 一致；hairpin 匹配 new_tuple 本就该去掉，见 P3-5）。
  2. 对“既不在 pending、也不在 4 个槽”的负匹配加轻量节流（如每 CPU/全局 `last_neg_try` 50ms 一次，或仅当 `pending_flows` 非空或 `atomic_read(&eth->flow_table.nelems)`>0 时才做完整查找；空表时直接 return）。
  3. `pending_flows` 可按 `V` 分桶（如 `foe_flow` 之外再开 512 个 pending 桶，e->hash=0xffff 时用 `e->bind_bucket` 挂桶），消除全表扫描；同时修正 NEW-1 使 pending 不再增长。
- **备注**：此项是 R1 P2-1 修复的副作用；R1 建议“pending 流天然自限”只对**能成功绑定**的流成立，对 FOE_UNHIT 的非卸载流不成立。若只做 (1)+(2)，成本可回到 ~0.2 µs/包，可接受。

### NEW-9 [P4] 7523 的 `check_lro` 死代码与每包调用开销

- `airoha_ppe.c:3395-3399` 新增 `if (airoha_is(eth, 7523)) return;`，但函数内 `:3405-3450` 仍保留多处 `airoha_is(eth, 7523)` 分支与 `if (!airoha_is(eth, 7523) && !airoha_ppe_lro_local_socket(...))`，成为死代码；`eth.c:2606-2611` 仍对 7523 每个 `should_check` 报文调用一次 `check_lro` 后立即返回（函数调用+两次读取 `eth->soc`，成本很小）。建议在 eth.c 调用点按 7523 短路，并清理死分支，避免后续维护误读。

### NEW-10 [P4] `airoha_ppe_foe_compare_entry()` 不比较 PPPoE/VPM/VLAN_LAYER 位

- `ppe.c:2669-2684`：只比较 `UDP|PACKET_TYPE` + key 字（`len` 到 `ipv4.ib2`/`ipv6.data` 前）。`foe_bind` 的 same-key 匹配（`:3637-3648`）却额外比较 `PPPOE|VPM|VLAN_LAYER`。后果：`remove_flow`（`:2825-2831`）与 `keepalive_refresh`（`:3793-3794`）在极端情况下可能把“同 5T、同 type/UDP、但不同 VLAN/PPPoE 层数”的另一条流误判为同一流。7523 若按 NEW-4 正确拒绝 VLAN/PPPoE 规则则基本不可达；仍建议把 `compare_entry` 的掩码与 same-key 匹配对齐（至少 7523 路径）。

### NEW-11 [P4] `foe_bind` 的 multicast `v ^= 0xc0` 分支不可达（候选过滤器拒绝多播目的地址）

- `ppe.c:3649-3652` 多播 bucket 修正；但 `airoha_ppe_skb_tuple_is_candidate()`（`ppe.c:3163-3177`）在源端就拒绝 IPv4/IPv6 多播目的，`find_pending_flow_by_skb`/`find_bound_flow` 均先调用它 → 多播流根本不会进入 `foe_bind`。代码无害但为未验证路径；注释已说明“candidate filter currently rejects multicast destinations”。仅作观察，无需改代码（或删掉以缩小验证面）。

### R1 未闭环项补充证据（P2-3、P3-4、P3-5、P4-3、P4-7、P4-1）

- **P2-3（监控面）**：`airoha_ppe_debugfs.c:284-287` 仍输出 `packets=0 bytes=0`，未加 `n/a`；`CONFIG_NET_AIROHA_FLOW_STATS` 未开 + 7523 `ppe_stats_entries=0`（`airoha_eth.c:9421`）→ `foe_entry_get_stats` 恒早退（`ppe.c:2403-2405`）；`e->stats` 恒 0，`dp/db=0`。非功能缺陷；建议按 K7 在 debugfs 输出加 `packets=n/a bytes=n/a (no hw stats on EN7523)` 或注释即可。
- **P3-4（TTL）**：`ppe.c:3692` 仍清 `AIROHA_FOE_IB1_BIND_TTL`（HNAPT 与 IPv6_5T 均清）。R1 反汇编/实测未确认 bit24 在路由路径的硬件语义；作为 stock 对齐取舍可接受，但必须在文档/注释写明“路由模式 TTL 不递减”并列为已知限制（否则应保留 bit24 并对 7523 路由 A/B 验证）。
- **P3-5（HNAPT match new_tuple）**：`airoha_ppe_foe_entry_match_skb_tuple()`（`ppe.c:3513-3537`）HNAPT 仍 `orig || new`；M6 的 `find_bound_flow`/keepalive 继承。修复建议：给 7523 增加只匹配 `orig_tuple` 的路径（或参数），`new_tuple` 仅用于兜底且必须校验 `kw` 与 skb 一致。
- **P4-3（foe_flow 分配）**：`ppe.c:7010-7013` `devm_kcalloc(eth->dev, ppe_num_entries=0x8000, sizeof(struct hlist_head))` = **128 KiB**（ARM32 4B×0x8000，order-5 连续页），而 7523 只用 `foe_flow[0..0x1ff]`（2 KiB）；建议 7523 只分配 512 桶（`pending_flows` 已在 `ppe` 内独立），或改用 `kvmalloc_array`；注意非 v1 的 7580 等仍按全表索引 `foe_flow[index]`，需按 SoC 决定桶数。
- **P4-7（deinit）**：`ppe.c` 末尾 `rhashtable_destroy(&ppe->l2_flows); rhashtable_destroy(&eth->flow_table);` 仍未逐元素释放；内置模块不卸载，保留为可接受。
- **P4-1（注释）**：`eth.c:2337` 仍称 vendor `PpeKeepAliveHandler` 先刷 FoE 时间戳（R1 反汇编已证其只还原报文头，不读写表；`ppe.c:3750-3764` 注释已正确写“不写表”，两处矛盾）；`ppe.c:582-584` 旧 “The SDK uses 80-byte FoE entries on EN7523…” 与 `:585-588`/`:604-609` 新 NOTE 并存，需删旧注释。

---

## 3. 专项核对结论（任务书第 2/3/4 项中未列为问题的部分）

### 3.1 `flow_stats_update` 与 nft 累加语义
- 已核对签名/顺序/`max`/flags/`WARN_ON`（§0.1）：`(db, dp)` 顺序正确、增量语义正确、不会重复累加；`FLOW_ACTION_HW_STATS_DELAYED` 合法；`f->stats.lastused` 在第二次 `flow_stats_update` 中传自身，`max` 无副作用。**该调用本身无问题**；问题在 unbound 分支传入 `jiffies`（NEW-1）。
- 补充：`flow_offload_work_stats()` 的 `lastused + timeout` 以 u64 计算再赋 u32；早期 boot（jiffies≈0xFFFF8AD0，HZ=100）下 `lastused=jiffies` 与 `flow->timeout` 的 u64 max 后截断仍满足模 2^32 语义；绑定分支 `idle ≤ jiffies/HZ` 保证 `jiffies - idle*HZ` 不下溢、不超前；`(u32)jiffies/HZ` 在 32 位 ARM 上即 `jiffies/HZ`（jiffies 本为 unsigned long 32 位），无 64 位截断问题。未见 32 位回卷错误（除 NEW-1 的语义问题）。
- `idle` 为 `int`，`(u32)idle * HZ` 在 idle≤32768（15-bit BIND 时间戳上限）时 ≤3.28M，无溢出；`e->data.ib1` 状态非 BIND/FIN 的 256 下限钳位实际因 `flow_entry_update` 已把 state 重置为 BIND 而几乎不触发，但无害。

### 3.2 并发/锁/UAF/死锁（任务书重点）
锁序（已核对调用链）：
- `flow_offload_mutex` → `ppe_lock`（process 侧：replace/destroy/stats/cmd/flush_owner/entry_update）；`ppe_lock` 内不再取 `flow_offload_mutex`。
- `rtnl_lock`/tc `block->cb_lock` 或 nft `flowtable->flow_block_lock` → `flow_offload_mutex`（`ndo_setup_tc` 回调路径；`flush_owner` 在 UNBIND 回调内取 mutex）。`airoha_ppe_debugfs_get_flows()` 用 `rtnl_trylock()` + `flow_offload_mutex`（`ppe.c:2611-2616`），避免与“持 mutex 等 rtnl”反转；反向路径（持 `flow_offload_mutex` 后取 rtnl）未发现。
- `ppe_lock` 为 `spin_lock_bh`，所有在其内的代码不得睡眠：`foe_bind`/`keepalive_refresh`/`insert_entry`/`entry_update`/`remove_flow`/`remove_entry` 内只有 MMIO、`read_poll_timeout_atomic`（udelay）、`hlist`、`rhashtable_*`（bucket spinlock/RCU）；`kzalloc(GFP_ATOMIC)` 出现在 `commit_subflow_entry`（在 `ppe_lock` 内被 `insert_entry` 调用，`GFP_ATOMIC` 正确）。`flush_owner`/`destroy`/`replace` 的 `kzalloc(GFP_KERNEL)`/`mutex_lock`/`kfree` 均在 `ppe_lock` 外。**未发现锁内睡眠**。
- UAF/生命周期：`e` 只在 `flow_offload_mutex` 下被 `destroy`（`ppe.c:4615-4640`）或 `flush_owner`（`:4650-4689`）从 `flow_table` 摘除并 `kfree`；`flow_entry_update`/`foe_bind`/`keepalive_refresh`/`insert_entry` 只操作挂在 `pending_flows`/`foe_flow[]`/`l2_flows` 的节点，且摘链均在 `ppe_lock` 内；`remove_entry` 在 `ppe_lock` 内先 `hlist_del_init`/`remove_flow`，返回后 NAPI 不再能通过链表找到 e。因此 `flush_owner` 在 `remove_entry` 后立即 `kfree(e)` 与 NAPI 无 UAF（NAPI 不缓存 e 跨锁使用）。
  - 注意残留窗口：`flow_offload_stats` 在 `flow_offload_mutex` 下持有 e 的裸指针但只在调用内部使用，期间 flush/destroy 不能并行（同 mutex）；NAPI 不释放 e。**无 UAF**。
  - `foe_bind` 摘走 `old` 后直接改 `old->data.ib1`/`old->hash` 并挂 `pending_flows`：`old` 可能正被 `flow_offload_stats` 并发读取（仅数据竞争，见 NEW-8）；`old` 不会被释放；`old` 的 list 操作在 `ppe_lock` 下，与 stats 的 `flow_entry_update` 串行。**无内存破坏**。
- `hlist` 安全：`foe_bind` 摘链用 `hlist_for_each_entry_safe`（`ppe.c:3668-3679`）；`find_pending_flow_by_skb`/`find_bound_flow` 仅读不删（持 `ppe_lock`）；`foe_flow_remove_entry` 的 `hlist_del_init` 在 `ppe_lock` 内；`flow_entry_update` 的 `hlist_del_init`+`hlist_add_head` 在 `ppe_lock` 内。未发现遍历中删除/重插错误或未 `INIT` 的节点（`e->list` 由 `kzalloc` 置 NULL；首次 `hlist_add_head` 前 `hlist_del_init` 用于 `e->list` 可安全处理 NULL；`foe_bind` 里 `if (e->hash != pick)` 才 `hlist_del_init(&e->list)`，此时 e 必已挂链（pending 或旧 foe_flow），安全）。
  - 一处小隐患：`foe_bind` 失败路径（`vlan_prepare` 或 `commit` 返回 err）在摘走 `old` 之后提前 return，`old` 已挂 pending 而 e 保持旧 hash/链表；不破坏链表，但状态短暂不一致（old 的硬件槽仍可能是 BIND，old 却不再在 `foe_flow[slot]`，若随后该 flow 再来包，`find_bound_flow` 扫描 `foe_flow` 找不到 old，`insert_entry` 的 pending 扫描能按 tuple 找到 old（hash=0xffff）→ 可自愈；若 old 是 IPv6/IPv4 且 gem/vlan 不匹配则滞留 pending 直到下次。低概率（仅 vlan_prepare/commit 失败），可在失败时回滚 old 链表或延后 detach（commit 成功后再 detach old？但需保证 commit 前槽不被选…））。记为 P4 观察项，不单列编号。
- `rhashtable` API：`flush_owner` 的 walk 配对/`-EAGAIN` 已核对（§0.2）；`rhashtable_remove_fast` 后立即 `kfree` 仅在 `flow_offload_mutex` 下且其它 reader（debugfs/回调）同锁；未发现在 walk 活跃期间释放当前对象。**无 rhashtable API 误用**（除 O(n²) 性能 NEW-5）。
- `e->owner` 指针比较：owner 由调用者提供且 block 存活期间流存在；Path B 在 `flow_block_cb_remove` 释放 `priv` 前 flush；Path A 的 netdev 生命周期由 rtnl 保护；无 UAF。唯一问题是共享导致误删（NEW-2）。

### 3.3 字节序/字段/寄存器
- `mangle_ports` 原始 `__be32` mask 比较：按 ARM32 LE 手工推演 nft（`flow_offload_port_snat/dnat`：`mask=~htonl(0xffff0000)=0xffff0000` 对应 src_port/offset0；`~htonl(0xffff)=0x0000ffff` 对应 dst_port/offset0；`~0xffffffff=0` 用于 eth 整字）与 `act_ct`（`~0xFFFF=0xFFFF0000`），确认 case 0/2 的 mask 集合与 val 移位/`cpu_to_be16` 转换对 nft 的 src/dst 端口均正确；`mangle_ipv4` 接受 0（nft）与 0xffffffff（flower）正确。
- `foe_bind` 的 `V = 4*fold7(0x34567812 ^ XOR(kw))`、IPv4 `kw[1]&0xf0000000`/IPv6 `kw[4]&0xff000000` 多播判定：核对 `set_ipv4_tuple` 用 `be32_to_cpu`、`ipv6_addr_be32_to_cpu` 后，首字节落在高位/`kw[4]` 高位，多播条件正确（尽管路径不可达，NEW-11）。
- `PPE_ENTRY_SIZE_SOC` 替换：`hw_to_sw_idx`/`sw_to_hw_idx` 对 7523 改为 `sw_idx=hash`（0..0x7fff），`get_total_num_entries=0x8000`，`foe_size=0x8000*64=2 MiB`；`TB_BASE=foe_dma+0x4000*64` 使 DDR 表 hash 0x4000..0x7fff 落在 shadow 偏移 0x100000..0x200000；`da` 读取用 `read_entry_locked` 的 64B `memcpy` 并 `memset` 80B 目标，避免最后槽越界 16B（注释所述 nomap 后继），`commit_sram_entry`/`get_entry_locked` 循环 16 words；`PPE_ENTRY_SIZE_SOC` 在各 `ppe->foe + sw_idx*size` 处均已替换（`grep` 核对 `PPE_ENTRY_SIZE` 硬编码残留：`ppo` 中 `PPE_ENTRY_SIZE` 仅在 `AIROHA_FOE_ENTRY_WORDS`/`AIROHA_FOE_ENTRY_WORDS`/`PPE_ENTRY_SIZE_SOC` 宏与 `foe_v1` 旧函数；`foe_v1` 仅 v1 SoC（80B），`AIROHA_FOE_ENTRY_WORDS=20` 仅用于 v1/共享宏；7523 路径已用 runtime 16 words）。**未发现 64B/80B 步长错配越界**（`PPE_ENTRY_SIZE` 静态 80B 结构仅作为内存对象/`e->data` 副本，提交/读取按 runtime size 截断；`memcpy(&hwe->words[1], &encoded.words[1], SOC-4)` 对 64B 复制 60B，`encoded` 为 80B 局部变量安全）。
- `hw_init`：7523 跳过 80B TB_CFG/SRAM size 校验，写 stock `TB_CFG=0xef403fb4`（TB_ENTRY_SIZE=0→64B）、`GLO_CFG=0x00038742`（EN=0，循环后 `airoha_fe_set` 置 EN）、`L2B=0x001b077f`、`L2B_ETYPE=0x3f003f1b`、8×`PPE_L2B_ETYPE_IDX`（0xED0..0xEEC）；核对 `PPE_L2B_ETYPE_IDX(_n,_i)=base+0x2d0+((_i/2)<<2)`，`ej*2` → 0x2d0+ej*4，8 个寄存器无越界/重叠；`debugfs regs` 的 ETBL0..7 同宏一致，无越界。V2 非 7523 仍会落入同一 stock 写值块（M5 已如此，非 M6 新引入，但 M6 的 `if (!airoha_is(7523))` 只包住 TB_CFG 通用段，stock 值仍对 7580 等生效——这是 M5 遗留，R1 未列；若 7523 定版仅面向 X3 可不改，仅备注）。
- `pppe->foe` 初始化：7523 为 V2，`hw_init` 的 `memset` 在 `if (v1)` 内不执行；但 `dmam_alloc_coherent` 在 ARM/dma-direct 路径会清零（`kernel/dma/direct.c:265/277` `memset(ret,0,size)`；ARM32 `__dma_alloc_buffer`→`__dma_clear_buffer`），故首次分配全 2 MiB 为 0，DDR 表无脏数据。**不构成缺陷**；但若未来有重新初始化路径，需把 memset 上界改为 `total_num_entries*SOC`（`v1_flush` 已用 total×SOC 正确）。

### 3.4 debugfs
- `entries`/`raw` 对 7523 跳过 `i==0x7fff` 与 `0x200..0x3fff`：0..0x1ff 为 SRAM（512×64B），0x4000..0x7fff 为 DDR 表（`sw_idx=hash` 直接映射 shadow；0x7fff 是 RX 无效哨兵 `EN7523_AIROHA_RXD4_FOE_ENTRY_INVALID`，跳过合理）；`airoha_ppe_debugfs_read_entry()` 对 `index>=total(0x8000)` 拒绝，读 SRAM 走 FE 窗口、读 DDR 走 shadow，`read_entry_locked` 已按 64B 截断并清零 80B 缓冲，**无越界**（修复了 R1 提到的末槽越界 16B/`AIROHA_FOE_ENTRY_WORDS` 超读；M5 的 `AIROHA_FOE_ENTRY_WORDS=20` 读 80B 必越 64B 槽）。
- IPv6 打印：`smac_id/pppoe` 从 `hwe->ipv6.l2.src_mac_hi`（0x3c，在 64B 内）取，`h_source` 不再伪造为 0x10 的 MAC；`%pM` 用 `h_dest`（`dest_mac_hi/lo`）正确；`seq_putc('\n')` 与拆分 `seq_printf` 无格式错位。`raw` 对 7523 用 `nwords=16`（SOC=64/4），不越 64B；非 7523 20 words 对 80B 结构安全。
- `regs` 追加 `x3_ka_dropped` 与 L2B/ETBL 只读显示，无越界。

### 3.5 keepalive/eth RX 路径
- `eth.c:2656-2672` 丢弃分支位于 `q->skb` 已构建、`eth_type_trans` 已调用之后、whnat/xpon/PPE check 之前：`dev_kfree_skb(q->skb)` 与 `free_frag` 路径同用（page_pool 页由 `skb_mark_for_recycle` 回收），`q->skb=NULL`，`done++`，`continue`；不会二次释放，不破坏 RX 环（`page_pool_put_full_page` 仅在 `free_frag` 用，`q->skb` 路径由 skb 释放回收页）。`reason` 0x13/0x14/0x15 与新增常量一致（`airoha_eth.h:1419-1421`），无与既有 reason 冲突。
- `x3_drop_ka` 为 int 模块参数 + `READ_ONCE`，`x3_ka_dropped` 为 `atomic_long_t`（`eth.c:2348-2352`；`eth.h:1881` extern），debugfs `regs` 读 `atomic_long_read` 正确；`dev_dbg` 在未开 dynamic debug 时编译为条件分支，可接受。
- `keepalive_refresh` 在 NAPI 软中断内取 `spin_lock_bh(&ppe_lock)`（软中断里禁用 BH 无问题），内部无睡眠；`ka_last_try` 在锁外 READ_ONCE/WRITE_ONCE，最多两 CPU 同时通过限频（无害）；`e->last_ka` 与 `e->last_rebind` 用 `!=0` 守卫规避 `INITIAL_JIFFIES=-300*HZ`（HZ=100、32 位 unsigned long）在开机 300s 内的 `time_before` 误判；jiffies 回绕（49.7 天）由 `time_before` 模语义处理；若恰在 `jiffies==0` 设置则 `last_*` 为 0 会导致该流一次不节流（1 个 jiffy 的窗口，可忽略）。
- `insert_entry` 在 7523 上不再做 `read_entry_locked(sw_idx)`（避免逐包 MMIO），`sw_idx` 仅用于 7523 分支之前的 `hw_to_sw_idx`（0..0x7fff 恒成功，无越界）；`e` 匹配全部走 tuple/vlan；`verify` 路径正常。

### 3.6 `foe_bind` 与 `flow_entry_update` 的状态机
- `foe_bind`（`ppe.c:3579-3711`）选槽：4 候选读实时 SRAM（失败回退 shadow），same-key 比较含 ptype/UDP/PPPOE/VPM/VLAN_LAYER + kw；`free`→`unbind` 顺序符合 vendor；`pick != e->hash` 时摘同槽旧主（`old->hash=0xffff`、state=BIND、挂 pending）；随后恢复 `e->data.ib1` state=BIND、清 TTL、置 KEEPALIVE、`vlan_prepare`、`commit_entry`、迁链、更新时间戳。逻辑自洽；`read_entry_locked` 对 s2<0x200 走 FE 窗口，返回 64B 原始 words（7523 `decode_entry` 对非 7552 是 no-op），故 `st2=(hw2[0]>>28)&3` 与 `(hw2[0]>>25)&7` 错位检查正确；`se` 在读取失败时用 shadow 指针回退（非 0xffff 哨兵），safe。
- `flow_entry_update`（`:4064-4110`）：7523/7552 的 UNBIND/INVALID/失配→hash=0xffff+state BIND+摘链挂 pending；有效且 compare 通过→`e->data.ib1 = hwe.ib1`（同步硬件 timestamp/state）。这使 keepalive/stats 看到一致的 state；`entry_idle_time` 之后 stats 的 `state` 读取因已重置为 BIND 而不会误用 8 位 UNBIND 时间戳。
- 一处逻辑空转：`flow_entry_update` 第二个 `if (!compare)` 分支（`:4098-4106`）对 7523/7552 不可达（第一分支含 `!compare` 已覆盖），仅对 7580 系列生效（见 NEW-6）。不是 bug 但对 7523 是死代码。

### 3.7 流量统计/计数（R1 P2-3 之外）
- `flow_offload_stats` 第二次 `flow_stats_update` 传 `f->stats.lastused`（先前 `max` 后值），不会把 lastused 改回 0；`dp/db` 为 u64 差值，`e->stats` 在 `flow_offload_mutex` 内更新，无并发写（stats 串行）；若未来开启 stats，`get_stats` 的 `index` 有界检查（`:2410-2411`）防越界。7523 当前 `CONFIG_NET_AIROHA_FLOW_STATS` 未开 → `dp=db=0`，`flow_stats_update` 仅累加 0，无重复计数问题。

---

## 4. 真机/动态验证建议（供 lead 真机侧复测；我未连真机）
1. NEW-1：建一条单向 UDP（或单向 TCP 数据）nft flowtable 硬件卸载流，停流 60s+；预期 `nft list flowtable` 条目仍在、`/sys/kernel/debug/ppe/regs` 的 `flows=` 不降、`/sys/kernel/debug/ppe/entries` 中该 5T 槽状态可能变 UNBIND/被复用；再 `conntrack -L` 看 ct 是否长期存在。修复后应 ~30s 内过期并回收。
2. NEW-2：`tc filter show dev eth0 ingress` 记录 daemon 规则 → `fw4 reload`（或 `/etc/init.d/firewall reload`）→ 检查 daemon 规则是否仍 `in_hw` 且对应 `ppe/entries` 5T 是否消失、其流量速率是否回落 CPU；反向：`tc qdisc del dev eth0 clsact` 后 nft flowtable 流是否掉出硬件（`ppe/entries` 清空/流量走 CPU）。
3. NEW-4：在 7523 上装带 VLAN tag 的 `eth0.100`/802.1Q nft flowtable 或 tc flower（`vlan_id`/`vlan push/pop`）规则，观察是否被拒（预期修复后 `-EOPNOTSUPP`）或错误 `in_hw`；核对 `tc -s` 是否无命中。
4. NEW-3：IPv6 NAT66 带端口映射（`snat to [addr]:port` / `dnat to [addr]:port`）在 7523 上应被拒（`-EOPNOTSUPP`）；当前会 `in_hw` 但原端口不命中/端口未改。
5. NEW-7：若使用 7523 xPON，观察 xPON 入向流是否被 keepalive refresh 覆盖；当前应从不刷新（硬件自刷仍可用，仅软件保险失效）。

---

## 4.1 其他观察（非阻塞，未单列为 NEW 编号）

- **RQ 队列 RX 中断合并**：`eth.c:636-643` 把 7523 加入 `rx_coal_frames=16 / rx_coal_ticks=4`（非 shared-irq 分支 `eth.c:679-687` 写 `REG_RX_DELAY_INT_IDX(i)=0x1004`，即 16 帧或 4×20µs=80µs 合并；M5 时 7523 该值为 0 即关闭）。寄存器路径 7523 原本在 open 时就会写 0，故地址/位域有效；风险仅是低速率下最多 ~80µs 延迟与吞吐形态变化，未在 lead 的 M6 说明中列出，建议真机对比 ping/小包延迟与 CPU 占用；若 7523 的 RX delay 中断语义与 7580 不同，最坏是延迟增大而非崩溃。列为 P4 观察项。
- **`flow_offload_stats` 的 `e->stats` 基准与 stats 关闭**：7523 `CONFIG_NET_AIROHA_FLOW_STATS` 未开，`get_stats` 恒返回空，`dp=db=0`；nft flowtable 的 counter 恒 0（R1 P2-3）。无重复计数/无撕裂（u64 差值在 mutex 内）。若未来开启统计，注意 `get_stats(ppe, e->hash)` 的 `e->hash` 可能无锁变化（NEW-8），以及 `e->stats` 应在 `ppe_lock` 或 mutex 内一致更新。
- **`x3_ipv6_offload` 动态关闭**：已绑定 IPv6 流在关闭后不会被强制拆除（`foe_bind`/`find_bound_flow` 跳过 IPv6），硬件条目可留到老化；配合 NEW-1，老化后会转 pending 并永久保留。建议文档写明 `x3_ipv6_offload=0` 只影响新规则/新绑定，或关闭时主动 flush IPv6 流。
- **`flow_stats_update` 的 `lastused` 类型**：`f->stats.lastused` 是 u64，而 nft 的 `flow->timeout` 是 u32；`lastused + offload_timeout` 在 u64 中计算后赋 u32，模 2^32 语义自洽（详见 §0.1/§3.1），未发现回卷错误。`HZ=100` 下 `(u32)idle * HZ` 在 idle≤32768 时最大 3.28M < 2^32；无 32 位乘法溢出。
- **`e->last_rebind`/`e->last_ka` 在 `jiffies==0` 时被置 0**：理论上每个流在开机第 300s 整的 1 jiffy 窗口内绑定会失去一次节流（`!=0` 守卫把它当未初始化）；概率与影响可忽略。
- **`foe_bind` 读 SRAM 失败时回退到 shadow 判槽**（`ppe.c:3628-3633`）：FE 轮询 100µs 超时属异常；回退不会崩溃，但可能按陈旧状态选槽；随后的 `commit_entry` 同样走 FE 窗口（预期也会超时/失败），最坏是提前 detach 了旧主而本次未提交（下次自愈）。可接受，或改为读失败直接 `-EIO` 更保守。
- **`ETH_ADDRS` 掩码未校验**：`ppe.c:4221-4228` 非 v1 直接复制 `match.key->dst/src`；若 tc flower 用部分 MAC 掩码（如只匹配 dst_mac 高 3 字节），驱动会按掩码后（含 0）的 MAC 生成条目并 `is_valid_ether_addr` 可能通过/失败；x3-offloadd 用完整 MAC、nft 不带 ETH_ADDRS，故正常路径无影响。可归入 P3-1 残余（非 7523 的 ETH 掩码校验缺失）。


## 5. 结构化总结

（见下方最终结论段；将在完成全部核对后回填精确计数）

### 5.1 结论

**VERDICT: NO-GO**（不建议当前 M6 终版 #3 直接发布；修复 2 项 P1 + 2 项 P2 失败闭环后复审即可转 GO。M6 对 R1 的 P1-1/P1-2/P2-1/P2-2/P2-4/P3-1/P3-2/P3-6 等修复是扎实的，核心方向正确，但统计/回收与 owner 清理两条新逻辑引入了新的严重缺陷。）

### 5.2 Round-1 闭环计数

**ROUND1_CLOSURE: 已闭环 11/22；可接受取舍 3/22；部分闭环 3/22；未闭环 5/22。**

- **已闭环（11）**：P1-1、P1-2、P2-1、P2-2、P2-4、P3-1（7523 范围）、P3-2（7523 范围）、P3-6、P4-2、P4-4、P4-5。
- **可接受取舍（3，不改代码需书面注明理由）**：
  - **P2-3**：`packets=0 bytes=0` 根因非缺陷（`CONFIG_NET_AIROHA_FLOW_STATS` 未开 + 7523 无 stats 表，仅监控面）；建议在 debugfs 输出加 `n/a` 标注（K7），但不阻塞。
  - **P4-6**：非 WED/非 DSA 有线出口 `l2->etype=ETH_P_IP` 为观察项，硬件匹配不依赖它，实测正常；保留观察。
  - **P4-7**：`rhashtable_destroy` 不逐元素释放仅影响卸载/错误路径，本驱动内置 `=y` 不卸载；接受。
- **部分闭环（3）**：
  - **P1-3**：32 位下溢已消除（`idle` 钳位 + unbound 不走 `jiffies-idle*HZ`），但 unbound 返回 `lastused=jiffies` 引入 **NEW-1（P1）**，必须修后才算闭环。
  - **P3-3**：非 v1 UNBIND 清理已实现，但 owner 用 netdev 指针导致跨 block 误清（**NEW-2，P1**）、O(n²) 遍历（**NEW-5**）、非 7523 回归（**NEW-6**）；修 NEW-2 后本项方可闭环。
  - **P4-1**：`ppe.c:3750-3764` keepalive 注释已按原厂不写表更正；但 `eth.c:2337` 仍称 `PpeKeepAliveHandler` 先刷新 FoE 时间戳、`ppe.c:582-584` 旧 80B 注释仍在，需清。
- **未闭环（5）**：
  - **P2-5** → **NEW-3（P2）**：IPv6 端口 mangle 未拒绝，且 M6 新增的 `set_ipv6_tuple` 回填把改写端口写进唯一匹配键，改法方向错误。
  - **P2-6** → **NEW-4（P2）**：7523 非 xPON VLAN 拒绝守卫因 `vlan_path` 提前返回全零而是死代码；`FLOW_ACTION_VLAN_POP` 仍空操作；tagged 规则仍被放行。
  - **P3-4**：`foe_bind` 仍无条件清 TTL（`ppe.c:3692`）。可作为“stock 对齐”书面取舍接受，但须在文档/注释写明路由模式 TTL 不递减；否则按 P3 修。
  - **P3-5**：HNAPT `match_skb_tuple` 仍 `orig || new`（`ppe.c:3513-3537`），建议 7523 只按 `orig_tuple`。
  - **P4-3**：`foe_flow` 仍按 `0x8000` 桶分配 128 KiB（order-5）而只用前 512 桶（2 KiB）；改 `kvmalloc_array` 或按 SoC 只分配所需桶数。

### 5.3 NEW_ISSUES 计数与编号

**NEW_ISSUES: P0=0，P1=2，P2=3，P3=4，P4=3（共 12 项）。**

| 编号 | 级别 | 一句话 | 位置 |
|---|---|---|---|
| NEW-1 | **P1** | `flow_stats_update` 对 `e->hash==0xffff` 报 `lastused=jiffies` → nft `flow->timeout` 每次 stats 续到 `now+30s`，pending/掉绑流永不回收；pending 链表无限增长 + 每包线性扫描 | `airoha_ppe.c:4729-4741`；`nf_flow_table_offload.c:1032-1046` |
| NEW-2 | **P1** | owner 用 netdev 指针：X3 上 nft flowtable（经 DSA 转发到 conduit `eth0`）与 x3-offloadd 的 tc flower（`eth0`）owner 都是 `eth0`；任一 block UNBIND 的 `flush_owner` 误删另一 block 的全部流（fw4 reload / AP 热插拔后 reload 清 daemon tc 流；daemon 停/删 clsact 清 nft 流） | `eth.c:7969/7942-7943/7986-7995`、`ppe.c:4650-4689`、`dsa/user.c:1738-1747`、`x3-offloadd.c:43/709-724/1639-1641` |
| NEW-3 | **P2** | R1 P2-5 未闭环：IPv6_5T 无 `new_tuple` 改写区，M6 把 mangle 后端口回填写进匹配键 `ipv6.ports`；对改端口的 IPv6 NAT66/pedit 规则，硬件按新端口查表 → 不命中且不改写，仍 `in_hw`；应拒绝 IPv6 TCP/UDP mangle | `ppe.c:4524-4531`、`4488-4499`、`eth.h:664-724` |
| NEW-4 | **P2** | R1 P2-6 未闭环：`vlan_path` 在非 xPON 下 `!vlan_affected` 提前返回全零，`ppe.c:4392-4403` 守卫恒 false；VLAN_POP 仍空操作；非 xPON tagged 规则仍被放行 | `ppe.c:4392-4403`、`1087-1088`、`919-922`、`4333-4334` |
| NEW-12 | **P2** | 7523 取消 100ms 节流后，每个 CPU 路径 TCP/UDP 报文在软中断做 2×tuple 解析 + 全 pending 扫描 + 512 桶扫描；与 NEW-1 叠加为每包 O(N_pending+512) | `ppe.c:5016-5023`、`3815-3905`、`3542-3566`、`3714-3750`；`eth.c:2353-2364` |
| NEW-5 | P3 | `flush_owner` 每删一条重新 walk_enter/start/next/stop/exit，最坏 O(k·n)；fw4 reload 大量流时在 RTNL/flow_offload_mutex 下长时间占锁 | `ppe.c:4650-4689` |
| NEW-6 | P3 | 非 7523/7552 的 V2 SoC 行为改变未验证：`flow_entry_update` 把流移入 `pending_flows`（该 SoC 的 `insert_entry` 不扫 pending → 永久 CPU）；`commit_subflow_entry` 不再合并硬件学习到的 type/键且只收 BRIDGE 父流 | `ppe.c:4098-4106`、`3919-3938`、`2907-2944` |
| NEW-7 | P3 | `keepalive_refresh` 硬编码 `GEM_NONE`：xPON 入向已绑流 `vlan_match` 必 false，软件刷新永不命中（非 xPON 不受影响；硬件自刷仍在） | `ppe.c:3784`、`1504-1507`；`eth.c:2656-2671` |
| NEW-8 | P3 | `flow_offload_stats` 在 `ppe_lock` 外读 `e->data.ib1`/`e->hash`，与 NAPI 路径写并发（无撕裂/UAF；KCSAN race + hash 可能读到中间态；get_stats 有界安全） | `ppe.c:4736-4744`、`4762-4766`；写侧 `3683-3705`、`4069-4110` |
| NEW-9 | P4 | 7523 `check_lro` 死分支 + `eth.c:2606-2611` 仍每包调用后立即返回 | `ppe.c:3395-3399`、`eth.c:2606-2611` |
| NEW-10 | P4 | `compare_entry` 不比较 PPPoE/VPM/VLAN_LAYER，与 `foe_bind` same-key 掩码不一致；极端同 5T 不同 VLAN/PPPoE 时 `remove_flow`/keepalive 可能误认 | `ppe.c:2669-2684` vs `3637-3648` |
| NEW-11 | P4 | `foe_bind` 多播 `v^=0xc0` 分支不可达（候选过滤器先拒绝多播目的）；无害未验证路径 | `ppe.c:3649-3652`、`3163-3177` |

### 5.4 必须修复清单（按优先级）

1. **NEW-1（P1）**：`e->hash==0xffff` 分支不得用 `jiffies` 作 `lastused`；改为 `return 0`（`f->stats.lastused=0`）或基于 `e->last_cpu`（在 `insert_entry` 命中流时更新）上报；确保空闲/未绑定流按 30s `offload_timeout` 正常过期。
2. **NEW-2（P1）**：Path A owner 改为 per-block（`f->block` 或每 block `priv`）；`FLOW_BLOCK_UNBIND` 用同一 per-block owner 调 `flush_owner`；补测 fw4 reload 与 daemon clsact 增删互不影响。
3. **NEW-3（P2）**：IPv6_5T 上 TCP/UDP mangle 一律 `-EOPNOTSUPP`；删 `ppe.c:4524-4531` 回填（IPv4 保留 `set_ipv4_tuple(..., true)`）。
4. **NEW-4（P2）**：7523 非 bridge 规则在 `replace` 中直接检查 `FLOW_DISSECTOR_KEY_VLAN/CVLAN` 与 VLAN_POP/PUSH 动作；非 xPON 一律拒绝（不要依赖 `vlan_path`）；或把 VLAN 解析移出 `vlan_affected` 早退。
5. **NEW-12（P2）**：`insert_entry` 只解析一次 tuple；`find_bound_flow` 按 `V` 只扫 4 槽；对负匹配加轻量节流/空表短路。
6. **P3/P4**：NEW-5 收集后批量删；NEW-6 按 SoC 收窄/保留 M5 语义；NEW-7 传 gem 或注释说明；NEW-8 快照/READ_ONCE；NEW-9 清理；NEW-10 对齐 compare 掩码；NEW-11 删除或注明；P4-1 修两处注释；P4-3 改 `kvmalloc_array` 或按 SoC 分配；P3-4/P3-5 明确修或书面取舍。

### 5.5 复审建议
- 修完 NEW-1/NEW-2/NEW-3/NEW-4/NEW-12 后，重点回归：单向 UDP/无回包流 30s 过期与 pending 清理；fw4 reload × daemon clsact 增删交叉测试；7523 VLAN tagged 规则被拒；IPv6 端口 NAT 被拒；AP 模式下非卸载流 CPU 占用。
- 真机验证清单见 §4 与 §5.4；建议同时抓 `/sys/kernel/debug/ppe/regs`（`flows=`、`x3_ka_dropped`）、`/sys/kernel/debug/ppe/entries` 与 `tc -s`/`nft list flowtable` 前后对照。
