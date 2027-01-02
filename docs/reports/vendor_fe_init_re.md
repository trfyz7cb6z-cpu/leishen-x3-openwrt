# 原厂 EN7523 eth/FE/PPE 初始化与 RX 描述符布局逆向（为何 fork 的 FOE 条目从不命中）

> task-17（vendor-fe-re）；2026-12-31 18:0x–19:3x。只读主机侧分析（未动设备/未重编）。
> 证据：原厂模块 `x3_rootfsA/lib/modules/{eth,fe_core,qdma_lan,qdma_wan,hw_nat,lro_*,npu,swnat,mt_whnat}.ko`（全部带符号表）；
> 反汇编 `arm-openwrt-linux-muslgnueabi-objdump -dr`（临时目录 `/tmp/x3re/`）。所有"地址"均为模块内偏移（.text）。
> 既有报告：`reports/ppe_hash_re.md`（§1/§2）、`offload_experiments_m3f_m3g.md`、`ap_l2_offload_design.md`。本文补充/修正如下。

## 0. 结论（TL;DR，按重要性）

1. **PPE（FOE）寄存器只有 `hw_nat.ko` 在写**：`eth.ko`/`fe_core.ko`/`qdma_lan.ko`/`qdma_wan.ko` 对 FE 窗口 0xe00–0xe8c **零访问**（它们只碰 0x400–0x600（GDM/MAC/ratelimit）、0x1204+（GDM3/HSGMII 计数）、0x2004（accounting）、0x5a4（hwnat_ds_offload 门控，eth.ko）、0x2610（macEN7512STagEnable）等）。**"原厂 FE/eth 驱动先做一套 PPE 初始化"并不存在**；fork 直接照抄 hw_nat 初始化结果（dump 值）在方向上是正确的。
2. **X3 的寄存器 dump 属于 HIR=12 路径，而不是 hw_nat §2 假设的 HIR=10**（新发现，见 §3）：`init_module` 在 HIR=10 时**明确清 TB_CFG bit30**（0x3ff0 `bic r1, r0, #0x40000000`）且不写 TB_HASH_CFG；在 HIR=12 时置 bit30、GLO_CFG bit16/17、`TB_HASH_CFG |= 0x01000000`、`TB_HASH_CFG[31:28]=3`。fork dump `TB_CFG=0xef403fb4`（bit31=1,bit30=1,bit29=1）、`GLO_CFG=0x38743`（bit16,17=1）、`TB_HASH_CFG=0x31003001`（bit24=1,[31:28]=3）**三项都指向 HIR=12**。→ 之前"EN7523 = HIR=10"的推定应作废；后续 A/B 假设要按 HIR=12 语义。
3. **TB_BASE（0xe20）语义与 fork 不一致（最可疑、可用 1 次寄存器写验证）**：vendor `TB_BASE = base + entry_len×16384 = base + 0x140000`（`init_module` 0x3f28：`r1=[r6+28](=80); r3=[r5+28](=base); r1 = r3 + (r1<<14)`），且分配大小 = `entry_len×(N+16384)`（`dma_alloc_from_coherent`，N=[cfg+12]）；fork 写 `TB_BASE = foe_dma + 512×80 = +0xA000`。结合分配大小与 hash 空间（DRAM hash=0x4000..0x7fff=16384 个槽）可推出唯一自洽的硬件寻址式：**DRAM 槽地址 = TB_BASE + (hash − 0x8000)×entry_len = TB_BASE − 0x140000 + h×80**（即 DRAM 表在 TB_BASE 之前 1.25MB；TB_BASE 本身对应 hash=0x8000；分配尾部 0xA000=512 条是 SRAM shadow）。**检验**：若硬件是 `TB_BASE + h×80`，fork 现状（TB_BASE=+0xA000、槽写在 +0xA000+h×80）应已命中——实测不中，反证不是该式；若是 `TB_BASE+(h−0x4000)×80`，fork 的槽地址 = TB_BASE+h×80 也不对（差 0xA000 起步）→ 从不命中，与全部实测吻合。
   → **实验 E1（一次写，先读回 0xe20 应为 0x83e0a000）**：`0xe20 ← 0x83f4a000`（= 当前 TB_BASE + 0x140000 = foe_dma+0x14A000）。这样硬件 DRAM 槽 h 的地址 = 0x83f4a000+(h−0x4000)×80 = **0x83e0A000+h×80 = fork 现有 shadow 的 DRAM 条目地址**（无需改内核即可验证！）。备选 `0xe20 ← 0x83f40000`（vendor 字面 base+0x140000；此时命中需 fork 把 DRAM shadow 改写到 foe_dma+h×80）。
