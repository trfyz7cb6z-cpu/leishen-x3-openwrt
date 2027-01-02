# X3（SR3101FA / EN7523）逆向与刷写方案 · 第一轮独立审核报告（audit_1）

> 审核人：audit-1（独立审核员，不参与 X3 逆向/实现）；时间：2026-12-30 18:1x（受时间窗口限制，本轮以"已确认结论 + 必修复项"优先；标注未完成项）
> 范围：`x3-owrt/RE_X3.md`、`reports/boot_format.md`、`reports/upgrade_format.md`、`reports/feasibility_mainline.md`、`tools/x3_image_pack.py`、`reports/x3_image_parse.py`；原厂备份 `x4-re/x3_dump/mtd0..11.bin`；`/tmp/x3uboot.elf`、`/tmp/x3_blob_24400.bin`、`/tmp/x3boot/ImageA|B`。
> 约束遵守：**未对 192.168.1.13 做任何写/重启/改配置**；**未用 REA MCP**；未改既有文件；独立复算脚本：`reports/audit_1_verify.py`（138 项检查，输出存 `/tmp/audit1_out.txt`）。
> 方法：自写 Python 独立解析/重算（不复用文档结论）；ARM 反汇编用 `x4-re/arm-toolchain/usr/bin/arm-linux-gnueabi-objdump`（加 `LD_LIBRARY_PATH=.../usr/lib/x86_64-linux-gnu`）对 `/tmp/x3uboot.elf` 直接核对关键函数；CRC 用按位实现（poly 0xEDB88320、init 0xFFFFFFFF、xorout 0）与 `~zlib.crc32` 双算；U-Boot hush 语义用本机 `bcm685xx-uboot-main/common/cli_hush.c` 参考（同为 HUSH_VERSION 0.01）+ 字符串核对。

---

## 0. 结论先行

**评价：P1 资料/脚本"有条件通过"**。

- **可以**作为下一步"**只写 flag 切到原厂 B 槽**"这一无损预验证的依据（flag 字节/CRC、槽位语义、回 A 值均已独立复核正确；且两 flag 都坏时 U-Boot 实际回 **A 槽**，不会因 flag 写坏而无法启动——前提是 B 槽原厂镜像未被改动）。
- **暂不能**直接作为"写自定义 KernelB/RootfsB（OpenWrt）并切槽"的最终刷写依据：打包工具缺少**分区边界/输入有效性/版本长度保护**（已实测可静默产出越界镜像/破坏 HDR2），刷写步骤也缺**写后读回解析校验**、**mtdblock7/10 写前 O_RDWR 探测**、**大写入实证**；且"mtdblock 可写"的既有实证是"写相同 512B 后 sha 不变"，**不足以证明写入生效**。
- 文档主体数值（flag/HDR2/FIT/sha1/tclinux_info/镜像边界）经独立复算**全部正确**；发现的问题集中在：**工具健壮性**（高）、**刷写安全步骤缺项**（高）、**boot_format 中"额外 0x800 读取无关键作用"是错误结论**（中，影响对 bootm 校验链的理解）、若干笔误/过时表述（低-中）。
- 未完成/需下一轮补：对 `libblapi_system.so`/`libfhdrv_kdrv_board.so`/`libLedState.so` 的反汇编独立复核；`feasibility_mainline.md` 的外部工程/OpenWrt 树事实核对；真机动态验证（本轮禁止操作设备）。

### 0.1 必须修复项（按严重级别）

