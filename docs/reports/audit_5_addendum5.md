# audit_5 增补 5（M2 收尾复核：N1–N6 / B5 修复核对 + postcheck 16 项逻辑 + 文档/runbook + GO/NO-GO）

> 审核员：audit-5（独立，不参与实现）。时间：2026-12-30 22:05–22:40（Asia/Shanghai）。
> 范围：`tools/x3_flash.py`（postcheck 16 项，22:0x 版）、`out/`+`out/build/`（21:40 打包，未重编）、`out/说明.txt`、`reports/{README,flash_plan,M2_M3_plan}.md`、`RE_X3.md`、`reports/port_build.md`、fstools `fopivot`/`overlay`/`ramoverlay` 源码、`/proc/mounts` 语义、LuCI 模板（`admin_status/index.ut`、`header.ut`、`footer.ut`）、`net/dsa`/`airoha_eth`/`airoha_ppe`（P2-1 交叉）、设备只读实测（`postcheck --mode auto`）、主机 mock（403/302/cookie/瞬时故障重试）与合成 `/proc/mounts` 测试。
> 约束：**未写设备、未 reboot、未改配置、未上传/下载镜像、未用 REA MCP、未改任何既有文件**（仅新增本文件）。设备侧：只读 `postcheck --mode auto`（stock A；telnet 已开（此前后门，RAM 态）→ 未再触发后门；RootShell 只读命令）。主机：临时 mock server/合成文件（/tmp/a5t）。
> 设备状态（22:2x）：**原厂 A 槽在线**（`root=/dev/mtdblock5 bootflag=0`、4.4.115 2024-04）；端口 22 关、23 开（后门 RAM 态）、80/443 开；B 槽未动（旧 WiFi 版 `568b3ece…`/`300133fd…`，cmdline B 五元组 `0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4607d6`）。

---

## 0. 结论先行

### 0.1 判定

| 项 | 结论 |
|---|---|
| **M2 镜像/产物（未重编）** | **PASS**（与 addendum4 相同）：`out/KernelB.pad 45b80f88…`、`out/RootfsB.pad 4eb1af15…`、`root.squashfs 30b0a1c9…`、`dtb 53e5131e…` 均未变；`x3_verify_out.py` PASS（`B tclinux_info five: ['0x39f1fc','0x1f4c','0x39cf3b','0xcc','0x4e3a52']`）；`check_local_images` OK；`sha256sum -c` out 6/6 + build 7/7 OK。**本轮只改了文档与 `x3_flash.py`（postcheck）**，无需重新校验镜像。 |
| **N1（tclinux_info/HDR2/FIT/kernel@1 真值）** | **已修 ✓**：`out/说明:13`、`README:26,31`、`RE_X3:140`、`flash_plan:100` 全部为 `0x39f2fc / 0xecc1eb5f / 0x39f1fc / 0x1f4c / [0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52]`、KernelB.bin 3,797,756B；仅剩**历史段** `flash_plan:95`（15+2 旧记录）等（§4 P3）。 |
| **N2（说明"已上机"）** | **已修 ✓**：`out/说明:16` 改为"20:43 已上机的是上一版（旧 WiFi 版 `3b3888d4…`；8/8）；**本 M2 包（`30b0a1c9…`）尚未刷入**——刷后补记（16 项）"。 |
| **N4（§8 overlay/重刷/回滚/LuCI 页）** | **已修 ✓（3 处小措辞遗留）**：`flash_plan:5`（重刷 RootfsB 清 overlay；rollback 只写 flag 不清；勿用 LuCI 备份/刷写页）；`§8:111` 改为"M2 起持久 JFFS2 overlay；失败回退 tmpfs；重刷清 overlay；rollback 不清；勿用 LuCI 固件页"；`§8:114` 持久；`out/说明:17` 同。遗留：`§8:114` "原厂 Web 口令"措辞（见 P2-1）、`§8:114` "改 WiFi/口令或停用 admin" 不精确（见 P2-1）、`§8:115/117` 授权选项仍 M1/旧链（见 P2-2）。 |
| **N5（flow offload 口径）** | **部分修（P2 措辞）**：已改"AP/桥接无 forward→无 flow/无 PPE 硬件 offload；WiFi offload=M3；M2=配置就绪+软件 flowtable"；但 **"硬件 PPE 仅在路由/NAT 模式生效"仍是未实测断言**（audit-4 判"不生效"；本审静态倾向"路由/NAT 下可绑定 PPE" → 未实测前应写"**仅路由/NAT 模式才可能生效（待实测）**"）；`flow add @ft` 应为 `flow offload @ft`（`flash_plan:103`、`M2_M3_plan:14`）；`flash_plan:100` "hw flowtable" 字样；`M2_M3_plan:14` 验收仍"证 hw offload"（应移 M3/路由实测）。见 §4 P2-3。 |
| **N6（M2-4/M2-5 范围）** | **已修 ✓**：`M2_M3_plan:16/17` 明确"build8 无 iperf3/无 AIROHA_THERMAL → M3 镜像内置"；`out/说明`/README 未再声称 M2 含 iperf3/thermal；`M2_M3_plan:30-37` 没做清单仍列 M2-1..M2-3 为"没做"（陈旧，P3）。 |
| **B5/P2-3（postcheck 16 项）** | **已修 ✓（静态+mock+/proc/mounts 推演通过；3 个 P3 边界）**：等 `overlayfs:/overlay`+`jffs2`（38×2s≈85–95s）、`mtd rootfs_data`、`persistent overlay`、`etc writable (overlay)`、`cmdline tclinux_info B (M2)`；`_http` 5×2s、ubus 4×、本机 GET 4×、表单登录 4×；死 except 删；口令常量 `OPENWRT_ROOT_PW/ADMIN_PW` + env `X3_ROOT_PW`/`X3_ADMIN_PW`；`auto` p==22。**未见逻辑性必错；16 项计数正确；失败分支不会假通过**。见 §2。 |
| **B6（硬编码）** | 接受（验收脚本）；已常量化+env；仍建议：env 口令含 `'`/`&`/`%` 等特殊字符时 `_ubus`/表单会坏（默认值安全）→ 文档注明/或 `shlex.quote`+`urlencode`（P3）。 |
| **M2 可刷性（GO/NO-GO）** | **GO for flash**（产物未变、postcheck 逻辑闭合、stock A 状态正常、auto 实测正常、A 槽保护/回退路径同前、无新阻塞）。**"审到零 bug"**：静态未发现新 P0/P1；剩余为 **P2 文档措辞（不重编、刷前/随手可改）** + **P3** + **刷后实机闭环项**（§3）。建议：先改 §4 的 P2-1/2/3（~10 分钟、纯文档）→ 用户确认 §8（按 P2-2 更新授权项）→ `flash --reboot` → `postcheck --mode openwrt` 期望 **16/16** → 按 §3 验收。 |

