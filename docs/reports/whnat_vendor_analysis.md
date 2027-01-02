# 厂商 WHNAT / MT7916 TX-offload 逆向分析（供 fork 复刻评估）

> 结论先行：原厂 AP 模式 ~900Mbps 下行 = **闭源 `mt_whnat.ko`（WED/WDMA/token 引擎）+ 内建进原厂内核的闭源 `mt7916_ap` WiFi 驱动**共同实现的 WiFi TX offload（`TCSUPPORT_WLAN_MT7916_TXOFFLOAD=y`）。`mt_whnat.ko` 不是完整 WiFi 驱动：它通过 `mt_wlan_hook_register(&hooks)` 挂进厂商 WiFi 驱动，并通过 `ra_sw_nat_hook_tx`（厂商 WiFi 驱动导出的函数指针）登记每站 TX tuple；token/TXWI 模板与 station 映射由闭源 WiFi 驱动提供。fork 的 `airoha_wed.c` 已有 WED/token 引擎（`mtk_wed_tx_buffer_alloc` + `mt7915_wed_init_buf`），缺的是 **mt7915 的 whnat/tx-direct 批量发送路径** 与 **AP 桥接 L2 帧进入该路径的 FOE/绑定**（以及 EN7523 上被 `-EOPNOTSUPP` 关掉的 whnat 下行分支）。
>
> 方法：只读。`arm-openwrt-linux-muslgnueabi-readelf/objdump` 反汇编 `mt_whnat.ko`（未 strip，128 个本地函数）；解压原厂内核 `mtd3.bin`（LZMA @0x219c → 14,610,432B）后 `strings`；读原厂 rootfs 配置与脚本。未改设备。

## 1. 原厂工件清单与关键证据
- **rootfsA/B `/lib/modules/`**：`mt_whnat.ko`（92,252B，未 strip；module description `Register for MTK WIFI-to-Eth Offload Engain`，`vermagic=4.4.115 SMP mod_unload ARMv7 p2v8`）、`hw_nat.ko`（460,364B，厂商硬件 NAT/FOE 引擎，配套）、`sw_rps_for_wifi.ko`（12,592B）；**没有** `mt7916_ap.ko`/`mt7915_ap.ko`（`wifi_init.sh` 里那句 `insmod /lib/modules/mt7916_ap.ko` / `mt_whnat_7916.ko` 是旧型号脚本残留，文件不存在）。
- **`/userfs/profile.cfg`**（编译期功能开关，原厂运行态即按它）：`TCSUPPORT_WLAN_MT7916_BUILD_IN=y`、`TCSUPPORT_WLAN_MT7916_V7623=y`、`TCSUPPORT_WLAN_MT7916_V7670=y`、`TCSUPPORT_WLAN_MT7916D=y`、**`TCSUPPORT_WLAN_MT7916_TXOFFLOAD=y`**（第 144–148 行）→ WiFi 驱动编进内核（BUILD_IN），TX offload 打开。
- **`usr/etc/init.d/rcS_bsp`**：第 54–55 行 `insmod /lib/modules/mt_whnat.ko`（开机早期加载）；第 69/72/74 行 `hw_nat.ko SRAM_FOE_NUM=7` / `FOE_NUM=8|16`。
- **`usr/script/wlan_load.sh` / `fhrom/fhshell/wifi_init.sh`**：`TCSUPPORT_WLAN_MT7916_TXOFFLOAD` 时 `insmod /lib/modules/mt_whnat.ko`；MT7916 时 `insmod mt7916_ap.ko + mt_whnat_7916.ko`（本机固件把驱动内建、只留 `mt_whnat.ko`）。
- **原厂内核 `mtd3.bin`**（LZMA 解压后 14.6MB，4.4.115）字符串证实 WiFi 驱动在内核里：`mt7916_ap`、`mt7916_ap.mac`、`RTMPWHNATCfg`、`WHNAT`、`WHNAT=%d`、`%s: available token:%u, whnat_en:%u`、`glb_var_wed_ring`、`glb_var_wdma_ring`、`glb_var_whnat_fbuf`、`mt_wlan_hook_register`、`mt_wlan_hook_unregister`，以及一整套 `ra_sw_nat_hook_*`（`entry_type`、`foeentry`、`is_entry_valid`、`clean_table`、`clean_entry_by_dst_mac`、`cpu_meter`、`drop_packet`、`tx` …）。

