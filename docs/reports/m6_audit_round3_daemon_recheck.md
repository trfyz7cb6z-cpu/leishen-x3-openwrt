# x3-offloadd v6.6 独立守护进程 C 复验（Round-3 整改后复验）

- 状态: **COMPLETE（只读源码 + harness 复验）** | 复审员: `audit3-daemon`
- 被审源码: `/tmp/m3k/x3-offloadd.c`（2,114 行 / 65,090 B / SHA-256 `c2cd0cf5b5e5cb4d66153b0e3d196cbc7f1a1e46e6cd6721337c9095ec49cdc7`；与 `/tmp/m6plan/x3-offloadd.c.v66` 完全一致）
- **VERDICT（本轮代码状态）: NO-GO** — 仅差 2 个 P2 局部代码小改（无 P0/P1）。
  - **本轮未闭环代码项计数**: `P0=0 P1=0 P2=2 P3=0 P4=0`（两个 P2 分别是 R3-P2-1、R3-P2-2 的剩余部分）。
  - 另有 **1 项 M6 #5 发布前文档/conf 同步任务**（见 §4，不属代码逻辑 bug，发布前完成即可）；R1 残余 P3/P4 的建议见 §3（若双方书面接受设计取舍共识，P3 未闭环=0）。
- **R3 逐项状态**: `R3-P1-1` 已闭环；`R3-P2-1` 部分闭环（剩目标 tc 文本识别）、`R3-P2-2` 部分闭环（剩处理顺序覆盖）；`R3-P4-1`..`R3-P4-5` **全部已闭环**。
- 你要求真机补的 stderr（`RTNETLINK answers: No such file or directory`）与 `delete_rule` 容忍列表（含 `No such file`）一致，已闭环 R2 遗留核实点；真机看到 IPv6 `protocol ipv6 ... handle 0x102` 规则，也再次确认 handle 方案在 IPv6 生效。
- **转 `VERDICT: GO` 条件**: 修 §5 的 **A（`pref_conflict` 识别增加 `Invalid argument` / `does not match`）** 与 **B（`refresh_sta` 两遍处理：先全部 fresh 成功 dump，再统一结转 grace/dump 失败）**，跑过 §5 回归用例；文档/conf 同步随 M6 #5 统一构建时完成。

## 0. 基线与边界（实测核验）

| 项 | 实测值 / 说明 |
|---|---|
| 被审源码 `/tmp/m3k/x3-offloadd.c` | 2,114 行 / 65,090 B；sha256 = `c2cd0cf5b5e5cb4d66153b0e3d196cbc7f1a1e46e6cd6721337c9095ec49cdc7` |
| 副本 `/tmp/m6plan/x3-offloadd.c.v66` | sha256 与上面完全相同 |
| `DAEMON_VERSION` | `"6.6"`（源码 `:83`）；CLI harness 实测 `--version` 输出 `x3-offloadd 6.6`、rc=0 |
| `out/build/x3-offloadd.c`、`m6-rootfs/usr/sbin/x3-offloadd` | 仍 v6.5（`0cf627013414ffe1b0e674d332c807e870d4ae3dc2275e620f544499bdd7748e`、`b935efefe2b8768b94b4c8e2d27c694c0a9e7410206cff4b7edfcae9688dbeb3`），符合 M6 #5 统一构建安排 |
| `/etc/x3-offloadd.conf`（`out/build/` 与 `m6-rootfs/`） | sha256 = `c8f141602dce203b356ebcc295d9b8c4d9c066c8fe7d786380fd5f94b40caf2c`，与 v6.5 相同，尚未写 handle/旧版策略注释（见 §4） |

- 只读边界：未修改 `/tmp/m3k`、`<vol1>` 下任何被审文件；未 ssh/adb 真机。所有副本、harness、编译产物均在 `/tmp/audit3_daemon_work/v66/`。
- 宿主编译：`gcc -std=gnu11 -O2 -static -Wall -Wextra -Wshadow -Wconversion -Wformat-truncation=2` 与 `-Os` 均 rc=0；仅 8 处既有良性 `-Wsign-conversion` + `delete_rule` `prefs[8]` 的 `-Wformat-truncation`（`:911`，与 v6.5 相同，非本轮新代码；`warn_strict.txt`）。无 `-Wshadow`、未初始化或格式串警告。
- 测试副本保真声明：`state_copy_v66.c` 只把 `run_capture` 定义改名供 mock、把 `x3_ipv6_offload` sysfs 路径换到工作目录，业务逻辑与 v6.6 完全一致；`state_cli_v66.c` 另换 lock/conf 路径；`slowbin/slow_copy_v66.c` 另换 TC/IW 路径。

## 1. R3 逐项复验结果

