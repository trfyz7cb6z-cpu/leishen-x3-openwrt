# M3e 刷写/回退/postcheck 方案独立审核（第 1 轮）

- 审核对象：M3e 镜像（`m3-work/m3e/pack`，2026-12-31 15:42 打包）的刷写/回退/postcheck 计划，以及 15:42 之后的 rootfs 漂移与设备前置状态。
- 审核方式：只读检查主机产物与脚本、只读 SSH 探测设备（`192.168.1.13`，当前运行 M3d）；未改设备、未刷写、未改任何脚本/镜像。仅写本报告。
- 审核时间：2026-12-31 16:03–16:15（Asia/Shanghai）。

## 0. 结论（TL;DR）

| 项 | 结论 |
|---|---|
| 15:42 打包的 M3e 镜像本身（自洽性/结构/SHA/五元组） | **PASS**（见 §2） |
| 当前 `m3-work/m3e/pack` 是否可直接刷 | **NO-GO（P0）**：`m3e-rootfs/usr/sbin/x3-mode` 在 15:42 打包之后又被修改（16:03，新增 `x3-mode mode` 子命令），当前打包产物 ≠ 当前 rootfs 源；需重新 mksquashfs + 重打包 + 重跑 `x3_verify_out.py`（**tclinux 五元组第 5 项会变**，postcheck 的 `--tclinux` 参数必须同步更新），并做第 2 轮审核后再刷（见 §3 F1、§5 步骤 0）。 |
| 另 1 个应在重打包前顺手修的小缺陷（P1） | `x3-mode` 的 `*)` 用法分支 `sed -n '2,16p'` 会多打印 `set -e`/`BACKUP=`/`PENDING=` 三行（实测 `x3-mode mode` 已复现）；改成 `sed -n '2,14p'`（见 §3 F2）。 |
| 刷写流程（rollback → stock A → flash → postcheck） | **GO（按 §5 修正后）**：`/tmp/x3f14` 脚本已核对（只改了 host `.13→.14` 与 import 路径）；stock A 在 `.13` 或 `.14` 都给了探测与分支；9010 建议直接切到 `m3-work/m3e/pack`（rollback 与 flash 都从它取文件，`flag-A.bin` 两处 sha 相同）；A 槽保护/读回校验逻辑完备。 |
| 回退到 M3d | **GO**：`x3-owrt/out` 的 6 个文件与 `out/SHA256SUMS.txt` 全部一致（§8）；串口恢复路径（救砖文档 04）作为最后兜底。 |
| postcheck 增项（组网） | 给出可直接插入 `tools/x3_flash.py` 的 8 条检查（§6），命令均已在设备只读实测过输出格式。 |
| 风险 | RX 合并（coalescing）是本次唯一"改内核行为"的项：早前在 M3d 上用寄存器 poke 模块写过同样的 `0x1004`（16 帧/80µs），设备正常、A/B 吞吐噪声大；本次改为内核默认值（`en7523` `rx_ring=16` 全 ring 写入）。若 eth RX 异常会失去网络 → 兜底为串口（§8.3）。风险低但非零，需在刷后第一时间用 IRQ36 速率与 ping/iperf 验证（§7.4）。 |

---

## 1. 审核范围与证据来源

- 主机产物：`m3-work/m3e/pack/*`、`m3-work/m3e/root.squashfs`、`m3-work/m3e-rootfs/`、`m3-work/openwrt/build_dir/.../linux-*/arch/arm/boot/Image`、`m3-work/patches-m3d/m3e-kernel.patch`、`x3-owrt/out/*`、`x3-owrt/tools/x3_flash.py`、`/tmp/x3f14/*`、`/tmp/sq_m3e/x`（从 15:42 的 squashfs 解包比对用）。
- 设备只读探测（SSH key `/tmp/x3_ssh_key`，`root@192.168.1.13`）：`uname`、`/proc/cmdline`、`/root`、`/etc/rc.local`、`uci show wireless`、`/etc/init.d/*`、`/etc/rc.d`、`ubus list`、`ps`、`/proc/interrupts`、`iw dev`、`md5sum` 各文件。
- 代码：`x3_flash.py` 的 `rollback()/flash()/preflight()/postcheck()/check_local_images()`；`x3_verify_out.py` 的五元组推导 `tcl_b = (fit_total, kern.data_off, kern.data_len, 0xcc, rootfs.data_len)`；`x3_verify_out.py` 的 `check_local_images` 等价检查；`airoha_eth.c` 的 `airoha_qdma_setup()/airoha_qdma_set_rx_coalesce()` 与 `en7523_soc_data.rx_ring=16`。

---

## 2. 15:42 打包产物自洽性（PASS）

