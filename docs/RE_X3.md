# 雷神 X3（FiberHome SR3101FA_R1A / EcoNet EN7523 系）逆向档案

> 目标：为"性能最优 OpenWrt 移植"提供带证据的逆向基础。所有结论都会经独立审核（≥2 轮）后才用于刷写。
> 设备：192.168.1.13；原厂 RP0104；2026-12-30 建立；只读/离线分析为主（设备后续已完成 OpenWrt 移植并运行于 B 槽）。

## 0. 结论速览

> 说明：§0 表格与下文 §1–§11 记录的是 **2026-12-30 初始逆向时的原厂 A 槽状态**（当时 A 槽 rootfs、bootflag=0，文中“当前”均指该时点；当前运行 M6 #5 见 §24）；当前设备已在 B 槽运行 OpenWrt M6 #5（A 槽仍保留原厂未动），见文末 §22–§24（M6 #4 见 §23，M6 #5 见 §24）。

| 项 | 结论 | 证据 |
|---|---|---|
| 型号/版本 | `SR3101FA_R1A`，`RP0104`，web Description=`X3`，serial `X3SN000000000000` | `/cgi-bin/ajax?ajaxmethod=get_base_info`；`/etc/fwver.conf`=7.3.267.0_v000；`/etc/release` BUILDDATE 2024-04-30 |
| SoC | EcoNet/Airoha EN7523 系（web CPU `EN7562CT`；内核 DTB `econet,en7523`），2×Cortex-A53（CPUID 0xd03）跑 **ARMv7 32 位** | `/proc/cpuinfo`；KernelA FIT dtb |
| 内核 | Linux **4.4.115**（Buildroot 2015.08.1, gcc 4.9.3），SMP，`Tue Apr 30 18:20:41 CST 2024` | `/proc/version` |
| 内存 | 512MB（`free` total 463736KB；DTB memory 0x80000000） | `free`；cmdline `sdram_conf=0x00108893` |
| 存储 | 128MB SPI-NAND（`brcmnand`? 不，EN7523 SPI-NAND），A/B 双槽 + config/userdata/factory/reserved | `/proc/mtd`、`/proc/partitions`、`/sys/class/mtd/mtd*/offset` |
| 根文件系统 | squashfs（lzma，256K? block 128K；`*** 见下`），只读；`/fhconf`(rw)、`/fhdata`(ro)、`/plugs`(rw) 为 UBI2 卷 | `mount`、`unsquashfs -s` |
| Wi‑Fi | 2×PCIe MediaTek **MT7916**（`14c3:7906`、`14c3:790a`），厂商驱动模块 `mt7916_ap`；接口 ra0/ra1/rai0/rai1（2.4G/5G 与多 VAP） | `lspci`、`/sys/module`、`/sys/class/net/*/address` |
| 有线 | 4×GE LAN：`eth0..eth3`（内建 EPHY，ephy_addr 9..12）；上联 `eth`（FE MAC / 2.5G/HSGMII 或 WAN 口）；硬件加速 FE/QDMA/NPU/PPE（PPE 512 FOE） | `/var/poweron.log`、vendor DT、`/proc/modules` |
| 启动 | `mtd0`=ATF BL2/BL31 + EcoNet 定制 **U-Boot（tcboot）**（LZMA 压缩，链接 0x81e00000）；无 TPL/CFE | `mtd0.bin` 解压/反汇编 |
| 槽位 | `flagA`(0x200000)/`flagB`(0x280000) 各 16B；byte0=kernel 标志、byte1=rootfs 标志、byte12..15=CRC32 大端字节序（等价 bswap32 小端存）；当前值 12×0 + `84 2a 39 90` 合法（kernel=rootfs=0） | U-Boot 0x81e0df78/0x81e0df3c/0x81e0e03c；`mtd1/2.bin` |
| bootflag | 0 → Main Image：KernelA(root=/dev/mtdblock5)；1 → Second image：KernelB(root=/dev/mtdblock9)；取 flagA（CRC 合法）否则 flagB，都坏 → "Boot from reserved partition" | U-Boot `imgread` 0x81e0d3a4..0x81e0d6xx |
| U-Boot 命令 | `imgread`、`imgwrite`、`upgrade`、`fh_upg pool_time upg_recv_timeout image_pool_time`、`fhbootflag get|set 0/1`、`fhhwcfg`、`fhuart`、`bootflag read|swap`(stub) | U-Boot 命令表 0x81e3bbxx、函数 0x81e0d7ec/0x81e0d864/0x81e0dbc4 |
| 镜像格式 | Kernel = `HDR2`(0x100)+FIT(kernel+dtb，lzma)；Rootfs = FIT 头(204B)+squashfs；KernelA/B 与 RootfsA/B 结构相同 | `mtd3/mtd7/mtd4/mtd6/mtd8/mtd10`；见 `reports/boot_format.md`（子智能体） |
| 升级 | 用户态 `libblapi_system.so`（tclinux/tclinux_slave、TRX header、`/tmp/dual_image_boot_flag`、`/userfs/bin/mtd readflash/writeflash`、`blapi_system_set_boot_flag*`、`secure_upgrade`）；U-Boot 内 `fh_upg` | 见 `reports/upgrade_format.md`（子智能体） |
| 版本差异 | rootfsA 构建 2024-04-30；rootfsB 构建 2023-06-30；两者 `fwver.conf` 都写 7.3.267.0_v000（B 为旧构建/备用槽，待进一步确认） | squashfs superblock 时间、`x3_rootfsB/etc/fwver.conf` |
| 恢复入口 | 原厂 web 后门 `/telnet?enable=1&key=<br0 MAC 大写>`（X3 br0 MAC `f0:11:22:33:44:50` → key `F01122334450`）；telnet 登录 `admin`/`hg2x0334450`（MAC 后 6 位派生），`su` root 密码 `f1ber@dm!n334450` | 实测（2026-12-30） |

## 1. 物理/NAND 布局（`/proc/mtd` + `/sys/class/mtd/*/offset`）

| mtd | 名称 | flash 偏移 | 大小 | 用途/现状 |
|---|---|---|---|---|
| 0 | boot | 0x000000 | 0x200000 (2MB) | ATF BL2 + BL31(LZMA@0x21000) + U-Boot(LZMA@0x24400→272508B)；其余 0x40000 后为 0/FF |
| 1 | flagA | 0x200000 | 0x80000 (512K) | 16B 有效数据（12×0 + 84 2a 39 90），其余 FF |
| 2 | flagB | 0x280000 | 0x80000 | 同 flagA |
| 3 | KernelA | 0x300000 | 0x500000 (5MB) | HDR2+FIT（当时主内核） |
| 4 | RootfsA_Header | 0x800000 | 0xcc (204B) | FIT 头（FDT） |
| 5 | RootfsA_Data | 0x8000cc | 0x1bfff34 | squashfs（lzma，当时根） |
| 6 | RootfsA | 0x800000 | 0x1c00000 | = mtd4+mtd5 |
| 7 | KernelB | 0x2400000 | 0x500000 | HDR2+FIT（备用槽内核，2023 构建） |
| 8 | RootfsB_Header | 0x2900000 | 0xcc | FIT 头 |
| 9 | RootfsB_Data | 0x29000cc | 0x1bfff34 | squashfs（B 槽根） |
| 10 | RootfsB | 0x2900000 | 0x1c00000 | = mtd8+mtd9 |
| 11 | config | 0x4500000 | 0x2b00000 (43MiB) | UBI2：vol0 userdata 8.1MB→/fhconf(rw)、vol1 factory 3.0MB→/fhdata(ro)、vol2 reserved 28.1MB→/plugs(rw) |
| 12..14 | userdata/factory/reserved | — | 8.1/3.0/28.1MB | ubi2 卷的 gluebi 映射（非独立物理分区） |

## 2. 全量备份（已完成，设备只读）
`x4-re/x3_dump/`：`mtd0.bin, mtd1.bin, mtd2.bin, mtd3.bin, mtd4.bin, mtd6.bin, mtd7.bin, mtd10.bin, mtd11.bin`（原始解压后）及对应 `.bin.gz`；sha256 与设备 `/dev/mtdXro` 逐一核对一致：
- mtd0 `57230a53…0cd21`；mtd1/mtd2 `28c910a5…80eb0`；mtd3 `e4df7f7d…eaf66`；mtd4 `2918f220…dec51`；mtd6 `f9891045…26a08`；mtd7 `c3aa8d8f…47c68d`；mtd10 `4709c3f2…62759e`；mtd11 `5c56e953…3f70a2`。
- `rootfsA`/`rootfsB` 已解包到 `x3_dump/x3_rootfsA`、`x3_dump/x3_rootfsB`（squashfs 4.0 lzma，block 128K）。
- 尚未单独备份：`/fhconf`、`/fhdata`、`/plugs` 的文件级 tar（镜像已含 mtd11 原始 UBI，可再补 tar）。

## 3. 启动链与槽位机制（已逆出关键部分；细节见 `reports/boot_format.md`）
- BootROM → mtd0 的 ATF BL2 → BL31 → EcoNet U-Boot（`tcboot`）→ `sdk? bootcmd`：U-Boot `imgread` 读 flagA/flagB → 取 bootflag（0/1）→ 选择 KernelA/RootfsA 或 KernelB/RootfsB，设置 `root=/dev/mtdblock5 ro` 或 `/dev/mtdblock9 ro`、`rootfstype=squashfs`、`bootflag=%d`、`tclinux_info=…`、`console=ttyS0,115200n8` 等 → 解压/加载内核（HDR2+FIT）→ 跳转。
- flag 结构（U-Boot 0x81e0df3c/0x81e0df78 反汇编 + 实测）：16 字节 `[kernel_flag, rootfs_flag, 10B rsv, crc32_swapped]`；CRC32 多项式 0x04C11DB7、init 0xffffffff、无 final xor，结果按大端字节序存放（等价 bswap32 后小端；LE 读作 0x90392a84，BE 值 0x842a3990）。当前 flagA=flagB 均为 kernel=rootfs=0（主镜像），CRC 校验通过。
- `fhbootflag get` 打印两个 flag 分区内容；`fhbootflag set 0|1` 会把 flagA 与 flagB 都写成 kernel=rootfs=value（并重算 CRC，擦除 0x20000 后写入）；`bootflag read/swap` 在 U-Boot 里是返回 0 的 stub（无实际作用）。
- 验证失败行为（`Parse main/second image fail.` 分支）与是否自动回退仍在细化（见 boot_format 报告）。
- 当时 bootflag=0（A 槽）：KernelA+RootfsA；`/proc/driver/fhdrv_kdrv/bootflag`、`mount-fs.sh` 的 `active_app` 也记录 `bootflag`。

## 4. 用户态升级（详见 `reports/upgrade_format.md`）
- 线索：`/lib/libblapi_system.so` 导出 `blapi_system_secure_upgrade`、`blapi_system_set_boot_flag`、`blapi_system_get_current_boot_flag`、`blapi_system_set_boot_flag_swap`、`blapi_system_check_crcflag`、`blapi_system_checkimageCrc`、`blapi_system_write_bob_to_flash`；字符串 "tclinux"/"tclinux_slave"、"Bad trx header"、`/userfs/bin/mtd readflash/writeflash`、`/tmp/dual_image_boot_flag`、`mtd -f writeflash /tmp/gpon_bob.conf 1280 %d reservearea`。
- web `/www/cgi-bin/ajax` 有 upload/upgradeimage/auto upgrade，`/var/WEBImage`、`/var/Image` 等；具体调用链见子智能体报告。
- 计划：**不直接用原厂升级包**；优先走"直接写 B 槽 KernelB/RootfsB+设置 flag=1"的方式（需 boot_format 配方 + 审核），原厂升级机制作为对照/回退手段。

