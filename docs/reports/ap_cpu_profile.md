# AP-mode 下行 CPU 画像与优化候选（task-7）

- 对象：M3d 设备（B 槽，AP 桥接，`wed_enable=1,npu_rx=0`，5G ch36 HE160，平板小米 Pad 6S，iperf3 3.22.2 经主机 192.168.1.15）
- 方法：只读设备探针（/proc、/sys、debugfs、top、ss）+ 两次短时 iperf3 取样；未改任何配置、未重启、未刷写。
- 数据来源：本文件里的数字来自 2026-12-31 15:20–15:35 的实机取样（原始抓取在 `/tmp/cap_idle.txt` `/tmp/cap_load.txt`，只在本机 /tmp）。

## 1. 结论（先看）

1. **AP 桥接下行的第一瓶颈是 CPU 单核**：负载下 **CPU1 约 94% 忙**（sys 65% + softirq 25% + irq 2% + user 0%），CPU0 约 **58%**（sys 41% + irq 8% + user 7.6%）。空闲基线 cpu0 7% / cpu1 16%。
2. **CPU1 的活是桥+mac80211+mt76 发送**（RPS 把 eth0 RX 的协议栈处理定向到 CPU1 的 NET_RX 软中断；RPS 是 OpenWrt `packet_steering` 默认设的 `rps_cpus=2`，不是驱动设的）。
3. **~600Mbps 是「发送侧单核」天花板**：不经 eth/RPS/桥的本机发送（X3 本机 iperf3 → 平板）也只要 599–612Mbps、CPU1 同样接近满载；桥接路径 500–640。**聚合正常**（A-MSDU 3 包为主、A-MPDU 2–19、BA miss 低、tx ring 未满）→ 不是空口/重传/队列满的问题。
4. **CPU 不是唯一限制**：路由模式走 WED 卸载时 CPU 降到 ~45%，UDP 接收能到 **691–697Mbps**（28% 丢包，发送端 956M），说明 WED/发送路径本身还有 ~690 的第二道墙（但比 AP 桥接的 ~600 高）；AP 桥接正常路径仍由 CPU 卡在 ~500–640。
5. 空闲时 CPU 也不干净：TASKLET 每核 ~700–750 次/秒、IRQ42 ~1.1k/秒、IRQ36 ~700/秒、cpu1 16% 忙（MaoFan collector、hostapd、周期任务）。

## 2. 一帧 LAN→WiFi（桥接下行）的 CPU 路径

入口：lan4（MT7530，DSA）→ CPU 口 GDM1 → **eth0**（`airoha_eth.0`）。

1. **IRQ36 → QDMA RX NAPI**（CPU0）：`airoha_eth.c` QDMA RX 环；`netdev->threaded = true`（`airoha_eth.c:130`）→ 16 个 `napi/qdma_eth-0` kthread（`netif_napi_add(..., airoha_qdma_rx_napi_poll)`，`:2801`）。逐包：page_pool 取页→建 skb→DSA tag 元数据→`napi_gro_receive`（`:2681`）。
2. **RPS → CPU1 backlog**：`/sys/class/net/eth0/queues/rx-0..15/rps_cpus = 2`（CPU1），由 OpenWrt `/usr/libexec/network/packet-steering.uc` 按「IRQ 绑在 CPU0，就把协议栈处理放到另一个 CPU」自动设置（`network.globals.packet_steering` 未显式配置，走默认）。
3. **CPU1 NET_RX 软中断**：DSA tagger 解标签 → bridge 转发（`br_handle_frame_finish`，FDB 查表）→ `dev_queue_xmit(phy1-ap0)` → mac80211 `ieee80211_tx`（TXQ/AQL 调度）→ `drv_tx`=`mt7915_tx`（`mt7915/main.c:947`）→ `mt76_tx`（`tx.c:363`）→ `mt76-tx` worker（`mt76_tx_worker`）→ `mt76_dma_tx_queue_skb`（`dma.c:676`：取 txwi、`dma_map_single(txwi+skb)`、**`mt7915_tx_prepare_skb` 组 TXWI**、`mt76_dma_add_buf`、kick）。
4. **发送完成（txfree）**：IRQ42（mt7915e）→ `dev->mt76.irq_tasklet`（`mt7915/mac.c:1583`）→ mt76 NAPI（`napi/phy0-0`，`napi_threaded=1`）→ `mt76_dma_tx_cleanup`（`dma.c:432`：`dma_unmap`、还 txwi、`dev_kfree_skb`、`ieee80211_tx_status`）。
5. **mac80211 任务**：`local->tasklet`（`net/mac80211/status.c:40`、`rx.c:5550`）、`tx_pending_tasklet`、`wake_txqs_tasklet`（`util.c:468/478`）→ 这就是 TASKLET 计数随负载上升的来源（叠加 mt7915 `irq_tasklet`）。

