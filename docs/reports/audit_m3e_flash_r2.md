# M3e 刷写/回退/postcheck 第 2 轮审核（重打包后复核）

- 审核时间：2026-12-31 16:11–16:22（Asia/Shanghai）
- 审核对象：`m3-work/m3e/pack`（**注意：16:17:50 又被重打过一次**）、`m3-work/m3e-rootfs`、`m3-work/m3e/root.squashfs`、`x3-owrt/tools/x3_flash.py`（postcheck 41 项）、`/tmp/x3f14/*`、`x3-owrt/out`、`x3-owrt/out-m3d-20261231`；设备只读现场（M3d，192.168.1.13）。
- 依据：`reports/audit_m3e_flash.md`（第 1 轮）、`audit_m3e_image.md`、`audit_m3e_zuwang.md`。
- 方式：只读（解包 squashfs 到 `/tmp/audit2_sq`、`/tmp/audit2_sq2`，跑 `x3_verify_out.py`、`check_local_images()`、`sha256sum -c`、`sh -n`，只读 SSH 采样）；未改设备/脚本/镜像；仅写本文件。

## 0. 结论：**GO（按 §3 命令，用 §1 的当前值）**

1. **当前 `m3-work/m3e/pack`（16:17:50）自洽且 PASS**：SHA256SUMS 6/6、pad 内嵌、RootfsB 内嵌 squashfs、KernelB 内嵌 Image、squashfs 树 == 当前 `m3e-rootfs`（1294 条目，diff 0）、`x3_verify_out.py RESULT: PASS`、`check_local_images()` 通过。
2. **⚠️ 你消息里的数值已过期**：16:10 的包在 16:17:50 被重打（`x3-mode` 16:17:36 又改了一版：切换模式时处理 `wwan.metric/defaultroute`）。**刷写/文档/postcheck 必须用 §1 的当前值**（尤其五元组末项 `0x5ca3ba`，不是 `0x5ca35e`）。
3. **组网与内核改动核对**（相对 M3d，rootfs 仅 7 处）：`etc/config/wireless`（`ieee80211k '1'` + **`bss_transition '1'`**（= 正确 UCI 名，schema 有、`ap.uc` 透传）、guest SSID `isolate '1'` 且 disabled）、`etc/init.d/wpad`（+wpa_supplicant 实例）、`usr/sbin/x3-mode`、`etc/init.d/x3-mode`、`etc/rc.d/{S,K}99x3-mode`、`usr/share/ucode/wifi/ap.uc`（`config.isolate → ap_isolate` 修复，D2 已修）；`mac80211.sh` **与 M3d 相同（守卫保留，采纳 image 审核 D6）**，STA 残留清理依赖 `x3-mode wwan-off` 里的 `/etc/init.d/wpad restart`（已实测）。
4. 第 1 轮 F1/F2 已修：pack==rootfs；`x3-mode` 新增 `mode` 子命令、`ap [--force]`、`do_router` 每次重拍备份、`wwan`/`wwan-off` 用 `/sbin/wifi`（F1 路径错已修）、`bootcheck` 校验备份；仅剩 §4 的 P3 小项（usage `sed '2,14p'` 少打 `bootcheck` 一行，无功能影响）。
5. 回退 M3d：`x3-owrt/out` 6/6 OK；`x3-owrt/out-m3d-20261231/` 已是完整 M3d 快照（6/6 OK）→ **备份无需再做**；注意 §5 的 postcheck 口径（41 项 vs 33 项）。

## 1. 当前包数值（2026-12-31 16:17:50；写文档/命令以本节为准）

| 文件 | 大小 | sha256 |
|---|---|---|
| KernelB.bin | 4,539,500 | `970cf0e28b888333f2ac682f410bff8eaa32cced…` |
| KernelB.pad | 5,242,880 | `71409a4fd4b3d2d10d7ba8275202f118a03809182815d2d8820e734cdb724abf` |
| RootfsB.bin | 6,072,110 | `c6818b02996a4dd9402d700fa3b3e8cea84330c1…` |
| RootfsB.pad | 29,360,128 | `fcadef485a892b8befba849ecf8c83766cd3b9ace7204286bd60a7434301e0bf` |
| root.squashfs | 6,071,226 | `44cde55b9446cf68b2b5dd4f…` |
| flag-A.bin / flag-B.bin | 512 / 512 | `250e4347b5fa7a7b…` / `c5f38437e03669cd…` |

