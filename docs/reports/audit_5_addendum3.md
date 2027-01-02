# audit_5 增量审核（addendum3）：LuCI / Web 管理后台（postcheck 3 项 + 门禁/安全/首启 + 重刷 go/no-go）

> 审核人：audit-5（独立审核员，不参与实现）。时间：2026-12-30 21:15–21:55（Asia/Shanghai）。
> 范围：`tools/x3_flash.py`（21:14 版，postcheck 11 项）、`out/` 新 LuCI 产物（21:14）、`out/build/`（21:14，build5/6）、`/tmp/audit4/`（audit-4 新 rootfs 解包 `rootfs4`/`new4.list`/`final_check4.py`）、`reports/flash_plan.md`/`README.md`/`RE_X3.md`/`flash_exec_log.md`/`port_build.md`/`out/说明.txt`、`x4-re/x3_dump/`、`/tmp/x3-ref/openwrt`（只读：uhttpd/rpcd/LuCI/ucode 源码与 rootfs 文件）、设备只读实测。
> 约束遵守：**未写设备、未 reboot、未改配置、未上传/下载镜像、未用 REA MCP、未改任何既有文件**（仅新增本文件）。设备侧只读：SSH 查询、`postcheck --mode auto`（旧镜像上会 `touch /etc/_wtest`+`rm`、`/tmp/_luci_pc.html`+`rm`、`ubus call session login`（旧镜像无 rpcd → `Not found`），无配置/持久改动）；另在主机做 403 行为 mock（本地临时 HTTP server）。
> 说明：audit-4 对新 LuCI 产物的独立复核（`/tmp/audit4/final_check4.py`，我本轮实跑 **95 PASS / 0 FAIL**；`rootfs4` 解包）**尚未落盘 `reports/`**（无 `audit_4_addendum4.md`）——建议 audit-4 补落盘（§5）。

---

## 0. 结论先行

### 0.1 关键发现（3 个 postcheck 新问题 + 1 个需求未落地）

| # | 级别 | 位置 | 问题（已独立核实） | 修复 |
|---|---|---|---|---|
| **B1** | **P0（"验收 11/11"必挂）** | `x3_flash.py:409-416` | **LuCI 未登录 GET `/cgi-bin/luci/` 返回 403（不是 200）**，带 `X-LuCI-Login-Required: yes` + 登录页 HTML。`urllib.request.urlopen` 对 403 抛 `HTTPError` → 被 `except` → `HTTP 80 LuCI page` **FAIL**；即便不抛，`web_ok = st == 200 and ...` 也 False。证据：`dispatcher.uc:1017-1018`（`http.status(403,'Forbidden')` + `X-LuCI-Login-Required`；`resolve_firstchild`@622/`resolve_page`@677 推得 `ctx.auth=admin auth{login:true}`）+ 渲染 `sysauth`；`http.uc:484,544` 输出 `Status: 403 Forbidden`；uhttpd `proc.c:209` 按 `Status:` 回 403；本地 403 mock：`urlopen` 抛 `HTTPError 403`，`e.code=403`、`X-LuCI-Login-Required: yes`、body 可读（645B 含 luci）。**新镜像实测将显示 9/11、exit 1**（`--mode openwrt`） | 接受 403：用 `HTTPError` 捕获读 body/headers；`web_ok = st in (200,403) and len(page)>500 and 'luci' in page.lower() and (st==200 or hdr.get('X-LuCI-Login-Required','').lower()=='yes')`；另可单独探测 `/`（200 index，"LuCI"）。建议同时做一次"真实登录 POST"（见 §2.3） |
| **B2** | **P0（"验收 11/11"必挂）** | `x3_flash.py:414-418` | **`wget -q -O /tmp/_luci_pc.html http://127.0.0.1/cgi-bin/luci/` 在 403 下不写 body**：uclient-fetch 仅 200/204/206 打开输出文件（`uclient-fetch.c:226-281`，default → `HTTP error 403`、`error_ret=8`、不落盘）；文件不存在 → `grep -o LuCI` 失败 → `uhttpd local GET /cgi-bin/luci/` **FAIL**。旧镜像实测该 URL 连接被拒（FAIL）属预期，但新镜像同样 FAIL | 改探测 **200 资源**：`wget -q -O - http://127.0.0.1/ 2>/dev/null | grep -o LuCI | head -1`（`/www/index.html` 200、664B、含 `LuCI - Lua Configuration Interface`）或 `/luci-static/resources/luci.js`；`-O -` 输出 stdout（uclient-fetch 支持），无需临时文件/清理。或保留 URL 但用 `ubus call`/手工 curl 验证 403 |
| **B3** | **P1（auto/默认 postcheck 必失败）** | `x3_flash.py:370-378` | **LuCI 镜像使 80 端口开放 → auto 误判为 stock**：`auto` 先 `wait_any([22,23,80])`（p=22）→ 条件 `p == 22 and not tcp_open(23) and not tcp_open(80)` 因 **80 开** 为 False → `mode='stock'`；stock 分支 `wait_any([23,80])`→80；`enable_telnet()` GET `http://192.168.1.13/telnet?...` → uhttpd 404；`X3()` telnet 23 关闭重试 5 次（~20-25s）→ `POSTCHECK stock: cannot connect` → exit 1。**`postcheck`（默认 auto）在 LuCI 镜像上必失败**；runbook 已写"必须显式 `--mode openwrt`"，但 auto/默认仍坏 | 判断只看 22/23：`if tcp_open('192.168.1.13', 22, 2) and not tcp_open('192.168.1.13', 23, 2): openwrt else stock`（stock 从无 22；OpenWrt 有 22 无 23；80 无关）。或 auto 先试 SSH 再判。同时 `flash_plan` line 40/87 的"22 开且 23/80 关"描述同步改 |
| **B4** | **P1（用户需求未落地；不改镜像不满足）** | `rootfs4/etc/config/rpcd`、`99_x3_setup` | **当前 LuCI 镜像 Web 登录 = `root` / `f1ber@dm!n334450`**；`/etc/config/rpcd` 仅 `config login root`；`admin` 不存在、`change-me-wifi` 未设置。用户要求"Web 密码 change-me-wifi"**当前不满足**；且 M1 tmpfs overlay 下**在 LuCI 里改密码/改 WiFi/改防火墙重启即丢**（99_x3_setup 每次启动重设 root hash；wireless 来自 squashfs）→ 必须**烘入镜像**（再 rebuild/repack）或向用户明确改为 root/f1ber | 见 §4 方案对比与推荐（**推荐：加 `admin` rpcd 登录 `change-me-wifi` + 保留 root/f1ber**；备选：root 改 change-me-wifi 并同步 postcheck/文档）。改镜像会改变 rootfs 长度 → KernelB.bin/pad、RootfsB.pad 的 sha 变 → 必须重 pack、重跑 verify_out/check_local_images、更新 `out/SHA256SUMS*`/文档/postcheck |
| **B5** | P1（重试/竞态） | `x3_flash.py:409-412` | HTTP 80 检查**单次、无重试**：S19dropbear 先于 S20network/S50uhttpd；`wait_any([22])` 在 IP 配好即返回，SSH 命令 ~1-2s 后单发 HTTP，若 uhttpd（S50）尚未监听 → `Connection refused` 假 FAIL；`#11` 也同窗口（在第二次 SSH 里稍晚，但同样无重试） | Web 检查前/内加重试：`wait_any([80], 15)` 或 `for _ in range(15): try: ... except (URLError, HTTPError): sleep(1)`；设备侧 `wget` 前 `for i in 1..10; do wget ... && break; sleep 1; done` |
| **B6** | P2（健壮性） | `x3_flash.py:418-426` | `ubus` 登录检查硬编码 `root/f1ber@dm!n334450`：若改 root 口令则 #10 必 FAIL（需同步）；若加 admin/change-me-wifi 而 root 保持，则 #10 仍过，但建议再测 admin（或改为读取常量）；`ssh timeout=60` 的 `TimeoutExpired` 未捕获（traceback 退出 1，非假通过）；每次 postcheck 创建 1 个 rpcd session 不销毁（3600s 过期，无害） | 密码提为模块常量/环境变量；加 `try/except subprocess.TimeoutExpired`；可 `ubus call session destroy`（非必需）；按 §4 选择增/改检查 |
| **B7** | P2（安全/知情） | rootfs `/etc/config/uhttpd`、`/etc/config/rpcd`、`99_x3_setup`、`/etc/config/wireless` | ① `listen_https 0.0.0.0:443/[::]:443` 已配置但 **rootfs 无 `openssl`/`px5g`** → `generate_keys` 空转 → 无 cert/key → init **不加 `-s`** → **443 未监听；仅 HTTP 80 明文**；`redirect_https 0`。② `rfc1918_filter 1`（只拦"RFC1918 客户端→公网服务器地址"；LAN 192.168.1.15→192.168.1.13 与 127.0.0.1 均放行）；无 WAN 接口 + 默认 firewall wan REJECT → Web/SSH/ubus 仅 LAN/WiFi。③ root 口令=原厂 `f1ber@dm!n334450`（`$1$` md5-crypt；RE 文档公开）；若改 `change-me-wifi`：**弱口令且与 WiFi PSK 相同** → 任何连上 WiFi 的设备可登录 LuCI（=root）；无登录限速/锁定；SSH PasswordAuth 仍开。④ `/ubus`（`ubus_prefix=/ubus` 由 `00_uhttpd_ubus` 首启设）+ `/cgi-bin/cgi-*`（cgi-io：upload/download/exec/backup）在 LAN/WiFi 暴露，需 session ACL（未登录仅 `session.login/access`，已核 `unauthenticated.json`/cgi-io 源码）；`cgi-exec`+`luci-app-package-manager` 使 Web 登录者=root 可执行命令/装包（OpenWrt 设计）；⑤ 无 HTTPS → 口令明文（LAN/WiFi 内）；无 CSP/HSTS；`authorized_keys` 保留主机 key（SSH key 登录仍可用）。 | 文档/知情：明确 HTTP 明文、仅 LAN、弱口令风险；若用 change-me-wifi，建议告知"WiFi 客户端=可进后台"，可后续改 WiFi 口令或限制 Web/SSH 仅 LAN 口；`$6$`（sha512-crypt）替 `$1$`；`/etc/config/uhttpd` 删两行 `listen_https`（避免误以为有 HTTPS）或加 `px5g` 后再启用；保留 SSH key；不需要 `luci-app-package-manager` 可在 `.config` 关闭（可选，减面）；A 槽 telnet 后门用完 `enable=0` |
| **B8** | P2（文档/门禁） | 见 §5 | `out/说明.txt`、`README.md` §2/§4、`RE_X3.md` §12.1、`flash_plan.md` §7.5/§7/§8、`port_build.md`、`flash_exec_log.md` 仍全是**旧镜像**值（`568b3ece/300133fd/3b3888d4`、4,589,526B、0x4607d6、110 包、postcheck 8/8、WiFi-only、无 LuCI/Web 说明）；`flash_plan §7.5` "15 PASS+2 预期 FAIL" 与当前 18 项 preflight 不符（应为 **16 PASS + 2 FAIL**）；`out/说明.txt` 在 `out/` 交付目录内且写"已上机 20:43 旧镜像"——与新 `out/` 新 sha 直接矛盾 | 见 §5 清单（至少 `out/说明.txt` + `flash_plan` §7.5/§7 Web/§8 + README/RE_X3 在**刷前**更新；`flash_exec_log` 刷后补） |