## 3. 实测画像（5G 160MHz，平板 iperf3 -R，12s；取 6.2s 窗口）

| 指标 | 空闲（6s） | 负载（6.2s，本轮 411Mbps；典型 500–550Mbps 时比例相同） |
|---|---|---|
| cpu0 忙 | 7% | **58%**（user 7.6 / sys 41 / irq 8 / softirq 1） |
| cpu1 忙 | 16% | **94%**（user 0.5 / sys 65 / softirq 25 / irq 1.8） |
| IRQ36（eth0） | ~700/s | **11.1k/s** |
| IRQ42（mt7915e） | ~1.1k/s | **1.8k/s** |
| NET_RX 软中断（计数） | cpu0 +214 / cpu1 +1133 | cpu0 +148 / **cpu1 +9447** |
| TASKLET（计数） | cpu0 +4445 / cpu1 +4594 | cpu0 +5837 / **cpu1 +9055** |
| SCHED / RCU | 小 | +352/+442、+362/+739 |

- CPU1 的 `sys` 是大头（65%）：mac80211 + mt76 发送队列/DMA/描述符、桥转发都算在软中断/线程上下文之外的内核时间；`softirq` 25% = NET_RX 处理。
- 负载 CPU0 的 `irq` 占 8%：就是 IRQ36 的 11.1k/s；同时 QDMA NAPI 线程（`napi/qdma_eth-0`）也吃 sys。
- TASKLET 随负载上升 ~2.4k/s：mac80211 tasklet + mt7915 irq_tasklet（mt76 txfree 在 NAPI 里）。
- 空闲地板偏高：TASKLET ~700–750/s/核、IRQ42 ~1.1k/s、IRQ36 ~700/s、cpu1 16%——MaoFan collector（空闲 +5–8%，偶发 top 31% 尖峰）、hostapd、beacon/管理帧、timer 等。

## 4. 关键配置/旋钮现状（设备实测）

| 项 | 值 | 说明 |
|---|---|---|
| HZ / 抢占 | `HZ=100`、`PREEMPT_NONE`、`NO_HZ_IDLE` | 10ms tick，无抢占；软中断/NAPI 一旦跑起来不易被抢占 |
| NAPI 线程化 | `airoha_eth netdev->threaded=true`；mt76 `napi_threaded=1` | 16 个 `napi/qdma_eth-0` + `napi/phy0-0` 线程 |
| RPS | eth0 rx-0..15 `rps_cpus=2`（CPU1）；br-lan 无 rps 文件 | 由 packet_steering 自动设；**负载下 CPU1 被打满而 CPU0 只有 58%** |
| IRQ 亲和 | irq36/37/42/44/45/46 `smp_affinity_list=0-1`，计数全在 CPU0 | 实际都落在 CPU0 |
| netdev_budget | 300（默认）；dev_weight 64 | 运行时 sysctl 可调 |
| GRO | 驱动 `napi_gro_receive`；CONFIG_GRO_CELLS=y | 桥接 1500B 单播合并不了（正常） |
| page_pool / SKB_EXT | PAGE_POOL=y、SKB_EXTENSIONS=y | 驱动用 page_pool |
| RX 合并（coalescing） | **EN7523 未启用**：`airoha_qdma_setup()` 只给 751627/7528 设 `rx_coal_frames=16, rx_coal_ticks=4`（`airoha_eth.c:636-643`）；7523 保持 0 → `set_rx_coalesce()` 非共享路径写入 `val=0`（`:679-687`） | 结果：每 ~3 帧一次 RX_DONE/IRQ（11.1k/s @ 411M）；给了 16/4 后应降到 ~2k/s |
| debug | DEBUG_FS=y（stall/监控目录存在）；未发现 KASAN/KFENCE/PROVE_LOCKING | 调试开销可忽略（debugfs 只读打开） |
| 内核 tc | NET_SCHED/CLS_ACT/FLOWER/MIRRED 已编（M3d 新加） | 对当前路径无影响 |

## 5. 优化候选（按性价比/风险排序）

> 运行时 = 可直接改 sysfs/uci/模块参数或 debugfs 验证（需重启才持久）；内核重编 = 需改内核源码/配置后重刷。所有实验都用平板 iperf3 `-R`（5G，8–12s，3 轮）+ 同窗口 `/proc/stat`、`/proc/interrupts`、`/proc/softirqs` 判定。

