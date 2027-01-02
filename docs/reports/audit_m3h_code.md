# M3f/M3h 代码变更独立审核（kernel patch + rootfs + 主题/工具接线）

- 审核人：audit-m3h-code（独立；只读设备，不参与实现）
- 时间：2027-01-01 03:54–04:3x（Asia/Shanghai）；设备快照：M3h（`root=/dev/mtdblock9 bootflag=1`，6.18.64 #26，tclinux B `0x453ab0,0x6d5c,0x44c9de,0xcc,0x5cf64a`）
- 对象：`patches-m3d/m3f-kernel.patch`（= 基线→M3e+M3f 全量；**04:10 前** `m3-work/src/kernel-git` 与 build_dir 源均等于该补丁 `9bebf783…`，`git diff` 309 行逐字节一致；**04:19 起 kernel-git 被改为未构建的 WIP `e9531f87…`（4 文件 291+/67−，见 §9）**，build_dir 与运行 Image `b8786a1b` 仍是 M3f）、`m3-work/m3h-rootfs`（vs `m3e-rootfs`）、`/usr/libexec/maofan-stun` + `stun.uc`、`/etc/sysctl.d/80-x3-ipv6.conf` + `/etc/init.d/sysctl` + `/etc/hotplug.d/net/00-sysctl`、`out/` 与 `tools/{x3_image_pack,x3_verify_out,x3_flash}.py`
- 方法：读实际代码/补丁/rootfs 文件 + 设备只读 SSH（`dmesg`/`/sys/kernel/debug/ppe/{flows,regs}`/`/proc/sys`/`logread`/`sha256sum`/`ip`/`tc`/`nft`）+ 本机编译验证结构体尺寸 + 独立重打包/重算 hash/独立复算原厂 FOE 槽公式 + 重跑 `x3_verify_out.py`。**未写设备、未重启、未跑 tc/iperf、未读 `ppe/bind|entries|raw`**（见 §2 的 P0 说明）。
- 约束说明：设备在 19:56:26 与 19:58:40（UTC）各重启一次（本审核开始时 SSH 曾超时/无路由）；本审核的批量读里**曾包含** `cat ppe/bind`，但该批在之前的 `sha256sum /dev/mtd10ro`（28 MB flash）处被 30 s 超时截断、未执行到 bind；之后未再触碰 bind/entries/raw。两次重启的代码级根因见 §2（P0-1），与 lead/runtime 的观察一致。

---

## 0. 结论摘要

| 级别 | 数量 | 条目 |
|---|---|---|
| **P0** | 1 | `sizeof(struct airoha_foe_entry)=80` vs `PPE_ENTRY_SIZE=64` → `ppe/{bind,entries,raw}` 全表遍历在 slot 0x7fff 越界读 `nomap` 的 NPU 保留区 → data abort（`panic_on_oops=1`）→ 重启 |
| **P1** | 4 | IPv6/3T/L2 流在 64B 表下不可用且**未在文档声明**（76B IPv6 条目被截断 + 无 ht0 槽重算 + 0x200..0x3fff 无效槽被当有效）；7523 已绑定流 UNBIND 后**不会重绑**；AP 桥接的 900 只能靠手工"含 MAC 匹配的逐连接 tc flower 规则"（桥接帧不进 inet forward、CONFIG_NF_CONNTRACK_BRIDGE 未设 → nft flowtable 自动卸载对 AP 桥接不可能）；**路由模式 IPv4 NAT 可能在 M3f 后自动 offload（DSA→eth0 路径存在、nft 带 ETH mangle；未验证）**；`PPE_ENTRY_SIZE` 全局改 64 **破坏同树其它 SoC**（v1/7552/7581/7583） |
| **P2** | 9 | ht0 4 槽探测满桶时覆盖 V（原厂满桶=不添加；原厂 dump 实测有满 4 槽的组）；`UNBIND` 槽不复用→重复条目；sysctl 实际由 **hotplug 00-sysctl** 应用（不是 S11；文档写错）；`maofan-stun` 仍留在 rootfs（每次 NAT 探测 2 次 SIGILL + nft 加/删）；debugfs 仍不可运维（全表 0x8000 + 512 次 FE 读 + 每槽 spinlock；`regs` 未含 L2B/ETYPE/表）；NPU 仍以 80B 语义 attach；`hw_init` TB_BASE 注释公式写错；M3h 文档"仅 FIT 时间戳不同"错误；`out/verify.log`/`pack.log`/`build/SHA256SUMS.txt` 陈旧；`postcheck` 默认 tclinux 仍是 M2；`x3l2dbg` 打印未剥离 |
| **P3** | 7 | GLO_CFG 提前使能（EN 在 539 行就置位，657 行"Enable PPE"是空操作；etable 在使能位之后写）；`hw_init` SRAM 数不匹配告警噪声（先写 80B 再覆盖 64B）；`regs` 无法核 L2B；`(f<<2)&0x1ff` 冗余掩码（无害）；rootfs 2 文件 755 权限（与既有 sysctl.d 一致）；`x3-mode` 路由模式 br-lan accept_ra 的边界；旧 `m3-work/m3h/pack` 残留 |
| **干净/已核实** | — | ht0 槽公式（180/180 单播原厂条目复算通过）；`data.eth` 修复对 tc-flower 含 MAC 匹配正确、对 nft 的 MANGLE 无回归；`npu_foe_commit` 仅 80B 调用（无残留 64B 调用）；`socket.so` 无 VFP/无 sdiv/udiv、NEEDED=libgcc_s+libc、符号可解析、与 libucode 同源；rootfs 仅 +2 文件（935→937）、无杂项、squashfs 与 out 一致；packer 确定性（独立重打包 6/6 逐字节一致）；`x3_verify_out.py` 当前 out 复跑 PASS；`flows`/`regs`/`whnat` 安全；`x3_flash.py` 无功能 bug |

---

## 1. 发现表

