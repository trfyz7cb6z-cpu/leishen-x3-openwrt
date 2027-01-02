# M3（fork 6.18.64：WED/NPU + TSO/LRO + thermal/cpufreq + OpenNPU + iperf3）验收/回退清单（**M3c 2026-12-31 11:05 rebuild #2：WiFi 性能修复 = NPU-RX-off + 原厂 EEPROM + 160MHz；M3b 01:41 上机 33/33×2 历史保留；M3c 审核 `audit_m3c_*.md`（轮2 addendum：image/flash/wifi 均 GO）、**11:09 已刷；clean 33/33、二次 33/33**；结果见 §14/`flash_exec_log.md §9`**）

> **状态（2026-12-31 02:10）：M3a 00:50 上机（WiFi 失败）；M3b 01:41 上机 → clean 首启 33/33、二次重启 33/33、WiFi/NPU/flowtable/基准实测通过；当前 M3b 在 B；A 槽 stock 未动。**历史流程：M2→`rollback`→stock A→`flash`→ `postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66`（M3 **33 项**：16 基础 + 17 M3（含 WiFi AP/40MHz/80MHz/hostapd ubus）；PPE 三态：AP 模式 `not-triggered PASS`、路由 `successfully` PASS、`CPU-direct` FAIL）→ 验收 → 二次重启 → 基准。**回退**：`rollback --reboot` 或串口 `fhbootflag set 0`；M2 镜像已备份 `out-m2-20261230/`（KernelB.pad `45b80f88…`、RootfsB.pad `4eb1af15…`），M3 失败可回 A 后重刷 M2——**注意 9010 服务须切到 `out-m2-20261230` 或另起 9012 并以 `--port 9012`/`--outdir out-m2-20261230` 运行**（否则下载 sha mismatch）。`rollback` 不读本地 out（只 HTTP flag-A `250e4347…`，M2/M3 同值；9010 现服务 M3，实测 pads sha 正确）。

## 0. 刷前
- [x] `x3_verify_out.py` PASS（M3b：`B tclinux_info [0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66]`、HDR2 `0x437058`/CRC `0x6c74e113`/FIT `0x436f58`/koff `0x6d5c`/klen `0x42fe87`；postcheck `--tclinux` 传 M3 值或 env `X3_TCLINUX`；默认 M2 值）；packer 容量 rootfs ≤ 0x6fff34；`out/SHA256SUMS.txt`/`out/build/SHA256SUMS.txt` 更新；audit-m3-kernel + audit-4（rootfs/镜像）+ audit-5（刷写/门禁/验收）报告齐、P0/P1 关闭。

## 1. 启动/内核（`postcheck --mode openwrt` + 手工）
- [ ] SSH 可登；`uname -r`=**6.18.64**；cmdline `root=/dev/mtdblock9 ro rootfstype=squashfs ... bootflag=1 ... tclinux_info=…`（M3 值）。
- [ ] `dmesg | grep -iE 'OpenNPU|npu|airoha_npu|firmware'`：NPU 固件加载 `OpenNPU v8.0.0_KITE…`/probe 成功（若 `request_firmware` -ENOENT/超时 → 记录；可能 NPU built-in 早于 rootfs；见 audit-m3-kernel 结论）。
- [ ] `cat /sys/module/mt7915e/parameters/wed_enable`=`Y`/`1`；`dmesg | grep -iE 'wed|wdma|whnat'`（`wed0/wed1`、`airoha_wed` add_hw、WHNAT）；`/sys/kernel/debug/airoha_npu/{status,rings,counters}`、`/sys/kernel/debug/wed1/*`、`/sys/kernel/debug/ieee80211/phy0/mt76/npu_rx` 存在合理；`/sys/module/airoha_eth/parameters/en7523_wdma_bind`（默认 1）、`en7523_wifi_fp_*`。
- [ ] `mt7915e 0000:01:00.0` + `mt7915e_hif 0001:01:00.0` 均 probe；`phy0/phy1`、`phy0-ap0/phy1-ap0` 起；无 `-EOPNOTSUPP`/probe fail；`dmesg` 无 oops/panic/`QDMA DMA engine busy timeout`。
- [ ] `/proc/mtd`：mtd0..mtd12（rootfs_data mtd11、config mtd12）；`mount`：`overlayfs:/overlay` + `/overlay` jffs2（无 /tmp/root）；`df /overlay`；A 槽 mtd3ro/mtd6ro stock；`mtd1ro/2ro`=40e51ca7…；flag 双 B。
- [ ] 热/调频：`cat /sys/class/thermal/thermal_zone0/temp`（合理）；`/sys/devices/system/cpu/cpu0/cpufreq/{scaling_available_frequencies,scaling_cur_freq,scaling_governor}`（500–1100MHz/ondemand）；异常则记录并评估禁用（必要时改 config 重编）。

## 2. Web/LuCI/服务
- [ ] `GET /`=200；`/cgi-bin/luci/`=403+X-LuCI-Login-Required+登录页；`admin`/`change-me-wifi` 与 `root`/`f1ber@dm!n334450` 均能登录（ubus + HTTP POST）；中文；`/etc/config/rpcd` admin 段=1；`/etc/shadow` root `$1$x3salt$…`。
- [ ] `iperf3` 存在；`hostapd`/`wpa_supplicant`（或 wpad）进程起；LuCI 无线页正常；**LuCI“刷写固件”页不应能写 flash**（X3 无 sysupgrade；核 audit-m3-kernel 的 sysupgrade/platform.sh 结论；**不要**真的用 LuCI 刷写）。
- [ ] `99_x3_setup` 首启只跑一次；`uci show wireless`（radio0 ch9 HE40 noscan、radio1 ch153 HE80、BSSID `:30/:38`、`X3`/`X3_5G`/`change-me-wifi`）；2.4G `iw dev phy0-ap0 info` width **40MHz**、5G 80MHz；客户端自动重连；`ip neigh`、ping 网关/外网；**WED/NPU 后 AP 仍正常收发**（客户端能上网；若 AP 失聪/beacon 异常 → `wed_enable=0` 或回退 M2）。
- [ ] flowtable：`nft list flowtables`/`nft list ruleset | grep -A6 flowtable`：devices 含 lan1..4 + phy0-ap0/phy1-ap0、`flags offload`；`dmesg | grep -i 'Hardware flow offloading'` 不出现（出现=回退软件）；`/sys/kernel/debug/ppe/bind`。

## 3. Offload 验证（关键）
- [ ] **Wi-Fi offload**：让 5G 客户端产生流量（测速/下载/或临时 iperf3 客户端）；观察 `/sys/kernel/debug/airoha_npu/{status,rings,counters}`、`mt76/npu_rx`、`en7523_wifi_fp_*`、`/sys/kernel/debug/wed1/txinfo`、`/sys/kernel/debug/ppe/bind`；CPU（`/proc/stat`）在流量下占用；EX530v 参考（下 ~100MB/s CPU 6–12%、上 ~58MB/s CPU ~6%）不照搬；X3 实测为准。
  * 若 AP/桥接模式不绑定/不生效：如实记录（EX530v 为路由模式）；评估临时路由模式验证（WAN=LAN4 + LAN=lan1..3+WiFi 192.168.2.1/24 + DHCP；用户手机/笔记本做客户端；测完恢复默认 AP 配置——`rollback→flash` 重刷 M3 出厂或 `uci` 恢复；需用户同意维护窗口）；不配合则只做计数器/CPU 证据并写明限制。
- [ ] **有线 PPE flow offload**：路由模式 + LAN 侧有线客户端（笔记本接 lan1..3 或 iperf3 客户端）；`nft` flowtable/hw、`/sys/kernel/debug/ppe/bind`、CPU、吞吐；AP 模式 0 flow 如实记录；EX530v 参考 ~890Mbps 不照搬。
- [ ] 若 NPU/WED 异常：`wed_enable=0` 验证无 offload 时 M3 仍稳定；再决定保留 M3 或回 M2。

## 4. 基准（补 `reports/benchmark.md`）
- [ ] `x3_bench.py --mode openwrt --runs 3 --size 256`（HTTP）+ **iperf3** 双向 20s×3（host `iperf3 -s` 已起；`-c 192.168.1.15 -t 20` / `-R`；记 Mbps、retransmits、CPU busy）；M3 vs M2 vs stock（同 host/同文件；工具差异注明）。
- [ ] WiFi：station dump 速率/信号 + 客户端测速（若配合：5G/2.4G 下/上；M3 vs M2 vs stock）；CPU 空闲/负载。
- [ ] 启动时间（到 SSH/overlay ready/Web 200）；`free -m`；`/overlay` 用量；包数。

## 4.1 路由/NAT + PPE/WED/NPU 实测（可选，需用户配合；不配合则如实记录限制）
- **目的**：AP/桥接模式无 L3 forward → 0 flow、PPE/WED/NPU 数据面不加速（NPU RX 等 WiFi 计数可能仍动，但 PPE hw offload 需路由）；`forwarding/nft` 只有路由模式才能证 `flowtable ft` hw offload 与 WED/NPU 加速。**不得引用 EX530v 的 890Mbps/100MB/s/58MB/s 当 X3 实测**。
- **前置**：用户同意维护窗口 + **有线笔记本接 X3 lan1**（恢复通道：WAN 侧 192.168.1.15 管理面不可达；X3 LAN 侧 IP 192.168.2.1）＋笔记本 iperf3（或手机 HTTP 下行 `http://192.168.1.15:9011/bench256.bin`，host 在 WAN 侧运行 9011 HTTP/iperf3 server）。
- **切换**（uci；X3 持久 overlay，**reboot 不会恢复默认**）：
  `uci set network.wan=interface; uci set network.wan.device='lan4'; uci set network.wan.proto='dhcp'`；`uci set network.lan.device='br-lan'`（lan1..lan3 + WiFi；lan4 从 br-lan 移除 `uci del network.lan.ports` 再 `uci add_list network.lan.ports='lan1'...'lan3'`）；`uci set network.lan.ipaddr='192.168.2.1'`；`uci set dhcp.lan.ignore='0'`；`uci set firewall.@defaults[0].flow_offloading='1'`/`_hw='1'`；`uci commit`；`/etc/init.d/network restart`（或 reboot）；笔记本接 lan1 取 192.168.2.x，SSH `root@192.168.2.1`。
- **测**：① 笔记本 `iperf3 -c 192.168.1.15 -t 20`（上行 LAN→WAN）与 `-R`（下行）；同时看 X3 CPU、`nft list flowtables`（devices 含 lan1..3+wan+phy*-ap*，flags offload）、`/sys/kernel/debug/ppe/bind`（FOE 绑定/计数）、`dmesg | grep -i 'Hardware flow offloading'`（应无→hw 生效；出现=回退软件）、`/sys/kernel/debug/airoha_npu/{status,counters}`；② A/B：`uci set firewall.@defaults[0].flow_offloading_hw='0'; uci commit; /etc/init.d/firewall reload` → 软件路径对照（吞吐/CPU），再改回 1；③ WiFi 客户端（5G/2.4G）在路由模式下用手机/笔记本测速/下载（NPU/WED 计数、CPU）；④ 记录数字/方法/限制。
- **恢复默认 AP**（必须做完）：`jffs2reset -y`（清 overlay→重启回首启默认；会丢 overlay 配置）**或** 先备份 `/etc/config` 再还原（`tar -C / -cf /tmp/cfg.tgz etc/config`；恢复后 `reboot`）**或** `rollback --reboot`→A→`flash --outdir out` 重刷 M3 出厂；恢复后 `postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66` 33/33 + WiFi 客户端恢复 + A 槽校验；恢复后清理测试痕迹。

## 5. 稳定性/持久化/回退
- [ ] 二次重启：postcheck（M3 版）全 PASS；marker/uci 持久；WiFi/Web/overlay 保持；`dmesg` 无 oops；NPU/WED 仍正常；客户端重连。
- [ ] 30min 观察（可选）：无 oops/`QDMA busy`/热异常；NPU counters 无 fatal；客户端持续可用。
- [ ] 回退演练（可选）：`rollback --reboot` → A 槽原厂；M2 备份 `out-m2-20261230/` 可重刷（`--outdir out-m2-20261230`）。
- [ ] 记录 `flash_exec_log §7`（M3）、`benchmark.md`、README/RE_X3 §12/out说明/00 导航/救援包；归档 SHA256/zip；audit 报告落盘并复核关闭。

## 6. 构建期 P0 教训（2026-12-30 23:17，已修）
- **P0**：M3 用 `CONFIG_KERNEL_GIT_CLONE_URI`（git 内核）时，OpenWrt `include/kernel-defaults.mk` 的 git-clone 分支 `Kernel/Prepare/Default` **只解包、不调用 `$(Kernel/Patch)`** → `target/linux/airoha/patches-6.18/` 全部 165 个补丁（含 `100-ARM-airoha-set-TEXT_OFFSET-0x88000.patch`）**在 M3 构建里不生效**；build4 初版 `vmlinux` Entry/_text=`0xc0008000`（应 `0xc0088000`），FIT load/entry=0x80088000 与链接地址差 0x80000 → 必然起不来。
- **修复**：把 `textofs-$(CONFIG_ARCH_AIROHA) := 0x00088000` 直接提交进本地内核仓（`m3-work/src/kernel-git` 分支 `airoha_all` commit `90c10c1bc`）；删旧内核 dl tarball + 内核 build dir；build5 重新 prepare/编译。`patches-6.18/100-...` 保留作文档/非 git 构建等价。
- **审核确认**：audit-m3-kernel 独立复核同根因（`kernel-defaults.mk:25-36`）；并核对 `CONFIG_PHYS_OFFSET=0x80000000`；`CONFIG_ARM_APPENDED_DTB=y` 只影响 zImage/compressed，raw `Image` 无 appended dtb；fork `uart1`+`OF_EARLYCON_DECLARE` 正常；Image 15,303,104B → lzma 4,388,441B → FIT total ≈4.40MB < 0x500000（余 ~840KB）；NPU `=y` built-in 时 `request_firmware_direct` -ENOENT → `-EPROBE_DEFER`+每 1s 重试（`NPU_FIRMWARE_RETRY_MS=1000`），rootfs 挂载后 `/lib/firmware/airoha/*` 可读即加载（**不构成必挂**；audit-m3-kernel 核 `airoha_npu.c:38/1735-1750/1886-1893`）；`wed_enable` 默认 true（`mt7915/mmio.c:16`）。
- **修复后必须验**：`vmlinux` Entry=`0xc0088000`、`_text=0xc0088000`、`vmlinux.lds . = 0xC0000000 + 0x88000`；`Image` raw ARM32；FIT load/entry=`0x80088000`；`KernelB.bin ≤ 0x500000`；`root.squashfs ≤ 0x6fff34`；`x3_verify_out.py` PASS。
- **bad0 影响**：M3 只依赖 kernel-git 内容（非 patches-6.18）；audit-m3-kernel 正逐项核对 fork patches 的实质内容是否都在 kernel-git（重点 886 UART、924 NPU mailbox、181/123/121 NPU fw、194 LRO、029 SPI、915-01 flowtable、DSA/mt7530、930/940 等价物）；缺口必须进 kernel-git 或重新走 tarball+patches 路径。
- **修复验证（23:29，lead 实测）**：`vmlinux` Entry=`0xc0088000`、`_text=0xc0088000`、`_stext=0xc0100000`、`_etext=0xc09da1f8`；`arch/arm/Makefile` 第 175 行 `textofs-$(CONFIG_ARCH_AIROHA) := 0x00088000` ✓；`Image` raw 14,778,816 B（23:29）；build5 已进入包编译（openssl/npu-fw/wireless-regdb/dropbear…）。

## 7. audit-m3-kernel 第一轮（23:32，`reports/audit_m3_kernel.md`）要点
- **P0-1**（已修并验证 Entry/_text=0xc0088000）：根因=git-clone 模式不应用 patches-6.18；修复=kernel-git `90c10c1bc`；build5 重编；lead 23:29 实测 Entry=`0xc0088000`、`_text=0xc0088000`、`_stext=0xc0100000`、`_etext=0xc09da1f8`；`Image` 14,778,816B。
- **P0-2**（设计性）：`patches-6.18` 165 个在 M3 均不生效（git-clone 模式 `Kernel/Prepare` 不调 `Kernel/Patch`）；M3 只依赖 kernel-git HEAD；**任何 X3 内核改动必须进 kernel-git**；audit 核 HEAD 自洽（165 patch 内容对照，未发现缺失必需功能；唯一需加的 textofs 已进）。
- **P1-1（已通知 m3-port 修，仅 base-files）**：fork `platform.sh` 对 `leishen,sr3101fa` 无 case → 默认 `platform_check_image return 0` / `platform_do_upgrade → nand_do_upgrade`；默认拒绝，但 LuCI "Force upgrade"(`-F`) 会进 nand 路径 → 失败+`reboot -f`（不写）或极端 tar 写坏分区；M2 是显式拒绝（回归）。修复：`platform_check_image` 对 X3 `return 74`（forceable=0）、`platform_do_upgrade` `return 1`。
- **P2-1**：`ubox` 也装 `/etc/modules.conf` 可能覆盖 target 的 wed_enable 行（默认 `wed_enable=true`，不影响功能；但 notes 需一致；m3-port 会在 `99_x3_setup`/`90-x3-wed` 幂等追加并核 rootfs）。
- **P2-2**：`x3_flash.py` M3 适配：`--tclinux` 参数（M2 默认值保留；M3 用 `x3_verify_out` 输出值）；`preflight` 的 B==stock 检查对 M2/M3 不适用（M2→M3：rollback→stock A→直接 flash；preflight 16+2 预期 FAIL）；`write_test` 尾块假设只对 stock/M2；postcheck 加 M3 断言（6.18.64、NPU/OpenWED/PPE/thermal/cpufreq/iperf3、flowtable、WiFi 40/80MHz 等）；`--mode stock` 不变。
- **PASS（已独立核）**：NPU 固件加载时序（built-in `request_firmware_direct` -ENOENT→`-EPROBE_DEFER`+1s 重试，rootfs 挂载后可读）；`wed_enable` 默认 true（`mt7915/mmio.c:16`）；DT 绑定（pcie0→devfn0→`mt7915@0,0`，WED0，hif2 无节点）；mt76 用内核 `airoha_offload.h`、`CONFIG_MT76_NPU`/`MT7915_NPU`；UART（8250_en7523 固定 20MHz 自算 115200，DT 20MHz 正确）；CMDLINE（`FROM_BOOTLOADER=y`，U-Boot root=/dev/mtdblock9 生效）；MTD split 不误触发；分区元组 M2==M3；rootfs_data/JFFS2；内存 reserved 无重叠≤512MB；OpenNPU 固件与 EX530v release 逐字节一致；口令 hash 独立复算；`02_network`/WiFi path/`radio_exists` 匹配。
- **第二轮**（`M3W/out` 出来）：audit-m3-kernel §11/§12（产物/rootfs/镜像/独立 pack+verify/编译日志/修复复核/最终 go-no-go）；audit-4（rootfs/镜像）+ audit-5（刷写/门禁/验收/基准）随后。

## 8. audit-m3-kernel 第二轮/最终结论（00:30–00:33，`audit_m3_kernel.md` 132KB）→ **PASS / GO**
- **独立重打包逐字节一致**：`$B/Image`(52997093…)+dtb(6640028f…)+root.squashfs(14ce0b10…)+模板 → `x3_image_pack` → 与 `M3W/out` 6/6 文件 SAME（`KernelB.bin 9230446a…`/`KernelB.pad 68cdc9fe…`/`RootfsB.bin 46efd506…`/`RootfsB.pad 99037330…`/flag 同）；`x3_verify_out` 对 `M3W/out` 与 `x3-owrt/out` 均 PASS；`out/SHA256SUMS.txt` 6/6、`out/build/SHA256SUMS.txt` 11/11 OK；`out/` 与 `M3W/out` 关键产物同哈希（manifest `02f24d4c…`、wireless `43a02a3c…`）；`openwrt.config`==`O/.config`、`kernel.config`==`$K/.config`；manifest 149==apk list==world。
- **FIT/vmlinux/DTB**：独立抽 FIT dtc：`kernel@1 load/entry=<0x80088000>`、`compression=lzma`、`hash sha1=af9e9305…`、fdt@1 27,631B；`vmlinux` Entry=`0xc0088000`、`_text/stext=0xc0088000`、`_stext=0xc0100000`、`_etext=0xc09da1f8`、`_end=0xc0ed70f0`、`6.18.64 #0 SMP Wed Dec 30 16:00:57 2026`；`out/build/dtb` 与独立 `-@` 编译同 sha；`__symbols__` 无害；13 分区/rootfs_data/npu@1e800000/mt7915@0,0(npu+eth)/airoha,wed/MAC/opp-table/cpu-thermal 全在。
- **rootfs**（独立解包 rc=2 仅 /dev/console 警告；xz/256K/bytes_used=len；131 dir+888 file+219 link）：149 包；hostapd 1,053,473 + wpa_supplicant 1,348,157（无 wpad 二进制，wpad 脚本标准）；iperf3 薄 launcher+libiperf.so.0；`/etc/modules.conf`=注释+`options mt7915e wed_enable=1`（top-level files 生效）；`modules.d/mt7915e`；NPU fw 9f1dc9cb…/5f60d8c4…==EX530v==prebuilt（OpenNPU v8.0.0_KITE）；mt7916 4 固件与 M2 逐字节同；`platform.sh` X3：do_upgrade return 1(:103-110)、check 74(:145-149)、sh -n OK、leishen 不在 fit 列表；rpcd 默认仅 root（0 admin）、shadow 无 x3salt；3 个中文 lmo；库闭合；fstools 2026.11.28 overlay 逻辑与 M2 等价；与 M2 diff +63 条目、rootfs +340,784B、余量 1,872,334B。
- **mt76/NPU/WED**：`mt7915e.ko` 183,264B `Dual BSD/GPL`、vermagic 6.18.64、24 个 NPU/WED 符号；`U airoha_npu_get/put`、`airoha_ppe_get_dev/put`、`airoha_whnat_upstream_early`、`mtk_soc_wed_ops`、`mt76_wed_*`；`Module.symvers` 全 `EXPORT_SYMBOL_GPL`；无 modpost 警告。
- **日志**：build7 `BUILD_RC=0 00:15:04`，0 error；无 patch fuzz/reject；build5（apk-host 竞态+ATF dtc 卡死）/build6（apk 拒 base-files/ubox 同装 modules.conf）已归因解决。
- **x3_flash.py M3 断言审阅 PASS**；已采纳：① `M3 PPE offload setup` 三态（AP `not-triggered PASS`/路由 `successfully`/`CPU-direct` FAIL；audit-5 P1-A）；② 加 `flowtable ft flags offload` + `no fw4 software fallback`（audit-5 P2-B）；③ `M3 NPU fw version / NPU active` 兜底 `NPU RX+registered WED` 或 `PPE Initialization completed successfully+NPU RX`。M2 实测仍 16/16。
- **残差（不阻塞）**：`airoha_eth.c:3546-3551` EN7523 `airoha_qdma_wr(0x30..0x40/0x6C)` 魔数（静态不可解码；若 LAN 异常首要怀疑→回退+反馈 kernel-git）；`m3_port_notes §8` 时间串 11:38:52 应为 16:00:57（P2-c 文案）；`01_leds` 无 X3、block-mount/kmod-fs-ext4 非必需、wpad init 名标准（P3）。
- **GO（M3a，audit-m3 00:33/audit-4 00:46/audit-5 00:46）**；M3b（WiFi 修复）audit-4 addendum8 **PASS/GO**；audit-5/audit-m3 增量待复核。刷机：`rollback --outdir out --port 9010 --reboot` → stock A 确认 → `flash --outdir out --port 9010 --reboot` → `postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66`（M3 **33 项**）。

## 6.1 远程恢复风险与缓解（M3；2026-12-31 00:45）
- **残余风险**：若 M3 启动失败到"无 LAN/无 SSH"（例如 HEAD 的 `airoha_qdma_wr` 魔数致 QDMA0/LAN 不通，或内核 panic），**远程无法 rollback**（无 telnetd；需串口 `fhbootflag set 0` 或编程器）。A 槽 stock 始终未写。
- **概率评估**：内核 6.18.64/fork 已在 EX530v（同 SoC）运行；M2 的 6.18.54 已在本机成功；audit-m3 未发现必挂项；LAN 驱动改动主要在新增 NPU/WED/TSO 路径与 QDMA0 IRQ 映射保留，M1/M2 的 DSA/mt7530 部分同源。NPU/OpenNPU 失败→mt7915e 不 probe→**WiFi 不 work 但 LAN/SSH 仍在**→可远程 `rollback`/重编 mt76/回 M2。
- **缓解**：① 刷前确认 A 槽 stock、M2 备份 `out-m2-20261230/`、9010 服务 M3、`flag-A.bin` 相同；② 刷后 5 分钟内持续 ping 192.168.1.13/22/80；若 5min 无响应：先等（首启 JFFS2+NPU retry 可能 ~60–120s）→ 仍无 → 断电重启一次（仍 B 槽）→ 仍无 → 只能串口/编程器回 A（`fhbootflag set 0`；UART 115200 8N1，fork `8250_en7523` 20MHz；M1 串口未实测该 baud，仅记录）或物理恢复；③ 若 SSH 可用但 WiFi 失败→`rollback --reboot`→A，或按 `m3_port_notes §9.2` 重编 mt76（去 NPU 开关）再刷；④ 若 SSH/LAN 正常但 offload/PPE 不工作→不阻塞（可留 M3 或用 `wed_enable=0`/回 M2）。
- **用户知情**：`flash_plan §8` M3 项已含此风险；若用户希望零远程风险，可停在 M2（当前运行、16/16、已验证；M3 为其增量）。默认按用户"全部做好/性能最优"执行 M3。

## 10. M3 首启 WiFi 不可用（已定位并修复，2026-12-31 01:10；需重打包 rootfs）
- **现象**：首启 postcheck 30/30（LAN/SSH/Web/overlay/NPU/WED/PPE/thermal/cpufreq/iperf3 均正常），但 `radio0/radio1 up=false pending=true`、`iw dev` 无 AP、客户端全断；logread `wifi-scripts: Starting`/`Tearing down` 30s 循环、`Command failed: Request timed out`；`ubus wait_for wpa_supplicant` 常驻。
- **根因**：fork HEAD `wifi-scripts` r5 用 ubus 模型：`mac80211.sh:304` 无条件 `supplicant.setup(supplicant_data, data)`（AP-only 也调用）→ `supplicant.uc` `ubus wait_for wpa_supplicant` 阻塞（fork 的独立 `wpa_supplicant` 未注册 ubus 对象）；且 `hostapd` 在 `ujail -U network -G network` 下不注册 `hostapd` ubus 对象（同 jail 以 root 运行则注册）；M2 用 `wpad` 多合一（hostapd+wpa 都有 ubus）无此问题。
- **修复**（`files/etc/init.d/wpad` + `files/lib/netifd/wireless/mac80211.sh`；见 `patches-m3/wifi-ap-only/README.md`）：① wpad init 只启动 hostapd（AP-only；wpa_supplicant 不启动）；hostapd 仍在 ujail+caps+no_new_privs 中但以 root 运行（`/var/run/hostapd` root）；② `supplicant.setup` 加 `length(supplicant_data) > 0` 守卫。
- **实机验证（修复后 live）**：`radio0/radio1 up=true`；`phy0-ap0` ch9 **40MHz HE40** SSID X3 BSSID `:30`；`phy1-ap0` ch153 **80MHz HE80** SSID X3_5G BSSID `:38`；hostapd `AP-ENABLED`；5G 客户端 `02:44:55:66:77:88` authenticated/associated/4-way OK；`ubus list` 有 `hostapd`/`hostapd-auth`；无 wpa respawn 错误。
- **限制/安全边界**：STA 模式不可用（wpa_supplicant 未启动；X3 用作 AP+LAN4 上联不需要；勿配 sta/mesh/adhoc；记录）；hostapd 以 **uid0 + 仅 3 项 caps（NET_ADMIN/NET_RAW/NET_BIND_SERVICE）+ no_new_privs、无 namespace 隔离** 在 ujail 内运行（`/var/run/hostapd` rmdir/mkdir 需 /var/run 写权限；较 M3a network 用户放宽；audit-m3 addendum 已记录；可选加固：ujail ronly/绑定挂载或保持非 root 改 ctrl_interface 路径）。
- **重打包**：`build9`（top-level `files/` overlay 生效，rootfs/image 重建）；新 rootfs/Image/pads 的 sha 与 `tclinux_info` 末项以新产物为准（dtb/Image 未变：fit `0x436f58,0x6d5c,0x42fe87,0xcc`，rootfs len 变）；需 audit-4/5/audit-m3 对 rootfs 增量与门禁做 delta 复核后再刷。


