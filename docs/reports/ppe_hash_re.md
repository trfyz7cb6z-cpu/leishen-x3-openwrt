# EN7523 PPE FOE hash/table 配置逆向（为何 bind 了却不命中）—— RE 报告

> task-12；2026-12-31 17:0x。只读主机侧分析（未动设备/未重编）。
> 证据来源：原厂 `hw_nat.ko`（未 strip，460,364B；符号完整：`PpeSetFoeEbl`/`foeHashModeSet`/`foeHashBitShiftSet`/`foeHashL2bSmacEn`/`foeHashTlsTypeSet`/`setup_ip_chk`/`init_module`/`FoeHashFun`/`FoeAddEntry`/`PpeRegDump`）+ fork `airoha_ppe.c` + 既有 dump。
> 反汇编：`arm-openwrt-linux-muslgnueabi-objdump -d hw_nat.ko`（`/tmp/hw_nat.dis`）；原厂模块在 `01-原厂分区备份/x3_rootfsA/lib/modules/hw_nat.ko`。

## 0. 结论（TL;DR）

1. **vendor 的 TB_CFG（0xe1c）位布局与 fork 的 EN7523 掩码一致**（hash 模式 21:20 / 23:22 / 15:14、hash 位偏移 19:16、SRAM 项数 26:24、DRAM 项数 2:0、SEARCH_MISS 5:4、ENTRY_SIZE 3、KEEPALIVE 13:12）。`foeHashModeSet(0)` 在 EN7523 上就是**模式 0**（不是 bug）；fork dump 的 `0xef403fb4` 与该布局逐字段自洽（SRAM 512 / DRAM 16384 / 80B / keepalive 3 / search_miss 3 / modes 0-1-0 / shift 0）。
2. **fork 的 TB_HASH_CFG（0xe50）EN7523 掩码是错的**（bit31=SRAM_TABLE_EN、bit30=DRAM_TABLE_EN、bit29=SRAM_HASH1_EN … 无来源；vendor EN7523 代码根本不写 0xe50，只有 HIR=12 才写 bit24 与 bits31:28）。真实布局与 **EN7581 一致**：`bit0 SRAM_TABLE_EN`、`bit8 SRAM_HASH1_EN`、`7:4 SRAM_HASH0_MODE`、`15:12 SRAM_HASH1_MODE`、`bit16 DRAM_TABLE_EN`、`24 DRAM_HASH1_EN`、`23:20 DRAM_HASH0_MODE`、`31:28 DRAM_HASH1_MODE`。
   依据：fork dump 的 `0x31003001` = `bit0=1 + bits13:12=3`（SRAM_TABLE_EN + SRAM_HASH1_MODE=3）与 `bit24=1 + bits31:28=3`（DRAM_HASH1_EN + DRAM_HASH1_MODE=3）——**正是 vendor 的 HIR=12 初始化 + `foeHashModeSet()` 会写出的模式**（HIR=12：`TB_HASH_CFG |= 1<<24`；`TB_HASH_CFG[31:28]=3`；`TB_CFG` bits31/30/29=111）。
3. **因此"表被关掉"的判断要修正**：`0x31003001` 在正确（EN7581 式）布局下不是"两表关闭"，而是 **SRAM 表开、DRAM hash1 开且 mode3**；但 **`bit16 DRAM_TABLE_EN = 0`**、**`bit8 SRAM_HASH1_EN = 0`**、`23:20 DRAM_HASH0_MODE=0`、`7:4 SRAM_HASH0_MODE=0`。
   fork 绑定的条目全部在 **DRAM 表区**（sw_idx ≥ 512 → 硬件索引 16384+…），若 `bit16` 才是 DRAM 表使能 → **硬件永不查 DRAM 表 = 永远不命中**，与实测完全一致。
4. **最先该试的寄存器写**：`TB_HASH_CFG(0xe50) = 0x31013001`（在现值上加 bit16）；再试 `0x31013101`（再加 bit8）；再试与 `TB_CFG(0xe1c)` 组合（见 §4 A/B 表）。**先读回 `TB_USED(0xe24)`** —— 若它恒为 0，说明硬件连学习/占用都没有。

## 1. vendor 寄存器偏移（FE 块内 +0x，与 fork 一致；证据：hw_nat.ko 反汇编）

| 偏移 | 名称（fork 定义） | vendor 代码里的写入/读取 |
|---|---|---|
| 0xe00 | GLO_CFG | `0x4094`(HIR10): `|= 0x40`(bit6 PSE_HASH_OFS)；`0x3fac`: `RegModifyBits(0xe00,1,15,1)`；`0x420c`: `RegModifyBits(0xe00,1,16,1)`；`0x3fd4` 区域还写 bit17? 见 §2 |
| 0xe04 | FLOW_CFG | `PpeSetFoeEbl`: `(r & 0x10000) | 0x0620b0c0`（HIR≠1/3）；`setup_ip_chk`: `RegModifyBits(0xe04,enable,16,1)`（bit16=IP_PROTO_BLACKLIST） |
| 0xe08 | IP_PROTO_CHK | `setup_ip_chk`: enable→`0x000f000f`；disable→`0x00070007`（**fork dump `0x000f000f` = enable 态 ✓**） |
| 0xe0c..0xe18 | IP_PROT(0..3) | `setup_ip_chk`(enable): 0xe0c bytes = 6,17,41,4；0xe10 bytes = 1,58,0,0 → `0x04291106`/`0x00003a01`（**与 fork dump 完全一致 ✓**） |
| 0xe1c | TB_CFG | 见 §2 |
| 0xe20 | TB_BASE | `0x3f28`(HIR10/12)：`TB_BASE = [r5+28] + (PPE_FOE_LEN << 14)`（= 基址 + 16384×entry_len）；`0x3a2c`(其他)：`TB_BASE = [r8+28]` |
| 0xe24 | TB_USED | （vendor 用于读已用条目数；`FoePrintAllEntriesInfoTask`/`PpeRegDump` 读） |
| 0xe44 | HASH_SEED | `0x3b18`: `0x12345678`（**fork 也写 `PPE_HASH_SEED=0x12345678`（airoha_ppe.c:640）✓**） |
| 0xe50 | TB_HASH_CFG | 仅 HIR=12 写：`|= 1<<24`（`0x4284`）、`bits31:28 = 3`（`foeHashModeSet` `0x13f0-0x1410`） |
| 0xe88 | L2B_CFG | `0x397c`(HIR10): `0xf7f`；HIR12: `0x100f7f`；其他: `0x77d`；`foeHashL2bSmacEn` 改 bit1；`foeHashTlsTypeSet` 改 bits 8/9/10 |

