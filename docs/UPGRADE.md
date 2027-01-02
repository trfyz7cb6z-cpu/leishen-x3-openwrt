# 升级 / rebase 指南（UPGRADE）—— 换 OpenWrt 基线时怎么做

> 本项目是 OpenWrt 6.18.64 fork（`m3-work/openwrt`）+ 大量 EN7523/PPE 补丁；内核/PPE 改动很深，**换基线不能直接 `git merge`**，按下面清单重做并回归。

## 1. 补丁面（必须带过去的东西）
- **内核/PPE**：`patches-m3d/`（= 仓库 `patches/kernel/`）。**当前全量补丁 = `m6-kernel.patch`**（81,656B，1084+/254-，sha256 `b5c323dace594b0841dfaf3d63cdb2bbbd14fdda0f759e676ec80f6dd49e2f07`；历史 `m5-kernel.patch`==`m4-kernel.patch` 45,826B 同值，仅 M4/M5 用）。`airoha_ppe-l2-bind.patch` 是 M3d 早期实验补丁，**不要再叠加到 m4/m5/m6 上**（已包含且含旧调试代码）。`experiments/` 为历史实验脚本/补丁（部分需按本机 MAC 设环境变量）。核心：
  - **PPE ethertype 走查表**（0xED0..0xEEC）补 8 字（0x88A88100/0x08000000/0x000086DD/…）—— 不补就认不出 0x0800 → 无 5T 查表（900 不成立）
  - **FOE 条目 64B / `PPE_ENTRY_SIZE` 按 SoC（7523=64）**、`TB_CFG=0xEF403FB4`、`TB_BASE=foe+0x4000*64`
  - **ht0 槽位哈希**（IPv4 HNAPT）：`V = 4 * fold7(0x34567812 ^ kw[0] ^ kw[1] ^ kw[2])`（`kw` 为 3 个 key 字，槽组为 `[V..V+3]` 4 槽——**注意组首是 `4*fold` 而不是 fold 本身**；满桶不覆盖，IPv6_5T 同组偏移另算 9 字）
  - **L2B/ETYPE/ETBL 回读**、`regs`、`cat ppe/{bind,entries,raw}` 越界修复（80B vs 64B）—— 别再 panic
  - 驱动 `airoha_ppe_setup_tc_block`：只收 `FLOW_BLOCK_BINDER_TYPE_CLSACT_INGRESS`（tc/nft 都是这个 binder）；`airoha_foe_entry_set_ipv4_tuple` 的 `udp` 位（UDP offload 依赖）
- **DTS**：`en7523-sr3101fa.dts`（+ `.dtb`）—— 分区/mtd、WiFi（mt7916 pcie + eeprom-name）、eth0/switch、LED、按钮。
- **rootfs 附加**：`patches/rootfs/` 包含守护 C 源/二进制构建说明、`x3-ipv6`、`x3-mode`、`x3-wifi24.init`、`x3-bridge-ra.init`、init 脚本、conf、`dhcp.config`/`firewall.config`（ROM 默认配置）、sysctl `80-x3-ipv6.conf`、hotplug `90-x3-ipv6` 与 `30-x3-flowtable` 等（映射见 `patches/rootfs/README.md`）。当前 M6 #5 守护为 **`x3-offloadd` v6.6**（专属 `handle 0x100..0x12f` 精确操作、grace/dump-fail 两遍合并 fresh 优先、pref 冲突识别跳过（含目标 tc `Invalid argument`/`does not match`，无 qdisc 除外）+全占 10s 退避、`clsact` 三态、12s 守卫驻留重武装、`run_capture` fd 安全、`--help` 在锁前、cleanup 先 qdisc del、只删自建 clsact；默认 `min_tcp=1 min_udp=1 single=1`），init `S96`/`K10`；`x3-ipv6`（`+S34`，见 `patches/rootfs/x3-ipv6.init`，`prefer4` 持久化；`on`/`bridge-ra` 由脚本负责 RA 去竞争）；`x3-wifi24`（`S10`，仅 RAM uci delta 延迟）；`x3-mode`（组网：逐文件同目录原子恢复避免 overlayfs 目录 mv 白化、PENDING 3 行 nonce/seen/boot_id + `$!` timer pidfile + `confirm` 守卫、失败清 uci delta）；`mt7916_eeprom.bin`（4K 校准）；LuCI 主题（MaoFan）；`/etc/init.d/wpad` 需为 AP+STA 双启版（见 `patches/openwrt/wifi-ap-only/`）。
- **内核 config**（`m3-work/openwrt` 的 `.config`/target config）：`CONFIG_NET_CLS_FLOWER`、`CONFIG_NET_ACT_MIRRED`、`CONFIG_NET_SCH_INGRESS`、`CONFIG_NFT_FLOW_OFFLOAD`、`CONFIG_NF_FLOW_TABLE`、`CONFIG_NF_CONNTRACK_BRIDGE`（未设，桥接不走 nft）、`CONFIG_PPE`/`airoha_*` 相关、`CONFIG_MT76*`（WED）。
- **fw4**：`flow_offloading=1`、`flow_offloading_hw=1`（AP 桥接走 tc 守护；路由模式由 fw4 nft flowtable `flow_offloading_hw=1` 自动 HNAPT 卸载，见 `M3_acceptance §27`）；`flowtable ft` devices 含 lan1-4/phy*（不含 eth0）；路由模式 NAT offload 已实测可用（§27）。