## 5. 硬件映射（OpenWrt 相关，详见 `reports/feasibility_mainline.md`）
- **Ethernet**：vendor DT `frame_engine@1fb50000`（3 段 reg：0x1fb50000/0x2600、0x1fb54000/0x4000、0x1fb58000/0x8000）、`gdma@1fb30000`、`npu@1e800000`（0x60000+0x313000）；驱动模块 `fe_core/eth/eth_ephy/qdma_lan/qdma_wan/hw_nat/mt_whnat/npu/lro_lan/lro_wan/tso2` 等；`eth`（上联）+`eth0..eth3`（内建 EPHY，ephy_addr 9..12）；br0=eth0..3+Wi-Fi；当前实测 br0 IPv4 192.168.0.13、br0:100 192.168.1.13（与原厂 X4 的 serviceMgr 地址公式类似）；`eth` 不在 br0 里（2.5G/WAN 或 CPU 口，待确认）。
- **Wi‑Fi**：PCIe 01:00.0 `14c3:7906`、02:00.0 `14c3:790a`（class 0280）；vendor 驱动 `mt7916_ap`（模块/内建）；接口 ra0/ra1/rai0/rai1 等；MAC：br0/eth/eth0 `f0:11:22:33:44:50`；ra0 `f0:11:22:33:44:60`；rai0 `f0:11:22:33:44:68`。
- **USB/PON**：vendor DT 有 xhci@1fab0000、pon_hsgmii、sgmii_p0/p1、sgmii_u0、xsi@1fa60000、wed/wed2、thermal、gpio、uart、nand@1fa10000 等（OpenWrt 是否需要驱动 PON：当前 X3 只作 AP/桥接用有线+Wi‑Fi，PON 光口未接，可不做）。
- **OpenWrt 主线现状**：`target/linux/airoha` 有 `en7523` 子目标（ARCH=arm、cortex-a7、kernel 6.18；SNAND/PCIe/UART/GPIO/pinctrl/clk 支持在补丁里），但 EVB DTS 未启用 Ethernet；主线 `airoha_eth` 只匹配 `airoha,en7581-eth`/`an7583-eth`；EN7523 以太网（FE/QDMA/NPU/PPE + 内建 EPHY）与 MT7916 的完整支持需评估/适配（见 feas 报告）。

## 6. 性能最优移植方案（待 feas 报告确认后定稿）
- 首选：**主线 OpenWrt 6.18（airoha/en7523）+ mt76（MT7916）+ airoha FE/QDMA/PPE/NPU 硬件 offload + nftables flowtable**；保留原厂 A/B 槽：先只写 B 槽（KernelB/RootfsB）并从 B 槽启动验证，A 槽原厂固件始终保留。若 EN7523 以太网主线缺口太大，则退回"厂商 4.4 内核 + OpenWrt armv7 musl 用户态"混合方案（性能上限较低）。
- 流程门禁：P1 逆向（3 份报告：boot_format / upgrade_format / feasibility_mainline）→ P2 构建/适配 → P3 镜像+刷写/回退脚本 → **独立审核 #1（逆向与方案）与 #2（镜像/刷写/回退），≥2 轮且全部通过才允许刷入** → P4 只写 B 槽、验证启动/回退 → P5 性能对比测试。

## 7. 未知项/待办
- bootflag=1 时 U-Boot 对 KernelB/RootfsB 的完整校验/加载行为；校验失败后的确切回退/停机行为（是否可能变砖）；是否可在无串口下安全试错。
- `tclinux_info` 数字的确切含义；`fh_upg` / `tclinux_allinone` 的升级路径。
- B 槽原厂（2023 构建）是否与当前 2024 硬件完全兼容（用于"仅切 flag 到 B"的安全验证）。
- 原厂升级包（如 `SR3101FARP0104.img`）的格式/签名/加密（若要走官方升级通道）。
- EN7523 主线以太网/EPHY 适配量；MT7916 在 mainline mt76 的支持（fw/校准数据来源：`/fhdata`? `/etc/wlan`?）。
- OpenWrt 在 128MB NAND 上的分区/UBI 方案（原厂 mtd11 config UBI 是否复用/保留）。
- X4 遗留：v2 镜像已构建（`x4-re/owrt/x4-owrt-25.12.7-rootfs.squashfs` sha256 `cde9123b…`）；X4 仍卡在 v1 镜像（槽2）+ 无串口；恢复需 TTL/维修。

## 8. 工作目录
- `<workspace>/x3-owrt/`：`openwrt/`（源码+feeds）、`env.sh`（本机工具 sysroot）、`reports/`（子智能体报告）、本文件。
- `<workspace>/x4-re/x3_dump/`：NAND 备份 + 解包 rootfs；`x3_shell_lib.py`：X3 telnet root 只读/受控操作。

## 9. 升级/槽位/闪写通路（2026-12-30 17:30 更新，REA/Ghidra + 实测）

### 9.1 用户态 bootflag / 升级框架（REA 反编译）
- `libblapi_system.so`（`x3_rootfsA/lib/`，SHA256 d0fb7b14…）：
  - `blapi_system_get_current_boot_flag`(0x12aec)：`/userfs/bin/mtd readflash /tmp/dual_image_boot_flag 1 2097152 reservearea`，读 1 字节；仅当为 ASCII '0'(0x30)/'1'(0x31) 时返回 0/1，否则 0；失败 -1。
  - `blapi_system_set_boot_flag`(0x12ce4)：`tclinux`→写 ASCII '0'；`tclinux_slave`→ASCII '1'；再 `mtd writeflash /tmp/dual_image_boot_flag 1 2097152 reservearea`。
  - `blapi_system_set_boot_flag_swap`(0x12be4)：读当前 flag（0/1），写反值（0→'1'，否则 '0'）到同一位置。
  - `blapi_system_check_crcflag`(0x12e54)：flag→`imgidx=(flag==0)`，调 `blapi_system_checkimageCrc(imgidx)` 并打印 checksum。
  - `blapi_system_checkimageCrc`(0x129c8)：imgidx 0→设备 "tclinux"，1→"tclinux_slave"；`mtd_open(name)`（`libapi_lib_utility.so`：/proc/mtd 按 label 匹配→/dev/mtdN）；读 0x100 字节：magic=="HDR2"(LE 0x32524448)、word[8]>0xff（=0x43e624=0x100+FIT大小）、word[12]=0x6b4cf402；对 (word[8]-0x100)=0x43e524 字节算 CRC32 与 word[12] 比。
  - `blapi_system_secure_upgrade`(0x1283c)：**空壳**（仅日志，return 0）。
- `tcci`(/usr/bin/tcci)：`sys bootflag read/swap/checksum`→调 `blapi_system_get_current_boot_flag`/`set_boot_flag_swap`/`check_crcflag`；**实测在 X3 上静默无输出**（因底层 mtd 路径失败）。
- `userfs/bin/mtd`：按 /proc/mtd 行 `strstr(line, name)` 找 mtd 号；n/offset 用 `atoi()`（必须十进制）；open `/dev/mtdN` O_RDWR|O_SYNC。
- **实测写保护**：`/dev/mtdN` char 设备以写方式 open 被内核拒绝（root 也 EACCES；mtd0/1/7/11 均如此；只读 open OK）。因此 `mtd` 工具与 blapi/tcci 的 bootflag 路径在 X3 上全部不可用（"reservearea" 也不在 /proc/mtd）。
- **实测可行闪写通路**：`/dev/mtdblockN` 以写方式 open 成功；`dd if=512B of=/dev/mtdblock1 conv=notrunc` 写入相同 512B 后 `/dev/mtd1ro` sha256 不变（28c910a5…）→ **mtdblock 写路径可用**（后续 KernelB=mtdblock7、RootfsB=mtdblock10、flag=mtdblock1/2 可走此路；需再做坏块/大写入验证）。
- 真实升级框架：`/fhrom/lib/libLedState.so`（SHA256 56ae02fa…；导出符号齐全）：
  - `write_image`(0x8980)→`bsp_write_handler`(0x84ec)→`fhdrv_kdrv_write_partition`（`libfhdrv_kdrv_board.so`）：按 image type 打开 `/dev/mtd3`(KernelA)/`/dev/mtd7`(KernelB)/`/dev/mtd12`、mtd6/10、mtd1/2 等，**O_RDWR** 后直接 `write()`；打开前先 `fhdrv_kdrv_flash_set(...)`（ioctl 0x40085318 到 /dev/fhdrv_kdrv_board）与 `fhdrv_kdrv_get_image_state`；`fhdrv_kdrv_open_partition` 里 `type 1`(kernel) 用 mtd3/mtd7/mtd12，`type 2`(rootfs) 推测 mtd6/mtd10/…，`type 5` 推测 mtd1/mtd2（flag），`type 10` 其它；`fhdrv_kdrv_flash_set_ioctl` 发 ioctl `0x40085318`（8 字节 {arg1,arg2}）；`fhdrv_kdrv_board.ko` 的 `fhdrv_board_ioctl`(2080B)+`fhdrv_kdrv_board_impl2.ko`（注册 flash_set hooks / `fhdrv_kdrv_get_partition`）实现。
  - 镜像格式线索：`libLedState.so` 里有 `check_image_head_handle`（g_head_info：`[0x49]` hardware ability、`[0x80]` onu type 串 "MTK_EN7562CT"、`[0xa4]` 标志位 `IS_ENC_IMAGE`/`IS_DIGITAL_SIGNATURE_IAMGE`/`abstract_count`）、`open_image`/`write_image`/`close_image`、`decrypt_file_open/write/close`（OpenSSL EVP）、`signature_flag`、`g_public_key`、`check_sw`/`check_dt`/`check_ot`/`check_hw`、`std_get/set_active_softwareimage`、`std_get/set_commit_softwareimage`、`std_valid_softwareimage`、`check_crc`、`run_upgrade_shell`；`upgrade_init`(0xec18)。**结论：官方升级包是 FiberHome 专用带签名/加密（可能）的容器，格式复杂；我们不做官方升级包，改走自写 B 槽 + flag。**
- `/proc/tc3162/gpon_bootflag`、`gpon_commitflag`：`cat` 会 **Segmentation fault**（vendor proc 读 bug，勿碰）；`/proc/driver/fhdrv_kdrv/bootflag` 正常：`kernel 0 / rootfs 0 / app 0`（当前 A 槽主镜像）；`activeflag` 同值。
- U-Boot 与用户态 bootflag 语义不一致：U-Boot `imgread` 取 `flagA[0]`（0=主镜像 root=/dev/mtdblock5，非0=第二镜像 root=/dev/mtdblock9，flagA CRC 坏则用 flagB），`fhbootflag set 0/1` 写**二进制 0/1**；用户态 blapi 期望 **ASCII '0'/'1'**。→ 切槽必须以 U-Boot 语义为准：直接写 mtd1/mtd2 16B（kernel/rootfs 标志字节 0/1 + CRC；当前 A 槽为 12×0 + `84 2a 39 90`；B 槽应为 flag[0]=flag[1]=1 + 重算 CRC；CRC 算法：init 0xffffffff、无 final xor、多项式 0x04C11DB7、结果按大端字节序存（等价 bswap32 后小端）——已用当前值验证）。
- 原厂 B 槽（KernelB/RootfsB，2023 构建）仍在 flash；可作为"仅写 flag 切到 B"的无损验证对象（是否启动、能否回切），待 x3-boot-re2 报告与审核后再决定是否操作。

### 9.2 待办/审核点
- mtdblock 写大分区（5MB/29MB）可行性与回读校验；坏块处理（ubinfo 显示 UBI 2 区 0 坏块；raw 分区待查）。
- U-Boot 对自定义 KernelB（HDR2+FIT）与 RootfsB（FIT 头+squashfs）的解析/加载/校验细节（x3-boot-re2）。
- 原厂 B 槽切换验证（先只改 flag，不动镜像）需在用户确认时间窗口进行，并保留完整备份与回切方法。