## 2. `mt_whnat.ko` 解剖（符号/地址来自 `.symtab` + 反汇编）
**对外导入（必须由原厂内核/WiFi 驱动提供，符号名即接口）**
`mt_wlan_hook_register` / `mt_wlan_hook_unregister`（注册 hooks 结构，`.data` 中 `.LANCHOR2`，`init_module` @0x11c–0x12c；带 `whnat_handle` 等回调）；`ra_sw_nat_hook_tx`（函数指针全局变量，`wifi_tx_tuple_add` @0x79b4 取值、@0x7b30 `blx r3` 调用）；`glb_var_wed_ring`、`glb_var_wdma_ring`、`glb_var_whnat_fbuf`（厂商 WiFi 驱动/内核导出的 ring/fbuf 全局）；`hc_get_chip_ops`、`hc_get_chip_tx_token_nums`、`hc_get_chip_sw_tx_token_nums`、`hc_get_hif_ctrl`（HAL/token 数量）；`down_qos_chnl`、`__ECNT_HOOK`。

**模块内主要函数（按角色）**
| 角色 | 符号（地址/大小） | 说明 |
|---|---|---|
| 生命周期 | `init_module`(0x0,.init.text 324B)、`cleanup_module`、`whnat_probe/remove`(0x140)、`whnat_driver_init/exit` | init：`wed_num_get()` → 分配 `N×464B`(0x1d0) 的 per-WED 控制块；每块 `wed_slot_map_get()`（读 DTS `pci_slot_map`）→ 写 slot_id；初始化 token 区（+0x1b0/0x1b1 标志）；`whnat_hif_init()`；`mt_wlan_hook_register(&hooks)`；exit 反向 unregister |
| 平台设备 | `of_device_id` 匹配 **`en751221,wed` / `en751221,wed2`**；`whnat_probe` | 资源/寄存器映射、IRQ、`whnat_hal_*` HAL 初始化（PCIe 映射、PDMA mask、HIF） |
| 引擎/中断 | `whnat_handle`(0x340, 3012B)、`whnat_isr_handler`、`whnat_dma_handler`、`whnat_ser_handler` | 主处理循环 + 中断（WED 事件、DMA 完成、错误恢复/自愈 `wed_ser_*`） |
| WED | `wed_init`(0x3188)、`wed_ring_init`(0x2978)、`wed_ring_reset`、`wed_eint_handle`(0x3890)、`wed_token_buf_init`(0x2d34, 1108B)、`wed_slot_map_get`(0x28a4)、`wed_num_get`、`token_info_alloc`/`token_buf_init`/`token_info_init/exit`、`alloc_dma_tx_pkt`/`free_dma_tx_pkt` | WED TX/RX ring + **token buffer**（每站/每 token 的 TX 缓冲/模板）+ slot 映射；`reset_wed_tx_bm/tx_drv/rx_drv` |
| WDMA | `wdma_init`(0x3cc0)、`wdma_ring_init`、`wdma_rx_ring_init`、`wdma_dma_ctrl` | WDMA ring/复位/DMA 控制 |
| HAL | `whnat_hal_io_read/write`、`whnat_hal_wdma_ring_init`、`whnat_hal_wpdma_ring_init`、`whnat_hal_bfm_init`、`whnat_hal_hif_init`、`whnat_hal_pcie_map`、`whnat_hal_pdma_mask_set`、`whnat_hal_hw_reset` | 寄存器级初始化（WED/WDMA/WPDMA/BFM/HIF） |
| WiFi 侧接口 | `wifi_chip_probe/remove/id_get/cap_get`、`wifi_slot_get`、`wifi_whnat_en_get/set`、`wifi_get_hw_ctrl`、`wifi_fbuf_init`、`wifi_dma_cfg_wrapper`、`wifi_hw_tx_allow`、`wifi_tx_tuple_add`(0x7924, 932B)、`wifi_tx_tuple_reset` | 探测/能力（`wifi_cap_get` 168B）、使能开关、**TX tuple 登记**、允许发送判定 |
| 调试/proc | `/proc/whnat/{tx,rx,ctrl,cr,state,trace,cfg}`、`/proc/wed`、`/proc/wdma`；`whnat_dump_*`、`dump_*` | 大量 debug（`echo [0:WED|1:WDMA|2:WIFI] [0:READ|1:WRITE] [ADDR] {VALUE} > cr` 可直写寄存器；`FWI base`/`token_id/token_num` 打印） |