| 检查 | 结果 | 证据 |
|---|---|---|
| `m3e/pack/SHA256SUMS.txt` 6 项与文件一致 | PASS | `sha256sum -c` 等价：KernelB.bin `cde0bac5…`、KernelB.pad `e05d7be6…`、RootfsB.bin `73593454…`、RootfsB.pad `726317f6…`、flag-B `c5f38437…`、flag-A `250e4347…` |
| KernelB.pad 内 FIT 的 kernel data 解压 == Image | PASS | 解压后 `sha256 953fb6dbd81f47c472b4f458328ca26839bf22cec382127f6d0db56a1a45508f`，len 14,778,880 == 构建 Image（15:42） |
| RootfsB.pad 内 squashfs == `m3e/root.squashfs` | PASS | 两者 `sha256 73a3f3243175d49bd17b64f61ea98fc88af35151c5a110d0d7c266115f0431ca`，len 6,070,810；`bytes_used==data_len` |
| RootfsB.pad 内 squashfs 解包树 == 当前 `m3e-rootfs` | **FAIL（F1）** | 1157 个条目中仅 `./usr/sbin/x3-mode` 不同（见 §3 F1） |
| dtb 未变 | PASS | `m3-work/kernel-before-tc/image-en7523-sr3101fa.dtb` sha `6640028f91f9c28af769fa8b…`（27,631B），与 M3d 相同 |
| tclinux 五元组推导 | PASS | `tcl_b=(fit_total, koff, klen, 0xcc, rootfs_data_len)` = `0x45436c,0x6d5c,0x44d299,0xcc,0x5ca21a`；`0x5ca21a`=6,070,810=rootfs data_len ✔ |
| `x3_verify_out.py`（15:42 时） | PASS（主代理记录） | `RESULT: PASS`；本审核复核了其依赖字段（上两行） |

> 结论：15:42 的包**自身**是自洽的；问题只在于它落后于 16:03 的 rootfs 源（F1）。

---

## 3. 缺陷与建议

### F1【P0，刷前必须修】rootfs 漂移：打包产物 ≠ 当前 rootfs 源
- 事实：
  - 15:42 的 squashfs 内 `usr/sbin/x3-mode`：`md5 f7defa39bb03eeaa3bc8695853c23678`，size 6,808，mtime 15:36；与**设备上现跑的副本相同**（md5 一致）。
  - 当前 `m3-work/m3e-rootfs/usr/sbin/x3-mode`：`md5 6e814f882395e5dc90220ba297ac2cf2`，size 6,842，mtime **16:03**；比打包版多 2 处：
    1. 用法注释：`#   x3-mode status | x3-mode mode`
    2. `case` 新增 `mode) cur_mode ;;`
  - `find` 比对：除 `x3-mode` 外，打包树与当前 `m3e-rootfs` 的 1157 个条目（含符号链接）**完全一致**。
- 影响：
  - 直接刷 15:42 包 → 设备上 `x3-mode mode` 不存在（与文档/后续脚本/审核所述不一致）。
  - 若按当前源重打包：rootfs data_len 变化（x3-mode +34B）→ **五元组第 5 项 `0x5ca21a` 变**；第 1–3 项（kernel）不变（若 kernel 未再改）。`postcheck --tclinux` 必须用新值，否则 `PASS cmdline tclinux_info B` 会 FAIL。
- 修复（§5 步骤 0）：
  1. 冻结 rootfs（确认 `find m3e-rootfs -newer m3e/root.squashfs` 为空；此后不再改）。
  2. 重跑 `mksquashfs4`（同参数，`SOURCE_DATE_EPOCH=$(date +%s)`）。
  3. 重跑 `x3_image_pack.py pack`（同 Image/dtb/tpl）→ `x3_verify_out.py`（`--image`/`--dtb` 同前）→ 记录新的 `KernelB.pad/RootfsB.pad/flag-*` sha 与新的 `B tclinux_info five`。
  4. 用新五元组更新 postcheck 命令、文档、`out/SHA256SUMS.txt`（若 out 同步）与归档。
  5. 第 2 轮审核（image + flash）复核新包后再刷。

### F2【P1，建议重打包前修】`x3-mode` 未知子命令的用法输出多打 3 行
- 事实：`*) sed -n '2,16p' "$0" …`（`x3-mode:179`）。用法注释现到第 14 行（`set -e` 在 15、`BACKUP=` 16、`PENDING=` 17）。设备上实测 `x3-mode mode`（旧版，无 `mode` 分支）输出里出现：
  ```
    x3-mode bootcheck               (内部) 开机检查 pending，超时自动回退
  set -e
  BACKUP=/root/x3-mode-backup.tar
  ```
  （15:42 打包版同样有此问题：其 `set -e` 在第 14 行，`sed 2,16` 会带出 `set -e`/`BACKUP=`/`PENDING=`。）
- 修复：`*) sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;`（按当前 16:03 版行号；若再加行请同步）。

### F3【P2，仅记录】`m3e-rootfs/etc/config/wireless` 权限 755→644
- M3d 的 wireless 是 755，M3e 源里被设为 644。功能无影响（配置按 644 更合理）；若要求"权限零变化"，可 `chmod 755` 再打包。

### F4【P2，测试流程】`x3-mode` 备份 tar 的语义 → 刷后测试完要清理
- `x3-mode router` 仅在 `/root/x3-mode-backup.tar` **不存在**时备份当前 `/etc/config`；之后 `x3-mode ap`/自动回退都用这份备份恢复。
- 本次刷后测试会：`x3-mode router --wan-admin`（此时生成备份=干净 AP 配置）→ confirm → `x3-mode ap`（恢复该备份，备份文件仍留）。
- 建议测试结束后：`rm -f /root/x3-mode-backup.tar /root/x3-mode-pending`，使最终态=干净 AP、无备份/无 pending（下次 router 会重新生成备份）。
- 另注（供组网审核）：AP→router→AP 之后若用户在 AP 下改过配置再切 router，旧备份不会刷新，`x3-mode ap` 会回到**更早**的 AP 配置——属已知设计取舍（F4 备注，非本次刷写阻塞项）。

