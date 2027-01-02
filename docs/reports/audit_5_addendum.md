# audit_5 复核补遗（第二轮/终审）：F1–F7 关闭复核 + 新产物 + 最终 go/no-go

> 审核人：audit-5（独立审核员，不参与 X3 实现）。时间：2026-12-30 19:57–20:25（Asia/Shanghai）。
> 范围：`tools/x3_flash.py`（19:51 版，405 行）逐行复核、`reports/flash_plan.md`（19:49 版，95 行）、`reports/README.md`、`port_build.md`、`RE_X3.md`、`boot_format.md`、`out/`（19:55 新产物）、`out/build/`（19:54 含 wpad 重建）、`/tmp/audit4/final_check2.py`+`new.list`（audit-4 对重建产物的独立复核）、`x4-re/x3_dump/`、`/tmp/x3-ref/openwrt`（只读，核 OpenWrt 内 busybox/dropbear/fstools/mtdblock 行为）、设备只读实测。
> 约束遵守：**未写 flash、未 reboot、未改配置、未上传/下载镜像到设备、未用 REA MCP、未改任何既有文件**（仅新增本 addendum）。设备侧只读操作：`preflight`、`postcheck --mode stock/auto`、RootShell 只读查询；另对 web 后门 URL 做了一次 GET（见 §3.3，仅重新确认 telnet 开启，`telnetd` PID 5736 与 iptables 规则数未变，未写 flash）。
> 说明：`audit_5.md` 为第一轮记录（F1–F7 当时未关）；本文件为**最终状态**。`audit_4.md` 为镜像/产物审核（P1-1/P1-2/P1-3 已由实现方处理，见 §2.4）。

---

## 0. 最终结论（TL;DR）

### 0.1 F1–F7 复核结果

| 项 | 判定 | 一句话证据 |
|---|---|---|
| **F1** preflight bootflag 正则 | **已关闭** | 实跑 `preflight` → **PREFLIGHT PASS**（18 项全 PASS，`bootflag` 项 `re.search(r'kernel\s+0', bf)` 命中 `kernel    0`） |
| **F2** postcheck 改用 TCP | **已关闭** | 无 ping；`postcheck --mode stock` 实跑 exit 0（`port 80/23: OPEN` + 全量输出 + `sha256sum /dev/mtd1ro /dev/mtd2ro`）；`--mode auto` 在 stock 上实跑也 exit 0 并识别为 stock |
| **F3** 重启后 telnet 后门自动开 | **已关闭（含 1 处新发现 G1）** | `X3.__init__` 直连失败→`enable_telnet()`；**本轮实测 GET `http://192.168.1.13/telnet?enable=1&key=F01122334450` → HTTP 200、body=`Open telnet success!`**；runbook §7 已写；另：`postcheck --mode auto` 在 OpenWrt 上存在新 bug（G1） |
| **F4** overlay 判据 | **已关闭** | runbook §7 改为 `overlayfs on /`（upper=`/tmp/root/upper`、lower=`/rom`）+ `/rom` squashfs + tmpfs on `/tmp/root` + dmesg `mount_root: no usable overlay filesystem found, using tmpfs overlay` + `touch /etc/_t`；与本轮复算 fstools 2026.07.25 源码一致（`mount.c:ramoverlay`/`fopivot`、`mount_root.c:76`） |
| **F5** postcheck 首启采集项 | **已关闭（有 1 处必错命令 G1'、1 处假通过 G2）** | `postcheck --mode openwrt` 已采集 cmdline/uname/version/mtd/ip/MAC/`/proc/mounts` grep overlay/`/etc` 可写测试/`mtd1ro`/`mtd2ro`/`mtdblock1`/`mtdblock2`/`ieee80211`/`dmesg` grep；`dmesg` 在 OpenWrt 存在（busybox `CONFIG_DMESG=y`）；**但 `ip -br a` 在 OpenWrt busybox 不支持（G1'），SSH 失败时退出码仍 0（G2）** |
| **F6** 用户签字项 | **基本关闭（措辞有误 G3）** | §8 新增 6 条勾选项 + 执行人/时间/机主确认；**但第 2 条写“原厂 A 槽（KernelA/RootfsA/flagA）全程不被写坏”——flagA 恰是 stockB/flash 的改写对象，且无“仅 stockB vs flash”范围勾选**（G3，签字前必改） |
| **F7** rollback OpenWrt | **已关闭（1 处加固项 G4）** | 重写：SSH 优先（OpenWrt `wget`=uclient-fetch，`-q -O` 支持）；`cd /tmp; (wget||uclient-fetch||LD_LIBRARY_PATH=/fhrom/lib /fhrom/bin/wget)`→`sha256sum /tmp/flag-A.bin`→`dd bs=512 count=1 conv=notrunc` 写 mtdblock1/2→`sync`→`sha256sum /dev/mtd1ro /dev/mtd2ro`；**两条都命中 `28c910a5…` 才通过**（`out.count(...)>=2`，已用模拟输出验证 1 条/2 条判定）；不再用 `od`；SSH 失败→telnet（`X3()` 自动开后门）；失败 `ABORT` 不裸抛；`--reboot` 保留。**G4**：`/tmp/flag-A.bin` 未先比对 host sha 就 dd（最坏两 flag 写坏→U-Boot 回 A，非变砖，但应加 pre-verify） |

### 0.2 新发现（本轮）

