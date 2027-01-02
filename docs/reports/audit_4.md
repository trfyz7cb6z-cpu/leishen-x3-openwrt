# 雷神 X3（SR3101FA / EN7523）OpenWrt M1 —— 第三轮独立审核报告（镜像/产物实际构建与打包结果）

> 审核员：audit-4（独立，不参与 X3 实现）；时间：2026-12-30 19:36–19:5x；只读，未写 192.168.1.13，未改任何现有文件（仅本报告）。
> 输入：`x3-owrt/out/`、`out/build/`、`/tmp/x3-ref/openwrt` 构建树（只读）、`x4-re/x3_dump/` 原厂备份、`reports/audit_1..3.md`、`boot_format.md`、`flash_plan.md`、`port_build.md`、`tools/*.py`。
> 方法：**不重放、不信任实现方脚本**——自写 FDT/FIT/HDR2/rootfs 解析与 U-Boot `load_image` 读窗口模拟（`/tmp/audit4/fdtlib.py`、`/tmp/audit4/final_check.py`，RESULT **PASS**）；`dtc` 独立反编译 DTB；`unsquashfs` 解包 rootfs；`openssl passwd` 独立验口令；`sha256sum`/`objcopy`/`readelf`/`objdump` 复核内核镜像来源；反汇编 `load_image`（`/tmp/x3boot/d_parse.txt`、`/tmp/x3_uboot.asm`）核对读取窗口。**未重跑 `x3_image_pack.py pack`（避免覆盖 out/）；未在设备上做任何操作。**

---

## 0. 结论先行

| 项 | 结论 |
|---|---|
| **构建产物（`out/build/*`）** | **PASS**：sha256 与给定一致；`Image` 为非 initramfs 的 ARM32 可启动 Image（`_text`/entry `0xc0088000`→物理 `0x80088000`，首指令 `bl __hyp_stub_install`，与内核 ELF 逐指令一致；含 `Linux version 6.18.54`；与 OpenWrt 自身 FIT `kernel-1` 的 lzma 解压结果**逐字节相同**）；DTB 用 `dtc` 独立反编译逐项核对 PASS；rootfs 解包/关键文件/口令/包 PASS（WiFi 缺 wpad，见 P1-2）。 |
| **打包结果（`out/KernelB.pad`、`RootfsB.pad`、`flag-*.bin`）** | **PASS**：HDR2/FIT/rootfs 头/lzma/sha1/strings/data@0xcc/0x1b4/flag CRC/容量/模板保留字段/`tclinux_info` 与 B 五元组全部独立复算通过；按 U-Boot `load_image` 实际读取窗口模拟（只读 0x800 + strings + 二次读 fdt 区 + trailer）能正确取得 `fdt@1`、`kernel@1`、`filesystem@1` 的 data 与 hash/config；`KernelB.pad`=5MiB、`RootfsB.pad`=0x1c00000、数据 4,203,398 B 远低于上限。 |
| **镜像/产物层是否可进入上机** | **PASS（产物无阻塞项）**。 |
| **上机前仍需满足（流程/内容，非镜像缺陷）** | ① **用户对"无串口/无自动回退 + 首启 tmpfs overlay 单点"的明确授权**（flash_plan §5/§7 已作为门禁，但实际授权是执行前置）；② 先跑 `preflight` 全 PASS；③ 强烈建议先 `stockB` 原厂 B 槽演练再 `flash`（flash_plan §7）；④ 建议先修 P1-1（port_build 的 Image 路径）与 P1-2（wpad 缺失说明）再重建，避免重建拿错内核/误以为 WiFi 应可用。 |
| **发现的问题** | 无 P0/P1 阻断"本次刷写"的镜像/产物缺陷；**P1 级 3 项**（port_build Image 路径错误=重建风险；缺 wpad/hostapd=WiFi AP 不可用；预检未断言 squashfs 压缩/块大小）＋若干 P2 文档残留。详见 §5。 |

---

## 1. A. 构建产物本身

### 1.1 `out/build/Image`（12,634,080 B，sha256 `a7814940…c2c212`）——独立核对

| 检查 | 结果 | 证据 |
|---|---|---|
| sha256 与给定一致 | ✅ | 实算 `a7814940b247726e2441a00dbb8b208e39cc57187df67fb93a23618a00c2c212` |
| 来源：== OpenWrt 构建树 `KDIR/Image`（`build_dir/target-arm_cortex-a7_musl_eabi/linux-airoha_en7523/Image`，19:14） | ✅ | 同 sha；`KDIR/vmlinux`（8e11…，19:30）= `objcopy -O binary -R .notes …` 的结果，与 Image **仅差 `.notes` 区 77 B**（`0xa04ca8..0xa04cf4`，VA `0xc0a8cca8` 起 0x54 B 的 build-id note）。即 Image 就是该内核的 raw binary（去 `.notes` 与否的差异） |
| 是 ARM32 可启动 Image（非 initramfs / 非 zImage） | ✅ | 正常内核 ELF（`vmlinux.debug`，19:14，59,760,260 B）`e_machine=ARM`、`Entry=0xc0088000`、`_text=stext=0xc0088000`；Image 首 word `0xeb0224ee` = `bl 0xc01113c0 <__hyp_stub_install>`（objdump 实解，与 ELF 首指令逐字一致），随后 `mrs r9,CPSR` 等 `stext` 序言；`_text`/entry 与 `TEXT_OFFSET=0x88000`、`load/entry=0x80088000` 自洽 |
| 含 `Linux version 6.18.54` | ✅ | Image 偏移 `0x810070`；与 ELF `.rodata`（`c0898070`）逐字节相同：`Linux version 6.18.54 (<user>@nas) (arm-openwrt-linux-muslgnueabi-gcc (OpenWrt GCC 14.4.0 r0-9b95be91) 14.4.0, GNU ld …` |
| 与 OpenWrt 构建的 FIT 的 lzma 解压一致 | ✅ | `leishen_sr3101fa-kernel.bin` 的 `kernel-1`：data off `0xe4`、len `0x395cb7`；解压 len 12,634,080、sha256 = `a7814940…`（== out/build/Image）；`hash-1`（crc32=`0x1ea1d2ec`）/`hash-2`（sha1=`bbb06abd…`）与 data 实算一致；`fdt-1` data 7,576 B == out dtb；`load/entry=0x80088000` |
| 与打包 FIT 的 lzma 解压一致 | ✅ | `KernelB.pad` 内 `kernel@1` lzma 解压 == Image（见 §2） |
| **重要来源澄清（重建必读）** | ⚠️ | 构建结束时 `arch/arm/boot/Image` 是 **initramfs 变体**（25,216,992 B，sha `80051db3…`，19:30:55，内嵌 initramfs 于 `.init.data`；此时 `linux-6.18.54/.config` 含 `CONFIG_INITRAMFS_SOURCE=…`，ELF 72.89 MB）。**不可用**它打 X3 内核（超 5MiB 且内含 initramfs）。正常内核产物是 `build_dir/target-arm_cortex-a7_musl_eabi/linux-airoha_en7523/Image`（=`KDIR/Image`，12.6 MB）或 `KDIR/vmlinux`（仅多/少 `.notes`），`out/build/Image` 与 OpenWrt FIT 用的都是它。详见 §5 P1-1。 |

### 1.2 DTB（`out/build/en7523-sr3101fa.dtb`，7,576 B，sha `8bf2d220…19002f`）——`dtc` 独立反编译逐项核对

`dtc -I dtb -O dts`（sysroot DTC 1.6.1）输出见 `/tmp/audit4/sr3101fa.dts`；FDT 头：magic/`totalsize=7576`==文件长、`off_struct=0x48`、`off_strings=0x1b1c`、`size_strings=636`、`size_struct=6868`（`end_off` 与 totalsize 自洽）。

