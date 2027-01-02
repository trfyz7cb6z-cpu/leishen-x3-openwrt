# M3c 独立审核报告 — 镜像 / rootfs / 模块 / EEPROM / 配置（audit_m3c_image）

- 审核对象：`x3-owrt/out/`（M3c，2026-12-31 10:25 打包；rootfs-only delta over M3b）；备份 `out-m3b-20261231/`；权威树 `m3-work/m3c-rootfs`；模板 `x4-re/x3_dump/mtd7.bin`、`mtd10.bin`。
- 审核角色：独立对抗审核（subagent `audit-m3c-image`）；**只读**校验，未写设备、未刷机/重启、未改 `out/` 与任何产物；临时文件仅 `/tmp/audit-*`、`/tmp/m3c-sqfs`、`/tmp/m3b-sqfs`。设备只读 SSH 采样时间 2026-12-31 10:31–10:50（设备 = M3b kernel/rootfs + 测试 overlay，符合预期）。
- 结论：**NO-GO（存在 P0 阻塞，禁止刷入当前 M3c 镜像）**。

---

## 0. 结论摘要

| 级别 | 编号 | 问题 | 影响 |
|---|---|---|---|
| **P0** | P0-1 | **M3c rootfs 全树权限回归**：`m3c-rootfs` 由 `root-airoha` 复制时未保留权限（umask 077）→ 888 个文件中 **881 个 0700**（M3b 全部 0755）、131 个目录 0700、219 个符号链接 0700。`/sbin/ubusd`=0700 root、`/lib/libc.so`=0700 root、`/bin/busybox`=0700 root | **clean 首启必挂**：procd 以 `user ubus`(uid 81) 启动 `/sbin/ubusd`，`setuid(81)` 后 `execvp` → EACCES（解释器 `/lib/ld-musl-arm.so.1`→`libc.so` 亦 0700）→ ubusd 永不启动 → procd 无限重试连接 ubus，**永远停在 `STATE_UBUS`**，`STATE_INIT`/`rcS` 永不执行 → 无 netifd / dropbear / uhttpd / rpcd / wpad / dnsmasq / dnsmasq → **无 SSH、无 Web、无 WiFi**；需串口/回 stock A 恢复（软砖） |
| P1 | P1-1 | 同一权限回归：`ntpd`（ujail `-U ntp -G ntp`）需 exec `/usr/sbin/ntpd`→`/bin/busybox`(0700) + `/lib/ld-musl-arm.so.1`→`libc.so`(0700)；ujail bind-mount 保持 inode 权限 | 即使修好 ubusd，**NTP 仍起不来**（时间停在 sysfixtime 值；日志 respawn/exit 127） |
| P1 | P1-2 | 同一权限回归：dnsmasq 以 root 启动后 `--user=dnsmasq`(453)；jail 内 bind-mount 的 `/etc/ethers`(0700)、`/etc/hosts`(0700)、`/etc/passwd`(0700) 及 `dhcp-script.sh`(0700)、`/bin/sh`→busybox(0700) 对 uid 453 不可读/不可执行 | drop 后读取 `/etc/ethers` 失败（`read-ethers`）；DHCP lease 事件执行 `dhcp-script.sh`（`ubus call hotplug.dhcp`）必失败；需修权限后实测确认范围 |
| P2 | P2-1 | `out/说明.txt` 写「【当前运行 = M3c】」，但设备实际仍是 **M3b kernel/rootfs + 测试 overlay**（cmdline tclinux=`…0x536d66`；`mtd7ro=68cdc9fe…`），同文又写「M3c 待刷/已刷以 flash_exec_log 为准」；`flash_plan §7.8` 写「待审核后刷入」；`flash_exec_log §9` 未写 | 用户可见文档自相矛盾，可能误以为 M3c 已上机；应改「当前运行 = M3b + 测试 overlay；M3c 待刷」 |
| P2 | P2-2 | 文档口径：`说明.txt`/`M3_acceptance §14` 称「5G 最高 46≈23dBm」，但本机 `txpower_sku`（phy1/ch36）数值最大 **37**（2.4G 最大 34），`iwinfo` 报 Tx-Power 23/20 dBm | 文案与实测不符；建议改为「5G 表 37（iwinfo 23 dBm）/2.4G 34（iwinfo 20 dBm）」或注明取值口径 |
| P2 | P2-3 | 文档称原 OpenWrt 用通用 EEPROM 时出现 `eeprom load fail, use default bin` 是"坏 EEPROM"的表现；实际该消息是 **efuse 为空→回退 default bin** 的正常路径，换原厂 4K 后 dmesg **仍出现**该消息（本机 31.74s 有） | 根因叙述不准确（真正原因是 default bin 文件内容为通用空表）；建议改口径 |
| P2 | P2-4 | lead 摘要称 KernelB 与 M3b 差异在 `0x55..0x57`；实测差异偏移为 **`0x54..0x56`**（rlen 字段 `0x54..0x57`，最高字节 0 不变）；报告/说明中若写偏移需改（`flash_plan`/`M3_acceptance` 只写"rlen 3 字节"无偏移，OK） | 文案/口径 |
| P2 | P2-5 | `说明.txt` M3b 段「rootfs 末尾 `0x2e36e32`」（绝对地址）与 M3c 段「末尾 `0x5766ee`」（分区内相对值）量纲不一致；M3c 绝对末尾应为 `0x2900000+0x5766ee=0x2e766ee < 0x3000000` | 文案一致性（数值结论本身正确） |
| P2 | P2-6 | `npu_rx` 模块参数权限 0644（运行期可写 `/sys/module/mt7915e/parameters/npu_rx`）；运行期把 0→1 只会让 `mt7915_npu_active()` 变真而 **不会** 启动 NPU ring（start 未重跑）→ 状态不一致（BA/sta_clear/RX status 走 NPU 但 ring 未发布） | 默认 `npu_rx=0` 无影响；建议改 0444 或文档注明"仅加载时设置" |
| P2 | P2-7 | 模块未 strip 且含 debug_info：1,140,796B（M3b 183,264B）；rootfs 余量仍 1,611,846B，无容量风险 | 可选优化；无功能问题 |

**已验证 PASS 的主项**（详见下文）：产物 SHA256/结构/U-Boot 语义/tclinux 五元组/容量、rootfs 内容差异（仅 6 个文件，无新增/删除/测试残留）、EEPROM 来源与 mt76 加载路径、mt7915e.ko 的 npu_rx 补丁与门控、`npu_rx=0` 路径静态一致性与本机 NPU/WED/WiFi 证据、wireless ch36/HE160 与 160MHz 实测、脚本语法与 `platform.sh` 74/1 拒绝、新 SSH key、重打包 6/6 可复现、squashfs 可复现（仅 mkfs 时间戳）、M3b 备份完好。

> **关键提醒**：lead 的「postcheck 33/33」是在**当前 M3b rootfs + 测试 overlay** 上跑的（设备未刷 M3c；`out/` 新 rootfs 从未 clean 启动过）。该测试**不可能**覆盖 M3c rootfs 的权限回归；P0 属于"未 clean 启动即无法发现"的问题。修复后**必须** clean 首启复验。

---

## 1. 产物完整性与镜像结构 — PASS

### 1.1 哈希清单

```
$ (cd x3-owrt/out && sha256sum -c SHA256SUMS.txt)
KernelB.bin: OK  RootfsB.bin: OK  KernelB.pad: OK  RootfsB.pad: OK  flag-B.bin: OK  flag-A.bin: OK   (6/6)
$ (cd x3-owrt/out/build && sha256sum -c SHA256SUMS.txt)
Image/en7523-sr3101fa.dtb/root.squashfs/manifest/openwrt.config/kernel.config/openwrt-sha256sums.txt/wireless.x3.conf/config.buildinfo/feeds.buildinfo/version.buildinfo: OK  (11/11)
```

实测值（与 lead 摘要一致）：

| 文件 | 大小 | sha256 |
|---|---|---|
| KernelB.bin | 4,419,672 | `4c06f0bbae1a94bbf7d875101c0d34424a8c8060a4eec784e987e891995b949a` |
| KernelB.pad | 5,242,880 | `d51d0e34350cd07f9b3b285b354b1d8b51e6927f09d3dfa8358c5b0c160902c3` |
| RootfsB.bin | 5,728,866 | `49c054fe3a676d75a989824cb8f5b83015fec650f50bd2433ab4803ac34c8373` |
| RootfsB.pad | 29,360,128 | `c5312d9d83cdbce094a291f839d92818dc1c2705f5210f99e911c2d85f436d32` |
| root.squashfs (out/build & m3-work/m3c) | 5,727,982 | `6cce39aa22da56c68940948cedd1d1cc3e61c54b75fdd68715d909e85ffa0cda` |
| flag-B.bin / flag-A.bin | 512 | `c5f38437…` / `250e4347…`（与 M3b 相同，未变） |
| Image / dtb | 14,778,816 / 27,631 | `52997093…` / `6640028f…`（与 M3b 逐字节相同） |

### 1.2 `x3_verify_out.py`（独立复跑）

```
$ python3 tools/x3_verify_out.py --outdir out --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb
B tclinux_info five: ['0x436f58', '0x6d5c', '0x42fe87', '0xcc', '0x5766ee']
KernelB: HDR2 total=0x437058 crc=0x6c74e113 fit_total=0x436f58 koff=0x6d5c klen=0x42fe87 image=14778816
RootfsB: total=0x576a62 off_strings=0x576860 data_off=0xcc data_len=0x5766ee bytes_used=5727982
flags: B=010100000000000000000000de01aa3f A=000000000000000000000000842a3990
RESULT: PASS
```

独立核过 `x3_verify_out.py` 的检查内容（非仅看输出）：HDR2 total/crc、FIT 尾部 0x1b4、模拟 U-Boot 读 0x800+strings 找 `kernel@1/data`、sha1、lzma 解压==build/Image、`fdt@1`==dtb、load/entry=0x80088000、rootfs `filesystem@1/data` 在 0xcc、bytes_used==data_len、sha1==hash@1、HDR2 rlen/klen、flag 内容与 0xFF 尾、分区容量、rootfs 数据末尾 <0x3000000。均通过。

### 1.3 结构级独立解析（`x3_image_pack.py parse` + 自写脚本）

