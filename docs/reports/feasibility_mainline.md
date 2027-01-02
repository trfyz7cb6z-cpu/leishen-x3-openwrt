# 雷神 X3（FiberHome SR3101FA_R1A / EcoNet EN7523 系 EN7562CT）OpenWrt 主线可行性评估

> 版本：v0.1（2026-12-30 17:3x，初稿；证据截至当次只读/离线核查）
> 范围：OpenWrt master（本地树 commit `218fac3`，2026-12-29，`target/linux/airoha` 200 个 patches-6.18，内核 6.18.71）下，EN7523 的以太网/交换/Wi‑Fi/外设/启动链可行性、缺口与路线建议。
> 只读约束：未修改 `x3-owrt/openwrt`，未运行 `make`；对 X3（192.168.1.13）只做了只读 telnet 查询；未使用 REA MCP。
> 标注：**【已验证】**=有源码/文件/命令/实机输出直接证据；**【推断】**=由证据链推出但未在 X3 上直接验证；**【未知】**=尚无证据。

---

## 0. 结论先行（给 lead 的决策摘要）

**推荐路线：主线 OpenWrt 6.18 + “EN7523 以太网补丁集”作为第一里程碑（4×GE + MT7916 Wi‑Fi 6，先不做 WED/NPU offload）；WED/NPU 硬件 offload 列为第二阶段（依赖社区外部内核树 airoha_kernel + 尚未合并的 OpenWrt PR #20104），不阻塞第一里程碑。混合方案（厂商 4.4 内核 + OpenWrt 用户态）不作为首选。**

核心理由（证据见后文）：

1. **主线已经有同 SoC 的实机成功先例（不是纸面推演）**：【已验证】`realldz/econet-42x6-openwrt`（Econet vGP‑42X6V1，Airoha **EN7523/EN7529CT**，2×A53 AArch32，512MB，128MB SPI‑NAND，MT7916 `14c3:7906`+`14c3:790a`，4×GbE 走片内 MT7530 兼容交换）在 Linux 6.18 上跑通：4 口 PHY 9/10/11/12 全部 probe、1Gbps 链路、DSA `lan1..lan4`、MT7916 双频 up（20dBm）、客户端关联并跨空口/有线转发、sysupgrade 写入 B 槽重启保配置。时间：2026‑10 ~ 2026‑12。
2. **X3 的“有线”本质与参考板同构**：【已验证】X3 实机 `br0` = `eth0..eth3` + Wi‑Fi；`eth` 的 `/proc/net/dev` 计数与 `eth3` 完全相等（`netlink` 同源）→ **`eth` 是 GDM1/FE MAC（DSA conduit），`eth0..eth3` 是片内 MT7530 兼容交换的 4 个口**（vendor 非 DSA 实现成 4 个 netdev）；当前链路插在 **LAN4=eth3**（FDB 中网关/客户端 MAC 全在 port 4=eth3）。`/var/deviceinfo`：`port_num=4`、`usb_num=0`；所以 X3 **没有独立 2.5G WAN、也没有 5 口 switch**（任务原始描述中“eth=2.5G/HSGMII 上联”的判断在实测上不成立；vendor DT 的 `pon_hsgmii`/`sgmii_p0/p1/u0` 是 PON/USB/PCIe 侧 serdes，X3 当前未用）。X3 是 xPON ONU 形态（`product_name=xPON ONU`，`onu_type=4`，`pon_mode=6`），但现在只作有线回传 AP/桥接使用，PON 可先不做。
3. **主线上游（6.18.71）确实不支持 EN7523 以太网/交换/WED**：【已验证】`drivers/net/ethernet/airoha/airoha_eth.c` 的 `of_airoha_match` 只有 `airoha,en7581-eth` / `airoha,an7583-eth`；`mt7530-mmio.c` 有 `econet,en7528-switch` 但无 en7523；`drivers/net/ethernet/airoha/` 无 `airoha_wed.c`；mt76 的 WED/NPU 只服务 MediaTek WED 与 MT7996。**但这些缺口已有可用的社区实现**，不是从零写驱动。
4. **可直接复用的社区实现有两条，成熟度不同**：
   - **A（推荐第一里程碑采用）**：`realldz/econet-42x6-openwrt` 的补丁集 —— `930-42..930-51`（来自 `Sirherobrine23/airoha_kernel` `airoha_en7523_all`，其中 X3 有线只需要 **930‑42 / 930‑43 / 930‑45**，930‑44 LED 可选；930‑46..51 是 PON/USB serdes，X3 不需要） + `110` PCIe root‑complex quirk（14c3:0810/0811，MT7916 DMA 必需） + `TEXT_OFFSET`/`loadaddr` 适配 + OpenWrt 设备 profile/DTS。该工程已实机验证 4×GbE + MT7916。
   - **B（第二阶段/性能目标）**：`Sirherobrine23/airoha_kernel`（外部内核树；`airoha_eth.c` 已含 `airoha,en7523-eth`，并新增 `airoha_wed.c` 支持 `airoha,en7523-wed`，`en7523_wed_data.pcie_base={0x1fa91000,0x1fa92000}`；另有 `airoha_tso.c`、`airoha_ppe`/NPU 改） + OpenWrt **PR #20104**（`airoha: Add many devices and enable drivers and draft xPON driver`，**2026‑12‑25 仍 open，mergeable=False/dirty**）里的 mt76 补丁：`170-mt76-airoha-wed.patch`（648 行，把 WED 接到 Airoha provider，MT7615/7915 发送 offload）、`0300`（MT7916 WED 的 CTXD/TX flow control）、`0301`（1299 行，mt7915 的 NPU offload，新增 `mt7915/npu.c`）、`0302`（WED 默认开）、`006`（DT 指定 EEPROM 文件）等。**这条线在 2026‑12‑30 仍处于活跃开发（当日还有 en7523 QDMA/QoS 修复提交），未合入 OpenWrt 主线，且 PR 不携带内核补丁（依赖外部内核树或另行移植）。**
5. **“性能最优：主线 6.18 + mt76 + 硬件 offload”要分两层看**：
   - **Wi‑Fi 侧 WED/NPU**：主线 6.18 原生对 MT7916 + EN7523 **无 WED**；只有走路线 B 才能上。参考工程 A 没有 WED/NPU，MT7916 走正常 mac80211 数据路径；其文档给出的端到端吞吐只有 **200–400 Mbps（手测、非 benchmark）**，并明确“hardware offload 未测试”。因此若目标是“性能最优”，需要为路线 B 预留时间/风险。
   - **有线侧 PPE flowtable offload**：`airoha_ppe` 在主线支持 flowtable 硬件 offload（面向 EN7581/AN7583）；930‑45 给 EN7523 配了 `num_ppe=1 / ppe_sram_entries=512 / ppe_dram_entries=16K`、PPE SRAM CPU 配置等；但参考工程明确 `ppe_stats_entries=0`、**未做硬件 offload 测试**，X3 上是否可用属于【未知】，需要单独验证（`nft` flowtable + `airoha_ppe` debugfs/计数）。
6. **启动链**：X3 原厂 U‑Boot 支持 **HDR2(0x100)+FIT** 且 `bootcmd` 的 `imgread` 可用（`bootcmd=flash imgread 0xC0000 2048;bootm`，字符串有 `/dev/mtdblock5 ro`、`/dev/mtdblock9 ro`、`bootflag==%d --> booting from Main Image/Second image`），因此**主线内核可以打成同样的 HDR2+FIT 由原厂 U‑Boot 加载**，不需要改 U‑Boot；但有两个 X3 特有的硬约束：
   - **加载地址**：X3 厂商 FIT `kernel@1` 的 `load=entry=0x80088000`（不是参考板/EVB 的 0x80208000，也不是 OpenWrt 当前 image/Makefile 的 0x80200000）。主线 ARM32 内核必须用 **`TEXT_OFFSET=0x88000`**（`_text` 物理 0x80088000、`PHYS_OFFSET=0x80000000`，且 TEXT_OFFSET 必须以 0x8000 结尾满足 `head.S` 的 2MiB 对齐检查），FIT 的 `load/entry` 也要写 0x80088000；同时 DTS 保留 ATF（vendor DT：`/memreserve/ 0x80000000 0x40000`，建议保守保留到 0x80088000）且 `memory=0x80000000 0x20000000`。
   - **rootfs 设备**：U‑Boot 把 `root=/dev/mtdblock5`（A 槽）或 `/dev/mtdblock9`（B 槽）写进 cmdline；因此主线 DTS 的 MTD 编号必须让 **mtdblock9 = OpenWrt rootfs**，或保留厂商分区布局（mtd9=RootfsB_Data @0x29000cc，只读非对齐，主线上允许但会是只读分区）。详见 §7。
7. **Wi‑Fi 主线完全没有问题**：【已验证】`14c3:7906` 匹配 `mt7915_pci_device_table`（WF/主设备，mt7915e 驱动），`14c3:790a` 匹配 `mt7915_hif_device_table`（HIF2 companion）；驱动包 `kmod-mt7915e`，但**必须同时安装 `kmod-mt7915-firmware` 和 `kmod-mt7916-firmware`**（两套 wa/wm/rom_patch，参考工程踩过坑）。EEPROM：X3 EFuse 大概率为空 → 走 `mt7916_eeprom.bin` 默认 bin 回退；**OpenWrt 的 mt76 包当前不安装 `*_eeprom*.bin`**（参考工程用 `0004-package-mt76-install-default-eeprom-bins.patch` 修；PR #20104 用 `006-mt76-eeprom-allow-eeprom-file-from-dt.patch` 允许 DT 指定 EEPROM 文件）。MAC：X3 目前 `eth`/`eth0`/`br0`=f0:11:22:33:44:50，`ra0`=f0:11:22:33:44:60，`rai0`=f0:11:22:33:44:68，`eth3`=f0:11:22:33:44:63（live）；X3 的 U‑Boot 默认 env 里 `ethaddr=00:AA:BB:01:23:40` 是占位值（cmdline 也是它），**不能像参考板那样从 U‑Boot env 取真 MAC**；需要在 DTS/预初始化脚本里用固定 MAC（本机）或从 `/fhconf` 厂商配置读取。
8. **不推荐混合方案（厂商 4.4 内核 + OpenWrt armv7 用户态）**：X3 厂商 4.4.115 内核无 nftables（X3 rootfs 用 iptables/ebtables）、老 Buildroot 用户态、无 devtmpfs/cgroup 新接口保证；OpenWrt 用户态（musl/procd/netifd）与 4.4 的兼容需要大量适配，且无法用主线 mt76/新 hostapd（vendor Wi‑Fi 是 4.4 的 `mt7916_ap`，用户态 ra0/ra1 是 vendor 私有接口管理，非 nl80211 标准 wpa_supplicant 路径，参考 X4 的 hybrid 是 BCM 有 cfg80211 才成立）。它最多是“主线彻底失败”的兜底，而主线已被同 SoC 参考工程证明可行；建议不投入。

**一句话结论**：**走主线；第一里程碑用参考工程 A 的补丁集把 X3 做成“4×GE DSA 交换 + MT7916 Wi‑Fi 6 + 槽 B 可回退”的可用 OpenWrt；WED/NPU/PPE offload 作为第二阶段，视 lead 对性能与风险预算决定是否引入 airoha_kernel/PR #20104；混合方案不推荐。**

---

## 1. 证据与方法（可复核）

| 类别 | 来源 |
|---|---|
| OpenWrt 源码 | `<workspace>/x3-owrt/openwrt`（commit `218fac3ebf7d68c9277de724252215edafa3085f`，2026‑12‑29；shallow depth=1；`target/linux/airoha` 200 patches；`target/linux/generic/kernel-6.18`：`LINUX_VERSION-6.18 = .71`） |
| 上游内核 | 下载 `linux-6.18.71.tar.xz`（kernel.org）解压到 `/tmp/x3-feas/linux-6.18.71`；关键文件：`drivers/net/ethernet/airoha/*`、`drivers/net/dsa/mt7530*.c`、`drivers/net/wireless/mediatek/mt76/*`、`drivers/clk/clk-en7523.c`、`drivers/pinctrl/mediatek/pinctrl-airoha.c`、`drivers/spi/spi-airoha-snfi.c`、`drivers/watchdog/airoha_wdt.c`、`drivers/thermal/airoha_thermal.c`、`drivers/pci/controller/pcie-mediatek*.c`、`drivers/phy/phy-airoha-pcie.c`、`drivers/mtd/mtdpart.c` |
| 社区参考工程 | `https://github.com/realldz/econet-42x6-openwrt` 克隆到 `/tmp/x3-feas/econet-42x6`（HEAD 2026‑12‑24；README、`docs/*.md`、`openwrt/overlay/target/linux/airoha/...`、`openwrt/patches/0001..0005`）。它 pin OpenWrt `9b95be91`（2026‑10‑02，143 个 airoha patches，内核 6.18.54/6.18.x），与我们的树差约 3 个月/57 个 patches。 |
| OpenWrt PR #20104 | `/tmp/x3-feas/pr_files_*.json`（GitHub API `/pulls/20104/files`，288 文件，+117863/−714；`/pulls/20104`：open、mergeable=false/dirty、base `openwrt:main 20ce293`、head `Sirherobrine23:main faefb633`、updated 2026‑12‑25）；PR 的 `target/linux/airoha/dts/en7523.dtsi`（+1137/−51）、`en7523/config-6.18`、`image/en7523.mk`、mt76 补丁等 |
| 社区内核树 | `https://github.com/Sirherobrine23/airoha_kernel`（branch `airoha_all`；最近提交 2026‑12‑30 `clk: airoha: enable slic clock on scu`、2026‑12‑27 `net: airoha: en7523: fix QDMA LMGR DRAM mode, WAN multicast, and QoS aging`）；`drivers/net/ethernet/airoha/` 含 `airoha_eth.c`（9687 行，`of_match` 含 `airoha,en7523-eth`）、`airoha_wed.c`（1847 行，含 `en7523_wed_data`/`airoha,en7523-wed`）、`airoha_tso.c`、`airoha_xpon.c` 等。 |
| X3 离线材料 | `<workspace>/x4-re/x3_dump/`：`mtd0..mtd11` 备份、`x3_rootfsA/`；`/tmp/x3-feas/vendor.dts`（由 mtd3 的 FIT 内 fdt@1 用 dtc 解出，7983B）；`/tmp/x3-feas/kernA.fit`、`/tmp/x3-feas/uboot.bin`（mtd0 中 LZMA U‑Boot 解压，272508B）；`x3-owrt/RE_X3.md` |
| X3 实机（只读） | 192.168.1.13 telnet root：`/proc/net/dev`、`/sys/class/net/*`、`/proc/mtd`、`/proc/cmdline`、`/var/poweron.log`、`/var/deviceinfo`、`/fhconf`、`/fhdata`；**未**做任何写操作/重启 |
| 未使用 | REA MCP（按约束）；未运行 OpenWrt 编译、未改 openwrt 树 |

