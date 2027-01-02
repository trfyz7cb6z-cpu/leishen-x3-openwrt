# audit_4 增补 8（M3b 增量复核：WiFi AP 修复 rootfs delta + 新 out 独立复算 + 文档/备份一致性 + GO/NO-GO）

> 审核员：audit-4（独立）。时间：2026-12-31 01:24–01:35（Asia/Shanghai）；快照 01:31。
> 范围：`x3-owrt/out/`（M3b，01:23–01:24）、`out/build/`、`out-m2-20261230/`、`m3-work/out`（M3b 产物）、`m3-work/out-m3a-20261231/`（M3a 备份）、`m3-work/openwrt/{files,bin}`、`m3-work/logs/build9.log`、`patches-m3/wifi-ap-only/`、`reports/{M3_acceptance,flash_plan,m3_port_notes,README,RE_X3,M2_M3_plan,flash_exec_log,benchmark}.md`、`out/说明.txt`、`out/README-M3.txt`。
> 约束：**未刷机、未写设备、未改任何既有文件**（仅新增本文件）。设备侧只读 SSH（无 postcheck/无写）：当前 = **M3a 内核/rootfs + overlay 覆盖 2 个 M3b 文件**（见 §3）。独立验证：`/tmp/audit4/final_check8.py`（M3b 参数）与直接命令；**未重跑 M3a 全量**（见 addendum7）。

---

## 0. 结论

