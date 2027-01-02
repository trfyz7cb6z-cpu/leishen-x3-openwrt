# 第二轮 900 追因：PPE/FOE 命中诊断与加速器实验（m3f/m3g 测试内核，未发布；设备已恢复 M3e）

> 时间 2026-12-31 16:56–17:47。目标：找到 EN7523 上 AP 桥接/路由硬件 offload 不生效的根因，或找到绕开 CPU 的路径。
> 设备：X3，M3e 基底 + 测试内核 m3f/m3g（均已回退；最终设备 = M3e `out/`，postcheck 41/41）。
> 产物：`patches-m3d/experiments/`（`x3reg.c`/`x3reg.ko` 寄存器读写模块、`rw.sh`/`fewrite.sh`/`ab.sh`/`l2b2.sh`/`l2meas.sh`、`x3-offload-experiments.patch` = m3g 树 vs 基线 的完整 diff 170 行，含 M3e 补丁全部 hunk + 实验 hunk）；`reports/ppe_hash_re.md`（新增 §2 Addendum：原厂 `hw_nat.ko` `FoeHashFun`/`setPpeEntry` 反汇编分析）；`reports/whnat_vendor_analysis.md`、`wed_tx_analysis.md`、`ap_l2_offload_design.md`、`mt7915_whnat_tx_design.md`、`ap_cpu_profile.md`。

## 1. 工具与测试内核

- **x3reg.ko**（`patches-m3d/experiments/x3reg.c`）：`insmod x3reg.ko off=<FE偏移> [val=<值> wr=1]` → `ioremap(0x1fb50000,0x2600)` 读/写并打印 old/new；`rw.sh` 包装。可在不重刷的情况下 A/B 任意 FE/PPE 寄存器（无 `/dev/mem`、无 devmem）。
- **m3f 内核**（Image `48831409…`；`x3-offload-experiments.patch`）：① `airoha_ppe.c` tc-flower 非 v1 分支从 `FLOW_DISSECTOR_KEY_ETH_ADDRS` 填 `data.eth`（此前 EN7523 上 tc **IPv4** 规则必然 `-EINVAL "Invalid ether addr on flow replace"`，只支持 L2 规则——这是一个真实缺陷）；② `ppe/x3test` debugfs u32 旋钮：bit0=L4 流绑定到**软件 hash 槽**(`airoha_ppe_foe_get_entry_hash`)而非硬件上报槽，bit1 同理 L2；③ 调试打印 `x3dbg: chk sw=`/`l2match rep= swh= use=`/`l4match`。
- **m3g 内核**（`0c222f54…`）：在 m3f 上加 `x3rx: q= hash= reason= len= macoff= d=<12B>` 每帧打印（限速）与 `x3dbg: l2key src= dst=`。
- 两次测试镜像均只用于实验：`m3-work/m3f`、`m3g`（rootfs = m3e）。**最终设备已重刷 M3e**（`out/`：KernelB.pad `71409a4f…`、RootfsB.pad `fcadef48…`；postcheck 41/41），测试内核与 tc 规则/寄存器改动全部丢弃。

## 2. 寄存器基线（x3reg 实读，`0x1fb50000` + 偏移）

| 寄存器 | 偏移 | 早初始化后（无 tc 规则） | 触发 offload setup 后 |
|---|---|---|---|
| PPE_GLO_CFG | 0xe00 | 0x0002070f | **0x00038743**（bit0 EN、bit6 PSE_HASH_OFS=1） |
| PPE_FLOW_CFG | 0xe04 | 0x00000000 | 0x06bbf3c0（vendor 写 0x06bbf7c0，bit10 读回 0） |
| PPE_IP_PROTO_CHK | 0xe08 | 0 | 0x000f000f |
| PPE_TB_CFG | 0xe1c | 0x87c0f000 | **0xee403fbc**（写 0xef403fbc：SRAM 项 7→硬件改 6；DRAM 项 4；ENTRY 80B；hash mode 0） |
| PPE_TB_BASE | 0xe20 | 0 | 0x83e0a000（= foe_dma 0x83e00000 + 512×80） |
| PPE_TB_USED? | 0xe24 | 0 | 0 |
| PPE_HASH_SEED | 0xe44 | 0 | 0x12345678 |
| PPE_TB_HASH_CFG | 0xe50 | 0x3001 | **0x31003001**（按原厂真实布局 = SRAM_TABLE_EN bit0 | SRAM_HASH1_MODE 3 | DRAM_HASH1_EN bit24 | DRAM_HASH1_MODE 3；**bit16 DRAM_TABLE_EN=0**） |
| PPE_L2B | 0xe88 | 0x10f03 | **0x001d077f**（DMAC/SMAC/VID/PBITS/SPORT/ETYPE/DSCP + TLS_DIS×3 + ETYPE_BLIST + NO_IP_EN + BC_EN + SECOND_VLAN_EN；原厂 HIR=10 写 0xf7f） |
| PPE_L2B_ETYPE | 0xe8c | 0 | 0（驱动写 `PPE_L2B_ETYPE_DEFAULT_MASK`=0x1b，读回 0） |
| PPE_RAM_CTRL / RAM_ENTRY | 0xf1c / 0xf20 | 0x8001ff00 / 0 | 同（原厂写 FOE 条目的 FE 窗口，fork 仅 sw<512 用） |