- KernelB：`hdr2_total=0x437058`（=0x100+FIT total）、`crc_ok=True`、`fit_total=0x436f58`、`fdt@1 data_len=27631`、`kernel@1 data_off=0x6d5c data_len=0x42fe87`、`load=entry=0x80088000`、`hdr2_klen=0x42fe87`、`hdr2_rlen=0x5766ee`、`fit_tail_pad=436(0x1b4)`。
- RootfsB：`total=0x576a62`、`off_strings=0x576860`、`size_str=78`、`size_struct=0x576828`、`data_off=0xcc`、`data_len=0x5766ee`、`tail_pad=0x1b4`、`hash@1=862cd326682ef2aa848f5d8778de86cfbd5097a6 == sha1(squashfs)`（自算一致）。
- tclinux_info B 五元组 = `(fit_total, kernel@1.data_off, kernel@1.data_len, rootfs data_off, rootfs data_len)` = `[0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ee]`，与 KernelB/RootfsB 实际字段一致。设备当前 cmdline 为 M3b 值 `…,0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66`（U-Boot 从镜像头构造，机制不变；M3c 刷入后应为新末项）。

### 1.4 与 M3b 的精确差异

- `cmp -l out/KernelB.bin out-m3b-20261231/KernelB.bin`：仅 3 字节，**偏移 0x54、0x55、0x56**（rlen：`ee 66 57` vs `66 6d 53`；0x57 均为 0）。其余（HDR2 版本/tailstr、FIT、dtb、lzma kernel、hash@1、strings、0x1b4 pad）逐字节相同；HDR2 CRC 仍 `0x6c74e113`。
- RootfsB 非载荷区差异（自写脚本逐字节比对）：前缀 `[0,0xcc)` 仅 `total(4..7)`、`off_strings(12..15)`、`size_struct(36..39)`、`data_len(0xc4..0xc7)` 变化（各 3 字节：`0x576a62`/`0x576860`/`0x576828`/`0x5766ee`）；trailer 164B 仅 `hash@1` 20 字节（trailer+104..123）= 新 sha1；strings 78B 逐字节相同；`0xcc+data_len` 后 2 字节 0 对齐；尾部 0x1b4 全 0。`pad` 全部为 `0xFF`（RootfsB.pad 0xFF 从 0x576a62 补到 0x1c00000；KernelB.pad 0xFF 从 0x437058 补到 0x500000）。
- flags：B=`010100000000000000000000de01aa3f`（CRC 正确）、A=`000000000000000000000000842a3990`（CRC 正确）；尾部 496×0xFF；与 M3b 逐字节相同。

### 1.5 容量

- KernelB.bin 4,419,672 < 0x4E0000：余 **692,136**；< 0x500000：余 **823,208**。
- root.squashfs 5,727,982 ≤ 0x6fff34：余 **1,611,846**；RootfsB total 0x576a62 ≤ 0x1c00000。
- rootfs 末尾绝对地址 `0x2900000+0x5766ee = 0x2e766ee < 0x3000000`（rootfs_data 起点；DTS `en7523-sr3101fa.dts`：mtd10 RootfsB `0x2900000+0x1c00000`；rootfs_data `0x3000000..0x4500000`；mtd 表与设备 `/proc/mtd` 一致）。
- 结论：容量/布局 PASS。P2-4/P2-5 仅文案。

---

## 2. root.squashfs 内容与权限（内容 PASS；权限 **P0**）

### 2.1 解包与权威树一致性 — PASS

```
$ m3-work/openwrt/staging_dir/host/bin/unsquashfs4 -d /tmp/m3c-sqfs x3-owrt/out/build/root.squashfs
created 888 files / 131 directories / 219 symlinks / 0 devices(non-root 无法 mknod；元数据见下) / 0 hardlinks
$ diff -r --no-dereference /tmp/m3c-sqfs m3-work/m3c-rootfs | wc -l
0
```
- `unsquashfs4 -ll` 元数据：`squashfs-root/dev/console` = `crw------- root/root 5,1`（`-p '/dev/console c 600 0 0 5 1'` 生效；M3b 同）；`-p '/dev d 755 0 0'` 因源树已有 `dev/` 被忽略（mksquashfs 日志 "Pseudo file \"dev\" exists…Ignoring"），与 OpenWrt image.mk 行为一致。
- `m3-work/m3c-rootfs` 与 `root-airoha` 内容 diff 仅 6 个文件（wireless / authorized_keys / modules.conf / 90-x3-wed / eeprom / mt7915e.ko）；`root-airoha` 与 **M3b 已发布 squashfs 解包树内容 diff = 0**（另 `diff` 验证 M3b 解包 == root-airoha，0 行）→ "root-airoha 未变" 成立。

### 2.2 与 M3b 内容差异 — 恰好 6 个文件，无新增/删除/残留 — PASS

全树 sha256 逐项比对（`find … sha256sum`）：仅 6 项变化，无新增/删除文件：

| 文件 | M3b sha256 | M3c sha256 | 说明 |
|---|---|---|---|
| etc/config/wireless | `43a02a3c…` | `2163b992…` | 仅 radio1 `153/HE80`→`36/HE160`（diff 仅 2 行） |
| etc/dropbear/authorized_keys | `d5424de3…` | `d0d7c298…` | 新 key（见 §5.4） |
| etc/modules.conf | `3c8931fd…` | `0ce3df84…` | `options mt7915e wed_enable=1 npu_rx=0` |
| etc/uci-defaults/90-x3-wed | `71d48083…` | `01438cb9…` | 同步写 `wed_enable=1 npu_rx=0` |
| lib/firmware/mediatek/mt7916_eeprom.bin | `3ed7ca6b…` | `3ee61800…` | 原厂 4K（§3） |
| lib/modules/6.18.64/mt7915e.ko | `3b942ab5…` (183,264B) | `c0fed77f…` (1,140,796B) | npu_rx 补丁版（§4） |

测试残留检查（M3c 树）：无 `/www/_wifi*`、`/www/cgi-bin/_up`、`/www/_bench*`、`/etc/_m3*`、`/etc/_m2marker`、`/tmp/*`、`*.bak/*.orig` 等；`/www` 仅 `index.html`、`cgi-bin/luci` 及 cgi-* 符号链接与 luci-static；`/etc/rc.local` 为默认 `exit 0`；`/etc/config/rpcd`、`/etc/shadow`、`/etc/passwd` 与 M3b 逐字节相同（全树比对已覆盖）。root 口令 hash 与 admin 由 `99_x3_setup` 首启写入（未改；脚本内 `HASH='$1$x3salt$TPw89o9hG3WUDpaSGla/50'`，admin `$1$x3admin$0eZtEkenXfACKQVtXWgfq1`）；设备 overlay 实测 `/overlay/upper/etc/shadow` root hash 即该值、`/overlay/upper/etc/config/rpcd` 含 admin 条目 → 与声明一致。`platform.sh` 的 `leishen,sr3101fa) … return 74` 拒绝逻辑与 M3b 相同（未变）→ 74/1 拒绝完好。

### 2.3 **P0：全树权限回归（根因 + 机制 + 影响）**

**事实（直接元数据证据）**：

```
# M3c squashfs 元数据
-rwx------ root/root  425997 bin/busybox
-rwx------ root/root  557759 lib/libc.so
-rwx------ root/root  100379 sbin/procd
-rwx------ root/root   24690 sbin/ubusd
-rwx------ root/root  189495 sbin/ujail
-rwx------ root/root  266585 usr/sbin/dnsmasq
-rwx------ root/root 1053473 usr/sbin/hostapd
-rwx------ root/root   49790 usr/sbin/uhttpd
-rwx------ root/root    1157 usr/lib/dnsmasq/dhcp-script.sh
-rwx------ root/root    425997 bin/busybox
# M3b squashfs 元数据（同一批文件）全部为 -rwxr-xr-x
# 源树：m3c-rootfs/sbin/ubusd=700、lib/libc.so=700、bin/busybox=700；root-airoha 对应=755
```

全树统计（M3b→M3c 元数据逐项比对，1239 inodes）：

- 普通文件 888：**881 个 0755→0700**；`authorized_keys` 0755→0600；`modules.conf`、`eeprom` 0755→0644；仅 4 个保持 0755：`etc/group`、`etc/uci-defaults/90-x3-wed`、`lib/apk/db/scripts.tar.gz`、`lib/modules/6.18.64/mt7915e.ko`。
- 目录 131：**全部 0755→0700**。
- 符号链接 219：全部 `lrwxr-xr-x→lrwx------`（Linux 忽略 symlink 权限，无影响）。
- 设备节点 1（`/dev/console`）：0700→0600（`-p '/dev/console c 600 0 0 5 1'` 正常，M3b 也是 0600）。

**根因**：`m3c-rootfs` 是从 `root-airoha` 以 `cp -r`（未 `-a/-p`）方式在 **umask 077** 下复制：内容/mtime 保留（旧文件 mtime 仍 `2026-12-31 00:00:57`，改动文件 10:25），但新文件权限 = 源 0755 & ~077 = 0700；随后 6 个改动文件里 `modules.conf`/`eeprom` 被以 0644 重写、`authorized_keys` 显式 0600、`90-x3-wed`/`mt7915e.ko` 显式 0755（或 umask 022 写入）。`mksquashfs` 按源文件模式写入 squashfs（`-root-owned` 只改属主，不改 mode）→ 镜像整树 0700。`root-airoha` 本身仍是 0755（未改）；M3b 镜像也是 0755。

**P0 触发链（代码级 + 现场证据）**：

1. 设备当前（M3b rootfs，0755）实测：`ps w` → `728 ubus 1016 S /sbin/ubusd`，`/proc/728/status`：`PPid: 1`、`Uid: 81 81 81 81`、`Gid: 81`、cmdline `/sbin/ubusd` → ubusd 以 **uid 81(ubus)** 运行，由 procd 启动。
2. procd 源码（`m3-work/openwrt/build_dir/target-arm_cortex-a7_musl_eabi/procd-default/procd-2026.11.03~fb611687`）：
   - `state.c:141-165`（`STATE_UBUS`）：`p = getpwnam("ubus")`（`/etc/passwd` 0700 root，procd 为 root 可读 → 命中 `ubus:x:81:81`）；`service_start_early("ubus", "/sbin/ubusd", p?"ubus":NULL, p?"ubus":NULL)`。
   - `service/service.c:1222-1253`：实例 `user="ubus"`、`group="ubus"`、`respawn=[3600,1,0]`；`service_handle_set(... "add" ...)` 立即创建并启动实例。
   - `service/instance.c:608-737`（`instance_run`）：子进程在 `execvp` 前执行 `initgroups(in->user, in->pw_gid)` → `setgid(81)` → **`setuid(81)`** → `execvp("/sbin/ubusd")`。
   - 在 M3c 上：`/sbin/ubusd` 为 0700 root → uid 81 无执行权 → `execvp` 返回 **EACCES**（即使 ubusd 是 0755，解释器 `/lib/ld-musl-arm.so.1`→`/lib/libc.so` 也是 0700 root → 同样 EACCES）；子进程 `exit(127)`。
   - `procd.c:127-130`：`getpid()==1` → `procd_state_next()` → `STATE_EARLY` → … → `STATE_UBUS`。
   - `ubus.c:50-96`：`procd_connect_ubus()` 起 50ms 定时器；`ubus_connect()` 失败 → `timeout_retry()`（50→100→200→400→800→1000ms 上限）**无限重试**；只有 `ubus_connect_cb` 成功才调用 `procd_state_ubus_connect()`（`state.c:218-222`：仅当 `state==STATE_UBUS` 时 `procd_state_next()`）。
   - `STATE_INIT`（`state.c:167+`）才 `procd_inittab()` + `procd_inittab_run("sysinit")` → `/etc/init.d/rcS S boot`。**到不了** → netifd / dropbear / uhttpd / rpcd / wpad / dnsmasq / odhcpd / firewall 全部不启动。
   - ubusd 实例 `respawn_retry=0` → `instance_respawn_schedule`（instance.c:903-927）不触发 crash-loop 停止，`respawn_timeout=1s` → 每 1s 重试 exec（继续 EACCES）；procd 继续无限等 ubus。
