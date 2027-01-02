# WiFi AP/STA 双启 wpad 修复（M3e 起；当前 M6 #4 仍沿用）

## 背景（M3a 首启 WiFi 不可用）
fork（`ae8dff00`）的 `wifi-scripts` r5 使用 ubus 模型：`mac80211.sh` 会调用 `supplicant.setup()` 等 `wpa_supplicant` ubus 对象、再等 `hostapd` ubus 对象；而 fork 的 `hostapd`/`wpa_supplicant` 是**分开**的两个二进制，且默认 `init.d/wpad` 以 `network` 用户运行导致 ubus 对象未注册 → `wifi` 启动阻塞/失败（M3a 首启无 AP）。

## 现行修复（M6 #4 rootfs 实际使用；本目录 `etc-init.d-wpad` 与 `out/build` 一致）

1. `etc-init.d-wpad`（→ `/etc/init.d/wpad`，`START=19`/`STOP=21`，1,469B，sha `72291f3c…`）：
   - **同时启动 `hostapd`（AP）与 `wpa_supplicant`（STA/中继）**（各自 procd 实例 `hostapd` / `supplicant`）；
   - 两者都在 `ujail` + `capabilities/wpad.json` + `no_new_privs 1` 下**以 root 运行**（不设 `user network`/`group network`）→ 可注册 `hostapd`/`hostapd-auth` 与 `wpa_supplicant` ubus 对象；
   - `/var/run/hostapd`、`/var/run/wpa_supplicant` root:root。
2. `lib-netifd-wireless-mac80211.sh`（→ `/lib/netifd/wireless/mac80211.sh`）：`supplicant.setup` 加 `length(supplicant_data) > 0` 守卫（AP-only 配置不再等待/调用 wpa_supplicant；STA 配置才启动它）。

> **重要**：从源码重建 rootfs 时**必须**把本目录两个覆盖文件放进 rootfs（`files/` overlay 或等价位置）。若只打 `patches/openwrt/m3-x3-fork-changes.patch` 而忘记 `etc/init.d/wpad`，则 M3b 旧版 wpad（只 hostapd）会丢失 `wpa_supplicant` 支持（`postcheck` 会少 2 项 wpa_supplicant 检查、`x3-mode wwan` 不可用）。

## 实测（M6 #4 机；见 `docs/reports/raw/m6_4_verify.txt` 与 `M3_acceptance §28.5`）
- `iw dev`：`phy0-ap0`（2.4G HE40，90s 延迟后起）+ `phy1-ap0`（5G HE160）；`postcheck` 中 `hostapd ubus=1`、`wpa_supplicant ubus=1`、`wpa_supplicant process=2` 均 PASS。
- AP+STA（`x3-mode wwan`）可加载 STA 接口（M3e 起支持；M6 本机默认仅 AP）。
