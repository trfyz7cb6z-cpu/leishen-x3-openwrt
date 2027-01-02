# M3c WiFi 修复独立对抗审计（audit_m3c_wifi）

- 审计人：audit-m3c-wifi（独立审计，非 M3c 实现者）
- 时间：2026-12-31 10:29–10:53 CST（X3 时钟为 GMT，+8 = CST）
- 范围：M3c WiFi 性能修复（`npu_rx=0` + 原厂 MT7916 EEPROM 4K + 5G ch36 HE160）的**代码/数据/证据/口径/文档/限制**；镜像与刷写本身由 `audit_m3c_image.md`/`audit_m3c_flash.md` 负责（审计时这两份报告尚未出现）。
- 方法：只读检查仓库/产物/原始日志；只读 SSH 到 X3（`ssh -i /tmp/x3_ssh_key … root@192.168.1.13`）；未改设备、未刷/重启、未改任何产物；仅在 `/tmp/audit_m3c/` 留 scratch，并写本报告。
- 审计时设备状态：**M3b rootfs + 测试 overlay**，boot 10:18:43 CST（`logread` 首行 02:18:43 GMT；`/proc/uptime` 1748.94s @ 10:47:58）；overlay `/etc/modules.conf`=`options mt7915e wed_enable=0 npu_rx=0`（mtime 10:18:33）；`/etc/config/wireless` ch36/HE160（mtime 10:12:18）；`/lib/modules/6.18.64/mt7915e.ko` sha `c0fed77f…`（mtime 04:04:41 CST）；`/lib/firmware/mediatek/mt7916_eeprom.bin` sha `3ee61800…`（mtime 03:29:16）；`iw dev`：5G ch36 160MHz center1 5250、txpower 23.00 dBm；2.4G ch9 40MHz、txpower 20.00 dBm；`/etc/config/wireless` sha `2163b992…`（= M3c rootfs 同值）。

## 0. 结论

**GO-with-notes（以 WiFi 修复本身论：无 P0；P1 均为证据/文档口径问题，不是代码阻塞项）。**

- **代码与数据层面成立**：补丁只加 `npu_rx` 参数并门控 5 个入口；M3c 模块与 M3b/原 01:22 构建产物逐函数对比，只有 `mt7915_npu_active/stop/start/ba/sta_clear` 5 个函数变化，其余 `.text` 字节完全一致；反汇编确认门控读取 `npu_rx_enabled`（默认 0）；`npu_rx=0` 时 `dma.c` 走 mt76 自有的 RX ring（wed=1 时是 WED RX ring，wed=0 时是普通 DMA RX），RX IRQ 不被屏蔽；`npu_init` 仍跑（probe/NPU fw/PPE 前提不变），NPU RX 队列不启动（debugfs `started: 0`、interrupts/descriptors/packets 全 0、IRQ 45/46 计数 0、无 oops、AP 正常收发）。
- **原厂 EEPROM 保留是正确/可辩护的**（同机同芯片、chip id 0x7916、5G 3T3R 2SS 配置正确、MAC 由 uci 固定 :30/:38、CN 域不变、信号/吞吐实测改善）；但文档对"为什么"的描述有多处失实/高估（见 P1-3），必须改写。
- **核心测量结论方向可信**：修前上行 26–31 Mbps 与修后 273–458 Mbps（客户端计时；server 端稳态 376–634 Mbps）量级差异巨大，不可能是噪声；`npu_rx=0` 是充分修复；下行 ~477–555 为 AP 桥接 CPU 发送上限、原厂 900 靠 `mt_whnat` L2 桥接 offload（stock 侧 `lsmod` 有 `mt_whnat`，/tmp/stock2.txt）——这些结论我认可。
- **但不能按现状交付文档**：A/B 配置归属与声称区间和原始日志/设备 mtime 对不上（P1-1）；"当前运行 = M3c"不实（P1-2）；EEPROM 叙述错误（P1-3）；`iPhone 80MHz-only` 与"平板修前也 26–31"缺证据（P1-4）；M3c 镜像未刷、烘入的 `wed_enable=1` 状态只有 overlay 级证据（P1-2/P1-1）。
- 修复本身建议**保留**（`npu_rx=0` 默认 + 原厂 4K + ch36 HE160），并按 §7 的 post-flash 清单补验证。

## 1. 代码正确性（npu.c 门控 + dma.c/WED 路径）

### 1.1 补丁内容（与 /tmp/npu.c.orig diff）
`x3-owrt/patches-m3/wifi-cal/mt76-npu-rx-module-param.patch`（1,570 B；源 `m3-work/src/mt76-master/mt7915/npu.c`，sha `ef8367fc…`，orig sha `3fae36e6…`）恰为 6 处：
1. `static bool npu_rx_enabled; module_param_named(npu_rx, npu_rx_enabled, bool, 0644); MODULE_PARM_DESC(...)`（默认 false）；
2. `mt7915_npu_active()` → `npu_rx_enabled && !!dev->npu`；
3. `mt7915_npu_stop()` 在 `if (!priv) return 0;` 后加 `if (!npu_rx_enabled) return 0;`；
4. `mt7915_npu_start()` 同位置加早退；
5. `mt7915_npu_ba()` → `if (!npu_rx_enabled || !dev->npu) return 0;`；
6. `mt7915_npu_sta_clear()` → 同样加门控。
没有其它改动；无白名单/越界/异常处理变化。

### 1.2 门控完整性（调用点逐一核对）
- `dma.c:262` `mt7915_dma_start()`：先 `mt7915_npu_start()`（早退 0）；WED 分支里 `if (mt7915_npu_active(dev)) wed_irq_mask &= ~(MT_INT_RX(MAIN)|MT_INT_RX(BAND1))`——`npu_rx=0` 时**不再**从 WED mask 去掉 RX；非 WED 分支 `if (mt7915_npu_active(dev)) irq_mask &= ~(...)`——`npu_rx=0` 时 RX IRQ 保持使能。正确。
- `dma.c:457` `mt7915_npu_init()` 无条件调用（保留）：初始化仍做 `airoha_npu_get/airoha_ppe_get_dev`、读队列 base/count（应 0）、分配 BA 池 2MB、2×512×4K 缓冲 + desc、`netif_napi_add`、`request_irq(..., IRQF_SHARED, "mt7915-npu-rx")`、`airoha_npu_wlan_disable_irq`、`init_reserved_memory`、HWNAT_INIT=1、IS_FORCE_TO_CPU=0、PCIE_PORT_TYPE、DRIVER_MODEL、DRAM_BA_NODE_ADDR；打印 `NPU RX: model 3, port 0, open-network PPE ingress`。
- `dma.c:556/602`（RX ring）：`mt7915_npu_active()` 为假 → 走 `mt76_queue_alloc`（普通/WED RX ring），不走 `mt7915_npu_rx_ring()`。
  - **重要细节**：`wed_enable=1` 时 `q_rx[MAIN/BAND1].flags` 在 `npu_active` 判断**之前**已被设为 `MT_WED_Q_RX(...)`（dma.c:549-553/596-599），所以 M3c 烘入的 `wed=1+npu_rx=0` 实际是 **WED RX ring**（`mt76_dma_dequeue` 的 WED token 分支；`wed_irq_mask` 含 RX 位、`mtk_wed_device_start`）；`wed=0+npu_rx=0` 才是普通 mt76 DMA RX。两者都经 `mt76_dma_rx_poll`/`mt7915_mac_fill_rx`，均正常（实测见 §3）。文档说"normal mt76 RX path"/"allocates normal mt76 RX rings"基本正确但不够精确，建议写成"mt76 自有 RX（wed=1 时 WED RX ring，wed=0 时普通 DMA RX）"。
- `dma.c:643` `mt7915_dma_reset()`：只有 `npu_active` 才走 `npu_stop + -EOPNOTSUPP`；`npu_rx=0` 走正常 reset 路径（`mtk_wed_device_dma_reset` 等）——即 M3c 下 reset/恢复逻辑恢复为正常 mt76 行为；M3b（npu_rx=1）的 reset 会返回 EOPNOTSUPP。
- `dma.c:704`/`pci.c:201` `mt7915_npu_cleanup()`：`npu_rx=0` 时 `stop` 早退 0，`retain=false`，随后释放 irq/napi/desc/buf/netdev/BA 池、`airoha_npu_put`/`airoha_ppe_put_dev`、`kfree`、`dev->npu=NULL`——卸载/remove 干净。
- `main.c:423-440`（SET_KEY）：`sta` 路径走 `npu_sta_clear`（门控返回 0）；`!sta && npu_active` 的 peer 清理分支在 `npu_rx=0` 时跳过，走正常 key 安装。`main.c:793/931/1903`、`main.c:1017/1027`（BA）均经门控。`mac.c:1087` 仅当 `npu_active && q==MT_RXQ_NPU*` 才调 `npu_rx_status`；`npu_rx=0` 时 q 不可能是 NPU 队列，正常填 rx status。
- `mt7915.h:654` `mt7915_wtbl_size()`：`npu_active ? 256 : MT7916_WTBL_SIZE`。`npu_rx` 在加载时即固定（modules.conf），wcid 表大小与运行期一致 → 无问题；但**运行期翻转**会不一致（见 P2-1）。
- `npu.h` 无 CONFIG 变化；`CONFIG_MT7915_NPU` 仍开（`npu_init` 保留是 probe 前提，文档表述正确）。

