# M3e 审核第 2 轮 —— 镜像 / rootfs / 内核补丁复检（round-1 修复后）

- 审核时间：2026-12-31 16:11–16:22（Asia/Shanghai）
- 审核对象：`m3-work/m3e/pack`（未刷）、`m3-work/m3e/root.squashfs`、`m3-work/m3e-rootfs`、`m3-work/openwrt/build_dir/.../arch/arm/boot/Image`（sha `953fb6db…`）、`m3-work/patches-m3d/m3e-kernel.patch`、`x3-owrt/tools/x3_flash.py`（postcheck 增项）、设备前置状态（只读 SSH）
- 依据：round-1 三份报告（`audit_m3e_image.md` / `audit_m3e_zuwang.md` / `audit_m3e_flash.md`）、M3d 交付件 `x3-owrt/out`、fork 源码
- 方式：只读审计（解包 squashfs 到 `/tmp/sq_r2`、与 rootfs 树逐项 diff、跑 `x3_verify_out.py` / `check_local_images()`、host+设备上 ucode 模块导入校验、设备上只读运行 x3-mode status/mode）；仅写本文件。

## 0. 结论

**GO（可刷）**：round-1 的 D1–D6 / F1–F7 全部复核通过（见 §1）；`m3e/pack` 与 `m3e-rootfs` **完全同步**（打包产物内每个文件 sha == 当前 rootfs 源）；SHAs/五元组/尺寸/限额/模板/flag 全部一致；postcheck 41 项（16 基础 + 25 执行项）计数与只读性核对通过；设备前置状态正常。

剩余 **1 个 Low-Medium 逻辑边角**（D-R2-1，不阻塞本次刷机，见 §2）：AP 模式配置过 wwan 后切 router 模式，`network.wwan.defaultroute='0'` 不会被清掉（同时 router 模式 `x3-mode wwan` 也不会清 defaultroute），导致"有线 WAN 优先、拔线落 wwan"在**先 AP 后路由**场景失效。修法 3 行（rootfs 文本）——修则需重打 squashfs+pack+重取五元组（预计第 5 项 `0x5ca35e` 微变）并重跑本审核的 5 条复核；不修则可刷，但文档须写明该限制。
另有 2 个 Info 项（D-R2-2 ap.uc 改动的真实作用；D-R2-3 文档/归档待刷后同步）。

## 1. 复核表（round-1 缺陷 → 现状）

