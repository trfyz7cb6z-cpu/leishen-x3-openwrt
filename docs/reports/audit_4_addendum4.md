# audit_4 增补 4（LuCI / Web 管理后台增量审核 + 重刷前终检）

> 审核员：audit-4（独立，不参与实现）。时间：2026-12-30 21:15–21:29（Asia/Shanghai）；快照 21:28。
> 范围：新 rootfs（5,126,222 B，`bbd998f2…`）、新 `out/`/`out/build/`（21:14 打包）、`target/linux/airoha/en7523/base-files`、`/tmp/x3-ref/luci-src`+`packages-src`/`feeds.conf`/`.config`、`tools/x3_flash.py`（21:14 版，postcheck 11 项）、`reports/{README,flash_plan,port_build,flash_exec_log}.md`、`RE_X3.md`、`out/说明.txt`、`/tmp/x3_build{5,6}.log`、设备只读状态。
> 约束：**未写设备、未重刷、未改配置**；设备侧仅只读：端口探测、SSH 只读查询（`/proc`、`sha256sum /dev/mtdXro`、`ls`/`cat` 等）、host 只读 `postcheck --mode openwrt`（8/11，纯读+HTTP GET+ubus 登录尝试；无配置写）、`dd if=/dev/mtd10ro/7ro` 拉取当前 B 槽镜像作旧基线（只读，已核对 sha=旧 pads）。未改任何既有文件（仅新增本文件）；未用 REA MCP。
> 设备快照（21:16–21:20 只读实测）：**OpenWrt 6.18.54 在 B 槽运行（旧 rootfs = WiFi 持久化版，无 LuCI）**：`root=/dev/mtdblock9 ... bootflag=1`；mtd1ro/2ro=`40e51ca7…`；**mtd7ro=`568b3ece…`、mtd10ro=`300133fd…`**（= 上一版 pads；与拉回的 `old_KernelB.pad`/`old_RootfsB.pad` 逐字节一致）；A 槽 stock；`tclinux_info` B 五项 `…,0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4607d6`；`/etc/config/wireless` sha `5740da7b…`；`/etc/shadow` root=`$1$x3salt$…`；`/www` 空、无 uhttpd/rpcd；端口 22 开、23/80/443 关。

---

## 0. 结论先行

| 项 | 结论 |
|---|---|
| **① 新 rootfs（5,126,222 B，`bbd998f2…`）** | **PASS**。与旧 `3b3888d4` 文件级 diff：**+276 文件 / −0**；仅 3 个公共文件变化（`/etc/apk/world`、`/lib/apk/db/installed`、`scripts.tar.gz` —— 包数据库）；`99_x3_setup`/`authorized_keys`/`02_network`/`/etc/config/wireless`/`shadow`/`passwd`/`config/{dhcp,dropbear,firewall}`/preinit/wpad/内核模块等**逐字节未变**。新增全部属 31 个新包（LuCI 栈：luci* 21 个 + uhttpd/rpcd/cgi-io/ucode-mod/lib* 10 个，0 移除）；**manifest 141 == apk lists 141**；236 个真实新增文件均被唯一包拥有（余 40 个为 3 个 rc.d 软链 + 37 个 apk 元数据，正常）。squashfs xz/256K/bytes_used=5,126,222=文件长/inodes 1170。 |
| **② 新镜像（`KernelB.pad 43433be2…`、`RootfsB.pad 49aaefc0…`）** | **PASS**。自写独立校验器 **95 PASS / 0 FAIL**：HDR2 `0x54=0x4e384e`、CRC `0x0213d7d9`（FIT 未变）；FIT/Image 解压/sha1/load-entry 未变；Rootfs total `0x4e3bc2`、off_strings `0x4e39c0`、size_struct `0x4e3988`、data `(0xcc,0x4e384e)`、hash/strings/tail 0x1b4；U-Boot 读取窗口模拟 PASS；B 五元组 `[0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4e384e]`；flag 未变；容量 data 5.13MB ≤ 0x1bffc8c（余 0x171c43e ≈ 23.11 MiB，与 total 余量相等）。`KernelB.bin` 仅 `0x54`+（等值）CRC 变化，回退 `0x4607d6` 即 = 旧 `c01ce3e6…`。 |
| **③ out/、build/、bin/ 一致性** | **PASS**。`out/SHA256SUMS.txt` 6/6；`out/build/SHA256SUMS.txt` **7/7**（本次已含 `wireless.x3.conf`）；`bin/sha256sums` 7/7 且与 `out/build/openwrt-sha256sums.txt` 同；manifest `223cb2c4…`（141 包）== bin manifest；`Image/dtb/wireless.x3.conf` 未变；KDIR `root.squashfs`==out；`sysupgrade.bin` 内嵌新 squashfs（9,175,327 B）；`kernel.bin` 仍 `608b8f6a…`。 |
| **Web 可达性/登录（静态推理）** | **PASS（预期可用）**。uhttpd 配置/启动链、`/www/cgi-bin/luci`→ucode→dispatcher、`/ubus` 端点、rpcd `session.login`（`$p$root`→`/etc/shadow` `$1$`→musl `crypt` 支持 md5；`*` ACL 通配；`unauthenticated` 允许 login）、uci-defaults 顺序（S10boot 先于 S12rpcd/S50uhttpd）、HTTPS 无证书自动仅 HTTP、rfc1918 放行 LAN 等全部闭合；**登录页按上游设计返回 HTTP 403 + `X-LuCI-Login-Required: yes`**（非 200）。 |
| **④ `postcheck` 11 项** | **发现 3 处 P1 误判（必须修才能得到 11/11）**：**P1-A** `--mode auto` 因 80 现开放会把 OpenWrt 误判为 stock → 走 telnet 分支失败；**P1-B** Web 检查 1 期望 200，实际登录页 403 → `HTTPError` 判 FAIL；**P1-C** Web 检查 3 用 `wget -O .../cgi-bin/luci/`，uclient-fetch 对 403 不落盘 body → 文件不存在 → FAIL。**当前代码在新镜像上预期 9/11（8 基础 + ubus 登录 PASS；2 个 Web 检查误 FAIL），`auto` 更会误判 stock 失败**；`--mode openwrt` 显式可绕过 A，但 B/C 仍 FAIL。修复共约 15 行（§4），修后预期 11/11。 |
| **⑤ 最终判定** | **LuCI 镜像 PASS，可重刷**（产物/Web 静态均 PASS；无镜像/刷写阻塞）。**强烈建议刷前先修 postcheck 的 P1-A/B/C**（否则重刷后 `postcheck --mode openwrt` 会报 `FAIL (9/11)`、`--mode auto` 直接报 stock 失败，虽 Web 实际可用）。不修也可刷：显式 `--mode openwrt`，把 2 个 Web FAIL 视为已知误报，用 `curl`/浏览器/`ubus` 手工验收（§5.3）。 |

---

## 1. ① 新 rootfs 与旧 rootfs 的 diff

