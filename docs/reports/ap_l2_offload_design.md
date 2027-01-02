# AP 桥接 L2 下行 offload 设计评估（EN7523 / fork 驱动）：(A) PPE L2 FOE + WED 发射 vs (B) whnat（wed_enable=0）

> task-14；只读分析（未改设备/代码）；2026-12-31 17:xx。目标：host→tablet 经 AP 桥接的下行帧**不再由 CPU 走 eth RX→bridge→mac80211→mt76 TX**，评估两条发射路并给出可执行补丁计划。
> 结论先行：**两条路都卡在同一个前提——EN7523 上 L2 桥接 FOE 条目在硬件里"绑了但不命中"**。在解决它之前，任何 egress 机制都不会生效。本文给出该前提的根因假设、验证方法与（修复后）两条路的对比与补丁清单。

---

## 0. TL;DR（排序建议）

1. **P0（先做，决定一切）：验证/修复 "FOE 命中"**——把所有绑定（L2 与 L4）从"硬件 miss 上报槽"改为**驱动按 `airoha_ppe_foe_get_entry_hash()` 计算的槽**提交，并打印 `hw-reported hash vs sw hash` 做 A/B；若仍不命中，再 A/B `REG_PPE_TB_CFG` / `REG_PPE_TB_HASH_CFG` 的 hash 模式（见 §3）。
2. **P1（P0 成功后）：走 (A) L2 FOE + WED**。这条路径的**全部驱动管线已存在且已在 M3e 里把 L2B 条目正确绑定**（`etype=(wcid<<6)|bss`、`ib2=0x261`、`data=0x7f3800`、`fp=3/NBQ=ring/ch=6+ring`）；WED 侧 token/TX BM/WED TX ring/txfree 全部已初始化。**唯一未知**是 WED→WDMA 的 L2 帧发射与 txfree 是否真通（需实测）。若通，这是**唯一有可能到 900** 的路（数据面完全不过 CPU）。
3. **P2：(B) whnat（wed=0）——不建议作为主攻**：fork 的 whnat 在 7523 上需要 4 处新代码（V2 FOE 分支放开 7523+BRIDGE、非共享 IRQ 路径的 batch 化或 per-frame tx_fn、mt7915 版 `whnat_tx` ≈250–350 行、whnat 标签/CRSN_22 的 7523 编码未在硬件验证过）；而且它**仍然走 CPU TX（只是省掉 bridge/mac80211 调度）**，天花板大概率 < (A)。
4. **P3（兜底）**：保持 M3e 的 CPU 路径（500–640）或只做 CPU 侧优化；路由模式 UDP 691–697 只说明"UDP 转发 CPU 能到 ~690"，不是 offload 证据（见 §3.4）。

---

## 1. 现状回顾（M3e 实测，供对照）

| 场景 | 结果 |
|---|---|
| AP 桥接（CPU TX 路径） | 下 404–570 / 上 593–622（M3d 下 499–637 / 上 485–596） |
| 路由模式 TCP（WED 应生效） | 下 480–533 / 上 581–590；`flow_offloading_hw` 1/0 无差 |
| 路由模式 UDP -R（956M 注入） | 收 691–697（28% 丢包）；CPU 仍 ~85% 忙 |
| AP 模式 tc flower L2（m3d3 修好绑定后） | `ppe/bind` 有 `BND L2B`；但 dmesg `l2 lookup hit=0/1` 持续、`subflow commit` 持续产生、帧仍进 CPU；下 472–485（无增益） |
| 所有"绑定"槽 vs 软件 hash | 全部**不一致**且（L2）不稳定（见 §3） |

---

## 2. 两条 egress 路径的代码事实

### 2.1 (A) PPE L2 FOE → WED（`wed_enable=1`）——管线已完整

