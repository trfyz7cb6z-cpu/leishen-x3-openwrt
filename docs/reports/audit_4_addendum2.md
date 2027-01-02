# audit_4 增补 2（收尾复核：P1-A/P1-B/P2 与 G1–G6 闭环 + 最终 go/no-go）

> 审核员：audit-4（独立，不参与实现）。时间：2026-12-30 20:09–20:16（Asia/Shanghai）；快照 20:14。
> 范围：`tools/x3_flash.py`（20:09 版，443 行）、`reports/flash_plan.md`（20:09 版）、`README.md`/`port_build.md`/`RE_X3.md`/`boot_format.md`（20:06–20:07 版）、`reports/audit_5_addendum.md`、`out/`+`out/build/`（20:07 版 `build/SHA256SUMS.txt`）、构建树与 stock rootfs（只读）。
> 约束：**未写 flash、未 reboot、未改配置、未上传/下载镜像**；按 lead 授权做了**只读干跑** `preflight` 与 `postcheck --mode auto`（设备侧仅：读 `/proc`、读 `/dev/mtdXro`、`/tmp/_t` 18B 写入后 `rm`；telnet 23 本就开着，未触发后门 GET；无持久状态改变）。未改任何既有文件（仅新增本文件）。
> 设备当前状态（20:10–20:12 实测）：**原厂 A 槽**，`root=/dev/mtdblock5 ro`、`bootflag=0`、`/proc/version` 4.4.115 2024-04-30；flagA/B=`28c910a5…`、KernelA/RootfsA=`e4df7f7d…`/`f9891045…`、KernelB/RootfsB=`c3aa8d8f…`/`4709c3f2…`（全 stock，A/B 均未动）。

---

## 0. 结论先行

| 项 | 结论 |
|---|---|
| **镜像/产物** | **PASS（未变）**：`out/` 与 `out/build/` 全部 sha 与 addendum 1 快照一致；独立校验器复跑 **91 PASS / 0 FAIL**；`x3_verify_out.py` PASS；`out/SHA256SUMS.txt` 6/6、`out/build/SHA256SUMS.txt` 6/6（含 `openwrt-sha256sums.txt`）校验通过。 |
| **P1-A（`postcheck --mode auto` 在 OpenWrt 必失败）** | **关闭**。`auto` 改为 `wait_any([22,23,80])`：22 开且 23/80 关→openwrt，否则 stock。设备干跑：stock 上 `auto-detect: port 23 open -> stock` → `POSTCHECK stock: A slot (原厂 2024)` → exit 0。OpenWrt 路径按代码+manifest（无 80/23）成立（未在 OpenWrt 实机，因尚未刷机）。 |
| **P1-B（`ip -br a` 在 OpenWrt busybox 不支持）** | **关闭**。`postcheck --mode openwrt` 改 `ip addr` + `ifconfig`；stock 分支 `ip addr 2>/dev/null \|\| ifconfig`；`flash_plan` 全部 `ip addr`/`ifconfig`（无 `ip -br` 残留）。已核 BusyBox 1.38 `index_in_substrings`："addr" 唯一前缀匹配 "address" → `ip addr` 合法；rootfs 有 `/sbin/ifconfig -> busybox`。 |
| **P2（audit_4 addendum §4）** | **实质关闭**：README 引用、RE_X3 §12、port_build 尺寸/构建状态/wpad、boot_format 两处、flash_plan 步 8/已实现项、`build/SHA256SUMS.txt` 6 项、`out/说明.txt` 均已落地。仅余 4 处 **P3 文字级**（见 §4），不阻塞。 |
| **audit_5 G1–G6** | **G1/G1'/G2/G3/G6 关闭**；**G4 部分**（flag-A sha 校验为"写后门禁"而非"dd 前门禁"——非变砖，P2 加固项，见 §3.1）；G5 文档债基本清理。 |
| **是否仍有阻塞上机的项** | **无阻塞项。最终判定：镜像/产物 PASS，可上机（stockB 演练 + flash）**；前置仅流程性：用户按 `flash_plan §8` 逐条勾选/签字（含授权范围）、按 §7 顺序执行。G4 的 pre-dd 加固与 4 处 P3 文字为可选项，可在上机前顺手处理，不影响执行。 |
| **设备干跑证据** | `preflight --outdir out` → **17 项 chk 全 PASS + 本地镜像检查 OK = 18 项，PREFLIGHT PASS，rc=0**；`postcheck --mode auto` → 正确识别 stock A（2024-04），rc=0。 |

