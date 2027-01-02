# M3e 审核（第 1 轮）：组网逻辑与边界情况

- 审核对象：`m3-work/m3e-rootfs`（相对 `m3d-rootfs` 的 4 处改动）＋设备只读现场检查（M3d+临时部署的 M3e 组网文件，192.168.1.13）＋临时 uci 目录（`/tmp/ut`，测完删除，不动 `/etc/config`）。
- 审核方式：逐行读 `usr/sbin/x3-mode`、`etc/init.d/wpad`、`etc/init.d/x3-mode`、`etc/config/wireless`、`lib/netifd/wireless/mac80211.sh` 与相关 ucode（`wifi/ap.uc`、`wifi/supplicant.uc`、`hostap/wpa_supplicant.uc`、`hostap/common.uc`、`schema/wireless.wifi-iface.json`）；在设备上做只读检查（`uci show/get`、`which`、`ubus list`、`iw dev`、`logread`）与临时 uci 目录实验；结合本轮已做的实机功能测试记录。
- 结论：**方向正确、主体可用，但不可按现状直接刷**。有 **1 个 High 缺陷必须修**（`wifi` 命令路径写错 → `x3-mode wwan/wwan-off` 的“立即生效”实际不生效）、**3 个 Medium**（`ieee80211v` 不是有效 UCI 选项 → 802.11v 实际没开；router 备份陈旧会在二次切换时回滚掉用户新配置；`x3-mode wwan` 换频段残留旧 STA 接口 + AP 模式默认路由冲突）、**2 个 Low**（`x3-mode` 帮助输出含非注释行；`br-lan` 段定位假设 `@device[0]`）。全部是 rootfs 文本级小改，**不需要重编内核/镜像重打之外的东西**；修完重打 squashfs 并复核即可。

---

## 1. 变更清单（m3d-rootfs → m3e-rootfs，已核对）

| 文件 | 变更 | 备注 |
|---|---|---|
| `etc/init.d/wpad` | hostapd 实例 + 新增 `wpa_supplicant` 实例（`-n -s -g /var/run/wpa_supplicant/global`，ujail+`wpad.json` caps，root，respawn 3600 1 0） | 755 |
| `etc/config/wireless` | `default_radio0/1` 加 `ieee80211k '1'`、`ieee80211v '1'`；新增 `guest_radio0/1`（`X3-Guest` / `X3_5G-Guest`，psk2，`isolate '1'`，`disabled '1'`，network=lan） | 644 |
| `lib/netifd/wireless/mac80211.sh` | 守卫从 `length(supplicant_data) > 0 && fs.access(...)` 改回 fork 原版 `fs.access('/usr/sbin/wpa_supplicant','x')` | 755 |
| `etc/init.d/x3-mode` + `etc/rc.d/{S,K}99x3-mode` | 新增：`boot()` 调 `/usr/sbin/x3-mode bootcheck` | 755 / 软链 |
| `usr/sbin/x3-mode` | 新增：`status/router/ap/confirm/wwan/wwan-off/bootcheck` | 755 |

squashfs 内已核对含上述文件（`unsquashfs4 -ll m3e/root.squashfs`）：`etc/config/wireless`(1451B)、`etc/init.d/wpad`(1469B)、`etc/init.d/x3-mode`(242B)、`etc/rc.d/S99x3-mode`、`etc/rc.d/K99x3-mode`；`m3d→m3e` 其余文件逐字节一致（`diff -rq` 仅上述差异；`etc/TZ`、`etc/board.json`、`sbin/insmod` 等为原有悬空软链，两侧相同）。`rc.d/S19wpad`、`K21wpad` 软链目标两侧一致（`../init.d/wpad`；`diff -rq` 对软链的 “differ” 为误报，`readlink` 已核对）。

---

## 2. PASS 清单（附证据）