- 关键点：**fork 的 vendor 寄存器块只在 offload setup（flowtable/tc 绑定）时才写**；AP 模式无 tc 规则时 PPE 仍是"早初始化"值（TB_CFG 0x87c0f000 等），此时 FOE 表根本没按 vendor 方式配置。加 L2 tc 规则后才出现 dmesg `Setting up PPE offload` / `Configuring PPE 0 … SRAM size mismatch: wrote 7, read 6`。

## 3. RX 描述符与 reason/hash 实测（m3g `x3rx`）

- LAN→CPU 数据帧（host 192.168.1.15 → 表 192.168.1.143，TCP，len=1500）：**reason=0x0d（FOE_UNHIT）恒定**；`hash` 字段：数据流 **20885**（=0x4000+4501；映射 sw_idx=5013=0x1395），另一条流 16773（sw 901）。其他流量：32349、25291、26085、32767(reason 0x7)、512(reason 0x1e) 等。
- **20885 在多次 iperf3 -R（不同 dport）间保持不变** → 该字段/哈希对 dport 不敏感；poke `HASH_SEED(0xe44)=0` 后仍为 20885；清 `GLO_CFG` bit6 后仍为 20885。
- `hash=512, reason=0x1e` 的帧（11 次）不在 [16384,32768) 空间 → 掩码/字段含义仍有疑点。

## 4. A/B 实验与结果（AP 模式，平板 5G，iperf3 -R 6–8s；命中判据：speed 跳升 / irq36 下降 / `chk sw=` 停 / l2match 停）

| # | 实验 | 结果 |
|---|---|---|
| A | tc **L2** flower（MAC 对 02:11:…→02:aa:…→redirect phy1-ap0，`in_hw`） | 流 `BND L2B`（ib2=0x261 data=0x7f3800 ch=7 nbq=1 fp=3 = WED 输出）；`l2match rep=5013 swh=589`；绑定到 rep 槽（`ppe/bind` 01395 BND L2B，etype=00c1）→ **帧仍 hash=20885 reason=0xd 走 CPU，无命中**；445–530Mbps |
| B | 绑定到**软件 hash 槽**（x3test=2 → swh=589） | 每帧重复 commit（bind 涨到 20），speed 降到 ~400，**仍无命中** |
| C | L2B(0xe88) 取值矩阵（`l2b2.sh` 实际生效的 9 个值：0x1d077f 现 / 0x1d075f / 0x1d071f / 0x1d070f / 0x19075f / 0x1d0707 / 0xf7f vendor / 0x703 / 0x70f） | 全部无命中（speed 390–530、irq36 ~25–30k/8s、chk 仍满） |
| D | TB_HASH_CFG/TB_CFG 矩阵（B1 bit16=0x31013001；B2 +bit8；B3 TB_CFG=0xaf403fbc；B4 hash 模式 3/1/3；B5 0xe070c000；B6 TB_CFG 3/1/3 单改） | 上报槽随配置改变（5013→288→4885→2427），**仍无命中**（370–595Mbps，噪声内） |
| E | tc **IPv4 5T** flower（src_mac/dst_mac + ip_proto tcp + src_ip 192.168.1.15 + dst_ip 192.168.1.143 + src_port 5201 + dst_port <data>） | 修 `data.eth` 后规则可下（`in_hw`），生成 `BND IPv4 5T`（ib2=0x261 data=0x7f3800 ch=7，WED 输出）；`l4match rep=5013 swh=11178 use=5013` → 提交到 rep 槽 → **帧仍 FOE_UNHIT（hash=20885），无命中** |
| F | IPv4 流提交到 swh（x3test=1；swh=11178/870） | `ppe/bind` 出现 `BND IPv4 5T` 于 swh 槽 → **仍无命中**（chk 持续、speed 无变化） |
| G | FE 窗口写条目（`0xf20..0xf6c` 20 字 + `0xf1c=(index<<8)|3`），index=20885/4501/5013 | 写被接受（读回 bit0 自清，cmd 生效）→ **无命中**；随后 0xf1c 又回到 0x8001ff00（其他写入者） |
| H | CPU 侧：rps_cpus=1/2、flow_offloading 关、napi_threaded | 均在噪声内（m3g 调试内核 430–470；M3e 无调试打印时 500–640） |

