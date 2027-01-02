# M3c 独立对抗审核 — 刷写 / 回退 / postcheck / 验收（audit_m3c_flash）

> 审核人：audit-m3c-flash（独立子代理）｜时间：2026-12-31 10:30–10:55 CST（设备时钟 GMT 02:30–02:55）
> 范围：`tools/x3_flash.py`、`tools/x3_verify_out.py`、当前设备只读状态、M3c 刷写/回退/时序/验收、备份与文档（`flash_plan.md`/`M3_acceptance.md`/`out/说明.txt`/`README-M3.txt`）。
> 约束遵守：**未写设备、未 flash/rollback/preflight/stockB、未跑 postcheck、未改 tools/out**；仅 SSH 只读命令、本机只读解析/解包（/tmp）、`x3_verify_out.py`、`sha256sum -c`、HTTP GET 校验。报告只写本文件 + /tmp 临时解包。
> 说明：本报告为**审核结论**；M3c 尚未刷入（截至 10:52 设备仍为 M3b+测试 overlay），刷入结果以 lead 执行记录为准。

---

## 0. 结论（TL;DR）

**GO-with-notes（可刷）**。未发现 P0（无阻断性刷写/变砖/镜像/密钥错配问题）。M3c 产物、备份、HTTP 服务、当前设备回退/刷写前置条件全部实测成立；postcheck 33 项断言逐项推演与当前 M3b+overlay 实测/源码一致。存在 **2 项 P1（均为回退 runbook 文档缺口，不影响本次刷入）** 与若干 P2/P3（时序提示、参数断言偏松、文档口径、运维备份）。

- **P1-1**：回退到 M3b / M2 / M3a 时，**当前 `/tmp/x3_ssh_key` 私钥不在这些旧 rootfs 的 `authorized_keys` 里**（旧镜像只有旧公钥 `IOs9x1Pz… <user>@nas`；当前 key 是 `IN5IDTco… x3-m3b`）→ `postcheck --mode openwrt`（BatchMode 只用 key）会全部 SSH 失败；`flash` 本身走原厂 telnet 不受影响。文档只写"postcheck 用 M3b 值"，未写此坑。**修复见 §6 P1-1**。
- **P1-2**：回退到 M3b / M3a 后 `postcheck` 预期**不是 33/33 而是 32/33**：旧 `mt7915e.ko` 没有 `npu_rx` 参数 → `NPUPARAM:` 为空 → 新断言 `M3 mt7915e params` 必 FAIL（且 M3a 的 WiFi 本身坏，WiFi 项也会 FAIL）。文档未写明。**修复见 §6 P1-2**。
- **P2**：`x3_flash.py` 的 `flash`/`rollback` 完成提示仍写 "wait 60–90s"（M3c 5G ch36 HE160 实测 **~109.5s** 才 ready，需 ≥140–150s；plan 已写对，但工具输出与 plan 矛盾，照工具提示跑会得到 WiFi 假 FAIL）；`params` 断言接受 `wed_enable=N`（M3c 应要求 Y）；`说明.txt`/`flash_plan` 把 M3b 的 "OBSS 153→149" 抄到 M3c ch36 上（不适用）；新私钥仅存 `/tmp`（host 再重启即失，M3c 将无人持有其公钥对应私钥；密码回退可用）；运行态 `mtd10ro ≠ RootfsB.pad`（overlay 重叠，勿误判）；M3c 的 `wed=1,npu_rx=0` 组合**尚未跑过完整 33/33**（当前测试 overlay 是 `wed=0`；但 10:08/10:14 A/B 已实测 `wed=1,npu_rx=0` 的 WiFi 527.8/351.5、555.2/387.5，且 M3b `wed=1` 已过 33/33，风险低）。
- 镜像/备份/服务/容量/密钥/文档 §7.8 与 §14 实测核对见 §2–§5。

---

## 1. 当前设备状态（只读实测；10:33–10:52 CST）

SSH：`ssh -i /tmp/x3_ssh_key -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@192.168.1.13` **可用**。`/tmp/x3_ssh_key` 公钥 = `ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAA<REDACTED> <your-key-comment> <host>@nas

| 项 | 实测值 | 判定 |
|---|---|---|
| cmdline | `root=/dev/mtdblock9 ro rootfstype=squashfs ... bootflag=1 ... tclinux_info=0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a,0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66` | B 槽运行；A five=原厂；B five=**M3b**（0x536d66）✔ |
| uname / version | `6.18.64 #0 SMP Wed Dec 30 16:00:57 2026`；`Linux version 6.18.64 (root@nas) ...` | M3b 内核 ✔ |
| `/proc/mtd` | mtd0..mtd12：flagA/B、KernelA/B(5M)、RootfsA/B(0x1c00000)、RootfsB_Data、rootfs_data(0x1500000)、config | mtd11 rootfs_data/mtd12 config ✔ |
| mtd1ro / mtd2ro | 均 `40e51ca7…adccdf10` | flag 双 B ✔ |
| mtd3ro / mtd6ro | `e4df7f7d…12eaf66` / `f9891045…78526a08` | **A 槽 stock 未动** ✔（与 `SHA_KERNELA/SHA_ROOTFSA` 一致） |
| mtd7ro | `68cdc9fe…dc767255` | = M3b `KernelB.pad` ✔ |
| mtd10ro | `a3d30511…03050e10` | **≠ M3b `RootfsB.pad`(99037330…)**：运行态 JFFS2 overlay 写在 mtd11(0x3000000..0x4500000)，与 mtd10(0x2900000..0x4500000) 尾部重叠 → 运行态 mtd10ro 不能用于复核 RootfsB；**刷写前的 mtd10ro 读回（flags 写入/启动前）才是有效校验**（M3b 历史 audit_5_addendum7 已记录同现象） |
| 挂载 | `/dev/root /rom squashfs`；`/dev/mtdblock11 /overlay jffs2`；`overlayfs:/overlay / overlay` | 持久 JFFS2 overlay ✔ |
| overlay upper | `etc/{modules.conf,config/{wireless,firewall,...},shadow,dropbear/authorized_keys,...}`、`lib/{modules/6.18.64/mt7915e.ko,firmware/mediatek/mt7916_eeprom.bin}`、`www/{_wifitest.html,_wifi_auto.html,cgi-bin/_log,cgi-bin/_up}` | 测试 overlay（刷 M3c 会被 mtd10 全量写清除）✔ |
| overlay modules.conf | `options mt7915e wed_enable=0 npu_rx=0`（**测试态 wed=0**，与 M3c 烘入 `wed_enable=1 npu_rx=0` 不同） | 见 §5 P2-6 |
| 参数 | `/sys/module/mt7915e/parameters/wed_enable`=`N`；`npu_rx`=`N` | echo 为 `WEDPARAM:N`/`NPUPARAM:N`；bool 参数打印 Y/N ✔ |
| 模块/EEPROM | `/lib/modules/6.18.64/mt7915e.ko` sha `c0fed77f…`（=M3c）；`/lib/firmware/mediatek/mt7916_eeprom.bin` sha `3ee61800…`（=M3c 原厂 4K） | 测试 overlay 已含 M3c 同款 ko/EEPROM ✔ |
| dmesg 关键行 | `airoha-eth: PPE Initialization completed successfully, FoE table ...`；`registered WED0, irq 42`；`registered WED1, irq 43`；`airoha-npu: NPU fw version: v8.0.0`；`mt7915e: Successfully retrieved PPE device`；`mt7915e: NPU RX: model 3, port 0, open-network PPE ingress`；`eeprom load fail, use default bin`（efuse 读失败→回退 default bin=4K 原厂 EEPROM，属正常） | 与 postcheck 断言一致 ✔ |
| debugfs | `airoha_npu/{status,counters,rings,mib,registers,...}`；`wed0`,`wed1`；`ieee80211/phy{0,1}/mt76/npu_rx` = `model:3 port:0 started:0 direct:1`（**npu_rx=0 生效**）；`txpower_sku` 非空（Phy0 ch9 / Phy1 ch36 表） | 验收清单 "npu_rx debugfs started 0" 路径是 `/sys/kernel/debug/ieee80211/phy{0,1}/mt76/npu_rx`（文档可补路径） |
| WiFi | `phy1-ap0` ch36(5180) **width 160MHz center1 5250** txpower 23.00 dBm；`phy0-ap0` ch9 40MHz center1 2442 txpower 20 dBm；`ubus list` 含 `hostapd`(+auth/.phy0-ap0/.phy1-ap0)；客户端 5G 3 台/2.4G 3 台已连 | 160MHz 实际工作 ✔；23dBm ✔ |
| 启动时序（本次 boot） | overlay switch `21.1s`；2.4G `phy0-ap0` forwarding `47.4s`；**5G `DFS-CAC-COMPLETED success=1 freq=5180 chan_width=5 cf1=5250` / `AP-ENABLED` / `phy1-ap0` forwarding `109.5s`** | 5G ready ≈ **109–115s**；与 brief 一致；plan 等 ≥140–150s 正确 ✔ |
| 其它 | `nft list flowtables`：`flowtable ft { devices = { lan1..4, phy0-ap0, phy0-ap0.sta*, phy1-ap0, phy1-ap0.sta* } flags offload }`；`/etc/config/firewall` flow_offloading/hw=1；thermal `42200`（42.2°C）；cpufreq 目录齐全；`/usr/bin/iperf3`；`/usr/bin/wget`+`/bin/uclient-fetch`；ping host 0.74ms；`wget -q -O - http://192.168.1.15:9010/flag-A.bin | sha256sum` = `250e4347…`；dmesg oops/panic 计数 0 | 回退/刷写通道实测通 ✔ |
| 密码 | `/etc/shadow` root=`$1$x3salt$TPw89o9hG3WUDpaSGla/50`；`openssl passwd -1 -salt x3salt 'f1ber@dm!n334450'` 复算一致；`/etc/config/dropbear` PasswordAuth/RootPasswordAuth=on | root 口令回退可用 ✔（未实登录测试，仅口令学验证） |