| # | 级别 | 问题 | 位置 | 修复要求 |
|---|---|---|---|---|
| M1 | **高（阻塞"写自定义 B 槽"）** | `x3_image_pack.py` 无任何分区/输入校验：6MB 随机内核 → `KernelB.bin` 0x6173b0（>0x500000 分区）**无报错**；rootfs data 0x1c00f34（>mtd9 0x1bfff34、total>0x1c00000）**无报错**；截断 1MB 内核、无 `hsqs` 的 rootfs、非 FDT 的 dtb 也照打包；`--version` 超长破坏 HDR2（见 M2/问题 P1-3）；`assert` 在 `python -O` 下失效。 | `tools/x3_image_pack.py:123-210`、`28-36`、`176-178` | 在 `pack_kernel`/`pack_rootfs` 内加硬校验：① `0x100+len(fit) <= 0x500000`（并留余量/写满 5MB 0xFF 填充）；② `len(new_rootfs) <= 0x1c00000` 且 **data ≤ 0x1bffc8e**（见 P1-6，不是 0x1bfff34）；③ dtb magic `d00dfeed` 且 `totalsize==len(dtb)`；④ Image 非空/合理；⑤ squashfs magic `hsqs` 且 `bytes_used==len(sq)`（或自动裁剪到 bytes_used）；⑥ `--version` 限 14 字符（超长报错或截断，禁止覆盖 0x20 之后）；⑦ 用显式 `raise` 替代 `assert`；⑧ 打包后**回读解析自检**（HDR2 CRC、FIT total/off_strings、sha1、lzma 解压、0x50/0x54、五元组、越界）。CLI 用 `--slot` 决定输出名/flag，A 模板不要输出成 `KernelB.bin`。 |
| M2 | **中（结论错误）** | `boot_format.md:49` 把 `load_image` 末尾"再读 0x800 B"称为"**无关键作用**"——**错误**。该读（`0x81e1cdd0..0x81e1cde8`：从 `flash+info[0]+info[1]` 读 0x800 到 `dst+info[0]+info[1]`，仅 `selected==1`）正是把 kernel@1 尾部 `type/arch/os/compression/load/entry`、`hash@1`、`/configurations`（FIT trailer `[0x43e1ae,0x43e304)`）装入 RAM 的步骤；没有它，bootm 的 FIT load/entry 与 sha1 校验无法完成。 | `boot_format.md:49`；U-Boot `load_image` 0x81e1cbd4..0x81e1ce3c | 修订该句：明确"末尾 0x800 B 读入 FIT trailer，是 bootm 解析 load/entry 与 hash@1 的必要步骤；若摘除/改短将导致 bootm 报 FDT/哈希错误"。并据此把"hash 是否真被校验"从【推断】升级为已证（见 C-3）。 |
| M3 | **高（刷写安全）** | 刷写步骤（`upgrade_format.md §6.3`、`RE_X3.md §10`）缺：① 写前记录 `mtd1/2` 原 16B 与整分区 sha256、`/proc/cmdline`、`/proc/driver/fhdrv_kdrv/bootflag`；② **写前只读探测 `/dev/mtdblock7`、`/dev/mtdblock10` O_RDWR 可打开**（既有实测只覆盖 mtdblock1/2/3/11，未覆盖 7/10！）；③ 写后除 16B flag 外，还要**读回 kernel/rootfs 并独立解析**（HDR2 CRC、FIT total/off_strings/size_struct、sha1、lzma 解压、`0x50/0x54`、rootfs data@0xcc/bytes_used）；④ 写 rootfs 前校验 squashfs（`hsqs`/`bytes_used`）；⑤ 明确写入顺序 **rootfs → kernel → flagA → flagB**（先写 flagA 即已切槽；回退时先写 flagA=A）；⑥ 写整分区/补齐 0xFF 以便整分区读回 sha256 对比（只写 `len(image)` 时尾部残留旧 stock 数据，U-Boot 的"额外 0x800 读"会跨过 FIT total，虽不参与解析但不利于确定性校验）；⑦ "mtdblock 可写"结论的证据**太弱**（见 D-1），需补一次"写不同值并读回"的受控实测。 | `upgrade_format.md:281-330`、`RE_X3.md:99`、`boot_format.md:137-152` | 按上列补全刷写 check-list；把"写相同 512B sha 不变"降级为"仅证明 open/write 不报错"，并给出安全实证路径：先仅写 `mtdblock2`（flagB，A 仍有效→不影响启动）为 B 值→`/dev/mtd2ro` 读回确认；再写 flagA；再写 B 槽。 |
| M4 | 中 | `boot_format.md §6.3 / §4.2` 的 rootfs 上限：**data ≤ mtd9 0x1bfff34 是错的**。FIT 的 trailer(0xa4)+strings(0x4e)+pad(0x1b4)=0x372 也要落在 RootfsB（0x1c00000）内，故实际 **data ≤ 0x1c00000−0x372 = 0x1bffc8e**（mtd9 的 0x1bfff34 含这 0x2a6 尾巴）。写 data=0x1bfff34 时 total=0x1c002a6，越过 RootfsB 分区尾 0x2a6 字节。 | `boot_format.md:107,138`；`upgrade_format.md` 无此约束；`RE_X3.md` | 把限制写成 `data_len ≤ 0x1bffc8e`（且 4 字节对齐；或按 `total ≤ 0x1c00000` 动态校验）；同时修正 `upgrade_format.md §4.2` 仍写"tclinux_info 未完全解"的过时表述。 |
| M5 | 中 | 切槽语义表述：`upgrade_format.md §6.1` 写"byte1=rootfs（0=主 rootfs(A)，非 0=RootfsB/mtdblock9）"——**U-Boot 并不用 byte1 选 rootfs**：`imgread` 只取 `flag_out[0]`（`0x81e0d3d8: ldrb r4,[sp,#0x30]`），用同一值同时决定 `root=`(mtdblock5/9) 与内核槽；`flag_out[2]`（byte1）只写入 boot env（0x80001000）供内核 `/proc/driver/fhdrv_kdrv/bootflag` 显示。 | `upgrade_format.md:170-185,269-274`；`boot_format.md:12` 基本正确 | 明确："byte0 同时决定 kernel 与 rootfs 槽；byte1 仅上报内核（不一致会导致 kernel 内 rootfs 标志与 root= 不符，故两字节仍应同值）"。 |
| M6 | 中 | 两 flag 都坏的真实行为未写清：`flag_read_info` 在 flagA、flagB CRC 均失败时把输出结构**清零**并打印 `Boot from reserved partition`，随后 `bootflag=0` → **仍从 A 槽（原厂）启动**（并非不可启动）。这使"写 flag 失败"的最坏情况是回 A，而不是砖；应在风险章明确（同时也说明：若 A 槽也已被改/坏，才真的危险）。 | `boot_format.md:68`；`upgrade_format.md:323-324`；U-Boot `flag_read_info` 0x81e0e0c0-0x81e0e18c | 补一句"两 flag 都无效 → 清零 → bootflag=0 → A 槽；因此只改 B 槽时 flag 写坏不会直接变砖；但仍无自动回退（A 槽若也坏/内核 panic 仍卡住）"。 |
| M7 | 中 | 写 flag 后 `/proc/driver/fhdrv_kdrv/bootflag` 预期：应写 `kernel 1 / rootfs 1 / app 0`（cmdline `bootflag=1`）；`/var/fhdrv_kdrv/active_flag` 由 `mount-fs.sh` 写 `active_app`（是否 1 取决于脚本/内核）未说明；切 B 后若 B 槽旧版 `libfhdrv_kdrv_board`/`mount-fs.sh` 行为不同需观察。 | `upgrade_format.md:329` 只写 kernel/rootfs/app 预期，尚可；建议补 `active_flag`/`active_app` 与 `tclinux_info` 验证 | 增加验证点：`cat /proc/cmdline`（root=mtdblock9、bootflag=1、tclinux_info 的 A/B 五项随新镜像变化）、`/proc/driver/fhdrv_kdrv/bootflag`、`/proc/version`（B 2023 构建）、`/proc/mtd` 不变。 |
| M8 | 低-中 | 笔误/过时：① `boot_format.md:14` "写 0x10B" → 实为 **0x10 字节（16B）**（`0x81e0dda8: mov r1,#16`；0x10B 是"0x10 B"误读）；② 同表 `0x7d..0x80 保留常量` → 实际 **0x7c..0x7f**（`00 20 00 80`）；③ `boot_format.md:131` "长度小 ~1.3KB" 只对 A（−1292B）；B 为 **−2856B（~2.8KB）**；④ `boot_format.md:33` 说 imgread 默认 dst 是"loadaddr 环境值" → 实际是**硬编码常量 0x81800000**（`0x81e0d344: ldrle r5,[pc,#0x364]@0x81e0d6b0`），env `loadaddr` 恰也为 0x81800000；load_image 的"base"来自 `[0x81f5ac40]`，tclinux_info 里该 base 为 0；⑤ `RE_X3.md:53/104` 写"CRC…结果 byte-swap 小端存"，`boot_format:65` 写"大端存"——两者数学等价（`bswap(C)` 的 LE 字节 == C 的 BE 字节），建议统一为"**C 的大端字节序**（或：`bswap32(C)` 小端）"；⑥ `boot_format.md:131` 说"仅压缩流字节与 zlib/lzma 参数略有差异"——`lzma_compress_image` 用的是 Python lzma(lzma1, 8MB dict, lc3 lp0 pb2, nice_len 128, BT4)，解码自检通过，格式兼容；无需"zlib"。 | 见左 | 修正文案。 |
| M9 | 低 | `x3_image_parse.py`：`tclinux_info_from_parts` 有死循环/重复计算（无害）；`parse_kernel` 未做 HDR2 `0x54` 与配对 rootfs 的交叉校验（独立审核已做，A/B 均吻合）；`info` 不校验 `0x54 == rootfs data len`；建议补。`parse_flag` 的 `crc32_stored_le` 打印 0x90392a84 而 `crc32_noxor` 打印 0x842a3990，易让读者误以为不一致，建议同时打印 BE bytes/说明。 | `reports/x3_image_parse.py:463-483,553-556,671-678` | 小修。 |
| M10 | 低 | 证据留档：`/proc/cmdline` 原始捕获只在报告正文转述（`upgrade_format.md:38`、`feasibility_mainline.md:253`），未保存原始输出；`/proc/mtd`、`lspci`/`/sys/bus/pci`、`/var/poweron.log` 等同样。建议把设备只读原始输出落盘到 `x3-owrt/reports/raw/`（含命令、时间、sha256）。 | 全文档 | 第二轮补。 |