### 1.3 残留风险核查（init 仍跑、RX 未起是否安全）
- **NPU 侧不会 DMA 到未启动的环**：`npu_start` 未执行 → 队列 base/count 保持 0、`WLAN_FUNC_SET_WAIT_NPU_INIT_DONE` 未发、`airoha_npu_wlan_enable_irq` 未调、IRQ 保持 mask（init 里 `disable_irq`）。设备证据：`/sys/kernel/debug/ieee80211/phy{0,1}/mt76/npu_rx` = `model: 3 / port: 0 / started: 0 / direct: 1`、band0/band1 `interrupts=0 descriptors=0 packets=0 napi_polls=0`；`/proc/interrupts` 45/46（GICv3 150/151，专用 `wlan0/wlan1` 线，非共享外设）计数 0；`airoha-npu-mbox` 44 计数 0（走轮询/其它路径，正常）；dmesg `oops|BUG:|WARNING:|Call Trace|NULL pointer|soft lockup|hung task` 计数 **0**。
- 但仍有资源常驻：2MB BA 池 + 2×2MB RX 缓冲 + 2×12KB desc + 2 个 NAPI 实例 + 2 条 IRQ（未使能）常驻；`HWNAT_INIT=1`/`force_to_cpu=0`/`DRIVER_MODEL` 仍发给 NPU 固件。**未发现**这些导致 AP/桥接异常；但"NPU 处于 HWNAT 初始化而 RX 队列从未启动"是 M3c 的新状态组合，**没有路由模式/PPE 实测**（路由场景 HWNAT/PPE 是否仍工作未验证；文档已声明路由模式未测，但没把"npu_rx=0 下路由 PPE 尚未验证"单列——建议加一句）。
- `mt7915_npu_irq` 若因任何原因触发：读 NPU 状态、`status & BIT(16+band)` 为 0 返回 `IRQ_NONE`；wlan 线专用且已 mask，安全。
- **未测组合**：`wed=0 + npu_rx=1`（控制变量缺失）；`wed=1 + npu_rx=0` 的 reset/恢复路径；`npu_rx` 运行期切换（不支持，见 P2-1）。

### 1.4 构建来源与模块内容
- 产物：`m3-work/mt7915e.npuroff.ko` = `x3-owrt/bench/_mt7915e.npuroff.ko` = `m3-work/m3c/mt7915e.npuroff.ko` = `m3c-rootfs`/`out` rootfs 内模块：**1,140,796 B，sha256 `c0fed77f57a6111342bfa4ddf8c3a9f99ae0bef14ce31a4eba84ae452a502984`**；`file`：ELF 32-bit ARM relocatable，**with debug_info, not stripped**；`modinfo`：`vermagic 6.18.64 SMP mod_unload ARMv7 p2v8`、`depends mt76-connac-lib,mt76,mac80211,cfg80211`、`parm: npu_rx:bool`（另有 coredump/wed/sr/6ghz）；`.modinfo` 有 `parmtype=npu_rx:bool`（无 `parm=`/`parm_desc=` 行；与模块内既有 `wed_enable` 等参数同一风格，`modinfo` 仍显示 `parm: npu_rx:bool`；`MODULE_PARM_DESC` 文本未落到 `.modinfo`，不影响加载/参数生效）；符号 `__param_npu_rx`（`__param` 0x50 处 20B）、`__param_str_npu_rx`、`npu_rx_enabled`（`.bss` 1B，默认 0）；`.modinfo` 未被截断。
- **与 M3b/原构建的关系（强证据）**：
  - M3b 出厂 rootfs 内模块 183,264 B sha `3b942ab5…`；`m3-work/openwrt/build_dir/.../root-airoha` 内同 sha；`m3-work/openwrt/staging_dir/.../root-airoha` 内 1,139,912 B sha `e0c727d9…`（01:22:57 构建）。
  - 提取 `.text` 逐字节：**M3b(183KB) 与 staging 1.14MB 完全相同（0 字节差异）** → M3b 出厂模块就是 01:22 构建的"去 debug"副本。
  - M3c vs M3b：`.text` 差异仅从偏移 0x180d0 起到末尾（npu 区）；函数大小变化恰为：`mt7915_npu_active` 20→44、`mt7915_npu_stop` 276→292、`mt7915_npu_start` 464→496、`mt7915_npu_ba` 172→192、`mt7915_npu_sta_clear` 48→84；其余 240 个函数大小不变；`.rodata` 0x30e0→0x30e7、`.modinfo` 0x199→0x1ae、`__param` 0x50→0x64（与新增参数/字符串一致）；`.text` 以外的其它 `.o` 未被重编。
  - 反汇编确认：`mt7915_npu_active` 先 `ldrb` 读 `.LANCHOR0`（= `npu_rx_enabled`），0 则返回 0，否则再判 `dev->npu`；`npu_stop/start/ba/sta_clear` 均在入口判 `npu_rx_enabled` 后早退返回 0。
  - 构建方式：**非干净重编**——用保存的 `mt7915/.npu.o.cmd` 完整 gcc 命令重编 `npu.o`（在 `unshare -rm` + `/tmp/m3` bind 下；`/tmp/m3` 已清空），再用 `ld -r` 重链 `mt7915e.o`/`mt7915e.ko`（`@mt7915e.mod`；`mt7915e.mod.o`/`.module-common.o` 复用）。`/tmp/mt76_build1.log`、`/tmp/mt76_build2.log` 记录两次 `make package/kernel/mt76/compile` 均因 `/tmp/m3/openwrt/dl` 缓存丢失/下载 503 失败（build2 1,053,901 B 日志，最终 `Error 2`）。`m3_port_notes §10.2` 已如实记录"未重跑 OpenWrt 构建/干净可复现需恢复 dl 缓存"，`wifi-cal/README` 也写了"replaying saved kbuild .cmd ... then relinking"。
  - 结论：**二进制与补丁源码一致**（npu.o 由补丁源码编译；其余对象来自 01:22 M3b 同源构建），来源可审计；但**完整可复现构建未做**（P2-2）。M3c 模块未 strip（1.14MB，含 debug_info；M3b 为 183KB 去 debug）→ squashfs +260KB；rootfs 5,727,982 ≤ 6,999,860（0x6fff34）余 1,611,846，仍安全。

## 2. EEPROM（原厂 4K）审计

### 2.1 mt76 语义（`m3-work/src/mt76-master/mt7915/eeprom.c`、`eeprom.h`）
- `MT7916_EEPROM_SIZE = 4096`；`mt7915_eeprom_load_default()`：`request_firmware("mediatek/mt7916_eeprom.bin")` → 要求 `fw->size >= 4096` → `memcpy(eeprom, fw->data, 4096)` → `flash_mode=true`。文件后 16K 即使存在也不会被读。
- `mt7915_eeprom_init()`：先 `mt7915_eeprom_load()`（无 nvmem/efuse 时失败 -EINVAL）→ `dev_warn("eeprom load fail, use default bin")` → 默认文件；`mt7915_check_eeprom()` 校验首 2 字节=0x7916；`load_precal()` 仅当 `eeprom[0x19a]` 非 0 才读 mtd/nvmem；`parse_hw_cap`；`memcpy(mphy.macaddr, eeprom+0x4)` → `mt76_eeprom_override`。
- **`eeprom load fail, use default bin` 是预期日志**（无 efuse/nvmem 路径），设备 dmesg 仍有该行且 EEPROM 生效（`txpower_sku` 非空、信号/功率变化）——文档说法正确。

### 2.2 数据与来源
- `patches-m3/wifi-cal/RT30xxEEPROM_5.stock.bin` = `/fhdata/wlan/RT30xxEEPROM_5.bin`（20,480 B；sha `7c58d93a…`；md5 `d64a3a4e…`；`/tmp/stockcal` 提取，`cmp` 确认一致）；`RT30xxEEPROM_5.etc-20k.bin` = `/etc/RT30xxEEPROM_5.bin`（sha `8f1386c4…`）。
- `mt7916_eeprom.stock-4k.bin`（4,096 B；sha `3ee6180009153fa6a9e2193e771b2ea48d4a1fa6711ddc35e07132c5e9669e52`；md5 `606fa754…`）= `head -c 4096` of `/fhdata` 版；设备 `/lib/firmware/mediatek/mt7916_eeprom.bin` sha 同值；M3c rootfs 同值；M3b 通用版 sha `3ed7ca6b…`。✅ 文档中 sha/md5 均对。
- l1profile（/tmp/stock4.txt）：`INDEX0=MT7916`、`INDEX0_EEPROM_offset=0x0`、`INDEX0_EEPROM_size=0x5000`、`INDEX0_EEPROM_name=RT30xxEEPROM_5.bin`；stock `/fhdata/wlan/RT30xxEEPROM_5.bin` 20,480 B。✅ "20K 取前 4K"有据：0x5000 是 stock 驱动用；mt76 只认 0x1000（`__MT_EE_MAX_V2=0x1000`），precal 在 0x1010 之外且 `DO_PRE_CAL_V2=0`（两份文件该字节均 0）→ **16K 的 precal/DPD/cal 数据 mt76 不使用**（非完整"原厂校准"）。
- 4K 合法性：首 2 字节 `16 79`=0x7916 → `check_eeprom` 通过；`WIFI_CONF`/功放表/rate-delta/MAC 全在首 4K。