## 2. TB_CFG（0xe1c）——vendor 初始化序列（`init_module`）与 fork dump 对照

**`foeHashModeSet(mode)`（0x139c）**（GET_HIR==10 或 12）：
- `TB_CFG[21:20] = mode`（SRAM hash0 mode）；`TB_CFG[23:22] = 1`（SRAM hash1 mode，固定 1：`0x400000`）；
- `TB_CFG[15:14] = mode & 3`（DRAM hash0 mode）；
- 若 HIR==12：`TB_HASH_CFG[31:28] = 3`。
**`foeHashBitShiftSet(shift)`（0x1334）**：HIR 10/12 → `TB_CFG[19:16] = shift & 0xf`；其他 → `RegModifyBits(0xe1c, shift, 18, 4)`。
**`init_module`（HIR=10 路径）**：
- `0x40b4`：`TB_CFG |= 0x3000`（KEEPALIVE=3）；
- `0x40d0`：`TB_CFG &= ~0x10000000`（bit28=0）；`0x40ec`：`TB_CFG |= 0x08000000`（bit27=1）；
- `0x3fd4`：`TB_CFG |= 0x80000000`（bit31=1）；`0x3ff0`：`TB_CFG &= ~0x40000000`（**bit30=0**）；`0x400c`：`TB_CFG |= 0x20000000`（bit29=1）；
- 条目数编码：`TB_CFG[26:24]` = SRAM 项数 shift（vendor: 2048→1、4096→2、8192→3、16384→4、1024→0、512→打警告不设）；`TB_CFG[2:0]` = DRAM 项数 shift（1024→0、2048→1、4096→2、8192→3、16384→4）；
- `0x3b14`：`foeHashModeSet(0)`；`0x3b18`：`HASH_SEED=0x12345678`；
- `0x3b70`：`TB_CFG |= 0x30`（SEARCH_MISS=3）；`0x3f08`：`TB_CFG |= 0x8`（ENTRY_SIZE=1，80B）或 `0x4368` 清 bit3（64B）；
- **HIR=12 路径**（`0x4240`）：`TB_CFG |= 0x80000000` 且 `|= 0x40000000`（bit31/30 都 1）、`TB_HASH_CFG |= 0x01000000`（bit24=1）。

**fork dump `TB_CFG=0xef403fb4` 解码**（与上述布局完全自洽）：
`SRAM_ENTRIES(26:24)=7`(512)、`hash_shift(19:16)=0`、`SRAM_HASH1_MODE(23:22)=1`、`SRAM_HASH0_MODE(21:20)=0`、`DRAM_HASH0_MODE(15:14)=0`、`KEEPALIVE(13:12)=3`、`SEARCH_MISS(5:4)=3`、`ENTRY_SIZE(3)=0`、`DRAM_ENTRIES(2:0)=4`(16384)；位 31/30/29=111、bit28=0、bit27=1、bits 11:6 全 1（AGE 位）。
→ 该值**符合 HIR=12 风格的初始化 + foeHashModeSet(0) + 80B 补丁**（fork 之后 `set ENTRIESIZE` 得 `0xef403fbc`）。**TB_CFG 侧 fork 的掩码与最终值都站得住**。

## 3. TB_HASH_CFG（0xe50）——关键的布局问题

- vendor EN7523（HIR=10）路径**从未写 0xe50**；只有 HIR=12 写 `bit24=1`、`bits31:28=3`。
- fork dump `0x31003001` 的置位：`{0, 12, 13, 24, 28, 29}`。
  - 按 **fork 的 EN7523 掩码**：`bit31=0, bit30=0, bit29=1 → SRAM_HASH1_EN=1`，其余 modes=0 → 看起来"两个表都关"。**但这套掩码与 vendor 代码对不上**：vendor 把"表/哈希1 使能"放在 **TB_CFG** 的 bits31/30/29（HIR=10: 1,0,1；HIR=12: 1,1,1），把 0xe50 只当"hash1 模式 + DRAM hash1 使能"用。
  - 按 **EN7581 布局**（同偏移、同族寄存器）：`bit0=1 → SRAM_TABLE_EN`；`bits13:12=3 → SRAM_HASH1_MODE=3`；`bit24=1 → DRAM_HASH1_EN`；`bits31:28=3 → DRAM_HASH1_MODE=3`；`bit16=0 → DRAM_TABLE_EN=0`；`bit8=0 → SRAM_HASH1_EN=0`；`23:20=0 → DRAM_HASH0_MODE=0`；`7:4=0 → SRAM_HASH0_MODE=0`。
  - 0x31003001 恰是 "0x31000000 (DRAM hash1 mode 3 + en) | 0x3001 (SRAM hash1 mode 3 + SRAM table en)" —— **HIR=12 初始化会产生的形态**；说明 fork 的"vendor dump"很可能来自 **HIR=12 风格**的 EN7523 运行态（或同族 SDK 板），不是自相矛盾的"表关闭"态。
- `FoeHashFun`（vendor 软件哈希，0x97c0）对 EN7523：`r8 = TB_CFG[19:16]`（hash bit shift）；hash 类型 0 → `TB_CFG[21:20]`（SRAM_HASH0_MODE）；类型 3 → `TB_HASH_CFG[31:28]`（DRAM_HASH1_MODE）；并按表项数（256/512/1024/2048/4096/8192/16384）走不同位混合算法。→ **哈希模式 3 的 DRAM 表用 TB_HASH_CFG[31:28] = 3，当前值正确**。

## 4. 推荐的 A/B 矩阵（用 x3reg.ko 运行时 poke；AP 模式 + tc L2 规则；每次先读回再写）

**先读回（只读，确认现状）**：`0xe1c`（应 `0xef403fbc`）、`0xe50`（应 `0x31003001`）、`0xe44`（应 `0x12345678`）、`0xe00`（`0x00038743`）、`0xe04`（`0x06bbf7c0`）、`0xe24`（TB_USED ← **关键：看是否非 0**）、`0xe20`（TB_BASE ← 记录值，与 fork `foe_dma+0xA000` 对照）、`0xe88`（L2B）。