**流下沉入口**：`tc filter flower … action mirred egress redirect dev phy1-ap0`
→ `airoha_ppe_flow_offload_replace()`（`airoha_ppe.c:3732`；非 V1：`!FLOW_DISSECTOR_KEY_CONTROL` → `offload_type = PPE_PKT_TYPE_BRIDGE`，`data.eth` 取 flower 的 src/dst MAC，`odev = redirect dev`）
→ `airoha_ppe_foe_entry_prepare(..., netdev=odev, …)`：
- `netdev` 非空 → `airoha_ppe_get_wdma_info(netdev=phy1-ap0, h_dest, &info)`（`airoha_ppe.c` ~1940/`get_wdma_info`）：`dev_fill_forward_path` → `mt7915_net_fill_forward_path()`（`mt7915/main.c:1845`）要求 `mtk_wed_device_active(wed)`，否则 `-ENODEV`；成功则 `info = {wdma_idx=wed->wdma_idx(0), bss=mvif->mt76.idx, queue=band_idx, wcid=msta->wcid.idx}`（`CONFIG_NET_AIROHA_SOC_WED=y` 时 wcid 用真实值，否则 0x3ff）。
- `airoha_foe_entry_set_wdma()`（`airoha_ppe.c`，7523 分支）：`ring = idx*2 + queue`；`ib2 |= NBQ=ring | PSE_PORT=FE_PSE_PORT_GDM3(3) | PSE_QOS(1)`；`qdata |= CHANNEL(6+ring)`；返回 `wlan_etype = (wcid<<6)|bss`；`qdata |= ACTDP(bss)`；`goto wlan_done`。
- `wlan_done`：BRIDGE → `hwe->bridge.data=qdata; ib2=val; l2=&bridge.l2.common`（entry 偏移 44；与 `ipv4.l2` 偏移相同，`src_mac_lo` 写入偏移 62 正确——已逐字段核对）；`l2->etype = wlan_etype`。
- 实际产物（M3e/m3d3 实测）：`ib1=250000ba`（BND/BRIDGE）、`ib2=0x261`、`data=0x7f3800` → `fp=3 nbq=1 ch=7 fqos=1`（5G band0→ring=1）、`etype=00c1`（wcid=3,bss=1）。
**硬件预期**：L2 查表命中 → PSE 送 GDM3/NBQ=ring → WED 取该帧，按 `etype` 的 wcid/bss 选**每站 TXWI token** 并写 WDMA TX ring（`channel=6+ring` 选队列）→ WiFi 固件建 802.11 头发送。CPU 不参与数据面。
**WED 侧已就绪**（`airoha_wed.c` + `mt7915/dma.c` + `wed.c`）：
- 绑定：`airoha_wed_probe`→`mtk_wed_device_attach`（mt7915/mmio.c `mt7915_wed_init`）→ `airoha_wed_attach()` 调 `airoha_whnat_wed_attach()`（wed_users++ → `airoha_whnat_active()` 变 false，PPE 走 WED 分支）。
- TX 缓冲/token：`mtk_wed_tx_buffer_alloc()`（`airoha_wed.c:509`）：`mt7915_wed_init_buf(ptr, phys, token++)` 每 2KiB 缓冲写 TXWI+TXP 模板（`mt7915/mac.c:810`：TXD0=TX_BYTES/TX_PKT_FMT_CT，TXD1=LONG_FORMAT|HDR_FORMAT_802_3，`txp->token=token_id`，`txp->buf[0]=phys+…`）；`token_start = MT7915_TOKEN_SIZE(8192) - MT7915_HW_TOKEN_SIZE(4096) = 4096`，`nbuf=4096` → token 4096..8191；`tx_buf_ring` 描述符环物理地址写 `MTK_WED_TX_BM_BASE`，`TX_BM_BUF_LEN=2048`，`tx_bm_tkid = START 4096 | END 8191`，`WED_TX_BM_CTRL` 使能（`airoha_wed.c:879-916`）。→ **每 token 缓冲 = 单帧上限 ~2KiB + 模板 TXWI**（无 A-MSDU/多帧聚合；聚合由 WiFi 固件对 WDMA 环里的多帧做 A-MPDU/A-MSDU 决策）。
- TX 环：`wed.c:150-165` 对每个驱动 TX 队列 `mtk_wed_device_tx_ring_setup()` 把该队列的 **WED TX ring** 交给 WED（`MT_WED_TX_RING_BASE`）；`mt76_dma_tx_queue_skb()` 正常 CPU 发送写的就是这个 WED TX ring（即"CPU 与 offload 共用同一 WDMA TX ring"）。
- txfree：`wed.c` 设 `txfree_ring`；`mt7915/mac.c:1040-1070` 在 WED 下由 txfree 事件进 `mt7915_mac_tx_free()`（`mt79xx_mac_tx_free_prepare` 清队列等）→ `mt76_queue_tx_cleanup`/回收 skb、token。
- 驱动侧没有"WED TX 专用 A-MSDU 处理"；`mt7915_wed_init_buf` 的模板 TXWI 里也没有 wcid，站信息来自 FOE `etype`/WDMA 描述符（**硬件/固件语义，驱动代码未文档化；这是 (A) 在 P0 之后的首要实测点**）。
**M3e 缺口**：无（L2 绑定两处修复已入 M3e；仅"硬件不命中"未知）。