| ID | 级别 | 位置（文件:行） | 问题 | 证据 | 建议修复/验证 |
|---|---|---|---|---|---|
| **P0-1** | **P0** | `airoha_eth.h:209,211,672-731`；`airoha_ppe.c:2492`；`airoha_ppe_debugfs.c:203,211,287,294` | `struct airoha_foe_entry` 仍为 **80 B**（union 含 76B `airoha_foe_ipv6`），而 `PPE_ENTRY_SIZE=64`；`airoha_ppe_foe_read_entry_locked()` 按 `sizeof(*entry)` 从 64B 槽读 80B；`bind/entries/raw` 遍历 0..0x7fff，最后槽读 `0x83ffffc0..0x84000010`，跨入 `npu-binary@84000000`（nomap，未映射）→ data abort（持 `spin_lock_bh`）→ `panic_on_oops=1` → `panic=3` 重启 | 本机编译（逐字段复制结构体）：ipv4=60, bridge=60, dslite=60, ipv6=76, entry=**80**, words=64, data=64；`ipv6.en7523.l2` off=60、`src_mac_lo` off=78。设备 dmesg：`FoE table at 0x83e00000, 32768 entries`（=2MB，尾 0x84000000）；`OF: reserved mem: 0x84000000..0x843fffff (4096 KiB) nomap non-reusable npu-binary@84000000`；`panic_on_oops=1`、`panic=3`；`CONFIG_ARM_LPAE` 未设（线性映射 1:1），`map_lowmem` 用 `for_each_mem_range` 跳过 `MEMBLOCK_NOMAP`。M3e 安全原因：80B 条目=80B 结构，末槽止于 0x83f4a000；m3k–m3o 实验内核（64B/0x8000）同因。见 §2 | ① `static_assert(sizeof(struct airoha_foe_entry) == PPE_ENTRY_SIZE)`，把结构体做成 64B（EN7523 IPv6 另定 64B 布局，或 IPv6 不进 64B 表）；② `read_entry_locked`：`memset(entry,0,sizeof(*entry)); memcpy(entry,hwe,PPE_ENTRY_SIZE)`；③ debugfs：不要遍历 0x8000——只 0..511（SRAM）+0x4000..0x7fff（shadow）或只遍历 `flow_table`，且跳过 0x7fff；或 7523 直接不建 `bind/entries/raw`；④ 验证：修后 `cat ppe/bind`、`entries`、`raw` 不再重启，且 `dmesg` 无 oops |
| **P1-1** | P1 | `airoha_eth.h:672-712`；`airoha_ppe.c:2124-2145,2648-2655,3529-3558`；`airoha_ppe.c:116-136` | **IPv6/3T/L2 流在 M3f 64B 表下不可 offload，且文档未声明**：EN7523 IPv6 条目 76B（`en7523.data/ib2/l2` 在 52..79）> 64B 槽，`commit_entry` 只写 `PPE_ENTRY_SIZE-4=60B`（+ib1=64B）→ DMAC/SMAC/PPPoE（64..79）全丢；且 ht0 槽 V 只对 `IPv4_HNAPT` 重算，IPv6 5T 仍按 RX 上报 hash 提交（0x200..0x3fff 是硬件无效槽、0x4000..0x7fff 是 DDR hash 空间且 ≠ 硬件 IPv6 查表槽）；`hw_to_sw_idx` 还接受 0x200..0x3fff 与 0x7fff（0x7fff 是无效哨兵）；`flows` 里 IPv6 5T `hash=ffff BND` = 仍 pending 未绑定（或绑到永不命中的槽） | 结构体尺寸（上）；代码：`en7523.l2` 写入 2141-2143、`l2` 起始 60；commit 2649-2650 只拷 60B；V 计算条件 3529-3531 仅 `IPV4_HNAPT`；`hw_to_sw_idx` 130-133 `<0x8000` 全收；`airoha_qdma_foe_entry_is_valid`（`airoha_eth.c:2324-2329`）把 0x7fff 判无效。**运行时旁证（audit-m3h-runtime，19:58:26 UTC 实采）**：fw4 nft-flowtable 触发的 16 条 `IPv6 5T` 流全部 `hash=ffff BND`（`ib1=6b000000`=排队初值 state=2，未提交），另见 1 条绑在 DDR 区 `hash=76f7`（0x76f7∈0x4000..0x7fff，属"绑到不命中槽"）；`hw_flows=false`（`/proc/net/nf_conntrack` 无 `[HW_OFFLOAD]`）；X3 在 br-lan 上由 odhcpd 发 RA（router），LAN 客户端把 X3 当 IPv6 默认路由 → IPv6 转发流量经 X3 CPU（无硬件加速）。文档：`M3_acceptance §19` 限制只写 tc/下行；`out/说明.txt` M3f 段无 IPv6/3T/L2 offload 说明；grep 全部报告无 "IPv6 offload 不可用" 声明 | 诚实声明："M3f 硬件 offload 仅 IPv4 5T（tc/nft 的 HNAPT）；IPv6 5T/3T、L2B、DSLITE、3T 走 CPU"；代码：`flow_offload_replace` 在 `PPE_ENTRY_SIZE==64 && addr_type!=IPV4` 时返回 `-EOPNOTSUPP`（或给出 64B IPv6 布局后再启用）；`hw_to_sw_idx` 拒绝 0x200..0x3fff/0x7fff；不要对未命中槽打印 `BND`（或加 `pending` 标记）；验证：IPv6 tc 规则 → `flows` 应为 pending/未绑定或明确报错，`irq36` 不降（CPU 路径） |
| **P1-2** | P1 | `airoha_ppe.c:3525-3573,3564-3568,3590-3622,3747-3759` | **7523 已绑定流老化成 UNBIND 后不会重绑**：`insert_entry` 的 7523 分支只查 `pending_flows`（`find_pending_flow_by_skb`）；绑定后 `e` 被移到 `foe_flow[sw_idx]`（3564-3568），7523 在 3584 直接 `goto unlock`，走不到 3590 的 `foe_flow[]` 重绑路径；`flow_entry_update` 仅对 **7552** 重新入 pending（3747-3758）。硬件把 BIND 条目老化成 UNBIND（BND_AGE0/1=60s，设备 `BND_AGE0=003c003c`、`BND_AGE1=0001003c`）后，帧以 HIT_UNBIND 上 CPU → 不再命中，且永不重绑 → 该流永久回落 CPU，直到 tc 规则/流被删除重建 | 代码路径如上；设备 regs：`BND_AGE0=003c003c`、`BND_AGE1=0001003c`、`UNBIND_AGE=0001001e`、`KEEPALIVE=01010001`（有流量时保持 BIND；空闲 60s → UNBIND）。M3f 900 测试是 24–30s 连续 iperf，未覆盖"空闲>60s 再续传" | 7523 的 HIT_UNBIND 分支按 skb 5 元组在 `flow_table`/`foe_flow[]` 找已绑定流并 `commit_entry` 回原槽（或重新入 pending 再按 V 绑定）；或把 7552 的 re-learn 逻辑对 7523 打开。验证：tc 规则 + iperf 5s → 停 70s → 再 iperf：`flows` 的 `hash` 仍为 V 且 `BND`、`irq36` 仍低；修复前应见 `hash=V` 但 `UNB`/irq36 升高 |
| **P1-3** | P1 | `airoha_ppe.c:3869-3875,3984-3992,4055-4066,2168-2171`；`cls_flower.c:2187`；`net/dsa/user.c:1738-1759,2619`；`nf_flow_table_offload.c:703-705,766-790,1221`；`nft_flow_offload.c:163`；`airoha_eth.h:200`；`airoha_eth.c:8520-8521` | **"900" 的适用边界（修正版，采纳 audit-m3h-gaps 的 DSA/nft 证据并已复核）**：① **AP 桥接**：fw4 的 `flow add @ft` 只在 `inet forward` 链；桥接帧不走 inet forward，且 `CONFIG_NF_CONNTRACK_BRIDGE` 未设（`kernel.config:1062`）→ conntrack 也看不到桥接流 → **nft flowtable 对 LAN→WiFi 桥接流量永远不会触发 offload**；AP 模式 900 只能靠手工 tc（`eth0` clsact），且 tc flower 规则**必须含 `src_mac`/`dst_mac`**（`cls_flower` 仅 MAC mask 非零才带 `FLOW_DISSECTOR_KEY_ETH_ADDRS`，`FL_KEY_SET_IF_MASKED` 2187；否则 `data.eth`=0 → `is_valid_ether_addr` 3984-3992 失败 → `dev_err "Invalid ether addr on flow replace"`+`-EINVAL`；`benchmark.md:112` 的缩写命令省略了 MAC，照抄会失败），并且 IPv4 强制 `PORTS`+`REDIRECT`（4055-4066、3926-3929）→ 规则钉死 5 元组+出口端口 = **逐连接**，不能覆盖一般流量。② **路由模式（x3-mode router）**：LAN 口是 DSA user，但 `dsa_user_setup_tc`（`net/dsa/user.c:2619`）对 `TC_SETUP_FT` 调 `dsa_user_setup_ft_block()`→`conduit->ndo_setup_tc(conduit, TC_SETUP_FT, type_data)`（1738-1746）；`lan1..4` 的 conduit=eth0（设备 `iflink=2`），`eth0` 在 7523 上带 `NETIF_F_HW_TC`（`AIROHA_HW_FEATURES` 含它，`airoha_eth.h:200`；非 econet 分支 `features |= AIROHA_HW_FEATURES`，`airoha_eth.c:8520-8521`）；nft flowtable 的 binder 是 `FLOW_BLOCK_BINDER_TYPE_CLSACT_INGRESS`（`nf_flow_table_offload.c:1221`）→ `airoha_dev_setup_tc_block` 接受；nft rule **不带 ETH_ADDRS**，但 `nf_flow_rule_route_common()` 给每条路由流加 ETH src/dst **MANGLE**（703-705），`flow_offload_replace` 的 action 循环（3921-3924）会把 mangle 写进 `data.eth` → MAC 校验通过；`NF_FLOW_HW_BIDIRECTIONAL` 由 nft 置位（`nft_flow_offload.c:163`）；出口 `l2->etype=BIT(dsa_port)|BIT(15)`（2168-2171）；`insert_entry` 的 pending→ht0 V 对 `IPv4_HNAPT` 与来源无关。→ **M3f 后路由模式 IPv4 NAT 有希望自动 offload**（M3c 路由对照已见 `flows` 有 L4 绑定 `etype=0181…` 但 CPU 仍 ~90%，那是 **M3f 之前**、ethertype 表未编程 → 不能作为反证；`benchmark.md:96`）。设备 `[136.67]` 的 offload setup 就是一次经 DSA/WED block 的 `TC_SETUP_CLSFLOWER`→`replace`；之后 `flows=0` 可能是该 nft replace 失败（vlan_path/odev/eth）或流老化——**需实测**（gaps §1.4 的 15 分钟测试）。③ `data.eth` 在 tc 分支来自**匹配键**（ingress MACs）却用作**出口重写**：AP 桥接正确；带 MAC 匹配的 tc **路由**流会把入口 MAC 当出口 MAC（错误）——nft 路径有 mangle 覆盖而正确 | 代码行如上（本审核复核：DSA user.c 1738-1759/2619、nf_flow_table_offload.c 703-705/766-790/1221、nft_flow_offload.c:163、airoha_eth.h:200、airoha_eth.c:8520-8521、kernel.config:1062、airoha_ppe.c:2168-2171）；设备 `nft list flowtables` devices=lan1..4/phy*-ap0 flags offload、`flows=0`；dmesg 仅一条 offload setup、无 "Invalid ether"；`benchmark.md:96`（M3c 路由模式：有 L4 绑定、无命中）；runtime 19:58 见 16 条 nft 创建的 IPv6 流（说明 nft 入口可达）；**未验证项**：路由模式 IPv4 NAT 自动 offload（gaps 在测）、`[136.67]` 那次 replace 的结果 | ① 先跑路由模式实测：`x3-mode router --wan-admin` + `flow_offloading_hw=1`，LAN 客户端 iperf/下载 → 看 `flows`（应 `BND IPv4 5T` at V）、`irq36`/CPU、`/proc/net/nf_conntrack` 的 `[HW_OFFLOAD]`；若命中，文档写"路由模式 IPv4 NAT 自动 offload；AP 模式需手工 tc（逐连接）或等内核 auto-learn"；② AP 桥接自动 900 需内核自动学习（stock `hw_nat` 式，conntrack 看不到桥接流）；③ 文档补全 tc 命令（含 `src_mac/dst_mac`）与"逐连接"限制；④ `data.eth` 语义加注释/仅在无 ETH mangle 时用匹配键 |
| **P1-4** | P1（X3 运行不受影响；共享驱动回归） | `airoha_eth.h:209-211`；`airoha_ppe.c:325,346,362,2456,2473,2612,2618,2641,2650,2673,2698,3548,4644,4712,6054,6510`；`airoha_eth.c:9337-9475` | `PPE_ENTRY_SIZE` 是**全局宏**，M3f 从 80 改 64 会影响同树所有 SoC：v1（751221/751627/7528）、AN7552、EN7580/7581/7583 均按 80B 条目工作（`AIROHA_FOE_V1_*_WORD` 13/14/15 + `l2[5]` 共 20 word；`AIROHA_FOE_ENTRY_WORDS` 现=16 → FE 窗口只写/读 16 word=64B；`foe_size=total*64`、`TB_BASE=sram*64`、`sw` 步长 64 → 80B SoC 的条目被截断/错位/缓冲欠分配（7552：32768×64=2MB，按 80B 需 2.6MB））；`npu_foe_commit` 条件 `PPE_ENTRY_SIZE==80` 恒假 → 所有 SoC 都失去 NPU FOE 提交（`airoha_npu_foe_commit_entry` 本身 `entry_size != 80 → -EINVAL`，`airoha_npu.c:636`） | 宏/用法清单（grep）；v1 word 常量（`airoha_eth.h:500-502`）；soc 列表（`airoha_eth.c:9337-9475`：751221/751627/7523/7528/7552/7580/7581/7583）；X3 目标只编 7523（`CONFIG_TARGET_airoha_en7523`），故设备运行不受影响 | 把 entry size 做成 per-SoC（`soc->ppe_entry_size` 或 `ppe->entry_size`，7523=64、其余=80），`PPE_ENTRY_SIZE` 只作默认；`npu_foe_commit` 条件用运行时 `entry_size == 80`；`AIROHA_FOE_ENTRY_WORDS`/`struct` 按运行时尺寸处理（至少对 80B SoC 保持 `words[20]`）。验证：`grep PPE_ENTRY_SIZE` 无全局假设；若 CI 能编 7581/7552 目标则跑一遍 probe/flow 冒烟 |
| **P2-1** | P2 | `airoha_ppe.c:3543-3557` | **ht0 4 槽探测的满桶/UNBIND/同 key 语义与原厂不一致**：① 只认 `state==0`；4 槽全占用时 `pick` 保持 `v` → **覆盖 V 槽（可能正是别的流的 BIND 条目）**；原厂 `FoeHashFun` 探测 4 槽，满桶返回 -1（不添加）；原厂 dump 实测确有满 4 槽的组（table B：group 24，slots 24..27 全占，4 条 UNBIND；单播 180 条按 V 分组 load 分布 1:48/2:48/3:9/4:1）。② 槽内是 UNBIND(1) 时不复用：若 V 是该流自己的 UNBIND 条目（或别人的），探测会跳过它取 V+1 → 同一 5 元组出现两条（旧 UNBIND + 新 BIND），白占桶槽。③ 不比较 key：V 上已有同 5 元组的 BIND 时不会复用而会另占一槽。④ 被覆盖的受害流：软件 `e->hash` 仍指 V，`flow_entry_update` 比较失败后只把 `hash=0xffff`（不重入 pending，见 P1-2）→ 永久丢 offload。⑤ 占用真值取自 shadow：`commit_sram_entry` 失败（或 NPU 固件写 SRAM）时 shadow 与硬件不一致，探测可能选中硬件仍占用的槽 | 代码 3545-3556；原厂语义：`hit_condition_re.md §2.2`/`ppe_hash_re.md §2`（`FoeHashFun` 线性探测 4 槽，空/同 key 才算可用，满则 -1）；本机用 `stock_foe_entries.csv` 复算：单播 IPv4_HNAPT 活跃条目 **180/180** 落在 `[V,V+3]`（V=4*fold7(0x34567812^w1^w2^w3)，w1=src_ip、w2=dst_ip、w3=ports 的 LE 字），table A 25/25、table B 155/161（6 条组播不匹配，见 §6）；table B 有满 4 槽组 | 探测顺序改为：① 4 槽里找 **orig_tuple 相同** 的槽（复用，状态改 BIND）；② 否则找 `state==0`；③ 否则找 `state==1(UNBIND)` 且非 BIND；④ 都没有 → 不提交（保留 pending + 丢包计数，或淘汰 UNBIND 并让受害流可重绑），**绝不覆盖 BIND**；TTL 清零改用 `AIROHA_FOE_IB1_BIND_TTL`（当前 `~0x01000000u` 数值正确，见 §6）。验证：同 5 元组重复添加 tc 规则不产生第二条；人为填满 4 槽后再加第 5 条流，原 4 条仍 `BND` 且命中 |
| **P2-2** | P2 | `m3h-rootfs/etc/sysctl.d/80-x3-ipv6.conf`；`etc/init.d/sysctl:31-43`；`etc/hotplug.d/net/00-sysctl`；`etc/rc.d/{S11sysctl,S20network}`；`M3_acceptance.md:246` | **IPv6 sysctl 的实际生效机制是 net hotplug，不是 S11sysctl**（文档写错）：S11sysctl 早于 S20network，此时 `br-lan` 不存在；`sysctl -e -p` 静默忽略 ENOENT；且 `apply_defaults()` 会把 `default.accept_ra` 和所有已存在接口的 `accept_ra` 置 0。真正生效的是 `/etc/hotplug.d/net/00-sysctl`（`DEVICENAME=${DEVPATH##*/}` → `br-lan`）在 br-lan add 时 `sed` 出该行并 `sysctl -e -p -` | 设备：`S11sysctl`→`../init.d/sysctl`、`S20network`→`../init.d/network`；`logread`：`user.notice sysctl: net.ipv6.conf.br-lan.accept_ra = 2` 与 `br-lan: port 1(lan1) entered blocking state [49.0s]`、`netifd: Interface 'lan' is now up` **同一秒**；`default/accept_ra=0`、`all/accept_ra=0`、`br-lan/accept_ra=2`、`autoconf=1`、`accept_ra_defrtr=1`、`forwarding=1`；`br-lan` 有 GUA `2001:db8:1:2:f211:22ff:fe33:4450/64`、`default via fe80::1 dev br-lan` | 文档改为"由 `/etc/hotplug.d/net/00-sysctl` 在 br-lan 创建时应用（S11 时 br-lan 尚不存在，`-e` 静默忽略）"；脆弱性：若 br-lan 改名/在 sysctl.d 就绪前创建/hotplug 被禁 → 静默失效；可加一个 `iface` hotplug 或 S95 之后的小脚本兜底，并加验收：`ip link del br-lan; ifup lan` 或 `x3-mode router`→`ap` 后 `accept_ra` 仍=2；注意路由模式下 br-lan 是 LAN 侧（无 RA 时无副作用；若把上联接到 lan1..3，br-lan 会接受 RA 并装默认路由——记录为边界） |
| **P2-3** | P2 | `m3h-rootfs/usr/libexec/maofan-stun`；`usr/share/maofan/stun.uc:7,155-165,166-210,218-233,487-530,580` | **VFP 二进制仍留在 rootfs**：`has_bin=fs.access(STUN_BIN,'x')` 为真 → 每次 NAT 探测先跑 `maofan-stun -V`（`binary_supports_pinhole`）+ 再跑一次 STUN，均 SIGILL(rc=132)；`run_native_stun` 还会因 `bin_has_pinhole=false && !is_public4(wan_ip)` 先 `add_stun_nft_pinhole` 再删除（`maofan-stun-tmp` 规则）；之后才走 `probe_via_ucode`（成功）。功能可用但每次多 2 次崩溃 exec + nft 加/删，内核可能留 illegal-instruction 记录，语义混乱 | 设备：`/usr/libexec/maofan-stun` 70,180B sha `b204634f…`（与 rootfs 一致）；本机 ARM objdump：VFP/NEON 指令 **179** 条、`Tag_FP_arch: VFPv3`、`Tag_Advanced_SIMD_arch: NEONv1`；内核无 `VFP support` 行（CPU 无 VFP）；stun.uc 逻辑如上；`probe_single_wan` 的 `if (!has_bin && !sock) die(...)` 在只有 sock 时正常；另：AP 模式下 fw4 `input_lan` 默认接受 br-lan 全部入站，`udp dport 1024-65535` 的 fallback pinhole 在 AP 模式是冗余的（路由模式才有意义） | 删除或改名（如 `/usr/libexec/maofan-stun.vfp-disabled`）→ `has_bin=false` → 直接 `probe_via_ucode`，不再触发 pinhole 加/删与 SIGILL；`socket.so` 已在，`if (!has_bin && !sock)` 不会触发。验证：`ubus call maofan nat_start` 后 `dmesg`/`logread` 无 maofan-stun 相关 SIGILL、`nft list chain inet fw4 input | grep maofan-stun-tmp` 为空、结果仍 `type=full-cone` |
| **P2-4** | P2 | `airoha_ppe_debugfs.c:196-317,432-531` | 即使修掉 P0-1，`bind/entries/raw` 仍不适合运维：0x8000 次循环、前 512 槽每槽一次 FE 窗口读（`read_poll_timeout_atomic` + 16 次读）且每槽 `spin_lock_bh`；`entries`/`raw` 会打印 shadow 中所有非零槽（含 DDR 半区）。`regs` 未列 `L2B`/`L2B_ETYPE`/`0xED0..0xEFC`，设备无 `/dev/mem`、无 busybox `devmem`、无 x3reg → **M3f 的 ethertype 表/L2B 修复无法从 debugfs 独立回读** | 代码行如上；设备 `regs` 输出仅 GLO/FLOW/IP_PROTO_CHK/TB_CFG/TB_BASE/TB_USED/BIND_RATE/BIND_LIMIT0/1/KEEPALIVE/UNBIND_AGE/BND_AGE0/1/HASH_SEED/DFT_CPORT/TB_HASH_CFG/VPM_TPID/RAM_CTRL；`ls /dev/mem` 无、`CONFIG_DEVMEM` 未设、`busybox --list` 无 devmem；设备 `regs` 实测：`GLO_CFG=00038743`、`FLOW_CFG=06bbf7c0`、`TB_CFG=ef403fb4`、`TB_BASE=83f00000`、`TB_HASH_CFG=31003001`、`TB_USED=0`、`HASH_SEED=12345678`、`RAM_CTRL=8001ff02` | 在 `regs` 增加 `L2B(0xe88)`、`L2B_ETYPE(0xe8c)` 与 8 个表字 `0xed0..0xeec`（只读 `airoha_fe_rr`，安全）；`bind/entries/raw` 限制范围/只走 shadow 或改为按 `flow_table` 输出；或给 7523 加 `l2b` 专文件。验证：`cat ppe/regs` 应见 `L2B=001b077f`、`L2B_ETYPE=3f003f1b`、表 `88a88100 08000000 000086dd 00000000 8863c021 c2238021 c023c057 00000000`（与 stock 一致；当前仅代码级确认） |
| **P2-5** | P2 | `airoha_npu.c:564-582,628-668`；`airoha_ppe.c:4440-4490`；`airoha_ppe.c:480-544` | **NPU 仍按 80B 语义 attach，而 PPE 用 64B**：`eth->npu` 非 NULL、`offload_setup_done=1`（设备 dmesg `NPU fw version: v8.0.0`、`PPE offload setup completed successfully`）；`npu_ppe_init` 仍发 `PPE_FUNC_SET_WAIT_HWNAT_INIT`（`PPE_TYPE_L2B_IPV4_IPV6`），OpenNPU 固件按 80B 条目/旧寄存器语义做 HWNAT init；M3f 只是绕开 `npu_foe_commit`，没有告知 NPU 改 64B。`wait_for_npu_init` 轮询的 `FLOW_CFG != 0` 正是 NPU 固件写的，随后 host `hw_init` 又整体覆盖（含 64B TB_CFG）→ 两侧对 PPE 格式的认知不一致，属隐患（当前未观察到 NPU 侧改写；900 正常）。另：dmesg `NPU not attached, setting up offload` 措辞误导（只是 `eth->npu` 尚未赋值）；`EN7523 PPE0 SRAM size mismatch: wrote 7, read 6, TB_CFG=e670fffc` 每次 offload setup 都报——因 480-516 先按 80B rmw TB_CFG、544 才覆盖 0xef403fb4 | 代码行如上；设备 dmesg（本次启动）：`[136.67] NPU not attached, setting up offload`→`Setting up PPE offload`→`Waiting for NPU init on PPE 0`→`Initializing PPE Hardware`→`Configuring PPE 0: SRAM entries 7, DRAM entries 4, stats entries 0`→`EN7523 PPE0 SRAM size mismatch: wrote 7, read 6, TB_CFG=e670fffc`→`PPE offload setup completed successfully`；`regs`: `offload_setup_done=1`、`TB_CFG=ef403fb4`（最终正确） | 7523+64B 时不要发 `npu_ppe_init`（或与 OpenNPU 约定 64B 的 PPE type），只在 WED 需要时保留 NPU attach；`hw_init` 对 7523 删掉 480-516 的 80B TB_CFG rmw（或把 stock 写放前面、跳过 SRAM 数检查）；改日志措辞。验证：dmesg 不再有 SRAM mismatch；NPU/WED 仍正常（`npu_rx` 计数、`airoha_npu/status`） |
| **P2-6** | P2 | `airoha_ppe.c:355-357,359-362`；`M3_acceptance.md:262` | **两处错误注释/文档**：① `hw_init` 注释写 "hw FoE address = TB_BASE + (hash - 0x8000) * 64"、"TB_BASE must point to the **end** of the 0x8000-entry (2MB) table" —— 错。按原厂语义（`hit_condition_re.md §2`）：`entry(h)=PpeFoeBase+h*size`，hash 0x4000..0x7fff = DDR 表 → `addr = TB_BASE + (hash-0x4000)*64`；`TB_BASE=foe+0x4000*64=foe+0x100000` 是 DDR 半区**起点**（设备 `TB_BASE=0x83f00000`=0x83e00000+0x100000 ✓ 代码对、注释错；`0x8000` 是 m3k–m3t 旧公式残留）。② `M3_acceptance:262` 写 M3h KernelB `20c224bb…` 与 M3f `f19a0d13…`"仅 FIT 时间戳不同"——错：`cmp -l` 两文件只差 2 字节（偏移 0x54/0x55 = HDR2 `rootfs_len`：0x5ca3ba→0x5cf64a）；FIT 完全相同（同一模板+同一 Image+同一 dtb） | `cmp -l m3-work/m3f-900/pack/KernelB.bin m3-work/m3h-ipv6nat/pack/KernelB.bin` → 2 行（85/86，八进制 272/112、243/366 = 0xba/0x4a、0xa3/0xf6）；设备 `TB_BASE=83f00000`；`FoE table at 0x83e00000` | 改注释：`TB_BASE + (hash-0x4000)*64`、DDR 半区起点；改文档：M3h KernelB 与 M3f 的差异仅 HDR2 rootfs_len；顺带说明"重打包是确定性的"（见 §6） |
| **P2-7** | P2 | `x3-owrt/out/verify.log`、`out/pack.log`、`out/build/SHA256SUMS.txt` | **out/ 陈旧产物**：`out/verify.log`（mtime 02:52）是 **M3f** 的校验（`KernelB.pad=60b25c2d…`、`RootfsB.pad=fcadef48…`、`RootfsB: total=0x5ca72e off_strings=0x5ca52c data_len=0x5ca3ba bytes_used=6071226`）；而 out/ 已在 03:44 换成 M3h（`KernelB.pad=dae3ec30…`、`RootfsB.pad=91739697…`）。当前 M3h 的正确值是：`RootfsB.bin=6,093,246=0x5cf9be`、`root.squashfs=6,092,362=0x5cf64a` → `total=0x5cf9be`、`off_strings=0x5cf7bc`、`data_len=0x5cf64a`、`bytes_used=6092362`、`tclinux five=[0x453ab0,0x6d5c,0x44c9de,0xcc,0x5cf64a]`（末项=root.squashfs 长度，不是 RootfsB.bin）；`out/pack.log` 最后一条仍是 M3e；`out/build/SHA256SUMS.txt`（12-31 17:56）`sha256sum -c`：`Image: FAILED`、`root.squashfs: FAILED`，且缺 `m3f-kernel.patch`、`socket.so`、`mksquashfs-m3h.log` | 本机复跑 `python3 tools/x3_verify_out.py --outdir out --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb` → `B tclinux_info five: ['0x453ab0','0x6d5c','0x44c9de','0xcc','0x5cf64a']`、`RootfsB: total=0x5cf9be off_strings=0x5cf7bc data_off=0xcc data_len=0x5cf64a bytes_used=6092362`、`RESULT: PASS`；`--outdir m3-work/m3h/pack`（旧包）才得到 lead 引用的 `0x5ca72e/0x5ca52c/0x5ca3ba/6071226`；`cd out/build && sha256sum -c SHA256SUMS.txt` → 2 FAILED | 重跑并落盘 `out/verify.log`（M3h 值）、追加 `out/pack.log` 的 M3f/M3h 段、重生成 `out/build/SHA256SUMS.txt`（含 Image/root.squashfs 新值 + m3f-kernel.patch + socket.so + mksquashfs-m3h.log）。与 audit-m3h-image 的 H1/H6 独立一致 |
| **P2-8** | P2 | `tools/x3_flash.py:36,425-426,484-560` | `postcheck` 默认 `M2_TCLINUX='0x39f1fc,…'` 未随 M3 更新 → `postcheck --mode openwrt` 不传 `--tclinux` 时 M3f/M3h 必然 FAIL 一项（41/41 需显式传 `0x453ab0,0x6d5c,0x44c9de,0xcc,0x5cf64a`）；且 41 项里**没有** M3f/M3h 检查（ethertype/命中、socket.so、accept_ra、stun/NAT）——`postcheck 41/41` 不能证明 M3h 两个新文件生效 | 代码 36/425-426；M3h 验收的 IPv6/NAT 是手工读；postcheck 的 M3 检查止于 M3e（wpa_supplicant/x3-mode/guest/kv） | 默认 tclinux 改为当前 M3h 值或从 `out/` 读取（如 `out/tclinux_info.txt`）；增加 M3h 项：`test -f /usr/lib/ucode/socket.so`、`ucode -e 'require("socket")'`、`accept_ra==2`、`ip -6 addr show br-lan | grep -q 'scope global'`、`ubus call maofan nat_start` 的 `type=full-cone`；M3f 项：`ppe/regs` 的 `TB_CFG=ef403fb4`/`FLOW_CFG=06bbf7c0`（只读、安全） |
| **P2-9** | P2 | `airoha_ppe.c:2873`；`m3f-kernel.patch:209`；`M3_acceptance.md:212` | **`x3l2dbg` 调试打印仍在正式镜像**：`pr_info_ratelimited("x3l2dbg: subflow commit sw=%u\n", sw_idx)`；`strings out/build/Image | grep -c x3l2dbg` = 1。`M3_acceptance:212` 写"实验旋钮/打印均已剥离（干净的 m3f）"不准确（M3e 时是有意保留；M3f 未删）。无 L2 tc 规则时不触发（设备本次启动 `dmesg | grep -c x3l2dbg` 未出现），有 L2 规则时限速刷 dmesg | 源码 2873 + 补丁 209 + Image 字符串；`M3_acceptance:158` 亦记"仅保留 1 条限速打印"；**WIP 树（04:19, e9531f87）已删该打印**（`grep -c x3l2dbg airoha_ppe.c`=0），但已发布 Image b8786a1b 仍含 1 处 | 删除该行（或改 `dev_dbg`）；修正文档措辞；已发布镜像需按 §9 重建后才生效 |
| **P3-1** | P3 | `airoha_ppe.c:539-544,562-581,648-659` | **PPE 使能顺序**：539 行整字写 `GLO_CFG=0x00038743` 已含 `EN=1`（bit0），此时 TB_CFG 还是 80B/旧值、L2B/ETYPE/etable 未写；657 行 `airoha_fe_set(GLO_CFG, EN)` 实际是空操作（注释"Enable PPE"误导）。另外 563 行先写 `L2B_ETYPE` 使能、578 行才写 etable（使能位先于表项；若 PPE 运行中，瞬时槽使能但表=0）。原厂 init 序列把 `GLO_CFG bits{1,8,9,6,15,0}=1` 放在末尾（`hit_condition_re.md:159`）。当前设备 `GLO_CFG=00038743`、`FLOW_CFG=06bbf7c0`、`TB_CFG=ef403fb4`、`TB_BASE=83f00000` 最终值正确、offload 工作，故仅为顺序/可维护性问题 | 代码行；设备 regs；原厂序列引用 | 539 行写 `0x00038742`（不带 EN）或整段移到末尾再写 `0x00038743`；etable 先写、`L2B_ETYPE` 后写（或成对）；验证：regs 最终值不变、offload 正常 |
| **P3-2** | P3 | `airoha_ppe.c:480-527,544` | `hw_init` 先做 EN7523 的 80B TB_CFG rmw（`FIELD_PREP(ENTRY_SIZE,1)`，SRAM=512→硬件按 80B 钳成 6），518-527 的读回检查必然报 `wrote 7, read 6`，544 行又整体覆盖 `0xef403fb4`（64B/SRAM=7）。每次 offload setup 一条 `dev_err` 噪声，易被误读为故障 | 设备 dmesg `EN7523 PPE0 SRAM size mismatch: wrote 7, read 6, TB_CFG=e670fffc`；最终 `TB_CFG=ef403fb4` | 7523 跳过 480-516 的 80B rmw 与 518-527 检查（或把 544 的 stock 写提前） |
| **P3-3** | P3 | `airoha_ppe.c:3543`；`airoha_eth.h:556` | `u32 v=(f<<2)&0x1ffu`：f 为 7 位（0..0x7f）→ f<<2 ∈ 0..0x1fc，掩码冗余但无害；`(v+j)&0x1ffu` 中 V 4 对齐、V≤0x1fc，故 j≤3 时不会回绕（0x1fc+3=0x1ff ✓）。`e->data.ib1 &= ~0x01000000u` 数值等于 `AIROHA_FOE_IB1_BIND_TTL`（BIT(24)）✓，但建议用宏 | 逐位核对 `AIROHA_FOE_IB1_BIND_TTL=BIT(24)`；f 值域 | 用宏；可保留掩码作防御；无需功能改动 |
| **P3-4** | P3 | `airoha_ppe.c:3529-3557` | TTL=0 只对 IPv4 HNAPT 清；`entry_prepare` 对所有流置 `BIND_TTL`（1960 行），IPv6/3T 仍 TTL=1，与 stock（IPv4 TTL=0）不同；IPv6 目前不命中故无实害，但若将来修 IPv6 需一起改 | 1960 行 `AIROHA_FOE_IB1_BIND_TTL`；3557 行；stock `ib1=0x300000D4` bit24=0 | 按 stock 对 7523 全部 5T 清 TTL（或在 prepare 里按 SoC 决定） |
| **P3-5** | P3 | `m3h-rootfs/etc/sysctl.d/80-x3-ipv6.conf`、`socket.so` | 权限 755（与 `10-default.conf`/`11-nf-conntrack.conf` 一致，非问题，仅记录）；`socket.so` 未 strip，含 `.debug_*`/`.symtab`/`.strtab` 与构建机路径 `/tmp/m3/openwrt/build_dir/toolchain-.../musl-1.2.6`（约 +0x1000 字节，无功能影响） | `ls -l`；`readelf -SW`；`strings` | 可选：`strip --strip-unneeded socket.so`；或保留并记录（见 P2-10） |
| **P3-6** | P3 | `m3-work/m3h/pack/`、`m3-work/m3g-vfp/pack/` | 历史包残留：`m3-work/m3h/pack`（20:02，RootfsB=M3e 6,072,110 + 仅 sysctl，KernelB 2d7f9c63）与 `m3g-vfp` 包都非当前 M3h；`m3-work/m3h/root.squashfs` 才是当前（bce7bde0）。易被误当 M3h 包 | `sha256sum`/`x3_verify_out --outdir m3-work/m3h/pack` | 重命名/加 README 标注；或删除旧 m3h/pack（保留 m3h-ipv6nat/pack） |
| **P3-7** | P3 | `x3-owrt/out/说明.txt:11,13`、`README-M3.txt` | 顶部 M3h/M3f 条目信息不全（未给 RootfsB 尺寸 6,093,246、pad 哈希、root.squashfs、937 文件、`Image b8786a1b`、socket.so/m3f-kernel.patch 清单）；旧"M3e=当前运行"段仍在（历史段，未标注"历史"） | 读两份文件 | 补数值/清单；把旧段标为历史（与 audit-m3h-image H27 一致） |