1. **EN7523 RX 合并（内核重编，改动 1 行）**：把 `airoha_qdma_setup()` 里 `if (airoha_is(eth, 751627, 7528))` 扩成 `|| airoha_is(eth, 7523)`（或加模块参数 `rx_coal_frames/rx_coal_ticks` 默认 16/4，复用现有 `REG_RX_DELAY_INT_IDX` 路径）。预期：IRQ36 11k/s → ~2k/s、cpu0 irq/sys 下降 ~10–15 个百分点；对吞吐增益可能有限（瓶颈在 CPU1 发送侧），但能明显降低空闲/轻载 IRQ，且可能让 CPU0 腾出给 txfree。验证：IRQ36 计数、cpu0 busy、iperf3 A/B。（注：之前用寄存器 poke 模块试过 16 帧/80µs，A/B 结果噪声大（上行 784–876 vs 663–873；下行无差异）——需要按内核参数方式重测。）
2. **RPS/线程布局（运行时）**：当前 eth0 RPS→CPU1（CPU1 94%、CPU0 58%）。试 `uci set network.globals.packet_steering='0'`（或 `echo 0/1 > /sys/class/net/eth0/queues/rx-*/rps_cpus`；`/etc/init.d/packet_steering reload`）让 eth0 RX→桥→TX 全在 CPU0（或把 mt76 的 `napi/phy0-0`、`napi/qdma_eth-*` 线程/IRQ 42 挪到 CPU1）。预期：把 CPU1 的相 65% sys 部分摊到 CPU0；最理想是两边各 ~75% 而不是 94/58。低风险、可秒回滚；也可能无效（若单核 TX 就是串行瓶颈）。验证：同上。
3. **mt76 `napi_threaded` 0/1 对比（运行时，debugfs）**：`echo 0 > /sys/kernel/debug/ieee80211/phy1/mt76/napi_threaded`（改回 1 恢复）。当前=1（线程化）。对比吞吐/CPU（线程化 vs 软中断）。低风险。
4. **netdev_budget / NAPI 权重**（运行时 sysctl，低影响）：`net.core.netdev_budget 300→600`、`net.core.dev_weight 64→128`，看积压/CPU 变化。
5. **MaoFan collector 降频/暂停**（运行时）：`uci set maofan.main.interval='10'` 或 `uci set maofan.main.collector='0'` + reload；A/B 吞吐无系统差异（535/593 vs 508–637/537–596），但空闲 CPU +5–8%、偶发尖峰 30%；测速时可临时停（`/etc/init.d/maofan-collector stop`），长期建议 interval 5→10。
6. **txfree / 发送完成批处理（内核重编，中等）**：看 `mt76_dma_tx_cleanup` 的每次 NAPI 清理量与 `napi_complete_done`；把 txfree 的 NAPI budget 提高/让 `mt76-tx` 与 `napi/phy0-0` 不在同一核、或把 `napi_threaded` 的 txfree 路径改用 `napi_schedule` 批量。收益未知；先做 1–4 的测量再决定。
7. **聚合/队列确认（无需改）**：tx_stats 显示 A-MSDU 3 包为主（69–88%）、A-MPDU 2–19 为主、BA miss 低（~34/10s）、MAIN tx ring head=tail（未满）→ 没有可捞的聚合/队列空间。
8. **WED/PPE L2 桥接卸载（大改，不属本轮）**：路由模式 WED 卸载（CPU 45%）只到 691–697 UDP，且 AP 桥接 L2 流硬件不命中（见 `benchmark.md §9` 补充、`patches-m3d/`）；不是短期 CPU 调优能解决的。

## 6. 为什么说「CPU 是天花板、但不全是」

- 桥接 500–640 时 CPU1 94–100%；**本机发送（不经 eth/RPS/桥）599–612 时 CPU1 也接近满载** → 天花板跟着 CPU 走，不是 eth 路径或空口。
- 关掉 CPU 大头（路由模式 WED 卸载，CPU ~45%）后 UDP 到 691–697、TCP 480–533 → 存在一个 **~690 的第二道墙**（疑似 WED txfree/发送完成或空口/对端），但在 AP 桥接正常路径上先撞到的是 **CPU（~500–640）**。
- 因此：**优化 1–4 值得试（可能把 500–640 推到 600–700），但想上 900 必须把发送侧从 CPU 拿掉（WHNAT/WED 直发）**；那部分本轮（C 路线）没打通。
- 口径提醒：本轮 12s 采样时 receiver 只到 411Mbps（同时跑 ssh/top 采样，CPU 有额外开销），比例/结构可信；绝对吞吐以 `benchmark.md §9` 的 499–637 为准。
