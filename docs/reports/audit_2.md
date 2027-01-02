# 雷神 X3（SR3101FA / EN7523）第二轮独立审核报告（audit_2）

> 审核对象：`x3-owrt/RE_X3.md`、`reports/boot_format.md`、`reports/upgrade_format.md`、`reports/feasibility_mainline.md`、`tools/x3_image_pack.py`、`reports/x3_image_parse.py`、`x4-re/x3_dump/`、本地 `openwrt/` 源码树。
> 审核人：独立审核员 audit-2（不参与逆向/实现）。时间：2026-12-30 18:0x–18:2x（Asia/Shanghai）。
> 方法：**未使用 REA MCP**；本地 bash/python 独立复算（`/tmp/audit2/` 下脚本，未写入项目除本报告）；ARM objdump 直接反汇编 `/tmp/x3-feas/uboot.bin` 与 `x3_dump` 解压内核；对 192.168.1.13 **仅做只读查询**（`cat/ls/od/grep/sha256sum/dd if=/dev/mtdXro`，经 telnet root），**未写 flash/未改配置/未重启/未上传文件**；未改动任何现有项目文件。
> 说明：`reports/audit_1.md` 在本报告落盘时尚未出现，本报告独立下结论，未参考、未依赖它。

---

## 0. 结论先行

### 0.1 P1 结论：**有条件通过（仅“逆向事实 + 可行性判断”层）；刷写门禁：不通过**

- **通过的部分**：三份报告的核心事实、关键数字、U-Boot/内核机制、参考工程与上游现状，经独立复算与反汇编抽查**基本全部成立**（详见 §4、§5）。`x3_image_pack.py` 的 Rootfs 重打包与 Kernel 自检声明经复跑成立。
- **不能通过的部分（阻塞刷写）**：
  1. **`feasibility_mainline.md` §6.1 的“方案 B（推荐）”是错的、会导致 B 槽不可启动**：本审核反汇编确认 U-Boot `load_image` 在 `RootfsX` 起始处硬校验 `0xd00dfeed`，失败即打印 `rootfs FDT_MAGIC or IH_MAGIC check fail.` 并返回 -1；`imgread` 对选中槽失败只返回 -1、**无任何回退/重试**。把 OpenWrt squashfs 直接写到 `0x2900000`（覆盖 vendor rootfs FIT 头）→ `bootflag=1` 时 `Parse second image fail.` → 无法引导。**必须改选方案 C（保留 0x2900000 的有效 FIT 头 + 对齐的 mtd9 rootfs@0x2920000）或方案 A（mtd9@0x29000cc，只读、无 rootfs_data）**，并补齐 overlay/分区/构建/工具。
  2. **不存在一份可执行的端到端“刷 B 槽 + 切 flag + 回退”runbook**：现有文档只有 flag 写入片段（`upgrade_format §6.3`）与零散约束；**KernelB（mtdblock7）、RootfsB（mtdblock10/方案 C 的 header+squashfs）的写入命令、长度/边界检查、读回校验命令、A 槽未变校验、失败中止条件、重启后验证、远程回退步骤均缺失**。P3（镜像+刷写/回退脚本）实际未完成。
  3. **无串口/无自动回退的风险没有落到“操作门禁”**：`boot_format §7` 的结论方向正确（无自动回退、失败停在 U-Boot 或内核 panic），但 `upgrade_format §6.3` 仍写“B 槽启动失败可串口进 U-Boot 或写回 A flag / rootfs 挂载失败会回滚（推断）”——对主线 OpenWrt 不成立（vendor 4.4 的 `fhdrv_kdrv_rootfs_roll_back` 不在主线；内核 panic 后无用户态，写不回 flag）。**X3 的 UART 焊盘/串口可及性目前未确认；一旦 B 启动失败且网络不通，只能拆机 TTL 或 SPI-NAND 编程器。** 这必须是用户书面确认的 go/no-go 门槛，不能作为脚注。
  4. **OpenWrt 侧的 sysupgrade/镜像形态与回退能力未设计**：X3 的 B 槽是“KernelB 独立分区 + RootfsB_Header(0xcc) + RootfsB_Data”三段（方案 C 为 mtd7 + mtd8 + mtd9），**不是参考板那种单分区 `tclinux_slave`**；`feasibility §8#11` 只写“写目标 rootfs 分区”是不够的（还要写 KernelB、rootfs 头/字符串表）；且 OpenWrt DTS 必须保留 `mtd1=flagA@0x200000`、`mtd2=flagB@0x280000` 可写，否则从 OpenWrt 远程回 A 无从下手。

### 0.2 已独立确认的关键机制（详见 §3）

