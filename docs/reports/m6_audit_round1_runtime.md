# M5 Round-1 独立真机运行时与性能/行为深审报告（audit2-runtime，状态: COMPLETE）

- 测试窗口（主机时间）：2027-01-02 10:28 CST 起
- 目标设备：雷神 X3 OpenWrt（`192.168.1.13`，AP 桥接模式，`br-lan` = lan1–lan4 + phy0-ap0 + phy1-ap0）
- 内核 / 固件：`Linux 6.18.64 #43 SMP Sat Jan 2 03:18:26 CST 2027`（ARMv7 Cortex-A53 `0xd03` rev 4，**2 核**，非 4 核）
- 受测二进制 sha256：`70c73e95c4c6fc72e00b382cd8274d27ba07fc23dcae1dca7425fb59f145cf2c`（与 `/tmp/m3k/x3-offloadd.strip.final`、`.strip.v63` 完全一致；对应源码 `/tmp/m3k/x3-offloadd.c`，39051 字节，mtime `2027-01-02 03:41:04`）
- 受测配置 sha256：`262eb4ed9ef608c4a3bc503546da22ed8a53377f0573278b7ad3e624ac7d278f`（`min_tcp=1 min_udp=1 single=1 collapse_mbps=120 collapse_secs=3 diag=0`）
- 平板：`adb -s TABLET-SERIAL`，SSID `X3_5G`，MAC `02:aa:bb:cc:dd:ee`，IP `192.168.1.143`（5GHz ch36 160MHz，协商 2401Mbps）

---

（以下为边测边追加的实测记录，问题分级汇总见文末“问题汇总（P0–P4）”。）

---

## 7. 遗留服务 / 后台进程 / 接口 / 内核日志隐患盘点（只读，已完成）

证据文件：
- `runtime_raw/t7_inventory.txt`（`ps w`、`netstat -tulpn`、`tc filter` 基线、`brctl show`、nft chain/flowtable、`dmesg` tail100 与关键字过滤、`/sys/kernel/debug/ppe` 文件列表与大小、内核 cmdline 与 `airoha_eth` 参数）
- `runtime_raw/t7_extra.txt`（`nft -a`、`flow_offloading` 配置、历史 start/stop/reconcile/backoff 日志、ARP/邻居表、`odhcpd` 配置）
- `runtime_raw/baseline_x3_daemon.txt`、`runtime_raw/hz_fdb_ppe_pre.txt`

### 7.1 进程与监听端口
- **X3 常驻用户态进程**（`ps w`）仅 22 个正常系统/固件服务：
  - `procd`、`ubusd`、`urngd`、`logd`（`-S 128`，128KiB ring buffer）、`rpcd`、`dropbear`（`:22`，LAN）、`ujail` 包裹的 `hostapd`/`wpa_supplicant`、`hostapd`、`wpa_supplicant`、`netifd`、`odhcpd`（PID 1877，正在运行但 `netstat -ulnp` **没有 547 端口监听**——因为 `ra=disabled`、`dhcpv6=disabled` 且 `maindhcp=0`，odhcpd 空转未绑 DHCPv6 套接字，属无害冗余进程）、`uhttpd`（`:80`，**没有监听 443/HTTPS**）、`dnsmasq`（`127.0.0.1:53` 和 `192.168.1.13:53` 及 br-lan IPv6 地址 `:53`）、`ntpd`（未监听 `:123`，client-only 模式）、`x3-offloadd`（PID 2655）、`maofan-collector`（PID 2399，`/usr/bin/ucode /usr/share/maofan/collector.uc`，VSZ 2044KB / RSS 1852KB，官方流量统计服务，非测试残留）。
  - **无任何测试残留进程**：没有 `x3eg`、`x3spray`、`iperf3`（设备本机未跑）、`http.server` 等。X3 监听端口仅有 `22/tcp`、`80/tcp`、`53/tcp+udp`（DNS 绑在 `0.0.0.0`/`::` 通配或 br-lan 地址上，但当前为 AP 模式单 LAN，`eth0` 上行口未直接配置 IP，WAN 暴露风险面由 AP 拓扑决定，比路由模式小）。
  - **注意**：`/etc/config/firewall` 里 **`option flow_offloading '1'` 且 `option flow_offloading_hw '1'` 同时开启**，这导致 `fw4` 无条件生成 `meta l4proto { tcp, udp } flow add @ft`（详见第 4 节实测：当前 AP 桥接下未触发，但拓扑/防火墙一跳转发下存在隐患）。
  - 无僵尸进程（`Z` 状态计数 0）。曾发现 PID 7097（`sh -s`，PPID=1，utime=9286 jiffies）——核查后确认是**本次审计脚本自己在 02:33 运行时留下的孤儿测试 shell**（它在跑内置循环，导致当时 `/proc` 全局 fork 率看起来偏高），已由本审计员 `kill -9 7097` 清理（证据见 `runtime_raw/clk_tck.txt` 后续排查输出）；当前仅剩当次 ssh 会话自身的 `ash -c`。
- **PPE `regs` 观察（`runtime_raw` 补充）**：
  - `/sys/kernel/debug/ppe/regs` 显示 `x3_ka_dropped=435223`（`x3_drop_ka=1` 模块参数生效，PPE keepalive 包丢弃计数），`flows=15`、`foe_entries=32768`、`sram_entries_per_ppe=512`、`sram_entries=7 / dram_entries=4 / stats entries=0`（dmesg `[153.914281]`：`Configuring PPE 0: SRAM entries 7, DRAM entries 4, stats entries 0`）。

### 7.2 dmesg 检查
- `dmesg` 关键字统计：`warn=0, error=0, oom=0, drop=0, timeout=0, beacon=0, fail=2, ring=17`。
  - `fail=2` 分别为：`check access for rdinit=/init failed: -2, ignoring`（内核启动正常 fallback）与 `mt7915e 0000:01:00.0: eeprom load fail, use default bin`（**mt7915e PCI 0000:01:00.0 读 EEPROM 失败回退 default bin**，但随后正常加载 WM/WA 固件与 PPE device model 3）。
  - `ring=17` 全部是 `Registering SWP...`、`kworker/R-ring*` 名字或 `mt7530` 子串误命中（`grep -i ring` 匹配 `registering`/`bringing`），**没有任何 DMA ring / RX timeout / PPE drop 风暴 / watchdog 报错**。
  - dmesg 时间线（**重要，与第 2 节直接相关**）：
    - `[48.487] eth0 Link is Up - 10Gbps/Full`
    - `[51.823] br-lan: port 5(phy1-ap0) entered forwarding state`（5G 先 up，但随即 disabled）
    - **`[112.742] br-lan: port 5(phy1-ap0) entered forwarding state`（5G 在 ~112s 才稳定 forwarding）**
    - **`[124.201] br-lan: port 6(phy0-ap0) entered forwarding state`（2.4G `phy0-ap0` 在 ~124s 才 forwarding！）**
    - `[153.969] airoha-eth: PPE offload setup completed successfully`（PPE offload 到 153.9s 才 setup 完成）
    - 守护 `start` 日志：`x3-offloadd[55]: start iface=eth0 aps=phy1-ap0 pref=200-247 threshold=262144 ttl=60 min_tcp=1 min_udp=1 single_guard=1 guard_min=120 guard_secs=3 diag=0 ipv6=1`（monotonic 秒 `55`，墙上时刻 `01:58:14`；从 procd 启动到打印 start 隔了 ~55s，说明 procd 实例在 boot 早期拉起，可能在 `phy0-ap0`（124s）和 `phy1-ap0`（112s）稳定之前 `refresh_sta` 首次运行时只看到了 `phy1-ap0`（当时 51s 短暂 up 了一下）。

---

## 4. AP 桥接模式下 nft flowtable 是否抢流量 / 冲突验证（已完成）

证据文件：`runtime_raw/t4_t5/snap_all.txt`、`runtime_raw/t4_t5/iperf_out.txt`

### 测试方法
平板（`192.168.1.143`，MAC `02:aa:bb:cc:dd:ee`，连接 `phy1-ap0`）跑本地 14s `iperf3 -c 192.168.1.15 -R -t 14 -P 1`，前（pre 02:36:07）、中（mid1 02:36:11、mid2 02:36:16）各抓一次 `nft list chain inet fw4 forward`、`nft list flowtable inet fw4 ft`、`/proc/net/nf_conntrack`、`tc filter show dev eth0 ingress`、接口计数器与 `/sys/kernel/debug/ppe/entries`。

### 原始数值与结果
1. **吞吐量与卸载确认**：
   - iperf3 结果：`14s 收 1.48 GBytes，912 Mbits/sec sender / 911 Mbits/sec receiver，Retr=0`。
   - 接口计数器增量：
     - pre→mid1（~4s，实际 `sleep 4` 后含抓包开销约 5.3s）：`eth0 rxb` `1182519755 → 1689404901`（**+506.9 MB**），`lan4 rxb` `1187645442 → 1696711486`（**+509.1 MB**），而 **`br-lan rxb` 仅 `2444897 → 2445105`（+208 B，见 mid2 附近值）**、`phy1-ap0 txb` `155771402 → 157879972`（**+2.1 MB**，与 500MB 差 240 倍）！
     - mid1→mid2（约 6.4s）：`eth0 rxb` 再 **+639.2 MB**，`lan4 rxb` 再 **+641.0 MB**，`phy1-ap0 txb` 仅 **+1.14 MB**。
     - 这直接证明：**下行流量从 `lan4`（对端有线口）进入后，在 DSA `eth0` ingress 被 PPE/tc-flower `mirred egress redirect dev phy1-ap0` 硬件卸载直转 5G AP，完全不经过 Linux bridge `br-lan` 协议栈转发**（`br-lan` 计数器几乎零增长，`phy1-ap0`  netdev 软件 TX 计数器也几乎不涨，因为 mirred 硬件卸载路径由 PPE 直发 mt76/无线队列，不计入 `phy1-ap0` 普通 `dev_queue_xmit` 统计）。
2. **nft flowtable 是否抢流量**：
   - `nft list chain inet fw4 forward` 中规则：`meta l4proto { tcp, udp } flow add @ft` **存在**（handle 170），且 `nft list flowtable inet fw4 ft` 显示 `hook ingress priority filter; devices = { lan1..lan4, phy0-ap0*, phy1-ap0* }; flags offload; counter`（注意：**此固件 nftables 打印 flowtable 定义时不显示每条规则的 packets/bytes 计数器，只显示 `counter` 关键字；flowtable 里也没有缓存条目**）。
   - `conntrack`：`ct_total` pre=29、mid1=27、mid2=26，`grep -c HW_OFFLOAD /proc/net/nf_conntrack` **pre/mid1/mid2 全部为 `0`**！且 `grep 192.168.1.143 /proc/net/nf_conntrack` **无任何该平板的 conntrack 条目**（桥接未过 netfilter conntrack）。
   - 原因核查：
     - `lsmod` 确认 **`br_netfilter` 未加载**（`/sys/module/br_netfilter` 不存在，`ls /proc/sys/net/bridge` 不存在），nftables `inet fw4 forward` 链挂在 **L3 forward hook**，AP 桥接流量只在 L2 `br-lan` 内二层转发，**永远不会进入 nftables `inet` 的 `forward` hook**。
     - 所以 AP 桥接模式下，虽然 fw4 里 `flow add @ft` 规则和 `flowtable ft`（含 lan1–4 与 phy*-ap0）都在，**桥接流量不会命中它，`[HW_OFFLOAD]` 恒为 0，`conntrack` 不增长，与守护的 `tc-flower` offload 互不干扰、无冲突**（本项通过，非 bug）。
   - **风险提示（跨模式/拓扑条件性，见问题汇总 P3 观察项）**：`flow_offloading '1'` + `flow_offloading_hw '1'` 处于开启状态，而 `flowtable ft` 的 devices 包含 `lan1–lan4` 与 `phy1-ap0`/`phy0-ap0`，`hook ingress` 位于 ingress qdisc 层。**如果未来有流量经过 L3 `inet forward`（例如临时切路由模式、桥接口被当路由口、或有人开了 `br_netfilter`），fw4 的无条件 `flow add @ft` 与守护的 tc-flower `mirred redirect` 会争抢同一批流**，nft flowtable 一旦被 conntrack 命中就会加 `[HW_OFFLOAD]` 并绕过守护的 `single`/`min_tcp`/TTL 治理。当前 AP 桥接模式下实测安全（计数器与 conntrack 均证实未抢）。

---

## 5. PPE `entries` 统计字段现场核查（只读，已完成）

证据文件：`runtime_raw/t5_ppe/samples.txt`、`runtime_raw/t5_ppe/iperf20.txt`、`runtime_raw/hz_fdb_ppe_pre.txt`

### 测试方法
平板执行 `iperf3 -c 192.168.1.15 -R -t 20 -P 1`（平均 `809 Mbits/sec`，Retr=427，确认硬件卸载生效），在第 ~2s、~7s、~12s 各采样一次该流在 `/sys/kernel/debug/ppe/` 下的 `entries`、`flows`、`raw` 行，只读操作，未触碰写接口。

### 原始数值（索引 `001f4`，目的端口 `43218`）
| 采样 | epoch（X3 date +%s） | `entries` 行关键字段（首尾） | `flows` 行 `ib1` 字段 | `raw` word0 | `raw` word8/word9 |
|---|---|---|---|---|---|
| 1 | 1798857766 | `001f4 BND IPv4 5T orig=192.168.1.15:5201->192.168.1.143:43218 ... ib1=20000aa5 ib2=00000261 ... packets=0 bytes=0` | `ib1=20008aa5` | `20008aa5` | `00000000 00000000` |
| 2 | 1798857771 (+5s) | `001f4 BND ... ib1=20000aaa ib2=00000261 ... packets=0 bytes=0` | `ib1=20008aaa` | `20000aaa` | `00000000 00000000` |
| 3 | 1798857776 (+10s) | `001f4 BND ... ib1=20000aaf ib2=00000261 ... packets=0 bytes=0` | `ib1=20008aaf` | `20008aaf` | `00000000 00000000` |

