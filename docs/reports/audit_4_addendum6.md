# audit_4 增补 6（M2 收尾复核：N1–N6/B5 修复确认 + postcheck 16 项静态/mock 验证 + 最终 GO/NO-GO）

> 审核员：audit-4（独立）。时间：2026-12-30 22:07–22:15（Asia/Shanghai）；快照 22:14。
> 范围：`out/说明.txt`、`reports/{README,flash_plan,M2_M3_plan,port_build,flash_exec_log}.md`、`RE_X3.md`、`tools/x3_flash.py`（22:05，32,680B）、`tools/*`、`out/`（未变，21:40）。约束：**只读、未写设备**；设备侧仅只读：端口探测、`postcheck --mode auto`（stock A；23 已开→未触发 `enable_telnet`、无状态变更）；本地 mock HTTP + monkeypatch 验证 postcheck 代码。未改任何既有文件（仅新增本文件）。

---

## 0. 结论

| 项 | 结论 |
|---|---|
| **N1 文档值** | **PASS**。`HDR2 total 0x39f2fc`/`CRC 0xecc1eb5f`/`FIT total 0x39f1fc`/`kernel@1 data@0x1f4c`/`B tclinux_info [0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52]` 已写入 `README:26,31`、`RE_X3:139-141`、`flash_plan:101`、`out/说明.txt:13`；`KernelB.bin 3,797,756B` 见 `flash_plan:101`。旧值（`0x39f1b4/0x1f04/0x39f2b4/0x0213d7d9`）当前仅出现在**历史描述**：`M2_M3_plan:7`（B 槽旧 WiFi 版 `…0x39f1b4,0x1f04,…,0x4607d6`，正确）与 `flash_exec_log:45,50`（旧 WiFi 构建记录，正确）。实跑 `x3_verify_out.py`：**PASS**，`B tclinux_info five: ['0x39f1fc','0x1f4c','0x39cf3b','0xcc','0x4e3a52']`。 |
| **postcheck 16 项** | **PASS（静态 + mock 端到端）**。`openwrt` 分支 `c('` 计数 **16**（8 基础 + `mtd rootfs_data` + `persistent overlay` + `cmdline tclinux_info B (M2)` + 5 Web/登录：HTTP 页、ubus root、本机 GET `/`、ubus admin、HTTP 表单登录）；`py_compile` 全 OK；死 `except` 已删；`M2_TCLINUX` 与真实值一致；env `X3_ROOT_PW`/`X3_ADMIN_PW` 生效（`OPENWRT_ROOT_PW`/`OPENWRT_ADMIN_PW` 模块常量，import 时读取）。**mock 测试（用真实 `x3_flash.postcheck(openwrt)` 代码 + 假 SSH + 本地 mock LuCI（http_proxy）+ 假 `tcp_open`）**：正例 **`POSTCHECK PASS (16/16)`、EXIT 0**（含 302+cookie→200、`cookies=1`、`status=200 len=3293`、`/`=200、`/cgi-bin/luci/`=403+`X-LuCI-Login-Required: yes`）；负例：旧 tclinux+坏 admin → `FAIL tclinux_info`、`FAIL admin ubus`、`FAIL (14/16)`、EXIT 1；overlay 不就绪 → 轮询约 80s 后 `overlay ready: NO`、`FAIL persistent overlay (mount=tmpfs/ramoverlay)`、EXIT 1。`postcheck --mode auto` 在 stock A 实测仍 `auto-detect: port 23 open -> stock`、`POSTCHECK stock: A slot`、rc=0。 |
| **文档/口径** | 大部分已按 N2/N4/N5/N6/P2-2/P2-4 修（见 §3）；**残留均为 P2/P3 文字项，无阻塞**：`RE_X3:150` 已知事项仍写 M1 的 tmpfs/99 每次重设/OBSS 回退 20MHz；"硬件 PPE 仅在路由/NAT 模式生效"（说明:17、flash_plan:103、M2_M3_plan:14）表述偏乐观（实际当前 M2 **任何模式**硬件 PPE 都不生效，需 M3 驱动/设备适配）；`M2_M3_plan:14` 验收列仍"证 hw offload"；`README:4` 仍是 21:45"待审/待刷"；`flash_plan:114` 授权范围写"刷 OpenWrt M1"；`port_build:58` 仍只写 M1 的 2.4G 回退 20MHz（未注 M2 noscan 待验）；`uflash.py` **不存在**（见 §4）。 |
| **M2 刷前阻塞项** | **无**。产物未变（`out/` 21:40；`x3_verify_out.py` 再跑 PASS；`out/SHA256SUMS` 6 项/`build` 7 项/`bin` 7 项与前一致）；设备 stock A（22 关/23·80·443 开；flag 双 A；B=旧 WiFi 版 `568b3ece/300133fd`）。 |
| **最终判定** | **M2 GO（可刷）**。`flash --reboot` 前建议顺手改 §3 的 P2/P3 文字（尤其 `RE_X3:150` 与 PPE 措辞；非阻塞）；主机 `:9010` 现未监听（22:07 实测 closed）→ 先起服务提供新 `out/`（`KernelB.pad 45b80f88…`/`RootfsB.pad 4eb1af15…`/flags/SHA256SUMS；`flash` 逐文件 sha 比对）；刷后 `postcheck --mode openwrt` 期望 **16/16**（若 overlay 未就绪会等待约 80s 并正确 FAIL `persistent overlay`），再二次重启复验。 |

