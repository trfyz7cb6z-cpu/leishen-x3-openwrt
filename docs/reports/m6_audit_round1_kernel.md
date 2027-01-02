状态: COMPLETE — 总结论: **NO-GO**（需先修复 3 项 P1 问题后再复审；当前各级计数：P0=0、P1=3、P2=6、P3=6、P4=7，合计 22 项）


# EN7523 PPE 硬件卸载补丁独立深审报告（第 1 轮全面体检）

- **审计员**：`audit2-kernel`（独立 Linux 内核 / EN7523 PPE 硬件卸载审计）
- **审计目标**：`<workspace>/m3-work/src/kernel-git/drivers/net/ethernet/airoha/` 下 `airoha_eth.c`、`airoha_eth.h`、`airoha_ppe.c`、`airoha_ppe_debugfs.c` 的未提交改动（与 `m5-kernel.patch` 逐字节一致）。
- **审计纪律**：全程严格只读源码与资料，不修改 `<vol1>/`、`/tmp/m3k/`、内核树或 `build_dir`，不运行会写 `build_dir` 的 `make`，不 ssh 连接设备。所有脚本与反汇编产物位于 `/tmp/m5audit_r1/kernel/`。

---

## 总体结论与计数摘要

**总结论：NO-GO（当前补丁不建议直接定版发布；修复下列 3 项 P1 后可复审转 GO）。**

| 级别 | 数量 | 编号与一句话概要 |
|---|---|---|
| **P0** | **0** | 无。 |
| **P1** | **3** | **P1-1**：keepalive 刷新在 NAPI 全局自旋锁内以实测 ~11.5k 次/秒做 512 桶遍历 + 16 字 SRAM 窗口重写 + 最长 100 µs 忙等（且原厂根本不这样做、硬件本身已刷时间戳）；**P1-2**：`e->hash` 未与槽归属核对即整槽覆盖/清 INVALID，`flow_entry_update` 还覆写 state 为 UNBIND / 置 `hash=0xffff` 不摘链表，造成跨流覆盖、误删与 ping-pong；**P1-3**：未绑定流（`hash==0xffff`、`ts=0`）`jiffies - idle*HZ` 32 位下溢写成 42.9 亿 jiffies，导致 nft flowtable `flow->timeout` 变负增量被 GC 立即过期，**连坐拆掉正在跑的其他方向卸载规则**（单向 UDP 等场景周期性闪断）。 |
| **P2** | **6** | **P2-1**：7523 按非 5T 的 RX `hash` 做 100 ms 节流，共享节流键的并发流互相推迟首绑/重绑；**P2-2**：UNBIND 条目用 8 位时间戳 mod 256 s 算 `idle` 使 `lastused` 回卷变新、拖慢超时；**P2-3**：`packets=0 bytes=0` 根因（无 stats 表 + `CONFIG_NET_AIROHA_FLOW_STATS` 未开，非越界；仅监控面影响）；**P2-4**：开启硬件 LRO 后 `check_lro` 按 RX `hash` 写槽污染 DDR 表/劫持 SRAM 槽；**P2-5**：非 v1 IPv6 端口 mangle 被静默忽略却返回 `in_hw` 成功；**P2-6**：非 xPON VLAN 的 `VLAN_POP` 空操作且 `vlan_path` 不记录 tag 匹配，tagged 规则丢 VLAN 剥离/匹配信息。 |
| **P3** | **6** | **P3-1**：部分掩码 `mangle_ipv4/ports` 忽略 mask、非 v1 匹配 mask 未验全 1；**P3-2**：非 v1 未强制要求 `redirect`（`odev==NULL` 生成 `PSE_PORT=0`）；**P3-3**：非 V1 `FLOW_BLOCK_UNBIND`（fw4 reload）不清理旧 flow block 的流（残留 rhashtable cookie 重用致 `-EEXIST`、幽灵流争槽与内存泄漏）；**P3-4**：7523 bind 无条件清 `TTL` bit 沿用了桥接 stock 值，路由流跳数不递减；**P3-5**：HNAPT 软件 tuple 匹配同时看 `new_tuple`，特殊 NAT/回流下可绑非当前 skb 键；**P3-6**：`x3_ipv6_smac_id` 钳位里 `& 0x1f` 使 `32→0` 等折返进 SMAC 表索引 0..15。 |
| **P4** | **7** | P4-1..P4-7：过时误导注释、`x3_drop_ka=0` 语义提示、`foe_flow` 分配 128 KiB（order-5）而仅用前 512 桶、`flow_stats_update` 使用一致性、debugfs IPv6 分支范围说明、非 WED/非 DSA GDM `etype` 观察项、`deinit` `rhashtable_destroy` 不逐个释放（详见 §1 末尾各条）。 |
| **合计** | **22** | P0=0，P1=3，P2=6，P3=6，P4=7。 |

> 说明：任务书列出的“已通过项”（组播 `V^0xc0`、同键含 UDP/VLAN/PPPoE、keepalive 刷新逻辑存在性、`flush_sram` 步长、原子 `x3_ka_dropped`、`x3_ipv6_smac_id` 基础钳位与 `READ_ONCE`、`x3_ipv6_offload=0` 门控、非 7523 V2 SoC 恢复 `TB_ENTRY_SIZE`、`commit_subflow_entry` 顺序、7523 L2 bridge 拒绝）**未作为问题重复报告**；本报告只报告其内部实现新引入的细节缺陷（如 P3-6 的 `& 0x1f` 折返、keepalive 刷新链路的 P1-1/P1-2）以及此前未深审的底层正确性问题（如 P1-3、P2-1、P2-4、P2-5、P2-6、P3-3）。


## 0. 审计范围与证据基线
- **补丁一致性**：`git -C m3-work/src/kernel-git diff`（4 文件 591+/149-）与 `<workspace>/x3-owrt/out/build/m5-kernel.patch` **逐字节一致**（45,826 B，1,167 行，sha256 `dcec428b10820c21cdc8f5566ef2aacf003d6d5c6f2d43a294dbf010291f8481`）。M5 的 `m5-kernel.patch` 与 `m4-kernel.patch` sha256 完全相同（即 M5 未再改内核补丁，改动全在守护/脚本）。
- 按文件拆分的 diff 与基线原文件位于 `/tmp/m5audit_r1/kernel/*.diff` 和 `/tmp/m5audit_r1/kernel/orig/`。
- 原厂模块取自 `<workspace>/x4-re/x3_dump/x3_rootfsA/lib/modules/`（`hw_nat.ko` BuildID `22492c8482d53d856f7eeadc59786c75eb3ecc5f`，未 strip，ARM32 EABI5），用 `llvm-objdump-14 -dr` 全量反汇编到 `/tmp/m5audit_r1/kernel/hw_nat.disasm`（75,899 行），同时提取 `eth.ko`、`qdma_lan.ko`、`fe_core.ko`、`mt_whnat.ko`、`swnat.ko` 到同目录 `*.disasm` 供交叉追踪。下文引用形如 `hw_nat:0x20c90` 均为原厂 `hw_nat.ko` `.text` 虚拟地址（可直接在 `hw_nat.disasm` 检索）。
- `.config`（OpenWrt build_dir 只读读取）确认：`CONFIG_NET_AIROHA=y`、`CONFIG_NET_AIROHA_PPE_DEBUGFS=y`、**`# CONFIG_NET_AIROHA_FLOW_STATS is not set`**。

---

## 1. 问题清单（按 P0–P4 分级，所有条目均给出精确 `文件:行号`、根因、触发场景/影响与修复建议）

**P0（致命崩溃/内存破坏/安全漏洞，可直接导致内核 panic 或任意代码执行）：无。**

### P1-1：keepalive 时间戳刷新在 NAPI softirq 全局锁内每包执行 O(512) 桶扫描 + 16 字 MMIO 提交与最长 100 µs 忙等，实测触发频率高达 ~11.5k 次/秒

- **位置**：
  - `drivers/net/ethernet/airoha/airoha_eth.c:2656-2671`（keepalive 副本丢弃分支，NAPI RX 上下文调用 `airoha_ppe_7523_keepalive_refresh`）；
  - `drivers/net/ethernet/airoha/airoha_ppe.c:3695-3715`（`airoha_ppe_7523_keepalive_refresh`）；
  - `drivers/net/ethernet/airoha/airoha_ppe.c:3664-3683`（`airoha_ppe_7523_find_bound_flow` 线性扫描 `for (i = 0; i < 0x200; i++)` 所有 512 个 `foe_flow` 桶链表）；
  - `drivers/net/ethernet/airoha/airoha_ppe.c:3708` → `:2691-2748`（`airoha_ppe_foe_commit_entry`）→ `:2665-2689`（`airoha_ppe_foe_commit_sram_entry`：16 次 `writel` 写 `0xf20..` + 写 `0xf1c` `REG|WR|REQ` + `read_poll_timeout_atomic(..., 10, 100, ...)` 最多 100 µs `udelay` 忙等）。
- **根因与证据**：
  1. **硬件本来就会更新 SRAM 中 BND 条目的 timestamp，且原厂驱动根本不做软件时间戳刷新**：
     - 反汇编原厂 `hw_nat.ko:PpeKeepAliveHandler`（`0x1c9d0..0x1cb0c`）：只调用 `FoeGetMacInfo`（`0x1c9f8`、`0x1ca08`）、`FoeToOrgTcpHdr`（`0x1cab8`）、`FoeToOrgUdpHdr`（`0x1cadc`）、`FoeToOrgIpHdr`（`0x1cae8`），把 keepalive 副本里的报文头改回原始头（用于协议栈处理分支）并清除 `skb` 内标志位（`0x1cafc-0x1cb04`），**没有任何 `getPpeEntry`/`getPpeEntryLocal`/`setPpeEntry`/`ib1` 时间戳读写**。
     - `PpeRxHandler`（`0x2088c`）中：
       - `reason==0x13`（`0x20c90: cmp r3,#19`）直接跳到 `0x20e08: mov r5,#1` 返回 1；
       - `reason==0x14`（`0x20cbc cmp r3,#20`）调 `PpeKeepAliveHandler`（`0x20cec`）后非零即跳 `0x20e08` 返回 1；
       - `reason==0x15`（`0x20cfc cmp r3,#21`）走 L2LU/GEM/ECNT hook 分支后（`0x20dfc`）跳到 `0x20e0c` 返回 `r5`（默认路径为 1）。
       - 返回前的公共尾 `0x20e0c..0x20e38` 只在 `HIR==10 || HIR==12` 且 **`index < 0x4000`（`0x20e18: cmp r6,#16384; bge 0x20e3c`）** 时才调一次 `setPpeEntry(r6, r4)`（`0x20e28`）；`r4` 来自开头 `getPpeEntryLocal(r6, sp+24)`（`0x209c0`）读出的原样条目，**原厂并未在其中改写时间戳**。返回 1 后在 `qdma_lan.ko:qdma_int2_rx`（`0x37174-0x371b0`）走 `bne 0x37184` → `0x371a8..0x371b0 __dev_kfree_skb_any` 把 skb 丢弃。
     - **线上反证（audit2-runtime 只读采样，s1/s2/s3 间隔 5 s）**：`entries`/`raw` word0（`ib1`）从 `20008aa5` → `20000aaa` → `20000aaf`（低 15 位 `0x0aa5` → `0x0aaa` → `0x0aaf`，每 5 s 恰 +5），在规则/重装不变的情况下 **硬件自行以 1 Hz 刷新 `ib1[14:0]` timestamp**。这解释了两件事：
       - ① `ib1` timestamp 是 15 bit、1 Hz tick（`FE_FOE_TS` 1 Hz）；`0x0d8`→`0x11b` 之类变化既有硬件自动刷新也有 `commit_entry` 写入，**不是区分 rule 重装的依据**；
       - ② 原厂 BND 条目时间戳由硬件维护（keepalive 只是把副本送 CPU、CPU 丢弃即可），软件在每个 keepalive 副本上重写条目属于**多余的重复提交**。
  2. **每次提交开销极高**：`m3-work` 仓库自带验证记录 `x3-owrt/reports/raw/m4_fix_verify.txt` 实测 4 条流 76 s 内 `x3_ka_dropped` 从 207 涨到 **893,507**（约 **11,700 次/秒** keepalive 副本，平均每流 ~2,900 次/秒，每 ~40 个数据包就产生 1 个 keepalive 副本，因为 `TB_CFG KEEPALIVE=3` 且 `REG_PPE_KEEPALIVE` 三个间隔字段均为 `1`：`airoha_ppe.c:604-607`）。
     - 在这 ~11.5k 次/秒的频率下，每个副本都在 `spin_lock_bh(&ppe_lock)` 内：
       - `airoha_ppe_7523_find_bound_flow` 全扫 512 个 `foe_flow[]` 桶 + `skb_find_tuple`（最坏还要 0..96 字节逐字节试解析）；
       - `airoha_ppe_foe_commit_entry` 写 16 个 MMIO 寄存器 + `wmb()` + 写 `REG_PPE_RAM_CTRL` + `read_poll_timeout_atomic` 最多 100 µs `udelay` 轮询（`airoha_ppe.c:2681-2684`）。
     - 即使平均每次只做 ~5–15 µs，`11.5k/s × 5–15 µs` = **单核 6%–17% CPU 时间花在关 BH 的全局自旋锁临界区内**，且跨 RX 队列的多个 NAPI 同时争用 `ppe_lock`（会与 `flow_offload_replace`、`flow_offload_stats`、debugfs `entries` 读取互斥），持续占用软中断预算、拉高高负载下的延迟和抖包风险。
  3. **附带写放大与覆盖风险**：每 ~0.3 ms 对一条 BND 条目做一次整槽 `SRAM_CTRL WR` 写回（携带 CPU 影子 `e->data`），会与硬件对该条目的内部状态/计数更新争抢，存在用旧的软件影子 `ib2`/`data`/`l2`/`ib1` 覆盖硬件最新字段的风险（详见 P1-2 与 P2-1）。
- **触发场景与影响**：任何启用了 keepalive（默认配置开启）且装有已卸载 5T 流的场景（AP 或路由），长流持续传输即触发上万次/秒的锁内 SRAM 重写。高负载/多流时可能导致 NAPI 轮询占满 softirq、锁竞争、延迟尖峰或吞吐抖动。
- **具体修复建议**：
  - **首选**：对齐原厂真实行为（原厂对 `0x13`/`0x15` 只是丢 skb 返回 1，不重写 FoE 时间戳）——`airoha_eth.c:2656-2671` 保持丢弃副本与计数，但**不要**在每个 keepalive 副本上调用 `airoha_ppe_7523_keepalive_refresh()`（或将 `airoha_ppe_7523_keepalive_refresh` 改为只做必要的轻量标记/限频刷新）。
  - 若仍担心极闲或极端场景老化，可在 `keepalive_refresh` 内按 `e` 做**基于 jiffies 的限频**（例如每个流最多每 5 s 真正刷新一次：`unsigned long last_ka` 存在 `struct airoha_flow_table_entry` 里，`time_before(jiffies, e->last_ka + 5*HZ)` 时直接跳过），并把查找改成按 tuple 计算 `V` 只查该桶对应的候选，而非全扫 512 桶；提交前先用 `airoha_ppe_foe_get_entry_locked`（FE 窗口读）读回真实 SRAM 条目并确认 `state==BIND` 且 tuple 匹配（详见 P1-2 修复）。

### P1-2：keepalive 刷新与槽删除直接用软件影子 `e->hash` 整槽覆盖硬件，未核对槽归属/硬件状态；多流共享桶时软件 `e->hash` 可指向已被其他流占用的硬件槽，造成跨流覆盖/误删

- **位置**：
  - `airoha_ppe.c:3695-3715`（`keepalive_refresh`：`if (e && e->hash < 0x200 && e->type == FLOW_TYPE_L4) { e->data.ib1 |= AIROHA_FOE_IB1_BIND_KEEPALIVE; airoha_ppe_foe_commit_entry(ppe, &e->data, e->hash, false); }` —— **既不恢复 BIND state，也不核对硬件槽 `e->hash` 当前装的是不是 `e` 自己的 tuple，也不读回硬件当前条目**）。
  - `airoha_ppe.c:3991`（`airoha_ppe_foe_flow_entry_update`：`e->data.ib1 = hwe.ib1;` 直接以硬件 `ib1` 覆盖软件 `e->data.ib1`；`airoha_ppe_foe_compare_entry`（`:2650-2663`）**只比较 `UDP`、`PACKET_TYPE` 和 tuple 字，不比较 `state` 位**，所以硬件老化为 `UNBIND`（`state=1`）后，`flow_entry_update` 不会把 `e` 移回 `pending_flows`（那段逻辑只在 `7552` 执行，见 `:3972-3984`），而是把 **`state=UNBIND` 的 `ib1` 写进 `e->data.ib1`**）。
  - `airoha_ppe.c:3588-3642`（`airoha_ppe_7523_foe_bind`）：选槽 `st2 = (hw2[0] >> 28) & 3u` 读的是 **`ppe->foe` CPU 影子**而非硬件 SRAM 实时读（`hw2 = (u32 *)((u8 *)ppe->foe + s2 * PPE_ENTRY_SIZE_SOC(ppe->eth))`，`:3590`）；而 `pick == e->hash` 时不移动链表。
  - `airoha_ppe.c:2796-2803`（`airoha_ppe_foe_remove_flow`）：`if (e->hash != 0xffff)` 直接把 `e->data.ib1` 置 `INVALID` 并 `airoha_ppe_foe_commit_entry(ppe, &e->data, e->hash, false)` 写到 `e->hash` 指向的硬件槽。