> 说明：`/tmp/x3-feas` 是本次研究的临时目录（不在交付路径内），关键产物可随时重跑/重下；报告正文已内嵌关键数字与引文。

---

## 2. OpenWrt airoha/en7523 现状核对（本地树）

### 2.1 target 级

| 项 | 事实（文件/行） | 判断 |
|---|---|---|
| SUBTARGETS | `target/linux/airoha/Makefile`：`SUBTARGETS:=en7523 an7581 an7583 an7589`，`KERNEL_PATCHVER:=6.18`，`FEATURES:=dt dt-overlay squashfs nand ramdisk gpio` | EN7523 是正式子目标 |
| target.mk | `target/linux/airoha/en7523/target.mk`：`ARCH:=arm`、`CPU_TYPE:=cortex-a7`、`KERNELNAME:=Image dtbs`、`FEATURES+=source-only`；BOARDNAME "EN7523 / EN7529 / EN7562" | `source-only` = 不发布该平台预编译 kmod feed（内核模块必须随镜像构建）；用户态包仍可用 generic `arm_cortex-a7` feeds（参考 README 说明） |
| image/en7523.mk | 仅 `airoha_en7523-evb`（DEVICE_DTS := en7523-evb）；当前 3 行 | 没有任何量产设备 profile；X3 profile 需新增 |
| image/Makefile | `loadaddr-$(CONFIG_TARGET_airoha_en7523) := 0x80200000`；`KERNEL = kernel-bin | lzma | fit lzma $(KDIR)/image-<dts>.dtb`；`IMAGES := sysupgrade.bin`（append-kernel | pad-to 128k | append-rootfs | pad-rootfs | append-metadata） | 需要 X3 专用 loadaddr=0x80088000 与打包方式（见 §7） |
| base-files | `target/linux/airoha/base-files/lib/preinit/04_set_netdev_label`（按 DT `openwrt,netdev-name` 重命名）；**没有** board.d/02_network、没有 upgrade/platform.sh | 参考工程为此新增 `base-files/etc/board.d/02_network`、`lib/upgrade/platform.sh`；X3 需要 |

### 2.2 en7523 内核配置（`target/linux/airoha/en7523/config-6.18`）

已启用（与 X3 相关）：
- 网络/以太网：`CONFIG_NET_AIROHA=y`、`CONFIG_NET_AIROHA_NPU=y`、`CONFIG_NET_VENDOR_AIROHA=y`、`CONFIG_NET_AIROHA_FLOW_STATS is not set`、`CONFIG_PAGE_POOL=y`、`CONFIG_NET_EGRESS/NET_INGRESS/NET_XGRESS=y`、`CONFIG_NET_SELFTESTS=y`。
- 时钟/复位/引脚：`CONFIG_COMMON_CLK_EN7523=y`、`CONFIG_PINCTRL_AIROHA=y`、`CONFIG_PINCTRL_AIROHA_EN7523=y`（以及 ENABLE 的 `CONFIG_PINCTRL_AIROHA` 等）、`CONFIG_RESET_CONTROLLER=y`、`CONFIG_GPIO_EN7523=y`、`CONFIG_GPIO_CDEV=y`、`CONFIG_POWER_RESET` 无。
- PCIe：`CONFIG_PCI=y`、`CONFIG_PCIE_MEDIATEK=y`、`CONFIG_PHY_AIROHA_PCIE=y`、`CONFIG_PCIE_MEDIATEK=y`（pcie-mediatek 旧驱动，匹配 `mediatek,mt7622-pcie` 回退串）、`CONFIG_PCI_MSI=y`、`CONFIG_ARM_GIC_V3_ITS_PCI=y`。
- SPI-NAND：`CONFIG_MTD_SPI_NAND=y`、`CONFIG_SPI_AIROHA_SNFI=y`、`CONFIG_SPI_AIROHA_EN7523=y`、`CONFIG_MTD_UBI=y`、`CONFIG_UBIFS_FS=y`、`CONFIG_MTD_SPLIT_FIT_FW=y`、`CONFIG_MTD_SPLIT_FIRMWARE=y`；**注意：无 `CONFIG_MTD_BLOCK`、无 `CONFIG_MTD_NAND_MTK_BMT`、无 `CONFIG_MTD_CMDLINE_PARTS`、无 `CONFIG_SQUASHFS_XZ`、无 `CONFIG_JFFS2`**。
- UART：`CONFIG_SERIAL_8250_AIROHA=y`、`CONFIG_SERIAL_8250_EXTENDED=y`、`CONFIG_SERIAL_OF_PLATFORM=y`。
- USB：`CONFIG_USB=y`、`CONFIG_USB_XHCI_HCD=y`，但 **`# CONFIG_USB_XHCI_PLATFORM is not set`**；X3 `usb_num=0`，不急。
- Watchdog：`CONFIG_AIROHA_WATCHDOG=y`、`CONFIG_WATCHDOG_CORE=y`（driver 匹配 `airoha,en7581-wdt`；当前 en7523.dtsi 无 wdt 节点；参考工程明确未配置 watchdog）。
- 其他：`CONFIG_ARM_PSCI=y`、`CONFIG_ARM_GIC_V3=y`、`CONFIG_ARM_ARCH_TIMER=y`、`CONFIG_HW_RANDOM_AIROHA=y`、`CONFIG_MMC` 无、`CONFIG_THERMAL` 无（`CONFIG_AIROHA_THERMAL` 不在 config，PR 20104 的 en7523 config 才加 `AIROHA_THERMAL=y`）。
- **没有**：`CONFIG_NET_DSA`、`CONFIG_NET_DSA_MT7530*`、`CONFIG_MEDIATEK_GE_SOC_PHY`、`CONFIG_PCS_AIROHA_*`、`CONFIG_SWPHY` 有（`CONFIG_SWPHY=y` 已开）；也没有 `CONFIG_NET_AIROHA` 的 EN7523 soc data（驱动不认）。

结论：**en7523 的 config 只覆盖“启动 + UART + SPI-NAND + PCIe + GPIO/pinctrl/clk”这层；以太网/交换完全未启用**。参考工程 `0003` 补丁给 config 追加的正是：`JFFS2_FS`、`MTD_CMDLINE_PARTS`、`SQUASHFS_XZ`、`MTD_BLOCK`、`NET_DSA=y`、`NET_DSA_TAG_MTK=y`、`NET_DSA_MT7530=y`、`# CONFIG_NET_DSA_MT7530_MDIO is not set`、`NET_DSA_MT7530_MMIO=y`、`MEDIATEK_GE_SOC_PHY=y`、`# CONFIG_PCS_AIROHA_EN7523 is not set`，以及一批“有 prompt 无 default”符号的显式 `is not set`（`LD_DEAD_CODE_DATA_ELIMINATION`、`AIROHA_THERMAL`、`PHY_AIROHA_AN7583_PCIE`、`PHY_AIROHA_USB`、`PHY_AIROHA_AN7583_USB`），否则非交互 `syncconfig` 会 `Error 1`。→ **X3 直接照抄并裁掉 I2C_MT7621/PON 相关即可。**

### 2.3 `dts/en7523.dtsi` / `en7523-evb.dts` 缺什么

`dts/en7523.dtsi`（本地树，当前 199 行）包含：`reserved-memory`（npu_binary 0x84000000 0xA00000、npu_flag 0x84B00000 0x100000、npu_pkt 0x85000000 0x1A00000、npu_phyaddr 0x86B00000 0x100000、npu_rxdesc 0x86D00000 0x100000）、`psci`、`cpus`（2×A53，`clock-frequency=<80000000>`）、`scu@1fa20000`（reg 0x1fa20000 0x400 + 0x1fb00000 0x1000；`#clock-cells`/`#reset-cells`）、`gic`（GICv3）、`timer`、`uart1@1fbf0000`（ns16550，clock-frequency 1843200）、`gpio0@1fbf0200`/`gpio1@1fbf0270`（旧 `airoha,en7523-gpio`，与 pinctrl 寄存器窗口重叠）、`pcie0@1fa91000`/`pcie1@1fa92000`（compat `airoha,en7523-pcie`,`mediatek,mt7622-pcie`，各 1 个 GIC SPI 39/40，`status=disabled`）、`spi_ctrl@1fa10000`（compat `airoha,en7523-snand`,`airoha,en7581-snand` + `nand@0` spi-nand 50MHz 1-1-2）。**没有**：ethernet@1fb50000 / gdm1..3 / switch@1fb58000 / mdio / PHY 9..12、WED/WDMA、NPU 新节点（1e800000+1e900000）、PON/PCS/XSI/sgmii、USB/xhci、thermal、watchdog、pinctrl 节点（补丁只加驱动，DTS 未接）、I2C。

`en7523-evb.dts`：只启用 `gpio0/gpio1/pcie0/pcie1` + NAND 固定分区（u-boot/u-boot-env/art/firmware 到 0xE000000）。**不适用于 X3**（分区、LED、按键、MAC 都不同）。

`patches-6.18/` 中与 EN7523 相关的（本地树）：
- `029-14` / `029-15`：spi-airoha-snfi 增加 `airoha,en7523-snand` compatible + `en7523.dtsi` 加 SNAND 节点（本地树已含）。
- `202-27`（pinctrl-en7523 驱动，1156 行）+ `202-28`（chip-scu 查找）+ `202-34`/`203-02` 等（pinctrl 通用化/复位 IOMUX）。**注意**：pinctrl 驱动在 `drivers/pinctrl/airoha/pinctrl-en7523.c`，但当前 dtsi 没有 `airoha,en7523-pinctrl` 节点；参考工程 DTS 演示了必需补丁：`scu` 加 `"syscon"`、新增 `system-controller@1fbf0200`（reg 0xc0）下挂 pinctrl，`airoha,chip-scu=<&scu>`、`interrupts=<GIC_SPI 26>`、`gpio-ranges=<&en7523_pinctrl 0 12 30>`，并 ` /delete-node/ &gpio0; /delete-node/ &gpio1;`（旧 gpio 与 pinctrl 窗口重叠，不能共存）。
- `253-01/253-02`（EN7523 reset controller）、`256-02`（专用 PCIe PERSTOUT reset）、`259-04`（reset/PCI 并发保护）、`600-13`（dtsi 加 `#reset-cells`）、`255/257/258`（clk/reset 适配 EN7581/Serdes）等 —— EN7523 的 clk/reset/PCIe 时钟基础已在本地树。
- `886-uart-add-en7523-support.patch`：新增 `drivers/tty/serial/8250/8250_en7523.c`（自定义波特率分频，20MHz 晶振；110..460800）。dtsi 的 uart1 仍写 `"ns16550"` + 1843200；参考工程直接用 dtsi 的 uart1 在 6.18 上 console 正常（说明 ns16550 路径可用；8250_en7523 是否绑定要看 patch 的 compatible，需用时再加）。
- `900-airoha-bmt-support.patch`（新增 `drivers/mtd/nand/airoha_bmt.c`，算法来自 vendor，含 `BMT` 表结构：`bmt_table_header{signature[3]="BMT",version,bad_count,size,checksum,reserved[13]}` + entries `from/to`）、`901-snand-mtk-bmt-support.patch`（`spinand_probe` 调 `mtk_bmt_attach`）。**但**：本地树只有 `an7581/an7583/an7589` 的 config 开了 `CONFIG_MTD_NAND_MTK_BMT=y`，**en7523 没开**；且参考工程实测：`mtk_bmt_attach()` 只在 DTS 有 `mediatek,bmt-v2`/`nmbm`/`bbt` 时才认领设备，`airoha_bmt` 的 ops 也未接线 → **默认是 inert 的**（详见 §6.1）。
- 本地树**没有** 930-42..930-51（EN7523 eth/switch/PCS），**没有** en7523-wed/npu 新驱动，**没有** EN7523 的 GE PHY 驱动。
- 本地树**没有** 609-02；`256-02` 的 `en7523_reset_update()` 已是 `u32 val; ... val = readl(addr); if (assert ^ inverted) ...`（先读后改），**不存在参考工程 `610` 修的那个未初始化 `val` 的 bug**。→ 如果从参考工程搬补丁，**`610` 不需要**（只需确认不要叠加 609-02）。

### 2.4 本地树与参考工程/PR 的版本差