### F5【P2】不要用 `preflight`
- `preflight()` 含 `KernelB == stock B (unmodified)`、`RootfsB == stock B (unmodified)` 两项；本机 B 槽早已是 M3d/M3e（非 stock），必然 FAIL；且其 http 检查需要 9010 下存在 `test.txt`（`m3e/pack` 无，`out/test.txt` 内容 `hello-x3-transfer`）。
- 刷写本身由 `flash()` 的检查覆盖：cmdline stock A（`root=/dev/mtdblock5`+`bootflag=0`）+ A 槽 `mtd3ro/mtd6ro` 双 sha + 下载 sha + 写入后 `mtd7ro/mtd10ro` 读回 + flagB/flagA 读回 + 写后再验 A 槽。**不要跑 preflight**；如需手工预检用 §4 的命令。

### F6【P2，验证手段】设备无 `ethtool`、无 `devmem`（busybox 未带）
- 因此 RX 合并只能通过 **IRQ36 速率**（`/proc/interrupts` 的 `36:` 行）间接验证，无法回读 `0x1fb54210` 的 `0x1004`（如必须回读：需临时推一个 `devmem` 或带 ioread 的小工具；不建议为此加包）。
- 参考基线（M3d，来自 `reports/ap_cpu_profile.md` 与本次实测）：空闲 ~69/s；iperf3 `-R` 下行 400–600Mbps 时 **~11.1k/s**（每 ~3 帧一次中断）。M3e 期望降到 ~1.5–3k/s（16 帧/80µs 合并）。

---

## 4. 设备前置状态（只读快照，2026-12-31 16:05–16:12）

| 项 | 实测值 | 结论 |
|---|---|---|
| 内核/模式 | `uname -r` = 6.18.64；cmdline `tclinux_info` B = `0x43cb68,0x6d5c,0x435a97,0xcc,0x5c9672` | **M3d 在 B 槽运行**（与 `x3-owrt/out` 一致）✔ |
| SSH | `root@192.168.1.13` 正常（rollback 走 SSH 两阶段） | ✔ |
| `/root` 残留 | 仅 `x3-mode-backup.tar`（21,504B，今天组网实测时生成）；无 `x3-mode-pending`；无 `rm_*`/`coaltest*` | 重刷会清 overlay（M3d 刷写记录：`/root` 无残留），该 tar 应消失；刷后仍需 `ls /root` 复核，若在则删除（F4） |
| `/etc/rc.local` | 只有注释 + `exit 0` | 干净 ✔ |
| wireless（设备） | `sta_*` 段 0 个；`guest_radio0/1` 均 `disabled=1`；`ieee80211k/v` = 1/1（两个 radio） | 干净；且与 M3e 目标一致 ✔ |
| wpad/x3-mode/mac80211.sh/init/rc.d | 设备 md5：wpad `16a4eb7e…`、x3-mode `f7defa39…`（=15:42 打包版）、x3-mode init `2f94fda5…`、mac80211.sh `7e8df526…`（=fork 原版去守卫）；rc.d：`K21wpad S19wpad K99x3-mode S99x3-mode` | 与 M3e 打包内容一致（仅 x3-mode 落后于 16:03 源，F1）✔ |
| ubus / 进程 | `ubus list`：`hostapd`、`wpa_supplicant`；`ps`：ujail+hostapd、ujail+wpa_supplicant 各 1 对 | 组网前提已具备 ✔ |
| 接口 | `iw dev`：`phy0-ap0`、`phy1-ap0`（2 个；无残留 STA） | ✔ |
| 工具 | `iperf3` 在 `/usr/bin/iperf3`；`ethtool`、`devmem` **无** | 见 F6 |
| 9010 服务 | `python3 -m http.server 9010 … --directory x3-owrt/out`（pid 289304） | 当前服 `out`；**刷前要切到 `m3e/pack`**（§5 步骤 2） |
| `/tmp/x3f14` | 3 个文件 + `__pycache__`；`diff` 核对：`x3_flash.py` 仅 host `.13→.14`（含 postcheck 段，但那份不用于 postcheck）与 `sys.path` → `/tmp/x3f14`；`x3_shell_lib.py` 仅 `HOST='192.168.1.14'`；`x3_image_pack.py` 与 tools 相同；无残留 `.13` 引用 | ✔ 用于 `.14` 的 flash |
| M3d 回退产物 | `x3-owrt/out/SHA256SUMS.txt` 6 项与文件一致（KernelB.pad `8ed42ddb…`、RootfsB.pad `99ae87f2…`、flag-A `250e4347…`、flag-B `c5f38437…`、KernelB.bin `526a1638…`、RootfsB.bin `8dea8529…`） | ✔ 回退 M3d 可用 |

