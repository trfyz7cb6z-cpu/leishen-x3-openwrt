# M3h 交付镜像 / 产物 / 打包 —— 独立审核报告

- 审核员：audit-m3h-image（独立子代理）；只读：**未接触路由器、未刷写、未修改任何交付文件**；仅写本报告（另在 `/tmp` 下做了临时重打包/解包校验，未动工作区）。
- 审核时间：2027-01-01 03:5x–04:1x（Asia/Shanghai）；被测对象 = `x3-owrt/out/`（M3h，B 槽）+ `m3-work/` 打包输入 + `patches-m3d/` + 归档 `02-…/` + zip。
- 目录约定：`W=<workspace>`；`A=<archive>`（`A/02-…` = `A/02-逆向与移植资料（报告+工具+镜像）`）。
- 使用的工具：`x3-verify/tools/x3_verify_out.py`、`x3-owrt/tools/x3_image_pack.py`（重打包复现 + `parse_*`）、`openwrt/staging_dir/host/bin/unsquashfs4`（`-s/-ll/-cat`，只读）、`arm-openwrt-linux-muslgnueabi-{readelf,nm,objdump}`、`sha256sum`、`patch --dry-run`、`git`、Python `zipfile`。

## 1. 结论（TL;DR）

| 项 | 判定 |
|---|---|
| **镜像本体**（KernelB.bin/.pad、RootfsB.bin/.pad、flag-A/B、out/SHA256SUMS.txt） | **PASS / GO** —— 与"实际刷入的 pack"逐字节相同；且可由 `out/build/Image(b8786a1b)` + `out/build/en7523-sr3101fa.dtb(6640028f)` + `m3-work/m3h/root.squashfs(bce7bde0)` + stock 模板 `mtd7/mtd10` **逐字节重打包复现**（含 4 个 pad、flag、SHA 6/6）。 |
| **交付包文档/校验记录/归档导读** | **NO-GO-with-fixes** —— 有 5 项 P1（自校验 SHA 失败、verify.log 是旧包、README 尾部仍是旧版块、归档"先看这里"与`02/【说明】`仍写当前 = M3c/M3e）、11 项 P2、13 项 P3。 |
| **P0（镜像错误/不可启动/刷错包）** | **0 项** |

发现计数：**P0 = 0，P1 = 5，P2 = 11，P3 = 13**（H1–H29，见 §3/§4）。
一句话：**镜像是对的，交付说明/校验记录还是"半旧"的**；A1（`out/build/SHA256SUMS.txt`）与 A2（`out/verify.log`）是改动最小、收益最大的两处，建议先修。

---

## 2. 复算与独立验证（PASS 证据）

### 2.1 交付文件 sha256（实测）

```
$ cd W/x3-owrt/out && sha256sum KernelB.bin RootfsB.bin KernelB.pad RootfsB.pad flag-A.bin flag-B.bin README-M3.txt 说明.txt build.log pack.log verify.log
20c224bb2e17878367ec8b7172d52e20257bb3e083dad703ab6661e06bfa9847  KernelB.bin       (4,537,264 B = 0x453bb0)
503a8c705f54171f29d59fc7728e3147cb99fe035f6feae6e0a4ff503ab1dd80  RootfsB.bin       (6,093,246 B = 0x5cf9be)
dae3ec306c151880fa9087e458f690d6a265ea165824b177e0294488d1f0800b  KernelB.pad       (5,242,880 B)
91739697929ed30bdc236d3b81ff9586632dc1dd7adb85354e37827c7550644e  RootfsB.pad       (29,360,128 B = 0x1c00000)
250e4347b5fa7a7bc13aee74303f2a05e41f185598d8a4c1a8bd70c712e9a8ba  flag-A.bin
c5f38437e03669cd5a9840e6b646747c64b1cb4cd4da6259c62258c4e493847d  flag-B.bin
```
`out/SHA256SUMS.txt` 逐项 `sha256sum -c` → **6/6 OK**；6 个值与题目给出的 M3h 目标值完全一致；`out/`、`m3-work/m3h-ipv6nat/pack/`、归档 `A/02-…/out/`、zip 内 `out/` 四处的这 6+1 个文件全部同哈希（见 2.10）。

### 2.2 独立运行校验器 + 五元组复算 + FIT/HDR2 字段

```
$ python3 x3-owrt/tools/x3_verify_out.py --outdir x3-owrt/out --image x3-owrt/out/build/Image --dtb x3-owrt/out/build/en7523-sr3101fa.dtb
B tclinux_info five: ['0x453ab0', '0x6d5c', '0x44c9de', '0xcc', '0x5cf64a']
KernelB: HDR2 total=0x453bb0 crc=0x18fc7642 fit_total=0x453ab0 koff=0x6d5c klen=0x44c9de image=14778880
RootfsB: total=0x5cf9be off_strings=0x5cf7bc data_off=0xcc data_len=0x5cf64a bytes_used=6092362
flags: B=010100000000000000000000de01aa3f A=000000000000000000000000842a3990
sha256 KernelB.pad=dae3ec30… RootfsB.pad=91739697…
RESULT: PASS
```
- **五元组 = `[0x453ab0,0x6d5c,0x44c9de,0xcc,0x5cf64a]`**，与题目/文档一致（`tclinux_info[0]`=FIT total、[1]=kernel data_off、[2]=kernel data_len、[3]=rootfs data_off、[4]=squashfs len）。
- 用 `x3_image_pack.parse_kernel/parse_rootfs` 独立复算的完整头字段：

| 字段 | KernelB.bin | RootfsB.bin |
|---|---|---|
| HDR2 magic / total / crc | `HDR2` / `0x453bb0` / `0x18fc7642` | — |
| HDR2 version / klen / rlen | `7.3.267.0_v000` / `0x44c9de`(4,508,126) / `0x5cf64a` | — |
| FIT magic / total | `d00dfeed` / `0x453ab0` | `d00dfeed` / `0x5cf9be` |
| off_struct / size_struct | `0x38` / `0x453858` | `0x38` / `0x5cf784` |
| off_strings / size_strings | `0x453890` / `0x6c` | `0x5cf7bc` / `0x4e` |
| FIT tail pad | `0x1b4` | `0x1b4` |
| kernel@1 data_off / len | `0x6d5c` / `0x44c9de` | — |
| fdt@1 data_off / len | `0xf4` / `0x6bef` (=27,631) | — |
| load / entry | `0x80088000` / `0x80088000` | — |
| filesystem@1 data@ / len | — | `0xcc` / `0x5cf64a` |
| hash@1 (sha1) | kernel lzma sha1 | `bf667ef8c87d8a7e5223b2f4d849280dd823fcb5`（= squashfs sha1，校验通过） |
| bytes_used | — | 6,092,362 = data_len ✓ |

- `x3_verify_out.py` 的 U-Boot 读取模拟全部通过：KernelB `fdt@1`/`kernel@1` `data` 属性、rootfs `filesystem@1` `data` 落在前 `0x800` 内、lzma 自校验、hash@1、HDR2 CRC、rootfs `bytes_used` 一致。
- 同时对 `m3-work/m3h-ipv6nat/pack`（实际刷入目录）运行同一校验 → 完全相同输出、`RESULT: PASS`。

**FIT 头快照（题目要求）**：KernelB `FIT total=0x453ab0 / off_strings=0x453890 / strings size=0x6c / off_struct=0x38 / struct size=0x453858 / tail pad=0x1b4`；RootfsB `FIT total=0x5cf9be / off_strings=0x5cf7bc / strings size=0x4e / off_struct=0x38 / struct size=0x5cf784 / tail pad=0x1b4`；rootfs `data@0xcc`、`len=0x5cf64a`。

### 2.3 打包可复现（逐字节重打包，最强证据）

```
$ python3 x3-owrt/tools/x3_image_pack.py pack \
    --image x3-owrt/out/build/Image --dtb x3-owrt/out/build/en7523-sr3101fa.dtb \
    --squashfs m3-work/m3h/root.squashfs \
    --tpl-kernel x4-re/x3_dump/mtd7.bin --tpl-rootfs x4-re/x3_dump/mtd10.bin \
    --outdir /tmp/x3_audit_repack
kernel: {'fit_total': 4537008, 'hdr2_total': 4537264, 'klen': 4508126, 'rlen': 6092362, ...}
rootfs: {'total': 6093246, 'data_len': 6092362, 'data_off': 204, 'off_strings': 6092732, 'pad': 436}
KernelB sha256: 20c224bb…   RootfsB sha256: 503a8c70…
对比 /tmp/x3_audit_repack 与 W/x3-owrt/out：
SAME KernelB.bin / RootfsB.bin / KernelB.pad / RootfsB.pad / flag-A.bin / flag-B.bin / SHA256SUMS.txt
```
→ 交付的 7 个 pack 文件 = `pack(Image b8786a1b, dtb 6640028f, squashfs bce7bde0, mtd7, mtd10)` 的确定性函数；模板 `mtd7` sha `c3aa8d8f…`（5,242,880 B）、`mtd10` sha `4709c3f2…`（29,360,128 B）；dtb 与 `m3-work/kernel-before-tc/image-en7523-sr3101fa.dtb` 同哈希 `6640028f…`。

### 2.4 KernelB 内嵌 Image / dtb、RootfsB 内嵌 squashfs

