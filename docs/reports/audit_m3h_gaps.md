# M3h 之后「完整性 & 缺口」独立审核（no small problem left behind）

- 审核人：audit-m3h-gaps（独立；只读设备 + 代码/文档/产物/仓库/用户交付物阅读）
- 时间：2027-01-01 03:55–04:40（Asia/Shanghai）
- 对象：**M3h**（内核 = M3f Image `b8786a1b…`；rootfs = M3e + `80-x3-ipv6.conf` + `socket.so`）。关联：`patches-m3d/m3f-kernel.patch`、`m3-work/m3h-rootfs`、`m3-work/openwrt/build_dir/.../linux-*`（M3f 构建树）、`x3-owrt/{out,out-m3e-20261231,reports,tools}`、`leishen-x3-openwrt`（GitHub 导出）、`<archive>/` 与 `给维修师傅-雷神X3救砖`。
- 方法：读 M3f 构建树源码（`airoha_ppe.c`/`airoha_eth.c`/`airoha_ppe_debugfs.c`/`net/dsa/user.c`/`net/netfilter/*`/`mt76`）、rootfs 文件、`04:0x` 时点的设备只读状态（`/sys/kernel/debug/ppe/{flows,regs}`、`nft`、`/proc/net/nf_conntrack`、`/sys/class/net/*`、`/var/run/hostapd-*.conf`、`logread`、`/tmp/maofan-nat.json`）、`audit_m3h_code.md`/`audit_m3h_image.md`（并行审核）、用户交付目录与 git 仓库；**未写设备、未切模式、未跑 tc/iperf、未读 `ppe/{bind,entries,raw}`（P0 见下）**。
- **设备重启归因（如实）**：19:56:26 UTC 那次重启是**本审核**的只读探测触发的 —— 03:55:5x 一条 ssh 里 `cat /sys/kernel/debug/ppe/flows | head -40` 之后接 `head -c 800 /sys/kernel/debug/ppe/bind`；该命令无任何输出、ssh 挂死（job 10+ 分钟后被 kill），设备 19:59:15 重新上线；audit-m3h-runtime 的 19:58:40 重启是 `head -20 ppe/entries`。两次都是同一个 M3f 引入的 P0（G1）；**`head`/`wc` 不能规避**（seq_read 首次 fill 会跑完整 `show()` 循环，0x7fff 槽的 80B 读在吐出任何字节前就 oops）。此后未再碰这三个文件；`flows`/`regs` 安全。
- 并行审核分工：`audit_m3h_code.md` 已给内核/rootfs 代码级 P0/P1/P2（本报告**不重复逐条论证**，仅在相关处引用并补充/更正）；`audit_m3h_image.md` 已核镜像/产物。本报告的中心是：**① 900 的"自动卸载"到底能不能成、② 900 对普通用户是否可用、③ IPv6 offload、④ 其余限制的真实状态、⑤ 验收/文档/仓库/交付物的缺口**。
- **与 audit_m3h_code 的对账（04:30 后）**：对方已核实并接受本报告对 P1-3 的两条更正（DSA `ndo_setup_tc`→`TC_SETUP_FT`→conduit eth0 绑定成立；nft 路径 `data.eth` 由 MANGLE ETH 填充、无需 `ETH_ADDRS`；仅"无 MAC 匹配的 tc flower"会 `-EINVAL`），并已重写其 P1-3/§3.3；19:56:26 归因已记入其 §7。对方补的 M3c 前兆数据（`benchmark.md:96`：无 tc 模块时 routed `flows` 已有 L4 绑定）已并入本报告 §1.3；对方提示"非 V1 replace 失败静默"与"routed flow UNBIND 不重绑"已并入 §1.4 的测试方法。**并行审核最终计数**：audit_m3h_code P0×1/P1×4/P2×9/P3×7（64.5KB）；本报告 P0×1/P1×6/P2×10/P3×8。两份报告无结论冲突；本报告多出的 P1 是面向交付/文档/仓库/用户可用性的 G2/G3（路由实测待办）/G5/G6/G7。

---

## 0. 结论摘要

| 级别 | 数量 | 条目（本报告编号） |
|---|---|---|
| **P0** | 1 | G1 `ppe/{bind,entries,raw}` 在 M3h 上一读就 panic/重启（M3f 回归；本审核已复现一次；audit_m3h_code P0-1 已定位根因） |
| **P1** | 6 | G2 900 对普通用户不可用（无 helper、文档命令不可照抄、需 MAC+精确 dport、需 root SSH、仅下行/仅 IPv4/重启失效）；G3 "fw4/nft 自动卸载未验证"的文档结论已过期且**机制描述有误**（nft flowtable 实际已绑定到驱动；AP 桥接不可用是结构性的、路由模式 IPv4 NAT 很可能已能自动卸载，需实测）；G4 AP 桥接"自动 900"没有便宜方案（conntrack 看不到桥接流 → tc 守护需自带嗅探；真正解法是内核里仿 stock `hw_nat` 自动建 IPv4 5T 条目）；G5 IPv6 5T/3T/L2 硬件 offload 不可用且未声明；G6 GitHub 仓库停在 M3f（缺 M3h、缺 §19/§20、缺 900-RE 报告）且脱敏清单未覆盖新公开的**公网 IPv4 / GUA**；G7 用户交付（00 文档无 900 操作步骤、`02/【说明】这是啥.txt` 仍写"M3e/out=M3e"、03-给维修师傅说明写"M3d"、zip 未含新审核） |
| **P2** | 10 | G8 `maofan-stun` 残留（每次 NAT 探测 2×SIGILL + 一次 `udp dport 1024-65535` 宽孔加/删 + nft 抖动）；G9 802.11k 实际未下发（hostapd 配置只有 `bss_transition=1`，无 `rrm_*`）；G10 访客"隔离"名不副实（同 br-lan/同子网/同主网可达；仅 `ap_isolate`）；G11 路由模式无 IPv6 WAN（双层 NAT）——结构性；G12 `x3-mode` 帮助少 `bootcheck` 一行；G13 reports 文档索引（`reports/README.md`）停在 M3b/M2；G14 `out/` 陈旧附件（`verify.log`=M3f、`pack.log`=M3e、`build/SHA256SUMS.txt` 校验 FAIL、缺 socket.so/m3f-kernel.patch）；G15 `M3_acceptance §20` 两处事实错误（S11 应用 sysctl / "仅 FIT 时间戳不同"）；G16 900 文档命令缩写（缺 `clsact`、缺 `src_mac`/`dst_mac`、缺 `<dport>` 来源说明）；G17 IPv6 路由/转发仍 CPU 的量化与声明（与 G5 同源，验收缺口） |
| **P3** | 8 | G18 `x3l2dbg` 打印仍在正式 Image；G19 `socket.so` 无构建脚本（仅文档命令）；G20 `l2offload-daemon.sh`/`ab.sh` 是已废弃的 L2 路线且会清 clsact；G21 M3f/M3h 无独立快照（回退 M3e 即失去 900）；G22 `out/说明.txt`/`README-M3.txt` M3h 段缺数值清单、旧"M3e=当前运行"未标历史；G23 `m3-work/m3h/pack` 旧包易混；G24 `patches-m3d/maofan/SHA256SUMS.txt` 正常（无需动作，仅记录核对）；G25 `CONFIG_NF_CONNTRACK_EVENTS` 未开（影响未来 daemon 方案，非当前功能） |
| **已核实无问题/可接受** | — | IPv6 GUA + accept_ra=2 生效；`ucode-stun` 的 NAT 判定是**真 RFC5780 探测**（mapping 一致 + CHANGE-REQUEST 严格匹配；结果 `full-cone` 可信，测的是**上游/光猫** NAT）；设备名手动编辑（旁路由无 DHCP 租约，属信息缺而非 bug）；5G STA 弱信号失败（环境，非代码）；无 802.11r/EasyMesh/WDS（文档已声明）；postcheck 41/41 本身可复现（需传 `--tclinux`） |

**必须现在修（MUST）**：**G1**（P0，一读就重启，且是文档/排障的常用命令）→ 立刻在 `out/说明.txt`/`00` 文档/README 加红字禁读 + 尽快出 **M3i 内核**（结构体 64B / `memcpy(PPE_ENTRY_SIZE)` + 遍历范围收敛；或 7523 不建 bind/entries/raw）。
**必须现在改（不改镜像）**：**G2/G3/G5/G7/G13/G14/G15/G16** 的文档与交付物（一份诚实、可照抄的 900 使用说明 + "仅 IPv4 5T/仅 tc 或路由自动/仅持续大流/仅下行/重启失效/禁读 ppe bind" 的边界；路由模式 IPv4 自动卸载的验证与据此修订 M3f 限制；IPv6 offload 声明）。**建议顺手做**：G8 删 `maofan-stun`（rootfs 1 文件，可与 M3i 一起）、G12 `sed -n '2,15p'`、G9 802.11k 映射（rootfs）。**不建议现在做**：AP 桥接全自动 tc 守护（见 G4 分析；需嗅探器，收益/成本比差）、内核自动学习（G4 方案 C，M–L，属下一里程碑）、IPv6 offload（需先 RE IPv6 哈希，L）。

---

## 1. 专题：900 自动卸载（lead 问题 1）

### 1.1 驱动里到底有哪些 offload 入口（读 M3f 构建树）

