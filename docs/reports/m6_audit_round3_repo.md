# M6 公开仓 / 工具链 / 归档 Round-3 复验报告

- 被审对象：`<workspace>/leishen-x3-openwrt`（新单提交 `8a1a1adb7ae718735ed1a3f15553fb9298ab3cfd`，分支 `main`）、远端 `https://github.com/trfyz7cb6z-cpu/leishen-x3-openwrt`、私有归档 `<archive>/`。
- 审计员：`audit3-repo`（只读复验；未修改任何被审文件、未执行 git push/改历史、未 SSH/adb 连接 X3 设备；全部临时克隆/mock 测试在 `/tmp/audit3_repo_r3_work/`）。
- 复验时间：2027-01-02 16:40–17:10（Asia/Shanghai）。

## 0. 远端删库重建、Git 与 fresh clone 核验（全部通过）

- 本地：`HEAD = 8a1a1adb…`，`branch -vv` 仅 `main`（=`origin/main`）；`rev-list --count HEAD = 1`，`rev-list --parents -n 1 HEAD` 无父；`git fsck --full --unreachable` **0 输出**；`git status --short` 干净。
- `git ls-remote` 仅 `refs/heads/main` 与 `HEAD`，均 `8a1a1adb7ae718735ed1a3f15553fb9298ab3cfd`。
- 匿名 GitHub API：新 repo **id 1521494568**、`created_at=2027-01-02T08:33:40Z`（16:33 CST，确为删库后重建）、`private=false`；`/commits` 仅 1 条、`parents=[]`、sha `8a1a1adb…`；递归 tree `truncated=false`、**190 blob**；`branches=['main']`、`tags=[]`。
- 旧历史不可恢复验证：`git fetch <remote> 9b17f29d7b0418330c5a2f2917396651022ffafa` 与 `…34e9fe9e…` 均 `fatal: remote error: upload-pack: not our ref`（rc=128）；`raw.githubusercontent.com/…/9b17f29…/tools/x3_flash.py` = **HTTP 404**；`/commits/<旧sha>` = 422。**证明旧仓库/旧提交/旧 blob 在远端确已清除**（Round-2 P0 清理要求达成）。
- Fresh clone（`/tmp/audit3_repo_r3_work/clone`）：HEAD 同、`git ls-files` **190 文件**（=本地非 `.git` 文件数 190）；无 `.pad`/`flag-*.bin`/`__pycache__`/`.pyc`；全仓 UTF-8（0 非 UTF-8）。

## 1. 脱敏与真实串全仓扫描（门禁通过，但仍存在门禁盲区）

### 1.1 通过项
- 新 `sanitize.GATE_PATTERNS` 全仓 190 文件（本地 + fresh clone）：**0 命中**。
- 与 Round-2 直接相关的精确串已修复：`audit_3.md:84`、`audit_5.md:17,156`、`audit_5_addendum.md:65` 的大写真实 MAC → `f0:11:22:33:44:50`（key `F01122334450` 一致）；X4 真实口令/哈希 → `f1ber@dm!n335590`/`$1$x3salt$JCqT…`；`audit_5_addendum3.md:184` 的 WiFi PSK 哈希 → `change-me-wifi` 的 md5 占位 `$1$x3salt$wVuMY…`；`audit_m3_kernel.md:207`/`audit_m3c_flash.md:23`/`audit_m3c_image.md:245` 公钥/指纹 → `<REDACTED>`（实测 `ssh-(ed25519|rsa) <real>` 与 `SHA256:<40+>` 均 0 命中）；真实 X4 6 字节 MAC、客户端 6 字节 colon MAC（`02:88:99:…`、`02:99:aa:…` 等）在 colon 形式下均 0 命中；`hg2x0334450`、`f1ber@dm!n334450` 全文 0 命中；`change-me-wifi` 明文 0 命中；5 个占位 hash 经 libc `crypt()` 逐一验证自洽（`TPw89…`=f1ber@dm!n334450、`JCqT…`=f1ber@dm!n335590、`0eZt…`=change-me-wifi、`wVuMY…`=change-me-wifi、`$6$…`=change-me-wifi）。
- `SANITIZATION.md` 改为 2 字节 OUI 前缀描述后不再自命中；`docs/reports` 私有清单 3 份与实际差集完全一致（见 §4）。

### 1.2 仍成立（门禁盲区 / 真实串仍可还原）

- **[P0-1] 真实 X3 口令 6 位后缀（`09 37 30`，即无冒号 `334450`）仍在 3 处公开文本中；结合公开规则 `f1ber@dm!n`/`hg2x0` + 后缀，可离线直接还原真实 root/su 口令与真实原厂 telnet admin 口令** | `docs/reports/audit_3.md:139`（原文“`x3_shell_lib.py` 用 334450”）、`docs/reports/audit_m3i_r2_docs.md:150`（grep 门禁清单 `…|334450|…`）、`docs/reports/audit_m3i_r3_docs.md:28`（`` `334450`=0 ``）、`docs/reports/audit_m3i_r3_docs.md:45`（明写 `` `hg2x0`+`33:44:50`=真 telnet ``，并列出真实尾 `33:44:50` 14 处等） | `docs/SANITIZATION.md:17-19` 公开了 `f1ber@dm!n` + 后缀、`hg2x0` + 后缀的完整派生规则；`334450` 正是真实后缀（`f1ber@dm!n`+`334450` = 真 root/su 口令；`hg2x0`+`334450` = 真原厂 telnet admin 口令；`audit_5.md:157` 同句确认规则）。新 `GATE` 只匹配完整占位口令串，无 `334450` 及裸 6 位后缀模式；`_PW_ROOT_GENERIC` 只处理 `f1ber@dm!n<hex>` 形式，不处理分离写出的后缀 | 同 Round-2 处理：将 `334450`/`33:44:50` 一律改为 `334450`/`33:44:50` 占位尾；`GATE` 增加真实 6 位尾（`334450`、`334468`、`334451` 等，大小写/带冒号变体）；**由于尾部属于凭据等价信息且已在远端，修复后须再次重建单无父根提交强推（并清旧对象），且远端原 commit 已在 GitHub 上，建议同步评估设备口令轮换**

- **[P0-2] 真实 br0 MAC 与后门 key 仍可由公开片段精确重构：`audit_m3i_r3_docs.md:16,28,45` 保留 `f0:11:22:33:44:50`（7 段畸形占位，真实尾 `33:44:50` 未去）与 `F01122334450`（含真实 OUI `F01122`）；`:45` 行内直接写明可还原式 `` `F01122`+`33:44:50`=真 key ``、`` `f0:11:22`+`33:44:50`=真 br0 MAC ``、`` `hg2x0`+`33:44:50`=真 telnet ``；另 **EUI-64 `f211:22ff:fe33:4450`（真实 br0 MAC 的 `fe80::/GUA` 接口标识，`ae^02=ac` + `c4:a9` + `33:44:50` 可逆出完整 MAC）在 14 处保留** | `audit_m3i_r3_docs.md:16,28,45`；EUI-64：`docs/RE_X3.md:212`、`docs/reports/M3_acceptance.md:246,256`、`audit_m3h_code.md:33,183`、`audit_m3h_docs.md:68`、`audit_m3h_gaps.md:158(×2),222`、`audit_m3h_runtime.md:39(×2),72,75`、`audit_m3i_r2_image_code.md:168`；另 `audit_m3i_r2_docs.md:120` 保留 `2001:db8:1:2::1`（真实尾 `4450`） | 新 `GATE` 只查 `f0:11:22`/`F011223344…` 完整 6/8 字节与小写 `f0:11:22` 等，**不含 6 位片段 `F01122`、尾部 `33:44:50`、EUI-64（`f211:22ff:fe33:4450`）**；`audit_m3h_gaps.md:158` 自身还写着“`f211:22ff:fe33:4450`（GUA/接口标识，可关联到用户）”与“建议替换 `f211:22ff:fe33:4450`→`0:0:0:0:1`”，但该建议未执行且该报告被原样导出。`audit_m3i_r2_docs.md:150` 还保留 `f0:11:22` 正则式（即真实 3 字节 OUI 的 bracket 写法） | ① 清理 `F01122*`、`f0:11:22:33:44:50:*`、`…33:44:50` 及 EUI-64 `f211:22ff:fe33:4450`（全部改占位 `f0:11:22:33:44:50`/`F01122334450`/`f0:11:22:33:44:50:33:44:50` 或直接删）；② `sanitize/gate` 增加大小写不敏感：`ACC4A[0-9A-F]{4}`、`(?i)(?<![0-9a-f])33:44:50(?![0-9a-f])`、`(?i)f211:22ff:fe33:4450`、`(?i)ac:c\[?[45]\]?:a9`；③ 同 P0-1 需再次重建单无父根提交