> **没有任何镜像/写入/回退路径的阻塞**（见 §1、§3）；**阻塞在"验收门禁"（B1/B2/B3/B5）与"Web 密码需求"（B4）**。当前状态下按计划执行 `postcheck --mode openwrt` 会得到 **9/11、exit 1**（不是 11/11）；`--mode auto`/默认会误判 stock 并失败。

### 0.2 最终 go/no-go

| 事项 | 判定 | 说明 |
|---|---|---|
| **新 LuCI 产物（镜像/结构/首启静态）** | **PASS** | sha/尺寸/tclinux_info/verify_out/check_local_images/audit-4 `final_check4` 95 PASS/rootfs4 解包/staging 一致/old→new diff 仅 3 个 apk db 文件 + 84 新增/0 删除/关键首启文件逐字节未变/HTTP 9010 服务新文件/`sha256sum -c` 全 OK（§1） |
| **重刷/回退/写入路径（rollback SSH → A → flash → postcheck）** | **GO** | 当前 OpenWrt 旧镜像上 `rollback` SSH 分支两阶段（`flag-A.bin` 250e 写前校验 → mtdblock1/2 → 双 sha 28c9）已实测过（20:32）；A 槽 stock 保护、B custom 允许 flash、尺寸/尾部/strings 均通过（§3）。**`preflight` 在回 A 后应为 16 PASS + 2 预期 FAIL（KernelB/RootfsB==stock B），不是 15+2；不要跑 `write-test`/`stockB`（按设计拒绝 custom B）** |
| **"postcheck 11/11 + Web 验收"** | **当前 NO-GO** | B1（403→200 误判）、B2（wget 403 不落盘）、B3（auto 因 80 开误判 stock）、B5（单次 HTTP 竞态）未修：新镜像预期 **9/11 exit 1**；auto 预期误判失败。修 B1/B2/B3/B5（`x3_flash.py`，约 25–35 行，**无需重打包**）后，显式 `--mode openwrt` 可达 11/11；auto 也可用 |
| **"Web 密码 change-me-wifi"** | **当前 NO-GO（需求未落地）** | 现镜像 Web=root/`f1ber@dm!n334450`；如需 change-me-wifi 必须改镜像并 rebuild/repack（B4/§4）→ 新 shas、更新 postcheck/文档；**推荐 `admin/change-me-wifi` rpcd 登录 + 保留 root/f1ber**。若接受 Web=root/f1ber，则无需重建 |
| **用户同意/知情（§8）** | **需更新后重确认** | 重刷（B 已 custom）风险同前（无串口/无自动回退/tmpfs overlay 单点；A 槽镜像不写；flagA 提交点）；新增 Web/密码/HTTP 明文/change-me-wifi=WiFi PSK 风险/「LuCI 修改重启丢失」知情；授权范围建议写明"LuCI 重刷（rollback→flash→postcheck→重启复验→Web 验收）" |

**一句话**：**镜像/写入/回退 = GO；`postcheck` 的 Web 3 项与 auto 有 3 个必错（B1/B2/B3）+ 1 个竞态（B5），修完才可宣称 11/11；Web 密码 change-me-wifi 需先决定并烘入镜像（推荐 admin/change-me-wifi rpcd 登录、root/f1ber 保留），并在刷前更新 `out/说明.txt`/`flash_plan §7.5/§7/§8`/README/RE_X3。**

---

## 1. 新 LuCI 产物独立复核（① 产物侧）

### 1.1 主机实测（21:20–21:40）
| 文件 | 尺寸 | sha256 | 核对 |
|---|---|---|---|
| `out/KernelB.bin` | 3,797,684 | `06e7169d82e24d64c9d149897e9f8c88077286950b6ded71f46c018cbae29ec8` | ✓ 与 lead 值一致；Image/lzma 未变，变化在 HDR2 `rlen` 0x4e384e+CRC（见下） |
| `out/KernelB.pad` | 5,242,880 | `43433be26cfd8d970ccc8b02e3fd20c6fd0f52db68144b0665f4a3d1f889d65c` | ✓；`[0x39f2b4:]` 全 FF ✓ |
| `out/RootfsB.bin` | 5,127,106 (0x4e3bc2) | `85ef36723e85190dc64492dcc2503a80a7bb7e3694ebf0917f9a26ba46dc5394` | ✓ == `RootfsB.pad[:len]` |
| `out/RootfsB.pad` | 29,360,128 | `49aaefc0d2870f97109e16ca0ca1616d302fdba5f6f73ad038a65988f1d6b3c4` | ✓；`[0x4e3bc2:]` 全 FF ✓ |
| `out/flag-A.bin` / `flag-B.bin` | 512/512 | `250e4347…` / `c5f38437…` | 未变（整分区 28c9/40e5） |
| `out/build/root.squashfs` | 5,126,222 (0x4e384e) | `bbd998f29a85347c886861594121d88d05d643d34b54a892127504a1b74faea3` | ✓ == RootfsB.bin 的 squashfs 段；== `KDIR/root.squashfs` |
| `out/build/Image` / `dtb` | 12,634,080 / 7,576 | `a7814940…` / `8bf2d220…` | **未变**；== `KDIR/Image` |
| `out/SHA256SUMS.txt` | 466 | `15e896cb…` | `sha256sum -c` **6/6 OK** |
| `out/build/SHA256SUMS.txt` | 605 | — | `sha256sum -c` **7/7 OK**（含新增 `wireless.x3.conf`） |