- `flagA/B`：16B `{kernel, rootfs, app, resv3, cur_system, pad[7], crc32_be}`；CRC=`~zlib.crc32(前12B)`（反射 0xEDB88320/init 0xffffffff/xorout 0），**大端**存 +12..+15；A=`00×12 84 2a 39 90`（0x842a3990），B=`01 01 00×10 de 01 aa 3f`（0xde01aa3f）。**实测/反汇编均确认**。
- `fhbootflag set N`：`strtoul(argv[2],NULL,16)` 低 8 位 → `flag[0]=flag[1]=N`、`flag[2..11]=0`（含 `cur_system=0`）→ CRC 大端 → 擦 `0x20000` 写 16B 到 `0x200000` 与 `0x280000`。**切槽应二进制 01，不能写 ASCII '0'/'1'**（0x30/0x31 均非 0 → 会被判为 B）。
- U-Boot `imgread` 只用 `flag[0]` 决定槽（`root=/dev/mtdblock5` vs `/dev/mtdblock9`）；`flag[1]` 只进 boot env 供内核 `/proc/driver/fhdrv_kdrv/bootflag` 显示。反汇编 `flag_read_info` 确认映射：`env[0..1]=flag[0]`、`env[2..3]=flag[1]`、`env[4..5]=flag[2]`、`env[8..11]=flag[4..7]`；故写 `01 01 00×10` 后 `/proc/.../bootflag` 预期 `kernel 1 / rootfs 1 / app 0`，**与 `upgrade_format §6.4` 一致**（先前对两份报告“映射矛盾”的担心可排除）。
- **无自动回退（已由 `flash_cmd` 反汇编确认，不再只是“推断”方向）**：`bootflag=0` 时先解析 B（失败仅打印 `Parse second image fail.` 继续），再加载 A（失败 `Parse main image fail.` → 返回 -1）；`bootflag=1` 时先解析 A（失败继续），再加载 B（失败 `Parse second image fail.` → 返回 -1）；**选中槽失败无任何切槽/重试分支**。`;bootm 是否仍执行` 未动态验证，但不影响“不会自动切回另一槽”的结论。
- `load_image` 对**内核 FIT 首字**（`KernelX+0x100`）与**根文件系统 FIT 首字**（`RootfsX` 基址，B 槽=0x2900000）都要求 `0xd00dfeed`；根文件系统只读 `RootfsB` 起始 0x800B + `rootfs_base+off_strings` 的字符串表，解析 `filesystem@1` 的 `data` 取偏移/长度写入 `tclinux_info`；**不读 squashfs 数据、不校验 squashfs/哈希**。→ **方案 B（覆盖 0x2900000 的 FIT 头）必失败；方案 C 可行，但 header 的 `off_strings` 必须指向稳定、不被 squashfs/overlay 覆盖的位置（建议 0x2900000+0x1000 之类的块内空区，或重构为紧凑头）**。
- `HDR2` 对 U-Boot **不参与解析**（`imgread` 从 `KernelX+0x100` 起按 FIT 读；`HDR2` 是 0x100 前缀，供 vendor 工具/CRC 兼容）；仍应正确生成（`x3_image_pack.py` 已做）。
- `mtdchar_open` 写保护（`EACCES`）：反汇编 A 内核 `0xc036f2bc` 确认 O_RDWR + 奇数 minor / `flags&0x400` / `erasesize==0x1e91a4ad` / `writesize==0xb4852b7a` 校验；B 内核同指令序列（文件偏移 0x2e72f4）→ **即使切到原厂 B，`/dev/mtdN` 仍不可 O_RDWR**，仍只有 `/dev/mtdblockN` 可写。
- **kexec 预验证不可行（已排除，非遗漏）**：stock 内核内嵌 config（`IKCFG_ST`，亦实测 `/proc/config.gz`）为 `# CONFIG_KEXEC is not set`；且 `# CONFIG_BLK_DEV_INITRD is not set`、`# CONFIG_MTD_CMDLINE_PARTS is not set`、`# CONFIG_WATCHDOG is not set`、`CONFIG_MTD_BLOCK=y`。A/B 内核 config 逐字节相同。→ 不存在“用 stock 内核 kexec/initramfs 无刷写预验证”的捷径；**首次验证新内核只能经 U-Boot 从 flash 引导**（或外部串口/编程器）。
- **坏块现状（只读）**：`/sys/class/mtd/mtd0..11/{bad_blocks,bbt_blocks,ecc_failures,corrected_bits}` 全为 0；stock 内核 SPI-NAND 驱动含 `Update BMT`/`restore_block` 能力，vendor BMT 在未 dump 的尾部 16MB（`0x7000000..0x8000000`，U-Boot/内核分区串 `2M[boot],512K[flagA],512K[flagB],5M[KernelA],28M[RootfsA],5M[KernelB],28M[RootfsB],43M[config]` 合计 112MB）。**无坏块证据，但 BMT 表本身不可读** → 残余风险 + 写后整段读回校验是必须的。
- **原厂 B 槽可启动性（离线证据，非保证）**：B 内核 `Linux version 4.4.115 ... #1 SMP Fri Jun 30 01:28:11 CST 2023`；与 A 的差异仅在内核/rootfs 内容与少量脚本；`etc/init.d/*`、`mount-fs.sh`、`fhdata_init.sh`、`etc/passwd.conf`、`fwver.conf`（7.3.267.0_v000）与 A 相同；`www/telnet` 仍为同机制（`fh_sys_mgr_get_brmac` + `telnetd -L 23 -P /var/tel_passwd`）；`/fhconf`、`/fhdata`、MAC 为两槽共享 → B 大概率能起且远程可登录；但**这仍不是“零风险”**：B 若起不来/网络不通，同样无法远程回 A。
- **X3 实际硬件（只读复核）**：PCI `0000:00:00.0=14c3:0810`、`00:01.0=14c3:0811`、`01:00.0=14c3:7906`、`02:00.0=14c3:790a`；root port `PCI_COMMAND=0x0146`（stock 已开 mem/busmaster）；`eth` 与 `eth3` 计数逐项相等、eth0..2 为 0；`/var/deviceinfo`：`port_num=4, usb_num=0, lan_ge_num=4, lan_2_5G_num=0, GE_Bitmap=0x000F, onu_type=4, pon_mode=6`；`/var/poweron.log`：ephy 9..12、`PPE SRAM ... 512 at 64byte`、`HWNAT ... sram_foeNum:512, dram_foeNum:16384`、`wed_slot_map_get(): assign slot_id:0/1`。**“eth=2.5G 上联”的原始假设确实不成立；X3=4×GE+conduit**。
- **CPU 频率**：stock 无 cpufreq 节点、`/proc/cpuinfo` BogoMIPS=50.00（不可用），`/var/poweron.log` 无频率行；**“80MHz”只是 DTS 占位，真实主频未确认，性能评估不能引用它**。

### 0.3 独立抽查数字：全部与文档一致（除 §6 列出的文档笔误）

见 §5 表。唯一需注意：`upgrade_format §4.2` 的 B 槽 FIT totalsize 写成 `0x438eac`（应为 `0x438dac`）；`rootfs A/B 均 29,359,924B` 是分区长度、不是 squashfs 长度；`boot_format §1` BL31 偏移应为 `0x21000`（非 `0x21010`）。其余核心数字（flag/HDR2/FIT/tclinux_info/sha1/lzma/0x1b4 尾）逐项吻合。

---

## 1. 进入任何 flash 写入之前必须补齐的事项（按优先级）

> 以下 P0 全部关闭前，**不得对 192.168.1.13 做任何写入/切槽/重启**；P1 建议在首次提交 flag 前关闭。

### P0（阻塞级）

1. **分区/overlay 方案定稿（否决方案 B）**
   - 二选一并写进文档与构建脚本：
     - **方案 C（推荐）**：`mtd0..mtd8` 保持 vendor 语义（`mtd1=flagA@0x200000`、`mtd2=flagB@0x280000`、`mtd3=KernelA`、`mtd7=KernelB@0x2400000`、`mtd8=RootfsB_Header@0x2900000/0xcc`）；`mtd9=rootfs@0x2920000 size 0x1be0000`（name=`rootfs`，对齐可写 → `mtdsplit_squashfs` 生成 `rootfs_data` overlay）；squashfs 写 `0x2920000`。**0x2900000 必须保留有效 rootfs FIT 头，且其 `off_strings` 指向的字符串表必须在 0x2900000..0x2920000 的空隙内、永不被 squashfs/overlay 覆盖**（现 vendor 头的 `off_strings=0x1b78bfc` 会落到 squashfs 区 → 必须重建紧凑头，如 strings 放 0x2901000，data len=新 squashfs 长度；U-Boot 只读头 0x800B + 字符串，不读 data）。
     - **方案 A（保守）**：`mtd9=RootfsB_Data@0x29000cc`（非对齐 → 强制只读，且 name 非 `rootfs` 不触发 mtdsplit）；squashfs 写 `0x29000cc`；overlay 必须放 mtd11 UBI（会动 `/fhconf` 共享卷，先备份/评估）或 tmpfs（不持久）→ 不满足“重启保配置”。
   - 写清楚：方案 C 下 `tclinux_info` 的 rootfs data offset 仍报 0xcc、len=L（与物理 0x2920000 不一致），主线忽略该参数；**A 槽不受影响**。
   - rootfs 容量硬上限：能装进 `RootfsB` 的 FIT 最大 data = **0x1bffc8c（29,359,244B）**（实测遍历；`boot_format §4.2/§6.3` 写“可放到 0x1bfff34”略夸大 680B）；方案 C 的 mtd9 只有 **0x1be0000（29,229,056B）**，还需扣 overlay 余量（建议 squashfs ≤ 24–26MB）。