### 0.2 关键核对结论（回答 lead 的 ①–⑤）

1. **`/proc/mounts` 判据 ✓ 正确**：fstools `mount.c:124` `snprintf(overlay, ..., "overlayfs:%s", rw_root)`，`fopivot("/overlay","/rom")` → 源码/目标 `overlayfs:/overlay / overlay rw,noatime,lowerdir=/,upperdir=/overlay/upper,workdir=/overlay/work 0 0` → `grep -q "overlayfs:/overlay"` 命中 ✓（**旧镜像实测** `/proc/mounts` 曾为 `overlayfs:/tmp/root /`（`flash_exec_log:29`），同一格式；故 `/overlay` 时即 `overlayfs:/overlay`）。JFFS2 行：`/dev/mtdblock11 /overlay jffs2 rw,noatime 0 0`（`mount(v->blk="/dev/mtdblock11", …,"jffs2")` + `mount_move("/tmp","","/overlay")`）→ `grep -q jffs2` 命中 ✓。合成 `/proc/mounts` 实测：首启切后 ready=YES；切前（`overlayfs:/tmp/root`、无 jffs2）ready=NO；二启 ready=YES。
   - **注意（已按此设计，正确）**：首启 `jffs2_switch` 后 `umount2("/tmp/root", MNT_DETACH)` 只 detach 旧 overlay 根，**旧 ramoverlay tmpfs `/tmp/root` 会残留到重启**（`cp -a /tmp/root/upper/* /` 还要用它）→ 首启 `mount`/`/proc/mounts` 可同时出现 `overlayfs:/overlay`、`jffs2` 与 `tmpfs /tmp/root`。postcheck 未断言"无 `/tmp/root`"（只判 overlay+jffs2）→ **正确**；`M2_M3_plan:13` "而非 `/tmp/root`" 需注"首启可能残留；判据=overlay+jffs2；二启后无 `/tmp/root`"（P3）。