---

## 1. P1-A / P1-B / 验收门禁闭环（代码 + 实测）

### 1.1 `postcheck`（`tools/x3_flash.py:359-433`）
- **auto（P1-A）**：`p = wait_any([22,23,80], 90)`；`p==22` 且 `23/80` 均关 → `openwrt`，否则 `stock`；`p is None` → `exit 1`。逻辑核对：
  - stock：22 关、23/80 开 → p∈{23,80} → stock ✓（实测：`auto-detect: port 23 open -> stock`，rc=0）。
  - OpenWrt：仅 22 开（manifest 无 uhttpd/httpd/luci/telnetd；S19dropbear）；`wait_any` 先查 22 → 命中即返回；23/80 连接被拒（同网段即时 RST）→ openwrt ✓；随后 `wait_any([22],90)` 立即通过。
  - 边界：若 22 开但同时 23/80 开（理论不会出现）→ 判 stock（保守）；若 22 在 90s 内未起 → CLOSED exit 1 ✓。
- **`ip addr`（P1-B）**：OpenWrt 分支命令为 `ip addr; echo ---; ifconfig 2>/dev/null | head -40; ...`；stock 分支为 `ip addr 2>/dev/null || ifconfig | head -20`。已核 BusyBox 1.38 `libbb/compare_string_array.c::index_in_substrings`：`"addr"` 是 `"address"` 的唯一前缀 → 返回 `address` 索引；`ip.c` 关键词表含 `address` → `ip addr` 合法（不同于 `-br` 无匹配）。stock 上 `ip addr` 实测正常输出（干跑日志）。
- **PASS/FAIL 汇总 + 退出码（G2）**：OpenWrt 分支 8 项断言 → `POSTCHECK PASS/FAIL (n/8)` → `sys.exit(0/1)`：
  1. `SSH reachable`：`r.returncode == 0`（远程命令末尾 `dmesg | grep … | tail -40`，管道末命令 `tail` 恒 0，不会因 grep 无匹配误判）；
  2. `cmdline root=/dev/mtdblock9 & bootflag=1`；3. `kernel 6.18`（`/proc/version`/`uname`）；4. `mtd9 RootfsB_Data`；5. `br-lan 192.168.1.13`（`ip addr`/`ifconfig` 输出）；6. `etc_writable`（`touch /etc/_wtest && rm`）；7. `mtd1ro/mtd2ro B-flag sha`（`out.count(40e51ca7…) >= 2`，两条都要）；8. MAC `f0:11:22:33:44:50`。
  - 潜在误判评估：① `SSH reachable` 若 SSH 认证失败 rc=255 → FAIL ✓；若远程命令超时（`subprocess.run(timeout=60)` 未包 `TimeoutExpired`，SSH `ConnectTimeout=6` 仅限连接）会 traceback 而非 clean exit 1——**残留 P2**（罕见；设备卡死时才会触发）；② `192.168.1.13 in out`：SSH 能连上该地址本身已证明 IP 生效，`ip addr`/`ifconfig` 正常时必出现 → 不会假 FAIL；③ `6.18 in out` 可能被 dmesg 其他字符串命中，但 `/proc/version` 必然命中，无假 FAIL；④ `40e51ca7` 计数：输出含 `sha256sum /dev/mtd1ro /dev/mtd2ro` 两行，count=2 ✓；⑤ `f0:11:22:33:44:50`：br-lan/lan1 MAC 取自 DTS `mac-address`（gdm1/lan1 均该值），`/sys/class/net/*/address` 与 `ifconfig` 都应出现；若 br-lan MAC 意外不同（如随机）会误 FAIL——与 DTS 不符的概率低，首启实测可确认（若发生，`ifconfig` 输出仍含 lan1 的 …:30；脚本检查的是整个 out，只要 lan1/任一接口出现即 PASS）。