2. **端到端刷写/回退 runbook（新文档或 `flash_runbook.md`，双人复核后可执行）**，至少包含：
   - 前置检查：`cat /proc/mtd`、`cat /proc/cmdline`、`cat /proc/driver/fhdrv_kdrv/bootflag`（应 `kernel 0/rootfs 0/app 0`）；`sha256sum /dev/mtd3ro /dev/mtd6ro` 应等于 `e4df7f7d…`/`f9891045…`（**A 槽未变**）；`sha256sum /dev/mtd7ro /dev/mtd10ro` 与 `x3_dump` 一致（B 槽原始）；`free -m`（实测 452MB 总/221MB 空闲）、`/tmp` 为 ramfs；确认无并发升级/写 flash 进程；确认供电稳定。
   - 镜像暂存：`/fhrom/bin/wget -O /tmp/KernelB.bin http://<host>:<port>/...`（实测 wget/curl 存在、无 nc）；**设备端 `sha256sum` 复核主机值**；/tmp 重启即失（ramfs），备份与回退字节必须留主机。
   - 备份：`dd if=/dev/mtdblock1 of=/tmp/flagA.bak bs=512 count=1`、mtdblock2 同；`od` 确认 A 字节 `00×12 84 2a 39 90`；主机已有 `x3_dump/mtd1.bin`/`mtd2.bin`（整 512KB）。
   - 写 KernelB：`dd if=/tmp/KernelB.bin of=/dev/mtdblock7 bs=… conv=notrunc`（给出 bs；镜像 HDR2 total ≤ 0x500000）；`sync`；**用 `/dev/mtd7ro` 读回**：`sha256sum` 比对“镜像前缀 + 0xFF 补齐到 5MB”（B 槽原尾部为 0xFF；或至少比对前 total 字节）；不符 → 中止、不写 flag。
   - 写 RootfsB（按方案 C：先写 header+strings blob 到 mtdblock10 偏移 0，再写 squashfs 到 mtdblock10 偏移 0x20000；或按方案 A 写整段到 mtdblock10）；`sync`；`/dev/mtd10ro` 读回 sha256 比对预期（含 0x2900000 处 FDT magic、0x2920000 处 `hsqs`、squashfs 字节数）；不符 → 中止。
   - **写 flag（建议顺序，见 §2）**：先 `dd` 写 `flagB.sector`（`01 01 00×10 de 01 aa 3f` + 496×0xFF）到 `/dev/mtdblock2` → `sync` → `sha256sum /dev/mtd2ro` 应等于 `40e51ca7…` → **reboot 验证仍从 A 启动**（`bootflag=0`、`root=/dev/mtdblock5`）——这是“改值写 + CRC + 读回 + 复位”全路径的零切换风险 dry-run；然后再写 `flagB.sector` 到 `/dev/mtdblock1` → `sync` → `sha256sum /dev/mtd1ro`=`40e51ca7…` → **提交点** → `reboot`。回 A 同理：先 A 到 flagA（提交）再 A 到 flagB；或直接两处写 `00×12 84 2a 39 90`（sha=`28c910a5…`）。
   - 读回**必须**用 `/dev/mtdXro`（char 只读），不得仅凭 `/dev/mtdblockN`（mtdblock 有页缓存/写缓存，读回不等于 flash 校验；`mtd1ro/2ro/3ro/4ro/6ro/7ro/10ro/11ro` 均已实测可读、`sha256sum` 可用）。
   - 中止/失败判定：任何 sha/长度/`/proc/mtd` 不符、写入报 I/O 错 → 保持 flag 指向 A；**若已写 flagA 且启动失败 → 进入“回退”**（见下）。
   - 重启后验证：`cat /proc/cmdline` 应 `bootflag=1 root=/dev/mtdblock9`；stock B 则 `/proc/version` 含 `Fri Jun 30 01:28:11 CST 2023`、`/proc/driver/fhdrv_kdrv/bootflag` 应 `kernel 1/rootfs 1/app 0`；OpenWrt 则 `/proc/version` 为 6.18.x、`mount` 有 overlay、`/proc/mtd` 与 DTS 预期一致；**并在 OpenWrt/stock B 内先验证 `/dev/mtdblock1`、`/dev/mtdblock2` 确实对应 0x200000/0x280000 且可写**（否则远程回 A 无门）。
   - 回退：A 字节与命令（同上）；/tmp 备份重启即失，以主机 `x3_dump` 与文档字节为准。**从 A 启动失败（B 坏）时**：无远程手段 → 串口 U-Boot `fhbootflag set 0`/`bat`，或 SPI-NAND 编程器写回；**必须先确认 UART 焊盘或编程器兜底，或由用户书面接受整机变砖风险**。
3. **用户知情同意/门禁**：把“无自动回退、无串口、B 启动失败=只能拆机/编程器、连‘仅切原厂 B’也不是零风险”写入操作单，取得明确授权与时间窗口；在此之前保持设备 A 槽运行。
4. **先做“仅切 flag 到原厂 B 槽”验证（强烈建议，作为覆盖 B 槽前的第一步）**：按上述 dry-run（flagB 先写→仍 A）→ flagA=B → reboot 进原厂 B → 验证 cmdline/版本/网络/telnet/写回 A → 回 A。**只有这一步通过，才证明 flag 写→U-Boot 选槽→B 内核→B rootfs→网络→回写整条链路可用**；之后才考虑覆盖 B 槽。注意其残余风险（B 起不来同样卡住）与对 `boot_format §8`“B 槽能否远程回写 flag”的验证价值。
5. **OpenWrt DTS/镜像/回退能力（在写任何 flag 前完成并审核）**：
   - DTS 中 `mtd1=flagA@0x200000`、`mtd2=flagB@0x280000` 可写（不能 `read-only`）；`mtd7=KernelB`、`mtd8=RootfsB_Header`、`mtd9=rootfs@0x2920000`（方案 C）；`mtd11=config@0x4500000`（OpenWrt 不写）；**不要**把 mtd11 之后的 UBI 卷当 fixed partition；**不要**碰尾部 16MB。
   - 镜像构建：`image/Makefile` 需 X3 专用 Build（HDR2+FIT kernel；rootfs header+strings blob；squashfs；三者独立），不能沿用 `append-kernel | pad-to 128k | append-rootfs`；`loadaddr`/`TEXT_OFFSET` 改 target 级 0x80088000/0x88000 时同步更新 `en7523-evb.dts`（`/memreserve/ 0x80000000 0x88000`、usable-range 起 0x80088000）或用专用设备变量，避免 EVB 镜像误刷。
   - 镜像内置回退脚本（如 `/root/rollback_to_A.sh` + A sector），`CONFIG_MTD_BLOCK=y`；`platform_do_upgrade` 必须写 **KernelB + rootfs header/strings + squashfs 三段**（不是单分区），或 M1 先用手工 updater、sysupgrade 后置；文档需相应修正。
   - DTS 需保留/新增：pinctrl（`/delete-node/ &gpio0/&gpio1`、`scu` 加 `syscon`、`system-controller@1fbf0200`、`airoha,chip-scu`、`gpio-ranges`）、eth@1fb50000 + switch@1fb58000 + PHY 9..12、PCIe quirk 110、`/memreserve/ 0x80000000 0x88000`（或 vendor 0x40000 + usable-range 0x80088000）、memory 512MB、MAC 固定值（**补齐 eth1/eth2 MAC：实测 eth1=f0:11:22:33:44:61、eth2=…:52、eth3=…:53、eth0=f0:11:22:33:44:50、ra0=f0:11:22:33:44:60、rai0=f0:11:22:33:44:68**）。
   - 镜像过审核（镜像/刷写/回退专项）+ 实际构建产物 sha/parse 复核后才允许上设备。

### P1（首次提交 flag 前）