| 项 | 结论 |
|---|---|
| ① rootfs delta | **PASS（含 1 处口径修正）**。M3a→M3b 实际变化：**2 个功能文件**（`etc/init.d/wpad` 1262→879 `f0d076ce…`；`lib/netifd/wireless/mac80211.sh` 8607→8638 `26214fec…`，单行守卫 `length(supplicant_data) > 0 && fs.access(...)`）+ **2 个 luci-base 构建期版本文件**（`usr/share/ucode/luci/version.uc`、`template/header.ut`：`0.261230.58469→62494`）+ apk db（`installed`/`scripts.tar.gz`）；条目仍 888 f+219 l+131 d=1238、inodes 1239；无其它内容/权限/链接变化。**不是"仅 2 文件"**：luci-base 版本后缀=构建时刻 UTC 秒（58469s≈16:14:29Z≈00:15 CST；62494s≈17:21:34Z≈01:21 CST）→ 每次重建必变；因此 **M3b manifest 不是 `02f24d4c…`**：bin manifest=`0c2b3525…`（149 行，仅 `luci-base 0.261230.62494` 一行不同；`out/build/` 那份仍是 M3a `02f24d4c…`，见 §2）。修复逻辑/权限/内容正确（§1）。 |
| ② 新 out | **PASS**。`out` 6/6、`out/build` 11/11 `sha256sum -c` OK；`x3_verify_out.py` PASS：B five **`[0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66]`**、HDR2 total `0x437058`/CRC `0x6c74e113`/klen `0x42fe87`/rlen `0x536d66`、FIT `0x436f58`、RootfsB total `0x5370da`/off_strings `0x536ed8`/data `(0xcc,0x536d66)`/bytes_used 5,467,494；`out == m3-work/out`（产物/日志 12 项同名同哈希，README 除外）；**独立 `x3_image_pack` 重打包 6/6 与 out 逐字节一致**；rootfs 数据末 `0x2900000+0xcc+0x536d66=0x2e36e32 < 0x3000000`（距 rootfs_data **1,872,334 B**；≤`0x6fff34` 余 **1,872,334**）；KernelB 余量 823,208/692,136；KernelB 仅 HDR2 rlen 2 字节变（FIT/U-Boot 读窗、fdt@1 `(0xf4,27631)`、kernel@1 `(0x6d5c,0x42fe87)`、trailer 窗与 M3a 同）；Image/dtb/ELF/dtb 13 分区/rootfs sysupgrade 布局均复核（§2）。 |
| ③ out/build | **条件 PASS（P2/P3 分拣）**：11/11 校验通过，但其中 **2 项是 M3a 内容**：`openwrt-airoha-…manifest`=`02f24d4c…`（luci-base 58469；M3b rootfs/bin 为 62494/`0c2b3525…`）、`openwrt-sha256sums.txt`=`275418d0…`（M3a：initramfs `b7d11c76…`/sysupgrade `706c9a85…`/manifest `02f24d4c…`/profiles `97b2ca63…`；bin/sha256sums M3b=`29c2df89…`/`1cc81905…`/`0c2b3525…`/`bc85cb22…`）。`out/build.log`/`pack.log`/`verify.log` 亦 M3a（00:16–00:17）；build9 日志仅在 `m3-work/logs/build9.log`（RC=0 01:23:22，111 行，0 error/warning；`package/kernel/mac80211 compile` + `package/index`）。**不阻塞刷机**（X3 只用 KernelB/RootfsB/flag；out 自身 6 项与 out/build 的 Image/dtb/root.squashfs 均 M3b 正确），但"manifest 149 同 02f24d4c"不成立、`out/build` 自述需修（§4-1）。 |
| ④ 备份/服务 | **PASS**。`out-m2-20261230` 完整（M2：45b80f88/4eb1af15…）；`m3-work/out-m3a-20261231` = M3a（KernelB.pad `98701b86…`、RootfsB.pad `331f86fa…`、RootfsB.bin `fd4b1884…`）；`m3-work/out` = M3b 产物（01:23）但日志/README/verify_rootfs 仍 M3a（00:16–00:19）。**主机 192.168.1.15:9010 现服 M3b**（实测 GET：`KernelB.pad 68cdc9fe…`、`RootfsB.pad 99037330…`、SHA256SUMS 新值）→ 可直接 flash。 |
| ⑤ 文档 | `说明`（01:24）/`README-M3`/`M3_acceptance §10-11`/`m3_port_notes`/`flash_plan §7.7` 已更新 M3b 值（`0x536d66`/`14ce0b10…`/5,467,494/`0x5370da`/`0x536ed8`/余量 1,872,334 ✓；STA 限制、root-in-jail、live 验证、M3a 记录/备份均写明）。**残留 P2/P3**：`flash_plan:111/:118` 仍"当前 M2 在 B"（实为 **M3a 在 B**）；`README:4`/`RE_X3`/`M2_M3_plan`/`port_build`/`flash_exec_log` 仍 0 处 M3a/M3b/M3 值（M3a 00:50 上机未记入 `flash_exec_log §7`）；`m3_port_notes:96` 仍 `0x6fff34（7,340,852）`（应 7,339,828；1,872,334 对）；`M3_acceptance:67` 仍"M3a wpad 脚本标准"（M3b 已自定义）；`README-M3` 仍写 `out/build/verify_rootfs.log`/`m3-work/out/rootfs/`（已不存在）与"00:20"；`out/build` 2 项 M3a（§4）。 |
| ⑥ 阻塞/判定 | **无 P0/P1/P2 阻塞 → M3b PASS / GO（可刷）**。P2 仅文档/暂存一致性（§4-1/2，可刷前顺手改或刷后补）；功能验证：live 已证 2 个 M3b 文件（M3a+overlay）下 AP 起、双频/客户端关联；**clean M3b 首启**（少 luci 版本元数据差异 + 新 tclinux `0x536d66`）待刷后确认。回退：`rollback` 回 A；M2 备份可用（9010 现服 M3b，回刷 M2 需 9012，见 addendum7 §8.3-1）；M3a 备份在 `m3-work/out-m3a-20261231`（如需）。 |

---

## 1. ① rootfs delta（独立解包 M3a vs M3b）