- **stock 分支（G6②）**：`wait_any([23,80],90)`；23 未开则 `enable_telnet()`；`X3()` 包 `try/except` → 失败打印并 `sys.exit(1)`；`slotA`（root=mtdblock5 & bootflag=0）或 `slotB`（root=mtdblock9 & bootflag=1）→ exit 0，否则 exit 1；并打印 4.4.115 + 2023/2024 版本提示。干跑：`POSTCHECK stock: A slot (原厂 2024)` / `version: stock A 2024-04 kernel` / rc=0 ✓。

### 1.2 `preflight`（`x3_flash.py:136-169`）
- bootflag 断言改为同时 `kernel\s+0`、`rootfs\s+0`、`app\s+0`；实测设备输出 `kernel    0 rootfs    0 app       0` → 三项全命中（PASS 行原文可见）。
- 设备干跑：**17 个 `chk` 全 PASS**（stock A cmdline；5 个 mtd 名；mtdblock+mtdXro 设备；6 路整分区 sha；bootflag；MemFree 226,908 kB；X3→host ping；:9010 下载 `test.txt` 成功）+ `local images OK` = 18 项 → `PREFLIGHT PASS`，rc=0。sha 全部与 stock 值一致（A/B 槽均未动）。
- 说明：`preflight` 文档已注明"不写 flash；若 telnet 已关会自动经 web 后门开启 telnetd"（`flash_plan:15`）；本次运行 telnet 23 已开，未触发 HTTP 后门。

### 1.3 `enable_telnet` body 校验
- 现检查 `b'Open telnet success' in body`，否则打印 `unexpected body:` 前 80 B；仍 `sleep 2.5; return True`（返回值仅用于打印，失败由后续 RootShell/异常路径体现）。
- 已核 stock 后门二进制 `x3_rootfsA/www/telnet` 字符串：`Open telnet success! `、`Open telnet fail! `、`Mac address error!` → 正常成功响应包含 `Open telnet success` ✓（audit-5 实测 body=`Open telnet success!` 一致）；失败/错误响应会被提示。

### 1.4 `rollback`（G4 / sha 预校验 / 失败提示）
- 现流程：SSH 优先 / telnet 兜底；远程命令 `(wget || uclient-fetch || /fhrom/bin/wget) → sha256sum /tmp/flag-A.bin → dd 512B→mtdblock1/2 → sync → sha256sum /dev/mtd1ro /dev/mtd2ro`；Python 判定：
  1. `via is None or out.count(SHA_A_FLAG_FULL) < 2` → `ABORT: rollback verification failed (need both mtd1ro & mtd2ro sha == 28c910a5…)`；
  2. `SHA_FLAG_A_SECTOR not in out` → `ABORT: downloaded /tmp/flag-A.bin sha mismatch (expect 250e4347…)`。
- 输出判定模拟（`out` 字符串）：`ok` → OK；`bad-dl & flags 已是 A` → 命中第 2 条（明确提示 flag-A sha 不符）；`bad-dl & flags 为 B` → 命中第 1 条（ABORT，不 reboot）。
- **准确描述（G4 部分）**：`sha256sum /tmp/flag-A.bin` 与 dd 在**同一条远程命令**内，校验在 Python 侧、写后判定；即**成功/重启门禁成立**（坏下载不会报成功、不会 `--reboot`），但**不是 audit-5 建议的"dd 之前"门禁**——坏下载仍会先被 dd 到两 flag 分区，随后因 mtd sha≠`28c910a5…` 而 ABORT。失败后果：两 flag 为无效值 → 下次启动 U-Boot 清零→`bootflag=0`→**回 A 槽（原厂）**（非变砖；A 槽镜像未写）；在仍可联网时重跑 `rollback` 或从 stock A 再写 A flag 即可修复；且此时"回到 A"的目标本身也达成。故为 **P2 加固项**（可选二阶段：先下载+sha 比对，再 dd+读回），**不阻塞**。
- 另：bad-dl 且 flags 为 B 时提示语为通用的 "verification failed"（未指明下载文件坏）；可把第 2 条检查提前或在 `count<2` 时附带 `sha256sum /tmp/flag-A.bin` 输出——可选。