- 入口只有 **tc block**：`airoha_ppe_setup_tc`（`airoha_ppe.c:6386`，仅 `TC_SETUP_BLOCK`/`TC_SETUP_FT`，留给 `eth->ppe_dev->ops.setup_tc` 的 econet 路径）；`airoha_gdm_dev_tc_setup`（`airoha_eth.c:8139`）对 `TC_SETUP_BLOCK`/`TC_SETUP_FT` 调 `airoha_dev_setup_tc_block()`（`airoha_eth.c:7905`）；`airoha_ppe_setup_tc_block()`（`airoha_ppe.c:6321`）**只接受 `FLOW_BLOCK_BINDER_TYPE_CLSACT_INGRESS`**，BIND 时 `flow_block_cb_alloc(cb=airoha_ppe_tc_block_cb/airoha_dev_setup_tc_block_cb, cb_priv=dev)`；`FLOW_BLOCK_UNBIND` 释放。**没有** `flow_indr`、没有 `ndo_setup_tc(TC_SETUP_CLSFLOWER)` 直接入口、没有 DSA/case 之外的特殊 binder。
- 每个 flow（`FLOW_CLS_REPLACE`）→ `airoha_ppe_setup_tc_block_cb()`（`airoha_ppe.c:4493`；非 V1 → `airoha_ppe_flow_offload_cmd(eth, NULL, f, NULL)`）→ `airoha_ppe_flow_offload_replace()`（`:3779`）。
- 规则解析（非 V1 / 7523 分支）：
  - 必须有 `META` + `CONTROL`（`addr_type`）+ `BASIC`；`addr_type`：`0`→BRIDGE、`IPV4_ADDRS`→`IPV4_HNAPT`、`IPV6_ADDRS`→`IPV6_ROUTE_5T`；其它 `-EOPNOTSUPP`。
  - `MANGLE`（ETH/IP4/ports）、`REDIRECT`、`CSUM`、`VLAN_PUSH`、`PPPOE_PUSH`、`PRIORITY` 可接受；**`FLOW_ACTION_MIRRED` 不认**（tc 的 `action mirred egress redirect` 在 flower offload 里是 `FLOW_ACTION_REDIRECT`，可用 —— 已由 M3f 实测证实）。
  - `data.eth`：非 V1 只在 `FLOW_DISSECTOR_KEY_ETH_ADDRS` 存在时从 match 填（m3f hunk，`:3868`）；**tc flower 只有规则含非零 MAC mask（`src_mac`/`dst_mac`）才会带该 key**（`cls_flower.c:2187` `FL_KEY_SET_IF_MASKED`）；随后 `is_valid_ether_addr(h_source/h_dest)` 是硬门（`:3984-3992`），否则 `dev_err "Invalid ether addr on flow replace"` + `-EINVAL`。→ **tc 规则必须带 MAC 匹配**；`benchmark.md §11` / `M3_acceptance §19` 的 `...` 省略了它，照抄不生效（G16）。
  - **IPv4 还强制 `PORTS` 键**（`:4055-4066`）与 `REDIRECT`（`odev`）：规则必须钉死 5 元组（含**对端每个连接随机变化的 ephemeral port**）与出口 netdev。
  - `MANGLE` 的第二轮：`IP4`→`data.v4`（`orig_tuple` 是 match，`new_tuple` 是 mangle 后）；`TCP/UDP`→端口；`ETH` 第一轮已填。`data.eth` 在 tc 路径来自**匹配键**（入口 MAC）却被 `foe_entry_prepare` 当**出口重写** MAC —— 对 AP 桥接（MAC 不变）正确，对"带 MAC 匹配的 tc 路由流"会写错出口 MAC（audit_m3h_code 已注；nft 路径有 ETH mangle 覆盖，正确）。
- 提交流程：`flow_offload_replace` → `foe_entry_prepare`（`odev` 经 `airoha_get_dsa_port()`/`dev_fill_forward_path()` 解析）→ `airoha_ppe_foe_flow_commit_entry()`（`:3651`）：非 BRIDGE 流 **只进 `pending_flows`**（`e->hash=0xffff`，`e->type=FLOW_TYPE_L4`），**不直接写硬件**。
- 真正写硬件在 CPU 收包路径：`airoha_qdma_rx_napi_poll`（LAN/switch→CPU）在 `airoha_qdma_foe_entry_is_valid(hash) && airoha_qdma_should_check_ppe_skb(eth, reason)` 时调 `airoha_ppe_check_xpon_skb()`（`airoha_eth.c:2655`）→ `airoha_ppe_foe_insert_entry()`（`:3495`）→ `find_pending_flow_by_skb()` 按 5 元组（+VLAN 路径）匹配 → 提交；**7523 的 IPv4 HNAPT 用原厂 ht0 槽** `V=4*fold7(0x34567812^ports^dip^sip)`，在 V..V+3 找 `state==0` 的槽，`sw_idx=pick`，TTL 清零，`commit_entry`（shadow + FE 窗口 index=V）；非 IPv4 HNAPT **不做 V 重算**，按 RX 上报 hash 提交（→ G5）。该路径也解释了 M3f 为什么"加规则后首帧 CPU 绑定、之后硬件转发"。
- **7523 没有硬件自动学习**：`insert_entry` 的 7523 分支只查 `pending_flows` 与 `l2_flows`；无 pending 时直接返回；`airoha_ppe_foe_flow_commit_entry` 只由 tc/nft 的 `flow_offload_replace` 调用。**"首个包自动建条目"只对已有 pending flow 生效**——即必须先有一条 tc/nft 规则。这是"普通用户 900 不可用"的根本原因。

### 1.2 设备现状核对（2027-01-01 04:0x，只读）

- `/etc/config/firewall`：`defaults.flow_offloading='1'`、`flow_offloading_hw='1'`（由 `etc/uci-defaults/99_x3_setup` 首启写入；rootfs 里的 `/etc/config/firewall` 模板没有，是 uci-defaults 加的）。
- `nft list flowtables`：`flowtable ft { hook ingress priority filter; devices = { lan1,lan2,lan3,lan4, phy0-ap0, phy0-ap0.sta*, phy1-ap0, phy1-ap0.sta* }; flags offload; counter }`；`forward` 链第一条 `meta l4proto { tcp, udp } flow add @ft`。
- 模块：`nft_flow_offload`、`nf_flow_table`、`nf_flow_table_inet` 已加载（`etc/modules.d/nft-offload`）；`CONFIG_NFT_FLOW_OFFLOAD=m`、`CONFIG_NF_FLOW_TABLE(_INET)=m` 在 M3f 内核 `.config` 中已开。
- `/proc/net/nf_conntrack`：21 条，**全部是 X3 本机/广播流**；`grep -c OFFLOAD` = 0 → 当前无 routed/forwarded 流（AP 模式正常）。
- 无 tc 残留（无 `clsact`；`lsmod` 无 `cls_flower/act_mirred/sch_ingress`）；无 `x3l2dbg` 打印。
- `dmesg`：`[136.67] NPU not attached, setting up offload → Setting up PPE offload → Waiting for NPU init on PPE 0 → Initializing PPE Hardware → Configuring PPE 0: SRAM entries 7, DRAM entries 4 → EN7523 PPE0 SRAM size mismatch: wrote 7, read 6, TB_CFG=e670fffc → Setting CPU port … → PPE offload setup completed successfully`。**这是 `airoha_ppe_setup_tc_block_cb()` 的懒初始化：只有一条 flow replace 到达驱动时才会打印（不是 fw4 bind 本身）**。logread 显示 20:00:53 有一次来自 192.168.1.15 的 ssh，4 秒后即出现该 dmesg → 是并行 actor 的一次 tc 规则或 routed-flow 测试触发，不是 nft flowtable 在 boot 时自动建流。`regs`：`offload_setup_done=1`、`TB_CFG=ef403fb4`、`TB_BASE=83f00000`、`GLO_CFG=00038743`、`FLOW_CFG=06bbf7c0`、`L2B`/`L2B_ETYPE` 不在 `regs` 输出里（P2-4 运维缺口）。
- 结论：**"fw4/nf_flow_table 未配置" 不成立**；配置、模块、flowtable、`flags offload`、forward `flow add @ft` 全在。M3f 报告的限制句（"未配置/未测"）应改写为"**已配置并绑定；AP 桥接结构性不适用；路由模式 IPv4 未实测**"。

### 1.3 nft flowtable → 驱动：到底通不通？

- `nf_flow_table_offload_setup()`（`net/netfilter/nf_flow_table_offload.c:1272`）在 `nf_flowtable_hw_offload()` 为真时，对 **flowtable 里的每个 netdev** 调 `ndo_setup_tc(dev, TC_SETUP_FT, bo)`；`bo.binder_type = FLOW_BLOCK_BINDER_TYPE_CLSACT_INGRESS`（`:1221`）——**正是驱动接受的那一种**。`nft_register_flowtable_ops()`（`nf_tables_api.c:8996`）对每个设备 `setup(BIND)`，`-EOPNOTSUPP` 被忽略、其它错误使 flowtable 创建失败。
- `lan1..lan4`：**DSA user netdev**，`dsa_user_netdev_ops.ndo_setup_tc = dsa_user_setup_tc`（`net/dsa/user.c:2619`）；`TC_SETUP_FT` → `dsa_user_setup_ft_block()`（`:1740`）→ `conduit->ndo_setup_tc(conduit, TC_SETUP_FT, type_data)`；设备上 `lan1..lan4` 的 `iflink = 2` = `eth0`（airoha GDM）→ `airoha_gdm_dev_tc_setup(eth0)` → `airoha_dev_setup_tc_block(eth0, bo)`：binder ✓、BIND 成功、`block_cb(cb=airoha_dev_setup_tc_block_cb, cb_priv=eth0)` 挂进 flowtable 的 `cb_list`（4 个 lan 口因 `flow_block_cb_lookup(cb, eth0)` 命中同一个 cb，只增引用计数）。
  - **更正 audit_m3h_code P1-3 的机制描述**："LAN 口是 DSA slave（无 `ndo_setup_tc`）→ 到不了驱动" 不成立；`net/dsa/user.c:2619,1741-1747` 明确把 `TC_SETUP_FT` 转给 conduit。实际结论仍是"LAN→WiFi 桥接流不会被 nft 卸载"，但原因是 **`flow add @ft` 只存在于 inet `forward` 链、桥接帧不经过它**，不是绑定失败。
