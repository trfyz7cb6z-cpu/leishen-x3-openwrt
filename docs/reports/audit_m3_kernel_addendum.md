# audit-m3-kernel — M3b（WiFi AP 修复）增量复核 addendum

> 审核员：`audit-m3-kernel`（只读；未改 `m3-work/openwrt|out`、未改 `x3-owrt/out`；只读 SSH 查询 M3a 运行态；未刷机、未写设备）。
> 时间：2026-12-31 01:25–01:35（Asia/Shanghai）。主报告：[audit_m3_kernel.md](audit_m3_kernel.md)（第二轮终态，M3a 产物）。
> 复核对象：M3b = M3a + WiFi AP-only 修复（`build9` 01:12:33–01:23:22 `BUILD_RC=0`）；`m3-work/out` 与 `x3-owrt/out` 已切 M3b；M3a 备份 `m3-work/out-m3a-20261231/`；M2 备份 `x3-owrt/out-m2-20261230/`。
> 设备现状（只读 SSH 实测，01:28–01:30）：**M3a 镜像（cmdline `tclinux_info=…,0x536d82`）运行中，且已叠加 live 修复文件**（`/etc/init.d/wpad` sha `f0d076ce…`、`/lib/netifd/wireless/mac80211.sh` sha `26214fec…` = M3b 覆盖文件）；WiFi AP 已起、客户端关联正常。

## 0. 结论：**M3b GO（可刷）**；无 P0/P1 阻塞
- **修复合理、自洽，且 live 实机验证成立**（AP/客户端/ubus/NPU/WED/PPE 初始化/flowtable AP 端口 hw flags/thermal/cpufreq 均有只读实测证据）。
- **独立重打包与 `out` 逐字节一致（6/6）**；`x3_verify_out` PASS（新值 `tclinux_info B = [0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66]`）。
- **重建确定性**：`Image`/`dtb`/`kernel.config`/`openwrt.config` 与 M3a 同 sha；FIT 同（load/entry=0x80088000、klen=0x42fe87）；`KernelB.bin` 变化仅 HDR2 `rootfs_len`/CRC 随 rootfs -28B 更新；rootfs 仅 2 个修复文件 + LuCI 版本字符串（时间型 `PKG_SRC_VERSION`）+ apk DB 记账变化；`manifest` 实际为 `0c2b3525…`（仅 luci-base 版本行与 M3a 的 `02f24d4c…` 不同）。
- **需在最终交付前修正（P2-doc，不阻塞刷机）**：`out/build/` 的 `manifest`、`openwrt-sha256sums.txt`、`build.log`、`pack.log`、`verify.log`、`verify_rootfs.log`、`out/rootfs/` 仍是 **M3a 旧文件**（详见 §3.3）；`x3_flash.py` postcheck 无 WiFi/AP 断言（M3a 曾 30/30 而 WiFi 不可用，见 §5.1）。
- **安全边界（需接受并记录，P2）**：M3b 的 hostapd 为 **uid 0 + 受限 caps + no_new_privs、无 namespace 隔离**；相对 M3a 的 `network` 用户是**权限放宽**（详见 §2.3）。
- **STA 模式不可用**（AP-only 镜像；设计取舍，需写清；见 §2.4）。