| # | 项 | 结果 | 证据 |
|---|---|---|---|
| P1 | wpad 双实例在 ujail 内以 root 启动，`wpa_supplicant` ubus 对象出现、`hostapd` 不受影响 | PASS | 实机：`/etc/init.d/wpad restart` 后 `ubus list` = `hostapd` + `wpa_supplicant`；`ps` 见 `/sbin/ujail -n hostapd`/`-n wpa_supplicant` 两实例；`x3-mode status` → `wpa_supplicant ubus: 1` |
| P2 | 常驻 wpa_supplicant 在 AP-only 下无副作用（CPU/RSS/AP 可用） | PASS | 实机：`ps` RSS 3756KB；AP `phy0-ap0`/`phy1-ap0` 正常；`x3-mode router`→`confirm`→`ap` 两次重启（带新 wpad + 反转守卫的 mac80211.sh）AP 均正常起来 |
| P3 | `x3-mode router --wan-admin` 端到端（lan4=WAN、br-lan 192.168.2.1、DHCP、NAT） | PASS | 实机：`x3-mode status` → router/pending=yes；`br-lan 192.168.2.1/24`、`lan4 192.168.1.13/24`、默认路由 `via 192.168.1.1 dev lan4`；`/tmp/dhcp.leases` 见平板 `192.168.2.168` 等 4 条；平板 ping 192.168.1.1/192.168.1.15 OK；iperf3 -R 经 NAT 244Mbps（当时平板在 2.4G 573Mbps） |
| P4 | `x3-mode confirm` 取消 pending；`x3-mode ap` 从备份恢复并 reboot；pending 清空 | PASS | 实机：`confirm` 后 `pending=no`；`ap` → “已从备份恢复 AP 桥接配置”；重启后 `x3-mode status` = ap、br-lan 192.168.1.13、SSH 恢复 |
| P5 | `zone_wan()` 解析 | PASS | 设备 `uci show firewall` 有 `firewall.@zone[0].name='lan'`、`@zone[1].name='wan'`；用脚本同款 sed 实测返回 `1` |
| P6 | wwan 加入/移出 wan zone 的 list 重建逻辑（不丢 wan/wan6） | PASS | 设备临时 uci 目录实测：before `[wan wan6 wwan]` → after `[wan wan6]`；`uci -q get ...network` 返回空格分隔串、`uci delete` 删整表语义符合脚本假设 |
| P7 | `uci set network.wan=interface` 对已存在节可用（重复切换不炸） | PASS | 临时 uci 目录实测 `set-existing-rc=0`，节保留为 interface |
| P8 | `set -e` 下 `A && B`、`for n in $(...)`、`[ -n "$z" ] && uci ...` 不会误退出 | PASS | 本机 dash 实测三种形态均继续执行（`after-and/after-for/after-bracket`）；脚本内 `|| true` 齐全 |
| P9 | `x3-mode wwan <ssid> <key> 2g psk2` 生成 STA 并成功关联（wpa_supplicant ubus 链路、ujail 权限、ucode） | PASS（但见 F1：脚本内 reload 路径错） | 实机：`phy0-sta0` managed、SSID X3、`iw link` Connected to 02:33:44:55:66:77；`ubus call wpa_supplicant status` running:true；`ubus call network.interface.wwan status` up:true、l3_device phy0-sta0、静态 IP 生效后 ping 192.168.1.1 0% loss |
| P10 | `x3-mode wwan-off` 清理（配置 + wpad restart 清残留 netdev） | PASS（配置/清理部分） | 实机：删除 sta 节 + wpad restart 后 `iw dev` 只剩 `phy0-ap0/phy1-ap0`，`ubus call wpa_supplicant status` interfaces 为空 |
| P11 | guest SSID 配置合法、可同时起 2.4G/5G 两个 BSS，与主 SSID 并存 | PASS | 实机：启用后 `iw dev` 出现 `phy0-ap1`（X3-Guest）+ `phy1-ap1`（X3_5G-Guest），主 AP 同时在；5G 因 ch36 160MHz 重启需 CAC，约 60s 后 `phy1-ap1` 起来（`br-lan: port 8(phy1-ap1) entered forwarding`）；随后已改回 disabled |
| P12 | `isolate '1'` 是合法别名（→ `ap_isolate`），`hostapd` 支持 `ap_isolate` | PASS（配置层） | schema `wireless.wifi-iface.json`: `"isolate": {"type":"alias","default":"ap_isolate"}`；`ap.uc` 的 `append_vars` 列表含 `ap_isolate`；`strings hostapd` 含 `ap_isolate`。**隔离效果未做双客户端实测**（见 §4） |
| P13 | `ieee80211k '1'` 合法且映射 `rrm_neighbor_report/rrm_beacon_report` | PASS | schema 有 `ieee80211k`；`ap.uc:413-414` `set_default(config,'rrm_neighbor_report',config.ieee80211k)` 等；`strings hostapd` 含两个 rrm 字段；实机配置生效后 AP 正常 |
| P14 | `mac80211.sh` 守卫反转后 AP-only 可用；`supplicant.setup([], data)` 不报错 | PASS（但见 F7 备注） | 实机 2 次重启（router→ap→AP 起来）＋`ubus call wpa_supplicant config_set {"phy":"phy0","radio":0,"config":[]}` 返回 `{"pid":4798}` 无报错 |
| P15 | 权限/属主/大小 | PASS | 新脚本 755、wireless 644、软链正常；m3e squashfs 6,070,810B（M3d 6,067,826B，+2,984B，余量 1,270,042B） |
| P16 | `bootcheck` 启动链（`S99x3-mode` → `boot()` → `x3-mode bootcheck`）与后台 `sleep 300` 不会阻塞 rcS | PASS（代码） | `etc/init.d/x3-mode` 定义了 `boot()`；`rc.common` 在 boot 时调用 `boot()`；`bootcheck` 用 `( ... ) &` 放后台；`logger`=/usr/bin/logger(busybox)、`tar`=/bin/tar、`sync`/`reboot` 均在 PATH（设备实测 `which`） |