3. 结果：**clean 首启后设备无网络、无 SSH(22)、无 Web(80)、无 WiFi**；内核日志有 `- early -` / `- ubus -` 后停住（无 `- init -`/`- init complete -`）；用户只能串口/回 stock A（`fhbootflag set 0`）。当前 A 槽 stock 完好、flag 工具可用 → 可恢复，但属**软砖级 P0**，绝不能刷入。

**为什么现有测试没发现**：设备当前跑的是 **M3b rootfs(0755) + overlay**；`out/说明.txt` 的 33/33 也是在该状态（旧 tclinux）上跑的。M3c 的新 squashfs 从未 clean 启动。`x3_flash.py postcheck` 也不检查文件权限/ubusd 可执行性（且 P0 下 SSH 根本连不上）。

**修复建议（最短路径）**：
1. 重建 `m3c-rootfs`：用 `cp -a`/`rsync -a` 从 `root-airoha` 复制（保留 0755），再按原样应用 6 个文件改动并显式设权限：
   - 目录全部 0755；可执行/共享库（`bin/`、`sbin/`、`usr/bin/`、`usr/sbin/`、`usr/libexec/`、`lib/*.so*` 实体、`lib/modules/*.ko`、`usr/lib/*.so*`、`usr/sbin/hostapd` 等）0755；其余数据文件 0644；
   - 推荐直接与 M3b 对齐（全树 0755 即可，M3b 已验证可启动；仅把 `authorized_keys` 0600、`modules.conf`/`eeprom` 0644 作为改进；`/etc/shadow` 可 0600 但非必需）。
   - 简单做法：`chmod -R a+rX m3c-rootfs` 后再把 `etc/dropbear/authorized_keys` 设 0600、`etc/modules.conf`/`eeprom` 0644、`90-x3-wed`/`mt7915e.ko` 0755（`chmod -R a+rX` 对 0700 文件会得到 0755，满足可执行；再按需下调数据文件）。
2. 重新 `mksquashfs4` → `x3_image_pack.py pack` → 更新 `out/`、`out/build/SHA256SUMS.txt`、`out/SHA256SUMS.txt`、`pack.log`/`verify.log`、`tclinux_info` 五元组（rlen/data_len/sha1 会变）→ 重跑 `x3_verify_out.py` → 重新审核。
3. **clean 首启**（清 overlay 后）复验：`ps` 中 `ubusd` uid 81、`ntpd` uid ntp、`dnsmasq` uid dnsmasq；SSH/Web/WiFi/overlay/NPU 参数；`/etc/modules.conf` 生效 `wed_enable=1 npu_rx=0`；`npu_rx` debugfs started:0；`txpower_sku` 非空；5G ch36 160MHz 起来；再测速。

### 2.4 次级影响（修好 P0 后仍需处理的同源问题）

- **P1-1 ntpd**：`/etc/init.d/sysntpd` 用 `procd_set_param user ntp` + `group ntp`（设备实测 `ps`: `2757 ntp … /usr/sbin/ntpd -n -N -S …`；ujail 参数 `-U ntp -G ntp`）。ujail 以 root 建 jail 后 `setuid(123)` 再 exec；jail 内 `-r /usr/sbin/ntpd` 的 bind 源是 `/bin/busybox`（M3c 0700 root），`/lib/ld-musl-arm.so.1` 的 bind 源是 `/lib/libc.so`（0700 root）→ 执行/加载 EACCES → ntpd 失败（`ntp` 用户无法运行）。影响：无 NTP 同步（当前设备时间即构建时间附近，靠 sysfixtime）；日志重试。M3b 0755 下正常（设备实测 ntpd 在跑）。
- **P1-2 dnsmasq**：`/etc/init.d/dnsmasq` 以 root 启动（无 `-U/-G`），dnsmasq 自身按 `user=dnsmasq`/`group=dnsmasq` drop 到 453；jail 内 bind-mount 的源文件保持 0700 root：
  - `/etc/ethers`（`read-ethers`）、`/etc/hosts`、`/etc/passwd`：drop 后读会 EACCES（`/etc/passwd`/`group` 只在 drop 前 `getpwnam` 用，root 可读，OK；`/etc/ethers` 若在 drop 后读则失败；`/etc/hosts` 配置未直接引用，影响小）；
  - `/usr/lib/dnsmasq/dhcp-script.sh`（0700 root）与 jail 内 `/bin/sh`→busybox（0700 root）：DHCP lease 事件时 dnsmasq 以 uid 453 执行脚本 → 必 EACCES → `ubus call hotplug.dhcp` 事件丢失（hostname/租约 hotplug）；`/usr/share/dnsmasq/*.conf` 若在 drop 后读取亦失败（`conf-file` 在启动早期以 root 读，风险较低，需实测）。
  - 修权限后需实测：`logread` 无 `failed to … Permission denied`、DHCP 客户端拿租约、`/tmp/dhcp.leases` 正常、hotplug 事件正常。
- 其他进程：`hostapd` 为 root-in-ujail（无 `-U/-G`，设备实测 root）→ 0700 文件 root 可读，**不受影响**；uhttpd/rpcd/dropbear/netifd/odhcpd/firewall/ubusd 之外的 daemon 均为 root（`/etc/init.d` 中仅 `sysntpd` 有 `procd_set_param user`；`dnsmasq` 为自 drop；`ubusd` 为 procd 内置 user=ubus；`hostapd` root）；`/etc/passwd` 中 `ntp/dnsmasq/ubus` 为系统用户。故非 root 受损面 = **ubusd（P0 致命）+ ntpd + dnsmasq 部分**；root 服务（WiFi/Web/SSH/网络）在 ubusd 修复后理论上不受 0700 影响（但仍建议整树恢复 0755，避免隐蔽问题，如未来非 root 服务、`su`/`nobody` 场景、`/etc/shadow` 0700 对某些工具等）。

---

## 3. 原厂 EEPROM — PASS（来源与内容独立核对）

| 项 | 实测 |
|---|---|
| 原厂 `/fhdata/wlan/RT30xxEEPROM_5.bin`（`x3-owrt/backup_fhconf_fhdata_20261230.tar.gz` 内） | 20480B；md5 `d64a3a4eb2bb48ec1645c0c1fc7c616c`；sha256 `7c58d93a278795d7506156f74f945537aa5a2d900f59645a1f5ad2d31746d71e` |
| `patches-m3/wifi-cal/RT30xxEEPROM_5.stock.bin` | 与备份内文件逐字节相同（`cmp` 一致） |
| 前 4096B | sha256 `3ee6180009153fa6a9e2193e771b2ea48d4a1fa6711ddc35e07132c5e9669e52`；md5 `606fa754a1a7239775212b49a07d0af4` = `mt7916_eeprom.stock-4k.bin` = `m3c-rootfs/lib/firmware/mediatek/mt7916_eeprom.bin` |
| `RT30xxEEPROM_5.etc-20k.bin` | md5 `e0693553eb25fdcb121c149a707e3e67` = `x4-re/x3_dump/x3_rootfsA/etc/RT30xxEEPROM_5.bin` = `x3_rootfsB/etc/…`；与 stock 20K 相差 **53 字节**（`cmp -l | wc -l`） |
| `l1profile.dat`（x3_rootfsA `usr/etc/Wireless/l1profile.dat`） | `INDEX0=MT7916`、`INDEX0_EEPROM_size=0x5000`、`INDEX0_EEPROM_name=RT30xxEEPROM_5.bin`、`INDEX0_EEPROM_offset=0x0` |
| mt76 源码 | `mt7915/mt7915.h:60 MT7916_EEPROM_SIZE 4096`；`mt7915_eeprom_name()` 返回 `mediatek/mt7916_eeprom.bin`；`mt7915_eeprom_load_default()` 校验 `fw->size >= mt7915_eeprom_size(dev)` 后 `memcpy(eeprom, fw->data, 4096)`；`mt7915_eeprom_init()`：efuse 不足（`-EINVAL`）→ 打印 `eeprom load fail, use default bin` → 加载 default bin |
| M3b 通用文件 | 4096B；sha256 `3ed7ca6b67ca3ef2e915c71fc7c0fc5e745cb87e441b7c5305b6bdf47fc155d6`；**3553/4096 为零字节**；与 stock 4K 相差 **726 字节**（含 TX power/校准区） |

- 设备实测（测试 overlay 中 `mt7916_eeprom.bin` sha = `3ee61800…` = M3c 文件）：`txpower_sku` 非空且为真实表（5G：VHT/HE 各 MCS/RU 行 37/36/34/32 等；2.4G：34/32 等），`iwinfo phy1-ap0` Tx-Power 23 dBm、`phy0-ap0` 20 dBm；5G 站点信号 -25~-35 dBm（原厂校准生效）。
- **口径修正（P2-3）**：换原厂 4K 后 dmesg **仍打印** `eeprom load fail, use default bin`（本机 31.74s）；该消息是"efuse 为空→走 default bin"的正常回退日志，不是"EEPROM 文件坏"；真正修的是 default bin 文件内容。`说明.txt`/`M3_acceptance §14` 的"（eeprom load fail, use default bin）"归因需改。
- 未验证：20K 中后 16K 的用途（mt76 只用前 4K，`MT7916_EEPROM_SIZE=4096`，`memcpy` 只取 4096）；53 字节差异的具体字段未逐一解析（不影响"取原厂 4K"的结论）。

---

## 4. mt7915e.ko（npu_rx 补丁）与 `npu_rx=0` 路径 — PASS（附风险说明）

### 4.1 产物与来源