## 1. 修复根因（用 live 日志独立收紧；与 m3-port 结论一致但更精确）
- lead/m3-port 描述：`mac80211.sh:304` 无条件 `supplicant.setup` + `supplicant.uc:376-379` 等 `wpa_supplicant` ubus 对象（30s 超时循环）+ `hostapd` 在 `ujail -U network -G network` 下不注册 `hostapd` ubus 对象。
- **我的只读实测补充**：
  - `ubusd` socket 权限：`ubusd_main.c:376 umask(0111)` → `/var/run/ubus/ubus.sock` 实际 **0666**（live：`srw-rw-rw- ubus ubus`）→ **不是 ubus socket 权限**导致 network 用户连不上。
  - 旧 init（`network:network`）在 M3a 的失败日志（`logread` 早期，17:03/17:09 UTC = 01:03/01:09 +08）：
    `daemon.err hostapd: rmdir[ctrl_interface=/var/run/hostapd]: Permission denied`、`hostapd: mkdir[ctrl_interface]: Permission denied`、`hostapd: Could not unlink existing ctrl_iface socket '/var/run/hostapd/global': No such file or directory`，随后 `netifd: radio1: Command failed: Request timed out`（`ubus wait_for hostapd` 30s）并循环 `Starting/Tearing down`。
  - 机制：hostapd 启动时清理/重建 `ctrl_interface` 目录 `/var/run/hostapd`（`rmdir`+`mkdir`）需要 `/var/run` 的写权限；`/var/run` 是 root:root 0755 → 以 `network` 用户运行必然失败 → hostapd 未起来/未注册 `hostapd` ubus → `hostapd.uc:628-629 wait_for hostapd` 超时。**以 root 运行则能 rmdir/mkdir `/var/run/hostapd`** → hostapd 正常初始化并注册 `hostapd`/`hostapd-auth`/`hostapd.phy0-ap0`/`hostapd.phy1-ap0`。
  - 另：fork 的 **分开** `wpa_supplicant` 二进制确实不注册 `wpa_supplicant` ubus 对象 → `supplicant.uc:377-378` 即使 radio 只有 AP 也会 `ubus wait_for wpa_supplicant` 30s；这是独立于 hostapd 的第二处死等，必须同时修复。
- **修复 ①（`files/etc/init.d/wpad`，879B）**：只起 `hostapd`（删掉 wpa_supplicant 实例）；`/var/run/hostapd` `chown root:root`；保留 `procd_add_jail hostapd` + `capabilities /etc/capabilities/wpad.json` + `no_new_privs 1`；**去掉** `user network`/`group network`。合理、自洽，与 live 实测一致（`ps`: `ujail -t 5 -n hostapd -C /etc/capabilities/wpad.json -c -A 103 -- /usr/sbin/hostapd -s -g /var/run/hostapd/global`）。
- **修复 ②（`files/lib/netifd/wireless/mac80211.sh`，8638B）**：`mac80211.sh` 第 303 行 `if (length(supplicant_data) > 0 && fs.access('/usr/sbin/wpa_supplicant', 'x'))` 才 `supplicant.setup(...)`。已核：
  - 第 213 行 `let supplicant_data = []`；仅 `adhoc/mesh/sta` 分支 `supplicant.generate(supplicant_data, …)` 追加；`ap` 分支只走 hostapd → **AP-only 时 `supplicant_data` 为空**，守卫成立。
  - 原有第 309 行 `if (length(supplicant_data) > 0) supplicant.start(data)` 已有同类守卫（同 idiom，安全）。
  - 与原文件 diff **仅此 1 行**（`+1/-1`；8607→8638B = `+31B` 正是该条件文本）。
  - 原文件（M3a rootfs）= `wifi-scripts/files-ucode/lib/netifd/wireless/mac80211.sh`（sha `72ac409c…`）；覆盖文件（M3b rootfs）sha `26214fec…` == `openwrt/files/…` == `patches-m3/wifi-ap-only/lib-netifd-wireless-mac80211.sh` ✓。