---

## 3. 缺陷清单（按严重度）

### F1【High，必须修】`/usr/sbin/wifi` 路径不存在 → `x3-mode wwan` / `wwan-off` 的立即生效失效
- 位置：`usr/sbin/x3-mode` 第 127 行、第 148 行：`/usr/sbin/wifi reload >/dev/null 2>&1 || true`。
- 证据：设备上 `which wifi` → **`/sbin/wifi`**；`ls /usr/sbin/wifi` → No such file。脚本用 `|| true` 吞掉错误 → **静默失败**。
- 影响：
  - `x3-mode wwan ...`：只 commit 了 uci，**不会**生成 STA 接口/关联（要到下次 `wifi reload`、`/etc/init.d/network reload` 或重启才生效）。本轮实机测试里之所以成功，是因为测试时在脚本之后又手工执行了 `wifi reload`，**掩盖了该 bug**。
  - `x3-mode wwan-off`：`wifi reload` 同样失败，但随后 `/etc/init.d/wpad restart` 生效，会把 STA 接口清掉（现象正常）；不过 hostapd 也会随 wpad 重启（5G 重新 CAC）。
- 精确修复：两处 `/usr/sbin/wifi reload` → `/sbin/wifi reload`（或直接 `wifi reload`）。同时 `do_wwan` 的提示文字保留“已触发 wifi reload”。
- 复核方法：改后 `x3-mode wwan X3 change-me-wifi 2g psk2` 后**不做任何手工操作**，10s 内 `iw dev` 应出现 `phy0-sta0` 且 `iw dev phy0-sta0 link` 为 Connected。

