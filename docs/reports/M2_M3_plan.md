# 雷神 X3 —— M2 / M3 剩余工作与审核/验收计划（2026-12-30 21:30 起）

> 用户要求：M2、M3 **全部做好**；后面所有没做的全部做完；**审到没有任何问题、没有任何 bug**；小问题小 bug 全部处理；不省时间、催审核（独立审核员仔仔细细审）。本文件是执行/审核/验收的总计划；每项完成后在 `RE_X3.md §12` / `README.md` 更新结果与证据。

## 0. 已完成（M1 + LuCI 过渡镜像）
- 逆向/备份/审核（audit_1..5 + addenda）：X3 硬件、U-Boot 槽位、镜像格式、mtdblock 写、OpenWrt 6.18.54 移植、A/B 槽演练、刷机/回退/回退实测、二次重启验证。
- 当前设备（02:10）：**M3b 在 B 槽运行**（01:41 刷入；`KernelB.pad 68cdc9fe…`/`RootfsB.pad 99037330…`/rootfs `14ce0b10…` 5,467,494；clean 首启 33/33、二次重启 33/33；fork 6.18.64 + WED/NPU + OpenNPU v8 + iperf3 + LuCI/中文 + WiFi AP 修复；WiFi 2.4G 40MHz/5G 80MHz、客户端 2+2；NPU RX 活跃；flowtable flags offload 含 lan1..4+phy*-ap0+`.sta*`；iperf3 forward 941Mbps/reverse 751–827Mbps；持久 JFFS2 overlay；Web admin/change-me-wifi+root/f1ber）；**A 槽原厂保留**；M2 备份 `out-m2-20261230/`；M3a 备份 `m3-work/out-m3a-20261231/`。**M2 全部完成（M2-1/2/3+LuCI+postcheck 16 项，22:16 上机）；M3 全部完成（M3a 00:50 首启 WiFi 失败→M3b 修复 01:41 上机，postcheck 33 项）；M2-4 iperf3/M2-5 thermal 已于 M3 实现并实测**。未实测：路由/NAT 首流 PPE/WED/NPU 加速、受控 WiFi 吞吐（需用户配合；见 `benchmark.md §4–§5`、`M3_acceptance §4.1`）；STA 不可用（AP-only 镜像）；hostapd root-in-jail 已记录。
- 当前 B 槽镜像**无** WED/NPU/PPE offload（`CONFIG_NET_AIROHA_SOC_WED` 等未启用；M1 驱动为 kernel.org 6.18.54 + 参考 overlay 的 WED stub；mt76 = openwrt/mt76 2026-09-01，无 mt7915 NPU/WED 支持）。M2/M3 补齐。