- **跨流冲突的形成路径（严格按代码推演）**：
  1. 流 A 绑在槽 `s`（`V` 桶组内 4 槽之一），`eA->hash = s`，`eA->list` 在 `foe_flow[s]`。
  2. 硬件老化把槽 `s` 的条目变为 `UNBIND`（60 s 空闲 `BND_AGE` 或超时）。`flow_offload_stats`/`airoha_ppe_flow_entry_update` 或 debugfs 读槽 `s` 时，`airoha_ppe_foe_get_entry_locked`（`:2509-2522`）从 FE 窗口读回真实 SRAM 并**写入影子 `ppe->foe[s]`**——于是影子 `hw2[0]` 的 `st2` 变为 `1`（UNBIND）。同时 `eA->hash` **仍为 `s`**，`eA` **仍在 `foe_flow[s]`**（`:3972` 的 `7552` 专属重置在 7523 不执行，`compare_entry` 对同 tuple 的 UNBIND 条目也返回 true，执行 `eA->data.ib1 = hwe.ib1` 使 `eA->data.ib1` state 变为 UNBIND）。
  3. 另一条与 A 哈希到同一 4 槽桶组 `V`（或 `find_bound_flow` 先命中 `eB`）的流 B 进来：`airoha_ppe_7523_foe_bind` 在桶组扫描中看到槽 `s` 的 `st2 == 1`（`unbind_slot = s`，`:3612`）→ `pick = s` → 把 **B 的条目写入硬件 SRAM 槽 `s`**，并把 `eB` 加入 `foe_flow[s]` 设 `eB->hash = s`（`:3637-3641`）。**此时 `eA` 仍留在 `foe_flow[s]` 且 `eA->hash == s`（旧主并未清除）**。
  4. 现在两个流的软件对象都声称拥有槽 `s`：
     - 若先收到 A 的 keepalive 副本：`keepalive_refresh` 按 tuple 找到 `eA`，直接 `commit_entry(..., eA->hash=s)` 把槽 `s` **整个覆写成 A 的条目**（B 的硬件绑定被瞬间踢掉，B 后续流量 miss 上 CPU，再触发 B 的 `foe_bind` 重绑 → 两流在同一槽上反复互相覆盖的 **ping-pong 抖动**）。若 `eA->data.ib1` 之前已被 `flow_entry_update` 写成 `UNBIND` state，`keepalive_refresh` 还会以 **`UNBIND` state** 提交，并未把流真正绑回 BND（对比 `foe_bind` 在 `:3626-3628` 专门做了 state=BIND 恢复，`keepalive_refresh` 漏了这一步！）。
     - 若此时删除 A 的 tc/nft 规则（`flow_offload_destroy` → `airoha_ppe_foe_flow_remove_entry` `:2854-2855` → `airoha_ppe_foe_remove_flow` `:2796-2803`）：`eA->hash` 还是 `s`（不为 `0xffff`），于是向槽 `s` 写入 `INVALID` state —— **把当前占用槽 `s` 的流 B 的硬件条目误清为 INVALID**，B 被迫断流回退 CPU 重学。
- **另一个清单/桶不一致点**：`airoha_ppe_foe_flow_entry_update` `:3986-3988` 在 `!airoha_ppe_foe_compare_entry(e, &hwe)`（例如槽 `s` 已被 B 占用，`memcmp` 不匹配）时执行 `e->hash = 0xffff; goto unlock;` —— **只改 `e->hash` 字段而不动 `e->list`**：于是 `e` 仍然挂在 `foe_flow[s]` 链表里却带着 `e->hash == 0xffff`；`airoha_ppe_find_pending_flow_by_skb`（`:3518` 要求 `e->hash == 0xffff` 且在 `pending_flows` 链表）**永远找不到它**，`keepalive_refresh`（`:3706` 要求 `e->hash < 0x200`）也跳过它；只能靠后续该流 CPU 报文触发 `insert_entry` 里的 `find_bound_flow` 路径（`:3794`）碰巧救回并重新 `hlist_del_init`/`add`（`:3637-3639`），若该流后续全是 keepalive 或一侧静默流量则长期残留不一致状态。
- **触发场景与影响**：同桶哈希碰撞（5T XOR-fold7 桶组只有 128 组 × 4 槽 = 512 槽，几十条流时生日碰撞很常见）+ 其中一条流空闲老化 / 规则删除 / 桶满重选槽。后果为：① 跨流覆盖/误删他人有效硬件条目导致流量闪断回 CPU；② keepalive 刷新把条目按 UNBIND 状态写回造成假刷新/无法恢复 BIND；③ `e->hash` 与链表桶、`pending_flows` 不一致使软件状态机漂移。
- **具体修复建议**：
  1. `airoha_ppe_foe_flow_entry_update`（`:3986-3991`）：对 7523 同样处理 `state != BIND` 与 tuple 不匹配的情况——当槽 `e->hash` 已失效（`state != BIND`）或 tuple 不再匹配 `e` 时，先 `hlist_del_init(&e->list)`，再置 `e->hash = 0xffff`，并把 `e->data.ib1` state 恢复为 `BIND` 后 `hlist_add_head(&e->list, &ppe->pending_flows)`（或加入专门的失效链表），**绝不把 `hwe.ib1` 的 `state` 位直接覆盖进 `e->data.ib1`**（只同步 `hwe.ib1` 的 timestamp 低 15 位）。
  2. `keepalive_refresh`（`:3706-3711`）：提交前先通过 `airoha_ppe_foe_get_entry_locked(ppe, e->hash)`（读 FE 窗口真实 SRAM，注意此处与外层锁关系，可在 `ppe_lock` 内调用）核对槽内当前条目的 `state == BIND` 且 tuple 与 `e` 匹配（`airoha_ppe_foe_compare_entry`）再写；同时恢复 `e->data.ib1` 的 `state=BIND`；最好只更新 timestamp（如果确需软件写）且加 `5*HZ` 每流最小间隔节流（或按 P1-1 直接去掉软件刷新）。
  3. `airoha_ppe_foe_remove_flow`（`:2796-2803`）：提交 `INVALID` 前先读回槽 `e->hash` 的真实 SRAM 内容并检查 `airoha_ppe_foe_compare_entry(e, &hwe)`（或槽归属仍属于 `e`）才清槽；若槽已被其他 tuple 占用，只从链表摘除自己、`e->hash = 0xffff`，**不要向该槽写 INVALID**。
  4. `airoha_ppe_7523_foe_bind`（`:3590` 附近）：判断 `free_slot`/`unbind_slot`/同键时通过 FE 窗口读真实 SRAM 槽 `s2` 的 `ib1`（在 `ppe_lock` 内调 `airoha_ppe_foe_get_entry_locked(ppe, s2)`，4 个槽每次 bind 读 4 次成本可控，或维护软件归属位图），避免用滞后的 `ppe->foe` 影子状态做槽位分配决策，并在覆盖 `UNBIND` 槽 `s2` 前把 `foe_flow[s2]` 中 `hash == s2` 的旧软件节点失效摘除（避免两个软件流同指一个槽）。

### P1-3：`airoha_ppe_flow_offload_stats` 对未绑定流（`e->hash == 0xffff`）或 `ts < 300 s` 的流计算 `jiffies - idle*HZ` 时发生 32 位无符号下溢，把 `flow->timeout` 写成巨大/回卷值，导致 nft flowtable 条目被 GC 立即判定过期，进而删掉活跃方向的硬件卸载规则

- **位置**：`drivers/net/ethernet/airoha/airoha_ppe.c:4528-4529`
  ```c
  idle = airoha_ppe_entry_idle_time(ppe, e);
  f->stats.lastused = jiffies - idle * HZ;
  ```
  依赖链：
  - `airoha_ppe_entry_idle_time()` `:3996-4002` → `airoha_ppe_foe_flow_entry_update()` `:3954-3994`（`e->hash == 0xffff` 时直接 `goto unlock`，不改 `e->data.ib1`）→ `airoha_ppe_get_entry_idle_time()` `:3899-3916`。
  - `e->data.ib1` 的来源：`airoha_ppe_foe_entry_prepare()` `:2005-2012` 构造 `ib1` 时 **`AIROHA_FOE_IB1_BIND_TIMESTAMP` 字段为 0**（`val` 只填了 state/type/UDP/VLAN/PPPoE/TTL，没有 timestamp），所以 `e->hash == 0xffff` 的 pending 流 `ts = 0`。
  - `FE_FOE_TS` 实测是 **1 Hz 秒计数器**：`airoha_ppe_get_timestamp()` 读 `REG_FE_FOE_TS & GENMASK(14,0)`（`airoha_ppe.c:275-279`，`airoha_regs.h:68`）；audit2-runtime 的 `raw` 采样 `ib1` 低 15 位每 5 s 恰好 +5（`0x0aa5→0x0aaa→0x0aaf`）。而 `get_entry_idle_time` 对 `state==BIND/FIN` 用 `now - ts`（15 bit，秒），对 `UNBIND/INVALID` 用 8 bit `UNBIND_TIMESTAMP`（`GENMASK(7,0)`，秒 mod 256）。
  - 内核 `HZ=100`（`.config:457,463`），`jiffies` 初始值 `INITIAL_JIFFIES = -300*HZ`（`include/linux/jiffies.h:320`），即任意时刻 `jiffies ≈ (uptime - 300) * HZ`（mod 2^32）；而 `FE_FOE_TS ≈ uptime`（从复位/上电起 1 Hz 计数）。
- **故障算术（严格推导）**：
  - 对 **pending/未绑定流**（`e->hash == 0xffff`、`e->data.ib1` 的 timestamp=0）：`ts=0`，`idle = now = FE_FOE_TS & 0x7fff ≈ T`（T=uptime 秒）。当设备 uptime **T ≥ 300 s（5 分钟）**（即 `jiffies` 跨过 `INITIAL_JIFFIES=-300*HZ` 回卷点变为小正数之后，几乎涵盖所有真实运行时段）时，`idle*HZ ≈ T*100`，而 `jiffies ≈ (T-300)*100` → **`jiffies` 比 `idle*HZ` 小约 300*HZ=30,000 jiffies**，`jiffies - idle*HZ` 按 32 位 `unsigned long` 无符号回卷到 `2^32 - 30000`（4294937296），零扩展存入 `u64 f->stats.lastused`（数值高达 42.9 亿 jiffies）。用 Python 精确按 C 类型与整数宽度复算（脚本 `/tmp/m5audit_r1/kernel/model_verify.py`，输出 `/tmp/m5audit_r1/kernel/model_verify.out`）：
    - `T=10s/100s`（jiffies 尚处于初始负区间）：`delta = +3000`（暂不过期，但 `lastused` 语义已错）；
    - **`T=400s`**：`jiffies=10000`，`lastused(u32)=4294937296`，`flow->timeout` 被写成 `4294940296`，`nf_flow_timeout_delta = -37000` → **立即过期**；
    - **`T=1000s`**：`jiffies=70000`，`flow->timeout = 4294940296`，`nf_flow_timeout_delta = -97000` → **立即过期**。
  - `nf_flow_table_offload.c:1040-1042`：
    ```c
    lastused = max_t(u64, stats[0].lastused, stats[1].lastused);
    offload->flow->timeout = max_t(u64, offload->flow->timeout,
                                   lastused + flow_offload_get_timeout(offload->flow));
    ```
    `lastused`(u64 ≈ 4.294e9) + `flow_offload_get_timeout`（TCP/UDP 默认 `offload_timeout = 30*HZ = 3000`，`nf_conntrack_proto_tcp.c:1658`、`nf_conntrack_proto_udp.c:278`）= `4294967296 - 30000 + 3000 = 429493...`（或略不同），`max_t(u64, flow->timeout, ...)` 选后者，**赋给 `u32 flow->timeout`**（`include/net/netfilter/nf_flow_table.h:192`）。回卷后 `flow->timeout ≈ 2^32 - 27000`。
  - `nf_flow_has_expired()` → `nf_flow_timeout_delta(flow->timeout)` = `(__s32)((u32)timeout - (u32)jiffies)` = `(__s32)(-27000)` → **≤ 0 → 立即判定过期**（`nf_flow_table_core.c:170`）。
  - 对 **bound 但 `ts < 300` 的流**（上电 300 s 内最后一次硬件刷新、之后进入统计查询）：`idle = now - ts`，当 `idle > jiffies/HZ = T-300` 即 `ts < 300` 时同样下溢（例：T=350 s、ts=100 s 的绑流在 350 s 被 GC 查 stats → `idle=250`，`idle*HZ=25000` > `jiffies=5000` → 回卷）。硬件老化后 `state=UNBIND` 时 `idle` 最多 255，T>555 s 后不会再下溢，但会受 8 位回卷影响（见 P2-2）。
- **触发场景与影响（重点回答"对 nf flowtable timeout/last_used 的影响"）**：
  - 路由模式 nft flowtable 下，`nf_flow_offload_gc_step`（`nf_flow_table_core.c:638-640`）对 `NF_FLOW_HW` 流在 `delta < 9*timeout/10` 时发起 `FLOW_CLS_STATS`（`nf_flow_table_offload.c:1150-1165`），`flow_offload_work_stats()`（`:1030-1054`）**同时查询 ORIGINAL 与 REPLY 两个方向**（若 `NF_FLOW_HW_BIDIRECTIONAL`），取 `max(lastused)`。
  - 只要某条 flowtable 流的**任一方向规则尚未被 CPU 报文触发绑定**（`e->hash == 0xffff`，如单向 UDP 下载、只用一个方向的流、或某方向暂时无包超过 10% offload_timeout=3 s），该方向的 `FLOW_CLS_STATS` 就返回上述回卷 `lastused` → `flow->timeout` 被写成负增量 → GC 立刻 `nf_flow_has_expired()` 成立 → `flow_offload_teardown` → `nf_flow_offload_del` → **ORIGINAL+REPLY 两个方向规则一起删除（`flow_offload_work_del` `nf_flow_table_offload.c:1011-1018`）**，**连正在硬件卸载的活跃方向也被拆掉**。随后后续报文落 CPU 重新触发 conntrack→offload 安装，循环往复（周期性 offload 抖动/吞吐塌陷），且每次 GC 都重复。
  - AP 模式下 tc flower 规则的 `FLOW_CLS_STATS` 只在用户态查询 stats（`tc -s filter`）时触发；若查到未绑定规则，`lastused` 巨大，仅影响 `tc` 显示的 used 值（`tcf_exts_stats_update`），不会触发 flowtable 自动过期（`tc` 规则生命周期由 x3-offloadd 控制），但同样是不正确值。
  - **不存在**"内嵌 stats 字段被误读成 pack/byte 计数导致每包刷新 last_used"的情况——`stats` 在本构建中恒为 0（见 P2-3），`lastused` 只来自 `ib1` 时间戳路径。
  - **典型必现触发例——单向 UDP 流**：`nft_flow_offload.c:163` 对 TCP 和 UDP 都无条件设置 `NF_FLOW_HW_BIDIRECTIONAL`，`flow_offload_rule_add` 因此为反向也下发一条 `FLOW_CLS_REPLACE` 规则进驱动 `pending_flows`。对于单向 UDP 流（如单向下行视频/RTP、单向 `iperf3 -u`、单向遥测上报，接收端不回送同 5T 的 UDP 包），**反向规则永远收不到包，永远停在 `e->hash == 0xffff`（`ts=0`）**。约 3 s（10% offload_timeout）后第一次 GC `FLOW_CLS_STATS` 命中该 pending 反向 → `P1-3` 下溢 → 整个 flow 的 `timeout` 被写坏 → GC 立刻把正向正在硬件跑的 UDP 流规则也 DEL 掉，随后流量重新触发 offload 安装，循环往复（周期性卸载闪断）。
- **修复建议**（关键：利用 `nf_flow_table_offload` 的 `max(lastused0, lastused1)` 语义，不能简单对未绑定流返回 `lastused=jiffies`，否则未绑定死流会被 GC 永远续期不过期）：
  1. 在 `airoha_ppe_flow_offload_stats` 非 v1 分支，对 **未绑定流或硬件已非 BIND/FIN 的流**直接 `return 0;`（保持调用者已清零的 `f->stats.lastused == 0`，不要写 `lastused`）：
     - 在 `nf_flow_table_offload.c:1035-1042` 中，`flow->timeout = max_t(u64, flow->timeout, lastused + timeout)`；当任一方向已绑定且活跃时，`lastused = max(0, bound_dir_lastused) ≈ jiffies`，活跃方向正常把整流 timeout 往后顺延（保持硬件卸载续期）；当某方向未绑定而另一方向活跃时，未绑定方向贡献 `0` 不会拉低 `max`（也不触发下溢）；当两个方向都未绑定/已掉绑时，`lastused + timeout` 是很小的数（远小于旧 `flow->timeout`），`max` 保持原 `flow->timeout` **不被续期**，未绑定/死流可按正常超时自然过期——这正是我们想要的语义。
  2. 对 `state == BIND || state == FIN` 且 `e->hash != 0xffff` 的正常绑定流：先用 `airoha_ppe_foe_get_entry_locked`（或保持现有 `flow_entry_update` 但修正 P1-2 不覆盖 state 的 bug）读到硬件 `ib1`，计算 `idle`（秒）后做无下溢保护 `idle = min_t(u32, idle, (u32)jiffies / HZ); f->stats.lastused = jiffies - idle * HZ;`。同时在 `flow_entry_update` 中**不要**把 UNBIND 的 state 位写进 `e->data.ib1`（详见 P1-2 修复）。
  3. `pkts`/`bytes` 增量在启用真实计数时改走 `flow_stats_update`。

### P2-1：7523 上用非 5T 的 RX-reported `hash` 作 `foe_check_time` 节流键，多个流共享同一节流桶导致并发流首绑/重绑相互推迟甚至饥饿

- **位置**：
  - `airoha_ppe.c:4769-4785`（`airoha_ppe_check_skb_gem`）：
    ```c
    if (airoha_ppe_hw_to_sw_idx(ppe, hash, &sw_idx))
        return;
    now = (u16)jiffies;
    diff = now - ppe->foe_check_time[sw_idx];
    if (diff < HZ / 10)
        return;
    ppe->foe_check_time[sw_idx] = now;
    airoha_ppe_foe_insert_entry(ppe, skb, sw_idx, rx_wlan, gem);
    ```
  - 7523 的 `airoha_ppe_hw_to_sw_idx` 已改为 `sw_idx = hw_idx = hash`（RX `msg1[14:0]`，`airoha_ppe.c:149-153`），**但 `hash` 在 EN7523 上不是 5T 查表槽 `V`，而是与端口/规则/哈希种子相关的非 5T 哈希**（仓库实证 `x3-owrt/reports/stock_table_slots_re.md` §5.3 第 162 行：“the fork's `hash` was unchanged across dports/rules/HASH_SEED/GLO_CFG-bit6 → it does not contain the 5-tuple ports”；`M3_acceptance.md:167` 实测两条不同数据流 hash 恒为 20885 与 16773，改 dport 不变）。
  - 同时 `airoha_ppe_foe_insert_entry` 在 7523 分支（`:3753-3804`）**完全不使用 `sw_idx` 来决定绑定点**，而是按 skb 5 元组查 `pending_flows`/`find_bound_flow` 后由 `airoha_ppe_7523_foe_bind` 绑到计算出的 `V` 桶。它在入口（`:3732`）还白读了一次 `airoha_ppe_foe_read_entry_locked(ppe, sw_idx, hwe)`（若 `sw_idx < 512` 还会走 FE `0xf1c` 读窗口读一个不相关的 SRAM 槽，若 `sw_idx >= 512` 读 CPU 影子里一个与流无关的槽，读到的 `state` 完全不能说明当前 skb 对应的流）。