### 1.1 基本参数
- `root.squashfs` 5,126,222 B = `0x4e384e`，sha `bbd998f2…`；`unsquashfs -s`：xz、block 262144、`bytes_used=5,126,222`==文件长、inodes **1170**（旧 856）、fragments 35、ids 1；解包 833 文件/126 目录/210 符号链（旧 569/88/198）；rc=2 仅 `/dev/console`。
- 旧基线：当前设备 B 槽（`mtd10ro`）拉回 = 旧 `RootfsB.pad`（`300133fd…`）→ 切出 `0xcc..0xcc+0x4607d6` = 旧 `root.squashfs`（`3b3888d4…`）→ 解包与新版逐文件 diff。

### 1.2 文件级 diff（旧 `rootfs3` → 新 `rootfs4`）
- `comm` 清单：old 767 → new 1043 = **+276，−0**。
- `diff -rq` 全量：**仅新增**（无删除/改内容）；公共文件仅 3 个变化：`/etc/apk/world`（新增包名）、`/lib/apk/db/installed`、`/lib/apk/db/scripts.tar.gz`（包数据库，正常）。
- **关键文件逐字节 SAME**（`cmp`）：`etc/uci-defaults/99_x3_setup`、`etc/dropbear/authorized_keys`、`etc/board.d/02_network`、`etc/config/wireless`（sha `5740da7b…`）、`etc/shadow`、`etc/passwd`、`etc/config/{dhcp,dropbear,firewall}`、`etc/init.d/{boot,network,wpad}`、`lib/preinit/82_config_generate`、`bin/config_generate`、`sbin/wifi`、`usr/sbin/wpad`、内核模块/固件。
- 新增 276 文件分布：
  - `www/luci-static` 139（`resources/` 133 + `bootstrap/` 4 + `bootstrap-light`/`bootstrap-dark` 各 1 + 目录内资源；bootstrap 含 `cascade.css`、`logo.svg`、`logo_48.png`、`mobile.css`）；
  - `usr/share` 50（`ucode/luci/{authplugins,dispatcher,http,luciplugins,runtime,sys,uhttpd,version,zoneinfo}.uc`、`controller/admin/{index,uci}.uc`、`template/*.ut`+`themes/bootstrap/*`；`rpcd/acl.d/*` 8 个、`rpcd/ucode/luci`；`luci/menu.d/*` 6 个；`ucitrack/*.json` 9 个；`acl.d/luci-base.json`；`libiwinfo/devices.txt`）；
  - `lib/apk/packages` 37（31 个新包 `.list` + conffiles 等）；
  - `usr/lib` 16（`rpcd/{file,iwinfo,luci,rrdns,ucode}.so`；`ucode/{html,log,lucihttp}.so` + `ucode/luci/core.so`；`libiwinfo.so.20230701`、`liblucihttp.so.0*`；`lua/luci/i18n/{base,firewall,package-manager}.zh-cn.lmo`）；
  - `etc/uci-defaults` 7、`www/cgi-bin` 5（`luci` + `cgi-{backup,download,exec,upload}→/usr/libexec/cgi-io`）、`usr/libexec` 5（`cgi-io`、`luci-arpscan`、`luci-peeraddr`、`package-manager-call`、`syslog-wrapper`）、`etc/config` 4（`luci`、`luci_plugins`、`rpcd`、`uhttpd`）、`etc/rc.d` 3（S12rpcd/S50uhttpd/S80ucitrack）、`etc/init.d` 3（rpcd/uhttpd/ucitrack）、`lib/upgrade/keep.d` 2、`www/index.html`、`usr/sbin/uhttpd`、`usr/bin/luci-bwc`、`sbin/rpcd`、`etc/luci-uploads/.placeholder`。

### 1.3 包集合 / 所有权 / i18n
- 新包 **31**（0 移除）：`cgi-io libiwinfo-data libiwinfo20230701 liblucihttp-ucode liblucihttp0 luci luci-app-firewall luci-app-package-manager luci-base luci-i18n-base-zh-cn luci-i18n-firewall-zh-cn luci-i18n-package-manager-zh-cn luci-lib-uqr luci-light luci-mod-admin-full luci-mod-network luci-mod-status luci-mod-system luci-proto-ipv6 luci-proto-ppp luci-theme-bootstrap rpcd rpcd-mod-file rpcd-mod-iwinfo rpcd-mod-luci rpcd-mod-rrdns rpcd-mod-ucode ucode-mod-html ucode-mod-log uhttpd uhttpd-mod-ubus`。
- manifest **141 行 == apk lists 141 个**（集合完全一致，无多/无缺）；`out/build/openwrt.config` == `.config`；`CONFIG_LUCI_LANG_zh_Hans=y`（`.config:3794`）；`CONFIG_PACKAGE_luci=y`；`feeds.conf` 含 `src-link packages /tmp/x3-ref/packages-src`、`src-link luci /tmp/x3-ref/luci-src`（`bin/.../feeds.buildinfo` 记录）。
- 所有权核对：236 个真实新增文件全部命中恰好一个 `.list`；未归属的 40 个 = `etc/rc.d/S{12rpcd,50uhttpd,80ucitrack}`（3，rc.d 软链正常）+ `lib/apk/packages/*.list/.conffiles*`（37，apk 元数据正常）。
- **i18n**：3 个 `luci-i18n-*-zh-cn` 已装；`.lmo` 位于 `/usr/lib/lua/luci/i18n/{base,firewall,package-manager}.zh-cn.lmo`（165,404 / 19,084 / 3,864 B，非空）；`/etc/uci-defaults/luci-i18n-*` 内容为 `uci set luci.languages.zh_cn='简体中文 (Simplified Chinese)'; uci commit luci`（3 个相同，幂等）；`/etc/config/luci` `main.lang='auto'`；dispatcher `determine_request_language()`：`Accept-Language: zh-CN` → `cc=zh_cn` → `uci.get('luci','languages','zh_cn')` 命中 → `lang='zh-cn'` → `load_catalog(lang, '/usr/lib/lua/luci/i18n')`（`core.so` 含 `load_catalog/ntranslate/*.%s.lmo`）→ 载入中文 `.lmo`。
  - 注意（P3）：`zh`（无地区）或 `zh-Hans` 不会命中（只设置了 `languages.zh_cn`）→ 回落 English；浏览器一般发 `zh-CN`，可用；若需强制中文：`uci set luci.main.lang=zh_cn; uci commit luci`（运行时改动在 tmpfs overlay，重启回 `auto`；要持久需烘 `/etc/config/luci` 或改 uci-defaults）。
  - `luci-i18n-*` 无 shebang/`exit 0`：由 `/etc/init.d/boot` **source**（`.`）执行，`uci commit luci` 返回 0 即删除，正常。

