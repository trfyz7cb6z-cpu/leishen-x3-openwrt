# 雷神 X3 上机执行日志（2026-12-30 20:16–20:3x）

> 执行人：lead；审核依据：`audit_1..5.md` + `audit_1_addendum..5_addendum2`（最终：**audit_4 addendum：镜像/产物 PASS；audit_5 addendum2：stockB = GO、flash = GO**）。
> 用户授权：原始指令"192.168.1.13 给我刷这个吧，全部检查没问题再刷入"+"x3 所有的东西都要弄完美…不要留到下一轮…小问题也要处理完"；`flash_plan.md §8` 逐条已知悉（无串口/无自动回退/失败=拆机 TTL 或编程器；A 槽镜像不动；flagA 为提交点；tmpfs overlay 单点；stockB 残余风险；授权范围=stockB+flash）。
> 执行主机：192.168.1.15；X3：192.168.1.13；`python3 -m http.server 9010 --directory x3-owrt/out`；脚本 `tools/x3_flash.py`。
> 全部命令/输出见会话记录与 `/tmp/x3_flash_run.log`、`/tmp/x3_postcheck_openwrt.log`；关键 sha 见 `out/SHA256SUMS.txt`。

## 0. 上机前状态
- 原厂 A 槽在线；flagA=flagB=A（`28c910a5…`）；A 槽 mtd3/mtd6=`e4df7f7d…`/`f9891045…`；B 槽原厂 mtd7/mtd10=`c3aa8d8f…`/`4709c3f2…`；`x3_flash.py preflight` → **PREFLIGHT PASS（18 项）**；`x3_verify_out.py` → PASS。
- 受控写实测（此前）：`write-test` PASS（只动 B 尾部块 39/223：写 0x00 → mtd7ro/mtd10ro sha 变 `68cbe90c…`/`d4f0928d…`；写回 0xFF → 恢复 stock sha）。

## 1. 原厂 A → flag 演练（`stage1-flag`）
- 第一次 `stage1-flag` 因脚本 `check_ro` 解析（`out.split()[0]`）误判 MISMATCH 而中止，此时仅写了 flagB=B（`40e51ca7…`），flagA 仍 A → 仍从 A 启动；修复解析（`read_shas` 正则）后继续。
- 先 `rollback --reboot`（两阶段：下载 `flag-A.bin` 校验 `250e4347…` → 写 mtdblock1/2 → mtd1ro/2ro=`28c910a5…` → reboot）→ `postcheck --mode auto`：**A slot (原厂 2024)** ✓；telnet 后门自动重开 ✓。
- `stage1-flag --reboot`：写 flagB=`40e51ca7…`，flagA 仍 `28c910a5…` → 读回 OK → reboot → `postcheck --mode auto`：**仍 A slot (原厂 2024)** ✓（零切换 dry-run 通过）。
- `stockB --reboot`：写 flagB、再写 flagA 均=`40e51ca7…` → reboot → **原厂 B 槽启动成功**：
  - `cat /proc/cmdline`：`root=/dev/mtdblock9 ro rootfstype=squashfs ... bootflag=1 ...`；`/proc/version`：`Linux version 4.4.115 ... #1 SMP Fri Jun 30 01:28:11 CST 2023`；`/proc/driver/fhdrv_kdrv/bootflag`：`kernel 1 / rootfs 1 / app 0`；telnet 后门/登录可用 → `postcheck --mode auto`：**B slot (原厂 2023-06 kernel)** ✓。
  - 结论：**flag 写→CRC→复位→U-Boot 选 B→原厂 B 内核/rootfs→网络/telnet 回写** 全链路验证通过。
- `rollback --reboot`（telnet 分支）：flagA/flagB → `28c910a5…` → reboot → `postcheck --mode auto`：**A slot (原厂 2024)** ✓。

## 2. 首次刷 OpenWrt（旧 rootfs，含 wpad，sha `daf2f3ad…`）
- `preflight` → PASS；`flash --reboot`（20:26）：
  - 下载 KernelB.pad `8a5cb502…`、RootfsB.pad `5924440d…`、flag-B `c5f38437…`、flag-A `250e4347…` 并校验；
  - 写 `/dev/mtdblock7` 5MiB（40×128K，4.2s）→ mtd7ro sha=`8a5cb502…` OK；
  - 写 `/dev/mtdblock10` 28MiB（224×128K，20.9s）→ mtd10ro sha=`5924440d…` OK；
  - flagB→`40e51ca7…`；flagA→`40e51ca7…`；A 槽 mtd3ro/mtd6ro 仍 stock；`sync; reboot`。
- 等待 ~75s → `postcheck --mode openwrt`（20:28）：**POSTCHECK PASS (8/8)**：
  - SSH 可登录（key）；`/proc/cmdline`：`root=/dev/mtdblock9 ... bootflag=1`；`/proc/version` 6.18.54；`/proc/mtd` 见 mtd9 RootfsB_Data；`ip addr`/ifconfig：br-lan 192.168.1.13；`etc_writable`；`/dev/mtd1ro/2ro` = `40e51ca7…`；MAC lan1/gdm=`f0:11:22:33:44:50`（lan2..4=…:51/52/53）。
  - dmesg：`mt7530-mmio 1fb58000.switch` lan1..lan4（PHY 9..12）；`airoha_eth 1fb50000.ethernet eth0` Link Up 10Gbps internal；**lan4 Link is Up 1Gbps**（上联在 LAN4）；`mount_root: unable to create loop device` → `no usable overlay filesystem found, using tmpfs overlay`；`overlayfs:/tmp/root /`；`/rom` squashfs；`tmpfs /tmp/root`；**mt7915e 0000:01:00.0 + mt7915e_hif 0001:01:00.0 probe 成功**（默认 EEPROM；MAC 随机 `02:ab:cd:ef:01:23`，后续用 uci macaddr 固定）；`phy0`/`phy1` 两 phy。
- 设备在线（192.168.1.13，SSH key `/tmp/x3_ssh_key`；root 口令 `f1ber@dm!n334450`）。

## 3. Wi-Fi 配置与实测（RAM 内，重启前）
- `wifi config` 生成默认 wireless（radio0 2g path=`1fa91000.pcie/pci0000:00/0000:00:00.0/0000:01:00.0`；radio1 5g path=`...+1`）。
- 按原厂配置设置：radio0 ch9/HE40/CN；radio1 ch153/HE80/CN；iface `default_radio0`: ssid `X3`、psk2、key `change-me-wifi`、macaddr `f0:11:22:33:44:60`；`default_radio1`: ssid `X3_5G`、key `change-me-wifi`、macaddr `f0:11:22:33:44:68`；`option network 'lan'` → 自动入 br-lan。
- `wifi reload` 后：`phy0-ap0`/`phy1-ap0` AP-ENABLED；br-lan 端口含 lan1..4 + phy0-ap0 + phy1-ap0。
- 先试 key=`<REDACTED>…`（原厂 wifictl WPAPSK）→ 客户端 `AP-STA-POSSIBLE-PSK-MISMATCH`（说明该值不是用户口令，可能是哈希/加密）；改 key=`change-me-wifi` → 客户端 **`02:99:aa:bb:cc:dd` WPA 握手完成、`AP-STA-CONNECTED`、`authorized: yes`**、signal -67dBm（2.4G）；`02:55:66:77:88:99` 在 5G 也关联（后续可查 station）。→ **原厂 Wi‑Fi 口令 = change-me-wifi**（与用户"Wi‑Fi change-me-wifi"一致）；SSID `X3`/`X3_5G` 保持。
- 结论：mt7915e 2.4G/5G AP 工作；客户端可连；DHCP 由上游 ZTE（网关 192.168.1.1）提供（X3 DHCP server 关闭，纯 AP/桥模式）。

## 4. 从 OpenWrt 回退 A（SSH 分支实测）
- `x3_flash.py rollback --reboot`（20:32）：SSH 分支 stage1 下载 `flag-A.bin`（sha=`250e4347…`，写前校验）；stage2 写 mtdblock1/2 → mtd1ro/2ro=`28c910a5…`；reboot → `postcheck --mode auto`：**原厂 A（2024）** ✓。→ **OpenWrt 内远程回退 A 可用**（audit-5 F7/audit-4 G4 实机验证）。

## 5. 最终镜像（WiFi 持久化）重刷
- 原因：方案 A 的 `/etc` 在 tmpfs overlay，重启后 WiFi 配置丢失；把实测可用的 `/etc/config/wireless` 烘进 rootfs（`base-files/etc/config/wireless`），`make -j3` 重建（`/tmp/x3_build4.log` BUILD4_RC=0）→ 新 rootfs 4,589,526 B sha `3b3888d4…`；重新打包：
  - `KernelB.pad` sha `568b3ececede93877f2a2c09435c456b3aa2829c85d7e027d32ab61de6289016d1`（FIT/Image 未变；仅 HDR2 rootfs_len 0x4606d6→0x4607d6、CRC 变）
  - `RootfsB.pad` sha `300133fdd361b4816d11f49dcf2516b11f42dcc9ccdacd11794da3b33c280f2a`；rootfs total `0x460b4a`、off_strings `0x460948`、data_len `0x4607d6`；B tclinux_info `[0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4607d6]`；`x3_verify_out.py` PASS；audit_4 delta 复核见 `audit_4_addendum3.md`。
- 重刷过程/结果：见下文（执行后补）。