- **[P1-1] 真实主机网卡 MAC 与平板 MAC 仍可由公开仓内的 hex 词/常量精确还原（sanitizer “裸 hex 从不替换”策略的盲区）** | `docs/reports/stock_table_slots_re.md:64-69`（左列 `0x2AE2…55`/`0xDDEE`、`0x11223344`/`0x5566` 原始值未动，右列箭头已改为占位，左列拼接即真实平板/主机 MAC）；`docs/reports/m6_audit_round1_runtime.md:90`（`02aabbcc ddee0000 11223344 55660000`）；`docs/reports/ap_l2_offload_design.md:86`（`hv1=0x33445566 hv2=0xddee1122 hv3=0x02aabbcc`）；`docs/reports/audit_m3h_docs.md:20,173`、`audit_m3i_r2_docs.md:91`、`audit_m3i_r3_docs.md:45,71`、`docs/reports/m6_audit_round2_repo.md:106`（`02aabbcc ddee1122 33445566` / `11223344 5566`） | 实测把相邻 8-hex 词去掉空格/`0000` 填充即得 `02AABBCCDDEE`（平板真实 MAC）与 `021122334455`（主机真实网卡 MAC），与 `raw` 设备证据一致；`stock_table_slots_re.md:64-69` 左右列自相矛盾（左真实 hex、右占位箭头）；`SANITIZATION.md:148` 明说“不带冒号的十六进制哈希/SHA 常量从不做片段替换”，但上述不是 SHA 而是 FOE/哈希输入的字面 MAC 字节；`_FULL_MAC_MAP` 只匹配不带空格的 12 位连续 hex 或带冒号形式 | ① 不可全局替换裸 hex（会伤 sha256）；应针对已知 MAC 字节词做白名单替换（`02aabbcc`/`ddee1122`/`33445566`/`ddee0000`/`11223344`/`55660000`、`0x02aabbcc`/`0x24…` 等，仅在词边界精确匹配），或将这两份报告中的 FOE 表/哈希字改为占位说明并加注“原始字节已省略”；② GATE 增加这些精确 8-hex 词与 `0x` 前缀变体的 0 命中检查（大小写不敏感）；③ 修复后重建单无父根提交

- **[P2-1] 用户家庭公网 IPv4 `203.0.113.103`（真实 WAN 公网 IP）仍在 9 个文件 22 处** | `docs/RE_X3.md:211`；`docs/reports/M3_acceptance.md:243,257,259,343`；`docs/reports/flash_exec_log.md:146`；`docs/reports/audit_m3h_docs.md:9,26,27,67,129`；`docs/reports/audit_m3h_gaps.md:131,158,222`；`docs/reports/audit_m3h_image.md:392`；`docs/reports/audit_m3h_runtime.md:41,81,86,174,214`；`docs/reports/audit_m3i_r2_image_code.md:156,169` | 多处标为 `public_ip=203.0.113.103`/`resolved_ip=203.0.113.103`（X3 上联光猫出口公网 IPv4）；`GATE`/`sanitize` 无公网 IPv4 规则（`1.15.12.228` 是公共 STUN 服务器 `stun6.gou.fan`，可保留；`203.0.113.0/24` 为用户家宽地址）；同批导出的 10 份 `audit_m3h_*` 把该 IP 扩散到更多文件 | 全部替换为文档占位（如 `203.0.113.10`，与既有测试网段一致）；`GATE` 增 `58\.16\.111\.` 与通用“非白名单公网 IP 告警/人工复核”；同步工作区并重导

- **[P3-1] 真实 ULA 前缀与客户端 IPv6 隐私 IID 残留；`SANITIZATION.md` 的 ULA→`fd00:db8:...` 声明不成立；另有 `:::` 畸形 IPv6** | ULA：`audit_m3h_code.md:183`、`audit_m3h_runtime.md:39,72`（`fd00:db8:1::/60`、`fd00:db8:1::1/60`）、`m6_audit_round1_scripts.md:193,339`（`ula_prefix fd00:db8:2::/48`、`fd00:db8:2::/60`）；客户端隐私 IID：`audit_m3h_runtime.md:38,39`（`2001:db8:7462:d1e0`）、`:76`（`2001:db8:e18c:4f16`、`2001:db8:49d0:20f6`、`2001:db8:ded1:572e`、`2001:db8:d153:d5d9`、`2001:db8:feef:f273`、`2001:db8:701:66c6`）、`m6_audit_round1_runtime.md:358`（`2001:db8:9::108`）；畸形 `2001:db8:1:2:::` 在 `RE_X3.md:212`、`M3_acceptance.md:246,256`、`audit_m3h_code.md:33,183`、`audit_m3h_gaps.md:158,222`、`audit_m3h_runtime.md:39,72,75`、`audit_m3i_r2_image_code.md:168` 等 | `_IPV6` 只替换 `2001:db8:1`/`2001:db8:9`/`fd00:db8:1`/`fd00:db8:2` 等固定前缀，不覆盖 `fd00:db8:1`、`fd00:db8:2`（真实随机 ULA）与任意客户端 IID；`SANITIZATION.md:151` 宣称 ULA 一律 `fd00:db8:...`，与现状不符；`:::` 是旧脱敏把前缀替换成 `2001:db8:1:2` 留下的非法 IPv6 写法 | 将两处 ULA 前缀改 `fd00:db8:1`/`fd00:db8:2`，客户端 IID 改占位（如 `::4450`/`::1`），畸形 `:::` 修真或改占位；`_IPV6` 增加通用 ULA `f[cd][0-9a-f]{2}:` 非白名单映射与 `:::` 检测；同步工作区并重导

- **[P3-2] `docs/reports/m6_audit_round2_repo.md`（Round-2 报告公开版）含畸形半脱敏串与私名碎片** | `f0:11:22:33:44:50` ×12（`:30,50,98,118,158…` 等，保留真实 `09`/`30` 字节、仅遮中段）；`ws` ×3、`ws_harness` ×8、`5566` ×11、`cb:cc`、`33:44:50`（工作区源） | 该报告工作区版含 R2 原始真实 MAC（`f0:11:22:33:44:50` 等），而工作区先被手工改成 `f0:11:22:33:44:50` 这类“截断占位”；新脱敏器不认带 `…` 的 MAC、不替换裸 `ws`/下划线 `ws_harness`，于是公开版保留半遮串；`5566`/`02aabbcc` 等片段同 P1-1 | 重生成 R2 报告（持续用统一占位 MAC `f0:11:22:33:44:50`，不保留真实尾）；`GATE` 增裸 `ws`、`ws`、`(?i)f0:11:22:[0-9a-f]{2}:…:` 模式；`SANITIZATION.md:150` 关于 `__workspace__` 的声明与 `<workspace>` 不一致，一并修正