### 1.4 启动顺序 / 首启（静态）
- rc.d：`S10boot`（执行 `/etc/uci-defaults/*`）→ `S12rpcd` → `S19dropbear/firewall/wpad` → `S20network` → `S50uhttpd` → `S80ucitrack`。
- uci-defaults 顺序（glob 字典序）：`00_uhttpd_ubus` → `10_migrate-shadow` … → `30_luci-theme-bootstrap` → `50-*`（`50-root-passwd`、`50_luci-mod-admin-full`、`50-migrate-rpcd-ubus-sock.sh` 等）→ `99_x3_setup` → `luci-i18n-*` → `ubihealthd`。全部在 **S10boot** 完成，早于 S12rpcd/S50uhttpd。
- `/etc/shadow` 最终值：`50-root-passwd` 先跑（`/etc/board.json` 无 `credentials` → 无操作）→ `99_x3_setup` 写入 root hash `$1$x3salt$TPw89o9hG3WUDpaSGla/50`（X3 口令）→ 无后续脚本改 root；**与现网旧 rootfs 实测的 shadow 值一致**（`$1$x3salt$TPw89o9hG3WUDpaSGla/50`）。`50-dropbear` 因 `authorized_keys` 非空直接 `exit 0`（不改配置）。
- `00_uhttpd_ubus`：`uci set uhttpd.main.ubus_prefix=/ubus`（不 commit）→ 写 `/tmp/.uci/uhttpd` delta；已核 uci 源码 `file.c` 在 load 时 `uci_load_delta(..., true)` → `config_load`/`uci export` 合并 delta → **S50 uhttpd init 能看到 `ubus_prefix=/ubus`** → 传 `-u /ubus`；`ubus_socket` 未设 → 默认 NULL → libubus 默认 `/var/run/ubus/ubus.sock`（CMake `UBUS_UNIX_SOCKET`）→ 与 ubusd/rpcd 一致 ✓。
- `30_luci-theme-bootstrap`：补 `luci.themes.Bootstrap/BootstrapDark/BootstrapLight`（`mediaurlbase` 已为 `/luci-static/bootstrap`）；`50_luci-mod-admin-full`：补 `luci.diag.*`（`/etc/os-release` 取 host，无则 `openwrt.org`）；`50-migrate-rpcd-ubus-sock.sh`：`/etc/config/rpcd` 已是 `/var/run/ubus/ubus.sock` → 空操作 ✓。
- ubusd：由 procd 启动（现网实测 `ubusd` 运行、socket `/var/run/ubus/ubus.sock`、`ubus call system board` 可用）；rpcd S12 `-s /var/run/ubus/ubus.sock`。

### 1.5 uhttpd（Web 服务）
- `/etc/config/uhttpd`：`listen_http 0.0.0.0:80 + [::]:80`；`listen_https 0.0.0.0:443 + [::]:443`；`redirect_https 0`；`home /www`；`rfc1918_filter 1`；`cert /etc/uhttpd.crt`、`key /etc/uhttpd.key`；`cgi_prefix /cgi-bin`；**`lua_prefix "/cgi-bin/luci=/usr/lib/lua/luci/sgi/uhttpd.lua"`（残留默认值，但无害）**。
- 启动（`/etc/init.d/uhttpd`，S50）逐项核对：
  - `[ -f /usr/lib/uhttpd_lua.so ]` **假** → 不传 `-l/-L`；`[ -f /usr/lib/uhttpd_ucode.so ]` **假** → 不传 `-o/-O`（两者均未安装，只有 `uhttpd_ubus.so`）→ 残留 `lua_prefix` 不生效，`/cgi-bin/luci/` 走 **CGI**（`-x /cgi-bin`）→ `/www/cgi-bin/luci`（755，`#!/usr/bin/env ucode`；`/usr/bin/env`、`/usr/bin/ucode` 均在；uhttpd `cgi.c` 设 `PATH=/sbin:/usr/sbin:/bin:/usr/bin`）✓。
  - `[ -f /usr/lib/uhttpd_ubus.so ]` 真 → `-u /ubus`；`-U` 未设 → 默认 socket ✓。
  - HTTPS：`libustream-ssl.so` 存在、`listen_https` 非空 → 检查 cert/key：均不存在 → `generate_keys`：`PX5G_BIN=/usr/sbin/px5g` **不存在**、`OPENSSL_BIN=/usr/bin/openssl` **不存在** → `GENKEY_CMD=""` → 不生成；随后 `[ -f cert -a -f key ]` 假 → **不传 `-s/-C/-K`** → uhttpd 仅监听 HTTP:80；`-q`（redirect_https=0）不传。**不会因缺证书启动失败；443 不可用（无 HTTPS）**——postcheck 只测 HTTP，OK；浏览器走 HTTP。
  - `-R`：`rfc1918_filter_check`: `if (!peer_rfc1918 || srv_rfc1918) allow` → 仅当"源为 RFC1918 且服务器地址为公网"才拒；LAN 客户端 192.168.1.15→192.168.1.13 放行 ✓；本机 127.0.0.1→127.0.0.1 放行 ✓。
  - `index_page` 默认 `index.html`；`/` → `/www/index.html`（664 B，meta refresh 到 `cgi-bin/luci/`，正文含 "LuCI - Lua Configuration Interface"）→ 200。
  - `[::]:80` 与 `0.0.0.0:80` 并存：`listen.c` 对 IPv6 设 `IPV6_V6ONLY` → 不冲突 ✓。
- 运行依赖闭包：uhttpd/rpcd/各 rpcd 插件/cgi-io 的 NEEDED 库全部在 rootfs；ucode 模块 `digest,fs,html,log,lucihttp,nl80211,rtnl,ubus,uci,uloop` + `luci/core.so` 均在；`uci`/`ubus`/`apk`/`iwinfo` CLI 均在。

