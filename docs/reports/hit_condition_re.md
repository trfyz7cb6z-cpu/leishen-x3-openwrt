# X3 (EN7523) FOE 命中条件 / RX-desc hash·reason 逆向（原厂 hw_nat/eth/qdma vs fork）

> 2027-01-01，只读主机侧分析（未动设备/未重编 kernel 树）。证据：原厂 `hw_nat.ko`（460,364B，符号完整）逐指令 + `/tmp/stock_foe.bin`（base 0x979C0000）+ fork `m3-work/src/kernel-git`（M3e）+ 既有实验补丁 `patches-m3d/experiments/`。
> 复算脚本：`reports/raw/hitcond/`（`emu2.py` = 原 `emu_hash.py` 改路径；`h1..h7.py`、`h6.py` 等）；unicorn 直接执行原厂 `FoeHashFun`（0x97c0）。

## 0. 结论（TL;DR）

1. **RX desc**：`msg1 = desc[+4]`。`hash = msg1[14:0]`、`reason = msg1[19:15]`、`msg1[24:20] = SPORT`（ingress 端口，fork 的 `EN7523_QDMA_ETH_RXMSG_SPORT_MASK` 完全正确）。`qdma_int2/3/4_rx` 把 `&desc->msg1`（4B）交给 `PpeRxinfoHandler`(0x18898)，后者把 msg1 拷到 skb+0xb2..0xb5。**reason 0x0d = "FOE Un-hit"（表 index 13，确定）**；0x0e="FOE Hit unbind"，0x0f="Hit unbind & rate reach"，0x0c="Ingress packet is TCP fin/syn/rst"…（32 项名字表见 §1）。`hash=0x7fff` 是"无效"哨兵；reason 0x1b/0x1e 也会被 vendor 把 hash 改成 0x7fff。
2. **表结构与 hash（本次最关键的新发现）**：原厂 FOE 表 = `PpeFoeBase + hash*size`（**不是** `TB_BASE + (hash-0x4000)*size` 之外的另一种；见 §2）。hash `0..0x3FFF` = **片内 SRAM 表**（64B 时 512 条；80B 时 256 条；`FE 0xf1c/0xf20`，index=hash），hash `0x4000..0x7FFF` = **DDR 表**（`TB_BASE` 起，16384 条）。
   **stock 的全部活动 IPv4 5T 条目（24 条，state 1/2/3）都在 SRAM 表里，hash = vendor `FoeHashFun(hash_type 0)` = 7bit fold << 2，4 路探测；24/24 精确复现（含 5 条是 base+1）。DDR 表（0x97B00000 起 1MB）全 0，stock 根本没用 DDR 表。**
   ⇒ **硬件对 IPv4 5T 帧的查表槽就是 SRAM hash0 槽（0..0x1FC，4 对齐）**，stock 条目就放在那里；fork 一直往 DDR 表（hash 0x4000+，sw≥512）或 fork 自己的软 hash 槽里放 → 永远不可能命中。
3. **RX 报的 hash（20885=0x5195、16773=0x4185…）不是 SRAM 槽**：观测值全部落在 **DDR 表 hash 空间 0x4000..0x7FFF 且全为奇数**（= `0x4000+2*fold` 的偶基址再 +1），因此它只可能是"DRAM hash 候选/回退槽"或另一套 key 的哈希（L2/回退），**不能当作 SRAM 命中槽**；按它绑定（sw=5013）必不中。它究竟等于 ht2/ht3 的哪个值未最终定论（§1.3 给出判别实验）。
4. **条目字段**：stock 命中条目 = state 2(BIND)/3(FIN)、type 0(IPv4 5T)、UDP 位按 L4、**TTL=0**、VLAN_LAYER=0、VPM=0、pppoe=0；orig tuple w1=srcIP,w2=dstIP,w3=sport<<16|dport，new tuple **w5..w7 = 同 orig**（桥接无 NAT）；w4=ib2（下行 WED 出口 0x000B2261、上行 0x00FFE224）、w10=data（0x0F3F3800/0x193F2700）、w11 高16=etype(0x0101/0x8410)、w12..w15 = dest/src MAC。**etype=0x0101 ≠ 0x0800 ⇒ etype 不是 IPv4 5T 的匹配键（是出口重写/tag）**；ib2/data 也是动作不是键。硬件匹配键至少是：type + UDP 位 + orig 5-tuple（+ 可能的 VLAN/PPPoE/VLAN_LAYER 位）。
5. **状态门控**：vendor 只有 `FoeBindEntry`(0x8664) 写 state=2（读-改-写，且**只对 hash<0x4000 才 setPpeEntry 写回**；≥0x4000 直接返回不写）、`FoeUnBindEntry` 写 state=1、`FoeAddEntry` 写 state=2、`PpeSetEntryBind` 写 state=2。**vendor 代码里没有任何地方写 state=3**（它是硬件/FIN 态，上游枚举 3=FIN）；stock state=1 的条目也存在（UNBIND），所以 state 不是"必须先 UNBIND 再 BIND"；state 2 一定可命中，state 3 也承载流量。
6. **fork 漏的初始化**：`TB_CFG` 读回 `0xEE403FBC`（80B、SRAM=256）vs stock `0xEF403FB4`（64B、SRAM=512）→ **SRAM hash fold 宽度不同（fork 6bit→hash≤0xFC；stock 7bit→hash≤0x1FC）**；未写 `0xE2C/0xE30/0xE3C/0xE40`，`0xE38` 值与 vendor init 不同（§5）；`L2B`、`L2B_ETYPE` 也非 stock 值（M3e 仍是 fork 值 0x1d077f / 0x1b→0）。
7. **更早实验的解读要修正**：m3k–m3t 把 `TB_BASE = foe_dma + 0x8000*size`（=foe+0x200000）并假设"hw addr=foe+hash*size"，与 vendor 公式差 0x100000：**m3n/m3o 的 DDR 表 spray 全部落在硬件不看的地址**（hash 0x4000+ 的硬件地址在 foe+0x200000..0x300000，越出 2MB 缓冲）；m3t 的 x3few 0..0x3FFF 里 512..0x3FFF 写的是 NPU 区。只有 m3t 的 FE 0..511 与 m3o 的低 hash DDR 区是"有效写入"，但都**没同时**写 SRAM（FE）+ DDR 影子，也**没有一次**把"stock 字段条目"按 vendor 公式放到 DDR 表 hash=0x5195 的正确地址（早期 m3e 放对了地址，但用的是 fork 字段：TTL=1、ib2 PAG=0、data=0x7f3800、etype=0x0800…）。
8. **最优先的新实验**：把 IPv4 5T 条目放到 **SRAM 槽 = vendor ht0 hash**（同时写 FE window index=hash 与 DDR 影子 base+hash*size），字段抄 stock；而不是按 RX 报的 hash。详见 §7 E1。若 E1 仍不中，用 E2/E3 判"RX hash 是什么 / 帧分类是否不同"。

---

## 1. RX desc 的 hash / reason

### 1.1 谁读 desc（证据）

- `qdma_lan.ko`：`qdma_int2_rx`(0x36d9c)、`qdma_int3_rx`(0x371d0)、`qdma_int4_rx`(0x377c4) 都从 desc 读 4 个字 `desc[+0..+0xc]`（=msg0..msg3；调试 printk 用），并调用
  `hook(skb, 0x7275, &desc->msg1 /*desc+4*/, 4)`（`ra_sw_nat_hook_rxinfo`，0x37124–0x37148 / 0x37a0c–0x37a44 / 0x37424–…）随后 `ra_sw_nat_hook_rx(skb)`。
  `qdma_int2_rx` 另有 reason 判定：`ubfx r3,r3,#15,#5`（0x370f4，msg1[19:15]），只接受 0x16/0x18（"force to CPU"/"duplicate multicast to CPU"），否则打印 `INT-2: error cpu reason, crsn=%X` 并丢。
- `eth.ko:eth_rx`(0x26c0) 同样 `ubfx #15,#5` 读 reason（0x2b48）。
- `hw_nat.ko:PpeRxinfoHandler`(0x18898)：
  - `strh magic,[skb+0xb0]`；magic ∈ {0x7275,0x7277..0x727a,0x7280} 时 `memcpy(skb+0xb2, ptr, 4)`。
  - **reason** = `((skb[0xb4]&0xf)<<1)|(skb[0xb3]>>7)` = msg1[19:15]（0x188f4–0x18904）。
  - **hash** = `skb[0xb2] | ((skb[0xb3]&0x7f)<<8)` = msg1[14:0]（0x18914–0x18924）。
  - 若 reason==0x1b(27) 或 0x1e(30) 或 hash==0x7fff：把 hash 字段改写为 `(gPpeFoeNum-0xc001)&0x7fff`（gPpeFoeNum=0x4000 → 0x7fff）（0x1892c–0x18954）。**⇒ 观测到的 `hash=512 reason=0x1e` 属"Packet not go through PPE"特殊分支，hash 无意义，不是 miss 槽。**
- `PpeRxHandler`(0x2088c)：再解一遍 hash(msg1[14:0])/reason(msg1[19:15])（0x2096c–0x20998）；**并把 msg1[24:20] 当 SPORT**（0x20c64–0x20c74：`((skb[0xb5]&1)<<4)|(skb[0xb4]>>4)`），SPORT≠0 与 ==0 走不同分支。
- `PpeFoeEntryHandler`(0x1a114)（= `ra_sw_nat_hook_foeentry`）：`r1==0` 时返回 `[skb+0xb2] | ([skb+0xb3]&0x7f)<<8`（别的模块取 hash）；`r1==1` 时 `FoeDelEntryByNum(*(u32*)skb)`。
- 结论：**fork 的掩码/位置正确**；`hash=msg1[14:0]`，`reason=msg1[19:15]`，`SPORT=msg1[24:20]`，`msg1[25:31]` hw_nat 未用。

