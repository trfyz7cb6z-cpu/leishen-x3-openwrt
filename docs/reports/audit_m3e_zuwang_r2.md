# M3e 审核（第 2 轮）：组网逻辑复核（round-1 修复后）

- 审核对象：`m3-work/m3e-rootfs`（相对 `m3d-rootfs` 的当前全部改动）＋ 当前 `m3-work/m3e/pack`（16:10:40 重建）＋ 设备只读 dry-run（192.168.1.13，M3d + 旧测试 overlay，只读，不改配置/不重启）。
- 输入：`x3-owrt/reports/audit_m3e_zuwang.md`（round-1 F1–F7）、`audit_m3e_image.md`（D1–D8）、`audit_m3e_flash.md`（F1–F6）。
- 审核方式：逐行读新版 `usr/sbin/x3-mode`（8191B）、`etc/config/wireless`、`usr/share/ucode/wifi/ap.uc`、`etc/init.d/wpad`、`etc/init.d/x3-mode`、`lib/netifd/wireless/mac80211.sh`；读 `wifi/validate.uc`、`wifi/common.uc`、`wifi/ap.uc`、`hostap/wpa_supplicant.uc`、`hostap/hostapd.uc`、`lib/netifd/{netifd-proto.sh,proto/dhcp.sh,dhcp.script}`、netifd 源码（`build_dir/.../netifd-2026.10.28/interface.c`）；host 侧 dash/bash/busybox 的 `set -e` 语义实测；设备只读 dry-run（把新脚本放 `/tmp/x3m_audit` 跑 `status/mode/ap/wwan(缺参)/无参` 后删除，不动 `/etc/config`）；解包当前 squashfs 核对 rootfs↔pack 一致性并重跑 `x3_verify_out.py`。
- **结论：GO（无 High/Medium 阻塞项）。** round-1 的 F1–F7 全部闭环（F7 按 D6 取舍：`mac80211.sh` 已恢复为 M3d 原版守卫，接受其低概率前提，wpa_supplicant 由 wpad S19 先于 network S20 启动）。本轮新增 1 个 Low（N1：wwan 的 `defaultroute`/`metric` 跨模式残留，只在「AP 下先配 STA → 切 router → 再配 STA」或「AP 下配 STA 后切 router 拔网线」序列上表现为 wwan 不接默认路由）、若干 Info/验证项（N2–N8）与 2 处对 round-1 结论的**更正**（D2 是误报；F3 权限非问题）。**建议刷前顺手修 N1（3 行）并重打包→重验→取新五元组；不修则必须把 N1 写进文档限制。**

---

## 1. round-1 缺陷闭环（F1–F7 / D2–D6）