对应的固定字段：
- `entries` 完整格式（行 1）：`001f4 BND IPv4 5T orig=192.168.1.15:5201->192.168.1.143:43218 new=192.168.1.15:5201->192.168.1.143:43218 eth=02:11:22:33:44:55->02:aa:bb:cc:dd:ee etype=00c0 data=007f3800 vlan=0,0 ib1=20000aa5 ib2=00000261 packets=0 bytes=0`
  - 行内字段顺序：`index`, `BND`, `IPv4 5T`, `orig=`, `new=`, `eth=`, `etype=`, `data=`, `vlan=`, `ib1=`, `ib2=`, **`packets=`（倒数第 2 个字段，恒 0）**, **`bytes=`（最后 1 个字段，恒 0）**。
- `flows` 完整行（s1）：`cookie=cafae800 hash=01f4 BND IPv4 5T flow_type=0 orig=192.168.1.15:5201->192.168.1.143:43218 new=192.168.1.15:5201->192.168.1.143:43218 ib1=20008aa5 ib2=00000261 data=007f3800 fp=3 fqos=1 fast=0 nbq=1 ch=7 qid=0`
  - **`flows` 文件中根本没有 `packets=` / `bytes=` 字段**，只打印到 `cookie/hash/BND/flow_type/orig/new/ib1/ib2/data/fp/fqos/fast/nbq/ch/qid`。
- `raw` 第 `001f4:` 行（16 个 32-bit word，64B FOE entry）：
  - s1: `20008aa5 c0a8010f c0a8018f 1451a8d2 00000261 c0a8010f c0a8018f 1451a8d2 00000000 00000000 007f3800 00c00000 02aabbcc ddee0000 11223344 55660000`
  - s2: `20000aaa c0a8010f c0a8018f 1451a8d2 ...`（word1–word15 与 s1 逐字节完全相同）
  - s3: `20008aaf c0a8010f c0a8018f 1451a8d2 ...`（word1–word15 与 s1 完全相同）

### 结论与给内核审计员的分析
1. **确认在大流量已绑定流（809 Mbps 持续 20s）上，`entries` 的 `packets=` 与 `bytes=` 三次采样始终为 `0`**。
2. **根因证据链**：
   - 64B FOE entry 的 16 个 raw word 中，除了 **word0（`ib1` 字段来源）低 5 bit/部分位在变化**（`0x8aa5 → 0x8aaa → 0x8aaf`，增量 `+5`，像是 **FOE entry 的 age/keepalive 心跳位或时间戳低位**，每次 PPE 命中 keepalive 刷新）之外，**其余 word1–word15 全部恒定，word8/word9 恒 0**。
   - dmesg 明确显示 **`stats entries 0`**（`Configuring PPE 0: SRAM entries 7, DRAM entries 4, stats entries 0`），即 **airoha PPE 驱动没有分配 PPE statistics 表项（FOE stats table 数量为 0）**。
   - 因此 `entries` 打印的 `packets=0 bytes=0` 是因为 **驱动读的是未分配/未启用的 stats entry（或 FOE entry 中并不存在的计数偏移）**，不是业务没走 PPE（业务 809Mbps 确实走了 PPE，eth0 rxb 增长 ~428MB/5s 而 phy1-ap0 txb 几乎不动）。
3. 另外注意到一个显示不一致细节：`entries` 里打印的 `ib1=20000aa5`（bit15=0）与 `raw` word0（`20008aa5`，bit15=1）以及 `flows` 里 `ib1=20008aa5` 相差 `0x8000`（bit15）——`entries` 格式化 `ib1` 时可能把 bit15 状态位（例如 BND/age 状态位）清掉后再打印，或取自 entry 的不同字段位置。供内核审计员对照驱动 `ppe_debugfs` 打印代码核实。已同步发给 `audit2-kernel`。


### 5.4 内核侧交叉确认补充（来自 `audit2-kernel` 源码核对）
- `airoha_ppe_debugfs.c:205` `struct airoha_foe_stats64 stats = {};` 栈上清零，`:271` 调 `airoha_ppe_foe_entry_get_stats()`，而 `airoha_ppe.c:2381-2383` 在 `ppe_num_stats_entries <= 0` 时直接 return；EN7523 `soc->ppe_stats_entries = 0`（`airoha_eth.c:9421`）且本内核 `.config` **`# CONFIG_NET_AIROHA_FLOW_STATS is not set`**（`airoha_ppe.c:95` 返回 `-EOPNOTSUPP`）。因此 `stats` 永远是全 0，**根本没去读 64B FOE entry 的字段**（没有越界、没有读错 MAC/tuple）。
- 原厂 EN7523 计数走独立 ACNT/FE 计量窗口（FE base + `0xe50` / `0x2000` 组），64B FOE entry 本身不存包/字节计数；驱动当前未实现 ACNT 读取。raw word0 的 `0xaa5→0xaaa→0xaaf`（每 5s +5）是 **硬件按 1Hz 更新的 timestamp 低位**，bit15 是 KEEPALIVE 位，不是流量计数器。驱动 `flow_offload_stats` 走 FE SRAM 窗口读硬件刷新的 `ib1`，因此 nft flowtable `lastused` 不受 `packets/bytes=0` 影响。

---

## 1. 守护 CPU / 内存 / 子进程 fork 开销画像（已完成 a/b/c；RSS 高流转对比见第 6 节联动）

### 测量方法与精度校准（重要，避免常见误测）
1. **`CLK_TCK` / `HZ`**：设备 BusyBox 无 `getconf`（`ash: getconf: not found`），通过 `/proc/stat` 首行 2 CPU 总 jiffies 增量与 `/proc/uptime` 墙钟对比校准：10s 实测 `sys_dj_2cpu ≈ 9960`，`HZ = dsys_j / (2*wall_s) ≈ 99.2–99.6`，即标准 **`HZ = 100`（1 jiffy = 10 ms）**。因此按题目公式 `cpu_percent_one_core = delta_jiffies / (T * 100) * 100`，双核占比再除以 2（实测 **`nproc` 口径 `/proc/cpuinfo` 只有 processor 0 和 1，共 2 个 ARM Cortex-A53 核，不是 4 核**；`scaling_governor=ondemand`，max 1.0GHz，空闲 850MHz）。
2. **CPU 三层口径**（同时记录并交叉核对）：
   - 主线程自身 CPU：`/proc/<pid>/stat` 的 `utime+stime`（字段 14+15，命名变量解析已核对原始 stat 字段顺序）。
   - 已回收子进程 CPU：`/proc/<pid>/stat` 的 `cutime+cstime`（字段 16+17）。
   - **cgroup 总 CPU（含所有 fork 子进程与守护全程，微秒级精度、无 10ms 量化噪声）**：`/sys/fs/cgroup/services/x3-offloadd/instance1/cpu.stat` 的 `usage_usec`（实测与 `utime+stime+cutime+cstime` 高度吻合，差 <1%）。
3. **fork 计数方法（为何不用全局 `ps` 或全局 `/proc/loadavg` last_pid）**：
   - 实测发现本内核 **没有挂载 `/proc/<pid>/task/<tid>/children`（`CONFIG_PROC_CHILDREN` 未开）**，且 `CONFIG_PROC_PAGE_MONITOR` 相关接口受限；多审计员并发 ssh 下全局 PID 增量噪声极大（有一次 30s 内全局新增 7429 个 PID，大部分是别的审计员 ssh `sh -c` 的 fork）。
   - 因此采用纯 ash 内建零 fork 循环，以约 **14 ms 以内的高频轮询守护所在 cgroup 的 `cgroup.procs`**（`/sys/fs/cgroup/services/x3-offloadd/instance1/cgroup.procs`，每次轮询读取毫秒以下），记录出现的所有非主进程 PID 的首次出现时间（去重），并读取其 `comm` 与 `cmdline`。由于 `popen`/`run_tc` 子进程平均存活 ~10ms，30s 采样切片验证对 3 个 `iw`/`refresh_sta` 子进程的捕获完整（例如 idle 三次 `refresh_sta` 恰好捕获 `3+3+3=9` 个 PID，切片列表 `[..., 3, ..., 3, ..., 3]` 对应 `1 iw dev + 2 iw station dump`）。
4. 原始数据：`runtime_raw/t1/idle_a_v2.txt`（及首轮 `idle_a_clean.txt`）、`runtime_raw/t1/one_tcp_b_v2.txt`（及首轮 `one_tcp_b.txt`）、`runtime_raw/t1/diag1_c.txt`、`runtime_raw/t1/diag1_logread_sample.txt`、`runtime_raw/t1/diag1_restart.txt`、`runtime_raw/t1/diag0_restore_restart.txt`。

### 1.1 三组核心实测数值汇总（30s / 30s / 20s）

| 场景 | 窗口 (s) | `utime+stime` 增量 (jiffies) | **主线程 CPU（单核 %）** | 主线程 CPU（双核 %） | `cutime+cstime` 子进程 CPU (jiffies / 单核 %) | **cgroup 总 CPU（单核 %）** | 捕获守护 fork 子进程数（频率） | RSS 前→后 (kB) | fd 前→后 |
|---|---:|---:|---:|---:|---|---:|---|---:|---|
| **(a) 完全空闲/无单流 TCP 触发 `rate_check`**（`diag=0 min_tcp=1 single=1`，环境规则近 0） | 30.00 | 14 (`ut=7, st=7`) | **`14/3000*100 = 0.47%`** | `0.23%` | 8 / `0.27%` | **0.68%** (`cg_usec=202,824`) | **9 个 = 0.30 次/s**（全为每 10s 一次的 `refresh_sta`：每次 3 个 `iw`；`rate_check` 0 次；另摊销 `reconcile` ~0.017 次/s） | 444 → 444 | 4 → 4 |
| **(b) 平板 1 条已安装 TCP 流高速运行**（`iperf3 -R -P1` 933 Mbps，`single=1` 已激活 `rate_check`） | 30.00 | 99 (`ut=28, st=71`) | **`99/3000*100 = 3.30%`** | `1.65%` | 70 / `2.33%` | **5.63%** (`cg_usec=1,689,501`) | **71 个 ≈ 2.37 次/s**（稳态 **2.0 次/s `iw`**：每 1s 对 `phy1-ap0` 和 `phy0-ap0` 各跑 1 次 `iw station dump`；另叠加 `refresh_sta` ~0.3 次/s 与 `reconcile` 1 次/60s） | 444 → 444 | 4 → 4 |
| **(c) 临时 `diag=1`、完全无已装流空闲**（重启守护加载 `diag=1`，20s 后已恢复 `diag=0`） | 20.00 | 22 (`ut=7, st=15`) | **`22/2000*100 = 1.10%`** | `0.55%` | 38 / `1.90%` | **3.01%** (`cg_usec=601,207`) | **46 个 = 2.30 次/s**（`[0,2,2,...,5,2,...,5]`，即使 `rules=0 add=0` 也每秒 fork 2 个 `iw`） | 424 → 424 | 4 → 4 |

交叉验证（首轮独立 30s `idle_a` / `one_tcp_b`）：首轮 `idle_a` 30s 中环境另一 STA 有 1 条已装 TCP 流使 `rate_check` 部分时段激活，`dj=42`、`cg_usec=564,689`（1.88% 单核）；首轮 `one_tcp_b` 30s `dj=123`（4.1% 主线程）、`cg_usec=2,005,698`（6.69% cgroup 总 CPU），量级与第二轮完全一致，重复性好。fd 在每次 `popen` 期间短暂打开 1 根 pipe（瞬时 +1 fd），退出后稳定回到 **4 个**（`0->/dev/null, 1->pipe:[4235], 2->pipe:[4236], 3->socket:[4555]` AF_PACKET），10 分钟级观察前后均 **4 个**，**无 fd 泄漏迹象**。

### 1.2 关键发现与根因分析

- **发现 1（优化/架构开销）：已卸载的大流量仍然每个包都进守护用户态 `AF_PACKET`，主线程 CPU 随包速（pps）线性增长，与是否已装规则无关。**
  - 证据：(b) 中平板 1 条 TCP 流 933 Mbps（`3.69 GB/34s`，包长约 1514B → 约 **7.5 万 pps**）在硬件 PPE 卸载期间，主线程 `st_d`（system）从空闲 7 jiffies 涨到 **71 jiffies**、`dj_main` 到 99 jiffies（3.30% 单核）；cgroup 每秒 CPU 稳定在 ~53–57ms。若在低带宽但小包密集场景（如 200 kpps UDP 小包），`handle_frame` + `recv` 在 Linux `__netif_receive_skb_core` 中 `ptype_all`（AF_PACKET）投递发生在 `sch_handle_ingress`（tc-flower）**之前**，因此 tc 规则把流量卸进 PPE 后，副本仍会送往 AF_PACKET socket，守护仍要 `recv` + 解析以太/IP/L4（`handle_frame` 只对非 STA MAC 和畸形包提前 return，匹配 STA 的每个包都更新 `bytes/pkts/last`）。
  - 量化建议：2400Mbps/2.5G 满载时 pps 更高，守护主线程 `handle_frame` 单核占用会进一步上升（估 10–15% 单核），但静态分配 `MAX_FLOWS` 数组 + hash 查找本身足够快。优化方向（见优化建议节）：如需彻底降低常驻 CPU，可评估 BPF 预过滤/只学习 TCP SYN 握手或前 N 个包后降低采样、或对已安装流用 BPF map 忽略等；当前 ~3–6% 单核的代价在 2 核 A53 上可接受，不列 P1/P2 bug。