### 2.3 关键新发现：原厂 4K 还修正了 5G 链路数（2 链 → 3 链）
- stock `WIFI_CONF`（0x190..0x197）= `12 5b 48 4c 01 28 00 00`；M3b 通用版 = `12 52 48 48 00 3c 00 3f`。
- `mt7915_eeprom_parse_hw_cap()`：`path = (eeprom[0x190+band] & 0x7)`；`nss = (eeprom[0x192+band] >> 5)`；`chainmask = BIT(path)-1`（band1 再 `<< chainshift`）。
  - 2.4G：`0x12` → path=2；stream=2 → 2 链/2SS（stock 与通用相同）。
  - 5G：stock `0x5b` → **path=3**；通用 `0x52` → **path=2**；stream 均为 2 → **通用版只配了 2 链，原厂 4K 配 3 链**。
  - 设备实测：`iw phy1 info` = `Available Antennas: TX 0x3 RX 0x3`、`Configured Antennas: TX 0x1c RX 0x1c`（=0x7<<2）；5G 每客户端 signal 有 **3 个 per-chain 值**（如 `-25 [-33, -27, -30] dBm`），2.4G 为 2 个（`-33 [-40, -34] dBm`）。
- 规格核对：MediaTek Filogic 630（MT7916）= **2.4G 2x2 2SS + 5G 3x3 2SS**（第三天线用于 zero-wait DFS/MRC）；`AW7916-NPD` 模块同为 G-band 2T2R + A-band 2T3R 2SS。→ **stock EEPROM 的 5G 3 链才是硬件正确配置**，通用 EEPROM 的 2 链是欠配；`m3-work/.../kun` 无需；stock `var_apcfg_5` 的 `HT_TxStream=2/HT_RxStream=2` 是 2SS 流数，不矛盾。
- 因此"信号 -60→-35/现 -25~-33 dBm"**不只是功放表**，还包含 5G 第三接收链（MRC/第三天线）+ 链路数修正。文档目前完全没写这一点，且把"通用 EEPROM 无功放表"当原因——**需改写**（P1-3）。这是保留原厂 EEPROM 的最强技术理由。

### 2.4 "功放表为空"、"5G 最高 46≈23 dBm"、"/etc=pre-MAC-patch" 三处不实
- **通用 EEPROM 不是"功放表为空"**：`TX0_POWER_2G_V2@0x441 = 2b2b2b2b`、`TX0_POWER_5G_V2@0x445 = 2b×20`（0x2b=43→21.5 dBm 平坦表）；`RATE_DELTA_2G_V2=0xc8`（+8）、`5G=0xc6`（+6）；仅 3553/4096 字节为 0。它是通用默认表，不是空表。真正的差异是：**5G 2 链 vs 3 链**、`WIFI_CONF`（含 TSSI 位 `0x197`: stock 0x00 vs 通用 0x3f）、stock 2.4G 逐链 `24 24 27 28`、5G `26×20`（38→19 dBm，rate-delta 后 46→23 dBm）、通用 2G/5G 均 `2b`（+delta 后 51/49→25.5/24.5 dBm）。旧 M3b 实际功率不一定更低（e2p 上限甚至更高），信号差更可能是 2 链 + TSSI/配置差异；**"功放表为空"没有依据**。
- **`txpower_sku` 现测（ch36 HE160，stock 4K）**：2.4G TMAC 主体 34（17 dBm；HE RU26–484 的 mcs10/11=32），bbp 34；5G TMAC 低速率 37（18.5 dBm），VHT/HE 高速率 36/34/32（18/17/16 dBm），HE_RU2x996 mcs10/11 = 28（14 dBm），bbp 37。`iw dev` 5G txpower **23.00 dBm**（=e2p 上限 46=38+8，经 `mt76_get_txpower` 加 path-delta 12 后 `DIV_ROUND_UP((46-12)+12,2)` 等换算；`iw` 的 23 dBm 是 e2p/reg 上限，不是 TMAC 表值）。→ 文档"txpower_sku 显示真实功放表（5G 最高 46≈23 dBm TMAC、2.4G 34≈17 dBm）"**把 `iw dev`/e2p 的 46 写成了 `txpower_sku` 的 5G 值**；实测 5G TMAC 最高 37（18.5 dBm）。2.4G 34≈17 dBm 与实测一致。**需按实测改写**（建议写"`txpower_sku` 显示非零真实表：2.4G 34≈17 dBm；5G 37≈18.5 dBm（高 MCS 32/28）@ch36 HE160；`iw dev` 报 23 dBm（e2p 上限 46）"）。
- **`/etc` 版不是"pre-MAC-patch copy"**：两份 20K 差 53 字节；逐字段核对：`CHIP_ID`、`MAC(0x4)=020C43266000`、`MAC2`、`WIFI_CONF`、`DO_PRE_CAL_V2`、`RATE_DELTA_2G/5G_V2`、`TX0_POWER_2G/5G_V2`（mt76 实际读取的全部字段）**完全相同**；53 字节差异位于 `0x31/0x35/0x3d`、`0xc8-0xcf`、`0x24c-0x250`、`0x259`、`0x465`（6G 功放首字节，6G 未启用）、`0x495-0x4be`、`0x991/0x995/0x999/0x9a8/0x9aa`（`ADIE_FT_VERSION@0x9a0` 本身相同，mt76 也不读该字段）。→ 两者对 mt76 **行为等价**；选 `/fhdata` 版没问题，但理由应写"mt76 使用的字段两份一致；差异在未用/6G 区"，而非"pre-MAC-patch"。另：stock 到底加载 `/fhdata` 还是 `/etc` 未从 stock 脚本证实（`/tmp/stock*.txt` 未抓到 `wifi_init.sh`/`wlan_load.sh` 内容）——但因 mt76 字段等价，**不影响结论**。

### 2.5 MAC / 国家 / 保留 vs 回退
- EEPROM 内 MAC = `02:0c:43:26:60:00`（MTK 默认 OUI，两份相同），非设备 BSSID；设备 BSSID 仍由 `/etc/config/wireless` 的 `macaddr` 固定：`iw dev` `f0:11:22:33:44:60`/`:38` ✅；`/sys/class/ieee80211/phy0|1/macaddress` = `02:0c:43:26:60:00` / `02:0c:43:26:61:00`（phy 永久地址来自 EEPROM/派生，**不是** BSSID；AP-only 无影响，但文档"MAC 保持来自 /etc/config/wireless"应限定为 BSSID）。
- 国家：`iw reg get` = `country CN: DFS-FCC`；`option country 'CN'` 未被 EEPROM 改动；5G txpower 23 dBm 符合 CN 5150–5250 限值；无 6G（`enable_6ghz` 默认 0，CN 无 6G）。
- 结论：**保留原厂 4K 是正确的**（比通用版更贴合本机硬件：3T3R+真实功率表）；单独换 EEPROM 不修上行（修前仍 26.8–31），与 `npu_rx` 正交；文档应保留"保留作 RF 校准/链路配置"，并补 3 链说明与上述措辞修正。

## 3. 测量有效性（原始日志 vs 声称）

### 3.1 原始数据（主机 `/tmp/wifi_local_bench.log` 第二段；客户端=平板 .143=02:aa:bb:cc:dd:ee）
| 时间(CST) | 经主机 down/up（客户端计时 Mbps） | server 稳态 down / up | 当时 5G 配置（设备证据） |
|---|---|---|---|
| 10:08:44 | **555.2 / 387.5** | 67.3 MiB/s=538 / 75.5=634 | 80MHz ch153（`/etc/config/wireless` mtime 10:12:18 才改 ch36）；wed **?**（见 §3.2） |
| 10:11:02 | **487.2 / 273.0** | 61.7=494 / 44.8=376 | 80MHz ch153；wed=0（两处来源一致） |
| 10:11:31 | **532.8 / 321.9** | 64.5=541 / 55.8=468 | 同上 |
| 10:14:37 | **527.8 / 351.5** | 63.9=536 / 64.1=538 | 160MHz ch36；wed=1（两处来源一致） |
| 10:15:55 | **477.2 / 364.2** | 58.0=486 / 67.8=569 | 160MHz ch36；**与 10:14 同一次启动 → wed=1**（见 §3.2） |
| 10:16:16 | **535.8 / 378.3** | 64.9=544 / 67.2=564 | 同上 → wed=1 |
| 10:17:26 | **516.4 / 366.9** | 62.5=524 / 69.4=582 | 同上 → wed=1 |
| 10:17:52 | **490.1 / 381.1** | 59.5=499 / 72.8=611 | 同上 → wed=1 |
| 10:21:30 | **492.8 / 338.8** | 59.6=500 / 67.4=565 | 160MHz ch36；**wed=0**（modules.conf mtime 10:18:33；boot 10:18:43） |
直连 X3（`/_wifi_auto.html`；64MB down/48MB up；仅最后一轮原始留存 `/tmp/_wifi_results`）：10:11 323.1/458.2（首次）、490.2/343.6；10:14 465.3/315.7；10:21 **489.7/381.3**（`02:21:45 GMT` 原始）。10:11/10:14 直连值只在 lead 备注（benchmark 表），无原始文件。

