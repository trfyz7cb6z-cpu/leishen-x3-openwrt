# audit_5 收尾复核（addendum2）：G1–G6 关闭复核 + 最终 go/no-go

> 审核人：audit-5（独立审核员，不参与实现）。时间：2026-12-30 20:07–20:32（Asia/Shanghai）。
> 范围：`tools/x3_flash.py`（20:09 版，443 行）、`reports/flash_plan.md`（20:09 版，98 行）、`reports/README.md`（20:07）、`RE_X3.md` §12（20:07）、`boot_format.md`（20:06）、`port_build.md`（20:07）、`audit_4_addendum.md`、`out/`（19:55 产物 + `out/build/SHA256SUMS.txt` 20:07 + `out/说明.txt` 20:07）、设备只读实测。
> 约束遵守：**未写 flash/mtdblock/flag、未 reboot、未改配置、未上传/下载镜像到设备、未用 REA MCP、未改任何既有文件**（仅新增本文件）。设备侧只读：`preflight`、`postcheck --mode auto`、`postcheck --mode stock`、RootShell 只读查询。另在主机侧做**离线 mock 测试**（monkeypatch `tcp_open`/`subprocess.run`/`ssh_run`，不触设备）验证 `postcheck` auto/openwrt 判定与 `rollback` 校验逻辑。
> 结论：**G1、G1'、G2、G3、G6 已关闭；G4 未按声称实现（P2，非阻塞，精确修法见 §2）；G5 基本关闭（2 处小残留，P3）。最终：stockB = GO；flash = GO**（前提：用户按 §8 签字/勾选范围；先 stockB 后 flash；G4 建议上机前顺手修）。

---

## 0. 最终结论（TL;DR）

| 项 | 判定 | 证据（本轮） |
|---|---|---|
| **G1** `postcheck --mode auto` | **已关闭** | 代码（370-378）：先 `wait_any([22,23,80],90)`，22 开且 23/80 关→openwrt，否则 stock。实测 stock：`auto-detect: port 23 open -> stock` → `POSTCHECK stock: A slot (原厂 2024)` / `version: stock A 2024-04 kernel`，**EXIT=0**。离线 mock：22 开（23/80 关）→ `auto-detect: port 22 open -> openwrt` → 8/8 PASS exit 0；SSH rc=255 → 0/8 FAIL exit 1 |
| **G1'** OpenWrt `ip -br` | **已关闭** | openwrt 分支（383-391）改 `ip addr; ifconfig 2>/dev/null \| head -40`；stock 分支（422）改 `ip addr 2>/dev/null \|\| ifconfig \| head -20`（实测 stock 老 busybox `ip addr` 可用）；runbook 全部 `-br` 用法已删（仅留“不支持 `-br`”注意事项），§2.1/§4/§7 改 `ip addr`/`ifconfig`。mock 样本 `ip addr`（`inet 192.168.1.13/24 ... br-lan`）+ `ifconfig` → `br-lan 192.168.1.13` PASS |
| **G2** openwrt 分支退出码 | **已关闭** | 8 项 `PASS/FAIL` 汇总（`SSH reachable`、cmdline、`6.18`、`RootfsB_Data`、`192.168.1.13`、`etc_writable`、`mtd1ro/2ro` 双 B-flag sha、MAC），`sys.exit(0/1)`。mock：正常样本 **8/8 PASS exit 0**；SSH 失败 0/8 exit 1；cmdline 仍 A 7/8 exit 1；`etc_READONLY` 7/8 exit 1；flag 仍 A 7/8 exit 1 |
| **G3** 同意书/范围 | **已关闭** | §8 第 2 条已改为“不写 KernelA/RootfsA；**flagA/flagB 是槽位标志，stockB/flash 改写为 B（flagA=提交点），rollback 写回 A**；两 flag 无效→U-Boot 回 A”；新增授权范围勾选（□仅 stockB / □stockB+flash）；新增后门告知条；§5 首行改“A 槽镜像不写；flagA 仅作提交点改写”。（`flash_plan.md:3` 仍写“A 槽原厂不动”属宽松措辞，§5/§8 已精确，P3 可顺手改） |
| **G4** rollback 写前校验 | **❌ 未按声称实现（P2，非阻塞）** | 代码（309-320）：`cmd` 仍是“`sha256sum /tmp/flag-A.bin` → `dd mtdblock1` → `dd mtdblock2` → `sha256sum /dev/mtd1ro /dev/mtd2ro`”一次执行；`SHA_FLAG_A_SECTOR` 检查在 `run_cmd(cmd)` **返回之后**（319-320），**dd 已执行**。即仍是“写后校验”，不是“写前校验”。详见 §2（含 mock 证据与精确修法） |
| **G6** 后门响应/异常/文档 | **已关闭** | `enable_telnet`（51-53）检查 body `Open telnet success`，否则打印 unexpected body；postcheck stock `X3()` 包 `try/except` → 打印原因并 `exit 1`（416-419）；runbook §1 注明“若 telnet 已关会自动经 web 后门开启 telnetd”，§8 列出 `preflight`/`stage1-flag`/`stockB`/`flash`/`rollback`/`postcheck` 均可能触发后门 |
| **G5** 文档债务 | **基本关闭** | README（audit_4_addendum/audit_5_addendum、§2 6 项、§4 wpad）、RE_X3 §12（12.1 产物/12.2 审核闭环/12.3 上机顺序）、port_build §4（wpad/构建状态）、flash_plan §7“已实现项”、`out/说明.txt`、`out/build/SHA256SUMS.txt`（6 项）均已更新。**残留 2 处 P3**：① `boot_format.md:156/165` 仍写 B 槽 telnet 后门“未知，需验证”；② `flash_plan.md` §7 步 4 未写 stock B `bootflag` 期望（`kernel 1/rootfs 1/app 0`）/未写“回 A 后重跑 preflight”（§8 顺序已含）；另 `x3_flash.py` docstring 仍漏 `write-test`/`stockB`。均不影响执行 |