- **发现 2（fork 开销）：`rate_check` 一旦有任何 STA 满足“恰好 1 条已装 TCP 流”或 `diag=1`，就对 **所有 AP（`n_aps=2`）各 `popen` 一次 `iw`**，即使该 STA 只在 5G 上，2.4G 的 `iw` 也照跑。**
  - 源码：`rate_check()`（`x3-offloadd.c:797-824`）先用 `need` 判断是否存在任一 `n==1` 的已装 TCP STA，但进入 `for (int a = 0; a < n_aps; a++)` 后**对所有 `ap_list[a]` 无条件执行 `run_cmd_capture("iw dev <ap> station dump 2>/dev/null")`**。
  - 实测每次 `popen` 产生的 PID 链（`runtime_raw/t1/one_tcp_b_v2.txt` 的 `CHILD` 记录）：守护 `fork()` → 子进程初始 `comm=sh`（`cmdline` 为 `sh -c /usr/sbin/iw dev phy1-ap0 station dump 2>/dev/null`）→ 子进程内 `ash` 再 `execve` `/usr/sbin/iw`（存活较长时我们采样到 `comm=iw`、`args=[/usr/sbin/iw dev ... station dump]`）。即每次 `iw` 采样是 **1 次 `fork` + 2 次 `execve`（`/bin/sh` → `iw`）+ 动态分配 buffer（16KB 起步 realloc 到 64KB）+ 遍历输出 `strtok_r`**（源码 `run_cmd_capture` 初始 `cap=16384`，每 4096 字节扩张判断，`iw station dump` 5 个 STA 输出约 15–25KB，触发 `realloc` 到 32KB/64KB；临时内存块随 `free` 归还，RSS 稳定 444KB 说明无内存泄漏）。
  - 量化：`iw` 单次子进程 CPU 实测 **~7–10 ms**（20 次基准测试：`sh -c iw` 平均子进程 CPU ~7ms、墙钟 ~9.5ms/次；直接 `iw` 5.5ms CPU/6.5ms 墙钟，省去 `/bin/sh` 这一层每次可省 ~1.5ms CPU 和 1 次 execve）。因此 `rate_check` 对 2 个 AP 每秒 `iw` = **~20–25 ms CPU/秒（约 2–2.5% 单核）+ 2 次 fork/秒**，24/7 长期只要有任一 STA 挂着 1 条已装 TCP 规则就持续存在。若环境是多 AP（最多 `n_aps` 上限 8），fork/CPU 开销随 AP 数线性放大（8 个 AP 时每 1s 要跑 8 次 `iw` = ~80ms/s，光 `rate_check` 就吃掉 ~8% 单核）。
  - 评估“24/7 每秒 fork `sh -c iw ...` 是否值得优化”：**值得优化，优先级 P3（性能/资源优化，非功能 bug）**。尤其注意：`diag=1` 时即使 `rules=0` 也强制 2 forks/s（`rate_check` 第 814 行 `if (!need && !diag) return;`），并每秒给每个 STA 打一行 `diag:` 日志到 stderr（procd 将 stderr 按 `daemon.err` 送 syslog！）：
    - 实测 5 个 STA（含 2.4G 的 `02:99:aa:bb:cc:dd`）每秒产生 **5 行 `diag: sta=... tx_rate=...`**（20s 后 `logread` 中 `diag:` 共 110 行），每行 ~95B，约 **475 B/s**。
    - `logd` 环形缓冲仅 **128 KiB**（`-S 128`），全由 diag 消息写时 **131072/475 ≈ 276 秒（约 4.6 分钟）就会把启动以来的 kernel/dmesg 启动日志、历史审计日志全部冲掉**。建议限制 `diag` 仅在有已装 TCP 流时采样，或把 `logd` 日志级别/诊断输出降级。

- **发现 3（基线 fork 频率与 fd/RSS 结论）**：
  - `diag=0` 下 `rate_check` 没有单流 TCP STA 时**完全不 fork `iw`**（第 814 行提前 return）——并非 24/7 无条件每秒 fork `iw`；24/7 固定存在的基础子进程开销只有 **`refresh_sta` 每 10s 跑 1 次 `iw dev` + `n_aps` 次 `station dump`（2 AP 时 3 forks / 10s = 0.3 forks/s，每次切片 cgroup CPU 从 3–5ms 涨到 24–30ms）**，加上 `reconcile` 每 60s 跑 1 次 `tc filter show`（`popen` 1 fork）与 `offload_pass` 的 `tc add/del`（随业务流变化）。
  - RSS 在默认配置和 34s 933Mbps 单流、20s `diag=1` 下非常平稳（**444 kB / 424 kB**，与启动基线 444 kB 差异为 musl malloc 页粒度几 KB；`VmHWM` 初始 444 kB，静态 `flows` 数组已计入基线 600KB VmSize）。fd 稳定在 **4**。高流转 10 分钟累计后的 RSS/fd 复核放在第 6 节记录。

---

## 2. 多 AP 与 STA 表逻辑验证（部分已完成，2.4G 被动 offload 观察继续补）

证据：`runtime_raw/baseline_x3_daemon.txt`、`runtime_raw/t7_extra.txt`（dmesg 启动时间线）、`runtime_raw/t1/idle_a_v2.txt`（`CHILD` 行 cmdline）、`runtime_raw/t1/diag1_logread_sample.txt`、`runtime_raw/t1/diag0_restore_restart.txt`

- **启动时确实只发现 `phy1-ap0`，2.4G `phy0-ap0` 晚起**：
  - dmesg 时间线：`[51.823] phy1-ap0` 短暂 forwarding 后 disable，`[112.742] phy1-ap0` 才稳定 forwarding，`[124.201] phy0-ap0`（2.4G）才第一次进入 bridge forwarding。
  - 守护启动日志（01:58:14，monotonic 秒 55）：`start iface=eth0 aps=phy1-ap0 pref=200-247 ...`（启动时只看到 `phy1-ap0`）。
  - **现象误导点**：`logread | grep offloadd` 在启动后很长一段时间内只有这一行 `aps=phy1-ap0`，没有任何后续 `aps`/`start` 重打印，**只看日志会误以为守护永久漏掉 2.4G**。
- **源码核查结论：守护每 10s 重新发现 AP 接口，不存在“启动时漏掉 2.4G 就永远不学”的缺陷**：
  - `main()` 只在启动时调用一次 `refresh_sta(now_s())` 并打印一次 `start ... aps=...`（第 1188–1199 行）。
  - 但主循环 `tick()` 每 `STA_INTERVAL = 10` 秒执行 `if (t - sta_ts >= STA_INTERVAL) refresh_sta(t)`（第 54、978–979 行）。
  - `refresh_sta()`（第 318–366 行）每次都重新 `run_cmd_capture("iw dev")` 解析所有带 `type AP` 的 `Interface <name>` 块，**覆盖式重建全局 `ap_list` 和 `n_aps`**；随后对每个 `ap_list[i]` 执行 `iw dev <ap> station dump` 重建 `sta[]`/`nsta`（第 370–415 行）。
- **真机运行时证实 `ap_list` 已包含 `phy1-ap0` 和 `phy0-ap0`、`sta[]` 已包含 2.4G STA**（未重启守护前即证实）：
  1. 在未重启的原进程 PID 2655 的 T1(a) 窗口里，捕获到每 10s 的 `refresh_sta` 正好执行 **3 条命令**（`1 iw dev` + `2 iw station dump`），`cmdline` 原文捕获为 `/usr/sbin/iw dev phy1-ap0 station dump`（3 次）和 **`/usr/sbin/iw dev phy0-ap0 station dump`（3 次）**；T1(b) 的 `rate_check` 也同时 fork 了 `iw dev phy1-ap0 station dump` 与 **`iw dev phy0-ap0 station dump`** 各 ~30 次（每 1s 各 1 次，直接证明当时 `n_aps=2` 且 `ap_list = {phy1-ap0, phy0-ap0}`，**在重启前 2655 就已经发现了 2.4G**）。
  2. `diag=1` 的 `diag:` 日志列出了 5 个 STA 的速率采样（4 个 5G STA `02:44:55:66:77:88`、`02:aa:bb:cc:dd:ee`、`02:77:88:99:aa:bb`、`02:66:77:88:99:aa` + **2.4G STA `02:99:aa:bb:cc:dd`**），证明 `sta[]` 中确实包含 2.4G AP 上的客户端。
  3. 重启后新进程启动日志直接打印：`start iface=eth0 aps=phy1-ap0,phy0-ap0 ...`（03:03:22），进一步佐证。
- 2.4G 当前关联 STA：`iw dev phy0-ap0 station dump` 显示 `Station 02:99:aa:bb:cc:dd (on phy0-ap0)`（家用设备）。按其要求不主动发流打别人的连接；T3/T6 流量测试期间持续被动检查 `tc filter` 和 `/sys/kernel/debug/ppe/entries` 中是否有 `dst_mac 02:99:aa:bb:cc:dd` 的卸载规则/PPE 项，随后补记。


---

## 3. `tc filter` 规模 / `reconcile` 压力测试（38 条并发 TCP 流，已完成）

### 源码静态依据（`/tmp/m3k/x3-offloadd.c`，对应设备 sha `70c73e95…`）
- 缓冲上限：`#define CMD_OUT_MAX (256 * 1024)` = **262,144 字节（256 KiB）**（第 277 行）。
- `run_cmd_capture`（第 278–306 行）：初始 `cap=16384`，`len+4096+1 > cap` 时倍增（封顶 262144），当 `cap >= CMD_OUT_MAX` 且空间不足时 `break` 退出读取循环，随后 `pclose(p)`。
- 截断判据：`static bool cmd_out_truncated(size_t len) { return len + 1 >= CMD_OUT_MAX; }`（第 309 行），即 **`olen >= 262,143` 字节**时判定截断。
- `reconcile`（第 930–974 行）：
  - `run_cmd_capture("tc filter show dev eth0 ingress 2>/dev/null", &out, &olen) != 0` → 直接 return（**静默跳过**，不删规则）。
  - `cmd_out_truncated(olen)` → 打印 **`reconcile: skipped (tc output truncated)`** 后 return（明确防御截断导致的“假规则消失”误判）。
  - 正常路径用 `strtok` 逐行 `strstr(line, " pref ")` 提取 200–247 内的 pref 打 `seen[]` 标记，与 `pref_owner[]` 双向核对：`seen && owner<0` → 删 stray；`!seen && owner>=0` → 标 `installed=false` 让下一 tick 重装。
  - 每 60s 跑一次（`t - rec_ts >= 60`，第 996 行）。

### 测试步骤与原始数值
- 测试前确认默认配置 sha `262eb4ed…`（`min_tcp=1 single=1 diag=0`），当前 PID 23066（`diag=0` 恢复后），起始 `mirred=2`（均为环境其他 STA 的规则，平板 0 条）。
- 平板并行启动 **38 个 `curl`**（`curl -s -o /dev/null --connect-timeout 5 --max-time 170 http://192.168.1.15:8099/bigtest.bin`，各自独立源端口，`bigtest.bin` 600MB）。
  - 额外平板网卡实测吞吐：`runtime_raw/t3/rxs_4s_during.txt` 显示 `rxs.sh 4` 输出 **1014, 1037, 1027, 1034 Mbps**（38 流合计吞吐稳定在 ~1.0 Gbps 跑满 5G Wi-Fi 无线链路，多流大并发没有坍缩）。
- 每 2s 在 X3 上采样一次 `tc filter show dev eth0 ingress`（共 47 个样本覆盖 **0.0–95.9s**，完整原文见 `runtime_raw/t3/samples_92s_clean.txt`）：

| 指标 | 实测值 |
|---|---|
| 平板已装规则数（`dst_mac 02:aa:bb:cc:dd:ee`） | **47/47 个样本全部 = 38**，无一条掉规则、无乱跳 |
| 全部 pref 200–247 `mirred` 规则总数 | 起始 40（38 平板 + 2 其他 STA）→ 38（其他 2 条 TTL 过期后）→ 末段 41–44（其他 STA 新增 3–6 条环境流） |
| `tc filter show dev eth0 ingress` 实测字节数 `wc -c` | **min ~14.5 KB，max `17,639` 字节**（对应 44 条规则） |
| 字节数占 `CMD_OUT_MAX=262,144` 比例 | **`17639 / 262144 = 6.73%`**（截断阈值 262,143 字节是其 **14.9 倍**） |
| 样本中 `in_hw in_hw_count` 命中规则块数 | 与 `mirred` 数完全一致（38→38，40→40，44→44），即全部规则均为 `in_hw` |

### 日志观测（`runtime_raw/t3/logread_92s_clean.txt` 与 `logread_post_stop.txt`）
- 内层 monotonic 秒窗口 `4230..4335` 共 124 条 `x3-offloadd` 日志：
  - `add` 共 **83 次**（其中平板 `.143` **76 次**）；`del` 共 **40 次**（全部原因为 **`(ttl)`**，无 `rate-low guard`/`roamed`/`station gone` 删除）。
  - **`reconcile` 相关日志 = 0 条**（既无 `removed stray`，也无 `vanished (will re-install)`，也无 `reconcile: skipped (tc output truncated)`）。
  - **`add ... failed` / `add backoff` 日志 = 0 条**；`state` 日志中 **`fail=0` 全程未变**。
  - 按秒分布（只列非零秒）：
    - `+0s`：add 11, del 0；`+1s`：add 24, del 0；`+2s`：add 3, del 0 → **38 条平板 TCP 流在 ~2s 内全部装上**。
    - `+13s`：del 2（环境残留的 2 条旧规则到期 TTL 删除）。
    - **`+60s`：add 13, del 13；`+61s`：add 15, del 23；`+62s`：add 10, del 2** → **在 60s TTL 到期后的 2.5 秒窗口内集中出现 38 次 `del (ttl)` + 38 次 `add`**。
    - 其余时间（`+74..+94s`）只有零星 1 次/s 的环境 STA `.63` 新流安装。
  - **同一 5 元组重复 add 情况**：38 条平板流每个 5 元组恰好被 `add` **2 次**（初始 1 次 + 60s TTL 刷新 1 次），**38/38（100%）的 TTL 删除在同一/下一秒（≤2s）内用完全相同的 5 元组重新 `add` 了回来**；没有同一 5 元组高频死循环重装。
  - 累计计数交叉核对：`state` 计数器 `add` 从 `56`（03:07:22，monotonic 4203）增至 `137`（03:09:22，monotonic 4323），差值 **`+81`** = **38（初装）+ 38（60s TTL 重装）+ 5（环境 STA 新流）**，与日志逐条计数严丝合缝。