## 2. 公开工具复审（全部复测通过项 + 残留小项）

### 2.1 实测通过
- **hex 常量门禁**：`x3_flash.py`(7)、`x3_image_pack.py`(2)、`x3_verify_out.py`(0)、`x3_verify_release.py`(0) 与工作区 `x3-owrt/tools/` 集合完全一致；`SHA_A_FLAG_FULL`=`28c910…31cbcc…`、`SHA_B_FLAG_FULL`=`40e51c…` 与 `flag_full_sha` 一致。
- **`postcheck` 动态 MAC/口令（P1-1/P2-3 修复）**：在 `/tmp/.../clone/tools` 用内存 mock（`tcp_open`/`subprocess.run`/urllib）复测公开版：
  - 设 `X3_ROOT_PW`/`X3_ADMIN_PW`：`PASS mac lan1/gdm (valid link/ether) found=…` → **`POSTCHECK PASS (41/41)`**（rc=0）；输出**不含**任何口令明文（含旧 P2-3 检查名已改 `<X3_ADMIN_PW>`/`pw=env/default`）。
  - 不设口令：3 项打印 `SKIP`（root ubus；admin ubus+form 合并 1 行）→ **`POSTCHECK PASS (38/38)`**（rc=0），与 lead 真机空环境实测 `public_postcheck_nenv.txt`（38/38）及 SOURCE 逻辑、`SANITIZATION.md:173` 一致。
  - `X3_LAN_MAC` 不匹配 → 仅 `mac` 项 FAIL → `POSTCHECK FAIL (40/41)`；匹配 → 41/41；`--tclinux` 传 M2 默认 → `cmdline tclinux_info B` FAIL → 40/41。
  - 真机证据（lead 提供）：空环境跑 `postcheck --mode openwrt --host 192.168.1.13 --tclinux 0x455880,…` → `POSTCHECK PASS (38/38)`，与上述 mock 逻辑一致。
- **`--host`/RootShell**：`X3.__init__` 已 `RootShell(host=HOST)` 且 `enable_telnet(HOST)`；`x3_shell_lib.py` 支持 `X3_STOCK_ADMIN_PW`/`X3_STOCK_ROOT_PW`→回退 `X3_ADMIN_PW`/`X3_ROOT_PW`，公开版无默认口令（缺则 RuntimeError；源码无 `<vol1>` sys.path 注入）。
- **HTTP 宿主机 IP（P1-3 修复）**：`detect_local_ip()`（UDP connect `HOST:9`，不发包；`X3_HTTP_IP`/`--http-ip` 覆盖）、`http_base()`（`X3_HTTP_BASE`/`--http-base` 覆盖）；`preflight` 在 outdir 自动生成 `test.txt`、`write_test` 自动生成 `ffblock.bin` 并在 `finally` 删除；`--help` rc=0。`flash` 结束提示已改为当前 M6 #4 five 说明（`tools/x3_flash.py:319`）。
- **`x3_regression.sh`**：`--help` rc=0；未知参数 rc=2；mock SSH 失败 → `SSH unreachable` **rc=2 且 0 PASS**；mock SSH 正常 `--no-adb` → `PASS=9 FAIL=0` rc=0；mock 无 state 行 → `FAIL state fail=未取得数值` rc=1（不再 `state fail=0` 假 PASS）；`state_fail` 用 `case` 严格数字校验。
- **常量/脚本**：`x3_bench.py --help` rc=0；`x3_shell_lib.py` 空环境直接 RuntimeError（不发网络）；8 个 `.py` `py_compile` 通过；`x3_verify_release.py` 工作区 `OK - 0 issues`（rc=0）；`x3_verify_out.py --outdir out` → `RESULT: PASS`、five `[0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2]`、`Image` 14,778,880B、`sha KernelB.pad=d9b52573…`、`RootfsB.pad=a0c22916…` 与文档一致。

### 2.2 残留项
- **[P1-2] `README.md:107` 当前 M6 #4 快速开始仍传 M6 #3 旧 five → 照抄命令 `postcheck` 必 FAIL `cmdline tclinux_info B`（40/41）** | `README.md:106-107`（`--tclinux 0x4573d0,0x6d5c,0x4502ff,0xcc,0x5d3a0a`） | README:9 本身写的是当前 `0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2`，`TESTING.md:21`、`release/M6/README.md:9`、`M3_acceptance §28.5`/`§28.6` 均为新 five；仅此快速开始示例是旧值（应为 `export_public2.py:61` 全局替换漏掉？该脚本替换了旧 five，但此文件行内含 `--tclinux 0x4573d0` 应被替换……实测未替换，属漏网） | 改为 `0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2`（并建议全仓 `grep '0x4573d0'` 仅应留在历史段落）

- **[P2-2] `M3_acceptance.md` 的 M6 #3 历史小节（§28.3/§28.4）被写入了 M6 #4 值，标签与内容自相矛盾；且“最终以 #3 终版交付”与 #4 为终版矛盾** | `docs/reports/M3_acceptance.md:758`（“最终以 #3 终版交付”）、`:768-773`（标题 `M6 #3 参数（历史构建，现行为 M6 #4…）` 下列 five `0x455880…`、KernelB `4,544,896 edf472c3…`、`x3-offloadd` 103,560 `b935efef…` v6.5、`x3-ipv6 f10dd916…` 等 M6 #4 值，同时混留 M6 #3 `dhcp b2ff528a…`）、`:779`（`M6 #3 上机实测` 节内“守护 sha b935efef…、conf c8f14160…”、“M6 #1 守护 v6.4 同二进制验证”）、`:789-790`（13:25 reboot 节内 `x3-ipv6 f10dd916…`） | 与 `flash_exec_log.md:212-228`（§20 M6 #3：v6.4 `15df2f81`、conf `2bd1ac2c`、x3-ipv6 `6e549f68`、five `0x4573d0`）及 `CHANGELOG.md:23`（M6 #1–#3 行）冲突；M6 #3 真实记录在 `M3_acceptance` 内已被 #4 全局替换覆盖（§28.3 构建演进中 `#1` five `0x453634` 也保留、`#2` 未写 five），历史不可追溯 | 把 §28.3/§28.4 还原为 M6 #3 真实值（`0x4573d0`/4,551,888/`0b7153cd`/`a6b4f048`/`abaa68b6`/`1155c988`/`15df2f81`/`6e549f68`/`32853d46`/`b2ff528a` 等，可对照 `flash_exec_log §20`），`#4` 值只留在 §28.5；把“最终以 #3 终版交付”改“#4 终版交付”；删 `M6 #1 守护 v6.4 同二进制验证` 旧注；明确 `§28.3` 标题为“M6 #1–#3 构建演进（历史）”