### 5.1 重刷结果（20:43–20:48）
- `flash --reboot`（20:43）：KernelB.pad `568b3ece…` → mtd7ro OK；RootfsB.pad `300133fd…` → mtd10ro OK；flagB/flagA=`40e51ca7…`；A 槽 mtd3ro/mtd6ro 仍 stock；reboot。
- 等待 ~80s → `postcheck --mode openwrt`（20:45）：**POSTCHECK PASS (8/8)**；`/proc/cmdline`：`root=/dev/mtdblock9 ... bootflag=1 ... tclinux_info=0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a,0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4607d6`；`uname -a`：`Linux x3 6.18.54 #0 SMP Fri Oct 2 20:06:33 2026 armv7l`。
- **WiFi 持久化验证**：`/etc/config/wireless` sha=`5740da7b51b94d9a61dbf5435d30486967a8f287debfe235d2b9f3727c28ada0`（906B，来自 squashfs）；`uci show wireless` 仅 radio0/radio1 + default_radio0/1（无重复/无 radio2/3）；`iw dev`：phy0-ap0 MAC `f0:11:22:33:44:60` SSID `X3` ch9 20MHz；phy1-ap0 MAC `f0:11:22:33:44:68` SSID `X3_5G` ch153 80MHz；`br-lan` 端口含 lan1..4 + phy0-ap0 + phy1-ap0。
- 客户端自动重连：2.4G `02:88:99:aa:bb:cc` authorized yes (-65dBm)；5G `02:55:66:77:88:99`、`02:77:88:99:aa:bb`（VHT 80MHz NSS2 tx 585/rx 650 Mbps）、`02:66:77:88:99:aa` authorized yes。→ **用户原 Wi‑Fi（X3/X3_5G，口令 change-me-wifi）恢复且重启保留**。
- **二次重启验证**（20:46–20:47）：`sync; reboot` → `postcheck --mode openwrt` 再 **8/8 PASS**；`/etc/config/wireless` sha 仍 `5740da7b…`；AP 仍起；客户端 `02:66:77:88:99:aa` 自动重连（VHT 80MHz NSS2 tx 585/rx 650 Mbps, authorized yes）；`tclinux_info` B 仍 `…0x4607d6`。
- 2.4G 说明：hostapd OBSS 检测到邻频重叠 → 自动回退 20MHz（`20/40 MHz operation not permitted ... Fallback to 20 MHz`）；尝试 ch11 同样回退（环境邻频）；5G 80MHz 正常。如需强制 2.4G 40MHz 可后续加 `option noscan '1'`（未默认，避免干扰）。
- **当前状态（20:49）**：X3 = **OpenWrt 6.18.54 在 B 槽运行**；A 槽原厂（KernelA/RootfsA/flag）未动、可回退（`rollback --reboot` 或串口 `fhbootflag set 0`）；B 槽 = 本次镜像（KernelB.pad `568b3ece…` / RootfsB.pad `300133fd…`，wpad + WiFi 配置烘入）；`/etc` 为 tmpfs overlay（除 squashfs 内文件外，运行时配置重启丢失；IP/hostname/root 口令由 99_x3_setup 每次启动重设；WiFi 由 squashfs 内 `/etc/config/wireless` 持久）。
- 审核闭环：audit_1/2（第1轮）、audit_3（第2轮）、audit_4/5 + addendum/2/3（第3轮）全部 PASS/GO；新 rootfs delta 由 audit_4_addendum3 复核 PASS（仅新增 `/etc/config/wireless`）。

### 5.2 最终运行验证（20:49–20:52，OpenWrt B 槽）
- `ip neigh`：客户端经 br-lan 拿到上游 ZTE DHCP：`192.168.1.114` (02:55:66:77:88:99)、`192.168.1.63` (02:66:77:88:99:aa)、`192.168.1.15` 主机；网关 `192.168.1.1` REACHABLE。
- `ping 192.168.1.1` 0% loss / 0.9ms；`ping 223.5.5.5` 0% loss / 19.7ms → 上网正常。
- A 槽完整性（从 OpenWrt 只读核对）：`/dev/mtd3ro`=`e4df7f7d…`、`/dev/mtd6ro`=`f9891045…`（stock 未变）；`/dev/mtd*ro` 全部存在；`/dev/mtd1ro/2ro`=`40e51ca7…`（B flag）。
- `cat /proc/loadavg` 0.15；`free -m`：total 417960KB、used ~82MB、available ~300MB。
- LAN 吞吐：尝试 X3←主机 64MB HTTP 测试，但 OpenWrt busybox `date` 不支持 `%N` 导致计时失效（divide by zero）→ **未取得可靠吞吐数值**；`uclient-fetch` 输出 user 0.30s/sys 0.88s 不可用作速率。LAN 链路正常（lan4 Link Up 1Gbps；`ip neigh`/ping/上网正常）。性能基准留待 M2 用 iperf3/真实客户端测。
- WiFi stations：2.4G `02:88:99:aa:bb:cc` authorized yes (-66dBm, MCS7)、`02:02:98:a2:5a:36` authorized；5G `02:66:77:88:99:aa` authorized VHT 80MHz NSS2 tx 585/rx 650 Mbps；`02:55:66:77:88:99` HE 80MHz tx 720.6 Mbps；`02:77:88:99:aa:bb` HE 80MHz tx 432 Mbps。
- 结论：**OpenWrt 6.18.54 在 X3 上功能正常**：LAN 4 口 DSA + LAN4 上联 1Gbps、WiFi 2.4G/5G AP、上游 DHCP 透传、上网、SSH、A 槽保留/回退；M1 未含 WED/NPU/PPE flowtable（M2/M3）。

## 6. M2 镜像（LuCI 中文 + 持久 overlay + flow offload 配置 + WiFi noscan + admin 登录）—— 22:16–22:31 已上机
> 依据：audit-4 addendum5（78/78 PASS）/addendum6（16 项 mock PASS、GO）；audit-5 addendum4（产物 PASS/条件 GO）/addendum5（16 项静态+mock PASS、GO）；N1–N6/B5 已修。设备刷前=原厂 A 槽（21:33 rollback 后；B=旧 WiFi 版 `568b3ece…`/`300133fd…`）；用户授权：直接 flash M2（"全部做好/审核到无 bug"）。
- **构建**：build8（`/tmp/x3_build8.log` RC=0，21:39）；DTS +rootfs_data@0x3000000+0x1500000；`99_x3_setup` +flow offload +admin 追加；wireless radio0 `noscan=1`；hotplug `30-x3-flowtable`；packer 断言 rootfs<0x3000000。产物：`KernelB.pad 45b80f88…`（KernelB.bin 3,797,756B `546c2832…`；dtb 7,648B `53e5131e…`；HDR2 total `0x39f2fc`/CRC `0xecc1eb5f`/FIT `0x39f1fc`/kernel@1 `0x1f4c`）、`RootfsB.pad 4eb1af15…`（RootfsB.bin `e227dd4e…`；rootfs 5,126,738B `30b0a1c9…`；total `0x4e3dc6`/off_strings `0x4e3bc4`/data `0x4e3a52`）；B tclinux_info `[0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52]`；`x3_verify_out.py` PASS。
- **刷写（22:16:45）**：`flash --reboot`（A 槽 stock 校验 OK；下载 sha 校验 OK；写 mtdblock7 5MiB 4.26s → mtd7ro=`45b80f88…` OK；写 mtdblock10 28MiB 20.67s → mtd10ro=`4eb1af15…` OK；flagB/flagA=`40e51ca7…`；A 槽 mtd3ro/mtd6ro 仍 stock）→ reboot。
- **首启（22:19）**：`postcheck --mode openwrt` **POSTCHECK PASS (16/16)**（`overlay ready: YES`）：
  * cmdline：`root=/dev/mtdblock9 ... bootflag=1 ... tclinux_info=0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a,0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52` ✓；
  * `/proc/mtd`：mtd11 `rootfs_data` 0x1500000、mtd12 `config` ✓；`mount`：`/dev/mtdblock11 /overlay jffs2` + `overlayfs:/overlay /`（首启同时有残留 `tmpfs /tmp/root`，正常）；`df -h /overlay` 21.0M/用 812K；
  * 首启 logread：`mount_root: no usable overlay filesystem found, using tmpfs overlay`（preinit）→ `no jffs2 marker found` → `performing overlay whiteout` → `synchronizing overlay` → `failed to sync jffs2 overlay`（无害：数据已由 `switch2jffs` 的 `cp -a /tmp/root/* /rom/overlay` 拷入；`/overlay/upper/etc/config/*`、`/etc/shadow`、`/etc/dropbear/authorized_keys` 均在；`/etc/uci-defaults` 视图为空=whiteout 生效，99_x3_setup 不会重跑）；`overlayfs: upper fs does not support tmpfile`（jffs2 上正常告警）；
  * `rpcd`：`root` `$p$root` + `admin` `$1$x3admin$…`（`grep -c "username 'admin'"`=1）；`shadow` root=`$1$x3salt$…`；`luci.main.lang=auto`、`luci.languages.zh_cn`；3 个 zh-cn `.lmo`；
  * **Web**：`GET /`=200（index 含 LuCI）；`GET /cgi-bin/luci/`=**403 + `x-luci-login-required: yes` + 登录页（含 `luci_username`）**（正常）；`ubus session login` root(f1ber) 与 admin(change-me-wifi) 均得 `ubus_rpc_session`；**HTTP 表单 POST `admin/change-me-wifi` → 302→200 管理页（4141B、cookie=1）**；带 `Accept-Language: zh-CN` 登录页含“登录”、管理页含“概览/状态”（中文 i18n 生效）；curl 实测 `admin/change-me-wifi` 登录后页面 4143B（LuCI/Overview/Status）。
  * **WiFi**：`iw dev phy0-ap0 info`：**ch9 40MHz（center1 2442）**（`noscan=1` 生效；M1 为 20MHz）；`phy1-ap0`：ch153 80MHz；txpower 20/28dBm；客户端：2.4G 2 台 authorized（`02:88…` -65dBm MCS7、`02:99…`）、5G 3 台 authorized（`02:66…` VHT80 NSS2 585Mbps、`02:77…` HE80 432Mbps、`02:55…` HE80 864.8Mbps）；`ip neigh` 见 192.168.1.63/.114 等；ping 网关 0.77ms、外网 19.7ms ✓。
  * **flow offload**：`firewall.@defaults[0].flow_offloading='1'`/`flow_offloading_hw='1'`；`nft list flowtables`：`flowtable ft { hook ingress priority filter; devices = { "lan1","lan2","lan3","lan4","phy0-ap0","phy1-ap0" }; flags offload; counter }` ✓（AP/桥接无 forward → 0 flow；硬件 PPE 仅路由/NAT 才可能生效，M2 未实测；AP 口 hw 需 WED=active→M3）；`dmesg`：`Starting PPE Initialization`/`PPE Initialization completed successfully`/`Setting CPU port for PPE 0, fport 1 to CDM1`。