4. **RX 描述符 msg1 布局与 fork 完全一致**（vendor 侧逐位确认，见 §4）：**hash/FOE 槽 = msg1[14:0]（0x7fff=无效）**；**reason/CRSN = msg1[19:15]**（5 bit，位置 15..19）。vendor 也是先 `ubfx #15,#5`（`eth_rx` 0x2b48）与 `(byte2&0xf)<<1 | byte1>>7`（`PpeRxinfoHandler` 0x188f4-0x18904），并把 4 字节 msg1 **拷进 skb 私有区 skb+0xb2**（`PpeRxinfoHandler`，hook `ra_sw_nat_hook_rxinfo`；qdma 以 `0x7275` magic + `&desc->msg1`(=desc+4) + len=4 调用，0x37060-0x37148）。→ 掩码解码不是问题。
5. **vendor 用的 reason 值**：`0x0e`(14)=HIT_UNBIND（`PpeRxHandler` 0x20a00 `cmp r1,#14` 的 fast-bind 路径）；`0x1b`(27)/`0x1e`(30) 在 `PpeRxinfoHandler` 里与 `hash==0x7fff` 同样走"特殊"分支（把 hash 字段替换成 `gPpeFoeNum-0xc001`）；`0x0d`(13) 在 hw_nat 的其它流程（entry 生命周期）中处处出现。fork 观测到的 `reason=0x0d`（LAN→CPU 未命中）与 `hash=20885`（=0x4000+4501）都落在 vendor 的合法编码里 → **"LAN→CPU 帧报 0x0d 且 hash 有效"是正常现象**（表示 miss 但给了 hash 槽），不解释为解码错。
6. **vendor 安装条目的路径**（与 ppe_hash_re §2 B 一致）：所有条目写都经 **FE 窗口 0xf1c/0xf20**（`sramSetOneEntry` 0xc988 / `sramSetEntryValue` 0xc898 / `ppeSetDualEntry` 0xcdc0；`0xf1c = (index<<8)|3`、`0xf20..` 写 20 个 32 位字），**从不 memcpy 到 TB_BASE 内存**；另维护软件 shadow（`getPpeEntryLocal`/`getPpeEntry` 0xcbf4 走 FE 窗口读）。条目 index 域 16 位（bits 23:8）→ 0x4000.. 的 DRAM 槽可寻址。硬件"命中槽"= hash 值，而 vendor 的软件哈希（`FoeHashFun` 0x97c0）输出 **0x4000+（14 位哈希，按类型做 `<<1`/`<<2` 对齐）** → 与 RX desc 上报的 15 位 hash（0x4000..0x7fff）同空间。
7. **新嫌疑（与 §0.3 并列）**：fork 的软件哈希 `airoha_ppe_foe_get_entry_hash()` 的混合函数与 vendor `FoeHashFun` 完全不同（vendor：`w1^w2^w3` + `HASH_SEED` 旋转(仅 mode==0) + 14 位折叠 + `<<1/<<2` 对齐；fork：`(hv1&hv2)|(~hv1&hv3)`、rotl8、xor、`&0x3fff`），且 fork 从不做对齐位移。**若硬件查表哈希= vendor FoeHashFun**，则 fork 自己算的槽（589/870/11178 等）全错；而"按 RX desc 上报槽绑定"是否等于查表槽，要用 §6 的复算脚本验证（`FoeHashFun` 可移植到 ~40 行 C）。

## 1. FE/PPE 寄存器访问机制（证据）

- 原厂内核导出 `get_frame_engine_data(addr)` / `set_frame_engine_data(addr,val)`（所有模块都 `U`，定义在 4.4.115 built-in；`/tmp/stkA_vmlinux.bin` 里可见字符串）。**addr 约定 = 0xbfb50000 + FE offset**（`fe_core.ko:fe_reg_read` 0xbd08: `add r0,#0xbf000000; add r0,#0xb50000`；`fe_reg_write` 0xc260 同；`fe_reg_modify_bits` 0xc26c 生成掩码后同基址）。
- `hw_nat.ko:RegModifyBits(r0=addr, r1=val, r2=shift, r3=width)`（0xc414）：`mask=((1<<width)-1)<<shift; r5 = r0 - 0x81000000; v = get(r5); v = (v&~mask)|((val<<shift)&mask); set(r5, v)` → **RMW 走 `0x3eb5xxxx` 形式**（0xbfb5xxxx − 0x81000000；两种地址在 accessor 里等效）。
- 注意：`TB_BASE`(0xe20) 与 `L2B`(0xe88) 的写用 `0x3eb5xxxx` 形式；`TB_CFG/TB_HASH/GLO_CFG/HASH_SEED/...` 用 `0xbfb5xxxx` 形式（同函数内并存，纯属地址数值差异，不影响语义）。
- `hw_nat` init 里直接 `set_frame_engine_data(0xbfb50e1c, …)` 的有 0x3fd4..0x4104 等；其余经 `RegModifyBits`。
- 原厂 `eth.ko` 对 0xe00–0xe8c 无访问；**唯一的例外外围**：`eth.ko:eth_rx`（0x26c0）在 0x2b48 `ubfx r3,r3,#15,#5` 读同一个 reason 字段；`eth` 还有 `hwnat_ds_offload_*` 读写 0xbfb505a4。

## 2. vendor PPE 初始化序列（`hw_nat.ko:init_module` 0x1a84–0x4508；HIR=10/12 分叉已标注）

按执行顺序（地址 → 操作，已由逐条指令跟踪核对）：