### 2.2 (B) whnat（`wed_enable=0`）——fork 里只有 7512x/7528 的实测路径，7523 缺 4 块

**kernel 侧现状**（`airoha_eth.c` / `airoha_ppe.c`）：
- `airoha_whnat_supported(eth)` = `airoha_is(eth, 751221,751627,7528,7523)` → 7523 **算 supported**（会注册 qdma/ppe）。
- `airoha_whnat_active()` = `whnat_ppe && !atomic_read(&ppe->whnat.wed_users)` → **只有 `wed_enable=0` 才 active**（WED attach 后 false）。
- `airoha_whnat_register_tx(dev, tx_fn, priv)` / `unregister`：按 vif 下标槽表（`AIROHA_WHNAT_VIFS=16`）注册**每 vif 的批量直发函数**；当前 **只有 mt7615** 注册（`mt7615/main.c:254`，`!wed_active && type==AP`）。
- FOE 产出：`airoha_foe_entry_prepare()` 里 `wifi_idx = airoha_whnat_active() ? airoha_whnat_vif_index(eth->ppe, netdev) : -1`；
  - **V1**（7512x/7528，`airoha_ppe.c:1834`）：`PSE_PORT=CDM1(0)`、`l2[0] = ETYPE=AIROHA_WHNAT_ETYPE(0x5678) | VLAN1=wifi_idx`、`ib1 |= VLAN_TAG | VLAN_LAYER=1`（允许 IPv4 3T/5T 等；仅 vlan_push/IPv6_5T 被拒）。
  - **V2**（`airoha_ppe.c:1987`）：`if (airoha_is(eth, 7523) || data->vlan.num || data->pppoe.num || type != PPE_PKT_TYPE_IPV4_HNAPT) return -EOPNOTSUPP;` → **7523 被显式拒绝，且只允许 IPv4_HNAPT（不接受 BRIDGE）**。放行后的编码（EN7580 实测）：`val=GENMASK(23,12)`（关 meter/account，PSE_PORT 字段=0=CDM1）、`wlan_etype=0x5678`、`ib1 |= VPM=1 | VLAN_LAYER=1`；`wlan_done` 里 `l2->vlan1=wifi_idx`、`l2->etype=0x5678`。