- **根因与影响**：
  - `foe_check_time` 按 `hash` 做 100 ms（`HZ/10`，`HZ=100` 即 10 jiffies）节流。对同一 RX `hash` 值，**10 次/秒的预算被所有共享该 `hash` 的流瓜分**。
  - 触发场景：① 同时有几十条新流/未卸载流在跑（例如守护批量装规则或全网扫描/多客户端并发），它们若映射到少数几个 RX `hash` 值，每个 100 ms 窗口内只有碰巧第 1 个到达 CPU 的那条流被处理一次，其它 N-1 条流的包全部在 `diff < HZ/10` 处直接 return；② 某条流因桶满或碰撞掉回 CPU 重绑时，若同 `hash` 上持续有其它未卸载流不断刷新 `foe_check_time[sw_idx]`，掉绑流可能被长时间推迟重绑（非严格死锁，但吞吐长时间只有 CPU 水平或周期性延迟）；③ 每次真正进入 `insert_entry` 时做一次毫无意义的 `0xf1c` MMIO 窗口读（如果 `sw_idx` 恰好 `<512`）。
- **修复建议**：7523 上 `insert_entry` 既然已经改成“按 tuple 匹配流 + 按 `V` 绑槽”，节流键就不应该用 RX `hash`。建议：
  - 对 `pending_flows` 新流首绑：要么不限制（`pending_flows` 里有包到达就说明需要绑，且每条 `pending` 流绑一次就会离开 `pending_flows`，天然自限），要么对每个 `struct airoha_flow_table_entry` 增加 `unsigned long last_bind_try` 按流节流；
  - 对 `find_bound_flow` 重绑：在匹配到 `e` 之后按 `e->last_rebind_try` 做每流节流（例如 1 s 一次），而不是在调用 `insert_entry` 之前按 RX `hash` 一刀切；
  - `insert_entry` 入口在 7523 上跳过 `airoha_ppe_foe_read_entry_locked(ppe, sw_idx, hwe)`（7523 分支根本不用这里的 `hwe`/`state` 和下面的 `:3812 index = airoha_ppe_foe_get_entry_hash` 路径）。

### P2-2：`flow_offload_stats` 对硬件已 `UNBIND` 的槽用 8 位 `UNBIND_TIMESTAMP` 计算闲置时间，mod 256 s 回卷使已掉绑流 `lastused` 反复“变新”，造成 nft flowtable/conntrack 条目迟迟不过期

- **位置**：`airoha_ppe.c:3908-3915`（`get_entry_idle_time`）+ `:3991`（`flow_entry_update` 把 `state=UNBIND` 的 `hwe.ib1` 赋给 `e->data.ib1`）+ `:4528-4529`。
- **机制**：硬件 60 s（`BND_AGE` TCP/UDP delta=60，`airoha_ppe.c:407-416`）空闲后将 BND 老化为 UNBIND（`state=1`）。`flow_offload_stats` 调用 `flow_entry_update` 时因 `compare_entry` 只比 `UDP`/`TYPE` 和 tuple（不比 state），会把 `UNBIND` 的 `ib1` 写进 `e->data.ib1`（`e->hash` 仍保留）。随后 `get_entry_idle_time` 因 `state != BIND && != FIN` 进入 `else`：`ts` 取 `ib1[7:0]`，`now` 取 `FE_FOE_TS[7:0]`，结果 `idle` 恒为 `mod 256`（0..255 秒）。
  - 当条目在 UNBIND 下已空闲 `260 s` 时，`idle` 算出来是 `4 s`（不是 260 s），`f->stats.lastused = jiffies - 4*HZ` 显示“4 秒前还在用”。只要 `offload_timeout` 大于该残余 `idle`（默认 `offload_timeout=30*HZ=30 s`，残余 `idle < 30 s` 即发生），`nf_flow_table_offload.c:1041` 的 `max(flow->timeout, lastused + timeout)` 就会**把 `flow->timeout` 往后顺延**（最多反复顺延接近 256 s 周期），使 conntrack/flowtable 条目比预期存活更久（`nf_flow_table_extend_ct_timeout` 也继续把 conntrack 延寿）。若硬件 `ib1` 在 UNBIND 态仍随扫描更新 `ts` 低 8 位（部分 Airoha 代际扫描器行为），`idle` 甚至会一直接近 0，**导致掉绑流永不超时**。另外此时 `e` 仍挂在 `foe_flow[e->hash]` 且 `e->hash` 占着槽号，不触发主动重绑（除非再有 `FOE_UNHIT` 包触发 `insert_entry`）。
- **修复建议**：与 P1-3 合并修复——在 `airoha_ppe_flow_offload_stats` 读回硬件槽后判断 `state`：若 `state != AIROHA_FOE_STATE_BIND && state != AIROHA_FOE_STATE_FIN`（含 UNBIND/INVALID），或 `e->hash == 0xffff`，**直接返回、保持 `f->stats.lastused = 0`**（不再用 8 位 `UNBIND_TIMESTAMP` 计算 `idle`），由另一仍 BIND 的方向决定 `lastused` 续期；双方向都掉绑时 flowtable 按正常超时自然回收，不会因 256 s 模回卷被无限续期。

### P2-3：`packets=0 bytes=0` 根因确认（非越界/非错 offset；7523 无 stats 表且 `CONFIG_NET_AIROHA_FLOW_STATS` 未开）

- **位置**：`airoha_ppe_debugfs.c:205,271,284-287`；`airoha_ppe.c:93-115, 2358-2408, 2432-2489`；`airoha_eth.c:9421`；OpenWrt `.config:1904`。
- **证据链**：
  1. debugfs `entries`/`bind` 遍历：`struct airoha_foe_stats64 stats = {};`（`:205` 清零）→ `airoha_ppe_foe_entry_get_stats(ppe, i, &stats)`（`:271`）。
  2. `airoha_ppe_foe_entry_get_stats()`（`airoha_ppe.c:2373-2408`）：`ppe_num_stats_entries = airoha_ppe_get_total_num_stats_entries(ppe); if (ppe_num_stats_entries <= 0) return;`（`:2381-2383`），此时 `stats` 保持调用者预置的全 0。
  3. `airoha_ppe_get_total_num_stats_entries()`（`:104-115`）→ `airoha_ppe_get_num_stats_entries()`（`:93-102`）：`if (!IS_ENABLED(CONFIG_NET_AIROHA_FLOW_STATS)) return -EOPNOTSUPP;`；且 EN7523 `soc->ppe_stats_entries = 0`（`airoha_eth.c:9421`）。
  4. OpenWrt build `.config:1904` 明确 `# CONFIG_NET_AIROHA_FLOW_STATS is not set` → 函数恒返回 `-EOPNOTSUPP`，`stats` 恒全 0。**代码从未读取 64B FoE 条目内的任何字段当计数器**（`stats` 只可能由 `ppe->foe_stats[index]`（NPU DMA 共享统计区）与 `npu_stats_read` 填充，见 `:2394-2404`，且需 `npu && ppe->foe_stats`），不存在"把 MAC/tuple 当计数导致 last_used 被大数刷新"的路径。
  5. 原厂 EN7523 计数走独立硬件统计窗口而非 FoE 条目内嵌字段：反汇编 `hw_nat.ko:PpeFlowCounterRead`（`0x110a4`）读 FE `0xe50`（`movw r9,#3664`=`0xe50`，`0xbfb50e50`）、`0xe54`（`3668`）、`0xe58`（`3672`）、`0xe5c`（`3676`），写 `0xe50 = flow_id<<5` 与 `(2*flow_id+1)<<4` 再读 4 个计数器；`PpeFlowCounterHandle`（`0x111cc`）只支持 8 个 flow counter 槽（`cmp r1,#8`）；`ecnt_ppe_account_stats_get`（`0x15124`）读 FE `0x2000+grp*16`（`movw r0,#8196`=`0x2004`、`0x2000`、`0x2008` 等 ACNT 组窗口，`grp<63`）。FoE 条目里没有包/字节计数器（`stock_table_slots_re.md` §3 的 64B 条目逐字段布局也证实 word8/9 `rsv`、word10 `data`、word11-15 `l2`，无 stats）。
  6. 线上 `raw` 16 word 中只有 word0 的 timestamp/keepalive 位在变（`20008a85→20008aaa…`），其余 15 word 静止；`word8/word9` 全 0 → 与"64B 条目无计数器"一致；`ib1` 低 15 位每 5 s +5 是硬件 1 Hz 时间戳刷新（不是 rule 重装），bit15 在硬件条目（`entries`/`raw` 读 FE SRAM）与软件 `flows`（`e->data.ib1`）之间 1/0 差异是 `keepalive_refresh` 写 bit15=1 与硬件清零/状态机交互的结果。
- **影响**：仅监控面（`debugfs` `entries`/`bind` 与 `tc -s` 显示 packets/bytes=0；nf flowtable 的 `packets/bytes` 计数不更新，但 `lastused` 走 `ib1` 时间戳路径不受此影响）。这不是 over-read/offset bug。
- **修复建议（若需真正计数）**：EN7523 启用 `CONFIG_NET_AIROHA_FLOW_STATS` 不适用（`ppe_stats_entries=0`）；需按原厂实现 ACNT/flow-counter 窗口读取（FE `0xe50..0xe5c` + `ACNT_GRP` 分配，或 FE `0x2000+16*grp` 的 ACNT 组），或在摘要里注明 7523 不支持 per-flow 计数、避免误导运维。`flow_offload_stats` 中 `f->stats.pkts/bytes` 目前恒 0，无 64 位撕裂问题（一旦启用需走 `flow_stats_update` 并在 `flow_stats` 上加锁/用 u64 原子读）。


---

### P2-4：开启硬件 LRO（`ethtool -K … lro on` / `NETIF_F_GRO_HW`）后，`airoha_ppe_check_lro` 在 7523 上用 RX `hash` 作槽号写条目，污染 DDR 影子/表或与正常 5T 流绑定冲突

- **位置**：
  - `airoha_eth.c:2599-2612`：7523 上 `reason == HIT_UNBIND (0x0e)` 或 `FOE_UNHIT (0x0d)`（`airoha_qdma_should_check_ppe_skb`）且 `airoha_qdma_foe_entry_is_valid`（`hash != 0x7fff`）即调 `airoha_ppe_check_lro(q->qdma, q->skb, hash)`。默认 `netdev->features` **不含** `NETIF_F_GRO_HW`（`airoha_eth.c:8565-8566` `hw_features` 含而 `features` 只 `|= AIROHA_HW_FEATURES`），所以默认关闭（这也是默认运行未暴露此问题的原因）。
  - 一旦用户开启 `lro`：`airoha_ppe.c:3368` `sw_idx = hw_idx = hash`（RX 上报值，常见在 `0x4000..0x7fff`，与 `V` 无关）：
    - `:3406` 读 `sw_idx`：对 `sw_idx >= 512` 只是读 CPU 影子 `ppe->foe`（初始全 0，`state=INVALID`），`:3408-3423` 便进入“INVALID 分支”从 skb 构造 tuple；`:3468` `commit_entry(ppe, &entry, sw_idx, false)` 对 `sw_idx >= 512` **只写 CPU 影子内存、不写 SRAM FE 窗口**（`:2721` `if (sw_idx < sram_num_entries)` 不成立），却仍返回 0 并在 `:3469-3471` 把 `ppe->lro[qdma_id][free_slot]` 标为 `valid = true`！这条“LRO 条目”**根本没装进硬件 SRAM**，纯假象（LRO 硬件加速实际未生效或部分落在 DDR 表槽 `0x4000..0x7fff`）。
    - 对 `sw_idx >= 0x4000`：由于 `TB_BASE = foe_dma + 0x4000*64`，CPU 影子 `ppe->foe[sw_idx]`（`foe_dma + sw_idx*64`）**物理上正是硬件 DDR FoE 表**（`TB_BASE + (hash - 0x4000)*64 = foe_dma + hash*64`）！`check_lro` 直接把 `state=BIND`、出口指向 CPU（`PSE_PORT = CDM1/CDM2`）、`PORT_AG = 0x1f`、`NBQ = 11 + free_slot` 的条目写进了硬件 DDR 表 hash `sw_idx` 槽。若这些 `hash` 是 DRAM 查找候选槽，可能命中这条 CPU 定向条目导致流量被错误引流回 CPU；若 `hash < 512`（RX hash 落在 0..511 的情况），则 `check_lro` 会直接把 `sw_idx` 的 SRAM 槽改写为这条 LRO CPU 条目 —— 而该槽 `sw_idx` 属于某些 5T 流共享桶里的随机槽位，**会直接覆盖正常流通过 `airoha_ppe_7523_foe_bind` 绑在槽 `sw_idx` 的硬件 BND 条目**，把无辜的 5T 流劫持到 CPU（`PSE_PORT=CDM1`）！
- **修复建议**：在 7523 上**彻底禁用 `airoha_ppe_check_lro` 槽写入**（或直接把 7523 的 `netdev->hw_features` 去掉 `NETIF_F_GRO_HW` / 在 `check_lro` 开头 `if (airoha_is(eth, 7523)) return;`），或者在 `airoha_dev_set_features`/`ndo_features_check` 里拒绝 7523 开启 `NETIF_F_GRO_HW`，除非重新按 `V` 槽管理和完整 64B `lro` 条目语义实现。


---

### P2-5：非 v1 分支 IPv6 5T 规则的 TCP/UDP 端口 mangle 被静默丢弃却返回成功（`in_hw` 误报），导致硬件转发未改写端口

- **位置**：`airoha_ppe.c:4326-4328`（IPv6 tuple 只在循环前设置一次）+ `:4338-4347`（非 v1 下允许 `FLOW_ACT_MANGLE_HDR_TYPE_TCP/UDP` 通过 `airoha_ppe_flow_mangle_ports`）+ `:4367-4371`（循环后**只**对 IPv4 重新调用 `airoha_ppe_foe_entry_set_ipv4_tuple(&hwe, &data, true)`，IPv6 没有对应回填）。
- **根因**：`airoha_ppe_flow_offload_replace` 在 `:4328` 调 `airoha_ppe_foe_entry_set_ipv6_tuple(&hwe, &data)` 时把 `ports.key`（匹配用的原端口）写进 `hwe.ipv6.ports`；随后 `:4346` 处理 TCP/UDP mangle 把新端口写进 `data.src_port/dst_port`，但 **IPv6 路径在 mangle 之后从未把 `data.src_port/dst_port` 写回 `hwe`**。且 IPv6 5T（`PPE_PKT_TYPE_IPV6_ROUTE_5T`）在 64B 格式里根本没有 `new_tuple` 重写区（源码注释自己也承认 `NAT66/port translation has no rewrite tuple in this format` —— `:4341-4343`，但那个 `return -EOPNOTSUPP` 被 `if (v1 && addr_type == ...)` 限制了只在 V1 拒绝，V2/7523 漏掉了！）。
- **触发场景与影响**：当 `x3_ipv6_offload=1`（默认）时，若 tc flower（`pedit` 改 TCP/UDP 端口）或 nft flowtable 带有仅端口 NAT（NAT66 仅端口映射）规则，驱动返回 `0` 让规则显示 `in_hw`，且 7523 的 `foe_bind` 会把这条 `IPV6_ROUTE_5T` 条目绑进 SRAM。硬件按原 `ipv6.ports` 匹配并转发（IPv6_5T 只改 L2 MAC/TTL，不改端口），**端口转换根本没发生**——对端收到错误目的端口的报文直接丢弃，业务断流而 `tc` 显示 `in_hw` 掩盖原因（NAT66 改 IP 的规则因 `FLOW_ACT_MANGLE_HDR_TYPE_IP6` 走 `default: return -EOPNOTSUPP`（`:4357-4358`）反而被拒、安全落回 CPU；唯独仅端口 mangle 漏网）。
- **修复建议**：把 `:4344` 的判断改为不限于 V1：
  ```c
  if (addr_type == FLOW_DISSECTOR_KEY_IPV6_ADDRS &&
      (v1 || offload_type == PPE_PKT_TYPE_IPV6_ROUTE_5T))
      return -EOPNOTSUPP;
  ```
  即在 IPv6 5T（无 `new_tuple` 的格式）上对 TCP/UDP mangle 一律返回 `-EOPNOTSUPP`（IPv6_3T 虽无端口键也已在非 v1 不支持 3T，`offload_type` 只产生 `IPV4_HNAPT` 与 `IPV6_ROUTE_5T`，故直接 `if (addr_type == FLOW_DISSECTOR_KEY_IPV6_ADDRS) return -EOPNOTSUPP;` 在 TCP/UDP mangle 分支内最简洁、最安全）。

### P2-6：非 xPON 的 802.1Q VLAN 卸载规则丢失 tag 匹配/剥离信息：VLAN_POP 在 V2 分支为空操作，`vlan_path` 只对 xPON 生效，导致 tagged 入向流绑出不带 VLAN 处理（或带错 VLAN 层数）的 5T 条目

- **位置**：
  - `airoha_ppe.c:4202-4203`：`case FLOW_ACTION_VLAN_POP: break;`（V2 `replace` 动作循环里对 VLAN_POP **完全空处理**）。
  - `airoha_ppe.c:1065-1066`（`airoha_ppe_vlan_path`）：`if (!airoha_ppe_vlan_affected(path)) return 0;`，而 `airoha_ppe_vlan_affected` 定义为 `return path->ingress_xpon || path->egress_xpon;`（`:897-900`）——**非 GPON/xPON 的普通以太网 VLAN 接口（如 `eth0.100`、`lan4.100`、路由器 WAN 拨号 VLAN、带 VLAN tag 的 ISP 专线）`path->ingress_xpon` 和 `egress_xpon` 均为 false，函数在 `:1065` 提前返回，`path->match_tagged/match_tci/match_tpid` 保持全 0**（即使规则带了 `FLOW_DISSECTOR_KEY_VLAN`，因为解析 VLAN match 的代码在 `:1082`，位于这个提前 return 之后！）。
  - `airoha_ppe.c:4188-4201`：仅 `FLOW_ACTION_VLAN_PUSH` 修改 `data.vlan`（`data.vlan.num++`、存 vid）；`FLOW_ACTION_VLAN_POP` 没有对应减少/清除 `data.vlan.num`。
  - `airoha_ppe.c:2008-2009`：`entry_prepare` 直接把 `data->vlan.num` 写入 `ib1` 的 `VLAN_LAYER` 和 `VPM` 字段；`airoha_ppe_vlan_match`（`:1479-1480`）在 `!vlan_affected(path)` 时直接 `return !from_xpon`（不检查 `skb` VLAN tag 是否匹配 `vlan_id`）。
