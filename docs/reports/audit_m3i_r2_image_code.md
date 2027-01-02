# M3i 第二轮独立审核（镜像/内核/rootfs/实机/口径）—— 2027-01-01 05:1x–05:3x（UTC 21:1x–21:3x）

**审核对象**：M3i（当前 B 槽运行；`out/` = M3i；`m3i-kernel.patch`；`m3i-rootfs`）。
**审核人**：`audit-m3i-image-code`（第二轮独立子代理；不参与 M3i 修复）。
**约束执行**：仅主机只读 + 路由器只读 SSH；**未刷写、未重启、未切模式**；唯一对设备的写入 = 临时 tc clsact/flower 规则（3 次，均 `tc filter del` + `tc qdisc del` + `rmmod` 清理并回读 0/0/0；见 §5）；未改任何交付物（只新增本报告）。
**结论**：**GO**（内核代码 / out+pack / rootfs / 设备状态 / 口径 —— 全部 GO；无 P0、无 P1；P2×2（1 新 1 遗留）、P3×12，均不阻塞，建议下一里程碑处理）。

| 区域 | 结论 | 要点 |
|---|---|---|
| 内核代码（M3i delta） | **GO** | P0 修复正确且实机反复验证；P1-2 重绑 + 状态恢复**独立复现**；P1-1 护栏/ P1-4 per-SoC 正确；无新 P0/P1；P2×2、P3 若干 |
| out/ + 打包 | **GO** | 6 文件 sha 与声明一致；独立 repack 6/6 复现；FIT 解包 = Image/dtb/rootfs；five/HDR2/RootfsB 值正确；两份 SHA256SUMS 全过；快照 M3e/f/h 全 PASS；P3：`out/build.log` 陈旧、`pack.log` M3e 段数字错 |
| rootfs | **GO** | 相对 M3h 精确 3 处变更（删 maofan-stun / strip socket.so / +90-x3-ipv6）；937 个普通文件；设备侧 NAT 走 `ucode-stun` 成功、无 SIGILL |
| 设备状态 | **GO** | 25 分钟 uptime 全程单调（未重启）；#29 与 Image 一致；regs 全=声明/stock 值；`bind/entries/raw` 空闲+有流各读多次安全；postcheck **41/41**；IPv6 GUA+默认路由；NAT full-cone；/root 空；tc/模块已清 |
| 声明/文档口径 | **GO（附微修）** | 核心声明全部核实；P3：640 行→实为 647 行、P1-1 措辞（LRO 例外）、0x7fff 注释、平板未回 2.4G、M3i#1 产物无存证、NPU 80B 遗留未写入交付 README/§21 |

---

## 1. 主机侧：产物 / 打包 / 补丁溯源（全部通过）

### 1.1 out/ 与 out/build/（sha256 实测，与声明逐字节一致）

```
KernelB.bin  4,540,000  f97b31e9dadddb427a9cd74e74ffa7b9b39b108d6d06604b26d7889614922f4d  (0x454660)
KernelB.pad  5,242,880  14b90cc320889f04f4076418b12bddf42296a43f25da7a807bb3f7fe0aef3600
RootfsB.bin  6,057,390  2e763327d1c92bc0414b37c16f3ea815c1ad960dd09440e955ea7847043c0a40  (0x5c6dae)
RootfsB.pad 29,360,128  c4d388805f86765868b9cf00f6a9517e4aedba9bac9cde60724eeba491104d4b
flag-B.bin        512  c5f38437e03669cd5a9840e6b646747c64b1cb4cd4da6259c62258c4e493847d
flag-A.bin        512  250e4347b5fa7a7bc13aee74303f2a05e41f185598d8a4c1a8bd70c712e9a8ba
```
- `cd out && sha256sum -c SHA256SUMS.txt` → **6/6 OK**。
- `cd out/build && sha256sum -c SHA256SUMS.txt` → **19/19 OK**（列目录 20 项，唯一未列的是 SHA256SUMS.txt 自身；无缺项、无多余）。
- `Image ad0e5264…`（14,778,880B）== 构建树 `arch/arm/boot/Image` sha（**一致**）；`en7523-sr3101fa.dtb 6640028f…` == 模板/声明。
- `out/build/kernel.config` == 构建树 `.config`（`7aa8eddc…`，122,125B）；`# CONFIG_VFP is not set`（第 562 行）→ 与 M3f/M3h 一致（VFP 路线确实无效，M3g 结论不变）。
- 设备 `/proc/version`：`6.18.64 (root@nas) … #29 SMP Wed Dec 30 16:00:57 2026`。说明：日期部分是**固定值**（构建树 `include/generated/utsversion.h` 即 `#29 SMP Wed Dec 30 16:00:57 2026`；M3e=#3、M3f/M3h=#26、M3i=#29，日期都相同）；`#29` 与 out/build/Image 完全一致，且设备同时具备 M3i 独有特征（regs 有 L2B/ETBL、entries 不再 panic、0x18 以 state=2 提交）→ 运行内核即 M3i Image，不是 M3h(#26)/M3e(#3)。

### 1.2 独立重打包（不使用任何现成 pack 产物）→ 6/6 复现

```
python3 x3-owrt/tools/x3_image_pack.py pack \
  --image x3-owrt/out/build/Image --dtb x3-owrt/out/build/en7523-sr3101fa.dtb \
  --squashfs m3-work/m3i/root.squashfs \
  --tpl-kernel x4-re/x3_dump/mtd7.bin --tpl-rootfs x4-re/x3_dump/mtd10.bin --outdir /tmp/repack-m3i
→ KernelB f97b31e9 / pad 14b90cc3 / RootfsB 2e763327 / pad c4d38880 / flags c5f38437, 250e4347
→ 与 out/ 六文件逐一 sha 相等（MATCH ×6）；与 m3-work/m3i-fix/pack 也 ×6 相等
```
`m3-work/m3i/root.squashfs` sha `d8cb525f…`（6,056,506B）== `out/build/root.squashfs`。

### 1.3 FIT/负载内容（比“解包后 sha 相等”更严格：解压 kernel@1 再比）

- `KernelB.pad`：FIT total `0x454560`、HDR2 total `0x454660`；kernel@1 = lzma-alone（4,510,863B）→ 解压 = **Image ad0e5264（14,778,880B，逐字节相等）**；fdt@1 = 27,631B = dtb `6640028f`（相等）。
- `RootfsB.pad`：FIT total `0x5c6dae`、off_strings `0x5c6bac`、data_off `0xcc`、data_len `0x5c6a3a`；data 段 sha = `d8cb525f…` == m3i/root.squashfs。
- `tclinux_info B five = [0x454560, 0x6d5c, 0x44d48f, 0xcc, 0x5c6a3a]`：`0x454560`=FIT total、`0x6d5c`=kernel@1 data 偏移、`0x44d48f`=lzma 长度、`0xcc`=rootfs data 偏移、`0x5c6a3a`=rootfs data 长度（6,056,506）。**与设备 cmdline 的 M3i 五元组逐字符一致**。
- `tools/x3_verify_out.py --outdir out --image … --dtb …` → **RESULT: PASS**（本人复跑，输出见上，与 `out/verify.log` 一致；verify.log mtime 05:09）。