---

## 5. 精确刷写步骤（修正版；在 F1 重打包 + 第 2 轮审核通过后执行）

> 约定：`A=<workspace>`；主机 IP 192.168.1.15；9010 只服一个目录（rollback 与 flash 都从它取：`flag-A.bin` 在两个目录 sha 相同 = `250e4347…`，故**先切到 `m3e/pack`** 即可一次到位）。

### 步骤 0：冻结 + 重打包 + 重验（必须，F1）
```bash
cd $A/m3-work
# 0.1 先修 F2（x3-mode: sed -n '2,14p'）与可选 F3（chmod 755 m3e-rootfs/etc/config/wireless）
sh -n m3e-rootfs/usr/sbin/x3-mode && echo syntax-ok
find m3e-rootfs -newer m3e/root.squashfs        # 期望：空（无新改动）
# 0.2 重建 squashfs（参数与 M3d/M3e 一致）
EPOCH=$(date +%s)
SOURCE_DATE_EPOCH=$EPOCH openwrt/staging_dir/host/bin/mksquashfs4 m3e-rootfs m3e/root.squashfs \
  -nopad -noappend -root-owned -comp xz -Xpreset 9 -Xe -Xlc 0 -Xlp 2 -Xpb 2 -Xbcj arm -b 256k \
  -p '/dev d 755 0 0' -p '/dev/console c 600 0 0 5 1' -no-xattrs -block-readers 4 -small-readers 4
# 0.3 重打包 + 重验（Image/dtb 路径同前）
cd $A
L=$(ls -d m3-work/openwrt/build_dir/target-arm_cortex-a7_musl_eabi/linux-airoha_en7523/linux-* | head -1)
IMG="$L/arch/arm/boot/Image"; DTB=m3-work/kernel-before-tc/image-en7523-sr3101fa.dtb
rm -rf m3-work/m3e/pack
python3 x3-owrt/tools/x3_image_pack.py pack --image "$IMG" --dtb "$DTB" --squashfs m3-work/m3e/root.squashfs \
  --tpl-kernel x4-re/x3_dump/mtd7.bin --tpl-rootfs x4-re/x3_dump/mtd10.bin --outdir m3-work/m3e/pack
python3 x3-owrt/tools/x3_verify_out.py --outdir m3-work/m3e/pack --image "$IMG" --dtb "$DTB"   # 期望 RESULT: PASS
# 0.4 记录新值（写进文档/审核/命令）：
sha256sum m3-work/m3e/pack/KernelB.pad m3-work/m3e/pack/RootfsB.pad m3-work/m3e/pack/flag-*.bin
#   以及 verify 输出的 “B tclinux_info five” → 记作 <NEW_FIVE>
# 0.5 第 2 轮审核（image + flash）复核新包与新五元组 → GO 后才继续
```

### 步骤 1：刷前只读复核（可选，10 秒）
```bash
ssh -i /tmp/x3_ssh_key -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@192.168.1.13 \
 'uname -r; grep -o "tclinux_info.*" /proc/cmdline | tail -c 70; ls -la /root; [ -e /root/x3-mode-pending ] && echo PENDING || echo no-pending'
# 期望：6.18.64；0x43cb68,…,0x5c9672；/root 仅 x3-mode-backup.tar；no-pending
```

### 步骤 2：9010 切到 M3e 包并确认
```bash
cd $A
fuser -k 9010/tcp 2>/dev/null; sleep 0.7
(setsid nohup python3 -m http.server 9010 --bind 0.0.0.0 --directory $A/m3-work/m3e/pack >/tmp/http9010.log 2>&1 </dev/null &)
sleep 1
curl -s -o /dev/null -w '9010 flag-A %{http_code}\n' http://127.0.0.1:9010/flag-A.bin
curl -s -o /dev/null -w '9010 KernelB.pad %{http_code} %{size_download}\n' http://127.0.0.1:9010/KernelB.pad
sha256sum m3-work/m3e/pack/flag-A.bin | cut -c1-16     # 期望 250e4347b5fa7a7b
```

### 步骤 3：rollback（M3d → 原厂 A）
```bash
cd $A/x3-owrt
python3 tools/x3_flash.py rollback --outdir out --port 9010 --reboot
# 期望：rollback stage1 … 250e4347…（写前校验）；stage2 … 28c910a5…×2（写后读回）；
#       “rollback flags to A done (flagA then flagB both = A; both readback shas OK)”；“reboot issued”
```
等待 **100–110s**（原厂启动；原厂 Web 约 40–60s 起，telnet 需后门）。

### 步骤 4：找原厂 A 的 IP（.13 或 .14，历史两次均为 .14）
```bash
for ip in 192.168.1.13 192.168.1.14; do
  echo -n "$ip http="; curl -s -o /dev/null -w '%{http_code}\n' --max-time 3 http://$ip/ ; done
ip neigh | grep 'f0:11:22:33:44:50' | head -2     # X3 LAN MAC → 对应 IP
# 若 .14 → 用 /tmp/x3f14/x3_flash.py；若 .13 → 用 x3-owrt/tools/x3_flash.py（两者逻辑同源）
# 若都无响应：再等 15–20s 重试；仍无 → 手动开后门：curl 'http://<ip>/telnet?enable=1&key=F01122334450'（key 由 br0 MAC 决定，不变）
```

