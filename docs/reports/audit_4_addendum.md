# audit_4 增补（最终产物复核：wpad 重建 / 重新打包 / 刷写脚本终检）

> 审核员：audit-4（独立，不参与实现）。时间：2026-12-30 19:57–20:05（Asia/Shanghai）；快照 20:04:20。
> 范围：新 `out/`（wpad 重建后）、新 `out/build/`、`tools/x3_flash.py`（19:51 版）、`x3_image_pack.py`/`x3_verify_out.py`、`reports/flash_plan.md`/`port_build.md`/`README.md`、`RE_X3.md`、`boot_format.md`、`audit_5.md`、构建树 `/tmp/x3-ref/openwrt`（只读）、`x4-re/x3_dump/`（只读）。
> 约束遵守：**只读**；未写设备、未执行任何设备侧命令（`preflight` 设备侧未复跑；其本地部分 `check_local_images` 已实跑）；未改任何既有文件（仅新增本文件）；未重跑 `x3_image_pack.py pack`（避免覆盖 `out/`）；未用 REA MCP。
> 方法：自写独立校验器 `/tmp/audit4/final_check2.py`（**91 PASS / 0 FAIL**，不 import `x3_image_pack`/`x3_verify_out`）；独立 `unsquashfs` 解包新旧 rootfs 做文件级 diff；`readelf`/`objdump` 复核内核；`openssl` 口令；**读 BusyBox 1.38 源码**验证 `ip` 选项；反汇编 `load_image` 读窗口继续沿用上轮结论（U-Boot 二进制未变）。

---

## 0. 结论先行

| 项 | 结论 |
|---|---|
| **新 rootfs（wpad 重建，4,589,270 B，sha `daf2f3ad…`）** | **PASS**。与上轮旧 rootfs 文件级 diff：**仅新增 7 个 wpad 文件（0 删除）**，`99_x3_setup`/`authorized_keys`/`02_network`/`shadow`/`passwd`/`config/*`/`preinit`/`config_generate` 逐字节未变；`/usr/sbin/wpad`（971,039 B，hostapd/wpa_supplicant 软链）NEEDED 库全部在 rootfs；`wpad-basic-mbedtls` 在 manifest（110 = 旧 109 + wpad）且 manifest 110 项与 apk 包列表 110 项集合完全一致；`CONFIG_PACKAGE_wpad-basic-mbedtls=y` 在 `.config`。 |
| **新 `out/` 全部产物** | **PASS**。`KernelB.pad` `8a5cb502…`、`RootfsB.pad` `5924440d…`、`KernelB.bin` `97c89e51…`、`RootfsB.bin` `96203021…`、`root.squashfs` `daf2f3ad…`、`Image` `a7814940…`、`dtb` `8bf2d220…`、flag 文件不变——与 lead 给的值逐一相符。HDR2/FIT/rootfs 头/strings/data@0xcc/hash/lzma/字节数与 U-Boot 读取语义（0x800+strings+二次读+trailer）**独立复算全部通过**；`KernelB.bin` 与上轮旧产物**仅差 `0x54` rootfs_len 与 HDR2 CRC**（回退这两处即可精确重建旧 sha `ac28bddf…`）。 |
| **文档/工具修复** | audit_4 **P1-1 / P1-2 / P1-3 全部关闭**；audit_5 **F1–F7 关闭**（F7 rollback 重写、F1 正则、F2 TCP 探测、F3/F4/F5/F6 runbook 与 postcheck 采集均已落地）；`out/build/SHA256SUMS.txt` 新增并校验通过。 |
| **是否可给出"镜像/产物 PASS，可上机"** | **可以：镜像/产物层 PASS（无 P0、无阻塞刷写/回退主路径的缺陷）**。上机前置仍为：用户按 `flash_plan.md §8` 逐条书面确认；`preflight` 全 PASS；按 §7 先 `stockB` 演练再 `flash`。 |
| **新发现（均为验收工具/文档级，非镜像/刷写路径）** | **P1-A**：`postcheck --mode auto`（且是 `postcheck` 默认值）在 OpenWrt 下**必失败**（先等 80/23 端口 90s 再退出 1，而 OpenWrt 只有 22）；`flash_plan.md` 步 8 仍写"`--mode openwrt`（或 auto）：ping 通"。**P1-B**：OpenWrt 的 `/sbin/ip` 是 **BusyBox 1.38 `ip`，不支持 `-br`** → `postcheck --mode openwrt` 的 `ip -br a` 不输出地址；`flash_plan` 多处 `ip -br a` 同样失效。二者不改变"产物/刷写/回退"正确性；**建议刷前花 5 分钟修**（改法见 §4），或执行时强制 `postcheck --mode openwrt`、IP 用 `ip addr`/`ifconfig` 人工确认（SSH 能登 192.168.1.13:22 本身已证明网络可达）。 |
| **其余** | P2 文档残留 5 组（`port_build` 2 处尺寸、`README` 引用不存在的 `RE_X3 §12`、`flash_plan` 过时"已知小项"、`boot_format` 两处、`RE_X3` CRC 措辞）；均在 §4 列明，不阻塞。 |

---

## 1. ① 新 rootfs 内容与 sha

### 1.1 基本参数（独立）
- `out/build/root.squashfs`：4,589,270 B = `0x4606d6`，sha256 `daf2f3ad81bfd58b259268a0f786aed2b8753eda7701dfb4505e77711e1eb2b9`（与 lead 一致）。
- `unsquashfs -s`：squashfs 4.0、**xz**、block 262144、`bytes_used=4,589,270`==文件长、fragments 26、**inodes 855**（旧 848，+7 = wpad 7 文件）、ids 1、exportable、xattrs 不存。
- 解包：568 文件 / 88 目录 / 198 符号链接（旧 563/88/196）；`unsquashfs` 退出码 2 仅因非 root 无法创建 `/dev/console` 字符设备（日志其余无错误）。
- 与构建树：`KDIR/root.squashfs` == `out/build/root.squashfs`（`daf2f3ad…`，19:54:06）；`bin/.../sysupgrade.bin` 内嵌 squashfs == 该文件（见 §2.4）。