| R3 编号 | 级别 | v6.6 状态 | 代码与本轮证据 |
|---|---|---|---|
| **R3-P1-1** | P1 | **已闭环** | `:123` `static int ap_miss[MAX_APS];`、`:634` `int merged_miss[MAX_APS];`（`ap_list/new_aps/merged` 均 `[MAX_APS]`）。本轮在**未打任何补丁的 v6.6 原源码**上跑 ASan+UBSan：`harness_aps_v66 9`（9 fresh → n_aps=9）、`harness_aps_v66 grace`（8 fresh + 1 grace → n_aps=16）、`harness_aps8_v66`（8 AP 替换 1 个 → n_aps=9）、`harness_aps_v66 8`（8 fresh → n_aps=8）、`harness_aps2_v66`（8 旧 AP 全消失 + 8 新 AP → 8 fresh + 8 grace：`n_aps=16 nsta=16 ap_miss[8..15]=1,1,1`，再刷 3 次 grace 正常到期 n_aps=8；随后安装流、`rate_check`、`tick` 均正常）。以上全部 rc=0，`aps*_err.txt` 均 0 字节。 |
| **R3-P2-1** | P2 | **部分闭环（剩余 P2：真机目标 tc 文本不匹配 → 协议/kind 冲突主场景仍失效）** | `alloc_pref(t)`（`:254-263`）、`pref_bad_until`（`:120`）与跳过逻辑本身（`:851-859`）机制正确：H3.12e–H3.16e（模拟含 `Protocol mismatch` 的文本）验证：200 冲突 → `pref_bad_until[0]=t+20`、`next_try=t+1`、`tries=0`（不走 20s/300s 退避）、`n_fail++`、`delfail=0`、外部规则保留；1s 后 `alloc_pref` 跳过 200 → 装到 201（handle 0x101、`pref_owner` 对应、invariant 通过）→ reconcile 不动作 → 过期后再撞 200 再跳 202。**但 `:851-852` 仅匹配 `File exists` / `mismatch` / `Mismatch`**。目标 `/usr/sbin/tc`（实测 sha `a2fc99a1483a674dc395842b375d6b39e028117abe692a29374167d8ba7cfd28`）不依赖 libmnl/libnl（`NEEDED` 只有 `libgcc_s.so.1`、`libc.so`），且其 `nl_dump_ext_ack`（地址 `0x485e8`）与 `nl_dump_ext_ack_done`（`0x485f0`）均为 8 字节空桩（机器码 `00 00 a0 e3 1e ff 2f e1` = `mov r0, #0; bx lr`）→ **extack 消息文本不打印**；协议冲突在内核 `cls_api.c:2045-2047` 返回 `-EINVAL`，kind 冲突在 `:2417-2420`、`:2615-2616` 返回 `-EINVAL`，故目标 `tc` 只打印 `RTNETLINK answers: Invalid argument`（与你在真机看到的格式一致）。因此**外部 ipv6 / `protocol all` u32 / `protocol ip` u32 占用 200 在真机不会触发 skip**：H3.8t–H3.11t 实测 `pref_bad[200]=0`、`tries=1→2→3`、`next=3021/3041/3341`、300s 后仍选 200 失败（`fails=4`、201..247 未用）；H3.17k 证明即便 extack 有效，`Specified filter kind does not match existing one` 也不含 `mismatch`。`File exists`（同 handle/同 key 冲突）能匹配并跳过（H3.18s–H3.21s：撞 200 同 key → 1s 后装到 201）。**同 key 遮蔽（信息级备注）**：真实内核允许同 key 不同 pref 并存（`tc_exp4_out.txt` 实测 200 无 handle 与 201 handle 0x101 同 key 均 rc=0），但 tc 先查低 pref 200 → 旧版在 200 的同 key 规则（含旧 redirect）先命中改写转发，201 的我方规则虽装上但被遮蔽；建议见 §5 A2 日志提示。 |
| **R3-P2-2** | P2 | **部分闭环（剩余 P2：处理顺序相关，失败 AP 排在 `iw dev` 前面时仍覆盖 fresh）** | `:698` dump 失败/截断结转已改传 `from_grace=true`；H1.9（仅 phy0 报告 M1、dump 失败）通过（旧 STA/规则均保留）；H1cB.1 当健康 fresh 的 AP 排在 `iw dev` 前面时 fresh(-60) 胜出并切换 redirect（通过）。**根因**：`:676-701` 在**同一遍循环里**按 `iw dev` 顺序处理 AP——排在前面的失败 AP 先 `from_grace=true` 把旧 STA 写入 `newsta`；后面的 fresh AP 用 `from_grace=false` 走 `s.sig > newsta[i].sig`（`:552`），fresh 信号更弱（-60 < -40）时无法覆盖。实测 **H1cA.1**（失败 AP 排前）：`sta_ap=phy0-ap0 sig=-40 f.ap=phy0 redir=phy0`（规则不变）；**H1cC.1（真机 `iw dev` 顺序 phy1 在前 phy0 在后，`m6_4_verify.txt` 实测）**：5G phy1 旧 STA(-40)、漫游到 2.4G phy0(-60)、phy1 dump 失败 → `sta_ap=phy1-ap0 sig=-40 f.ap=phy1 redir=phy1`（规则仍指向 dump 已失败的旧 AP）。与 R3-P2-2 原问题同源，窗口同性质（持续到信号反转或 dump 恢复）。 |
| **R3-P4-1** | P4 | **已闭环**（含可接受的设计边界说明） | `cleanup`（`:1813-1840`）：`clsact_owned && sig_count<2` → 先 1 次 `qdisc del`，失败且预算未耗尽才 `sweep_prefs`；否则 `sweep_prefs`。实测（`slowbin/`，250ms 慢 tc / 挂起 30s tc）：owned=1 慢 tc → **255ms、1 次调用、`qdisc del` 1、`del` 0**（48 规则一次全清；v6.5 需 3s 且仅删 12/48）；qdisc del 失败回退：mock H4.13（4 次调用、自有删净、外部 205 保留、clsact 保留），slowbin H（qdisc del 失败后 sweep，3003ms、13 调用、预算内）；挂起 tc 各 case 均 ≤ 预算（3003ms）。owned=0 → 只删自有 handle（H4.2/4.6，外部与 clsact 保留）。**边界说明（非代码阻塞，接受为取舍）**：`clsact_owned=0` 且 tc 慢到 250ms/次时，48 个串行 del 在 3s 内只能删约 12 个（A 实测 `3002ms del=12`）；正常目标 tc（约 20–40ms/次）约 1–2s 可删完；慢盘下既不能超预算也不能用 `qdisc del`（会连外部一起删），残余靠下次启动/重启兜底，符合“3s 内退出优先”目标。 |
| **R3-P4-2** | P4 | **已闭环** | `:1885-1894` `--version`/`--help` 同一预锁循环（在 `openlog`/flock 前）返回 0；后段 `--help` 分支已删。C7：`--help`（无锁）rc=0 且**不创建锁文件**；`--help`（锁被占）**rc=0 输出 Usage**（v6.5 为 rc=1）；`--version`（锁被占）`x3-offloadd 6.6`。 |
| **R3-P4-3** | P4 | **已闭环** | `:457-461` `nargs>=47` 分支先 `if (err && errlen) err[0]=0;` 再 return -1。T6e：`run_tc(47,…)` 返回 -1 且 `err[0]==0`；`run_tc_out`/`run_iw_out` 47 参数同样 -1 且 `out=NULL/trunc=1`。（当前 `install_rule` 调用 35 参数，本就不触发，属消隐患。） |
| **R3-P4-4** | P4 | **已闭环** | `:128` `static volatile sig_atomic_t sig_count;`；`on_sig`（`:1842-1846`）仅 `sig_count++; stopping=1;`；所有读取在主循环/清理上下文。T6a–d（300ms 全局 deadline→302ms、800ms 单命令→804ms、sig2 立即中止 3ms、sig1 下短命令照常成功）全过。 |
| **R3-P4-5** | P4 | **已闭环** | `:1633-1634` `last[512]`、`cur[512]`；16 个 15 字符 AP 名 + 逗号最多 255 < 512，不截断。启动 `aps:` + `start … aps=` 两行并存：你说明“`log_aps_if_changed` 在 `start` 前调用用于初始化 `last` 基准”——**接受这一解释**（避免启动后第一次变化误报；两行信息不冲突，如担心歧义可在文档注明，无需改代码）。 |