| 步骤 | 写 | 值 | 依据 / 期望 |
|---|---|---|---|
| **B1（首选）** | 0xe50 | **`0x31013001`**（+bit16） | EN7581 式 `DRAM_TABLE_EN`；若这就是 DRAM 表使能 → 现在绑在 DRAM 区的条目开始命中（`x3l2dbg` 停止、`ppe/bind` 不再增长、CPU 降、吞吐跳） |
| **B2** | 0xe50 | `0x31013101`（+bit16+bit8） | 再加 `SRAM_HASH1_EN`；或 B1 无变化时单试 bit8（`0x31003101`） |
| B3 | 0xe50 | `0x31013001` + 0xe1c=`0xAF403FBC`（清 bit30） | vendor HIR=10 的 TB_CFG（1,0,1）+ DRAM 使能 |
| B4 | 0xe50 | `0x31013001` + 0xe1c=`0xEF70FFBC`（hash 模式→3/1/3：bits21:20=3、15:14=3） | fork 原"generic"想设的模式；与 B1 对照 |
| B5 | 0xe50 | `0xE070C000` | fork generic 字面值（按 fork 掩码=bit31/30/29+modes 3/1/3）；若命中则反证 fork 掩码 |
| B6 | 0xe1c | `0xEF70FFBC`（单独） | 只改 hash 模式（不动 0xe50） |
| B7 | 0xe24 | **只读** | 观察 TB_USED 是否变化（学习/占表） |
| B8（若仍不中） | 0xe20 / 0xe88 / 0xe04 | 记录后对照 fork 值 | TB_BASE 语义差异（vendor：`TB_BASE = 表基址 + 16384×entry_len`；fork：`foe_dma + 512×80`）；L2B_CFG vendor `0xf7f`；FLOW_CFG 差异位（bits 8,9,10,14,16,17,19,20,23 为 IP6/DSLITE/6RD/BLACKLIST/NAT_FRAG/GRE 功能位，可最后试） |

**观测点（判定命中）**：① `dmesg | grep x3l2dbg` 不再新增（该打印只在包上行到 CPU 的 L2 命中路径触发）；② `/sys/kernel/debug/ppe/bind` 条目不再增长；③ `/proc/interrupts` irq36 速率下降、CPU 空闲上升；④ iperf3 下行明显提升（≥700Mbps 视为命中）；⑤ `0xe24`（TB_USED）读数变化。
**顺序**：B1 →（等 5–10s，跑 10s iperf3 -R + 看 dmesg/bind/irq36）→ B2 → B3 → B4 → B5 → B6。每次写后等下一条流量的 miss 学习/重绑；若一次 poke 把流量打断，**重启恢复**（寄存器非持久）。
**注意**：x3reg 读回时留意 bit 是否可写（有些位可能 RO）；若写入读回不一致，说明该位在该芯片上不存在/只读 → 直接排除该假设。

## 5. 对 fork 代码的附带结论（供后续修内核）

- `airoha_ppe_hw_init()` 的 FOE_V2（EN7523）分支里 `EN7523_PPE_*` 掩码仅对 **TB_CFG** 正确；对 **TB_HASH_CFG** 应改为 EN7581 式字段（或至少：在 vendor dump 值基础上补 `bit16`（和 `bit8`））。等 A/B 确认后再改代码与 dump 值。
- fork 写 `TB_HASH_CFG` 前先做的那次 rmw（`0xE070C000` 系列）在 EN7581 布局下是乱值，但随后被 vendor 覆盖 → 最终值由 dump 决定；改代码时应整段替换。
- `FoeHashFun` 的算法（表项数×哈希类型×模式）可用于在 userspace 复算"某条目应有的硬件槽"——若 B1/B2 后仍只"部分命中"，下一步就是用它对比 `airoha_ppe_foe_get_entry_hash()`（fork 的软件哈希与 vendor 的哈希若不一致，也会导致"绑错槽"）。
- 另注意 vendor `FoeAddEntry`/`FoeHashFun` 在命中/重绑时用 `TB_HASH_CFG` 的 bit24/bit31:28 选择哈希类型 3（DRAM hash1）——与"DRAM 表用 hash1 模式 3"一致。

## 6. 时间/限制

- 本次完成了：hw_nat.ko 关键函数反汇编与解码（hash 模式/位偏移/表使能/条目数编码/种子/哈希类型寄存器来源），fork dump 值逐字段对照；未完成：`FoeHashFun` 全量算法还原（3.5KB，含多分支），`GET_HIR` 在 X3 上的实际取值（10 还是 12——决定 vendor 的 EN7523 init 走哪条路径；建议在 A/B 前用 x3reg 之外的手段确认，或直接以 B1–B6 试）。
- 关键不确定：**bit16 是否真为 EN7523 的 DRAM_TABLE_EN**（由 EN7581 布局推断）；B1 一测即知。

---

# §2 Addendum（2026-12-31 17:3x–18:3x；结合设备新观测：x3rx hash/reason、x3dbg l4match/rep/swh、x3test、L2B 读回）

> **阅读提示（与 §1/§6 的关系）**：本节（§2）为后续更新，结论优先。§1/§6 中"GET_HIR 是 10 还是 12 未定"已在本节确定（EN7523 = **HIR=10**）；§1 的 B1–B6 建议已被实测覆盖（`reports/offload_experiments_m3f_m3g.md §4`：均不命中）。

> 新证据：`hw_nat.ko` 函数级反汇编（`/tmp/hw_nat.dis`，含 `FoeHashFun`/`FoeAddEntry`/`setPpeEntry`/`sramSet*`/`FoeBindEntry`/`getPpeEntry`）+ 设备上 `hash=20885 reason=0xd`（多 dport 稳定）、`rep=5013/swh=589`、`bind` 正确 5-tuple、L2B 读回 `0x1d077f`。以下结论按"已证实/推断"标注。

## A. `FoeHashFun`（0x97c0，3612B）——不是纯哈希，而是「哈希 + 槽位探测/匹配」函数