### 1.2 reason 名字表（hw_nat.ko `.data+0x154..0x1d0`，32 项指针表，index=reason）

| code | 名字（节选原文） | code | 名字 |
|---|---|---|---|
| 0x00 | No such CPU Reason | 0x10 | Hit bind PPE TCP FIN entry |
| 0x01 | ipv4, tcp udp checksum fail | 0x11 | Hit bind PPE entry and TTL(hop limit) = 1 and TTL(hot limit) - 1 |
| 0x02 | IPv4(IPv6) TTL(hop limit) | 0x12 | Hit bind and VLAN replacement violation |
| 0x03 | Ipv4(IPv6) has option(extension) header | 0x13 | Hit bind and keep alive with unicast old-header packet |
| 0x04–0x06 | No such CPU Reason | 0x14 | Hit bind and keep alive with multicast new-header packet |
| 0x07 | No flow is assigned | 0x15 | Hit bind and keep alive with duplicate old-header packet |
| 0x08 | IPv4 HNAT doesn't support IPv4 /w fragment | 0x16 | FOE Hit bind & force to CPU |
| 0x09 | IPv4 HNAPT/DS-Lite doesn't support IPv4 /w fragment | 0x17 | (6RD/DS-LITE) inner IP has option/extension fields |
| 0x0a | IPv4 HNAPT/DS-Lite can't find TCP/UDP sport/dport | 0x18 | FOE Hit bind & duplicate Multicast packet to CPU |
| 0x0b | IPv6 5T-route/6RD can't find TCP/UDP sport/dport | 0x19 | FOE Hit bind & force origigal Multicast packet to CPU |
| **0x0c** | **Ingress packet is TCP fin/syn/rst** | 0x1a | FOE Hit PreBind |
| **0x0d** | **FOE Un-hit** | **0x1b** | **FOE UnHit Class Packet** |
| **0x0e** | **FOE Hit unbind** | 0x1c | Hit bind and exceed MTU |
| 0x0f | FOE Hit unbind & rate reach | 0x1d | Hit bind and exceed LLC MTU 1500 Byte |
| | | **0x1e** | **Packet not go through PPE** |
| | | **0x1f** | **No CRSN (means hit bind and not to CPU)** |

（表在 `.data` 文件偏移 0x466ec+0x154；字符串在 `.rodata.str1.1` 0x116a..0x1593。`No such CPU Reason` 也作越界缺省。）

⇒ **0x0d 确实是 "FOE Un-hit"**（硬件查表未命中，把包送 CPU）；0x0c/0x0e/0x13..0x16/0x1a..0x1b 是其它语义；0x1f 表示命中但没有 CPU reason（=硬件转发，不送 CPU）。
`PpeRxHandler` 的分派也与此吻合：mode 全局 `[ctx+0x498]`：`(mode&~2)==1` 时 reason==0x0c 走 `ppe_rx_fast_bind`，`mode==2` 时 reason==0x0d 走 `ppe_rx_fast_bind`；reason 0x13/0x14/0x15→keepalive，0x16/0x19→force-to-CPU，0x18→multicast→CPU，0x1e→`ecnt_ppe_rx_handler_hook`。

### 1.3 RX 的 "hash" 是什么：不是 SRAM 查表槽

- 由 §2：stock 的命中条目全部位于 **SRAM 表 hash 0..0x1FC**，其值 = `FoeHashFun(hash_type=0)`（7bit fold<<2，4 路探测）。若硬件报的 hash 是查表槽，则 stock 首包 miss 应报 0..0x1FC；而 fork 报 0x5195/0x4185/0x7e5d/0x62cb/0x65e5/0x7ffe —— **全在 0x4000..0x7FFF（DDR hash 空间）且全为奇数**。
- 0x4000..0x7FFF 在 vendor `FoeHashFun` 里只由 `hash_type 2/3`（DRAM hash0 = `TB_CFG[15:14]` 模式 0；DRAM hash1 = `TB_HASH_CFG[31:28]` 模式 3）产生，且**必为偶数**（`<<1`）；观测全奇 ⇒ 要么是 `base+1`（2 路探测的第二个槽；r7=2 只探 V、V+1），要么是另一套哈希。`FoeHashFun` type2/3 用 IPv4 5T key 时含 dport（w1=ports），与"20885 对 dport 不敏感"的旧观测矛盾；type2（L2 bridge）key 只用 MAC 对+k54/k58，天然与 dport 无关 —— 但用 host 02:11:22:33:44:55 ↔ tablet 02:aa:bb:cc:dd:ee、k54=k58=0 算出的 L2 ht2 是 0x4f56/0x54d4（ht3 0x5944），不是 0x5194；要凑出 0x5194 需要 k54=0x0f61 之类的怪值（无法解释）。
- 因此**未定论**：20885 可能是 (a) 帧的 DRAM hash0 `V+1`（V=0x5194；则旧"对 dport 不敏感"观测有误/当时 dport 未变），或 (b) 硬件在 SRAM 查表失败后回退算的某个槽/另一套 key 的哈希。判别实验见 §7 E2。
- 无论哪种：**它不是 SRAM 命中槽；按它绑定（fork 现状 sw=5013）不会命中**，也不应该用它来决定 IPv4 5T 条目的放置。

---

## 2. 表结构与 hash（原厂算法 + stock dump 对账）

### 2.1 表布局（hw_nat.ko 证据）

- `FoeTblClean` 0x8904：`memset(PpeFoeBase, gPpeFoeSize*(gPpeFoeNum+0x4000))` → 分配 = `size*(16384+16384)` = 2MB（64B 时）；`gPpeFoeNum=gPpeSramFoeNum=0x4000`（`.data+0xc/+0x14` 初值），运行期 SRAM=512/256。
- `setPpeEntry(index,data)` 0xc9d0：① `memcpy(PpeFoeBase + size*index, data)`（DDR 影子）；② `sramSetOneEntry(...)` 把 16/20 个字写 `0xF20+i*4`；③ `sramSetEntryValue(index)`：`0xF1C = (index<<8)|3`（vendor 在 `.bss` 自旋锁下；等 bit31 清）。
- `getPpeEntryLocal`/`getPpeEntry`（0xca8c/0xcbf4）：HIR=12 时
  - `index < gPpeSramFoeNum(512)` → 读 FE 窗口（SRAM），并拷到 `PpeFoeBase+size*index` 影子；
  - `512 ≤ index < 0x4000` → 打印错误返回 NULL（**0x200..0x3FFF 不是有效槽**）；
  - `index ≥ 0x4000` 且 `TB_CFG bit30=1`（stock/fork 都是）→ 直接返回 `PpeFoeBase + size*index`（DDR 表）。
- `FoeBindEntry` 0x8664：读条目 → `ib1[14:0]=时间戳`（通过 `__ECNT_HOOK(19,…,25)` 取）→ **state=2** → **只有 index<0x4000 才 `setPpeEntry` 写回**；`FoeUnBindEntry` 0x8738 类似但 state=1。
- `PpeTxHandler` 0x21110（= `ra_sw_nat_hook_tx`，eth/qdma/mt_whnat 在 TX 调）：hash 取自 `skb+0xb2`（RX msg1 拷贝，0x211bc）→ `getPpeEntryLocal(hash)` → `PpeParseLayerInfo/PpeFillInL2Info/L3Info` 填条目 → `ppe_check_start_to_bind` → `PpeSetEntryBind`(0x1ffb4，写 state=2)；随后 `setPpeEntry(hash, entry)`（0x21740）。**⇒ stock 的"动态绑定"就是在 RX 报的 hash 处读-改-写条目（state→2、时间戳、L2/L3 出口字段）。** ⇒ **stock 的 RX 报 hash 必等于条目所在槽**（否则 PpeTxHandler 会写错槽而永远不会命中）——这是"stock 报的是 SRAM 槽（≤0x1FC）"的有力旁证，也说明 fork 报 0x5195 意味着**硬件对 fork 帧用的查表/哈希路径与 stock 不同**（见 §6）。

### 2.2 `FoeHashFun`（0x97c0）与 IPv4 5T 的 SRAM 槽（24/24 对账）