---

## 2. P0-1 详情（`ppe/bind|entries|raw` 重启的精确机制）

### 2.1 事实链（全部可复现）

1. **结构体尺寸**（本机把 `airoha_eth.h` 里的结构体逐字段复制编译，`gcc`）：
   ```
   PPE_ENTRY_SIZE=64 WORDS=16
   sizeof ipv4=60 bridge=60 dslite=60 ipv6=76
   sizeof airoha_foe_entry=80  words=64 data=64 ib1=4
   off ipv6.en7523.l2=60  ipv6.en7523.l2.src_mac_lo=78
   ```
   `struct airoha_foe_entry` 是 union：匿名 struct（`u32 ib1` + 内层 union 最大成员 `airoha_foe_ipv6` 76B）= **80B**；`words[16]`/`data[64]` 只是并列成员，不会把 union 缩小。M3f 只改了 `PPE_ENTRY_SIZE`，没有让结构体变 64B。
2. **读路径**：`airoha_ppe_foe_read_entry_locked()`（`airoha_ppe.c:2481-2495`）：
   ```c
   hwe = airoha_ppe_foe_get_entry_locked(ppe, index);   /* 64B 槽指针 */
   ...
   memcpy(entry, hwe, sizeof(*entry));                  /* 80 字节 */
   ```