---

## 2. audit_5_addendum G1–G6 逐项

| 项 | 状态 | 核对 |
|---|---|---|
| **G1** auto 先等 80/23 | **关闭** | 见 §1.1；stock 干跑 `auto-detect: port 23 open -> stock` + rc=0；OpenWrt 22 开且 23/80 关→openwrt（代码+manifest 推导）。`flash_plan:39` 已写"必须显式 `--mode openwrt`；auto 对 OpenWrt 仅在 22 开且 23/80 关时识别，脚本已修"。 |
| **G1'** `ip -br a` | **关闭** | 见 §1.1；OpenWrt 分支 `ip addr`+`ifconfig`；stock 分支 `ip addr \|\| ifconfig`；`flash_plan` 无 `ip -br` 残留（grep 仅"无 `-br`"说明）；`ip addr` 合法性与 ifconfig 存在性已核。 |
| **G2** SSH rc 未判 / 超时裸抛 | **关闭（残留 P2）** | `SSH reachable` 断言 + `POSTCHECK PASS/FAIL` + exit 0/1；`TimeoutExpired` 未包 try/except（残留低；`ConnectTimeout=6` 限连接，仅设备卡死时可能）→ 见 §5 P2-a。 |
| **G3** §8 同意书措辞 | **关闭** | §8 第 2 条已重写：不写 KernelA/RootfsA（mtd3/mtd6 每步校验）；**flagA/flagB 为槽位标志，stockB/flash 改写为 B（flagA=提交点），rollback 写回 A**；两 flag 无效→U-Boot 回 A、flag 写坏≠变砖；新增"授权范围 □ 仅 stockB 演练 / □ stockB+flash"、"后门自动开启告知"（列 preflight/stage1-flag/stockB/flash/rollback/postcheck；**小遗漏：write-test 未列**，实际 write-test 的 `X3()` 也会开后门——P3）；`flash_plan:57` 改为"A 槽镜像（KernelA/RootfsA）全程不写；flagA 仅作提交点改写"；`flash_plan:3` 首行仍"只写 B 槽，A 槽原厂不动"（与 flagA 改写略有张力；§5/§8 已澄清——P3 文字）。 |
| **G4** rollback flag-A 预校验 | **部分（P2）** | 校验存在但为"写后门禁"而非"dd 前"；成功/重启门禁与失败提示具备；坏下载最坏=flag 被污染→下次启动回 A（非变砖）。见 §1.4。 |
| **G5** 文档债 | **基本关闭** | README 引用已改（audit_4+addendum / audit_5+addendum，`RE_X3 §12` 已存在）；`RE_X3 §12` 新增（构建/产物/闭环/上机顺序）；`port_build` 尺寸（arch Image 26,265,568；KDIR/vmlinux 12,634,080；vmlinux.debug 59,760,260；linux vmlinux 73,940,612）/构建状态（两轮 RC=0）/wpad 已改；`boot_format:157`（mtdblock8 存在但 0 扇区）、`:170`（已按 0x1bffc8c/0x1c00000/5MiB 强制校验）已改；`flash_plan` 步 8/已实现项/§8 已改；`out/说明.txt` 已更新。**残留 P3**：见 §4。 |
| **G6** 后门/异常/知情 | **关闭（小遗漏）** | ① body 校验已加（成功串与 stock CGI 字符串一致）；② stock `X3()` 包 try/except→exit 1 ✓；③ §8 已告知 preflight 等也会开后门并可 `enable=0` 关闭（write-test 清单遗漏，同 G3 小项）。 |

