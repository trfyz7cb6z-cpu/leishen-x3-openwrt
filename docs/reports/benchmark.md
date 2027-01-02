# 雷神 X3 性能对比（stock A vs OpenWrt M1 vs M2 vs M3）

> 状态：**已完成（2026-12-31 02:10）**：stock A / M1 / M2（22:16 上机）/ M3a 冒烟 / **M3b（01:41 上机）**；路由/NAT 首流与受控 WiFi 吞吐未测（需用户配合；如实注明限制）。
> 主机：NAS 192.168.1.15（x86_64，4 核；`/usr/bin/iperf3 3.12`；Python http.server 9011 服务 `/bench/bench256.bin`、`bench64.bin`）。X3：192.168.1.13；拓扑=家庭 LAN（ZTE G7615 网关 192.168.1.1；X3 的 uplink 在 LAN4，br-lan=lan1..4 + 2 个 AP；192.168.1.0/24）。
> 工具/方法：LAN endpoint 用 HTTP GET 同一文件（host→X3 自身 IP）计时 `/proc/uptime`（0.01s）+ CPU `/proc/stat`（100Hz，2 核）；**iperf3 仅 M3 镜像内置 3.22.2**（M2 无 iperf3，仅 HTTP）；host iperf3 3.12；双向 20s×3；未控制变量处注明。WiFi 吞吐需受控客户端（见 §4 限制）。NAT/PPE/WED/NPU 需路由模式+LAN 侧客户端（见 §5）。

## 1. 系统与链接
| 系统 | 内核 | 版本/构建 | 备注 |
|---|---|---|---|
| stock A（原厂） | 4.4.115 | 2024-04-30 | A 槽原厂；B 槽我们刷 OpenWrt；测时临时 rollback 到 A |
| OpenWrt M1（旧） | 6.18.54 | 2026-10-02（参考 overlay） | 无 LuCI/无 offload；rootfs `3b3888d4…`；已上机验证 |
| OpenWrt M2 | 6.18.54 | 2026-10-02（同 M1 + LuCI/中文/rootfs_data/flow offload/noscan/admin） | rootfs `30b0a1c9…`；**22:16 上机**，首启/二启 16/16；备份 `out-m2-20261230/` |
| OpenWrt M3b（最终） | 6.18.64 | airoha fork `ae8dff00` + kernel `airoha_all` `41736f19`+`90c10c1bc` + mt76 `7e8c58b5` | rootfs `14ce0b10…`；WED/NPU/TSO/LRO/thermal/cpufreq/OpenNPU v8/iperf3/AP-only WiFi 修复；**01:41 上机**，首启/二启 33/33；备份 `m3-work/out-m3a-20261231/`（M3a） |

## 2. LAN endpoint（host ↔ X3 自身 IP；1Gbps 上联）
| 系统 | 工具/文件 | 次数 | 时间(s) | 速率 | CPU（约） | 备注 |
|---|---|---|---|---|---|---|
| stock A | curl GET 256MB | 2 | 32.02 / 33.40 | **8.0 / 7.7 MB/s（64 / 61 Mbps）** | busy ≈0.80（≈1.6 核；softirq 为主） | 4 并发 64MB：43.55s → 5.9 MB/s（更慢）；**CPU 也忙但吞吐只有 OpenWrt 的 ~1/7** → 非单纯 CPU 限制；原因未完全归因（stock 网络栈/工具/链路协商；OpenWrt 下 lan4=1Gbps），仅观测 |
| OpenWrt M1 | uclient-fetch GET 256MB | 1 | 4.48 | **57.1 MB/s（457 Mbps）** | busy ≈0.89（≈1.8 核：user+sys+softirq 797 / 896 jiffies） | 同一 host/文件；M1/M2 一致（CPU 受限） |
| OpenWrt M1 | dd|nc 上传 256MB（→host nc 监听） | 1 | 10.34 | 24.8 MB/s（198 Mbps） | ~1.25 核 | nc/dd 开销大，非严格 |
| OpenWrt M2 | uclient-fetch GET 256MB | 3（+1 次 CPU） | 4.58 / 4.66 / 4.56（5.01） | **55.9 / 54.9 / 56.1 MB/s（447 / 440 / 449 Mbps）**（51.1MB/s） | busy ≈ **0.91**（≈1.8 核；1 次 0.908） | 同 M1 量级；有线 endpoint CPU 受限；`x3_bench.py` 记录 `bench/bench_openwrt_*.json` |
| OpenWrt M3a（WiFi 失败版，冒烟） | iperf3 forward/reverse 5s×1（`bench/bench_openwrt_012520.json`） | 1 | 5.93 / 5.02 | **938.8 / 725.2 Mbps**（0 / 125 retrans；cpu 0.61 / 0.84） | — | 当时 WiFi-scripts 30s 重试负载 0.92；HTTP 64MB 34MB/s 受干扰；仅冒烟 |
| **OpenWrt M3b（最终）** | **iperf3 3.22.2 forward（X3→host）20s×3** | 3 | 20.88 / 20.05 / 20.06 | **941.0 / 941.0 / 941.1 Mbps**（0/0/0 retrans） | busy **0.63 / 0.65 / 0.63**（≈1.26 核） | **LAN 线速 ~941Mbps**；host iperf3 3.12；`bench/bench_openwrt_015232.json` |
| **OpenWrt M3b** | **iperf3 3.22.2 reverse（host→X3）20s×3** | 3 | 20.03 / 20.03 / 20.03 | **826.9 / 751.3 / 787.7 Mbps**（retrans 1094/513/960） | busy **0.89 / 0.82 / 0.82** | 下行受 RX CPU/softirq 限（~750–830）；重传随负载 |
| **OpenWrt M3b** | uclient-fetch GET 256MB | 3 | 6.31 / 6.11 / 5.02 | **40.6 / 41.9 / 51.0 MB/s（324.6 / 335.2 / 408.0 Mbps）** | busy **0.89 / 0.89 / 0.87** | 单流 uclient-fetch CPU 受限；比 M2 55–56MB/s 低（波动；iperf3 证 LAN 线速）；M2 无 iperf3 |

