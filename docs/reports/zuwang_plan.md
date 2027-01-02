# 组网（networking features）能力差距分析与 M3e 实施计划

> 工作流：组网（task-8）。只读盘点设备/rootfs（未改设备、未重启/刷写），产物 = 本文件。
> 依据：`m3-work/m3d-rootfs`（= 设备 B 槽 M3d 的 rootfs 源）、`m3-work/openwrt`（fork 源码/构建树）、`x3-owrt/patches-m3/wifi-ap-only/README.md`、`x3-owrt/reports/M3_acceptance.md §14`、`patches-m3d/`。
> **用户新增要求（2026-12-31 15:2x）："和光猫完美 mesh 组网"** —— 见 §2.4（列为 P0，与 STA/路由模式同批进入 M3e）。

## 0. 结论（TL;DR）

1. **今天能用的**：AP-only（2.4G + 5G，160MHz）、AP 桥接（lan4 有线上联光猫）、hostapd 多 BSS（多 SSID 的 hostapd 能力在，只是配置只有 2 个 iface）、LuCI（network/wireless/firewall/dhcp）、nft NAT/masq、DHCP/DNS、IPv6、VLAN-aware bridge 内核能力。
2. **今天不能用的**：STA/中继（wpa_supplicant 未启动）、路由模式（无开关/无 WAN 配置，需手工改 uci 才通——已实测 510–533/581–590Mbps）、访客网络/多 SSID 配置、VLAN 配置、802.11k/v/r 配置、WDS、mesh、与光猫的同 SSID 漫游或无线回程。
3. **关键新发现（修正旧结论）**：旧文档说"fork 的 wpa_supplicant 没有 ubus 对象"——判据（`strings` 无 `ubus_add_object`）是错的。实际上 fork 的 hostapd 包以 `CONFIG_UCODE=y` 编译 **hostapd 与 wpa_supplicant 两者**：`wpa_supplicant` 内嵌 ucode，加载 `/usr/share/hostap/wpa_supplicant.uc`，**该脚本 `ubus.publish("wpa_supplicant", …)`** 创建 `wpa_supplicant` ubus 对象（rootfs 二进制有该字符串、构建树有 `ucode.o`）。M3a 首启 `ubus wait_for wpa_supplicant` 超时更可能因为 **wpa_supplicant 在 ujail 里以 `network` 用户跑，连不上/不能注册 ubus**——与 hostapd 完全相同的病因（hostapd 改成 root-in-ujail 后就好了）。→ **STA/中继大概率"改 init 让 wpa_supplicant 也 root-in-ujail 启动"即可通**，M3e 第一步就是 5 分钟实测确认（§4 Step 0）。
4. **能只改 rootfs/config 完成**：路由模式开关、STA/中继（若 Step 0 通过）、多 SSID/访客、同 SSID 漫游（802.11k/v/r）、WDS、VLAN 示例、IPv6/DDNS/防火墙策略；**不需要重编内核或驱动**（mesh/VLAN/bridge 能力已在，见 §1.4）。最多可选重建 iproute2 的 `bridge`/`ip-full`（非必须）。
5. **M3e 最小集**：① `x3-mode`（AP/Router 一键切换 + 自动回退）；② wpa_supplicant root-in-ujail + 放开 STA，做"无线中继/回程"；③ 与光猫同 SSID + 802.11k/v/r 的"有线回程漫游"；④ 访客 SSID/隔离；⑤ 文档化 VLAN。预计 1 个 rootfs-only 新镜像（M3e），沿用 M3c/M3d 的打包/审核/刷写/回退流程。
6. **最大不确定性**：Step 0（wpa_supplicant ubus 是否真能注册）与光猫侧信息（SSID/密码/加密/信道/是否支持 k/v/r、WAN 上网方式）——前者 5 分钟可测，后者需要用户提供。

---

## 1. 现状盘点（inventory，只读）

### 1.1 无线二进制与 ubus 机制
| 项 | 证据 | 结论 |
|---|---|---|
| `/usr/sbin/hostapd` 1,053,473B | `strings` 含 `ubus_add_object`/`hostapd.global`/`hostapd.bss`/`hostapd.iface`、`/usr/share/hostap/hostapd.uc`；设备上 `ubus list` 有 `hostapd`（postcheck `hostapd ubus object count=1`） | hostapd ubus 正常（root-in-ujail） |
| `/usr/sbin/wpa_supplicant` 1,348,157B | NEEDED `libucode.so.20261009`/`libubus`；`strings` 含 `/usr/share/hostap/wpa_supplicant.uc`、`Error loading ucode: %s`；构建树 `wpa_supplicant/ucode.o`（142,932B）已编、`nm` 有 `wpas_ucode_*`；`hostapd/Makefile:111` `CONFIG_UCODE=y CONFIG_APUP=y` 对 hostapd+wpa 均生效 | **wpa_supplicant 带 ucode 支持**；`wpa_supplicant` ubus 对象由 `/usr/share/hostap/wpa_supplicant.uc:1126 ubus.publish("wpa_supplicant", main_obj)` 创建，不是 C 符号 |
| `/etc/init.d/wpad`（当前） | 仅启动 hostapd（`-s -g /var/run/hostapd/global`，ujail+caps+no_new_privs，**root**）；注释明确"wpa_supplicant not started" | M3 的 AP-only 改动；wpad 无 `wpa_supplicant` 实例 |
| fork 原版 `wpad.init`（`m3-work/openwrt/package/network/services/hostapd/files/wpad.init`） | 启动 hostapd 与 `wpa_supplicant -n -s -g /var/run/wpa_supplicant/global`，都套 ujail 且 **`user network`/`group network`** | 原版就有 wpa_supplicant；M3a 失败根因很可能是 `network` 用户下 ubus 注册失败（hostapd 同病，改 root 即好） |
| `/usr/share/hostap/wpa_supplicant.uc` | `ubus.publish("wpa_supplicant", …)`、`wpa_supplicant.<ifname>` 对象、DPP/WPS/MLD 等；`wpa_supplicant.uc:58 iface_start()` 等 | 只要二进制起来并加载 ucode 成功，对象即在 |
| `/usr/share/ucode/wifi/supplicant.uc:377-379` | `if (!global.ubus.list('wpa_supplicant')) system('ubus wait_for wpa_supplicant'); let ret = global.ubus.call('wpa_supplicant','config_set',…)` | wifi-scripts 等 `wpa_supplicant` 对象（STA 配置时） |
| `/etc/config/wireless` | radio0（2.4G ch9 HE40 noscan CN）+ radio1（5G ch36 HE160 CN）；`default_radio0/1` 均 `mode ap`、`network lan`、`psk2`、`key change-me-wifi`、`macaddr` 设置 | 只有 2 个 AP iface；无 STA/guest/WDS/mesh |
| `/lib/netifd/wireless/mac80211.sh`（rootfs，351 行 ucode 版） | fork `files-ucode/…/mac80211.sh` 的守卫：`if (length(supplicant_data) > 0 && fs.access('/usr/sbin/wpa_supplicant','x')) supplicant.setup(...)`（原版只有 `fs.access`） | AP-only 守卫；**STA 时 `supplicant_data` 非空 → 守卫不拦 STA**；保留即可（无需改回） |
| hostapd/wpa 特性（strings） | hostapd：`IEEE80211R/FT` 19、WNM 9、RRM/neighbor 35、bss 121、WDS 8、SAE 66、OWE 46、WPS 93、HS20 17、MBO 8、HE 67、EHT 9、APUP 11、MLD 17；wpa_supplicant：SAE 89、OWE 54、**mesh 79**、FT 92、WPS 132、P2P 23、HS20 19、DPP 226、MBO 12 | 802.11r/k/v（hostapd）、WPA3/SAE/OWE、WDS、mesh（wpa）、FT 均具备 |
| `/usr/share/ucode/wifi/*.uc` 配置项 | `ap.uc` 支持 `ieee80211r`（含 `mobility_domain`/`ft_over_ds`/`ft_psk_generate_local`/`reassoc_deadline`）、`ieee80211k`→`rrm_neighbor_report/rrm_beacon_report`、`ieee80211v`→`bss_transition/wnm_sleep_mode`、`wds`、`ap_isolate`、`multi_ap`、`beacon_prot`、`airtime_mode`、`owe_*`、`ieee80211w`、`sae_pwe`；`mesh*` 参数在 ucode 中 | UCI 侧可直接配 k/v/r、WDS、隔离、mesh |
| `/usr/share/hostap/*.uc` 由谁启动 | `hostapd.uc`/`wpa_supplicant.uc` 是内嵌 ucode（编译进二进制的脚本，C 里 `*_ucode_init` 加载），不是独立服务 | 无需额外 init |

