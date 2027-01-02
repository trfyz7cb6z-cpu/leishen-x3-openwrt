# 原厂（stock A 槽）PPE/FOE 现场勘查 + fork 侧 m3j–m3o 实验（2026-12-31 21:17–23:10）

> 目的：用户要求“这轮下行必须突破 900M”。改为**直接看原厂在跑 900M 时的硬件现场**（原厂 A 槽可用、可 telnet root、有 `/dev/mem`+`devmem`），再照抄到 fork。
> 结果：拿到 stock 的寄存器全量、FOE 表（64B 条目、IPv4 5T、WED 出口字段）与 ~15 条真实条目；fork 侧按 stock 逐字段修正（m3j–m3o，含“把条目刷满全表”的暴力法）**仍未命中**；但把“槽/hash 不对”这条排除了（全表覆盖也不命中）→ 疑点收敛到“硬件查表读的地址/表语义”或“lookup 条件”。设备已恢复 M3e（41/41）。

## 1. 方法与 stock 基线
- 回退 stock A 槽（Linux 4.4.115），Web 后门开 telnet → root；`/dev/mem` + `/sbin/devmem` 直读寄存器/物理内存；用 `dd if=/dev/mem | gzip | base64` 经 telnet 把 0x979C0000 起 21.3MB 内存 dump 回主机分析（`/tmp/stock_foe.bin`，未归档，分析结果见下）。
- stock 吞吐实测（平板连 stock 5G AP `X3_5G`/BSSID `f0:11:22:33:44:68`，80MHz、1200Mbps 链路）：**897 / 932 Mbps** ✓ 复现 900。

## 2. stock PPE 寄存器（devmem 实读）
| reg | 偏移 | stock 值 | fork(M3e) | 差异/说明 |
|---|---|---|---|---|
| GLO_CFG | 0xe00 | 0x00038743 | 同 | |
| FLOW_CFG | 0xe04 | **0x06BBF7C0** | 读 0x06BBF3C0 | fork 写同值但 bit10 被清（仍不明） |
| IP_PROTO_CHK | 0xe08 | 0x000F000F | 同 | |
| TB_CFG | 0xe1c | **0xEF403FB4** | 0xEE403FBC | fork 多置 bit3（ENTRY_SIZE）；硬件随即清 bit24 → “wrote 7, read 6” |
| TB_BASE | 0xe20 | **0x97B00000** | 0x83E0A000 | 见 §3 地址式 |
| TB_USED | 0xe24 | **0x1C（空闲）/0x4D（流量中）** | 0 | 硬件“已用条目”计数 |
| HASH_SEED | 0xe44 | 0x12345678 | 同 | |
| TB_HASH_CFG | 0xe50 | 0x31003001 | 同 | |
| L2B_CFG | 0xe88 | **0x001B077F** | 0x001D077F | stock: MC_EN(bit17)=1、NO_IP_EN(bit18)=0；fork 反 |
| L2B_ETYPE | 0xe8c | **0x3F003F1B** | 0（写 0x1B 回读 0） | fork 没写进/值不对 |

## 3. stock FOE 表（内存 dump 解码）— **64 字节/条**
- 条目**64 字节**（16 字；不是 fork 的 80 字节）。地址式（由 4 个已知流反推）：
  **hw_addr(h) = TB_BASE + (h − 0x8000) × 64**，h∈[0x4000,0x7fff] → [TB_BASE−0x100000, TB_BASE)；
  等价：表基 = TB_BASE − 0x200000；**foe 表 = 2MB（hash 0..0x7fff，32768 条）**；另 [TB_BASE−0x140000, TB_BASE−0x100000)（0x40000）还有一节。
- 真实条目（流量中 dump，64B 对齐扫描，节选；h = 0x4000 + (addr − (TB_BASE−0x100000))/64）：
  | addr | h | 条目 |
  |---|---|---|
  | 0x97A00A00 | 0x4028 | 192.168.1.15:5201→192.168.1.143:33142（下行） |
  | 0x97A01300 | 0x404C | 同 →:44470 |
  | 0x97A01900 | 0x4064 | 同 →:44476 |
  | 0x97A07F00 | 0x41FC | 同 →:33154 |
  | 0x97A03900/0x97A05D40/0x97A06E00/0x97A07500 | 0x40E4/0x4175/0x41B8/0x41D4 | 反向 192.168.1.143→192.168.1.15（上行/ACK） |
  | 其它 | — | 192.168.1.124 等客户端、公网流量（**无 L2 bridge 类型条目**） |
