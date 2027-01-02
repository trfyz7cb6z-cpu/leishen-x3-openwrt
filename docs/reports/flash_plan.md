> **2027-01-01 05:0x 更新**：当前设备 = **M3i**（out/ = M3i；本 runbook 的刷写/回退/postcheck 步骤不变；下文“当前设备=M3c/out=M3c/当前 M2/M3b”等状态行为历史记录，以本注与 `reports/M3_acceptance.md §21` 为准；postcheck 需显式 `--tclinux 0x454560,0x6d5c,0x44d48f,0xcc,0x5c6a3a`）。

# 雷神 X3 刷 OpenWrt 到 B 槽 —— 可执行 runbook（方案 A）

> 状态：**M1 20:16、M2 22:16、M3a 00:50（WiFi 失败）、M3b 01:41 已依次刷入 B 槽；M3c（WiFi 性能修复：NPU-RX-off + 原厂 EEPROM + 160MHz；2026-12-31 11:05 rebuild #2）轮2 三审 GO（image/flash/wifi 轮2 addendum；11:0x–11:1x）→ **11:09 已刷入 B 槽；clean 启 33/33、二次重启 33/33；当前设备 = M3c 在 B 槽运行；A 槽原厂保留****。备份：M3b `out-m3b-20261231/`、M2 `out-m2-20261230/`、M3a `m3-work/out-m3a-20261231/`；`out/`=M3c。验收 `M3_acceptance.md`（§14=M3c）；执行记录 `flash_exec_log.md §6–§9`；基准 `benchmark.md §8`。独立审核：audit_1..5 + addendum；audit_m3_kernel + addendum；M3c：`audit_m3c_image.md`/`audit_m3c_flash.md`/`audit_m3c_wifi.md`（轮1 findings 已修/文档已改；轮2 addendum：image GO / flash GO / wifi GO）。
> 只写 B 槽，**A 槽镜像（KernelA/RootfsA）不写**；flagA 仅作提交点改写。
> **M2 重要**：持久 overlay（`rootfs_data` @0x3000000..0x4500000，JFFS2）首启由 fstools 建；**重刷 `/dev/mtdblock10`/RootfsB.pad 会覆盖该区域→清空 overlay（配置回出厂/重新首启）**；`rollback`（只写 flag）不会清 overlay。**不要使用 LuCI 的“备份/刷写固件”页面**（X3 无 sysupgrade，该页不适用/不可用）；刷写只用 `x3_flash.py`（A 槽保护）或串口 `fhbootflag`。
> 工具：`tools/x3_image_pack.py`（打包/解析/flag）、`tools/x3_flash.py`（preflight / stage1-flag / flash / rollback / postcheck）。
> 主机 192.168.1.15；X3 192.168.1.13；文件服务：`python3 -m http.server 9010 --directory x3-owrt/out`（已起）。

## 0. 镜像方案（方案 A，与 stock 布局一致）
- `RootfsB`（mtd10，0x1c00000）：**0x2900000 处合法 FIT 头**（`off_dt_struct=0x38`；`data` 偏移 **0xcc**、长度=squashfs 长度；`off_strings` 指向镜像尾部 strings 表；尾部 0x1b4 填 0）+ **squashfs @0x29000cc**（= mtd9 RootfsB_Data 起点）。
  - U-Boot `load_image` 在 `RootfsB 基址` 校验 `0xd00dfeed`，并从 `rootfs_base+off_strings` 读 strings（fdt_getprop 需要）——本镜像满足（`pack_rootfs` 自检：重打包与原厂逐字节一致）。
  - `mtd9=RootfsB_Data` 非对齐（0x29000cc）→ 只读；无 `rootfs_data` → OpenWrt 用 tmpfs overlay（**配置重启不保留**；M1 验证够用，持久 overlay 留待方案 C）。
- `KernelB`（mtd7，5MiB）：`HDR2`(0x100) + FIT（`kernel@1` lzma，`load=entry=0x80088000`，sha1；`fdt@1`=X3 dtb）+ 0x1b4 尾；FIT total ≤ 0x500000。
- `flag-B.bin`：512B = `01 01 00×10 de 01 aa 3f` + 496×0xFF（整分区 sha = `40e51ca7…`）；`flag-A.bin`：512B = `00×12 84 2a 39 90` + 496×0xFF（整分区 sha = `28c910a5…`）。
- 产物：`out/KernelB.pad`（5MiB，0xFF 补尾）、`out/RootfsB.pad`（0x1c00000，0xFF 补尾）、`out/flag-B.bin`、`out/flag-A.bin`、`out/SHA256SUMS.txt`。

## 1. 前置检查（不写 flash；若 telnet 已关会自动经 web 后门开启 telnetd）：`python3 tools/x3_flash.py preflight --outdir out`
必须全部 PASS：
- `/proc/cmdline`：`root=/dev/mtdblock5` + `bootflag=0`（在**原厂 A 槽**）；`/proc/driver/fhdrv_kdrv/bootflag`=`kernel 0`。
- `/proc/mtd` 有 KernelB/RootfsB/RootfsB_Data/flagA/flagB；`/dev/mtdblock1,2,7,10` 与 `/dev/mtd1ro,2ro,3ro,6ro,7ro,10ro` 存在。
- **整分区 sha256（`/dev/mtdXro`）**：mtd1ro=mtd2ro=`28c910a5…`（A 槽 flag）；mtd3ro=`e4df7f7d…`、mtd6ro=`f9891045…`（A 槽未变）；mtd7ro=`c3aa8d8f…`、mtd10ro=`4709c3f2…`（B 槽原厂）。
- MemFree ≥ 150MB（/tmp 是 ramfs，需 ~35MB）；X3→192.168.1.15 ping 通；`LD_LIBRARY_PATH=/fhrom/lib /fhrom/bin/wget` 能从 :9010 下 `test.txt`。
- 本地镜像结构自检（HDR2/CRC、FIT、rootfs 头/strings/data@0xcc/hash/hsqs、HDR2 rootfs_len 一致、尺寸限制）。