### 1.4 快照

`out-m3e-20261231/`、`out-m3f-20270101/`、`out-m3h-20270101/`：`sha256sum -c SHA256SUMS.txt` 均 OK；`x3_verify_out.py` 各自 PASS，five 分别为 M3e `[0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba]`、M3f `[0x453ab0,…,0x5ca3ba]`、M3h `[0x453ab0,…,0x5cf64a]`；与各自 README.txt / pack.log 追加段一致（M3f KernelB f19a0d13、M3h 20c224bb、M3e 970cf0e2 均核对）。M3f/M3h 快照 README 均带“debugfs 回归，M3i 已修，勿在 M3f/M3h 读 ppe/bind|entries|raw”警示 ✓。

### 1.5 补丁溯源（最严格方式：blob 哈希 + `git apply --check`）

- `m3i-kernel.patch`（`patches-m3d/`、`out/build/` 同一文件 `59a7cff7…`，647 行 / 24,591B）。
- 旧侧 index blob 前缀 == `m3-work/src/kernel-git` HEAD（`90c10c1b`）四个文件：`6cd996dda/ a2bf5161e/ 89b4611e1/ 6d1fca376` ✓；新侧前缀 == 当前工作树 blob：`125fa33d9/ bf24a6a35/ 79f688a9f/ 2c7c940ea` ✓。
- `GIT_INDEX_FILE=/tmp/idx_check git read-tree HEAD; git apply --check --cached m3i-kernel.patch` → **PASSED**。
- `git -C kernel-git diff | sha256sum` = `59a7cff7…` == patch sha（逐字节）；`git status --short` 仅 4 个 M（无其他修改/未跟踪污染）。
- `m3f-kernel.patch` 也能干净应用到同一 baseline（`patch -p1 --dry-run` OK）。
- 构建树 4 个源文件 sha == kernel-git 工作树（**逐字节一致**）；构建树 Image == out/build/Image。
- 与 M3f 的 delta（`diff -ru` 应用 m3f 后的树 vs 应用 m3i 后的树，488 行 diff，仅 `airoha_eth.h` / `airoha_ppe.c` / `airoha_ppe_debugfs.c` 3 文件；`airoha_eth.c` 无变化）与 lead 列的 ①–⑨ **逐项吻合**；补充确认：**L2 subflow 的 `memcpy(&hwe,&e->data)` 修正在 M3f 已在**（不属 M3i delta），M3i 只是删了 `x3l2dbg` 并重构 7523 分支。

---

## 2. M3i 内核 delta 代码审查（逐项 + 对 lead 提出的每个疑点）

M3i delta 清单（与 m3f 树对比实测）：
1. `airoha_eth.h`：`PPE_ENTRY_SIZE` 恢复 80 + `PPE_ENTRY_SIZE_EN7523=64` + `PPE_ENTRY_SIZE_SOC(eth)`（`AIROHA_FOE_ENTRY_WORDS` 恢复 20）。
2. `hw_init`/`get_entry_locked`/`read_entry_locked`/`commit_sram_entry`/`commit_entry`/`v1_slot`/`v1_flush`/`init` 全部改运行时尺寸；`npu_foe_commit` 条件 `SOC==80`；`read_entry_locked` 改 `memset(80)+memcpy(64)`。
3. `hw_init`：7523 跳过 80B TB_CFG rmw + 读回检查；`GLO_CFG` 先写 `0x38742`（EN=0）后由既有 `airoha_fe_set(EN)` 置位；TB_BASE 注释改 `TB_BASE+(hash-0x4000)*64`。
4. 新增 `airoha_ppe_7523_foe_bind()` / `airoha_ppe_7523_find_bound_flow()`；`insert_entry` 7523 分支重构（HNAPT 护栏、pending→bind、未命中→找已绑定流重绑、再 L2B）。
5. 删 `x3l2dbg`。
6. debugfs：`entries`/`raw` 跳过 `0x7fff` 与 `0x200..0x3fff`；`raw` 按 `SOC/4` 字打印；`regs` 新增 `L2B/L2B_ETYPE/ETBL0..7`（`v2_only=true`）。

### 2.1 P0 修复（正确；实机验证）

- `read_entry_locked` 现在 `memset(entry,0,80); memcpy(entry,hwe,64)`；`get_entry_locked` 对 SRAM 槽只写 16 字（`SOC/4`）；`commit_sram_entry` 只写 16 字；`commit_entry` 只拷 `64-4=60B`；`v1_slot`/`v1_flush`/`init` 均按 `SOC` 尺寸。**逐一排查了所有 `ppe->foe` 访问**（grep 全量 + 人工核）：无第二处“从 64B 槽读/写 80B”。`struct airoha_foe_entry` 仍是 80B，仅作为栈/flow 对象载体；`encode_entry` 的 `*dst=*entry` 是 80B 栈拷贝。
- shadow 布局核对：`foe_dma=0x83e00000`（设备 regs），2MB = 0x83e00000..0x84000000；`TB_BASE=foe+0x4000*64=0x83f00000` ✓（设备读回 83f00000）；hash 0x7fff 槽 = `foe+0x1fffc0..0x200000`（**完全在分配内**；M3f 的 80B 读越界 16B 才跨入 `npu-binary@84000000`）。因此修复后即使读 0x7fff 也安全，debugfs 的 0x7fff 跳过属双保险（见 R2-P3-3）。
- 设备实测：`bind`/`entries`/`raw` 在**空闲**（0 行）与**有流**（0x18 BND）两种状态各读 ≥3 次，`/proc/uptime` 单调（910→1556s），`dmesg` 无 `Unable to handle/oops/panic/data abort`。P0 关闭 ✓。

### 2.2 重绑路径（P1-2；**独立复现**，见 §5）

