# 雷神 X3 OpenWrt 移植 —— 构建与改动记录（M1）

> 目标：把 OpenWrt 主线（6.18 内核）跑在 X3（EN7523，2×A53 AArch32）上，**刷到 B 槽**（A 槽原厂保留）。
> 路线：OpenWrt 主线 + 参考工程 `realldz/econet-42x6-openwrt` 的 EN7523 补丁/板级支持（同为 EN7523 + 4×GE + MT7916）；详见 `feasibility_mainline.md`（含 audit 更正注记）。

## 1. 源码树与基线
- OpenWrt 固定提交：**`9b95be917b2804cf877ca05c078175b37a3a95bf`**（2026-10-02，kernel 6.18.54；参考工程 `scripts/pin.env` 指定；其补丁按该提交上下文生成）。
- 构建树：`/tmp/x3-ref/openwrt`（git shallow fetch 该提交；已 `scripts/apply-overlay.sh` 应用参考工程 overlay：`openwrt/patches/0001..0005` + `openwrt/overlay/`，含 `930-42..930-52`、`100-ARM-airoha-set-TEXT_OFFSET-2MiB`、`110-PCI-quirk-airoha-EN7523-root-complex`、`202-29/30`、`610`、mt76 LED 补丁、默认 EEPROM 安装等）。
- 主机依赖：`x3-owrt/env.sh`（PATH/CPATH/LIBRARY_PATH 指向 `x3-owrt/sysroot`：dtc/swig/gawk/bison/flex/m4/help2man/ncurses 等，apt 下载解包，无 sudo）。
- 构建日志：`/tmp/x3_build.log`；`make download` 用共享 dl 缓存 `/tmp/x3-dl-cache`（symlink `dl`）。

## 2. X3 相对参考板（vGP-42X6V1）的改动
### 2.1 内核/镜像参数
| 项 | 参考板 42x6 | X3（本树） |
|---|---|---|
| `TEXT_OFFSET`（patch `100-ARM-airoha-set-TEXT_OFFSET-2MiB.patch`） | `0x00208000` | **`0x00088000`**（`_text` 物理 = 0x80000000+0x88000 = 0x80088000，2MiB 对齐要求满足：PHYS_OFFSET=0x80000000 ✓） |
| FIT `loadaddr`（`target/linux/airoha/image/Makefile`，target 级） | 0x80208000 | **`0x80088000`**（X3 tcboot 把 FIT 加载到 0x80088000；U-Boot 用 FIT `load/entry=0x80088000`） |
| `/memreserve/` + usable-range | `0x80000000 0x200000` + usable `0x80200000 0x1fe00000` | **`/memreserve/ 0x80000000 0x88000`**；DTS `linux,usable-memory-range = <0x80088000 0x1ff78000>`；memory `0x80000000 0x20000000`（512MB） |
| 备注 | 参考板 `en7523-evb.dts`/42x6 仍按旧 0x80208000 逻辑——本次只构建 X3；`TEXT_OFFSET`/loadaddr 是 **target 级**改动，42x6/EVB 若也构建需同步 memreserve/usable-range 与 loadaddr（或在设备级拆分）。 |