## 2. 刷写步骤（`x3_flash.py`，每步读回校验；任何不符即中止且尽量不改 flag）
### 2.0（强烈建议，零切换 dry-run）`stage1-flag --reboot`
1. 只写 `flag-B.bin` 到 `/dev/mtdblock2`（flagB；U-Boot 先用 flagA，所以此刻**不生效**）；`sync`。
2. 读回 `/dev/mtd2ro` 整分区 sha 应 = `40e51ca7…`；`/dev/mtd1ro` 仍 = `28c910a5…`。
3. `reboot`；等 60–90s；`postcheck --mode stock` 应仍进 A（`root=/dev/mtdblock5`、`bootflag=0`；`/proc/version` 4.4.115 2024-04-30）。
   → 证明：写 flagB + CRC + 读回 + 复位 + U-Boot 仍选 A 全链路 OK；此时设备状态：flagA=A、flagB=B（仍从 A 启动）。
   ⚠ 若想恢复到原始双 A：`rollback`（写回 flagA=A/flagB=A）。

### 2.1 主刷写 `flash --reboot`
1. 复核 A 槽 mtd3ro/mtd6ro sha 未变；下载 `KernelB.pad`、`RootfsB.pad`、`flag-B.bin`、`flag-A.bin` 到 `/tmp` 并 `sha256sum` 与主机一致。
2. 备份原 flag 到 `/tmp/x3_backup_flag{A,B}.orig`（512B；主机另有 `x3_dump/mtd1/2.bin`）。
3. **KernelB**：`dd if=/tmp/KernelB.pad of=/dev/mtdblock7 bs=131072 conv=notrunc; sync`；读回 `/dev/mtd7ro` 整 5MiB sha == `KernelB.pad` sha；不等 → 中止（flag 未动，仍 A）。
4. **RootfsB**：`dd if=/tmp/RootfsB.pad of=/dev/mtdblock10 bs=131072 conv=notrunc; sync`（224 块）；读回 `/dev/mtd10ro` 整 0x1c00000 sha == `RootfsB.pad` sha；不等 → 中止（flag 未动）。
5. **flagB**：`dd if=/tmp/flag-B.bin of=/dev/mtdblock2 bs=512 count=1 conv=notrunc; sync`；`/dev/mtd2ro` sha == `40e51ca7…`。
6. **flagA（提交点）**：`dd if=/tmp/flag-B.bin of=/dev/mtdblock1 bs=512 count=1 conv=notrunc; sync`；`/dev/mtd1ro` sha == `40e51ca7…`；`od -An -tx1 -N16 /dev/mtd1ro` = `010100000000000000000000de01aa3f`。
7. 复核 A 槽 mtd3ro/mtd6ro 仍 stock；`sync; reboot`。
8. 等 60–90s；`postcheck --mode openwrt`（**必须显式 `--mode openwrt`**；auto 对 OpenWrt 仅在 22 开且 23/80 关时识别，脚本已修）：TCP 22 可连、SSH 可登录；不再用 ping；`/proc/cmdline` 含 `root=/dev/mtdblock9`、`bootflag=1`；`/proc/version` 6.18.x；`/proc/mtd` 见 mtd9=RootfsB_Data；`ip addr`/`ifconfig` 见 br-lan 192.168.1.13（无 `-br`）；`dmesg` 看 mt7530/eth/pcie/mt7915/nand。

## 3. 回退到原厂 A 槽：`rollback --reboot`
- 仅在 X3 还能连上时（原厂 A 或 OpenWrt 正常运行时）可用：下载 `flag-A.bin` → 写 `/dev/mtdblock1`（先，提交）→ `/dev/mtd1ro`=`28c910a5…` → 写 `/dev/mtdblock2` → `/dev/mtd2ro`=`28c910a5…` → `sync; reboot`。
- 重启后 U-Boot 走 A：`root=/dev/mtdblock5`、`bootflag=0`；原厂系统回来（Web/telnet 后门；B 槽内容被覆盖不影响 A）。
- **若新内核/根文件系统起不来**（无网络）：**无自动回退**（反汇编已确认：imgread 选中槽失败只返回 -1，不切槽；内核 panic 无用户态）。恢复只能：串口进 U-Boot `fhbootflag set 0`+`reset`，或拆机 TTL / SPI-NAND 编程器（写回 `x3_dump/mtd7.bin`/`mtd10.bin`）。**这是最大风险，刷前必须用户书面确认。**

## 4. 失败处理/异常清单
| 现象 | 处置 |
|---|---|
| 写入 dd 报 I/O error / 读回 sha 不符 | 立即停；flag 未写（仍 A）；检查 mtd 坏块/供电；可重试写镜像；**不要**写 flag |
| 写 flagA 后 reboot 无网络/无响应 | 无自动回退 → 串口 `fhbootflag set 0`/`reset`（或 TTL 重写 flagA=`00×12 84 2a 39 90`；或编程器刷回 B 原厂备份）；先查是否只是慢（等 2–3 分钟；看网口灯/ARP） |
| 进 OpenWrt 但网口不通 | 若有串口：登录 root 看 dmesg / `ip addr` 或 `ifconfig`；无串口且无网络=同上传奇；A 槽仍可回（若还能进系统则优先 rollback） |
| 进 OpenWrt 后 WiFi 没起 | 不影响有线/SSH；看 `dmesg | grep -i mt79`、`ls /sys/class/ieee80211`；WiFi 为 M1 次优先 |
| 需要回 A | `rollback --reboot`（网络能通时）；或串口/编程器 |

## 5. 风险与用户知情同意（门禁）
- **无串口、无自动回退、无 kexec/initramfs 预验证**（stock 内核 `CONFIG_KEXEC`/`BLK_DEV_INITRD`/`WATCHDOG` 均未开）。首次引导新内核只能从 flash 起；失败=只能拆机 TTL/编程器（或维修店）。
- **A 槽镜像（KernelA/RootfsA）全程不写**（每步校验 mtd3ro/mtd6ro）；flagA 仅作提交点改写；B 槽原厂镜像有 `x3_dump/mtd7.bin`/`mtd10.bin` 备份可经串口/编程器写回。
- 可接受的降低风险顺序：① `stage1-flag` 验证 flag 写入+复位+仍 A；② `flash` 覆盖 B + 提交 flagA；③ 失败则串口/编程器。**是否执行由用户明确授权**；本 runbook 与 `boot_format.md`/`upgrade_format.md`/两份审核报告共同作为操作依据。
- 数据时效：`x3_dump/mtd11.bin`（/fhconf 等活动 UBI）已过期，不作恢复依据；`/tmp` 重启丢失备份；主机 `x3_dump/` 是最终兜底。