| # | round-1 问题 | 现状 | 证据（新文件行号/实测） |
|---|---|---|---|
| F1（High） | `wifi` 路径错（`/usr/sbin/wifi` 不存在） | **已修** | `x3-mode:155,176` 均为 `/sbin/wifi reload`；`m3e-rootfs/sbin/wifi` 存在（1864B，`reload` → `ubus call network reload`，`sbin/wifi:54-55,88`）；设备上 `which wifi` = `/sbin/wifi`（round-1 实测） |
| F2（Med） | `ieee80211v` 非法 → 802.11v 未开 | **已修** | `wireless` 两个 AP iface 改为 `option bss_transition '1'`；schema `wireless.wifi-iface.json` 有 `bss_transition`（boolean）；`ap.uc:199` 的 append_vars 白名单含 `bss_transition`；全文件不再出现 `ieee80211v`（grep=0） |
| F3（Med） | 备份陈旧 + AP 模式 `ap` 会静默回滚 | **已修** | `x3-mode:51` 每次 `router` 无条件 `tar -C / -cf "$BACKUP" etc/config`；`x3-mode:82-87` 已是 AP 且无 `--force` → 提示并 `exit 0`；`:205` `ap) shift; do_ap "$@"`；帮助 `:10-11` 同步；设备 dry-run `x3-mode ap`（当前 AP）→ 仅打印提示 `rc=0`，无重启 |
| F4（Med） | 换频段残留旧 STA；AP 模式 wwan 抢默认路由；router 模式 wan/wwan 同 metric | **已修（主体）**；残留见 N1 | `:120-124` 先探测 `had_sta` 再删两个 `sta_radio*`；`:152-155` `had_sta=1` 时 `wpad restart` 再 `/sbin/wifi reload`；`:135-141` AP→`wwan.defaultroute=0`、router→`wwan.metric=10`；`do_wwan_off:161-177` 删 wwan/sta + reload + wpad restart。netifd 侧确认选项有效：`interface.c:93,95,996-997,1011`（`defaultroute`→`no_defaultroute`、`metric`→`iface->metric`），`netifd-proto.sh:2` 默认选项含 `defaultroute peerdns metric` |
| F5（Low） | 帮助输出混入脚本行 | **已修** | `:210` `sed -n '2,14p'`；设备 dry-run 无参 → 只输出注释行（含用法/各子命令），`rc=1`；不含 `set -e`/`BACKUP=`（第 15 行 bootcheck 帮助未显示，属内部命令，见 N6） |
| F6（Low） | `@device[0]` 硬编码 | **已修** | `:24-26` `br_dev()`（`uci show network` 按 `name='br-lan'` 反查）；`:52,:95` 使用；设备实测该 sed 输出 `@device[0]`；查不到时回退 `@device[0]` 并在 add_list 失败时由 `set -e` 中止（未 commit，安全） |
| F7（Low/Info） | 守卫反转的 `ubus wait_for` 风险 | **已按 D6 取舍：撤销反转** | `m3e-rootfs/lib/netifd/wireless/mac80211.sh` 与 `m3d-rootfs` **逐字节一致**（diff 为空，守卫仍为 `length(supplicant_data) > 0 && fs.access(...)`）；STA 场景 `supplicant_data` 非空 → `supplicant.setup` 仍会调用；STA 清理不依赖空 config_set，而由 `wpad restart` 完成（`x3-mode:152-154,177`）；wpad S19 早于 network S20 → 正常情况下对象已存在 |
| D2（Med） | `isolate '1'` 无效 | **误报（见 §3 更正）**；`ap.uc:177` 仍加了 `config.isolate ||`（防御性冗余，无害） | `validate.uc:95-104` 运行时把 alias 转成 `ap_isolate`；`mac80211.sh:240` 对 ap/sta/adhoc/mesh 调 `validate('iface', v.config)`；`ap.uc:193` append 白名单含 `ap_isolate`；`common.uc:39-52` `append` 对 bool false 写 0、undefined 跳过 |
| D3（Low-Med） | 备份陈旧 | **已修** | 同 F3（`:51` 无条件重拍） |
| D4（Low） | `@device[0]` 假设 | **已修** | 同 F6 |
| D5（Low） | `do_ap` 恢复前未校验 tar | **已修** | `:89` `[ -f "$BACKUP" ] && tar -tf "$BACKUP" >/dev/null 2>&1`；损坏/缺失 → `:93-107` 写回默认 AP 配置（并 `:94` 提示）；`bootcheck:186-196` 同样校验，无效时只清 pending、保留当前配置并 logger 记录 |
| D6（Low） | 守卫反转无收益 | **已修** | 同 F7 |
| D1/F1（pack 漂移） | 15:42 包缺 `mode` 子命令 | **已修（16:10:40 重建）** | 见 §4：当前 squashfs 内 `x3-mode`(8191B)=当前 rootfs；`wireless` 含 `bss_transition`×2；`ap.uc` 含 isolate 行；`mac80211.sh`=M3d；`x3_verify_out.py` PASS |

---

## 2. 新增发现