### 1.2 网络/防火墙/DHCP（首启由 board.d 生成，当前设备态）
- `/etc/board.d/02_network`：`leishen,sr3101fa` → `ucidef_set_interface_lan "lan1 lan2 lan3 lan4"`（**无 WAN 口**，LAN4 是上联口）；无 `wan`。
- 设备当前 `/etc/config/network`（M3c 起）：`br-lan`（lan1–4）、`lan` static 192.168.1.13/24、gateway/dns 192.168.1.1。
- `/etc/config/firewall`：lan zone ACCEPT；wan zone（`wan`/`wan6`，masq 1、mtu_fix 1、input REJECT、forward DROP）**已存在但无 wan 接口**；forwarding lan→wan；`flow_offloading=1`、`flow_offloading_hw=1`（M2 起，nft flowtable 含 `phy0-ap0/phy1-ap0`）；syn_flood。
- `/etc/config/dhcp`：`dhcp lan`；AP 模式板子上 `dhcp.lan.ignore=1`（M3d 在 AP 模式；路由模式需 `ignore=0`）。
- 内核：`VLAN_8021Q=y`、`BRIDGE_VLAN_FILTERING=y`、`BRIDGE=y`、`NET_DSA=y`+`NET_DSA_TAG_MTK=y`（lan1–4 是 mt7530 DSA 用户口）、`IPV6=y`、`NF_TABLES`/`NF_TABLES_INET=y`/`NF_NAT=m`/`NFT_NAT`/`NFT_MASQ=m`/`NFT_FIB*`/`NF_FLOW_TABLE`/`NF_CONNTRACK`；`NF_TABLES_BRIDGE=m`（但 rootfs 无 `nf_tables_bridge` 模块文件 → **nft bridge 家族可能不可用**，VLAN 过滤请用 inet 规则或 `bridge` 行为以内核为准）。
- 用户态：`ip` = **busybox ip**（`/sbin/ip -> ../bin/busybox`，`ip -d`/`link show` 不支持）；无 `bridge`/`vconfig`/`brctl` 命令行（busybox 里看是否有 brctl：rootfs `sbin/brctl` 不存在）；有 `iw`、`nft`、`tc`（M3d 新加）、`netifd`、`dnsmasq`、`odhcpd`、`pppd`（ppp/pppoe 模块）。
- `hostapd` 特性：多 BSS（multi-BSSID，`hostapd.bss` 对象）原生支持；`ap_isolate`/`isolate`、`wds`、`bss_transition`、`rrm` 均可用。

### 1.3 已装包 / LuCI 应用
- 包（`/lib/apk/packages/*.list`）：`hostapd-mbedtls`、`wpa-supplicant-mbedtls`、`hostapd-common`、`iw`、`kmod-cfg80211/mac80211/mt76-core/mt76-connac/mt7915e/mt7916-firmware`、`dnsmasq`、`odhcpd`、`firewall4`、`netifd`、`ppp`/`ppp-mod-pppoe`、`kmod-ppp/pppoe`、`kmod-nft-*`、`kmod-nf-*`、`kmod-fs-ext4`、`block-mount`、`iperf3`、`dropbear`、`uhttpd`、`rpcd`（+`rpcd-mod-iwinfo/luci/rrdns`）、`luci`/`luci-light`/`luci-mod-admin-full`、`luci-mod-network`、`luci-mod-status`、`luci-mod-system`、`luci-app-firewall`、`luci-app-package-manager`、`luci-proto-ipv6`、`luci-proto-ppp`、`luci-i18n-*-zh-cn`、`luci-app-maofan`/`maofan-data`/`maofan-stun`。
- **没有**：`ddns-scripts`、`upnp`、`relayd`、`travelmate`、`batman-adv`、`802.11s` 包（但 wpa/mac80211 有 mesh 能力）、`hostapd` 的 WPA-EAP 企业认证配置（hostapd-full 二进制在，但缺 `hostapd` 的 802.1X 配置/证书流程，不建议）；无 `ip-full`/`bridge` 用户态工具。
- LuCI 页面：`luci-mod-network` 含 `interfaces/wireless/switch-vlan/dhcp/dns/routes/diagnostics`；`luci-app-firewall`；`luci-mod-system/status`；`luci-app-maofan`（仪表盘）。
- rootfs 余量：M3d squashfs 6,067,826B ≤ 0x6fff34（余 **1,273,026B**）；新增文本/脚本（几 KB）不影响容量。