> 注：`l2b.sh`（第一次 L2B 矩阵，含 0xf7f/0xf5f/0x1d075f/0x1d070f/0x19077f/0x703 等）在 m3g 刷机后运行，当时 `/tmp/rw.sh` 已被清空 → poke 实际未生效，其结果作废；上表以 `l2b2.sh`（`/tmp/rw.sh` 重新上传后、9 个值全部实际写入并打印 old/new）为准。

**结论（本轮）**：即使把 **类型正确的 IPv4 5T 条目**（orig/new tuple 与帧完全一致）放在**硬件自己上报的槽**（20885→sw 5013）上，硬件仍回报 FOE_UNHIT；放到驱动软件哈希槽（870/11178）也不命中。所以问题不在（只是）"L2B 类型不匹配"或"槽算法不同"，而是 **硬件查表槽/表访问/条目有效性三者之一与驱动假设不符**：
1. 上报的 `hash`（20885…）可能不是查找槽（或是 auto-learn/其它字段）；
2. 或硬件查的 DRAM 表不在驱动写的 `ppe->foe`/TB_BASE（0x83e0a000）位置 / 需要 FE 窗口(0xf1c/0xf20)写入；
3. 或条目需要某些驱动没写的字段/状态（如 sport、PSE_HASH_OFS 偏移、timestamp/state 编码）。

## 5. 原厂 `hw_nat.ko` 反汇编线索（`reports/ppe_hash_re.md §2` 摘要）

- `FoeHashFun`(0x97c0) = 哈希+线性探测：type0/3 → IPv4 5T（w1=sport|dport<<16、w2=src_ip、w3=dst_ip；域不同走 0x9d9c/0xa2fc）；**type2（L2 bridge）只哈希 12 字节 MAC 对**（0x9eec）；mode 选择：type0→TB_CFG[21:20]，type3→TB_HASH_CFG[31:28]；shift=TB_CFG[19:16]；mode0 才用 `HASH_SEED`（0x12345678→ror 24）。
- HIR=10 索引：`0x4000 + ((hash ^ ...) << 1)` → **偶数**；而实测 20885/16773 为**奇数** → 推测走了 `PSE_HASH_OFS`（GLO_CFG bit6=1）分支，用 descriptor 提供的 hash 偏移（+0xb2）。清 bit6 实测 hash 未变（该推论未证实）。
- 原厂**写 FOE 条目 = 影子表 memcpy + FE 窗口 `0xf20` 写 20 字 + `0xf1c=((index<<8)&0x00ffff00)|3`**；`FoeBindEntry` 是"读条目→改 state→写回"。fork 对 sw≥512 只 memcpy 到 DMA 影子，从不走 FE 窗口（实验 G 已按此补写，仍未命中——说明还缺别的条件）。
- 原厂 HIR=10 的 L2B=0xf7f；fork 读回 0x1d077f（多了 ETYPE_BLIST/NO_IP_EN/BC_EN/SECOND_VLAN_EN，少 bit11）——单项改动均未命中（表 B），但未与原厂完整初始化序列对齐。

## 6. 下一步（若继续攻 900）