### 最终 go/no-go

- **stockB 原厂 B 槽演练：GO。** F1–F7 与 G1/G1'/G2/G3/G6 全部关闭；G4 为 P2 加固项（正常回退路径正确：512B 全 sector + 双 mtd sha 闸门 + 失败 ABORT；最坏“下载到坏文件”→两 flag 无效→U-Boot 回 A，非变砖，可重跑 rollback），不构成阻塞；建议上机前顺手按 §2 修掉（约 5 分钟）。
- **flash（覆盖 B 槽）：GO。** 写入路径/镜像/回退/首启验收门禁均 PASS：`preflight` 18 项全 PASS；`postcheck --mode auto/stock` 实测；`postcheck --mode openwrt` 8 项断言 + exit code 经离线 mock 验证；`ip addr`/`ifconfig`/`dmesg`/`grep -E`/`sha256sum` 均在 OpenWrt rootfs 存在；runbook §8 已含签字项与范围勾选。
- **执行前置（非技术阻塞）**：用户按 `flash_plan.md §8` 逐条确认并勾选范围；顺序 `preflight → write-test（可选）→ stage1-flag → stockB → postcheck → rollback → postcheck → 重跑 preflight → flash → postcheck --mode openwrt`；每步失败即停。
- **仍属“未实测”的残余风险**（只能上机验证，非审核可消除）：原厂 B 实机启动/Web/后门/telnet；OpenWrt 首启（ramoverlay/网络/SSH/mtd1ro/2ro/wpad）；OpenWrt 内 `wget`+512B 写 mtdblock1/2；整 28MB 连续写；`postcheck --mode openwrt` 实机输出。

---

## 1. G1–G6 复核详情

### 1.1 G1（auto）
- 代码（370-378）：
  ```
  if mode == 'auto':
      p = wait_any([22, 23, 80], 90)
      if p is None: print('port 22/23/80: CLOSED'); sys.exit(1)
      if p == 22 and not tcp_open(23) and not tcp_open(80): mode = 'openwrt'
      else: mode = 'stock'
      print('auto-detect: port %d open -> %s' % (p, mode))
  ```
  之后 openwrt 分支 `wait_any([22],90)`→SSH→checks；stock 分支 `wait_any([23,80],90)`→按需开后门→RootShell→slotA/slotB 判定→exit 0/1。
