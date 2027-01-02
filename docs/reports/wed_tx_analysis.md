# WED / PPE / mt76 TX-offload 瓶颈分析（task-6）

> 范围：读代码 + 读设备只读寄存器（未改设备、未重编/刷写）。源码基线 `m3-work/src/kernel-git`（注：工作树当前含实验补丁 `patches-m3d/airoha_ppe-l2-bind.patch`，行号以当前树为准）与 `m3-work/src/mt76-master`。
> 结论先行：**当前"offload 不生效"的首要嫌疑不是 mt76 TX 路径本身，而是 EN7523 上 PPE FOE 查表从不命中已绑定条目**（hash/槽位与绑定策略不匹配）；其次才是 WED TX 路径的聚合/回收成本（UDP 690、CPU 仍 85%）。L2 bridge 与 routed L4 是同一个根因。

---

## 0. 一句话总结（按可能性排序）

1. **FOE 绑定槽位错**（高置信）：驱动把条目写到"硬件在 miss 时上报的 15-bit hash 槽"（`hw_to_sw_idx` → 提交），但同一 MAC 对/同一流在不同报文上报的槽不同（实测 L2：同对 MAC 提交到 0x385 与 0x1395；routed L4 多连接都落到 0x0e7b 又说明它不是 5-tuple 哈希）。硬件下一帧按另一个槽查 → 永不命中；于是 L2、L4 offload 都"绑了但没效"。
2. **EN7523 的哈希模式配置被 vendor 原始值覆盖，fork 自己的掩码编码是死代码**（中-高）：`TB_HASH_CFG=0x31003001` 按 fork 掩码解出来全是 mode=0、表使能位=0，和 fork 通用路径想写的 `0xE0F0C000`（mode 3/1/3）完全不同 → 硬件实际跑的是未知语义的 vendor 模式；且 `hw_init` 只写 raw 值，从未按模式验证过。
3. **WED TX 路径（PPE→WED→WDMA）即使命中也不快于 CPU TX**（中）：token buffer 固定 2 KiB（单帧，无 A-MSDU 合并）、每帧仍要 txfree/NAPI 回收；UDP 690 已接近它+CPU 的混合上限，且 CPU 仍 ~85%。
4. **mt7915/7916 没有 whnat TX 注册**（确定，代码级）：`airoha_whnat_register_tx` 只有 mt7615 调；mt7915 无 `whnat_tx`，且该路径要求 `!wed_active`。所以 fork 的 WHNAT 方案对 7916 是"缺一半"的。
5. **`mt76_npu_device_active()` 在 MT7916 上恒为 false**（确定）：`mmio.npu` 只有通用 `mt76_npu_init()`（mt7996 用）才赋值；MT7916 的 NPU 是私有的 RX 传输（`dev->npu`）。→ 没有 `skb_linearize`/NPU TX 描述符路径，npu_rx 参数只影响 RX。

---

## 1. FOE 哈希配置（EN7523）

### 1.1 实际写入的寄存器值（`airoha_ppe_hw_init`，`airoha_ppe.c:319`；vendor-dump 分支 `:508-600`）

| 寄存器 | 写入值 | 来源 |
|---|---|---|
| `REG_PPE_GLO_CFG` | `0x00038743` | vendor dump |
| `REG_PPE_PPE_FLOW_CFG` | `0x06bbf7c0` | vendor dump |
| `REG_PPE_IP_PROTO_CHK` | `0x000f000f` | vendor dump |
| `REG_PPE_IP_PROT0 / IP_PROT1` | `0x04291106` / `0x00003a01` | vendor dump |
| `REG_PPE_TB_CFG` | `0xef403fb4`，随后 **置 bit3(ENTRY_SIZE)** → `0xef403fbc` | vendor dump（`:543-545`） |
| `REG_PPE_TB_HASH_CFG` | **`0x31003001`** | vendor dump（`:544`） |
| `REG_PPE_HASH_SEED` | `0x12345678`（`PPE_HASH_SEED`） | `:637` |
| `REG_PPE_L2B` / `L2B_ETYPE` / `MIRROR` / `KEEPALIVE` / MTU0-7 | 见 `:547-580` | vendor dump |
| `REG_PPE_BIND_RATE` | `0x1e/0x1e`（V2 分支，`:628-633`） | fork |
| `REG_PPE_UNBIND_AGE` | min_packets=1, delta=30（V2 分支，`:634-640`） | fork |