### 10 次 `state` 日志原文（源码 `LOG_INTERVAL=120`，每 120s 打印一次，以下是 logread 内连续 12 条中的 10 条，附全窗口 12 条文件路径）
完整 12 条见 `runtime_raw/t3/logread_92s_clean.txt` 与 `pre_clean.txt`：

```
Sat Jan  2 02:47:19 2027 daemon.err x3-offloadd[2655]: x3-offloadd[3000]: state flows=96 rules=16 (udp=0) add=288 del=272 fail=0 full=0 evict=0
Sat Jan  2 02:49:19 2027 daemon.err x3-offloadd[2655]: x3-offloadd[3120]: state flows=96 rules=13 (udp=1) add=316 del=303 fail=0 full=0 evict=0
Sat Jan  2 02:51:19 2027 daemon.err x3-offloadd[2655]: x3-offloadd[3240]: state flows=98 rules=19 (udp=1) add=346 del=327 fail=0 full=0 evict=0
Sat Jan  2 02:53:19 2027 daemon.err x3-offloadd[2655]: x3-offloadd[3360]: state flows=96 rules=15 (udp=0) add=379 del=364 fail=0 full=0 evict=0
Sat Jan  2 02:55:19 2027 daemon.err x3-offloadd[2655]: x3-offloadd[3480]: state flows=114 rules=9 (udp=0) add=396 del=387 fail=0 full=0 evict=0
Sat Jan  2 02:57:19 2027 daemon.err x3-offloadd[2655]: x3-offloadd[3600]: state flows=65 rules=5 (udp=0) add=407 del=402 fail=0 full=0 evict=0
Sat Jan  2 02:59:19 2027 daemon.err x3-offloadd[2655]: x3-offloadd[3720]: state flows=38 rules=2 (udp=0) add=413 del=411 fail=0 full=0 evict=0
Sat Jan  2 03:01:19 2027 daemon.err x3-offloadd[2655]: x3-offloadd[3840]: state flows=31 rules=0 (udp=0) add=414 del=414 fail=0 full=0 evict=0
Sat Jan  2 03:05:22 2027 daemon.err x3-offloadd[23066]: x3-offloadd[4083]: state flows=59 rules=38 (udp=0) add=41 del=3 fail=0 full=0 evict=0
Sat Jan  2 03:09:22 2027 daemon.err x3-offloadd[23066]: x3-offloadd[4323]: state flows=145 rules=43 (udp=1) add=137 del=94 fail=0 full=193 evict=0
```
（说明 `full` 计数：3:07:22 的 `full=193` 来自本测试前置过程中两批 38 流意外重叠导致总规则短暂顶满 **48 个 pref 槽（200–247）** 时触发 `alloc_pref()<0` 的退避重试计数（源码第 478–480 行：`next_try = t+5; n_full++`，**不驱逐健康规则、不计 `fail`**，属防 >48 流抖动设计）。干净 38 流测试中 `full` 保持 **193 不再增长**；若其他客户端也占用槽位导致总数超 48，超出流会每 5s 重试一次直到有槽位释放，不引发任何规则消失或重装风暴。）

### 流量停止后的 TTL / 收敛情况（`runtime_raw/t3/convergence_clean.txt`）
- 按记录 PID 逐个 `kill` 停掉全部平板 curl（确认 `curl remaining=0`），在 `t_stop+0.5s / +15.4s / +30.6s / +45.4s / +65.5s / +70.4s` 六个时间点检查：
  - 平板 MAC（`02:aa:bb:cc:dd:ee`）规则数：**0.5s 时剩 29 条（部分 curl 已到 `--max-time 170` 自然结束提前 TTL 过期），+15s 起为 `0`，后续 +30/+45/+65/+70s 全部保持 `0`**！
  - 全设备 `mirred` 规则数：36 → 5 → 4 → 6 → 8 → 8，抽看 `dst_mac` 剩余规则全部属于另一环境 STA `02:66:77:88:99:aa`（`192.168.1.63`），**非本测试残留**。
  - `/sys/kernel/debug/ppe/entries` 行数同步收敛：29 → 3 → 2 → 4 → 3 → 3（PPE FOE 项随 tc 删除正确解绑，无残留）。
  - 守护 RSS **452 kB 全程不变**，`fds=4` 不变。

### 结论与问题分析
- **未发现“假规则消失 → reconcile 误判 → 重装风暴”**：256 KiB 的 `CMD_OUT_MAX` 相对最多 48 条自有规则（约 **17–20 KB**，约 7% 占用）绰绰有余，且源码对 `pclose` 返回码与 `cmd_out_truncated` 双重把关（截断或命令失败直接返回，绝不改 `installed/pref_owner`）。要触发 262 KiB 截断需要 eth0 ingress 上存在 **>650 条过滤器**（非本守护能产生的量级）。
- **确认存在的规律性设计开销（非随机风暴，但值得优化，见优化建议/问题 P3）**：
  1. **60s TTL 全员同步 del+re-add 刷新机制**：持续满速的已卸载 TCP 流不会因为“已硬件卸载、无 CPU 帧”而续期，仍会在 `t >= exp`（60s）被 `delete_rule` 删除，随后靠流量回落到 CPU 后重新触发 `handle_frame`（更新 `f->last`）并在 ~0.4–2.5s 内重新装上（本次实测 **38/38 在 +60..+62s 集中 del+re-add**）。这导致：① 每 60s 所有卸载 TCP 流集体短暂回退 CPU 转发（回退瞬间 1 Gbps 业务包全走 Linux bridge/CPU），产生一次 CPU 尖峰与子进程爆发（`cutime+cstime` 在包含 TTL 波的 12.5s 切片内跳增 **+44 jiffies = 0.44s 子进程 CPU**，而普通 12s 切片只增 ~3–5 jiffies；主线程 `ut_st` 在该切片增 124 jiffies vs 平时 ~55 jiffies）；② 38 条流的 PPE FOE 项每 60s 解绑/重绑一次；③ 新流的 `f->bytes` 是**累计不清零**的，因此老流重装不需要重新累积 256 KiB（一个 5 元组一旦历史字节超过 256 KiB 且 300s 内未被 GC，TTL 后只需 1 个 CPU 包到达就会重装——这也是空闲/慢流在日志里出现 `after 847942B` 这种累计字节的原因）。
  2. 建议优化方向：对仍活跃（可通过 `iw` tx bytes 速率或 nft/tc 统计确认仍有大流量）的已装 TCP 流**只做 `exp = t + RULE_TTL` 续期而不删规则**，或用错峰/抖动 TTL（`exp` 加随机偏移避免同批齐刷刷到期），把“需要周期探活”和“拆硬件规则重装”解耦。

---

### 补充（第 2 节 2.4G 被动验证收尾）
- `runtime_raw/t3/t2_2g_passive.txt`：2.4G STA `02:99:aa:bb:cc:dd` 整个测试期间只有极少量背景流量（`iw station dump` 显示到该 STA 的下行 `tx bytes` 仅 5546 B，远小于 262144 B 阈值），因此 `tc filter` 中其规则为 0、`ppe/entries` 中也为 0 —— 这是流量未达阈值，而非守护不认 2.4G。守护内部 `ap_list`/`sta[]` 已实测包含 2.4G 接口与该 STA（见第 2 节运行时命令行捕获证据）。
- **第 2 节定级**：非 P1/P2 功能缺陷。代码每 10s `refresh_sta` 自动重发现 AP 与 STA，2.4G 延迟至 ~124s 起来后已被正常纳入学习与卸载范围。仅有 **P4 日志可观测性小问题**：`aps=` 列表只在启动时打印一次，开机早期启动导致 `logread` 永远显示 `aps=phy1-ap0`，误导排障人员。建议 `refresh_sta` 检测到 `ap_list` 集合变化时打印一条 `aps changed: old -> new` 日志。


---

## 6. 长时间/多轮流稳定性、混合压力、开关守护验证（混合压力与 restart 已完成；10 分钟 RSS 浸泡见后续补充）

证据文件：`runtime_raw/t6/mixed_pre.txt`、`mixed_samples.txt`、`mixed_iperf_tcp_P4.txt`、`mixed_iperf_udp_600M.txt`、`mixed_logread_60s.txt`、`mixed_logread_end.txt`、`restart_under_load.txt`、`restart_under_load_logs.txt`、`udp_fwd_host_client.txt`、`udp_fwd_tablet_srv.txt`、`udp_fwd_logread.txt`

### 6.1 混合压力 60s（12 TCP + UDP）与 UDP 600M 下行测试

#### (1) 第一轮混合 60s：8 公网 TCP（SJTU/TUNA/USTC/BFSU）+ 4 本地 TCP（单会话 `iperf3 -R -t 60 -P 4`）+ UDP `iperf3 -u`（`-R` 反向 20s）
- 说明：主机 `iperf3 -s` 同一端口一次只能跑 1 个测试会话，因此 4 条本地 TCP 流用同一个 `iperf3` 会话的 `-P 4`（4 个独立 5 元组/源端口）产生；为避免公网 curl 与 iperf 服务器端口冲突，UDP 用临时起的独立端口 `5202`（测完立即关闭并确认无监听残留，原有 `5201` 未动）。
- 公网源预检：TUNA/USTC/BFSU 单流 ~26–28 MB/s，SJTU（`mirror.sjtu.edu.cn/.../debian-13.8.0-amd64-netinst.iso -L`）~27.8 MB/s，全部 HTTP 200 可用。
- 结果（`mixed_samples.txt`）：
  - `tab_tcp` 在混合期保持 **12–14 条**（12 条本测试 TCP + 少量环境流），`in_hw` 命中数与总 `mirred` 完全相等（12/12, 14/14, 15/15...）。
  - `tab_udp` 在 UDP 20s 运行期**稳定为 1 条 UDP 规则**（`ip_proto udp` 的 tc-flower 规则命中 `in_hw` 卸载），UDP 停止后按 TTL 60s 到期删除（monotonic `4633` 的 `del (ttl)`，UDP 无 FIN，规则在流结束后保留至 TTL，符合源码第 756 行设计）。
  - 这一轮 UDP 用 `-R` 反向模式只跑出 **98.7 Mbps**（iperf3 反向 UDP 速率被对端 pacing 限制在 ~100M，未达 600M），因此紧接着用下面 (2) 的正向 600M UDP 补测真实 600M 卸载。
  - 混合期主线程 CPU `ut_st` 增量 436 jiffies/65s ≈ **6.71% 单核**；`fail` 计数保持 **0**（日志中 25 次删除全部是 `(ttl)`，0 次失败、0 次 `rate-low guard` 误杀）。守护单实例（`pids=1` 所有样本），RSS 稳定 `444 kB`。
  - 停止全部流量后 +65s：**`mirred=0, tab_tcp=0, tab_udp=0`**（连环境残留也一起收敛到 0），RSS `444 kB`，`fds=4`。

#### (2) 正向 UDP 600M 下行补测（主机 `192.168.1.15` → 平板 `192.168.1.143`，20s）
- 平板临时跑 `iperf3 -s -p 5202`，主机跑 `iperf3 -c 192.168.1.143 -p 5202 -u -b 600M -t 20`。
- 实测结果（`udp_fwd_host_client.txt`）：
  - 发送 **`600 Mbits/sec`（1.40 GBytes / 20s，1,035,874 个 UDP 包）**，接收 **`599 Mbits/sec`，丢包 `1026/1035874 = 0.099%`（约 0.1%）**，抖动 `0.034 ms`。
  - 守护日志（`udp_fwd_logread.txt`）：UDP 流很快越过 256 KiB 阈值并安装规则：`add pref=204 v4 udp 192.168.1.15:57670 -> 192.168.1.143:5202 via phy1-ap0 ...`（UDP 单流直接卸载成功）。测试后守护恢复干净，临时 iperf 服务与测试进程均已清理（验证平板 `ps -A | grep -E "iperf3|curl"` 无残留）。

### 6.2 开关守护验证（空载 restart vs 负载 35 规则下 restart）

- **空载 restart（`rules=0`）**（前面 T1(c) 已测）：
  - `/etc/init.d/x3-offloadd restart` 在 X3 内实测耗时 **0.12s / 0.18s**（≤1s 达标）；返回后立即单实例、`tc filter show dev eth0 ingress` 为 `0` 条、`tc qdisc show dev eth0` 保留 `qdisc clsact ffff:`，日志为干净的 `stop (...)` → `start iface=eth0 aps=phy1-ap0,phy0-ap0 ...`。