- 实测 stock（20:22，只读）：`postcheck --mode auto` → 首行 `auto-detect: port 23 open -> stock`、`port 23/80: OPEN`；尾部 `POSTCHECK stock: A slot (原厂 2024)` / `version: stock A 2024-04 kernel`；**EXIT=0**；未触发后门（23 已开）。
- 离线 mock（22 开、23/80 关）：`auto-detect: port 22 open -> openwrt` → `port 22 (ssh): OPEN` → 8/8 PASS → **exit 0**；SSH 失败场景 → exit 1。→ OpenWrt 上 auto 不再空等 90s；默认 `postcheck` 可用（runbook 仍推荐显式 `--mode openwrt`，更稳）。
- 残留：auto 的判据是“22 开且 23/80 关→OpenWrt；否则 stock”。当前 OpenWrt 无 23/80、stock 无 22，互斥成立；若未来 OpenWrt 启用 web（80）则 auto 会误判为 stock → runbook 已要求 flash 后用 `--mode openwrt`。P3 说明即可。

### 1.2 G1'（ip）
- OpenWrt busybox 1.38 `ip` 不支持 `-br`（上轮已核源码）；本轮代码已全改：openwrt 分支 `ip addr; ifconfig 2>/dev/null | head -40`；stock 分支 `ip addr 2>/dev/null || ifconfig | head -20`；runbook §2.1/§4/§7 改 `ip addr`/`ifconfig`，并在 §7 保留“OpenWrt busybox 1.38 的 `ip` 不支持 `-br`”提示（无 `-br` 用法）。
- 实测 stock：`ip addr` 输出正常（`1: lo: ...`、`br0 ... inet 192.168.0.13/24 192.168.1.13/24` 等）——stock 老 busybox 亦支持 `ip addr`；OpenWrt 的 `ip addr` 经源码核对（`do_ipaddr` 缺省 list；`ip a`/`ip addr`/`ip addr show` 均可用），`ifconfig` 在 rootfs（`/sbin/ifconfig`→busybox）作兜底。
- 断言 `br-lan 192.168.1.13`：`ip addr` 会输出 `inet 192.168.1.13/24`；mock 样本 PASS。注意 `postcheck` 要求 OpenWrt 启动后 `br-lan` 已配置 192.168.1.13（S20network 在 dropbear 之后；但主机能 SSH 到 192.168.1.13:22 本身即说明 IP 已配置，故时序成立）。

### 1.3 G2（openwrt 8 项断言）
- 代码（394-409）：`out = r.stdout + stderr` → 打印 → 8 项 `c()` → `POSTCHECK PASS/FAIL (n/8)` → `sys.exit(0/1)`。
- 8 项：`SSH reachable`（rc==0）、`cmdline root=/dev/mtdblock9 & bootflag=1`、`kernel 6.18`、`mtd9 RootfsB_Data`、`br-lan 192.168.1.13`、`etc_writable`、`mtd1ro/mtd2ro B-flag sha`（`out.count(40e51ca7…)>=2`）、`mac lan1/gdm`（`f0:11:22:33:44:50`）。
- 离线 mock 结果（合成 OpenWrt 输出，样本见 §4）：正常 8/8 PASS exit 0；SSH rc=255 0/8 exit 1；cmdline 仍 A（root=mtdblock5/bootflag=0）7/8 exit 1；`etc_READONLY` 7/8 exit 1；flags 仍 A 7/8 exit 1 → **门禁语义正确**（不再假通过；也不会因单点不符而假通过）。
- MAC 断言依据（DTS 源码核对）：`en7523-sr3101fa.dts:97` gdm1/eth0 `mac-address=[ac c4 a9 09 37 30]`；`:130` lan1 同 `f0:11:22:33:44:50`；lan2..4 = `f0:11:22:33:44:61/52/53` → `ip addr`/`ifconfig`/`/sys/class/net/*/address` 至少 eth0/br-lan/lan1 命中 → 不会误 FAIL。
- 残留：SSH 命令 `timeout=60` 未捕获 `TimeoutExpired`（超时会 traceback 退出 1，非假通过；可忽略）；`dmesg | grep | tail` 末命令 rc=0 不掩盖前面失败（前面失败由 checks 覆盖）。