3. **debugfs 全表遍历**：`airoha_ppe_debugfs_foe_show()`（`bind`/`entries`，`airoha_ppe_debugfs.c:196-267`）和 `foe_raw_show()`（`raw`，281-317）：
   ```c
   u32 ppe_num_entries = airoha_ppe_get_total_num_entries(ppe);  /* 7523 = 0x8000 */
   for (i = 0; i < ppe_num_entries; i++) {
       if (airoha_ppe_debugfs_read_entry(ppe, i, hwe)) continue;  /* -> read_entry_locked */
       ...
   }
   ```
   `i=0x7fff` 时 `hwe = ppe->foe + 0x7fff*64 = 0x83e00000 + 0x1fffc0 = 0x83ffffc0`；`memcpy(...,80)` 覆盖 `0x83ffffc0..0x84000010`。**注意：循环不检查 `seq_has_overflowed(m)`**——`seq_printf` 在缓冲满后仍继续执行，`show()` 会走完整个 0x8000 循环；因此即使 `head -20`/`head -1`/`wc -l` 也会到达 0x7fff 触发（audit-m3h-runtime 用 `head -20 ppe/entries` 复现 19:58:40 重启；audit-m3h-gaps 用 `head -c 800 ppe/bind` 复现 19:56:26 重启——两例均说明 `head`/`wc -l` 不缩短循环）。
4. **0x84000000 不可读**：设备 dmesg：
   ```
   OF: reserved mem: 0x84000000..0x843fffff (4096 KiB) nomap non-reusable npu-binary@84000000
   ```
   `nomap` → `memblock_mark_nomap`（`of_reserved_mem.c:51/155`，`MEMBLOCK_NOMAP` = "don't add to kernel direct mapping"）；ARM32 `map_lowmem()` 用 `for_each_mem_range()`（跳过 nomap），且 `CONFIG_ARM_LPAE` 未设。→ 读 `0x84000000..0x8400000f` 触发 translation fault。
5. **为什么是 panic/重启而不是只杀 cat**：`airoha_ppe_debugfs_read_entry()` 在 `spin_lock_bh(&ppe_lock)` 内调用 `read_entry_locked`，fault 发生在持锁的原子上下文；设备 `panic_on_oops=1`、`panic=3` → oops 即 panic，3 秒后重启（`kernel.panic=3` 来自 `10-default.conf`）。串口上的 oops 不落盘，重启后 dmesg 无痕 → 与"无 oops 记录地重启"完全吻合。
6. **M3e 为何安全**：`PPE_ENTRY_SIZE=80 == sizeof(struct)=80`，`total=512+16384=16896`，末槽 `16895*80` 止于 `0x83f4a000`（缓冲正好 1,351,680B），80B 读不越界；`bind` 在 M3e 时代（M3d3/m3e 验收）可正常读。**m3k–m3o 实验内核**（`PPE_ENTRY_SIZE=64`、`sw=h`、`total=0x8000`、TB_BASE=foe+0x200000）与 M3f 同构 → 同样在末槽越界，这就是 `M3_acceptance:193` 记的"`cat ppe/bind` 会挂死重启"。所以它是 **M3f 引入的回归**，不是硬件偶发。
7. **正常数据面不受影响**：`read_entry_locked` 的其它调用点（`insert_entry`、`lro`、`subflow commit`、`flow_entry_update`）拿到的 `sw_idx` 都 ≤0x7ffe（0x7fff 是 RX 无效哨兵，先被 `airoha_qdma_foe_entry_is_valid()` 过滤；`hw_to_sw_idx` 虽接受 0x7fff 但调用方已排除），不会命中末槽越界。所以"不读 bind/entries/raw 时稳定"。