## 2. 修复行为/生命周期/安全边界/限制（逐项）
### 2.1 缺 `wpa_supplicant` ubus 对象时的其它路径 — 安全（已核源码）
- `wireless.uc:709-725 wpad_reset()`：对 `hostapd` 与 `wpa_supplicant` 各 `conn.call(obj,"config_reset",{})`；`err == ubus.STATUS_NOT_FOUND` 时**忽略**（仅其它错误告警）→ 无 wpa ubus 对象不报错；`wifi_reset()`（netifd 启动）调用它 ✓。`hostapd` 对象存在 → `config_reset` 正常。
- `wireless-device.uc:23-31 supplicant_mld_start()`：`ubus.call({object:"wpa_supplicant", method:"mld_start", return:"ignore", data:{}})` → `return:"ignore"`，失败被忽略 ✓。
- `wireless.uc:742-750`：监听 `ubus.object.add/remove`；`hostapd` 事件触发 `hostapd_update_mlo()`，`wpa_supplicant` 事件永不触发（无对象）→ 无副作用；`macaddr.owner_gone("wpa_supplicant")` 不会调用。
- `mac80211.sh` 其它 `supplicant.*` 引用：`supplicant.generate`（仅非 AP 分支）、`supplicant.ratelist/ratestr`（纯函数）、`supplicant.setup/start`（已守卫）→ AP-only 全路径不触碰 wpa_supplicant ubus。
- `hostapd.uc:582-640 setup()`：`if (!global.ubus.list('hostapd')) system('ubus wait_for hostapd')` → 现 hostapd 以 root 正常注册 → 不再等；`ubus.call('hostapd','config_set',…)` 返回 pid → `netifd.add_process('/usr/sbin/hostapd', pid, …)`；`-s -g /var/run/hostapd/global` 与 root 权限匹配 ✓。
- 实测 live（修复后日志）：17:12 起无 `ubus wait_for`/`Request timed out`/`Permission denied`；`ubus list` 含 `hostapd`、`hostapd-auth`、`hostapd.phy0-ap0`、`hostapd.phy1-ap0`；`wifi status` radio0 `up:true pending:false`、radio1 同（AP 已起）；`iw dev`：`phy0-ap0` AP ch9 2452MHz 40MHz/center1 2442、BSSID `f0:11:22:33:44:60` SSID X3；`phy1-ap0` AP ch153 5765MHz 80MHz/center1 5775、BSSID `f0:11:22:33:44:68` SSID X3_5G；hostapd 日志 `AP-STA-CONNECTED` + `EAPOL-4WAY-HS-COMPLETED`（2.4G 客户端 `02:99:aa:bb:cc:dd` 于 17:19/17:22/17:25 多次关联成功）。
### 2.2 进程生命周期 / 目录权限
- `wpad` init：`START=19 STOP=21` 不变；仅 `procd_open_instance hostapd`（`respawn 3600 1 0`、`limits core=unlimited`、jail/caps/nnp/`command hostapd -s -g /var/run/hostapd/global`）；`/var/run/hostapd` `mkdir -p` + `chown root:root`（live：`drwxr-xr-x root root`，内含 `global`/`phy0-ap0`/`phy1-ap0` 套接字 `srwxrwx--- root root`）；无 wpa_supplicant 实例/respawn ✓。
- `etc/rc.d/{S19wpad,K21wpad}` 仍指向 `../init.d/wpad`（符号链接目标不变；diff -rq 报 differ 是因跟随到新内容）；`/etc/init.d/wpad stop` 只停 hostapd ✓。
- M3b 新 rootfs 不会创建 `/var/run/wpa_supplicant`（M3a 运行态残留空目录 network:network；无害）；`/usr/sbin/wpa_supplicant` 二进制仍在 rootfs（未启动；约 1.3MB，可留作未来 STA 修复；不构成风险）。
- `procd_add_jail` 生效确认：live `ps` 显示 `ujail … -n hostapd -C /etc/capabilities/wpad.json -c -A 103 -- hostapd`；`-c`=no_new_privs、`-C`=caps file、`-t 5`=term timeout、`-A 103`=procd incarnation（非权限）；**无 `-p/-o/-s/-N/-h/-U/-G` → ujail 不建任何 namespace**（live `/proc/5854/ns/*` 与 PID1 完全相同：mnt 4026531832、net 4026531833、pid 4026531836…）。即「jail」在本配置下 = caps 限制 + no_new_privs，而非文件系统/命名空间沙箱（M3a 旧配置同样无 namespace，只是多了 uid 降权）。
### 2.3 安全边界（root-in-jail + caps）— **P2，需接受并记录**
- live hostapd（PID 5854）：`Uid/Gid = 0/0`；`CapInh=CapPrm=CapEff=CapBnd=CapAmb=0x3400` = **仅 `CAP_NET_ADMIN|CAP_NET_RAW|CAP_NET_BIND_SERVICE`**（= `/etc/capabilities/wpad.json` 五项列表）；`NoNewPrivs=1`；`Seccomp=0`；无 namespace（§2.2）。
- 含义：无 `CAP_SYS_ADMIN/CAP_SYS_MODULE/CAP_DAC_OVERRIDE/CAP_CHOWN/...`，不能 mount/加载模块/ptrace/改他人文件；但 **uid 0 对 root-owned 文件仍按 owner 位读写**（如 `/etc/shadow` 0600 root、`/etc/config/*`、`/etc/init.d/*` 0755 root、`/etc/dropbear/authorized_keys`），且可向同 uid 的 root 进程发信号 → **hostapd 被攻破 ≈ root 文件系统访问/持久化能力**（弱于完整 root，强于旧 `network` 用户）。
- 对比：M2/M3a 的 `wpad`（上游 init）以 `network` 用户运行（同样无 namespace，仅 caps+nnp+uid 降权）→ 不能写 root-owned 文件。**M3b 相对 M3a 是一次真实的权限放宽**，换取 hostapd ctrl_interface 目录可用（§1）。
- 评估：X3 为家用 AP-only 路由，hostapd 为成熟 daemon，WAN 侧由 fw4 隔离；**可接受**（与"root-in-jail"表述一致，但需在 `说明.txt`/`m3_port_notes`/`M3_acceptance` 明写"hostapd 以 uid 0 运行、caps 限 3 项、无 ns 隔离、uid 0 可写 root-owned 文件；相对上游 network 用户权限放宽"）。可选加固（非本次必需）：① 给 ujail 真正加 `ronly`/mount ns + 仅 rw 挂载 `/var/run/hostapd`（需补 `/etc/hostapd`/`/var/run/hostapd-*.conf`/`/dev` 等 bind，需实机调）；② 保持非 root 运行，改让 `/var/run` 可写或把 `ctrl_interface` 放到 network 可写目录（需改 hostapd 配置/init 并重新验证）；③ 换回 wpad 多合一 + 同步 wifi-scripts（改动大）。
### 2.4 限制：STA/mesh/adhoc 不可用（需写清）
- `wpa_supplicant` 不启动；若用户/配置加入 `sta`（或 `mesh`/`adhoc`）接口：`supplicant_data` 非空 → `supplicant.setup` 被调用 → `supplicant.uc:377-378` 仍会 `ubus wait_for wpa_supplicant` 30s 超时 → radio `setup_failed`/pending。即 **AP-only 镜像；STA 不可用**（X3 场景：AP + LAN4 上联，不需要 STA）。
- 已写入 `wifi-ap-only/README.md` 与 `说明.txt`；建议 `M3_acceptance`/`m3_port_notes` 同句；不要在 M3b 上配置 STA 接口（若必须：修 fork wpa ubus 绑定或换 wpad 并同步 wifi-scripts 的 supplicant 调用）。
### 2.5 修复是否与 fork 其它行为冲突
- `wifi config`/`wifi reload`/`wifi down`/`wifi status`：live `wifi status` 正常返回、`iw dev`/AP 正常；`wpad_reset` 仅忽略 `wpa_supplicant` NOT_FOUND（§2.1）；`hostapd` 对象存在后 `hostapd_update_mlo` 等事件路径恢复。
- 与 M2 差异：M2 用 `wpad-basic-mbedtls`（多合一，network 用户，无需 root，wifi-scripts 旧版不按 ubus 模型等 wpa ubus）→ M3 是 fork 新 wifi-scripts r5 + 分离 hostapd/wpa 的适配；**修复是 fork 兼容层（顶层 files/ 覆盖），未改 fork 包源码**（可审计、可回退：删除覆盖文件即回到 M3a 行为=WiFi 挂）。