- **负载下 restart（restart 前 `mirred=35`，其中平板 31 条）**（`restart_under_load.txt`）：
  - `/etc/init.d/x3-offloadd restart` CLI 在 X3 内计时 **0.45s**（`start_u=4770.61 end_u=4771.06`）——只看 CLI 返回值符合 ≤1s。
  - **但 CLI 返回时旧守护尚未退出完毕**：
    - `t0_after` 立即 `pidof x3-offloadd` 输出 `25582 23066`（`count=2`），`tc filter` 还剩 **10 条 `mirred`**（`4810` 字节）。核查 `logread` 确认：`25582` 是旧守护 `23066` 在 `cleanup()` 里 fork 出来准备执行 `tc filter del` 的子进程在 `execve` 前的瞬时 `comm`（也叫 `x3-offloadd`），**不是第二个守护实例**。旧守护从 `03:16:50`（monotonic 4770）开始逐个 `delete_rule` 打 `(shutdown)` 日志 35 条 + `sweep_prefs` 48 次，直到 monotonic `4772`（`03:16:52`）才打印 `stop (add=207 del=207 fail=0 full=193 evict=0)` —— **`cleanup()` 在 35 条规则下耗时约 1.5–2 秒**。
    - procd 在旧进程完全退出后才拉起真正的新守护（PID `25685`，monotonic `4773` `03:16:53` 打印 `start`）。因此**从调用 restart 到旧守护完全清理（~2.4s）→ 新守护启动（~2.4s）→ 新规则重新装满活跃流（~2.5–3.5s）端到端约 3 秒**，切换期间规则被逐步拆掉，流量短暂回退 CPU 桥接，新进程起后很快自动恢复（30 个活跃流已在内核里重新学习，日志显示 1 秒内重新 add 了 pref 200–228 等大批规则）。
    - `clsact` 在整个过程及结束后均存在（`qdisc clsact ffff:`）；结束后 `ubus call service list` 显示 `instance1: running=true, pid=25685, incarnation=19, respawn_count=0, term_timeout=10`，单实例稳定。
  - **风险/注意事项（P4 观察项，非致命 bug）**：
    1. 脚本/`postcheck` 若在 `/etc/init.d/x3-offloadd restart` 返回后立即断言“单实例”或“规则已恢复”，会遇到 ~1–2s 窗口内旧 cleanup 子进程导致的 `pidof` 计数 2、或规则数尚未恢复（甚至短暂为 0）。建议验收脚本以 `ubus call service list` 的 `pid` + `running=true`（或 `ppid==1` 的守护本体）判断实例，并留出 ~3–5s 收敛时间。
    2. `cleanup()` 与 `setup()` 中的 `sweep_prefs()` 每次固定 fork/exec **48 次 `tc filter del`**（无论是否有规则），`cleanup()` 还会对每个已装规则单独 `fork+exec tc del`（35 条规则 ≈ 83 次 `tc` 子进程），导致停机清理要 ~1.5–2s。源码注释说明 `term_timeout=10s`（rc 脚本与 procd 参数均为 10s），因此 1.5–2s 不会触发 procd SIGKILL 强杀，但优化为批量删除或用 `tc filter del ... pref` 已按 pref 单条，减少空 pref 删除可明显缩短停机时间（见优化建议）。


---

## 6.3 10 分钟高流转 RSS / fd / 流表稳定性浸泡（T1 内存句柄对比 + T6 长稳联动，已完成）

证据文件：`runtime_raw/soak/soak_pre.txt`、`runtime_raw/soak/rss_series.txt`（21 个采样点，t=0..600s 每 30s 一次全量原始输出）、`runtime_raw/soak/soak_convergence.txt`、`runtime_raw/soak/soak_logread_end.txt`

### 测试方法
- 在当前守护 PID **25685**（默认配置 sha `262eb4ed…`，`min_tcp=1 min_udp=1 single=1 diag=0`）上做持续 **600s** 真实流量浸泡：
  - **10 个 bulk 工作协程**循环并行下载 `http://192.168.1.15:8099/bigtest.bin`（每条 `--max-time 20s` 超时主动断开换源端口再拉，制造持续 ~1Gbps 大流量 + 新 5 元组轮换，同时旧规则 60s TTL 保留期内不断堆积 → **pref 槽位长期顶满 48/48**）。
  - **8 个 micro 工作协程**高速循环拉取主机 `/tmp` 下 200 KiB 小文件（**204,800 B < 262,144 B `THRESHOLD`**，不产生卸载但每请求一个新目的源端口 → 高速冲击 `flows[]` 流表哈希分配、`SHORT_GC=5` 非 bulk 快速回收、`flow_link/unlink/release` 路径，10 分钟产生数万短生命周期 5 元组）。
  - 全程每 30s 采样守护 `/proc` 状态、fd 数、`tc filter` 规则数、最新 `state` 日志。

### 关键实测数据
| t (s) | 守护实例数 | RSS (kB) | VmHWM (kB) | VmSize (kB) | fds | `mirred` 规则数 | 最新 `state` 日志（累计 add/del/fail/full/evict） |
|---:|---:|---:|---:|---:|---:|---:|---|
| 0 | 1 | 424 | 424 | 572 | 4 | 32 | `add=0 del=0 fail=0 full=0 evict=0`（刚重启过） |
| 60 | 1 | 424 | 424 | 572 | 4 | 48 | `flows=466 rules=48 (udp=0) add=80 del=32 fail=0 full=188 evict=0` |
| 180 | 1 | 424 | 424 | 572 | 4 | 48 | `flows=579 rules=48 (udp=0) add=176 del=128 fail=0 full=953 evict=0` |
| 240 | 1 | 444 | 444 | 600 | 4 | 48 | （同上区间） |
| 300 | 1 | 444 | 444 | 600 | 4 | 48 | `flows=702 rules=48 (udp=0) add=272 del=224 fail=0 full=1876 evict=0` |
| 420 | 1 | 452 | 452 | 600 | 5* | 48 | `flows=712 rules=48 (udp=0) add=368 del=320 fail=0 full=3374 evict=0` |
| 540 | 1 | 452 | 452 | 600 | 4 | 47 | `flows=748 rules=48 (udp=0) add=464 del=416 fail=0 full=4673 evict=0` |
| 600 | 1 | 452 | 452 | 600 | 5* | 47 | `flows=748 rules=48 (udp=0) add=464 del=416 fail=0 full=4673 evict=0` |

\* `fds=5` 出现在采样瞬间恰好有 `popen` pipe 打开的时刻（t=420、480、600 采样后为 5，紧接着下一次回到 4），停止流量后稳定为 **4**，与初始一致 —— 不是 fd 泄漏，而是采样抓到了 transient pipe（反证 pipe fd 用完即关）。

结论：
- **RSS 对比（T1 项 1 基线 vs 10 分钟高流转后）**：基线 **424 kB**（同守护前一轮基线 444 kB），10 分钟高流转浸泡期间 RSS 在 t=240s 升到 444 kB、t=420s 起稳定在 **440–452 kB 窄区间不再上涨**（`VmHWM` 最高 **452 kB**，`VmSize` 从 572 kB 扩一次到 **600 kB** 后保持恒定不再增长），停止流量收敛后 RSS 回到 **444 kB**。
  - 增量仅 **+20 ~ +28 kB**（musl malloc 一个堆 arena/slab 页粒度的常驻保留，高并发 `realloc` 输出缓冲峰值后页未立即归还内核），**后 6 分钟完全平台化、不随运行时间或新增流数线性增长** → **确认无内存泄漏**。
- **fd 无泄漏**：浸泡前后稳定态均为 **4 个 fd**（`0->/dev/null`、`1/2->procd pipe`、`3->AF_PACKET socket`）。
- **规则与计数不变式**：全程 `add - del == rules` 严格成立（例如 `464-416=48`、`368-320=48`、`272-224=48`、`80-32=48`）；**`fail` 全程为 0**；`evict`（流表淘汰）为 **0**（`flows` 峰值仅 748/2048，5s `SHORT_GC` 及时回收短流，未触发 `MAX_FLOWS` 容量淘汰）。
- **`full` 超额退避行为健康**：48 个 pref 槽被打满后，其余候选流走 `alloc_pref()<0` 分支（`n_full++`、`next_try=t+5`），`full` 计数在 10 分钟里从 0 增至 **5741**（稳态约 **9.2 次/s** 退避计数 ≈ 46 条等待槽位的流每 5s 重试一次），**不 fork 任何 `tc` 进程、不驱逐健康已装规则、规则数稳定保持 47–48 不乱跳**。这从实测验证了作者“>48 流不驱逐健康规则”的设计意图有效。
- **停机后 TTL 收敛**：停止全部工作协程后，部分流因 `--max-time 20` 和停机脚本逐层 kill 耗时在最后几秒仍在轮换新端口，其 TTL 落在 monotonic `5536..5541`（最后一批 7 条 `(ttl)` 删除在 `5541` 全部删完）；**`5541` 之后 `add` 为 0 次幽灵重装**；在 `uptime=5553.37` 复核 **`tab=0`（平板规则全清零）**，最终恢复检查时全机 `mirred` 甚至一度为 `0`（环境流量恰处间隙）。证明规则最终收敛干净、无残留僵尸规则。
- `dmesg` 全程无新增 error/warn/oom/panic/watchdog 触发；procd `respawn_count=0` 全程未发生任何异常退出重启。

---

## 附加验证 A：单流防坍缩守卫 `single=1` 长连接暂停后的 **300s 冷却** 实测（发现 P2）

证据文件：`runtime_raw/post/cooldown_iperf.txt`、`runtime_raw/post/cooldown_logread.txt`（含逐 1s/2s 规则存在性记录、iperf 逐秒速率、CPU 测量与对应日志）

### 测试步骤
1. 平板跑 **1 条固定 5 元组**的持续 TCP 连接：`iperf3 -c 192.168.1.15 -R -t 45 -P 1`（目的端口 `41910`），确认规则装上且流量稳定在 **816–895 Mbps**（日志 `03:30:15` `add pref=203 v4 tcp 192.168.1.15:5201 -> 192.168.1.143:41910 via phy1-ap0`，iw 测得 `peak 1067` Mbps > 280 Mbps 门限）。
2. 在第 ~11s 用 `kill -STOP <tablet_iperf_pid>` 把该客户端暂停 **~5s**（模拟一次 >3s 的网络/上游卡顿或主机休眠抖动），随后 `kill -CONT` 恢复（脚本 `try/finally` 保证 CONT）。
3. 在 STOP 期间与 CONT 之后连续 **34 秒** 高频检查 `dst_port 41910` 的 tc-flower 规则是否存在，并对比 X3 整机 CPU 与 iperf3 逐秒吞吐。

### 原始数值
- 规则删除：暂停约 5.6s 时日志打出
  `rate-low: 192.168.1.15->192.168.1.143 rate 0 Mbps (< 120 Mbps for 3 s, peak 1067) -> del rule / fallback to CPU`
  `del pref=203 (rate-low guard) 192.168.1.15:5201 -> 192.168.1.143:41910`
  （本测试平板规则在 `stop+4.2s` 时为 1，`stop+5.6s` 起变 0）。
- **恢复流量后规则状态**：`kill -CONT` 恢复后，`cont+11.9s / +13.7s / +15.2s / +16.9s / +18.5s / +20.1s / +21.8s / +23.6s / +25.1s / +26.5s / +~33.8s` **全部 `rules_for_dport=0`**，`logread` 中也**再没有该 5 元组的 `add`**——即使这条 TCP 连接正在以每秒 300–420 Mbps 全速跑，守护也**拒绝在 300s 冷却期内为它重新卸载**。
- **吞吐与 CPU 实测对比**：
  - 卸载正常期：iperf 逐秒吞吐 **816 / 822 / 816 / 850 / 863 / 895 Mbps**（接近千兆线速）；X3 整机 CPU busy **38.28%**（两核合计口径）。
  - 冷却后 CPU 回退期（恢复后第 21s–45s 纯稳态区间）：iperf 逐秒吞吐 **356, 361, 308, 393, 377, 423, 402, 341, 415, 389, 332, 358, 382, 344, 321, 370, 367, 277, 318, 299, 367, 362, 408, 415 Mbps**（长期稳定在 **~300–420 Mbps**，相比卸载期 ~890 Mbps **下降超过 55%**）；X3 整机 CPU busy 涨到 **84.18%**（快打满两核 CPU 软转发）。整条连接 45s 平均速率因此被拉低到 `393 Mbps`。

### 根因分析（源码定位）
- `rate_check()` 的防坍缩判据只看“该 STA 当前**恰好只有 1 条**已装 TCP 流”且速率曾超 280 Mbps 后连续 3s 低于 120 Mbps（`x3-offloadd.c:877–916`）。
- 触发后第 912 行执行 `f->no_offload_until = t + GUARD_COOLDOWN`，其中 **`GUARD_COOLDOWN` 是硬编码宏 `300`（第 65 行），`/etc/x3-offloadd.conf` 不支持配置 `cooldown`/`cooldown_secs`**（第 1124–1129 行只解析 `min_tcp/min_udp/single/diag/collapse_mbps/collapse_secs`）。
- `offload_pass()` 第 782–784 行规定 `t >= f->no_offload_until` 才允许 `install_rule` —— 冷却期内**完全不看这条流是否已经恢复高带宽**（CPU 上每秒好几百 Mbps 的数据流到来也不解锁）。且 `f->bytes` 累计不清零，冷却结束后只要 1 个 CPU 包就能立刻重新卸载。
- 源码注释（第 891–892 行）本意是“流结束也会掉到 0，删规则冷却这个 5 元组无害，因为新连接用新临时端口”。但对**固定 5 元组、会多次突发+间歇停顿的真实长连接**（单线程 HTTP/SMB 下载、rsync/SSH 传输、云盘同步、游戏/串流长连接、TCP 拥塞源侧 >3s 重传停顿）而言，“暂停 3 秒”并不等于“连接永久结束”，5 分钟冷却惩罚会导致同一条流在后续 5 分钟里一直被压在 ~350 Mbps 并吃掉路由器 84% CPU。日常家庭单流下载/跨网传输很容易踩中。据此定为 **P2**（修复建议见问题汇总 P2-1，不需要关 `single` 也能解决）。