- `x3_verify_out.py --outdir out --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb` → **RESULT: PASS**：`B tclinux_info five: ['0x39f1b4','0x1f04','0x39cf3b','0xcc','0x4e384e']`；KernelB HDR2 total=0x39f2b4/crc=0x213d7d9/FIT total=0x39f1b4/klen=0x39cf3b/Image=12,634,080；RootfsB total=0x4e3bc2/off_strings=0x4e39c0/data@0xcc/len=0x4e384e/bytes_used=5,126,222。
- `check_local_images('out')`（本地实跑）：`{'kern_fit': 3797428, 'kern_len': 3788603, 'rootfs_len': 5126222, 'rootfs_total': 5127106}`；exp kernel `43433be2…`、rootfs `49aaefc0…`；squashfs block=0x40000/comp=4/bytes_used=len、Image≥4MB、load/entry=0x80088000、HDR2 rlen==data_len 全部通过。
- `KDIR/root.squashfs`==`out/build/root.squashfs`（bbd998f2）；build6 日志 `BUILD6_RC=0`（21:13:49）；build5 21:11 亦 RC=0（build6 为最终）。
- **独立解包核对**：audit-4 的 `/tmp/audit4/rootfs4`（从 `out/build/root.squashfs` 解包；`new4.list` 1043 项 = 833 文件+210 符号链；`unsq4.log`）与构建 staging `root-airoha` 做 `diff -rq --no-dereference` → **0 差异**（此前 `diff -rq` 的 28 行是两侧相同的"宿主机悬空绝对符号链"如 `wget→/bin/uclient-fetch`、`ssh`、`insmod`、`TZ`，非内容差异）。→ 我对 staging 的静态分析即新镜像实际内容。
- **audit-4 重建验证器实跑**：`python3 /tmp/audit4/final_check4.py` → **RESULT: PASS (95 PASS / 0 FAIL)**：U-Boot 读窗口、`filesystem@1=(0xcc,0x4e384e)`、`rootfs data @0xcc == out/build/root.squashfs`、squashfs comp=xz/block=262144/bytes_used=5126222==data_len/inodes=1170、`hash@1`==sha1、strings 0x4e39c0..0x4e3a0e 在 mtd9 内（≤0x1bfff34）、`tclinux_info` B=`[0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4e384e]`、A 五元组仍 stock、sysupgrade 内嵌新 rootfs 等。
- **旧/新 rootfs 差异（audit-4 `rootfs3` 旧 WiFi 镜像 vs `rootfs4`）**：共同文件仅 3 个变化（`etc/apk/world`、`lib/apk/db/installed`、`scripts.tar.gz`——包数据库）；`Only in rootfs4` 84 项（LuCI/uhttpd/rpcd/ucode/cgi-io 等）；`Only in rootfs3` **0**（无删除）。`99_x3_setup`、`/etc/config/wireless`（sha 5740da7b）、`/etc/config/dropbear`、`authorized_keys`、`passwd`、`shadow`、`firewall` **逐字节 SAME**；init/rc.d 仅新增 `rpcd`、`uhttpd`、`ucitrack` + `S12rpcd`、`S50uhttpd`、`S80ucitrack`。→ **WiFi 持久化配置、SSH key、root 口令逻辑、LAN 配置、防火墙均未受影响** ✓。
- 包/配置：manifest **141 项**（旧 110 + LuCI 栈 31）；`.config`：`CONFIG_PACKAGE_luci=y`、`luci-light=y`、`luci-base=y`、`luci-mod-admin-full/network/status/system`、`luci-app-firewall/package-manager`、`luci-theme-bootstrap`、`luci-i18n-{base,firewall,package-manager}-zh-cn`、`rpcd`+`rpcd-mod-{file,iwinfo,luci,rrdns,ucode}`、`uhttpd`+`uhttpd-mod-ubus`、`cgi-io`、`ucode`+`ucode-mod-*`、`liblucihttp` 等；`/etc/apk` 包 db 一致。
- **HTTP 服务**（pid 2326339，:9010 仍监听）：`RootfsB.pad` Content-Length 29,360,128、`KernelB.pad` 5,242,880、`flag-A.bin`=250e… → 服务的是**新**文件；`flash`/`rollback` 下载可用。

### 1.2 新 rootfs 的 LuCI/Web 内容（rootfs4 == staging 实查）
- `/www/index.html`（664B，"LuCI - Lua Configuration Interface" + meta refresh `cgi-bin/luci/`）；`/www/cgi-bin/luci`（660B，`#!/usr/bin/env ucode`，import `luci.dispatcher`/`luci.http`）；`/www/cgi-bin/cgi-{backup,download,exec,upload}`→`/usr/libexec/cgi-io`；`/www/luci-static/{bootstrap,bootstrap-dark,bootstrap-light,resources}`（`luci.js` 30KB、`cascade.css` 45KB 等）。
- `/usr/share/ucode/luci/`：`dispatcher.uc`、`http.uc`、`runtime.uc`、`authplugins.uc`、`uhttpd.uc`、`sys.uc`、`version.uc`、`template/`（`themes/bootstrap/{header,footer,sysauth}.ut`、`sysauth.ut`、`header.ut`（含 `L = new LuCI(`、`luci.js?v=…`）、`footer.ut`、`error40x/500`）；`/usr/lib/ucode/luci/core.so`（`luci.core`）；`/usr/lib/ucode/{ubus,uci,fs,log,html,uloop,rtnl,nl80211,digest,lucihttp}.so`；ucode 搜索路径 `/usr/lib/ucode/*.so`、`/usr/share/ucode/*.uc`（build.ninja `-DLIB_SEARCH_PATH` 实证）→ `luci.dispatcher`=`/usr/share/ucode/luci/dispatcher.uc`、`luci.core`=`/usr/lib/ucode/luci/core.so` 可解析 ✓。
- `/usr/share/luci/menu.d/*.json` 6 个（base/status/network/system/firewall/package-manager）；`/usr/share/rpcd/acl.d/*.json` 8 个 + `unauthenticated.json`（仅 `session: [access, login]`）。
- 配置：`/etc/config/uhttpd`（见 §4 安全）、`/etc/config/luci`（lang auto、mediaurlbase `/luci-static/bootstrap`、resourcebase、ubuspath `/ubus/`、sessiontime 3600）、`/etc/config/rpcd`（socket `/var/run/ubus/ubus.sock`、timeout 30；`config login root` `$p$root` read/write `*`）、`/etc/config/luci_plugins`、`/etc/config/wireless`（5740da7b，未变）、`/etc/uci-defaults/{00_uhttpd_ubus,30_luci-theme-bootstrap,50-migrate-rpcd-ubus-sock.sh,50_luci-mod-admin-full,luci-i18n-*-zh-cn}`+原 99_x3_setup 等。
- init：`S12rpcd`（`/sbin/rpcd -s /var/run/ubus/ubus.sock -t 30`）、`S50uhttpd`（`/usr/sbin/uhttpd -f -h /www -r x3 -x /cgi-bin -u /ubus -p 0.0.0.0:80 -p [::]:80 -t 60 -T 30 -k 20 -A 1 -n 3 -N 100 -R`，无 `-s/-C/-K`、无 `-l/-L`、无 `-o/-O`）、`S80ucitrack`（仅注册 config trigger）。
- 二进制：`/usr/sbin/uhttpd`、`/sbin/rpcd`、`/sbin/ubusd`、`/bin/ubus`、`/usr/bin/ucode`、`/usr/bin/env`→busybox、`/usr/libexec/cgi-io`；`/usr/lib/rpcd/{luci,file,ucode,iwinfo,rrdns}.so`；`/usr/lib/uhttpd_ubus.so`（无 `uhttpd_lua.so`/`uhttpd_ucode.so`→`lua_prefix`/`ucode_prefix` 被 init 跳过；`/www/cgi-bin/luci` 走 CGI）。
- **无旧后门/旧 Web**：`/www/telnet` 不存在；`/telnet` 在新镜像为 404（uhttpd 静态 404；不再有原厂 Web 后门；脚本的 `enable_telnet` 仅在 stock A/B 用，OpenWrt 上会 404 warning → B3 的 auto 误判链）。

---

## 2. `postcheck` 新 3 项 + auto：逐项复核（重点①）

### 2.1 新镜像上 Web 的真实行为（静态 + 源码 + 本地 mock）
1. `GET /`（uhttpd home=/www；`uh_index_add("index.html")` 默认；`cgi_docroot_path=/www/cgi-bin`）→ **200**，`/www/index.html`（664B，含 `LuCI - Lua Configuration Interface`，`<meta http-equiv="refresh" content="0; URL=cgi-bin/luci/">`）。
2. `GET /cgi-bin/luci/`（未登录）→ CGI `/www/cgi-bin/luci`（ucode；uhttpd `clearenv`+`PATH=/sbin:/usr/sbin:/bin:/usr/bin`+`PATH_INFO=/`）→ `dispatcher.uc`：
   - `resolve_page(menu, [])`：root `firstchild` → 选 `admin`（`auth:{methods:[cookie:sysauth_https,cookie:sysauth_http], login:true}`）→ 子节点 `admin/status/overview`（`check_depends` 只看 fs/uci，acl 不拦）→ `resolved.ctx.auth` = admin auth；
   - `is_authenticated` 无 cookie → null；`resolved.ctx.auth.login` true；GET 无 `luci_username/password` → `session_setup` 不调；
   - `http.status(403,'Forbidden')`；`http.header('X-LuCI-Login-Required','yes')`；渲染 `themes/bootstrap/sysauth`（含 header/footer）；
   - `http.uc write_headers` 输出 `Status: 403 Forbidden`；uhttpd `proc.c:209` 按 `Status:` 设 403 并透传其它 header；body = header（`L = new LuCI(`、`luci.js?v=…`、`/luci-static/...`）+ 登录表单（`luci_username`/`luci_password`）+ footer → **含 "LuCI"（大写）与 "luci"（小写）**，长度 >500（约 2–4KB）。
   - **结论：未登录 `/cgi-bin/luci/` = HTTP 403 + `X-LuCI-Login-Required: yes` + 登录页 HTML；不是 200。**