- **tclinux_info five（B 槽）= `0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba`**
  （`0x5ca3ba`=6,071,226=rootfs data_len；`x3_verify_out.py` 直接打印该行；HDR2 total 0x45446c / crc 0xd4069f14 / fit_total 0x45436c / koff 0x6d5c / klen 0x44d299 / image 14,778,880）
- 余量：KernelB.bin 4,539,500 < 0x4E0000（余 572,308）；root.squashfs 6,071,226 ≤ 0x6fff34（余 1,268,602）；RootfsB.bin 6,072,110 ≤ 0x1C00000。
- `x3_verify_out.py` → **RESULT: PASS**；`sha256sum -c m3e/pack/SHA256SUMS.txt` → 6/6 OK；`x3_flash.check_local_images('m3-work/m3e/pack')` → OK（kern_fit 4,539,244 / kern_len 4,510,361 / rootfs_len 6,071,226 / rootfs_total 6,072,110）。
- 自洽性复核（全 PASS）：KernelB.pad = bin+0xFF；RootfsB.pad = bin+0xFF；RootfsB.bin[0xcc:0xcc+len] == root.squashfs 且 bytes_used==len；KernelB 内嵌 lzma 解出 14,778,880B sha `953fb6db…` == 构建树 Image；dtb `6640028f…` 未变；squashfs 树（1294 条目）与 `m3e-rootfs` 逐字节一致（含 x3-mode 16:17 版、ap.uc 16:10 版）；flag-A/B 为模板原值。
- 内核补丁（`patches-m3d/m3e-kernel.patch`，未变）：7523 走 `rx_coal_frames=16/ticks=4`（非共享 IRQ 分支，逐 ring `RX_DELAY_INT_IDX` 写 0x1004）；L2 bind 两处修复，仅保留 1 处限频打印 `x3l2dbg: subflow commit`（Image 中 1 个 `x3l2dbg` 串；AP 无 tc L2 规则时不会触发 → 刷后 `dmesg | grep -c x3l2dbg` 期望 0）。

## 2. 设备前置状态（只读实测 16:05–16:18）

| 项 | 实测 | 结论 |
|---|---|---|
| 运行态 | `uname -r` 6.18.64；cmdline B five `0x43cb68,0x6d5c,0x435a97,0xcc,0x5c9672` | M3d 在 B 槽 ✔ |
| `/root` | 仅 `x3-mode-backup.tar`（21,504B，15:37 组网实测残留）；无 pending | 重刷清 overlay 后应消失；刷后 `ls /root` 复核，若在则 `rm -f` |
| `/etc/rc.local` | 只有 `exit 0` | 干净 ✔ |
| wireless（设备） | 无 `sta_*`；guest 均 disabled；`ieee80211k=1` + `ieee80211v=1`（旧测试版选项；刷 M3e 后 rootfs 里是 `bss_transition`） | 刷后以 M3e rootfs 为准 ✔ |
| ubus / 进程 | `hostapd` + `wpa_supplicant`；ps 4 行（2×ujail + 2×真实进程）；`iw dev` 2 个 AP（phy0-ap0/phy1-ap0） | ✔ |
| 工具 | `/usr/bin/iperf3`；**无 `ethtool`、无 `devmem`** | 见 §4 修正 |
| 9010 | 现服 `x3-owrt/out`（`/proc/289304/cmdline`：`--directory .../x3-owrt/out`；`/KernelB.pad` 200=5,242,880，`/x3-owrt/out/...` 404） | **刷前必须切到 `m3-work/m3e/pack`**（§3 步骤 2）；若忘切：rollback 仍可用（flag-A 两处同 sha），但 flash 会在下载 sha 校验处安全 ABORT |
| M3d 基线（本轮实测，供 coalescing 对比） | irq36：空闲 139/3s≈46/s；5G 507Mbps 时 54,186/8s≈**6.8k/s**；2.4G 281Mbps 时 57,367/8s≈7.2k/s（第 1 轮另见 11.1k/s，随速率/时刻波动） | M3e 期望 ≤ 帧率/16 ≈ **≤2.6k/s**（8s ≤ ~21k）；若仍 ≈50k/8s → 合并未生效 |

## 3. 精确执行序列（在 §1 的当前包上；若再次重打包，先重跑 §3.0）