| round-1 项 | 声称修复 | 复核结果 | 证据 |
|---|---|---|---|
| D1 (image/中高) pack 漂移 | 16:10 重打 | **PASS** | `m3e-rootfs` 最新 mtime 16:10:26（`usr/sbin/x3-mode`）< `m3e/root.squashfs` 16:10:34 < `pack/*` 16:10:40；`find m3e-rootfs -newer root.squashfs` 为空；解包 `/tmp/sq_r2` 与 `m3e-rootfs` 1293 条目逐项 `diff -rq` **无差异**；`usr/sbin/x3-mode` sha `a780dad7…`（根树=解包=squashfs 内） |
| D2 (image/中) isolate 无效 | ap.uc:177 加 `config.isolate` | **PASS（改动在包内；但见 D-R2-2 说明）** | 包内 `usr/share/ucode/wifi/ap.uc` sha `98b36913…`==rootfs；第 177 行 `if (config.isolate \|\| config.multicast_to_unicast \|\| config.proxy_arp)`；设备上以模块方式导入 m3e ap.uc 成功（`import * as ap2 from "/tmp/ap_m3e.uc"` → import-m3e-ok）；**实测 validate('iface',{isolate:'1'}) → ap_isolate=true, isolate=null**（原版即已生效，见 D-R2-2） |
| D3 (zuwang/中) 备份陈旧 | do_router 无条件 tar | **PASS** | `usr/sbin/x3-mode:50-51` 注释+`tar -C / -cf "$BACKUP" etc/config`（无 `[ -f ]` 条件）；`do_ap` 加 `--force` 防护（84-87）且 case 为 `ap) shift; do_ap "$@"`（205） |
| D4 (低) @device[0] 硬编码 | br_dev helper | **PASS** | `br_dev()` 24-26；`do_router`/`do_ap` 用 `dev=$(br_dev)`（52/95），空则回退 `@device[0]`（52/95） |
| D5 (低) do_ap 未校验备份 | `tar -tf` 校验 | **PASS** | `do_ap:89` `[ -f "$BACKUP" ] && tar -tf "$BACKUP" >/dev/null 2>&1`，损坏走默认 AP 分支并告警（94）；`bootcheck:186` 同样校验，损坏则保留配置并清 pending（194-195） |
| D6 (低) mac80211.sh 守卫回退 | 恢复 M3d 版本 | **PASS** | `cmp m3d-rootfs/.../mac80211.sh m3e-rootfs/.../mac80211.sh` → IDENTICAL；包内解包 sha `26214fec…`==两者；`diff -rq m3d m3e` 不再列 mac80211.sh |
| F1 (High) `/usr/sbin/wifi` | → `/sbin/wifi` | **PASS** | 3 处：包内 x3-mode `grep -c 'sbin/wifi reload'`=2（均 `/sbin/wifi`），无 `/usr/sbin/wifi`；`/sbin/wifi` 在 M3d/M3e rootfs 均存在（busybox 链接，M3d 实机 `which wifi`=/sbin/wifi） |
| F2 (Med) ieee80211v 无效 | → bss_transition | **PASS** | 包内 wireless：`bss_transition` ×2、`ieee80211v` ×0、`ieee80211k` ×2；设备上 validate 实测 `bss_transition=true`、`ieee80211k=true`；schema 中 bss_transition/ieee80211k 均为 boolean，ieee80211v 不存在 |
| F3 (Med) 备份/AP 误恢复 | 见 D3 | **PASS** | 同 D3；AP 模式 `x3-mode ap` 只打印提示并 exit 0（85-86） |
| F4 (Med) wwan 残留/默认路由 | 删两 sta+had_sta+wpad restart+defaultroute/metric | **PASS（残留 1 边角：D-R2-1）** | `had_sta` 检测删 radio0/radio1 两节（120-124）；`had_sta=1` 时 `wpad restart`（152-154）再 `/sbin/wifi reload`（155）；AP→`defaultroute=0`（140）/router→`metric=10`（137）；`wwan-off` 165-178 重建 zone list 不含 wwan（不丢 wan/wan6） |
| F5 (Low) usage 多打 3 行 | `sed -n '2,14p'` | **PASS** | 行 210；设备上只读运行：无参数 → 只输出 2–14 行帮助（到 `wwan-off`），无 `set -e`/`BACKUP=`/`PENDING=`（第 15 行 bootcheck 帮助项略去，属内部命令，可接受） |
| F6 (Low) br 硬编码 | 见 D4 | **PASS** | 同 D4 |
| F7 (Low/Info) 守卫风险 | 保持 M3d 守卫 | **PASS（可接受）** | 守卫为 `if (length(supplicant_data) > 0 && fs.access('/usr/sbin/wpa_supplicant','x')) supplicant.setup(...)`——AP-only 不调 setup（无 ubus wait_for 风险）；有 STA 时 supplicant_data 非空 → setup 正常（15:33 实机 STA 关联成功时用的即此守卫版）；残留 STA 接口由 `wpad restart` 清（F4 已做） |

其它复核项：

