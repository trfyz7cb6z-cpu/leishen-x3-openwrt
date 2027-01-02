# audit_4 增补 3（最终 delta 复核：WiFi 持久化重建 / 重新打包 / 重刷路径）

> 审核员：audit-4（独立，不参与实现）。时间：2026-12-30 20:32–20:42（Asia/Shanghai）；快照 20:40。
> 范围：新 `out/`（20:32 重新打包）与 `out/build/`（20:30–20:32）、新 `root.squashfs`（4,589,526 B）、构建树 `target/linux/airoha/en7523/base-files/etc/config/wireless`、`reports/flash_exec_log.md`、`tools/x3_flash.py`、`reports/flash_plan.md`/`README.md`/`port_build.md`/`RE_X3.md`/`out/说明.txt`。
> 约束：**未写 flash、未 reboot、未改设备配置、未上传/下载镜像到设备**；设备侧仅只读：端口探测、telnet 只读查询（`/proc/cmdline`、`sha256sum /dev/mtdXro`、`/sys/class/block/*/ro` 等）、`preflight` 只读干跑（其唯一设备侧写入为 18B `/tmp/_t` 并 `rm`；telnet 23 本就开着，未触发后门 GET）。未改任何既有文件（仅新增本文件）。
> 设备快照（20:34–20:40 只读实测）：**当前为原厂 A 槽**（`root=/dev/mtdblock5 ro`、`bootflag=0`、4.4.115 2024-04-30）；flagA=flagB=`28c910a5…`；KernelA/RootfsA=`e4df7f7d…`/`f9891045…`（stock）；**B 槽 = 上一版自定义（wpad）镜像**：`mtd7ro=8a5cb502…`（旧 KernelB.pad）、`mtd10ro=5924440d…`（旧 RootfsB.pad）；`/proc/cmdline` 的 `tclinux_info` B 五项 = `0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4606d6`（旧值）。即：20:32 从 OpenWrt 回退到 A 后，B 保留旧自定义镜像，等待本次重刷。

---

## 0. 结论先行

| 项 | 结论 |
|---|---|
| **① 新 rootfs（4,589,526 B，sha `3b3888d4…`）** | **PASS**。文件级 diff（=上一版 wpad rootfs）：**仅新增 `/etc/config/wireless`（0 删除）；其余全部内容不变**（仅 `/lib/apk/` 下 base-files 包元数据随之更新：`base-files.list`/`conffiles`/`conffiles_static`/`installed`/`scripts.tar.gz`，属"文件由 base-files 包携带"的正常后果）。`wireless` 906 B、sha `5740da7b…`，与 `out/build/wireless.x3.conf`、构建树源文件**三者逐字节相同**；内容=实测配置（`X3`/`X3_5G`、psk2、key `change-me-wifi`、BSSID `f0:11:22:33:44:60`/`:38`、ch 9/HE40 与 153/HE80、country CN、paths `...01:00.0`/`...+1`、`network lan`/`mode ap`/`disabled 0`，UTF-8 合法，全部选项都在 wifi-device/iface schema 内）。**`radio_exists()` 语义已核**：`wifi config` 不会覆盖/重复烘焙配置（§1.3）；首启由 netifd `config_start` 自动拉起两个 AP（§1.4）。 |
| **② 新 KernelB.pad / RootfsB.pad** | **PASS**。独立校验器 **91 PASS / 0 FAIL**；`KernelB.pad` `568b3ece…`、`RootfsB.pad` `300133fd…`、`KernelB.bin` `c01ce3e6…`、`RootfsB.bin` `3800ecd6…`；HDR2 `0x54=0x4607d6`、CRC `0x0213d7d9`（FIT 未变故 CRC 不变）；FIT 全部字段/Image 解压/sha1/load-entry 未变；Rootfs total `0x460b4a`、off_strings `0x460948`、size_struct `0x460910`、data `(0xcc, 0x4607d6)`、bytes_used 4,589,526、inodes 856、hash/sha1/strings/tail 0x1b4 全部正确；U-Boot 读取窗口模拟（sl=0x268c、trailer `[0x39ee3f,0x39f63f)`、rootfs 仅 0x800+strings → `(0xcc,0x4607d6)`）通过；B tclinux_info = `[0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4607d6]`；flag 文件未变。**`KernelB.bin` 变化可精确溯源**：仅 `0x54` rootfs_len（0x4606d6→0x4607d6）；回退该 4 字节即得上一版 KernelB.bin sha `97c89e51…`（FIT/CRC/Image 均未变）。 |
| **③ out/ 与 build/ sha 一致性** | **PASS**。`out/SHA256SUMS.txt` 6/6 OK；`out/build/SHA256SUMS.txt` 6/6 OK（含 `openwrt-sha256sums.txt`；**未含**辅助保存的 `wireless.x3.conf`，见 §5 P3）；`bin/.../sha256sums` 7/7 OK 且与 `out/build/openwrt-sha256sums.txt` 逐字节相同；`KDIR/root.squashfs==out/build`、`Image/dtb` 未变、manifest 未变（`1ea74f88…`）、`openwrt.config` 未变、`wireless.x3.conf` 与烘焙文件同 sha；`sysupgrade.bin` 内嵌新 squashfs（总长仍 8,651,039：pad-rootfs 到 256K 的余量相应少 256 B）；`kernel.bin` 仍 `608b8f6a…`。 |
| **④ 可重刷上机？** | **可以：产物 PASS，可重刷（新 `RootfsB.pad` + `KernelB.pad`）**。**唯一注意点（流程/门禁，非产物缺陷）**：当前 B 槽是旧自定义镜像，`preflight` 会且仅会在 `KernelB == stock B`、`RootfsB == stock B` 两项 **预期 FAIL**（实测 15 PASS + 2 FAIL，rc=1）；`flash` 自身**不要求 B 为 stock**（只校验 stock A cmdline、mtd3ro/mtd6ro、下载 sha、写入后 mtd7ro/mtd10ro 读回、A 槽不变），因此当前状态**直接 `flash --reboot` 即可**；不要跑 `stockB`（会正确拒绝 custom B）、不要跑 `write-test`（会因 B 非 stock 中止）；若坚持"preflight 全 PASS 才 flash"的门禁，需给 `preflight` 加 `--allow-custom-b`/重刷模式或更新 runbook（见 §4/§5 P1-A）。 |
| **文档** | **P2 残留**：`README §2`、`RE_X3 §12.1`、`port_build`（:50/:57）、`flash_plan`（:87 WiFi 段；§7"回 A 后重跑 preflight 全 PASS"对重刷不成立）、`out/说明.txt` 仍描述上一版 wpad 产物的旧 sha/尺寸与"M1 不预置 wireless"；`flash_exec_log §5` 已有新值（"重刷过程/结果：见下文（执行后补）"）。**不阻塞重刷**（`flash` 只读实际文件与本地 sha），建议重刷前后同步更新（§5）。 |