| 树 | 日期 | airoha patches 数 | 说明 |
|---|---|---|---|
| 参考工程 pin `9b95be91` | 2026‑10‑02 | 143 | 含 `609-02`（未初始化 val bug）、`165-*`、`915-01`；**没有** `256-02`/`259-*`/`202-41` 等 |
| 本地树 `218fac3` | 2026‑12‑29 | 200 | 含 `256-02`（fix 了 val）、`259-*`、`202-41`、`612-*`、`914`、`915-02`、`920-*`、`924`；**没有** EN7523 eth/switch/WED |
| PR #20104 base `20ce293` | ~2026‑12‑25 | 164 | PR 自身仅加 DTS/config/mt76 补丁/设备 profile，不带内核驱动补丁 |
| `airoha_kernel` (`airoha_all`) | 2026‑12‑30 | 外部内核树 | EN7523 eth/WED/TSO/PON 等真正实现所在 |

→ **930‑42/43/45 是基于 2026‑10‑02 的 `airoha_eth` 快照 re-cut 的**；本地树在 10‑02 后又有 ~57 个 airoha patches（其中大量改 `airoha_eth.c/ppe.c/npu.c/regs.h`，如 `191/194`、`182`、`187`、`188`、`190`、`192`、`193`、`920-*` 等）。**直接 `git apply` 会冲突，需要 rebase/重切**；更稳的来源是 `airoha_kernel` 的 `airoha_all`（它已在新基线上含 en7523）再按 OpenWrt patch 规范拆分。**工作量估计：0.5–1.5 人日（有经验）/ 2–3 人日（首次）。**

---

## 3. EN7523 vs AN7581：硬件/驱动差异表（本轮核心）

### 3.1 X3 厂商 DTS（`/tmp/x3-feas/vendor.dts`，由 mtd3 FIT 的 fdt@1 解出）vs AN7581（`dts/an7581.dtsi`）vs 参考板 DTS

| 项 | X3 厂商 DT（EN7523/EN7562CT） | AN7581（OpenWrt dtsi） | 参考板 vGP‑42X6V1（EN7523） | 结论 |
|---|---|---|---|---|
| compatible | `econet,en7523` | `airoha,en7581` 等 | `econet,vgp-42x6v1`,`airoha,en7523` | 主线 `en7523.dtsi` 的 `airoha,en7523` 可用（EVB 已用） |
| FE reg | `frame_engine@1fb50000`: 0x1fb50000/0x2600 **+ 0x1fb54000/0x4000 + 0x1fb58000/0x8000** | eth: fe 0x1fb50000/0x2600, qdma0 0x1fb54000/0x2000, qdma1 0x1fb56000/0x2000；switch@1fb58000/0x8000 单独节点 | eth: fe 0x1fb50000/0x2600, qdma0 0x1fb54000/0x2000, qdma1 0x1fb56000/0x2000, gdmp 0x1fbf9000/0x1000；switch@1fb58000/0x8000 | **QDMA0/QDMA1 与 AN7581 同址**（EN7523 vendor 的 0x4000 区把两者合在一起）；**0x1fb58000/0x8000 是 GSW switch（不是 QDMA）**，与 AN7581 switch 同址 |
| 中断 | frame_engine 10 个：SPI 37,55,56,57,38,58,59,60,49,64（live `/proc/interrupts`：qdma_lan_int1=69(SPI37)、FE=81(SPI49)、qdma_lan_int2/3=87(55)/88(56)、qdma_wan_int1..4=70(38)/90(58)/91(59)/92(60)） | eth 10 个：37,55,56,57,38,58,59,60,49,64（完全一致） | eth 10 个同上；switch GIC_SPI 31 | **中断布局与 AN7581 完全一致**，`airoha_eth` 的 IRQ 顺序可直接复用 |
| GDM 端口 | GDM1→switch（conduit，`eth`）；GDM2→PON；GDM3→USB；GDM4/XSI→HSGMII（vendor 未用 xsi 作为独立 netdev） | GDM1→switch(10G fixed)、GDM2→PON、GDM3→USB、GDM4→XSI | GDM1→switch；GDM2 PON/GDM3 USB 未启用 | 参考 DTS 只启用 GDM1；X3 同理 |
| 内建交换 | GSW @0x1fb58000/0x8000；4×GE PHY 地址 **9..12**（`/var/poweron.log`: `port_num 0..3, ephy_addr 9,10,11,12, ephy_addr_base=0x9`）；vendor `eth.ko` 符号 `macMT7530SetArlAddrTbl*`/`macMT7530SetPortBrgInd`/`macMT7530SetPortStatus`/`macMT7530GetMIBCounter` 等，`hw_nat.ko` 有 `macMT7530LanPortMap2Switch` | switch@1fb58000/0x8000；`mt7530-mmio` DSA；`gsw_phy1..4` 9,10,11,12；`en7581_mac_port_get_caps` | `switch@1fb58000` + `airoha,en7523-switch`（930‑43 新增 `ID_EN7523`，PHY 9..12 走 `mt7531_ind_c22/c45`） | **X3 的 GSW 与参考板同为 MT7530 兼容 IP；4 PHY 地址一致**；主线已有 `ID_EN7528`（`econet,en7528-switch`）同族先例，930‑43 加 `ID_EN7523` |
| NPU | `npu@1e800000` reg **0x1e800000/0x60000 + 0x1e900000/0x313000**；中断 **0x76..0x7b,0x7d = 118..123,125**（7 个）；`memory-region=<&npu_binary>`（DT 预留 0x84000000/0x100000；**vendor**）/参考/DTSI 预留 0x84000000 起 0xA00000 等 | `npu@1e900000` reg 0x1e900000/0x313000；中断 **15 个**（125,103,109,113,117,134,135,136,137,118..123）；预留 `npu_binary` 0x84000000 0xA00000 | 参考工程未启用 NPU（`airoha,npu` 仅 PR 20104 DTS 有） | **NPU 基址/中断数不同**（EN7523 只有 7 个 IRQ；AN7581 15 个）；主线 `airoha_npu.c` `of_match` 仅 `airoha,en7581-npu`（`airoha_npu.c:601`），需 soc_data/固件适配；X3 的 NPU 固件是 `/userfs/npu_rv32.bin`（62376B）+ `npu_data.bin`（696B）（vendor 启动日志 `/userfs/...` 拷到 `0xe0f00000/0xe0b80000`）；PR #20104 用 OpenNPU 固件（`airoha-en7523-kite-npu-firmware`）→ **NPU 不是第一里程碑必需**（Wi‑Fi 不走 NPU offload 也能用） |
| PPE | `/var/poweron.log`: `EN7523 PPE SRAM HW default setting is 512 at 64byte`；`HWNAT Module enabled ... foeSize:64B, sram_foeNum:512, dram_foeNum:16384` | 上游 `PPE_SRAM_NUM_ENTRIES 8*1024`、`PPE_DRAM_NUM_ENTRIES 16*1024`、`num_ppe` 2 等 | 930‑45：`num_ppe 1`、`ppe_sram_entries 512`、`ppe_dram_entries 16*1024`、`ppe_stats_entries 0`；文档：offload 未测试 | **PPE 数量/表大小不同**（EN7523 单 PPE、512 SRAM FOE）；930‑45 已按此配置；是否真能 flowtable offload = 【未知】 |
| XSI/PCS | `xsi@1fa60000`（4 段 0x300）；`pon_hsgmii@1fa65000`；`sgmii_p0@1fa72000`/`sgmii_p1@1fa77000`/`sgmii_u0@1fa81000`；`pon_phy@1faf0000` | `pon_pcs`/`eth_pcs`/`pcie_pcs`/`usb_pcs` + `pcs-en7523`（930‑46..51） | 参考工程：`PCS_AIROHA_EN7523` 关闭，未用 | X3 当前不用 PON/USB；**930‑46..51 可全部不移植**（省 ~6 个补丁） |
| WED | vendor DT：`wed{compatible="en751221,wed"; wed_num=2; pci_slot_map=<0 1>; reg=<0x1fa02000 0xb00 0x1fa03000 0xb00>; interrupts=<GIC_SPI 67 0x43>,<68 0x44>}`、`wed2`、`wdma{0x1fa06000/0x400, 0x1fa06400/0x400, IRQ 69..74}`；vendor 模块 `mt_whnat`（"Register for MTK WIFI-to-Eth Offload Engine"）+ `wed`（在 `/proc/modules` 里的 `wed`/`wed2` 是 builtin？live 见 `mt_whnat`，`wed` 相关符号在 rootfs 内核/模块） | 无 Airoha WED；`mtk_wed` 仅 MediaTek SoC | 参考工程不用 WED/NPU；PR #20104 DTS 加 `wed0/wed1` + `airoha,npu` + `airoha,wed`，并用 mt76 补丁启用 | **Airoha WED 在 airoha_kernel 有 `airoha_wed.c`（EN7523 支持 `en7523_wed_data.pcie_base={0x1fa91000,0x1fa92000}`）**；OpenWrt 主线/本地树没有；PR 20104 的 DTS/mt76 补丁依赖它 → **第二阶段** |
| NAT/QoS/加速 | vendor `hw_nat`、`mt_whnat`、`lro_lan/wan`、`tso2`、`mtk_xpon_multicast`、`npi`；`/var/poweron.log` 有 "Ralink HW NAT Module Enabled"、"HWNAT ... foeSize:64B, sram_foeNum:512, dram_foeNum:16384" | 主线 `airoha_ppe` flowtable offload + `aiROHA_NPU` flow stats + LRO（OpenWrt 194 补丁用于 v7.2 新驱动）；HTB/ETS QoS 等 | 参考 A：普通转发（未 offload）；LRO/flowtable 未验证 | 本地树 `airoha_eth` 已具备 flowtable offload 代码（`CONFIG_NET_AIROHA`）；**EN7523 上是否工作需实测**；WED/WHNAT 的 Wi‑Fi offload 只在 B 路线 |

### 3.2 主线 `airoha_eth` 能否“直接/小改”支持 EN7523？

- **直接**：不能。`of_airoha_match` 只有 `airoha,en7581-eth`/`airoha,an7583-eth`（`airoha_eth.c:3319-3322`），无 EN7523 soc_data。
- **小改**：不够。需要 EN7523 的 `soc_data` 与一批寄存器/逻辑差异；参考工程 `930‑45` 是 **3055 行 / 5 文件**（`airoha_eth.c`、`airoha_eth.h`、`airoha_ppe.c`、`airoha_ppe_debugfs.c`、`airoha_regs.h`）的大补丁，内容包括（docs/ethernet.md §2）：`compatible="airoha,en7523-eth"` + `en7523_soc_data`（`rx_ring 16`、`tx_ring 8`、`num_ppe 1`、`ppe_sram_entries 512`、`ppe_dram_entries 16*1024`、`irq_banks 2`、三个 XSI resets）、CDM VLAN control 的 Special Tag、PSE buffer/share-threshold、per-SoC CRSN queue-select masks、PPE/debugfs/reg 定义；`930‑42` 额外修 GDM 端口分配顺序（必须在 QDMA hw 之前分配，否则 `-EPROBE_DEFER` 走进 `airoha_hw_cleanup()` 的 page_pool 死等）；`930‑43` 给 mt7530 加 EN7523（新 compatible/ID、mirror 宏、CPU port map `MT7531_CFC`、Special Tag RX、port6 PMCR、`MT7530_DBGGCR/CKGCR`、indirect c22/c45 PHY accessors）；`930‑44` 配 PHY LED（可选）。
- 因此：**“主线 + 补 EN7523 驱动”是既定路线，但补丁量不是小改；不过社区已写好，且同 SoC 实机验证过（无 WED 版本）。**

---

## 4. 有线以太网：X3 落地方案与证据

### 4.1 X3 端口拓扑（本轮修正）

- `/proc/net/dev`（live，连续两次采样一致）：`eth` 与 `eth3` 的 RX bytes/packets、TX bytes/packets **完全相同**（如 508930133/429649、108847979/259981 两次采样均等）；`eth0/eth1/eth2` 全 0。
- `brctl show`：`br0` 成员 `eth0 eth1 eth2 eth3 ra0 ra1 rai0 rai1 apcli0 apclii0`；`eth` 不在 br0。
- `brctl showmacs br0`：ZTE 网关和全部非本地 MAC 都在 **port 4 = eth3**（`eth3` MAC `f0:11:22:33:44:63`）。
- `/var/deviceinfo`：`port_num=4`，`usb_num=0`；`/etc/mac.conf` 由 `/usr/script/ether_mac.sh` 在启动时 source 后 `ifconfig br0 hw ether $LAN_MAC`（rootfs 里无静态 mac.conf；live `/etc/mac.conf` 为空/不存在）。
- 结论【已验证】：**X3 = 4×GE（片内 MT7530 兼容交换，PHY 9..12）+ 1 个 FE MAC（GDM1，即 `eth`）**；`eth0..eth3` 是 4 个交换口（vendor 用非 DSA 的 4 个 netdev 暴露），`eth` 是 conduit/WAN 侧；**当前部署把上联插在 LAN4（eth3）上，`eth`/`eth3` 计数相等正是因为只有这一个口有流量**。原始任务描述中“eth=2.5G/HSGMII，4 个 LAN”的推断应修正为“4 口 GE，无独立 2.5G；eth 是 conduit”。→ 这正是参考板同构：**X3 的 4 口 = 参考板的 4 口**，参考板 DTS 可直接改成 X3 的 DTS（`gdm1` + `switch` + `gsw_phy@9..c`）。

### 4.2 推荐实现（第一里程碑）