## 11. M3a 首启记录（2026-12-31 00:50–01:30；WiFi 失败→M3b 修复）
- **M3a 已刷入并首启**（00:50:03 flash；00:52 postcheck **30/30 PASS**）：kernel 6.18.64；NPU `v8.0.0`、`NPU RX: model 3, port 0`、`registered WED0/1`、`PPE Initialization completed successfully (FoE table 0x83e00000, 16896 entries)`；mt7915e + mt7915e_hif probe；`/sys/kernel/debug/airoha_npu/{status,rings,counters}`（mbox_requests 20/20 success/0 err）、`wed0/wed1/txinfo`、`mt76/npu_rx`（model 3, port 0, started 1, direct 1）；thermal 35.6°C；cpufreq 500MHz–1GHz ondemand（当前 1GHz）；`/overlay` jffs2 21M；Web admin/change-me-wifi 200；`nft list flowtables` = `flowtable ft { devices = { lan1..4 }; flags offload }`（AP 未加入因 WiFi 失败）；`free` 331MB free；LAN/SSH/iperf3 正常。
- **但 M3a WiFi AP 不可用**（radio pending、无 AP、客户端断）：根因/修复见 §10；`patches-m3/wifi-ap-only/`；M3a 备份 `m3-work/out-m3a-20261231/`。
- **M3b**（build9，01:23；仅 rootfs 变：wpad init + mac80211.sh）：`root.squashfs 5,467,494 sha 14ce0b10…`；`KernelB.bin 9230446a…`/`KernelB.pad 68cdc9fe…`；`RootfsB.bin 46efd506…`/`RootfsB.pad 99037330…`；`tclinux_info B [0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66]`；`Image`/dtb 同 M3a；manifest 149 同；`out/` 已更新；**01:41 已刷入**：clean 首启 33/33、二次重启 33/33；WiFi/客户端/NPU RX/flowtable/iperf3/thermal/cpufreq/overlay 实测通过（`flash_exec_log §8`、`benchmark.md`）。

## 12. postcheck 增加 WiFi 断言（33 项；audit-m3/audit-4 建议；2026-12-31 01:45）
- 缘由：M3a 首启旧 postcheck 30/30 却 WiFi 不可用（30 项无 WiFi 断言）。
- 新增 3 项（M3 条件块，总 33 = 16 基础 + 17 M3）：`M3 WiFi APs up (phy0-ap0/phy1-ap0)`（`iw dev` 接口）、`M3 WiFi widths (2.4G 40MHz / 5G 80MHz)`（`iw dev phy0-ap0/phy1-ap0 info`）、`M3 hostapd ubus object`（`ubus list | grep -c '^hostapd$'`）。
- 实测：当前 M3a+live WiFi 修复（旧 tclinux）→ `postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x536d82` **33/33 PASS**（WIFI=phy0-ap0,phy1-ap0；2.4G width 40MHz；5G 80MHz；HAPD=1）；M2 上 M3 块跳过仍 16/16。


## 13. M3b 上机结果（2026-12-31 01:41–01:56；最终）
- **刷入**：`flash --outdir out --port 9010 --reboot`（01:41:11；mtd7→`68cdc9fe…` OK；mtd10 20.9s→`99037330…` OK；flagA/B→`40e51ca7…`；A 槽 untouched）→ clean 首启（`rootfs_data` 全 FF → JFFS2 重新初始化）。
- **首启 33/33（01:44）**：`postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66` → PASS；WiFi APs up（phy0-ap0/phy1-ap0）、2.4G 40MHz/5G 80MHz、hostapd ubus=1；NPU fw v8.0.0、NPU RX、registered WED0/1、PPE `not-triggered`（AP 正常）、flowtable ft flags offload（devices lan1..4+phy0-ap0+phy0-ap0.sta*+phy1-ap0+phy1-ap0.sta*）、无 `Hardware flow offloading`；thermal 38.7°C；cpufreq；iperf3；Web admin/change-me-wifi 200；overlay jffs2；tclinux 新值。
- **WiFi/客户端（clean）**：`ps` 仅 hostapd（ujail root-in-jail，无 wpa_supplicant）；`ubus` hostapd/hostapd-auth/hostapd.phy0-ap0/phy1-ap0；radio0/1 `up:true pending:false`；2.4G 2 台（`02:88…` -66dBm MCS7、`02:99…` -72dBm MCS7；`EAPOL-4WAY-HS-COMPLETED`）、5G 2 台（`02:44…` 864.8Mbps HE80 NSS2、`02:66…` 585Mbps VHT80 NSS2；`02:55…` inactivity 断开正常）；ping 网关 0.86ms/外网 17.9ms；logread 无 wait_for/timeout/Permission denied 循环。
- **NPU/WED**：`mt76/npu_rx`：model 3 port 0 started 1 direct 1；band0 packets 488→511→964、band1 26,563→29,299（**NPU RX 实际处理客户端流量**）；`airoha_npu/status` firmware v8.0.0/cores 4；counters mbox 51/51/0；`wed0/wed1` debugfs；`ppe/bind` 0 行（AP 无 forward 正常）；`wed1/txinfo` 空（AP 桥接无路由流）。
- **基准（`bench/bench_openwrt_015232.json`；`benchmark.md`）**：iperf3 forward 941.0/941.0/941.1 Mbps（0 retrans；cpu 0.63/0.65/0.63）；reverse 826.9/751.3/787.7 Mbps（retrans 1094/513/960；cpu 0.89/0.82/0.82）；HTTP 256MB 40.6/41.9/51.0 MB/s（cpu 0.89/0.89/0.87）；M2 HTTP 55–56MB/s；stock 8MB/s。
- **二次重启（01:53–01:55）**：postcheck **33/33**；marker/uci/admin=1/root shadow/wpad sha `f0d076ce…`/mac80211 sha `26214fec…` 保留；WiFi up（2.4G 2 台、5G 1 台；648.5Mbps HE80）；npu_rx band0 964；flowtable 同前；无错误日志；清除 marker/description。
- **当前（02:10）**：M3b 在 B 槽；A 槽 stock 未动；M2 备份 `out-m2-20261230/`；M3a 备份 `m3-work/out-m3a-20261231/`；回退 `rollback`/串口。
- **未实测（需用户配合/记录限制）**：路由/NAT 首流 PPE/WED/NPU 加速（AP/桥接 0 flow 正常；`M3_acceptance §4.1` 方案；`jffs2reset -y` 恢复；lan1 有线恢复通道）；受控 WiFi 吞吐（无受控客户端；station 速率/关联/上网/NPU RX 计数已证）；UART 20MHz；STA/mesh/adhoc 不可用（AP-only）；hostapd root-in-jail（uid0+3 caps+no_new_privs、无 namespace）已记录/接受。

## 14. M3c（2026-12-31 11:05 重打包 #2；WiFi 性能修复：npu_rx=0 + 原厂 MT7916 EEPROM + 5G 160MHz；rootfs-only delta over M3b；**待审核轮2/待刷**）
- **背景**：用户实测 WiFi 慢：原厂固件本机 ~900/200；M3b（及 M2 观感）仅 ~451/31.5（联通 App）；本地：iPhone 经主机下行 401–500、上行 **26.8–28.7**；直连 X3 下行 499.4、上行 **25.9**；`.63`/`.153` 上行 5–26 → 不是宽带/光猫/主机/有线（X3↔host iperf3 941/751–827）；X3 离光猫 15–20m，AP/桥接模式（用户明确**不切路由模式**）；用户要求保留 160MHz。
- **定位（A/B，AP 模式）**：① 换原厂 EEPROM 前：`txpower_sku` 默认平坦表（非空）；换原厂 4K 后：真实表（2.4G 34=17dBm；5G ch36/160MHz 28–37，最高 37=18.5dBm；ch149/80MHz 曾见 36–46（历史/测试态）；`iw` 法规 2.4G 20 / 5G 23(ch36)–28(ch149) dBm）；**5G 由通用 EEPROM 的 2 链改 3 链**（WIFI_CONF 0x52→0x5b；3T3R 2SS；`Configured Antennas 0x1c`）；信号 -60→-33dBm；但 **EEPROM 单独不修上行**（iPhone 联通 507.5/30.87、本地 26.8，03:40/02:49）→ 保留作 RF 校准/3 链；② A/B：`wed=1,npu_rx=1`（M3b）上行 26–31 → `wed=1,npu_rx=0` 上行 316–381 → `wed=0,npu_rx=0` 上行 343–458 → **NPU RX offload 路径是上行杀手**，`npu_rx=0` 即修；`wed=1` 保留（路由场景 WED/flowtable；`wed=0+npu_rx=1` 未测）；③ 下行：80/160MHz 均 ~477–555（`wed=1` 经主机 477–536；直连 465–500；`wed=0` 80MHz 曾 555）；CPU1 ~92% 单核瓶颈（`reports/raw/m3c_wifi_cpu_sample.txt`；performance/RPS/160MHz 无改善）；WED/PPE 仅路由 flowtable；原厂 ~900 靠厂商 `mt_whnat` L2 桥接 offload（stock lsmod 有 `mt_whnat`）→ **AP 模式上限 ~465–555（典型 477–536，上限 555）**；路由模式未采用（用户要求），不引用 EX530v 数字；④ 160MHz：平板 2401Mbps HE160；`02:44` 另一台 HE160；iPhone（`.114`/`02:55`）**未在 160MHz AP 下复测**（当前 boot 无关联；此前仅 M3b 80MHz 期见 80MHz 1200.9）；ch36 冷启动 5G AP ~100–115s（DFS CAC 60s）；160MHz 下无 OBSS 153→149（旧 ch153/80MHz 才见）。
- **M3c 变更（6 个 rootfs 文件，相对 M3b）**：`mt7916_eeprom.bin`=原厂 4K（`patches-m3/wifi-cal/mt7916_eeprom.stock-4k.bin`；md5 606fa754…；来自 `/fhdata/wlan/RT30xxEEPROM_5.bin` 前 4096B；`l1profile` `INDEX0=MT7916`/`EEPROM_size=0x5000`）；`mt7915e.ko`=补丁版（`npu_rx` 参数默认 0、**0444 仅加载时**；门控 active/start/stop/ba/sta_clear；NPU init/probe 不变；1,140,796B sha acf62b82…，未 strip）；`modules.conf`=`options mt7915e wed_enable=1 npu_rx=0`；`90-x3-wed` 同步；`wireless` radio1 mate 36/HE160；`authorized_keys`=新公钥（root 口令不变）。权限与 M3b 一致（文件/目录/符号链接 755；modules.conf/eeprom 644；authorized_keys 600）——**修过一版构建 P0：fnOS <vol1> 上 `cp -a` 丢权限致全树 0700（procd 以 uid 81 起 ubusd 会 EACCES → 服务全不启）；已重建并校验**。
- **M3c 产物**：`KernelB.bin 4,419,672 278cc2f7…`/`pad 8a50f533…`；`RootfsB.bin 5,728,830 5177983c…`/`pad cf281bfd…`；`root.squashfs 5,727,946 e7a19493…`（`SOURCE_DATE_EPOCH=1798686300`，6 改动文件 mtime=11:05）；`tclinux_info B [0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ca]`；RootfsB total 0x576a3e/off_strings 0x57683c/data 0x5766ca；KernelB 与 M3b 仅差 rlen 3 字节（0x54..0x56）；余量 rootfs 1,611,882 / KernelB 823,208（<0x4E0000 692,136）；rootfs 末尾相对 0x5766ca/绝对数据末尾 0x2e76796 / 分区内末尾 0x2e76a3e <0x3000000；M3b 备份 `out-m3b-20261231/`；`m3-work/m3c-rootfs`+`m3-work/m3c/`。
- **实测（M3c 配置 `wed=1,npu_rx=0`，160MHz；平板；`benchmark.md §8`/`raw/`）**：经主机 **477.2–535.8 / 273.0–381.1（含 80MHz wed=1 首轮 273.0）**（5 轮）；直连 **465.3–499.9 / 315.7–336.9**（2 轮）；A/B `wed=0,npu_rx=0` 160MHz：经主机 492.8/338.8、直连 489.7/381.3；`wed=0` 80MHz：555.2/387.5；`wed=1` 80MHz：487.2/273.0、532.8/321.9。修前（`npu_rx=1`）：上行 26–31、直连 25.9、下行 401–500；`.63/.153` 上行 5–26。**刷后实测（clean 首启+二次重启；平板经主机 160MHz）**：下行 **572.9–597.0** / 上行 **258.6–321.7**（4 轮：594.1/258.6、573.1/304.3、572.9/321.7、597.0/268.8；server 稳态 up 348/434/475/367 Mbit）；**未复测**：修后 iPhone 本地/联通 App、2.4G 上行、互联网 App 下行；**M2 无 NPU RX，本结论不解释 M2 观感慢**。
- **审核**：`audit_m3c_image.md`（轮1 NO-GO：P0 权限 0700；轮2 GO：P0 已关、无 P0/P1）、`audit_m3c_flash.md`（轮1 GO-with-notes：P1 回退文档/键、M3b 32/33、M3a 不推荐；轮2 GO：无 P0/P1）、`audit_m3c_wifi.md`（轮1 GO-with-notes：口径/归属/EEPROM 叙述；轮2 GO：无 P0/P1，P1 iPhone 证据已改口径）；**轮2 三审 GO → 11:09 刷入**。**轮2 结论：image GO（P0 权限已关；无 P0/P1）、flash GO（无 P0/P1）、wifi GO（P1 iPhone 证据已改口径）；P2 仅文档/可复现性小项 → 已刷入**。
- **M3c 验收清单（2026-12-31 11:07–11:19 已执行；原始日志 `reports/raw/m3c_*.log`）**：
  - [x] `x3_verify_out.py` PASS（`out/verify.log`）；out SHA 6/6、build SHA 11/11；M3b 备份 verify PASS。
  - [x] 审核轮2 GO（image GO / flash GO / wifi GO；三报告 addendum）。
  - [x] `rollback --outdir out --port 9010 --reboot`（11:07:45；`250e4347…`/`28c910a5…`）→ stock A（11:09:09 `postcheck --mode auto` OK：4.4.115 2024-04）。
  - [x] `flash --outdir out --port 9010 --reboot`（11:09:34）：mtd7 4.22s→`8a50f533…` OK、mtd10 20.64s→`cf281bfd…` OK、flagA/B=`40e51ca7…` OK；A 槽 mtd3/6 不变；`ALL WRITES VERIFIED`；等 155s。
  - [x] clean 首启 `postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ca` **33/33 PASS**（11:13:15；`wed=Y npu_rx=N`、5G 160MHz、tclinux 新值、LuCI root/admin/form、overlay）。
  - [x] 人工（11:13:38）：`npu_rx` 0444/`npu_rx=N`/`wed=Y`；debugfs started 0/direct 1/包 0；`txpower_sku` 非空（ch36 表 37…）；ko `acf62b82…`；eeprom `606fa754…`；5G ch36 160MHz/23dBm；2.4G ch9 40MHz；BSSID :30/:38；`authorized_keys` 仅新 key；`/www`/`/tmp` 干净；mtd7ro `8a50f533…`、mtd1/2ro `40e51ca7…`、A 槽 `e4df7f7d…`/`f9891045…`；无 oops；thermal 41.8°C。
  - [x] 二次重启（11:15:32 → 等 155s）**33/33 PASS**；持久化：marker/desc、ko `acf62b82…`、eeprom `606fa754…`、`npu_rx=N/wed=Y`(0444)、debugfs started 0、ch36 160MHz、admin=1、root hash、新 key、mtd7ro；`ps`：ubusd=uid ubus、ntpd=uid ntp、dnsmasq=uid dnsmasq、hostapd root-in-ujail、dropbear/uhttpd；无 oops；marker 已清。
  - [x] WiFi 复测（平板经主机，clean 首启 3 轮 + 二次重启 1 轮）：**572.9–597.0 / 258.6–321.7**（594.1/258.6、573.1/304.3、572.9/321.7、597.0/268.8）；`benchmark.md §8`/`flash_exec_log.md §9`。
  - [x] 回退路径已文档化并验证可用性：A 槽 `rollback`（本轮实测）；M3b `out-m3b-20261231/`（9014；先 root 口令登录补新公钥 `x3-owrt/keys/x3_ssh_key.pub`；新 postcheck 预期 **32/33** 仅 params FAIL）；M2 `out-m2-20261230/`（9012；16/16）；M3a `m3-work/out-m3a-20261231/`（不推荐；29–30/33）。本轮未实际回退 M3b/M2（仅 A 槽 rollback 实测）。
- **限制（最终答复如实写）**：AP 模式下行 ~465–555（典型 477–536，上限 555）（vs 原厂 ~900；CPU 发送上限；WED/PPE 仅路由；路由模式未采用/未测）；上行本地 316–458 / 互联网 ~200（ISP）；5G 160MHz 冷启动 5G AP ~100–115s（DFS CAC 60s）；iPhone 160MHz 行为未验证；M2 未同条件复测（且无 NPU RX，本结论不解释 M2 慢）；无同客户端同条件 before/after；未做路由/NAT 首流 PPE/WED 实测；UART 20MHz 未测；STA 不可用；hostapd root-in-jail；`wed=0+npu_rx=1` 未测；模块未 strip（+~260KB squashfs；保留调试符号）。

## 15. M3d（2026-12-31 13:58 重打包；M3c + MaoFan 主题/仪表盘 + tc 工具与内核 tc 模块；**已刷入 B 槽：clean 首启 33/33、二次重启 33/33**）
- **动机（用户要求）**：① 主题换成 **MaoFan（猫点饭）**；② 继续追原厂 AP 模式 ~900Mbps 下行（"不要省时间，所有测试都做，小问题也不放过"）。本轮做了路由模式对照、tc flower L2 桥接 offload 试验、iperf3 正式测速、2.4G 测速、MaoFan 集成与 CPU 占用评估。
- **M3d 变更（相对 M3c）**：
  1. **内核 tc 能力**（`target/linux/airoha/config-6.18` 追加 `CONFIG_NET_CLS_ACT=y`、`CONFIG_NET_SCH_INGRESS=m`、`CONFIG_NET_CLS_FLOWER=m`、`CONFIG_NET_ACT_MIRRED=m`）→ `build10-tc.log`（13:04–13:19，BUILD_RC=0）；新 `Image 14,778,880B sha 31bd3ec6d4bc…`（+64B）；`dtb` 未变 `6640028f…`；内核模块 `act_mirred.ko/cls_flower.ko/sch_ingress.ko`（vermagic `6.18.64 SMP mod_unload ARMv7 p2v8`，rootfs 内已 strip：14,184/54,140/11,776B）。
  2. **tc 工具**：iproute2 **6.1.0** 交叉编译（musl，`tc -V` = `tc utility, iproute2-6.1.0`；`/usr/sbin/tc` 309,700B sha `a2fc99a1483a…`；无 ematch/无 ipt，仅 tc 核心+flower+mirred+clsact 等；构建方法见 `patches-m3d/README.md`）。
  3. **MaoFan v1.3.6**（`huladabang/luci-theme-maofan`）：三件套 + `maofan-stun`（linux-armv7 静态 70,180B）；文件按 755 落入 rootfs；`/etc/config/luci` `mediaurlbase=/luci-static/maofan` + `themes.Maofan`；`/etc/config/maofan` `interval=5`（默认 3s→5s，降低采集开销）；`/etc/rc.d/S95maofan-collector` 启用。SHA256：luci-app `a78a955a…`、theme `c6063ead…`、data `010d88a3…`、stun `b204634f…`。
  4. **L2 offload 试验（结论：无效，未随镜像发布）**：写了 `x3-l2offload` 守护（按 (LAN 源 MAC, 关联客户端 MAC, AP 口) 维护 tc flower `skip_sw src_mac… dst_mac… action mirred egress redirect dev phyX-ap0` 规则）并实测：规则可下发（`in_hw in_hw_count 1`）、驱动侧 FOE `L2B` 流可见（`/sys/kernel/debug/ppe/flows`），但 LAN→WiFi 实测吞吐 **393–512Mbps vs 无规则基线 441–580Mbps**（无增益，甚至略低）；`/sys/kernel/debug/ppe/entries` 无硬件 L2 命中条目（EN7523 的 L2 流需 CPU 侧 UNHIT 路径触发 subflow commit，实测未形成有效硬件转发）。→ **从镜像移除守护/init/配置**（仅保留 tc 工具+内核模块供手工实验；`x3-l2offload` 源码留在 `patches-m3d/` 供参考）。**这不是 900 的解法**。
  5. **路由模式对照（临时切换，已还原）**：`lan4`=WAN(192.168.1.13)、`br-lan`=192.168.2.1(NAT+DHCP)；`postcheck` 不适用该临时态；实测 **下行 510–533 / 上行 581–590**（iperf3，平板）；`flow_offloading_hw=1` 与 `=0` 吞吐相同（510/530 下行、581/582 上行）→ 本 fork 的 flowtable 硬件 offload 未带来 WiFi 路径增益；`PPE offload setup completed successfully` 有出现、`flows` 有 L4 绑定，但 CPU 仍忙。结论：**切路由模式也不到 900**（与 M3c 结论一致，原厂 900 依赖厂商 `mt_whnat` L2 桥接 offload，开源 mt76 无对应实现）。
- **M3d 产物**：`KernelB.bin 4,443,240B sha 526a1638…`（pad `8ed42ddb…`）；`RootfsB.bin 6,068,710B sha 8dea8529…`（pad `99ae87f2…`）；`root.squashfs 6,067,826B`（`m3d-rootfs`：M3c 6 文件 + MaoFan + tc + 3 模块；mode 1286×755 / 2×644 / 1×600；无测试残留）；`tclinux_info B [0x43cb68,0x6d5c,0x435a97,0xcc,0x5c9672]`；RootfsB total `0x5c99e6`/off_strings `0x5c97e4`/data `0x5c9672`；余量 KernelB.bin 799,640（<0x4E0000 余 668,568）/ rootfs 1,273,026；`x3_verify_out.py` **RESULT: PASS**；`out/SHA256SUMS.txt` 6/6 已更新；M3c 备份 `out-m3c-20261231/`。
- **实测（M3d，AP 桥接，`wed=1,npu_rx=0`，5G ch36 HE160，平板 2401Mbps，RSSI -20~-25dBm，iperf3 单流 8s）**：经主机 **下行 499–637（典型 500–550）/ 上行 485–596**；2.4G（ch9 HE40，573Mbps 链路）**下行 241 / 上行 287**；本机（X3 iperf3 服务端）**X3→平板 599–612 / 平板→X3 664–705**（M3c 同内核基线测值，供上限参考）。**浏览器测速会低估**（上传 345–381 vs iperf3 581–590），以后以 iperf3 为准；M3c 的 572.9–597.0/258.6–321.7 为浏览器口径，iperf3 口径为 ~500–640/485–596。
- **MaoFan 验证**：`/` 200（LuCI 页）、`/luci-static/maofan/cascade.css` 47,630B、`ubus call maofan snapshot` 返回 JSON（采集器工作）；`ps` collector 运行、`interval=5`；collector 空闲 CPU 约 +5–8%（A/B：停止 vs 运行，8s 采样），吞吐 A/B 无系统性差异（535/593 vs 508–637/537–596，方差主导）；页面样式/仪表盘由用户浏览器确认（本机无图形浏览器；HTTP/静态资源/ubus 已验证）。
- **审核**：`audit_m3d_image.md`、`audit_m3d_flash.md`、`audit_m3d_wifi.md`（本轮为逐项复核式审核：镜像结构/权限/残留/模块 vermagic/tc 运行、刷写读回、两次 33/33、持久化、吞吐与口径；结论见各报告）。
- **验收清单（2026-12-31 13:58–14:12 已执行）**：
  - [x] `x3_verify_out.py` PASS；`out/SHA256SUMS.txt` 6/6 校验。
  - [x] `rollback --outdir out --port 9010 --reboot` → stock A（`postcheck --mode auto` OK）。
  - [x] `flash --outdir m3-work/m3d/pack --port 9010 --reboot`：mtd7→`8ed42ddb…` OK、mtd10→`99ae87f2…` OK、flagA/B→`40e51ca7…` OK；A 槽 mtd3/6 未动；`ALL WRITES VERIFIED`；等 165s。
  - [x] clean 首启 `postcheck --mode openwrt --tclinux 0x43cb68,0x6d5c,0x435a97,0xcc,0x5c9672` **33/33 PASS**。
  - [x] 二次重启（marker+desc）**33/33 PASS**；持久化：`mediaurlbase=/luci-static/maofan`、`themes.Maofan`、`interval=5`、`tc`、collector=1、ko `acf62b82…`、eeprom `606fa754…`、`npu_rx=N/wed=Y`、ch36 160MHz/2.4G ch9 40MHz、overlay+jffs2；marker 已清。
  - [x] 吞吐（iperf3，见上）；2.4G 吞吐；MaoFan HTTP/ubus；无 oops；thermal 43.0–43.7°C。
  - [x] 回退路径：A 槽 `rollback`；M3c `out-m3c-20261231/`（9010 换目录或另起端口）；M3b/M2 备份不变。
- **限制/未解决（如实）**：**AP 模式下行仍 ~500–640Mbps，未达原厂 ~900**——根因是开源 mt76 的 AP 发送走 CPU（单核瓶颈），原厂靠闭源 `mt_whnat` L2 桥接 offload；本轮验证了路由模式（510–533）与 tc flower L2 offload（无增益）两条替代路径都不成立；若必须 900，需要移植/实现 mt7916 的 WHNAT L2 硬件转发（工程量大、非本轮可交付）。MaoFan 仪表盘视觉/交互未经人眼验证（HTTP/静态/ubus 已验证）；iPhone/联通 App 未复测（请用户复测）；2.4G 只有平板 iperf3 一轮；router-mode 测试为临时态、未写入最终镜像；`wed=0` 组合未再测。

- **补充（15:00–15:20，L2 绑定追因；测试镜像 m3d3 已回退，设备 = M3d 正式镜像）**：按用户选择 C（继续攻 900）做了 EN7523 L2 bridge FOE 绑定追因：① 修 `airoha_ppe_foe_insert_entry` 对 7523 早退（L2 流永不绑定）；② 修 `airoha_ppe_foe_commit_subflow_entry` 沿用硬件槽 packet type（L2 被提交成 IPv4 5T/0-tuple）。修复后 `ppe/bind` 出现正确 `BND L2B`（`etype=00c1 data=007f3800 ib2=00000261 fp=3 nbq=1 ch=7`），但硬件不命中（同 MAC 对 miss 报不同 hash 槽，帧仍走 CPU），实测下行 472–485Mbps 无增益。→ L2 桥接 offload 仍未打通；补丁/记录在 `patches-m3d/`；已重刷回 M3d（`out/`，postcheck 33/33，无调试/规则残留）。

## 16. M3e（M3d + 组网 + EN7523 RX 合并 + L2 绑定修复）—— 2026-12-31 16:2x 刷入 B 槽（**成功**；clean 首启 41/41）