### 1.4 G3（同意书）
- §8 现 7 条：① 无串口/无自动回退/拆机；② **A 槽镜像不写；flagA/flagB 为槽位标志，stockB/flash 改写为 B（flagA 提交点），rollback 写回 A；两 flag 无效→U-Boot 回 A，非变砖**；③ tmpfs overlay/首启无网络；④ stockB 残余风险；⑤ 自动开后门告知（列全 6 个命令 + `enable=0` 关闭）；⑥ **授权范围勾选（□仅 stockB / □stockB+flash）** + 顺序（含 `[stockB → rollback → postcheck → 重跑 preflight]`）；⑦ 执行人/时间/机主确认。
- §5 首行：“**A 槽镜像（KernelA/RootfsA）全程不写**（每步校验 mtd3ro/mtd6ro）；flagA 仅作提交点改写” ✓。
- 残留（P3）：`flash_plan.md:3` 状态行仍“只写 B 槽，A 槽原厂不动”（与 §5/§8 精确措辞略松）；`boot_format.md:12` 已写“两 flag 都坏→回 A”，§8 引用正确。

### 1.5 G6
- `enable_telnet`：`body=urlopen(...).read()`；`if b'Open telnet success' not in body: print('enable_telnet: unexpected body:', body[:80])`；HTTP 异常打印 warning；`sleep 2.5`；返回 True（失败由 X3 重试/上层处理）。上轮实测 body=`<center><font>Open telnet success! </font></center>` → 正常路径不打印异常。
- postcheck stock：`try: x = X3() except Exception as e: print('POSTCHECK stock: cannot connect (telnet/backdoor):', ...); sys.exit(1)` ✓（后门不可用/设备未起 → 明确 exit 1，不再裸 traceback）。
- 文档：§1 标题注明“不写 flash；若 telnet 已关会自动经 web 后门开启 telnetd”；§8 第 5 条列全触发命令；§7 line 70 仍只提 postcheck/rollback（§1/§8 已覆盖，P3 可统一）。

---

## 2. G4：未按声称实现（P2，非阻塞）——精确复核

**声称**：“`rollback` 在写前校验 `/tmp/flag-A.bin` sha=`250e4347…`，不匹配即 ABORT”。

**实际代码（`x3_flash.py:309-320`）**：
```
cmd = ("cd /tmp; (wget ... || uclient-fetch ... || LD_LIBRARY_PATH=/fhrom/lib /fhrom/bin/wget ...); "
       "sha256sum /tmp/flag-A.bin; "
       "dd if=/tmp/flag-A.bin of=/dev/mtdblock1 bs=512 count=1 conv=notrunc 2>/dev/null; sync; "
       "dd if=/tmp/flag-A.bin of=/dev/mtdblock2 bs=512 count=1 conv=notrunc 2>/dev/null; sync; "
       "sha256sum /dev/mtd1ro /dev/mtd2ro") % {'b': base}
via, out = run_cmd(cmd)
...
if via is None or out.count(SHA_A_FLAG_FULL) < 2: sys.exit('ABORT: rollback verification failed ...')
if SHA_FLAG_A_SECTOR not in out: sys.exit('ABORT: downloaded /tmp/flag-A.bin sha mismatch ...')
```
- 命令内顺序（实测捕获）：`sha256sum /tmp/flag-A.bin` @278 → **`dd … mtdblock1` @327 → `dd … mtdblock2` @414** → `sha256sum /dev/mtd1ro /dev/mtd2ro` @479。`SHA_FLAG_A_SECTOR` 检查（319-320）在 `run_cmd` 返回后，**dd 已执行** → 仍是“写后校验”。全文件 `SHA_FLAG_A_SECTOR` 仅 2 处（定义 30、检查 319），无写前门禁。
- 离线 mock（monkeypatch `ssh_run`，不触设备）：
  - 正常（`250e…` + 2×`28c9…`）→ `OK (rollback done)` ✓；
  - 下载到坏文件（`badsha` + 2×坏 mtd）→ 先触发 `rollback verification failed`（**dd 已写坏两 flag**；按 `boot_format.md:12` 两 flag 无效→U-Boot 回 A，非变砖；但 flag 分区被污染，需重跑 rollback/重刷）；
  - 16B 截断文件（`sha16` + 2×`28c9…`，实际已正确回 A）→ 触发 `downloaded /tmp/flag-A.bin sha mismatch` **ABORT**（假失败：rollback 实际成功但不 reboot；操作者需手动核对/重启）；
  - 首 512B 为 A 但文件 >512B（`sha≠250e` + 2×`28c9…`）→ 同上假 ABORT。