**调用点（`FoeAddEntry`）**：`0xa6a0` type=2 →（失败/回退）`0xb0c4` type=0；`0xb324` type=2 → 若 `TB_HASH_CFG bit24`（0xb348 读 0xe50 & 0x1000000）→ `0xb360` type=3；`0xb518` type=?。**签名**：`FoeHashFun(struct key *k /*0x68 字节，FoeAddEntry 在 sp+136 清零构建*/, int r1=0, int hash_type)`。
**key 结构（104B）字段来源**（`FoeAddEntry` 0xa5fc 起 `__memzero(sp+136,104)`；`[+0x64]`=entry descriptor `[r4+2]` = FOE type；`[+0x00],[+0x04]`=`[r4+0x3c],[r4+0x40]`；`[+0x12],[+0x14]`=`[r4+0x8e],[r4+0x90]`(u16)；`[+0x16]`=`[r4+0x8c]`；`[+0x17]`=`[r4+0x9c]`；`[+0x5c]`=`[r4+0xb2]`(u16)；`[+0x60]`=0xffff；`[+0x5c]` 见下 PSE_HASH_OFS）。
**按 entry type（`k+0x64`，0..7）分派**（`0x9820`: `ldrls pc,[pc,r3,lsl#2]` → 表 0x9aa8 前另一张表）：
- **type 0 / 3 → `0x9d9c`（IPv4 5T）**：`w1 = (u16 k[+8]) | (u16 k[+0xa]<<16)`（=ports）、`w2 = k[+4]`、`w3 = k[+0]`（=两 IP）；**type 3（HNAPT）且 `k[+0xc]!=0`** 时改走 `0xa2d4/0xa2fc`：`w1 = k[+0xc](u16)<<16 | k[+0xe] | 0x5a00`、仍 `w2=k[+4]`、`w3=k[+0]`。
- **type 1 → `0x9ebc`**：`w1 = k[+0xe] | 0x5a5a5a00`（IPv6 低 32 位技巧），`w2=k[+4]`、`w3=k[+0]`。
- **type 2 → `0x9eec`**：读取 **`k+0x48..0x53` 共 12 字节**（MAC 对）拼 3 个 32 位字 → **L2 bridge 哈希（只哈希 2×6 字节 MAC，与 DSA tag/ethertype 无关）**。
- type 4 → `0x9f94`（IPv6 布局）；type 5/7 → `0x98c8`（读 `k[+0x20..+0x46]` 等，未逐字段）；type 6 → 报错。
**hash type → 模式寄存器**（`0x97d4` 起）：HIR=10/12 时 `r8 = TB_CFG[19:16]`（hash bit shift，0x9850 `ubfx r8,r0,#16,#4`）；type 0 → `TB_CFG[21:20]`（`0xa190` ubfx #20,#2，r7=4）；type 3 → `TB_HASH_CFG[31:28]`（`0x9890` `lsr r4,r0,#28`，r7=2）；type 1/2 → `0xa46c/0xa48c`（未逐条转录，同族取值）。
**移位**：`0x9de0–0x9e90` 用 `r8`（shift）对 3 个字做位掩码/移位拼接（shift=0 时等价恒等，直接跳过）。
**种子**：仅 **mode==0** 读 `HASH_SEED(0xe44)`（`0x9e94–0x9ea0`）：`r8 = ror(seed, 24)`（seed=0x12345678 → `0x34567812`，**注意是旋转后的值，不是原 seed**）。
**混合**（`0x998c`）：`r4 = w1 ^ w2 ^ w3; r8 ^= r4; r9 = (u16)r8 ^ (r8>>16)`。
**HIR=10（EN7523）最终索引**（type 2/3、表 16384，`0x9a00`，`[sp+12]==0`）：`r2 = r8 & 0x1fff; r3 = (r8>>13)&0x1fff; r2 ^= r8>>26; r3 ^= r2; r4 = r9 ^ r3; r4 <<= 1;` → `0xa130`: **`r4 += 0x4000`**（16384）→ 返回 0x4000..0x7fff。
**关键结构（与"hash"字段对照）**：`FoeHashFun` 返回后并未直接返回索引——它**探测**（`0x9a84`: `getPpeEntry(r4)`）：若槽为空（getPpeEntry 返回 0）→ `0x98bc` **返回 -1**；若已有条目 → 逐字段比较 8 个 dword（`0x9adc–0x9b5c`：`ent[+4],[+8],[+0xc],[+0x10],[+0x14],[+0x18],[+0x1c],[+0x20]` 对 `k[+0x2c],[+0x28],[+0x24],[+0x20],[+0x3c],[+0x38],[+0x34],[+0x30]`）；匹配 → `0x9b5c` 继续；不匹配 → `r4++`（`0x9a6c`，`__aeabi_uidivmod(r4, r7)`，`r4 % r7 == 0` → 返回 -1），即**线性探测 r7 个槽（type2/3: 2 个；type0: 4 个）**。→ 名字虽叫 FoeHashFun，实际是「算哈希 + 找空槽/同 key 条目」。
**对 20885 / 16773 的解释**：观测到的 hw `hash` 值全部落在 **0x4000–0x7fff**（20885=0x4000+4501、16773=0x4000+389、32349=0x4000+15965、25291=0x4000+8907、26085=0x4000+9701）→ 与 `r4 += 0x4000` 的索引空间**一致**：**RX desc 的 15 位字段就是软件/硬件共用的 FOE 硬件槽索引（DRAM 区从 0x4000 起）**，不是垃圾值。**但**：`0x9a20: lsl r4,r4,#1` 使 **type2/3 路径索引为偶数**，而 20885/16773/32349 是**奇数** → 这些帧的哈希走的是**另一条路径**：`0xa310` 读 `GLO_CFG(0xe00)` 的 **bit6（PSE_HASH_OFS）**：若置位 → `r4 = k[+0x5c]`（entry descriptor `[r4+0xb2]` 的 "hash 偏移" 字段；`==0xff` 归 0）后进 `0xa0a8`；fork 的 `GLO_CFG=0x00038743` **bit6=1**，而 fork 的 FOE 条目里没有这个 "hash 偏移" 字段（该字段在 `FoeAddEntry` 里来自 descriptor `+0xb2`，hw FOE 条目里对应"qdata/rsv"位）→ **强烈怀疑：GLO_CFG bit6=1 时硬件把某个 offset 加入/替换哈希，而 fork 的条目该位为 0 → 哈希错位**。**A/B：把 GLO_CFG(0xe00) 写成 `0x00038703`（清 bit6）立刻试**（1 次写；若命中即为根因；命中后对照 vendor 条目该 offset 字段再决定保留清 bit6 还是补字段）。
> 说明：type 2/3 的 `<<1` 与 type0 的 `<<2`（`0xa104`）说明 **DRAM 哈希槽按 2 或 4 个 entry 对齐**（vendor `ppeSetDualEntry` 一次写 2 个 entry 与之呼应）；因此"hw hash"里出现的偶数/奇数也可用来反推 type：奇数 → type0/1 路径（4 对齐? hmm 0x9a3c 的其它分支）。**未完成**：`0xa428/0xa46c/0xa48c` 分支与 type 0 表 16384 的具体末段（时间不够），故未能给出 20885 的逐位复算；但已定位到奇/偶与 PSE_HASH_OFS 这条分歧线。

## B. vendor 如何"安装"FOE 条目：**走 FE 窗口寄存器 0xf1c/0xf20，不是写 DMA 内存**