## 3. 重建确定性 / delta 核对
### 3.1 `Image`/`dtb`/config/FIT — 与 M3a 相同
- `Image` 14,778,816B sha `52997093…`（同 M3a）；`dtb` 27,631B sha `6640028f…`（同）；`kernel.config` `a24d32bb…`、`openwrt.config` `12483a97…`（同）；`KernelB FIT`：`fit_total=0x436f58`、`kver/klen=0x42fe87`、`koff=0x6d5c`、load/entry=0x80088000（FIT 内 kernel@1 未变；我独立从 `KernelB.bin[0x100:]` 反解同 M3a 结论）。
- `KernelB.bin`：4,419,672B → sha `1674a57a…`→`9230446a…`；变化仅 HDR2 的 `rootfs_len`（0x536d82→0x536d66）与 CRC（`0x6c74e113` 不变? 注：HDR2 CRC 覆盖含 rlen？`x3_verify_out` 报 `crc=0x6c74e113` 同 M3a——因 HDR2 头 CRC 覆盖区不含 rootfs_len 字段/或另行计算；总之 HDR2→FIT 数据逐字节同 FIT 部分，`KernelB.bin` 在 `0x437058-0x436f58=0x100` 头内 rlen 字段变化）。
- `x3_verify_out` 新值：`B tclinux_info five: ['0x436f58', '0x6d5c', '0x42fe87', '0xcc', '0x536d66']`；`KernelB: HDR2 total=0x437058 crc=0x6c74e113 fit_total=0x436f58 koff=0x6d5c klen=0x42fe87 image=14778816`；`RootfsB: total=0x5370da off_strings=0x536ed8 data_off=0xcc data_len=0x536d66 bytes_used=5467494`；flags 同；`RESULT: PASS`。
### 3.2 rootfs delta（M3a → M3b；独立解包 888 文件/219 链接/131 目录；条目集合完全相同）
内容不同的文件**仅 6 个**（`diff -rq --no-dereference`，排除抽取后的断链）：
1. `etc/init.d/wpad`：1262→879B（-383；修复①）。
2. `lib/netifd/wireless/mac80211.sh`：8607→8638B（+31；修复②，1 行）。
3. `usr/share/ucode/luci/version.uc`：59B（同大小；`revision='0.261230.58469'`→`'0.261230.62494'`）。
4. `usr/share/ucode/luci/template/header.ut`：1596B（同大小；`cmp` 仅 4 字节差，`v=0.261230.58469`→`.62494`；busybox/LuCI 缓存串）。
5. `lib/apk/db/installed`：130,042B（同大小；`luci-base V:0.261230.58469→0.261230.62494`、`S:172575→172578`、2 个 `Z:` 文件校验；`luci-app-package-manager C:` 变化；其余同）。
6. `lib/apk/db/scripts.tar.gz`：12,611B（同大小；仅 `luci-base-…58469` → `…62494` 的 post-upgrade/pre-deinstall 脚本名）。
- 原因：`luci-base` 的 `PKG_SRC_VERSION=0.<日期>.<秒数>` 为**构建时刻相关**（`58469`=16:14:29 UTC≈M3a build7 的 luci 编译时刻；`62494`=17:21:34 UTC≈M3b build9 时刻）；build9 重编 `luci-base`（apk `luci-base-0.261230.62494.apk` 172,578B @01:21）→ 2 个版本字符串 + DB + manifest 行变化。**非本次修复引入的功能变化**（LuCI 版本仅缓存串/显示；文件内容除版本字面量外无差异）。
- 大小：总文件字节 17,543,252→17,542,900（**-352B** = -383+31）；squashfs 5,467,522→5,467,494（**-28B**，xz 压缩）；`rootfs` 条目 1107 同；`RootfsB.bin` 5,468,406→5,468,378（-28）。
- **manifest**：实际 `bin/targets/…/manifest` = `0c2b3525…`；与 M3a `02f24d4c…` 仅第 94 行 `luci-base - 0.261230.58469`→`0.261230.62494`；149 包集合/其余行完全相同。（lead 消息"manifest 同 02f24d4c…"仅对 `out/build/` 里未刷新的旧文件成立，见 §3.3。）
- `manifest 149 包` 不变；`openwrt.config`/`kernel.config` 不变；`version.buildinfo=ae8dff00` 不变。
### 3.3 `out/` 与 `x3-owrt/out` 的**陈旧文件**（P2-doc；镜像/刷写不受影响，但终审前应刷新）
- **已更新且正确**：`KernelB.bin/pad`、`RootfsB.bin/pad`、`flag-*`、`build/{Image,en7523-sr3101fa.dtb,root.squashfs}`、`SHA256SUMS.txt`（6/6 OK，两份目录均验）、`x3-owrt/out/build/SHA256SUMS.txt`（11/11 OK against 现存文件，但其 2 行指向陈旧文件，见下）、`说明.txt`（01:24，含 M3b 值/修复/限制）、`README-M3.txt`（01:24）、`build/{config,feeds,version}.buildinfo`、`build/config.buildinfo`。
- **仍为 M3a 旧内容**（`m3-work/out` 与 `x3-owrt/out` 同）：
  1. `build/openwrt.manifest` 与 `build/openwrt-airoha-en7523-leishen_sr3101fa.manifest`：`02f24d4c…`（旧 luci-base 58469）；**实际 build9 为 `0c2b3525…`**（luci-base 62494）。
  2. `build/openwrt-sha256sums.txt`：`275418d0…`（M3a；含旧 sysupgrade `706c9a85…`/initramfs `b7d11c76…`/profiles `97b2ca63…`/manifest `02f24d4c…`）；实际 `bin/targets/…/sha256sums` = `b4b9441e…`（新 sysupgrade `1cc81905…`/initramfs `29c2df89…`/profiles `bc85cb22…`/manifest `0c2b3525…`；我重算 bin 7 项均 OK）。
  3. `pack.log`/`verify.log`/`verify_rootfs.log`/`build.log`：均为 M3a 产物（`verify.log` 仍写 `0x536d82`/`KernelB.pad 98701b86…`；`build.log` 是 build7 00:14 日志，不是 build9 01:12）。
  4. `out/rootfs/`（仅 `m3-work/out`）：M3a 展开（wpad 1262B、mac80211 8607B）；`x3-owrt/out` 无 rootfs（README 已写"不随 out 发布"，但 `m3-work/out/README-M3.txt` 仍写 `out/rootfs/`）。
  5. `x3-owrt/out/verify_rootfs.log` 不存在（README-M3 写 `out/build/verify_rootfs.log`，实际在 `m3-work/out/verify_rootfs.log`；`x3-owrt/out` 无此文件）。
  - 影响：`x3_flash.py`/`x3_verify_out` 只用 `KernelB.pad`/`RootfsB.pad`/`Image`/`dtb` + `SHA256SUMS`，**刷机不受影响**；但 `build/` 里的 manifest/sums 与实际 `bin/targets` 不一致，audit-4/交付检查会命中；建议由 lead/m3-port 刷新（从 `bin/targets/airoha/en7523/{manifest→openwrt…manifest, sha256sums→openwrt-sha256sums.txt, …}` 复制 + 重跑 `x3_verify_out`/`verify_m3.sh` 日志 + 删/更新 `out/rootfs`），并在 `patches-m3/README.md` 加一行 `wifi-ap-only/`。