| # | 级别 | 位置 | 问题 | 修复（精确） |
|---|---|---|---|---|
| **G1** | **P1（flash 前必改）** | `x3_flash.py:381-387` | `postcheck --mode auto`：**先** `wait_port([80,23], 90)` 再判 22；OpenWrt 无 80/23（rootfs 无 uhttpd/nginx/telnetd，manifest 仅 dropbear/dnsmasq/odhcpd/wpad；只有 22）→ **auto/默认 postcheck 在 OpenWrt 上空等 90s 后 exit 1**。runbook §2.1 步 8 还写“`postcheck --mode openwrt`（或 auto）” | auto 改为 `p = wait_port([22,80,23], 90)`；再 `if tcp_open(22) and not tcp_open(23): openwrt else stock`。3 行改；runbook 去掉“或 auto”或保留（修后 auto 可用） |
| **G1'** | **P1（flash 前必改）** | `x3_flash.py:368`；`flash_plan.md:39,51,81` | **OpenWrt busybox 1.38 `ip` 不支持 `-br`**：`networking/libiproute/ip_parse_common_args.c` 仅认 `oneline/family/4/6/0`（`-br` 只在注释里）；`ip -br a` → `bb_show_usage()`；OpenWrt 上 postcheck 的 `ip -br a` 只会打印 usage，**看不到 br-lan 192.168.1.13**；runbook 验收判据 `ip -br a` 见 br-lan 会落空。（stock 的旧 busybox 支持 `-br`，当前实测输出正常——所以 stock 分支不受影响） | openwrt 分支改 `ip a`（busybox 唯一匹配 `address`，已验证 `index_in_substrings`）或 `ip addr show`；可加 `|| ifconfig`（rootfs 有 `/sbin/ifconfig`→busybox）。runbook 同步：OpenWrt 用 `ip a`/`ip addr show`；stock 可 `ip -br a` |
| **G2** | **P1（flash 前必改）** | `x3_flash.py:376-379` | `postcheck --mode openwrt` 调 `ssh` 后只 `print(r.stdout/stderr)` 就 `return`，**不检查 returncode**：SSH key/authorized_keys/dropbear 异常时打印 `Permission denied` 但 **exit 0**（假通过）；`timeout=60` 超时还会裸抛 `TimeoutExpired` | `if r.returncode != 0: print('SSH FAILED rc=%d' % r.returncode); sys.exit(1)`（可先 `time.sleep(5)` 重试 1 次）；`subprocess.run` 包 `try/except TimeoutExpired` → exit 1 |
| **G3** | **P1（用户签字前必改）** | `flash_plan.md:91`（§8 第 2 条）、`:94`（第 5 条）、`:3`/`:57` | 同意书第 2 条把 `flagA` 列为“全程不被写坏”，但 `stockB`/`flash` **会写 mtdblock1（flagA=B 提交点）**，`rollback` 再写回 A；第 5 条只写“同意按 …stockB→rollback→flash…”顺序，没有“仅 stockB 演练 vs flash”范围勾选；另 `preflight`/`stage1-flag` 等也会经 `X3()` 自动开后门，未告知 | 第 2 条改为：“脚本不写 KernelA/RootfsA（mtd3/mtd6，每步校验 sha）；**flagA/flagB 是槽位标志，stockB/flash 会改写为 B（flagA=提交点），rollback 写回 A**；两 flag 都无效时 U-Boot 回 A（boot_format:12），flag 写坏不等于变砖”；第 5 条加 `授权范围：□ 仅 stockB 演练（做完即 rollback 回 A） □ stockB+flash`；§5/首行把“A 槽不动”改为“A 槽镜像不写”并注明脚本会自动开 telnet 后门 |
| **G4** | P2（加固） | `x3_flash.py:306-311` | `rollback` 在 dd **之前**不校验 `/tmp/flag-A.bin` 的内容（只打印 `sha256sum /tmp/flag-A.bin`）；若下载到 HTML 错误页/截断文件，会先把两 flag 写成垃圾再在末尾 sha 检查报 ABORT。**后果非变砖**：两 flag CRC 无效 → U-Boot 清零→bootflag=0→回 A（`boot_format.md:12`/audit_1 M6），但 flag 分区被污染、需重刷/重 rollback | 二阶段或内联门禁：期望 `flag-A.bin` sha=`250e4347b5fa7a7bc13aee74303f2a05e41f185598d8a4c1a8bd70c712e9a8ba`（或 `host_sha(outdir/flag-A.bin)`）；远程 `got=$(sha256sum /tmp/flag-A.bin | cut -d' ' -f1); [ "$got" = "<sha>" ] || { echo FLAG_SHA_MISMATCH; exit 3; }` 通过后才允许 dd；或先跑“下载+sha”一步、Python 比对后再跑“dd+sha”一步 |
| **G6** | P2（健壮性/知情） | `x3_flash.py:45-54, 380-395`；`flash_plan.md:70` | ① `enable_telnet()` 不检查 body（HTTP 200 但 body=`Mac address error!`/`Open telnet fail!` 时仍返回 True，只 sleep）；② `postcheck` stock 分支 `x = X3()` 未包 try/except：后门不可用（如 B 起来但 Web 不通）时裸 traceback；③ runbook 只说 postcheck/rollback 会开后门，实际 `preflight`/`stage1-flag`/`stockB`/`flash`/`write-test` 的 `X3()` 在 telnet 关闭时都会自动 GET 后门（即“只读”的 preflight 也可能启动 telnetd + 加 iptables 规则） | ① 检查 `b'Open telnet success' in body`，否则打印 body 前 120 字；② `try: x = X3() except Exception as e: print('无法 telnet 连接（后门未生效/设备未起）：...'); sys.exit(1)`；③ runbook 写明“任何 X3 命令（含 preflight）在 telnet 关闭时都会自动开后门；如需关闭可 GET `/telnet?enable=0&key=…`” |
| **G5** | P3（文档债务） | 见 §6 | `README:20` 指 `RE_X3.md §12` 但 RE_X3 无 §12 且 §11 仍写“待第二轮审核”；`boot_format.md:156/165` 仍写“B 槽 telnet 后门未知，需验证”（本轮静态证据已强）；`flash_plan` 若干过时/矛盾（§2.1 步 8 “ping 通/或 auto”、§4 line51 `ip -br a`、§7 line70 后门范围、line86 “已知小项”已实现、§7 步4 未写 stock B bootflag 期望、未写 stage1 后 preflight 预期 FAIL flagB、未写 stockB+rollback 后重跑 preflight 再 flash）；`port_build §4` “构建状态见 /tmp/x3_build.log”“WiFi 先看 probe”未更新 wpad；`x3_flash.py` docstring 仍漏 write-test/stockB | 见 §6 清单 |

> **没有任何 F1–F7 回退；无新的写入路径风险。** G1/G1'/G2 都在 `postcheck`（首启验收/自动识别），不影响 stockB 演练（stock 分支实测正常），但**影响 flash 首启验收门禁**，故列为 flash 前必改。

### 0.3 最终 go/no-go

- **stockB 演练：GO**（技术门禁全部闭合；F1–F7 已关闭/基本关闭；仅需先改 **G3** 两处同意书措辞——纯文本、2 分钟，且这是“用户知情准确”的前提；G1/G1'/G2 只影响 OpenWrt 首启/auto，不影响 stock 路径，stock 上 `postcheck --mode stock/auto` 已实测通过）。
- **flash（覆盖 B 槽）：当前 NO-GO → 完成 G1、G1'、G2（均在 `postcheck`，合计约 10 行）+ G3（§8 两行）后 GO**。理由：**写入路径/镜像/回退本身 PASS**（见 §2），但当前首启验收门禁有 3 个已验证缺陷：默认/auto `postcheck` 在 OpenWrt 必 90s 失败（G1）、`ip -br a` 在 OpenWrt 上必报错导致 br-lan 看不到（G1'）、SSH 失败仍 exit 0（G2）。带着这三个缺陷执行 flash，等于首启验收判据与脚本不一致，无法作为“通过/失败”的可靠门禁。**若用户仅授权 stockB 演练：立即 GO（改 G3 后）。**
- G4（rollback 预校验）与 G6（后门响应检查/异常提示/知情）建议同批修；G5 文档债务可与上机并行补。
- 说明：G1/G1'/G2/G3 是**本轮新引入**（19:51 改动）的问题，不是 F1–F7 复发；F1–F7 原文要求的“stockB 可执行/回退可用/首启验收项”在 stock 与写入路径上均成立。

---

## 1. F1–F7 逐条复核（证据与细节）