## 6. 执行前已实测证据（2026-12-30 18:4x，`x3_flash.py write-test`）
- `/dev/mtdblock7`、`/dev/mtdblock10` 可 **O_RDWR 写**，写入**确实生效**并可通过 `/dev/mtd7ro`/`/dev/mtd10ro` 读回看到变化（不是缓存假象）：
  - KernelB 尾部块 39（0x4E0000..0x500000，原全 0xFF）：写 128K 0x00 → mtd7ro sha 由 `c3aa8d8f…` 变 `68cbe90c…`；恢复 0xFF → 回到 `c3aa8d8f…`。
  - RootfsB 尾部块 223（0x1BE0000..0x1C00000，原全 0xFF）：写 128K 0x00 → mtd10ro sha 由 `4709c3f2…` 变 `d4f0928d…`；恢复 0xFF → 回到 `4709c3f2…`。
- 只动 B 槽未使用尾部块；A 槽未动；恢复后 mtd7ro/mtd10ro 与 x3_dump 一致。
- 结论：`mtdblock` 写路径 + `mtdXro` 读回校验在实际设备上可行；**写整个 5MiB/28MiB 分区** 与写 128K 块走同一路径（`dd ... || sync || sha256sum mtdXro`）。
- 未测试（无法安全测）：整分区 5MiB/28MiB 连续写的耗时/失败模式；mtdblock 写期间断电；坏块（stock 视角 bad_blocks=0，BMT 未验证）。

## 7. 补充（audit-3 后，2026-12-30 19:15）
- **重启后 telnet 说明（audit-5 F3）**：原厂系统的 telnetd 是 web 后门临时拉起的（`-L 23 -P /var/tel_passwd`，`/fhdata/factorymodeflag` 不存在），**每次 reboot 后都会关闭**；`postcheck --mode stock` 与 `rollback` 的 telnet 分支会**先自动 GET 后门 URL**（`http://192.168.1.13/telnet?enable=1&key=F01122334450`，key=br0 MAC `f0:11:22:33:44:50` 大写去冒号，切槽不变）再连。手工操作时也要先 `curl`/浏览器访问该 URL。
- **建议上机顺序**（把"仅切原厂 B 槽"演练作为第一步，audit-2 P0#4 / audit-3 P0-A）：
  1) `preflight`（全 PASS）；
  2) `write-test`（已跑过；可再跑：只动 B 尾部块并恢复）；
  3) `stage1-flag --reboot` → 重启**应仍进 A**（flagB=B 不生效；`postcheck --mode stock` 核对 root=mtdblock5/bootflag=0）；
  4) **`stockB --reboot`** → 只切 flag 到原厂 B（镜像仍原厂 2023）→ `postcheck --mode auto`（或 `--mode stock`）应见 `root=/dev/mtdblock9`、`bootflag=1`、`/proc/version` 含 `4.4.115 ... 2023`、`/proc/driver/fhdrv_kdrv/bootflag` 期望 `kernel 1 / rootfs 1 / app 0`、能进 telnet/Web；**验证通过后 `rollback --reboot` 回 A**，再 `postcheck --mode auto` 确认回 A（root=mtdblock5、2024-04 内核；`/proc/driver/fhdrv_kdrv/bootflag` 回 `kernel 0 / rootfs 0 / app 0`；`mtd1ro/2ro`=`28c910a5…`）；**回 A 后重跑 `preflight` 应再次全 PASS**，再执行 `flash`。
     - 此步验证整条链：flag 写→CRC→复位→U-Boot 选槽→原厂 B 内核→B rootfs→网络/telnet；若 B 原厂起不来，同样需串口（残余风险）。
  5) `flash --reboot`（写自定义 KernelB/RootfsB + flagB + flagA 提交）→ `postcheck --mode openwrt`。
- **OpenWrt 内回退 A**：`rollback` 优先走 SSH（`ssh -i /tmp/x3_ssh_key root@192.168.1.13`）：用 OpenWrt 的 `wget`/`uclient-fetch` 从 :9010 下 `flag-A.bin`（512B）→ `dd bs=512 count=1 conv=notrunc` 写 `/dev/mtdblock1`、`/dev/mtdblock2` → `sync` → **`sha256sum /dev/mtd1ro /dev/mtd2ro` 两条都必须 = `28c910a5…`** → `reboot`。SSH 不通则走 telnet+su（仅原厂系统；**重启后 telnet 默认关闭，需先 GET `http://192.168.1.13/telnet?enable=1&key=F01122334450` 开后门**，脚本自动做）。**前提**：OpenWrt DTS mtd1/mtd2 可写（已改）+ `/dev/mtdblock1/2`、`/dev/mtd1ro/2ro` 存在（首启验证项）。**注意**：OpenWrt busybox **没有 `od`**（只有 `hexdump`），脚本已不用 `od`。
- **OpenWrt 首启验收项**（`postcheck --mode openwrt` 会打印）：
  - `/proc/cmdline`：`root=/dev/mtdblock9`、`bootflag=1`；`/proc/version` 6.18.x；
  - **overlay 正确判据（audit-5 修正）**：方案 A 无 rootfs_data → fstools `ramoverlay`：`overlayfs` 挂在 **`/`**（upper=`/tmp/root/upper`、lower=`/rom`），`/rom` 是 squashfs，tmpfs 挂在 `/tmp/root`；**不是 `/overlay` 挂 tmpfs**。dmesg 应见 `mount_root: no usable overlay filesystem found, using tmpfs overlay`（`mount` 可见 `overlay` on `/`、`/rom` squashfs、tmpfs on `/tmp/root`）；`touch /etc/_t` 可写；`ip addr`/`ifconfig`：`br-lan` 192.168.1.13（**注意 OpenWrt busybox 1.38 的 `ip` 不支持 `-br`**）；TCP 22 可连、SSH 正常；
  - `cat /proc/mtd`：mtd9=RootfsB_Data；`cat /sys/class/net/*/address`：br-lan/lan1=f0:11:22:33:44:50、lan2..4=…51/52/53；
  - `dmesg | grep -iE 'mt7530|eth|pcie|mt7915|nand|squashfs|overlay'`：无致命错；`ls /sys/class/ieee80211` 看 WiFi probe；
  - `/dev/mtdblock1/2`、`/dev/mtd1ro/2ro` 存在且 `sha256sum /dev/mtd1ro`=`40e51ca7…`（B flag）；远程回 A 演练（可先在 SSH 里只读确认，不必立即回）。