- **根因与触发场景**：这些代码本身是基线非 V1 通用实现，原本在 7523 上因“5T 基本绑不中/不命中”而未暴露；本补丁让 7523 的非 v1 `replace` 路径真正产出能在硬件命中的 `IPV4_HNAPT`/`IPV6_ROUTE_5T` BND 条目（实测 NAT 930 Mbps），于是这条带 VLAN 语义丢失的路径被真正激活：
  1. **入向带 VLAN tag、egress 剥 tag（VLAN 100 接口 ↔ untagged LAN 口路由，或 VLAN trunk 剥 tag 转发）**：
     - nft flowtable 规则含 `FLOW_DISSECTOR_KEY_VLAN (vlan_id=100)`（非 `in_vlan_ingress` 时）与 `FLOW_ACTION_VLAN_POP`；
     - 驱动生成的 FoE 条目 `VLAN_LAYER = data.vlan.num = 0`、`VPM = 0`（没有任何 POP/tag 层标记），同时 `vlan_match` 对入向 `skb` **不校验是否带 VLAN 100 tag**；
     - 后果：要么硬件 `VLAN_LAYER=0` 匹配不到 tagged 入向帧（规则装了 BND 但永不命中，白占 512 SRAM 槽和锁开销，且 `pending_flows`→`foe_flow` 后持续维护）；要么对不区分 `VLAN_LAYER` 查表的硬件路径命中后不执行预期的剥 tag 动作，把带 802.1Q tag 的原始内层改写帧发给 untagged 下一跳端口（接收端网卡/接口丢弃或投错 VLAN）。
  2. **入向 untagged、egress push VLAN tag（VLAN_PUSH）**：`data.vlan.num=1` 写进 `ib1` `VLAN_LAYER=1/VPM=1`、`l2->vlan1=vid`，`vlan_match` 不检查入向 untagged（虽不常冲突，但若同 IP/端口流既有 untagged 又有 VLAN tagged 两个实例——多 VRF/重叠 IP 规划——会把 untagged 流量的规则绑到 tagged 实例上或反之）。
  3. 对比 xPON 路径之所以没问题，是因为 `vlan_affected` 为 true 时 `:1082` 解析 `FLOW_DISSECTOR_KEY_VLAN` 填了 `match_tagged/match_tci/match_tpid/match_mask`，`vlan_match` 才严格匹配 VLAN。非 xPON VLAN 完全被跳过了这段校验。
- **修复建议**（保守、零误转发优先）：
  - 在 7523（或所有非 V1）`flow_offload_replace` 中，如果规则含 `FLOW_DISSECTOR_KEY_VLAN`、`FLOW_DISSECTOR_KEY_CVLAN`、`FLOW_ACTION_VLAN_POP` 或 `FLOW_ACTION_PPPOE_PUSH`（非 xPON），先返回 `-EOPNOTSUPP` 保持 CPU 路径，直到 VLAN tag 匹配键（入向 `match_tagged/match_tci` 存入 `vlan_path` 并在 `vlan_match` 对所有接口生效，而不仅限于 xPON）和硬件 VLAN 剥离语义明确验证为止；
  - 若希望支持非 xPON VLAN：把 `airoha_ppe_vlan_path` 中解析 `FLOW_DISSECTOR_KEY_VLAN` 和 VLAN push/pop `depth` 的代码移到 `if (!airoha_ppe_vlan_affected(path))` 提前返回之前，并同步维护 `data.vlan.num`（POP 时递减，PUSH 时递增，统一用 `path` 的 depth 校验），`vlan_encode` 同步设置 `VLAN_LAYER/VPM` 与 `l2->vlan1`（PE 剥外层 tag 用 `VPM` 指定 TPID 槽）。

### P3-1：非 v1 分支部分掩码 mangle（`pedit` partial mask）与未验证 ports/IP mask 在 7523 真机可命中场景下的健壮性问题

- **位置**：
  - `airoha_ppe_flow_mangle_ipv4`（`:799-818`）：`memcpy(dest, &act->mangle.val, sizeof(u32));` **完全忽略 `act->mangle.mask`**（offset 0 对 `src_addr`、offset 16 对 `dst_addr` 整体 4 字节覆盖）。对 nft flowtable 掩码恒为全 1（`nf_flow_table_offload.c:356,387`）无影响；对 tc flower `pedit` 部分字节掩码会把其它 3 个未被 mask 允许的字节覆盖成 `mangle.val` 中对应位置的字节，造成错误的 IP 重写（流量改写错地址发往错误主机！）。
  - `airoha_ppe_flow_mangle_ports`（`:777-797`）：`offset == 2` 时 `data->dst_port = cpu_to_be16(val)` 不检查 `mask`；`offset == 0` 时只按 `mask == ~cpu_to_be32(0xffff)` 区分源/目的端口（部分掩码时把 `(val >> 16)` 当源端口写入，掩码外字节被错误覆盖）。
  - `flow_offload_replace` 对非 v1 的匹配侧 mask（`:4280` `ports.mask`、`:4300` `addrs.mask->src/dst`、`:4319` IPv6 `addrs.mask`）**一律不检查是否全 1**（掩码检查全包在 `if (v1 && ...)` 里）！nft flowtable 与 x3-offloadd 的精确匹配掩码都是全 1，所以正常路径无影响；但用户手动 `tc filter add ... flower src_port 1000/0xff00`（掩码端口范围匹配）时，驱动忽略掩码按精确端口 `ports.key->src` 生成条目——方向是“把范围规则收窄成单端口”（不会扩大匹配范围导致误卸，但 `in_hw` 报告的范围规则实际只覆盖其中一个端口，其它端口流量回落 CPU，与 tc 语义不一致）。
- **修复建议**：对非 v1 在 `replace` 开头校验精确掩码（`ports.mask->src == htons(0xffff) && ports.mask->dst == htons(0xffff)`、IPv4 `addrs.mask` 全 1、IPv6 `memchr_inv` 全 `0xff`），不满足则返回 `-EOPNOTSUPP`（并附带 `NL_SET_ERR_MSG_MOD`）；`mangle_ipv4`/`mangle_ports` 要求全字/半字精确掩码，否则返回 `-EINVAL`/`-EOPNOTSUPP`（`mangle_ports` 已返回 int，改签名 `mangle_ipv4` 检查 mask 更干净）。

### P3-2：`flow_offload_replace` 非 v1 未要求 `FLOW_ACTION_REDIRECT`（`odev` 为 NULL 时不拒绝），导致生成 `ib2` `PSE_PORT=0` 的条目

- **位置**：`airoha_ppe.c:4017`（`odev = NULL`），仅 `case FLOW_ACTION_REDIRECT`（`:4171-4173`）赋值 `odev = act->dev`；函数返回前**无 `if (!odev) return -EOPNOTSUPP;` 检查**（v1 分支也未查，但 v1 `entry_prepare` 会检查 `netdev` 返回 `-EOPNOTSUPP`/`-EINVAL`；非 v1 `airoha_ppe_foe_entry_prepare` 在 `:2019 if (netdev)` 跳过整个出口端口配置块）。而 `l2->dest_mac/src_mac` 和 `is_valid_ether_addr`（`:4229`）只依赖 `data.eth`，不依赖 `odev`。若一条非桥 tc 规则有合法 `h_dest`/`h_source`（ETH_ADDRS 或 ETH mangle）但没有 `redirect` 动作（例如 tc flower `pedit` + `pass/continue`），`entry_prepare` 会带着 `ib2` `PSE_PORT = 0`（`val` 只设了 `PORT_AG=0`）成功返回并进入 `pending_flows`。
- **影响**：`PSE_PORT=0` 在 PPE 中通常指向 PSE CPU port / 特定默认口而非期望出口，命中后帧可能被送往 CPU 造成环路或发错端口。nft flowtable 规则都带 redirect（`nf_flow_table_offload.c:784`），x3-offloadd 也都带 redirect，故只在手写 tc 规则时触发。
- **修复建议**：在非 v1 且 `offload_type != PPE_PKT_TYPE_BRIDGE` 时，于 `entry_prepare` 调用前加 `if (!odev) { NL_SET_ERR_MSG_MOD(f->common.extack, "PPE flow requires redirect egress"); return -EOPNOTSUPP; }`（V1 可一并加）。

### P3-3：非 v1 在 `FLOW_BLOCK_UNBIND`（如 fw4 `nft` flowtable reload / `iptables` 重建）不清除该 flow block 拥有的软件流，残留 `e` 永久占用 rhashtable 键（cookie 地址重用可致 `-EEXIST`）并在 `foe_flow` 中与同名新流争槽

- **位置**：`airoha_ppe.c:6615-6628`（`FLOW_BLOCK_UNBIND` 只在 `ppe_version & AIROHA_FOE_V1` 时调用 `airoha_ppe_v1_flush_owner`（`:6622`））；非 V1 代码从不设置 `e->v1_owner`（`:4406` 在 `if (v1)` 内）也不把 `owner` 传给非 V1（`airoha_ppe_setup_tc_block_cb` 在 `:4762` 传 `owner = NULL`）。
- **根因与触发场景**：上游在 `:6310-6317` 注释中明确记录过一个行为：flowtable 被替换（例如每次 `fw4` reload：“the new one is bound before the old one is unbound”）时，旧 flowtable 中各流的 `FLOW_CLS_DESTROY` 是在 `UNBIND` 把驱动从回调列表移除之后才发出的。V1 已用 `v1_flush_owner` 解决了；**非 V1（含 7523 路由模式 nft flowtable，实测依赖 fw4 flowtable `flags offload`）没有对应的清理**。
- **后果链**：
  1. `fw4 reload`（`/etc/init.d/firewall reload`）替换 flowtable 后，旧 flow 的 `FLOW_CLS_DESTROY` 不再到达本驱动；
  2. 旧 `struct airoha_flow_table_entry *e_old` 永久留在 `eth->flow_table`（`rhashtable`，永不释放，内存泄漏）和 `ppe->foe_flow[pick]`（或 `pending_flows`）链表中，其 `e->cookie` 是已释放的旧 `flow_offload->tuplehash[i].tuple` 的内核指针值（`nf_flow_table_offload.c:917` `cls_flow->cookie = (unsigned long)tuple`）。注意驱动只在 `rhashtable` 键比较时使用这个数值（不主动解引用 `cookie` 指针，所以**不是 UAF 解引用**），但：
     - `foe_flow` 里残留的旧 `e_old` 与新 flowtable 为相同 5T 新建的规则 **tuple 相同**（且 IPv4 NAT 若新旧规则 tuple 相同 `new_tuple` 也相同，若 NAT 端口/映射不同则 `new_tuple` 不同）——`find_bound_flow` 和 `find_pending_flow_by_skb` 按 `list` 遍历匹配第一个同 tuple 的节点：旧节点若与新节点在同桶（`orig_tuple` 相同 → `V` 相同！）会先被命中，于是继续用旧规则（旧出口 MAC/旧 NAT 端口）重绑或刷新硬件条目，干扰新规则；
     - 旧 `e_old` 的硬件槽条目在老化或 keepalive 刷新下存活，新规则也可能因槽别名触发 P1-2 的互相覆盖；
     - 更隐蔽的是：旧 `flow_offload` 内存释放后，新 `flow_offload` 分配（`kmalloc`/`kmem_cache`）**复用同一地址**时，新 `replace` 的 `cookie` 与残留 `e_old->cookie` 数值相同，`airoha_ppe_flow_offload_replace` 开头的 `rhashtable_lookup(&eth->flow_table, &f->cookie, ...)`（`:4030-4032`）命中残留项并直接 `return -EEXIST`——**新流永远无法下发硬件卸载**（显示未卸载，只能靠后续 DESTROY 碰巧按同 cookie 删到残留项才恢复）。由于长期不释放，槽位/链表中“幽灵流”不断累积，连 x3-offloadd 按 TTL 规则删规则都删不掉它（tc destroy 只删自己的 cookie）。
- **修复建议**：为非 V1 也记录 flow block `owner`（`struct flow_block_cb` 的 `priv` 或 `cb_priv`；在 `airoha_ppe_tc_block_cb` 调 `airoha_ppe_flow_offload_cmd` 时传入 `cb_priv` 作为 `owner`），并在 `FLOW_BLOCK_UNBIND` 时对非 V1 也执行清理该 `owner` 全部流的逻辑（遍历 `rhashtable` 找 `e->owner == owner` 的流，从 rhashtable、`foe_flow`/`pending_flows` 摘下、清理对应硬件槽（仅当槽仍属于它）、`kfree`）——与 V1 的 `v1_flush_owner` 对称实现，同时处理 `pending_flows` 与 `foe_flow` 里的节点。

### P3-4：7523 `foe_bind` 无条件清 `TTL` bit（`ib1[24]=0`）沿用了桥接 stock 配置，路由模式 NAT 下硬件不做跳数递减（TTL/Hop Limit 不 -1）

- **位置**：`airoha_ppe.c:3629` `e->data.ib1 &= ~AIROHA_FOE_IB1_BIND_TTL; /* TTL=0 like stock */`（对 `IPV4_HNAPT` 和 `IPV6_ROUTE_5T` 一律清）。
- **依据与影响**：`AIROHA_FOE_IB1_BIND_TTL = BIT(24)`（`airoha_eth.h:563`），即 TTL/hop-limit 递减使能位（上游 `entry_prepare` 默认置 1；stock 桥接流量条目中该位为 0 是因为桥接不需要减 TTL）。在路由模式 nft flowtable 卸载（`offload_type = PPE_PKT_TYPE_IPV4_HNAPT` 或 `IPV6_ROUTE_5T`）下，硬件命中转发后 TTL 不减 1（若该位控制 TTL 重写）：业务连通性不受影响（多跳一跳变少跳，TTL 值比正常路由大 1），但 traceroute/tracert 会“跳过” X3 这一跳、防环 TTL 保护被削弱。注意在 7523 上桥接 tc 规则与路由 nft 规则都用 `PPE_PKT_TYPE_IPV4_HNAPT`（type 0），需区分桥接与路由场景（如按 `e` 是否来自非 v1 非 xPON 的桥 `addr_type` 区分——目前 `replace` 的 `addr_type == 0` 才走 `BRIDGE`，IPv4 桥接走的是 `IPV4_HNAPT`，可按 `egress` GDM 是否 WAN/LAN 或 `data` 端口判定，或至少在文档注明当前桥路由 TTL 行为）。
- **建议**：对确认为桥接语义的 `7523` 规则清 `TTL` 位，对路由语义保留 `AIROHA_FOE_IB1_BIND_TTL`（或 A/B 验证置位后正常路由且 traceroute 显示正常 hop 递减）；若不确认路由侧 bit24 硬件语义，列为 P3 观察项并在 `hit_condition` 实验矩阵中补测路由 TTL 验证。

---

### P3-5：`airoha_ppe_foe_entry_match_skb_tuple` 对 IPv4 HNAPT 同时按 `orig_tuple` 或 `new_tuple` 匹配，`find_bound_flow`/`insert_entry` 可能选中键与当前 skb tuple 不同的流去绑槽

**位置**：`airoha_ppe.c:3492-3496`（`return match(orig_tuple) || match(new_tuple);`）→ 被 `airoha_ppe_7523_find_bound_flow`（`:3678`）和 `airoha_ppe_find_pending_flow_by_skb`（`:3521`）调用；`airoha_ppe_7523_foe_bind`（`:3567`）随后**不校验当前 skb 的 tuple**，直接用 `e->data.words[1]`（`orig_tuple`）计算 `V` 和键提交。
**根因与触发场景**：`orig`/`new` 对普通非对称 SNAT/DNAT 不重叠（源目互换），日常 NAT 流量不会误中；但在 **NAT hairpin 回流**（内网访问公网映射口经 loopback SNAT/DNAT，其 `new_tuple` 与内网另一真实连接的 `orig_tuple` 重合）或 NAT 端口池与内部目的端口规划重叠时，入向包会匹配到另一条流的 `e`，驱动把 `e` 的 `orig_tuple` 条目写到 `V(e->orig)` 槽里。
**影响**：条目键不是当前包 5T，所以当前包**不会被错误转发到别的地址**（硬件不匹配它，只继续落 CPU），但会导致该 `e` 反复重装、占用 SRAM 桶槽并和其它流争槽（触发 P1-2 槽别名），且 keepalive_refresh 也可能刷到不相干的流。
**修复建议**：为 `airoha_ppe_foe_entry_match_skb_tuple` 增加方向/模式参数，7523 的 `find_bound_flow` 只按 `orig_tuple`（与硬件查表键严格一致）匹配；若保留 `new_tuple` 兜底，须在 `foe_bind` 前确认传入 `skb` 解析出的 tuple 等于 `kw`（`orig_tuple`），否则不绑或仅刷新。

### P3-6：`x3_ipv6_smac_id` 钳位实现的 `& 0x1f` 会把超范围非法值“折返”成 SMAC 表索引 `0..15`（如 32→0、33→1、-32→0），而不是注释承诺的回落到 `0x10`

- **位置**：`airoha_ppe.c:158-167`
  ```c
  static u32 airoha_ppe_7523_smac_id(void)
  {
      u32 id = READ_ONCE(x3_ipv6_smac_id) & 0x1f;

      return id == 0x10 ? id : (id < 0x10 ? id : 0x10);
  }
  ```
- **根因与触发场景**：这不是重复报已通过的“参数加钳位/READ_ONCE”修复本身，而是该修复内部表达式引入的新细节缺陷：`& 0x1f` 先把任意 `int` 对 32 取模。按上方注释（`:158-161`）设计意图“0..15 会索引 SMAC 重写表，17..31 未定义，所以把未知值钳位到 0x10 以留在已验证路径”，以及 `MODULE_PARM_DESC`（`:34`）说明的合法域 `0x00–0x10`：
  - 用户若写入 `x3_ipv6_smac_id=32`（0x20）、`33`（0x21）、`48+1=49`、`-32` 等越界值，预期回落到安全的 `0x10`，结果分别变成 `0x00`、`0x01`、`0x01`、`0x00` —— **恰恰落进了注释说要避开的未验证 `0..15` SMAC 重写表索引区间**（`& 0x1f` 把任意 `0x20+k` 折成 `k`，因此 `0..15` 会被大量输入值命中，而只有 `17..31` 这些真正落在最终 mask 区间后半段的值会落到 `0x10`）。
  - 若 SMAC 表 slot `0` 未被填充（或不是期望的出口 MAC），所有 IPv6 5T 卸载条目的源 MAC 会被重写为未初始化/错误表项的 MAC（例如全 0 MAC），导致上游交换机/路由按源 MAC 过滤丢包或 IPv6 邻居异常，且 root 很难从参数回读（`/sys/module/airoha_eth/parameters/x3_ipv6_smac_id` 显示的还是写入的 `32`，不是生效的 `0`）排查原因。
- **影响**：仅在管理员显式把模块参数改为非 `0..16` 的特定值时触发（默认 `0x10` 不受影响，`x3_ipv6_smac_id` 不可安全热改语义也应注明）。评 P3。
- **具体修复代码**：
  ```c
  static u32 airoha_ppe_7523_smac_id(void)
  {
      int v = READ_ONCE(x3_ipv6_smac_id);

      return (v >= 0 && v <= 0x10) ? (u32)v : 0x10;
  }
  ```
  （去掉 `& 0x1f`，对负值也直接回落 `0x10`，与注释和 `MODULE_PARM_DESC` 完全一致；若希望仅允许 `0x10`，更稳妥是 `return v == 0x10 ? 0x10 : 0x10;` 或白名单内值并打印一次性告警。）