| # | 地址 | 操作 | 含义/字段 |
|---|---|---|---|
| 1 | 0x3990 | `set(0xe88, 0xf7f)` | L2B_CFG：HIR10/12 → `r7(=0x7f)|0xf00`；非 10/12 → 0x77d；HIR12 另 `|0x100000` |
| 2 | 0x39a8 | `PpeSetFoeEbl(1)` | 写 0xe04：base `0x0620b0c0`（HIR≠1/3）+ bit16 保留 |
| 3 | 0x39b0–0x39f0 | `dma_alloc_from_coherent(dev, (N+16384)*entry_len, …)` | **FOE 表分配**（N=[cfg+12]；entry_len=[cfg+28]∈{64,80}）；见 §5 |
| 4 | 0x3a2c–0x3a3c | `set(0xe20, [r8+28])` | 非 HIR10/12 的 TB_BASE（=基址，不加偏移） |
| 5 | 0x3b18 | `set(0xe44, 0x12345678)` | HASH_SEED ✔ fork 同 |
| 6 | 0x3b70–0x3b7c | `TB_CFG |= 0x30` | SEARCH_MISS=3 ✔ |
| 7 | 0x3b94..0x3c0c | `RegModify(0xe1c, 1, shift=7/8/9/10/11, 1)` | AGE 位 7..11 置 1 |
| 8 | 0x3bdc | `RegModify(0xe38, 3, 0, 8)` | 低 8 位=3 |
| 9 | 0x3bc4 | `RegModify(0xe38, 1000, 16, 16)` | 高 16 位=1000 |
| 10 | 0x3c3c/0x3c54 | `RegModify(0xe3c, 0xf, 0/16, 15)` | 0xe3c 两段=15 |
| 11 | 0x3c6c/0x3c84 | `RegModify(0xe40, 5/0xf, 16/0, 15)` | 0xe40：低 15 位=15，高 15 位=5 |
| 12 | 0x3ca0 | `RegModify(0xe1c, 3, 12, 2)` | KEEPALIVE=3 |
| 13 | 0x3cb8/0x3cd0/0x3ce8 | `RegModify(0xe34, 1, 0/16/24, …)` | 0xe34 三段=1 |
| 14 | 0x3d00 | `RegModify(0xe30, 1, 16, 8)` | — |
| 15 | 0x3d18/0x3d30 | `RegModify(0xe2c, 0xfa0, 0/16, 14)` | 0xe2c = 4000/4000 |
| 16 | 0x3d48 | `RegModify(0xe30, 0x1f40, 0, 14)` | 0xe30 低=8000 |
| 17 | 0x3d5c | `set(0xe28, 0x1e)` | 0xe28 ← 30 |
| 18 | 0x3d8c/0x3da4/0x3dbc/0x3dd4 | `RegModify(0xe00, 1, shift=1/8/9/6, 1)` | GLO_CFG |= bits 1,8,9,6 |
| 19 | 0x3dec/0x3e04/0x3e1c/0x3e34 | `RegModify(0xe00, 0, shift=5/4/3/2, 1)` | GLO_CFG &= ~bits 5,4,3,2 |
| 20 | 0x3e64 | `RegModify(0xe00, 1, 0, 1)` | GLO_CFG |= bit0 |
| 21 | 0x3e54 | `RegModify(0xe00, 1, 0, 1)`（HIR≠12 路径） | （同上；HIR12 跳过本块） |
| 22 | 0x3e7c/0x3e94 | `RegModify(0xe04, 1, 20/19, 1)` | FLOW_CFG |= bits 20,19 |
| 23 | 0x3eb8 | `RegModify(0xe04, 1, 17, 1)`（**仅 HIR≠12**） | FLOW_CFG |= bit17（HIR12 跳过） |
| 24 | 0x3f08–0x3f20 | `TB_CFG |= 8` | ENTRY_SIZE=1（80B）✔ |
| 25 | **0x3f28–0x3f40** | `set(0xe20, [r5+28] + ([r6+28] << 14))` | **TB_BASE = base + entry_len×16384 = base+0x140000**（HIR10/12 路径） |
| 26 | 0x3f60–0x3f70 | `RegModify(0xe28, 0x1e, 16, 16)` | 0xe28 高 16 位=30 |
| 27 | 0x3fb0–0x3fc0 | `RegModify(0xe00, 1, 15, 1)` | GLO_CFG |= bit15 |
| 28 | 0x3fd4/0x3ff0/0x400c | `TB_CFG |= 0x80000000`；`TB_CFG &= ~0x40000000`；`TB_CFG |= 0x20000000` | bit31=1；**bit30=0（仅 HIR≠12）**；bit29=1 |
| 29 | 0x4070–0x408c | `TB_CFG[2:0] = 4`（16384）| 按配置的 DRAM 条目数分支（0..4） |
| 30 | 0x4094–0x40ac | `GLO_CFG |= 0x40` | bit6（PSE_HASH_OFS 位）✔ fork dump 有 |
| 31 | 0x40b4–0x40cc | `TB_CFG |= 0x3000` | KEEPALIVE 再置 3 |
| 32 | 0x40d0–0x40e8 | `TB_CFG &= ~0x10000000` | bit28=0 |
| 33 | 0x40ec–0x4104 | `TB_CFG |= 0x08000000` | bit27=1 |
| 34 | 0x4124–0x41a8 | TB_CFG 条目数分支（1024/2048/4096/8192/16384） | SRAM 条目数编码（bits26:24） |
| 35 | 0x420c–0x4290（**仅 HIR=12**） | `RegModify(0xe00,1,16,1)`；`RegModify(0xe00,1,17,1)`；`TB_CFG |= 0x40000000`；`TB_HASH_CFG |= 0x01000000`；`foeHashModeSet(0)`→`TB_HASH_CFG[31:28]=3`、`TB_CFG[21:20]=0,[23:22]=1,[15:14]=0` | **HIR12 专有** |
| 36 | 0x3fa4 | `FoeDelSramEntryAll()` → 0x3ed4 注册 hook、`SetGdmaFwd(1)`、返回 | 尾段 |