## 1. M2（持久化 + 硬件转发 + 可用性）
| 项 | 设计 | 验收（设备） | 审核 |
|---|---|---|---|
| **M2-1 持久 overlay** | X3 的 U-Boot 固定 `root=/dev/mtdblock9`（raw squashfs），不能改用 UBI root。方案：DTS 在 RootfsB 28MB 尾部未用区新增 **`rootfs_data` 分区 @0x3000000, size 0x1500000 (0x3000000..0x4500000), rw**；内核已有 `JFFS2_FS=y`；fstools `mount_root` 按 `/proc/mtd` 名字找 `rootfs_data`：首启先 tmpfs，S95done `jffs2_switch` 挂 jffs2、把 tmpfs upper 拷入并 pivot；之后每次启动直接挂 jffs2 overlay（`overlayfs:/overlay`）。`/etc/config/*` 持久、LuCI/uci 改动跨重启保留；`/etc/config/wireless` 仍烘入 squashfs（首启即 AP），用户改动写 overlay；**重刷 RootfsB.pad 会清空 overlay**（audit-4/5 已核）。`/proc/mtd`：OpenWrt 视图 mtd11=rootfs_data、mtd12=config；stock 视图不变。 | `/proc/mtd` 见 `rootfs_data`；`mount` 显示 `overlayfs:/overlay`（或 jffs2 upper）而非 `/tmp/root`；`touch /etc/_p; reboot` 后仍在；`uci set` 改 SSID/口令/root 后重启保留；`df -h /overlay`；`logread` 见 `switch2jffs` 一次；二次重启不再格式化、数据保留。 | audit-4（DTS/内核/rootfs）+ audit-5（首启/刷写/回退/数据持久/安全）≥2 轮 |
| **M2-2 flow offload（配置/软件 flowtable；硬件 PPE 仅路由/NAT 才可能生效，M2 未实测；AP 口 hw 需 WED→M3）** | M1 已含 `kmod-nft-offload`/`kmod-nf-flow`/`kmod-nft-core/fib/nat`、内核 `NF_FLOW_TABLE`/`NFT_FLOW_OFFLOAD=m`、`airoha_ppe` flow offload（`airoha_eth.c` flow_block/`airoha_ppe`；`915-01` flowtable 能力补丁）；启用：`firewall.@defaults[0].flow_offloading='1'`、`flow_offloading_hw='1'`（uci-defaults；EX530v 同法），AP 加入 br-lan 后 `firewall reload`（hotplug，EX530v 的 `30-ex530v-flowtable` 同法）。 | `nft list ruleset` 见 `flowtable` + `flow add @ft`；`/sys/kernel/debug/ppe/bind`（若 debugfs+PPE debugfs 可用）或 `dmesg`/`nft -s` 证 hw offload；路由/NAT 吞吐 & CPU（见 §4 基准；需要 LAN 侧客户端——评估用 X3 临时路由器模式 + 用户 Wi-Fi 客户端/或说明限制）。 | audit-4/5 |
| **M2-3 WiFi 优化** | 2.4G：`noscan='1'` + HE40（EX530v 做法，避免 OBSS 回退 20MHz；实测是否 40MHz 生效、客户端兼容/速率）；5G：HE80（兼容优先；HE160 可评估，需 ch36 + DFS CAC 1min）；BSSID 固定；country CN；功率/校准：默认 EEPROM（原厂标定不可得；说明）；`option macaddr` 已固定。 | `iw dev` 显示 2.4G width 40MHz（若 noscan 生效）、5G 80MHz；station dump 速率；客户端连接/上网；若 2.4G 异常则回退 20MHz 并记录。 | audit-4/5 |
| **M2-4 测量工具（→ M3 镜像内置）** | **M2 build8 未含 iperf3**（audit-5 N6）；M3 fork 镜像内置 iperf3 3.22.2 + host 3.12；`tools/x3_bench.py`（已建；支持 openwrt/stock；LAN HTTP/nc/iperf3/CPU；M2 用 HTTP/nc，M3 用 iperf3 双向）；`reports/benchmark.md`（进行中：stock/M1 数据已录）。 | M3 上 `iperf3 -c/-s` 双向 30s×3；M2 用 HTTP/nc；CPU 采样；`benchmark.md` 完整。 | audit-4/5（数字可复现） |
| **M2-5 热/调频（→ M3）** | **M2 树无 `AIROHA_THERMAL`**（audit-5 N6）；fork M3 内核内置 `AIROHA_THERMAL`/`cpufreq-dt`（500MHz..1.1GHz、ondemand）；X3 温感标定未知 → M3 实测 `/sys/class/thermal/thermal_zone0/temp` 与 `/sys/devices/system/cpu/cpu0/cpufreq/` 合理性；异常则禁用/记录。 | M3 上机实测。 | audit-4/5 |

## 2. M3（WED/NPU WiFi offload + 现代数据面）
- **路线**：采用 **sirherobrine23 airoha 栈**（`airoha/openwrt` 分支 `airoha`；内核 `airoha/linux` 分支 `airoha_all` = 6.18.64，含 `airoha_wed.c`/`airoha_tso.c`/`airoha_ppe` 等；mt76 = `airoha/mt76`（含 mt7915 NPU/WED 支持）；OpenNPU v8 固件 `en7523_kite_npu_{rv32,data}.bin`）；加上 EX530v 的 offload 补丁（`9991` Wi-Fi fastpath、`9992` WED MT7916 WPDMA base/TXD、`9993` NPU allow HWNAT_INIT for OpenNPU、`9994` reserve QDMA0 TXQ6/TX IRQ1、`9995` WHNAT WiFi flows PPE→WDMA→WED、`9996` thermal；mt76 `0302`；mac80211 `423`）与 DTS（`npu` compatible `airoha,airoha_en7523-npu`、firmware-name、`wed0/wed1`、pcie `airoha,npu=<&npu>`、`mt7915@0,0` `airoha,npu`/`airoha,eth`、`options mt7915e wed_enable=1`、firewall flow offload、hotplug reload）。
- **X3 适配**：保留 X3 U-Boot/分区/镜像格式（HDR2+FIT kernel load/entry 0x80088000 + raw squashfs root=/dev/mtdblock9 + rootfs_data）；fork 树加 `Device/leishen_sr3101fa`（或最小目标）+ X3 DTS + board files（02_network/99_x3_setup/wireless/authorized_keys/modules.conf/hotplug）+ LuCI/中文/iperf3/wpad 或 hostapd+supplicant + opennpu 固件；`x3_image_pack.py` 打包、`x3_verify_out.py` 校验；刷写仍走 `x3_flash.py`（A 槽保护、flag、读回校验）。
- **验收（设备）**：
  * 启动：`uname -r`=6.18.64；`dmesg` 见 NPU `firmware`/`OpenNPU v8.0.0`、`wed0/wed1`、mt7915e `wed_enable=1`、`mt7915e_hif`；`/sys/kernel/debug/airoha_npu/{status,rings,counters}`、`/sys/kernel/debug/wed1/*`、`/sys/kernel/debug/ieee80211/phy0/mt76/npu_rx`、`/sys/module/airoha_eth/parameters/en7523_*` 存在且合理；`cat /sys/kernel/debug/ppe/bind`。
  * WiFi：两 phy/AP 起、客户端连接、收发正常、30min 稳定性；`station dump`；`en7523_wifi_fp_*`/NPU counters 在流量下增长（能证明 offload 生效）。
  * 有线：PPE flow offload（nft flowtable/hw）与路由/NAT（若可测）吞吐/CPU。
  * LuCI/Web、SSH、回退 A、二次重启、A 槽 sha、持久 overlay。