---

## 1. ① 新 rootfs 与旧 rootfs 的 diff

### 1.1 文件级 diff（旧=`/tmp/audit4/rootfs2` 上一版 wpad 解包；新=`/tmp/audit4/rootfs3`）
- `diff -rq` 全量输出：
  - `Only in rootfs3/etc/config: wireless`（**唯一新增文件**；`comm` 文件清单：old 766 → new 767，新增 `./etc/config/wireless`，删除 0）。
  - 仅以下 5 个 `/lib/apk/` 元数据文件变化（均由 base-files 包携带 wireless 引起）：
    `lib/apk/packages/base-files.list`（+`/etc/config/wireless`、+`/CONTROL/conffiles`）、`base-files.conffiles`、`base-files.conffiles_static`（+`/etc/config/wireless 5740da7b…`）、`lib/apk/db/installed`（base-files 文件数/大小/摘要更新；`R:wireless a:0:0:700`）、`lib/apk/db/scripts.tar.gz`。
  - **无其它内容差异**：`99_x3_setup`/`authorized_keys`/`02_network`/`shadow`/`passwd`/`config/{dhcp,dropbear,firewall}`/`preinit`/`config_generate`/`wpad`/`hostapd.uc`/kernel 模块/固件等全部逐字节不同数=0。
- squashfs：`unsquashfs -s`：xz、block 262144、`bytes_used=4,589,526`==文件长、inodes **856**（旧 855，+1）、fragments 26、ids 1；解包 569 文件/88 目录/198 符号链接（旧 568/88/198）；`unsquashfs` rc=2 仅非 root 无法建 `/dev/console`，无其它错误。

### 1.2 `/etc/config/wireless`（烘焙文件）
- 位置/权限/属主（`unsquashfs -ll`）：`/etc/config/wireless`，`-rwx------ root/root`，906 B，mtime 与 SOURCE_DATE_EPOCH 一致；sha256 **`5740da7b51b94d9a61dbf5435d30486967a8f287debfe235d2b9f3727c28ada0`**。
- 三处一致：`rootfs/etc/config/wireless` == `out/build/wireless.x3.conf` == `target/linux/airoha/en7523/base-files/etc/config/wireless`（同 sha）。
- 内容（解码 UTF-8，逐项与 `flash_exec_log §3` 实测值对照）：

| 项 | radio0 | radio1 |
|---|---|---|
| section | `wifi-device 'radio0'` / `wifi-iface 'default_radio0'` | `wifi-device 'radio1'` / `wifi-iface 'default_radio1'` |
| type / path | mac80211 / `1fa91000.pcie/pci0000:00/0000:00:00.0/0000:01:00.0` | mac80211 / `1fa91000.pcie/pci0000:00/0000:00:00.0/0000:01:00.0+1` |
| band / channel / htmode / country / disabled | 2g / 9 / HE40 / CN / 0 | 5g / 153 / HE80 / CN / 0 |
| iface device / network / mode / disabled | radio0 / lan / ap / 0 | radio1 / lan / ap / 0 |
| ssid / encryption / key / macaddr | `X3` / psk2 / `change-me-wifi` / `f0:11:22:33:44:60` | `X3_5G` / psk2 / `change-me-wifi` / `f0:11:22:33:44:68` |

  - 与实测：SSID `X3`/`X3_5G`、key `change-me-wifi`、BSSID `f0:11:22:33:44:60`/`:38`、ch 9/HE40 与 153/HE80、`network lan`、paths（`wifi config` 生成）+ `macaddr` 固定 —— 全部与 `flash_exec_log §3` 一致；§3 已实测客户端 `02:99:aa:bb:cc:dd` WPA 握手成功（`authorized: yes`）。
  - 选项合法性：`wifi-device` 的 `type/path/band/channel/htmode/country/disabled` 均在 `/usr/share/schema/wireless.wifi-device.json`；`wifi-iface` 的 `device/network/mode/ssid/encryption/key/disabled/macaddr` 均在 `wireless.wifi-iface.json`（`macaddr` 为 string，`MAC` 覆盖 BSSID；`validate.uc::dump_options` 按 schema 导出 → `parse_attribute_list` 会解析 → `iface.prepare` 对非空 `macaddr` 直接使用 → **固定 BSSID 生效**，不再随机 `02:ab:…`）。UCI 语法正确（tab 缩进、单引号、UTF-8）。
  - 小项（P3）：mode **700**（`-rwx------`）而非 OpenWrt 配置常规的 600（`dhcp`/`dropbear` 为 600）；仅 root 可读写，功能无影响；建议源文件 `chmod 600` 后重建（非阻塞）。