- **M2 benchmark（22:29，HTTP GET 256MB，host→X3）**：4.58/4.66/4.56s → **55.9/54.9/56.1 MB/s（447/440/449 Mbps）**；CPU busy ≈ **0.91**（≈1.8 核；1 次 5.01s/51.1MB/s/0.908）；与 M1 同量级（M1 57.1MB/s/≈0.89 busy）→ 有线 endpoint 为 CPU 受限；stock A 同法 curl 32.0/33.4s → 8.0/7.7MB/s（64/61Mbps，CPU busy≈0.80）→ 观测到 OpenWrt 比原厂快 ~7×（工具不同：curl vs uclient-fetch；详见 benchmark.md）。
- **持久化验证（22:26–22:28）**：写入 `/etc/_m2marker` + `uci set system.@system[0].description='M2-persist-test'` → `sync; reboot` → **二次重启 postcheck 16/16**；`marker=M2PERSIST-…` 仍在、`desc=M2-persist-test`、`ip=192.168.1.13`、`admin count=1`、`root shadow=$1$x3salt$…` 全保留；`mount`：仅 `overlayfs:/overlay` + `/dev/mtdblock11 /overlay jffs2`（**无 `/tmp/root`**）；`df /overlay` 820K/21M；WiFi 仍 ch9 40MHz/ch153 80MHz、2+2 客户端 authorized；flowtable 同前；随后清除 marker/description 恢复原状。
- **当前状态（22:33）**：X3 = **M2 在 B 槽运行**（`192.168.1.13`；Web `admin`/`change-me-wifi` 或 `root`/`f1ber@dm!n334450`；SSH key；WiFi X3/X3_5G/change-me-wifi，2.4G HE40 40MHz、5G HE80 80MHz；持久 JFFS2 overlay）；A 槽原厂未动（mtd3ro/mtd6ro stock）；B 槽 = M2（`45b80f88…`/`4eb1af15…`）；回退 `rollback --reboot` 或串口 `fhbootflag set 0`。

## 7. M3a（fork 6.18.64：WED/NPU+TSO/LRO+thermal/cpufreq+OpenNPU v8+iperf3）—— 00:50 已上机；首启 30/30；**WiFi AP 失败**（→M3b 修复，见 §8）
> 依据：audit-m3-kernel PASS/GO（00:33）；audit-4 addendum7 PASS/GO（00:46）；audit-5 addendum6 镜像 PASS/GO（P1-A postcheck 已修；00:46）；用户"全部做好/审到无 bug"授权。
- **构建**：build7（`m3-work/logs/build9.log`? 实际 M3a=build7，00:15:04 RC=0）；产物 M3a：`KernelB.pad 98701b86…`/`RootfsB.pad 331f86fa…`/rootfs `4bd178a0…` 5,467,522/`KernelB.bin 1674a57a…`/`RootfsB.bin fd4b1884…`；dtb `6640028f…` 27,631；Image `52997093…`；tclinux B `[0x436f58,0x6d5c,0x42fe87,0xcc,0x536d82]`；备份 `m3-work/out-m3a-20261231/`。
- **刷写（00:48–00:50）**：M2→`rollback --outdir out --port 9010 --reboot`（flagA/B→`28c910a5…`=A）→ stock A 确认（`postcheck --mode auto`：4.4.115 2024）→ `flash --outdir out --port 9010 --reboot`（mtd7 4.3s→`98701b86…`；mtd10 20.9s→`331f86fa…`；flagA/B→`40e51ca7…`；A 槽 stock）→ reboot。
- **首启（00:52）**：`postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x536d82` → **POSTCHECK PASS (30/30)**（overlay ready YES；tclinux 匹配；NPU fw v8.0.0、NPU RX model3/port0、registered WED0/1、PPE Init 16896 entries、NPU debugfs、WED debugfs、thermal 35.6°C、cpufreq、iperf3、flowtable flags offload、无 Hardware flow offloading、Web admin/change-me-wifi 200 等）。
- **关键实机证据**：`Linux x3 6.18.64`；cmdline `root=/dev/mtdblock9 bootflag=1 tclinux_info=…,0x436f58,0x6d5c,0x42fe87,0xcc,0x536d82`；dmesg：`PPE Initialization completed successfully, FoE table at 0x83e00000, 16896 entries`、`registered WED0/1 (irq 42/43, WDMA 0x1fa06000/0x1fa06400)`、`airoha-npu 1e900000.npu: NPU fw version: v8.0.0`、`mt7915e 0000:01:00.0: Successfully retrieved PPE device`、`NPU RX: model 3, port 0, open-network PPE ingress`、`mt7915e_hif 0001:01:00.0 enabling`、`eeprom load fail, use default bin`（预期）；`/sys/kernel/debug/airoha_npu/status`: firmware v8.0.0(0x02000000), cores 4, wlan_irq0-5 45-50；rings RX 512×2；counters mbox 20/20/0 err；`wed0/wed1/{txinfo,regidx,regval}`；`mt76/npu_rx`: model 3 port 0 started 1 direct 1；overlay jffs2 21M 816K used；`flowtable ft devices lan1..4 flags offload`（AP 未加入因 WiFi 失败）；`free`: 331MB free；`mt7915e` + `mt7915e_hif` probe。
- **WiFi AP 失败（M3a 缺陷）**：`radio0/radio1 up=false pending=true`；`iw dev` 无 AP；客户端断；`wifi-scripts: Starting`/`Tearing down` 30s 循环、`Command failed: Request timed out`、`ubus wait_for wpa_supplicant`；客户端全部掉线；5G 客户端曾已连（用户设备）掉线。根因/修复见 §8 与 `M3_acceptance §10`、`patches-m3/wifi-ap-only/`。
- **LAN/SSH/Web/NPU 正常**：iperf3 LAN 冒烟（M3a）：forward X3→host 938.8Mbps（0 retrans，cpu 0.61）/reverse host→X3 725.2Mbps（125 retrans，cpu 0.84）；HTTP 64MB 34MB/s（受 WiFi-scripts 重试/负载 0.92 影响）。
- **回退路径**：M3a 运行态 SSH 正常；`rollback` 可用（led by M3b 流程验证）；A 槽 stock 未动。

## 8. M3b（M3 + WiFi AP 修复）—— 01:41 刷入；clean 首启 33/33；WiFi/NPU/flowtable 实测通过；二次重启 33/33
> 依据：audit-m3-kernel addendum（01:33 GO）、audit-4 addendum8（01:31 PASS/GO）、audit-5 addendum7（01:41 GO，01:43–01:46 实机首启独立复核 GO）。用户授权"全部做好/审到无 bug"。
- **产物（out/ 当前 = M3b）**：`KernelB.bin 4,419,672 9230446a…`；`KernelB.pad 68cdc9fe…`；`RootfsB.bin 5,468,378 46efd506…`；`RootfsB.pad 99037330…`；rootfs `14ce0b10…` 5,467,494；Image `52997093…`；dtb `6640028f…` 27,631；manifest `0c2b3525…`（149 包）；B tclinux `[0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66]`；HDR2 total `0x437058`/CRC `0x6c74e113`/FIT `0x436f58`/koff `0x6d5c`/klen `0x42fe87`；RootfsB total `0x5370da`/off_strings `0x536ed8`/data `0x536d66`；`x3_verify_out` PASS；`out` 6/6、`out/build` 11/11；M2 备份 `out-m2-20261230/`；M3a 备份 `m3-work/out-m3a-20261231/`；补丁 `patches-m3/wifi-ap-only/`。
- **回滚 A（01:34）**：M3a 运行态 `rollback --outdir out --port 9010 --reboot`（SSH 两阶段；flagA/B→`28c910a5…`）→ `postcheck --mode auto` → stock A 2024 ✓（M3a 运行态 mtd10ro 因 rootfs_data 重叠不等于 pad，正常）。
- **刷写 M3b（01:41:11）**：`flash --outdir out --port 9010 --reboot`（A 槽 stock 校验；下载 `68cdc9fe…`/`99037330…`；mtd7 5MiB→`68cdc9fe…` OK；mtd10 28MiB 20.9s→`99037330…` OK；flagB/flagA→`40e51ca7…`；A 槽 untouched）→ reboot。
- **clean 首启（01:44）**：`postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66` → **POSTCHECK PASS (33/33)**（overlay ready YES；tclinux 新值；Web admin 200 len=4138；NPU fw v8.0.0/NPU RX/registered WED/PPE `not-triggered`/flowtable flags offload/无 Hardware flow offloading/NPU+WED debugfs/thermal 38.7°C/cpufreq/iperf3；**WiFi APs phy0-ap0+phy1-ap0；2.4G 40MHz/5G 80MHz；hostapd ubus=1**）。
- **WiFi 实测（clean M3b）**：`ps`：`ujail ... -C wpad.json -c -A 7 -- /usr/sbin/hostapd -s -g /var/run/hostapd/global`（root）+ hostapd，**无 wpa_supplicant**；`ubus list`：hostapd/hostapd-auth/hostapd.phy0-ap0/hostapd.phy1-ap0；`radio0/radio1 up=true pending=false`；`iw dev`：phy0-ap0 ch9 40MHz HE40 SSID X3 BSSID `f0:11:22:33:44:60`；phy1-ap0 ch153 80MHz HE80 SSID X3_5G `f0:11:22:33:44:68`；客户端自动重连：2.4G 2 台（`02:88…` -66dBm MCS7、`02:99…` -72dBm MCS7；`EAPOL-4WAY-HS-COMPLETED`）；5G 2 台（`02:44…` 864.8Mbps HE80 NSS2、`02:66…` 585Mbps VHT80 NSS2）；`02:55…` 因 inactivity 断开（正常）；ping 网关 0.86ms、外网 17.9ms；`logread` 无 `ubus wait_for`/`Request timed out`/`Permission denied` 循环。
- **flowtable/NPU**：`nft list flowtables`：`flowtable ft { devices = { lan1..4, phy0-ap0, phy0-ap0.sta*, phy1-ap0, phy1-ap0.sta* }; flags offload }`（**AP 口与 WED STA netdev 已进 hw flowtable**；无 `Hardware flow offloading` 回退）；`mt76/npu_rx`：`model 3 port 0 started 1 direct 1`；band0（2.4G）packets 488→511→964、band1（5G）packets 26,563→29,299（**NPU RX 实际处理客户端流量**）；`/sys/kernel/debug/airoha_npu/status` firmware v8.0.0/cores 4；counters mbox 51/51/0 err；`ppe/bind` 0 行（AP/桥接无 forward，正常）；`wed0/wed1` debugfs 存在；`wed1/txinfo` 空（AP 桥接无路由流）。
- **M3b 基准（01:50–01:52，`bench/bench_openwrt_015232.json`）**：HTTP GET 256MB×3：6.31/6.11/5.02s → **40.6/41.9/51.0 MB/s（324.6/335.2/408.0 Mbps）**，CPU busy 0.89/0.89/0.87；**iperf3 forward（X3→host）20s×3：941.0/941.0/941.1 Mbps，0 retrans，CPU 0.63/0.65/0.63**（≈线速 1Gbps）；**iperf3 reverse（host→X3）20s×3：826.9/751.3/787.7 Mbps，retrans 1094/513/960，CPU 0.89/0.82/0.82**。注：M3b HTTP 比 M2（55–56MB/s）低（uclient-fetch 单流 CPU 受限 + 波动；iperf3 证明 LAN 线速 ~941Mbps）；M2 无 iperf3；stock curl 8MB/s；M3a 冒烟（938.8/725.2）受 WiFi 重试负载干扰。
- **二次重启（01:53–01:55）**：写 `/etc/_m3bmarker` + `uci set system.@system[0].description='M3b-persist'` → reboot → **postcheck 33/33**；overlay 仅 `overlayfs:/overlay`+jffs2（无 /tmp/root）；`/overlay` 824K/21M；WiFi 仍 up（2.4G 2 台、5G 1 台；`02:44…` 648.5Mbps HE80）；`npu_rx` band0 packets 964（继续增长）；flowtable 同前；hostapd root、无 wpa；logread 无 timed out/Permission denied/Hardware flow offloading/oops；marker/desc/admin=1/root shadow/wpad sha `f0d076ce…`/mac80211 sha `26214fec…` 全保留；随后清除 marker/description 恢复原状。
- **当前状态（01:56）**：X3 = **M3b 在 B 槽运行**（`192.168.1.13`；Web admin/change-me-wifi 或 root/f1ber；SSH key；WiFi X3/X3_5G/change-me-wifi，2.4G HE40 40MHz、5G HE80 80MHz；持久 JFFS2 overlay；NPU RX/WED 已起；flowtable 含 AP+sta 端口 flags offload）；A 槽原厂未动（mtd3ro/mtd6ro stock）；B 槽=M3b（`68cdc9fe…`/`99037330…`）；回退 `rollback --reboot` 或串口 `fhbootflag set 0`；M2 备份 `out-m2-20261230/`（9012 服务）；M3a 备份 `m3-work/out-m3a-20261231/`。
- **未实测/限制**：路由/NAT 模式下 PPE/WED/NPU 首流加速（需用户配合：临时路由模式 + 有线笔记本接 lan1 作客户端/恢复通道；AP/桥接 0 flow 属正常）；受控客户端 WiFi 吞吐（无受控 WiFi 客户端；仅 station 速率/关联/上网/NPU RX 计数）；UART 20MHz 未实测；STA/mesh/adhoc 不可用（AP-only 镜像；勿配）；hostapd 以 uid0+3 caps+no_new_privs、无 namespace 在 ujail 内运行（记录；家用 AP-only 可接受）；`airoha_qdma_wr` 魔数已实测 LAN/iperf3/AP 正常（降级）。