- **审核**：audit-4（DTS/内核 config/补丁/rootfs/镜像/固件来源/静态验证）、audit-5（刷写/回退/门禁/首启/安全/测试记录）、+ 新独立审核员（kernel/offload 补丁专项：9991-9996/0302/423 与 fork 基线一致性、X3 适配正确性、潜在回归/风险）→ 至少 2 轮，修到 0 阻塞/0 中高；小项全修。
- **风险/回退**：WED/NPU 补丁是社区/第三方（EX530v/fork）验证过同 SoC；X3 需验证 PCIe 映射、NPU 固件、wed_enable、QDMA0 TXQ6 保留、bridge/路由模式差异；任何失败：A 槽原厂可回（`fhbootflag set 0`/串口 或 OpenWrt 内 `rollback`）；当前 M1+LuCI 镜像与 fork 镜像均留档。

## 3. 还有哪些"没做的"（全部纳入）
1. LuCI Web 管理后台（已构建，审核中；刷入并验证 Web 登录）。
2. 持久 overlay（M2-1）。
3. PPE flow offload（M2-2）。
4. WiFi 优化（M2-3）+ 性能对比（§4）。
5. WED/NPU（M3）。
6. iperf3/基准脚本 + `reports/benchmark.md`（stock A vs M1 vs M3）。
7. 热/调频（评估；有则加）。
8. 文档/归档/救援包/导航/`SHA256SUMS`/zip 全部同步到最终版本。
9. 已知遗留：`/fhconf`（mtd11）当前状态未单独备份（旧备份 mtd11.bin；可在 OpenWrt 用串口/SSH 只读抓取当前 `/fhconf` 到备份？——考虑：OpenWrt 不挂 UBI；可在原厂 A 槽时 telnet 抓 `/fhconf` 当前内容 tar 到主机；A 槽原厂保留，回 A 时抓，纳入备份。计划做）。
10. 性能对比与"最牛逼技术"结论：硬件 offload（PPE/WED/NPU）、TSO/LRO（fork）、cpufreq/thermal、LuCI、iPerf3 数据；如实记录未能测的项（如路由/NAT 若无 LAN 客户端）与限制；绝不虚报。