**小结**：R3 的 P1（1 项）与 P4（5 项）共 6 项完全闭环；两个 P2 各差一个明确边界（A: 目标 `tc` 无 extack 的 `Invalid argument` 识别；B: `refresh_sta` 同遍处理导致顺序敏感）。

---


## 2. 回答任务书 ②：pref 冲突跳过 / `next_try = t+1` 的不变量与交互核对

逐项核对代码与实测：

1. **`offload_pass` 的 `t >= f->next_try`（`:1165`）**：conflict 分支只写 `f->next_try = t + 1`、不写 `installed/pref/owner`（流本就不 installed），`f->next_try` 非 0 且 ≤ 1s 后生效；下秒 `offload_pass` 再次进入 `install_rule` → `alloc_pref(t)` 跳过 `pref_bad_until > t` 的槽 → 选中其它空闲 pref。实测 H3.13e：t=3200 冲突、next=3201、tries=0，t=3201 装到 201，pref 200/201/202 的 owner/DB/不变量全对。
2. **与 `f->tries` 的关系**：`pref_conflict` 分支在 `:860 f->tries++` 之前 `return`，因此**不增加 `f->tries`**。若某流先前已有 `tries`（例如 ENOSPC 失败过 1–2 次）随后遇到 pref 冲突，重装成功时 `:893` 清 `tries=0`（install 成功 `:873-894`）；在没成功装上的间隔内保留旧 `tries` 不会误触发 `MAX_TRIES`（因为不递增）。逻辑正确（H3.12e–H3.16e、stress 覆盖）。
3. **`pref_owner` 与 `pref_bad_until` 的区分**：
   - `pref_owner[p]` 仍只表示“守护认为自己有一条 flow 占用 pref p”的索引+1；conflict 时 `pref_owner[p]` 从未被设置，保持 0 → `alloc_pref` 不会因为 `pref_bad_until` 误判容量耗尽，`pref_owner` 与 `installed` 严格一一对应。
   - 48 个槽被临时 `pref_bad_until` 全部占满（其他冲突）而 `pref_owner` 全空时，`alloc_pref` 的回退分支（`:259-261`）返回最低 `pref_owner==0` 槽（200）→ 该流尝试后再次 `pref_bad_until[200]=t+20`、`next=t+1`。
   - **全 48 槽都被外部占用时的退避强度（P4 观测项，非逻辑错误）**：我用 `harness_conflict_v66`（extack 文本、48 个 pref 全放外部 ipv6、模拟 100s）实测：流永不 installed，`tries=0`、`n_full=0`（没有触发 pref 满计数 `n_full`），但 **每秒重试 1 次**（每次约 2 次 `add` + 1 次 `del` ≈ 3 次 tc fork/exec），`tc_calls=302/100s ≈ 3.0 次/s`，`n_fail=100`。不会崩、不变量全过；只有“所有 48 个 pref 都被外部规则占用”这种极端场景才会持续 ~3 tc/s 的重试开销（单个冲突槽只让它跳一次就装到其它槽，不会循环）。建议做轻量增强（可选）：同一条流连续 conflict 达到 5 次后把 `next_try` 退到 `t+10`（仍保持 1s 探测其它槽的常见路径），即可把极端全占场景降到 ~1 次 tc/s。这不影响 P2-1 的修复正确性。