- 结论：**G4 未关闭**；新增的 `SHA_FLAG_A_SECTOR` 断言是“写后一致性检查”，不是写前门禁；正常路径（512B 文件、HTTP 正常）不受影响，最坏坏文件→U-Boot 回 A（非变砖），故列 **P2 非阻塞**；但**不应记为“写前校验已实现”**。
- **精确修法（二阶段；约 8 行）**：
  ```python
  want = SHA_FLAG_A_SECTOR
  cmd_dl = ("cd /tmp; (wget -q -O /tmp/flag-A.bin %(b)s/flag-A.bin 2>/dev/null || uclient-fetch -q -O /tmp/flag-A.bin %(b)s/flag-A.bin 2>/dev/null || "
            "LD_LIBRARY_PATH=/fhrom/lib /fhrom/bin/wget -q -O /tmp/flag-A.bin %(b)s/flag-A.bin); sha256sum /tmp/flag-A.bin") % {'b': base}
  via, out = run_cmd(cmd_dl)
  print('rollback precheck via %s:' % via); print(out.strip()[-300:])
  if via is None or want not in out:
      sys.exit('ABORT: flag-A.bin download/sha mismatch; flags untouched')
  cmd_wr = ("dd if=/tmp/flag-A.bin of=/dev/mtdblock1 bs=512 count=1 conv=notrunc 2>/dev/null; sync; "
            "dd if=/tmp/flag-A.bin of=/dev/mtdblock2 bs=512 count=1 conv=notrunc 2>/dev/null; sync; "
            "sha256sum /dev/mtd1ro /dev/mtd2ro")
  via2, out2 = run_cmd(cmd_wr)
  print('rollback write via %s:' % via2); print(out2.strip()[-600:])
  if via2 is None or out2.count(SHA_A_FLAG_FULL) < 2:
      sys.exit('ABORT: rollback verification failed (need both mtd1ro & mtd2ro sha == %s)' % SHA_A_FLAG_FULL[:16])
  ```
  （注意 `run_cmd` 现有语义：SSH `rc!=0` 会回落 telnet；若阶段 1 SSH 返回非 0（如 `sha256sum` 缺文件 rc=1），OpenWrt 无 telnet → `(None,'ERR')` → 安全 ABORT（flag 未动）；正常/坏文件（文件存在、rc=0）→ `via='ssh'`、`want not in out` → ABORT（flag 未动）✓。若要保留具体诊断，可把 `run_cmd` 的 SSH 条件改为 `if rc != 255: return 'ssh', out`（255=连接/认证失败才回落 telnet）。）
- 若不想改代码：接受现状亦可（P2；正常路径正确；最坏非变砖），但请把 runbook/交付说明里“写前校验”改为“写后校验”。

---

## 3. 其它文档残留（P3，不阻塞）

| # | 位置 | 现状 | 建议 |
|---|---|---|---|
| R1 | `boot_format.md:156/165` | 仍写“B 槽 telnet 后门/回写 flag 未知，需验证” | 更新为 addendum §1 的静态证据（B 的 `www/telnet` 同命令、`telnetd` 同 sha、`passwd.conf` 同哈希、`serviceMgr` 同 `f1ber@dm!n`/`tel_passwd`/`telsu`、brmac/`/fhconf` 共享；待 stockB 实测） |
| R2 | `flash_plan.md:75`（§7 步 4） | 未写 stock B `bootflag` 期望值；未写“回 A 后重跑 preflight” | 补：`/proc/driver/fhdrv_kdrv/bootflag` 应 `kernel    1 / rootfs    1 / app       0`（多空格；`postcheck` 已打印，勿用 `'kernel 1'` 精确子串）；§8 顺序已含重跑 preflight，可同步到 §7 |
| R3 | `flash_plan.md:3` | “只写 B 槽，A 槽原厂不动” | 与 §5 一致改为“A 槽镜像不写；flagA 仅作提交点改写” |
| R4 | `flash_plan.md:70` | 仅提 postcheck/rollback 自动开后门 | §1/§8 已列全；可统一为“任何 `x3_flash.py` 命令” |
| R5 | `x3_flash.py:2-11` docstring | 仍漏 `write-test`/`stockB` | 补两行（低） |
| R6 | `audit_4_addendum.md:75/140` | 记 `out/build/SHA256SUMS.txt` 为 5 项/433B（20:05 快照）；实际 20:07 已更新为 **6 项/522B**（含 `openwrt-sha256sums.txt`，`sha256sum -c` 6/6 OK；README/RE_X3 已写 6 项） | audit-4 侧注记（非实现问题）；不影响 |
| R7 | `RE_X3.md:12.3` | 提“`flash_plan.md` 末尾‘刷新记录’”目前不存在（未执行，标注“如已完成”） | 执行后补记；可接受 |

