# 雷神 X3（FiberHome SR3101FA_R1A / EcoNet EN7523）OpenWrt 移植

本项目记录雷神 X3（SR3101FA，SoC EN7523 + 2×MT7916，2×Cortex-A53 跑 32 位 ARMv7）从逆向到可日常使用的 OpenWrt 6.18.64 移植全过程：逆向档案、内核/PPE 补丁、rootfs 定制脚本与 C 守护、打包/刷机/校验工具、验收与独立审核报告。

> 当前状态（设备实机）：B 槽运行 **OpenWrt M6 #5**，A 槽保留原厂固件。

## 当前版本（M6 #5，2027-01-02 19:2x 刷入验证；Round-3 五路复验剩余项全量整改终版）

- **five（`tclinux_info B`）**：`0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742`；`postcheck` **41/41**。
- **内核补丁**：`patches/kernel/m6-kernel.patch`（81,656B；4 文件 1084+/254-，sha256 前缀 `b5c323da`）；编译出 `Image` 14,778,880B（sha256 前缀 `9f9e6e66`，6.18.64 `#50`）。
- **镜像与文件哈希前缀**：
  - `KernelB.bin` 4,541,008B `f7f4a29f` / `KernelB.pad` `0db99339`
  - `RootfsB.bin` 6,118,070B `07f35d73` / `RootfsB.pad` `b8449de3`
  - `root.squashfs` 6,117,186B `f9b6b5f7`（946 个常规文件）
- **守护与脚本**：
  - `x3-offloadd` **v6.6**：103,560B，sha256 前缀 `1898d5b1`（源码 `x3-offloadd.c` 66,401B，`621b4030`）
  - 配置 `/etc/x3-offloadd.conf`：`min_tcp=1 min_udp=1 single=1 collapse_mbps=120 collapse_secs=3 cooldown_secs=60 diag=0`（sha 前缀 `748f17fe`）
  - `x3-ipv6`（10,720B，sha 前缀 `502ef7c5`）、`x3-mode`（23,045B，`e2cbfd3e`）、各 init 与默认 `dhcp`/`firewall`（映射见 `patches/rootfs/README.md`）。

### M6 #5 做了什么

在 M6 #4（Round-1 121 项 + Round-2 五路复审整改）基础上，修复 **Round-3 原 5 位复审员逐项复验**发现的剩余问题：内核 R3-1 stats 非 7523 计数条件与锁内同 `ib1` 快照、R3-2 7523 单次解析 tuple 与 candidate 过滤、R3-3 `flush_owner` OOM 非分配兜底；守护 v6.6 两遍合并（fresh 优先）、冲突 pref 识别跳过（含目标 tc `Invalid argument`）、`--help` 锁前、cleanup 快清；脚本逐文件同目录原子恢复（避免 overlayfs `/etc/config` 目录白化）、PENDING 3 行 boot_id 计时器与 `$!` pidfile、恢复锁超时不裸奔、`prefer4` 回滚准确；公开仓深度脱敏器与工具去硬编码/健壮性。详见 `docs/reports/M3_acceptance.md §28.6` 与 `CHANGELOG.md`。

### M6 #4 历史（Round-2 五路复审整改，已被 M6 #5 取代）

M6 #4（2027-01-02 15:1x，five `0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2`，守护 v6.5）完成 Round-2 五路复审全部问题修复：内核 flowtable 超时/owner 互清/VLAN 与 IPv6 mangle；守护 v6.5 专属 `handle 0x100+`；脚本 prefer4 持久与原子恢复。详见 `docs/reports/M3_acceptance.md §28.5` 与 `CHANGELOG.md`。
### M6 #1–#3 历史（Round-1 修复）

M6 是在 M5 之后做一次地毯式全面体检后的修复版。5 位独立审核员分别深审内核 PPE、守护 C、rootfs 脚本/生命周期、真机运行时、文档/归档/zip/公开仓，另加 lead 自查。Round‑1 合计发现 **121 项问题（P0=2、P1=17、P2=37、P3=33、P4=32）**，全部修复后构建 M6 并重刷实机验证：