- **[P2-3] 公开文档仍引用不存在的 `§28.6` 与 5 份 `m6_audit_round3_*.md`，且已预先声称“Round-3 全部 GO、0 未闭环”** | `docs/reports/M3_acceptance.md:795,796,800`；`docs/reports/README.md:12,15,27,43`；`docs/INDEX.md:25,31` | 实测公开 `docs/reports/M3_acceptance.md` 仅 800 行、止于 `**Round-3 复验**：…详见 §28.6`；公开仓及工作区 `x3-owrt/reports/` 均**无 `§28.6` 小节**、**无任何 `m6_audit_round3_*.md`**（`ls docs/reports | grep round3` = 空）。工作区 `x3-owrt/reports/M3_acceptance.md` 808 行，`## 28.6 Round-3 复验与最终冻结记录（进行中 → 完成后更新）` 占位存在，但 mtime **16:34:53** 晚于公开导出（16:15:40）与 commit（16:33:00），未导出；且 `m6_audit_round3_*` 5 份报告尚未写入工作区。另 `docs/reports/README.md:8,15` 说“其余报告含 `m6_audit_round3_*` 均随公开仓导出”与事实相反 | ① 先把 `§28.6` 占位纳入公开仓（或等 5 位 Round-3 报告全部完成后一起写入 `§28.6` 终稿 + `docs/reports/m6_audit_round3_*.md`，重新导出并提交）；② 在 Round-3 报告真正存在/通过前，删除“全部 GO、0 未闭环”与“5 份报告已导出”的预设结论（当前 `m6_audit_round3_repo` 尚未提交）；③ 同步 `README`/`reports/README`/`INDEX` 的引用。**§28.6 作为“进行中占位”在流程上可以接受，但必须是公开仓内实际存在且明确标“进行中”，且不得提前宣称 GO；当前公开仓两者都不满足**

- **[P2-4] `docs/TESTING.md` 仍是 M6 #3/v6.4 版本内容（当前固件行与 hash 自相矛盾）** | `docs/TESTING.md:3`（“当前固件 = M6 … `x3-offloadd` v6.4 `b935efef…`，conf `c8f14160…`”：v6.4 对应 15df2f81，`b935efef` 是 v6.5 二进制）；`:13-16`“M6 变更要点”仅 v6.4 项；`:22` 期望 `start v6.4 …`；`:42-43` 仍写 v6.4 实测；无 v6.5 的 handle `0x100+(pref-200)`、守护重武装/`collapse_mbps<180`、`run_capture` fd 安全重定向、clsact 三态等 M6 #4 验收点；`docs/reports/README.md:29` 却称 TESTING 含“M6 #4 手动项” | 当前 M6 #4 代码/文档均为 v6.5（`README.md:16`、`CHANGELOG.md:33`、`patches/rootfs/README.md`、`RE_X3 §23`）；TESTING 仅在 `:21` five 与 `:49` conf 上更新到 #4，其余仍 #3；照 TESTING 的 `logread … grep "start v"` 预期 `v6.4` 会把正常 v6.5 设备误判 | 更新 TESTING 为 M6 #4/v6.5：`:3` 改 v6.5 并确认 `b935efef…`；`:13-16` 加 v6.5 变更；`:22` 期望 `start v6.5`；`:42-43` 改 v6.5；补 M6 #4 手动验收项（`--version`、handle 精确 del、守卫 unlock 12s 驻留/重武装、netns eth0 down、X3-offloadd fd 安全、`x3-mode` PENDING 第二次启动立即回退、`x3-ipv6` prefer4 跨重启持久等，按 §28.5 表）

- **[P2-5] `README.md` 环境变量表/快速开始未同步新拆分变量与 38 项说明；照 README 单段 `export` 仍会触发原 R2 P2-1 冲突** | `README.md:87-93`（只列 `X3_HOST/X3_ROOT_PW/X3_ADMIN_PW/X3_TELNET_KEY/X3_SSH_KEY`；未列 `X3_STOCK_ADMIN_PW`/`X3_STOCK_ROOT_PW`/`X3_HTTP_IP`/`X3_HTTP_BASE`/`X3_LAN_MAC`，这些只出现在 `docs/SANITIZATION.md:50-55` 与工具 docstring）、`:96-107`（`export X3_ROOT_PW=... X3_ADMIN_PW=...` 单次导出后依次 `rollback`/`flash`/`postcheck`；`flash` 在原厂 A 槽走 `RootShell` 需原厂 telnet admin 口令、而 `postcheck` 用 `X3_ADMIN_PW` 作 LuCI admin 口令，二者默认不同；不设 `X3_STOCK_ADMIN_PW` 时仍冲突）、`:9` `postcheck 41/41` 未注“未设口令=38 项”（仅 `SANITIZATION.md:173` 写明） | 实测 `docs/BACKUP.md`/`TESTING.md`/`release/README.md` 均无“38/38/未设口令”说明（grep 仅命中 SANITIZATION 与 M3 §28.5 表），与 lead 说明“README/BACKUP/TESTING/SANITIZATION/release README 已注明”不符（仅 SANITIZATION 有）；代码 `x3_flash.py`/`x3_shell_lib.py` 已支持拆分变量（P2-1 代码层已修） | README 环境变量表补 5 个新变量；快速开始改为“`flash`/`rollback`（原厂阶段）：`X3_STOCK_ADMIN_PW`+`X3_STOCK_ROOT_PW`（或兼容 `X3_ADMIN_PW`）；`postcheck`（OpenWrt）：`X3_ROOT_PW`+`X3_ADMIN_PW`”；README:9 及 TESTING/BACKUP/release README 的 `41/41` 处加“（需设 `X3_ROOT_PW`/`X3_ADMIN_PW`；未设时 3 项 SKIP → 38 项）”

- **[P2-6] `docs/BACKUP.md:32` 备份指引仍写“原厂系统里 `mtd0(boot)` 与 `mtd12(config)`…mtd12 含射频校准”，与同文件 `:8-9` 新增的双视图说明（原厂 `mtd11=config`、`mtd12=userdata`）直接矛盾** | `docs/BACKUP.md:32`（§1“原厂 A 槽/尚未刷机时”的备份项）、`:33`（“`mtd0..mtd12`” 原厂实际 `mtd0..mtd14`） | `:8-9` 已明确正确编号；但 `§1` 让用户在**原厂系统**备份时仍用 OpenWrt 的 mtd12(config) 名称，按此备份会漏掉真正的 `config`（原厂 mtd11，含射频校准），且 `mtd12` 其实是 userdata；R2 P2-10 仅补了视图说明，未改 §1 正文 | `BACKUP.md:32` 改为“原厂视图：`mtd0`（boot）、`mtd11`（config，物理 0x4500000，含射频校准）；OpenWrt 视图：`mtd12`（config）；`userdata=mtd12`/`factory=mtd13`/`reserved=mtd14` 仅原厂可见”；`:33` 改 `mtd0..mtd14`；补全 mtd4/5/8/9 大小（`0xcc`/`0x1bfff34`）

- **[P3-3] `patches/openwrt/README.md:15` 仍称 `wifi-cal/` 含 EEPROM 二进制（实际不含）、`wifi-cal/README.md` 未说明二进制不在仓内；`wifi-ap-only/README.md:8` 写 `1,357B` 而实际 1,469B；`release/M6/README.md:5-6` 对 `.pad` 组成描述错误（把 256B HDR2 误写成“+ 512B 槽标志”，实际 `KernelB.bin` 已含 HDR2、pad 内无 512B flag；`RootfsB.pad` 同理）** | `patches/openwrt/README.md:15`、`patches/openwrt/wifi-cal/README.md`（实测 `ls wifi-cal` 仅 README+`mt76-npu-rx-module-param.patch`；`patches/README.md:5` 与根 README 都写“不含 EEPROM 二进制”）、`patches/openwrt/wifi-ap-only/README.md:8`（`1,357B, sha 72291f3c`；实测 `etc-init.d-wpad`/`m6-rootfs/etc/init.d/wpad` 均 **1,469B**、sha `72291f3c…` ✓）、`release/M6/README.md:5-6` | R2 P2-6 仅部分修复（AP-only 文字与 `wpad` 载体已修）；EEPROM 声明矛盾残留；`1,357B` 是 lead 说明与 README 的笔误（sha 对、大小错）；`release/M6/README.md:5-6` 与实测 `x3_verify_out.py`（`HDR2 total=0x455980`, `fit_total=0x455880`、`KernelB.bin` 4,544,896=HDR2+FIT）不符 | README:15/wifi-cal README 明确“EEPROM 二进制未随仓分发，按 §1 从原厂提取”；`wifi-ap-only/README.md:8` 改 1,469B；`release/M6/README.md:5-6` 改为“KernelB.bin 4,544,896B（0x100 HDR2 + FIT 0x455880）；pad = bin + 0xFF 填充至 5,242,880B”，`RootfsB.pad` 同理