4. **`reconcile` 的交互**：`reconcile`（`:1406-1545`）不读也不改 `pref_bad_until`；只按 `handle==hfp(pref)` 判断自有规则（外部/旧版规则不在 `our_seen`，不会被删，H3.14e 验证外部 ipv6@200 保留、自有 201 保留）。因此 conflict 跳过与 `reconcile` 互不干扰；`pref_bad_until` 的 20s 过期后自动重新尝试，无需 `reconcile` 清理。
5. **`f->delfail` 在 pref conflict 路径未被改动**：`install_rule` 只处理**未安装**流（`offload_pass` 在 `if (f->installed)` 的 `else` 分支才调用），未安装流在进入安装前 `delfail` 已为 false（任何 `delete_rule` 成功都会置 `delfail=false`；新分配/亲和流 `delfail=false`；H3.12e 实测 `delfail=0`）。在 conflict 分支 `f->delfail` 未被清 0 只在理论上对“外部直接调 install_rule 给已装流”有意义，当前代码路径不可能，**无问题**。
6. **失败重试中的副作用调用顺序**（一个值得注意的小点）：`f->tries++` 只在非 `pref_conflict` 的普通失败分支（`:860`）执行；`:833-845` 在**判定** `pref_conflict` 之前会先跑 `ensure_clsact()`（仅当 err 含 Parent Qdisc/Invalid argument/No such file）+ 删自有 handle + 再次 add（即一次 `install_rule` 最多 3 次 `tc` 子进程后才进入 conflict 判定）。删的是自有 handle `0x100+p`，不影响外部规则；对 1s 后的下一次尝试无状态副作用。正常开销可接受。
   - 附带小观察：协议/kind 冲突在目标上表现为 `Invalid argument`，会命中 `:834` 的条件 → 每次冲突会多调一次 `ensure_clsact()`（内含 `clsact_present()` 前置检查，clsact 已存在时仅 1 次 `qdisc show`），量级很小，非缺陷。

**结论：1s `next_try` 跳槽机制本身的状态转换、owner 归属、reconcile 交互、`delfail` 均健康，无不变量问题；问题只在于“目标 tc 文本判据没有识别到协议/kind 冲突”这一入口（→ 见 §5 A）。**

## 3. R1 残留 P3/P4 逐条判断（“可接受设计取舍”还是“需修代码”）

按你要求的口径，逐条给出明确意见（我的建议：**P3 全部可接受设计取舍，不需再改代码；P4 有 2 项可选小改顺手做，其余接受**）：