### F1 ✓
- 代码：`x3_flash.py:156-157`：`bf = x.run('cat ... | tr "\\n" " "')`；`chk('bootflag proc = kernel 0', bool(re.search(r'kernel\s+0', bf)), ...)`。
- 实跑（19:58）：`PREFLIGHT PASS`，18 PASS 全绿（输出见 §3.1）；`bootflag` 项命中 `kernel    0 rootfs    0 app       0`。
- 残余：只查 `kernel\s+0`，未查 `rootfs\s+0`/`app\s+0`（原脚本也只查 kernel；不阻塞；可顺手加）。注：`\s` 会跨换行，但 `bf` 已把 `\n` 换空格，无影响。

### F2 ✓
- 代码：`tcp_open()`（38-43）；`postcheck`（354-395）无 ping；`wait_port([22],90)`（openwrt）/`wait_port([80,23],90)`（stock/auto）。
- 实跑（20:10/20:15）：`postcheck --mode stock` → `port 80/23: OPEN`，输出 cmdline/version/bootflag/mtd/ip/`sha256sum /dev/mtd1ro /dev/mtd2ro`（28c9…/28c9…），exit 0；`postcheck --mode auto` → `auto-detect: stock (telnet backdoor)`，exit 0。本机 ping 无权限（`ping_group_range=1 0`）已不再影响。
- 残余：见 G1（auto 在 OpenWrt 上顺序错）、G2（openwrt rc 未判）、G6（stock 分支 X3() 异常未捕获）。

### F3 ✓（+ G1/G6）
- 代码：`enable_telnet()`（45-54）：`urllib.request.urlopen('http://192.168.1.13/telnet?enable=1&key=F01122334450', timeout=6).read()` + `sleep(2.5)`；`X3.__init__(tries=5)`：i=0 直连 RootShell，失败才（i>0）`enable_telnet()` 后重连，间隔 2s。
- **本轮实测**（20:18）：调 `enable_telnet()` → 无异常（HTTP 200）；随后直接再 GET 读 body：`HTTP 200 text/html;charset=UTF-8`，`body=<center><font>Open telnet success! </font></center>`；`telnetd` PID 仍 5736（已开时 CGI 不重启），`iptables -S CHAIN_SERVICE` 仍只有 1 条 `-i br0 --dport 23 ACCEPT`（无重复）；RootShell 重连成功，`/proc/cmdline`、mtd1ro/2ro 正常 → **URL/key 正确、后门可用**。
- 历史闭环：`telnetd`（pid 5736）本身即由该后门在“telnet 关闭”状态下拉起（`/fhdata/factorymodeflag` 不存在；`ps` 中为 `-L 23 -P /var/tel_passwd`，非 `fhdata_init.sh` 的 `-W 23 -D` 形态）→ “closed→open”转换有历史实证；本轮未关闭 telnet 故未重复该转换。
- **更正实现方说法**：设备 `uptime=13564s`（约 16:00 起）→ **会话期间未重启**；19:40（audit_5 第一轮）与 20:15 的 `telnetd` 均为 pid 5736 → **上一轮 `postcheck --mode stock` 并未触发后门**（telnet 一直开着）；`enable_telnet()` 的脚本路径由本轮首次实测（URL/body/重连通过）。
- runbook：§7 第 1 条已写“重启后 telnet 默认关闭、先 GET 后门 URL”；`postcheck`/`rollback` 自动做；`stage1-flag`/`flash`/`stockB` 文案指向 `postcheck --mode stock/openwrt`。残余：runbook 未提 `preflight` 等也会自动开后门（G6③）。
- stock B 上后门静态证据（未实测）：B 有 `/www/telnet`（同字符串/同命令：`fh_sys_mgr_get_brmac`、`iptables -I CHAIN_SERVICE -i br0 -p tcp --dport 23 -j ACCEPT`、`/fhrom/bin/telnetd -L 23 -P /var/tel_passwd`）；`/fhrom/bin/telnetd` 与 A **sha 相同**（`95092644…`）；`/etc/passwd.conf` 与 A 逐字节相同；`serviceMgr` 同含 `/var/tel_passwd`/`/var/telsu`/`f1ber@dm!n`；`brmac`（f0:11:22:33:44:50）来自共享 `/fhdata/factory_conf` → key/口令应相同；`/fhconf`（mtd11）共享 → B 用同一 LAN/Web 配置。**但 B 的 `serviceMgr`/`busybox`/`www/telnet` 与 A 非同一二进制**，仍需 stockB 演练实测。

### F4 ✓
- runbook §7 line 81：`overlayfs` 挂 `/`（upper=`/tmp/root/upper`、lower=`/rom`）、`/rom`=squashfs、tmpfs on `/tmp/root`；不是 `/overlay`；dmesg `mount_root: no usable overlay filesystem found, using tmpfs overlay`；`touch /etc/_t` 可写；TCP 22；`ip -br a`（→ 需按 G1' 改为 `ip a`）。
- 独立复算：`fstools-2026.07.25`：`mount_root.c:76` 的 `ULOG_WARN` 在 `ramoverlay()` 前（ulog 默认 `/dev/kmsg`，ident=mount_root → 进 dmesg）；`mount.c:164-172` `ramoverlay()`=`mkdir /tmp/root; mount tmpfs /tmp/root; fopivot("/tmp/root","/rom")`；`fopivot` upperdir=`/tmp/root/upper`、lowerdir=`/`、`pivot("/mnt","/rom")` → `/`=overlay、`/rom`=squashfs、tmpfs 在 `/tmp/root`（与 `/tmp`）；`/overlay` 非挂载点。runbook 表述与之一致（“lower=`/rom`”略口语：`/proc/mounts` 显示 `lowerdir=/`，`/rom` 是 pivot 后的旧根；不阻塞，可在验收时以 `mount` 实际输出为准）。

### F5 ✓（+ G1'/G2）
- `postcheck --mode openwrt` 命令（368-375）已含：cmdline、uname、/proc/version、/proc/mtd、`ip -br a`（→ G1'）、`/sys/class/net/*/address`、`cat /proc/mounts | grep -E "overlay|/rom|/tmp/root|squashfs"`、`touch /etc/_wtest && rm && echo etc_writable`、`ls -l /dev/mtd1ro /dev/mtd2ro /dev/mtdblock1 /dev/mtdblock2`、`sha256sum /dev/mtd1ro /dev/mtd2ro`、`ls /sys/class/ieee80211`、`dmesg | grep -iE "mount_root|overlay|squashfs|mt7530|eth|pcie|mt7915|nand|mtd" | tail -40`。
- 工具可用性核对（OpenWrt rootfs/busybox 1.38）：`dmesg`=/bin/dmesg✓；`sha256sum`✓；`grep -E`✓（`CONFIG_GREP/EGREP`，`grep.c` 有 `E` 选项）；`tail`✓；`touch/rm`✓；`ifconfig`✓；`ip a`/`ip addr show`✓（`do_ipaddr` 支持 show/list，缺省 list；`a` 唯一前缀匹配 `address`）；**`ip -br a` ✗**（`ip_parse_common_args` 无 `br`）。
- `dmesg` 行断言：runbook/本节要求“应见 `mount_root: no usable overlay filesystem found, using tmpfs overlay`”；`postcheck` 只是 dump（grep `mount_root|overlay`），人工判读；可接受。
- 未做硬断言：`cmdline root=/dev/mtdblock9/bootflag=1`、br-lan 192.168.1.13、`mtd1ro=40e51ca7…` 均为打印后人工判读（runbook 已列判据；audit-3 C13 的“只打印不断言”仍属设计选择，非阻塞；建议 G1'/G2 一起加 2–3 条断言更稳）。