```
embedded Image sha b8786a1bf3f90b83208ab70d5d3bebcc529161e13978192fb98f19faa152631a  len 14778880
embedded Image == out/build/Image: True
embedded dtb sha 6640028f91f9c28af769fa8b7533b85d834869a9a5f9425624ade4ddfccd2a06
embedded dtb == out/build/dtb: True
embedded squashfs sha bce7bde0fbf537eaf1000eb41ca4d9c12413ae02d48901c44d2d8937247fffa1  len 6092362
== m3-work/m3h/root.squashfs True ; == out/build/root.squashfs True
```
→ KernelB.bin **确实包含 M3f/M3h 的 Image `b8786a1b`**（lzma 解压后与 `out/build/Image` 逐字节相等，非仅"字符串像"）；RootfsB 内嵌 squashfs = `m3-work/m3h/root.squashfs` = `out/build/root.squashfs`。

### 2.5 Rootfs 内容、两新文件、权限、与 M3e 的差异

- `diff -rq m3-work/m3e-rootfs m3-work/m3h-rootfs`（忽略悬空绝对符号链接的既有噪声）→ **仅 2 处新增**：
  `Only in m3h-rootfs/etc/sysctl.d: 80-x3-ipv6.conf`、`Only in m3h-rootfs/usr/lib/ucode: socket.so`。文件计数 **935 → 937**。
- `/etc/sysctl.d/80-x3-ipv6.conf`：**427 B**，sha256 `1f4b269c690c004f1dc808e1fdd5e67def999b86e8deb4c596a45521673ab495`，mode **755**，uid/gid root；末行为 `net.ipv6.conf.br-lan.accept_ra = 2`（前 4 行为说明注释）。
- `/usr/lib/ucode/socket.so`：**71,456 B**，sha256 `13f93bd8…`，mode **755**，root:root；`out/build/socket.so` 同哈希；`/tmp/ucode-lib/socket.so` 同哈希。
- 用 `unsquashfs4` 直接读交付 squashfs（只读，不落盘解包）：
  - `-ll` 列出 `…/etc/sysctl.d/80-x3-ipv6.conf`（427 B, `-rwxr-xr-x root/root`, 2027-01-01 03:21）与 `…/usr/lib/ucode/socket.so`（71,456 B, `-rwxr-xr-x root/root`, 2027-01-01 03:36）；总计 **937 普通文件 / 137 目录 / 222 符号链接 / 1 设备节点**，inodes=1297，与 m3e（935/1295）只差这 2 个文件。
  - `-cat` 读出的两个文件与 `m3h-rootfs` 源文件同 sha（`1f4b269c…` / `13f93bd8…`）→ pack 里确实带的是这两份字节。
- 权限/配置抽查：`/etc/config/wireless` = `out/build/wireless.x3.conf`（`f1d48382…`）；`authorized_keys` 600/88 B；`/root` 空；无 marker/测试残留（`find` 只命中既有的 `lib/preinit/70_initramfs_test`）；两新文件不在任何 apk `.list` 中（手工加文件，符合设计）。
- squashfs 超级块：creation time `2027-01-01 03:36:56`、xz/262144、`-Xbcj arm`、fragments 40、inodes 1297、ids 1 → 与既有 M3e 配方一致（但见 H8：这次没有落 mksquashfs 日志/命令）。

### 2.6 pad / flag / 容量

- `KernelB.pad` 5,242,880 = `KernelB.bin` + `0xFF × (0x500000−0x453bb0)`；`RootfsB.pad` 29,360,128 = `RootfsB.bin` + `0xFF × (0x1c00000−0x5cf9be)`；实测**前缀逐字节相等、尾部全 0xFF**（非仅长度对）。
- `flag-B.bin` = `0101` + 10×00 + `de01aa3f` + 496×0xFF；`flag-A.bin` = 12×00 + `842a3990` + 496×0xFF；CRC-32 校验通过（`crc_raw(d[:12]) == be32(d[12:16])`）；与 `x3_image_pack.flag_sector()` 一致；`x3_flash.py` 中 `SHA_FLAG_A_SECTOR=250e4347…` 与 `flag-A.bin` sha 一致。
- 容量：KernelB 4,537,264（<0x500000 余 **705,616**；<0x4E0000 尾部块余 **574,544**）；rootfs 数据 6,092,362（≤0x6fff34 余 **1,247,466**）；rootfs 结束绝对地址 `0x2900000+0x5cf9be = 0x2ecf9be` < `0x3000000`（rootfs_data 起点）余 **0x130642 = 1,246,786**。全部满足 pack 脚本内的硬限制。

### 2.7 内核：Image、config、patch、源码树

- `out/build/Image`：**14,778,880 B**，sha **`b8786a1b…`**（= M3f/M3h 目标；M3e 快照是 `953fb6db…` 14,778,880 B；m3g 实验是 `2e3b1dfe…` 14,780,032 B）。
- `out/build/kernel.config`（122,125 B，sha `7aa8eddc…`）：**`# CONFIG_VFP is not set`**（第 562 行；无 `CONFIG_VFPv3/NEON`）；与 `/tmp/kernel.config.m3f`、内核构建目录的 `.config.modules.save`、M3e 快照 `out-m3e-20261231/build/kernel.config` **四方同哈希** `7aa8eddc…`；与 m3g 的 `.config`（`CONFIG_VFP=y/VFPv3/NEON=y`，见 H13）不同。
- 交付 Image 的 `strings` 中 **无 "VFP support"**（m3g Image 有 1 处）；说明交付 Image 是"未开 VFP"的 M3f 构建，而非 m3g。
- `out/build/m3f-kernel.patch`（11,822 B，sha `9bebf783…`）：
  - 与 `patches-m3d/m3f-kernel.patch` 同哈希；与 `git -C m3-work/src/kernel-git diff` 输出**逐字节相同**（309 行、4 文件：`airoha_eth.c` 5±、`airoha_eth.h` 2±、`airoha_ppe.c` 155±、`airoha_ppe_debugfs.c` 1+）；
  - `patch -p1 --dry-run` 对**干净 HEAD**（`90c10c1bc` 的 4 个源文件）**干净通过**（rc=0）；`git apply --reverse --check` 对当前树通过（rc=0）→ 当前树 = HEAD + `m3f-kernel.patch`；
  - `m3e-kernel.patch` 同样能干净套到干净 HEAD（rc=0）；`m3f` 含全部 M3e hunk（`airoha_eth.c` 的 RX 合并行与 M3e 一致）。
  - 64B 口径：`PPE_ENTRY_SIZE 64`、`TB_CFG=0xEF403FB4`、`TB_BASE=foe+0x4000*64`、`sw=hash`、`npu_foe_commit` 仅 `PPE_ENTRY_SIZE==80` 时走（NPU 固件只认 80B）——**全补丁一致，无 80B 残留**（详见 §5）。
- 构建日志：`out/build.log`（6,512 B，sha `453c60b1…`）**= `/tmp/kbuild25.log`**（M3f 构建，`EXIT=0 2027-01-01T02:43:52`），与 m3g 的 `/tmp/kbuild26.log`（`VFP-format floating point maths (VFP) [Y/n/?] y`、`EXIT=0 03:22:54`）不同 → **交付的 build.log 不是 m3g 日志**（此项 PASS）。
- `m3-work/src/kernel-git`：HEAD `90c10c1bc`，`git status --porcelain` 仅 4 个 `M`、无未跟踪；`git diff | sha256sum` = `9bebf783…` = `m3f-kernel.patch`。

### 2.8 `socket.so` 技术核验（重点）

| 检查 | 结果 |
|---|---|
| 文件 | 71,456 B，sha `13f93bd8…`；`ELF 32-bit LSB shared object, ARM, EABI5`，`Type DYN` |
| ABI | `e_flags=0x5000200`（**soft-float ABI**）；`readelf -A` 无 `Tag_ABI_VFP_args`/`Tag_FP_arch`/NEON 标签 |
| VFP/NEON 指令数（ARM objdump `-d`+正则） | `socket.so` = **0**；`maofan-stun` = **233**（`Tag_FP_arch: VFPv3`、`Tag_Advanced_SIMD_arch: NEONv1`）→ 软浮点编译属实 |
| NEEDED | 仅 `libgcc_s.so.1`、`libc.so`（rootfs 均有：`libc.so` 557,759 B、`libgcc_s.so.1` 53,250 B） |
| 导出符号 | `uc_module_init`、`uc_module_entry`（与 ucode dlopen 模块约定一致） |
| 未定义 ucode 符号 | 39 个（`ucv_*`/`uc_vm_*`/`_ucv_string_get` 等）；在 rootfs `libucode.so.20261009` 中 **39/39 全部存在**（`nm -D --defined-only`，missing=0） |
| 运行时 ucode 同源 | rootfs `usr/lib/libucode.so.20261009` sha `71a442de…` **==** `/tmp/ucode-lib/libucode.so.20261009`（用 `/tmp/ucode-src` 现编）→ 模块与运行时同一 ucode 2026.12.13 源码树 |
| 源码同源 | `x3-owrt/openwrt/dl/ucode-2026.12.13~fda347dd.tar.zst` 内 `lib/socket.c` sha `d226f271…` **==** `/tmp/ucode-src/lib/socket.c` → 确为 ucode 2026.12.13 的 `lib/socket.c` |
| 用法 | `m3h-rootfs/usr/share/maofan/stun.uc`：`sock = require('socket')`（第 12 行），失败回退 `probe_via_ucode()`；`/usr/lib/ucode/socket.so` 在 ucode 默认模块目录 → 加载路径正确 |