- `phy0-ap0`/`phy1-ap0`：`mt7915.main.c:1971 .net_setup_tc = mt76_wed_net_setup_tc` → `mtk_wed_device_setup_tc(wed,…)`（`mt76/wed.c:198`）。这是 WED 的 `setup_tc`（块绑定），不是 mt76 NPU 的 `mt76_npu_net_setup_tc`（后者只被 mt7996 用；`mt76/npu.c:364`）。`phy*-ap0.sta*` 不是现存 netdev（fw4 生成的通配项；nft 端如何解析未深究，不影响结论）。WED 对 `TC_SETUP_FT` 大概率 `-EOPNOTSUPP` → 忽略。**真正把 flowtable 绑到 PPE 的是 lan1..4 的 DSA→eth0 路径**。
- `eth0` 的 `NETIF_F_HW_TC`：`airoha_eth.h:200` `AIROHA_HW_FEATURES` **含 `NETIF_F_HW_TC`**；7523 非 econet（`airoha_is_econet` = 751221/751627/7528/7580，`airoha_eth.h:1692`），走 `airoha_eth.c:8520` 的非 econet 分支 → `features |= AIROHA_HW_FEATURES` → `tc_can_offload(eth0)` **为真**（这也是 M3f 的 `tc filter … dev eth0` 能 offload 的原因；`eth0` 在 `:5682` 那个 econet-only 块之外仍拿到了 HW_TC）。DSA 用户口另有 `NETIF_F_HW_TC`（`net/dsa/user.c:2734`）。
- 每个 flow 时：`nf_flow_offload_tuple()`（`nf_flow_table_offload.c:928`）遍历 flowtable `cb_list` 里**所有** cb 调 `TC_SETUP_CLSFLOWER`；DSA/eth0 的 cb → `tc_can_offload(eth0)` ✓ → `airoha_ppe_setup_tc_block_cb(&ppe->dev, type_data)` → `replace(eth, f, NULL, NULL)`。nft 规则含：`META`、`CONTROL(addr_type)`、`BASIC(n_proto,ip_proto)`、`IP(tos)`、`IPV4_ADDRS`/`IPV6_ADDRS`、`PORTS`、`TCP`；动作：`MANGLE ETH`（`flow_offload_eth_dst/src`：offset 0/4/8，mask 0/`0xffff0000`/`0x0000ffff` → 与 `airoha_ppe_flow_mangle_eth()` 的 3 个 case 完全对得上）、`MANGLE IP4`（SNAT/DNAT）、`MANGLE ports`、`CSUM`、`REDIRECT`（`flow_offload_redirect()`：NEIGH 时 `other_tuple->iifidx`；DIRECT 时 `out.hw_ifidx`）、`PRIORITY`/`VLAN_PUSH`/`PPPOE_PUSH`（有 VLAN/PPPoE 时）。
  - 即：**nft 规则不需要 `ETH_ADDRS`** —— `data.eth` 由 `MANGLE ETH` 动作在第一个 `flow_action_for_each` 里填好（`airoha_ppe_flow_mangle_eth`），随后 `is_valid_ether_addr` 通过。audit_m3h_code 的 P1-3 也承认 mangle 分支可填充，其"只有手工 tc 才合法"的表述对 **nft 路径** 过强；对 **tc 路径**（无 MANGLE ETH）才是"必须 MAC 匹配"。
  - `odev = REDIRECT dev`：LAN→WAN 方向 → `other_tuple->iifidx` = WAN 侧 ingress = `lan4`（router 模式 `network.wan.device='lan4'`）→ `airoha_get_dsa_port(&netdev)` 转成 `eth0` + `dp->index=3` → `foe_entry_prepare` 的 DSA 分支：`pse_port=GDM1`、`NBQ=dsa_port`、`l2->etype = BIT(3)|BIT(15)`（`airoha_ppe.c:1939-1945,2050-2090,2168-2172`）→ 构造出"DSA tag + eth0"出口的 IPv4 HNAPT 条目（与 CPU 发往 lan4 的帧同形）。WAN→LAN 方向（reply）→ `other_tuple->iifidx` = LAN 侧 ingress（lan1/2/3 或 `phy1-ap0`）→ 同样可解析（lan1..3 是 DSA；WiFi 走 `dev_fill_forward_path` 的 WDMA 分支）。
  - `nft_flow_offload.c:163` `__set_bit(NF_FLOW_HW_BIDIRECTIONAL)` → **两个方向都 offload**（`nf_flow_offload_tuple` 调 `flow_offload_tuple_add` 两次）。
  - 提交：`replace` → `foe_flow_commit_entry` → `pending_flows`；下一帧走 CPU 时 `insert_entry` 按 skb 5 元组匹配（IPv4 HNAPT，`find_pending_flow_by_skb`，VLAN 路径为空/匹配）→ ht0 V 提交。**M3f 的 ht0 修复同样覆盖 routed IPv4 HNAPT**（`if (e)` 分支只看 `PPE_PKT_TYPE_IPV4_HNAPT`，不看来源是 tc 还是 nft）。
- **判定**：
  - **AP 桥接**（用户主场景）：**nf_flow_table 结构性不适用**（`flow add @ft` 仅 inet `forward`；桥接帧不走；`CONFIG_NF_CONNTRACK_BRIDGE` 未设，conntrack 也看不到桥接流）。已实测的 `fw4/nft` 绑定不会给桥接流量带来任何 offload。→ 900 仍只能靠 **tc 规则**（或 G4 的内核自动学习）。
  - **路由模式 IPv4 NAT**（`x3-mode router`；lan4=WAN、br-lan 192.168.2.0/24、masquerade）：**通路在代码上成立，且 M3f 后应能自动命中**（ht0 槽 + 双向 + DSA 出口 + MANGLE 填充）；**未实测**。M3d 时代"`flow_offloading_hw=1/0` 吞吐相同、CPU 仍 90%"是 **M3f 之前**（ethertype 表未写、ht0 未修、64B 未改）的结论，**不能当作反证**。需要一次实测来定论（见 §1.4 步骤）。
  - 若实测成立：**"路由模式 = 自动 900"**（IPv4；下行/上行都 offload；WiFi 侧经 WED/PPE、WAN 侧 lan4），代价是双层 NAT + 无 IPv6 WAN（G11）。这可能是"用户不想看 tc 也能 900"的**当前唯一切实可行**的折中；AP 桥接的自动 900 必须改内核（G4 方案 C）。
- 另：`phy*-ap0` 若 WED `setup_tc` 实际返回 0 并挂了别的 cb，也只是多一个 cb；`nf_flow_offload_tuple` 对重复 cookie 的第二个 cb 得到 `-EEXIST` 后 continue，无副作用。
- **交叉验证（audit-m3h-code 已确认并补入其 P1-3/§3.3）**：M3c 时代的 routed-mode 对照（`benchmark.md:96`；M3c 镜像**没有** tc 模块）就已出现 `flows` 的 L4 绑定（`etype=0181 … fp=3 ch=7`），只是当时 CPU 仍 ~90% —— 说明 **nft flowtable 的 routed 路径在 M3f 之前就能走到 `replace()`/pending commit**，缺的正是 ethertype 表 + ht0 槽（M3f 才补）。这把"路由模式 IPv4 自动卸载在 M3f 后很可能已可用"从"代码上成立"提升为"有 M3c 前兆数据支持"；仍缺一次 M3f/M3h 上的实测（§1.4）。
- **一个必须诚实保留的疑点**：本审核 20:00:57（`[136.67]`）那条 `NPU not attached, setting up offload` 是某条 flow replace 的懒初始化；但 audit_m3h_code 记录该时点前后 `flows=0`。**非 V1 的 replace 失败是静默的**（只有 MAC 校验有 `dev_err "Invalid ether addr"`；`airoha_ppe_vlan_path`（`:990+`，CVLAN/不支持的 VLAN 动作等 `-EOPNOTSUPP`）与 `airoha_ppe_foe_entry_prepare` 的错误对非 V1 都不打 `dev_err`）。所以 `flows=0` 不能区分"replace 在 vlan_path/odev 失败"与"flow 已老化/被并行 actor 删掉"。**§1.4 的实测必须在流量进行中采样**：`flows`（pending/BND/空）+ `/proc/net/nf_conntrack` 的 `[OFFLOAD]`/`[HW_OFFLOAD]` + `nft list flowtables`（路由模式下确认 flowtable 仍含 lan1..3 与 lan4/WAN）+ `irq36`/CPU + dmesg；并做一次 **>60s** 的测试（若 routed flow 绑定后老化成 UNBIND，`flow_offload_stats`→`flow_entry_update` 不会重绑（P1-2），会静默回落 CPU，直到流被删/重建）。

### 1.4 路由模式 IPv4 自动卸载：建议的验证（一次即可定论，约 15 分钟）

不改代码，只在 `x3-mode router --wan-admin` 临时态（现有 runbook 已验证可回退）：
1. 切路由；平板连 5G（或 2.4G）拿 192.168.2.x；主机在 lan4 侧（192.168.1.15）起 `iperf3 -s`；平板 `iperf3 -c 192.168.1.15 -R`（下行）与正向（上行）。
2. **在流量进行中**（不要只看流量结束后的快照）：`/proc/net/nf_conntrack` 找转发流并看行尾 `[OFFLOAD]`（软件 offload）与 `[HW_OFFLOAD]`（硬件成功；`flow_offload_work_add` 成功才 `set_bit(IPS_HW_OFFLOAD_BIT)`）；`/sys/kernel/debug/ppe/flows` 应出现**两条** `BND IPv4 5T`（orig+reply），`hash` 分别 = 各自 `V=4*fold7(0x34567812^ports^dip^sip)`（两个方向手算/脚本核）；`irq36` 在 iperf 期间显著下降（对照 M3e 的 6–7k/s）；吞吐稳态应升向 ~900（WED 路径上限）；`dmesg` 无 `Invalid ether addr`/oops；`nft list flowtables` 在路由模式下仍含 `lan1,lan2,lan3,lan4` 与 AP 设备（若 `x3-mode router` 把 lan4 移出 br-lan 后 fw4 的 offload devices 不含 lan4，WAN 侧入向流就不会被 offer 给驱动 —— 先确认这一条）。
3. 若失败：`flows` 只有 pending `hash=ffff` → 5 元组/VLAN 路径未中；`flows` 空且无 `[OFFLOAD]` → nft 没建流/没 offer（查 flowtable devices）；`flows` 有 `BND` 但 irq36 不降 → 槽/命中问题（对照 V 与 RX 上报 hash）。非 V1 的 `vlan_path`/`foe_entry_prepare` 失败是静默的（只有 MAC 校验打 `dev_err`），必要时临时给 `replace()` 的每个 error 返回点加 `dev_dbg`/`pr_info_ratelimited`（实验内核）再定位。
4. **>60s 测试**：绑定后停 70–90s 再续传，观察 `flows` 是否变 `UNB`/irq36 回升（7523 UNBIND 不重绑，P1-2）；这决定"路由模式自动 900"对长连接/短连接的实际体验。
5. 实测前文档不要写"自动卸载可用"；实测后按结果改写 `M3_acceptance §19` 的"限制"句与 `benchmark.md §11`、`out/说明.txt`。