- **目标**：按用户要求补齐"组网"能力并处理小问题：① 无线客户端/中继（STA，wpa_supplicant 常驻）；② AP↔路由(NAT) 一键切换（`x3-mode`，带 5 分钟自动回退）；③ 多 SSID/访客（默认关闭的 guest_radio0/1，`isolate`）；④ 802.11k/v（`ieee80211k` + `bss_transition`）；⑤ 内核小优化：EN7523 RX 合并（irq36 ~6.8–11.1k/s → ~2.9k/s）；⑥ 把 L2 桥接 FOE 绑定修复（15:00 追因，两处）纳入镜像（仍不命中硬件，仅使 tc L2 规则可绑定，供实验）。
- **镜像**（`m3-work/m3e/pack`；已替换 `out/`；M3d 快照 `out-m3d-20261231/`）：Image 14,778,880B `953fb6db…`（dtb `6640028f…` 未变）；`KernelB.bin 4,539,500（HDR2 total 0x45446c；FIT 0x45436c）970cf0e2…` / `pad 5,242,880 71409a4f…`；`root.squashfs 6,071,226 44cde55b…`；`RootfsB.bin 6,072,110（FIT total 0x5ca72e）c6818b02…` / `pad 29,360,128 fcadef48…`；**`tclinux_info B [0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba]`**；RootfsB total 0x5ca3ba/off_strings 0x5ca35e/data 0x5ca3ba 对应字段见 verify；余量 KernelB 703,380（<0x4E0000 余 572,308）/rootfs 1,269,718；`x3_verify_out.py` PASS、`out/SHA256SUMS.txt` 6/6。
- **rootfs 变更**（`m3-work/m3e-rootfs` = m3d-rootfs + 8 处）：`etc/init.d/wpad`（hostapd + `wpa_supplicant -n -s -g /var/run/wpa_supplicant/global` 双实例，均 root-in-ujail + caps + no_new_privs；`wpa_supplicant` ubus 对象由内嵌 ucode 注册）；`usr/sbin/x3-mode`（`status|mode|router [--wan-admin]|ap [--force]|confirm|wwan <ssid> <key> [5g|2g] [enc]|wwan-off|bootcheck`；备份 `/root/x3-mode-backup.tar`，切换后 5 分钟未 `confirm` 自动回退）；`etc/init.d/x3-mode` + `rc.d/{S99,K99}x3-mode`；`etc/config/wireless`（AP iface 加 `ieee80211k '1'` + `bss_transition '1'`；新增 `guest_radio0/1`：`X3-Guest`/`X3_5G-Guest`、psk2、`isolate '1'`、**默认 disabled=1**）；`usr/share/ucode/wifi/ap.uc`（`config.isolate` → `ap_isolate=1`；validate 已有 alias，冗余但无害）；`lib/netifd/wireless/mac80211.sh` 保持 M3d 守卫（与 m3d 逐字节一致）。权限：脚本 755、配置 644/755 与 M3d 一致；无测试残留。
- **内核变更**（`patches-m3d/m3e-kernel.patch`，2 文件 29+/4-）：① `airoha_qdma_setup()` 的 7523 也置 `rx_coal_frames=16, rx_coal_ticks=4`（非共享 IRQ 路径 → 每 ring `REG_RX_DELAY_INT_IDX` PINT=16/PTIME=4 = 0x1004）；② `airoha_ppe_foe_insert_entry()` 让 7523 在无 pending L4 命中时走 L2 查找 + `commit_subflow_entry`；③ `airoha_ppe_foe_commit_subflow_entry()` 对 `FLOW_TYPE_L2` 直接 `memcpy(&hwe, &e->data)`（不再沿用硬件槽的 IPv4 5T 类型/空 key）；仅保留 1 条限速 `pr_info_ratelimited("x3l2dbg: subflow commit …")`（无 tc L2 规则时不触发）。
- **审核**：round-1 `audit_m3e_image.md`（CONDITIONAL FAIL→修 D1–D6/F1–F7）、`audit_m3e_flash.md`（NO-GO→修后）、`audit_m3e_zuwang.md`（不通过→修 F1–F6）；round-2 `audit_m3e_image_r2.md`（**GO**）、`audit_m3e_zuwang_r2.md`（**GO**，无 High/Medium；N1 已修）、`audit_m3e_flash_r2.md`（**GO**，按 16:17:50 包）。round-1 误报更正：`isolate` 经 `validate.uc` alias 已生效（ap.uc 改动冗余无害）；`/etc/config/wireless` 755 属 M3d 原状。
- **刷写/验收**：`x3_flash.py rollback`（M3d→stock A；原厂在 **192.168.1.14**，用 `/tmp/x3f14` 补丁副本）→ `flash --outdir m3-work/m3e/pack`：A slot intact、mtd7ro=`71409a4f…`、mtd10ro=`fcadef48…`、flagA/B=`40e51ca7…`、ALL WRITES VERIFIED → 等 165s → `postcheck --mode openwrt --tclinux 0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba` **41/41 PASS**（33 项 + 8 项 M3e：wpa_supplicant ubus/进程、x3-mode 存在且 AP、无 pending、rc.d 2 链接、guest 存在且 disabled、k/v=1/1、无残留 STA）。
- **实测**：① **RX 合并**：irq36 空闲 51/s；iperf3 -R 8s 期间 22,998（2,874/s）/23,750（2,968/s），M3d 基线 ~6.8k–11.1k/s → 降 **2.4–3.8×**；② **吞吐**（AP 桥接 5G160 平板）：下行 404/502/570/459（另 390/398）、上行 622/593 → 与 M3d（下 499–637 典型 500–550、上 485–596）同量级（环境方差大，无回归）；③ **访客**：启用→4 BSS（`phy0-ap0/1`、`phy1-ap0/1`；guest BSSID `02:0c:43:26:60:00`/`02:0c:43:26:61:00`，5G 需 CAC 60s）；平板连 `X3-Guest` 得 192.168.1.246、ping 网关/X3 通；关回→2 BSS；④ **STA**：`x3-mode wwan X3 change-me-wifi 2g psk2`（AP 模式）→ `phy0-sta0` 关联光猫 `02:33:44:55:66:77`（SSID X3），wwan DHCP 得 192.168.1.70，默认路由仍走 br-lan（`defaultroute=0` 生效），ping 网关 ~1ms；`wwan-off` → 2 接口（无残留 STA）；⑤ **路由模式**：`x3-mode router --wan-admin` → br-lan 192.168.2.1、lan4 WAN 192.168.1.13、DHCP 正常（平板 192.168.2.168）、ping/iperf 经 NAT 275Mbps（2.4G）、`confirm` 清除 pending、`x3-mode ap` 从备份恢复 AP（status ap、pending=no、2 接口、5G ch36 160MHz）；⑥ **自动回退**：见下（`x3-mode router` 不 confirm → 5 分钟自动恢复 AP）。
- **限制/未验证（如实）**：① 硬件 offload 仍未命中（L2B 绑定正确但 EN7523 不按软件 hash 槽命中；900 未达成，下行仍 ~400–570）；② 访客隔离 `ap_isolate=1` 仅配置级验证（无第二客户端可测；X3 自身 STA 不能自关联自己的 AP）；③ 802.11k/v 仅配置级（无真实漫游客户端）；④ 5G STA 连光猫失败（光猫 5G 在 X3 处 ~-85dBm，auth 超时，现场信号问题；2.4G 可关联）；⑤ 访客与主网同 br-lan 同子网、默认口令同主网（仅客户端隔离）；⑥ 路由模式=双层 NAT（无 IPv6 WAN）；⑦ 无 802.11r/EasyMesh（光猫为厂商私有 mesh，不互通）；⑧ WDS/802.11s 未测。

## 17. 第二轮 900 追因（m3f/m3g 实验内核，2026-12-31 16:56–17:47；**未发布，设备已恢复 M3e**）

- **做法**：写 `x3reg.ko` 寄存器读写模块（系统无 devmem、无 /dev/mem → 用内核模块 ioremap FE 0x1fb50000）做运行时 A/B；两次测试内核：m3f（tc-flower IPv4 修 `data.eth` + `ppe/x3test` 旋钮[bit0 L4 绑定到软件哈希槽、bit1 L2] + 调试打印）、m3g（+`x3rx` 每帧 hash/reason/len 打印）。详细数据/矩阵见 `reports/offload_experiments_m3f_m3g.md`。
- **关键实测**：① 仅在 tc 规则触发 offload setup 后 vendor 寄存器才写入（TB_CFG 0xee403fbc、TB_HASH_CFG 0x31003001、GLO_CFG 0x38743、TB_BASE 0x83e0a000、L2B 0x1d077f、HASH_SEED 0x12345678）；② LAN→CPU 帧恒为 `reason=0x0d (FOE_UNHIT)`，`hash` 字段：数据流 20885（sw 5013）、另一流 16773（sw 901），对 dport/种子/清 GLO_CFG bit6 不敏感；③ **类型正确的 IPv4 5T 条目**（tc IPv4 flower 产生，带 WED 输出）提交到上报槽（5013）或软件哈希槽（870/11178）**均不命中**；L2B 条目、`0xe88` L2B 取值矩阵、`0xe50/0xe1c` 哈希配置矩阵、FE 窗口写条目（0xf20/0xf1c，index 20885/4501/5013）**均不命中**；④ CPU 侧 rps=1/2、关 flowtable、napi_threaded 均在噪声内；⑤ 原厂 `hw_nat.ko` 反汇编（`reports/ppe_hash_re.md §2`）给出 `FoeHashFun`（L2 只哈希 MAC 对；5T 哈希含端口/ip/seed/mode/shift）与"影子 memcpy + FE 窗口 0xf20/0xf1c 写条目"的安装路径、HIR=10 索引 0x4000+偶数 与实测奇数不一致（疑 PSE_HASH_OFS）。
- **结论**：本轮未能让硬件命中 FOE 条目（也不依赖"L2 类型不匹配"这一唯一假设——IPv4 5T 正确类型也不命中）→ **900 仍未达成**；根因收敛为"硬件查表槽/表访问/条目有效性三者之一与驱动假设不符"。下一步见 `offload_experiments_m3f_m3g.md §6`（收尾原厂 hash/安装 RE、FE 窗口 bind 模拟、或做不依赖 FOE 的 TX 旁路）。
- **顺带缺陷**：EN7523 上 tc-flower **IPv4** 规则必然 `-EINVAL`（非 v1 分支未填 `data.eth`）→ 8 行 hunk 补丁在 `patches-m3d/experiments/x3-offload-experiments.patch`（未入 M3e）。
- **设备状态**：m3g → rollback → 重刷 M3e（`out/`：KernelB.pad `71409a4f…`/RootfsB.pad `fcadef48…`）→ **postcheck 41/41**；`/root`、`/tmp` 清空，无 tc 规则/寄存器改动残留；内核源码树恢复为 M3e 状态（`git diff`==`m3e-kernel.patch`），实验补丁与工具归档在 `patches-m3d/experiments/`。

### §17 追加（18:27–18:35）：原厂 eth/FE 模块 RE + E1 实测
- `reports/vendor_fe_init_re.md`（原厂 `eth.ko/fe_core.ko/qdma_lan.ko/hw_nat.ko` 反汇编）：X3 = **HIR=12**（不是 10；SRAM 硬件固定 256×80B，fork 写 512 被忽略→`wrote 7, read 6`）；PPE 寄存器只由 `hw_nat.ko` 写（eth/FE 驱动不碰 0xe00–0xe8c）；RX desc 字段 `hash=msg1[14:0]/reason=msg1[19:15]` 与 fork 一致；原厂条目**全走 FE 窗口 0xf1c/0xf20**；`FoeHashFun` 输出 0x4000+偶数/4 对齐 ↔ 实测奇数 hash（20885/16773）不符。
- **E1（TB_BASE 改写）实测否决**：`0xe20←0x83f4a000`（原报告推导）→ 442/551/303 Mbps 无提升、bind=0，随后约 1–2 分钟设备无 oops 重启（疑越界 DMA 读触发复位）；重启后 M3e 完好（postcheck 41/41、/root 空、tc 规则清空）。更正：正确寻址式 `TB_BASE+(hash−0x4000)×80` 下 fork 原值即与 shadow 自洽 → **TB_BASE 不是根因**。
- 当前状态：设备 = M3e（41/41），实验性 tc 规则/寄存器/临时文件均清除；900 仍未达成；下一步见 `offload_experiments_m3f_m3g.md §8`。

### §17 追加（19:45–20:35，第三轮：原厂 FoeHashFun 槽 / 上报槽±1 —— 仍未命中）
- `ppe_hash_re.md §3`（unicorn 仿真原厂 `FoeHashFun`，HIR=12）：L2 MAC 对 → V=0x4f56(sw 4438)/0x54d4(sw 5844)（另 k5c=0 时 4392/5802、htype3 6980）；IPv4 5T（dport 55994）→ htype2 0x457a / htype3 0x741e；**RX hash 全奇、不随 dport 变，≠ FoeHashFun（全偶、随 dport 变）**。
- 实测：① FE 窗口（0xf20+0xf1c）写入 L2B 条目于 V 候选（20310/3926/4438/21716/22852/20264/21674）→ **全不命中**（读回验证：FE 窗口读命令能取回所写条目，条目确已入表）；② 新增 `x3off` 旋钮（提交槽=上报槽+offset，m3h 内核 `ac97b63c…`）实测 off=−1/−2/+1 → 槽 01394/01393/01396 → **全不命中**（speed 472–511、irq36 ~5–7k/s）；③ `x3poke.ko` 直接写物理 shadow 因 ARM32 ioremap RAM 告警不可用。
- 结论：L2 只哈希 MAC 对、上报槽±1 两条假设均否决；剩余未知（原厂 L2 哈希 k[0x54]/k[0x58]、表/写入口、packet-type 编码、UNBIND→BIND 两段式）。设备已重刷回 **M3e（postcheck 41/41）**；m3h 补丁/工具在 `patches-m3d/experiments/`；内核树恢复 M3e。

### §17 追加（20:46–21:40）：2 核利用与“5G 4×4”核查 / 调优扫尾
- **5G 是 2×2（MT7916），不是 4×4**：PCI `0x14c3:0x7906`、固件/EEPROM 为 mt7916、`iw phy`: Available Antennas TX/RX 0x3、VHT/HE 仅 1–2 streams（3/4 streams not supported）、mt76 非 MT798x `nss_max=2`；实测 2401.9Mbps = 2SS×160MHz×MCS11（HE-NSS 2）= 该芯片上限。
- **两核**：AP 下行 405–535M 时 CPU0 53% / CPU1 98%（单核瓶颈）；CPU1=qdma NAPI 31%+mt76 NAPI 27%+softirq 36%(bridge+mac80211+mt76 TX)+…；CPU0=irq36 9%+irq42+杂项。RPS：eth0 rx `rps_cpus=2`(CPU1)；数据流 `skb->hash`=FOE hash 恒 20885 → 单/多流都去 CPU1；rps=1/3 无差；多流 P2 539/P3 523/P4 567 不扩展。
- **m3i 内核**（流哈希，Image `fc85f45e…`）：RPS 仍未分流（NET_RX CPU1≈4400–5000 vs CPU0≈70–100），单流 486–573 无增益 → 回退；GRO/defer、governor performance、flowtable 关亦无增益。链路已到顶（expected 1793Mbps、0 重传）。
- 结论：无“调参/双核”可得的明显增益；900 仍只能靠 FOE→WED 或 TX 旁路。详见 `reports/perf_optimization_notes.md`；设备已重刷回 **M3e（postcheck 41/41）**；m3i 补丁/脚本在 `patches-m3d/experiments/`；内核树恢复 M3e。


## 18. 900 第四轮追因（2026-12-31 21:17–23:45）：原厂现场勘查 + m3j–m3o（未命中；设备已回 M3e）
- **方法**：回退 stock A 槽（可 telnet root、`/dev/mem`+`devmem`）；`iperf3 -R` 复测 **897/932Mbps**；devmem 读全量 PPE 寄存器；`dd /dev/mem` dump 21.3MB 内存分析 FOE 表；fork 侧照抄后做 m3j–m3o 四次实验内核。
- **stock 事实**（详见 `reports/stock_foe_dump_analysis.md`）：FOE 条目 = **64 字节**（非 fork 的 80B）；**IPv4 5T**（非 L2 bridge）；代表条目 `ib1=0x300000D4(state=3,TTL=0)`、`ib2=0x000B2261(PORT_AG=0x59)`、`data=0x0F3F3800(SHAPER 0x3F,ACTDP 0x0F,CH=7)`、`etype=0x0101`，例 `192.168.1.15:5201→192.168.1.143:33142` @0x97A00A00；反向（上行）条目 `ib2=0x00FFE224/data=0x193F2000/etype=0x8410`；TB_BASE=0x97B00000、TB_CFG=0xEF403FB4、FLOW_CFG=0x06BBF7C0、L2B=0x001B077F、L2B_ETYPE=0x3F003F1B、TB_USED=0x1C~0x109；条目集中在 [0x97A00000, 0x97A08000)（512 槽）。
- **fork 实验**：m3j（ENTRY_SIZE=64、TB_CFG/TB_BASE/L2B/L2B_ETYPE 与 stock 一致、tc-flower IPv4 `data.eth`）；m3k（索引 sw=hash，2MB 表）；m3n（`x3spray` 刷满 [0x4000,0x8000) + `x3eg` 克隆 stock 出口字段）；m3o（刷满全表 [0,0x8000)）。**全部不命中**（下行 450–554Mbps，与基线同量级）；仅 m3m（spray、无 x3eg）首次出现 5Mbps 崩+重启（未归因）。
- **结论**：寄存器/条目字段/所有 hash 槽全覆盖仍 FOE_UNHIT → 排除“hash 槽”“条目字段/类型”；根因收敛为 **硬件查表读的地址/表语义与假设不符**（TB_BASE 语义/表所在/属性）或 **lookup 另有命中条件**（如条目须由硬件/UNBIND 学习触发、表使能/初始化序列差异）。另：实验内核上 `cat /sys/kernel/debug/ppe/bind` 会挂死重启（debugfs 遍历 32768 槽时 FE 窗口读；未修、未发布；避开后稳定）。
- **状态**：设备已恢复 **M3e（postcheck 41/41，`/root` 空、无 tc 残留）**；内核树=M3e（`m3e-kernel.patch`）；实验补丁 `patches-m3d/experiments/x3-offload-experiments-m3o.patch`（266 行）；900 **仍未达成**。
- **下一步**：① stock 侧改表验证（需稳的传输/扫描）；② fork 把表放 stock 同址（0x97A00000/TB_BASE 0x97B00000，DTS reserved-memory 预留）；③ 继续 RE `FoeBindEntry`/`lookup` 条件。

## 19. M3f（2027-01-01）：**900 达成** —— 根因 = PPE ethertype 走查表从未编程

**结论**：AP 桥接 5G160，`iperf3 -R`（平板小米 Pad 6S → 主机），加 tc-flower 流卸载规则后**稳态约 938–942 Mbps**（三轮末 3 个 2s 窗：942/941/942、941/940/941、942/942/938；全程均值 809 / 854 / 836，含 ~10s 爬坡），**超过原厂 897–932**；相比 M3e（404–570）翻倍；irq36 由 CPU 路径 ~6–7k/s 降到 ~1.4–2.3k/s。

### 根因（RE 定位，2026-12-31 23:00–2027-01-01 02:30）
1. **PPE ethertype 走查表（0xED0..0xEEC）从未写**：PPE 必须先"走过"帧的 ethertype 才能到达 IP 头。原厂 `hw_nat` 的 `ppe_set_ether_type`（0xC7C4）成对写 `0xE8C`（使能位）+ `0xED0+4*(i/2)` 的 u16 表；`ecnt_driver_ppe_hook_func` 的槽表为 0:0x8100, 1:0x88A8, 3:**0x0800**, 4:0x86DD, 8:0xC021, 9:0x8863, 10:0x8021, 11:0xC223, 12:0xC057, 13:0xC023（8..13 同时开 outer 位）——**其使能位 = 0x3F003F1B（= stock 读回值，逐位吻合）**；表字应为 `0xED0=0x88A88100, 0xED4=0x08000000, 0xED8=0x000086DD, 0xEDC=0, 0xEE0=0x8863C021, 0xEE4=0xC2238021, 0xEE8=0xC023C057, 0xEEC=0`。fork 只写了 0xE8C（使能位），从未写表 → **PPE 认不出 0x0800 → 走不到 IP 头 → 不做 IPv4 5T 查表 → 走 L2B（bridge/class）哈希** → 这就是之前那些"与 dport 无关、全奇、0x4000 空间"的 RX hash（20885/0x4185/0x45c1…，ARP 也有 hash）的来历。OpenNPU 源码 `src/services/ppe.c:267` 原话："PPE walks past an ethertype only if it has been told about it… Without at least the IPv4 slot the PPE cannot reach an IP header, so it cannot match a flow"。
2. **槽公式（RE + 复算）**：原厂 IPv4 5T 块在 **SRAM 表**（hash 0..0x1FC，FE 窗口 index=hash，64B/条）；`V = 4*fold7(0x34567812 ^ ports_word ^ dst_ip ^ src_ip)`，ports=(sport<<16)|dport，`fold7=(r8&0x7f)^((r8>>7)&0x7f)^((r8>>14)&0x7f)^((r8>>21)&0x7f)^(r8>>28)`，4 槽桶 V..V+3；**原厂 dump 24/24 活动 IPv4 5T 条目对账通过**（详见 `reports/stock_table_slots_re.md`、`hit_condition_re.md`）。**RX 报的 hash 不是命中槽**（修好 ethertype 表后为 0x45c1 之类，仍 ≠ V）→ 绑定必须用 V。
3. **NPU 64B 提交 bug**：`airoha_npu_foe_commit_entry()` 对 `entry_size != 80` 返回 `-EINVAL`；旧 `foe_commit_entry()` 只在 `-EOPNOTSUPP/-ENODEV` 时回退 FE 窗口 → NPU 在线时 64B 条目的 SRAM 提交永远到不了硬件。修：仅 `PPE_ENTRY_SIZE == 80` 走 npu_foe_commit。
4. **FLOW_CFG**：hw_init 末尾 `fe_clear(FLOW_CFG, IP6_6RD)` 把刚写的 0x06BBF7C0 清成 0x06BBF3C0；stock/OpenNPU 为 0x06BBF7C0 → 7523 不再清该位。

### M3f 内核改动（`patches-m3d/m3f-kernel.patch` = M3e+M3f 全量；相对 M3e 的增量）
- **ethertype 走查表** 8 字（如上）+ `L2B_ETYPE=0x3F003F1B` + `L2B=0x001B077F`（stock 值）；
- 64 字节 FoE 条目：`PPE_ENTRY_SIZE=64`、`TB_CFG=0xEF403FB4`（ENTRY_SIZE 位清）、`TB_BASE = foe + 0x4000*64`（= 原厂 `PpeFoeBase + 0x4000*size`；硬件 DDR 表基址 = foe+0x100000）；sw_idx ↔ hash 一致（shadow 索引 hash，0..0x7FFF 2MB）；
- **7523 待绑定 IPv4 5T 流按 ht0 槽 V 提交**（4 槽探测，shadow `foe+V*64` + `commit_sram_entry` → FE 窗口 index=V；TTL=0）；
- NPU 64B 提交回退修复；FLOW_CFG IP6_6RD 不清（7523）；tc IPv4 `data.eth` 修复（m3j 起保留）。
- 实验旋钮/打印均已剥离（干净的 m3f）。

### 验收（M3f，2027-01-01 02:44–02:5x 刷入 B 槽）
- **刷写**：M3e→rollback(A 原厂)→flash(M3f)→AB 保持 A 槽不动；**postcheck 41/41 PASS**；`/root` 空；无 tc 残留（测试后已清）。
- **测速**（平板 5G160 2401Mbps；主机 iperf3 -s；`iperf3 -R -i 2`；规则 `tc filter add dev eth0 ingress protocol ip pref 1 flower ... action mirred egress redirect dev phy1-ap0`，在 iperf 启动后 1.5–3s 加）：
  | 轮 | 稳态（末 3 个 2s 窗） | 全程均值 | 备注 |
  |---|---|---|---|
  | 1 (30s) | 942 / 941 / 942 | 809 | 0-10s 爬坡 431→716→791→849→898→916→936（CPU 阶段 TCP 回退后恢复） |
  | 2 (24s) | 941 / 940 / 941 | 854 | 660→…→920→930→933→941 |
  | 3 (24s) | 942 / 942 / 938 | 836 | 592→…→916→935→939→942 |
  | 对照：原厂 stock | 897–932 | — | 2026-12-31 实测 |
  | 对照：M3e（无 offload 生效） | 404–570 | — | 之前各轮 |
- **证据**：`flows` = `hash=0100/01c8/004c BND IPv4 5T`（=ht0 V）；irq36 1400–2282/s（offload 生效后）；`reports/raw/`（本轮日志另存 `/tmp/m3f_acc*.txt`，已收进 `reports/raw/m3f_*`）。

### 产物
- `out/`（M3f 当时；现 out/ = M3i，M3f 快照 `out-m3f-20270101/`）：`KernelB.bin 4,537,264` sha **f19a0d13…** / `KernelB.pad` **60b25c2d…**；`RootfsB.bin` **c6818b02…**（=M3e 同）/ `RootfsB.pad` **fcadef48…**（同）；`tclinux_info B [0x453ab0,0x6d5c,0x44c9de,0xcc,0x5ca3ba]`；`build/Image` sha **b8786a1b…** 14,778,880B；`build/m3f-kernel.patch`；`x3_verify_out.py` PASS；`out-m3e-20261231/` = M3e 快照。
- 实验内核/产物：`m3-work/{m3u-ht0,m3v-ht0dbg,m3w-ht0fix,m3y-rxdbg,m3z-etbl,m3f-900}`；补丁 `patches-m3d/experiments/x3-offload-experiments-{m3t,m3y,m3z}.patch`、`patches-m3d/m3f-kernel.patch`。
- 报告：`hit_condition_re.md`（含 Round 2/3）、`stock_table_slots_re.md`、`stock_foe_dump_analysis.md §8`、`offload_experiments_m3f_m3g.md §11–§13`。

### 限制/说明（如实）
- **900 依赖 tc-flower 卸载规则**（本 fork 的硬件 offload 入口 = tc block；测试即用此规则触发）。**不加规则时流量仍走 CPU（~400–570，M3e 同）**。**修正（审核后）**：fw4 的 `flow_offloading`/`flow_offloading_hw` 实际为 1、nft flowtable（devices=lan1..4,phy*-ap0; flags offload）已配置；但 **AP 桥接流量不进 inet forward flowtable（`flow add @ft` 只走 forward；`CONFIG_NF_CONNTRACK_BRIDGE` 未设）→ AP 模式结构性不能自动卸载**；**路由模式 IPv4 NAT 在 M3f 之后可能自动 offload（未实测；M3d 的负面结论在 M3f 前，不构成反证）**。
- 稳态 940+；但 iperf 刚启动的 ~8–10s 在 CPU 路径（规则未加/流未绑定），TCP 有回退，故 30s 均值 809–854（稳态达标，均值受爬坡拖累）；规则加得越早（1.5s）爬坡越短。
- 只测了下行（`-R`，即用户要求的"下行 900"）；上行/2.4G/路由模式未复测（M3e 数据 593–622/241/275 仍参考）。
- 未做新一轮独立审核（时间）；本轮变更集中在 4 个内核文件 + 文档，已复核 diff（`m3f-kernel.patch`）。**（后记：2027-01-01 04:0x 第一轮独立审核完成，见 §21 与 `audit_m3h_*.md`；M3f 存在 debugfs 越界 P0，已在 M3i 修复。）**

## 20. M3h（2027-01-01）：控制台修复 —— IPv6 地址 + NAT/公网 IPv4 + 设备名说明

**用户反馈（2027-01-01 03:00 截图）**：控制台「上游 NAT」= 无法完整判定、「公网 IPv4」= —、「IPv6」= 未获取地址、客户端只有 MAC 没名字。

### 根因与修复
1. **NAT / 公网 IPv4**：`/usr/libexec/maofan-stun`（MaoFan 主题的 NAT 探测小程序，70,180B）**是 VFPv3/NEON 编译的**（objdump：227 条 VFP/NEON 指令，如 vst1.64/vmov.i32/vldr），而 X3 **没有可用 VFP**：原内核 `CONFIG_VFP` 未设；本轮试开 `CONFIG_VFP=y + CONFIG_VFPv3 + CONFIG_NEON` 重建内核（m3g，Image 2e3b1dfe…）后启动日志仍 **`VFP support v0.3: not present`**（`fmrx(FPSID)` 触发 undef → 该 CPU 无 VFP；vfp_init 在 `VFP_arch` 非 0 时打印 "not present"）→ 二进制一跑就 SIGILL（rc=132）→ stun.uc 报 "STUN 探测进程无输出" → type=unknown、public_ip 空 → 「上游 NAT=无法完整判定」「公网 IPv4=—」。
   **修复**：装 **ucode-mod-socket** → 走 stun.uc 自带的**纯 ucode RFC5780 回退**。`socket.so` 由 ucode 2026.12.13 源码（`x3-owrt/openwrt/dl/ucode-2026.12.13~fda347dd.tar.zst` 的 `lib/socket.c`）用软浮点工具链编译：`arm-openwrt-linux-muslgnueabi-gcc -shared -fPIC -O2 -D_GNU_SOURCE -I <ucode>/include -I <staging>/target-.../usr/include -o socket.so lib/socket.c`（无 VFP 指令；NEEDED 仅 libc+libgcc_s）→ 放 `/usr/lib/ucode/socket.so`。stun.uc 逻辑：二进制失败后 `if (!r && sock) probe_via_ucode()` → 成功：**`method=ucode-stun`、`type=full-cone`（NAT1·全锥形）、`public_ip=203.0.113.103`、`public_port=57676`、`resolved_ip=1.15.12.228`**（`stun6.gou.fan:3478`）。→ 控制台「上游 NAT」= NAT1·全锥形、「公网 IPv4」= 203.0.113.103。
   （m3g 的 VFP 内核尝试**无效**，最终内核回退到 M3f 的 Image b8786a1b。）
2. **IPv6**：上游（光猫）在同 L2 上有全局前缀（主机看到 `2001:db8:1:2::/64` 的 RA 与 GUA）；但 X3 作旁路由 `forwarding=1`，OpenWrt arm_cortex-a7 默认 `accept_ra=0` → X3 不做 SLAAC，只有 ULA（`fd0d:…`/`fdfd:…`）→ 控制台只认全局地址 → 「未获取地址」。
   **修复**：新增 `/etc/sysctl.d/80-x3-ipv6.conf`：`net.ipv6.conf.br-lan.accept_ra = 2`（**实际由 `/etc/hotplug.d/net/00-sysctl` 在 br-lan 创建时应用；S11sysctl 早于 S20network、此时 br-lan 不存在、`-e` 静默忽略** — 首轮审核更正）→ br-lan 拿到 GUA **`2001:db8:1:2:f211:22ff:fe33:4450/64`** + `2001:db8:…:df00::/64` 路由 → `ubus call maofan snapshot` 的 ipv6 字段已有该地址 → 控制台「IPv6」显示 ✓；客户端 GUA 也正常。
3. **设备名字**：旁路由(AP)模式下 **DHCP 在光猫**（192.168.1.1）→ X3 的 dnsmasq 无租约 → `luci-rpc getHostHints` 无 hostname → 客户端只显示 MAC。**主题支持自定义设备名称**：客户端条目旁的「编辑」按钮（`overlays.js` title='编辑名称、接入方式与图标'，`device_save` rpcd）→ 可设「设备名称/接入方式/设备图标」，保存后控制台按名称显示。**路由模式**（`x3-mode router`，X3 自己做 DHCP）下会自动带 hostname；旁路由下无法自动获知（光猫的 DHCP 租约不在 X3 上）。随机 MAC 的设备（平板 `02:aa:bb:cc:dd:ee` 等）OUI 也只能到随机前缀，手动命名最实用。

### 变更（M3h = M3f + 2 个 rootfs 文件；内核 = M3f 同一 Image b8786a1b）
- `/etc/sysctl.d/80-x3-ipv6.conf`（accept_ra=2）
- `/usr/lib/ucode/socket.so`（ucode-mod-socket；71,456B）
- （m3g 内核 VFP 实验：`CONFIG_VFP/VFPv3/NEON=y` 重建 → "VFP support v0.3: not present" → 无效、已回退，记录在 `flash_exec_log.md §13`。）

### 验收（M3h，2027-01-01 03:4x 刷入 B 槽）
- **postcheck 41/41 PASS**；`/root` 空；无 tc 残留（测试后已清）。
- IPv6：`accept_ra=2` ✓；`2001:db8:1:2:f211:22ff:fe33:4450/64` ✓；snapshot ipv6 ✓。
- NAT：`ubus call maofan nat_start` → `/tmp/maofan-nat.json`：`"type": "full-cone"`、`"public_ip": "203.0.113.103"`、`"public_port": 57676`（端口易变：复核测得 56839/57249/57351）✓。
- **900 回归**：内核与 M3f 同一 Image（b8786a1b）；rootfs 只加 2 个文件（不影响转发路径）。刷完时 adb 平板不在线 → 本轮未重跑 900 iperf。**后补**：runtime 审核 2027-01-01 05:0x 复测 M3h：不加规则 414Mbps、加规则后 2s 窗 351→…→942/941（20s 均值 787）✓；M3i 复测见 §21（run3 30s 均值 802、run4 重绑 24s 均值 933）。
- 控制台：刷新后「上游 NAT」= NAT1·全锥形、「公网 IPv4」= 203.0.113.103、「IPv6」= 2001:db8:…4450；设备名可编辑。