### 1.2 old → new 文件级 diff（`/tmp/audit4/rootfs` vs `rootfs2`）
- **新增（7）**：`user/sbin/wpad`、`/usr/sbin/hostapd -> wpad`、`/usr/sbin/wpa_supplicant -> wpad`、`/usr/share/hostap/hostapd.uc`、`/usr/share/hostap/wpa_supplicant.uc`、`/lib/apk/packages/wpad-basic-mbedtls.list`、`.rusers`。
- **删除：0**。
- **关键文件全部 SAME（`cmp` 逐字节）**：`etc/uci-defaults/99_x3_setup`、`etc/dropbear/authorized_keys`、`etc/board.d/02_network`、`etc/shadow`、`etc/passwd`、`etc/config/{dropbear,dhcp,firewall}`、`etc/init.d/boot`、`lib/preinit/82_config_generate`、`bin/config_generate`。
- 结论：**wpad 增量构建未引入任何回归**；首启逻辑（IP/DHCP/hostname/口令/SSH key/02_network/preinit 顺序）与上轮审核完全相同。

### 1.3 wpad 可用性（静态）
- `/usr/sbin/wpad` 971,039 B（hostapd/wpa_supplicant 软链 → 多调用二进制）；`/etc/init.d/wpad` 在 `hostapd`/`wpa_supplicant` 可执行时分别以 `-s -g /var/run/hostapd/global` / `-n -s -g /var/run/wpa_supplicant/global` 起 procd 实例（含 ujail 能力文件条件）；`rc.d/S19wpad`、`K21wpad` 存在；`wpad.json` 能力文件存在。
- `readelf -d` NEEDED：`libmbedcrypto.so.16`、`libmbedx509.so.7`、`libmbedtls.so.21`、`libubox.so.20260721`、`libubus.so.20260925`、`libblobmsg_json.so.20260721`、`libucode.so.20230711`、`libnl-tiny.so.1`、`libudebug.so`、`libgcc_s.so.1`、`libc.so` —— **逐一在 rootfs 中找到**（`/usr/lib/libmbedtls.so.21`、`/usr/lib/libmbedcrypto.so.16`、`/usr/lib/libmbedx509.so.7`、`/usr/lib/libnl-tiny.so.1`、`/usr/lib/libudebug.so`、`/lib/libgcc_s.so.1`、`/lib/libubox…`、`/lib/libubus…`、`/lib/libblobmsg_json…`、`/usr/lib/libucode…`）。
- wifi-scripts：`/sbin/wifi`、`/lib/wifi/mac80211.uc`、`/lib/netifd/hostapd.sh`、`/usr/share/hostap/{common,wdev,wifi-detect}.uc`、`/usr/share/ucode/wifi/*`、`/etc/hotplug.d/ieee80211/10-wifi-detect`（`ACTION=add && /etc/board.json` 时 `wifi config` + `ubus call network.wireless retry`）、`/usr/share/wifi_devices.json`、schema 均在。
- 限制/事实：`/etc/config/wireless` **不存在**（rootfs 仅 `dhcp/dropbear/firewall`；`config_generate` 生成 `network/system`，不生成 wireless）；`/etc/config/wpad` 也不预置（wpad init 不需要该文件）。即：**wpad 已具备运行条件；AP 仍需 `wifi config`（热插拔自动或在首启后手工）生成 `/etc/config/wireless`，M1 不预置 SSID**（与 `README §4` 一致）。实际 mt7915e probe/AP 起停未在设备验证（§6）。

### 1.4 包/manifest/config
- `out/build/openwrt-airoha-en7523-leishen_sr3101fa.manifest`：**110 行**（旧 109 + `wpad-basic-mbedtls - 2026.08.07~831364bf-r3`）；`out/build` 与 `bin` 的 manifest 逐字节相同，sha `1ea74f88…` == `openwrt-sha256sums.txt` 对应项。
- rootfs 内 `/lib/apk/packages/*.list` **110 个**；manifest 名称集合 == apk 包列表集合（无多/无缺）。
- `openwrt.config` == 构建 `.config`（150,017 B）；含 `CONFIG_PACKAGE_wpad-basic-mbedtls=y`、`CONFIG_PACKAGE_libmbedtls=y`、`CONFIG_DEFAULT_wpad-basic-mbedtls=y`；`hostapd`/`hostapd-basic*` 仍为 not set（由 wpad 提供 hostapd/wpa_supplicant 多调用）。
- `config.buildinfo` 5 项与 `.config` 一致（目标/设备/DEVTMPFS 等，未列全部包）。

### 1.5 首启与可用 applet（针对 postcheck/rollback 依赖）
- `/etc/rc.d/S10boot -> init.d/boot`（执行 `/etc/uci-defaults/*`）、`S19dropbear`、`S19firewall`、`S20network`、`S19wpad` 等链接齐全；preinit `82_config_generate` 在 init 前生成 `network/system` → `99_x3_setup` 的 `[ -f ]` 成立（同旧，未变）。
- `99_x3_setup` 中 root hash `$1$x3salt$TPw89o9hG3WUDpaSGla/50` 与 `port_build.md` 一致；上轮 `openssl passwd -1 -salt x3salt 'f1ber@dm!n334450'` 已独立复核等于该 hash，且文件逐字节未变 → 仍为 **X3 原厂口令**（非 X4 的 `f1ber@dm!n335590`）。`/etc/shadow` 仍 `root:::`（首启写入）。
- OpenWrt rootfs 实际具备的命令（决定脚本可用性）：`ip`（`/sbin/ip -> busybox`）、`ifconfig`（`/sbin/ifconfig -> busybox`）、`dmesg`、`uname`、`touch`、`sha256sum`（`/usr/bin/sha256sum -> busybox`）、`dd`、`sync`、`mount`、`grep`、`ls`、`cat`、`rm`、`wget -> /bin/uclient-fetch`、`uclient-fetch`、`hexdump` 均在；**`od` 不存在**（`# CONFIG_OD is not set`，与 audit-5 F7 一致——新 rollback 已不用 `od`）。`uclient-fetch` 支持 `--quiet|-q` 与 `-O <file>`（源码/strings 已核）。

---

