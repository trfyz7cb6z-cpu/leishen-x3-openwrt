# patches/kernel — 内核/PPE 补丁与演进记录（M6 #5）

本目录记录 M3d 相对 M3c 的全部改动与来源，供复现与审计。

## 1. 内核 tc 配置（target/linux/airoha/config-6.18 追加）
```
CONFIG_NET_CLS_ACT=y
CONFIG_NET_SCH_INGRESS=m
CONFIG_NET_CLS_FLOWER=m
CONFIG_NET_ACT_MIRRED=m
```
构建：`m3-work/build-ns.sh target/linux/compile`（日志 `m3-work/logs/build10-tc.log`，BUILD_RC=0，13:04–13:19）。
产物：`Image 14,778,880B sha 31bd3ec6d4bc…`（+64B）；`dtb` 未变 `6640028f…`；
`net/sched/{act_mirred,cls_flower,sch_ingress}.ko` → strip 后进 rootfs：14,184 / 54,140 / 11,776 B（vermagic `6.18.64 SMP mod_unload ARMv7 p2v8`）。

## 2. tc 工具（iproute2 6.1.0，arm musl，手工交叉编译）
来源：`https://codeload.github.com/iproute2/iproute2/tar.gz/refs/tags/v6.1.0`（解包到 `/tmp/iproute2-6.1.0`）。
工具链：`m3-work/openwrt/staging_dir/toolchain-arm_cortex-a7_gcc-15.3.0_musl_eabi/bin/arm-openwrt-linux-muslgnueabi-*`。
要点：无 flex/bison → 不编 ematch（`TCOBJ` 只列 tc 核心 + `q_clsact/q_ingress/q_fifo` + `f_flower/f_matchall` + `m_mirred/m_gact/m_csum` + 全部 `q_*.o` 除 q_atm）；`lib/libutil.a` 需补 `mpls_ntop/ax25_ntop/rose_ntop/netrom_ntop/mpls_pton`；`get_libbpf_version` 用 1 行 stub 返回 0。
产物：`tc/tc` 345,572B → strip 309,700B，sha256 `a2fc99a1483a674dc395842b375d6b39e028117abe692a29374167d8ba7cfd28`；`tc -V` = `tc utility, iproute2-6.1.0`；依赖仅 `libgcc_s.so.1`/`libc.so`（musl）。
说明：仅 tc 子集（无 ip/bridge/ematch/ipt）；命令 `tc qdisc add dev eth0 clsact`、`tc filter add dev eth0 ingress protocol all pref N flower indev eth0 skip_sw src_mac S dst_mac D action mirred egress redirect dev phyX-ap0` 实测可用（见 §4）。

## 3. MaoFan v1.3.6（主题 + 仪表盘 + 采集器 + STUN）
来源：`https://github.com/huladabang/luci-theme-maofan` release v1.3.6（`/tmp/maofan/`）：
| 文件 | 字节 | sha256 |
|---|---|---|
| luci-app-maofan_1.3.6-r1_all.ipk | 87,064 | a78a955ade40b12c0d467ce527cd746d9c59503623ff79eaa766dea6a4bf73a2 |
| luci-theme-maofan_1.3.6-r1_all.ipk | 39,521 | c6063ead656a35151df47ec7c272f158f8c9a1d27fd4d1ddc7e219c5b6c838e5 |
| maofan-data_1.3.6-r1_all.ipk | 88,323 | 010d88a30b73f6dbc52a0f0ab46f42af6e3569407f574fd6b37b65224230db9f |
| maofan-stun-linux-armv7 | 70,180 | b204634ff681e511bd10cff0133692c6d51068f073059f63cfa37dac10bca77b |
集成：三个 ipk 的 data 解包进 rootfs（41 个文件，权限统一 755）；`maofan-stun` → `/usr/libexec/maofan-stun`；
`/etc/config/luci`：`mediaurlbase=/luci-static/maofan`、`themes.Maofan=/luci-static/maofan`；
`/etc/config/maofan`：`interval` 由默认 3 改 5（降低采集开销；A/B 空闲 +5–8% CPU，吞吐无系统差异）；
`/etc/rc.d/S95maofan-collector` → `../init.d/maofan-collector`（开机启用）。
未验证：仪表盘视觉/交互（无图形浏览器）；`maofan-stun` NAT 检测（AP 模式 WAN=lan bypass，未实测）；升级检查（需外网）。

## 4. L2 桥接 offload 试验（结论：无效，未随镜像发布）
思路：AP 桥接 LAN→WiFi 由 CPU 发送（单核 ~500–640Mbps）；尝试用 Airoha PPE 的 L2 bridge FOE（`PPE_PKT_TYPE_BRIDGE`）经 tc flower `mirred redirect` 卸载。
实现（`l2offload-daemon.sh`，已从镜像移除）：每 2s 读 `iw station dump` + `ip neigh dev br-lan`，对每个 (LAN 源 MAC, 客户端 MAC, AP 口) 下发
`tc filter add dev eth0 ingress protocol all pref N flower indev eth0 skip_sw src_mac S dst_mac D action mirred egress redirect dev phyX-ap0`，并 `tc qdisc add dev eth0 clsact`。
实测（M3d 内核+tc，wed=1，160MHz）：
- 规则可下发：`tc filter show dev eth0 ingress` → `in_hw in_hw_count 1`；驱动 `airoha_ppe_flow_offload_replace` 接受（`/sys/kernel/debug/ppe/flows` 出现 `BND L2B flow_type=1 ib2=…0261 data=007f3800 fp=3 fqos=1 nbq=1 ch=7`）；
- 但 `/sys/kernel/debug/ppe/entries` 无硬件 L2 命中条目；LAN→WiFi 实测 **393–512Mbps（有规则）vs 441–580Mbps（无规则基线）** → 无增益（甚至略低）；
- 推断：EN7523 的 L2 流需 CPU 侧 UNHIT 路径触发 subflow commit（`airoha_ppe_foe_insert_entry`），实测未形成有效硬件转发；驱动/硬件对 AP 桥接 L2 卸载的支持不完整。
处置：守护/init/配置未进 M3d 镜像；保留 tc 工具+内核模块供手工实验；源码见 `l2offload-daemon.sh`。