2. **等 overlay 循环**：`for i in range(38)` 每次 `ssh + sleep(2)` ≈ 2.3–2.6s → 实际上限 **~85–95s**（注释/`flash_plan:102` 写"最多 75s/≤75s"略低，P3）；真实首启 S95done（JFFS2 mount 空 21MB NAND ≈ 秒级 + cp 小量 upper + pivot）预计 boot+4~15s → 数轮即过；若 `jffs2_switch` 失败留在 tmpfs → 循环耗尽后 `#7` FAIL（正确、不假绿）；仅当 JFFS2 首启极端慢（>~85s）才误超时（低概率；可改 `range(45)` 或注释改 ~95s）。`sh()` 的 `timeout=60`、`_ubus` 的 `timeout=30` 未捕获 `TimeoutExpired`（P3，异常会 traceback 退出 1，不假通过）。
3. **`_http`/表单登录/`len>1000`/cookie**：`_http` 对连接级异常重试 5×2s、对 `HTTPError` 立即返回（403 正常；5xx 不重试——但 overlay wait 已保证切换完成，uhttpd 5xx 概率极低，P3 可选加 5xx 重试）；`#16` 表单：POST `luci_username=admin&luci_password=change-me-wifi` → 302 `/cgi-bin/luci/` + `Set-Cookie sysauth_http=<sid>; path=/cgi-bin/luci/; SameSite=strict; HttpOnly` → cookie jar 跟随 → 200 概览；mock（含 2×连接重置、2×503 瞬时故障）→ `HTTP page check: True`、`form login after transient 503s: True (status=200 len=1700 cookies=1)` ✓；错误口令 → 403 `HTTPError` → 重试 4 次后 FAIL（不假通过）✓。**`len>1000`**：真实概览 = `header.ut`（4,436B 编译；渲染 ≥~2KB：doctype/meta/links/title/dark-mode script/noscript/tabmenu）+ `admin_status/index.ut`（1,672B：`<h2>`+`#view`+~1KB JS+`L.require`）+ footer（~1KB）→ 预计 **3–5KB**；mock 1,700；`len>1000` 余量大 ✓（真机确认）。`'luci' in body.lower() or 'admin' in body.lower()`：overview 含 `luci.js`/`/luci-static/`/`new LuCI`/`admin/...`（`L.require('ui')`、`instantiateView('status/index')`）✓；登录页含 `luci_username` ✓。
4. **`M2_TCLINUX` 正确性（U-Boot 实证）**：旧 B（`568b3ece`）parse：`fit_total 0x39f1b4`、`kernel@1 off 0x1f04`、`klen 0x39cf3b`、rootfs off `0xcc`、`rlen/data_len 0x4607d6`；**当前 stock A 的 cmdline B 五元组正是 `0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4607d6`** → 证实 U-Boot B 五元组 = [FIT total, kernel@1 data off, klen, rootfs data off, rootfs len]；M2 对应 `[0x39f1fc, 0x1f4c, 0x39cf3b, 0xcc, 0x4e3a52]` → `M2_TCLINUX` 常量正确 ✓；刷后 cmdline 应含该子串（A 五元组仍 `0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a`）。**M3/改 dtb 重建后需更新该常量**（P3）。
5. **`auto`/stock 分支**：设备实测（22:2x，stock A，23 开后门开着）：`auto-detect: port 23 open -> stock` → `POSTCHECK stock: A slot (原厂 2024)`，exit 0 ✓；若 23 关、80 开 → p=80 → stock；M2 OpenWrt：22 开（先于 80）→ openwrt ✓；`--mode stock` 分支代码未改（正常）。`--mode openwrt` 对 stock A 会 `port 22: CLOSED` → exit 1（正确）。
6. **16 项计数**：8 基础（SSH/cmdline/kernel/mtd9/rootfs_data/br-lan/overlay/etc）+ flags + MAC + tclinux + HTTP page + ubus root + local GET + ubus admin + form login = **16** ✓；`ok=all`→`sys.exit(0/1)` ✓；`#7` 失败时 detail 会显示 `tmpfs/ramoverlay`（`'/tmp/root' in out`）✓。

---

## 1. 本轮实际检查（证据）