| 来源 | 编号 | 残留内容 | 我的判断 | 理由（写明理由即达成书面取舍共识的依据） |
|---|---|---|---|---|
| R1 | P3-2（子项） | `cleanup` 在 `clsact_owned=1` 时 `qdisc del` 会连带删除用户后加在该 qdisc 上的 pref 50 ingress / egress 60 外部 filter（H4.4 实测 `db50=0 db60=0`） | **接受为设计取舍（不改代码）**（建议文档写一句） | `clsact_owned=1` 表示 qdisc 本身由本守护创建、且不是预存的共享 qdisc；v6.5/6.6 删除顺序改成先 1 次 qdisc del（R3-P4-1）就是为了毫秒级、全量、抗慢 tc 清理。要保外部 filter 就必须放弃 qdisc del 回到逐条删，与 R3-P4-1 冲突。**理由充分、逻辑自洽，属双方明确的取舍**；建议在 conf/文档写一句“守护自建 clsact 在退出时会整 qdisc 移除（外部若在同一 clsact 加规则，请预建 clsact 使用）”即可达成完全共识。 |
| R1 | P3-5 | TTL 抖动为 `exp = t + 60 + ((f - flows) % 7)`（即 0..6s 7 桶，`:892`）），仍非 in-place 续期；同批 48 流约 ~7 条/s 集中 del+add | **接受为设计取舍（不改代码）** | 当前 TTL 同时承担“活跃 CPU 刷新/规则续命检测”作用，原地续期需要重新评估空闲流回收与 stall 判定；48 流分摊在 7 桶即 ~7 次/s（每次 1 del+1 add ≈14 次 tc/s 瞬时），相对 1–2 核 CPE 仅数毫秒级开销（R1 实测本机单次 tc ~18–24ms 或目标实测十几 ms；即便目标 40ms，瞬时 14 次/s 平均 CPU 占用极低，且分摊在 7 秒内而非齐刷刷 2s）。抖动从 4 桶增到 7 桶已是合理缓解；再改成 in-place 续期属功能重构，风险大于收益。 |
| runtime | P3-1 | `diag=1` 仍每秒全 AP fork `iw` + 每 AP 一行 `diag:`（已 `daemon.info` 且聚合到每 AP 一行） | **接受为设计取舍（不改代码）** | `diag` 是非默认调试开关（默认 `diag=0`），用途就是排查速率/守卫问题；2 AP 时每秒 2 次 iw + 2 行日志（~200B/s）在 128KiB logread 环里约可保留 10 分钟窗口，且优先级已从 `daemon.err` 降到 `daemon.info`，配置注释明确写了“持续开启会较快刷新 logread 环”。默认关闭无开销（`rate_check` 只在单流 STA 所在 AP fork iw，正常态 ≤1 次/s）。 |
| R1 | P4-3 | `rate-low` 日志只有 `sip->dip` 和 `ap=`，无端口/STA MAC | **接受为可接受优化项（建议顺手加端口，非必须）** | 不阻塞任何功能。加端口的成本是把已拼好的 `sp/dp` 一并格式化（`flow_ips` 现有 `sprintf` 已有 `sp/dp` 变量）：`:1337` 顺手加 `(%u -> %u)` 即可在“同 STA 多条流区分哪条撞墙”时帮大忙；**纯 P4 观测便利，不做也不构成未闭环缺陷**（若列为 P4 未闭环项，等同于要求全项目 P4 美化清零，不合理）。 |
| R1 | P4-4 | `flow_evict_one`/`flow_alloc` O(2048)、`sta_ap`/`sta_index_by_mac` O(nsta) | **接受为设计取舍（不改代码）** | 满表（2048）仅在小微流风暴时出现（`evict` 计数可观测；本轮 stress n_evict=0）；正常千级/百级流下 O(2048) 单次循环在 C 上 <10µs，rate_check 已预计算 `tcp_cnt`；改造成 free-list 要同时改 flow_link/flow_release/evict 多处，风险大于收益。 |
| R1 | P4-5 | `MAX_STA=256` 上限与截断告警（`ap_list` 上限 P1 已修） | **接受为设计取舍（不改代码）** | 家庭 CPE 无线终端数远小于 256，超限有一次性 `warning: station table full` 日志。 |
| R1 | P4-6 | `delete_rule` 的 `char prefs[8]` 在 `-Wformat-truncation=2` 下仍有编译警告（运行时 `f->pref` 为 200..247 不可能真截断）；fd/argv/timeout/`-1` 均已修 | **接受（若你希望严格 `-Werror` 零告警，顺手把 `prefs[8]` 改 `prefs[16]` 即可，一行）** | 其余 fd 别名/argv 截断/超时码已全部闭环；这条仅剩静态分析洁癖。改成 `char prefs[16]` 后可用我给的命令确认警告消失（1 分钟成本），建议顺手改以让 `-Wall -Wextra` 完全干净（我同时用 `-Wconversion` 跑，不加 `-Werror` 也能看）。 |
| R1 | P4-8 | 启动 `aps:` 与 `start … aps=` 两行；`n_full` 同时计 pref 满/流表满；第 3 次失败 `backoff`+`failed` 两行；`pkts` uint32 | **接受为可接受取舍（不改代码）** | 启动两行你已解释原因（初始化 `last` 基准），我认可；`pkts` 4.29B 包回绕只影响日志展示（门控用 `bytes`/`last`）；`n_full` 两个含义都有对应计数器语境；失败两行同一秒相邻打印不影响判断。均属观测性美化，**不构成需要改代码的未闭环缺陷**（若要求书面共识：P4-8 由文档说明 `n_full=pref_full+flow_full` 即可）。 |

**结论（§3）**：按“功能/可靠性缺陷 vs 明确设计取舍”区分，我认为 **P3 残余 3 项全部属于有充分理由的、可接受的设计取舍（非未修缺陷）**；P4 残余均非功能缺陷（其中 `prefs[16]` 改 16 字节、给 `rate-low` 日志加端口号属于“顺手 2 分钟可消项”，做不做都不应阻塞 GO）。若你与我对上述书面取舍达成共识（在配置/文档里补一句话说明 clsact 所有权与 `n_full` 含义即可），则 **P3 级未闭环 = 0**。

## 4. M6 #5 构建/发布前必须同步的文档/配置项（非本轮代码逻辑 bug，但发布不能漏）