### F2【Medium，必须修】`ieee80211v '1'` 不是本版 wifi-scripts 的有效选项 → 802.11v 实际未启用
- 位置：`etc/config/wireless` 的 `default_radio0`、`default_radio1` 各一行 `option ieee80211v '1'`。
- 证据：`schema/wireless.wifi-iface.json` 无 `ieee80211v`（有 `bss_transition`，类型 boolean）；全仓 `grep -r ieee80211v package/network/config/wifi-scripts/` = 0 次；`ap.uc` 只透传 `bss_transition`（line 199）；`strings hostapd` 含 `bss_transition`；实机 logread 无任何 `ieee80211v` 相关告警（被静默忽略，**不会**开 802.11v）。
- 影响：文档/说明若写“已启用 802.11k/v”则 v 部分不实；`ieee80211k`（rrm_*）本身是有效的。
- 精确修复：两处 `option ieee80211v '1'` → `option bss_transition '1'`。（保留 `option ieee80211k '1'`。）
- 备注：即使 k/v 打开，hostapd 的 neighbor report 需要配置 `neighbor` 或客户端自行扫描；对“与光猫同 SSID 漫游”只能算“辅助”，文档不要承诺无缝漫游。

### F3【Medium，必须修】备份陈旧：二次 `x3-mode router` 不会刷新备份；AP 模式下 `x3-mode ap` 会静默回滚到旧配置
- 位置：`usr/sbin/x3-mode` 第 45 行 `[ -f "$BACKUP" ] || tar -C / -cf "$BACKUP" etc/config`；`do_ap()` 第 77-80 行。
- 证据/推演：
  1. 首次 AP→router：备份 = 当时 AP 配置（B0）。`x3-mode ap`/自动回退都恢复 B0 —— 正常。
  2. 用户回到 AP 后改了配置（换 SSID、开 guest、加 wwan…），再次 `x3-mode router`：`-f "$BACKUP"` 为真 → **不刷新** → 备份仍是 B0；之后 `x3-mode ap`（或 5 分钟自动回退）会把用户的新 AP 配置**整段丢弃**，退回 B0。
  3. 已在 AP 模式时若误执行 `x3-mode ap`（存在旧备份）：会直接 `rm -rf /etc/config` 并恢复旧备份后重启 → 丢当前配置。
- 精确修复：
  - `do_router()`：进入时已是 AP 模式（第 44 行已判），把第 45 行改为无条件 `tar -C / -cf "$BACKUP" etc/config`（每次 AP→router 都刷新备份）。
  - `do_ap()`：开头加防护：
    ```sh
    if [ "$(cur_mode)" = "ap" ] && [ "$1" != "--force" ]; then
        echo "当前已是 AP 桥接模式；如需强制恢复 AP 配置（备份或默认值）请执行: x3-mode ap --force"
        exit 0
    fi
    ```
    并把 case 分支改为 `ap) shift; do_ap "$@" ;;`，帮助文本同步。
- 复核：AP→`router`（改个 SSID 后再 `ap`→改配置→再 `router`→`ap`），确认回到的是第二次切换前的配置；AP 模式下 `x3-mode ap` 不重启且提示需 `--force`。

### F4【Medium，建议修】`x3-mode wwan`：换频段残留旧 STA 接口；AP 模式下 wwan 与 br-lan 抢默认路由；router 模式 wan/wwan 默认路由同 metric 未定序
- 证据：
  - 实测：`wifi reload` 后（即使 `config_set` 传空列表）**不会**删除已存在的 STA netdev，只有 `wpad restart` 会（本轮实测：空 config_set 返回 pid 但 `phy0-sta0/phy1-sta0` 仍在；`/etc/init.d/wpad restart` 后消失）。`wpa_supplicant.uc` 的 `set_config` 看似会 `iface_cb(null, old)`→`iface_stop`，但实际只有 restart 生效（符合观察）；因此 `x3-mode wwan` 若在已有另一频段 STA 时直接加新 STA（脚本先 `uci delete wireless.sta_$radio` 只删目标频段），另一个频段的 STA 会残留并继续关联。
  - 默认路由：AP 模式 `network.lan` 静态配了 `gateway 192.168.1.1`（默认路由 metric 0）；`x3-mode wwan` 给 `network.wwan` 配 `proto dhcp`（拿上游默认路由 metric 0）。二者同 metric → 默认路由归属不确定；可能把设备自身/局域网出口切到弱信号 STA。
  - router 模式：`network.wan`（lan4 static，gw 192.168.1.1，metric 0）与 `network.wwan`（dhcp，metric 0）同时存在；网线插着时默认路由不确定（拔掉 lan4 时 netifd 会因接口 down 撤掉 wan 路由，wwan 能用）。