### 2.2 安全面

| 文件 | 是否安全 | 依据 |
|---|---|---|
| `flows` | ✅ 安全 | `airoha_ppe_debugfs_get_flows()`（`airoha_ppe.c:2524-2590`）只遍历 `eth->flow_table`，拷贝 `flow->hash`/`flow->data`（在 flow 对象内，80B 自洽），不读 FOE 硬件/shadow；`flows` show 只对快照做 `seq_printf` |
| `regs` | ✅ 安全 | 只 `airoha_fe_rr` 读固定寄存器表 + `atomic_read`；不遍历表 |
| `whnat` | ✅ 安全 | 只读 atomic + `rcu_dereference(ppe->whnat.vifs[i])` |
| `bind`/`entries`/`raw` | ❌ **会重启** | 见上；在 M3h 上必须禁用/修复后才可读 |

### 2.3 修复建议（按优先级）

1. **结构体尺寸自洽**（根治）：`static_assert(sizeof(struct airoha_foe_entry) == PPE_ENTRY_SIZE);`。让 `struct airoha_foe_entry` 真正是 64B：EN7523 的 IPv6 需要 64B 布局（或把 `en7523` 的 20B l2 拆到别处/缩短）；若短期不做 IPv6，则把 `airoha_foe_ipv6` 从 64B union 中条件剔除（`#if PPE_ENTRY_SIZE == 80` 保留原布局，7523 用 64B 的占位），保证 `sizeof == 64`。`words[]`/`data[]` 同步。
2. **读路径防御**（即使结构体暂未改也先止血）：
   ```c
   memset(entry, 0, sizeof(*entry));
   memcpy(entry, hwe, PPE_ENTRY_SIZE);
   ```
   并让 `airoha_ppe_foe_get_entry_locked()` 对 `sw_idx == 0x7fff`（无效哨兵）返回 NULL。
3. **debugfs 不再全表遍历**：7523 只遍历 `0..511`（SRAM，FE 读）与 `0x4000..0x7fff`（DDR shadow，直接内存），跳过 0x200..0x3fff 与 0x7fff；或直接遍历 `flow_table` 输出已跟踪流（`flows` 已有）；或 7523 不创建 `bind/entries/raw`（只留 `flows`/`regs`/`whnat`）。
4. **锁/延迟**：FE 读不要在 `spin_lock_bh` 内逐槽做 0x8000 次；如需保留，改为每 64 槽 `cond_resched()`、或读 shadow 快照（先 memcpy 到临时缓冲再解析），FE 读只对 0..511 且批量。
5. **验收**：修复后在设备上 `cat /sys/kernel/debug/ppe/{bind,entries,raw}` 三次，`uptime` 不回退、`dmesg` 无 oops；`dmesg | grep -c "Unable to handle"`=0。

---

## 3. P1 详情

### 3.1 P1-1 IPv6/3T/L2 不可 offload（未声明）

- **条目布局**（`airoha_eth.h:672-712`）：`airoha_foe_ipv6` = `src_ip[4]`(16) + `dest_ip[4]`(16) + `ports`(4) + union{ data/ib2/l2 或 en7523{rsv[3],data,ib2,mac_info} }(40) = **76B**。EN7523 分支的字段偏移：`data@52`、`ib2@56`、`l2.common@60`、`dest_mac_hi@64`、`vlan2/dest_mac_lo@68`、`src_mac_hi@72`、`pppoe_id@76`、`src_mac_lo@78`。
- **提交截断**（`airoha_ppe.c:2648-2655`）：`hwe = ppe->foe + sw_idx*64`；`memcpy(&hwe->words[1], &encoded.words[1], PPE_ENTRY_SIZE - 4)` → 只写 offset 4..63（+`hwe->ib1` = 0..3）。→ IPv6 条目在 64B 表里**没有 DMAC/SMAC/PPPoE/vlan2**；`prepare` 里 2124-2145 写这些字段到 64..79（本地 80B 栈对象里存在，提交时丢弃）。
- **槽位**：`insert_entry` 的 V 计算只对 `PPE_PKT_TYPE_IPV4_HNAPT`（3529-3531）；IPv6 5T / IPv4 3T / DSLITE / BRIDGE 都按 RX 上报的 `hash` 提交。RX hash（`msg1[14:0]`）不是查表槽（`M3_acceptance:203`；修好 ethertype 后为 0x45c1 之类）；即使按它提交：
  - `hash ∈ 0x200..0x3fff`：`hw_to_sw_idx` 接受（130-133 `<0x8000`）→ `commit_entry` 因 `sw_idx>=512` 只写 shadow（`foe+h*64`），**硬件从不查这个区域**（原厂 `getPpeEntry` 对 512≤index<0x4000 直接报错）；`flows` 显示 `BND` 但永不命中；
  - `hash ∈ 0x4000..0x7fff`：写 shadow = DDR 表（`TB_BASE+(h-0x4000)*64`），但硬件 IPv6 5T 的查表 hash/表类型与 IPv4 ht0 不同 → 不命中；
  - `hash == 0x7fff`：`airoha_qdma_foe_entry_is_valid()` 判无效 → `insert_entry` 根本不调用 → 流永远 pending（`flows` 里 `hash=ffff BND`，`BND` 只是 `e->data.ib1` 的初值 state=2）。
- **`hw_to_sw_idx` 还接受 0x7fff**（130-133），但 0x7fff 是 `EN7523_AIROHA_RXD4_FOE_ENTRY_INVALID`（`airoha_eth.c:2324-2329`）——语义冲突（当前靠调用方先过滤才没出事）。
- **文档**：`M3_acceptance §19`"限制/说明"只写 tc 依赖、只测下行、上行/2.4G 未复测；`out/说明.txt` M3f 段同样；没有任何"IPv6/3T/L2 不 offload（走 CPU）"的声明。`benchmark.md §11` 只展示 IPv4 5T。
- **建议**：文档明确"硬件 offload = IPv4 5T only"；代码在 7523 64B 下对非 HNAPT `flow_offload_replace` 返回 `-EOPNOTSUPP`（避免"假绑定"与 76B 截断条目写入硬件表）；`hw_to_sw_idx` 拒绝 0x200..0x3fff/0x7fff；若要做 IPv6，先定义 64B IPv6 布局（**原厂 64B 表里确有活跃 IPv6 条目**：CSV 里 IPv6_5T 62 UNBIND + 1 BIND、IPv6_3T 9 UNBIND，均在 64B 表内；即原厂有 64B 的 IPv6 布局，而 fork 的 `en7523` 布局是 80B 时代的 76B 结构，M3f 的 64B 表装不下；要做 IPv6 需重定 64B 布局并另解 IPv6 查表槽/hash）。

### 3.2 P1-2 7523 已绑定流 UNBIND 后不重绑

代码路径（全部在 `airoha_ppe.c`）：
- 绑定：`insert_entry` 3560-3568：`commit_entry(...,sw_idx)` 成功后 `hlist_del_init(&e->list); hlist_add_head(&e->list, &ppe->foe_flow[sw_idx]); e->hash=sw_idx;` → **移出 `pending_flows`**。
- 重绑入口：`insert_entry` 3525 `e = find_pending_flow_by_skb()` 只扫 `ppe->pending_flows`；7523 分支在 3572/3584 直接 `goto unlock`，不会到 3590-3613 的 `foe_flow[]` 路径；`flow_entry_update` 的 re-learn 分支（3747-3758）条件是 `airoha_is(ppe->eth, 7552)`。
- 结果：硬件 BIND 老化 → UNBIND（`BND_AGE0=0x003c003c`、`BND_AGE1=0x0001003c` = 60s；`KEEPALIVE=0x01010001` 只在有流量时刷新）后，下一帧 `HIT_UNBIND` → `insert_entry` 查不到 pending、也不查已绑定表 → 不提交；之后每帧都走 CPU（`HIT_UNBIND`），软件 `e->hash` 仍=V，`flows` 仍显示 `BND`（state 来自 `e->data.ib1` 旧值/或 stats 更新成 UNB），但硬件不命中。tc 规则不删除就不会恢复。
- 影响：900 测试是 24–30s 连续流（未触发）；真实场景"看一会儿停 >60s 再继续"会掉回 CPU。
- 建议：7523 的 `HIT_UNBIND`（`state==UNBIND` 且 `find_pending` 未命中）用 skb 5 元组在 `flow_table`/`foe_flow[]` 找已绑定流，`vlan_prepare` + `commit_entry` 回其槽（必要时按 V 重新探测），或统一把 7523 的 re-learn 走 7552 同款逻辑；验收见表中。

### 3.3 P1-3 900 的适用边界（data.eth 修复的真实作用；含 DSA/nft 路径修正）

> 本节根据 audit-m3h-gaps 的指正**重写**：我原先"LAN 口是 DSA slave（无 ndo_setup_tc）→ TC_SETUP_FT 到不了驱动"的判断是错的，已按代码复核并更正（`net/dsa/user.c`、`airoha_eth.c`、`nf_flow_table_offload.c`、`nft_flow_offload.c`）。

- **tc flower 路径（AP 模式 900 的实测路径）**：M3f 新块（3869-3875）只在非 v1、且 rule 带 `FLOW_DISSECTOR_KEY_ETH_ADDRS` 时把 `match.key->dst/src` 填进 `data.eth`；`cls_flower` 的 `fl_init_dissector()` 用 `FL_KEY_SET_IF_MASKED(..., FLOW_DISSECTOR_KEY_ETH_ADDRS, eth)`（`cls_flower.c:2187`）→ **只有规则带非零 MAC mask（`src_mac`/`dst_mac`）才带该 key**。非 v1 的 `is_valid_ether_addr`（3984-3992）是硬门 → 无 MAC 匹配的 tc IPv4 规则 `data.eth`=0 → `dev_err "Invalid ether addr on flow replace"` + `-EINVAL`。**M3f 900 用的规则必含 src_mac/dst_mac**（`benchmark.md:112`、`M3_acceptance:216` 都缩写成 "..."，文档应写全）。IPv4 还强制 `PORTS` + `REDIRECT` → 规则钉死 5 元组+出口端口 = 逐连接。
- **nft flowtable 路径（fw4 `flow_offloading_hw=1`）**：
  - 入口可达性（更正）：`lan1..4` 是 DSA user，`dsa_user_setup_tc`（`net/dsa/user.c:2619`）对 `TC_SETUP_FT` → `dsa_user_setup_ft_block()` → `conduit->ndo_setup_tc(conduit, TC_SETUP_FT, type_data)`（1738-1746）；conduit=eth0；`eth0` 在 7523 上 `NETIF_F_HW_TC` 已置（`AIROHA_HW_FEATURES` 含之，`airoha_eth.h:200`；非 econet 分支 `airoha_eth.c:8520-8521`）→ `airoha_gdm_dev_tc_setup(eth0)` 的 `TC_SETUP_FT` → `airoha_dev_setup_tc_block`（binder `CLSACT_INGRESS`，`nf_flow_table_offload.c:1221` ✓）→ BIND 成功；每流 `TC_SETUP_CLSFLOWER` → `airoha_ppe_setup_tc_block_cb` → `replace`。WiFi/WED 入口另走 `mt76_npu_net_setup_tc`→`airoha_ppe_setup_tc_block`（同一 `replace`）。所以 **LAN 与 WiFi 入口的 nft flowtable 都能到驱动**（设备 `[136.67]` 的 `NPU not attached, setting up offload` 即一次 `TC_SETUP_CLSFLOWER` 触发）。
  - `data.eth`：nft rule 无 ETH_ADDRS，但 `nf_flow_rule_route_common()` 给每条路由流加 ETH src/dst **MANGLE**（`nf_flow_table_offload.c:703-705`，实现 245-348）→ `flow_offload_replace` 的 action 循环（3921-3924）写入 `data.eth` → 合法；NAT 流另有 IP4/端口 mangle + CSUM（766-790）、`REDIRECT`（593-627）；`NF_FLOW_HW_BIDIRECTIONAL` 置位（`nft_flow_offload.c:163`）；出口 DSA 的 `l2->etype=BIT(dsa_port)|BIT(15)`（`airoha_ppe.c:2168-2171`）；`insert_entry` 的 pending→ht0 V 只按 `IPv4_HNAPT` 类型、与 flow 来源无关。→ **路由模式 IPv4 NAT 有希望在 M3f 后自动 offload**（`x3-mode router` + fw4 `flow_offloading_hw=1`）；M3c 路由对照（`benchmark.md:96`：`flows` 有 L4 绑定 `etype=0181…`、CPU 仍 ~90%）是 **M3f 之前**（ethertype 表未编程，条目绑了也不命中）→ 不是反证。**本审核未实测**；gaps §1.4 有 15 分钟测试；设备 20:00:57 那次 replace 之后 `flows=0` 可能是失败（vlan_path/odev/eth 校验）或流老化，待测。
  - **AP 桥接**：`flow add @ft` 只在 `inet forward`；桥接帧不走 inet forward，且 `CONFIG_NF_CONNTRACK_BRIDGE` 未设（`kernel.config:1062`）→ conntrack 也看不到 → nft flowtable 对 LAN→WiFi 桥接流量**永不触发**。AP 模式 900 只能手工 tc（或内核 auto-learn，如 stock `hw_nat`）。
