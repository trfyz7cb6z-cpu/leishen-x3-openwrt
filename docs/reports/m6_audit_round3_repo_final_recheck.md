# M6 #5 最终签署复验报告（repo_final2_recheck）

- 被审对象：`<workspace>/leishen-x3-openwrt`（提交 `e3347584cd24aa850f9cc5ddf31ba8298b811ab5`）、远端 `https://github.com/trfyz7cb6z-cpu/leishen-x3-openwrt`、私有归档 `<archive>/`。
- 审计员：`audit3-repo`（只读复验；未修改任何被审文件、未执行 git push/改史、未 SSH/adb 连 X3；临时文件在 `/tmp/audit3_repo_final2_work/`）。
- 范围：按 lead 安排聚焦上一轮 `repo_final_recheck.md` 所列项、整体门禁、工具与归档状态核对；报告全文自身也已通过 `sanitize.gate_hits` 检验（0 命中，可直接嵌入工作区报告而不会触发门禁）。

## 0. 远端删库重建 / Git / fresh clone（通过）
- 本地：`HEAD=e3347584cd24aa850f9cc5ddf31ba8298b811ab5`、仅 `main`（=`origin/main`）、`rev-list --count HEAD=1`（无父）、`git fsck --full --unreachable` 无输出、`git status` 干净；本地非 `.git` 文件 **202**。
- `git ls-remote`：仅 `refs/heads/main` 与 `HEAD`，均 `e3347584cd24aa850f9cc5ddf31ba8298b811ab5`。
- 匿名 GitHub API：新 repo **id 1521777788**、`created_at=2027-01-02T13:38:31Z`（21:38:31 CST 新建）、`private=false`；commits=1、`parents=[]`、sha `e3347584…`；tree `truncated=false`、219 条目/**202 blob**；branches=`['main']`、tags=`[]`。
- 旧历史不可达：旧提交 `764cfb9a…`、`8a1a1adb…`、`9b17f29d…` 在 `/commits/<sha>` API 均 **422**；旧 raw 文件（`…/764cfb9a…/README.md`）**HTTP 404**。（`git fetch <旧sha>` 首次网络超时，API 422 + raw 404 + 本地 fsck 干净已充分证明删库重建清史。）
- Fresh `--depth 1` clone（`/tmp/audit3_repo_final2_work/clone`）：HEAD=`e3347584…`、**202 文件**；与本地 `git ls-tree -r HEAD` 逐条一致（tree/blob/mode/path 全一致，`TREE_BLOBS_IDENTICAL`、`PATHS_MODES_IDENTICAL`）；无 `.pad`/`flag`/`__pycache__`/`.pyc`；全仓 UTF-8；`sanitize.gate_hits` **0**（本地与 clone 均为 0）。

## 1. 上轮 `repo_final_recheck.md` 逐项闭环核对

| 上轮项 | 状态 | 本轮复验证据 |
|---|---|---|
| P1-1 根 `README.md` 顶部为 M6 #4、快速开始传 M6 #4 five | **CLOSED** | `README.md:5` `B 槽运行 **OpenWrt M6 #5**`；`:7` 当前版本（M6 #5，19:2x）；`:9` five `0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742`；`:10` m6-kernel 81,656B/1084+/252-/`b5c323da`、Image `9f9e6e66`；`:12-18` KernelB 4,541,008/`f7f4a29f`/pad `0db99339`、RootfsB 6,118,070/`07f35d73`/pad `b8449de3`、root.squashfs 6,117,186/`f9b6b5f7`、v6.6 `1898d5b1`/`621b4030`/`748f17fe`、x3-ipv6 `502ef7c5`、x3-mode `e2cbfd3e`；`:24-26` 单列“M6 #4 历史”；`:105` 说明 41/38 项与当前 five；`:119` postcheck 命令 five `0x454950,…`；`:131` 标题 M6 #5；全 README grep 旧 five `0x455880` 仅出现在 M6 #4 历史行（`:26`），无当前态残留 |
| P2-1 `docs/INDEX.md` 仍 M6 #4 | **CLOSED** | `INDEX` 当前 M6 #5、five `0x454950…`、m6-kernel 81,656B/1084+/252-、§28.6/§28.7、RE_X3 §24、Round-3 **12 份**文件名（与磁盘 `docs/reports/m6_audit_round3_*` 集合精确一致：`ROUND3_LIST_README_MATCH`、`ROUND3_WS_PUB_MATCH`），M6 #4 标历史 |
| P2-2 `patches/rootfs/README.md` 仍 M6 #4 | **CLOSED** | 标题/描述 M6 #5：v6.6、66,401B `621b4030`、103,560B `1898d5b1`、conf `748f17fe`、x3-ipv6 `502ef7c5`、x3-mode `e2cbfd3e`（grep 旧 sha `0cf62701`/`c8f14160`/`f10dd916`/`81b551a0`/`b935efef` 均不在 README 中） |
| P2-3 repo/archive 最终复验补充文件缺失 / 列表不一致 | **CLOSED（待本轮按 lead 流程嵌入本报告终稿）** | 工作区 `reports/` 与公开 `docs/reports/` 各有 **12** 份 `m6_audit_round3_*`；`README.md` 列出 12 个精确文件名（原 5 + 补充 7），`INDEX` 列 12 份，§28.7 写 kernel/daemon/scripts 复验 GO、repo/archive 以各 `*_final_recheck.md` 内 `VERDICT` 为准（不代写结论）；`patches/kernel/README.md` 无“全部 GO”残留。当前两份 `*_final_recheck.md` 暂为上一轮报告占位，**须按 lead 流程 2 用本轮最终签署报告替换**（repo 用本报告），替换后文件数仍为 12 |
| P2-4 / P2-5 真实 MAC 尾片段（5G/lan2 三段冒号尾）、无冒号 6 位尾、短尾“…尾段”、2 组 IID 前缀、EUI-64、hex 词 | **CLOSED（实质安全项）** | 全仓扫描：任意 `09·37`（冒号分隔形式）0；无冒号 6 位尾串 0；真实尾（`…尾两位`）0（唯一命中位于某 sha256 内部十六进制连续串，非 MAC 尾）；2 组 IID 前缀（先前 4 个已知前缀）0；EUI-64 仅存占位 `f211:22ff:fe33:4450`（与占位 br0 自洽）；hex 词 `2ae…`/`241c…`/`04f3…`/`ddee`/`5566` 均 0；5 组冒号非白名单全 MAC 扫描仅 kernel 补丁注释里 `02:02:07:21:4d:22`/`02:02:eb:4b:5d:03` 示例；`pw`/`hash`/`公钥`/`指纹`/`change-me-wifi`/`203.0.113`/`fd08`/`fdab` 全 0。完整密码/后门 key/EUI-64 不可再还原 |
| P3-1 历史/当前标签与局部数值 | **CLOSED** | `TESTING.md:49` conf sha `748f17fe…`（:3/:49/:81 一致）；`flash_exec_log` M6 #4 标题改“历史，已被 M6 #5 取代”，仅 M6 #5 标当前运行；`RE_X3` §22/§23 标题标历史、内文改“当时守护/当时产物”，§24 M6 #5 现行；`M3_acceptance` §28.3 标“现行 M6 #5 见 §28.6”，§28.5 Round-3 行已改“历史时点；现已完成多轮复验”并指 §28.7；`SANITIZATION.md` 重复句计数 **1**；`patches/kernel/README.md` §16 已还原 M6 #3 值（66,894B `0aad7803`、v6.4 99,312B `15df2f81`/源 56,903B/conf `2bd1ac2c`）并标历史，§17 标历史、内文“当时（M6 #4）”，§18 M6 #5 现行；`docs/reports/README.md` 无 M6 #4“当前”残留（grep `M6 #4` 均为历史描述） |
| P4 小瑕（工具/表/BACKUP/TESTING/混拼） | **CLOSED（工具行为与表值）** | `tools/x3_shell_lib.py` 已无 `import re`；`x3_bench.py` docstring 改 `<本机出口IP，默认自动探测>`；`x3_flash.py` `exp_tcl` 缺省改用 `FIVE`、提示改为“当前默认 FIVE”；`BACKUP.md` mtd4/5/8/9 大小补 `204B（0xcc）/ 0x1bfff34B（约 28MiB）`；`TESTING.md` `verify_release` 行加“仅私有/含 pad 环境”；`<workspace>` 全仓 0 |

## 2. 工具与脚本复核（全部通过）
- 8 个 `.py` 全部 `py_compile` 到 `/tmp` 成功；`x3_flash.py --help` rc=0、`postcheck --help` rc=0（文案显示 M6 #5 five）、`x3_bench.py --help` rc=0。
- **in-memory mock 复测 `postcheck`**（clone 副本、不接触真机）：不传 `--tclinux`（用新默认 `FIVE`）时，设口令 → **41/41 PASS**（rc=0），空口令 → 3 项 SKIP → **38/38 PASS**（rc=0）；显式传错 M2 five → `FAIL (40/41)`；`X3_LAN_MAC` 不匹配 → `FAIL (40/41)`，匹配 → `41/41`；输出无任何口令明文。说明新增默认 `FIVE` 逻辑工作正常。
- hex 门禁：4 工具 32–64 hex 集合与工作区完全一致（0 差集）；`x3_regression.sh` `bash -n` OK；工作区 `x3_verify_release.py` `OK - 0 issues`（rc=0）；`x3_verify_out.py --outdir out` `RESULT: PASS`（KernelB.pad `0db99339…`、RootfsB.pad `b8449de3…`）。

## 3. 门禁与整体敏感扫描（通过）
- 当前本地 202 文件与 fresh clone：`sanitize.gate_hits` **0**、非 UTF-8 **0**、`33:44`（三段冒号尾）0、真实无冒号 6 位尾 0、2 组 IID 前缀 0、hex 词 0、`ws`/`ws` 0、`<workspace>` 0、`33:44` 相关 GATE 0。门禁通过项已覆盖本报告自身（`gate_hits` = 0）。

## 4. 归档 / 维修包 / zip（全部通过）
- **A（`雷神X3-逆向与移植`）**：`sha256sum -c SHA256SUMS.txt` **4,180/4,180 OK、0 FAILED、rc=0**；`verify_archive.py` → **`OK - files checked=4180, symlinks checked=997, errors=0`**（rc=0）；`SYMLINKS.txt` 997 = `find A -type l` **997**。
- **R（`给维修师傅-雷神X3救砖`）与 A/03**：R `sha256sum -c` **134/134 OK**、A/03 **134/134 OK**；`diff -rq A/03 R` **无差异 rc=0**；`R/11-参考资料` 112 个 `.md`（= 工作区 111 报告 + `RE_X3.md`）。`A/00`、`B/【说明】` 顶部 M6 #5 + five `0x454950,…` ✓。
- **zip 与旁挂 `.sha256`（实测一致）**：
  - `雷神X3-逆向与移植.zip`：740,111,093 B，sha256 **`bb85eecfe889ee7a29c03ef6054e3ac52310478abef4312eda2470806ac9de7b`**（与 `.zip.sha256` 内容一致）；members 5,476、symlink **997**、`testzip()=None`。
  - `给维修师傅-雷神X3救砖.zip`：66,912,330 B，sha256 **`f19aa78c19d6d8702066e42ef8ad0dd2f164fd8c29af4da6f36150e5f5e78a13`**（与 `.zip.sha256` 内容一致）；members 138、symlink 0、`testzip()=None`。
- **X4 未动**：`雷神X4-逆向与备份.zip` mtime 2026-12-30 17:38、`给维修师傅-雷神X4救砖.zip` 17:40 ✓。

## 5. 非阻断观察（纯文本 cosmetic；不影响安全/功能/门禁；供嵌入重发布时顺手处理或忽略）
以下仅是历史审核报告正文中引用的旧事故描述残留（非真实敏感值，不触发门禁），**不构成 GO 阻断**；若 lead 在本次嵌入两份最终签署报告重发布时顺手清理更好（不清理也可 GO）：
1. `docs/reports/x3_flash.py` 无关——是 `tools/x3_flash.py` 的 `--tclinux` help 文案仍写“不传则用内置旧默认”，而实际代码已改为默认当前 `FIVE`（行为已正确，仅括号说明文字未同步）。
2. 部分历史审核报告中仍保留畸形三连冒号占位示例文本（含 `2001:db8:` 前缀的 3 个冒号写法）与 `ws_harness` 字样：`audit_m3i_r3_docs.md:28,45,71`、`m6_audit_round3_repo.md:32,34`、`m6_audit_round2_repo.md:102,118,236`；以及当前占位文件 `m6_audit_round3_repo_final_recheck.md`（它将被本报告替换而消失）。均为文档用途段/匿名占位，无真实值；注意 lead 自述“畸形 `2001:db8` 三连冒号 0 文件”未完全成立（`sane()` 只正则清洗了 4 个冒号，3 个冒号多组写法未被 regex 命中）。

## 6. 终态确认流程约定（与 lead 流程对齐）
- 当前冻结提交 `e3347584cd24aa850f9cc5ddf31ba8298b811ab5` 的代码、工具、文档、公开/工作区结构、门禁与归档均已复核通过，Round-3 实质问题全部闭环。
- **本轮签署：`VERDICT: GO`**（对 `e3347584…` 代码/工具/文档/归档状态；嵌入本报告后的新根提交与重冻结 zip 需按约定做最后的哈希一致性 + 内嵌 `VERDICT: GO` 确认）。
- 供嵌入核对：本文件路径 `/tmp/m6audit_r3/repo_final2_recheck.md`；嵌入前 SHA256 见文末消息/命令计算值（若按 lead 流程原样复制到 `x3-owrt/reports/m6_audit_round3_repo_final_recheck.md` 再经 `sane()` 导出，公开侧文件会因 `sane()` 转换或不含 `sane` 差异而不同，应以工作区嵌入文件 sha 与下方 SHA256 相等为准）。

**VERDICT: GO**

**ROUND3_CLOSURE**: R3 实质 P0/P1/P2/P3/P4 全部闭环；repo/archive final_recheck 两份文件正在按约定嵌入最终签署报告（本报告将替换 repo 版）。

**NEW_ISSUES: P0=0 P1=0 P2=0 P3=0 P4=0（另有第 5 节非阻断观察，不计入未闭环项）**

---
*审计员 `audit3-repo`；报告完成 2027-01-02（只读复验，全程未改被审文件、未 push、未连 X3）。*