主机：`192.168.1.15`（enp4s0）；`9010` 服务 `x3-owrt/out`（GET：KernelB.pad=`d51d0e34…`、RootfsB.pad=`c5312d9d…`、flag-B=`c5f38437…`、flag-A=`250e4347…`，**与本地 SHA256SUMS 逐一相符**）；`9011`=bench；`9013`=另一 python http（非本次用）；`5201`=iperf3；**`9012`/`9014` 空闲**（curl 000）→ M3b/M2 回退可另起服务。

---

## 2. 产物与备份完整性（独立复算）

- `x3-owrt/out/`（M3c）：`sha256sum -c SHA256SUMS.txt` **6/6 OK**；`x3_verify_out.py --outdir out` → **PASS**：`B tclinux_info five: ['0x436f58','0x6d5c','0x42fe87','0xcc','0x5766ee']`；KernelB HDR2 total `0x437058`/CRC `0x6c74e113`/FIT `0x436f58`/koff `0x6d5c`/klen `0x42fe87`/image 14,778,816；RootfsB total `0x576a62`/off_strings `0x576860`/data@`0xcc` len `0x5766ee`/bytes_used 5,727,982；KernelB.pad=`d51d0e34…`、RootfsB.pad=`c5312d9d…`、flag-B=`c5f38437…`、flag-A=`250e4347…`。`root.squashfs`=`6cce39aa…` 5,727,982 = `out/build/root.squashfs`；`out/build` `sha256sum -c` **11/11 OK**。
- 独立解包 M3c `out/build/root.squashfs`（`unsquashfs4`，rc=2 仅 `/dev/console` 类警告，与历史一致）：`/etc/dropbear/authorized_keys` = **仅新 key** `IN5IDTco… x3-m3b`（88B，= `/tmp/x3_ssh_key` 公钥，SSH 可登录）；`/lib/modules/6.18.64/mt7915e.ko`=`c0fed77f…`；`/lib/firmware/mediatek/mt7916_eeprom.bin`=`3ee61800…`（4K）；`/etc/modules.conf` 末行 `options mt7915e wed_enable=1 npu_rx=0`；`/etc/uci-defaults/90-x3-wed` 写 `wed_enable=1 npu_rx=0`；`/etc/config/wireless`：radio0 ch9 HE40 noscan=1、radio1 **ch36 HE160**；`/www` 仅 `index.html`/`cgi-bin`/`luci-static`（**无测试页**）；文件清单与 M3b 解包**逐项相同**（diff 为空，仅内容变化；无新增/残留文件）。`/etc/shadow` 为 `root::`（首启 99_x3_setup 写 `$1$x3salt$…`=f1ber；admin 由 rpcd login `$1$x3admin$…`=change-me-wifi）。
- 备份：`out-m3b-20261231` 6/6 OK、verify_out PASS、tclinux B `0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66`；`out-m2-20261230` 6/6 OK、PASS、B five `0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52`（=脚本 `M2_TCLINUX` 默认值 ✔；M2 内核实测 **6.18.54**、无 `en7523_kite_npu` → `is_m3=False` → M2 postcheck 16/16 不被 M3 项破坏 ✔）；`m3-work/out-m3a-20261231` 6/6 OK、PASS、B five `0x436f58,0x6d5c,0x42fe87,0xcc,0x536d82`。M3a/M3b 解包 `authorized_keys` 均只有旧 key `IOs9x1Pz… <user>@nas`；M2 同（旧 key）；三者 dropbear `PasswordAuth/RootPasswordAuth=on`。旧私钥未在工作区/主机找到（原在 /tmp，02:44 host 重启已丢）→ **P1-1**。
- 容量/布局（`boot_format.md`/`RE_X3.md` 核对）：KernelA@0x300000、RootfsA@0x800000（A 区 0x300000..0x2400000，**不与 rootfs_data 重叠**）；KernelB@0x2400000、RootfsB@0x2900000、rootfs_data@0x3000000..0x4500000。M3c：KernelB.bin 4,419,672 < 0x500000（余 823,208）；rootfs 5,727,982 ≤ 0x6fff34（余 1,611,846）；rootfs 数据末 = 0x2900000+0xcc+0x5766ee = **0x2e767ba**、RootfsB 末 = 0x2e76a62，均 < 0x3000000（距 rootfs_data 1,611,846 / 1,611,166）；HDR2 rlen=0x5766ee == rootfs data_len；FIT tail pad 0x1b4；load/entry=0x80088000。`x3_flash.check_local_images` 对 M3c 的校验项（parse/FIT CRC/lzma/load/rootfs/sha1/bytes_used/block=0x40000/comp=4/rlen 一致）全部覆盖。
- 文档：`flash_plan.md` §7.8、`M3_acceptance.md` §14、`out/说明.txt`、`out/README-M3.txt` **M3c 章节已存在且基本完整**（产物新值、步骤、回退、已知限制、验收清单、授权）。不准确点见 §6。

---

## 3. `tools/x3_flash.py` M3c 改动审核（postcheck 33 项逐项推演）

**计数**：基础 16 项（L415–483）+ M3 条件 17 项（L502–528）= **33**；`is_m3 = ('6.18.64' in o3b) or ('en7523_kite_npu' in o3b)`；M2（6.18.54、无 airoha fw）→ 16 项；M3a/M3b/M3c → 33 项。M3c 各断言预期（当前设备实测 + 源码/历史证据）：

| # | 断言 | M3c 预期 | 依据/风险 |
|---|---|---|---|
| 1–11 | SSH/cmdline mtdblock9+bootflag1/6.18/mtd9/mtd rootfs_data/br-lan/overlay/etc 可写/flag 双 B/mac f0:11:22:33:44:50/tclinux B | 全 PASS | 当前设备除 tclinux 值外实测全过；M3c cmdline B=`…,0x5766ee`，`--tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ee` 为 cmdline 原样子串（A five 不同，无误匹配）✔ |
| 12–16 | HTTP/LuCI root+admin+表单登录 | 全 PASS | M3b 同 rootfs 已过；root/admin hash 与 M3b 相同 |
| 17 | M3 kernel 6.18.64 | PASS | /proc/version |
| 18 | NPU fw 两文件 | PASS | `/lib/firmware/airoha/en7523_kite_npu_{rv32,data}.bin` 在 rootfs（文件清单同 M3b） |
| 19 | **params**：`(NPUPARAM:N|0) && (WEDPARAM:Y|N|1|0)` | PASS（wed=Y, npu=N） | 当前实测 `NPUPARAM:N`/`WEDPARAM:N`；M3c wed=1 → `WEDPARAM:Y`；**偏松：接受 wed=N**（P2-2）；M3b 无 npu_rx → `NPUPARAM:` 空 → FAIL（P1-2） |
| 20 | NPU fw version / active | PASS | dmesg `NPU fw version: v8.0.0`（当前 wed=0 已出现；来自 airoha-npu，与 npu_rx 无关）；另 `NPU RX`+`registered WED` 也满足 |
| 21 | NPU RX init（"npu_rx=0: model/NPU RX log only"） | PASS | `mt7915_npu_init()` 在 `dma_init` 无条件运行（`dma.c:457`），npu_rx=0 仍打印 `NPU RX: model 3, port 0…`（当前实测；wed=1 同样）；**注意此断言不区分 npu_rx=0/1**（由 #19 区分；可选加 debugfs `started: 0`，P3） |
| 22 | WED registered | PASS | `registered WED0/WED1`（当前 wed=0 已出现，platform driver 层；wed=1 亦有） |
| 23 | PPE offload setup（三态） | PASS not-triggered | AP/桥接无 forward 流；当前 dmesg 无 `PPE offload setup completed…`/`CPU-direct`（`PPE Initialization completed successfully` 是另一串，不误判）；M3b wed=1 亦 not-triggered |
| 24 | flowtable ft flags offload | PASS | 当前实测 `flowtable ft {…} flags offload`（wed=0 亦在；wed=1 同，M3b 已过）；`flowtable\s+ft\b` 匹配制表符 ✔ |
| 25 | 无 fw4 软件回退 | PASS | 当前 dmesg/logread 均无 `Hardware flow offloading`；M3b wed=1 已过 |
| 26 | NPU debugfs status/counters | PASS | 当前 `ls airoha_npu` 含 status/counters（wed=0/1 均有，NPU driver 常驻） |
| 27 | WED debugfs wed0/wed1 | PASS | 当前 wed=0 也有 `/sys/kernel/debug/wed0,wedge1`；wed=1 同 |
| 28 | thermal | PASS | `42200` → 正则 `\d{4,6}` ✔ |
| 29 | cpufreq | PASS | scaling_governor 等齐全 ✔ |
| 30 | iperf3 | PASS | `/usr/bin/iperf3` ✔ |
| 31 | WiFi APs（`iw dev` 含 phy0-ap0/phy1-ap0） | PASS（5G ready 后） | 当前 47s 后 phy0-ap0；**5G 约 109.5s 才 AP-ENABLED/forwarding**；`iw dev` 可能在 CAC 期间已列出 phy1-ap0（接口 48.6s 即创建）→ 早跑可能"假 PASS"或"假 FAIL"（见 P2-1） |
| 32 | WiFi widths（2.4G 40MHz；5G 80 **或** 160MHz） | PASS（160MHz） | 当前实测 `W40:width: 40 MHz`、`W80:width: 160 MHz`；`iw dev phy1-ap0 info` 输出 `width: 160 MHz` → grep 匹配 ✔；若 OBSS/回退为 80 也接受 |
| 33 | hostapd ubus | PASS | `ubus list \| grep -c "^hostapd$"`=1（当前 1）✔ |