- `m3-work/m3c-rootfs/lib/modules/6.18.64/mt7915e.ko` = `m3-work/mt7915e.npuroff.ko` = `m3-work/m3c/mt7915e.npuroff.ko` = 树内 `m3-work/src/mt76-master/mt7915/mt7915e.ko`：1,140,796B，sha256 `c0fed77f57a6111342bfa4ddf8c3a9f99ae0bef14ce31a4eba84ae452a502984`；ELF ARM relocatable，**with debug_info, not stripped**（M3b：183,264B，`3b942ab5…`，not stripped 无 debug_info；同一 mt76 源 `7e8c58b5`）。
- `.modinfo`：`vermagic=6.18.64 SMP mod_unload ARMv7 p2v8`（**与 M3b 完全相同**）、`depends=mt76-connac-lib,mt76,mac80211,cfg80211`（同 M3b）、`license=Dual BSD/GPL`、`name=mt7915e`、`parmtype=npu_rx:bool` + 原有 `wed_enable/enable_6ghz/sr_scene_detect/coredump_memdump`。
- 源码树：`m3-work/openwrt/package/kernel/mt76/Makefile` `MT76_LOCAL_DIR:=$(TOPDIR)/../mt76` → `m3-work/mt76`→`src/mt76-master`；`mt7915/*.c` 中**仅 `npu.c` mtime 为 12-31 03:49**，其余均 12-13 01:57；`npu.o`/`mt7915e.ko` 04:04 重建（`mt7915e.ko` 与镜像文件同 sha）；`.npu.o.cmd` 记录源码路径 `/tmp/m3/openwrt/../mt76`（即该树）→ 模块确由该树构建。
- 补丁 `x3-owrt/patches-m3/wifi-cal/mt76-npu-rx-module-param.patch` 与 `npu.c` 实际改动逐项核对一致：
  - 新增 `static bool npu_rx_enabled; module_param_named(npu_rx, npu_rx_enabled, bool, 0644); MODULE_PARM_DESC(...)`（默认 false=0）；
  - 门控点：`mt7915_npu_active()` 返回 `npu_rx_enabled && !!dev->npu`；`mt7915_npu_start()`、`mt7915_npu_stop()` 开头 `if (!npu_rx_enabled) return 0;`；`mt7915_npu_ba()` 改 `if (!npu_rx_enabled || !dev->npu)`；`mt7915_npu_sta_clear()` 改 `if (!npu_rx_enabled || !dev->npu || …)`。
  - `mt7915_npu_init()` / `mt7915_npu_cleanup()` / `mt7915_npu_rx_ring()` **未门控**（init 仍在 probe 运行；cleanup 照常释放）。
- 现场证据：设备 `/sys/module/mt7915e/parameters/npu_rx = N`、`wed_enable = N`（测试 overlay 的 `wed_enable=0 npu_rx=0`）；overlay 中模块 sha = `c0fed77f…` = M3c 模块 → **该精确二进制已在 6.18.64 内核上加载运行**（vermagic/ABI 已验证）。
- 符号：`strings` 见 `npu_rx`、`__param_npu_rx`、`mt7915_npu_{active,start,stop,ba,sta_clear,init,cleanup,rx_status,rx_ring,debugfs}` 等（`nm` 未逐符号列，用 strings 与 modinfo 交叉确认）。

### 4.2 `npu_rx=0` 且 `mt7915_npu_init` 仍运行的路径分析

- **init 仍执行**（`dma.c:457`）：分配 BA pool、队列、`request_irq(..., "mt7915-npu-rx")`（随后 `airoha_npu_wlan_disable_irq()` 关闭，IRQ 处于"已申请但未使能"）、`WLAN_FUNC_SET_WAIT_HWNAT_INIT=1`、`FORCE_TO_CPU=0`、`PCIE_PORT_TYPE`、`DRIVER_MODEL`、`DRAM_BA_NODE_ADDR`，打印 `NPU RX: model …, port …, open-network PPE ingress`，`priv->direct=true`。设备实测：dmesg 有 `NPU RX: model 3, port 0, open-network PPE ingress`；`/sys/kernel/debug/airoha_npu/status`：`firmware: v8.0.0`、`cores: 4`；`counters`：`mbox_requests 12 / mbox_success 12 / mbox_errors 0 / mbox_timeouts 0`；`WED0/WED1 registered`（dmesg 1.98/1.99s）。
- **start 被门控**：`dma.c:262 mt7915_dma_start()` 调 `mt7915_npu_start()` 返回 0（未发布 ring：未写 `q->desc_dma`/`NPU_INIT_DONE`，未 `napi_enable`，未 `enable_irq`）→ `dma_start` 继续正常使能 WPDMA TX/RX 与普通中断。
- **RX 走普通 mt76 路径**：`dma.c:556/602` 因 `mt7915_npu_active()==false` 走 `mt76_queue_alloc()`（`MT_RXQ_MAIN`/`MT_RXQ_BAND1`），不再调用 `mt7915_npu_rx_ring()`；`dma.c:323/356` 因 active=false **不再**从 WED/主机中断掩码清除 RX 位；`mac.c:1087-1089` 的 `mt7915_npu_rx_status()` 被跳过；`main.c:425` 的 SET_KEY→npu_ba、`main.c:1017/1027` 的 `npu_ba`、`main.c:422/437/793/931/1903` 的 `npu_sta_clear` 均因门控为 no-op。
- **WED 版本**：`kernel-git/drivers/net/ethernet/airoha/airoha_wed.c`：`hw->version = 1`（注释 "WED version 1 (TX offload only, no RX capa)"）→ `mtk_wed_get_rx_capa()` 返回 false → `dma.c:548/594` 的 `MT_WED_Q_RX` 分支不生效；`wed_enable=1 + npu_rx=0` 时 `dma.c:315-353` 把含 RX 位的 `wed_irq_mask` 交给 WED；`airoha_wed.c:1462-1489 mtk_wed_irq_get()` 用 `mask | tx_tbit` 读 WED 状态并 `return val & mask`，`mt7915/mmio.c:825-850 mt7915_irq_tasklet()` 在 WED active 时经 `mtk_wed_device_irq_get(wed, irqmask)` 取回中断位再按普通位处理 → **RX 完成中断经 WED 转发回 mt76**，RX ring 仍是普通 mt76 ring → 逻辑自洽（与 lead 实测 `wed_enable=1,npu_rx=0` 上行 316–351 一致）；`wed_enable=0` 时直接走 WLAN IRQ（当前设备实测该组合：AP/客户端正常）。
- **清理/卸载**：`dma.c:643` active=false 跳过 `npu_stop`；`dma.c:704`/`pci.c:201` 仍调 `mt7915_npu_cleanup()` → `npu_stop`（门控 no-op）→ `free_irq`（已申请）/`netif_napi_del`/释放 BA pool/`airoha_npu_put`/`airoha_ppe_put_dev`，`dev->npu=NULL`。无泄漏/悬空。
- **风险结论**：默认 `npu_rx=0` 路径在代码上自洽，且本机以同一模块运行（wed=0,npu_rx=0）AP 正常、`npu_rx` debugfs `started:0/direct:1/interrupts:0/descriptors:0/packets:0`、NPU mbox 12/12、WED0/1 注册、客户端 2401.9Mbps HE160 关联。残余风险：
  1. 当前设备是 `wed_enable=0`；M3c 镜像默认 `wed_enable=1 npu_rx=0`（`modules.conf`），该组合 lead 在 §14 测得上行 316–351，但本次无法在不改设备状态的前提下独立复测 → **刷后必测**（postcheck 的 `wed_enable=Y/N` 均接受，不能区分）。
  2. `npu_rx` 为 0644 可写；运行期 0→1 只翻转 active 不启动 ring → 状态不一致（P2-6）。
  3. `HWNAT_INIT=1` + `FORCE_TO_CPU=0` 仍在 NPU 侧设置（init 不变）；NPU ring 未发布，理论上 NPU 不会写 host；若固件把 open-network BA 帧送往未发布 ring，只会丢帧/无效果（实测正常路径工作）。未发现功能性回归证据。

---

## 5. 配置与脚本 — PASS（附交互说明）

### 5.1 wireless（ch36/HE160）

- `diff M3b M3c` 仅：`channel '153'→'36'`、`htmode 'HE80'→'HE160'`（radio1）；radio0（2.4G ch9 HE40 noscan）、country CN、SSID `X3`/`X3_5G`、key `change-me-wifi`、macaddr `f0:11:22:33:44:60`/`:38`、encryption psk2 均未变。
- 三处同步：`m3c-rootfs/etc/config/wireless` == `out/build/wireless.x3.conf` == `m3-work/openwrt/target/linux/airoha/en7523/base-files/etc/config/wireless`，sha256 均 `2163b9925cfac811068bfc22b9cf178b8e6e1b199071a4ea5d78c4f8492eeb8a`。M3b 备份：`out-m3b/build/wireless.x3.conf` == M3b rootfs（`43a02a3c…`）。
- 设备实测（overlay 同配置）：`iw dev`：`phy1-ap0` ch36 (5180 MHz) width **160 MHz** center1 5250，SSID X3_5G，addr :38；`phy0-ap0` ch9 40 MHz center1 2442，SSID X3，addr :30。`iwinfo`：HE160 23 dBm / HE40 20 dBm。hostapd 配置 `country_code=CN, channel=36, he_oper_chwidth=2, he_oper_centr_freq_seg0_idx=50, vht_oper_chwidth=2`；`ieee80211h=1`（DFS）。
- DFS/CAC：boot 02:18:43 → `phy1-ap0: interface state DFS->ENABLED` / `AP-ENABLED` 于 02:20:38（内核 `[109.46s]`）→ **~115s**；期间 `Can't set DFS state for freq 5220/5240 MHz` 警告（160MHz 块含 ch44/48，hostapd 对块内非 DFS 频点的常规提示；AP 最终正常起）。与文档「5G AP ~100–115s 才 ready」一致。3 台 5G 客户端（2401.9Mbps HE-MCS11 HE-NSS2 160MHz ×2 + 一台 6Mbps 等）关联。
- `30-x3-flowtable`：仅 `ACTION=add` 且 `INTERFACE=phy*-ap*` 触发 `sleep 15; /etc/init.d/firewall reload`；2.4G 早、5G ~110s 后 → 约 125s 再 reload 一次，无害；与 160MHz/DFS 无冲突（`nft list flowtables` 中 AP 设备加入由 fw4 重载完成，属 flash/wifi 审核范围）。

### 5.2 modules.conf / 90-x3-wed / 99_x3_setup / boot