- **用户同意门禁**：无串口/无自动回退 + tmpfs overlay 首启单点；须用户明确授权后才能执行 `stockB`/`flash` 的 `--reboot`。若仅授权到"原厂 B 槽演练"，则做完 `stockB` 验证后立刻 `rollback` 回 A。
- **已实现项**：`check_local_images` 已含 Image≥4MB、load/entry=0x80088000、squashfs `bytes_used==data_len`/`block=0x40000`/`compression=4`、HDR2 rootfs_len 一致；`postcheck --mode auto` 已修（先看 22/23/80；OpenWrt 22 开且 23/80 关→openwrt）；`postcheck` 采用 TCP 端口不再用 ping；OpenWrt 采集用 `ip addr`/`ifconfig`（busybox 无 `-br`）；`rollback` 用 wget+512B+双 sha、不用 `od`；`port_build` 中 root 口令为 X3 原厂 root 口令（见 `docs/SANITIZATION.md` 占位说明）。
- **口令说明（重要，修正旧稿）**：原厂 Web/telnet `admin` 口令与原厂 `su`/root 口令是**两套不同的规则**（历史旧稿曾误写“OpenWrt 自建 admin 口令与原厂 Web 口令相同”——**不正确**）。OpenWrt LuCI 的 `admin` 口令是安装/配置时自设的独立口令（示例占位 `change-me-wifi`），原厂 Web 口令由设备 MAC 派生（占位 `hg2x0334450`）；具体以你设备/环境变量 `X3_*_PW` 为准。
- **WiFi（M1）**：wpad-basic-mbedtls 已装；M1 不预置 `/etc/config/wireless`；首启后若 `/sys/class/ieee80211` 有 phy，执行 `wifi config && wifi up`（或 `uci set wireless.@wifi-iface[0].ssid=X3` 等）再配 SSID/PSK（原厂 SSID `X3`/`X3_5G`；PSK 见 `/fhconf` 备份/原机；MAC `f0:11:22:33:44:60`/`:38`）。


## 7.5 重刷（B 槽已是自定义镜像时）
- 场景：已刷过 OpenWrt（B 槽为自定义，如本次加 wpad/WiFi 配置后的重建），要**只更新 B 槽**。
- 步骤：① 从 OpenWrt 执行 `rollback --reboot`（SSH 分支；两阶段校验）回原厂 A；`postcheck --mode auto` 确认 A；② 在 A 槽直接 `flash --reboot`（**不要跑 `preflight` 全量**：其中 `KernelB==stock B`、`RootfsB==stock B` 两项会按预期 FAIL；`flash` 自身只校验 A 槽 stock、下载 sha、写后 mtd7ro/mtd10ro 读回与 A 槽未变，不要求 B stock；也**不要**跑 `write-test`/`stockB`，它们会按设计因 custom B 拒绝）；③ `postcheck --mode openwrt` → 二次重启再验。
- 本次实测：`preflight` 重刷前 = 15 PASS + 2 预期 FAIL；`flash` 成功（KernelB.pad `568b3ece…`、RootfsB.pad `300133fd…`）；`postcheck` 8/8；二次重启仍 8/8；`/etc/config/wireless` sha `5740da7b…` 不变；客户端自动重连。
- 方案 A 的 `/etc` 是 tmpfs overlay：**只有烘进 squashfs 的文件才跨重启持久**（本次：`/etc/config/wireless`、`/etc/dropbear/authorized_keys`、`/etc/board.d/02_network`、`/etc/uci-defaults/99_x3_setup`）；运行时 `uci commit` 的更改重启会丢（IP/hostname/root 口令由 99_x3_setup 每次启动重设；WiFi 用烘入配置）。持久可写 overlay（rootfs_data）留 M2 方案 C。