其它代码路径核对：
- `--tclinux`：`exp_tcl = args.tclinux or env X3_TCLINUX or M2_TCLINUX`，仅做**原始字符串子串**匹配，不拆逗号、不归一化前导零。M3c/M3b/M3a/M2 的文档值均与 cmdline 原样一致（已用 verify_out/解包核对）；若将来某字段写成带前导零（如 `0x0cc`）会假 FAIL（当前值 `0xcc`/`0x6d5c` 无此问题）。参数写错会干净 FAIL，不会静默 PASS。M2 默认值正确。
- `rollback()`：只依赖 HTTP `flag-A.bin`（硬编码 `250e4347…` 校验）+ `mtd1ro/mtd2ro=28c910a5…`；不读本地 out；SSH 优先、telnet 兜底（仅原厂）。当前状态实测：SSH 可登录、`/dev/mtdblock1/2`、`/dev/mtd1ro/2ro` 存在、`wget -O -` 可取 9010 的 flag-A=250e → **两阶段可行**。注意：若 OpenWrt 侧 SSH 坏，telnet 兜底在 OpenWrt 不适用（无 telnetd/后门）→ 只能串口；M3c 的 key 已对齐，正常不会发生。
- `flash()`：校验在 A 槽（`root=/dev/mtdblock5`+`bootflag=0`）+ mtd3ro/mtd6ro stock → 下载 4 文件并按本地 pad sha 校验 → 写 mtd7（5MiB，~4.2s）→ 读回 `mtd7ro=d51d0e34…` → 写 mtd10（28MiB，~21s）→ 读回 `mtd10ro=c5312d9d…` → flagB→`mtd2ro=40e51ca7…` → flagA→`mtd1ro=40e51ca7…` → A 槽复核 → reboot。**关键安全性质**：KernelB/RootfsB 写后读回均在 flag 提交前；任一失败 abort 时 flags 仍为 A（或 flagA 旧值）→ 仍进 A。mtd10 全量 28MiB 写覆盖 0x2900000..0x4500000 → 清空 rootfs_data(0x3000000..0x4500000) 的测试 overlay → M3c 首启干净 JFFS2（不依赖 overlay 内容）✔。A 区（0x300000..0x2400000）与 mtd10 不重叠；A 槽校验在写前后各一次 ✔。
- `postcheck --mode auto`（回退后）：stock A 上 22/23 关、80 开 → 判 stock → 自动 GET 后门 `http://192.168.1.13/telnet?enable=1&key=F01122334450`（key=br0 MAC f0:11:22:33:44:50；当前设备 br-lan/lan1=f0:11:22:33:44:50 ✔）→ RootShell（admin/hg2x0334450 + root/f1ber…）→ 打印 cmdline/version，判 A 槽（root=mtdblock5/bootflag=0，4.4.115 2024-04）→ exit 0。**注意**：rollback --reboot 后若立刻跑 auto，旧 OpenWrt 的 22 可能尚未断 → 误判 openwrt；plan 等 ~70–85s 正确。
- `preflight`：按 plan **不要跑**（B 自定义会 FAIL）；其逻辑为 stock A 前置校验，无 M3c 依赖。
- `x3_flash.py` 完成提示文案仍为 `wait 60-90s`（L218/261/335/361）→ P2-1。

---

## 4. 从当前状态（B=M3b+测试 overlay）的推荐刷写序列（精确命令/时序/检查点）

> 全程主机在 `x3-owrt` 目录；**不要**跑 `preflight` 全量、`stockB`、`write-test`；不要动 9010 服务（现服 `out/`=M3c，实测 sha 正确）；不要用 LuCI 固件页。

**步骤 0（可选但强烈建议，30 秒）**：把 `/tmp/x3_ssh_key` 与 `.pub` 复制到持久位置（如 `x3-owrt/keys/` 或 `~/.ssh/`）——新私钥目前只有 /tmp 一份（P2-4）。

**步骤 1：回退到 stock A（从当前 OpenWrt 走 SSH；flag→A，不清 overlay）**
```
cd <workspace>/x3-owrt
python3 tools/x3_flash.py rollback --outdir out --port 9010 --reboot
```
- 预期输出：`rollback stage1 (download+verify) via ssh:` 含 `250e4347…`；`rollback stage2 (write+verify) via ssh:` 含 **两条** `28c910a5…`；`rollback flags to A done`；`reboot issued`。
- 检查点：stage1 必须打印 `250e4347…`（否则**未写任何 flag**，中止重试）；stage2 必须两条 `28c910a5…`（只 1 条=异常，见 §5 失败处理）。
- 等待 **~70–85s**（stock A 4.4 内核启动；期间 22 关、80/23 开）。

**步骤 2：确认 stock A（自动开后门 telnet）**
```
python3 tools/x3_flash.py postcheck --mode auto
```
- 预期：`auto-detect: port 80 open -> stock`；`enabling telnet backdoor ...`（若 23 未开）；`=== cat /proc/cmdline` 含 `root=/dev/mtdblock5`、`bootflag=0`；`=== cat /proc/version` 含 `4.4.115` 与 `2024`；`POSTCHECK stock: A slot (原厂 2024)`；exit 0。
- 检查点：必须看到 A 槽（不是 B）；若端口全 CLOSED → 再等 20–30s 重跑；若 auto 判 openwrt → 旧系统还没重启完，等 20s 重跑。
- 说明：stock postcheck 只判槽位/版本，不校验 mtd3/6/flag；**真正的 A 槽 stock 校验在 flash 内部**（mtd3ro/mtd6ro）。当前 mtd3ro/mtd6ro 已实测 stock，rollback 不改镜像，故必成立。

**步骤 3：刷 M3c（stock A → B；写 mtd7/mtd10/flagA/B，读回校验，A 槽不动）**
```
python3 tools/x3_flash.py flash --outdir out --port 9010 --reboot
```
- 预期（逐项核对）：
  - `local images OK: {'kern_fit': 4419416, 'kern_len': 4390535, 'rootfs_len': 5727982, 'rootfs_total': 5728866}`
  - `A slot intact (mtd3/mtd6 sha OK).`
  - `downloaded KernelB.pad sha256 d51d0e34350cd07f9b3b285b354b1d8b51e6927f09d3dfa8358c5b0c160902c3`
  - `downloaded RootfsB.pad sha256 c5312d9d83cdbce094a291f839d92818dc1c2705f5210f99e911c2d85f436d32`
  - `flag backups (16B): 0000…842a3990` / `0101…de01aa3f`（stock A 当前 flag）
  - `KernelB /dev/mtd7ro sha256=d51d0e34… OK`
  - `RootfsB /dev/mtd10ro sha256=c5312d9d… OK`（**启动前读回**；此后设备启动/overlay 写入会改变运行态 mtd10ro，属正常）
  - `flagB /dev/mtd2ro sha256=40e51ca7… OK`；`flagA /dev/mtd1ro sha256=40e51ca7… OK`
  - `ALL WRITES VERIFIED: KernelB + RootfsB + flagA/flagB = B slot; A slot untouched.`；`reboot issued`
- 检查点：任一步 `ABORT` → 不要手动改 flag/重启（详见 §5）；若全部 OK → 进入等待。

**步骤 4：等待 ≥140–150s（从 reboot 计时）**
- 依据：本次实测 overlay 21s、2.4G AP 47s、**5G CAC/AP 109.5s**；另 NPU fw 7s、mt7915e probe 30s、SSH/uhttpd 约 30–50s。**不要 60–90s 就跑**（5G 仍在 CAC → WiFi 项假 FAIL）。期间可 `ping 192.168.1.13` 观察。

**步骤 5：M3c postcheck（首启 33/33）**
```
python3 tools/x3_flash.py postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ee
```
- 预期：`overlay ready: YES`；`POSTCHECK PASS (33/33)`；关键行：`NPUPARAM:N`、`WEDPARAM:Y`、`M3 NPU RX init`、`registered WED`、`PPE not-triggered`、`flowtable ft flags offload`、`W40:width: 40 MHz`、`W80:width: 160 MHz`、`HAPD:1`、`tclinux_info B` 新值。
- 若仅 `WiFi APs`/`WiFi widths` FAIL：等 20–30s 重跑（5G CAC 边界）；若 `M3 mt7915e params` FAIL：SSH 查 `cat /sys/module/mt7915e/parameters/{wed_enable,npu_rx}`（期望 Y/N）；若 `NPUPARAM` 空 → 烧错镜像/模块不对（不应发生）；若 `WEDPARAM:N` → modules.conf/90-x3-wed 未生效（检查 `/etc/modules.conf`、`/overlay/upper/etc/modules.conf`）；若其它 FAIL → 保存完整输出判真伪，不要立刻回退。