## 2. ② 新 `out/` 全部产物（独立复算 + U-Boot 语义）

### 2.1 sha/大小（与 lead 给值逐一相符；20:04 快照）

| 文件 | 大小 | sha256 |
|---|---|---|
| `out/build/Image` | 12,634,080 | `a7814940…c2c212`（未变） |
| `out/build/en7523-sr3101fa.dtb` | 7,576 | `8bf2d220…bb19002f`（未变） |
| `out/build/root.squashfs` | 4,589,270 | `daf2f3ad…11e1eb2b9` |
| `out/build/*.manifest` | 3,450 | `1ea74f88…de75584` |
| `out/build/openwrt.config` | 150,017 | `3a8fe180…c088847d` |
| `out/build/openwrt-sha256sums.txt` | 698 | `42f81c77…b859ec11` |
| `out/KernelB.bin` | 3,797,684 (`0x39f2b4`) | `97c89e51…7da90bf` |
| `out/KernelB.pad` | 5,242,880 | `8a5cb502…a0dee4f7` |
| `out/RootfsB.bin` | 4,590,154 (`0x460a4a`) | `96203021…d216ff9a0` |
| `out/RootfsB.pad` | 29,360,128 | `5924440d…d8c39cee` |
| `out/flag-A.bin` | 512 | `250e4347…12e9a8ba`（未变） |
| `out/flag-B.bin` | 512 | `c5f38437…493847d`（未变） |
| `out/SHA256SUMS.txt` | 466 | `af99d30b…1641e0717`（含 6 项，全部实算一致） |
| `out/build/SHA256SUMS.txt`（19:58 新增） | 433 | `52b73152…cb12daa4`（含 5 项：Image/dtb/root.squashfs/manifest/openwrt.config，`sha256sum -c` 5/5 OK） |

- `out/SHA256SUMS.txt`：恰 6 项（KernelB/RootfsB 的 .bin/.pad + flag-A/B），全部与实算一致；**测试文件（`test.txt`/`ffblock.bin`/`zeroblock.bin`）未列入**（`out/说明.txt` 已说明其为 preflight/write-test 辅助文件）；`说明.txt` 新增（19:57，1,435 B，内容与产物一致）。
- `out/build/SHA256SUMS.txt`：覆盖 5 个构建产物；**未含** `openwrt-sha256sums.txt` 自身（该文件是上游清单副本，7 项已独立实算全部一致；见 §2.4）。`README`/`说明.txt` 尚未提及 `build/SHA256SUMS.txt`（P2）。
- 无旧产物残留：out 内 `KernelB*`/`RootfsB*`/flags/SHA256SUMS 均为 19:55 新文件；`build/` 6 文件 + 新 SHA256SUMS 均为 19:54–19:58。

### 2.2 独立校验器结果：**91 PASS / 0 FAIL**（`python3 /tmp/audit4/final_check2.py`）

**KernelB（HDR2+FIT）**
- HDR2：magic/`0x04=0x100`；total `0x39f2b4` == `0x100+FIT total(0x39f1b4)`；CRC `0x0213d7d9` == `~crc32(FIT)`（独立复算）；`0x50` klen `0x39cf3b`；`0x54` rlen **`0x4606d6`** == 新 squashfs 长；与 stock mtd7 头仅差 `0x08..0x0f、0x50..0x57`；version `7.3.267.0_v000`、`0x5c..0x7f` 常量保留。
- FIT：magic/total `0x39f1b4`==len；`off_struct=0x38`、`off_rsv=0x28`、v17/last16；`size_struct=0x39ef5c`=`off_strings-0x38`；尾 0x1b4 全 0；**strings 0x6c 与 stock 逐字节相同**；`fdt@1`=(0xf4, 7576)==out dtb；`kernel@1`=(**0x1f04**, **0x39cf3b**)；`load=entry=0x80088000`；`hash@1`==sha1(lzma)；lzma 头 `5d 00008000`+u64 `12,634,080`；**解压 == out/build/Image**；`conf@1`→`kernel@1`+`fdt@1`；type/arch/os/compression 保留。
- **U-Boot `load_image` 读窗口模拟**（读 0x800 → strings → 二次读 `fdt_end=0x1e8c` → `sl=0x800+0x1e8c=0x268c` → 补读到 `kernel_end=0x39ee3f` → trailer `[0x39ee3f,0x39f63f)`）：仅用 U-Boot 实际读入区域遍历 struct，`fdt@1`/`kernel@1` 属性均可取得；`kernel@1` 属性头 `0x1f10 ≤ sl 0x268c`；strings `0x39ef94..0x39f000` 落在 trailer 读窗内（bootm 可得）且 `<0x500000`；trailer 读窗 `<0x500000`。**全部 PASS**。
- 容量：`0x39f2b4 ≤ 0x500000`（余 `0x160d4c` = 1,445,196 B ≈ 1.38 MiB / 27.6%）。

**RootfsB（FIT 头 + squashfs）**
- total `0x460a4a` == `RootfsB.bin` 长 == `0xcc + data + align + trailer(0xa4) + strings(0x4e) + pad(0x1b4)`（`0xcc+0x4606d6=0x4607a2 → align 0x4607a4 → +0xa4 → 0x460848 +0x4e → 0x460896 +0x1b4 → 0x460a4a`）；`off_struct=0x38`、`off_rsv=0x28`、v17/last16、`size_strings=0x4e`、`off_strings=0x460848`、`size_struct=0x460810`；END 在 0x460848；尾 0x1b4 全 0。
- `filesystem@1` data = (**0xcc**, **0x4606d6**)；数据 == `out/build/root.squashfs`；`hsqs`；superblock `comp=4(xz)`、`block_size=262144`、`bytes_used=4,589,270`==data_len、`inodes=855`；`hash@1`==sha1(squashfs)。
- 与 stock mtd10 对比：0x00..0xcc 仅差 `0x04..0x07`(total)、`0x0c..0x0f`(off_strings)、`0x24..0x27`(size_dt_struct)、`0xc4..0xc7`(data len)；root timestamp/description、type/arch/os/compression、strings 0x4e 均 stock 保留。
- **U-Boot 根文件系统读取模拟**：仅 `[0,0x800)` + strings `[0x460848,0x460896)` 遍历 → `filesystem@1` data=(0xcc,0x4606d6)；strings 在 squashfs 之后、在 mtd9/分区内（`0x460896 ≤ 0x1bfff34`）。
- 容量：data `0x4606d6` ≤ `0x1bffc8c`（余 `0x17f9b6` ≈ 23.6 MiB）；total `0x460a4a` ≤ `0x1c00000`（余 24,769,974 B ≈ 23.6 MiB / 84%）。
- 布局安全：`data 0x4606d6` 远小于 `0x1bffc8c` 与 mtd9 `0x1bfff34`；`off_strings 0x460848` 位于 mtd9 范围内（`0x2900000+0x460848=0x2d60848` < 0x4500000）。