算法（HIR=12，`TB_CFG[19:16]` shift=0；`key` 104B：`k[0]=srcIP,k[4]=dstIP,k[8]=dport,k[10]=sport,k[0x5c..0x60]` PSE 偏移，`k[0x64]` entry type）：
- key type 0/3（IPv4 5T）：`w1=(u16 k[8])|(u16 k[10]<<16)`（=sport<<16|dport，与条目 w3 一致）、`w2=k[4]`、`w3=k[0]`；
- `mode`：type0=TB_CFG[21:20]=0，type1=TB_CFG[23:22]=1，type2=TB_CFG[15:14]=0，type3=TB_HASH_CFG[31:28]=3；
- mode 0：`r8 = ror(HASH_SEED,24) ^ (w1^w2^w3)`（seed 0x12345678 → 0x34567812）；mode1/2/3 分别是另一套组合 / CRC（`nextCRC32_D16`）；
- PSE 偏移（HIR=12，`GLO_CFG bit6=1`）：`v=k[0x5c]`；`v==0xff`→0，否则 `r4p=(~(v-0x80))&0x3f`。**stock 条目 k[0x5c]=0xffff ⇒ r4p=0**（对账已证）。
- 表选择：`hash_type∈{2,3}`→DRAM：`hash = 0x4000 + ((r4p ^ fold13(r8))<<1)`（偶，2 路探测）；`hash_type∈{0,1}`→SRAM：`hash = ((r4p ^ fold(r8))<<2)`（4 对齐，**4 路探测**）；fold 宽度由 `gPpeSramFoeNum`（512→7bit；256→6bit）或 `gPpeFoeNum`（16384→13bit；…）决定。
- `FoeAddEntry`(0xa5dc) 在 HIR=12 时：`TB_CFG bit31 (SRAM_TABLE_EN)=1` → **调 `FoeHashFun(key,0,0)`（hash_type 0 → SRAM 槽）**（0xa94c `blt`→0xb0b8/0xb0c4）；否则 bit30=1 才试 ht2→ht3。⇒ **EN7523 上软件新增 IPv4 5T 条目永远哈希到 SRAM 表**。

**stock dump 对账（`h6.py`）**：把表中 24 条 type=0、state∈{1,2,3} 的条目 (w1,w2,w3) 当 key 喂 `FoeHashFun(ht=0, gPpeSramFoeNum=512, k5c=0xffff)`：

| 槽 k | state | ht0 基址 V | k−V | 槽 k | state | ht0 基址 V | k−V |
|---|---|---|---|---|---|---|---|
| 0x01c | 2 | 0x01c | 0 | 0x144 | 2 | 0x144 | 0 |
| 0x01d | 1 | 0x01c | 1 | 0x158 | 1 | 0x158 | 0 |
| 0x028 | 3 | 0x028 | 0 | 0x174 | 3 | 0x174 | 0 |
| 0x03c | 2 | 0x03c | 0 | 0x175 | 2 | 0x174 | 1 |
| 0x045 | 2 | 0x044 | 1 | 0x19c | 2 | 0x19c | 0 |
| 0x04c | 2 | 0x04c | 0 | 0x1b8 | 3 | 0x1b8 | 0 |
| 0x064 | 2 | 0x064 | 0 | 0x1d4 | 2 | 0x1d4 | 0 |
| 0x09d | 2 | 0x09c | 1 | 0x1e4 | 2 | 0x1e4 | 0 |
| 0x0a0 | 2 | 0x0a0 | 0 | 0x1f8 | 2 | 0x1f8 | 0 |
| 0x0e4 | 3 | 0x0e4 | 0 | 0x1fc | 3 | 0x1fc | 0 |
| 0x0e9 | 2 | 0x0e8 | 1 | | | | |
| 0x0f0/0x0f8 | 2 | 0x0f0/0x0f8 | 0 | | | | |
| 0x108 | 2 | 0x108 | 0 | | | | |

**24/24 命中（δ∈{0,1}，≤3 路探测）。** 表格其余 125 个非零块是 state=0 的陈旧条目（含 IPv6 type5 等）；表中**没有** type=2 (L2 bridge) 的活动条目；**DDR 表（0x97B00000..0x97C00000 对应 dump 0x140000..0x240000）全 0**。
注意：旧报告里的 "h=0x4028" 等编号是把 `0x97A00000` 当作 hash 0x4000 的误标；按 vendor 语义 `0x97A00000+k*64` 的 hash 就是 **k**（0x28、0x4c…）。

### 2.3 地址公式（供实验）

`entry(hash h) = PpeFoeBase + h*size`；`TB_BASE = PpeFoeBase + 0x4000*size`（stock 64B：0x97A00000 / 0x97B00000 ✓）。等价地 `addr(h)=TB_BASE+(h-0x4000)*size`。
- hash 0..0x3FFF 的**有效**槽只有 0..gPpeSramFoeNum-1（=SRAM 片内，FE index=h；DDR 影子仅作镜像/调试）。
- hash 0x4000..0x7FFF → DDR 表（`TB_BASE` 起）。
- **fork M3e**：`TB_BASE=foe_dma+sram*size`（80B: foe+0xA000）、shadow `sw=512+(h-0x4000)` ⇒ 地址=foe+sw*80=TB_BASE+(h-0x4000)*80 ✓ 自洽（若 size=80）。
- **m3k–m3t**：`TB_BASE=foe+0x8000*64=foe+0x200000`、shadow `sw=h` ⇒ 硬件 DDR 表基址 = TB_BASE-0x4000*64 = **foe+0x100000**，硬件 hash h 的地址 = foe+0x100000+h*64，而 shadow 写 foe+h*64 ⇒ **相差 0x100000**。故 m3n/m3o 的 DDR spray（h∈0x4000..0x7FFF → 硬件地址 foe+0x200000..0x300000）**全部越过 2MB 缓冲/从未被硬件读到**；m3o 的"低 hash 区"写在 DDR（foe+0x100000+h*64），但 hash<0x4000 的命中在片内 SRAM（不是 DDR）。m3t 的 `x3few` 0..0x3FFF 中 0..511 确实写进了 SRAM（有效），512..0x3FFF 写进 NPU/内部区（无效且可能扰动 NPU）。

---

## 3. 条目字段与"硬件比什么"（Q2）

从 24 条 stock 活动 IPv4 5T 条目解出的字段（w0..w15）：

- `w0=ib1`：`0x300000D4`=state3/type0/UDP0/TTL0/ts=0xd4；`0x200080DF`=state2/type0/UDP0/**keepalive bit15=1**/ts=0xdf；`0x100005E7`=state1(UNBIND)/type0/… ；`0x300000E0`… —— bit 布局与上游 `AIROHA_FOE_IB1_*` 完全一致（state=29:28、type=27:25、TTL=24、keepalive=15、ts=14:0）。
- `w1=srcIP, w2=dstIP, w3=(sport<<16)|dport`（orig tuple，host-order u32；如 0x14518176=5201→33142）。
- `w4=ib2`：下行（LAN→WiFi，WED 出口）`0x000B2261`（PSE_PORT=3 GDM3、PSE_QOS=1、NBQ=1、**PORT_AG=0x59**）；上行（→LAN）`0x00FFE224`。
- `w5=w1,w6=w2,w7=w3`（**new tuple = orig**；桥接非 NAT，必须同样填）。
- `w8=w9=0`。
- `w10=data`：下行 `0x0F3F3800`（ACTDP=0x0F、SHAPER=0x3F、CHANNEL=7）；上行 `0x193F2700/0x193F2000`。
- `w11`：低16 vlan1=0；高16 etype：下行 **0x0101**、上行 **0x8410**。
- `w12=dest_mac_hi`, `w13=vlan2|dest_mac_lo<<16`, `w14=src_mac_hi`, `w15=pppoe_id|src_mac_lo<<16`（下行 dest=02:aa:bb:cc:dd:ee, src=02:11:22:33:44:55；上行互换）。

**推断的匹配键（硬件不可直读，据字段语义/取值反推）**：
- 必比：`ib1` 的 **packet type（0=IPv4 5T）+ UDP 位**、**orig 5-tuple（w1,w2,w3）**；很可能还比 `ib1` 的 VLAN_LAYER/VPM/PPPoE/TTL 等（stock 全 0，桥接帧无 VLAN 时也应全 0）。
- **不是**匹配键：`ib2`（w4）、`data`（w10）、`etype`（w11 高16）、MAC（w12..w15）、`new tuple`——依据：stock 的 IPv4 5T 条目 etype=0x0101（≠帧的 0x0800）却命中；上下行同 tuple 条目 ib2/data/etype 完全不同；下行/上行条目 MAC 互换。它们是**出口动作/重写字段**。
- `ib2` 绝不是匹配键（Q2 的回答）；硬件对 **bridged LAN→WiFi** 的 IPv4 流需要：state=2(BIND)（或 3/FIN）、type=0、UDP 位按 TCP/UDP、TTL=0、VLAN_LAYER/VPM/PPPoE=0、orig tuple = 帧 5-tuple、new tuple=orig、w4/w10/w11/w12..15 填 WED/GDM3 出口与 MAC（否则即便"命中"也会被丢/走错口或无法正确重写）。

---

## 4. 状态/有效性与 bit 布局（Q3）