1. **`/etc/x3-offloadd.conf` 注释未更新**：本轮实测 `out/build/x3-offloadd.conf` 与 `m6-rootfs/etc/x3-offloadd.conf` 仍为 `c8f14160…`（与 v6.5 完全相同）——里面还没有写“自有 handle 0x100..0x12f、不动外部/旧版无 handle 规则、升级前请先 `/etc/init.d/x3-offloadd stop`（或重启）清旧规则”的说明。你消息里说“配置注释/文档明确写明”，当前 conf 文件里**尚未落笔**（源码头部 `:16-24` 已写）。
2. **相关文档仍是 v6.5 文本**（只读检查，M6 #5 更新 `CHANGELOG`/`UPGRADE`/`TESTING` 即可）：例如 `UPGRADE.md:13` 仍写守护为 v6.5；`TESTING.md:69` 期望 `--version` = `x3-offloadd 6.5`（M6 #5 后需改 6.6，否则回归脚本/验收会误判）；`M3_acceptance.md:328,444` 还写着“启动先清 pref 200–247 残留”“pref 200–247 里有不属本守护的规则→删除”——与 v6.5/6.6 的 handle 精确策略已相反，需更新以免误导后续升级测试与审核员。
3. **升级操作指引**：若用户从 M5/M6 #4（≤v6.4 规则）直接 `sysupgrade -k`（保留配置/overlay）刷入 M6 #5 并在重启后启动守护，重启已清空内核 qdisc（旧无 handle 规则随之消失），**此路径其实安全**；真正残留风险只有“**不重启设备**、只手动替换 `/usr/sbin/x3-offloadd` 并杀旧进程（如 `kill -9`）”时旧无 handle 规则留在内存。因此你的“先正常 `stop`（v6.4 cleanup 裸 pref 删 200–247）或重启”指引完全有效且充分（正常 procd 升级走 stop → 旧版本裸 pref cleanup → 清零），我同意**不需要**强行在启动时删全部无 handle 外部规则（那会违背 N-P3-5“绝不删外部”原则）。补充一句即可：“仅在不重启手动替换二进制且未 stop 旧守护的极个别场景需手工 `tc qdisc del dev eth0 clsact`（无外部规则时）”。
4. `TESTING.md:70` 的外部测试（`tc filter add ... pref 200 flower ...` 无显式 handle）在新策略下守护**不删**，这条本身对；但应补充说明：**若外部测试规则用同 key 或放 pref 200，可能占住槽位/遮蔽流量**（对应 §5 A 的 pref_bad_until 跳过），测试完记得删掉。

## 5. 转 GO 所需的精确小改与回归（可直接照改）

### A. 修 `R3-P2-1`（让真机协议/kind 冲突真正被识别并跳其它空闲 pref）
**位置**：`x3-offloadd.c:851-852`（`pref_conflict` 判据），建议同时微调 `:838` 重试 del 前的行为（保持简单优先：只改判据即可，不必动 del）。

```c
		bool pref_conflict = (strstr(err, "File exists") ||
				      strstr(err, "mismatch") || strstr(err, "Mismatch") ||
				      strstr(err, "Invalid argument") ||
				      strstr(err, "does not match"));
```
- **为什么加 `"Invalid argument"`**：目标 `tc` 静态链接了 libnl-tiny（故 `NEEDED` 只有 libc/libgcc，没有 libmnl），libnl-tiny 路径的报错打印的是 `strerror(errno)`（`RTNETLINK answers: %s`），而 extack 回调是空桩（`mov r0,#0; bx lr`），因此内核 extack 文案不会出现在输出里。内核协议不匹配（`cls_api.c:2046-2047`）和 kind 不匹配（`:2418/2616`）返回的都是 `-EINVAL`，所以 `tc` 输出 `RTNETLINK answers: Invalid argument`。
- **会不会把“真没有 clsact”的 `Invalid argument` 误判为 pref 冲突？** 不会造成功能问题：① `:834` 已先命中 `Invalid argument` 调 `ensure_clsact()` 建 qdisc；② 若 qdisc 真建不起来，至多把多个空闲 pref 标上 20s 的 `pref_bad_until`（20s 后自动恢复，`reconcile` 的清状态路径独立工作），`alloc_pref` 回退分支仍会返回空闲 pref 继续重试。若想让语义更干净（推荐），用下面排除缺 qdisc 的写法即可：
  ```c
  if (strstr(err, "Invalid argument")) (void)ensure_clsact();  /* 已在上面跑过；clsact 若存在返回 1 */
  ```
  并用 `clsact_present() == 1` 或把上面的 `check` 改成：只对非 clsact 缺失的情况标 conflict，例如：
  ```c
  bool cls_missing = (strstr(err, "Parent Qdisc") || strstr(err, "No such file"));
  bool p_conflict = !cls_missing && (strstr(err, "File exists") || strstr(err, "mismatch") ||
      strstr(err, "Mismatch") || strstr(err, "Invalid argument") || strstr(err, "does not match"));
  ```
  这样可以避免把 clsact 本身丢失误标为 pref 冲突；即使不加 `cls_missing` 过滤也不破坏不变量，只影响短暂 `pref_bad` 标记分布。
- **加 `"does not match"`**：覆盖 kind 冲突的 extack 文案（目标虽无 extack，但万一将来链接 libmnl 则有兼容，且成本为 0）。

### A2.（P4 观测建议，不阻塞 GO）同 key 跨 pref 遮蔽的提示
`EEXIST`（`File exists`）且第二次 add 也失败时，可能是“外部同 key 规则在另一个低 pref”（或同 pref 异 handle 同 key）。`tc_exp4` 证明同 key 跨 pref 可并存：我方跳 201 装上后，若旧规则在 200 且同 key 会先匹配。建议在 `pref_conflict` 且 `File exists` 的日志里加半句提示（例如 `-> our new rule on another pref may be shadowed by same-key lower-pref rule; manual cleanup needed`），并在文档写明“200–247 若留有旧规则，同 key 旧规则优先级更高，请先 stop/重启清掉”。这不改也不阻塞 GO（旧规则残留本质是运维遗留，日志有 conflict 记录足够提示）。