**flags / tclinux_info**
- flag-A：`00×12 842a3990` + 496×`FF`；CRC 独立复算；与 stock mtd1[:16] 相同；512K pad sha `28c910a5…` == stock mtd1/mtd2。
- flag-B：`01 01 00×10 de01aa3f` + 496×`FF`；CRC 独立复算；512K pad sha `40e51ca7…` == `flash_plan` 期望。
- A 五元组（stock mtd3/mtd6）：`0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a`（不变）；
- **B 五元组（新）**：`0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4606d6` == lead 给值；完整 `tclinux_info=0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a,0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4606d6`。

### 2.3 `KernelB.bin` 变化溯源（强证据）
- 取新 `KernelB.bin`，把 `0x54` 改回旧值 `0x402386` 并按 `~crc32(FIT)` 重算 `0x0c` CRC → sha256 = **`ac28bddf86770f46f76ad908228178ce452cc9ddfbdbcc910b0ff7427c60c8ba`**，与上轮旧 `KernelB.bin` 完全相同。
  → 新 `KernelB.bin` 相对旧产物**仅 `0x54` rootfs_len 与 HDR2 CRC 两处变化**；FIT（fdt@1=新 dtb 未变；kernel@1 lzma=同 Image）完全未变。
- 交叉验证：用 `x3_image_pack.py` 同参数（lzma1 8MiB/lc3 lp0 pb2/BT4/nice128）对 `out/build/Image` 重新压缩，结果与 FIT `kernel@1` 的 lzma 字节**逐字节相同**（3,788,603 B）→ pack 的压缩确定性成立，也为上一条提供支撑。
- `Image`/`dtb` 与构建树 `KDIR/Image`/`KDIR/image-…dtb` 一致；`KDIR/Image` mtime 仍 19:14（增量构建未重建正常内核，wpad 只影响 rootfs/initramfs）；`linux-6.18.54/arch/arm/boot/Image` 现为 **26,265,568 B**（initramfs 变体，勿用；见 P2-2）。

### 2.4 构建树 / bin / sysupgrade 交叉核对
- `bin/targets/.../sha256sums` 7 项全部实算通过：config.buildinfo `c9c7…`、feeds `fff7…`、initramfs `210dc01c…`（新，含 wpad）、sysupgrade `1f4bc764…`（新）、manifest `1ea74f88…`、profiles `ccdd74f8…`、version `280e…`；`out/build/openwrt-sha256sums.txt` 与 `bin/sha256sums` 逐字节相同。
- 新 `leishen_sr3101fa-kernel.bin`（3,768,244 B，sha `608b8f6a…`）：`kernel-1` lzma 解压 → `a7814940…` == out Image；`fdt-1` == out dtb；`load/entry=0x80088000`。
- 新 `sysupgrade.bin`（8,651,039 B）：前缀 == kernel.bin；0x00 填充至 `0x3a0000`；`[0x3a0000, 0x3a0000+0x4606d6)` == **新 root.squashfs**；其后 0xFF 填充 + metadata（260,681 B tail）。与旧布局规律一致（旧 8,126,751 = 0x3a0000 + 4,203,398 + 122,265）。
- `out/build/openwrt-sha256sums.txt` 中只有 manifest 被复制到 out（其余 6 个在 `bin/`，已实算核对）；`README`/`说明.txt` 说明 `openwrt-sha256sums` 为上游清单（P2：未单独纳入 `build/SHA256SUMS.txt`）。
- `x3_verify_out.py --outdir out --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb` → **PASS**，输出与独立校验器一致（`B tclinux_info five: ['0x39f1b4','0x1f04','0x39cf3b','0xcc','0x4606d6']`；`KernelB: HDR2 total=0x39f2b4 crc=0x213d7d9 fit_total=0x39f1b4 koff=0x1f04 klen=0x39cf3b image=12634080`；`RootfsB: total=0x460a4a off_strings=0x460848 data_off=0xcc data_len=0x4606d6 bytes_used=4589270`）。
- 本地 `x3_flash.check_local_images('out')` 实跑通过：`kern_fit=3797428, kern_len=3788603, rootfs_len=4589270, rootfs_total=4590154`；`KernelB.pad`/`RootfsB.pad` sha 与 lead 值一致。

### 2.5 未覆盖/残余（打包层）
- `bootm` 对 `hash@1`/`load/entry`/config 的实际校验与内核启动仍未实测（离线结构成立 + trailer 就位；需上机）。
- 与 stock 相同：U-Boot 末尾 trailer 读会覆盖 `dst+FIT_total+0x100` 的 rootfs 头（scratch，先已提取 info）；新镜像同理（rootfs 头 0x39f2b4 ∈ `[0x39ee3f,0x39f63f)`），无害（上轮已论证，未变）。
- `x3_image_pack.py` 未改（18:37）；`pack` 未重跑；以上结论均来自独立解析 + 与旧产物重建比对。

---

## 3. ③ 闭环核对

### 3.1 audit_4 P1 / §4.3 / P2