### 步骤 5：flash M3e（在 stock A 上执行）
```bash
cd $A
# 若原厂在 .14（预计）：
python3 /tmp/x3f14/x3_flash.py flash --outdir $A/m3-work/m3e/pack --port 9010 --reboot
# 若原厂在 .13：
python3 x3-owrt/tools/x3_flash.py flash --outdir $A/m3-work/m3e/pack --port 9010 --reboot
```
期望输出（逐行核对）：
```
local images OK: {...}
A slot intact (mtd3/mtd6 sha OK).
  downloaded KernelB.pad sha256 <NEW KernelB.pad sha>   （== 步骤0记录的 KernelB.pad sha）
  downloaded RootfsB.pad sha256 <NEW RootfsB.pad sha>
  downloaded flag-B.bin sha256 c5f38437… / flag-A.bin sha256 250e4347…
  KernelB /dev/mtd7ro sha256=… expect=… OK
  RootfsB /dev/mtd10ro sha256=… expect=… OK
  flagB /dev/mtd2ro sha256=40e51ca7… OK
  flagA /dev/mtd1ro sha256=40e51ca7… OK
ALL WRITES VERIFIED: KernelB + RootfsB + flagA/flagB = B slot; A slot untouched.
reboot issued; …
```
任一 `ABORT:` → 停止；此时 flag 仍为 A（若在写 flag 之前）或 B（写完 flag 后）——按 §8 处理。

### 步骤 6：等 165s → postcheck（带新五元组）
```bash
sleep 165
cd $A/x3-owrt
python3 tools/x3_flash.py postcheck --mode openwrt --tclinux <NEW_FIVE>
# 期望：POSTCHECK PASS (33+N / 33+N)；其中新增的 8 条 M3e 检查见 §6
```
（postcheck 自带等待：SSH 最多 90s、overlay 最多 75s、Web/LuCI 重试；若首次 FAIL 先看是否 5G CAC/overlay 时序，等 30s 重跑。）

---

## 6. postcheck 增项（组网；M3e 的 8 条）

在 `x3-owrt/tools/x3_flash.py` 的 `postcheck()` 中：
1. `m3cmd` 末尾（`'echo HAPD:…; nft list flowtables 2>/dev/null'` 之前）追加以下行（均为已实测过的命令；输出格式已在设备确认）：
```python
                 'echo WPAS:$(ubus list 2>/dev/null | grep -c "^wpa_supplicant$"); echo ---; '
                 'echo WPAPROC:$(ps 2>/dev/null | grep -c "[w]pa_supplicant"); echo ---; '
                 'echo X3MODE:$(/usr/sbin/x3-mode status 2>/dev/null | head -1); echo ---; '
                 'echo X3PEND:$([ -e /root/x3-mode-pending ] && echo yes || echo no); echo ---; '
                 'echo X3RCD:$(ls /etc/rc.d/S99x3-mode /etc/rc.d/K99x3-mode 2>/dev/null | wc -l); echo ---; '
                 'echo GUEST:$(uci -q get wireless.guest_radio0.ssid)/$(uci -q get wireless.guest_radio0.disabled),$(uci -q get wireless.guest_radio1.ssid)/$(uci -q get wireless.guest_radio1.disabled); echo ---; '
                 'echo KV:$(uci -q get wireless.default_radio0.ieee80211k)/$(uci -q get wireless.default_radio0.ieee80211v),$(uci -q get wireless.default_radio1.ieee80211k)/$(uci -q get wireless.default_radio1.ieee80211v); echo ---; '
                 'echo STAIF:$(iw dev 2>/dev/null | grep -c "Interface.*sta"); echo ---; '
```
2. 在 `c('M3 hostapd ubus object', …)` 之后追加检查（注意：`X3MODE` 用 `x3-mode status | head -1`（旧/新版本都兼容），不要用 `x3-mode mode`——旧版会打印用法；GUEST 用正则取行，避免中文编码硬匹配）：
```python
            c('M3e wpa_supplicant ubus object', bool(re.search(r'WPAS:([1-9]\d*)', o3b)), 'WPAS=%s' % (re.search(r'WPAS:(\d+)', o3b).group(1) if re.search(r'WPAS:(\d+)', o3b) else 'n/a'))
            c('M3e wpa_supplicant process running', bool(re.search(r'WPAPROC:([1-9]\d*)', o3b)), 'WPAPROC=%s' % (re.search(r'WPAPROC:(\d+)', o3b).group(1) if re.search(r'WPAPROC:(\d+)', o3b) else 'n/a'))
            x3m = (re.search(r'X3MODE:([^\n]*)', o3b).group(1) if re.search(r'X3MODE:([^\n]*)', o3b) else '')
            c('M3e x3-mode present (status: ap)', ('ap' in x3m and 'router' not in x3m), 'X3MODE=' + x3m.strip()[:60])
            c('M3e x3-mode no pending auto-revert', 'X3PEND:no' in o3b)
            c('M3e x3-mode init/rc.d links (2)', bool(re.search(r'X3RCD:2\b', o3b)), 'X3RCD=%s' % (re.search(r'X3RCD:(\d+)', o3b).group(1) if re.search(r'X3RCD:(\d+)', o3b) else 'n/a'))
            g = re.search(r'GUEST:([^\n]*)', o3b)
            c('M3e guest SSIDs present & disabled', bool(g) and g.group(1).strip().endswith('/1') and '/1,' in g.group(1), 'GUEST=' + (g.group(1).strip() if g else 'n/a'))
            k = re.search(r'KV:([^\n]*)', o3b)
            c('M3e 802.11k/v enabled on AP ifaces', bool(k) and k.group(1).strip() == '1/1,1/1', 'KV=' + (k.group(1).strip() if k else 'n/a'))
            c('M3e no stale STA interface', 'STAIF:0' in o3b, 'STAIF=%s' % (re.search(r'STAIF:(\d+)', o3b).group(1) if re.search(r'STAIF:(\d+)', o3b) else 'n/a'))
```
- 期望输出（设备实测）：`WPAS:1`、`WPAPROC:2`、`X3MODE:模式:        ap  (pending=no)`、`X3PEND:no`、`X3RCD:2`、`GUEST:X3-Guest/1,X3_5G-Guest/1`、`KV:1/1,1/1`、`STAIF:0`。
- 合计 33 + 8 = **41 项**；若只加其中部分，请同步文档口径。
- 安全：全部只读命令（uci get / ubus list / ps / iw dev / ls / [ -e ]），不改状态；`x3-mode status` 只读（会执行 `ubus list`/`uci get`，不写配置）。