### 1.3 `wifi config` 是否会覆盖/重复烘焙配置？——**不会**（源码级论证）
链路：首启热插拔 `10-wifi-detect`（`ACTION=add` 且 `/etc/board.json` 存在）→ `/sbin/wifi config` → `ucode /usr/share/hostap/wifi-detect.uc`（只更新 `/etc/board.json` 的 `wlan` 路径信息，不写 wireless）→ `[ ! -f /etc/config/wireless ] && touch`（已存在，不动）→ `ucode /lib/wifi/mac80211.uc | uci -q batch` → 逐驱动 detect。
- `mac80211.uc`：`config = uci.cursor().get_all("wireless")`；对每个 phy 调 `radio_exists(phy.path, macaddr, phy_name, radio.index)`；**返回真即 `continue`，不产生任何 `set`/`commit`**。
- `radio_exists(path, macaddr, phy, radio)` 判定（烘焙 `radio0`/`radio1` 均无 `macaddr`/`phy`/`radio` 选项，只有 `path`）：
  1. `radio != null && int(s.radio) != radio`：`radio` 实参来自 `radios = length(info.radios) > 0 ? info.radios : [{ bands: info.bands }]` 的 `radio.index`。**已核 `wiphy->n_radio` 在 `net/mac80211`、`net/wireless`、`mt76`（mt7915）中均无赋值** → `nl80211_put_radios()` 因 `!wiphy->n_radio` 不发送 `NL80211_ATTR_WIPHY_RADIOS` → `wifi-detect.uc` 的 `info.radios = []` → `radios=[{bands:…}]` → `radio.index` 为 `undefined` → `radio != null` 为 **假** → 该过滤条件跳过（即使 `info.radios` 非空且 index=0，`int(s.radio)`=int(null)=0 也能通过；仅当 index≠0 才会有风险，而本机 2 个单频 phy 不可能出现）。
  2. `s.macaddr`/`s.phy`：烘焙 device 无这些选项 → 跳过。
  3. `s.path` 与 `phy.path` 后缀比较：`substr(s.path, -length(path)) == path`。`phy.path` 由 `wifi-detect.uc::phy_path()` 计算：`realpath(/sys/class/ieee80211/phyN/device)` → 去 `/sys/devices/` → 去 `platform/` → 得到 `1fa91000.pcie/pci0000:00/0000:00:00.0/0000:01:00.0`（phy0）/ 同路径 `+1`（phy1，因同一 PCI 设备下 `ieee80211/` 有 phy0、phy1，`ofs=1`）。与烘焙 `option path` **完全相同**（且 `flash_exec_log §3` 记录设备上 `wifi config` 生成的就是这两个 path）→ **匹配 → 返回 true**。
- 结果：两个 phy 都 `radio_exists` 命中 → `mac80211.uc` 不输出任何 `set`、`commit=false` → `uci -q batch` 空输入 → **不写 `/etc/config/wireless`，不产生 `radio2`/`radio3` 重复项**；既有 `default_radio0/1` 也不被动。
- 若 `10-wifi-detect` 在 `/etc/board.json` 生成前触发：`[ -f /etc/board.json ]` 不成立 → 连 `wifi config` 都不跑；netifd 仍直接读烘焙配置（§1.4）。两条路径都安全。
- 残留（无法在只读约束下动态验证）：以上为源码推导 + 设备上 `wifi config` 生成路径的实测证据；真正"带烘焙配置首启"的验证在重刷后做（§4.3 给了核对命令：`uci show wireless` 应只有 radio0/radio1+两个 iface；`sha256sum /etc/config/wireless` 应仍 = `5740da7b…`）。

### 1.4 烘焙配置会不会在首启自动生效（无需手工 `wifi config`/`wifi up`）？
- `/sbin/netifd` 内含 `/lib/netifd/main.uc` 与 `/lib/netifd/*.uc` → 启动时加载 `/lib/netifd/wireless.uc`（`main.uc:77-82`）。`wireless.uc::config_init(uci)` 读 `/etc/config/wireless`：
  - `wifi-device`（`disabled='0'`，`parse_bool('0')`=false）→ 建 `radio0`/`radio1`；`wifi-iface`（`disabled='0'`）→ 不被跳过（`if (parse_bool(data.disabled) && type != "wifi-device") continue;` 仅跳过 disabled 的 iface）。
  - `wireless-device.uc::new()` 默认 `autostart: true`；`config_start()` 对所有 `autostart` 设备 `dev.start()`；`main.uc::config_start()` 在 netifd 启动/配置加载时被调用（`S20network` → netifd）。
  - 启动顺序：`S19wpad`（起 hostapd/wpa_supplicant，含 ubus 控制口）→ `S20network`（netifd）→ `config_start` → radio0/radio1 setup（`mac80211.sh` 通过 `find_phy(config.path)` 绑定 phy；`utils.uc::__find_phy_by_path` 按 `split(path,'+')`：radio0→排序后第 0 个 phy，radio1 的 `+1`→第 1 个 phy）→ hostapd 加 BSS，`iface` `network='lan'` 入 br-lan。
  - 结论：**带烘焙配置首启时 AP 应自动起来**（与 20:28 首启后手工 `wifi config`+`wifi reload` 的实测路径等价；首启时不再需要手工步骤）。若因时序/驱动重载导致未起，`10-wifi-detect` 的 `ubus call network.wireless retry` 或手工 `wifi up` 可拉起（`retry_setup → start`）。
- 说明：M1 的"持久化"= **每次启动回到 rootfs 内烘焙的这份配置**；运行时再 `uci set` 的改动仍在 tmpfs overlay，重启丢失（符合方案 A；下次要改配置需重烘/重建 rootfs 或改用其它持久化方案）。

---

## 2. ② 新镜像结构（独立校验器 `final_check3.py`：**91 PASS / 0 FAIL**）

### 2.1 sha/尺寸（与 lead 给定值逐一相符；快照 20:40）