---

## 3. audit_4 addendum P1/P2 逐项

| 项 | 状态 | 证据 |
|---|---|---|
| P1-A auto | **关闭** | §1.1、§2 G1；设备 stock 干跑 rc=0。 |
| P1-B `ip -br` | **关闭** | §1.1、§2 G1'；busybox 前缀匹配 + ifconfig 已核；实测 stock `ip addr` 输出正常。 |
| P2-1 README 引用不存在 §12 | **关闭** | `RE_X3.md` 已有 §12（20:07）；README 第 20 行指向 §12；第 19/20 行列 audit_4+addendum、audit_5+addendum。 |
| P2-2 port_build 尺寸/构建状态 | **关闭** | `port_build:48` 已改（见 G5）；`:59` 两轮构建 RC=0 + `x3_build3.log`；`§4 WiFi` 已写 wpad/不预置 wireless；`§3 rootfs` 含 wpad 新 sha。**残留**：`root 口令首启写入`说明未加入 port_build（`/etc/shadow` 默认空、首启 99_x3_setup 写入——仅 audit_4 addendum/`99_x3_setup` 自身体现）→ P3。 |
| P2-3 文档残留 | **基本关闭** | `boot_format:157/:170` 已改；`flash_plan` "已知小项"→"已实现项"、`ip -br` 清零；`RE_X3 §104` CRC 措辞改为"大端字节序（等价 bswap32 后小端）"；`port_build §4` 已更新；`README`/`说明.txt` 已提 `build/SHA256SUMS.txt`。**残留 P3**：`RE_X3:19/53` 仍为 "byte-swapped CRC32"/"字节序交换后小端存放"（等价、未统一）；`boot_format:156/165` 仍写"B 槽 web 后门/telnet 未知、需验证"（静态证据已强，仍留待 stockB 实测——合理）；`x3_flash.py` docstring 仍漏 `write-test`/`stockB`。 |
| P2-4 postcheck 判定/preflight/rollback 提示 | **关闭/部分** | postcheck 已有 PASS/FAIL 汇总+exit（G2）；preflight 三项 bootflag 全查；`enable_telnet` body 检查；stock 连接失败 exit 1。残留：rollback 坏下载提示通用（§1.4）、`TimeoutExpired`（§5 P2-a）、`download_to_x3` flag 未比主机 sha（读回兜底）——均 P2/低。 |
| P2-5 M1 WiFi | **保持（范围）** | wpad 就位；`/etc/config/wireless` 不预置；AP/RF 待首启实测；`port_build §4` 已写 `wifi config && wifi up`。 |
| build/SHA256SUMS 6 项 | **关闭** | `out/build/SHA256SUMS.txt` 522 B（`6995cf84…`）含 Image/dtb/root.squashfs/manifest/openwrt.config/openwrt-sha256sums.txt；`sha256sum -c` **6/6 OK**；`out/SHA256SUMS.txt` 6/6 OK；`说明.txt`/README 已列。 |

---

## 4. 仍余的 P3 文字级小项（均不阻塞，可选）

1. `RE_X3.md:19/53`：CRC 仍写 "byte-swapped CRC32"/"结果字节序交换后小端存放"；`RE_X3:104` 已改为"大端字节序（等价 bswap32 后小端）"。建议 19/53 同步一句（等价，不影响理解）。
2. `port_build.md §2.3`：root 口令行未注明"rootfs 内 `/etc/shadow` 默认为空，首启由 `99_x3_setup` 写入 hash"；`/etc/config/{network,system}` 由 preinit `config_generate` 生成亦未在 port_build 写明（README/audit 文档有）。
3. `flash_plan.md:3` "A 槽原厂不动" 与 flagA 提交点改写略有张力（`:57`/§8 已澄清为"A 槽镜像不写"）；§8 后门清单漏 `write-test`（其 `X3()` 同样会开后门）；`write-test` 未列在 §7 顺序（历史上已跑过，可由"可选"说明）。
4. `tools/x3_flash.py` 顶部 docstring 与 usage 仍为 "preflight / stage1-flag / flash / rollback / postcheck"（漏 `write-test`/`stockB`）。
5. `RE_X3.md §12.1/§12.3` 引用 `资料包 02-…/x3-owrt-port.patch`、`资料包 00 导航` 与 `flash_plan.md 末尾"刷新记录"`——这些不在 `x3-owrt/` 当前文件树中（`find ai/ -name x3-owrt-port.patch` 无结果；flash_plan 现止于 §8）。若资料包/刷写记录在别处或待生成，属交付物索引问题，非镜像/脚本缺陷。
6. `boot_format.md:156/165` "B 槽 telnet 后门/telnet 写回未知，需验证"——历史待办，等 `stockB` 演练实测后更新。