**数据流（据符号/调用与现网表现推断，标注为推断）**
1. 关联/建站：厂商 WiFi 驱动（内建）用 `hc_get_chip_tx_token_nums`/`sw_tx_token_nums` 拿 token 数量；`whnat` 的 `wed_token_buf_init` 为每个 WED 分配 token 缓冲（per-entry 464B 控制块 + token_info）；每站分配 token_id（`token_info_alloc`，`alloc_dma_tx_pkt` 分配 `WIFI` 能直接读的 TX 包缓冲；`whnat` 日志串 `allocate token %d`/`tx free token has no packet` 即此）。
2. 登记 TX tuple：`wifi_tx_tuple_add(entry, tuple, wcid)` 把 (src/dst MAC、slot、wcid…) 写入 whnat entry（`whnat_entry_acquire/search`、`whnat_cr_search`/`whnat_wifi_cr_get` 写 WiFi CR 的 tuple/表），并经 `ra_sw_nat_hook_tx`（厂商 WiFi 驱动提供的 hook）把 tuple 同步给 WiFi 驱动的 TX 侧；返回成功置 `[entry+148]=1`（`wifi_hw_tx_allow` 用）。
3. 下行（LAN→WiFi，900 的关键）：`hw_nat.ko`/`mt_whnat` 在 PPE/hw_nat 里装 FOE 条目并把 LAN 帧交给 WED 引擎；`whnat_handle`/`wed_eint_handle`/`whnat_dma_handler` 把帧从 WED TX ring/BM 送进 WDMA（`glb_var_wdma_ring`）→ MT7916 firmware；每站的 802.11 TXWI/头信息来自 token/TX tuple（`wifi_tx_tuple_add` 写入 WiFi CR 的 tuple 表），**CPU 不逐帧过 mac80211**。
4. 上行（WiFi→LAN）：`wed_eint_handle`/`whnat_dma_handler` 收 WED/WDMA 完成事件，`wifi_dump_skb`/`tx free token` 管理缓冲回收；WiFi RX 侧由厂商驱动 + `ra_sw_nat_hook_*` 家族（entry_type/foeentry/is_entry_valid…）走 PPE。
5. 该路径强依赖闭源 WiFi 驱动的 CR 表布局、token 数量与 `mt_wlan_hook_register` 回调集；`mt_whnat.ko` 单独不可移植（导入 20+ 个厂商私有符号）。