- **内核**：修复 `flow_offload_stats` 对未绑定流 32 位下溢（会导致路由模式 nft flowtable 误过期）；keepalive 刷新从每副本扫 512 桶降为限频兜底+属主校验；槽归属一致性（`flow_entry_update`/`remove_flow`/`foe_bind`）；去非 5T RX hash 节流；禁用 7523 LRO 槽写入；IPv6 端口 mangle 回填；拒绝部分掩码/VLAN/无 redirect 规则；`FLOW_BLOCK_UNBIND` 清属主流。
- **守护 v6.4**：`POLLERR` 自愈与 ifindex 变化重建 socket；AP 快照缺失宽限与漫游去重；子进程超时+截断标志+排空；`clsact` 自动重建；单实例 `flock`；`cooldown_secs` 默认 60s 且 CPU 恢复 ≥180Mbps 连续 2s 自动解锁重装；syslog `daemon.info` 真 PID。
- **脚本/默认配置**：ROM `dhcp`（lan `ignore=1` + `config odhcpd`）与 `firewall`（默认 flow_offloading）烘入；`x3-mode` 原子备份/恢复与时间戳 deadline；`x3-ipv6` 原子 nft 批次与路由模式 prefer4；`x3-wifi24` stop 不再持久关 2.4G；init 头精简使 `rc list` 显示 enabled；补 K 链。
- **工具/仓库**：修复 `tools/x3_flash.py` 曾被脱敏脚本破坏的 `SHA_A_FLAG_FULL`（P0）；公开版工具不内置真实口令/序列号，改用环境变量与自动探测（见下方「工具使用」）。

完整验收、审核计数与实测见 `docs/reports/M3_acceptance.md §28` 与 `CHANGELOG.md`。

## 历史版本（简）

- **M5**（2027-01-02 03:4x）：单流 TCP 默认硬件卸载 + 抗抖动守卫；根因纠正（单流“坍缩”主要是测试源拥塞 + 旧 `min_tcp=2` 门控）；同日追加确认**路由模式 NAT 硬件 offload 可用**。five `0x456890,0x6d5c,0x44f7bf,0xcc,0x5ce1ee`。
- **M4**（01-02 01:5x 终版）：突破 IPv6 硬件 offload（`IPv6_5T` 64B 紧凑布局）+ RA 竞争修复。five `0x456f04,0x6d5c,0x44fe32,0xcc,0x5ce232`。
- **M3l / M3k / M3j / M3i 及更早**：见 `CHANGELOG.md` 版本表（按实际刷入顺序排列）与 `docs/reports/M3_acceptance.md`。

## 仓库结构

| 路径 | 内容 |
|---|---|
| `docs/RE_X3.md` | 逆向总档案（硬件/分区/启动链/升级与闪写格式/PPE/网络/WiFi/实测） |
| `docs/reports/` | 全过程报告：验收 `M3_acceptance.md`、基准、构建、刷写、M5/M6 审核报告等（按时间累积） |
| `docs/reports/README.md` | 报告目录索引与「公开仓未导出文件」说明 |
| `docs/BACKUP.md` | 备份/恢复/重建：精确 mtd 分区表、回原厂、从源码重建 |
| `docs/TESTING.md` | M6 回归清单（区分脚本自动项与手动项） |
| `docs/UPGRADE.md` | 换 OpenWrt 基线时的补丁/rootfs 文件面与合并步骤 |
| `CHANGELOG.md` | 版本变更日志（M2…M4→M5→M6 顺序表 + 各版本详情） |
| `patches/openwrt/` | OpenWrt 移植改动：`m3-x3-fork-changes.patch`、`.config`、DTS/固件与 WiFi 补丁 |
| `patches/kernel/` | 内核补丁：当前全量 **`m6-kernel.patch`**；`m5-kernel.patch`（与 `m4-kernel.patch` 相同）等为历史；详见 `kernel/README.md` |
| `patches/rootfs/` | 当前 rootfs 自定义文件全集（守护源码/init/脚本/默认配置/sysctl/hotplug）与路径映射 `README.md` |
| `patches/experiments/` | 900M 追因的历史实验脚本与补丁（参数化环境变量，见 `README.md`） |
| `patches/maofan/` | 第三方 MaoFan 包的 SHA256 清单与说明（**不随仓库分发安装包**） |
| `tools/` | 打包、校验、刷机、基准测试工具（公开版不内置真实口令） |
| `release/` | 仅各版本 `README.md` 与 `SHA256SUMS.txt` 元数据（**不含 `.pad`/`flag` 二进制**） |
| `scripts/` | 构建脚本样例（`.example` 文件） |

> 文档中出现的内部目录名（`x3-owrt/`、`m3-work/`、`patches-m3d/`、`x4-re/`）是当时工作区目录名，与本仓库的对应见 `docs/INDEX.md`。

## 阅读顺序