---

## 附加验证 B：IPv6 下行卸载与 `x3-ipv6` 联动（只读/轻量流量验证，正常）

证据文件：`runtime_raw/post/ipv6_iperf.txt`、`runtime_raw/post/ipv6_offload_log.txt`
- 内核参数 `/sys/module/airoha_eth/parameters/x3_ipv6_offload = 1`，`/etc/x3-ipv6.mode = on`，`x3-ipv6 status` = `mode=on rules=0`。
- 平板通过全球 IPv6 向 NAS `2001:db8:1:3::1` 跑 `iperf3 -c ... -R -t 8 -P 1`：平均 **679 Mbps**，末段稳定 **811–823 Mbps**。
- 守护日志成功记录并安装 IPv6 tc-flower 规则（`v6` 标签与 IPv6 地址方括号格式化正确）：
  `add pref=203 v6 tcp [2001:db8:1:3::1]:5201 -> [2001:db8:9::108]:53218 via phy1-ap0 ...`
- 说明 `ipv6=1` 学习、IPv6 地址解析与规则安装运行链路工作正常；测试结束后该规则也已正常过期清理（最终检查时平板规则为 0）。


---

## 问题汇总（P0–P4，按严重度排序；每条附测试步骤、原始数值、证据路径、根因与修复建议）

> 计数：**P0 = 0，P1 = 0，P2 = 1，P3 = 4，P4 = 3，合计 8 项问题**（另有非 bug 优化建议 5 条，列在下一节）。

### P0（致命 / 变砖 / 数据破坏）
**0 项。** 全程守护 `procd` `respawn_count=0`（除我们主动 `/etc/init.d/x3-offloadd restart` 外零崩溃重启）、无 OOM、无内核 panic/oops、无 PPE/tc 残留泄漏，无刷机/重启/路由模式切换。

### P1（严重功能失效 / 安全破坏 / 大规模断流）
**0 项。** 任务书要求重点排查的三个疑似 P1 点均已用实测证据排除：
1. **2.4G 延迟起来导致守护永不学习 2.4G STA？→ 不成立。** 守护每 10s `refresh_sta()` 重枚举 `iw dev` 中 `type AP` 接口并重建 `sta[]`。未重启的原守护 PID 2655 在启动时 `aps=phy1-ap0` 的情况下，运行中已被捕获每秒对 `phy1-ap0` 和 `phy0-ap0` 各跑 `iw station dump`（`n_aps=2` 实测），`diag:` 日志也包含 2.4G STA `02:99:aa:bb:cc:dd`；重启后 `start` 日志为 `aps=phy1-ap0,phy0-ap0`。只是 `aps=` 字符串只在启动打一次（P4-1）。
2. **`reconcile` 在 256 KiB 截断边界出现“假规则消失 → 重装风暴”？→ 不成立。** `CMD_OUT_MAX=262144` 且 `cmd_out_truncated(olen)` 与 `run_cmd_capture` 返回码双重保护，截断直接 skip 不改状态。实测 38 条 TCP 流满载 92s，平板 38 条规则 47/47 次采样全保持 38，`tc filter` 输出峰值仅 **17,639 B（6.7% of cap）**，`reconcile` 误动作日志 0、`fail=0`，停止流量后全部 TTL 收敛为 0。
3. **AP 桥接模式下 nft flowtable 抢流量 / 冲突？→ 当前 AP 模式下不成立。** 14s 912 Mbps 本地卸载下载中 `conntrack` `[HW_OFFLOAD]` 计数前后恒为 **0**、`nf_conntrack` 无该桥接流条目、`br_netfilter` 未加载，L2 桥接流量不进 `inet fw4 forward` 链；`flowtable ft` 无条目增长。跨配置条件下的隐患见 P3-4。

---

### P2-1：`single=1` 防坍缩守卫触发后对该 5 元组硬编码冷却 **300s 不可配置**，长连接短暂停顿恢复后仍被按在 CPU 桥接 **~350 Mbps（吞吐腰斩 >55%）/ 整机 CPU 84%** 长达 5 分钟
- **测试步骤**：
  1. 平板单 TCP 流 `iperf3 -c 192.168.1.15 -R -t 45 -P 1`（固定目的端口 `41910`），确认硬件卸载且跑在 816–895 Mbps；
  2. `kill -STOP` 暂停客户端 ~5s（模拟 Wi-Fi 干扰/源端卡顿/短暂休眠）后 `kill -CONT` 恢复；
  3. 恢复后连续 34s 每 1–2s 检查 `dst_port 41910` 的 tc 规则，并抓 X3 `/proc/stat` 整机 CPU 与 iperf 逐秒吞吐。
- **原始数值**：
  - 卸载期吞吐 **816–895 Mbps**，X3 整机 CPU **38.28%**。
  - 暂停 5.6s 时触发 `rate-low: ... rate 0 Mbps (< 120 Mbps for 3 s, peak 1067) -> del rule / fallback to CPU` 和 `del pref=203 (rate-low guard)`，规则被删。
  - 恢复后 `cont+11.9s` 到 `cont+33.8s` 连续 16 次采样该 5 元组规则**全部为 0**（零重装）；iperf 恢复后逐秒吞吐只有 **277–423 Mbps**（长期均值 ~350 Mbps，比卸载期下降超 55%）；X3 整机 CPU busy 从 **38.28% 升至 84.18%**。
- **证据文件**：`runtime_raw/post/cooldown_iperf.txt`、`runtime_raw/post/cooldown_logread.txt`。
- **根因分析**：
  - `x3-offloadd.c:912` 在 `rate-low` 触发时直接写 `f->no_offload_until = t + GUARD_COOLDOWN`，而 `#define GUARD_COOLDOWN 300`（第 65 行）**硬编码 300s**，`main()` 的配置解析（第 1124–1129 行）只支持 `collapse_mbps`、`collapse_secs`，**没有暴露 `cooldown` 配置项**。
  - `offload_pass()` 第 783 行 `t >= f->no_offload_until` 是硬门控，冷却期内即使该流在 CPU 上已经恢复几百 Mbps 满速传输也不解锁。
  - 设计上（第 891–892 行注释）假定“掉速=流结束，新连接会用新端口”，忽略了**固定 5 元组长连接的一次 >3s 间歇停顿**。现实中单线程下载/同步/串流/Rsync 遇到一次 >3s 抖动就会遭受长达 5 分钟的降速惩罚（需要这条连接断掉重连或等 300s 才恢复硬件卸载）。
- **修复建议**：
  1. **冷却期智能解锁（首选）**：在冷却期内若通过 `AF_PACKET` 观测到该 5 元组在 CPU 上的实时字节率（可用 1s 采样的 `f->bytes` 差值，而非累计值）连续 ≥2s 超过 `collapse_mbps`（例如 >150 Mbps），立即清零 `no_offload_until` 允许重新 `install_rule`（可用一个较短的冷却如 5–10s 防抖）。这样“死掉的流”不会白耗规则，“活着但喘口气的流”几秒内就能恢复硬件满速。
  2. **把冷却时长做成可配置项**：在 `/etc/x3-offloadd.conf` 增加 `cooldown_secs`（默认建议从 300s 降到 **30s** 或 **60s**，并允许用户设为 10–600s），同时允许为 `0` 表示不冷却（`rate-low` 后仍需满足正常 active 门控）。
  3. 降低误触发概率的辅助手段：判据从“STA 整卡下行速率 `iw tx_rate`”结合“该单条流的 CPU/规则可见活跃度”综合判断（多流共享 WiFi 时看整卡速率合理；但恢复判断不能靠整卡空闲）。

---

### P3-1：`diag=1` 在完全无规则空闲时也强制每秒 fork 2 个 `iw`，并以 `daemon.err` 每秒刷 ~5 行日志（128 KiB logd 约 4.6 分钟被刷满一圈）
- **测试步骤**：备份 conf 后改 `diag=1` 并 `/etc/init.d/x3-offloadd restart`（耗时 0.18s 新 PID 22728 单实例），在无测试流量、`rules=0` 下运行我们的零 fork cgroup 采样器 20s，统计主线程/子进程 CPU、fork PID 与 `logread` 中 `diag:` 行数，测完恢复 conf 并 restart 回 `diag=0`。
- **原始数值**：
  - 20.00s 窗口：主线程 `utime+stime` = 22 jiffies（**1.10% 单核**），子进程 CPU `cutime+cstime` = 38 jiffies（**1.90% 单核**），cgroup 总 CPU **3.01% 单核**（对比同配置 `diag=0` 真空闲 cgroup 0.68% 单核、主线程 0.47%，**空闲 CPU 翻了 4 倍多**）。
  - 捕获 fork **46 个子进程 / 20s = 2.30 次/s**（`slice_pids=[0,2,2,...,5,...,5]`），命令行全为 `iw dev phy1-ap0 station dump` 与 `iw dev phy0-ap0 station dump`（即使 `add=0 del=0 rules=0`）。
  - 日志：每秒给每个在线 STA 打 1 行 `diag: sta=<mac> tx_rate=0 Mbps`，5 个 STA = **5 行/s**（20s 后 `logread` 含 **110 条** `diag:`），且全部是 syslog **`daemon.err`**。
- **证据文件**：`runtime_raw/t1/diag1_c.txt`、`runtime_raw/t1/diag1_logread_sample.txt`、`runtime_raw/t1/diag1_restart.txt`、`runtime_raw/t1/diag0_restore_restart.txt`。
- **根因分析**：`rate_check()` 第 797、814 行 `if (!need && !diag) return;` —— `diag` 为真时直接绕过 `need`（是否有单流已装 TCP）判断，对 `n_aps`（2）个 AP 每秒 `run_cmd_capture(iw ...)` 并对解析到的每个 STA（第 855–857 行）调用 `logmsg` 写 stderr。`logmsg` 固定写 fd 2（第 135 行），被 procd 以 `daemon.err` 记录。按每行 ~95B、5 STA 计 ~475 B/s，`logd` 默认 `-S 128`（128 KiB）在 **131072 / 475 ≈ 276 秒（4.6 分钟）** 内就会被 diag 日志写满一圈，把开机以来 dmesg/kernel 关键启动日志和历史 `add/del/state` 全部冲掉。
- **修复建议**：`diag` 也只在 `n_aps` 中有已装流（或用户指定目标 STA）时才采样对应 AP，或者允许显式 `diag=1` 但**把 `logmsg` 分级改为 `syslog(LOG_INFO)`**、`diag:` 每秒聚合为单行且只打非零/关注 STA；文档注明 `diag=1` 仅短时排障（不建议默认改）。恢复测试已确认 conf 与运行态 `diag=0` 完全复原。

---

### P3-2：`rate_check` 正常防坍缩工作时对**所有 AP**（而非仅目标 STA 所在 AP）每秒 fork `iw`，且经 `popen` `/bin/sh` 双层 exec
- **测试步骤**：在默认配置 `single=1 diag=0` 下让平板跑 1 条 TCP 流（`iperf3 -R -P1` 933 Mbps，平板 `tab_tcp=1` 保持 1 条规则），用 cgroup.procs 采样器抓 30s 内守护所有子进程 PID 及 `cmdline`。
- **原始数值**：30.00s 捕获守护 fork 子进程 **71 个（2.37 次/s）**：其中 `slice_pids=[0, 2, 3, 4, 2, 2, ...]` 稳态每 1s **2 次** `rate_check` `iw`（`phy1-ap0` 与 `phy0-ap0` **各 1 次**，即使单流只在 `phy1-ap0` 上，`phy0-ap0` 的 `iw` 每秒也照跑），其余为每 10s 一次的 `refresh_sta`（3 次）与 1 次 `reconcile` `tc filter show`。
  - 子进程 CPU `cutime+cstime` = **70 jiffies（2.33% 单核）**，主线程 CPU 99 jiffies（3.30% 单核，大头是 75kpps AF_PACKET 收包），cgroup 总 CPU **5.63% 单核**（对比空闲 0.68%）。每个 `popen` 子进程先为 `sh -c /usr/sbin/iw ... 2>/dev/null` 后 exec 为 `iw`（`cmdline` 采样同时抓到这两种形态，证实 **1 fork + 2 execve**）。
- **证据文件**：`runtime_raw/t1/one_tcp_b_v2.txt`、`runtime_raw/t1/idle_a_v2.txt`。
- **根因分析**：`x3-offloadd.c:802–824` 先用 `need` 布尔值判断“是否有任意 STA 恰好 1 条已装 TCP”，然后 `for (int a = 0; a < n_aps; a++)` 遍历**全部** `ap_list[a]` 执行 `popen`（musl `popen` → `/bin/sh -c ...` → `ash` `execve` `iw`）。单流 STA 只关联其中一个 AP 的属性，其它 AP 的 `iw` 结果对该守卫完全无用（它们内部 STA 的 `mbps` 算出来也不会触发守卫，却仍要 fork/exec/dump/解析全表）；且 `popen` 比 `fork+execv` 多一次 shell execve。
- **修复建议**：只对有单流 STA 所在的 AP 集合跑 `iw`（单 5G STA 直接 2 forks/s → 1 fork/s，子进程 CPU 从 ~2.3% 单核减半到 ~1.2%）；用 `fork()+execv(IW_PATH, ...)`（仿照 `run_tc`）或常驻 nl80211 netlink socket 替代 `popen` 字符串命令（去掉 `/bin/sh` 层与 shell 解析）。属于性能优化，但 24/7 常驻收益明确，建议纳入下个小版本。

---