## 9. M3c（WiFi 性能修复：npu_rx=0 + 原厂 EEPROM + 160MHz）刷写与验收（2026-12-31 11:07–11:19；**成功**）
> 原始输出：`reports/raw/m3c_rollback.log`、`m3c_stock_postcheck.log`、`m3c_flash.log`、`m3c_postcheck1.log`、`m3c_postcheck2.log`、`m3c_manual1.log`、`m3c_wifi_host_bench.log`、`m3c_wifi_telemetry.txt`、`m3c_wifi_cpu_sample.txt`。审计：`audit_m3c_image.md`（轮1 NO-GO P0 权限 0700 → rebuild #2 → 轮2 GO）、`audit_m3c_flash.md`（轮2 GO）、`audit_m3c_wifi.md`（轮2 GO）；刷前 `postcheck` 当前测试 overlay = 32/33（仅 params: wed=N，预期）。
- **11:07:45 rollback**（`rollback --outdir out --port 9010 --reboot`）：stage1/2 `250e4347…`/`28c910a5…` 读回 OK；`flagA/B` → A；等 ~82s；**11:09:09 stock A**：`auto-detect: port 80 open -> stock`；`Linux version 4.4.115 … 2024-04-30 … 2024`；`POSTCHECK stock: A slot (原厂 2024)` OK（telnet 自动重开）。
- **11:09:34 flash M3c**（`flash --outdir out --port 9010 --reboot`）：A 槽校验 mtd3/mtd6 OK；下载 sha：`KernelB.pad 8a50f533…`、`RootfsB.pad cf281bfd…`、`flag-B c5f38437…`、`flag-A 250e4347…`；mtd7 5,242,880B `4.22s` → `mtd7ro=8a50f533…` OK；mtd10 29,360,128B `20.64s` → `mtd10ro=cf281bfd…` OK；flagB/flagA 各 512B → `40e51ca7…` OK；**ALL WRITES VERIFIED: KernelB + RootfsB + flagA/flagB = B slot; A slot untouched**；`reboot issued; M3c: wait >=140-150s …`。
- **等 155s**（5G ch36 HE160 DFS CAC 60s；2.4G/SSH 更早）。
- **11:13:15 clean 首启 `postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ca` → PASS 33/33**（`cmdline tclinux_info B expect 0x…,0x5766ca` PASS；`persistent overlay (overlayfs:/overlay + jffs2)` PASS；LuCI root/admin/HTTP form 200 PASS；`M3 mt7915e params (npu_rx=N; wed_enable=Y) wed=Y npu_rx=N` PASS；`M3 NPU RX init (npu_rx=0: model/NPU RX log only)` PASS；`WiFi APs up phy0-ap0,phy1-ap0`、`WiFi widths 2.4G=40MHz 5G=160MHz` PASS；flowtable ft flags offload PASS）。
- **11:13:38 人工核对（`m3c_manual1.log`）**：`uname 6.18.64`；cmdline B `…,0xcc,0x5766ca`；`mt7915e.ko sha acf62b82…`；`mt7916_eeprom.bin md5 606fa754…`；`/sys/module/mt7915e/parameters/npu_rx` = `-r--r--r--`（0444）、`npu_rx=N`、`wed_enable=Y`；`npu_rx` debugfs `model 3 port 0 started 0 direct 1`，interrupts/descriptors/packets **0**；5G `ch36 160MHz center1 5250 txpower 23dBm`、2.4G `ch9 40MHz 20dBm`；`txpower_sku` 非空（ch36 表 37…）；`dmesg`：`NPU fw version v8.0.0`、`NPU RX: model 3`、`registered WED0/WED1`、`eeprom load fail, use default bin`（正常回退）；**`ps`：ubusd = uid `ubus`（728/801，P0 已关）、ntpd = uid `ntp`、dnsmasq = uid `dnsmasq`、hostapd root-in-ujail、dropbear/uhttpd；无 wpa_supplicant**；`authorized_keys` 1 行新 key；`/www`、`/tmp` 无测试残留；`mtd7ro 8a50f533…`、`mtd1ro/2ro 40e51ca7…`、`mtd3ro e4df7f7d…/mtd6ro f9891045…`（A 槽 stock 未动）；无 oops；thermal 41.8°C、cpufreq 800MHz–1GHz、load ~0.6；flowtable `ft` devices incl `phy0-ap0/phy1-ap0/.sta*` + `flags offload`、无 `Hardware flow offloading`。
- **WiFi 实测（M3c clean 首启；平板小米 Pad 6S；5G 160MHz 2401Mbps；RSSI -24~-25dBm；经主机 9013；256/48MB）**：11:14:25 **594.1 / 258.6**；11:15:00 **573.1 / 304.3**；11:15:18 **572.9 / 321.7**（`auto_down/auto_up`；server 稳态 up 348/434/475 Mbit；`m3c_wifi_host_bench.log`）。
- **11:15:32 二次重启**（写 `/etc/_m3cmarker` + `uci description=M3c-persist`）→ 等 155s → **11:18 二次 `postcheck` PASS 33/33**（overlay/persistent、tclinux、params wed=Y/npu_rx=N、NPU RX init、WiFi APs/160MHz、LuCI 等）；持久化：marker/desc、`mt7915e.ko acf62b82…`、eeprom 606fa754…、`npu_rx=N/wed=Y`（0444）、`npu_rx` debugfs started 0、5G ch36 160MHz、`ubusd uid ubus`、`ntpd uid ntp`、`dnsmasq uid dnsmasq`、admin=1、authorized_keys 1 行新 key、root hash `$1$x3salt$…`、`mtd7ro 8a50f533…`、`mtd1ro/2ro 40e51ca7…`、无 oops。标记已清除（`/etc/_m3cmarker` 删除、desc 清空）。
- **二次重启后 WiFi 实测**：11:18:45 **597.0 / 268.8**（经主机；平板 2401Mbps 160MHz）。
- **M3c 刷后结果汇总**：**clean 首启 33/33、二次重启 33/33**；WiFi 经主机（平板，160MHz）**下行 572.9–597.0Mbps / 上行 258.6–321.7Mbps**（4 轮；修前 26–31 上行 → 约 8–12×；本地 > 宽带上行 200）；AP 模式下行上限 ~465–597（CPU 发送；不切路由模式，故不达原厂 ~900）；5G 160MHz 冷启动 5G AP ~100–115s（DFS CAC 60s）；A 槽 stock 未动。
- **未复测（如实）**：iPhone 修后本地/联通 App（请用户 App 复测；预期下行 ~550–600、上行 ~200 ISP 上限）；2.4G 修后上行；互联网 App 实测；网络仅 2.4G/5G 基本连通已由 postcheck+平板验证。路由/NAT PPE/WED 仍未测（用户不切路由模式）。