- `etc/modules.conf` 末行 `options mt7915e wed_enable=1 npu_rx=0` + 注释（正确）；`90-x3-wed`：`sed -i "s/^options mt7915e .*/options mt7915e wed_enable=1 npu_rx=0/" /etc/modules.conf || echo … >> …`，`sh -n` OK；`99_x3_setup`、`30-x3-flowtable`、`wpad`、`sysntpd`、`dnsmasq`、`boot` 均 `sh -n` OK。
- `boot` 的 `uci_apply_defaults`：按 `ls` 顺序（90-x3-wed 先于 99_x3_setup）执行、成功后 `rm -f`。`/etc/init.d/boot` 不覆盖 `modules.conf`；`modules.conf` 由 kmodloader 读取（M3b 审核已核）；`90-x3-wed` 只改 `options mt7915e` 行，不会破坏其它行。
- **旧 overlay 交互**：当前设备 overlay upper 的 `/etc/uci-defaults/` 有全部脚本的 whiteout（`c---------`，含 `90-x3-wed`）→ 若保留旧 overlay，新 `90-x3-wed` 不会执行。但：① `x3_flash.py` 写整块 `RootfsB.pad`（mtd10 0x1c00000，覆盖 rootfs_data 0x3000000..0x4500000；0xFF 从 0x576a62 起）→ **刷 M3c 会清 overlay**（与 `flash_plan §7.8` 一致；DTS 分区布局已核）；② 即便旧 overlay 保留，模块 `npu_rx` 默认 0 也保证行为正确（旧 `modules.conf` 写 `wed_enable=1` 时 npu_rx 仍 0）。故 90-x3-wed 是双保险，非阻塞。
- 99_x3_setup：root hash/admin/rpcd/firewall/flow_offloading/hostname/LAN 静态 192.168.1.13 等与 M3b 相同（未改）；与 90-x3-wed 无冲突（改不同文件）；`chmod 600 /etc/shadow`、`chmod 600 authorized_keys` 在首启生效（rootfs 内 shadow 为 `root:::` 空口令占位，首启前无口令；与 M3b 相同）。
- `platform.sh`：`leishen,sr3101fa` 分支 `return 74` 拒绝 sysupgrade（`lib/upgrade/platform.sh:145-150`），未变。

### 5.3 authorized_keys / 恢复

- M3c `etc/dropbear/authorized_keys`（88B，0600）：`ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAA<REDACTED> <your-key-comment> <host>@nas
- 旧 key `<user>@nas` 已从镜像移除（M3b 为旧 key 105B；M3c 仅 1 行新 key）。
- 注意：当前设备 overlay `/overlay/upper/etc/dropbear/authorized_keys` 仍含 **旧+新两把 key**（2 行）；M3c clean 刷入（清 overlay）后旧 key 消失；root 口令仍由 99_x3_setup 设为 `$1$x3salt$TPw89o9hG3WUDpaSGla/50`（overlay 实测同值）→ 即使新 key 丢失，root 口令可恢复（与声明一致）。
- 恢复影响：旧私钥已丢失 → 若回滚到 **M3b 镜像**（旧 key only）将无法用新 key SSH，需 root 口令或重新写 overlay；文档已提示回 M3b 用 out-m3b（root 口令仍可用）。P2 提示：回 M3b 后 SSH key 不匹配，属预期，需在回退说明写明（`flash_plan §7.8` 只写"回 M3b 用 out-m3b"；建议补"新 key 不被 M3b 接受，用 root 口令或先加 key"）。

### 5.4 `x3_flash.py` postcheck 改动审阅

- 新增 `NPUPARAM:$(cat /sys/module/mt7915e/parameters/npu_rx)`；项 `M3 mt7915e params (npu_rx=N; wed_enable=Y/N)` 要求 `NPUPARAM:N|0` 且 `WEDPARAM:Y|N|1|0`（M3c 默认 wed=1→Y 通过；当前测试 overlay wed=0→N 通过）；`M3 NPU RX init (npu_rx=0: model/NPU RX log only)` 仅要求 dmesg 含 `NPU RX`（npu_rx=0 下由 init 打印；不会误要求 packets>0）；`M3 NPU fw version / NPU active` 用 `NPU fw version`/`firmware: vN`/`NPU RX`+`registered WED`/`PPE…` 组合；WiFi width 接受 `width: 80 MHz` 或 `160 MHz`；`is_m3` 由 `6.18.64`/`en7523_kite_npu` 判定。逻辑与 M3c 行为匹配，未发现误判点（`--tclinux` 需传 M3c 五元组，默认 M2 会 FAIL，已文档化）。
- 局限：postcheck 不校验 rootfs 文件权限/ubusd 可执行性，且 P0 下 SSH 不可达 → 无法替代 clean 首启验证；建议刷后手动加核 `ps`（ubusd uid 81、ntpd uid ntp、dnsmasq uid dnsmasq）、`ls -l /sbin/ubusd /bin/busybox /lib/libc.so`（应 755）、`logread | grep -i "Permission denied\|failed to"`。

---

## 6. 可复现性 — PASS

### 6.1 重打包（独立复跑 `x3_image_pack.py pack`）

```
$ python3 tools/x3_image_pack.py pack --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb \
    --squashfs out/build/root.squashfs --tpl-kernel x4-re/x3_dump/mtd7.bin --tpl-rootfs x4-re/x3_dump/mtd10.bin \
    --outdir /tmp/audit-m3c-repack --version 7.3.267.0_v000