1. **收尾原厂 hash/安装路径 RE**（最有希望）：转录 `FoeHashFun` 的 type1/2 模式分支与 `0xa428` 末段；确定 RX desc `hash/reason` 掩码在 vendor `eth.ko/qdma_lan` 里的位置；对照原厂 `PPE` 初始化的完整寄存器序列（尤其 TB_BASE、GLO_CFG bit6、L2B、TB_HASH_CFG、HASH_SEED），逐项与 fork 对齐后 A/B。
2. **FE 窗口写入 + 正确条目**：用 `fewrite` 在"上报槽"（20885）与 SRAM 槽上分别写 L2B/IPv4 条目并配合"读→改 state→写回"的 bind 模拟（FoeBindEntry 方式），排除"硬件只认 FE 窗口写入"的可能。
3. **不依赖 FOE 的 CPU 旁路**：按 `mt7915_whnat_tx_design.md` / `ap_l2_offload_design.md`，在 eth RX 或 bridge 处截获 LAN→STA 帧 → 批量直发 WDMA（跳过 bridge+mac80211+AQL），预期省 8–10µs/帧（理论上限 ~1Gbps），但工程量 300–600 行且需处理加密/txfree/A-MSDU，风险较高。
4. 兜底：保持 M3e（AP 下行 500–640、上行 590–620），或回原厂 A（~900/200）。

## 7. 顺带发现的可交付缺陷

- **tc flower IPv4 规则在 EN7523 不可用**（`airoha_ppe_flow_offload_replace` 非 v1 分支没填 `data.eth` → `-EINVAL`）。补丁见 `x3-offload-experiments.patch`（8 行 hunk：非 v1 分支从 ETH_ADDRS 填 data.eth），未进 M3e；如以后要做 IPv4 tc offload 应合入。
- `PPE_L2B_ETYPE` 写 0x1b 读回 0；`FLOW_CFG` bit10 写 1 读回 0（只读/保留位差异，记录）。

## 8. 追加（18:27–18:35）：E1（TB_BASE 改写）实测与更正

- 依据 `reports/vendor_fe_init_re.md`（原厂 `hw_nat.ko` 反汇编）：X3 = **HIR=12**；vendor `TB_BASE = base + 80×16384`；DRAM 槽地址式 = `TB_BASE + (hash−0x4000)×80`（vendor ⇒ `base + hash×80`）；fork `TB_BASE = foe_dma+0xA000` ⇒ 地址 = `foe_dma + (hash−0x4000+512)×80` = **正是 fork shadow 的 sw=(hash−0x4000+512)** ⇒ fork 原有 TB_BASE 与 shadow 布局**自洽**。
- **E1 实测**：在 M3e 上（tc L2 规则就绪、in_hw=1/flows=1）先测基线 477/503 Mbps，再 `x3reg` 写 `0xe20 ← 0x83f4a000`（= 假设的"vendor 式"值；按上式它使硬件 DRAM 地址 = shadow + 0x140000，越出 0x83e00000..0x83f4A000 的 DMA 缓冲）→ 3 轮 442/551/303 Mbps（无提升）、`ppe/bind`=0，随后 \~1–2 分钟内设备**无 oops/panic 记录地重启**（dmesg 无 Oops/BUG/panic；重启后为 M3e 原状，postcheck 41/41，tc 规则/临时文件随重启清空）。→ E1 **不成立（且有害）**：TB_BASE 不是根因；越界 DMA 读可能触发了复位（无日志，推测 watchdog/总线错误）。已弃用，设备状态已核（M3e，`/root` 空、无 tc、/tmp 干净、41/41）。
- 对 `vendor_fe_init_re.md` 的两点校正：① 该报告"E1: 0xe20←0x83f4a000 使硬件地址=shadow 0x83e0A000+h×80"的推导有算术错误（它把 `TB_BASE + h×80` 与 `TB_BASE + (hash−0x4000)×80` 混用）；正确代入后 fork 原值即与 shadow 一致；② 因此"TB_BASE 语义"这条首要嫌疑应降级。保留的有效新事实：X3=**HIR=12**（SRAM 硬件固定 256×80B，fork 写 512 被忽略→读回 6 即此）、vendor 条目经 FE 窗口 0xf1c/0xf20 写、hash 输出 0x4000+偶数/4 对齐 与实测奇数 hash（20885/16773）不符 → **RX desc `hash` 字段的语义/来源仍是最大疑点**（vendor `PpeRxinfoHandler` 会把 msg1 拷到 skb+0xb2 并特殊处理 0x1b/0x1e/hash=0x7fff 分支）。
- 下一步（若继续）：① 用原厂 `hw_nat.ko` `FoeHashFun`/`FoeAddEntry` 完整复算 type0/type2 对"L2 帧（含 4B DSA tag）"和"IPv4 5T 帧"的输出，与观测 20885/16773 比对（可用任意给定时钟/字段的输入反推 0x4000+偶数 的约束）；② 在 stock `hw_nat.ko` 里找 `FoeAddEntry` 调用时 key 的字段来源（0x48..0x53 = MAC 对 / w1 = ports 等）确认 DESCRIPTOR 到 key 的映射；③ 试 vendor 的 UNBIND→BIND 两阶段（`FoeBindEntry`）与 `0x1e/0x1b` 特殊分支。