---

### P4-1：过时/误导性代码注释残留（`hw_init` 80B 旧注释、`keepalive_refresh` 原厂行为误述）

- **位置与内容**：
  - `airoha_ppe.c:577-579`（`hw_init` 内）残留旧注释 `"The SDK uses 80-byte FoE entries on EN7523. The stock register dump below has TB_ENTRY_SIZE cleared, so restore that bit after loading..."`，与紧接着的 `:590-592` 新注释 `"EN7523 leaves TB_ENTRY_SIZE clear -> 64-byte FoE entries"` 直接矛盾（代码本身已正确只在非 7523 上恢复 `TB_ENTRY_SIZE`）。
  - `airoha_eth.c:2331-2345` 和 `airoha_ppe.c:3689-3693` 注释声称 vendor `PpeKeepAliveHandler` 先刷新 FoE 时间戳再返回 1——经反汇编核实 `PpeKeepAliveHandler`（`hw_nat:0x1c9d0`）从不读写 FoE 表，只做报文头 `FoeToOrg*` 还原。
- **建议**：删除旧矛盾注释，更正 keepalive 注释描述，避免误导后续维护者。

### P4-2：模块参数 `x3_drop_ka=0` 会让 PPE 已改写副本进入协议栈（建议在 MODULE_PARM_DESC 明确 A/B 诊断语义）

- **位置**：`airoha_eth.c:2349-2350`（`module_param(x3_drop_ka, int, 0644)` 及 `MODULE_PARM_DESC`）与 `:2656`（`READ_ONCE(x3_drop_ka)` 同时门控丢弃与刷新）。
- **影响**：`x3_drop_ka=0` 关闭丢弃后，PPE 已经转发过的原包副本（且头部为 PPE 修改后的头，并未经原厂 `FoeToOrg*` 还原）会注入 Linux bridge/协议栈，产生重复帧/TCP 序列号重复等干扰——这是刻意保留的 A/B 对照开关，合理，但 `MODULE_PARM_DESC` 只写了 "drop... and refresh"，未提示 `0` 会引入重复包。建议在描述字符串中补充 "0 = deliver duplicates to stack (A/B diagnostic only)"。"

### P4-3：7523 上 `foe_flow` 按 `0x8000`（32,768 桶）分配 128 KiB（order-5 连续页）而实际只用前 512 桶

- **位置**：`airoha_ppe.c:6766` `ppe->foe_flow = devm_kcalloc(eth->dev, ppe_num_entries, sizeof(*ppe->foe_flow), GFP_KERNEL);`（`ppe_num_entries` 对 7523 为 `0x8000`）。
- **影响**：`ppe->foe_flow` 在 7523 下只使用前 512 个桶（`foe_bind` 只选 `<0x200`，`find_bound_flow` 只扫 `0..0x1ff`），但分配了 `0x8000 * 4B = 128 KiB` 连续物理内存（`kmalloc` 需 order-5 连续页）。设备 boot probe 早期内存碎片少一般能分到，但在内存高度碎片化环境重新分配时有 `-ENOMEM` 失败风险且浪费 ~126 KiB。
- **建议**：若保持代码逻辑不动可改用 `kvmalloc_array(ppe_num_entries, sizeof(*ppe->foe_flow), GFP_KERNEL)`（配 `kvfree`）避免高阶连续页分配；或在 7523 下分配 `0x200` 桶并把非 V1 中按 `airoha_ppe_get_total_num_entries(ppe)`（如 `:5098` 全桶遍历、`:3813` 分支）索引 `foe_flow` 的循环上界在 7523 下同步限制为 `min(ppe_num_entries, 0x200)`。

### P4-4：`flow_offload_stats` 非 v1 分支直接写 `f->stats` 而未使用 `flow_stats_update()`（便于未来接入计数时同步）

- **位置**：`airoha_ppe.c:4528-4538`（直接写 `f->stats.lastused = ...` 和 `f->stats.pkts += ...`），对比 v1 分支 `:4523` 使用 `flow_stats_update(&f->stats, ...)`。
- **影响**：当前 7523 `stats` 恒 0，所以 `pkts/bytes` 增量为 0 无实际数据竞争；若未来按 P2-3 建议接入 ACNT/flow-counter 真实计数，非原子的 `f->stats.pkts += ...` 在 32 位 ARM 上并发读统计时可能出现 64 位撕裂或漏加/重复加。
- **建议**：修复 P1-3/P2-2 时一并使用 `flow_stats_update(&f->stats, delta_bytes, delta_pkts, 0, lastused, FLOW_ACTION_HW_STATS_DELAYED)`。

### P4-5：debugfs `entries` 对 7523 `type >= IPV6_ROUTE_3T`（含 3T/6RD）统一按 `smac_id` 分支解析的覆盖范围说明

- **位置**：`airoha_ppe_debugfs.c:247-263`（`else if (type >= PPE_PKT_TYPE_IPV6_ROUTE_3T)`，`IPV6_ROUTE_3T=4`、`IPV6_ROUTE_5T=5`、`IPV6_6RD=7`）。
- **影响**：若 SRAM 槽中因异常/残留存在 `type=6`（未定义）或 3T/6RD 类型条目，也会按 IPv6 紧凑布局取 `src_mac_hi` 作 `smac_id` 打印（`type_name` 对未知 type 已安全回退 `"UNKNOWN"`，无越界风险）。正常 7523 代码只绑定 HNAPT(0) 和 IPv6_5T(5)，无实际问题，仅作显示说明。

### P4-6：非 WiFi（非 WED）且非 DSA 的 GDM 出口在 `entry_prepare` 中保留 `l2->etype = ETH_P_IP (0x0800)`，与 stock 有线出口码（如 `0x0101`/`0x8410`）不同（观察项）

**位置**：`airoha_ppe.c:2172`（`l2->etype = ETH_P_IP`）及 `:2206-2216`（仅 `wlan_etype >= 0`、`dsa_port >= 0`、`xpon_flow`、`pppoe` 时覆盖）。
**依据与影响**：stock dump 中 IPv4 HNAPT 非 WED 条目 `etype` 为 `0x0101`/`0x8410`（`hit_condition_re.md:13` 指出 `etype` 更像出口重写/tag 码而非匹配键）。硬件匹配不依赖它（已证非键），但若未来在纯 GDM 有线出口（不经 WED/DSA）发现 BND 但转发落错口/丢帧，可将此项与 stock `0x0101` 对照 A/B。当前实测经 WED 到 WiFi STA 的 IPv4 5T（809–930 Mbps）与有线 `lan4` 入向 DNAT 路径工作正常，故仅列为 P4 观察项，不阻塞发布。

### P4-7：`airoha_ppe_deinit` / probe 错误回滚调用 `rhashtable_destroy` 而不遍历释放剩余流对象（基线已有，仅卸载/错误路径触发）

**位置**：`airoha_ppe.c:6869-6871` 和 `:6921-6922`（`rhashtable_destroy(&ppe->l2_flows); rhashtable_destroy(&eth->flow_table);`）。
**根因与影响**：`rhashtable_destroy` 只释放桶表而不调用元素 free 回调；若 deinit/probe 失败回滚时 `eth->flow_table` 或 `pending_flows`/`foe_flow` 中仍有 `kzalloc` 出来的 `struct airoha_flow_table_entry`，这些结构体不会被 `kfree`（内存泄漏，且 hlist 节点随内存失效）。本驱动在 X3 上为内置 `=y` 正常不会 `rmmod`，正常 `FLOW_CLS_DESTROY` 已正确释放（见 §2.7），故列 P4（与正常 DESTROY 无关，P3-3 所述 fw4 reload 的残留清理是运行时持续累积问题，更重要）。

---

## 2. 逐项重点排查结论（按任务书 1–7 编号组织，与 §1 问题编号交叉引用）

### 2.1 排查项 1：FoE 条目 commit 的原子性 / 字节序 / 写入顺序 / 内存屏障

**结论：非半写风险（原厂亦为先写 payload 再写 state/BIND）；但 `wmb()` 用在 coherent 内存上正确，窗口写与影子顺序需说明；存在影子与硬件真实槽不同步的问题（已在 P1-2 记录）。**

- **FE 窗口写入顺序**（`airoha_ppe.c:2665-2689` `airoha_ppe_foe_commit_sram_entry`）：
  ```c
  for (i = 0; i < PPE_ENTRY_SIZE_SOC(ppe->eth) / sizeof(u32); i++)   /* 16 字，i=0..15 */
      airoha_fe_wr(ppe->eth, REG_PPE_RAM_ENTRY(ppe2, i), ptr[i]);   /* 0xf20 + 4*i */
  wmb();
  airoha_fe_wr(ppe->eth, REG_PPE_RAM_CTRL(ppe2),
               FIELD_PREP(PPE_SRAM_CTRL_ENTRY_MASK, hw_idx) |
               PPE_SRAM_CTRL_WR_MASK | PPE_SRAM_CTRL_REQ_MASK);      /* 0xf1c = (idx<<8)|3 */
  err = read_poll_timeout_atomic(airoha_fe_rr, val,
                                 val & PPE_SRAM_CTRL_ACK_MASK,
                                 10, 100, false, ppe->eth,
                                 REG_PPE_RAM_CTRL(ppe2));
  ```
  - 关键机制：**写 `0xf20..0xf5c` 只是写 CPU 侧的 FE 窗口 staging buffer（暂存寄存器），尚未写入 PPE SRAM 表；只有随后写 `0xf1c = (idx<<8)|3`（WR=1, REQ=1）硬件才真正一次性搬运/提交到 SRAM 槽 `hw_idx`。** 因此“第 0 字含 state=BIND 先写 staging 是否导致半写”——**不会**：在 `0xf1c` 写命令发出前，硬件查表看不到 staging 里的任何新内容。`airoha_fe_wr` 底层是 `writel`（`airoha_eth.c:78-81`），ARM `writel` 自带 `dmb` 保证 device-nGnRE 寄存器写严格按序到达，staging 16 字必然在 `0xf1c` 命令前写完。
  - **与原厂 `hw_nat` 逐指令对比**（`hw_nat.disasm`）：
    - `setPpeEntry`（`0xc9d0`）：`_raw_spin_lock_irqsave`（`0xc9f4`）→ `memcpy(PpeFoeBase + gPpeFoeSize*index, data, gPpeFoeSize)`（`0xca10`）→ `sramSetOneEntry`（`0xca20`）→ `sramSetEntryValue(index)`（`0xca28`）→ `_raw_spin_unlock_irqrestore`（`0xca34`）。
    - `sramSetOneEntry`（`0xc988`）：循环 `for (r4=0; r4 < gPpeFoeSize; r4+=4) set_frame_engine_data(0xbfb50f20 + r4, *(u32*)((u8*)ptr - 4 + 4 + r4))` —— **同样从 `r4=0` 到 `gPpeFoeSize-4`（64B 即 16 字）正序写 staging `0xf20..`**，第 0 字也是第一个写进 staging！
    - `sramSetEntryValue`（`0xc898`）：写 `0xbfb50f1c = ((index << 8) & 0x00ffff00) | 3`（`|3` = WR(1)|REQ(1)，完全一致），随后最多 **10 次**循环 `get_frame_engine_data(0xbfb50f1c)` 检查返回值 `< 0`（即 **bit31 `ACK=1` 时符号位为负**，`cmp r3,#0; blt done`，最多 10 次紧轮询无 udelay，失败返回 `-61`）。
  - **fork 与原厂唯一差异（P4 级差异，非 bug）**：fork 轮询 `ACK` 超时用 `delay_us=10, timeout_us=100`（最多约 10 次 `udelay(10)`，最多约 100 µs 忙等）；`commit_sram_entry` 有 `wmb()`，用 `spin_lock_bh(&ppe_lock)` 串行化所有调用者（唯一外部不加 `ppe_lock` 的调用点 `airoha_ppe_flush_sram_entries` 在 `airoha_ppe_init`（`:6801`）中先于 `eth->ppe_dev`/`offload_setup_done` 发布前执行，单线程初始化安全；对 7523 `flush_sram` 的循环是按 `sram_num_entries = ppe_sram_entries * num_ppe = 512*1 = 512` 步进（`airoha_ppe.c:117-122, 4603`），不是 `0x4000`，因为 `sram_num_entries` 取自 `soc->ppe_sram_entries` 而非 `airoha_ppe_get_total_num_entries()`（后者对 7523 返回 `0x8000`）——**这点安全无误**，`TB_CFG` SRAM 槽数也是 7（512））。
  - **`REG_PPE_RAM_CTRL` `ppe2` 位判定**：`bool ppe2 = sw_idx >= ppe->eth->soc->ppe_sram_entries;`（`:2668`）对 7523 `soc->ppe_sram_entries=512`、`num_ppe=1`，`commit_entry` 只在 `sw_idx < sram_num_entries(512)` 时调 `commit_sram_entry`，所以 `ppe2` 恒为 `false`（写 `REG_PPE_RAM_CTRL(0)` = `0xc00+0x31c` = FE `0xf1c`），不会误用 PPE2 窗口。
  - **DDR 影子与 FE 窗口的一致性**：7523 硬件 5T 查表走的是 **SRAM 内部表（FE `0xf1c`/`0xf20` 窗口对应的 SRAM）**，DDR 影子（`foe_dma + hash*64`）只对 hash≥0x4000 的 DRAM 表有效（`TB_BASE = foe_dma + 0x4000*64`，`:394-397` 指向影子偏移 1 MiB，正好对应 `hash=0x4000`）。因此 `sw_idx < 0x200` 时写 `ppe->foe + sw_idx*64` 只是 CPU 软件影子，硬件 SRAM 由 `0xf1c/0xf20` 写入，二者分开是正确的；`airoha_ppe_foe_get_entry_locked`（`:2501-2523`）对 `sw_idx < 512` 总是先通过 `0xf1c` `cmd=1` 读窗口读回真实 SRAM 到影子再返回（不是盲读内存），所以 `read_entry_locked` 读到的是真实 SRAM 内容。
  - **`wmb()` / `dma_wmb()`**：`dma_alloc_coherent` 内存在 ARM 上是 Normal Non-Cacheable（`DMA_MEMORY` 映射）；`memcpy` 影子后 `wmb()`（`:2706`）在 FE 窗口写之前执行——由于硬件 SRAM 查表**不读这段 coherent 内存**，真正起屏障作用的是 `airoha_fe_wr` 的 `writel`（内含 DMA/MMIO 写屏障语义）；`wmb()` 对 coherent 影子写本身无害且能防止 CPU 编译器重排。`dma_rmb()`（`:2538`）在 `memcpy` 影子前也是标准做法。无屏障缺陷。
  - **`airoha_ppe_foe_read_entry_locked` 越界保护**：`:2546-2547` `memset(entry, 0, sizeof(*entry)); memcpy(entry, hwe, PPE_ENTRY_SIZE_SOC(ppe->eth));`（64B 拷贝到 80B 的栈对象并清零余下 16B），最后一槽 `0x7fff` 也不越界。安全。

### 2.2 排查项 2：keepalive 副本丢弃与 RX 描述符环回收 + 调用链 sleep 检查 + 时间戳刷新机制

- **RX 环回收/指针推进：安全，无漏槽、无双重释放、无泄漏。**
  - `airoha_eth.c:2434-2452`：每次循环开头检查 `desc->ctrl & QDMA_DESC_DONE_MASK`（非 DONE 直接 `break`），随后**先**执行 `q->tail = (q->tail + 1) % q->ndesc; q->queued--;`（`:2451-2452`），再对 `e->buf` 调 `dma_sync_single_for_cpu`（`:2462`）和 `napi_build_skb(e->buf - AIROHA_RX_HEADROOM, q->buf_size)`（`:2507`）并 `skb_mark_for_recycle(q->skb)`（`:2514`）。
  - keepalive 丢弃分支（`:2656-2671`）位于 `:2549 if (FIELD_GET(QDMA_DESC_MORE_MASK, desc_ctrl)) continue;` **之后**——只有完整帧的最后一个分片（或非分散帧本身）才走到这里，因此 `q->skb` 已完整组帧（若中途某片遇到 `free_frag` 或 LRO 失败，走 `free_frag` 会 `page_pool_put_full_page` 释放且若 `q->skb` 存在会 `dev_kfree_skb`）。keepalive 分支执行：
    - `dev_kfree_skb(q->skb)`（`page_pool` 回收，`skb_mark_for_recycle` 保证 fragment page 正确归还 page_pool，不发生 DMA 双重释放，因为页面所有权随 skb 转移而非归还描述符）；
    - `q->skb = NULL`（防止下一轮/退出后 `free_frag` 或末尾重复 free）；
    - `done++`（计入 NAPI budget，不会单轮无限吞 keepalive）；
    - `continue` → 继续 `while (done < budget)`；循环结束后统一执行 `airoha_qdma_fill_rx_queue(q)`（`:2737`），该函数按 `q->queued < q->ndesc - 1` 用 `q->head` 推进补充新 page 并写 `RX_RING_CPU_IDX(qid)`（`:2020-2070`）。与函数内其它正常消费分支（如 `:2684-2687` `airoha_whnat_rx` consumed、`:2711-2715` xpon 消费、`:2726-2728` `napi_gro_receive`）**完全一致**（它们也都是 `q->skb = NULL; done++; continue;`）。`q->tail` 在分支前已前进、`q->queued` 已减一，`fill_rx_queue` 会精确补回被消费的槽位数。长时间丢弃数百万 keepalive 副本不会漏 ring 槽或泄漏 DMA buffer。