---

## 1. 逐项核对表（A：数值与公式）

| 项目 | 期望（文档） | 独立复算结果 | 一致? | 级别 |
|---|---|---|---|---|
| flagA/mtd1 前16B | `00×12 84 2a 39 90` | `00000000 00000000 00000000 842a3990`；16B 后 0 个非 0xFF 字节 | ✅ | — |
| flagB/mtd2 前16B | 同 A（当前） | 同 A；16B 后全 0xFF | ✅ | — |
| flag CRC 公式 | 反射 CRC32 poly 0xEDB88320, init FFFFFFFF, xorout 0, 前 12B；存 12..15 | 按位实现 = `~zlib.crc32`：A=`0x842a3990`、B=`0xde01aa3f`；A flag **BE** 存 `84 2a 39 90`（LE 读作 0x90392a84） | ✅（公式与字节序均对；"等价 ~zlib.crc32"准确） | — |
| B 槽 flag 值 | `01 01 00×10 de 01 aa 3f` | 同；CRC=`0xde01aa3f` | ✅ | — |
| `flag_sector` | 512B = 16B flag + 496×0xFF | `len=512`，`sec[16:]==FF*496`，`flag A/B` 值正确 | ✅ | — |
| KernelA HDR2 | magic HDR2、hdr_len=0x100、total=0x43e624、crc=0x6b4cf402、ver `7.3.267.0_v000\n`、0x50=0x43c112、0x54=0x1b78a8a、0x5c=`3 6035 122 0\n` | 全部一致；`0x30=0xa`；`0x58=0`；`0x7c..0x7f=00 20 00 80`；HDR2 total `==0x100+FIT`；`~zlib.crc32(FIT)=0x6b4cf402`（LE 存 0x0c） | ✅（"0x7d..0x80"应改 0x7c..0x7f） | 低 |
| KernelB HDR2 | total=0x438eac、crc=0xd9abebc1、0x50=0x43699b、0x54=0x19bec73 | 全部一致；`~zlib.crc32(FIT)=0xd9abebc1` | ✅ | — |
| Kernel FIT 头 | magic, totalsize=A 0x43e524/B 0x438dac, off_struct=0x38, off_mrv=0x28(16B 0), ver=17/last=16, size_strings=0x6c, size_struct=off_strings−0x38 | A: 0x43e524/0x43e304/0x43e2cc；B: 0x438dac/0x438b8c/0x438b54；全部吻合 | ✅ | — |
| Kernel 尾 0x1b4 | 全 0 | A/B 均 `len=436` 全 0；`totalsize=off_strings+0x6c+0x1b4` | ✅ | — |
| fdt@1 | data @0xf4 len=0x1f2f (7983B)，合法 FDT | A/B 均 @0xf4 len=0x1f2f，内层 magic d00dfeed、totalsize=0x1f2f | ✅ | — |
| kernel@1 | data @0x209c；load=entry=0x80088000；compression=lzma；sha1(data)=hash@1 | A: len=0x43c112, sha1=`483a5ce5…132d`；B: len=0x43699b, sha1=`fa5f4be2…40eb`；均吻合 | ✅ | — |
| 内核 lzma | LZMA-alone，props 0x5d/dict 0x800000，u64 LE 未压缩长度；解压=A `0xdef000`(14,610,432)/B `0xdda000`(14,524,416) | 解压结果与 `/tmp/x3boot/ImageA|B` **逐字节相等**；sha1 校验通过 | ✅ | — |
| Rootfs FIT | A total 0x1b78dfe, off_strings 0x1b78bfc, size_str 0x4e；B total 0x19befe6, off_strings 0x19bede4；size_struct=off_strings−0x38；尾 0x1b4 全 0 | 全部吻合；A/B `off_struct=0x38`、`off_mrv=0x28` 16B 0、ver 17 | ✅ | — |
| filesystem@1 | data @0xcc；data len == field@0xc4 == squashfs bytes_used；sha1(data)==hash@1 | A len=0x1b78a8a (28,805,770)、sha1=`96c4b808…7c40`；B len=0x19bec73 (26,995,827)、sha1=`61c2bd6f…459d`；squashfs `hsqs`、block 0x20000、compression=2(lzma)、v4.0；全部吻合 | ✅ | — |
| 分区尾部 | mtd3/mtd7/mtd6/mtd10 在 FIT total 之后为 0/FF | 实测 A kernel 剩余 793,052B、B 815,444B、A rootfs 553,474B、B 2,363,418B **全 0xFF** | ✅ | — |
| mtd4 | RootfsA_Header(0xcc) == RootfsA[:0xcc] | 204B 逐字节相等 | ✅ | — |
| tclinux_info | 记录值 `0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a,0x438dac,0x209c,0x43699b,0xcc,0x19bec73` | 由四镜像重建：**逐项完全相等**；A 五项=[FIT total,koff,klen,rootfs data off,rootfs data len]，B 同 | ✅ | — |
| 分区约束 | KernelA/B ≤ 0x500000；RootfsA/B ≤ 0x1c00000 | A kernel 0x43e624、B 0x438eac（≤5MB）；A rootfs 0x1b78dfe、B 0x19befe6（≤0x1c00000） | ✅ | — |
| mtd sha256 | RE_X3.md 列的前后缀 | mtd0..mtd11 逐一吻合（mtd1/mtd2 同哈希；mtd4 204B） | ✅ | — |
| U-Boot LZMA | mtd0 0x24400 → 272,508B，链接 0x81e00000，sha256 4c0f9ba7… | `x3_blob_24400.bin` len=272,508，sha256=`4c0f9ba7598f…4a88`；`mtd0[0x24400]` = `5d 00 00 80 00 7c 28 04…`（u64=0x4287c=272,508） | ✅ | — |

（脚本：`reports/audit_1_verify.py`，输出 `/tmp/audit1_out.txt`；`PASS=135/138`，3 个 FAIL 是"版本长度保护"测试条件写错所致，实际结论见 §2-B3。）

---

## 2. B：脚本/打包正确性

### B1. 两个解析器交叉核对（`tools/x3_image_pack.py parse` vs `reports/x3_image_parse.py info/kernel/rootfs`）
- **一致**：KernelA/B、RootfsA/B 的 HDR2 字段、FIT 头、节点/偏移/长度、hash、lzma 头、rootfs data@0xcc/len、squashfs bytes_used、tclinux_info、predicted bootargs（bootflag=0/1）逐项一致；与独立脚本三方一致。
- 差异仅输出格式：`x3_image_pack.py parse` 不打印 hash/sha1，`parse_kernel` 的 `kern` dict 不含 hash（在 `nodes['images/kernel@1/hash@1']` 里），因此**单靠 `parse` 无法确认 hash 正确** → 建议 `parse` 增加 `hash_ok`/`sha1` 字段（M9）。