- M3a：`out-m3a-20261231/RootfsB.pad[0xcc:0xcc+0x536d82]` → squashfs `4bd178a0…`；M3b：`out/build/root.squashfs` → `14ce0b10…` 5,467,494（-28 B）。`unsquashfs` 双份展开（仅 /dev/console 警告）→ `diff -rq`：**8 条**：
  1. `etc/init.d/wpad`（1262→879；`f0d076ce43d7270b797b46cef5f4a668e03eac9b9b7696c2c880e8af2fb54019`；755）。
  2. `etc/rc.d/K21wpad`、`S19wpad`：diff 仅因符号链接目标（`../init.d/wpad`）内容变化（目标未变）。
  3. `lib/netifd/wireless/mac80211.sh`（8607→8638；`26214fecd90b252f1227a60b33fa053922f5f10c35b907e048e1224e4ff6d5da`；755）。
  4. `usr/share/ucode/luci/version.uc`：`revision='0.261230.58469'→'0.261230.62494'`；`template/header.ut`（编译模板）：仅 `/luci.js?v=0.261230.58469-`→`…62494-`（`strings` diff 1 行）。
  5. `lib/apk/db/installed`（luci-base 的 C/V/S/Z 校验与 `scripts.tar.gz` 内 luci-base 脚本名/哈希；`C:Q1T985…→Q1VMY9…`、`V:58469→62494`、`S:172575→172578`）。
- 条目/权限：888 文件+219 链接+131 目录（同 M3a）；`wpad`/`mac80211`/`hostapd`/`wpa_supplicant`/`capabilities/wpad.json` 权限同 M3a；`/usr/sbin/wpad` 仍不存在。
- **功能文件核对**：
  - `etc/init.d/wpad`（M3b）：`start_service` 仅 `if [ -x /usr/sbin/hostapd ]` → `mkdir -p /var/run/hostapd; chown root:root`；`procd_set_param command /usr/sbin/hostapd -s -g /var/run/hostapd/global`；`respawn 3600 1 0`；`limits core="unlimited"`；`[ -x /sbin/ujail -a -e /etc/capabilities/wpad.json ] && { procd_add_jail hostapd; procd_set_param capabilities /etc/capabilities/wpad.json; procd_set_param no_new_privs 1; }`；**无** `user network`/`group network` → root；**无** wpa_supplicant 分支；`NAME=wpad`、`START=19/STOP=21` 同；S19/K21 链接保留。与 `patches-m3/wifi-ap-only/etc-init.d-wpad` 同哈希。
  - `wpad.json`（同 M3a `8abee2b7…`）：bounding/effective/ambient/permitted/inheritable = `CAP_NET_ADMIN`+`CAP_NET_BIND_SERVICE`+`CAP_NET_RAW`；root-in-jail + `no_new_privs` 下 caps 受此限制（live `ujail -C /etc/capabilities/wpad.json -c -A 103` 实测）。
  - `mac80211.sh`（M3b）：仅 1 行 `if (fs.access('/usr/sbin/wpa_supplicant', 'x'))` → `if (length(supplicant_data) > 0 && fs.access('/usr/sbin/wpa_supplicant', 'x'))`；`supplicant_data=[]`（:213）AP-only 为空 → 跳过 `supplicant.setup`；`hostapd.setup(data)`（:307）不守卫；`supplicant.start` 原有 `length(supplicant_data)>0` 守卫维持；`hostapd.setup` 之后 `hostapd.start`；其它 `supplicant` 引用（:39 `global.ubus.call('wpa_supplicant','config_set',…)`）在非 AP 路径（live AP 正常，不触发）；`wpa_supplicant -vmesh` 仅在 mesh 分支。
  - `usr/sbin/wpa_supplicant` 仍在（`dad38c1e…`，同 M3a，1,348,157；未启动/未用）；`hostapd` 同 M3a（`2d080430…`）；`/etc/capabilities/wpad.json` 同。**STA 不可用**（设计；若用户配 STA vif → `supplicant_data` 非空 → `supplicant.setup` 会等 `wpa_supplicant` ubus 30s；AP-only 镜像，文档已写明；P3 记录）。
  - 包仍 149（`wpa-supplicant-mbedtls` 保留但未用；`wpad` 不存在；AP-only 说明已入 `说明`/`README-M3`/`M3_acceptance §10`）。