## 10. P1 收尾更新（2026-12-30 17:55，boot 报告完成）
- `reports/boot_format.md` 已完成：U-Boot `imgread`/`load_image`/`build_bootargs` 全流程（REA 反编译自建 ELF `/tmp/x3uboot.elf`）、HDR2/FIT/Rootfs FIT 字段与 CRC/sha1 公式、`tclinux_info` 十个数逐项验证、打包配方与风险分析。
- 关键修正（相对 `upgrade_format.md` §4.2 的"未完全解"）：`tclinux_info` = A 的 `[FIT总长, kernel偏移, kernel长度, rootfs数据偏移, rootfs数据长度]` + B 的五项；实测 A=`0x43e524,0x209c,0x43c112,0x1b78a8a` 对应 FIT total=0x43e524、kernel@1 data offset=0x209c/len=0x43c112、filesystem@1 data offset=0xcc/len=0x1b78a8a；B 同理（`0x438dac,0x209c,0x43699b,0xcc,0x19bec73`）。
- 工具：`tools/x3_image_pack.py`（解析/打包/flag）；自检：RootfsA/B 重打包与原厂逐字节一致；KernelA/B 重打包 CRC/sha1/lzma 自检通过。
- 风险结论：U-Boot 对选中槽镜像失败/内核挂死**无自动回退**（`;bootm` 仍执行→失败停命令行；无串口即卡住）；刷 B 槽前需先做"仅切 flag 到原厂 B 槽"验证/或备串口/或预验证（见 boot_format §7）。
- 下一步：独立审核 ×2 → 通过后按 `upgrade_format.md §6.3`（mtdblock 写 flag）先做原厂 B 槽切换验证；OpenWrt 主线移植按 `feasibility_mainline.md` §8 改动清单推进。

## 11. 独立审核与实测补证（2026-12-30 18:20–18:35）
- 两轮独立审核落盘：`reports/audit_1.md`（技术/镜像，独立复算 138 项）+ `reports/audit_2.md`（流程/安全/一致性，含真机只读抽查）。
- 结论：**P1 逆向事实/数值全部经独立复算成立**（flag/HDR2/FIT/tclinux_info/sha1/lzma/0x1b4 尾/重打包 Rootfs 逐字节一致）；**刷写门禁：有条件通过**——已按审核意见修正/补齐：
  1) **U-Boot 读字符串表**：`load_image` 从 `FIT/rootfs 基址 + off_dt_strings` 读 strings（`fdt_getprop("data")` 需要）；且 kernel FIT 末尾 0x800 读的是 **FIT trailer（hash@1/configurations）**，不是"无关键作用"；`boot_format.md` §2 已改。
  2) **方案 B 作废**：覆盖 0x2900000 FIT 头 → `rootfs FDT_MAGIC or IH_MAGIC check fail.`；本实现采用**方案 A**（0x2900000 合法 FIT 头 + data@0x29000cc；mtd9 只读、tmpfs overlay）；`feasibility_mainline.md`/`upgrade_format.md` 已加更正注记。
  3) **无自动回退已由反汇编确认**（imgread 选中槽失败只返回 -1，不切槽）；**两 flag 都坏 → 全 0 → bootflag=0 → 回 A 槽**（不是砖）；kexec/initramfs 预验证不可行（stock 内核 KEXEC/INITRD/WATCHDOG 均未开）。
  4) **容量**：rootfs data ≤ `0x1bffc8c`（含对齐；不是 0x1bfff34）；`x3_image_pack.py` 已加 5MiB/0x1c00000/0x1bffc8c/输入合法性/dtbs/squashfs/version 限制 + 回读解析自检 + squashfs bytes_used 裁剪。
  5) **刷写 runbook**：`reports/flash_plan.md`（方案 A；`tools/x3_flash.py`：preflight / write-test / stage1-flag（先写 flagB 不生效→重启仍 A）/ flash（镜像+flagB+flagA 提交）/ rollback / postcheck）。**读回一律用 `/dev/mtdXro`**；写前校验 A 槽 mtd3ro/mtd6ro sha；写后校验 mtd7ro/mtd10ro 整分区 sha。
  6) **受控写实测（只动 B 槽尾部未用块，A 不动）**：`x3_flash.py write-test` PASS —— mtdblock7 块 39、mtdblock10 块 223 写 0x00 → mtd7ro/mtd10ro sha 改变（`68cbe90c…`/`d4f0928d…`）→ 写回 0xFF → 恢复 stock sha（`c3aa8d8f…`/`4709c3f2…`）。证明 mtdblock O_RDWR 写入生效 + mtdXro 读回可见。
  7) DTS：`flagA/flagB` 改为**可写**（OpenWrt 内远程回 A）；MAC 按 `/fhdata/factory_conf` 补齐（eth0/lan1=f0:11:22:33:44:50，lan2..4=f0:11:22:33:44:61/52/53）；其余分区只读。
  8) 原始只读证据存 `reports/raw/`（cmdline/mtd/lspci/net/bootflag/cpuinfo/poweron/factory_mac/config/flags_ro，含时间）。
- 仍待：OpenWrt 构建/镜像打包 + 第二轮（镜像/刷写专项）独立审核 + 用户对"无串口/无自动回退"风险的书面确认。**设备仍保持原厂 A 槽，未切槽、未写 A 槽、未刷 OpenWrt。**


## 12. 最终构建、产物与审核闭环（2026-12-30 20:20）
### 12.1 构建与最终产物
- 源码树：`/tmp/x3-ref/openwrt`（OpenWrt 提交 `9b95be91` + 参考工程 `econet-42x6` overlay + X3 改动；全部改动已导出 `x3-owrt-port.patch`（早期 2026-12-30 快照，非现行全量补丁；现行全量见 `m6-kernel.patch`），见资料包 `02-…/x3-owrt-port.patch`）。
- 构建：`/tmp/x3_build.log`（第一轮，`BUILD_RC=0`，19:31）；加 wpad 后 `/tmp/x3_build3.log`（`BUILD3_RC=0`，19:54）；两者均成功。
- 最终 `Image`：12,634,080 B，sha `a7814940b247726e2441a00dbb8b208e39cc57187df67fb93a23618a00c2c212`（`KDIR/Image`；`_text`/entry=`0xc0088000`，`TEXT_OFFSET=0x88000`；**勿用** `linux-6.18.54/arch/arm/boot/Image`，它是 initramfs 变体 26,265,568 B）。
- 最终 DTB（M2）：`image-en7523-sr3101fa.dtb` **7,648 B**，sha `53e5131e1d95e786b4a2333ed98b23e70eafa0cd73ff4820cba1192f29bd05d8`（新增 `rootfs_data` @0x3000000+0x1500000；M1 dtb 7,576B `8bf2d220…`）。
- 最终 rootfs（M2：wpad + 烘入 wireless + LuCI/中文 + uhttpd/rpcd + admin 登录/首启追加 + flow offload 默认 + noscan）：**5,126,738 B，sha `30b0a1c91a608ce08903f68fd9b9590364e27ee9a759f8a15fa6477ac8314dda`**；squashfs xz、256K、bytes_used=文件长；141 包 == manifest 141 项；含 `/usr/sbin/wpad`、`/usr/sbin/uhttpd`、`/sbin/rpcd`、`/www/cgi-bin/luci`、`/www/luci-static`、3 个 zh-cn `.lmo`、`/etc/uci-defaults/99_x3_setup`（IP/口令/flow offload/admin 追加）、`/etc/hotplug.d/net/30-x3-flowtable`；WiFi 配置（`X3`/`X3_5G`、psk2、key `change-me-wifi`、MAC `f0:11:22:33:44:60`/`:38`、ch9/HE40+`noscan=1`+ch153/HE80）烘入 `/etc/config/wireless`。
- 最终 `out/`（M2）：`KernelB.bin` sha `546c2832…`、`KernelB.pad` sha **`45b80f8803519701e4423d6674461749cf29e95ce5db5a4609aeca98c4f6c1a0`**；`RootfsB.bin` sha `e227dd4e…`、`RootfsB.pad` sha **`4eb1af1553e9e61b437698b7c17b3a447086406044c233dc21cff870b52aa02c`**；`flag-B.bin` sha `c5f38437…`、`flag-A.bin` sha `250e4347…`；B tclinux_info = `0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52`；HDR2 total `0x39f2fc`/CRC `0xecc1eb5f`/klen `0x39cf3b`/rlen `0x4e3a52`；FIT total `0x39f1fc`/kernel@1 data@`0x1f4c`；rootfs total `0x4e3dc6`、off_strings `0x4e3bc4`、data@`0xcc` len `0x4e3a52`；`rootfs_data` @0x3000000..0x4500000（21MB，rw，JFFS2 持久 overlay；OpenWrt 视图 mtd11=rootfs_data、mtd12=config）。
- `x3_verify_out.py` PASS（模拟 U-Boot 读 0x800+strings、data@0xcc、sha1/lzma/load/entry/容量/flag）；`out/build/SHA256SUMS.txt`（7 项）与 `out/SHA256SUMS.txt`（6 项）校验通过。
### 12.2 审核闭环
- 第 1 轮：`audit_1.md`（技术/数值，M1–M10 全部处理；M9 辅助解析器不改、主用 pack/verify_out）、`audit_2.md`（流程/安全，P0#1–#5 全关）。
- 第 2 轮：`audit_3.md`（移植/DTS/构建/脚本；P0-A/B/C、P1 全关）。
- 第 3 轮：`audit_4.md` + addendum/2/3/4/5/6（产物 91/91×3、LuCI 95/95、M2 addendum5/6；P1/P2 全修）；`audit_5.md` + addendum/2/3/4/5（F1–F7、G1–G6、LuCI B1–B6、M2 addendum4/5；**stockB=GO、flash=GO**）。
- M3：`audit_m3_kernel.md`（P0 TEXT_OFFSET→修→复核；独立重打包 6/6；rootfs/FIT/DTB/mt76/日志 PASS；**GO** 00:33）+ `audit_m3_kernel_addendum.md`（M3b WiFi 修复/root-in-jail/guard/确定性/live 证据；**GO** 01:33）；`audit_4_addendum7.md`（M3a PASS/GO 00:46）+ `audit_4_addendum8.md`（M3b PASS/GO 01:31）；`audit_5_addendum6.md`（M3a 镜像 PASS/GO；P1-A/P2-B postcheck 修复）+ `audit_5_addendum7.md`（M3b GO；首启 33/33 独立复核 01:46）。
- 结论：**镜像/产物层 PASS；刷写/回退主路径无阻塞缺陷；已按用户授权执行上机**（见 §12.3）。
### 12.3 上机与结果
- 执行顺序：`preflight` → `write-test`（已 PASS）→ `stage1-flag --reboot`（flagB=B，重启仍 A）→ `stockB --reboot`（仅切原厂 B 验证）→ `postcheck --mode stock` → `rollback --reboot`（回 A，mtd1ro/2ro=`28c910a5…`）→ `flash --reboot`（写 KernelB/RootfsB + flagB + flagA 提交）→ `postcheck --mode openwrt`（显式；TCP22/SSH；`ip addr`/`ifconfig` 看 br-lan 192.168.1.13）。
- **执行结果（2026-12-30 20:16–20:47，全部成功）**：`stage1-flag`（重启仍 A）→`stockB`（原厂 B 2023 启动成功：root=/dev/mtdblock9、bootflag=1、bootflag proc=1/1/0）→`rollback`（回 A）→`flash`（旧 wpad 镜像）→`postcheck --mode openwrt` **8/8 PASS**→WiFi 实测（`X3`/`X3_5G`/`change-me-wifi` 客户端关联成功）→`rollback --reboot`（**OpenWrt 内 SSH 回退 A 实测成功**）→`flash`（WiFi 烘入新镜像）→`postcheck` 8/8→**二次重启再验 8/8**、`/etc/config/wireless` sha 不变、客户端自动重连。**A 槽镜像全程未写**（mtd3ro/mtd6ro 每次校验 stock）。**M2 镜像（LuCI/中文+持久 overlay+flow offload 配置+noscan+admin）已于 22:16 刷入 B 槽**；首启 16/16、二次重启 16/16、持久化/40MHz/Web/flowtable 实测通过（`flash_exec_log.md §6`）。详细日志：`reports/flash_exec_log.md`。
- **已知事项（截至 22:2x）**：M1 时期 `/etc` 为 tmpfs overlay；**M2 起持久 JFFS2 overlay（`rootfs_data` @0x3000000..0x4500000；重刷 RootfsB.pad 会清空 overlay；rollback 不清）**；2.4G M1 因邻频 OBSS 回退 20MHz，M2 加 `noscan=1` 待实测（5G 80MHz 正常）；M2 flow offload 配置就绪（flowtable 条目应存在），但 AP/桥接模式无 forward→0 flow；硬件 PPE offload 只在路由/NAT 模式**才可能**生效（驱动链 DSA TC_SETUP_FT→conduit eth0→airoha_ppe DSA-aware 存在；M2 未实测；AP 口 hw offload 需 WED=active，属 M3）；**M3b（fork 6.18.64：WED/NPU/TSO/LRO/thermal/cpufreq/iperf3 + OpenNPU v8 + WiFi AP 修复）已 01:41 上机（clean 首启 33/33、二次重启 33/33；WiFi 2.4G 40MHz/5G 80MHz、客户端关联、NPU RX 活跃、flowtable AP+sta flags offload、iperf3 941/751–827Mbps；M3a 00:50 上机 WiFi 失败→修复；M2 备份 `out-m2-20261230/`；M3a 备份 `m3-work/out-m3a-20261231/`）**；原厂 `/fhconf` 当前内容已另备份（`x3-owrt/backup_fhconf_fhdata_20261230.tar.gz`，87 文件）；原厂 mtd11 备份为 12-30 旧值；整片备份缺尾部 16MB（0x7000000..0x8000000，含 BMT/保留）。