---

## 5. 剩余 P2（非阻塞，可选加固）

- **P2-a**：`postcheck --mode openwrt` 的 `subprocess.run(..., timeout=60)` 未捕获 `TimeoutExpired`（SSH 连接受 `ConnectTimeout=6` 限制；仅远端命令挂起时才触发）；可包 `try/except subprocess.TimeoutExpired → print → sys.exit(1)`。
- **P2-b**：`rollback` 的 flag-A 校验为写后判定（G4）；如需"绝不写坏字节"，改成两阶段：先 `wget + sha256sum /tmp/flag-A.bin`，Python 比对 `250e4347…` 通过后再 `dd + sha256sum mtd1ro/2ro`；或远程内联 `[ "$(sha256sum /tmp/flag-A.bin | cut -d' ' -f1)" = 250e… ] || { echo FLAG_SHA_MISMATCH; exit 3; }` 再 dd。
- **P2-c**：`postcheck` openwrt 的 MAC 断言依赖 br-lan/lan1=`f0:11:22:33:44:50`；首启若 br-lan MAC 非预期（DTS 已固定，概率低），可放宽为"任一 lan 口/br-lan 命中"。实测时可先看原始输出。
- **P2-d**：`preflight` 的 `http download` 只测 `test.txt`；`flash` 真正下载镜像时逐文件比主机 sha（失败即停），如 HTTP 服务/文件缺失会在下载阶段明确报错，无风险。

---

## 6. 独立复核动作与结果摘要

```text
# 1) 产物未变（快照 20:14；与 addendum 1 快照逐项同 sha）
out/KernelB.bin 97c89e51…, KernelB.pad 8a5cb502…, RootfsB.bin 96203021…, RootfsB.pad 5924440d…,
flag-A 250e4347…, flag-B c5f38437…, SHA256SUMS.txt af99d30b…
build/Image a7814940…, dtb 8bf2d220…, root.squashfs daf2f3ad…, manifest 1ea74f88…, config 3a8fe180…,
openwrt-sha256sums 42f81c77…, build/SHA256SUMS.txt 6995cf84…（6 项）
→ python3 /tmp/audit4/final_check2.py → RESULT: PASS (91 PASS / 0 FAIL)
→ tools/x3_verify_out.py --outdir out --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb → PASS
→ (cd out && sha256sum -c SHA256SUMS.txt) 6/6； (cd out/build && sha256sum -c SHA256SUMS.txt) 6/6

# 2) 设备只读干跑（20:10–20:12；stock A；无 flash 写/无 reboot/未触发后门 GET：23 本就 OPEN）
python3 tools/x3_flash.py preflight --outdir out    → 17 chk PASS + local images OK = 18 项；PREFLIGHT PASS；rc=0
   bootflag 项：`kernel    0 rootfs    0 app       0`（regex kernel/rootfs/app\s+0 全命中）
   mtd1ro/2ro=28c910a5…；mtd3ro=e4df7f7d…；mtd6ro=f9891045…；mtd7ro=c3aa8d8f…；mtd10ro=4709c3f2…（全 stock）
   MemFree 226908 kB；ping host OK；wget test.txt OK
python3 tools/x3_flash.py postcheck --mode auto      → auto-detect: port 23 open -> stock
   POSTCHECK stock: A slot (原厂 2024)；version: stock A 2024-04 kernel；rc=0
   （cmdline root=/dev/mtdblock5 bootflag=0；/proc/version 4.4.115 … 2024；mtd 全表；ip addr；mtd1ro/2ro sha）

# 3) 静态核对
# x3_flash.py: auto=wait_any([22,23,80])；openwrt=ip addr/ifconfig；8 项 PASS/FAIL+exit；preflight 三 bootflag；
#              rollback 512B+双 sha+SHA_FLAG_A_SECTOR 门禁；enable_telnet body；stock X3() try/except→exit 1
# BusyBox 1.38: index_in_substrings("address","addr") 唯一前缀匹配；ip_parse_common_args 仍无 -br；
# stock www/telnet 含 "Open telnet success! " / "Open telnet fail! " / "Mac address error! "
# 文档：flash_plan 步8/已实现项/§8；README；RE_X3 §12；port_build 尺寸/构建；boot_format:157/170；build/SHA256SUMS 6 项
```