### 1.4 能力矩阵（功能 / 现状 / 实现方式 / 风险）
| 能力 | 现状 | 实现方式（M3e） | 仅 rootfs/config？ | 风险/备注 |
|---|---|---|---|---|
| AP 桥接（现有） | ✅ 正常（2.4G/5G 160MHz） | 保持 | — | 回归基线 |
| 路由模式（lan4=WAN + NAT + DHCP） | ⚠️ 需手工 uci（已在 M3c 实测：下行 510–533 / 上行 581–590Mbps，`flow_offloading_hw` 开关无差） | `x3-mode router|ap` 脚本（改 network/dhcp/firewall；备份+自动回退） | ✅ | 切换会断网重连；需光猫侧 WAN 方式（DHCP/PPPoE/静态）；AP 模式默认保留 |
| 无线中继 / 回程（STA+AP repeater） | ❌ wpa_supplicant 未启动 | `wpad` init 加回 wpa_supplicant（root-in-ujail）；STA iface + `wwan` 网络 + wan zone；AP 同信道 | ✅（若 Step 0 通过） | 同射频 STA+AP 吞吐≈减半；STA 信道跟随光猫（160MHz/DFS 需匹配）；先测后定 |
| 多 SSID / 访客网络 | ⚠️ 能力有、配置无 | 新增 wifi-iface（guest SSID，`isolate 1`，`network guest`）+ `guest` network + dhcp + firewall guest zone（只放行 DHCP/DNS→lan 或 只上网） | ✅ | 多 BSSID 需各自 `macaddr` 或由 hostapd 分配；2.4G/5G 各 1 个 guest 即可 |
| 与光猫"完美 mesh"（同 SSID 漫游） | ❌ 未配置 | 同 SSID/同 PSK（与光猫一致）+ X3 开 `ieee80211k=1` `ieee80211v=1` `ieee80211r=1`+`mobility_domain`（光猫支持 r 时填同一 MD）+ 不同信道错开；`x3-mode`/文档给配置片段 | ✅ | 需用户提供光猫 WiFi 参数；光猫若只支持 k/v 则 X3 开 k/v（r 可选）；同 SSID 时两 AP 不同信道 |
| 无线回程"mesh"（STA 连光猫 + 同 SSID AP） | ❌ 需 STA | 同 STA 方案；AP SSID 与光猫相同或独立 | ✅（依赖 Step 0） | 半双工/信道限制；与有线回程比性能差 |
| 真 mesh 协议（802.11s / EasyMesh） | ❌ 与 ZTE 光猫不互通 | 仅可做 X3 之间 802.11s 实验（wpa `-vmesh`、mac80211 有 mesh 符号）；ZTE 光猫的 mesh 是厂商私有/EasyMesh 控制器，OpenWrt 侧无 EasyMesh agent，**不兼容** | 实验性 | 不列入 M3e 必做；文档说明"不可行/替代方案" |
| 802.11k/v/r | ⚠️ 二进制/ucode 均支持，未配 | UCI 选项（`ieee80211k/v/r`、`mobility_domain`、`ft_over_ds`、`ft_psk_generate_local`） | ✅ | 需同 SSID 才有意义；r 需同 MD |
| WDS（4-addr） | ⚠️ 支持未配 | `option wds '1'`（AP iface）或 WDS STA；`iw` 可验证 4addr | ✅ | 与 offload/加密组合需实测；非主流 |
| VLAN / bridge-vlan | ⚠️ 内核支持，未配 | `config bridge-vlan`（`option vlan_filtering 1`）或 `config device` VLAN 设备 + `bridge-vlan`（netifd 原生支持，不需要 `bridge` 命令）；示例：lan2 承载 guest VLAN | ✅ | DSA 下 `bridge-vlan` 由 netifd 写入内核；`nft bridge` 家族缺模块（in-kernel `nf_tables_bridge` 未在 rootfs）→ 用 inet 表或 bridge 层不做 nft 过滤 |
| IPv6 / DHCPv6/RA | ✅（AP 模式 lan `ip6assign 60`；odhcpd 在） | router 模式加 `wan6`（dhcpv6 或 PPPoE）即可 | ✅ | 光猫侧 IPv6 前缀委派情况未知 |
| NTP / DNS | ✅（ntpd、dnsmasq 已有；`dhcp.lan.dns`/wan dns） | router 模式 WAN 给 dns；NTP 用 pool 或光猫 | ✅ | — |
| DDNS / UPnP / SQM / QoS | ❌ | 不列入 M3e（保持精简；用户明确要"完美组网"但未提这些；可按需追加） | 可选 | 需 apk 包（无联网源风险） |
| 访客隔离/AP 隔离/band steering | ⚠️ hostapd 支持 | `option isolate '1'`、`ap_isolate`；band steering 是驱动/固件能力，不支持则跳过 | ✅ | — |

---

## 2. 目标功能集与逐项方案