- CPU 收包（`airoha_eth.c:2632`，7523 RX 路径）：`airoha_whnat_active()` 时 `skb_push(ETH_HLEN)` 调 `airoha_whnat_rx(skb, napi, qdma_id, sport, reason, hash, NULL)`；返回 true 即消费。
- `airoha_whnat_rx()`（`airoha_ppe.c:5325`）：
  - `bound = (reason == CRSN_22 /*0x16 "hit bind and force route to CPU"*/)`；bound 时要求 `skb` 头 12B 后的 ethertype ∈ {0x8100, 0x5678}，`idx = VID(skb+14) & 0xfff < 16`；**7523 要求 `qdma_id==0`**。
  - 去 tag（4B memmove+pull）、`skb->dev = vifs[idx]`；`atomic_inc(downstream)`；`batch ? 入队 : dev_queue_xmit(skb)`。
  - 非 bound（`reason!=CRSN_22`，即"CPU 发出的 whnat 返回帧/上行"）：要求 `qdma_id==0 && sport==0(CDM1) && proto==0x8100`；去 tag → 学习（`airoha_ppe_check_skb`/`check_skb_reason`）→ `napi_gro_receive`（返回给协议栈/上行路径）。
- **关键**：`batch` 只有在 `airoha_shared_irq(eth)`（= 751221/751627/7528）且 `qdma_id==0` 时创建（`airoha_eth.c:2705`）；**7523 `shared_irq=false` → batch=NULL → bound 帧逐帧 `dev_queue_xmit(skb)`，`tx_fn` 根本不会被调用**（`bat ch_flush` 才调 `tx_fn`）。→ 7523 上要吃到 whnat 的"批量直发"收益，必须：把 non-shared RX NAPI 也做 batch（`airoha_qdma_rx_process` 加 batch 参数，或在 `airoha_whnat_rx` 里用 per-NAPI 队列），并把 `batch_flush` 逻辑接到 7523 的 poll 尾部。
- `airoha_whnat_qdma_xmit()`（`airoha_eth.c:1925`）：CPU 上行方向用（把带 whnat tag 的帧发到 CDM1…）；另有 `airoha_qdma_get_rx_gdm_dev()`（`airoha_eth.c:2138`）：7523 且 `sport==CDM1` 且 whnat active 时把"无 GDM 归属的 whnat 返回帧"归到 GDM1——说明 7523 的 whnat 上行返回路径做过适配（`sport=CDM1`）。
- `airoha_whnat_upstream_early()`：mt76 侧只有 `airoha_offload.h:322` 的 stub（恒 false）→ 无实现（whnat 上行"早收"未启用）。

**mt76 侧现状**：`mt7615_whnat_tx()`（`mt7615/mac.c:1545`，~250 行）就是 (B) 的模板：从 `batch queue` 逐帧出队 → `ieee80211_find_sta(vif, skb->data)` 找 sta → `mt7615_mac_write_txwi` 建 TXWI → 自己拼 DMA 描述符（`mt76_connac_fw_txp` 等）直接写 `mphy->q_tx[MT_TXQ_BE]` → 完成时经 `mt76_tx_complete_skb` 归还；遇多播/PAE/非线性/无 sta 则 `defer` 回退到正常路径。**mt7915 无对应实现**（`mt7915/main.c` 不调 `airoha_whnat_register_tx`，`mt7915/mac.c` 无 whnat_tx）。mt7915（MT7916）TXWI/描述符格式与 mt7615 不同（`mt76_connac`/`mt7915_mac_write_txwi`），移植约 250–350 行 + 调试。

**7523 做 (B) 的必需改动**（4 块）：
1. `airoha_ppe.c` V2 分支：允许 7523 且允许 `PPE_PKT_TYPE_BRIDGE`（`if (type != PPE_PKT_TYPE_IPV4_HNAPT && !(airoha_is(eth,7523) && type==PPE_PKT_TYPE_BRIDGE)) return -EOPNOTSUPP;`，并对 BRIDGE 也走 whnat 编码：`val=GENMASK(23,12)`、`wlan_etype=0x5678`、`ib1|=VPM|VLAN_LAYER=1`、`l2->vlan1=wifi_idx`）。**风险**：7523 的 V2 编码（VLAN tag 是否 0x8100/0x5678、VID=wifi_idx、CRSN 是否 22）是照 7580 推的，硬件未验证；不命中则同样白做。
2. `airoha_eth.c`：非共享 IRQ 的 7523 RX 路径加 batch（或每帧调 `tx_fn`）。
3. `mt7915`：`mt7915_whnat_tx()` + `mt7915_add_interface/remove_interface` 里 `!wed_active && AP` 时 `airoha_whnat_register_tx`。
4. 可选：`airoha_whnat_upstream_early`（上行早收）——不必要。