- **语义注记**：`data.eth` 在 tc 分支来自匹配键（ingress MACs）却被 `prepare` 用作出口重写 MAC（`l2->dest_mac/src_mac`）。AP 桥接（MAC 不变）正确；带 MAC 匹配的 tc **路由**流会把入口 MAC 当出口 MAC（错误）——nft 路径因 mangle 覆盖而正确；建议注释说明/只在无 ETH mangle 时用匹配键兜底。
- **对文档的要求**：把 900 的口径按模式写清——AP 桥接 = 手工 tc（含 MAC 匹配、逐连接 5 元组、`mirred redirect dev phyX-ap0`）；路由模式 = 待测（若命中则 fw4 自动）；不要写"fw4/nf 自动卸载未验证"而不说明 AP 桥接**结构上不可能**、路由模式**可能可用**。

### 3.4 P1-4 全局 `PPE_ENTRY_SIZE=64` 对其它 SoC 的回归

- 宏定义 `airoha_eth.h:209`；`AIROHA_FOE_ENTRY_WORDS=16`（211）→ `words[16]`/`data[64]`。
- 使用点（grep）：`sram_tb_size`(325)、v1 `memset`(346)、`TB_BASE`(362)、`get_entry_locked` 步长/FE 读字数(2456,2473,2478)、`commit_sram_entry`(2612,2618)、`commit_entry`(2641,2650,2673,2675,2679)、`v1_slot`(2698)、V 探测(3548)、v1 写/读(4644,4712)、`v1_flush`(6054)、`foe_size`(6510)。
- 非 7523 的期望（由代码自身可知）：v1 用 `AIROHA_FOE_V1_*_WORD` 13/14/15 且 `l2[5]`（`airoha_eth.h:500-502`、`airoha_ppe.c` v1 路径）→ 80B/20 word；`airoha_eth.c:9337-9475` 的 751221/751627/7528/7552/7580/7581/7583 都走同一 `airoha_ppe.c`。`airoha_npu_foe_commit_entry()` 明确要求 `entry_size == 80`（`airoha_npu.c:636`）。
- 影响：非 7523 的 FOE 缓冲欠分配/步长错位/条目截断/FE 窗口只读写 16 word/NPU 提交被永久关闭。**X3 目标只编译 7523**（`CONFIG_TARGET_airoha_en7523`），设备运行不受影响；但作为 fork 补丁（`m3f-kernel.patch` 交付给整棵树）是回归。
- 建议：per-SoC entry size；`npu_foe_commit` 条件用运行时；`struct` 按 80/64 两态（`#if` 或 20-word union + 运行时拷贝长度）。

---

## 4. P2 详情（补充证据/说明）

- **P2-1 原厂槽公式独立复算**（本审核自己写脚本，未用报告里的 emu）：读 `x3-owrt/reports/stock_foe_entries.csv`（原厂 dump 解析结果），对 `ptype=IPv4_HNAPT` 且 `state∈{UNBIND,BIND,FIN}` 的行，取 `w1=src_ip 字`、`w2=dst_ip 字`、`w3=ports 字`（LE 字，`w3=(sport<<16)|dport`），
  `r8=0x34567812^(w1^w2^w3)`，`fold7=(r8&0x7f)^((r8>>7)&0x7f)^((r8>>14)&0x7f)^((r8>>21)&0x7f)^((r8>>28)&0x7f)`，`V=(fold7<<2)&0x1ff`。
  结果：**单播 180/180 满足 `0 ≤ slot−V ≤ 3`**（table A 25/25；table B 155/161；6 条不匹配的全是组播/广播目的：224.0.0.251、239.255.255.250，见 §6）；组负载分布（按 V 分组）：1 槽 48 组、2 槽 48 组、3 槽 9 组、**4 槽 1 组**（table B group 24，满桶）→ 证明 4 槽桶与"满桶"确实存在；原厂 `FoeHashFun` 满桶返回 -1（不添加）。M3f 的 `pick=v` 覆盖行为与原厂不一致（P2-1）。
- **P2-2 sysctl**：`/etc/init.d/sysctl`（`apply_defaults`：`echo 0 > /proc/sys/net/ipv6/conf/default/accept_ra` + 遍历现有接口写 0；然后 `for CONF in /etc/sysctl.d/*.conf ...; sysctl -e -p "$CONF"`）；`/etc/hotplug.d/net/00-sysctl`：`ACTION=add` 时 `sed -ne "/^[[:space:]]*net\..*\.$DEVICENAME\./p"` → `sysctl -e -p -`。`/sbin/hotplug-call`：`export DEVICENAME="${DEVPATH##*/}"`。设备 logread 已证实同一秒 [49.0s] 出现 br-lan port 事件与 `sysctl: net.ipv6.conf.br-lan.accept_ra = 2`。`S11sysctl` 早于 `S20network`（rc.d 链接）。
- **P2-3 stun.uc**：`has_bin = fs.access(STUN_BIN,'x')`（580 行）；`probe_via_binary`→`run_native_stun`（166-210）先 `binary_supports_pinhole()`（跑 `-V`，155-165），再 `fallback_handle = (!bin_has_pinhole && !is_public4(wan_ip)) ? add_stun_nft_pinhole(...) : null`，然后 `fs.popen(cmd)`，`read()` 空 → 返回 null，`del_stun_nft_pinhole(fallback_handle)`；`probe_single_wan`（487-530）随后 `if (!r && sock) probe_via_ucode(...)`。`cleanup_stale_stun_nft()` 在启动时清 `maofan-stun-tmp` 残留（583 行附近）。`nat_start` 入口 `if (!has_bin && !sock) die(...)`：只有 sock 时正常。
- **P2-4 debugfs 安全/能力**：`regs` 表（`airoha_ppe_debugfs.c:438-459`）无 L2B/ETYPE；设备无 `/dev/mem`（`CONFIG_DEVMEM` 未设）、busybox 无 devmem applet → 本审核**无法**直接回读 `0xE88/0xE8C/0xED0..0xEEC`；仅按代码（值=stock：`0x001b077f`/`0x3f003f1b`/8 字表）与 stock 报告一致。设备 `regs` 已确认最终 `GLO_CFG=00038743`、`FLOW_CFG=06bbf7c0`（IP6_6RD 位保留 ✓）、`TB_CFG=ef403fb4`（ENTRY_SIZE=0=64B ✓）、`TB_BASE=83f00000`（=foe+0x100000 ✓）、`TB_HASH_CFG=31003001`、`TB_USED=0`、`HASH_SEED=12345678`。
- **P2-5 NPU**：`npu_ppe_init` 用 `PPE_TYPE_L2B_IPV4_IPV6`（`airoha_npu.c:564-582`）；`npu_foe_commit_entry` 拒 80 以外（636 行）；`airoha_ppe_offload_setup`（4440-4490）：`npu_ppe_init` → `wait_for_npu_init`（轮询 `REG_PPE_PPE_FLOW_CFG(0)` 非 0）→ `hw_init` → `rcu_assign_pointer(eth->npu, npu)`；设备 dmesg 顺序与之一致（`Waiting for NPU init` 在 `Initializing PPE Hardware` 之前）。`NPU not attached, setting up offload` 来自 `setup_tc_block_cb`（4508-4510，`!eth->npu` 只是"尚未完成 setup"）。
- **P2-6/7/8/9** 见表格；`x3_verify_out.py` 复跑输出、`cmp` 结果、`sha256sum -c` 结果均在本审核中实际执行（见 §8）。

---

## 5. P3（见表格，略）

---

## 6. 已核实为正确/干净的项（含独立证据）