- 产物未变：`sha256sum out/KernelB.pad=45b80f88…`、`RootfsB.pad=4eb1af15…`、`out/build/root.squashfs=30b0a1c9…`、`dtb=53e5131e…`；`x3_verify_out.py` → `RESULT: PASS`；`check_local_images` OK `{'kern_fit': 3797500, 'kern_len': 3788603, 'rootfs_len': 5126738, 'rootfs_total': 5127622}`；`sha256sum -c` out 6/6、build 7/7 OK。
- `python3 -m py_compile tools/x3_flash.py` → OK；`M2_TCLINUX`/`OPENWRT_ROOT_PW`/`OPENWRT_ADMIN_PW` 常量（`x3_flash.py:33-36`）与 postcheck 实现一致（`c('` 共 16 处：415–425、443、456、462、464、482）。
- 合成 `/proc/mounts`（/tmp/a5t）：首启切后（含残留 `tmpfs /tmp/root`）→ `overlayfs:/overlay` ✓、`jffs2` ✓、`out` grep 同时含两者；切前（`overlayfs:/tmp/root`、无 jffs2）→ 不 ready；二启 → ready、无 `/tmp/root`。
- mock（flaky LuCI：GET 2×连接重置、POST 2×503 后成功）：`HTTP page check: True`（st1 200/st2 403/hdr yes/get attempts 3）；`form login after transient 503s: True`（200/1700B/cookies=1/post attempts 3）。
- 设备：`postcheck --mode auto` → stock A（见 §0.2-5）；端口 22 关/23 开/80 开/443 开；`cmdline` 见旧 B 五元组（见 §0.2-4）。
- 文档：`out/说明:13,16,17`、`README:26,31,46,47`、`RE_X3:138-141`、`flash_plan:3,5,98-106,111-115`、`M2_M3_plan:7,13,14,16,17` 已读；旧值 grep 仅剩历史段（`flash_plan:95`、`M2_M3_plan:7` 明确标"上一版/旧"、`README` 历史重建段）→ 见 §4。

---

## 2. postcheck 16 项逐项（静态/推演；实机待刷后）

| # | 项（代码行） | 判据 | 结论/边界 |
|---|---|---|---|
| 1 | SSH reachable（415） | `rc==0` | ✓；`sh()` 60s 超时未捕获（P3） |
| 2 | cmdline root=mtdblock9 & bootflag=1（416） | 子串 | ✓（U-Boot/flag 不因 rootfs_data 变） |
| 3 | kernel 6.18（417） | 子串 | ✓ |
| 4 | mtd9 RootfsB_Data（418） | `/proc/mtd` | ✓ |
| 5 | mtd rootfs_data（419） | `'rootfs_data' in out` | ✓（`/proc/mtd` 标签；小写唯一命中） |
| 6 | br-lan 192.168.1.13（420） | 子串 | ✓ |
| 7 | persistent overlay（421） | `overlayfs:/overlay`+`jffs2` in out | ✓（§0.2-1/2；首启残留 `/tmp/root` 不误伤；失败时 detail=tmpfs/ramoverlay；**首启切后**必过；**留在 tmpfs** 必败） |
| 8 | etc writable (overlay)（422） | `etc_writable` | ✓（JFFS2 上 `touch/rm`；写 JFFS2 无害） |
| 9 | mtd1ro/mtd2ro B-flag（423） | `count(40e51ca7…)>=2` | ✓（flash 写后） |
| 10 | mac lan1/gdm（424） | `f0:11:22:33:44:50` in out.lower() | ✓（同旧镜像，M1 实测过） |
| 11 | cmdline tclinux_info B (M2)（425） | `0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52` | ✓（§0.2-4；旧镜像/B 旧值不匹配→仅 M2 过；**M3 需改常量**） |
| 12 | HTTP 80 LuCI page（443） | `/` 200+luci；`/cgi-bin/luci/` 403+`x-luci-login-required: yes`+(luci\|luci_username) | ✓（mock）；`_http` 5×2s 重试；HTTPError 不重试（P3） |
| 13 | ubus session root（456） | `ubus_rpc_session` | ✓ 默认 `f1ber@…`；改 root 后需 `X3_ROOT_PW`（detail 已提示）；`_ubus` 4×；env 特殊字符 caveat（P3） |
| 14 | uhttpd local GET /（462） | `wget -q -O /tmp/_luci_pc.html http://127.0.0.1/`+`grep -oi luci` | ✓ 4×；200 index 含 `LuCI`；`rm -f`；SSH warning 不含 luci |
| 15 | ubus session admin（464） | `ubus_rpc_session` | ✓（99 追加 admin；`$1$`→crypt；ACL*） |
| 16 | HTTP form login admin/change-me-wifi（482） | POST→302+cookie→GET 200；`len>1000` 且 luci/admin | ✓ mock（含瞬时 503 重试；错误口令→403→4 次后 FAIL）；`len` 预计 3–5KB（§0.2-3）；env 含 `&` 等需 urlencode（P3） |

- `--mode auto`：`p==22→openwrt else stock`（376-383）；stock A 实测 23/80→stock ✓；M2 OpenWrt 22+80→openwrt ✓。
- 退出码：`ok=all(...)`；`POSTCHECK PASS/FAIL (n/16)`；exit 0/1 ✓。
- 预计首启成功时 strict 16/16；若 `jffs2_switch` 失败 → #7 FAIL（其余可过）→ 15/16 exit 1 ✓；若 `jffs2` 极慢 >~85s → #7 可能误 FAIL（P3，建议 `range(45)`）。

---

## 3. 首启/二次重启验收步骤（补充/细化；在 `flash_plan §7.6` 基础上）