## 5. 路由模式对照（临时，已还原）
`lan4`=WAN 192.168.1.13、`br-lan`=192.168.2.1（NAT+DHCP），`firewall wan input ACCEPT` 临时放行；iperf3 下行 510–533 / 上行 581–590；`flow_offloading_hw=1/0` 吞吐相同；`PPE offload setup completed successfully`、`flows` 有 L4 绑定（`etype=0181 … fp=3 ch=7`），但 CPU 仍 ~90% → 路由模式/硬件 flowtable 不给 WiFi 路径加速；测试后已 `rm_off` 还原 AP 模式（`/etc/config` 备份还原 + 重启）。

## 6. 后续追因（2026-12-31 15:00–15:20）：EN7523 L2 bridge flow 绑定（仍未命中，产物已回退 M3d）

在 §4 的 L2 试验基础上继续排查，定位并修复了两个真实的驱动缺陷（补丁 `airoha_ppe-l2-bind.patch`，已回退未入正式镜像）：

1. **L2 流永不绑定**：`airoha_ppe_foe_insert_entry()` 对 EN7523（7523）在 pending L4 流未命中时直接 `goto unlock`（`if (e || !airoha_is(ppe->eth, 7552)) goto unlock;`），后面的 L2 (`l2_flows`) 绑定代码永远到不了 → 打补丁让 7523 在未有 L4 命中时走 L2 查找 + `commit_subflow_entry`。
2. **子流提交沿用硬件槽的包类型**：`airoha_ppe_foe_commit_subflow_entry()` 里 `hwe.ib1 = (hwe.ib1 & mask) | (e->data.ib1 & ~mask)`（mask=PACKET_TYPE|UDP）把硬件学习槽的 packet type 保留下来；EN7523 硬件 miss 槽 reported type=0（IPv4 5T），导致提交出的条目是 `IPv4 5T` 且 key 全 0（`orig=0.0.0.0:0->…`），永远不可能被 L2 帧命中。补丁：对 `FLOW_TYPE_L2` 直接 `hwe = e->data`（整条 prepared bridge 条目）。
- **效果（m3d3 测试内核，AP 桥接 + tc flower L2 规则，平板 5G）**：`x3l2dbg` 调试打印确认 `l2 lookup hit=1` → `subflow commit`，`/sys/kernel/debug/ppe/bind` 出现正确的 `BND L2B` 条目（`eth=02:11:…->02:aa:… etype=00c1 data=007f3800 ib2=00000261`，fp=3/nbq=1/ch=7 = WED 输出）；**但硬件仍不命中**：同一 MAC 对每次 miss 上报的 hash 槽都不同（commit 落在 0x385/0xeb9/0x1395 等多个槽），帧继续走 CPU（`hit=0` 刷屏、每次 hit 又 commit 新槽），实测 **下行 472–485Mbps（无增益，基线 500–640）**，CPU1 仍 ~85%。
- **结论**：EN7523 的 L2 bridge FOE 在硬件侧不按软件假设的 hash/槽位工作（或 L2B 条目还缺硬件要求的其它字段/VLAN 键），仅靠驱动绑定无法让硬件转发。要 900 仍需回头做 WHNAT（WED TX BM + 每站 TXWI token + mt7915 批量直发）路径（厂商 `mt_whnat.ko` 的符号/钩子：`mt_wlan_hook_register`、`ra_sw_nat_hook_tx`、`wed_token_buf_*`、`whnat_wlan_tx`），属大型移植，本轮未完成。
- **处置**：m3d2/m3d3 测试镜像（调试内核）已回退；设备重刷回 **M3d 正式镜像**（`out/`：KernelB.pad `8ed42ddb…`、RootfsB.pad `99ae87f2…`；postcheck 33/33；无 `x3l2dbg`/tc 规则残留）。

## 7. M3e 内核改动（已入 M3e 镜像，`m3e-kernel.patch`；2026-12-31 16:2x 刷入）

M3e = M3d + 下列 2 处内核改动（`patches/kernel/m3e-kernel.patch`，2 文件 29+/4−；同时含 §6 的 L2 绑定两处修复）：

1. **EN7523 RX 合并**：`drivers/net/ethernet/airoha/airoha_eth.c` `airoha_qdma_setup()`：`if (airoha_is(eth, 751627, 7528))` → `if (airoha_is(eth, 751627, 7528, 7523))`，即 7523 也置 `rx_coal_frames=16, rx_coal_ticks=4`（非共享 IRQ 路径走每 ring `REG_RX_DELAY_INT_IDX(i)`，`PINT=16/PTIME=4` → 0x1004）。实测 irq36 由 M3d 的 ~6.8–11.1k/s 降到 **2.9k/s**（2.4–3.8×）；吞吐不变（环境方差内）。
2. **L2 bridge FOE 绑定修复（§6 两处）**：`airoha_ppe_foe_insert_entry()` 让 7523 在无 pending L4 命中时走 L2 查找；`airoha_ppe_foe_commit_subflow_entry()` 对 `FLOW_TYPE_L2` 直接 `memcpy(&hwe, &e->data)`。**效果**：tc flower L2 规则下 `ppe/bind` 出现正确 `BND L2B`（`etype=00c1 data=007f3800 ib2=00000261 fp=3 nbq=1 ch=7`），但 EN7523 硬件仍不命中（同一 MAC 对 miss 报不同 hash 槽）→ **无吞吐收益**；保留仅为实验（无 tc L2 规则时不影响；仅 1 条限速 `x3l2dbg: subflow commit` 打印）。
3. **未纳入**：WHNAT 下行（`wed_enable=0` 路径）、mt7915 whnat_tx、hash 配置 A/B —— 见 `docs/reports/whnat_vendor_analysis.md`、`wed_tx_analysis.md`、`ap_cpu_profile.md`；结论：900 需复刻闭源 WiFi 驱动+whnat 引擎耦合，未完成。

## 8. 第二轮/第三轮 900 追因实验（m3f/m3g/m3h，未发布）—— `experiments/`