- **sleep-in-atomic（关 BH 自旋锁内是否睡眠）检查：未发现睡眠函数，全部原子安全。**
  调用树（均在 `airoha_ppe_7523_keepalive_refresh` 的 `spin_lock_bh(&ppe_lock)` 内，NAPI softirq 上下文）：
  - `airoha_ppe_7523_find_bound_flow`（`airoha_ppe.c:3649-3685`）：
    - `airoha_ppe_skb_find_tuple`（`:3096-3130`）→ `airoha_ppe_skb_read_ipv4/ipv6_tuple_at` → `skb_header_pointer`（栈上小缓冲拷贝、无分配不睡眠）+ `airoha_ppe_skb_read_ports` → `skb_header_pointer`（不睡眠）；
    - `airoha_ppe_skb_tuple_is_candidate`（纯位运算）；
    - `airoha_ppe_foe_entry_match_skb_tuple`（`:3478-3504`）→ `airoha_ppe_ipv4_tuple_match`/`ipv6_tuple_match`（纯内存比较）；
    - `airoha_ppe_vlan_match`（`:1466-1560`）：纯以太/路由接口（`!from_xpon` 时 `gem == AIROHA_PPE_RX_GEM_NONE`，若 `!airoha_ppe_vlan_affected(path)` 在 `:1479-1480` 直接 `return !from_xpon` 立即返回 true，根本不触后续 xPON 分支）；keepalive_refresh 传入 `gem = AIROHA_PPE_RX_GEM_NONE` 恒为非 xPON，所以只走 `:1487` 的 `airoha_ppe_vlan_read`（`skb_header_pointer` 栈拷贝不睡眠）与整数比较，**不会走到 `:1518` 的 `spin_lock_bh(&port->xpon_service_lock)`**（且即使走到也只是 spinlock 不睡眠，`airoha_ppe_xpon_logical_pop_match` 只在 `ingress_xpon` 分支且前面 `!from_xpon` 会被 `:1482` 拦截返回 false）。无 `kmalloc(GFP_KERNEL)`、无 mutex、无 `msleep`。
  - `airoha_ppe_foe_commit_entry`（`:2691-2748`）：
    - `airoha_ppe_get_timestamp` → `airoha_fe_get` → `readl`（不睡眠）；
    - `airoha_ppe_foe_encode_entry`（`:231-261`）：`*dst = *entry`（80B struct 拷贝）；7523 `!airoha_is(eth, 7552)` 直接 return（不碰 `an7552_bridge`）；不分配内存；
    - `airoha_ppe_foe_flow_stats_update`（`:2432-2489`）：`ppe_num_stats_entries < 0` 在 `:2442-2444` 立即 return（本构建及 7523 恒 `<0`），连 `npu_stats_clear`/`memset` 都走不到（即便配置打开，`airoha_ppe_foe_flow_stat_entry_reset` 调用的 `npu_stats_clear` 与 `npu_stats_read` 也只走 mailbox/MMIO，在 `airoha_npu.c` 为寄存器写，无睡眠；此处 `npu` 在 7523 为 NULL，走 `dev_dbg` 不睡眠）。
    - `airoha_ppe_foe_commit_sram_entry`（`:2665-2689`）：16×`writel` + `writel` + `read_poll_timeout_atomic(..., 10, 100, false, ...)` → 展开为 `poll_timeout_us_atomic` → `udelay(10)`（`:112`，`udelay` 是纯忙等不睡眠，可在关 BH 原子上下文调用）+ `readl`。**不睡眠。**
  - `dev_dbg`（`:3709`、`:2661`）：`dev_dbg` 底层 `dev_printk` → `vprintk` 在 printk ringbuffer 原子上下文安全（NAPI 中其它分支也调 `dev_dbg`）。
  - 结论：**无 sleep-in-atomic 违规**，开销与锁争用问题已记在 P1-1。
- **keepalive 时间戳刷新真相（回答任务书的疑问）**：
  1. `airoha_ppe_foe_commit_entry` **确实会自动更新 timestamp**：`:2697` `u32 ts = airoha_ppe_get_timestamp(ppe);`（`REG_FE_FOE_TS & GENMASK(14,0)`），`:2708-2710` 先写 `hwe->words[1..15]` 影子并 `wmb()`，然后：
     ```c
     e->ib1 &= ~AIROHA_FOE_IB1_BIND_TIMESTAMP;
     e->ib1 |= FIELD_PREP(AIROHA_FOE_IB1_BIND_TIMESTAMP, ts);
     hwe->ib1 = e->ib1;      /* hwe->words[0] 在 FE 窗口循环 i=0 时才写出 */
     ```
     随后 `commit_sram_entry` 才把含新 `ib1` 的 16 个字写进 staging。所以从**代码逻辑**上讲 timestamp 会被刷新为当前 `FE_FOE_TS`；`hwe->ib1` 先于 `commit_sram_entry` 写影子这一点正确。
  2. **但是线上观测到的 `ib1` 低位 `0x0d8→0x11b` 和 `0x0aa5→0x0aaa→0x0aaf`（5 s +5）并不是（或不主要靠）软件 `keepalive_refresh` 写进去的**，而是 **硬件自己在刷新 BND 条目 timestamp**（`entries`/`raw` 是通过 `0xf1c` cmd=1 从硬件 SRAM 读的实时值，见 `airoha_ppe.c:2509-2522`）。旁证：① 原厂 `PpeKeepAliveHandler`（`0x1c9d0`）与 `PpeRxHandler`（`0x2088c`）均不改 `ib1` 的 timestamp 字段（只在 `getPpeEntryLocal` 读出的 `ib1` 上，由 `setPpeEntry` 原样回写同一个值，`r4` 的字 0 从未写入新 ts）；② `m4_fix_verify.txt` 里 76 s 长流在 1 Hz 时间戳下自然每隔约 1 s 就会 +1（`0x0d8`=216 → `0x11b`=283 差 67 ticks，而 76 s 跨度内多次采样每次差几个 tick 完全符合 1 Hz 时钟自然递增，且 `keepalive_refresh` 每次 commit 也从同一个 `FE_FOE_TS` 寄存器取值，二者数学上无法区分，但 `raw` 间隔 5 s 严格 +5 与 `keepalive_refresh` 每 ~0.3 ms 执行一次（若由软件写，`ib1` 在两次采样间应紧跟最后一次 keepalive 的 ts，而 `raw` 快照每次采样时间间隔不严格 5.000 s 也会显示严格整 5 的步进）——核心结论是：**硬件 BND 条目时间戳本身由硬件维护，软件在每个 keepalive 副本上整槽回写既冗余又高代价（P1-1）**）。
  3. 另注代码注释误导（见 P4-1）：`airoha_eth.c:2337` 和 `airoha_ppe.c:3689-3691` 注释写 *“vendor's PpeKeepAliveHandler refreshes the FoE timestamp first”* —— 经反汇编 `PpeKeepAliveHandler`（`0x1c9d0..0x1cb0c`）核实，该函数**并没有**刷新 FoE timestamp，它只是调用 `FoeToOrgTcpHdr/UdpHdr/IpHdr` 把 keepalive 副本的 L3/L4 头还原成原始头（如把 NAT 后头部改回原始源/目的 tuple，并重算 IP/TCP/UDP checksum）。建议在注释中更正这一事实（`x3_drop_ka=0` 的行为风险见 P4-2）。

（补充验证证据：P1-2 的槽别名双主场景同样用 Python 按代码分支逐步模拟验证通过，脚本 `/tmp/m5audit_r1/kernel/model_verify.py` 第 3 部分，输出显示：流 B 绑到被 A 遗留占用的 `foe_flow[0]` 后，`eA.hash` 与 `eB.hash` 同为 0；随后 A 的 `remove_flow` 向槽 0 提交 INVALID 后 `slot 0 = {st: INVALID, key: keyA}`，**B 的硬件条目被直接抹掉**；或 A 的 `keepalive_refresh` 提交后因 `eA->data.ib1` 被 `flow_entry_update` 覆盖成了 UNBIND state，导致槽 0 被写成 **`{st: UNBIND, key: keyA}`，B 和 A 都失效**。）

### 2.3 排查项 3 补充（已在 P2-3 详述计数本身；此处汇总对 nf flowtable 的真实影响链）

- `packets/bytes=0` **不会**直接刷新或破坏 `last_used`（计数读取恒为 0，`f->stats.pkts`/`bytes` 恒增量 0）。
- `last_used` 完全取决于 `airoha_ppe_flow_offload_stats()` 非 v1 分支的 `f->stats.lastused = jiffies - idle * HZ`（`airoha_ppe.c:4528-4529`）：
  - 时间基准 `FE_FOE_TS` 是 **1 Hz（秒）** 计数器（实测 `ib1` 每 5 s +5），所以 `idle` 的单位是秒，`idle * HZ` 换算成 jiffies 在量纲上是对的（不是 1 ms / 10 ms tick 失配）；
  - **但是**上面已查实的两个状态分支会写坏 `f->stats.lastused`：
    - **未绑定（`e->hash == 0xffff`）的 pending 流**：`ts=0` → `idle ≈ uptime`，在 uptime ≥ 300 s 后 `jiffies - idle*HZ` 32 位下溢为巨大正数 → `nf_flow_table_offload` 的 `flow->timeout` 被写成 `2^32 - 27000` 附近的值，按 32 位 `(s32)` 计算 `nf_flow_timeout_delta` 为负 → **GC 立即过期，且 `flow_offload_work_del` 会同时删掉 ORIGINAL 和 REPLY 两个方向的硬件规则**（`P1-3`）。这会让“某一方向未真正绑到硬件”的路由 NAT/flowtable 流周期性被连坐拆掉（例如双方向中只有下行绑定成功、上行规则一直 `pending` 时，每约 3 s 触发一次 stats 查询 → 整个 flow 被 DEL 销毁 → 下一波流量再重建，表现为路由卸载周期性抖动/闪断）；
    - **硬件老化为 `UNBIND` 但 `e->hash` 未清**的流：用 8 位 `UNBIND_TIMESTAMP` mod 256 s 计算 `idle` → `idle` 可随回卷变回小值使 `lastused` 反复变新，导致 conntrack/flowtable 超时被人为延长（`P2-2`）；
    - 即便硬件/正常规则各方向都绑好了，`state==BIND` 时 `ib1` timestamp 来自硬件 1 Hz 刷新，此时 `idle` 在 0..60 s 内正常，`lastused` 与 `jiffies` 同量级（当 `ts >= 300 s` 或最后一次刷新发生在 boot 5 分钟之后）能正确保持 flowtable 续期。问题集中在上述未绑定/异常状态分支，必须修 `P1-3` 和 `P2-2`。

---

### 2.4 排查项 4：`pending_flows` 链表与 `hlist` 遍历安全

**结论：所有遍历 `pending_flows` 的循环都不会在循环体内无效化当前迭代器 `e`/`n`（已逐处核对）。但在 7523 上仍因 `foe_flow` / `e->hash` 状态机不一致引发槽别名问题（P1-2 已详述，非 `_safe` 迭代器越界型问题）。**

逐处清单（`airoha_ppe.c` 中全部 `pending_flows` 出现位置）：
- `:3517`（`airoha_ppe_find_pending_flow_by_skb`）：`hlist_for_each_entry(e, &ppe->pending_flows, list)` 非 `_safe`，但循环体内只做比较、匹配即 `return e`，**不删除/移动任何节点**。调用方 `airoha_ppe_foe_insert_entry`（`:3751`）拿到返回的 `e` 后再调 `airoha_ppe_7523_foe_bind`（`:3764`），此时已不在任何 `pending_flows` 迭代器作用域内；`foe_bind` 内的 `hlist_del_init(&e->list); hlist_add_head(..., &ppe->foe_flow[pick])`（`:3638-3639`）不会踩坏任何迭代器。**安全。**
- `:3891`：只在 `airoha_ppe_foe_flow_commit_entry` 里 `hlist_add_head` 新建节点（在 `flow_offload_mutex` 和 `ppe_lock` 下），非遍历。
- `:3982`：仅在 `airoha_is(ppe->eth, 7552)` 分支内（`:3972`）`hlist_add_head`，且不在遍历 `pending_flows` 的循环里；**7523 永远不会走这里**（这正是 7523 老化/槽丢失后 `flow_entry_update` 不会把 `e` 重新挂回 `pending_flows` 的原因，见 P1-2）。
- `:4433`：v1 专属 `hlist_add_head(..., &ppe->v1.l2_flows : &ppe->pending_flows)`，非遍历。
- `:5039, :5115, :6195, :6277, :6327, :6682`：全部遍历成员 `v1_list`（`flow->v1_list`），且只在 `ppe_version & AIROHA_FOE_V1` 代码路径中（`:5039` 在注册于 `if (v1)` 的 notifier 内，`:5115` V1 whnat，`:6195` V1 查找，`:6277` `hlist_for_each_entry` 非 `_safe` 但循环内只调 V1 `remove_flow` 删 `e->list`（不是 `v1_list`）随后在 `:6282` `hlist_move_list` 一次性迁移 `pending_flows`，`:6327` 用 `_safe` 且显式 `hlist_del_init(&flow->v1_list)` 后移到 `free_list`）。**V1 迭代器本身安全，且与 7523 无关。**
- `:6724`（`airoha_ppe_xpon_vlan_update`）：在 `rhashtable_walk_next`（`:6700`）遍历 `eth->flow_table` 的循环里，对 L4 流执行 `airoha_ppe_foe_remove_flow`（内部 `hlist_del_init(&e->list)` 从 `pending_flows` 或 `foe_flow` 摘下）后 `hlist_add_head(&flow->list, &ppe->pending_flows)`（`:6724`）或 `foe_flow[hash]`（`:6726`）。它遍历的是 rhashtable（`eth->flow_table`）而不是 `pending_flows`/`foe_flow` 链表，被摘/加的是 `e->list`（hlist）节点，不改动 `e->node`（rhashtable 节点），因此不影响 rhashtable 遍历器；同时 `xpon_vlan_update` 持有 `flow_offload_mutex`（`:6670 lockdep_assert_held`），与 `replace`/`destroy` 互斥。**安全**（注：循环里 `:6718` 的 `remove_flow` 在 7523 上若遇 `e->hash` 指向其他流槽位也会清错槽，属于 P1-2 范畴）。

---

### 2.5 排查项 5：`airoha_ppe_7523_foe_bind` 细节核查（哈希键偏移、fold、槽选择与 `e->hash`）

1. **`kw` 来源与多播判断偏移 —— 完全正确，给出精确 struct offset 证明：**
   - `struct airoha_foe_entry`（`airoha_eth.h:715-730`）：`ib1` 在字节偏移 `0x00`（`words[0]`），内层 union（`ipv4`/`ipv6`/`d`）从字节偏移 `0x04` 开始。故 `memcpy(kw, &e->data.words[1], ...)`（`:3567`）拷贝的就是 `ipv4.orig_tuple` 或 `ipv6.src_ip` 起的数据。
   - **IPv4 HNAPT（`num_key = 3`）**：`struct airoha_foe_ipv4` 首个成员 `orig_tuple`（`struct airoha_foe_ipv4_tuple { u32 src_ip; u32 dest_ip; union { ... u32 ports; }; }`，`airoha_eth.h:634-655`）：
     - `kw[0]` = `words[1]` = 字节 `0x04` = `orig_tuple.src_ip`；
     - `kw[1]` = `words[2]` = 字节 `0x08` = `orig_tuple.dest_ip`（**目的 IP**）；
     - `kw[2]` = `words[3]` = 字节 `0x0c` = `orig_tuple.ports`（`AIROHA_FOE_PORTS_SPORT` = `GENMASK(31,16)`，`DPORT` = `GENMASK(15,0)`，`airoha_eth.h:490-491`）。
     - 多播判断 `else if ((kw[1] & 0xf0000000u) == 0xe0000000u) v ^= 0xc0u;`（`:3584`）检查的是 `kw[1]`（**`dest_ip`**）的高 4 位为 `1110`（224.0.0.0/4 组播段）——正确！`orig_tuple.src_ip`/`dest_ip` 由 `airoha_ppe_foe_entry_set_ipv4_tuple`（`:2244-2245`）以 `be32_to_cpu()` 转为 CPU 主机序存储，故低地址字 MSB 在 bit31，位掩码 `0xf0000000` 判断正确。
   - **IPv6_5T（`num_key = 9`）**：`struct airoha_foe_ipv6` 字段 `src_ip[4]` 在字节 `0x04`..`0x13`，`dest_ip[4]` 在字节 `0x14`..`0x23`，`ports` 在字节 `0x24`（`airoha_eth.h:680-693` 与 `static_assert` `:748-750` 逐字节证实 `src_ip == 0x04, dest_ip == 0x14, ports == 0x24`）。因此从 `words[1]`（字节 `0x04`）起的 9 个字依次是：
     - `kw[0..3]` = `src_ip[0..3]`（字节 `0x04,0x08,0x0c,0x10`）；
     - **`kw[4]` = `words[5]` = 字节 `0x14` = `dest_ip[0]`（目的 IPv6 地址的第一个 32 位字！）**；
     - `kw[5..7]` = `dest_ip[1..3]`；`kw[8]` = `ports`（`words[9]`，字节 `0x24`）。
     - `ipv6_addr_be32_to_cpu`（`:2279-2280`）将每个 `u32` 转为 CPU 主机序（例如 `ff02::` 得到 `kw[4] = 0xff020000`），故 `(kw[4] & 0xff000000u) == 0xff000000u`（`:3582`）等价于 `(kw[4] >> 24) == 0xff` 检查**目的 IPv6 地址是否 `ff00::/8` 多播**——**完全正确**！对 stock CSV 实际多播条目复算验证：`slot 380` 的 `kw[4] = 0xff020000` 触发 `v ^= 0xc0` 后计算 `V = 380`，与 `slot & ~3 = 380` 精确吻合。
2. **`hash` fold 与 `V = (f << 2) & 0x1ff` 与 stock `FoeHashFun` 一致：**
   - `TB_CFG` 被写为 `0xef403fb4`（`airoha_ppe.c:589`），解析：`bits[26:24] = 7`（SRAM 条目数编码 7 → 512 项，fold7）、`bits[13:12] = 3`（KEEPALIVE=3）、`bits[21:20] = 0`（hash mode = 0 → seed 旋转 `HASH_SEED=0x12345678` `ror 24` = `0x34567812`）。`:697` `REG_PPE_HASH_SEED` 写 `PPE_HASH_SEED = 0x12345678`（`airoha_regs.h:439`）。
   - 代码 `r8 = 0x34567812 ^ XOR(kw[0..num_key-1])`（`:3566-3568`）后做 7 bit 分段折叠（`r8` 的 bits 0-6, 7-13, 14-20, 21-27, 28-31 五段异或，覆盖全部 32 位无遗漏），`v = (f << 2) & 0x1ff`（`f` ≤ 127，`f<<2` 本身 ≤ 508 不越 0x1ff，`& 0x1ff` 恒等）→ `V ∈ [0, 0x1fc]` 且 4 对齐，探测 `V..V+3`（`& 0x1ff` 不会跨界，因为 V 最大 0x1fc，+3 = 0x1ff）。
   - 用 `stock_foe_entries.csv` 复算（脚本验证输出）：**IPv4 BIND/FIN 23/23** 的 `V(orig words[1..3])` 桶基址与实测槽 `slot & ~3` 一致（全表 186 条 IPv4_HNAPT 含历史 UNBIND/INVALID 也有 180/186 落在该桶，余 6 条是被后续硬件/其它哈希碰撞写入的正常现象）；IPv6 stock BND 条目也精确吻合（`slot 380 == V=380`）。XOR 满足交换律，`kw` 顺序为 `src,dst,ports` 与 vendor key 缓冲 `ports,dst,src` 的顺序不同不影响 XOR 结果；`v` 多播偏移在 XOR 后 `^= 0xc0`（组播桶在 512 空间内 `v` 为 `0xc0` 的倍数，`0xc0` 是 4 的倍数，`^` 不破坏 4 对齐，`v^0xc0 ∈ [0,0x1fc]` 仍 4 对齐且 `<0x200`）。**哈希实现正确。**