---

## 3. 共同前提：为什么"绑了却不命中"——证据与根因假设

### 3.1 证据（m3d3 实测 + 本轮重算）

- **L2**（AP 模式 tc flower，3 条 src→tablet 规则）：`x3l2dbg` 显示 `l2 lookup hit=1` → `subflow commit sw=<每次不同>`；同一 MAC 对（host 02:11:…→tablet 02:aa:…）的 commit 槽 `0x385(901)` 与 `0x1395(5013)`；gateway 02:33:…→tablet 落 `0x6b1/0xeb9/0x1ea9`；nas 02:6c:… 落 `0x419` → **同 MAC 对每次 miss 报的槽不同** → 该字段不像"按包的稳定 hash 槽"，更像硬件 miss 时**自动挑选/分配的 UNBIND 槽**（auto-learn）。绑到该槽，下一帧按"真 hash 槽"查 → 永远 miss。
- **L4**（路由模式）：flow 绑在 `0x0e7b`（`00e7b BND IPv4 5T 192.168.1.15:5201→192.168.1.13:37862/44558`，两种 dport 都在 `0x0e7b`）与 `0x347`（不同 src 的流也在 `0x347`）→ 与 L2 同样可疑（不同流落到相同/少数槽 → 不是 5-tuple hash）。
- **软件 hash（`airoha_ppe_foe_get_entry_hash()`）与实际绑定槽全部不符**（本轮用 Python 按函数逐位复算，字段字节序按驱动实际存储：IP/MAC 为 `get_unaligned_be32`/`be32_to_cpu` 后的**主机序整数**；`%pI4h` 也证实是主机序）：
  - L4 flow `192.168.1.15:5201→192.168.1.13:44558`：`hv1=0x1451ae0e hv2=0xc0a8010d hv3=0xc0a8010f` → **sw_hash=0x219c（8604）**；实际绑定槽 `0x0e7b`。
  - L4 flow `111.13.141.211:5222→192.168.1.13:38082`：`hv1=0x146694c2 hv2=0xc0a8010d hv3=0x6f0d8dd3` → sw_hash=`0x1dbd`；实际 `0x0347`。
  - L2 host→tablet（02:11:22:33:44:55→02:aa:bb:cc:dd:ee）：`hv1=0x33445566 hv2=0xddee1122 hv3=0x02aabbcc` → sw_hash=`0x024d`；实际 `0x0385/0x1395`。gateway→tablet：`0x2eaa` vs `0x06b1/0x0eb9/0x1ea9`。nas→tablet：`0x2030` vs `0x0419`。
  - （槽↔hash 换算：7523 `sw = 512 + (raw & 0x3fff)`，`hw_idx = 16384 + (sw-512)`；`hw_to_sw_idx`/`sw_to_hw_idx` 与之一致——已核对 `PPE_DRAM_NUM_ENTRIES=16384`。）
- **结论**：驱动按"硬件上报槽"提交（`airoha_ppe_foe_insert_entry()` 里 `sw_idx` 来自 `check_skb_gem` 的 `hw_to_sw_idx(hash)`），而**硬件查表用的槽是它对包算出的 hash**（≈`airoha_ppe_foe_get_entry_hash`，前提 hash 模式配置正确）。两者不等 → 条目永远待在"没人在那查"的槽。

### 3.2 修复候选（P0 实验）