### 2.9 IPv6 sysctl 的生效路径（功能前置核验）

- 交付 rootfs `/etc/init.d/sysctl`：`apply_defaults()` 先把 `default` 与所有现存接口 `accept_ra=0`，再依次 `sysctl -e -p /etc/sysctl.d/*.conf`；`rc.d` 中 `S11sysctl` **早于 `S20network`** → 冷启时 S11 阶段 `br-lan` 很可能还不存在（见 H14 的机制说明错误）。
- 关键补位：rootfs 有 `/etc/hotplug.d/net/00-sysctl`（M3e/M3h 同 sha `d2949927…`），对 `ACTION=add` 的设备按 `DEVICENAME` 从 `/etc/sysctl.d/*.conf` 过滤 `net\..*\.$DEVICENAME\.` 并 `sysctl -e -p -` → `br-lan` 被 netifd 创建（add 事件）时 `net.ipv6.conf.br-lan.accept_ra = 2` 会被应用。
- 结论：**修复在本镜像里能生效**（与设备实测 `accept_ra=2` + GUA 一致）；但文档写的机制（"S11 启动时应用"）不对，且没有冷启/二次重启后的复验记录（H14、H12）。

### 2.10 快照、各 pack、归档与 zip 对照

| 对象 | 实测 | 结论 |
|---|---|---|
| `x3-owrt/out-m3e-20261231/` | KernelB `970cf0e2…`(4,539,500)、KernelB.pad `71409a4f…`、RootfsB `c6818b02…`(6,072,110)、RootfsB.pad `fcadef48…`；`x3_verify_out` → five `[0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba]` PASS；`build/SHA256SUMS` 14/14 OK | **完整、M3e 值一致**（仅文档后来被更新，见 H21） |
| `m3-work/m3f-900/pack/` | KernelB `f19a0d13…`(4,537,264)、pad `60b25c2d…`、RootfsB `c6818b02…`、pad `fcadef48…`；five `[0x453ab0,0x6d5c,0x44c9de,0xcc,0x5ca3ba]`；PASS | **= M3f 预期值** ✓ |
| `m3-work/m3e/pack/` | KernelB `970cf0e2…`、RootfsB `c6818b02…`；five `[0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba]`；PASS | = M3e 预期 ✓ |
| `m3-work/m3h-ipv6nat/pack/` | 7 个文件与 `x3-owrt/out/` 的 7 个同名文件**逐字节相同**（KernelB/RootfsB/pads/flags/SHA） | **刷入包 = 交付包** ✓ |
| 归档 `A/02-…/out`、`out-m3e-20261231`、`reports`、`patches-m3d`、`tools`、各历史 out-* | `diff -rq` 均 **0 差异** | 归档与仓库同步 ✓ |
| 归档顶层 `A/SHA256SUMS.txt` | 3,760 项 `sha256sum -c` **全部 OK**（含 M3h 4 个哈希、out/README/说明/verify.log） | ✓（但含旧 verify.log 的哈希，见 H2） |
| zip `A/../雷神X3-逆向与移植.zip` | 2027-01-01 03:45、517,785,850 B、5,058 项；内 `out/KernelB.bin`=`20c224bb…`、`RootfsB.bin`=`503a8c70…`、`build/root.squashfs`=`bce7bde0…`、`build/Image`=`b8786a1b…`、`m3f-kernel.patch`=`9bebf783…`、`out-m3e` 33 项、`00-先看这里`/顶层 SHA 与归档一致 | zip 含 M3h ✓（但也打包了 H1/H2/H4/H5/H15 的旧文件） |

### 2.11 辅助文件与其它交叉核对

- `out/test.txt` = `hello-x3-transfer\n`，被 `x3_flash.py preflight`（第 172–173 行）按内容断言；`ffblock.bin`=131,072 B 全 `0xFF`、`zeroblock.bin`=全 `0x00`，被 `write-test`（第 284 行附近）下载做块写测试 → **不是垃圾文件，仍有效**（三个文件自 Dec 30 起未变，跨 M3b–M3h 一致）。
- `out/npu-firmware-source.txt`：其中两个固件 sha（`9f1dc9cb…`、`5f60d8c4…`）与 rootfs `/lib/firmware/airoha/en7523_kite_npu_{rv32,data}.bin`（37,080/104 B）**实际哈希一致** → 未过期。
- `out/build/openwrt.config` == `m3-work/openwrt/.config`（`12483a97…`）；`manifest` 149 行 == rootfs `lib/apk/db/installed` 149 个 `P:` 包名（diff 为空）→ 包清单一致（M3d/M3e/M3h 均为手工加文件，未加包）。
- `kernel.config` 与 M3e 快照相同是合理的（M3e/M3f 均无内核配置改动）。

---

## 3. 发现总表

> 级别：**P0** 阻塞（镜像错/不可用）；**P1** 交付前必须修（自校验失败、主交付文档自相矛盾）；**P2** 应修（校验/来源记录缺失、证据与结论不符、构建环境不一致）；**P3** 小瑕（命名、旧副本、格式、可读性）。
> 位置中 `O`=`x3-owrt/out`，`R`=`x3-owrt/reports`，`A`=归档根，`A2`=`A/02-逆向与移植资料（报告+工具+镜像）`。