### F6 基本关闭（G3 必改）
- §8（89-95）：6 条勾选（无串口/无自动回退/拆机 TTL 或编程器；A 槽镜像/备份；tmpfs overlay/首启无网络；stockB 残余风险；执行顺序；授权人/时间/机主确认）。
- **G3**：第 2 条 `原厂 A 槽（KernelA/RootfsA/flagA）全程不被写坏` 与实现矛盾（`stockB`/`flash` 写 mtdblock1=flagA→B；`rollback` 写 mtdblock1/2→A）；`preflight` 的“A 槽未变”只校验 mtd3ro/mtd6ro，不含 flagA。第 5 条无范围勾选（仅 stockB 还是含 flash）——若用户只授权 stockB，现同意书要求同意含 flash 的顺序，与 §7“仅授权到原厂 B 槽演练则做完 stockB 后立即 rollback”不一致。签字前必须改（措辞见 §5）。

### F7 已关闭（+ G4）
- 代码（284-325）：`run_cmd` 先 `ssh_run(cmd,60)`（rc==0 才用），异常/非 0 → telnet（`X3()` 自动开后门）；telnet 也失败 → `(None,'ERR ...')`。命令串已展开核对（无 `od`/无 `printf`；`wget`→`uclient-fetch`→`LD_LIBRARY_PATH=/fhrom/lib /fhrom/bin/wget`；`sha256sum /tmp/flag-A.bin`；两处 `dd if=/tmp/flag-A.bin bs=512 count=1 conv=notrunc` + `sync`；`sha256sum /dev/mtd1ro /dev/mtd2ro`）。
- 判定：`via is None or out.count(SHA_A_FLAG_FULL) < 2` → 模拟：两条命中→pass；只一条→abort（已验证）。`/tmp/flag-A.bin` 自身 sha=250e4347…（≠28c9），不会污染计数（flag-A.bin=512B 全 sector）。
- 工具链核对：OpenWrt `/usr/bin/wget -> /bin/uclient-fetch`，`-O <file>`/`-q` 支持（`strings` 实测）；`/dev/mtd1ro/2ro`（mtdchar，`master` 6.18 `mtdcore.c:831` 自动建 `mtd%dro`；`mtdchar.o` 在 `mtd-y`）、`/dev/mtdblock1/2`（MTD_BLOCK=y、devtmpfs）应存在（未实测）；mtdblock 512B 写走 RMW（先读 128K、改 512B、擦写）→ 整分区 A16+FF… = 28c910a5 ✓；先 flagA 后 flagB → 断电 fail-safe 到 A ✓。
- 原厂（stock A/B）路径：`LD_LIBRARY_PATH` 实测为空 → `wget`（/fhrom/bin/wget）直接跑会报 `libssl.so.1.0.0` 缺失；**第三 fallback 带 `LD_LIBRARY_PATH=/fhrom/lib` 正确**；stock B 有 `/fhrom/bin/wget` + `/fhrom/lib/{libssl,libcrypto,libcurl}` → 可用；`od` 不在 OpenWrt、stock/B 有 `od`/`hexdump`，脚本已不用 `od` ✓。
- 失败语义：SSH 失败+OpenWrt 无 telnet → `X3()` 重试 5 次（每次 enable GET 失败+2s）约 ~25s → 返回 None → `ABORT: rollback verification failed`（无 traceback）；若 wget/dd 失败 → 旧 sha 仍 40e51c… → count<2 → ABORT（flag 未变或仅部分变，仍可回 A）。**G4**：下载内容未在 dd 前校验（上述）；**G7（低）**：`rollback --reboot` 在 `used==ssh` 分支用 `ssh_run('sync; reboot',10)`，若重启导致 ssh 挂起会在 10s 后被 `TimeoutExpired` 捕获（已 `try/except`）✓；telnet 分支同理 `try/except` ✓。

---

## 2. 新产物复核（19:54–19:55 重建，含 wpad）

### 2.1 文件与 sha（主机实测）
| 文件 | 大小 | sha256 | 与 SHA256SUMS/工具 |
|---|---|---|---|
| `out/KernelB.bin` | 3,797,684 | `97c89e5195b035fecd0a24bc8c9edbbce639d1b93a2ae79d25c273e037da90bf` | ✓ |
| `out/KernelB.pad` | 5,242,880 (0x500000) | `8a5cb50205dfd87a599e47dfcd12883dcec3f047bf8109fae0eeeb29a0dee4f7` | ✓（tail 0x39f2b4 起全 FF ✓） |
| `out/RootfsB.bin` | 4,590,154 (0x460a4a) | `96203021ab24f4c81a17fc17c8f9adc1e97ddaa0fd866760a0d3973d216ff9a0` | ✓ |
| `out/RootfsB.pad` | 29,360,128 (0x1c00000) | `5924440d41dab3b557495c78cf8c89ee262dbae3a8852ac6506572e4d8c39cee` | ✓（tail 0x460a4a 起全 FF ✓） |
| `out/flag-A.bin` / `flag-B.bin` | 512 / 512 | `250e4347…` / `c5f38437…` | ✓（未变；整分区 sha 28c910a5/40e51ca7 ✓） |
| `out/SHA256SUMS.txt` | 466 | `af99d30b…` | `sha256sum -c` 6/6 OK；**不含** test.txt/ffblock/zeroblock ✓ |
| `out/build/root.squashfs` | 4,589,270 | `daf2f3ad81bfd58b259268a0f786aed2b8753eda7701dfb4505e77711e1eb2b9` | == RootfsB.bin 的 squashfs 段（`r[0xcc:0xcc+0x4606d6]`，逐字节 ✓）；== 构建树 `KDIR/root.squashfs` ✓ |
| `out/build/Image` | 12,634,080 | `a7814940b247726e2441a00dbb8b208e39cc57187df67fb93a23618a00c2c212` | == `KDIR/Image` ✓；与 19:35 版同 sha（**未变**）✓ |
| `out/build/en7523-sr3101fa.dtb` | 7,576 | `8bf2d220e50d7a544e3ac908cf17d62fd262691e5d2a66aa63933a86bb19002f` | 未变 ✓ |
| `out/build/openwrt-...manifest` | 3,450 | — | 含 `wpad-basic-mbedtls 2026.08.07~831364bf-r3`、`hostapd-common`、`iw`、`wifi-scripts` ✓ |
| `out/build/openwrt.config` | 150,017 | — | `CONFIG_PACKAGE_wpad-basic-mbedtls=y` ✓ |
| `out/build/openwrt-sha256sums.txt` | 698 | — | 7 行（含 sysupgrade/initramfs/manifest） |