---

## 7. 最终 go/no-go

- **镜像/产物：PASS**（独立 91/91；sha 与 addendum 1 一致；无需重建/重打包）。
- **刷写/回退主路径：无阻塞缺陷**（audit_5 F1–F7、G1/G1'/G2/G3 关闭；G4 为 P2 写后门禁，失败后果=回 A、非变砖）。
- **首启验收工具：已可用**（`postcheck --mode openwrt` 8 项断言 + PASS/FAIL + exit；`ip addr`/`ifconfig` 有效；`--mode auto` 在 stock 实测正常、OpenWrt 按 22/23/80 判定成立）。
- **可上机结论：`镜像/产物 PASS，可上机（stockB 演练与 flash）`**。执行前置：① 用户按 `flash_plan §8` 逐条勾选 + 填授权范围（□仅 stockB / □stockB+flash）+ 执行人/时间窗口；② 按 §7 顺序：`preflight`（当前实测 PASS）→ `write-test`（可选）→ `stage1-flag --reboot` → `stockB --reboot` → `postcheck --mode stock` → `rollback --reboot` → `postcheck --mode stock` 确认回 A → 重跑 `preflight` → `flash --reboot` → **`postcheck --mode openwrt`（显式）**。
- **可选项（不阻塞）**：G4 二阶段 pre-dd 校验、`TimeoutExpired` 捕获、§4 的 6 处 P3 文字（RE_X3:19/53、port_build shadow 注释、flash_plan:3/§8 write-test、docstring、资料包/刷写记录引用、boot_format B 槽待办）。上机前若有 5 分钟可顺手统一；不修不影响执行与判定。

---

## 8. 未核 / 限制
1. 未刷机、未切槽：OpenWrt 首启（dropbear 22、br-lan 192.168.1.13、`ip addr` 输出、mtd1ro/2ro 在 OpenWrt 下存在且 sha=`40e51ca7…`、MAC、overlay、wpad/AP、U-Boot 对 hash@1 校验、NAND 12 分区重叠注册）仍为静态/离线推导 + stock 干跑；`postcheck --mode openwrt` 8 项断言未在真 OpenWrt 上执行过。
2. 设备侧仅执行了 `preflight` 与 `postcheck --mode auto`（只读/无 flash 写；telnet 已开故未验证 `enable_telnet` 实测路径；`write-test`/`stage1-flag`/`stockB`/`flash`/`rollback` 未执行）。
3. 未重跑构建/打包（产物 sha 未变；独立校验器复跑 91/91）；未逐行复核 `audit_5_addendum.md` 全文（仅核其 G1–G6 与 runbook/脚本对应项）。
4. `x3-owrt-port.patch`/资料包/刷写记录不在当前 `x3-owrt/` 文件树中（§4-5），未核其存在性/内容。
5. 快照 20:14；`20:09` 后无文件再变（`find -newermt 20:09:30` 除本文件外为空）。