- `setPpeEntry(index, data)`（`0xc9d0`，`FoeAddEntry` 在 `0xabf0` 调它；`FoeBindEntry`/`FoeUnBindEntry`/`FoeDelEntryByNum` 也调）：① `memcpy(shadow + index*len, data, len)`（shadow 基址=`[global]`，len=`[global]`，即 **软件影子表**，`getPpeEntryLocal` 读它）；② `sramSetOneEntry(ptr)`（`0xc988`）：把 entry 的每个 32 位字写 **FE `0xf20 + i*4`**；③ `sramSetEntryValue(index)`（`0xc898`）：写 **FE `0xf1c = ((index<<8) & 0x00ffff00) | 3`**（cmd=3 写；读=`|1`，`sramGetEntryValue` `0xc910`），随后轮询 `0xf1c` **bit31（busy）清零**（最多 10 次，超时返回 -61）。
- 读：`getPpeEntry`（`0xcbf4`）/`getPpeEntryLocal`（`0xca8c`）；**`getPpeEntry` 返回 0 表示槽空**（`FoeHashFun` 据此返回 -1 = 不可用槽）。
- 双条目写：`ppeSetDualEntry`（`0xcdc0`）→ `sramSetDualEntry`（`0xcd80`）分 3 段写 `0xf20+0x00`（len=`[global]`）、`0xf20+0x20`（8 字）、`0xf20+0x40`（16 字），最后 `0xf1c = index<<8 | 7`（cmd=7 双写）。
- `0xf1c` 的 index 域是 **bits 23:8（16 位）** → 足以寻址 0x4000+ 的 DRAM 槽。**在 `hw_nat.ko` 内未见到把条目直接 memcpy 到 `TB_BASE` 指向的 DMA 内存的路径**（写条目走 FE 窗口 `0xf1c/0xf20`）（`TB_BASE` 由 `0x3f28`/`0x3a2c` 写，值 = 表基址 + 16384×entry_len / 基址）。
- **对 fork 的直接含义（新的首要嫌疑，与 A 并列）**：fork 对 sw_idx≥512 的提交只做 `memcpy(ppe->foe + sw*80, …)`（DMA 影子），**从不走 0xf1c/0xf20**；只有 SRAM 提交走类似窗口（待核 fork `commit_sram_entry`）。若硬件只在 FE 窗口写的路径更新/生效（或 DMA 影子并非硬件读的那份），就永远不命中。**新实验（优先于所有 TB_* poke）**：对已 commit 的条目，用 x3reg 走 FE 窗口重放一次：
  1) `0xf20+i*4` ← 条目的 20 个 32 位字（`ppe/bind` 反解或从 shadow dump 取；`raw` debugfs 有 hex）；
  2) `0xf1c` ← `(index << 8) | 3`，index 分别试 **20885（hw 槽=0x4000+4501）**、**4501（DRAM 相对）**、**5013（sw）**；
  3) 等 10–50ms（或读回 0xf1c bit31 是否清零）→ 跑流量看是否命中（`x3l2dbg`/`x3rx` 停、bind 不涨、irq36 降、吞吐跳）；对照 `0xf20` 读回与 shadow 是否一致。
  另可先只做**读**：x3reg 读 `0xf1c/0xf20`（先写 0xf1c=index<<8|1 再读 0xf20）看"硬件侧在 20885 处是否已有/有什么内容"，判断硬件是否认这个 index。
- 状态/时间戳：vendor 的 bind 是"读现有条目 → 改 state → 写回"（`FoeBindEntry` 0x8664 先 `getPpeEntryLocal` 再 `setPpeEntry`），**不是**每次写整条新 BIND 条目；`FoeAddEntry` 里也先 `getPpeEntryLocal` 查重。fork 是直接写整条 BIND 条目（含 timestamp/state=BIND=2）。vendor 条目 state/时间戳位在 `FoeBindEntry` 里改（未逐位转录，时间不够）；这条可作为"写整条 vs 读改写"的对照项。

## C. RX desc 的 `hash`(bits14:0) / `reason`(bits19:15)

- `hw_nat` 内**未找到** RX desc 解析（搜 `0x7fff`/15 位掩码只落在 `FoeDumpCacheEntry`/`ecnt_ppe_...` 等非 RX 路径）→ 该解码在 vendor 以太/qdma 驱动（`eth.ko`/`qdma_lan.ko`/`fe_core.ko`）或内核里，本次未展开。
- 用观测反推：所有 `hash` 值在 0x4000–0x7fff（= vendor 哈希索引空间 `0x4000 + r4`），且 **commit 到 rep sw=5013 恰好 = 0x4000+4501 对应的 sw（512+4501）**、`bind` 也落在 01395 → **该字段就是"硬件查表用的槽索引（未命中时上报的查找槽）"**，不是垃圾；`hash=20885` 跨不同 dport 稳定 → 要么该槽哈希不含 dport（vendor type2/3 的哈希输入里 ports 是 `w1=k[+8]|k[+0xa]<<16`，**含端口**——那 dport 变了哈希就该变；稳定说明**这帧走的是 L2 型/或哈希输入不含 dport 的路径**，或该字段是"上次学习槽"）→ **待 x3test=1 下对同一 flow 换 dport 再抓 `x3rx` 验证**。`hash=512 reason=0x1e`：512=0x200（不在 0x4000+ 空间）、0x1e 也不是 0x0d/0x0e/0x0f → **这两帧的字段解码可能不是 (14:0)/(19:15)**（或 0x1e 是别的 reason 编码，如 VLAN/组播类）；建议用 vendor 侧 `eth.ko` 确认掩码位置（下一步单独做）。

## D. vendor 是否建 L2 bridge FOE 条目：**是**

- `FoeHashFun` 的 type 分派含 **type 2 → 只哈希 12 字节 MAC 对（`k+0x48..0x53`）**；`hw_nat` 有 `l2_bridge_print`/`l2_bridge_print_mt7510`/`PpeParseL2Info`/`PpeFillInL2Info`/`foeHashL2bSmacEn`（改 `L2B_CFG(0xe88)` bit1 = 是否把 SMAC 纳入 L2 哈希）/`foeHashTlsTypeSet`（改 L2B bits 8/9/10）→ **vendor 确实有 L2 bridge FOE 类型与哈希**。因此 AP 桥接下行 → L2 FOE 是 vendor 的正路（不是只能 IPv4 5T）。
- L2B_CFG：vendor HIR=10 初始化写 `0xf7f`（bits 0–6 + 8–11）；实测 fork 读回 `0x1d077f`（多 bit16/18/19/20、少 bit11）→ 已试 `0xf7f/0xd075f/0x1d070f/0x703` 均不中 → **L2B 本身不是唯一原因**（与 A/B 的 hash 偏移/写入路径问题独立）。
- L2 条目的 `etype` 字段：vendor `PpeFillInL2Info`/`SetPpeSetEthtype` 负责（`SetPpeSetEthtype` 0x1914 改 L2B_ETYPE）；本次未逐位转录"匹配 ethertype vs 重写 etype"；fork 里 L2 条目 `etype=00c1`（wcid<<6|bss = WED 标签）是 fork 自定的"重写 etype"，是否应放在匹配字段上需按 vendor 布局再核。