### B2. 自检复现
| 项 | 结果 |
|---|---|
| RootfsA/RootfsB 重打包（取 stock `[0:total]` 的 squashfs） | **与原厂对应区间逐字节完全相同**（`new==img[:total]`，A 0x1b78dfe / B 0x19befe6）；sha1/data len/off_strings/size_struct 自洽 ✅ |
| KernelA 重打包（ImageA + 原 dtb + stock mtd3 模板） | HDR2 total=0x43e118（stock 0x43e624，−1292）、CRC 校验通过；FIT total=0x43e018、off_strings=0x43ddf8、size_struct=0x43ddc0 自洽；fdt@1==dtb；kernel@1 @0x209c、len=0x43bc05；sha1 通过；lzma 解压==ImageA；0x50=0x43bc05、0x54=0x1b78a8a；≤5MB（margin 0xc1ee8）✅ |
| KernelB 重打包（ImageB + 原 dtb + stock mtd7 模板） | HDR2 total=0x438384（stock 0x438eac，**−2856**）、CRC 通过；FIT total=0x438284、off_strings=0x438064、size_struct=0x43802c；kernel@1 @0x209c、len=0x435e72；sha1/lzma/0x50/0x54 均通过；margin 0xc7c7c ✅ |
| 重打包 B 的五元组（供 tclinux_info） | `[0x438284, 0x209c, 0x435e72, 0x1b78dfe? 不 — 0xcc, 0x19bec73]`（4th=0xcc；5th=rootfs data len=0x19bec73，未变）→ A 五项不变、B 前 3 项随新 kernel 变；U-Boot 按新镜像重算，无需手填 ✅ |
| 模板选择 | B 用 mtd7/mtd10、A 用 mtd3/mtd6 合理；`pack_kernel` 内置 A/B 两个旧 hash（`483a5ce5…`/`fa5f4be2…`）与 stock 模板一一对应；A/B 的 fdt length 均为 0x1f2f（`assert stock_dlen==0x1f2f` 对两模板都成立）✅ |
| 结论 | 对**原厂模板 + 合法输入**，打包/解析逻辑**正确**；风险在输入校验与边界（见下）。 |

### B3. 边界/健壮性实测（`audit_1_verify.py` §F）
| 测试 | 结果 | 判定 |
|---|---|---|
| dtb −100B / +100B（ImageB、B 模板） | `dtb-100`: k_off=0x2038、k_len=0x435e72、fit_total=0x438220；`dtb+100`: k_off=0x2100、fit_total=0x4382e8。**k_off = align4(0xf4+len(dtb))+0x78** 自动重算；fdt@1 len/data、kernel@1 len/offset、hash、lzma、HDR2 CRC、size_struct 全自洽 ✅；`putbe(prefix,0xec,len(dtb))`、`putbe(middle, 0x2094-m0,len(lz))`、hash 位置、pad 复制均正确，**不越界/不破坏 FDT** | 通过 |
| 内核互换（ImageA 打进 B 模板） | FIT total=0x43e018、HDR2 total=0x43e118（≤5MB，margin 0xc1ee8）；CRC/total/sha1 通过 ✅ | 通过 |
| 截断 1MB 内核 | 照常打包出 0x6afa0；**无校验/无报错**（不检查 ARM32 Image 头/magic/大小） | ⚠️ 需加校验（M1） |
| 超大内核（6MB 随机） | 打包出 **0x6173b0 > 0x500000**，**无报错**（写 mtd7 会越界覆盖 RootfsB 起始！） | ❌ **高**（M1） |
| 超大 rootfs（data=0x1bfff34+4096） | 打包出 **total=0x1c012a6 > 0x1c00000**、data>mtd9，**无报错** | ❌ **高**（M1） |
| `--version` | 14 字符：正常（`7.3.267.0_v000\n` 恰 16B）；**15 字符**起写出 0x20（越出 16B 字段）；20/40 字符覆盖 0x20+ 保留区（40 覆盖 `0x30` 字段）；**80 字符**覆盖 `0x50/0x54`（HDR2 klen/rlen 被写坏，CRC 重算基于 FIT 仍过但字段错）；**250 字符**使 `hdr` 增长 12B（out_len=0x438390 vs 预期 0x438384），HDR2/FIT 错位 | ❌ 需保护（M1） |
| `pack_rootfs` 的 `putbe(prefix,0xc4,len)` | 由 Rootfs 逐字节一致证明**正确** ✅ | 通过 |
| `pack_kernel` 的 `middle` 偏移 `0x2094-m0`（m0=0x2024→0x70） | 由 A/B 重打包字段 + dtb ±100 证明**正确** ✅ | 通过 |
| 模板必须为 stock | `old_hash` 硬编码；若传入"已重打包过的模板"会 `AssertionError: template hash not found`（好在有断言；但 `python -O` 会跳过） | 建议改显式异常并提示"必须用原厂模板" |
| CLI 输出名 | `pack` 恒写 `KernelB.bin/RootfsB.bin/flagB.sector/flagA.sector`（即使用 A 模板）；无 `--slot` | 低（易误用，M1） |

---

## 3. C：U-Boot 行为独立核对（`/tmp/x3uboot.elf`，ARM objdump 直接反汇编）

> 说明：以下均为**静态**核对（未动态运行 U-Boot；设备禁止操作）。地址基于 ELF 符号（`/tmp/x3uboot.elf`，链接 0x81e00000）。