- `out/` 文件 mtime 19:55；`out/build/*` 19:54；`/tmp/x3_build3.log` 末尾 `BUILD3_RC=0`（19:54:16）✓。
- 与第一轮（19:35 版）对比：`KernelB.pad` `3b8ee0e3…`→`8a5cb502…`、`KernelB.bin` `ac28bddf…`→`97c89e51…`（尺寸不变 3,797,684）；**已核实原因**：`Image`（a7814940…）、dtb（8bf2d220…）、FIT 内 `kernel@1` lzma、FIT `/timestamp`（`0x649dd2a4`，stock 2023-06-30 值）均未变；变化的是 **HDR2 的 `rootfs_len`（0x402386→0x4606d6）及 HDR2 CRC**（`hdr2_rlen` 记录 rootfs 长度，随 wpad 增大），故 KernelB 两个文件 sha 变而解压 Image 不变。`RootfsB.pad` `a4ab6f2a…`→`5924440d…`（rootfs 4,203,398→4,589,270，+wpad）；`flag-*` 未变。不影响任何校验：verify_out 用当前 `out/build/Image` 比对解压结果 PASS、fdt@1==dtb PASS；HDR2/FIT 自检 PASS；audit-4 的 `final_check2.py` 也 PASS（见 2.3）。

### 2.2 结构（`x3_verify_out.py --outdir out --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb`）→ **RESULT: PASS**
```
B tclinux_info five: ['0x39f1b4', '0x1f04', '0x39cf3b', '0xcc', '0x4606d6']
KernelB: HDR2 total=0x39f2b4 crc=0x213d7d9 fit_total=0x39f1b4 koff=0x1f04 klen=0x39cf3b image=12634080
RootfsB: total=0x460a4a off_strings=0x460848 data_off=0xcc data_len=0x4606d6 bytes_used=4589270
```
- 与实现方给值一致：KernelB.pad `8a5cb502…`、RootfsB.pad `5924440d…`、rootfs 4,589,270 `daf2f3ad…`、tclinux_info `[0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4606d6]`；`Image`/`dtb` 未变 ✓。
- squashfs：magic `hsqs`、block `0x40000`、compression `4`(xz)、bytes_used=4,589,270=data_len ✓；`check_local_images` 新断言（bytes_used/block/compression、Image≥4MB、load/entry=0x80088000）在 preflight 中实际执行并通过（`local images OK: {'kern_fit': 3797428, 'kern_len': 3788603, 'rootfs_len': 4589270, 'rootfs_total': 4590154}`）。
- 容量/尾部：RootfsB total 0x460a4a ≪ mtd10 0x1c00000 / mtd9 0x1bfff34；KernelB total 0x39f2b4 ≪ 0x4E0000；**write-test 使用的尾部块 39（0x4E0000）/223（0x1BE0000）仍未被镜像占用** ✓；strings 绝对地址 0x2900000+0x460848=0x2d60848，在 mtd10 与 mtd9 内 ✓（audit-4 addendum 亦核对：`0x460896 <= 0x1bfff34`）。
- wpad 在 rootfs 中：`out/build/root.squashfs`==RootfsB squashfs；构建 staging `root-airoha` 有 `usr/sbin/wpad`（971,039B）、`hostapd`/`wpa_supplicant`→wpad 软链、`etc/init.d/wpad`、`S19wpad`；**audit-4 对重建 out/ 的独立解包清单 `/tmp/audit4/new.list`（766 项，19:59）含 `./usr/sbin/wpad`、`./usr/sbin/hostapd`、`./etc/init.d/wpad`、`./lib/apk/packages/wpad-basic-mbedtls.list`** ✓。首次启动 `wpad` 会随 S19 起（无 `/etc/config/wireless`：AP 仍需 `wifi config`/uci 配置，M1 不预置 SSID——runbook 宜注明，见 G5）。
- 构建树核对：`out/build/root.squashfs` == `KDIR/root.squashfs`（4,589,270，daf2f3ad…）；`out/build/Image` == `KDIR/Image`（a781…）；`arch/arm/boot/Image` 仍是 initramfs 变体（port_build 已警告不要用）✓。

### 2.3 audit-4 重建复核（独立验证器）
- 运行 `/tmp/audit4/final_check2.py`（audit-4 自写、不 import 实现方工具）：**RESULT: PASS (91 PASS / 0 FAIL)**；含：新 rootfs 0x4606d6、U-Boot 读窗口、tclinux_info、`build/kernel.bin` lzma→`out/build/Image`、fdt→dtb、`sysupgrade.bin` 内嵌 rootfs == 新 `root.squashfs`、A 五元组仍 stock 等。
- 说明：audit-4 P1-1（port_build Image 路径）已在 `port_build.md §3` 改正；P1-2（wpad）已加；P1-3（squashfs 断言）已加在 `check_local_images`（`x3_verify_out` 仍只查 bytes_used，preflight 已覆盖 comp/block）。audit-4 的重建复核文件在 `/tmp/audit4/`（未落盘 `reports/`，仅 2.4 备注；建议留档，P3）。

### 2.4 新产物与 preflight/SHA 一致性
- `preflight`：`local images OK` 的 sha `8a5cb502…`/`5924440d…` 与 `SHA256SUMS.txt`、`sha256sum out/*`、`out/build` 全部一致；`sha256sum -c SHA256SUMS.txt` 6/6 OK。
- HTTP 服务（pid 2326339，`python3 -m http.server 9010 --bind 0.0.0.0 --directory .../x3-owrt/out`）：`Content-Length`：KernelB.pad 5,242,880、RootfsB.pad 29,360,128、flag-A.bin 512（均 200）→ 服务的是**新**文件（路径实时读取）✓。

---

## 3. 干跑/只读实测记录（20:0x–20:20）

### 3.1 `preflight`（只读）→ **PREFLIGHT PASS**，18 项
```
local images OK: {'kern_fit': 3797428, 'kern_len': 3788603, 'rootfs_len': 4589270, 'rootfs_total': 4590154}
  KernelB.pad sha256 8a5cb50205dfd87a599e47dfcd12883dcec3f047bf8109fae0eeeb29a0dee4f7
  RootfsB.pad sha256 5924440d41dab3b557495c78cf8c89ee262dbae3a8852ac6506572e4d8c39cee
PASS stock A slot (root=/dev/mtdblock5, bootflag=0)
PASS mtd has KernelB / RootfsB / RootfsB_Data / flagA / flagB
PASS mtdblock + mtdXro devices
PASS flagA/flagB full == stock A (28c910a5…)   PASS KernelA/RootfsA == stock (e4df7f7d…/f9891045…)
PASS KernelB/RootfsB == stock B (c3aa8d8f…/4709c3f2…)   PASS bootflag proc = kernel 0  (kernel    0 rootfs    0 app       0)
PASS MemFree >= 150 MB (MemFree: 226824)   PASS X3 can reach host 192.168.1.15   PASS http download from host :9010 works
PREFLIGHT PASS (EXIT=0)
```
- 注：本次 preflight 未触发后门（telnet 已开，`X3()` i=0 直连成功）。