## 9. 第三轮（19:45–20:35，用户选"路 1"：按原厂 FoeHashFun 槽提交）：仍未命中

依据 `reports/ppe_hash_re.md §3`（用 unicorn 仿真 `hw_nat.ko` 的 `FoeHashFun`，HIR=12/`0xe1c=0xee403fbc`/`0xe50=0x31003001`/`0xe00=0x38743`/seed 0x12345678；脚本 `/tmp/emu_hash.py`、`/tmp/run_hash3.py`）：
- 算法：`htype→mode`（0→TB_CFG[21:20]=0；1→TB_CFG[23:22]=1；2→TB_CFG[15:14]=0；3→TB_HASH_CFG[31:28]=3）；`shift=TB_CFG[19:16]=0`；`ror(seed,24)=0x34567812`；`w=w1^w2^w3; r8^=w; r9=(u16)r8^(r8>>16)`；`r3=((r8>>26)^(r8&0x1fff)^((r8>>13)&0x1fff)); V=0x4000+((r4p^r3)<<1)`（**必偶**）；PSE 偏移 `r4p`（k[0x5c]=0xff→0）；随后 `getPpeEntry(V)` 线性探测。L2 输入 = MAC 对 + k[0x54]/k[0x58]/k[0x5c]（不含 DSA tag/ethertype）；IPv4 5T 输入 = 两 IP + ports + k[0xc] 特判。
- 仿真值：L2（MAC 02:11…↔02:aa…，k54/k58=0）：**V=0x4f56→sw 4438**（k48=DMAC）或 **0x54d4→sw 5844**（k48=SMAC）；k[0x5c]=0x00 时 0x4f28/0x54aa→4392/5802；htype3 0x5944→6980。IPv4 5T（192.168.1.15:5201→192.168.1.143:55994）：htype2 0x457a→1914；htype3 0x741e→13854；htype0 0x9c8（不在 0x4000 空间）。**RX desc 的 hash（全奇、多 dport 恒 20885）≠ FoeHashFun 输出（全偶、随 dport 变）** → 再次确认不能把 RX `hash` 当查表槽。

实测（设备 M3e + L2 tc 规则；`x3reg` 走 FE 窗口 `0xf20..0xf6c` 写 20 字 + `0xf1c=(index<<8)|3`；读回验证：先污染窗口再 `0xf1c=(index<<8)|1` 读命令，`0xf20` 返回所写条目 → **FE 窗口读回成功**，条目确实进了窗口表）：
| 实验 | 候选 | 结果 |
|---|---|---|
| FE 窗口写 L2B 条目（index = V / V−0x4000 / sw / 各备选 V） | 20310(0x4f56), 3926(0xf56), 4438, 21716(0x54d4), 22852(0x5944), 20264(0x4f28), 21674(0x54aa) | **全部不命中**（speed 421–524；irq36 5–8k/s 仍走 CPU；bind 仍 1–2） |
| `x3off` 旋钮（内核加 `x3off` debugfs，`insert_entry` 提交槽 = 上报槽+offset）；内核 m3h（Image `ac97b63c…`，postcheck 41/41） | off=0 → 槽 01395/00385；off=−1 → 01394；off=+1 → 01396；off=−2 → 01393 | **全部不命中**（472–511；irq36 ~5–7k/s）。"上报槽±1 偏移"假设否决 |
| 附：`x3poke.ko`（物理地址字写）尝试直接写 shadow | ioremap 0x83e61e90 触发 `__arm_ioremap_pfn_caller` WARNING、映射失败 | 不可用（ARM32 对 RAM ioremap 告警/拒绝）；改用 FE 窗口与 `x3off` |