### 12.4 M3c（WiFi 性能修复，2026-12-31 11:05 rebuild #2）
- **根因**：① AP/桥接模式 mt7915e NPU RX offload（`npu_rx=1`）把 WiFi 上行压到 ~26–31Mbps（多设备/本地/直连一致）；`npu_rx=0` 后 316–458；② 通用默认 EEPROM：无功放表/3 链（平坦 ~21.5dBm 表；原厂 4K：2.4G 34=17dBm、5G ch36 表 28–37/最高 37=18.5dBm、ch149 曾 36–46；**5G 2→3 链** WIFI_CONF 0x52→0x5b；信号 -60→-33）；单独换不修上行；③ 下行 ~465–555（典型 477–536，上限 555） 为 AP 模式 CPU 发送上限（CPU1 ~92%；原厂 ~900 靠厂商 `mt_whnat` L2 桥接；WED/PPE 仅路由；**用户要求不切路由模式**）；④ 5G ch36 HE160（DFS CAC 60s；冷启动 5G AP ~100–115s；无 OBSS 153→149；平板 2401Mbps HE160；iPhone 未在 160MHz 下复测）。
- **产物**：`KernelB.bin 4,419,672 278cc2f7…`/`pad 8a50f533…`；`RootfsB.bin 5,728,830 5177983c…`/`pad cf281bfd…`；`root.squashfs 5,727,946 e7a19493…`（`SOURCE_DATE_EPOCH=1798686300`）；`tclinux_info B [0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ca]`；RootfsB total 0x576a3e/off_strings 0x57683c/data 0x5766ca；余量 rootfs 1,611,882 / KernelB 823,208；KernelB 与 M3b 仅差 rlen 3 字节（0x54..0x56）；M3b 备份 `out-m3b-20261231/`；`m3-work/m3c-rootfs` + `m3-work/m3c/`。
- **变更（6 文件）**：原厂 4K EEPROM、补丁 `mt7915e.ko`（`npu_rx` 默认 0、0444 仅加载时；1,140,796B sha `acf62b82…` 未 strip）、`modules.conf`/`90-x3-wed`=`wed_enable=1 npu_rx=0`、`wireless` ch36 HE160、新 `authorized_keys`（`x3-owrt/keys/` 备份私钥；root 口令不变）；权限与 M3b 一致（修过 fnOS <vol1> `cp -a` 丢权限 0700 的 P0）。
- **审核**：`audit_m3c_image.md`（轮1 NO-GO P0 权限 → 修 → 轮2 GO）、`audit_m3c_flash.md`（GO-with-notes → 回退文档/参数断言修复 → 轮2 GO）、`audit_m3c_wifi.md`（GO-with-notes → 口径/归属/EEPROM 叙述修正 → 轮2 GO）；**轮2 三审 GO → 2026-12-31 11:09 刷入 B 槽；clean 首启 33/33、二次重启 33/33；刷后平板经主机 572.9–597.0/258.6–321.7Mbps**；结果见 `flash_exec_log.md §9`、`M3_acceptance.md §14`。
- **限制**：AP 模式下行 ~465–555（典型 477–536，上限 555）（vs 原厂 ~900；不切路由）；上行本地 316–458/互联网受 ISP 200；5G 160MHz 冷启动 5G AP ~100–115s（DFS CAC 60s）；iPhone 160MHz 行为未验证；M2 无 NPU RX、未同条件复测；无同客户端同条件 before/after；修后 iPhone/2.4G/App 未复测；路由/NAT PPE/WED 未实测；UART 20MHz 未测；STA 不可用；hostapd root-in-jail；`wed=0+npu_rx=1` 未测；模块未 strip；主机 02:44 重启后 `/tmp/x3-ref`/dl 缓存丢失（完整 OpenWrt 重编需重下 luci-src/tarball；rootfs-only 重打包已验证）。

### 12.5 M3d（MaoFan 主题 + tc/内核 tc 模块；2026-12-31 13:58 重打包、14:0x 刷入）
- **动机**：用户要求主题换 **MaoFan（猫点饭）**；并继续追原厂 AP 模式 ~900Mbps 下行（"不要省时间，所有测试都做，小问题也不要放过"）。
- **变更（相对 M3c）**：① 内核 tc 配置（`target/linux/airoha/config-6.18`：`NET_CLS_ACT=y`/`NET_SCH_INGRESS=m`/`NET_CLS_FLOWER=m`/`NET_ACT_MIRRED=m`）→ `Image 14,778,880B sha 31bd3ec6…`（+64B）；`dtb` 未变 `6640028f…`；模块 `act_mirred/cls_flower/sch_ingress.ko`（strip 后 14,184/54,140/11,776B）。② `tc`（iproute2 6.1.0 手工交叉编译，309,700B sha `a2fc99a1…`，`tc -V` 正常）。③ MaoFan v1.3.6（三件套 + `maofan-stun` armv7；41 文件；`/etc/config/luci` mediaurlbase=/luci-static/maofan + themes.Maofan；`/etc/config/maofan interval=5`；collector 启用）。④ `x3-l2offload` 守护（L2 桥接 offload 试验）**未发布**（见下）。权限 1286×755/2×644/1×600；无测试残留。
- **产物**：`KernelB.bin 4,443,240 526a1638…`/`pad 8ed42ddb…`；`RootfsB.bin 6,068,710 8dea8529…`/`pad 99ae87f2…`；`root.squashfs 6,067,826 c329f64a…`；`tclinux_info B [0x43cb68,0x6d5c,0x435a97,0xcc,0x5c9672]`；RootfsB total 0x5c99e6/off_strings 0x5c97e4/data 0x5c9672；余量 KernelB 799,640（<0x4E0000 668,568）/rootfs 1,273,026；`x3_verify_out.py` PASS；M3c 备份 `out-m3c-20261231/`；`m3-work/m3d-rootfs`+`m3-work/m3d/`；`patches-m3d/`。
- **实测（iperf3 3.22.2，平板小米 Pad 6S，AP 桥接，`wed=1,npu_rx=0`，5G ch36 HE160）**：经主机 **下行 499–637（典型 500–550）/ 上行 485–596**；2.4G（HE40 573Mbps）**241/287**；X3 本机 X3→平板 599–612 / 平板→X3 664–705。**浏览器 256/48MB 法会低估上传**（345–381 vs iperf3 581–590）→ M3c 的 572.9–597.0/258.6–321.7 为浏览器口径。
- **900 追因（三条路都试了）**：① 路由模式临时对照（lan4=WAN / br-lan 192.168.2.1 NAT）：下行 510–533 / 上行 581–590；`flow_offloading_hw` 1/0 吞吐相同、CPU 仍 ~90% → 无增益；② tc flower L2 桥接 offload：规则 `in_hw in_hw_count 1`、驱动 `flows` 见 `BND L2B`，但 LAN→WiFi 实测 393–512 vs 基线 441–580（无增益）、`ppe/entries` 无硬件 L2 命中（EN7523 L2 流需 CPU UNHIT 路径 commit，未形成有效硬件转发）→ 无效；③ 结论：**AP 模式下行 ~500–640 为开源 mt76（AP TX 走 CPU，单核瓶颈）当前上限；原厂 ~900 依赖闭源 `mt_whnat` L2 桥接 offload；900 未达成**（如实）。
- **MaoFan 验证**：`/` 200、`/luci-static/maofan/cascade.css` 47,630B、`ubus call maofan snapshot` JSON 正常、collector 运行、`interval=5`；collector 空闲 +5–8% CPU（A/B），吞吐无系统差异；仪表盘视觉/交互未经人眼验证。
- **审核/记录**：`audit_m3d_image.md`（GO）、`audit_m3d_flash.md`（GO）、`audit_m3d_wifi.md`（GO-with-notes：P1=900 未达成口径）；`flash_exec_log.md §10`、`M3_acceptance.md §15`、`benchmark.md §9`；`reports/raw/m3d_*`；`patches-m3d/README.md`。
- **未复测**：iPhone/联通 App；MaoFan 仪表盘人眼观感；`wed=0` 组合。

### 12.6 M3e（组网 + EN7523 RX 合并 + L2 绑定修复；2026-12-31 16:17:50 重打包、16:2x 刷入；**成功**）
- **背景**：用户要求"完美移植 + 组网功能 + 小问题全修 + 多轮审核"。先做 4 路并行分析（见 `reports/whnat_vendor_analysis.md`、`wed_tx_analysis.md`、`ap_cpu_profile.md`、`zuwang_plan.md`）：原厂 900 = 闭源 `mt_whnat.ko` + 编进原厂内核的 `mt7916_ap`（`mt_wlan_hook_register`/`ra_sw_nat_hook_tx`/`wed_token_buf_*`/`whnat_wlan_tx`）；fork 缺 mt7915 whnat_tx 且 EN7523 的 L2/L4 硬件 offload 实际不命中（硬件 miss 槽不稳定、hash 配置未验证）→ 900 仍未达成；CPU 侧 AP 路径瓶颈在单核（RPS 把 eth0 RX 绑 CPU1；`packet_steering=1`），跑 WED 卸载的 UDP 能到 691–697Mbps 但 TCP 仍 480–533。
- **M3e 内容**：M3d + 组网（`wpad` 双实例 hostapd+wpa_supplicant root-in-ujail；`/usr/sbin/x3-mode`：`router|ap|confirm|wwan|wwan-off|status|mode`，5 分钟自动回退；`wireless` 加 `ieee80211k`+`bss_transition`+ 默认关闭 `guest_radio0/1`(isolate)；`ap.uc` isolate→ap_isolate（冗余））+ 内核（EN7523 RX 合并 16 帧/80µs；L2 绑定两处修复；1 条限速 `x3l2dbg` 打印）。
- **审核**：round-1 三份均要求修改（image：D1 pack 漂移/D2 isolate 误报等；zuwang：F1 `/usr/sbin/wifi` 错路径、F2 `ieee80211v` 非 schema 键、F3 备份陈旧、F4 wwan 边界、F5/F6；flash：F1 重打包、F2 usage、postcheck 增项）→ 全部修复（含 D-R2-1 wwan 路由优先级）→ round-2 `audit_m3e_image_r2.md` **GO**、`audit_m3e_zuwang_r2.md` **GO**、`audit_m3e_flash_r2.md` **GO**。
- **刷写**：M3d → `rollback`（stock A 在 **192.168.1.14**，用 `/tmp/x3f14` 补丁副本）→ `flash --outdir m3-work/m3e/pack`（mtd7ro `71409a4f…`、mtd10ro `fcadef48…`、flag `40e51ca7…` 读回 OK、A 槽 intact）→ 等 165s → `postcheck --tclinux 0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba` **41/41 PASS**。
- **实测**：irq36 空闲 51/s、iperf3 -R 时 2,874–2,968/s（M3d 6.8–11.1k/s）；AP 桥接吞吐 下 404–570 / 上 593–622（无回归，方差大）；访客启用→4 BSS（2.4G `02:0c:43…`/5G `02:0c:43…`）、平板连 `X3-Guest` 192.168.1.246 ping 通；STA `wwan X3` 关联光猫 2.4G、wwan DHCP 192.168.1.70、默认路由仍 br-lan、ping 1ms；`x3-mode router --wan-admin`：192.168.2.1/192.168.1.13、DHCP、NAT 275Mbps（2.4G）、`confirm`、`ap` 恢复；不 confirm → 5 分钟自动回退 AP（16:44 验证）；`/root` 清理为空；二次重启 postcheck 41/41。
- **产物**：`KernelB.bin 4,539,500（HDR2 0x45446c；FIT 0x45436c）970cf0e2…`/`pad 71409a4f…`；`root.squashfs 6,071,226 44cde55b…`；`RootfsB.bin 6,072,110（FIT 0x5ca72e）c6818b02…`/`pad fcadef48…`；five `0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba`；M3d 快照 `out-m3d-20261231/`。
- **未验证/限制**：见 `M3_acceptance.md §16`（visitor 隔离仅配置级、k/v 仅配置级、5G STA 信号弱失败、访客同子网同 PSK、双 NAT、无 r/EasyMesh、900 未达成）。