### C1. `flash imgread`（`flash_cmd`@0x81e0d154）
- `bootcmd` 默认 env（blob `0x81e2f5df`）：`bootcmd=flash imgread 0xC0000 2048;bootm`；`loadaddr=0x81800000`；`bootdelay=3`；**默认 env 无 `verify`**。
- imgread：
  - `get_kernelA_base()/get_kernelB_base()` 返回 `mtdparts` 中 KernelA/KernelB 偏移（`mtdparts=2M[boot],512K[flagA],512K[flagB],5M[KernelA],28M[RootfsA],5M[KernelB],28M[RootfsB],43M[config]`，blob `0x81e370af` → KernelA=0x300000、KernelB=0x2400000、RootfsA=0x800000、RootfsB=0x2900000，与 `/proc/mtd` 一致）；调用时 +0x100（FIT 起点）。`0x81e1e140()` 返回 `[0x81f5ac40]`（本机为 0；tclinux_info 的 base 即此值，已由 cmdline 反证为 0）。
  - dst：`argc<=4` 时**硬编码 0x81800000**（`0x81e0d344: ldrle r5,[pc,#0x364]`，字面量 `0x81e0d6b0`=0x81800000），`argc==5` 用 `argv[4]`（`strtoul`）。**不是读 `loadaddr` env**（与 `boot_format.md:33` 的"（loadaddr 环境值）"不符，见 M8；不过两者默认值相同）。
  - `flag_read_info`（0x81e0df78）：读 flagA@0x200000、flagB@0x280000 各 16B；`flag_crc_check`（0x81e0df3c）= 对前 12B 算 CRC（init 0xFFFFFFFF、无 final xor、查表 0x81e2cde8=标准反射表）→ `rev` 后与 `[+12]` 的 LE word 比较，即要求 **12..15 = C 的 BE 字节**；A 有效用 A，否则 B 有效用 B；**都无效 → 输出结构清零 + 打印 `Boot from reserved partition`**。`flag_out[0]=flagA/B[0]`（kernel）、`[2]=[1]`（rootfs）、`[4]=[2]`（app）等（0x81e0e048..0x81e0e0b8 / 0x81e0e0d0..0x81e0e140）。
  - 把 0x1a0B `flag_out` memcpy 到 `0x80001000`（内核 `fhdrv_kdrv_get_env_from_boot` 读 [0]/[2]/[4]）。
  - `prepare_images(dst,bootflag)`（0x81e1e118）返回 0 才继续；bootflag=`flag_out[0]`。
  - **bootflag==0（A）**：`setenv root=/dev/mtdblock5 ro`、`rootfstype=squashfs`；`load_image(KernelB+0x100, infoB, selected=0, dst)`（失败仅打印 `Parse second image fail.` 继续）；`load_image(KernelA+0x100, infoA, selected=1, dst)`（失败打印 `Parse main image fail.` → 返回 −1）；成功打印 `Kernel A check success!!!`。
  - **bootflag!=0（B）**：`root=/dev/mtdblock9 ro`；先 `load_image(KernelA, infoA, 0, dst)`（失败打印但继续），再 `load_image(KernelB, infoB, 1, dst)`（失败 → 返回 −1）；成功 `Kernel B check success!!!`。
  - 之后 `build_bootargs(infoA, infoB, bootflag)`；返回 0。
  - **结论：选中镜像解析失败 → imgread 返回 −1；非选中镜像失败仅打印继续**（与 boot_format §2 一致，✅）。
- `load_image`（0x81e1cb2c）：
  - `flash_read(addr, 0x800, &len, dst)`；magic 检查 `d00dfeed`；`info[4]=FIT totalsize`；`/images` → 读 struct 块 `size_dt_struct` 到 `dst+off_struct`；`fdt@1` → 读 fdt data 及其后 0x800B（见下）；`kernel@1` → `info[0]=koff`、`info[1]=klen`；`selected==1` 时读 `sl..koff+klen`（`0x81e1cc84`）；然后读 rootfs 头 0x800B 到 **`dst+FIT_total+0x100`**（`0x81e1ccac/cb4`；注意 = dst+HDR2 total，比 `dst+FIT_total` 多 0x100）；校验 rootfs magic；解析 `filesystem@1` → `info[2]=data offset(0xcc)`、`info[3]=data len`；**`selected==1` 时再从 `flash+koff+klen` 读 0x800B 到 `dst+koff+klen`**（`0x81e1cdc4..0x81e1cde8`）。**这一步才是把 FIT trailer（kernel@1 的 type/arch/os/compression/load/entry、hash@1、/configurations）装进 RAM 的关键**（`boot_format.md:49` 误称"无关键作用"，M2）。
  - 不校验 kernel sha1/rootfs squashfs（sha1 在 bootm 校验）。
- `build_bootargs`（0x81e1c688）：
  - 从 `info` 取五元组：`[info[4], base+info[0], info[1], base+info[2], info[3]]`（`0x81e1c720..0x81e1c77c`）→ 格式 `"0x%x"` + 分隔符 `","`；A 五项后追加 `,` + B 五项（`r5=infoB` 非空时，0x81e1c810..0x81e1c914）→ **A 五元组 + B 五元组，B 恒在后**（与 bootflag 无关）。
  - `setenv("tclinux_info", ...)`；`setenv("bootflag", "0"|"1")`（0x81e1c924..0x81e1c934）。
  - bootargs 从 19 项 env 名表（`0x81e3ba50+4` 起：`sdram_conf,vendor_name,product_name,ethaddr,snmp_sysobjid,country_code,ether_gpio,power_gpio,dsl_gpio,internet_gpio,multi_upgrade_gpio,onu_type,qdma_init,root,rootfstype,console,bootflag,board_args,tclinux_info`；已 dump 核对 19 项）逐个 `getenv`，拼 `name=value `（尾部空格；总长 >0x3fe 报错）→ `setenv("bootargs",...)`。
  - 与 `x3_image_parse.py:486-529` 的 `predict_bootargs` 逐项一致；与记录 cmdline 一致（唯一未记录的是尾部空格，无害）✅。
- `fhbootflag`（0x81e0dbc4）：
  - `get`：读 flagA/flagB 16B → 打印 kernel/rootfs/crc。
  - `set N`：`N=strtoul(argv[2],0,16)` 低 8 位；`flag[0]=flag[1]=N`（二进制）；`flag[2..11]=0`；CRC = 查表反射 CRC32(init=0xFFFFFFFF, 无 final xor, 前 12B)，**按 BE 存 12..15**（0x81e0dd28..0x81e0dd8c；已用 Python 仿真该表 + 组合式验证：N=0→`84 2a 39 90`，N=1→`de 01 aa 3f`）；`flash_erase(0x200000,0x20000)` + `flash_write(0x200000, 0x10, ...)`，然后同样写 0x280000；成功打印 `FlagA and FlagB set Success`。**是 16 字节（0x10），不是 0x10B**（M8）。
  - 注意：`fhbootflag set` 只写 16B，其余（128KB 擦除块）因先擦除为 0xFF；flag 分区其余字节为 0xFF（与 stock 一致）。✅
- `bootflag read/swap`（0x81e0d7ec）确为 stub（read 打印 `bootflag==%d`；swap 调 0x81e1ca50 直接返 0）✅。