| 文件 | 大小 | sha256 |
|---|---|---|
| `out/KernelB.bin` | 3,797,684 (`0x39f2b4`) | `c01ce3e6…afa6560a` |
| `out/KernelB.pad` | 5,242,880 | **`568b3ececede93877f2a2c09435c456b3aa2829c85d7e027d32ab61de6289016d1`** |
| `out/RootfsB.bin` | 4,590,410 (`0x460b4a`) | `3800ecd6…43171a5` |
| `out/RootfsB.pad` | 29,360,128 | **`300133fdd361b4816d11f49dcf2516b11f42dcc9ccdacd11794da3b33c280f2a`** |
| `out/build/root.squashfs` | 4,589,526 (`0x4607d6`) | **`3b3888d4d9b4289a8041eef329711eaa763d59c3c9f9bbeb8bd311bb2bfb4ba3`** |
| `out/build/Image` | 12,634,080 | `a7814940…c2c212`（未变） |
| `out/build/en7523-sr3101fa.dtb` | 7,576 | `8bf2d220…bb19002f`（未变） |
| `out/build/*.manifest` | 3,450 | `1ea74f88…de75584`（未变） |
| `out/build/openwrt.config` | 150,017 | `3a8fe180…c088847d`（未变） |
| `out/build/openwrt-sha256sums.txt` | 698 | `8d19caee…5682a3cd`（新） |
| `out/build/SHA256SUMS.txt` | 522 | `b1786e1d…81ba0ab`（新，6 项） |
| `out/build/wireless.x3.conf` | 906 | `5740da7b…7c28ada0` |
| `out/flag-A.bin` / `flag-B.bin` | 512 / 512 | `250e4347…` / `c5f38437…`（未变） |
| `out/SHA256SUMS.txt` | 466 | `4dcb8791…e1092650`（新，6 项） |

### 2.2 KernelB（HDR2+FIT）
- HDR2：magic/`0x04=0x100`；`total 0x39f2b4`==`0x100+FIT 0x39f1b4`；`0x50=0x39cf3b`；**`0x54=0x4607d6`**（新 squashfs 长）；**CRC `0x0213d7d9` == `~crc32(FIT)`**（FIT 未变 → CRC 与上一版相同）；与 stock mtd7 头仅差 `0x08..0x0f、0x50..0x57`；version/`0x5c..0x7f` 保留。
- FIT：全字段与上一版一致（`off_struct=0x38`、`off_strings=0x39ef94`、`size_struct=0x39ef5c`、`size_strings=0x6c`、strings==stock、`fdt@1 (0xf4,7576)`==out dtb、`kernel@1 (0x1f04,0x39cf3b)`、`load=entry=0x80088000`、lzma `5d 00008000`+u64 12,634,080 → 解压==Image、`hash@1==sha1(lzma)`、`conf@1`、尾 0x1b4 全 0）。
- 溯源：新 `KernelB.bin` 仅改 `0x54` 与（重算但值相同的）CRC；把 `0x54` 回退 `0x4606d6` 后 sha256 = `97c89e51…` == 上一版（wpad）KernelB.bin；FIT 内容逐字节未变。
- **U-Boot 读取模拟**（同前）：`fdt_end=0x1e8c`、`sl=0x268c`、`kernel_end=0x39ee3f`、trailer `[0x39ee3f,0x39f63f)`、strings `0x39ef94..0x39f000` 在窗口内；struct 遍历只用 U-Boot 实际读入区域 → `fdt@1=(0xf4,7576)`、`kernel@1=(0x1f04,0x39cf3b)`；PASS。
- 容量：`0x39f2b4 ≤ 0x500000`（余 0x160d4c）。

### 2.3 RootfsB（FIT 头 + squashfs）
- total `0x460b4a`==`RootfsB.bin` 长；`off_struct=0x38`、`off_rsv=0x28`、v17/last16；`size_strings=0x4e`；`off_strings=0x460948`；`size_struct=0x460910`；END 在 0x460948；尾 0x1b4 全 0。
- 布局算式：`0xcc+0x4607d6=0x4608a2 → align 0x4608a4 + trailer 0xa4 → 0x460948 + strings 0x4e → 0x460996 + 0x1b4 → 0x460b4a` ✓。
- `filesystem@1` data = **(0xcc, 0x4607d6)**；数据 == `out/build/root.squashfs`；`hsqs`；superblock `comp=4(xz)`、`block=262144`、`bytes_used=4,589,526`==data_len、`inodes=856`；`hash@1`==sha1(squashfs)。
- 模板字段 vs stock mtd10：仅差 `0x04..0x07`(total)、`0x0c..0x0f`(off_strings)、`0x24..0x27`(size_struct)、`0xc4..0xc7`(data len)；root timestamp/description、type/arch/os/compression、strings（0x4e）均 stock。
- **U-Boot 根文件系统读取模拟**：仅 `[0,0x800)`+strings `[0x460948,0x460996)` → `filesystem@1=(0xcc,0x4607d6)` ✓；strings 在 squashfs 之后且在 mtd9 内（相对 mtd9 起点 `0x460996-0xcc=0x4608ca ≤ 0x1bfff34`）。
- 容量：data `0x4607d6 ≤ 0x1bffc8c`（余 `0x179f4b6` = 24,769,718 B ≈ 23.62 MiB）；total `0x460b4a ≤ 0x1c00000`（余 0x179f4b6 = 24,769,718 B）。

### 2.4 tclinux_info / flags
- B 五元组：`[0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4607d6]`（== lead 给值；独立解析 KernelB/RootfsB 得出）；A 五元组 stock 不变 `[0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a]`；完整十元组与 U-Boot 运行时生成逻辑一致。
- flag-A/B 逐字节未变：`00×12 842a3990` / `01 01 00×10 de01aa3f` + 496×`FF`；CRC/整分区 sha（`28c910a5…`/`40e51ca7…`）复核通过。