**fork 与 vendor 最终值对照**（fork 值来自 dump/代码；vendor 值按上述序列推算）：

| 寄存器 | vendor（HIR=12 路径） | fork 写入 | 判断 |
|---|---|---|---|
| 0xe00 GLO_CFG | bits{0,1,6,8,9,15,16,17} = 0x00038743 | 0x00038743 | **一致**（dump 正好含 bit16/17 → HIR12 证据）；**bit10(0x400) vendor 全模块无写者** → 见 §7 E4 |
| 0xe04 FLOW_CFG | `PpeSetFoeEbl`: 0x0620b0c0 | 0x06bbf7c0（dump） | dump 多出 bits（26,25,23,21,...）→ 运行时其它路径/配置；fork 用 dump 值可接受 |
| 0xe08/0xe0c/0xe10/0xe14/0xe18 | `setup_ip_chk`: 0x000f000f / 0x04291106 / 0x00003a01 | 同 | **一致** |
| 0xe1c TB_CFG | HIR12: bits31/30/29=111, bit28=0, bit27=1, SEARCH_MISS=3, KEEPALIVE=3, AGE bits7..11, ENTRY_SIZE=1, SRAM=7?, DRAM=4 → `0xef403fbc` | 0xef403fbc | **一致**（bit30=1 也是 HIR12 证据） |
| 0xe20 TB_BASE | **base + 0x140000**（16384×80） | **foe_dma + 0xA000**（512×80） | **不一致 0x136000 ← 重点嫌疑** |
| 0xe44 HASH_SEED | 0x12345678 | 0x12345678 | 一致 |
| 0xe50 TB_HASH_CFG | HIR12 init 仅 `|= 0x01000000` + `[31:28]=3` → **0x31000000** | 0x31003001（dump） | 低 16 位 `0x3001`（bits13:12=3, bit0=1）**不是本模块 init 写的** → 来源不明（旧版 hw_nat/built-in/其它）→ 见 §7 E3 |
| 0xe88 L2B | 0xf7f（HIR10/12） | 0x001d077f（dump） | dump 多 bits16,18,19,20；vendor 的 `foeHashL2bSmacEn/foeHashTlsTypeSet` 只改 bits1/8/9/10 → 高位来自别的路径；已 A/B 过多种 L2B 值不中（见 m3f/m3g 报告） |
| 0xe8c L2B_ETYPE | `ppe_set_ether_type` 运行期写 | 0x1b→读 0 | 非根因（匹配 ethertype 用 L2B_ETYPE，fork 写 0 表示匹配所有？待定） |
| 0xf1c/0xf20 | 写条目窗口（index<<8\|3 / cmd 7 双写；读用 \|1） | fork 仅 SRAM 提交用（sw<512） | 与 §3/§6 关联 |
| 0xe24 TB_USED | vendor 读（PpeCleanUsedFoeCnt/PpeRegDump） | fork 未读 | 建议读回确认学习是否发生 |
| 0xe28/e2c/e30/e34/e38/e3c/e40/e48/e54/e58 | 见上表（BIND_LIMIT/AGE/KEEPALIVE/每类 lifetime 等） | fork 仅写部分 | 低嫌疑（生命周期/限速，不影响首次命中） |

## 2b. EN7523（HIR=12）SRAM 条目数：vendor **不写 TB_CFG[26:24]**（硬件默认 256@80B）——解释 fork 的 "wrote 7, read 6"