（`x3_bench.py --mode stock --runs 1 --size 64` 已冒烟：64MB 8.78s → 7.29MB/s 58.3Mbps；`bench/bench_stock_215023.json`。）

## 3. WiFi
| 系统 | 2.4G | 5G | 客户端/链路 | 备注 |
|---|---|---|---|---|
| stock A | ra0 ch3 HE40，**286 Mbps**（iwconfig 上限；自动信道） | rai0 ch161，1.201 Gbps（自动信道） | 用户设备连接中 | 原厂 `wifictl` |
| OpenWrt M1 | ch9，20MHz（OBSS 回退；HE40 配置） | ch153 80MHz HE80 | 2.4G `02:88…` MCS7 65Mbps -66dBm；5G `c6…` VHT80 NSS2 585/650Mbps、`d2…` HE80 tx 720.6Mbps、`f6…` HE80 432Mbps；均 authorized | 5G 正常；2.4G 被 OBSS 降 20MHz |
| OpenWrt M2 | **ch9 40MHz（center1 2442）**——`noscan=1` 生效（M1 20MHz） | ch153 80MHz HE80 | 2.4G 2 台 authorized（`02:88…` -65dBm MCS7、`02:99…`）；5G 3 台（`02:66…` VHT80 NSS2 585、`02:77…` HE80 432、`02:55…` HE80 864.8Mbps）；均 authorized；客户端上网正常 | txpower 20/28dBm；DHCP 经 ZTE；ping 网关 0.77ms/外网 19.7ms |
| **OpenWrt M3b** | **ch9 40MHz HE40**（noscan）；`phy0-ap0` BSSID `f0:11:22:33:44:60`；2 台客户端（`02:88…` -66dBm MCS7、`02:99…` -72dBm MCS7） | **ch153 80MHz HE80**；`phy1-ap0` `:38`；客户端 `02:44…` 864.8Mbps HE80 NSS2、`02:66…` 585Mbps VHT80 NSS2（重启后 648.5Mbps） | 2.4G 2 台 + 5G 2 台自动重连；`EAPOL-4WAY-HS-COMPLETED`；ping 网关 0.86ms/外网 17.9ms；客户端上网正常 | `npu_rx`: model 3 port 0 started 1 direct 1；band0 packets 488→964、band1 26,563→29,299（**NPU RX 实际处理客户端流量**）；`wed0/wed1` debugfs；`flowtable ft` 含 phy0-ap0/phy1-ap0 + `.sta*` + flags offload；无 `Hardware flow offloading`；**未做受控 WiFi 吞吐测**（无受控客户端；见 §4 限制） |