### 3.2 配置→轮次映射：benchmark.md 与 lead 摘要互相矛盾，且能推出 10:15–10:17 不是 wed=0
- 设备硬证据：`/etc/config/wireless` mtime **10:12:18**（ch36/HE160 生效于此后启动）；`/etc/modules.conf` mtime **10:18:33**；`logread` boot **10:18:43**（/proc/uptime 反推 10:18:50）；5G 每客户端 `associated at [boottime]: 112.216s` → 5G 就绪需 ~110–112s（与 10:18:43 启动→10:21:30 测试吻合）。
- 因此 10:14:39 → 10:15:55 只有 **76s**；换 wed 需改 modules.conf+重启+5G CAC 110s，不可能在 76s 内完成 → 10:14:39、10:15:55、10:16:16、10:17:26、10:17:52 **同一次启动**；10:14 两处来源都标注 wed=1 → **10:15–10:17 的 4 轮也是 wed=1 160MHz**。
- benchmark.md 把"另 490.1/381.1、516.4/366.9、535.8/378.3"写在"最终配置（M3c）：wed=0（测试态）/M3c 烘入 wed=1"行 → 归属**错误/误导**；它们其实是 wed=1 的证据。反过来，若按 lead 给我的摘要"wed=0: 555.2、532.8、492.8"（10:08 也算 wed=0），则与 benchmark 的 10:08=wed=1 矛盾。10:08 的 wed 状态**无法从现存产物确证**（overlay 只保留最后一次 10:18:33 的 modules.conf；X3 /tmp 与旧 dmesg 在 10:18 重启时清空）。
- 可以确定且对 M3c 关键的是：**wed=1 + npu_rx=0 + 160MHz ch36 至少有 5 轮主机测（527.8/351.5、477.2/364.2、535.8/378.3、516.4/366.9、490.1/381.1）+ 1 轮直连（465.3/315.7）**（若 10:08 也是 wed=1，则再加 80MHz 一轮 555.2/387.5）；wed=0 + npu_rx=0 有 10:11 两轮 80MHz（487.2/273.0、532.8/321.9；直连 490.2/343.6、首轮 323.1/458.2）+ 10:21 一轮 160MHz（492.8/338.8；直连 489.7/381.3）。→ **"wed=1/npu_rx=0 可用"由 5 轮支撑；M3c 烘入组合可信**；但文档表格与摘要必须按此重写，并明确 10:08 的归属待 lead 从会话记录确认。
- 建议：以后每轮测试旁记录 `cat /sys/module/mt7915e/parameters/{wed_enable,npu_rx}` + `iw dev` + 时间，并在日志里写配置标签（本次无）。

### 3.3 声称区间 vs 原始值（存在选择性/过窄）
- 经主机 down 原始：**477.2–555.2**（另 487.2）；声称"下行 ~490–555"（benchmark 结论/说明"经主机 492.8–555.2"）→ 低端 477.2/487.2 被漏；直连 down 原始 465.3–490.2（+首轮 323.1 已披露）→ 说明"本机 489.7–490.2"漏 465.3。建议：`下行 ~465–555（经主机 ~477–555；直连 465–490；首轮 323 为冷启动异常，已注明）`。
- 经主机 up 原始（客户端计时）：**273.0–387.5**；声称"经主机 338.8–387.5"（说明）/"340–460"（结论/验收/RE_X3）→ **273.0 与 321.9 被排除**；直连 up 315.7–458.2 → "340–460" 也不含 315.7。建议：`客户端计时 up：主机 273–388（典型 339–381；首轮/冷启动 273 与 322 为低值）、直连 316–458；server 稳态上行 376–634 Mbps（48MB 短流，客户端计时含 ~0.35–0.48s 固定开销）`。不能写"340–460"或"316–458"而不注明口径；"约 13×"（≈340/26）在 273/31=8.8× 下不成立，建议写"~10–22×（客户端计时 273–388；server 稳态 376–634 vs 修前 24–29）"。
- 80MHz：主机 up 387.5（10:08）、273.0/321.9（10:11）；直连 458.2/343.6 → 说明"80MHz 时 387.5–458"只取首/高值，与"80MHz 无增益"结论无碍，但区间应按全部轮次。
- 修前基线：主机原始只有 iPhone .114（26.8/28.6/24.0，down 499.6/336.1/468.2；10:11 前的 10:08 已是修后）、.63/.153（上 5–28）；**平板 .143 只出现在修后**（第一段日志无 .143）。"修前上行 26–31（iPhone/平板/.63/.153 均如此）"与 M3_acceptance"多设备一致"里"平板修前"**无原始留存**（可能来自当时 X3 `/tmp/_wifi_results`，已随 10:18 重启丢失）；10:11 与 10:14 直连数值同样只有备注。修前 iPhone 直连 25.9（03:48）来自 M3b 记录（/tmp 已清）。
- 跨客户端/跨宽度：修前=iPhone 80MHz ch153/149；修后主测=平板 160MHz ch36（+ 平板 80MHz ch153 两轮）。**无同客户端同信道修前/修后**；无 iPhone 修后；无 2.4G 修后；无互联网 App 修后；无 `wed=0+npu_rx=1` 对照。结论"npu_rx 是上行杀手"的证据结构 = 多设备修前一致慢（iPhone/其它） + 平板修后 80/160 均快 + 10:14–10:17 wed=1 5 轮；**方向可信**，但"对所有客户端/所有场景"是外推；文档已有"未复测 iPhone/2.4G/App"披露，应再补"修前平板/直连部分轮次为当时记录非原始日志"。
- "CPU1 ~92% 单核瓶颈；performance governor、RPS 无改善"：**无任何原始快照**（无 /proc/stat、top、governor 记录）；我无法独立复核。机理（AP 桥接 mt76 发送走 CPU；WED/PPE 只对路由 flowtable）与"下行 80/160MHz 相近、原厂靠 mt_whnat L2 offload"方向合理（stock `lsmod` 有 `mt_whnat`，/tmp/stock2.txt），但 92% 与 governor/RPS 实验应补一次 post-flash 抓取（读 /proc/stat 两次或 top -b -n2），否则改写成"CPU 发送受限（量级判断，未保存逐秒 CPU 快照）"。
- 短流/单流：256MB/48MB 下载、48MB 上传；上行客户端计时含固定开销（server 端 0.64–1.07s vs 客户端 1.04–1.47s）→ 用客户端值偏保守，但区间应统一口径；测试为浏览器 fetch 单流、无 iperf3 平板端；波动 273–388 上/477–555 下（±10–20% 说法合理）。
- "160MHz 无额外下行增益；iPhone 80MHz"：80 vs 160 下行区间重叠（80：487/533/555；160：477–536/490–493）→ 成立（在 CPU 限下）；"iPhone 80MHz-only"不成立/未证（见 §3.4）。
- "M2 也慢"：M2（6.18.54）无 NPU RX/WED，其慢与 `npu_rx` 无关（更可能是通用 EEPROM 2 链 + 80MHz/无 160 + 其它）；M3c 的结论**不能解释 M2**；M2 未同条件复测（文档已说"M2 未同条件复测"）；RE_X3"根因"里不要暗示覆盖 M2；对用户说明"Npu RX 是 M3b 上行问题的原因；M2 未复测，M3c 是当前镜像，M2 已过时"。

### 3.4 客户端身份/能力（与文档不符）
- DHCP/邻居映射：192.168.1.143（平板，测试客户端）= `02:aa:bb:cc:dd:ee`；192.168.1.114（iPhone）= `02:55:66:77:88:99`；192.168.1.63 = `02:66:77:88:99:aa`（VHT80 780/866，M3b 老客户端）。
- 现 5G station：`02:aa`（活动测试平板）HE160 2401.9、-25/-26 dBm、rx 159.8MB/tx 422.7MB；`02:44:55:66:77:88`（**未识别**，只连 IPv6，空闲）HE160 2401.9、-32/-33 dBm；`02:66` VHT80 780/866、-31 dBm。2.4G：`02:88` -33（M3b -66）、`7e:a4` -32、`02:99` -42（M3b -72）。
- **iPhone（02:55）当前未连 5G**（`ip neigh` STALE、不在 station dump）；其 80MHz/1200 链路是 M3b 在 80MHz AP 下的观测（M2 记录 02:55 HE80 864.8），**不能推出"iPhone 是 80MHz-only"**；现有一个未识别的 HE160 客户端 02:44 表明环境中存在 160MHz 客户端。→ 文档"iPhone 是 80MHz 设备/iPhone 80MHz"应改为"iPhone 未在 160MHz 配置下复测；M3b 80MHz 时链路 1200/864.8Mbps"；修后必须用 iPhone 真机复测（本地 + 联通 App）。
- 2.4G 修后信号/上行：未测（仅 station 关联/信号强）；文档已列"未复测"。

## 4. 文档/口径/限制核对（截至 10:52 的版本；全部为 10:30–10:31 更新）

已核对文件：`out/说明.txt`、`out/README-M3.txt`、`reports/benchmark.md §8`、`reports/M3_acceptance.md §14`、`reports/m3_port_notes.md §10`、`RE_X3.md §12.4`、`patches-m3/wifi-cal/README.md`、`patches-m3/README.md`、`reports/flash_plan.md §7.8`。

**正确/值得肯定**：
- 三处 ao 产物哈希/容量/tclinux 与 `out/` 实测一致（KernelB `4c06f0bb…`、RootfsB `49c054fe…`、rootfs `6cce39aa…`、pad `d51d0e34…`/`c5312d9d…`、M3b 备份 `9230446a…`/`46efd506…`/`99037330…`/`68cdc9fe…`）；`out/build/root.squashfs`=M3c=`6cce39aa…`；pack/verify PASS；KernelB 与 M3b 仅 rlen 3 字节（0x55..0x57）变化；M3b 重打包 6/6 SAME。
- M3c rootfs = M3b + 6 文件：eeprom(4K stock)、mt7915e.ko(c0fed77f)、modules.conf(`wed_enable=1 npu_rx=0`)、90-x3-wed(同值)、wireless(radio1 ch36/HE160)、authorized_keys（新 key `x3-m3b`；M3b 为旧 key）；无测试页/无 /tmp 残留；rootfs 末尾 0x5766ee < 0x3000000；余量 1,611,846 ✅。
- 限制披露较完整：AP 下行 CPU 上限/原厂 900=L2 WHNAT/不切路由/路由模式未测不引用 EX530v；5G 160MHz CAC 60s、~110s 就绪；iPhone 80MHz（但见 P1-4）；M2 未复测；未做 iPhone/2.4G/App 修后；UART/STA/hostapd jail 等。`m3_port_notes §10` 对"非干净重编/未重跑 OpenWrt 构建"的披露诚实；`wifi-cal/README` 给出 patch/构建/配置/测量摘要。
- 设备当前实测与文档部分一致：`iw` 160MHz、txpower 23/20、BSSID :30/:38、eeprom sha、ko sha、`eeprom load fail...` 仍打印、`npu_rx` 参数 N、debugfs started 0/packets 0、5G 关联 112.2s、3 链 per-chain RSSI、160MHz 平板 2401.9Mbps。