- `x3reg.c`/`x3reg.ko`：FE 寄存器读写模块（`insmod x3reg.ko off=<hex> [val=<hex> wr=1]`，读/写并打印 old/new；`rw.sh` 包装）。真机无 `/dev/mem`、`devmem` 时用它做寄存器 A/B。
- `fewrite.sh`：经 FE 窗口（`0xf20` 20 字 + `0xf1c=((index<<8)&0x00ffff00)|3`）写一条 L2B FOE 条目（原厂 `hw_nat.ko` 的 `setPpeEntry/sramSetOneEntry` 路径）。
- `ab.sh`/`l2b2.sh`/`l2meas.sh`：寄存器 / L2B 取值 / 吞吐-中断 测量脚本（主机侧，配合 adb iperf3）。
- `x3-offload-experiments.patch`（170 行）：m3g 树 vs 内核基线(HEAD) 的完整 diff（含 `m3e-kernel.patch` 全部 hunk + 实验改动；对 HEAD `patch -p1` 可干净应用；对已套 M3e 的树请只取实验 hunk）：① tc-flower 非 v1 分支从 `FLOW_DISSECTOR_KEY_ETH_ADDRS` 填 `data.eth`（修 EN7523 上 IPv4 规则 `-EINVAL`）；② `ppe/x3test` u32 debugfs 旋钮（bit0 L4 绑定软件哈希槽、bit1 L2）；③ 调试打印 `x3dbg: chk sw=/l2match rep= swh= use=/l4match/l2key`、`x3rx: q= hash= reason= len= macoff= d=…`。
- `x3-offload-experiments-m3h.patch`（114 行）：m3h 树 vs HEAD = M3e + `x3off` debugfs 旋钮（`insert_entry` 提交槽 = 上报槽 + offset，用于测上报槽 ±1）。
- `x3-offload-experiments-m3i.patch`：m3i 树 vs HEAD = M3e + 把 RX `skb_set_hash(jhash(FOE hash))` 改为 `skb_reset_network_header + skb_get_hash()`（流哈希，期望 RPS 分流到两核）；实测未分流、无增益（见 `docs/reports/perf_optimization_notes.md`），已回退。
- `cpumeas.sh`/`taskmeas.sh`/`smp_test.sh`/`m3i_test.sh`：两核利用率/每任务/多流/RPS 测量脚本（配套 `docs/reports/perf_optimization_notes.md`）。
- `x3poke.c`/`x3poke.ko`/`Makefile.x3poke`：物理地址字读写模块（ARM32 对 RAM ioremap 告警/失败 → 本机不可用）。
- `fefill.sh`（FE 窗口写 20 字条目+commit）、`fewtest.sh`（V 候选矩阵）、`offtest.sh`（x3off 测试）。
- 实验结论：见 `docs/reports/offload_experiments_m3f_m3g.md`（§4/§8/§9；900 未达成；根因收敛；下一步）。**这些改动不进 M3e**；内核源码树已恢复为 M3e（`git diff`==`m3e-kernel.patch`）。


## 8b. 第四轮 900 实验（m3j–m3o，2026-12-31 21:17–23:45；未命中、未发布）
- `experiments/x3-offload-experiments-m3o.patch`（266 行，= M3e + 全部实验改动）：`PPE_ENTRY_SIZE 64`、TB_CFG 不置 ENTRY_SIZE 位（→0xEF403FB4）、TB_BASE=foe_dma+0x200000、L2B=0x1B077F、L2B_ETYPE=0x3F003F1B、tc-flower IPv4 `data.eth`、`sw=hash` 索引（2MB 表）、`xe3spray`/`x3eg`（debugfs）把 IPv4 5T 条目刷满全表并克隆 stock 出口字段。
- 结论：寄存器与 stock 全同、条目字段逐字段一致、全部 32768 槽都放条目 → **仍不命中**；详见 `docs/reports/stock_foe_dump_analysis.md`、`offload_experiments_m3f_m3g.md §10`、`M3_acceptance.md §18`。
- 注意：这些实验内核上 `cat /sys/kernel/debug/ppe/bind`（32768 槽遍历 + FE 窗口读）会挂死重启；仅实验用，勿发布。


## 9. M3f 内核（900 修复，2027-01-01）—— `m3f-kernel.patch`（= M3e+M3f 全量；相对 m3e 的增量 = ethertype 走查表 + ht0 槽 + NPU 64B + FLOW_CFG）
- **`m3f-kernel.patch`**：`git diff`（相对 fork 基线）= M3e 内核改动 + M3f 增量。M3f 增量要点：
  1. `airoha_ppe_hw_init`：`L2B=0x001B077F`、`L2B_ETYPE=0x3F003F1B`、**ethertype 走查表 8 字**（`PPE_L2B_ETYPE_IDX`：0xED0=0x88A88100, 0xED4=0x08000000, 0xED8=0x000086DD, 0xEDC=0, 0xEE0=0x8863C021, 0xEE4=0xC2238021, 0xEE8=0xC023C057, 0xEEC=0）；`TB_CFG=0xEF403FB4`（ENTRY_SIZE 位清，64B）；`TB_BASE = foe + 0x4000*64`；7523 不清 `FLOW_CFG` 的 `IP6_6RD`；
  2. `PPE_ENTRY_SIZE=64`；7523 的 `hw_to_sw/sw_to_hw` = 恒等（0..0x7FFF 2MB shadow，sw=hash）；`get_total_num_entries`=0x8000；
  3. `foe_insert_entry`：**7523 待绑定的 IPv4 5T 流按原厂 ht0 槽提交**：`V=4*fold7(0x34567812 ^ ports ^ dip ^ sip)`（ports=(sport<<16)|dport），在 V..V+3 找空槽，`sw_idx=pick`，TTL=0；`commit_entry` → shadow + `commit_sram_entry`（FE 窗口 index=V）；
  4. `foe_commit_entry`：`npu_foe_commit` 仅当 `PPE_ENTRY_SIZE==80`（否则 `-EOPNOTSUPP` → FE 窗口）——修 NPU 在线时 64B 条目 SRAM 提交被 `-EINVAL` 吞掉的 bug；
  5. tc IPv4 `data.eth` 修复（m3j 起保留）。
- 实验补丁：`experiments/x3-offload-experiments-m3t.patch`（m3p–m3t：x3sram/x3few）、`…-m3y.patch`（m3u–m3y：x3ht0/ht0 槽/NPU 修复/调试打印）、`…-m3z.patch`（+ethertype 表/FLOW_CFG；首个命中版）。
- 验证：`out/`=M3f（KernelB f19a0d13…；five 0x453ab0,0x6d5c,0x44c9de,0xcc,0x5ca3ba）；postcheck 41/41；iperf3 -R 稳态 940–942（3 轮）。


