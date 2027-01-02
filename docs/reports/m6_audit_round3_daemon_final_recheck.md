# x3-offloadd v6.6 最后一轮定点复验（A / B 与 P4 顺手项）

- 状态: **COMPLETE** | 复审员: `audit3-daemon`（独立守护 C 复审） | 全程只读被审源码、未 ssh/adb
- 被审源码: `/tmp/m3k/x3-offloadd.c`（2,143 行 / 66,401 B / SHA-256 `621b4030179b83b7bbc90fc4943c1c8d6c0eacf1f2fa889c3520545310473b1c`）；与 `/tmp/m6plan/x3-offloadd.c.v66` 完全一致；`DAEMON_VERSION` = `"6.6"`（`:83`）。
- 本轮复验目录: `/tmp/audit3_daemon_work/v66f/`（所有 harness 均 include 本次最终源码生成的副本；对 `run_capture` 的测试也直接用未改名逻辑的原函数，只把函数名做符号隔离以便链接 mock，业务代码零改动）。

## VERDICT

**VERDICT: GO**

理由：
1. 你指定的 **A（目标 tc `Invalid argument` 协议/kind 冲突识别 + `qdisc_missing` 排除 + `pref_conf_streak` 极端节流）** 与 **B（`refresh_sta` 两遍处理、与 `iw dev` 顺序无关）** 均已按设计实现，并用翻转后的回归断言及新增边界断言全部实测通过；
2. R3 的 **P1（ap_miss/merged_miss）、两个 P2（N-P2-1 覆盖与 R3-P2-1 冲突跳过）、全部 P4（R3-P4-1..P4-5、R3 上一轮 P4-1..5 及 `prefs[16]`）全部闭环**；
3. **P0–P2 代码项未闭环数 = 0，P3 级代码项未闭环数 = 0（三项残余 P3 已达成双方书面取舍共识，见 §4），P4 均为已闭环或双方确认接受的非缺陷取舍/顺手观测项**；
4. 随 M6 #5 统一构建时必须落地的 **文档/配置注释同步任务**（`/etc/x3-offloadd.conf` 注释、`UPGRADE.md`/`TESTING.md`/`M3_acceptance.md` 版本与策略描述）你已明确列入统一构建清单（见 §5 核对清单），属构建/发布里程碑任务而非代码缺陷，不阻塞本代码级 `GO`（构建出 M6 #5 后建议核一遍该清单即可）。

计数：
- `UNRESOLVED_CODE_ITEMS: P0=0 P1=0 P2=0 P3=0 P4=0`（按“非书面共识项”口径）
- `R1_CONSENSUS_ACCEPTED_P3: 3`（`P3-2` 子项 owned=1 qdisc del、`P3-5`（TTL 抖动非原地续期）、`runtime P3-1` diag 调试开关；另 P4 观测项如启动两行 `aps`/`n_full` 含义均已口头书面确认接受）

## 1. A 项复验（R3-P2-1：目标 tc `Invalid argument` 识别 + streak）

代码（最终文件行号）：
- `qdisc_missing`：`:847` 初始化 `false`；`:850-851` 首次 add 错误含 `Parent Qdisc`/`No such file` 时置 `true`；`:853-856` 满足条件时调 `ensure_clsact()`，若返回 `0`（确认无 clsact 且重建失败）也置 `true`。
- `pref_conflict` 判据：`:874-877` = `File exists` || `mismatch` || `Mismatch` || `does not match` || (`Invalid argument` && `!qdisc_missing`)。
- streak：`:121` `static int pref_conf_streak;`；冲突分支 `:879-886`：`pref_bad_until[p] = t+20`、`pref_conf_streak++`、`next_try = t + (streak >= PREF_COUNT ? 10 : 1)`、`n_fail++`、记日志 `skip 20s and retry flow in %ds`（`1` 或 `10`）、返回 `-1`；安装成功 `:903` 清 `pref_conf_streak = 0`。

定点测试结果（`harness_state`，ASan/UBSan/LSan 下 **ALL PASS，0 stderr**）：
- **目标文本主场景（`RTNETLINK answers: Invalid argument`）**：
  - `H3.8t`：pref 200 被外部 ipv6 占 → add `Invalid argument` → 识别为 conflict：`pref_bad_until[0]=3021`、`next_try=3002`、`tries=0`、`pref_conf_streak=1`、`pref_owner[0]=0`、DB/外部 ipv6@200 完全保留、我方无残留规则；
  - `H3.9t`：1s 后 `alloc_pref` 跳过 200 → **装到 201（handle 0x101）**，`pref_owner[0]=0, pref_owner[1]=1`，`pref_conf_streak` 归 0，`tries=0`；
  - `H3.11t`：紧接着 reconcile 后，我方 201 与外部 ipv6 200 各自完好、不变量通过（外部规则绝不被删）。