**必须改（P1）**：
1. **P1-1 A/B 表与区间**：见 §3.2/§3.3。`benchmark.md §8` 的"最终配置 wed=0"行里"另 490.1/381.1、516.4/366.9、535.8/378.3"应移到 wed=1 160MHz 行；10:08 的 wed 状态需 lead 确认（benchmark=wed1，lead 摘要=wed0）；"下行 490–555/上行 340–460/经主机 338.8–387.5"改为含全部轮次并注明客户端计时 vs server 稳态；"约 13×"改"~10–22×"或注明口径；M3_acceptance §14/RE_X3/说明/flash_plan 同步。
2. **P1-2 "当前运行 = M3c"不实 + M3c 镜像未刷**：`说明.txt` 写"当前运行 = M3c"（又写"待刷/已刷以 flash_exec_log 为准"）；`flash_plan` 写"当前设备 = M3b rootfs + 测试 overlay"；`flash_exec_log` 仍是 01:55 版本、无 §9。M3c 镜像的 `wed_enable=1 + npu_rx=0` 只经测试 overlay（10:14–10:17）验证，**未作为镜像启动过**；5G 110s、990/x3-wed、EEPROM、txpower、33/33 需刷后实测。发布/最终答复前：按实际状态改说明（"当前设备 = M3b rootfs + 测试 overlay；M3c 待刷"→刷后改"当前运行 = M3c"并填 §9）；`audit_m3c_image.md`/`audit_m3c_flash.md` 审计时尚不存在（说明里已标"待写/进行中"，最终需确认落地）。
3. **P1-3 EEPROM 叙述**：`说明.txt`/M3_acceptance/RE_X3/wifi-cal README/m3_port_notes 的"通用 EEPROM 功放表为空"→ 改"通用 MTK 默认 4K：2.4G/5G 均 0x2b 平坦表、5G 仅 2 链；原厂 4K：5G 3 链（3T3R 2SS，MT7916 硬件正确配置）+ 逐链真实功率表 + TSSI 位等"；"`txpower_sku` 5G 最高 46≈23dBm"→ 按实测（2.4G 34=17；5G 37=18.5，高 MCS 32/28@ch36 HE160；`iw dev` 23 dBm=e2p 上限 46）；"`/etc` 为 pre-MAC-patch copy"→ 删除/改为"两份 20K 在 mt76 使用的字段完全相同，差异仅在未用/6G 区，选 `/fhdata` 与选 `/etc` 对 mt76 等价；stock 实际加载哪份未证"；"原厂 RF 校准"→ 限定"mt76 只使用前 4K；16K precal/DPD 未使用（DO_PRE_CAL_V2=0）；属功率表+链路/band 配置修正，非完整工厂校准"；"MAC 来自 /etc/config/wireless"→ "BSSID 由 uci 固定；phy 永久地址来自 EEPROM/派生（02:0c:43:26:60:00 / 02:0c:43:26:61:00）"。
4. **P1-4 客户端/基线**："iPhone 是 80MHz 设备"→ 改为未验证（现未连/修后未测；环境存在未识别 HE160 客户端 02:44）；"修前平板也 26–31"→ 补证据或改为"iPhone/其它设备修前 26–31；平板修前仅当时记录（无原始日志）"；明确"无同客户端同信道 before/after"；修后补 iPhone 本地+App、2.4G、互联网下行复测。

**次要（P2）**：
- P2-1 `npu_rx` 为 `0644` 运行时可通过 sysfs 写；`npu_active` 翻转会与启动时 `wtbl_size`、`mt7915_npu_stop` 门控（`!npu_rx_enabled` 直接 return，不释放/不 stop）、WED/NAPI 状态不一致 → **只允许经 modules.conf 加载时设置；不要运行期写 sysfs**；建议文档加警告，或把权限改 `0444`（或 `npu_rx_enabled` 用 `__ro_after_init`/只读参数）。
- P2-2 模块未 strip（1.14MB vs M3b 183KB；+260KB squashfs）；可 `strip --strip-debug` 到 ~183KB 以与 M3b 一致（需重验 sha/加载）；干净复现构建仍需恢复 dl 缓存/hostpkg 重跑 `make package/kernel/mt76/compile`（m3_port_notes 已注）。
- P2-3 CPU 92% / performance / RPS 无原始快照；post-flash 补一次。
- P2-4 OBSS "153→149" 是 M3b ch153/80MHz 旧观测，M3c ch36/HE160 不可能 153→149：`说明.txt`、`M3_acceptance §14`（"或 OBSS 149"）、`flash_plan §7.8`、`wifi-cal/README §3` 应删/改为"ch36–64 块内 OBSS 可能改主信道；153→149 仅适用于旧 ch153/80MHz 测试"；postcheck 只查宽度（80/160）不查信道（已核 x3_flash.py:527），不会误报，但清单会误导。
- P2-5 `README-M3.txt` 说"rootfs 解包展开见 `m3-work/out/rootfs/`（M3b）"——**已核正确**（`diff -rq m3-work/out/rootfs /tmp/audit_m3c/m3b_sq` = 0 差异，wpad sha `f0d076ce…` 与 M3b 一致；`openwrt/build_dir/.../root-airoha` 亦 0 差异，m3_port_notes 说法正确）；但 M3c 的解包树是 `m3-work/m3c-rootfs`（=M3b+6 文件），README 只提 M3b 的 out/rootfs，建议补一句 M3c 树位置（不随 out/ 发布）。`out-m3a/rootfs` 才是 M3a 旧树（wpad `b6679419…`）。
- P2-6 90-x3-wed 只同步 modules.conf，不同步 wireless(ch36/HE160)/EEPROM/ko；若刷 M3c 时旧 overlay 未被清（mtd11 独立），旧 overlay 的 wireless（若仍是 ch153）会遮蔽 rootfs 的 ch36（当前设备 overlay 的 ko/eeprom/wireless 哈希与 M3c rootfs 相同：c0fed77f/3ee61800/2163b992，仅 modules.conf wed=0 不同，会被 90-x3-wed 改写）。`flash_plan` 称"重刷任何镜像都会清 overlay"需 flash 审计确认机制（x3_flash.py 只查 mtd11 存在，未见显式擦除）；若不清，需在刷后校验 overlay 文件哈希/信道。
- P2-7 "npu_rx=0 下路由模式 PPE/HWNAT 未验证"：init 仍发 HWNAT_INIT=1/force-to-cpu=0，但 NPU RX 队列不启动；AP 桥接无影响（实测）；若未来切路由模式，需重验 PPE/WED；文档"保留路由场景能力"是意图，不是已验证事实（M3b 路由 PPE 也未实测）。
- P2-8 "M2 也慢"的归因：M2 无 NPU RX；不要用 npu_rx 解释 M2；M2 未复测（已披露，建议在给用户的答复里明确"本次修复针对 M3b/M3c；M2 未复测"）。
- P2-9 直连 10:11/10:14 结果与修前平板数据无原始留存；建议把 `/tmp/_wifi_results` 每轮追加存档（现在每次覆盖）；X3 `/tmp` 重启清空 → 结论证据应落 `/overlay` 或主机日志。
- P2-10 `wifi-cal/README` 说 `mt7915_npu_init` "still runs (required by mt7915e probe / NPU firmware v8.0.0 / PPE)"——实际 probe 需要的是 `mt7915_npu_init` 成功（NPU/PPE 获取/固件），与 npu_rx 无关；措辞可保留。另 README"`npu_start()/stop()` return 0 early; `ba()/sta_clear()` return 0 early"正确；"dma.c allocates normal mt76 RX rings"见 §1.2 精确化。
- P2-11 `说明.txt` 里"M3c 审核：audit_m3c_image/flash/wifi（待写/进行中→以实际报告为准）"——最终交付前应替换为实际结论（GO/GO-with-notes + 报告路径）。

## 5. 已核实 / 无法核实