**步骤 6：人工验收（postcheck 未覆盖项；写进 flash_exec_log §9）**
```
ssh -i /tmp/x3_ssh_key ... root@192.168.1.13 '
  cat /proc/cmdline; cat /sys/module/mt7915e/parameters/{wed_enable,npu_rx};
  sha256sum /lib/modules/6.18.64/mt7915e.ko; md5sum /lib/firmware/mediatek/mt7916_eeprom.bin;
  cat /sys/kernel/debug/ieee80211/phy0/mt76/npu_rx | head -5;
  cat /sys/kernel/debug/ieee80211/phy0/mt76/txpower_sku | head -5;
  iw dev phy0-ap0 info | grep -E "channel|width|txpower"; iw dev phy1-ap0 info | grep -E "channel|width|txpower";
  cat /etc/dropbear/authorized_keys; ls -la /www /tmp | grep -iE "_wifi|_bench|test";
  sha256sum /dev/mtd1ro /dev/mtd2ro /dev/mtd3ro /dev/mtd6ro /dev/mtd7ro;
  mount | grep -E "overlay|jffs2"; dmesg | grep -icE "oops|panic|Call Trace"'
```
- 期望：cmdline B=`…0x5766ee`；`wed_enable=Y`、`npu_rx=N`；ko=`c0fed77f…`；eeprom md5=`606fa754…`（sha `3ee61800…`）；npu_rx `started: 0`、`direct: 1`、packets 0；txpower_sku 非空（5G 最高 46≈23dBm / 2.4G 34≈17dBm）；5G ch36 160MHz center1 5250 txpower 23dBm；2.4G ch9 40MHz；authorized_keys=**仅新 key**；`/www`/`/tmp` 无测试页残留；mtd1ro/2ro=`40e51ca7…`；mtd3ro/mtd6ro=stock；**mtd7ro=`d51d0e34…`（KernelB 未被 overlay 改动，可复核）**；**mtd10ro 会 ≠ `c5312d9d…`（overlay 重叠），不要据此判失败**；overlayfs+jffs2；oops=0。
- 另：客户端（平板 160MHz / iPhone 80MHz）重连、WiFi 测速（平板经主机下行 ~490–530/上行 ~340–380；互联网 App 预期 ~500/200）；`/tmp/_wifi_results` 之类测试页已随 overlay 清除。
- 若 wed=1 下出现 offload/flowtable/PPE 类异常（预期不会：M3b wed=1 过 33/33；10:14 A/B wed=1,npu_rx=0 实测 WiFi 正常）：可 SSH `sed -i 's/^options mt7915e .*/options mt7915e wed_enable=0 npu_rx=0/' /etc/modules.conf && reboot` 回退到 wed=0（当前测试态已证 160MHz/上行 340–458 正常），无需重刷；或 `rollback --reboot` 回 A。

**步骤 7：二次重启（持久化）**
```
ssh -i /tmp/x3_ssh_key ... root@192.168.1.13 'sync; reboot'
# 等 ≥140–150s
python3 tools/x3_flash.py postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ee   # 期望 33/33
```
- 检查：overlay 持久（自建 marker/uci 改动、WiFi 配置、authorized_keys、admin/root 登录）、`npu_rx=N`/`wed_enable=Y`、5G 160MHz、2.4G 40MHz、客户端自动重连、flowtable、无 oops；`/tmp` 仍干净。
- 记录：rollback 输出、postcheck auto 输出、flash 输出（含 4 条 readback sha）、首启/二启 postcheck 完整输出、dmesg/logread 关键行、iw/params/overlay/flowtable/npu debugfs、A/B 槽 sha、WiFi 测速 → `flash_exec_log.md §9`、`M3_acceptance.md §14` 勾选、`说明.txt` "当前运行" 措辞。

---

## 5. 失败处理 / 回退路径（含 P1 修复）

### 5.1 各阶段失败处理
| 阶段 | 现象 | 处理 |
|---|---|---|
| rollback stage1 | 下载/sha 非 250e 或 SSH 失败 | **未写任何 flag**；检查 9010 服务/网络；重试 `rollback`；设备仍在 M3b |
| rollback stage2 | 写后 `mtd1ro/2ro` 非两条 28c9 | flags 可能半写；U-Boot：flagA 无效/旧 → 仍可进 A；保持 SSH 重跑 `rollback`（幂等）；若已重启且网络无 → 等 2–3 分钟，仍无 → 串口 `fhbootflag set 0`（本机无串口，仅 TTL/编程器；已知风险） |
| flash 下载/校验 | `download sha mismatch`/`ABORT` | 未写 flash 或仅未提交；设备仍 A；检查 9010 与 out/；重试 `flash` |
| KernelB 写/读回 | `mtd7ro` ≠ d51d0e34 | flags 未动 → 仍进 A；重试 `flash`（mtd7 重写） |
| RootfsB 写/读回 | `mtd10ro` ≠ c5312d9d | flags 未动 → 仍进 A；重试 `flash` |
| flagB 写/读回 | `mtd2ro` ≠ 40e51ca7 | flagA 仍 A → 仍进 A；重试 `flash` |
| flagA 写/读回 | `mtd1ro` ≠ 40e51ca7 | 若 flagA 仍 A → 进 A；若已是 B → 镜像已校验，进 B 正常；重跑 `flash` 或 `rollback` 均可；**不要慌**（脚本提示"still A if flagA old valid"措辞略含糊，P3） |
| 刷后 5G 未起 | 仅 WiFi 项 FAIL（~<115s） | 等 20–30s 重跑 postcheck；`logread | grep -E "DFS|AP-ENABLED"` 确认 |
| 刷后 22/80 都不通 | 5 分钟内无响应 | 先等（首启 JFFS2+NPU retry 60–120s）→ 断电重启一次（仍 B）→ 仍无：**无自动回退**，只能串口/TTL/编程器（刷前已知悉/授权） |
| M3c 运行异常 | SSH 可用但 WiFi/其它坏 | `rollback --outdir out --port 9010 --reboot`（M3c 上 SSH key 可用）→ stock A → 重刷 M3b/M2 或留 A |

### 5.2 回退到 stock A（任何 OpenWrt 状态，SSH 通时）
`python3 tools/x3_flash.py rollback --outdir out --port 9010 --reboot`（只写 flagA/B=250e；9010 现服 flag-A=250e，已实测设备可下载；不读 out 其它文件）→ 等 ~70–85s → `postcheck --mode auto`。串口备选 `fhbootflag set 0`（无串口）。`rollback` **不清 overlay**（overlay 留在 mtd11；stock A 不挂载它；下次 flash 写 mtd10 时才清）。

### 5.3 回退到 M3b（若 M3c 坏；**先修 P1-1/P1-2 文档/步骤**）
1) 主机另起服务（**9014 空闲**，实测）：
```
cd <workspace>/x3-owrt
python3 -m http.server 9014 --bind 0.0.0.0 --directory out-m3b-20261231 &
# 校验：curl -s http://192.168.1.15:9014/KernelB.pad | sha256sum  → 68cdc9fe…；RootfsB.pad → 99037330…；flag-A → 250e4347…
```
（不要停 9010，不要用 9011/9013/9012 冲突；9012 也空闲可留给 M2。）
2) 先 `rollback` 回 stock A（若在 M3c）→ 等 70–85s → `postcheck --mode auto` 确认 A。
3) `python3 tools/x3_flash.py flash --outdir out-m3b-20261231 --port 9014 --reboot`：`check_local_images` 对 M3b PASS；下载 `68cdc9fe…`/`99037330…`；mtd7ro=`68cdc9fe…`、mtd10ro=`99037330…`；flags=`40e51ca7…`；A 槽 stock。**注意**：mtd10 全量写 → 清 overlay（含新 key、测试页）→ M3b 首启 JFFS2 重建。
4) 等 **≥120s**（M3b 5G ch153 HE80 非 DFS，5G 约 ~50s 起；NPU/JFFS2 首启 60–120s）。
5) **SSH key 处理（P1-1）**：M3b rootfs 只有旧公钥 `IOs9x1Pz… <user>@nas`，当前 `/tmp/x3_ssh_key`（`IN5IDTco… x3-m3b`）**登不上**。用 root 口令（`PasswordAuth/RootPasswordAuth=on`；root hash 经 99_x3_setup 设为 `$1$x3salt$…`=f1ber@dm!n334450，已口令学验证）：
```
cat /tmp/x3_ssh_key.pub | ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@192.168.1.13 \
  'cat >> /etc/dropbear/authorized_keys; chmod 600 /etc/dropbear/authorized_keys'
```
（或直接 `ssh root@192.168.1.13` 输口令后手工追加；overlay 持久，重启后仍在。）
6) `postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66` → **预期 32/33**：唯一 FAIL = `M3 mt7915e params`（M3b 的 ko 无 `npu_rx` 参数 → `NPUPARAM:` 空；`WEDPARAM:Y`；其余 32 项 PASS：5G 80MHz 被接受、2.4G 40MHz、NPU RX 活跃 `npu_rx=1`、flowtable/PPE not-triggered/overlay/Web/LuCI 均过）。M3b 特性：5G ch153 HE80、通用 EEPROM、NPU RX 开（上行 26–31Mbps）、旧 90-x3-wed（`wed_enable=1`）。
7) 若需在 M3b 上恢复旧 key 也可不改（密码可用），但 `postcheck`/`rollback` 的 SSH 分支需要 key。

### 5.4 回退到 M2（备用）
- 主机：`python3 -m http.server 9012 --bind 0.0.0.0 --directory out-m2-20261230 &`（9012 空闲）；校验 `KernelB.pad=45b80f88…`、`RootfsB.pad=4eb1af15…`、`flag-A=250e4347…`。
- stock A 下：`flash --outdir out-m2-20261230 --port 9012 --reboot`（check_local_images 对 M2 PASS；A 槽 stock 校验同）→ 等 ~90–120s（M2 6.18.54，5G ch153 HE80 非 DFS；首启 JFFS2）。
- SSH key：M2 rootfs 同样只有旧 key → 按 5.3-5) 先追加新 key（root 口令；M2 的 99_x3_setup 同样写 hash，已解包核对 dropbear PasswordAuth on）。
- `postcheck --mode openwrt`（**默认** tclinux `0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52`=M2 实际值；`is_m3=False` 因 6.18.54/无 airoha fw）→ **16/16**；再人工确认 2.4G 40MHz/5G ch153 80MHz、Web、overlay。M2 无 NPU/WED/iperf3/160MHz。