### P3-3：守护所有正常运营日志（`add`/`del`/`state`/`start`）均以 syslog **`daemon.err`** 错误级别记录，且消息内嵌 `x3-offloadd[<monotonic秒>]` 仿 PID 标签
- **测试步骤**：全程执行 `logread` 检索 `x3-offloadd`（包括普通 `add`、`del (ttl)`、`state`、`start`、`stop`），核对 syslog 优先级字段与消息体格式。
- **原始数值**：全部日志行形如：
  `daemon.err x3-offloadd[23066]: x3-offloadd[4232]: add pref=...`
  `daemon.err x3-offloadd[23066]: x3-offloadd[5527]: del pref=217 (ttl) ...`
  正常启动/正常规则增删（整个测试期间 `add` 超 560 次）**没有一条是 `daemon.info`/`daemon.notice`，全部标为 `daemon.err`**；内层 `x3-offloadd[4232]` 里的数字是 `now_s()`（`CLOCK_MONOTONIC` 秒数，第 128 行），不是 PID，与外层真实 PID `23066` 并存，任何解析 `name[pid]` 的脚本都会抓到错误 PID。
- **证据文件**：`runtime_raw/t3/logread_92s_clean.txt`、`runtime_raw/t1/diag0_restore_restart.txt`（以及本报告各节 `logread` 引用）。
- **根因分析**：`logmsg()`（第 124–136 行）把 `"x3-offloadd[%ld]: "` 用 `now_s()` 拼进缓冲区并 `write(2, ...)`；`/etc/init.d/x3-offloadd` 配置 `procd_set_param stderr 1`，OpenWrt procd 对子进程 stderr 默认以 `LOG_DAEMON | LOG_ERR` 转发给 syslog → 所有正常事件全部被打成 `daemon.err`。在 `logd -S 128`（128 KiB）容量下，高 churn 环境的 `add/del`（每规则安装/删除各一行 ~100–130B）加上 `diag`（若开启）会更快把 ring 写满。
- **修复建议**：使用 `<syslog.h>` `openlog("x3-offloadd", LOG_PID, LOG_DAEMON)` 配合 `syslog(LOG_INFO, ...)` 记录 `add`/`del`/`state`/`start`/`stop`，失败类用 `LOG_WARNING`/`LOG_ERR`（若坚持写 stderr，至少去掉正文里的 `x3-offloadd[%ld]` 改为 `t=%lds`，避免与真实 PID 混淆）。建议把 `logd` 缓冲适度调大（如 `-S 512`）或在定制固件默认配置中调优（属固件配置建议）。

---

### P3-4（条件性隐患，当前 AP 模式实测安全）：fw4 `flow_offloading` 双开关打开、`flow add @ft` 在 `ct state` 规则之前且无规则计数器，跨配置/拓扑变化时可能与守护并发绑流
- **测试步骤**：只读查看 `/etc/config/firewall`、`nft -a list chain inet fw4 forward`、`nft list flowtable inet fw4 ft`、`lsmod | grep br_netfilter`、`ls /proc/sys/net/bridge`；跑 14s 912 Mbps 平板本地 `iperf3 -R` 下载前后/中抓 `conntrack` 和 `nft`。
- **原始数值**：
  - `/etc/config/firewall` 同时存在 `option flow_offloading '1'` 和 `option flow_offloading_hw '1'`。
  - `chain forward` handle 170：`meta l4proto { tcp, udp } flow add @ft`，**排在 `ct state vmap { established : accept, ... }`（handle 172）之前**，且该规则自身没有 `counter` 关键字（`nft list chain` 看不到它本身的 `packets/bytes` 计数增量，只能看 flowtable 或 conntrack）。
  - `flowtable ft`：`hook ingress priority filter; devices = { "lan1", "lan2", "lan3", "lan4", "phy0-ap0", "phy0-ap0.sta*", "phy1-ap0", "phy1-ap0.sta*" }; flags offload; counter`（ingress hook 绑在 DSA lan1–4 和 WiFi AP 接口上；没有 `eth0`）。
  - **当前 AP 模式实测安全结果**：`br_netfilter` 未加载（`/sys/module/br_netfilter` 不存在，`/proc/sys/net/bridge` 不存在）；14s 912 Mbps 下载中 `conntrack` 行数 29→27→26（平板流不进 conntrack），`HW_OFFLOAD` 恒 **0**；流量由守护的 tc-flower `mirred` 规则 + `in_hw` 承载（`br-lan` 软件桥接计数几乎不动，`phy1-ap0` 软件 TX 计数只涨 ~2 MB 而 `eth0` 涨 >1.1 GB）。
- **证据文件**：`runtime_raw/t7_extra.txt`、`runtime_raw/t4_t5/snap_all.txt`、`runtime_raw/t4_t5/iperf_out.txt`。
- **根因与风险评估**：AP 桥接流量目前只在 L2 二层转发，不会进入 `inet`（L3 IPv4/IPv6）的 `forward` hook，因此 `flow add @ft` 根本执行不到，不抢流量（这条很重要，**不要当成当前 AP 模式的 P1**）。隐患只在**配置/拓扑边界条件改变**时出现：如果有人加载/开启了 `br_netfilter`（桥接流量送进 IP forward hook）、或通过脚本/iptables 让部分流量在 `lan`/`wlan` 之间走 L3 `forward`，`flow add @ft` 会**不区分 `min_tcp`/`single` 直接对所有 TCP/UDP 流建 nft flowtable 项并做 `flow_offloading_hw` 硬卸载**，与 `x3-offloadd` 的 tc-flower 规则在同一 `lan`/`phy` ingress 位置争抢同一条流，使守护的卸载治理（`min_tcp` 门控、60s TTL、单流坍缩守卫）失效且难以观测。
- **修复建议**：既然本固件已有独立 `x3-offloadd` 专用卸载守护，建议在 AP 固件配置里显式关闭 `/etc/config/firewall` 中的 `option flow_offloading` 与 `flow_offloading_hw`（设为 `'0'` 并重启 firewall 一次 —— 注意本次审计为不影响其它人我们**未修改此配置**，留待 lead/脚本组决策）；或至少在 `x3-mode` 切路由模式脚本中统一裁决只启用一种硬件卸载路径。另若排障要看规则命中数，可给该规则补 `counter` 或靠 `nft list flowtable inet fw4 ft` / conntrack 判断。

---

### P4-1：`aps=` 接口列表只在启动时打印一次，2.4G 晚起后日志长期显示 `aps=phy1-ap0` 误导排障
- **测试步骤**：查看开机 dmesg 桥接事件时间与 `logread` 中的 `start ... aps=`；核对 `refresh_sta` 源码与运行期 `iw` 子进程 cmdline。
- **原始数值**：dmesg 显示 `phy1-ap0` 在 `[51.823]` 短暂 up 后 disable、`[112.742]` 才稳定 forwarding，`phy0-ap0` 在 **`[124.201]`** 才进 bridge；守护首启在 monotonic 55s（`01:58:14`），日志为 `start iface=eth0 aps=phy1-ap0 ...`，之后 40 多分钟 `logread` 里没有任何后续 `aps=` 更新。但同进程内实际早已每 10s 跑 `iw dev phy0-ap0 station dump`（捕获 3 次/30s），重启后也打印 `aps=phy1-ap0,phy0-ap0`。
- **证据文件**：`runtime_raw/t7_inventory.txt`、`runtime_raw/t7_extra.txt`、`runtime_raw/t1/idle_a_v2.txt`、`runtime_raw/t1/diag0_restore_restart.txt`。
- **根因分析**：`logmsg("start iface=... aps=%s ...")` 只在 `main()` 第 1195 行调用一次；`refresh_sta()`（第 312–416 行）每 10s 静默重算 `ap_list`/`n_aps`，从不记录变化。
- **修复建议**：在 `refresh_sta()` 里缓存上次打印的 `ap_list` 签名，发现集合变化时打一条 `logmsg("aps updated: %s", ...)`，消除运维误判（成本：零 fork，几行字符串比较）。

### P4-2：负载下 `/etc/init.d/x3-offloadd restart` CLI 异步提前返回；清理期间 `pidof x3-offloadd` 会因 pre-exec 子进程短暂报多实例
- **测试步骤**：跑 30 个并发 curl 使 `tc filter` 装上 35 条规则后，在 X3 内用 `/proc/uptime` 计时 `/etc/init.d/x3-offloadd restart`，记录返回瞬间与 +2s 的 `pidof`、规则数、`clsact` 与 `logread`；随后另测空载（`rules=0`）restart。
- **原始数值**：
  - 负载下 CLI 返回耗时 **0.45s**（`4770.61→4771.06`），但返回瞬间 `pidof x3-offloadd` = **`25582 23066`（2 个数字）**，`tc filter` 还剩 **10 条 `mirred`**；`logread` 显示旧进程 `23066` 正在逐个打 `del ... (shutdown)`，直到 monotonic `4772` 才打 `stop (...)`，`03:16:53`（monotonic `4773`）真正的新守护 **`25685`** 才打印 `start`；`t+2s` 时规则数刚清零、随后 ~0.5–1s 新守护重新把活跃流装满。**端到端完整切换约 3s**。全程 `clsact` 保持存在、最终单实例稳定、procd `respawn_count=0`。
  - 空载 restart CLI **0.12–0.18s**，返回即单实例、filter 0 条、`clsact` 在。
- **证据文件**：`runtime_raw/t6/restart_under_load.txt`、`runtime_raw/t6/restart_under_load_logs.txt`、`runtime_raw/t1/diag1_restart.txt`。
- **根因分析**：procd 停止流程向旧实例发 SIGTERM 并异步等待退出；守护 `cleanup()`（第 1072–1088 行）对每个已装流单独 `run_tc` fork/exec `tc del`（35 次）再跑 `sweep_prefs()` 固定 **48 次** `tc filter del` fork/exec（第 1030–1038 行），总计 ~83 次子进程串行执行 + syslog 写，耗时 1.5–2s。期间 `fork()` 出来的 `tc` 子进程在 `execve("/usr/sbin/tc")` 前 `comm` 与 `cmdline[0]` 还是 `x3-offloadd`，被 `pidof` 命中。procd 等旧进程退出后才拉起新实例（这点做得对，没有真正并跑两个守护），但 CLI 使用者不知道要等 2–3s。
- **修复建议**：① 验收/postcheck 脚本不要用裸 `pidof` 或 restart 返回当完成信号，改用 `ubus call service list` 匹配 `running=true` 且 `pid` 为单一值并校验 `/proc/<pid>/status` `PPid: 1`，restart 后预留 3–5s 收敛等待；② 代码侧优化 `sweep_prefs()`（先 `tc filter show` 一次只删存在的 pref，空表省掉 48 次 fork/exec，能把空载停机时间从 ~0.1s 降到 ~20ms，35 规则 cleanup 也能砍掉近一半 fork），缩短上述窗口。

### P4-3：只读盘点到的非守护杂项观察（`odhcpd` 空转常驻、管理 HTTP 未开 443；无测试残留端口或僵尸进程）
- **测试步骤**：`ps w`、`netstat -tulpn`、`uci show dhcp`、`ss` 检查。
- **原始数值**：
  - `odhcpd`（PID 1877，RSS ~876 KB）在 `dhcp.lan.ra='disabled'`、`dhcp.lan.dhcpv6='disabled'`、`maindhcp='0'` 下仍常驻运行，`netstat -ulnp` 中**没有任何 :547 监听**（纯空转，无功能影响）。`bridge-ra` 已由 `/usr/sbin/x3-ipv6` 保证关闭 RA 竞争，属 OpenWrt 默认服务未按模式裁剪。
  - `uhttpd` 监听 `0.0.0.0:80` 与 `:::80`（**只有 HTTP :80，没有 HTTPS :443**）；`dropbear` 监听 `0.0.0.0:22` 与 `:::22`；`dnsmasq` 绑 `127.0.0.1:53` 和 `192.168.1.13:53` 及本机 IPv6 地址。AP 桥接单 LAN 模式下无独立 WAN 口，22/80 在局域网可达属管理需要；`uhttpd` 明文 HTTP 在不可信 Wi-Fi 下安全性一般（其它安全审计员可能另评）。
  - 无 `x3eg`/`x3spray`/设备本机 `iperf3`/`http` 测试残留，无 9010/8099/5555 监听，无僵尸进程。（注：审计早期我们脚本自身留下的一个孤儿 `sh -s` PID 7097 已被我们发现并清理，非设备原有问题。）
  - `dmesg`：无 `warn`/`error`/`oom`/`timeout`/`beacon`/`watchdog` 报错；两条 `fail` 为 `rdinit=/init failed: -2`（内核正常 fallback）与 **`mt7915e 0000:01:00.0: eeprom load fail, use default bin`**（2.4G 卡 EEPROM 读取失败回退默认 bin，后续 Wi-Fi 固件加载与运行正常，2.4G STA 正常关联，记录给 Wi-Fi/硬件同事知悉）；17 个 `ring` 匹配全是 `registering`/`bringing` 子串误命中，无 ring/DMA 错误。
- **证据文件**：`runtime_raw/t7_inventory.txt`、`runtime_raw/t7_extra.txt`、`runtime_raw/final_recovery_x3.txt`。
- **修复建议**：AP 模式下若确认不使用 odhcpd 的 DHCPv4 联动/RA 服务可评估按需禁用（需确认 Maofan/管理面是否依赖其租约文件，非必要不动）；管理面 HTTPS 与否留给固件安全策略决定（非本轮守护 bug）。EEPROM `default bin` 回退建议对照工厂校准数据确认是否为预期分区路径（2.4G 当前发射功率 20 dBm、信道 9 正常工作）。


---

## 优化建议（不属 bug 的性能 / 资源 / 运维可观测性优化，纯建议，未改源码）