- **live 实机验证（只读 SSH，01:25–01:31）**：当前 = M3a 内核/rootfs；`/overlay/upper/etc/init.d/wpad`=879B `f0d076ce…`、`/overlay/upper/lib/netifd/wireless/mac80211.sh`=8638B `26214fec…`（与 M3b/patch 逐字节同）；`/proc/cmdline` tclinux 仍 M3a `…0x536d82`；进程：`/sbin/ujail -t 5 -n hostapd -C /etc/capabilities/wpad.json -c -A 103 -- /usr/sbin/hostapd -s -g /var/run/hostapd/global`（root）+ `/usr/sbin/hostapd`，**无 wpa_supplicant**；`ubus list`：`hostapd`、`hostapd-auth`、`hostapd.phy0-ap0`、`hostapd.phy1-ap0`；`iw dev`：`phy0-ap0` addr `f0:11:22:33:44:60` ch9 40MHz、`phy1-ap0` addr `f0:11:22:33:44:68` ch153 80MHz；`iwinfo` phy0-ap0 ESSID `X3` HE40 20dBm；`phy1-ap0` station `02:44:55:66:77:88` connected 983s、720.6 MBit/s HE-MCS7 HE-NSS2；`wifi status` radio0 `up=true pending=false`。→ **live 验证的是 M3a + M3b 的两个文件（overlay）**，非完整 M3b rootfs（M3b 另外仅 luci 版本元数据 + 新 tclinux/rootfs 校验值；clean 启动待刷后确认）。

---

## 2. ② 新 out 独立复算

- sha：`KernelB.bin 9230446a9b2a4f15878af428fcee4963df4a9ddb03da84b989c7ba26cea8f072`（4,419,672=0x437058）、`KernelB.pad 68cdc9feb025d7af0f69ec99dcd83b9049368dbd36cc2d000ff25380dc767255`（5,242,880）、`RootfsB.bin 46efd5062dabcaf750d6d961f67a80884743b81003a812287e1f58a0b1d92a3e`（5,468,378=0x5370da）、`RootfsB.pad 990373300649ea7535b178df9740e184400d8fa3bb69267430cc9ca874303b2e`（29,360,128）、`root.squashfs 14ce0b100ae1a8362bd05143e925e010bf9ac359d6b3383c108435a598867789`（5,467,494=0x536d66）、Image `52997093…`、dtb `6640028f…`、flags `250e4347…`/`c5f38437…` 未变——与 lead 值一致。
- `x3_verify_out.py` → **PASS**：`B five ['0x436f58','0x6d5c','0x42fe87','0xcc','0x536d66']`；`KernelB: HDR2 total=0x437058 crc=0x6c74e113 fit_total=0x436f58 koff=0x6d5c klen=0x42fe87 image=14778816`；`RootfsB: total=0x5370da off_strings=0x536ed8 data_off=0xcc data_len=0x536d66 bytes_used=5467494`。
- 独立复算（`final_check8.py` + 手动）：FIT total 0x436f58、off_strings 0x436d38、strings 0x6c、tail 0x1b4；fdt@1 `(0xf4,27631)`==dtb、kernel@1 `(0x6d5c,0x42fe87)`、load/entry `0x80088000`、hash@1==sha1(lzma)、lzma→Image；U-Boot 读窗：fdt_end 0x6ce3、sl 0x74e3、kernel_end 0x436be3、trailer 窗 [0x436be3,0x4373e3)（与 M3a 同）覆盖 strings 0x436d38..0x436da4；HDR2 仅 0x08–0x0f/0x50–0x57 变（rlen 0x536d66），CRC 仍 `0x6c74e113`。
- RootfsB：total 0x5370da、off_struct 0x38/off_rsv 0x28/off_strings 0x536ed8/size_struct 0x536ea0/size_strings 0x4e、tail 0x1b4；data `(0xcc,0x536d66)`==squashfs；layout：0xcc+0x536d66=0x536e32→align 0x536e34+0xa4=0x536ed8→+0x4e+0x1b4=0x5370da；hash@1==sha1(sq)；squashfs xz/256K/`bytes_used`=5,467,494/`inodes=1239`；U-Boot rootfs 读窗 walk 命中 `(0xcc,0x536d66)`。
- 边界：rootfs 末 `0x2e36e32`、RootfsB 末 `0x2e370da` 均 `<0x3000000`（gap **1,872,334 B** = 0x1c91ce）；`root.squashfs 5,467,494 ≤ 0x6fff34` 余 **1,872,334**（0x6fff34=7,339,828）；RootfsB total ≤0x700000 余 0x1c8f26=1,871,654；KernelB 余 823,208 / <0x4E0000 余 692,136。与 lead 给值 **1,872,334** 一致 ✓。
- 独立重打包：`x3_image_pack.py pack --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb --squashfs out/build/root.squashfs --tpl-kernel x4-re/x3_dump/mtd7.bin --tpl-rootfs x4-re/x3_dump/mtd10.bin --version 7.3.267.0_v000` → 6/6（KernelB.bin/pad、RootfsB.bin/pad、flags）与 out **逐字节一致**。
- Image/dtb/ELF：Image 14,778,816（`__bss_start-_text`=0xE181C0，raw ARM32 首字分支）、`vmlinux.elf` Entry `0xc0088000`、dtb 27,631（13 分区同序、npu/firmware-name、pcie/mt7915 phandles、switch、thermal、cpu opp）均同 M3a（未变）；`kernel.bin` 5,972,844（由同 Image/dtb 生成）；sysupgrade 11,534,620（sha `1cc81905…`）= `kernel.bin` + 0x00 pad 到 0x5c0000 + **新 root.squashfs**（0x5c0000 处逐字节匹配）+ 尾 37,814B 元数据；initramfs 11,077,180（`29c2df89…`）；`bin/sha256sums`（M3b）逐项与 bin 文件匹配 ✓。
- `out == m3-work/out`：KernelB/RootfsB 4 文件、flags、SHA256SUMS、build/pack/verify.log、npu-source 全同；仅 `README-M3.txt` 不同（out 01:24 新 1666B；m3-work/out 00:19 旧 1582B）。