**P0-a（首选，1–2 行）**：在 `airoha_ppe_foe_insert_entry()`（`airoha_ppe.c:3460` 附近）对 7523 改为**按 `airoha_ppe_foe_get_entry_hash(ppe, &e->data)` 计算目标槽并提交到该槽**（L4 与 L2 都这样；L2 的 `e` 是 `l2_flows` rhashtable 查到的 flow，其 `e->data` 已是完整 BRIDGE 条目；L4 的 `e->data` 在 `vlan_prepare` 后完整）。同时保留 hw-learned 槽逻辑用于对照（可加模块参数/编译开关）并加临时 `pr_info_ratelimited` 打印 `reported=%#x sw_hash=%#x`。
- 风险：若硬件 hash 与软件 hash 因 **hash 模式**不同而不同（见 3.3），则仍不命中；此时已能确定"软件 hash ≠ 硬件 hash"，转 P0-b。
- 验证信号（L4 先测，路由模式）：`ppe/bind` 出现条目且**不再有新的 subflow commit**；rebind 后 `flows` 的 `hash` 稳定；CPU 明显下降（offload 真正生效）；UDP -R 应从 691 上探（若 WED 路径更强）或 TCP 从 480 上升。L2 再测（AP 模式 tc flower）：`x3l2dbg: subflow commit` 在最初几条后**停止**；eth 帧不再进 CPU（`/proc/interrupts` irq36 在 iperf3 -R 时显著下降，从 ~2.9k/s 降到近 0）；ping/iperf 通；吞吐 = WED 路径能力。

**P0-b（若 P0-a 不命中）**：hash 配置 A/B。当前 7523 的 PPE 配置是 `airoha_ppe_hw_init()` 里**照原厂 devmem dump 原样写入**的：
- `REG_PPE_TB_CFG(0) = 0xef403fb4` → 解：SRAM_TABLE_EN=1、DRAM_TABLE_EN=1、SRAM_HASH1_EN=1、**SRAM_HASH0_MODE=0、SRAM_HASH1_MODE=1、DRAM_HASH0_MODE=0**、SRAM entries=7（512）、DRAM entries=4（16384）。而驱动自己的通用分支（`EN7523_PPE_*_MODE/EN`）原本要写 **SRAM_HASH0_MODE=3、SRAM_HASH1_MODE=1、DRAM_HASH0_MODE=3 + 三个 EN=1**，但随后被 vendor 值整条覆盖。
- `REG_PPE_TB_HASH_CFG(0) = 0x31003001`：按 fork 的 `EN7523_PPE_*` 掩码解出来 **mode 全 0、三个 table enable 位全 0**——与"原厂 hw-NAT 能转发"矛盾 → 强烈提示**fork 对 7523 的 `TB_HASH_CFG` 字段布局/掩码或该 dump 的含义不可靠**。
- 实验（每次只改一项，all-in-one 会分不清）：① 只把 `TB_CFG[15:14]`（DRAM_HASH0_MODE）与 `[21:20]`（SRAM_HASH0_MODE）改 3（即 `TB_CFG = (0xef403fb4 & ~0x0030C000) | 0x0030C000`；注意 bit15:14 + bit21:20 → 掩码 0x0030C000）；② 只换 `TB_HASH_CFG`（试 fork 通用值 `0xE0F0C000` 或按"原厂能转发"目标反推）；③ 对 L2 单独的 hash 模式位（若掩码有 L2 专用模式，见 `EN7523_PPE_*` 定义只有 2-bit mode 字段，含义未知，需要 7523 datasheet/SDK 才可定论）。
- 最快做法：不重编内核，用**寄存器写**（`devmem` 不在 rootfs；可临时编一个 10 行小模块 `insmod` 写 `0x1fb50e1c`/`0x1fb50e50`——本会话早前用同法 poke 过 `0x1fb54210` 成功；或重编带 `module_param` 的测试内核）。写 `TB_CFG` 后需重新触发 offload setup（重装 tc 规则/`wifi reload` 不够；需删/加 flowtable 或重启）。

### 3.3 另一条独立线索：`hash` 是否带 hash seed / 是否每帧混入 L3/L4