---

## 7. 刷后验证清单（按顺序；全部通过后再二次重启复核）

### 7.1 基础（postcheck 已覆盖）+ 手工 5 项
```bash
S="ssh -i /tmp/x3_ssh_key -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=8 root@192.168.1.13"
$S 'uname -r; ls -la /root; x3-mode status; iw dev | grep -E "Interface|ssid"; ubus list | grep -E "^(hostapd|wpa_supplicant)$"; dmesg | grep -c x3l2dbg'
# 期望：6.18.64；/root 为空（若见 x3-mode-backup.tar → rm -f）；status ap/pending=no；
#       phy0-ap0(X3)+phy1-ap0(X3_5G) 两个接口；hostapd+wpa_supplicant；x3l2dbg=0（无 tc L2 规则时不打印）
```

### 7.2 组网 A：访客多 SSID（启用→4 BSS→关回）
```bash
$S 'uci set wireless.guest_radio0.disabled=0; uci set wireless.guest_radio1.disabled=0; uci commit wireless; wifi reload'
sleep 75   # 5G ch36 160MHz 重新 DFS CAC 60s
$S 'iw dev | grep -E "Interface|ssid"'   # 期望 4 个：phy0-ap0/phy0-ap1(X3-Guest)/phy1-ap0/phy1-ap1(X3_5G-Guest)
# 平板扫描/连接 X3-Guest（key change-me-wifi）→ 拿到 192.168.1.x、能上网（AP 同 LAN 子网；isolate=1 仅隔离客户端互访）
$S 'uci set wireless.guest_radio0.disabled=1; uci set wireless.guest_radio1.disabled=1; uci commit wireless; wifi reload'
sleep 75; $S 'iw dev | grep -c Interface'   # 期望 2
```
（实测：启用时 2.4G guest 立即起、5G guest 在 CAC 后起；4 BSS 正常。平板重连 X3_5G 需等 5G AP 回来。）

### 7.3 组网 B：无线客户端 STA（2.4G 连光猫 `X3`，实测可关联）
```bash
$S 'x3-mode wwan X3 change-me-wifi 2g psk2'          # 写 sta_radio0 + wwan(dhcp) + wan zone；脚本自动 wifi reload
sleep 12
$S 'iw dev phy0-sta0 link 2>/dev/null | head -4; ubus call network.interface.wwan status 2>/dev/null | grep -E "\"up\"|l3_device|\"address\""; ping -c 3 -W 2 192.168.1.1 | tail -2'
# 期望：Connected to 02:33:44:55:66:77（光猫 2.4G；SSID X3/change-me-wifi 与 X3 同名）；up=true；
#       wwan 从光猫 DHCP 拿到 192.168.1.x（若光猫 DHCP 未给，可临时 uci set network.wwan.proto=static … 仅测试）；
#       ping 192.168.1.1 0% 丢包（实测 ~0.7ms）
$S 'x3-mode wwan-off; sleep 4; iw dev | grep -E "Interface"'    # 期望只剩 phy0-ap0/phy1-ap0（脚本会 wifi reload + 重启 wpad 清残留 STA；5G AP 会重走 CAC ~60s）
```
说明：5G STA 连光猫 `X3_5G` 实测失败（光猫 5G 在 X3 处信号 ~-85dBm 以下、auth 超时；2.4G 可关联）——这是现场信号问题，不是功能缺陷；文档需如实写"无线中继质量取决于上游信号"。
注意：STA 加入 wan zone 后，AP 模式（br-lan 同网段）下 wwan 与 lan 可能同子网 → 仅作测试；正式中继用法=路由模式（NAT）+ STA 作 WAN（`x3-mode router` 后 `x3-mode wwan …`；wan zone 已含 wwan）。

