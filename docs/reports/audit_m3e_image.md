# M3e 审核第 1 轮 —— 镜像 / rootfs / 内核补丁（独立审核）

- 审核时间：2026-12-31 16:03–16:12（Asia/Shanghai）
- 审核对象：`m3-work/m3e/pack`（未刷入）、`m3-work/m3e-rootfs`（相对 `m3d-rootfs`）、`m3-work/openwrt/build_dir/.../linux-*/arch/arm/boot/Image`（sha `953fb6db…`）、`m3-work/patches-m3d/m3e-kernel.patch`
- 依据：`x3-owrt/out`（M3d 已交付）、`x3-owrt/tools/{x3_image_pack,x3_verify_out,x3_flash}.py`、`x3-owrt/reports/{M3_acceptance,benchmark}.md`、fork 源码
- 审计方式：只读（解包 squashfs 到 `/tmp/sq_e`、解析 pack、vmlinux 交叉反汇编、与 M3d/rootfs 逐项对比）；未改任何交付物；仅写本文件。

## 0. 结论

**CONDITIONAL FAIL —— 有 2 个必须先处理的问题（1 个中/高、1 个中）与若干低风险项；处理并重打 squashfs+pack 后可复审放行。**

必须先处理：
1. **[D1｜中高] 包与 rootfs 不同步**：`m3e-rootfs/usr/sbin/x3-mode` 在 squashfs 构建（15:42:38）之后于 **16:03:32** 又被修改（新增 `x3-mode mode` 子命令 + 用法行）；当前 `m3e/pack`（及 `RootfsB.pad` 内嵌 squashfs）仍是 15:36:05 版本，缺 `mode` 子命令。若以当前 pack 刷机，设备上的 `x3-mode` 与交付 rootfs 不一致（功能差异小，但"镜像=交付源"不成立，审核口径不允许）。**修复：任何 rootfs 最终修改后重新 mksquashfs → 重新 pack → 重算 tclinux 五元组（五元组预计不变，但必须重新 verify）→ 重新跑本审核。**
2. **[D2｜中] 访客 SSID 的 `option isolate '1'` 是无效配置**：fork 的 wifi-scripts（`/usr/share/ucode/wifi/ap.uc`）**没有** `isolate → ap_isolate` 的映射（全 rootfs 仅 `ap.uc:177` `if (config.multicast_to_unicast || config.proxy_arp) config.ap_isolate = 1;`）；`ap_isolate` 本身在 `ap.uc:193` 的 append 名单里（可直传 hostapd）。即：当前 guest 配置写 `isolate '1'`，hostapd 收不到 `ap_isolate=1`，**客户端隔离不生效**；同时 LuCI 的 "Isolate Clients" 勾选也是空操作（fork 固有问题）。**修复（二者取一，推荐 A）**：
   - A. 在 `m3e-rootfs/usr/share/ucode/wifi/ap.uc` 第 177 行改为 `if (config.isolate || config.multicast_to_unicast || config.proxy_arp)`（rootfs 内 ucode 脚本，运行时解释，无需重编；同时修好 LuCI 的 Isolate Clients）→ 重新 squashfs/pack；**并对 guest 做一次功能验证**（见 §4）。
   - B. 不改 ap.uc，guest 配置改用 `option ap_isolate '1'`（直传 hostapd 的选项名）。
   仅靠现有配置不能宣称"客户端隔离"。

（另见 §3 其它低风险/文档项 D3–D8。）

## 1. 通过项（PASS）