**刷前**：当前 stock A（22 关、23 开/或关、80/443 开）；`flash --outdir out --port 9010 --reboot`（不跑 preflight 全量/stockB/write-test；B 旧 custom 可覆盖；A 槽保护）；下载/写/读回/flag/reboot。
**首启（等 ≥90s；postcheck 自身会等 overlay ≤~95s）**：
1. `postcheck --mode openwrt`（或 `--mode auto`）→ **16/16 PASS**；核对输出：cmdline `tclinux_info=…,0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52`（A 五元组不变）；`/proc/mtd` 见 `mtd11 rootfs_data`、`mtd12 config`；`/proc/mounts` 见 `overlayfs:/overlay`、`/dev/mtdblock11 /overlay jffs2`（**首启可能同时残留 `tmpfs /tmp/root`，正常；二启应无**）；`/rom` squashfs。
2. `logread | grep -iE 'jffs2|overlay|mount_root'`：首启应见 `no usable overlay filesystem found, using tmpfs overlay`（preinit）、`no jffs2 marker found`（jffs2_switch 前）、`performing overlay whiteout`/`synchronizing overlay`（或等价）+ 内核 `jffs2` 信息；二启应见 `switching to jffs2 overlay`。**不应**见 `failed - mount -t jffs2`/`fallback to ramoverlay`。
3. `df -h /overlay`（jffs2 ~21MB）；`touch /etc/_p; sync`；`grep -c "username 'admin'" /etc/config/rpcd`==1；`uci show rpcd | grep -c '=login'`==2；`grep '^root:' /etc/shadow`=`$1$x3salt$…`（改前）；`/etc/uci-defaults/` 不含 99_x3_setup；`uci show firewall | grep flow_offload`=1/1；`cat /etc/config/wireless`（ch9/HE40/noscan=1、ch153/HE80）。
4. **Web**：`curl -sI /`→200；`curl -sI /cgi-bin/luci/`→403+`X-LuCI-Login-Required: yes`；浏览器登录：**用户名 `admin`（把预填的 root 改成 admin）、口令 `change-me-wifi`** → 概览；另试 `root`/`f1ber@dm!n334450`；错误口令→回登录页提示；登出；各页（状态/网络/无线/防火墙/系统/包管理/启动项）无 RPC 报错（`rc`/`system`/`luci`/`cgi-*`）；`curl` 表单登录（`302` + `sysauth_http` + 200）。
5. **先做 postcheck 再改密**：改 root 口令（Router Password）→ `ubus call session login root` 用新口令成功、admin/change-me-wifi 仍可；重启后新 root 持久；**此后 `postcheck` #13 需 `X3_ROOT_PW=新口令`**（或直接跳过/以 admin 为准）。admin 口令/停用需 SSH：`uci del rpcd.@login[1]`（或改其 password）+ `uci commit rpcd`（overlay 持久；改前先 `uci show rpcd` 确认索引）；**Router Password 不改 admin**。
6. **持久性**：LuCI 改 `系统→主机名`（或 `无线` 改 SSID/口令）→ 保存/应用 → `reboot` → 重新登录/配置保留（WiFi SSID/口令改了要重连；若仅测持久建议先改主机名，别改 SSID 以免失联）；`/etc/_p` 仍在；`/etc/config/wireless` overlay 改动生效（改 SSID 后 `uci show` 持久；回退可删 overlay 文件/重刷）。
7. **WiFi/noscan**：`iw dev` 两 AP；`iw dev phy0-ap0 info` → ch9/width **40MHz**（HE40）；5G ch153/HE80 80MHz；客户端连接（原 SSID/PSK 未改时自动重连）/上网/`station dump` 速率；异常回退 `uci set wireless.radio0.noscan=0; uci commit wireless; wifi reload`（持久）。
8. **flow offload**：`uci show firewall | grep flow_offload`=1/1；`nft list flowtables`（或 `nft list ruleset | sed -n '/flowtable ft/,/}/p'`）→ `flowtable ft { hook ingress priority 0; devices = { "lan1", "lan2", "lan3", "lan4"[, "phy0-ap0","phy1-ap0"] }; counter; flags offload; }`（预期；`flags offload` 视 hw 分支）；`nft list ruleset | grep -n 'flow offload @ft'` → `meta l4proto { tcp, udp } flow offload @ft;`；`logread | grep -iE 'flow|offload|hardware'`（应无 "Hardware flow offloading unavailable"；若有 → 记录，hw 回退软件）；`ls /sys/kernel/debug/ppe/`、`cat /sys/kernel/debug/ppe/bind`（AP 模式预期空/无 flow）；**记录"AP/桥接无 forward → 无 flow/无 PPE 硬件 offload；实际 offload 仅路由/NAT 模式可验（M2_M3_plan §4；未做则写限制）"**；**不要**据此宣称硬件已生效。
9. **A 槽/flag**：`sha256sum /dev/mtd3ro /dev/mtd6ro` = stock；`mtd1ro/2ro`=40e5；`mtd7ro/mtd10ro`=`45b80f88…`/`4eb1af15…`；**LuCI"刷写固件"页**：不要使用；如要确认安全性：可选上传一个 M2 pad/随便文件看被拒（`The uploaded image file does not contain a supported format`/校验失败），并核对 `mtd7ro/mtd10ro` 未变（不写 flash）。
10. **二次重启**：`sync; reboot` → 等 ≥90s → `postcheck --mode auto`（或 openwrt）**16/16**；Web 登录（admin/change-me-wifi；root 新/旧口令）；`/etc/_p`、主机名/配置、WiFi、`/proc/mtd`/`mount`（二启应无 `/tmp/root`、`switching to jffs2 overlay` 出现）、`tclinux_info` 新五元组、A 槽未变、`grep -c admin` 仍 1（99 不再执行）。
11. **回退**：需要时 `rollback --reboot`（SSH；250e→28c9）→ stock A；`postcheck --mode auto`→stock A；`preflight` 预期 16 PASS+2 FAIL（M2 B custom→KernelB/RootfsB FAIL）；`rollback` 不清 overlay（回 B 不重刷可见旧 overlay；`flash --reboot` 重刷才清）；回 A 后若再刷 M2 用 `flash --reboot`（清 overlay）。
12. **记录**：`flash_exec_log.md` 补 M2（build8、21:33 rollback、flash、postcheck 16/16、Web、持久、WiFi 40MHz、flowtable、二次重启、实际值/异常）；`audit_4_addendum5` P2-1 路由实测裁决；更新 `out/说明` "已上机"、README/RE_X3 状态、audit 列表。