## 4. WiFi 吞吐 / 受控客户端（限制）
- 无受控 WiFi 客户端（主机无 WiFi；用户手机/设备不可脚本化）。方案：① `station dump` 链路速率/信号 + `iw dev` 宽度；② 请用户配合用手机/笔记本跑一次测速或 iperf3（记录客户端型号/距离/方向/工具）；③ 若用户不方便，`benchmark.md` 如实写"WiFi 吞吐未测，仅链路速率/关联/上网验证 + 用户观感"，不虚报。**M3 的 WED/NPU offload 验证**至少用内核计数器（`/sys/kernel/debug/airoha_npu/{status,rings,counters}`、`/sys/kernel/debug/ieee80211/phy{0,1}/mt76/npu_rx`、`/sys/kernel/debug/wed{0,1}/txinfo`、`nft list flowtables`、`/sys/kernel/debug/ppe/bind`）在真实/用户流量下观察是否绑定（注：fork 6.18.64 无 `en7523_wifi_fp_*`/`en7523_wdma_bind` 参数，以 npu_rx/flowtable/ppe debugfs 为准）；如可请用户跑一次测速并记录 CPU 变化。

## 5. 路由/NAT + PPE/WED/NPU（限制与计划）
- 现拓扑 X3=AP/bridge，无转发/NAT 路径；PPE flowtable 仅 IP forward。要测"有线 PPE ~890Mbps / WiFi 下载 WED ~100MB/s / 上传 NPU ~58MB/s"需：X3 临时路由器模式（WAN=LAN4 取 192.168.1.x；LAN=lan1..3+WiFi 192.168.2.1/24 + DHCP；`firewall flow_offloading*`）+ LAN 侧受控客户端（笔记本/手机接 X3 LAN 或 Wi-Fi）。
- 可选执行（维护窗口；**需用户同意**）：把 X3 临时切路由模式（WAN=LAN4 DHCP 取 192.168.1.x；LAN=lan1..3+WiFi 192.168.2.1/24+DHCP；`flow_offloading*=1`；步骤见 `M3_acceptance.md §4.1`），用**有线笔记本接 X3 lan1**（必须；WAN 侧 192.168.1.15 管理面不可达）作客户端/恢复通道，跑 `iperf3`（host 在 WAN 侧做 server：`iperf3 -s`；笔记本 `iperf3 -c 192.168.1.15 -t 20` 与 `-R`；同时看 X3 CPU、`nft list flowtables`、`/sys/kernel/debug/ppe/bind`、`/sys/kernel/debug/airoha_npu/{status,counters}`、`dmesg | grep -i 'Hardware flow offloading'`（出现=回退软件））；A/B：`flow_offloading_hw=0/1` 对照；手机可只做下行 HTTP/测速（`http://192.168.1.15:9011/bench256.bin` 或 speedtest）。
- **恢复默认 AP（重要）**：overlay 持久，**单纯 reboot 不会恢复默认**！恢复用 ① `jffs2reset -y`（清 overlay→回首启默认，丢 overlay 配置）或 ② 先备份 `/etc/config` 再还原（`tar -C / -cf /tmp/cfg.tgz etc/config` → 恢复 → reboot）或 ③ `rollback --reboot`→A→`flash --outdir out` 重刷 M3 出厂；恢复后 `postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66` 33/33 + WiFi/客户端恢复。
- 若用户不配合：只做 AP/桥接 + NPU/WED 计数器/CPU 证据并**如实写明"PPE/路由 offload 未实测"**，**不得引用 EX530v 数字当 X3 实测**。
- 若无法安排：如实记录"未测 NAT 吞吐；仅验证配置/计数器/offload 绑定（如有）"，并在 M3 报告写清（EX530v 数字为同 SoC 参考，不是 X3 实测）。

## 6. 其他指标
| 项 | stock A | OpenWrt M1 | M2 | M3 |
|---|---|---|---|---|
| 启动到 SSH/Web 可用 | 原厂 web/telnet | ~40–50s 到 SSH（M1） | 首启 ~35s 到 SSH/overlay ready；二次 ~30s（16/16） | 首启：~15s NPU fw、~27s mt7915e/NPU RX、~30s AP、~35–40s overlay/SSH；二次 ~30s（33/33）；WiFi AP 约 27–30s 起 |
| 空闲内存（MemFree/available） | | ~227MB free / 300MB avail（M1） | M2：/tmp 204MB；/overlay 20.2MB free | M3b：free 327MB（avail 314MB）；/tmp 204MB；/overlay 20.2MB free（用 824K）；load 0.19 | |
| 负载（空闲） | | 0.15–0.45 | | |
| 热/调频 | 无/未知 | 无 | 无 | `thermal_zone0` 38.3–38.7°C（cpu-thermal）；cpufreq 500MHz–1GHz ondemand（当前 900MHz–1GHz） |
| 软件包/功能 | 原厂 | 110 包（无 LuCI） | **141 包**（LuCI/中文/uhttpd/rpcd/admin；无 iperf3） | **149 包**（+iperf3 3.22.2、hostapd（wpa 未启）、NPU fw、kmod-fs-ext4/block-mount、LuCI/中文；WED/NPU/TSO/thermal/cpufreq/OpenNPU v8；**AP-only，STA 不可用**） |