### 3.2 `postcheck`（只读）
- `--mode stock`（20:10）：`port 80/23: OPEN` → 输出 cmdline（root=/dev/mtdblock5、bootflag=0）、`/proc/version`（4.4.115 … Tue Apr 30 18:20:41 CST 2024）、bootflag（`kernel 0/rootfs 0/app 0`）、`/proc/mtd`（15 行，stock）、`ip -br a`（stock busybox 支持，显示 `br0 UP 192.168.0.13/24 192.168.1.13/24` 等）、`sha256sum /dev/mtd1ro /dev/mtd2ro`（28c9…/28c9…）；**EXIT=0** ✓。
- `--mode auto`（20:15）：`port 80/23: OPEN` → `auto-detect: stock (telnet backdoor)` → 输出同上；**EXIT=0** ✓（stock 上 auto 正常）。
- `--mode openwrt` 未在 stock 上跑（会等 90s 后 exit 1，属预期）；其代码问题见 G1'/G2。
- 未触发后门：`wait_port` 见 23 已开 → 不调 `enable_telnet()`。

### 3.3 后门 URL 实测（20:18）
- `enable_telnet()` → 无异常（HTTP 200）；直接 GET `http://192.168.1.13/telnet?enable=1&key=F01122334450` → `HTTP 200 text/html;charset=UTF-8`，body `<center><font>Open telnet success! </font></center>`。
- 前后 `telnetd` PID 均 5736；`iptables -S CHAIN_SERVICE` 均只有 1 条 `-A CHAIN_SERVICE -i br0 -p tcp -m tcp --dport 23 -j ACCEPT`；RootShell 重连成功。→ 无副作用（仅再次确认已开状态）。
- 历史：`telnetd` 即由该后门启动（`/fhdata/factorymodeflag` 不存在）；`uptime` 13564s → 会话期间无重启 → 上轮 `postcheck --mode stock` 未触发后门（更正实现方口径；本轮已实测 URL/响应/重连）。

### 3.4 设备最终状态（20:20，只读）
- `root=/dev/mtdblock5`、`bootflag=0`；`/proc/driver/fhdrv_kdrv/bootflag` = `kernel    0 / rootfs    0 / app       0`。
- `sha256sum /dev/mtd1ro /dev/mtd2ro /dev/mtd3ro /dev/mtd6ro /dev/mtd7ro /dev/mtd10ro` = `28c910a5…`、`28c910a5…`、`e4df7f7d…`、`f9891045…`、`c3aa8d8f…`、`4709c3f2…` → **原厂 A、flag 双 A、A/B 槽均 stock**（与本轮开始时一致；未写设备）。
- 工具/环境：主机无 `http_proxy`（`urllib.request.getproxies()={}`）；`/tmp/x3_ssh_key` 公钥 == rootfs `etc/dropbear/authorized_keys`（105B）；rootfs `etc/shadow` 初始 `root::`（由 99_x3_setup 设置 `$1$x3salt$…`，实测= `f1ber@dm!n334450` ✓）；`/etc/init.d/wpad`+`S19wpad` 已入 rootfs；rootfs 无 `/etc/config/wireless`（AP 未预置）。

---

## 4. runbook/门禁/回退/stockB/用户同意 闭合核对

| 项 | 状态 | 说明 |
|---|---|---|
| F4 overlay 判据 | ✅ | 见 §1 F4；runbook §7 line 81 正确（`lower=/rom` 措辞小瑕） |
| F3 重启后 telnet | ✅ | runbook line 70 写“postcheck/rollback 自动 GET”；`preflight` 等也会（G6③ 补文档）；手工 URL 已给 |
| stockB 保护（B 必须 stock、A 必须 stock、flagB→flagA 读回） | ✅ | `x3_flash.py:327-352` 未变；B 非 stock 拒绝；A 槽/flag 写后读回；回 A 用 `rollback` |
| stockB 后回 A 闭环 | ✅（建议加 2 步） | `rollback`（telnet 自动开后门）→ 两条 sha=28c9 → `--reboot`；`postcheck --mode stock`（自动开后门）显示 `root=mtdblock5` 且**打印 mtd1ro/2ro 两条 sha** ✓；建议：① 回 A 后**重跑 `preflight` 全 PASS**（同时证明 flagA/flagB=A、A/B 槽 stock）再 flash；② §7 步 4 补 stock B 的 `bootflag` 期望 `kernel    1 / rootfs    1 / app       0`（注意多空格，不要用 `'kernel 1'` 精确子串）与“B 起来但 Web/后门不通→同串口/编程器”残余风险 |
| stockB 前 stage1 后 preflight 行为 | ⚠ 文档 | stage1 后状态 flagA=A/flagB=B → `preflight` 的 `flagB full == stock A` **预期 FAIL**；可直接进入 stockB/flash（不依赖 flagB=A），或 `rollback` 恢复双 A；runbook 未说明，易误判 → 建议加注 |
| 用户同意（§8） | ⚠ **G3 必改** | 见 §1 F6；加范围勾选；改 flagA 措辞；可加“自动开 telnet 后门”告知 |
| 首启验收判据 | ⚠ **G1'** | `ip -br a` 在 OpenWrt 必报错；改 `ip a`/`ip addr show`；其余（overlay/tmpfs/dmesg//etc 可写/mtd1ro=40e51ca7/TCP22/SSH）与 postcheck 输出一致 |
| 首启失败判定/“无网络即无法回退” | ✅ | §5+§7+§8 第 1/3 条已明确“首启 ramoverlay/config_generate 异常→无 192.168.1.13→无远程回退→串口/编程器”；`postcheck --mode openwrt` 的 `wait_port([22],90)` 失败即 exit 1（可判定） |
| 回退（OpenWrt） | ✅（+G4） | 512B 全 sector、双 sha、无 od、SSH→telnet 自动、失败 ABORT；`--reboot`；HTTP 依赖（:9010）需在 runbook 注明“若 HTTP 不通先起服务/或手工写 flag” |
| 回退（stock B） | ✅ 静态 | telnet 自动开后门；`/fhrom/bin/wget`+`/fhrom/lib`（B 有）；512B dd；双 sha；失败 ABORT；`od`/`wget` 依赖已核 |
| 回退（stock A，双 A 状态） | ✅ | 写 A 幂等；`wget` fallback 第三项 ✓；读回双 A ✓ |
| 失败处理表 §4 | ✅（小修） | line 51 `ip -br a`→`ip a`（OpenWrt）；可补“rollback 需 :9010/SSH 或后门可用” |
| `/tmp` 丢失、mtd11 过期、尾部 16MB、A 槽保护 | ✅ | 未变；`preflight`/`flash` 每步 mtd3ro/mtd6ro |
| 顺序 preflight→write-test→stage1-flag→stockB→rollback→flash→postcheck | ✅ | 与 §7 一致；加“回 A 后重跑 preflight” |
| WiFi/wpad | ⚠ 文档 | 新 rootfs 已含 `wpad-basic-mbedtls`（AP 可配）；runbook/port_build 仍写“先看 probe”且未提“AP 未预置、需 `wifi config`/uci”；`postcheck` 仅 `ls /sys/class/ieee80211` |