**注意**：`hw_init` **只有在 tc flower filter 或 flowtable 绑定（`airoha_ppe_setup_tc_block_cb` → `airoha_ppe_offload_setup`，`airoha_ppe.c:4439/4378`）时才执行**。实测当前设备（M3d、AP 模式、无 tc 规则）`/sys/kernel/debug/ppe/regs`：

```
offload_setup_done=0
GLO_CFG=0002070f  FLOW_CFG=00000000  TB_CFG=87c0f000  TB_HASH_CFG=00003001
HASH_SEED=00000000  BIND_RATE=00000000  BIND_LIMIT0/1=00000000  UNBIND_AGE=00000000
```
即纯 AP 模式 **PPE 从未被驱动初始化**（仍是固件默认：HASH_SEED=0、hash cfg=0x3001、TB_CFG=0x87c0f000）。上一轮 L2 测试之所以能得到 bind 条目，是因为加了 tc 规则触发了 `offload_setup`。**这条也解释了"为什么平白无故 AP 模式就是 CPU 转发"——PPE 根本没 arm。**

### 1.2 `TB_CFG = 0xef403fb4` 解码（掩码见 `airoha_regs.h:390-404`）

| 字段 | 位 | 值 | 含义 |
|---|---|---|---|
| FIN_FAST_RP | 27 | 1 | |
| SRAM_TB_NUM | 26:24 | **7** | 512 条（`get_num_entries_shift(512)=7`） |
| SCAN_MODE | 17:16 | 0 | |
| **HASH_MODE** | 15:14 | **0** | 注意：fork 的 V1 通用路径写的是 **3**（`airoha_ppe.c:390`） |
| KEEPALIVE | 13:12 | 3 | |
| AGE_* | 11..6 | TCP_FIN/UDP/TCP/UNBIND/NON_L4=1，PREBIND=0 | |
| SEARCH_MISS | 5:4 | 3 | |
| ENTRY_SIZE | 3 | 0→**1**（驱动补置） | 80B 条目 |
| DRAM_TB_NUM | 2:0 | **4** | 16384 条（实测 `dmesg: DRAM entries 4`；`PPE_DRAM_NUM_ENTRIES=16384`，`get_num_entries_shift(16384)=__ffs(16)=4`） |

与 dmesg 一致：`SRAM entries 7, DRAM entries 4, stats entries 0`；总条目 16896=512+16384。

### 1.3 `TB_HASH_CFG = 0x31003001` 解码（EN7523 掩码 `airoha_regs.h:445-460`）

`0x31003001 = 0b0011_0001_0000_0000_0011_0000_0000_0001`

| 字段 | 位 | 值 |
|---|---|---|
| SRAM_TABLE_EN | 31 | **0** |
| DRAM_TABLE_EN | 30 | **0** |
| SRAM_HASH1_EN | 29 | 1 |
| SRAM_HASH0_MODE | 21:20 | **0** |
| SRAM_HASH1_MODE | 23:22 | **0** |
| DRAM_HASH0_MODE | 15:14 | **0** |
| 其余置位 | 28, 24, 13, 12, 0 | 掩码未定义（语义未知） |

对照 fork 通用 V2 代码（`airoha_ppe.c:480-496`）想写的值：SRAM_TABLE_EN=1、DRAM_TABLE_EN=1、SRAM_HASH1_EN=1、SRAM_HASH0_MODE=3、SRAM_HASH1_MODE=1、DRAM_HASH0_MODE=3 → **`0xE0F0C000`**。但这段 rmw 实际写到了 **`REG_PPE_TB_CFG`**（不是 `TB_HASH_CFG`，`airoha_ppe.c:480`），随后被 vendor 的 `TB_CFG=0xef403fb4` 整体覆盖、`TB_HASH_CFG` 又被 `0x31003001` 覆盖 → **fork 的掩码/模式编码全部是死代码**；硬件里只有 vendor 原始值。