**本轮结论**：原厂 `FoeHashFun` 槽（L2 的 4438/5844/6980/4392/5802）经 FE 窗口写入不命中；上报槽 ±1 不命中 → "L2 哈希只用 MAC 对"或"上报槽±1"两条假设都否掉。剩余未知：(1) 原厂 L2 哈希里 k[0x54]/k[0x58] 的取值（未定 → V 未知，候选可再多但空间大）；(2) 硬件查表到底读哪张表/写入口（FE 窗口表 vs DRAM/TB_BASE 表）；(3) 条目 packet-type 编码（fork enum 0=HNAPT/2=BRIDGE vs 原厂 key "2=L2/3=HNAPT 特判" 是否一致）；(4) 原厂"UNBIND→BIND"两段式与 `0x1e/0x1b` 特殊分支；RX `hash` 真实语义仍未定。
**未继续的原因**：候选空间变大且缺乏直接判据；已到本轮预算。设备已重刷回 **M3e**（postcheck 41/41）；m3h 补丁与工具在 `patches-m3d/experiments/`（`x3-offload-experiments-m3h.patch` 114 行 = M3e+x3off；`x3poke.c`、`fefill.sh`、`fewtest.sh`、`offtest.sh`）；内核树恢复 M3e（`git diff`==`m3e-kernel.patch`，build_dir Image=shipped `953fb6db…`）。

## 10. 第四轮（21:17–23:10）：直接查原厂现场 + m3j–m3o（仍未命中）
详见 `reports/stock_foe_dump_analysis.md`（stock A 槽 devmem/内存 dump：寄存器全量、**64B 条目**、IPv4 5T+WED 出口字段、~15 条真实条目；m3j=64B+stock 寄存器/TB_BASE+L2B/L2B_ETYPE+data.eth；m3k=sw=hash 2MB 表；m3l–m3o=x3spray/x3eg 把条目刷满全表仍不命中；发现 `cat ppe/bind` 在实验内核上会挂死重启）。设备已回 M3e（41/41）；补丁 `patches-m3d/experiments/x3-offload-experiments-m3o.patch`。


## 11. 第五轮（2026-12-31 23:56–2027-01-01 01:20，m3p–m3t）：把「表」的三种可能全试遍 —— 仍不命中
**背景**：第四轮已确认 stock 的 FOE 条目是 64B、IPv4 5T、字段为 `ib1=0x300000D4/ib2=0x000B2261/data=0x0F3F3800/etype=0x0101`，且 stock 的**写条目路径是 FE 窗口 0xf1c/0xf20（index=hw 槽，16 位）+ 影子**（vendor `setPpeEntry`，`hw_nat.ko` 里**没有**直接 memcpy 到 TB_BASE 内存的路径，见 `ppe_hash_re.md §B`）。于是本轮把「硬件查的表在哪」的三种可能都做了全覆盖实验（都在 M3e 基础上 + 64B/stock 寄存器/TB_BASE/sw=hash 等 m3j–m3o 改动 + tc IPv4 规则、`BND IPv4 5T` hash=0x5195）：
| 内核 | 旋钮 | 做法 | 结果 |
|---|---|---|---|
| m3p | `x3sram` | 用 `commit_sram_entry` 把条目写进 **512 槽 SRAM（FE 窗口 index 0..511）** | 不命中（~455M）|
| m3r/m3s | `x3few`（初版外层 if 写错没执行；m3s 修好） | 用 FE 窗口 `0xf20..`+`0xf1c=(idx<<8)|3` 把条目写到 **index 0..0x7FFF 全部** | **把 index≥0x4000 写成 NPU（Kite rv32）代码** → 17s 后崩/重启、speed 117M；读回验证：index 0x4010 是 RISC-V 指令（`0x0d400593` 等）|
| m3t | `x3few` 限 0..0x3FFF | FE 窗口表 **16384 槽全写**（`x3eg=1`=stock 字段；`x3eg=0`=fork 字段） | **读回验证成功**（FE idx 0x1195/4501、0x0a00 等读回 = 我们的条目）；但 **speed 501/517，仍 FOE_UNHIT** |
| （m3o 已有） | `x3spray` | DDR 表 **32768 槽全写**（foe+h*64） | 不命中 |
**结论（加强版）**：**DDR 表（TB_BASE 一 1MB 起）、FE 窗口表（0..0x3FFF）、SRAM（0..511）三种「表」都放满了与原厂逐字段一致的条目，仍不命中** → 排除「槽/hash」「条目字段/类型」「表位置（这三种）」。**剩余疑点**：① 硬件查表的**键/条件**与假设不同（比如条目还需某字段/状态/由硬件学习态触发）；② 硬件**根本没查我们以为的表**（表在别处/另一种索引）；③ 帧的形状/路径（DSA tag、ingress port、VLAN/etype、PSE hash offset 等）让 lookup 的 key 与条目对不上。已把这两块（vendor `eth.ko/qdma_lan.ko` 的 RX-desc hash/reason 语义 + 命中条件；原厂 dump 的表/槽映射）交给子智能体继续 RE。设备已恢复 M3e（41/41）；本批补丁 `patches-m3d/experiments/x3-offload-experiments-m3t.patch`；`kernel-git` 已还原 M3e。