- **kind 冲突文本**：`H3.17k`（`does not match existing one`）→ 同样走 conflict skip（`pref_bad[200]=3320, next=3301, tries=0`）——PASS。
- **extack 文本路径回归**：`H3.12e–H3.16e`（`Protocol mismatch`、`File exists` 同 key、过期后重探跳下一个空闲 pref、owner/DB/invariant）全部 PASS；同 key 跨 pref 低 pref 旧规则遮蔽属于已知遗留语义（文档已声明升级先 stop/重启），不阻塞 GO。
- **`qdisc_missing` 排除验证（确认不误伤无 qdisc 场景）**：
  - `QDISC-1`（clsact 缺失 + `qdisc add` 重建失败 + `ensure_clsact()` 返回 0，`offload_pass` 尝试 add 得到 `Parent Qdisc`）：`pref_bad_until` 全 0、`pref_conf_streak=0`、走普通 `tries=1`、`next_try=t+20` —— **没有把无 qdisc 误判成 pref 冲突**（PASS）；
  - `QDISC-2`（同类无 qdisc 故障复测）同样 `pref_bad=0, streak=0`（PASS）。
- **`pref_conf_streak` 全 48 槽外部占用场景（模拟 100 秒 + 稳态测量）**：
  - `STREAK-1`：48 个 pref 全放外部 ipv6（目标 `Invalid argument` 文本），`max_streak=51`，同时观测到 `next_try=t+1` 阶段（51 次）与切到 `t+10` 阶段（5 次及稳态后续），全程 `pref_owner/installed/DB` 不变量 0 违反 —— PASS；
  - `STREAK-2`：进入 10s 退避后的稳态 10s 窗口里，`tc` 调用总数仅 **4 次**（对照未加节流时约 300 次/10s），没有每秒 ~3 次 fork 轮询 —— PASS；
  - `STREAK-3/4`：腾出 pref 201（仅 201 空闲）后一次 `offload_pass` 立即装到 201，并把全局 `pref_conf_streak` 清为 0，不变量通过 —— PASS。
- **非阻塞小观察（P4 说明，不要求改）**：`pref_conf_streak` 是全局计数、只有 `install_rule` 成功才清零；若某次极端全占后长期再无任何流成功安装，streak 不会随时间衰减，之后偶发的一次冲突也会落 `t+10`（10s 再试）而不是 `t+1`。影响仅是极端拥塞背景下把下一次重试放宽到 10s，无不变量/安全问题；接受现状。

## 2. B 项复验（R3-P2-2：`refresh_sta` 两遍、与 `iw` 顺序无关）

代码（`:636-755`）：
- `carry_ap[MAX_APS][IFNAMSIZ]` + `ncarry`（`:636-637`）；
- 第一遍（`:680-707`）：缺失/grace AP 与 dump 失败/截断 AP 都仅 `memcpy` AP 名进 `carry_ap`（受 `ncarry < MAX_APS` 保护并写 `[IFNAMSIZ-1]=0` 保证 NUL 终止）后 `continue`，不调 `add_newsta`；fresh 成功 AP 照常解析入库（`iw` 调用次数完全不变）；
- 第二遍（`:748-753`）：遍历 `carry_ap` 对应旧 `sta[]`，统一 `add_newsta(..., true)`（fresh 已有同 MAC 直接 return，不覆盖），然后才 `memcpy(sta, newsta, ...)`。
- 边界核对：`ncarry` 最大为 `n_aps`（≤ `MAX_APS`），且有 `< MAX_APS` 双保险 → 无越界；所有补入都在循环内 `continue` 后进行，主流程无早退遗漏；`from_grace=true` 分支在补入时仅做同 MAC 去重与缺失 MAC 添加，不动已有 fresh 项（rx 继承逻辑 `:538` 只在新增/继承同 AP 时生效，不会改已有 `newsta[i]`）。