**已核实（本审计独立复核）**：
- 补丁=仅 6 处；M3c 模块 `.text` 相对 M3b 仅 5 个 npu 函数变化（大小/位置/反汇编门控）；M3b `.text`==01:22 构建；vermagic 6.18.64；`__param_npu_rx`/`npu_rx_enabled` 默认 0；`modinfo` parm；未 strip + debug_info；sha/大小与文档一致。
- 设备运行态：`wed=0/npu_rx=0`（overlay）、debugfs `started=0/direct=1/packets=0/interrupts=0`、IRQ 45/46=0、无 oops、AP/客户端/160MHz/3 链/5G 关联 112.2s、BSSID :30/:38、`iw reg CN`、eeprom/ko sha、`eeprom load fail` 预期行。
- EEPROM 来源/哈希/4K 合法性/字段对比（stock vs etc 全 mt76 字段相同；stock vs 通用 = 5G 2→3 链 + 功率表 + TSSI 位等）；`txpower_sku` 当前实测（2.4G 34；5G 37/32/28；bbp 37/34）；`iw dev` 23/20 dBm；l1profile 20K/0x5000；stock `mt_whnat` 在 /tmp/stock2.txt。
- 主机原始 log 全部 9 轮（down 477.2–555.2；up 273.0–387.5；server 稳态 486–544 down / 376–634 up）；X3 `/tmp/_wifi_results` 最后一轮 489.7/381.3（02:21:45 GMT）；设备 mtime/boot（wireless 10:12:18、modules.conf 10:18:33、boot 10:18:43）。
- M3c 产物/rootfs 6 文件差异/无测试残留/out/build 同步/M3b 备份哈希/pack+verify PASS/KernelB 仅 rlen 变化；`m3-work/out/rootfs` 与 `m3-work/openwrt/build_dir/root-airoha` 均与 M3b 提取树 0 差异（README-M3 的"M3b 解包树"说法正确）。
- postcheck：`npu_rx=N`、`wed_enable=Y/N`、"NPU RX" in dmesg、5G 宽 80/160、不查信道（x3_flash.py:504-527）。

**无法核实 / 证据缺口**：
- 10:08 那轮（555.2/387.5）与 10:15:55–10:17:52 的 wed 状态：由 mtime/boot/110s 推断为 10:08 不确定、10:15–10:17=wed=1；无当轮参数快照（建议 lead 用会话记录确认 10:08；benchmark 与 lead 摘要需统一）。
- 10:11/10:14 直连数值（323.1/458.2、490.2/343.6、465.3/315.7）只有备注、无原始日志；"修前平板 26–31"无原始留存。
- CPU1 92%、performance governor/RPS 实验：无快照。
- 修后 iPhone 本地/App、2.4G 上行、互联网 App 下行、M2 同条件：未测。
- `wed=0+npu_rx=1` 对照、npu_rx=0 下路由/NAT PPE/WED、reset/恢复路径、运行期参数切换：未测。
- NPU RX 路径内部为何慢（单队列/4K 缓冲/PPE ingress/BA/驱动缺陷）：未诊断；"根因"目前只是 A/B 定位。
- stock 实际加载 `/fhdata` 还是 `/etc` 版 20K：未证（但 mt76 字段等价，不影响）。
- M3c 作为**镜像**的启动/33 项/overlay 是否清/90-x3-wed 行为：未做（flash/image 审计 + 刷后 §9）。
- `audit_m3c_image.md`、`audit_m3c_flash.md`：审计时不存在。

## 6. 对 M3c 的 GO 条件（建议）
1. 刷前：按 P1-1/P1-3/P1-4 改 `benchmark.md §8`、`M3_acceptance §14`、`说明.txt`、`RE_X3 §12.4`、`wifi-cal/README`、`flash_plan §7.8`（A/B 行、区间/口径、EEPROM 3 链/功率表、iPhone、OBSS、当前运行状态）。
2. 刷后（等待 ≥140–150s；5G 关联 ~112s 是正常）在 `flash_exec_log §9` 记录：`wed_enable=Y`、`npu_rx=N`；`npu_rx` debugfs `started 0`；`txpower_sku` 非空且 2.4G≈34/5G max≈37（ch36/160）；`iw dev` ch36/160 或 OBSS 后的实际主信道（不要写 149）；`mt7915e.ko` sha `c0fed77f…`；eeprom md5 `606fa754…`；BSSID :30/:38；`iw phy1` Configured Antennas 0x1c + 3 个 per-chain RSSI（3 链生效证据）；无 oops；`/tmp` 无测试页。
3. 复测并留原始日志：**同客户端** before/after 不可补（M3b 已不在），但可补：平板 160MHz host 下/上 + 直连（每轮记录 `wed_enable/npu_rx` + `iw dev` + 时间并追加存档，勿只存最后一轮）；**iPhone** 本地 + 联通 App；**2.4G** 上行（近场）；互联网 App 下行；同时抓 `/proc/stat` 两次或 `top -b -n2` 证 CPU 瓶颈（替换"92%"）；若要保留"80/160 无增益"结论，各 2–3 轮。
4. 建议把 `npu_rx` 参数改只读/加"仅加载时设置"说明（P2-1）；能干净重编一次最好（P2-2）；strip 可选。
5. 路由模式/WED 未测与 `npu_rx=0` 下 PPE 未验，继续在最终答复中如实声明；不引用 EX530v 数字。

## 7. 关键文件/证据索引
- 补丁：`x3-owrt/patches-m3/wifi-cal/mt76-npu-rx-module-param.patch`；源码 `m3-work/src/mt76-master/mt7915/npu.c`（orig `/tmp/npu.c.orig`）。
- 模块：`m3-work/mt7915e.npuroff.ko`（sha `c0fed77f…`）；对照 M3b 提取 `/tmp/audit_m3c/m3b_sq/...`、原构建 `m3-work/openwrt/staging_dir/.../root-airoha/.../mt7915e.ko`（sha `e0c727d9…`）；脚本 `/tmp/npu_cmd.sh`、日志 `/tmp/mt76_build{1,2}.log`。
- EEPROM：`x3-owrt/patches-m3/wifi-cal/{RT30xxEEPROM_5.stock.bin,RT30xxEEPROM_5.etc-20k.bin,mt7916_eeprom.stock-4k.bin}`；`/tmp/stockcal/*`、`/tmp/stock{2,3,4}.txt`、`/tmp/stock_getcal.py`；M3b 通用版 `/tmp/audit_m3c/m3b_sq/lib/firmware/mediatek/mt7916_eeprom.bin`。
- 测量：`/tmp/wifi_local_bench.log`、`/tmp/wifi_local_bench.py`、X3 `/tmp/_wifi_results`（02:21:45 GMT）、本报告 §3 表。
- 设备：`/tmp/audit_m3c/x3_{state1,state2,state3,txpower,ant,overlay,leases,hashes}.txt`（只读采集）。
- 产物：`x3-owrt/out/{SHA256SUMS.txt,pack.log,verify.log,README-M3.txt,说明.txt}`、`out/build/`、`m3-work/m3c/`、`m3-work/m3c-rootfs/`、`x3-owrt/out-m3b-20261231/`。
- 文档：`x3-owrt/reports/{benchmark.md,M3_acceptance.md,m3_port_notes.md,flash_plan.md,flash_exec_log.md}`、`x3-owrt/RE_X3.md`、`x3-owrt/patches-m3/README.md`。
- 说明：本报告只审计 WiFi 修复；镜像/刷写/回退/overlay 清除机制由 `audit_m3c_image.md`/`audit_m3c_flash.md` 负责；本报告在它们落盘前完成，结论不覆盖其范围。

---

## Round 2 (re-audit) — M3c rebuild #2（2026-12-31 11:05；npu_rx 0444 / claims & attribution 修正 / 新 raw 证据）

- 审计人：audit-m3c-wifi（独立，非实现者）；时间：2026-12-31 10:58–11:05 CST；约束：只读设备/仓库，**未刷机、未重启、未改 `out/` 与设备**；只追加本文件，scratch 在 `/tmp/audit_m3c/`（`r2_*.txt`）。
- 审计时设备状态（11:00–11:02）：**仍是 M3b rootfs + 测试 overlay**（boot 10:18:43 CST，uptime 2481s@11:00 / 2579s@11:02；`wed_enable=N`、`npu_rx=N`、`/lib/modules/.../mt7915e.ko`=旧 `c0fed77f…`、`/etc/dropbear/authorized_keys` 193B=旧+新两把 key、overlay `/etc/config/wireless` ch36/HE160）。→ M3c #2 未刷、未作为镜像启动；`说明.txt` 已如实写"当前包=M3c 待审核/待刷；设备=M3b rootfs+测试 overlay"，round1 的 P1-2 文案已修。
- **结论：GO（WiFi 修复范围，无 P0；仅余 1 项 P1 证据引用 + 若干 P2 精度项）。** 代码/数据/新镜像的 WiFi 内容均复核通过；`wed=1+npu_rx=0`（M3c 烘入）由 10:14–10:17 的 5 轮主机 + 2 轮直连支撑；round1 的 P1-1（归属/区间）、P1-3（EEPROM 叙述）、P1-4（客户端/基线）已实质修正；P2-1（0444）、P2-4（OBSS）、P2-5、P2-6、P2-7、P2-9、P2-10、P2-11 已落实。
- **整体刷机门禁（非 WiFi 范围）**：`audit_m3c_flash.md` 已有 Round 2=**GO**（mtime 11:02:56）；`audit_m3c_image.md` 截至 11:05（本 addendum 落盘时）**仍只有轮1**（mtime 10:51:04；结论 NO-GO、针对 0700 旧构建、引用旧模块 `c0fed77f`/旧哈希；无 Round 2 addendum）。我独立抽检确认轮1 P0（权限 0700）在新 rootfs 已修（见下），但**正式 image 轮2 结论落地前不应刷**（若 image 审计在 11:05 后落盘，以该报告为准；我独立抽检的修复点见 R2-2）；`M3_acceptance §14`"轮2 结论见各报告 addendum；GO 后刷入"在 image 报告更新前只满足 2/3。

