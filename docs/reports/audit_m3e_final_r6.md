# 审核 round-6：性能核查轮（m3i 流哈希实验已回退）后的状态复核

- 时间：2026-12-31 21:0x–21:2x；审核员：audit-final-r6（task-19）；只读（仅写本报告）。
- 范围：设备状态、out/=M3e、内核树、`reports/perf_optimization_notes.md` 与新增记录、归档/zip。
- **结论：GO-with-notes** —— 发布面（设备/镜像/内核树/归档/zip）全部 PASS；仅文档/记录类缺陷（4 Low + 3 Info），不阻塞发布。

## 1. PASS 清单（证据摘要）

| 项 | 结果 |
|---|---|
| 设备 | `uname 6.18.64`；`/root` 空；`tc filter` 0 行（仅 `mq` 默认 qdisc）；`dmesg` 中 `x3dbg|x3rx|x3l2dbg` = 0；无 `ppe/x3off`、无 `ppe/x3test`；`/tmp` 无 x3reg/x3poke/rw.sh/fefill/cpumeas 等；`rps_cpus=2`；`governor=ondemand`、`maxfreq=1000000`；2 AP（5G ch36 160MHz / 2.4G ch9 40MHz）；`x3-mode ap (pending=no)`；guest=11；**postcheck 41/41 PASS**（five `0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba`） |
| out/ | `KernelB.pad 71409a4f…`、`RootfsB.pad fcadef48…`、`build/Image 953fb6db…`（14,778,880）、`KernelB.bin 970cf0e2…`（4,539,500）、`RootfsB.bin c6818b02…`（6,072,110）、`build/root.squashfs 44cde55b…`；`out/SHA256SUMS.txt` 6/6 OK；`x3_verify_out` **RESULT: PASS** |
| 内核树 | `kernel-git diff`（70 行）**== `patches-m3d/m3e-kernel.patch`**；build_dir `Image == 953fb6db…`；`airoha_eth.c/airoha_ppe.c/airoha_ppe_debugfs.c` 三源文件 git 与 build_dir **SYNC**；Image strings `x3rx=0 x3dbg=0 x3off=0 x3test=0`；m3i 仅 scratch（`m3-work/m3i/pack`，`KernelB.bin 4,541,120 sha 62feb4c8…`，≠M3e → 另一内核；不入 out/） |
| 5G 4×4 结论 | `PCI 0x14c3:0x7906` + `DRIVER=mt7915e` ✓；`iw phy phy1`：`Available Antennas: TX 0x3 RX 0x3`、`1/2 streams: MCS 0-9`（VHT）、`1/2 streams: MCS 0-11`（HE）、`3/4/5 streams: not supported`、`HE160/5GHz` ✓；`phy0` 同 `0x3` → 2.4G 也是 2×2 ✓；固件 `mt7916_eeprom/rom_patch/wa/wm.bin` ✓；`mt7915/eeprom.c:257-258` 非 MT798x → `nss_max=2` ✓；`station dump`：`tx bitrate 2401.9 MBit/s 160MHz HE-MCS 11 HE-NSS 2 HE-GI 0`、`expected throughput 1793.312Mbps` ✓（2401.9=2SS×160M×MCS11）→ **“2×2 MT7916、不能 4×4”成立** |
| 2 核数据 | 复核此前实测一致：M3e P1 405M 时 CPU0 53%（sys37 irq9 user5）/CPU1 98%（sys61 softirq36）；462M 复核一致；每任务：`napi/qdma_eth-0` 31%、`napi/phy0-0` 21%+6%、softirq 36%、rpcd 5%、hostapd 1%；irq36 6–9k/s（≈9% CPU0）、irq42 ~1.5k/s；`rps=2`、eth0 16 rx 队列、`rps_flow_cnt=0` ✓；`rps=3` 未分流（我复核 P2：NET_RX CPU1=6948 / CPU0=115，量级与报告 4400–5000/70–100 一致） |
| hostapd 链路 | `/tmp/run/hostapd-phy1.conf`：`vht_capab` 含 SU/MU-BEAMFORMER/FORMEE、`he_su_beamformer=1`、`he_mu_beamformer=1`、`mu_edca` 参数 24 行、`ieee80211ax=1`、`he_oper_chwidth=2`(160)；`iw dev phy1-ap0 info`：`txpower 23.00 dBm` ✓；“HE160 + SU/MU beamformer + MU-EDCA + txpower 23dBm”成立 |
| 归档 | 主包 **3699/3699 SHA OK**；`02/reports`、`02/patches-m3d`、`02/out` 与仓库 `diff -rq` **0 差异**；救援 **105/105 OK**；`11-参考资料 == 03/11`（0 差异）；zip 484,019,443B / 65,831,482B、`unzip -t` 无错；无私钥（`x3_ssh_key/id_*` 0） |
| 新增文件 | `experiments/` 有 `x3-offload-experiments-m3i.patch`（88 行 sha `c7893d9f…`；diff 相对 M3e = 仅 `skb_set_hash(jhash(foe_hash))` → `skb_reset_network_header+skb_get_hash()`，与 README §8 描述一致）+ `cpumeas.sh/taskmeas.sh/smp_test.sh/m3i_test.sh`；README §8 列出 m3i patch 与 4 脚本 ✓ |