| 检查项 | 期望 | 实际（dtc 反编译） | 结果 |
|---|---|---|---|
| model / compatible | `Leishen X3 (SR3101FA)` / `leishen,sr3101fa`,`airoha,en7523` | `model = "Leishen X3 (SR3101FA)"`；`compatible = "leishen,sr3101fa\0airoha,en7523"` | ✅ |
| `/memreserve/` | `0x80000000 0x88000` | `/memreserve/ 0x80000000 0x88000;` | ✅ |
| `chosen/linux,usable-memory-range` | `0x80088000 0x1ff78000` | `linux,usable-memory-range = <0x80088000 0x1ff78000>;` | ✅ |
| memory | `0x80000000 0x20000000`（512MB） | `memory@80000000 { reg = <0x80000000 0x20000000>; }` | ✅ |
| serial0 | uart1/ttyS0（`1fbf0000`） | `aliases { serial0 = "/serial@1fbf0000"; }`；`serial@1fbf0000` `ns16550` `status=okay`；`chosen stdout-path=serial0:115200n8`、`bootargs=console=ttyS0,115200n8 earlycon` | ✅（`uart1` 标签→`1fbf0000` 由 `en7523.dtsi` 决定，未单独展开 dtsi；与 stock `/proc/cmdline console=ttyS0`、vendor DT 一致） |
| PCIe | pcie0/pcie1 okay | `pcie@1fa91000`（port0，domain0，`status=okay`）、`pcie@1fa92000`（port1，domain1，`status=okay`） | ✅ |
| NAND 12 分区（顺序/offset/size） | 与 `reports/raw/mtd.txt` 逐项一致 | 见下表 | ✅ |
| flagA/flagB 可写、其余只读 | 仅 flagA/flagB 无 `read-only` | `partition@200000`(flagA)、`partition@280000`(flagB) 无 `read-only`；boot/KernelA/RootfsA_Header/RootfsA_Data/rootfsA/KernelB/RootfsB_Header/RootfsB_Data/rootfsB/config 均 `read-only` | ✅ |
| eth/gdm1/switch/PHY/MAC | GDM1 internal 10000；4 口 lan1..4 PHY 9..12；MAC | `ethernet@1fb50000`（fe/qdma0/qdma1/gdmp + resets/irqs/`memory-region` qdma0/1）+ `ethernet@1`（gdm1，`phy-mode=internal`，`fixed-link 10000`，`mac f0:11:22:33:44:50`）；`switch@1fb58000`（`airoha,en7523-switch`，port@1..4 `lan1..4` PHY 9/10/11/12 via mdio ethernet-phy@9..c，MAC `f0:11…:30`/`f0:11…:51/52/53`；port@6 CPU `ethernet=<gdm1>` fixed-link 10000） | ✅ |
| 参考板/`x3_board.dts` 对照 | 有意的 M1 精简项 | 未含 PON/xPON、I2C/EN7571、pinctrl/LED/按键（`port_build.md §2.2` 已声明为 M1 刻意省略；vendor `x3_board.dts` 中这些节点在 M1 不需要即可起网口/PCIe/NAND/UART）；`reserved-memory` 含 npu/qdma 缓冲；`/scu` 直接复用 en7523.dtsi 兼容 | ✅（M1 范围） |

NAND 分区逐项（DTB vs `/proc/mtd`）：

| mtd | 名称 | flash offset | size | DTB label/reg | 一致 |
|---|---|---|---|---|---|
| 0 | boot | 0x0 | 0x200000 | boot `0x0 0x200000` ro | ✅ |
| 1 | flagA | 0x200000 | 0x80000 | flagA `0x200000 0x80000`（可写） | ✅ |
| 2 | flagB | 0x280000 | 0x80000 | flagB `0x280000 0x80000`（可写） | ✅ |
| 3 | KernelA | 0x300000 | 0x500000 | KernelA `0x300000 0x500000` ro | ✅ |
| 4 | RootfsA_Header | 0x800000 | 0xcc | RootfsA_Header `0x800000 0xcc` ro | ✅ |
| 5 | RootfsA_Data | 0x8000cc | 0x1bfff34 | RootfsA_Data `0x8000cc 0x1bfff34` ro | ✅ |
| 6 | RootfsA | 0x800000 | 0x1c00000 | rootfsA `0x800000 0x1c00000` ro（node 名无 unit addr） | ✅（label 正确） |
| 7 | KernelB | 0x2400000 | 0x500000 | KernelB `0x2400000 0x500000` ro | ✅ |
| 8 | RootfsB_Header | 0x2900000 | 0xcc | RootfsB_Header `0x2900000 0xcc` ro | ✅ |
| 9 | RootfsB_Data | 0x29000cc | 0x1bfff34 | RootfsB_Data `0x29000cc 0x1bfff34` ro | ✅（= U-Boot `root=/dev/mtdblock9` 指向） |
| 10 | RootfsB | 0x2900000 | 0x1c00000 | rootfsB `0x2900000 0x1c00000` ro | ✅ |
| 11 | config | 0x4500000 | 0x2b00000 | config `0x4500000 0x2b00000` ro | ✅ |

- 重叠分区（rootfsA 覆盖 4+5、rootfsB 覆盖 8+9）**不会**被主线拒绝：读 `drivers/mtd/mtdpart.c::mtd_add_partition` 与 `drivers/mtd/parsers/ofpart_core.c`，全路径无 overlap 拒绝（仅 `routerbootpart` 有）；`mtd_partition_split` 只按 `linux,rootfs` 属性或 name=="rootfs" 触发，`RootfsA/RootfsB` 不触发；`CONFIG_MTD_SPLIT_FIT_FW=y` 但无 `denx,fit` 子节点不触发。分区按 DT 子节点顺序注册 → index 0..11 与 stock 一致。（**残留**：未在设备上实际启动验证注册顺序/重叠处理，列入 §6。）
- dtc 警告（`rootfsA`/`rootfsB` 无 unit name；switch 冗余 `#address-cells`）：无害；audit_3 P2#15 未做。
- 注意：`rootfsA`/`rootfsB` 的 node 名没有 `@`，但 `label` 分别是 `RootfsA`/`RootfsB`（`/proc/mtd` 显示 label）；`reg` 存在，ofpart 正常解析。

### 1.3 rootfs（`out/build/root.squashfs`，4,203,398 B，sha `7f467483…f5920629`）

`unsquashfs -s` + 解包到 `/tmp/audit4/rootfs`（`unsquashfs` 退出码 2 仅因非 root 无法创建设备节点 `/dev/console`；日志无其它错误；解出 563 文件 / 88 目录 / 196 符号链接）。