### R2-1 新模块 / 补丁（0444）— PASS
- `m3-work/mt7915e.npuroff.ko`（10:52:33；= `m3c-rootfs`/`out` rootfs 内模块）：**1,140,796 B，sha256 `acf62b82d3daf903f4c032a39c48a162516952e0b0f2fe9ce563869dab3dd573`，md5 `a22f9aa3c7cd8f6173b4751f2737319b`**（与 lead 声明一致）；`file`：ARM relocatable，with debug_info，not stripped；`modinfo`：vermagic `6.18.64 SMP mod_unload ARMv7 p2v8`、depends 同 M3b、`parm: npu_rx:bool`；`__param_npu_rx`/`__param_str_npu_rx`/`npu_rx_enabled`（`.bss` 1B，默认 0）均在。
- 与轮1模块（`c0fed77f`）逐字节：**仅 2 处不同**——`__param` 内 `npu_rx` 权限 `a4 01 ff 00`(0644)→`24 01 ff 00`(0444)（偏移 0x5c），以及 20 字节 BuildID（`2b8ebb1c…`→`ced1e35d…`）；`.text`(0x1901c)/`.rodata`(0x30e7)/`.data`(0x1bc)/`.modinfo`(0x1ae)/`.bss`(0x2d) **逐字节相同** → 与已测轮1二进制同一份代码，仅参数变只读。
- 补丁 `patches-m3/wifi-cal/mt76-npu-rx-module-param.patch`：`module_param_named(npu_rx, npu_rx_enabled, bool, 0444)`；其余 5 处门控与轮1完全一致（diff 已核）；`npu.c` mtime 10:52:31，`npu.o`/`mt7915e.ko` 10:52:33。
- 0444 生效语义：`/sys/module/mt7915e/parameters/npu_rx` 对 root 也只读（sysfs 写返回 EACCES）；运行期翻转风险消除（round1 P2-1 关闭）；`npu_rx=1` 只能经 `/etc/modules.conf` 加载时设置。未 strip 为已记录取舍（+~260KB squashfs，余量 1,611,882）。

### R2-2 新产物 / 新 rootfs（权限 P0 修复）— PASS
- 独立复核：`x3_verify_out.py --outdir out` → **RESULT: PASS**；`out` `sha256sum -c` **6/6 OK**、`out/build` **11/11 OK**；`KernelB.bin 278cc2f7…`/pad `8a50f533…`、`RootfsB.bin 5,728,830 5177983c…`/pad `cf281bfd…`、`root.squashfs 5,727,946 e7a19493…`（=`out/build/root.squashfs`）、`tclinux [0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ca]`、RootfsB total `0x576a3e`/off_strings `0x57683c`/data `0x5766ca`；`cmp -l` KernelB vs M3b 仅 1-based 85/86/87 = 0-based **0x54..0x56**（`66 6d 53→ca 66 57`，rlen `0x536d66→0x5766ca`），HDR2 CRC/FIT 不变（`pack.log` 的"0x54..0x56"正确；轮1 的"0x55..0x57"是 off-by-one，已改对）。
- 独立解包 `out/RootfsB.bin` @0xcc（`unsquashfs4`）：内容与 M3b 提取树 **仅 6 文件不同**（wireless/modules.conf/90-x3-wed/authorized_keys/eeprom/ko）；**权限**：目录 `drwxr-xr-x`、普通文件 `-rwxr-xr-x`、`modules.conf`/`eeprom` `-rw-r--r--`、`authorized_keys` `-rw-------`、ko `-rwxr-xr-x`、`/www` 无 `_wifi*`/`_up`/`_log`、`/tmp` 空。→ 轮1 image P0（0700）在新构建**已修**（我独立确认）；`m3c-rootfs` 同样 755/644/600。`authorized_keys`=仅新 key `IN5IDTco… x3-m3b`（88B）= `x3-owrt/keys/x3_ssh_key.pub` = `/tmp/x3_ssh_key` 公钥（`ssh-keygen -y` 比对一致）→ 刷后现 key 可登；当前 overlay 的 193B 双 key 会被清/遮蔽（取决于刷写是否清 overlay，见 R2-6）。
- rootfs 内：`mt7915e.ko`=`acf62b82…`、`mt7916_eeprom.bin`=`3ee61800…`、`modules.conf` 末行 `options mt7915e wed_enable=1 npu_rx=0`、`90-x3-wed` 写同值、`wireless` radio1 ch36/HE160。

### R2-3 `benchmark.md §8` 归属与区间 — 归属已可自洽，区间仍有 3 处小偏差
- **归属复核（用 mtime/boot/时序）**：`/etc/config/wireless` mtime 10:12:18（ch36 生效于此后）；overlay `/etc/modules.conf` mtime 10:18:33；boot 10:18:43（`logread` 首行 02:18:43 GMT）；5G 就绪 ~109.5–112s（当前 boot `associated at [boottime] 112.2s`；audit_m3c_flash 实测 CAC 109.5s）。逐段核对新表：
  - 10:07:46/10:08:44 = `wed=0,npu_rx=0` 80MHz（config ch153→OBSS 实际 ch149；boot ~10:05:5x，5G ready ~10:07:4x）：首轮直连 323.1/458.2、主机 555.2/387.5 —— 与 10:12:18 前仍是 ch153 一致。
  - 10:11:02/31/48 = `wed=1` 80MHz（"10:09 改 wed=1 重启"；boot ~10:09:1x→5G ready ~10:11:00→10:11:02 首测）：487.2/273.0、532.8/321.9、直连 490.2/343.6 —— 时序自洽（首轮 273 低值合理）。
  - 10:14:37–10:17:52 = `wed=1,npu_rx=0`,160MHz ch36 = **M3c 烘入配置**：527.8/351.5、477.2/364.2、535.8/378.3、516.4/366.9、490.1/381.1（5 轮主机）+ 直连 465.3/315.7、499.9/336.9（2 轮）；10:14:39→10:15:55 仅 76s < 换 wed 重启+5G CAC ~110s → 10:14–10:17 同一启动（与 modules.conf 10:18:33 才改 wed=0 一致）；10:17:52 为 RPS=1 试验（down 490.1 无改善，已还原）。
  - 10:21:30/45 = `wed=0,npu_rx=0`,160MHz（10:18:33 改 wed=0；boot 10:18:43；5G ready ~10:20:4x）：492.8/338.8；直连 489.7/381.3（`/tmp/_wifi_results` 原始 02:21:45/46 GMT）。
  → 轮1 的"10:08/10:15–10:17 归属"歧义已解决：**10:08=wed0、10:11=wed1、10:14–10:17=wed1、10:21=wed0**；与轮1 设备 mtime 分析一致。10:08/10:11 的具体 wed 仍只来自 lead 会话记录（无当轮参数快照），但"10:14–10:17=wed=1 160MHz"由 boot/时序强约束，**M3c 烘入组合有 5 主机+2 直连轮次**，结论成立。
- **剩余区间偏差（P2，需改文字）**：原始上行（客户端计时）——`wed=1`：273.0、321.9、343.6、315.7、351.5、364.2、378.3、336.9、366.9、381.1 → **273.0–381.1**（"316–381"排除了 10:11:02 首轮 273）；`wed=0`：458.2、387.5、338.8、381.3 → **338.8–458.2**（"343–458"把 wed=1 的 343.6 混入、漏 338.8）；`npu_rx=0` 总区间 **273–458**（典型 316–458）。出现位置：`benchmark.md` 上行结论 bullet（"wed=1 316–381；wed=0 343–458"）、`M3_acceptance §14`（同句 + 限制"上行本地 316–458"）、`wifi-cal/README §2`（"wed=1: 316-381; wed=0: 343-458"）、`说明.txt`/`RE_X3`/`flash_plan` 的"316–458"（未提首轮 273，但表内已列 273）。建议统一为"`wed=1` 273–381（首轮 273；其余 315.7–381.1；M3c 160MHz 351.5–381.1/直连 315.7–336.9）；`wed=0` 338.8–458.2；`npu_rx=0` 273–458（典型 316–458）"；"10–17×"→"约 9–18×"（458/26≈17.6、273/31≈8.8）。
- 下行：原始 477.2–555.2（主机）、465.3–499.9（直连）、555.2（wed0 80MHz）；`benchmark`"修后 477–555"漏直连 465.3；`说明/M3_acceptance/RE_X3`"AP 模式下行 ~490–550 为上限"与 465.3/477.2 观测不完全一致（"上限 ~555、典型 490–550、最低 465/477"更准确）；`flash_plan` 的"~477–555"OK。建议统一"~465–555（典型 490–550；上限 ~555）"。
- 直连 10:07:46/10:11:48/10:14:53/10:16:32 数值**不在** `reports/raw/m3c_wifi_x3_direct.txt`（该文件仅 02:21:45 末轮 489.7/381.3）；benchmark 把该文件列为"原始日志"但未注明直连仅末轮原始——请补一句"直连 10:07/10:11/10:14/10:16 为当轮记录（X3 `/tmp/_wifi_results` 被覆盖，未留存）"或补存；主机 9 轮原始已完整（`raw/m3c_wifi_host_bench.log` == `/tmp/wifi_local_bench.log`，diff SAME）。
- 10:07/10:08 与 10:11 表头"80MHz ch149"：配置是 ch153、OBSS 实际 149；建议写"ch153 配置/OBSS 149"，与"153→149 仅旧 ch153/80MHz"叙述不打架。