| 项 | 状态 | 证据/残留 |
|---|---|---|
| **P1-1** `port_build` Image 路径 | **关闭**（残留 P2） | `port_build.md:48` 已改为 `build_dir/target-*/linux-airoha_en7523/Image`（12,634,080 B，a781…），并明确警告不要用 `arch/arm/boot/Image`；DTB/rootfs 路径、`KDIR` 说明正确。**新残留**：警告里 `arch/arm/boot/Image` 写成 "25,216,992 B"（wpad 重建后现为 **26,265,568 B**）；同句 "`KDIR/vmlinux`（59,760,260 B）" 不准确（`KDIR/vmlinux` = 12,634,080 B raw；59,760,260 B 是 `vmlinux.debug` 调试 ELF）→ P2-2。 |
| **P1-2** wpad | **关闭**（残留 M1 范围说明） | manifest/apk lists/config/rootfs 均含 wpad-basic-mbedtls；`/usr/sbin/wpad` + hostapd/wpa_supplicant 软链 + 依赖库 + init/rc.d + hostapd.uc + wifi-scripts/hotplug 就位；`README §4`/`port_build §2.3/§3` 已记录；`port_build §4 WiFi` 未提"wpad 已装、M1 不预置 SSID"（README 已写）→ P2-3。 |
| **P1-3** `check_local_images` squashfs 断言 | **关闭** | `tools/x3_flash.py:113-116` 已断言 `bytes_used==data_len`、`block_size==0x40000`、`compression==4`（xz）；另含 `len(im)>=4MB`、load/entry、hsqs、sha1、HDR2 rlen。**残留**：`flash_plan.md:86` "已知小项"仍说"可再加 Image 最小尺寸、squashfs 压缩/block/bytes_used 断言"（已实现，文案过时）→ P2-3。 |
| §4.3-1 `boot_format:14` 0x10B | **关闭** | 已改 "写 16 B（0x10 字节）"。 |
| §4.3-2 `boot_format:157` mtd8 204B | **未改** | 仍写 "mtd8 204B 无 mtdblock"；实际 `mtdblock8` 存在但 0 扇区（audit_3 已指出）→ P2-3。 |
| §4.3-3 `boot_format:170` "建议再收紧 0x1bffc8c" | **未改** | 工具早已按 0x1bffc8c 强制校验；文案过时 → P2-3。 |
| §4.3-4 `RE_X3:31` 21010? | **关闭** | 已改 `BL31(LZMA@0x21000)`。 |
| §4.3-5 `RE_X3` CRC 措辞 | **未统一** | `RE_X3:19/53/104` 仍 "byte-swapped/小端存"；`boot_format:71` "大端"；数学等价，仅措辞 → P2-3。 |
| §4.3-6 `flash_plan:77` "华 SSH" | **关闭** | §7 已重写；全文无 "华"。 |
| §4.3-7 root 口令首启写入说明 | **未加**（低） | `port_build §2.3` 仍只写 hash；rootfs `/etc/shadow` 为默认空、首启由 99_x3_setup 写入（正常 OpenWrt 做法，README 未细说）→ P2-4 低。 |
| P2-2 SHA256SUMS 覆盖/测试文件 | **部分关闭** | 新增 `out/build/SHA256SUMS.txt`（5 项，校验通过）；`out/SHA256SUMS.txt` 6 项 + `说明.txt` 说明测试文件；测试文件仍在 `out/`（已文档化为辅助文件）；`build/SHA256SUMS.txt` 未含 `openwrt-sha256sums.txt`、`说明.txt`/README 未提 build 校验和 → P2-4 低。 |
| P2-3 postcheck 采集项 | **基本关闭**（见 P1-A/P1-B） | `postcheck --mode openwrt` 已采集 cmdline/uname/version/mtd/ip/MAC/mounts(overlay/rom/tmp/root/squashfs)/`/etc` 可写/mtd1ro/2ro 设备与 sha/ieee80211/dmesg；但 `ip -br a` 失效（P1-B）、`auto` 失效（P1-A）、只打印不判定（P2-4）。 |
| P2-4 其它低项 | **部分** | `download_to_x3` 对 flag 文件仍未比主机 sha（写后整分区读回兜底）；`write_partition` 仍 `WRC=$?` 取 sync 返回码（读回兜底）；`rootfsA/B` 无 unit name 未改（无害）；`Image` ARM 校验未入工具。 |

### 3.2 audit_5 F1–F8（对照 19:51 版 `x3_flash.py` + 19:49 版 `flash_plan.md`）

| # | 状态 | 核对证据 |
|---|---|---|
| F1 preflight bootflag 正则 | **关闭** | `bool(re.search(r'kernel\s+0', bf))`（`x3_flash.py:157`）→ 对 `kernel    0` 成立；`MemFree:\s+` 同。小项：仅断言 `kernel 0`，未断言 `rootfs 0/app 0`（stock A 当前均 0；cmdline `bootflag=0` 另查）→ P2-4 低。 |
| F2 postcheck ping → TCP | **关闭** | 已无主机 ICMP；`wait_port([22],90)`（openwrt）/`wait_port([80,23],90)`（stock/auto）；`tcp_open` 用 `socket.create_connection`。 |
| F3 重启后 telnet 关闭 | **关闭** | `flash_plan §7` 首条明确说明（web 后门 URL/key、每次 reboot 关闭）；`X3()` 首次直连失败才 `enable_telnet()`；`postcheck --mode stock`、`rollback` telnet 分支自动开后门。 |
| F4 overlay 判据 | **关闭** | `flash_plan §7` 已改：overlayfs on `/`（upper=/tmp/root/upper、lower=/rom）、`/rom` squashfs、tmpfs on `/tmp/root`、dmesg `mount_root: no usable overlay filesystem found, using tmpfs overlay`、`touch /etc/_t`；`postcheck` 打印 mounts grep + `/etc` 写测试。 |
| F5 postcheck 采集 | **关闭** | `--mode openwrt` 已采 dmesg、/etc 可写、mtd1ro/2ro 存在+sha、mtdblock1/2、MAC、overlay mounts、ieee80211；`--mode auto` 问题见 P1-A。 |
| F6 用户签字项 | **关闭** | `flash_plan §8` 6 条签字项 + 执行人/时间窗口/机主确认栏（含 stockB 残余风险、tmpfs overlay 首启单点）；`README` 引用 §8。 |
| F7 rollback OpenWrt | **关闭** | 重写：SSH 优先；`wget`/`uclient-fetch`/`/fhrom/bin/wget` 三选一下载 `flag-A.bin`；`dd bs=512 count=1 conv=notrunc` 写 mtdblock1/2；**双 sha**（`out.count(SHA_A_FLAG_FULL) >= 2`）；**无 `od`**；telnet 分支 `X3()` 包 `try/except`（`run_cmd` 返回 `None,'ERR'`→`sys.exit` 明确中止，不再 traceback）；`--reboot` 分支分别处理。已核：OpenWrt 无 `od`、有 `wget→uclient-fetch`（支持 `-q -O`）、有 `sha256sum/dd/sync`；stock 有 `/fhrom/bin/wget`（preflight 已实测 `-q -O`）与 `sha256sum/dd/sync`。 |
| F8 健壮性 | **部分** | ① `auto` 仍误判（P1-A）；② `spin` 无 HTTP 预检（flash 下载后逐文件对主机 sha，失败即停；`stage1`/`stockB` 仅判非空但有读回兜底）；③ `rollback` 在 SSH 分支 `sha256sum` 失败（rc≠0）会落入 telnet 分支，OpenWrt 下最终 `sys.exit('ABORT: rollback verification failed')`——若 flag 已写但 mtd1ro/2ro 缺失，提示未说"flag 可能已写"（低；mtdXro 按内核 mtdcore 自动创建，风险低）→ P2-4。 |