### 12.7 第二轮 900 追因（m3f/m3g 实验内核；2026-12-31 16:56–17:47；未发布，设备已恢复 M3e）
- 写 `x3reg.ko` 运行时读写 FE 寄存器；m3f（tc IPv4 `data.eth` 修复 + `ppe/x3test` 软件哈希槽旋钮 + 调试打印）、m3g（+每帧 `x3rx` hash/reason/len）。详见 `reports/offload_experiments_m3f_m3g.md`、`reports/ppe_hash_re.md §2`、`reports/ap_l2_offload_design.md`、`reports/mt7915_whnat_tx_design.md`。
- 结果：LAN→CPU 帧恒 `reason=0x0d`、`hash` 20885/16773（稳定）；**IPv4 5T 正确类型条目**提交到上报槽/软件哈希槽均不命中；L2B 取值矩阵、TB_HASH_CFG/TB_CFG 矩阵、FE 窗口(0xf20/0xf1c)写条目、HASH_SEED/GLO_CFG bit6 均不命中 → 900 未达成；根因收敛为"硬件查表槽/表访问/条目有效性"与驱动假设不符。顺带发现 tc-flower IPv4 在 EN7523 必 `-EINVAL`（`data.eth` 未填）并给出 2 行补丁（`patches-m3d/experiments/`，未入 M3e）。
- 设备已重刷回 **M3e**（postcheck 41/41）；实验内核/工具/脚本在 `patches-m3d/experiments/`；内核树恢复 M3e 状态。

### 12.8 第三轮 900 追因（19:45–20:35；m3h 测试内核；未发布，设备已恢复 M3e）
- `ppe_hash_re.md §3`：unicorn 仿真原厂 `FoeHashFun`（HIR=12）→ L2 MAC 对 V=0x4f56/0x54d4 → sw 4438/5844；IPv4 5T（dport 55994）V=0x457a/0x741e；RX hash 与 FoeHashFun 不一致。
- 实测：FE 窗口(0xf20/0xf1c)写 L2B 条目到 V 候选（7 个）→ 全不命中；`x3off` 旋钮（m3h）off=±1/−2 → 全不命中；`x3poke`（物理写 shadow）因 ioremap RAM 告警不可用。→ 900 仍未达成；设备已重刷回 M3e（41/41）。

### 12.9 性能核查（20:46–21:40）：4×4 问题 / 两核利用 / 调优扫尾
- **5G 为 2×2 MT7916（非 4×4）**：PCI 0x14c3:0x7906、mt7916 固件、`iw phy` Available Antennas 0x3、3/4 streams not supported、mt76 `nss_max=2`；实测 2401.9Mbps=2SS×160MHz×MCS11 HE-NSS2。
- 两核实测：CPU0 53%/CPU1 98%（单核瓶颈）；RPS eth0 rx=CPU1；m3i（流哈希 `skb_get_hash`）未分流、无增益（回退）；GRO/defer、governor、flowtable 关无增益。详见 `reports/perf_optimization_notes.md`。设备回 M3e（41/41）。


### 12.10 900 第四轮：原厂 FOE 现场（2026-12-31 21:17–23:45）
- stock A 槽可 telnet root、`/dev/mem`+`devmem` 可读；iperf3 -R **897/932Mbps**。
- **stock FOE 表 = 64B/条、IPv4 5T**（非 L2 bridge；fork 的 80B 假设错）；条目在 [0x97A00000, 0x97A08000)（512 槽，TB_BASE=0x97B00000）；样例：`ib1=0x300000D4`（state3/TTL0）、`ib2=0x000B2261`（PORT_AG=0x59）、`data=0x0F3F3800`（SHAPER 0x3F/ACTDP 0x0F/CH7）、`etype=0x0101`；上行反向条目 `ib2=0x00FFE224/data=0x193F2000/etype=0x8410`。
- stock 寄存器：TB_CFG=0xEF403FB4（bit3=0→64B 模式；fork 置 bit3 导致硬件清 bit24 报 “wrote 7 read 6”）、FLOW_CFG=0x06BBF7C0、L2B=0x001B077F（MC_EN=1/NO_IP_EN=0）、L2B_ETYPE=0x3F003F1B、TB_USED=0x1C~0x109。
- fork 按 stock 对齐（m3j/m3k）并**全表刷条目**（m3n/m3o：`x3spray`+`x3eg`）仍 FOE_UNHIT → 排除 hash 槽与条目字段；疑点：TB_BASE 语义/表位置、lookup 额外条件。详见 `reports/stock_foe_dump_analysis.md`、`offload_experiments_m3f_m3g.md §10`。

## 13. 900 的根因（2027-01-01 定位并修复：M3f）—— PPE ethertype 走查表 + ht0 槽 + NPU 64B
**根因（三条叠加）**
1. **PPE ethertype 走查表 `0xED0..0xEEC` 从未编程**（fork 只写了使能位 `0xE8C=0x3F003F1B`）。原厂 `hw_nat` `ppe_set_ether_type`（`0xC7C4`）成对写 `0xE8C` 使能位 + `0xED0+4*(i/2)` 的 u16 表：槽 0:0x8100, 1:0x88A8, 3:**0x0800**, 4:0x86DD, 8:0xC021, 9:0x8863, 10:0x8021, 11:0xC223, 12:0xC057, 13:0xC023（8..13 带 outer 位），即 `0xED0=0x88A88100, 0xED4=0x08000000, 0xED8=0x000086DD, 0xEDC=0, 0xEE0=0x8863C021, 0xEE4=0xC2238021, 0xEE8=0xC023C057, 0xEEC=0`；使能位逐位 = 0x3F003F1B（= stock 读回）。**PPE 必须先"走过" ethertype 才能到达 IP 头；无 0x0800 槽 → 不做 IPv4 5T 查表** → 落到 L2B 哈希 → 所以 RX desc 的 hash 恒在 0x4000..0x7FFF、与 dport 无关（旧观测 20885/0x4185/0x45c1…，ARP 也有 hash），且 FOE_UNHIT（0x0d）。OpenNPU `src/services/ppe.c:267` 明说："Without at least the IPv4 slot the PPE cannot reach an IP header"。
2. **槽公式**：原厂 IPv4 5T 条目均在 **SRAM 表**（hash 0..0x1FC，FE 窗口 index=hash；64B/条）；`V = 4*fold7(0x34567812 ^ ports_word ^ dst_ip ^ src_ip)`（ports=(sport<<16)|dport；`fold7=(r8&0x7f)^((r8>>7)&0x7f)^((r8>>14)&0x7f)^((r8>>21)&0x7f)^(r8>>28)`，4 槽桶 V..V+3）；**原厂 dump 24/24 活动 IPv4 5T 条目复算一致**（`reports/stock_table_slots_re.md`）。RX 报的 hash **不是**命中槽（修好 ethertype 后是 0x45c1 等，仍 ≠ V）→ fork 用 `sw_idx=V` 提交（FE 窗口 index=V + shadow `foe+V*64`）。
3. **NPU 64B bug**：`airoha_npu_foe_commit_entry()` 仅接受 80B（否则 `-EINVAL`），旧 `foe_commit_entry()` 只在 `-EOPNOTSUPP/-ENODEV` 回退 FE 窗口 → NPU 在线时 64B 条目 SRAM 提交永远失败。另 `FLOW_CFG` 的 IP6_6RD 位被 hw_init 末尾误清（0x06BBF7C0→0x06BBF3C0）。
**修复（M3f）**：补 ethertype 表 + `L2B=0x001B077F`/`L2B_ETYPE=0x3F003F1B`（stock）；64B 条目（`PPE_ENTRY_SIZE=64`、`TB_CFG=0xEF403FB4`、`TB_BASE=foe+0x4000*64`、sw=hash 2MB shadow）；7523 待绑定 IPv4 5T 流按 ht0 的 V 提交（4 槽探测、TTL=0）；NPU 提交条件加 `PPE_ENTRY_SIZE==80`；7523 不清 FLOW_CFG 的 IP6_6RD；tc IPv4 `data.eth` 修复保留。
**验证**：稳态约 **938–942 Mbps**（三轮末 3 窗：942/941/942、941/940/941、942/942/938；原厂 897–932）；irq36 1400–2282/s；`flows`=BND IPv4 5T at V。详见 `reports/M3_acceptance.md §19`、`benchmark.md §11`、`hit_condition_re.md`（Round 2/3）、`offload_experiments_m3f_m3g.md §12–§13`。

## 14. 控制台数据（NAT / 公网 IPv4 / IPv6 / 设备名）—— 2027-01-01
- **maofan-stun（MaoFan 的 NAT 探测二进制，70,180B）是 VFPv3/NEON 编译**（objdump：227 条 VFP/NEON 指令，Tag_FP_arch VFPv3、NEONv1；软浮点 ABI 但含 VFP 指令）；X3 的 CPU/内核**无 VFP**：原 `CONFIG_VFP` 未设；开 `CONFIG_VFP/VFPv3/NEON` 重建内核后仍 `VFP support v0.3: not present`（`fmrx(FPSID)` undef；vfp_init 在 `VFP_arch!=0` 时打印）→ 运行即 SIGILL → stun.uc 报 "STUN 探测进程无输出" → NAT=unknown、public_ip 空 → 「上游 NAT=无法完整判定」「公网 IPv4=—」。
- **修复**：`ucode-mod-socket`（`socket.so` 由 ucode 2026.12.13 `lib/socket.c` 软浮点编译，`-shared -fPIC -O2 -D_GNU_SOURCE`，无 VFP；NEEDED=libc/libgcc_s）放入 `/usr/lib/ucode/socket.so` → stun.uc 的 **ucode-stun 回退**（纯 ucode RFC5780）→ `type=full-cone`（NAT1·全锥形）、`public_ip=203.0.113.103`、`public_port=57676`。
- **IPv6**：上游 RA 有 GUA 前缀（`2001:db8:1:2::/64`）；X3 旁路由 `forwarding=1` → `accept_ra=0` → 无 GUA（只有 ULA）；`/etc/sysctl.d/80-x3-ipv6.conf: net.ipv6.conf.br-lan.accept_ra=2` → br-lan 得 GUA `2001:db8:1:2:f211:22ff:fe33:4450/64`。
- **设备名**：旁路由 DHCP 在光猫 → X3 无租约/无 hostname → 列表只显 MAC；主题支持「编辑名称、接入方式与图标」（`device_save`）；路由模式（X3 做 DHCP）下有 hostname。