- **[P3-4] `docs/RE_X3.md` R2 P2-14 残留：§0 指针仍指 `见文末 §22`、§1/§3 未限定“当前”、`44MB` 应为 43MiB、M4 标题 `01:0x` 应为 `01:5x`、`:3` “设备当前仍正常运行”含糊** | `docs/RE_X3.md:8`（“见文末 §22”，当前 M6 #4 在 §23）、`:36,38`（`当前主内核`/`当前根`）、`:44`（`0x2b00000 (44MB)`，实际 43MiB）、`:58`（`当前 bootflag=0（A 槽）`）、`:251`（M4 `01-02 01:0x 审核修复终版`，终版为 01:5x）、`:3` | 标题去“（进行中）”与 §23 新增已修 ✓；其余仍按旧值；§0 说明只写“本节表格”未覆盖 §1–§11（R2 P2-12/P2-14 建议未完全执行） | 按上述逐行修正（§0 说明扩为“§0 及 §1–§11 描述 2026-12-30 原厂 A 槽基线”，§1/§3 的“当前”加“当时”限定，§0 指针改 §22–§23 或 §23，44MB→43MiB，M4 标题 01:5x）

- **[P3-5] `docs/reports/flash_plan.md:132` 仍写“`admin`/`change-me-wifi` 与原厂 Web 口令一致”（R2 P2-13 未闭环；fork 补丁已修）** | `docs/reports/flash_plan.md:132` | R2 P2-13 裁定为不实；本轮实测 `patches/openwrt/m3-x3-fork-changes.patch` 内对应句已改（grep 0 命中）✓，但 `flash_plan.md`（历史 runbook，但随公开仓导出且未标该句已过时）仍保留；与 `BACKUP.md:39`、`SANITIZATION.md` 矛盾 | 改为“LuCI admin 与 WiFi 口令同值；原厂 Web 为另一套 MAC 派生口令（见 BACKUP）”

- **[P3-6] `patches/kernel/README.md` 与 `docs/UPGRADE.md` 仍把 v6.4 写成“当前守护/当前 v6.4”** | `patches/kernel/README.md:168`（§16 标题“M6（…当前内核与守护全量交付）”内“**当前守护 = `x3-offloadd` v6.4**”；而 `:179-180` §17 才是“当前 M6 #4、v6.5”）、`docs/UPGRADE.md:13`（“`x3-offloadd` 当前 **v6.4**（M6：…）”） | 当前实为 v6.5（`README.md:16`、`patches/rootfs/README.md`、`RE_X3:296`、`CHANGELOG:33`）；两处是 M6 #1–#3 遗留，影响“当前”表述准确性；其余 R2 P3-4 项（`:100` `现即`、`:126` 历史注、`:109` m3h 导出、标题）均已修 ✓ | `patches/kernel/README.md:168` 改“历史 M6 #1–#3 守护 = v6.4”，§16 标题去掉“与守护全量交付/当前”；`UPGRADE.md:13` 改“当前 v6.5（M6 #4；M6 #1–#3 为 v6.4）”

- **[P3-7] 文档相对路径/旧 `/tmp` 路径残留** | `release/M3l/README.md:30`、`release/M4/README.md:45`、`release/M6/README.md:10`（`reports/M3_acceptance.md`/`reports/flash_plan.md`/`reports/BACKUP.md` 从 `release/<ver>/` 应为 `../../docs/reports/...`、`../../docs/BACKUP.md`）；`docs/reports/README.md:28-29`（`BACKUP.md`/`TESTING.md` 在 `docs/reports/` 下应为 `../`）；`docs/reports/M3_acceptance.md:743-747`（`/tmp/m5audit_r1/*.md` 本机临时路径）；`docs/reports/README.md:38` `out/build/README.txt` 未标私有/工作区 | 以上多属反引号路径文本，非 `[]()` 可点链接；公开仓显式 Markdown 相对链接 0 失效；`release/M6/README.md:10` 同句既有 `reports/` 又有 `docs/` 前缀混用 | 统一相对路径与/或改为“工作区/私有归档：…；公开仓：…”，`/tmp/m5audit_r1` 改“私有归档 `reports/m6_audit_*`”

- **[P4-1] `x3_flash.py` 小瑕** | `:659` `--tclinux help` 仍写 `M3: expected ...; default M2 value`（`:497` detail 仍 `(M2 default; M3 pass --tclinux)`）；`preflight` 若 `X3()` 构造抛错（telnet/口令不可达），临时 `test.txt` 在 `try` 外创建不会删除；`enable_telnet` 仍对 HTTP 失败/响应体不含 `Open telnet success` 返回 True；`enable_telnet` docstring 位置在可执行代码之后（字符串未作 docstring，仅注释） | 建议 help 改“M6 #4 five”；把创建临时文件移入 `try/finally` 或先 `X3()`；`enable_telnet` 失败返回 False/抛错；docstring 上移
- **[P4-2] `x3_bench.py` 小瑕** | `:51` `key = … or 'F01122334450'` 使 `:52` `if not key: raise` 成死代码，且与“公开工具不内置 key”（README/SANITIZATION）表述不符；ARP 查不到时用占位 key 静默失败（6×3s 后报 RootShell 连接错）；`:44` `--host` 默认仍 `192.168.1.15`（x3_flash 已自动探测）；`x3_shell_lib.py:8` `re` 未用；`x3_regression.sh:10` 仍写“自动选唯一在线 adb 设备”（正文 44 行实际取第一台，SANITIZATION/TESTING 已写“第一台”），`:55` `rules_n` 死代码，`:100-104` 若 adb 中途离线 `tab_rules` 输出 0 可能把“未装规则”当“收敛清零”假 PASS | 去掉占位 fallback 让 `raise` 生效；统一 adb 描述/删除死代码；`tab_rules` 先确认 `adb get-state`/`PMAC` 非空再判收敛
- **[P4-3] `CHANGELOG.md:5` 重复子句**：`…此前 M6 #1–#3 为历史、M5 终版 03:4x、M4 终版 01-02 01:5x，快照见 out-m5-20270102/、release/M5/ 等；此前 M5 终版 03:4x、M4 终版 01-02 01:5x，均已保留在…`（同句重复两遍 M5/M4 说明） | 建议删重复
- **[P4-4] `M3_acceptance.md` 标题层级/格式**：`:784` `## 28.5` 为 H2，而 `### 28.1–28.4` 为 H3（`## 28.` 的子节应为 `### 28.5`；§28.6 同）；`§28.3` 首句 `#3 终版` 与 `#4` 终版混淆见 P2-2；`:795-796` §28.5 表把 R2 “公开仓/工具 NO-GO(P0×2)”写成整改项却指向尚不存在的 §28.6 | 统一 heading 级别并等 §28.6 落地后再交叉引用

## 3. 归档 / 维修包 / zip 复验（全部通过）