1. **已装 TCP 规则的 TTL 续期“原地续”而非“拆后重装”，并加随机抖动（优先级最高，收益直接）**
   - 现状：所有已装 TCP 规则 `exp = install_time + 60`，到期 `t >= f->exp` 一律 `delete_rule`（`offload_pass` 第 776 行、`tick` 第 1009 行），随后依赖 CPU 帧更新 `f->last` 再重新 `install_rule`。实测 38 流并发时，每分钟在 `t=+60..62s` 的 ~2.5s 内集中产生 38 次 `tc del` + 38 次 `tc add`（76 次 fork/exec），以及一次流量集体短暂回退 CPU 桥接的 CPU 尖峰（该 12.5s 切片子进程 CPU 增 +0.44s，而普通切片只有 ~0.04s），FOE 项同步解绑/重绑。
   - 建议：
     (a) 对“仍活跃”的已装规则只做 `f->exp = t + RULE_TTL` 原地续期不删规则（活跃判据可结合最近 `rate_check` 的 STA `tx_rate` 或采样少量 CPU/统计计数；若确实长时间无业务再删——业务结束但 STA 上还有其他流时可只靠现有 60s 兜底，或复用 nft/内核 flow offload 的 `lastused` 思想）；
     (b) 若保留周期重装策略，至少给 `exp` 加 ±10s 的确定性哈希抖动（如按 5 元组 hash 派生固定偏移），把同一批 `install` 的流打散，避免每分钟一次的齐刷刷 del+add 风暴。

2. **`rate_check` 的 `iw` 采样范围收窄 + 去除 `/bin/sh` 中间层**
   - 现状：任一 STA 有 1 条已装 TCP 流就对**全部 `n_aps` 个 AP** 每秒各 `popen` 一次 `iw station dump`（`rate_check` 第 816–821 行）；`popen` 会 fork 后 `execve("/bin/sh","sh","-c",...)`，再由 `ash` 二次 `execve` `iw`（1 fork + 2 execve），`run_cmd_capture` 每次 `malloc(16KB)` 并 `realloc` 扩张（实测单次 `sh -c iw` 约 7–10ms 子进程 CPU，2 个 AP 每秒 ≈ 2–2.3% 单核持续消耗，AP 越多线性放大）。
   - 建议：
     (a) 在循环前按 `dmac` 找到具体是哪些 STA 满足 `n==1`，标记它们所在的 AP（用 `sta_index_by_mac(f->dmac)` → `sta[si].ap`），只对 `need_aps` 位图里为真的 AP 跑 `iw`，单 5G STA 场景直接省掉一半 `iw` fork（2/s → 1/s）；
     (b) 用 `run_tc` 同款 `fork()+execv(IW_PATH, ...)`（或 `posix_spawn`）替代 `popen(cmd, "r")`，直接执行 `/usr/sbin/iw dev <ap> station dump`，绕过 `/bin/sh -c`（还顺带省去 `snprintf` 拼字符串命令、消除命令注入面；每 AP 每秒省 1 次 execve 与 shell 初始化 ~1.5ms CPU）；更彻底的做法是用 nl80211 socket 发 `NL80211_CMD_GET_STATION` 直接收属性，常驻 netlink socket 零 fork。
     (c) `run_cmd_capture` 对 `iw station dump` 初始缓冲可从 16KB 起并按 `fread` 返回值 `realloc`，或用栈上固定 64KB `char buf[]`（`station dump` 上限内无堆分配）；非关键路径可把 `MAX_FLOWS` 全表扫描改为维护 `used_list` 活跃链表（`tick` 与 `offload_pass` 每 200ms 三次扫 2048 个 176B 结构体共 ~360KB，改成只遍历活跃几十条能进一步省基线 CPU）。

3. **`AF_PACKET` 用户态抓包降载（显著降低高吞吐卸载时主线程 CPU）**
   - 实测 1 条 933 Mbps（~7.5 万 pps）已 `in_hw` 卸载的 TCP 流期间，守护主线程 CPU 仍达 ~3.3% 单核（`st_d` system 时间占大头：71 jiffies vs `ut_d` 28 jiffies），因为 `AF_PACKET`（`ptype_all`）在 `sch_handle_ingress`（tc-flower）**之前** 就收到副本，流量卸进 PPE 后守护依然每包 `recv` + 解析。
   - 建议：
     (a) 在 socket 上挂 **classic BPF 过滤（`SO_ATTACH_FILTER`）**：只放行 `ether[12:2]` 为 `0x0800`/`0x86dd` 的 IPv4/IPv6 TCP/UDP 包（非分片），把 ARP、mDNS/SSDP 组播、IPv6 邻居发现、广播等在内核态直接丢弃，避免唤醒用户态；
     (b) 用 `recvmmsg(..., 32~64, MSG_DONTWAIT)` 批量收包替代单包 `recv` 循环（每次最多 1024 次循环但每包一次 syscall），显著降低 `st_d`（system CPU）；
     (c) `handle_frame` 对已存在流可用纯 key 哈希快速路径（现已做 hash 表），减少非目标包开销。

4. **日志优先级与标签规范化（日志健康）**
   - 现状：`logmsg()` 全部 `write(2, ...)`，procd 将 stderr 全部按 syslog **`daemon.err`** 记录（正常 `add`/`del`/`state` 都是错误级！），且消息正文自带 `x3-offloadd[<%ld>now_s()]` 形似 PID 的方括号，外层 syslog 又有一个真实 PID 括号（`daemon.err x3-offloadd[2655]: x3-offloadd[3000]: ...`），`logd` 缓冲又只有 **128 KiB**。
   - 建议：改用 `syslog(LOG_INFO, ...)` 记录正常 `add`/`del`/`state`，仅失败/backoff 用 `LOG_WARNING`/`LOG_ERR`（或保留 stderr 但 procd 侧用 `stdout`/`stderr` 级别映射）；去掉正文里的 `x3-offloadd[%ld]` 或改成 `up=%lds`，避免正则误解析 PID；`diag` 日志按秒聚合成单行或仅在速率非零/有已装流时输出，避免冲刷 128 KiB 环形日志。

5. **`setup()` / `cleanup()` 的 `sweep_prefs()` 批量化（缩短停机/重启耗时）**
   - 现状：`sweep_prefs()` 固定循环 `for p in 200..247` 发起 **48 次 `tc filter del`** fork+exec（源码第 1030–1038 行），空表也照跑；`cleanup()` 先逐条删 `installed` 规则再跑 48 次 sweep。实测空载 restart CLI 0.12–0.18s（大头就是这 ~96 次 `tc` fork），35 规则负载 cleanup 约 1.5–2s。
   - 建议：改为先执行一次 `tc filter show dev eth0 ingress` 解析出当前 200–247 范围内**实际存在**的 pref 列表（只 1 次 fork），再只对这些存在的 pref 执行 `tc filter del`（空表时只需 1 次 fork 而非 48 次），收尾幂等效果完全相同；若一次都删失败再由现有 `reconcile` 60s 兜底。这样空载 restart/stop 可从 ~0.15s 压到 ~20–30ms，负载下停机时间大幅缩短（也可减少负载下 `pidof` 短暂撞见 pre-exec 子进程窗口）。


---

## 收尾恢复确认（全部实测通过，数据可复核）

证据文件：`runtime_raw/final_recovery_x3.txt`、`runtime_raw/final_recovery_host.txt`、`runtime_raw/final_recovery_tablet.txt`

### 1. X3 文件 sha256 / 模式 / IPv6 与 DHCPv6 / `/root` 状态
实测值（在 X3 上 `sha256sum` 原样输出）：

```
262eb4ed9ef608c4a3bc503546da22ed8a53377f0573278b7ad3e624ac7d278f  /etc/x3-offloadd.conf
262eb4ed9ef608c4a3bc503546da22ed8a53377f0573278b7ad3e624ac7d278f  /rom/etc/x3-offloadd.conf
70c73e95c4c6fc72e00b382cd8274d27ba07fc23dcae1dca7425fb59f145cf2c  /usr/sbin/x3-offloadd
70c73e95c4c6fc72e00b382cd8274d27ba07fc23dcae1dca7425fb59f145cf2c  /rom/usr/sbin/x3-offloadd
```

- `/etc/x3-offloadd.conf` 与 `/rom/etc/x3-offloadd.conf` **sha 完全一致**（前缀 `262eb4ed` 匹配，全文为默认 M5 配置：`min_tcp=1 min_udp=1 single=1 collapse_mbps=120 collapse_secs=3 diag=0`）。
- `/usr/sbin/x3-offloadd` 与 `/rom/usr/sbin/x3-offloadd` **sha 完全一致**（前缀 `70c73e95` 匹配，未被替换过）。
- `x3-ipv6` 模式：**`on`**（`/etc/x3-ipv6.mode` 内容为 `on`，`x3-ipv6 status` 输出 `mode=on rules=0`；最后已执行一次幂等 `x3-ipv6 on` 确认生效并打印 `x3-ipv6: on 已生效`）。
- `ra` / `dhcpv6`：`uci get dhcp.lan.ra` = **`disabled`**，`uci get dhcp.lan.dhcpv6` = **`disabled`**（实测原样输出 `ra=disabled dhcpv6=disabled`）。
- `/root`：执行 `ls -la /root` 只有 `.` 和 `..`（目录大小 0），**完全为空**（本次测试临时脚本与备份均放在 `/tmp`，也已全部清除；`ls /tmp/.m5*` 确认 `NO .m5 scratch files in /tmp`）。

### 2. 守护进程与 `eth0` qdisc 状态
- **单实例运行正常**：
  - `pidof x3-offloadd` 实测输出：**`25685`**（1 个 PID）。
  - `/proc` 遍历核实：`entry: pid=25685 comm=(x3-offloadd) state=S ppid=1`（唯一一个 `comm=(x3-offloadd)` 进程，`PPID=1` 直接受 procd 管理）。
  - `ubus call service list` 显示 `instance1: running=true, pid=25685, respawn_count=0`（无异常 respawn）。
  - 守护当前 `VmRSS=444 kB`，`fds=4`，最新 `state` 日志 `fail=0`。
- **`eth0` qdisc**：`tc qdisc show dev eth0` 实测包含 **`qdisc clsact ffff: parent ffff:fff1`**（正常保留），其余为默认 `mq` / `fq_codel`。
- **tc filter 收敛**：最终快照时 `tc filter show dev eth0 ingress` 的 `mirred` 规则数为 **0**（平板规则为 0，环境瞬时规则也为 0），无任何测试残留规则。

### 3. 平板 WiFi 与进程/文件状态
- `adb -s TABLET-SERIAL shell 'cmd wifi status'` 实测：`Wifi is connected to "X3_5G"`，`BSSID: f0:11:22:33:44:68, MAC: 02:aa:bb:cc:dd:ee, IP: /192.168.1.143, Supplicant state: COMPLETED, Link speed: 2401Mbps, Frequency: 5180MHz`。
- `ip addr show wlan0`：`inet 192.168.1.143/24 ... wlan0`（正确网段与 IP）。
- 平板无残留测试进程（`ps -A` 无 `curl`/`iperf3`/测试脚本；测试期间临时启动的 `iperf3` 服务和 curl 均已按 PID 清理），`/data/local/tmp` 下无任何 `.m5*` 文件，原有 `rxs.sh`（345B、mtime `02:35`）未改动。

### 4. 主机（NAS）侧恢复确认
- 原有 `iperf3 -s -D`（PID `565273`，监听 `5201`）与原有 `python3 -m http.server 8099 --bind 0.0.0.0 --directory /tmp`（PID `1253799`）**均保持原样运行未重启**。
- 测试期间临时启动的 UDP 测试 `iperf3`（端口 `5202`）与 UDP 正向测试在平板侧的服务均已关闭：`ss -ltnp | grep 5202` 输出 `no 5202`。
- 测试放在主机 `/tmp` 的临时小文件 `/tmp/m5_small.bin` 已删除（`No such file or directory`）。
- **主机监听端口与基线 diff 完全一致**：`ss -ltnp` 当前所有 `LISTEN` 地址+PID 列表与测试前 `baseline_host.txt` 做 `diff` **无任何差异**（未多开端口、未关原端口）。
- 所有产出仅写入本机 `/tmp/m5audit_r1/`（报告 `runtime_report.md` 与 `runtime_raw/` 原始数据目录），**未写入或污染 `<vol1>/.../x3-owrt/reports`**。
- 全程未刷机、未执行 `x3-mode router`、未执行 `reboot`。
- `postcheck` 按任务书要求由 lead 统一运行，本审计员未运行。

---

状态: COMPLETE — 全部 7 大必做测试组 + 10 分钟高流转 RSS/fd 浸泡 + IPv6 卸载/单流冷却 2 项附加验证完成；结论：P0=0、P1=0（2.4G 晚起漏学、reconcile 256KiB 假消失重装、AP 模式 nft flowtable 抢流三项疑似 P1 均被实测排除）、P2=1（单流 rate-low 冷却硬编码 300s 致同 5 元组长连接恢复后仍掉速 ~890→~350 Mbps / 整机 CPU 38%→84% 达 5 分钟）、P3=4（diag=1 空闲 fork 与日志洪峰、rate_check 对所有 AP 而非目标 AP fork iw 且经 sh 双层 exec、全部日志以 daemon.err 记录并内嵌假 PID 标签、fw4 flow_offloading 跨拓扑条件性隐患但当前 AP 模式实测无冲突）、P4=3（aps= 仅启动打印一次误导、负载 restart 异步返回与 pidof 瞬态子进程误报窗口、odhcpd 空转/HTTP 仅 80 等只读观察），另有非 bug 性能/资源优化建议 5 条；最终 sha/单实例/clsact/x3-ipv6 on/ra=dhcpv6=disabled/`/root` 为空/平板连回X3_5G/主机端口不变 已全部实测复核通过。