- 精确修复（`usr/sbin/x3-mode`，`do_wwan`）：
  ```sh
  # 记录是否有旧 STA（任一 radio）
  had_sta=0
  for r in radio0 radio1; do uci -q get wireless.sta_$r >/dev/null 2>&1 && had_sta=1; done
  # ...（删除两个 sta_radio* 再建目标频段的 sta_$radio）...
  # 默认路由：AP 模式下 wwan 不抢默认路由；router 模式下 wwan 优先于有线 WAN
  if [ "$(cur_mode)" = "ap" ]; then
      uci set network.wwan.defaultroute='0'
      echo "提示: 当前 AP 桥接模式下 wwan 不接管默认路由（仅用于关联/链路测试）；无线中继请先 'x3-mode router' 再配置 STA。"
  else
      uci set network.wwan.metric='10'
      uci -q get network.wan >/dev/null 2>&1 && uci set network.wan.metric='20'
  fi
  # ...commit 之后...
  if [ "$had_sta" = "1" ]; then /etc/init.d/wpad restart >/dev/null 2>&1 || true; sleep 1; fi
  /sbin/wifi reload >/dev/null 2>&1 || true
  ```
  并在 `do_wwan_off` 的 commit 前加 `uci -q delete network.wan.metric || true`（清掉我们设的 20）。
- 复核：`x3-mode wwan A change-me-wifi 2g psk2` → 再 `x3-mode wwan B change-me-wifi 5g psk2`（不先 off）→ `iw dev` 中 `phy0-sta0` 不再残留；AP 模式下 `ip route` 默认路由仍走 `br-lan`（`via 192.168.1.1 dev br-lan`）；router 模式下插 lan4 时默认路由走 `wwan`。

### F5【Low，建议修】`x3-mode` 无参数/未知参数的帮助输出混入脚本行
- 位置：第 178 行 `sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'`；实际第 15 行是 `set -e`、第 16 行是 `BACKUP=/root/x3-mode-backup.tar`，会一起打印出来。
- 修复：改为 `sed -n '2,14p' "$0"`（帮助注释只到第 14 行；若按 F3/F4 增补帮助行，相应调整范围或改为遇到非 `#` 行停止：`sed -n '2,/^[^#]/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'`）。

### F6【Low，建议修】`br-lan` 设备段定位硬编码 `network.@device[0]`（3 处）
- 位置：`do_router` 第 46-47 行、`do_ap` 第 82-83 行。
- 现状：当前镜像 `network.@device[0].name='br-lan'`（设备 `uci show network` 已核对），可用；但若用户/LuCI 在 br-lan 之前新增过其他 `config device`，会改错设备（把别的设备 ports 清空、br-lan 不变 → 路由模式失效甚至断网）。
- 修复：加 helper（与 `zone_wan` 同风格）：
  ```sh
  brlan_dev() {
      uci show network 2>/dev/null | sed -n "s/^network\.\(@device\[[0-9]*\]\)\.name='br-lan'$/\1/p" | head -1
  }
  ```
  用 `d=$(brlan_dev); [ -n "$d" ] || { echo "找不到 br-lan device 段" >&2; exit 1; }`，后续 `uci -q delete network.$d.ports` / `uci add_list network.$d.ports=...`。设备上已验证 `uci show network` 输出格式为 `network.@device[0].name='br-lan'`。