3. 登录 `POST /cgi-bin/luci/`（`application/x-www-form-urlencoded`，`luci_username=root&luci_password=f1ber@dm!n334450`）→ `session_setup` → `ubus call session login`（rpcd）→ 成功：`session.set token`、`Set-Cookie: sysauth_http=<32hex>; path=/cgi-bin/luci/; SameSite=strict; HttpOnly`、`http.redirect(build_url())` → `Status: 302`、`Location: /cgi-bin/luci/`；带 cookie 再 GET `/cgi-bin/luci/` → `is_authenticated` → 首子页 `admin/status/overview` → **200**（中文界面，若浏览器 `Accept-Language: zh-CN`；`luci.main.lang=auto`，`luci.languages.zh_cn` 由 `luci-i18n-*` 设；catalog `base/firewall/package-manager.zh-cn.lmo` 已装）。错误口令 → 仍是 403 登录页（`Invalid username and/or password!` / 中文）。
4. 登录校验链：`rpcd` `rpc_handle_login` → `/etc/config/rpcd` `config login root` → `password '$p$root'` → `getspnam("root")` → `/etc/shadow`（99_x3_setup 写入 `$1$x3salt$TPw89o9hG3WUDpaSGla/50`；**旧镜像实测 shadow 即此值**）→ `crypt(password, "$1$…")`。musl 1.2.6：`crypt_r.c` 支持 `$1$`→`crypt_md5`（另有 sha256/sha512/blowfish/des）；libc 导出 `crypt_r`/`getspnam`（strings 实证；`rpcd` NEEDED 仅 libc 等，链接 `-lcrypt`=空 stub；musl `Makefile` EMPTY_LIB_NAMES 含 crypt）；`$1$x3salt$...` 实测就是 `f1ber@dm!n334450` 的 md5-crypt（host crypt 复算 ✓）。→ **`ubus call session login` 预期成功，返回 JSON 含 `ubus_rpc_session`**。
5. rpcd/ubus 启动链：procd `state.c` `STATE_UBUS` → `service_start_early("ubus","/sbin/ubusd")`（早于 rcS）；`S12rpcd` 连 `/var/run/ubus/ubus.sock`（ubusd/libubus 编译默认 `UBUS_UNIX_SOCKET="/var/run/ubus/ubus.sock"`；`/etc/config/rpcd` 同；uhttpd `ubus_socket` 缺省→libubus 默认同）；rpcd `main.c:117` `rpc_session_api_init(ctx)` 注册 `session` 对象（`session.c:1351-1389`，方法含 `login`）→ 本地 `ubus call session login` 不需 ACL（rpcd 的 ACL 在 uhttpd `/ubus` 层与业务对象；`unauthenticated` 组只放 `session.login/access`）✓。
6. 88. `S50uhttpd` 在 `S20network` 之后；`S19dropbear` 在 `S20network` 之前。主机能 SSH 到 `192.168.1.13:22` 说明 S20network 已完成；uhttpd 随后启动（B5 竞态窗口）。

### 2.2 对 3 项检查的判定（新镜像上的预期）
| 检查（代码行） | 当前实现 | 新镜像实际 | 判定 |
|---|---|---|---|
| `HTTP 80 LuCI page`（409-416） | `urlopen('http://192.168.1.13/cgi-bin/luci/', timeout=8)`；`web_ok = st==200 and len>500 and 'luci' in page.lower()`；异常→FAIL | **403** → `urlopen` 抛 `HTTPError` → `except` → FAIL（`HTTPError: HTTP Error 403: Forbidden`）；即使捕获，`st==200` 仍 False | **FAIL（B1，必错）** |
| `LuCI login (ubus session root)`（418-423） | `ubus call session login '{"username":"root","password":"f1ber@dm!n334450"}' 2>&1 \| grep -o ubus_rpc_session \| head -1; echo ---; wget ...; grep -o LuCI ...; rm -f ...`；`'ubus_rpc_session' in o2` | 预期成功；`grep -o` 只输出键名（**不泄露 token**）；`ubus`=/bin/ubus 在 SSH PATH（实测 `/usr/sbin:/usr/bin:/sbin:/bin`）✓；rpcd/shadow/crypt ✓ | **PASS（B6：口令硬编码）** |
| `uhttpd local GET /cgi-bin/luci/`（424） | 同命令里 `wget -q -O /tmp/_luci_pc.html http://127.0.0.1/cgi-bin/luci/ 2>/dev/null; grep -o LuCI /tmp/_luci_pc.html 2>/dev/null \| head -1; rm -f /tmp/_luci_pc.html`；`'LuCI' in o2` | uclient-fetch 对 **403 不写 body**（仅 200/204/206 打开输出文件）→ 文件不存在 → grep 无输出 → FAIL；清理 `rm -f` 正常 | **FAIL（B2，必错）** |
| `postcheck --mode auto`（370-378） | `wait_any([22,23,80])`；`p==22 and not 23 and not 80`→openwrt；否则 stock | 新镜像 **22 与 80 都开**、23 关 → p=22、`not tcp_open(80)` False → **stock**；stock 分支 80 开→`enable_telnet` GET `/telnet?...` → uhttpd 404；`X3()` telnet 23 关重试 5 次 → `POSTCHECK stock: cannot connect` → **exit 1**（~25–30s） | **FAIL（B3，必错）** |

- **旧镜像实测（21:33，只读）**：`postcheck --mode auto` → `auto-detect: port 22 open -> openwrt`；8 旧项 PASS；`HTTP 80 LuCI page` FAIL（Connection refused）；`LuCI login` FAIL（`ubus list` 无 `session` → `Command failed: Not found`；旧镜像无 rpcd）；`uhttpd local GET` FAIL；`POSTCHECK FAIL (8/11)` exit 1 —— **与 lead 报告一致**；auto 在旧镜像正确（22 开、80/23 关）。新镜像因 80 开而反转。
- **新镜像预期**：`postcheck --mode openwrt` = **9/11、exit 1**（B1/B2 FAIL，B6 PASS）；`--mode auto` = 误判 stock → exit 1；`--mode stock` 不适用（会经 telnet 失败/或误判）。
- **注意**：`--mode openwrt` 中 `SSH reachable` 等 8 旧项在新镜像上仍成立（cmdline/mtd9/br-lan/etc_writable/mtd1ro=40e5/MAC 与旧镜像相同；`ip addr`/`ifconfig` 可用；`dmesg` 可用）✓。

### 2.3 建议的修复（`x3_flash.py` postcheck；不改镜像）
```python
import urllib.error
def http_get(url, timeout=8, tries=15, sleep=1):
    last = None
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'x3-postcheck'})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()
        except Exception as e:
            last = e; time.sleep(sleep)
    raise last

# 1) index（200）：
st, hdr, body = http_get('http://192.168.1.13/')
c('HTTP 80 index page (LuCI)', st == 200 and 'luci' in body.decode('utf-8','replace').lower() and len(body) > 500, 'status=%d len=%d' % (st, len(body)))
# 2) 登录页（403 正常；200 兼容未来）：
st2, hdr2, body2 = http_get('http://192.168.1.13/cgi-bin/luci/')
p2 = body2.decode('utf-8','replace')
hdr_ok = (str(hdr2.get('X-LuCI-Login-Required','')).lower() == 'yes')
c('HTTP 80 /cgi-bin/luci/ login page', st2 in (200, 403) and len(p2) > 500 and 'luci' in p2.lower() and (st2 == 200 or hdr_ok),
  'status=%d len=%d login_hdr=%s' % (st2, len(p2), hdr_ok))
# 3) 设备本机 GET（用 200 的 / 或静态资源；-O - 不落盘）：
#   wget -q -O - http://127.0.0.1/ 2>/dev/null | grep -o LuCI | head -1
#   （或 /luci-static/resources/luci.js；保留 rm -f 也无害）
```
- **更强（推荐）——真实登录 POST（手工/可选）**：
  - `curl -s -c /tmp/x3c -o /dev/null -w '%{http_code} %{redirect_url}\n' --data 'luci_username=root&luci_password=f1ber@dm!n334450' http://192.168.1.13/cgi-bin/luci/` → 期望 `302 http://192.168.1.13/cgi-bin/luci/`；
  - `curl -s -b /tmp/x3c -o /tmp/ov.html -w '%{http_code}\n' http://192.168.1.13/cgi-bin/luci/` → `200`；`grep -o 'LuCI\|Overview\|状态' /tmp/ov.html | head`；或 `urllib` + `HTTPCookieProcessor`。
  - 手工浏览器：`http://192.168.1.13/` → 自动到登录页 → 输入用户名/口令 → 登录 → 概览（中文）。错误口令回到登录页（403 + 提示）。
- **auto**：`if tcp_open('192.168.1.13', 22, 2) and not tcp_open('192.168.1.13', 23, 2): mode='openwrt' else: mode='stock'`（或 auto 先试 SSH）。同步改 `flash_plan` line 40/87 的"22 开且 23/80 关"描述。
- **B6**：`PASSWD = os.environ.get('X3_ROOT_PW', 'f1ber@dm!n334450')`（或模块常量）；若采用 admin/change-me-wifi，`#10` 保留 root（仍过）并加 `ubus call session login '{"username":"admin","password":"change-me-wifi"}'`；加 `try: ... except subprocess.TimeoutExpired: c(..., False, 'timeout')`。

---

## 3. 重刷/回退/门禁复核（②）