### 1.6 登录链（静态闭合）
1. 浏览器 `GET http://192.168.1.13/` → index.html 200（或直接 `/cgi-bin/luci/`）；meta refresh → `/cgi-bin/luci/`。
2. `/cgi-bin/luci/` → uhttpd CGI → `/www/cgi-bin/luci`（ucode）→ `luci.dispatcher.dispatch`：root `firstchild` → `admin`（`menu.d/luci-base.json`：`auth.methods=[cookie:sysauth_https,cookie:sysauth_http]`、`login:true`）→ 未认证且无凭据 → **`http.status(403,'Forbidden')` + `X-LuCI-Login-Required: yes` + 渲染 `themes/bootstrap/sysauth`（登录表单）**。页面含 "LuCI"（header JS 提示 "…or LuCI will not work properly." + footer "Powered by LuCI …"）且 >500 B。**HTTP 状态为 403（上游 ucode-LuCI 设计；`luci.js` 亦以 `403 + X-LuCI-Login-Required` 判"需登录"）**。
3. 提交登录：`POST /cgi-bin/luci/`（`luci_username=root&luci_password=f1ber@dm!n334450`）→ dispatcher `session_setup` → `ubus.call("session","login",{username,password,timeout})` → rpcd `session.c::rpc_handle_login` → `rpc_login_test_login` 读 `/etc/config/rpcd`（`username root`、`password '$p$root'`）→ `rpc_login_test_password`：`$p$` → `getspnam("root")`（rpcd 以 `-DHAVE_SHADOW` 编译）→ `sp_pwdp` = `/etc/shadow` 的 `$1$x3salt$…` → `crypt(password, hash)`（musl libc 含 `$1$` MD5-crypt：libc.so 内含 `$1$abcd0123$…` 向量/`$5$`/`$6$`）→ 匹配 → 建 session；`rpc_login_setup_acls` 按 `/etc/config/rpcd` 的 `list read '*'`/`write '*'`（`fnmatch("*", group)`）授予**全部 ACL 组** → dispatcher 设 `Set-Cookie: sysauth_http=<sid>; path=…; SameSite=strict; HttpOnly` 并 **302** 到 `/cgi-bin/luci/...`；后续带 cookie 请求 → 200 页面。
4. 密码错误 → `session_setup` 返回 null → 重新渲染登录页（403）+ "Invalid username and/or password!"；无锁定（`authplugins` 速率限制只针对 2FA 验证插件，本 rootfs 无 `/usr/share/ucode/luci/plugins/auth/login` 插件）。
5. `unauthenticated.json` 仅授予 `session: access/login` → 未登录不能调其它 ubus；根 `*` ACL 登录后全通 ✓。
6. `rpcd ACL/插件`：`/usr/lib/rpcd/{file,iwinfo,luci,rrdns,ucode}.so` + `/usr/share/rpcd/ucode/luci`；`/usr/share/rpcd/acl.d/*.json` 8 个（含 `luci-mod-status-index.json` 的 `system board/info`、`file`、`luci getVersion…`；`luci-mod-system.json` 的 `cgi-io backup/download/upload`；`luci-app-package-manager.json` 的 `package-manager-call` exec）；`cgi-io`（755，非 setuid；uhttpd 以 root 运行 CGI）通过 session/ACL 校验；`cgi-*` 软链正确。
7. 语言：`zh-CN` → 中文（见 §1.3）；否则 en。
- **结论**：静态链路无缺口；`root`/`f1ber@dm!n334450` 登录 Web 的预期成立（首次真机验证在重刷后，见 §5）。
- 附注：`/etc/config/luci` 与 `/etc/config/{uhttpd,rpcd}` 已烘入 rootfs；`luci.main.lang='auto'`；`uhttpd` 无 `enabled` 项默认启用；无防火墙对 LAN 的额外拦截（`firewall4` 默认 LAN ACCEPT；现网 LAN/SSH 正常）。
- 附注（P3）：`/etc/apk/repositories.d/distfeeds.list` 指向 `downloads.openwrt.org/snapshots`（当前无外网则包管理页"更新/安装"会失败；已装列表/卸载可用；不阻塞登录/状态/无线/防火墙页）；`/usr/libexec/package-manager-call` 正确探测 `/usr/bin/apk`。

---

## 2. ② 新镜像结构（独立校验器 `final_check4.py`：**95 PASS / 0 FAIL**）

| 文件 | 大小 | sha256 |
|---|---|---|
| `out/build/root.squashfs` | 5,126,222 (`0x4e384e`) | `bbd998f2…b74faea3` |
| `out/KernelB.bin` | 3,797,684 (`0x39f2b4`) | `06e7169d…ae29ec8` |
| `out/KernelB.pad` | 5,242,880 | **`43433be26cfd8d970ccc8b02e3fd20c6fd0f52db68144b0665f4a3d1f889d65c`** |
| `out/RootfsB.bin` | 5,127,106 (`0x4e3bc2`) | `85ef3672…dc5394` |
| `out/RootfsB.pad` | 29,360,128 | **`49aaefc0d2870f97109e16ca0ca1616d302fdba5f6f73ad038a65988f1d6b3c4`** |
| `out/build/Image` | 12,634,080 | `a7814940…c2c212`（未变） |
| `out/build/en7523-sr3101fa.dtb` | 7,576 | `8bf2d220…bb19002f`（未变） |
| `out/build/*.manifest` | 4,534 | `223cb2c4…ad5c889`（新，141 行） |
| `out/build/openwrt.config` | 192,556 | `d6c7c832…189595c2`（新） |
| `out/build/openwrt-sha256sums.txt` | 698 | `23f5da48…be095c3`（新） |
| `out/build/SHA256SUMS.txt` | 605 | `01d098e5…4c4ee29`（7 项） |
| `out/build/wireless.x3.conf` | 906 | `5740da7b…7c28ada0`（未变） |
| `out/flag-A.bin`/`flag-B.bin` | 512/512 | `250e4347…`/`c5f38437…`（未变） |
| `out/SHA256SUMS.txt` | 466 | `15e896cb…aa4a5c`（6 项） |

- **HDR2**：magic/`0x04=0x100`；total `0x39f2b4`；`0x50=0x39cf3b`；**`0x54=0x4e384e`**；**CRC `0x0213d7d9` == `~crc32(FIT)`**（FIT 未变 → 与上一版同）；与 stock mtd7 头仅差 `0x08..0x0f,0x50..0x57`；version/`0x5c..0x7f` 保留。
- **FIT**：全字段未变（total `0x39f1b4`、`off_struct=0x38`、`off_strings=0x39ef94`、`size_struct=0x39ef5c`、strings 0x6c==stock、`fdt@1 (0xf4,7576)`==dtb、`kernel@1 (0x1f04,0x39cf3b)`、`load=entry=0x80088000`、lzma `5d 00008000`+u64 12,634,080 → 解压==Image、`hash@1`==sha1、`conf@1`、尾 0x1b4 零）；**U-Boot 读取窗口模拟**（`sl=0x268c`、`kernel_end=0x39ee3f`、trailer `[0x39ee3f,0x39f63f)`、strings `0x39ef94..0x39f000`）：struct 遍历仅用 U-Boot 读入区，取到 `fdt@1=(0xf4,7576)`、`kernel@1=(0x1f04,0x39cf3b)`，PASS。
- **RootfsB**：total `0x4e3bc2`；`off_struct=0x38`、`off_rsv=0x28`、v17/last16、`size_strings=0x4e`、**`off_strings=0x4e39c0`**、`size_struct=0x4e3988`、END `0x4e39c0`、尾 0x1b4 零；布局 `0xcc+0x4e384e=0x4e391a → align 0x4e391c + 0xa4 trailer → 0x4e39c0 + 0x4e strings → 0x4e3a0e + 0x1b4 = 0x4e3bc2` ✓；`filesystem@1` data = **(0xcc, 0x4e384e)** == 新 squashfs；`hsqs`；superblock `comp=4(xz)`、`block=262144`、`bytes_used=5,126,222`、`inodes=1170`；`hash@1`==sha1；strings 与 stock 同；0x00..0xcc 仅 total/off_strings/size_struct/data_len 四处变化；U-Boot 根文件系统读取模拟（仅 0x800+strings）→ `(0xcc,0x4e384e)` ✓；strings `0x4e39c0..0x4e3a0e` 在 mtd9 内（相对 mtd9 起点 `0x4e38f4 ≤ 0x1bfff34`）。
- **tclinux_info**：B 五元组 `[0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4e384e]`（== lead 给值）；A 五元组 stock 不变；完整 `0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a,0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4e384e`。
- **flag**：未变（A `00×12 842a3990`+496×FF、整分区 `28c910a5…`；B `01 01 00×10 de01aa3f`+496×FF、`40e51ca7…`）。
- **容量**：data `0x4e384e` ≤ `0x1bffc8c`（余 **`0x171c43e` = 24,233,022 B ≈ 23.11 MiB**）；total `0x4e3bc2` ≤ `0x1c00000`（同余量）；kernel `0x39f2b4` ≤ `0x500000`。
- **`KernelB.bin` 溯源**：新 `06e7169d…` 仅 `0x54`=0x4e384e 变化（CRC 重算后值仍 `0x0213d7d9`）；回退 `0x54`→`0x4607d6` 得 sha `c01ce3e6…` == 旧（WiFi 版）KernelB.bin（= 设备当前 mtd7ro 对应 bin）✓。