### 2.1 P0-1 路由模式（lan4=WAN，NAT+DHCP）
- **现状**：无 WAN/无开关；`board.d` 把 lan1–4 全放进 `br-lan`；手工切过（M3c 测试）：lan4=WAN static 192.168.1.13/24 gw 192.168.1.1、br-lan 192.168.2.1/24 + dhcp ignore=0 + `firewall wan input ACCEPT`（仅为测试期 SSH）。实测 routed：下行 510–533Mbps / 上行 581–590Mbps（iperf3，平板；`flow_offloading_hw` 1/0 无差）；上行 581–590。
- **方案**：新增 `/usr/sbin/x3-mode`（POSIX sh，~120 行）：
  - `x3-mode status`：打印当前模式（看 `network.lan.ipaddr` 是否 192.168.2.1 / 有无 `network.wan`）。
  - `x3-mode router`：备份 `/etc/config` → 改 `network`（`@device[0].ports=lan1 lan2 lan3`；`lan.ipaddr=192.168.2.1`、删 gateway/dns；新增 `wan=interface device=lan4 proto=static|dhcp`（默认 static 192.168.1.13/24 gw 192.168.1.1 dns 192.168.1.1；`x3-mode router dhcp` 可切 dhcp）；`dhcp.lan.ignore=0`）→ 可选 `firewall.@zone[1].input=ACCEPT`（**默认不开**，管理从 LAN/WiFi；本地调试可 `x3-mode router debug-wan`）→ 写 watchdog（120s 内未确认则恢复 AP）→ `reboot`。
  - `x3-mode ap`：恢复 `network`（br-lan lan1–4、lan 192.168.1.13、gw/dns 192.168.1.1、删 wan、`dhcp.lan.ignore=1`）→ reboot；`x3-mode confirm` 取消 watchdog。
  - 备份/恢复用 `/root/x3-mode-backup.tar`（tar etc/config；同 M3c 验证过的做法）。
  - **注意**：AP 模式默认保持（M3e 默认仍 AP，避免破坏现有部署）；router 模式是可选切换。
- **验证**：① `x3-mode router` 后：平板/手机拿 192.168.2.x（DHCP）、网关 ping 通 192.168.1.1、DNS 解析、iperf3 经 NAT（记录下行/上行 + `nft list flowtables`/`ppe/flows`）；② 重启后仍 router（持久）；③ `x3-mode ap` 回 AP：2.4G/5G 恢复、168.1.13 SSH/Web、DHCP 下线；④ watchdog：router 后不确认自动回 AP；⑤ postcheck 只对 AP 模式跑（router 模式用新增的 `postcheck --mode router` 或手工检查项）。
- **风险**：切模式重启（~110s，5G CAC）；双 NAT（ipv4 互联网可用但光猫侧端口映射不透明）；`firewall wan input ACCEPT` 不要默认开；光猫 LAN 若为 192.168.2.x 与 br-lan 冲突 → 脚本允许改 `lan.ipaddr`。

### 2.2 P0-2 STA/中继（eSTA+AP repeater）——依赖 Step 0 验证
- **前置验证（Step 0，5–10 分钟，设备只读原则下的例外最小操作？→ 见 §5 说明）**：在设备上手工起一次 wpa_supplicant（root，非 ujail 或 root-in-ujail）：
  `mkdir -p /var/run/wpa_supplicant && /usr/sbin/wpa_supplicant -n -s -g /var/run/wpa_supplicant/global -B`（或 `-d` 前台看日志）；然后 `ubus list | grep wpa_supplicant`。
  - 若出现 `wpa_supplicant` → 结论：只需 init 调整；按下面做。
  - 若失败：看 `logread`/stderr（`Error loading ucode`/ubus connect/权限）→ 记录；备选：不启动常驻 wpa_supplicant，改为只在 STA 配置存在时由 `wpa_supplicant.uc` 触发（`supplicant.start` 走 `wpa_supplicant` ubus，仍需该对象）→ 若 ucode 加载失败属 fork 构建缺陷，需重建 wpa_supplicant（见 §3）。
- **方案（rootfs 配置层）**：
  1. `/etc/init.d/wpad`：恢复第二个 procd 实例 `wpa_supplicant`（同 fork 原版 `-n -s -g /var/run/wpa_supplicant/global`），**但用 root-in-ujail（与 hostapd 相同：caps wpad.json + no_new_privs，不设 user/group network）**；`/var/run/wpa_supplicant` root:root；仅当配置中确实存在 `mode sta`/`mesh` 的 wifi-iface 才启动（`grep -q "mode 'sta'" /etc/config/wireless`），否则保持 AP-only 现状（省内存/CPU，少一个常驻进程）→ 可用 `uci -q get wireless.@wifi-iface[N].mode` 循环判断；简单做法：检测文件里 `mode 'sta'` 或 `mode 'mesh'` 字符串存在才启动。
  2. `mac80211.sh`：**保留现有守卫**（`length(supplicant_data) > 0` 守卫不拦 STA；STA 时 wpa_supplicant 已起、ubus 对象在，`supplicant.setup` 通过）。无需改回 fork 原版（原版 AP-only 时会 `ubus wait_for` 卡 30s）。**但**若 Step 0 实测发现 ucode/ubus 仍不行，则退路是：把 guard 改成"仅在 STA 且 wpa_supplicant 对象在时 setup；否则报错提示"，避免卡死。
  3. 配置模板（`/etc/config/wireless` 追加，默认 disabled）：
     ```
     config wifi-iface 'sta_radio1'
         option device 'radio1'
         option network 'wwan'
         option mode 'sta'
         option ssid '<光猫5G SSID>'
         option encryption 'psk2'      # 或 sae-mixed / psk2+sae，按光猫
         option key '<光猫密码>'
         option disabled '1'
     ```
     + `network` 加 `wwan`（`proto dhcp`，或 `relay`/`lan` 桥接思路见下）。
  4. 中继拓扑二选一（写在 `x3-mode repeater` 脚本/文档里）：
     - **纯中继（NAT）**：STA=`wwan`(dhcp) → 把 `wwan` 放进 `wan` zone（或新建 `wwan` zone，masq）；LAN AP 网段 192.168.2.1（`x3-mode router` 同款），手机连 X3 SSID 后由 X3 NAT 到光猫；最稳，代价是双 NAT。
     - **桥接式中继（同一子网）**：X3 AP 的 `network lan` 与 `wwan` 用 `relayd`/桥接（rootfs 无 relayd → 需加包/自写 nft/ip 转发，不推荐在 M3e 做）；或 `STA` 直接 `network lan` 不可（OpenWrt 不允许 STA 与 AP 同 bridge，除非 4-addr）。→ **M3e 采用"纯中继 NAT"**（简单、可靠、与 `x3-mode router` 共用 NAT 配置）。
  5. 信道：AP 与 STA 同射频同信道（hostapd `channel` 需与 STA 信道一致；OpenWrt 的 wifi-scripts 在 AP+STA 时要求 AP 不设 auto；建议 `radio1.channel` 固定为光猫 5G 信道（先 `iw dev <sta> info` 或文档说明），或让 STA 占 radio1、AP 只用 radio0（2.4G）以避免同信道协调——两种都给文档/脚本选项）。