- 若 L2 帧的 hash 混入了 L3/L4（如 5-tuple）或 VLAN/ingress 信息，则同一 MAC 对的 L2 条目无论绑哪个槽都不会命中（包不同→槽不同）。这能解释"L2 的 miss 槽每次不同"；也解释 L4 槽稳定（对同一 5-tuple 稳定，但不同 dport 同槽说明至少 dport 没进 hash → hash 可能只含 src_ip/src_port/dst_ip 等子集，或含的是硬件自己的字段排列）。
- 这也意味着必须靠 P0-b 的 hash 模式配置把 L2 查表改成"MAC 对 hash"。**在验证 P0-b 前不要写 mt7915 whnat_tx**。

---

## 4. (A) vs (B) 对比与"能否到 900"

| 维度 | (A) L2 FOE → WED | (B) whnat（wed=0） |
|---|---|---|
| 硬件查表/命中前提 | 同（P0 必须解决） | 同（P0 必须解决），且 7523 的 whnat 编码本身未验证 |
| 数据面是否过 CPU | **否**（PPE→WED→WDMA；CPU 只处理 ACK/上行与 txfree） | **是**（每帧 eth RX→whnat_rx→tx_fn 逐帧建 TXWI/描述符→WDMA） |
| 需写的代码 | 0（管线已全在 M3e；仅 P0 的提交槽改动） | kernel 3 处 + mt7915 whnat_tx 250–350 行 + 非共享 IRQ batch 化；调试量大 |
| 天花板 | 未知；若能工作，理论受 WDMA/WED 路径限制（routed UDP 691–697 大概率**不是** offload 证据，见下） | ≈ CPU TX 省 bridge/mac80211 调度：乐观 650–750，难到 900 |
| 风险 | 中（WED L2 发射/txfree 语义未实测） | 高（4 块新代码 + 2 个未验证硬件语义） |

**关于"routed UDP 691–697"**：那轮 `flow_offloading_hw` 开/关 CPU 都是 ~45–85%、且 bind 槽与 sw_hash 不符（§3.1）→ **很可能根本没命中**，691 只是"UDP 无 ACK 负担下的 CPU 转发能力"（对比 TCP 480 是 ACK/路由开销）。因此：(A) 的 WED 真实上限**目前没有任何实测数据**；不要拿 691 当 WED 上限。WED 路径的潜在限制点（代码层）：
- 每 token 缓冲 2KiB → **单帧≤~2KiB，无 A-MSDU 打包**（聚合只能靠固件把同一 STA 的多帧做 A-MPDU；若固件不聚合 → 每帧一个 PPDU，实测 1500B@MCS11 ~40kpps ≈ 480Mbps，正好落在 480–530 区间——**这是 (A) 可能只能到 ~500–700 的直接风险**；需实测 `tx_stats` 的 A-MPDU 长度分布判断）。
- token 4096 个、WED TX ring 每队列 2048 描述符（`MT7915_TX_RING_SIZE`）——不构成 900 瓶颈。
- txfree：WED 下 `MT_WED_Q_TXFREE` 由 `mt7915_mac_tx_free` 处理（每完成帧都要 CPU 收 txfree + 归 skb/token）——CPU 每帧仍有成本（~15–25% 一核量级），不阻塞。
- WED TX 的 `wcid`/token → 站映射是硬件/固件语义，驱动未显式传 wcid（模板 TXWI 无 wcid）；若 WED 不能从 FOE `etype` 取 wcid → 帧会发错/被丢（实测可即知：`tx_stats` 不涨/`wed0/txinfo` 异常）。

---

## 5. 补丁计划（按序，最小步）