## 3. 与 fork 开源实现对照（缺什么）
| 能力 | 原厂 | fork 现状（`m3-work/src/kernel-git/.../airoha_wed.c`、`airoha_ppe.c`、`m3-work/src/mt76-master/`） |
|---|---|---|
| WED 引擎 + TX BM + token 缓冲 | `mt_whnat.ko`（`wed_ring_init`/`wed_token_buf_init`/`whnat_hal_*`，DT `en751221,wed`） | **已有**：`airoha_wed.c`（EN7523 支持、`mtk_wed_tx_buffer_alloc`、`tx_bm`、`token_start/nbuf`、`wed_eint_handle`、`airoha_whnat_wed_attach/detach`）；mt76 `wed.c` + `mt7915/dma.c`（WED TX ring）+ `mt7915/mac.c:810 mt7915_wed_init_buf`（**每 token 的 TXWI 模板**，对应原厂 token/TXWI 概念） |
| PPE→WED→WDMA 下行（L4/路由） | hw_nat + whnat 写 FOE（`etype` 含 wcid/bss、channel=6+ring、PSE port GDM3） | **已有且实测绑定**：`airoha_pe_foe_entry_prepare`（`airoha_foe_entry_set_wdma`：NBQ=ring、PSE_PORT=GDM3、ch=6+ring、etype=(wcid<<6)|bss）；路由模式 `ppe/bind` 见 `etype=0101/0181 … ib2=00000261 fp=3 nbq=1 ch=7`；实测路由 TCP 367–533、**UDP 接收 691–697Mbps**（发送 956M 丢 28%）、`flow_offloading_hw` 开/关 CPU 均 ~45% |
| AP 桥接 L2 帧进 WED/whnat | hw_nat/whnat 装 L2 FOE（+ `wifi_tx_tuple_add`/CR tuple） | **缺/不通**：tc flower L2 规则可装（`in_hw_count 1`）、驱动 `flows` 见 `BND L2B`，但 EN7523 上 (a) `airoha_ppe_foe_insert_entry` 早退不绑定 → 修后 (b) 子流提交沿用 hw 槽 type=0 → 修后 (c) `BND L2B` 正确但**硬件仍不命中**（同 MAC 对 miss 报不同 hash 槽，commit 落多槽；帧仍走 CPU），实测下行 472–485 无增益（详见 `benchmarks.md §9` 补充、`patches-m3d/airoha_ppe-l2-bind.patch`） |
| CPU 侧批量直发（whnat TX） | `whnat_wlan_tx` + `ra_sw_nat_hook_tx`（厂商 WiFi 驱动内） | **缺**：fork 的 `airoha_whnat_register_tx/unregister_tx`、`whnat_rx`→`tx_direct` 批处理已存在，但只有 **`mt7615`** 注册 `mt7615_whnat_tx`；**mt7915/MT7916 无 `whnat_tx`/未注册**（`mt76/mac80211.c:1577` 的 `airoha_whnat_upstream_early` 仅上行早退钩子） |
| whnat 下行 FOE 分支（CPU 辅助、vif 标签） | 有（`AIROHA_WHNAT_ETYPE`、PSE port CDM1、VLAN=vif idx） | **对 EN7523 被禁**：`airoha_ppe_foe_entry_prepare` 里 `wifi_idx>=0` 分支 `if (airoha_is(eth,7523) || data->vlan.num || … || type != PPE_PKT_TYPE_IPV4_HNAPT) return -EOPNOTSUPP;`（只对非 7523 的 IPv4_HNAPT 开放；L2 BRIDGE 更不行）。且 `airoha_whnat_active()` 要求 `wed_users==0` → 须 `wed_enable=0`（此时无 WED；whnat 走 LAN QDMA ch7 标签帧→CPU→`tx_fn`/`dev_queue_xmit`） |
| 每站 TX tuple/CR 同步 | `wifi_tx_tuple_add`/`whnat_cr_search`/`ra_sw_nat_hook_tx` | 无等价（fork 用 WED token 模板 `mt7915_wed_init_buf` + `dev_fill_forward_path` 的 wcid/bss；无“每站 tuple 表”概念） |