1. **DTS**（新增 `target/linux/airoha/dts/en7523-sr3101fa.dts`，或 `en7562ct-x3.dts`），以参考板 `en7523-vgp42x6v1.dts` 为模板，按 X3 实测数据改：
   - `model = "FiberHome SR3101FA"`，`compatible = "fiberhome,sr3101fa-r1a","airoha,en7523"`（或自定义 vendor 前缀，OpenWrt profile 用 `DEVICE_DTS`）。
   - `memory@80000000 reg=<0x80000000 0x20000000>`；`/memreserve/ 0x80000000 0x88000`（或沿用 vendor 的 0x40000 + `linux,usable-memory-range` 从 0x80088000 起；**需配合 TEXT_OFFSET=0x88000**，见 §7）。
   - `eth@1fb50000`（compatible `airoha,en7523-eth`，reg fe/qdma0/qdma1/gdmp 0x1fbf9000/0x1000，resets 7 条，interrupts 10 条同参考，`memory-region=<&qdma0_buf>,<&qdma1_buf>`，`gdm1` internal fixed-link 10000）。
   - `switch@1fb58000`（`airoha,en7523-switch`，reg 0x8000，reset GSW，GIC_SPI 31，ports 1..4 + port6 CPU → gdm1，mdio PHY@9..c）。
   - QDMA reserved-memory：参考板 0x87000000/32MB + 0x89000000/16MB（注意与 DTSI NPU 预留 0x84000000..0x86E00000 不冲突）；PR 20104 用 0x86400000/16MB + 0x88400000/8MB（NPU 预留改为 0x84000000/4MB + 0x84400000/22MB + 0x85a00000/16MB + 0x86a00000/8MB）。**X3 第一里程碑不启用 NPU，可直接用参考板的 0x87000000/0x89000000**（X3 512MB 足够）。
   - 分区：见 §7；LED/按键：见 §6.4；PCIe：`&pcie0`/`&pcie1` okay（或自定义 wrapper 给 MT7916 band MAC）；MAC：`mac-address` 固定或按 §5.4 处理。
2. **内核补丁**（放 `target/linux/airoha/patches-6.18/`，建议重编号到本树，如 `930-42..` 保留可追溯）：
   - `100-...`：**X3 专用** `arch/arm/Makefile` `textofs-$(CONFIG_ARCH_AIROHA) := 0x00088000`（**不是参考工程的 0x00208000**；注意必须是 0x88000 = 0x80000+0x8000 以满足 `head.S` 与 `KERNEL_RAM_VADDR` 0x...8000 要求，并使 PHYS_OFFSET=0x80000000 2MiB 对齐）。
   - `110-...`：PCIe root‑complex quirk（14c3:0810/0811；**参考工程已证必需**：不加时 root port `PCI_COMMAND=0x0140`（Memory/BusMaster=0）→ MT7916 WFDMA 不取描述符、MCU 第一条命令 0x10 超时、`mt7915_mac_reset_work` 空指针 panic）。X3 live PCI 设备 ID 与参考板完全一致（`14c3:0810`/`14c3:0811`），**推断同一 quirk 必需**；建议在 X3 上先验证 `lspci -vv` 的 `PCI_COMMAND`/BAR（只读）或在首版直接带上。
   - `930-42`（GDM 端口先分配）、`930-43`（mt7530 EN7523）、`930-44`（PHY LED，可选）、`930-45`（airoha_eth EN7523）。**不搬** 930‑46..51（PCS/PON/USB）、`610`（本树已无 609-02 bug）、`202-30`（xPON reset pulse 不需要）。
   - 若用 `airoha_kernel` 最新版：它已含 EN7523 在 6.18.7x/6.19 基线上的实现，且加了 WED/TSO；但需要按其 Kconfig/driver 拆分（工作量大，适合第二阶段）。
3. **config-6.18**：参考工程 `0003` 的 NET_DSA/MT7530/MTD_BLOCK/SQUASHFS_XZ/JFFS2/CMDLINE_PARTS/提示符守卫；`CONFIG_MEDIATEK_GE_SOC_PHY=y` 是否必需参考工程说“与交换块一起打开、未做隔离验证”；X3 的 GE PHY 是否走 `mediatek,ge-soc-phy` 需看 mt7530 对 EN7523 的 `phy_read_c22`：930‑43 用 `mt7531_ind_c22_phy_read`（不依赖 mediatek ge phy 驱动）；参考板 boot 日志 `PHY [mt7530-0:09..0c] driver [Generic PHY] (irq=POLL)` → 说明 PHY 由 DSA 的间接 C22 + generic PHY 驱动即可。`MEDIATEK_GE_SOC_PHY` 可先设为 y（无副作用）或按参考。
4. **base-files / profile**：
   - `image/en7523.mk` 加 X3 profile（`DEVICE_VENDOR := FiberHome`，`DEVICE_MODEL := SR3101FA`，`DEVICE_DTS := en7523-sr3101fa`，`DEVICE_PACKAGES := kmod-mt7915e kmod-mt7915-firmware kmod-mt7916-firmware kmod-gpio-button-hotplug kmod-leds-gpio` 等；是否 `kmod-mtd-rw`/nand-utils 按需）。
   - `image/Makefile` 的 `loadaddr-$(CONFIG_TARGET_airoha_en7523)` 改为 0x80088000（若改全局会影响 EVB；可加设备级 `KERNEL_LOADADDR`，但 FIT load 由 `fit` 构建命令取 `KERNEL_LOADADDR`，`loadaddr-y` 在 Device/Default 里已赋给 `KERNEL_LOADADDR`；X3 需要在 profile 覆盖或改 target 级。参考工程是直接改 target 级 + 100 补丁；我们也可以只改 target 级，把 EVB 的 load 也改成 0x80208000/TEXT_OFFSET 0x208000 以保持 EVB 可用——但更简单：X3 用 0x88000/TEXT_OFFSET，EVB 用 0x208000 会冲突同一个内核二进制 → **target 级 TEXT_OFFSET/loadaddr 只能二选一**。因为 EVB 只用于基线编译、不刷 X3，建议把 target 级改成 X3 的 0x80088000/0x88000，EVB 仅作编译验证（不可启动，或同时更新 EVB 的 memreserve/usable-range 以匹配 0x80088000；EVB 的 `en7523-evb.dts` 的 `/memreserve/ 0x80000000 0x200000` 和 `usable-memory-range 0x80200000` 要改成 0x88000 才能启动）。**这一点必须在报告/构建脚本中写清，避免误刷 EVB 镜像。**
   - `base-files/etc/board.d/02_network`（X3 board_name 匹配，`ucidef_set_interface_lan "lan1 lan2 lan3 lan4"`；参考工程经验：不能让默认 `eth0` 当 LAN，因为 `eth0` 是 conduit；`board.json` 首次启动生成，sysupgrade 保留 overlay 时要注意清理）。
   - `base-files/lib/upgrade/platform.sh`（`PART_NAME="RootfsB"` 或目标分区名；参考工程用 `tclinux_slave` + `default_do_upgrade`；X3 的 sysupgrade 目标由我们的分区命名决定，**不能**直接套参考的 `tclinux_slave`——X3 无该分区；可用 `RootfsB_Data`/`rootfs` 等；注意 `mtd` 工具写整分区）。
   - 可选：`base-files/lib/preinit/10_fix_eth_mac.sh`（X3 用固定 MAC 或从 `/fhconf` 读）与 Wi‑Fi EEPROM hotplug（PR 20104 `11-airoha-wifi-eeprom`/`10_fix_wifi_mac` 可借鉴）。
5. **验证**：`mtd write` 到 B 槽（KernelB @0x2400000 + RootfsB @0x2900000/0x29000cc）；A 槽保持原厂；通过 flag 切换（X3 `fhbootflag set 1` 或写 flagB/flagA——**由 boot_format 报告/刷写子智能体定稿，本报告不覆盖写 flash 配方**）。

### 4.3 为什么不建议“只做主线全绿（等上游）”

- 本地树（12‑29）无 EN7523 以太网；OpenWrt PR #20104（12‑25）**仍 open/dirty**，且它**不带内核驱动补丁**（需要外部 `airoha_kernel` 或另拆补丁）；PR 里的 en7523 config 引用了本地树不存在的符号（`AIROHA_DRAMC`、`AIROHA_GDMA`、`AIROHA_GE_SOC_PHY`、`AIROHA_THERMAL`、`AIROHA_EN8801S_PHY`、`ARM_AIROHA_SOC_CPUFREQ` 等），说明它是给 `airoha_kernel` 配套的 WIP。等上游 = 不可控；**自己带 4 个补丁 + DTS/profile 是当前唯一可控且已有实机先例的路径**。

---

## 5. Wi‑Fi（MT7916）结论

### 5.1 芯片与驱动匹配【已验证】

| 项 | 证据 | 结论 |
|---|---|---|
| X3 PCI | live `/sys/bus/pci/devices`：`0000:00:00.0`=14c3:0810、`0000:00:01.0`=14c3:0811（两个 root port）、`0000:01:00.0`=14c3:7906、`0000:02:00.0`=14c3:790a | 两颗“设备”其实是同一颗 MT7916 的 WF + HIF 两个 function（与参考板一致：参考板 0000:01:00.0=790a HIF、0001:01:00.0=7906 WF；X3 的 domain/总线编号不同但配对关系相同） |
| 7906 | `mt7915/pci.c:20-24` `mt7915_pci_device_table` = `{7915, 7906}`；`mt7915_pci_probe` 中 7906 走 `mt7915_mmio_probe`（主设备） | **mt7915e 直接支持**（MT7916 主设备） |
| 790a | `mt7915/pci.c:26-30` `mt7915_hif_device_table` = `{7916, 790a}`；`mt7915_pci_probe` 对 790a 走 `mt7915_pci_hif2_probe`；`mt7915_pci_init_hif2()` 先找 7916 再找 790a | **mt7915e 的 hif 驱动直接支持**，无需额外驱动；`dev->hif2` 配对成功 |
| vendor 驱动 | `mt7916_ap`（4.4 内核，rootfs 里有 `WIFI_RAM_CODE_MT7916.bin`、`mt7916_patch_e1_hdr.bin`、`7916_WACPU_RAM_CODE_release.bin`） | 4.4 的 vendor 驱动**不能**在 6.18 用；但主线 mt7915e 可替代（参考工程已验证） |
| OpenWrt 包 | `package/kernel/mt76/Makefile`：`kmod-mt7915e`（FILES `mt7915/mt7915e.ko`）、`kmod-mt7915-firmware`、`kmod-mt7916-firmware`；`mt7916-firmware` install 只装 `mt7916_wa/wm/rom_patch.bin`，**不装 eeprom** | 需同时 `kmod-mt7915e + kmod-mt7915-firmware + kmod-mt7916-firmware`；**EEPROM 打包缺口**见下 |

### 5.2 固件/EEPROM/MAC

- **两套固件都要**：参考文档实测（`docs/wifi.md` §1、`golden_*` 日志）：只装 `kmod-mt7916-firmware` 时缺 `mt7915_*` 固件，MT7915 侧加载失败；必须 `kmod-mt7915-firmware` + `kmod-mt7916-firmware` 都进 `DEVICE_PACKAGES`。
- **EEPROM**：参考板 EFuse 为空 → `mt7915_eeprom_load()` 返回 `-EINVAL` → `mt7915_eeprom_load_default()` 请求 `mediatek/mt7916_eeprom.bin`；OpenWrt 包不装该文件 → 60s 后 probe `-110`，**无 Wi‑Fi 接口**（`ls /sys/class/ieee80211` 空）。修法二选一：
  1. 参考工程 `0004-package-mt76-install-default-eeprom-bins.patch`：给 `mt7915-firmware`/`mt7916-firmware` install 加 `mt7915_eeprom.bin`、`mt7915_eeprom_dbdc.bin`、`mt7916_eeprom.bin`（来自 `$(PKG_BUILD_DIR)/firmware/`，mt76 包源里已有）；
  2. PR #20104 `006-mt76-eeprom-allow-eeprom-file-from-dt.patch`：DT 属性 `mediatek,eeprom-name` 指定任意文件（便于把 X3 的 factory 校准做成单独 bin）。
- **X3 的 EFuse/校准【未知】**：X3 vendor rootfs `/firmware` 只有 `WIFI_RAM_CODE_MT7916.bin`、`mt7916_patch_e1_hdr.bin`、`7916_WACPU_RAM_CODE_release.bin`（vendor 格式，不是 mt76 EEPROM）；`/fhdata` 有 `wlan` 目录（live 列出 `fhdata/wlan`），可能存 per-unit 校准；`/lib/firmware` 无 `mt7916_eeprom.bin`。**第一版建议直接用默认 `mt7916_eeprom.bin` 回退（参考板即如此：能起两个 radio、20dBm、可关联），MAC 用固定/DTS/脚本；per-unit RF 校准读取留二期**（参考板也同样未读 per-unit 校准，仍有可用 Wi‑Fi）。
- **MAC**：参考板从 U‑Boot env 的 `ethaddr` nvmem 取（`gdm1`/lan1..4/band0/band1 用 index 0..7，mac-base + index）；**X3 没有可用的 U‑Boot env 分区**（mtd0 是 ATK+U-Boot 2MB；U‑Boot 默认 env `ethaddr=00:AA:BB:01:23:40` 是占位，cmdline 里也是它）；X3 真实 MAC（live）：`eth/eth0/br0=f0:11:22:33:44:50`、`eth3=f0:11:22:33:44:63`、`ra0=f0:11:22:33:44:60`、`rai0=f0:11:22:33:44:68`。**建议**：DTS 给 `gdm1` 和 4 个 port、两个 band 写固定 `mac-address`（本机值；换机需改）或在 preinit 从 `/fhconf/device_info`/`romfile.cfg` 读（vendor 存储格式需逆，未做）。参考工程 `mt7916_eeprom_mac.py` 可把 MAC 写进 eeprom bin（`0x004` 2.4G、`0x00a` 5G）+ DT `pci@1,0` wrapper 让 `mt76_eeprom_override` 能走 nvmem（否则 eeprom 的 MAC 全 0 → 随机 MAC）。X3 至少需要二者之一，否则每次启动随机 MAC。
- **LED**：参考工程有 mt76 LED 补丁 `100/101/102-mt7916-*led*`（把 2.4/5G LED 接到 mt76-phy0/1）；X3 的 2.4G/5G 灯是否走 MT7916 模块 LED 或 SoC GPIO 尚未确认（vendor 用 `tcledctrl`+`/userfs/7529_62led.conf`）；可二期。