---

## 3. ③ out/build / 备份 / 日志 / 9010（P2/P3 明细）

1. **out/build 2 项 M3a 内容（P2，建议刷前修）**：`out/build/openwrt-airoha-…manifest`=`02f24d4c…`（luci-base 58469）≠ M3b rootfs/bin（`0c2b3525…`，62494）；`out/build/openwrt-sha256sums.txt`=`275418d0…`（M3a sysupgrade/initramfs/manifest/profiles）≠ `bin/sha256sums`（M3b）。修法：`cp m3-work/openwrt/bin/targets/airoha/en7523/openwrt-airoha-…manifest out/build/`；`cp m3-work/openwrt/bin/targets/airoha/en7523/sha256sums out/build/openwrt-sha256sums.txt`；更新 `out/build/SHA256SUMS.txt` 对应 2 行；或明确注明"manifest/sha256sums 为 M3a 快照（X3 不用 sysupgrade/initramfs）"。**不影响 X3 flash**（`x3_flash.py` 只用 out 的 KernelB/RootfsB/flag/SHA256SUMS；out 6/6 与 out/build 的 Image/dtb/root.squashfs 均正确）。
2. **日志/README（P3）**：`out/build.log`/`pack.log`/`verify.log`（00:16–00:17）= M3a；build9 日志仅 `m3-work/logs/build9.log`（`BUILD_RC=0 2026-12-31T01:23:22+08:00`，111 行，无 error/warning；含 `package/kernel/mac80211 compile`、`package/index`）；`m3-work/out/` 的 build/pack/verify/verify_rootfs.log 与 README 亦 M3a（00:16–00:19）；`out/build/verify_rootfs.log` 不存在（README-M3 却列出；`m3-work/out/verify_rootfs.log` 00:17 M3a 版）。建议：复制 build9.log → `out/build.log`（或 `out/build9.log` 并注释），README-M3 去掉 verify_rootfs/rootfs 旧引用与"00:20"。
3. 备份：`out-m2-20261230` 完整（45b80f88/4eb1af15/546c2832/e227dd4e）；`out-m3a-20261231` = M3a（`98701b86`/`331f86fa`/`fd4b1884`）；`m3-work/out` = M3b 产物。
4. **9010**：实测 `http://192.168.1.15:9010/SHA256SUMS.txt` 给出 M3b 新值，GET `KernelB.pad`=`68cdc9fe…`、`RootfsB.pad`=`99037330…` → **现服 M3b，可直接 flash**。