定点测试结果（全部 PASS）：
- **H1cA.1（ORDER A：失败 AP 排第一）**：`phy0`（旧 -40，本次 dump 失败）列 `iw dev` 第一，`phy1`（fresh -60）列第二 → 结果 `sta_ap=phy1-ap0 sig=-60 f.ap=phy1-ap0 redir=phy1-ap0`（fresh 胜出，规则重定向到新 AP）——PASS（上一版 FAIL 的残留已消除）。
- **H1cB.1（ORDER B：fresh 排第一）**：同样 fresh 胜出、redirect 切到新 AP —— PASS。
- **H1cC.1（按真机 `iw dev` 顺序 `phy1` 在前 `phy0` 在后）**：5G `phy1` 旧 STA(-40)、漫游到 2.4G `phy0`(-60)、`phy1` dump 失败 → 结果 `sta_ap=phy0-ap0 sig=-60 f.ap=phy0 redir=phy0-ap0` —— PASS（上一版指向 `phy1` 的残留已消除）。
- **H1.9 / H1.10（仅旧侧报告该 STA，dump 失败/截断）**：旧 STA 仍补入、规则保留（不删不掉线）—— PASS（补入语义未被“两遍”破坏）。
- **H1b（fresh-fresh 强信号去重 + grace 旧 AP 不压 fresh）**、H1.0–H1.11（空 `iw`、0 AP、grace 1–3 次保留、第 4 次宽限丢弃清理）全部 PASS，不变量通过。

## 3. P4 顺手项（`prefs[16]`）与编译告警

- 4 处 `prefs[8]` 全部改为 `prefs[16]`（`:832,939,1519,1799`）。
- 宿主实测：`gcc -std=gnu11 -O2 -static -Wall -Wextra -Werror` → **0 warning，rc=0**（`-Wformat-truncation` 已完全消除）；`gcc -std=gnu11 -O2 -static -Wall -Wextra -Wshadow -Wconversion -Wformat-truncation=2` → 仅 9 处既有的 `-Wsign-conversion`（`(int)->size_t` 等良性宽度转换，`warn_strict.txt`），无新告警。

## 4. R1 残余项书面取舍共识（双方确认记录）

你已明确回复认可我 §3 的判断，本节作为双方书面共识存档：
1. **`P3-2`（原 P3-2 的 owned=1 qdisc del 子项）——接受为设计取舍**：`clsact` 由本守护创建（`clsact` 仅当 `clsact_owned==1` 且非预建）时退出 `qdisc del` 一次清空自有 qdisc 及其下规则，换取毫秒级、不受慢 tc 影响的完整退出清理；外部若需在同机保留自定义 qdisc/filter，应预建 clsact（此时守护 `clsact_owned=0` 绝不动 qdisc，只按 handle 删自有）。**不改代码**；M6 #5 `conf` 注释补 clsact 所有权与退出清理说明即可。
2. **`P3-5`（TTL 抖动非原地续期，`exp = t + 60 + ((f-flows)%7)`）——接受为设计取舍**：0..6s 7 桶把同批 48 流 del+add 分摊到 7s（约 7 批/s），已消除齐刷刷集中风暴；原地续期涉及空闲流回收语义重构，风险收益比不支持此时改动。**不改代码**。
3. **`runtime P3-1`（`diag=1` 仍每 AP 每秒 fork iw + 每 AP 一行）——接受为设计取舍**：默认 `diag=0` 关闭零额外 iw（非单流已装态 0 次 iw），打开仅作短时排障，已聚合为每 AP 一行并降为 `daemon.info`、conf 已有 logread 刷新警告。**不改代码**。
4. P4 级观测/优化项（`P4-3` 日志端口、`P4-4` O(n) 扫描、`P4-5` MAX_STA=256、`P4-8` 启动 `aps` 两行与 `n_full` 混用/pkts uint32）：双方确认为非缺陷优化项/说明项，**不计未闭环缺陷**，当前状态即终态。启动 `aps:`/`start aps=` 两行解释（初始化 `last` 基准）已接受。

## 5. M6 #5 统一构建时的文档/conf 核对清单（发布里程碑任务，非代码缺陷）

你已承诺在 M6 #5 统一构建时一并处理（本报告记录清单，供构建后核对；当前被审配置 sha 仍为 `c8f14160…`、文档仍写 v6.5 属预期的“待 M6 #5 统一更新”状态）：
- [ ] `/etc/x3-offloadd.conf` 注释补入：① 只清理自有 `handle 0x100..0x12f`、不动外部/旧版（≤v6.4）无显式 handle 规则，升级前先 `/etc/init.d/x3-offloadd stop` 或重启（正常 procd/sysupgrade 升级路径本身会走 stop/重启清旧规则）；② `clsact` 所有权说明（仅自建 `clsact` 退出删除、退出清自有规则；`clsact_owned=1` 的 `qdisc del` 会移除该 qdisc 下规则）。补后更新 conf sha 与构建清单。
- [ ] `UPGRADE.md:13` → 守护 `v6.6`（含 handle/冲突跳过策略一句话）；`TESTING.md` 的版本与启动日志期望从 `x3-offloadd 6.5` 改为 **`x3-offloadd 6.6`**、`start v6.6`（不改会导致 M6 #5 验收误判）；`M3_acceptance.md:328,444` 的“启动先清 pref 200–247 / 非本守护规则→删除”旧描述改为“仅按自有 handle 0x100..0x12f 管理，冲突 pref 自动跳过”。
- [ ] 源码同步：`/tmp/m3k/x3-offloadd.c`（`621b4030…`）同步到 `x3-owrt/out/build/x3-offloadd.c` 并交叉编译出对应 v6.6 二进制（SHA256 构建清单同步更新）。