- **A（`雷神X3-逆向与移植`）**：`sha256sum -c SHA256SUMS.txt` → **4,153/4,153 OK、0 FAILED、rc=0**；`python3 -B verify_archive.py` → **`OK - files checked=4153, symlinks checked=997, errors=0`**；`SYMLINKS.txt` 997 行 = `find A -type l` **997** ✓。
- **R（`给维修师傅-雷神X3救砖`）**：`sha256sum -c` → **121/121 OK、0 FAILED、rc=0**（本检查读取 R 目录，已于 16:36 起冻结）；`R/11-参考资料` `.md` 数 = **99** = 工作区 `x3-owrt/reports/*.md` 99 ✓。
- **A/03 ↔ R**：`diff -rq` **无差异（rc=0）**；A/03 `sha256sum -c` 121/121 OK、rc=0 ✓（Round-1 P1-1 闭环）。
- **zip（16:35 重打）**：`雷神X3-逆向与移植.zip` 739,671,007B，sha256 **`d3396efda5bebe4e6f6069239a1cb188b27f8db7c66c2c52cf5b1a3a53aa5dd9`**，members 5,449，symlink **997**，`testzip()=None`；`给维修师傅-雷神X3救砖.zip` 66,671,655B，sha256 **`0529dc1110a16fbb9be3b84ab75dbc9bb163acd7ff7bd55d2898a3c826242eae`**，members 125，symlink 0，`testzip()=None`。（lead 消息中 `f7df…?` 为未定值；以上为实测。）
- **X4 两个 zip 未动**：`雷神X4-逆向与备份.zip` mtime 2026-12-30 17:38、`给维修师傅-雷神X4救砖.zip` 17:40 ✓。
- 归档当前说明：`A/00` 顶部 M6 #4 当前块 + 历史段标注 ✓；`B/【说明】这是啥.txt` 顶部 M6 #4 + 正确 five/回退命令 ✓；`R/00` 顶部 M6 #4、A/03=R 说明 ✓（实测 R 与 A/03 逐字节一致，当前成立）。

## 4. 文档/数值一致性核对（M6 #4）

### 4.1 当前 M6 #4 产物实测 vs 文档（全部对上）
实测产物（工作区 `x3-owrt/out/`，15:05 构建/写入）：
- five **`0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2`**（`x3_verify_out.py` PASS；`raw/m6_4_verify.txt` 需 lead 证据）。
- `KernelB.bin` 4,544,896B `edf472c3ba84aefd…` / `KernelB.pad` 5,242,880B `d9b52573b809fa67…`；`RootfsB.bin` 6,113,830B `02936916d3c34f46…` / `RootfsB.pad` 29,360,128B `a0c22916506f1a76…`；`root.squashfs` 6,112,946B `4fccb8792b5dbaa7…`；`Image` 14,778,880B `9f4194fe428f3af4…`；`m6-kernel.patch` 80,455B `7fb70d508c7c8507…`；`x3-offloadd` v6.5 103,560B `b935efefe2b8768b…`（源 63,316B `0cf627013414ffe1…`、`DAEMON_VERSION "6.5"`）；conf 1,279B `c8f141602dce203b…`；`x3-ipv6` 8,423B `f10dd9165f836ca5…`；`x3-mode` 16,868B `81b551a00f7279d9…`；`x3-offloadd.init` 683B `a55ef025…`；`dhcp.config` 2,020B `10867228…`；`firewall.config` 4,056B `82ee08ad…`；`patches/rootfs/` 16 文件与 `m6-rootfs` 目标路径逐一 sha 一致（x3-offloadd.c 与 out/build 同为 `0cf62701…`）。
- 文档一致项：`README.md:9-18`、`CHANGELOG.md` M6 #4 行/节、`release/README.md:7`（M6 15:1x ✓）、`release/M6/README.md`（five/大小/sha 均 ✓）、`docs/reports/README.md:10-11,36-38`、`docs/reports/M3_acceptance.md:798`（§28.5 M6 #4 产物行）、`docs/RE_X3.md:307`（§23 #8 当前产物）、`docs/TESTING.md:3`（five 对、但 v6.4 错见 P2-4）、`docs/BACKUP.md`（`root.squashfs` 6,112,946 `4fccb879`、v6.5、63,316 等 ✓）。`m6-kernel.patch` `git apply --check --reverse` 于 `m3-work/src/kernel-git` **REVERSE_CHECK_OK**，numstat = 4 文件 98+56+864+51=**1,069+**、17+20+207+8=**252-** ✓；`m5-kernel.patch == m4-kernel.patch` 45,826B `dcec428b…` ✓。
- `patches/rootfs/README.md`、`patches/kernel/README.md` §17、`patches/openwrt/README.md`、`patches/openwrt/wifi-ap-only/README.md`、`patches/experiments/README.md`、`scripts/*`：M6 #4 内容均已更新；`fewrite.sh`/`fewtest.sh` 词表恢复 20 个合法 8-hex（`02aabbcc ddee1122 …`）；13 份实验脚本 `bash -n` 全过（公开版 + 工作区 `patches-m3d/experiments`）；`wpad` 双启版已进 `wifi-ap-only/etc-init.d-wpad`（sha `72291f3c…` = m6-rootfs，R2 P2-5 内容闭环，仅 README 大小笔误见 P3-3）；`patches/kernel/README.md` 的非纯脱敏差异均为公开路径修正（`patches-m3d`→`patches/kernel`、`reports/`→`docs/reports/`、标题改 `# patches/kernel …`）✓；`CHANGELOG.md`/`patches/kernel/README.md` 的公开侧注释修订（`（仅私有归档，未导出）`）已生效；`docs/reports/README.md`/`INDEX.md`/`SANITIZATION.md` 三处私有清单均为**同一 3 份**（`audit_m4_round2_docs.md（仅私有归档，未导出）`、`audit_m4_round3.md（仅私有归档，未导出）`、`m6_audit_round1_docs.md（仅私有归档，未导出）`）✓；公开 `docs/reports` 实际 **92** 个 md（工作区 99 = 92 + 4 顶层文档 + 3 私有；lead 消息写 96 为计数误差）；`M3_acceptance`/`m6_audit_round2_repo` 等公开文本的 `（仅私有归档，未导出）` 自动标注已生效（非纯脱敏差异仅为该标注与路径修正，未发现旧句/截断回归）。

### 4.2 文档仍成立项
见 §1.2（P0/P1/P2-1/P3-1/P3-2）与 §2.2/上文 P2/P3/P4-3/P4-4；其中 **P1-2 README:107 旧 five**、**P2-2 M3 §28.3/§28.4 混杂**、**P2-3 §28.6/round3 缺失与预设 GO**、**P2-4 TESTING v6.4**、**P2-5 README 新变量/38 项未同步**、**P2-6 BACKUP:32 mtd12** 为文档类主要未闭环项。

## 5. Round-2 各项复验闭环（对照 `/tmp/m6audit_r2/repo.md`）