6. **坏块/BMT 残余风险记录**：只读已确认 mtd0..11 `bad_blocks=0/bbt_blocks=0/ecc_failures=0`；但 vendor BMT 表在未 dump 尾部，状态未知。写前若无法用只读 ioctl `MEMGETBADBLOCK` 复核，至少记录“stock 视角无坏块、BMT 未验证”；写后整段读回校验；绝不写尾部；不启用 `mediatek,bmt-v2`；首启 OpenWrt 若 NAND 报错/挂载异常 → 回退 A。
7. **文档修正（§6 清单）**：至少修正方案 B、B FIT totalsize、rootfs 大小、BL31 偏移、mtd11 备份时效、readback 方式、失败回退描述、tclinux_info 更正注记、en7523.dtsi 行数、/fhdata/wlan 结论、sysupgrade 说明。
8. **KernelB 读回与 A 槽保护**：写前后各做一次 `sha256sum /dev/mtd3ro /dev/mtd6ro` 并记录；只允许 mtdblock1/2/7/10（方案 C 另加 9/10 偏移写入，但按前述经 mtdblock10 分段亦可）；**禁止** mtdblock0/3/4/5/6/8/11/12/13/14 与 0x7000000.. 尾部。
9. **mtdblock 写技术注意**：`mtdblock` 写非整擦除块会 RMW 整个 128KB 块；flag 分区当前 16B 后全 0xFF，写 512B 后整分区 = sector+0xFF；KernelB/RootfsB 原尾部为 0xFF（已核），写短镜像时末尾块会保留旧余量；读回按“前缀 + 旧余量/0xFF”预期比对。`mtdblock8` 存在但 `size=0`（0 扇区，不可用）；`mtdblock9` 在 stock 下 57343 扇区（非对齐、非整），方案 C 的 mtd9 对齐后可用。`mtdblock` 无坏块重映射；写入无 watchdog（stock `CONFIG_WATCHDOG is not set`）但有断电风险。

### P2（M1 期间）

10. 性能承诺与分阶段表述（见 §4.2）；Wi-Fi 默认 EEPROM 的 RF 质量预期；M2（PPE flowtable）/M3（WED/NPU）先行验证条件；串口焊盘寻找/编程器兜底；跑一次完整回退演练并记录日志。

---

## 2. 安全/流程审查表（步骤 / 问题 / 严重级别 / 修复建议）

| # | 步骤/主题 | 问题（本审核发现） | 级别 | 修复建议 |
|---|---|---|---|---|
| 1 | 分区方案（feas §6.1 方案 B） | 方案 B 覆盖 0x2900000 的 rootfs FIT 头 → U-Boot `load_image` 报 `rootfs FDT_MAGIC or IH_MAGIC check fail.` 返回 -1 → `Parse second image fail.`，B 槽不可引导（已反汇编确认） | **P0 阻断** | 改用方案 C（或 A）；保留/重建有效 rootfs FIT 头；off_strings 指向 0x2900000..0x2920000 内稳定区；补工具/构建/DTS |
| 2 | rootfs 头/字符串 | U-Boot 从 `rootfs_base+off_strings` 读字符串表；若沿用 vendor 头而 squashfs 放 0x2920000，`off_strings=0x1b78bfc` 落在 squashfs 内 → 解析失败；若放 overlay 区会被覆盖 | **P0** | 重建紧凑 rootfs 头（strings 放固定空隙如 0x1000）；把“0x2900000 头 + strings 不被覆盖”列为刷写后/overlay 验收项 |
| 3 | 完整 runbook | 仅 flag 写入片段；KernelB/RootfsB 写入、长度检查、整段读回、A 槽未变校验、失败中止、重启验证、回退均缺 | **P0** | 新增 `flash_runbook.md`，含逐条命令、预期 sha、通过/中止判据、回退分支；双人复核 |
| 4 | 写 flag 顺序/断电 | `upgrade_format §6.3` 先写 flagA（提交点）后 flagB；其断电分析只覆盖 A 写失败→回 A，未明确“写 flagB 中断电→flagA 已 B→启动 B”；另“只写 flagA、flagB 留 A”可作 fail-safe 回 A，但 flagA 静默损坏会“悄悄回 A”，且 vendor `flag_protect` 可能在 stock 用户态修复不一致 | 中 | 明确“flagA 写入即提交”；推荐先 flagB（不生效）→读回→reboot 验证仍 A→再 flagA 提交；两 flag 最终一致；把两种掉电分支写进 runbook |
| 5 | flag 语义/字节 | ASCII '0'/'1' 会被当非 0→选 B；CRC 大端；`cur_system` 保持 0；`/proc bootflag` 映射易被误解为矛盾 | 中 | 统一写“二进制 01 + CRC 大端 + byte2..11=0”；给出 `/proc bootflag` 预期 `kernel 1/rootfs 1/app 0` 及其来源；禁止 libblapi/tcci/ASCII |
| 6 | 写 mtdblock 读回校验 | `upgrade_format §6.3` 步骤 3/4 用 `dd if=/dev/mtdblock1` 读回（可能命中 mtdblock 缓存）；char 只读校验被标“可选” | **高** | 读回强制用 `/dev/mtd1ro`、`/dev/mtd2ro`；整分区 sha256：B=`40e51ca7…`、A=`28c910a5…`（本审核计算）；镜像写后 `sha256sum /dev/mtd7ro /dev/mtd10ro` 对比主机预期 |
| 7 | 无串口/无自动回退 | 结论方向正确但未成门禁；`upgrade_format §6.3` 仍称“串口进 U-Boot / rootfs 挂载失败回滚（推断）”，对主线不成立；X3 UART 焊盘未确认 | **P0（授权/门禁）** | 明确：B 启动失败且网络不通→只能串口/编程器；主线无 vendor 回滚；操作前取得用户书面确认并确认兜底，否则不刷 |
| 8 | 原厂 B 槽验证 | 建议正确；但文档未明说“切 B 若 B 起不来/网络不通同样无法远程回 A”；未给出 B 的远程登录/回写验证清单 | 高 | 先做 flagB-only dry-run + flagA 提交；离线证据（同 init/同 passwd.conf/同 telnet 机制/同 kernel config/B 构建 2023-06-30）写入；把“B 起不来→拆机”风险与 A 槽同等披露 |
| 9 | A 槽保护 | 文档列了“不要写 mtd0/11/尾部”，但未要求在写前后以 `mtd3ro/mtd6ro` sha 证明 A 未动；未列完整禁写设备表 | 高 | 写前后 `sha256sum /dev/mtd3ro /dev/mtd6ro` 必须等于 `e4df7f7d…`/`f9891045…`；禁写 mtdblock0/3/4/5/6/8/11/12–14；完整列出允许设备 |
| 10 | 镜像/overlay/回退 | OpenWrt 须远程回 A：DTS 必须保留 mtd1/mtd2=flag 且可写；`sysupgrade` 需写 KernelB+rootfs 头+squashfs 三段；feas §8#11 仅写目标 rootfs，不足 | **P0（镜像设计）** | DTS 保留 flag 分区；镜像内置回退脚本/A sector；自定义 updater 或延后 sysupgrade；首启前验证 `/dev/mtdblock1/2` 映射 |
| 11 | 坏块/BMT | 只读 sysfs 全 0，但 BMT 在尾部未备份/不可读；主线不启用 vendor BMT；stock 读回通过不绝对等价主线物理读 | 中 | 记录残余风险；写后整段校验；不写尾部；不启用 bmt-v2；首启异常即回退；可考虑用只读 ioctl MEMGETBADBLOCK 复核 |
| 12 | 暂存/空间/工具 | `upgrade_format` 未说明镜像如何上设备；/tmp 是 ramfs（重启丢失）；无 nc；有 wget/curl/sha256sum/dd/sync | 中 | runbook 写明 `wget -O /tmp/...` + sha 复核；/tmp 备份仅一次性；主机保留全部镜像/备份/回退字节；`free -m` 221MB 空闲足够单次暂存 |
| 13 | 写大分区 | 29MB mtdblock 写无坏块重映射、无 watchdog、断电=可能损坏；未给 bs/长度/校验 | 中 | 用 bs 与长度检查；`sync`；`/dev/mtd10ro` 整段 sha；失败即停、不切 flag；建议在 A 槽运行状态下写（不写 A 分区） |
| 14 | kexec/串口/网络升级预验证 | 任务要求独立评估：kexec 不可行（内核未开 CONFIG_KEXEC）；initramfs 不可行（stock 未开 BLK_DEV_INITRD）；U-Boot `fh_upg` 为 vendor 网络升级、未逆完不适用；串口焊盘未知 | — | 结论：无可用的“无 flash 预验证”路径；只能先原厂 B 验证 + 备份/回退 + 接受风险；串口/编程器作为唯一兜底 |
| 15 | 等镜像再动设备 | 当前无 X3 OpenWrt 镜像；P1 文档即使用于“仅切原厂 B”也需 runbook 审核 | 高 | 至少完成：本审核 P0 项 + flash runbook 审核 + 用户授权，才可“仅切原厂 B”；覆盖 B 槽必须等镜像构建+镜像审核通过 |