→ kernel fit_total 0x436f58 hdr2_total 0x437058 klen 0x42fe87 rlen 0x5766ee；rootfs total 0x576a62 data_len 0x5766ee off_strings 0x576860 pad 436
→ KernelB 4c06f0bb… / RootfsB 49c054fe…
→ 与 out/ 6/6 逐字节 SAME（KernelB.bin/RootfsB.bin/KernelB.pad/RootfsB.pad/flag-B/flag-A）
```
- 同法用 M3b 输入（`out-m3b-20261231/build/{Image,dtb,root.squashfs}`）重打包：`9230446a…`/`46efd506…`，与 `out-m3b-20261231/` **6/6 SAME** → packer 确定性 + M3b 备份保真（与 `out-m3b/pack.log` 的"6/6 SAME"一致）。

### 6.2 root.squashfs 重建（对照 OpenWrt `include/image.mk`）

- `image.mk:96-108,282-284`：`-b 262144`（`CONFIG_TARGET_SQUASHFS_BLOCK_SIZE=256`）、`-p '/dev d 755 0 0' -p '/dev/console c 600 0 0 5 1'`、`-no-xattrs`（`CONFIG_SELINUX` 未设）、`-block-readers 4 -small-readers 4`（openwrt.config 值）、`-comp xz -Xpreset 9 -Xe -Xlc 0 -Xlp 2 -Xpb 2 -Xbcj arm`、`-nopad -noappend -root-owned`；无 `-processors`（mksquashfs4 自动 4 线程；日志 "Using 4 processors"）。与 lead 声称的 args 完全一致。
- 独立重建（mksquashfs4 4.7.5，`m3-work/openwrt/staging_dir/host/bin/mksquashfs4`，源 `m3-work/m3c-rootfs`，上述 args）：
  - 默认（当前时间）：大小 **5,727,982 完全相同**；sha 不同（`7cb0d513…`），差异仅 2 处：superblock `mkfs_time`（8..11）与 inode table 内 `/dev/console` 的 mtime（=mkfs_time；解压 inode table 后逐字节 diff 仅 2 字节）+ 对应 xz 块；其余数据/元数据逐字节相同。
  - 设 `SOURCE_DATE_EPOCH=1798683907`（=2026-12-31 10:25:07 +0800，即 lead 的打包时刻，来自原 superblock `mkfs_time`）重建 → sha256 **`6cce39aa22da56c68940948cedd1d1cc3e61c54b75fdd68715d909e85ffa0cda`，与 out/build/root.squashfs 逐字节相同**。
- 结论：`m3c-rootfs` + 上述 args 可完全复现 `root.squashfs`（唯一变量是构建时间戳；若要复现同一 sha 需 `SOURCE_DATE_EPOCH=1798683907` 或等价 `-mkfs-time`）。`out/build/root.squashfs` == `m3-work/m3c/root.squashfs` == RootfsB 内嵌 squashfs（sha1 862cd326…）。注意：修复权限后 `root.squashfs`/RootfsB/KernelB(rlen)/tclinux 五元组都会变，需重算。

---

## 7. M3b 备份与既往审核结论

- `out-m3b-20261231/`：`sha256sum -c SHA256SUMS.txt` 6/6 OK；`build/SHA256SUMS.txt` 11/11 OK；`x3_verify_out.py --outdir out-m3b-20261231 --quiet` → `B tclinux_info five: [0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66]`、`RESULT: PASS`；KernelB `9230446a…`、RootfsB `46efd506…`、KernelB.pad `68cdc9fe…`、RootfsB.pad `99037330…`、root.squashfs `14ce0b10…`（5,467,494B）、Image `52997093…`、dtb `6640028f…`、wireless `43a02a3c…`、flags 相同 —— 与历史记录一致；重打包 6/6 SAME。备份完好。
- `out-m3b/说明.txt` 与 `out/说明.txt` 内容不同（备份保留 M3b 时代文档）；`out-m3b/README-M3.txt` 不同 → 备份文档未被 M3c 文案污染（PASS）。
- 既往审核结论对 M3c 的适用性：
  - 内核/DTB/Image/FIT/HDR2 除 rlen 外未变（§1.4）→ `audit_m3_kernel`/`audit_4_addendum8`/`audit_5_addendum7` 关于内核、U-Boot 装载、NPU/WED 固件、thermal/cpufreq、flowtable、`platform.sh`、admin/root、overlay 机制、无测试残留的结论**仍成立**（内容层面；已抽查 `platform.sh`、`/etc/config/rpcd`、`/etc/shadow`、`/www`、`/etc/rc.local`）。
  - **但既往审核未覆盖 rootfs 文件权限**（M3b 全 0755 正常）；M3c 的 0700 回归是新增风险，不在旧结论保护范围内。
  - 设备现状核对：`/proc/cmdline` tclinux B=`0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66`（M3b）；`/dev/mtd7ro`=`68cdc9fe…`（M3b KernelB.pad）；`/dev/mtd8ro`=`57167b79…`；overlay 含测试模块（c0fed77f）、原厂 EEPROM、`wed_enable=0 npu_rx=0`、ch36/HE160、新 key（+旧 key）、admin、root hash、测试页 `_wifi_auto.html`/`_wifitest.html`/`cgi-bin/_up|_log`/`_bench64.bin` → **M3c 尚未刷入**（与 lead 描述一致；P2-1 文档「当前运行 = M3c」错误）。
  - 旧 overlay 测试页/旧 key 等残留只在设备 overlay，不在 M3c 镜像（§2.2）；M3c 刷入（RootfsB.pad 清 overlay）后消失。

---

## 8. 文档核对（进行中 + 发现的问题）

- 已含 M3c 内容：`out/说明.txt`、`out/README-M3.txt`、`reports/flash_plan.md §7.8`、`reports/M3_acceptance.md §14`、`reports/benchmark.md §8`、`reports/m3_port_notes.md`、`RE_X3.md`、`patches-m3/README.md`、`patches-m3/wifi-cal/README.md`（均 10:30–10:31 更新）；`audit_m3c_image.md`=本报告；`audit_m3c_flash.md`/`audit_m3c_wifi.md` 尚未出现（进行中，非阻塞）。
- 发现的问题：P2-1（当前运行=M3c 矛盾）、P2-2（5G 46≈23dBm vs 实测 37/23dBm）、P2-3（eeprom load fail 归因）、P2-5（rootfs 末尾量纲）、以及"其余同 M3b"未披露权限回归（P0 修复后自然消失，但建议文档/修复记录写明根因与修复，避免再犯）；`flash_exec_log.md §9` 未写（预期）。
- 与证据相符的文档声明：M3c 产物哈希/tclinux 五元组/容量（§1）；"rootfs-only delta、仅 6 文件"（内容层面）；"KernelB 与 M3b 仅差 rlen 3 字节"（✓，偏移见 P2-4）；"刷 M3c 会清 overlay"（✓，RootfsB.pad 覆盖 rootfs_data，DTS 布局已核）；"5G ch36 HE160、DFS CAC 60s、5G AP ~100–115s"（设备实测 ~115s）；"root 口令不变、admin change-me-wifi"（99_x3_setup/overlay 核实）；"新 SSH key"（✓，旧 key 已从镜像移除）；"无测试页残留"（✓ 镜像内）；"txpower_sku 真实功放表"（✓ 非空真实表；数值口径见 P2-2）；"eeprom load fail" 归因（P2-3）；"M3c 待刷/已刷以 flash_exec_log 为准"（当前未刷，flash_plan 写待审后执行 ✓）。
- 未独立核实的文档数字：吞吐量（上行 316–458、下行 490–555、原厂 900/200 对比、iPhone 80MHz、互联网测速等）属 lead 实测/benchmark，本审不重测（由 wifi 审核覆盖）；"信号 -60→-35dBm" 仅能核当前 -25~-35 dBm，无法复核修前值。

---

## 9. 未能验证 / 限制

1. **未 clean 启动 M3c**（禁止刷机/重启；设备为 M3b+overlay）→ P0/P1 由静态分析 + procd 源码 + M3b 现场证据推导；修复后必须 clean 首启实证。
2. `wed_enable=1 + npu_rx=0`（M3c 默认组合）未在本机独立复测（当前设备 wed=0+npu_rx=0）；仅有 lead §14 记录（316–351Mbps）与代码路径分析；刷后需测。
3. dnsmasq drop 后 `/etc/ethers`/`dhcp-script.sh` 失败为静态推导，未在 M3c rootfs 上实跑；修权限后需看 logread/租约/hotplug。
4. ntpd 失败为静态推导（exec/loader 0700）；修权限后需确认 `ps` 中 ntpd 以 ntp 运行、时间同步。
5. 吞吐/信号/客户端体验属实测类，未复测（wifi 审核）。
6. `SOURCE_DATE_EPOCH` 复现依赖 mkfs 时间戳；未验证 `mksquashfs4` 在不同 CPU 数下的并行输出稳定性（本机两次重建除时间戳外一致；同版本/同参数下 xz 块独立、顺序确定，风险低）。
7. 未逐一解析 20K 原厂 EEPROM 后 16K 与 53 字节差异字段（mt76 只取前 4K，不影响）。
8. 未逐符号 `nm` 列模块符号（用 modinfo/strings/源码/构建产物交叉确认）；未反汇编验证 `npu_rx` 门控机器码（源码 + 树内 .ko 同 sha + 设备 `/sys/module/.../npu_rx` 参数存在且为 N + npu_rx debugfs started:0 已构成行为证据）。

---

## 10. 最终判定

**NO-GO（当前 `out/` = M3c 不可刷）**。阻塞项：**P0-1 rootfs 全树权限 0700 导致 ubusd 无法以 ubus 用户启动、procd 卡死在 STATE_UBUS，clean 首启无网络/SSH/Web/WiFi（软砖）**；修复后仍需处理 P1-1（ntpd）、P1-2（dnsmasq 脚本/ethers）并重打包、重审核、clean 首启验证。除权限外，M3c 的镜像结构、EEPROM、模块补丁、wireless 160MHz 配置、脚本、SSH key、可复现性、M3b 备份均核验通过；P2 项为文档/口径/参数权限类，不阻塞但建议一并修。

**最短修复路径**：恢复 `m3c-rootfs` 权限（从 `root-airoha` 以 `cp -a`/`rsync -a` 重建或 `chmod -R a+rX` + 按需下调数据文件；确保 `sbin/ubusd`、`lib/libc.so`、`bin/busybox`、`usr/sbin/ntpd`、`usr/sbin/dnsmasq`、`usr/lib/dnsmasq/dhcp-script.sh`、所有 `.so`/目录为 0755）→ 重建 squashfs → 重打包 → 更新 `out/`+SHA256SUMS+pack/verify 日志+tclinux 五元组 → `x3_verify_out.py` → 本报告复核 + clean 首启（33/33 且 `ps` 用户/权限正确、5G 160MHz、txpower、npu_rx=0、wed=1 吞吐）→ 再放行。

---

## Round 2 (re-audit) — M3c rebuild #2（2026-12-31 11:05 打包；复核 11:00–11:12）

- 复核对象：rebuild #2 的 `out/`（KernelB `278cc2f7…`、RootfsB `5177983c…`、root.squashfs `e7a19493…`、tclinux `[0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ca]`）、`m3-work/m3c-rootfs`、新 `mt7915e.ko`（`acf62b82…`，`npu_rx` 0444）、`patches-m3/wifi-cal/`、文档与 `tools/x3_flash.py`。
- 只读复核：未写 `out/`、未刷机/重启、未改设备；设备只读 SSH 采样确认仍为 M3b + 测试 overlay（`mtd7ro=68cdc9fe…`、cmdline tclinux `…0x536d66`、overlay ko `c0fed77f…`、`wed_enable=N npu_rx=N`）。临时文件仅 `/tmp/audit-m3c2-*`、`/tmp/m3c2-sqfs`、`/tmp/tshack.*`。
- **结论：GO（P0 已关闭；无剩余 P0/P1；P2 见 §R2.9，均不阻塞刷写）**。轮 1 的 P0（rootfs 0700）、P1-1（ntpd）、P1-2（dnsmasq）、P2-1..P2-6 均已在镜像/文档中修复并经独立复核；唯一仍需刷后实证的是 clean 首启本身（本审禁止刷机，见 §R2.10）。

### R2.1 P0 修复复核：权限 — PASS（0700 回归已消除）

**源树 `m3-work/m3c-rootfs`**（`find -printf %m` 统计）：普通文件 **885×755 + 2×644（`etc/modules.conf`、`lib/firmware/mediatek/mt7916_eeprom.bin`）+ 1×600（`etc/dropbear/authorized_keys`）= 888**；目录 **131×755**；符号链接 219 个（Linux 忽略 symlink mode）。`diff -rq m3c-rootfs root-airoha` = **6 个文件**（wireless / authorized_keys / modules.conf / 90-x3-wed / eeprom / mt7915e.ko），其余逐字节 + 权限与 `root-airoha` 一致。

**squashfs 元数据**（`unsquashfs4 -ll x3-owrt/out/build/root.squashfs` 统计）：

```
885 -rwxr-xr-x   2 -rw-r--r--   1 -rw-------   1 crw-------   131 drwxr-xr-x   219 lrwxr-xr-x
```

- 关键可执行/库全部 755：`bin/busybox`、`sbin/ubusd`、`sbin/procd`、`sbin/ujail`、`lib/libc.so`、`usr/sbin/ntpd`(→busybox)、`usr/sbin/dnsmasq`、`usr/sbin/hostapd`、`usr/sbin/uhttpd`、`usr/lib/dnsmasq/dhcp-script.sh`、`lib/ld-musl-arm.so.1`(→libc.so)、`etc/init.d/wpad`、`lib/netifd/wireless/mac80211.sh`、`/etc/group`、`/etc/hosts`、`/etc/passwd`、`/etc/shadow`（755 与 M3b 一致；首启 `99_x3_setup` 再 `chmod 600`）、`etc/config/wireless`、`90-x3-wed`、`mt7915e.ko`。
- `modules.conf`/`eeprom` = 644、`authorized_keys` = 600（root 服务/内核固件加载/dropbear(root) 均可读；无功能问题）；`/dev/console` = `crw------- root/root 5,1`（伪节点正常）；`/dev/console` mtime = 10:54:28（构建时刻，见 §R2.5）。
- **P0 触发链解除核对**：`/sbin/ubusd` 0700→0755、`/lib/libc.so` 0700→0755；`/etc/passwd` 0755（procd root 可读）→ `getpwnam("ubus")` 命中 → procd `setuid(81)` 后 `execvp("/sbin/ubusd")` 及 musl 加载器均成功；procd 可连上 ubus → `STATE_INIT`/`rcS` 正常执行（机制同 M3b；设备 M3b 实测 ubusd `uid 81`、`PPid 1`）。**静态上 P0 已消除**（clean 首启待刷后实证，见 §R2.10）。
- **P1-1/P1-2 同源解除**：ntpd 需 exec 的 `/usr/sbin/ntpd`→busybox(755) + `libc.so`(755)；dnsmasq jail 内 `dhcp-script.sh`(755)、`/bin/sh`→busybox(755)、`/etc/ethers`(755)、`/etc/hosts`(755)、`/etc/passwd`(755) 对 uid 453/ntp 可读/可执行 → 轮 1 的 P1-1/P1-2 根因消失（刷后 `ps`/`logread` 再确认）。

### R2.2 内容与 M3b/轮1 差异 — PASS（仍恰好 6 个文件，无新增/删除/残留）

全树 sha256 比对（M3b vs rebuild #2）：**恰好 6 个文件变化，无新增/删除**；与轮 1 相比仅 `etc/modules.conf`（注释 1 行）与 `mt7915e.ko`（0444 重建）不同，其余 4 个改动文件逐字节同轮 1：

| 文件 | M3b sha256 | 轮2 sha256 | 备注 |
|---|---|---|---|
| etc/config/wireless | `43a02a3c…` | `2163b992…` | 同轮1；仅 radio1 `153/HE80`→`36/HE160` |
| etc/dropbear/authorized_keys | `d5424de3…` | `d0d7c298…` | 同轮1；1 行新 key，旧 key 已移除 |
| etc/modules.conf | `3c8931fd…` | `ec3accce…` | 新注释（0444/started=0）+ `options mt7915e wed_enable=1 npu_rx=0` |
| etc/uci-defaults/90-x3-wed | `71d48083…` | `01438cb9…` | 同轮1；写 `wed_enable=1 npu_rx=0` |
| lib/firmware/mediatek/mt7916_eeprom.bin | `3ed7ca6b…` | `3ee61800…` | 同轮1；原厂 4K |
| lib/modules/6.18.64/mt7915e.ko | `3b942ab5…` | `acf62b82…` | 0444 重建（见 §R2.3） |

- 解包 `/tmp/m3c2-sqfs` 与 `m3c-rootfs` `diff -r` = 0；无 `/www/_wifi*`、`/www/cgi-bin/_up|_log`、`/etc/_m3*` 等测试残留；`/etc/config/rpcd`、`/etc/shadow`、`/etc/passwd`、`99_x3_setup`、`30-x3-flowtable`、`wpad`、`mac80211.sh` 与 M3b 逐字节相同；`platform.sh` 的 `leishen,sr3101fa)` 拒绝（`return 74`，两处）完好；`90-x3-wed`/`99_x3_setup`/`30-x3-flowtable`/`wpad` `sh -n` OK；`/etc/rc.local` 默认。
- `authorized_keys`（600，88B）== `/tmp/x3_ssh_key.pub` == `x3-owrt/keys/x3_ssh_key.pub`（`x3-m3b`）；`keys/x3_ssh_key`（399B, 600, 目录 700）sha `32275306…` == `/tmp/x3_ssh_key`，`ssh-keygen -y` 公钥一致；root 口令仍由 `99_x3_setup` 首启写入 `$1$x3salt$TPw89o9hG3WUDpaSGla/50`（未改），admin `change-me-wifi` 同。

### R2.3 `npu_rx` 0444 模块重建 — PASS（与设备实测二进制仅差 build-id + 参数权限）

- 新模块：`m3-work/m3c-rootfs/lib/modules/6.18.64/mt7915e.ko` = `m3-work/mt7915e.npuroff.ko` = `m3-work/src/mt76-master/mt7915/mt7915e.ko`：1,140,796B，sha256 `acf62b82d3daf903f4c032a39c48a162516952e0b0f2fe9ce563869dab3dd573`，md5 `a22f9aa3c7cd8f6173b4751f2737319b`；`.modinfo` 的 `vermagic=6.18.64 SMP mod_unload ARMv7 p2v8`、`depends=mt76-connac-lib,mt76,mac80211,cfg80211`、`parmtype=npu_rx:bool` 等与 M3b/轮1相同。
- **二进制级 diff（新 vs 轮1 `c0fed77f…`）**：逐 section sha256 比对，**仅 2 个 section 不同：`.note.gnu.build-id` 与 `__param`**；`.text`/`.rodata`/`.modinfo`/`.debug_*`/符号表等全部逐字节相同（DWARF 不含常量，故 debug 段不变）。解析 `__param_npu_rx` 条目（`__param`+0x50）：name=`npu_rx`，**perm 字段 0x1a4(0644) → 0x124(0444)**，level/flags 不变。`npu.c:94 module_param_named(npu_rx, npu_rx_enabled, bool, 0444)`；补丁 `patches-m3/wifi-cal/mt76-npu-rx-module-param.patch` 已同步 0444 且与 `npu.c` 一致（门控 active/start/stop/ba/sta_clear 未变，默认 false=0）。
- 结论：**新模块与设备当前加载并实测的 `c0fed77f…` 在代码上完全等价，仅 `npu_rx` sysfs 变只读**；0444 P2 已修。设备仍加载轮1模块（`/overlay/upper/.../mt7915e.ko` = c0fed77f），新模块未在设备上 load 过，但差异仅为上述两项，风险可忽略；刷后以 `sha256sum /lib/modules/6.18.64/mt7915e.ko` == `acf62b82…` + `npu_rx=N`/debugfs `started: 0` 复核。

### R2.4 `out/` 产物完整性 / 结构 / 容量 — PASS

- `out/SHA256SUMS.txt` 6/6 OK；`out/build/SHA256SUMS.txt` 11/11 OK；`x3_verify_out.py` → `RESULT: PASS`（`B tclinux_info five: ['0x436f58','0x6d5c','0x42fe87','0xcc','0x5766ca']`；HDR2 total `0x437058` / CRC `0x6c74e113` / FIT `0x436f58` / koff `0x6d5c` / klen `0x42fe87`；RootfsB total `0x576a3e` / off_strings `0x57683c` / data_off `0xcc` / data_len `0x5766ca` / bytes_used 5,727,946）。
- 与 M3b：`KernelB.bin` 仅 3 字节差异 **0x54、0x55、0x56**（rlen `ca 66 57` vs `66 6d 53`；0x57=0）→ rlen `0x5766ca`；HDR2 其余/FIT/dtb/lzma/hash@1/strings/0x1b4 相同；RootfsB 非载荷区仅 `total`、`off_strings`、`size_struct`、`data_len` 各 3 字节 + trailer `hash@1` 20 字节（`13c5ba7651dbff45b24005a0fe7905c71d6c642f` == sha1(squashfs) 自算一致）；strings 78B 相同；尾部 436 全 0；`Image`/`dtb` 与 M3b 逐字节相同；flags 不变（`de01aa3f` / `842a3990`，CRC 正确）。
- 容量：KernelB.bin 4,419,672（<0x500000 余 **823,208**；<0x4E0000 余 **692,136**）；squashfs 5,727,946 ≤ 0x6fff34 余 **1,611,882**；RootfsB total 0x576a3e ≤ 0x1c00000。**rootfs 绝对末尾（含 0xcc FIT 头）= `0x2900000+0xcc+0x5766ca = 0x2e76796 < 0x3000000`**，余 1,611,882 → 与容量余量自洽（文档写 `0x2e766ca` 少了 0xcc，见 §R2.9 P2-A）。
- 独立重打包（stock `mtd7/mtd10` 模板，`x3_image_pack.py pack`）：`278cc2f7…`/`5177983c…`，与 `out/` **6/6 SAME**；`m3-work/m3c/pack/*` 与 `out/` 逐字节相同。M3b 输入重打包仍 **6/6 SAME** → packer 确定性 + M3b 备份完好。

### R2.5 root.squashfs 可复现性 — PASS（附 P2 关于 `/dev/console` 时间戳）

- `out/build/root.squashfs` == `m3-work/m3c/root.squashfs` == `e7a1949374d8c349f3fc9547cfdfc0fb0dd81d8c5705a91b0865ea1ef8e7404e`（5,727,946B）；superblock `mkfs_time=1798686300`（=2026-12-31 11:05:00 +0800）、inodes=1239、bytes_used 一致；6 个改动文件 mtime=11:05:00，其余文件 00:00:57；`/dev/console` mtime=10:54:28。
- 独立重建（OpenWrt `image.mk` 参数 + `SOURCE_DATE_EPOCH=1798686300`，`umask 022`）：大小相同；解压 inode table 逐字节比对**仅 2 字节不同**（offset 1852–1853 = `/dev/console` mtime），即我的重建 `10:59:36` vs 镜像 `10:54:28`；其余所有数据/inode/目录/字符串/mkfs_time 完全相同。
- 语义核实（mksquashfs4 4.7.5，小树实验 + 本轮实测）：`SOURCE_DATE_EPOCH` **= 设 mkfs_time=epoch，并把晚于 epoch 的 mtime 夹到 epoch**；本镜像 epoch（11:05:00）**晚于**实际构建时刻（10:54:28），所以伪节点 `/dev/console` 取真实构建时刻 10:54:28（不夹）。用 `LD_PRELOAD` 时间桩把 `time()` 固定为 `1798685668`（=10:54:28）再以 `SOURCE_DATE_EPOCH=1798686300, umask 022` 重建 → **sha256 = `e7a19493…`，与 `out/build/root.squashfs` 逐字节相同**（`cmp` 通过）。→ 源树 + 参数 + 构建秒完全可复现；**唯一非确定性来源是 `/dev/console` 伪节点 mtime（构建秒）**。
- 影响/建议（P2-B）：**现在（≥11:05）用同一命令重打**会把 `/dev/console` 夹到 11:05:00 → 仅该 inode 变化 → root.squashfs/RootfsB/KernelB(tclinux) 哈希都会变（内容/功能完全相同）。故 `e7a19493…` 只在构建秒=10:54:28 可复现；若要"任意时刻重打同 sha"，需把 `SOURCE_DATE_EPOCH` 设为 ≤ 构建时刻且 ≥ 6 文件 mtime（例如统一 6 文件 mtime 与 epoch 为某个过去时刻再打，或 11:05 之后重打一次并采用新哈希）。当前镜像本身内容/结构已逐字节验证，无需为此重刷。
- 注（轮1 口径更正）：lead 轮1 说的 "3370/4096" 指 **相同字节 3370（=4096−726）**；本审轮1 测得 726 不同、3553 零字节，与之一致；现 `patches-m3/wifi-cal/README.md` 已改为明确表述（"3370/4096 bytes identical, 726 differ; generic 3553/4096 zero"）→ 轮1 的歧义已澄清。

### R2.6 EEPROM / `5G 2→3 chains` / txpower 口径 — PASS（文档口径与实测一致）

- 原厂 4K 文件未变（sha `3ee61800…`、md5 `606fa754…`）；`MT7916_EEPROM_SIZE=4096`、`mediatek/mt7916_eeprom.bin` 路径未变。
- **"5G 2→3 chains" 独立佐证**：`WIFI_CONF` 字节（mt76 `MT_EE_WIFI_CONF` → 4K 内偏移 0x191）generic `0x52` → stock `0x5b`（自写扫描命中唯一候选）；设备 `iw phy phy1 info`：`Available Antennas: TX 0x3 RX 0x3`、`Configured Antennas: TX 0x1c RX 0x1c`（与文档 0x1c 一致）；设备 5G 站点 2401.9Mbps HE160（2SS）。`0x52→0x5b`、`Configured Antennas 0x1c` 均核实。
- txpower 口径（文档已按实测重写）：设备当前（stock EEPROM）`txpower_sku`：2.4G 最大 **34**、5G ch36 最大 **37**（不是 46）；`iwinfo` Tx-Power 2.4G 20 dBm / 5G 23 dBm；文档 `2.4G 34=17dBm；5G ch36/160MHz 28–37（最高 37=18.5dBm），ch149/80MHz 曾 36–46；iw 20/23–28`——与设备 2.4G 34 / ch36 37 / iw 20/23 吻合；ch149 的 36–46 为历史观测（当前设备 ch36，未复测，属 wifi 审核范围）。
- EEPROM 回退叙述已更正为"eFuse 失败→回退 default 文件（现为原厂 4K），dmesg 仍打印 `eeprom load fail, use default bin`"（设备实测仍打印该行）→ P2-3 已闭环；`0x54..0x56` 已写入说明/README/patches README → P2-4 闭环。

### R2.7 `x3_flash.py` / 文档一致性 — PASS（附 P2-A 绝对末尾、以及"未刷设备预期 32/33"说明）

- `postcheck` 参数断言（`tools/x3_flash.py:504`）：`M3 mt7915e params (npu_rx=N; wed_enable=Y)` 要求 `NPUPARAM:N|0` **且** `WEDPARAM:Y|1`（M3c 烘入 `wed_enable=1`→Y、`npu_rx=0`→N → clean boot 应 PASS）；`M3 NPU RX init (npu_rx=0: model/NPU RX log only)` 仅要求 `NPU RX`；`widths` 接受 `80/160 MHz`；reboot 文案 `≥140–150s`；tclinux 示例 `0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ca`。逻辑与 M3c 匹配。
- **注意**：当前**未刷**设备是 `wed_enable=N` → 若此刻在设备上跑新 postcheck，该参数项会 **FAIL（32/33）**，这是预期（`flash_plan §7.8`/`说明`/`m3_port_notes` 已写"M3b 用新 postcheck 预期 32/33，仅 params FAIL"）；**clean M3c 首启才应 33/33**。轮1 lead 的"当前 overlay 33/33"用的是宽松参数断言，现已收紧为 `wed=Y`，文档已同步——无矛盾。
- 文档 stale 扫描（`说明.txt`/`README-M3.txt`/`flash_plan`/`M3_acceptance`/`benchmark`/`m3_port_notes`/`RE_X3`/`patches-m3/README`/`wifi-cal/README`/`pack.log`/`verify.log`）：轮1 旧值 `4c06f0bb`/`49c054fe`/`d51d0e34`/`c5312d9d`/`6cce39aa`/`0x5766ee`/`576a62`/`576860`/`当前运行 = M3c`/`46≈23`/`0x55..0x57`/`c0fed77f` **全部 0 命中**；新值 `278cc2f7`/`5177983c`/`8a50f533`/`cf281bfd`/`e7a19493`/`acf62b82`/`0x5766ca`/`0x2e766ca`/`1,611,882` 均在对应文档出现；`说明.txt` 明确"当前包 = M3c **待审核/待刷**——设备当前 = M3b rootfs + 测试 overlay"；`flash_plan`/`M3_acceptance` 写"审核轮2 GO 后刷入/轮2 addendum"；`m3-work/patches/README.md` 也已更新（rebuild #2、0444、P0 根因）；`out-m3b-20261231/说明.txt`（7,734B）与 `README-M3.txt`（1,777B）仍为 M3b 时代原文（未被 M3c 文案污染）；`flash_exec_log.md §9` 尚未写（刷后）；
- 回退/旧 key 说明已补：M3b/M2/M3a 旧 rootfs 的 `authorized_keys` 是丢私钥的旧 key → 回退后先用 root 口令登录追加新公钥，再用 postcheck（M3b 预期 32/33）；运行态 `mtd10ro` 因 overlay 重叠 ≠ pad，不要用其校验——均与设备实际/mtd 布局（`rootfs_data` 0x3000000..0x4500000 在 RootfsB 0x2900000..0x4500000 内）一致。
- **P2-A（文档数值口径，非阻塞）**：`说明.txt`/`README-M3.txt`/`flash_plan`/`M3_acceptance` 写"M3c rootfs 末尾 0x5766ca（绝对 **0x2e766ca**）"。按 M3b 同口径（含 0xcc 头，M3b `0x2900000+0xcc+0x536d66=0x2e36e32`），M3c 绝对末尾应为 **`0x2e76796`**；`0x2e766ca` 是 data-only（少 0xcc）。余量 1,611,882 与 0x2e76796 自洽（`0x3000000-0x2e76796=0x18986a=1,611,882`），结论 `<0x3000000` 不变；建议把"M3c 绝对末尾"改为 `0x2e76796`（或注明 data-only）。本审轮1 §1.5 也沿用了 lead 的 data-only 写法（`0x2e766ee`），一并更正（轮1 正确含头值 = `0x2e767ba`）。

### R2.8 `keys/`、`reports/raw/`、工作区

- `x3-owrt/keys/x3_ssh_key`（600，目录 700）与 `/tmp/x3_ssh_key` 同 sha；`.pub` 与镜像 `authorized_keys` 相同 → 备份可用、可恢复 SSH。**提醒**：私钥落盘于工作区（`说明.txt` 已注"勿外传"），分享工作区/归档/报告时勿带 `keys/`；`reports/raw/` 为 wifi 审核原始日志（`m3c_wifi_*`，10:55–10:57），本审只确认存在、归 wifi 审核核验。
- 工作区小瑕疵（P2-C）：`m3-work/m3c/mt7915e.npuroff.ko` 仍是**轮1 旧模块**（`c0fed77f…`，10:26），而新模块在 `m3-work/mt7915e.npuroff.ko`、mt76 树、`m3c-rootfs`、`out/`（`acf62b82…`）；`m3-work/m3c/pack/*` 已是新产物。若有人从 `m3-work/m3c/*.ko` 重打包会取到旧模块名——建议同步/改名或删除该旧文件（非阻塞；`out/` 已核为新模块）。
- 设备现场（只读，11:04–11:08）：`mtd7ro=68cdc9fe…`（M3b）、cmdline `tclinux_info=…,0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66`、overlay ko `c0fed77f…`、`wed_enable=N`/`npu_rx=N`；5G `phy1-ap0` ch36 160MHz center 5250 / HE160 / 23 dBm、2.4G `phy0-ap0` ch9 40MHz；`ps`：hostapd(root-in-ujail)、dnsmasq(dnsmasq)、ntpd(ntp) 正常（M3b 757? 755 权限下）→ **M3c 仍未刷入**，与文档"待刷"一致。

### R2.9 剩余问题清单（轮2）

| 级别 | 编号 | 说明 | 处理建议 |
|---|---|---|---|
| P2 | P2-A | 文档写 M3c 绝对末尾 `0x2e766ca`，按 M3b 同口径应为 `0x2e76796`（含 0xcc；余量 1,611,882 与 0x2e76796 自洽，结论不变） | 改 `0x2e76796` 或注明 data-only |
| P2 | P2-B | `SOURCE_DATE_EPOCH=1798686300`(11:05) 晚于构建秒(10:54:28) → `/dev/console` 伪节点 mtime=构建秒；`e7a19493…` 仅在 10:54:28 可复现（已用时间桩验证可逐字节复现）；现在重打会仅因该 inode 产生新 sha | 文档注明"sha 依赖构建秒"；若要自包含可复现：6 文件 mtime 与 epoch 统一设为过去某时刻（或 11:05 后重打并采用新哈希，内容不变） |
| P2 | P2-C | `m3-work/m3c/mt7915e.npuroff.ko` 仍为轮1 旧模块（c0fed77f），与 `m3-work/mt7915e.npuroff.ko`/rootfs/out 新模块（acf62b82）不一致 | 同步为新模块或删除，避免误用 |
| P2 | P2-D | `90-x3-wed` 用 `grep -q … && sed -i … \|\| echo … >>`；若 grep 命中而 sed 失败会追加重复 options 行（极端 edge；正常不会） | 可选：先 sed 再按 grep 校验/去重；非必需 |
| P2 | P2-E | `x3_flash.py` 参数项已收紧为 `wed_enable=Y`；**当前未刷设备**（overlay wed=N）跑 postcheck 会 32/33（预期，文档已写）；刷后 clean 首启才 33/33 | 无需改；刷后在 clean M3c 上跑 33/33 |
| P2 | P2-F | `x3-owrt/keys/` 私钥落盘工作区（600/700，说明已注勿外传） | 分享/归档勿带；必要时迁出 |
| P2 | P2-G | txpower "ch149/80MHz 曾 36–46" 为历史观测，当前设备 ch36 未复测；`wed=0+npu_rx=1` 未测、路由 PPE 未验（文档已声明） | 已作为限制记录；无需本轮处理 |

无 P0、无 P1。轮1 的 P2-1..P2-6 全部确认闭环（当前运行文案、txpower 口径、EEPROM 回退叙述、0x54..0x56、3370 表述、npu_rx 0444），仅新发现 P2-A（绝对末尾含头口径）与 P2-B（构建秒/可复现性）等文档/工程小项。

### R2.10 未能验证 / 刷后确认项

1. **未 clean 启动 M3c**（禁止刷机/重启；设备仍 M3b+overlay）。P0 修复为静态+构建产物级验证（ubusd/libc/busybox 等 0755、procd→ubusd 机制未变、M3b 同机制 live 正常）；**刷后必须确认**：`ps` 中 `ubusd` uid 81、`ntpd` uid ntp、`dnsmasq` uid dnsmasq、`hostapd` root-in-ujail、SSH/Web/overlay、`postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ca` **33/33**、`logread` 无 `Permission denied`/respawn 循环、`/lib/modules/6.18.64/mt7915e.ko` sha `acf62b82…`、`npu_rx=N`/debugfs `started: 0`、`wed_enable=Y`、`txpower_sku` 非空、5G ch36 160MHz（等 ~100–115s CAC）、2.4G ch9 40MHz、`authorized_keys` 仅新 key、`/www`/`/tmp` 无残留。
2. 新模块（0444）未在设备 load；已用 section 级 diff 证明与 live-tested 的 `c0fed77f…` 仅差 build-id + `__param` perm；行为等价。刷后 `sha256sum` + `ls -l /sys/module/mt7915e/parameters/npu_rx`（应为只读 `-r--r--r--`）确认。
3. `wed_enable=1 + npu_rx=0`（M3c 默认）仍未在本机独立复测（设备当前 wed=0）；依赖 lead §14 实测（316–381/477–536）+ 代码路径分析 + 本轮模块等价性；刷后 throughput 复测（wifi 审核/验收）。
4. 吞吐/信号/iPhone 80MHz/互联网 App 等实测数字：本审不重测（wifi 审核；`reports/raw/` 原始日志已由该审核核验）。
5. `ch149 36–46` 历史 txpower 值未复测；`5G 2→3 chains` 已用 EEPROM 0x191 与 iw Configured Antennas 佐证，但 RF 性能层面归 wifi 审核。

### R2.11 最终判定（轮2）

**GO** — 轮1 P0/P1 已关闭并经独立复核：权限恢复（885×755/2×644/1×600、目录 755、ubusd/libc/busybox/ntpd/dnsmasq/dhcp-script 全部 755）、内容仍恰好 6 文件、模块 0444 与设备实测二进制仅差 build-id+param perm、squashfs 可逐字节复现（构建秒=10:54:28；时间桩验证）、`out/` 6/6+11/11、verify_out PASS、独立重打包 6/6 SAME、容量/结构/绝对末尾（正确含头 0x2e76796<0x3000000、余 1,611,882）、脚本/平台拒绝/新 key/文档新值全部核对通过；无剩余 P0/P1。P2 仅剩文档/可复现性/工作区小项（P2-A..P2-G），均不阻塞刷写；建议刷前顺手改 P2-A 文案（0x2e76796）、并在刷后按 §R2.10 的 clean 首启清单确认（33/33 + 进程用户 + 5G 160MHz + npu_rx=0/wed=Y + 新模块 sha）。