1. **ht0 槽公式**：`r8=0x34567812^(ports^dip^sip)`、`fold7`、`V=(f<<2)&0x1ff`、`ports=(sport<<16)|dport`（=内核 `orig_tuple.ports` 的 LE 字 = 原厂条目 `w3`）与 `M3_acceptance:203`/`hit_condition_re §2.2` 一致；**本审核用原厂 CSV 独立复算：单播 IPv4_HNAPT 活跃条目 180/180 命中 `[V,V+3]`**（含 4 槽桶满桶实例）；6 条组播/广播（mDNS 224.0.0.251、SSDP 239.255.255.250）不满足该式（原厂对组播用别的 hash/类型）→ 公式对单播正确；组播 5T 若将来经 tc 绑定会 miss（记录，不属 M3f 目标）。`V` 永为 4 对齐、≤0x1fc，`(v+j)&0x1ff` 不回绕。
2. **TTL 位**：`~0x01000000u` = `AIROHA_FOE_IB1_BIND_TTL`（BIT(24)，`airoha_eth.h:556`）✓；stock `ib1=0x300000D4` bit24=0（TTL=0）✓。
3. **`data.eth`/tc-IPv4 修复**：对"tc flower 带 MAC 匹配"的 IPv4 5T 流正确（egress MAC=匹配键，AP 桥接语义成立）；对 nft flowtable（ETH mangle）无回归（mangle 后写覆盖）；对 v1/非 tc 路径无影响；仅作用于 `flow_offload_replace`。边界见 P1-3（无 MAC 匹配仍 `-EINVAL`；带 MAC 匹配的路由流 egress MAC 语义不对）。
4. **NPU 条件**：`npu_foe_commit` 唯一调用点在 `airoha_ppe_foe_commit_entry`（2672-2681），且 `&& PPE_ENTRY_SIZE == 80`；64B 下走 `-EOPNOTSUPP → commit_sram_entry`（FE 窗口），设备上 offload 命中证明该路径生效；`airoha_npu_foe_commit_entry` 自身 `entry_size != 80 → -EINVAL` 与之双保险；无其它 64B 调用者。
5. **`FLOW_CFG`**：7523 不再清 `IP6_6RD`；设备 `FLOW_CFG=06bbf7c0` ✓（bit10=1；对照旧值 0x06bbf3c0）；`TB_CFG=ef403fb4`（64B、SRAM=512、AGE/KEEPALIVE/SEARCH_MISS 与 stock 同）；`TB_BASE=83f00000` ✓。
6. **ethertype 表/L2B/L2B_ETYPE**：代码写 8 字 `0xED0..0xEEC`（`PPE_L2B_ETYPE_IDX(i,ej*2)`=0x2d0+ej*4；PPE1_BASE=0xC00 → 0xED0 ✓）与 stock 报告逐字一致；`L2B_ETYPE=0x3f003f1b` 的使能位 {0,1,3,4,8..13} 与表槽 {0:0x8100,1:0x88a8,3:0x0800,4:0x86dd,8:0xc021,9:0x8863,10:0x8021,11:0xc223,12:0xc057,13:0xc023} 一一对应；PPPoE/outer 位=0x3f00（bits 24..29 = 槽 8..13）✓；未使能的槽表值为 0 ✓。`L2B=0x001b077f`=stock ✓。**未能从设备回读（无 devmem、regs 未列）**——见 P2-4。
7. **socket.so**（`m3h-rootfs/usr/lib/ucode/socket.so`，71,456B，sha256 `13f93bd8…`，与 `out/build/socket.so`、设备文件三方一致）：NEEDED=`libgcc_s.so.1`+`libc.so`；ARM objdump：VFP/NEON **0** 条、`sdiv/udiv` **0** 条；`Tag_CPU_name "7VE"`、`Tag_DIV_use: Allowed in v7-A with integer division extension`（内核启动日志 `CPU: div instructions available` → 无 SIGILL 风险）；未定义符号 100 个：62 个 ucode 侧（`ucv_*`/`uc_vm_*`/`printbuf_*`/`sprintbuf`/`_ucv_string_get` 等，均在 `libucode.so.20261009` 的 DT_STRTAB 中：`strings` 命中 105 个 `ucv_*/uc_vm_*` 名，含 `ucv_array_get`/`uc_vm_call`/`printbuf_free`/`sprintbuf`/`ucv_string_new`）、32 个 libc 符号（`getaddrinfo`/`accept4`/`bind`/…）+ 5 个核心 libc（close/free/memchr/memset/poll，musl libc 被 strip 故 `strings` 不显，属必然存在）；`ucode` 二进制 NEEDED `libucode.so.20261009`（设备同款 164,135B）→ dlopen 时从全局作用域解析；`/lib/libgcc_s.so.1` 在 rootfs 与设备均 53,250B ✓；ucode 源 tarball `ucode-2026.12.13~fda347dd.tar.zst`（`/tmp/ucode-src`）与 rootfs 的 `libucode.so.20261009` 同源（ABI 20261009），`lib/socket.c` 编译；设备实测 `nat_start` → `full-cone`（runtime 侧）✓。`-D_GNU_SOURCE` 只影响特性宏，无风险；缺 `--no-undefined` 是 ucode 模块惯例（未解析符号在 dlopen 报错；已核全部可解析）。**缺口**：构建脚本/来源记录未随 `out/build` 交付、未 strip、未入 `build/SHA256SUMS.txt`（见 P2-10/表 P3-5）。
8. **rootfs 清洁度**：`diff -rq m3e-rootfs m3h-rootfs`（忽略悬空链接）→ 仅 `etc/sysctl.d/80-x3-ipv6.conf` 与 `usr/lib/ucode/socket.so`；普通文件 935→**937**、符号链接 222→222；无其它新增/修改/删除；`m3h/root.squashfs` == `out/build/root.squashfs`（bce7bde0…，6,092,362B）== `out` 内嵌；`RootfsB.bin` 503a8c70…（6,093,246B）与 `m3h-ipv6nat/pack`、`out/` 一致；`80-x3-ipv6.conf`/`socket.so` 权限 755（与既有 sysctl.d/ucode 模块一致）；设备上 `socket.so` sha 与 rootfs 一致、`maofan-stun` sha `b204634f…` 与 rootfs 一致。937 文件数由 audit-m3h-image 的 `unsquashfs -ll` 独立核对（本机无 unsquashfs，但源目录计数与 squashfs 哈希一致）。
9. **sysctl 取值**：`br-lan`: accept_ra=2、autoconf=1、accept_ra_defrtr=1、forwarding=1；`default.accept_ra=0`、`all.accept_ra=0`；`ip -6`：GUA `2001:db8:1:2:f211:22ff:fe33:4450/64`、`2001:db8:…:df00::/64` 路由、`default via fe80::1 dev br-lan`、ULA `fd00:db8:1::1/60` → 目标达成；单条 `accept_ra=2` 足够（autoconf/defrtr 默认 1；`accept_ra_min_lft` 默认 0）；仅机制/文档错（P2-2）。
10. **packer 确定性**：本审核在 `/tmp/audit_m3h_code_pack` 用 `x3_image_pack.py pack --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb --squashfs out/build/root.squashfs --tpl-kernel x4-re/x3_dump/mtd7.bin --tpl-rootfs x4-re/x3_dump/mtd10.bin` 重打包 → `KernelB.bin 20c224bb…`、`KernelB.pad dae3ec30…`、`RootfsB.bin 503a8c70…`、`RootfsB.pad 91739697…`、flags 同 → **6/6 与 out/ 逐字节一致**；`KernelB.bin` 的 FIT/Image 完全确定，无时间戳；M3f↔M3h KernelB 仅 HDR2 `rootfs_len` 2 字节不同（P2-6）。`x3_verify_out.py` 当前 out：PASS；五元组 `[0x453ab0,0x6d5c,0x44c9de,0xcc,0x5cf64a]` 与 `tclinux_info` 语义（FIT total / kernel@1 off / len / rootfs data off / rootfs data len=root.squashfs 长度）自洽。`RootfsB.bin` 大小 = `0x5cf9be`，`off_strings=0x5cf7bc`，`data_len=0x5cf64a`，`bytes_used=6092362`；lead 引用的 `0x5ca72e/0x5ca52c/0x5ca3ba/6071226` 是 **M3f/旧 m3h 包**的 verify 输出（已用 `--outdir m3-work/m3h/pack` 复现）→ 结论：**verify.log 陈旧，不是工具/镜像不一致**；`x3_verify_out.py` 本身未发现 bug（`total`=FIT totalsize=RootfsB.bin 长、`data_len`=squashfs 长，均正确）。
11. **`x3_flash.py`**：`check_local_images` 从实际 pad 文件计算期望 sha（不依赖 `SHA256SUMS.txt`）→ `SHA256SUMS.txt` 陈旧不影响 flash/rollback/preflight；`preflight` 校验 stock A 槽 sha、mtd 布局、设备 stock B；`flash` 写后逐分区回读比对、失败不动 flag；`rollback` 两阶段；`write-test` 偏移 39/223 在当前镜像 total（0x453bb0<0x4E0000；0x5cf9be<0x1BE0000）下安全。未发现 bug；仅 postcheck 默认值/缺 M3f/M3h 检查（P2-8）。
12. **`flows`/`regs`/`whnat` 安全**（见 §2.2）；设备 `flows` 当前 0（无 tc 规则、无转发流，符合 AP 模式）。

---

## 7. 未验证 / 局限（如实）

- 本审核**未做任何 tc/iperf/流量测试**（lead 要求；且 bind/entries/raw 会重启）：P1-2（UNBIND 重绑）、P2-1（满桶覆盖/重复条目）为代码级+原厂数据推演，需按表中验证步骤在受控环境复测（建议先修 P0-1 再测，避免误触 debugfs）。
- **路由模式自动卸载未验证**（P1-3 修正后）：按代码 nft flowtable → DSA→eth0 → `replace` 可达，且 nft 带 ETH mangle；`x3-mode router` + `flow_offloading_hw=1` 下 IPv4 NAT 是否自动命中（`flows` BND at V、irq36/CPU 下降）需按 P1-3 的测试步骤实测（audit-m3h-gaps 在测；M3c 的『有绑定无命中』是 M3f 之前，不能作反证）。
- `L2B`/`L2B_ETYPE`/`0xED0..0xEEC` 未能在设备回读（无 devmem/`/dev/mem`、regs 未列）；仅代码+stock 值一致。建议按 P2-4 加 regs 后再核。
- 两次设备重启（19:56:26 / 19:58:40 UTC）本审核未直接抓取串口 oops；机制由"结构体 80 vs 64 + 末槽地址落入 nomap + panic_on_oops=1/panic=3 + 与 M3e/实验内核对照"闭合推出，置信高；建议修后按 §2.3 验收并在可能时抓一次串口/`pstore` 确认 oops 地址为 `0x84000000` 附近（设备无 `/sys/fs/pstore`，runtime 已核）。
  - 归因（已闭合）：**19:58:40 = audit-m3h-runtime 的 `head -20 /sys/kernel/debug/ppe/entries`**；**19:56:26 = audit-m3h-gaps 的 `head -c 800 /sys/kernel/debug/ppe/bind`**（同一批还含 `cat ppe/flows | head -40`——flows 安全；bind 的第一次 seq_read 填充跑完整 show 循环到 0x7fff → panic）。两次重启都是 P0-1，无其它路径。本审核未参与（唯一含 bind 的批次在 20:00:00 且超时未执行；19:58:40 前唯一 SSH 是 `uname` 且超时）；audit-m3h-image 零设备访问（已自证）；`/tmp/kgit.diff` 19:54:36 是本审核 host-local `git diff`（sha `9bebf783…`=m3f-kernel.patch）。另：`x3_flash.py` 的 `postcheck/preflight/flash` 与仓库脚本均不读 `ppe/{entries,bind,raw}`（只在设计/验收文档里出现）→ 常规批次不可能触发，必须是蓄意 `cat/head/wc/ls` 这三个文件之一。
- 未审 M3f 之外的历史实验补丁（`patches-m3d/experiments/*`）与 `x3-mode`/MaoFan 主题本体（仅审 M3h 接线：sysctl、socket.so、stun.uc/maofan-stun）；`x3-mode` 仅核其对 br-lan/lan4 的改动（router 模式 br-lan=lan1..3/192.168.2.1，wan=lan4）与 accept_ra 的交互（P2-2 末条）。
- 未审 `x3_flash.py` 的 telnet/HTTP 细节（与本轮 M3h 变更无关）；未重跑 postcheck（会写设备/tmp 与 SSH 交互；仅读代码）。

---

## 8. 复现命令与证据索引

```bash
# 补丁/树一致性
cd m3-work/src/kernel-git && git diff > /tmp/kgit.diff && diff -q /tmp/kgit.diff ../../patches-m3d/m3f-kernel.patch   # 相同
# 结构体尺寸（本审核脚本 /tmp/foe_size_test.c，逐字段复制 airoha_eth.h 结构体）
gcc -o /tmp/foe_size_test /tmp/foe_size_test.c && /tmp/foe_size_test
#   -> sizeof airoha_foe_entry=80, words=64, data=64, ipv6=76, ipv6.en7523.l2=60, src_mac_lo=78
# 设备（只读；勿读 bind/entries/raw）
ssh -i /tmp/x3_ssh_key -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@192.168.1.13 \
  'dmesg | grep -E "FoE table|npu-binary|PPE|NPU"; cat /sys/kernel/debug/ppe/regs; cat /sys/kernel/debug/ppe/flows; \
   cat /proc/sys/net/ipv6/conf/br-lan/accept_ra; ip -6 addr show br-lan; ip -6 route; logread | grep -i sysctl'
# 设备证据摘录
#   dmesg: FoE table at 0x83e00000, 32768 entries
#   dmesg: OF: reserved mem: 0x84000000..0x843fffff (4096 KiB) nomap non-reusable npu-binary@84000000
#   dmesg: NPU fw version: v8.0.0; PPE offload setup completed successfully; EN7523 PPE0 SRAM size mismatch: wrote 7, read 6, TB_CFG=e670fffc
#   regs: GLO_CFG=00038743 FLOW_CFG=06bbf7c0 TB_CFG=ef403fb4 TB_BASE=83f00000 TB_HASH_CFG=31003001 TB_USED=0 HASH_SEED=12345678 RAM_CTRL=8001ff02
#   /proc/sys/kernel/panic_on_oops=1, panic=3
#   logread: "user.notice sysctl: net.ipv6.conf.br-lan.accept_ra = 2" 与 br-lan port1 事件同秒 [49.0s]
# 原厂槽公式独立复算（读 x3-owrt/reports/stock_foe_entries.csv）：
#   单播 IPv4_HNAPT 活跃 180/180 slot∈[V,V+3]；组播 6 条不匹配；table B 有满 4 槽组
# 重打包确定性
python3 x3-owrt/tools/x3_image_pack.py pack --image x3-owrt/out/build/Image --dtb x3-owrt/out/build/en7523-sr3101fa.dtb \
  --squashfs x3-owrt/out/build/root.squashfs --tpl-kernel x4-re/x3_dump/mtd7.bin --tpl-rootfs x4-re/x3_dump/mtd10.bin \
  --outdir /tmp/audit_m3h_code_pack   # 6/6 与 out/ 逐字节一致
python3 x3-owrt/tools/x3_verify_out.py --outdir x3-owrt/out --image x3-owrt/out/build/Image --dtb x3-owrt/out/build/en7523-sr3101fa.dtb
#   -> B five [0x453ab0,0x6d5c,0x44c9de,0xcc,0x5cf64a]; RootfsB total=0x5cf9be off_strings=0x5cf7bc data_len=0x5cf64a bytes_used=6092362; RESULT: PASS
python3 x3-owrt/tools/x3_verify_out.py --outdir m3-work/m3h/pack   # -> 0x5ca72e/0x5ca52c/0x5ca3ba/6071226（旧包；= out/verify.log 里的陈旧值）
cmp -l m3-work/m3f-900/pack/KernelB.bin m3-work/m3h-ipv6nat/pack/KernelB.bin   # 仅 2 字节（0x54/0x55 = HDR2 rootfs_len）
(cd x3-owrt/out/build && sha256sum -c SHA256SUMS.txt)   # Image/root.squashfs FAILED；缺 m3f-kernel.patch/socket.so
# socket.so
readelf -d m3h-rootfs/usr/lib/ucode/socket.so | grep NEEDED     # libgcc_s.so.1, libc.so
arm-openwrt-linux-muslgnueabi-objdump -d m3h-rootfs/usr/lib/ucode/socket.so | grep -cE '\bv[a-z0-9]+\.'   # 0
arm-openwrt-linux-muslgnueabi-objdump -d m3h-rootfs/usr/lib/ucode/socket.so | grep -cE '\b(sdiv|udiv)\b'  # 0
strings -a m3h-rootfs/usr/lib/libucode.so.20261009 | grep -E '^(ucv_array_get|uc_vm_call|sprintbuf|printbuf_free|ucv_string_new)$'
strings -a m3h-rootfs/usr/libexec/maofan-stun | head -1; arm-openwrt-linux-muslgnueabi-objdump -d .../maofan-stun | grep -cE '\bv[a-z0-9]+\.'  # 179
```