### 5.5 回退到 M3a（**不建议**；仅历史）
- `m3-work/out-m3a-20261231`（6/6 OK，B five `…,0x536d82`）；需另起 9014/9012 服该目录；stock A 下 `flash --outdir m3-work/out-m3a-20261231 --port <p> --reboot`；等 ≥120s；SSH 旧 key 问题同 5.3-5)；`postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x536d82` → **WiFi AP/width/hostapd 项 FAIL（M3a wpad 启动 bug，AP 不起）+ params FAIL（无 npu_rx）**，约 30/33；2.4G 40/5G ch153 HE80。**文档应标注"WiFi 失败版，不建议回退"**（P2-7）。

---

## 6. 发现（P0/P1/P2/P3）与精确修复

### P0（阻断）— 无

### P1-1：回退 M3b/M2/M3a 的 runbook 未处理 SSH 公钥错配（postcheck 会全 SSH 失败）
- **事实**：M3c rootfs `authorized_keys` = `IN5IDTco… x3-m3b`（=当前 `/tmp/x3_ssh_key`）；M3b/M2/M3a rootfs `authorized_keys` = `IOs9x1Pz… <user>@nas`（旧 host 重启前的 key，私钥已丢，未在工作区/主机找到）。`postcheck --mode openwrt` 的 `ssh`/`sh()`/`_ubus` 全部 `-i /tmp/x3_ssh_key -o BatchMode=yes`；对旧镜像会 rc=255 → `overlay ready: NO`、SSH 项及后续全 FAIL。`flash` 走原厂 telnet（RootShell，口令 admin/hg2x0334450 + root/f1ber），**不受影响**，能正常刷入并启动。
- **影响**：仅影响回退后按文档跑 postcheck 的验证；不影响本次 M3c 刷入，也不影响"回退到 stock A"（`rollback` 在 M3c/当前 M3b 上 SSH key 可用）。但若真回退 M3b 并按文档直接 `postcheck`，会看到大面积 FAIL，易误判"回退失败"。
- **修复**（三选一/组合）：
  1) 文档（`flash_plan.md §7.8` 回退段、`M3_acceptance.md §14` 回退项、`out/说明.txt` M3c 段）：回退 M3b/M2/M3a 后先 `ssh root@192.168.1.13`（口令 f1ber@dm!n334450；dropbear PasswordAuth/RootPasswordAuth=on）`cat /tmp/x3_ssh_key.pub >> /etc/dropbear/authorized_keys; chmod 600`，再跑 postcheck；或
  2) 预先制作"补 key"备份副本（如 `out-m3b-20261231-keyfix/` = 原备份 + 新 key 烘入 rootfs，重新打包并记录新 pad sha；不要改原备份），回退时刷该副本；或
  3) 给 `postcheck` 加 `--ssh-key`/`--password` 选项（工作量较大，不必要）。
- **验证**：我未能实机回退测试（只读约束）；结论来自解包 `authorized_keys` 对比 + 当前 key 公钥 + postcheck 代码，证据充分。

### P1-2：回退 M3b/M3a 的 postcheck 预期是 32/33（不是 33/33），文档未写
- **事实**：新断言 `M3 mt7915e params` 要求 `NPUPARAM:N|0`；M3b/M3a 的 `mt7915e.ko`（`3b942a…`/旧）无 `npu_rx` 参数 → sysfs 不存在 → `NPUPARAM:` 空 → FAIL。M3b 其余 32 项应过（`WEDPARAM:Y`；5G 80MHz 接受；`NPU RX`/`registered WED`/`NPU fw`/flowtable/PPE not-triggered 均满足；tclinux `0x536d66`）。M3a 另加 WiFi 3 项 FAIL（wpad bug）→ ~30/33。
- **修复**：`flash_plan.md §7.8` 回退段、`M3_acceptance.md §14`、`out/说明.txt`：M3b 回退写"postcheck 预期 **32/33**，唯一 FAIL=`M3 mt7915e params`（M3b 模块无 npu_rx 参数，属预期）；5G 80MHz 被接受；如需 33/33 请留 M3c"；M3a 标注"WiFi 失败版，不建议回退；postcheck 预期 ~30/33"。可选：给 `postcheck` 加 `--allow-missing-npu-rx`（当 `NPUPARAM:` 空且 `WEDPARAM:Y` 时把该检查降级为 PASS+note），供旧镜像回退验证用。

### P2-1：`x3_flash.py` 完成提示仍写 "wait 60-90s"（与 M3c 5G CAC 实测 ~110s 矛盾）
- L218（stage1）/L261（flash）/L335（rollback）/L361（stockB）打印 `wait 60-90s`；M3c 5G ch36 HE160 实测 `DFS-CAC-COMPLETED`/`phy1-ap0` forwarding 在 **109.5s**，`postcheck` 的 WiFi 断言无重试 → 按 60–90s 执行会得到 WiFi 项假 FAIL（易误判/误回退）。plan §7.8 已正确写 ≥140–150s，但工具输出会误导。
- **修复**：`flash()` 的提示改为：`reboot issued; wait >=140-150s (M3c: 5G ch36 HE160 DFS CAC ~110s; 2.4G ~47s; overlay ~21s) then run: postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ee`（或从 `check_local_images` 返回的 tclinux 五元组自动生成 `--tclinux`）；`rollback` 提示保留 70–90s（stock A 快）；`stage1` 同。另建议 postcheck 对 WiFi 项加一次 20–30s 重试（或 `--wait-wifi 60`），避免边界假 FAIL。

### P2-2：`params` 断言接受 `WEDPARAM:N`（M3c 应要求 `Y`）
- 代码 `('WEDPARAM:Y' in o3b) or ('WEDPARAM:N' in o3b) or ...`。M3c 烘入 `wed_enable=1`，但当前测试 overlay（wed=0）也满足该断言 → 若误把测试 overlay 状态/`wed_enable=0` 当 M3c，postcheck 仍 33/33（其余项在 wed=0 下也全过：当前实测已证 NPU RX/registered WED/flowtable/PPE/WiFi 全过）。验收清单已人工要求 `wed_enable=Y`，但自动项抓不到。
- **修复**：`postcheck` 增加 `--expect-wed {Y,N,any}`（M3c 用 `--expect-wed Y`；或直接对 M3c 要求 Y，M3b 也 Y，M3a Y；M2 不触发）；最简：把条件改为 `WEDPARAM:Y|1`（M2 不触发 M3 块，无影响），并在 `--help`/plan 说明。同时保留人工 `wed_enable=Y` 检查。

### P2-3：`说明.txt`/`flash_plan.md`/`M3_acceptance.md` 把 M3b 的 "OBSS 主信道 153→149" 抄到 M3c（ch36 HE160）上
- M3c 配置 `channel '36' htmode 'HE160'`；本次实测 `channel 36 (5180 MHz), width: 160 MHz, center1: 5250 MHz`（160MHz 块 36–64），不存在 153/149；"153→149" 是 M3b ch153 HE80 的旧现象（同一 80MHz 块）。`说明.txt` 第 18 条与 `flash_plan §7.8` 步骤③、`M3_acceptance §14` 均如此写。
- **修复**：改为"M3c 5G = ch36 HE160（36–64，center 5250）；若 hostapd/OBSS 调整主信道或回退 80MHz，以 `iw dev phy1-ap0 info` 实测为准，postcheck 接受 80/160 宽度；153→149 是 M3b ch153 HE80 的旧现象"。

### P2-4：新 SSH 私钥仅存 `/tmp/x3_ssh_key`（host 重启即失）
- M3c rootfs 只烘入新公钥 `IN5IDTco… x3-m3b`；旧私钥（`IOs9x1Pz…`）已随 02:44 重启丢失；新私钥当前只在 /tmp（未在工作区/主机其它位置找到副本）。若 host 在刷写前再重启：/tmp 清空 → 无人持有 M3c 公钥对应私钥 → 刷后 SSH key 登录不可用（`postcheck` 失败；但 dropbear PasswordAuth=on + root/f1ber 可密码登录，`rollback` 的 SSH 分支用 key 也会失败 → 需密码/串口）。
- **修复**：立刻把 `/tmp/x3_ssh_key` + `.pub` 备份到持久目录（如 `x3-owrt/keys/x3_m3c_ed25519`，chmod 600；或 `~/.ssh/`），并写入 plan 前置检查（`ssh-keygen -y -f <key>` 公钥 == M3c rootfs authorized_keys）；文档注明密码回退 `root/f1ber@dm!n334450`。

### P2-5：运行态 `mtd10ro ≠ RootfsB.pad` 属正常，勿据此判失败；brief 的 "RootfsB 99037330… in flash" 仅指刷入内容
- 实测运行态 mtd10ro=`a3d30511…`（M3b RootfsB `99037330…` + mtd11 JFFS2 overlay 重叠 0x3000000..0x4500000）。`flash` 的 `mtd10ro=c5312d9d…` 校验发生在启动前（flags 提交/reboot 前），成立；启动后 mtd10ro 必变。`mtd7ro` 不受影响（KernelB 区不与 rootfs_data 重叠），刷后可复核 `d51d0e34…`。
- **修复**：`flash_plan §7.8` 步骤④/验收清单加一句；避免 operator 在刷后看到 mtd10ro≠pad 而误判。