## 7.6 M2 镜像（LuCI + 持久 overlay + flow offload + WiFi noscan）重刷/验收
- 当前设备：**原厂 A 槽在线**（21:33 rollback 后；flag 双 A；A 槽 stock；B 槽=旧 OpenWrt `568b3ece…`/`300133fd…`）。允许直接 `flash --reboot`（`flash` 只校验 A 槽 stock、下载 sha、写后 mtd7ro/mtd10ro 读回、A 槽未变；不要求 B stock）。**不要跑** `preflight` 全 PASS 门禁（B 自定义 → 16 PASS + 2 预期 FAIL=18 项）、`write-test`、`stockB`。
- M2 变更（相对 LuCI 草案；audit-4/5 已核）：① DTS 加 `rootfs_data` @0x3000000+0x1500000（rw；fstools/JFFS2 持久 overlay；`/proc/mtd` 新增 mtd11=rootfs_data，config 变 mtd12；stock A 视图不变）；② `99_x3_setup` 增：`firewall.@defaults[0].flow_offloading='1'`/`flow_offloading_hw='1'`、首启向 `/etc/config/rpcd` 追加 **admin** 登录（`$1$x3admin$…`=change-me-wifi；root 保留 `$p$root`=f1ber）；③ `/etc/config/wireless` radio0 加 `noscan '1'`（2.4G HE40 不被 OBSS 降到 20MHz；5G 仍 HE80）；④ `/etc/hotplug.d/net/30-x3-flowtable`（AP 加入 br-lan 后 15s reload firewall，让 fw4 的 hw flowtable 覆盖 AP 设备）；⑤ rootfs 含 LuCI/中文/uhttpd/rpcd；⑥ `x3_image_pack.py` 增 rootfs 结束 < 0x3000000 断言（rootfs_data 起点；squashfs ≤ 0x6fff34）；⑦ `postcheck --mode openwrt` 共 **16 项**（原 11 + mtd rootfs_data + persistent overlay + tclinux_info B + admin ubus 登录 + HTTP 表单登录 POST→200 管理页；带重试/等 JFFS2；口令可用 X3_ROOT_PW/X3_ADMIN_PW 覆盖）。
- 当前 M2 产物（`out/`）：`KernelB.pad` `45b80f88…`（KernelB.bin 3,797,756B `546c2832…`；dtb `53e5131e…` 7,648B）、`RootfsB.pad` `4eb1af15…`（RootfsB.bin `e227dd4e…`）；rootfs `30b0a1c9…` 5,126,738B；**B tclinux_info `[0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52]`（HDR2 total 0x39f2fc / CRC 0xecc1eb5f / FIT 0x39f1fc / kernel@1 0x1f4c）**；rootfs total `0x4e3dc6`、off_strings `0x4e3bc4`、data_len `0x4e3a52`；`x3_verify_out.py` PASS；`out/SHA256SUMS.txt`、`out/build/SHA256SUMS.txt` 已更新。
- 刷写：`python3 tools/x3_flash.py flash --outdir out --port 9010 --reboot` → 等 ~90s → `postcheck --mode openwrt` 应 **16/16 PASS**（含 mtd rootfs_data、persistent overlay、tclinux_info、Web/LuCI root+admin 登录与 HTTP 表单登录；首启 JFFS2 切换需 ~10–30s，脚本会等 overlay 就绪，最多 75s）。**注意 auto**：新镜像 22+80 开、23 关 → 22 开即判 openwrt（`--mode auto` 亦应可用）。
- Web 验收（浏览器/curl）：① `curl -sI http://192.168.1.13/` → 200；`curl -sI http://192.168.1.13/cgi-bin/luci/` → **403 + `X-LuCI-Login-Required: yes`（正常，不是错误）**；② 浏览器打开 `http://192.168.1.13/` 自动跳 `/cgi-bin/luci/` → 登录页（简体中文/英文）→ **用户名改成 `admin`、口令 `change-me-wifi`**（登录页默认预填 `root`；也可用 `root` / `f1ber@dm!n334450`；**LuCI 的 Router Password 只改 root、不改 admin**）→ 进入管理页（状态/网络/无线/防火墙/系统/包管理）；③ 修改一个设置（如 `系统→主机名` 或 `无线` 改 SSID/密码）→ 保存 → `reboot` → 重新登录应保留（**持久 overlay 生效**）；④ `cat /proc/mtd` 见 `mtd11: ... "rootfs_data"`、`mtd12: ... "config"`；`mount | grep -E 'overlay|jffs2'` 见 `overlayfs:/overlay` + `/dev/mtdblock11 on /overlay type jffs2`；`df -h /overlay`；`touch /etc/_p; reboot` 后 `/etc/_p` 仍在；⑤ flow offload：`cat /etc/config/firewall | grep -E 'flow_offload'` 应为 `1`/`1`；`nft list ruleset | grep -A4 flowtable` 预期有 `flowtable ft { ... }`（`flags offload; devices = { lan1, lan2, lan3, lan4[, phy*-ap*] }`）与 `flow offload @ft`（**AP/桥接模式无 L3 forward → 0 条 flow；硬件 PPE 只在路由/NAT 模式才可能生效（驱动链 DSA TC_SETUP_FT→conduit eth0→airoha_ppe DSA-aware 存在，M2 未实测；AP 口 hw offload 需 WED=active，属 M3）；M2 定位=默认配置就绪+软件 flowtable，不宣称 hw offload 生效**）；⑥ `iw dev phy0-ap0 info` 2.4G 应 width 40MHz（noscan 生效；若仍 20MHz/干扰/兼容问题 → `uci set wireless.radio0.noscan=0; uci commit wireless; wifi reload` 回退并记录）；客户端连接/上网；⑦ 二次重启 `postcheck` **16/16** + Web/无线/overlay 保留（二启 `mount` 不再有 tmpfs /tmp/root）；⑧ A 槽 `mtd3ro/mtd6ro` 仍 stock；⑨ `/etc/config/rpcd` 中 `grep -c "username 'admin'"` = **1**；`grep '^root:' /etc/shadow` 应为 `$1$x3salt$…`。

- 回退：`rollback --reboot`（SSH；两阶段）→ A 槽原厂；或串口 `fhbootflag set 0`。
- 注：首启 `mount` 可能同时见 `overlayfs:/overlay` + `jffs2` + 残留 `tmpfs /tmp/root`（正常，fstools `cp -a` 后未 umount）；二启无 `/tmp/root`。`logread` 首启可见 `no jfs2 marker found`/`performing overlay whiteout`/`synchronizing overlay`，二启可见 `switching to jffs2 overlay`/`mounting jffs2 overlay`（无 "switch2jffs" 字样）。
- 本镜像的"临时/持久"：持久 = `/etc/config/*`（overlay）、`/etc/config/wireless` 出厂的 squashfs 默认 + overlay 改动、root 口令（99_x3_setup 首启写入 overlay；之后改 root 持久）、admin/change-me-wifi（rpcd 配置在 overlay，首启追加一次；之后持久）；`/etc/uci-defaults/99_x3_setup` 首启后会在 overlay 被删除（whiteout），不再重复执行；**注意**：若将来重置 overlay（删除 rootfs_data 内容）会重新首启流程（IP/root/admin/flow offload 重设）。