| 检查项 | 结果 | 证据 |
|---|---|---|
| squashfs 类型 | ✅ **xz，block 256 KiB（262144），v4.0，bytes_used=4,203,398==文件长（无 padding）** | `unsquashfs -s`: `Compression xz`、`Block size 262144`、`Filesystem size 4203398`；superblock `comp=4`(XZ)、`block_log=18`、`bytes_used=4203398`、`flags=0x6c0`、`no_ids=1`、848 inodes、26 frags；`bytes_used == len(file)` |
| 内核支持匹配 | ✅ | 内核 `.config`: `CONFIG_SQUASHFS=y`、`CONFIG_SQUASHFS_XZ=y`、`CONFIG_SQUASHFS_FILE_DIRECT=y`、`CONFIG_MTD_BLOCK=y`；`CONFIG_MTD_SPI_NAND=y`、`CONFIG_SPI_AIROHA_SNFI=y`、`CONFIG_NET_DSA_MT7530=y`+`MMIO=y`、`CONFIG_PCIE_MEDIATEK=y`、`CONFIG_PHY_AIROHA_PCIE=y`、`CONFIG_ARCH_AIROHA=y`、`CONFIG_NET_AIROHA=y`、`CONFIG_OVERLAY_FS=y`、`CONFIG_TMPFS=y`、`CONFIG_DEVTMPFS=y` |
| `/etc/uci-defaults/99_x3_setup` | ✅ 存在、mode 755、内容正确、**无 `board_config_update`/`flush`** | 全文见下；含 `network.lan.ipaddr=192.168.1.13`、`netmask`、`gateway/dns=192.168.1.1`、`proto=static`；`dhcp.lan.ignore=1`；`system.@system[0].hostname=x3`；root hash；`chmod 600` shadow/authorized_keys；`exit 0` |
| root 口令 hash（**独立验证**） | ✅ 对应 **X3 原厂口令** `f1ber@dm!n334450`，**不是** X4 口令 | `openssl passwd -1 -salt x3salt 'f1ber@dm!n334450'` → `$1$x3salt$TPw89o9hG3WUDpaSGla/50` == `99_x3_setup` 中 `HASH`；X4 口令 `f1ber@dm!n335590` 同盐 → `$1$x3salt$JCqTgxG6/KCUa4PlcIi310`（不同）；`/etc/shadow` 默认 `root:::`（空），首启由 99_x3_setup 写入 hash |
| `/etc/dropbear/authorized_keys` | ✅ 与 `/tmp/x3_ssh_key.pub` **逐字节相同**（105 B，mode 644，首启 chmod 600） | `diff` 无差异 |
| `/etc/board.d/02_network` | ✅ 含 `leishen,sr3101fa` | `econet,vgp-42x6v1|leishen,sr3101fa)` → `ucidef_set_interface_lan "lan1 lan2 lan3 lan4"`（DSA 用户口；conduit eth0 不进 br-lan） |
| `/etc/config/*` 默认 + 首启生成顺序 | ✅ | rootfs 仅 `dhcp`、`dropbear`、`firewall`；**无 `network`/`system`** → 首启 preinit `82_config_generate`（`/lib/preinit/82_config_generate`，`boot_hook_add preinit_main`）调 `/bin/config_generate` 生成 `/etc/config/network` 与 `/etc/config/system`（已核 `config_generate` 写 network/system/dhcp 等）；随后 `S10boot`（`/etc/init.d/boot` → `cd /etc/uci-defaults` 执行脚本）运行 99_x3_setup，`[ -f /etc/config/network ]`、`[ -f /etc/config/system ]` 成立；`S19dropbear`、`S20network` 在 `S10boot` 之后 |
| dropbear 启用 | ✅ | `/etc/rc.d/S19dropbear -> ../init.d/dropbear`、`K50dropbear`；`/etc/config/dropbear`: `enable=1`、`PasswordAuth=on`、`RootPasswordAuth=on`、`Port=22` |
| 包（manifest 109 个） | ✅ 有线/SSH 必需项齐全；⚠️ WiFi 缺 wpad/hostapd 二进制 | 含 `dropbear`、`busybox`、`dnsmasq`、`firewall4`、`kmod-mt7915e`、`kmod-mt7915-firmware`、`kmod-mt7916-firmware`、`iw`、`hostapd-common`、`wifi-scripts`、`netifd`、`odhcpd-ipv6only`、`odhcp6c`、`ppp`、`kmod-nft-*`、`ucode*`、`wpad`❌/`hostapd`❌ |
| mt7915e 模块/固件 | ✅ | `/lib/modules/6.18.54/{mt76.ko,mt76-connac-lib.ko,mt7915e.ko}`；`/lib/firmware/mediatek/{mt7916_wm.bin,mt7916_wa.bin,mt7916_rom_patch.bin,mt7916_eeprom.bin,mt7915_eeprom.bin,mt7915_eeprom_dbdc.bin,mt7915_wa/wm/rom_patch}` |
| `wget`（回退/下载用） | ✅ | `/usr/bin/wget -> /bin/uclient-fetch`（OpenWrt 侧回退实际用 `printf|dd`，不依赖 wget） |

`99_x3_setup` 关键内容（摘要）：
```sh
[ -f /etc/config/network ] && { uci set network.lan.ipaddr='192.168.1.13'; ...proto='static'; uci commit network; }
[ -f /etc/config/dhcp ]    && { uci set dhcp.lan.ignore='1'; uci commit dhcp; }
[ -f /etc/config/system ]  && { uci set system.@system[0].hostname='x3'; uci commit system; }
HASH='$1$x3salt$TPw89o9hG3WUDpaSGla/50'
sed -i "s|^root:[^:]*:|root:$HASH:|" /etc/shadow
chmod 600 /etc/shadow /etc/dropbear/authorized_keys
```
（无 `board_config_update`/`board_config_flush`；audit_3 P1#5 已关闭。）

**首启链结论**：在 tmpfs overlay 正常（`/etc` 可写）前提下，首启会生成 network/system → 99_x3_setup 写入 192.168.1.13/静态/DHCP 关/hostname/root hash → S19dropbear 用 `/etc/dropbear/authorized_keys` 提供 key 登录 → S20network 起 br-lan（lan1..4）。若 overlay 失败（P0-C 单点），`/etc` 只读 → 99_x3_setup 的 `sed -i` 失败、network 无法写入 → 无 192.168.1.13/无 SSH（同上机风险，需授权门禁）。

---

## 2. B. 打包结果（独立解析 + U-Boot `load_image` 语义模拟）

产物：`KernelB.bin` 3,797,684 B（`0x39f2b4`）、`RootfsB.bin` 4,204,282 B（`0x4026fa`）、`KernelB.pad` 5,242,880 B、`RootfsB.pad` 29,360,128 B、`flag-A.bin`/`flag-B.bin` 512 B。
独立脚本 `/tmp/audit4/final_check.py` 共 **77 项断言全部 PASS**（`RESULT: PASS`）；`tools/x3_verify_out.py` 亦 `RESULT: PASS`，两者输出一致（B 五元组 `['0x39f1b4','0x1f04','0x39cf3b','0xcc','0x402386']`）。

### 2.1 KernelB（HDR2 + FIT）

| 检查项 | 实际 | 结果 |
|---|---|---|
| pad 结构 | `KernelB.pad` = `KernelB.bin` + `0xFF`×(0x500000−0x39f2b4)，len=0x500000 | ✅ |
| HDR2：magic/头长 | `HDR2`，`0x04=0x100` | ✅ |
| HDR2 total | `0x39f2b4` == `0x100 + FIT total(0x39f1b4)` | ✅ |
| HDR2 CRC | `0x0213d7d9` == `~crc32(FIT)`（独立复算一致） | ✅ |
| HDR2 `0x50`/`0x54` | klen=`0x39cf3b`（lzma 长度）；rlen=`0x402386`（== squashfs 长） | ✅ |
| 模板保留 | 与 stock `mtd7.bin` 头仅差 `0x08..0x0f、0x50..0x57`（total/crc/klen/rlen）；`0x10..0x20` version=`7.3.267.0_v000\n\0`、`0x5c` `3 6035 122 0`、`0x7c..0x80` 常量均保留 | ✅ |
| FIT 头 | magic `d00dfeed`；total `0x39f1b4`==len；`off_struct=0x38`；`off_strings=0x39ef94`；`off_mem_rsvmap=0x28`；v17/last16；`size_strings=0x6c`；`size_struct=0x39ef5c`（=off_strings−0x38）；尾 0x1b4 全 0；`off_strings+0x6c+0x1b4=total` | ✅ |
| strings 表 | 与 stock mtd7 逐字节相同（0x6c B） | ✅ |
| root 节点/timestamp | timestamp、description（`Kernel image with single Linux kernel and FDT blob`）、`#address-cells=1` 均来自 stock | ✅ |
| `fdt@1` | data @0xf4，len=7576（==dtb 长），字节 == `out/build/en7523-sr3101fa.dtb`；type=flat_dt/arch=arm/compression=none | ✅ |
| `kernel@1` | data @**0x1f04**、len=0x39cf3b；type/arch/os/compression=kernel/arm/linux/lzma；`load=entry=0x80088000` | ✅ |
| lzma 头 | `5d 00 00 80 00`（lc3 lp0 pb2，dict 8 MiB，与 stock B 相同）+ u64 LE 未压缩长 `12,634,080`；解压 == `out/build/Image` | ✅ |
| `hash@1` | algo=sha1；value == sha1(lzma bytes) 实算一致 | ✅ |
| `configurations` | default=conf@1；conf@1 `kernel=kernel@1`、`fdt=fdt@1` | ✅ |
| 容量 | `0x39f2b4 ≤ 0x500000`（余 0x160d4c ≈ 1.38 MiB / 27%）；`kernel_end+0x800=0x39f63f ≤ 0x500000` | ✅ |