## 2. 步骤（建议）
1. 新基线 → 合入 `airoha_ppe` 等驱动补丁与 `en7523-sr3101fa.dts`；先只求**能启动 + 网口 + WiFi**（M3/M3c 里程碑，见 `reports/M3_acceptance.md §1–§6`）。
2. 打开 PPE offload：确认 `cat /sys/kernel/debug/ppe/flows` 出现 `BND IPv4 5T`（tc 规则）；本地 iperf3 -R -P4 ≥850。
3. 装 `x3-offloadd`（C 版，`patches/rootfs/`）+ init；跑 `tools/x3_regression.sh`（`docs/TESTING.md` 清单）。
4. 组网/开关脚本（`x3-mode`/`x3-ipv6`/`x3-wifi24`）拷回；`x3-mode confirm` 流程别丢（5 分钟自动回退）。
5. 打包（`scripts/build-image.sh`）→ postcheck 41/41 → 回归 → 更新 `CHANGELOG.md`/`M3_acceptance.md` + 归档/仓库。

## 3. 已知易踩的坑
- `cat ppe/{bind,entries,raw}` 在 7523 上 64B 槽：`debugfs` 越界会 panic（M3i 已修；不要退回旧版）。
- `tc flower` 规则 `skip_sw` + `mirred egress redirect dev <ap>`：AP 必须在（STA 在线）；规则要带 `src_mac/dst_mac`。
- **单流门控（M5 起已纠正旧结论）**：单流“坍缩”旧结论是测试源拥塞+`min_tcp=2` 门控导致；当前默认 `min_tcp=1 single=1`（单流直接卸载，抗抖动守卫连续 3s<120 Mbps 且样本间隔 ≤2s 才回退 CPU，`cooldown_secs=60` 内 CPU 恢复 ≥180 Mbps 2s 自动解锁）。切勿按旧文档改回 `min_tcp=2`。
- IPv6 自 M4 起可硬件 offload（64B `IPv6_5T`；`x3_ipv6_offload=1` 默认，可 `echo 0 > /sys/module/airoha_eth/parameters/x3_ipv6_offload` 关闭）。旧版 `x3-ipv6 prefer4` 仍可用（强制客户端走 IPv4）。
- 2.4G 只有 ~250–300：`x3-wifi24` 延迟 90s 起 2.4G，避免客户端抢连。
- `i18n`/固件：`mt7916_wm/wa/rom_patch` 来自 linux-firmware（可再分发）；EEPROM 校准不在固件包里，放在 rootfs `/lib/firmware/mediatek/mt7916_eeprom.bin`。
- 备份/回滚见 `BACKUP.md`；`rollback` 偶发暖重启不起 → 断电。