### 3.1 当前设备（21:33 只读实测）
- B 槽运行 **旧 OpenWrt**（`root=/dev/mtdblock9`、`bootflag=1`；`uname` 6.18.54 #0 SMP Fri Oct 2 20:06:33 2026；uptime 2323s）；`/etc/init.d` 无 `rpcd`/`uhttpd`；`/www` 为空（无 LuCI）；`/bin/ubus` 存在但 `ubus list` 无 `session`、`which rpcd uhttpd` 无；端口：22 open，23/80/443 closed；`/etc/shadow` root=`$1$x3salt$…`（99_x3_setup 生效）；`/etc/config/wireless` sha `5740da7b…`；`/etc/config/` 仅 dhcp/dropbear/firewall/network/system/ubihealthd/wireless。
- sha：mtd1ro/2ro=`40e51ca7…`（B flag）；mtd3ro/mtd6ro=`e4df7f7d…`/`f9891045…`（**A 槽 stock 未动**）；mtd7ro=`568b3ece…`、mtd10ro=`300133fd…`（当前运行镜像 = 20:43 WiFi 镜像）；mtd1ro/2ro 读回与预期一致。
- `postcheck --mode auto`（只读）：`auto-detect: port 22 open -> openwrt`；**8/11**（3 Web FAIL）exit 1 —— 预期；未写设备（仅 `/tmp` 测试文件/`/etc/_wtest` 即删）。
- HTTP 9010 在；`flag-A.bin`=250e；`RootfsB.pad`/`KernelB.pad` 长度对应新产物。

### 3.2 重刷流程可行性（rollback → A → flash → postcheck）
1. **`rollback --reboot`（当前 OpenWrt，SSH 分支）**：stage1 `wget -q -O /tmp/flag-A.bin http://192.168.1.15:9010/flag-A.bin`（uclient-fetch；HTTP 200；512B；`sha256sum`=250e）→ Python 写前校验 `SHA_FLAG_A_SECTOR in out`；stage2 `dd bs=512 count=1 conv=notrunc` 写 mtdblock1/2 + `sync` + `sha256sum /dev/mtd1ro /dev/mtd2ro` 两条=28c9 → `reboot`。→ 回原厂 A（`root=/dev/mtdblock5`、`bootflag=0`、`kernel 0/rootfs 0/app 0`；mtd1ro/2ro=28c9；mtd7ro/mtd10ro 仍 568b3ece/300133fd custom）。该 SSH 分支 20:32 已在旧镜像实测成功；当前旧镜像同款（SSH key、uclient-fetch、`/dev/mtdblock1/2`、`mtd1ro/2ro`）✓。**GO**。
2. **回 A 后 `postcheck --mode auto`**：stock A：22 关、23 关（重启后 telnet 默认关）、80 开 → p=80 → stock；`enable_telnet` 后门（stock A 原厂 `/telnet` 可用）→ 输出 `A slot (原厂 2024)`、`kernel    0 …`；`mtd1ro/2ro=28c9`。**auto 在 stock 上仍正常**（需 B3 修复后 OpenWrt 也正常）。**GO**。
3. **`preflight` 计数（重要）**：当前 preflight **18 项**（stock A slot 1 + mtd 5 + devices 1 + flagA/flagB 2 + KernelA/RootfsA 2 + KernelB/RootfsB 2 + bootflag 1 + mem 1 + ping 1 + wget 1）。回 A 后（B 仍 custom 旧镜像）：**16 PASS + 2 预期 FAIL**（FAIL = `KernelB == stock B`、`RootfsB == stock B`）；其余（stock A、flagA/flagB=A、KernelA/RootfsA、bootflag 0/0/0、mem、ping、wget、本地新镜像结构）PASS。**`flash_plan §7.5` 写"15 PASS + 2 预期 FAIL"与当前不符**（应 16+2；除非另有一项失败需查）。若在**运行中的 B（未 rollback）**跑 preflight：FAIL 6 项（stock A slot、flagA、flagB、bootflag、KernelB、RootfsB）——**不要**在那时用 preflight 当门禁。
4. **`flash --reboot`（A 槽）**：`check_local_images` 新产物 OK；只校验 `cmdline` stock A + `mtd3ro/mtd6ro` stock（**不要求 B stock** → 允许覆盖 custom B ✓）；下载 `KernelB.pad`(43433be2, 5MiB) + `RootfsB.pad`(49aaefc0, 28MiB) + flags 到 `/tmp`（~33MB；A 槽 MemFree ~226MB；/tmp 足够）；写 mtdblock7（40×128K）、mtd10（224×128K）；读回 mtd7ro/mtd10ro 整分区 sha 比对；flagB→flagA；复核 A 槽；reboot。**A 槽保护/中止点与之前一致**。
5. **尺寸/尾部/strings**（新镜像）：rootfs 5,126,222 B < mtd9 0x1bfff34 / mtd10 0x1c00000；RootfsB total 0x4e3bc2；strings 0x4e39c0..0x4e3a0e 在 mtd9 内；KernelB total 0x39f2b4 < 0x4E0000、RootfsB total 0x4e3bc2 < 0x1BE0000 → **write-test 尾部块 39/223 仍未被占用（本次重刷不需要 write-test）**。
6. **`stockB`/`write-test` 不适用**：两者都在写前检查 B 槽 stock sha → 对 custom B 拒绝（`ABORT: B slot images are NOT stock` / `RootfsB not stock before test`）；本次重刷**不要**跑它们（runbook §7.5 已说明）✓。
7. **新镜像回 A（备用）**：`rollback` SSH 分支对新 LuCI 镜像同样成立（SSH key；`/usr/bin/wget`=uclient-fetch；`/dev/mtdblock1/2`、`mtd1ro/2ro`；`wget` 下载 250e；mtd1ro/2ro=28c9）；`--reboot` 后回 A；auto 在 stock A 正常；`preflight` 预期 16+2。**GO**。
8. **门禁**：`flash_plan §8` 用户同意（无串口/无自动回退/tmpfs overlay 单点/A 槽镜像不写/flagA 提交点/stockB 风险/后门）对重刷同样适用；**建议补充**：① 本次为"B 已 custom 的重刷"（先 rollback 回 A 再 flash；不要 preflight 全量/stockB/write-test）；② Web 登录用户名/口令；③ HTTP 明文/仅 LAN/弱口令（若 change-me-wifi）与 WiFi 同口令风险；④ LuCI 修改重启丢失；⑤ 失败同样需串口/编程器。用户此前已授权"全部检查没问题再刷入/所有东西弄完美"，但密码/Web 范围变更属新事项，建议**明确回执**（至少确认 Web 登录口令与范围）。

### 3.3 门禁/回退结论
- 回退/写入/A 槽保护/尺寸/流程：**GO**（与已实测路径一致，无新增风险）。
- 验收门禁：**NO-GO**，阻塞 = B1/B2/B3（+B5 竞态）——在修好前，`postcheck --mode openwrt` 对新镜像必报 **9/11**、`auto` 必失败；不能以当前脚本作为"11/11 通过"判据。

---

## 4. 安全 / 首启 / Web 密码（③）

### 4.1 首启与 Web 链路（静态核对，未实机）
- **自动启动**：procd → `ubusd`（早于 rcS）；`S12rpcd`（`/sbin/rpcd -s /var/run/ubus/ubus.sock -t 30`）；`S19wpad`；`S19dropbear`；`S20network`；`S50uhttpd`（`-p 0.0.0.0:80 -p [::]:80 -x /cgi-bin -u /ubus -R …`；无 `-s/-C/-K`；无 `-l/-L`；无 `-o/-O`）。`S80ucitrack` 只注册 config trigger（无害）。
- **uci-defaults 顺序（S10boot，均在 S50uhttpd 前）**：`00_uhttpd_ubus`（设 `uhttpd.main.ubus_prefix=/ubus`；`ubus_socket` 为空→不改；由 `uci_apply_defaults` 的 `uci commit` 落盘到 `/etc/config/uhttpd`→S50uhttpd 读到 `-u /ubus`）→ `10_migrate-shadow`（`root::`→`root:x:`；随后 99 覆盖）→ `30_luci-theme-bootstrap`（`luci.themes.*`）→ `50-migrate-rpcd-ubus-sock.sh`（socket 已是 `/var/run/ubus/ubus.sock`→exit 0）→ `50_luci-mod-admin-full`（`luci.diag.*`）→ `50-root-passwd`（board.json 无 credentials→无操作）→ `luci-i18n-{base,firewall,package-manager}-zh-cn`（`luci.languages.zh_cn='简体中文 (Simplified Chinese)'`）→ **`99_x3_setup`（最后）**：LAN 192.168.1.13/24、gw/dns 192.168.1.1、dhcp.lan.ignore、hostname x3、**root shadow=`$1$x3salt$TPw89o9hG3WUDpaSGla/50`**（= `f1ber@dm!n334450`）、chmod 600 shadow/authorized_keys → 旧镜像实测 shadow 即此值（21:33）✓。
- **LuCI 首启**：`/etc/config/luci`（lang auto、mediaurlbase bootstrap、resourcebase、ubuspath `/ubus/`、sessionpath `/tmp/luci-sessions`、sessiontime 3600）✓；`/www` + `/usr/share/ucode/luci` + `/usr/lib/ucode/luci/core.so` + ucode 搜索路径 ✓；`/tmp/luci-indexcache`（tmpfs 可写）✓；`/etc/os-release` 存在（`OPENWRT_BOARD=airoha/en7523`）✓。
- **中文**：浏览器 `Accept-Language: zh-CN` → `zh_cn` → `base/firewall/package-manager.zh-cn.lmo`；`luci-i18n-base-zh-cn` 覆盖 base + mod-status/system/network 的通用字符串（可能少量未译回退英文，属正常）。curl 不带 Accept-Language → 英文。
- **登录/会话**：`POST /cgi-bin/luci/`（form `luci_username`/`luci_password`）→ `session_setup` → `ubus call session login`（rpcd `config login root` `$p$root`→shadow→musl crypt `$1$`）→ `session.set token` → `Set-Cookie: sysauth_http=<32hex>; path=/cgi-bin/luci/; SameSite=strict; HttpOnly` → `302 Location: /cgi-bin/luci/`；带 cookie GET → `200`（`admin/status/overview`）。`auth` methods：`cookie:sysauth_https`/`cookie:sysauth_http`；HTTP 下用 `sysauth_http` ✓。会话 3600s（LuCI 传 timeout=3600 覆盖 rpcd 默认）。
- **ACL/权限**：`root` login read/write `*` → `rpc_login_test_permission` 用 fnmatch，`*` 匹配所有 ACL 组 → 全权限；`/ubus` 未登录仅 `session.login/access`（`unauthenticated.json`）；`cgi-io` 每个操作校验 `session_access(sid, scope, obj, func)`（upload/download/exec/backup）→ 未登录/无权限拒绝；admin 若按 §4.2 加 `*` 同样全权限。
- **已知首次启动行为**：`70_initramfs_test` 等 preinit 不变；`config_generate` 生成 network/system；`99_x3_setup` 依赖 `/etc/config/network` 存在（`[ -f ... ]` 保护）；`/etc/config/wireless` 来自 squashfs（5740da7b）→ WiFi 照旧；**WiFi 与 LuCI 同首启**：`S19wpad` 先起 AP、`S20network` 建 br-lan（含 phy0-ap0/phy1-ap0）、`S50uhttpd` 起 Web。无新增首启阻塞（静态）。
- **未实测**：uhttpd/LuCI 在 X3 真机首启（只能刷后验）；`ubus call session login`、`/cgi-bin/luci/` 403/登录/中文、`/ubus`、cgi-io、WiFi+Web 并发。