### F7【Low/Info】`mac80211.sh` 守卫反转的边界：`ubus wait_for wpa_supplicant` 潜在阻塞 & 空 config_set 实际不清 STA
- 现状：反转后 AP-only 也会调用 `supplicant.setup([], data)`。已实测 AP-only 正常（两次重启 + config_set 返回正常）；但：
  1. 若 `wpa_supplicant` ubus 对象在 wifi 配置时不存在（二进制缺失/启动更晚/崩溃重拉中），`supplicant.setup` 内 `system('ubus wait_for wpa_supplicant')` 会**阻塞** `mac80211.sh`，拖住该 radio 的 AP 起来（M3b 当初加守卫的原因）。当前 wpad `S19` 先于 `network S20` 启动 wpa_supplicant，实机两次重启均正常；属低概率风险。
  2. 空 `config_set` 实测**不会**移除已有 STA netdev（见 F4 证据），所以“反转守卫”本身没带来 STA 清理收益，清理靠 `wpad restart`；反转的作用只是保持 fork 原版行为/让有 STA 时 setup 正常。
- 可选加固（建议做，低风险）：把守卫写成
  ```js
  if (fs.access('/usr/sbin/wpa_supplicant', 'x') &&
      (length(supplicant_data) > 0 || global.ubus.list('wpa_supplicant')))
      supplicant.setup(supplicant_data, data);
  ```
  （`global.ubus` 在 mac80211.sh 已使用，见第 38-39 行；`supplicant.uc` 同款 `global.ubus.list('wpa_supplicant')` 判断）。这样对象缺失时不会 `ubus wait_for` 卡死，对象在时仍会调用（AP-only 下为空操作）。
- 若不想改 mac80211.sh，则至少接受上述低概率风险（并在文档/审核记录写明）。

---

## 4. 文档必须写实的口径（重要，防止过度承诺）

1. **无线中继（STA）**：是 `wwan`（DHCP 客户端）+ `wan` zone（NAT）方案 —— 即 X3 作为**独立子网路由/NAT**（router 模式下 LAN 192.168.2.x → NAT 到上游），**不是** L2 桥接式中继；同射频 AP+STA 要求**信道/频宽与上游一致**（`radio` 的 channel/htmode 要改），同射频半双工吞吐≈减半；5G 改配置/重启后 ch36 160MHz 需 CAC ≤60s；`x3-mode wwan` 需上游 SSID/密码/加密方式，实机已验证“2.4G STA 关联上游 + 拿地址 + ping 通”，**5G STA 因上游信号弱（约 -85dBm）未验证成功**（auth 超时），不能写成“5G 中继已验证”。
2. **与光猫同 SSID 的“漫游/Mesh”**：实机发现光猫（ZTE，BSSID 02:33:44:55:66:77 / :49）本身也广播 `X3` / `X3_5G`（与 X3 同名同密码）——即用户现网本来就是同名双 AP；X3 侧只是“同名 AP + 可选 k/v 辅助”；**没有** 802.11r（未配 `mobility_domain`），**没有** EasyMesh/802.11s 控制协议，**不能**宣称“真 mesh”；“无缝漫游”取决于终端，文档写成“同名 SSID + k/v 辅助，终端自行切换”，不要写“完美 mesh”。
3. **访客 SSID**：`guest_radio0/1` 默认 `disabled=1`；启用后与主网**同一 br-lan（同一 192.168.1.0/24）**，`isolate=1`→`ap_isolate=1` 只隔离**同一 BSS 内客户端互访**（且本轮**未做双客户端实测**）；访客仍可访问主网段设备（LAN/主机），**不是**隔离访客网络；默认密钥与主网相同（change-me-wifi）——建议文档要求用户改密钥；要真正隔离访客需要 router 模式 + 独立子网/VLAN + 防火墙（M3e 未内置）。
4. **路由模式**：`x3-mode router` = lan4 接光猫做 WAN（**双层 NAT**，光猫仍做一层）；WAN 静态 192.168.1.13/gw 192.168.1.1 是固定值，光猫网段不同需在 LuCI/uci 改；**未配置 IPv6 WAN（wan6）**（IPv4 正常）；默认 `wan input=REJECT`（`--wan-admin` 仅调试）；切换后 5 分钟内需在 LAN 侧（或 `--wan-admin` 下从 WAN 侧）执行 `x3-mode confirm`，否则自动回退到切换前备份并重启；**自动回退重启期间（约 110s+5G CAC）设备不可用**。
5. **`x3-mode ap`**（按 F3 修复后）：仅在 router 模式/有待确认状态时执行恢复；AP 模式下需 `--force`；恢复的是**切换前的整份 `/etc/config` 快照**（切换后改过的配置会丢）。
6. **k/v**：`ieee80211k` → `rrm_neighbor_report/rrm_beacon_report`（已生效）；v 必须用 `bss_transition`（按 F2 改）；未配 `neighbor`/`mobility_domain`；`ieee80211r` 未启用。
7. **默认路由**（按 F4 修复后）：AP 模式加 STA 不接管默认路由；router 模式 wwan(metric 10) 优先于 wan(lan4, metric 20)。
8. **不需要重编内核**：组网改动全在 rootfs。