### R2-4 新 raw 证据（`reports/raw/`）— 可用，2 处需注明来源/口径
- `m3c_wifi_host_bench.log`：9 轮主机原始（与 `/tmp` 同）；server 稳态 `up-server` 376–634 Mbps、`down-server` 486–544 Mbps；含 273.0 首轮。
- `m3c_wifi_telemetry.txt`（10:55:11 CST 采集）：设备测试态 `wed=N/npu_rx=N`、`npu_rx` debugfs `started 0/direct 1/interrupts 0/packets 0`、ch36/160/23dBm、2.4G ch9/40/20dBm、txpower_sku 5G 37…/2.4G 34、load 0.01/thermal 42.2°C。**注意**：这是 M3b+overlay 测试态（wed=N），不是 M3c 烘入 `wed=Y`；M3c 的 `wed=Y` 需刷后 telemetry（`M3_acceptance` 验收清单已含）。
- `m3c_wifi_cpu_sample.txt`：CPU0 58%/CPU1 92%（4s /proc/stat 增量）；RPS=1→down 490.1；performance→down 535.8/up 378.3；IRQ 42 mt7915e 在 cpu0、45/46=0。→ 92%/RPS/performance 现在**有记录**（lead 会话采样，非正式 benchmark；我无法在只读约束下重跑），round1 的"无快照"降为"有非正式样本，可接受"；建议最终答复写"采样（非正式）"。
- 该文件末行"txpower_sku (M3b generic EEPROM): flat/empty"与已修正叙述（平坦表非空）不一致——raw 备注，建议改"flat ~21.5dBm table (not empty)"，避免再被引用为"空表"。

### R2-5 EEPROM / 客户端 / 限制叙述 — 基本修正到位；1 项证据引用不成立（P1）
- EEPROM 已核：通用 4K 零字节 **3553/4096**、与 stock 相同 **3370/4096**、不同 **726**；通用 2G/5G 均 `0x2b`(43=21.5 dBm) 平坦表（非空）；stock 2.4G `24 24 27 28`、5G `26×20`、rate-delta 2G `cb`/5G `c8`；**5G 2→3 链**：`WIFI_CONF` `0x52→0x5b`（2.4G `0x12` 不变=2 链；5G path 2→3），MT7916 5G 3T3R 2SS，设备 `Configured Antennas 0x1c`、5G 每客户端 3 个 per-chain RSSI（`-25 [-33,-27,-30]`）；`txpower_sku` 现测 2.4G 34=17 dBm、5G ch36/160 28–37（max 37=18.5 dBm；高 MCS 32/28）、`iw` 23 dBm（e2p 上限 46=23 dBm）；`/etc` vs `/fhdata` 53B 差异**均不在 2.4G/5G 实际读取字段**（0x465 是 6G 表首字节，6G 未启用；0x495–0x4be/0x991–0x99a 等 mt76 不读），MAC 两份均 `02:0c:43:26:60:00`、非"pre-MAC"；16K precal 未用（`DO_PRE_CAL_V2=0`）；`eeprom load fail` 为正常 eFuse→default 文件回退；BSSID :30/:38 来自 wireless；phy 永久地址 `02:0c:43:26:60:00`/`02:0c:43:26:61:00`。→ round1 P1-3 关闭（仅建议"all outside the fields mt76 reads"精确为"均不在 2.4G/5G 实际读取字段（0x465 属 6G 域，未启用）"；`M3_acceptance`"默认空/平坦表"改"默认平坦表（非空）"；`ch149/80MHz 36–46` 与 `iw ch149 28 dBm` 属历史观测，当前 ch36 未复测，宜标"历史/测试态"）。
- **P1（剩余）— iPhone "02:57 assoclist" 证据无法复核且与设备日志矛盾**：`benchmark.md:85`、`wifi-cal/README §3`、`M3_acceptance:112` 写"`02:55`（.114，iPhone）在 160MHz AP 下仍以 80MHz 1200.9 HE-MCS11 关联（02:57 assoclist 证据）"。核查：① `reports/raw/` 无该 assoclist/station 输出；② 当前设备 boot 02:18:43→03:02 GMT 的 `logread`（837 行，完整覆盖）中 **`02:55` 事件数 = 0**，5G 关联仅 02:20:41/47、02:22:06（02:aa、02:44、02:66），02:5x 无 hostapd 关联；③ 当前 `iw dev phy1-ap0 station dump` 无 02:55，`ip neigh .114` STALE、used 0。→ 若"02:57"指 10:57 CST（=02:57 GMT），设备日志不支持；若指 02:57 CST（M3b 80MHz ch149 时期）则不能证明"160MHz AP 下仍 80MHz"。请二选一：把原始 `iw station dump`/assoclist 贴入 `reports/raw/` 并说明采集时刻，或改为"iPhone 未在 160MHz AP 下复测（当前未连接）；仅 M3b 80MHz AP 下记录 1200.9；`02:44` 为未识别的 HE160 客户端（2401.9）；其它 iPhone 型号未测"；`M3_acceptance` 限制"iPhone 80MHz"、`RE_X3` 同步。
- 其余限制已核：无同客户端同信道同启动 before/after、修前平板未测（仅 iPhone/.63/.153）已写明；M2 无 NPU RX/不解释 M2 已写；`wed=0+npu_rx=1` 未测已写；路由/NAT PPE/WED 未实测已写；`npu_rx=0`+`wed=1`=WED RX ring 已精确化（wifi-cal README）；OBSS 153→149 仅旧 ch153/80MHz、160MHz ch36 保持 ch36/center 5250（`说明`/benchmark/wifi-cal/flash_plan/RE_X3 已改，`M3_acceptance` 无"或 OBSS 149"）；90-x3-wed 仅同步 modules.conf + 旧 overlay 遮蔽说明已写（wifi-cal README）；`说明`/`README-M3`/`M3_acceptance`/`m3_port_notes`/`RE_X3`/`flash_plan`/`patches-m3/README` 新哈希/0444/新 tclinux 全部一致；旧 M3c#1 哈希（c0fed77f/4c06f0bb/49c054fe/6cce39aa/5766ee）已从用户文档移除（仅历史 M3b 值保留，正确）。

### R2-6 工具 / 门禁 / 流程
- `tools/x3_flash.py:504` 已改为 `npu_rx=N` **且** `wed_enable=Y`（Y/1）；与 M3c 烘入一致；预刷当前 overlay（wed=N）→ `/tmp/postcheck_preflash_m3c.log` 实测 **32/33**，唯一 FAIL 为 `M3 mt7915e params ... wed=N npu_rx=N`（其余 32 项含 160MHz/NPU RX/WED/flowtable/overlay 全 PASS）——与 lead 声明一致，属设计内。
- `audit_m3c_flash.md` Round 2 = GO（11:02:56；新产物/权限/断言/回退文档均核）；`audit_m3c_image.md` **无 Round 2**（见开头）→ 刷前需其轮2 GO；其轮1 文本"m3c/mt7915e.npuroff.ko = c0fed77f"已过时。
- **P2 陈旧副本**：`m3-work/m3c/mt7915e.npuroff.ko` 与 `x3-owrt/bench/_mt7915e.npuroff.ko` 仍是轮1 `c0fed77f`（10:26）；新模块只在 `m3-work/mt7915e.npuroff.ko`、`m3c-rootfs`、`out` rootfs。用户文档指向正确（`m3-work/mt7915e.npuroff.ko`），但请刷新/删除旧副本，避免 image 轮2/后续引用错。
- `x3-owrt/keys/`：私钥 `x3_ssh_key`(600, sha `32275306…`=`/tmp/x3_ssh_key`) + `.pub`（= rootfs authorized_keys）；仅 `out/` 外，rootfs 只含公钥；提醒：打包/发布 x3-owrt 或归档时不要把 `keys/` 私钥带入。
- 刷后仍需（WiFi 范围）：M3c 镜像首启 `wed_enable=Y`+`npu_rx=N`（0444 只读）、ko `acf62b82…`、eeprom md5 `606fa754…`、npu_rx `started 0`、ch36/160/23dBm、3 链、txpower_sku、33/33、二次重启；复测平板（host/直连，每轮记录参数+存档）、iPhone 本地+App、2.4G 上行、互联网 App 下行。**旧 overlay 遮蔽问题已可排除**：`RootfsB.pad` 写 mtd10（0x2900000..0x4500000，28MB，含 mtd11 rootfs_data 0x3000000..0x4500000 重叠区）会整段覆盖为 0xFF → 旧 overlay（旧 `c0fed77f` 模块、193B 双 key、wedge=0 的 modules.conf、测试页）被清；`audit_m3c_flash` 轮1/轮2 亦以"刷 M3c 清 overlay"为前提，且 `audit_m3c_flash` 轮2 R2-1 记录了当前设备 mtd10ro 与 RootfsB.pad 因 JFFS2 写入 mtd11 而不同、须启动前读回。→ 刷后 ko 应直接为 `acf62b82…`、`wed_enable=Y`、authorized_keys 仅 88B 新 key；若首启不符，优先查是否写错 `RootfsB.pad`/未写完。

### R2-7 Round 2 判定
**GO（WiFi 修复范围）**：新模块/补丁 0444、新镜像哈希、rootfs 权限修复、M3c 烘入配置的 5+2 轮证据、EEPROM/3 链/客户端/限制叙述、raw 证据归档均已复核通过；无 P0、无代码/数据阻塞。**剩余 P1-1 项**：iPhone "02:57 assoclist/160MHz AP 下 80MHz"证据不可复核且与设备 logread 矛盾——发布前必须补原始证据或删改该引用。**P2**：上行/下行区间 3 处小偏差与"9–18×"；直连前几轮非原始；"ch149"标签（ch153→OBSS 149）；陈旧模块副本；"空/平坦表"与 raw "flat/empty"；0x465 6G 域措辞；ch149 功率为历史观测。**整体刷机**：待 `audit_m3c_image.md` Round 2 落地（flash 轮2 已 GO）；我独立确认其轮1 P0 已修，但正式 image 轮2 结论在 11:11 尚未出现。