| # | 检查项 | 结果 | 证据 |
|---|---|---|---|
| P1 | `x3_verify_out.py` | **PASS** | `B tclinux_info five: ['0x45436c','0x6d5c','0x44d299','0xcc','0x5ca21a']`；`KernelB HDR2 total=0x45446c crc=0xd4069f14 fit_total=0x45436c koff=0x6d5c klen=0x44d299 image=14778880`；`RootfsB total=0x5ca58e off_strings=0x5ca38c data_off=0xcc data_len=0x5ca21a bytes_used=6070810`；`RESULT: PASS` |
| P2 | pack 文件自洽 | **OK** | `pack/SHA256SUMS.txt` 6/6 `sha256sum -c` 全 OK；实际值：`KernelB.bin cde0bac5…`、`KernelB.pad e05d7be6…`、`RootfsB.bin 73593454…`、`RootfsB.pad 726317f6…`、`flag-A 250e4347…`、`flag-B c5f38437…`（flag 与 M3d/模板一致） |
| P3 | 尺寸/分区边界 | **OK** | `KernelB.bin 4,539,500`（≤0x500000，余 703,380；<0x4E0000 尾部块余 572,308）；`root.squashfs 6,070,810`（≤0x6fff34，余 **1,269,018**；`0xcc+len=0x5ca2e6 < 0x700000`）；`RootfsB.bin 6,071,694` 远小于 mtd10 0x1c00000 / mtd9 0x1bfff34；`RootfsB 末 0x5ca58e < 0x1BE0000`（write-test 尾部块 39/223 仍未被占用） |
| P4 | KernelB.pad 内嵌内容=源 | **OK** | 解 HDR2+lzma 得 14,778,880B，sha256 `953fb6dbd81f47c4…` == 构建树 `Image`；FIT 内 DTB blob 计数 1，sha `6640028f91f9c28a…` == `kernel-before-tc/image-en7523-sr3101fa.dtb`；load/entry=0x80088000；HDR2/FIT 自检 + CRC OK |
| P5 | RootfsB.pad 内嵌内容=源 | **OK** | 解出 squashfs 6,070,810B，sha256 `73a3f3243175d49b…` == `m3e/root.squashfs`；magic/structure/tail_pad 0x1b4/data_off 0xcc/bytes_used==len 全符 |
| P6 | squashfs ↔ rootfs 树一致性 | **OK（除 D1 文件内容外）** | `unsquashfs4 -ll` 1293 条目 == 树 1293 条目（含符号链接），**权限位 0 处不一致**；无测试/临时/日志残留（`/root` 空；仅 `usr/bin/test`、`nandtest` 等正常文件）；errno 清理的 dangling symlink（`etc/TZ`、`sbin/insmod`…）与 M3d 完全一致 |
| P7 | rootfs 相对 M3d 的改动范围 | **OK** | 仅 5 处内容改动 + 3 新增：`etc/config/wireless`、`etc/init.d/wpad`、`lib/netifd/wireless/mac80211.sh`、新增 `etc/init.d/x3-mode`、`usr/sbin/x3-mode`、`etc/rc.d/{S99,K99}x3-mode`（→`../init.d/x3-mode`）；`etc/rc.d/{S19,K21}wpad` 指向不变（`diff -rq` 报 differ 仅因跟随到已改的 `init.d/wpad`）；新增脚本 755、`wireless` 644（`etc/config/*` 其它为 644；M3d 的 wireless 为 755，属把配置改成规范权限，功能无影响，记录为 D6） |
| P8 | 内核补丁编译与生效 | **OK** | `vmlinux` 交叉反汇编 `airoha_qdma_setup`（0xc06f1f34）确认版本比较包含 **0x7523**（`movw r1,#29987`），命中后向 `qdma+0x284` 写 u16 `0x0410`（frames=16/ticks=4）；`Image` 中 `x3l2dbg` 字符串 **1 处**（仅 `subflow commit`，`pr_info_ratelimited`，只在 tc L2 流命中并提交子流时触发，无 tc 规则时不打印）；`Linux version 6.18.64 … #3 SMP Wed Dec 30 16:00:57 2026` |
| P9 | 合并补丁逻辑复核 | **OK** | 7523 走非共享 IRQ 分支（`airoha_shared_irq` 仅 751221/751627/7528）→ 逐 ring `REG_RX_DELAY_INT_IDX(i)` rmw `PINT=16`(GENMASK 15:8)/`PTIME=4`(GENMASK 7:0)，`RX_DELAY_INT_MASK=GENMASK(15,0)`，0x1004 不越界；L2 绑定分支：`e->type==FLOW_TYPE_L2` 时 `memcpy(hwe,e->data)`（两者均 `struct airoha_foe_entry`，`data` 字段在 `airoha_eth.h:942`），`airoha_ppe_foe_l2_flow_commit_entry` 先置 `e->type=FLOW_TYPE_L2`（`:3586`）；无 L2 规则时仅多一次空 rhashtable 查找（可忽略）；`eth_hdr(skb)` 在 m3d2/m3d3 实测已命中过（hit=1） |
| P10 | 组网脚本语法/文件 | **OK** | `sh -n` 通过（wpad、x3-mode、init.d/x3-mode）；`wpad` 两个 procd instance（hostapd + wpa_supplicant，均 root-in-ujail + caps + no_new_privs；`/etc/capabilities/wpad.json`、`/usr/sbin/wpa_supplicant`、`/usr/share/hostap/wpa_supplicant.uc` 均在 rootfs）；`x3-mode` 已在设备以同等内容（15:36 版，缺 `mode` 子命令）实测：STA 关联+wwan 静态 IP+`ping 192.168.1.1` 0% 丢包、guest 4 BSS（DFS 后）、`router --wan-admin`（192.168.2.1/24+DHCP 租约 192.168.2.x+ping/iperf 244Mbps 2.4G）、`confirm`、`ap` 恢复备份重启均通过 |
| P11 | 无线配置合法性 | **OK（除 D2）** | 6 个 `config`；`ieee80211k/v` 在 `ap.uc:413/414` 与 append 名单有效；guest 默认 `disabled '1'`（与默认态一致，不改变现网）；两个主 AP 的 ssid/key/macaddr/信道/带宽与 M3d 逐字一致（无回归） |
| P12 | A 槽/模板保护 | **OK** | 模板仍为 `x4-re/x3_dump/mtd7.bin`/`mtd10.bin`；flag-A `250e4347…` = `SHA_FLAG_A_SECTOR`；flag-B `c5f38437…` = 与 M3d 相同；A 槽未参与打包 |