- **下行条目字段**（例 h=0x4028）：
  `ib1=0x300000D4`（state=3、type=0=IPv4 5T、TTL=0、ts=0xd4）
  `orig/new tuple` = src 0xC0A8010F:5201 → dst 0xC0A8018F:33142（ports=0x14518176）
  `ib2=0x000B2261`（NBQ=1, PSE_PORT=3(GDM3), PSE_QOS=1, **PORT_AG=0x59**）
  `data=0x0F3F3800`（CH=7, **SHAPER_ID=0x3F**, **ACTDP=0x0F**）
  `l2`: vlan1=0, **etype=0x0101**, dest=02:aa:bb:cc:dd:ee（平板）, src=02:11:22:33:44:55（主机）
  另有 state=2 的条目（如 0x200080DF，bit15=1）。
- **上行反向条目**：`ib2=0x00FFE224`、`data=0x193F2000`、`etype=0x8410`（eth 出口）。
- → stock 的 AP 桥接 900M 用的是 **IPv4 5T 条目 + WED/GDM3 出口**，**不是** fork 的 L2B(type=2) 路线。
- 槽与流：dport 33142→0x4028、44470→0x404C、44476→0x4064、33154→0x41FC（h 可奇可偶）；与 **FoeHashFun 仿真值（0x4352/0x5AE8/0x7AF8/0x42C0）及 fork 软哈希都不符** → 硬件查表 hash 仍未破解（也说明 fork 的“RX 上报 hash=20885=0x5195”并非查找槽）。

## 4. fork 侧修正与实验（m3j–m3o；全部未命中）
- **m3j**：`PPE_ENTRY_SIZE 80→64`；TB_CFG 不再置 ENTRY_SIZE 位（→0xEF403FB4，与 stock 一致，无 mismatch）；TB_BASE = foe_dma+0x108000；L2B=0x1B077F；L2B_ETYPE=0x3F003F1B；tc-flower IPv4 `data.eth` 补丁（→ IPv4 规则可用）。寄存器与 stock 完全对齐；IPv4 5T 按“上报 hash”0x5195 提交（`BND IPv4 5T`，e->hash=5195）→ **不命中**（~500Mbps）。
- **debugfs 读崩溃**：m3j/m3k 上 `cat /sys/kernel/debug/ppe/bind`（遍历 32768 槽、sw<512 走 FE 窗口 SRAM 读）会挂死→重启（无 oops 落盘）；避免该读取后设备稳定（m3k 连跑 16min；m3n/m3o 稳定）。为实验内核 bug（未修、未发布）。
- **m3k**：索引改为 **sw = hash**（整表 2MB；hw addr = foe + hash×64；TB_BASE = foe_dma+0x200000）→ 结构上无越界 —— 仍不命中。
- **m3l–m3o（x3spray/x3eg 暴力法）**：提交后把该条目**刷满**表槽（“把答案抄满整张卷子”）：
  - m3m：spray [0x4000,0x8000)（不含 x3eg）→ 首次出现 **5 Mbps 崩+重启**（原因未定：可能命中后出口异常？）；
  - m3n：+ **x3eg**（出口字段克隆 stock：state=3/TTL=0、PORT_AG=0x59、SHAPER 0x3F、ACTDP 0x0F、etype 0x0101）→ 不崩，487Mbps，不命中；
  - m3o：spray 全表 [0,0x8000)（2MB，32768 槽全覆盖）+ x3eg → 450Mbps，不命中、不崩。
- **结论**：条目字段已与 stock 逐字段一致、且**所有 32768 个 hash 槽都放了同一份条目**仍 FOE_UNHIT → 可排除“hash 槽不对”“条目字段/类型不对（至少不是唯一原因）”。剩下更可能：① 硬件查表读的**不是** `TB_BASE−0x200000+hash*64` 这块内存（TB_BASE 语义/表实际位置另有讲究，或需要 stock 同样的物理位置/属性）；② 查询还有别的“命中条件”（例如条目须由硬件/UNBIND 学习态触发，或某些保留位/QoS）；③ 我们的“表”写进去了但硬件因“表使能/初始化序列”未启用该表（stock 的 TB_CFG/TB_HASH_CFG/GLO_CFG 已对齐，但初始化写入顺序/其他寄存器可能还有差异）。
- （m3m 的 5Mbps 崩溃是唯一“有反应”的一次，未能归因；可能是半命中的副作用。）