## 12. 第六轮（2027-01-01 01:00–02:30，m3u–m3y）：按原厂 ht0 槽绑定 + 修掉 NPU 64B 提交 bug + 帧/哈希取证 —— 仍不命中，但把最后一层疑点收敛到「HW 的 hash 字段 = 0x5195（与 dport 无关）」
**两个 RE 子智能体交付**：`reports/hit_condition_re.md`、`reports/stock_table_slots_re.md`。要点：
- **原厂 IPv4 5T 的槽公式已解**：`r8 = 0x34567812 ^ (ports_word ^ dst_ip ^ src_ip)`（ports=(sport<<16)|dport），`fold7 = (r8&0x7f)^((r8>>7)&0x7f)^((r8>>14)&0x7f)^((r8>>21)&0x7f)^(r8>>28)`，`V = fold7<<2`（4 对齐，4 槽桶 V..V+3，线性探测）；**原厂 dump 24/24 活动 IPv4 5T 条目 & 63/69、158/164 条全部对得上**；**stock 的条目全在 SRAM 表（hash 0..0x1FC）**；DDR 表（TB_BASE 起）全空；旧报告把 0x97A00xxx 标成 0x4028 之类是误标（`0x97A00000+k*64` 的 hash 就是 k）。
- **fork 的软哈希（`airoha_ppe_foe_get_entry_hash`）与 RX 报的 hash 都不是槽**：RX 报的 20885(0x5195) 全在 0x4000..0x7FFF（DDR 空间）且恒奇 → 不是 SRAM 命中槽；**本轮的 m3y 取证证实它跨 dport 稳定（0x5195 对 58980/38638/47110/58802 都一样）→ 该 hash 不包含 dport**（ARP 帧也有：0x65e5/0x6a17）。原厂 FoeHashFun 的 ht2/ht3 与 L2 键都复现不出 0x5194/0x5195。
- **m3k–m3t 的 TB_BASE 错位**：`TB_BASE=foe+0x8000*64` 时 HW 的 DDR 表基址 = `TB_BASE−0x4000*64` = foe+0x100000，而 shadow 写在 foe+h*64 → 差 0x100000，m3n/m3o 的 DDR spray 实际落在 HW 不看/越界处。本轮 m3u 起改成 `TB_BASE = foe + 0x4000*64 = foe+0x100000`（原厂 `base+0x4000*size`）。
- **找到一个真 bug（fork）**：`airoha_npu_foe_commit_entry()` 对 `entry_size != 80` 直接返回 `-EINVAL`，而 `foe_commit_entry()` 只在 `-EOPNOTSUPP/-ENODEV` 时回退 `commit_sram_entry()` → **64B 条目在 NPU 在线时 SRAM 提交永远失败**（m3j 之后所有 sw<512 的 commit 都中招；m3p 的 x3sram 是直接调 commit_sram_entry 所以绕过了）。m3u 修：`npu_foe_commit` 仅当 `PPE_ENTRY_SIZE == 80` 才走，否则走 FE 窗口。
- **m3u–m3w 实测**：`x3ht0=1` → 用 ht0 公式算 V，`sw_idx=V` 提交（shadow `foe+V*64` + `commit_sram_entry` → FE 窗口 index=V），并清 TTL。修掉 NPU bug 后 **`flows` 显示 hash=0x0020/0x0184（=V）**、FE 读回 index=V 是本条目（m3t 已验过 FE 读回）→ **条目确实落在原厂所述的 SRAM 槽里**；但 **speed 仍 500/400、irq36 不降、`x3ins` 仍显示 HW 上报 sw=20885** → **不命中**。
- **m3y 取证**（`x3rxa`/`x3rxe`/`x3ins` 打印）：LAN→CPU 帧 `msg1=0x1546d195` → **h=0x5195, r=0x0d(FOE Un-hit)**；帧是正常 IPv4 TCP（skb->data 起 `45 00 05 dc …`）；`x3ins` 的 `rxw=0`、sw=20885；ARP 帧 h=0x65e5/0x6a17。**主路径是 `airoha_qdma_rx_napi_poll`（x3rxa），不是 econet 路径**。
- **试过但无效**：① `GLO_CFG bit6`（PSE_HASH_OFS）清零（0xe00: 0x38743→0x38703）→ hash 仍 0x5195、不命中；② 清了 GDM1 `STAG_EN`（0x510: 0x7→0x6）→ **LAN 直接断**（主机/SSH 不可达）→ 已请用户重启恢复（重启后 0x510 回 0x7 ✓）。→ 说明 STAG 是"把 DSA 标签从帧里拿走、放进描述符"所必需，PPE 看到的帧确实是**无 tag** 的。
**结论**：条目、槽、vtable 都对了，硬件仍报 0x5195/0x0d → **剩下的疑点就是：硬件对这类帧算出的 lookup hash（=0x5195）与 ht0(V) 不同**（该 hash 与 dport 无关、& 0x5195 落在 DDR 空间且为奇）。下一步要么找出"什么配置/分类让 HW 用另一套 hash"（对照原厂 RX desc 的 hash 值 / 逐位比对 PSE/TB/hash-mode 寄存器 / 查 `0xE50` 之外），要么验证"HW 是否根本不查 SRAM 表、而查 DDR 表（slot=0x1195）"——但 m3w 用 0x5195 提交到 DDR 表（TB_BASE 已修正）亦不命中。
**产物**：`patches-m3d/experiments/x3-offload-experiments-m3y.patch`（m3e+m3o+m3u–m3y：x3ht0/ht0 槽/NPU 64B 修复/调试打印）；`m3-work/m3u-ht0`、`m3v-ht0dbg`、`m3w-ht0fix`、`m3y-rxdbg`；设备已恢复 M3e（41/41）。