## 6. 本轮回归汇总（全部在 `/tmp/audit3_daemon_work/v66f/`，对被审最终源码，ASan+UBSan+LSan）

| 测试 | 结果 | 关键证据文件 |
|---|---|---|
| 编译（`-Wall -Wextra -Werror` / `-Wshadow -Wconversion -Wformat-truncation=2`） | rc=0；0 format-truncation | `warn_wall.txt`、`warn_strict.txt` |
| `harness_state`（H1、H1b、H1c A/B/C、H2、H2b、H3、H3-extra QDISC/STREAK、H4、H5、H6） | **ALL PASS (fails=0)**，ASan/UBSan/LSan stderr 空 | `hs_out.txt`、`hs_err.txt`（0 字节） |
| `test_run_capture`（T1–T6：基本/边界/超时/stopping/fd 16 组合/cleanup 预算/argv/全关 fd） | **ALL PASS (fails=0)**，0 fd 泄漏、0 僵尸 | `rc_out.txt`、`rc_err.txt`（0 字节） |
| `harness_rate`（H0–H5：AP 选择/rate-low/unlock/12s 驻留/14s 与 72s 周期/cooldown 到期/del 失败再 unlock） | **ALL PASS (fails=0)** | `hr_out.txt`、`hr_err.txt`（0 字节） |
| `test_cli_lock`（C1–C9：`--version` 6.6、`--help` 持锁、配置 0..48/10..179/ERANGE、空参/未知项） | **ALL PASS (fails=0)** | `cli_out.txt` |
| `harness_stress`（4,000 步随机故障+外部规则，target-text 与 extack 两模式） | 两模式均 **PASS**：`n_add=1123 n_del=665 n_fail=136 inst=14 flows=53 foreign=4`（外部规则全程保留），`bad=0`、每 tick 不变量成立、ASan/UBSan/LSan 干净 | `stress_t_out.txt`、`stress_e_out.txt`、`*_err.txt` |
| `harness_aps`（9 fresh、8+grace）、`harness_aps8`（8 AP 替换）、`harness_aps2`（8 fresh+8 grace） | 全部 rc=0、n_aps 正确、ASan/UBSan stderr 均 0 字节 | `aps*_out.txt`、`aps*_err.txt` |
| `fuzz_parser`（2,000,000 帧） | `accepted=113333 max_flow_count=2048 logic_mismatches=0 hash_invariants=OK`，rc=0，0 ASan/UBSan 报告 | `fuzz_out.txt`、`fuzz_err.txt`（0 字节） |
| `netns/` E2E（真 veth + fake tc/iw） | idle/down/del/recreate CPU jiffies 均 `0`；`packet socket re-opened`；入向 flow1-4 装 `pref 200 handle 0x100`，出向 flow2 不学；SIGTERM 退出 0 | `netns/e2e_out.txt` |
| `slowbin/` cleanup（慢 250ms / 挂起 tc） | owned=1：**252ms**（1 次 qdisc del 全清）；owned=0 / 挂起：**3002/3003ms** 在 3s 预算内退出 | `slowbin/` |

### 边界声明（同前轮）
未运行 ARM 32 位 musl 二进制（本机无交叉运行环境，不连接真机）；代码逻辑基于未改业务逻辑的源码副本测试，`tc` 的 `Invalid argument`/`No such file` 文本由你对目标真机的只读实测 + 我对目标 tc 二进制的静态核对双重印证；`/etc/x3-offloadd.conf` 与文档的同步为 M6 #5 构建里程碑项。

VERDICT: GO
CLOSURE_R3: R3-P1-1 闭环；R3-P2-1 闭环（A 已验证）；R3-P2-2 闭环（B 已验证）；R3-P4-1..P4-5 全部闭环。
CLOSURE_PREVIOUS_V66_ROUND: A（`Invalid argument`/kind 冲突识别 + `qdisc_missing` 排除 + streak 节流）闭环；B（两遍 `refresh_sta` 与顺序无关）闭环；P4 `prefs[16]` 闭环。
R1_WRITTEN_CONSENSUS: P3-2（owned=1 qdisc del）、P3-5（TTL 0..6s 抖动）、runtime P3-1（diag 调试开关）双方书面认可为设计取舍；P4 观测优化项接受现状。
UNRESOLVED_CODE: P0=0 P1=0 P2=0 P3=0 P4=0