---

## 4. 文档/一致性剩余清单（P2 建议刷前改；P3 随手）

| # | 级别 | 位置 | 问题 | 修改 |
|---|---|---|---|---|
| P2-1 | P2（用户/安全措辞） | `out/说明:14`、`flash_plan:114`（§8） | "`admin`/change-me-wifi（**原厂 Web 口令**）"/"与原厂 Web 口令一致" —— **不实**：原厂 Web 为 `admin`/MAC 派生 `hg2x0334450`（`RE_X3:25` 亦记）；change-me-wifi 是 **WiFi 口令** + 用户指定的 Web 密码；且 §8 "可登录后改 WiFi/口令或停用 admin" 不精确（Router Password 只改 root；admin 改/停需 SSH 改 rpcd） | 改"`admin`/change-me-wifi（用户指定 Web 密码，与 WiFi 口令相同；原厂 Web 实为 admin/MAC 派生口令）；`root`/f1ber 亦可；若在意安全：LuCI 可改 root 口令/WiFi 口令，**admin 的 change-me-wifi 需 SSH 编辑 `/etc/config/rpcd` 改 password 或删除其 `config login` 段（overlay 持久）**"；`out/说明:14` 同步 |
| P2-2 | P2（授权/状态一致性） | `flash_plan:3`、`§8:115/117`；`RE_X3:149`；`README:4,30` | ① `flash_plan:3` 同一行前段"当前设备=原厂 A 槽"、后段旧尾句"**当前 X3 = OpenWrt 在 B 槽运行**"自相矛盾；② §8 授权范围仍"□ stockB + flash（覆盖 B 槽刷 OpenWrt **M1**）"、流程仍 `preflight→write-test→stage1-flag→[stockB→rollback→…]→flash`——**M2 当前路径是 stock A → 直接 `flash --reboot` → postcheck 16/16（不跑 write-test/stockB；B custom 覆盖）**；③ `RE_X3:149` 仍"当前 X3 = OpenWrt 在 B 槽运行"+"已知事项：tmpfs overlay/2.4G 20MHz/M1 不含 flowtable"；④ `README:4` "已构建待审/待刷"、`README:30` "preflight → PREFLIGHT PASS（18 项）"（M1 首刷历史；当前 B custom→16 PASS+2 FAIL） | ① 删/改 `flash_plan:3` 旧尾句为"（历史 20:16–20:47 记录；当前 A 槽、M2 待刷）"；② §8 增加选项"**□ 直接 flash M2（当前 A 槽；不跑 write-test/stockB；rollback→flash 不适用/可选）**"，"M1"→"M2（LuCI+持久 overlay+flow offload 配置+noscan+admin）"；③ `RE_X3:149` 标"（M1 历史；当前 22:0x 设备=原厂 A 槽、M2 待刷）"，"已知事项"改"M1 时；M2 起持久 overlay/noscan/flowtable 配置"；④ `README:4` 改"已审（audit-4 addendum5 78/78；audit-5 addendum4/5）待刷"；`README:30` 加"M1 首刷历史；当前 B custom+M2 待刷 → preflight 16 PASS+2 预期 FAIL（18 项）" |
| P2-3 | P2（flow offload 口径） | `out/说明:17`、`flash_plan:100,103`、`M2_M3_plan:14` | ① "硬件 PPE offload 只在路由/NAT 模式生效"/"仅在路由/NAT 模式生效" —— 未实测断言（audit-4 判不生效；本审静态判可能生效；AP 无效果是硬结论）→ 改"**仅路由/NAT 模式才可能生效（待实测；AP/桥接无效果）**"；② `flow add @ft` → **`flow offload @ft`**（模板 `meta l4proto { tcp, udp } flow offload @ft;`）；③ `flash_plan:100` ④"让 fw4 的 **hw** flowtable 覆盖 AP 设备"→"flowtable（含 AP 设备；hw 待路由实测）"；④ `M2_M3_plan:14` 验收"`/sys/kernel/debug/ppe/bind`…或 `dmesg`/`nft -s` 证 hw offload"→"M2 验收=flowtable/flow offload 规则就绪+AP 无 flow；hw/PPE 验证移至 M3/路由实测（audit-4/5 分歧以实机裁决）"；⑤ `flash_plan:103` `grep -A4 flowtable` → `nft list flowtables` 或 `sed -n '/flowtable ft/,/}/p'`（`-A4` 不含闭括号）；⑥ ⑨ 句中"`grep -c "root:x3salt" /etc/shadow`?（hash 非明文）"清理为"`grep '^root:' /etc/shadow` → `$1$x3salt$…`" |
| P3-1 | P3（历史段） | `flash_plan:94-96`；`M2_M3_plan:30-36,47-48` | §7.5"本次实测 15 PASS+2"（旧版；当前 18 项=16+2）与"方案 A /etc tmpfs…持久留 M2 方案 C"为 M1 历史 → 标"（M1 历史）"；`M2_M3_plan` 没做清单 1–4 已做（LuCI/overlay/flow 配置/WiFi 优化）→ 改为"已完成待刷验证 / 剩余：M2-4/5→M3、WED/NPU、基准"；`47/48` "M2 镜像内置 iperf3"→"M3 内置；M2 用 HTTP/nc" |
| P3-2 | P3（验收细节） | `M2_M3_plan:13`；`flash_plan:102`；`out/说明:17` | ① "`logread` 见 `switch2jffs` 一次" → 实际：首启 `no jfs2 marker found`/`performing overlay whiteout`/`synchronizing overlay`；二启 `switching to jffs2 overlay`（无 "switch2jffs" 日志串）；② "而非 `/tmp/root`" → 首启可能残留；判据 overlay+jffs2；二启后无；③ "最多 75s"→"≈95s（38×2s+SSH）"；④ "自动格式化 JFFS2" → "自动挂载/初始化 JFFS2（按需写入）"（JFFS2 空闪存可挂；无 mkfs 步骤） |
| P3-3 | P3（代码可选） | `x3_flash.py` | ① `sh()`/`_ubus()` 超时未捕获（TimeoutExpired→traceback；不假通过）；② `_http` HTTPError 5xx 不重试（overlay wait 已缓解）；③ env 口令含 `'`/`&`/`%` 时 `_ubus`/表单需转义（默认值安全）；④ `range(38)`→45 或注释同步；⑤ 顶部 docstring 未提 16 项；`M2_TCLINUX` 需随 M3 更新 | 可选（不阻塞） |
| P3-4 | P3（审核列表） | `RE_X3:145`、`README §3`、`README:47`、`flash_plan:3` | audit 闭环未含 `audit_5_addendum5`（本文件）、`audit_4_addendum5` 已列；`README` 加 M2 审核/修复；`flash_plan:3` "audit-5 条件 GO"→"audit-5 addendum5 PASS/GO" | 更新 |
| P3-5 | 备注 | `port_build.md` | 当前版（21:41）**已基本 M2-aware**：line 26/27（13 mtd、mtd11 rootfs_data、mtd12 config）、37、57（持久 overlay/重刷清 overlay）、59（待验证）均新；audit-4 P2-4 "port_build 仍 12 分区/mtd11=config/tmpfs/方案 C"与现文不符（可能 audit-4 读的是旧快照）；lead 可核对后决定是否还需改（如 56 行"M1 不含…PPE 有线 offload 留 M2"→M2 已配置/软件，hw 待 M3/路由） | 核对 |