控制流（`insert_entry`，全程持 `ppe_lock`）：
```
read_entry_locked(sw_idx) → state==BIND? return
7523:
  e = find_pending_flow_by_skb(); if (e) { HNAPT? bind():-EOPNOTSUPP; if (e) goto unlock; }
  e = find_bound_flow(); if (e) { bind(); goto unlock; }
  L2 bridge 查找/提交; goto unlock
```
- **`e->hash == 0xffff` 流**：`find_bound_flow` 扫 `foe_flow[0..0x1ff]`，不跳过 hash=0xffff。这是必要的：`foe_flow_entry_update()` 在 `!compare_entry()` 时只把 `e->hash=0xffff` 而**不摘链**（7523 走不到 7552 的“重入 pending”分支），此类流仍挂在 `foe_flow[i]` 上，只能被 find_bound_flow 找回。找回后 `bind()` 里 `e->hash != pick` 时 `hlist_del_init(&e->list)`（从 `foe_flow[i]` 摘）→ `hlist_add_head(&e->list,&foe_flow[pick])` → `e->hash=pick`。**每个 flow 对象任意时刻只挂一条链**（`pending_flows` 或 `foe_flow[hash]`；L2/L2-subflow 走 `l2_flows`，不进 0..0x1ff 扫描；`__fl` 无双重添加风险）。
- **pending 流不在 foe_flow**：`foe_flow_commit_entry` 对 7523 一律 `hlist_add_head(&e->list,&ppe->pending_flows)` 且 `e->hash=0xffff`；`bind()` 成功后才 del+add 到 `foe_flow[pick]`。故 find_bound_flow 不会与 pending 重复命中同一对象。
- **状态恢复**（M3i#1 的回归点）：`bind()` 无条件 `&=~STATE; |=BIND; &=~TTL` 后再 `vlan_prepare` + `commit_entry`。我在设备上构造了该前置条件并验证：老化后 `tc filter show`（`FLOW_CLS_STATS`→`flow_entry_update`）把 `hwe.ib1=0x000005c9`（state=INV）抄进 `e->data.ib1`（`flows` 显示 `INV ib1=000005c9`），随后再打流 → commit 出 `entries 00018 BND ib1=200005ec`（state=2、TTL=0），稳态 941–942Mbps。**状态恢复路径实测通过**（若漏恢复，commit 会写 state=0、永不命中、回落 CPU；见 §5 run r4）。
- **TTL**：`AIROHA_FOE_IB1_BIND_TTL=BIT(24)`；bind 清 bit24，设备 raw `0x200005ec`：bit24=0、state=2、type=0 ✓ 与 stock `0x300000D4` 的 bit24=0 一致（stock 的 state 位是 3=FIN，M3i 用 2=BND；实测 state=2 命中 941–942，故 7523 上 state=2 可用）。
- **-ENOSPC/失败**：`err` 被忽略、流留 pending（或原链），每帧重试（受 `foe_check_time` HZ/10 节流）；无丢包/错误计数（P3，round1 建议过计数器，未做——记录）。

### 2.3 ht0 槽探测（same-key 字节序：静态 + 设备实证；阴影陈旧：R2-P2-1）

- 公式独立复算：`ports=(sport<<16)|dport`、`src_ip/dest_ip` 取 BE 字；`fold7(0x34567812^ports^dip^sip)`：对声明元组（`192.168.1.15:5201 → 192.168.1.143:40000`）我算出 `r8=0x2007e4d2, f=6, V=0x18` ✓ 与设备 `hash=0018`、slot `0x18` 一致。
- **same-key 比较对象正确**：`struct airoha_foe_ipv4` 布局 = `ib1`(w0) + `orig_tuple{src_ip,dest_ip,ports}`(w1..w3) + `ib2`(w4) + `new_tuple`(w5..w7)…；`airoha_foe_entry.words[1..3]` 与 `e->data.words[1..3]` 是同一 union 同一偏移。commit 用 `memcpy(&hwe->words[1], &encoded.words[1], 60)` 且 `encoded=*e->data` → 写入槽的 w1..w3 与 `e->data.words[1..3]` 恒等（除非硬件老化改 key）。设备 raw 实测（两次绑定期间）：`00018: 200005ec c0a8010f c0a8018f 14519c40 00000261 c0a8010f c0a8018f 14519c40 …` —— w1..w3 正是 `192.168.1.15 / 192.168.1.143 / (5201<<16|40000)`；老化到 state=0 后 key 字仍保留（`000005c9 c0a8010f c0a8018f 14519c40 …`）→ **same-key 复用可行**；即使硬件清 key，退化到 free/unbind 选择也能落到同组槽（本次 V=0x18 是组内第 0 槽，故 run 里“落 0x18”本身不能单独证明 same-key；但 raw 的 w1..w3 直接证明比较语义正确）。
- 优先级：same-key → 第一个 free → 第一个 UNBIND → 否则 `-ENOSPC`（不覆盖 BIND）。与 stock“first free / 同 key”一致，UNBIND 复用是额外放宽（round1 建议），只在无 free 槽时发生；覆写的是 UNBIND（硬件已判过期的条目），受害流仍在 `foe_flow[slot]`、被 find_bound_flow 找回后可在别的槽重绑（`e->hash!=pick` 的 hlist 迁移已验证逻辑）→ 不会永久丢流（除非组也满）。
- **R2-P2-1（新，P2）**：占用判定取自 **shadow**，而硬件老化只改 SRAM、不改 shadow；shadow 仅在该 sw_idx 被 `read_entry_locked`（insert_entry 的 RX 上报 hash、debugfs raw/entries/bind、`flow_entry_update` 的 stats 查询）或 commit 时刷新。后果：**同组 4 个槽的 shadow 全是陈旧 BIND** 时，新流（V 同组）会 `-ENOSPC` 并一直留 CPU（直到某次读取刷新这些槽/重启）；另外本可复用的 UNBIND 槽可能被陈旧 BIND 掩盖。方向是保守的（**不会**覆盖任何活跃 BIND：shadow=BIND⇏硬件 BIND 只会更保守；shadow=UNBIND/INV 也不会撞上硬件 BIND——硬件无自动 BIND 学习，驱动 commit 先写 shadow；commit 失败时 shadow 反而更“新”），无数据损坏。触发条件：同一桶 4 条流且全部空闲老化 + 第 5 条新流撞同桶（128 桶 × 4 槽；家庭场景 60 条并发流时出现满桶概率约 2 成、再叠加“4 条全老化且第 5 条撞入”才触发，概率低）。修法：探测前对 4 个候选槽各做一次 `read_entry_locked(ppe, s2, &tmp)`（或直接读 FE 窗口）后再取 state/key（每次 bind 多 3 次窗口读，可接受）；顺带加 `-ENOSPC` 计数。

### 2.4 P1-1 护栏（控制流判断）

- 7523 pending 流：仅 `PPE_PKT_TYPE_IPV4_HNAPT` 调 `bind()`；其余 `err=-EOPNOTSUPP`、**不 commit**、流留 `pending_flows`（`e` 非空）→ `if (e) goto unlock`。
- **`goto unlock` 确实跳过 L2 桥接路径**：`if (e) goto unlock;` 在 `if (airoha_is(7523)) { find_bound…; L2B…; }` 之前。评价：与 M3f 旧行为一致（M3f 也是 `if (e || !is7552) goto unlock`），即“一帧只提交一条流（先 L4 pending/重绑，后 L2B）”。对纯 L2 tc 规则（无 L4 pending），`e==NULL` → 仍走 L2B；对同时存在 L4 pending 与同 MAC 对 L2B 规则的极少数场景，L4 帧会一直优先而 L2B 子流只能由无 L4 pending 的帧触发——而 EN7523 L2B 本身不命中（M3e 结论）、不在声明功能内，故**非缺陷**，仅记录。
- IPv6/3T/DSLITE pending 流每次被 find_pending 命中后 `-EOPNOTSUPP` 并 goto unlock：保持 CPU、不写条目 ✓。
- **P3（R2-P3-5）**：`airoha_ppe_check_lro()`（`check_skb` 之前、`eth.c:2585`，LRO 在 7523 有效：`airoha_shared_irq()` 对 7523 为 false、LRO 队列 11–14、`airoha_dev_lro_enable` 在 dev up + `NETIF_F_GRO_HW` 时开）**没有** HNAPT 护栏：它按 skb 构造 `IPv4_HNAPT` 或 `IPv6_ROUTE_5T` 条目并 `commit_entry(..., sw_idx=RX 上报 hash)`。IPv6 条目 76B→只写 60B（`data/ib2` 在 52..59B 内，`l2` MAC 64..79B 被截断），但该条目是 **CPU 交付条目**（`ib2` 指向 CDM1/2、PSE 端口=CPU），不是 offload 绑定；它在 M3f 已存在、是 LRO 聚合的设计。因此文档“只对 IPv4 5T 提交 / 不再把 76B IPv6 条目截断进 64B 槽”应改为“**offload 绑定**只对 IPv4 5T；LRO 的 CPU 交付条目仍会写 IPv6（64B 截断，仅用 data/ib2）”。