## E. 初始化序列里我们漏了什么

- **hash bit shift `TB_CFG[19:16]`**：vendor init **不设**（只有 ioctl `ecnt_ppe_hash_ioctl` 走 `foeHashBitShiftSet`），dump 值 bits19:16=0；fork 也是 0 → **无需补**。
- vendor init（HIR=10）额外：`GLO_CFG |= 0x40`（**bit6 PSE_HASH_OFS**，见 A 的嫌疑）、`TB_CFG[13:12]=3`、`TB_CFG` bit27=1/bit28=0、`bits31:29=101`、`L2B=0xf7f`、`HASH_SEED=0x12345678`、`IP_PROTO_CHK=0x000f000f`、`IP_PROT=0x04291106/0x00003a01`、`HWDATA...`（`0xe84` 等）。fork dump 里 `GLO_CFG=0x00038743`（bits 0,1,6,8,9,10,15,16,17）与 vendor 一致（都含 bit6）。
- **最优先三件事（按性价比）**：① **清 `GLO_CFG` bit6**（`0xe00=0x00038703`）→ 排除 PSE_HASH_OFS 让哈希错位；② **用 FE 窗口 `0xf1c/0xf20` 重放条目**（B 节；先读后写，index 试 20885/4501/5013）；③ 仍不中 → 用 `x3reg` 对比 vendor 的"读-改-写 bind"路径（state/timestamp 位）与 fork 整条写法的差异，并把 `x3rx` 的 hash 在"同 flow 换 dport"下复测以定性该字段是否含 dport。

## 时间/限制

本 addendum 基于 18:3x 前可完成的反汇编：已确定寄存器偏移/字段语义/哈希输入字段（type 0/2/3 的输入偏移与顺序）、种子旋转、shift 处理、最终索引 `0x4000+r4` 与探测逻辑、vendor 安装走 FE 0xf1c/0xf20、L2 类型存在、`GLO_CFG bit6` 与 `k[+0x5c]` 的 PSE_HASH_OFS 分支。**未完成**：type 1/2 模式分支（0xa46c/a48c）与 type0/表16384 末段（0xa428）逐条转录；20885 的逐位复算；RX desc 字段在 vendor 驱动里的确切掩码；FoeBindEntry/FoeAddEntry 的 state/timestamp 位细节。


---

## §2 后续实测回填（2026-12-31 17:4x，`reports/offload_experiments_m3f_m3g.md`）
- 清 `GLO_CFG`(0xe00) bit6（PSE_HASH_OFS）后实测数据帧上报 hash 仍为 20885（未变）→ §A 的"奇数走 PSE_HASH_OFS"推论**未获证实**。
- 按 §B 用 FE 窗口写条目（`0xf20..0xf6c` + `0xf1c=(index<<8)|3`，index=20885/4501/5013）→ 写被接受（bit0 自清、cmd 生效）但**仍不命中**；随后 `0xf1c` 又回到 0x8001ff00（NPU/驱动其它写入者）。
- 实测 `hash` 字段：数据流 20885、另一流 16773（对 dport/`HASH_SEED`/GLO_CFG bit6 不敏感）；`hash=512 reason=0x1e` 的帧不在 [16384,32768) 空间 → RX 掩码仍待 vendor `eth.ko/qdma_lan` 确认。

---

# §3 Addendum（2026-12-31 19:4x–20:0x；HIR=12；unicorn 仿真真实 `FoeHashFun` → 逐位结果）

> **方法**：把 `hw_nat.ko` 的 ELF 重定位后（`.text` 0x10000/.rodata 0x100000/.data 0x130000；R_ARM_CALL/MOVW/MOVT/ABS32/PREL31；未定义符号打成 stub）用 **unicorn 2.1.4**（`/tmp/pyemu`）直接执行 `FoeHashFun`（0x97c0）：`GET_HIR()→12`；`get_frame_engine_data(off)→` 仿真寄存器字典（`0xe1c=0xee403fbc`、`0xe50=0x31003001`、`0xe00=0x00038743`、`0xe44=0x12345678`）；`getPpeEntry` 打桩返回 0 并**记录调用的 r0 = 哈希候选槽**（= 函数探测的起点，即哈希槽）；`__memzero/memcpy` 真实执行。脚本 `/tmp/emu_hash.py` + `/tmp/run_hash3.py`。**下面所有数值都是仿真器跑出来的，不是手推。**
> 校验：仿真里读寄存器序列与代码一致（htype2/0: `0xe1c,0xe1c,0xe44,0xe00`；htype3: `0xe1c,0xe50,0xe00`），返回值/探测行为与 §2 的静态解读吻合；`FoeHashFun` 在空槽时返回 -1（探测到空 → `0x98bc`），故"候选槽"= getPpeEntry 的实参。

## 1. 完整算法（对 HIR=12，vendor 寄存器值）