---

## 3. ③ out/、build/、bin/ 一致性

- `x3_verify_out.py --outdir out --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb` → **PASS**（`KernelB.pad 43433be2…`、`RootfsB.pad 49aaefc0…`，B five `['0x39f1b4','0x1f04','0x39cf3b','0xcc','0x4e384e']`）。
- `x3_flash.check_local_images('out')`：`kern_fit=3797428, kern_len=3788603, rootfs_len=5126222, rootfs_total=5127106`；pads sha 与 lead 值一致。
- `out/SHA256SUMS.txt` 6/6 OK；`out/build/SHA256SUMS.txt` **7/7 OK**（Image/dtb/root.squashfs/manifest/config/openwrt-sha256sums/**wireless.x3.conf**——addendum3 P3-2 已补）；`bin/.../sha256sums` 7/7 OK 且与 out 副本逐字节相同；`out/build/manifest == bin/manifest`（4,534 B，141 包）。
- 构建树：`KDIR/root.squashfs == out/build/root.squashfs`（`bbd998f2…`）；`KDIR/Image`、`KDIR/image-…dtb` 与 out 同；`KDIR/leishen_sr3101fa-kernel.bin` 仍 `608b8f6a…`（Image/dtb 未变）。
- `bin/`：`initramfs-kernel.bin` 8,543,272 B（新）；`sysupgrade.bin` 9,175,327 B（新，内嵌新 squashfs ✓）；`manifest` 4,534 B（新，`223cb2c4…`）；`config.buildinfo` 1,255 B（新；含 FEED 状态行）；`feeds.buildinfo` 247 B（新，含 src-link）；`profiles.json` `1f045ee7…`；`version.buildinfo` 未变。
- `out/build/openwrt.config` == `.config`（192,556 B）；`CONFIG_PACKAGE_luci=y` + `CONFIG_LUCI_LANG_zh_Hans=y`；`out/build/wireless.x3.conf` 未变 `5740da7b…`。
- 产物时间线：`Image` 21:14:11、`root.squashfs` 21:14:11、`out/*` 21:14:16；`out/build` 7 文件 + `wireless.x3.conf` 均齐。

---

## 4. ④ `postcheck` 11 项审核（关键发现）

`x3_flash.py`（21:14，28,969 B）`postcheck --mode openwrt` = 8 项旧检查 + 3 项 Web 检查；**旧镜像实测**（本次独立复跑，只读）：`POSTCHECK FAIL (8/11)`——8 PASS、3 FAIL（HTTP 80、ubus login、uhttpd local GET）✓ 与 lead 描述一致。

**新镜像（LuCI 已装）上逐项推演：**

| # | 检查 | 新镜像预期 | 说明 |
|---|---|---|---|
| 1–8 | SSH/cmdline/6.18/mtd9/br-lan/etc_writable/flags/MAC | PASS | 与旧镜像相同（rootfs 仅增量新增 LuCI 文件；网络/挂载/口令/flag 逻辑未变） |
| 9 | `HTTP 80 LuCI page`：host `urllib` GET `http://192.168.1.13/cgi-bin/luci/`，要求 `st==200 and len>500 and 'luci' in page.lower()` | **FAIL（误报）** | LuCI 未登录访问 `/cgi-bin/luci/` 返回 **HTTP 403** + 登录页（`X-LuCI-Login-Required: yes`）→ `urllib` 抛 `HTTPError 403` → 被 `except` 捕获判 FAIL。**Web 实际正常**。 |
| 10 | `LuCI login (ubus session root)`：SSH `ubus call session login '{"username":"root","password":"f1ber@dm!n334450"}' \| grep ubus_rpc_session` | **PASS** | rpcd session 对象 + `$p$root`→shadow `$1$`→musl crypt；`*` ACL；99_x3_setup 在 S10boot（早于 S12rpcd）写 hash；`ubus` CLI 在 `/bin/ubus`。静态闭合（未真机跑新镜像）。 |
| 11 | `uhttpd local GET /cgi-bin/luci/`：SSH `wget -q -O /tmp/_luci_pc.html http://127.0.0.1/cgi-bin/luci/ 2>/dev/null; grep -o LuCI …` | **FAIL（误报）** | 设备上 `wget`→`uclient-fetch`；对 **403** 走 `default:` 分支：打印 "HTTP error 403"（被 2>/dev/null）、**不打开输出文件、不写 body** → `/tmp/_luci_pc.html` 不存在 → `grep` 无输出 → FAIL。**uhttpd 实际正常**。 |
| — | `--mode auto` 识别 | **误判 stock → 失败** | auto：`wait_any([22,23,80])` 命中 22 → 再要求 `23 关 && 80 关` 才判 openwrt；**LuCI 让 80 开放** → 条件不成立 → 判 `stock` → 走 stock 分支：`enable_telnet()` GET `http://192.168.1.13/telnet?...` 打到 uhttpd（404/403，非 "Open telnet success"）→ `X3()` telnet:23 连不上 → `POSTCHECK stock: cannot connect` → exit 1。**`postcheck` 默认 `auto` 在新镜像上必失败**（旧镜像 80 关，故之前成立）。 |

**→ 新镜像当前代码预期：`postcheck --mode openwrt` = 9/11 (`POSTCHECK FAIL`，exit 1)；`postcheck`/`--mode auto` = 误判 stock 后 exit 1。** 两者均为**检查脚本误报**，不是镜像/Web 故障。

### 建议修复（<20 行；刷前完成即可 11/11）
1. **P1-A auto**（`postcheck` 开头）：
   ```python
   if p == 22 and not tcp_open('192.168.1.13', 23, 2):   # 去掉 and not tcp_open(...80...)
       mode = 'openwrt'
   else:
       mode = 'stock'
   ```
   并把 docstring 改为"OpenWrt 有 SSH(22)+uhttpd(80)、无 telnetd；原厂有 23/80、无 22"。（`wait_any([22,23,80])` 先查 22，无需改。）
2. **P1-B Web 检查 1**：接受 403 登录页（并可选再测 `/` 200）：
   ```python
   from urllib.error import HTTPError
   try:
       req = urllib.request.Request('http://192.168.1.13/cgi-bin/luci/', headers={'User-Agent': 'x3-postcheck'})
       with urllib.request.urlopen(req, timeout=8) as r:
           code, hdr, page = r.status, dict(r.headers), r.read().decode('utf-8', 'replace')
   except HTTPError as e:
       code, hdr, page = e.code, dict(e.headers), e.read().decode('utf-8', 'replace')
   login_ok = (code == 403 and hdr.get('X-LuCI-Login-Required', '').lower() == 'yes'
               and 'luci_username' in page and 'luci' in page.lower() and len(page) > 500)
   web_ok = (code == 200 and 'luci' in page.lower() and len(page) > 500) or login_ok
   c('HTTP 80 LuCI page', web_ok, 'code=%d len=%d' % (code, len(page)))
   ```
   （或先 `GET http://192.168.1.13/` 断言 200 + "LuCI"；再单独断言 `/cgi-bin/luci/` 403 + `X-LuCI-Login-Required`。）
3. **P1-C Web 检查 3**：本机改取 `/`（index.html 200，含 "LuCI - Lua Configuration Interface"）：
   ```
   wget -q -O /tmp/_luci_pc.html http://127.0.0.1/ 2>/dev/null; grep -o LuCI /tmp/_luci_pc.html 2>/dev/null | head -1; rm -f /tmp/_luci_pc.html
   ```
   （或取 `/luci-static/resources/luci.js` → 200；不要用 `/cgi-bin/luci/` 期望 wget 落盘。）
4. **P2-A 时序**：uhttpd 为 S50（晚于 S20network）；SSH 在 S20network 后即可连，HTTP 检查可能早于 uhttpd 起来 → 在 host Web 检查前加 `wait_any([80], 30)`（或 HTTP 重试 3×/间隔 2s）。
5. **可选加强**：用真实 HTTP 登录替代/补充 ubus 登录：`POST /cgi-bin/luci/`（`luci_username=root&luci_password=…`）期望 302 + `Set-Cookie: sysauth_http=…`，再带 cookie `GET /cgi-bin/luci/admin/status/overview` 期望 200（端到端验证 uhttpd→ucode→rpcd→session→cookie→页面）。注意 `urllib` 默认跟随 302 会丢 cookie；用 `HTTPRedirectHandler` 禁用重定向或 `http.client`。非必须。

---

## 5. 重刷路径与验收（当前设备 = OpenWrt 旧版在 B 槽）

### 5.1 当前状态（只读实测 21:16–21:20）
- 22 开、23/80/443 关 → OpenWrt（旧 WiFi 持久化 rootfs，无 LuCI）在 B；`root=/dev/mtdblock9`、`bootflag=1`；mtd1ro/2ro=`40e51ca7…`；mtd7ro=`568b3ece…`、mtd10ro=`300133fd…`（旧 pads）；`/www` 空、无 uhttpd/rpcd；`/etc/config/wireless`=`5740da7b…`；shadow root=`$1$x3salt$…`；`mtdblock1/2 ro=0`（OpenWrt 可写 flag）、`mtdblock7/10 ro=1`（OpenWrt 不可写 B 镜像 → 必须回 A 刷）。
- 主机 `:9010` 已实测提供**新** LuCI 产物：`SHA256SUMS.txt` `15e896cb…`、`KernelB.pad` `43433be2…`、`RootfsB.pad` `49aaefc0…`、flag 文件 ✓。
- `rollback` 条件满足：SSH 22 开、`wget`=uclient-fetch、`mtdblock1/2` 可写、host 提供 `flag-A.bin`（`250e4347…`）；`rollback` 的 `SHA_FLAG_A_SECTOR` 校验可命中。

### 5.2 重刷步骤（建议先修 §4 的 P1-A/B/C）
1. `python3 tools/x3_flash.py rollback --reboot`（SSH 分支；写 flagA/flagB=`28c910a5…`→reboot）→ 等 ~60–90s；`postcheck --mode auto`（此时仍是旧/新 rootfs 无关；设备回 stock A：22 关、23/80 开 → auto 判 stock ✓；自动开后门）→ 确认 `A slot (原厂 2024)`、mtd1ro/2ro=`28c910a5…`。
2. 在 stock A：**直接** `python3 tools/x3_flash.py flash --outdir out --port 9010 --reboot`（**不要**以 `preflight` 全 PASS 为门禁：当前 B 为旧自定义 → `KernelB/RootfsB == stock B` 两项按预期 FAIL（15 PASS+2 FAIL）；`flash` 只校验 stock A cmdline、A 槽 stock、下载 sha、写后 mtd7ro=`43433be2…`/mtd10ro=`49aaefc0…`、flagB/flagA=`40e51ca7…`、A 槽未变；§7.5 已覆盖；**不要**跑 `stockB`/`write-test`，会按设计拒绝 custom B）。
3. 等 ~75–90s；`postcheck --mode openwrt`（**显式**；修 P1 后应 **11/11 PASS**；未修则 9/11，2 项 Web 误报）。额外核对：
   - `/proc/cmdline` 的 `tclinux_info` B 五项 = `0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4e384e`（新 rootfs len）；
   - `ps w | grep -E 'uhttpd|rpcd|ubusd'` 三者运行；`ubus list | grep -E '^(session|luci|file|iwinfo)$'`；
   - `curl -s -o /dev/null -w '%{http_code}\n' http://192.168.1.13/` → **200**；`curl -s -o /dev/null -w '%{http_code}\n' http://192.168.1.13/cgi-bin/luci/` → **403**（登录页，正常）；`curl -sI http://192.168.1.13/cgi-bin/luci/ | grep -i x-luci-login-required` → `yes`；
   - 浏览器 `http://192.168.1.13/` → 自动跳 `/cgi-bin/luci/` 登录页 → `root` / `f1ber@dm!n334450` → 进入"状态→概览"；中文（浏览器 `zh-CN`）；左侧菜单含 状态/系统/服务/网络/防火墙/包管理 等；无线页可见 `X3`/`X3_5G`。
   - `ubus call session login '{"username":"root","password":"f1ber@dm!n334450"}'` → 含 `ubus_rpc_session`；
   - `/etc/config/wireless` sha 仍 `5740da7b…`；`uci show wireless` 仅 radio0/1+default_radio0/1；客户端重连；
   - **二次重启**后重复：`postcheck --mode openwrt`（或修后 auto）11/11、`/etc/config/wireless` sha 不变、AP 自动起、客户端自动重连、Web 仍可登录。
4. 失败处理：同既有 runbook（写失败在 flag 前中止→仍 A；A 镜像全程不动）。

### 5.3 若不在刷前修 postcheck（不推荐）
- 刷后 `postcheck --mode openwrt` 会显示 `FAIL (9/11)`（仅 `HTTP 80 LuCI page`、`uhttpd local GET /cgi-bin/luci/` 两项 FAIL）；`--mode auto` 会误判 stock 并 exit 1；
- 手工验收：`curl` 200（`/`）/403（`/cgi-bin/luci/` + `X-LuCI-Login-Required: yes`）、`ubus call session login` 有 `ubus_rpc_session`、浏览器登录成功即可判定 Web 正常；仍建议修脚本以免后续误判。

---

## 6. 文档待更新项（P2；不阻塞重刷，但"最终文档"应同步）

| 文件 | 需更新 |
|---|---|
| `reports/README.md` | §1 增 `audit_4_addendum4.md`、`flash_exec_log.md` 描述加 LuCI；§2 全部换成 LuCI 最终值（`KernelB.pad 43433be2…`/`KernelB.bin 06e7169d…`；`RootfsB.pad 49aaefc0…`/`RootfsB.bin 85ef3672…`；rootfs **5,126,222 B `bbd998f2…`**、含 LuCI/uhttpd/rpcd + wpad + wireless；`rootfs_len 0x4e384e`；rootfs total `0x4e3bc2`、off_strings `0x4e39c0`；tclinux B `…,0x4e384e`；141 包；`build/SHA256SUMS` **7 项**）；§3/§4 增"LuCI 重建（第三次）"及 postcheck 11/11；`postcheck` 8/8 → 11/11；Web 入口/口令。 |
| `RE_X3.md` | §12.1 行 139/140（rootfs 4,589,526/`3b3888d4`/inodes 856/110 包；`KernelB.pad 568b3ece`/`RootfsB.pad 300133fd`/`0x4607d6`/`0x460b4a`/`0x460948`）→ LuCI 最终值；§12.3 行 149 当前状态/执行结果加 LuCI 重刷与 Web；增 uhttpd/rpcd/LuCI 栈说明。 |
| `out/说明.txt` | 行 12/13：新 pads/rootfs/tclinux 值；加"含 LuCI/uhttpd/rpcd（Web 后台 `http://192.168.1.13/`，root/`f1ber@dm!n334450`）"；重刷后更新"已上机"（当前仍写 20:43 的 WiFi 版 8/8）。 |
| `reports/port_build.md` | §2.3 加 LuCI/uhttpd/rpcd 包与 `feeds.conf`（`src-link luci /tmp/x3-ref/luci-src`、`packages-src`；**/tmp 本地源未入库，重建需保留/归档**；`luci 0.261230.40698`、`rpcd-mod-luci 20261212`）；`CONFIG_LUCI_LANG_zh_Hans=y`；§3 rootfs 仍是旧值（**4,589,270/`daf2f3ad`**，应改 5,126,222/`bbd998f2`；manifest 110→141）；"构建状态"只列前两轮（应列 5/6：`/tmp/x3_build5.log` BUILD5_RC=0 21:11、`/tmp/x3_build6.log` BUILD6_RC=0 21:13）；§4 增 LuCI 与 Web 验收。 |
| `reports/flash_plan.md` | 状态行（20:48 写"已执行完成…8/8"）应改为"WiFi 版本已上机；LuCI 版本待重刷"；§7.5 重刷：当前设备=OpenWrt 旧版在 B → rollback→A→flash；postcheck 改 11 项（修 P1 后 11/11；未修 9/11 见 §4）；§7 增 Web 验收（`/` 200、`/cgi-bin/luci/` 403 登录页、root 口令登录、菜单/无线/防火墙页）；`flash_exec_log` 同步。 |
| `reports/flash_exec_log.md` | 增 §6"LuCI 重建与重刷"：build5/build6、新 sha、rollback→flash→postcheck 11/11、Web 登录/页面验收、二次重启；`audit_4_addendum4.md` 引用。 |
| `tools/x3_flash.py` | docstring 行 362 "OpenWrt 无 telnetd/无 uhttpd" → "有 SSH + uhttpd(80)，无 telnetd"；顶部 usage 漏 `write-test`/`stockB`（P3）；按 §4 修 P1-A/B/C（+P2-A）。 |