## 7.7 M3 镜像（fork 6.18.64：WED/NPU + TSO/LRO + thermal/cpufreq + OpenNPU v8 + iperf3）刷写/验收
- **刷前**：audit-m3-kernel 第二轮（§11/§12）+ audit-4（rootfs/镜像）+ audit-5（刷写/门禁/验收/基准）全部 PASS/GO；`x3_verify_out.py` PASS；P0/P1 关闭；`out/` 为 M3（`KernelB.pad 68cdc9fe…`、`RootfsB.pad 99037330…`；rootfs `14ce0b10…` 5,467,494B；dtb `6640028f…` 27,631B；Image `52997093…`；B tclinux_info `[0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66]`；HDR2 total `0x437058`/CRC `0x6c74e113`/FIT `0x436f58`/kernel@1 `0x6d5c`）；M2 备份 `out-m2-20261230/`（可 `--outdir out-m2-20261230` 重刷）。
- **流程（历史/重刷参考）**：M3b 已于 01:41 上机；如需重刷：当前 **M3b 在 B** → `python3 tools/x3_flash.py rollback --outdir out --port 9010 --reboot`（两阶段校验；回 stock A；`postcheck --mode auto` 确认 A）→ **直接** `python3 tools/x3_flash.py flash --outdir out --port 9010 --reboot`（A 槽 stock 校验；**不要**跑 `preflight` 全 PASS/`stockB`/`write-test`；B=M2 自定义 → `preflight` 16 PASS+2 预期 FAIL）→ 等 ~90–120s（首启 NPU 固件 defer/retry 1s、JFFS2 切换）→ `python3 tools/x3_flash.py postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66`（M3 下共 **33 项** = 16 基础 + 17 M3：6.18.64、NPU fw 文件、wed_enable=Y、NPU fw version/NPU active、NPU RX、registered WED、**PPE offload setup (route-mode only)**、NPU debugfs(status/counters)、WED debugfs(wed0/wed1)、thermal、cpufreq、iperf3、**flowtable ft flags offload**、**no fw4 software fallback（无 Hardware flow offloading）**、**WiFi APs up (phy0-ap0/phy1-ap0)**、**WiFi widths (2.4G 40MHz / 5G 80MHz)**、**hostapd ubus object**（audit-m3/audit-4 指出 M3a 30/30 未覆盖 WiFi→新增；M3a 上 33/33 实测）；M2 上仍 16/16 自动跳过 M3 项。**PPE 断言三态**：AP/桥接模式无 forward 流→`PPE offload setup completed` 不出现→记 `not-triggered PASS`（正常）；路由/NAT 首流后出现 `successfully`→PASS；出现 `CPU-direct`→FAIL（NPU 未就绪）；`audit-5` 指出该 dmesg 仅由 `TC_SETUP_CLSFLOWER`/offload 回调触发，`PPE Initialization completed` 是另一串。**33/33 ≠ hw offload 生效**：AP 模式 0 flow，PE/WED/NPU 实际加速需路由/NAT 实测（见 §7.7 路由测试）。首次 M3 若某项与实际不符→先看输出判断是真问题还是断言需对齐，脚本可改不需重刷）。
- **M3 关键验收**（详见 `M3_acceptance.md`）：`dmesg` 见 `NPU fw version: v8.0.0`、`NPU RX: model 3, port 0`、`registered WED0/WED1`；**`PPE offload setup completed successfully` 仅在路由/NAT 首流后出现**（AP/桥接不出现属正常；若出现 `(no NPU, CPU-direct)` 则 NPU 未就绪）；`/sys/module/mt7915e/parameters/wed_enable`=Y；`/sys/kernel/debug/airoha_npu/{status,rings,counters}`（status 有 `firmware: v8.0.0`）、`/sys/kernel/debug/wed1/txinfo`；`mt7915e 0000:01:00.0`+`mt7915e_hif 0001:01:00.0` probe；`phy0/phy1`+AP 起、客户端连接/上网；`nft list flowtables` devices 含 lan1..4+phy0-ap0/phy1-ap0+`flags offload`；`dmesg | grep -i 'Hardware flow offloading'` 不出现（出现=回退软件）；`iw dev phy0-ap0 info` 2.4G 40MHz、phy1 80MHz；`cat /sys/class/thermal/thermal_zone0/temp` 合理；`/sys/devices/system/cpu/cpu0/cpufreq/`（500–1100MHz/ondemand）；`which iperf3`；Web admin/change-me-wifi+root/f1ber、中文；`/proc/mtd` mtd11 rootfs_data/mtd12 config；overlayfs:/overlay+jffs2；A 槽 stock；`mtd1ro/2ro`=40e51ca7…；二次重启再 33/33 + marker/uci 持久 + WiFi/Web/NPU/WED 保持；`iperf3` 双向 + `x3_bench.py`（M3 vs M2 vs stock，`benchmark.md`）；**若 NPU 失败导致 mt7915e 不 probe（无 WiFi）**：`rollback --reboot` 回 A，或按 `m3_port_notes.md §9.2` 重编 mt76（去 NPU 开关，仅 mt76+rootfs）再试；M2 可重刷。
- **回退**：`rollback --reboot`（SSH/串口 `fhbootflag set 0`）→ stock A；M2 备份 `out-m2-20261230/` 可重刷；M3 失败不写 A 槽。