**参数**（vendor HIR=12 实际值）：`TB_CFG=0xee403fbc` → **shift `TB_CFG[19:16]=0`**、`SRAM_HASH0_MODE[21:20]=0`、`SRAM_HASH1_MODE[23:22]=1`、`DRAM_HASH0_MODE[15:14]=0`；`TB_HASH_CFG=0x31003001` → **`DRAM_HASH1_MODE[31:28]=3`**、`DRAM_HASH1_EN[24]=1`；`GLO_CFG=0x00038743` → **bit6(PSE_HASH_OFS)=1**；`HASH_SEED=0x12345678`；表大小=16384（DRAM）。
**hash type（`FoeAddEntry` 传入的 r2；对应"用哪张表/哪个 mode"）**：
| htype | mode 取自 | vendor 值 | r7(探测步) | 主要用途 |
|---|---|---|---|---|
| 0 | `TB_CFG[21:20]`（`0xa190` `ubfx #20,#2`）| 0 | 4 | SRAM hash0（**结果 <0x4000**） |
| 1 | `TB_CFG[23:22]`（`0xa46c` `ubfx #22,#2`）| 1 | 4 | SRAM hash1 |
| 2 | `TB_CFG[15:14]`（`0xa48c` `ubfx #14,#2`）| 0 | 2 | **DRAM hash0**（FoeAddEntry 第一尝试，`0xa6a0`） |
| 3 | `TB_HASH_CFG[31:28]`（`0x9890` `lsr #28`）| 3 | 2 | **DRAM hash1**（`TB_HASH_CFG bit24=1` 时才试，`0xb348/0xb360`） |
**步骤**：
1. `r8 = TB_CFG[19:16]`（shift；`0x9850`）→ `0x9de0–0x9e90`：`shift==0` 时恒等（掩码 32 位）；shift≠0 时把 3 个字按位右移+拼接（`r4=0x9e10` 的 bitmask 构造）。**vendor shift=0 → 此步无操作**。
2. 三个 32 位字 `(wA,wB,wC)` 按 FOE 类型取（`key+0x64`；见 §2 表）：IPv4 5T: `wPorts=(u16 k[+8])|(u16 k[+0xa]<<16)`、`wIP1=k[+4]`、`wIP2=k[+0]`；L2: 由 `k+0x48..0x53` 的 12 字节拼出 2 个 BE 32 位字 + 另取 `k[+0x54]`(u16) 与 `k[+0x58]`(u32) 参与（见下）。
3. `mode==0` 时读 `HASH_SEED`（`0x9e94`）→ `r8 = ror(seed,24)` = **`0x34567812`**；其它 mode 用别的初值（`0xa16c`/`0xa224`/`0xa4ac` 分支）。
4. 混合（`0x998c`）：`w = w1 ^ w2 ^ w3; r8 ^= w; r9 = (u16)r8 ^ (r8>>16)`。
5. PSE 哈希偏移（HIR=12 分支 `0xa138`，**GLO_CFG bit6=1**）：`v = k[+0x5c]`（u16，= descriptor `[r4+0xb2]`；**0xff 为哨兵**）；`v==0xff → r4p=0`；否则 `r4p = (~(v-0x80)) & 0x3f`（6 位偏移 0..63）。GLO_CFG bit6=0 → r4p=0。
6. 表 16384 折叠（`0x9a00`，`[sp+12]==0`）：`r2 = r8 & 0x1fff; r3 = (r8>>13)&0x1fff; r2 ^= r8>>26; r3 ^= r2; r4 = r4p ^ r3; r4 <<= 1;` → `0xa130`：**`V = 0x4000 + r4`**（→ 偶数；范围 0x4000..0x7fff）。**故 V = 0x4000 + ((r4p ^ fold(r8)) << 1)**。
7. 探测：`getPpeEntry(V)`（`0x9a84`）起，V、V+1…，直到 `V % r7 == 0` 或命中同 key 条目；空槽→返回 -1。
- **奇偶性结论**：`<<1` ⇒ **V 必为偶数**（实测仿真：0x4f56、0x457a、0x741e… 全偶）。观测 RX `hash`（0x5195、0x4185、0x7e5d、0x62cb、0x65e5）**全奇** ⇒ **RX desc 的 hash 不是 FoeHashFun 的 DRAM 索引**（详见 §4）。

## 2. key 字段映射（`FoeAddEntry` 0xa5fc 起 + 各分支；key 在 sp+136，104B）

| key 偏移 | 来源 descriptor `[r4+…]` | 说明 |
|---|---|---|
| +0x00 | `[r4+0x3c]` (u32) | IPv4 5T：**wIP2**（与 +0x04 对称，哈希对两 IP 对称——仿真验证交换两 IP 结果不变） |
| +0x04 | `[r4+0x40]` (u32) | IPv4 5T：**wIP1** |
| +0x08 | `[r4+0x90]` (u16) | 端口 → `wPorts` 低 16 位（**= dport**，按 fork/`AIROHA_FOE_PORTS_SPORT` 语义；若反了见备选值） |
| +0x0a | `[r4+0x8e]` (u16) | 端口 → `wPorts` 高 16 位（= sport） |
| +0x0c | `[r4+0x2c]` (u16) | HNAPT 的"新端口"/type3 特判：`type==3 && k[+0xc]!=0` 时 `wPorts = k[+0xc]<<16 | k[+0xe] | 0x5a00`（`0xa2fc`） |
| +0x0e | `[r4+0x8c]` (u8) | 协议/标志字节（type3 特判里与 0x5a00 拼） |
| +0x17 | `[r4+0x9c]` (u8) | |
| **+0x48..0x4d** | `[r4+0x15..0x1a]`（6B） | L2：**第一 MAC**（`0xb098`: `ldr [r3,#21]`=4B + `ldrh [r3+4]`=2B） |
| **+0x4e..0x53** | `[r4+0x0f..0x14]`（6B） | L2：**第二 MAC**（`0xaf18`: `ldr [r3,#15]`+`ldrh [r3+4]`） |
| +0x54 | `[r4+0x1c]` (u16) | L2 也参与哈希（仿真：改它会改 V） |
| +0x58 | `[r4+0x20]` (u32) | L2 也参与哈希 |
| +0x5c | `[r4+0xb2]` (u16) | **hash offset**（PSE_HASH_OFS；`0xff`=哨兵→偏移 0） |
| +0x60 | 常量 `0xffff` | 哨兵 |
| +0x64 | `[r4+2]` (u8) | FOE 类型：**2=L2 bridge**（`FoeAddEntry` 走 `0xaeec→0xb090` 填 MAC）；**0/1/3=IPv4 5T**（0xa634 路；type3=HNAPT 特判）；>3=IPv6/dslite 等（0xa8d0 路） |
- **DSA tag**：L2 哈希只用 MAC 对（+0x48..0x53），**不含 ethertype/DSA tag**。MAC 字节序为网络序（`0x9eec` 分支按 BE 拼字）。
- 第一/第二 MAC 谁是 src/dst：descriptor 里 `+0x15`（→key+0x48）与 `+0x0f`（→key+0x4e）——按 `FoeAddEntry` 的赋值顺序与常见布局推断 **+0x0f=SMAC、+0x15=DMAC**（即 key[0x48]=DMAC、key[0x4e]=SMAC；**未 100% 证实**，故两序都算，见 §3）。

## 3. 算数值（仿真；HIR=12；TB_CFG=0xee403fbc、TB_HASH_CFG=0x31003001、GLO_CFG=0x38743、seed=0x12345678、k[+0x60]=0xffff、k[+0x64]=type）

**(a) L2 bridge（MAC 02:11:22:33:44:55 ↔ 02:aa:bb:cc:dd:ee）**（`k+0x54/0x58` 设 0）：
| key 排布 | k[+0x5c]（PSE 偏移） | **V（FoeHashFun 索引）** | sw=512+(V−0x4000) | FE 0x1f1c 命令字 |
|---|---|---|---|---|
| k48=DMAC(dst),k4e=SMAC(src)，hdr 偏移 0 | 0xff（offset=0） | **0x4f56** | **4438 (0x1156)** | `0x4f5603` |
| k48=SMAC(src),k4e=DMAC(dst)，偏移 0 | 0xff | **0x54d4** | **5844 (0x16d4)** | `0x54d403` |
| 同第一行，但 k[0x5c]≠0xff（如 0x00 → 偏移 0x3f） | 0x00 | 0x4f28 | 4392 | `0x4f2803` |
| 同第二行，偏移 0x3f | 0x00 | 0x54aa | 5802 | `0x54aa03` |
（htype 0/3 的 L2 值：htype0→0x2160、htype3→0x5944（k5c=0）；即同一 MAC 对不同 hash type 不同——注意。）

