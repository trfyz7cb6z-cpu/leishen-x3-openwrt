# 性能优化记录：2 核利用 / “5G 4×4”核查 / 其他调优尝试（2026-12-31 20:46–21:40）

> 结论先讲：① **5G 是 2×2（MT7916），不是 4×4**，无法开 4×4；② 两核都在用但**单核瓶颈**（CPU1 98% / CPU0 53%），换 RPS、改流哈希（m3i）、GRO/defer、governor、flowtable 等都**没有可测增益**；③ 链路空口已到顶（HE160/MCS11/NSS2/GI0.8，2401.9Mbps、expected 1793Mbps、重传极低（tx retries 1–30 波动））；④ 没有靠“调参/两核”能拿到的明显增益——要 900 仍只能把数据面从 CPU 摘掉（FOE→WED / TX 旁路）。

## 1. “5G 能 4×4 吗？” → 不能：硬件是 2×2 的 MT7916
证据（均设备实测/源码）：
- PCI ID `0x14c3:0x7906`（`/sys/bus/pci/devices/0000:01:00.0/{vendor,device}`）；驱动 `mt7915e`；rootfs 固件 `mt7916_eeprom.bin` / `mt7916_wm.bin` / `mt7916_wa.bin` / `mt7916_rom_patch.bin` → **MT7916 系列**（AX3000 级：2.4G 2×2 574 + 5G 2×2 160MHz 2402）。
- `iw phy phy1 info`：**Available Antennas: TX 0x3 RX 0x3**（2 链）；VHT/HE MCS 仅 `1 streams / 2 streams: MCS 0-9`，`3 streams: not supported`、`4 streams: not supported`；HE PHY 支持 HE160/5GHz。
- `mt76` `mt7915/eeprom.c`: `mt7915_eeprom_parse_hw_cap()` 对非 MT798x 固定 `nss_max = 2`，`antenna_mask = BIT(nss)-1 = 0x3`；eeprom load fail 时用默认 bin（2 链）。
- 实测关联：`station dump`：`tx bitrate 2401.9 MBit/s 160MHz HE-MCS 11 HE-NSS 2 HE-GI 0`、`rx bitrate 2401.9`、`expected throughput 1793.312Mbps`、signal −24 dBm、tx retries 1（负载/时间波动 1–30）。**2401.9 = 2SS×160MHz×MCS11，正是 MT7916 5G 上限**（4×4 的 4804 需 4SS）。
- 手机/平板基本都 2×2（本平板 HE-NSS 2）→ 4×4 对单客户端无意义；本机也没有可开的 4 链硬件。2.4G 同为 2×2。

## 2. 两核利用实测（AP 下行，平板 5G）
| 场景 | 吞吐 | CPU0 | CPU1 |
|---|---|---|---|
| M3e，P1，rps=2（默认） | 405M | 53%（sys37 irq9 user5） | **98%**（sys61 softirq36） |
| M3e，P1，rps=2（复核） | 462M | — | — |
| m3i（流哈希），P1，rps=2 | 493–573 | 71% | 79% |
| m3i，P2，rps=3 | 532–539 | 71% | 87% |
| m3i，P3，rps=3 | 523 | 51% | 96% |
| m3i，P4，rps=3 | 567 | 80% | 92% |

- 分工（M3e 5s 窗口 `/proc/<pid>/stat`）：CPU1 = `napi/qdma_eth-0` 31% + `napi/phy0-0`×2 21%+6%（mt76 txfree/rx）+ softirq 36%（bridge+mac80211+mt76 TX）+ rpcd 5% + hostapd 1%；CPU0 = irq36（~6–9k/s）9% + irq42（~1.5k/s）+ 其它。
- RPS：OpenWrt packet-steering 给 eth0 rx 队列设 `rps_cpus=2`（CPU1）；qid 16 队列 `rps_flow_cnt=0`。驱动 RX 把 `skb->hash` 设成 FOE hash（数据流恒 20885）→ RPS 恒选 CPU1。`rps=3`（两核）实测 `NET_RX` 仍 CPU1≈4400–5000 / CPU0≈70–100 → 未分流。
- **m3i 内核**（`patches-m3d/experiments/x3-offload-experiments-m3i.patch`：把 `skb_set_hash(jhash(foe_hash))` 改为 `skb_reset_network_header + skb_get_hash()` 流哈希，Image `fc85f45e…`，postcheck 41/41）：**RPS 仍未分流**（同上 NET_RX 计数；推测 `skb_get_hash` 返回 0 或 RPS 路径按 NAPI 线程所在 CPU 处理）；单流 486–573（与 M3e 同量级），多流无明确增益 → **已回退，不入 M3e**。
- 其它调优（m3i 上实测，无可测增益）：`gro_flush_timeout=20000`+`napi_defer_hard_irqs=2`（avg 499 vs 536 基线）；`scaling_governor=performance`（avg 527 vs 536；负载下本来 1.0GHz）；`flow_offloading` 关（前轮：无差）；`rps=1`（CPU0）无差。
- 结论：**单核瓶颈在每帧 CPU 成本**（~20µs/帧：qdam NAPI 建 skb + bridge + mac80211 + mt76 TX 聚合/txfree），不是 WiFi 空口（expected 1793Mbps、重传极低、MCS11/NSS2）、不是 IRQ 数（9%）、不是核数（换核/分流均无增益）。

## 3. 已排除/无收益清单（汇总）
- RX 合并（M3e 已含，irq36 6–9k/s 仍 9% CPU0）。
- rps=1/2/3、flow-hash（m3i）、flowtable 关、GRO/defer、governor performance。
- 链路：hostapd 已 HE160 + SU/MU beamformer + MU-EDCA；HE-NSS 2 为硬件上限；txpower 23 dBm；无 4×4。
- 工具：`perf` 未编入；用 `/proc/stat`、`/proc/softirqs`、`/proc/interrupts`、`/proc/<pid>/stat` 采样（脚本在 `patches-m3d/experiments/`：`cpumeas.sh`、`taskmeas.sh`、`smp_test.sh`、`m3i_test.sh`）。

## 4. 要真正提上去只剩两条
1. **FOE 命中 → WED 直发**（本轮/前几轮已把根因收敛到“硬件查表槽/表/条目有效性”，未打通）；2. **TX 旁路**（eth RX 截获 LAN→STA 帧→批量直发 WDMA，跳过 bridge+mac80211；`mt7915_whnat_tx_design.md`/`ap_l2_offload_design.md`）。