---

## 3. 关键机制的独立复核证据（可复核）

> 环境：`LD_LIBRARY_PATH=x4-re/arm-toolchain/usr/lib/x86_64-linux-gnu`，`arm-linux-gnueabi-objdump -b binary -m arm --adjust-vma=0x81e00000 -D /tmp/x3-feas/uboot.bin`；内核实测 `/tmp/audit2/ImageA|B`（由 `mtd3/mtd7` 的 lzma 解压，A 14,610,432B / B 14,524,416B）。

| 证据 | 地址/位置 | 结论 |
|---|---|---|
| flag CRC | `0x81e0df3c`：对前 12B 调 `0x81e0de38`（init 0xffffffff，表驱动反射、无 xorout），`rev r4,r0` 后与 `[flag+12]` 比较 | 大端存 `~zlib.crc32(前12B)`；A `0x842a3990`、B `0xde01aa3f` 均复算吻合（同时用 bitwise 反射实现复核） |
| flag 读取/映射 | `0x81e0df78..0x81e0e194`；`0x81e0e148` 为双坏分支（清 0 + `Boot from reserved partition`） | flagA 有效优先；否则 flagB；`env[0..1]=flag[0]`、`env[2..3]=flag[1]`、`env[4..5]=flag[2]`；→ `/proc bootflag` 显示 `kernel/rootfs/app = flag[0]/flag[1]/flag[2]` |
| `fhbootflag set` | `0x81e0dbc4..0x81e0de38`（`0x81e0dcac` 起 set 分支）：`strtoul(argv[2],NULL,16)` 低 8 位入 `[sp+8]/[sp+9]`，`[sp+10..19]=0`，CRC 大端入 `[sp+20..23]`；`flash_erase(0x200000,0x20000)`+`flash_write(0x200000,16)`；`0x280000` 同 | 与 `boot_format §3`、`upgrade_format §4.1/§6.2` 一致；`set 1` 得到 `01 01 00×10 de 01 aa 3f`；`set 0` 得到 A 值；`cur_system=0` |
| `flash imgread` 选槽 | `0x81e0d154` 起：`0x81e0d3b8` 取 env；`0x81e0d3d8` `r4=env[0]`；`0x81e0d3e4` `prepare_images`；`0x81e0d3f4` 判 0/非 0；`0x81e0d3fc..0x81e0d4dc` 分支 | 仅按 `env[0]` 选 root（mtdblock5/9）；A 槽路径先 B 后 A；B 槽路径先 A 后 B；**选中槽失败即 `mvn r4,#0; b 返回`，无回退** |
| `load_image` 根头校验 | `0x81e1cd00..0x81e1cd14` 比对根头首字与 `0xd00dfeed`；`0x81e1cdf0` 打印 `0x81e36bec`（`rootfs FDT_MAGIC or IH_MAGIC check fail.`）；`0x81e1ce24` `mvn sl,#0` 返回 -1 | 根文件系统 FIT 头**强制**；`filesystem@1/data` 值指针-基址→`info[2]`，长度→`info[3]`（`0x81e1cdb0..0x81e1cdc0`） |
| `load_image` 字符串表 | `0x81e1cd44..0x81e1cd64`：`[r8+12]`=off_dt_strings、`[r8+32]`=size_dt_strings，从 flash `rootfs_base+off_strings` 读入 | 方案 C 必须把 `off_strings` 指向安全区；不能依赖 0x29000cc 之后的数据区 |
| `load_image` 内核头 | `0x81e1cb74..0x81e1cb88`：首字须 `0xd00dfeed`，否则 `0x81e1cdf8` 判 uImage/报错→-1 | KernelX+0x100 起必须是 FIT；HDR2 不被解析 |
| `mtdchar_open` | 内核 A `0xc036f2bc`（B 同序列 `0x2e72f4`）：O_RDWR+奇数 minor→EACCES；`flags&0x400`、`[mtd+16]==0x1e91a4ad`、`[mtd+20]==0xb4852b7a` 否则 EACCES | A/B 内核均写保护；切到 stock B 也不能用 `/dev/mtdN` O_RDWR |
| stock 内核 config | 内嵌 `IKCFG_ST`（A/B 各 66,681B 解压后逐字节相同）；设备 `/proc/config.gz` 亦实测 | `KEXEC`/`BLK_DEV_INITRD`/`CMDLINE_PARTS`/`WATCHDOG` 均未开；`MTD_BLOCK=y`；A/B 内核配置完全一致 |
| 分区表 | U-Boot `0x81e370ac` 与 KernelA 内字符串：`2M[boot],512K[flagA],512K[flagB],5M[KernelA],28M[RootfsA],5M[KernelB],28M[RootfsB],43M[config]` | 合计 112MB；剩余 16MB（0x7000000..0x8000000）不属于任何 mtd；`reservearea/tclinux/tclinux_slave` 仅是内核里“可选分区名”字符串，不在当前布局 |
| mtd0 | `0x21000` LZMA→28,800B（AArch64 BL31）；`0x24400` LZMA→272,508B，sha256 `4c0f9ba7…` 与 `/tmp/x3-feas/uboot.bin` 一致 | 纠正 `boot_format §1` 的 0x21010→**0x21000** |
| 设备只读探测 | `/dev/mtdXro` 与 `sha256sum` 可用；`mtd0/1/2/3/4/6/7/10ro` sha 与 `x3_dump` 完全一致；`mtd11ro`= `1ff73511…` ≠ 备份 `5c56e953…` | 读回校验方案可行；**mtd11 是活动 UBI，备份已过期**；“全备份逐一核对一致”只对静态分区成立 |
| 坏块/ECC | `/sys/class/mtd/mtd0..11/bad_blocks=0, bbt_blocks=0, ecc_failures=0, corrected_bits=0` | 当前无坏块/ECC 错误迹象；BMT 表不可读 |
| 硬件 | PCI `14c3:0810/0811/7906/790a`；RC `PCI_COMMAND=0x0146`；`eth==eth3`；deviceinfo/poweron 见 §0.2 | 与 feas/RE_X3 的 live 结论一致 |

---

## 4. 可行性路线审查结论与修正项

### 4.1 路线结论