### 5.3 WED / NPU offload 结论

- **主线 Linux 6.18.71**：`drivers/net/ethernet/airoha/` 无 WED；`drivers/net/ethernet/mediatek/mtk_wed*` 无 Airoha 支持；`drivers/net/wireless/mediatek/mt76` 中 `mt76_npu_init` 仅 `mt7996/pci.c` 调用，`mtk_wed` 仅 MediaTek；**MT7916 + EN7523 的 WED/NPU offload 在主线不可用**。
- **vendor**：`wed`/`wed2`（`en751221,wed`，`wed_num=2`，`pci_slot_map=<0 1>`，`0x1fa02000/0xb00`+`0x1fa03000/0xb00`，IRQ 67/68 等）+ `wdma`（0x1fa06000/0x400+0x1fa06400/0x400，IRQ 69..74）+ `mt_whnat`（`whnat_hal_hw_reset`、`wed_ring_reset`、`reset_wed_*`，注册 WIFI→ETH offload）+ `mtk_xpon_multicast`。vendor 在 X3 上确实在用（`wed_slot_map_get(): assign slot_id:0/1` in poweron.log）。
- **可用的开源实现**：
  - `airoha_kernel` `drivers/net/ethernet/airoha/airoha_wed.c`（1847 行）含 `en7523_wed_data`（`pcie_base={0x1fa91000,0x1fa92000}`）与 `airoha,en7523-wed` 匹配；`airoha_eth.c` 有 `airoha,en7523-eth`；还有 `airoha_tso.c`。
  - OpenWrt PR #20104 的 DTS 加 `wed0/wed1`（compatible `airoha,en7523-wed`,`syscon`；reg `0x1fa02000/0xb00`+`0x1fa06000/0x400`，`0x1fa03000/0xb00`+`0x1fa06400/0x400`；IRQ 67/69/70/71 与 68/72/73/74；`eth` 节点加 `airoha,wed=<&wed0>,<&wed1>`）；mt76 补丁：`170`（Airoha WED 接管、MT7915/MT7615 TX 环/令牌/PPE forwarding、关闭 RX offload/WO）、`0300`（MT7916 WED 的 CTXD/TX flow control——开启后 MT7916 才不在几帧后停摆、MCU 不超时）、`0301`（mt7915 NPU offload，`mt7915/npu.c` 772 行）、`0302`（`wed_enable=true` 默认）、`006`（DT eeprom）、`210/400`（mt7603/mt7615 校准，X3 不用）。依赖内核侧 `CONFIG_NET_AIROHA_SOC_WED`、`airoha,npu`、NPU 固件（OpenNPU `package/firmware/opennpu`，`airoha-en7523-npu-firmware`/`-kite-` 等）。
  - **成熟度**：PR #20104 open/dirty；`airoha_kernel` 是个人维护的 out-of-tree 内核（fork of vendor-derived driver set，参考工程也提醒“上游合入前需确认 provenance”）；2026‑12‑27/30 还在修 EN7523 QDMA/QoS。**结论：WED/NPU 是“有路但未成熟”的第二阶段；第一里程碑不要依赖它。**
- **性能判断**：参考工程 A 的上限只是手测 200–400 Mbps（且未开 flowtable offload / 未做 iperf3）；X3 CPU 是 2×A53（DT 里 `clock-frequency=<80000000>`=80MHz? 明显是占位/错误，真频需查 vendor cpufreq/`/proc/cpuinfo`；PR 20104 的 en7523 opp 表 500MHz–1.4GHz，按 `AIROHA_CPU_HW_*` 分档）。开 WED/NPU + flowtable 后理论上可显著提高；但**没有 X3 实测数据**，属【未知】。建议在报告/计划里把“性能目标”拆成：M1 可用（4GE+WiFi6，能跑）；M2 flowtable offload（PPE，独立验证）；M3 WED/NPU（引入 airoha_kernel/PR20104，高风险）。

---

## 6. 其他外设

### 6.1 SPI‑NAND / BMT / 分区

- X3 `/proc/mtd`（live）：mtd0 `boot` 0x200000；mtd1 `flagA` 0x80000；mtd2 `flagB` 0x80000；mtd3 `KernelA` 0x500000；mtd4 `RootfsA_Header` **0xcc**；mtd5 `RootfsA_Data` 0x1bfff34；mtd6 `RootfsA` 0x1c00000；mtd7 `KernelB` 0x500000；mtd8 `RootfsB_Header` 0xcc；mtd9 `RootfsB_Data` 0x1bfff34；mtd10 `RootfsB` 0x1c00000；mtd11 `config` 0x2b00000（UBI2：userdata/factory/reserved → mtd12/13/14 gluebi）。erasesize 0x20000（128KiB）。总 128MB；0x7000000..0x8000000 的 16MB 不在任何 mtd（vendor 的 factory/BMT/raw 区域，**绝对不能写**）。
- 主线上已具备：`spi-airoha-snfi` + `029-15` 的 EN7523 SNAND 节点；参考板同一驱动在 6.18 上识别 Winbond W25N01K 并挂载。X3 的 flash 型号未在 poweron.log 中出现（可能同样是 W25N01K；U‑Boot 字符串里有 `_SPI_NAND_DEVICE_ID_TX25G01/_GD5F1GQ5UE/_GD5F1GQ4UB/_GD5F2GQ4UB`，X3 的 U‑Boot 支持列表；**需从 vendor 日志/实机确认芯片 ID**，主线 SPI-NAND 驱动支持常见型号，风险低）。
- **BMT（坏块表）【未知/风险】**：X3 的 U‑Boot 字符串里有 `FLASH`/`NAND` 相关但未见 `BMT` 字样（我 grep `uboot.bin` 未命中 `BMT`；vendor 4.4 的 `flashtool`/`mtd` 可能在 mtd0 的 XIP 或 U-Boot 内；X3 的 BMT 位于尾部 raw 区，**未包含在现有 dump 中**）。参考板实测其尾部 BMT 是空表（`bad_count=0xff,size=0`、`RAWB` 空）→ 不用 BMT 驱动也能 raw 写；其文档明确警告：
  - OpenWrt 的 `CONFIG_MTD_NAND_MTK_BMT` 是 inert，除非 DTS 写 `mediatek,bmt-v2`/`nmbm`/`bbt`；
  - **不要**加 `mediatek,bmt-v2`：vendor 是 BMT v1 表（`signature "BMT", version 1, entries at +?`；参考文档 `docs/sysupgrade.md` §6 给出 v1 头部：`signature="BMT"`, `version=1`, `bad_count=0xff`, `size=0`），v2 要求不同头/`"bmt"` OOB 标记，会触发 `BMT Version not match,upgrage preloader and uboot please!` 并重建表；
  - X3 是否已有坏块/重映射【未知】；**写 B 槽前建议先只读确认**（例如通过 U‑Boot 或厂商 mtd 工具读尾部/BMT；或先只做不触碰尾部 raw 区的实验；`mtd write` 若目标分区内出现坏块会失败/丢数据）。**不要**写 0x7000000 以后。
- **分区方案（X3 特有，关键）**：U‑Boot cmdline 固定 `root=/dev/mtdblock5`/`mtdblock9`；主线内核必须让 mtd9 = rootfs（B 槽）。两个可选：
  - **方案 A（最贴近原厂，先落 B 槽最小改动）**：DTS 复刻 vendor 15 个固定分区（0..14，顺序/大小如上；mtd9=`RootfsB_Data` @0x29000cc size 0x1bfff34）。**`allocate_partition()` 只对非对齐分区强制只读、不报错**（`drivers/mtd/mtdpart.c:164-174` 已核对）→ mtd9 只读可用，`root=/dev/mtdblock9` 可直接挂 squashfs（把 OpenWrt squashfs 写到 0x29000cc，保留 0x2900000 处 0xcc 的 vendor FIT 头，或按 boot_format 结论重写）。缺点：**rootfs_data 子分区也会因父偏移非对齐被强制只读**（mtdsplit_squashfs 的 rootfs_data 用 `mtd_roundup_to_eb(part_offset+squashfs_len,parent)-part_offset`，master 偏移仍非对齐）→ 不能放持久 overlay；overlay 需放 **mtd11 UBI**（保留 factory 卷，新建 ubifs volume 或复用 userdata 卷——会动 vendor `/fhconf`，需备份/评估）或用内存 overlay（不持久）。风险：改 mtd11 UBI 布局会破坏原厂 `/fhconf`（含 Wi‑Fi/管理配置）→ 必须先备份 UBI（mtd11.bin 已有）且有回退。
  - **【已作废——U-Boot 在 RootfsX 基址硬校验 FDT magic 并读 strings；见文末更正注记。以下原文仅留档】方案 B（推荐，若 boot_format 确认 U-Boot 不校验 rootfs FIT 头）**：DTS 让 **mtd9 = `rootfs`**（label "rootfs"，`reg=<0x2900000 0x1c00000>`，可重叠/替代 mtd8 的 0xcc header），OpenWrt squashfs 直接写到 0x2900000（覆盖 vendor rootfs FIT 头），`root=/dev/mtdblock9` 挂载；`mtdsplit_squashfs` 对名字为 `rootfs` 的分区触发（`400-mtd-mtdsplit-support.patch:195-205`：`!strcmp(part->name,"rootfs")` 或 `linux,rootfs` 属性）→ 生成 `rootfs_data`（起点按 erasesize 对齐 → 可写）→ **OpenWrt 标准 overlay，不碰 mtd11**；`sysupgrade` 写分区 `rootfs`/`RootfsB_Data`。风险：若 U‑Boot 在启动 B 槽前校验 0x2900000 的 FIT 头（`tclinux_info`/bootflag 校验），方案 B 会失败 → **等 boot_format 报告/子智能体确认**；若需保留 header，则退回方案 A。
  - **【已作废/不采用；见文末更正注记】方案 C（折中）**：保留 0x2900000 的 0xcc FIT 头（mtd8），mtd9=rootfs 从 0x2900000 开始（与 mtd8 重叠），squashfs 仍写 0x2900000 —— 覆盖了 header；不可行。或者把 squashfs 放到 0x2920000（对齐）并把 mtd9 定义在 0x2920000；U‑Boot root=/dev/mtdblock9 仍指向它（只要 mtd9 是它），但 U-Boot 校验 rootfs 时读 0x2900000 处 header 可保留；DTS 中 mtd0..mtd8 可保留 vendor 名（mtd5 可为 vendor RootfsA_Data 或空），mtd9 = rootfs @0x2920000 size ~0x1be0000，squashfs 写 0x2920000；header 仍 0x2900000（0xcc）但 squashfs 前有 0x20000-0xcc 的填充（0xFF），mtdsplit_squashfs 从 0 读 squashfs 会失败（squashfs magic 不在 0x2920000？在，mtd9 起点就是 0x2920000）；mtd9 起点对齐可写，rootfs_data 对齐可写。**这个方案保留 header、又得到可写 rootfs_data，且不碰 mtd11**；代价是 rootfs 可用空间 ~27.9MB，且 mtd8/mtd9 之间 128KB 浪费；U‑Boot 的 mtdblock9 可用（它只按名字/索引）；但 `tclinux_info`/rootfs size 可能与 U‑Boot 校验逻辑不一致（若它按 header 的 data-size 计算 rootfs 位置/大小，则 rootfs 实际从 0x29000cc 起，mtd9 从 0x2920000 起会错位）。→ **方案 C 只有在确认 U-Boot 仅检查 header 存在、不严格按 header 定位 rootfs 时才成立**。综合：**优先方案 B；若 header 必须保留则 A + UBI overlay（或先 A + 临时内存 overlay 做首启验证）**。具体 boot 约束由 boot_format 报告定稿。
- 另：rootfs 大小：X3 的 RootfsB_Data 0x1bfff34≈28.7MB；参考板 OpenWrt squashfs（luci+apk+mt76 等）约 15–20MB；X3 需要放入 `kmod-mt7915e` + 两套固件 + kmod 等，需控制 <28.7MB；`FEATURES:=source-only` 无 kmod feed，模块必须内置镜像。

### 6.2 UART / console
- `uart1@1fbf0000`（ns16550，GIC_SPI 18，clock 1843200）+ `8250_en7523` 补丁（886）：参考板 115200n8 正常；X3 无外部串口（除 TTL 焊点），但 console 走同一 UART，内核日志可由 boot 后 `/var/poweron.log`/串口抓；**必须保证 dtsi uart1 可用**（EVB 已用同一节点，参考板也直接用）。`earlycon` 需要 `earlycon` 参数在 cmdline（X3 U‑Boot 有）。**注意 X3 无串口时，若内核早期挂死无法看日志**，所以 load/TEXT_OFFSET 必须一次做对（参考文档：地址错 → head.S 无声死循环、看门狗约 350s 复位；X3 watchdog 是否启用/超时未知，切勿依赖）。
- 第二个 UART（`serial@1fbf0300`）X3 未用；不必。