## 10. M3i 内核（第一轮审核修复，2027-01-01 05:0x）—— `m3i-kernel.patch`（= M3e+M3f+M3i 全量，647 行）
`m3f-kernel.patch` 保留为 M3f 里程碑（900 首版）；**本节（M3i 时期）交付 = `m3i-kernel.patch`**（**当前全量补丁见 §16 `m6-kernel.patch`**）（含 M3f 全部 + 以下修复；M3i 时期相对更早基线的增量见历史 `m3i-kernel.patch`；**当前全量补丁 `m6-kernel.patch` = `git -C m3-work/src/kernel-git diff HEAD`（HEAD=90c10c1bc 未打 X3 补丁的 fork 基线；M5 基线=`HEAD+m5-kernel.patch`）**）：
1. **P0 debugfs 越界**：`airoha_ppe_foe_read_entry_locked` 改 `memset(entry,0,sizeof(*entry)); memcpy(entry, hwe, PPE_ENTRY_SIZE_SOC(eth))`（7523=64；原 `memcpy(sizeof(*entry))=80` 在末槽 0x7fff 越界读入 nomap `npu-binary@84000000` → panic/重启）；`aire_ppe_debugfs_foe_show`/`foe_raw_show` 跳过 `0x7fff` 与 `0x200..0x3fff`；`raw` 按 `entry_size/4` 打印。**M3f/M3h 上 `cat ppe/{bind,entries,raw}` 必重启；M3i 起安全**。
2. **P1-1 IPv6/3T/DSLITE 护栏**：7523 `insert_entry` 只对 `IPv4_HNAPT` 提交；其余流（IPv6 5T/3T、DSLITE）`-EOPNOTSUPP` → 留 CPU（不再把 76B IPv6 条目截断进 64B 槽）；L2B 子流路径不变（未命中）。
3. **P1-2 老化重绑**：`airoha_ppe_7523_find_bound_flow()`（pending 未命中时按 5 元组在 `foe_flow[0..0x1ff]` 找已绑定流）+ `airoha_ppe_7523_foe_bind()`（恢复 `BIND` 状态 → ht0 槽重提交 → hlist hash 更新）；`find_bound_flow` 不跳过 `hash==0xffff` 的已释放流。
4. **P2-1 ht0 槽探测**：同流复用（槽 `words[1..3]` = 流 5 元组）→ 空闲槽 → UNBIND 槽 → 满桶 `-ENOSPC`（不覆盖 BIND；原厂满桶不添加）；TTL 用 `AIROHA_FOE_IB1_BIND_TTL`。
5. **P1-4 per-SoC 条目尺寸**：`PPE_ENTRY_SIZE=80`（默认/最大）+ `PPE_ENTRY_SIZE_EN7523=64` + `PPE_ENTRY_SIZE_SOC(_eth)` 运行时（`airoha_is(eth,7523)`）；`AIROHA_FOE_ENTRY_WORDS=20`（80B 视图）；stride/TB_BASE/FE 字数/foe_size/npu 条件全部运行时（v1/7552/7581 恢复 80B 语义；X3=64）。
6. **P2-4 `regs` 回读**：新增 `L2B`、`L2B_ETYPE`、`ETBL0..7`（0xED0..0xEEC）；设备实测 = stock 值（`L2B=001b077f L2B_ETYPE=3f003f1b ETBL=88a88100 08000000 000086dd 00000000 8863c021 c2238021 c023c057 00000000`）。
7. **P2-6/P2-9/P3-1/P3-2**：TB_BASE 注释修正；删 `x3l2dbg` 打印；`GLO_CFG` EN 位最后置（0x38742 → 0x38743）；7523 跳过 80B TB_CFG rmw（消除 `SRAM size mismatch` dev_err 噪声）。
- 产物：Image `ad0e5264…`（14,778,880B）；`out/`=M3i（KernelB `f97b31e9…`、RootfsB `2e763327…`、five `0x454560,0x6d5c,0x44d48f,0xcc,0x5c6a3a`）；postcheck 41/41；实测：debugfs 安全 ✓、ht0 绑定 `hash=0018 BND` ✓、30s 900 均值 802（末 3 窗 930/944/941）、老化后重绑 24s 均值 933（稳态 941×3）✓。
- 详见 `docs/reports/M3_acceptance.md §21`、`docs/reports/audit_m3h_{code,image,docs,runtime,gaps}.md`、`docs/reports/audit_m3h_round1_summary.md`。

## 11. M3j（互联网自动 offload，2027-01-01）—— 无内核改动；`x3-offloadd`（ucode 守护）+ 门控

- **内核**：M3j 内核 = M3i（`m3i-kernel.patch` 647 行，Image `ad0e5264…` 不变；`KernelB.bin` 仅内嵌 rootfs 长度字节不同 → `5875ea72…`）。
- **新增**（rootfs，`out/build/`）：`x3-offloadd.uc`（16,124B，sha `20e69464…`；AF_PACKET 嗅探 eth0（8MB 捕获缓冲）、IPv4 TCP 5 元组、STA→AP 映射（hex key）、门控 ≥2 bulk 流、tc-flower pref 200–247、TTL 60s、STA 离线/退出清理、`ACTIVE_WINDOW=20` 活跃判定、hex 流 key、tick 1s 节流）、`x3-offloadd.init`（procd S96：insmod act_mirred/cls_flower/sch_ingress + clsact；stop 先 SIGTERM 守护再 sweep pref 200–247 + del clsact）。
- **关键经验/坑**：① ucode AF_PACKET `bind` 必须 `{family:17, interface:'eth0', protocol:3, address:'00:00:00:00:00:00'}`（缺 family/address → 静默失败收不到帧）；② `hexdec()` 返回字节串（`hexdec('02:aa:…', ':')` 得 6B）；③ 单流互联网流被硬件接管会坍缩 → 门控（同 STA ≥2 bulk 流）规避；④ 原厂互联网 FOE 条目=双向+`data=0x0F3F3800 ib2=0x000B2261 etype=0x0041`（下行）/`0x193F2000/0x00FFE224/0x8410`（上行）。
- **验收**：见 `docs/reports/M3_acceptance.md §22`、`docs/reports/flash_exec_log.md §15`。


> v6（2027-01-01 13:5x，**M3j 时期运行版本，历史**）：v5 + 第二轮审核修复——`sta_raw` 改用 hex key（防 0x00 截断）、`tick` 1s 节流 + `recv(2048)`、STA 离线 `tc del` 失败重试、`evict_one` 失败上报、`now()` 兜底单调、`out/pack.log` 补 M3j。daemon 16,124B sha `20e69464…`。