**U-Boot `load_image`（0x81e1cb2c）语义独立模拟**（依据 `d_parse.txt` 反汇编；非现成脚本）：
- 读取序列：① `flash_read(FIT, 0x800)`；② 读 strings：`flash_read(FIT+off_strings, size_strings)`；③ 在**仅前 0x800+strings** 的 RAM 中取 `/images` 与 `fdt@1` data → 得 `(0xf4, 7576)`；④ 二次读：`flash_read(FIT+0x800, fdt_end, …, dst+0x800)`，其中 `fdt_end=0xf4+dtb_len=0x1e8c` → RAM 覆盖 `[0, 0x268c)`（`sl=0x800+fdt_end=0x268c`）；⑤ 在 RAM 中走到 `kernel@1` 的 `data` → `(0x1f04, 0x39cf3b)`（要求 0x1f04+12 ≤ sl=0x268c ✅）；⑥ 补读 `[sl, kernel_end)`，`kernel_end=0x1f04+0x39cf3b=0x39ee3f`；⑦ rootfs 头读到 `dst+FIT_total+0x100`；⑧ 最后 `flash_read(FIT+kernel_end, 0x800, …, dst+kernel_end)` = `[0x39ee3f, 0x39f63f)` 装 FIT trailer/strings/config 供 `bootm` 校验。
- 逐项断言均通过：①`/images`、`fdt@1`、`kernel@1` 的 data 属性都能在 U-Boot 实际读入的区域内找到；②fdt 区读取覆盖 `kernel@1` 的 `data` 属性头（`0x1f10 ≤ 0x268c`）；③trailer 读窗口在 5MiB 分区内，且覆盖 strings 表尾（`0x39f000 ≤ 0x39f63f`，`bootm` 能拿到 strings 做 hash/config 解析）；④`kernel data offset = align4(fdt_end)+0x78 = 0x1f04` 由布局精确推出（stock 为 0x209c；X3 dtb 比 stock 小 407 B）。
- 与 stock 的差异：stock fdt_end=0x2023、sl=0x2823；X3 fdt_end=0x1e8c、sl=0x268c；**都满足**上述不变量。结论：**U-Boot 读取逻辑对新布局成立**。
- **未实测**：`bootm` 对 `hash@1`（sha1）/`load/entry`/config 的真实校验与启动（需上机）；但 trailer 区与 hash 已按 stock 格式重算，结构上具备条件。

### 2.2 RootfsB（FIT 头 + squashfs）

| 检查项 | 实际 | 结果 |
|---|---|---|
| pad 结构 | `RootfsB.pad` = `RootfsB.bin` + `0xFF`×(0x1c00000−0x4026fa)，len=0x1c00000 | ✅ |
| FIT 头 | magic `d00dfeed`；total `0x4026fa`==len；`off_struct=0x38`；`off_mem_rsvmap=0x28`；v17/last16；`size_strings=0x4e`；`off_strings=0x4024f8`；`size_struct=0x4024c0`（=off_strings−0x38）；END 在 0x4024f8；尾 0x1b4 全 0；`off_strings+0x4e+0x1b4=total` | ✅ |
| `filesystem@1` data | **@0xcc**、len=`0x402386`==squashfs 长；`rb[0xcc:0xcc+len] == out/build/root.squashfs`；`hsqs`、`bytes_used(0xcc+40)==0x402386` | ✅ |
| `hash@1` | algo=sha1；value == sha1(squashfs) 实算一致 | ✅ |
| 模板保留 | 与 stock `mtd10.bin` 相比 0x00..0xcc 仅 `0x04..0x07`(total)、`0x0c..0x0f`(off_strings)、`0x24..0x27`(size_dt_struct)、`0xc4..0xc7`(data len) 不同；root timestamp/description、type/arch/os/compression、strings 表（0x4e）均与 stock 相同；trailer 除 hash 20 B 外为 stock 布局 | ✅ |
| 容量 | data `0x402386`(4.2 MB) ≤ `0x1bffc8c`；`total 0x4026fa` ≤ `0x1c00000`（余 ~24.4 MB；strings 在 0x4024f8..0x402546，在分区内且在 squashfs 数据之后） | ✅ |
| U-Boot 只读 0x800 + strings 能否解析 | ✅ 用仅 `[0,0x800)` + `[0x4024f8,0x402546)` 的 RAM 做 struct 遍历：`fdt_path_offset("/images")`、`fdt_get_subnode(images,"filesystem@1")`、`fdt_getprop("data")` 均成功 → `(0xcc, 0x402386)`；`data` 属性头位于 0xcc 前（前 0x800 内），strings 从 flash `RootfsB_base+0x4024f8` 可读（分区内） | ✅ |
| 与 stock 对比 | stock `mtd10` total=0x19befe6、off_strings=0x19bede4；新 rootfs total=0x4026fa、off_strings=0x4024f8（因为 squashfs 4.2 MB << 原厂 27 MB） | ✅ 合理 |

补充（U-Boot 行为细节，非缺陷，但值得记录）：`load_image` 末尾把 trailer `[kernel_end, kernel_end+0x800)` 读到 `dst+kernel_end`，该区间会覆盖先前读到 `dst+FIT_total+0x100` 的 rootfs 头（stock：rootfs 头 0x438eac 落在 trailer 窗口 0x438a37..0x439237 内）；但此时 rootfs 的 `info[2]/info[3]` 已提取、magic 已校验，`bootm` 只解析 `dst` 处的 kernel FIT（不读 rootfs 头），故无害；新镜像同理（rootfs 头 0x39f2b4 落在 0x39ee3f..0x39f63f 内）。**不影响正确性**。

### 2.3 flag 文件

| 检查项 | 实际 | 结果 |
|---|---|---|
| `flag-A.bin` | 512 B；前 16 B = `00×12 84 2a 39 90`（CRC=`~crc32(00×12)` 独立复算 = `0x842a3990`，BE 存）；后 496 B 全 `0xFF` | ✅ |
| `flag-A` 与原厂 | 前 16 B == stock `mtd1.bin`/`mtd2.bin` 前 16 B；`flag-A.bin + 0xFF×…` 整 512K sha = `28c910a5…` == stock mtd1/mtd2 sha | ✅ |
| `flag-B.bin` | 512 B；前 16 B = `01 01 00×10 de 01 aa 3f`（CRC=`~crc32(01 01 + 00×10)`=`0xde01aa3f`）；后 496 B `0xFF` | ✅ |
| `flag-B` 整分区 sha | `flag-B.bin + 0xFF×(0x80000−512)` sha = `40e51ca7…`，与 `flash_plan.md` 的 `40e51ca7…` 一致 | ✅ |
| 语义 | kernel=rootfs=1 → U-Boot 选 B（kernelB/rootfsB，`root=/dev/mtdblock9`）；A 为 0/0 | ✅（与 boot_format 一致） |

### 2.4 `tclinux_info` 十元组（独立从 stock/新镜像解析）

- A 槽（stock `mtd3`/`mtd6`，未动）：`0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a`
- B 槽（新 `KernelB`/`RootfsB`）：`0x39f1b4,0x1f04,0x39cf3b,0xcc,0x402386`
- 完整：`tclinux_info=0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a,0x39f1b4,0x1f04,0x39cf3b,0xcc,0x402386`（由 U-Boot `build_bootargs(infoA, infoB, bootflag)` 运行时生成；A 五项不变 ✓，B 五项与打包一致 ✓）。

### 2.5 与实现方工具的交叉核对

- `tools/x3_verify_out.py`：`RESULT: PASS`；打印 `KernelB: HDR2 total=0x39f2b4 crc=0x213d7d9 fit_total=0x39f1b4 koff=0x1f04 klen=0x39cf3b image=12634080`、`RootfsB: total=0x4026fa off_strings=0x4024f8 data_off=0xcc data_len=0x402386 bytes_used=4203398`，与独立结果一致。
- `tools/x3_image_pack.py`：**未重跑**（避免覆盖 out/）；静态审阅：其 `pack_kernel` 依赖 stock 模板偏移（0xf4/0xec/0x2024/0x2094/0x209c/0x43e1b0 等），与 stock mtd7 实测一致；容量/输入/回读自检齐全；输出字段与独立解析一致。**未发现与产物矛盾**。
- **未覆盖/弱点**：`x3_verify_out.py` 的“U-Boot 模拟”未建模二次读窗口 `sl=fdt_end+0x800` 与 trailer 覆盖，本审核用独立模拟补足；`check_local_images` 未断言 squashfs 的 `compression/block_size/bytes_used`（见 §5 P1-3）。

---

## 3. C. 审计闭环（对照 audit_1 M1–M10 / audit_2 P0#1–#5、P1 / audit_3 P0-A/B/C、P1）