## 13. 第七轮（2027-01-01 02:30–03:00，m3z/m3f）：**命中！900 达成** —— 补上 PPE ethertype 走查表
**触发**：`hitcond-re` Round 2 发现"PPE ethertype 走查表 0xED0..0xEEC 从未编程"（原厂 `ppe_set_ether_type` 成对写 0xE8C 使能 + 0xED0+ 表；fork 只写了使能位 0xE8C=0x3F003F1B；OpenNPU 源码明确"没有 IPv4 槽 PPE 到不了 IP 头"）。
**m3z = m3y + 8 字 ethertype 表（0xED0=0x88A88100, 0xED4=0x08000000, 0xED8=0x000086DD, 0xEDC=0, 0xEE0=0x8863C021, 0xEE4=0xC2238021, 0xEE8=0xC023C057, 0xEEC=0）+ 7523 不清 FLOW_CFG IP6_6RD**。
**m3z 实测（首次命中）**：`x3rxa` 的 hash 从 0x5195 变为 **0x45c1**；`x3ins: sw=17857 state=0`（0x45c1）；`flows`=`hash=01fc BND IPv4 5T`（=V=508）；**iperf3 -R 区间：448→276→414→612→625→751→833→869→906**；irq36 1468/s。
**m3f = m3z 清理版**（去掉全部 x3* 调试打印/旋钮；ht0 槽提交对 7523 IPv4 5T 无条件启用；NPU 64B 回退修复保留；ethertype 表/FLOW_CFG 保留）。
**m3f 验收**：3 轮 iperf3 -R 稳态 **942/941/942 Mbps**（30s 均值 809；24s 均值 854/836 — 起始 ~8–10s CPU 阶段拖低）；flows=BND IPv4 5T at V（0x100/0x1c8/0x4c）；irq36 1400–2282/s；postcheck 41/41。
**记录**：`reports/M3_acceptance.md §19`、`benchmark.md §11`、`flash_exec_log.md §12`、`RE_X3.md §13`、`hit_condition_re.md` Round 2/3、`stock_table_slots_re.md`；产物 `out/`=M3f（KernelB f19a0d13…；five 0x453ab0,0x6d5c,0x44c9de,0xcc,0x5ca3ba）、`out-m3e-20261231/`、`m3-work/m3f-900`、`patches-m3d/m3f-kernel.patch`；实验补丁 `experiments/x3-offload-experiments-{m3t,m3y,m3z}.patch`。