### 3.3 其它
- audit_2/3 关闭项保持；audit_5 的 F1–F7 修复未引入新写路径：写 flash 仍只 `mtdblock7/10/2/1`，每次写后 `/dev/mtdXro` 整分区 sha；flag 顺序 stage1=flagB only；flash=KernelB→RootfsB→flagB→flagA；rollback=flag-A 512B→1→2→双 sha；`stockB` 仍要求 B 槽镜像 stock 才允许。本轮未发现任何可能误写 A 槽的新增路径。
- `preflight` 设备侧未由本审复跑（只读约束）；其"唯一设备侧写入"为 18B `/tmp/_t` 并 `rm`，以及若 telnet 已关闭则 `X3()` 会自动 GET web 后门开启 telnetd（RAM 状态，不写 flash）——runbook 称 preflight "只读"指不写 flash，建议文案注明"若 telnet 未开，preflight 会自动开后门"（P2）。

---

## 4. 问题清单（本轮）

> 无 P0；无阻塞"镜像/产物"或"刷写/回退主路径"的缺陷。以下 P1 均为**首启验收工具/runbook** 级别。

| 编号 | 级别 | 问题 | 证据 | 修复（<10 行/处） |
|---|---|---|---|---|
| **P1-A** | **P1（验收脚本/runbook）** | `postcheck --mode auto`（也是 `postcheck` 默认）在 **OpenWrt 下必失败**：代码先 `p=wait_port([80,23],90)`；OpenWrt 无 uhttpd（manifest 无 uhttpd/httpd/luci）、无 telnetd → 90s 后 `port 80/23: CLOSED` + `sys.exit(1)`，即使 22 端口正常。`flash_plan.md:39` 仍写"`postcheck --mode openwrt`（或 auto）：ping 通、SSH 可登录"（"或 auto"错、"ping 通"过时——postcheck 已无 ping）。显式 `--mode openwrt` 正常（`wait_port([22])`→SSH→采集）。 | `x3_flash.py:354-395`；manifest 无 uhttpd/telnet；`flash_plan.md:39` | ① `postcheck`：`auto` 先探 22（或 `wait_port([22,23,80])`，任一开即继续：22 且 23 关→openwrt；80/23 开→stock）；② `flash_plan.md:39` 改"`postcheck --mode openwrt`（必须；TCP 22 可连、SSH 可登录）"，删"（或 auto）/ping 通"；③ 可选：`postcheck` openwrt 分支加 `PASS/FAIL` 汇总并按结果 `sys.exit`。 |
| **P1-B** | **P1（验收工具/runbook）** | **OpenWrt 的 `/sbin/ip` 是 BusyBox 1.38 `ip`，不支持 `-br`**：`ip_parse_common_args` 仅接受 `oneline/family/4/6/0` 选项（无 OpenWrt busybox patch）；`ip -br a` → `bb_show_usage()` 退出 1、无地址输出 → `postcheck --mode openwrt` 的 IP 段为空；`flash_plan.md:39/51/81` 仍写 `ip -br a`。Stock 分支有 `\|\| ifconfig` 回退（stock 有 ifconfig）；OpenWrt rootfs 也有 `/sbin/ifconfig` 但 openwrt 分支未用。注：postcheck 已先 `wait_port(22)`+SSH 成功，实际上已证明 `192.168.1.13` 可达，故**不阻塞**；但"ip -br a 见 br-lan 192.168.1.13"的验收步骤按现文案会失败/看不到。 | BusyBox 1.38 `networking/libiproute/ip_parse_common_args.c:98-115`（build 树源码）；OpenWrt rootfs `/sbin/ip -> ../bin/busybox`、manifest 仅 busybox；`x3_flash.py:368`；`flash_plan.md:39,51,81` | ① `x3_flash.py` openwrt 命令中 `ip -br a` → `ip addr`（或 `ip -4 addr; echo ---; ifconfig 2>/dev/null`）；stock 分支保留 `\|\| ifconfig` 回退；② `flash_plan` 三处 `ip -br a` → `ip addr`/`ifconfig`（并注明 busybox 无 `-br`）。 |
| P2-1 | P2（文档） | `reports/README.md:20` 写 audit_5 "见 `RE_X3.md` §12"，但 `RE_X3.md` 只有 §1–§11（末尾 §11；19:51 版无 §12）。 | `grep '^## ' RE_X3.md`；`README.md:20` | 在 `RE_X3.md` 补 §12（audit_4/5 终审记录）或把 README 指向 `audit_5.md`/本 addendum。 |
| P2-2 | P2（文档） | `port_build.md:48` 两处尺寸不准确：① 警告中 `arch/arm/boot/Image` 写 "25,216,992 B"——wpad 重建后为 **26,265,568 B**（19:54:03）；② "`KDIR/vmlinux`（59,760,260 B）"——`KDIR/vmlinux` 实为 **12,634,080 B** raw（与 Image 仅差 `.notes`，8e11…），59,760,260 B 是 `vmlinux.debug` 调试 ELF；另 `linux-6.18.54/vmlinux` 现 73,940,612 B。`port_build.md:59` "构建状态：见 /tmp/x3_build.log（本文件会随构建结果补记）"未更新（应记 `BUILD3_RC=0`、`/tmp/x3_build3.log`、最终 sha）。 | `stat`：KDIR/{Image,vmlinux,vmlinux.debug,root.squashfs}、linux-6.18.54/{vmlinux,arch/arm/boot/Image}；`port_build.md:48,59` | 改文案：`arch/arm/boot/Image` 约 25–26 MB（本次 26,265,568 B，initramfs）；`KDIR/vmlinux` 12,634,080 B（raw；调试 ELF 为 `vmlinux.debug` 59,760,260 B）；补构建状态（两轮构建：`x3_build.log` 19:31、`x3_build3.log` 19:54，均 RC=0）。 |
| P2-3 | P2（文档残留） | ① `flash_plan.md:86` "已知小项"说 `check_local_images` 可再加 Image≥4MB、squashfs 压缩/block/bytes_used——**已实现**（`x3_flash.py:105,113-116`），文案过时；② `flash_plan.md:52` "进 OpenWrt 后 WiFi 没起…WiFi 为 M1 次优先"未提 wpad 已装/M1 不预置 SSID；③ `boot_format.md:157` "mtd8 204B 无 mtdblock"、`:170` "建议再按 0x1bffc8c 收紧"（已收紧）；④ `RE_X3.md:19/53/104` CRC "byte-swapped/小端存" 未统一；⑤ `port_build.md §4 WiFi` 未提 wpad/不预置 SSID；⑥ `README`/`out/说明.txt` 未提 `out/build/SHA256SUMS.txt`（且未含 `openwrt-sha256sums.txt`）。 | 见各文件行号 | 一次性文档小修（可选；不影响产物）。 |
| P2-4 | P2（低风险/健壮性） | ① `postcheck --mode openwrt` 不按结果 `sys.exit`（SSH 失败/项不符仍退出 0，靠人看）；② `preflight` 仅断言 `kernel 0`，未断言 `rootfs 0/app 0`；③ `rollback` 在 SSH 分支 `sha256sum` 失败落入 telnet 后报 "verification failed"，未提示"flag 可能已写、请手动 reboot"；④ `download_to_x3` 对 flag 文件未比主机 sha（整分区读回兜底）；⑤ `preflight` 若 telnet 关闭会自动开后门（"只读"指不写 flash），runbook 未注明；⑥ rootfsA/B unit name 仍 2 条 dtc warning。 | 代码/文档 | 可选改进；不阻塞。 |
| P2-5 | P2（范围） | M1 不预置 WiFi 配置（`/etc/config/wireless` 不存在）；wpad/hostapd 仅静态核对（NEEDED 库、软链、init、hostapd.uc 均在），**实际 probe/AP 未在设备验证**；`postcheck` 只 `ls /sys/class/ieee80211`。 | §1.3 | 属 M1 范围/首启观察项；若要在 M1 验 AP，首启后 `wifi config && wifi up` 再配 SSID（文档已写"可首启后配置"）；建议 `flash_plan §7` 补一句命令。 |