> 判定：**关闭** = 有落地证据且本轮复核通过；**部分** = 主要项已改、有残留；**未核** = 本轮来不及/无法只读验证；**未关闭** = 仍存在。

### audit_1（M1–M10）
| 项 | 状态 | 说明/证据 |
|---|---|---|
| M1 pack 输入/容量/自检 | **关闭**（残留低） | `x3_image_pack.py` 已含：Image≥4096、dtb magic、squashfs magic+bytes_used 裁剪、`len(sq)>0x1bffc8c`/`>0x1bfff34`、Kernel≤5MiB、Rootfs≤0x1c00000、version≤14、显式 `sys.exit`、打包后回读解析自检（HDR2/CRC/sha1/lzma/rootfs）；`x3_verify_out.py` 断言 lzma 解压==Image、load/entry、bytes_used、tclinux 五元组。**残留**：Image 校验仍弱（仅 ≥4096；无 ARM entry/首指令/大小上限；audit_3 P1#8 部分）。 |
| M2 trailer 0x800 读 | **关闭** | `boot_format.md:54-55` 已改写为“把 kernel FIT trailer…读进 RAM；bootm 解析配置/校验 hash@1 靠这 0x800”；文字与反汇编一致（本轮据 `d_parse.txt` 复核）。 |
| M3 刷写清单 | **关闭** | `flash_plan.md §2.1`（A 槽 sha 前后校验、下载后 sha、写后 `/dev/mtdXro` 整分区 sha、失败即停 flag 不动、order=kernel→rootfs→flagB→flagA、整分区 pad 0xFF）；`write-test` 已实测并记录 §6；`x3_flash.py` 的 `stage1-flag`/`flash` 按此实现（`write_partition` + `check_ro` + `read_shas`）。写序与 audit_1 建议的 rootfs→kernel 不同，但两者都在写 flag 之前完成且逐步读回校验，功能等价（不构成缺陷）。 |
| M4 rootfs 上限 0x1bffc8c | **关闭** | `x3_image_pack.py:258,268` 硬校验 `0x1bffc8c`；`boot_format.md §4.2/§9` 已改。**残留笔误**：`boot_format.md:170` 仍写“并建议再按 0x1bffc8c 收紧”（工具已收紧，文案过时）。 |
| M5 flag byte0/byte1 语义 | **关闭** | `boot_format.md:12` 已明确 byte0 同时决定 kernel/rootfs 槽、byte1 仅上报；`upgrade_format.md` 正文是否同步**未核**（prompt 称文末更正注记）。 |
| M6 双 flag 损坏→回 A | **关闭** | `boot_format.md:12` “两 flag 都坏→全 0→bootflag=0→仍从 A 启动（不是砖）”。 |
| M7 bootflag/验证点 | **部分** | `flash_plan.md §7` 列出 `/proc/cmdline`、`/proc/version`、`/proc/mtd`、`dmesg`、`ip`、`mtd1ro/2ro` 等；`postcheck --mode openwrt` 实际打印 cmdline/uname/version/mtd/ip/bootflag/mount，但**未 dump dmesg、未断言 br-lan 192.168.1.13、未查 mtd1ro**（人工看输出）；`tclinux_info`/`active_flag` 未列为检查项。 |
| M8 文档笔误 | **部分** | 已改：`0x7c..0x7f`、B 重打包 −2856 B、imgread 硬编码 0x81800000、`RE_X3` 下一步；**未改**：`boot_format.md:14` “0x10B”（应 0x10 字节=16B）、`RE_X3.md:19/53/104` CRC “byte-swap 小端存”与 `boot_format.md:71` “大端”表述未统一（数学等价）。 |
| M9 `x3_image_parse.py` 小修 | **未核** | 最终流程不使用该脚本（用 `x3_image_pack.py`/`x3_verify_out.py`）；未逐行核对。 |
| M10 原始只读证据落盘 | **关闭** | `reports/raw/` 存在 `mtd.txt`、`cmdline.txt`、`cpuinfo.txt`、`config.txt`、`factory_mac.txt`、`flags_ro.txt`、`lspci.txt`、`net.txt`、`poweron.txt`、`bootflag.txt`（含命令/时间头）。 |

### audit_2（P0#1–#5、P1）
| 项 | 状态 | 说明 |
|---|---|---|
| P0#1 分区/overlay 方案定稿 | **关闭（按方案 A，非 audit_2 推荐 C）** | `flash_plan.md §0`、`boot_format.md §9` 明确采用方案 A（0x2900000 合法 FIT 头 + squashfs@0x29000cc + mtd9 只读 + tmpfs overlay；持久 overlay 留 M2）；DTS 与产物按方案 A 落地（本轮 DTB/rootfs 复核一致）；容量上限改 0x1bffc8c。方案 C 未采用是范围选择，风险并入 P0-C/同意门禁。 |
| P0#2 端到端 runbook | **关闭** | `flash_plan.md §1–§6`（preflight/阶段/异常/回退/已知限制）。 |
| P0#3 用户知情同意 | **关闭（文档门禁）** | `flash_plan.md §5`（无串口/无自动回退/首启单点/授权）+ §7 再次明确“须用户明确授权后才能执行 stockB/flash 的 `--reboot`”；实际授权为执行前置（非文档可关闭）。 |
| P0#4 原厂 B 槽演练 | **关闭** | `x3_flash.py` 新增 `stockB`：校验当前 stock A（cmdline root=mtdblock5/bootflag=0 + mtd3ro/mtd6ro sha）+ B 槽镜像必须仍是 stock（mtd7ro/mtd10ro sha）→ 写 flagB 到 mtdblock2（读回 40e51ca7）→ 写 mtdblock1（读回 40e51ca7）→ reboot；`flash_plan.md §7` 第 4 步给出验收（root=/dev/mtdblock9、bootflag=1、4.4.115 2023-06-30、telnet/Web）与“必须 rollback 回 A”。 |
| P0#5 OpenWrt DTS/镜像/回退 | **关闭** | DTS：flagA/flagB 可写、其余只读；mtd7/8/9/10 布局；memreserve/usable-range；eth+gdm1+switch+PHY 9..12+MAC；PCIe quirk 110 已入树（patch 存在）；`CONFIG_MTD_BLOCK=y`；`rollback` 已内嵌 A flag 字节（不依赖下载）；镜像已构建（`KernelB.pad`/`RootfsB.pad`/`flag-*.bin`）。**注**：M1 未实现 `platform_do_upgrade`/sysupgrade 写三段，按 `flash_plan` 手工 `--reboot` 流程执行（范围已限定）。 |
| P1#6 坏块/BMT 风险记录 | **关闭** | `flash_plan.md §6`（stock 视角 bad_blocks=0、BMT 未验证、不写尾部、不启用 bmt-v2、写后读回校验）+ `boot_format.md §7`。 |
| P1#7 文档修正 | **部分** | 见 §4 残留清单（`boot_format:14/:157`、`RE_X3:31`/CRC 措辞、`upgrade_format` 正文未核、`port_build` Image 路径 P1-1）。 |
| P1#8 KernelB 读回与 A 槽保护 | **关闭** | `flash_plan.md §2.1` 第 1、7 步写前/写后 `mtd3ro/mtd6ro` sha 校验；`x3_flash.py` `flash` 中同样 `read_shas` 校验 A 槽（grep 显示 186-210 行）。 |
| P1#9 mtdblock 技术注意 | **部分** | `write-test` 实测记录 §6；`flash_plan` 写整分区+读回；`boot_format:157` 仍写 “mtd8 204B 无 mtdblock”（应为 mtdblock8 存在但 0 扇区），`flash_plan` 未提 mtdblock9 对齐限制（方案 A 下 mtd9 只读，不写，OK）。 |
| P2#10 性能承诺 | **关闭（M1 表述）** | `port_build.md §4` 明确“M1 不含 WED/NPU/PPE flowtable；M1 不宣称性能最优”。 |