## 12. M3k（C 版守护 + UDP offload + 自愈，2027-01-01）—— `x3-offloadd.c`

- `x3-offloadd.c`（24,018B，sha `ad917a58…`；模块 `patches/rootfs/x3-offloadd.c`）→ 交叉编译：`arm-openwrt-linux-muslgnueabi-gcc -Os -static -o x3-offloadd x3-offloadd.c` + strip → `/usr/sbin/x3-offloadd`（78,632B，`5945c881…`）。`x3-offloadd.uc`（v6 ucode 版）保留为参考实现。
- 要点：AF_PACKET(SO_RCVBUFFORCE 8MB)+MSG_DONTWAIT drain；tick 200ms；IPv4 TCP/UDP（UDP `MIN_UDP=1`；TCP 门控 `min_tcp=2` 且只认 20s 内 CPU 帧）；pref 200–247；TTL 60s；失败重试/evict/2048 流/短流 60s GC；`reconcile` 60s 对账自愈（stray→删、丢失→释放重装）；`tc` 直接 execv（无 shell）；`CLOCK_MONOTONIC`；STA 表 10s 刷新（`iw dev` + `iw dev <ap> station dump`）。
- 参数：`/usr/sbin/x3-offloadd [min_tcp]`（可选，仅测试用；非数字忽略）；常量：THRESHOLD 262144、RULE_TTL 60、ACTIVE_WINDOW 20、FLOW_GC 300、SHORT_GC 60、MIN_TCP 2、MIN_UDP 1、MAX_FLOWS 2048、TICK_MS 200、STA_INTERVAL 10、LOG_INTERVAL 120、MAX_TRIES 3、RETRY_AFTER 20、pref 200–247。
- init（**历史 M3k 版本** 1,793B `8b118f9f…`；当前 rootfs 的 `x3-offloadd.init` 为 683B `a55ef025…`，见 `patches/rootfs/README.md`）：`START=96`、`STOP=10`、`USE_PROCD=1`、`command /usr/sbin/x3-offloadd`、`respawn 3600 5 5`；stop：SIGTERM → 等退出 ≤6s → sweep pref 200–247 → `tc qdisc del clsact`。
- 实测/限制见 `docs/reports/M3_acceptance.md §23`（bench/soak 测于首版 `5ce45a74…`；审核修复后终版 `5945c881…` 见 §23.5 与 `audit_m3k_round1.md`）。

## 13. M3l（2027-01-01）：守护 v3 + IPv4 优先开关 + 2.4G 延迟启动

- `x3-offloadd.c` → v3（源 `c67aca47…` 29,594B / 二进制 `9583cd7a…` 78,632B）：`/etc/x3-offloadd.conf`（`min_tcp`/`single`/`diag`）；`--single`/`--diag`；**坍缩守卫**（`rate_check`：`iw dev <ap> station dump` 的 `tx bytes` → STA 速率；单条 installed TCP 流峰值 ≥280 → <120 则 `delete_rule("collapse fallback")` + `no_offload_until = t+300`）；`tx bytes` 解析（原 `rx bytes` 是上行，已改）。阈值/冷却：`GUARD_MIN_MBPS 120` / `GUARD_PEAK_MBPS 280` / `GUARD_COOLDOWN 300`。
- `x3-ipv6`（`out/build/x3-ipv6`，2,189B `1b9bf58a…`）+ `/etc/init.d/x3-ipv6`（S95，`61a43599…`）+ `/etc/x3-ipv6.mode`：nft `bridge` forward priority -150 丢 `icmpv6 type nd-router-advert/nd-router-solicit` 与 `udp dport/sport 547`；`prefer4` 写入 mode 并应用；`on` 删表。注意 nft 链名用 `forward`（`fwd` 会被 nft 解析成关键字报错）。
- `x3-wifi24`（`out/build/x3-wifi24.init`，1,145B `a9ff9c0e…`）+ `/etc/x3-wifi24.delay`（默认 90）：S10 先 `wireless.radio0.disabled=1`+commit（netifd S20 不会起 2.4G），后台 `sleep N; disabled=0; wifi up radio0`。
- 文档：`CHANGELOG.md`/`TESTING.md`/`BACKUP.md`/`UPGRADE.md`；脚本：`tools/x3_regression.sh`、`tools/x3_verify_release.py`、`scripts/build-image.sh`；`release/M3l/`。

## 14. M4（2027-01-01）：IPv6 硬件 offload（内核）+ 守护 v5 + RA 竞争修复

- **内核 `m4-kernel.patch`**（`out/build/m4-kernel.patch`，45,826B；4 文件 591+/149-；`Image 310b71b7…` 14,778,880B；`KernelB.bin 4,550,660 b6340fb2…`）：
  - `airoha_eth.h`：删除错误的 `.en7523` IPv6 union 成员与宏分支（data@0x34/ib2@0x38/full-MAC 超 64B）；7523 IPv6 统一用默认紧凑 `ipv6` 成员（key 36B@0x04、ports@0x24、data@0x28、ib2@0x2c、l2@0x30、src_mac_hi@0x3c=SMAC_ID|PPPOE_ID）；`static_assert` 钉 `data@0x28 ib2@0x2c l2@0x30 src_ip@0x04 dest_ip@0x14 ports@0x24 src_mac_hi@0x3c` 及 sizeof。
  - `airoha_ppe.c`：`prepare`/`commit_subflow_entry` 对 7523 IPv6 用 SMAC_ID=`x3_ipv6_smac_id`（默认 0x10；非 7523 仍 0xf）；`airoha_ppe_7523_foe_bind` 泛化：IPv4 HNAPT 3 字 / IPv6_ROUTE_5T 9 字，`r8=0x34567812^XOR(kw)`、`V=4*fold7(r8)`，桶 `[V,V+3]` 选同键>INVALID(st0)>UNBIND(st1)，满桶不覆盖 BIND，清 TTL 位+置 BIND，commit 后入 `foe_flow[pick]`；`find_bound_flow`/`insert_entry` 放行 IPv6_ROUTE_5T（`x3_ipv6_offload` 默认 1 门控）。原厂 `stock_foe_entries.csv` IPv6_5T 109/109 单播 + 18/18 组播命中；实测流槽 0x1a4=计算 V。
  - `airoha_eth.c`：EN7523 现代 RX 路径对 keepalive 副本 reason 0x13/0x14/0x15 直接 `dev_kfree_skb`（对齐原厂 `PpeRxHandler` 返回 1；V1 路径原只丢 0x15）；`x3_drop_ka` 默认 1，`dev_dbg` 不刷屏。
  - `airoha_ppe_debugfs.c`：IPv6 entries/raw 显示适配。
  - 模块参数：`x3_ipv6_offload`（默认 1）、`x3_ipv6_smac_id`（默认 0x10）、`x3_drop_ka`（默认 1）；`/sys/module/airoha_eth/parameters/`。