### 7.4 RX 合并（coalescing）验证：IRQ36 速率
```bash
# 在平板 5G 上跑 iperf3 -R（host 上 iperf3 -s 已在跑）同时测 irq36 速率：
$S 'a=$(grep -E "^ *36:" /proc/interrupts | awk "{print \$2}"); sleep 8; b=$(grep -E "^ *36:" /proc/interrupts | awk "{print \$2}"); echo "irq36 over 8s: $((b-a))"'
# 同时（同一时间窗）平板执行：iperf3 -c 192.168.1.15 -t 8 -P 1 -R
# 期望：M3d 基线 ~11.1k/s（8s ≈ 89k）；M3e 期望 ~1.5–3k/s（8s ≈ 12k–24k）
# 另测空闲 3s：M3d 实测 207；M3e 期望 ≤ ~50
```
判定：若 8s 计数仍 ≈80k–90k → 合并未生效（检查 `rx_coal_frames/ticks`、`airoha_qdma_set_rx_coalesce` 是否在 qdma init 后再次被 0 覆盖：`airoha_qdma_reset` 路径）；若 eth 不通/丢包异常 → 立即回退 M3d（§8.1）。
吞吐 A/B：平板 5G `iperf3 -R` 8s ×3 + 上行 8s ×3，与 M3d（今天实测 312–611，典型 500–640；上行 485–596）对比；噪声大，如实记录，不夸大。

### 7.5 组网 C：路由模式（x3-mode router --wan-admin → 验证 → confirm → ap）
```bash
$S 'x3-mode router --wan-admin'      # 写 network/dhcp/firewall + 备份 + pending；重启
sleep 120
$S 'x3-mode status; ip -4 addr show br-lan | grep inet; ip -4 addr show lan4 | grep inet; cat /tmp/dhcp.leases | head -4'
# 期望：router pending=yes；br-lan 192.168.2.1/24；lan4 192.168.1.13/24；平板/手机 192.168.2.x 租约
# 平板（连 X3 5G/2.4G）ping 192.168.1.1 & 192.168.1.15；iperf3 -R 经 NAT（2.4G 实测 244Mbps；5G 约 500+）
$S 'x3-mode confirm; x3-mode ap'     # 确认 + 回 AP（恢复备份）→ 重启
sleep 120
$S 'x3-mode status; iw dev | grep -c Interface'   # 期望 ap/pending=no；2 接口
# 可选（安全性）：自动回退验证——`x3-mode router --wan-admin` 后**不 confirm**，等 300s+ → 应自动恢复 AP（/etc/init.d/x3-mode boot()→bootcheck→sleep 300→恢复备份+重启）。
# 该测试约 7–8 分钟；建议做一次（验证兜底）。注意期间 5G CAC。
```
（`--wan-admin` 让 wan zone input=ACCEPT 以便从主机侧 SSH .13；正式使用时 `x3-mode router` 默认 REJECT，从 LAN 192.168.2.1 管理。）

### 7.6 收尾（恢复交付态）
```bash
$S 'x3-mode status; iw dev | grep -E "Interface|ssid"; uci -q get wireless.guest_radio0.disabled; ls -la /root'
# 期望：ap/pending=no；phy0-ap0+phy1-ap0；guest=1；/root 无 backup/pending（rm -f 清理）
# 平板重连 X3_5G（2401Mbps），再做一次 postcheck --mode openwrt --tclinux <NEW_FIVE> → PASS（二次复核）
# 二次重启复核（持久化）：写 marker + uci description → reboot → postcheck → 清除 marker/desc（沿用 M3d 做法）
```

---

## 8. 回退方案

### 8.1 M3e 失败 → 回 M3d（网络仍通时）
```bash
cd $A
fuser -k 9010/tcp 2>/dev/null; sleep 0.7
(setsid nohup python3 -m http.server 9010 --bind 0.0.0.0 --directory $A/x3-owrt/out >/tmp/http9010.log 2>&1 </dev/null &); sleep 1
# 若 M3e 仍 SSH 可达（.13）：
cd x3-owrt && python3 tools/x3_flash.py rollback --outdir out --port 9010 --reboot
# 等 100–110s；探测原厂 IP（.13/.14）；若 .14：
python3 /tmp/x3f14/x3_flash.py flash --outdir $A/x3-owrt/out --port 9010 --reboot
# 等 165s → postcheck --mode openwrt --tclinux 0x43cb68,0x6d5c,0x435a97,0xcc,0x5c9672 → 期望 PASS 33/33
```
（`x3-owrt/out` 6 文件与 SHA256SUMS 已核对一致。）

### 8.2 M3e 能启动但 5G/组网异常（SSH 通）
- 直接按 §7 定位；若为 wpad/wpa_supplicant 问题：`/etc/init.d/wpad restart`；若为 guest 配置：`uci set wireless.guest_radio*.disabled=1; uci commit wireless; wifi reload`；若为 x3-mode pending：`x3-mode confirm` 或等 300s 自动回退；若为 STA 残留：`x3-mode wwan-off`（含 wpad 重启）。