## 15. 第一轮全面审核（2027-01-01 04:0x–04:4x）与 M3i 修复 —— 要点
- **五个独立审核**：`reports/audit_m3h_image.md`（镜像本体 GO；文档/记录 5×P1/11×P2/13×P3）、`audit_m3h_code.md`（P0×1/P1×4/P2×9/P3×7）、`audit_m3h_docs.md`（P1×6/P2×8/P3×6）、`audit_m3h_runtime.md`、`audit_m3h_gaps.md`（P0×1/P1×6/P2×10/P3×8）；汇总 `audit_m3h_round1_summary.md`。
- **P0（M3f 回归）：debugfs 越界 panic**：`struct airoha_foe_entry` 80B vs `PPE_ENTRY_SIZE` 64B；`read_entry_locked` memcpy(80) 自 64B 槽；`bind/entries/raw` 全表遍历到 0x7fff 时越过 shadow 末尾 0x84000000 进入 nomap `npu-binary@84000000` → 持 spinlock data abort → panic_on_oops → 3s 重启。M3e 安全（80=80）；m3k–m3o 同因。**修复（M3i）**：read 改 memset+memcpy(64)；debugfs 跳过 0x7fff 与 0x200..0x3fff。
- **P1**：① IPv6/3T/DSLITE 条目 76B > 64B 槽 → 不可 offload（原厂 64B 表有 IPv6 条目；IPv6 哈希未 RE）→ 代码护栏 + 声明“仅 IPv4 5T offload，IPv6/3T/L2 走 CPU”；② 7523 绑定流老化（BND→UNB→INV）后不重绑（旧路径只查 pending_flows）→ M3i 增加按 5 元组找回 + 恢复 BIND + 重提交（实测重绑 933Mbps 稳态 941）；③ 900 边界：需手工 tc-flower **含 src_mac/dst_mac**（非 v1 `data.eth` 校验；缺 MAC → EINVAL）、逐连接、只 IPv4 下行；fw4 flow_offloading/hw=1 且 flowtable 已配置，但 **AP 桥接不进 inet forward flowtable**（NF_CONNTRACK_BRIDGE 未设）→ AP 模式结构性不能自动 offload；**路由模式 IPv4 NAT 可能自动 offload（M3f 后；未实测）**；④ `PPE_ENTRY_SIZE` 全局 64 破坏同树其它 SoC → 改 `PPE_ENTRY_SIZE_SOC(eth)`（EN7523=64，其余=80）。
- **P2/P3 修复**：ht0 槽探测（同流复用→空闲→UNBIND→满桶不覆盖）；`regs` 加 L2B/L2B_ETYPE/ETBL0..7（**运行时证实 etbl=stock**）；清 `x3l2dbg`；消除 SRAM-mismatch 噪声；GLO_CFG EN 最后置；TB_BASE 注释；删 maofan-stun；strip socket.so；iface hotplug 兜底；文档数字/口径更正（三轮末 3 窗、404–570、HDR2 rootfs_len 2B、hotplug 非 S11、out/=M3i）。
- **审核更正**：gaps 的“802.11k 未下发”不成立（hostapd conf 有 rrm_neighbor_report/rrm_beacon_report + bss_transition）；code 的“DSA slave 无 ndo_setup_tc”已自行更正（nft flowtable 经 conduit 可达）。
- **未做/后续**：路由模式自动 offload 实测（15 分钟）；AP 自动 offload 需内核自动学习（仿 stock hw_nat）；IPv6 offload 需 RE IPv6 哈希/64B IPv6 布局；GitHub push（缺凭据；已推送历史含可还原 MAC 字符串，需带凭据 force-push）。

## 16. 互联网自动 offload（M3j，2027-01-01）：`x3-offloadd` + 门控

- **问题**：AP 桥接下互联网流没有 tc/nft 规则 → 不能 offload → 全走 CPU（`M3i` 只解决本地 900）。原厂 `hw_nat` 自动学习 → 原厂互联网也 900。
- **解法**：`x3-offloadd`（ucode，rootfs `/usr/sbin/x3-offloadd`）：AF_PACKET 嗅探 eth0 下行 → IPv4 TCP 5 元组 → 同 STA ≥2 条 bulk 流（≥256KB）才装 tc-flower 规则（pref 200–247，`src_mac/dst_mac+5T+skip_sw+mirred redirect` 到 AP 口）→ 驱动绑 ht0 槽 FOE；TTL 60s 轮换、STA 离线/低于门控/退出清理；`/etc/init.d/x3-offloadd`（S96，procd）。
- **实测**（平板 5G160 2401Mbps，BFSU 源必用 IPv4）：单流（无其它 bulk 流→门控 0 规则）v1 8–351/236、v6 111–384/262；2/4/8 流 curl 平均 565/761/796（v1）；v6 8 流逐秒 214 789 858 935 953 1000 943 947 941 1008 936 958/平均 797；2 流长流 50s 1000–1200；CPU 基线 8 流 482；上行 174–180；本地单流（仅手工 pref 1）715–812；**IPv6 不 offload**（124–133/306–338）。
- **限制**：单流互联网流被硬件接管会坍缩（未定位；已排除槽/字段/ACK/WiFi 计数/校验；原厂对照=双向条目+出口字段 PORT_AG 0x59/ACTDP 0x0F/SHAPER 0x3F）→ 门控规避；仅 IPv4 TCP 下行；UDP/IPv6 未 offload。
- **产物**：`out/`=M3j：KernelB `5875ea72…`/pad `a311ce09…`、RootfsB `22ec9fec…`/pad `3f5c1646…`、root.squashfs `54126011…`、five `[0x454560,0x6d5c,0x44d48f,0xcc,0x5c572a]`；`out-m3i-20270101/`=M3i 快照。详见 `reports/M3_acceptance.md §22`、`flash_exec_log.md §15`。


## 17. M3k：C 版 `x3-offloadd`、UDP(QUIC) offload、对账自愈

- **C 守护**（`patches/rootfs/x3-offloadd.c` → `/usr/sbin/x3-offloadd` 78,632B `5945c881…`）：替换 ucode 版（`patches/rootfs/x3-offloadd.uc` 保留为参考）。AF_PACKET(SO_RCVBUFFORCE 8MB)+MSG_DONTWAIT 批量 drain；tick 200ms；IPv4 TCP/UDP 5 元组；TCP 门控 ≥2 条「bulk 且 20s 内有 CPU 帧」流；UDP `MIN_UDP=1`（单流可卸）；规则 pref 200–247：`tc filter … flower … ip_proto tcp|udp … action mirred egress redirect dev <ap>`；TTL 60s；STA 离线/漫游/退出清理；失败重试/evict/MAX_FLOWS 2048/短流 60s GC；`reconcile` 60s 对账自愈；`tc` fork+execv（无 shell）；`CLOCK_MONOTONIC`。
- **驱动/硬件**：UDP 5T 走 tc flower `ip_proto udp` → `AIROHA_FOE_IB1_BIND_UDP` 条目（`ib1` 含 UDP 位，`ch=7`）→ 实测 `ppe/flows` BND，本地 UDP 800M offered → 747 Mbps / 丢 6.6%（CPU 路径 605/13%）。
- **实测**：本地单流 CPU 路径 260→404（+55%）；本地 4 流 710→905（+27%）；互联网 8 流 751→869（+16%）；UDP 单流 605→675–747；重启×3/kill -9/wifi reload/STA churn/对账自愈/soak 25min 全过。
- **限制**：单流互联网 TCP HW 坍缩未解（门控）；IPv6 不 offload；UDP 仅本地实测。
- **版本说明**：§23.2/§23.3 的 bench/soak/故障/重启测于 **M3k 首版**（daemon `5ce45a74…`、five `0x5cc8be`）；独立审核修复后重建终版（`5945c881…`、five `0x5cc9fa`，16:1x 重刷）并补做终版验证（`raw/m3k_stability.txt §6`）。
- 详见 `reports/M3_acceptance.md §23`、`reports/raw/m3k_bench.txt`、`reports/audit_m3k_round1.md`、`patches-m3d/README.md §12`。

## 18. M3l：单流守卫 / IPv4 优先开关 / 2.4G 延迟 / 压力与文档交付

- **守护 v3**（`patches/rootfs/x3-offloadd.c`，二进制 `9583cd7a…` 78,632B / 源 `c67aca47…` 29,594B）：新增 `/etc/x3-offloadd.conf`（`min_tcp` / `single` / `diag`）；`--single`/`--diag` 命令行等价；**坍缩守卫**：每秒 `iw dev <ap> station dump` 读 `tx bytes` 算 STA 下行速率；「单条 installed TCP 流」峰值 ≥280 后 <120 → 删规则回退 CPU + 该流冷却 300s；`single=1` 时单流也先上硬件（实测 add→566 峰值→守卫回退；curl 均 385/另次 274–342；默认 `single=0`）。
- **`x3-ipv6`**（`/usr/sbin/x3-ipv6` + `/etc/init.d/x3-ipv6` S34（先于 odhcpd S35）；`/etc/x3-ipv6.mode`）：`on`（默认）|`prefer4`——nft `bridge` forward（priority -150）丢 RA/RS/DHCPv6 → 客户端（重连后）退回 IPv4-only → 900 生效；X3 自身 IPv6 不受影响。实测：`prefer4` → curl -6 000 / 默认 IPv4；`on` → curl -6 200 / 默认 IPv6。
- **`x3-wifi24`**（`/etc/init.d/x3-wifi24` S10 + `/etc/x3-wifi24.delay` 默认 90s）：开机只起 5G，+90s 起 2.4G（`2.4G radio0 up after 90s delay`）；避免客户端抢连 2.4G（~250–300）。
- **压力/测量**：56 并发流 → 规则 48 满、`evict` 多次、结束后 `rules=0/BND=0`、无 fail；UDP 曲线 400M→4.3%…800M→12%；上行不 offload（局域网 933–941 历史/406 本次；公网 174–182）。
- **交付**：`CHANGELOG.md`、`TESTING.md`、`BACKUP.md`、`UPGRADE.md`、`tools/x3_regression.sh`、`tools/x3_verify_release.py`、`scripts/build-image.sh`、`release/M3l/` 预编译镜像。
- 详见 `reports/M3_acceptance.md §24`、`raw/m3l_*`。

## 19. M4（01-01 15:1x 首刷 / 01-02 01:5x 审核修复终版）：IPv6_5T 硬件 offload 布局/哈希还原 + keepalive 副本丢弃 + RA 竞争修复

- **背景**：此前结论「EN7523 64B FoE 装不下 IPv6 5T，故 IPv6 不能 offload」被证伪。fork 在 `airoha_eth.h` 为 7523 特设了 `.en7523` IPv6 子结构（按 80B 语义：key 后插 3 个 rsv 字、data@0x34、ib2@0x38、full src_mac 在 0x40 外），写 64B 槽时 `data/ib2` 错位且 DMAC 落到槽外被 commit 丢弃。
- **正确 64B IPv6_5T 布局**（驱动现有默认紧凑 `ipv6` 成员，`struct airoha_foe_ipv6`）：
  - `+0x00` ib1；`+0x04..0x13` `src_ip[4]`；`+0x14..0x23` `dest_ip[4]`；`+0x24` `ports=(sport<<16)|dport`；`+0x28` data；`+0x2c` ib2；`+0x30..0x3f` `l2`（`airoha_foe_mac_info_common`：vlan1@0x30、etype@0x32、dest_mac_hi@0x34、vlan2@0x38、dest_mac_lo@0x3a、`src_mac_hi@0x3c`）。
  - `src_mac_hi` = `SMAC_ID(20:16)|PPPOE_ID(15:0)`（非完整 MAC）；7523 IPv6 用 SMAC_ID=`x3_ipv6_smac_id`（默认 0x10），原厂下游/上行 IPv6 槽也是 0x10。