### 6.3 PCIe
- 本地树 `en7523.dtsi` 的 `pcie0/pcie1`（`airoha,en7523-pcie`,`mediatek,mt7622-pcie`）+ `pcie-mediatek.c`（旧 MT7622 驱动）在参考板上实机跑通两个 root port（`PCI_COMMAND=0x0146`，链路训练、枚举、BAR 分配、MSI 都正常）；**需要 110 quirk**（见 §4.2）。
- X3 的 vendor DT 是单控制器 `ecnt,pcie-en7523` 两 port；但硬件上两个 root port 就是 0x1fa91000/0x1fa92000，与主线两个 controller 节点对应；X3 live 枚举到 14c3:0810/0811 root port（与参考板一致）→【推断】主线 pcie0/pcie1 可用（参考板已验证同 IP）。
- `phy-airoha-pcie` 主线只匹配 `airoha,en7581-pcie-phy`；参考板 DTS 没启用 `pcie_phy` 节点也工作（`en7523.dtsi` 无 phy 属性）→ X3 第一版沿用参考（不写 pcie_phy）；若链路不稳再评估 `en7523` PHY 兼容（vendor `pcie_phy@1fa93700`/`0x1fa95700`，参考的 `110` 已解决 DMA 问题）。
- PCIe 危险：**`PCI_COMMAND.MEMORY=0` 时 `readl()` 任何 endpoint BAR 会永久挂死 SoC（无 completion timeout，只有断电恢复）**（参考 `docs/pcie-root-cause.md` §2，实测两次）。调试时先读 config space；不要在驱动 probe 前访问 BAR。
- vendor `pcie@1fa91000` 的 `ranges` 是 0x20000000/0x10000000（256MB）与 0x22000000；主线 en7523.dtsi 是 pcie0 0x20000000/0x2000000、pcie1 0x22000000/0x2000000；MT7916 的 BAR0 1MB 足够 → 无误。

### 6.4 GPIO / LED / 按键
- 本地 `en7523.dtsi` 的 `gpio0@1fbf0200`/`gpio1@1fbf0270` 旧驱动与 pinctrl 窗口重叠，**必须删掉**（参考工程做法：`/delete-node/ &gpio0; /delete-node/ &gpio1;`），改用 `airoha,en7523-pinctrl` 子节点（`system-controller@1fbf0200` reg 0xc0，`airoha,chip-scu=<&scu>`，`gpio-ranges=<&en7523_pinctrl 0 12 30>`，`interrupts=<GIC_SPI 26>`；**不能只靠 pinctrl driver 的默认 probe——参考 DTS 注释说明缺 `airoha,chip-scu` 会 `-ENODEV` 无 gpiochip**）。`&scu { compatible = "airoha,en7523-scu","syscon"; }` 也是必需（syscon 查找）。
- X3 vendor 没有 gpio-leds/input 驱动：`/sys/class/leds` 为空、`/proc/bus/input/devices` 为空（live）；vendor 用 `tcledctrl` + `/userfs/7529_62led.conf`（poweron.log：`led path:/userfs/7529_62led.conf`；该文件非注释行显示若干 LED 槽位：10–12→gpio4、13–15→gpio6、43–45→gpio26、49→gpio5、50→gpio27、56→gpio0、58→gpio7；但该文件是 vendor LED 编号→GPIO 的映射，具体板级含义需结合 x3dts/实测；**不要直接照抄**）。
- 参考工程 DTS 的 gpio-leds（pinctrl 编号）和 gpio-keys-polled（reset gpio0、wps gpio7）仅是其板；X3 需要按 lead 的 `x3dts/x3_board.dts` + GPIO 实测确定（cmdline 线索：`ether_gpio=0c power_gpio=1515 dsl_gpio=0b internet_gpio=02`；X3 是 4 口路由/ONU，面板灯可能是 PWR/INTERNET/2.4G/5G/LAN1-4；`7529_62led.conf` 里 13/14/15→gpio6 可能是 WLAN 灯、43–45→gpio26 可能是 WPS 灯、56→gpio0 reset 键、58→gpio7 WPS 键）。**建议**：第一版只加必要的 reset 键（gpio-keys-polled）和 1–2 个状态灯（或先不加 LED），把 GPIO 编号留给 lead 的板级逆向；**LAN 口灯**由交换芯片 LED 引擎（930‑44 配置 PHY LED）驱动，/sys/class/leds 不暴露（参考 §7 表格）。
- 注意 X3 的 PCIe reset GPIO 不能乱碰（参考板警告 gpio29=pcie_reset1，拉低会掉 Wi‑Fi）；X3 的 GPIO 映射不同，需实测。

### 6.5 Thermal / Watchdog / USB / PON
- thermal：本地树无 `CONFIG_THERMAL`/`AIROHA_THERMAL`；vendor `thermal_phy@1efbd000`（econet,ecnt-thermal_phy）与主线 `airoha,en7581-thermal` 寄存器不同；参考板明确“thermal sensor and watchdog: neither configured”。**第一版不做**；若需要，看 PR 20104 + `airoha_kernel` 的 `AIROHA_THERMAL`（en7523.config 里 `CONFIG_AIROHA_THERMAL=y`），属二期。
- watchdog：`CONFIG_AIROHA_WATCHDOG=y` 已有（driver 匹配 en7581-wdt）；参考板未配置（“no watchdog driver”在 pcie-root-cause 文档里也被提到）；X3 可先不配（无串口时 watchdog 反而可能帮倒忙；参考板 U-Boot 有 ~350s 看门狗行为）。**不做**或二期。
- USB：X3 `usb_num=0`，vendor `xhci@1fab0000` 未接设备；主线 `CONFIG_USB_XHCI_PLATFORM` 未开、无 xhci 节点；**不需**（PR 20104 给有 USB 的设备加，X3 不用）。
- PON：X3 是 xPON ONU 硬件（`pon_phy@1faf0000`、`xpon@1fb64000`、`pon_hsgmii`），但当前用户场景是有线回传 AP/桥接，PON 未用；主线无 PON 驱动（`airoha_kernel`/PR 20104 的 xPON 是 draft；参考工程 GPON 也只到 O1→O2，未 O5）。**明确列为不做/二期**。

---

## 7. 启动链兼容性（X3 特有，关键）

### 7.1 X3 原厂启动事实（证据：mtd3 FIT 解包、U-Boot 解压字符串、live `/proc/cmdline`）

- **内核格式**：`KernelA`/`KernelB` = `HDR2`(0x100) + FIT；FIT 头 `d0 0d fe ed`，`totalsize=0x43e524`（4,449,572）；`/images`: `fdt@1`（flat_dt, 7983B, no compression, arm）、`kernel@1`（kernel, lzma, 4,440,338B, arch arm, os linux, **load=entry=0x80088000**）；`/configurations/conf@1`：`kernel=<kernel@1>, fdt=<fdt@1>`；`timestamp=0x6630ef85`。解压后 vmlinux 14,610,432B，`Linux version 4.4.115 ... #1 SMP Tue Apr 30 18:20:41 CST 2024`。
- **rootfs**：`RootfsA/B_Header`（0xcc=204B）= 一个 rootfs-only FIT（totalsize=0x1b78dfe≈28.7MB，`images/filesystem@1`，type filesystem，arch arm，os linux，**data 内联**（data 从 FIT 内偏移 0xcc 起，即 header 204B 后紧跟 squashfs）；`timestamp=0x6630ef85`）；`RootfsA_Data`=squashfs（lzma）。U‑Boot root=/dev/mtdblock5（A）/9（B），`rootfstype=squashfs`。
- **U‑Boot**（mtd0 内 LZMA，解压 272,508B）：字符串含 `bootcmd=flash imgread 0xC0000 2048;bootm`、`/dev/mtdblock5 ro`、`/dev/mtdblock9 ro`、`bootflag==%d --> booting from Main Image/second image`、`FIT image found`、`Bad FIT image format!`、`This is a FIT Image, img_size = 0x%lx`、`fdt_chosen`、`fdt_high=0xac000000`、`ethaddr=00:AA:BB:01:23:40`（默认 env）、`### invaild_env is yes ###`（env 无效/默认）、`fhbootflag get/set`、`flash imgread`。**imgread 可用**（与参考板 U‑Boot 的 `flash imgread` 只打 usage 不同）→ X3 的自动引导链是完整可用的。
- **cmdline（live）**：`sdram_conf=0x00108893 vendor_name=ECONET Technologies Corp. product_name=xPON ONU ethaddr=00:AA:BB:01:23:40 snmp_sysobjid=1.2.3.4.5 country_code=ff ether_gpio=0c power_gpio=1515 dsl_gpio=0b internet_gpio=02 multi_upgrade_gpio=... onu_type=2 qdma_init=22 root=/dev/mtdblock5 ro rootfstype=squashfs console=ttyS0,115200n8 earlycon bootflag=0 board_args=0 tclinux_info=0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a,0x438dac,0x209c,0x43699b,0xcc,0x19bec73`。`tclinux_info` 的字段与 FIT/rootfs 的尺寸对应（如 0x43e524=FIT totalsize、0x43c112=kernel@1 大小、0xcc=rootfs header 大小、0x1b78a8a=rootfs FIT 数据大小；第二组是 B 槽）。
- **ATF/预留**：vendor DT `reserved-memory` 仅 `atf-reserved-memory@80000000 reg=<0x80000000 0x40000>`（256KB），`memory@80000000 reg=<0x80000000 0x40000000>`（1GB，**错误**，实际 512MB，参考板同样指出 vendor DT 写 1GB 是错的）；vendor 内核 `_text` 在 0x80088000。**所以 X3 的 ATF 只占 0x80000000..0x80040000；0x80040000..0x80088000 是 bootloader 余量；0x80088000 起才是内核。** 不能照抄参考板的 `/memreserve/ 0x80000000 0x200000` + `usable-memory-range 0x80200000`，否则：① 内核加载到 0x80088000 会落在“reserved 0x80000000..0x80200000”内；② 与 load=0x80088000 不匹配。**必须用 X3 自己的数**。

### 7.2 主线内核的加载契约（X3 → 必须满足）

| 参数 | 值 | 说明 |
|---|---|---|
| `arch/arm/Makefile` `textofs-$(CONFIG_ARCH_AIROHA)` | **`0x00088000`** | `_text` 物理 = PHYS_OFFSET(0x80000000)+0x88000 = 0x80088000；`0x88000` 以 0x8000 结尾、PHYS_OFFSET 2MiB 对齐 → 通过 `head.S`/`phys2virt.S` 检查。**不是 0x208000、不是 0x200000**（参考文档：0x00200000 曾导致内核完全静默） |
| FIT `kernel@1` `load`/`entry` | **`0x80088000`** | = 厂商 FIT 值；`image/Makefile` 的 `loadaddr-$(CONFIG_TARGET_airoha_en7523)` 必须改；当前是 0x80200000 |
| `memory@80000000` | `reg=<0x80000000 0x20000000>` | 512MB（别抄 vendor 的 0x40000000） |
| `/memreserve/` 或 reserved-memory | `0x80000000 0x88000`（保守）或 `0x80000000 0x40000`（vendor）+ `linux,usable-memory-range=<0x80088000 0x1ff78000>` | 至少保护 0x80000000..0x80040000 的 ATF；建议保守到 0x80088000（bootloader 区域，vendor 内核自己不使用 <0x80088000 作为镜像；但 vendor DT 只 reserve 0x40000，**0x40000..0x88000 是否可被内核分配未知**）。保守 reserve 0x88000 只损失 544KB，安全。`usable-memory-range` 起点写 0x80088000 时，内核镜像区在 range 内、由 memblock 自动保留。**需实际验证**：若 0x88000 起点与 `early_init_dt`/`memblock` 冲突，可去掉 `usable-memory-range`，只保留 `/memreserve/`（vendor 就只用了 /memreserve/） |
| DTB 放 FIT `fdt@1` | 我们的 DTS 编译产物（含 `chosen/bootargs` 可被 U‑Boot 覆盖） | U‑Boot 的 `fdt_chosen` 会用 cmdline 里的 `root=/dev/mtdblock9 ... bootflag=1` 覆盖/补充；我们的 `chosen` 只留 `stdout-path`、`console` 兜底 |
| root= | `/dev/mtdblock9`（B 槽，U‑Boot 给） | DTS 必须让 mtd9 = rootfs（方案 B/C）或 RootfsB_Data（方案 A；**本实现采用 A**） |
| `tclinux_info`/`bootflag`/`board_args`/`sdram_conf` 等 | 未知参数 | 主线内核忽略未知 cmdline；`tclinux_info` 仅 U‑Boot 用；**U‑Boot 是否要求 HDR2 头的字段（版本串、size、CRC）与镜像一致，等 boot_format 报告**。X3 的 HDR2 头：`HDR2` + `0x0001` + `0x0000` + `size=0x0043e524`（+0x08 LE）+ `7.3.267.0_v000` 版本串 + ... （mtd3.bin 前 0x100 字节）；`kernA.fit` 从 0x100 起。我们的内核 HDR2 必须同样构造（参考工程 0002/0003 没做 HDR2，因为其 U‑Boot 不认 HDR2；X3 需要！） |
| rootfs 槽 | RootfsB 头（0xcc）+ squashfs | 见 §6.1 方案 A/B/C 与 boot_format 报告 |

### 7.3 启动链结论