### N1【Low｜建议刷前修，或写入文档限制】`network.wwan` 的 `defaultroute`/`metric` 跨模式残留
- 位置：`usr/sbin/x3-mode` `do_wwan()` `:135-141`、`do_router()` `:48-80`。
- 机理（已核对 netifd 源码）：`option defaultroute '0'` → `interface.c:996-997` `no_defaultroute=true`（该接口的默认路由不安装，与 metric 无关）；`option metric '10'` → `interface.c:1011` `iface->metric=10`。两个选项在 AP 分支只设 `defaultroute=0`（不删旧 `metric`）、router 分支只设 `metric=10`（不删旧 `defaultroute`）。
- 触发序列与影响：
  1. `AP → x3-mode wwan ...`（`wwan.defaultroute=0`）→ `x3-mode router`（不动 wwan）→ 再 `x3-mode wwan ...`（设 `metric=10`，`defaultroute=0` 仍在）→ wwan 拿到地址但**不安装默认路由** → 拔掉 lan4 后无法自动落到无线 WAN。
  2. `AP → x3-mode wwan ...` → `x3-mode router` → 拔掉 lan4：wwan 仍带 `defaultroute=0`，同样不接管默认路由（插着网线时一切正常，故不易察觉）。
  3. 反向：router 下配 STA（`metric=10`）后 `x3-mode ap` 会整份恢复备份（备份拍于切 router 前，通常无 wwan）→ 无残留；仅当 AP 阶段先配过 STA 再切 router 时，备份里的 wwan 带 `defaultroute=0`、无 metric（=情形 2）。
- 修复（3 行，全部在 `x3-mode`）：
  ```sh
  # do_wwan router 分支（:136-137 附近）：
  uci set network.wwan.metric='10'
  uci -q delete network.wwan.defaultroute || true
  # do_wwan AP 分支（:139-140 附近）：
  uci set network.wwan.defaultroute='0'
  uci -q delete network.wwan.metric || true
  # do_router（uci commit 前，:75 附近）：
  if uci -q get network.wwan >/dev/null 2>&1; then
      uci set network.wwan.metric='10'
      uci -q delete network.wwan.defaultroute || true
  fi
  ```
- 复核：AP 下 `x3-mode wwan` → `x3-mode router` → 拔 lan4：`ip route` 默认路由应走 `phyX-sta0`；router 下 `x3-mode wwan` 后 `ubus call network.interface.wwan status` 的 route 列表含 `0.0.0.0/0` metric 10。
- 若不在刷前修：文档必须写明「在 AP 模式配置过 STA 后再切路由模式，需重新执行一次 `x3-mode wwan` 才会让 wwan 接管默认路由」。

### N2【Info】`do_ap` 默认配置分支不清理 wwan / STA / guest
- `:93-107` 仅在备份缺失/损坏时走；若设备处于 router 且带 STA 配置、备份又损坏 → 写回 AP 默认网络但保留 `network.wwan`、`wireless.sta_radio*`、wan zone 里的 `wwan`（STA 仍会尝试关联）。概率低（需备份损坏）；修法：该分支顺带 `uci -q delete network.wwan || true`、删两个 `sta_radio*`、从 wan zone 列表移除 `wwan`（可复用 `do_wwan_off` 的清理片段）。不阻塞。

### N3【Info】`bootcheck` 的 300s 从开机算起
- `:181-198`：`S99x3-mode boot()` 启动 `sleep 300` → 实际窗口 ≈ 开机耗时（约 40–60s，5G CAC 另计）+ 300s ≈ 6 分钟。帮助/文档的“5 分钟内 confirm”偏保守；建议文档写「重启后约 5 分钟（开机后 300 秒）内执行 `x3-mode confirm`」。

### N4【Info｜刷后必验】`had_sta=1` 路径（wpad restart → wifi reload）未实机验证
- 现网设备（M3d）overlay 上跑的是 15:36 版旧脚本；`had_sta` 逻辑是 16:10 重写新增，且当时实机只验证了「首次加 STA（`had_sta=0`）→ wifi reload → 关联成功」。
- 风险：`wpad restart` 会同时重启 hostapd（AP 掉线 + 5G 重新 CAC 60s），随后 `wifi reload` 再触发一次 hostapd/supplicant 配置；预期可用但需实测。
- 刷后验证：`x3-mode wwan X3 change-me-wifi 2g psk2` → 等 10s `iw dev` 见 `phy0-sta0` 且 `iw dev phy0-sta0 link` = Connected → 再 `x3-mode wwan X3_5G change-me-wifi 5g psk2`（不先 off）→ 等 80s，`iw dev` 中 **`phy0-sta0` 应消失**、只剩 `phy1-sta0`（可能因上游 5G 信号弱而未连上，但旧频段接口不得残留）；`logread` 无 hostapd 配置报错。