---

## 5. 用户同意门禁修正措辞（G3；替换 `flash_plan.md §8` 第 2/5 条）

- 第 2 条改为：
  > ☐ 我已知晓：脚本**不写**原厂 A 槽镜像 KernelA/RootfsA（mtd3/mtd6，每步校验 sha=`e4df7f7d…`/`f9891045…`）；**`flagA`/`flagB` 是槽位选择标志，`stockB`/`flash` 会在镜像写完后按顺序把它改写为 B（`flagA` 为提交点），`rollback` 会把两者写回 A**。两 flag 都无效时 U-Boot 会清零并回 A 槽（`boot_format.md` 槽位行），因此 flag 写坏不等于变砖，但设备会需要重新 rollback/刷写。B 槽原厂镜像有 `x4-re/x3_dump/mtd7.bin`/`mtd10.bin` 备份。
- 第 5 条改为：
  > ☐ 授权范围：**□ 仅 stockB 原厂 B 槽演练**（做完验证后立即 `rollback` 回 A 并 `postcheck` 确认，不执行 `flash`） / **□ stockB + flash**（覆盖 B 槽刷 OpenWrt M1）。同意按 `preflight → write-test → stage1-flag → [stockB → rollback → postcheck → 重跑 preflight] → flash → postcheck` 顺序执行；若任一步失败，停止并保留现场日志。
- 另加一条（知情）：
  > ☐ 我已知晓：为验收/回退，脚本会在 telnet 未开时自动访问原厂 web 后门 `http://192.168.1.13/telnet?enable=1&key=F01122334450` 临时开启 telnet（LAN 侧）；`preflight`/`stage1-flag`/`stockB`/`flash`/`rollback`/`postcheck` 均可能触发；完成后可用 `enable=0` 关闭。
- 首行/§5 的“A 槽原厂不动”建议统一改为“**A 槽镜像（KernelA/RootfsA）不写**；flagA 仅作提交点改写”。

---

## 6. 文档债务/矛盾清单（G5，P3；不阻塞）

| # | 位置 | 现状 | 建议 |
|---|---|---|---|
| D1 | `reports/README.md:20` | “audit_5…已全部修复；见 `RE_X3.md` §12”——**RE_X3.md 无 §12**（只有 §0–§11） | 在 RE_X3 增 §12（或改引用到 `audit_5_addendum.md`） |
| D2 | `RE_X3.md` §11 | 仍写“仍待：…第二轮（镜像/刷写专项）独立审核 + 用户书面确认”；无 audit_4/audit_5/new 产物/wpad/F1–F7 | 增 §12：audit_4（镜像 PASS/P1 已处理）、audit_5+addendum（F1–F7、G1–G6）、新 sha、wpad 重建、当前门禁状态 |
| D3 | `boot_format.md:156/165` | B 槽 telnet 后门“未知，需验证” | 更新：B 的 `www/telnet` 同命令、`telnetd` 同 sha、`passwd.conf` 同哈希、`serviceMgr` 同 `f1ber@dm!n`/`tel_passwd`/`telsu`、`brmac` 共享 → 静态高置信；待 stockB 实测 |
| D4 | `flash_plan.md:39` | “`postcheck --mode openwrt`（或 auto）：ping 通、SSH 可登录…” | 改为“TCP 22 可连、SSH 可登录”；G1 修复后可保留“或 auto”，否则去掉“或 auto” |
| D5 | `flash_plan.md:51`、`:81` | `ip -br a` | OpenWrt 改 `ip a`/`ip addr show`（busybox 不支持 `-br`）；stock 可保留 `ip -br a` |
| D6 | `flash_plan.md:70` | 只说 postcheck/rollback 会自动开后门 | 改为“任何 `x3_flash.py` 命令（含 preflight）在 telnet 关闭时都会自动 GET 后门” |
| D7 | `flash_plan.md:75` | stock B 验收只写 `bootflag=1` | 补：`/proc/driver/fhdrv_kdrv/bootflag` 期望 `kernel    1 / rootfs    1 / app       0`（多空格；用 `tr -s ' '` 或 `grep -E 'kernel +1'`，别用 `'kernel 1'` 精确子串——同 F1 坑）；补“B 起来但 Web/后门不通→同串口/编程器” |
| D8 | `flash_plan.md:86` | “已知小项：可再加 Image≥4MB、squashfs 压缩/block/bytes_used 断言” | 已实现（`check_local_images:105,113-116`）；删/改为“已加” |
| D9 | `flash_plan.md:4`、`:20`、`:21`、`:42` | 工具列表漏 `write-test`/`stockB`；“~35MB”（实际 ~10MB：5MB+4.59MB）；自检清单未提 comp/block/bytes_used；§3 rollback 写序与脚本略有差异（脚本先写两块再验两条 sha） | 同步文字；`/tmp` 可写“~10MB（留余量按 35MB 检查）” |
| D10 | `flash_plan.md` 缺 | ① stage1 后 preflight 预期 flagB FAIL；② stockB+rollback 后重跑 preflight 再 flash；③ rollback 的 :9010 HTTP 依赖/不通时兜底；④ wpad 已含、AP 未预置；⑤ `postcheck` `ip -br` 注意 | 按 §4 表补 |
| D11 | `port_build.md` §4 | “构建状态：见 `/tmp/x3_build.log`”；“WiFi：M1 先看 mt7915e 是否 probe…” | 更新：BUILD3_RC=0、rootfs 含 wpad-basic-mbedtls、AP 未预置 SSID（需 `wifi config`/uci）、`Image`/`dtb` 未变、新 rootfs sha daf2f3ad… |
| D12 | `x3_flash.py` docstring/help | 顶部仍只列 preflight/stage1-flag/flash/rollback/postcheck（漏 write-test/stockB）；rollback 未提 SSH→telnet 自动 | 更新（低） |
| D13 | `/tmp/audit4/` | audit-4 对重建 out/ 的独立复核（final_check2.py 91 PASS、new.list）只在 /tmp | 落盘到 `reports/`（如 `audit_4_addendum.md`/日志）便于追溯（audit-4 责任，非实现方） |

---

## 7. 最终 go/no-go 与上机前检查单

### 7.1 结论
- **stockB 演练：GO**（先做 G3 两行措辞修正；无需改代码）。技术门禁：F1/F2/F3/F4/F6/F7 已复核；stock 分支 `postcheck --mode stock/auto` 实测通过；后门 URL 实测 `Open telnet success!`；stock B 回 A 路径（telnet 后门 + `/fhrom/bin/wget`+libs + 512B+双 sha）静态成立。
- **flash：当前 NO-GO → 修 G1/G1'/G2（postcheck）+ G3（§8）后 GO**。写入路径/镜像/回退逻辑/新产物均 PASS（§2）；剩余 3 个 P1 都在首启验收的 `postcheck`（auto 顺序、`ip -br a`、SSH rc），加上同意书 flagA 措辞。修完（约 10–15 行）无需重新构建/重新打包（只改 `x3_flash.py`+runbook 文本），可立即按 §7.2 执行。