**证据文件**：`patches-m3d/m3f-kernel.patch`（309 行）、`m3-work/src/kernel-git/drivers/net/ethernet/airoha/{airoha_eth.h,airoha_eth.c,airoha_ppe.c,airoha_ppe_debugfs.c,airoha_npu.c,airoha_wed.c}`、`m3-work/src/kernel-git/net/{sched/cls_flower.c,netfilter/nf_flow_table_offload.c}`、`m3-work/src/mt76-master/npu.c`、`m3-work/m3h-rootfs/...`、`x3-owrt/out/{verify.log,pack.log,SHA256SUMS.txt,build/SHA256SUMS.txt}`、`x3-owrt/reports/{M3_acceptance.md §19-20,benchmark.md §11,stock_foe_entries.csv}`。

> 与并行审核的关系：`audit_m3h_image.md` 已报 `out/build/SHA256SUMS.txt` 陈旧（H1）、`pack.log`（H6）、`socket.so` 构建记录（H9）、未 strip（H18）、`说明/README` 清单（H27）；本报告在 §4 P2-7/P3-5/P3-7 独立复核一致，不重复展开。P0-1、P1-1..4、P2-1/2/3/4/5/6/8/9 为本报告新增（代码/机制级）。


---

## 9. 附：WIP 内核树（`e9531f87…`，2027-01-01 04:19 起）快速复核

> 说明：04:19 有人（lead）把 `m3-work/src/kernel-git` 改成 WIP：`git diff` = `e9531f87…`（4 文件，291+/67−），**尚未同步到 build_dir、未构建、未打包、未刷机**；运行 Image 仍是 M3f `b8786a1b`，`out/`/`m3f-kernel.patch` 仍是 `9bebf783…`。本节是对该 WIP 的只读复核（源码级，未编译），供决定是否构建/发布。

**WIP 已覆盖的本报告条目（源码级确认）**
- **P0-1（已修）**：`read_entry_locked()` 改为 `memset(entry,0,sizeof(*entry)); memcpy(entry, hwe, PPE_ENTRY_SIZE_SOC(eth))`（7523 只拷 64B）；`debugfs foe_show`/`raw` 对 7523 跳过 `i==0x7fff` 与 `0x200..0x3fff`（`raw` 只打印 `SOC/4`=16 word）。→ 末槽 0x7fff 不再被读，0x84000000 nomap 不再触达；`head`/`wc -l` 不再触发重启。**注意：P0-1 的根因（`struct` 80B vs 槽 64B）仍在，只是读取按 SOC 长度；`static_assert(sizeof==SOC)` 仍建议加**（否则未来再有人用 `sizeof(*entry)` 做拷贝/比较会复发）。
- **P1-4（已修）**：`PPE_ENTRY_SIZE=80` 恢复为默认，新增 `PPE_ENTRY_SIZE_EN7523=64` 与 `PPE_ENTRY_SIZE_SOC(eth)`；`hw_init`（sram_tb_size/TB_BASE）、`get_entry_locked`（步长/FE 读字数）、`commit_sram_entry`（FE 写字数）、`commit_entry`（步长/拷贝长度/npu_foe_commit 条件 `SOC==80`）、`v1_slot`、`v1_flush`、`foe_size` 全部改用 SOC。`AIROHA_FOE_ENTRY_WORDS`=20，剩余两处使用（`v1_read_entry`/v1 写回 4758/4826）都是 v1（80B）路径 → 正确。v1/7552/7581 的 80B 语义恢复。
- **P1-2（已修，源码级）**：新增 `airoha_ppe_7523_find_bound_flow()`（扫 `foe_flow[0..0x1ff]` 按 skb 5 元组+`vlan_match` 找已绑定 HNAPT 流）并在 7523 的 `insert_entry` 无 pending 命中时调用 `airoha_ppe_7523_foe_bind()` 重绑 → HIT_UNBIND 后可回原槽；仍待实机验证（空闲>60s 再续传）。
- **P2-1（已修，源码级）**：新 `airoha_ppe_7523_foe_bind()` 探测顺序 = ① `hw2[1..3]` 与原 tuple 相同（复用同 key 槽，含 UNBIND/旧条目）→ ② 首个 `state==0` → ③ 首个 `state==1(UNBIND)` → ④ 全 BIND 返回 `-ENOSPC`（不再覆盖 BIND 槽；原厂语义）；TTL 用 `AIROHA_FOE_IB1_BIND_TTL` 宏。与 §6 原厂 dump 对账一致（满桶=不添加）。
- **P2-4（已修）**：`regs` 增加 `L2B`、`L2B_ETYPE`、`ETBL0..ETBL7`（`v2_only=true`，只读 FE 寄存器）→ 修后可在设备直接核 `0x001b077f/0x3f003f1b/8 字表`。
- **P2-6（已修）**：`hw_init` TB_BASE 注释改为正确公式（hash 0x4000..0x7fff = TB_BASE+(hash−0x4000)*64；TB_BASE 指向 DDR 半区起点）。
- **P2-9（已修）**：`x3l2dbg` 打印已从树中删除（已发布 Image 仍含，重建后生效）。
- **P3-1（已修）**：`GLO_CFG` 先写 `0x00038742`（EN=0），配置完 TB_CFG/L2B/etable 后由 `airoha_fe_set(GLO_CFG, EN)` 置位 → 最终 `0x00038743`，顺序与厂商一致（etable 在 EN 前写入）。
- **P3-2（已修）**：7523 跳过 80B TB_CFG 的 rmw 与 "SRAM size mismatch" 检查，直接写 stock `0xef403fb4` → dmesg 噪声消失。
- **P1-1 部分**：7523 的 `insert_entry` 对非 `IPV4_HNAPT` 不再提交（`err=-EOPNOTSUPP`），避免 76B IPv6 条目被截断写入 64B 槽/写错槽；IPv6/3T/L2B 留在 CPU 路径。

**WIP 仍遗留 / 新建议**
1. **P1-1 残余（建议在 `flow_offload_replace` 直接拒绝）**：7523 的 IPv6/3T/DSLITE 规则仍被 `flow_offload_replace` 接受并入 `pending_flows`（`e->hash=0xffff`），之后每次 UNHIT 在 `insert_entry` 里 `find_pending` 命中→`-EOPNOTSUPP`→`goto unlock`；`flows` 仍显示 `hash=ffff BND`（误导），且 `flow_offload_stats` 对 pending 流用 `e->data.ib1`（ts=0）算 idle → `lastused = jiffies - idle*HZ` 可能很旧，nft 可能很快把该流当空闲删掉。建议：`if (airoha_is(eth, 7523) && offload_type != PPE_PKT_TYPE_IPV4_HNAPT && offload_type != PPE_PKT_TYPE_BRIDGE) return -EOPNOTSUPP;`（L2 仍保留给 L2 实验），并在文档写"IPv6/3T/L2B/DSLITE → CPU only"。
2. **`hw_to_sw_idx` 仍接受 0x200..0x3fff 与 0x7fff**（P1-1 的 laxity 未收紧）；debugfs 已跳过、非 HNAPT 不再提交，正常路径只剩 `read_entry_locked`/`foe_check_time` 的无害读；建议一并拒绝 `0x200..0x3fff`/`0x7fff`（`-ERANGE`）。
3. **`struct airoha_foe_entry` 仍 80B（含 76B `en7523` IPv6 布局）**：`read_entry_locked` 已按 SOC 长度拷贝（64B），IPv6 字段恒 0；`commit_subflow_entry` 里 7523 的 `type >= IPV6_ROUTE_3T` 分支（`hwe.ipv6.en7523.l2`）对 7523 已成死代码（只有 L2 bridge 会走 subflow）→ 可删/加注释；建议加 `static_assert(sizeof(struct airoha_foe_entry) == PPE_ENTRY_SIZE)` 防回归（当前 80==80 成立，但与 7523 槽 64 的差异靠 SOC 宏维持）。
4. **`find_bound_flow` 扫描成本**：每个非 pending 的 7523 帧（含 L2/ARP/IPv6）在 `ppe_lock` 内扫 `foe_flow[0..0x1ff]`（512 个 hlist 头，通常空）；可接受，若嫌大可先按 `e->type==FLOW_TYPE_L4` 过滤（已做）或在 `l2_flows` 命中后再做；`foe_check_time` 已按 100 ms 限流。
5. **WIP 未覆盖的本报告其它项**：P1-3（路由模式自动 offload 未测 + 文档 AP/router 口径；`data.eth` 匹配键语义注释）、P2-2（sysctl 机制/文档；hotplug 依赖）、P2-3（`maofan-stun` 仍留 rootfs）、P2-5（NPU 仍 80B `npu_ppe_init` + `NPU not attached` 措辞）、P2-7（`out/verify.log`/`pack.log`/`build/SHA256SUMS` 陈旧）、P2-8（postcheck 默认 tclinux 与 M3f/M3h 检查）、P3-4（非 HNAPT TTL；现已不提交，随 P1-1 解决）、P3-5/6/7（strip/历史包/说明清单）。
6. **发布流程**：WIP 需同步到 build_dir 对应源（`linux-*_src_kernel_git-airoha_all`）→ `make Image modules` → 更新 `m3f-kernel.patch`（或新命名 `m3h2/m3i`）与 `out/build/{Image,m3f-kernel.patch,SHA256SUMS.txt}` → 重打包（确定性，6/6 可复现）→ `x3_verify_out.py` → 更新 `out/{verify.log,pack.log,SHA256SUMS.txt,README-M3.txt,说明.txt}` → 重新刷机验收（postcheck 需带新 tclinux 五元组；建议同时加 M3h 检查）。在此之前，**已发布 M3f/M3h 镜像与 `m3f-kernel.patch` 仍是本报告 P0-1/P1-2/P1-4/P2-1/P2-4/P2-6/P2-9/P3-1/P3-2 的适用对象**；运行设备不要读 `ppe/{bind,entries,raw}`（WIP 未上机）。