---

## 4. ④ 文档一致性（最新快照 01:24；01:31 复核）

- **已正确更新**：`out/说明.txt:13/17`（M3b 全值、0x536d66、0x5370da/0x536ed8、5,467,494/`14ce0b10…`、余量 1,872,334、`rootfs 末尾 0x2e36e32`；M3b 修复/STA 限制/live 验证）；`out/README-M3.txt`（新值、`0x536d66`、余量 1,872,334）；`M3_acceptance.md §10`（根因/修复/限制/live 实证/`patches-m3/wifi-ap-only`）与 `§11`（M3a 00:50:03 flash、00:52 30/30、NPU `v8.0.0`/`NPU RX`/`registered WED0/1`/`PPE Initialization completed successfully`、WiFi 失败；M3a 备份）；`m3_port_notes` 新值（0x536d66、14ce0b10、5,467,494、0x5370da、0x536ed8、1,872,334）；`flash_plan §7.7:110/:112`（M3b 值 + `--tclinux …0x536d66`）。
- **残留（P2/P3）**：
  1. `flash_plan:111`/`:118` 仍"**当前 M2 在 B**"→ 实际当前 **M3a 在 B**（`rollback` 从 M3a 同样回 A；但正文与 `M3_acceptance §11`/`说明` 不一致；建议改"当前 M3a 在 B（00:50 刷入；WiFi 待 M3b 修复）"）。
  2. `README:4`（仍 22:35 M2 当前设备）、`RE_X3`、`M2_M3_plan`、`port_build`、`flash_exec_log`：**0 处 M3a/M3b/M3 值**；**M3a 00:50 上机/30-30/WiFi 失败/修复未记入 `flash_exec_log`**（仍 22:28 仅 §6 M2）→ 建议刷 M3b 时补 `§7 M3a`+`§8 M3b`（或合并 `§7 M3`）。
  3. `m3_port_notes:96`：`0x6fff34（7,340,852…）` 十进制错（应 **7,339,828**；余 1,872,334 已对）；`audit_m3_kernel:371` 仍 `7,340,852`/`1,873,330`（旧 M3a 值；且其 "启动期 PID/PPE" 旧文见 addendum7 §8.3）；`audit_5_addendum6:16/70` 十进制错（`0x1c91b2=1,873,330`、`0x1c8f0a=1,870,602`；正确 1,872,306/1,871,654——M3a 数值；M3b 为 1,872,334/1,871,654）；`M3_acceptance:67` 仍 M3a 文（"wpad 脚本标准"；M3b 为自定义 AP-only 脚本）。
  4. `README-M3`：`out/build/verify_rootfs.log`、`m3-work/out/rootfs/` 已不存在（rootfs 展开在 `/tmp/audit4/r3b` 等临时目录；m3-work/out 现无 rootfs/build 目录）；"00:20" 旧时间。
  5. `说明:12`/`M3_acceptance` 头部仍"待审/待刷/待 audit-4 终审"→ 本报告即 audit-4 M3b 终审，可更新为"已审待刷/已刷"。
  6. audit-5 未见 `audit_5_addendum7`（M3b 侧）；其 addendum6 的 D5/D7 文案项（benchmark/`说明:14`）非本审范围，`benchmark.md` 01:24 已更新（待 audit-5 复核）。

---

## 5. ⑤ 阻塞项 / ⑥ 判定