1. `docs/RE_X3.md` — 逆向总档案。
2. `docs/reports/M3_acceptance.md` — 验收总表（§28=M6，§27/§26=M5，§25=M4）；`benchmark.md` — 基准。
3. `docs/BACKUP.md`、`patches/rootfs/README.md`、`patches/kernel/README.md` — 备份与怎么构建。
4. `docs/reports/flash_plan.md`、`flash_exec_log.md`、`tools/x3_flash.py` — 怎么刷、怎么回退。
5. `docs/TESTING.md` 与 `tools/x3_regression.sh` — 怎么回归。
6. 900M 追因与早期记录：`docs/reports/whnat_vendor_analysis.md`、`wed_tx_analysis.md`、`ppe_hash_re.md`、`offload_experiments_m3f_m3g.md`、`stock_foe_dump_analysis.md` 等。

## 构建（概要）

- **OpenWrt 基线**：`sirherobrine23/openwrt` 的 airoha 分支（`ae8dff00c57231f21a2df6e3e84d656d7223b702`）；X3 改动 = `patches/openwrt/m3-x3-fork-changes.patch`（另见 `patches/openwrt/` 内 `.config` 等）。先刷前请把补丁里的占位 MAC/口令/公钥改成你自己的。
- **内核**：6.18.64 airoha 内核树（需 `TEXT_OFFSET=0x88000`）；**当前完整内核补丁单独应用 `patches/kernel/m6-kernel.patch` 即可**。
  - 注意：`patches/kernel/airoha_ppe-l2-bind.patch` 是 M3d 时期的历史实验补丁，**不要再叠加到 m4/m5/m6 上**（其中的 L2 绑定修复已包含在 m4+ 补丁中，叠加会冲突并带回已删的调试打印）。
- **rootfs 自定义文件与守护编译**：
  - `patches/rootfs/` 映射表见 `patches/rootfs/README.md`。
  - `x3-offloadd` 编译：`arm-openwrt-linux-muslgnueabi-gcc -Os -static -Wall -Wextra -o x3-offloadd x3-offloadd.c`（源码存为 `.c` 后缀），再 `strip`。
  - `mksquashfs4` 参数见 `docs/BACKUP.md §3`（xz `-Xpreset 9`、256k 块、`-nopad`、`-root-owned`）。
- **打包成 X3 双槽格式**：用 `tools/x3_image_pack.py pack`（需你自己的原厂 `mtd7`/`mtd10` 作模板），再用 `tools/x3_verify_out.py` 校验（应输出 `RESULT: PASS` 与 five）。

## 工具使用（公开仓版）

公开仓工具**不含任何本机口令/序列号/telnet key**，运行前通过环境变量传入：

| 环境变量 | 作用 |
|---|---|
| `X3_HOST` | X3 管理 IP（不设时自动探测 `192.168.1.13` / `192.168.1.14`；也可传 `--host`） |
| `X3_STOCK_ADMIN_PW` | 原厂 telnet 登录的 `admin` 口令（优先于 `X3_ADMIN_PW`；原厂 telnet） |
| `X3_STOCK_ROOT_PW` | 原厂 `su` 提权的 root 口令（优先于 `X3_ROOT_PW`；原厂 telnet/su） |
| `X3_ROOT_PW` | OpenWrt root 口令（`postcheck` 登录用；若未设 `X3_STOCK_ROOT_PW` 时原厂 `su` 回退用它） |
| `X3_ADMIN_PW` | OpenWrt LuCI `admin` 口令（`postcheck` 用；若未设 `X3_STOCK_ADMIN_PW` 时原厂 telnet 登录回退用它） |
| `X3_TELNET_KEY` | 原厂 telnet 后门 key（不设时先自动从本机 ARP 邻居表读该 IP 的 MAC 并转成大写去冒号；ARP 也查不到时报错提示设置） |
| `X3_SSH_KEY` | OpenWrt 的 SSH 私钥路径（默认 `/tmp/x3_ssh_key`，请改成你自己的密钥路径） |
| `X3_HTTP_IP` | 宿主 HTTP 服务 IP（也可传 `--http-ip`；不设时按访问 X3 的出口 IP 自动探测） |
| `X3_HTTP_BASE` | 完整 HTTP base URL（也可传 `--http-base`，例如 `http://<host-ip>:9010`；优先于 `X3_HTTP_IP`/`--port`） |
| `X3_LAN_MAC` | 可选：`postcheck` 要求输出 MAC 中包含该值（不设则只校验存在合法 `link/ether` 并打印实际值） |