---

## 4. 本轮实测/复核记录

### 4.1 `preflight`（20:20，只读）→ **PREFLIGHT PASS**（18 项）
- 关键项：stock A（root=mtdblock5/bootflag=0）；5 个 mtd 名；mtdblock+mtdXro；flagA/flagB=28c910a5…；KernelA/RootfsA=e4df7f7d…/f9891045…；KernelB/RootfsB=c3aa8d8f…/4709c3f2…；**bootflag `kernel 0 / rootfs 0 / app 0`**（已扩为三项）；MemFree 226448；X3→host ping；HTTP test.txt。
- `local images OK: {'kern_fit': 3797428, 'kern_len': 3788603, 'rootfs_len': 4589270, 'rootfs_total': 4590154}`；sha `8a5cb502…`/`5924440d…`。

### 4.2 `postcheck`（只读，20:22–20:26）
- `--mode auto`：`auto-detect: port 23 open -> stock` → `port 23/80: OPEN` → 采集（cmdline/version/bootflag/mtd/`ip addr`/`sha256sum mtd1ro,mtd2ro`）→ `POSTCHECK stock: A slot (原厂 2024)` / `version: stock A 2024-04 kernel` → **EXIT=0**。未触发后门（23 已开）。
- `--mode stock`：同输出 → **EXIT=0**。`ip addr` 在 stock 老 busybox 正常输出（`link/ether`、`inet` 等）。
- `--mode openwrt`：未在 stock 上跑（会等 90s 后 exit 1，属预期）；用离线 mock 验证（见 4.3）。

### 4.3 离线 mock（不触设备；monkeypatch）
- postcheck auto/openwrt：合成 OpenWrt 输出（cmdline root=mtdblock9/bootflag=1、6.18.54、mtd9 RootfsB_Data、`ip addr` br-lan 192.168.1.13 + MAC、overlayfs/tmpfs、etc_writable、双 40e51ca7、phy0/1、dmesg mount_root 行）→ **8/8 PASS exit 0**；SSH rc=255 → 0/8 exit 1；cmdline 错 → 7/8 exit 1；etc_READONLY → 7/8 exit 1；flag 仍 A → 7/8 exit 1。
- rollback（G4）：正常 250e+2×28c9 → done；16B/多余字节 → 写后假 ABORT；坏文件 → 写后 mtd ABORT；命令内 dd 位于 sha 检查之前（见 §2）。

### 4.4 产物/设备状态（20:26）
- `out/` 与上轮一致：KernelB.pad `8a5cb502…`、RootfsB.pad `5924440d…`、KernelB.bin `97c89e51…`、RootfsB.bin `96203021…`、root.squashfs `daf2f3ad…`（4,589,270）、Image `a7814940…`、dtb `8bf2d220…`、flag-A/B `250e4347…`/`c5f38437…`；`out/SHA256SUMS.txt` 6/6 OK；`out/build/SHA256SUMS.txt`（6 项，含 openwrt-sha256sums.txt）6/6 OK；`out/说明.txt` 存在（20:07）。
- 设备：`root=/dev/mtdblock5`、`bootflag=0`；`kernel    0 / rootfs    0 / app       0`；mtd1ro=mtd2ro=`28c910a5…`；mtd3ro/mtd6ro=`e4df7f7d…`/`f9891045…`；mtd7ro/mtd10ro=`c3aa8d8f…`/`4709c3f2…`；`telnetd` PID 5736；uptime 13925s（会话期间无重启）→ **原厂 A、flag 双 A、A/B 槽 stock 未变**。
- 本轮未触发后门（telnet 一直开着；未调 `enable_telnet`）；未写任何设备存储。

### 4.5 审核文件
- `reports/audit_4_addendum.md`（20:05）：重建产物独立复算 91/91 PASS；P1-1/P1-2/P1-3 关闭；其 P1-A/P1-B 即 G1/G1'，已由实现方修复；`audit_5_addendum.md` 的 G1–G6 对应本轮。
- `RE_X3.md §12`、`README.md` 已更新闭环；`out/build/SHA256SUMS.txt` 6 项（与 README/RE_X3 一致）。