---

## 7. 问题清单（本轮）

| 编号 | 级别 | 问题 | 证据 | 修复 |
|---|---|---|---|---|
| **P1-A** | **P1（脚本；刷后 auto 必失败）** | `postcheck --mode auto`（默认）在 LuCI 新镜像上因 **80 开放**被误判为 `stock` → 试图开后门/连 telnet:23 → 失败 exit 1。 | `x3_flash.py:362-377`（`p == 22 and not tcp_open(23) and not tcp_open(80)`）；新 rootfs uhttpd 监听 80；旧镜像 80 关故此前成立。 | 条件改为 `p == 22 and not tcp_open(23)`（或 `p == 22`）；docstring 同步。 |
| **P1-B** | **P1（脚本；Web 检查 1 误报）** | `HTTP 80 LuCI page` 要求 200；LuCI 未登录 `/cgi-bin/luci/` 按上游设计返回 **403**+登录页 → `urllib` `HTTPError` → FAIL。 | dispatcher `http.status(403)` (`dispatcher.uc:1017`)，`luci.js:2733` 以 `403+X-LuCI-Login-Required` 识别登录；`http.uc` 保持 403；旧镜像 3 FAIL 中此为连接拒绝（真 FAIL），新镜像会变成 403 误报。 | 见 §4 修复 2（捕获 `HTTPError`，接受 403+`X-LuCI-Login-Required: yes`+登录页含 `luci_username`/"LuCI"；或改测 `/` 200 + `/cgi-bin/luci/` 403）。 |
| **P1-C** | **P1（脚本；Web 检查 3 误报）** | 本机 `wget -O /tmp/_luci_pc.html http://127.0.0.1/cgi-bin/luci/`：uclient-fetch 对 403 不写 body（仅 200/204/206/416 打开输出文件）→ 文件不存在 → `grep -o LuCI` 失败 → FAIL。 | `uclient-fetch.c:226-281`（`default:` → `error_ret=8`，不 `open_output_file`）；`http.uc` 403。 | 见 §4 修复 3：改取 `http://127.0.0.1/`（index.html 200 含 "LuCI"）或 `/luci-static/resources/luci.js`。 |
| **P2-A** | P2（脚本时序） | uhttpd 在 S50（晚于 S20network）；SSH 可达后立即做 HTTP 检查可能早于 uhttpd 监听。 | `/etc/rc.d/S20network`、`S50uhttpd`。 | host Web 检查前 `wait_any([80], 30)` 或重试 3×。 |
| **P2-B** | P2（文档） | §6 所列 6 个文件仍为 WiFi 版/LuCI 前状态（README/RE_X3/说明/port_build/flash_plan/flash_exec_log）；port_build 还有 4,589,270/`daf2f3ad` 旧值、只列 2 轮构建；flash_plan 状态/8-8 未更新。 | §6 表；21:27 快照。 | 重刷前后同步（见 §6）。 |
| **P3-1** | P3 | 无 HTTPS：未装 `px5g`/`openssl`，`/etc/uhttpd.crt|key` 不存在 → uhttpd 仅 HTTP:80；`redirect_https=0`。 | `/etc/init.d/uhttpd` `generate_keys`/cert 判断；rootfs 无 px5g/openssl/cert。 | M1 可接受（LAN 管理用 HTTP）；如要 HTTPS 加 `px5g-mbedtls` 或 `openssl` 并重刷/首启生成证书。 |
| **P3-2** | P3 | `/etc/config/wireless` 仍 mode 700（addendum3 P3-1 未改）；`package-manager` 的 distfeeds 指向 `downloads.openwrt.org/snapshots`（无外网时安装/更新失败；已装列表/卸载可用）；中文仅在 `Accept-Language: zh-CN` 时生效（`zh`/`zh-Hans` 回落 en）；`luci-app-package-manager` 的 `package-manager-call` 依赖 `apk`（在 `/usr/bin/apk` ✓）。 | §1.3/§1.6；`/etc/apk/repositories.d/*`。 | 可选：wireless 改 600；如需默认中文可在 rootfs 烘 `/etc/config/luci` `main.lang='zh_cn'` 或 uci-defaults；包管理 M2 再配 feed。 |
| **P3-3** | P3 | 重建依赖 `/tmp/x3-ref/luci-src`、`packages-src`（本地 `src-link`，无 git 元数据、未入库/未归档）；`luci 0.261230.40698` 版本字符串可追溯性有限。 | `feeds.conf`、`feeds.buildinfo`；`ls` 无 `.git`。 | 归档/记录来源（codeload tarball 日期/commit）到资料包；重建说明写入 port_build。 |
| **P3-4** | P3 | `x3_flash.py` 顶部 docstring/usage 漏 `write-test`/`stockB`；old `audit_4_addendum3` 的 `postcheck` 修复仅达"stock 可 auto"；`flash_plan §7.5` 的"重跑 preflight 全 PASS"对重刷不成立（已有 §7.5 说明）。 | `x3_flash.py:2-11`；flash_plan §7.5。 | 文档小修。 |