## 7. 结论（2026-12-31 02:00）
- **有线 LAN（host↔X3 自身 IP，经 lan4 1Gbps）**：stock A `curl` ~8.0/7.7 MB/s（64/61 Mbps，CPU 忙 0.80）→ OpenWrt M1/M2 `uclient-fetch` 55–57 MB/s（440–457 Mbps，CPU ~0.9）→ **M3b iperf3 forward 941 Mbps（0 retrans，CPU 0.63）/reverse 751–827 Mbps（CPU 0.82–0.89）**；M3b `uclient-fetch` 40–51 MB/s（单流工具 CPU 受限；iperf3 证线速）。**OpenWrt 较原厂 LAN 吞吐 ~7–14×**（工具不同，均注明；iperf3 仅 M3 有）。
- **WiFi**：M2 2.4G HE40 40MHz（noscan）/5G 80MHz；M3b 同（ch9 40MHz / ch153 80MHz），客户端自动重连、2.4G 2 台 + 5G 2 台、`EAPOL-4WAY-HS-COMPLETED`、station 速率 65Mbps（2.4G MCS7）/585–864.8Mbps（5G HE80/VHT80）；**NPU RX 实际处理客户端流量**（band0 488→964、band1 26,563→29,299 packets；model 3 port 0 started/direct=1）；`flowtable ft` 含 AP+`.sta*` 端口 + flags offload、无软件回退；`wed0/wed1` 注册。**未做受控 WiFi 吞吐测**（无受控客户端；手机/笔记本配合可补测）；**未做路由/NAT 首流 PPE/WED 加速测**（AP/桥接 0 flow 属正常；需用户配合临时路由模式 + 有线笔记本接 lan1 作客户端/恢复通道；不引用 EX530v 数字当 X3 实测）。
- **其他**：M3b 启动 ~30–40s 到 SSH/AP；thermal 38.3–38.7°C；cpufreq ondemand 500MHz–1GHz；free 327MB；`/overlay` 824K/21M；149 包；A 槽 stock 未动；M2 备份可回退。
- **限制**：STA/mesh/adhoc 不可用（AP-only 镜像）；hostapd root-in-ujail（uid0+3 caps+no_new_privs、无 namespace）；UART 20MHz 未实测；PPE/路由加速未实测；受控 WiFi 吞吐未测。

## 8. WiFi 性能修复前后（M3c，2026-12-31 10:07–10:22；受控平板 + 本地/直连测速）
> **方法**：受控客户端 = 小米平板 6S（adb USB 接主机；连 `X3_5G`；160MHz 链路 2401Mbps，RSSI -18~-25dBm；Android 17）。两个本地终点（不经过宽带）：① **经主机** `http://192.168.1.15:9013/auto`（平板→X3 WiFi→X3 bridge→lan4→光猫→主机；256MB down / 48MB up；浏览器 fetch 流；**客户端计时**）；② **直连 X3 本机** `http://192.168.1.13/_wifi_auto.html`（X3 uhttpd；64MB down / 48MB up；不经桥/主机）。原 10:08 前基线用 iPhone（`.114`/`02:55`）与 `.63`/`.153` 历史值；联通 App 值用户提供。**原始日志**：`reports/raw/m3c_wifi_host_bench.log`（主机，含 server 稳态 `up-server` Mbit）、`reports/raw/m3c_wifi_x3_direct.txt`、`reports/raw/m3c_wifi_telemetry.txt`。**注**：短时单流 48/64/256MB（1–5s），有 TCP 慢启动/波动；**没有同客户端同信道同启动的 before/after**（修前平板未测；iPhone 在修后未复测）——以下按"配置/时间"分组，归属依据 boots/`modules.conf`/wireless mtime 与日志时间戳重建；`down/up` 均为客户端计时。