## 4. 结论与建议（按“最可能把 AP 下行推向 900”排序）
1. **（首选，工作量中-大）给 mt7915 增加 whnat 批量 TX + 放开 EN7523 whnat 下行分支**：  
   - mt76：新增 `mt7915_whnat_tx(dev, skb_queue, priv)`（参照 `mt7615/mac.c:1545 mt7615_whnat_tx`，对每帧用 `mt7915_mac_write_txwi` 写 TXWI → 直接入 WDMA TX ring；批量 `skb_queue` 提交）并在 `mt7915/main.c` probe 里 `airoha_whnat_register_tx(dev, mt7915_whnat_tx, priv)`。  
   - 内核：`airoha_ppe_foe_entry_prepare` 的 whnat 分支对 EN7523 开放（去掉 `airoha_is(eth,7523)` 的 `-EOPNOTSUPP`，允许 `PPE_PKT_TYPE_BRIDGE`：`wifi_idx>=0` → `AIROHA_WHNAT_ETYPE` + `vlan1=vif_idx`、PSE port CDM1；回路 `airoha_whnat_rx` 已有 `downstream`/`tx_direct` 计数与 `whnat_batch_flush` → `tx_fn`）。  
   - 运行要求：`wed_enable=0`（whnat active，`wed_users==0`）；L2 流需能“绑定/命中”（目前 EN7523 硬件不命中是最大不确定项——参见 §3 第 3 行；若走 L4 路由则已证能命中）。  
   - 风险：硬件 L2 FOE 命中问题未解 → 唯一稳妥形态是**路由/NAT（L4 HNAPT）**；“AP 桥接 L2 + whnat” 仍要看 L2 FOE 是否可被硬件命中（本轮未解）。  
2. **（中等，仅验证/诊断用）把 fork 的 WED L4 路由路径做到 900**：路由模式 UDP 已见 691–697Mbps（28% 丢包上限），TCP 仅 367–533（反向 ACK 未卸载：`flows` 里反方向 `hash=ffff` 未绑定 + `npu_rx=0` 时 WiFi RX 不进 `airoha_ppe_check_skb`）。若做“反向流也绑定（`npu_rx=1` 或 WiFi RX 侧 hook）+ txfree 调优”，路由模式可能上去——但用户要的是 AP 桥接，且之前 `npu_rx=1` 会压垮上行 26–31Mbps（需同时修）。  
3. **（低，不建议）直接搬 `mt_whnat.ko`**：它依赖原厂 WiFi 驱动内建导出的 20+ 私有符号（`mt_wlan_hook_register`、`ra_sw_nat_hook_tx`、`glb_var_*`、`hc_get_chip_*`、`down_qos_chnl`、`__ECNT_HOOK`），4.4 模块无法在 6.18/fork 加载；且闭源 `mt7916_ap` 的 CR/tuple 布局无法在开源 mt76 复现。**“不开源重写就能拿 900”不成立**。  
4. **诚实结论**：900 需要复刻厂商的“闭源 WiFi 驱动 + whnat 引擎”耦合（token/TXWI 模板、每站 tuple/CR、WED 引擎、PPE L2/L4 FOE 命中）；fork 已具备 WED/token 引擎与 L4 路由 FOE，但 **AP 桥接的 L2 FOE 在 EN7523 硬件上不命中（本轮驱动修复后仍如此）** 是最大拦路石；没有它，仅靠改驱动无法让 AP 下行达 900。

## 5. 证据命令
```
readelf -sW x3_rootfsA/lib/modules/mt_whnat.ko        # 128 个本地 FUNC + 导入符号
$TC/arm-openwrt-linux-muslgnueabi-objdump -dr mt_whnat.ko > /tmp/whnat.dis
#   init_module@0x11c: bl mt_wlan_hook_register ; 0x79b4: ldr r5,=ra_sw_nat_hook_tx ; 0x7b30: blx r3
strings mt_whnat.ko | grep -E 'en751221|token|hook|WED|WDMA|pci_slot|desc'
strings /tmp/stkA_vmlinux.bin | grep -E 'mt7916_ap|RTMPWHNAT|glb_var_wed_ring|mt_wlan_hook_register|ra_sw_nat_hook'
grep -nE 'MT7916|TXOFFLOAD' x3_rootfsA/userfs/profile.cfg   # 144-148
```
相关 fork 代码：`kernel-git/drivers/net/ethernet/airoha/{airoha_wed.c,airoha_ppe.c}`、`mt76-master/{wed.c,tx.c,mt7915/{dma.c,mac.c:810,mmio.c,main.c},mt7615/{main.c:254,mac.c:1545}}`、`reports/benchmark.md §9`、`patches-m3d/`。