### 4.2 "Web 密码 change-me-wifi" 方案评估（B4）

**事实**：原厂 Web 登录是 `admin` + MAC 派生口令（`hg2x0334450`，非 change-me-wifi）；change-me-wifi 是原厂 **WiFi** 口令（本次已烘入 `/etc/config/wireless`）。OpenWrt LuCI 默认无 `admin` 账户，登录名是 `root`；当前镜像 root=`f1ber@dm!n334450`（原厂 root/su 口令）。**M1 方案 A 的 `/etc` 是 tmpfs overlay**：在 LuCI 里改密码/改 WiFi/改防火墙/改网络 → **重启全部丢失**（99_x3_setup 每次重设 root hash；wireless 来自 squashfs）。→ 若要"Web 密码 change-me-wifi"，**必须烘入镜像**（改 `/etc/config/rpcd` 或 `99_x3_setup`，rebuild+repack，或当前镜像刷完再刷一次）。

| 方案 | 做法 | 优点 | 缺点/风险 | 需改动 |
|---|---|---|---|---|
| **A（推荐）：`admin`/`change-me-wifi` Web 登录 + root 保留 `f1ber`** | `/etc/config/rpcd` 追加 `config login`：`username 'admin'`、`password '$6$<salt>$<hash(change-me-wifi)>'`、`read '*'`、`write '*'`；root 不变 | ① 满足"Web 密码 change-me-wifi"且**用户名是 admin**（贴原厂习惯）；② root/SSH/串口仍 `f1ber@dm!n334450`（与 stock 一致、应急口令不变）；③ **`postcheck` #10（root/f1ber）仍 PASS**，无需改口令；④ 不改 passwd/shadow/dropbear，只多一段 rpcd 配置；⑤ 可逆（删配置即回） | ① `admin` 仅 Web（不在 `/etc/passwd`；不能 SSH admin）——静态核对 LuCI 不依赖 passwd 查询（`authuser` 仅展示；`getuid()`=进程 euid root；ACL 来自 rpcd `*`）；**需实机 `ubus call session login '{"username":"admin","password":"change-me-wifi"}'` + 浏览器验证**；② 弱口令+与 WiFi PSK 同 → 连上 WiFi 即可进后台（见风险）；③ 需 rebuild+repack（rootfs 长度变 → KernelB HDR2 rlen 变 → KernelB.pad/RootfsB.pad 新 sha；更新 out/SHA256SUMS、build/SHA256SUMS、说明/README/RE_X3/flash_plan；postcheck 可加 admin 检查） | 改 `/etc/config/rpcd`（+~120B）；重打包；文档；可选 postcheck 加 admin 检查（root 检查保留） |
| **B：root 改 `change-me-wifi`** | `99_x3_setup` 的 `HASH` 改为 `change-me-wifi` 的 `$6$` 哈希（推荐 `$6$`；`$1$x3salt$wVuMYTyTp/o2iHhkED6f11` 若坚持 md5）；LuCI/SSH/串口 root 均 change-me-wifi | 只有一个口令；用户只记 change-me-wifi；LuCI 用户名 `root` | ① 用户可能仍习惯输 `admin` → 失败；② **SSH/串口 root 也变弱口令**（PasswordAuth 开）；③ **必须同步改 `postcheck` #10 的密码**（否则 10/11）、runbook/README/说明/port_build；④ stock A 仍 `f1ber`（切槽后两套口令，需告知）；⑤ 需 rebuild+repack | 改 `99_x3_setup`；改 `x3_flash.py` 密码；重打包；文档 |
| **C：不改（root/f1ber）** | 现镜像；告诉用户 Web 登录 `root` / `f1ber@dm!n334450` | 零额外改动；postcheck 不改；与 stock root 一致 | **不满足用户"Web 密码 change-me-wifi"**；用户若在 LuCI 改密码重启失效 → 困惑 | 仅文档/告知 |
| **D：新增 uid0 `admin` 系统用户** | `/etc/passwd`+`/etc/shadow`+rpcd login | 用户名 admin、可 SSH admin | 多一个 root 账户；passwd/shadow/shadow 迁移顺序/审计面更大；不必要 | 不推荐 |

**建议**：采用 **A**（`admin`/`change-me-wifi` Web 登录 + root 保留 `f1ber`）；如用户明确"只要一个口令 change-me-wifi、用户名无所谓"，可选 **B**（并同步 postcheck/文档）。**C 只能作为"来不及重建时先刷现镜像让 Web 可用"的过渡**，须明确告知用户 Web 口令是 `f1ber@dm!n334450` 而非 change-me-wifi，并说明后续重建才改。
- 生成 `$6$` 哈希（host）：`crypt.crypt('change-me-wifi', crypt.mksalt(crypt.METHOD_SHA512))`（示例 `$6$x3salt$6eeS03m7bbWwF0tiy4OUKduOAYlIthMcbkLkPtXlBPAbfp3DXDTyhLJZcq.ZkN5T/n7fxQcVg8mvKFSwWvUdH0…`；自验 ✓；musl `crypt_r.c` 支持 `$6$`）。`/etc/config/rpcd` 中 `password` 直接写该 `$6$…` 哈希（`rpc_login_test_password` 对非 `$p$` 走 `crypt(password, hash)`）。**不要**写明文 change-me-wifi（会被当盐）。
- 验证（刷后）：`ubus call session login '{"username":"admin","password":"change-me-wifi"}'` → 含 `ubus_rpc_session`；`curl` POST `/cgi-bin/luci/`（`luci_username=admin&luci_password=change-me-wifi`）→ 302 + `Set-Cookie sysauth_http`；带 cookie GET → 200；浏览器登录 `admin`/change-me-wifi；错误口令 403 登录页。