| 时间 | 配置（模块参数/信道宽度） | 客户端/路径 | 下行 Mbps | 上行 Mbps | 说明 |
|---|---|---|---|---|---|
| 02:30–03:48 | **M3b 基线**：`npu_rx=1,wed=1`,80MHz ch153/149, 通用 EEPROM | iPhone 联通 App | 451 | 31.5 | 用户截图；之后仅换 EEPROM：507.5/30.87（03:40，仍 ~31） |
| 02:39–02:49 | 同上 | iPhone 经主机（256/48MB） | 401–500 | 26.8–28.7 | 本地也慢 |
| 03:48 | 同上 | iPhone 直连 X3 | 499.4 | 25.9 | 不经桥/主机 → X3 内 RX 瓶颈 |
| 03:01–03:41 | 同上 | `.63`/`.153` 经主机上行 | — | 5–26 | 多设备一致（部分短包/中断） |
| 10:07:46 | `wed=0,npu_rx=0`,80MHz ch149（配置 ch153，OBSS 选 149；同块） | 平板直连 X3 | 323.1 | 458.2 | 首次直连；uhttpd/down 偏低 |
| 10:08:44 | `wed=0,npu_rx=0`,80MHz ch149（配置 ch153，OBSS 选 149；同块） | 平板经主机 | 555.2 | 387.5 | 修后首轮 |
| 10:11:02/10:11:31 | `wed=1,npu_rx=0`,80MHz ch149（配置 ch153→OBSS 149；同块；10:09 改 wed=1 重启） | 平板经主机 | 487.2 / 532.8 | 273.0 / 321.9 | 上行首轮低（273），次轮 321.9 |
| 10:11:48 | 同上 | 平板直连 X3 | 490.2 | 343.6 | |
| 10:14:37 | **`wed=1,npu_rx=0`,160MHz ch36（M3c 烘入配置）** | 平板经主机 | 527.8 | 351.5 | 10:13 wifi reload 至 HE160 |
| 10:14:53 | 同上 | 平板直连 X3 | 465.3 | 315.7 | |
| 10:15:55 / 10:16:16 / 10:17:26 / 10:17:52 | 同上（同一启动；10:18:33 才改 wed=0 重启） | 平板经主机 | **477.2 / 535.8 / 516.4 / 490.1** | **364.2 / 378.3 / 366.9 / 381.1** | 10:17:52 为 RPS 试验（未改善，已还原） |
| 10:16:32 | 同上 | 平板直连 X3 | 499.9 | 336.9 | |
| 10:21:30 | `wed=0,npu_rx=0`,160MHz ch36（A/B；10:18:43 重启） | 平板经主机 | 492.8 | 338.8 | |
| 10:21:45 | 同上 | 平板直连 X3 | 489.7 | 381.3 | |
| 11:14:25–11:15:19（**M3c 已刷；clean 首启**） | `wed=1,npu_rx=0`,160MHz ch36（M3c 烘入配置） | 平板经主机 | **594.1 / 573.1 / 572.9** | **258.6 / 304.3 / 321.7** | 3 轮；server 稳态 up 348/434/475 Mbit；`reports/raw/m3c_wifi_host_bench.log` |
| 11:18:45（**M3c 二次重启后**） | 同上（持久化后） | 平板经主机 | **597.0** | **268.8** | server 稳态 up 367 Mbit；5G 160MHz 2401Mbps、RSSI -25 |