### 2.5 per-SoC 转换

- 全量 grep：`PPE_ENTRY_SIZE` 裸用只剩 `airoha_eth.h` 宏定义与 `AIROHA_FOE_ENTRY_WORDS`（=20）在 v1 路径（`v1_read_entry`、`v1_commit_entry`）；`AIROHA_FOE_ENTRY_WORDS` 两处（4765/4833）确实只在 v1 代码。7523 的 stride/FE 字数/foe_size/TB_BASE/npu 门控均为运行时 64/80 ✓。
- **R2-P3-1**：`airoha_ppe_flush_sram_entries()` 的**非 v1 分支**仍是
  `struct airoha_foe_entry *hwe = ppe->foe; … memset(&hwe[i], 0, sizeof(*hwe));`（80B 步长）→ 对 64B 槽是“按 80B 步长清零前 512 项”。核对：`i∈[0,512)` 覆盖 `[0,40960)` 连续区间 ⇒ 真实槽 `[0,32768)` 被全部清零，`commit_sram_entry(i)` 读 `foe+i*64` 得 0，**恰好仍正确**；多清 8KB 落在 gap（0x200..0x27f），无越界（2MB 分配内）。当前该非 v1 分支在 7523 **无可达调用者**（7 个调用点全在 v1 路径/whnat-v1），故为潜在缺陷（谁将来在非 v1 路径调用就会踩；建议改成 `ppo->foe + i*SOC` / `PPE_ENTRY_SIZE_SOC`）。
- npu 门控 `PPE_ENTRY_SIZE_SOC(eth)==80` 正确：`airoha_npu_foe_commit_entry` 本身 `entry_size != 80 → -EINVAL`，7523 永不再进 NPU 提交，走 FE 窗口 `commit_sram_entry`（16 字）✓。

### 2.6 `hw_to_sw_idx` 仍接受 0x200..0x3fff / 0x7fff（判断：无害）

- 0x7fff：所有 RX 入口都经 `airoha_qdma_foe_entry_is_valid()`（`hash != EN7523_AIROHA_RXD4_FOE_ENTRY_INVALID=0x7fff`）过滤后再调 `check_skb`/`check_lro`；whnat 路径两处也显式 `hash != INVALID`。**insert_entry/check_lro 永远不会收到 0x7fff**。
- gap（0x200..0x3fff）：`hw_to_sw_idx` 会接受，但 (a) 硬件 hash 域只有 SRAM 0..0x1ff 与 DDR 0x4000..0x7fff（htype 0 vs 1/2/3 的映射；实测上报 hash 0x5195/0x4185/0x45c1 均 ≥0x4000），gap 不会被上报；(b) 即便上报，`read_entry_locked(sw_idx)` 读的是 shadow gap（`sw_idx*64 < 1MB`，分配内、零初始化，`dmam_alloc_coherent` 零页），state=0，不触发 BIND 早退；`foe_check_time[sw_idx]` 数组 0x8000 项，合法；(c) 7523 的 L4 提交只在 pick∈[0,0x1ff]，gap 不会被写（L2 subflow 只在“上报 hash”处写，硬件不报 gap）。
- 结论：**当前无害**；建议（R2-P3-2）收紧为“`hw_idx<0x200 || (hw_idx>=0x4000 && hw_idx<0x7fff)`”，避免对不可达槽做 FE 读/节流表记账，并防将来误用。
- `state==BIND` 早退被 gap 陈旧项误触？gap 恒零（无写路径；`flush_sram_entries` 即便被调也是清零），故不会。

### 2.7 GLO_CFG 使能顺序（正确；残留陈旧注释 R2-P3-4）

- 7523 分支：`airoha_fe_wr(GLO_CFG, 0x00038742)`（EN=0，`PPE_GLO_CFG_EN_MASK=BIT(0)`）→ 写 FLOW_CFG/IP_PROTO_CHK/IP_PROT/TB_CFG/TB_HASH_CFG/KA/MIRROR/L2B/L2B_ETYPE/ETBL×8/MTU×8（**全部是写，无读依赖 EN**）→ 循环尾 `else { if(!7523) clear IP6_6RD; airoha_fe_set(GLO_CFG, EN); }` → 读改写为 `0x38743`。设备读回 `GLO_CFG=00038743` ✓。
- **R2-P3-4**：`hw_init` 7523 段仍留两处与 64B 矛盾的注释：“the 7523 support for 64 and 80 bytes, **current use 80 bytes** for ppe” 与 “The SDK uses **80-byte** FoE entries on EN7523. The stock register dump below has TB_ENTRY_SIZE cleared, **so restore that bit**…”（该 `fe_set` 已删）。建议改为“64B（stock）；TB_ENTRY_SIZE=0”，避免后人误改回 80B。

### 2.8 debugfs（skip / raw nwords / regs）

- `entries`/`raw` 对 7523 跳过 `i==0x7fff` 与 `0x200<=i<0x4000`：真实槽 = 0..0x1ff（SRAM，经 FE 窗口刷新 shadow）+ 0x4000..0x7ffb（DDR，shadow 即 DMA 表）；gap 硬件不寻址；`raw` 只打印非零槽、按 `SOC/4=16` 字打印（旧版按 20 字会读 80B 栈结构里的零/垃圾；现在 16 字 ✓）。
- **R2-P3-3**：`0x7fff is the invalid sentinel` 的说法不准确：0x7fff 是 **RX hash 的无效哨兵**（`EN7523_AIROHA_RXD4_FOE_ENTRY_INVALID`），不是“表槽无效”——它是 DDR 表最后一个合法槽（`foe+0x1fffc0..0x200000`）。修复后读它已安全（64B 拷贝在分配内）。当前驱动不会把任何条目放 0x7fff（L4 pick≤0x1fc；L2 subflow 只由合法上报 hash 触发，0x7fff 不上报），所以跳过只影响“假设有人/硬件在 0x7fff 留条目”的可见性。建议改注释，或直接去掉 0x7fff 跳过（保留 gap 跳过）。
- `regs` 新增项实测（设备）：`L2B=001b077f L2B_ETYPE=3f003f1b ETBL0..7=88a88100 08000000 000086dd 00000000 8863c021 c2238021 c023c057 00000000` = 声明/stock ✓；`GLO_CFG=00038743 FLOW_CFG=06bbf7c0 TB_CFG=ef403fb4 TB_BASE=83f00000` ✓；`BIND_RATE=001e001e KEEPALIVE=01010001 UNBIND_AGE=0001001e BND_AGE0=003c003c BND_AGE1=0001003c HASH_SEED=12345678 TB_HASH_CFG=31003001` 与期望一致；`BIND_LIMIT0/1=0`（7523 不写，NPU 的 0xFA0 未落地——见 §2.9）。
- `v2_only` 语义=“v1 跳过”，对 7523 正常打印；对 v1 SoC 不改变输出 ✓。