---

## 3. ③ out/ 与 out/build/ sha 一致性 / 交叉核对

- `out/SHA256SUMS.txt`：6 项（KernelB/RootfsB 的 .bin/.pad + flag-A/B），`sha256sum -c` **6/6 OK**。
- `out/build/SHA256SUMS.txt`：6 项（Image、dtb、root.squashfs、manifest、openwrt.config、openwrt-sha256sums.txt），`sha256sum -c` **6/6 OK**；**未列** `wireless.x3.conf`（辅助存档，与烘焙文件同 sha；见 §5 P3）。
- `out/build/openwrt-sha256sums.txt` == `bin/.../sha256sums`（逐字节）；bin 7 项实算全 OK：config.buildinfo `c9c7…`、feeds `fff7…`、initramfs `c0d7c02b…`（8,061,744 B，新）、sysupgrade `bb72c005…`（8,651,039 B，新）、manifest `1ea74f88…`（未变）、profiles `c29f7fef…`（新）、version `280e…`。
- 构建树：`KDIR/root.squashfs == out/build/root.squashfs`（`3b3888d4…`）；`KDIR/Image == out/build/Image`；`KDIR/image-…dtb == out/build dtb`；`KDIR/leishen_sr3101fa-kernel.bin == 608b8f6a…`（未变，因 Image/dtb 未变）。
- `sysupgrade.bin`：`kernel.bin + 0x00 pad→0x3a0000 + 新 root.squashfs + 0xFF pad→256K 对齐 + metadata`；校验 `su[0x3a0000 : 0x3a0000+0x4607d6] == out/build/root.squashfs` ✓（总长仍 8,651,039：rootfs 多 256 B，pad-rootfs 余量少 256 B）；`kernel.bin` 的 `kernel-1` 解压==Image、`fdt-1`==dtb。
- `out/build/wireless.x3.conf` == 烘焙文件 == 构建树源文件（`5740da7b…`，906 B）；`base-files.conffiles_static` 记录 `/etc/config/wireless 5740da7b…`；squashfs 内该文件 root:root 906 B。
- 无旧产物残留：out 顶层 11 个文件（+ `build/` 目录）中，6 个镜像/清单均为 20:32 重新生成（flag 内容未变但同批写出；`test.txt`/`ffblock.bin`/`zeroblock.bin` 辅助文件未变；`说明.txt` 为 20:07 旧内容，见 P2-1）。

---

## 4. ④ 重刷路径与当前设备状态（只读实测）

### 4.1 当前状态（20:34–20:40，只读）
- 端口：22 关、23 开、80 开 → **原厂 A 槽在线**。telnet 只读：`cmdline root=/dev/mtdblock5 ro ... bootflag=0`；`/proc/version` 4.4.115 2024-04-30；`bootflag` `kernel 0 rootfs 0 app 0`。
- `mtd1ro=mtd2ro=28c910a5…`（flag A）；`mtd3ro=e4df7f7d…`、`mtd6ro=f9891045…`（A 槽 stock）；**`mtd7ro=8a5cb502…`、`mtd10ro=5924440d…`**（B 槽 = 上一版 wpad 自定义镜像）；`cmdline tclinux_info` B 五项 = `…,0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4606d6`（旧 rootfs len，与 mtd10ro 一致）。
- stock A 下 `/sys/class/block/mtdblock{1,2,7,10}/ro` 均 `0`（可写）；`/sys/class/mtd/mtd7/flags=0x400`（可写）；`mtd1` flags=0x400（flag 可写）。
- 结论：**设备当前就在 stock A，B=旧自定义镜像；无需先 rollback**（若设备在 OpenWrt 上，则应先 `rollback --reboot` 回 A 再 flash；OpenWrt 下 KernelB/RootfsB 在 DTS 中为 `read-only`，不能从 OpenWrt 直接写 B——本次无需验证该路径，因当前已是 A）。

### 4.2 `preflight` 预期与 `flash` 可用性（干跑实测 + 代码核对）
- 干跑 `preflight --outdir out`（只读，20:38）：本地镜像 OK（`rootfs_len 4,589,526`；`KernelB.pad 568b3ece…`；`RootfsB.pad 300133fd…`）；
  **15 PASS**：stock A cmdline；5 个 mtd 名；mtdblock+mtdXro 设备；flagA/flagB=`28c910a5…`；KernelA/RootfsA stock；bootflag `kernel/rootfs/app=0`；MemFree 243,532；ping host；HTTP 下载；
  **2 FAIL（预期）**：`KernelB == stock B (unmodified)`（当前 `8a5cb502…`）、`RootfsB == stock B (unmodified)`（当前 `5924440d…`）；`PREFLIGHT FAIL`、rc=1。
- `flash` 代码（`x3_flash.py:215-258`）**不**要求 B 为 stock：只校验 ① cmdline stock A + `bootflag=0`；② `mtd3ro`/`mtd6ro`==stock；③ 本地 `check_local_images`；④ 下载 `KernelB.pad`/`RootfsB.pad` 并逐文件比对本地 sha（`got != want[f]` 即中止）；⑤ 写 `mtdblock7` → `mtd7ro` 读回；⑥ 写 `mtdblock10` → `mtd10ro` 读回；⑦ flagB→`mtd2ro`；⑧ flagA→`mtd1ro`；⑨ 复核 A 槽；⑩ `--reboot`。B 槽旧镜像在步骤⑤⑥被整分区覆盖并读回校验，故**可直接在当前状态执行**。
- 不建议在当前状态跑：`stockB`（会正确 `ABORT: B slot images are NOT stock…refusing stock-B drill`）、`write-test`（会 `ABORT: KernelB not stock before test`）——两者都按设计拒绝，非缺陷，重刷不需要它们。
- 主机文件服务：`http://192.168.1.15:9010/` 已实测提供**新**文件（`SHA256SUMS.txt` sha `4dcb8791…`；`KernelB.pad` 5,242,880 B `568b3ece…`；`RootfsB.pad` 29,360,128 B `300133fd…`；`flag-B.bin` `c5f38437…`；`flag-A.bin` `250e4347…`；`test.txt` 18 B）→ `flash` 下载与 sha 比对将一致。