### 3.0 刷前 10 秒复核（强烈建议；包在审核期间变过一次）
```bash
A=<workspace>; cd $A
sha256sum m3-work/m3e/pack/KernelB.pad m3-work/m3e/pack/RootfsB.pad | cut -c1-24   # 期望 71409a4f… / fcadef48…
L=$(ls -d m3-work/openwrt/build_dir/target-arm_cortex-a7_musl_eabi/linux-airoha_en7523/linux-* | head -1)
python3 x3-owrt/tools/x3_verify_out.py --outdir m3-work/m3e/pack --image "$L/arch/arm/boot/Image" --dtb m3-work/kernel-before-tc/image-en7523-sr3101fa.dtb | tail -3
# 期望：B tclinux_info five: ['0x45436c','0x6d5c','0x44d299','0xcc','0x5ca3ba'] + RESULT: PASS
# 若数值与 §1 不同 → 说明又重打包了：用 verify 打印的新 five + 新 pad sha 继续（下面命令里的 five/sha 同步替换）
```

### 3.1 9010 切到 M3e 包并验证
```bash
cd $A
fuser -k 9010/tcp 2>/dev/null; sleep 0.7
(setsid nohup python3 -m http.server 9010 --bind 0.0.0.0 --directory $A/m3-work/m3e/pack >/tmp/http9010.log 2>&1 </dev/null &)
sleep 1
curl -s -o /dev/null -w 'flag-A %{http_code}\n' http://127.0.0.1:9010/flag-A.bin
curl -s -o /dev/null -w 'KernelB.pad %{http_code} %{size_download}\n' http://127.0.0.1:9010/KernelB.pad   # 期望 200 5242880
curl -s http://127.0.0.1:9010/flag-A.bin | sha256sum | cut -c1-16   # 期望 250e4347b5fa7a7b
```

### 3.2 rollback（M3d → 原厂 A；用 tools，host=.13）
```bash
cd $A/x3-owrt && python3 tools/x3_flash.py rollback --outdir out --port 9010 --reboot
# 期望：stage1 打印 250e4347…；stage2 打印 28c910a5…×2；
#       “rollback flags to A done (flagA then flagB both = A; both readback shas OK).” + “reboot issued”
sleep 105
for ip in 192.168.1.13 192.168.1.14; do echo -n "$ip http="; curl -s -o /dev/null -w '%{http_code}\n' --max-time 3 http://$ip/; done
ip neigh | grep 'f0:11:22:33:44:50' | head -2     # 上次两次均为 .14
```

### 3.3 flash M3e（在 stock A 上）
```bash
cd $A
# 若原厂在 .14（预计）：用 /tmp/x3f14/x3_flash.py（仅 host=.14 + import 路径不同；flash/rollback 函数体与 tools 逐行一致，已 diff 核对）
python3 /tmp/x3f14/x3_flash.py flash --outdir $A/m3-work/m3e/pack --port 9010 --reboot
# 若原厂在 .13：python3 x3-owrt/tools/x3_flash.py flash --outdir $A/m3-work/m3e/pack --port 9010 --reboot
# 逐行核对：local images OK: {'kern_fit': 4539244, 'kern_len': 4510361, 'rootfs_len': 6071226, 'rootfs_total': 6072110}
#   A slot intact；downloaded KernelB.pad sha256 71409a4f…；RootfsB.pad fcadef48…；
#   KernelB /dev/mtd7ro = 71409a4f… OK；RootfsB /dev/mtd10ro = fcadef48… OK；
#   flagB/flagA mtd2ro/mtd1ro = 40e51ca7… OK；ALL WRITES VERIFIED；reboot issued
# 注意：flash() 末尾的提示文字仍是旧的 M3c 五元组（0x436f58…），忽略它，用 §1 的新五元组！
```

### 3.4 等 165s → postcheck（带新五元组）
```bash
sleep 165; cd $A/x3-owrt
python3 tools/x3_flash.py postcheck --mode openwrt --tclinux 0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba
# 期望 POSTCHECK PASS (41/41)
```

## 4. postcheck 复核（41 项）