## 7.8 M3c 镜像（WiFi 性能修复：npu_rx=0 + 原厂 EEPROM + 160MHz；2026-12-31 11:05 rebuild #2）刷写/验收（**已执行 11:07–11:19：rollback→stock A→flash→等155s→33/33→二次重启 33/33；见 `flash_exec_log.md §9`**）
- **产物（`out/`=M3c）**：`KernelB.bin 4,419,672B sha 278cc2f7…`、`KernelB.pad sha 8a50f533…`；`RootfsB.bin 5,728,830B sha 5177983c…`、`RootfsB.pad sha cf281bfd…`；`root.squashfs 5,727,946B sha e7a19493…`；`tclinux_info B [0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ca]`；RootfsB total `0x576a3e`/off_strings `0x57683c`/data `0x5766ca`；`Image`/dtb 未变；容量余量 KernelB.bin 823,208（<0x4E0000 692,136）/rootfs 1,611,882；rootfs 末尾相对 0x5766ca/绝对数据末尾 0x2e76796 / 分区内末尾 0x2e76a3e <0x3000000；KernelB 与 M3b 仅差 rlen 3 字节（0x54..0x56）。M3b 历史值见 §7.7。
- **根因/修复**：① `npu_rx=0`（mt7915e 新模块参数，默认 0、0444 仅加载时）修 AP/桥接模式上传 26–31 → 273–458Mbps（典型 316–458）（`wed=1` 经主机 477.2–535.8/273.0–381.1；`wed=0` 见 `benchmark.md §8`）；② 原厂 MT7916 EEPROM 4K（`/fhdata/wlan/RT30xxEEPROM_5.bin` 前 4096B；真实功放表、5G 2→3 链、信号 -60→-33；dmesg 仍打印 `eeprom load fail, use default bin` 属正常回退）；③ 5G ch36 HE160（用户要求；DFS CAC 60s；冷启动 5G AP ~100–115s；**无 OBSS 153→149**——那是旧 ch153/80MHz 的观察）；④ `modules.conf`/`90-x3-wed`=`wed_enable=1 npu_rx=0`；⑤ 新 SSH 公钥（root 口令不变）；⑥ 权限修复：文件/目录/符号链接 755、modules.conf/eeprom 644、authorized_keys 600（轮1 审计发现首版构建 0700 → procd 以 uid 81 起 ubusd EACCES → 服务全不启；已重建并校验，见 `audit_m3c_image.md` 轮2）。
- **刷入前状态（本次）**：B 槽 = M3b rootfs + 测试 overlay（overlay 有 EEPROM/补丁 ko/wed=0/160MHz/新 key/测试页；**刷 M3c 清 overlay**，rootfs 自带全部修复，不依赖 overlay）；A 槽 stock。`out/` 已就位（9010 服 `out/`）。**不要**跑 preflight 全 PASS/stockB/write-test（B 自定义）。
- **步骤**：① `python3 tools/x3_flash.py rollback --outdir out --port 9010 --reboot`（flag→A；两阶段校验 `250e4347…`/`28c910a5…`；回 stock A）→ 等 ~70–85s → `python3 tools/x3_flash.py postcheck --mode auto`（确认 stock A；自动开 telnet）；② `python3 tools/x3_flash.py flash --outdir out --port 9010 --reboot`（A 槽 stock 校验；下载 sha：`8a50f533…`/`cf281bfd…`；写 mtd7=`8a50f533…`、mtd10=`cf281bfd…`、flagA/B=`40e51ca7…` 读回；A 槽 mtd3/6 不变）；③ **等 ≥140–150s**（boot：~15s NPU fw、~27s mt7915e/NPU、~45–55s 2.4G AP/SSH/overlay、**5G ch36 HE160 DFS CAC 60s → 5G AP ~100–115s 才 ready**；如只 WiFi 项失败，等 20–30s 重跑）→ `python3 tools/x3_flash.py postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ca` 期望 **33/33**（参数断言要求 `wed_enable=Y`、`npu_rx=N`；`npu_rx` debugfs `started: 0`）；④ 二次重启（等 ≥140–150s）→ 再 33/33；确认 overlay 持久、`/lib/modules/6.18.64/mt7915e.ko` sha `acf62b82…`、`/lib/firmware/mediatek/mt7916_eeprom.bin` md5 `606fa754…`、`txpower_sku` 非空、`ps` 中 ubusd(uid 81)/dropbear/uhttpd/wpad/ntpd/dnsmasq 正常（权限修复验证）、无 oops、`/tmp` 无测试残留；⑤ WiFi 复测（`benchmark.md §8`：平板经主机 ~477–536/351–381、直连 ~465–500/316–337；iPhone/联通 App 预期 ~500–530/200；2.4G）；⑥ 记录 `flash_exec_log.md §9`、`M3_acceptance.md §14`。
- **回退（重要，审计轮1 修正）**：① A 槽 stock：`rollback --outdir out --port 9010 --reboot` 或串口 `fhbootflag set 0`；② M3b：另起 9014 服务 `out-m3b-20261231/`，stock A 下 `flash --outdir out-m3b-20261231 --port 9014 --reboot`；**注意 M3b/M2/M3a rootfs 的 authorized_keys 是丢了私钥的旧 key**：回退后先用 root 口令 `f1ber@dm!n334450`（PasswordAuth on）登录并 `cat x3-owrt/keys/x3_ssh_key.pub | ssh root@192.168.1.13 'cat >> /etc/dropbear/authorized_keys; chmod 600 /etc/dropbear/authorized_keys'`（公钥 `x3-owrt/keys/x3_ssh_key.pub`），否则 `postcheck` 的 key-only SSH 全 FAIL；**M3b 用新 postcheck 预期 32/33**（仅 `M3 mt7915e params` FAIL：旧模块无 npu_rx；WiFi/其余 32 项 PASS）；M3a 29–30/33（WiFi 项 FAIL，不推荐）；M2 `out-m2-20261230/`（9012；默认 M2 tclinux/16 项 → 16/16，同样需补新公钥）；③ 重刷任何镜像都清 overlay；**运行态 `mtd10ro` 因 overlay 与 RootfsB 尾部重叠而 ≠ pad（正常）**——不要用运行态 mtd10ro 校验 pad；只有刷写前（stock A 读回）或 `mtd10ro` 在无 overlay 写入时才有意义；本次 flash 的 mtd7/mtd10 读回发生在写后立即（overlay 尚未挂载）有效。
- **已知限制（须写入最终答复）**：AP/桥接模式下行 ~465–555（典型 477–536，上限 555）Mbps（CPU 发送上限；原厂 ~900 靠厂商 L2 WHNAT；路由模式可解锁 WED ~800–1000 但用户要求不切，未测）；上行本地 316–458/互联网受 ISP 200；5G 160MHz 冷启动 5G AP ~100–115s（DFS CAC 60s）；iPhone 160MHz 行为未验证；M2 无 NPU RX、未同条件复测；无同客户端同条件 before/after；修后 iPhone/2.4G/App 未复测；路由/NAT PPE/WED 未实测；UART 20MHz 未测；STA 不可用；hostapd root-in-jail；`wed=0+npu_rx=1` 未测；模块未 strip。
## 8. 用户知情同意签字项（audit-5 F6/G3 措辞；执行 `stockB`/`flash` 的 `--reboot` 前逐条确认）
- [ ] 我已被告知：**X3 没有串口、U-Boot 没有自动回退**；如果切到 B 后原厂 B / OpenWrt 起不来或网络不通，**只能拆机接 3.3V TTL 串口或用 SPI-NAND 编程器**恢复，期间设备离线。
- [ ] 我已知晓：脚本**不写**原厂 A 槽镜像 KernelA/RootfsA（mtd3/mtd6，每步校验 sha=`e4df7f7d…`/`f9891045…`）；**`flagA`/`flagB` 是槽位选择标志，`stockB`/`flash` 会在镜像写完后按顺序把它改写为 B（`flagA` 为提交点），`rollback` 会把两者写回 A**。两 flag 都无效时 U-Boot 会清零并回 A 槽（`boot_format.md` 槽位行），因此 flag 写坏不等于变砖，但设备会需要重新 rollback/刷写。B 槽原厂镜像有 `x4-re/x3_dump/mtd7.bin`/`mtd10.bin` 备份。
- [ ] **M3 知情/授权（2026-12-31）**：**☑ 直接刷 M3b（01:41 已执行；当时 M3a 在 B→`rollback` 回 A→`flash --outdir out`；现在 M3b 在 B；重刷需先 `rollback`）；不跑 preflight 全量/stockB/write-test；`postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x536d66` 期望 33/33）**；已知：① NPU 是 mt7915e probe 硬前提（NPU/OpenNPU 异常→WiFi 不 probe，但 SSH/LAN 仍在；可 `rollback` 回 A / 重编 mt76 / 回 M2 `--outdir out-m2-20261230` 需把 9010 切到该目录或另起 9012）；② HEAD 有 `airoha_qdma_wr` 魔数（LAN 极端风险→回退/串口/编程器）；③ `platform.sh` 拒绝 sysupgrade（74/1，不写 flash；但仍**勿用 LuCI 刷写页**）；④ 首次启动 NPU 固件 defer/retry 1s + JFFS2 切换，等 90–120s；⑤ 路由/NAT 实测（可选/需用户配合）会临时改 WAN=LAN4、LAN=lan1..3+WiFi 192.168.2.1/24+DHCP，管理面从 WAN 侧不可达，须**有线笔记本接 lan1** 作恢复通道；测完用 `jffs2reset -y`（清 overlay）或还原 `/etc/config` 或 `rollback→A→flash` 恢复默认 AP（overlay 持久，单纯 reboot 不会恢复默认）；不配合则只做 AP/桥接 + 计数器/CPU 证据并如实注明限制，不引用 EX530v 数字当 X3 实测；⑥ M3 失败回退：`rollback --reboot`/串口 `fhbootflag set 0` → A；或回 M2。
- [ ] 我已知晓：rootfs 为只读 squashfs + **M2 起持久 JFFS2 overlay（rootfs_data @0x3000000..0x4500000）**；首启若 fstools `jffs2_switch`/`config_generate` 异常会回退 tmpfs overlay（不持久、可远程用但重启丢配置），若同时无 192.168.1.13 网络则只能串口/编程器。**重刷 RootfsB.pad 会清空 overlay**；不要用 LuCI 固件刷写页；`rollback` 不清 overlay。
- [ ] 我已知晓：`stockB` 演练（只切 flag 到原厂 B，不改镜像）本身也有"原厂 B 起不来=需拆机"的残余风险。
- [ ] 我已知晓：为验收/回退，脚本会在 telnet 未开时自动访问原厂 web 后门 `http://192.168.1.13/telnet?enable=1&key=F01122334450` 临时开启 telnet（LAN 侧）；`preflight`/`write-test`/`stage1-flag`/`stockB`/`flash`/`rollback`/`postcheck` 均可能触发；完成后可用 `enable=0` 关闭。
- [ ] 我已知晓：Web 管理后台（LuCI）为 **HTTP 80 明文**（无 HTTPS 证书；`admin`/`change-me-wifi` 为 OpenWrt LuCI 自建口令（**与原厂 Web 口令不同**：原厂 Web 口令由 br0 MAC 派生），`root`/`f1ber@dm!n334450` 也可登录；WiFi 口令与原厂 Web 口令各自独立（本机 WiFi 口令也是 change-me-wifi，属同字符不同配置项，勿混为同一规则）；若在意安全可登录后改 WiFi/口令或停用 admin）；LuCI/uci 修改在 M2 镜像中**持久**（JFFS2 rootfs_data）；LuCI 改 root 口令只影响 root（admin 仍 change-me-wifi）。
- [x] 授权范围（历史 M2，22:16 已执行）：**☑ 直接 flash M2**（当时已回 stock A；不跑 write-test/stockB；`preflight` 因 B=旧自定义只做 16 PASS+2 预期 FAIL 参考；`flash --reboot`→`postcheck` 16/16→Web/overlay/无线验收→二次重启）。M3b 授权见上条。若任一步失败，停止并保留现场日志。
- [ ] 授权执行人/时间窗口：____________________；用户（机主）确认：____________________

- [x] **M3c 知情/授权（2026-12-31）**：**☑ 用户已授权（"可以，你去弄吧，要求极致完美，不要省时间"；WiFi 修复/原厂校准/160MHz；不切路由模式）**；`out/`=M3c（11:05 rebuild #2）；执行 `rollback→stock A→postcheck auto→flash --outdir out --port 9010 --reboot→等 ≥140–150s→postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ca` 期望 33/33（要求 wed=Y/npu_rx=N）；已知：5G 160MHz DFS CAC 60s（5G AP ~100–115s 才起，2.4G/SSH 更早）；AP 模式下行 ~465–555（典型 477–536，上限 555）（CPU 上限；不切路由故不达原厂 ~900）；上行本地 316–458/互联网 ~200（ISP）；M3c 清 overlay；回退 M3b 用 `out-m3b-20261231/`（9014）+ 先口令补新公钥 + 新 postcheck 预期 32/33；M3a 不推荐；A 槽 stock 不动；**已执行（11:07–11:19；33/33×2；`flash_exec_log.md §9`）**。