### 产物
- `out/` = M3h（当时；现 out/ = M3i，M3h 快照 `out-m3h-20270101/`）：`KernelB.bin 4,537,264` sha **20c224bb…**（与 M3f 同一 Image b8786a1b；**KernelB 与 M3f 的差异仅为 HDR2 rootfs_len 2 字节 0x5ca3ba→0x5cf64a，FIT/Image 相同**；打包是确定性的 — 首轮审核更正，非“FIT 时间戳”）/ `KernelB.pad` **dae3ec30…**；`RootfsB.bin 6,093,246` sha **503a8c70…** / `RootfsB.pad` **91739697…**（root.squashfs 6,092,362B `bce7bde0…`，937 文件）；`tclinux_info B [0x453ab0,0x6d5c,0x44c9de,0xcc,0x5cf64a]`；`out-m3e-20261231/`。
- `m3-work/m3h-rootfs`、`m3-work/m3h/root.squashfs`、`m3-work/m3h-ipv6nat/pack`、`out/build/socket.so`。


## 21. M3i（2027-01-01 05:0x）：第一轮全面审核的修复（P0 + P1/P2/P3）——历史版本（已被 M6 #4 取代）

**背景**：2027-01-01 03:5x–04:4x 五个独立审核子代理（image/code/docs/runtime/gaps；报告 `audit_m3h_{image,code,docs,runtime,gaps}.md`，汇总 `audit_m3h_round1_summary.md`）对 M3f/M3h 做了全面检查。最重要的发现：**`cat /sys/kernel/debug/ppe/{bind,entries,raw}` 会 panic 重启**（M3f 引入的回归；审核过程中因此误触 2 次重启：19:56:26 UTC = gaps 的 `head -c 800 ppe/bind`；19:58:40 UTC = runtime 的 `head -20 ppe/entries`；`head/wc` 不能规避，seq_read 首次填充即跑完整循环）。M3i = 修复版。

### P0：debugfs 越界（`struct airoha_foe_entry`=80B vs 64B 槽）
- **机制**：`sizeof(struct airoha_foe_entry)` 仍为 80（union 含 76B `airoha_foe_ipv6`），而 M3f 令 `PPE_ENTRY_SIZE=64`；`airoha_ppe_foe_read_entry_locked()` 按 `sizeof(*entry)` 从 64B 槽 `memcpy(80)`；debugfs 的 `bind/entries/raw` 遍历 `i=0..0x7fff`，末槽 `0x7fff*64=0x83ffffc0..0x84000010` 越过 2MB shadow 末尾 0x84000000 进入 `npu-binary@84000000`（nomap，未映射）→ 持 `spin_lock_bh` 的 data abort → `panic_on_oops=1` → 3s 重启。M3e 安全（80B 槽=80B 结构）；m3k–m3o 实验内核同因。
- **修复**：`read_entry_locked` → `memset(entry, 0, sizeof(*entry)); memcpy(entry, hwe, PPE_ENTRY_SIZE_SOC(eth));`（7523=64）；debugfs 遍历跳过 `0x7fff` 与 `0x200..0x3fff`（无效区间），`raw` 按 `entry_size/4` 打印。
- **实测**：`cat ppe/bind`、`entries`、`raw` 各读多次 → uptime 稳定（165.63→165.70）、无重启、`dmesg` 无 "Unable to handle" ✓（M3h 上同一操作 100% 重启）。

### P1 修复
1. **IPv6/3T/DSLITE 不可 offload（如实声明 + 代码护栏）**：EN7523 IPv6 条目 76B > 64B 槽（原厂 64B 表确有 IPv6_5T/3T 条目，说明 fork 的 76B 布局需重做；IPv6 哈希未 RE）→ 只对 `IPv4_HNAPT` 提交；`insert_entry` 7523 分支对非 HNAPT 直接 `-EOPNOTSUPP`（留 CPU 路径，不再提交截断条目到不可达槽）。**文档声明：硬件 offload 仅 IPv4 5T（tc 规则）；IPv6/3T/L2B/DSLITE 走 CPU（IPv6 下行 ~CPU 限速）。**
2. **老化后不重绑**：绑定流空闲 ~60s → 硬件 BND→UNBIND→INVALID；旧 7523 路径只在 `pending_flows` 找流（绑定后已移入 `foe_flow[]`）→ 永久回落 CPU。**修复**：pending 未命中时按 5 元组在 `foe_flow[0..0x1ff]` 找已绑定流（`airoha_ppe_7523_find_bound_flow`），恢复 `BIND` 状态（`e->data.ib1` 可能带老化后的 INV/UNB 状态 → 显式置 BIND），按 ht0 槽重提交（`airoha_ppe_7523_foe_bind`）。**实测**：`--cport 40000` 固定 5 元组 → 30s 跑完 → 空闲 ~90s（条目老化消失）→ 第二个 24s iperf 同一 5 元组 → `entries` 重新出现 `00018 BND IPv4 5T` ✓、`flows` hash=0018 ✓、24s 均值 **933 Mbps**、稳态 **941/941/941**（修复前：第二跑 404 Mbps CPU 路径）。**注**：首次实现漏了“恢复 BIND 状态” → 提交的条目 state=INV 不命中（第二跑 404）→ 已修并复测 ✓（记录在此以免再犯）。
3. **900 边界（文档）**：仅 IPv4 下行、手工 tc-flower 逐连接规则、必含 `src_mac/dst_mac`（非 v1 `data.eth` 校验；缺 MAC → -EINVAL）、`<dport>` 来源、`tc qdisc add dev eth0 clsact` 缺一不可、空闲 60s 重绑（M3i 起 ✓）、重启失效、需 root SSH。`benchmark.md §11` 已补完整可照抄命令与边界。
4. **PPE_ENTRY_SIZE 按 SoC（P1-4）**：`PPE_ENTRY_SIZE=80`（默认/最大）+ `PPE_ENTRY_SIZE_EN7523=64` + `PPE_ENTRY_SIZE_SOC(eth)` 运行时；所有 stride/TB_BASE/FE 字数/foe_size/npu 条件改运行时；v1/7552/7581 等恢复 80B 语义（X3=64）；`AIROHA_FOE_ENTRY_WORDS` 恢复 20（80B）。X3 运行行为不变（实测 900/绑定/重绑均正常）。

### P2/P3 修复
- **ht0 槽探测语义**：同流（5 元组匹配槽内 words[1..3]）复用 → 空闲槽 → UNBIND 槽 → 满桶**不覆盖**（返回 `-ENOSPC`，流留 CPU；原厂满桶=不添加；原厂 dump 实测有满 4 槽组）；TTL 用 `AIROHA_FOE_IB1_BIND_TTL`（不再硬编码 0x01000000）。
- **`regs` debugfs 新增 `L2B` / `L2B_ETYPE` / `ETBL0..7`** → 设备实测：`L2B=001b077f`、`L2B_ETYPE=3f003f1b`、`ETBL0..7=88a88100 08000000 000086dd 00000000 8863c021 c2238021 c023c057 00000000`（**= stock，900 修复的运行时回读证据**）；`GLO_CFG=00038743`、`FLOW_CFG=06bbf7c0`、`TB_CFG=ef403fb4`、`TB_BASE=83f00000` ✓。
- **`x3l2dbg` 打印删除**（M3f 曾残留 1 条 `pr_info_ratelimited`）；`hw_init` 对 7523 跳过 80B TB_CFG rmw（消除 `EN7523 PPE0 SRAM size mismatch` dev_err 噪声，dmesg 干净 ✓）；`GLO_CFG` 使能位改为最后置（0x38742 → 写表 → `airoha_fe_set(EN)` → 0x38743 ✓）；TB_BASE 注释修正（`TB_BASE + (hash-0x4000)*64`，DDR 半区起点）。
- **rootfs**：删 `/usr/libexec/maofan-stun`（VFP 二进制：每次 NAT 探测 2×SIGILL + 临时 nft 规则加/删；`has_bin=false` → 直接 `probe_via_ucode`）；`socket.so` strip（71,456→61,128B，f3ec0efc…，去构建机路径；`require('socket')` 实测 ✓）；加 `/etc/hotplug.d/iface/90-x3-ipv6`（ifup lan 时兜底 `accept_ra=2`；实际生效路径 = `/etc/hotplug.d/net/00-sysctl`，**不是 S11**，文档已改）。
- **文档/产物**：`out/`=M3i（见下）；M3f/M3h 快照 `out-m3f-20270101/`、`out-m3h-20270101/`；`out/build/SHA256SUMS.txt` 重算（`sha256sum -c` 全过）、`verify.log` 重跑（M3i 值 PASS）、`pack.log` 追加 M3f/M3h/M3i、`mksquashfs-m3i.log`、`build-socket-so.sh`；`README-M3.txt`/`说明.txt` 重写头部（唯一“当前运行=M3i”，历史项标注“历史”）；`M3_acceptance §19/§20` 数字更正（三轮末 3 窗 942/941/942、941/940/941、942/942/938；M3e 404–570；FIT 时间戳→HDR2 rootfs_len 2 字节；S11→hotplug；out/=M3f/M3h→历史）；`benchmark §11` 补全命令与边界；归档 `00`/`02`/`03` 更新。
- **审核条目更正**：① gaps 的“802.11k 未下发”不成立——设备 `/var/run/hostapd-phy*.conf` 含 `rrm_neighbor_report=1`/`rrm_beacon_report=1` + `bss_transition=1`（11k/11v 均下发 ✓）；② code 的“LAN 口是 DSA slave 无 ndo_setup_tc”已由其自行更正（nft flowtable 经 DSA→conduit eth0→驱动可到达；但 AP 桥接流量不进 flowtable）。

### M3i 验收（2027-01-01 05:0x 刷入 B 槽；05:06:56 完成）
| 项 | 结果 |
|---|---|
| 刷写 | 用户断电重启后设备落回原厂 A 槽（.14）；由 A 槽 `x3f14/x3_flash.py flash` 写 B 槽 → ALL WRITES VERIFIED → **postcheck 41/41** |
| postcheck | **41/41 PASS**（两次 M3i 刷入均 41/41） |
| debugfs | `bind`/`entries`/`raw` 各读多次不重启、dmesg 无 oops ✓ |
| regs 回读 | GLO/FLOW/TB_CFG/TB_BASE/L2B/ETYPE/ETBL 全 = stock 值 ✓ |
| ht0 绑定 | LAN→WiFi iperf：`flows` = `hash=0018 BND IPv4 5T`（V=0x18：`V=4*fold7(0x34567812 ^ ports ^ dst ^ src)`，IP 取 BE u32、ports=(sport<<16)|dport；`entries` 00018 BND ✓） |
| 900（run3，30s） | 2s 窗：536 311 568 718 798 863 907 911 927 823 913 **941 930 944 941**；全程均值 802 |
| 重绑（run4，24s，同 5 元组老化后） | 2s 窗：846 940 941 939 942 941 941 942 932 **941 941 941**；均值 **933**；`entries` 00018 BND ✓ |
| IPv6 / NAT | GUA ✓（accept_ra=2）；NAT full-cone/公网 IP ✓ |
| 设备状态 | `/root` 空、tc 规则/qdisc 已删、三模块已 rmmod、dmesg 干净、postcheck 41/41；平板在 5G（测试用） |
| 事故记录 | 04:39 从 M3i-1 rollback 回 A 槽后设备离线（.13/.14 无响应，~20 分钟；其余 rollback 均正常）；用户**断电重启**后原厂 A 槽正常启动 → 由 A 槽刷入 M3i。暖重启后 A 槽未起来的原因未定位（未复现）；断电重启可恢复。**教训：rollback 后若 105s 未见 .14，先断电重启再 flash** |

### 产物
- `out/` = M3i：`KernelB.bin 4,540,000` sha **f97b31e9…** / `KernelB.pad` **14b90cc3…**；`RootfsB.bin 6,057,390` sha **2e763327…** / `RootfsB.pad` **c4d38880…**；`root.squashfs 6,056,506` **d8cb525f…**（937 文件）；`tclinux_info B **[0x454560,0x6d5c,0x44d48f,0xcc,0x5c6a3a]**`；`Image` **ad0e5264…**（14,778,880B）；`build/m3i-kernel.patch`（647 行 = M3e+M3f+M3i 全量；`m3f-kernel.patch` 保留）；`build/socket.so 61,128 f3ec0efc…`；`build/{mksquashfs-m3i.log,build-socket-so.sh}`；快照 `out-m3e-20261231/`、`out-m3f-20270101/`、`out-m3h-20270101/`。
- 原始日志：`reports/raw/_m3i_run1.txt`（14s 绑定跑 911）、`_m3i_run3.txt`（30s 900）、`_m3i_run4.txt`（24s 重绑 933）、`_m3f_acc1..3.txt`、`README-m3i.txt`（非 iperf 验收记录）；M3h 复测见 `audit_m3h_runtime.md §3`（无单独 raw）。

### 仍未做 / 如实声明
- **路由模式 IPv4 NAT 是否自动 offload（nft flowtable）**：未实测（需要切 `x3-mode router` 并改主机网络进行 15 分钟测试）；文档按“可能自动、未实测”表述。
- **AP 桥接自动 900**：结构性不可行（bridge 流量不进 nft flowtable；`CONFIG_NF_CONNTRACK_BRIDGE` 未设）→ 需要内核级自动学习（仿 stock hw_nat 在 insert_entry 用帧 5 元组 + bridge FDB 建条目）——下一里程碑，不在本轮。
- **IPv6 5T/3T offload**：需先 RE IPv6 哈希 + 重做 64B IPv6 条目布局——下一里程碑。
- 设备名自动获取（旁路由 DHCP 在光猫）→ 主题手动命名即可；访客隔离同子网/同 PSK；无 11r/EasyMesh；WDS 未测；路由模式无 IPv6 WAN；5G STA 失败=环境。
- GitHub 公开仓库：本轮已本地更新（脱敏：公网 IP/GUA 也替换；并 scrub 了此前提交里可还原真实 MAC 的字符串），**push 仍缺凭据**；已推送的 `d68bbb6` 历史里仍含可还原 MAC 的字符串（需带凭据的 force-push 才能改写）。

### 第二轮独立审核（2027-01-01 05:2x–05:4x，`audit_m3i_r2_image_code.md` / `audit_m3i_r2_docs.md`）
- **镜像/内核/rootfs/设备：GO**（无 P0/P1；P2×2、P3×12 不阻塞）。独立复核：out 6 文件 sha 逐字节一致、repack 6/6 复现、FIT 内嵌 kernel==Image `ad0e5264`、rootfs==`d8cb525f`、five 正确、`git apply --check` 于 baseline PASS、`git diff` sha==patch `59a7cff7…`、构建树==补丁；**重绑独立复现**（V=0x18；raw w1..w3=`c0a8010f c0a8018f 14519c40`；老化→再打流→`00018 BND`、24s 均值 918、稳态 939–942）；**状态恢复路径**（`hwe.ib1` 把 `e->data.ib1` 抄成 INV 后仍能恢复 BIND）实测通过；debugfs 各阶段读 ≥10 次不重启（uptime 910→1634 单调、dmesg 0 异常）；postcheck 41/41；`bind/entries/raw` 安全；grep 无真实 MAC/口令。
- **遗留 P2（记录，不阻塞）**：① ht0 4 槽占用取自 shadow，硬件老化不刷 shadow → 同桶 4 条全老化时新流会 `-ENOSPC` 留 CPU（保守、不覆盖 BIND；概率低；后续可在探测前刷新 4 槽）；② NPU 仍按 80B 做 `HWNAT_INIT`（host 随后覆盖；当前无实害）——**声明在此**；
- **文档/归档/仓库（r2）**：`audit_m3i_r2_docs.md` = NO-GO-with-fixes（P1×5：归档 00 下半部 M3c/M3d、03/08 仍 M3d、flash_plan 注未落到归档、仓库 2fd6bb8 脱敏回退、仓库 docs 未同步；P2/P3 若干）→ 已修 → **r3 复核（`audit_m3i_r3_docs.md`）**：镜像/哈希/900 raw/归档完整性/zip/维修包 = **GO**；剩余 3×P1（仓库脱敏映射重写/03/08/flash_plan）+ P2/P3 → 已按 r3 “最小转 GO 路径”修复（重写有序映射重导出+扩门禁 `grep` 0 命中、公开仓库移除内部审核报告、03/08 改 M3i、flash_plan 工作区加注并同步、00/02 数字 930/944/941 与 647 行、README-m3i、§21/00 的 r2/r3 结论）；归档/zip 已重建。**最终口径**：镜像/代码/rootfs/设备 = GO；文档/归档/仓库 = GO-with-notes（残余 P2/P3 见 r3 报告）。
- **P3 记录**：`hw_to_sw_idx` 仍接受 0x200..0x3fff / 0x7fff（无害，建议后续收紧）；`flush_sram_entries` 对非 v1 仍按 80B 步长（7523 不可达）；`hw_init` 两处 80B 旧注释；`out/build.log` 已换为 M3i 构建日志（`build/build-m3i.log`；M3f 日志另存 `build/build-m3f.log`）；`m3i-kernel.patch` 实为 647 行。

## 22. M3j（2027-01-01 11:33 刷入 B 槽）：互联网下行**自动 offload**（`x3-offloadd`）

**背景**：用户反馈「原厂同桥接拓扑下互联网也能到 900，移植版只有 146.08/145.92（全球网测，平板 5G）」；本地 LAN→WiFi 的 900 在 M3f/M3i 已成立（手工 tc 规则）。根因：原厂 900 靠闭源 `hw_nat` 从帧**自动学习** IPv4 5T FOE；本 fork 的硬件 offload 只对「有 tc-flower/nft 规则的流」生效，AP 桥接互联网流没有规则 → 全走 CPU。本轮补：用户态守护 `x3-offloadd`（ucode）+ rootfs/init；**内核不变**（Image `ad0e5264…`）。

### 22.1 守护设计（`/usr/sbin/x3-offloadd`，源码 `out/build/x3-offloadd.uc` 16,124B sha `20e69464…`（v6 终版；v1 13,754B `502b3911…` → v2 14,935B `6c6b1f97…` → v3 15,098B `c1bbb966…` → v5 `20e69464…`））
- AF_PACKET（`socket.create(17,3,0)`，`bind({family:17, interface:'eth0', protocol:3, address:'00:00:00:00:00:00'})`）嗅探 eth0 入口（下行方向）；解析以太网+IPv4+TCP 5 元组（untagged、非分片）；`dst_mac` 查 `iw dev <ap> station dump` 得到的 STA→AP 映射（10s 刷新）。
- 每流累计 IP 字节；**门控**：同一 STA 有 **≥2 条 bulk 流**（每条已走 ≥256KB 且 20s 内有 CPU 帧）才给该 STA 的 bulk 流装规则（单流不卸载，见 22.4）。
- 规则：`tc filter add dev eth0 ingress protocol ip pref <200..247> flower indev eth0 skip_sw src_mac <src> dst_mac <dst> ip_proto tcp src_ip <sip> dst_ip <dip> src_port <sp> dst_port <dp> action mirred egress redirect dev <ap>`；装成功即 `in_hw`（`skip_sw` 失败会返回错，守护记 `fail=` 并 20s 后重试，3 次放弃）。
- 规则 TTL 60s → 删；STA 离线/漫游 → 删；STA 低于门控（<2 bulk 活跃流）→ 删；SIGTERM/INT → 删自己规则；启动清理规则残留（**历史 M3k 行为**；现行 M6 #5 v6.6 仅按自有 handle 0x100..0x12f 清理，不碰外部/无 handle 规则，见 §28.5）。
- `offload_pass` 由 `tick` 调用（v1–v5：每 ≤32 帧批次后；v6 起 **1s 节流**；只在有 bulk 流时做 O(n) 扫描）；`et` 主动收帧，硬件接管后 CPU 收不到该流（无需再统计）。

### 22.2 实测（平板 5G 160MHz 2401.9Mbps 经 X3 桥接；源 `mirrors.bfsu.edu.cn`，host 直连单流 563M / 4 流 1097M；逐秒 = 平板 wlan0 rx_bytes 差分；证据 `reports/raw/m3j_state.txt`、`acc_n*.txt`、`acc_up.txt`、`acc_local.txt`）
| 场景 | 规则 | 逐秒（Mbps） | 均值 |
|---|---|---|---|
| 互联网单流 | **0**（门控） | 8–351（含起步；稳态 ~212–351） | curl 平均 236（v1 首版另一次 291 未归档） |
| 互联网 2 流 | 3 filter（tc 6 行） | 56–776（含首秒 56） | 逐秒 609 / curl 平均 565 |
| 互联网 4 流 | 6–7 filter | 301–938（含首秒 301） | 逐秒 837 / curl 平均 761 |
| 互联网 8 流 | 15 filter | 253/616 起步；第 3–12 秒 938–974 | 逐秒 872 / curl 平均 796（M3i 无门控同法 逐秒 915–1027 / 平均 846） |
| 对照：CPU 路径 8 流（无守护） | — | 425–618 | 482 |
| 对照：CPU 路径 4 流 | — | — | 485 |
| 上行 平板→公网 iperf3（`116.169.118.91`） | — | 174/180/174 | 158（稳态 ~180；有线主机 175–182） |
| 本地 LAN→WiFi（手工规则 pref 1） | 1 | 871→936 | 787（16s 含爬坡） |
- **结论**：互联网下行在「多流（测速 App 典型）」场景稳态 **~900–1000 Mbps（1000M 打满）**；上行 **~180 Mbps**（200M 套餐上限，与有线同）→ 用户目标达成；单流保持 CPU 路径（v1 8–351/平均 236；v6 111–384/262，无回归）。
- 清理：TTL/低于门控后 `rules=0 flows=0 BND=0`（03:37:29 del → 03:37:34 state rules=0）；postcheck **41/41**；IPv6 GUA ✓ `accept_ra=2` ✓；NAT full-cone/`203.0.113.103` ✓；`/root` 空；dmesg 2 行已知。

### 22.3 单流坍缩与门控（如实、未解）
- 互联网**单流**流被硬件接管后吞吐坍缩（`sing3` 逐秒：116/191/571/510/186/292/114/551 → 21/1/2；删规则后 34→317 恢复）；本地单流 900 正常；8 流正常。
- 已排除：hash 槽错（`V==槽`）、条目字段（与本地 900 条目同形）、WiFi tx 失败（tx_failed +0）、校验错（平板 InErrs/InCsumErrors=0）、eth0/AP drop 计数、ACK 出不来（嗅探 uplink ACK 正常 7163/10s）、硬件未命中（irq×6 降、守护看不到该流帧）。
- 原厂对照（A 槽 `/dev/mem` dump，11:0x）：原厂互联网流**双向建条目**（下行 `etype=0x0041 data=0x0F3F3800 ib2=0x000B2261`=PORT_AG 0x59/ACTDP 0x0F/SHAPER 0x3F；上行 `etype=0x8410 data=0x193F2000 ib2=0x00FFE224`）；本 fork 条目 `data=0x007F3800 ib2=0x00000261 etype=0x0181`（wcid 由本驱动 WED 表给）——本地流同字段可 900，故字段差异不是单流坍缩的充分原因。
- 处置：先**门控**规避（单流走 CPU）→ 待后续实验（复制原厂出口字段；或 PPE→WED 大窗口/长 RTT 丢包验证）再决定是否放开单流。

### 22.4 rootfs / 产物 / 刷写
- rootfs：`m3i-rootfs` + `/usr/sbin/x3-offloadd` + `/etc/init.d/x3-offloadd`（procd，S96：`insmod act_mirred/cls_flower/sch_ingress` + `tc qdisc add dev eth0 clsact`；stop：SIGTERM 守护+sweep pref 200–247+del clsact）+ `/etc/rc.d/S96x3-offloadd` → 1300 项；`root.squashfs 6,051,626` `54126011…`（v6 终版；v1 时 6,054,170）。
- 产物（v6）：`KernelB.bin 4,540,000` `5875ea72…` / `KernelB.pad` `a311ce09…`；`RootfsB.bin 6,052,510` `22ec9fec…` / `RootfsB.pad` `3f5c1646…`；`tclinux_info B [0x454560,0x6d5c,0x44d48f,0xcc,0x5c572a]`；flags 同前；快照 `out-m3i-20270101/`（M3i 全量，含 build/）。
- 刷写（11:2x–14:0x，共 6 次 B 槽刷入：v1 11:33 → v2 12:5x → v3 13:4x → v5 13:4x → v6 13:48 首启/13:58 重打包校验；各版值见 §22.5 版本表）：每次都是 rollback（回 stock A）→ `/tmp/x3f14/x3_flash.py flash --outdir m3-work/m3j/pack --port 9010 --reboot`（ALL WRITES VERIFIED）→ ~150s 后 `postcheck --mode openwrt --tclinux <five>` → **41/41**。v1 首版（无 ACTIVE_WINDOW）→ 发现「已结束的 bulk 流会被重新装规则」→ v2 加 `ACTIVE_WINDOW=10`（审核后改 20）；v3 = +smac 进 key；v5 = +hex 流 key + 8MB 捕获缓冲；v6 = +第二轮审核代码修复（见 §22.7）。
- 文档/归档：`flash_exec_log.md §15`、`RE_X3.md §16`、`patches-m3d/README.md §11`、`reports/README.md §2`、`raw/README-m3j.txt`。


### 22.5 第一轮独立审核（2027-01-01 11:5x–12:0x）与修复 → v2（历史；已被 v5 取代）

审核方式：两路只读独立审核（`audit_m3j_round1.md` 汇总）：① 镜像/rootfs/守护代码/设备运行态；② 文档/归档/zip/仓库脱敏与数字一致性。**结论：GO-with-notes（无 P0）**；下面按发现处置（P1 全修，P2 主要项修，余列未测）。

**代码修复（v2，daemon 14,935B sha `6c6b1f97…`；init 不变 `a20ee593…`）**
- **P1-1 门控失真（已修）**：v1 把 `installed` 流无条件算 bulk → 已结束流在 TTL 60s 内仍计入、且 TTL 批量到期会级联"below min flows"；速度测试后 60s 内新起的单流可能被卸载（单流坍缩重现）。v2：`offload_pass` 只把「**20s 内有 CPU 帧**」的 bulk 流计入（不再对 installed 豁免）→ 多流被卸载后约 20s 规则整批放下、帧回 CPU → 下一 tick 重新装（自愈循环）；单流永远只有 1 条 → 不卸载；已结束流不参与。实测 v2：单流 0 规则 ✓；8 流（9 filter、BND=9）→ 逐秒 939–993，curl 平均 655（同守护 /tmp 测试 8 流平均 1000）；结束 25s 后 `rules=0 BND=0` ✓。
- **P1-2 本地 900 归属（已修/重测）**：v1 那次本地 900 测试时守护也给该流装了 pref 200（因当时有 12–15 条 stale 规则）。v2（门控修复后）单本地流不会被守护卸载：重测仅手工 pref 1（`in_hw in_hw_count 1`），逐窗 894/888/835，均值 794；`pref list` = `pref 1`。
- **P2-1** 墙钟→单调：`now()` 读 `/proc/uptime`（日志 `x3-offloadd[58]`=uptime 秒）；避免开机 NTP 跳变导致 TTL/GC 误删。
- **P2-2** `iw` 失败/某 AP dump 失败时保留旧 STA 表（按 AP carry-over），不再清空全部映射。
- **P2-4** `MAX_FLOWS` 512→2048；非 bulk 流 60s GC（`SHORT_GC`）。
- **P2-5** `tc filter del` 真失败时保留跟踪、2s 后重试（`No such file` 视为已删）；`add` 失败先清该 pref 再重试一次。
- **P2-8** 周期 state 日志 30s→120s（`daemon.err` 噪声）。
- 另：`/etc/init.d/x3-offloadd stop` 实测（工单 P2-6 部分）：`del pref=… (shutdown)` → `stop (add=24 del=24 fail=0)`、rules=0 flows=0 clsact 删除 ✓。

**文档纠正（审核发现）**：`KernelB.bin` 大小 = **4,540,000**（4,539,744 是 FIT `fit_total`，此前 5 处写错）；归档 `00` 的 postcheck 命令 five 改当前值 `0x5c572a`（M3i 历史 `0x5c6a3a`）；`out/README-M3.txt`/`说明.txt`/`reports/README.md`/仓库 `README`/`INDEX` 的"当前/历史"标注；归档 `02/【说明】` 的 out/ 值 → M3j；`03/08` M3i→M3j；仓库脱敏补 IPv6 前缀/后缀片段；`raw/README-m3j.txt` 补规则计数口径与 v2 证据。
**数字口径（修订后）**：单流逐秒 `8 156 271 271 299 269 233 328 335 320 351 212`（v1）/ `53 274 369 318 276 325 231 303 281 245 351 177`（v2），curl 平均 236/240；`curl 平均` = 各连接 `speed_download` 之和；`逐秒均值` = 12 个 1s 采样算术均值（v1：N1 254、N2 609、N4 837、N8 872）；`rules` = `tc filter show | grep -c '^filter protocol'`（2 行/filter）；对照基线（CPU 8 流 425–618/482、4 流 485、M3i 无门控 offload 逐秒 915–1027/846）为会话记录、无归档 raw。
**未测/遗留（如实）**：长流 >60s 的 TTL 轮换（v2 多流每 ~20s 重装，未做长时下载实测）；STA 离线/漫游、pref 48 耗尽/evict、add 失败重试、模块缺失降级、路由模式下守护行为；单流坍缩根因（门控规避，未解）；UDP/IPv6 未 offload；多客户端并发；`m3j_state.txt` 为 logread tail 采样（非全量）。