### P2-6：M3c 实际配置 `wed_enable=1,npu_rx=0` 尚未跑过完整 33/33（测试 overlay 是 `wed=0`）
- 当前设备测试 overlay `wed_enable=0,npu_rx=0`（10:21 最后一轮基准亦为此态）；`benchmark.md §8` 的 10:08/10:14 A/B 行已实测 `wed=1,npu_rx=0`（80MHz ch153 555.2/387.5；160MHz ch36 527.8/351.5 经主机、465.3/315.7 直连），且 M3b `wed=1` 已过 33/33（npu_rx=1）。源码：`npu_rx=0` 时 `mt7915_npu_active()` 假 → dma 用标准 mt76/WED RX ring（非 NPU ring），`mt7915_npu_init()` 仍跑（NPU fw/PPE/registered WED 不变），故 33 项预期全过。风险低，但**首启 postcheck 是第一次在 M3c 完整组合上跑**。
- **修复/处置**：无需改镜像；首启若 `M3 mt7915e params` 通过但某 offload 项异常，按 §4 步骤 6 的 wed=0 回退（SSH 改 modules.conf + reboot，不重刷）或 `rollback`。把"当前测试 overlay wed=0 / M3c 烘入 wed=1"写清（`flash_plan` 已写"测试态/M3c 烘入"，`benchmark §8` 已写；`说明.txt` 未提 wed=0 测试态，可补）。

### P2-7：`M3a` 列为回退选项但未标"WiFi 失败版/不建议"
- `flash_plan` L120/`M3_acceptance` L132/`说明.txt` 列"M3a 备份仍可用"；M3a 的 wpad 启动 bug 使 AP 不起，回退到 M3a 等于 WiFi 不可用；且 tclinux `0x536d82`、旧 key、params FAIL。**修复**：标注"M3a=WiFi 失败历史版，不建议回退；如必须：`--tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x536d82`，预期 WiFi 3 项+params FAIL"。

### P3（小项）
- `flash()` flagA 读回失败提示 "flagB=B, flagA old -> still A if flagA old valid"：若 flagA 实际写成 B 则进 B（镜像已校验，正常）；措辞可改"flagA 状态未知：A/B 均可启动；重跑 flash 或 rollback"。
- `M3 NPU RX init` 标签写 "npu_rx=0: model/NPU RX log only" 但该日志在 npu_rx=1 时也有（不区分）；由 params 项区分。可在 postcheck 加 `grep -q 'started: 0' /sys/kernel/debug/ieee80211/phy0/mt76/npu_rx`（npu_rx=0 必过；M3b 会失败，需仅 M3c 启用）；验收清单已写"npu_rx debugfs started 0"，建议补全路径 `/sys/kernel/debug/ieee80211/phy{0,1}/mt76/npu_rx`。
- `M3 NPU fw version / NPU active`：npu_rx=0 时 "NPU active" 仅指 NPU 固件/PPE，不是 NPU RX；标签可改"NPU fw/PPE active"。
- `--tclinux` 子串匹配不拆逗号/不归一化前导零：M3c/M3b/M3a/M2 现值均无前导零，OK；将来若字段变化（如 `0x0cc`）需注意；可改为解析 cmdline 的 B five 元组比较（更稳）。
- `postcheck --mode auto` 若在 rollback 后 <~10s 运行，旧 OpenWrt 的 22 仍开 → 可能误判 openwrt；plan 等 70–85s 正确，可在 `rollback` 提示强调"等 70–90s 再 auto"。
- `说明.txt` 第 12 条"【当前运行 = M3c…】"在刷入前不准确（后文有"待刷/已刷以 flash_exec_log 为准"）；刷后请更新。
- `out/SHA256SUMS.txt` 不含 `root.squashfs`（在 `out/build/SHA256SUMS.txt`，11/11 OK）；可加注。
- `flash_plan §7.8` "rootfs 末尾 0x5766ee <0x3000000" 为相对值；绝对末 0x2e767ba（data）/0x2e76a62（total）<0x3000000，余量 1,611,846/1,611,166（数字本身正确）。
- M3b 的 5G ch153 HE80 非 DFS，5G 起得快（~50s）；回退 M3b 等 ≥120s 即可（与 M3c 的 140–150s 不同）。
- 当前 `/tmp` 有 `_bench64.bin`/`_wifi_results`、overlay `/www` 有测试页 → flash 写 mtd10 清 overlay + tmpfs 重启清空 → M3c 无残留（已核 M3c rootfs 无测试页/无 _* 文件）。

---

## 7. 已核实 / 未能核实（诚实边界）

**已核实（实测/独立复算）**
- 设备当前只读状态（§1 全表）；A 槽 stock mtd3ro/mtd6ro；B=M3b KernelB；flag 双 B；overlay 内容；参数/模块/EEPROM/debugfs/flowtable/WiFi/启动时序；SSH key、root 口令 hash、dropbear 配置；回退/刷写通道（SSH、wget 取 9010、mtdblock/mtdXro 节点、host 可达、9014/9012 空闲、9010 服 M3c 且 GET sha 相符）。
- 产物/备份 SHA 与 `x3_verify_out.py`；M3c rootfs 解包内容（key/EEPROM/ko/modules.conf/90-x3-wed/wireless/无测试页/文件清单与 M3b 相同）；M2/M3a/M3b/M3c 的 tclinux 值；M2 内核 6.18.54 与无 airoha fw（→16/16）；M3b/M2/M3a 旧 key、PasswordAuth on。
- `x3_flash.py`/`x3_verify_out.py` 代码逐行（postcheck 33 项计数与断言、rollback/flash 顺序与读回、auto/stock 分支、tclinux 处理、检查点/失败语义）；当前 boot 的 5G CAC 时序（109.5s）；postcheck 各断言在当前态实测满足（除 wed=Y/tclinux 新值，二者由 M3c rootfs/cmdline 推导）。

**未能核实（受只读约束/尚未发生）**
- 未执行 rollback / flash / preflight / stockB / postcheck；未重启/刷写设备 → **未实测 stock A 启动/后门、未实测 M3c 首启/二启 33/33、未实测 M3c 的 wed=1,npu_rx=0 完整 postcheck**（依据：当前 boot 实测 + M3b 33/33 历史 + 10:08/10:14 A/B 实测 + 源码）。
- 未实测回退 M3b/M2/M3a 的 SSH key 失败与"补 key"步骤（由解包+代码推得）；未实测密码 SSH 登录（仅口令学验证 + 配置核对）。
- 未实测 hostapd OBSS 在 ch36 上的行为；未测 CAC 期间 `iw dev phy1-ap0 info` 的宽度显示（早跑假 PASS/假 FAIL 边界只能从接口创建 48.6s/forwarding 109.5s 推断；plan 等 ≥140–150s 可规避）。
- 未实测 `--tclinux` 带前导零/错误值行为（仅读代码）；未测 mtd7/mtd10 写入耗时（引用 M3b 历史日志 4.2s/21.3s）。
- 未审 `audit_m3c_image.md`/`audit_m3c_wifi.md`（当时尚未落盘；本报告只覆盖 flash/rollback/postcheck/验收）；未复核 EEPROM 内容/驱动补丁细节（属 image/wifi 审核范围；仅核 sha/大小/参数行为）。
- 未做 WiFi 吞吐/路由/NAT 测试（非本审核范围/无受控客户端）。

---

## 8. 最终判定

**GO-with-notes**：按 `flash_plan.md §7.8` 步骤（rollback → 等 70–85s → postcheck auto → flash → **等 ≥140–150s** → postcheck `--tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ee` 期望 33/33 → 二次重启 ≥140–150s → 33/33 + 人工验收）执行即可。刷前建议：备份 `/tmp/x3_ssh_key` 到持久目录（P2-4）；不改 9010 服务；不跑 preflight/stockB/write-test。刷后若仅 WiFi 项早失败→等 20–30s 重跑；若 `wed=1` 相关异常→SSH 改 `wed_enable=0` 重启或 `rollback`。**回退文档需按 P1-1/P1-2 补全**（M3b/M2/M3a 旧 key + 32/33 预期 + M3a 不建议）；`x3_flash.py` 的 "60-90s" 提示与 params 断言偏松建议按 P2-1/P2-2 修（不阻塞本次刷入）。

---

## Round 2 (re-audit) — M3c rebuild #2（2026-12-31 11:05；docs/tools updated）

> 审核人：audit-m3c-flash｜时间：2026-12-31 10:58–11:05 CST｜约束同轮1：**未刷写/未改设备/未改 out**；仅只读 SSH、本机解包/`sha256sum -c`/`x3_verify_out.py`/HTTP GET。
> 结论：**GO**（可刷）。轮1 的 2 项 P1（回退 key/32-33）与 P2-1（60–90s 文案）、P2-2（wed 断言）、P2-4（key 备份）、P2-5（mtd10ro caveat）、P2-7（M3a 标注）均已在 tools/docs 落实；**无 P0、无 P1**；仅余 P3 级文档精度项（见 §R2-4）。新产物哈希/tclinux/权限/模块/EEPROM/备份/服务/设备前置全部独立复核通过。