- **守护 v5**（`out/build/x3-offloadd` 82,732B `e823b767…` / `x3-offloadd.c` 37,066B `6fff6042…`）：`struct flow` 增 `af`+`s6/d6[16]`；`handle_frame` 支持 IPv6（0x86DD；`ipv6_l4_offset` 跳过 hop-by-hop/routing/dest-opt/fragment/ICMPv6；ports、`iplen=plen+40`）；`install_rule` 用 `protocol ipv6`+`inet_ntop`；门控/守卫/TTL/对账共用（TCP `min_tcp=2`；UDP `MIN_UDP=1`；`single=1` 守卫对 v4/v6 同用）。
- **`x3-ipv6`**（`b3cf8bed…` 4,538B）+ `/etc/init.d/x3-ipv6`（`e48212fa…`）：新增 `ensure_bridge_ra()` 与 `bridge-ra` 子命令；AP 模式（无 `network.wan`）下置 `dhcp.lan.ra/dhcpv6=disabled` 并重启 odhcpd；S95 开机与 `on|prefer4` 均调用；rootfs `/etc/config/dhcp` 默认 `disabled`。
- **实测**：本地 IPv6 单流 CPU 407 → HW 913–919；公网 IPv6（USTC）8 流 CPU 逐秒均 725 → HW 逐秒均 936（HW 稳态 ~1006），4 流 728→892（HW 稳态 ~959）；IPv4 8 流均 888（稳态 ~1005–1025）、4 流 748；本地 -P1 380 / -P4 894；重启×2、kill -9、stray reconcile、wifi reload；详见 `docs/reports/M3_acceptance.md §25`、`docs/reports/raw/m4_breakthrough.txt`。
- **限制**：单流 IPv4 高 BDP 公网坍缩仍在（门控/守卫兜底）；UDP/路由/2.4G 同前。

## 15. M5（2027-01-02 03:4x）：单流 TCP 默认 offload + 抗抖动守卫（仅守护/配置；内核同 M4）

- **内核**：**零新改动**；`m5-kernel.patch` 与 `m4-kernel.patch` 逐字节相同（45,826B，4 文件 591+/149-，sha256 `dcec428b…`）。M5 Image `9a11bb64…` 仅构建时间戳不同。
- **`x3-offloadd` v6.3**（`patches/rootfs/x3-offloadd.c` 39,051B sha `a6b4c89d…`；静态 strip 82,748B `70c73e95…`；M4 #4 基线 v6.2 = `x3-offloadd.c.m4fix` / 二进制 `e823b767…`；M5 中间版 v6.2 `42f33889…` 已被审核淘汰）：
  - `MIN_TCP_DEFAULT` 2→1（默认单流也卸载）；`single_guard` 默认 true；新增 `min_udp` 变量（默认 1，1..64）与 `collapse_mbps`（默认 120，10..279）、`collapse_secs`（默认 3，1..30）。
  - 守卫：`struct flow` 增 `low_since/low_prev`；`rate_check` 中当 `mbps < guard_mbps` 连续且相邻样本 `t-low_prev<=2` 秒累计达到 `guard_secs` 且 `rate_peak>=280` → 删规则+`no_offload_until=t+300`+重置；`mbps<0`（采样失败/计数器回退）清零窗口；`install_rule` 成功重置 `rate_peak/low_since/low_prev`。
  - 已安装规则：删除 `nt < min_tcp` 的 20s 拆装分支，仅按 `t >= exp`（TTL 60s）删除→CPU 帧重现后下一 tick 重装。
  - pref 200–247 满：删除按 CPU `last` 淘汰已安装流逻辑，改 `next_try=t+5; n_full++` 退避；`n_evict` 只计 `flow_evict_one()`（流表 2048 满的微流淘汰）。
  - 配置解析：`strtol` 严格校验（非数字/空/溢出忽略）；`single`/`diag` 接受 0/1；`min_udp`、`collapse_mbps`、`collapse_secs` 范围校验；`min_tcp` 与 `single` 解耦（删除 `if (single_guard && min_tcp > 1) min_tcp=1;`；`--single` CLI 仍显式置 `min_tcp=1`）。
  - 启动日志增加 `guard_min=%d guard_secs=%d`；日志措辞 `rate-low: … -> del rule / fallback to CPU`、`del pref=… (rate-low guard)`。
- **rootfs 配置**：`etc/x3-offloadd.conf`（812B `262eb4ed…`）：`min_tcp=1 min_udp=1 single=1 collapse_mbps=120 collapse_secs=3 diag=0`；`etc/init.d/x3-offloadd`（1,663B `864ef791…`）头注释同步（`command` 行不变，无参数，不覆盖 conf）。
- **路由模式（NAT）硬件 offload（M5 追加实测）**：`x3-mode router` 下 fw4 默认 `flow_offloading=1`+`flow_offloading_hw=1`+`flowtable ft{flags offload}` 自动经 `airoha_ppe_flow_offload_replace`（HNAPT NAT 改写）→ 7523 FoE；iperf3 -R 12s：HW `-P1` 930–931（0 重传）/`-P4` 940 vs 软件 flowtable 358/367 vs 纯 CPU 路由 339；conntrack `[HW_OFFLOAD]` + `ppe/entries` `BND IPv4 5T orig=192.168.1.15:5201->192.168.1.13:44830 new=…->192.168.2.199:44830`。路由模式**不需要** `x3-offloadd`（其 `tc filter` 为 0 条，桥接 `mirror redirect` 规则只适用 AP 模式）；证据 `docs/reports/raw/m5_route_mode_evidence.txt`、`M3_acceptance §27`。
- **审核**：`docs/reports/m5_audit_code_round1.md`（GO-with-fixes：P2×2 + P3×2 + P4）→ 修复 → `docs/reports/m5_audit_code_round1_recheck.md` **GO**（P0–P3 无；harness 复现原 evict 风暴 96 tc/2s → 修复 0 淘汰；守卫间隙/非法配置测试通过）；`docs/reports/m5_audit_docs_round1.md` 文档/归档/仓库复核。辅证：`docs/reports/m5_aux/`（`m4_to_m5.diff`、源码、M5 补丁）。
- **实测**：见 `docs/reports/raw/m5_single_udp_evidence.txt` 与 `M3_acceptance.md §26`：本地单流 HW 802 vs CPU 461（+74%）；公网单流 USTC 663/464、511/335，SJTU 393/322；UDP v4 950M HW 940/1% vs CPU 840/11%，IPv6 900M 893/0.7% vs 692/23%；8 流 IPv4 ~990/IPv6 ~1010；重启×2、STA churn、`postcheck 41/41`。