**Step 1（P0-a，kernel，~10 行 + 打印）** — `airoha_ppe.c`
```
airoha_ppe_foe_insert_entry():
  7523 L4 分支命中 pending flow e 后：
     sw = airoha_ppe_foe_get_entry_hash(ppe, &e->data);   // 512 + (hash & 0x3fff)
     pr_info_ratelimited("x3foe: sw_hash=%#x reported=%#x\n", sw, sw_idx);
     err = airoha_ppe_foe_commit_entry(ppe, &e->data, sw, rx_wlan);
     if (!err) { hlist_del_init(&e->list); hlist_add_head(&e->list, &ppe->foe_flow[sw]); e->hash = sw; }
  7523 L2 分支：同理用 sw = hash(e->data)；commit_subflow_entry 接受目标槽参数（或先算 sw 再 commit）。
```
验收（路由模式，先 L4）：`ppe/bind`、`flows` 看 hash；重跑 UDP -R / TCP -R：若 offload 生效 → TCP 应显著>533 或 UDP 收 >700；CPU 应明显下降；`x3foe` 日志里 sw_hash 与 reported 稳定不等 → 证明根因。
**Step 2（P0-b，若 Step1 无效）**：hash 配置 A/B（`TB_CFG[21:20]/[15:14]=3`、`TB_HASH_CFG` 候选值），每次只改一项；用 Step1 的打印+绑定位置判断。
**Step 3（P1，(A) 生效后测 WED 发射）**：AP 模式 tc flower L2 → 观察 `ppe/bind` 不再增长、dmesg 无新 subflow commit、irq36 在 iperf3 -R 时从 ~2.9k/s 降到近 0、`tx_stats` MPDU 计数/长度分布（是否 A-MPDU）、吞吐；若 WED 下无流量（tx_stats 不涨）→ 查 `wed0/txinfo`、token/txfree 计数（可临时在 `airoha_wed.c` txfree 处理加计数打印）。
**Step 4（P2，仅当 (A) 被证否且想再榨 CPU 路径）**：mt7915 whnat_tx + V2 whnat 分支放开 7523+BRIDGE + 7523 batch（改动见 §2.2）。预期 ≤700。
**Step 5（兜底）**：保持 M3e（CPU TX 500–640 / 上行 ~600）；或做 CPU 侧微调（已做 RX 合并；可试 RPS/IRQ 分配、txfree 批处理、netdev_budget），但 AP 路径单核瓶颈下最多 ~600–700。

## 6. 测试方法 / 成功判据（汇总）
- **L4（路由模式）**：`x3-mode router --wan-admin` → `iperf3 -c <host> -R`（UDP 956M & TCP）→ 观察：`/sys/kernel/debug/ppe/bind` 条目与 `flows.hash`；`dmesg | grep x3foe`；`/proc/interrupts` irq36；CPU；吞吐。**成功 = offload 命中（无新 commit/无 UNHIT 增量）+ TCP/UDP 吞吐上升 + CPU 下降。**
- **L2（AP 模式）**：tc flower（3 src→tablet, redirect phy1-ap0）→ `iperf3 -R`；成功 = `subflow commit` 停止 + irq36 在传输期间 ≈ 空闲（帧不再进 CPU）+ 吞吐 = WED 上限（对比 M3e 404–570）。
- **回退**：任一步异常 → 重刷 M3e（`out/`，41/41）或 M3d（`out-m3d-20261231/`）；A 槽 `rollback` 随时回原厂。

## 7. 未验证 / 局限（本轮时间盒内）
- WED TX 对 L2B 条目的实际发射（wcid/token→站映射、channel 6+ring 与 WDMA 队列的对应、txfree 归还 token）——代码在，**未实测**。
- `TB_HASH_CFG` 在 7523 上的真实字段布局（fork 掩码解 vendor 值自相矛盾）——需硬件文档或反推实验。
- 原厂 `mt_whnat.ko` 在 L2 桥接上的 FOE 键/hash 模式（闭源；`whnat_vendor_analysis.md` 只到符号/调用层）。
- whnat 的 CRSN_22（reason=0x16）在 7523 上是否由 "PSE_PORT=CDM1 + VLAN_LAYER/VPM" 触发——照 V1 代码推定，未在 7523 硬件验证（V2 分支原被 7523 拒绝）。