- 状态位 = `ib1[29:28]`；**0=INVALID**（`hwnat_delete_foe_entry` 0x18fcc–0x18fd8 清 state；`FoeDelEntryByNum` 清零；`hwnat_is_entry_valid` 要求 state/type 组合）、**1=UNBIND**（`FoeUnBindEntry` 0x8758–0x8764）、**2=BIND**（`FoeBindEntry` 0x86e4–0x86f0、`FoeAddEntry` 0xa6f8–0xa714、`PpeSetEntryBind` 0x1fff8–0x20018）、**3=FIN/硬件态**（vendor 没有任何写 3 的代码；上游枚举 `AIROHA_FOE_STATE_FIN=3`；stock 中 state3 的是 0x028/0x0e4/0x1b8/0x1fc/0x174 —— 都是刚结束或正在跑的流，且 0x4028 等也在承载 900M 流量）。
- `FoeBindEntry` 的 RMW：`state←2`、`ib1[14:0]←时间戳`（hook 19/25），**仅 index<0x4000 时 setPpeEntry 写回；index≥0x4000 不写**（0x8718–0x8728，`cmp r0,#0x4000; bcs`）。`FoeUnBindEntry` 同理（state←1 + 写回）。`FoeAddEntry` 额外设置：bit31=static（[r4+0xa6]）、bit30=UDP（[r4+0x9c]）、bit29:28=2、bits21:20=VPM、bit24=…、bit7? 等，并清/改 timestamp、`r4+0xb0`（=hash index offset，chained：`idx = hash + [r4+0xb0]`；`hw_nat -x` 即此项）。
- **没有"必须先 UNBIND 才能 BIND"的要求**：state1(UNBIND) 条目在 stock 表中存在（0x01d、0x158，属未完成绑定的流）；stock 条目 state2 与 state3 并存且都承载流量。UNBIND 条目被命中时硬件报 reason 0x0e（"FOE Hit unbind"）→ CPU 走 fast-bind/`PpeTxHandler` 改 state=2。INVALID(0) 不会被命中（否则 stock 的 120 条 state0 陈旧块都会命中）。
- keepalive：`GLO_CFG bit6=1` + `0xe34`（KEEPALIVE UDP/TCP/NTU=1）启用时，硬件会对 state2 条目做 keepalive 并报 0x13/0x14/0x15 给 CPU（`PpeKeepAliveHandler` 0x1c9d0 更新 ts）。stock 的 state2 条目带 bit15=1+ts，state3 条目 bit15=0 —— 属 keepalive 状态位，不是命中前提。
- `TTL` bit24：stock IPv4 5T 条目=**0**；fork `airoha_ppe_foe_entry_prepare` 一律置 1（`AIROHA_FOE_IB1_BIND_TTL`）。对桥接条目应清 0（与 stock 一致），否则命中后会 TTL-1 重写（不一定致 miss，但字段与 stock 不一致，建议对齐）。

---

## 5. vendor init vs fork `airoha_ppe_hw_init`（Q4，具体差异）

vendor `init_module`（HIR=12 路径）实际写：`L2B=0xf7f|0x100000`、`FLOW_CFG=PpeSetFoeEbl` 0x0620b0c0（运行期 0x06BBF7C0）、`TB_BASE=base+entry_len*16384`、`HASH_SEED=0x12345678`、`TB_CFG[5:4]=3`(SEARCH_MISS)、AGE bits 7..11=1、**`0xE38=0x03E80003`（min_packets=1000, delta=3）**、**`0xE3C=0x000F000F`**、**`0xE40=0x0005000F`**、`TB_CFG[13:12]=3`(KEEPALIVE)、**`0xE34=0x01010001`**、**`0xE30=0x00011F40`**、**`0xE2C=0x0FA00FA0`**、**`0xE28=0x001E001E`**、`GLO_CFG` bits{1,8,9,6,15,0}=1 bits{5,4,3,2}=0、`FLOW_CFG` bits19,20、`TB_CFG[3]=1`(80B)、`TB_CFG[26:24]` 按 SRAM 数（EN7523 不写，HW 固定 6@80B/7@64B）、`TB_CFG` bits31/30/29=111（HIR12）、bit28=0、bit27=1、`TB_HASH_CFG |= 1<<24`、`foeHashModeSet(0)`→TB_CFG[21:20]=0,[23:22]=1,[15:14]=0、TB_HASH_CFG[31:28]=3；`SetGdmaFwd(1)`；`FoeDelSramEntryAll()`。

fork M3e `airoha_ppe_hw_init`（EN7523 分支）：
- 写 `GLO=0x00038743`、`FLOW=0x06BBF7C0`、`IP_PROTO_CHK=0x000F000F`、`IP_PROT0=0x04291106`、`IP_PROT1=0x00003A01` —— **与 stock 一致 ✓**
- `TB_CFG=0xEF403FB4` 再 `set ENTRY_SIZE` → **0xEF403FBC**（80B；读回 0xEE403FBC：HW 把 bits26:24 强制为 6=256）—— stock = `0xEF403FB4`（64B、SRAM=512）。**差异 1：entry size 80 vs 64 ⇒ SRAM hash fold 6bit（hash≤0xFC） vs stock 7bit（hash≤0x1FC）；shadow/表布局也不同。**
- `TB_HASH_CFG=0x31003001` —— 与 stock 相同 ✓（注意 0x3001 低 16 位不是 hw_nat init 写的，来源未知，但 stock/fork 相同）
- `TB_BASE = foe_dma + sram*size = foe+0xA000` vs vendor `base + 0x4000*size`（80B: foe+0x140000）—— **数值不同但结合 fork 的 sw 映射自洽**（见 §2.3）；不是 bug，但**导致 m3k–m3t 的 0x8000*size 假设错位**（那才是实验失败的原因）。
- `L2B`：fork 命名掩码得 `0x001D077F` vs stock `0x001B077F`（fork 多 bit18 NO_IP_EN、少 bit17 MC_EN）；`L2B_ETYPE`：fork 写 `PPE_L2B_ETYPE_DEFAULT_MASK`(0x1b)→**读回 0** vs stock `0x3F003F1B`。（m3j 已改 stock 值，仍不中；不是唯一原因。）
- **未写 0xE2C / 0xE30 / 0xE3C / 0xE40**（fork 只写 BIND_RATE 0xE28=0x1e1e 与 UNBIND_AGE 0xE38=0x0001001E）；**0xE38 值与 vendor init 不同**（vendor 0x03E80003）。这些是 bind 限速/aging；BIND_LIMIT 类寄存器若为 0 可能影响硬件 bind/aging 行为（对 7552 上游注释明确"bind limits=0 → 不学习"）。**建议按 vendor init 值补写**（§7 E4）。
- `MIRROR(0xE54)=0x21<<?`：fork 用 `FIELD_PREP(PPE_MIRROR_SPTAG_MASK,0x21)`；vendor init 未列 0xE54（可能默认 0）——核对读回。
- `SetGdmaFwd`：fork 无（vendor 用 ecnt hook 设 GDM 转发）；M3e 已能收包，判定非首因，但可核对。
- `TB_USED(0xE24)`：fork 不读；stock 0x1C/0x4D/0x109（随流量变）。

---

## 6. 帧形状 / ingress 路径（Q5）与"为何 fork 报 0x5195"

- stock：LAN 口是独立 netdev（eth0..eth3，非 DSA），GDM ingress `STAG_EN=0`（`airoha_fe_wr(REG_GDM_INGRESS_CFG(port), dsa)`，stock dsa=false）；RX desc 仍带 SPORT（msg1[24:20]），PPE 看到的是**无 tag** 的原始以太帧。
- fork：DSA conduit（mt7530-compat，MTK tag）。驱动注释称 "PPE module requires untagged packets to work properly and it provides DSA port index via the DMA descriptor"，RX 侧从 desc SPTAG 还原 `dsa_meta`；但 `REG_GDM_INGRESS_CFG(port)=dsa`（`GDM_STAG_EN=1`）——**fork 在 LAN GDM 上使能了 STAG**，而 stock 是 0。若该位使进入 PPE 的帧带 4B MTK tag（或改变 GDM→PPE 的帧格式），PPE 的 L3 解析会错位：可能判成 L2/未知类型 → 不再用 IPv4 5T 的 ht0 hash，而用另一套 hash（DDR 空间 0x4000+、与端口无关！）→ **恰好解释 fork 报 0x5195（0x4000+、对 dport 不敏感）而 stock 报 SRAM 槽**。这是目前对"stock 24/24 命中 ht0、fork 报 DDR 空间奇数"最自洽的解释，但**未直接验证**（需要 E2/E3）。
- 另外 fork 的 VLAN/DSA 处理、`airoha_ppe_foe_set_bridge_addrs`/`ee`、`data->eth` 由 tc-flower 的 ETH_ADDRS 填入（m3f 补丁）等，都不影响上述哈希结论。
- stock 的 `PpeTxHandler` 绑定路径使用 RX 报的 hash（skb+0xb2）；因此**stock 的 RX 报 hash 一定等于 SRAM 槽**。fork 报 0x5195 ⇒ fork 的帧在硬件里走的是**非 IPv4 5T（或不同哈希配置/表）**路径。

---

## 7. 下一步实验（按性价比排序，全部可在 fork 内核/`x3reg` 完成）