| # | 检查 | 结果 | 证据 |
|---|---|---|---|
| P1 | `x3_verify_out.py` | **PASS** | `B tclinux_info five: ['0x45436c','0x6d5c','0x44d299','0xcc','0x5ca35e']`；`KernelB HDR2 total=0x45446c crc=0xd4069f14 fit_total=0x45436c koff=0x6d5c klen=0x44d299 image=14778880`；`RootfsB total=0x5ca6d2 off_strings=0x5ca4d0 data_off=0xcc data_len=0x5ca35e bytes_used=6071134`；`RESULT: PASS` |
| P2 | pack SHAs 与 lead 数字 | **OK** | `KernelB.bin 00a9fdd5…`、`KernelB.pad af345693…`、`RootfsB.bin 980e2f88…`、`RootfsB.pad 5b384396…`、`root.squashfs 55f6ffc4…`（6,071,134B）；`sha256sum -c` 6/6 OK；与消息一致 |
| P3 | 内嵌 payload 自洽 | **PASS** | `RootfsB.bin[0xcc:+0x5ca35e]` 的 sha == `root.squashfs` `55f6ffc4…`；`RootfsB.bin` 尾 680B = tclinux trailer（字符串表 `filesystem`/`arm`/`linux`…），非填充；`KernelB.pad` 经 `check_local_images()`（lzma→Image 14,778,880；`load/entry=0x80088000`；FIT self-check）通过 |
| P4 | `check_local_images()`（刷写前置检查） | **PASS** | 用 `/tmp/x3f14/x3_flash.py` 的 `check_local_images('m3-work/m3e/pack')`：`local images OK {'kern_fit':4539244,'kern_len':4510361,'rootfs_len':6071134,'rootfs_total':6072018}` |
| P5 | 尺寸/限额 | **OK** | KernelB.bin 4,539,500 ≤ 0x500000（余 703,380；≤0x4E0000 余 572,308）；squashfs 6,071,134 ≤ 0x6fff34（余 1,269,718）；RootfsB total 6,072,018 ≤ 0x700000；pads 5,242,880/29,360,128 = 0x500000/0x1c00000；五元组第 5 项 0x5ca35e = data_len |
| P6 | 模板/A 槽/flag | **OK** | flag-A `250e4347…`==`SHA_FLAG_A_SECTOR`；flag-B `c5f38437…`==`x3-owrt/out/flag-B.bin`；pack 不含 mtd3/mtd6（A 槽模板不参与） |
| P7 | 内核补丁/Image | **PASS** | `m3e-kernel.patch`（两处副本 sha 同为 `edb14c7f…`，==`git -C src/kernel-git diff`）3 处：7523 coalescing（`airoha_is(eth,751627,7528,7523)`；7523 `airoha_shared_irq`=false→走逐 ring `REG_RX_DELAY_INT_IDX`；PINT=16/PTIME=4→0x1004；QDMA0 base 0x1fb54000→期望回读地址 0x1fb54210；soc rx_ring=16）；subflow 对 `FLOW_TYPE_L2` 整条 `memcpy(&hwe,&e->data)`；7523 L2 查找后 `goto unlock`；仅 1 条 `pr_info_ratelimited("x3l2dbg: subflow commit sw=%u\n")`（commit_subflow_entry 仅两处调用：7523 L2 分支 + 7552 legacy；无 tc L2 规则时不触发→无日志噪声）；Image 内 `x3l2dbg` 字符串计数=1 |
| P8 | 权限/属主 | **PASS** | `diff (m3d vs m3e 非软链文件权限)` 仅多 2 个新文件（`etc/init.d/x3-mode`、`usr/sbin/x3-mode`，均 755）；`etc/config/wireless` 755 与 M3d 一致（round-1 F3 的 644 建议不适用，非回归）；解包树权限逐项一致（仅软链显示 777 属 unsquashfs 语义） |
| P9 | rootfs 清洁度 | **PASS** | `m3e-rootfs/root/` 空；diff m3d→m3e 仅：wireless、init.d/wpad、ap.uc、新增 init.d/x3-mode + rc.d `S99`/`K99x3-mode` + usr/sbin/x3-mode（6 处）；`/dev/console` 伪设备在 squashfs 内（解包需 root，非问题） |
| P10 | postcheck 41 项 | **PASS** | 代码计数：`def postcheck` 内 M3 分支前 `c(`=16；M3 分支 `c(`=27 行，其中 PPE offload 三项互斥（if/elif/else）执行 1 → 25；16+25=**41**。新增 8 项：WPAS、WPAPROC、X3MODE、X3PEND、X3RCD、GUEST、KV、STAIF；m3cmd 新增命令全为只读（`ubus list`/`ps`/`x3-mode status`/`[ -e ]`/`ls`/`uci -q get`/`iw dev`）；正则与预期输出匹配（见 §3 实测输出） |
| P11 | 设备前置状态 | **OK** | `uname -r`=6.18.64（M3d）；`br-lan 192.168.1.13/24`；`iw dev` 仅 `phy1-ap0`/`phy0-ap0`（无 STA）；`guest disabled=1/1`；`sta_radio` 节=0；`/root` 仅 `x3-mode-backup.tar`（21504B，刷机清 overlay 会抹掉，刷后建议 `[ -e /root/x3-mode-backup.tar ] && rm -f`）；`pending=no`；`rc.local` 无 rm_watchdog 残留；`ubus` 有 hostapd+wpa_supplicant（实机测试期 wpad init sha `72291f3c…`==M3e 的 wpad init，无影响） |
| P12 | M3e x3-mode 实机只读验证 | **PASS** | 拷到设备 `/tmp/x3-mode.m3e`：`sh -n` ok；`status` 输出 7 行（`模式: ap (pending=no)`/`br-lan 192.168.1.13/255.255.255.0 gw=192.168.1.1`/`wpa_supplicant ubus: 1`/guest 两行/`X3 X3_5G`）→ postcheck 的 X3MODE/GUEST 正则均匹配；`mode`→`ap`；无参数→干净帮助，exit 1 |