**结论（Q1）**：
- 有效 hash 配置 = vendor 原始值：`TB_CFG.HASH_MODE=0`、`TB_HASH_CFG` 按 fork 掩码全部 mode=0、HASH_SEED=0x12345678（arm 时）；fork 注释里"vendor 工作配置"与它自己的掩码头不兼容，说明 **这些掩码/模式语义在 EN7523 上没有被验证过**（很可能是从 EN7581/mainline 抄来的）。
- 仓库内（`OpenNPU/docs`、`reports/m3_port_notes.md`、stock rootfs）**找不到 hash mode 0..3 的语义说明**（已 grep：无 `HASH_MODE` 文档，仅代码内 `FIELD_PREP(...,3)`）；stock `mt_whnat.ko` 是闭源模块（未 strip，函数名可见 128 个：`whnat_wlan_tx`、`wed_token_buf_init`…，但无源码/注释）。→ 语义只能靠实验判定。

### 1.4 它能否解释 (a) miss 报不同槽 (b) L2B 不命中 (c) 按 MAC 还是按 5-tuple 哈希？

实测（m3d3 调试内核，已回退；`reports/raw/m3d_l2bind_notes.txt`）：
- 同对 MAC 的 **miss 上报槽不固定**：`02:11:…→02:aa:…` 提交到 sw 0x385 和 0x1395（对应 hw 槽 16773 / 20885）；`02:33:…→02:aa:…` 提交到 0x6b1/0xeb9/0x1ea9。提交是按 `hw_to_sw_idx(hash)` 反推的（`airoha_ppe.c:116`：`sw = 512 + hw - 16384`，要求 hw∈[16384,32768)），所以上报值确实是 DRAM 槽号量级。
- routed L4 则相反：多个不同客户端端口的连接（`192.168.1.15:5201→192.168.1.13:xxxxx`）bind 都落在同一 sw `0x0e7b`（hw 19579）→ 该上报值 **不是 5-tuple 哈希**（端口不参与），更像"按 IP 对/或某个固定槽"。
- 由 (a)(b)：无论上报值是"真实查找槽"还是"自动学习/空闲槽指针"，**把它当作绑定目标槽都无法让后续帧命中**（同一 MAC 对两次上报就不同 → 下一帧查的不是这个槽）。所以：
  - 若它是"帧哈希槽"：L2 查找的哈希输入不止 MAC（可能含 IP/端口或入口信息）→ MAC 键的 L2B 条目只能碰巧在同一哈希输入的帧上命中；同一流内也出现多槽则说明还含会变化的字段，或
  - 若它是"学习/空闲槽"：绑定目标本身就错，应改写到 **软件哈希槽**（`airoha_ppe_foe_get_entry_hash()` 的 MAC 哈希，`airoha_ppe.c:2228`，经 `sw_to_hw_idx` 映射），或直接按硬件模式改 hash 配置。
- (c) 现有证据**不能判定**硬件 L2 查找按 MAC 还是按 5-tuple 哈希；但"同 MAC 对上报告多槽"+ fork 掩码与 vendor 值的矛盾，使"硬件按另一套（可能是 5-tuple/模式 0）哈希"成为最简解释之一。

---

## 2. mt76 WED TX 路径（`m3-work/src/mt76-master`）

### 2.1 WED active 时普通 AP TX 走哪？
`mt7915/dma.c:8-23`（`mt7915_init_tx_queues`）：
```c
if (mtk_wed_device_active(&dev->mt76.mmio.wed)) {
    if (is_mt798x) ring_base += ...; else ring_base = MT_WED_TX_RING_BASE;
    idx -= MT_TXQ_ID(0);
    wed = &dev->mt76.mmio.wed;
}
return mt76_connac_init_tx_queues(phy->mt76, idx, n_desc, ring_base, wed, MT_WED_Q_TX(idx));
```
→ **WED active 时，普通（CPU 发起）AP TX 也走 WED TX ring**（`MT_WED_TX_RING_BASE`，带 `wed` 指针/`MT_WED_Q_TX(idx)` flags）。所以"AP 模式 CPU TX"与"PPE→WED→WDMA"共用同一组 WED/WDMA 环；区别只在**谁写描述符**（mac80211/mt76 vs PPE 用 token 模板）。不存在"绕开 WED 的 CPU 环"。
`mt76_dma_tx_queue_skb()`（`dma.c:676`）：`mt76_get_txwi` → `dma_map_single(skb)` → `tx_prepare_skb()`（mt7915：`mt7915_mac_write_txwi`+描述符）→ `mt76_dma_add_buf()`→`kick`。WED active 不会省掉这些每帧工作（map、TXWI、txfree 回收）。