## 2. 必须修的问题

### D1（中高）pack 与当前 rootfs 不同步 —— x3-mode
- 现象：`stat` 显示 `m3e/root.squashfs` = 15:42:38，`m3e/pack/*` = 15:42:45；`m3e-rootfs/usr/sbin/x3-mode` = **16:03:32**。`unsquashfs4` 解出的 `usr/sbin/x3-mode`（15:36:05 版）与当前 rootfs 差：
  - `+#   x3-mode status | x3-mode mode`（用法行）
  - `+	mode) cur_mode ;;`
- 其余 4 个改动/新增文件（wpad、x3-mode init、wireless、mac80211.sh）squashfs == rootfs，一致。
- 影响：当前 `m3e/pack` 不含 `x3-mode mode` 子命令；"pack=rootfs" 不成立。
- 修复：定稿 rootfs（含 D2/D3 等修复）→ 重新 `mksquashfs4` → 重新 `x3_image_pack.py` → `x3_verify_out.py`（重取五元组；预计仍 `0x45436c,0x6d5c,0x44d299,0xcc,0x5ca21a`，但必须重验）→ 重审。

### D2（中）访客隔离无效
- 修复 A（推荐）：`m3e-rootfs/usr/share/ucode/wifi/ap.uc:177`
  `-	if (config.multicast_to_unicast || config.proxy_arp)`
  `+	if (config.isolate || config.multicast_to_unicast || config.proxy_arp)`
  （同步 `openwrt/package/network/config/wifi-scripts/files-ucode/.../ap.uc` 如需可重打包，但 rootfs 内 .uc 运行时解释，改 rootfs 即可；核对其余 ucode 无 `isolate` 冲突——已 grep：仅此一处）。