---

## 5. 最终结论

- **镜像/产物：PASS。** 新 rootfs（wpad）、新 `out/` 全部产物、HDR2/FIT/rootfs 头/strings/data@0xcc/lzma/sha1/flag/容量/`tclinux_info`/U-Boot 读取语义——独立复算 **91/91 PASS**；与 lead 给的全部 sha/尺寸/五元组一致；`KernelB.bin` 变化可精确溯源为 `rootfs_len`+CRC；OpenWrt 自身 FIT/sysupgrade/manifest/config 交叉一致；`x3_verify_out.py` PASS；本地预检（`check_local_images`）通过；`out/SHA256SUMS.txt` 6/6 与 `out/build/SHA256SUMS.txt` 5/5 校验通过。
- **脚本/门禁：audit_4 P1-1/2/3 关闭；audit_5 F1–F7 关闭；audit_3 P0-A/B/C 保持关闭（P0-C 已由 §8 签字项落地）。** 未发现新的误写 A 槽路径。
- **可上机判定：可以给出"镜像/产物 PASS，可上机"**，条件/建议：
  1. 用户按 `flash_plan.md §8` 逐条书面确认（无串口/无自动回退/stockB 残余风险/tmpfs overlay 首启单点）；执行时间窗口确认。
  2. 按 §7 顺序：`preflight`（应 17 项 chk + 本地检查全 PASS；lead 已报 PASS，本审未复跑设备侧）→ `write-test`（可选）→ `stage1-flag --reboot` → `stockB --reboot` → `postcheck --mode stock`（**显式 `--mode stock`；auto 仅 stock 可用**）→ `rollback --reboot` → 确认回 A 且 `mtd1ro=mtd2ro=28c910a5…` → `flash --reboot` → `postcheck --mode openwrt`。
  3. **首启验收务必显式 `postcheck --mode openwrt`**（不要用默认/auto，见 P1-A）；IP 确认用 `ip addr` 或 `ifconfig`（不要用 `ip -br a`，见 P1-B）；SSH 22 端口能连本身已证明 `192.168.1.13` 可达。
  4. **建议**（非硬阻塞）：刷前用 5 分钟修 P1-A/P1-B（`x3_flash.py` 2 处 + `flash_plan` 4 处文案），使 runbook 可"照抄执行"；P2 文档项可一并清理。
- **若把"验收工具输出必须与 runbook 完全一致"视为门禁**：则先修 P1-A/P1-B 再执行；镜像本身无需重建/重打包。

---

## 6. 未核 / 限制