### 2.9 NPU 80B 语义（P2-5 遗留，非 M3i 引入；交付文档未声明）

- 代码事实：`offload_setup` 先 `npu_ppe_init()`（`PPE_FUNC_SET_WAIT_HWNAT_INIT`, `PPE_TYPE_L2B_IPV4_IPV6`）→ `wait_for_npu_init` → 再 `airoha_ppe_hw_init()`。OpenNPU 源（`m3-work/src/OpenNPU/src/services/ppe.c`）：`hwnat_set_wait_init()` 内同步调 `tunnel_init()`，会写 PPE0_CTRL(GLO_CFG)、TB/hash/age/keepalive/BIND_LIMIT/MISC/GDM parse 等大量寄存器（按它自己的格式，非 64B 语义）；随后 host `hw_init` 用 stock 值整体覆盖 GLO_CFG(0x38743)/FLOW_CFG/TB_CFG(0xef403fb4)/TB_BASE/L2B/ETBL/BND_AGE/UNBIND_AGE/KEEPALIVE/BIND_RATE 等（设备回读即 host 值）；`BIND_LIMIT0/1` host 不写、设备为 0（NPU 的 0xFA0/0x10000 未落地：可能该分支未执行或已被覆盖；无论如何最终值=host 写入）。`npu_rx=0`，NPU 只承担 WED TX；`npu_foe_commit` 已对 64B 关死；本次全程未见 NPU 侧改写 FOE（`entries` 只有驱动写的 0x18；`dmesg` 无异常）。
- 评价：属**遗留风险**（round1 P2-5“未改，风险记录”），M3i 未引入新问题、也未观察到实害；但交付文档（`out/README-M3.txt` 限制、`M3_acceptance §21`“仍未做/如实声明”、`RE_X3 §15`）**都没写这一条**（只有 `audit_m3h_round1_summary.md` 提了）。建议：二选一——(a) 按 round1 建议对 7523+64B 跳过 `npu_ppe_init/wait_for_npu_init`（保留 NPU attach 供 WED）；或 (b) 至少在 README/§21 限制里写明“NPU 固件仍以 80B/HWNAT_INIT 语义初始化，host 事后覆盖 PPE 寄存器；未观察到 NPU 侧改写 FOE”。

---

## 3. rootfs 核对（GO）

- `diff -rq m3h-rootfs m3i-rootfs`：**仅 3 处**——删 `/usr/libexec/maofan-stun`；`usr/lib/ucode/socket.so` 变化；新增 `etc/hotplug.d/iface/90-x3-ipv6`（stderr 里的 `etc/TZ`、`sbin/insmod` 等是两边都有的悬空/绝对符号链接，非差异）。
- 文件计数：`m3i-rootfs` **937** 个普通文件（+222 符号链接 +137 目录）→ 与“937 文件”一致；m3h 也是 937。
- `socket.so`：71,456→**61,128B**，sha `f3ec0efc…`（== `out/build/socket.so` == 设备 `/usr/lib/ucode/socket.so`）；`file`: stripped；`readelf -S` 无 `.symtab/.strtab/.debug_*`；`strings` 无 `/tmp/m3`/`build_dir`/`musl` 构建路径（0 命中）。设备侧 NAT 探测 `method=ucode-stun` 成功 → 该模块可加载可用（见 §4）。
- `80-x3-ipv6.conf`（427B，755，`br-lan accept_ra=2`）+ `90-x3-ipv6`（475B，755；`[ "$INTERFACE" = "lan" ]` → `sysctl -e -w br-lan.accept_ra=2` 兜底）。设备实际生效路径：`logread` 有 `user.notice sysctl: net.ipv6.conf.br-lan.accept_ra = 2`（来自 `hotplug.d/net/00-sysctl`）；iface 兜底脚本存在、未在本次触发 `ifup lan`（不制造断网风险），仅静态核对（逻辑正确：INTERFACE=lan、br-lan 存在时写）。
- `maofan-stun` 引用：`stun.uc` 仍定义 `STUN_BIN='/usr/libexec/maofan-stun'`，但 `has_bin = fs.access(...)` 为 false → 走 `probe_via_ucode`（`!has_bin && !sock` 才 die；sock 已就绪）；`dashboard.js`/`maofan-upgrade.sh` 里的字符串只是提示/升级路径，无功能依赖。设备 `logread` 无 `maofan-stun|SIGILL|illegal instruction|nat_start` 行；`/tmp/maofan-nat.json` = `type: full-cone, public_ip: 203.0.113.103, method: ucode-stun`（745B，mtime 21:05 UTC ≈ 05:05 +08，M3i 启动后）→ P2-3 修复实机生效 ✓。
- 残留扫描：`/root` 空、`/tmp` 空、`/www` 仅 `cgi-bin/index.html/luci-static`、无 `_wifi*/_bench*/_wtest*/*.log/*.rej`；`authorized_keys` 1 行 600；`modules.conf` 仍 `wed_enable=1 npu_rx=0`；`/etc/config/maofan` 正常。无测试残留 ✓。

---

## 4. 设备状态核对（GO；全程只读 + 临时 tc，未重启/未切模式/未刷写）

`uname -a` / `/proc/version`：#29（M3i Image，见 §1.1）；cmdline `root=/dev/mtdblock9 bootflag=1`，`tclinux_info` 末五元组 = `0x454560,0x6d5c,0x44d48f,0xcc,0x5c6a3a` ✓。uptime 全程单调：910.4 → 925.6 → 980.6 → 1025.5 → 1041.2 → 1055.5 → 1077.6 → 1089.9 → 1099.4 → 1122.1 → 1152.6 → 1388.3 → 1548.9 → 1556.7（**零重启**）。