### audit_3（P0-A/B/C、P1）
| 项 | 状态 | 说明 |
|---|---|---|
| P0-A 缺原厂 B 槽演练 | **关闭** | 同 audit_2 P0#4：`flash_plan.md §7` 第 4 步 + `x3_flash.py stockB`。 |
| P0-B rollback 不支持 OpenWrt | **关闭** | `x3_flash.py::rollback` 先走 SSH：`ssh -i /tmp/x3_ssh_key root@192.168.1.13` 执行 `printf '\x00…' \| dd of=/dev/mtdblock1 bs=512 count=1 conv=notrunc; sync; … /dev/mtdblock2; sha256sum /dev/mtd1ro /dev/mtd2ro; od …`，检查 `SHA_A_FLAG_FULL(28c910a5…)` 在输出中，再 `sync; reboot`；失败才回退 telnet+su。**未加 `--via` 参数**（自动 SSH 优先，满足 audit_3 的“或新子命令/自动”目标）。写 16B 而非 512B：由于 B flag 写过后的 16..512 为 `0xFF`，写 16B 后整分区 == `flag-A sector + 0xFF`，整分区 sha 仍为 `28c910a5…`，读回校验能通过（逻辑自洽）。**前提**：OpenWrt 下 `mtdblock1/2` 映射正确（首启验收项）。 |
| P0-C 无串口/无自动回退+tmpfs overlay 单点 | **部分** | `flash_plan.md §5/§7` 已把“用户明确授权”和“首启验收（overlay/mount/ip/mtd1ro）”写入；但**无独立签字栏**；`postcheck --mode openwrt` 仅打印 cmdline/uname/version/mtd/ip/bootflag/mount，**未 dump dmesg、未断言 `br-lan=192.168.1.13`、未查 `mtd1ro`**（需人工判读）。仍属“文档门禁 + 人工验收”，不是代码强制。 |
| P1#4 root 口令 | **关闭** | `99_x3_setup` hash=`$1$x3salt$TPw89o9hG3WUDpaSGla/50` = `f1ber@dm!n334450`（openssl 独立验证）；注释/`port_build.md §2.3` 已改 X3 口令；X4 口令 hash 不同。 |
| P1#5 `board_config_update/flush` | **关闭** | `99_x3_setup` 已无该两行（全文见 §1.3）；改用 `[ -f /etc/config/... ]` + `uci set/commit`；`/etc/config/system` 由 preinit `config_generate` 生成，`[ -f ]` 成立。 |
| P1#6 首启验收缺项 | **部分** | `flash_plan.md §7` 已列 `dmesg`/`br-lan`/`mtd1ro`/`/sys/class/ieee80211`；`postcheck` 未落地这些断言/dump（见 P0-C）。 |
| P1#7 `check_local_images` 未校验 squashfs 压缩/块/bytes_used | **部分/未达** | `x3_flash.py:61-88`：校验 hsqs、sha1、hdr2_rlen==data_len、data_len；**未**断言 `compression==4 (xz)`、`block_size==0x40000`、`bytes_used==data_len`。`x3_image_pack.py`/`x3_verify_out.py` 已查 bytes_used 与 hsqs；压缩/块大小仅本次审核独立确认（xz/256K）。建议 preflight 加 3 行断言（见 P1-3）。 |
| P1#8 `--image` 校验过弱 | **部分** | `x3_image_pack.py` 仅 `len(img)<4096`；`x3_verify_out.py` 查 `len(img)<100000`；`x3_flash.py check_local_images` 查解压后 `len(im)<4MB` + `load/entry`；**无 ARM entry/首指令/最大尺寸/sha 打印**。本次产物另有独立复核（§1.1）；建议 pack 增 `len>=4MB`、首字 ARM BL/entry 检查与 sha 打印（低风险）。 |
| P1#9 `port_build.md` 产物路径/步骤 | **未关闭（P1-1）** | 仍写“内核：`build_dir/target-*/linux-airoha_en7523/arch/arm/boot/Image`”。**实测该路径在构建结束为 initramfs 变体 25,216,992 B（sha 8005…），不是本次打包用的 12,634,080 B Image（a781…）**；正确路径为 `build_dir/target-arm_cortex-a7_musl_eabi/linux-airoha_en7523/Image`（或 `KDIR/vmlinux`，差 `.notes`）。DTB `.../image-en7523-sr3101fa.dtb`、rootfs `.../root.squashfs` 路径正确；`.pad` 由工具生成（文档已写）；`sysupgrade.bin` 不可用于 X3 已声明。**重建者照文档会拿错内核**（37.9 MB lzma 超 5MiB 或打进 initramfs）→ 必须改。 |
| P1#10 文档口径 | **部分** | 已改：`flash_plan §3`（SSH 回退）、§0 `flag` 整分区 sha（40e51ca7/28c910a5 已验证正确）；**未改**：`boot_format.md:14` “0x10B”、`:157` “mtd8 204B 无 mtdblock”、`RE_X3.md:31` “BL31(LZMA@0x21010?)”、`RE_X3.md` CRC 措辞、`flash_plan.md:77` “华 SSH 不通”（笔误，应“若/或”）；`upgrade_format.md` 正文与文末注记是否同步**未核**；`RE_X3.md §10` 下一步与现状是否一致**未核**。 |
| P1#11 target 级 TEXT_OFFSET/loadaddr 副作用 | **关闭** | `port_build.md §2.1` 备注已明确“参考板 en7523-evb.dts/42x6 仍按旧…42x6/EVB 若也构建需同步…或在设备级拆分”。 |
| P1#12 mt76 补丁独立 apply | **关闭（实质）** | 构建 `BUILD_RC=0`，`mt7915e.ko`/`mt76.ko`/`mt76-connac-lib.ko` 与 `kmod-mt7915e`/`kmod-mt7916-firmware` 均进入 manifest/rootfs；未单独 dry-run apply（未核）。 |
| P1#13 dns 单值 netifd 兼容 | **未核** | 需首启 `uci show`/`ip route` 复核；不阻塞。 |
| P1#14 低优先级脚本项 | **部分/未核** | `download_to_x3` 下载 flag 后仅打印/判非空，未与主机 sha 比对（但写后整分区 sha 兜底）；`write_partition` 仍 `echo WRC=$?` 取 sync 返回码（`stage1/flash` 后续 `check_ro` 兜底）；`preflight` 在 `stage1-flag` 后不可重跑（设计如此，文档未强调）；`postcheck` 依赖主机 `/tmp/x3_ssh_key`。 |
| P2#15 rootfsA/B unit 名 | **未做** | dtc 仍有 2 条 `unit_address_vs_reg` 警告；无害。 |
| P2#16 WiFi MAC | **未做（M2）** | DTS 未写 ra0/rai0 MAC；与 `port_build` M2 一致。 |
| P2#17 timezone/NTP | **未做（可选）** | — |
| P2#18 mtd12..14 措辞 | **不认定为缺陷** | `RE_X3.md` 与 `port_build` 写“UBI gluebi 卷”；audit_3 称“非 gluebi”。核心事实（mtd11 物理 UBI 卷 → gluebi 暴露 mtd12..14，erasesize 0x1f000）与 `/proc/mtd` 一致；未再核 vendor 内核，不列为问题。 |

---

## 4. D. 其它

### 4.1 `port_build.md` 与实际产物
- 大小/sha：`port_build.md` 未记录 out 产物大小/sha（只在 prompt 中给出）；实际实测与 prompt 一致：`Image 12,634,080 (a781…)`、`dtb 7,576 (8bf2…)`、`root.squashfs 4,203,398 (7f46…)`、`KernelB.pad 5,242,880 (3b8e…)`、`RootfsB.pad 29,360,128 (a4ab…)`。
- **路径问题（P1-1）**：`port_build.md §3` 写的内核路径 `arch/arm/boot/Image` 在构建结束时是 initramfs 变体（25,216,992 B，sha `80051db3…`），**不是**打包用 Image；正确为 `build_dir/target-arm_cortex-a7_musl_eabi/linux-airoha_en7523/Image`（=KDIR/Image，12,634,080 B，a781…）。另外 target 目录名是 `target-arm_cortex-a7_musl_eabi`（不是 `+neon-vfpv4`）。
- `port_build.md` 末尾“构建状态：见 `/tmp/x3_build.log`（本文件会随构建结果补记）”未补记构建结果/产物 sha；建议补一行“BUILD_RC=0，产物见 out/build，Image=a781…（KDIR/Image），注意 arch/arm/boot/Image 为 initramfs 变体”。