- `init_module` 0x3490 起：`GET_HIR; cmp #12; beq 34dc`；在 34dc：`r1=[r6+16]`（配置的条目数编码）；**r1==7 → 0x43f8：`[cfg+20]=512`，`printk("EN7523 PPE SRAM HW default setting is 256 at 80byte, no need to set by sw")`**；**r1==6 → 0x4494：`[cfg+20]=256`，`printk("EN7523 PPE SRAM HW default setting is 512 at 64byte, no need to set by sw")`**；之后直接跳过 TB_CFG[26:24] 的编程（rodata：`EN7523 PPE SRAM HW default setting is 256 at 80byte, no need to set by sw` @ .rodata.str1.4+0x814；`...512 at 64byte...` @ +0x860）。
- 即：**HIR=12（EN7523）时 TB_CFG[26:24] 由硬件固定为默认（80B 条目时=256 条；64B 时=512 条），软件写 7(=512@80B) 无效/被忽略**。fork 的 dmesg `SRAM size mismatch: wrote 7, read 6` 正是此因：读回 6（=256 条 @80B 默认），而 fork 仍按 512 条做 sw↔hw 映射（SRAM 槽 0..511）。
- **影响**：fork 的 `hw_to_sw_idx/sw_to_hw_idx` 假设 SRAM=512：对 **DRAM** 槽（hw 0x4000+h → sw=512+h）本身仍自洽（只影响 sw 标号，shadow 偏移 = 512*80+h*80）；但对 **SRAM** 槽（hw 0..255 真实只有 256 条）→ sw 0..255 正确、256..511 不会被硬件报；另 `airoha_ppe_foe_get_entry_hash()` 的 `hash += sram_entries(512)` 与硬件槽空间（0x4000 起）完全不同。→ 建议把 fork 的 `sram_entries` 按硬件实际（256，80B）对齐或按 HIR=12 语义处理（后续修正项）。

## 3. HIR（硬件版本 ID）判定：X3 = HIR=12（修正既有假设）

- `GET_HIR` 是 built-in 导出函数（各模块 `U GET_HIR`）。`init_module` 多次 `bl GET_HIR; cmp r0,#10/#12` 分叉（0x3e48/0x3e98/0x3ebc/0x3ec8/0x414c/0x420c/0x4250…）。
- **硬证据（比 dump 更直接）**：`init_module` 里 "EN7523 PPE SRAM HW default setting is 256 at 80byte…" 这条消息只在 **`GET_HIR == 12`** 分支（0x3494 `cmp r0,#12; beq 34dc` → 34e8 `cmp r1,#7` → 0x43f8）里打印，字符串本身写明 EN7523 → **EN7523 = HIR=12**（确定）。
- **HIR=10 路径**在 0x3ff0 明确 `TB_CFG &= ~0x40000000`（bit30 清 0）；且无 `TB_HASH_CFG` 写、无 `GLO_CFG` bit16/17。
- **HIR=12 路径**（0x420c 起）：`GLO_CFG |= bit16`（0x4220）、`|= bit17`（0x4238）、`TB_CFG |= 0x40000000`（bit30=1，0x4258 附近）、`TB_HASH_CFG |= 0x01000000`（0x4274–0x4290）、`foeHashModeSet(0)`（`TB_HASH_CFG[31:28]=3`、`TB_CFG[21:20]=0,[23:22]=1,[15:14]=0`）。
- **fork 的 dump（来自 X3 原厂运行态 devmem）三项特征全部指向 HIR=12**：`TB_CFG=0xef403fb4` bit31=1/**bit30=1**/bit29=1；`GLO_CFG` bit16,17=1；`TB_HASH_CFG` bit24=1、[31:28]=3。→ **X3（EN7523）走 HIR=12 分支**；`ppe_hash_re.md §2` 的 "EN7523=HIR=10" 结论应更正。影响：`0xe04` bit17 在 HIR12 下不写（dump 却有 bit17=1 → 运行时其它路径写的，说明 dump 是运行态而非纯 init 态）；`TB_HASH_CFG` 的期望 init 值是 `0x31000000`，dump 的 `0x31003001` 多出的 `0x3001` 来源不明（见 §7）。

## 4. RX 描述符 msg1 布局（vendor 逐位确认）

- 调用链：`qdma_lan.ko:qdma_int2_rx`（0x36d9c）在 0x37060-0x37148：`hook = ra_sw_nat_hook_rxinfo`；若非空：`hook(skb, 0x7275, &desc->msg1 /* desc+4 */, 4)`（0x37124-0x37148）。qdma_lan/qdma_wan/eth 都调用该 hook；hw_nat 的 `ecnt_hwnat_ety_init`（0x21f78/0x21f7c）把它接到 **`PpeRxinfoHandler`（0x18898）**。
- `PpeRxinfoHandler(skb, magic, ptr, len)`：
  - `strh magic, [skb,#0xb0]`；magic 集合判定（0x7275 | 0x7277..0x727a / 0x7280 之类）后 **`memcpy(skb+0xb2, ptr, 4)`**（0x188e4–0x188f0）→ 把 RX desc 的 **msg1 原样 4 字节**存到 vendor skb 私有区（skb+0xb2..0xb5；vendor 4.4 内核/补丁在 skb 尾部留了私有字段）。
  - 随后解码（0x188f4-0x18904）：`r3 = ((msg1>>16 & 0xf) << 1) | ((msg1>>15) & 1)` = **msg1[19:15]**（5 位 reason）。
  - `0x18914-0x18924`：`r2 = (msg1 & 0xff) | ((msg1>>8 & 0x7f) << 8)` = **msg1[14:0]**（15 位 hash）；`cmp r2, 0x7fff`。