- **推荐“主线 6.18 + 参考工程 930-42/43/45 + 110 quirk + mt7915e + 默认 EEPROM + M1 不含 WED/NPU”** 的证据链成立：上游 6.18.71 确实无 EN7523 eth/switch/WED（`airoha_eth.c:3319-3322`、`airoha_npu.c:602`、`mt7530-mmio.c:14-16` 已复核）；参考工程确有 930-42（92 行）/930-43（153 行）/930-45（3055 行/5 文件）/110/100/0004（已复核），README/docs 的 200–400Mbps、eeprom -110 等陈述存在；X3 与参考板同 SoC/同 PCI ID/同 GSW+PHY 地址，路线合理；**混合方案不推荐**的判断成立。
- **工作量估计偏乐观**：feas 总估 2–4 人日（M1）。仅“镜像格式（HDR2/rootfs 头/strings/三段写入）+ 方案 C 分区/overlay + 自定义 sysupgrade/updater + DTS/pinctrl/eth/switch/PCIe + mt76 eeprom + 补丁 rebase”就显著超过 2–4 人日；叠加无串口 bring-up 的不确定性，建议按 **4–8 人日 + 风险缓冲** 重估；930-45 rebase 的不确定性（57 个新 airoha patches）仍是最大技术变量，建议先在拷贝树 `git apply --check` 并记录冲突面。
- **“仅切原厂 B 槽”是当前最值得先做的一步**（成本 1 次重启 + 1 次 flag 写），但必须先有 runbook/授权，且承认“B 起不来同样无法远程回”的残余风险。

### 4.2 必须修正/补充的点

1. **（阻断）方案 B 无效 → 改方案 C/A**（§1 P0#1）；`feasibility §6.1` 的“方案 B（推荐）”与“方案 C 仅在……时才成立”需改写为：方案 C 成立条件已被 U-Boot 反汇编确认（FDT 头 + strings 可达、不读 data）；方案 B 不可用。
2. **（阻断）sysupgrade/镜像形态**：参考板的“单分区 `tclinux_slave` + FIT”不能套用到 X3；X3 需写 KernelB + rootfs header + squashfs 三段，且 `image/Makefile` 产出必须是自定义容器/产物，不是单 FIT。`feas §8#11` 重写；`platform_do_upgrade` 需自定义并做失败回滚（写前校验）。
3. **TEXT_OFFSET/loadaddr**：0x88000/0x80088000 推导正确（0x88000 满足 `head.S` 的 0x8000 尾部与 2MiB PHYS_OFFSET 对齐）；target 级改动会破坏 EVB，需同步 EVB DTS（`/memreserve/ 0x80000000 0x88000`、usable-range 从 0x80088000）或接受 EVB 不可启动；在文档/构建脚本中标注“勿刷 EVB 镜像”。
4. **ATF/内存**：`/memreserve/ 0x80000000 0x88000` + `memory 0x80000000 0x20000000` 合理；vendor 仅 reserve 0x40000；`0x80040000..0x80088000` 为 bootloader 余量，保守 reserve 0x88000 只损失 544KB。`linux,usable-memory-range` 可选，若用须 `<0x80088000 0x1ff78000>` 且与 memreserve 不冲突（需首启验证；EVB 的 0x80200000 不能照抄）。
5. **PCIe quirk**：X3 stock RC `PCI_COMMAND=0x0146`（vendor 已开 mem/busmaster），不代表主线不需要 110；参考板同一 RC 无 quirk 时为 0x0140 且 MMIO 挂死是实测。**首版必须带 110**；首启前只读 `lspci -vv`/config 留档；调试期绝不先读 endpoint BAR（参考板 `readl()` 挂死整机）。
6. **Wi-Fi EEPROM/校准**：只读确认 `/fhdata/wlan` 仅 `RT30xxEEPROM_5.bin`（Realtek，疑为遗留），`/fhconf` 无 7916/eeprom 命中，`/etc` 仅有 Realtek EEPROM；**无 MT7916 per-unit 校准文件** → M1 只能用默认 `mt7916_eeprom.bin`（`0004` patch 或 `006` DT eeprom-name），RF 质量/功率/频偏非整机最优；`/fhdata` factory 区是否另有校准未验证（可另查）。`feas §5.2`“/fhdata/wlan 可能存 per-unit 校准”应更正为“未发现 MT7916 校准”。
7. **MAC**：需补齐 eth1/eth2（`f0:11:22:33:44:61/52`）与 eth3（`…:53`）；固定 MAC 是“本机值”，换机/还原需改；建议 DTS 固定 + 文档列全表；或二期从 `/fhconf` 解析。
8. **PPE flowtable**：stock HWNAT 证明硬件/PPE 512 SRAM 可用，但主线 930-45 的 `airoha_ppe` 未在参考板验证 offload（`ppe_stats_entries=0`、未测）→ M2 需单独验证（nft flowtable + PPE 计数/debugfs），不得在 M1 承诺；若 offload 不工作，M1 的 NAT/转发走 CPU（2×A53，真实频率未知）可能低于 stock hw_nat。
9. **“性能最优/最牛逼”与 M1 的冲突（必须改表述）**：
   - M1（无 WED/NPU、默认 EEPROM、无 per-unit 校准、无线走 mac80211 正常路径、有线未验证 offload）**不能宣称性能最优或优于原厂**；参考板同形态手测仅 200–400Mbps（未 benchmark）；X3 stock 有 WHNAT/WED/NPU/PPE 全套加速 → **M1 的 Wi-Fi/转发性能有可能低于 stock**，必须明说。
   - 建议最终报告/计划写成三阶段：**M1 可引导、可联网、可回退、可配置持久化（功能里程碑，性能基线待测）→ M2 有线 PPE flowtable offload（中风险）→ M3 WED/NPU（引入 `airoha_kernel`/PR #20104，高风险、未成熟、PR open/dirty）**；把“性能提升最大/最牛逼”作为 M3 目标而非 M1 承诺，并给出可量化验收（iperf3 双向、有线/无线、NAT/桥接、与 stock 对比、CPU 占用）。
   - 若用户把“性能最优”当硬指标：M1 不能算达标；要么接受 M3 的不确定性与高投入，要么重新评估“保留 stock 4.4 + 仅改用户态”的混合/最小改动方案（但文档已论证收益低、风险高——需与用户确认优先级）。
10. **CPU 频率/性能**：DTS `clock-frequency=<80000000>` 是占位；stock 无 cpufreq、BogoMIPS 50.00 无意义；M1 应先读 `clock-frequency` 或 clk 树/实测来定性能预期；不要引用 80MHz。
11. **930-46..51**：参考工程现已有 930-52..60/940/950 等更多补丁；报告写“参考 930-42..51”已略旧，但“X3 只需要 42/43/45、不搬 46..51”的结论不变；建议引用时以 `930-42/43/44/45` 为准并注明 HEAD（7f6aa01，2026-12-24）。
12. **PR #20104**：复核 `open, merged=false, mergeable=false/dirty, updated 2026-12-25`，288 文件、+117,863/−714、base `20ce293`、head `faefb633` 与报告一致；但 `/tmp/x3-feas/pr_0301-*.patch` 仅 162 行（PR 元数据为 +1299），是提取不完整；后续若照它移植需重新从 PR 拉取（报告引用的是 PR 元数据，不矛盾，但临时文件不可直接用）。
13. **“source-only”与体积**：`FEATURES+=source-only` 下所有 kmod 必须进 `DEVICE_PACKAGES`；方案 C mtd9 仅 0x1be0000（27.87MB），需为 overlay 留空间 → squashfs 建议 ≤ 24–26MB；luci+mt76 固件+kmods 需核算，不要等到构建末尾才发现超限。
14. **DTS 分区重叠**：vendor 用容器/子分区（mtd6 与 mtd4/5 重叠）；6.18.71 `mtdpart.c` 未发现重叠拒绝逻辑（可支持），但主线 DTS 若沿用 mtd4/5/6 重叠需以 dmesg `/proc/mtd` 验证；更简单是仅定义必要的 mtd0..9 + config（保持 mtd7/8/9 编号），减少重叠。