### 4.2 `out/SHA256SUMS.txt` 覆盖
- 覆盖：`KernelB.bin`、`RootfsB.bin`、`KernelB.pad`、`RootfsB.pad`、`flag-B.bin`、`flag-A.bin`（6 项，全部实算一致 ✅）。
- **未覆盖**：`out/build/*`（`Image`、`en7523-sr3101fa.dtb`、`root.squashfs`、`openwrt.config`、`manifest`、`openwrt-sha256sums.txt`）。其中 `manifest` 由 `openwrt-sha256sums.txt` 覆盖（2c4bbd… ✅），但 **Image/dtb/root.squashfs 无任何顶层 sha 清单**（只有 FIT 内 sha1 + 本审核独立复算）。测试用 `test.txt`/`ffblock.bin`/`zeroblock.bin` **未**列入 SHA256SUMS（正确），但仍混在 `out/`；建议移入 `out/test/` 或删除，并把 `build/*` 纳入 `SHA256SUMS.txt` 或新增 `BUILD_SHA256SUMS.txt`。
- `openwrt-sha256sums.txt` 与 `bin/targets/.../sha256sums` 逐字节相同；7 项均实算通过（initramfs `69c8…`、sysupgrade `7855…`、manifest `2c4b…`、profiles `dced…`、version `280e…`、config.buildinfo `c9c7…`、feeds `fff7…`）；本地仅复制了 manifest，其余 6 个文件不在 `out/build/`（若需独立复核需回构建树取）。
- `openwrt.config` == 构建树 `.config`（149,914 B）✅；`config.buildinfo` 5 行与 `.config` 的 X3 选项一致 ✅。

### 4.3 遗留矛盾/笔误（低优先级）
1. `boot_format.md:14` “写 0x10B”→ 应为 0x10 字节（16 B）。
2. `boot_format.md:157` “mtd8 204B 无 mtdblock”→ 实为 mtdblock8 存在但 0 扇区。
3. `boot_format.md:170` “并建议再按 0x1bffc8c 收紧”→ 工具已按 0x1bffc8c 收紧，文案过时。
4. `RE_X3.md:31` “BL31(LZMA@0x21010?)”→ 已确认 0x21000。
5. `RE_X3.md:19/53/104` “byte-swap 小端存” vs `boot_format.md:71` “大端存”→ 数学等价，建议统一为“CRC 值按大端字节序写在 +12..+15（即 bswap32(C) 小端）”。
6. `flash_plan.md:77` “华 SSH 不通”→ 笔误（“若/或”）。
7. `port_build.md §2.3` “root 口令 md5-crypt hash `$1$x3salt$TPw89o9hG3WUDpaSGla/50`” ✅ 与 `99_x3_setup` 一致（但该 hash 仅在首启 uci-defaults 写入 shadow，rootfs 内 `/etc/shadow` 仍 `root:::`；这是正常 OpenWrt 做法，文档可注明“rootfs 内为默认空，首启写入”）。
8. `port_build.md` 未说明 `arch/arm/boot/Image` 被 initramfs 构建覆盖（P1-1）；未说明 rootfs 缺 wpad（P1-2）。

---

## 5. 问题清单（按严重级别）

| 编号 | 级别 | 问题 | 证据 | 修复建议 |
|---|---|---|---|---|
| **P1-1** | **P1（重建/文档；不阻塞本次刷写）** | `port_build.md §3` 内核路径写 `build_dir/target-*/linux-airoha_en7523/arch/arm/boot/Image`；实际构建结束该路径是 **initramfs 变体**（25,216,992 B，sha `80051db3…`，19:30:55，内嵌 initramfs；`linux-6.18.54/.config` 含 `CONFIG_INITRAMFS_SOURCE`），不是本次打包的 `Image`（12,634,080 B，a781…，`KDIR/Image`）。照文档重建会拿错文件（5MiB 装不下 → pack 拒绝，或误打 initramfs）。 | 本审核 §1.1；`stat`/sha：`arch/arm/boot/Image` vs `KDIR/Image`；`leishen_sr3101fa-kernel.bin` 解压 == a781；`vmlinux.debug` objcopy == KDIR/vmlinux（与 Image 仅 `.notes` 差 77 B） | 改为：“内核 Image = `build_dir/target-arm_cortex-a7_musl_eabi/linux-airoha_en7523/Image`（= `$(KDIR)/Image`，非 initramfs；12,634,080 B，sha a781…）；**不要用** `arch/arm/boot/Image`（构建末尾被 initramfs 构建覆盖为 25.2MB）”。建议在 `out/build/` 放 `IMAGE_SOURCE.txt` 记录来源与 sha。 |
| **P1-2** | **P1（M1 功能/文档）** | rootfs **缺 wpad/hostapd 二进制**：manifest 仅 `hostapd-common`+`iw`+`wifi-scripts`，无 `wpad*`/`hostapd` 包；`/usr/sbin` 无 `hostapd`/`wpad`（只有 `iw`），`/etc/init.d/wpad`/`S19wpad` 存在但无守护进程可起 → **WiFi AP 不可用**（即使 mt7915e probe、`/sys/class/ieee80211` 出现）。`port_build.md`/`flash_plan.md` 仍写“M1 看 mt7915e 是否 probe/WiFi 没起看 dmesg”，未说明“缺 wpad，M1 不会起 AP”。 | manifest 109 项；`find rootfs -iname '*hostapd*' -o -iname '*wpad*'` 仅脚本/JSON、无二进制；`/usr/sbin` 仅 `iw` | 二选一：(a) 若 M1 不验 WiFi：在 `port_build`/`flash_plan` 明写“rootfs 无 wpad，M1 不启 AP；mt7915e probe/固件加载可看 dmesg，AP 留 M2 加 `wpad-basic-mbedtls`”；(b) 若 M1 要验 AP：`DEVICE_PACKAGES` 加 `wpad-basic-mbedtls`（或 `hostapd`）重打包（rootfs 仅 4.2MB，空间充足）。**不阻塞有线/SSH 上机**。 |
| **P1-3** | **P1（预检防线）** | `x3_flash.py::check_local_images` 未断言 squashfs `compression==4 (xz)`、`block_size==0x40000`、`bytes_used==data_len`（audit_3 P1#7 未完全落地）；`preflight` 不会发现“squashfs 压缩/块大小不匹配内核配置”的镜像。 | `tools/x3_flash.py:61-88`；对照 `x3_verify_out.py:146-147` 只查 bytes_used；pack 只查 hsqs/bytes_used | 在 `check_local_images` 的 `sq` 上读 superblock `+20 (comp) == 4`、`+12 (block_size) == 262144`、`+40 (bytes_used) == len(sq)`，失败即 `sys.exit`；并打印 `sha256(KernelB.pad)/sha256(RootfsB.pad)` 留档。本轮产物已独立确认 xz/256K/bytes_used 一致，故仅影响未来重建。 |
| P2-1 | P2（文档） | `boot_format.md` 残留：`0x10B`、`mtd8 204B`、`建议再收紧`；`RE_X3.md` `21010?`、CRC 措辞；`flash_plan:77` 笔误；`upgrade_format` 正文 vs 文末注记（未核）。 | §4.3 | 一次性文档修正。 |
| P2-2 | P2（交付物整洁） | `out/SHA256SUMS.txt` 不含 `build/*`；测试文件 `test.txt`/`ffblock.bin`/`zeroblock.bin` 混在 `out/`；`out/build/openwrt-sha256sums.txt` 只覆盖本地 1/7 文件。 | §4.2 | 增补 `BUILD_SHA256SUMS.txt`（Image/dtb/root.squashfs/config/manifest）；测试文件移至 `out/test/` 或删除；在 `out/README` 说明 `openwrt-sha256sums.txt` 为上游清单副本。 |
| P2-3 | P2（验收脚本） | `postcheck --mode openwrt` 不 dump `dmesg`、不断言 `br-lan=192.168.1.13`、不查 `mtd1ro/2ro`；`flash_plan §7` 是人工清单。 | `x3_flash.py:331-347` | 在 `postcheck` 增加：`dmesg \| grep -iE 'airoha\|mt7530\|mt7915\|pcie\|nand\|squashfs\|overlay\|tmpfs'`、断言 `ip -br a` 含 `192.168.1.13`、`sha256sum /dev/mtd1ro /dev/mtd2ro` == `40e51ca7…`（B 槽）、`mount` 含 `overlay`/`tmpfs`；失败非零退出。 |
| P2-4 | P2（文档/低） | rootfsA/rootfsB 节点无 unit name（dtc 2 条 warning）；`Image` 入口/ARM 校验未在工具中固化；`flash_plan` 写序 kernel→rootfs 与 audit_1 建议 rootfs→kernel 不同（功能等价）；`download_to_x3` 未比对主机 sha（有整分区读回兜底）；`write_partition` 的 `WRC=$?` 取 sync 返回码。 | §3；`x3_flash.py` | 可选改进；不影响本次结论。 |