| ID | 级别 | 位置 | 问题（一句话） | 证据（命令/输出摘要） | 建议修复 |
|---|---|---|---|---|---|
| H1 | **P1** | `x3-owrt/out/build/SHA256SUMS.txt` L1、L12 | 构建产物 SHA 清单仍是 M3e 的：`Image` 写 `953fb6db…`（实际 `b8786a1b…`）、`root.squashfs` 写 `44cde55b…`（实际 `bce7bde0…`）；且缺 `m3f-kernel.patch`、`socket.so` 两项 | `cd x3-owrt/out/build && sha256sum -c SHA256SUMS.txt` → `Image: FAILED`、`root.squashfs: FAILED`，12 OK / 2 FAILED，rc=1 | 在 `out/build` 内重生成：更新 Image/root.squashfs，加入 `m3f-kernel.patch`、`socket.so`（+新建的 `mksquashfs-m3h.log`）→ 16（或 17）项，相对路径；`sha256sum -c` 必须 14→16 全 OK |
| H2 | **P1** | `x3-owrt/out/verify.log`（4 行） | 是 **M3f-900 包**（M3e rootfs）的验证输出，不是 M3h：`RootfsB: total=0x5ca72e off_strings=0x5ca52c data_len=0x5ca3ba bytes_used=6071226`；pads `60b25c2d…`/`fcadef48…`；且 `RESULT: PASS` 会误导读者 | 文件 mtime 2027-01-01 02:52；M3h 实际应为 `total=0x5cf9be / off_strings=0x5cf7bc / data_len=0x5cf64a / bytes_used=6092362`、pads `dae3ec30…`/`91739697…`（见 §2.1/2.2） | 用 `x3_verify_out.py --outdir out --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb` 重新落盘（保留 `B tclinux_info five` 行），并注明 M3h 时间与 pack 路径 |
| H3 | **P1** | `x3-owrt/out/README-M3.txt` L17–L38 | 正文尾部仍是旧版块：L17 "M3 X3 fork build — out/ 内容（**M3d** 2026-12-31 13:58 重打包…）"、L19 "**本目录 = M3d 产物**"、L21–L28 打包命令是 `m3c-rootfs`，L30–L38 列的是 **M3c** 数值（KernelB `278cc2f7…`/4,419,672、five `0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ca`、rootfs `e7a19493…`）——与顶部 M3h 及实际 out/ 直接矛盾（甚至不是 M3d 值，M3d 是 `526a1638…`） | 见 `nl -ba x3-owrt/out/README-M3.txt`；M3c 快照 `out-m3c-20261231/KernelB.bin` sha `278cc2f7…`，M3d 快照 `526a1638…` | 把 L17–L38 整块替换为 M3h 的"本目录 = M3h 产物"块（输入/命令/值/回退），或删除该旧块并保留顶部版本史；同步 `A2/out/README-M3.txt`（或从仓库重同步） |
| H4 | **P1** | `A/00-先看这里（X3大白话导航）.md` L9、L20、L24、L43 | 用户首读的导航正文仍是旧口径："**一句话**：X3 现在跑 **M3c（最终版）**"（L24）、"## 关键产物 … `out/` = **M3c**：KernelB 4,419,672 sha 278cc2f7…"（L43）、"【2026-12-31 16:4x 更新：当前运行 = M3e…；**最新**】"（L9）、"当前运行 = M3d（最终版）"（L20）——与顶部 M3h 补充、实际 out/ 及 zip 均矛盾 | `grep -nE '一句话|关键产物|out/` = |当前运行|最新' …`；zip 内同名文件同哈希 `fdf98bdc…`，即用户拿到的 zip 也带这些旧行 | 更新 L24 一句话为 M3h；L43 关键产物改为 M3h 值（KernelB `20c224bb…`/4,537,264、RootfsB `503a8c70…`/6,093,246、root.squashfs `bce7bde0…`、five `0x453ab0,…,0x5cf64a`、Image `b8786a1b…`、M3e 快照）；把 L9/L20 的"当前运行/最新/最终版"改为"历史"或删除；"现在怎么用"里 M3c 字样一并复查 |
| H5 | **P1** | `A2/【说明】这是啥.txt` L4 | 资料总包说明的"【最终状态】"仍写 "B 槽 **OpenWrt M3e** 运行中 … `out/` = M3e：KernelB.pad `71409a4f…`、RootfsB.pad `fcadef48…`、root.squashfs `44cde55b…`、five `0x45436c,…,0x5ca3ba`"，且无 M3f/M3h 更新；`out/` 实际是 M3h | `cat A2/【说明】这是啥.txt`（3,869 B，mtime 12-31 23:27；zip 内同哈希 `e06d5f65…`） | 顶部加 M3f/M3h 两段（与 `out/说明.txt` 同步），"【最终状态】"改为 M3h（KernelB `20c224bb…`、RootfsB `503a8c70…`、five `0x453ab0,…,0x5cf64a`、Image `b8786a1b…`、报告 `M3_acceptance §19/§20`）；"这是啥"的 out 说明同步 |
| H6 | P2 | `x3-owrt/out/pack.log`（23 行） | 打包记录只到 M3e：无 M3f（`m3f-900`）与 M3h（`m3h-ipv6nat`）条目 → 与 `out/`=M3h、`README` 顶部 M3f/M3h 段不匹配；读者按 pack.log 会以为最后一版是 M3e | `nl -ba x3-owrt/out/pack.log \| tail`：末条 `flashed 2026-12-31 16:2x … §11`；文件 mtime 12-31 16:48 | 追加 M3f 段（Image `b8786a1b`、KernelB `f19a0d13…`/pad `60b25c2d…`、five `…,0x5ca3ba`、刷入 02:44、41/41、iperf 940–942）与 M3h 段（KernelB `20c224bb…`、RootfsB `503a8c70…`、five `…,0x5cf64a`、刷入 03:37、41/41、IPv6/NAT 验证）；可同时记录 `m3f-kernel.patch` sha `9bebf783…` 与 `socket.so` sha |
| H7 | P2 | `x3-owrt/out/pack.log` L19、L20、L22 | M3e 段遗留旧错值：`KernelB.bin 4,539,244B`（实际 4,539,500）、`RootfsB.bin 6,071,694B`（实际 6,072,110）、`capacity: KernelB.bin 4,539,244`（同行"余 572,308"却按 4,539,500 算）；M3e 审计 r5/r6 已指出并改过 M3_acceptance/导航，但 pack.log 没改 | `ls -la x3-owrt/out-m3e-20261231/KernelB.bin RootfsB.bin`（4,539,500 / 6,072,110）；`grep -n '4,539,244\|6,071,694'` 仍命中 `out/pack.log:19,20,22`（以及审计报告自身的历史引用） | 改为 4,539,500 / 6,072,110；capacity 行改 4,539,500（余 572,308 不变） |
| H8 | P2 | `m3-work/m3h/root.squashfs`、`x3-owrt/out/build/`、`out/README-M3.txt` L21–L28 | **M3h rootfs 的构建记录缺失**：没有 `mksquashfs-m3h.log`（`build/` 里只有 m3d/m3e 的日志），`m3h/` 目录无 mksquashfs 日志；README 里的打包命令仍是 M3c 的；M3h squashfs 超级块 creation time `2027-01-01 03:36:56`、两个新文件 mtime 保留 03:21/03:36 → **无法从文档复现**（也不满足 M3e 那种 `SOURCE_DATE_EPOCH` 口径） | `ls out/build/mksquashfs-*` 仅 m3d/m3e；`unsquashfs4 -s out/build/root.squashfs` → creation time 03:36:56；`grep -rn 'm3h/root.squashfs' reports` 只有 M3_acceptance L263 一行路径 | 新建 `out/build/mksquashfs-m3h.log`（照 m3e 格式：命令、`SOURCE_DATE_EPOCH`/mtime 处理、inodes/files、sha）并加入 build/SHA；在 README 写 M3h 的 mksquashfs + pack 命令（含 `m3h-rootfs`、`m3h/root.squashfs`、模板路径） |
| H9 | P2 | `x3-owrt/out/build/socket.so`（仅二进制） | **socket.so 的来源/构建脚本未随 out/build 交付**：`out/build/` 只有 71,456 B 的 .so；编译命令只写在 `M3_acceptance.md:243` / `RE_X3.md:209`（报告在 zip/归档里，但 `out/` 自身无 README/脚本）；也未记录"与 rootfs libucode 同源（`71a442de…`）"这条关键校验 | `ls out/build \| grep -i socket` → 仅 `socket.so`；`grep -rn 'socket.so' out/` 只命中 `README/说明` 与 `build/socket.so` | 加 `out/build/socket.so.build.txt`（含：源 tarball `ucode-2026.12.13~fda347dd.tar.zst`、`lib/socket.c` sha `d226f271…`、编译器/参数、NEEDED、0 VFP、rootfs libucode sha `71a442de…`、`maofan-stun` 为 VFP 对照）；或在 README/build 清单里写清；把 `socket.so` 纳入 build/SHA |
| H10 | P2 | `x3-owrt/reports/M3_acceptance.md` L262 | 称 M3h KernelB 与 M3f "**仅 FIT 时间戳不同**"——**事实错误**：两次 `KernelB.bin` 的 FIT 区**逐字节完全相同**（含 lzma 载荷/dtb/hash/strings），HDR2 CRC 也相同；实际差异只有 HDR2 `rootfs_len` 字段（偏移 `0x54..0x56`，LE 值 `0x5ca3ba → 0x5cf64a`，共 2 字节），因 M3h rootfs 长 21,136 B | `cmp -l m3f-900/pack/KernelB.bin m3h-ipv6nat/pack/KernelB.bin` → 仅 2 处（0x54/0x55）；Python 逐字节 diff → `total diff bytes: 2, ranges 1`；`diff` 确认 0x100 之后无差异 | 改为"与 M3f 同一 Image，KernelB 仅 HDR2 `rootfs_len`（0x5ca3ba→0x5cf64a）与 FIT 无差异；文件大小同为 4,537,264"；同步 README/说明措辞（若也出现） |
| H11 | P2 | `x3-owrt/out/README-M3.txt` L3、`out/说明.txt` L3 | M3f 段写 "（当前运行；**clean 首启 41/41、二次重启 41/41**）"，但 `M3_acceptance §19`、`flash_exec_log §12`、`reports/raw/` 只记录了一次 postcheck 41/41（02:5x），无二次重启记录/日志（M3e 的二次重启有记录、M3f 没有） | `grep -n '二次重启' M3_acceptance.md` 的 M3f 区无命中；`reports/raw` 无 m3f postcheck 文件（只有 `_m3f_acc1..3.txt` iperf 日志与 `m3f_five.txt`） | 要么补做一次重启并落 postcheck 日志，要么把 M3f 段改为"postcheck 41/41（单次）"，删掉"二次重启 41/41" |
| H12 | P2 | `x3-owrt/reports/flash_exec_log.md` L144–L146；`x3-owrt/reports/raw/` | **M3h 验证无原始证据落盘**：`reports/raw/` 无 M3h 的 postcheck/NAT/IPv6/accept_ra 输出；flash_exec_log §13 只写了一行结论（无命令、无 `--tclinux` 五元组、无时间、无 postcheck 日志名）；与 M3c/M3d（有 postcheck 日志）和 M3f（有 `_m3f_acc*.txt`）的留证标准不一致；也无 M3h 的二次重启/冷启复验记录 | `ls reports/raw \| grep -iE 'm3h|accept|ipv6|nat'` → 空；`grep -rl '5cf64a' reports/raw` → 空；§13 共 3 行 | 把 M3h 的 postcheck 输出、`sysctl net.ipv6.conf.br-lan.accept_ra`、`ip -6 addr`、`/tmp/maofan-nat.json`、`ubus call maofan snapshot` 输出存 `reports/raw/m3h_*.log`，并在 §13 补命令/五元组/时间；建议补一次 `sync; reboot` 后复验 |
| H13 | P2 | `m3-work/openwrt/build_dir/target-arm_cortex-a7_musl_eabi/linux-airoha_en7523/linux-file____…-airoha_all/` | **内核构建树还停在 m3g（VFP）实验态**：`.config`（03:14）含 `CONFIG_VFP=y / CONFIG_VFPv3=y / CONFIG_NEON=y`，`arch/arm/boot/Image`（03:22）= **`2e3b1dfe…`**（m3g）；而交付 `out/build/Image` = `b8786a1b…`、`out/build/kernel.config` 是 VFP off。任何人现在从 OpenWrt 树重建/拷 Image 都会拿到 m3g VFP 内核（X3 无 VFP，属已知无效路线） | `grep -n 'CONFIG_VFP' .config` → 562 `CONFIG_VFP=y`；`sha256sum arch/arm/boot/Image` → `2e3b1dfe…`；`sha256sum .config.modules.save /tmp/kernel.config.m3f out/build/kernel.config` → 三者均 `7aa8eddc…` | 用 `.config.modules.save`（= `/tmp/kernel.config.m3f`）恢复 `.config`，重编得到 `b8786a1b` 并替换 build_dir 的 Image（或明确写下"build_dir 为 m3g 残留，交付 Image 取自 out/build/Image"并删掉 VFP 内核/配置，避免误用） |
| H14 | P2 | `x3-owrt/reports/M3_acceptance.md` L246 | IPv6 修复机制说明错误："（sysctl init **S11** 在启动时应用）"——`rc.d` 里 `S11sysctl` 在 `S20network` 之前，冷启时 `br-lan` 尚未由 netifd 创建，`sysctl -e -p 80-x3-ipv6.conf` 对该 key 会静默失败；真正让文件生效的是 `/etc/hotplug.d/net/00-sysctl`（netdev `add` 时按 `DEVICENAME` 重新应用） | `ls -la m3-work/m3h-rootfs/etc/rc.d/ \| grep -E 'S11sysctl\|S20network'`；`cat m3-work/m3h-rootfs/etc/hotplug.d/net/00-sysctl`；`cat /etc/init.d/sysctl`（`apply_defaults` 先写 `accept_ra=0` 到 default+现存接口） | 文档改为"由 `hotplug.d/net/00-sysctl` 在 `br-lan` 创建时应用；S11 也会尝试但那时接口未建"；并做一次冷启复验（H12）证明开机即生效 |
| H15 | P2 | `A2/flash_exec_log.md`（散拷贝） | 归档 02 根目录还留着一份**旧** `flash_exec_log.md`（142 行、35,815 B、sha `5c031f88…`，末节 §12 M3f），缺 §13（M3h）；`A2/reports/flash_exec_log.md` 才是新的（146 行、36,667 B、sha `3ba236bb…`，含 §13）。zip 里两版都在 | `diff`/`wc -l`：142 vs 146；`grep '^## ' 散拷贝 \| tail` → §12；`grep '^## ' reports 版 \| tail` → §13 | 用 `A2/reports/flash_exec_log.md` 覆盖 `A2/flash_exec_log.md`（或在仓库里删掉这个多余副本并同步归档），重算顶层 SHA、重打 zip |
| H16 | P2 | `x3-owrt/out/README-M3.txt` L13、`out/说明.txt` L11 | M3e 段标题仍写 "【**当前运行** = M3e（2026-12-31 16:2x 刷入 B 槽…）】"，与文件顶部"当前运行 = M3h"及 M3f 段"（当前运行…）"三处并存；同文件里 M3f 段（L3）也写"当前运行" | `grep -n '当前运行' out/README-M3.txt out/说明.txt` → L1 M3h、L3 M3f、L13/L11 M3e | 把 L13/L11 改为"【历史：M3e（…）】"；M3f 段 L3 的"当前运行"改"当时"或"M3f 已由 M3h 取代"；保留顶部 M3h 为唯一"当前" |
| H17 | P3 | `out/说明.txt` L1–L35 vs `out/README-M3.txt` | 两份"同源"交付说明**内容不一致**：`说明.txt` 缺 `README` 的 23:45 补充（m3j–m3o 第四轮）；`README` 缺 `说明` 的【这是啥】/【文件】/【校验】/【刷写】块，反而拖着 H3 的旧块 | 逐行 diff：README 38 行 vs 说明 35 行；23:45 行只在 README | 统一两份文件的"版本史 + 当前说明"结构（建议 README = 版本史，说明 = 使用说明+同一版本史），补 23:45 到说明，删 README 旧块 |
| H18 | P3 | `out/build/socket.so` | 未 strip：含 `.debug_*`/`.symtab`/`.strtab`（约 0x1000 字节），并带构建主机路径 `/tmp/m3/openwrt/build_dir/toolchain-arm_cortex-a7_gcc-15.3.0_musl_eabi/musl-1.2.6`（来自 musl crt 对象；`socket.c` 本身无 DWARF） | `readelf -S socket.so \| grep debug`；`strings socket.so \| grep /tmp/m3` | 可选：`strip --strip-unneeded`（保留动态符号）后再入 rootfs；若保留调试段则在 H9 的 build 记录里说明；不影响功能 |
| H19 | P3 | `m3-work/m3h/`、`m3-work/m3f/`、`patches-m3d/experiments/x3-offload-experiments-m3h.patch` | **命名撞车**：`m3-work/m3h/pack/` 是 12-31 20:02 的旧"第三轮 900"测试包（KernelB `f78f50ab…`、five `0x4536e8,0x6d5c,0x44c616,0xcc,0x5ca3ba`、M3e rootfs），却与新的 `m3-work/m3h/root.squashfs`（M3h）同目录；`m3-work/m3f/` 是旧第二轮实验（vs `m3f-900/` 才是发布）；`x3-offload-experiments-m3h.patch`、`RE_X3 §12.8` 里的"m3h 测试内核"均指旧实验 | `sha256sum m3-work/m3h/pack/KernelB.bin` → `f78f50ab…`；`x3_verify_out` → five `0x4536e8…`；`ls m3-work/m3f m3-work/m3f-900` | 把旧实验包归入 `m3-work/exp-900/`（或 `m3h-900-exp/`）并在 `SCRATCH-only.txt` 标注；发布用 `m3-work/m3h-ipv6nat/pack` 与 `m3f-900/pack` 保持唯一；`x3-offload-experiments-m3h.patch` 改名 `…-900exp3.patch`（可选） |
| H20 | P3 | `m3-work/SCRATCH-only.txt` L4、L8 | 过期：L4 "m3h/ 第三轮 900 追因测试内核（M3e + x3off…）"（现 `m3h/` 已是 M3h 发布 rootfs）；L8 "发布口径以 `x3-owrt/out`（**= M3e**）为准"（现 = M3h） | `cat m3-work/SCRATCH-only.txt`；`ls -la m3-work/m3h/` | 更新为 m3j–m3o 实验清单 + "发布口径 = M3h（out/）；M3e 快照 out-m3e-20261231"；把 `m3f-900/m3g-vfp/m3h-ipv6nat` 列入 |
| H21 | P3 | `x3-owrt/out-m3e-20261231/README-M3.txt`（23:27）、`说明.txt`（21:07） | M3e 快照的文档在 M3e 之后又被更新（README 含 23:45 m3j–m3o 补记、说明含 21:40/20:35/17:47），不是 M3e 时刻的纯快照；镜像本体确为 M3e（已验） | `stat` 两文件 mtime；`grep -o '【[^】]*】' README \| head` | 在快照 README 顶部注明"镜像= M3e；文档为 12-31 23:27 快照（含后续实验补记）"，或保留 M3e 时刻文档另存 |
| H22 | P3 | `out/build/openwrt-sha256sums.txt` | 引用未随 out/build 交付的文件（`…-initramfs-kernel.bin`、`…-squashfs-sysupgrade.bin`、`profiles.json`），且哈希是 M3b 时代 OpenWrt image 构建产物；与交付 Image `b8786a1b`/rootfs 无对应关系 → 易被误当作本版校验 | `cat out/build/openwrt-sha256sums.txt`；`ls out/build` 无上述文件 | 移入 `build/historical/` 或在文件头加一行"（历史：M3b OpenWrt image 构建清单，非本版 Image/rootfs）"；不要放进 build/SHA 的"当前"语义里（现在其实已列入，可保留但加注） |
| H23 | P3 | `patches-m3d/README.md` L68、L82、L88–L96 | 标题重复：两个 `## 8.`（"第二轮/第三轮…"与"第四轮…"）；**无 M3h 节**：`socket.so` 软浮点编译、`80-x3-ipv6.conf`/IPv6 机制、`m3h-ipv6nat` 打包均未记入（只在 M3_acceptance §20 / RE_X3 §14） | `grep -n '^## ' patches-m3d/README.md` | 重编号（第四轮 → §9，M3f → §10），新增"M3h rootfs 两文件 + socket.so 构建"节，交叉引用 M3_acceptance §20 |
| H24 | P3 | `m3-work/m3g-vfp/pack/RootfsB.bin` | m3g（VFP 尝试）刷的 rootfs 并非 M3e：嵌入 `m3-work/m3g/root.squashfs`（6,071,458 B，sha `48067b7b…`）= `m3e-rootfs + /etc/sysctl.d/80-x3-ipv6.conf`（`diff -rq m3e-rootfs m3g-rootfs` 仅此一项；无 `socket.so`），five `0x455cb0,0x6d5c,0x44ebdf,0xcc,0x5ca4a2`；文档只把 m3g 记为"VFP 内核尝试" | `x3_verify_out --outdir m3-work/m3g-vfp/pack`；`diff -rq m3e-rootfs m3g-rootfs`；`sha256sum m3g/root.squashfs` | 在 flash_exec_log §13 的 m3g 行补一句"m3g 包 rootfs = m3e + 80-x3-ipv6.conf（6,071,458 `48067b7b…`），即 IPv6 修复先在 m3g 试过；m3g-vfp 非 M3e 回退包" |
| H25 | P3 | `out/build/m3f-kernel.patch` L209、`M3_acceptance.md` L215 | M3f/M3h 补丁仍保留一条调试打印 `pr_info_ratelimited("x3l2dbg: subflow commit sw=%u\n", sw_idx)`（来自 M3e 的 L2-bind 修复，非 m3f 实验旋钮）；而 §19 写"实验旋钮/打印均已剥离（干净的 m3f）"，严格说略有夸张（该打印仅在 subflow commit/L2 绑定路径触发，900 的 ht0 路径不走） | `grep -n 'x3l2dbg' out/build/m3f-kernel.patch`（L209）；`grep -n x3l2dbg m3e-kernel.patch`（同有） | 二选一：删掉该 print 重新出补丁/Image（需重测），或在 §19/README 注明"保留 M3e 的 x3l2dbg（仅 L2 subflow commit 路径，900 路径不触发）" |
| H26 | P3 | `x3-owrt/out/`、`out/build/`、归档/zip 内 | 权限不齐：`out/` 与 `out/build/` 目录 700；除 `build/Image` 为 775 外其余文件均 700；归档副本同（`stat`）。对"复制/解压后本人可读"无功能影响，但交付包内权限风格不一致 | `stat -c '%a %n' out out/build out/build/Image out/KernelB.bin …` | 交付前 `chmod -R a+rX`（或 755/644）+ `chmod 600 authorized_keys` 只约束 rootfs 内；不影响内容哈希 |
| H27 | P3 | `out/README-M3.txt` L1、`out/说明.txt` L1、L21 | M3h 顶部条目信息不全：只给 `KernelB 20c224bb…/pad、RootfsB 503a8c70…/pad`，没给 RootfsB 尺寸（6,093,246）、pad 哈希（`dae3ec30…`/`91739697…`）、root.squashfs（6,092,362 `bce7bde0…`）、937 文件、`Image b8786a1b`（这些只在 M3_acceptance §20）；`说明.txt` L21 的 `build/` 清单没提 `socket.so`、`m3f-kernel.patch`、`kernel.config` | 读两份文件顶部与 L21；`ls out/build` | 顶部补齐与 M3e/M3f 段同粒度的数值；L21 清单加 `socket.so`、`m3f-kernel.patch`、`kernel.config`、`mksquashfs-m3h.log`（后两项随 H1/H8） |
| H28 | P3 | `x3-owrt/reports/README.md` L4（归档 `A2/reports/README.md`，9,231 B，12-31 01:55） | 文档索引过期：L4 "结论时间：2026-12-31 02:10；**当前设备 = M3b** 在 B 槽运行…"；索引表未列 M3_acceptance §17–§20 之后的报告/审核（M3e/M3f/M3h 及 `hit_condition_re.md`、`stock_*`、`perf_optimization_notes.md` 等） | `head -8 x3-owrt/reports/README.md`；`stat` | 更新 L4 当前态（M3h）；补索引行（M3e/M3f/M3h 审核与本报告）或加"索引截至 12-31 02:10，后续见 M3_acceptance §17–§20" |
| H29 | P3 | 归档 `A/` 与 zip | **归档/zip 待同步**：本报告（`x3-owrt/reports/audit_m3h_image.md`）尚未进 `A2/reports/`；修 H1–H16 后需重算 `A/SHA256SUMS.txt`（当前 3,760 项）并重打 zip（当前 03:45 版，517,785,850 B） | `diff -rq` 现状（报告未生成时 0 差异）；顶层 SHA 3,760 项 | 按既有流程：修完 → 同步 `out/`、`reports/`、`patches-m3d/`、`00-先看这里`、`A2/【说明】` → 重算 SHA（项数 +N）→ 重打 zip → 复核 zip 内 `out/` 哈希 |