### 1.5 AP 桥接的"自动 900"：可选方案逐一评估

| 方案 | 做法 | 可行性/成本 | 结论 |
|---|---|---|---|
| A. 维持手工 tc + 文档 + helper | 见 G2/G16；`x3-offload <client-ip> [--ap phy1-ap0]` 读 `ip neigh`/`iw station dump` 得 MAC、读用户给的 5 元组（或从 iperf/`ss` 输出）装规则 | 小（脚本 ~80–120 行 + 文档）；零内核风险 | **现在做**（必做） |
| B. tc 规则守护（watch conntrack） | 原设想：watch `/proc/net/nf_conntrack` 装规则 | **不成立**：桥接帧不进 conntrack（`CONFIG_NF_CONNTRACK_BRIDGE` 未设、也无 br_netfilter），`/proc/net/nf_conntrack` 里没有 192.168.1.15↔192.168.1.143 的流（已核实）；且 `CONFIG_NF_CONNTRACK_EVENTS` 未设（只能轮询）。要拿到 dport 必须自带嗅探（AF_PACKET 抓 eth0 首包 / 小 C 程序或 `tcpdump`），再装 `tc … flower src_mac/dst_mac + 5 元组 + redirect`；规则随流超时/客户端离线删除；上限 N 条；`x3-offload off` 清 clsact；开机不启（或 procd + trap 清理） | 中–大（新增二进制/工具到 rootfs + 规则生命周期 + 并发/清理/安全）；对短连接/网页无感（首包必须 CPU，且规则只能"事后"加；持续大流才有 900） | **不建议现在做**；若做，先做 A 的 `--watch` 薄版（嗅探 5 元组→装规则），明确"实验性" |
| C. 内核自动学习（仿 stock `hw_nat`） | 在 `airoha_ppe_foe_insert_entry()`（7523，LAN→CPU 帧已带 5 元组）里：无 pending 时，若 skb 是 IPv4 TCP/UDP 且目的 MAC 在 bridge FDB 上落到 WiFi netdev（`br_fdb_get`/`dev_fill_forward_path`），则用 `data.eth`（帧的 src/dst MAC）+ 5 元组 + `odev=该 WiFi netdev` 构造 `PPE_PKT_TYPE_IPV4_HNAPT` 条目，按 ht0 V 提交、记入 `flow_table`；老化/失效用现有 `flow_entry_update`；限速/容量上限（避免刷表）；只对 LAN→WLAN 下行（或双向都建） | 大（内核 300–500 行；桥 FDB/WED 出口/老化/哈希桶满桶/与 tc 规则共存）；风险中（内核稳定性；需多轮实测 + 回退） | **真正的"自动 900"解法**，但属下一个里程碑（M4/WHNAT 级工程）；本轮不做，写进 roadmap |
| D. 路由模式当"900 模式" | 若 §1.4 实测成立：文档引导"要自动 900 → `x3-mode router`"；AP 桥接保持手工 tc | 小（文档 + 已存在 `x3-mode`）；代价：双层 NAT、无 IPv6 WAN（G11）、需 `confirm` | **推荐作为"自动 900"的当前答案**（若 §1.4 通过） |
| E. nft bridge flowtable（`nf_flow_table_bridge`） | 让 fw4 在 bridge family 加 flowtable，`flow add @ft` 覆盖桥接帧 | 需：内核 `nf_flow_table_bridge` + nft 支持 + 驱动接受 BRIDGE flow（当前 `case 0` 仍要求 `ETH_ADDRS` 键，nft 无 → 要改）+ **L2 条目仍不命中**（M3e 证实；L2 hash/槽未解） | **不可行**（受 L2 路线阻塞） |

### 1.6 900 对"普通用户"的可用性审计（当前 M3h 交付）

- **没有 helper**：`x3-owrt/tools/` 只有 `x3_bench.py`（测速）、`x3_flash.py`、`x3_image_pack.py`、`x3_verify_out.py`；rootfs 里没有 `x3-offload`/`x3-tc`；`patches-m3d/l2offload-daemon.sh` 是**废弃的 L2 守护**（会 `tc qdisc del dev eth0 clsact` 并装 L2 规则，装的是不命中的 L2 流；误用会清掉现有规则）。
- **文档里的命令不可照抄**：`benchmark.md §11`（`:112`）与 `M3_acceptance §19`（`:216`）都是 `tc filter add dev eth0 ingress protocol ip pref 1 flower ... action mirred egress redirect dev phy1-ap0`，省略了：`tc qdisc add dev eth0 clsact`（必须先建 clsact）、`src_mac`/`dst_mac`（缺则 `-EINVAL`，见 §1.1）、`dst_port <dport>`（每连接随机，需从服务端/客户端 iperf 输出或 `ss` 取）、`indev eth0`/`skip_sw`（建议；`skip_sw` 让失败显式报错，否则会静默变软件过滤），以及"在 iperf 启动后 1.5–3s 加"。**唯一完整形态**在 `patches-m3d/experiments/ab.sh`（还是 L2 版）与 `offload_experiments_m3f_m3g.md §4 实验 E`（描述为 `src_mac/dst_mac + ip_proto tcp + src_ip + dst_ip + src_port 5201 + dst_port <data>`）——都不是用户文档。
- **边界未写全**：仅下行（`-R`；上行/2.4G/路由未复测）；**仅 IPv4 5T**（IPv6/3T/L2 不可 offload，G5）；仅"持续大流"（规则只能在流建立后加 → 首 ~8–10s CPU，30s 均值 809–854，稳态 940–942）；重启/`tc qdisc del` 即失效；需 root SSH；只对**单个连接**生效（多流需多条规则；`-P N` 每条一个 dport）。
- **结论**：**900 目前是"已达成并已实测"，但不是"普通用户可复现/可使用"的功能**。M3h 交付后用户能做的只有：看文档/看测速记录，或自己会 tc 且有 root SSH 时手工加规则。`00` 文档（`00-先看这里（X3大白话导航）.md`）与 `out/说明.txt`/`README-M3.txt` 只写"900 需 tc 卸载规则"，**没有一条可复制的命令**、没有 helper、没有写"只下行/只 IPv4/只持续流/重启失效"。这是 G2（P1）。

---

## 2. 专题：IPv6 offload（lead 问题 2）

- **条目布局**：7523 的 IPv6 条目 76B（`src_ip[4]`+`dest_ip[4]`+`ports`+`en7523{rsv[3],data,ib2,l2}`；`en7523.l2` 起于 offset 60、`src_mac_lo` 在 78）——`struct airoha_foe_entry` 仍是 80B（audit_m3h_code P0-1/P1-1）。`commit_entry` 只写 `PPE_ENTRY_SIZE-4=60B` + `ib1` → IPv6 条目的 DMAC/SMAC/PPPoE/vlan2（offset 64..79）**全部丢弃**。
- **槽**：ht0 V 只对 `PPE_PKT_TYPE_IPV4_HNAPT` 计算（`airoha_ppe.c:3529-3531`）；IPv6 5T / IPv4 3T / DSLITE / BRIDGE 都按 **RX 上报 hash** 提交。RX hash 不是查表槽（M3f 已证；修 ethertype 后 IPv4 帧报 0x45c1 之类，与 V 无关）。IPv6 的提交：
  - hash ∈ `0x200..0x3fff`：`hw_to_sw_idx` 接受（`:130-133` 只判 `<0x8000`）→ 只写 shadow → **硬件从不查该区域**（原厂 `getPpeEntry` 对 512≤index<0x4000 直接报错）；`flows` 显示 `BND` 但永不命中；
  - hash ∈ `0x4000..0x7fff`：写进 DDR 表（`TB_BASE+(h-0x4000)*64`），但 **IPv6 5T 的硬件查表 hash 与 IPv4 ht0 不同**（原厂 dump：活动 IPv6_5T 条目在 **SRAM 表**，1 条 state=2 @ slot 89；63 条 state=0 的陈旧 IPv6_5T 也在 SRAM 0..0x1FC）→ 槽不对，不命中；
  - hash == `0x7fff`：`airoha_qdma_foe_entry_is_valid()` 判无效 → `insert_entry` 根本不调用 → pending 永不提交。