### 2.2 板级 DTS：`target/linux/airoha/dts/en7523-sr3101fa.dts`
- `compatible = "leishen,sr3101fa", "airoha,en7523"`；model `Leishen X3 (SR3101FA)`；`serial0=&uart1`（ttyS0）。
- **Ethernet**：`ethernet@1fb50000`（FE/QDMA0/1/GDMP，reset/irq/memory-region 同参考板）+ **GDM1**（internal fixed-link 10000）+ `switch@1fb58000`（`airoha,en7523-switch`，MT7530 兼容）4 个用户口 lan1..lan4（PHY 9..12）+ CPU port 6；`/reserved-memory` 加 `qdma0_buf@87000000 0x2000000`、`qdma1_buf@89000000 0x1000000`。
- **MAC（来自 `/fhdata/factory_conf`，实测）**：gdm1/eth0=`f0:11:22:33:44:50`；lan1=`…:30`、lan2=`f0:11:22:33:44:61`、lan3=`…:52`、lan4=`…:53`（DTS 用 `mac-address` 固定；WiFi ra0=`f0:11:22:33:44:60`、rai0=`…:38` 暂未写进 DTS，M1 后补）。
- **PCIe**：`&pcie0`/`&pcie1` 均 `okay`（X3 `lspci`：00:00.0=14c3:0810、00:01.0=14c3:0811 root ports；01:00.0=14c3:7906、02:00.0=14c3:790a = MT7916 主/HIF；`kmod-mt7915e` + `kmod-mt7915-firmware`/`kmod-mt7916-firmware` + 默认 EEPROM 补丁）。
- **NAND 分区**（`&nand partitions`，**与 stock `/proc/mtd` 同序同址同长**；M1=12 个 mtd0..mtd11；**M2 起 13 个 mtd0..mtd12**：新增 rootfs_data@0x3000000+0x1500000（rw），config 由 mtd11 变 mtd12；stock A 视图不变）：
  mtd0 boot 0x0+2M；mtd1 flagA 0x200000+512K（**可写**，远程回 A 用）；mtd2 flagB 0x280000+512K（**可写**）；mtd3 KernelA 0x300000+5M；mtd4 RootfsA_Header 0x800000+0xcc；mtd5 RootfsA_Data 0x8000cc+0x1bfff34；mtd6 RootfsA 0x800000+0x1c00000；mtd7 KernelB 0x2400000+5M；mtd8 RootfsB_Header 0x2900000+0xcc；**mtd9 RootfsB_Data 0x29000cc+0x1bfff34**（U-Boot `root=/dev/mtdblock9` 指向它）；mtd10 RootfsB 0x2900000+0x1c00000；mtd11 **rootfs_data 0x3000000+0x1500000（M2 起；rw；JFFS2 持久 overlay；与只读 mtd9/mtd10 尾部重叠）**；mtd12 config 0x4500000+0x2b00000（M1 时是 mtd11）。除 flagA/flagB/rootfs_data 外全部 `read-only`。stock 的 mtd12..14 UBI gluebi 卷不定义；不写 config 之后/尾部 16MB。
- **未包含**（M1 刻意精简）：PON/optical、I2C0/EN7571、pinctrl/LED/按键（无需 GPIO 即可起网口/PCIe/NAND/UART；参考板的 pinctrl/LED 作为 M2 可选）。
- 注意：参考板 DTS 的 `&delete-node/ &gpio0/&gpio1`、`&scu { compatible ..., "syscon" }`、system-controller/pinctrl 仅用于 PON/LED；X3 最小 DTS 未加（`&scu` reset cells 直接用 en7523.dtsi 的兼容）。