### 7.2 修复后执行顺序（与 runbook §7 对齐）
1. 改 G1/G1'/G2/G3（`x3_flash.py` postcheck + `flash_plan.md §8/§7`；G4/G6 建议同批）。**不涉及 out/ 产物**。
2. `preflight` → 18 PASS；`write-test`（可选；当前 B stock 已确认）。
3. `stage1-flag --reboot` → 等 60–90s → `postcheck --mode stock`（自动开后门）→ 应仍 A（root=mtdblock5、`kernel    0`、2024-04 内核）；flagA=A/flagB=B（`mtd1ro=28c9…`、`mtd2ro=40e5…`）。⚠ 此状态下 `preflight` 的 `flagB==A` 项预期 FAIL，属正常。
4. `stockB --reboot` → 等 60–90s → `postcheck --mode stock`（自动开后门）→ 应见 `root=/dev/mtdblock9`、`bootflag=1`、`kernel    1 / rootfs    1 / app       0`、`4.4.115 … 2023`、Web/telnet 可达。
5. `rollback --reboot`（telnet 自动开后门；`wget` 第三 fallback 带 `LD_LIBRARY_PATH`；512B；双 sha=28c9）→ 等 60–90s → `postcheck --mode stock`（自动开后门）→ `root=mtdblock5`、`kernel    0`、`mtd1ro/mtd2ro` 均 `28c910a5…`。
6. **重跑 `preflight`** → 全 PASS（证明 flagA=flagB=A、A/B 槽 stock）→ 此时才进入 flash。
7. 用户签署 §8（G3 修正版，勾选范围）→ `flash --reboot` → 等 60–90s → **`postcheck --mode openwrt`**（G1 修后 auto 也可）→ 按 §4/runbook 验收（overlay/tmpfs/dmesg//etc 可写、`ip a` 看 br-lan 192.168.1.13、MAC、mtd9、mtd1ro/2ro 存在且 `40e51ca7…`、TCP22+SSH、dmesg 无致命错、`ieee80211`/WiFi probe）。
8. 需回 A：`rollback`（SSH 优先；OpenWrt 无 telnet 时仅 SSH 可用；失败会明确 ABORT）→ `--reboot` → 回 A 后 `postcheck --mode stock` + 重跑 `preflight`。

### 7.3 最小补丁参考（不代改）
```python
# G1: postcheck auto（x3_flash.py:380-388 区域）
p = wait_port([22, 80, 23], 90)
print('port 22/80/23:', 'OPEN' if p else 'CLOSED')
if not p: sys.exit(1)
if mode == 'auto':
    if tcp_open('192.168.1.13', 22, 2) and not tcp_open('192.168.1.13', 23, 2):
        print('auto-detect: openwrt (port 22)'); a.mode = 'openwrt'; return postcheck(a)
    print('auto-detect: stock (web/telnet)')

# G1': openwrt 分支（:368）'ip -br a;' -> 'ip a;'（或 'ip addr show;'）；runbook 同步
# G2: openwrt 分支（:377-379）
try:
    r = subprocess.run([...], capture_output=True, text=True, timeout=60)
except subprocess.TimeoutExpired:
    print('SSH timeout'); sys.exit(1)
print(r.stdout); print(r.stderr)
if r.returncode != 0:
    print('SSH FAILED rc=%d (key/authorized_keys/dropbear?)' % r.returncode); sys.exit(1)

# G4: rollback 写前门禁（(306-311) 二阶段或内联）
#   want = host_sha(os.path.join(a.outdir, 'flag-A.bin'))
#   cmd1 = "cd /tmp; (...wget...); sha256sum /tmp/flag-A.bin"
#   via, out1 = run_cmd(cmd1); if via is None or want not in out1: sys.exit('ABORT: flag-A.bin download/sha bad; flags untouched')
#   cmd2 = "dd if=/tmp/flag-A.bin of=/dev/mtdblock1 bs=512 count=1 conv=notrunc 2>/dev/null; sync; dd ... mtdblock2 ...; sync; sha256sum /dev/mtd1ro /dev/mtd2ro"
#   via, out = run_cmd(cmd2); if via is None or out.count(SHA_A_FLAG_FULL) < 2: sys.exit('ABORT: ...')

# G6①: enable_telnet 检查 body
body = urllib.request.urlopen(...).read().decode('utf-8', 'replace')
if 'Open telnet success' not in body:
    print('enable_telnet unexpected response:', body[:120].replace('\n', ' '))
```

---

## 8. 未核/残余风险（如实保留）

1. **stock B 实机启动**：B 内核/rootfs/网络/Web/后门/telnet 实际行为；B 的 `bootflag` 输出；B 下 `rollback`（telnet 分支）实际执行。静态证据强（`telnetd` 同 sha、`www/telnet` 同命令、`passwd.conf` 同哈希、`serviceMgr` 同 `f1ber@dm!n`/`tel_passwd`/`telsu`、brmac 共享、`/fhconf` 共享），但 B 的 `serviceMgr`/`busybox`/`www/telnet` 非同一二进制 → 仍需演练实测。
2. **OpenWrt 首启**：ramoverlay 实际生效、dmesg 行、`/etc` 可写、br-lan/SSH key/`mtdXro`/`mtdblock1/2`、`ip a` 输出、wpad、WiFi probe、mtd9。
3. **后门 closed→open 的脚本路径**：URL/body/重连已实测；“telnetd 关闭→GET→启动”由历史（当前 telnetd 即后门拉起）与 CGI 命令证明；`enable_telnet()` 的 2.5s 等待/5 次重试未在真实 closed 状态跑过（首次将在 stage1-flag 重启后）。
4. **OpenWrt 内 `wget`→uclient-fetch 下载 + `mtdblock1/2` 512B 写入 + `mtd1ro/2ro` 读回**：静态/DTS/源码核对成立，未实测（首启后验收项）。
5. **整 5MiB/28MiB 连续写**的耗时/失败/断电/坏块（write-test 仅 128K 尾部块）。
6. `postcheck --mode openwrt` 实际输出/判读（需 OpenWrt 启动后）。
7. audit-4 对重建产物的复核仅在 `/tmp/audit4/`，未落盘 reports/（D13）。
8. 未重跑构建（只核 out/build 与 KDIR/out 一致性、manifest/sha、audit-4 addendum）。

---

## 9. 状态声明

- 本轮**未写任何 flash/mtdblock/flag、未 reboot、未改配置、未上传/下载镜像到设备**；设备保持原厂 A（`bootflag=0`、flag 双 A、A/B 槽 stock、`mtd7ro/mtd10ro` stock sha）。
- 唯一设备侧非纯读取动作：对 web 后门 `GET /telnet?enable=1&key=F01122334450`（两次，用于实测 F3）；结果：HTTP 200 `Open telnet success!`，`telnetd` PID 5736 与 iptables 规则数均未变（telnet 本已开启）。
- 未使用 REA MCP；除本文件外未修改任何既有文件。