- **dmesg**（`grep -icE 'SRAM size mismatch|x3l2dbg|Unable to handle|oops|panic|Call trace|data abort|BUG:'` = **0**）：`FoE table at 0x83e00000, 32768 entries`；`NPU fw version: v8.0.0`；`PPE offload setup completed successfully`；无 `SRAM size mismatch`（P3-2 修复生效）、无 `x3l2dbg`（P2-9 生效）。仅多出 3 条无害 `Mirror/redirect action on`（M3i 验收 1 条 + 本次 2 次 tc 规则；info 级）。
- **regs**（`/sys/kernel/debug/ppe/regs`）：逐项见 §2.8；另 `flows=0 offload_setup_done=1 foe_dma=0x83e00000 foe_entries=32768 sram_entries_per_ppe=512`，`TB_USED=0`。
- **`bind`/`entries`/`raw`**：空闲（entries/bind 0 行、raw 仅 0x18 残 Invalid 条目）；有流时（见 §5）`entries`/`bind` 出现 `00018 BND IPv4 5T`；每次读前后 uptime 单调、dmesg 干净。**P0 修复在“空闲 + 有流 + 老化 + 重绑”全阶段安全** ✓。
- **IPv6**：`br-lan accept_ra=2`、`forwarding=1`、`accept_ra_defrtr=1`；GUA `2001:db8:1:2:f211:22ff:fe33:4450/64`（dynamic）+ ULA；`ip -6 route show default` = `default via fe80::1 dev br-lan metric 1024` ✓。
- **NAT**：`/tmp/maofan-nat.json`：`type=full-cone`、`public_ip=203.0.113.103`、`public_port=56561`、`method=ucode-stun`、`server=stun6.gou.fan` ✓（未触发 `nat_start`；boot 时产物）。
- **rootfs 设备侧**：`/usr/libexec/maofan-stun` 不存在；`socket.so 61128 f3ec0efc…`；`80-x3-ipv6.conf`/`90-x3-ipv6` 存在（755）；`/etc/hotplug.d/iface` 3 个脚本；`hotplug.d/net/00-sysctl` 在。
- **清理**：`/root` 0 项；`tc qdisc` 无 clsact、`tc filter` 0 行；`lsmod` 无 `cls_flower/act_mirred/sch_ingress`；`flows=0`、`entries` 0 行；`raw` 0x18 为 state=0 残 Invalid 条目（与到访前状态同类，仅时间戳更新）。
- **postcheck**（`--mode openwrt --tclinux 0x454560,0x6d5c,0x44d48f,0xcc,0x5c6a3a`）：清理后跑两次，均 **POSTCHECK PASS (41/41)**（`/tmp/postcheck_m3i.log`、`/tmp/postcheck_m3i_final.log`）；含 cmdline/tclinux、overlay jffs2、LuCI 登录、NPU/WED/PPE/thermal/cpufreq/iperf3/WiFi 40+160MHz/11k-v/guest/x3-mode 等全部 PASS。
- 未触发/未改变：未调用 `ubus call maofan nat_start`、未 `ifup`、未切 `x3-mode`、未刷写/重启。平板未切网（见 R2-P3-10）。

---

## 5. 独立功能验证：ht0 绑定 / 老化 / 重绑 / 状态恢复（本轮新增实机证据）

环境：平板 `02:aa:bb:cc:dd:ee`（5G `phy1-ap0`，RSSI −25dBm，IP 192.168.1.143；**审计开始时已在 5G**，我未改其连接）；主机 `192.168.1.15`（`enp4s0` MAC `02:11:22:33:44:55`，iperf3 -s 已在跑：`iperf3 -s -D` pid 565273）。X3 上 `tc` 规则（与 benchmark §11 同形，dport=40000；加规则时 `in_hw in_hw_count 1`）：

```
insmod act_mirred/cls_flower/sch_ingress; tc qdisc add dev eth0 clsact
tc filter add dev eth0 ingress protocol ip pref 1 flower indev eth0 skip_sw \
  src_mac 02:11:22:33:44:55 dst_mac 02:aa:bb:cc:dd:ee ip_proto tcp \
  src_ip 192.168.1.15 dst_ip 192.168.1.143 src_port 5201 dst_port 40000 \
  action mirred egress redirect dev phy1-ap0
```
平板：`adb -s TABLET-SERIAL shell 'iperf3 -c 192.168.1.15 -t N -P 1 -R -i 2 --cport 40000'`。

| 轮 | 条件 | 2s 窗（Mbps） | 均值/稳态 | 设备证据 |
|---|---|---|---|---|
| r1 | 16s，启动后 2.5s 加规则（首次绑定） | 554 538 720 808 854 871 842 760 | 745/743；峰值 871 | 6.5s：`flows hash=0018 BND IPv4 5T`；`entries 00018 BND ib1=200003d2`；raw w1..w3=`c0a8010f c0a8018f 14519c40`；uptime 980.6 |
| 老化 | 空闲 | — | — | ~67s：raw `200083d9`（仍 BND，硬件已置 bit15 KEEPALIVE）；**~89s：`entries` 空、raw `000083d9`（state=INV，key 保留）、`flows` 仍 `hash=0018 BND`** |
| r2 | 24s，同 5 元组（规则仍在）= **老化后重绑** | 830 939 942 941 940 942 942 832 873 941 942 941 | 918/917；稳态 **939–942** | 2.5s：`flows hash=0018 BND ib1=2000843d`；`entries 00018 BND ib1=20000440`；11.5s：`entries 00018 BND ib1=20000449`；uptime 1089.9→1099.4 |
| r3 | 规则先装，10s（绑定+稳态） | 848 941 941 941 940 | 924/922 | `flows hash=0018 BND ib1=200005bf`；`entries 00018 BND ib1=200005c7` |
| 状态注入 | r3 后空闲至 aged；执行 `tc filter show dev eth0 ingress`（触发 `FLOW_CLS_STATS`→`flow_entry_update`） | — | — | raw `000005c9`；**`flows` → `INV ib1=000005c9`（e->data.ib1 缓存 state=0，正是 M3i#1 漏恢复 BIND 的前置条件）** |
| r4 | 16s，同 5 元组（规则仍在）= **从缓存 INV 状态重绑** | 850 942 941 942 941 942 941 941 | 931/930；稳态 941–942 | 2.5s：`flows hash=0018 BND ib1=200005ea`；**`entries 00018 BND ib1=200005ec`（state=2, TTL=0）**；raw w1..w3 不变；uptime 1518.5 |

结论：① V=0x18 与独立 fold7 复算一致；② 绑定槽 w1..w3 == 5 元组（same-key 比较的字节序/偏移正确）；③ 老化（state 0，key 保留）后重绑成功、稳态 941–942Mbps；④ **缓存 ib1=INV 时仍能恢复 BIND 并命中**（M3i#1 回归点已修）；⑤ 全程 `bind/entries/raw` 安全、无重启。
**吞吐口径说明**：我这边 r1（首次绑定、16s）只到 871 峰值/745 均值，r2–r4 稳态 939–942（均值 918–931）；同一时段 5G 上还有另 2 台 STA、主机上有其它审核/负载，r1 后半段（14–16s 760）与 r2 中段（832/873）有波动，故 **900 稳态可复现**，但具体均值受环境影响；不能据此说 M3i 吞吐回归。`Retr`：r1=3212，r2–r4=0（r1 的慢爬坡与重传相符，与绑定后硬件转发无矛盾——绑定在 6s 前已完成）。
清理：`tc filter del`（rc=0）→ `tc qdisc del`（rc=0）→ `rmmod`（cls_flower/act_mirred 首次 rc=255 为瞬时引用，重试 rc=0）→ 回读 `clsact=0 / filter=0 / tcmods=0`、`flows=0`、`entries` 0 行；`/root` 空；postcheck 41/41。

---

## 6. 文档/口径核对