> **`X3_ADMIN_PW` 双语义注意**：它主要表示 **OpenWrt LuCI admin** 口令；只在你没设 `X3_STOCK_ADMIN_PW` 时才回退给原厂 telnet `admin` 使用。为避免“flash 用原厂口令、postcheck 用 LuCI 口令”互相覆盖，**推荐显式分开设 `X3_STOCK_ADMIN_PW`/`X3_STOCK_ROOT_PW`（原厂）与 `X3_ADMIN_PW`/`X3_ROOT_PW`（OpenWrt）**。
>
> **postcheck 项数说明**：设齐 `X3_ROOT_PW` 与 `X3_ADMIN_PW` 时为 **41 项**（`POSTCHECK PASS (41/41)`）；未设口令时 3 项登录检查打印 `SKIP` 不计入 → **38 项**（`POSTCHECK PASS (38/38)`）。`--tclinux` 请传当前构建 five（M6 #5 = `0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742`，否则该项 FAIL）。带 `--host` 可在原厂 B 槽（默认 `192.168.1.14`）与 OpenWrt（`192.168.1.13`）间指定 IP。

常用命令（在**有 pad/flag 的目录**里执行刷机——公开仓 `release/` 没有 pad，见下）：

```sh
# 1) 把含 KernelB.pad / RootfsB.pad / flag-A.bin / flag-B.bin 的目录用本机 HTTP 提供给 X3 下载（假设主机 IP 192.168.1.15）
python3 -m http.server 9010 --bind 0.0.0.0 --directory <含pad的目录>
# 2) 另一个终端（OpenWrt 有 SSH；原厂走 telnet；host 自动探测 .13/.14）：
export X3_STOCK_ADMIN_PW=<原厂telnet口令> X3_STOCK_ROOT_PW=<原厂root口令> X3_ROOT_PW=<OpenWrt root口令> X3_ADMIN_PW=<LuCI admin口令> X3_SSH_KEY=<你的私钥>
python3 tools/x3_flash.py rollback --outdir <含pad的目录> --port 9010 --reboot
# 原厂 A 槽起来后（默认 http://192.168.1.14/），开 telnet 后门：
curl "http://192.168.1.14/telnet?enable=1&key=<br0 MAC 大写去冒号>"
python3 tools/x3_flash.py flash --outdir <含pad的目录> --port 9010 --reboot
# 3) 等待 ≥150s（5G DFS CAC + 2.4G 延迟 90s）；postcheck 必须带 --tclinux（M6）：
python3 tools/x3_flash.py postcheck --mode openwrt --host 192.168.1.13 --tclinux 0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742
```

回归冒烟（公开版脚本也不内置序列号）：

```sh
S=root@192.168.1.13 KEY=<私钥> ADB=<平板adb序列号> NAS=<本地iperf3服务器IP> ./tools/x3_regression.sh
# 只跑设备侧检查：./tools/x3_regression.sh --no-adb
```

> **重要**：公开仓 `release/` 只有 `README.md` + `SHA256SUMS.txt`，在公开仓目录执行 `sha256sum -c SHA256SUMS.txt` 会报二进制缺失、也不能直接拿 `release/` 去 `flash`。带 `.pad` 的完整发布目录只在私有归档中（或你自行构建）。

## 实测能力与已知边界（M6 #5）

- **AP 桥接（主用）**：IPv4 硬件 offload（tc-flower→PPE）单流默认卸载（`min_tcp=1`），本地单流实测 941 Mbps 量级；多流接近千兆。IPv6 硬件 offload 自 M4 起支持（`x3_ipv6_offload=1` 默认，可用内核参数关闭，守护会随之停学并删已装 IPv6 规则）。
- **路由模式（`x3-mode router`）**：IPv4 NAT 硬件 offload 由 fw4 默认 `flow_offloading=1` + `flow_offloading_hw=1` + nft flowtable 自动完成（不依赖 `x3-offloadd`）。M6 修掉了会误过期 HNAPT 流的 `flow_offload_stats` 下溢问题。
- **单流守卫**：`single=1` 只在“该 STA 仅 1 条已装 TCP 且曾 ≥280 Mbps、连续 ≥3s <120 Mbps（样本间隔 ≤2s）”时回退 CPU；冷却后 CPU 恢复 ≥180 Mbps 2s 自动解锁重装。
- **IPv4 优先开关**：`x3-ipv6 prefer4` 只是让新客户端不再收到 RA（要重连 Wi-Fi 才生效）；AP 模式下靠 bridge forward 链，路由模式下同时临时关本机 odhcpd RA。
- **吞吐与丢包的外部因素**：公网单流/多流速率受测试源与运营商链路波动影响（某些镜像源自身 WAN 拥塞，HW/CPU 都会抖）；2.4G（802.11n 20/40MHz）正常速率上限远低于 5G（AX 160MHz）；2.4G 默认延迟 90s 启动是为了让客户端先连上 5G（5G 有 DFS CAC 时约 60–120s 才稳定出现）。
- **pref 数量上限**：守护规则池 48 条（pref 200–247）；满 48 时对额外候选流退避而不淘汰已装流。