### N5【Info｜刷后必验】`bss_transition '1'` 未实机验证
- round-1 实机验证时 `wireless` 里还是无效的 `ieee80211v`；改成 `bss_transition` 后尚未上机。
- 刷后验证：`iw dev` 两个主 AP 正常起来（5G 等 CAC 60s）；平板连 `X3_5G` 拿到 192.168.1.x、link 2401Mbps；`logread | grep -i hostapd` 无 `bss_transition`/配置错误；`ubus call hostapd status`（或 `hostapd` 对象在）正常。若异常：把两处 `bss_transition` 去掉即可（不影响其它功能）。

### N6【Info】帮助输出不含 `bootcheck` 行
- `:210` `sed -n '2,14p'`；`bootcheck` 用法在 `:15`。属内部命令，可接受；若要完整帮助改 `2,15p`（仍不含 `set -e`）。不阻塞。

### N7【Info｜文档口径更正】AP+STA 同射频时 **AP 信道自动跟随 STA**（不是必须手动改 radio channel）
- 依据：`mac80211.sh:258` `data.channel_follow = true`（STA 分支）→ `hostapd.uc:600-601` 写 `#channel_follow 1` → `hostapd.uc:1042` 当 `channel_follow && apsta_freq` 时用 STA 上报频率驱动 AP；实机证据：round-1 测试 STA 关联 ZTE（ch8/2447MHz）后 `iw dev phy0-ap0` 显示 `channel 8 (2447 MHz)`（配置为 ch9）。
- 文档应写：「同射频 AP+STA 时 AP 信道自动跟随上游 STA；**频宽/htmode 仍按 radio 配置**（如上游 80MHz 而 radio1 为 HE160 时建议改 `htmode` 与上游一致），5G 改配置/重启后 ch36 160MHz 需 CAC ≤60s」。不要再写「必须把 radio channel 改成上游」。

### N8【Low｜文档】访客 SSID 的安全/隔离边界（与 round-1 §4 一致，补充确认）
- `guest_radio0/1` 默认 `disabled=1`；启用后与主网同 `br-lan`/同 `192.168.1.0/24`、同一 DHCP/广播域；默认密钥与主网相同 `change-me-wifi`（必须提示改）；`isolate=1`→`ap_isolate=1` 只做**同一 BSS 内客户端互访隔离**（`ap.uc:177` + `append_vars` 含 `ap_isolate`；`common.uc:47-49` bool→1/0），不隔离主网段（访客仍可访问 LAN 设备）。要真正隔离访客需 router 模式 + 独立子网/VLAN + 防火墙（M3e 未内置）。

---

## 3. 对 round-1 结论的更正（审核记录准确性）

1. **D2「`isolate '1'` 无效」是误报**：`validate.uc:95-104` 在运行时把 schema 中 `type == 'alias'` 的键换成默认键（`dict[ap_isolate] = v; delete dict[isolate]`），`mac80211.sh:240` 对每个 ap/sta/adhoc/mesh iface 调 `validate('iface', v.config)`，因此在 `ap.uc` 执行前 `config.ap_isolate` 已 = 1、`config.isolate` 已不存在。→ M3d 基线机制下 `option isolate '1'` 本来就生效；M3e 里 `ap.uc:177` 加 `config.isolate ||` 是**无害的防御性冗余**（保留即可，无需为它重打包）；隔离效果仍建议用双客户端实测一次（可选）。
2. **audit_m3e_flash F3「wireless 755→644」非问题**：`m3d-rootfs/etc/config/*` 全部为 755（10 个文件实测），M3e `wireless` 755 与既有约定一致；squashfs 内也是 755。
3. round-1 文档口径「AP+STA 需手动把 radio channel 设成与上游一致」应改为 N7 的 channel_follow 表述。
4. round-1 F4 修复采用「有线 WAN metric 0 优先、wwan metric 10 兜底」（未采用 F4 建议里的 `wan.metric=20`）——设计合理（插线走有线、拔线自动落 wwan），**不是**缺陷；但需配合 N1 修复才完整。

---

## 4. 本次独立验证记录