### 4.3 推荐重刷步骤（当前 state = stock A；不写设备，仅给操作单）
1. 确认设备仍在 stock A（`preflight` 的 cmdline 项 / `cat /proc/cmdline`：`root=/dev/mtdblock5`、`bootflag=0`；A 槽 mtd3ro/mtd6ro stock；flagA/B=`28c910a5…`）。
2. `python3 tools/x3_flash.py flash --outdir out --port 9010 --reboot`
   - 预期：下载 4 文件并 sha 比对；写 mtdblock7 5MiB（~4s）→ `mtd7ro=568b3ece…` OK；写 mtdblock10 28MiB（~21s）→ `mtd10ro=300133fd…` OK；flagB/flagA → `40e51ca7…` OK；A 槽仍 stock；`ALL WRITES VERIFIED`；reboot。
   - **不要**用 `preflight` 作为"全 PASS"门禁（B-stock 两项必 FAIL）；若流程坚持 preflight 门禁：先修 `preflight`（见 §5 P1-A）或按"15 PASS + 仅 B-stock 2 项 FAIL"确认后继续。
3. 等 ~60–90s；`python3 tools/x3_flash.py postcheck --mode openwrt` → 预期 **POSTCHECK PASS (8/8)**；并额外核对：
   - `/proc/cmdline` 的 `tclinux_info` B 五项应为 `0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4607d6`（新 rootfs len）——可直接证明 U-Boot 读到了新 B；
   - `sha256sum /etc/config/wireless` 应 = **`5740da7b…`**（烘焙文件未被 `wifi config` 改写）；
   - `uci show wireless`：应只有 `radio0`/`radio1` + `default_radio0`/`default_radio1`（**无 `radio2`/`radio3` 重复**）；`radio0.path=...01:00.0`、`radio1.path=...+1`、`ssid=X3`/`X3_5G`、`key=change-me-wifi`、`macaddr=f0:11:22:33:44:60`/`:38`；
   - `ls /sys/class/ieee80211` → `phy0`/`phy1`；`iw dev`（或 `ubus call network.wireless status`）→ `phy0-ap0`/`phy1-ap0` AP 已起、`type AP`、channel 9 / 153；`br-lan` 成员含 `phy0-ap0`/`phy1-ap0`（`bridge link`）；
   - `dmesg | grep -iE 'mt7915|AP-STA|wlan'`、`ps | grep -E 'hostapd|wpad'`；客户端（`02:99:aa:bb:cc:dd` 等）重连 `X3`/`X3_5G` 成功（WPA2-PSK `change-me-wifi`），BSSID 显示为 `f0:11:22:33:44:60`/`:38`（若 `macaddr` 生效）；`iw dev phy0-ap0 station dump` 见 `authorized: yes`。
   - 若 AP 未自动起：`wifi up`（或 `wifi reload`）后应起；若出现 `radio2/radio3` 重复：`uci show wireless` 确认并 `uci delete`，说明 `radio_exists` 未命中（预期不会；见 §1.3）。
4. **持久化证明**：再 `reboot` 一次（或两次），重复 3 的核对：`sha256sum /etc/config/wireless` 仍 `5740da7b…`、`uci show wireless` 仍仅 radio0/1、AP 自动起、客户端自动重连；`/proc/mtd` 不变、A 槽 sha 仍 stock、`mtd1ro/2ro=40e51ca7…`。
5. 失败处理：写入/读回不符 → 脚本在写 flag 前中止（仍从 A 启动）；若写 flagA 后起不来 → 同既有 runbook（无自动回退；A 镜像未动，`rollback`/串口/编程器）。`flash` 的写序保证"镜像写失败时 flag 仍指向 A"。

---

## 5. 问题清单（本轮）