### 2.3 镜像/包/首启配置
- `target/linux/airoha/image/en7523.mk`：新增 `Device/leishen_sr3101fa`（VENDOR Leishen、MODEL `X3 (SR3101FA)`、DTS `en7523-sr3101fa`、SUPPORTED `leishen,sr3101fa`、`DEVICE_PACKAGES := kmod-mt7915e kmod-mt7915-firmware kmod-mt7916-firmware wpad-basic-mbedtls`）。**注意**：`make defconfig` 不会自动把 `DEVICE_PACKAGES` 里的 `wpad-basic-mbedtls` 置 `CONFIG_PACKAGE_...=y`（只生成 `CONFIG_DEFAULT_...`）；需显式 `echo 'CONFIG_PACKAGE_wpad-basic-mbedtls=y' >> .config` 再 `make defconfig`（已在 `.config` 中，见 `out/build/openwrt.config`）。
- `target/linux/airoha/en7523/base-files/etc/board.d/02_network`：`leishen,sr3101fa` 与 42x6 同 case → `ucidef_set_interface_lan "lan1 lan2 lan3 lan4"`（DSA 用户口，conduit eth0 不进 br-lan）。
- `.../base-files/etc/config/wireless`：**烘入的 WiFi 配置**（`X3`/`X3_5G`/`change-me-wifi`/MAC/ch9+ch153；源=`out/build/wireless.x3.conf`，sha `5740da7b…`；实测可用；`wifi config` 不覆盖）。
- `.../base-files/etc/uci-defaults/99_x3_setup`：LAN `192.168.1.13/24`、网关/DNS 192.168.1.1（避开网关 192.168.1.1）、DHCP 关、hostname `x3`。
- `.../base-files/etc/dropbear/authorized_keys`：主机 ed25519 公钥（私钥 `/tmp/x3_ssh_key`）→ 可 `ssh -i /tmp/x3_ssh_key root@192.168.1.13`；root 口令设为 **`f1ber@dm!n334450`**（X3 原厂 root/su 口令；md5-crypt hash `$1$x3salt$TPw89o9hG3WUDpaSGla/50`；便于串口/应急 SSH；Web 不适用）。
- `target/linux/airoha/en7523/config-6.18`：参考板 0003 已开 `CONFIG_MTD_BLOCK=y`、`NET_DSA_MT7530=y/MMIO`、`PINCTRL_AIROHA_EN7523` 等；`CONFIG_MTD_SPLIT_FIT_FW=y`（本 DTS 分区无 denx,fit 子节点，不触发 split；**M1=tmpfs overlay；M2=显式 `rootfs_data` 分区 + JFFS2 持久 overlay**）。
- `.config` 种子：`CONFIG_TARGET_airoha=y`、`CONFIG_TARGET_airoha_en7523=y`、`CONFIG_TARGET_airoha_en7523_DEVICE_leishen_sr3101fa=y`、`CONFIG_TARGET_ROOTFS_SQUASHFS=y`、`CONFIG_KERNEL_DEVTMPFS=y`、`CONFIG_KERNEL_DEVTMPFS_MOUNT=y`；`make defconfig` 后自动带 `kmod-mt7915e`、dropbear 等。

## 3. 构建命令与产物
```bash
source x3-owrt/env.sh
cd /tmp/x3-ref/openwrt
make defconfig
make -j3       # 日志 /tmp/x3_build.log
```
产物（预期路径，构建完成后核对）：
- `bin/targets/airoha/en7523/openwrt-airoha-en7523-leishen_sr3101fa-*.bin`（OpenWrt 自己的 FIT 镜像；不直接用于 X3——我们只用其中的 Image/dtb/rootfs）。
- 内核：**`build_dir/target-*/linux-airoha_en7523/Image`**（12,634,080 B，sha `a7814940…`；ARM32 可启动 Image，含 TEXT_OFFSET=0x88000）。⚠ **不要用** `build_dir/.../linux-6.18.54/arch/arm/boot/Image`：initramfs 构建会把它覆盖为约 26 MB 的另一个 Image（当前 26,265,568 B）。`KDIR/vmlinux` 是 12,634,080 B raw（与 Image 仅差 `.notes`；59,760,260 B 是 `vmlinux.debug` 调试 ELF；`linux-6.18.54/vmlinux` 为 73,940,612 B），`_text`/entry=`0xc0088000`。
- DTB：`build_dir/target-*/linux-airoha_en7523/image-en7523-sr3101fa.dtb`（audit-3 核对的实际路径；`arch/arm/boot/dts/airoha/` 下为符号链接/源）。
- rootfs：`build_dir/target-*/linux-airoha_en7523/root.squashfs`（xz、256K block、`bytes_used`=文件长；**M2 最终 5,126,738 B，sha `30b0a1c9…`**，含 wpad + LuCI/中文 + uhttpd/rpcd + admin 登录 + flow offload + noscan；sysupgrade.bin 内也含 squashfs）。
- `bin/targets/airoha/en7523/`：`openwrt-airoha-en7523-leishen_sr3101fa-squashfs-sysupgrade.bin`、`-initramfs-kernel.bin`、`*.manifest`、`sha256sums`（OpenWrt 自己的 FIT 产物，不直接用于 X3；X3 用 `out/KernelB.pad`/`RootfsB.pad`）。
- 然后 `x3_image_pack.py pack --image Image --dtb image-en7523-sr3101fa.dtb --squashfs root.squashfs --tpl-kernel x4-re/x3_dump/mtd7.bin --tpl-rootfs x4-re/x3_dump/mtd10.bin --outdir out`（工具已同时生成 `KernelB.pad`(5MiB)/`RootfsB.pad`(0x1c00000)/flag-A/flag-B/SHA256SUMS）；再用 `tools/x3_verify_out.py` 校验并通过。