### 4.1 当前 pack（16:10:40 重建）与 rootfs 一致性
- `x3_verify_out.py`（重跑，只读；pack 文件 mtime 未变）：`B tclinux_info five: ['0x45436c','0x6d5c','0x44d299','0xcc','0x5ca35e']`，`RESULT: PASS`。
  - **⚠️ 与 `audit_m3e_flash.md` 里记的 `0x5ca21a` 不同**：那是 15:42 包的值；16:10 重打包后第 5 项变为 `0x5ca35e`（=rootfs data_len 6,071,134=0x5CA35E）。**postcheck 必须用 `0x45436c,0x6d5c,0x44d299,0xcc,0x5ca35e`**（若再改 rootfs 重打包，需重新 verify 取新值）。
- 当前 pack SHA（`sha256sum` 实测 = `m3e/pack/SHA256SUMS.txt`）：`KernelB.bin 00a9fdd5…`、`RootfsB.bin 980e2f88…`、`KernelB.pad af345693…`、`RootfsB.pad 5b384396…`、`flag-A.bin 250e4347…`、`flag-B.bin c5f38437…`；`m3e/root.squashfs` 6,071,134B（16:10）；`Image` sha `953fb6db…` 14,778,880B（15:42，内核未再改）。
- 解包核对（`unsquashfs4` 解到 `/tmp/m3e_chk`）：`usr/sbin/x3-mode` sha `a780dad7…` == rootfs；`etc/config/wireless` sha `f1d48382…` == rootfs，含 `bss_transition`×2；`ap.uc` 含 `config.isolate ||`；`mac80211.sh` 与 rootfs 一致（=M3d 版）；`etc/init.d/wpad`/`x3-mode` 均在包内。
- rootfs 变更清单（`diff -rq m3d-rootfs m3e-rootfs`）：`etc/config/wireless`、`etc/init.d/wpad`、`etc/init.d/x3-mode`（新）、`etc/rc.d/{S,K}99x3-mode`（新软链）、`usr/sbin/x3-mode`（新）、`usr/share/ucode/wifi/ap.uc`、`lib/netifd/wireless/mac80211.sh`（=M3d，无差异）。`sh -n` 全部通过；权限：x3-mode/init/wpad 755、wireless 755（同 M3d 约定）、ap.uc 755。

### 4.2 设备只读 dry-run（把新 `x3-mode` 拷到 `/tmp/x3m_audit`，跑完删除；未动 `/etc/config`、未重启）
- 无参：输出注释行（含 `status | mode`、router/ap/confirm/wwan/wwan-off 各用法），`rc=1`；不含 `set -e`/`BACKUP=`。
- `mode` → `ap`，`rc=0`；`status` → 模式 ap/pending=no、br-lan 192.168.1.13/24 gw 192.168.1.1、wpa_supplicant ubus: 1、guest 两个 disabled=1、wireless X3/X3_5G，`rc=0`。
- `ap`（当前 AP、无 --force）→ 仅打印“已是 AP 桥接模式（如确需恢复备份: x3-mode ap --force）”，`rc=0`，无重启/无写配置。
- `wwan`（缺参）→ 用法提示，`rc=1`；`bogus` → 帮助，`rc=1`。
- `br_dev` 同款 sed 在真实配置上输出 `@device[0]`；`zone_wan` 输出 `1`（与脚本解析一致）。

### 4.3 `set -e` 语义实测（dash / bash / busybox sh 三者一致）
- `set -e; [ -f /nonexistent ] && echo x; echo AFTER` → 打印 AFTER（`do_ap:94` 的 `[ -f "$BACKUP" ] && echo …` 安全，且后面还有命令）。
- `set -e; for n in wan wan6; do [ "$n" = wwan ] && present=1; done; echo AFTER` → 打印 AFTER（`do_wwan:145` 安全）。
- `set -e; for n in a b; do [ "$n" = q ] || new="$new $n"; done` → 正常（`do_wwan_off:166-168` 安全）。
- `set -e; x=$(false); echo` → **不打印**（赋值型命令替换失败会退出）→ 已核对脚本内所有 `var=$(...)`：`cur_mode`（末尾 echo）、`br_dev`/`zone_wan`（`uci show | sed | head` 管道末命令 0）、`dev=$(br_dev)` 均不会返回非 0；无此坑。