- **上行结论**：M3b 的 ~26–31Mbps 是 **NPU RX offload 路径**在 AP/桥接模式下的问题（A/B：`wed=1,npu_rx=1` 26–31；`wed=1,npu_rx=0` 273.0–381.1（刷前）/258.6–321.7（刷后）；`wed=0,npu_rx=0` 338.8–458.2；全配置 258.6–458.2）。**`npu_rx=0` 后上行 258.6–458.2Mbps**（刷后 M3c 同配置 258.6–321.7；vs 修前 26–31 ≈ 8.3–12.4×；全配置 8.3–17.6×），本地高于宽带上行 200 → 互联网上行预计受 ISP 200 限制；**修后 iPhone 本地/App、2.4G 上行、互联网 App 值未复测**。`wed=0+npu_rx=1` 未测。
- **下行结论**：修后全配置 **465.3–597.0Mbps**（`wed=1` 经主机刷前 477.2–535.8、刷后 572.9–597.0；直连 465.3–499.9；`wed=0` 80MHz 曾 555.2；160MHz 无增益）；刷后比刷前同配置高 ~40–60Mbps（运行态/后台差异；均单流短测）；AP 桥接下 CPU1 ~92% 单核瓶颈（样本：`reports/raw/m3c_wifi_cpu_sample.txt`；performance governor/RPS/160MHz 无改善）；WED/PPE 硬件路径仅对路由 flowtable 生效；原厂 ~900 靠厂商 `mt_whnat` L2 桥接 offload（stock `lsmod` 有 `mt_whnat`）；**用户要求不切路由模式** → AP 模式下行 ~465–597（典型 477–595）为当前上限；路由模式（WED/PPE，预期 ~800–1000）**未采用/未实测**，不引用 EX530v 数字。
- **原厂 EEPROM 结论**：修正功放表（`txpower_sku`：2.4G 34=17dBm；5G ch36/160MHz 表 28–37，最高 37=18.5dBm；`iw` 法规 2.4G 20 / 5G 23(ch36)–28(ch149) dBm）、把 5G 从通用 EEPROM 的 2 链改 3 链（WIFI_CONF 0x52→0x5b；3T3R 2SS；`Configured Antennas 0x1c`）；信号 -60→-33dBm；**单独换 EEPROM 不修上行**（仍 31/26.8）；保留作 RF 校准/3 链。
- **160MHz**：平板 2401Mbps HE160；`02:44…` 是另一台未识别 HE160 客户端（2401.9Mbps）；**iPhone（`.114`/`02:55`）未在 160MHz AP 下复测**（当前 boot 无其关联日志；此前仅 M3b 80MHz 期见 1200.9 HE-MCS11 80MHz）；**不声称 iPhone 是 80MHz-only**，其 160MHz 行为未验证；平板 160MHz 下无下行增益（CPU 限）。ch36 HE160 冷启动 5G AP ~100–115s（DFS CAC 60s）；160MHz 下未见 OBSS 切 149（旧 ch153/80MHz 时才见 153→149）。
- **证据位置**：`reports/raw/m3c_wifi_host_bench.log`、`reports/raw/m3c_wifi_x3_direct.txt`、`reports/raw/m3c_wifi_telemetry.txt`、`reports/raw/m3c_wifi_cpu_sample.txt`、`reports/audit_m3c_wifi.md`、`patches-m3/wifi-cal/README.md`、`M3_acceptance.md §14`。
- **限制**：短时单流（非 iperf3）；无同客户端同条件 before/after；无 2.4G 受控测；无路由模式；修后 iPhone/App 未复测；M2 无 NPU RX，本结论不解释 M2 观感慢；数值随信号/负载 ±10–20%；不把本地值当互联网值。