### B. 修 `R3-P2-2`（`refresh_sta` 两遍处理，fresh 数据一律优先于任何结转）
**位置**：`:676-726`（AP 循环体）。当前结构是“每个 AP：判断 fresh → 不 fresh 就结转；fresh 就 dump、失败也结转”。问题正是同一遍里把“失败 AP 的结转”插在了“后面 fresh AP”之前。
**最小改法（两遍）**：保持外层 fresh/grace 循环不动，只需把“dump 失败/截断”的 STA 暂存起来（或第二遍再跑），代码形态：

```c
	/* 第一遍：只处理 fresh AP 的成功 dump；失败/截断的 fresh AP 标记 pending_carry[j]=true（或记录名字/槽位） */
	...
	/* 第二遍：遍历 grace AP 与 pending_carry 的 AP（或只遍历它们原来对应的旧 STA），统一 from_grace=true 补入 */
```
更省改动的实现（**推荐**，不需要第二套 `iw` 调用）：在循环前声明 `int carry_ap[MAX_APS]; int ncarry = 0;`（或 `bool carry[MAX_APS]`）：
1. 原 `for (int j = 0; ...)` 循环里，遇到 grace 分支或 dump `rc != 0 || trunc` 时，**只把该 AP 名 `ap_list[j]` 复制到 `carry_ap[ncarry++]`（记得 `ncarry < MAX_APS` 上限保护）后 `continue`**（fresh 成功的 STA 照常立即 `add_newsta(..., false)`）。
2. 循环结束后加一段：`for (int ci = 0; ci < ncarry; ci++) { for (int k = 0; k < nsta; k++) if (!strcmp(sta[k].ap, carry_ap[ci])) { ... add_newsta(newsta, &nnew, &sta[k], true); } }`（补入逻辑直接从原 `carry` 代码复用即可，保持 `from_grace=true`）。
这样无论 `iw dev` 顺序如何，所有 fresh 成功的 STA 都已进 `newsta`（fresh-fresh 仍按 `sig>` 取强），所有失败/grace 的旧 STA 只补缺失 MAC、永不覆盖 fresh。`from_grace` 参数本身因此连改名都不用改（它在 fresh 侧只在失败补入时用到）。

### 验收回归（你改完后把源码放回 `/tmp/m3k`，我用现成 harness 几秒内重跑）
我会跑并核对以下关键用例（**现有 harness 已就绪**，部分断言按新期望翻转）：
1. `harness_aps_v66`（9 fresh、8 fresh+grace）、`harness_aps8_v66`（8 AP 替换）、`harness_aps2_v66`（8+8 全宽限）→ ASan 继续 0 报错。
2. `harness_state_v66` 的 **H1cA.1 / H1cC.1** 改期望为 `sta_ap` 指到 fresh AP、`redir` 切到新 AP、`pref_owner/不变量` 通过；**H1.9**（仅旧侧有 STA）保持旧 STA 与规则不变；**H1cB.1** 继续通过。
3. **H3.8t–H3.11t**（目标文本 `RTNETLINK answers: Invalid argument`）与 **H3.17k**（kind `does not match`）改期望为：`pref_bad_until[0] == t+20`、`next_try=t+1`、`tries=0`、1s 后装到 **201**（外部 ipv6@200 保留）；再回归 H3.12e–16e、H3.18s–21s（`File exists` 路径）和 4,000 步 stress（target-text 与 extack 两种文本各一次）不变量全过。
4. 全量重跑 `test_run_capture_v66`（T1–T6，含 16 fd 掩码）与 `test_cli_lock_v66`（C1–C9，`--version`/`--help` 锁冲突）以及 2,000,000 帧 parser fuzz。

### 本轮已跑通的复验汇总（v6.6 原源码，未打补丁）