- **`BND IPv6 5T hash=ffff` 的含义**：`e->hash=0xffff` = 仍在 `pending_flows`；`BND` 只是 `e->data.ib1` 的初值（state=2），不是硬件状态。lead 在 19:5x 前观察到该行 = 一次 routed/forwarded IPv6 流（nft `flow add @ft` 对 IPv6 TCP/UDP 也会建 offload 流）产生 pending 后**没有被 CPU 帧匹配提交**（或被 `0x7fff` 哨兵挡掉）。即使提交，也是上面三种无效槽之一。→ **IPv6 5T offload 现在既不提交也永不命中**。
- **IPv6 哈希是否可做**：原厂 `FoeHashFun` 的 IPv4 5T（ht0/ht1→SRAM 7bit fold<<2；ht2/ht3→DRAM）已 RE；**IPv6 5T 的键/公式未解**（`hit_condition_re.md`、`stock_table_slots_re.md` 均无 IPv6 公式；stock dump 只有 1 条活动 IPv6 条目，样本不足；raw/hitcond 脚本全是 IPv4/L2）。→ 修 IPv6 offload 需先补 RE（stock 侧生成 IPv6 流量再 dump，或用 `hw_nat.ko` 的 IPv6 分支做 unicorn 仿真，类似 ppe_hash_re §3 对 IPv4 的做法），再在 `insert_entry` 加 IPv6 槽计算 + 把 IPv6 条目做成 64B 布局（或明确 IPv6 不进 64B 表）。工作量 **L**、不确定。
- **影响（如实量化）**：AP 桥接 + IPv6 下行（外网 IPv6 → WiFi 客户端）是**桥接**流量（本来也不经 PPE 5T；与 IPv4 未 offload 时同一 CPU 路径）→ 与 IPv4 基线 ~400–640 同量级（未单独测 IPv6；bandwidth 上限由 CPU/WED 未 offload 路径决定）。路由模式 IPv6 转发（若有 G11 的 IPv6 WAN）同样 CPU 路径 + 可能触发 pending 泄漏（每次新 IPv6 流转发都进 `pending_flows` 直到 UNBIND 老化/流表清理——需确认清理路径；`airoha_ppe_foe_flow_remove_entry` 会 remove pending）。**不是回归**（M3e 也没有），但 **M3h 让 IPv6 地址可用之后，用户若测 IPv6 速度会看到 ~CPU 上限，而文档没写** → G5（P1：诚实声明 + 代码护栏）。
- **建议**：
  1. 文档（`M3_acceptance §19/§20`、`benchmark.md`、`out/说明.txt`、`00` 文档、README-M3）：明确"**M3f 的硬件 offload 仅 IPv4 5T（tc HNAPT 或 nft 路由 HNAPT）；IPv6 5T/3T、IPv4 3T、L2B、DSLITE 一律走 CPU**"。
  2. 代码护栏（M3i，小）：`flow_offload_replace` 在 `PPE_ENTRY_SIZE==64 && addr_type != FLOW_DISSECTOR_KEY_IPV4_ADDRS` 时直接 `-EOPNOTSUPP`（并 `NL_SET_ERR_MSG`）；`hw_to_sw_idx` 拒 `0x200..0x3fff` 与 `0x7fff`；`flows` 对 pending 打 `PENDING` 标记而不是 `BND`（避免误解）；`struct` 尺寸自洽（G1 同修）。
  3. 中期：按上面 RE 思路做 IPv6 5T（L）；在此之前路由模式若开 IPv6 WAN（G11），明说 IPv6 不 offload。

---

## 3. 其他 M3e-era 限制逐条核实（lead 问题 3）

| 项 | 现状（04:0x 实测/读码） | 真实缺口？ | 建议 |
|---|---|---|---|
| 访客隔离 `ap_isolate` | `guest_radio0/1` 默认 `disabled=1`；启用后 hostapd 会带 `ap_isolate=1`（仅同 BSS 客户端互相隔离）；**仍是 `network 'lan'` → 同 br-lan、同 192.168.1.0/24、同主网 PSK（`change-me-wifi`）、可访问主网所有设备与 X3 管理面**；主 AP 是 `ap_isolate=0` | **半真**：不是"仅配置级"（`isolate` 能下发），但"访客网络"名不副实（无独立子网/无法只放行 WAN/同口令） | 文档改叫"客户端隔离（Guest SSID）"并写清边界；若要做真访客网：独立 bridge/网络/防火墙 zone（仅放行 WAN）+ 独立 PSK（配置里已是独立 key 字段，可设不同值）——M；本次不必 |
| 802.11k/v | 设备 `/var/run/hostapd-phy0.conf`、`phy1.conf`：`bss_transition=1`、`ap_isolate=0`、`wmm_enabled=1`；**没有 `ieee80211k=`、也没有 `rrm_neighbor_report=`/`rrm_beacon_report=`**。`/etc/config/wireless` 两 AP 都有 `ieee80211k '1'` + `bss_transition '1'`。rootfs 里 `hostapd.sh:897-910` 只认 `rrm_*`（`ieee80211k=1` 时默认 rrm 两开），`ap.uc:412-419` 把 `ieee80211k` 当 `rrm_*` 的默认值；**实际 hostapd 配置无 rrm_* → 11k 未启用**；11v 的 `bss_transition=1` 已下发但无客户端实测 | **真缺口（11k 未生效）**，不是"仅配置级"那么简单 | wifi-scripts 的 UCI→hostapd 映射把 `ieee80211k` 传下去（确认本 fork 的 `mac80211.sh`/`ap.uc` 哪条路径生成 conf；目标：conf 出现 `rrm_neighbor_report=1`/`rrm_beacon_report=1` 或 `ieee80211k=1`）；rebuild rootfs + 重刷；验收：`grep -E 'rrm_|ieee80211k' /var/run/hostapd-phy*.conf`。S–M |
| 5G STA 连光猫失败（2.4G 可） | M3e 记录：光猫 5G 在 X3 处信号弱、auth 超时；本次未改配置、未复测（复测需写 wwan → 会改状态，超只读范围） | 环境因素为主；`x3-mode wwan` 无自动重试/候选/信号检查；5G STA 不可用使"中继"只能 2.4G（~241Mbps 上限） | 文档已写；可加 `x3-mode wwan` 前置扫描（`iw scan`/`iwinfo`）与失败提示；低价值 P3 |
| 路由模式 = 双层 NAT / 无 IPv6 WAN | `x3-mode router`：`wan=lan4` static 192.168.1.13/24、gw 192.168.1.1；br-lan 192.168.2.1/24 + DHCP + masq；**无 wan6/dhcpv6/PD**；`80-x3-ipv6.conf` 的 `br-lan.accept_ra=2` 在路由模式指 LAN 侧（无 RA，无害）；IPv4 双层 NAT（光猫 NAT + X3 NAT）→ 端口转发/UPnP/游戏 NAT 类型差 | **结构性限制**（文档已写） | 与"路由模式自动 900"（§1.4）绑定：若推路由模式，建议给 `wan6`（dhcpv6/relay，或 PD）与 `wan` 改 dhcp（避免静态 IP 冲突）；M；文档必须并列写"自动 900 的代价 = 双层 NAT + 暂无 IPv6 WAN" |
| 无 802.11r/EasyMesh | 镜像无 prplmesh/mesh11s；`ieee80211r` 未配置；`wpad-basic-mbedtls` 是否含 FT 未核（`state` 未验）；光猫私有 mesh 不互通 | 文档已声明；11r 可能可配（同 wpad 内 FT-PSK）但未测；EasyMesh 不做 | 11r 作为可选实验（config + 实测），P3；EasyMesh 明确不支持 |
| WDS/802.11s 未测 | 未配置未测；mt76 支持 4-addr WDS/11s 但本镜像无 11s 配置入口；`x3-mode` 无 WDS 命令 | 文档已声明 | P3 文档；不做 |
| `x3-mode` 帮助少一行 | `usr/sbin/x3-mode` 帮助用 `sed -n '2,14p'`，`bootcheck` 在第 15 行 → 实际输出确实缺该行（设备实测 `x3-mode` 尾部止于 `wwan-off`） | 真（极小） | `sed -n '2,15p'`；rootfs 1 行；可随 M3i 一起。P3 |
| zh-CN UI/控制台 | LuCI 中文 + MaoFan 主题中文已装；uhttpd 登录 admin/change-me-wifi、root 口令；`x3-mode` 中文；本审核未见乱码/缺语言包 | 基本 OK | 无需动作 |
| MaoFan NAT 判定准确性 | `stun.uc` 的 `probe_via_ucode()` 是**真 RFC5780 风格**：① socket A 发主 server 得 mapped；② 发 `OTHER-ADDRESS`（`first.other` 要求 address **且** port 都不同）比对 mapped 是否变化 → `symmetric`；③ socket B 新端口发主 server；`request(s_b, dest, change=6, match_mode=1)`：**change-IP+change-port 且要求响应源 IP 与端口都与 dest 不同** → `full-cone`；否则 `change=2`（同 IP 换端口）→ `restricted`；否则 `port-restricted`。逻辑严格（`match_mode` 三个条件正确），`full-cone` 只有在 server 真从另一 IP:port 回包时才给出；`stun6.gou.fan` 确实返回 OTHER-ADDRESS 且响应 change（设备结果 `type=full-cone`、`public_ip=203.0.113.103`、`public_port=57249/57676`、`resolved_ip=1.15.12.228`、`method=ucode-stun`）。**判定口径**：测的是"X3→上游（光猫）"路径的最外层 NAT，不是 X3 自身（AP 旁路由无 NAT）；若光猫为桥接/双层会只反映最外层；依赖 server 支持 CHANGE-REQUEST（不支持时会落到 restricted/port-restricted 或 unknown，不会误报 full-cone）。临时 nft 放行（`iifname br-lan ip daddr 192.168.1.13 udp dport sb_port accept`）是必要的（若上游是 wan zone 才需要；AP 模式 br-lan input 本就 ACCEPT，实际冗余），**不是作弊** | **不是缺陷**；需在文档/控制台口径写"上游 NAT（经光猫）/ 依赖 STUN 服务器 RFC5780" | 文档一句话；控制台可直接用"上游 NAT"名（已有） |
| `maofan-stun` 二进制仍在 rootfs | `/usr/libexec/maofan-stun` 70,180B（VFPv3/NEON，X3 无 VFP）→ `has_bin=true`；每次 `nat_start`：`binary_supports_pinhole()` 跑 `-V` → SIGILL；`run_native_stun()` 再跑一次 → SIGILL；且因 `bin_has_pinhole=false && !is_public4(wan_ip=192.168.1.13)` → **先加一条 `nft insert rule inet fw4 input iifname "br-lan" ip daddr 192.168.1.13 udp dport 1024-65535 accept`，再删**；随后才走 ucode（成功）。无 core（`RLIMIT_CORE=0`）；dmesg 无残留（本次 boot）；`logread` 无 maofan 报错；`/tmp/maofan-nat.json` 正常。**功能可用，代价**：每次探测 2 次崩溃 exec + 1 次全端口 UDP 临时放行窗口（当前 AP 配置下 br-lan input 本就 ACCEPT，故无实际暴露面；路由模式才有意义）+ nft 抖动 | 真"糙边"（P2） | **删除/改名** `/usr/libexec/maofan-stun`（如 `maofan-stun.vfp-disabled`）→ `has_bin=false` → 直接 `probe_via_ucode`，不再宽孔、不再 SIGILL；`if (!has_bin && !sock)` 不触发（socket.so 在）。rootfs 1 文件，随 M3i 一起；验收：`ubus call maofan nat_start` 后 `nft list chain inet fw4 input | grep maofan` 为空、`method=ucode-stun`、dmesg 无 trap |
| 设备名（客户端只显 MAC） | 旁路由 DHCP 在光猫，X3 无租约/hostname；`luci-rpc getHostHints` 空；主题支持"编辑"设名称/图标/接入方式（`device_save`）→ 手动可解；路由模式 X3 做 DHCP/odhcpd 会有 hostname | **信息缺，不是 bug**；手动命名可接受 | 文档已写；可提示"路由模式自动有名字" |