## 2. 剩余缺陷

### D-R2-1【Low-Medium，建议修；不阻塞刷机】wwan 默认路由开关跨模式残留
- 位置：`usr/sbin/x3-mode` 135-141（`do_wwan` 分支）、48-80（`do_router`）、160-179（`do_wwan_off`）。
- 机理：AP 模式执行 `x3-mode wwan ...` 会写 `network.wwan.defaultroute='0'`（不抢 br-lan 默认路由）。随后 `x3-mode router` **不动** `network.wwan`（保留 defaultroute=0）；在 router 模式下再执行 `x3-mode wwan ...` 只写 `metric='10'`，**不清 defaultroute** → wwan 永不安装默认路由 → “有线 WAN 优先，拔掉网线自动落到无线 wwan（metric 10）”这一注释与预期在该路径失效（`ip route` 无默认路由经 wwan，断网线后无外网）。反向（router 下 wwan metric=10 → 之后 AP 模式再 wwan）因 `x3-mode ap` 恢复整份备份而 wwan 被替换，无残留；`defaultroute=0` 本身不受 metric 影响，AP 下正常。
- 影响面：仅“先 AP 配过 wwan/中继测试 → 再切路由模式”或“AP 配 wwan → router 不重跑 wwan 就拔网线”的用户；默认 AP 态、router 主流程、postcheck、刷机均不受影响。
- 精确修复（3 行，rootfs 文本；改后需重打 squashfs+pack+重验取新五元组，第 5 项预计 `0x5ca35e`→略增）：
  1) `do_wwan` router 分支（137 行前）加：`uci -q delete network.wwan.defaultroute || true`
  2) `do_wwan` AP 分支（140 行前）加：`uci -q delete network.wwan.metric || true`
  3) `do_router`（例如 67 行 `z=$(zone_wan)` 之前）加：
     ```sh
     if uci -q get network.wwan >/dev/null 2>&1; then
         uci -q delete network.wwan.defaultroute || true
         uci set network.wwan.metric='10'
     fi
     ```
- 复核：AP 下 `x3-mode wwan X3 change-me-wifi 2g psk2` → `uci show network` 有 `defaultroute='0'`；`x3-mode router --wan-admin` → `uci -q get network.wwan.defaultroute` 空且 `metric='10'`；router 下 `x3-mode wwan ...` 后同上；`ip route` 有 `default via ... dev lan4`（lan4 在）与（拔线后）`default via ... dev phy0-sta0`。