### 2.2 `mt76_npu_device_active()` 的真实含义
`mt76.h:1781`：`return mt76_is_mmio(dev) && !!rcu_access_pointer(dev->mmio.npu);`
- `dev->mmio.npu` 只由通用 `mt76_npu_init()`（`npu.c:440-501`，只有 mt7996 `mt7996/pci.c:149` 调）赋值。
- MT7916 的 NPU 是私有传输：`mt7915_npu`（`dev->npu`，`mt7915/npu.c:387`），只在 `npu_rx` 参数打开时生效（`mt7915_npu_active()`，`mt7915/npu.c:118-121`：`npu_rx_enabled && !!dev->npu`），且只做 **RX**。
- 因此 **MT7916 上 `mt76_npu_device_active()` 恒 false** → `dma.c:698` 的 `skb_linearize` 与 `mt76_npu_dma_add_buf`（`npu.c:206`，NPU TX 描述符/token 内联 TXWI）**都不会走**；`npu_rx=0` 只关 RX 传输，对 TX 无影响。✅ 排除"npu_rx 残留导致 TX 额外拷贝"的怀疑。

### 2.3 whnat TX：mt7915/7916 没有
- `airoha_whnat_register_tx` 唯一调用点：`mt7615/main.c:254`（条件 `is_mt7615 && mt76_is_mmio && !wed_active && AP`），实现 `mt7615_whnat_tx`（`mt7615/mac.c:1545`，批量：取 `q_tx[MT_TXQ_BE]`，逐帧建 TXWI/fw_txp、DMA map、`mt76_dma_add_buf`，skb 交由 `mt76_tx_complete_skb` 回收）。
- mt7915/mt7916 无 `whnat_tx` → `airoha_whnat.tx_fn[i]` 为 NULL → `airoha_whnat_batch_flush()`（`airoha_ppe.c:5241`）只能 `dev_queue_xmit()` 回落到 CPU 普通 TX。
- 且 `airoha_whnat_active()`（`airoha_ppe.c:4828`）= `ppe && !atomic_read(&pph->whnat.wed_users)`；`wed_enable=1` 时 `wed_users=1`（`airoha_wed.c:1343` `airoha_whnat_wed_attach`）→ **whnat 整体关闭**（实测 `ppe/whnat: active=0 wed_users=1`）。要跑 whnat 必须 `wed_enable=0`，此时 WED TX/ring 全关，只有 CPU+whnat 可用。

### 2.4 上限相关常量/机制
- TX ring：`MT7915_TX_RING_SIZE=2048`（`mt7915.h:22`）；RX 1536；`txwi_size = MT_TXD_SIZE + sizeof(mt76_connac_fw_txp)`（`mmio.c:921-922`）。
- token：`MT7915_TOKEN_SIZE=8192`、`MT7915_HW_TOKEN_SIZE=4096`（`mt7915.h:63-64`）→ `wed->wlan.nbuf=4096`、`token_start=4096`（`mmio.c:692-696`）；WED TX BM 有 4096 个 token buffer，每个 **`MTK_WED_BUF_SIZE=2048` 字节**（`airoha_wed.c:37`，含 TXWI 模板：`mt7915_wed_init_buf`，`mt7915/mac.c:810-833`：TXD 32B + fw_txp，`txp->token=token_id`、`txp->buf[0]` 指向负载）→ PPE→WED 卸载的帧是 **单帧/2KiB 缓冲**，无法做 A-MSDU 合并（CPU 路径 tx_stats 显示 A-MSDU 3 帧占 69–88%）。
- txfree：WED 的 TXFREE 是挂到 RX 环上的（`mt7915/dma.c:534` `q_rx[MT_RXQ_MCU_WA].flags = MT_WED_Q_TXFREE`；`:577` MAIN_WA），由 NAPI → `mt7915_mac_tx_free()`（`mt7915/mac.c:868`）/`_v0` 回收；每帧释放 txwi/token。WED 中断 + `mt7915_irq_tasklet`（`mt7915/mmio.c:826`）在 cpu0。
- WED 自身资源：`airoha_wed.c:508-600` `mtk_wed_tx_buffer_alloc` 分配 4096 个 token desc+buffer；`hw_init` 配 `WED_TX_BM_*`；`wed0/txinfo` 实测 `WED_TX_BM_BASE=885f0000/BUF_LEN=0x76c`（=1900×2KiB≈3.8MiB 活跃）等已配置。