已核对并一致：`out/README-M3.txt`、`out/说明.txt`（**“当前运行 = M3i”各只 1 处（第 1 行）**；M3h/M3f/M3e/M3d/M3c/M2 段均标“历史”）、`M3_acceptance.md §21`（含 §19/§20 数字更正：三轮末 3 窗 942/941/942、941/940/941、942/942/938；M3e 404–570）、`flash_exec_log.md §14`、`RE_X3.md §15`、`patches-m3d/README.md §10`、`reports/README.md`（索引/当前状态=M3i）、快照 README、`out/verify.log`、`out/pack.log` 追加段（M3f/M3h/M3i 的 Image/KernelB/RootfsB/five 全对）。
`M3_acceptance §21` 的 run3/run4 2s 窗、均值与 `raw/_m3i_run3.txt`（15 窗，均值 802.07）、`_m3i_run4.txt`（12 窗，均值 932.25→iperf 汇总 933）、`_m3i_run1.txt`（14s 末窗 911）逐项核对一致；README 的“末 3 窗 930/944/941”= run3 实际末 3 窗 ✓；run4 末 3 窗 941/941/941 ✓。

**不一致/需修（均为 P3，见 §7）**：
1. “`m3i-kernel.patch` … 640 行”：实际 **647 行**（README-M3 第 1 行、说明第 1/11 行、M3_acceptance §21 产物、patches README §10）。
2. P1-1 措辞（“只对 IPv4 5T 提交 / 不再把 76B IPv6 条目截断进 64B 槽”）：LRO 路径仍提交 IPv6_5T（CPU 交付、64B 截断）→ 应限定“offload 绑定”。
3. `pack.log` M3e 段：`RootfsB.bin 6,071,694B` / `RootfsB total 0x5ca3ba` / `off_strings 0x5ca35e` —— 实际 M3e `RootfsB.bin 6,072,110`（0x5ca72e）、off_strings `0x5ca52c`（快照 `sha256sum -c` 与 verify PASS；README/§16 的 M3e 值是 6,072,110/0x5ca72e ✓）。历史段，但与快照/README 冲突。
4. `out/build.log`：是 **M3f** 的构建日志（`EXIT=0 2027-01-01T02:43:52`，Image b8786a1b/#26），随 M3i out/ 保留、未在 SHA 列表；易误读为 M3i 构建日志。（`out/` 里 `ffblock.bin/zeroblock.bin/test.txt` 为更早遗留，非产物。）
5. `m3-work/m3i/pack` 与“M3i#1”：`m3i/pack` 实际是 **900 实验期的旧 m3i 包**（KernelB `62feb4c8…`、RootfsB `c6818b02…`=M3e、five `[0x4549c0,0x6d5c,0x44d8ed,0xcc,0x5ca3ba]`），与当前 `m3i/root.squashfs`（d8cb525f=M3i 里程碑）不配套；`flash_exec_log §14` 的 M3i#1 值（Image `4cfef489…`、KernelB `b7927784…`、five `0x453558,…`）在磁盘上**无对应产物**（全盘 grep 仅命中该文档）。建议给 `m3i/pack` 加 `README-STALE.txt` 或改名，并在 §14 标注“中间产物未留存”。
6. `M3_acceptance §21` 设备状态“平板回 2.4G”：实际平板 `02:aa:bb:cc:dd:ee` 一直在 **5G `phy1-ap0`**（`connected time` 774s@21:21:58 → 自 21:09 UTC=05:09 +08 起；审计期间未改；2.4G 上的两台是别的 STA）。不影响功能，但状态描述与事实不符。
7. `raw/` 只有 iperf 日志：M3i 宣称的 `entries 00018 BND`/`flows hash=0018` 在 `raw/` 无落盘（仅 §21 正文）；本轮已补独立捕获（本报告 §5），建议后续把 debugfs 输出落盘 `raw/`。
8. NPU 80B 遗留未写入交付 README/§21/RE_X3 §15（见 §2.9）。
9. `README-M3`/`说明` 未提 `#N`/`#29` 与固定构建日期，读 `/proc/version` 时容易以为内核是“Dec 30 构建”；建议在 §21 加一句（`#29`=M3i；#3=M3e、#26=M3f/M3h；日期固定）。

---

## 7. 发现清单（id / 级别 / 证据 / 修复）

**P0：无。P1：无。**

### P2
| id | 级别 | 位置 | 发现 | 证据 | 修复 |
|---|---|---|---|---|---|
| R2-P2-1 | P2（新，非阻塞） | `airoha_ppe.c:3537-3560` `airoha_ppe_7523_foe_bind` | 4 槽占用/同 key 判定取自 **shadow**；硬件老化只改 SRAM，shadow 只在被读取时刷新 → 同桶 4 条流若全部老化（shadow 仍 BIND），新流撞同桶会 `-ENOSPC` 并永久 CPU；本可复用的 UNBIND 槽也可能被判占用。保守（不覆盖活跃 BIND、无损坏），概率低 | 代码：`hw2 = ppe->foe + s2*64`；老化设备实证：raw 由 `200083d9`（BND）→`000083d9`（INV），而 shadow 仅在本轮 debugfs/stats 读取后才同步；M3i 文档 P2-1 本身确认“占用真值取自 shadow” | 探测前对 4 个候选 `s2` 调 `airoha_ppe_foe_read_entry_locked(ppe, s2, &tmp)` 后取 state/key（或直接读 FE 窗口）；`-ENOSPC` 加计数器/日志 |
| R2-P2-2 | P2（遗留 P2-5，非 M3i 引入） | `airoha_npu.c:564-582,628-640`；`airoha_ppe.c:4575-4601`；OpenNPU `src/services/ppe.c:569,760-771` | NPU 仍按 80B/旧语义跑 `HWNAT_INIT`（`tunnel_init` 写 PPE 寄存器），host `hw_init` 事后覆盖；`npu_foe_commit` 已对 64B 关闭；未观察到 NPU 改写 FOE，但**交付文档未声明**（仅 round1 汇总提过） | 代码/源码如上；设备 regs 最终值=host stock、`BIND_LIMIT=0`、dmesg 无异常、entries 仅驱动写入 | (a) 7523+64B 跳过 `npu_ppe_init/wait_for_npu_init`（保留 attach 供 WED）；或 (b) 写入 README/说明/§21“限制/仍未做” |