---

## 4. 逐条证据（P1 / P2 详细）

### H1 `out/build/SHA256SUMS.txt` 自校验失败

```
$ cd W/x3-owrt/out/build && sha256sum -c SHA256SUMS.txt
Image: FAILED
config.buildinfo: OK
en7523-sr3101fa.dtb: OK
feeds.buildinfo: OK
kernel.config: OK
m3e-kernel.patch: OK
mksquashfs-m3d.log: OK
mksquashfs-m3e.log: OK
openwrt-airoha-en7523-leishen_sr3101fa.manifest: OK
openwrt-sha256sums.txt: OK
openwrt.config: OK
root.squashfs: FAILED
version.buildinfo: OK
wireless.x3.conf: OK
sha256sum: WARNING: 2 computed checksums did NOT match        (rc=1)
```
- L1 `953fb6db…  Image` 是 M3e 的 Image；实际 `b8786a1b…`。L12 `44cde55b…  root.squashfs` 是 M3e 的 squashfs；实际 `bce7bde0…`。
- 清单停在 14 项（12-31 17:56，M3e 审计 r4 刚把它做成 14 项全 OK）；M3f 加 `m3f-kernel.patch`、换 Image 时没更新；M3h 加 `socket.so`、换 root.squashfs 时也没更新。
- 对照：M3e 快照 `out-m3e-20261231/build/SHA256SUMS.txt` 在本机 `sha256sum -c` 仍 **14/14 OK**（说明这是 M3f/M3h 引入的回归，不是格式问题）。