---

## 3. 实测数字怎么解释（routed UDP 690/28% 丢包、routed TCP 480–533、AP CPU TX 500–640）

已测事实（`reports/benchmark.md §9`、`reports/raw/m3d_l2bind_notes.txt`、`m3d_routed_*.txt`）：
| 场景 | 结果 | CPU |
|---|---|---|
| AP 桥接，CPU TX（`wed=1,npu_rx=0`） | 500–640 Mbps（iperf3，5G160） | cpu1 ~85–100%，cpu0 ~50–70% |
| routed TCP -R（flowtable hw on/off 相同） | 367–533（P2 466 / P4 482，不随并发扩展） | ~45%（flow 开/关相同） |
| routed UDP -R（发给 956M） | 收 691–697 Mbps，丢 ~28%，jitter 小 | cpu0/cpu1 ~85–90%（8s 窗口） |
| routed TCP 上行（tablet→host） | 581–590 | — |

解释：
1. **AP 500–640 = 单核瓶颈的真实上限**：桥接路径每帧都在 CPU 上（eth0 RX NAPI → bridge → mac80211/mt76 TX：DMA map、TXWI、txfree 回收 + `mt76-tx` worker 调度（log 里 `mt76-tx phy0`、`napi/phy0-0` 各 10–14%））。WED ring 并不减少这些每帧工作。160MHz 下 A-MSDU 3 帧/AMPDU 1–2 个已开满。
2. **routed TCP 480–533 不快、且 flowtable hw on/off 相同 = FOE 没命中**（见 §1.4 的 L2 同证据；routed L4 绑定到 0x0e7b 但同 MAC/不同连接固定槽、hw 侧无统计（`ppe_stats_entries=0`）无法直接证伪）。因此 routed 也走 CPU；只比 AP 桥接多了 NAT 开销、少了 bridge 开销，净效果同档。反向 ACK（WiFi RX→CPU→route→eth TX，~30–40k pps）再吃一部分 CPU。
3. **routed UDP 690 = 无 ACK 反向路径 +（若命中）PPE→WED 单帧 TX**：无 TCP ACK 使 CPU 少一大块；若 FOE 命中，PPE 直接送 WED token 环（每帧 1 个 2KiB token，无 A-MSDU），690 Mbps 接近"WED/TX 单帧 + 4KB 环/回收"的混合上限（28% 丢包=发送 956M 超过 WiFi/环容量）。CPU 仍 85% 来自：WED txfree RX 环 NAPI + `mt7915_irq_tasklet`（routed TCP 期间 TASKLET cpu0 +20667/4s、NET_RX cpu1 +7206/4s）、以及可能仍有部分帧未命中 FOE 走 CPU。**注意：UDP 690 并不证明 FOE 命中**——CPU 85% 与 AP 路径相近，"UDP 只是少了 ACK 与 TCP 协议栈开销"也能解释到 690；需 §4-1 的诊断才能定论。
4. CPU 去向（单核）：cpu1 承担 NAPI/转发/softirq（NET_RX、NET_TX），cpu0 承担 `mt7915_irq_tasklet`（WFDMA/WED 中断）+ eth rx 等；两核都会被喂满 → 没有"空闲核"可挖，必须真 offload 才可能 900。

---

## 4. 建议的下一步改动（按性价比排序）