- **可走主线**：X3 U‑Boot 的 `imgread` + `bootm` 能加载 HDR2+FIT（vendor 自己就这么启动 4.4），只要：① FIT `load/entry`=0x80088000 与内核 `TEXT_OFFSET=0x88000` 一致；② HDR2 头按 vendor 格式重算（`size` 等，boot_format 报告给字段）；③ rootfs 落在 U‑Boot 期望的 `/dev/mtdblock9`（B 槽）且格式为 squashfs；④ 若 U‑Boot 校验 `tclinux_info`/rootfs FIT 头，则需按 boot_format 报告决定方案 A 或 B/C。
- **回退**：原厂 A 槽（KernelA/RootfsA）+ flagA 保持不动；只动 B 槽（KernelB/RootfsB）与 flagB（bootflag=1）；参考工程已证明槽 B 可 sysupgrade 重启保配置；X3 的 `fhbootflag set 0/1` 同时写 flagA 和 flagB（RE_X3），回退时用 U‑Boot `fhbootflag set 0`（或原厂 web/升级）切回 A；**刷写/回退配方以 boot_format 报告 + 刷写子智能体为准**。无串口 -> 第一次只动 B 槽、保持 A 槽可回退，是最重要的安全约束（lead 已知）。
- **未知**：X3 U‑Boot 对 B 槽 rootfs 头的校验强度、HDR2 字段的严格性、`tclinux_info` 是否会被 U‑Boot 按镜像重新计算（cmdline 值随 A 槽变化而变，说明是 U‑Boot 读 FIT/header 算的）；**以 boot_format 报告为准**。

---

## 8. 添加 X3 设备需要的改动清单（文件级）

| # | 文件 | 改动 | 工作量/难度 | 备注 |
|---|---|---|---|---|
| 1 | `target/linux/airoha/dts/en7523-sr3101fa.dts`（新） | X3 板级 DTS：memory/reserve/chosen；eth+gdm1；switch+ports 1..4+port6+PHY@9..c；pcie0/1；pinctrl（删旧 gpio0/1 + syscon + pinctrl 子节点）；LED/按键（按实测）；分区（§6.1）；MAC；可选 pci@1,0 wrapper（MT7916 band MAC） | 0.5–1 人日（参考板 DTS 改） | 以 `/tmp/x3-feas/econet-42x6/openwrt/overlay/target/linux/airoha/dts/en7523-vgp42x6v1.dts` 为模板；分区按 X3 `/proc/mtd`；**不要**抄参考板分区/MAC/LED |
| 2 | `target/linux/airoha/dts/en7523.dtsi`（改）或仅在板级 DTS 新增 | 可选：把参考工程/PR 20104 的通用部分（pinctrl、eth/switch 模板）上移 dtsi；或全部放板级 DTS（推荐先全放板级，少动通用文件） | 0.5 人日 | 若用 930‑43/45 的参考 DTS 模板，只需板级 |
| 3 | `target/linux/airoha/patches-6.18/930-42...`、`930-43...`、`930-45...`（+可选 `930-44`） | 从参考工程复制并按本地 6.18.71 + 200 patches 基线 rebase；**不搬 930‑46..51/610/202-30**；检查 `930‑43` 的 `ID_EN7523` 与本地 `mt7530` 改动无冲突（本地树 mt7530 无其他 airoha 补丁，应干净）；`930‑45` 与本地 net/airoha 新补丁冲突需重切（或取 `airoha_kernel` 新版 EN7523 段） | 0.5–3 人日 | 最大不确定性；建议先 `git apply --check` 在**拷贝**的 openwrt 树上试（不要动原树；或 lead 允许时另做 worktree/副本） |
| 4 | `target/linux/airoha/patches-6.18/100-...`（新） | `arch/arm/Makefile` `textofs-$(CONFIG_ARCH_AIROHA) := 0x00088000` | 5 分钟 | X3 专用；与参考的 0x208000 不同 |
| 5 | `target/linux/airoha/patches-6.18/110-...`（新） | PCI quirk 14c3:0810/0811（参考工程原文可复制） | 10 分钟 | X3 同 SoC/同 PCI ID，**推断必需**；首版带上 |
| 6 | `target/linux/airoha/en7523/config-6.18`（改） | 参考 0003 的 NET_DSA/MT7530/MTD_BLOCK/SQUASHFS_XZ/JFFS2/CMDLINE_PARTS/提示符守卫；按 X3 去掉 I2C_MT7621；**不**开 MTK_BMT/不写 mediatek,bmt-v2；可加 `CONFIG_MTD_SPLIT_SQUASHFS_ROOT`（若用方案 B；本地 generic config 是否已有需确认） | 0.5 人日 | 注意 interactive prompt guard；`CONFIG_AIROHA_THERMAL`/`LD_DEAD_CODE_DATA_ELIMINATION` 等 |
| 7 | `target/linux/airoha/image/Makefile`（改） | `loadaddr-$(CONFIG_TARGET_airoha_en7523) := 0x80088000`；若 X3 与 EVB 不能共享（TEXT_OFFSET 不同），需接受 EVB 不可启动或为 X3 单独构建变量；另 HDR2 封装：在 FIT 外包 `HDR2` 头（参考工程没有；**需要新增 Build 步骤/mkimage 或脚本**，具体由 boot_format 报告给格式） | 0.5–1 人日 | FIT 包 HDR2 是 X3 特有（vendor RootfsA/B 也是 header+squashfs，但 U‑Boot 只读 rootfs 头，见 §7） |
| 8 | `target/linux/airoha/image/en7523.mk`（改） | 新增 `Device/fiberhome_sr3101fa`（或 `x3`）：`DEVICE_VENDOR/MODEL`、`DEVICE_DTS`、`SUPPORTED_DEVICES`、`DEVICE_PACKAGES`（`kmod-mt7915e kmod-mt7915-firmware kmod-mt7916-firmware kmod-gpio-button-hotplug kmod-leds-gpio`、可选 `kmod-mtd-rw`/`nand-utils`、`luci` 等按需） | 0.5 人日 | 参考工程 0002 模板；`DEVICE_PACKAGES` 里不能漏 mt7915-firmware |
| 9 | `package/kernel/mt76`（改） | 加 `0004` 式 eeprom bin 安装补丁（或 PR 20104 的 006 eeprom-name + 自定义校准文件）；可选 LED 补丁（`100/101/102`） | 0.5 人日 | 没有 eeprom bin → Wi‑Fi probe -110，60s 后失败；必须 |
| 10 | `target/linux/airoha/base-files/etc/board.d/02_network`（新） | X3 board_name → `ucidef_set_interface_lan "lan1 lan2 lan3 lan4"`；不要默认 eth0 当 LAN | 0.5 人日 | 参考工程踩坑（board.json 缓存/首次启动）；`/etc/board.json` 不在镜像里，首次启动生成；sysupgrade 保留 overlay 时要清 |
| 11 | `target/linux/airoha/base-files/lib/upgrade/platform.sh`（新） | X3 的 `platform_do_upgrade`：目标分区（按 §6.1 方案命名，如 `rootfs`/`RootfsB_Data`）；`-n` 清 board.json/config | 0.5 人日 | X3 无参考的 `tclinux_slave` 分区；`mtd write` 整分区 |
| 12 | `target/linux/airoha/base-files/lib/preinit/10_fix_eth_mac.sh`（新，可选） | 固定/读取 MAC 并设 gdm1/ports；或 DTS 固定 MAC | 0.5 人日 | X3 无 U‑Boot env 真 MAC；参考的 nvmem 方案不适用 |
| 13 | 其他（可选） | `hotplug.d/firmware` Wi‑Fi eeprom 上传、`01_leds`、`diag.sh`、`kmod-i2c` 等 | 1 人日 | 非阻塞 |

**总工作量初估（不含 WED/NPU）**：熟悉 OpenWrt 的 2–4 人日做出可刷 B 槽的镜像（含 rebase 补丁、HDR2 封装、DTS、config、profile、base-files、`mt76` 打包），再加 1–2 人日实机 bring‑up/验证（无串口，风险高，需 B 槽回退）。**WED/NPU 第二阶段**：把 `airoha_kernel` 的 EN7523 驱动（eth/wed/npu/tso/ppe 差异）拆成 OpenWrt patches 或直接用外部内核树 + PR 20104 的 mt76/DTS/config，估计 3–10 人日且高风险（PR 未合、外部树 provenance、NPU 固件）。

---

## 9. 缺口清单（按优先级/难度）

| 优先级 | 缺口 | 现状 | 难度 | 方案/来源 |
|---|---|---|---|---|
| P0 | EN7523 以太网驱动（FE/QDMA/GDM/PPE） | 主线无；本地树无 | 中（补丁现成，rebase 工作量） | 930‑42/45（参考工程）或 `airoha_kernel`；实机验证：参考板 |
| P0 | EN7523 交换（MT7530 兼容 DSA） | 主线有 EN7528/EN7581，无 EN7523 | 低（930‑43） | 参考工程 930‑43 |
| P0 | PCIe root‑complex quirk | 主线无；参考板证实必需 | 低（补丁现成） | 110 补丁；X3 同 ID |
| P0 | 内核 load/TEXT_OFFSET 适配 | 本地树用 0x80200000/默认 TEXT_OFFSET；X3 需 0x80088000/0x88000 | 低（但错则无声死机） | 100 补丁（改 0x88000）+ loadaddr |
| P0 | MT7916 固件+EEPROM 打包 | OpenWrt 包缺 eeprom bin | 低 | 0004 或 006 补丁 |
| P0 | HDR2+FIT 封装 + 分区/rootfs 落 B 槽 | 本地树 image/Makefile 产裸 FIT + 128k 偏移；X3 U‑Boot 需 HDR2 + mtd9 | 中（等 boot_format 报告） | 新增 Build/hdr2 脚本；方案 B/A |
| P0 | X3 DTS（eth/switch/pinctrl/分区） | 本地 dtsi 无 | 中 | 参考板 DTS 改 |
| P0 | profile/base-files/02_network/upgrade | 本地无 | 中 | 参考工程模板 + X3 分区名 |
| P1 | MAC（eth/lan/ra） | X3 无可用 U‑Boot env；vendor 存在 /fhconf | 中 | DTS 固定或 preinit 读 vendor；Wi‑Fi eeprom MAC 或 DT override |
| P1 | LED/按键 GPIO 映射 | 参考板不适用；vendor tcledctrl/7529_62led.conf | 中 | lead 的 x3dts/实测；先只做 reset 键 |
| P1 | X3 NAND 芯片/BMT 状态确认 | 未知；尾部 raw 未 dump | 中/风险 | 只读确认；不写 raw tail；参照参考文档不启用 bmt-v2；必要时在 U‑Boot/厂商工具侧读 BMT |
| P1 | 分区/overlay 持久化方案 | 方案 A 只读 rootfs；B 需 U‑Boot 校验结论 | 中 | 方案 B/C 或 A+UBI(mtd11)（需备份 /fhconf） |
| P2 | 有线 PPE flowtable offload | 代码在主线 airoha_ppe；EN7523 配置在 930‑45；参考板未测 | 中–高（需验证/调参） | nft flowtable + 调试；先测再承诺 |
| P2 | WED/NPU（Wi‑Fi offload） | 主线无；`airoha_kernel` 有 `airoha_wed`（en7523）；PR 20104 mt76 补丁 | 高（WIP/未合） | 第二阶段：外部内核树或移植；OpenNPU 固件；需先解决 X3 NPU 固件（vendor npu_rv32/data 或 OpenNPU） |
| P2 | Thermal/Watchdog | 本地无节点/未配 | 低–中 | 参考板不做；需要时用 airoha_kernel/PR 20104 |
| P3 | PON/xPON | 主线无；PR 20104 draft；参考工程只到 O1→O2 | 很高 | 不做（当前场景不需要） |
| P3 | USB | X3 无 USB（usb_num=0） | — | 不做 |
| — | 2.5G/HSGMII 上联 | **实测不存在**；X3 仅 4×GE | — | 修正预期 |
| — | 混合方案（4.4 内核 + OpenWrt 用户态） | 4.4 无 nft、vendor Wi‑Fi 非 nl80211、procd/netifd 兼容性差 | 高/低收益 | 不推荐 |

---

## 10. 风险点