### 8.3 M3e 完全失联（eth RX/网络异常；最坏情况）
- 兜底 1：**串口**（`给维修师傅-雷神X3救砖/03-怎么接串口…` + `04-方法A-串口进U-Boot回原厂A`）——进 U-Boot 改 flag 回 A（`fhbootflag set 0` 或等价），即恢复原厂 A；随后可用 OpenWrt 侧 rollback/flash 重来。
- 兜底 2：断电重启后若 U-Boot 判定 B 槽不可引导会自动回 A（原厂机制；非本次验证项）。
- 结论：即使 RX 合并异常，设备可恢复（串口路径在救砖包内），但需要用户配合串口操作 → 这是把 coalescing 放本次刷写的**唯一实质风险**；若想零风险，可把 coalescing 拆到下一版（先刷无 coalescing 的 M3e，验证组网后再刷 coalescing）——由主代理决定（本审核建议：coalescing 有早前 poke 实测（0x1004 写入后设备正常）背书，风险低；若求稳可拆两版）。

---

## 9. 文档与归档清单（M3e 发布后）

- `x3-owrt/out/`：更新为 M3e 产物（或新建 `m3e/` 并同步 out）＋ `SHA256SUMS.txt`（6 文件）、`说明.txt`、`README-M3.txt`、`pack.log`、`verify.log`、`build/`（含 `kernel.config`、`SHA256SUMS.txt`）。
- `x3-owrt/reports/`：`M3_acceptance.md`（新 §16 M3e：组网/coalescing 验收数据）、`benchmark.md`（吞吐 + IRQ36 对比）、`flash_exec_log.md`（§11 M3e 刷写记录：rollback/flash 输出、postcheck 41/41、组网测试、回退/二次重启）、`RE_X3.md`（§12.6 M3e 变更）、`audit_m3e_image.md`、`audit_m3e_flash.md`、`audit_m3e_zuwang.md`（+ 第 2 轮 addendum）、`reports/raw/m3e_*.log`（postcheck、irq 采样、iperf、组网命令输出）。
- `patches-m3d/`（或改名说明）：`m3e-kernel.patch`（已存 `m3-work/patches-m3d/m3e-kernel.patch`，含 7523 coalescing + L2 bind 两处）、`x3-mode` 源、`wpad` init、`wireless` 配置、README §7（M3e 组网+coalescing）。
- 归档同步：`<archive>/02-逆向与移植资料（报告+工具+镜像）/{out,reports,patches-m3d}` + `给维修师傅-雷神X3救砖/11-参考资料`；重算 `SHA256SUMS.txt`；重建两个 zip（`zip -qry`）；`unzip -t`。
- 用户文档：`00-先看这里…md` 与 `给维修师傅` 说明如有"当前镜像/能力"表述需更新（组网能力：STA/路由/访客/k-v；coalescing 说明；已知限制：900 未达成、L2 offload 未命中、STA 5G 现场信号弱等）。

---

## 10. 风险与备注汇总

| # | 风险/备注 | 级别 | 处置 |
|---|---|---|---|
| 1 | 15:42 包落后于 16:03 rootfs（F1） | **P0** | 重打包+重验+第 2 轮审核；postcheck 五元组更新 |
| 2 | x3-mode 用法 sed 范围多打 3 行（F2） | P1 | 改 `'2,14p'` 后重打包 |
| 3 | coalescing 若行为异常可能失去网络 | 低-中 | 早前 poke 实测安全；刷后第一时间 IRQ+ping 验证；兜底串口（§8.3）；可拆两版降险 |
| 4 | stock A 的 IP 可能 .13 或 .14（DHCP） | 低 | §5 步骤 4 探测；两套脚本已备（tools / /tmp/x3f14） |
| 5 | 9010 目录切错（out vs m3e/pack） | 低 | 步骤 2 先切 m3e/pack 并 curl 验证；flag-A sha 两处相同，rollback 也能用 |
| 6 | 不要用 preflight（F5） | 低 | 跳过；flash 自带检查 |
| 7 | 组网测试会把 5G AP 反复 CAC（每次 ~60s） | 流程 | §7 各步已含 sleep；最终等 5G 回来再跑 postcheck |
| 8 | 刷后 /root 若残留 backup tar（理论会被清） | 低 | §7.1 检查并 `rm -f`；测试完再清理 |
| 9 | 自动回退（300s）测试耗时 ~8 分钟 | 流程 | 建议做一次；若时间紧可跳过并在文档注明"自动回退逻辑经代码审核+未实机验证" |
| 10 | 吞吐对比噪声大（今天 M3d 312–611 波动） | 记录 | 多轮取中位；结论只写"未见显著变化/略有变化"，不夸大 |

---

## 11. 审核结论

- **当前（15:42）的 M3e 包：NO-GO**（F1 rootfs 漂移；F2 小缺陷）。
- **按 §5 步骤 0 重打包（含 F2 修复）+ 新五元组 + 第 2 轮审核后：GO**。刷写/回退/postcheck 流程本身（§5–§8）经核对可用；postcheck 增项（§6）命令均已在设备只读实测。
- 本审核未改设备、未刷写、未改脚本/镜像；仅写本报告。