### H2 `out/verify.log` 是 M3f-900 包（M3e rootfs）的输出

```
$ cat -n W/x3-owrt/out/verify.log
1 RootfsB: total=0x5ca72e off_strings=0x5ca52c data_off=0xcc data_len=0x5ca3ba bytes_used=6071226
2 flags: B=010100000000000000000000de01aa3f A=000000000000000000000000842a3990
3 sha256 KernelB.pad=60b25c2d… RootfsB.pad=fcadef48…
4 RESULT: PASS
```
- `0x5ca72e/0x5ca52c/0x5ca3ba/6071226` 正是 M3e rootfs；pads `60b25c2d`/`fcadef48` 分别 = `m3f-900/pack/KernelB.pad` 与 `m3e/pack/RootfsB.pad` → 这是 **M3f-900 包**的验证结果（mtime 02:52），不是 M3h（m3h 03:37/03:44）。
- 危害：`verify.log` 在 `out/` 根目录、名为"verify"、且 `RESULT: PASS`，读者会以为它验证的是当前 out。而 `out/SHA256SUMS.txt` 与 `A/SHA256SUMS.txt` 又都把它当交付件收录，错误会被固化。
- 修复后预期内容（本次实测原样）：
```
B tclinux_info five: ['0x453ab0', '0x6d5c', '0x44c9de', '0xcc', '0x5cf64a']
KernelB: HDR2 total=0x453bb0 crc=0x18fc7642 fit_total=0x453ab0 koff=0x6d5c klen=0x44c9de image=14778880
RootfsB: total=0x5cf9be off_strings=0x5cf7bc data_off=0xcc data_len=0x5cf64a bytes_used=6092362
flags: B=010100000000000000000000de01aa3f A=000000000000000000000000842a3990
sha256 KernelB.pad=dae3ec30… RootfsB.pad=91739697…
RESULT: PASS
```

### H3 README 尾部旧块（且把 M3c 值挂在 M3d 名下）

- `nl -ba out/README-M3.txt | sed -n '17,38p'`：L17 "M3 X3 fork build — out/ 内容（**M3d** 2026-12-31 13:58 重打包、14:0x 刷入 B 槽…）"；L19 "本目录 = **M3d** 产物（= M3c + MaoFan + tc/内核 tc 模块…）"；L21–L28 是 `m3c-rootfs`/`m3c/root.squashfs` 的打包命令；L30 `B tclinux_info five: 0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ca`；L31–L33 KernelB `278cc2f7…`/4,419,672、RootfsB `5177983c…`/5,728,830、root.squashfs `e7a19493…`/5,727,946。
- 核对：`278cc2f7…`+4,419,672 = `out-m3c-20261231/KernelB.bin`；`out-m3d-20261231/KernelB.bin` 是 `526a1638…`/4,443,240。故该块是 **M3c 文本**，只是第一行被改成了 M3d。
- `说明.txt` 已经换成【这是啥】+【文件】+【校验】+【刷写】结构，没有这段旧块；两份文件结构也已分叉（H17）。

### H4 归档"先看这里"正文（用户首读）