**无阻塞"LuCI 镜像/Web 功能"的缺陷**：rootfs 增量干净、包/依赖/ACL/登录链/启动顺序/HTTPS 降级/镜像结构与 U-Boot 语义全部通过；**唯一需在重刷前处理的是 `postcheck` 的 3 处 P1 误判**（否则 11/11 门禁会假失败；镜像本身无需改动/重建）。

---

## 8. 未核 / 限制

1. **未重刷、未写设备**：新 LuCI rootfs 尚未在 X3 启动；Web 可达/登录/页面为源码级链路推导 + 旧镜像 8/11 实测对照；真机验证在重刷后（§5.2）。
2. 未在 ARM 上运行 uhttpd/rpcd/ucode/dispatcher；`musl crypt` 支持 `$1$` 由 libc 内 `$1$` 向量/`$5$/$6$` 字符串佐证（未实际执行 `crypt("f1ber@dm!n334450", "$1$x3salt$…")`）；`getspnam` 由 rpcd `HAVE_SHADOW=1` 编译标志 + 现网 shadow 内容佐证。
3. 未真机验证：`/cgi-bin/luci/` 403 登录页、POST 登录 302+Set-Cookie、登录后页面 200、`/ubus` JSON-RPC、`cgi-io` 备份/下载/上传、包管理页、防火墙/网络/无线页渲染（静态检查 menu/ACL/依赖/工具均在）。
4. 未核 `luci` 全部 133 个 JS 资源与中文 `.lmo` 内容正确性（仅验存在/大小/机制）。
5. 未核 `flash_plan`/README 等历史段落全部文字；`audit_5_addendum2` 未重读（本轮未涉）；`port_build` 仅指出明显旧值。
6. 快照 21:28；21:15 后除本文件外无文件变化（`find -newermt 21:15` 空）；若此后修改 postcheck/文档，以新快照为准。