- **哈希/绑定**：`r8=0x34567812 ^ XOR(w1..w9)`（`w1..w4`=src[4]、`w5..w8`=dst[4]、`w9`=ports）；`fold7` 同 IPv4；`V=4*fold7(r8)`（512 槽 SRAM，桶 V..V+3）；桶内选同键 > 第一个 INVALID(st=0) > 第一个 UNBIND(st=1)，满桶不覆盖 BIND；IPv4/IPv6 共桶按 ptype 区分。原厂 `stock_foe_entries.csv`：IPv6_5T 单播 109/109、组播 18/18（V^192）命中；实测流 `2001:db8:…::d2f:8099→tablet:40001` 槽 0x1a4 = 计算 V。
- **实现**：`m4-kernel.patch`（45,826B，4 文件 591+/149-）：删 `.en7523`、宏统一默认成员、`offsetof/size` `static_assert`；`prepare`/`commit_subflow_entry` 用 SMAC_ID；`airoha_ppe_7523_foe_bind` 泛化 IPv4 HNAPT(3 字)/IPv6_ROUTE_5T(9 字) + `x3_ipv6_offload` 门控；`find_bound_flow`/`insert_entry` 放行 IPv6 route 5T；debugfs IPv6 显示修正。
- **keepalive 副本**：EN7523 现代 RX 路径（`airoha_qdma_rx_process`）对 reason `0x13/0x14/0x15`（KA unicast/multicast/dup old header）直接 `dev_kfree_skb`（对齐原厂 `PpeRxHandler` 返回 1）；V1 路径原本只丢 0x15。`x3_drop_ka` 默认 1。
- **RA 竞争**：AP 桥接时 X3 的 odhcpd RA（`ra_flags=managed-config` + ULA）会把客户端默认路由抢到 X3 link-local，而 X3 不转发 IPv6 → 断流。`x3-ipv6 bridge-ra`（S34 开机，先于 odhcpd S35；+ `on/prefer4` 内部）在无 `network.wan` 时置 `dhcp.lan.ra/dhcpv6=disabled` 并重启 odhcpd。
- **实测**：本地 IPv6 单流 CPU 407 → HW 913–919；公网 IPv6（USTC）8 流 CPU 逐秒均 725 → HW 逐秒均 936（HW 稳态 ~1006，+29%），4 流 728→892（HW 稳态 ~959）；IPv4 8 流均 888（稳态 ~1005–1025）；详见 `reports/M3_acceptance.md §25`、`raw/m4_breakthrough.txt`。
- **审核修复（终版）**：`audit_m4_kernel.md`/`audit_m4_daemon.md` 全部 P2–P4 已修：组播哈希 `V^0xc0`、同键含 UDP/VLAN 位、keepalive 时间戳刷新、7523 L2 拒绝、`flush` 步长、原子计数/参数校验；守护 64 位时间、满表淘汰+短驻留、长退避、守卫采样修正、init 交给 procd、`run_tc` stderr 排空；脚本 `bridge-ra` 提前到 S34 并修 `USE_PROCD=0` 误用（新发现 P1：x3-ipv6/bridge-ra init 开机不执行）。详见 `reports/M3_acceptance.md §25.11`（第二轮复核终版 #4 与第三轮文档复核）；第一轮 #1–#3 修复见 `§25.10`、`raw/m4_fix_verify.txt`。
- **未解**：单流 IPv4 高 BDP 公网坍缩（门控/守卫兜底；头号嫌疑 WED/WiFi TX 环/BA 溢出，见 `reports/M3_acceptance.md §25.9`）。

## 20. M5：单流 TCP 硬件卸载与 UDP 丢包的再定位（推翻两条旧“限制”）

- **旧结论**：单流互联网 TCP 被 5T 硬件接管会从 500–850 掉到 <50–150（M3k/M3l）；UDP 高 offered 丢包（3.8% @600M）归因“链路性质”。
- **新证据（固定源 IP、HW vs 纯 CPU 交替对照）**：
  - BFSU/TUNA 单流波动来自其 WAN 路径拥塞：`minrtt` 42→88 ms、`rcv_rtt` 42→152 ms，且纯 CPU 同样 219–565 抖动；USTC 节点 `rcv_rtt` 恒 37–43 ms。
  - 单流 HW vs CPU（`curl -4 -m 10`，`http=200`）：USTC `218.104.71.170` **663 vs 464**（+43%）、`202.38.95.110` **511 vs 335**（+53%）、SJTU 直链 **393 vs 322**（+22%）、本地 `iperf3 -R -P1` **802 vs 461**（+74%）。单流峰值：`curl` 均 825 Mbps（逐秒 1010–1028）；整文件 4.76 GB 均 569 Mbps/另一轮 833.7 Mbps（逐秒均 919）。
  - UDP：平板 `/proc/net/snmp` `Udp InErrors`≈`RcvbufErrors`（socket 缓冲溢出）。给足缓冲后 IPv4 950M：HW **940 Mbps/丢 1%** vs CPU **840/11%**；IPv6 900M：HW **893/0.7%** vs CPU **692/23%**。CPU 路径在 800M+ 还有 softirq 饱和丢包。
- **实现（M5）**：`x3-offloadd` v6.3：`min_tcp=1` 默认、`single=1` 抗抖动守卫（持续 ≥3s <120 Mbps 且样本间隔 ≤2s 才回退；峰值门槛 280；冷却 300s）；`min_udp` 可配；已装规则保留到 60s TTL（去掉 20s `below min flows` 拆装）；pref 满改为退避不淘汰健康流；`strtol` 严格解析；`collapse_mbps` 10..279。内核零改动（`m5-kernel.patch`=`m4-kernel.patch`，591+/149-）。
- **审核**：`m5_audit_code_round1.md`（GO-with-fixes：pref 淘汰风暴 / 守卫间隙 / atoi / 范围）→ 修复 → `m5_audit_code_round1_recheck.md` **GO**（harness 复核）。
- **边界**：路由模式 offload **已实测可用**（见 §21：nf flowtable `flags offload` 自动 HNAPT 硬件卸载，单流 930 Mbps vs 软件 358）；>48 活跃 TCP 退避等 TTL；源自身拥塞时 HW 也随源波动；UDP 压测需客户端足够 socket 缓冲。

## 21. 路由模式（NAT）硬件 offload —— M5 追加实测（纠正旧“不支持”结论）

- **机制**：`x3-mode router` 下 `lan4`=WAN（192.168.1.13/24）、`br-lan`=lan1-3+WiFi（192.168.2.1/24，DHCP+NAT+RA）。fw4 默认 `flow_offloading=1` + `flow_offloading_hw=1`，`flowtable ft { hook ingress; devices = { lan1,lan2,lan3,lan4,phy* }; flags offload }`，`forward` 链 `meta l4proto { tcp, udp } flow add @ft`。
- nft flowtable 卸载走驱动 `airoha_ppe_flow_offload_replace`（HNAPT：orig=匹配 tuple，mangle 后的 new=NAT tuple，含 MAC 改写）→ pending_flows → RX 命中后 `airoha_ppe_7523_foe_bind` 装入 SRAM 桶。
- **实测（iperf3 -R 12s，平板 192.168.2.199 ⇄ 主机 192.168.1.15 经 X3 NAT）**：
  - HW offload ON：`-P1` **930–931 Mbps（0 重传）**；`-P4` **940 Mbps**；conntrack 出现 `[HW_OFFLOAD]`，`ppe/entries`: `BND IPv4 5T orig=192.168.1.15:5201->192.168.1.13:44830 new=192.168.1.15:5201->192.168.2.199:44830 eth=f0:11:22:33:44:50->02:aa:bb:cc:dd:ee`。
  - HW offload OFF（软件 flowtable）：`-P1` 358、`-P4` 367 Mbps（无 `[HW_OFFLOAD]`）。
  - 两者都关（纯 CPU 路由）：`-P1` 339 Mbps、`-P4` ~300–400。
  - **提升：相对软件 flowtable +160%（单流）/ +156%（4 流）；相对纯 CPU 路由 +175%。**
- **互联网 NAT**：平板→SJTU 单流 342 Mbps（源限速）时 conntrack `[HW_OFFLOAD]`、PPE `BND IPv4 5T orig=202.120.58.157:443->192.168.1.13:39984 new=…->192.168.2.199:39984`；8 流 SJTU 逐秒 701–831。
- 路由模式下 `x3-offloadd` 不安装规则（`tc filter` 0 条），**无需守护参与**；测后 `x3-mode ap --force` 恢复 AP（`postcheck 41/41`、`/root` 清空、双 AP、`flow_offloading*=1` 保持）。
- 证据：`raw/m5_route_mode_evidence.txt`；`M3_acceptance.md §27`。

## 22. M6 全面体检后的逆向/工程结论补遗（2027-01-02；历史，现行见 §24）

1. **原厂 keepalive 处理与硬件计数（反汇编 `hw_nat.ko`）**：
   - `PpeRxHandler` 对 reason 0x13/0x14/0x15 返回 1 → 在 `qdma_int2_rx` 里直接 `__dev_kfree_skb_any` 丢副本（PPE 已转发原包）；`PpeKeepAliveHandler`（`0x1c9d0`）仅调 `FoeToOrg*` 把 skb 头还原供协议栈分支使用，**不写 FoE 表/不刷时间戳**。
   - 64B FoE 条目内不存 packet/byte 计数；`packets=0 bytes=0` 因 `CONFIG_NET_AIROHA_FLOW_STATS` 未开且 `ppe_stats_entries=0`，统计读取直接早退（无越界/无错 offset）。原厂计数在独立窗口：FE `0xe50..0xe5c`（flow counter 窗口）与 FE `0x2000+`（ACNT 组寄存器，`PpeFlowCounterRead`/`ecnt_ppe_account_stats_get` 反汇编可证）。
   - SRAM 提交机制：`0xf20..0xf5c` 为 staging 窗口，写 `0xf1c=(idx<<8)|3` 一次性提交并等 ACK（与原厂 `sramSetOneEntry`/`sramSetEntryValue` 逐指令一致），不存在“第 0 字先写导致半行被命中”的风险。
2. **路由模式硬件 offload 机制更正（见 §21）**：nft flowtable 的 `flowtable ft`（binder_type=CLSACT_INGRESS）经 DSA slave `ndo_setup_tc` → conduit `eth0` 的 `airoha_gdm_dev_tc_setup` → `airoha_dev_setup_tc_block` → `airoha_ppe_setup_tc_block_cb` 进入 PPE；`flow_offload_replace` 产出 HNAPT 条目（`orig` 为匹配 tuple、`new` 为 mangle 后 tuple）。M6 修复了 `flow_offload_stats` 下溢导致 nft GC 误删流的 bug。
3. **当时守护（M6 #4）**：`x3-offloadd` v6.5，源码 `patches/rootfs/x3-offloadd.c`；日志经 syslog `LOG_INFO` 记录到 logd。默认配置 `min_tcp=1 min_udp=1 single=1 collapse_mbps=120 collapse_secs=3 cooldown_secs=60 diag=0`（`collapse_mbps` 允许 10..179；重装后 12s 驻留、peak 预置 280）。

## 23. M6 #4（Round-2 五路独立复审）新增结论与修正（2027-01-02；历史，现行见 §24）