### C2. `bootcmd` 之后 `bootm` 与"无自动回退"
- `bootm` 命令表项（`0x81e3bb7c`）：name `"bootm"`、maxargs=8、func=`0x81e0609c`。`do_bootm`：无参数时调用 `do_bootm_states(..., argc=0, flags=0x70f)`；`do_bootm_states`（0x81e05668）在 `argc<=0` 时取 **`[0x81e3a28c]` = 0x81800000** 作为镜像地址（`0x81e05710-0x81e05728`；`0x81e3a28c` 初值 0x81800000，即 load_addr 全局；与 imgread 默认 dst 一致）。因此 `bootm` 会从 0x81800000 解析 FIT。
- `do_bootm_states` 在 magic ≠ uImage(0x27051956) 时走 FIT 路径（0x81e05888 → `0x81e128fc(images,"kernel",0x81800000,...)`）。FIT 路径中：
  - `images.verify = env_get_yesno("verify")`（`0x81e056b8` → `0x81e0ef58`）；**env 无 `verify` 时返回 −1**，`0x81e1284c` 判断 `if (r4 != 0)` → 打印 `   Verifying Hash Integrity ... ` 并调用 `0x81e120d8(fit, image_noffset)` 校验 hash（sha1）；失败打印 `Bad Data Hash` 返回错误，成功打印 `OK`（`0x81e30ad1`）。
  - hash 节点查找（`0x81e120d8` → `0x81e27d14` fdt_first_subnode → `0x81e28048` fdt_get_name → 比较前缀 `"hash"`，字符串 `0x81e34c48`）：在 `kernel@1` 节点下找 `hash@1`；若找子节点返回 −11/−8 会打印 ` error! ...` **并返回 0（视为无 hash 跳过）**；若结构损坏返回其他负值则失败。**由于 `load_image` 的末尾 0x800 读把 trailer 装入 RAM，hash@1 可被找到并校验** → 自定义镜像的 kernel@1 sha1 **必须正确**（脚本已写对；不能省略）。
  - 结论：**"无自动回退"成立**：`imgread` 失败只返回 −1；`bootcmd` 的 `;` 分隔语义在 U-Boot hush（本 blob 含 `HUSH_VERSION`/`0.01` 字符串，`0x81e307ca/0x81e307d0`，属经典 pipe 型 hush；本机参考 `bcm685xx-uboot-main/common/cli_hush.c`（同为 0.01）中 `;`=PIPE_SEQ 在 `run_list_real` 中**不因非零 rcode 中止**，`&&`=PIPE_AND 才中止）→ `bootm` 仍会执行；FIT 无效/哈希失败 → bootm 失败返回 → U-Boot 进命令行（`bootdelay=3`，无 `bootretry` env；无串口即停在命令行/重复启动无人交互）。选中 FIT 有效但内核 panic/挂死同样不切槽。**与 boot_format §7 结论一致**（"推断"标签合理；本轮以静态证据加强，仍非动态）。
- **"imgread 对选中镜像失败 → 返回 −1"与 `;bootm` 关系**：`flash_cmd` 失败时 `r4=-1` 返回；`run_command`/hush 的 `;` 不中止；`bootm` 从 0x81800000 读到的是 load_image 已写/半写的内容（若 FDT magic 检查失败则 0x81800000 是 0x800B 的原始 flash 内容/HDR2 字节；若 FDT 有效但缺节点/部分数据，则 bootm 解析/哈希失败）→ 结果都是 bootm 失败。**不会自动尝试另一槽**。✅
- 补充：`imgread` 在选中镜像**成功**但 hash 不符时仍返回 0（不校验 sha1），随后 bootm 哈希失败 → 停命令行；即"hash 错误也不会回退"。✅（与"无自动回退"一致。）
- `flag_read_info` 两 flag 都坏 → 清零 → bootflag=0 → A 槽（M6）。

### C3. 与 `/proc/cmdline` 对照
- 记录 cmdline（`upgrade_format.md:38`、`feasibility_mainline.md:253`）与 `build_bootargs` 行为逐项一致：`root=/dev/mtdblock5 ro`、`rootfstype=squashfs`、`console=ttyS0,115200n8 earlycon`（默认 env `console`）、`bootflag=0`、`board_args=0`（默认 env）、`tclinux_info=…`（A+B 五项）；`tclinux_info` 十个数已由独立脚本重建**逐项相等**。
- `bootflag=1` 时预测：`root=/dev/mtdblock9 ro`、`bootflag=1`、`tclinux_info` 不变（A+B 仍 A 在前）——**注意**：即使从 B 槽启动，`tclinux_info` 仍是 A 五项在前、B 五项在后（`build_bootargs` 入参恒 infoA,infoB），不是"B 在前"；现有 `x3_image_parse.py` 预测正确。这一点文档未明说，特此确认。

---

## 4. D：刷写方案与风险（`upgrade_format.md §6` / `boot_format.md §7` / `RE_X3.md`）

### D1. "mtd char 写保护 EACCES / mtdblock 可写"（结论依赖前人实测；本轮未复测）
- `upgrade_format.md §3.2` 反汇编+实测：`mtdchar_open` 偶数 minor 要求 `flags&0x400` 且 `erasesize==0x1e91a4ad`、`writesize==0xb4852b7a`，普通分区不满足 → O_RDWR EACCES；实测 `/dev/mtd0/1/2/3/11` EACCES，`/dev/mtdblock1/2/3/11` O_RDWR OK。逻辑自洽，但**本轮未独立复测**（禁止写设备；也不应仅凭报告采信）。
- **证据强度问题（重要）**：`RE_X3.md:99` 的"`dd 写相同 512B 到 /dev/mtdblock1` 后 `/dev/mtd1ro` sha256 不变"**只证明 open/write 没报错**，不能证明写入真的落到了 NAND（写相同内容 → 读回必然不变）。必须补一次"写**不同**值 + 读回"的实证；最安全做法：**写 flagB（`/dev/mtdblock2`）为 B 值**（此时 flagA 仍为 A 且有效 → 下次启动仍走 A，风险极低）→ `dd if=/dev/mtd2 bs=16 count=1 | od` 确认 → 再写回 A 值（`/dev/mtd1ro`/`mtd2ro` 读回确认）；这样同时验证 mtdblock 写入生效与"flagA 优先"语义。
- **未覆盖**：`/dev/mtdblock7`、`/dev/mtdblock10` O_RDWR 未在既有实测里出现（只测了 1/2/3/11）→ 刷 B 槽前必须先只读探测 `open(O_RDWR)`（`python3 -c 'open("/dev/mtdblock7","r+b")'` 或 `dd ... of=... count=0` 之类不写数据的探测；注意别用会写数据的命令）。另外 `mtd8`（0xcc）是否有 mtdblock 节点需确认（写整段 RootfsB 用 mtdblock10，不依赖 mtd8）。
- **大写入/坏块**：mtdblock 写不做坏块重映射；B 槽 raw 分区坏块状态未知（ubi 0 坏块只说明 UBI 区）。5MB/28MB 顺序写 + 读回 sha 必须实测；建议先写"原厂 KernelB→B 槽"（内容不变，仅验证大写入可读回一致）或先写 flagB；若读回不一致 → 停，保持 A。`upgrade_format.md §6.3` 只提"写 16B 触发 0x20000 擦除块 RMW"，未展开大分区顺序写的 RMW/整块对齐/尾部残留问题（写 `len(image)` 时，最后不完整 128KB 块会 RMW；写完后 FIT 之后的旧 stock 数据仍在，U-Boot 额外 0x800 读可能跨过 total；虽不参与解析，建议整分区 0xFF 填充后写满 0x500000/0x1c00000 并整分区 sha256 对比，或至少读回 `len(image)+0x800` 校验）。
- `libfhdrv_kdrv_board.so set_startflag` 写 flag：布局/CRC/写两个 flag 的结论来自 `upgrade_format.md §5.1` 反汇编；U-Boot 侧 flag 结构已独立核对一致（byte0 kernel/byte1 rootfs/byte2 app/12..15 BE CRC）。**本轮未独立复核 lib 反汇编**；且其 `flag_protect`/`s_cur_system` 动态行为未验证 → 作为备选，不作主路径（与文档一致）。