3. **`foe_bind` 槽选择顺序与 `e->hash` 更新：**
   - 选择顺序：同键（同 `ptype` bits27:25、`UDP`、`PPPoE`、`VPM`、`VLAN_LAYER` 位 + 3/9 字 tuple）→ `st2==0`（INVALID 空闲）→ `st2==1`（UNBIND）→ 4 槽全 BIND 则 `-ENOSPC` 不覆盖（`:3588-3620`），与原厂 vendor 语义一致；同键比较还检查了 `ptype`（`AIROHA_FOE_IB1_BIND_PACKET_TYPE` 掩码已包含 27:25 位，另外单独写 `(hw2[0] >> 25) & 7u == ptype` 属冗余但无害；注意 `AIROHA_FOE_IB1_BIND_PACKET_TYPE` 是 `GENMASK(27,25)`，两者等价，没有少比 type 位）。
   - `e->hash != pick` 时才 `hlist_del_init` + `hlist_add_head` 移动链表（`:3637-3641`）：对从 `pending_flows` 新找到的旧 `e`（其 `e->hash` 恒为 `0xffff`）`0xffff != pick` 恒成立，因此一定会从 `pending_flows` 摘链并挂入 `foe_flow[pick]`，`pick == e->hash` 分支只发生在 `e` 已经在 `foe_flow[pick]` 中（或 `e->hash` 与所在桶一致的 `find_bound_flow` 场景），此时不移动链表是正确的。**风险点不在 `e->hash != pick` 的移动代码本身，而在于**：(a) `hw2`/`st2` 读的是 `ppe->foe` 未读回硬件的滞后影子（`foe_get_entry_locked` 才是读硬件入口，这里没调它），(b) 覆盖 `unbind_slot` 或 `free_slot` 时不同步清理 `foe_flow[pick]` 里仍指向该槽的旧属主节点（已合并进 `P1-2` 根因与修复建议）。
   - `find_bound_flow` 只扫 `0..0x1ff`（512 个桶）而 `foe_bind` 只在 `<0x200` 选槽，`keepalive_refresh` 再查 `e->hash < 0x200`（`:3706`）——索引范围自洽，不会越界访问 `foe_flow`（`foe_flow` 实际分配了 `0x8000` 个头节点，`devm_kcalloc` `:6766`，远超 512）。


---

### 2.6 排查项 6：`flow_offload_replace` 非 v1 分支深度分析（tuple 方向、`new_tuple`/`orig_tuple`、双向转发与硬件匹配方向）

1. **`set_ipv4_tuple` 写的是 `new_tuple` 还是 `orig_tuple` —— 完全正确，不会覆盖 `orig_tuple`：**
   - `airoha_ppe_foe_entry_set_ipv4_tuple`（`airoha_ppe.c:2221-2254`）：
     ```c
     case PPE_PKT_TYPE_IPV4_HNAPT:
         if (egress) { t = &hwe->ipv4.new_tuple; break; }
         fallthrough;
     ...
         t = &hwe->ipv4.orig_tuple;
     ```
   - 调用顺序：先在 `:4310` 以 `egress=false` 用 `addrs.key`（match 5T，`data.v4` 填自 `addrs.key->src/dst`、`data.src_port/dst_port` 填自 `ports.key`）写入 **`orig_tuple`**；随后 `:4331-4365` 应用所有 `FLOW_ACTION_MANGLE`（`IP4` mangle 改写 `data.v4.src_addr/dst_addr`，`TCP/UDP` mangle 改写 `data.src_port/dst_port`）；最后 `:4368` 以 `egress=true` 调用写入 **`new_tuple`**，**完全不触碰 `orig_tuple`**（`orig_tuple` 位于 `hwe` 偏移 4..15，`new_tuple` 位于偏移 20..31，中间隔着 `ib2`@16）。
   - 这正是实测路由 NAT 条目 `orig=192.168.1.15:5201->192.168.1.13:44830`、`new=192.168.1.15:5201->192.168.2.199:44830` 或 `orig=202.120.58.157:443->192.168.1.13:39984`、`new=202.120.58.157:443->192.168.2.199:39984`（`m5_route_mode_evidence.txt`）正确的原因：nft flowtable 对 `FLOW_OFFLOAD_DIR_REPLY` 生成的 match key 是 `tuplehash[REPLY].tuple`（线上 WAN 口入向未做 DNAT 前帧的 5T：`server -> WAN_IP:port`），`flow_offload_ipv4_snat`（`:368-370`）把 `REPLY` 的 mangle 写成 `offset = daddr, addr = tuplehash[ORIGINAL].tuple.src_v4`（`LAN_IP`），所以 `orig` 为 WAN 入向帧匹配键（pre-DNAT），`new` 为 DNAT 后的目的 LAN 地址（post-DNAT）。驱动字段映射与硬件设计严丝合缝。
2. **硬件条目匹配的是帧的哪个方向 5T、双向转发哪个方向走硬件 / CPU？**
   - **单条 5T 条目只匹配一个方向**：硬件 5T 查表的键字段是 `orig_tuple`（`w1..w3`，即 `src_ip/dst_ip/ports`），哈希 `FoeHashFun` ht0 也是对这 3 个键字 XOR 后 fold7（不是同时匹配 `new_tuple`——`new_tuple` 是**动作重写区**；仓库 `hit_condition_re.md:13,141` 以及我们对 stock CSV 23/23 槽位的复算均证明桶哈希和键在 `orig_tuple` 上；正向 A→B 和反向 B→A 的 `ports` 字高低半字互换，XOR 值不同 → `V` 不同，例如 stock CSV 里同一条流的两个方向分别落在桶基址 `28` 和 `248`）。
   - **nft flowtable 双向规则来源**：`nft_flow_offload.c:163` 对每个流显式置 `NF_FLOW_HW_BIDIRECTIONAL`，`nf_flow_table_offload.c:976-987` 的 `flow_offload_rule_add` 会分别对 `FLOW_OFFLOAD_DIR_ORIGINAL` 和 `FLOW_OFFLOAD_DIR_REPLY` 调 `flow_offload_tuple_add`（两个不同 cookie，`nf_flow_table_offload.c:917 cookie = (unsigned long)&flow->tuplehash[dir].tuple`）。驱动 `flow_offload_replace` 对这两个方向**都会各建一个独立的 `struct airoha_flow_table_entry` 插入 `pending_flows`**，每个 `e` 的 `orig_tuple` 就是对应方向在 PPE 入向看到的线端 5T：
     - ORIGINAL 规则（LAN 发起）：`orig` = `LAN_IP:port -> SRV_IP:port`（LAN 入向帧 5T），`new` = SNAT 后 `WAN_IP:natport -> SRV_IP:port`；
     - REPLY 规则（回程）：`orig` = `SRV_IP:port -> WAN_IP:natport`（WAN 入向帧 5T），`new` = DNAT 后 `SRV_IP:port -> LAN_IP:port`。
   - **两条规则各自在 RX 触发的绑定与命中路径**：
     - 当某方向帧在 PPE 未命中（`reason` 为 `FOE_UNHIT (0x0d)`、`HIT_UNBIND (0x0e)` 或 `HIT_UNBIND_RATE_REACHED (0x0f)` 且 `hash != 0x7fff`）被送 CPU 时，`airoha_eth.c:2692-2702` 调 `airoha_ppe_check_xpon_skb` → `airoha_ppe_foe_insert_entry` → `airoha_ppe_find_pending_flow_by_skb`（按 tuple 匹配 `orig` 或 `new`）→ `airoha_ppe_7523_foe_bind` 按该 `e` 的 `orig_tuple` 计算 `V` 并提交到 SRAM 桶槽。此后**该方向**的帧从 PPE 入口进入时按硬件自身 5T 哈希查找 `V` 命中这条 BND 条目，执行 `new_tuple` IP/端口重写 + `l2` MAC/VLAN/端口出口转发，**不再经过 CPU**。
     - 因此正常情况下**上下行两个方向都有各自的硬件 BND 条目、各自在自己的入向端口命中**（双向下行/上行均可 HW，只需对应方向首包触发过一次绑定）。
     - **什么时候另一方向走 CPU？**
       - 若某方向一直没有触发上述 3 种 CPU reason 的包（例如该方向流量全被硬件其它既有表项处理、或者该方向根本没有包——比如单向 UDP 流），该方向的 `e` 就留在 `pending_flows`（`e->hash == 0xffff`）未绑，而该方向所有包继续走软件协议栈。即便另一条已卸载方向跑到 930 Mbps（如下行 WAN→LAN 全走 PPE），另一方向（如 TCP ACK 回包）若走 CPU 也能撑起千兆下行（因为 ACK 只占 ~1–2% 带宽、每秒几千个小包，双核 A53 轻松承担）——这解释了“下行走 HW 拿 930、上行走 CPU 也能 930”的可能性；而 `m5_route_mode_evidence.txt` 中 `flow_offloading_hw=0`（纯软件 flowtable）只有 358 Mbps 是因为连下行的大包也全部经软件 bridge/routing + GRO/转发堆栈处理。
     - **隐患**：本报告 P1-3 指出的正是“一条已卸载、另一条方向 `pending` 未绑”的情况——只要 `pending` 持续超过 offload_timeout 的 10%（默认约 3 s），`FLOW_CLS_STATS` 查询到 `pending` 方向就会因 32 位 `jiffies - idle*HZ` 下溢导致整个 flowtable 流（两个方向）被 GC 立即 DEL 销毁，随后重建、再查、再删，形成**周期性规则拆建与卸载闪断**（且方向总是切回软件栈重走一遍首包学习）。修复 P1-3 后此隐患消除，未绑方向也可继续安静留在 `pending_flows` 或正常超时重试，不会连坐拆掉已卸载方向。
   - **软件 tuple 匹配的一个附带风险（P3-5，低概率）**：`airoha_ppe_foe_entry_match_skb_tuple`（`:3492-3496`）对 `PPE_PKT_TYPE_IPV4_HNAPT` 同时匹配 `orig_tuple` **或 `new_tuple`**。正常非对称 NAT 下同一流的 `orig` 与 `new` 源/目互换时不重叠，不会误中反向包；但** Hairpin/内网 NAT 回流（loopback NAT）或 NAT 端口池与真实内网 IP:端口重合时**（例如内网访问公网映射端口 `WAN_IP:8080` 被 conntrack SNAT 成源 `LAN_GW_IP:xxxx` 指向 `LAN_SRV:80`，其 `new_tuple` 恰好等于内网另一条真实连接的 `orig_tuple`），`find_bound_flow` 会把该包匹配到另一条流的 `e` 并用 **`e` 的 `orig_tuple` 去算槽哈希**，把与当前包 tuple 不同的键装进桶里（`foe_bind` 用 `kw = e->data.words[1]` 算哈希，不检查传入 `skb` 的 tuple 是否等于 `kw`！）。后果只是槽里多装一条别的流键或错刷别的流，硬件不会把当前流的帧转错（因为条目键不是当前包 5T，当前包不会命中该条目），只会导致重复重绑与 CPU 资源浪费。**建议在 `airoha_ppe_7523_foe_bind` 中确认 `skb` 解析出的 tuple 与 `kw` 对应的原 tuple 一致（仅在 `e` 由 `orig_tuple` 匹配到时绑定），或 `find_bound_flow` 对 7523 只匹配 `orig_tuple`（与硬件匹配键严格一致）**，可彻底消除此类不一致。记为 **P3-5**（已单列于 §1 问题清单，完整修复建议见 P3-5 条目）。
3. **`smac_id` 与 MAC 重写在 7523 IPv4 与 IPv6 上的来源正确性：**
   - 7523 IPv4 HNAPT（`type=0 <= PPE_PKT_TYPE_IPV4_DSLITE`）走 `airoha_ppe.c:2177-2185` 分支：`l2->src_mac_hi = get_unaligned_be32(data->eth.h_source); hwe->ipv4.l2.src_mac_lo = get_unaligned_be16(data->eth.h_source + 4);` —— **写入的是完整的 6 字节源 MAC（`data.eth.h_source`）而不是 `SMAC_ID` 索引**；`smac_id` 局部变量（`:2138 smac_id = port->id`）只在 `else` 分支（IPv6 等 `type >= IPV6_ROUTE_3T`）使用，对 IPv4 是死值（无害）。`l2->dest_mac_hi/lo` 来自 `data.eth.h_dest`（`:2175-2176`）。`data.eth` 由新加的 `FLOW_DISSECTOR_KEY_ETH_ADDRS` 拷贝（`:4094-4100`）或 `FLOW_ACTION_MANGLE_HDR_TYPE_ETH`（`:4168-4169` 调 `airoha_ppe_flow_mangle_eth`）填充——对 x3-offloadd 的 `src_mac/dst_mac` match + `mirred redirect` 规则和 nft flowtable 的 ETH mangle 都正确填充（实测 `w14/w15` SMAC=`02:11:22:33:44:55` 主机 MAC、`w12/w13` DMAC=`02:aa:bb:cc:dd:ee` 平板 MAC 与流量方向一致）。
   - 非 WiFi 非 DSA 出口 `l2->etype` 在 `:2172` 设为 `ETH_P_IP`（`0x0800`）且 `:2206-2216` 不覆盖（`wlan_etype < 0`、`dsa_port < 0`、`!xpon_flow`、`!pppoe`）：硬件查表不拿 `etype` 做键（stock `0x0101`/`0x8410` 非 `0x0800` 仍命中且 stock `orig==new` 正常转发证实），stock 在该字段存的是出口 tag/端口选择码（如 `0x0101` 用于 LAN GDM 出口），若未来有线 LAN→WAN 纯 GDM 出口（不经 WED/DSA）出现 BND 但帧发错口，可 A/B 对照 stock 的 `0x0101/0x8410` 出口码检查；当前实测下行经 WED（`etype` 被 `:2207` 写成 `wlan_etype`）工作正常，故记为 **P4-6** 观察项（不影响已验证链路）。
   - 7523 IPv6 `smac_id` 默认 `0x10`（`airoha_ppe_7523_smac_id()` 钳位非 `0..0x10` 的值到 `0x10`，`:162-167`；`l2->src_mac_hi` 由 `SMAC_ID|PPPOE_ID` 组成，`:2192`）：这是 64B 格式无全 SMAC 的固有限制，`data.eth.h_source` 对 IPv6 被忽略（P3 级文档限制，现已在参数说明和 debugfs 中体现，不再重复报已修点）。
   - `PPE_PKT_TYPE_IPV4_ROUTE`（3T）不会产生于 `flow_offload_replace` 非 v1（`addr_type == FLOW_DISSECTOR_KEY_IPV4_ADDRS` 恒映射到 `PPE_PKT_TYPE_IPV4_HNAPT`，`:4132-4134`），所以不会生成缺 `new_tuple` 的 3T 项去 NAT（纯路由无 NAT 的 IPv4 flowtable 也以 HNAPT type 0 提交，`orig` 与 `new` IP/ports 相同、仅 MAC/TTL 重写，硬件可正常转发）。

---

### 2.7 排查项 7：`check_lro`、`flow_offload_destroy`/`stats` 释放正确性、`remove_flow` 误删同槽流与 debugfs 安全性

1. **`check_lro` 与 IPv6 `!x3_ipv6_offload` 跳过逻辑：**
   - `x3_ipv6_offload=0` 的跳过逻辑（`airoha_ppe.c:3384-3386`）在 `check_lro` 中已正确存在（不会为 IPv6 建 LRO 条目）；对 IPv4 的 `check_lro` 在默认关闭 `NETIF_F_GRO_HW` 时不运行，一旦开启会因用 RX `hash` 作槽号污染槽位（已在 **P2-4** 详述）。
2. **`flow_offload_destroy` / `flow_offload_stats` 对 7523 的释放（正常 DESTROY 路径无 rhashtable/内存泄漏）：**
   - `airoha_ppe_flow_offload_destroy`（`airoha_ppe.c:4461-4482`）：按 `f->cookie` 在 `eth->flow_table` 查 `e` → 调 `airoha_ppe_foe_flow_remove_entry`（`:2843-2859`，持 `spin_lock_bh(&ppe_lock)`）→ 非 L2 调 `airoha_ppe_foe_remove_flow`（`:2796` 先 `hlist_del_init(&e->list)` 从 `pending_flows` 或 `foe_flow[...]` 摘除）→ 回到 `destroy` 再 `rhashtable_remove_fast(&eth->flow_table, &e->node, ...)` 并 `airoha_ppe_free_flow(e)`（`kfree`；7523 下 `flow->v1_xpon_dev` 为 NULL 不会误 `dev_put`）。
   - 锁与生命周期：`flow_offload_mutex` 在所有 `FLOW_CLS_*` 入口均持有（`airoha_ppe_setup_tc_block_cb` `:4755` 以及 v1 分支 `:6564`；非 v1 走 `setup_tc_block_cb` 也持 `:4755` 的锁），而 RX/`insert_entry`/`keepalive_refresh`/`remove_flow` 访问链表均持 `ppe_lock`。`remove_flow` 在释放 `ppe_lock` 前已完成 `hlist_del_init` 将 `e` 从 `foe_flow`/`pending_flows` 摘链，后续 RX 的 `find_bound_flow`/`find_pending_flow_by_skb` 不会再在链表上看到 `e`，因此 `kfree(e)` **不存在 UAF/双重释放**。`e->node`（rhashtable）与 `e->list`（hlist）是不同字段，`hlist_del_init` 与 `rhashtable_remove_fast` 互不冲突。正常 `FLOW_CLS_DESTROY` **无泄漏**。
   - `flow_offload_stats` 不分配不释放内存（`stats` 结构栈上清零），`rhashtable_lookup` 在 `flow_offload_mutex` 保护下安全；`f->stats.pkts/bytes` 增量为 0 无下溢。
   - 例外泄漏场景已单列：**flowtable 被 UNBIND 替换而 DESTROY 未送达驱动时**（P3-3），非 V1 不清理该 block 的流，造成 `e` 永久留在 rhashtable 与链表中（内存泄漏 + cookie 重用 `-EEXIST`）；另外 `airoha_ppe_deinit`（`:6876-6924`）直接 `rhashtable_destroy(&eth->flow_table)` 而不逐个 `kfree` 剩余 `flow`（基线已有行为，驱动为内置 `=y` 正常不卸载，记为 **P4-7**）。
   - `remove_flow` 内部若 `e->hash` 因槽别名指向了已被其它流占用的槽，会把那一条无辜流的硬件槽清成 INVALID（**这是“误删同槽其他流”的真实触发点**，但根因是槽别名/`e->hash` 未核对归属而非链表节点删除——正常无别名时 `remove_flow` 只写 `e` 自己的槽，不会误删同桶其它槽；已合并进 **P1-2** 根因与修复建议：提交 INVALID 前先用 `airoha_ppe_foe_get_entry_locked` 读回槽内容核对 tuple/归属）。