---

## 1. ① 文档值/口径逐项核对

### 1.1 N1 数值（已修，逐处确认）
| 位置 | 内容（抽验） | 结论 |
|---|---|---|
| `README:26` | `HDR2 total 0x39f2fc、CRC 0xecc1eb5f、rootfs_len 0x4e3a52；FIT total 0x39f1fc、lzma len 0x39cf3b、kernel@1 data@0x1f4c（dtb 7,576→7,648 使 FIT 偏移 +0x48）…dtb 53e5131e… 7,648B` | ✅ |
| `README:31` | `B tclinux_info = 0x39f1fc,0x1f4c,0x39cf3b,0x4e3a52`…（`0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52`） | ✅ |
| `RE_X3:139-141` | rootfs 5,126,738 `30b0a1c9…`；dtb 7,648 `53e5131e…`；out `KernelB.bin 546c2832…`/pads；`B tclinux_info = 0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52`；HDR2 total `0x39f2…`/CRC… | ✅ |
| `flash_plan:101` | `KernelB.bin 3,797,756B 546c2832…`；`B tclinux_info [0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52]`（HDR2 total 0x39f2fc/CRC 0xecc1eb5f/FIT 0x39f1fc/kernel@1 0x1f4c） | ✅ |
| `out/说明.txt:13` | rootfs/pads/`tclinux_info B 五元组 [0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52]`（HDR2 total 0x39f2fc/CRC 0xecc1eb5f；FIT 0x39f1fc；kernel@1 0x1f4c） | ✅ |
| `M2_M3_plan` | 无 M2 KernelB 数值；`M2_M3_plan:7` 的 `0x39f1b4,0x1f04,…,0x4607d6` 是**旧 B 槽 WiFi 版**历史值（正确） | ✅（历史） |
| `flash_exec_log:45,50` | 旧 WiFi 构建/上机记录（`0x39f1b4/0x1f04/0x4607d6`） | ✅（历史） |
- **`x3_verify_out.py` 复跑**：`PASS`；`KernelB: HDR2 total=0x39f2fc crc=0xecc1eb5f fit_total=0x39f1fc koff=0x1f4c klen=0x39cf3b image=12634080`；`B tclinux_info five: ['0x39f1fc','0x1f4c','0x39cf3b','0xcc','0x4e3a52']`。
- 小项（P3，可选）：`README:26`/`RE_X3:140`/`out/说明:13` 未字面写 `KernelB.bin 3,797,756 B`（`HDR2 total 0x39f2fc` 等价且已写；`flash_plan:101` 有字面值）。如需统一可加一句。