- `postcheck()` 内共 43 个 `c('…')` 标签，其中 "M3 PPE offload setup (route-mode only)" 出现 3 次但为 if/elif/else 互斥 → 实际执行 **41** 项（33 项 M3d 基线 + 8 项 M3e）。`python3 -m py_compile` 通过。
- 8 项 M3e 检查已在本机只读实测命令输出（当前 M3d 设备）：`WPAS:1`、`WPAPROC:2`、`X3MODE:模式: ap (pending=no)`（`'ap' in` 且无 `router` → PASS）、`X3PEND:no`、`X3RCD:2`、`GUEST:X3-Guest/1,X3_5G-Guest/1`（endswith `/1` 且含 `/1,` → PASS）、`STAIF:0`、`KV:1/,1/`（**当前 M3d 上 bss_transition 为空 → 会 FAIL，属预期**）。
- `KV` 在 M3e 刷后应为 `1/1,1/1`：已核对打包 squashfs 的 `etc/config/wireless` 两处 `option ieee80211k '1'` + `option bss_transition '1'`；`bss_transition` 在 schema（`wireless.wifi-iface.json`）中存在、`ap.uc` 的 `append_vars` 列表含它 → hostapd 收到 `bss_transition=1`；`ieee80211k` → `rrm_neighbor_report/rrm_beacon_report`。
- `--tclinux` 校验是 cmdline 子串匹配（cmdline 形如 `…tclinux_info=A五元组,B五元组`），`0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba` 会命中 B 五元组。
- 结论：41 项检查的字符串/正则/命令对 M3e 预期输出全部成立（`KV` 仅在 M3e 上成立，符合设计）。

## 5. 回退到 M3d 的路径（已核对）

- `x3-owrt/out`：6 文件与 `out/SHA256SUMS.txt` 一致（KernelB.pad `8ed42ddb…`、RootfsB.pad `99ae87f2…`）；`out-m3d-20261231/` 为完整 M3d 快照（6/6 OK，含说明/README/pack.log/verify.log/build/）→ **M3d 备份已就绪，无需再复制**。
- 回退步骤：9010 → `x3-owrt/out` → `tools/x3_flash.py rollback --outdir out --port 9010 --reboot` → 等 105s → 探 .13/.14 → flash（.14 用 /tmp/x3f14，`--outdir x3-owrt/out`）→ 等 165s。
- **postcheck 口径注意**：当前 `tools/x3_flash.py` 的 8 项 M3e 检查在 M3d 上必然 FAIL（M3d 无 x3-mode / 无 bss_transition / 无 wpa_supplicant 进程）→ 回退后跑 postcheck 会显示 **33/41**（33 项基线应全 PASS），属预期，不要误判为回退失败。若需干净的 M3d 33/33：用 M3d 期脚本副本（如 `sed 's/192\.168\.1\.14/192.168.1.13/g' /tmp/x3f14/x3_flash.py > /tmp/x3_flash_m3d.py`，其 postcheck 为 33 项版，host=.13；`x3_image_pack` 由 `/tmp/x3f14` 导入，与 tools 同 sha）→ `python3 /tmp/x3_flash_m3d.py postcheck --mode openwrt --tclinux 0x43cb68,0x6d5c,0x435a97,0xcc,0x5c9672`。
- 完全失联兜底：串口（救砖包 03/04）改 flag 回 A。

## 6. 刷后验证与 M3e 文档/归档清单（供收尾）

### 6.1 刷后立即（除 postcheck 外）
```bash
S="ssh -i /tmp/x3_ssh_key -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=8 root@192.168.1.13"
$S 'ls -la /root; dmesg | grep -c x3l2dbg; x3-mode status; iw dev | grep -E "Interface|ssid"'
# 期望：/root 空（若有 x3-mode-backup.tar → rm -f）；x3l2dbg=0；ap/pending=no；2 个 AP
```
- RX 合并验证：**只能用 irq36 速率**（设备无 `devmem`/`ethtool`；你消息里的"devmem 回读 0x1fb54210=0x1004"**做不了**——除非临时推一个带 ioread 的小工具，不建议）。做法：平板 5G `iperf3 -R` 8s 与 irq36 delta 同窗；M3d 基线见 §2（≈6.8k/s@500Mbps；8s≈54k），M3e 期望 ≤ ~2.6k/s（8s ≤ ~21k）。
- 吞吐 A/B（噪声大）：5G `iperf3 -R` 8s×3 + 上行 8s×3；记录中位；勿夸大。
- 组网实测（第 1 轮报告 §7.2–7.5 步骤仍适用；注意顺序与 5G CAC 等待）：guest 启用→4 BSS→关回（等 75s）；STA `x3-mode wwan X3 change-me-wifi 2g psk2` → `iw dev phy0-sta0 link`/`wwan` up/ping → `x3-mode wwan-off`（等 5G CAC）；`x3-mode router --wan-admin` → 120s → DHCP/route/ping/iperf → `x3-mode confirm` → `x3-mode ap` → 120s；可选自动回退测试（router 后不 confirm，等 300s+ 应回 AP）。
- 收尾：`rm -f /root/x3-mode-backup.tar /root/x3-mode-pending`；平板回 5G；二次重启复核（marker/description 持久化）；再跑一次 postcheck 41/41。