- **验证**：`wifi reconf` 后 `iw dev` 出现 `phy1-sta0` 关联 `wpa_state=COMPLETED`、`ip addr wwan` 得光猫网段地址、ping 光猫/外网；手机连 X3 AP → `iperf3` 经中继；`ubus list | grep wpa_supplicant`；重启持久；回退 `disabled='1'` + reboot 回 AP-only。
- **风险**：同射频 AP+STA 吞吐≈减半（2.4G 更明显）；5G 160MHz 若光猫为 80MHz 或不同信道 → STA 必须匹配光猫（AP 跟随/固定）；DFS CAC 与 STA 扫描；`ujail` 权限（root-in-ujail 已在 hostapd 验证可行）；wpa_supplicant ucode 加载失败风险（Step 0 排查）。

### 2.3 P0-3 多 SSID / 访客网络
- **方案（仅配置，M3e 直接写入 `/etc/config/wireless` + network/dhcp/firewall）**：
  - 主 SSID 保持 `X3`/`X3_5G`（现有）。
  - 访客（默认 **启用**或 `disabled='1'` 由产品定；建议 M3e 默认 enabled，便于验收）：
    ```
    config wifi-iface 'guest_radio0'
        option device 'radio0'
        option network 'guest'
        option mode 'ap'
        option ssid 'X3-Guest'
        option encryption 'psk2'
        option key 'change-me-wifi'          # 或单独口令
        option isolate '1'
        option disabled '1'            # M3e 默认 0
    config wifi-iface 'guest_radio1'
        option device 'radio1'
        option network 'guest'
        option mode 'ap'
        option ssid 'X3_5G-Guest'
        option encryption 'psk2'
        option key 'change-me-wifi'
        option isolate '1'
        option disabled '1'
    ```
  - `network`：`config interface 'guest'` → `option device 'br-lan'` 还是独立网桥？**推荐独立网桥** `br-guest`（`device` 类型 bridge，ports 为空即可？）——更简单：guest SSID 直接 `option network 'lan'` 且用 firewall `isolate`；但"访客只上网、不能访问内网"需要独立 zone：`guest` network 用 `proto static ipaddr 192.168.3.1/24` 并 `option device 'br-guest'`（bridge）或直接 `option device '@guest'`？OpenWrt 里 wifi iface 的 network 名必须是 network 接口；可以新建 `config device name 'br-guest' type 'bridge'`（无物理口）+ `config interface 'guest' device 'br-guest' proto static ipaddr 192.168.3.1/24`；`dhcp` 加 `config dhcp 'guest'`（start 100 limit 100 leasetime 2h）；firewall：`config zone name 'guest' network 'guest' input REJECT output ACCEPT forward REJECT` + `config forwarding src 'guest' dest 'wan'`（AP 模式无 wan，则 guest 走 `lan` 出光猫：需 `firewall.@forwarding` guest→lan，但 guest→lan 是"上网"（光猫是网关）——AP 模式下 guest 与 lan 同为 192.168.1.x 会与光猫同网段冲突！）。
  - **AP 模式下访客网络的关键点**：AP 桥接模式里，X3 的所有网络都在 192.168.1.0/24（由光猫 DHCP 分配）；访客隔离若不建独立子网，就只能靠 hostapd `isolate`（客户端之间隔离）而无法阻止访客访问内网（因为都在同一 L2）。要真正隔离访客：在 AP 模式下给 guest 用独立 bridge + X3 做 NAT（即 guest 走 X3 的 DHCP/NAT → 光猫），或 router 模式下 guest 独立子网 → NAT 到 WAN。**M3e 最小实现**：guest 用 `x3-mode` 的 LAN 独立子网 NAT（例如 guest network 用 X3 自带 DHCP + masq 到 lan，类似 router 模式但仅针对 guest；需要 firewall zone guest→lan masq + dnsmasq for guest）。复杂度中等；**可先做"AP 模式 + isolate 1 + 独立 guest 子网 NAT"**，文档写清。若不做独立子网，至少 `isolate 1`（客户端互访隔离）+ 说明局限。
  - 简化替代（若要省事）：guest SSID 只做 `isolate 1` + 独立 PSK + 限速（`airtime_mode`/`tc`）不隔离内网 → 标注为"仅客户端隔离"；完整隔离放 router 模式。
- **验证**：`iw dev` 显示 4 个 AP（2 主 + 2 guest，各自 BSSID）；`hostapd` `bss` 对象；手机连 guest 拿 192.168.3.x（若做独立子网）；`ping` 主网段设备不通（若隔离）；`iperf3` 正常。

### 2.4 P0-4 "和光猫完美 mesh 组网"（用户新增要求）
> 用户原话："和光猫完美 mesh 组网"。落地为**可验证的两种方案 + 一个诚实说明**：

**方案 A（推荐，最稳、性能最好）：有线回程 + 同 SSID 无缝漫游（"有线 Mesh / AP 漫游"）**
- 现状：X3 已用 lan4 有线接光猫（AP 桥接），天然是有线回程；要做的是**同 SSID/同密码/同加密 + 802.11k/v（+r）+ 信道错开**，让手机在光猫 WiFi 与 X3 WiFi 之间自动切换（"完美 mesh"的体验）。
- 需要从光猫侧拿到：5G/2.4G 的 **SSID、密码、加密方式（WPA2/WPA3/混合）、信道/频宽、是否开 802.11k/v/r（及 r 的 mobility domain）**；以及光猫型号（ZTE G7615 等）。
- X3 侧改动（仅配置）：
  - 把 X3 的 `X3`/`X3_5G` 改成与光猫**相同 SSID 与密码/加密**（或反过来把光猫改成 X3 的 SSID：`X3`/`X3_5G`/change-me-wifi，若用户愿意，**最省事**——平板/手机已存 X3 的 SSID 与密码；光猫改名/改密码只改一次）。
  - X3 的 2.4G 与光猫 2.4G 用**不同信道**（如光猫 ch6、X3 ch9/11 1/6/11 中错开）；5G 避开同频（160MHz 占 ch36–64 时，光猫 5G 若也在 36–64 → 冲突；建议 X3 5G 用 ch149/80MHz 或光猫换到 149–161，或 X3 降 80MHz；具体按光猫实际信道定）。**注意**：X3 160MHz ch36 覆盖 36–64，与光猫 5G 若在 ch36–48 会重叠；要"完美"，需直读光猫 5G 信道后定 X3 信道/频宽（可接受 X3 用 80MHz 换兼容/隔离；或光猫用 149 以上 + X3 用 36–64 160MHz）。
  - X3 hostapd 开：`ieee80211k '1'`、`ieee80211v '1'`（`bss_transition=1`）、`ieee80211r '1'` + `mobility_domain`（若光猫支持 802.11r，X3 用**与光猫相同的 mobility_domain**；光猫键值不可知/不支持则 X3 只开 k/v，r 关闭或独立 MD 不影响漫游——只是不是 FT 快速切换）；`ft_over_ds '1'`、`ft_psk_generate_local '1'`（X3 单侧启用 FT 对不支持 FT 的客户端无害）。
  - 同一 SSID 下两 AP 使用不同 BSSID（天然不同 MAC）；光猫通常不支持 802.11r 同 MD 配置 → 以 k/v 为主。
  - 可选：`option ieee80211d '1'`、`option ieee80211h '1'`（若 5G 160MHz DFS）。