---

## 5. 独立抽查数字结果（不依赖现成解析器）

> 脚本 `/tmp/audit2/verify.py`、`check2.py`、`test_pack*.py`；只读 `x3_dump/`；未调用 `x3_image_parse.py`/`x3_image_pack.py` 的解析函数来“复算本表”（工具自检另列）。

| 项 | 文档值 | 独立复算 | 结论 |
|---|---|---|---|
| flagA 16B | `00×12 84 2a 39 90` | 同；`~zlib.crc32(00×12)=0x842a3990`，BE 字节 `84 2a 39 90` | ✅ |
| flagB 16B | `01 01 00×10 de 01 aa 3f` | 同；`~zlib.crc32(01 01 00×10)=0xde01aa3f`，BE `de 01 aa 3f` | ✅ |
| flag 分区余量 | 其余 0xFF | mtd1/mtd2 16B 之后全 0xFF（到 512KB） | ✅ |
| HDR2 A | total 0x43e624 / crc 0x6b4cf402 / klen 0x43c112 / rlen 0x1b78a8a | 同；`~zlib.crc32(FIT)=0x6b4cf402`；`0x100+0x43e524=0x43e624` | ✅ |
| HDR2 B | total 0x438eac / crc 0xd9abebc1 / klen 0x43699b / rlen 0x19bec73 | 同；CRC 复算吻合 | ✅ |
| FIT A | total 0x43e524；fdt@1 off 0xf4 len 0x1f2f；kernel@1 off 0x209c len 0x43c112；load/entry 0x80088000；tail 0x1b4 零 | 同；`off_str=0x43e304, size_str=0x6c, size_struct=0x43e2cc`；`total=off_str+0x6c+0x1b4` | ✅ |
| FIT B | total 0x438dac；kernel@1 off 0x209c len 0x43699b | 同；`off_str=0x438b8c` | ✅ |
| kernel sha1 | A `483a5ce5…`；B `fa5f4be2…` | 对 kernel@1 lzma 字节 sha1 匹配 | ✅ |
| kernel lzma | A 14,610,432B；B 14,524,416B | 解压后长度与头内 u64 一致；A/B 解压内容与 `/tmp/x3-feas/vmlinux.raw`（A）尺寸一致 | ✅ |
| Rootfs A | total 0x1b78dfe；off_str 0x1b78bfc；size_str 0x4e；size_struct 0x1b78bc4；data off 0xcc len 0x1b78a8a | 同；squashfs `bytes_used`=0x1b78a8a 与 data len 完全一致；sha1 匹配；`total=off_str+0x4e+0x1b4` | ✅ |
| Rootfs B | total 0x19befe6；off_str 0x19bede4；data off 0xcc len 0x19bec73 | 同；squashfs bytes_used 一致；sha1 匹配 | ✅ |
| tclinux_info | `0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a,0x438dac,0x209c,0x43699b,0xcc,0x19bec73` | 由 A/B 字段重建逐项相同；**设备只读 `/proc/cmdline` 实测同串** | ✅ |
| 0x1b4 尾部 | kernel/rootfs 均有 0x1b4 零填充 | A/B kernel、A/B rootfs 尾部零填充均为 0x1b4；FIT 总长后余量全 0xFF | ✅ |
| mtd0 | U-Boot 272,508B sha `4c0f9ba7…` | `mtd0+0x24400` LZMA 解压 272,508B，sha 匹配；BL31 实际在 **0x21000**（28,800B） | ⚠️ 偏移修正 |
| 分区/镜像大小 | KernelA/B 5MB、RootfsA/B 28MB、mtd9 0x1bfff34 | mtd3/7=0x500000；mtd6/10=0x1c00000；mtd4=204B；mtd11=0x2b00000；0x1c00000−0xcc=0x1bfff34 | ✅ |
| squashfs 上限 | “squashfs 可放到 0x1bfff34” | 装进 0x1c00000 的 FIT 最大 data=**0x1bffc8c**（比 0x1bfff34 少 680B） | ⚠️ 文档略夸大 |
| 坏块 | 未知/0 | sysfs 全 0（mtd0..11）；BMT 尾部不可读 | 部分确认 |
| `x3_image_pack.py` | Rootfs 重打包与原厂逐字节一致；Kernel 自检通过 | Rootfs 输出 == 原厂 `[:totalsize]`（原厂分区尾 0xFF 补齐）逐字节一致；Kernel 重打包 HDR2 CRC/FIT total/sha1/lzma 全过；换 dtb 长度（12000/16000/40000）`koff` 自动重算正确；压缩流比原厂 A 小 1293B（与文档“~1.3KB”一致） | ✅（“逐字节”应表述为“FIT 总长范围内逐字节”） |
| `x3_image_parse.py` | 输出与 boot_format 表一致 | `info` 输出 10 数、A/B 五项、`MATCH`；`issues: none` | ✅ |
| mtd11 备份 | “sha256 与设备逐一一致” | 备份 `5c56e953…` vs 现设备 `/dev/mtd11ro`=`1ff73511…`（活动 UBI 已被运行时写入）；其余静态分区仍一致 | ⚠️ 仅 mtd11 |
| 设备侧 A/B | — | `mtd0ro/1ro/2ro/3ro/4ro/6ro/7ro/10ro` 的 sha 与 `x3_dump` 全部一致；`mtd1` erasesize=131072/writesize=2048；`mtdblock8` size=0、`mtdblock9`=57343 扇区 | ✅ |
| B 内核日期 | “2023-06-30 左右” | 字符串 `Fri Jun 30 01:28:11 CST 2023` | ✅ |

---

## 6. 文档一致性/矛盾清单