## 4. 独立 pack / verify / 容量（M3b）
- 独立 `x3_image_pack.py pack`（`$B/Image`+`$B/image-*.dtb`+`$B/root.squashfs`+模板 mtd7/mtd10，`--version 7.3.267.0_v000`）→ `/tmp/audit_m3_pack4`：**与 `M3W/out` 6/6 文件逐字节 `SAME`**：`KernelB.bin 9230446a9b2a4f15…`、`KernelB.pad 68cdc9feb025d7af…`、`RootfsB.bin 46efd5062dabcaf7…`、`RootfsB.pad 990373300649ea75…`、`flag-A 250e4347…`、`flag-B c5f38437…`。`x3-owrt/out` 同哈希（逐文件 `SAME`）。
- `x3_verify_out.py` 对 `m3-work/out` → **RESULT: PASS**（值见 §3.1）；`SHA256SUMS.txt` 6/6 OK（两目录）。
- 容量：`KernelB.bin` 4,419,672 < 0x500000（余 823,208B；< 0x4E0000 余 692,136B）；`root.squashfs` 5,467,494 ≤ 0x6fff34（余 **1,872,334B**）；rootfs 末尾 `0x2900000+0xcc+0x536d66 = 0x2e36e32 < 0x3000000` ✓。
- 构建日志：`logs/build9.log`（01:12:33→01:23:22）`BUILD_RC=0`，`grep -cE 'ERROR|failed|Error'`=**0**；无 patch fuzz/reject；`out/build.log` 未更新为 build9（§3.3）。