**无 P0**：本轮未发现会阻断“把 `out/` 现有产物刷到 B 槽”的镜像/产物缺陷；`KernelB.pad`/`RootfsB.pad`/`flag-*.bin` 自洽、U-Boot 读取语义满足、容量充足。**真正的 P0 级风险仍是流程性的**（无串口/无自动回退、首启 tmpfs overlay 单点、原厂 B 槽演练未做、无用户授权）——见 §0 与 `flash_plan.md §5/§7`，不属镜像审核可“修好”的项，需用户明确授权并在执行时按 runbook 把关。

---

## 6. 未核 / 限制（明确声明）

1. **未在设备上做任何写/重启/查询**；所有设备侧行为（U-Boot 实际加载、`bootm` 对 `hash@1`/load/entry 的校验、内核挂载 squashfs、overlay、网口/PHY、NAND 重叠分区注册、WiFi probe）均为离线证据 + 源码/反汇编核对，未动态验证。
2. **未重跑 `x3_image_pack.py pack`**（避免覆盖 `out/`）；以独立解析 + `x3_verify_out.py` 交叉核对替代。
3. **未重跑构建**；构建来源通过构建树现存文件（`KDIR/Image`、`KDIR/vmlinux`、`vmlinux.debug`、`arch/arm/boot/Image`、`leishen_sr3101fa-kernel.bin`、`sysupgrade.bin`、`.config`）与 sha/objcopy/readelf 反推，结论是 out/build/Image == KDIR/Image == OpenWrt FIT 的 lzma 解压。`vmlinux.debug` 与最终 `KDIR/Image` 的时间线（19:14 vs 19:30）通过内容关系确认；未重跑构建验证可复现性（`SOURCE_DATE_EPOCH` 等未核）。
4. `x3_image_pack.py` 的 `pack` 分支仅静态审阅，未实跑；`x3_verify_out.py` 已实跑且与独立结果一致。
5. `postcheck`/`flash`/`stage1-flag`/`stockB` 逻辑为读代码核对，未执行；`stockB` 的“B 槽原厂可启动、telnet/Web 可登录、可在 B 内写回 flag”仍为离线推断（flash_plan §7 已列为演练目标）。
6. 未逐项核 `upgrade_format.md`/`feasibility_mainline.md` 正文与文末更正注记是否全部同步；未核 `x3_image_parse.py`（M9）；未核 `RE_X3.md §10` 与现状。
7. `en7523.dtsi` 中 `uart1`→`1fbf0000` 的映射未展开 dtsi 核对（由 dtc 别名与 stock console/ttyS0 一致性支撑）；vendor `x3_board.dts` 仅作结构对照，未逐节点 diff。
8. 未核 mt76 补丁独立 `patch --dry-run`（构建成功且 kmod 进镜像，实质通过）；未核 `wifi-scripts` 在无 wpad 时的具体报错行为。

---

## 7. 独立验证命令/脚本摘要（可复核）

```bash
# 1) 产物 sha / 大小 / 上游清单
cd x3-owrt && sha256sum out/build/* out/*.bin out/*.pad
diff out/build/openwrt-sha256sums.txt /tmp/x3-ref/openwrt/bin/targets/airoha/en7523/sha256sums   # identical
diff out/build/openwrt.config /tmp/x3-ref/openwrt/.config                                       # identical
# bin 下 7 项 sha 实算：initramfs 69c8…, sysupgrade 7855…, manifest 2c4b…, profiles dced…, version 280e…, config.buildinfo c9c7…, feeds fff7…（全部一致）

# 2) Image 来源/可启动性
readelf -h /tmp/x3-ref/openwrt/build_dir/target-arm_cortex-a7_musl_eabi/linux-airoha_en7523/vmlinux.debug   # Entry 0xc0088000, ARM
arm-…-objdump -d --start-address=0xc0088000 --stop-address=0xc0088014 vmlinux.debug   # bl c01113c0 <__hyp_stub_install>
&# 首 word 0xeb0224ee == 该 bl 编码；Image[0x810070:] == 'Linux version 6.18.54 …'
arm-…-objcopy -O binary -R .reginfo -R .notes -R .note -R .comment -R .mdebug -R .note.gnu.build-id -S vmlinux.debug /tmp/a.bin
sha256sum /tmp/a.bin  # 8e11f7dc… == KDIR/vmlinux；与 out/build/Image 仅差 .notes 区 77 B
# OpenWrt FIT: kernel-1 lzma 解压 == out/build/Image（a781…）；fdt-1 == out dtb；load/entry=0x80088000

# 3) DTB
sysroot/usr/bin/dtc -I dtb -O dts out/build/en7523-sr3101fa.dtb   # 2 条无害 warning；逐项见 §1.2
# totalsize==7576==len；memreserve/usable/memory/NAND 12 分区/flags/RW/eth/switch/PHY/MAC/pcie/serial 核对

# 4) rootfs
LD_LIBRARY_PATH=…/squashfs-tools-bin/usr/lib… unsquashfs -s out/build/root.squashfs
# xz / block 262144 / bytes_used 4203398 == len / v4.0 / 848 inodes / comp=4 / block_log=18
unsquashfs -d /tmp/audit4/rootfs out/build/root.squashfs   # rc=2 仅因非 root 无法建 /dev/console；563 files/88 dirs/196 symlinks
openssl passwd -1 -salt x3salt 'f1ber@dm!n334450'   # $1$x3salt$TPw89o9hG3WUDpaSGla/50  == 99_x3_setup HASH
openssl passwd -1 -salt x3salt 'f1ber@dm!n335590'   # 不同（排除 X4 口令）
diff rootfs/etc/dropbear/authorized_keys /tmp/x3_ssh_key.pub   # identical
# 99_x3_setup 无 board_config_update/flush；/etc/rc.d/S19dropbear；/etc/config/{dhcp,dropbear,firewall} 无 network/system；preinit 82_config_generate + S10boot

# 5) 独立镜像/打包核验（自写，不复用实现方代码）
python3 /tmp/audit4/final_check.py     # RESULT: PASS（77 项 PASS / 0 FAIL；HDR2/FIT/rootfs/flags/lzma/sha1/tclinux_info/容量/U-Boot 读窗口模拟）
python3 tools/x3_verify_out.py         # RESULT: PASS；输出与独立核验一致

# 6) 关键数值
KernelB.bin 0x39f2b4 (3,797,684)  KernelB.pad 0x500000  sha 3b8ee0e3…fe7008
RootfsB.bin 0x4026fa (4,204,282)  RootfsB.pad 0x1c00000 sha a4ab6f2a…d30ba
HDR2 total 0x39f2b4 crc 0x0213d7d9 klen 0x39cf3b rlen 0x402386
FIT total 0x39f1b4 off_str 0x39ef94 size_str 0x6c size_struct 0x39ef5c fdt@1 (0xf4,7576) kernel@1 (0x1f04,0x39cf3b) tail 0x1b4
Rootfs FIT total 0x4026fa off_str 0x4024f8 size_str 0x4e size_struct 0x4024c0 data@0xcc len 0x402386 bytes_used 0x402386 tail 0x1b4
tclinux_info B 五元组 0x39f1b4,0x1f04,0x39cf3b,0xcc,0x402386；A 五元组（stock）0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a
flag-A 00×12 84 2a 39 90 | flag-B 01 01 00×10 de 01 aa 3f；整 512K pad sha A=28c910a5… B=40e51ca7…
```

**最终判定：镜像/产物层 PASS，可进入上机流程；上机前按 `flash_plan.md §5/§7` 取得用户明确授权，先 `preflight`，建议先 `stockB` 演练；P1-1/P1-2/P1-3 属文档/重建/预检改进项，不阻塞本次已构建产物的刷写。**