### D2. 只写 B 槽 + 切 flag 的步骤完备性
- 顺序 **rootfs → kernel → flagA → flagB → 读回校验 → sync → reboot** 合理；**"先写 flagA 再写 flagB"** 正确（flagA 有效优先；写 flagA 成功即已切 B；写 flagB 失败时 flagA 仍有效；写 flagA 失败时 flagB 仍 A → 启动 A；两者都坏 → 回 A）。回 A：先写 flagA=A（立即回 A），再写 flagB=A。
- 缺项见 M3：写前记录（flag 原值/整分区 sha256/cmdline/bootflag）、mtdblock7/10 探测、写后**解析级**校验（HDR2 CRC/FIT/sha1/lzma/0x50/0x54/rootfs bytes_used/`tclinux_info` 预期）、squashfs 预校验、写满填充/整分区 sha256、大写入实证、`active_flag`/`active_app` 预期。
- **"先做原厂 B 槽切换验证"**（`boot_format.md §7 方案 2`、`upgrade_format.md §6.3`）是正确且必要的门禁；应作为独立步骤：只写 flagA 为 `01 01 00×10 de 01 aa 3f`（或先 flagB 试写再 flagA）→ 读回 16B + U-Boot 语义校验（CRC）→ reboot → 验证 `/proc/cmdline`（root=mtdblock9、bootflag=1）、`/proc/version`（2023-06 构建）、`/proc/driver/fhdrv_kdrv/bootflag`（kernel 1/rootfs 1/app 0）、telnet/Web 是否仍可回写 flag（**B 是旧版，后门 key/接口是否一致未验证**——这是"无串口回退"的最后一环，必须在切 B 后立刻验证！）。若 B 槽无法远程回写，则切 B 后唯一回退手段是串口/物理——文档已说"无自动回退"，但应把"切 B 后回写 A 的远程通道是否可用"列为**切 B 前未知、切 B 后第一优先验证**。
- **风险披露**：`boot_format.md §7` 对"无自动回退/无串口卡命令行"披露充分；`upgrade_format.md` 相对弱（应引用）。建议在 `RE_X3.md §10` 的"下一步"里明确：任何自定义镜像写入前，必须 (a) 完成原厂 B 槽切换并验证远程回写；(b) 有串口或可恢复手段；(c) 镜像先经 `audit_1_verify` + 打包工具回读解析 + 真机写后解析。
- **bootflag 二进制 vs ASCII**：U-Boot 用二进制 0/1（byte0）；`libblapi` 写 ASCII '0'/'1' 到不存在的 `reservearea`，不可用——文档结论正确；补一句"即使写进 flag 分区，'0'=0x30 也是非 0 → 会误判 B，且 CRC 不匹配 → 不可用"（`upgrade_format.md:25,79` 已有；保留）。
- **`/proc/driver/fhdrv_kdrv/bootflag` 预期**：切 B 后 `kernel 1 / rootfs 1 / app 0`（由 boot env 0x80001000 的 [0]/[2]/[4] 得来；`flagA[0]=flagA[1]=1`、`flagA[2]=0` → [0]=1,[2]=1,[4]=0）；与 `upgrade_format.md:329` 一致。`active_flag` 由 `mount-fs.sh` 写，预期 `active_app` 随 app 标志（0）→ 0；建议实测记录。
- **建议额外预验证（可选）**：kexec 到新内核（需内核支持 kexec；stock 4.4 是否启用未知）；不现实。串口焊盘/飞线最稳；网启 U-Boot 不支持（`fh_upg` 走网络升级但不用于自定义）；无更好办法。原厂 B 槽切换是当前最优门禁。

---

## 5. E：其它明显错误/矛盾（含 `feasibility_mainline.md` 通读）

| 位置 | 问题 | 级别 |
|---|---|---|
| `upgrade_format.md:199` + `4.2` | 仍写 `tclinux_info`"第二项=0x209c、第三项≈0x43c112（未完全解）、第四项=0xcc=RootfsX_Header 大小、第五项≈rootfs 数据长度"——与 `boot_format.md §4.3`（已验证的五项定义）**矛盾/过时**；`RE_X3.md:114` 已修正但 `upgrade_format.md` 正文未改。建议在该节加"已被 boot_format §4.3 修正"并统一。 | 中 |
| `upgrade_format.md:25,324` | "若在写 B 时断电且 A 已新值 → A 有效（新槽）→仍可启动"；若 A 写一半坏、B 旧 A → 启动 A（旧）✅；若两者都坏 → 回 A（M6）。原文"最坏情况是 A 坏/B 旧值 → 仍按旧槽启动"基本对，但未写"两者都坏→A"；且"回 A"在 A 槽原厂仍完好时成立。 | 低-中 |
| `upgrade_format.md:369` §8 表 | "rootfs 数据大小 29,359,924 B（0x1bfff34）"用于 A/B——这是 **mtd5/mtd9 分区长度**，不是 squashfs 数据长度（A=28,805,770 / B=26,995,827）；`upgrade_format.md:339` 也写"RootfsX_Data（squashfs，29,359,924 B）"——**错**（把分区长度当成 squashfs 大小）；`boot_format.md` 的 28,805,770/26,995,827 才对。`x3_rootfsA/B` 解包能成功因 squashfs 自带 bytes_used，与分区长度无关。 | 中（数据误述） |
| `boot_format.md:105` | "RootfsA/B 尾部结构 hash@1/END" 等描述正确；但 `§4.2` "A 28,805,770 / B 26,995,827"正确。 | — |
| `feasibility_mainline.md:250` | "解压后 vmlinux 14,610,432B"——它是 **ARM32 Image（raw）**，不是 ELF vmlinux；建议改"ARM32 Image"。 | 低 |
| `feasibility_mainline.md:262` | "memory@80000000 reg=<0x80000000 0x20000000> 512MB（别抄 vendor 的 0x40000000）"正确；`/memreserve/` 建议合理。 | — |
| `feasibility_mainline.md:16,20,21` | 依赖外部工程/PR 的结论（吞吐、PR 状态、补丁行数、日期）本轮**未独立复核**（无网络/时间）；仅通读未见自相矛盾。`docs` 引文与本地 `/tmp/x3-feas` 存在性一致（目录存在）。 | 未核 |
| `feasibility_mainline.md:60` | "`image/en7523.mk` 仅 `airoha_en7523-evb`；当前 3 行"本轮未核对本地树（未找到 `x3-owrt/openwrt/target/linux/airoha`？grep 未命中，可能树在 `x3-owrt/openwrt/openwrt` 或未展开；属未核）。 | 未核 |
| `feasibility_mainline.md:17,28` | `eth==eth3`、`br0` 成员等为 live 实测引用；本轮未复测。PCI ID `14c3:7906/790a`、`14c3:0810/0811`、mt7915 表等为外部/实机证据，未复核。 | 未核 |
| `RE_X3.md:19` | "flag…byte-swapped CRC32"、`RE_X3:53` "结果字节序交换后小端存放" vs `boot_format:65` "大端存"——等价但易误解；统一表述（M8）。 | 低 |
| `RE_X3.md:31` | "ATF BL2+BL31(LZMA@0x21010?)"带问号；U-Boot@0x24400→272508 已复核 sha256 4c0f9ba7…✅；BL31 未复核。 | 未核 |
| `boot_format.md:21` | "RootfsA/RootfsB 重打包与原厂逐字节完全一致"——本轮复现属实 ✅；"Kernel 重打包…仅压缩流字节…小 ~1.3KB"——B 实为 −2856B（M8）。 | 低 |
| `boot_format.md:137,141` | "UBoot 不校验 HDR2 的 CRC/版本（只按 FIT 解析）"——HDR2 CRC 是否被 U-Boot 校验？imgread/load_image 不读 HDR2；bootm 从 FIT 起读；**未见 HDR2 CRC 校验** → 结论合理；但"保留正确值以兼容原厂升级工具/检查"未验证，且 `blapi_system_checkimageCrc` 是空桩（upgrade §2.3 已说）。 | 低（推断） |
| `boot_format.md:145` | "无自动回退（关键）…【推断；强烈建议按此最坏情况设计】"——本轮静态证据支持；建议保留"推断"并补 `;`=PIPE_SEQ 与 verify 缺失→−1 的依据。 | — |
| `boot_format.md:14` | "`fhbootflag set 0/1`…擦 0x20000 写 0x10B" → 0x10B 错（M8）。 | 低 |