## 10. M3d（M3c + MaoFan 主题 + tc/内核 tc 模块）刷写与验收（2026-12-31 13:5x–14:12；**成功**）
- **13:5x rollback**（`rollback --outdir out --port 9010 --reboot`）：flag 回 A（`250e4347…`/`28c910a5…` 读回 OK）；等 95s；`postcheck --mode auto` → **stock A 2024** OK。
- **14:0x flash M3d**（`flash --outdir m3-work/m3d/pack --port 9010 --reboot`）：mtd7 `8ed42ddb240191c602015352e843f40ebb38fbfa62f7e8d966321c91863d0d4e` OK（KernelB.pad）、mtd10 `99ae87f2932d8549e3cd3532576760828f4e4944f3477cb0b560b4f77ed9138d` OK（RootfsB.pad）、flagB/flagA `40e51ca7…` OK、A 槽 mtd3/mtd6 未动、`ALL WRITES VERIFIED`；等 165s。
- **clean 首启 `postcheck --mode openwrt --tclinux 0x43cb68,0x6d5c,0x435a97,0xcc,0x5c9672` → PASS 33/33**（含 `wed=Y npu_rx=N`、5G 160MHz、tclinux 新值、LuCI root/admin/form、overlay+jffs2、flowtable flags offload 等）。
- **人工核对**：`/etc/config/luci` `mediaurlbase=/luci-static/maofan`、`themes.Maofan`；`/etc/config/maofan interval=5`；collector 运行；`/usr/sbin/tc` 可运行（`tc -V` = iproute2-6.1.0）；`/lib/modules/6.18.64/{act_mirred,cls_flower,sch_ingress}.ko` 存在；无 `x3-l2offload`；`/root`、`/www` 无测试残留（重刷清 overlay）；`mt7915e.ko acf62b82…`、`mt7916_eeprom.bin 606fa754…`、`npu_rx=N/wed=Y`、5G ch36 160MHz / 2.4G ch9 40MHz；无 oops；thermal 43.0–43.7°C。
- **14:0x 二次重启**（marker `/etc/_m3dmarker` + `uci description=M3d-persist`）→ 等 165s → **二次 `postcheck` PASS 33/33**；持久化：marker/desc、MaoFan 主题与 interval、tc、collector、ko/eeprom、params、信道；marker/desc 已清。
- **吞吐（iperf3，AP 桥接，160MHz，经主机）**：下行 499–637（典型 500–550）/ 上行 485–596；2.4G 下行 241 / 上行 287；本机 X3→平板 599–612。MaoFan HTTP/静态/ubus 正常；collector 空闲 CPU +5–8%（interval 3→5）。
- **结果汇总**：**clean 首启 33/33、二次重启 33/33**；MaoFan 主题生效；tc+内核模块就绪（L2 offload 试验无效，守护未发布）；AP 模式下行仍 ~500–640，900 未达成（根因与验证见 `benchmark.md §9`、`M3_acceptance.md §15`）。
- **未复测（如实）**：iPhone/联通 App；MaoFan 仪表盘人眼观感；router-mode 已还原为临时测试；`wed=0` 组合未再测。

## 11. M3e（M3d + 组网 + RX 合并 + L2 绑定修复）刷写与验收（2026-12-31 16:20–16:50；**成功**）

- 16:20–16:24：两轮审核 GO 后按 `audit_m3e_flash_r2.md` §5 执行：9010 → `m3-work/m3e/pack`；`tools/x3_flash.py rollback --outdir out --port 9010 --reboot`（M3d→stock A，flagA/B→`28c910a5…` 读回 OK）；等 105s，原厂在 **192.168.1.14**（http 200；`ip neigh` MAC f0:11:22:33:44:50）。
- 16:24：`/tmp/x3f14/x3_flash.py flash --outdir m3-work/m3e/pack --port 9010 --reboot`：`A slot intact (mtd3/mtd6 sha OK)`；下载 KernelB.pad `71409a4f…`、RootfsB.pad `fcadef48…`、flag-B `c5f38437…`、flag-A `250e4347…`；mtd7ro/mtd10ro/flagB/flagA 读回全 OK；`ALL WRITES VERIFIED: … B slot; A slot untouched`；reboot。
- 16:27：等 165s → `postcheck --mode openwrt --tclinux 0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba` → **POSTCHECK PASS (41/41)**（33 + 8 M3e 项；`/root` 空、`x3l2dbg`=0、2 AP、hostapd+wpa_supplicant ubus、`wed_enable=Y npu_rx=N`、5G ch36 160MHz）。
- 16:27–16:36：组网验收（详见 `M3_acceptance.md §16`）：RX 合并 irq36 2.9k/s（M3d 6.8–11.1k/s）；吞吐 404–570/593–622；访客 4 BSS；STA 2.4G 关联光猫 + wwan DHCP；`wwan-off` 清理；`x3-mode router --wan-admin` → 192.168.2.1/192.168.1.13、DHCP、NAT 275Mbps、`confirm`、`ap` 恢复。
- 16:36–16:45：**自动回退测试**：`x3-mode router`（不 confirm）→ 5 分钟未确认 → `bootcheck` 恢复 `/root/x3-mode-backup.tar` 并重启 → 回到 AP（见下）。
- 16:4x：二次重启后 postcheck 41/41 复核（见下）；`/root` 清理（删测试用 backup tar）；最终态 = M3e AP（2 AP、guest disabled、无 STA、pending=no）。

## 12. M3f（900 修复）刷写与验收（2027-01-01 02:0x–02:5x；**成功**）
- 实验序（同一晚，均 rollback→flash→postcheck 41/41→测试）：m3u（ht0 槽）→ m3v（调试打印）→ m3w（NPU-64B 回退修复；flow 绑定到 V）→ m3y（RX 帧/哈希取证）→（用户重启恢复被清 STAG_EN 弄断的 LAN）→ **m3z（+ethertype 走查表 +FLOW_CFG；首次命中：934/935/930）** → **m3f（清理版：剥掉调试/旋钮；稳态 941/942/941）**。
- **M3f 刷写**：`x3_flash.py rollback --outdir out`（回 A 原厂，105s）→ `/tmp/x3f14/x3_flash.py flash --outdir m3-work/m3f-900/pack --port 9010 --reboot`（ALL WRITES VERIFIED: KernelB+RootfsB+flagA/flagB = B；A 槽不动）→ `postcheck --mode openwrt --tclinux 0x453ab0,0x6d5c,0x44c9de,0xcc,0x5ca3ba` → **POSTCHECK PASS (41/41)**。
- **验收**：3 轮 iperf3 -R（三轮末 3 窗：942/941/942、941/940/941、942/942/938；见 `benchmark.md §11`、`M3_acceptance.md §19`）；flows=BND IPv4 5T at ht0 槽；irq36 1400–2282/s；测试后已删 tc 规则/清 /tmp；`/root` 空；`out/` 与存档同步。
- **注意**：本轮中途一次测试清了 GDM1 `STAG_EN`（0x510 0x7→0x6）把 LAN 弄断（主机/SSH 不可达；设备仍在线），请用户**断电重启**恢复（S7 自动回 0x7）后继续；教训：不要动 GDM ingress STAG 位。

## 13. m3g（VFP 尝试，无效）与 M3h（控制台：IPv6 + NAT/公网 IPv4）—— 2027-01-01 03:2x–04:0x
- **m3g**：内核开 `CONFIG_VFP=y / CONFIG_VFPv3 / CONFIG_NEON`（kbuild26；Image `2e3b1dfe…` 14,780,032B）→ rollback → flash → postcheck 41/41 → 启动 `dmesg`：**`VFP support v0.3: not present`** → `/usr/libexec/maofan-stun` 仍 SIGILL → **VFP 路线无效**（X3 的 CPU 无可用 VFP）。
- **m3h**：内核回退 M3f（b8786a1b）；rootfs = m3e-rootfs + `/etc/sysctl.d/80-x3-ipv6.conf`（accept_ra=2）+ `/usr/lib/ucode/socket.so`（ucode-mod-socket，软浮点编译）→ rollback → flash（ALL WRITES VERIFIED）→ **postcheck 41/41**。验证：IPv6 GUA ✓、`accept_ra=2` ✓；`ubus call maofan nat_start` → `type=full-cone`、`public_ip=203.0.113.103` ✓；snapshot ipv6 ✓。设备保持 M3h。


## 14. M3i（2027-01-01 04:2x–05:0x）：第一轮全面审核修复 —— 历史（已被后续版本取代）
- **04:1x 起**：5 个审核子代理（image/code/docs/runtime/gaps）读 M3f/M3h 全部交付物 + 设备只读取证；**P0 实锤**：`cat ppe/{bind,entries,raw}` 在 M3f/M3h 必 panic 重启（两次误触：19:56:26 = gaps `head -c 800 ppe/bind`；19:58:40 = runtime `head -20 ppe/entries`）。
- **04:19–04:27**：内核修复（P0 read 越界 + P1-1 护栏 + P1-2 重绑 + P2-1 ht0 语义 + P1-4 per-SoC + P2-4 regs + P2-6/9 + P3-1/2）→ kbuild27 → Image `4cfef489…`；rootfs = m3h + 删 maofan-stun + strip socket.so + iface hotplug（`m3i-rootfs` 937 文件）→ `m3i/root.squashfs d8cb525f…` → pack（KernelB `b7927784…`、five `0x453558,0x6d5c,0x44c488,0xcc,0x5c6a3a`）→ **flash M3i#1（04:2x-04:33；postcheck 41/41）**。
- **04:34–04:36 M3i#1 测试**：debugfs 三文件读 ✓ 不重启；ht0 绑定 ✓（`flows hash=0018`、`entries 00018 BND`）；**重绑首测失败**（第二跑 404 = CPU：修复漏了恢复 BIND 状态，提交的条目 state=INV）→ 修（`e->data.ib1` 显式置 BIND + find_bound_flow 不再跳过 hash=0xffff 流）。
- **04:38 kbuild28** → Image `ad0e5264…` → pack（KernelB `f97b31e9…`、five `0x454560,0x6d5c,0x44d48f,0xcc,0x5c6a3a`）→ **04:39 rollback 回 A 槽 → 设备离线（.13/.14 无响应 ~20 分钟）→ 用户断电重启 → 原厂 A 槽正常（.14 http 200）**。
- **05:04–05:06:56**：从 A 槽 `x3f14/x3_flash.py flash`（m3i-fix/pack）→ ALL WRITES VERIFIED → **postcheck 41/41**。
- **M3i 终验（05:08–05:20）**：debugfs ✓、regs 回读 = stock ✓（L2B/ETYPE/ETBL/GLO/FLOW/TB_CFG/TB_BASE）、30s 900（均值 802，末 3 窗 930/944/941）、24s 重绑（均值 933，稳态 941×3，`entries 00018 BND` ✓）、IPv6/NAT ✓、`/root` 空 / tc 清理 / 模块 rmmod / dmesg 干净 ✓。**设备保持 M3i**。
- **事故/教训**：① 审核中 `head -c 800 ppe/bind` / `head -20 ppe/entries` 均触发 P0 重启（`head` 无效）；② 04:39 rollback 后 A 槽暖重启未起来（未复现；断电重启可恢复）→ 流程改为“rollback 后 105s 未见 .14 就先断电重启再 flash”。

## 15. M3j（2027-01-01 10:0x–14:0x，v1→v6 六次 B 槽刷入）：互联网下行自动 offload（x3-offloadd）—— 历史（已被后续版本取代）