---

## 9. 独立验证命令摘要（可复核）

```bash
# 设备只读
# 端口：22 OPEN / 23,80,443 closed → OpenWrt(旧 B)；SSH 只读：cmdline root=/dev/mtdblock9 bootflag=1；
#   mtd1ro/2ro=40e51ca7…；mtd7ro=568b3ece…；mtd10ro=300133fd…；mtdblock1/2 ro=0，mtdblock7/10 ro=1；
#   /www 空；无 uhttpd/rpcd；/etc/config/wireless=5740da7b…；shadow root=$1$x3salt$TPw89o9hG3WUDpaSGla/50
# 拉旧基线：dd if=/dev/mtd7ro → old_KernelB.pad=(568b3ece…)；dd if=/dev/mtd10ro → old_RootfsB.pad=(300133fd…)
#   slice [0xcc:0xcc+0x4607d6] sha=3b3888d4… → unsquashfs → rootfs3；新 out/build/root.squashfs → rootfs4
python3 tools/x3_flash.py postcheck --mode openwrt    # 旧镜像实测：POSTCHECK FAIL (8/11)，3 Web FAIL（符合预期）

# 新 rootfs diff
diff -rq rootfs3 rootfs4     # 仅新增 276；公共仅 /etc/apk/world、/lib/apk/db/{installed,scripts.tar.gz}
for f in 99_x3_setup authorized_keys 02_network config/wireless shadow config/dhcp config/dropbear config/firewall init.d/boot init.d/network lib/preinit/82_config_generate ...; do cmp rootfs3/... rootfs4/...; done  # 全 SAME
# manifest 141 == apk lists 141；新包 31；i18n .lmo 三个；uci-defaults 顺序；CONFIG_LUCI_LANG_zh_Hans=y

# 镜像独立校验
python3 /tmp/audit4/final_check4.py                         # RESULT: PASS (95 PASS / 0 FAIL)
python3 tools/x3_verify_out.py --outdir out --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb  # PASS
python3 -c "import sys;sys.path.insert(0,'tools');import x3_flash;print(x3_flash.check_local_images('out'))"  # rootfs_len 5126222
(cd out && sha256sum -c SHA256SUMS.txt)                     # 6/6
(cd out/build && sha256sum -c SHA256SUMS.txt)               # 7/7（含 wireless.x3.conf）
(cd bin/targets/airoha/en7523 && sha256sum -c sha256sums)   # 7/7
# KernelB 溯源：0x54 回退 0x4607d6 → sha c01ce3e6… == 旧 KernelB.bin（设备 mtd7ro 对应）
# 主机 HTTP 9010：SHA256SUMS 15e896cb…；KernelB.pad 43433be2…；RootfsB.pad 49aaefc0…；flags OK

# 静态链路关键点（rootfs4）
# uhttpd.init：无 uhttpd_lua/ucode.so → 不传 -l/-o；uhttpd_ubus.so 在 → -u /ubus；无 cert/px5g/openssl → 不传 -s → 仅 HTTP
# dispatcher.uc: root firstchild→admin(login:true)→ 未登录: http.status(403)+X-LuCI-Login-Required+sysauth；POST→session_setup→ubus session.login
# rpcd session.c: $p$root→getspnam("root")→crypt(password,$1$…); HAVE_SHADOW=1；* 通配 fnmatch；unauthenticated 允许 session login
# musl libc.so 含 $1$abcd0123$… 向量；ucode core.so 含 load_catalog/ntranslate/*.%s.lmo；dispatcher lang: zh-CN→zh_cn→zh-cn
# uci file.c load 时 uci_load_delta(...,true) → 00_uhttpd_ubus 的未 commit delta 对 uhttpd init 可见
# rfc1918_filter: 仅当 peer 非 RFC1918 且 srv 非 RFC1918 才拒 → LAN/loopback 放行
# uclient-fetch: 403 → default 分支不写 -O 文件；urllib: 403→HTTPError；luci.js 以 403+X-LuCI-Login-Required 判登录
```

**最终判定：LuCI 镜像 PASS（rootfs 增量干净、31 包/141 包一致、Web 栈与登录链静态闭合、镜像 95/95 独立校验通过、out/build/bin 校验一致）；可重刷（rollback→A→flash 新 pads→postcheck 显式 `--mode openwrt`）。但在重刷前请先修 `postcheck` 的 P1-A（auto 因 80 开放误判 stock）、P1-B（登录页 403 被当失败）、P1-C（uclient-fetch 不保存 403 body）；否则新镜像上 `postcheck --mode openwrt` 预期 9/11（2 项误报）、`auto` 直接失败，Web 实际可用但门禁会假红。**