3. **debugfs `entries` / `bind` / `raw` 在槽被硬件/CPU 并发改写时的安全性：**
   - **读源**：对 `i < 512`（SRAM 槽）通过 `airoha_ppe_debugfs_read_entry`（`airoha_ppe.c:2553-2577`）在 **`spin_lock_bh(&ppe_lock)` 保护下**走 `airoha_ppe_foe_get_entry_locked` 的 FE `0xf1c` 读窗口（`REQ` + 轮询 `ACK` + 读 16 个 `0xf20..` 寄存器到栈/影子），**不会与 CPU 自身的窗口写竞争 staging 区**（所有 `commit_sram_entry` 也在同一 `ppe_lock` 下）。PPE 硬件自动学习/老化引擎本身并发改 SRAM 是硬件原子槽写，读到的是同一时刻的 64B 快照（硬件 SRAM 端口仲裁保证字一致性或 32 位粒度一致性；CPU `memcpy` 64B 读回的 `hwe` 最多是新旧交替的合法位模式，不会越界）。
   - **长度与越界**：`:2546-2547` 先 `memset(entry, 0, sizeof(*entry))`（80B 栈对象全清零）再 `memcpy(entry, hwe, 64)`——任何未使用的尾部字段都是 0，且对 `i >= 512` 的 DDR 槽 `sw_idx < 0x8000` 也始终在 2 MB `ppe->foe` 分配范围内（`get_entry_locked` 在 `:2498` 检查 `sw_idx >= airoha_ppe_get_total_num_entries(ppe)` 即返回 `NULL`）。没有跨槽 80B 步长读越界。
   - **打印边界**：`type` 经 `airoha_ppe_debugfs_type_name`（`airoha_ppe_debugfs.c:29-36`）有 `type < ARRAY_SIZE` 与指针非空检查，未知 type 返回 `"UNKNOWN"`，不会因并发写脏数据数组越界；`state` 经 `airoha_ppe_debugfs_state_name`（`:38-45`）同样范围检查；`airoha_debugfs_ppe_print_tuples` 只按 `type` 分支打印固定长度字段（IPv6 固定 16B、IPv4 固定 4B，`%pI4h`/`%pI6` 固定长度），无变长字符串拷贝；`etype`、`data`、`ib1`、`ib2` 都是 `u32` 数值格式化。无缓冲区溢出、无死循环（外层 `for (i = 0; i < ppe_num_entries; i++)` 有界递增，`i` 为 `u32` 且 `ppe_num_entries = 0x8000` 固定，不受并发改写影响）。若 seq buffer 满，`seq_printf` 返回 `-ENOSPC` 由 seq_file 层自动扩容重跑本次 `show`（循环有界必然收敛）。
   - 性能小备注（P4）：每次 `cat entries` 对 512 个 SRAM 槽各拿一次全局 `ppe_lock` 并做最长 100 µs `udelay` 轮询（正常几十 µs 内 ACK，512 次合计约数毫秒到 ~30 ms 软中断推迟），仅人工 debugfs 读取触发、频率极低，不影响数据面运行。`i` 跳过 `0x200..0x3fff` 与 `0x7fff` 后总迭代 16,896 项（512 SRAM + 16,384 DDR），对 2 MB 影子逐项 `memset` 80B + `memcpy` 64B 即使全零（非零检测在外层 `state` 判断之前）也只是毫秒级用户态触发开销，安全。
   - 另外 `raw`（`airoha_ppe_debugfs.c:306-346`）对 `i` 同样跳过未用区间、`nwords = PPE_ENTRY_SIZE_SOC(ppe->eth)/4 = 16`，只遍历 `words[0..15]`（64B 内），不访问 80B `raw` 结构未填充的尾部，**安全**。
   - `entries` IPv6 的 `smac_id`/`pppoe` 显示与 `h_source[4]` 清零（`airoha_ppe_debugfs.c:251-263`）：`l2->src_mac_hi` 高 16 位写入 `h_source`（`:275`）只在 `!v6_smac_id` 分支（`v6_smac_id == true` 时不打印 `h_source`）用于 `eth=%pM`，所以 IPv6 `smac_id` 打印格式 `" eth=smac_id=%u/pppoe=%u->%pM"` 干净准确，不泄漏假 MAC。`static_assert`（`airoha_eth.h:748-761`）全部锁定 IPv6 64B 布局偏移（0x04/0x14/0x24/0x28/0x2c/0x30..0x40）——经核对全部偏移断言数值正确且会在编译期通过。

---

## 3. 已确认安全 / 正确的实现（逐项核对通过清单）
> 不含任务书点名“已通过、不重复报”的条目本身，重点列出本轮独立复核并给出证据的正确实现与新核查的安全点。

1. **补丁范围与配置隔离**：
   - 实际生效 diff（`git diff` 与 `m5-kernel.patch`）逐字节一致（45,826 B，sha256 `dcec428b…`），仅修改 4 个目标文件（`airoha_eth.c`、`airoha_eth.h`、`airoha_ppe.c`、`airoha_ppe_debugfs.c`），无暗改其它驱动文件。
2. **FE 窗口 SRAM 提交机制非半写、与原厂逐字节对齐**：
   - 写 `0xf20..0xf5c` 的 16 个字只是写 FE staging 寄存器，实际硬件 SRAM 更新由随后写 `REG_PPE_RAM_CTRL`（FE `0xf1c`）`ENTRY_MASK | WR | REQ`（即 `(idx<<8)|3`）原子触发，并轮询 `ACK`（`BIT(31)`）完成。
   - 与原厂 `hw_nat.ko` 完全对齐：`sramSetOneEntry`（`0xc988`）同样按 `0..15` 字正序写 `0xf20..`（第 0 字 `ib1` 也是先写 staging），`sramSetEntryValue`（`0xc898`）同样写 `(idx<<8)|3` 并轮询 `0xf1c` bit31（原厂判 `<0` 即 bit31 为 1）。
   - 所有运行时 `commit_sram_entry` 调用点（`commit_entry` → `foe_bind`/`insert_entry`/`remove_flow`/`lro_flush`/`keepalive_refresh`）均持有 `spin_lock_bh(&ppe_lock)`，CPU 多核不会交叉污染 FE staging 窗口；`airoha_ppe_debugfs` 读 SRAM 也持同一把 `ppe_lock` 走 `0xf1c` 读命令，不会与 CPU 写 staging 串扰。
   - `ppe2`（PPE2 窗口选择）在 7523 恒为 `false`（`num_ppe=1`，只在 `sw_idx < 512` 调 SRAM 窗口写）。`flush_sram_entries` 对 7523 循环 `sram_num_entries = soc->ppe_sram_entries * num_ppe = 512` 次（`:117-122, 4603`），不会把 2 MiB 影子全表刷 32,768 次，也不会扫到 `0x200` 以外的槽，步长按 `PPE_ENTRY_SIZE_SOC`（64B）清零不会重叠。
3. **内存屏障与 DMA coherent 影子访问安全**：
   - `airoha_fe_wr`/`airoha_fe_rr` 为 `writel`/`readl`（`airoha_eth.c:72-81`），MMIO 访问自带内存类型屏障，FE staging 写完到 `0xf1c` 命令之间有 `wmb()` 与 `writel` 双保险。
   - `airoha_ppe_foe_read_entry_locked`（`:2546-2547`）先 `memset(entry, 0, sizeof(*entry))` 再 `memcpy(..., 64)`，杜绝了 80B struct 比 64B 槽长 16B 导致的栈信息残留和跨槽（尤其最后一槽 `0x7fff`）越界 memcpy 触发 `panic_on_oops`。`debugfs` 读写 `words` 均限定在 16 个 `u32` 内。
   - `ppe->foe` 用 `dmam_alloc_coherent` 分配 `0x8000 * 64 = 2 MiB`（`:6758-6760`），`TB_BASE` 设为 `foe_dma + 0x4000*64 = foe_dma + 0x100000`（`:394-397`），使硬件 DRAM 槽 `hash`（`0x4000..0x7fff`）地址 `TB_BASE + (hash-0x4000)*64 = foe_dma + hash*64` 与 CPU 影子下标 `sw_idx*64`（`sw_idx == hash`）精确重合；最大槽 `0x7fff` 落在 `foe_dma + 0x1fffc0`（最后一字节 `0x1fffff`），正好在 2 MiB 分配末尾之内，无越界。
4. **RX keepalive 副本丢弃的环形队列与内存生命周期安全**（证据详见 §2.2）：
   - `q->tail`/`q->queued` 在进入丢弃分支前已前进/递减，`q->skb` 在最后一个分片（`MORE` 位清 0 后）才组装完毕；`dev_kfree_skb(q->skb)` 与 `skb_mark_for_recycle` 配合 page_pool 正确回收 fragment page，不存在 DMA unmap 双重释放；
   - `q->skb = NULL; done++; continue;` 与正常 `whnat`/`xpon` consumed 分支模式一致，循环后 `airoha_qdma_fill_rx_queue(q)` 统一补齐描述符并更新 `RX_RING_CPU_IDX`，不虚增 netdev `rx_dropped`，会计入 budget `done`；`x3_ka_dropped` 为 `atomic_long_t` 无跨核计数竞争。reason 掩码 `EN7523_QDMA_ETH_RXMSG_CRSN_MASK = GENMASK(19,15)`、`PPE_ENTRY_MASK = GENMASK(14,0)` 与厂商 `PpeRxHandler` 位解码完全吻合。
5. **keepalive refresh 调用链无 sleep-in-atomic**（完整调用树核查见 §2.2）：全部为纯计算、`skb_header_pointer` 栈拷贝、`writel`/`readl` MMIO 和 `read_poll_timeout_atomic`（内部为 `udelay` 忙等），无 `GFP_KERNEL`、无 `msleep`/`usleep`、无 mutex。时间戳更新逻辑（`commit_entry` 用当前 `FE_FOE_TS` 写入 `hwe->ib1` 低 15 位）代码本身有效，只是触发频率和槽归属保护设计不当（已列入 P1-1/P1-2）。
6. **`pending_flows` 遍历与链表操作无迭代器失效**（§2.4 逐处核对）：唯一非 `_safe` 遍历 `pending_flows` 的 `list` 成员循环（`:3517`）体内不删/移节点；调用 `foe_bind`/`remove_flow` 的代码都在链表遍历循环体外或用 `_safe` 成员（`l2_subflow_node`/`v1_list`）遍历。`hlist_del_init` 按节点自身 `pprev` 摘链，即使 `e->hash` 曾与桶下标漂移也不会删错链表指针（列表一致性风险来自“多流同槽归属”而非 `hlist_del_init` 本身）。
7. **`foe_bind` 的键偏移、多播分类位、哈希与槽位范围**（§2.5 及 C 程序 `layout_check.c` 编译期 `_Static_assert` + Python 对 stock CSV 复算）：
   - `kw` 起自 `words[1]`（字节 `0x04`）：IPv4 `kw[1]` 确为 `dest_ip`（`+0x08`）、IPv6 `kw[4]` 确为 `dest_ip[0]`（`+0x14`）；多播掩码判断（IPv4 `224/4`、IPv6 `ff00::/8`）对 CPU 主机序字正确，经 stock CSV 验证 `V` 计算（`fold7` 五段折叠全覆盖 32 位、`V=(f<<2)` 4 对齐）在 IPv4 BIND/FIN 23/23 及 IPv6 stock BND（槽 `380`）全部命中。
   - `V` 恒 4 对齐且 ≤ `0x1fc`，4 槽探测 `(v+j)&0x1ff` 不跨桶、不回绕（最大 `0x1ff`），多播 `^0xc0` 也不破坏 4 对齐或 `<0x200` 范围。
   - 槽内优先级「同键（含 UDP/VLAN/PPPoE/VPM/type 位）> INVALID > UNBIND > `-ENOSPC` 不覆盖 BIND」符合 vendor 语义；`FIN` 状态（`st2=3`）不被主动抢占，由硬件 FIN 定时器（delta=1 tick ≈ 1 s）回收。
   - `foe_flow` 桶遍历（`find_bound_flow` 扫 `0..0x1ff`）与槽选择范围 `<0x200` 自洽；`keepalive_refresh` 再核对 `e->hash < 0x200` 防越界。`kw[9]` 栈数组仅拷贝 3 或 9 字，大小不溢出。
8. **7523 5T 支持范围与门控**：
   - 7523 `flow_offload_replace` 只接受 `IPV4_HNAPT` 与（`x3_ipv6_offload=1` 时）`IPV6_ROUTE_5T`；L2 `BRIDGE`、3T/DSLITE/6RD 在 replace/insert 两处都正确返回 `-EOPNOTSUPP` 或不绑定；IPv6 NAT66 IP mangle（`FLOW_ACT_MANGLE_HDR_TYPE_IP6`）在动作循环被 `default` 分支拒绝返回 `-EOPNOTSUPP`。
   - `x3_ipv6_offload=0` 在 `replace`、`foe_bind`、`find_bound_flow`、`insert_entry`、`check_lro` 五处均被 `READ_ONCE` 检查（已绑定旧项保留至老化/删除是注释明示的设计），关闭门控一致。
9. **IPv4 `orig_tuple`/`new_tuple` 构造顺序与 `set_ipv4_tuple` 方向参数正确**（§2.6）：`:4310` `egress=false` 写 `orig_tuple`（match 键 pre-NAT 5T），mangle 后 `:4368` `egress=true` 写 `new_tuple`（post-NAT），`orig_tuple` 不被 mangle 污染；IPv4 `smac` 用完整 6 字节源 MAC 写入 `l2`（`:2180-2182`）而非 `SMAC_ID` 索引。`flow_mangle_eth` 对全 32 位与两个 16 位半字 mask（`0`/`0x0000ffff`/`0xffff0000`）的字节序处理在小端 ARM 上准确还原 `h_dest`/`h_source`。
10. **正常 `FLOW_CLS_DESTROY` / `replace` 失败回滚释放正确**（§2.7）：`e` 在 `ppe_lock` 下先从 hlist 摘除再 `rhashtable_remove_fast` + `kfree`，无 UAF；`replace` 中 `rhashtable_insert_fast` 失败回滚走 `airoha_ppe_foe_flow_remove_entry`（`e->hash` 为 `0xffff` 时只摘链表不写硬件）再 `kfree(e)`，无泄漏；`L2 subflow` 提交改为 commit 成功后再挂 `l2_subflow_node` 且对非 L2/非 `BRIDGE` 提前释放 `f` 返回（7523 L2 已拒绝，走不到这里，逻辑自洽）。
11. **RX 合并中断（coalescing）新增 7523 默认值无中断丢失风险**（额外核查 diff 第一个 hunk `airoha_eth.c:636-643`）：
    - 7523 是非共享 IRQ（`airoha_shared_irq` 只含 751221/751627/7528，`airoha_eth.h:1717-1720`），走 `airoha_qdma_set_rx_coalesce` 非共享分支按每环写 `REG_RX_DELAY_INT_IDX(i)`（`RMW` 只改 `GENMASK(15,0)` 的 `PINT`/`PTIME`）。
    - 调用顺序安全：`airoha_qdma_init` 先 `airoha_qdma_init_rx`（`:3972` 设好 `q->ndesc`）后 `airoha_qdma_hw_init`（`:3984` → `modern_hw_init` `:3637` → `set_rx_coalesce`），所以 `if (!qdma->q_rx[i].ndesc) continue` 不会跳过活跃环。
    - 参数 `PINT=16`（16 帧触发）、`PTIME=4`（4 × 20 µs = 80 µs 超时触发）均有非零上限，不会因计数不够而永久压住 RX 中断；`16` 远小于 RX ring 深度，80 µs 最坏额外延迟也不会压垮 ring；NAPI poll 过程中屏蔽的是同一 `RX_DONE` 中断源，超时到点会产生挂起中断或在 `napi_complete_done` 重新使能后立即触发，与 751627/7528 的已验证默认参数一致。
12. **C 结构体布局编译期断言核验**：`/tmp/m5audit_r1/kernel/layout_check.c` 用 `gcc -Wall -Wextra` 独立编译并运行通过，全部 `_Static_assert` 成立：`ipv4.orig_tuple.src_ip@4, dest_ip@8, ports@12(0x0c), ib2@16(0x10), new_tuple@20(0x14)`，`ipv6.src_ip@4, dest_ip@20(0x14), ports@36(0x24), data@40(0x28), ib2@44(0x2c), l2@48(0x30)` 且 IPv6 `l2` 16B 末尾恰为 `0x40`（64B 边界）；`compare_entry` 比较长度 `IPv4: 12B`（恰为 `src_ip+dst_ip+ports`）、`IPv6: 36B`（恰为 9 键字）无越界错位。


---

## 4. 审计产物与可复现脚本索引（均在 `/tmp/m5audit_r1/kernel/`，源码与 `<vol1>` 未被改动）

- `airoha_eth.c.diff` / `airoha_eth.h.diff` / `airoha_ppe.c.diff` / `airoha_ppe_debugfs.c.diff`：按文件拆分的逐文件 diff（与原 `git diff` 之和逐字节一致）。
- `orig/airoha_*.c` / `orig/airoha_*.h`：4 个文件的 git `HEAD` 基线副本，便于区分基线已有代码与补丁新增代码。
- `hw_nat.ko` 与 `hw_nat.disasm`：原厂 X3 固件（`x3_rootfsA`）`hw_nat.ko` 只读副本及 `llvm-objdump-14 -dr` 全量反汇编（75,899 行）；同目录还有 `eth.disasm`、`qdma_lan.disasm`、`fe_core.disasm`、`mt_whnat.disasm`、`swnat.disasm`。
- 提取的原厂关键函数反汇编：`sramSetEntryValue.txt`、`sramSetOneEntry.txt`、`setPpeEntry.txt`、`sramSetDualEntry.txt`、`FoeBindEntry.txt`、`FoeUnBindEntry.txt`、`PpeSetEntryBind.txt`、`PpeKeepAliveHandler.txt`、`PpeRxHandler.txt`、`PpeFlowCounterRead.txt`、`PpeFlowCounterHandle.txt`、`ecnt_ppe_account_stats_get.txt`、`FoeAddEntry.txt`、`FoeHashFun.txt`、`PpeFillInL2Info.txt`、`set_entry.txt` 等。
- `model_verify.py` 与 `model_verify.out`：纯主机 Python 模型，精确按 C 整数宽度验证 **P1-3** 下溢导致 `nf_flow_timeout_delta` 为负过期（`T=400s` delta=-37000、`T=1000s` delta=-97000），以及 **P1-2** 槽别名双主后 A 删除/keepalive 抹掉 B 硬件条目的分支序列。
- `layout_check.c` 与编译运行产物 `layout_check`：独立 C 程序，编译期 `_Static_assert` 校验 64B FoE `ipv4`/`ipv6` 字段偏移与 `compare_entry` 比较字节数（12B / 36B），运行确认全部通过。