| 编号 | 级别 | 问题 | 证据 | 修复 |
|---|---|---|---|---|
| **P1-A** | **P1（重刷门禁/runbook；不阻塞产物与安全刷写）** | **重刷场景下 `preflight` 会 FAIL 2 项**：`KernelB == stock B`、`RootfsB == stock B`（当前 B=旧自定义 `8a5cb502…`/`5924440d…`）。而 `flash_plan §7` 写"回 A 后重跑 `preflight` 应再次全 PASS，再执行 `flash`"（只对**首次**刷写成立）；且 `flash_plan`/脚本**没有"重刷/更新 B"小节**，也没 `preflight --allow-custom-b`/`--reflash`。照 runbook 操作会被 preflight 的 2 个 FAIL 卡住（或误以为不能刷）。`flash` 本身不依赖这两项。 | 20:38 干跑：15 PASS + 2 FAIL，rc=1（见 §4.2）；`x3_flash.py:159-160`；`flash_plan.md:75`；当前 mtd7ro/mtd10ro 实测值。 | 二选一：(a) runbook 增"重刷（B 槽已是旧 OpenWrt）"小节：明确 preflight 预期仅 B-stock 两项 FAIL、其余 15 项+本地镜像须 PASS → **直接 `flash --reboot`**；不要跑 stockB/write-test；(b) `preflight` 加 `--allow-custom-b`/`--reflash`（B 非 stock 时跳过/改判那两项，并打印 B 当前 sha 留档）再跑。建议同做；**不改也能安全重刷**（用 (a)）。 |
| **P2-1** | **P2（最终文档与最终产物不一致；不阻塞重刷）** | 最终文档仍描述**上一版 wpad 产物**与"不预置 wireless"：<br>• `README.md:23-24,28,40`（旧 `8a5cb502…`/`5924440d…`/`daf2f3ad…`/`0x4606d6`/4,589,270；"M1 不预置 SSID"；未列 `flash_exec_log.md`、`audit_4_addendum3`、新 `wireless.x3.conf`）；<br>• `RE_X3.md:139-140`（§12.1 旧值/旧 inodes 855；未写 WiFi 持久化重建）；`§12.3` 引用"flash_plan 末尾刷写记录/资料包 00 导航"（实际为 `flash_exec_log.md`；资料包不在树内）；<br>• `port_build.md:50`（rootfs 旧 4,589,270/`daf2f3ad…`）；`:57`（"M1 不预置 /etc/config/wireless；MAC 随机；AP 待首启实测" → 实际已烘焙、`macaddr` 固定、AP 实测工作）；<br>• `flash_plan.md:87`（"M1 不预置 /etc/config/wireless；首启后 wifi config && wifi up…"）；<br>• `out/说明.txt:12`（旧 shas/4,589,270/`0x4606d6`）；build 清单未含 `wireless.x3.conf`；<br>• `flash_exec_log §5` 已有新值，但"重刷过程/结果：见下文（执行后补）"待补。 | 各文件行号；20:40 快照（README 20:07、RE_X3/port_build/flash_plan 20:16、说明 20:07、flash_exec_log 20:34）。 | 重刷前后更新：README/RE_X3/说明/flash_plan/port_build 换为新 sha/尺寸/tclinux/`0x460b4a`、`0x460948`、`0x4607d6`、inodes 856、`KernelB.pad 568b3ece…`、`RootfsB.pad 300133fd…`；把"不预置 wireless"改为"已烘焙 `/etc/config/wireless`（X3/X3_5G、key change-me-wifi、BSSID 固定、ch9/HE40+153/HE80）；首启自动起 AP，重启保留；运行时 uci 改动仍不持久"；README 指向 `flash_exec_log.md` 与 `audit_4_addendum3.md`。 |
| **P3-1** | P3 | `/etc/config/wireless` mode **700**（`-rwx------`），非 OpenWrt 常规 600（dhcp/dropbear 为 600）；仅 root 可读写，无安全暴露，功能无影响。 | `unsquashfs -ll`；`installed` 记录 `700`；conffiles_static 记录 `5740da7b…`。 | 可选：源文件 `chmod 600` 后重建（`base-files.conffiles_static` 权限随之 600）。不修无影响。 |
| **P3-2** | P3 | `out/build/SHA256SUMS.txt` 未含 `out/build/wireless.x3.conf`（6 项=构建产物；wireless 为辅助存档，sha 已在 `base-files.conffiles_static` 与 P2-1 文档）；`out/说明.txt` 未列 `wireless.x3.conf`。 | `out/build/SHA256SUMS.txt`；`out/build` 列 7 文件。 | 可选：加入 build/SHA256SUMS 或在说明中注明"辅助存档、与 rootfs 内 `/etc/config/wireless` 同 sha `5740da7b…`"。 |
| **P3-3** | P3 | 文档历史引用：`RE_X3 §12.1/12.3` 的"资料包 `x3-owrt-port.patch`/00 导航"不在 `x3-owrt/` 树内（同 addendum2 记录）；`flash_exec_log` 引用的"下文重刷记录"待执行后补。 | `find ai/ -name x3-owrt-port.patch` 无结果；`flash_exec_log:57` 左右。 | 交付物索引/执行后补记即可。 |
| **P3-4** | P3 | 首启后 `wifi config` 与烘焙配置的交互**尚未真机验证**（仅源码推导 + 设备上 `wifi config` 生成路径实测一致性）；AP 自动起（免 `wifi up`）亦为 netifd 源码推导（`autostart:true`/`config_start`）；若驱动/时序异常，`10-wifi-detect` 的 `retry` 或手工 `wifi up` 可兜底。 | §1.3/§1.4；`flash_exec_log §3`（手工 `wifi reload` 后 AP-ENABLED 的实测）；`utils.uc`/`wireless.uc`/`wireless-device.uc`/`mac80211.uc` 源码。 | 重刷后按 §4.3 第 3、4 步核对（`uci show wireless`、`sha256sum /etc/config/wireless`、`iw dev`/`station dump`、二次重启）。 |

**无阻塞重刷的产物/脚本缺陷**：新镜像结构、校验、U-Boot 读取语义、flag、容量、sha 清单全部 PASS；`flash` 从当前 stock A 可直接安全执行。**唯一需要处理的是"重刷时 preflight 的 2 项 B-stock 预期 FAIL"**（按 §4.2/§4.3 执行，或给 preflight 加开关/改 runbook），以及 P2-1 文档同步。

---

## 6. 未核 / 限制

1. **未重刷、未写设备**：本审未执行 `flash`/`rollback`/`stockB`；当前设备仍为 stock A、B=旧 wpad 自定义镜像（只读实测）。重刷结果（新镜像启动、WiFi 烘焙配置首启自动起 AP、重启保留、客户端重连）待执行后验证。
2. 带烘焙配置的**首启**未实测：`radio_exists` 不覆盖/不重复、`wifi config` 空操作、netifd `config_start` 自动起 AP、`macaddr` 固定 BSSID —— 均为源码级推导 +（`wifi config` 生成路径、手工 `wifi reload` 后 AP 工作的）设备实测佐证；置信度高，但严格以重刷后 §4.3 核对为准。
3. 未在 OpenWrt 内直接验证 `mtdblock7/mtdblock10` 只读（DTS `read-only` 推导）；当前设备在 stock A，不需要该路径；若将来要从 OpenWrt 更新 B，应先 `rollback --reboot` 回 A 再 `flash`。
4. 未重跑构建/打包；以独立解析 + 上一版/构建树交叉 + `KernelB` 回退重建证明；`wireless` 烘焙→squashfs 内容用解包 diff 证明。
5. 未逐行复核 `flash_exec_log.md` 全文（只读其 §0–§5 与关键值）；未核 `audit_5_addendum2` 全部细节（历史文档，20:14 前状态）；未核 `initramfs` 变体内容（X3 不使用）。
6. 快照 20:40；20:33 后除 `flash_exec_log.md`（20:34）与本报告外无文件变化；若此后重刷/改文档，以新快照为准。