**P0 — 先证明/修好"硬件到底能不能命中 FOE"（1 个内核改动 + 1 次实验，收益最大）**
1. 在 `airoha_ppe_check_skb_gem()`（`airoha_ppe.c:4441`）/`airoha_ppe_foe_insert_entry()` 加一次性诊断（rate-limited）：打印 `hash`（原始 15-bit 与 `hw_to_sw_idx` 结果）、`reason`、`eth_hdr` 的 src/dst MAC、帧的 IP/端口（`airoha_ppe_skb_find_tuple` 已有），以及读到的 `hwe->ib1`（state/type/timestamp）。同时从 `mt7915_mac_tx_free` 或 `airoha_ppe_foe_get_entry_stats` 之外找可观测计数（`ppe_stats_entries=0`，只能靠 debugfs 读回 `hwe->ib1` 的 timestamp 变化间接判断命中）。跑 10s routed TCP：看 (a) 每帧 reason（FOE_UNHIT 持续 → 没命中；命中应无 CPU 包）；(b) 同流的 hash 是否恒定、是否等于 `airoha_ppe_foe_get_entry_hash()`（`airoha_ppe.c:2228`）算出的 sw 哈希（L4 5-tuple / L2 MAC）。
2. 按结果二选一改绑定位置：
   - 若 hash 是"真实查找槽"且等于软件哈希 → 把 `e->hash`/提交槽改用 `airoha_ppe_foe_get_entry_hash()` 的 sw 槽（L2：MAC 哈希）经 `airoha_ppe_sw_to_hw_idx()`（`:146`）直接 `airoha_ppe_foe_commit_entry()`，不要再依赖 miss 上报槽（`insert_entry` 的 `sw_idx`）。
   - 若 hash ≠ 软件哈希 → 调 hash 配置：把 `TB_CFG[15:14]` 从 0 改 3（fork V1 用法）、或 `TB_HASH_CFG` 按 fork 掩码写 `0xE0F0C000`（而不是 vendor `0x31003001`）；一次只改一项，用"同流上报 hash 是否恒定/命中后 CPU 是否掉"作判据。**这是把 EN7523 fork 的 hash 模式真正对齐的关键实验，目前完全没人验证过。**

**P1 — 让 AP 桥接也能进 PPE（L2）**
- 保留 `patches-m3d/airoha_ppe-l2-bind.patch` 两处修复（`:3479` 的 7523 早退 guard；`:2791` 子流提交对 `FLOW_TYPE_L2` 用 `e->data` 整条替换），P0 命中一旦成立，AP 桥接 + tc flower L2 规则即可直接复用 PPE→WED 路径（AP 模式不再只有 CPU TX）。
- 注意 `hw_init` 只在 tc/flowtable 绑定时执行（`airoha_ppe.c:4439`→`:4378`）；若要让 AP 模式默认 arm PPE，应在 `airoha_ppe_probe` 或首次 `ndo_open` 里提前 arm（否则无规则时 `offload_setup_done=0`，`HASH_SEED=0`）。

**P2 — WED TX 路径本身的效率（若 P0 命中后仍只有 ~690）**
- 单帧 2KiB token 环（`MTK_WED_BUF_SIZE`）意味着 WED 卸载路径无 A-MSDU；若要高吞吐，考虑让 WED TX token 支持更大缓冲（`MT7915_HW_TOKEN_SIZE`/`airoha_wed.c:37` 一并改）并不现实（硬件 BRAM 大小未知）；更可行的对照是 **CPU TX 但在 `mt76` 层减少每帧成本**：如 `MT76_TOKEN_FREE_THR`/`tx_ring` 2048→4096、`napi_threaded`、txfree 批量合并（`mt7915_mac_tx_free` 已带 `free_list` 批处理）。
- 试 `tx_ring` 增大 + `mt76` NAPI budget/`wed_token_count` 水位（`tx.c:980-1055`）是否能把 AP 的 640 抬到 700+；但很难到 900（仍每帧 CPU）。