| R2 项 | 状态 | 核验依据 |
|---|---|---|
| P0-1 大写真实 MAC ×4 | **原始 4 处已 CLOSED**；等价泄漏以新形式复现（本轮 P0-2） | `audit_3.md:84`/`audit_5.md:17,156`/`audit_5_addendum.md:65` 均为 `f0:11:22:33:44:50`/`F01122334450` ✓；但 `audit_m3i_r3_docs.md:16,28,45` 与 EUI-64 仍可还原 |
| P0-2 X4 口令/哈希、PSK 哈希 | **原始具体串已 CLOSED**；新导出报告带出 `334450`/EUI-64（本轮 P0-1/P0-2） | `audit_3/4` 已 `f1ber@dm!n335590`+`$1$x3salt$JCqT…`；`audit_5_addendum3.md:184` 已 `wVuMY…`；`f1ber@dm!n`+真实后缀、`$1$uuxZ…`、`$1$H7oK…` 0 命中 |
| P1-1 postcheck MAC 占位断言 | **CLOSED** | 动态 `link/ether` 校验；mock：设口令 41/41、空口令 38/38；`X3_LAN_MAC` 可配；真机空环境 38/38 证据 |
| P1-2 `--host` 未传 `RootShell` | **CLOSED** | `X3.__init__`→`RootShell(host=HOST)`、`enable_telnet(HOST)`；`x3_shell_lib` 支持 `X3_HOST`/`X3_STOCK_*` |
| P1-3 硬编码 `.15` / test.txt/ffblock | **CLOSED** | `detect_local_ip`/`http_base`/`--http-ip`/`--http-base`；`preflight`/`write_test` 自动生成测试文件并清理；`flash` 提示改为 M6 #4 five；`--help` rc=0 |
| P2-1 `X3_ADMIN_PW` 双语义 | **PARTIAL**（代码/SANITIZATION 已拆 `X3_STOCK_*`；README 未同步 → 本轮 P2-5） | `x3_flash.py` docstring、`x3_shell_lib.py`、`SANITIZATION.md:50-55,179` 已写；`README.md:87-107` 未写 |
| P2-2 `_discover_telnet_key`/`enable_telnet` | **PARTIAL** | 新 `key_from_arp` 用 `ip neigh show`+`/proc/net/arp` 分 try（无 `ip` 的 Linux 仍能 fallback）；仍无 ping（文档未再宣称先 ping）；`enable_telnet` 失败仍返回 True（P4-1）；`X3()` 重试传 `HOST` ✓；“先打开网页再重试”提示已加 |
| P2-3 postcheck 打密码/旧 five/help | **CLOSED（help 小瑕 P4-1）** | 标签改 `<X3_ADMIN_PW>`/`pw=env/default`；`flash` 提示改 M6 #4；`--tclinux` help 仍 M3/M2 旧文案（P4-1） |
| P2-4 regression 假 PASS/--help | **CLOSED（残留小瑕 P4-2）** | mock SSH 失败 rc=2 零 PASS；无 state 行 FAIL；`--help` rc=0；`state` 严格数字；adb 中途离线收敛假 PASS 仍存（P4-2） |
| P2-5 缺双启 wpad 载体 | **CLOSED（README 大小笔误 P3-3）** | `wifi-ap-only/etc-init.d-wpad` = m6-rootfs = `72291f3c…`（实测 1,469B）；fork patch 说明更新为 M3e 双启；m3-work/openwrt/files 源仍旧（不影响公开载体） |
| P2-6 patches/openwrt README EEPROM/STA | **PARTIAL** | STA 双启/M3e 说明已修 ✓；`:15` “`wifi-cal/` 含 EEPROM 二进制”与 `wifi-cal/README` 仍未说明不在仓内（本轮 P3-3） |
| P2-7 UPGRADE:13 清单 | **CLOSED（v6.4 残留 → 本轮 P3-6）** | `:13` 已去掉 `09_ramoverlay`/EEPROM/Maofan 错误列举与多余 `）`；但仍写 `x3-offloadd 当前 v6.4` |
| P2-8 reports README §28.5/私有清单 | **CLOSED（新问题 §28.6/round3 → 本轮 P2-3）** | `§28.5` 已存在（H2）；私有 3 份在 README/INDEX/SANITIZATION 一致且与差集一致 ✓；`§28.6` 与 round3 报告是本轮新未闭环 |
| P2-9 M3_acceptance dhcp hash | **CLOSED（原行已 `b2ff528a`，但同节被 #4 值混杂 → P2-2）** | `M3_acceptance.md:775` 行现为 `dhcp b2ff528a…` ✓（属 M6 #3 值）；同节其它行为 M6 #4 值 → P2-2 |
| P2-10 BACKUP 双编号视图 | **PARTIAL** | `:8-9` 双视图说明已加 ✓；`:32` §1 备份项仍写 `mtd12(config)`（本轮 P2-6） |
| P2-11 BACKUP 占位口令/key | **CLOSED** | `:39` 占位说明已加；`:40` `f0:11:22:33:44:50 → F01122334450` 自洽 ✓ |
| P2-12 release README M6 日期 | **CLOSED** | `release/README.md:7`=`2027-01-02 15:1x` ✓；M3l/M4/M5/M6 README 均更新 |
| P2-13 flash_plan/fork 补丁“与原厂 Web 口令一致” | **PARTIAL** | fork 补丁已修（grep 0）；`docs/reports/flash_plan.md:132` 仍保留（本轮 P3-5） |
| P2-14 CHANGELOG/RE_X3 当前态残留 | **PARTIAL** | `CHANGELOG.md` 4/57/68/70 已修（M4 01:5x、§25.11、路径 `docs/reports/`）✓；`RE_X3.md` 标题去“进行中”、新增 §23 ✓；但 `:8` 指针/§1 §3 当前/44MB/M4 `01:0x` 残留（P3-4）；UPGRADE/kernel §16 当前 v6.4 残留（P3-6） |
| P2-15 sanitize REPL/占位映射 | **CLOSED** | 新 `sanitize.py` 完整 MAC 优先、大小写不敏感、`_FULL_MAC_MAP` 先替换；实测 `f0:11:22:33:44:50→f0:11:22:33:44:50`、`…:60/68`、X4 `…:55:90`、key `F01122335590` 与 SANITIZATION 表一致 ✓；新盲区→本轮 P0/P1 |
| P3-1 客户端 MAC | **CLOSED（colon 形式）/ 片段残留 P1-1** | `02:88:99:…`、`02:99:aa:…`、`02:11:…` 等 colon 形式全仓 0 命中；hex 词/常量仍可还原（P1-1） |
| P3-2 SSH 公钥/指纹 | **CLOSED** | `ssh-(ed25519|rsa)` 真实 base64 0 命中（仅 `m6_audit_round2_repo` 的省略号占位）；`SHA256:<40+>` 0 命中 |
| P3-3 m6_audit_round1_docs 损坏 | **CLOSED** | 该文件仅私有、公开仓不存在；引用处已自动标注“（仅私有归档，未导出）” |
| P3-4 kernel README 残留 | **CLOSED（§16 v6.4 → P3-6）** | `:100` `现即`已删；`:126` 已写“历史 M3k 版本 1,793B…当前 683B a55ef025”；`:109` m3h 已导出；标题改 `patches/kernel — …` ✓；§16 “当前 v6.4” P3-6 |
| P3-5 experiments 词表/README | **CLOSED** | `fewrite/fewtest` 20×8-hex 合法词；README 重写（仅 `ab.sh` 用 SRC/DST、通用 env、l2offload 路径）；`bash -n` 全过 |
| P3-6 docs 相对路径 | **PARTIAL** | `docs/reports/README` 标题/路径与 `release` README 部分修复；release M3l/M4/M6 相对路径、`/tmp/m5audit`、out/build 注记残留（本轮 P3-7） |
| P3-7 TESTING/release 使用前提 | **PARTIAL** | `release/README.md:13`、`docs/reports/README.md:3,7` 等已明确公开仓缺 pad；`TESTING.md:59` 仍未加“仅工作区/私有归档”；README:9 无 38 项注（本轮 P2-5） |
| P3-8 CHANGELOG 根路径 | **CLOSED** | `docs/reports/...` 已自动替换 ✓ |
| P3-9 scripts env.sh | **CLOSED** | `build.sh.example` `source "$(dirname "$0")/env.sh"` + 注释“先 cp env.sh.example env.sh”；`scripts/README.md` 同步 |
| P3-10 bench/shell_lib | **CLOSED（小瑕 P4-2）** | `x3_bench.py` 自动探测/`--x3ip`/`X3_SSH_KEY`/ARP key；`x3_shell_lib` 动态读 env；残留占位 fallback（P4-2） |
| P3-11 SANITIZATION 细节 | **PARTIAL** | `:34` mtd 范围、`:52` env 描述已修；ULA→`fd00:db8` 声明与实际不符（P3-1）、`__workspace__` 声明与 R2 报告片段不符（P3-2） |
| P4-1..P4-5 | **CLOSED（P4-1 的 help/临时文件、P4-2 `/tmp` 路径残留见本轮 P4）** | `x3_flash` docstring 已换 M6 刷新；`M3_acceptance:743` 仍 `/tmp/m5audit` 路径（P4-5）；`out/说明` 私有已更新；`reports/README:38` out/build 仍可加“私有”（P3-7）；`release/M6:19` SHA 列表措辞已改 |