- **背景/目标**：用户「原厂互联网也能 900」；移植版 146.08/145.92（全球网测）；上行要 200。
- **做法**：ucode 守护 `x3-offloadd`（AF_PACKET 嗅探 eth0 → 学 IPv4 TCP 下行 5 元组 → 门控（同 STA ≥2 bulk 流）→ 自动 tc-flower 规则 → mirred redirect 到 AP 口 → 驱动绑 FOE）；rootfs 加 `/usr/sbin/x3-offloadd` + `/etc/init.d/x3-offloadd`（S96）+ S96 链接；内核不变。
- **开发/排查过程（要点）**：① 设备 M3i 上先 `/tmp` 跑守护：踩两个 ucode 坑（AF_PACKET `bind` 必须带 `family:17`+`address`，否则静默失败；`hexdec()` 返回字节串不是整数→`raw_mac` 用 `hexdec(s,':')`）；② 量化：本地单流 offload 900 正常；互联网 8 流 offload 稳态 ~1000（CPU 基线 ~480）；**互联网单流 offload 坍缩**（88–280，删规则即恢复）；③ 回原厂 A 槽 dump FOE（11:0x）对照：原厂双向条目+出口字段见 `M3_acceptance §22.3`；④ 结论：先门控（单流不卸载），多流卸载。
- **刷写（v1→v6）**：v1（11:33，无 ACTIVE_WINDOW）→ v2（12:5x，`ACTIVE_WINDOW=10`→审核后 20）→ v3（13:4x，源 MAC 进 key）→ v5（13:4x，hex 流 key + 8MB 捕获缓冲）→ **v6（13:48 首启/13:58 重打包；第二轮审核代码修复）**。每次：rollback（回 stock A）→ `/tmp/x3f14/x3_flash.py flash --outdir m3-work/m3j/pack --port 9010 --reboot`（ALL WRITES VERIFIED；A 槽未动）→ ~150s 后 `postcheck --mode openwrt --tclinux 0x454560,0x6d5c,0x44d48f,0xcc,0x5c572a` → **POSTCHECK PASS (41/41)**（`reports/raw/m3j_postcheck.txt`）。v6 pads：KernelB.pad `a311ce09…`、RootfsB.pad `3f5c1646…`；各版值见 `M3_acceptance.md §22.5` 版本表。
- **验收（v6 终版）**：见 `M3_acceptance §22`（§22.6/§22.7）：IPv4 单流（无其它 bulk 流）0 规则 111–384/平均 262；8 流 214 789 858 935 953 1000 943 947 941 1008 936 958/平均 797（9 filter、BND=9）；2 流长流 50s 1000–1200（~20s 自动重装）；上行 174–180；本地 900（仅 pref 1）715–812；空闲 rules=0/BND=0（`m3j_state.txt`）；**IPv6 不 offload**（124–133/306–338）；IPv6 GUA/NAT ✓；/root 空；dmesg 2 行已知。
- **设备最终状态**：M3j 在 B 槽（kernel Image ad0e5264、five 0x454560,0x6d5c,0x44d48f,0xcc,0x5c572a），A 槽原厂未动，postcheck 41/41。
- **遗留**：单流坍缩根因；UDP/IPv6 offload；路由模式实测；见 §22.3。


## 16. M3k（2027-01-01 15:2x）：C 版守护 + UDP offload + 自愈/稳定性加固（历史）

- **动机**：v6 的 ucode 守护在 CPU 路径上有 ~20–25% 帧解析开销（本地单流 260 vs 无守护基线）；UDP/QUIC 完全不 offload；单流 TCP 坍缩仅靠门控规避；故障自愈只有启动 sweep。
- **改动**：`x3-offloadd` 重写为 C（静态 ARM，78,632B `5945c881…`）：AF_PACKET + SO_RCVBUFFORCE 8MB + MSG_DONTWAIT 批量 drain；tick 200ms；IPv4 TCP/UDP 解析；TCP 门控 ≥2 活跃 bulk 流、UDP `MIN_UDP=1`；ttl 60s / 20s 活性窗 / 失败重试 / evict / MAX_FLOWS 2048 / 短流 GC 60s；`reconcile` 60s 对账自愈；`tc` execv（无 shell）；`CLOCK_MONOTONIC`；init 改为 `procd command /usr/sbin/x3-offloadd`、stop 等退出 ≤6s 再 sweep。
- **刷写（两次）**：① **首版 15:2x**：rollback→stock→flash（pads `d9bd8b7c…`/`3df427a7…`；five `0x5cc8be`）→ postcheck 41/41（`raw/m3k_postcheck_v1.txt`）→ 在首版上做 bench/UDP/soak/故障/重启（`raw/m3k_bench.txt`、`raw/m3k_stability.txt §1–§3`）。② 审核修复后 **终版 16:1x**：rollback→stock→`x3f14/x3_flash.py flash --outdir m3-work/m3k/pack --port 9010 --reboot`（ALL WRITES VERIFIED；pads `7df3dd00…`/`715edec1…`）→ `postcheck --tclinux 0x454560,0x6d5c,0x44d48f,0xcc,0x5cc9fa` → **POSTCHECK PASS (41/41)**（`raw/m3k_postcheck.txt`）→ 终版补充验证（`raw/m3k_stability.txt §6`）。
- **验收**：见 `M3_acceptance §23`（性能表、UDP、稳定性）。`raw/m3k_bench.txt`、`raw/m3k_stability.txt`。
- **设备最终状态**：M3k 在 B 槽；守护 C 二进制自启；空闲 `rules=0/BND=0`；IPv6 GUA/NAT ✓；/root 空。

## 17. M3l（2027-01-01 17:2x 首版 / 18:1x 终版）：9 项问题收口 + 审核修复 —— 历史（已被后续版本取代）

- **改动**：= M3k 运行时 + 守护 v3（single 守卫/diag/`/etc/x3-offloadd.conf`）+ `x3-ipv6` + `x3-wifi24` + 文档/脚本 + `release/M3l/`；内核未改（M3i Image）。
- **刷写（两次）**：① 首版 17:2x（pads `83ec228b…`/`3e8abdfc…`；five `0x5cd726`）→ postcheck 41/41。② 审核修复后 **终版 18:1x**：rollback→stock→`x3f14/x3_flash.py flash --outdir m3-work/m3m/pack --port 9010 --reboot`（ALL WRITES VERIFIED；pads `048e7809…`/`9dfe03bb…`）→ `postcheck --tclinux 0x454560,0x6d5c,0x44d48f,0xcc,0x5cd836` → **POSTCHECK PASS (41/41)**（`raw/m3l_postcheck.txt`）。
- **验收/证据**：`M3_acceptance §24`；`raw/m3l_bench.txt`、`raw/m3l_tests.txt`、`raw/m3l_ipv6_wifi24.txt`。
- **设备状态**：B 槽 M3l 终版；守护 `9583cd7a…`（`start … aps=phy1-ap0`（开机 5G only）→ +90s `2.4G radio0 up` → 双 AP）；`min_tcp=2 single=0 diag=0`；空闲 `rules=0/BND=0`；`/root` 空。

## 18. M4（2027-01-01 15:1x 首刷；2027-01-02 01:5x 终版）：IPv6 offload + keepalive 副本丢弃 + RA 修复 —— 历史（已被后续版本取代）

- **改动**：内核换 `m4-kernel.patch`（IPv6_5T 布局/哈希/绑定 + keepalive 副本丢弃；`Image 310b71b7…`）→ `KernelB.bin 4,550,660 b6340fb2…`/pad `a4b21d97…`；rootfs = m4-rootfs（基于 m3m-rootfs）+ `x3-offloadd` v5（IPv6 学习/规则 `e823b767…`）+ `x3-ipv6 bridge-ra`（RA 竞争修复）+ `/etc/config/dhcp` ra/dhcpv6 disabled → `RootfsB.bin 6,088,102 d6ab8ac5…`/pad `97ac35d0…`；five `0x456f04,0x6d5c,0x44fe32,0xcc,0x5ce232`。
- **过程**：M3o（仅 IPv6 offload 内核）→ M3p（+keepalive 丢弃）→ M3q（+egress A/B 参数，已验证无效后清理）→ M3r（IPv6 守护 + RA 修复，rootfs 首次打包失败未写入）→ **M4**（清理参数/打印 + 最终 rootfs；15:1x rollback→原厂→flash B 槽）。`ALL WRITES VERIFIED`；`postcheck 41/41`。
- **验收**：`M3_acceptance §25`；`raw/m4_breakthrough.txt`。本地 IPv6 单流 407→913–919；公网 IPv6 8 流 CPU 逐秒均 725 → HW 逐秒均 936（HW 稳态 ~1006，+29%）；IPv4 8 流均 888（稳态 ~1005–1025）；本地 -P1 380 / -P4 894；重启×2（ra=disabled/daemon=1/sha e823b767）；kill -9→procd 9s 拉起；stray pref 230 65s 内 reconcile；wifi reload 恢复。
- **审核修复后重建重刷**：`#1 00:32 five 0x45797c,…,0x5ce196` → `#2 00:40 five …,0x5ce1a2`（修 `USE_PROCD=0`）→ `#3 01:0x five 0x456194,0x6d5c,0x44f0c1,0xcc,0x5ce1e2`（历史构建 #3，见 `§25.10`）→ **`#4 01:5x 终版 five 0x456f04,0x6d5c,0x44fe32,0xcc,0x5ce232`**（非 7523 V2 恢复 `TB_ENTRY_SIZE`、debugfs `smac_id/pppoe` 显示、守护 IPv6 L4 8B/截断跳过/read EINTR、`x3-ipv6` `nft -f` 原子批次，见 `§25.11`）。终版 `postcheck 41/41`。
- **设备状态**：B 槽 M4 终版；守护 v5 自启（`min_tcp=2 single=0 diag=0`）；`x3_ipv6_offload=1`、`x3_ipv6_smac_id=16`、`x3_drop_ka=1`；`ra=disabled`（上游 RA 直通）；`x3-ipv6 mode=on`；空闲 `rules=0`（无平板流量时）/`/root` 空。
- **终版复测（#4，01:5x 刷入后）**：`postcheck 41/41`（等 2.4G 延迟后）；`x3-ipv6 prefer4`/`on` → `rules=4 mode=prefer4` / `rules=0 mode=on`；`ra=disabled`；`daemon=e823b767…`、`x3-ipv6=b3cf8bed…`；debugfs IPv6 显示 `smac_id=16/pppoe=0`（无假 MAC）；重启/崩溃/守卫/UDP/STA churn/76s 长流等平板侧复测全部完成（见 `M3_acceptance §25.10`/`§25.11`、`raw/m4_fix_verify.txt`、`raw/m4_final_state.txt`）。