---

## 5. 建议的最小修复补丁（全部为 `m3e-rootfs` 文本改动）

1. `usr/sbin/x3-mode`：`/usr/sbin/wifi reload` ×2 → `/sbin/wifi reload`（F1）。
2. `etc/config/wireless`：`option ieee80211v '1'` ×2 → `option bss_transition '1'`（F2）。
3. `usr/sbin/x3-mode`：`do_router` 备份改无条件 `tar -C / -cf "$BACKUP" etc/config`；`do_ap` 加 AP 模式 `--force` 防护 + case 分支 `ap) shift; do_ap "$@" ;;`（F3）。
4. `usr/sbin/x3-mode`：`do_wwan` 加 `had_sta` 检测 + 删两个 `sta_radio*` + 默认路由策略（AP：`wwan.defaultroute=0`；router：`wwan.metric=10`、`wan.metric=20`）+ `had_sta` 时 `wpad restart` 再 `wifi reload`；`do_wwan_off` 清 `network.wan.metric`（F4）。
5. `usr/sbin/x3-mode`：帮助输出范围修正（F5）；`br-lan` 段 helper（F6）。
6. `lib/netifd/wireless/mac80211.sh`：可选加固守卫（F7）。
7. 文档按 §4 口径写（尤其：中继= NAT/独立子网、guest 非隔离网络、无真 mesh、router=双层 NAT、5G 中继未验证）。

修完后的**必须复核**（设备上，刷 M3e 后）：
- F1：`x3-mode wwan X3 change-me-wifi 2g psk2` 后不手工 reload，10s 内 `iw dev` 见 `phy0-sta0` 且 Connected；`ping 192.168.1.1` 通（上游为 ZTE 的 `X3`）。
- F2：`ubus call hostapd ...` 或 `logread`/hostapd 状态确认 `bss_transition` 生效（至少用 `uci show` 与 schema 校验，不再出现无效键）。
- F3：AP→router（改配置）→confirm→ap→改配置→router→ap，确认回到第二次切换前配置；AP 模式 `x3-mode ap` 不重启。
- F4：2g→5g 切换无残留 STA；AP 模式默认路由仍为 `br-lan`；`wwan-off` 后 `wan.metric` 已清。
- 回归：postcheck 33/33 + 组网项；AP 模式 2.4G/5G 正常、平板可连、吞吐与 M3d 基线一致（±噪声）。

---

## 6. 结论

- **不通过（需先修 F1，强烈建议同批修 F2/F3/F4/F5/F6；F7 可选）**。以上均为 rootfs 文本级修改，不涉及内核/镜像格式/刷写流程；修完后需重打 M3e squashfs + pack + verify，再做第 2 轮审核（重点复核 x3-mode 全流程与文档口径）。
- 已确认可用（无需改）：wpad 双实例 root-in-ujail、wpa_supplicant ubus 链路、STA 关联/wwan/路由、router/ap/confirm 主流程、guest 双 BSS 启动、k（rrm）、isolate→ap_isolate 配置层、备份恢复基本流程、init/rc.d 接线、权限与 squashfs 内容。