## 4. 已知/待办
- **M1 不含 WED/NPU/PPE flowtable**：X3 原厂有 WHNAT/WED/NPU/PPE（`/var/poweron.log` 见 `HWNAT … sram_foeNum:512, dram_foeNum:16384`、`wed_slot_map`）；主线 6.18 目前无 WED/NPU（PR #20104 open），PPE 有线 offload 留 M2；**M1 不宣称"性能最优"**。
- **rootfs overlay**：M1 为 tmpfs（重启丢运行时配置）；**M2 已实现持久 overlay**——DTS 显式 `rootfs_data` 分区 @0x3000000..0x4500000（rw；21MiB）+ 内核 `JFFS2_FS=y`；fstools 首启 `jffs2_switch`（tmpfs→JFFS2 pivot），之后 `overlayfs:/overlay`；**不需要**方案 C 的 mtd9 重排/mtdsplit/UBI（不动 U-Boot/镜像格式/rootfs 布局；audit-4/5 已静态核 fstools/JFFS2/mtd 逻辑）。重刷 RootfsB.pad 会清空 overlay（0x3000000..0x4500000 变 0xFF）。
- **WiFi**：M2 起 radio0 加 `noscan='1'`（2.4G HE40 抗 OBSS；实测 `iw dev phy0-ap0 info` 是否 40MHz；若异常回退 `noscan=0`）；wpad-basic-mbedtls 已装；**已烘入 `/etc/config/wireless`**（实测配置：SSID `X3`/`X3_5G`、psk2、key `change-me-wifi`、BSSID `f0:11:22:33:44:60`/`:38`、ch9/HE40 + ch153/HE80、country CN、network lan）；mt7915e 默认 EEPROM 可 probe（不设 MAC 会随机；烘入配置后 BSSID 固定）；**首启即自动起 AP，客户端自动重连**（实测 2.4G `02:88:99:aa:bb:cc` authorized；5G `d6…`/`f6…`/`c6…` authorized，VHT 80MHz NSS2 tx 585/rx 650 Mbps）；2.4G 因邻频 OBSS 回退 20MHz；`/lib/wifi/mac80211.uc` 的 `radio_exists(path)` 保留烘入配置（`wifi config` 空操作）。
- **已验证**：`en7523.dtsi` 的 `&scu` reset cells 足够（不加 syscon）；`ethernet@1fb50000` 无 PON/GDM2 时 probe 干净（M1/M2/M3b 实测）；MT7530 DSA 端口标签 lan1..lan4（M1/M2/M3b 实测）；NAND 13 分区重叠表（M2/M3b 实测：rootfs_data mtd11、config mtd12；JFFS2 overlay 首启/二启正常）；M3b（fork 6.18.64 + WED/NPU/OpenNPU v8 + iperf3 + WiFi AP 修复）01:41 上机、33/33×2（`flash_exec_log §8`）。未实测：路由/NAT 首流 PPE/WED 加速、受控 WiFi 吞吐、UART 20MHz、STA（AP-only）。
- 构建状态：**多轮增量构建成功**——`/tmp/x3_build.log`（第一轮 `BUILD_RC=0`，19:31）、`/tmp/x3_build3.log`（加 wpad 后 `BUILD3_RC=0`，19:54）；最终产物与 sha 见 `reports/README.md` §2、`RE_X3.md` §12。