## 16. M6 #1–#3（2027-01-02；Round-1 阶段内核与守护交付——历史，M6 #4 见 §17）

- **本阶段（M6 #1–#3 终版 #3）当时全量内核补丁（历史）= 当时的 `m6-kernel.patch`**（66,894B，4 文件 891+/182-，sha `0aad7803…`；**当前全量见 §18**；`m5-kernel.patch` == `m4-kernel.patch` 历史 45,826B 等见前节）。
  - M6 内核修复（5 路独立审核）：`flow_offload_stats` 未绑定/冷流 32 位下溢（导致路由模式 nft flowtable 误过期）与 UNBIND 8-bit 回卷；keepalive 刷新限频（全局 ≤20/s、每流 ≤1/20s）+ 槽属主/状态校验（原每副本扫 512 桶+MMIO 写 ~11.5k/s，反汇编原厂证实不需要）；`flow_entry_update`/`remove_flow`/`foe_bind` 槽归属一致性；去非 5T RX hash 的 `foe_check_time` 节流改每流 rebind 节流；禁用 7523 LRO 槽写入并移除 `NETIF_F_GRO_HW`；IPv6 端口 mangle 回填；拒绝 7523 VLAN-tagged/部分掩码/无 redirect 规则；`FLOW_BLOCK_UNBIND` 清属主流；`x3_ipv6_smac_id` 钳位修正；注释修正。
- **当时守护（M6 #1–#3 终版 #3）= `x3-offloadd` v6.4**（99,312B sha `15df2f81…`；源 56,903B sha `d965bbe4…`；conf 1,160B sha `2bd1ac2c…`；init sha 见 `out/build/SHA256SUMS.txt`）：
  - `POLLERR/HUP/NVAL` 处理与 ifindex 变化重建 socket（修 `eth0` down 99.8% 单核 livelock）；AP 快照缺失 3×10s 宽限+无 AP 保留旧表+同 MAC 最强信号去重；`run_capture` 直接 execv+3s 超时 kill+显式截断标志+排空（替代 `popen`+`sh -c`）；`clsact` 自愈与 `delete_rule` 容忍 EINVAL；pref 删除带 `protocol`、owner 存 flow 索引；单实例 `flock`；`min_tcp/min_udp=0` 禁用对应协议（0..48）与 `strtol` ERANGE 检查；`rate_check` 只查所需 AP；TTL 抖动；过滤 `PACKET_OUTGOING`+`PACKET_STATISTICS`；syslog `LOG_INFO`；aps 变化日志；**守卫冷却 `cooldown_secs`（默认 60s）+ CPU ≥180Mbps 2s 自动解锁重装**（修 300s 硬编码锁死 P2）。
- **M5 基线辅助文件** `docs/reports/m5_aux/`（diff/基线源码）仅随私有归档提供，公开仓不含。

## 17. M6 #4（2027-01-02；Round-2 五路独立复审全量整改——历史，已被 M6 #5 取代，现行见 §18）

- **当时（M6 #4）全量内核补丁（历史）= 当时的 `m6-kernel.patch`**（80,455B；4 文件 1069+/252-；sha `7fb70d50…`；`Image` 14,778,880B `9f4194fe…`，0 warning）。相对 M6 #3 的增量（Round-2 审核发现）：
  - **flowtable 超时（P1）**：`airoha_ppe_flow_offload_stats()` 对未绑定方向（`hash==0xffff`）**不再**返回 `lastused=jiffies`（原逻辑让 nft `flow->timeout=max(timeout,lastused+30s)` 永不回收；现已改为仅 BIND/FIN 且有效哈希时更新 lastused，并钳位 32 位下溢/UNBIND 8-bit 回卷）。实测单向 UDP 停流后 conntrack timeout 148→0 约 184s 自动回收。
  - **flow block owner 私有化（P1）**：`e->owner` 从 netdev 指针改为 **per-block**：Path A 每 block `cb_priv`（`flow_block_cb_alloc(cb, f->block, priv, release)`、`flow_block_cb_priv`），Path B 每 block `priv`；`FLOW_BLOCK_UNBIND` 只 flush 本 block 的流。实测：AP 模式 `fw4 reload` 后 daemon tc `handle 0x100` 规则仍在；`tc qdisc del dev eth0 clsact` 后 nft `[HW_OFFLOAD]` 流仍在（5s 后 `5201_hw=1`）。
  - **VLAN / IPv6 mangle（P2）**：7523 非 xPON 非 bridge 规则的 VLAN-tagged 判定改为直接检查 `flow_rule_match_key(VLAN/CVLAN)` 与 `VLAN_POP/PUSH` 动作（旧校验依赖非 xPON 下早退全零的 `vlan_path` 是死代码）；`tc ... protocol 802.1Q vlan_id 100` 实测 `-EOPNOTSUPP`。IPv6_5T 64B 无 `new_tuple` 改写区，TCP/UDP 端口 mangle 一律拒绝（删除错误回填）。
  - 其它：`flush_owner` 单遍收集 O(n)；非 7523/7552 SoC 恢复 M5 行为（`flow_entry_update` 第二分支仅在 7523/7552 摘链回 pending）；stats 在 `ppe_lock` 内快照 `hash/ib1`；`keepalive_refresh` 接收 `ingress_gem` + 负匹配限频 50ms + IPv4 4-bucket 查询 + HNAPT 仅 orig_tuple；7523 `foe_flow` 分配 512 桶（2KiB 替代 128KiB）；`compare_entry` 纳入 PPPoE/VPM/VLAN_LAYER；`check_lro` 清理 7523 死分支与调用点短路；`TTL=0` like stock 文档化。
  - **基线澄清**：`git HEAD`（90c10c1bc）为未打 X3 补丁的 fork 基线（非 M5）；M5 = `HEAD+m5-kernel.patch`（与 `.before_m6` 备份逐字节一致）；`m6-kernel.patch` 为 HEAD→M6 #4 全量。