| # | 位置 | 问题 | 建议 |
|---|---|---|---|
| 1 | `upgrade_format §4.2` L198 | 写 `totalsize = total_len - 0x100（A 0x43e524、B 0x438eac）`；B 应为 **0x438dac**（0x438eac 是 HDR2 total；同节 L199 自己又写 0x438dac） | 改 0x438dac；与 boot_format §4.1/§4.3 统一 |
| 2 | `upgrade_format §4.2` L200、§8 | “mtd5/mtd9 是对应 squashfs 数据（A/B 均 29,359,924 B）”“rootfs 数据大小 29,359,924”；实际 A=28,805,770（0x1b78a8a）、B=26,995,827（0x19bec73）；29,359,924 是分区长度；`rootfsA/B.sqfs` 是含尾部填充的 mtd5/mtd9 原始分区 | 区分“分区长度/数据长度”；引用 boot_format §4.2 |
| 3 | `upgrade_format §4.2` L199 | “第三项≈0x43c112（未完全解）/第五项≈rootfs 数据长度” | 已被 `boot_format §4.3` 取代；在 upgrade_format 加“更正注记：见 boot_format §4.3，tclinux_info=A/B 各五项”；RE_X3 §10 已提，但 upgrade_format 本身未标 |
| 4 | `upgrade_format §4.1`/§0、`RE_X3 §3`、`boot_format §3` | CRC 表述三种：反射 0xEDB88320 大端 / 多项式 0x04C11DB7“字节序交换后小端”/bswap；**字节结果一致**，但读起来像矛盾 | 全文统一：“反射 CRC-32（poly 0xEDB88320, init 0xffffffff, xorout 0）= `~zlib.crc32`；`crc_be` 按大端存 +12..+15”；HDR2 的 CRC 用同一函数但按小端存 +0x0c（明确对比） |
| 5 | `boot_format §1` | BL31 LZMA 写 `0x21010`；实测 `0x21000`（`5d 00 00 80 00…`，解压 28,800B）；RE_X3 §1 也写“0x21010?” | 改 0x21000 |
| 6 | `boot_format §7` | “mtd8 204B 无 mtdblock”；实际 `/dev/mtdblock4`、`/dev/mtdblock8` 节点存在，但 `mtdblock8` size=0 扇区（不可用）；且 `mtdblock9`=57343 扇区 | 改成“mtdblock8 为 0 扇区不可用；整段 RootfsB 用 mtdblock10；方案 C header 经 mtdblock10 偏移 0 写” |
| 7 | `boot_format §4.2/§6.3` | “squashfs 可放到 0x1bfff34” | 改为“FIT total ≤ 0x1c00000 ⇒ data ≤ 0x1bffc8c；方案 C 的 mtd9 仅 0x1be0000” |
| 8 | `feasibility §2.3` | `dts/en7523.dtsi`“当前 199 行” | 实际 **226 行**（`git status` 干净，树未被改） |
| 9 | `feasibility §6.1` | 方案 B（推荐）无效；方案 C 的成立条件已确认；方案 A 的“只读/无 rootfs_data”后果正确但未给 overlay 方案 | 按 §1 P0#1 重写；把“方案 B 会失败”的证据（U-Boot 0x81e1cd00/0x81e1cdf0、字符串 0x81e36bec）写进文档 |
| 10 | `feasibility §8#11` | `platform_do_upgrade` 只写“目标 rootfs 分区” | X3 需写 KernelB + rootfs header/strings + squashfs 三段；参考板 `tclinux_slave` 单分区不可套用；M1 可先手工 updater |
| 11 | `feasibility §7.2` | “U-Boot 是否要求 HDR2 字段/CRC 等 boot_format” | 已解：U-Boot 不解析 HDR2（读 `KernelX+0x100` 的 FIT）；**强制的是 rootfs FIT 头**；HDR2 仅 0x100 前缀 + 工具兼容；Kernel sha1 由 bootm 校验 |
| 12 | `feasibility §5.2/§6.1` | “/fhdata/wlan 可能存 per-unit 校准”“BMT 状态未知” | 只读实测：`/fhdata/wlan` 仅 `RT30xxEEPROM_5.bin`，`/fhconf` 无 7916/eeprom；坏块 sysfs 全 0、BMT 仍未知；按 §4.2 更新 |
| 13 | `feasibility §4.2`/`§9` | “110 quirk 推断必需；建议先验证 X3 的 PCI_COMMAND” | 已读：X3 stock RC `0x0146`（vendor 开了 mem/busmaster）；结论仍是“首版带 110 + 首启验证”，但不要把 stock 的 0x0146 当“无需 quirk” |
| 14 | `RE_X3 §2` | “sha256 与设备 /dev/mtdXro 逐一核对一致” | 现仅 mtd0/1/2/3/4/6/7/10 仍一致；mtd11 因活动 UBI 已变（`1ff73511…`）；补注“mtd11 为时刻快照，不是当前状态；恢复/回退勿依赖它” |
| 15 | `upgrade_format §6.3` | 读回用 mtdblock；“rootfs 挂载失败会回滚（推断）”；“B 启动失败可串口/写回 A flag”；/tmp 备份重启即失未提 | 按 §2 #6/#7/#8 修改；明确主线无 vendor 回滚、无串口无远程回退；/tmp=ramfs |
| 16 | `boot_format §7` | “bootcmd 的 `;bootm` 仍会执行”——未动态验证（不影响结论） | 标【推断】；把已确认的“flash_cmd 无回退分支”作为主证据 |
| 17 | `feasibility §12`/`§4.2` | 参考工程 HEAD 已更新（7f6aa01，2026-12-24；930-52..60/940/950 已有）；报告写“930-42..51”略旧 | 注明“仅采用 930-42/43/45（+44 可选）”；引用时以文件为准 |
| 18 | `/tmp/x3-feas/pr_0301-*.patch` | 提取文件仅 162 行，PR 元数据 +1299 行（报告数字对，但临时文件不完整） | 后续移植从 PR 重新拉取；或不要用该临时文件 |

---

## 7. 未解问题/建议后续

1. **X3 UART 焊盘/串口**：未确认可及性；这是唯一“通用兜底”。建议在刷写前拆机确认（或明确放弃并书面接受变砖风险）；若找到，先做“仅切原厂 B + 串口回 A”演练。
2. **vendor BMT 表/尾部 16MB**：当前不可读；建议只读确认（U-Boot 命令/厂商工具/编程器读）BMT 是否空表；若空表，主线无 BMT 的假设成立；若存在 remap，需重新评估 raw 写入方案。
3. **实际 CPU 主频/性能基线**：读 clk 树/`/proc/tc3162` 或实测（stock 无 cpufreq）；iperf3 对比 stock 与 M1/M2/M3。
4. **930-45 rebase 冲突面**：建议在拷贝树实际 `git apply --check`，产出冲突清单；评估是否改用 `airoha_kernel` 最新 EN7523 段重切。
5. **方案 C 的 rootfs 头/字符串布局**：需写一个小工具/测试（构造 header+strings、验证 U-Boot 0x81e1cd00 路径逻辑）；最稳妥是先做“原厂 B 槽”验证后再写 B 槽；也可先用原厂 header 形状 + 把 `off_strings` 改到 0x1000 做单元测试（只读解析逻辑测试，不上设备）。
6. **rootfs 头 `off_strings` 方案的 U-Boot 行为**：本审核仅静态确认 U-Boot 会从 `rootfs_base+off_strings` 读；建议在首刷前用“仅写 RootfsB 头+已有 squashfs”在 B 槽做一次启动验证（需先通过原厂 B 验证与授权）。
7. **OpenWrt sysupgrade 镜像格式**：M1 是否先用手工 updater（推荐，减少变量），sysupgrade 放 M2；需同步更新 `feas §8` 与构建脚本。
8. **回退演练**：M1 首启成功后，务必执行“从 OpenWrt 写回 A → 验证 stock A → 再切回 B”全链路，并保存日志；否则不能算“可回退”。
9. **性能/范围与用户对齐**：见 §4.2#9；建议由 lead 与用户确认 M1 是“功能可用”而非“性能最优”，并把 WED/NPU 作为独立里程碑/预算项。
10. **`x3_image_pack.py` 的 `pack` 只产 vendor 形状 rootfs**：方案 C 需扩展；另外 `pack` 固定输出 `KernelB.bin/RootfsB.bin/flag*.sector`，建议加 `--slot`/`--layout` 与自检（A 槽不变性、分区边界、header 核对）。

---

## 附：本次审核产生的文件/只读操作

- 临时脚本/中间产物：`/tmp/audit2/verify.py`、`check2.py`、`test_pack*.py`、`probe_x3*.py`、`ImageA|B`、`dtbA|B.dtb`、`configA|B.txt`、`repackK*.bin`、`load_image.asm`、`flash_cmd.asm`（未写入项目目录，未改现有文件）。
- 设备只读访问：telnet root 下仅 `cat/ls/od/grep/sha256sum/dd if=/dev/mtdXro`、`free/df/ps`；**未写 flash、未写 /tmp 文件、未重启、未改配置、未上传**。
- 如需复核本报告数字：`python3 /tmp/audit2/verify.py`（依赖 `x4-re/x3_dump/` 只读文件）。

*审核报告完。*