**E1（首选）｜把 IPv4 5T 条目放到 SRAM 槽 = vendor ht0 hash（同时写 FE 窗口 + DDR 影子）**
- 实现（~40 行）`vendor_ht0(key)`：`w=ports^srcIP^dstIP; r8=0x34567812^w; fold7(r8)`（fold 见 §2.2；若保留 80B → 用 fold6；更建议同时把 `PPE_ENTRY_SIZE` 改回 64B/`TB_CFG=0xEF403FB4`，让 SRAM=512、hash≤0x1FC）；`V=(fold)<<2`（r4p=0：`GLO_CFG` bit6 保持 1、key[0x5c]=0xffff）；4 路探测 V..V+3（空槽即取）。
- 在 `airoha_ppe_foe_insert_entry` 里：对 pending/ L2 流算 `sw_idx = V`（<512；不再用 RX 报的 hash 作为放置槽），走现有 `airoha_ppe_foe_commit_entry(..., sw_idx)`（sw<512 → 自动写 FE window index=V + DDR 影子 `foe+V*size`）。
- 字段对齐 stock：`ib1`: state=2/3、type=IPv4 HNAPT、UDP 位、**清 TTL(bit24)=0**、VLAN_LAYER/VPM/PPPoE=0、keepalive 按需；`new_tuple=orig`；`ib2/data/etype/MAC` 用 stock 下行值（WED 出口：ib2=0x000B2261→PORT_AG=0x59，data=0x0F3F3800，etype=0x0101）+ WED 字段按实际 WiFi 出口合理填（先只验"能否命中"，出口可临时抄 stock）。
- 判据：`x3rx` 数据帧消失或 reason 改变（0x1f 不走 CPU）；`/proc/interrupts` irq36 速率骤降；`/sys/kernel/debug/ppe/bind` 不再增长；iperf3 下行升至 ≥700M（期望 850–900）。
- 备选最脏版本：把**一条 stock 原样 16 字条目**（对已知 tuple，如 192.168.1.15:5201→tablet:某端口）写入 **全部 512 个 SRAM 槽**（FE index 0..511，同时写 DDR 影子 `foe+0..512*size`），然后用**该固定 dport**（iperf3 `--local-port` 或 `--cport`）打流：若命中 ⇒ 证明 SRAM 表 + ht0 路线正确（再用 E1 的算法定位单槽）。**注意：不要写 FE index ≥512（512..0x3FFF 是 NPU/内部区，m3r 曾因此 17s 崩溃）；m3t 的 16384 槽全写会污染它。**

**E2｜判定 RX hash 语义（关键判别，只读）**
- 固定 source port=5201 的 iperf3，用 `--cport` 改变/固定 dport 各跑一次，抓 `x3rx` 的 hash：
  - dport 变 → hash 变：说明它是 5-tuple DRAM hash（ht2/ht3）。再对**已知 tuple+dport** 用 `FoeHashFun`（脚本 `h1/h3/h4.py` 改 key）算 ht2/ht3 值，与 `x3rx` 比：若 `reported == V+1` 则 reported=DRAM hash0 的 2 路探测第 2 槽；把条目放到 DRAM 表的 `V`、`V+1` 两槽各试一次。放置时必须用 §2.3 的地址式：若保持 fork M3e 映射（shadow `sw=512+(h-0x4000)`、`TB_BASE=foe+sram*size`），硬件地址 = shadow 地址，直接 `commit_entry(sw)` 即可；若改成 `sw=h`，则 `TB_BASE` 必须=`foe+0x4000*size`（vendor 式；80B→foe+0x140000，64B→foe+0x100000），**不要再用 m3k–m3t 的 0x8000*size**。
  - dport 不变 → hash 不变：再换 MAC 对（另一台客户端/改 tablet 侧 MAC）看 hash 是否变；变 ⇒ L2/桥 hash（去找其 k54/k58 来源：可能是 VLAN/etype/SPTAG）；不变 ⇒ 它与 5-tuple/MAC 无关（回退槽/随机），彻底不要在放置条目时使用它。

**E3｜检查 LAN ingress 帧形状（解释"为何不是 IPv4 5T hash"）**
- 只读对比：`x3reg` 读 GDM 相关寄存器（`REG_GDM_INGRESS_CFG`、`EN7523` GDM STAG/MAC 配置）在 fork 与 stock 的值；在 fork 上试把 LAN GDM `GDM_STAG_EN` 清 0（需确认不会破坏 DSA 收包；可只在"非 DSA conduit"或直接对本口测试），或临时让 LAN 侧走非-DSA netdev 做一次对照抓 `x3rx` hash：若 hash 从 0x5195 变成 0..0x1FC 的 4 对齐值 ⇒ 证实 STAG/帧格式导致分类变化。也可用 tc flower 的 `vlan`/`ethertype` 变体探测分类。
- 另可核对 `L2B_CFG`/`L2B_ETYPE` 回 stock 值后 hash 是否变化（m3j 已做，但当时同时改了 TB_BASE；重做一次干净对照）。

**E4｜补齐 vendor init 的 aging/bind 寄存器（低成本，可并行）**
- `x3reg` 写（先读回）：`0xE2C←0x0FA00FA0`、`0xE30←0x00011F40`、`0xE3C←0x000F000F`、`0xE40←0x0005000F`、`0xE38←0x03E80003`、`0xE34←0x01010001`、`0xE28←0x001E001E`；然后跑流看 `0xE24(TB_USED)` 与命中（若 E1 未做，先只观察 TB_USED 是否变化）。同时读回 `0xE54`(MIRROR) 与 fork 写值对比。
- 若 E1 命中后测速不足，再按 stock 逐项对齐 `L2B=0x001B077F`、`L2B_ETYPE=0x3F003F1B`、`TB_CFG=0xEF403FB4`(64B)、`TB_BASE=foe+0x100000`、`PPE_ENTRY_SIZE=64`。

**E5｜确认表"写/读"路径（若 E1 仍不中）**
- 用 `x3reg` 从 FE 窗口读 SRAM 槽 V（`0xF1C=(V<<8)|1` 再读 `0xF20..`）确认 E1 写入的内容与预期一致（对比 vendor `getPpeEntryLocal` 的读法）。
- 用 stock 原样条目 + **同时**写 SRAM（FE index=V）和 DDR 影子（`foe+V*size`），再在全 0 表下注入同一 tuple 的 TCP SYN/数据（`hping3`/`iperf3 --cport` 固定），看 `x3rx`/`ppe/flows` 是否出现 hit（reason 0x1f 不打印时看 `chk`/irq）。

**E6｜若证明"帧被分类为 L2"**：为桥接流建 **type=2 (BRIDGE) FOE 条目**——按 `FoeHashFun` type2（k[0x48..0x53]=MAC 对，k[0x54]/k[0x58]/k[0x5c] 见 §2.2）求 SRAM 槽并写入；同时补 `L2B_CFG`/`L2B_ETYPE`。stock 里没有活动 bridge 条目，属探索性。

---

## 8. 未能确定 / 限制

1. **RX 报的 hash（0x5195…）的精确来源**：未定论。已知其在 DDR hash 空间且恒奇；既可能是 DRAM hash0 的 `V+1`，也可能是帧被非 IPv4 5T 分类后的另一套 hash/回退槽。需 E2 判别（旧记录的"对 dport 不敏感"与"ht2 含端口"冲突，可能是当时 dport 未真正改变）。
2. **硬件实际比较的字段全集**：无法直接读硬件；只能由 stock 条目取值反推（§3）。`VLAN_LAYER/VPM/PPPoE/TTL` 是否参与匹配未证实；`etype/MAC/ib2/data` 判为动作字段（强证据：etype=0x0101≠0x0800）。
3. **为何 fork 的帧在硬件里不用 IPv4 5T hash**：STAG/帧格式假说最自洽但未验证（E3）；也可能是其它未比对的寄存器（aging/bind 类）或 `TB_CFG` 80B/256 配置的影响。
4. `0xE50` 低 16 位 0x3001 的真实来源（bootloader/其它驱动）未查；stock/fork 相同，不影响。
5. `FoeHashFun` 的 mode1/2/3 细节（CRC 路径 `nextCRC32_D16`）未逐行手算（仿真器直接执行原文，结果可信）；DDR 表 hash 的 2 路探测/奇偶推断基于 HT12 配置（shift=0、mode0/3）。
6. EN7523 的 `PSE_HASH_OFS`（`GLO_CFG bit6=1`）在硬件侧取什么值未定：stock 条目对应的 offset=0（k[0x5c]=0xffff），但硬件是否用每包某个 6bit offset 未验证；E1 填满/多槽可规避。

---

## 附：关键地址索引

- `hw_nat.ko`：reason 名表 `.data+0x154..0x1d0`；`PpeRxinfoHandler` 0x18898；`PpeRxHandler` 0x2088c；`PpeFoeEntryHandler` 0x1a114；`PpeTxHandler` 0x21110（绑定写回 `setPpeEntry`@0x21740、`PpeSetEntryBind`@0x21678）；`ppe_rx_fast_bind` 0x20760；`ppe_check_start_to_bind` 0x204d4；`PpeSetEntryBind` 0x1ffb4；`FoeBindEntry` 0x8664；`FoeUnBindEntry` 0x8738；`FoeAddEntry` 0xa5dc（HIR12 哈希分派 0xa94c–0xa970→0xb0b8/0xb324）；`FoeHashFun` 0x97c0；`setPpeEntry` 0xc9d0；`getPpeEntryLocal` 0xca8c；`getPpeEntry` 0xcbf4；`FoeTblClean` 0x8904；`foeHashModeSet` 0x139c；`hwnat_set_hook_ptr` 0x1cb10；`ecnt_driver_ppe_hook_func` 0x414（hook 表 `ppe_hook_funcs` index 2 = `ppeHookAddFoeEntry`）；`hwnat_is_entry_valid` 0x18b58。
- `qdma_lan.ko`：`qdma_int2_rx` 0x36d9c（reason ubfx@0x370f4，rxinfo hook@0x37124）、`qdma_int3_rx` 0x371d0、`qdma_int4_rx` 0x377c4；`qdma_bm_receive_packets_int2/3/4` 0x28b8/0x318c/0x3918。
- `eth.ko`：`eth_rx` 0x26c0（reason@0x2b48）。
- fork：`airoha_regs.h` EN7523 masks（TB_CFG 0x21c→0xe1c、TB_HASH_CFG 0x250→0xe50、RAM_CTRL 0x31c→0xf1c、RAM_ENTRY 0x320→0xf20）；`airoha_ppe.c`: `hw_init`、`foe_get_entry_hash`(2228)、`foe_commit_sram_entry`(2600)、`foe_commit_entry`(2626)、`foe_insert_entry`(3480+)、`AIROHA_FOE_STATE_*`/`IB1` 宏 `airoha_eth.h:457/548..`。
- 复算脚本：`reports/raw/hitcond/{emu2.py,h1..h7.py,h6.py,scan.py}`（`h6.py` 即 24/24 对账）。