### 4.3 安全清单（新镜像）
| 项 | 现状（依据） | 评估/建议 |
|---|---|---|
| 监听 | `uhttpd`：`0.0.0.0:80` + `[::]:80`（`/etc/config/uhttpd`；init 传 `-p`）；**443 未监听**（`listen_https` 虽配置，但 rootfs 无 `openssl`/`px5g` → `generate_keys` 空转 → 无 cert/key → init 不加 `-s`；`redirect_https 0`） | **纯 HTTP 明文**（LAN/WiFi）；建议从 `/etc/config/uhttpd` 删除两行 `listen_https`（避免误判有 HTTPS），或后续加 `px5g` 再开 443；口令人为传输风险，勿复用重要口令 |
| 暴露面 | 无 WAN 接口（M1；`network` 只有 lan；默认 firewall `lan input ACCEPT`、`wan REJECT`）；`rfc1918_filter 1`（仅拦 RFC1918 客户端→公网服务器地址；LAN→192.168.1.13、本机 127.0.0.1 均放行） | Web/SSH/ubus 仅 **LAN + WiFi**；WiFi 客户端（PSK change-me-wifi）可访问 Web/SSH；无公网暴露 |
| 口令 | root=`f1ber@dm!n334450`（`$1$` md5-crypt；RE 文档公开）；若 change-me-wifi：弱且 **== WiFi PSK**；dropbear PasswordAuth/RootPasswordAuth 开；SSH key（`/etc/dropbear/authorized_keys`，105B）也有效；无登录限速/锁定；`/ubus` 未登录仅 `session.login/access`，可被暴力尝试 | 若用 change-me-wifi：明确风险"连上 WiFi 即可进后台=root"；建议① 用户改用独立 Web/WiFi 口令（至少 Web 烘入强口令），或② 限制 Web/SSH 仅 LAN 口（防火墙规则排除 WiFi），或③ 接受家庭内网信任；`$6$` 替 `$1$`；保留 SSH key；A 槽后门用完 `enable=0` |
| Web 权限 | LuCI 登录=root 级（`rpcd` ACL `*`；`cgi-io` `cgi-exec/upload/download/backup` 给会话；`luci-app-package-manager` 可装包；`/ubus` RPC）；CSRF：LuCI token + `SameSite=strict` Cookie + 无 CORS（`cors` 仅个别节点）；`X-Frame-Options SAMEORIGIN`/`nosniff`/`XSS` 头由 LuCI 发 | 属 OpenWrt 正常设计；弱口令时"WiFi 客户端可 root"是主要风险；不需要装包可 `.config` 关 `luci-app-package-manager`（可选，减小攻击面/体积） |
| 未登录访问 | `/`（200 静态 index）；`/luci-static/*`（200 静态资源）；`/cgi-bin/luci/` → 403 登录页；`/ubus` 仅 `session.login/access`；`cgi-io` 未登录拒绝（需 sessionid+ACL）；`ubusd` socket 仅 root/ubus（本机进程）；`/telnet` 404（无旧后门）；无默认口令/无匿名配置读 | ✅ 未发现未认证的配置/命令暴露（除登录入口本身） |
| LuCI 修改持久性 | `/etc` = overlayfs upper on tmpfs（`/tmp/root/upper`）；squashfs 只读；重启丢失；`99_x3_setup` 每次启动重设 root hash/LAN/hostname；`/etc/config/wireless` 来自 squashfs | **必须告知用户**：在 LuCI 改密码/WiFi/防火墙/网络只在本次运行有效，重启回原样；要持久必须烘入镜像（M2 方案 C 才根治）；本次"Web 密码 change-me-wifi"必须烘入 |
| 其它 | `/etc/config/rpcd` 0600；`/etc/shadow` 0600；`authorized_keys` 0600（99_x3_setup）；`/www` 755；`/tmp` 01777；`luci` 会话 3600s；`rpcd -t 30`（默认会话超时，LuCI 传 3600 覆盖）；`/etc/os-release` 暴露 OpenWrt 版本（正常） | 无阻塞项；`rpcd` `config login` 若加 admin，`/etc/config/rpcd` 内哈希可被读镜像者离线暴力（change-me-wifi 秒破）——弱口令固有，非配置泄露问题 |

---

## 5. 文档/runbook 待改清单（④，精确到文件/行/内容）

| # | 文件 | 现状（旧） | 需改为 |
|---|---|---|---|
| D1 | **`out/说明.txt`**（在交付目录内，最优先） | 仍写"最终值 KernelB.pad 568b3ece… / RootfsB.pad 300133fd… / rootfs 3b3888d4…（4,589,526B）+ 烘入 WiFi；tclinux_info …0x4607d6；已上机 20:43" | 新值：KernelB.pad `43433be2…`、RootfsB.pad `49aaefc0…`、root.squashfs/rootfs `bbd998f2…`（5,126,222B，含 LuCI+uhttpd+rpcd+wpad+WiFi）、tclinux_info `[0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4e384e]`；说明"当前 B 槽运行的是 20:43 旧镜像（无 LuCI）；本 out/ 为**待重刷的 LuCI 镜像**"；补 Web 地址/登录；`SHA256SUMS` 6 项不变 |
| D2 | **`reports/flash_plan.md`** | 头部"已执行完成（20:16–20:47）…postcheck 8/8"；§7.5 "preflight 重刷前 = 15 PASS + 2 预期 FAIL"；§7.5 "postcheck 8/8"、shas `568b3ece/300133fd`；§2.1 步 8 "必须显式 `--mode openwrt`；auto 对 OpenWrt 仅在 22 开且 23/80 关时识别"（80 现已开，需改）；§7 line 87 "auto … 23/80 关→openwrt"；§7 首启验收无 Web；§8 无 Web/密码/HTTP 明文 | ① 更新 shas/rootfs 到 LuCI 版；② §7.5 preflight 改 **16 PASS + 2 预期 FAIL**（18 项；KernelB/RootfsB==stock B；勿在 B 运行中跑 preflight（会 6 FAIL）；勿跑 write-test/stockB）；③ postcheck **11/11**（修 B1/B2/B3/B5 后）；④ §2.1 步 8 / §7 已实现项：`auto` 条件改"22 开且 23 关→openwrt；否则 stock（80 开不影响；LuCI 镜像 22+80 同开）"，修前 OpenWrt 必须显式 `--mode openwrt`；⑤ **新增 Web 验收小节**：`/` 200→`/cgi-bin/luci/` **403+`X-LuCI-Login-Required: yes` 是正常**（不是 200！）；登录（`admin`/change-me-wifi 或 `root`/`f1ber@…`）→ 302+`sysauth_http`→200 概览；中文；错误口令 403；`ubus call session login`；`curl` 示例；⑥ `auto`：修后 OpenWrt（22 开且 23 关；80 开不影响）可 auto；修前**必须显式 `--mode openwrt`**；⑦ §4 失败表加：Web 404（uhttpd 未起/镜像不对）、Web 403（未登录正常/口令错）、登录失败（rpcd/shadow/口令）、`/cgi-bin/luci/` 500（ucode/LuCI 依赖缺）；⑧ §8 用户同意补：Web 用户名/口令、HTTP 明文仅 LAN、change-me-wifi 与 WiFi 同口令风险、LuCI 修改重启丢失、本次为"B custom 重刷"（rollback→flash；风险同前）；⑨ "已实现项"补 LuCI/postcheck Web/auto；⑩ 状态行改为"旧镜像已运行；LuCI 镜像待重刷（本次执行后更新）" |
| D3 | **`reports/README.md`** | §2 最终 `568b3ece…`/`300133fd…`/`3b3888d4…`/4,589,526/0x4607d6/110 包；§4 只到 WiFi 重建；§1 缺 addendum3/audit_4_addendum4 | §2 新值（`43433be2…`/`49aaefc0…`/`bbd998f2…`/5,126,222/0x4e384e/141 包/1170 inodes）；§4 增"LuCI 重建（build5/6，BUILD6_RC=0 21:13:49；`.config` CONFIG_PACKAGE_luci/…；+84 文件/0 删除；仅 3 个 apk db 文件变；99_x3_setup/wireless 未变）"；§1 加 `audit_5_addendum3.md`、`audit_4_addendum4.md`；§5/§6 Web 登录/URL/密码/HTTP 明文/重启丢失 |
| D4 | **`RE_X3.md`** | §12.1"最终 rootfs 4,589,526 `3b3888d4…` 110 包 0x4607d6"；§12.3 无 LuCI | §12.1 更新或加 §13"LuCI 增量"（新 shas/141 包/1170 inodes/Web 栈；`/etc/config/uhttpd` 仅 HTTP 80、无 HTTPS；登录/口令；重启丢失）；§12.3 增 LuCI 重刷记录 |
| D5 | `reports/port_build.md` | 无 LuCI 说明；§2.3/§3 只 wpad/WiFi；build 状态到 build4；root 口令句"Web 不适用" | 增 LuCI 段落：`.config` 选择（`luci`/`luci-light`/`luci-base`/`luci-mod-admin-full/network/status/system`/`luci-app-firewall/package-manager`/theme/bootstrap/i18n zh-cn/`rpcd`+mods/`uhttpd`+mod-ubus/`cgi-io`/`ucode`+mods/`liblucihttp`）；build5/6（21:11/21:13，BUILD6_RC=0）；rootfs 5,126,222/1170 inodes/141 包；Web：uhttpd 0.0.0.0:80、**无 HTTPS**（无 px5g/openssl；listen_https 无效）、登录 `admin/change-me-wifi`（若改）或 `root/f1ber…`、LuCI 修改重启丢失、`/ubus`/cgi-io、`luci-app-package-manager`；"root 口令"句补 Web 登录说明；`out/说明`/`SHA256SUMS` |
| D6 | `reports/flash_exec_log.md` | 到 20:52 旧 WiFi 镜像；无 LuCI | 追加 §6"LuCI 重建（build6；shas；rootfs 5,126,222；141 包）"+"§7 LuCI 重刷与 Web 验收（rollback SSH → A → flash → postcheck 11/11 → curl/浏览器登录 → 二次重启再验 11/11 + Web；实际输出）" |
| D7 | `reports/audit_4_addendum4.md` | 不存在（audit-4 的复核仅在 `/tmp/audit4/`：`final_check4.py` 95 PASS、`rootfs4`、`new4.list`） | audit-4 落盘（我本轮已实跑 final_check4 PASS 95/0，见 §1.1） |
| D8 | `x3_flash.py` docstring | postcheck 说明未提 Web 3 项；`write_test` docstring 旧 total 0x438eac/0x19befe6；preflight "~35MB"（现 ~10MB）；`postcheck` `--mode auto` 说明 | 补 postcheck Web 说明/auto 条件（修后）；更新 stale 数字（低） |
| D9 | `out/build/wireless.x3.conf` / `build/SHA256SUMS.txt` | 已含（5740da7b）✓ | 无需改；注意若改 rootfs（B4）需重生成 |
| D10 | `flash_plan` line 40/87 "auto … 22 开且 23/80 关" | 修 B3 后应改"22 开且 23 关→openwrt；否则 stock（80 开不影响，LuCI 镜像 22+80 同开）" | 同步 |