- 验证：手机在 X3 与光猫覆盖交界处走动：同 SSID 下自动切换（ping 不中断/短暂丢包 1–2 个；`iw dev` 看客户端关联点变化；X3 `hostapd` 日志显示连/断）；`iw dev phy1-ap0 station dump` 可见；2.4G/5G 各自漫游；160MHz 与光猫信道无重叠；椅子测试（可选）：手机离光猫远时连 X3、离 X3 远时连光猫。
- 风险：同 SSID 时若两 AP 安全参数不一致 → 客户端切换失败（必须完全同 SSID/PSK/加密/WPA 版本）；光猫若用 WPA3 而 X3 用 psk2 → 不匹配；信道/频宽冲突；光猫的 DHCP 与 X3 的 DHCP 不能同时开（AP 模式 X3 的 dnsmasq 必须 `ignore=1`，现状已是）。

**方案 B（无线回程"Mesh"）：X3 无线中继光猫**
- X3 STA 连光猫 WiFi（`wwan`），本地 AP（可与光猫同 SSID 或不同），NAT 或桥接（M3e 用 NAT：见 §2.2）。依赖 §2.2 Step 0 的 STA 可行性。
- 验证：X3 无线搬离网线后（或拔 lan4）仍能上外网：`wwan` 拿光猫 IP、ping 光猫/外网、手机连 X3 SSID 测速；吞吐预期比有线回程低（同射频半双工 + 可能 2.4G/5G 同信道）。
- 限制：X3 的 5G 160MHz 与光猫 5G 必须同信道才能 STA；若光猫 5G 是 80MHz 或不同信道 → X3 的 AP 也必须跟随（或 STA 用 2.4G、AP 用 5G 等组合，需 §2.2 的"双频分工"选项）。

**方案 C（真 mesh 协议）：不可行，需说明**
- 光猫是 ZTE 的私有/EasyMesh 控制器（厂商 mesh 常见为私有或 EasyMesh）；OpenWrt 侧：无 EasyMesh agent 包（rootfs 无 easymesh/`prplmesh`）、无 mesh 控制协议；802.11s 只适用双方都跑 802.11s 的场景（光猫不支持）。→ **"和光猫 mesh"在技术上 = 方案 A（有线回程同 SSID 漫游）或方案 B（无线中继）**，无法做协议级 mesh；文档要向用户解释清楚，避免"买了 mesh 路由"预期落空。
- 备用：若用户要"光猫 + 多台 X3"的 mesh，可在多台 X3 间做 802.11s（wpa_supplicant mesh 能力在），但 ZTE 光猫仍只能在有线下作为主路由，或做 AP 漫游；不列入 M3e。

### 2.5 P1 项
- **802.11k/v/r**（同 SSID 漫游必需）：UCI 选项见 §2.4；`ap.uc` 已支持；验证 `hostapd` ctrl `GET_CONFIG`/日志确认 `rrm_neighbor_report/rrm_beacon_report/bss_transition/mobility_domain` 生效；`iw dev ...` + 客户端（Android `cmd wifi status` / iOS）看是否收到 neighbor report（可选：`iw dev` + `hostapd_cli` 无；用 `iw` 或抓包）。
- **VLAN / bridge-vlan**：给"guest 走 VLAN 到光猫"或"有线口隔离"用；示例：
  ```
  config device 'br_lan'
      option name 'br-lan'
      option type 'bridge'
      option vlan_filtering '1'
      list ports 'lan1'
      list ports 'lan2'
      list ports 'lan3'
      list ports 'lan4'
  config bridge-vlan
      option device 'br-lan'
      option vlan '1'
      list ports 'lan1:u*'
      list ports 'lan2:u*'
      list ports 'lan3:u*'
      list ports 'lan4:u*'
  config interface 'lan'
      option device 'br-lan.1'
      option proto 'static'
      option ipaddr '192.168.1.13'
      option netmask '255.255.255.0'
  ```
  另一示例：lan2 tagged VLAN 2 → `br-lan.2` 给 guest；或 `config device name lan2.2 type 8021q ifname lan2 vid 2`。验证：`ip -d link show`（busybox 不支持 `-d`；用 `cat /proc/net/vlan`? 或 `bridge vlan show` 需 bridge 工具 → 缺；可用 `cat /sys/class/net/br-lan/bridge/vlan_filtering`? 或 `nft`/`ip` 不可 → 用 netifd 日志 + 数据面：带 VLAN tag 的客户端在 lan2 得到 VLAN 2 子网才发现）。**工具缺口**：rootfs 无 `bridge`/`ip-full`（busybox ip 简版：不支持 `ip -d link`/`ip link add type vlan`？netifd 会处理 `config device type 8021q`，不需要 CLI 工具；验证可借助 `ip`（busybox 支持 `ip link`? 有限）或用 `/sys/class/net/` 目录、`cat /proc/net/vlan/config`（8021q 模块在时）、`nft list ruleset`。
  如需 `bridge vlan show`：可从 `m3-work/openwrt`（已有 iproute2 6.1.0 构建树/源码，本会话为 tc 编过）再编 `bridge`/`ip` 放进 rootfs（可选，不必须）。