**P3 — WHNAT 路线（工作量大，属"真 900"的备选）**
- 需：① 放开 `airoha_foe_entry_prepare()` 的 7523 whnat 限制（当前 `if (airoha_is(eth, 7523) || ...) return -EOPNOTSUPP;`，只允许非 7523 的 `IPv4_HNAPT`；需扩展 `PPE_PKT_TYPE_BRIDGE`）；② `wed_enable=0` 使 `whnat active=1`；③ 给 mt7915 写 `whnat_tx`（照 `mt7615_whnat_tx` + `mt7915` 的 TXWI/`fw_txp` 生成，向 `q_tx[MT_TXQ_BE]` 批量 `mt76_dma_add_buf`），在 `mt7915_add_interface`（AP 且 `!wed_active`）里 `airoha_whnat_register_tx`；④ 绑定 L2/L4 流（回到 P0）。
- 参考：vendor `mt_whnat.ko`（stock `/lib/modules/mt_whnat.ko`，未 strip）导出函数名：`whnat_wlan_tx`、`whnat_entry_search/acquire`、`wed_token_buf_init`、`wed_ring_init`、`wed_eint_handle`、`whnat_dma_handler`、`whnat_isr_handler`、`whnat_ser_task`，钩子符号 `mt_wlan_hook_register`、`ra_sw_nat_hook_tx`、`hc_get_chip_*`、`glb_var_wdma_ring/glb_var_wed_ring`（依赖闭源 mt7916_ap.ko 的 HAL）→ 开源侧要重写的就是"每站 token/TXWI 模板 + WED TX BM 提交 + txfree 回收"这套，`airoha_wed.c` 里已有 token buffer/TX BM（`mtk_wed_tx_buffer_alloc`、`hw_init`）与 `airoha_whnat_register_tx` 框架可复用。

**P4 — 低风险小实验（可在 P0 同时做）**
- 在 AP 模式默认 `offload_setup`（让 `HASH_SEED`/`TB_HASH_CFG` 真正写入）后，重测 CPU/吞吐（排除"AP 模式 PPE 未 arm"的影响）。
- `wed_enable=0` 下重测 `whnat` 上游（`airoha_whnat_upstream_early` 在 `mt76/mac80211.c:1577`，需 `!wed_active`）：此前实测 `handed=0 fallback=465`，说明 upstream_early 从未成功接管 —— 可查 `airoha_whnat_qdma_xmit`（`airoha_eth.c:1924`）失败原因（per-vif qdma users? `whnat_eligible`?），这是**上行** offload 的现成入口。

---

## 5. 关键证据索引
- 驱动：`m3-work/src/kernel-git/drivers/net/ethernet/airoha/airoha_ppe.c`（`hw_init:319`、`foe_entry_prepare:1722`、`foe_get_entry_hash:2228`、`commit_subflow:2791`、`insert_entry:3479`、`offload_setup:4378`、`whnat_active:4828`、`whnat_batch_flush:5241`、`hw_to_sw_idx:116`、`sw_to_hw_idx:146`）、`airoha_wed.c`（`MTK_WED_BUF_SIZE:37`、`tx_buffer_alloc:508`、`hw_init:822`、`wed_attach:1343`）、`airoha_regs.h`（`TB_CFG/TB_HASH_CFG:390-460`）、`airoha_eth.h`（`PPE_DRAM_NUM_ENTRIES:208`）。
- mt76：`mt7915/dma.c:8-23`（WED TX ring）、`dma.c:676/698/766`（TX 路径与 NPU 判断）、`npu.c:206/440`、`mt76.h:1781`、`mt7915/npu.c:93-121/387`、`mt7915/mmio.c:692-700/921-922`、`mt7915/mac.c:810-833/868`、`mt7615/main.c:254`、`mt7615/mac.c:1545`、`tx.c:980-1055`、`mac80211.c:1577`。
- 实测/原始记录：`x3-owrt/reports/benchmark.md §9`、`x3-owrt/reports/M3_acceptance.md §15`、`x3-owrt/reports/raw/m3d_l2bind_notes.txt`、`m3d_routed_*.txt`、`patches-m3d/README.md §4/§6`、`patches-m3d/airoha_ppe-l2-bind.patch`。
- 设备只读读取：`/sys/kernel/debug/ppe/{regs,flows,bind,entries}`（本次读 `regs` 得 `offload_setup_done=0`、`TB_CFG=87c0f000`、`TB_HASH_CFG=00003001`）。

## 6. 局限（未验证/不能断言）
- EN7523 hash-mode 语义无文档；0x31003001 的 bit 定义是按 fork 掩码"名义解码"，不保证与硅片一致。
- `ppe_stats_entries=0` → 没有硬件命中计数，只能用"帧是否还上 CPU/CPU 占用/读回 hwe timestamp"间接判断。
- UDP 690 是否真由 FOE 命中带来，尚未区分（CPU 85% 提示可能仍是 CPU 主导）；P0 诊断是分水岭。
- 未测：更大 `tx_ring`、hash mode 变体、`wed_enable=0` 的 whnat 下调参。