- `PpeRxHandler`（0x2088c，`ra_sw_nat_hook_rx`）再次从 skb+0xb2 解码：`0x209ec-0x20a04` 解 reason 并 **`cmp r1, #14`（0x0e = HIT_UNBIND）** 进入 fast-bind；`0x20a60+` 按 hash 对齐读条目字段。`eth.ko:eth_rx`（0x2b48）也 `ubfx #15,#5` 读 reason。
- `PpeRxinfoHandler` 的"无效 hash"路径（0x1892c-0x18954）：当 `reason ∈ {0x1b,0x1e}` 或 `hash==0x7fff` 时，把 hash 字段覆写为 `(gPpeFoeNum - 0xc001) & 0x7fff`（`gPpeFoeNum` 是全局 FOE 条目数；0x18998 reloc）。→ 观测到的 `reason=0x1e, hash=512` 正是这个特殊分支（vendor 认为 hash 不可用，替换成内部值）；它**不是**普通 miss 帧。
- 结论：**fork 的 `hash=msg1[14:0]`、`reason=msg1[19:15]`、有效 hash=0x4000..0x7fff（DRAM 槽）、0x7fff=无效** 全部与 vendor 一致；**NY 观测到的 LAN→CPU 帧 `reason=0x0d`（13）、hash≈0x4000+h 是 vendor 编码里的正常 miss 形态**。

## 5. 表内存与 TB_BASE（vendor 语义 vs fork）

- 分配（`init_module` 0x39ac–0x39f0）：`r7 = [cfg+12] + 16384`；`size = [cfg+28] * r7`（`[cfg+28]`=entry_len 80）；`dma_alloc_from_coherent(dev, size, &dma_handle, ...)`。即 **一次连续 coherent 分配 = entry_len × (N + 16384)**（N=[cfg+12] 是配置的额外条目数，对应 SRAM 条目数一类；若 N=512 → 16896×80 = 1,351,680B = 0x14A000）。
- 另有 `__kmalloc(r7*4)`（0x3a4c-0x3a58）作为每条目 4 字节的辅助数组（shadow/valid 位图一类）。
- **TB_BASE（0x3f28-0x3f40）= `[ppe_ctx+28] + entry_len × 16384`**（HIR10/12）；非 HIR10/12 路径（0x3a2c-0x3a3c）= `[ctx+28]`。
- 所以 **vendor 的 TB_BASE 指向分配块内偏移 0x140000 处**（= 1.25MB 处），与 fork 的 `foe_dma + 0xA000`（40KB 处）差 **0x136000**。
- 两种合理解读（本报告不能单独判定，需实验）：
  - **(a) 硬件 DRAM 表基址 = TB_BASE**：那 vendor 的表在 base+0x140000，接下去 16384 条目需要 0x140000 字节 → 总需 0x280000，而分配只有 0x14A000（N=512 时）——**除非 N=16384**（即 [cfg+12]=16384，总 0x280000）。若 N 实际=16384，则 vendor 布局 = [0..0x140000)=16384 条（SRAM/其它）+ [0x140000..0x280000)=16384 条（DRAM，TB_BASE 指向它）。**这与 fork 的布局（512 条 + 16384 条，TB_BASE 指向 DRAM 部分起点）在结构上完全一致**，只是 fork 用 512 而非 16384 作为前段大小 → **TB_BASE 应 = foe_dma + 0x140000**（若硬件按 TB_BASE+h*80 访问 DRAM 槽）。
  - **(b) 硬件 DRAM 表基址 = 分配基址（base）**、TB_BASE 另有用途（如 SRAM shadow）→ 则 fork 的 0xA000 也无意义，但硬件读 base+h*80 → fork 的 DRAM 槽写在 sw=(512+h) → base+(512+h)*80 偏差 512×80=0xA000 → fork 需把 DRAM 条目改写到 base+h*80。
  - 无论 (a)/(b)，**fork 当前 `TB_BASE = base+0xA000` + DRAM 写 `base+(512+h)*80` 的组合都不对应 vendor 的任一种自洽布局**（(a) 时 TB_BASE 偏 0x136000；(b) 时写入偏 0xA000）。
- **实验 E1（首选，1 次写）**：`0xe20 ← 0x83f40000`（`foe_dma=0x83e00000` 时 = base+0x140000）。再跑流量看命中（`x3l2dbg` 停 / bind 不涨 / irq36 降 / 吞吐跳 / `0xe24` 变化）。若命中 → 改 fork `TB_BASE = foe_dma + PPE_DRAM_NUM_ENTRIES*80`。
- **E1b**：若 E1 不中，试 `0xe20 ← 0x83e00000`（=base，解读 (b)）+ 在 userspace 把 DRAM 条目也写到 base+h*80（或先仅观测）。

## 6. vendor 哈希（`FoeHashFun` 0x97c0）与"槽"语义（供复算）

- 入口 `FoeHashFun(key*, 0, hash_type)`；`key+0x64`=type。**type2/3（L2/HNAPT）与 type0（IPv4 5T）**：输入字（`w1,w2,w3`）：
  - type0/3：`w1 = ports`（`(sport<<16)|dport` 之类）、`w2=dest_ip`、`w3=src_ip`（均为网络序字）；type3 且 `key[0xc]!=0` 时 `w1 = key[0xc]<<16 | key[0xe] | 0x5a00`（NAT 变形）。
  - type2（L2）：`w1,w2,w3` 由 `key+0x48..0x53`（12 字节 MAC 对）拼成（3×32 位）。