---

## 4. 验收/验证覆盖（lead 问题 4）

- **postcheck（`x3-owrt/tools/x3_flash.py`）**：41 项 = M3e 功能集（SSH/内核/overlay/flag sha/br-lan/LuCI 登录/uhttpd/WiFi AP/40-80MHz/hostapd ubus/wpa_supplicant/x3-mode/guest/kv 配置/PPE 寄存器若干/…）；**默认 `M2_TCLINUX` 未更新** → 不传 `--tclinux` 时 `cmdline tclinux_info B` 必 FAIL 1 项；M3h 验收传了 `0x453ab0,0x6d5c,0x44c9de,0xcc,0x5cf64a`。**41 项中没有**：M3f 的 ethertype/ht0/TB 值、M3h 的 `socket.so`、`accept_ra`、GUA、NAT/STUN、flowtable 绑定、`x3l2dbg` 存在性；`postcheck 41/41` 不能证明 M3f/M3h 的新特性。
- **证据面**：M3f/M3h 的关键验证是**手工**（`dmesg`/`regs`/`ubus maofan`/`/tmp/maofan-nat.json`/iperf），只落在报告里；重刷/换环境无自动回归。
- **建议（最小、零风险、只读）**：新增 `x3-owrt/tools/x3_postcheck_m3h.py`（或在 postcheck 里加 `--m3h` 段；**红线：绝不读 `ppe/{bind,entries,raw}`、绝不 `head`/`wc` 它们**），检查：
  1. `M3f`：`cat /sys/kernel/debug/ppe/regs` → 断言 `GLO_CFG=00038743`、`FLOW_CFG=06bbf7c0`、`TB_CFG=ef403fb4`、`TB_BASE=83f00000`、`TB_HASH_CFG=31003001`、`foe_entries=32768`、`offload_setup_done=1`（只读安全；`regs` 需先 mount debugfs，postcheck 已有）。注：`regs` 不含 `L2B/L2B_ETYPE/etable`（建议 M3i 在 `regs` 增加只读输出，audit_m3h_code P2-4）。
  2. `M3h`：`test -f /usr/lib/ucode/socket.so` + `ucode -e 'require("socket")'`（或 `sha256sum` 比对 `out/build/socket.so`）；`sysctl -n net.ipv6.conf.br-lan.accept_ra` = 2；`ip -6 addr show br-lan` 含 `scope global`（上游有 RA 时；无 RA → SKIP 并注明）；`ubus call maofan nat_start` → `/tmp/maofan-nat.json` 的 `method=ucode-stun`、`type ∈ {full-cone,restricted,port-restricted,symmetric,open}`、`public_ip` 非空（外网不可达 → SKIP）；`nft list flowtables` 含 `flags offload` 与 `phy1-ap0`；`/var/run/hostapd-phy*.conf` 有 `bss_transition=1`（11v）；`grep -c rrm_ /var/run/hostapd-phy*.conf`（当前预期 0 → G9；修后预期 2）；`dmesg | grep -c 'SRAM size mismatch'` 记录（修后应 0，G1/P2-5 修后）。
  3. `900`（需测试终端）：给一个**完整**的 checklist/脚本：`tc qdisc add dev eth0 clsact` → 用 `x3-offload <client-ip> <server-ip> <sport> <dport>` 装规则 → 断言 `tc filter show dev eth0 ingress` 有 `in_hw`、`flows` 出现 `BND IPv4 5T hash=<V>`（V 由脚本按公式算）、irq36 下降、iperf 稳态 >900；清理 `x3-offload off`（`tc qdisc del dev eth0 clsact`）。**（G2 的 helper 就落在这里）**
  4. `M3h` 回归项：`postcheck` 默认 tclinux 改为读 `out/SHA256SUMS.txt` 或环境变量（避免手传）；`x3_verify_out.py` 的 M3h 值（`out/verify.log` 重新落盘，G14）。
  5. 红线写进 README/00/说明：**"M3f/M3h 上不要 `cat`/`head`/`wc`/`grep` `/sys/kernel/debug/ppe/{bind,entries,raw}` —— 任何读取都会触发整表遍历并 panic 重启；排障只用 `flows`/`regs`/`whnat`"**（G1 的临时缓解）。

---

## 5. 文档/产物/仓库/交付物（lead 问题 5）