---

## 5. 最终判定与建议

### 5.1 GO/NO-GO
- **M2 镜像/产物**：**PASS**（未变；verify_out/check_local/sha256sum 全过）。
- **postcheck 16 项**：**静态+mock+合成 `/proc/mounts` 通过**；`/proc/mounts` 判据经 fstools 源码+旧镜像实证正确；`M2_TCLINUX` 经旧镜像 U-Boot cmdline 实证正确；auto/stock 设备实测正常；无逻辑性必错。**实机 16/16 待刷后确认**。
- **N1/N2/N4/N6/B5/B6**：关闭（N5 余 P2-3 措辞）；**P2 文档项（P2-1/2/3）不影响镜像/刷写正确性，但影响"用户告知/验收表述/授权项"的准确性**。
- **GO/NO-GO**：**GO for flash**。建议顺序：① 改 §4 的 **P2-1/P2-2/P2-3**（纯文档，~10 分钟；`P2-2` 的 §8 授权项与用户确认一起）→ ② 用户确认 §8（M2 直接 flash 选项 + Web/口令/持久/重刷清 overlay/勿用 LuCI 固件页/HTTP 明文/change-me-wifi=WiFi 风险/无串口无自动回退）→ ③ `flash --outdir out --port 9010 --reboot`（当前 stock A；不跑 preflight 全量/stockB/write-test）→ ④ 等 ≥90s → `postcheck --mode openwrt`（或 auto）期望 **16/16** → ⑤ 按 §3 验收（Web 登录 admin/change-me-wifi 与 root/f1ber、overlay/持久、WiFi 40MHz、flowtable、A 槽、二次重启）→ ⑥ 记录 `flash_exec_log`、更新"已上机"、audit-4 addendum5 P2-1 路由实测裁决、P3 文档。**若要求"文档零 P2 才刷"：先改 P2-1/2/3 + P3-1/2/4（不重编镜像，不需重验产物），再刷。**
- **NO-GO 触发项**（若出现需停）：实机 16/16 出现非 P3 项失败（尤其 #7/#11/#16）；`jffs2_switch` 失败（`mount` 留 `/tmp/root`、`logread` 报错）；`tclinux_info` 与预期不符；Web 登录/持久异常；A 槽 sha 变化。按 §3 失败表/回退处理。