---

## 5. 最终 go/no-go 与上机前检查单

### 5.1 结论
- **stockB 演练：GO。**
- **flash：GO。**
- 唯一未按声称落地：**G4**（P2，非阻塞；正常回退路径正确；最坏坏文件→两 flag 无效→U-Boot 回 A，可恢复）。建议在 stockB 前按 §2 修（二阶段/内联门禁，约 8 行），或至少把“写前校验”改口径为“写后校验”；不影响 GO。
- 文档残留 R1–R7 为 P3，可并行补。

### 5.2 执行顺序（与 `flash_plan.md §7/§8` 一致）
1. 用户逐条确认 `flash_plan.md §8` 并勾选范围（□仅 stockB / □stockB+flash）。（建议先按 §2 修 G4；顺手补 R1/R2。）
2. `preflight` → 18 项 PASS。
3. `write-test`（可选；只动 B 尾部块并恢复；当前 B stock）。
4. `stage1-flag --reboot` → 等 60–90s → `postcheck --mode stock`（自动开后门）→ 仍 A（root=mtdblock5、`kernel    0`、2024-04 内核）；flagA=A/flagB=B（mtd1ro=28c9、mtd2ro=40e5）。⚠ 此时 `preflight` 的 `flagB==A` 预期 FAIL。
5. `stockB --reboot` → 等 60–90s → `postcheck --mode stock`（自动开后门）→ `root=/dev/mtdblock9`、`bootflag=1`、`kernel    1 / rootfs    1 / app       0`、`4.4.115 … 2023`、Web/telnet 可达；`POSTCHECK stock: B slot (原厂 2023 或自定义)` + `version: stock B 2023-06 kernel`，exit 0。
6. `rollback --reboot`（telnet 自动开后门；512B；双 mtd sha=28c9；G4 修后写前校验 flag-A.bin=250e）→ 等 60–90s → `postcheck --mode stock` → `A slot (原厂 2024)`、`mtd1ro=mtd2ro=28c9`。
7. **重跑 `preflight`** → 18 项 PASS（flagA=flagB=A、A/B 槽 stock）→ 进入 flash。
8. `flash --reboot` → 等 60–90s → **`postcheck --mode openwrt`**（auto 也可，但显式更稳）→ 期望 `POSTCHECK PASS (8/8)`、exit 0；人工再核对 dmesg/overlay/WiFi（`ip addr`/`ifconfig` 看 br-lan 192.168.1.13；`wifi config && wifi up` 配 AP）。
9. 回 A：`rollback`（SSH 优先；OpenWrt 无 telnet）→ `--reboot` → `postcheck --mode stock` + 重跑 `preflight`。

### 5.3 残余未实测（只能上机验证）
1. 原厂 B 实机启动/Web/后门/telnet/`bootflag` 输出/B 下 `rollback` 实际执行（静态证据强，见 addendum §1）。
2. OpenWrt 首启：ramoverlay、`/etc` 可写、br-lan 192.168.1.13、SSH key、`mtd1ro/2ro`、`mtdblock1/2`、wpad/WiFi probe。
3. 后门 closed→open 的脚本路径（URL/body/重连已实测；历史已证后门可拉起 telnetd；首次真实 closed 场景在 stage1-flag 重启后）。
4. OpenWrt 内 `wget`→uclient-fetch + mtdblock1/2 512B 写 + mtd1ro/2ro 读回。
5. 整 5MiB/28MiB 连续写耗时/失败/断电/坏块。
6. `postcheck --mode openwrt` 实机输出（离线 mock 已过）。

---

## 6. 状态声明

- 本轮**未写任何 flash/mtdblock/flag、未 reboot、未改配置、未上传/下载镜像到设备、未用 REA MCP、未改任何既有文件**（仅新增本文件）。
- 设备侧仅只读：`preflight`、`postcheck --mode auto`、`postcheck --mode stock`、RootShell `cat/ps/sha256sum/uptime`；未触发后门（telnet 已开）。
- 设备最终状态：原厂 A（`root=/dev/mtdblock5`、`bootflag=0`）、flag 双 A（`28c910a5…`）、A 槽 stock（`e4df7f7d…`/`f9891045…`）、B 槽 stock（`c3aa8d8f…`/`4709c3f2…`）。