```
$ grep -n '一句话\|关键产物\|out/` = \|当前运行\|最新' "A/00-先看这里（X3大白话导航）.md"
3:【补充 2027-01-01 03:1x：**900 达成！当前运行 = M3f**】…
9:> **【2026-12-31 16:4x 更新：当前运行 = M3e（组网 + RX 合并 + L2 绑定修复；最新）】** …
20:> **【2026-12-31 14:1x 更新：当前运行 = M3d（最终版）】** …
24:**一句话**：X3 现在跑 **M3c（最终版）**：…
43:- `out/` = **M3c**：`KernelB.bin 4,419,672 sha 278cc2f7…` / `KernelB.pad sha 8a50f533…`；`RootfsB.bin 5,728,830 sha 5177983c…` / `RootfsB.pad sha cf281bfd…`；`root.squashfs 5,727,946 sha e7a19493…`；`tclinux_info B [0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ca]`…
```
- 顶部 M3h 补充（L1）是对的，但正文 L24/L43 直接告诉用户"out/ = M3c"并给出 M3c 哈希；L9 还说 M3e 是"最新"。
- 该文件（16,492 B，sha `fdf98bdc…`）与 zip 内同名文件同哈希 → 用户解压 zip 后看到的就是这个版本。
- 连带"现在怎么用"（L27–L40）里"M3c 修了什么""重刷 RootfsB.pad/M3c 会清 overlay"等口径，需一并复查为 M3h。

### H5 归档 `02/【说明】这是啥.txt`「最终状态」= M3e

```
$ sed -n 4p "A2/【说明】这是啥.txt"
【最终状态】B 槽 **OpenWrt M3e** 运行中（2026-12-31 16:2x 刷入；…）；`out/` = M3e：KernelB.pad `71409a4f…`、RootfsB.pad `fcadef48…`、root.squashfs `44cde55b…`、five `0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba`；…
```
- 该文件只多了一条 23:45 补记（L1）；没有 M3f/M3h 段；与 `A2/out/`（M3h）矛盾；zip 内同哈希 `e06d5f65…`。
- `A/00-先看这里` 的"关键产物"（H4）与本文件"最终状态"（H5）是同一类问题：**导读层没跟上 M3f/M3h**。

### H6 / H7 pack.log

```
$ nl -ba out/pack.log | tail -5
19  - KernelB.bin 4,539,244B sha256 970cf0e2…; KernelB.pad 5,242,880B sha256 71409a4f…
20  - RootfsB.bin 6,071,694B sha256 c6818b02…; RootfsB.pad 29,360,128B sha256 fcadef48…
21  - tclinux_info B five: 0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba; RootfsB total 0x5ca3ba; off_strings 0x5ca35e; data@0xcc len 0x5ca3ba
22  - capacity: KernelB.bin 4,539,244 (<0x4E0000 by 572,308); rootfs 6,071,226 (<=0x6fff34 by 1,269,718)
23  - flashed 2026-12-31 16:2x; postcheck 41/41; auto-revert verified; see reports/flash_exec_log.md §11
```
- 实际 M3e：`KernelB.bin 4,539,500`（`out-m3e-20261231/KernelB.bin`）+ `RootfsB.bin 6,072,110`；`4,539,244` 是 FIT total `0x45436c`，被误当文件大小（r5 D5/r6 D4 已指出）。`容量` 行余量 572,308 = `0x4E0000 − 4,539,500`，所以尺寸标签错、余量对。
- 文件最后修改 12-31 16:48；M3f（02:44）与 M3h（03:37/03:44）都没有追加记录。

### H8 M3h rootfs 构建记录缺失

```
$ ls -la out/build/mksquashfs-*
mksquashfs-m3d.log 1209 B   mksquashfs-m3e.log 669 B
$ unsquashfs4 -s out/build/root.squashfs | grep -E 'Creation|Filesystem size|Number of (inodes|files|directories)'
Creation or last append time Fri Jan  1 03:36:56 2027
Filesystem size 6092362 bytes ; Number of inodes 1297 ; …
```
- `m3-work/m3h/` 只有 `root.squashfs` + 旧实验 `pack/`，无 mksquashfs 日志；`m3h-rootfs` 两个新文件 mtime 是 03:21（conf）与 03:36（socket.so），squashfs 把 mtime 原样写入（`-ll` 可见）→ 若按 M3e 的 `SOURCE_DATE_EPOCH` 口径，这次没有记录/没有统一，不可复现。
- README 旧块里给的命令还是 `m3c-rootfs`/`m3c/root.squashfs`（H3），不能照抄。

### H9 socket.so 来源记录

- `out/build/` 只有 `socket.so`；`out/README-M3.txt`、`out/说明.txt` 都只说"软浮点编译"，没有命令/源码 sha/依赖校验。
- 目前能查到的完整命令在 `reports/M3_acceptance.md:243`（在 zip/归档里）与 `reports/RE_X3.md:209`（摘要），且这是审计时**实际验证成功**的配方：源码 tarball `ucode-2026.12.13~fda347dd.tar.zst`、`lib/socket.c` sha `d226f271…`、`-shared -fPIC -O2 -D_GNU_SOURCE`、0 VFP、NEEDED 仅 libc/libgcc_s、39 个 ucode 符号全部在 rootfs `libucode.so.20261009`（`71a442de…`）中解析（§2.8）。
- 建议把这些事实固化成 `out/build/socket.so.build.txt`（或 `socket.so.SHA256SUMS` + provenance 段），否则半年后只有二进制无法追溯。

### H10 "仅 FIT 时间戳不同" 的实测反证

```
$ python3 - <<'EOF'   # 逐字节比较 m3f-900 与 m3h 的 KernelB.bin
… diff 0x54..0x56 (2B): A=baa3  B=4af6 ; total diff bytes: 2 ; ranges 1
EOF
```
- 偏移 0x54 是 HDR2 `rootfs_len`（LE u32：`0x0005ca3ba` → `0x0005cf64a`；0x5ca3ba = 6,071,226，0x5cf64a = 6,092,362，差 21,136 B）；偏移 0x55 随之变化。
- FIT 区（0x100 起 0x453ab0 字节）完全一致（否则会有大量 diff）；HDR2 CRC（0xC..0x10）一致；文件大小同为 `0x453bb0`。
- 因此"与 M3f 同一 Image、仅 FIT 时间戳不同"应改为"同一 Image；FIT 逐字节相同；KernelB 仅 HDR2 `rootfs_len` 两字节不同"。

### H11 M3f "二次重启 41/41" 无记录

- 记录里 M3f 的验收只有：`flash_exec_log §12` "→ postcheck --mode openwrt --tclinux 0x453ab0,… → POSTCHECK PASS (41/41) → 验收：3 轮 iperf3 …"；`M3_acceptance §19` "刷写：… postcheck 41/41 PASS；/root 空；无 tc 残留"。`reports/raw` 只有 `m3f_five.txt` 与 `_m3f_acc1..3.txt`（iperf）。
- 对比 M3e 段明确写了"16:27 clean 首启；16:4x 二次重启后 postcheck 41/41"，M3c/M3d 也各有二次重启日志。M3f 的 README 头"clean 首启 41/41、二次重启 41/41"很可能是从 M3e 段复制时带过来的。
- 另外注意：`M3f` 之后的 `m3f`/`m3g` 实验都是 `rollback → flash → postcheck`，中途还发生过一次用户断电重启（STAG_EN 事故），但不是 M3f 的"二次重启 postcheck"。

### H12 M3h 原始证据缺失与 §13 记录过简

- `reports/raw/` 只有 m3c/m3d postcheck、m3f iperf 日志，无任何 `m3h_*`；`grep -rl '5cf64a' reports/raw` 无命中；`/tmp` 下也只有 `m3h_five.txt`（一行五元组）与 `_m3h_run.txt`（`adb: device 'TABLET-SERIAL' not found`，与 900 复测失败对得上，但不是验收证据）。
- `flash_exec_log.md §13` 共 3 行：m3g 一行、m3h 一行结论（无命令/五元组/时间）、无"验收"小节；`M3_acceptance §20` 的"验收"是 5 条勾选项，无原始输出。
- 审计无法在本机复核设备侧结论（postcheck 41/41、GUA、full-cone、900 未复测），因此把"缺 raw 日志"作为 P2 指出：至少 §13 应给出与 §12 同粒度的命令/五元组/日志文件名，并补 `reports/raw/m3h_*`。

### H13 内核构建树停在 m3g（VFP）实验态 —— 重建风险

```
$ D=m3-work/openwrt/build_dir/target-arm_cortex-a7_musl_eabi/linux-airoha_en7523/linux-file____…-airoha_all
$ grep -n 'CONFIG_VFP\|CONFIG_NEON' $D/.config
562:CONFIG_VFP=y
563:CONFIG_VFPv3=y
564:CONFIG_NEON=y
$ sha256sum $D/arch/arm/boot/Image
2e3b1dfe5a663194…        # = m3g（VFP）Image，14,780,032 B
$ diff $D/.config out/build/kernel.config
562,565c562
< CONFIG_VFP=y / CONFIG_VFPv3=y / CONFIG_NEON=y / # CONFIG_KERNEL_MODE_NEON is not set
---
> # CONFIG_VFP is not set
$ sha256sum $D/.config.modules.save /tmp/kernel.config.m3f out/build/kernel.config
7aa8eddc…  (三者相同，VFP off，= M3f 配置)
```
- 时间线吻合：M3f 构建 02:43（kbuild25）；03:14 把 `.config` 改成 VFP=y（同时把旧配置另存 `/tmp/kernel.config.m3f`）；03:22 构建 m3g（kbuild26，Image `2e3b1dfe…`）；之后"回退 M3f"只是把 `out/build/Image` / pack 换回 `b8786a1b`，**没有恢复构建树的 `.config` 与 Image**。
- 交付物本身正确（out/build/Image = b8786a1b、config VFP off、Image 无 "VFP support" 串；kbuild25 log = out/build.log）；但当前构建树是"会编出错误内核"的状态（X3 无 VFP，m3g 已被实测证明无效），任何后续 `make target/linux/compile` 或照 Build 目录取 Image 都会踩坑。
- 恢复方法：`cp $D/.config.modules.save $D/.config`（或从 `/tmp/kernel.config.m3f`/`out/build/kernel.config`）后重编（应为 `b8786a1b`），或删除 `.config`/Image 残留并在文档标注。

### H14 IPv6 生效机制（S11 早于 br-lan 创建）

- `rc.d` 顺序：`S11sysctl` 在 `S20network`（netifd）之前；`/etc/init.d/sysctl` 的 `start()` 先 `apply_defaults()`（对 `default` 与当时已存在接口写 `accept_ra=0`），再遍历 `/etc/sysctl.d/*.conf`。冷启时 `br-lan` 还不存在 → S11 对 `net.ipv6.conf.br-lan.accept_ra` 的写会 `-e` 静默失败（不影响 boot，但也不能靠它生效）。
- `/etc/hotplug.d/net/00-sysctl`（`ACTION=add` 时 `sed` 过滤 `net\..*\.$DEVICENAME\.` → `sysctl -e -p -`）是真正让文件在 `br-lan` 出现时生效的机制，M3e/M3h 都有（同 sha）。`br-lan` 的 sysctl 键名与 sed 正则匹配 ✓。
- 结论：镜像行为正确，**文档机制描述错误**；且因缺冷启复验（H12），"开机即拿 GUA"目前只有一次刷后 postcheck 的间接证据。建议：§20 改成 hotplug 机制；补 `sync; reboot` 后 `sysctl net.ipv6.conf.br-lan.accept_ra` + `ip -6 addr show br-lan` 的日志。

### H15 归档中的旧 `flash_exec_log.md`

```
A2/flash_exec_log.md           142 行 35,815 B  sha 5c031f88…  mtime 02:53  末节 §12 M3f
A2/reports/flash_exec_log.md   146 行 36,667 B  sha 3ba236bb…  mtime 03:44  含 §13 m3g/M3h
zip 内两者都在（35815 与 36667）
```
- `A2/` 根目录的拷贝是 02:53 版（当时 §13 还没写）；`reports/` 下才是当前版。用户点开 02 根目录的 `flash_exec_log.md` 会看不到 M3h 记录。
- 同类问题还有 `A2/【说明】这是啥.txt`（H5）与 `00-先看这里`（H4）；`reports/` 目录整体与仓库 `diff -rq` 为 0（除本报告尚未同步）。

---

## 5. 明确"无发现"的类别（按题目 6 类逐项声明）

1. **out/ 树文件间一致性（镜像本体）**：`out/SHA256SUMS.txt` 6/6 OK 且与实际文件一致；`KernelB/RootfsB/pads/flags` 相互自洽；`out/` 与 `m3-work/m3h-ipv6nat/pack/` 同名 7 文件逐字节相同；重打包复现 7/7 相同 → **镜像本体无问题**（文档/日志类问题见 H1–H29）。
2. **重算与内容归属**：five `[0x453ab0,0x6d5c,0x44c9de,0xcc,0x5cf64a]` 复算一致；FIT/HDR2 字段与 verify 输出一致；KernelB 内含 Image `b8786a1b`（解压逐字节比对）与 dtb `6640028f`；RootfsB 内含 `m3h/root.squashfs`（`bce7bde0`）；squashfs 内两新文件字节/权限正确；`m3h-rootfs`−`m3e-rootfs` = **恰好 2 个新增**（无其他改动）→ **无问题**。
3. **Kernel**：`out/build/Image` sha/size 正确；`kernel.config` 为 VFP off 且与 M3f 保存配置/M3e 快照/构建树 `.config.modules.save` 同哈希；`m3f-kernel.patch` == `git diff` == `patches-m3d` 副本，能干净套到 HEAD 且反向校验当前树；m3g 的 VFP 配置**未**混入交付 config/Image/日志（`build.log` == kbuild25，不是 kbuild26）；**80B vs 64B 无遗留不一致**（M3f 补丁统一 64B；`npu_foe_commit` 的 `==80` 是刻意的固件兼容判断；历史报告里的 80B 均明确标注为"fork 旧假设"）→ **除 H10/H13/H25 的记录/环境问题外无问题**。`out/build/root.squashfs`、`socket.so` 均为当前版本（`bce7bde0`、`13f93bd8`）。
4. **M3e 快照与历史**：`out-m3e-20261231` 镜像值 `970cf0e2…`/`c6818b02…`、pad `71409a4f…`/`fcadef48…`、verify PASS、build/SHA 14/14 OK；M3d/M3c/M3b/M2 快照均在；归档 `out`/`out-m3e`/`reports`/`patches-m3d`/`tools` 与仓库 `diff -rq` 0 差异 → **快照与归档镜像无问题**（仅 H21 文档时间点、H15 多余旧副本）。
5. **Pack/刷写产物**：`m3f-900/pack` = M3f 五元组与哈希；`m3e/pack` = M3e；`m3h-ipv6nat/pack` = M3h 且 = out；`x3_flash.py` 的 `flash` 只依赖 pads+flags（7 文件 pack 可刷）；`test.txt`/`ffblock.bin`/`zeroblock.bin` 仍被 `preflight`/`write-test` 使用且内容正确；`npu-firmware-source.txt` 哈希与 rootfs 固件一致；`wireless.x3.conf` == rootfs `/etc/config/wireless` → **无问题**（日志过期为 H2/H6/H7/H12）。
6. **其他**：rootfs 无测试残留（`/root` 空、无 marker）；包清单 149 == manifest 149；`openwrt.config` == 构建树 `.config`；`out/` 权限与归档/zip 一致（仅风格问题 H26）；zip 已含 M3h（`b8786a1b`/`bce7bde0`/`20c224bb`/`503a8c70`/`9bebf783`）→ **无 P0**。

---

## 6. 本机无法核验 / 残余风险（如实）

1. **设备侧结论未独立复核**：postcheck 41/41、IPv6 GUA `2001:db8:…4450/64`、`type=full-cone`/`public_ip=203.0.113.103`、M3f 的 940–942、M3h 未复测 900 —— 本审核按题目要求**未接触路由器**，只能核到记录层面；且 M3h 缺 raw 日志（H12）。
2. **config ↔ Image 的绑定**：`CONFIG_IKCONFIG` 未开（`kernel.config:148`），无法从 Image 内提取内嵌配置做密码学比对。现有证据为：`out/build/Image` 的 `strings` 无 "VFP support"（m3g 有）、`kernel.config` 与 `/tmp/kernel.config.m3f`/`.config.modules.save` 同哈希、`kbuild25` 日志与 m3g 的 `kbuild26` 分开、`Image` 与 `kbuild25` 时间线一致 → 结论"交付 Image 由非 VFP 的 M3f 配置构建"可信，但非内嵌证明。
3. **源码 ↔ Image 的绑定**：`kernel-git` 无提交/tag 把 M3f 状态固化；当前 `git diff` == `m3f-kernel.patch`（`9bebf783…`）且 `kbuild25` 日志时间吻合，属强旁证。建议把 `HEAD 90c10c1bc + diff sha 9bebf783` 写进 pack.log/README，或直接 `git commit` 一个 M3f 提交。
4. **M3h 冷启/二次重启**：未做（或缺记录）；IPv6 sysctl 的"开机即生效"只能由 hotplug 机制 + 一次刷后 postcheck 推断（H14）。
5. **kernel-git 的 m3f 状态与 out/build/Image 的时间顺序**：kbuild25（02:43）→ out/build/Image（02:52）→ m3g 配置改动（03:14）→ m3g 构建（03:22）→ 回退。树在 02:43 时是否与当前 `git diff` 完全一致，只能由"当前 diff == 发布补丁 + kbuild25 只重编 airoha 对象"旁证；无构建时快照。

---

## 7. 修复顺序建议与交付判定

1. **H1 + H2 + H6/H7**（分钟级）：重生成 `out/build/SHA256SUMS.txt`（16/17 项）与 `out/verify.log`；补 `pack.log` M3f/M3h 段并改 M3e 两个尺寸。
2. **H3 + H4 + H5 + H15 + H16 + H17**（小时级，纯文档）：README 尾部旧块 → M3h 块；归档"先看这里"正文与 `02/【说明】` 的"当前/关键产物/最终状态"；同步旧 `flash_exec_log.md` 副本；去掉"M3e 当前运行"标签；统一 README/说明结构并补 23:45。
3. **H8 + H9 + H13 + H23**（半小时）：补 `mksquashfs-m3h.log` 与 `socket.so.build.txt`；恢复内核构建树配置（或删 VFP 残留）；`patches-m3d/README` 增 M3h 节、重编号。
4. **H10 + H11 + H12 + H14**（文档 + 一次重启复验）：改"仅 FIT 时间戳不同"→"仅 HDR2 rootfs_len"；M3f 二次重启表述；补 M3h raw 日志与冷启复验；改 S11→hotplug 机制说明。
5. **H18–H29** 顺手清理（strip、命名、SCRATCH、旧索引、权限、M3h 顶部数值/Build 清单、m3g 包说明、x3l2dbg 说明）。
6. **收尾**：同步 `A2/reports/audit_m3h_image.md` 与上述改动 → 重算 `A/SHA256SUMS.txt`（3,760 → 3,760+N）→ 重打 `雷神X3-逆向与移植.zip` → 复核 zip 内 `out/` 哈希与顶层 SHA。

**交付判定**：
- **镜像（KernelB/RootfsB/pad/flag）→ GO**（与已刷入包逐字节一致，可复现，五元组/PAD/flag/FIT/rootfs 内容全部实测 PASS）。
- **交付包（out/ 文档+校验记录 + 归档导读）→ 修完 H1–H5 后再 GO**；H6–H16 为"应修"，不阻塞镜像使用但与"交付级证据"标准不符（尤其 H10/H11 是**结论与证据不符**、H13 是**重建会踩雷**）。