**v2 产物（历史；当时 `out/`）**：`KernelB.bin 4,540,000` sha `17d0c815…` / `KernelB.pad` `327b657f…`；`RootfsB.bin 6,055,374` `ce74d9f3…` / `RootfsB.pad` `b9a021ed…`；`root.squashfs 6,054,490` `bb6fd366…`；`five [0x454560,0x6d5c,0x44d48f,0xcc,0x5c625a]`；daemon 14,935B `6c6b1f97…`；flags 不变。刷写：rollback→stock→`x3f14/x3_flash.py flash`（ALL WRITES VERIFIED）→ postcheck **41/41**（`reports/raw/m3j_postcheck.txt`，five 0x5c625a）。当时设备：B 槽 M3j v2；daemon 自启（uptime 计时）；无流时 rules=0/flows=0；IPv6 GUA、NAT full-cone ✓；/root 空。**当前 `out/` = v5，见下表/§22.6。**

**版本表（M3j 各次刷入；最终 = v6）**
| 版本 | 刷入（约） | daemon | KernelB.bin | RootfsB.bin | root.squashfs | five |
|---|---|---|---|---|---|---|
| v1 | 11:33 | 13,754B `502b3911…` | 4,540,000 `dd06513c…` | 6,055,054 `c191fce1…` | 6,054,170 `90d5bc1e…` | `…0x5c611a` |
| v2 | 12:1x–13:0x | 14,935B `6c6b1f97…` | 4,540,000 `17d0c815…` | 6,055,374 `ce74d9f3…` | 6,054,490 `bb6fd366…` | `…0x5c625a` |
| v3 | 13:1x–13:3x | 15,098B `c1bbb966…` | 4,540,000 `59aba63a…` | 6,055,354 `8ecedb37…` | 6,054,470 `80aec732…` | `…0x5c6246` |
| v5 | 13:4x | 15,677B `df556748…` | 4,540,000 `cc188cc5…` | 6,052,334 `323cec3f…` | 6,051,450 `8044fa22…` | `…0x5c567a` |
| **v6** | **13:5x** | **16,124B `20e69464…`** | **4,540,000 `5875ea72…`** | **6,052,510 `22ec9fec…`** | **6,051,626 `54126011…`** | **`…0x5c572a`** |

（v4 = v3 + 捕获缓冲（未单独刷）；v5 = v4 + hex 流 key；v6 = v5 + 第二轮审核修复（sta_raw hex key / tick 1s 节流 / STA 离线删规则失败重试 / evict 失败上报 / now 兜底 / recv 2048）。v6 的 pad：KernelB.pad `a311ce09…`、RootfsB.pad `3f5c1646…`。）

### 22.6 第二轮（自审 + 复测）：v3→v5 修复、补充测试、IPv4/IPv6 发现（2027-01-01 12:0x–13:2x）

**v3→v5（rootfs 内守护，内核保持 M3i）**
- v3：源 MAC 进流 key（网关 MAC 变化 → 新流；旧规则随 TTL 老化）。
- v4：AF_PACKET 捕获缓冲 `SO_RCVBUFFORCE 8MB`（实测 rcvbuf 180KB→16MB）；高 pps 突发时 tap 不再立即溢出（55 并发流突发：v3 装 2 条 → v4 装 8 条）。
- v5：**流 key 改为 hex 编码**——自审发现 ucode 对象 key 是 C 字符串：**含 0x00 的二进制 key 会被截断**（实测 `o["ab\0cd"]/o["ab\0ef"]/o["ab\0cdx"]` 塌成 1 个 key），而原 key（源 MAC+IP+端口原始字节）在 sport=80（`00 50`）、IP 含 0 字节、dport 末字节为 0 时会截断 → 不同流合并。改 `hexenc(...)` 后 key 为 36 字符 ASCII。
- **IPv4/IPv6 发现（重要）**：平板/Android 的 `curl`（及多数 App）对双栈域名**默认走 IPv6**（实测 `remote_ip=2001:db8:9:…`；`curl -4` 才走 114.247.63.126）。**IPv6 流不 offload**——结构限制：EN7523 的 FoE 条目 64B 装不下 IPv6 5T 布局（76B），7523 绑定路径只提交 IPv4 HNAPT（`airoha_ppe.c` 注释/代码）；因此 IPv6 走 CPU。实测（同源同时段，逐秒/curl 平均见 `raw/m3j_ipv4_ipv6.txt`、`raw/acc_final.txt`）：**IPv6 单流 124–133 / 8 流 306–338 Mbps（无规则）；IPv4 单流 131–417（curl 平均 279；v1 那次 8–351/236）/ 8 流 777–1021（curl 平均 751；v1 253/616 起步后 938–974/796）**。→ **900 只对 IPv4 TCP 流成立**；测速/下载请用 IPv4（或 App 选 IPv4 服务器）；本机不做客户端 IPv6 阻断（客户端 IPv6 仍可用）。
- 单流门控按「该 STA ≥2 条 20s 内有 CPU 帧的 bulk 流」判定：该 STA 无其它 bulk 流时单流 → 0 规则（v3/v5 实测 ✓）；若该 STA 同时有后台 bulk 流（≥2 条），门控满足 → 单流也会被卸载（设计如此）。

**补充测试（v3 daemon = v5 同逻辑；v5 已复测单流/8 流/本地）**
- **长流 50s（2 流）**：逐秒 194→1000–1200 持续；~20s 时 `del pref=200/201 (below min flows)` + 同秒 `add pref=200/201`（自动重装，逐秒无可见掉速）；结束后 rules=0 BND=0 ✓。
- **STA 离线**：下载中 `svc wifi disable` → ~10s 后 `del pref=200/201 (station gone)`、rules=0 BND=0；`svc wifi enable` → 重连 5G（192.168.1.143，2401 Mbps）✓。
- **服务 stop/start**：`del … (shutdown)` → `stop (add=24 del=24 fail=0)`；rules=0、clsact 已删；`start` 后守护重启（S96）✓。
- **55 并发 bulk 流突发**（2MB × 55，限速 400KB/s）：守护对多流捕获率下降（约 1–3k 帧/s），只学到 8 条流 → 装 8 条规则（其余走 CPU，无害）；**pref 48 耗尽/evict 未在真实流量中触发**。合成测试（`PREF_LAST=203`，4 槽 + 8 流）：规则数 ≤4、无 fail、无崩溃、吞吐均值 876；14s 内未观察到 evict（其余 4 条流未被装上，原因未细究）→ **evict 路径仍属未实测**。
- **本地 900（v5，仅手工 pref 1）**：`pref list = pref 1`、`in_hw` 1 条；715/812，均值 543（12s 含爬坡；`acc_final.txt`）。v2 时那次 894/888/835、均值 794 与 8 流 939–993/655 为会话记录（未单独归档 raw）。
- **多客户端**：实测第三台设备（192.168.1.63）的流也被自动卸载（`add pref=200 192.168.1.15:40532 -> 192.168.1.63:7892` 等，`ppe/flows` 见 BND）✓。
- 设备最终状态：M3j v6 在 B 槽；postcheck 41/41；daemon `20e69464…`（16,124B）自启；**无流空闲时 rules=0/BND=0**（`acc_final.txt`）；有流量时按门控/TTL 自动装卸（第二轮审核时单 STA 实测 24 规则/24 BND、fail=0、日志 34×ttl + 29×below-min）；IPv6 GUA + NAT full-cone ✓；/root 空；dmesg 2 行已知。

**仍未测/残余（如实）**：pref 48 耗尽/evict；路由模式守护；模块缺失降级；add 失败注入；STA 漫游（跨 AP）；多客户端并发（>2 STA）；长流 >60s 的 TTL 轮换（v5 多流每 ~20s 重装，50s 已测）；单流坍缩根因（门控规避）；IPv6/UDP offload（结构限制）。

**v6 终版产物（`out/`）**：`KernelB.bin 4,540,000` sha `5875ea72…` / `KernelB.pad` `a311ce09…`；`RootfsB.bin 6,052,510` `22ec9fec…` / `RootfsB.pad` `3f5c1646…`；`build/root.squashfs 6,051,626` `54126011…`；**`tclinux_info B [0x454560,0x6d5c,0x44d48f,0xcc,0x5c572a]`**；`build/x3-offloadd.uc` 16,124B `20e69464…`；flags 不变。刷写：rollback→stock→flash（ALL WRITES VERIFIED）→ postcheck **41/41**（`reports/raw/m3j_postcheck.txt`）。设备：B 槽 M3j **v5**；daemon 自启；无流空闲时 rules=0/BND=0（`m3j_state.txt` 的 `=== tc` 段 13:59:51：rules=0 bnd=0）；IPv6 GUA、NAT full-cone ✓；/root 空。

### 22.7 第二轮独立审核（audit2）与 v6 修复（2027-01-01 13:2x–14:1x）

两路独立只读审核：**audit2-image** = GO-with-notes（无 P0；镜像/rootfs/哈希/设备运行态自洽；审计时设备上 24 条规则/24 BND、fail=0）；**audit2-docs** = GO-with-fixes（哈希/SHA/zip/门禁全过；文档/归档若干陈旧值）。发现与处置：

**代码（v6，daemon 16,124B `20e69464…`；init 不变）**
- **P2-1 `sta_raw` 仍用原始 MAC 做 ucode key** → 含 0x00 的 MAC 截断（实测 `hexdec("00:1a:2b:3c:4d:5e")` 与 `00:aa:bb:cc:dd:ee` 塌成同一 key）：改 `hexenc(raw_mac(...))`（3 处）。
- **P2-2 `tick()` 每 ≤32 帧批次跑一次**（高 pps 时 ≈ pps/32 次/s，每次 2 次 `/proc/uptime` + 3 遍全表 + popen）：改 **1s 节流** + `recv(2048)`（原来 65536）；CPU 路径开销大降、捕获更连续（安装前 CPU 字节更多：497KB/340pkt vs 263KB/182pkt）。
- **P2-3 STA 离线时 `tc del` 失败→流仍被删（pref/规则泄漏）**：改仅当 `!installed` 才删流状态，否则下一 tick 重试。
- **P3-1** `now()` 兜底不再回落墙钟（保持单调）；**P3-2** `evict_one` 失败返回 false（不再空转装不上）。
- **P3-7** 清理设备 `/tmp` 测试脚本；**P3-5** `out/pack.log` 补 M3j 条目。

**文档/证据**
- **P1-1 `out/verify.log` 过期**：已按 v6 重跑（`five [0x454560,0x6d5c,0x44d48f,0xcc,0x5c572a]`、pad `a311ce09…`/`3f5c1646…`、RESULT PASS）。
- **P1-2/P1-3 陈旧数字**：全部改为 v6 值/口径；`270–400` 全部消除（v1 8–351/236、v5 131–417/279、v6 111–384/262）；`patches-m3d/README.md §11` 的 `15,098B`→16,124B、`ACTIVE_WINDOW=10`→20。
- **P2-4/P2-5/P2-6**：单流 2 filter 归属改正确（.63 STA）；IPv4 数字按 `acc_final` 重写；"最终 rules=0" → "无流空闲时 rules=0；有流量时自动装卸（审计时 24/24）"；归档 00/02/03-11/03-08 更新 v6 + 重同步；`raw/m3j_ipv4_ipv6.txt` 新增。
- **注意（实测发现）**：平板重连若落到 **2.4G（phy0-ap0，IP .183）**，8 流也只有 ~250 Mbps（2.4G 链路限制），且规则装到 phy0-ap0；测速前务必确认连 5G（`BSSID f0:11:22:33:44:68`、Link speed 2401Mbps）。

**v6 复测（`raw/acc_final.txt`）**：单流 IPv4 逐秒 111 342 259 289 287 271 288 313 324 384 348 291、curl 平均 **262**（0 规则）；8 流 IPv4 逐秒 214 789 858 935 953 1000 943 947 941 1008 936 958、curl 平均 **797**（9 filter、BND=9）；postcheck **41/41**。设备：daemon `20e69464…` 自启；空闲 rules=0/BND=0；IPv6 GUA/NAT ✓；/root 空；dmesg 2 行已知。

**残余未测/未解（如实）**：单流坍缩根因（门控规避）；IPv6 不 offload（64B FoE 结构限制；默认 IPv6 客户端只走 CPU）；UDP 不 offload；pref 48 耗尽/evict（单 STA 实测到 24/48）；路由模式守护；模块缺失降级；add 失败注入；跨 AP 漫游；>~10 条并发突发流只学到部分（tap 捕获率）。

### 23. M3k（2027-01-01 15:2x 首刷 / 16:1x 重建重刷 B 槽）：C 版守护 + UDP(QUIC) offload + 自愈/稳定性加固 + 性能复测

> **证据适用版本（务必先读）**：§23.2 性能表与 §23.3 的 soak/故障/重启测于 **M3k 首版**（15:2x 首刷，five `0x5cc8be`，daemon `5ce45a74…`，首版 rootfs 已被覆盖未留档）；随后独立审核（`audit_m3k_round1.md`）发现 P1/P2/P3 修复项 → **16:07–16:10 重建、16:1x 重刷终版**（daemon `5945c881…`，five `0x5cc9fa`）；终版在设备上补做了：postcheck 41/41、kill -9→respawn、stray pref 230→reconcile、重启×2、短 soak 6 轮（rss 恒 312kB、fail=0）、短复测（本地 -P4 925、8 流 curl 均 875、本地 -P1 341–433、UDP 800M→721/9.8%）——`raw/m3k_stability.txt §6`。终版未重跑 33 轮 soak 与完整 bench。

**一句话**：把 ucode 守护换成 **C 静态二进制** `x3-offloadd`（78,632B sha `5945c881…`，源码 `out/build/x3-offloadd.c` 24,018B），新增 **UDP/QUIC 单流 offload**、安装延迟 1s→≤0.2s、每 60s **对账自愈**（reconcile）、tc 直 exec（无 shell）与单调时钟；内核仍是 M3i Image（未改）。实测：本地单流 CPU 路径 260→404 Mbps（+55%）、本地 4 流 710→905（+27%）、互联网 8 流 751→869（+16%）；UDP 单流从 CPU 605/13% 丢包 → HW 675–747/3.6–6.6%；故障注入/重启循环/soak 全过（0 崩溃、0 泄漏、fail=0）。

**23.1 改了什么（v6 → M3k）**
- **C 守护**（`patches/rootfs/x3-offloadd.c`；/usr/sbin/x3-offloadd 78,632B `5945c881…`；init `/usr/sbin/x3-offloadd`，`STOP=10`，等进程退出最多 6s 再 sweep）：
  - AF_PACKET（SO_RCVBUFFORCE 8MB）+ `MSG_DONTWAIT` 批量 drain（每轮 ≤1024 帧）：捕获不再受 ucode 解释器限制（ucode 版 ~1–3k 帧/s；C 版 ≥ 线速）。
  - **tick 200ms**（原 1s；STA 刷新 10s、TTL/GC/重试仍按秒）：流达 256KB 后 **≤0.2s** 装规则（原 ≤1s）。
  - **UDP offload**：解析 proto 17；门控 `MIN_UDP=1`（UDP/QUIC 无 TCP 拥塞坍缩，单流即可卸载）；规则 `ip_proto udp`；TTL 60s 到期后若仍活跃（CPU 帧重现）自动重装；installed UDP 流在 `20s 活性窗`内继续计数（不触发 TCP 门控的 20s 重装循环）。
  - **TCP 门控不变**：只有同一 STA 有 ≥2 条「bulk 且 20s 内有 CPU 帧」的 TCP 流才卸载（单流互联网 TCP 被硬件接管仍坍缩 → 见 §22.3/§22.7；M3k 复测单流最小 88、峰值 582 后坍缩到 12–47）。
  - **对账自愈（reconcile，每 60s）**：`tc filter show` 与 `pref_owner` 对比——pref 200–247 里 handle 为本守护自有区间（0x100..0x12f）但不属于 `pref_owner` 的孤儿规则→删除（**历史 M3k 裸 pref 描述已过时**；现行 v6.6 从不删除外部 handle 规则，外部占用 pref 时跳过该 pref 换其它空闲 pref）；本守护的规则消失→释放槽位并允许马上重装。配合启动 sweep 与 SIGTERM/退出清理，规则不会泄漏。
  - 其余：`tc` 用 fork+execv（无 shell，注入面清零）；`clock_gettime(CLOCK_MONOTONIC)`；STA 表 hex 无关（直接 6 字节比较）；STA 离线/漫游/失败重试/evict/MAX_FLOWS 2048/短流 60s GC/日志 120s 均沿用 v6 语义；RSS ~324KB。
- **证据/文档**：`raw/m3k_bench.txt`（v6 vs C vs M3k 全量）、`raw/m3k_stability.txt`（故障/重启/soak）。

**23.2 性能复测（平板 5G 2401Mbps，BFSU 源；`raw/m3k_bench.txt`）**
| 项目 | v6（ucode） | M3k（C） | 变化 |
|---|---|---|---|
| 本地 iperf3 -R -P1（CPU 路径，门控不卸载） | 260 | **404** | **+55%** |
| 本地 iperf3 -R -P4（自动 offload） | 710 | **905** | **+27%** |
| 互联网 IPv4 8 流（curl -4，逐秒/均值） | 751（稳态 ~900–990） | **869**（稳态 945–1012） | **+16%** |
| 互联网 IPv4 4 流 | 771 | 797 | +3% |
| 互联网 IPv4 单流（门控，CPU 路径） | 341 | 297–389（噪声大；本地同口径 +55%） | 持平（服务器/RTT 限） |
| 互联网 IPv6 8 流（不 offload，走 CPU） | 816（本次基线行实为 IPv4，不作数） | 279（逐秒 162–441） | 历史 306–338；本次 IPv6 源/路径不稳（有两次 curl -6 失败 avg=0，见 `raw/m3k_bench.txt` 说明），不计入对比 |
| **UDP 单流（本地 下行）** | 无规则（CPU）：605 / 丢 13%（700M，早期实测未留 raw） | 手工 tc 规则 **675/3.7%**（700M）；C 守护 /tmp 运行 **747/6.6%**（800M）；刷入首版后 5G **721/9.8%**（800M） | **新能力（+12–20% 有效吞吐、丢包大降）**；另有一次 2.4G 回落运行 347/56% 已剔除 |
- 说明：互联网单流上限来自服务器/RTT（CPU 路径约 300–450；M3k 一次 297、逐秒 97–558；C1 另一次 389），与守护无关；本地单流（1ms RTT，门控 0 规则 → CPU 路径）直接体现守护开销——C 版把 ucode 每帧解析的 ~20–25% CPU 开销消除 → 260→404（+55%，各次 341–433）。
- 装规则延迟：ucode 1s tick → C 0.2s tick（8 流首次 add 的 `after` 字节 v6 约 0.26–0.6MB、C 版 0.37–2.4MB/条的实测见 `raw/m3k_stability_final` 前身日志；即"装得更早、量更足"）；捕获率：ucode 在 55 并发突发只学到 8 条（M3j §22.6 实验），C 版多流突发未专门测（单流/多流/soak 中未见漏学）。

**23.3 稳定性加固与实测（`raw/m3k_stability.txt`）**
- **kill -9**：procd 自动重启（新 pid），旧规则被新实例 setup sweep 清掉，`state flows=2 rules=0` 正常。
- **规则对账（自愈）**：外部手工塞一条 pref 230 规则 → ≤60s 内日志 `reconcile: removed stray pref=230`，`pref230=0`。
- **wifi reload**：AP 重建（2 个 iface 回来），守护不退出、STA 表自动刷新、继续对新流量装规则。
- **STA churn ×2**（wifi 关 12s 再开、重连 5G）：每次恢复 5G 2401Mbps；守护规则随 STA 离线自动删。
- **重启循环 ×3**：每次 115s 后：守护自启（pid 变化）、sha `5945c881…`、`rules=0`、`/root` 空；重启后 postcheck **41/41**。
- **soak（33 轮 × ~42s ≈ 22–23 分钟，混合 4/8/1 流 IPv4 + UDP 单流；首版）**：见 `raw/m3k_stability.txt §1`（守护 pid 2700 全程不变、进程状态 S、`fail=0`、无崩溃；flows 36→207 有界；结束时空闲 `rules=0`）。**终版**短 soak 6 轮：pid 2584、VmRSS 恒 312kB、`fail=0`（`raw/m3k_stability.txt §6`）。RSS：首版单点 VmRSS 324kB（后 328kB）/VmSize 508kB（soak 期间未采 RSS，只采了进程状态字段）。
- 设备最终：M3k 在 B 槽（`KernelB.bin 4,540,000` `71c9da29…` / pad `7df3dd00…`；`RootfsB.bin` `3a2c342d…` / pad `715edec1…`；`root.squashfs 6,081,018` `deca92d2…`；**five `[0x454560,0x6d5c,0x44d48f,0xcc,0x5cc9fa]`**）；postcheck 41/41；A 槽未动。

**23.5 第一轮独立审核与修复（`audit_m3k_round1.md`）**
- 审核（独立只读 subagent，逐行读 C 源码并对照 v6 语义）：**GO-with-fixes，无 P0、无内存安全缺陷**；发现并已在终版（`5945c881…`）修复：**P1-1** `iw station dump`/`tc filter show` 固定 16KB 截断（≈19 STA/AP、≈30 规则）→ 动态缓冲（≤256KB）+ 失败/截断按 AP 保留旧 STA；**P2-1** reconcile 截断导致误判 vanished → 输出触顶时跳过本轮对账；**P2-2/P2-3/P2-4** 单 AP dump 失败/空输出保旧表、AP 列表按 `type AP` 过滤（并修首实现漏收最后一个块 → 曾只识别 phy1-ap0）；**P3-1** UDP 最小帧 42B；**P3-2** stray 删除判 rc；**P3-3** delfail 200ms→退避（`exp=t+2`）；**P1-2** C 源/新 init/`build-m3k.log` 入仓库并重新发布单提交快照（`6268510`）。
- 终版复测：`aps=phy1-ap0,phy0-ap0` 双 AP 识别；本地 -P4 925、8 流 875（逐秒 ~1000–1040）；单流门控 0 规则；UDP 自动 `add … udp`（721/9.8%@800M）；kill -9→respawn（pid 4895）；stray 230→reconcile；重启×2（pid 2614/2584）；postcheck 41/41（`raw/m3k_stability.txt §6`）。

**23.4 仍未解/未测（如实）**
- **互联网单流 TCP 被 HW 接管仍坍缩**（M3k 复测：582→12–47 Mbps；根因未定位）→ 维持 TCP ≥2 流门控；**单流 TCP 上限仍是 CPU 路径（300–450）**。
- **IPv6 不 offload**（64B FoE 结构限制）：IPv6 8 流 ~280（CPU）。
- **UDP offload 只做了本地（LAN→WiFi）实测**；互联网 QUIC 端到端未测（公共 UDP 源不可靠）。UDP 单流 800M offered 仍有 6.6% 丢包（链路/WiFi 极限，非守护）。
- 路由模式守护、模块缺失降级、add 失败注入、跨 AP 漫游、>48 规则 evict：仍未专门实测（reconcile + sweep 兜底）。
- 互联网单流/4 流数字受源端波动影响 ±20–30%——表中为同会话同法对比。

### 24. M3l（2027-01-01 17:2x 刷入 B 槽）：按 9 项问题清单逐条收口 —— 开关/守卫/脚本/文档/预编译镜像

> M3l = M3k 运行时 + 守护 v3（single 守卫 / diag / 配置）+ `x3-ipv6`（IPv4 优先开关）+ `x3-wifi24`（2.4G 延迟启动）+ `/etc/x3-offloadd.conf` + 文档（CHANGELOG/TESTING/BACKUP/UPGRADE）+ 工具（回归/发布校验/构建）+ `release/M3l/` 预编译镜像。内核仍 M3i Image（未改）。产物：`KernelB.bin 4,540,000 f2f42224…` / pad `048e7809…`；`RootfsB.bin 6,085,546 d8b3e4e4…` / pad `9dfe03bb…`；**five `[0x454560,0x6d5c,0x44d48f,0xcc,0x5cd836]`**；postcheck 41/41；`x3-offloadd` v3 `9583cd7a…`（78,632B；源 `c67aca47…`）。详见 §24.9 值表/`raw/m3l_*`。

**24.1 P0-1 IPv6 完全不 offload —— 结论 + 开关（已做）**
- **根因（确认）**：EN7523 FoE 条目 64B；本 fork 的 IPv6 5T 条目布局 ~80B（2×16B 地址 + 端口 + 2×6B MAC + 控制），装不下 → 驱动/硬件都不做 IPv6 5T 绑定；`nft flowtable` 只对 *路由* 流生效（桥接流不进 forward 链，`CONFIG_NF_CONNTRACK_BRIDGE` 未设）→ **AP 桥接的 IPv6 只能走 CPU**。实测 CPU 路径：IPv6 8 流 279–440（各次均值 279/361/380）、单流 ~130；IPv4 多流 870–1000。
- **开关（新）**：`x3-ipv6 on|prefer4|status`（默认 on）。`prefer4` = nft `bridge` forward 丢弃 **RA / RS / DHCPv6(546/547)** → 客户端（**重连 Wi-Fi 后**）不再获得 IPv6 → 走 IPv4 → 900 生效；`on` 恢复 IPv6。X3 自身 IPv6 不受影响；已获得的 IPv6 要等客户端重连或 RA 生命周期到期（≤30 分钟）。实测：`raw/m3l_ipv6_wifi24.txt`（prefer4→curl -6 000/默认 IPv4；on→curl -6 200/默认 IPv6）。
- **文档**：README/INDEX/`x3-offloadd.conf`/`x3-ipv6` 帮助与 §22/§23 均注明「IPv6 不 offload；要 900 用 IPv4（`curl -4`/App 走 IPv4）或 `x3-ipv6 prefer4`」。
- **未做（如实）**：IPv6 硬件 offload（需 RE 7523 的 IPv6/3T 条目布局与哈希；64B 限制下 5T 无解、3T 可行性未知）；CPU 路径未做进一步优化（无 br_netfilter/nft 开销，瓶颈在 mt76 TX/eth RX 软中断）。

**24.2 P0-2 单流互联网 TCP 坍缩 —— 诊断开关 + 安全单流 offload（已做，根因未定位）**
- **诊断**：`/etc/x3-offloadd.conf` 的 `diag=1`（或 `x3-offloadd --diag`）每秒打印各 STA 的 tx 速率（`diag: sta=… tx_rate=N Mbps`）；`single=1`（或 `--single`）让单流也上硬件并启用**坍缩守卫**。
- **守卫**：每秒用 `iw dev <ap> station dump` 的 `tx bytes` 算该 STA 实际下行速率；若「1 条 installed TCP 流」的峰值 ≥280 Mbps 后掉到 <120 → 判坍缩：删规则回退 CPU + 该流冷却 300s（不立即重试）。
- **实测**（`raw/m3l_bench.txt`；测试时临时把 `/etc/x3-offloadd.conf` 改成 `single=1` 并 `restart`，测完已恢复 `single=0` 再测 UDP/56 流/bench）：`single=1`：add → 峰值 566 → `collapse: 114.247.63.126->192.168.1.143 rate dropped to 0 Mbps (peak 566) -> fallback to CPU` → `del pref=200 (collapse fallback)`；curl 均 **385 Mbps**（另一次 274–342）。默认 `single=0`（单流 CPU 297–341），因单流 HW 无稳定正收益（坍缩 ~2s 内回退）。
- **根因线索（新）**：坍缩只在 *大 in-flight*（RTT×窗口 ~3–4MB）的单流出现；本地单流（in-flight ~0.1MB）稳定 900+；2 流/8 流（每流 1–2MB）稳定。→ 与「突发/队列/PPE-WED 队列深度」或「单条 TCP 流的丢包-回退」相关，未进一步定位。规避：默认门控（≥2 流）+ 守卫。

**24.3 P1-3 UDP/QUIC 丢包 —— 丢包曲线（已测，仍为链路性质）**
- `raw/m3l_tests.txt`：HW 单 UDP 流：400M→383/4.3%、500→479/4.1%、600→547/8.8%、700→631/10%、800→703/12%；无规则 CPU 700M→605/13%。→ HW 显著降低 CPU 侧丢弃；剩余丢包来自**无节制的 UDP 突发在 WiFi/光猫侧溢出**（TCP 8 流 1000Mbps 无丢包）。默认 `MIN_UDP=1`；UDP 规则每 60s TTL 重装。
- 未做：UDP pacing/AQM（HW 转发绕过 qdisc）；如需零丢包请用 TCP（或把 UDP 速率降到 ≤400M）。

**24.4 P1-4 上行 —— 无需 offload（已确认）**
- 上行 = 客户端→AP（mt76 RX → CPU → eth0 TX）：**不受 PPE offload 影响**，CPU 路径实测局域网 **933–941**（历史）/ 本次 406（波动；retr 133）；公网 **174–182**（≈200M 套餐上限）。→ 上行非瓶颈，不做 offload；文档已注明「offload 只优化下行」。