### 4.4 设备现状（只读；刷前 overlay 残留，刷后应消失）
- 设备运行 M3d（`tclinux_info` B = `0x43cb68,0x6d5c,0x435a97,0xcc,0x5c9672`）；overlay 里是 round-1 期间的**旧测试件**：`/usr/sbin/x3-mode` 6808B（15:36 版）、`/etc/config/wireless` 仍为 `ieee80211v` 版、`/root/x3-mode-backup.tar` 存在；`/etc/init.d/wpad` 已是双实例版（含 wpa_supplicant）。→ 刷 M3e 会重建 overlay（/root 清空、/etc/config 用 squashfs 内 M3e 版）。**刷后第一件事**：确认 `/root` 为空、`/etc/config/wireless` 含 `bss_transition`×2、`/usr/sbin/x3-mode` 8191B、`x3-mode mode` 可执行。

---

## 5. 文档必须写实清单（M3e 交付文档/README/说明）

1. **组网功能总览**：AP 桥接（默认，同 M3d）；`x3-mode router` 路由/NAT；`x3-mode wwan` 无线客户端（STA）+ wwan(DHCP)+wan zone；访客 SSID（默认关）；`ieee80211k` + `bss_transition`（802.11v）；`x3-mode confirm`/自动回退；`x3-mode ap [--force]`。
2. **路由模式**：`x3-mode router [--wan-admin]` → lan4=WAN 静态 192.168.1.13/24 gw 192.168.1.1、br-lan 192.168.2.1/24、DHCP+NAT（**双层 NAT**）；WAN 参数是固定值（光猫网段不同需 uci/LuCI 改）；`--wan-admin` 仅调试用（默认 wan input=REJECT）；**重启后约 5 分钟（开机后 300 秒）内**须 `x3-mode confirm`，否则自动回退并重启（回退/重启期间设备不可用约 2 分钟）；`x3-mode ap` 恢复的是**切换前整份 /etc/config 快照**（切换后改的配置会丢），已是 AP 时需 `--force`；无备份/备份损坏时写回默认 AP 配置。
3. **STA/无线中继**：`wwan`=DHCP 客户端 + wan zone（NAT，独立子网），**不是 L2 桥接式中继**；AP+STA 同射频：**AP 信道自动跟随 STA**（channel_follow），频宽/htmode 仍按 radio 配置（建议与上游一致）；同射频半双工吞吐≈减半；**2.4G STA 已实测**（关联光猫 ZTE `X3`/change-me-wifi、拿地址、ping 通）；**5G STA 未实测成功**（上游 5G 信号弱约 -85dBm，认证超时），不得写成“5G 中继已验证”；AP 模式下配 STA 时 `wwan` 不接管默认路由（仅测试链路）；router 模式下有线 WAN(metric 0) 优先、wwan(metric 10) 兜底（**并写明 N1 限制**：AP 下配过 STA 再切 router 需重跑一次 `x3-mode wwan`）；换频段/换 SSID 会重启 wpad（AP 掉线 + 5G CAC 60s）；`wwan-off` 会 reload + 重启 wpad 清残留 STA 接口。
4. **访客 SSID**：`X3-Guest`/`X3_5G-Guest`，默认 `disabled=1`；启用后与主网**同一 br-lan/同子网**、默认口令与主网相同（**务必改**）；`isolate=1` 仅同 BSS 客户端互访隔离（不隔离主网）；5G 访客随 5G 重启需 CAC 60s。
5. **k/v 与“与光猫组网”**：`ieee80211k`→rrm_neighbor/beacon report；`bss_transition`→802.11v；**未启用 802.11r**（无 mobility_domain）、**无 EasyMesh/802.11s 控制协议**；光猫（ZTE）本身也广播 `X3`/`X3_5G`（同名同密码，实机已证），因此“同 SSID 漫游”= 现网同名 AP + k/v 辅助、切换由终端决定——**不要写“完美 mesh/无缝漫游”**。
6. **wpad/系统**：`wpad` 现在同时启动 `hostapd` 与 `wpa_supplicant`（都在 ujail、root + 降权 caps；wpa_supplicant 空闲 RSS≈3.7MB）；`mac80211.sh` 保持 M3d 守卫版（未改）；`x3-mode` 仅在 rootfs（不涉内核）。
7. **M3e 内核变更**：EN7523 默认开 RX 合并（16 帧/80µs；`airoha_eth.c` `airoha_qdma_setup` 条件加 7523；IRQ36 速率应显著下降——刷后实测填数）；L2 bridge FOE 绑定两处修复（`airoha_ppe.c`，仅影响有 tc L2 规则时，实测仍无吞吐增益）；`patches-m3d/README.md §6` 的“已回退未入镜像”口径要改为“M3e 起已入镜像（`m3e-kernel.patch`）”。
8. **审核/档案**：`audit_m3e_zuwang_r2.md`（本文件）、`audit_m3e_flash.md` 里的五元组更新为 `0x5ca35e`（若再改 rootfs 则重取）、`out/` 替换为 M3e 前先留 `out-m3d-20261231/`、`patches-m3d` 两份合并、归档 SHA/两个 zip/给维修师傅同步、`reports/raw` 收 M3e 测试原始输出。