### R2-1 新产物独立复核（全部与 lead 值一致）
| 项 | 实测 | 判定 |
|---|---|---|
| `out/KernelB.bin` | 4,419,672B `278cc2f7…d1f6c` | ✓ |
| `out/KernelB.pad` | 5,242,880B `8a50f533…672ca` | ✓ |
| `out/RootfsB.bin` | **5,728,830B**（0x576a3e）`5177983c…da790` | ✓（轮1 为 5,728,866；-36B） |
| `out/RootfsB.pad` | 29,360,128B `cf281bfd…9a701` | ✓ |
| `out/build/root.squashfs` | 5,727,946B `e7a19493…7404e`（=`m3-work/m3c/root.squashfs`） | ✓ |
| `x3_verify_out.py --outdir out` | **PASS**；`B tclinux_info five: ['0x436f58','0x6d5c','0x42fe87','0xcc','0x5766ca']`；HDR2 total `0x437058`/CRC `0x6c74e113`/FIT `0x436f58`/koff `0x6d5c`/klen `0x42fe87`；RootfsB total `0x576a3e`/off_strings `0x57683c`/data@`0xcc` len `0x5766ca`/bytes_used 5,727,946；flags B=`010100000000000000000000de01aa3f`、A=`000000000000000000000000842a3990` | ✓ |
| SHA 校验 | `out` **6/6 OK**、`out/build` **11/11 OK**；`pack.log`/`verify.log` 与实测一致 | ✓ |
| KernelB vs M3b | `cmp -l` 仅 3 字节：偏移 85/86/87（=0x54/0x55/0x56）`66 6d 53 → ca 66 57`（rlen 0x536d66→0x5766ca）；HDR2 CRC/FIT 不变 `0x6c74e113`/`0x436f58` | ✓（文档"0x54..0x56"正确） |
| 布局/容量 | KernelB < 0x500000 余 **823,208**（<0x4E0000 余 692,136）；rootfs 5,727,946 ≤ 0x6fff34 余 **1,611,882**；数据末 = 0x29000cc+0x5766ca = **0x2e76796**；RootfsB 总末 = 0x2e76a3e；均 < 0x3000000（余 1,611,882 / 1,611,202）；A 区 0x300000..0x2400000 与 rootfs_data 不重叠 | ✓（注：文档"绝对 0x2e766ca"=0x2900000+data_len，不含 0xcc 的 204B；见 §R2-4 P3-1） |
| `keys/` | `x3-owrt/keys/x3_ssh_key` 600，sha `32275306…` = `/tmp/x3_ssh_key`（仍可 SSH 登录设备）；`.pub` sha `d0d7c298…` == M3c rootfs `authorized_keys`（= `IN5IDTco… x3-m3b`，与 `/tmp` 公钥一致） | ✓（轮1 P2-4 已修；私钥已持久备份） |
| 备份未动 | M3b `68cdc9fe…`/`99037330…`、M2 `45b80f88…`/`4eb1af15…`、M3a `98701b86…`/`331f86fa…` 与轮1 完全一致；三者 `SHA256SUMS` 各 **6/6 OK** | ✓ |

### R2-2 M3c rootfs 解包复核（独立 `unsquashfs4`，从 `RootfsB.pad` @0xcc 取 5,727,946B）
- **权限（轮1 P0 修复）**：`unsquashfs -ll` 共 1239 项 = **885 `-rwxr-xr-x` + 219 `lrwxr-xr-x` + 131 `drwxr-xr-x` + 2 `-rw-r--r--` + 1 `-rw-------` + 1 `crw-------`**，与 lead 声明一致。非 755 项仅：`dev/console crw-------`、`etc/dropbear/authorized_keys -rw-------`、`etc/modules.conf -rw-r--r--`、`lib/firmware/mediatek/mt7916_eeprom.bin -rw-r--r--`。**与可工作的 M3b 基线对比**：M3b = 888 个 755 文件 + 219 链接 + 131 目录 + dev/console（即本轮仅把 `authorized_keys`/`modules.conf`/`eeprom` 三个文件收紧为 600/644/644，其余与 M3b 逐项同构）→ **clean boot 期望成立**（ubusd uid81 可读/执行；`/etc/init.d/*`、`/etc/uci-defaults/*`、`/lib/netifd/wireless/mac80211.sh`、hotplug 脚本均 755 可执行；dropbear 以 root 读 600 authorized_keys；kmodloader root 读 644 modules.conf；firmware loader root 读 644 eeprom）。文件清单与 M3b **逐项相同**（diff 为空；无测试页/无新增残留；`/www` 仅 `index.html`/`cgi-bin`/`luci-static`）。
- **6 个改动文件**：`authorized_keys`=仅新 key（`IN5IDTco…`，1 行，旧 key 移除；88B）；`modules.conf` 末行 `options mt7915e wed_enable=1 npu_rx=0`（注释注明 0444 仅加载时）；`90-x3-wed` 写 `wed_enable=1 npu_rx=0`；`wireless` radio0 ch9 HE40 noscan=1 / radio1 **ch36 HE160**；`mt7916_eeprom.bin` 4096B sha `3ee61800…` md5 `606fa754a1a7239775212b49a07d0af4`（=轮1；未变）；`mt7915e.ko` 1,140,796B sha **`acf62b82d3daf903f4c032a39c48a162516952e0b0f2fe9ce563869dab3dd573`**，`strings` 有 `npu_rx`/`__param_npu_rx`/`mt7915_npu_rx_*`，`vermagic=6.18.64 SMP mod_unload ARMv7 p2v8`（与 `uname -r` 6.18.64 匹配）；源码 `m3-work/src/mt76-master/mt7915/npu.c:94` 与 `patches-m3/wifi-cal/mt76-npu-rx-module-param.patch:8` 均为 `module_param_named(npu_rx, npu_rx_enabled, bool, 0444)`；`m3-work/mt7915e.npuroff.ko` 与 rootfs 内 ko 同 sha（构建链一致）。**0444 含义**：sysfs `npu_rx` 只读（运行期不可改，只能 `/etc/modules.conf` 加载时设）；postcheck 只读 `cat`，不受影响。**未实机加载新 ko**（需刷入；但与测试用 `c0fed77f` 同源、仅参数权限 0644→0444，风险极低；刷后首启核对 `ls -l /sys/module/mt7915e/parameters/npu_rx` 为 `r--r--r--`）。
- 其它：`etc/shadow` 仍 755（与 M3b 同；首启 `99_x3_setup` chmod 600；非新增问题）；rootfs 无 dropbear host key（首启生成，同 M3b）；`/etc/config/wireless` 925B 同 M3b 大小。

### R2-3 `tools/x3_flash.py` 变更复核
- **params 断言**（L504）：`(('NPUPARAM:N' in o3b) or ('NPUPARAM:0' in o3b)) and (('WEDPARAM:Y' in o3b) or ('WEDPARAM:1' in o3b))`，标签 `M3 mt7915e params (npu_rx=N; wed_enable=Y)`。**M3c**：`wed_enable=1→Y`、`npu_rx=0→N` → PASS ✓（bool sysfs 打印 Y/N，当前设备 `wed_enable=N`/`npu_rx=N` 已实证）。**当前测试 overlay（wed=0）**：`WEDPARAM:N` → 该唯一项 FAIL → 32/33（by design；**不要**在刷前跑 postcheck 误判）；**M3b 回退**：`WEDPARAM:Y`、`NPUPARAM:` 空 → 仅该项 FAIL → **32/33**（与文档一致）；**M3a**：wed=Y、npu_rx 缺 → 该项 FAIL + WiFi 3 项（APs/widths/hostapd；M3a hostapd 未注册 ubus）→ 预计 **29/33**（文档写 "~30/33"，近似可接受，见 §R2-4 P3-2）；**M2** 不触发 M3 块（6.18.54、无 airoha fw）→ 16/16 ✓。计数仍 16+17=**33**。
- **flash 完成文案**（L261）：`reboot issued; M3c: wait >=140-150s (5G ch36 HE160 DFS CAC 60s; 2.4G/SSH earlier) then postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ca` → 与实测时序（5G 109.5s）及新 tclinux 一致 ✓（轮1 P2-1 已修）。`rollback`/`stage1`/`stockB` 仍 "60-90s"（stock A/B 适用；保留合理）。
- **tclinux**：`--tclinux` 子串匹配未变；新值 `0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ca` 与 `verify_out`/打包值一致，且为 cmdline B five 原样子串（A five 不同）；`M2_TCLINUX` 默认值仍正确（`0x39f1fc,…0x4e3a52`）；无旧 M3c 值硬编码（tools 中仅 M2 默认与新 flash 文案）。
- `rollback`/`flash` 两阶段/读回/A 槽校验逻辑未变（轮1 已逐行核）；新 pads `8a50f533…`/`cf281bfd…` 走同一路径，`check_local_images` M3c：kern_fit 4419416、kern_len 4390535、rootfs_len 5727946、rootfs_total 5728830。