- **当时（M6 #4）守护 = `x3-offloadd` v6.5**（103,560B `b935efef…`；源 63,316B `0cf62701…`；conf `c8f14160…`，7 项值不变、`collapse_mbps` 允许 10..179）：专属 `handle 0x100+(pref-200)` 精确规则操作（安装/删除/`reconcile`/`sweep`，不碰同 pref 外部规则）；grace 旧 AP 不覆盖 fresh STA；roam del 失败帧路径节流；`clsact` 三态（`qdisc show` 失败不清状态、`File exists` 成功）；守卫重武装（12s 最小驻留、恢复时 `rate_peak` 预置 280 且重置 STA 采样基线）；`--version` 在 flock 前；`run_capture` `F_DUPFD>=10` 安全 fd 重定向 + `POLLNVAL` + 超时返回 -1 + cleanup 3s 总预算/800ms 单命令；仅 `clsact_owned` 时删 clsact；空位置参数/未知选项告警；`MAX_APS=16`；重装用当前 `sta_ap`。
- **M6 #4 产物**：`root.squashfs` 6,112,946B `4fccb879…`（946 文件）；`KernelB.bin` 4,544,896 `edf472c3…`/pad `d9b52573…`；`RootfsB.bin` 6,113,830 `02936916…`/pad `a0c22916…`；five `0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2`；`postcheck 41/41`；实测证据 `docs/reports/raw/m6_4_verify.txt`；审核 `docs/reports/m6_audit_round2_*.md` → Round-3 各 `m6_audit_round3_*.md`（最终复验结论见同前缀 `*_recheck.md`/`*_final_recheck.md` 补充文件与 `M3_acceptance` §28.7）。

## 18. M6 #5（2027-01-02；Round-3 复验剩余项整改）

- **当前全量内核补丁 = `m6-kernel.patch`**（81,656B；4 文件 1084+/254-；sha `b5c323dace594b0841dfaf3d63cdb2bbbd14fdda0f759e676ec80f6dd49e2f07`；`Image` 14,778,880B `9f9e6e6622181d6750415fe7704f3082fb5c9f5a9758e9419accc330539c5c44`，6.18.64 `#50`，0 warning）。相对 M6 #4 的增量（Round-3 复验 R3-1/2/3）：
  - **R3-1**：`airoha_ppe_flow_offload_stats()` 计数条件恢复 `hash != 0xffff`（非 7523 SoC `sw_idx>=0x200` 恢复计数；`airoha_ppe_foe_entry_get_stats()` 自带 `get_flow_stats_index`+`index>=num_stats_entries` 边界）；`idle`/`hash`/`state` 在同一 `ppe_lock` 快照内由同一 `ib1` 计算（`airoha_ppe_get_entry_idle_time(ppe, ib1)`）；`hash==0xffff` 早退不写 lastused。
  - **R3-2**：7523 `insert_entry` 单次解析 tuple + 前置 candidate 过滤（非 5T/非候选包不再进入 pending 线性扫描或桶扫描）；`hlist_empty(&ppe->pending_flows)` 短路；bound 重学复用同一 tuple（`airoha_ppe_7523_find_bound_flow(..., &tuple, ...)`）；`neg_scan_ts` 注释改准 50/s（`HZ/50`=20ms）；删除无引用的 `airoha_ppe_7523_find_bound_flow_skb`。
  - **R3-3**：`airoha_ppe_flush_owner()` 在 `kvmalloc_array` 分配失败（OOM）时不提前解锁返回，而是与“溢出”共用同一非分配循环逐个查找删除，末尾统一解锁（owner 释放后不留悬空 `e->owner`）。
  - **TTL 文档化**：`TTL=0 like stock` 已知影响：硬件卸载路由流不递减 TTL → `traceroute` 少一跳、`TTL=1` 防环不覆盖 HW 流（CPU 路径正常）。
- **当前守护 = `x3-offloadd` v6.6**（103,560B `1898d5b1376f6def37c54e42e99223d2fe0b53ce60655e1fde4633786f63fe74`；源 66,401B `621b4030179b83b7bbc90fc4943c1c8d6c0eacf1f2fa889c3520545310473b1c`；conf 2,240B `748f17febe4e5274d742fe4900adab1b63e7718f564a11f1cfea0e736b9b478d`，7 项值不变、注释补 handle/旧版无 handle 规则策略（升级先正常 stop 或重启）与 clsact 所有权）：`ap_miss/merged_miss[MAX_APS]`；grace/dump-fail 两遍合并（fresh 优先、与 `iw dev` 顺序无关）；pref 冲突识别含目标 tc 的 `Invalid argument`/`does not match`（无 qdisc 由 `qdisc_missing` 排除）及 `File exists`/`mismatch`，冲突跳过 20s、1s 换 pref、全占 streak≥48 退避 10s；`--help` 移锁前（持锁也可输出）；`prefs[16]`；`clsact_owned` cleanup 先一次 `qdisc del`；`sig_count` volatile；`log_aps` 512 缓冲。
- **M6 #5 产物**：`root.squashfs` 6,117,186B `f9b6b5f7d1eef39e12acf123326edeee3fb89c14bdb46f80f053194f5e7b43e1`（946 文件）；`KernelB.bin` 4,541,008 `f7f4a29fd14727693d906acc7dcd3dfe5c9e455db24837c79b4069fe59e93746`/pad `0db99339703f70a2bc39d2330e57dc8786631c3c0d4ae751852868298c7a5e51`；`RootfsB.bin` 6,118,070 `07f35d730fe0e8db87d02cf008dd322522fcec1b001e140a9705445e836b9f4f`/pad `b8449de3fc65170e142fff9f941768730d1034bc0e5aa133c78981eaced9d234`；five `0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742`；`postcheck 41/41`；实测证据 `docs/reports/raw/m6_5_verify.txt`；Round-3 复验报告 `docs/reports/m6_audit_round3_*.md`（kernel/daemon/scripts GO；repo/archive 最终复验报告）。