| 项 | 现状 | 缺口 | 修 |
|---|---|---|---|
| `x3-owrt/out/README-M3.txt` + `说明.txt` | 顶部 M3h/M3f 条目已更新（"900 需 tc 卸载规则；不加规则 CPU ~400–640；fw4/nf 未验证；仅下行"）；`说明.txt` 还保留"M3e=当前运行"等旧段未标历史；M3h 段没给 `RootfsB.bin 6,093,246`/pad hash/`root.squashfs` 6,092,362/937 文件/`Image b8786a1b`/`socket.so`/`m3f-kernel.patch` 清单；**无完整 tc 命令**；**无"禁读 ppe bind/entries/raw"**；**无 IPv6 offload 说明** | G2/G5/G16/G22 | 重写顶部两段（M3h 当前状态 + 900 使用与边界 + IPv6 声明 + 禁读红线 + M3h 产物清单）；旧段标 `【历史】` |
| `x3-owrt/out/verify.log` / `pack.log` / `build/SHA256SUMS.txt` | `verify.log`=M3f 值（02:52）；`pack.log` 最后 M3e；`build/SHA256SUMS.txt`（12-31 17:56）`Image`/`root.squashfs` 校验 FAIL，且缺 `socket.so`/`m3f-kernel.patch` | G14（audit_m3h_code P2-7 已列） | 重跑 `x3_verify_out.py` 落盘 M3h 值；追加 pack.log M3f/M3h 段；重生成 build/SHA256SUMS（含新文件）；`sha256sum -c` 全过 |
| `x3-owrt/reports/README.md`（文档索引） | mtime 12-31 01:55；仍写"当前设备=M3b"、产物=M2、审核止于 audit_5；未列 M3c–M3h、audit_m3e_*、audit_m3h_*、900 追因 6 篇、`hit_condition_re`/`stock_table_slots_re`/`stock_foe_dump_analysis` | G13（P2） | 重写索引：当前 M3h、产物清单、报告清单（M3_acceptance §19/§20、benchmark §11、flash_exec_log §12/§13、RE_X3 §13/§14、offload_experiments、hit_condition_re、stock_*、audit_m3h_*）、禁读红线 |
| GitHub `leishen-x3-openwrt` | 本地 HEAD `9efda36`（M3f 提交，2027-01-01 02:55），工作树干净；**M3h 未提交/未推送**；`docs/reports/M3_acceptance.md` 只到 §18（**连 §19 都没有**）而 README 宣称"M3f 上机/900 达成"；`benchmark.md`/`flash_exec_log.md`/`RE_X3.md` 缺 M3f/M3h 段；缺 `hit_condition_re.md`、`stock_table_slots_re.md`、`audit_m3h_*`；README 当前状态仍写 M3f、无 M3h/IPv6/NAT；`M3f_900.md` 在 | G6（P1） | 用 `x3-openwrt-release-build.py` 重新导出（先补脱敏替换，见下）→ commit（`M3h: console fixes`）→ push；若 push 仍被阻断：本地 commit + 在 README 注明"仓库快照=M3f，M3h 见工作区/zip"，并把 M3h 报告随 zip 交付；确保 repo 的 `M3_acceptance` 与工作区同步（含 §19/§20） |
| 脱敏（导出前必做） | `x3-openwrt-release-build.py` 的 REPL 覆盖了 MAC/口令/SSID/路径/serial，但**没有**：`203.0.113.103`（用户公网 IPv4）、`2001:db8:1:2:...` 与 `f211:22ff:fe33:4450`（GUA/接口标识，可关联到用户）、`stun6.gou.fan`（公共，可留）、`192.168.1.15`（主机 LAN IP，未在 REPL；`192.168.1.13` 大量出现也未替换，内网可接受）、`/tmp/maofan-nat.json` 内容 | **G6 附带的隐私 P1** | 导出前加替换：`203.0.113.103`→`203.0.113.10`；`2001:db8:1:2`→`2001:db8:1:2::`；`f211:22ff:fe33:4450`→`0:0:0:0:1`（或整串替换）；`192.168.1.15`→`192.168.1.100`；扫一遍新增文本（`grep -nE '58\.16\.|2001:db8:|f211:22ff'`）确认 0 命中 |
| 用户交付 `雷神X3-逆向与移植/00-先看这里（X3大白话导航）.md` | 顶部已更新 M3h/M3f（03:44）；但正文仍保留"当前运行=M3e/M3d"旧段、无 900 完整命令、无"仅下行/仅 IPv4/仅持续流/重启失效/需 root SSH"、无"禁读 ppe bind/entries/raw"、无"IPv6 offload 不可用"；NAT 口径未写"上游" | G7/G2（P1） | 重写 00（结构：现在是什么/能做什么/不能做什么/900 怎么用与边界/IPv6/NAT 口径/禁读红线/回退/文件索引）；旧段删或标历史 |
| `02-逆向与移植资料/【说明】这是啥.txt` | mtime 12-31 23:27；写"最终状态 = M3e、out=M3e（KernelB.pad 71409a4f…）"，**与同目录 `out/`（已 M3h：20c224bb…/91739697…）矛盾**；无 900/ M3h 说明 | G7（P2） | 更新为 M3h 口径（或删掉，只保留 `out/说明.txt` 一份，避免两份"说明"打架） |
| `03-给维修师傅的X3救砖说明/` + `给维修师傅-雷神X3救砖.zip` | 00 文件 mtime 12-31 14:13（写"B 槽 OpenWrt **M3d**（最终版）"）；其余 12-30；zip 12-31 23:29；**救砖步骤本身（flag/U-Boot/串口/编程器/备份）与 OpenWrt 版本无关，内容仍可用**；但"现在机器情况"写 M3d、未提 M3f/M3h/900，且 zip 含旧 00 | 陈旧但可用（P2） | 更新 00（写"当前 M3h；救砖步骤不变；5G 等 ~2 分钟/SSH key/口令不变"、补"900 需手工 tc、不影响救砖"）；重打 zip；SHA256SUMS 重生成 |
| `雷神X3-逆向与移植.zip` | mtime 01-01 03:45（含 M3h out/、03:44 的 M3_acceptance/flash_exec_log/RE_X3、02:53 的 benchmark/900-RE 报告）；**不含 04:05 之后的 `audit_m3h_*`、`audit_m3h_gaps.md`（本报告）**；`02/【说明】这是啥.txt` 陈旧；`02/reports/README.md` 陈旧 | 需在审核报告定稿后重打 zip（P2） | 全部报告/索引/说明更新后重打 zip + 顶层 `SHA256SUMS.txt`（当前 03:44 那份 581KB —— 核对是否含新 hash；重生成） |
| `patches-m3d/maofan/SHA256SUMS.txt` | 10 个条目（3 ipk × 1 + screen aarch64 + 6 个 stun 平台）；`maofan-stun-linux-armv7 = b204634f…` 与 rootfs 中 70,180B 一致 | **正常**（G24 无需动作） | — |
| `out/build/socket.so` 来源 | 71,456B 在 `out/build/`；构建命令只写在 `M3_acceptance §20`（ucode 2026.12.13 `lib/socket.c` + 软浮点工具链 + include）；**没有构建脚本/README**；`m3-work/m3h-ipv6nat/pack` 是 M3h 包（03:37），`m3-work/m3h/pack` 是旧包（G23） | G19（P3） | 加 `patches-m3d/socket-mod/README.md` + `build.sh`（含 ucode 源码 sha、编译命令、`sha256sum`），或至少把命令落成脚本并纳入 `out/build/` |
| `x3l2dbg` | `airoha_ppe.c:2873` `pr_info_ratelimited("x3l2dbg: subflow commit sw=%u\n")` 仍在 M3f/M3h Image（`strings out/build/Image | grep -c x3l2dbg`=1）；无 L2 规则不触发 | G18（P3；与 audit_m3h_code P2-9 同） | 删/改 `dev_dbg`；更新 "实验打印已剥离" 措辞；随 M3i |
| M3f/M3h 快照 | `out-m3e-20261231/` 是最后快照；M3f KernelB 在 `m3-work/m3f-900/pack`；M3h=`out/`；`m3-work/m3h/pack` 旧包 | G21/G23（P3） | 留 `out-m3f-…`/`out-m3h-…` 快照并在 README 标注；或删/改名 `m3-work/m3h/pack` |

---

## 6. 其它发现（lead 问题 6）

1. **`30-x3-flowtable` hotplug + `flow_offloading_hw` 的副作用**：每次 AP netdev 出现 15s 后 `firewall reload`，nft 重建 flowtable → DSA/eth0 的 `TC_SETUP_FT` BIND/UNBIND 反复；本身无 dmesg/无流量影响；但它让"nft flowtable 已绑定"成为默认状态（§1.2），也让 M3e 时代"flowtable 关/开无差异"的测试无效（当时 M3f 未修）。**无需改**，但文档别再写"未配置"。
2. **`airoha_ppe_offload_setup()` 的懒初始化与 `NPU not attached` 措辞**：`eth->npu` 在首次 flow replace 时仍为 NULL，函数名/日志误导（实际 `airoha_ppe_npu_get()` 随后拿到 NPU 并 `Waiting for NPU init`）；`hardware offload setup` 会重跑 `airoha_ppe_hw_init()`（写入所有 stock 寄存器 + 64B TB_CFG）；本次 boot 的 `SRAM size mismatch: wrote 7, read 6, TB_CFG=e670fffc` 噪声即由 `:480-527` 的 80B rmw + 读回检查引起，之后 `:544` 覆盖为 `ef403fb4`（最终正确）。建议 M3i：7523 跳过 80B rmw/检查；改日志措辞（audit_m3h_code P2-5/P3-2）。
3. **NPU 仍按 80B attach**（audit_m3h_code P2-5）：`npu_ppe_init` 发 `PPE_FUNC_SET_WAIT_HWNAT_INIT`（OpenNPU 固件按 80B/旧寄存器做 HWNAT init），host 随后用 64B 重写；当前 900 正常、未见 NPU 改写痕迹，属隐患/未验证。M3i 可考虑 7523+64B 不发 `npu_ppe_init` 或与 OpenNPU 约定 64B。
4. **`PPE_ENTRY_SIZE` 全局改 64 影响同树其它 SoC**（audit_m3h_code P1-4）：X3 只编 7523 目标，设备不受影响；as a shared driver regression 应改成 per-SoC（随内核维护）。
5. **ht0 4 槽探测语义**（audit_m3h_code P2-1）：满桶覆盖 V（可能覆盖别的流的 BIND）、UNBIND 槽不复用、不复用同 key 槽、shadow 占用可能失真；原厂满桶不添加（`FoeHashFun` 4 路满 → -1）。当前测试流量（每流独立 V、2–3 流）未见问题；多流/长时间/UNBIND 后可能出现丢 offload；随 M3i 修（按 orig_tuple 复用 → state==0 → UNBIND → 满则保留 pending 不覆盖 BIND）。
6. **7523 已绑定流 UNBIND 后不重绑**（audit_m3h_code P1-2）：`BND_AGE0=003c003c`（60s 空闲 → UNBIND），`insert_entry` 的 7523 分支只查 pending，不回 `foe_flow[]` 重绑 → **tc 规则安装后空闲 >60s 再续传会永久回落 CPU，直到删/重加规则**。这是"900 体验"的一个真实坑（iperf 连续 24–30s 未覆盖）。建议：文档提醒"空闲后 900 失效需重加规则"（短平快）+ M3i 修 re-learn（中）。
7. **`tc` 模块自动加载**：当前无 tc 模块加载；`tc qdisc add dev eth0 clsact` + `flower` + `mirred` 走内核 `request_module`（`sch_ingress`/`cls_flower`/`act_mirred` 在 `/lib/modules/6.18.64`）应自动加载（M3d 实测过 rc=0）；helper 脚本仍应显式 `modprobe` 或检查失败信息。
8. **`/proc/net/nf_conntrack` 的 `[OFFLOAD]`/`[HW_OFFLOAD]` 标志**：这是判断"自动卸载是否成功"的最省事证据（§1.4）；本审核时无转发流故未观察到。
9. **`x3-mode router` 的 `wan` static 192.168.1.13**：与 X3 AP 模式同 IP；若光猫 DHCP 池含 .13 且被别的设备占用会冲突（M3e 选择静态是为保持管理 IP）；若改 `proto=dhcp` 需重新确认 IP 变化下的回退/confirm；与 §1.4 测试相关，但本次不改。
10. **`00` 文档与 `out/说明.txt` 双份"当前状态"**：内容不同步（00 顶部 M3h 完整、`02/【说明】这是啥.txt` 还是 M3e）；建议单一事实源（`out/说明.txt` 为准，00 只做导航+链接）。
11. **隐私**：`02/【说明】这是啥.txt` 明说"含口令与密钥材料，勿外传"；zip 与目录含 root 口令/WiFi 口令/后门 key/SSH 私钥路径；仅本地交付，不要整体上传公开渠道；GitHub 导出必须走脱敏脚本 + 新增公网 IP/GUA 替换（G6）。

---

## 7. 优先级与"现在必须做什么"

**MUST（P0，立刻）**
- G1：① 所有用户/运维文档顶部加"禁读 `ppe/{bind,entries,raw}`"红字；② 出 **M3i 内核**修 P0：`static_assert(sizeof(struct airoha_foe_entry)==PPE_ENTRY_SIZE)` 把 7523 结构体做成 64B（IPv6 另定/暂不进 64B 表）；`read_entry_locked` 改 `memset+memcpy(PPE_ENTRY_SIZE)`；`hw_to_sw_idx` 拒 `0x7fff`；debugfs 7523 只遍历 `0..511`+`0x4000..0x7ffe`（或只建 `flows`/`regs`/`whnat`）；验收：`cat ppe/{bind,entries,raw}` 各 3 次 uptime 不回退、dmesg 无 oops。工作量 S–M（1 处结构体 + 4 处遍历/拷贝 + 1 次重编/刷/验收）；风险中（内核改动，但均为只读/尺寸防御，数据面不动）。