## 19. M5（2027-01-02 03:2x–03:4x）：单流 TCP 默认 offload + 抗抖动守卫 —— 历史（已被 M6 取代）

- **背景**：M4 交付后继续攻坚单流坍缩/UDP 丢包：发现二者主因在测试源拥塞/默认门控与测试端 socket 缓冲；链路干净时单流 HW 663 vs CPU 464（USTC）、802 vs 461（本地），UDP HW 940/1% vs CPU 840/11%（v4 950M）。据此把默认改为 `min_tcp=1` + 抗抖动守卫 `single=1`（`collapse_mbps=120 collapse_secs=3`），并去掉已装规则 20s 拆装、pref 满淘汰健康流两处自残逻辑。
- **刷写记录**：
  - #1（03:2x 候选，five `0x456890,0x6d5c,0x44f7bf,0xcc,0x5ce1e6`，daemon v6.2 `42f33889…`）：`rollback→原厂→flash`，`ALL WRITES VERIFIED`，`postcheck 41/41`；随后 `m5_audit_code_round1.md` 审出 P2×2/P3×2/P4，修复为 v6.3 `70c73e95…`。
  - **#2 终版（03:4x，five `0x456890,0x6d5c,0x44f7bf,0xcc,0x5ce1ee`，daemon v6.3 `70c73e95…`，内核=M4 #4 同补丁）**：`ALL WRITES VERIFIED`；清除 `/overlay/upper` 旧 daemon/conf 副本使 `/usr/sbin/x3-offloadd`==`/rom`（`70c73e95`）、`/etc/x3-offloadd.conf`==`/rom`（`262eb4ed`）；`postcheck 41/41`（等待 2.4G +90s）；`x3_verify_release.py` **OK - 0 issues**。
- **复测（`raw/m5_single_udp_evidence.txt`）**：重启×2（daemon/conf/`single=1`/`ra=disabled`/`mode=on`/`/root` 空）；本地 `-P1` HW 均 802 vs CPU 461；公网单流 USTC 663/464、511/335，SJTU 393/322；8 流 IPv4（SJTU）~990、IPv6（USTC）~1010；本地 `-P4` 872；UDP v4 950M 940/1% vs CPU 840/11%，IPv6 900M 893/0.7% vs CPU 692/23%；STA churn（rules 14→7、重连恢复）；恶意配置 `single=abc collapse_mbps=500` 被忽略保默认。
- **设备状态**：B 槽 M5 终版；A 槽原厂保留；`/root` 空；M4 #4 快照 `out-m4-20270102/`、`release/M4/` 保留。

### 19.1 追加（2027-01-02 09:47–10:0x）：路由模式硬件 offload 实测（无需刷机；`x3-mode router` ↔ `ap`）

- `x3-mode router --wan-admin`（带 5 分钟自动回退，测前 `confirm`，测后 `x3-mode ap --force`）：`lan4`=WAN `192.168.1.13/24`、`br-lan`=lan1-3+WiFi `192.168.2.1/24`（DHCP+NAT+RA server）；平板 `192.168.2.199`。
- fw4 默认 `flow_offloading=1`+`flow_offloading_hw=1`+`flowtable ft{flags offload; devices=lan1-4,phy*}` → nft flowtable 自动卸载：
  - 本地 NAT 路径 iperf3 -R 12s：**HW `-P1` 930–931 Mbps（0 重传）/ `-P4` 940**；`flow_offloading_hw=0` 软件 flowtable **358/367**；两者都关纯 CPU 路由 **339/~300–400** → **+160% / +156%**（相对软件 flowtable）。
  - 证据：conntrack `[HW_OFFLOAD]`；`ppe/entries`: `BND IPv4 5T orig=192.168.1.15:5201->192.168.1.13:44830 new=192.168.1.15:5201->192.168.2.199:44830`；公网 `orig=202.120.58.157:443->192.168.1.13:39984 new=…->192.168.2.199:39984`；`x3-offloadd` 在路由模式 0 条 tc 规则。
  - 互联网：SJTU 单流 342 Mbps（源限速）、8 流逐秒 701–831。
- 测后恢复：`x3-mode ap --force` → AP 桥接（`mode=ap`、`192.168.1.13`）；清 `/root/x3-mode-backup.tar` 至 `/root` 空；`postcheck 41/41`；双 AP 在线；平板重连 `192.168.1.143`、2401Mbps；本地 `-P1` 645 Mbps（逐秒升至 907）；`flow_offloading*=1` 保持。
- 证据文件：`raw/m5_route_mode_evidence.txt`；文档 §27、`RE_X3 §21`、`CHANGELOG` M5 追加。

## 20. M6（2027-01-02 11:4x–13:2x）：全面体检修复 —— 历史构建（终版 #3，已被 M6 #4 取代）

- **Round‑1 全面体检与修复**：5 位独立审核员（内核/守护/脚本/运行时/文档与仓库）加 lead 自查共发现 **121 项**（P0=2 P1=17 P2=37 P3=33 P4=32）。全部整改后构建 M6 #1 于 11:5x 刷入 B 槽（`postcheck 41/41`）。
- **自测发现并修掉的 3 处回归（#1 → #2 → #3 演进）**：
  1. #1 `x3-ipv6` 路由模式 `prefer4` 存档写 `dhcpv6=` 键而恢复读 `v6` 变量，`on` 时 `dhcpv6` 被错误恢复为 `disabled` → 统一存档键为 `ra=`/`v6=` 并改用 `sed` 按键读取（不 `source` 文件），同时修正 `on` 提示文案（#2 刷入验证）。
  2. #1 新加的 mangle 掩码检查误拒 `nf_flow_table_offload` 的 NAT 规则（IPv4 mangle 掩码为 `0`、端口掩码为 `memcpy` 的主机序 `u32`），`dmesg` 报 `Failed to mangle flow (err: -95)`，路由 TCP 回落软件 flowtable（~300 Mbps）→ 改为兼容 `mask=0`/全 1 IP 掩码与完整 16 位端口掩码（raw `__be32` 比较），仍拒部分掩码。
  3. #2 新加的 `last_rebind` 节流触发 **`INITIAL_JIFFIES` 陷阱**：内核开机前 300s `jiffies` 为负，初始 `last_rebind=0` 使 `time_before(jiffies, HZ/2)` 恒真，前 5 分钟 `foe_bind` 调用为 0（插桩计数：pending 命中 331,160 次、`foe_bind` 0 次、节流跳过 331,160 次）→ 所有节流判断加 `!= 0` 守卫，7523 分支不再逐包做无用的 `sw_idx` SRAM 窗口 MMIO 读取（保持 7552 等其它 SoC 原逻辑）。同时用 #1 同版本守护（v6.4 二进制未变）在开机早期（uptime 196s）验证 AP 单流已能立即绑定（SRAM 槽 `000b8` BND）。
- **M6 #3 终版（13:1x 刷入）**：`m6-kernel.patch` 66,894B `0aad7803…`（891+/182-），`Image` 14,778,880B `1155c988…`；`root.squashfs` 6,109,706B `abaa68b6…`（946 文件）；`KernelB.bin` 4,551,888B `0b7153cd…`/pad `37006e46…`；`RootfsB.bin` 6,110,590B `a6b4f048…`/pad `628aeab7…`；`x3-offloadd` 99,312B `15df2f81…`（v6.4）、conf `2bd1ac2c…`、`x3-ipv6` 7,362B `6e549f68…`、`x3-mode` 12,967B `32853d46…`；five **`0x4573d0,0x6d5c,0x4502ff,0xcc,0x5d3a0a`**；`x3_verify_release.py` **OK - 0 issues**。
- **刷写与终版验证**：
  - `rollback`（走 SSH 写 flags=A 并读回 `28c910a5…`）→ 原厂 A `.14` 开 telnet 后门 → `x3_flash.py flash` 写 mtd7/mtd10/flags → `ALL WRITES VERIFIED`。
  - 刷后 `postcheck --tclinux 0x4573d0,0x6d5c,0x4502ff,0xcc,0x5d3a0a` **41/41**；`x3-ipv6` 与 `/rom` 一致。
  - **路由模式 NAT HW offload 回归**：`-R -P1` 均值 **930 Mbps（0 重传，逐秒 902/941/940/942）**、`-R -P4` **940 Mbps（0 重传）**，conntrack `[HW_OFFLOAD]` 与 SRAM `BND IPv4 5T` 条目齐全；**单向 UDP 流 22s+ 连续采样全部 `[HW_OFFLOAD]` 不掉线**（P1-3 下溢修复生效）；路由 `x3-ipv6 prefer4→on` 正确保存/恢复 `ra=server v6=server`。`x3-mode ap --force` 恢复 AP 后清除 `/root` 备份至空。
  - **重启持久性（13:25 `reboot`）**：13:28 SSH 恢复，`postcheck` **41/41**；`mode=ap`、守护单实例（`15df2f81…`）、conf（`2bd1ac2c…`）与 `/rom` 一致、`ra=disabled`、`ignore=1`、`v6mode=on`、`/root` 空、`rc list` `enabled/running=true`；平板自动/手动重连回 `X3_5G`（`192.168.1.143`）。
  - 原始记录：`raw/m6_router_hw_final.txt`、`raw/m6_reboot_final.txt`、`raw/m6_minudp0_test.txt`、`raw/m6_wifi_reload_test.txt` 等（原始记录中含各轮当时的中间构建值，以本节终版 #3 为准）。

---

## M6 #4（2027-01-02 15:0x–15:4x；Round-2 五路复审全量整改终版——历史，已被 M6 #5 取代）