## 6. 逐条回答 lead 的 6 个复核点

1. **全仓真实串/门禁盲区**：门禁（190 文件/fresh clone）**0 命中**，但**仍有真实凭据/标识可还原** → P0-1（`334450`/`33:44:50`）、P0-2（`F01122`+`33:44:50`/EUI-64 `f211:22ff:fe33:4450`）、P1-1（hex 词/常量 `02aabbcc`/`11223344`/`33445566`/`5566`/`0x02aabbcc` 等）、P2-1（`203.0.113.103`）、P3-1（ULA/IID）。均**不是**全 6 字节 colon MAC 或完整口令串，故门禁/脱敏规则均漏检；须扩规则（大小写不敏感、含 6 位片段、EUI-64、精确 hex 词、公网 IPv4、ULA 非白名单）。
2. **工具行为/文档一致性**：`x3_flash` 无环境变量 38/38、设口令 41/41、`X3_LAN_MAC`、`--tclinux` 错误值、`--host`、`--help`、`x3_shell_lib` 空口令抛错、`x3_regression` SSH 失败/无 state/`--help` 均按预期（mock+lead 真机 38/38 证据）；`x3_bench --help`、`x3_shell_lib` 无需网络抛错 ✓。残留：`README:107` 旧 five（P1-2）、`README` 新变量/38 注（P2-5）、`TESTING` v6.4（P2-4）、help/bench fallback 等（P4-1/P4-2）。**无需真机再跑**（38/38 与 41/41 路径已由 mock 与 lead 真机证据交叉证实）。
3. **`x3_shell_lib.py` 发布与归档**：公开 `tools/x3_shell_lib.py` = 无默认口令版 ✓（空 env 抛错）；归档 `B/tools/x3_shell_lib.py` 为工作区版（含本机默认口令）— 私有归档允许（私有目录/zip 含敏感信息是设计；公开仓不含）。确认无需去除，但建议归档 `README`/`B/说明` 已有“私有归档含真实口令，勿公开分发”注（如无请补一句）。
4. **私有清单与导出差集**：公开 `docs/reports`=**92** 个 md；工作区 `reports`=**99** 个（4 顶层文档 + 3 私有 + 92）；私有 3 份=README/INDEX/SANITIZATION 三处一致；`audit_m3h_*`/`audit_m3i_r2_*`/`audit_m3i_r3_docs`/`audit_m3j_round1` 均已导出 ✓。问题：`m6_audit_round3_*`（5 份）尚不存在却被三处文档列为已导出（P2-3）；lead 的“99→96”计数应为 92（口径差）。
5. **归档 4153/997、zip 哈希、§28.6 占位**：归档 A/R/A03 全部通过（4153/997、121/121、diff=0、两个 zip testzip=0、997 symlink、X4 zip 未动），zip sha 实测见 §3（`d3396efd…` / `0529dc11…`，非 `f7df…`）；`§28.6` **当前不在公开仓**（仅工作区 16:34 添加，晚于 commit），且已提前写“全部 GO、0 未闭环”与 5 份 round3 报告——**占位本身可接受，但须在公开仓实际存在且标“进行中”，并在 Round-3 全部完成后写入终稿+round3 报告+重新导出/提交**；在此之前不能以“0 未闭环”结项。
6. **删库重建是否清除旧 blob**：**是**——新 repo id/created_at、旧 sha `git fetch` = `not our ref`、raw URL 404、commit API 422、本地 fsck 无 unreachable、fresh clone 仅 190 文件/无旧 blob；远端仅 main/HEAD= `8a1a1adb…`。**要求达成**（但本次 M6 #4 新 content 又带入 P0/P1 真实串，修复后需再做一次新的单无父根提交并重复此验证）。

## 7. 结论

**仍成立未闭环项（按严重度）**：
- **P0×2**：P0-1 真实口令尾 `33:44:50`/`334450` 3 处；P0-2 真实 br0 MAC/后门 key 可重构（`F01122`+`33:44:50`、`f0:11:22:33:44:50`、EUI-64 14 处）。
- **P1×2**：P1-1 hex 词/常量还原真实主机+平板 MAC（`stock_table_slots_re.md:64-69` 等）；P1-2 `README.md:107` 旧 five 导致照抄 postcheck FAIL。
- **P2×6**：P2-1 家庭公网 IPv4 `203.0.113.103` 残留 22 处；P2-2 `M3_acceptance §28.3/§28.4` 历史=M6 #4 值混杂；P2-3 `§28.6` 与 5 份 round3 报告缺失且已预设“全部 GO”；P2-4 `TESTING.md` 仍 v6.4；P2-5 README 新变量/38 项说明未同步；P2-6 `BACKUP.md:32` 原厂备份仍写 `mtd12(config)`。
- **P3×7**：P3-1 ULA/IID/`:::`；P3-2 R2 报告半遮串/`ws`；P3-3 wifi-cal EEPROM/1,357B/pad 组成；P3-4 RE_X3 残留；P3-5 flash_plan:132；P3-6 kernel §16/UPGRADE v6.4；P3-7 相对/tmp 路径。
- **P4×4**：P4-1 `x3_flash` help/临时文件；P4-2 `x3_bench` 占位 fallback/regression 小瑕；P4-3 CHANGELOG 重复子句；P4-4 M3 标题层级。

**已确认通过**：远端删库清史（repo id 重建、`not our ref`、404、fsck 无悬空、fresh clone 190 文件）；归档 A/R/A03/zip 全量校验与 A/03=R 逐字节一致；M6 #4 产物/哈希/补丁 1,069+/252-/reverse-apply 与文档一致；`x3_flash` 41/41 & 38/38（mock+真机）、`--host`/RootShell、HTTP 自动 IP/临时文件、regression 假 PASS 修复；R2 原始 4 处大写 MAC 与 X4 口令/PSK 哈希/公钥 14 处等具体串已清；公开/私有报告导出差集与 3 份私有清单一致；`patches/rootfs` 16 文件逐字节一致；`wpad` 双启载体已就位；`m6-kernel.patch 7fb70d50…`/`x3-offloadd v6.5 b935efef…` 等 M6 #4 数值全对。

**VERDICT: NO-GO**（P0=2、P1=2 未闭环；另 P2=6、P3=7、P4=4）

**NEW_ISSUES: P0=2 P1=2 P2=6 P3=7 P4=4**

**ROUND2_CLOSURE**：R2 报告 P0×2/P1×3/P2×15/P3×11/P4×5 共 36 项中，**原始具体串/功能修复 33 项 CLOSED 或 CLOSED-with-residual（残留均为上述新编号项）**；**P2-1/P2-6/P2-13 为 PARTIAL**（对应本轮 P2-5/P3-3/P3-5），其余未闭环集中于本轮新 P0/P1（由新导出报告/片段引起）与 P2/P3/P4 所列。

---
*审计员 `audit3-repo`（只读；未修改被审文件；未 push/改史；未 SSH/adb 连 X3；临时目录 `/tmp/audit3_repo_r3_work/`）；报告完成 2027-01-02 17:12 Asia/Shanghai。*