**24.5 P1-5 AP 桥接 / 路由模式 —— 适用拓扑（已确认+文档）**
- 驱动 `airoha_ppe_setup_tc_block` 只接受 `FLOW_BLOCK_BINDER_TYPE_CLSACT_INGRESS`（tc ingress 块）；nft flowtable 的硬件 offload 也走同 binder，但 flowtable 只匹配**路由转发**（`fw4 flowtable ft` 的 devices 不含 eth0，`CONFIG_NF_CONNTRACK_BRIDGE` 未设）→ **桥接流量永远走不到 nft flowtable**。
- **适用拓扑：AP 桥接**（默认）→ `x3-offloadd` 的 tc-flower 规则自动 offload（已实测）。**路由模式**（`x3-mode router`）→ 自动 offload 不生效（nft flowtable 硬件 offload 在本 fork 未走通），流量走 CPU（~400–500）；文档注明；路由模式属备用拓扑（5 分钟自动回退）。【M5 追加 §27 更正：该结论已过时——路由模式 NAT 流在 M5 上由 fw4 nft flowtable `flags offload` 自动卸载（`[HW_OFFLOAD]` + `BND IPv4 5T` NAT 条目，单流 930/4 流 940 Mbps），不再走 CPU；本节为 M3l 当时记录】
- 未做：路由模式下的 offload 实现（需 nft flowtable 硬件 offload 打通或守护支持 NAT 映射）。

**24.6 P1-6 pref 48 耗尽/evict —— 压力测试（已做）**
- 56 并发流（`raw/m3l_tests.txt §D`）：`tc_rules=48`（pref 满）、`BND=47–48`、日志出现 `del pref=N (evict) …` 多次（evict 生效）；并发结束后 `rules=0 / BND=0`、无 fail、无泄漏。evict 策略：无空闲 pref 时淘汰最久未活动（quiet≥10s）的 installed 流；失败重试/冷却。高并发下 ~每 10s 轮转一次（自愈），非「全部保留」。

**24.7 P2-7 2.4G 重连掉速 —— 原因 + 延迟启动（已做）**
- 原因：2.4G（radio0，HE40/573Mbps 链路）实测只 ~250–300；客户端开机/重连时若两条 SSID 都在，常选到 2.4G。**2.4G 是预期速率**（协议上限）。
- **优化**：`/etc/init.d/x3-wifi24`（S10，默认开）：开机先只起 5G（`aps=phy1-ap0`，见启动日志），**90s 后**再起 2.4G（`x3-wifi24: 2.4G radio0 up after 90s delay`）；客户端先连 5G 后不主动回 2.4G。延迟秒数 `/etc/x3-wifi24.delay`（0=关闭）。实测 `raw/m3l_ipv6_wifi24.txt`。

**24.8 P2-8 使用门槛 / P2-9 维护风险 —— 交付（已做）**
- **预编译镜像**：`release/M3l/`（`KernelB.pad`、`RootfsB.pad`、`flag-A.bin`、`flag-B.bin`、`SHA256SUMS.txt`、`README.md`：只含升级封装 + GPL 内核/rootfs；不含原厂 rootfs/内核代码；WiFi 校准来自本机原厂 4K（`/fhdata/wlan/…`），如需用自己机器的校准见 `docs/BACKUP.md`）。
- **构建**：`scripts/build-image.sh`（mksquashfs4 + `x3_image_pack.py` + `x3_verify_out.py` 一条龙；内核 Image 构建见 `docs/UPGRADE.md`）。
- **校验**：`tools/x3_verify_release.py`（重算 out/ + out/build/ + release/ 的 SHA256SUMS、`five`、大小、与 pack.log 一致）。
- **回归**：`tools/x3_regression.sh`（状态/日志/规则/内存 + 本地 & 互联网吞吐 + UDP 曲线 + 单流门控 + 重启后检查；见 `docs/TESTING.md` 清单）。
- **备份**：`docs/BACKUP.md`（mtd0–11 备份/恢复、回滚路径、mtd7/mtd10 模板、WiFi 校准来源与替换、A 槽保留）。
- **维护**：`CHANGELOG.md`（M3a→M3l 逐版变更）、`docs/TESTING.md`（回归清单）、`docs/UPGRADE.md`（OpenWrt 升级/rebase 要点：PPE 补丁 8 个文件、DTS、rootfs 附加文件、不要覆盖 `en7523-sr3101fa.dts` 的 PPE/ethtype/表位补丁、`CONFIG_*` 清单）。

**24.9 M3l 产物与验证**
- `out/`：`KernelB.bin 4,540,000` `f2f42224…` / pad `048e7809…`；`RootfsB.bin 6,085,546` `d8b3e4e4…` / pad `9dfe03bb…`；`root.squashfs 6,084,662 b33fcfaa…`（1307 项）；five `[0x454560,0x6d5c,0x44d48f,0xcc,0x5cd836]`；`build/x3-offloadd` `9583cd7a…`、`x3-offloadd.c` `c67aca47…`、`x3-ipv6`、`x3-wifi24`、`x3-offloadd.conf`、`x3-offloadd.init`、`build-m3l.log`；postcheck **41/41**（`raw/m3l_postcheck.txt`）。
- 未解/未测：IPv6 硬件 offload；单流 TCP 坍缩根因；UDP 丢包（链路性质）；路由模式 offload；UDP 互联网 QUIC 端到端；>48 并发流时非 offload 部分的表现（CPU 路径）；2.4G 延迟启动对 2.4G-only 设备的影响（90s 后连上）。

**24.10 第一轮独立审核（M3l 首版）→ 修复 → 终版重建重刷（18:1x）**
- 审核：`audit_m3l_round1.md`（代码/运行时，GO-with-fixes：1 P0 + 1 P1 功能 + 1 P1 工具 + 6 P2 + 8 P3）、`audit_m3l_round2.md`（文档/归档/发布/仓库，GO-with-fixes：同 P0 + 归档/仓库不同步 + 00 导航 3 处错 + 门禁未 0 命中 + 数字归属若干）。
- **P0**：`release/M3l/` 是从旧 `out/`（M3k）拷的 pad → 已从 `out/` 重新生成（`release/M3l/*.pad` 与 `out/*.pad` 同 sha）；`x3_verify_release.py` 增加 **release↔out 交叉断言** + `RootfsB.bin` 尺寸（6,085,546）→ 现在能抓错版（`OK - 0 issues` 且旧版会 FAIL）。
- **代码修复（守护 v4，`9583cd7a…`/源 `c67aca47…` 29,594B）**：① `diag=1` 在 `single=0` 时也采样打印（`rate_check` 门控改 `if (!single_guard && !diag) return;`；实测 `diag: sta=02:aa:… tx_rate=280/97 Mbps` 共 14 行）② 守卫区分「流结束」与「坍缩」：`mbps<=0` → 仅清 `rate_peak`（不记 collapse/不冷却）；`0<mbps<120 且 peak≥280` → 坍缩回退；实测终版 `collapse: 59.80.56.31->192.168.1.143 rate dropped to 1 Mbps (peak 850) -> fallback to CPU` + `del pref=200 (collapse fallback)`，curl 均 426 Mbps（per-sec 190 758 778 830 797 869 813 388 361 …）③ `refresh_sta` 不再重置 `rx_ts`（每 10s 不再丢一个采样）④ **`type AP` 过滤真生效**（原 `strncmp(...,"		type ",8)` 长度 8 vs 字面量 7 → 恒不匹配；改 `strstr(line,"type ")`；修后 `start … aps=phy1-ap0`（开机仅 5G）→ +90s `aps=phy1-ap0,phy0-ap0`）⑤ `conf` 键/值去尾空格 ⑥ 注释/头注 v4。
- **脚本修复**：`x3-wifi24` 记 pid、`stop` 杀后台 sleep；`x3-ipv6` 成功应用后才写 mode、`on` 失败报错；`build-image.sh` `set -eo pipefail`；`x3_regression.sh` 启动日志判据容错（start 行被 logread 环缓冲冲掉时以「pid 存活 + state fail=0」通过）且不再内置平板序列号（`ADB` 必填/环境变量）。
- **仓库脱敏**：`TABLET-SERIAL`（平板序列号）→ `<serial>`、`<vol1>`/`<workspace>` → `<workspace>`（`scripts/regression/experiments/docs` 共 12 处）；门禁 0 命中。
- **文档**：00 导航顶部改 M3l（原顶部是 M3i/M3h 历史块）、postcheck five 改 `0x5cd836`、2.4G 时间线（5G ~60–115s / 2.4G +90s ≈120s）、"上一版 = M3k"；`RootfsB.bin` 统一 `6,085,546`；§24 数字标注版本归属（279/130/605-13%/174-180/400-500 均为历史或未复测；M3l IPv6 8 流 361、逐秒 217–468 均 ~386；上行本次 182）；§24.6 改「突发结束瞬时 48/48；空闲后 rules=0/BND=0（`raw/m3l_tests.txt` IDLE-VERIFY）」；`m3l_ipv6_wifi24.txt` 标注为摘要（开机 logread 已回卷，dmesg 佐证 phy1-ap0 59.97s / phy0-ap0 123.41s）；KernelB 哈希每次重打包变（FIT 头时间戳）而 `build/Image` `ad0e5264` 不变 = 内核未改；EEPROM 口径（`dmesg: eeprom load fail, use default bin`，4K 原厂校准在 rootfs 但驱动回退默认；历史已知）；CHANGELOG UDP 曲线措辞（600M 8.8%→800M 12%）；`flash_exec_log` §14–§16/§21 标题历史化；TESTING 修正 `min_tcp=1`（仅放宽门控、无守卫）vs `single=1`（守卫）与 VmRSS ≤400kB。
- **终版复测（18:1x–18:2x，`raw/m3l_m3m_tests.txt`）**：postcheck **41/41**（five `0x5cd836`）；4 流 offload `rules=4 bnd=4`；`diag=1`+`single=0` 14 行 diag；`single=1` 坍缩→回退（见上）；配置已恢复 `min_tcp=2 single=0 diag=0`；`/etc/x3-offloadd.conf 5a01d33e`、x3-ipv6 `1b9bf58a`、x3-wifi24 `a9ff9c0e`；空闲 `rules=0/BND=0`。
- **终版产物**：`KernelB.bin 4,540,000 f2f42224…` / pad `048e7809…`；`RootfsB.bin 6,085,546 d8b3e4e4…` / pad `9dfe03bb…`；`root.squashfs 6,084,662 b33fcfaa…`；`x3-offloadd 9583cd7a…`（78,632B）/ `x3-offloadd.c c67aca47…`（29,594B）；**five `[0x454560,0x6d5c,0x44d48f,0xcc,0x5cd836]`**。

---

## 25. M4（2027-01-01 15:1x 首刷 / 2027-01-02 01:0x 审核修复终版）：IPv6 硬件 offload 突破 + keepalive 副本丢弃 + RA 竞争修复

> 版本：**M4**（= M3l + 内核 `m4-kernel.patch`（IPv6_5T offload + keepalive 副本丢弃）+ `x3-offloadd` v5（IPv6 学习/装规则）+ `x3-ipv6 bridge-ra`）。**§25.3–25.7 的测试数据来自 15:1x 首刷构建（§25.2 代码/补丁参数为首轮终版后最新值）；§25.9 为首刷产物与限制；审核修复与终版见 §25.10（第二轮修复）与 §25.11（最终复核修复构建，five `0x5ce232`）**。
> five = `0x456f04,0x6d5c,0x44fe32,0xcc,0x5ce232`；`postcheck` **41/41**。上机日志 `flash_exec_log.md §18`；原始数据 `raw/m4_breakthrough.txt`。
> 本轮把长期两个 P0 限制中的 **IPv6 不 offload** 彻底突破，并修复 IPv6 客户端不稳定（RA 竞争）；单流 IPv4 高 BDP 坍缩仍未根治（门控兜底，见 §25.9）。

### 25.1 IPv6_5T 64B 布局与哈希（根因）
- **fork 原布局错误**：`airoha_eth.h` 的 `en7523` IPv6 子结构（`data@+0x34`、`ib2@+0x38`、`l2/src_mac` 在 64B 槽外）按 80B 语义设计；写 64B 槽时 `data/ib2` 落错位、`dmac` 写到槽外被 commit 丢弃 → 硬件始终无法命中/绑定 IPv6 流（此前结论「64B FoE 装不下 IPv6」是错的）。
- **正确布局** = 驱动现成的默认紧凑 `ipv6` 成员（`struct airoha_foe_ipv6`）：`+0x00` ib1；`+0x04..0x13` src_ip[4]；`+0x14..0x23` dst_ip[4]；`+0x24` `ports=(sport<<16)|dport`；`+0x28` data；`+0x2c` ib2；`+0x30..0x3f` l2（`mac_info_common`：vlan1@0x30、etype@0x32、dest_mac_hi@0x34、vlan2@0x38、dest_mac_lo@0x3a、`src_mac_hi@0x3c`）。`src_mac_hi` = `SMAC_ID(20:16)|PPPOE_ID(15:0)`（不是完整 MAC）。
- **哈希**（vendor `FoeHashFun` type 0；与 IPv4 同族）：`r8 = 0x34567812 ^ XOR(w[1..9])`（IPv6 9 个键字 = src[4]+dst[4]+ports）；`fold7` 与 IPv4 相同；`V = 4*fold7(r8)`（512 槽 SRAM，桶 `[V..V+3]`）；桶内选「同键槽 > 第一个 INVALID(st=0) > 第一个 UNBIND(st=1)」，**满桶不覆盖 BIND**；IPv4/IPv6 共桶、按 ptype（bits27:25）区分。原厂 dump 复算：**109/109 单播 + 18/18 组播命中**；实测流（`2001:db8:…::d2f:8099→tablet:40001`）绑定槽 `0x1a4`，与计算 `V=0x1a4` 一致。

### 25.2 驱动改动（`m4-kernel.patch` 终版 45,826B，4 文件 591+/149-；`Image 310b71b7…` 14,778,880B）
1. `airoha_eth.h`：删除 `en7523` union 成员与宏分支；宏统一到默认 `ipv6` 成员；新增 `static_assert` 钉住 `data@0x28 ib2@0x2c l2@0x30 src_ip@0x04 dest_ip@0x14 ports@0x24 src_mac_hi@0x3c` 及 entry 大小。
2. `airoha_ppe.c`：`prepare`/`commit_subflow_entry` IPv6 SMAC 改用 `SMAC_ID`（7523+IPv6 用参数 `x3_ipv6_smac_id` 默认 `0x10`；非 7523 保持 `0xf`）；`airoha_ppe_7523_foe_bind` 泛化为 IPv4_HNAPT（3 字）/IPv6_ROUTE_5T（9 字）并受 `x3_ipv6_offload`（默认 1）门控；`find_bound_flow`/`insert_entry` 放行 `IPv6_ROUTE_5T`；TTL 位清 0、BIND 置位、commit 后入 `foe_flow[pick]`。
3. `airoha_eth.c`：**keepalive 副本丢弃**——EN7523 现代 RX 路径对 reason `0x13/0x14/0x15`（原厂 `PpeRxHandler` 返回 1 = 丢弃）直接 `dev_kfree_skb` 并计数，不再把 PPE 已转发的原包副本再注入协议栈（参数 `x3_drop_ka` 默认 1；`dev_dbg` 不刷屏）。此前 7523 只在 V1 路径丢 `0x15`，带 `KEEPALIVE=3`（DUP_CPU）时会双路重复投递。
4. `airoha_ppe_debugfs.c`：`entries/raw` 对 IPv6 的显示适配（不再按 80B 读 64B 槽）。

### 25.3 本地 IPv6 A/B（主机 2001:db8:…::d2f:8099 → 平板 `:40001`，2GB，单流）
| 场景 | 逐秒 Mbps | 平均 |
|---|---|---|
| 无规则（CPU） | 426 521 469 487 366 470 443 493 512 441 479 | **407** |
| 手工 IPv6 `protocol ipv6` tc 规则（in_hw=1） | 860 1041 1042 1025 1008 1025 998 978 1027 1015 1034 / 再测 1018 1040 1016 1029 980 1036 1032 1023 1020 1038 1020 | **913 / 919** |
- 绑定：`ppe/flows` `hash=01a4 BND IPv6 5T … ib1=2a000157 ib2=00000261 data=007f3800`；`entries` `001a4 FIN IPv6 5T eth=02:02:eb:4b:5d:03->02:aa:bb:cc:dd:ee`（SMAC_ID=0x10）。
- 守护自动 IPv6（2 并行流，`add pref=… v6 tcp`）：逐秒 542 790 819 798 886 881 944 889 965 889 714 776（~880–960），`rule` 数 16、`BND IPv6` 多条。

### 25.4 公网 IPv6 A/B（USTC IPv6 源，**M4 首刷（15:1x）**；`raw/m4_breakthrough.txt §3`；终版复测见 §25.10/§25.11）
| 并发 | HW（daemon offload） | CPU（`x3_ipv6_offload=0`+清规则） |
|---|---|---|
| 4 流 | 292 865 933 961 1008 950 992 932 1000 989 → 逐秒均值 **892**（去首样本稳态均 ~959） | 353 671 775 784 676 758 875 793 786 808 → 逐秒均值 **728**（去首样本稳态均 ~770） |
| 8 流 | 298 919 989 1004 1040 1034 1025 1014 1019 1013 → 逐秒均值 **936**（去首样本稳态均 ~1006） | 270 666 671 747 815 854 851 834 699 846 → 逐秒均值 **725**（去首样本稳态均 ~776） |

（口径：表中“逐秒均值”= 所给 10 个 wlan0 rx 逐秒样本的算术均值；“去首样本稳态均”= 去掉首个慢启动样本后 9 个样本的均值。早期版本曾把 8 流 HW 误记为 992、4 流 CPU 误记为 741，已按上列原始样本更正为 936 / 728；与 M3l 的 curl 整体均值口径不同，不混用。）
- 对照历史（2026-12）：IPv6 仅 306–338 Mbps（CPU 路径）；本轮公网 IPv6 8 流稳态 **~1010 Mbps**（相对本次 CPU 逐秒均值 725 为 **+29%**），4 流 ~970–1000。
- IPv6 单流（USTC，`min_tcp=1` 放行）HW 逐秒稳定 531–727（~700），**未见 IPv4 那种坍缩**；IPv4 单流 USTC：CPU 293–315 → HW 458–480。

### 25.5 IPv4 / 其它回归（M4 clean boot）
- bench：IPv4 8 流 `545 1000 978 1013 1020 999 1021 1015 1017 1025 1008 1005` → 均 **888**（稳态 ~1005–1025）；IPv4 4 流 `69 662 902 935 938 925 938 901 857 882 928 913` → 均 **748**。
- 本地 iperf3 -R：-P1（CPU/门控）**380**；-P4（daemon offload）**894**。
- `x3_ipv6_offload=0` 可一键关 IPv6 绑定（A/B 与排障用）；IPv4 行为不变。

### 25.6 RA 竞争（IPv6 客户端不稳定的根因）→ 修复
- **根因**：X3 的 odhcpd 在 AP 桥接模式仍在发 RA（`dhcp.lan.ra=server`、`ra_flags=managed-config/other-config` + ULA `fd00:db8:1::/60`），客户端（平板）默认路由指向 **X3 的 link-local** 而非上游光猫 `fe80::1`；而 AP 桥接下 X3 不转发 IPv6 → IPv6 断/抖动/偶发可用。修复前实测平板 `ping6 2001:db8:8::1` 100% 丢包。
- **修复**：`/usr/sbin/x3-ipv6` 增加 `ensure_bridge_ra()` + `bridge-ra` 子命令；AP 模式（无 `network.wan`）下把 `dhcp.lan.ra/dhcpv6` 置 `disabled` 并重启 odhcpd；`/etc/init.d/x3-ipv6`（S95）开机调用 `bridge-ra`；`x3-ipv6 on|prefer4` 也会调用；rootfs `/etc/config/dhcp` 默认 `disabled`。旧 overlay 的 `/etc/config/dhcp` 会被开机脚本纠正。
- **验证**：修复后平板 `ip -6 route get 2001:db8:8::1` → `via fe80::1 dev wlan0`（上游直通）；`curl -6` 200；USTC IPv6 下载 33.8 MB/s（271 Mbps）；`x3-ipv6 status` = `mode=on rules=0`；重启×2 后 `ra=disabled` 保持。

### 25.7 稳定性/故障（M4）
- 重启×2：每次 `daemon=1`（sha `e823b767`）、`ra=disabled`、`mode=on`、`rules=0`、`/root` 空、`min_tcp=2 single=0 diag=0`。
- `kill -9` 守护 → procd 9s 内拉起（新 pid 4115，sha 不变）；手工注入 stray `pref=230` → 65s 内 `reconcile: removed stray pref=230`；`wifi reload` → 2 个 AP 恢复、守护继续装规则。
- 混合压力（其它客户端背景 IPv4/IPv6 流量 + 本机 offload）：`fail=0`，RSS 420–432 kB 稳定；空闲 `rules=14 bnd=14`（其它 STA 的持续流）。
- **注**：本项 F3/F4 期间平板 USB/adb 掉线（STA 仍关联），故平板侧的 M4 逐项复测（UDP offload、IPv6 单流门控、`single` 守卫、STA 掉线清理）沿用 M3l/M4 实测数据或见 `§25.10` 补测；daemon 逻辑对 IPv4/IPv6 共用同一套门控/守卫代码。

### 25.8 独立审核（M4）
- 代码审核：`audit_m4_kernel.md`（内核 IPv6/keepalive 补丁）、`audit_m4_daemon.md`（守护 v5 + 脚本）；文档/归档/仓库审核见后续 `audit_m4_docs.md`/`audit_m4_round1.md`（若分轮）。
- 发现与修复记录：见 `audit_m4_*.md` 及其修复清单（章节号/文件行号以报告为准）；修复后重建重刷与复审记录在 `§25.10`（若本轮有重建）。

### 25.9 M4 首刷（15:1x）产物与限制（历史值；终版产物/数值见 §25.11）
- `out/`（首刷 15:1x）：`KernelB.bin 4,544,428 70c96b3e…` / pad `5b554744…`；`RootfsB.bin 6,086,342 bf0052f4…` / pad `dcc8aca7…`；`build/root.squashfs 6,085,458 31e153c1…`（945 文件）；`build/Image a10179ee…`（14,778,880B）；`build/m4-kernel.patch`（32,143B，4 文件 398+/103-）；`build/x3-offloadd 2bb1a62d…`（82,728B，v5）/`x3-offloadd.c ad80a3ed…`（31,885B）/`x3-ipv6 e4a6c939…`/`x3-ipv6.init ec56f446…`/`x3-offloadd.conf 760cf5ea…`/`x3-offloadd.init 8b118f9f…`；`five [0x4556ac,0x6d5c,0x44e5da,0xcc,0x5cdb52]`。

- `release/M4/`（`KernelB.pad`/`RootfsB.pad`/`flag-A/B`/`SHA256SUMS.txt`/`README.md`）；`x3_verify_release.py` 更新 five/大小并交叉断言 **OK - 0 issues**。
- **未解/限制**：① 单流 IPv4 TCP 在**高 BDP 公网（BFSU，RTT 40–70ms）** 被 5T 硬件接管后仍会速率坍缩（峰值 500–850 → <50–150；守卫可 2s 内回退 CPU；`single=0` 默认门控，单流走 CPU ~300–450）；已排除：keepalive 副本（已丢弃无改善）、出口字段 PORT_AG/ACTDP/SHAPER（A/B 无变化）、CPU 回流（`tc Sent=0`）、WiFi 发送失败（`tx failed` 几乎不增）、上游（主机直连单流 750–780 稳定）；**头号嫌疑=高 BDP 突发在 WED/WiFi TX 环（2048）或 BA 窗口的溢出丢包**（详见 `raw/m4_breakthrough.txt` 与 `reports/wed_tx_analysis.md` 后续补记）。② UDP 高 offered 丢包、路由模式 offload、2.4G 上限为链路/结构性质（同 §24.9）。③ IPv6 单流互联网 USTC ~700 未坍缩，但 BFSU 源未单独测（其 IPv6 仅 30Mbps）。
- 兼容性：IPv6 offload 需内核 `x3_ipv6_offload=1`（默认）；如遇异常可 `echo 0 > /sys/module/airoha_eth/parameters/x3_ipv6_offload` 并重启守护/清规则回退 CPU。

### 25.10 第一轮独立审核（M4 首刷）→ 修复 → 第二轮构建 #1–#3（01:0x）与复测

**审核报告**：`audit_m4_kernel.md`（GO-with-fixes：P0 0 / P1 0 / P2 4 / P3 8 / P4 6）、`audit_m4_daemon.md`（GO-with-fixes：P0 0 / P1 0 / P2 5 / P3 6 / P4 10）。两份报告均给出逐条 file:line 与修复建议；本节记录整改与复测（原始证据 `raw/m4_fix_verify.txt`）。

**内核（`m4-kernel.patch` 终版 45,339B / 1,155 行；4 文件 581+/147-；`Image 2e3d197d…`）**
- P2-1 组播哈希：`airoha_ppe_7523_foe_bind` 补 `V ^= 0xc0`（IPv6 dst 首字节 0xff / IPv4 dst 224.0.0.0/4）——与 stock 109/127+18/18、221/233+12/12 全量一致（现为纯防御：候选过滤仍拒组播）。
- P2-2 同键比较：改为比较 packet_type+UDP 位+PPPOE+VPM+VLAN_LAYER+3/9 字 key（TCP/UDP 同元组或不同 VLAN 不再互覆盖）。
- P2-3 keepalive 时间戳：丢弃副本前先 `airoha_ppe_7523_keepalive_refresh()`（按 tuple 找已绑定流，置 KEEPALIVE 位并用当前 FE 时间戳重 commit）；bind 时置 `BIND_KEEPALIVE`（对齐 stock）。实测 76s 长流 entries 始终 BND、ts 0x0d8→0x11b 刷新（§25.10 复测）。
- P2-4 7523 L2 bridge：`flow_offload_replace` 对 `PPE_PKT_TYPE_BRIDGE` 返回 `-EOPNOTSUPP`；删掉 insert_entry 里未表征的 7523 L2 回退分支；`commit_subflow_entry` 改为 commit 成功后才挂 subflow、失败返回错误并由调用方记录/处理。
- P3：`x3_ka_dropped` 改 `atomic_long_t` 并在 `ppe/regs` 暴露；drop 计 `done++` 且不虚增 netdev rx_dropped（注释说明）；`MODULE_PARM_DESC`+范围（`x3_ipv6_offload=0` 同时拒绝 IPv6 规则与 IPv6 LRO；`x3_ipv6_smac_id` 仅 0..15/0x10，其它值回落 0x10；`READ_ONCE` 读取）；debugfs 7523 IPv6 打印 `smac_id=X pppoe=Y`（不再显示假 MAC）；`flush_sram` 按 `PPE_ENTRY_SIZE_SOC` 步长清零；7523 不再用 RX 影子槽的 BIND 状态提前返回；`find_bound_flow` 0x200 扫描假设注释；0x13/0x14 命名常量；keepalive 丢弃仅 7523 的说明。
- P4：删过期注释/多余空行；`sw_to_hw_idx` 未用参数；`commit_subflow_entry` 死分支清理；头文件 layout 注释与 endian 说明；`offsetof` 补 `l2.etype/dest_mac_hi/vlan2/dest_mac_lo` 与 l2 结束 0x40 断言；PV 参数文档。

**守护 v5（终版 `cf5a62c2…` 82,732B / 源 `542c87f0…` 37,075B；0 warning）与脚本**
- P2-1 时间溢出：`now_ms()` 改 `int64_t`、`now_s()` 直接取 `ts.tv_sec`、`last_tick_ms` 64 位 → 不再在 uptime 24.85 天回跳 49.7 天。
- P2-2 流表填满：非 bulk 候选驻留 `SHORT_GC` 60→5s；满表时 `flow_evict_one()` 淘汰最旧未安装流（优先非 bulk），仅当无可淘汰时才丢弃并计 `n_full`（state 日志 `full=… evict=…`）。
- P2-3 永久拉黑：去掉 `dead` 永久标记；3 次失败后 `next_try=t+300` 并清零 tries（`add backoff … retry in 300s`），故障恢复后可重新卸载。
- P2-4 守卫采样：`refresh_sta` 不再写 `rx_bytes/rx_ts`（采样只由 rate_check 一处更新）；`rate_check` 用 `dt>0` 的真实增量、计数器回退记 -1（跳过）；判定 `mbps<120`（含 0；正常结束最多多删一次规则并冷却）且峰值≥280 才回退；`collapse` 日志用 `flow_ips_disp`（IPv6 带方括号）。
- P2-5 init 停止：删除自定义 `stop_service`（不再 `ps|grep` 自匹配睡 6s、不再手工 SIGTERM 触发 procd 停机中重生），`start_service` 增加 `term_timeout 10`；`clsact` 由守护建立并记录归属（仅自己建的才删）；SIGTERM 时守护自行清理规则/pref/（自有）clsact。实测 restart 0s、单实例、规则清干净。
- P3：IPv4/IPv6 长度校验（`tot_len/plen` 必须容纳 L4 且不超过捕获帧长；`iplen` 用 u32 防回绕；IPv6 jumbogram 不卸载；`nh==44` Fragment 一律跳过（与 tc-flower 端口语义一致）；`rx == prev` 不再当有效低速样本；`flow_hash/key` 加入 dmac。
- P4：`run_tc` stderr 循环读尽（不再截断/触发 SIGPIPE 改 rc）；子进程关闭 `/dev/null` fd；`SIGPIPE` 忽略；AP 名白名单字符；`MAX_STA` 64→256；UDP 也要求 `active`；pref 不足设 `next_try`；配置 `single/diag` 仅 >0；mode 文件原子写、读空/非法按 on；`ensure_bridge_ra` 只处理 server/unset、不动 relay、幂等查 ra+dhcpv6 两项、检查 uci 返回码、odhcpd 未运行时只 commit 不 restart（S34 由 S35 读取新配置）；`bridge-ra` 新增独立 init `/etc/init.d/x3-bridge-ra`（S34，早于 S35odhcpd）；`x3-mode router` 显式置 `ra/dhcpv6=server`，`ap` 兜底置 disabled；x3-ipv6/守护注释更新。
- **新发现 P1（验证中发现，非审核报告）**：`/etc/init.d/x3-ipv6` 与 `/etc/init.d/x3-bridge-ra` 原写 `USE_PROCD=0`，而 OpenWrt `rc.common` 用 `[ -n "$USE_PROCD" ]` 判定（字符串 "0" 仍为真）→ `start()` 被 procd 包装覆盖、**开机根本不执行**：`x3-ipv6 prefer4` 不跨重启生效、S34 bridge-ra 不跑（旧 overlay 的 ra=server 不会被纠正）。已改为不设 `USE_PROCD`（普通 init 脚本）；`x3-offloadd` 保持 `USE_PROCD=1`。实测：prefer4 重启后 rules=4/mode=prefer4，`x3-ipv6 on` 恢复；旧 overlay（预先 `uci set ra=server`）重启后 S34 在 S35 前改为 disabled → 开机 `ra=disabled`、平板默认路由 `via fe80::1`。