---

## 6. 已独立验证的命令/脚本摘要

- 独立脚本：`reports/audit_1_verify.py`（本次新增，只读）：
  - flag：`mtd1/2.bin` 前 16B + 余下 0xFF 计数；按位反射 CRC32 与 `~zlib.crc32` 双算；`P.flag_bytes/flag_sector` 校验。
  - HDR2/FIT：独立 FDT v17 walker（不复用两套解析器）遍历节点/属性，核对 totalsize/off_struct/off_strings/size_struct/size_strings、0x1b4 全零、FIT total 后 0xFF、fdt@1/kernel@1/filesystem@1 的 data 偏移/长度、load/entry、sha1、squashfs superblock(bytes_used/block/comp/ver)、lzma 解压、`/tmp/x3boot/ImageA|B` 逐字节对比、mtd4==RootfsA[:0xcc]。
  - tclinux_info 重建 vs 记录值；mtd sha256 vs RE_X3。
  - 重打包：Rootfs 逐字节；Kernel HDR2/FIT/sha1/lzma/0x50/0x54/偏移。
  - 边界：dtb ±100、内核互换、截断 1MB、6MB 随机内核、超大 rootfs、version 14/15/20/40/80/100/250。
  - 输出：`PASS=135/138`（3 个 FAIL 为 version 测试判据写错，真实行为已记录）。
- 两解析器：`python3 tools/x3_image_pack.py parse --kernel/--rootfs/--flag ...`；`python3 reports/x3_image_parse.py info`（`tclinux_info`/predicted bootargs 与记录一致）。
- 反汇编（`x4-re/arm-toolchain/usr/bin/arm-linux-gnueabi-objdump` + `LD_LIBRARY_PATH=x4-re/arm-toolchain/usr/lib/x86_64-linux-gnu`）：
  - `flash_cmd` 0x81e0d154–0x81e0d700（imgread 全分支）；`load_image` 0x81e1cb2c–0x81e1ce68；`build_bootargs` 0x81e1c688–0x81e1ca48；`flag_crc_check` 0x81e0df3c；`flag_read_info` 0x81e0df78–0x81e0e194；`fhbootflag_cmd` 0x81e0dbc4–0x81e0de00；CRC 函数 0x81e0de38；`do_bootm` 0x81e0609c–0x81e061a0；`do_bootm_states` 0x81e05668–0x81e0609c；FIT 校验 0x81e122f0/0x81e1284c/0x81e120d8；`fdt_first_subnode` 0x81e27d14；`env_get_yesno` 0x81e0ef58。
  - 数据：默认 env `0x81e2f5e4` 起；19 项 env 表 `0x81e3ba50+4`；mtdparts 串 `0x81e370af`；`/tmp/x3_blob_24400.bin`（= mtd0@0x24400 解压，272508B，sha256 `4c0f9ba7598f…4a88`）。
- U-Boot hush 参考：`/tmp/bcm685xx-uboot-main/common/cli_hush.c`（HUSH_VERSION 0.01；`PIPE_SEQ` 不因错误中止；`0x81e03f20`/`0x81e0466c`/`0x81e307ca` 等字符串/代码与 blob 特征一致）。

---

## 7. 未完成/下一轮建议

1. 对 `audit_1_verify.py` 的 3 个 version 用例修正判据（不改变结论）并把输出落盘到 `reports/`。
2. 独立反汇编 `libblapi_system.so`（0x2aec/0x2ce4/0x2e54/0x29c8）、`libfhdrv_kdrv_board.so`（set_startflag 0x5fdc、flag_protect、open_partition 分区类型→mtdN）、`libLedState.so` 头部/签名/AES 结论（核对 `upgrade_format.md §2/§5/§7`）。
3. 真机只读补证：`/dev/mtdblock7`、`/dev/mtdblock10` 的 O_RDWR open 探测；`/proc/cmdline`、`/proc/mtd`、`/proc/driver/fhdrv_kdrv/bootflag`、`ls -l /dev/mtdblock*` 原始输出落盘；`/proc/mtd` 中 mtd8 是否有 block 节点。
4. 真机受控写测试（需用户批准）：flagB-only 写不同值→读回→写回；原厂 B 槽仅切 flag 验证（含 B 槽后门回写 A 的验证）；B 槽写 stock 镜像大写入 + 读回 sha。
5. 独立复核 `feasibility_mainline.md` 的 OpenWrt 树/外部工程事实；核对 `x3-owrt/openwrt` 实际路径与 200 patches、`loadaddr-$(CONFIG_TARGET_airoha_en7523)` 当前值。
6. 建议把 `audit_1_verify.py` 扩展为发布前门禁脚本：对最终 `KernelB.bin/RootfsB.bin/flag*.sector` 与"预期 tclinux_info/分区边界"做全量断言，并接入打包脚本自动回读校验（M1）。

---

*报告完（audit_1，第一轮）。本轮受时间窗口限制，优先落盘已确认结论；未核项已明确标注。*