### 6.2 `x3-owrt/out` 更新为 M3e（刷写验证通过后）
1. 保留 `x3-owrt/out-m3d-20261231/`（已完整，M3d 快照）。
2. `out/` 替换：`cp m3-work/m3e/pack/{KernelB.bin,KernelB.pad,RootfsB.bin,RootfsB.pad,flag-A.bin,flag-B.bin,SHA256SUMS.txt} out/`（SHA256SUMS 即 6 项新值，已核对）；`out/build/Image` ← 新 Image（`953fb6db…`）、`out/build/root.squashfs` ← `44cde55b…`、`out/build/mksquashfs-m3e.log`、`out/build/SHA256SUMS.txt`（新 Image/rootfs + manifest/config/wireless.x3.conf）、`out/build/wireless.x3.conf`（= M3e wireless，含 bss_transition/guest）；`out/pack.log`、`out/verify.log`（新五元组 `0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba` 与 §1 的 SHA）；`out/说明.txt`、`out/README-M3.txt` 更新（M3e 变更：组网、coalescing、已知限制、x3-mode 用法、五元组/SHA、postcheck 41 项）。
3. 归档：`02-…/out` → M3e；新增 `02-…/out-m3d-20261231`（从 `x3-owrt/out-m3d-20261231` 复制）；同步 `reports/`（含本文件与第 1 轮三份审核）、`patches-m3d/`（含 `m3e-kernel.patch`、x3-mode/wpad/wireless/ap.uc 源与 README §7）、`tools/`（x3_flash.py 已含 41 项）；`给维修师傅/11-参考资料` 同步；重算两处 `SHA256SUMS.txt`；重建两个 zip（**必须 `zip -qry`** 存符号链接；`unzip -t`）；更新 `00-先看这里…md` 与 `【说明】这是啥.txt` 的"当前镜像/能力"。
4. `patches-m3d/README.md` 增 §7：M3e（组网 + coalescing + ap.uc isolate 修复 + x3-mode/wpad/wireless 源文件清单 + 未达成项：900/L2 offload 未命中）。

## 7. 缺陷/备注（均非阻塞）

| # | 项 | 级别 | 处置 |
|---|---|---|---|
| R1 | 消息里的 pack 数值已过期（16:17:50 重打：KernelB.pad `71409a4f…`、RootfsB.pad `fcadef48…`、five 末项 `0x5ca3ba`） | **高（信息）** | 用 §1 当前值；§3.0 刷前复核；若再重打包，按 verify 输出同步 five/sha |
| R2 | `x3-mode` usage `sed -n '2,14p'` 少打第 15 行 `bootcheck`（无功能影响） | P3 | 可选改 `'2,15p'`（要重打包）；不改也可，文档已知 |
| R3 | `flash()` 末尾 reboot 提示文字仍是 M3c 五元组 | P3 | 忽略提示，用 §1 五元组；可顺手改文案（非必须） |
| R4 | 设备无 `devmem`/`ethtool` → 不能回读 0x1fb54210 | P3（纠正） | coalescing 只用 irq36 速率验证（基线 §2） |
| R5 | M3d 回退后 postcheck = 33/41（8 项 M3e 检查 FAIL 属预期） | P3 | 用 §5 的 M3d 期脚本副本可 33/33；或文档注明 |
| R6 | 设备 `/root/x3-mode-backup.tar` 残留（15:37 测试） | P3 | 重刷清 overlay；刷后 `ls /root` 复核并删 |
| R7 | `KV` 检查仅在 M3e 上成立（M3d 为 `1/,1/`） | 说明 | 不要用当前 tools postcheck 校验 M3d 期望 41/41 |
| R8 | 16:17 的 x3-mode 改动（模式切换时 `wwan.metric/defaultroute` 处理） | 已复核 | `sh -n` OK；逻辑：AP→router 时若有 wwan 则删 `defaultroute` 设 `metric=10`；router→AP 时删 `metric` 设 `defaultroute=0`；无副作用 |
| R9 | pack 在审核期间变动 → 建议刷前再跑 §3.0 | 流程 | 见 §3.0 |

## 8. 审核结论

- **GO**：以 **§1 当前值**（16:17:50 包）+ §3 命令执行；§3.0 刷前复核若数值一致即可直接刷。
- 若在刷前又发生重打包：以 `x3_verify_out.py` 打印的新 five + `sha256sum` 的新 pad sha 为准，并确认 `SHA256SUMS.txt`/rootfs 树一致（§3.0 三条命令）。
- 本审核只读；仅写本文件。