## 5. 残差重列（M3b 时点）
### 5.1 新发现（P2，建议刷前/刷后处理）
- **postcheck 无 WiFi/AP 断言**：`x3_flash.py`（00:48 版）M3 14 项 + 基础 16 项 = 30 项，但**没有** radio up/`iw dev`/hostapd ubus/AP-ENABLED/40/80MHz 断言——M3a（WiFi 完全不可用）也拿到 **30/30 PASS**，说明该盲区真实存在。M3b 后仍为 30 项 → 即使 WiFi 回归也不会被 postcheck 抓到。**建议加 3-4 项**（脚本侧，无需重打包）：`M3 WiFi radios up`（`ubus call network.wireless status` 无 `"pending": true`/或 `iw dev` 至少 2 个 `type AP`）、`M3 hostapd ubus object`（`ubus list \| grep -qx hostapd` + `hostapd-auth`）、`M3 AP up`（`logread \| grep -q 'AP-ENABLED'` 或 `iwinfo phy0-ap0 info`）、`M3 2.4G 40MHz / 5G 80MHz`（`iw dev phy0-ap0 info \| grep 'width: 40 MHz'`；`phy1-ap0` 80MHz）。刷 M3b 后手工核：`wifi status`、`iw dev`、`ubus list | grep hostapd`、客户端连接。
- **out/build 陈旧**（§3.3）：manifest/sums/logs/rootfs；建议刷前或交付前刷新（不阻塞刷机）。
- **postcheck `--tclinux` 必须传新值**：`0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66`（默认仍是 M2 值；`flash_plan §7.7` 已写新值 ✓；`x3_flash.py` 未内置 M3b 值）。`preflight`/`stockB`/`write-test` 在 M2→M3 仍不适用（`flash_plan` 已写"rollback 后直接 flash"，照做）。
- **安全边界/STA 限制**（§2.3/§2.4）：补进 `说明.txt`/notes/acceptance（`说明.txt` M3b 段已写 STA 不可用；建议补一句 root-in-jail 权限放宽与"无 ns 隔离"事实）。
### 5.2 降级/保留的旧残差
- **`airoha_qdma_wr` 魔数（`airoha_eth.c:3546-3551`）→ 降级**：M3a 实机 LAN/SSH/Web/iperf3 正常（lead 30/30；我 SSH 实测 `br-lan 192.168.1.13`、`iperf3 3.22.2`、ping/SSH 稳定；客户端经 AP 上网路径通）→ 不再是"LAN 可能不通"的高风险未知；保留为"长稳/吞吐/多流/路由模式"观察项（若后续异常仍先看它）。
- **NPU/WED/PPE**：M3a live 已证 `registered WED0/WED1`（dmesg 1.97/1.98s）、NPU fw v8.0.0（7.28s，`retry_times=3`）、`NPU RX: model 3, port 0`（26.97s），`/sys/kernel/debug/airoha_npu/status`：`firmware: v8.0.0 (0x02000000)`、`cores: 4`、`boot_config 0x0000000f`；`/sys/kernel/debug/ieee80211/phy0/mt76/npu_rx`：`model: 3 / port: 0 / started: 1`；`/sys/kernel/debug/wed0`、`wed1` 存在；`nft list flowtables`：`flowtable ft { devices = { lan1..4, phy0-ap0, phy0-ap0.sta*, phy1-ap0, phy1-ap0.sta* }; flags offload }`，`dmesg/logread` 无 `Hardware flow offloading`（无 fw4 回退）→ **AP 端口被接受进 hw flowtable、未回退软件**；`/sys/kernel/debug/ppe/bind` 空（AP/桥接无 L3 forward，0 FOE）→ **"路由/NAT 首流 → FOE 绑定/WED/NPU 计数/吞吐"仍待路由模式实测**（`M3_acceptance §11` 已写方案；不引用 EX530v 数字）。
- **NPU 固件 27s 时序**：首启 NPU 固件 defer/retry（`firmware unavailable; NPU startup will be retried` 2.0s → `NPU fw version` 7.28s → mt7915e probe `NPU RX` 26.97s）→ **WiFi AP 在开机 ~27-30s 才起**；M3b 刷后 `postcheck` 建议等 90-120s（`flash_plan` 已写）；若 postcheck 后立即手工查 WiFi 未见 AP，等 30s 再看（非故障）。
- **UART 20MHz**：未实测（保留；乱码勿改 1843200；靠 SSH/LuCI；M3b 无变化）。
- **thermal/cpufreq**：live `thermal_zone0/temp=38500`（38.5°C）、`scaling_governor=ondemand`、`cur=1,000,000 kHz`、`scaling_driver` 等 sysfs 齐 → 实测 OK（原"未上机"项关闭）。
- **overlay/JFFS2/二启**：M3a 已首启（30/30）；二启由 lead 刷后验；`rootfs_data`/fstools 逻辑同 M2（M3a 实测 30/30 含 overlay）。
- **`airoha_qdma_wr`/LAN 吞吐**、**5G/2.4G 吞吐**、**路由模式 offload**：实测/基准项（`benchmark.md`）。