- 或修复 B：`m3e-rootfs/etc/config/wireless` 两个 guest 的 `option isolate '1'` → `option ap_isolate '1'`（可直传）。若选 A，建议保留 `isolate '1'` 并让 LuCI 同时受益。
- 验证（修复后必做，否则不得宣称隔离）：`logread` 无 hostapd 配置报错；功能测试建议：启用 guest_radio0（isolate=1）；平板连 `X3-Guest`；X3 用 `x3-mode wwan X3-Guest change-me-wifi 2g psk2`（STA 挂到同一 guest BSS）→ `ping` 平板应 **失败**（隔离生效）；把 isolate 去掉/关掉对照应**成功**。
- 附带提醒（docs 必须写清，非代码缺陷）：AP 桥接模式下 guest 与主网同处 `br-lan`/同子网（同一 DHCP/广播域），guest 口令默认与主网相同 `change-me-wifi`——"访客网络"当前仅=同子网 +（修好后）客户端互访隔离；要真正子网隔离需路由模式 + 独立网桥/VLAN（文档给示例，不做进默认）。

## 3. 其它发现（不阻塞刷机，但建议随 M3e 一起修/写清）

- **D3（低-中）`x3-mode router` 的备份会陈旧**：`[ -f "$BACKUP" ] || tar …` 只在首次备份；AP 模式使用后若用户改过配置（SSID/口令/guest/…），再次 `x3-mode router` 不会刷新备份 → 之后 `x3-mode ap` 或 5 分钟自动回退会恢复**旧**配置，静默丢失新改动。修复：`do_router` 在已判定 AP 模式后**无条件** `tar -C / -cf "$BACKUP" etc/config`（`cur_mode==router` 已在前面提前退出，不会覆盖成 router 配置）。
- **D4（低）`network.@device[0]` 假设**：`do_router`/`do_ap` 直接改 `@device[0]` 的 ports；本镜像当前唯一 `config device` 就是 `br-lan`，但若用户/LuCI 新增 device 排在前，会改错设备。建议按名查找：`br=$(uci show network | sed -n "s/^network\.@device\[\([0-9]*\)\]\.name='br-lan'$/\1/p" | head -1)`，再改 `network.@device[$br].ports`。
- **D5（低）`do_ap` 恢复前未校验备份**：`rm -rf /etc/config; tar -xf "$BACKUP"` 若 tar 损坏会留下空/半配置。建议先 `tar -tf "$BACKUP" >/dev/null 2>&1` 校验，失败则走"写回默认 AP 配置"分支（或至少不删旧配置）。
- **D6（低）`mac80211.sh` 守卫回退没有收益、反有小风险**：实测设备上（已部署回退版）`wifi reload` 后残留 STA 接口**不会**被清掉——`supplicant.setup([], data)` → `ubus wpa_supplicant config_set {config:[]}` 在 ucode 里 `if (req.args.config)` 对空数组不成立 → 等价 no-op；清残留实际靠 `x3-mode wwan-off` 里的 `/etc/init.d/wpad restart`（已实测有效）。而回退守卫后，AP-only 每次 radio setup 都会 `netifd.add_process('/usr/sbin/wpa_supplicant', <全局 wpa pid 4798>, …)`——`wifi down`/设备 teardown 时 netifd 可能杀掉这个被两路共享的全局 wpa_supplicant（procd 会 respawn，短暂中断 STA）。**建议：恢复 M3d 的守卫 `if (length(supplicant_data) > 0 && fs.access(...))`（即撤掉此改动）**。依据：① STA 添加不受守卫影响——`x3-mode wwan` 创建 STA 的实测是在设备仍为 M3d 守卫版 `mac80211.sh` 时完成的（STA 关联成功）；② 回退守卫本意是"清残留"，但实测无效（空 config_set no-op）；③ 回退后 AP-only 场景每次 radio setup 都会对共享的全局 wpa_supplicant pid 调 `netifd.add_process`，`wifi down`/teardown 时可能被 netifd 杀掉（procd 会 respawn，短暂中断 STA）。若 lead 坚持保留回退版，需在文档写明该风险；审计建议撤回。
- **D7（低）文档/档案口径需同步 M3e**（现状仍是 M3d 口径，会自相矛盾）：
  - `patches-m3d/README.md §6`：写"补丁 `airoha_ppe-l2-bind.patch`，已回退未入正式镜像"——M3e 起该两处修复**已入镜像**（+ 新增 7523 RX 合并）；需补 `m3e-kernel.patch`、改口径。
  - `x3-owrt/reports/benchmark.md:100`、`M3_acceptance.md:151` 的"补充…测试镜像已回退，设备 = M3d"需加 M3e 段落。
  - `patches-m3d` 目前有**两份**：`ai/patches-m3d/`（README、旧 patch、daemon、maofan）与 `m3-work/patches-m3d/`（旧 patch + `m3e-kernel.patch`）→ 需合并为一份（含 `m3e-kernel.patch`）并同步归档。
  - 尚无 `x3-owrt/out-m3d-20261231/` 备份；`m3e/pack` 只有 6 个 pack 文件+SHA，未含 `out/` 其余件（README-M3.txt、说明.txt、build/、build.log、pack.log、verify.log、npu-firmware-source.txt 等）→ 定稿时须按 M3d 结构组装 `out/`（或先备份 M3d 再覆盖），并更新 `SHA256SUMS.txt`。
  - 归档 `SHA256SUMS.txt`/两个 zip/`给维修师傅` 同步、`reports/raw`（含 m3e 测试原始输出）。
  - `M3_acceptance.md` 需记：M3e 变更（rootfs 5 文件 + 内核 2 处）、产物 sha、五元组、postcheck 新项（若加）、组网验证记录、RX 合并前后 irq36 速率与吞吐、限制（900 仍未达；guest 隔离/同子网说明；STA 需同信道/信号；无真 mesh）。