**(b) IPv4 5T TCP 192.168.1.15:5201 → 192.168.1.143:<dport>**（k[0]=sIP，k[4]=dIP，k[8]=dport(低16)，k[10]=sport；`k+0x0c=0`；k[+0x5c]=0xff → PSE 偏移 0）：
| dport | htype2（DRAM hash0，首选） | htype3（DRAM hash1，mode3） | htype0（<0x4000，SRAM 侧） |
|---|---|---|---|
| **55994** | **V=0x457a** → sw=1914 (0x77a) | **V=0x741e** → sw=13854 (0x361e) | 0x9c8 |
| 45686 | V=0x54e4 → sw=5860 | V=0x6536 → sw=10038 | 0x2ae0 |
| 48844 | V=0x4d90 → sw=3984 | V=0x5c06 → sw=7686 | 0x1808 |
- 敏感性：**dport 变 → V 变**（哈希含端口 ✓，三个 dport 三个值）；**交换两 IP → V 不变**（异或对称）；**交换 sport/dport → V 变**（55994 例：0x7608，k5c=0）；`k[0x5c]=0xff` vs `0x00` 差：htype2 0x457a vs 0x4504；htype3 0x741e vs 0x7460。
- 与观测对照：观测 20885=0x5195 / 16773=0x4185 / 32349=0x7e5d / 25291=0x62cb / 26085=0x65e5 —— **无一个等于上表任何值**，且**全奇**（上表全偶）⇒ RX hash ≠ FoeHashFun 输出（见 §4）。

## 4. RX desc `hash` 是什么？

- 数值证据：FoeHashFun 的 DRAM 索引必偶（`<<1`），观测全奇；且同一 IPv4 流 3 个 dport 的 FoeHashFun 值各不相同（0x457a/0x54e4/0x4d90），而设备上多个 dport 都报 20885 → **RX `hash` 与 FoeHashFun 无关**。
- 旁证：`hash=512`（=0x200，远小于 0x4000）与 `reason=0x1e` 也不在 FOE_UNHIT 语义内 → 该 15 位字段更像 **RX 描述符里另一个"hash index"（如 qdma/hash-engine 的散列值或队列/流标签）**，而不是 PPE 查表槽。
- 结论（回答 Q4）：**不要用 RX `hash` 当查表槽**。硬件查表槽应按 vendor 的哈希函数（FoeHashFun，偶值 0x4000+2k）推断；RX `hash` 很可能是（a）硬件 hash-engine 的原始散列（另一套公式），或（b）auto-learn/其它槽标签；`hw_nat` 内未找到其解析（在 `eth.ko/qdma_lan.ko` 或内核，未展开）。**验证法**：把条目写到 FoeHashFun 的 V 槽后看是否命中——若不中，则说明硬件查表用的不是 vendor 这个 `FoeHashFun`（而是另一套/或需按 RX hash 的偶偶/奇奇规律反推：观测 0x5195、0x4185、0x7e5d…全奇，若把 (h-1)/2 当"哈希"：0x5195→10442、0x4185→8386、0x7e5d→16174、0x62cb→12645、0x65e5→13042 — 这些是否 = 某个 fold(…)？可作下步）。

## 5. 提交建议（L2B 条目）

- **映射**：`V`（偶，0x4000..0x7fff）→ DRAM 相对槽 `k = V−0x4000` → `sw = 512 + k` → 地址 `TB_BASE + k*80 = foe_dma + sw*80`（与你的式子一致 ✓）。L2 首选候选：**sw=4438（V=0x4f56，k48=DMAC）**；备选 **sw=5844（V=0x54d4，k48=SMAC）**；再备选 PSE 偏移非 0 的 0x4f28/0x54aa（sw=4392/5802；说明：`k[0x5c]` 对 L2 有影响，若设备上 l2 条目该字段非 0/0xff，需要知道硬件查表时的 PSE hash offset 取值——建议同时把 `GLO_CFG` bit6 清零（`0xe00=0x00038703`）使偏移恒 0，再用偏移 0 的 V）。
- **是否还要 FE 窗口**：**要**。vendor 唯一写入路径是 `0xf20` 逐字 + `0xf1c=((index<<8)&0x00ffff00)|3`（index=V，如 0x4f56 → `0x4f5603`；后轮询 0xf1c bit31=busy）。只写 DMA 影子在实测中从未命中；建议**两步都做**：① 影子 `memcpy` 到 sw 槽（供调试/bind 显示）；② 从影子/条目 20 字依次写 `0xf20..0xf4c`（80B），再写 `0xf1c = (V<<8)|3`，读回 0xf1c 等 busy 清；若值读回不一致，再试 index=相对值 `k=V−0x4000`（`0xf1c=(k<<8)|3`）。
- 测法：加 L2 tc 规则（MAC 对）→ 提交候选 V 槽（影子+FE 窗口）→ 跑 iperf3 -R 看：`x3l2dbg`/`x3rx` 是否停、`ppe/bind` 是否不再增长、irq36/CPU 是否降、吞吐是否跳；**逐个候选（4438 → 5844 → 4392 → 5802）** 试并记录 1–2 次流量后 `ppe/entries` 是否出现该条目。
- 注意：`V` 为 htype2（DRAM hash0）的结果；若硬件查表用 DRAM hash1（mode3），则候选是 htype3 值（L2：0x5944 → sw=512+0x1944=2380+512=?? = 0x1944+512 = 6468+512=6980；IPv4 d55994：0x741e → sw=13854）。因此 L2 试：**4438、5844、6980（htype3）**；IPv4 试：**1914（htype2）、13854（htype3）**。

## 时间/限制
30 分钟盒内完成：算法（HIR=12 实际取值/映射）、key 字段映射（descriptor→key，含 L2 与 IPv4 5T）、仿真数值（L2 2 序×偏移、IPv4 3 dport×3 htype）、奇偶与 RX hash 判否、提交映射与 FE 命令字；**未完成**：descriptor `[r4+0x1c]/[r4+0x20]/[r4+0xb2]` 语义的最终确认（L2 哈希还吃 k[0x54]/k[0x58]/k[0x5c]；已给出"置 0 / 0xff"的数值）、`0xa428` 等 htype0 末段细节（已给仿真值）、RX hash 在 `eth/qdma` 侧的字段定义。