### 1.2 N2/N4/N5/N6/P2-2/P2-4 口径（已修项）
- `out/说明.txt`：已上机=上一版（旧 WiFi `3b3888d4…`，8/8）；M2 `30b0a1c9…` 未刷；M2 说明含"重刷 RootfsB.pad 清空 overlay"、"不要用 LuCI 固件刷写页"、"回退 rollback 或串口"、"登录：用户名 admin/change-me-wifi（或 root/f1ber）；登录页默认预填 root，用 admin 需手改用户名；Router Password 只改 root 不改 admin"；flow offload："AP/桥接无 forward→无 flow 绑定，硬件 PPE 仅在路由/NAT 模式生效；WiFi offload 需 M3"（PPE 措辞见 §3）。✅
- `flash_plan:3/5`：状态=原厂 A 槽/待刷；M2 重要=overlay 清空/勿用 LuCI 固件页/rollback 不清；§7.6（:99-106）：16/16、overlay 等待（写"最多 75s"→实际约 80s，见 §3）、`nft` 预期（flowtable+flow add、AP 无 flow/无 PPE）、登录提示（admin/change-me-wifi、默认 root、Router Password 只改 root）、二次重启 16/16；§8（:111-114）：持久 overlay、重刷清空 overlay/勿用固件页/rollback 不清、HTTP 明文、改 root 只影响 root。✅（`§8:114` "刷 OpenWrt M1" 标签待改 M2，P3）
- `M2_M3_plan:7`：已改"当前原厂 A 槽；B=旧 WiFi 版 `3b3888d4…`/`568b3ece…`/`300133fd…`（tclinux B 旧值）；M2 已建、审（audit-4 78/78 PASS；audit-5 条件 GO）、N1–N6/B5 已修、待刷" ✅；`:14` 标题改"配置/软件 flowtable；硬件 PPE 待路由模式/M3 验"；`:16/:17` M2-4 iperf3/M2-5 thermal 标"→ M3"；`:33` 仍列"3. PPE flow offload（M2-2）"（在"没做的"清单，建议改"PPE 硬件 offload（M3）"，P3）。
- `port_build`：22:08 已更新——`:26/:27` 13 分区 mtd0..mtd12（M1=12；M2 加 rootfs_data、config mtd11→mtd12；stock A 视图不变）；`:37` M1=tmpfs / M2=显式 rootfs_data+JFFS2；`:51` rootfs 5,126,738/`30b0a1c9…`；`:57` M2 持久 overlay（不再方案 C）；`:58` WiFi 仍只写 M1 的"2.4G 因邻频 OBSS 回退 20MHz"→建议补"M2 noscan 后预期 40MHz（待验）"（P3）。
- `README:4/38/47`：`:47` M2 段已含 16 项与 M2 值；`:4` 仍"结论时间 21:45…已构建待审/待刷"、`:38` 未列 addendum5/6（P3）。

---

## 2. ② postcheck 16 项（`tools/x3_flash.py` 22:05）静态 + mock 验证