- **无 P0/P1/P2 阻塞**；下列均不阻塞 M3b 刷写/回退：
  - **功能**：M3b 仅改 2 个文件（+luci 构建期版本元数据/apk db）；修复链与 live 实证一致（hostapd root-in-jail → ubus 对象；mac80211 guard → AP-only 跳过 wpa_supplicant 等待；直接 `hostapd` 启动）；live：AP 双频起、5G 客户端 720.6Mbps/关联 983s、ubus hostapd* 在、无 wpa_supplicant 进程。
  - **STA 不可用**：AP-only 设计（X3 = AP + LAN4 上联），`说明`/`README-M3`/`M3_acceptance §10` 已写明；若用户配 STA → `supplicant.setup` 会等 30s（P3；可后续隐藏 STA 或修 wpa ubus）。
  - **hostapd root-in-jail**：caps（NET_ADMIN/NET_BIND_SERVICE/NET_RAW）+ `no_new_privs` + ujail（live `-A 103`）；较 network 用户略宽，已记录（P3 安全说明）。
  - **wpa_supplicant 二进制仍在但未启动**（149 包；可后续移除省 1.3MB；不影响）。
  - **clean M3b 首启**：live 是 M3a+overlay(2 文件)；M3b rootfs 另含 luci 版本元数据/新 tclinux 校验值（`0x536d66`）→ 刷后 `postcheck --tclinux …0x536d66` 期望 **30/30**，并复核 WiFi 自动起（`wifi status` up、`iw dev`、客户端/`ubus hostapd*`、`ps` 无 wpa_supplicant）、`/etc/init.d/wpad`=879B、`mac80211.sh`=8638B；二次重启 30/30。
  - **回退**：`rollback --outdir out --port 9010 --reboot` → stock A；M2 回刷需另起 HTTP 9012 服务 `out-m2-20261230/`（9010 现服 M3b；见 addendum7 §8.3-1）；M3a 备份 `out-m3a-20261231` 可用于回 M3a（其 tclinux `0x536d82`、WiFi 不可用，仅应急）。
- **判定：M3b PASS / GO（可刷）**。建议流程：① 9010 已服 M3b（已核）；② 当前 M3a → `rollback --outdir out --port 9010 --reboot` → `postcheck --mode auto` 确认 stock A；③ **直接** `flash --outdir out --port 9010 --reboot`（不跑 preflight/stockB/write-test）；④ 90–120s 后 `postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66` 期望 **30/30**（AP 模式 `PPE offload setup` 不出现属正常；`CPU-direct`=FAIL；`NPU fw version: v8.0.0`/`NPU RX`/`registered WED0/1`/`PPE Initialization completed successfully` 应见）；⑤ WiFi 验收：`wifi status` radio0/1 up/pending=false、`iw dev` phy0-ap0 ch9 40MHz HE40 :30 / phy1-ap0 ch153 80MHz HE80 :38、`iwinfo` X3/X3_5G、5G 客户端关联、`ubus list | grep hostapd`（hostapd/hostapd-auth/phy0/phy1）、`ps` hostapd 在 ujail 内 root 且无 wpa_supplicant、`logread` 无 pending/ubus timeout；LuCI 无线页；⑥ 二次重启 30/30 + WiFi/overlay/Web 保持；⑦ 补 `flash_exec_log §8`（M3a+WiFi 失败/根因/修复/M3b 30-30/验收/基准）；⑧ 文档 §4 残留项。
- 刷前可顺手（非阻塞）：修 `out/build` manifest/openwrt-sha256sums 2 项 + 更新 `out/build/SHA256SUMS`（§3-1）；`flash_plan:111/:118` 当前设备改 M3a；`m3_port_notes:96` 7,340,852→7,339,828。

---

## 6. 未核 / 限制
1. 未刷机/未验证 clean M3b 首启（live 只读 = M3a+2 文件 overlay）；luci-base 62494 仅元数据（version.uc/header.ut/installed），未单测其对 LuCI 页面无影响（仅版本串变化，低风险）。
2. 未重跑 M3a 全量（见 addendum7）；`patches-m3/wifi-ap-only` 仅核文件哈希/内容，未复核其 README 全部命令输出。
3. `out/build` 2 项 M3a 为独立发现（与 lead "manifest 149 同 02f24d4c" 不一致）；未改任何文件。
4. 设备只读 SSH（`iw`/`iwinfo`/`ubus list`/`ps`/`/overlay/upper`/`/proc/cmdline`）；未做写操作/未重启。
5. 快照 01:31；`audit_5_addendum7`（M3b）未见；`out/说明`/`M3_acceptance` 等 01:24 版已核。