## 9. M3d 测速（2026-12-31 13:58 重打包、14:0x 刷入；iperf3 口径；平板小米 Pad 6S，adb USB；5G ch36 HE160 2401Mbps，RSSI -20~-25dBm）
- **方法**：平板端 `iperf3 3.22.2`（从 X3 rootfs 取 iperf3+libiperf+libatomic+libgcc_s+ld-musl，经 `/www/_tab` → 主机 → adb push 到 `/data/local/tmp`，用 musl loader 运行；`./ld-musl-arm.so.1 --library-path /data/local/tmp ./iperf3`）；服务端：主机 `iperf3 -s`（192.168.1.15:5201）或 X3 `iperf3 -s`（192.168.1.13）；`-t 8 -P 1`；下行用 `-R`。**旧"浏览器 256/48MB"法会低估上传**（浏览器 345–381 vs iperf3 581–590），M3c 的 572.9–597.0/258.6–321.7 为浏览器口径，不可与 iperf3 直接比。
- **AP 桥接（M3d 最终态，`wed=1,npu_rx=0`，160MHz，经主机）**：**下行 499–637（典型 500–550）**、**上行 485–596**（多轮：502/590、548/585、535/593、508/537、637/596）。MaoFan collector 开/关 A/B 无系统差异。
- **2.4G（ch9 HE40，573Mbps 链路，RSSI -21）**：**下行 241 / 上行 287**（平板 iperf3，经主机）。
- **X3 本机（同内核基线，供上限参考）**：X3→平板 **599–612**（WiFi TX only）；平板→X3 **664–705**（WiFi RX only，波动 375–705）。
- **路由模式对照（临时切：lan4=WAN 192.168.1.13，br-lan=192.168.2.1 NAT；M3c 内核；已还原）**：下行 **510–533**、上行 **581–590**；`flow_offloading_hw=1` 与 `=0` 吞吐相同（510/530、581/582）；`PPE offload setup completed successfully`、`flows` 有 L4 绑定（`etype=0181 … fp=3 ch=7`），但 CPU 仍 ~90% → **路由模式/硬件 flowtable 不给 WiFi 路径加速**。
- **tc flower L2 桥接 offload 试验（M3d 内核+tc；结论：无效）**：`tc qdisc add dev eth0 clsact` + `tc filter add dev eth0 ingress protocol all pref N flower indev eth0 skip_sw src_mac <LAN源> dst_mac <客户端> action mirred egress redirect dev phy1-ap0`；规则 `in_hw in_hw_count 1`；`/sys/kernel/debug/ppe/flows` 可见 `BND L2B` 流（`ib2=…0261 data=007f3800 fp=3 ch=7`）；但 LAN→WiFi 实测 **393–512Mbps（有规则）vs 441–580（无规则基线）**，无增益；`/sys/kernel/debug/ppe/entries` 无 L2 硬件命中条目（EN7523 的 L2 流依赖 CPU UNHIT 路径触发 subflow commit，实测未形成硬件转发）。→ 守护/规则已从镜像移除；tc+模块保留。
- **结论**：AP 模式（以及路由模式）下行都停在 **~500–640Mbps**；原厂 AP 模式 ~900 靠闭源 `mt_whnat` 的 L2 桥接 offload（stock `lsmod` 有 `mt_whnat`）；开源 fork 中无等价实现（mt76 仅 mt7615 注册 `airoha_whnat_register_tx`；mt7915/7916 无 WHNAT TX；WED 仅 PPE→WiFi 路由流）。本轮验证的 tc L2 规则与路由 flowtable 均未带来增益，故 **900 未达成**；如实记录。

- **补充（15:00–15:20，L2 绑定追因，测试内核 m3d3，已回退 M3d）**：修复 EN7523 的 L2 流不绑定（`airoha_ppe_foe_insert_entry` 对 7523 提前 `goto unlock`）与子流提交沿用硬件槽包类型（把 L2 流提交成 IPv4 5T 0-tuple）两个缺陷后，`/sys/kernel/debug/ppe/bind` 出现正确的 `BND L2B` 条目（`etype=00c1 data=007f3800 ib2=00000261 fp=3 nbq=1 ch=7`，WED 输出），但**硬件仍不命中**（同一 MAC 对每次 miss 报不同 hash 槽，commit 落在多槽；帧继续走 CPU，`hit=0`），实测 **下行 472–485Mbps（无增益）**、CPU1 ~85%。→ L2 bridge FOE 在 EN7523 硬件侧不按软件 hash/槽位工作，仅驱动绑定无法打通；补丁与记录见 `patches-m3d/airoha_ppe-l2-bind.patch`、`patches-m3d/README.md §6`；测试镜像已回退，设备 = M3d 正式镜像（postcheck 33/33）。

- **证据**：`reports/raw/m3d_*.log`（本轮原始输出另存）、`reports/audit_m3d_wifi.md`；`patches-m3d/README.md`（tc/内核配置/L2 试验记录）。

## 10. M3e 测速与 RX 合并（2026-12-31 16:2x 刷入；iperf3 3.22.2，平板小米 Pad 6S，5G ch36 HE160 2401Mbps）

- **RX 合并（内核 7523 rx_coal 16 帧/80µs）**：irq36 空闲 51/s；iperf3 -R 8s 窗口：**22,998 / 23,750**（≈2,874 / 2,968 次/s）；M3d 基线（同一 irq36，5G 507Mbps 时 8s ≈54,186 = 6.8k/s；早前多次 11.1k/s）→ **中断率降 2.4–3.8×**（CPU0 irq 占用同步下降；吞吐无变化）。
- **AP 桥接吞吐（M3e）**：下行 4 轮 **404 / 502 / 570 / 459**（另 390/398，环境方差大）、上行 2 轮 **622 / 593**；M3d 同口径下行 499–637（典型 500–550）、上行 485–596 → 同量级、无回归（合并只降中断不增吞吐）。
- **组网实测（M3e）**：访客 4 BSS（2.4G 立即、5G 等 CAC 60s），平板连 `X3-Guest` 得 192.168.1.246 ping 通；STA `x3-mode wwan X3 change-me-wifi 2g psk2` 关联光猫 2.4G（02:33:44:55:66:77），wwan DHCP 192.168.1.70、默认路由仍 br-lan、ping 网关 1ms；路由模式 `x3-mode router --wan-admin`：平板 192.168.2.168、NAT iperf 275Mbps（2.4G）、`confirm`+`ap` 恢复；自动回退（未 confirm 5 分钟）验证通过（见 M3_acceptance §16）。
- **结论不变**：AP 下行仍 ~400–570Mbps（原厂 ~900 靠闭源 mt_whnat，未复刻）；本轮收益 = 组网能力 + 中断率降低 + L2 绑定修复（实验用）。