- **WDS**：`option wds '1'`（AP iface）；对端同样 WDS；`iw dev`/`iw station dump` 看 4addr；风险：MT7916 + WED/offload 下 WDS 未测，需实测。
- **IPv6（router 模式）**：`wan6`（dhcpv6）或 PPPoE；`lan` 已有 `ip6assign 60`；odhcpd 已装。验证：`ip -6 addr`、`ping -6`、`/proc/net/if_inet6`、ra 日志。
- **DDNS/NTP/防火墙默认**：NTP 用 `pool.ntp.org`（已有 ntpd）；DDNS 不在 M3e（可选加 `ddns-scripts` 包——需 apk 源，无）；防火墙默认：WAN input REJECT（router 模式），lan 全部 ACCEPT，guest 隔离（见 §2.3）。

### 2.6 P2 项
- **802.11s 实验**：`mode mesh`（wpa_supplicant `-vmesh` 支持；mac80211 有 mesh 符号）；仅 X3↔X3，与光猫不互通；不列入 M3e；可写一个"实验/不保证"的 README。
- **企业认证（WPA-EAP）**：hostapd-full 二进制在，但无 802.1X 配置/证书/`hostapd` EAP 支持验证；不列入。
- **LuCI 增加"组网"页**：LuCI `luci-mod-network` 已能编辑 wireless/interface/firewall；`x3-mode`、guest 模板、STA 模板可写成 `/etc/uci-defaults` 或路由页说明；MaoFan 首页已可用。M3e 不加新 LuCI app（省容量/风险）。

---

## 3. 变更分类（仅 rootfs/config vs 需重建）

**仅 rootfs/config（M3e 可直接做）**
- `/etc/init.d/wpad`（加回 wpa_supplicant，root-in-ujail，按 STA 配置条件启动）。
- `/etc/config/wireless`（guest iface、WDS 注释、STA 模板 disabled、k/v/r 选项、信道错开）。
- `/etc/config/network`（保持首启生成；`x3-mode` 运行时改；guest 网络若选独立子网）。
- `/etc/config/firewall` / `/etc/config/dhcp`（guest zone/network/dhcp；router 模式由 `x3-mode` 改）。
- `/usr/sbin/x3-mode`（新脚本）、`/etc/uci-defaults/`（可选默认值）。
- 文档（`out/说明.txt`、README、组网页）。
- 以上都不需要重编内核/驱动/二进制；rootfs 余量 1.27MB，足够。

**需要重建（本 M3e 不需要，除非 Step 0 失败）**
- 若 Step 0 证明 wpa_supplicant 的 ucode/ubus 在 root-in-ujail 下仍不通：需在 `m3-work/openwrt` 重建 `wpa-supplicant-mbedtls`（`make package/network/services/hostapd/compile`；注意 hostapd 包是 hostapd+wpa 两包；`dl` 缓存 `/tmp/x3-dl-cache` 已丢，源码在 `build_dir/.../hostapd-*/` 与 `package/.../src`，可离线重编；产物 `wpa_supplicant` 替换 rootfs）。—— 本轮先走 root-in-ujail 路线；备选才重建。
- 若需 `bridge`/`ip-full` 用户态工具：可用本会话的 iproute2 6.1.0 源码交叉编译（或从 `m3-work/openwrt` 的 iproute2 包），可选。
- 内核：无需重建（VLAN/BRIDGE_VLAN_FILTERING/MAC80211 mesh 均已在；`nf_tables_bridge` 缺模块但非必需）。

**M3e 打包流程（沿用，已验证）**：`m3d-rootfs` → `m3e-rootfs`（→ `m3e/`）→ `mksquashfs4`（SOURCE_DATE_EPOCH、-comp xz、block 256k、`-p '/dev d 755 0 0' -p '/dev/console c 600 0 0 5 1'`）→ `x3_image_pack.py pack`（新 `KernelB` 可复用 M3d 内核 Image `31bd3ec6…`/dtb `6640028f…`，只改 rootfs）→ `x3_verify_out.py` → 审核 → rollback→stock→flash→postcheck 33/33（M3e 可加组网项）→ 二次重启 → 实测 → 归档。

---

## 4. M3e 实施顺序（ordered plan，最小集）

**Step 0（先决验证，不改镜像，约 10 分钟；需设备操作，属"只读盘点"例外——由 lead 决定是否现在做）**
- 在 M3d 设备（AP 模式）上：
  1. `mkdir -p /var/run/wpa_supplicant; chmod 700 /var/run/wpa_supplicant`
  2. `/usr/sbin/wpa_supplicant -n -s -g /var/run/wpa_supplicant/global -B`（root，先不套 ujail）
  3. `sleep 1; ps | grep wpa_supplicant; ubus list | grep -i wpa_supplicant; logread | tail`
  - 期望：`ubus list` 出现 `wpa_supplicant`（+ `wpa_supplicant.<ifname>` 可能空）。
  - 若 OK：再试 `ujail` root 方式（同 hostapd 的 caps）确认；记录 `wpa_supplicant.uc` 是否报错。
  - 若失败：记录 `logread`/stderr（如 `Error loading ucode`、`Failed to connect to ubus`）→ 决定是否重建 wpa_supplicant（§3）。
- 同时做：`ubus list | grep hostapd` 确认现网 hostapd 对象（已知 OK）；记录 `wpa_supplicant -v` 版本/features（`-v` 会打印 features，含 mesh 等）。

**Step 1（P0-1）**：`x3-mode` 脚本 + AP/Router 切换（先设备临时验证，再入 M3e rootfs）；验证清单见 §2.1。
**Step 2（P0-2/P0-4B）**：`wpad` init 加 wpa_supplicant（root-in-ujail；按 STA 配置条件启动）；`/etc/config/wireless` STA 模板；`x3-mode repeater`（可选）或文档化 uci；实测 STA 关联光猫（需用户给光猫 WiFi SSID/密码/信道）→ 中继测速；失败则回退 AP-only。
**Step 3（P0-4A，用户核心）**：与光猫同 SSID 漫游：需要用户提供光猫 WiFi 参数；X3 侧改 SSID/PSK/加密 + 信道错开 + `ieee80211k/v(/r)`；实测手机漫游。**这一步不需要新镜像也能先做（uci + wifi reload 即可）；M3e 可把 k/v/r 选项写进默认 wireless 配置（或 uci-defaults）**。
**Step 4（P0-3）**：guest SSID + 隔离（先 isolate+PSK；如做独立子网 NAT 则加 guest network/dhcp/firewall）。
**Step 5（P1）**：VLAN 文档/示例、WDS、IPv6（router 模式）、`x3-mode` 文档；可选 `bridge`/`ip-full` 工具。
**Step 6**：postcheck 增项（wpad 运行态、wpa_supplicant ubus 对象（仅 STA 配置时）、guest SSID/BSSID 数量、`x3-mode status`、k/v/r 选项、802.11k 日志）→ 审核（image/flash/net 三审，沿用 2 轮）→ 刷入 → 实测 → 文档/归档。