**构建/刷写时间线（B 槽；A 槽原厂保留）**
| 构建 | 时间 | five | 说明 |
|---|---|---|---|
| M4 首刷 | 15:1x | `0x4556ac,0x6d5c,0x44e5da,0xcc,0x5cdb52` | IPv6 offload + KA 丢弃 + RA 修复（§25.1–25.9 数据） |
| 修复 #1 | 00:32 | `0x45797c,0x6d5c,0x4508ab,0xcc,0x5ce196` | 审核修复（内核+守护+脚本+S34） |
| 修复 #2 | 00:40 | `0x45797c,0x6d5c,0x4508ab,0xcc,0x5ce1a2` | + USE_PROCD 修复（init 真正执行） |
| **终版 #3** | 01:0x | **`0x456194,0x6d5c,0x44f0c1,0xcc,0x5ce1e2`** | + `x3_ipv6_offload=0` 全链路（内核拒规则 + 守护跳过 IPv6 学习）；`postcheck 41/41` |

**终版产物（= `out/` = `release/M4/`）**：`KernelB.bin 4,547,220 38951515…` / pad `8025df9a…`；`RootfsB.bin 6,088,022 d0edba13…` / pad `75b5b749…`；`root.squashfs 6,087,138 8ecb79e2…`（946 文件）；`Image 2e3d197d…`；`m4-kernel.patch 45,339B`；`x3-offloadd 82,732B cf5a62c2…` / `x3-offloadd.c 37,075B 542c87f0…` / `x3-offloadd.init a4811fcf…` / `x3-offloadd.conf 31c11b34…` / `x3-ipv6 e763a17d…` / `x3-ipv6.init e48212fa…` / `x3-bridge-ra.init f7dd7f30…` / `x3-mode 541fa994…` / `x3-mode.init 905c26ef…` / `x3-wifi24.init a9ff9c0e…`；`release/M4/SHA256SUMS.txt` 与 `README.md`；`verify.log` `RESULT: PASS`。
**终版复测（01:0x–01:2x，`raw/m4_fix_verify.txt`）**：开机（旧 overlay ra=server → S34 纠正）ra=disabled v6=disabled、平板 `via fe80::1`、curl6=200；`x3-ipv6 prefer4` 跨重启 rules=4 / 平板无 v6 路由 / curl6=000、`on` 恢复；init restart 0s 单实例无规则残留；单流守卫：BFSU `collapse: … 96 Mbps (peak 490) -> fallback`（2s 回退）、稳定本地单流 930Mbps 无误触；UDP HW 577/3.8% vs CPU 565/5.9%；STA churn `station gone` 清理+重连恢复；76s 长流 4 条稳态 1010–1035Mbps、entries 始终 BND、ts 刷新、`x3_ka_dropped` 893k；IPv6 单流门控 0 规则 / 2 流装规则；`x3_ipv6_offload=0` 无 IPv6 规则/条目；8 流 sanity IPv4 ~1000 / IPv6 ~1000；重启×2；`postcheck 41/41`（等 2.4G +90s 延迟；uptime≈155s）。
**遗留/限制（如实）**：单流 IPv4 高 BDP 公网坍缩机理未根治（默认门控 + `single=1` 守卫兜底；已验证守卫误报修复与真坍缩捕获）；UDP 高 offered 丢包（链路性质）；路由模式无自动 offload；`x3-ipv6 prefer4` 需客户端重连；多 STA 高密（>256）与 >48 持续活跃流未压测；`full/evict` 与 keepalive 刷新在审核 subagent 主机 mock/本机长流验证，未做万级微流真机压测。


### 25.11 第二轮复核（`audit_m4_round2_code.md`）→ 最终复核修复（构建 #4，01:5x）与最终产物

- **第二轮审核结果**：`audit_m4_round2_code.md`（GO：两轮报告的 P2/P3 全部核实已修；剩余 P3 1 + P4 若干）与 `audit_m4_round2_docs.md（仅私有归档，未导出）`（归档/文档/仓库一致性，P0–P3 若干）。
- **构建 #4 代码修复（相对 #3）**：
  - 内核：非 EN7523 的 V2 SoC（如 EN7580，仍用 80B FoE）在 stock 块写入 `TB_CFG=0xef403fb4` 后**恢复置位 `TB_ENTRY_SIZE`**（`PPE_TB_ENTRY_SIZE_MASK`），避免它们被误配成 64B 而 `PPE_ENTRY_SIZE_SOC`=80B（`audit_m4_round2_code.md` P3-1）；7523 路径不变。debugfs 对 7523 IPv6 直接打印 `eth=smac_id=…/pppoe=…->dmac`（不再出现误导性的 `02:02:eb:4b:5d:03` 假 MAC）。
  - 守护：IPv6 L4 最小载荷校验由 4B 提为 **8B**（与 IPv4 一致）；`rate_check` 增加 `cmd_out_truncated` 判断（截断样本跳过）；`run_tc` stderr 读取循环处理 `EINTR`；清理重复/过时注释与 insmod 循环未用变量（`cur_new` 残留已清、`(void)` 死代码清理）。
  - `x3-ipv6 apply()`：改用 **`nft -f -` 原子批次**建表（任何一条失败整批不生效，不再出现“半个表”）。
- **构建 #4 产物（= `out/` = `release/M4/`；已刷入 B 槽）**：`KernelB.bin 4,550,660 b6340fb2…` / pad `a4b21d97…`；`RootfsB.bin 6,088,102 d6ab8ac5…` / pad `97ac35d0…`；`root.squashfs 6,087,218 26ccacdc…`（946 文件）；`Image 310b71b7…`（14,778,880B）；`m4-kernel.patch` 45,826B / 1,167 行（4 文件 591+/149-）；`x3-offloadd` 82,732B `e823b767…` / 源 `x3-offloadd.c` 37,066B `6fff6042…`；`x3-ipv6` 4,538B `b3cf8bed…`；`x3-ipv6.init` `e48212fa…`；`x3-offloadd.init` `a4811fcf…`；`x3-offloadd.conf` `31c11b34…`；`x3-bridge-ra.init` `f7dd7f30…`；`x3-mode` `541fa994…` / `x3-mode.init` `905c26ef…`；`x3-wifi24.init` `a9ff9c0e…`。**five `0x456f04,0x6d5c,0x44fe32,0xcc,0x5ce232`**；`verify.log` `RESULT: PASS`；`x3_verify_release.py` **OK - 0 issues**。
- **刷写/复测（#4）**：01:5x rollback→stock→flash（`ALL WRITES VERIFIED`），`postcheck` **41/41**（uptime>2.4G 延迟后）。设备实测：`x3-ipv6 prefer4` → `rules=4 mode=prefer4`，`x3-ipv6 on` → `rules=0 mode=on`（新 nft 原子批次生效），`ra=disabled`；`daemon=e823b767`、`x3-ipv6=b3cf8bed`；debugfs IPv6 显示 `eth=smac_id=16/pppoe=0-><dmac>`（无假 MAC）；守护启动日志 `start … min_tcp=2 … ipv6=1`。
- **设备状态（#4，构建冻结后快照，`raw/m4_final_state.txt`）**：uptime=1046s；daemon=e823b767392d3871 init=a4811fcf ipv6s=b3cf8bed bridge=f7dd7f30；conf: min_tcp=2 single=0 diag=0 ；mode=on ra=disabled v6=disabled ipv6p=1 smac=16 ka=1；rules=6 clsact=1 root=0 aps=2 kac=x3_ka_dropped=18802；`x3-ipv6 prefer4`/`on` 实测 `rules=4/0`；debugfs IPv6 显示 `eth=smac_id=16/pppoe=0->…`；`postcheck 41/41`。

### 25.12 第三轮最终复核（`audit_m4_round3.md（仅私有归档，未导出）`）→ 文档/同步修正与收尾

- 第三轮复核确认：固件/镜像/源码↔二进制↔设备同一性（`m4-kernel.patch` 反向应用、daemon 源码重编 sha 完全等于 `e823b767…`）、`out/` 与 `release/` 内部校验、`x3_verify_release.py`（OK - 0 issues）、设备运行态（daemon/x3-ipv6 哈希、参数、`ra=disabled`、`/root` 空、ppe debugfs 可读不崩、无 panic）与公开仓完整性/脱敏（父数为 0 的单提交、仅 `main`、148 文件无 pad、raw `release/M4/SHA256SUMS.txt` = 终版 `a4b21d97…`/`97ac35d0…`）全部 PASS。
- 复核指出的文档/同步项 F1–F5 与 N2 已全部修正：① 归档/zip/`11-参考资料` 与工作区 `reports/` 重新同步并重建根 `SHA256SUMS` 与两个 zip；② 修正摘要里残留的误记均值（统一为逐秒均值 936/892/725/728；原误值已删除，仅 §25.4 口径注记中作为“原误写”保留说明）；③ `flash_exec_log §18` 重建时间线修正 `#3` 与 `#4` five 归属并写明 #4 终版已补测；④ `TESTING.md` 标题改 M4；⑤ 交叉引用指向 `§25.11`（#4 终版）并标 `§25.10` 为第一轮 `#1–#3`；⑥ 仓库 `README.md`/`docs/INDEX.md` 均值与 `audit_m4_round2_docs.md（仅私有归档，未导出）` 私有归档说明同步（修订后公开仓保持单无父提交并 force-push 更新）。

## 26. M5（2027-01-02 03:4x–04:1x）：两条“未解限制”的根因纠正 + 单流 TCP 默认 offload + 抗抖动守卫

> 触发：M4 交付后继续攻坚 goal 的剩余项（单流 TCP 坍缩、UDP 丢包、路由模式）。本轮先做无固件改动的测量/诊断，再做最小代码改动（仅守护 + 配置；内核与 M4 #4 逐字节相同），独立代码审核 GO 后重建重刷。

### 26.1 根因纠正 ①：单流 TCP 坍缩是“测试源/默认门控”误导，而非 EN7523 单流不行
M4 及更早结论“单流互联网 TCP 被 HW 接管会从 500–850 掉到 <50–150”来自 **BFSU/TUNA 等源本身链路拥塞** + 默认门控 `min_tcp=2` 从不卸载单流：
- 同一时间对多源观察：BFSU/TUNA 的 `minrtt` 漂移 42→88 ms、接收端 `rcv_rtt` 42→152 ms（传输层排队延迟暴涨）；**纯 CPU 路径同样剧烈抖动**（219–565 Mbps）。USTC IPv6 节点 `minrtt` 恒 42 ms、`rcv_rtt` 37–43 ms（零排队），单流 HW 稳定 ~1000。
- 在**链路干净的源**上做固定 IP、HW vs 纯 CPU（停守护清规则）交替对照（每轮 10s `curl -4`，先过滤 `http=200`）：

| 测试源（IPv4 单流） | HW 默认（`min_tcp=1`）3 轮 | 纯 CPU 3 轮 | HW 提升 |
|---|---|---|---|
| USTC `218.104.71.170` | 627 / 702 / 660（均 **663**） | 462 / 462 / 468（均 **464**） | **+43%** |
| USTC `202.38.95.110` | 495 / 517 / 522（均 **511**） | 308 / 331 / 365（均 **335**） | **+53%** |
| SJTU 直链 `ftp.sjtu.edu.cn` | 354 / 351 / 474（均 **393**） | 279 / 348 / 339（均 **322**） | **+22%** |
| 本地 `iperf3 -R -P1`（主机→平板） | 892 / 758 / 757（均 **802**） | 467 / 443 / 473（均 **461**） | **+74%** |

- 单流 HW 峰值：USTC `218` 单轮 `curl` 均 **825 Mbps**（逐秒 `1010 1014 1016 1019 1028 1020 …`），完整 ISO **4.76 GB / 67s 均 569 Mbps**（当时节点负载高），另一轮 60s 整文件 `curl` 均 **833.7 Mbps**（逐秒均值 **919**，`http=200` 完整下完约 4.9 GB）。本地 `iperf3 -R -P1` 单流逐秒达 1030–1062。
- 结论：**EN7523 单流硬件卸载本身可以跑到约 1000 Mbps**；此前观察到的“坍缩”多数是上游服务器/路径拥塞 + 未开单流卸载。目前只有“源本身拥塞”时 HW 会随源波动（此时 CPU 也一样或更差），由 `single=1` 守卫在持续低速时回退 CPU。
- 说明：测试后段 USTC 对本出口 IP 返回 HTTP 403（WAF 限流，主机直连同样 403），后续改用 SJTU/TUNA 与本地测得上述对照。测试端口需合法（<65536）。

### 26.2 根因纠正 ②：UDP“丢包”主要是测试端 socket 缓冲 + CPU 路径饱和，不是 X3 硬件丢包
定位：平板 `/proc/net/snmp` 的 `Udp InErrors` 增量几乎全等于 `RcvbufErrors`（socket 接收缓冲溢出）。把平板 `rmem_max/rmem_default` 调足（测试时临时 32MB/4MB + `iperf3 -w 8M`，测后恢复）后：

| 测试 | HW 卸载 | 纯 CPU | 规则/条目 |
|---|---|---|---|
| IPv4 UDP 950M offered | **940 Mbps，丢 1%** | 840 Mbps，丢 11% | v4 udp 规则 1 条 |
| IPv6 UDP 900M offered | **893 Mbps，丢 0.7%** | 692 Mbps，丢 23% | v6 udp 规则 1 条；`BND IPv6 5T` |
| （默认小缓冲 950M IPv4，参考） | 866 Mbps，丢 8.8% | 704 Mbps，丢 26% | — |

- 高 offered 速率下 CPU 路径在进入 UDP 层之前还要丢一批（softirq 饱和）；HW 卸载明显更稳。**UDP 丢包不再是未解限制**，仅提醒：用 iperf3 压千兆 UDP 时要给接收端足够 socket 缓冲。

### 26.3 M5 改动（仅守护 + 配置；内核不变）
1. `x3-offloadd` v6.3（`x3-offloadd.c` 39,051B `a6b4c89d…`；二进制 82,748B `70c73e95…`）：
   - 默认 `min_tcp=1`（单流 TCP 也卸载）；`single=1` 默认开启**抗抖动坍缩守卫**：该 STA 仅有 1 条已安装 TCP 流、曾达峰值 ≥280 Mbps，且速率**连续 ≥ `collapse_secs`（默认 3，可配 1..30）秒**低于 `collapse_mbps`（默认 120，可配 10..279），且相邻低速样本间隔 ≤2s（采样缺失/计数器回退 `mbps=-1` 会清零重启窗口）→ 才删规则回退 CPU 并对该 5 元组冷却 300s（新连接临时端口不同不受影响）。
   - `min_udp` 成为真实可配变量（默认 1，1..64）；`min_tcp` 与 `single` 解耦（`--single` CLI 仍强制 `min_tcp=1`）；配置解析用 `strtol` 严格校验，非法值（`single=abc` 等）忽略而非误当 0 关闭守卫。
   - **已安装规则保留到 60s TTL 刷新**，不再因 20s 无 CPU 帧（=卸载成功的表现）被 `below min flows` 拆掉重装——消除 21s 周期的掉速尖峰与规则抖动。
   - **pref 200–247 满时不再淘汰健康已安装流**：改为 `next_try=t+5` 退避并计 `n_full`（`evict` 只用于流表 2048 满的微流淘汰），根除 48 并发时 evict/re-add 风暴（审核 harness 复现原风暴 2s 96 次 tc → 修复后 0 次）。
2. rootfs 配置 `etc/x3-offloadd.conf`：`min_tcp=1 min_udp=1 single=1 collapse_mbps=120 collapse_secs=3 diag=0`（812B `262eb4ed…`）；`etc/init.d/x3-offloadd` 头注释同步（1,663B `864ef791…`）。
3. 内核：**零改动**；`m5-kernel.patch` == `m4-kernel.patch`（`dcec428b…`，45,826B，4 文件 591+/149-），仅重新编译 Image `9a11bb64…`（构建时间戳不同）。
4. 保留 M4 #4：快照 `out-m4-20270102/`、`release/M4/`、`out-m4` 归档；`release/M5/` 为 M5 发布。
5. 运行态属性：`min_tcp=1` 时 STA 只要有 1 条活跃 bulk TCP（20s 内有 CPU 帧、累计 ≥256KB）即装规则；守卫仅对“该 STA 恰好 1 条已安装 TCP”的流生效。流正常结束后的 0 Mbps 连续 3s 会触发一次 `rate-low … del rule / fallback to CPU`（清理已结束流的规则，属正常收尾；日志措辞已中性化）。`min_tcp=2 single=0` 可回到“仅多流卸载”的旧门控（已安装规则仍保留到 60s TTL，不再 20s 拆）。

### 26.4 独立审核（M5 守护改动）
- `m5_audit_code_round1.md`：**GO-with-fixes**（P0/P1 无；P2×2：pref 满时按 CPU `last` 淘汰健康已安装流导致 evict/re-add 风暴（harness 2s 96 次 tc 复现）；`low_since` 在 `iw` 失败/计数器回退间隙不清零导致“连续 3 秒”被 2 个隔 6s 的样本误触发；P3×2：`atoi("abc")=0` 会误关守卫、`collapse_mbps` 上限 2000 可超峰值门槛 280；P4 注释/缩进）。已全部修复。
- `m5_audit_code_round1_recheck.md`：**GO**——P0–P3 全清；P4 仅剩注释小瑕疵（已修，且重编译二进制与审核通过的 `70c73e95…` 逐字节相同）。harness 复核：pref 满 48+5 等待流 70 tick **0 淘汰/0 提前 del**（仅 5s 退避，待 TTL 释放后装入）；`guard_gap`/`iw` 失败/计数器回退均不再误触发；连续低速 102–104 第 105 秒正确触发；`single=abc`/`single=`/`collapse_mbps=500` 等全部被忽略保默认。
- 文档/归档/仓库审核（`m5_audit_docs_round1.md`，见 `reports/`）：对 M5 产物/文档/归档/仓库做一致性复核。

### 26.5 M5 终版产物与实测（构建 #2，2027-01-02 03:4x 刷入 B 槽）
- `out/` = `release/M5/`：`KernelB.bin 4,549,008 51d6fcdb…` / pad `5c148009…`；`RootfsB.bin 6,088,034 430cb7cf…` / pad `199f419e…`；`build/root.squashfs 6,087,150 e78d8589…`（946 文件）；`build/Image 9a11bb64…`；`build/m5-kernel.patch` 45,826B `dcec428b…`；`build/x3-offloadd` 82,748B `70c73e95…` / `x3-offloadd.c` 39,051B `a6b4c89d…` / `x3-offloadd.conf` 812B `262eb4ed…` / `x3-offloadd.init` 1,663B `864ef791…`；`x3-ipv6 b3cf8bed…` / `x3-ipv6.init e48212fa…` / `x3-bridge-ra.init f7dd7f30…` / `x3-mode 541fa994…` / `x3-mode.init 905c26ef…` / `x3-wifi24.init a9ff9c0e…`（后 6 项同 M4 #4）；`verify.log RESULT: PASS`；`x3_verify_release.py` **OK - 0 issues**。
- **five `[0x456890,0x6d5c,0x44f7bf,0xcc,0x5ce1ee]`**；`postcheck` **41/41**；B 槽 M5，#4 M4 快照保留；A 槽原厂未动。
- 实测（终版镜像；`raw/m5_single_udp_evidence.txt`）：本地 `-P1` HW 均 802 vs CPU 461（+74%，逐秒峰值 1030–1062）；公网单流 USTC 663/464（+43%）、511/335（+53%）、SJTU 393/322（+22%）；8 流 IPv4（SJTU）稳态 ~990（逐秒 968–1016）、IPv6（USTC）~1010（逐秒 981–1033）；本地 `-P4` 872；UDP v4 950M HW 940/1% vs CPU 840/11%，IPv6 900M HW 893/0.7% vs CPU 692/23%；重启×2（daemon `70c73e95`/conf `262eb4ed`/`single=1`/`ra=disabled`/`mode=on`/`/root` 空）；STA churn（rules 14→7、RSS 424kB、重连恢复）；恶意配置 `single=abc collapse_mbps=500` 被忽略保默认。
- **长稳（追加）**：M5 终版 B 槽连续运行 **5.7 小时未重启**（2027-01-02 03:47 刷入后至 09:35）：守护单实例 `70c73e95`、conf `262eb4ed`、`ra=disabled`/`mode=on`、`/root` 空、2.4G/5G 双 AP 在线；守护累计 `add=2690 del=2688 fail=0 full=1 evict=0`（装/删对称无泄漏、`fail=0`、仅 1 次满槽 5s 退避，无淘汰风暴），`dmesg` panic/oops/BUG = 0，可用内存 299 MB；`x3_verify_release.py` OK - 0 issues。
- **保留/边界**：① 路由模式 offload —— **M5 追加实测已可用**（见 §27）：由 fw4 nft flowtable `flags offload` 自动硬件卸载（`[HW_OFFLOAD]` + `BND IPv4 5T` NAT 条目），不走 `x3-offloadd`；② >48 条同时活跃 TCP 时第 49+ 条退避（≤~60s 等 TTL 释放），不做健康流淘汰；③ 守卫用 STA 聚合 `iw tx bytes` 口径，同 STA 其它非卸载流量可能掩盖单流坍缩（M4 遗留设计，仅记录）；④ 源本身拥塞时 HW 也会随源波动（CPU 同样/更差）；UDP 测试需客户端 socket 缓冲充足。

## 27. M5 追加（2027-01-02 09:47–10:0x）：路由模式（NAT）硬件 offload 实测可用（纠正旧结论）

> 触发：继续攻坚 goal 的最后一项“路由模式”。此前 `x3-mode`/UPGRADE/RE_X3 等写“路由模式 offload 不支持/未走通”，本轮在 M5 固件上实测发现：**fw4 默认的 nft flowtable `flags offload` 就能把路由/NAT 流卸载到 EN7523 PPE**（无需 `x3-offloadd`）。测后已 `x3-mode ap --force` 恢复 AP 桥接。

### 27.1 方法与环境
- `x3-mode router --wan-admin`（自带 5 分钟未确认自动回退；测试前 `x3-mode confirm` 稳住，测后 `x3-mode ap --force` 恢复）。
- 拓扑：`lan4` = WAN `192.168.1.13/24`（gw `192.168.1.1`）；`br-lan` = `lan1-3 + phy1-ap0` 为 `192.168.2.1/24`（DHCP+NAT+RA server）；平板 `192.168.2.199`；NAS `eno1` 在 LAN 侧 `192.168.2.239`、`enp4s0` 在 WAN 侧 `192.168.1.15`。
- fw4 默认配置即含 `option flow_offloading '1'`、`option flow_offloading_hw '1'`，`flowtable ft { hook ingress priority filter; devices = { "lan1","lan2","lan3","lan4","phy0-ap0","phy0-ap0.sta*","phy1-ap0","phy1-ap0.sta*" }; flags offload; counter }`，`chain forward` 首条 `meta l4proto { tcp, udp } flow add @ft`。
- `dmesg` 首次 offload：`NPU not attached, setting up offload` → `Setting up PPE offload` → `Initializing PPE Hardware` → `PPE offload setup completed successfully`。
- 路由模式下 `x3-offloadd` 不装任何规则（`tc filter show dev eth0 ingress` = 0 条；其 `handle_frame` 只学 dst MAC 为 STA 的帧，路由模式 WAN 入帧 dst MAC 是 X3 WAN MAC）——**路由模式 offload 完全由 nft flowtable 承担**。

### 27.2 实测 A/B（iperf3 -R，12s，本地 NAT 路径 平板⇄主机）
| 配置 | -P1 单流 | -P4 4 流 | 证据 |
|---|---|---|---|
| `flow_offloading_hw=1`（默认） | **930–931 Mbps**（0 重传；600MB curl 均 881 Mbps，逐秒 821–1044） | **940 Mbps** | conntrack `[HW_OFFLOAD]`；`ppe/entries`: `BND IPv4 5T orig=192.168.1.15:5201->192.168.1.13:44830 new=192.168.1.15:5201->192.168.2.199:44830 eth=f0:11:22:33:44:50->02:aa:bb:cc:dd:ee` |
| `flow_offloading_hw=0`（软件 flowtable） | 358 Mbps | 367 Mbps | 无 `[HW_OFFLOAD]`、无 PPE 条目 |
| `flow_offloading=0` + `hw=0`（纯 CPU 路由） | 339 Mbps | ~300–400（各子流 57–79） | 无 flowtable |
- 相对软件 flowtable：单流 **+160%**、4 流 **+156%**；相对纯 CPU 路由：单流 **+175%**。

### 27.3 互联网 NAT 路径（平板 → 公网 SJTU 202.120.58.157:443）
- 单流 `curl -4`（22s 限时）：`sp=42.8 MB/s = 342 Mbps`（SJTU 源限速）；中途 conntrack：`src=192.168.2.199 dst=202.120.58.157 sport=39984 dport=443 … src=202.120.58.157 dst=192.168.1.13 … [HW_OFFLOAD]`；PPE 条目：`BND IPv4 5T orig=202.120.58.157:443->192.168.1.13:39984 new=202.120.58.157:443->192.168.2.199:39984 eth=f0:11:22:33:44:50->02:aa:bb:cc:dd:ee`。
- 8 流 internet（SJTU 直链，源限速）：逐秒 `826 827 824 701 831 802 781 577`；其它公网站点亦见 `[OFFLOAD]`/`[HW_OFFLOAD]`（如 39.106.224.127:443、111.13.141.211:5222、123.125.102.75:80）。

### 27.4 结论与旧文档纠正
- **路由模式硬件 offload 可用**：AP 桥接模式由 `x3-offloadd` 下发 tc-flower `mirred redirect`；路由模式由 fw4 **nft flowtable `flags offload`** 自动卸载（HNAPT：orig=WAN 侧 tuple，new=NAT 后 tuple，含 MAC 改写）；无需守护、无需改内核。
- `x3-mode router` 仍为 IPv4 路由器（`wan.proto=static` 仅 IPv4）；WAN 无 IPv6 上行，IPv6 仅 LAN 本地（RA server）。若需路由模式 IPv6 上网走 CPU 转发（未测）。
- `x3-mode ap --force` 恢复 AP 后状态（`raw/m5_route_mode_evidence.txt §4`）：`postcheck 41/41`、daemon `70c73e95`、conf `262eb4ed`、`ra=disabled`、`mode=on`、`/root` 空、双 AP 在线；`flow_offloading*=1` 保持。
- 旧文档中“路由模式 offload 不支持/未走通”的表述应按本节更正（`x3-mode` 注释、UPGRADE、RE_X3 §20 边界、CHANGELOG M5 边界、TESTING、out 说明/README、导航、维修文档）。

## 28. M6（2027-01-02）：地毯式全面体检 → 问题修复与 M6 #1–#5 演进（当前运行版本见 §28.6 M6 #5）

### 28.1 体检组织与 Round-1 计数
5 个独立审核员并行（内核 PPE 补丁、守护 C 源码、rootfs 脚本/init/UCI 生命周期、真机运行时与性能/压测/长稳、文档/产物/归档/zip/公开仓），外加 lead 独立自查。要求**不催进度、每发现立即写入报告文件防上下文丢失**，所有问题给行号/复现/证据/修复建议。

| 审核域 | 结论 | P0 | P1 | P2 | P3 | P4 | 报告原件（落盘） |
|---|---|---|---|---|---|---|---|
| 内核 PPE | NO-GO（修 P1 后复审） | 0 | 3 | 6 | 6 | 7 | `reports/m6_audit_round1_kernel.md`（私有归档 `reports/m6_audit_*` 收录） |
| 守护 C | NO-GO（修 P1 及关键 P2 后） | 0 | 1 | 5 | 7 | 9 | `reports/m6_audit_round1_daemon.md` |
| 脚本/生命周期 | COMPLETE | 0 | 3 | 8 | 6 | 9 | `reports/m6_audit_round1_scripts.md` |
| 真机运行时 | COMPLETE | 0 | 0 | 1 | 4 | 3 | `reports/m6_audit_round1_runtime.md` |
| 文档/归档/仓库 | NO-GO | 2 | 10 | 17 | 10 | 4 | `reports/m6_audit_round1_docs.md（仅私有归档，未导出）` |

另 lead 自查发现：IPv6 扩展头解析边界传 `n` 而非声明 `tot`、IPv4 L4 校验、syslog/优先级、`uhttpd`/odhcpd 观察等，一并处理（审核员实测对其中几项给出纠正：`min_udp=49..64` 可满足、IPv4 8B 已由 `:653` 保证等，已核对采纳）。