1. 未对 X3 做任何设备操作（含 `preflight` 设备侧、`postcheck`、telnet/SSH 查询）；`preflight`/`stockB`/`rollback`/`postcheck` 的实际设备行为为静态核对 + lead 报告（preflight PASS）；`check_local_images` 本地部分已实跑。
2. 未在设备验证：stockB 切槽、OpenWrt 首启（overlay/网络/SSH/mt7530/PCIe/mt7915e probe/wpad AP）、`rollback` SSH 写 flag、U-Boot 对 `hash@1` 的实际校验、NAND 12 分区重叠注册、tclinux_info 在 cmdline 中的实测值。
3. wpad：仅静态核对（二进制/软链/NEEDED 库/init/rc.d/ucode/wifi-scripts/hotplug/包清单）；ARM 二进制未执行；AP 不预置配置，实际起停未测。
4. P1-A 的 "auto 必失败" 由代码路径 + manifest（无 80/23 服务）推出，未在 OpenWrt 实机执行 `postcheck`；P1-B 的 "`ip -br a` 失败" 由 BusyBox 1.38 源码（无 `-br` 选项、无 OpenWrt busybox patch）推出，未在 ARM busybox 上实跑；两者置信度高。
5. 未重跑构建/打包；`KernelB.bin` 变化用"回退 rlen+CRC 重建旧 sha"证明；`RootfsB`/`sysupgrade`/`root.squashfs` 用独立解析 + 构建树/ bin 交叉证明；可复现构建（`SOURCE_DATE_EPOCH` 等）未核。
6. 未核 `upgrade_format.md`/`feasibility_mainline.md` 正文与文末注记是否全部同步；未核 `x3_image_parse.py`；未逐条复核 `RE_X3.md` 全文；未核 `wifi-scripts` 在无 wireless 配置时的具体热插拔时序。
7. 本轮只读且未改任何既有文件；快照时间 20:04:20（`out/` 与 `tools/`/`reports/` 关键文件 sha 已记录于 §2.1 与下方命令；若此后产物再变需重算）。

---

## 7. 独立验证命令摘要（可复核）

```bash
# 快照（20:04:20）
sha256sum out/KernelB.bin out/RootfsB.bin out/KernelB.pad out/RootfsB.pad out/flag-*.bin out/SHA256SUMS.txt \
          out/build/{Image,en7523-sr3101fa.dtb,root.squashfs,openwrt-*.manifest,openwrt.config,openwrt-sha256sums.txt,SHA256SUMS.txt}
# 期望：KernelB.bin 97c89e51…, KernelB.pad 8a5cb502…, RootfsB.bin 96203021…, RootfsB.pad 5924440d…,
#       root.squashfs daf2f3ad…, Image a7814940…, dtb 8bf2d220…, manifest 1ea74f88…, config 3a8fe180…,
#       openwrt-sha256sums 42f81c77…, build/SHA256SUMS 52b73152…
(cd out && sha256sum -c SHA256SUMS.txt)             # 6/6 OK
(cd out/build && sha256sum -c SHA256SUMS.txt)       # 5/5 OK
# bin 7 项 / manifest / config：与 openwrt-sha256sums.txt、.config 对照（全部一致）

# 独立校验器（自写，不复用实现方代码）
python3 /tmp/audit4/final_check2.py                 # RESULT: PASS (91 PASS / 0 FAIL)
python3 tools/x3_verify_out.py --outdir out --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb   # PASS
python3 -c "import sys;sys.path.insert(0,'tools');import x3_flash;print(x3_flash.check_local_images('out'))"

# 新 rootfs
LD_LIBRARY_PATH=…/squashfs-tools-bin/usr/lib… unsquashfs -s out/build/root.squashfs   # xz/262144/bytes_used=4589270/855 inodes
unsquashfs -d /tmp/audit4/rootfs2 out/build/root.squashfs                             # 568 files/88 dirs/198 links; rc=2 仅 /dev/console
diff <(cd /tmp/audit4/rootfs && find . -type f -o -type l | sort) <(cd /tmp/audit4/rootfs2 && find . -type f -o -type l | sort)
# → 仅 7 个 wpad 文件新增；99_x3_setup/authorized_keys/02_network/shadow/config/*/preinit/config_generate 全部 cmp SAME
readelf -d /tmp/audit4/rootfs2/usr/sbin/wpad | grep NEEDED   # 11 个库，rootfs 内均存在
# manifest 110 == apk lists 110；CONFIG_PACKAGE_wpad-basic-mbedtls=y

# KernelB 变化溯源
# 新 KernelB.bin 的 0x54 改回 0x402386、重算 HDR2 CRC → sha256 == 旧 ac28bddf86770f46f76ad908228178ce452cc9ddfbdbcc910b0ff7427c60c8ba
# 用 x3_image_pack 同参数重压 Image → 与 FIT kernel@1 lzma 逐字节相同（3,788,603 B）

# build/bin 交叉
# kernel.bin(608b8f6a…, 3,768,244)：kernel-1 解压 == Image；fdt-1 == dtb
# sysupgrade(8,651,039)：kernel.bin + 0x00 至 0x3a0000 + root.squashfs(daf2…) + tail
# KDIR/{root.squashfs= daf2…, Image= a781…, image-…dtb= 8bf2…}；KDIR/vmlinux 12,634,080(8e11…)；vmlinux.debug 59,760,260；
# linux-6.18.54/{vmlinux 73,940,612, arch/arm/boot/Image 26,265,568}

# 文档/工具核对
# x3_flash.py:157 re.search(r'kernel\s+0')；113-116 squashfs 断言；284-325 rollback（wget/uclient-fetch/fhrom wget + 512B + 双 sha + 无 od）；
# 354-395 postcheck；flash_plan.md §7/§8；port_build.md:48/59；README.md:20；boot_format.md:14/157/170；RE_X3.md:19/31/53/104
# BusyBox 1.38: networking/libiproute/ip_parse_common_args.c:98-115 → 仅 oneline/family/4/6/0；rootfs /sbin/ip -> ../bin/busybox
```

**最终一句话：镜像/产物 PASS（91/91 独立断言），audit_4 P1 与 audit_5 F1–F7 已闭环，可上机；刷前建议顺手修 P1-A（`postcheck` auto）与 P1-B（`ip -br a` → `ip addr`/`ifconfig`），或执行时严格用 `postcheck --mode openwrt` 并手工以 `ip addr`/`ifconfig` 核对 192.168.1.13。**