## 2. 缺陷（均为文档/记录类；无发布面阻断）

- **D1（Low）`00-先看这里` 与 `02/【说明】这是啥.txt` 缺 21:40 性能核查 note**：`out/说明.txt`、`out/README-M3.txt`、救援 `11-参考资料/说明.txt` 均有 21:40/20:35/17:47 三条；`00` 与 `02【说明】` 只有 20:35/17:47 两条（grep `21:40`/`性能核查`/`4×4` 均 0）。修：各补一句（2×2 MT7916 非 4×4；两核 CPU0≈53%/CPU1≈98% 单核瓶颈；调参无收益；详见 `reports/perf_optimization_notes.md`）→ 重算主/救援 SHA（条目数不变）→ 重打 zip。
- **D2（Low）`perf_optimization_notes.md` “0 重传”与正文/实测不一致**：摘要 ③ 写“0 重传”，正文写“tx retries 1”；当前实测 `station dump` 为 `tx retries: 30 / tx failed: 30`（快照随流量/空闲变）。修：改成“重传极低（快照 1–30 波动）”。
- **D3（Low）归档 `02/RE_X3.md` 落后**：缺 §12.8/§12.9（仓库 `x3-owrt/RE_X3.md` 已有；diff 只差这两节 + 尾部空行）。修：`cp x3-owrt/RE_X3.md` 到 `02/…/`（及如有 03/11 副本）→ 重算 SHA → 重打 zip。
- **D4（Low）r5 尺寸修正漏两处**：`00-先看这里` 第 5 行、`RE_X3.md` 第 176 行仍写 `KernelB.bin 4,539,244` / `RootfsB.bin 6,071,694`（应 `4,539,500` / `6,072,110`；M3_acceptance / out 说明 / README-M3 已修）。
- **D5（Info）m3i/gro/governor 数值无落盘原始日志**：`reports/raw` 无 m3i/gro/governor 记录；`m3i_test.sh` 覆盖 P1–P4，但 gro/defer（499 vs 536）与 governor（527 vs 536）无脚本/原始输出。建议存盘或在报告标注“现场实测、未留原始日志”。
- **D6（Info）m3i Image `fc85f45e…` 未独立复核**：m3i scratch 未存 Image（只有 pack；KernelB.bin 4,541,120 sha `62feb4c8…` 证明与 M3e 不同内核）；另 dmesg 有 `mt7915e … eeprom load fail, use default bin`（报告已如实写“eeprom load fail 时用默认 bin”，2 链结论不受影响）。
- **D7（Info，收尾）** 本报告写入后需同步归档：预期主 **3700**、救援 **106**，重算 SHA + 重打 zip；修 D1–D4 后再算。

## 3. 判定
发布面（设备 M3e 41/41、out/ 哈希与 verify、内核树、归档 3699/105 与 zip）**全部 PASS**；“2×2 非 4×4”与“两核都在用但单核瓶颈/调参无收益”两项结论与实测/源码一致。D1–D4 为文字/同步类、易修；修后即可转 GO。