- **D8（信息）`out`/pack 哈希口径**：lead 消息里"M3e pack KernelB.pad sha `cde0bac5…`、RootfsB.pad sha `73593454…`" 实为 **.bin** 的 sha；`.pad` 为 `e05d7be6…`/`726317f6…`。`x3_flash.py` 用 `.pad` 的 sha 做下载/回读比对（自洽即可），但 `M3_acceptance`/`out/SHA256SUMS.txt` 引用时别写混。当前 `m3e/pack/SHA256SUMS.txt` 六项均对。

## 4. 建议的复审（第 2 轮）清单

1. D1/D2 修复后重建 squashfs+pack：重跑 `x3_verify_out.py`、`sha256sum -c`、squashfs↔tree 对比（含 `x3-mode` 内容 == 当前 rootfs）、解包核对 `ap.uc`/`wireless`。
2. 设备刷入后：**功能验证**（见 audit_m3e_flash 计划）：
   - AP 默认态：2 主 AP + `ieee80211k/v` + wpad 两进程 + `ubus list` 有 hostapd & wpa_supplicant；平板连 5G 达 2401Mbps；
   - guest 隔离功能对照（D2 修复后）；
   - STA：`x3-mode wwan X3 change-me-wifi 2g psk2` → 关联 + wwan DHCP/静态 + ping；`wwan-off` → STA 接口消失（wpad restart）且 AP 恢复；
   - 路由：`x3-mode router --wan-admin` → 平板 DHCP 192.168.2.x、ping/iperf、`confirm`；`x3-mode ap` → 恢复 AP 且配置与切换前一致（验证 D3 修复后备份刷新：改个 SSID 再切两次看是否保留）；
   - RX 合并：启动后 `devmem 0x1fb54210` 应读回 `0x1004`（QDMA0 ring0；QDMA0 base 0x1fb54000+0x210）；iperf3 -R 时 irq36 频次较 M3d（~11k/s 量级）显著下降（预期 ~2k/s 量级）；吞吐至少不劣化（对照多次）；
   - 内核：`x3l2dbg` 仅存在字符串，无 tc 规则时 dmesg 无输出；`/proc/interrupts`、`/sys/kernel/debug/ppe` 正常。

## 5. 备注（审核边界）

- 16:03–16:12 期间 rootfs/`patches-m3d` 处于 lead 并行修改中：`x3-mode` 的 16:03 修改即发生在审核开始前 1 分钟；若之后还有 rootfs 改动，本报告的 P6/D1 结论需以**最终重建**后的复核为准。
- 本审核未重刷设备、未改任何交付物、未执行功能测试（功能验证属刷写后第 2 轮）。