---

## 6. 刷前/刷后清单与最终结论

**刷前（建议）**
1. 修 N1（3 行）→ `mksquashfs4` → `x3_image_pack.py` → `x3_verify_out.py` 取新五元组（并更新 `audit_m3e_flash.md` 的 `<NEW_FIVE>`/SHA）→ 快速复核 `x3-mode` 与 squashfs 一致。若决定不修 N1：把 §5-3 的限制写进文档，然后按当前 16:10 包（五元组 `0x45436c,0x6d5c,0x44d299,0xcc,0x5ca35e`）刷。
2. 冻结后勿再动 rootfs（任何改动都会变五元组）。

**刷后必验（按 `audit_m3e_flash.md` §7 执行，另加）**
- 基础：postcheck 33/33（用 `0x5ca35e`）；`/root` 空；`x3-mode mode` = ap；`iw dev` 2 主 AP；`ubus list` 有 hostapd + wpa_supplicant；`ps` 见两 ujail 实例；`logread` 无 hostapd 报错（**N5**：bss_transition 生效且 AP 正常）。
- 组网 A（访客）：启用 guest_radio0/1 → 等 5G CAC → `iw dev` 4 个 AP（`phy0-ap1`/`phy1-ap1`）→ 关回；`/etc/config/wireless` 恢复 `disabled=1`。
- 组网 B（STA）：`x3-mode wwan X3 change-me-wifi 2g psk2` → 10s 内（无需手工 reload）`iw dev` 见 `phy0-sta0` 且 `iw link` Connected（**F1 复核**）；AP 信道自动跟随（**N7**）；`ip route` 默认路由仍走 `br-lan`（`defaultroute=0` 生效）；`x3-mode wwan X3_5G change-me-wifi 5g psk2`（换频段，**N4**：`phy0-sta0` 消失）；`x3-mode wwan-off` → STA 接口消失、wan zone 列表恢复 `wan wan6`（`uci show firewall`）、`wan.metric` 不存在。
- 组网 C（路由）：`x3-mode router --wan-admin` → 平板 192.168.2.x、ping/iperf、`confirm`、`x3-mode ap`（恢复备份）→ 回 AP；再验一次「改配置→router→ap」回到**切换前**配置（F3）；AP 模式下 `x3-mode ap` 不重启。
- 内核：`iperf3 -R` 时 `/proc/interrupts` irq36 速率（对比 M3d ~11k/s，应明显下降）；吞吐与 M3d 基线一致（±噪声）。
- 收尾：删 `/root/x3-mode-*`、确认 guest 仍 disabled、5G ch36 HE160 / 2.4G ch9 HE40、`x3-mode status` 干净。

**最终结论：GO（无 High/Medium）。** 剩余只有 1 个 Low（N1，建议刷前 3 行修掉或写入文档限制）与 N2–N8 的 Info/验证项（刷后清单覆盖）。round-1 的 F1–F7/D2–D6 已全部闭环；D2 属 round-1 误报（本报告 §3 已更正）；当前 16:10 包与 rootfs 一致、verify PASS，但**五元组已变为 `0x5ca35e`**（勿用 `0x5ca21a`）。