1. **无串口调试**：X3 无外露串口；load/TEXT_OFFSET/HDR2/分区任一错 → 无日志、可能反复重启；A 槽必须保留、只写 B 槽、先用 `flagB`/`fhbootflag set 1` 切换并验证回退。参考板文档：地址错时“UART 完全静默、watchdog 约 350s 复位”；PCIe MMIO 误读会永久挂死需断电（**调试时绝不先读 BAR**）。
2. **HDR2 封装未知**：X3 U‑Boot 的 `imgread` 解析 HDR2+FIT 的字段（`size`、版本串、hash/CRC、`tclinux_info`）需 boot_format 报告；HDR2 字段错可能被 U‑Boot 拒绝或 `bootm` 失败。若 boot_format 发现 U‑Boot 对 B 槽要求严格，可能需要额外脚本/签名兼容工作。
3. **rootfs 头/分区校验**：U‑Boot 是否校验 0x2900000 的 rootfs FIT 头未知 → 方案 A/B/C 的取舍依赖该结论；rootfs 非对齐（A）会失去可写 rootfs_data；改 mtd11 UBI 会动 vendor `/fhconf`（先备份 `mtd11.bin` 已有）。
4. **BMT/坏块**：X3 的 BMT 状态未知，尾部 raw 不可写；若目标分区存在坏块，raw 写入可能损坏；不要加 `mediatek,bmt-v2`；写前只读确认（或先用厂商 mtd 工具/ U‑Boot 只读查看）。
5. **补丁 rebase 冲突**：930‑45（3055 行）基于 10‑02 的 `airoha_eth`，本地树 12‑29 有 ~57 个新 airoha patches（net/airoha 很多）；冲突可能导致驱动行为变化（新多 netdev/LRO/PPE 逻辑）。备选：把 OpenWrt 树降到参考的 9b95be91 快照做首版（但会失去近 3 个月修复，不推荐）；或基于 `airoha_kernel` 最新 EN7523 代码重切（更接近 12 月状态，但驱动改动更大，且含 WED/PON 等未验证代码）→ **建议先用参考 930‑42/43/45 在本地树上试 rebase，冲突集中在 930‑45；记录冲突并逐块按本地新 API 调整**。
6. **MT7916 EEPROM/校准**：默认 `mt7916_eeprom.bin` 无 per-unit RF 校准（参考板也如此，可工作）；X3 的 EFuse 若不为空则可能走 efuse 路径；`/fhdata/wlan` 的校准读取未做；MAC 随机问题必须解决。
7. **性能预期**：参考板无 WED 只有 200–400Mbps 手测；X3 2×A53 的 Wi‑Fi/转发上限可能受 CPU 限制；有线 flowtable offload 未验证；WED/NPU 路线未成熟且 NPU 固件与 X3 的 vendor npu_rv32.bin 兼容性未知。若 lead 的“性能最优”是硬指标，需要接受第二阶段的高风险/投入，或先用 MT7916 标准路径 + 有线 PPE offload 验证。
8. **PR #20104/`airoha_kernel` 的 provenance/维护性**：个人 fork/vendor-derived（参考文档明确提醒上游前需确认 provenance）；PR 未合、dirty；未来 rebase 成本高。第一里程碑尽量只用参考工程已实机验证的 4 个补丁，少引入外部内核树。
9. **X3 型号差异**：同 SoC 的 MikroTik E50UG（EN7523）/e60iUGS（EN7562）/TP‑Link XX230v 等 PR profile 可作参考，但 X3 的 LED/MAC/分区/Bootloader 均不同；不要假设“同 SoC 即同板”。
10. **`source-only` 语义**：所有内核模块必须进 `DEVICE_PACKAGES`；不能 `apk add kmod-*`；参考工程为此维护自建 kmod feed。X3 首版控制 `DEVICE_PACKAGES` 体积（RootfsB 28MB 限制）。

---

## 11. 下一步建议（给 lead 的决策项）

1. **拍板路线**：接受“第一里程碑=主线+参考工程 A 补丁集（无 WED）”，还是要求首版即 WED/NPU（则要接受外部内核树/PR20104 和高风险）。建议前者。
2. **等/并读 boot_format 报告**：确认 HDR2 字段、U‑Boot 对 B 槽 rootfs 校验、`tclinux_info`、`fhbootflag` 行为，再定分区方案 A/B/C 与 HDR2 封装脚本。
3. **允许做一次“拷贝树 rebase 验证”**：在不改 lead 正在编译的 openwrt 树的前提下，我可以把 `target/linux/airoha` + `package/kernel/mt76` 拷到临时副本，试 `git apply --check` 930‑42/43/45 + 100/110 + 0004，产出冲突清单/重切补丁（只读原树）。
4. **确认 X3 NAND 芯片与 BMT 状态**（只读；可问厂商 U‑Boot `mtd`/只读命令；或从 `/var/poweron.log` 早期启动行/RAM dump 找），以及 `/fhdata/wlan` 中是否有 MT7916 校准数据。
5. **确认 X3 LED/按键/GPIO**（lead 的 x3dts/实测），第一版可后置。
6. 若走第二阶段：先做“有线 PPE flowtable offload”验证（不引入外部内核树），再做 WED/NPU（引入 `airoha_kernel`/PR20104，单独立项）。

---

## 12. 关键证据索引（便于复核）

- OpenWrt 本地树：`target/linux/airoha/Makefile`（SUBTARGETS/KERNEL_PATCHVER）、`en7523/target.mk`、`en7523/config-6.18`、`image/Makefile`（loadaddr 0x80200000）、`image/en7523.mk`（仅 EVB）、`dts/en7523.dtsi`、`dts/en7523-evb.dts`、`patches-6.18/`（200 个；无 930‑42..51、无 609‑02、有 256‑02/259‑04/900/901）。
- Linux 6.18.71：`drivers/net/ethernet/airoha/airoha_eth.c:3319-3322`（of_match 仅 en7581/an7583）、`airoha_npu.c:601`（仅 en7581-npu）、`drivers/net/dsa/mt7530-mmio.c:15-16`（en7581/en7528-switch）、`mt7530.c:3473-3503`（ID_EN7581/ID_AN7583/ID_EN7528）、`mt7530.h:22-24`、`drivers/net/wireless/mediatek/mt76/mt7915/pci.c:20-30`、`drivers/net/wireless/mediatek/mt76/mt7996/pci.c`（npu_init 仅 mt7996）、`drivers/mtd/mtdpart.c`（非对齐→强制只读）、`drivers/net/mdio/mdio-airoha.c:261`（仅 an7583-mdio）、`drivers/pci/controller/pcie-mediatek.c:1253`（mt7622-pcie）、`pcie-mediatek-gen3.c:1364`（en7581-pcie）、`drivers/phy/phy-airoha-pcie.c:1274`（en7581-pcie-phy）、`drivers/watchdog/airoha_wdt.c:197`、`drivers/thermal/airoha_thermal.c:473`。
- 参考工程（`/tmp/x3-feas/econet-42x6`）：`README.md`、`docs/ethernet.md`（§1–§8：为什么 stock OpenWrt 不行、930‑42..51 表、DTS、config、02_network、实机证明、吞吐 200–400、未做项）、`docs/wifi.md`（§1–§8：7906/790a 表、两套固件、load order、EEPROM 缺包 -110、MAC/DT nvme、WED 未做）、`docs/pcie-root-cause.md`（BAR0 0x0c/2^33、PCI_COMMAND 0x0140、quirk、MMIO 挂死）、`docs/booting.md`（HDR2/FIT/load-address/TEXT_OFFSET、vendor U‑Boot 不支持裸 FIT——**注意：这是参考板的 U‑Boot，X3 的 U‑Boot 支持 HDR2+FIT+imgread，不能直接套结论**）、`docs/sysupgrade.md`（槽 B、mtdsplit_fit、devtmpfs/MTD_BLOCK、BMT v1 空表/不要 bmt-v2、mtd 设备号）、`docs/hardware.md`（BMT 位置/值）、`openwrt/overlay/target/linux/airoha/patches-6.18/930-42..51, 100, 110, 202-30, 610`、`openwrt/patches/0001..0005`、`openwrt/overlay/target/linux/airoha/dts/en7523-vgp42x6v1.dts`。
- PR #20104（`/tmp/x3-feas/pr_files_*.json`、`pr20104.json`）：`target/linux/airoha/dts/en7523.dtsi`（eth/switch/wed/npu/pinctrl/opp 等）、`en7523/config-6.18`（AIROHA_DRAMC/GE_SOC_PHY/THERMAL/EN8801S 等，本地树无）、`image/Makefile`（loadaddr en7523=0x80208000）、`package/kernel/mt76/patches/{170,0300,0301,0302,006,210,400}`、`package/firmware/opennpu/Makefile`、`include/kernel-build.mk`（CONFIG_EXTERNAL_KERNEL_TREE）。
- `airoha_kernel`（GitHub API 查询）：`drivers/net/ethernet/airoha/` 文件列表含 `airoha_wed.c`、`airoha_tso.c`、`airoha_xpon.c` 等；`ak_airoha_eth.c:9660-9670`（of_match 含 `airoha,en7523-eth`，`airoha_en7523_soc_data` 在 9364 附近）；`ak_airoha_wed.c:160-180`（`en7523_wed_data`、`airoha,en7523-wed`）；提交 2026‑12‑27/30。
- X3 解包：`/tmp/x3-feas/vendor.dts`（vendor DT）、`/tmp/x3-feas/kernA.fit`、`/tmp/x3-feas/uboot.bin`（U‑Boot 字符串）、`/tmp/x3-feas/rootfsA_hdr.bin`/`mtd6`（rootfs FIT，filesystem@1 data 0xcc）；`x3-owrt/RE_X3.md`；`x3-owrt/x3dts/x3_board.dts`（lead 已解出）。
- X3 live（只读）：`/proc/cmdline`（root=/dev/mtdblock5、tclinux_info）、`/proc/mtd`（15 分区）、`/proc/net/dev`（eth==eth3）、`brctl show/showmacs`、`/sys/class/net/*`、`/sys/bus/pci/devices`、`/var/deviceinfo`（port_num=4/usb_num=0）、`/var/poweron.log`（ephy_addr 9..12、PPE 512、HWNAT 64B/512/16384、led path 7529_62led.conf）、`/proc/modules`（vendor 模块清单）、`/sys/class/leds` 空、`/proc/bus/input/devices` 空。

---

### 附：对任务原始假设的修正提醒

1. **“eth = 2.5G/HSGMII 上联”不成立**：live 计数证明 `eth` 是 GDM1 conduit、与 eth3 同源；X3 只有 4×GE（port_num=4），当前上联在 LAN4（eth3）。`eth` 的 `phys_port_name`/`iflink` 也只是 netdev 名，不代表独立 2.5G 口。（vendor DT 的 `pon_hsgmii`/`sgmii_*` 是 PON/USB/PCIe serdes，不是以太网 2.5G PHY。）
2. **“EN7523 FE/QDMA 基址与 AN7581 不同（0x1fb58000 vs 0x1fb56000）”需修正**：EN7523 vendor `frame_engine` 的 0x1fb54000/0x4000 覆盖 QDMA0（0x1fb54000）+QDMA1（0x1fb56000），与 AN7581 相同；0x1fb58000/0x8000 是 GSW（与 AN7581 switch@1fb58000 相同）。**真正的差异是 NPU（1e800000/0x60000+1e900000/0x313000、7 IRQ）和 PPE 数量/FOE 大小、XSI/PCS（X3 不需要）**。
3. **“MT7916 不被主线支持”不成立**：MT7916 = 14c3:7906（mt7915e 主设备）+ 14c3:790a（hif2），主线 mt7915e 原生支持；缺的只是 eeprom bin 打包与（可选的）WED/NPU offload。
4. **参考板的 U‑Boot 结论不能直接套 X3**：参考板 U‑Boot 不认裸 FIT、只认 HDR2；X3 的 U‑Boot 自身用 `imgread` 读 HDR2+FIT 且 `bootm` 可用，所以**主线镜像有机会让 X3 自动引导**（不必手敲命令），但要 HDR2 字段/TEXT_OFFSET 0x88000/load 0x80088000 正确。
5. **“ATF 预留 0x80000000..0x80200000”是 OpenWrt EVB/参考板的数；X3 vendor DT 只预留 0x80000000..0x80040000**，且 vendor 内核加载在 0x80088000。X3 必须用 0x88000/TEXT_OFFSET 0x88000 这套数（保守 reserve 到 0x80088000）。

---

## 更正注记（2026-12-30 18:30，独立审核 audit-1/audit-2 后）
1. **§6.1 的"方案 B（推荐）"作废**：U-Boot `load_image` 会在 `RootfsX` 基址（B 槽=0x2900000）硬校验 `0xd00dfeed`，且会从 `rootfs_base + off_dt_strings` 读字符串表；若把 OpenWrt squashfs 直接写到 0x2900000（覆盖 vendor rootfs FIT 头），`bootflag=1` 时 `Parse second image fail.`，B 槽不可引导。
   - **正确做法二选一**：**方案 A（本实现采用）** 保留/重建 0x2900000 处合法 FIT 头（`data` 偏移 0xcc、strings 在镜像内），squashfs 写到 0x29000cc；mtd9=RootfsB_Data 非对齐→只读；无 rootfs_data → tmpfs overlay（重启丢配置；M1 验证用）。**方案 C**：mtd9=rootfs@0x2920000（对齐，mtdsplit 出 rootfs_data，持久 overlay），0x2900000..0x2920000 放紧凑 FIT 头（strings 放在该窗口内不被覆盖处），squashfs 写 0x2920000（M2 持久化再上）。
   - 详见 `reports/boot_format.md` §2/§4.2/§6、`reports/flash_plan.md`、`tools/x3_image_pack.py`（pack_rootfs 自检与原厂逐字节一致）。
2. **§8 改动清单补充**：DTS 里 `mtd1=flagA@0x200000`、`mtd2=flagB@0x280000` 必须**可写**（供 OpenWrt 内远程回 A）；已改 `dts/en7523-sr3101fa.dts`。`loadaddr/TEXT_OFFSET` 为 target 级改动，EVB 的 memreserve/usable-range 需同步（本次不构建 EVB，但已记录）。
3. **工作量**：2–4 人日偏乐观，实际按 4–8 人日 + 缓冲；**M1 不宣称性能最优**（stock 有 WHNAT/WED/NPU/PPE；M1 先功能可用，M2 有线 PPE flowtable、M3 WED/NPU）。
4. **kexec/initramfs 预验证已排除**：stock 内核 `# CONFIG_KEXEC is not set`、`# CONFIG_BLK_DEV_INITRD is not set`、`# CONFIG_WATCHDOG is not set`（A/B 内核 config 相同）；首次新内核只能经 U-Boot 从 flash 引导；无串口时失败=只能拆机 TTL/编程器。**刷写前须用户书面确认**。
5. **根文件系统容量**：squashfs ≤ `0x1bffc8c`（非 0x1bfff34）；`x3_image_pack.py` 已加 5MiB/0x1c00000 硬校验。
6. **原厂 B 槽可启动性**：离线证据（同版本串 7.3.267.0_v000、同 init 脚本、共享 /fhconf /fhdata/MAC、telnet CGI 同机制）→ 大概率可起可回写；但仍非零风险（B 起不来同样只能拆机）。原厂 B 内核 `4.4.115 … Fri Jun 30 01:28:11 CST 2023`。