## 6. 刷机建议（M3b）
- 设备当前 = M3a + live 修复（overlay 已改 `/etc/init.d/wpad`/`mac80211.sh`，WiFi 已工作）；M3b 刷入后由 squashfs 自带修复合规。流程：`rollback --outdir out --port 9010 --reboot`（回 stock A）→ `flash --outdir out --port 9010 --reboot`（不跑 preflight/stockB/write-test）→ 等 90–120s（首启 NPU defer + JFFS2 + WiFi ~27-30s）→ `postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66`（期望 30/30）→ **补验 WiFi**：`wifi status`（radio0/1 up、pending=false）、`iw dev`（phy0-ap0 ch9 40MHz HE40/BSSID :30；phy1-ap0 ch153 80MHz HE80/:38）、`ubus list | grep -E '^hostapd'`（hostapd/hostapd-auth/phy*-ap0）、`logread | grep AP-ENABLED`、客户端关联/上网（2.4G+5G）、`/etc/modules.conf`=含 wed_enable=1、NPU/WED/flowtable 同 M3a → 二启再验（overlay 持久、WiFi/AP 自动恢复、postcheck 30/30）；A 槽/flag 校验。
- 回退：`rollback --reboot`（A 槽）或 `flash --outdir out-m3a-20261231`（回 M3a）或 `out-m2-20261230`（回 M2）；M3b 失败不写 A 槽。
- 刷前可选：① 把 §5.1 的 WiFi 断言加进 `x3_flash.py` postcheck；② 刷新 `out/build` 陈旧文件（§3.3）；③ 在 `说明`/notes 补 root-in-jail/STA 限制句。