### R2-4 文档复核（轮1 P1/P2 修复确认）
- **`flash_plan.md §7.8`**：新产物值/HDR/tclinux/余量/0x54..0x56/权限 P0 说明 ✓；步骤①–⑥（rollback→70–85s→auto→flash→**≥140–150s**→postcheck `--tclinux …0x5766ca` 33/33 + wed=Y/npu_rx=N + debugfs started 0→二启→人工/复测）✓；**回退段**：M3b `out-m3b-20261231/` + **9014**、旧 rootfs authorized_keys 是丢私钥旧 key → **先 root 口令 `f1ber@dm!n334450` 登录 `echo <新公钥> >> /etc/dropbear/authorized_keys`**、新 postcheck 预期 **32/33** 仅 params FAIL；M3a ~30/33 不推荐；M2 `out-m2-20261230/` + **9012** → 16/16 同样补新公钥；**运行态 `mtd10ro` ≠ pad 属正常**（overlay 重叠；仅刷写前读回有效）；**无 OBSS 153→149**（旧 ch153/80MHz 观察）；新 key/root 口令不变 ✓。**§8 M3c 知情/授权项**已更新（11:05 rebuild #2、新 tclinux、wed=Y/npu_rx=N、回退 32/33/9014、轮2 GO 后执行）✓。
- **`M3_acceptance.md §14`**：11:05 重打包 #2、新产物/0x54..0x56/余量/权限 P0/0444/未 strip、实测区间（wed=1 477–536/351–381；直连 465–500/316–337）、验收清单（mtd7ro=`8a50f533…`、mtd10ro=`cf281bfd…`、flags `40e51ca7…`、≥140–150s、33/33、`acf62b82…`/`606fa754…`、ubusd uid81 等 ps 检查、回退 32/33/16/16/~30/33）✓；旧 M3b 值仅出现在 §13/历史行 ✓。
- **`out/说明.txt`**：M3c 行（第 12/18 条）已换新产物/tclinux/权限 P0/0444/新 key、回退（9014/9012、旧 key→口令补新公钥、M3b 32/33、M3a 不推荐、M2 16/16）、mtd10ro caveat、无 OBSS 153→149 ✓；"当前包 = M3c…**待审核/待刷**"（刷前准确；轮1 "当前运行=M3c" 误写已修）✓。`README-M3.txt` 新值/打包命令/回退 32/33 ✓。
- **`RE_X3.md §12.4` / `m3_port_notes.md §10` / `M2_M3_plan.md §9` / `benchmark.md §8` / `patches-m3/wifi-cal/README.md`**：均已更新（新值、0444、权限 P0、32/33、9014/9012、keys/、`wed=1` 477–536/351–381；benchmark 153→149 仅作旧 ch153/80MHz 说明）✓。
- 旧 M3c 值（`4c06f0bb/d51d0e34/49c054fe/c5312d9d/6cce39aa/0x5766ee/0x576a62/5,727,982/5,728,866/c0fed77f`）**仅存于 M3b 历史/构建历史行**，M3c 当前章节不再出现 ✓。
- `flash_exec_log.md §9` 尚未写（未刷，预期；刷后补）；`M3_acceptance`/`说明` 标"待审核/待刷"正确。

### R2-5 设备/服务/时序（只读实测，11:00 CST）
- 设备仍为原 boot（uptime 2496s，~10:18 启动；未重启）：B=M3b KernelB（`mtd7ro=68cdc9fe…`）、flags `mtd1ro=mtd2ro=40e51ca7…`、A stock（`mtd3ro=e4df7f7d…`/`mtd6ro=f9891045…`）、cmdline B=`…0x536d66`；`mtd10ro=f452fa06…`（运行态 overlay 持续写，**再次实证 ≠ pad 属正常**）；overlay `modules.conf` 仍 `wed=0 npu_rx=0`，参数实测 `wed_enable=N`/`npu_rx=N`；overlay 模块 `c0fed77f`（旧 0644）、EEPROM `3ee61800`；`/etc/dropbear/authorized_keys` 2 行含 `IN5IDTco…`；SSH key 可登录；`wget` 可取 9010 `flag-A=250e4347…`（轮1 实测，9010 未变）。
- 主机：`9010` 现服**新 M3c**（GET KernelB.pad=`8a50f533…`、RootfsB.pad=`cf281bfd…`、flag-B=`c5f38437…`、flag-A=`250e4347…`，与本地一致）✓；`9014`/`9012` 空闲（仅 9010/9011/9013/5201 监听）→ M3b/M2 回退可另起服务 ✓；`x3-owrt/keys/` 私钥备份 600 ✓。
- 时序：与轮1 同（当前 boot 实测 5G `DFS-CAC-COMPLETED`/forwarding 109.5s、2.4G 47.4s、overlay 21.1s；新 rootfs 仅 3 文件权限/模块参数权限变化，不改变启动路径）→ **≥140–150s** 仍正确；若仅 WiFi APs/widths 早失败，等 20–30s 重跑。

### R2-6 最终刷写序列（与轮1 同，仅新哈希/tclinux；最终确认）
1. （可选）`sha256sum -c out/SHA256SUMS.txt` 6/6、`x3_verify_out.py --outdir out` PASS。
2. `python3 tools/x3_flash.py rollback --outdir out --port 9010 --reboot` → 期望 stage1 `250e4347…`、stage2 两条 `28c910a5…`；等 ~70–85s。
3. `python3 tools/x3_flash.py postcheck --mode auto` → stock A（`root=/dev/mtdblock5`/`bootflag=0`/4.4.115 2024-04；自动开 telnet）。
4. `python3 tools/x3_flash.py flash --outdir out --port 9010 --reboot` → 期望：local images OK（kern_fit 4419416/kern_len 4390535/rootfs_len 5727946/rootfs_total 5728830）；A slot OK；下载 `8a50f533…`/`cf281bfd…`；`mtd7ro=8a50f533…` OK；`mtd10ro=cf281bfd…` OK（启动前读回）；`mtd2ro`/`mtd1ro=40e51ca7…` OK；A 槽复核；`ALL WRITES VERIFIED`；`reboot issued; M3c: wait >=140-150s … --tclinux …0x5766ca`。
5. **等 ≥140–150s**。
6. `python3 tools/x3_flash.py postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ca` → 期望 **33/33**（`WEDPARAM:Y`、`NPUPARAM:N`、`M3 mt7915e params` PASS；`W40: 40`、`W80: 160`；`HAPD:1`；`tclinux_info B` 新值；PPE not-triggered；flowtable ft flags offload；无 `Hardware flow offloading`）。
7. 人工：`ls -l /sys/module/mt7915e/parameters/npu_rx`（`r--r--r--`）、`npu_rx` debugfs `started: 0`、ko=`acf62b82…`、eeprom md5=`606fa754…`、`ps` 见 ubusd(uid 81)/dropbear/uhttpd/wpad/ntpd/dnsmasq（权限修复验证）、5G ch36 160MHz/23dBm、2.4G ch9 40MHz、`authorized_keys` 仅新 key、`/www`/`/tmp` 无残留、`mtd7ro=8a50f533…`、`mtd10ro` 会变（勿校验）、A 槽 stock、oops=0。
8. 二启（≥140–150s）→ 再 33/33 + 持久化 + 客户端重连；记录到 `flash_exec_log.md §9`/`M3_acceptance §14`/`说明`（"待审核/待刷"→已刷）/`RE_X3`/`benchmark`。

**回退**（与轮1/文档一致）：A 槽 `rollback --outdir out --port 9010 --reboot`（M3c SSH key 可用）或串口 `fhbootflag set 0`；M3b：9014 服 `out-m3b-20261231/`，stock A 下 `flash --outdir out-m3b-20261231 --port 9014 --reboot`，等 ≥120s，**root 口令登录补新公钥**（`x3-owrt/keys/x3_ssh_key.pub`）后 `postcheck --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66` → **32/33**（仅 params FAIL）；M2：9012 服 `out-m2-20261230/`，`flash --outdir out-m2-20261230 --port 9012 --reboot`，补 key 后默认 tclinux → **16/16**；M3a：不推荐（`~30/33`，WiFi 失败版）。

### R2-7 剩余项（均 P3；不阻塞）
- **P3-1 文档算术标注**：`rootfs 末尾…绝对 0x2e766ca` = 0x2900000+data_len（不含 0xcc 的 204B）；真正数据末 = **0x2e76796**，RootfsB 总末 = **0x2e76a3e**；余量 1,611,882（数据末）/1,611,202（总末）均正确、都 <0x3000000。建议措辞"绝对（按分区基址+data_len 记）0x2e766ca；实际数据末 0x2e76796；RootfsB 总末 0x2e76a3e"。`flash_plan`/`M3_acceptance`/`说明`/`README-M3`/`RE_X3` 同一写法，改一处口径即可。
- **P3-2 M3a 预期数**：文档写 M3a "~30/33"；按新 params 断言 + M3a WiFi 3 项（APs/widths/hostapd；M3a hostapd 未注册 ubus）预计 **29/33**（若 hostapd 对象存在则 30/33）。M3a 不推荐，非阻塞；可写"29–30/33"。
- **P3-3 回退补 key 步骤路径**：`flash_plan §7.8` 写 `echo <新公钥> >> …`，建议直接写 `cat x3-owrt/keys/x3_ssh_key.pub | ssh root@192.168.1.13 'cat >> /etc/dropbear/authorized_keys; chmod 600 /etc/dropbear/authorized_keys'`（`说明`/`RE_X3` 已提 `keys/`）。`M3_acceptance §14` 回退项同理补路径。
- **P3-4 新 ko 未实机加载**：0444 版本只在构建层核对（源码/sha/vermagic/同源）；刷后首启核对 `ls -l /sys/module/mt7915e/parameters/npu_rx`=`r--r--r--` 且 postcheck 33/33 即实证。
- **P3-5 `/etc/shadow` squashfs 内仍 755**（与 M3b 同；首启 chmod 600；继承项，可后续硬化，不必为此重打包）。
- **P3-6 `flash_exec_log.md §9` 待刷后补**；`M3_acceptance`/`说明` "待审核/待刷" 刷后更新（当前准确）。

### R2-8 未能核实（同轮1 边界）
未执行 flash/rollback/postcheck/重启 → 未实测 M3c 首启/二启 33/33、新 ko(0444) 实际加载、权限修复后的 ubusd uid81 等进程、5G 160MHz 冷启动（时序沿用当前 boot 实测）、M3b/M2 回退补 key 操作、hostapd OBSS 行为；上述均由当前 boot 实测 + M3b 基线（同权限骨架、33/33×2）+ 解包/源码/代码推演支撑。未审 `audit_m3c_image.md`/`audit_m3c_wifi.md` 轮2 正文（各自范围）。

### Round 2 判定：**GO**
新产物（哈希/tclinux/权限/模块/EEPROM）、工具断言/文案、回退文档（9014/9012、旧 key→口令补新公钥、M3b 32/33、M2 16/16、M3a 不推荐、mtd10ro caveat、≥140–150s、无 OBSS 153→149）、备份与 9010 服务、设备前置全部复核通过；轮1 P1/P2 已闭环；仅余 P3 文档精度项。按 §R2-6 执行即可。