---

## 6. 建议执行顺序（按选择）

### 6.1 若采纳推荐 A（`admin/change-me-wifi` + root 保留 `f1ber`）
1. **改 `x3_flash.py`**：B1（403 接受 + `/` 200 index 检查）、B2（`wget -q -O - http://127.0.0.1/ | grep -o LuCI` 或 `/luci-static/...`）、B3（auto 只看 22/23）、B5（HTTP 重试 15s）、B6（口令常量/超时；可选增 `admin/change-me-wifi` 检查）。
2. **改 rootfs**：`/etc/config/rpcd` 追加：
   ```
   config login
       option username 'admin'
       option password '$6$<salt>$<hash(change-me-wifi)>'
       list read '*'
       list write '*'
   ```
   （`<hash>` 用 host `crypt.crypt('change-me-wifi', crypt.mksalt(crypt.METHOD_SHA512))`；写入 `base-files/etc/config/rpcd` 或 `target/linux/airoha/en7523/base-files/etc/config/rpcd`——按工程现有做法；确认打包进 rootfs。）→ `make -j3`（~2–3min；`BUILD7_RC=0`）→ `x3_image_pack.py pack …` → `x3_verify_out.py` PASS → `check_local_images`/preflight 本地部分 PASS → 更新 `out/SHA256SUMS.txt`、`out/build/SHA256SUMS.txt`、`out/说明.txt`、README/RE_X3/flash_plan/postcheck **新 shas**（KernelB.bin/pad 因 HDR2 rlen 变化而变；RootfsB.bin/pad 变；Image/dtb 不变；tclinux_info 新 `0x4e…`）。
3. 快速复核（audit-4 final_check5 / 我）：结构/strings/尾部/sha/`out/` 一致；`x3_flash.py` 语法 + mock（`postcheck --mode openwrt` 对合成 403/200 输出；auto 对 22+80 场景）。
4. 用户确认（§8 补充 Web 口令/范围/风险：HTTP 明文、WiFi 同口令、LuCI 修改重启丢失、重刷风险）。
5. `rollback --reboot`（当前 OpenWrt 旧镜像，SSH）→ 等 60–90s → `postcheck --mode auto`（stock A；`A slot`；`mtd1ro/2ro=28c9`）。
6. `preflight`（预期 **16 PASS + 2 FAIL**：KernelB/RootfsB==stock B；确认 A 槽/flagA/B/bootflag/mem/ping/wget/本地镜像结构 PASS；不要求全 PASS；不跑 write-test/stockB）。
7. `flash --reboot`（新 out/）→ 等 60–90s。
8. `postcheck --mode openwrt`（修后 **11/11 PASS exit 0**；#9 `HTTP 80 index page` + `/cgi-bin/luci/ login page`（403+header）+ #10 root/f1ber（+admin/change-me-wifi）+ #11 本机 `/` 200）→ 人工再核对 dmesg/overlay/WiFi。
9. **Web 验收**（curl + 浏览器）：`/` 200；`/cgi-bin/luci/` 403 + `X-LuCI-Login-Required: yes`；登录 `admin`/`change-me-wifi`（root/`f1ber…` 亦可）→ 302 + `sysauth_http` → GET 200 概览（中文）；错误口令回登录页；`ubus call session login` admin/change-me-wifi 与 root/f1ber 均含 `ubus_rpc_session`；`/ubus` 未登录受限；`cgi-*` 需登录。
10. 二次重启：`sync; reboot` → 等 → `postcheck --mode openwrt` 再 11/11；浏览器再登录（admin/change-me-wifi 仍有效——rpcd 配置在 squashfs）；`/etc/config/wireless` sha 5740da7b；AP `X3`/`X3_5G` 客户端重连；`mtd1ro/2ro=40e5`、A 槽 mtd3ro/mtd6ro stock。
11. `flash_exec_log.md` 追加实际结果；文档终稿。
- **回 A 备用**：`rollback --reboot`（SSH；250e→mtdblock1/2→28c9→reboot）→ stock A（`root=mtdblock5`、`kernel 0`）；此时 Web（原厂）用原厂 admin/`hg2x0334450` + 后门；OpenWrt 的 admin/change-me-wifi 仅 B 槽用。

### 6.2 若采纳 B（root=change-me-wifi，用户名 root）
- 改 `99_x3_setup` `HASH`（`$6$`）；`x3_flash.py` #10 密码同步为 change-me-wifi（+ 可选 admin 无）；重打包/更新 shas/文档同 6.1；Web 登录 `root`/change-me-wifi；SSH/串口 root=change-me-wifi；stock A 仍 f1ber。
- 若用户同时期望 `admin` 用户名 → 仍需 A 的 rpcd admin（可 root+admin 都 change-me-wifi？无必要；A 更简单）。

### 6.3 若暂不重建（过渡：先刷现镜像让 Web 可用）
- 至少修 **B1/B2/B3/B5**（`x3_flash.py` 不改镜像）；`preflight`/rollback/flash 同上；Web 登录按 `root`/`f1ber@dm!n334450` 告知用户（**不要**说 change-me-wifi）；`postcheck --mode openwrt` 修后 11/11（#10 root/f1ber 有效；若加 admin 检查则 FAIL，故过渡期只保留 root 检查）；随后如需 change-me-wifi 再按 6.1/6.2 重建重刷。
- **不推荐**：不修 B1/B2/B3 就刷——新镜像 `postcheck --mode openwrt` 必 9/11 exit 1、auto 必误判，验收记录会自相矛盾（Web 明明可用却报 FAIL），且 auto 默认失败。

---

## 7. 未核/残余风险（如实保留）

1. **新镜像未实机启动**：uhttpd/LuCI/rpcd 首启、`/`→`/cgi-bin/luci/` 403、登录 302/cookie/200、中文、`/ubus`、cgi-io、`admin` 虚拟账号（若加）、WiFi+Web 并发、二次重启 Web —— 均以源码/静态 + 本地 mock 推断，需刷后按 §6 验收。
2. `luci` ucode 在 ARM 上的运行（ucode/模块/模板编译产物）无法在本机执行；`ucode` 搜索路径/依赖已静态核对。
3. `ubus call session login` 的 musl `$1$`/`$6$` crypt 未在 ARM 上实跑（host crypt 复算 + musl 源码核对）；旧镜像 shadow 值实测一致。
4. 80 端口从主机 192.168.1.15 可达性未在新镜像实测（SSH 22 已通、firewall lan ACCEPT、uhttpd 0.0.0.0:80 静态成立；主机当前 80 对旧镜像被拒是旧镜像无 uhttpd）。
5. change-me-wifi/admin 方案未实机验证；`$6$` 由 host crypt 生成、musl `crypt_sha512` 支持（源码）；若选 md5 `$1$` 则更保守（与现 root 同型）。
6. 重刷：`flash` 5MB+28MB 写耗时/失败/断电同前（已实测过 5MB/28MB：4.2s/20.9s）；`rollback` SSH 在新 LuCI 镜像上未实测（与旧镜像同路径；旧镜像 20:32 实测成功）。
7. audit-4 的 LuCI rootfs 复核（final_check4 95/0）只在 `/tmp/audit4`；未落盘 reports/（D7）。
8. 代码级：`postcheck` 的 `SSH reachable` 依赖 SSH 命令返回码（最后一条 pipeline 的 `tail`）；`dmesg|grep` 无匹配不影响 rc；新镜像 `dmesg` 含大量 mt76/eth 日志 → tail -40 截断，检查只看 `mount_root|overlay|...` 行是否落在最后 40 行（`grep` 后再 `tail`，只保留匹配行 → 应含 mount_root/overlay；若日志极多仍可能挤掉早期 mount_root 行，**建议 `grep` 不 `tail` 或 `tail -80`**——低风险，注意首启 dmesg 中 `mount_root: …tmpfs overlay` 是判定项之一，若被 `tail -40` 截掉会看不到；`postcheck` 仅打印不断言，人判读时留意）。
9. `luci` 的 `system`/`network` 页面写入实际走 `uci`/`ubus` 直接改 `/etc`（tmpfs）与 `rpcd`；重启丢失已述；`luci` 的"重启"按钮可用；无持久化。

---

## 8. 状态声明

- 本轮**未写任何 flash/mtdblock/flag、未 reboot、未改配置、未上传/下载镜像到设备、未用 REA MCP、未改任何既有文件**（仅新增本文件）。
- 设备侧只读：SSH 查询（cmdline/uname/`/www`/init.d/ports/shadow/sha/uptime/`ubus list`/`ubus call session login`（旧镜像 `Not found`））；`postcheck --mode auto`（旧镜像，8/11，预期；只写 `/tmp` 测试文件与 `/etc/_wtest` 即删）；未触发后门（auto 走 openwrt 分支）。
- 设备最终状态：B 槽旧 OpenWrt 运行（root=/dev/mtdblock9、bootflag=1；mtd7ro=568b3ece…、mtd10ro=300133fd…）；flagA/flagB=40e51ca7…（B）；A 槽 stock（mtd3ro=e4df7f7d…、mtd6ro=f9891045…）；与审核开始时一致。
- 主机侧：HTTP 9010 服务新 `out/`；`/tmp/audit4/final_check4.py` 实跑 PASS 95/0；未改动 `/tmp/audit4` 与构建树。