---

# Round 2（2026-01-01 02:xx；m3y 设备新证据 + OpenNPU 源码 + 原厂 ethertype 表）

> 新证据：m3y 上 LAN→CPU 帧 `msg1=0x1546d195`（`IP4=1, L4_VALID=1, SPORT=0x14, CRSN=0x0d, hash=0x5195`）；hash 对 dport 不变（58980/38638/47110/58802/57306/51336…全 0x5195）；ARP 也有 hash（0x65e5/0x6a17）；ht0 槽（0x0020/0x0184）+ shadow/FE 写入且回读、TB_CFG=0xEF403FB4(64B)、TB_BASE=foe+0x100000、L2B=0x1B077F、L2B_ETYPE=0x3F003F1B、GLO=0x38743 —— 仍 reason 0x0d、不命中。
> 本轮新增材料：`m3-work/src/OpenNPU/`（OpenNPU v8 源码：`src/platform/en7523/ppe.c`、`src/services/ppe.c`）、原厂 rootfs `userfs/npu_rv32.bin`（62,376B，vendor "Kite" 固件）与 fork 固件（37,080B，OpenNPU）**不是同一个固件**、`hw_nat.ko` 的 `ppe_set_ether_type`/`ecnt_driver_ppe_hook_func`（ethertype 表写入）。

## R2.0 结论（TL;DR）

1. **0x5195 不是任何 `FoeHashFun` 输出**（§R2.2 算过）；而**原厂数据面完全信任 RX 报的 hash**：`PpeTxHandler` 就拿 `skb+0xb2` 的 RX hash 当 FOE 槽做 read-modify-write 绑定，**不重算**；`PpeRxHandler` 也只把 hash 当条目下标（`PpeFoeBase+size*hash`），**不调 `FoeHashFun`**。⇒ stock 的条目在 ht0 槽且能命中 ⇒ **stock 的 RX hash 就是 ht0 槽**；fork 报 0x5195 ⇒ **fork 的帧在硬件里没有走 IPv4 5T 的 ht0 查表**（不是"槽算错"，是"没按 5T 算"）。
2. **最可能的根因（新发现，可直接修）：PPE 的 ethertype 解析表 `0xED0..0xEFC`（16 个 u16 槽）+ 使能位 `0xE8C` 只写了一半。** 原厂 `hw_nat` 用 `ppe_set_ether_type()` 成对写 `0xE8C` 使能位和 `0xED0+4*(idx>>1)` 的 u16 表；原厂列表**恰好**生成 `L2B_ETYPE=0x3F003F1B`（与 stock 读回逐位一致）和 8 个表字（见 §R2.3）。fork 只写了 `0xE8C`（0x3F003F1B，等于只开了槽位 0,1,3,4,8..13），**从未写 `0xED0..0xEFC`**（驱动里只有 `PPE_L2B_ETYPE_IDX` 宏、无人使用；M3e `hw_init` 无任何 0xED0 写）。OpenNPU 源码注释（`src/services/ppe.c:267`）："The PPE walks past an ethertype only if it has been told about it… Without at least the IPv4 slot the PPE cannot reach an IP header, so it cannot match a flow"。⇒ 槽 3 的值若为 0（不是 0x0800），PPE 解析不到 IP 头 → 不会做 IPv4 5T 查表 → 帧落进 **L2B/未分类** 查表 → 报的 hash 是 **L2B 哈希**：按 `L2B_CFG=0x1B077F` 它包含 DMAC/SMAC/VID/PBITS/**SPORT**/**ETYPE**/DSCP、**不含 L4 端口** ⇒ **对 dport 不变 ✓**；ARP 也走 L2B ⇒ **ARP 也有 hash ✓**；不同 ARP 发送者/端口 ⇒ 不同值 ✓；值在 0x4000..0x7FFF 且全奇 ⇒ 与"DRAM 表/2 路探测 V+1"或 L2B 自带槽式一致。
   （唯一反证疑点：msg1 的 `IP4=1/L4_VALID=1` 说明有解析器认出了 IPv4；但该 4bit 组很可能来自 **GDM parser**（`GDM_PARSE0=0x1FB50280`，OpenNPU 也用它调 IPv6 解析），与 PPE 的 L2B ethertype 表不是同一套。**先读 stock/fork 的 `0xED0..0xEFC` 即可一锤定音**。）
3. **第二差异（已确认，零成本）：`FLOW_CFG bit10` 被 fork 自己清掉了。** `hw_init` 先写 `0x06BBF7C0`（stock 值，bit10=1），随后 `airoha_fe_clear(FLOW_CFG, PPE_FLOW_CFG_IP6_6RD_MASK)`；OpenNPU 的 EN7523 已知良好 profile 正是 `0x06BBF7C0`（`src/platform/en7523/ppe.c:21`；INIT 里 "if FLOW_CFG==0 → 写 0x06BBF7C0"）。删掉那条 clear（或最后重写 0x06BBF7C0）并核对读回。
4. **NPU 固件不同**：stock 用 vendor Kite（`/userfs/npu_rv32.bin` 62,376B，字符串含 `npu bridge`、`piNode->foe`、`NPU Wifi ffload`、`Chip id(%x) support NPU Wifi ffload`）；fork 用 **OpenNPU v8.0.0_KITE**（37,080B，取自 EX530v）。OpenNPU 的 `en7523/ppe.c` 明确"**Full PPE register setup is owned by the ARM driver**"，只做：`FLOW_CFG` 置 0x06BBF7C0（仅当为 0）、80B SRAM stage/commit（`EN7523_PPE_ENTRY_SIZE 80u`、index<512）。所以 **不能指望 NPU 固件替 fork 配 ethertype 表/其它 PPE 寄存器**；反过来 stock 的 vendor Kite 固件*可能*在 boot 时替 PPE 配了 ARM 驱动没写的东西（例如 ethertype 表本身！）——这就是为什么 stock 的 0xED0 可能是对的而 fork 是 0。**实验：临时把 stock 的 `npu_rv32.bin`/`npu_data.bin`（从 A 槽 `/userfs/`）拷成 `/lib/firmware/airoha/en7523_kite_npu_{rv32,data}.bin` 重启**，看 hash 是否变成 ht0 小值/是否命中（协议兼容性未知，属高信息量实验，失败可回滚）。
5. 其余待补：`0xE2C/0xE30/0xE3C/0xE40/0xE38`（vendor init 值见 §R2.3）、`0xE84`、`0xE48(DFT_CPORT)`、`0xE54(MIRROR)`、`0xE4C`、`0xED0..`、GDM1 `0x510`（fork=0x7；stock 值待读）——**建议直接在 stock A 槽 `/dev/mem` 全量 dump `0x1FB50E00..0x1FB50EFC` + `0x1FB50510/0x1FB50500`，与 fork `ppe/regs` 逐项 diff**（此前只读过 12 个寄存器）。

## R2.1 Q1：原厂到底怎么用 RX 的 hash（逐指令）

- **`PpeRxinfoHandler`(0x18898)**：只做"拷贝 + 规范化"：msg1→`skb+0xb2..0xb5`；reason=msg1[19:15]、hash=msg1[14:0]；reason∈{0x1b,0x1e} 或 hash==0x7fff 时把 hash 改写为 0x7fff。**不重算**。
- **`PpeRxHandler`(0x2088c)**：
  - hash r6=msg1[14:0]；reason r3=msg1[19:15]；SPORT=msg1[24:20]（0x20c64）。
  - reason≤22 或 ∈{24,25}：`r4 = PpeFoeBase + gPpeFoeSize*r6`（0x209a0–0x209b4）——**直接把 hash 当全表下标**（0..0x7fff；stock 的 FOE 槽 = SRAM hash k，r4=PpeFoeBase+k*64 命中；fork 0x5195→DDR 表空槽）。
  - 绑定/快速路径：`ctx[+0x498]`(BSS) 为 1/3 时 reason==0x0c、为 2 时 reason==0x0d → `ppe_rx_fast_bind(entry, skb)`(0x20760)：只改既有条目的位（`[entry+0xd]` bit1、比对 IP/端口、条件 `set_entry`），不新建槽、**不调 FoeHashFun**。mode≠2 且 SPORT≠0 时 Un-hit 帧只被放行上栈（本帧 SPORT=0x14≠0）；SPORT==0 且 reason∈{0,0x1e} 才走 `ecnt_ppe_rx_handler_hook`。
  - 结尾 `if (hash<0x4000) setPpeEntry(hash, entry)`（0x20e18）——只有 SRAM 区回写；0x5195≥0x4000 不回写。