### 5.2 我明确未核（须刷后/或本报告范围外）
1. 新镜像真机首启 16/16；`/proc/mounts` 实际行；overview 实际长度；首启 JFFS2 实际耗时/日志；二启 `switching to jffs2 overlay`；首启 `/tmp/root` 残留实际是否出现。
2. `admin/change-me-wifi` 浏览器全链路（各页 RPC、改密、登出、cgi）；`root`/`f1ber`；改 root 后 env 路径；admin 改/停命令。
3. 首启 JFFS2 失败回退（ramoverlay）实测；断电自愈；`df /overlay`。
4. flowtable 实际（`flags offload`/devices/`logread` 是否 fallback）；**路由/NAT 下 PPE 是否真生效**（audit-4 vs audit-5 分歧，需实测）；noscan 40MHz 实际；LuCI 保存无线后 `noscan` 是否保留。
5. LuCI"刷写固件"页拒绝行为；Backup/Restore 实际。
6. `audit-4 addendum5` P2-1 结论与本审 §0.4 分歧的最终裁决（以实机为准）。
7. `port_build` 最终版本（lead 下一步改）；`flash_exec_log` M2 记录；`benchmark.md` M2/M3 数据；`m3_port_notes.md` 不在本轮。
8. 我不运行 `final_check5.py`/不改任何文件；`out/` 与 `/tmp/audit4` 未动；设备只读（A 槽 telnet 后门为先前 preflight 所开，未再改动；可 `enable=0` 或重启关闭）。

### 5.3 状态声明
- 本轮未写设备、未 reboot、未改配置、未上传/下载镜像、未用 REA MCP、未改任何既有文件（仅新增 `reports/audit_5_addendum5.md`）。设备侧仅只读 `postcheck --mode auto`（stock A；23 已开→未触发后门；RootShell 只读）；主机侧仅 `/tmp/a5t` 合成文件与本地 mock。
- 设备状态：**原厂 A 槽在线**（`root=/dev/mtdblock5 bootflag=0`，4.4.115 2024-04）；flagA/B=`28c910a5…`；B 槽=旧 WiFi 版（`568b3ece…`/`300133fd…`）；端口 22 关/23 开（后门 RAM 态）/80/443 开；与审核开始一致（未写）。