- 混合：`h = (w1&w2)|(~w1&w3); h = rotl8(h); h ^= w1^w2^w3; h ^= h>>16`（与 fork 的 `get_entry_hash` 前半相同！）。
- 模式/种子：`shift = TB_CFG[19:16]`；mode 取 `TB_CFG[21:20]`（type0）或 `TB_HASH_CFG[31:28]`（type3）；**仅 mode==0 时** `r8 = HASH_SEED ror 24`（seed=0x12345678 → 0x34567812）；`h ^= r8`；再移位/折叠。
- 折叠：`r3 = (h>>13) & 0x1fff; r2 = h & 0x1fff; r2 ^= h>>26; r3 ^= r2; r4 = (h_lo16? ^ r3) …; r4 <<= 1 (type2/3) 或 <<2 (type0)`；`r4 += 0x4000`（DRAM）→ 返回 **0x4000..0x7fff**，且 **type2/3 槽为偶数、type0 槽为 4 的倍数**。
- `FoeHashFun` 随后用 `getPpeEntry(r4)` 探测：空槽→返回 -1（不可用），已有条目→逐字段比对 8 个 dword（命中→继续；不匹配→`r4++`，最多探 r7 次：type2/3=2 次、type0=4 次；绕回→-1）。→ **vendor 的"槽"由软件哈希决定并线性探测；硬件查表也按该哈希**。
- **对照观测**：fork 观测到多次 `hash=20885`（0x4000+4501，**奇数**）与 `16773`（0x4000+389，奇数）——若它们是 L2/type2 的哈希结果，应为**偶数**（`<<1`）；为奇数说明：要么该帧的 hash 是 type0/其它路径（`<<2` 应为 4 的倍数：4501 不是 4 的倍数；389 也不是），要么 **RX desc 里的 hash 不是 `FoeHashFun` 的输出**（例如是硬件的内部原始哈希/学习槽）。→ **必须用 §7 E2 复算**：把 vendor 的 `FoeHashFun` 用 C 实现（~40 行，输入=条目的 orig tuple/MAC 对 + 当前 TB_CFG/TB_HASH_CFG/seed），对同一 flow 算出槽，与 `20885` 比较；若相等，则硬件上报的就是查表槽（此时"按上报槽绑定"应当命中，需查其它环节）；若不相等，则 fork 绑定在了错误槽（应绑定到软件 `FoeHashFun` 槽）——**这就是 900 追因的关键判定**。
- fork 的 `airoha_ppe_foe_get_entry_hash`：`(hv1&hv2)|(~hv1&hv3); rotl8; ^=hv1^hv2^hv3; ^=>>16; &0x3fff; +512` —— 与 vendor 的差别：无 seed 旋转（fork mode=0 时也不加）、无 `<<1/<<2` 对齐、折叠方式不同、且返回 sw 空间（`512+hash`）而非硬件槽空间（0x4000+）。**即便"按 fork 软件哈希槽"也必然与硬件不一致**（M3f/M3g 的 `swh=589` 等已证不中）。

## 7. 为什么从不命中：最可能的原因 + 下一步实验（按性价比排序）

1. **E1｜TB_BASE 重定位（§5；首选）**：先读回 `0xe20`（应 0x83e0a000）与 `0xe24 TB_USED`；然后写 **`0xe20 ← 0x83f4a000`**（+0x140000）。若「DRAM 地址 = TB_BASE+(hash−0x8000)×80」为真，则 fork 的现有 DRAM shadow（0x83e0A000+h×80）立即成为硬件 DRAM 表 → 命中（x3l2dbg 停、bind 不涨、irq36 降、吞吐跳）。不中再试 `0x83f40000` / `0x83e00000`。
2. **E2｜软件哈希复算**：实现 vendor `FoeHashFun`（IPv4 5T 与 L2 两种），对同一 flow 算出槽；与 RX desc 上报 hash（20885 等）和 fork 绑定槽（5013 等）比对。若不等 → fork 改成用 vendor 哈希计算槽并用 **FE 窗口** 安装（或按 vendor 语义写 TB_BASE+… 的 DMA 表）。
3. **E3｜TB_HASH_CFG 低 16 位（`0x31003001` vs `0x31000000`）**：HIR12 init 只产生 `0x31000000`；dump 的 `0x3001` 来源不明。试 `0xe50 ← 0x31000000`、`0x31010001`、`0x31003001`（现状）；每次配合 E1。
4. **E4｜GLO_CFG bit10（0x400）**：vendor 所有模块从未置 bit10；dump `0x38743` 含 bit10。试 `0xe00 ← 0x38343`（清 bit10）——若它正是硬件"PPE 使能/某模式"位且状态不一致，可能解释全部不中。
5. **E5｜条目安装路径**：vendor 全部条目写走 **FE 窗口 0xf1c/0xf20**（含 DRAM index 0x4000+，`0xf1c` bits23:8 可寻址）；fork 对 sw≥512 只写 DMA shadow。m3g 已试 FE 窗口写 20885/4501/5013 不中——但若 E1/E2 表明槽/基址有误，那几次"不中"不构成结论：**先 E1/E2 定槽，再用 FE 窗口写正确槽**（并把 `0xf1c` 的写成功/读回校验）。
6. **E6｜两阶段（add→bind）**：vendor `FoeAddEntry` 先在 `FoeHashFun` 槽建条目（state=UNBIND/learned），`FoeBindEntry` 再读改写为 BIND；fork 直接写整条 BIND 条目到空槽。若硬件要求先有 UNBIND 学习态才接受 BIND，可试：先写一条 state=UNBIND/0 的条目（同一槽）→ 再写 BIND 条目。
7. **E7｜确认表已使能/学习发生**：读 `0xe24 TB_USED`（vendor 用它判断表占用）；若恒 0 → 说明硬件根本没在表里学/写（结合 E1）。