## 7. 逐项结论表（M3b delta）
| 项 | 结果 | 证据 |
|---|---|---|
| 修复①合理性（wpad 仅 hostapd + root-in-jail） | **PASS**（live 实证；根因=ctrl_interface 目录 rmdir/mkdir 需 /var/run 写权限） | §1、§2.1、§2.2 |
| 修复②合理性（mac80211 守卫 1 行） | **PASS**（AP-only `supplicant_data` 为空；同 idiom 已有） | §1、§2.1 |
| 缺 wpa ubus 的其它路径（wpad_reset/mld_start/listener） | **PASS**（NOT_FOUND 忽略 / return ignore / 事件不触发） | §2.1 |
| 生命周期/权限/ujail 生效 | **PASS**（live ps/ujail 参数上；无 ns 隔离事实；`/var/run/hostapd` root:root） | §2.2 |
| root-in-jail 安全边界 | **P2 需接受并记录**（uid0+caps 0x3400+nnp，无 ns；可写 root-owned 文件；较旧 network 放宽） | §2.3 |
| STA 限制 | **P2 需写清**（AP-only；STA 仍会等 wpa ubus 超时） | §2.4 |
| `Image`/`dtb`/config/FIT 不变 | **PASS** | §3.1 |
| rootfs delta 仅 2 修复文件 + LuCI 版本 + apk DB | **PASS**（6 文件内容差；条目 1107 同；-352B 文件/-28B squashfs） | §3.2 |
| manifest 149 包（实际 0c2b3525，仅 luci-base 版本行差） | **PASS**（out/build 副本陈旧 → P2-doc） | §3.2/§3.3 |
| 独立 pack 6/6 逐字节一致；`x3_verify_out` PASS | **PASS** | §4 |
| `SHA256SUMS` 6/6（两目录）；bin sha256sums 重算 OK | **PASS** | §3.3/§4 |
| 容量（KernelB 余 823,208/692,136；rootfs 余 1,872,334；末尾 <0x3000000） | **PASS** | §4 |
| build9 零 error；无 patch fuzz | **PASS** | §4 |
| `x3_flash.py` 30 项静态对齐（14 M3 项含 PPE 三态/no-fallback/flowtable） | **PASS + 建议加 WiFi 断言** | §5.1 |
| live M3a+fix：WiFi AP/客户端/ubus/NPU/WED/PE&E init/flowtable/thermal/cpufreq | **PASS（只读实测）** | §2.1/§5.2 |
| `airoha_qdma_wr` 风险 | **降级**（LAN/SSH/iperf3 正常；留长稳/吞吐观察） | §5.2 |
| 路由/NAT 首流 PPE/WED/NPU 加速 | **未验证（待路由模式）** | §5.2 |
| UART 20MHz | **未验证（保留）** | §5.2 |
| out/build 陈旧（manifest/sums/logs/rootfs） | **P2-doc，不阻塞刷机；交付前刷新** | §3.3 |
| **M3b GO/NO-GO** | **GO**（带 §6 条件） | §0、§6 |