---

## 7. 独立验证命令摘要（可复核）

```bash
# 1) 新 rootfs（解包 diff）
LD_LIBRARY_PATH=…/squashfs-tools-bin/usr/lib… unsquashfs -s out/build/root.squashfs
#   xz / 262144 / bytes_used 4,589,526 == len / inodes 856 / 26 frags
unsquashfs -d /tmp/audit4/rootfs3 out/build/root.squashfs      # 569 files/88 dirs/198 links; rc=2 仅 /dev/console
diff -rq /tmp/audit4/rootfs2 /tmp/audit4/rootfs3               # 仅 +etc/config/wireless；另 5 个 /lib/apk 元数据（base-files）
sha256sum /tmp/audit4/rootfs3/etc/config/wireless out/build/wireless.x3.conf \
          /tmp/x3-ref/openwrt/target/linux/airoha/en7523/base-files/etc/config/wireless   # 5740da7b…（三处相同）
unsquashfs -ll out/build/root.squashfs | grep 'etc/config/wireless'   # -rwx------ root/root 906

# 2) 独立校验器
python3 /tmp/audit4/final_check3.py      # RESULT: PASS (91 PASS / 0 FAIL)
python3 tools/x3_verify_out.py --outdir out --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb   # PASS
python3 -c "import sys;sys.path.insert(0,'tools');import x3_flash;print(x3_flash.check_local_images('out'))"
#   → kern_fit 3797428, kern_len 3788603, rootfs_len 4589526, rootfs_total 4590410
# KernelB 溯源：新 KernelB.bin 0x54 回退 0x4606d6 → sha 97c89e51… == 上一版 KernelB.bin；FIT/~crc32(FIT)=0x0213d7d9 未变
(cd out && sha256sum -c SHA256SUMS.txt)       # 6/6
(cd out/build && sha256sum -c SHA256SUMS.txt) # 6/6
(cd /tmp/x3-ref/openwrt/bin/targets/airoha/en7523 && sha256sum -c sha256sums)   # 7/7
diff out/build/openwrt-sha256sums.txt /tmp/x3-ref/openwrt/bin/targets/airoha/en7523/sha256sums  # identical

# 3) 持久化/首启逻辑（源码 + 实测路径）
# mac80211.uc radio_exists: 无 macaddr/phy 选项 → s.path 后缀匹配；phy.path 由 wifi-detect.uc::phy_path() 生成
#   = '1fa91000.pcie/pci0000:00/0000:00:00.0/0000:01:00.0' / '...+1'（flash_exec_log §3 记录 wifi config 生成相同 path）
# wiphy->n_radio 在 mac80211/wireless/mt76 无赋值 → nl80211_put_radios 不发送 → info.radios=[] → radio.index undefined
#   → radio_exists 的 radio 过滤跳过 → path 匹配返回 true → mac80211.uc 不 emit/不 commit → wifi config 空操作
# netifd: main.uc 加载 /lib/netifd/wireless.uc；config_init 读 /etc/config/wireless；new() autostart=true；
#   config_start() → dev.start()；S19wpad → S20network；find_phy 按 path（+N 拆分）绑定 phy0/phy1
# macaddr: /usr/share/schema/wireless.wifi-iface.json 含 macaddr(string) → dump_options → parse → iface.prepare 直接使用

# 4) 当前设备状态 / 重刷门禁（只读干跑）
# 端口 22 关/23 开/80 开 → stock A；telnet 只读：
#   cmdline root=/dev/mtdblock5 ... bootflag=0；tclinux_info B 五项 = 0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4606d6（旧）
#   mtd1ro/2ro=28c910a5…；mtd3ro=e4df7f7d…；mtd6ro=f9891045…；mtd7ro=8a5cb502…；mtd10ro=5924440d…（旧 wpad 自定义）
#   /sys/class/block/mtdblock{1,2,7,10}/ro = 0/0/0/0；/sys/class/mtd/mtd7/flags=0x400
python3 tools/x3_flash.py preflight --outdir out   # 15 PASS + 2 预期 FAIL（KernelB/RootfsB == stock B）；PREFLIGHT FAIL rc=1
# 主机 HTTP 9010 实测（python urllib）：SHA256SUMS.txt sha 4dcb8791…；KernelB.pad 568b3ece…；RootfsB.pad 300133fd…；flags 如 out
```

**最终判定：WiFi 持久化重建后的产物 PASS（91/91 独立断言；新 rootfs 仅 +/etc/config/wireless；新 KernelB.pad/RootfsB.pad 结构与 U-Boot 语义全通过；out/build sha 一致）；可重刷上机。** 当前设备为 stock A、B=旧自定义镜像：**直接 `flash --reboot` 即可**（`preflight` 仅 B-stock 两项预期 FAIL；不要跑 `stockB`/`write-test`；或先按 P1-A 加 `--reflash`/改 runbook）。重刷后按 §4.3 核对 `postcheck --mode openwrt` 8/8、`tclinux_info` B=`…0x4607d6`、`/etc/config/wireless` sha=`5740da7b…` 未变、`uci show wireless` 无重复、AP 自动起、客户端重连，并二次重启验证持久化。P2-1 文档同步与 P3 小项建议随重刷更新，不阻塞。