## 8. 可复用的证据索引（供下一步）

- 反汇编产物：`/tmp/x3re/{eth,fe_core,qdma_lan,qdma_wan,hw_nat,lro_*,npu,swnat,mt_whnat}.dis`（`-d`）与 `{qdma_lan,eth,hw_nat}.dr`（`-dr`，含 relocate 名）。
- 关键地址：`hw_nat.ko`：`init_module` 0x1a84（PPE init 段 0x390c–0x43f4）；`PpeRxinfoHandler` 0x18898；`PpeRxHandler` 0x2088c；`FoeHashFun` 0x97c0；`FoeAddEntry` 0xa5dc；`setPpeEntry` 0xc9d0；`sramSetEntryValue` 0xc898；`sramSetOneEntry` 0xc988；`getPpeEntry` 0xcbf4；`hwnat_set_hook_ptr` 0x1cb10；`ecnt_hwnat_ety_init` 0x21d24。
- `qdma_lan.ko`：`qdma_int2_rx` 0x36d9c（rxinfo 调用 0x37060–0x37148）；`RegModifyBits` 0x11290。`fe_core.ko`：`fe_reg_read` 0xbd08 / `fe_reg_write` 0xc260 / `fe_reg_modify_bits` 0xc26c。`eth.ko`：`eth_rx` 0x26c0（reason 0x2b48）。
- 全局符号：`get/set_frame_engine_data`（built-in 导出）；`gPpeFoeNum`、`Ppe*`/`Foe*`（hw_nat）；`ra_sw_nat_hook_*`（built-in 指针，hw_nat 的 `ecnt_hwnat_ety_init` 填充）。

## 时间/限制

- 已做：10 个 stock 模块全量反汇编 + 常量/寄存器地址扫描（0xbfb5xxxx 与 0x3eb5xxxx 两种形式）；hw_nat `init_module` 的 RegModifyBits/set_FE 序列逐条还原（40 次 RMW + 直接写）；HIR10/12 分叉定位；RX desc 解码函数（PpeRxinfoHandler/PpeRxHandler/eth_rx）逐位确认；TB_BASE 公式与分配大小；FoeHashFun 输入/混合/折叠/对齐要点；hook 表（hwnat_set_hook_ptr / ecnt_hwnat_ety_init）名字映射。
- 未做（受时间限）：`FoeHashFun` 全分支逐指令复算脚本；`gPpeFoeNum` 初值与写入点；`[r5+28]`/`[r6+12]` 的确切来源（前段 0x1a84–0x390c 的配置解析）——不影响 E1/E2 的执行；stock built-in（vmlinux）中的 `get/set_frame_engine_data`、`ra_sw_nat_hook_*` 本体未反汇编（无符号表）。

---

## 附：E1 实测回填（18:27–18:35，`offload_experiments_m3f_m3g.md §8`）

- 在 M3e 上按本报告 E1 写入 `0xe20 ← 0x83f4a000`：基线 477/503 → 442/551/303 Mbps（无提升），`ppe/bind`=0；约 1–2 分钟后设备无 oops 地重启（重启后 M3e 完好，postcheck 41/41）。
- **更正**：本报告 §4 的 E1 推导有算术误——DRAM 槽地址式是 `TB_BASE + (hash−0x4000)×80`（vendor `TB_BASE=base+0x140000` ⇒ `base+hash×80`）；代入 fork 原值 `TB_BASE=0x83e0a000` 得 `foe_dma+(hash−0x4000+512)×80`，恰为 fork shadow 的 sw=(hash−0x4000+512) ⇒ **fork 原 TB_BASE 已自洽，不是根因**；写 0x83f4a000 反而让硬件地址 = shadow+0x140000（越出 DMA 缓冲），疑致复位。**E1 已否决。**
- 仍有效的结论：X3=HIR=12（SRAM 硬件固定 256 条；fork 写 512 被忽略→读回 6）；vendor 经 FE 窗口 0xf1c/0xf20 写条目；`FoeHashFun` 输出 0x4000+偶数(或 4 对齐) 与实测奇数 20885/16773 不符 → RX `hash` 字段语义/来源是最大疑点；HIR=12 的 init 只出 `0x31000000`（0xe50 的 `0x3001` 低 16 位来源未明）等次要项保留。