### 2.1 代码核对（行号以 22:05 版为准）
- 常量：`OPENWRT_ROOT_PW = os.environ.get('X3_ROOT_PW', 'f1ber@dm!n334450')`、`OPENWRT_ADMIN_PW = os.environ.get('X3_ADMIN_PW', 'change-me-wifi')`（:34-35）；`M2_TCLINUX = '0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52'`（:36，与独立复算/`x3_verify_out.py` 一致）。
- `auto`：`wait_any([22,23,80])`→`p==22` 即 openwrt，否则 stock（:376-380）✓。
- `openwrt`：`wait_any([22],90)` → `sh(cmd,t=60)`（ssh，返回 `(rc, stdout+stderr)`）；**overlay 轮询** `for i in range(38): grep -q "overlayfs:/overlay" /proc/mounts && grep -q jffs2 /proc/mounts && echo OVERLAY_READY`，命中即 break，否则 `sleep 2`（:389-400）✓；随后统一 `cmd` 采集（含 `/proc/mtd`、`/proc/mounts | grep -E 'overlay|/rom|/tmp/root|squashfs|jffs2'`、`etc_writable`、flags、MAC、dmesg）；`rc,out=sh(cmd,60)`。
- 16 项（:`c('` 实际计数=16）：SSH reachable / cmdline root=mtdblock9+bootflag=1 / kernel 6.18 / mtd9 RootfsB_Data / **mtd rootfs_data**（`'rootfs_data' in out`，来自 `/proc/mtd`）/ br-lan / **persistent overlay**（`'overlayfs:/overlay' in out and 'jffs2' in out`，detail 区分 `overlayfs:/overlay+jffs2` vs `tmpfs/ramoverlay`）/ **etc writable (overlay)** / mtd1ro+2ro B-flag sha（≥2 次 `40e51ca7…`）/ mac / **cmdline tclinux_info B (M2)**（`M2_TCLINUX in out`，`/proc/cmdline` 子串）/ **HTTP 80 LuCI page**（`_http('/')` 200+luci；`_http('/cgi-bin/luci/')` 403+`x-luci-login-required: yes`+body luci/`luci_username`）/ **ubus root** / **uhttpd local GET /**（`wget -O /tmp/_luci_pc.html http://127.0.0.1/`→`grep -oi luci`，重试 4×）/ **ubus admin** / **HTTP 表单登录**（CookieJar+opener；POST `luci_username=admin&luci_password=…`→跟随 302；`st==200 & len>1000 & ('luci' in body.lower() or 'admin' in body.lower())`；重试 4×）。
- retry：`_http` 5×2s（`HTTPError` 立即返回 code/headers/body；其他异常重试）；`_ubus` 4×2s（SSH `ubus call session login` + `grep -o ubus_rpc_session`）；本机 `wget` 4×2s；HTTP 表单 4×2s；`wait_any([80],30)` 在 Web 检查前 ✓。
- 死 `except` 已删（原 451-452 重复分支不存在）；`uflash.py`：**工作区与 /tmp 均未找到**（`find … -name '*uflash*'` 空）；已对 `tools/{x3_flash,x3_verify_out,x3_image_pack,x3_bench}.py` 全部 `python3 -m py_compile` → **OK**。

### 2.2 本地 mock 验证（测试真实 `postcheck` 代码）
- 方法：`/tmp/audit4/mock_luci.py`（本地 HTTP 模拟：`/`=200 index 含 LuCI；`/cgi-bin/luci/` 无 cookie=403+`X-LuCI-Login-Required: yes`+登录页含 `luci_username`；POST admin/change-me-wifi=302 `Location:/cgi-bin/luci/`+`Set-Cookie: sysauth_http=deadbeef; path=/cgi-bin/luci/; SameSite=strict; HttpOnly`；带 cookie GET=200 概览页 3,293B 含 `LuCI`/`admin`；错口令=403 登录页）+ `/tmp/audit4/mock_postcheck.py`（`http_proxy=http://127.0.0.1:18080` 让 urllib 的 `urlopen`/`build_opener` 走 mock；monkeypatch `x3_flash.tcp_open`→True、`x3_flash.subprocess.run`→按远端命令返回假 SSH 结果；**直接调用 `x3_flash.postcheck(A(mode='openwrt'))`**）。
- 正例：**16/16 PASS，EXIT 0**；关键行：`/`=200(LuCI=True)、`/cgi-bin/luci/`=403(hdr=yes loginpage=True)、`HTTP form login status=200 len=3293 cookies=1`、`mtd rootfs_data`/`persistent overlay mount=overlayfs:/overlay+jffs2`/`tclinux_info` 全 PASS。
- 负例 A（旧 tclinux `0x39f1b4,0x1f04,…` + admin ubus 失败）：`FAIL cmdline tclinux_info B (M2)`、`FAIL LuCI login (ubus session admin/change-me-wifi)`、`FAIL (14/16)`、EXIT 1（mock 的 HTTP 表单服务独立于 `MOCK_BADADMIN`，故表单仍 PASS；真实环境 admin 错则 ubus 与表单会同时失败）。
- 负例 B（overlay 不就绪）：轮询约 80s → `overlay ready: NO (timeout; maybe first-boot jffs2 still switching)`；`FAIL persistent overlay (mount=tmpfs/ramoverlay)`、`FAIL (14/16)`、EXIT 1（mock 把本机 wget 与 overlay 耦合，故 local GET 也 FAIL；真实中 uhttpd 独立，应仅 persistent overlay FAIL）。
- `postcheck --mode auto`（stock A，只读实测）：`auto-detect: port 23 open -> stock` → `port 23/80: OPEN` → `POSTCHECK stock: A slot (原厂 2024)` / `version: stock A 2024-04 kernel`、rc=0（23 已开→未调 `enable_telnet`；无设备状态变更）。
- 结论：overlay 等待循环、`sh()` 返回码、403+header、POST 字段/cookie/302→200、`len>1000`/`luci` 判据、各 retry、env 口令、`M2_TCLINUX` 字符串、死 except 清理均**符合预期**。

### 2.3 postcheck 残留（P3，非阻塞）
1. `sh()`（:390-393）与 `_ubus()`（:445-455）的 `subprocess.run(..., timeout=…)` 未捕获 `TimeoutExpired`/`OSError`（audit-5 B6 的该项未做）：SSH 挂起/超时会抛 traceback 直接退出（exit 1，非假通过）并跳过后续项；建议 `try/except` 返回 `rc=255` 文本。
2. overlay 最坏等待：38×2s sleep=76s + SSH 开销 ≈ 80–90s（`flash_plan:102` 写"最多 75s"；建议改"约 80–90s"）。
3. env 口令含 `'`/`"`/`&`/空格会破坏远端 shell/JSON（`_ubus` 双引号内单引号）与表单编码（`luci_password=%s` 未 urlencode）；默认口令安全；文档如提示 `X3_ROOT_PW/X3_ADMIN_PW` 应注明"仅字母数字/正常口令，特殊字符需留意"（或改 urlencode + 安全转义）。
4. `etc/_wtest` 仍每次在 `/etc` 创建再删（写一次 JFFS2；无害）；`postcheck` 每次创建 root/admin 两个 ubus session（3600s 过期；无害）；`len>1000` 为模板体积估算（mock 3,293B；真实概览页预期>1KB；若异常调小阈值）。
5. `OPENWRT_*_PW` 在 import 时读 env：须在启动脚本前设 `X3_ROOT_PW`/`X3_ADMIN_PW`（`flash_plan` 可注明）。

---

## 3. 文档/口径残留清单（P2/P3；均非刷写阻塞）

| 编号 | 级 | 位置 | 问题 | 建议改法 |
|---|---|---|---|---|
| **R1** | **P2（文档自相矛盾）** | `RE_X3:150`（§12.3 已知事项） | 仍写 M1 口径："方案 A `/etc` 为 tmpfs overlay（仅 squashfs 文件持久）；IP/口令由 99_x3_setup **每次重设**；2.4G 因邻频 OBSS **回退 20MHz**；M1 不含 WED/NPU/PPE flowtable"——与 M2（JFFS2 持久、99 仅首启、root 改密持久、noscan 期望 HE40、flowtable 配置）矛盾 | 改为 M2："M2 起 `/etc` 为 JFFS2 持久 overlay（rootfs_data）；99_x3_setup 仅首启执行；root 改密持久；2.4G noscan 期望 40MHz（待验）；flowtable 配置就绪、AP/桥接无 flow、硬件 PPE 未启用（M3）；`/fhconf` 未动；尾部 16MB 未备份"；或标注"M1 时期；M2 见 §12.1" |
| **R2** | P2（口径偏乐观） | `out/说明:17`、`flash_plan:103`、`M2_M3_plan:14`（标题/验收列） | ① "硬件 PPE **仅在路由/NAT 模式生效**"——不准确：当前 M2 即使路由模式，flowtable 设备（DSA slave/AP）无 `ndo_setup_tc`/indr、`airoha_eth` FT 仅自身 GDM（`eth0` 不在设备表）→ **硬件 PPE offload 任何模式都不生效**（需 M3 驱动/设备适配；软件 flowtable 在路由 forward 可用）；② `M2_M3_plan:14` 验收列仍"`/sys/kernel/debug/ppe/bind`… 或 `dmesg`/`nft -s` **证 hw offload**"与标题"待…/M3 验"不一致 | 统一为："M2 = flowtable/flow add 配置就绪 + 软件 flowtable；AP/桥接无 L3 forward → 0 flow；**硬件 PPE offload 当前未启用（路由模式亦然；需 M3 驱动/flowtable 设备适配 + 路由/NAT 实测）**；M3 验收列改为实际记录（flowtable/flags/flow add 存在、0 flow、`/sys/kernel/debug/ppe` 无绑定、`logread` 有无 fallback）" |
| **R3** | P3 | `README:4,38` | 结论时间 21:45、"已构建待审/待刷"；audit 列表未含 addendum5/6 | 更新为"22:0x 终审：audit-4 78/78 + addendum6、audit-5 addendum4：M2 PASS/GO，待刷"；列 `audit_4_addendum5/6` |
| **R4** | P3 | `flash_plan:114`（§8 授权范围） | "覆盖 B 槽刷 OpenWrt **M1**"（应为 M2） | 改"刷 OpenWrt M2"；§8 可加"重刷清空 overlay"已在 :111 有 ✓ |
| **R5** | P3 | `port_build:58` | WiFi 只写 M1"2.4G 因邻频 OBSS 回退 20MHz" | 补"M2 加 `noscan='1'` 后预期保持 40MHz（HE40，待真机 `iw dev phy0-ap0 info` 验；若异常可 `noscan=0` 回退）" |
| **R6** | P3 | `M2_M3_plan:33` | "3. PPE flow offload（M2-2）" 列在"没做的" | 改"3. PPE 硬件 offload（M2-2 配置已就绪/软件 flowtable；硬件 M3）" |
| **R7** | P3 | `README:26`/`RE_X3:140`/`说明:13` | 字面 `KernelB.bin 3,797,756 B` 仅 `flash_plan:101` 有（其余以 `HDR2 total 0x39f2fc` 表达） | 可选补 "3,797,756 B" |
| **R8** | P3 | `tools/x3_flash.py` §2.3 的 1/3/5；`flash_plan:102` "最多 75s" | 见 §2.3 | 可选：`sh`/`_ubus` try/except；env 口令说明；"约 80–90s" |
| — | — | `flash_exec_log` | 无 M2 节（旧记录 20:51）；`out/说明` 已写"M2 待刷" ✓ | 刷后补 §6（实测 tclinux_info、mtd、mount、admin POST、noscan、flowtable、二次重启、16/16）——**预期如此，不阻塞** |
| — | — | `uflash.py` | 未找到该文件（`ai/` 深度 2 与 `/tmp` 均无；`tools/` 只有 x3_flash/x3_image_pack/x3_verify_out/x3_bench） | 若指 `x3_flash.py`：已 `py_compile` OK；若另有 `uflash.py` 请给路径我再核 |

---

## 4. ③ M2 刷前阻塞项 / 刷写路径

- **阻塞项：无**。产物自 addendum5 未变：`KernelB.pad 45b80f88…`、`RootfsB.pad 4eb1af15…`、`root.squashfs 30b0a1c9…`、dtb `53e5131e…`、`KernelB.bin 546c2832…`；`out/SHA256SUMS` 6 项、`out/build/SHA256SUMS` 7 项、`bin/sha256sums` 7 项此前已实算通过；`x3_verify_out.py` 本次复跑 PASS；`out/build/SHA256SUMS.txt`、`out/build/wireless.x3.conf` 等未变。
- 设备（22:07 只读）：22 关、23/80/443 开 → stock A；flag 双 A；B=`568b3ece…`/`300133fd…`（旧 WiFi 版）；`postcheck --mode auto` → stock A rc=0。
- **主机 `:9010` 现未监听**（22:07 实测 closed）→ `flash` 前先起服务提供 `out/`（`KernelB.pad`、`RootfsB.pad`、`flag-B.bin`、`flag-A.bin`，sha 同 `out/SHA256SUMS`）；`flash` 会逐文件 sha 比对。
- 操作：当前已是 stock A → **直接** `python3 tools/x3_flash.py flash --outdir out --port 9010 --reboot`（不要 `preflight` 全 PASS/`stockB`/`write-test`；B 旧 custom → preflight 2 项 B-stock 预期 FAIL）；等 ~75–90s → `postcheck --mode openwrt`（首启 overlay 切换，脚本轮询 wait ≤~80–90s；+HTTP/ubus/表单重试）→ 期望 **16/16**；再二次重启 `postcheck --mode openwrt` 16/16 + Web/无线/overlay 保留 + `grep -c "username 'admin'" /etc/config/rpcd`=1 + `/etc/_p` 仍在。
- 失败处理：同前（写失败在 flag 前中止→仍在 A；B 起不来→`rollback`/串口；A 镜像不写）。

---

## 5. 未核 / 限制

1. 未重刷、未写设备；M2 真机行为（overlay 首启、admin POST、noscan 40MHz、`tclinux_info` 实测、flowtable 实际）仍待刷后验证；本次 mock 是**本地模拟**（3,293B 概览页、cookie `deadbeef`、302→`/cgi-bin/luci/`），非真实 LuCI 渲染；真实 `len>1000`/重定向路径以实测为准。
2. 未逐一重读全部文档正文（抽查 N1 值、关键口径、`§7.6`/`§8`/`说明`/`M2_M3_plan:7/14/16/17`/`port_build:26/27/37/51/57/58`/`RE_X3:139-141,150`）；`port_build` 其余段落、`benchmark.md`、`m3_port_notes.md` 未核。
3. `uflash.py` 未找到（见 §3）。
4. `sh`/`_ubus` 超时路径仅静态判断未触发；env 口令特殊字符未测。
5. 快照 22:14；若此后改文档/脚本，以新快照为准。

---

## 6. 最终判定

**M2 GO（可刷）。** N1 数值已全对（旧值仅历史描述）；postcheck 16 项静态与 mock 端到端均 PASS（正例 16/16 EXIT 0；旧 tclinux/坏 admin/overlay 不就绪均正确 FAIL 且 exit 1）；`auto` 在 stock A 正常；产物未变且校验 PASS；**无刷前阻塞项**。剩余均为 P2/P3 文档/健壮性残留（R1 `RE_X3:150` 最值得顺手改；R2 PPE 口径；R3/R4/R5/R6 小改；`sh`/`_ubus` try/except 可选）。刷前起 `:9010` → `flash --reboot` → `postcheck --mode openwrt` 16/16 → 二次重启复验；刷后补 `flash_exec_log §6` 与 `out/说明`「已上机」。