## 5. 下一步（若继续）
1. **在 stock 上做“改表验证”**：用 /dev/mem 改写/清零 stock 表里某条 BIND 条目（或整表）→ 看 900M 是否掉/流断，从而确认表地址与“state/字段”语义（我们能读，应也可写）；再对照 fork 表的物理位置与属性。
2. **把 fork 的表放到 stock 同一物理区**（0x97A00000–0x97B00000）：在 fork 的 DTS reserved-memory 预留该区（或 memblock reserve + ioremap），TB_BASE=0x97B00000，复刻 stock 地址布局 → 排除“地址/内存属性”因素。
3. 继续 RE `hw_nat` 的 `FoeBindEntry/FoeAddEntry`（hash 复算修正、lookup compare 字段、UNBIND→BIND 流程）与 `eth/qdma` 里 RX desc `hash` 的真实含义。

## 6. 产物与状态
- 实验补丁：`patches-m3d/experiments/x3-offload-experiments-m3o.patch`（266 行 = M3e + m3j..m3o 全部：64B 条目/stock 寄存器/TB_BASE/64B+sw=hash 映射/data.eth/x3spray/x3eg）。
- 设备：恢复 **M3e**（out/；postcheck 41/41；`/root` 空、无 tc/调试残留）；内核树恢复 M3e（`git diff`==`m3e-kernel.patch`；build_dir Image=953fb6db…）。

## 7. 23:20–23:45 追加：stock 侧“改表”验证的首次尝试（未完成）
- stock 再读：`TB_BASE=0x97B00000`、`TB_CFG=0xEF403FB4` 与上次相同；**`TB_USED=0x109`(265)**（上次空闲 0x1C / 流量中 0x4D——该值随时长/流量累积）。
- 想做的验证：在 iperf3 运行中，用 `/dev/mem` 找到并**改坏**该流的 FOE 条目（① 证明硬件确实读 0x97A00000 区这份内存；② 顺便反推 hash 槽规律）。
- 结果：stock 的内存 dump 经 telnet(base64) 传输大文件易截断/校验失败（1MB gzip 报 “incorrect data check”；分块 128KB 时 2 块失败）；对当前流 dport 的条目扫描：[0x97A00000,+32KB) 无 192.168.1.15↔192.168.1.143 条目；[0x97A00000,+1MB) 分块扫描 0 条命中（部分块传输失败）→ **未能定位当前流的条目**，改表验证未完成（未影响设备；stock 侧只读+临时文件）。
- 备注：表内条目似随“上电后时间/流量”变化（本次条目不在首 32KB；上次在 0x97A00700–0x97A07F00）；`TB_BASE` 不变。后续应：用更稳的传输（tftp 推回主机 / 分小块+校验）或直接在 stock 上 awk 扫描；或改用“**在 fork 上把表放到 0x97A00000 同址**”的对照实验。


## 8. 01-01 00:20–01:20 追加：FE 窗口表验证 & stock 现场再探
- **FE 窗口（0xf1c/0xf20）确认是「另一张表」**：fork m3t 上把条目写到 index 0..0x3FFF 后，用读命令 `0xf1c=(idx<<8)|1` 能从 `0xf20..` **读回我们的条目**（idx 4501/0x1195、0x0a00 等）→ FE 窗口表 = 16384×64B 的「PPE 表」，index = 槽号（0..0x3FFF）。**index ≥ 0x4000 读写到的是 NPU（Kite rv32）代码区**（读 0x4010 得到 RISC-V 指令 `0x0d400593` 等；写 ≥0x4000 会让设备崩/重启）。
- **FE 窗口表全写（16384 槽，stock 同款字段）仍不命中** → 「表 = FE 窗口表」也不成立（见 `offload_experiments_m3f_m3g.md §11`）。
- **stock 现场**：0x97A00000 起 devmem 直接能看到 IPv4 5T 条目（如 0x97A00040: `w0=0x30000112`(state3/type0/TTL0), `w1=0xC0A8013F`(192.168.1.63)…）→ **stock 的表基址 = 0x97A00000（slot k = 0x97A00000+k*64）**；时变（不同时刻同一槽是不同条目/清零）。`skip=620900` 的 dd 基址 = 0x97964000（不是 0x97A00000；0x97A00000 对应 skip=620900+0x9C000/4096=621056）。
- 待办：改表验证（在 flow 活动时定位条目→清零 ib1→看 900 是否掉）因为 flow 时序/地址换算没做干净，未完成；交由子智能体继续（见下）。