**MUST（P1，不改镜像就能做，今天）**
- G2/G16：写一份 `docs`/`out/说明.txt`/`00` 共用的 **"900 使用说明（M3f/M3h）"**：完整命令（`modprobe` 三模块 → `tc qdisc add dev eth0 clsact` → `tc filter add dev eth0 ingress protocol ip pref 1 flower indev eth0 skip_sw src_mac <serverMAC> dst_mac <clientMAC> ip_proto tcp src_ip <server> dst_ip <client> src_port <sport> dst_port <dport> action mirred egress redirect dev phy1-ap0`）+ 参数怎么取（MAC：`ip neigh`/`iw station dump`；dport：服务端 `ss`/iperf 输出）+ 边界（仅 IPv4/仅下行/仅持续流/单连接/空闲 60s 后失效需重加/重启失效/需 root SSH）+ 清理（`tc qdisc del dev eth0 clsact`）；顺带 `x3-offload` 薄脚本（G2）。
- G3：实测 §1.4（路由模式 IPv4 自动卸载）；据结果改写 M3f 限制句（"fw4/nft 未验证"→"AP 桥接不适用；路由模式 IPv4 实测结果：…"）；更正 audit_m3h_code 的 DSA 机制说明。
- G5：所有文档加"硬件 offload 仅 IPv4 5T；IPv6/3T/L2 走 CPU"。
- G13/G14/G15：reports 索引、out 陈旧附件、两处事实错误（S11→hotplug 00-sysctl；KernelB 差异是 HDR2 rootfs_len 2 字节）。
- G7：00 文档/`02/【说明】`/03 说明/zip 更新到 M3h 口径（含 900 边界、IPv6/NAT 口径、禁读红线、救砖步骤不变）；重打 zip + SHA256SUMS。
- G6：GitHub 同步 M3h（先加公网 IP/GUA 脱敏替换）；push 若仍阻断 → 本地 commit + README 标注快照=M3f。

**建议随 M3i 一起（小改，rootfs/内核各一处）**
- G8 删 `maofan-stun`；G12 `sed -n '2,15p'`；G9 802.11k 映射（wifi-scripts）；G18 删 `x3l2dbg`；G19 socket 构建脚本；G23/G21 旧包/快照整理；`regs` 增 `L2B/L2B_ETYPE/etable` 与 `TB_BASE` 语义注释；`fw4` 默认 tclinux 自动读取。
- G2 的 helper 与 §4 的 `x3_postcheck_m3h.py` 一起做（同一套断言）。

**下一里程碑（不在本轮）**
- G4 方案 C（内核自动学习 LAN→WLAN IPv4 5T，仿 stock `hw_nat`）→ 真"普通用户自动 900"；方案 B（嗅探 daemon）仅在明确需要且接受"仅持续流"时做；G5 的 IPv6 5T（先 RE IPv6 哈希）；G11 路由模式 IPv6 WAN；G10 真访客网；11r/11s（可选）。

**不建议做**
- 用 `l2offload-daemon.sh`/L2 路线（不命中、且会清 clsact）；把"已绑定"当"已生效"；把 `BND IPv6 5T hash=ffff` 当成功；在文档里继续写"900 达成"而不写边界。

---

## 8. 证据索引（关键文件/行/命令）

- 代码（M3f 构建树 `m3-work/openwrt/build_dir/target-arm_cortex-a7_musl_eabi/linux-airoha_en7523/linux-file____…_kernel_git-airoha_all/`）：
  - `drivers/net/ethernet/airoha/airoha_ppe.c`：3779（replace）、3868-3875/3984-3992（data.eth / 校验）、4055-4066（PORTS）、3911/3926-3929（redirect/type）、3495-3622（insert_entry/ht0/7523 L2）、3651-3668（commit→pending）、2648-2655（commit_entry 只 60B）、1732-2175（prepare；1940 DSA、2168-2172 etype）、6321-6380（setup_tc_block）、4493-4518（block_cb/懒初始化）、4432-4487（offload_setup）、480-527/544（80B rmw/stock 写）、2873（x3l2dbg）。
  - `drivers/net/ethernet/airoha/airoha_eth.h`：200（AIROHA_HW_FEATURES 含 HW_TC）、209（PPE_ENTRY_SIZE=64）、672-712（IPv6 76B 布局）、1692（airoha_is_econet）。
  - `drivers/net/ethernet/airoha/airoha_eth.c`：2619-2660（RX napi → check_xpon_skb）、8139-8157（gdm tc_setup）、7905-7940（dev block）、8515-8523（features）、5682-5684（econet HW_TC）。
  - `net/dsa/user.c`：1741-1747（dsa_user_setup_ft_block）、2619（.ndo_setup_tc）、2734（user HW_TC）。
  - `net/netfilter/nf_flow_table_offload.c`：928-950（遍历 cb）、983-1017（双向/加删）、1125-1140（nf_flow_offload_add）、1186-1225（block setup/binder）、1272-1294（setup 入口）、755-815（ipv4/ipv6 action）、245-350（eth mangle）、599-630（redirect）。
  - `net/netfilter/nft_flow_offload.c`：163（BIDIRECTIONAL）。
  - `net/netfilter/nf_tables_api.c`：8976/8996-9018（flowtable 设备 bind）。
  - `include/linux/netdev_features.h`（NETIF_F_HW_TC）、`include/net/pkt_cls.h:705`（tc_can_offload）、`include/net/flow_offload.h:577-581`（binder 类型）。
- 设备（04:0x 只读）：`/etc/config/firewall`（flow_offloading/hw=1）；`nft list flowtables`；`nft list ruleset`（forward `flow add @ft`）；`cat /proc/net/nf_conntrack`（21 条、0 OFFLOAD）；`dmesg`（136.67 全套 + `SRAM size mismatch`）；`/sys/kernel/debug/ppe/regs`（GLO/FLOW/TB_CFG/TB_BASE/TB_HASH_CFG/foe_entries=32768/offload_setup_done=1）；`/sys/kernel/debug/ppe/flows`（空）；`/sys/class/net/lan*/iflink=2`；`/var/run/hostapd-phy*.conf`（bss_transition=1、无 rrm/ieee80211k）；`ip -6 addr show br-lan`（GUA `2001:db8:1:2:f211:22ff:fe33:4450/64`）；`sysctl net.ipv6.conf.br-lan.accept_ra=2`；`/tmp/maofan-nat.json`（method=ucode-stun、type=full-cone、public_ip=203.0.113.103、public_port=57249）；`/tmp/maofan-nat.log`；`/root` 空；`lsmod` 无 tc 模块；`x3-mode` 输出（help 缺 bootcheck）。
- 本审核复现的 P0：19:55:5x UTC `ssh … 'cat /sys/kernel/debug/ppe/flows | head -40; head -c 800 /sys/kernel/debug/ppe/bind'` → 无输出、挂死；设备 19:56:26 UTC 重启；19:59:15 重新上线（20:06:15 时 uptime 7min）。
- 设备端日志：`logread` 20:00:53 ssh（192.168.1.15）→ 20:00:57 `[136.67] NPU not attached, setting up offload`（一次 flow replace 的懒初始化，非 boot 自动流）。
- 文档/产物：`benchmark.md:112`、`M3_acceptance.md:216,232,246,262`、`out/README-M3.txt`、`out/说明.txt`、`out/build/SHA256SUMS.txt`、`out/verify.log`、`out/pack.log`、`reports/README.md`、`patches-m3d/README.md §8-§9`、`l2offload-daemon.sh`、`m3-work/m3h-rootfs/{etc/sysctl.d/80-x3-ipv6.conf,etc/uci-defaults/99_x3_setup,etc/hotplug.d/net/30-x3-flowtable,usr/share/maofan/stun.uc,usr/sbin/x3-mode}`、`m3-work/m3f-900/pack` vs `m3-work/m3h-ipv6nat/pack`。
- 仓库：`leishen-x3-openwrt` HEAD `9efda36`（2027-01-01 02:55:44 +0800）、`git status` 0 行；`docs/reports/M3_acceptance.md` 195 行止于 §18；缺 `hit_condition_re.md`/`stock_table_slots_re.md`/`audit_m3h_*`。
- 用户交付：`<archive>/{00-先看这里（X3大白话导航）.md,02-逆向与移植资料（报告+工具+镜像）/{out,reports,【说明】这是啥.txt},03-给维修师傅的X3救砖说明,雷神X3-逆向与移植.zip,SHA256SUMS.txt}`；`<archive-repair>{,.zip}`。
- 并行审核：`reports/audit_m3h_code.md`（P0-1、P1-1..4、P2-1..9、P3-1..7）、`reports/audit_m3h_image.md`。本报告与之一致处不重复；**不同处**：① 19:56:26 重启归因（本审核）；② §1.3 的 DSA/`NETIF_F_HW_TC` 机制更正 + "nft 路由 IPv4 可能已自动生效，需实测"；③ AP 桥接 daemon 的 conntrack 不可用结论与内核自动学习方案；④ IPv6 哈希未 RE 的说明；⑤ 文档/仓库/交付/脱敏缺口。

---

### 附：本报告未做/做不了的事（诚实边界）

- 未做路由模式实测（只读约束；§1.4 是待办清单，不是结论）；未重跑 900 iperf（需平板/改状态）；未测 IPv6 吞吐；未测 802.11k/v 客户端行为；未读 `ppe/{bind,entries,raw}`（P0 红线）；未验证 GitHub push（只核本地 git 状态）；未读 `03-给维修师傅` 的全部 12 个文件（只读 00 与目录清单；救砖步骤本身未逐字审）。
- 本报告写于 2027-01-01 04:40 前；期间 `audit_m3h_*` 仍在并行更新，若其结论与本报告冲突，以代码/设备实测为准并回填本报告。