- **`FoeHashFun` 的唯一数据面调用者是 `FoeAddEntry`**（0xa5dc，HIR12+TB_CFG bit31=1 → ht0 槽，见 §2.2）；`FoeAddEntry` 只被 `FoeAddEntryIoctl`(0x100c4，用户态 `hw_nat -a …`，其 `-x` 即 `[r4+0xb0]` hash index offset) 与 `ppeHookAddFoeEntry`(0x12728，ecnt "driver ppe hook" 的 index 2) 调用。**普通 LAN→WiFi 数据面不走它**。
- **`PpeTxHandler`(0x21110)**（`ra_sw_nat_hook_tx`，eth/qdma/mt_whnat 在 TX 调）：
  - `r7 = skb[0xb2] | ((skb[0xb3]&0x7f)<<8)` = RX 报的 hash（0x211bc–0x211c4）；
  - `getPpeEntryLocal(hash)`(0x211dc) 读条目 → `PpeParseLayerInfo/PpeFillInL2Info/L3Info/L4Info` 按 skb 填条目 → `ppe_check_start_to_bind`(0x205d0 附近) → `PpeSetEntryBind`(0x21678；state=2、ts、static/udp 位、调 `ecnt_ppe_set_entry_bind_hook`) → `setPpeEntry(hash, entry)`(0x21740：shadow+FE window)。
  - 特殊分支 0x21158–0x211b8：若 `[两个全局]!=0 && skb[0xcc]&0x100 && skb[0x10c]==1`，则把 `skb+0xb2/b3/b0` **改写**成 `skb[0x10e/0x112/0x110]` 的值（另一个模块预先算好的 hash/idx 覆盖）。**但默认路径就是"用 RX hash 当槽"**。
  - ⇒ **结论：原厂在 Un-hit 后不重算哈希；`PpeTxHandler` 把条目写到 RX 报的 hash 槽。** 所以 stock 的 RX hash = ht0 槽（与 24/24 对账一致），fork 的 0x5195 只能是硬件对这类帧算了别的哈希/走了别的类。
  - 附带：`getPpeEntryLocal` 对 hash∈[512,0x4000) 直接报错返回 NULL ⇒ 0x5195 只能落在 **DDR 表（hash≥0x4000）**；若 stock 报的真是 ht0 小槽，则不会进 DDR（与 stock DDR 表全 0 一致）。

## R2.2 Q2：0x5195 不是 FoeHashFun；它长什么样

- 不是 ht0/ht1：两者 <<2 且 <0x200（512 项）。不是 IPv4 5T 的 ht2/ht3：它们 `w1=ports` 含 dport，与"多 dport 恒 0x5195"矛盾（实算 0x7d84/0x5c96/0x4144/0x7a28 随 dport 变）。
- 不是 L2(MAC 对) 的 ht2/ht3（k54=k58=0、k5c=0xffff）：`0x4f56/0x54d4/0x593a/0x46b0`（两种 MAC 序、ht2/ht3）；k5c=0 时 `0x4f28/0x54aa`。都不是 0x5194/0x5195。
- **"共同 k54/k58" 也救不了**：把 reported 当 ht2(mode0) 的 `V+1`（V=0x5194/0x65e4/0x6a16），对三个样本分别解出所需的 `fold13(k54^k58)`（线性）：IPv4 0x0f61 / ARP1 0x121d / ARP2 0x168a（MAC 序 host,tablet）；交换序 0x02a0 / 0x1490 / 0x0420（`fold13(x)=(x&0x1fff)^((x>>13)&0x1fff)^(x>>26)`）。ARP1/ARP2 同 etype(0x0806) 却不同 ⇒ 除非它们的 SPORT/DMAC 不同，否则 L2-key ht2 假设不成立 ⇒ **0x5195 的算法/键与 `FoeHashFun` 的 type2 也不一样**。
- 特征归纳（可信）：(a) 是帧的确定性函数（同一 ARP sha 老数据里也是 0x65e5，跨会话一致）；(b) **不含 L4 端口**；(c) 对 ARP 也计算；(d) 全在 0x4000..0x7FFF 且**全为奇数**；(e) 0x5195 对 `GLO_CFG bit6`、`HASH_SEED`、`L2B_CFG` bit17/18、dport 都不变。
- 最符合的是 **L2B（L2 bridge / "class"）哈希**：`L2B_CFG=0x1B077F` 打开 DMAC(bit0)/SMAC(1)/VID(2)/PBITS(3)/**SPORT(4)**/ETYPE(5)/DSCP(6) 入键——没有 L4 端口，ARP 也可算，SPORT/ETYPE/MAC 变化会变；值域 0x4000+奇 与"DRAM 表哈希（2 路探测 V+1）"或 L2B 槽式一致。次选：某个 PSE/"flow hash"（仅用于上报，不是 FOE 槽）。
- 无法从现有 3 个样本给出硬件 L2B 键的逐字节装配（k54/k58 在硬件侧应装的是 {VID,PBITS,SPORT,ETYPE,DSCP}，而 `FoeAddEntry` 软件侧只从描述符拿 u16+u32）；**建议在设备上做受控采样**（§R2.5 E2）用差分确定键。

## R2.3 Q3/Q4：为什么 fork 的帧不算 IPv4 5T —— 缺失的初始化

### (1) **PPE ethertype 表 `0xED0..0xEFC` 未编程（首要嫌疑）**

原厂 `ppe_set_ether_type(idx, enable, outer, ethertype)`（hw_nat 0xc7c4）：
`0xE8C` bit(idx or idx+16) = enable；`*(u32*)(0xED0 + 4*(idx>>1))` 的 u16（`16*(idx&1)` 位移）← ethertype。
`ecnt_driver_ppe_hook_func`（0x414，0x668–0x7a4）按下面列表调用它（`outer=1` 为 VLAN 外层槽，`outer=0` 内层槽；TCSUPPORT_CDS=0 时 IPv4/IPv6 才写）：

| idx | ethertype | 使能(inner/outer) | | idx | ethertype | 使能(inner/outer) |
|---|---|---|---|---|---|---|
| 0 | 0x8100 | 1/0 | | 9 | 0x8863 | 1/1 |
| 1 | 0x88A8 | 1/0 | | 10 | 0x8021 | 1/1 |
| 3 | **0x0800** | 1/0 | | 11 | 0xC223 | 1/1 |
| 4 | 0x86DD | 1/0 | | 12 | 0xC057 | 1/1 |
| 8 | 0xC021 | 1/1 | | 13 | 0xC023 | 1/1 |

⇒ 使能位 = bits 0,1,3,4,8..13 + 外层 8..13+16 = **0x3F003F1B**（= stock 读回值，逐位吻合！）。
⇒ 表字（0xED0 起 8 个 u32，低 16=偶槽、高 16=奇槽）：
`0xED0=0x88A88100`、`0xED4=0x08000000`（槽 3=0x0800）、`0xED8=0x000086DD`、`0xEDC=0`、
`0xEE0=0x8863C021`、`0xEE4=0xC2238021`、`0xEE8=0xC023C057`、`0xEEC=0`（槽 2/14/15 未使能；槽 2 的旧值/`GDM_BASE>>16` 读 stock 确认）。
**fork：`airoha_ppe.c` 只写 `0xE8C`（且当前树还写的是 DEFAULT 0x1b；m3j 起设备上为 0x3F003F1B），整个树里 `PPE_L2B_ETYPE_IDX` 无任何使用、无 0xED0 写。** 若 0xED0 槽 3 不是 0x0800 ⇒ PPE 不能识别 IPv4 ⇒ 不进 5T 查表（OpenNPU `src/services/ppe.c:267-312` 的原话与默认表可作旁证：默认就是槽 0=0x8100,1=0x88A8,3=0x0800,4=0x86DD）。

### (2) **`FLOW_CFG bit10` 被 fork 清掉**（0x06BBF3C0 vs stock 0x06BBF7C0）

`airoha_ppe.c` EN7523 分支末尾（非 v1 通用尾巴）：
`airoha_fe_clear(eth, REG_PPE_PPE_FLOW_CFG(i), PPE_FLOW_CFG_IP6_6RD_MASK);`
早先写 0x06BBF7C0（bit10=1）后被它清成 0x06BBF3C0。stock 读回 0x06BBF7C0；OpenNPU EN7523 profile 也是 0x06BBF7C0。**删掉该 clear 并核对读回**（该位在 EN7523 的真实含义未必是 "IP6_6RD"）。

### (3) 其它可能还没对齐的 PPE/GDM 寄存器（stock 值多数未 dump，需补读）

- 0xE2C BIND_LIMIT0=0x0FA00FA0、0xE30 BIND_LIMIT1=0x00011F40、0xE3C BND_AGE0=0x000F000F、0xE40 BND_AGE1=0x0005000F、0xE38 UNB_AGE=0x03E80003（vendor init 值；fork 当前：0xE38=0x0001001E、0xE2C/E30/E3C/E40 未写）。
- 0xE48 DFT_CPORT：vendor `ppeHookSetPpePort`（hook 28）在参数==5 时写 **0x5500**；OpenNPU `ppe_qdma_config` 写 1280(0x500) 或 349440(0x55500)（"Where an unmatched packet goes"）；fork 未写（0）。含义是"未命中包的默认去向/CPORT"，可能是"不命中也送 CPU"的来源，需读 stock。
- 0xE84（vendor `PpeRegDump` 会读，fork 既没定义也没写）、0xE4C、0xE54 MIRROR（fork 写 0x21 相关，vendor init 不写）、0xED0..、`0x1FB50510`(GDM1 STAG/CPORT)=fork 0x7、`0x1FB50500` GDM1_FWD_CFG（OpenNPU 的 `ppe_qdma_config` 会写 GDM1/2/4 FWD_CFG：低 16 位像 {port,v2,v3,v4}，即 GDM→PPE/QDMA 端口映射；fork 的 GDM1_FWD_CFG 由 `airoha_set_gdm_port_fwd_cfg` 写，值需与 stock 比）。
- 结构上"查表/分类"的开关就这些：`FLOW_CFG`(IP4_NAPT/NAT/L2_BRIDGE/DSLITE/…)、`IP_PROTO_CHK`+`IP_PROT0..3`、`L2B_CFG`、**`L2B_ETYPE`+`0xED0` 表**。前两组已与 stock 相同；L2B_CFG 同；差的就是 ethertype 表（与 bit10）。