### D-R2-2【Info】D2 的真实机制：`isolate` 本来就生效（ap.uc 改动为冗余但无害）
- 设备实测（M3d 的 ucode 运行时 + M3d 的 validate.uc，与 M3e 相同）：`validate('iface', {isolate:'1',...})` → `ap_isolate=true`、`isolate=null`；`isolate:'0'` → `ap_isolate=false`。依据：`/usr/share/schema/wireless.wifi-iface.json` 中 `isolate` 是 `ap_isolate` 的 **alias**；`lib/netifd/wireless/mac80211.sh:240` 在 `iface.prepare`/`ap.uc` 之前调 `validate('iface', v.config)`，validate 把 alias 改写成 `ap_isolate`（boolean）并删除 `isolate`；`ap.uc` 随后 `append_vars(..., 'ap_isolate', ...)` 输出 `ap_isolate=1`。
- 因此 `ap.uc:177` 的 `config.isolate` 恒为 null（该条件为死代码）；round-1 的 D2“isolate 无效”判断不准确，本改动 **无害**（`null || x` 等价原逻辑，`ap_isolate` 仍来自 validate 转换）。文档/审核口径应写：“`isolate '1'` 经 schema alias → validate 转成 `ap_isolate=1` 传给 hostapd；ap.uc 增补不改变行为”。

### D-R2-3【Info】文档/归档待刷后同步（D7 遗留，非镜像问题）
- `x3-owrt/out`（仍 M3d）、`out-m3d-20261231/` 已建；`patches-m3d/` 与 `m3-work/patches-m3d/` 均含 `m3e-kernel.patch`（内容一致）；`M3_acceptance.md`/`benchmark.md`/`README-M3.txt`/`out/说明.txt`/`pack.log`/`flash_exec_log.md`/`RE_X3.md` 尚为 M3d 口径（grep M3e 仅命中审核报告）；归档 02/`给维修师傅`、SHA256SUMS、两个 zip 待刷后同步。
- 刷后必须补：M3e 产物 sha/五元组；两轮审核（本文件 + image/flash/zuwang 三份）；M3e 变更清单（内核 coalescing+L2 bind；rootfs 6 处）；组网用法与限制口径（见 zuwang 报告 §4 + D-R2-2）；postcheck 41 项；`/root/x3-mode-backup.tar` 清理提示；测试原始输出 `reports/raw/m3e_*`。

## 3. 刷后验证要点（与本镜像相关）
1. postcheck 期望 `POSTCHECK PASS (41/41)`（`--tclinux 0x45436c,0x6d5c,0x44d299,0xcc,0x5ca35e`；若按 D-R2-1 重打包则以新 verify 五元组为准）。
2. AP 默认态：`ubus list` 有 `hostapd` 与 `wpa_supplicant`；`x3-mode status` 首行 `模式: ap (pending=no)`；guest 2 个 disabled；KV=`1/1,1/1`；`iw dev` 仅 2 个 AP。
3. RX 合并：`/proc/interrupts` 的 `36:` 在 iperf3 -R 8s 窗口速率较 M3d（~11k/s 量级）明显下降；如前所述（flash 审核 F6）设备无 devmem，可用 `insmod`/自写只读 `devmem` 或直接以 IRQ 速率 + 吞吐对比为证；QDMA0 ring0 delay-int 期望值 0x1004（地址 0x1fb54210）。
4. L2 试验（可选）：加 tc flower L2 规则 + iperf3 -R，`dmesg | grep x3l2dbg` 出现 `subflow commit sw=`（限速）且 `ppe/bind` 出现 `BND L2B`（记录；已知硬件不命中，无增益，仅作补丁生效证据）；测试后 `tc qdisc del dev eth0 clsact` 并 `dmesg -C`。
5. 组网：`x3-mode wwan X3 change-me-wifi 2g psk2`（不手工 reload）→ 10s 内 `phy0-sta0` 关联 + `wwan` up；`x3-mode wwan-off` → STA 接口消失（wpad restart）、AP 恢复；`x3-mode router --wan-admin` → 平板 DHCP 192.168.2.x、ping/iperf、`confirm`；`x3-mode ap` → 恢复 AP；AP 下 `x3-mode ap` 不重启。