- **构建**：内核 `Image` 14,778,880B `9f4194fe…`（6.18.64 `#49`，0 warning）；`root.squashfs` 6,112,946B `4fccb879…`（946 文件）；`m6-kernel.patch` 80,455B `7fb70d50…`（1069+/252-）；守护 v6.5 103,560B `b935efef…`（源 `0cf62701…`、conf `c8f14160…`）；`x3-ipv6` 8,423B `f10dd916…`；`x3-mode` 16,868B `81b551a0…`；`x3-ipv6.init` `db382c3f…`（START=34）；`x3-wifi24.init` `115240a0…`；`30-x3-flowtable` `80d6a291…`；`dhcp.config` `10867228…`；`firewall.config` `82ee08ad…`。
- **打包**：`KernelB.bin` 4,544,896B `edf472c3…`/pad `d9b52573…`；`RootfsB.bin` 6,113,830B `02936916…`/pad `a0c22916…`；`flag-B.bin`=`0101…de01aa3f`；five **`0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2`**；`x3_verify_out.py` RESULT PASS。
- **刷机**：15:0x 主机 9010 `http.server`（pack4 目录）→ 设备 OpenWrt `x3_flash.py rollback --reboot`（flag 双 A 校验 28c9…）→ 原厂 `.14` 起（105s）→ `/tmp/m6plan/x3f14/` 本地副本 `flash --host 192.168.1.14 --reboot`：下载校验各 pad/flag → 写 `mtdblock7`（KernelB，40×128K）→ `mtdblock10`（RootfsB，224×128K）→ `flagB`→`flagA`，**ALL WRITES VERIFIED**；~160s 后 OpenWrt 启动（`#49` 15:02:54 编译）。
- **postcheck**：`--mode openwrt --tclinux 0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2` → **POSTCHECK PASS (41/41)**；`uname 6.18.64 #49`；`x3-offloadd 6.5`；`/root` 空；`/etc/config/dhcp` `10867228…`。
- **实测**（`reports/raw/m6_4_verify.txt`）：
  - 路由 NAT `-R -P1` 14s：**923/921 Mbps，0 重传**；`-P4 -R`：**948/940 Mbps**；conntrack `[HW_OFFLOAD]` 正常。
  - **NEW-1**：UDP 单向 `-R 300M t=20` 停流后，conntrack UDP 5201 条目 timeout 148→…→0 稳定递减，15:22:25 停流 → **15:25:29 GONE**（自动回收，不再被 lastused 续期）。
  - **NEW-2a**：AP 模式 daemon `add pref=200 via phy1-ap0`（`handle 0x100`、`in_hw`、`used_hw_stats delayed`）；iperf 期间 `fw4 reload` 后 1s/4s `tc_rule=1` 仍在（4s 后 iperf 800 Mbps 继续）。
  - **NEW-2b**：路由模式停流 UDP 条目标 `[HW_OFFLOAD]`；`tc qdisc del dev eth0 clsact` 后 2s/5s `5201_hw=1` 仍在（tc block UNBIND 不误清 nft flowtable）。
  - **NEW-4**：`tc filter add ... protocol 802.1Q vlan_id 100 ...` → `RTNETLINK answers: Not supported` rc=2；对照普通 IPv4 规则 rc=0（已清理）。
  - **prefer4 持久化（脚本 NEW-1）**：`x3-ipv6 prefer4`→reboot→`mode=prefer4 rules=4 topo=ap`、`/etc/x3-ipv6.mode`=prefer4、`S34x3-ipv6` 在、`ra=disabled dhcpv6=disabled ignore=1`、nft 4 条 drop；`x3-ipv6 on`→`mode=on rules=0`。
  - 2.4G 延迟：`x3-wifi24: 2.4G radio0 enabled after 90s delay`；`/etc/config/wireless` 未写（flash sha 不变）。
  - 路由 `x3-mode router --wan-admin` → `confirm`；`x3-mode ap --force` 从备份恢复；`/root/x3-mode-backup.tar` 清理后 `root_files=0`。
- **最终状态**：AP 模式；`x3-ipv6 mode=on rules=0 topo=ap`；`ra=disabled dhcpv6=disabled ignore=1`；`/root` 空；守护单实例 v6.5；`postcheck 41/41`（2.4G 90s 延迟结束后）；`x3_verify_release.py` **OK - 0 issues**。

---

## M6 #5（2027-01-02 19:2x–20:3x；Round-3 复验剩余项全量整改终版，当前运行）

- **构建**：内核 `Image` 14,778,880B `9f9e6e66…`（6.18.64 `#50`，0 warning）；`m6-kernel.patch` 81,656B `b5c323da…`（1084+/254-，4 文件）；`root.squashfs` 6,117,186B `f9b6b5f7…`（946 文件）；守护 v6.6 `1898d5b1…`（103,560B；源 66,401B `621b4030…`；conf `748f17fe…` 2,240B）；`x3-ipv6` 10,720B `502ef7c5…`；`x3-mode` 23,045B `e2cbfd3e…`；`x3-ipv6.init` 未变（`db382c3f…`）；`x3-wifi24.init` `115240a0…`；`30-x3-flowtable` `80d6a291…`；`dhcp.config` `10867228…`；`firewall.config` `82ee08ad…`。
- **打包**：`KernelB.bin` 4,541,008B `f7f4a29f…`/pad `0db99339…`；`RootfsB.bin` 6,118,070B `07f35d73…`/pad `b8449de3…`；five **`0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742`**；`x3_verify_out.py` **RESULT: PASS**；`x3_verify_release.py` **OK - 0 issues**。
- **刷机（19:2x）**：9010 HTTP 服务 `out/` → 设备 OpenWrt `rollback --outdir out --port 9010 --reboot`（flag-A 下载校验 `250e4347…` → 写 mtdblock1/2 → 读回 `28c910a5…` 双 OK）→ 原厂 A `.14` 启动（`postcheck --mode stock`：stock A 2024 内核）→ 主机 `flash --outdir out --port 9010 --host 192.168.1.14 --reboot`：下载 `KernelB.pad` `0db99339…`、`RootfsB.pad` `b8449de3…`、flags；写 mtdblock7（40×128K）+读回 `mtd7ro=0db99339…`；写 mtdblock10（224×128K）+读回 `mtd10ro=b8449de3…`；flagB→`40e51ca7…`、flagA→`40e51ca7…`；A 槽 `mtd3/mtd6` 仍为 stock；**ALL WRITES VERIFIED**；~160s 后 OpenWrt 启动（`#50` 17:20:34 编译）。
- **postcheck**：`--mode openwrt --tclinux 0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742` → **POSTCHECK PASS (41/41)**（含 2.4G 90s 延迟后）。版本/哈希核对：`/rom` 与 `/etc` 的 x3-offloadd（`1898d5b1…`）、conf（`748f17fe…`）、x3-mode（`e2cbfd3e…`）、x3-ipv6（`502ef7c5…`）、dhcp/firewall/wireless 全部一致；`uname -a` = 6.18.64 `#50`。
- **实测**（`raw/m6_5_verify.txt`）：
  - **守护 v6.6**：`x3-offloadd --version`=`x3-offloadd 6.6`（rc=0）；守护持锁运行时 `--help` 输出 Usage（rc=0）；AP 模式下载期间 `tc filter show dev eth0 ingress` 见 pref 200..204 / `handle 0x100..0x104`（含 IPv6 `handle 0x102`）；`fw4 reload` 前/后 1s/4s 规则数 6→6→6、iperf 继续（773 Mbps）；daemon 日志 add/del(ttl)/state 正常。
  - **路由模式（新 `x3-mode router --wan-admin`）**：`/root/x3-mode-pending` 3 行（nonce/1/boot_id）；`/var/run/x3-mode-timer.pid`=2944 且 `/proc/2944` 为 `{x3-mode} /bin/sh /usr/sbin/x3-mode bootcheck`；`x3-mode confirm` → PENDING/pidfile gone、timer 进程 0、LAN=192.168.2.1；`ip neigh`/DHCP 正常（平板 192.168.2.199）。
  - **NAT/互联网吞吐**：路由 NAT iperf `-R -P1` **923/922 Mbps 0 retr**、`-P4` **933/925 Mbps**；`/proc/net/nf_conntrack` 27 条 `[HW_OFFLOAD]`、PPE `BND IPv4 5T` 双向 5201 流 8 条（`orig=192.168.2.199:441xx->192.168.1.15:5201 new=192.168.1.13:441xx->...`）；**真实互联网 IPv4 8 流**（curl -4，mirrors.bfsu.edu.cn）：路由模式 30s per-sec 均 959 / 稳态 972 / curl_agg 893；AP 模式 20s per-sec 均 986 / 稳态 980 / curl_agg 895；`-R` UDP 单向 300M 20s 0.0037% loss，停流后 conntrack timeout 149→…→0→**GONE（19:41:10→19:44:14）**；`lan4` 协商 1000 Mbps（eth0 10000），经 X3 互联网上限 ~940–990。
  - **全球网测 App（平板经 X3）**：下行 614–666 Mbps、上行 187–195 Mbps（Ping 11–32ms）；同 App 连光猫 WiFi 用户实测 1200（光猫亦 WiFi6）。取证：App 8 条 TCP 流到 221.13.22.18:65499 均被 daemon tc 卸载、PPE 8 条 `BND IPv4 5T` 与 curl 流同形；平板 wlan0 rx 650–740 Mbps 与 App 显示一致；无丢包/重传、链路 RSSI -15/2401 稳定；daemon CPU ~8%、830Mbps 下系统 CPU ~40%；停 daemon 纯 CPU 桥接 493 Mbps（offload +35%）；PS off ping 27→11ms、吞吐 630→654；X3→221.13.22.18 ping 7.6ms vs 平板经 X3 16.0ms。→ 非服务器/非 offload/非 CPU 饱和；App 流在 X3 WiFi6 多一跳 RTT 下窗口受限 + lan4 1G 封顶（<1200）。
  - **x3-ipv6**：路由 `prefer4`→`mode=prefer4 rules=4 topo=router`、ra/dhcpv6=disabled、`RA_SAVE=ra=server,v6=server`；reboot 后仍 `prefer4 rules=4`（S34 生效）；`on`→`mode=on rules=0`、ra/dhcpv6=server、RA_SAVE 删除。
  - **新 `x3-mode ap --force`（逐文件原子恢复真机）**：输出“已从备份恢复 AP 桥接配置”，重启后 br-lan=192.168.1.13/24、mode=ap pending=no、无 `.x3new`/`.config.old`/`.config.new` 残留、wireless sha 与 /rom 一致（`f1d48382…`，2.4G RAM delta 未写 flash）。
  - **终态**：AP 模式；`x3-ipv6 mode=on rules=0 topo=ap`；`/root` 空；守护单实例 v6.6（PID 6486）；`postcheck 41/41`；`x3_verify_release.py` OK - 0 issues。
- **Round-3 复验**：kernel（GO，`m6_audit_round3_kernel_recheck.md`）、daemon（v6.6 GO，`..._daemon_final_recheck.md`）、scripts（R3+V5 后 GO，`..._scripts_final_recheck.md`）；repo/archive 整改后最终复验报告见 `m6_audit_round3_{repo,archive}*.md`（归档/公开仓最终冻结见下）。