### (4) 帧形状/入口（补充）

- fork LAN→CPU 帧：`SPORT=0x14`（MTK/DSA 端口 4）、`IP4=1,L4_VALID=1`、payload 是纯 IPv4 TCP（`45 00 05 dc…`）；GDM1 `0x510=0x7`（`CPORT_TX_STAG_EN|CPORT_RX_STAG_EN|GDM1_RX_LAN_SPORT`，即 GDM 取 tag 并记 SPORT）；清 bit0 会让 tag 留在帧里（LAN 全坏），说明 STAG 处理是**正确**的、PPE 看到的是无 tag 帧。⇒ 帧形状不是问题；差异在解析/分类配置。
- 注意 `PpeRxHandler` 对 Un-hit 的 SPORT≠0 分支**不做任何处理**，所以 fork 这边"不命中"不会由 hw_nat 触发 `FoeAddEntry`；原厂同理，绑定靠 TX 路径。

## R2.5 下一批实验（按性价比）

**E1（首选，1 次读 + 1 次写）｜读取并编程 PPE ethertype 表**
1. 只读对照：在 **stock A 槽**（telnet root + `/dev/mem`/devmem）读 `0x1FB50ED0, ED4, ED8, EDC, EE0, EE4, EE8, EEC`（及 `0x1FB50E48, 0x1FB50E84, 0x1FB50E54, 0x1FB50E2C..E40, 0x1FB50500, 0x1FB50510`）；在 **fork** 上用 `x3reg`（或加 debugfs 打印）读同样 8+ 字。期望：stock = §R2.3 那 8 个字；fork `0xED0..=0`（或错值）。
2. fork 上先 `x3reg` 写 8 字（或直接改驱动，见下），保持 `L2B_ETYPE=0x3F003F1B`；跑 iperf3 -R 抓 `x3rxa`：
   - hash 从 0x5195 变成 **4 对齐 <0x200**（ht0 槽）或直接命中（x3rxa 消失/reason 变） ⇒ 证实。
3. 驱动改动（`airoha_ppe_hw_init` EN7523 分支，L2B_ETYPE 之后）：
```c
/* PPE ethertype walk table (0xED0..): must match stock L2B_ETYPE=0x3F003F1B */
static const u32 x3_ethtbl[8] = { 0x88A88100, 0x08000000, 0x000086DD, 0,
                                  0x8863C021, 0xC2238021, 0xC023C057, 0 };
for (i = 0; i < 8; i++) airoha_fe_wr(eth, PPE_L2B_ETYPE_IDX(0, i*2), x3_ethtbl[i]);
/* + remove the FLOW_CFG IP6_6RD clear */
```
（`PPE_L2B_ETYPE_IDX(_n,_i) = base+0x2d0+((_i/2)<<2)`，即 0xED0+4*(idx/2)；按 u32 一次写 2 槽。）

**E2｜若 E1 后仍不中，做"原样 stock 条目"判别 + 受控采样**
- 用 `/tmp/stock_foe.bin` 里某条 **字节原样** 64B 条目（如 k=0x28：`300000d4 c0a8010f c0a8018f 14518176 000b2261 …`，tuple 192.168.1.15:5201→192.168.1.143:33142），把它同时写到 SRAM 槽 V=ht0(该 tuple)=0x28（FE index 0x28）与 DDR 影子 `foe+0x28*64`；用 `iperf3 -R --cport 33142`（或 `--local-port` 使其 dport=33142）打同一 flow：命中 ⇒ 我们自己的条目构造/字段有差（对比 `new_tuple`/TTL/etype/state/ts）；不中 ⇒ 分类/表仍未对（→ E3/E4）。也可"填满 512 个 SRAM 槽（只写 0..511，**不要**写 512..0x3FFF=NPU 区）"排除哈希/偏移因素。
- 受控采样定 0x5195 的键：主机（192.168.1.15）用 scapy 发一批**只改一个字段**的帧（经 LAN→X3→tablet）：① 固定 IPv4/TCP tuple，只改 dport（预期若为 L2B 哈希则不变）；② 只改 sport；③ 只改 sip/dip；④ 只改 SMAC/DMAC（发给 tablet 的 MAC vs 广播）；⑤ 只改 ethertype/带 VLAN tag（0x8100/0x88a8）；⑥ 换 LAN 口/SPORT（0x10..0x14）；⑦ ARP 不同 sha。抓 `x3rxa` 的 msg1：看 hash 随哪些字段变 ⇒ 直接读出 L2B 键字段与顺序（并可与 `L2B_CFG` 位逐一关掉验证）。

**E3｜若 hash 变成 ht0 但仍不中（条目匹配/状态）**
- 对比 fork 条目 16 字与 stock 同 tuple 条目逐字节（`ppe/bind`/`raw` debugfs 或读 FE index V 的 16 字）；重点 `w5..w7`（new tuple 是否=orig）、`w11` etype（stock IPv4 5T=0x0101，不是 0x0800！fork prepare 写 `l2->etype = ETH_P_IP`）、`ib1` state/keepalive/ts、`w0` 的 bit24 TTL=0。先做"原样 stock 条目"实验（E2 第一项）再改构造。

**E4｜补寄存器（可与 E1 并行）**
`x3reg`/驱动：`0xE2C←0x0FA00FA0`、`0xE30←0x00011F40`、`0xE3C←0x000F000F`、`0xE40←0x0005000F`、`0xE38←0x03E80003`；读 stock 的 `0xE48/0xE84/0xE54/0xE4C` 后照抄；核对 `FLOW_CFG` 读回 = 0x06BBF7C0。

**E5｜（可选，高信息量）换回 stock 的 vendor NPU 固件**：把 stock A 槽 `/userfs/npu_rv32.bin`+`npu_data.bin` 拷到 fork `/lib/firmware/airoha/en7523_kite_npu_{rv32,data}.bin`（备份原 OpenNPU 文件），重启看 `x3rxa` hash/命中。若 vendor Kite 固件在启动时配置了 ARM 驱动没写的 PPE 状态（ethertype 表/其它），这一换即可复现 stock 行为；若固件不兼容（mailbox/协议），回滚即可。**注意**：OpenNPU `en7523/ppe.c` 只接受 80B SRAM API、只写 FLOW_CFG；且当前 fork 走的是 64B+FE 直写（已绕开 NPU SRAM API），换固件不影响该路径。

**E6｜若确认是 L2B 类**：按 L2B 键（DMAC/SMAC/VID/PBITS/SPORT/ETYPE/DSCP）在硬件报的 hash 槽建 **type=2 BRIDGE 条目**（DRAM 表：`TB_BASE+(h-0x4000)*64`）并配好 `L2B_CFG/L2B_ETYPE/0xED0`；注意 m3g 的 "A" 实验曾把 L2B 条目绑在 rep 槽(0x5195) 但当时 `L2B_ETYPE=0`、未写 0xED0、L2B_CFG 也是 fork 值，**当时的否定结果不能算数**。

## R2.6 仍未确定

1. fork 当前 `0xED0..0xEFC` 到底是 0 还是 bootloader 已填（决定 ethertype 假设是否成立）；以及 msg1 `IP4/L4_VALID` 究竟由 GDM parser 还是 PPE 填（若来自 PPE 则说明 ethertype 表可能已生效，需转向 E2/E3）。
2. 0x5195 的精确键/算法（L2B 键的 6 字节装配、或 PSE hash）；需 E2 采样或对 vendor Kite 固件做 RISC-V 反汇编（本机无 riscv objdump/capstone；可后续用 Ghidra/REA 或装工具；`userfs/npu_rv32.bin` 里有 `piNode->foe`/`npu bridge` 字符串，值得看它是否给 WiFi 包写 `foe` 索引）。
3. stock 未 dump 的寄存器值（0xE2C..0xE48、0xE84、0xED0..、GDM1_FWD/STAG）。
4. `PpeTxHandler` 特殊分支（skb+0x10e/0x110/0x112）来源模块未定位（不影响主结论：默认用 RX hash）。


# Round 3（验证）

**Round 2 的"PPE ethertype 走查表"结论已被设备实验证实**：m3z/m3f 补上 8 字表（0xED0..0xEEC）+ 7523 不清 FLOW_CFG 的 IP6_6RD 后，**命中发生**：`x3rxa` 的 RX hash 由 0x5195 变成 0x45c1（不再走 L2B 哈希）；按 ht0 槽 V 绑定的流 `flows`=`hash=01fc/0100/01c8/004c BND IPv4 5T`；iperf3 -R 稳态 **940–942 Mbps**（原厂 897–932，M3e 404–640）。详见 `M3_acceptance.md §19`、`benchmark.md §11`。
（说明：0x5195→0x45c1 说明 RX 报的 hash 仍 ≠ ht0 槽 V——修好后它仍是别的值/另一套；最终实现仍按 `V = 4*fold7(0x34567812 ^ ports ^ dip ^ sip)` 提交 + 4 槽探测，用 `sw_idx=V` 绑到 SRAM（FE 窗口 index=V）+ shadow。）