## 4. 性能对比计划（stock A vs M1/LuCI vs M3）
### 4.0 已采集的初步观测（2026-12-30 21:33–21:47，stock A 原厂；主机 192.168.1.15；256MB HTTP bench）
- **stock A（原厂 2024）**：`/fhrom/bin/curl` GET 256MB：32.02s / 33.40s → **~8.0 / 7.7 MB/s（64 / 61 Mbps）**；4 并发 64MB 合计 256MB：43.55s → ~5.9 MB/s（并发更慢）；CPU 非饱和（softirq 约 0.2–0.3 核）→ 原因未完全归因（stock 网络栈/工具/配置；非链路 100M 证据：OpenWrt 下 lan4=1Gbps；stock 侧 speed 文件不可读）。仅作观测，不作严格吞吐结论。
- **OpenWrt M1（旧镜像）**：`uclient-fetch` GET 256MB：**4.48s → ~57.1 MB/s（457 Mbps）**，CPU 约 1.29 核（user 0.99s+sys 4.79s jiffies/2 核）；upload 经 `dd|nc` 256MB：10.34s → 24.8 MB/s（198 Mbps），CPU ~1.25 核（nc/dd 开销大，非严格）；`LAN4 Link Up 1Gbps`（dmesg）。→ 同一 host/文件/HTTP GET，stock 64Mbps vs OpenWrt 457Mbps（工具不同：stock curl vs OpenWrt uclient-fetch；均 256MB 单流；M2/M3 起统一用 iperf3）。
- **WiFi**：stock `iwconfig`：ra0 ch3 HE40 286Mbps、rai0 ch161 1.201Gbps（自动信道）；OpenWrt M1：2.4G ch9 20MHz（OBSS 回退）、5G ch153 80MHz；客户端 station：5G VHT80 NSS2 tx585/rx650Mbps、HE80 tx720Mbps；M2 加 `noscan` 后预期 2.4G 40MHz（待验）。
- 待做：M2/M3 上机后用 iperf3 双向 30s×3（LAN endpoint；若可：WiFi 客户端、路由/NAT/PPE/WED/NPU）；写 `reports/benchmark.md`。
- 工具：host `/usr/bin/iperf3`（核对版本）；X3 侧 `iperf3`（fork/M2 镜像内置；M1 无 iperf3 → 用 HTTP/nc 同法对照）；`/proc/uptime` 计时（busybox date 无 %N）；`/proc/stat` 采 CPU（jiffies, 100Hz，2 核）；`/proc/loadavg`、`free`；`iw dev ... station dump`。
- 拓扑：X3 当前 = AP/bridge（br-lan=lan1..4+AP；LAN4 接 ZTE 家庭网 192.168.1.0/24；主机 192.168.1.15）。
  * **LAN endpoint**（host↔X3 自身 IP）：iperf3 双向 30s×3（或 HTTP/nc 256MB×3）；记录 MB/s、CPU%、重传。
  * **LAN↔WiFi bridged**：需要 WiFi 客户端；用户设备可连 `X3`/`X3_5G`；若可安排一趟：手机/笔记本跑 iperf3/speedtest 或从主机 iperf3 到客户端（客户端需装 iperf3；手机可用「网络测试」/浏览器测速）；否则记录 `station dump` 速率/信号 + 说明限制。
  * **Routed/NAT + PPE/WED/NPU**：需要 LAN 侧客户端（如用户手机/笔记本接 X3 LAN 或 Wi-Fi）以及 WAN=LAN4（DHCP 192.168.1.x）的临时路由器模式；评估：可在维护窗口把 X3 临时切路由器模式，用手机（用户配合跑一次测速/iperf3）或笔记本测；否则用 `nft`/PPE/NPU 调试计数器证明 offload 绑定 + 记录 CPU 差值（不虚报吞吐）。决定后在 `benchmark.md` 写清方法与限制。
  * **stock A**：rollback 到 A 槽时测同样项（LAN、WiFi 速率/`iwconfig`、CPU；stock 无 iperf3 → HTTP/nc 同法）；随后回 B。
- 记录：每项 ≥3 次，取中位/范围；时间/日期/镜像 sha/链路速率/客户端；结论与限制；写入 `reports/benchmark.md`，由 audit-4/5 复核数字/方法/可复现性。

## 5. 审核与门禁（用户："审到没有任何问题，没有任何 bug 为止；小问题小 bug 全部处理好；不要催审核；仔仔细细审"）
- 每项 M2/M3 变更：先自检 → 独立审核（audit-4/5 + 专项审核员）→ 逐条修复/回归 → 审核员**复核关闭** → 才允许刷机；每轮审核报告落盘 `reports/audit_*_addendumN.md`。
- 审核范围包含但不限于：DTS/分区/overlay 持久/内核 config/驱动补丁/mt76/固件来源与许可/rootfs 内容/包 manifest/启动顺序/服务/安全（口令/后门/开放端口）/镜像 HDR2+FIT+rootfs/U-Boot 语义/包容量/flag/A 槽保护/回退/首启/二次重启/持久化/压力与稳定性/基准数字真实性与可复现/文档一致/救援包。
- "没有任何问题"门槛：所有 P0/P1/P2 关闭；P3 文字/文档项处理或明确记录为已知设计限制；审核员给出最终 PASS / GO 或 NO-GO（NO-GO 必须修到 GO）。不允许"未审就刷"。

## 9. M3c 后续（2026-12-31 11:05 rebuild #2；WiFi 性能修复）
- 用户反馈 WiFi 慢（原厂 ~900/200 vs M3b ~451/31.5）；定位：NPU RX offload 压上行 26–31（`npu_rx=0` → 316–458）；原厂 4K EEPROM 补功放表/3 链（信号 -60→-33）；5G 按用户要求 160MHz（ch36 HE160；冷启动 5G AP ~100–115s）；AP 模式下行 ~465–555（典型 477–536，上限 555）（CPU 限；不切路由模式故不达原厂 900）；详见 `M3_acceptance.md §14`、`benchmark.md §8`、`patches-m3/wifi-cal/README.md`、`reports/audit_m3c_*.md`。
- 交付：`out/`=M3c（KernelB 278cc2f7…/RootfsB 5177983c…/tclinux 0x…,0x5766ca）；M3b 备份 `out-m3b-20261231/`；**轮2 三审 GO → 11:09 已刷入 B 槽：clean 首启 33/33、二次重启 33/33；刷后平板经主机 572.9–597.0/258.6–321.7Mbps**；回退见 `flash_plan.md §7.8`（旧 rootfs 旧 key 需口令补新公钥；M3b 新 postcheck 32/33；M3a 不推荐）。