### 28.2 关键问题根因与修复映射
- **内核（全部修复）**：`flow_offload_stats` 下溢（P1）、keepalive 刷新风暴+原厂误述（P1）、槽归属（P1）、`foe_check_time` hash 节流（P2）、UNBIND 8-bit 回卷（P2）、LRO 槽写入（P2）、IPv6 端口 mangle 丢弃（P2）、VLAN 丢失 tag 信息（P2）、部分掩码/无 redirect/UNBIND 泄漏/TTL/match_both/smac 折返（P3）及注释/debugfs 说明（P4）。
- **守护 v6.4（全部修复）**：`POLLERR` livelock（P1）、无线快照瞬态批删（P2-1）、重复 MAC（P2-2）、clsact 丢失与 EINVAL `delfail`（P2-3）、`run_cmd_capture` 半截成功（P2-4）、裸 pref 删除（P2-5）、超时/EINTR/cleanup/关机（P3-1/2）、`min_udp` 0 禁用与 `min_tcp` 上限/`strtol` ERANGE（P3-3）、`rate_check` fork 与扫描（P3-4）、TTL 齐发（P3-5）、`PACKET_OUTGOING`/`PACKET_STATISTICS`/ethertype 顺序（P3-6）、reconcile 漏 free（P3-7）及 P4 细项；**外加真机新发现 P2**：`rate-low` 硬编码 300s 冷却导致长连接恢复后锁死在 ~350 Mbps/CPU 84%（实测固定端口 iperf3 暂停 5s）→ 改 `cooldown_secs`（默认 60s）+ CPU 恢复 ≥180 Mbps 连续 2s 自动解锁重装。
- **脚本/配置（全部修复）**：ROM `dhcp`（`ignore=1` + `config odhcpd`）/`firewall`（flow_offloading）默认、`x3-mode` 原子备份恢复/deadline/PENDING 顺序/命名 section/wwan、`x3-ipv6` 原子 nft/router prefer4/relay/uci 失败、`x3-wifi24` stop 持久化与 pid、init 头 11 行 rpcd 解析与 respawn retry、K 链、hotplug 非主 AP 触发与并发、权限。
- **文档/工具/归档/仓库（全部修复）**：公开仓 P0 `x3_flash.py` `SHA_A_FLAG_FULL` 被脱敏破坏（恢复并加 hex 常量门禁）、公开仓工具硬编码假凭据/`TABLET-SERIAL`/`BFSU`/`awk`、归档 zip 软链接丢失（`-y` + `SYMLINKS.txt` + `verify_archive.py`）与“假通过”、`A/03` SHA256SUMS 过期与内容漂移、`BACKUP` flag mtd 编号错误与旧 Image hash/死链、`CHANGELOG` 截断与表格错位、`TESTING` M4 旧预期、README/INDEX/reports README 结构与自矛盾、`patches/rootfs` 补录缺失文件并附映射、公开仓导出对齐工作区并加非纯脱敏差异检查。

### 28.3 构建演进与 M6 #3 参数（历史构建，已被 M6 #4 取代）
- **构建演进（自测驱动）**：M6 首轮构建 #1（five `0x453634,0x6d5c,0x44c563,0xcc,0x5d39aa`）刷入通过 `postcheck 41/41`；在 lead 自测中又发现并修掉了 3 处问题，迭代出 #2、以 **#3** 作为 Round-1 阶段的交付版（后被 Round-2 复审后的 M6 #4 取代）：
  1. `x3-ipv6` 路由模式 `prefer4 → on` 恢复 RA 时，存档键名写的是 `dhcpv6=` 而恢复变量读的是 `v6`，导致 `dhcpv6` 被误恢复为 `disabled`（存档键名统一为 `ra=`/`v6=`，并改为 `sed` 按键解析而不 `source` 文件）；同时修正 `on` 的输出文案与存档文件权限。
  2. 内核新加的 mangle 掩码校验误拒 `nf_flow_table_offload.c` 生成的 NAT 规则（该文件给 IPv4 mangle 传 `mask = ~htonl(0xffffffff)` = **0** 表示整字替换，且用 `memcpy` 写主机字节序 `u32`）：路由 NAT flowtable 报 `Failed to mangle flow (err: -95)`，回落到软件 flowtable（~300 Mbps）。修正为：IP4 掩码接受 `0` 或 `0xffffffff`，端口掩码按原始 `__be32` 比较只收完整 16 位端口掩码，部分掩码仍拒绝。
  3. **开机前 300 秒不绑定**：`insert_entry` 新增的 `last_rebind` 0.5s 重绑节流写成 `time_before(jiffies, e->last_rebind + HZ/2)`，而 `e->last_rebind` 初始为 0 且内核 `jiffies` 在开机前 300 秒从 `INITIAL_JIFFIES`（-300·HZ，负数）开始递增——`time_before` 在这 5 分钟里恒真，把全部绑定尝试挡掉（插桩计数器实测：`check_skb_gem` 334,686 次、pending 命中 331,160 次、`foe_bind` 调用 0 次、节流跳过 331,160 次）。修复：所有节流判断加 `last_rebind != 0`（`last_ka`/`ka_last_try` 同样处理），并移除 7523 上无用的 `sw_idx` FE 窗口逐包 MMIO 读取（保留 M5 其它 SoC 分支原样）。

- **M6 #3 参数（历史构建；现行 M6 #5 见 §28.6）**：
  - five **`0x4573d0,0x6d5c,0x4502ff,0xcc,0x5d3a0a`**；`postcheck` **41/41**。
  - `KernelB.bin` 4,551,888B `0b7153cd…` / `KernelB.pad` `37006e46…`（5,242,880B）；`RootfsB.bin` 6,110,590B `a6b4f048…` / `RootfsB.pad` `628aeab7…`（29,360,128B）。
  - `root.squashfs` 6,109,706B `abaa68b6…`（946 文件）；`Image` 14,778,880B `1155c988…`；`m6-kernel.patch` 66,894B `0aad7803…`（891+/182-）。
  - `x3-offloadd` 99,312B `15df2f81…`（v6.4）/ `x3-offloadd.c` 56,903B `d965bbe4…` / `x3-offloadd.conf` `2bd1ac2c…`；`x3-ipv6` 7,362B `6e549f68…`（与 `/rom` 一致）；`x3-mode` 12,967B `32853d46…`；`x3-offloadd.init` `a55ef025…`；`dhcp` ROM 文件 1,954B `b2ff528a…`（首启 `15_odhcpd` 补 odhcpd `piodir/hostsdir` 后线上 `/etc/config/dhcp` 为 `f14b1afc…`；M6 #4 ROM 已直接烘入这两项，线上=ROM=`10867228…`）。

### 28.4 M6 #3 上机实测（2027-01-02 13:1x–13:2x，历史构建；已被 M6 #4 取代）
- 刷写链路 `rollback` → 原厂 A `.14` telnet → `flash` 写 B 槽 → `ALL WRITES VERIFIED` → 重启后 `postcheck` **41/41**；B 槽 `mode=ap`、守护 sha `15df2f81…` 单实例（v6.4）、conf sha `2bd1ac2c…`（与 `/rom` 一致）、`ra=disabled`、`dhcp.lan.ignore=1`、`x3-ipv6 mode=on`、`/root` 空。
- **开机早期绑定（<300s 负 `jiffies` 窗口）**：uptime **196s** 时跑平板 `iperf3 -R -P1`，tc 规则装上且硬件 SRAM 槽 `000b8` 为 `BND IPv4 5T`（流量在绑定的 `hash=00b8` 而非 `ffff`），链路爬坡正常（第 8–12s 816 Mbps）。
- **路由模式 NAT 硬件卸载（开机 140s 即测）**：`x3-mode router --wan-admin` → `confirm`：
  - 本地 NAT `iperf3 -R`：`-P1` 逐秒 **902/941/940/942 Mbps**、均值 **930 Mbps（0 重传）**；`-P4` **940 Mbps（发送端 949，0 重传）**。
  - conntrack 多条 `tcp [HW_OFFLOAD]`；`/sys/kernel/debug/ppe/entries` 出现多条真实槽位（如 `00050`）`BND IPv4 5T orig=192.168.1.15:5201->192.168.1.13:... new=...->192.168.2.199:...`。
  - **单向 UDP 不过期回归（P1-3 核心验证）**：平板 → NAS 单向 UDP 30s，每 2s 采样 `/proc/net/nf_conntrack`：连续 12 个样本（~22s）全部 **`[HW_OFFLOAD]`**，`bytes` 从 124 MB 单调递增到 1.067 GB（不再出现旧 M5 的 ~3s 误过期/闪断循环；测试结束 2s 后采样停止增长是因为 30s 测试已结束）。
  - 路由模式 `x3-ipv6 prefer4 → on`：本机 `ra/dhcpv6` 由 `server` → `disabled`（存档 `ra=server,v6=server`）→ 切回 `on` 完整恢复 `ra=server v6=server` 且存档删除；`/usr/sbin/x3-ipv6` 与 `/rom` sha 一致。
  - 恢复 AP：`x3-mode ap --force`（“已从备份恢复 AP 桥接配置”）→ `mode=ap`、`192.168.1.13`、`ra=disabled`、`ignore=1`、`mode=on`；清除 `/root/x3-mode-backup.tar` 后 `/root` 为空。
- **AP 态其它实测（M6 #1–#3 守护 v6.4 同二进制验证）**：单流稳态 941–942 Mbps；守卫冷却自动解锁（`rate-low` 后 3s 内 `rate-low unlock: CPU recovered 452 Mbps for 2 s` 并同 5 元组重装，吞吐回 941）；`rc list` `enabled/running=true`；手动第二实例被 flock 拒绝（rc=1）；`x3-ipv6 prefer4/on` 原子生效；`min_udp=0` 重启后生效且恢复默认 conf 与 `/rom` 一致；`wifi reload` 后守护单实例不崩、恢复单流 **920 Mbps（0 重传）**；netns 内 `eth0 down` 3s 与删除重建守护 CPU 增量 **0 jiffies**；`x3_regression.sh` **PASS=11 FAIL=0**。
- **重启持久性（13:25 `reboot`）**：重启后 uptime 140s 复测 `postcheck` **41/41**、`mode=ap`、守护单实例 `15df2f81…`、conf `2bd1ac2c…`、`x3-ipv6` `6e549f68…`（与 `/rom` 一致）、`ra=disabled`、`ignore=1`、`v6mode=on`、`/root` 空、`rc list` `enabled/running=true`；平板在 `X3_5G`（`192.168.1.143`）。原始记录 `raw/m6_reboot_final.txt`。

---

### 28.5 M6 #4 终版：Round-2 五路独立复审全量整改与实测（2027-01-02 15:0x；历史，已被 M6 #5 取代）

**流程**：Round-1（5 路 121 项）→ 全修 M6 #1–#3 → 上机实测 → **Round-2 五位新独立复审员**（archive/repo/scripts/kernel/daemon，互不共享上下文、只读、不催）→ 汇总发现全部修复 → M6 #4 刷机实测 → **Round-3 原复审员逐项复验**。

**Round-2 结论汇总**（报告：`m6_audit_round2_{kernel,daemon,scripts,repo,archive}.md`，含门禁样例的私有专属报告按 `reports/README.md` 清单不导出公开仓）：

| 域 | Round-2 结论 | 新发现 | 重点整改（M6 #4） | 实测/复验证据 |
|---|---|---|---|---|
| kernel/PPE | NO-GO（P1×2） | NEW-1..12 + R1 残留 | 未绑定方向 `flow_offload_stats` 不再报 `lastused=jiffies`（仅 BIND/FIN 且哈希有效才更新，钳位 32 位 jiffies 周期内）；flow block owner 改 per-block priv（Path A cb_priv / Path B priv）避免 nft flowtable 与 tc clsact UNBIND 互清；IPv6 5T 端口 mangle 一律拒绝（无 new_tuple）；7523 非 xPON VLAN-tagged 按 rule keys/actions 真实拒绝；flush_owner 单遍收集；非 7523/7552 恢复 M5；stats 锁内快照；7523 foe_flow 512 桶；HNAPT 仅 orig_tuple + 4 桶查询；keepalive GEM/限频；check_lro 清理；TTL=0 like stock 文档化 | `raw/m6_4_verify.txt`：UDP 停流后 conntrack timeout 148→0 自动回收（NEW-1）；`tc qdisc del clsact` 后停流 UDP 仍 `[HW_OFFLOAD]`（NEW-2b）；AP 下 `fw4 reload` 后 daemon tc `handle 0x100` 规则仍在（NEW-2a）；VLAN tc 规则 `RTNETLINK answers: Not supported` 被拒（NEW-4）；路由 NAT `-R -P1` 923/`-P4` 940 Mbps |
| daemon | GO-with-fixes（P2×2） | 13 项（P2×2/P3×5/P4×6） | v6.5：grace 旧 AP 不覆盖 fresh；roam del 失败节流；clsact 三态（show 失败不清状态，File exists 成功）；unlock 后 12s 驻留+peak 预置+STA 基线重置、`collapse_mbps<180`；`--version` 抢在 flock 前；`run_capture` fd≥10 安全重定向（16 组 0/1/2 关闭掩码全过）+POLLNVAL+超时-1+cleanup 3s 总预算；handle `0x100+(pref-200)` 精确 del/reconcile/sweep；仅删自建 clsact；空位置参数告警；MAX_APS=16；安装用当前 sta_ap | ASCII/py：`run_capture` 16 组全过（FAILS=0）；ASan/UBSan 解析 fuzz 2,000,000 帧 0 偏差；netns E2E CPU 0 jiffies/down-recreate；`--version` 锁占用时输出 `x3-offloadd 6.5` rc=0；`tc filter show` 规则带 `handle 0x100`、`in_hw`、`used_hw_stats delayed` |
| rootfs 脚本 | NO-GO（P1×4） | 19 项 | `x3-mode`：不做 `! ( set -e )`→显式逐步检查；备份校验+同分区 `mv` 原子交换恢复（失败即时回滚）；PENDING=nonce+seen 计数（第二次开机立即回退；睡眠分段核 nonce 防旧 timer）；默认 AP/恢复失败不删 PENDING 不 reboot；router 切模式写 mode=on 清 RA_SAVE；`zone_wan` 兼容匿名/命名；`x3-ipv6`：`nft destroy table` 单批、router prefer4 幂等强制关 RA 且失败回滚不写 mode、on 失败保留 RA_SAVE、AP `ensure_bridge_ra` 兜底 `ignore=1`、`etc/init.d/x3-ipv6` START=34 先于 odhcpd S35 且 stop/shutdown 不写 mode；`x3-wifi24` 仅 RAM uci delta 不写 flash；`30-x3-flowtable` 排除 `.sta*`+陈旧锁清理；`dhcp` odhcpd 段加 `piodir/hostsdir`；`99_x3_setup` 口令注释纠正；`90-x3-wed` 幂等免 overlay 副本 | 沙箱（真 uci + chroot，审核员故障注入库）：NEW-1/2/2b/3/4/5/6/7 + RES-P1-1/P3-1/P3-2/P3-3/P3-4/P4-1 全部 PASS；真机：prefer4→reboot 后仍 `mode=prefer4 rules=4`（`x3-ipv6` 状态），`x3-ipv6 on`→`mode=on rules=0`；2.4G 90s 日志 `x3-wifi24: 2.4G radio0 enabled after 90s delay`，`/etc/config/wireless` 未改；router 切 AP 后 `/root` 清空 |
| 归档/维修包 | GO-with-fixes | P1×3/P2×3/P3×2/P4×3 | 重写 R/00/02/05–10 分区表（精确物理偏移：config=原厂 mtd11 @0x4500000、OpenWrt mtd12；rootfs_data=OpenWrt mtd11 @0x3000000）；R→A/03 逐字节同步+双层 SHA；997 软链接保留与全新解压验证（见 §28.7 最终冻结记录）；B 权限规范化；`__pycache__` 清除 | `verify_archive.py`（含 broken_sim 自检）、`sha256sum -c`、`unzip -t`、全新解压三处 `diff -rq`（最终冻结记录见 §28.7 与包外旁挂 `.zip.sha256`） |
| 公开仓/工具 | NO-GO（P0×2） | P0×2/P1×3/P2×15/P3×11/P4×5 | 新脱敏器：大小写不敏感 MAC/前缀/哈希白名单/公钥脱敏/顺序修正；`m6_audit_round1_docs.md（仅私有归档，未导出）` 等含门禁样例报告列入私有清单（3 份）；`x3_flash.py`：动态 MAC 自检（不硬编码）、`--host`/`RootShell(host=)`、`X3_STOCK_*`/`X3_ADMIN_PW`/`X3_ROOT_PW`、`--http-ip`/`X3_HTTP_IP`、临时文件清理、postcheck 文案、去掉旧 five 示例；`x3_regression.sh` SSH 探活（不再假 PASS）+ `-h/--help`；`x3_bench.py` 自动探测/`X3_SSH_KEY`；`flash_plan`/fork 补丁口令说明改真实；`wpad` 双启版同步公开载体；`BACKUP` 编号视图+占位口令说明；`CHANGELOG` 路径；`scripts/*.example` 自洽；`patches/experiments/*` 引号与 hex 修复；全仓 hex 门禁一致、0 真实凭据/MAC/哈希/公钥、删库重建清旧 blob | 见 §28.7 复验与冻结核对（门禁 grep/openssl 复核、远端 API/浅克隆门禁、归档全量校验） |

**M6 #4 产物**：`Image` 14,778,880B `9f4194fe…`；`root.squashfs` 6,112,946B `4fccb879…`（946 文件）；`m6-kernel.patch` 80,455B `7fb70d50…`（1069+/252-）；`x3-offloadd` v6.5 103,560B `b935efef…`（源 63,316B `0cf62701…`、conf `c8f14160…`）；`x3-ipv6` 8,423B `f10dd916…`；`x3-mode` 16,868B `81b551a0…`；`KernelB.bin` 4,544,896B `edf472c3…`/pad `d9b52573…`；`RootfsB.bin` 6,113,830B `02936916…`/pad `a0c22916…`；five **`0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2`**。刷机：`rollback`→原厂 `.14` telnet→`flash`（`ALL WRITES VERIFIED`）→ `postcheck --tclinux 0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2` **41/41**；最终状态 AP/`mode=on`/`ra=disabled`/`ignore=1`/`/root` 空/守护单实例 v6.5；`x3_verify_release.py` **OK - 0 issues**。

**Round-3 复验**（本条记录为历史时点；现已完成多轮复验）：由 5 位 Round-2 原复审员（kernel/daemon/scripts/repo/archive）各自只读复验；各轮报告已归档到本目录 `m6_audit_round3_*.md` 及各 `*_recheck`/`final_recheck` 文件，最新结论与冻结核对见 **§28.7**。

---

### 28.6 M6 #5 终版：Round-3 复验剩余项全量整改与实测（2027-01-02 19:2x；当前运行）

- **流程**：Round-3 五位原复审员（kernel/daemon/scripts/repo/archive）对 M6 #4 只读复验；kernel（GO-with-fixes：R3-1/2/3+P4）、daemon（v6.6 复验 GO；R3 剩余 P2×2、P4×5 及 3 项 R1 设计取舍书面共识）、scripts（初版 NO-GO：R3-1 P1 overlayfs 目录 mv 白化、R3-2 P2 timer/confirm/去重 + R3-3/4/5；第一轮整改后 V5-1 P2/V5-2/V5-3 P4；全部修完后 GO）、repo（NO-GO：P0=2 P1=2 P2=6 P3=7 P4=4 → 深度脱敏器 v3 + 工具/文档全修 → 最终复验）、archive（GO-with-fixes：P1=3 P2=4 P3=2 P4=2 → 源文档/归档文本整改 → 最终复验）。全部剩余问题整改为 **M6 #5** 并上机实测；复验报告归档于 `reports/m6_audit_round3_*.md`（含各 `*_recheck`/`*_final_recheck` 补充）与 `m6_audit_round3_{repo,archive}*`。
- **内核 R3（`m6-kernel.patch` 81,656B，1084+/254-，`b5c323da…`；`Image` 14,778,880B `9f9e6e66…`，6.18.64 `#50`，0 warning；`m6_audit_round3_kernel*.md` GO）**：
  - R3-1：`flow_offload_stats` 计数门槛恢复 `hash != 0xffff`（非 7523 `sw_idx>=0x200` 漏计；`get_stats` 自带 index 边界），`idle` 与 `hash/state` 同一 `ppe_lock` 快照（同一 `ib1`），`hash==0xffff` 早退不写 lastused。
  - R3-2：7523 `insert_entry` 单次 tuple 解析 + 前置 candidate 过滤（非 TCP/UDP/多播不扫 pending/桶）；空 `pending_flows` O(1) 短路；`find_bound_flow` 复用同一 tuple；`neg_scan` 注释改 50/s（`HZ/50`=20ms）；`by_skb` 包装仅 7552 用。
  - R3-3：`flush_owner` OOM（`!list`）与溢出统一走非分配循环删除，不提前解锁 return；删除死 `airoha_ppe_7523_find_bound_flow_skb`。
  - TTL=0 文档化：硬件卸载路由流不递减 TTL → `traceroute` 在卸载段少一跳、`TTL=1` 防环对 HW 流不生效（CPU 路径正常），见 `RE_X3 §23.7/§24`。
- **守护 v6.6（1898d5b1… 103,560B；源 66,401B `621b4030…`；conf `748f17fe…` 2,240B；`m6_audit_round3_daemon*.md` GO）**：`ap_miss/merged_miss[MAX_APS]`；grace/dump-fail 两遍合并（fresh 优先，顺序无关）；pref 冲突识别含 `File exists`/`mismatch`/`does not match`/`Invalid argument`（无 qdisc 由 `qdisc_missing` 排除），冲突跳过 20s + 1s 换 pref，全占 streak≥48 退避 10s；`--help` 锁前；`prefs[16]`；`clsact_owned` cleanup 先 qdisc del；`sig_count` volatile；`log_aps` 512 缓冲；conf 注释补 handle/旧版规则策略与 clsact 所有权；R1 三项（owned=1 qdisc del / TTL 抖动 / diag 开关）书面设计取舍接受。
- **脚本 R3（`x3-mode` 23,045B `e2cbfd3e…`；`x3-ipv6` 10,720B `502ef7c5…`；`m6_audit_round3_scripts*.md` GO）**：`x3-mode` 逐文件同目录原子恢复（不 mv/rmdir merge `/etc/config`；规避 overlayfs `redirect_dir=nofollow` EXDEV+whiteout；锁 20s 超时不裸奔；目录白化/缺配置重建+种子+`br_lan`）；PENDING 3 行 nonce/seen/boot_id、`bootcheck` 拿锁后复查 PENDING/nonce、`boot_id` per-boot 去重、timer `$!` pidfile、`seen>=2` 5s 后守卫、写盘失败仍起 timer、锁等待期间 confirm 不误重建；`--help` 含 bootcheck；失败清 uci delta；成功清 `.x3new`/旧 `.config.*`；`x3-ipv6` 按本次前值回滚 RA_SAVE、enter 失败清新建 RA_SAVE、双故障保留 RA_SAVE 并提示 `on` 重试。
- **真实互联网吞吐与 App 定位（用户要求互联网也要 900）**：X3 `lan4=1000 Mbps` 全双工（`eth0` 内部 10000）→ 经 X3 的互联网 IPv4 多流物理上限 ~940–990。实测（平板 5G→X3，`mirrors.bfsu.edu.cn` IPv4，curl -4 8 流）：**AP per-sec 均 986 / 稳态 980 Mbps**（逐秒 1011–1032）；**路由 NAT per-sec 均 939 / 稳态 972**（30s：959/972；峰值 1010–1045，curl_agg 893）→ 900+ 达成。路由 NAT iperf `-R -P1` 923/922、`-P4` 933/925 Mbps 0 retr；27 条 `[HW_OFFLOAD]`+PPE BND 双向。UDP 单向 300M 0.0037% loss；停流 conntrack timeout→0→GONE（约 3min）。**全球网测 App** 经 X3 614–666 Mbps（用户光猫 WiFi 直连同 App 1200；光猫亦 WiFi6）。App 数据流为 221.13.22.18:65499 的 8 条 TCP 流，X3 daemon 已为 8 条流装 tc 规则、PPE 出现 8 条 `BND IPv4 5T`（结构与 curl 流一致）；App 测速时 X3 `eth0 rx` ≈ 平板 `wlan0 rx`（650–760 Mbps）→ 服务器只发送 ~650–760，X3 未丢弃/未限速；平板 `ss -ti` 显示每流 ~60–85 Mbps、`rtt≈10ms`、`rcv_space 330–600KB`、`Recv-Q≈0`（应用读取及时），发送端窗口/cwnd 受限；`TCPOFOQueue` 约 150/s 持续（停 daemon 纯 CPU 桥接仍 ~150–230/s；LAN iperf P8 仅 ~16/s）→ 该乱序来自上游互联网/光猫方向，非 X3 卸载；curl 8 流同路径 986 Mbps（其服务器更耐乱序）、LAN iperf P8 923；daemon 自身 CPU ~8%、830Mbps 总 CPU ~40%（非 CPU 饱和）；停 daemon 掉到 493（offload 提升 +35%）；`lan4=1000M` 上行物理封顶 <990。结论：X3 桥接/路由/卸载均正常且可达 ~986；App 的 614–666 Mbps 系 App 8 条流在 ~10ms RTT 与上游少量乱序下发送端 cwnd 受限（每流 60–85 Mbps），非 X3 丢包/限速/NAT/offload 故障；光猫 WiFi 直连 1200 本机无法复现对照（平板无法同时连光猫 WiFi），差异可能来自其 WiFi 链路/路径 RTT 或 App 连接策略。
- **M6 #5 产物**：`Image` 14,778,880B `9f9e6e66…`；`root.squashfs` 6,117,186B `f9b6b5f7…`（946 文件）；`m6-kernel.patch` 81,656B `b5c323da…`；`x3-offloadd` v6.6 103,560B `1898d5b1…`（源 66,401B `621b4030…`、conf 2,240B `748f17fe…`）；`x3-ipv6` 10,720B `502ef7c5…`；`x3-mode` 23,045B `e2cbfd3e…`；`KernelB.bin` 4,541,008B `f7f4a29f…`/pad `0db99339…`；`RootfsB.bin` 6,118,070B `07f35d73…`/pad `b8449de3…`；five **`0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742`**。
- **刷机与验证**（`raw/m6_5_verify.txt`、`flash_exec_log.md` M6 #5 节）：`rollback`→原厂 `.14`（stock postcheck）→`flash`（**ALL WRITES VERIFIED**）→ ~160s 启动 `#50`；`postcheck --tclinux 0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742` **41/41**；`x3-offloadd 6.6`/`--help` 持锁/AP 规则 handle 0x100+/`fw4 reload` 保持；新 `x3-mode router` → PENDING 3 行 + timer pidfile 真实 PID → `confirm` 清除；路由 NAT/互联网/`x3-ipv6 prefer4` 持久→`on`；新 `x3-mode ap --force` 逐文件原子恢复真机成功（无残留、wireless sha 不变）；终态 AP/`mode=on`/`rules=0`/`topo=ap`、`/root` 空、守护单实例 v6.6、`postcheck 41/41`、`x3_verify_release.py` **OK - 0 issues**。

---

### 28.7 Round-3 五路复验结论与最终冻结记录

- **复验报告清单（共 **12 份**，随 `reports/` 与公开仓 `docs/reports/` 分发）**：初轮 5 份（其中前 3 份为初轮历史结论）：`m6_audit_round3_kernel.md`、`m6_audit_round3_daemon.md`、`m6_audit_round3_scripts.md`、`m6_audit_round3_repo.md`、`m6_audit_round3_archive.md`；复验补充 7 份：`m6_audit_round3_kernel_recheck.md`、`m6_audit_round3_daemon_recheck.md`、`m6_audit_round3_daemon_final_recheck.md`、`m6_audit_round3_scripts_recheck.md`、`m6_audit_round3_scripts_final_recheck.md`、`m6_audit_round3_repo_final_recheck.md`、`m6_audit_round3_archive_final_recheck.md`。kernel 复验（`m6_audit_round3_kernel_recheck.md`）、daemon 最终复验（`m6_audit_round3_daemon_final_recheck.md`）、scripts 最终复验（`m6_audit_round3_scripts_final_recheck.md`）为 GO；repo/archive 的结论以 `*_final_recheck.md` 文件内签署的 `VERDICT` 为准（不写未经签署的结论）。
- **最终冻结流程（M6 #5）**：Round-3 报告并入 `reports/` → 源文档/归档导航/`【说明】`/根 txt 与全量产物同步 → 重建归档 `A`（`雷神X3-逆向与移植`）/`R`（`给维修师傅-雷神X3救砖`）/`A/03`（=R），重算 `SHA256SUMS.txt`（双层）与 `SYMLINKS.txt`（997 软链接逐条），权限目录 755/文件 644 → 重打两 zip（`unzip -t` + 全新目录解压 → 三处 `verify_archive.py`+`sha256sum -c` + `A/03` vs `R` `diff -rq` + 997 软链接逐条比对 + `B` 与工作区 `diff` 0 差异）→ 公开仓全仓门禁（0 命中）+ 全新单根无父提交 + 删除重建远端仓库清旧 blob 后强推 `main`，校验远端仅 1 提交/无父/仅 main/fresh clone 门禁 0 命中。
- **最终 zip 哈希位置（重要，避免自引用循环）**：最终 zip 的字节数与 sha256 **只写在 zip 外部的旁挂文件** `<archive>.zip.sha256` 与 `<archive-repair>.zip.sha256`（在两 zip 打包定稿后最后生成），并在最终交付汇报中给出。zip **包内**（含 `flash_exec_log.md`、`M3_acceptance`）不写入 zip 自身的 sha256，因为包内写入哈希会改变 zip 哈希。归档内 `00-先看这里`、`B/【说明】这是啥.txt`、`R/00` 与本记录一致。