1. **未绑定方向 `flow_offload_stats` 与 flowtable 回收（内核 P1）**：`airoha_ppe_flow_offload_stats()` 对 `e->hash==0xffff`（未绑定/待绑）**不再**写 `lastused=jiffies`；仅当哈希有效且状态为 BIND/FIN 时按 `jiffies - idle*HZ` 上报（`idle` 钳位 ≤ `jiffies/HZ`；UNBIND 的 8-bit 时间戳不足 256s 按 256 处理）并调用 `flow_stats_update`。实测：路由模式单向 UDP（`iperf3 -u -b 300M -t 20 -R`）停流后，conntrack 条目 timeout 148→0 约 184s 自动 GONE，nft flowtable 正常回收，不再被 stats 查询永久续期。
2. **flow block owner 必须 per-block（内核 P1）**：X3 上 nft flowtable（`TC_SETUP_FT` 经 DSA conduit→eth0）与 x3-offloadd tc-flower（clsact ingress on eth0）共用 `eth0`；若 `e->owner` 用 netdev 指针，任一 block 的 `FLOW_BLOCK_UNBIND` 会 `flush_owner(eth0)` 误删另一 block 全部流。修复：Path A（`airoha_dev_setup_tc_block`）改为每 block `cb_priv`（`flow_block_cb_alloc(cb, f->block, priv, release)`，`cb_ident=f->block`），Path B 已用每 block `priv`；`FLOW_BLOCK_UNBIND` 只 flush 该 owner。实测：AP 模式 `fw4 reload`（nft block UNBIND）后 daemon tc `handle 0x100` 规则仍在（`tc_rule=1`，1s/4s）；`tc qdisc del dev eth0 clsact`（tc block UNBIND）后停流 UDP 仍 `[HW_OFFLOAD]`（`5201_hw=1`，2s/5s）。
3. **7523 VLAN-tagged 与 IPv6 端口 mangle 拒绝**：`vlan_path` 在非 xPON 下早退全零，旧守卫是死代码；现 `flow_offload_replace()` 直接检查 `FLOW_DISSECTOR_KEY_VLAN/CVLAN` 与 `VLAN_POP/PUSH` 动作，非 xPON 7523 非 bridge 规则返回 `-EOPNOTSUPP`。实测 `tc filter add ... protocol 802.1Q vlan_id 100 ...` 被内核拒绝（`RTNETLINK answers: Not supported`）；IPv6_5T（紧凑 64B）无 new_tuple 改写区，TCP/UDP 端口 mangle 一律 `-EOPNOTSUPP`（旧实现回填 ports 会破坏唯一匹配键）。
4. **tc-flower 规则句柄化（daemon v6.5）**：每条守护规则用 `handle 0x100+(pref-200)`；删除/对账/清理全部按 `protocol + pref + handle + flower` 精确操作，绝不再按裸 pref 删除外部规则；`sweep_prefs` 仅删自身 handle 范围（pref 200–247 → handle 0x100–0x12f）。实测 `tc filter show dev eth0 ingress` 见 `filter protocol ip pref 200 flower chain 0 handle 0x100 ... in_hw in_hw_count 1 ... used_hw_stats delayed` 与 `mirred egress redirect dev phy1-ap0`。
5. **脚本层修正**：`etc/init.d/x3-ipv6` START 改为 **34**（先于 odhcpd S35；实际 rc.d 为 `S34x3-ipv6`）；`stop()`/`shutdown()` 仅拆 `bridge x3ipv6` nft 表、**不再写** `/etc/x3-ipv6.mode`（修复关机把 `prefer4` 抹成 `on` 的问题；实测 `x3-ipv6 prefer4`→reboot→`mode=prefer4 rules=4 topo=ap`，`x3-ipv6 on`→`mode=on rules=0`）。`x3-mode` 失败恢复采用同分区 `mv` 原子交换（`/etc/.config.new/old.$$`），修复“先 `rm -rf /etc/config` 导致重启进半残配置”；`PENDING` 存 `nonce+seen`，窗口内再次重启立即回退（不依赖无 RTC 的墙钟）。`x3-wifi24` 延迟仅用 uci RAM delta（不写 flash），实测 90s 日志 `2.4G radio0 enabled after 90s delay` 且 `/etc/config/wireless` 未改。
6. **真 M5 基线澄清**：`git -C src/kernel-git HEAD`（`90c10c1bc`）是**未打 X3 补丁的 fork 基线**；M5 源码 = `HEAD + m5-kernel.patch`（与 `/tmp/m6plan/airoha_*.c.before_m6` 逐字节相同）。`m6-kernel.patch` 为 `HEAD → M6 #4` 累积补丁（1,069+/252-，80,455B）；非 7523/7552 SoC 路径已恢复 M5 行为（`flow_entry_update` 第二分支仅 7523/7552 摘链回 pending）。
7. **已知限制/取舍**：7523 `foe_bind` 保持 `TTL=0`（bit24）与原厂 stock 一致（硬件卸载的路由流不递减 TTL，属与 stock 对齐的已知取舍：**`traceroute` 在已卸载路由段少一跳、`TTL=1` 防环对硬件卸载流不生效；未卸载/CPU 路径 TTL 正常递减**）；`PpeKeepAliveHandler` 不写表（硬件自刷时间戳），守护保留 ≤20 次/s + 每流 20s 低频安全刷新；`diag=1` 持续开启会较快填满 logread 环；`check_lro` 对 7523 禁用且 7523 不提供 `NETIF_F_GRO_HW`。
8. **M6 #4 当时产物**：`Image` 14,778,880B `9f4194fe…`（6.18.64 #49，0 warning）；`root.squashfs` 6,112,946B `4fccb879…`（946 文件）；`m6-kernel.patch` 80,455B `7fb70d50…`；`x3-offloadd` v6.5 103,560B `b935efef…`（源 `0cf62701…`、conf `c8f14160…`）；`x3-ipv6` 8,423B `f10dd916…`；`x3-mode` 16,868B `81b551a0…`；`KernelB.bin` 4,544,896 `edf472c3…`/pad `d9b52573…`；`RootfsB.bin` 6,113,830 `02936916…`/pad `a0c22916…`；five `0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2`；`postcheck 41/41`；`x3_verify_release.py` OK - 0 issues；实测见 `reports/raw/m6_4_verify.txt`、`M3_acceptance §28.5`。

## 24. M6 #5（Round-3 五路复验剩余项整改）补遗（2027-01-02）

1. **内核 R3（`m6-kernel.patch` 81,656B，1084+/254-，`Image` `9f9e6e66…`）**：`flow_offload_stats` 计数条件恢复 `hash != 0xffff`（非 7523 SoC 的 sw_idx≥0x200 不再漏计；`get_stats` 自带 index 边界），且 `idle`/`hash`/`state` 在同一 `ppe_lock` 快照内由同一 `ib1` 计算；7523 `insert_entry` 单次解析 tuple + 前置 candidate 过滤（非 TCP/UDP/多播不进 pending/桶扫描），空 `pending_flows` O(1) 短路，bound 重学复用 tuple（不再二次解析）；`neg_scan` 注释改准 50/s；`flush_owner` 在 `kvmalloc_array` 失败/OOM 时走统一非分配循环删除（不再提前解锁返回导致遗漏 owner 流），删除死包装函数；`TTL=0 like stock` 已知影响明确：**硬件卸载路由流不递减 TTL → traceroute 少一跳、TTL=1 防环对 HW 流不生效（CPU 路径正常）**。
2. **守护 v6.6（`1898d5b1…`，源 66,401B `621b4030…`，conf `748f17fe…`）**：`ap_miss/merged_miss` 改 `[MAX_APS]`；grace/dump-fail 两遍合并（fresh 永远先入，与 `iw dev` 顺序无关）；pref 冲突识别在真机 libnl-tiny（extack 空桩、只回 `RTNETLINK answers: Invalid argument`）下也成立（另含 `File exists`/`mismatch`/`does not match`；无 qdisc 由 `qdisc_missing` 排除），命中后跳过 20s、1s 换空闲 pref，48 槽全占时连续冲突 streak≥48 退避 10s；`--help` 前移锁前（守护运行时也可 rc=0 输出 Usage）；`prefs[16]` 消 format-truncation；`clsact_owned` cleanup 先一次 `qdisc del`；`sig_count` volatile；`log_aps` 512 缓冲；conf 注释补 handle/旧版无 handle 规则策略（升级先正常 stop 或重启）与 clsact 所有权说明。
3. **脚本 R3**：`x3-mode` 恢复改**逐文件同目录原子替换**（不重命名/删除 merge `/etc/config` 目录，规避 overlayfs `redirect_dir=nofollow` 下 EXDEV 导致 whiteout 永久失联；`/etc/config` 始终可见，可断电重入；`/etc/config` 目录白化/缺文件可重建并写默认 AP；锁等待 20s 超时不裸奔、不删他人锁/暂存）；PENDING 3 行 `nonce/seen/boot_id`，`bootcheck` 拿锁后复查 PENDING/nonce，`boot_id` per-boot 去重，timer pidfile 用 `$!` 写真实 PID，`seen>=2` 分支 5s 后复核 PENDING/nonce，写盘失败仍起 timer；`--help` 动态输出含 `bootcheck`；失败分支 `uci revert` 清 delta；`x3-ipv6` `prefer4` 进入前记录 `ra/dhcpv6`，nft/write_mode 失败按本次前值回滚（陈旧 `RA_SAVE` 不污染回滚），`enter` 失败清本次新建 `RA_SAVE`，双故障保留 `RA_SAVE` 并提示 `x3-ipv6 on` 重试。
4. **互联网吞吐与物理上限（重要实测）**：X3 `lan4` 上行口协商 **1000 Mbps 全双工**（`eth0` 内部 10000），经 X3 的互联网 IPv4 多流物理上限 ~940–990 Mbps。M6 #5 实测（平板 5G→X3，`mirrors.bfsu.edu.cn` IPv4，`curl -4` 8 流）：**AP 桥接 per-sec 均 986 / 稳态 980 Mbps（逐秒 1011–1032）**；**路由 NAT per-sec 均 939 / 稳态 972 Mbps（30s：959/972；峰值 1010–1045）** → 互联网 900+ 达成（单流仍受 HW/窗口限制 ~290–450，为已知边界）。**全球网测 App** 经 X3 为 614–666 Mbps（用户测光猫 WiFi 同 App 为 1200，光猫亦为 WiFi 6）。App 数据流为 221.13.22.18:65499 的 8 条 TCP 流，X3 daemon 已为 8 条流装 tc 规则、PPE 出现 8 条 `BND IPv4 5T`（结构与 curl 流一致）；App 测速时 X3 `eth0 rx` ≈ 平板 `wlan0 rx`（650–760 Mbps）→ 服务器只发送 ~650–760，X3 未丢弃/未限速；平板 `ss -ti` 显示每流 ~60–85 Mbps、`rtt≈10ms`、`rcv_space 330–600KB`、`Recv-Q≈0`（应用读取及时），发送端窗口/cwnd 受限；`TCPOFOQueue` 约 150/s 持续（停 daemon 纯 CPU 桥接仍 ~150–230/s；LAN iperf P8 仅 ~16/s）→ 该乱序来自上游互联网/光猫方向，非 X3 卸载；curl 8 流同路径 986 Mbps（其服务器更耐乱序）、LAN iperf P8 923；daemon 自身 CPU ~8%、830Mbps 总 CPU ~40%（非 CPU 饱和）；停 daemon 掉到 493（offload 提升 +35%）；`lan4=1000M` 上行物理封顶 <990。结论：X3 桥接/路由/卸载均正常且可达 ~986；App 的 614–666 Mbps 系 App 8 条流在 ~10ms RTT 与上游少量乱序下发送端 cwnd 受限（每流 60–85 Mbps），非 X3 丢包/限速/NAT/offload 故障；光猫 WiFi 直连 1200 本机无法复现对照（平板无法同时连光猫 WiFi），差异可能来自其 WiFi 链路/路径 RTT 或 App 连接策略。详见 `reports/raw/m6_5_verify.txt`、`M3_acceptance.md §28.6`。