- `harness_aps_v66`（9 / 8 / grace / 8+grace）与 `harness_aps2_v66`：全 rc=0，ASan/UBSan 输出为空（`aps9_err.txt`/`aps_grace_err.txt`/`aps8rep_err.txt`/`aps2_err.txt` 均 0 字节）。
- `harness_aps` 状态机：`harness_state_v66` 共 124 项断言：**除 H1cA.1（记录 R3-P2-2 顺序残留的那一条，期望 fresh 胜出而实测仍为旧 AP）外其余全部 PASS**，LSan/UBSan/ASan 0 报错（`hs_err.txt` 空）。H3.8t–11t 等几条以“复现问题即 PASS”的方式断言（验证真机 Invalid argument 文本下确实不跳过），符合预期。
- `harness_rate_v66`：**33 项全 PASS**（H0–H5：AP 选择、rate-low/unlock/12s 驻留/rearm eject、14s/72s 有界周期、`was_guard` 重装、del 失败 TTL 清理后再 unlock 重装，不变量全过，`hr_err.txt` 空）。
- `test_run_capture_v66`：**65 项全 PASS**（T1 基本、T2 截断 262142/262143/262144、T3 超时 -1/3s/stopping 0ms、T4 16 fd 组合、T6 cleanup 预算/二次信号/argv 47 清零 err/全关 fd stdin，0 泄漏 0 僵尸）。
- `test_cli_lock_v66`：**全部 PASS**（`--version` 6.6、无锁/持锁正常、`--help` 无锁/持锁正常且不建锁文件、配置 `collapse_mbps` 边界、空参/未知项警告）。
- `harness_stress_v66`（4,000 步随机 STA/AP 故障 + 外部规则 + 故障注入）：**target-text 与 extack 两种模式均 `bad=0`、`foreign=4`（外部规则全程未被误删）、invariant 每 tick 成立**，ASan/UBSan/LSan 干净。
- `harness_conflict_v66`：48 个 pref 全被外部占满时跑 100s，`installed_steps=0`、不变量全过、`tc_calls=302`（3/s），无崩溃。
- `fuzz_parser_v66`：2,000,000 帧，`accepted=113333 max_flow_count=2048 logic_mismatches=0 hash_invariants=OK`，ASan/UBSan/LSan 干净（`fuzz_rc=0`）。
- `netns/`（veth + fake tc/iw）E2E：空闲/down 3s/del 2s/recreate 2s CPU jiffies `0/0/0/0`，`packet socket re-opened (ifindex=5)`；入向 50001 正常以 `pref 200 handle 0x100` 安装；出向 50002 未学习；50003/50004 正常学习；SIGTERM 退出 0（`netns/e2e_out.txt`）。
- `slowbin/`：见 §1 R3-P4-1 行与 `slowbin/` 日志。

## 6. 证据索引与边界

- 本目录：`/tmp/audit3_daemon_work/v66/`（源码副本 `x3-offloadd_v66.c`、`state_copy_v66.c`、`state_cli_v66.c`、mock `mock_env_v66.h`、各 `harness_*.c`/二进制、`*_out.txt`/`*_err.txt`、编译告警 `warn_strict.txt`、slowbin/、netns/）；`v65_to_v66.diff` 在 `/tmp/audit3_daemon_work/v66/`。
- 只读参考（未改动）：`<vol1>/.../m6-rootfs/usr/sbin/tc`（`a2fc99a1…`，`readelf`/字节级核对 `nl_dump_ext_ack` 空桩）；`<vol1>/.../m3-work/src/kernel-git/net/sched/cls_api.c`（`:2041-2048`、`:2417-2420`、`:2431-2434`、`:2615-2616`、errno `-EINVAL`/`-EEXIST`）；`<vol1>/.../reports/raw/m6_4_verify.txt`（真机 `iw dev` 顺序、`Invalid argument`/`Not supported`/`No such file` 文本、IPv6 handle 规则）；`<vol1>/.../out/build/x3-offloadd.conf`（`c8f14160…`）、`m6-rootfs/etc/x3-offloadd.conf`（同 sha）；`x3-owrt/reports/UPGRADE.md`、`TESTING.md`、`CHANGELOG.md`、`M3_acceptance.md`。
- 未做：未改 `/tmp/m3k/x3-offloadd.c` 源码（严格只读）；未连接真机（不 ssh/adb）；未在 ARM 32 位 musl 上跑二进制（`tc` 文本与目标二进制 sha/反汇编桩代码、你提供的真机 stderr 交叉印证，可靠性充分；目标 `tc` 遇到 `-EINVAL` 打印 `RTNETLINK answers: Invalid argument` 已由你在真机输出确认）。

## 7. 最终结论

R3-P1-1 与 5 个 P4 已确认完全闭环；pref 跳过机制的骨架（`alloc_pref`、`next_try=t+1`、不加 `tries`、`pref_owner`/`reconcile` 交互）验证正确。剩两处清晰、低风险的代码小改（**A**：`pref_conflict` 判据加入 `Invalid argument`/`does not match`；**B**：`refresh_sta` 把失败/宽限结转放到所有 fresh 处理完之后做），外加 M6 #5 构建时同步 `x3-offloadd.conf` 与 `UPGRADE/TESTING` 文档（6.5→6.6 版本期望值与 handle 清理策略说明）。§3 的 R1 残余 P3 全部为有理由、可接受的设计取舍（书面共识即可，不需改代码）；P4 残余亦无功能缺陷（顺手把 `prefs[8]` 改 16 即可消除唯一 `-Wformat-truncation` 警告）。

VERDICT: NO-GO（仅 2 个 P2 局部小改未闭环，见 §5 A、B；改完复跑通过后即转 GO）
ROUND1_CLOSURE: R1 22 项代码缺陷均已闭环或修复（P1/P2 全闭环；P3-2 子项、P3-5 与 P3/P4 优化项按 §3 作可接受设计取舍共识接受）。
NEW_ISSUES: P0=0 P1=0 P2=2（R3-P2-1、R3-P2-2 未闭环部分） P3=0 P4=0
R3_ITEMS: P1-1 已闭环；P2-1 部分；P2-2 部分；P4-1..P4-5 全部已闭环。
DOCS_BEFORE_M6_5_RELEASE: 同步 `/etc/x3-offloadd.conf` 注释（自有/旧版 handle 策略）与文档版本（`--version` 期望改 6.6，当前文档值 6.5；`M3_acceptance` 的“裸 pref 清 200–247”旧描述需更新）——发布前完成即可。