## 11. M3f（2027-01-01）：900 达成（tc-flow offload 生效）—— 稳态 940–942 Mbps
**口径**：平板小米 Pad 6S（5G ch36 HE160，link 2401Mbps，RSSI -20~-25dBm）；主机 iperf3 -s；平板 `iperf3 -c 192.168.1.15 -t N -P 1 -R -i 2`（`-R`=主机→平板=**下行**）；**在 iperf 启动后 1.5–3s 加 tc-flower 卸载规则**——该规则触发 7523 的 IPv4 5T FOE 绑定（ht0 槽），之后硬件转发。**完整可照抄命令**（`src_mac`/`dst_mac` 必填：非 v1 的 `flow_offload_replace` 要求合法 `data.eth`，缺 MAC → `-EINVAL`；`<dport>` 从主机 `ss -tn | grep 192.168.1.143` 取（平板 iperf3 客户端的端口；定端口可用 `--cport 40000`）：

```sh
# on X3 (root):
for m in act_mirred cls_flower sch_ingress; do insmod /lib/modules/6.18.64/$m.ko; done
tc qdisc add dev eth0 clsact
tc filter add dev eth0 ingress protocol ip pref 1 flower indev eth0 skip_sw \
  src_mac 02:11:22:33:44:55 dst_mac 02:aa:bb:cc:dd:ee ip_proto tcp \
  src_ip 192.168.1.15 dst_ip 192.168.1.143 src_port 5201 dst_port <dport> \
  action mirred egress redirect dev phy1-ap0
# 清理：tc filter del dev eth0 ingress pref 1; tc qdisc del dev eth0 clsact; rmmod cls_flower sch_ingress act_mirred
```

**边界（如实，2027-01-01 审核补充）**：① 只对 **IPv4 5T** 生效（IPv6/3T/L2 无 offload，走 CPU）；② 只对**下行**（`-R`）有效；③ 规则**逐连接钉死 5 元组 + 两个 MAC**，普通浏览/多连接不自动覆盖；④ 流空闲约 60s → 硬件 UNBIND → M3f/M3h **不再重绑**（永久回落 CPU），M3i 已修（实测重绑成功）；⑤ 重启/删规则后失效；⑥ 需要 root SSH 在 X3 上敲；⑦ AP 桥接不走 nft flowtable（见 M3_acceptance §19 限制）。
| 轮次 | 时长 | 稳态（2s 间隔，末 3 窗） | 全程均值 | 备注 |
|---|---|---|---|---|
| 1 | 30s | **942 / 941 / 942** | 809 | 0-2s 431 → … → 12-14s 898 → 14-16 916 → 16-18 936 → 18s 起 ~940 |
| 2 | 24s | **941 / 940 / 941** | 854 | 660→653→746→825→868→883→920→930→933→941→940→941 |
| 3 | 24s | **942 / 942 / 938** | 836 | 592→551→713→805→864→898→916→935→939→942→942→938 |
| 原厂 stock（对照） | — | 897–932 | — | 2026-12-31 devmem 现场实测 |
| M3e（对照，无 offload） | — | 404–570 | — | 之前各轮 |
- irq36：offload 生效后 1400–2282/s（CPU 路径时 6000–7200/s）。
- `flows`：`hash=0100 / 01c8 / 004c BND IPv4 5T`（= 原厂 ht0 槽 V = 4*fold7(...)）。
- **说明**：稳态约 938–942（多数 940–942）≥ 900 ✓；均值被起始 ~8–10s 的 CPU 阶段（规则未加/流未绑定 → TCP 回退）拖低；加规则越早爬坡越短。**不加卸载规则时仍为 CPU 路径 ~400–570**（fw4/nf_flow_table 自动卸载未验证）。