### P3
| id | 位置 | 发现 | 证据 | 修复 |
|---|---|---|---|---|
| R2-P3-1 | `airoha_ppe.c:4473-4481` `flush_sram_entries` | 非 v1 循环仍 `struct airoha_foe_entry *hwe=ppe->foe; memset(&hwe[i],0,sizeof(*hwe))`（80B 步长）；7523 上不可达、恰好仍清对前 512 槽（多清 8KB gap、无越界） | 代码；调用点 7 处全在 v1/whnat-v1 | 改 `(u8*)ppe->foe + i*PPE_ENTRY_SIZE_SOC(eth)`、`memset(...,SOC)` |
| R2-P3-2 | `airoha_ppe.c:116-137` `hw_to_sw_idx` | 仍接受 0x200..0x3fff 与 0x7fff（round1 P1-1 建议未做）；因 `is_valid` 门 + 零 shadow + 无写路径而无害 | 代码；设备：report hash 均 ≥0x4000/或 0..0x1ff；0x7fff 被 `foe_entry_is_valid` 拦 | 收紧为 `hw<0x200 || (0x4000<=hw<0x7fff)` |
| R2-P3-3 | `airoha_ppe_debugfs.c:211-215,303-306` | 注释称 0x7fff 是“invalid sentinel/表槽无效”不准确（是 RX hash 哨兵；它是合法末槽，且 64B 修复后读取已安全；当前无放置路径故跳过仅影响可见性） | 代码；`EN7523_AIROHA_RXD4_FOE_ENTRY_INVALID=0x7fff`；shadow 计算 `0x7fff*64=0x1fffc0` 在 2MB 内 | 改注释；可去 0x7fff 跳过（保 gap 跳过） |
| R2-P3-4 | `airoha_ppe.c:474-478,546-549` | `hw_init` 7523 段两处陈旧注释（“current use 80 bytes”、“restore that bit”），与 64B/未置位矛盾 | 代码 vs `TB_CFG=0xef403fb4`（bit3=0）/设备 regs | 改注释为“64B（stock，TB_ENTRY_SIZE=0）” |
| R2-P3-5 | `airoha_ppe.c:3352-3462` LRO | `airoha_ppe_check_lro` 无 HNAPT 护栏，7523 上会为 IPv6 提交 64B 截断的 CPU 交付条目（非 offload；M3f 已有）；文档“只对 IPv4 5T 提交/不再截断 IPv6”过宽 | 代码（`type = family==IPv4 ? HNAPT : IPV6_5T`；`commit_entry` 只写 60B）；LRO 队列对 7523 有效 | 文档限定“offload 绑定仅 IPv4 5T；LRO CPU 交付条目另外”；如不接受可对 7523 LRO 的 IPv6 直接 return |
| R2-P3-6 | 4 处文档 | `m3i-kernel.patch` 行数“640 行” vs 实际 647 行 | `wc -l` | 改 647（或“~650”） |
| R2-P3-7 | `m3-work/m3i/pack`、`flash_exec_log §14` | `m3i/pack` 是 900 实验期旧包（KernelB 62feb4c8/RootfsB M3e c6818b02/five 0x4549c0…），与 `m3i/root.squashfs`（M3i）不配套；§14 的 M3i#1 产物（4cfef489/b7927784/0x453558）无存证 | verify 两个目录；全盘 grep | 加 `README-STALE.txt`/改名；§14 标“未留存” |
| R2-P3-8 | `out/pack.log` M3e 段 | RootfsB 6,071,694/总 0x5ca3ba/off_strings 0x5ca35e 错（实际 6,072,110/0x5ca72e/0x5ca52c） | out-m3e 快照 verify/SHA | 改正或标“已作废，以快照/§16 为准” |
| R2-P3-9 | `out/build.log` | 是 M3f 构建日志（`02:43:52`，Image b8786a1b/#26）留在 M3i out/；不属产物、不在 SHA | 文件头尾；mtime 02:52 | 移到 `out-m3f-20270101/` 或重命名/删除 |
| R2-P3-10 | `M3_acceptance §21` | “平板回 2.4G”不实：平板始终在 5G `phy1-ap0`（自 05:09 起） | `iw dev phy1-ap0 station dump`（02:aa… connected 774s@21:21:58）；2.4G 上为 02:88../02:99.. | 改“平板留在 5G” |
| R2-P3-11 | `raw/` | M3i 的 `entries/flows/raw` 设备证据未落盘（只有 iperf 日志）；本轮补证见 §5 | `ls reports/raw` | 后续把 debugfs 输出入 `raw/` |
| R2-P3-12 | `M3_acceptance §21`/README | 未记录 kernel 版本号规则（#3/#26/#29，日期固定 Dec 30 16:00:57）与 M3i=#29；易误判“内核是 Dec 30 构建” | `/proc/version`、`utsversion.h`、三快照 Image 解压 | 加一句说明 |

---

## 8. 逐区域裁决

| 区域 | 裁决 | 依据 |
|---|---|---|
| **内核代码（M3i patch）** | **GO** | P0 修复正确+实机反复验证；P1-2 重绑/状态恢复**独立复现**（含缓存 INV 的关键场景）；P1-1/P1-4 逻辑正确；无新 P0/P1；仅 R2-P2-1（保守、低概率）与 P3 若干 |
| **out/ 与打包** | **GO** | sha 全对；独立 repack 6/6；FIT 内容（Image/dtb/rootfs）逐字节；five/HDR2/RootfsB 值正确；verify PASS；两套 SHA 全过；快照 PASS；P3 仅记录类（build.log/pack.log M3e 段/m3i/pack 混淆） |
| **rootfs** | **GO** | 3 处精确 delta；937 文件；socket.so stripped 且设备可用（ucode-stun full-cone）；maofan-stun 已删；iface 兜底在；无残留 |
| **设备状态** | **GO** | 无重启（uptime 单调 25min）；#29=Image；regs/stock 值全对；debugfs 安全（全阶段）；postcheck 41/41×2；IPv6 GUA+默认路由；NAT full-cone；/root 空；tc/模块清；测试后状态与到访前等价 |
| **声明/口径** | **GO（附微修）** | 实质声明全部核实；12 条 P3 文档/记录类修正（不阻塞；其中 R2-P3-5/6/8/9/10 建议在下次归档时一并改） |

**总评：GO。** M3i 的 P0 修复与 P1/P2 主要修复经主机字节级核对 + 设备独立功能复现成立；未发现任何新的 P0/P1；剩余 P2×2（1 新 1 遗留）与 P3×12 均不阻塞当前交付/运行，可在下一里程碑处理。**不建议**因本报告回滚或重刷。

### 本轮未覆盖/限制（如实）
- 路由模式 IPv4 NAT 自动 offload：未测（与 M3i 文档一致，未声明）。
- IPv6/3T/L2/DSLITE offload：未测（声明为 CPU 路径）；LRO 的 IPv6 CPU 交付条目未做逐包验证（仅静态）。
- 未重跑 M3i 验收的“30s 首绑 900 三轮”：本轮只做了 4 轮 iperf（r1 首绑 745/871；r2–r4 稳态 939–942）。
- 吞吐受环境（另 2 台 5G STA、主机负载）影响，均值不可逐次复现。
- `m3i-kernel.patch` 到 Image 的**可复现构建**未重跑（构建树产物与 patch 源一致已核对，未重新编译）。
- hotplug `90-x3-ipv6` 兜底未实际触发（未 `ifup lan`，避免断 SSH）；实际生效路径 `hotplug.d/net/00-sysctl` 由 logread 证实。
- M3i#1（04:2x）中间产物、两次 M3i 刷写的历史 postcheck 日志无法回放；本轮只验证当前运行态 41/41。
- 平板/其他 STA 的网络配置未改；临时 tc 规则已清理并回读确认。