**M3e 最小交付（若时间紧）**：Step 1（x3-mode）+ Step 2（STA 能力，若 Step 0 通）+ Step 3（同 SSID k/v/r 配置/文档，需用户信息）+ Step 4（guest SSID/isolation）。VLAN/WDS/mesh 放文档/可选。

---

## 5. 风险、约束与回退
- **默认行为不变**：M3e 仍默认 AP 模式（`X3`/`X3_5G`，change-me-wifi），`x3-mode router`/STA/guest 均需显式启用；`x3-mode router` 带 120s 自动回退（与 M3c 测试同款 watchdog，已验证有效）。
- **不碰设备写 flash**：不重建/不刷机在本计划阶段；M3e 刷写沿用 `rollback→stock→flash→postcheck 33/33→二次重启`，备份 `out-m3d-20261231/`（新目录）与 A 槽 stock 不动。
- **STA 风险**：同射频 AP+STA 吞吐减半；5G 160MHz 需与光猫同信道；DFS CAC；wpa_supplicant ucode/ujail 权限（Step 0 验证）；若失败保持 AP-only（现网不受影响）。
- **同 SSID 漫游风险**：两 AP 安全参数不一致 → 客户端切换失败；光猫不支持 802.11r → 只能 k/v（体验仍可）；信道冲突（160MHz 与光猫 5G 重叠 → 需错开/降频宽）。
- **访客隔离**：AP 模式下所有网段都在光猫 192.168.1.0/24，不做独立子网 NAT 就无法阻止访客访问内网（只有 `isolate` 客户端互访隔离）；文档写明，完整隔离用独立子网 NAT 或 router 模式。
- **工具/容量**：rootfs 余 1.27MB；新增文件 <50KB；无内核改动。`ip` 为 busybox 简版，VLAN 验证受限（可加 iproute2-bridge 可选）。
- **光猫侧**：用户要提供 WiFi 参数与 WAN 方式；本计划不含对光猫的任何改动（只读其 WiFi 配置信息）。
- **回退**：`x3-mode ap` / `uci set wireless...disabled=1` / 重刷 M3d（`out/`）或 M3c（`out-m3c-20261231/`）；A 槽 `rollback`。

## 6. 需要用户/lead 提供或确认
1. **光猫 WiFi**：SSID、密码、加密方式（WPA2/WPA3/混合）、2.4G/5G 信道与频宽、是否支持 802.11k/v/r、光猫型号（ZTE G7615?）、光猫 LAN 网段（是否 192.168.1.0/24）、光猫 DHCP 范围（AP 模式下 X3 的 dnsmasq 需关闭）。
2. **是否同意**把 X3 的 SSID/密码改成与光猫一致（或把光猫改成 X3 的 `X3`/`X3_5G`/change-me-wifi）；5G 若冲突，是否接受 X3 用 80MHz 或改信道。
3. **路由模式**：光猫上联方式是 DHCP/PPPoE/静态？是否要 router 模式（放弃 AP 同网段）？router 模式预期下行 ~510–533 / 上行 ~581–590（M3c 实测）——仍是同样的 WiFi 上限，不因路由模式变快。
4. **是否要立即做 Step 0 设备验证**（需要跑 wpa_supplicant 一次，属运行时操作；其余盘点只读）。

## 7. 附录：关键文件与证据索引
- `m3-work/m3d-rootfs/etc/init.d/wpad`（现：仅 hostapd root-in-ujail）
- `m3-work/openwrt/package/network/services/hostapd/files/wpad.init`（fork 原版：hostapd + wpa_supplicant，`user network`）
- `m3-work/openwrt/package/network/services/hostapd/Makefile:111`（`CONFIG_UCODE=y CONFIG_APUP=y`）、`:100-101`（CORE_DEPENDS ucode-mod-*）、`:608`（LDFLAGS libubus/libucode…）
- `m3-work/m3d-rootfs/usr/share/hostap/wpa_supplicant.uc:1126`（`ubus.publish("wpa_supplicant", main_obj)`）、`:1328`（`wpa_supplicant.<ifname>`）
- `m3-work/m3d-rootfs/usr/share/ucode/wifi/supplicant.uc:377-379`（`ubus wait_for wpa_supplicant`）
- `m3-work/m3d-rootfs/usr/share/ucode/wifi/ap.uc:78-79,412-417,554-579`（k/v/r/FT 支持）
- `m3-work/m3d-rootfs/lib/netifd/wireless/mac80211.sh`（`length(supplicant_data) > 0` 守卫，见 diff：`files-ucode/.../mac80211.sh` 基础上仅此 1 行）
- `m3-work/m3d-rootfs/etc/config/wireless`、`/etc/config/firewall`、`/etc/board.d/02_network`（leishen→lan1..4）
- `x3-owrt/patches-m3/wifi-ap-only/README.md`（M3a 失败/修复记录——注意其中"wpa_supplicant 无 ubus"的判据需按本报告 §1.1 修正）
- `x3-owrt/reports/M3_acceptance.md §14`、`reports/benchmark.md §8/§9`（AP/router 实测）、`reports/flash_exec_log.md §9/§10`
- 内核 config：`m3-work/openwrt/build_dir/.../linux-*/.config`：`CONFIG_VLAN_8021Q=y`、`CONFIG_BRIDGE_VLAN_FILTERING=y`、`CONFIG_BRIDGE=y`、`CONFIG_NET_DSA=y`、`CONFIG_NF_TABLES_INET=y`、`CONFIG_NFT_MASQ=m`、`CONFIG_NF_NAT=m`、`CONFIG_NF_TABLES_BRIDGE=m`；`mac80211.ko` 含 mesh 符号（132）
- 设备实测（M3c，router 模式）：下行 510–533 / 上行 581–590Mbps（iperf3；`reports/benchmark.md §9`）
