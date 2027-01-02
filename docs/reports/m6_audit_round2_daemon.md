# M6 `x3-offloadd` v6.4 独立守护进程 C 复审（Round-2）

状态: COMPLETE | 复审员: audit3-daemon（独立守护 C 复审 Round-2） | **VERDICT: GO-with-fixes** | **NEW_ISSUES: P0=0 P1=0 P2=2 P3=5 P4=6（13 条；其中 4 条为 Round-1 项残留/修复回归）** | **ROUND1_CLOSURE: 已闭环 11 / 部分闭环 10 / 未闭环 1（仅 P4-4 优化）**

> 快速结论：v6.4 已将 Round-1 的 P1-1 与 P2 主项闭环或仅剩外部占用 200–247 的边界残留；2M 帧 fuzz + 4,000 步随机状态 + netns 真内核 E2E + run_capture/CLI 实测均通过，无 P0/P1/内存安全问题。新引入 2 个 P2 条件缺陷（grace 旧强信号覆盖 fresh 数据 → 指向缺失 AP ~30s；roam del 失败每帧重试 → 每包一次 tc fork/wait 风暴）与 5 个 P3（reconcile 误清/退避、unlock 守卫一次性/7–8s 循环、`--version` 锁冲突、关机 48×3s 预算、无 handle 残留），见第 5 节；修复顺序见第 9 节。

## 0. 本次复审基线（已核验）

- 被审源码：`/tmp/m3k/x3-offloadd.c`（1,899 行，56,903 B），实测 SHA-256 `d965bbe469e448de9c628926a8990c430b3060d01871c17d0d3bb979a99fccd9`；与 `<workspace>/x3-owrt/out/build/x3-offloadd.c` 实测哈希一致。
- 对照二进制（只读引用）：`/tmp/m3k/x3-offloadd.strip.v64`（99,312 B），SHA-256 `15df2f81938933cc0d2585b5ad1c525b1b2fd99359f79e0ab261e4dca189865b`（与任务书一致；本轮不反汇编、仅以源码与行为为准）。
- Round-1 基线：M5 v6.3 源码 sha `a6b4c89d…`，daemon 报告 `/tmp/m5audit_r1/daemon_report.md`（22 项：P0=0 P1=1 P2=5 P3=7 P4=9），runtime 报告 `/tmp/m5audit_r1/runtime_report.md`（P2=1 P3=4 P4=3）。
- 边界：**未修改任何被审文件**（`/tmp/m3k/`、`<vol1>/…` 只读）；未 ssh/adb 真机；所有副本、mock、harness、编译产物均在 `/tmp/audit3_daemon_work/`，仅把报告写入 `/tmp/m6audit_r2/daemon.md`。
- 环境：宿主 gcc 12.2.0（x86_64）+ `-fsanitize=address,undefined`/LSan 可用；无 ARM 交叉编译器与 qemu-arm（无法复现目标二进制构建/运行，仅按 32 位目标语义做源码级核对，凡 32/64 位差异均标注）。musl 1.2.6 源码取自 `x3-owrt/openwrt/dl/musl-1.2.6.tar.gz`（解包到工作目录只读分析）。

## 1. 复审方法

1. 全源码逐行审读（1,899 行）+ 与 Round-1 逐条对照；
2. 宿主 gcc 严格告警编译（`-Wall -Wextra -Wshadow -Wconversion -Wformat-truncation=2`，`-O2` 与 `-Os`）；
3. 对 v6.4 新代码逐路径推演 + 定向 harness：
   - `test_run_capture.c`（真实 fork/exec/poll/kill/waitpid + fake 慢/大输出/关闭 fd 矩阵，ASan/UBSan/LSan）；
   - `fuzz_parser_v64.c`（2,000,000 帧精确尺寸 ASan+UBSan + 独立严格参考解析器 + 哈希/计数不变量）；
   - `harness_state_v64.c`（mock tc/iw + 内核 filter DB 模型：STA/AP 宽限与去重、roam delfail、reconcile、pref_owner 不变量随机压测、rate-low/unlock 状态机、cleanup/sweep/ipv6 参数）；
   - `test_cli_lock.c`（真实 `main` 参数/配置/锁/`--version` 行为）。
4. 所有发现均给出源码行号；每条结论区分“已实测/代码推演”。

（以下各节随查随写）

## 2. 进度日志（边查边写）

### 2.1 编译告警与基线核对（已完成）

- 宿主 `gcc -std=gnu11 -O2 -static -Wall -Wextra -Wshadow -Wconversion -Wformat-truncation=2` 与 `-Os ...` 均编译通过（仅告警，无 error）。告警清单：
  - `-Wsign-conversion` 良性整数转换 8 处（`build_aps` 的 `e-p`、`refresh_sta` 的 `merged_n`/`nnew`、`offload_pass` 的 `nsta`、`rate_check` 的 `sizeof-dn`、`unlock_check` 的 `dt`、`open_packet_socket` 的 `if_nametoindex`）——与 Round-1 同类的良性项，不构成缺陷；
  - `-Wformat-truncation=2` 仅 `delete_rule` 的 `char prefs[8]`（`x3-offloadd.c:779-780`，`f->pref` 为无界 int）报 “between 2 and 12 bytes into region of size 8”；运行时 `f->pref` 实际被 `PREF_FIRST..PREF_LAST (200..247)` 约束，不会真截断，但属 Round-1 P4-6 未清理干净的残留（`install_rule`/`reconcile`/`sweep_prefs` 的 `prefs[8]` 因常量范围可被 GCC 证明未告警）。
  - 无新增 `-Wshadow`、无未初始化/越界/格式串告警。
- 目标 ARM 交叉编译器在本机不可用（`staging_dir/toolchain-…` 只有 stamp/lib，无 `arm-openwrt-linux-muslgnueabi-gcc`；无 qemu-arm），故无法复现目标构建/运行；32 位相关结论仅做源码级核对并标注。musl 1.2.6 源码已从 `x3-owrt/openwrt/dl/musl-1.2.6.tar.gz` 解包核对。

### 2.2 `run_capture` 白盒实测（`test_run_capture.c`，ASan+UBSan，全部真实 fork/exec）

产物：`/tmp/audit3_daemon_work/test_run_capture.c`、`test_run_capture`、输出 `rc_out.txt` / `rc_err.txt`。测试把 `run_capture` 定义重命名为 `real_run_capture_impl` 后直接调用（`state_copy_v64.c` 仅此一处重命名；不改原文件）。

**通过的项（证实 v6.4 修复有效）**：
- 基本 stdout/stderr 捕获、退出码传递（7）、被信号杀（143）、exec 失败（127）正确；
- 截断边界实测（python 精确写 N 字节）：N=262142/262143 → `trunc=0`；N=262144/262145/300000 → `len=262143, trunc=1`，且**子进程正常 exit 0（没有 SIGPIPE/141）**——截断后继续 drain 到 EOF 的实现有效；
- `out==NULL` 时 300KB stdout/stderr 均被完整 drain、rc=0、无阻塞；
- 超时：sleep 30 → **rc=137（128+SIGKILL），耗时 3005ms**，`waitpid` 已回收，`waitpid(-1,WNOHANG)==-1 ECHILD` 无僵尸；子进程先写 `PART` 再挂起 → 返回部分数据 len=4 + rc=137，~3s；忽略 SIGTERM 的子进程被 SIGKILL 杀死，~3s；
- `stopping=1` 且 poll 被 SIGALRM EINTR 打断 → 1005ms 内 kill 子进程并返回 rc=137；`stopping` 未置位时 EINTR 正确 `continue`（610ms 等子进程自然退出，rc=0）；
- 子进程提前关闭被捕获流后继续存活 → 读 EOF 后 waitpid 至其退出（~300ms）；
- 全程 fd 数不变（start 2 → end 2）、无残留子进程；T2/T3 后 `child_gone()` 均为真。
- 结论：**未发现僵尸、fd 泄漏、管道死锁或 SIGPIPE 问题**；超时、`stopping`、drain 设计在 procd 正常 fd 环境下工作正确。

**发现 1（新，P4）：`run_capture` 子进程 fd 重定向在“父进程 0/1/2 中有两个被关闭”时仍会把管道写端冲掉 → 输出静默丢失且 rc=0**
- 位置：`x3-offloadd.c:273-286`（子进程 `dup2(dn,0); dup2(dn, target==1?2:1); dup2(pfd[1], target); if (pfd[0]>2) close; if (pfd[1]>2 && pfd[1]!=target) close;`）。
- 机制：`pipe(pfd)` 取最低空闲 fd，可能得到 `pfd[0]`/`pfd[1]` ∈ {0,1,2}；随后 `dup2(dn, target==1 ? 2 : 1)` 先改写“另一条流”的 fd，若该 fd 恰是 `pfd[1]`（写端），写端就被替换成 `/dev/null`；再 `dup2(pfd[1], target)` 时 `pfd[1]` 已是 `/dev/null` → 子进程被捕获的流写向 `/dev/null`，父进程读到立即 EOF、`out=""`、`rc=0`。
- 实测（T4 8 种关闭掩码 × 2 捕获目标，`rc_out.txt`）：**4 个组合失败**：
  - mask `0x3`（关闭 fd0+fd1）、target=stderr（run_tc 模式）→ `rc=0 len=0 out=''`（应 `ERR`）；
  - mask `0x5`（关闭 fd0+fd2）、target=stdout（run_tc_out/run_iw_out 模式）→ `rc=0 len=0`（应 `OUT`）；
  - mask `0x6`（关闭 fd1+fd2）、target=stdout → `rc=0 len=0`；
  - mask `0x7`（0/1/2 全关）、target=stderr → `rc=0 len=0`。
  - 单一 fd 关闭（`0x1`/`0x2`/`0x4`）本次已正常（Round-1 报告的“仅关闭 fd2”场景已由 `if (pfd[0] > 2) close` 修掉）；但只要 0/1/2 中同时缺两个，就不一定。
- 影响：仅在启动环境关闭了 ≥2 个标准 fd 时触发（procd 下 0/1/2 均打开，运行期实测 `0->/dev/null,1->pipe,2->pipe`，**不影响默认部署**；手工 `… 2>&- 1>&- &` 之类启动才中）。后果是 `run_tc_out`/`run_iw_out` 静默拿到空输出且 rc=0：`reconcile` 会把全部已装流标成 vanished 并触发重装抖动（`File exists`→del→add 可自愈但多一次 del/add）；`clsact_present` 误判缺失导致 `ensure_clsact` 总失败（`qdisc add` 报 File exists），每 60s 重标+重装；`refresh_sta`/`rate_check` 空输出只是保守跳过（`refresh_sta` 保留旧表；`rate_check` 不更新守卫）。
- 修复：子进程先把 `pfd[1]` `fcntl(F_DUPFD_CLOEXEC, 3)` 到高位 fd（或先 `dup2` 到 target 再处理其它流，且用 `pipe2(pfd, O_CLOEXEC)`），再重定向 0/1/2；或对 `pfd[0]/pfd[1] <= 2` 统一搬家后再 `dup2`。

**发现 2（新，P4，文档/契约偏差）：超时返回 137 而非注释声称的 -1**
- 位置：`x3-offloadd.c:250-251` 注释 “or -1 on spawn/timeout/wait failure”；实际 `276-369`：超时路径 `kill(pid,SIGKILL)` 后 `waitpid` 成功，`368-369` 走 `WIFSIGNALED` → `return 128+WTERMSIG = 137`。
- 实测 T3a/T3b/T3c 均为 `rc=137`。当前所有调用方（`refresh_sta`/`rate_check`/`reconcile`/`sweep_prefs`/`install_rule`/`delete_rule`/`setup`）都以 `rc != 0` 判定失败，**无功能影响**；但若有新调用方按注释写 `rc == -1` 判断超时会漏判。建议改注释或超时分支显式返回 -1。

**发现 3（设计核对，P4 提示）：`run_capture` 不检查 `POLLNVAL`，且 `p.revents` 仅看 `(POLLIN|POLLHUP|POLLERR)`**
- 位置：`x3-offloadd.c:315`。若 pfd[0] 意外失效（正常路径不会：父进程只在此函数内持有效 pipe 读端），poll 会立即返回 `POLLNVAL`，三个位都不含 → 循环空转到 3s deadline 再 kill 子进程。当前单线程同步调用、无外部 close pfd[0] 的路径，属理论边界，不单列问题；可与 fd 重定向一起顺手加 `if (p.revents & POLLNVAL) break;`。

**发现 4（超时对 `stopping` 的语义核对）**：`run_capture` 内唯一检查 `stopping` 的地方是 `EINTR` 分支（`:306-310`）。若 `SIGTERM` 在进入 `run_capture` **之前**已送达（`stopping` 已为 1，例如 tick 中收到 SIGTERM 后继续跑 cleanup），后续 poll 不会因旧信号 EINTR，只能等 3s 超时；`run_capture` 本身没有“进入时若 stopping 则直接失败/打断”的检查。这与 cleanup 串行 48×3s 的最坏情况叠加（详见后文 shutdown 项）。


### 2.3 状态机 harness（`harness_state_v64.c`，ASan+UBSan+LSan，mock tc/iw + 内核 filter DB 模型）

产物：`/tmp/audit3_daemon_work/harness_state_v64.c`、`harness_state_v64`、`hs_out.txt`（**ALL PASS**，fails=0）、`hs_err.txt` 空（无 ASan/UBSan/LSan 报告）。
mock 设计：`state_copy_v64.c` 仅把 `run_capture` 定义改名为 `real_run_capture_impl` 并保留原型；harness 自己实现 `run_capture()` 作为 argv 级假 `tc`/`iw`/`insmod`（真实 `run_tc`/`run_tc_out`/`run_iw_out` 包装函数照常执行），内部维护 `kdb`（proto/pref/handle/key/redirect），模拟内核语义：同 pref 不同 key 可多 handle、同 key `File exists`、跨 protocol `Protocol mismatch`、无 clsact 时 add 报 `Parent Qdisc doesn't exists`、del 无匹配报 `No such file`、无 clsact 时 del 报 `Invalid argument`、`filter show` 生成真实两行 header、`qdisc add` 已有 clsact 报 `File exists`、`qdisc del` 清空 qdisc+全部 filter；另外 `ipv6` sysfs 路径在测试副本中替换为工作目录文件以便测 `refresh_ipv6_param`。

关键结果（行号见 `hs_out.txt`）：
- **H1**：`iw dev` 空（H1.2）、`iw dev` 非空但 0 个 AP（H1.3）→ 保留 `n_aps/nsta/rules`；缺 1 个 AP 连续 3 次刷新（H1.4-H1.6）→ 宽限保留 STA+规则；第 4 次（H1.7）→ AP 丢弃，`nsta` 减 1、M1 规则被 `delete_rule` 删除（DB 200 清空）、`pref_owner[200]=0`、`flow_release` 后 `flows[m1].used=0`、`flow_count` 一致；单 AP `station dump` 失败/截断（H1.9/H1.10）→ 保留该 AP 旧 STA 与规则，恢复后正常（H1.11）。
- **H1b**：两 AP 同报同一 MAC 时 fresh 去重取强信号（-40 phy1 胜 -60 phy0），规则 redirect phy1（H1b.1/2）；重复 MAC 下 `rate-low` 守卫仍能触发（8s 内触发，H1b.3——Round-1 P2-2 的 `low_since` 清零 bug 已闭环）；**但** 旧 AP 从 `iw dev` 消失后 grace 携带的旧 STA（sig -40）压过 fresh 新 AP 的数据（sig -60）→ `sta_ap=phy0`（已不在 `iw dev`）、已装规则仍 redirect phy0（H1b.6/H1b.7）→ **N-P2-1**；grace 3 次后丢弃、roam 回 phy1 并重装（H1b.10/11）。
- **H2**：roam 时 `del` 失败 → 保留旧 `f.ap=phy0`、`installed=1`、`delfail=1`、`exp=t+2`、owner/DB 仍一致（H2.1/H2.2，`pref_owner` 不变量通过）；t+2 TTL 重试成功清 owner/DB（H2.3）；t+3 `offload_pass` 以旧 `f.ap=phy0` 重装（H2.4，**N-P4-6**；真实内核下下一帧即会触发 `handle_frame` 再修正）；t+10 刷新后修正到 phy1（H2.6）。
- **H2b**：STA 表已迁到 phy1、规则仍装且 `del` 持续失败（fast rc=2 "Device or resource busy"）时，**200 帧触发 200 次 `tc filter del`**（H2b.1：`tc_del_calls=200 installed=1 delfail=1 f.ap=phy0`）→ **N-P2-2**。
- **H3**：false-missing（listing 省略已装 pref 200，rc=0/trunc=0）→ 流被标 uninstalled、owner 清 0、DB rule 残留（H3.1）；下一 tick 重装遇 `File exists` → ensure_clsact + 协议 scoped del + add 成功、DB 恰好 1 条（H3.2 自愈）；stray pref 230 被 reconcile 裸 pref 删除（H3.3）；**同 pref 外部 ip 规则**（201）reconcile 无动作（H3.4），TTL `del protocol ip pref 201` 把外部规则一并删掉（H3.5，**P2-5 残留**）；协议不匹配（pref 200 被外部 ipv6 占）→ 只清本流、保留外部 ipv6（H3.7）；重装失败（Protocol mismatch，`tries=1 next_try=t+20`）、下次 reconcile 把外部 ipv6 当 stray 删（H3.9）、但流仍要等 `next_try` 才装回（H3.10）；listing rc!=0 ×3 与 trunc → 状态不变（H3.11/12）；clsact 丢失且重建失败 → 全部 installed 清掉、owner 清 0、`delfail/exp` 清 0（H3.14）；恢复后 `offload_pass` 触发 `ensure_clsact` 重建（`owned=1`）并装回（H3.15）；**`tc qdisc show` 失败 + `qdisc add` 返回 File exists → reconcile 误判 clsact 丢失并清空全部 installed/pref_owner**（H3.17）→ **N-P3-1**，下一 tick 经 EEXIST→del→add 自愈（H3.18）。
- **H4**：`sweep_prefs` 只删 listing 中出现的 200–247 pref：3 条本守护规则 + 范围内外部 205 被删，范围外 pref50 ingress、egress60 保留（H4.1/4.2：5 次 tc 调用）；`cleanup` 在 owned=0 且有 pref50/egress60 时保留 clsact/外部规则（H4.3/4.4）；**owned=1 时 `qdisc del` 连带删掉用户 pref50 ingress + egress60**（H4.5/H4.8b，P3-2 残留）；**owned=0 且 clsact 是预存空 qdisc 时仍被 `clsact_empty()` 分支删除**（H4.6/H4.9，**N-P4-3**）；48 条规则 cleanup：owned=1 为 **51 次 tc 调用**（1 show+48 del+1 qdisc show+1 qdisc del），owned=0 且末尾为空为 **53 次**（多 2 次 clsact_empty filter show），均远低于旧 96+ 且无重复 del（H4.8/4.9）；listing 失败 fallback 为 1 show + 48 del（H4.9）。
- **H5**：`refresh_ipv6_param`：`0` → 仅删 v6 已装规则、v4 保留、owner 清 0、`ipv6_enabled=0`、新 v6 帧不再学习（H5.1/5.2）；10s 内不重读（H5.3）、+10s 后读到 `1` 恢复（H5.4）；旧 v6 流（12s 前活跃）与新流一起装回（H5.5：3 条规则）；sysfs 缺失保持现值（H5.6）。
- **H6**：`setup`：insmod 3 次（mock）+ `qdisc add` 失败（Operation not supported）→ 仅 3 次 tc（add/show/filter show），无 48 次 del；之后 reconcile 重建成功 `owned=1`（H6.1/6.2）；`qdisc add` 成功时 setup 共 3 insmod + 3 tc（H6.3）；预存 clsact + 残留 201/207 时 setup 只删存在的 2 个 pref（H6.4）。

### 2.4 rate-low / unlock 状态机 harness（`harness_rate_v64.c`，ASan/UBSan/LSan）

产物：`harness_rate_v64.c`、`harness_rate_v64`、`hr_out.txt`（**ALL PASS**）。
- **H0**：仅 phy1 有单流已装 STA 时 `rate_check` 只 dump phy1（`phy0=0 phy1=1 iw_calls=1`，H0.2）；同 STA 有 2 条已装 TCP 流时 `need=false`、0 次 iw（H0.4）；`diag=1` 时两 AP 都 dump（H0.5）。
- **H1**：t=1002 采样 320 Mbps 设 `rate_peak=320`（H1.1）；t=1003–1005 连续低速（`low_since=1003`）未触发（H1.2）；t=1006（`t-low_since=3`）触发 `rate-low`：规则删除、`pref_owner=0`、DB 清空、`no_offload_until=1066`、`rate_peak=0/low=0`（H1.3）；CPU 恢复 200Mbps：t=1007 `kb_ok=1` 仍冷却（H1.4）；t=1008 `kb_ok=2` → unlock 且**同 tick 的 `offload_pass` 立刻重装**（pref 200、DB 1、owner 1、`no_offload_until=0`、`rate_peak=0`，H1.5）；重装后速率维持 8 Mbps 连续 5s：`rate_peak` 只到 136（首样本跨 3s 冷却空档），**<280 永不触发，规则保持 installed**（H1.6，**N-P3-2**）。
- **H2**：模拟“卸载导致坍缩 + CPU 恢复”模式（已装时首个样本 320 后跌到 8Mbps；未装时 CPU 300Mbps 并喂 25685 帧/s）：t=2006 首次 eject；t=2008 unlock 重装；之后 **t=2013、2020、2027、2034 反复 eject，t=2015/2022/2029 重装**，35s 内 5 eject / 4 reinstall，**重装间隔稳定 7s**（H2.1/2.2）→ 非每秒反复，但形成 ~7s 周期（**N-P3-2**）。
- **H3**：`collapse_mbps=250`、CPU 恢复 300Mbps、已装速率 200Mbps（<250 为“低速”，>180 可解锁）：eject→unlock→reinstall 每 ~8s 重复（job 中 t=3006/3014/3022/3030 eject，3008/3016/3024 reinstall；H3.1）→ 配置 `collapse_mbps>180` 时 180..collapse_mbps 区间流会周期性装卸（**N-P3-2**）。
- **H4**：冷却期无 CPU 流量：`no_offload_until=4066` 前不重装（H4.2）；到期但 `last` 已超 20s `active` 窗口不装（H4.3）；下一 CPU 帧刷新 `last` 后装回（H4.4）→ 冷却解除流程合理。
- **H5**：`rate-low` 触发时 `del` 失败：仍 installed、`delfail=1`、`exp=t+2`、owner/DB 保留、冷却已设、`rate_peak=0`（H5.1）；t+2 TTL 重试成功 → uninstalled/owner 0/DB 空，冷却仍到 5066（H5.2）；不变量全程通过。

### 2.5 CLI / 配置 / 单实例 / `--version` harness（`test_cli_lock.c`，真实 main() 子进程）

产物：`state_cli.c`（测试副本仅替换 lock/conf/sysfs 路径）、`test_cli_lock.c`、`cli_out.txt`（**ALL PASS**，除 C2 作为预期 BUG 记录）。
- C1：无锁 `--version` → `rc=0`，stdout `x3-offloadd 6.4`，无 insmod/tc/iw 调用；C8：`5 --version` 同样正常。
- **C2（BUG）**：另一实例持有 `/var/run/x3-offloadd.lock` 时 `--version` → **`rc=1`，stdout 为空**（只有 syslog 一行“another instance holds lock”）。原因：`flock` 在 `main` 的 `:1687-1691`，参数/`--version` 解析在 `:1731-1747`。**N-P3-3**。C9：`--version` 也会 `O_CREAT` 锁文件（无害）。
- C3：锁被占用时无参数启动 → `rc=1`、`tc=0 iw=0 insmod=0`（在 setup 前退出），单实例守卫工作。
- C4–C6：配置解析全部符合预期：`min_tcp=0/min_udp=0/single=0/diag=1/collapse_mbps=250/collapse_secs=7/cooldown_secs=90` 生效；超界/ERANGE/负数/`single=2`/`diag=9`/`collapse_mbps=280`/`collapse_secs=0`/`cooldown_secs=5` 等全部忽略并保持默认；边界 48/48/279/30/3600 生效。
- C7：`--single`→single=1,min_tcp=1；位置参数 `0`→0、`48`→48、`49`→忽略、`abc`→忽略、`99999999999999999999`（ERANGE）→保持 1（**不再出现 Round-1 的 64 位截断成 -1→clamp 1 的“意外单流卸载”**）；`--diag 5` → diag=1,min_tcp=5；**空字符串位置参数 `""` 被 `strtol("")=0, end==arg, *end==0` 接受为 `min_tcp=0`**（N-P4-4）。

### 2.6 解析 fuzz 与随机状态压测（ASan+UBSan+LSan）

- `fuzz_parser_v64.c`（沿用 Round-1 参考解析器，仅把 include 指向 v6.4 副本）：**2,000,000 帧**，`accepted=113333, max_flow_count=2048, logic_mismatches=0, hash_invariants=OK`，无 ASan/UBSan/LSan 报告（`fuzz_out.txt`、`fuzz_err.txt` 空，耗时 ~34.6s）。覆盖随机、IPv4 IHL/frag/tot 畸形、IPv6 扩展头与尾部填充、VLAN、随机截断、满表驱逐与 4000 新五元组冲击；每次 `handle_frame` 与严格参考解析器（严格以 `14+tot` 为界）比对，并校验哈希链/`flow_count`/桶号。**结论：v6.4 `handle_frame`/`ipv6_l4_offset` 仍无 OOB/UB/误学**（P4-7 闭环的硬件无关证据）。
- `harness_stress_v64.c`：4,000 步随机状态压测（~4000s 模拟；57,248 帧；`n_add=921 n_del=596 n_fail=132`），每步随机 2-AP/4-STA 出现/漫游/信号、dump 失败、随机 add/del 失败（含 ENOENT/EBUSY/ENOSPC 注入）、随机外部 qdisc 丢失 + reconcile、IPv6 参数 0/1 切换、随机速率采样与 TTL；**每 tick 严格断言**：`pref_owner[p]` ↔ 唯一 `used&&installed&&pref==p` 的流索引、每个 installed 流 `pref_owner==i+1`、`flow_count==used`、哈希链完整、DB 中每个 installed 流恰有 1 条匹配 protocol/key/redirect 的 filter、DB 内无 stray filter（范围内）。结果 `bad=0`，ASan/UBSan/LSan 无报告（`hs_stress_out.txt`）。**结论：`pref_owner`/`installed`/`pref`/DB 在全部现有修改路径下同步一致。**

### 2.7 隔离 netns 真内核 E2E（P1-1 / `PACKET_OUTGOING` 闭环验证）

环境：`unshare -Urn` + `veth` 对（`eth0`↔`veth1`）；被测为 `/tmp/audit3_daemon_work/netns/e2e_daemon`（源码副本仅把 `TC_PATH`/`IW_PATH`/lock/conf/sysfs 指向工作目录的假脚本/文件、把 `logmsg` 改为 `fprintf(stderr)` 以便留证，其余逻辑与 v6.4 相同）；`fake_tc` 记录所有 tc 调用并模拟成功；`fake_iw` 输出 1 个 AP 与 2 个 STA；`inject.py` 从对端注入 200×1460B IPv4/TCP 帧（入向）。证据：`netns/e2e_out.txt`。
- 空闲 2s：`IDLE_2S_CPU_JIFFIES=0`。
- 入向流 50001：`tc filter add ... pref 200 ... dst_port 50001 action mirred egress redirect dev phy0-ap0`（学到并安装）。
- **出向帧（从 `eth0` 用 raw socket 发往 STA2，200 帧）**：`tc.log` 中 50002 的 add 次数 **0** → `PACKET_OUTGOING` 已被 `recvfrom` 过滤（P3-6 闭环；不再把本机发出帧当入向流学习）。
- **`ip link set eth0 down` 持续 3s**：`LINK_DOWN_3S_CPU_JIFFIES=0`（对比 Round-1 实测 99.8% 单核）→ `POLLERR` 处理/SO_ERROR 清除生效（P1-1 核心闭环）。
- `ip link set eth0 up` 后新流 50003 正常安装（1 次 add）。
- `ip link del eth0` 2s：`IFACE_DELETED_2S_CPU_JIFFIES=0`；重建 `eth0`+新 peer 2s：`IFACE_RECREATED_2S_CPU_JIFFIES=0`，日志 `packet socket event (revents=0x8 err=100): ifindex 3 -> 0; rebuilding` → `packet socket re-opened (ifindex=5)`；重建后新流 50004 正常安装（1 次 add）→ P1-1“接口注销重建后永久停抓包/100% CPU”闭环。
- SIGTERM 退出：`daemon_exit=0`，`stop (add=3 del=0 fail=0 full=0 evict=0)`。
- 说明：因假 tc 不真正下发规则，本 E2E 不验证真实 `tc flower`/PPE 行为（Round-1 已实测），只验证 AF_PACKET/poll/ifindex/rebuild 与帧流向过滤。

### 2.8 关机最坏耗时实测（`slow_copy.c` + `h_slow_cleanup.c`）

为量化 N-P3-4：测试副本仅把 `TC_PATH` 指向可配置慢速/挂起假 tc；直接调用真实 `cleanup()`。
- **慢 tc（每条命令 250ms；`filter show` 列出 48 个 pref）**：`cleanup elapsed=12265 ms`，51 次 tc 调用（show + 48 del + qdisc show + clsact_empty ingress show）→ 已 **超过 procd `term_timeout=10`**；若 10s 被 SIGKILL，则最后约 8–9 条规则未删（`slowbin/out_slow.log`）。
- **挂起 tc（每条命令 sleep 30；`run_capture` 3s 超时 SIGKILL）**：12s 内只执行了 **4 次**（1 次 show + 3 次 del，各 ~3s）；剩余约 45 条 del 未及发起；按 48×3s 推算 sweep fallback 约 **147s**（`slowbin/out_hang.log`、`slowbin/calls.log`）。
- `test_run_capture` T3g：进入 `run_capture` 时 `stopping` 已为 1（SIGTERM 在 tick/cleanup 之前送达）时，没有新信号中断 poll → **仍完整等待 3s 超时**（`elapsed≈3000ms`），不会立即放弃；T3d 则证明新信号到达时 EINTR 可在 ~1s 内 kill 子进程退出。

## 3. ROUND-1 22 项逐条闭环结论（对照 `/tmp/m5audit_r1/daemon_report.md`）

口径：`已闭环`=原问题在 v6.4 代码中已消除且有本轮证据；`部分闭环`=主要缺陷已消除但仍有残留/新边界（残留详见第 5 节或行内）；`未闭环`=未处理（仅 P4 优化项）。
行号均指 `/tmp/m3k/x3-offloadd.c`（v6.4）。

| 编号 | Round-1 问题（摘要） | 状态 | v6.4 代码/本轮证据 | 残留/备注 |
|---|---|---|---|---|
| P1-1 | `poll` 忽略 `POLLERR`：eth0 down 100% CPU 自旋、接口重建后永久失效 | **已闭环** | `:1827-1864`（`POLLERR/HUP/NVAL`、`getsockopt(SO_ERROR)`、ifindex 变化 close+reopen、POLLNVAL 退出；移除出站帧在 `:1881-1882`）；netns E2E：down 3s `0` jiffies、del 2s `0`、recreate 2s `0`，日志 `ifindex 3 -> 0; rebuilding`→`re-opened (ifindex=5)`，重建后新流 50004 正常安装（`netns/e2e_out.txt`） | 无 |
| P2-1 | `iw dev` 0 个 `type AP`/部分 AP 暂缺时清空 STA→批删规则 | **已闭环** | `:513-636`（空/失败/截断保留；`new_naps==0 && n_aps>0` 保留；`ap_miss` 3 次宽限；`add_newsta` 结转）；H1.2–H1.7（空/零 AP 保留；缺 AP 3 次宽限后第 4 次才删规则+释放流+清 owner）；H1.9–H1.11（单 AP dump 失败/截断保留） | 引入 grace 去重覆盖新问题 **N-P2-1**；8-AP 满时宽限可被挤掉 **N-P4-5** |
| P2-2 | 重复 MAC 跨 AP：规则指错 AP + 守卫 `low_since` 每轮被清 | **已闭环** | `:432-457` 按 MAC 去重取强信号；`:1150-1157` rate_check 按 `sta[k].ap==ap_list[a]` 匹配；`:436-443` 仅同 MAC+同 AP 结转 `rx_bytes/rx_ts`；H1b.1（强信号 phy1 胜出且 redirect phy1）、H1b.3（重复 MAC 下 8s 内触发守卫） | 跨 AP 去重与 grace 的交互见 **N-P2-1** |
| P2-3 | clsact 丢失不自愈；无 qdisc 时 `del` EINVAL 误判 `delfail` | **已闭环** | `:1241-1253` `ensure_clsact`；`:1267-1290` reconcile 分支（重建/清状态）；`:789-791` 容忍 `No such file/Invalid argument/Cannot find/Parent Qdisc`；`:725-735` install 失败先 ensure_clsact 再 protocol del 重试；H3.13–H3.15（丢失+重建失败→标 uninstalled/清 owner；恢复→重建 qdisc `owned=1`→装回）；H3.13/H2.3 等 | 引入 `qdisc show` 失败误判新问题 **N-P3-1**；reconcile 仍 60s 周期（Round-1 建议缩周期未做） |
| P2-4 | `run_cmd_capture` 非 EOF 提前 break 把半截输出当完整 | **已闭环** | 已整体替换为 `run_capture`（`:252-370`）：`fork+execv`、显式 `*truncated`、截断后继续 drain、超时 SIGKILL；T2 边界：262142/262143 `trunc=0`，262144/262145/300000 `len=262143 trunc=1` 且子进程 exit 0（无 SIGPIPE）；T2c/T2d `out=NULL` 排空；H3.11/H3.12 listing 失败/截断不误判；LSan 无泄漏 | fd 重定向边界 **N-P4-1**；超时返回 137 与注释 -1 不符（同条附注） |
| P2-5 | 不带 handle 安装、裸 pref 删除、布尔 `pref_owner`：漂移时跨流误删/假 installed | **部分闭环** | `:763` `pref_owner=flow+1`；`:805-806` 清 owner；`:1327-1371` reconcile 校验 flow 索引/installed/pref 与 protocol 位（`seen` 位掩码）；`:780-783`/`:730-732` del 带 `protocol`；H3.4–H3.5、H3.7–H3.10、4,000 步 stress 全程不变量通过；`delete_rule`/`sweep` 仍为裸 pref 或 protocol+pref，**无 handle**，同 pref 外部同协议规则仍被连带删除；reconcile 不校验 key/redirect | 残留已单列 **N-P3-5**（其根因仍是 Round-1 P2-5，本轮计入 NEW 以便追踪） |
| P3-1 | 子进程无超时/EINTR 无视 stopping/信号注册晚于 setup | **部分闭环** | `:298-358` 3s 超时+SIGKILL+waitpid 回收（T3a/T3b/T3c：~3.0s、无僵尸）；`:306-310` EINTR 且 stopping → kill 子进程、T3d 1.0s 返回；`:1753-1761` 信号注册早于 `:1772 setup()`；`:344-358` waitpid 非 EINTR 失败返回 -1 | 残留（计入 NEW P3）：进入时已 stopping 不短路（T3g 仍等 3s）；cleanup 无全局 deadline，慢/挂 tc 下 48×3s → **N-P3-4** |
| P3-2 | cleanup 逐流 del + 48 遍历重复删（最多 97 次）；`clsact_owned=1` 删用户后加 filter | **部分闭环** | `:1632-1646` 单次 `sweep_prefs`（`:1545-1583` 先 show 只删 present pref）；H4.8：48 规则 owned=1 → **51 次 tc**（1 show+48 del+1 qdisc show+1 qdisc del）；H4.9 owned=0 → 53 次；H4.1：setup 只删 present；H6.1/H6.3：启动共 3 insmod+3 tc（旧 52 次）；H4.3/H4.4：owned=0 时外部 filter 存在则保留 clsact | owned=1 仍 `qdisc del` 连带删用户后加 filter（H4.5/H4.8b）；owned=0 空 clsact 也被删（**N-P4-3**）；sweep 裸 pref 删范围内外部规则（**N-P3-5**） |
| P3-3 | `min_udp/min_tcp` 无法配 0 关闭；`strtol` 缺 ERANGE；上限 | **已闭环** | `:54-56`、`:1720-1726` 范围 0..48；`offload_pass` `:1031-1034` `need>0` 门控；CLI `:1737-1746` `errno==ERANGE/end/*end` 检查；C4–C7：0/48/49/负数/超大值/ERANGE 行为全部符合；配置文档写明 0=禁用 | `min_tcp=0` 时已装规则仍到 TTL 才回退（≤60s），语义可接受；空串参数边界 **N-P4-4** |
| P3-4 | rate_check 对全部 AP 每秒 popen + O(STA×MAX_FLOWS) 扫描 | **已闭环** | `:1049-1079` 预计算 `tcp_cnt/tcp_idx`，`:1081-1098` 仅 `tcp_cnt==1` STA 所在 AP（diag 除外）；`:416-426` 直接 execv 无 sh；H0.2（只 phy1，1 次 iw）、H0.4（同 STA 2 条已装 TCP→0 次 iw）、H0.5（diag=1 两 AP） | `diag=1` 仍全 AP（设计用途，配置注释有警告） |
| P3-5 | 60s TTL 同批齐到期；双处 TTL 检查 | **部分闭环** | `:761` `exp=t+60+(idx&3)` 抖动；`offload_pass` 内已无 TTL 删除（`:1023-1026` 空分支），TTL 仅 `tick` `:1514-1515` 一处；`delete_rule` 失败设 `exp=t+2` | 抖动仅 4 档（0–3s），38 条同批仍集中在 4s 内~10 条/s 的 del+add 波（未实现 in-place 续期/更大抖动）；见 Round-1 P3-5 建议 |
| P3-6 | 未过滤 `PACKET_OUTGOING`、无 `PACKET_STATISTICS`、先 sta_ap 后 EtherType | **已闭环** | `:1881-1882` 过滤 `PACKET_OUTGOING`；`:1530-1539` state 日志附 `kdrop`（`PACKET_STATISTICS`）；`:873-878` EtherType 先于 `sta_ap`；netns E2E：出向 200 帧 50002 → 0 次 add；入向 50001 正常 add；`recvfrom` 批量仍 1024 上限；无 BPF（Round-1 为可选建议） | `PACKET_STATISTICS` 内核语义是“返回并清零”（见第 7 节），故 `kdrop` 是 ~120s 区间值而非累计；日志名未注明区间（P4 观测性小项） |
| P3-7 | `reconcile` 非零返回漏 `free(out)` 泄漏 16 KiB/次 | **已闭环** | `:1292-1297` 失败分支 `free(out); return;`；`:1299-1303` trunc 分支 free；`:1324` 正常 free；H3.11 连续 3 次失败 reconcile，ASan/LSan 全程无泄漏报告 | 无 |
| P4-1 | `reconcile` vanished / `install` 成功不清 `delfail` | **已闭环** | `:758` install 成功 `delfail=false`；`:1279`/`:1343`/`:1368` reconcile 各清状态分支均清；H2.3（TTL 重试成功后 `delfail=0`）、H5.2 | 无 |
| P4-2 | roam `delete_rule` 失败仍先更新 `f->ap`，与内核不一致 | **部分闭环** | `:943-950` handle_frame、`:1482-1499` tick 均为“失败保留旧 `f->ap`，成功后才更新”；H2.1/H2.2：`delfail=1 installed=1 f.ap=phy0 exp=t+2`；H2.3 t+2 重试成功后更新；H2.6 10s 刷新修正 | 修复引入 **N-P2-2**（每帧重试风暴）与 **N-P4-6**（重装先用旧 AP 的短暂窗口） |
| P4-3 | `diag=1` 每秒每 STA 一行洪泛；缺 AP/端口上下文 | **部分闭环** | `:1170-1174` 每 AP 聚合为一行 `dline`、`:1219-1220` `diag: ap=%s...`；`:1203` rate-low 带 `ap=%s`；syslog `LOG_INFO`（C 无 diag 体积测试，但结构上由 O(STA) 行/秒降为 O(AP) 行/秒，60 STA/2AP 约 2 行/s） | `rate-low` 仍缺端口/STA MAC；`diag=1` 仍无节流（按设计，配置注释已警告）；`diag` 触发时仍每秒每 AP fork iw |
| P4-4 | 满表 evict/alloc O(2048) 重复线性扫；`sta_ap` O(nsta) | **未闭环** | `flow_evict_one` `:850-866`、`flow_alloc` `:199-205`、`sta_ap` `:638-644`、`sta_index_by_mac` `:991-997` 均未变；rate_check 预计算已减一部分扫描 | 纯 P4 优化项，无功能影响；本轮未重测大流量风暴 |
| P4-5 | MAX_STA=256/AP≤8 静默截断；边界 STA 进出导致拆装 | **部分闭环** | `add_newsta` `:451-456` 超限打一次性 `warning: station table full`；`build_aps` `:474-476`/`:504-509` 超 8 AP 置 `warn_ap_cap` 并在 `:544-547` 打日志；上限数值未变 | 8 fresh AP 可挤掉 grace AP 的宽限（**N-P4-5**）；STA dump 顺序抖动仍可能在 256 边界反复 |
| P4-6 | fd 别名 bug、waitpid 非 EINTR 误判成功、argv 静默截断、`prefs[8]` 警告 | **部分闭环** | `:281-283` 改 `if (pfd[0] > 2) close; if (pfd[1] > 2 && pfd[1] != target) close` → 单关 fd2（旧 P4-6 场景）已修复；`waitpid` 非 EINTR 失败 `:366-367` 返回 -1；`pipe` 不再无用在 setup（run_capture 内）；setup 由 run_capture 处理 | **≥2 个 fd 关闭仍丢输出**（T4 4 组合，**N-P4-1**）；`argv[48]` 静默截断仍在（`run_tc` `:384`/`:409`/`:422`，当前最大 33 参数不触发）；`delete_rule` `prefs[8]` 仍报 `-Wformat-truncation`（编译告警）；timeout 返回 137 与注释 -1 不符 |
| P4-7 | `ipv6_l4_offset` 以捕获长 `n` 而非 `14+tot` 为界，扩展头可读填充区 | **已闭环** | `:920` 调用改为 `ipv6_l4_offset(b, 14 + (int)tot, 14, &proto)`；函数内 `:827-843` 全部以传入 `n`（即声明包尾）为界；2M 帧 fuzz + 严格参考解析器 `logic_mismatches=0`、ASan/UBSan 干净 | 无 |
| P4-8 | 内层假 PID 像 PID；`aps=` 只打一次；空闲无心跳；失败双行；`n_full` 混用 | **部分闭环** | `logmsg` 改 `syslog(LOG_INFO,...)` + `openlog("x3-offloadd", LOG_PID|LOG_NDELAY, LOG_DAEMON)`（`:143-152`、`:1684`）→ 真实 PID/daemon.info；`log_aps_if_changed` `:1459-1474` 每 10s 变化即打；state 日志 `:1520-1540` 恒每 120s（含 `kdrop`） | 启动时 `aps:` 与 `start ... aps=` 重复一行；`n_full` 仍混用于 pref 满/流表满；`install_rule` 第 3 次失败仍双行（`:746-751`）；`pkts` 仍 uint32；空闲心跳已随 state 恒打解决 |
| P4-9 | `flow_release` 不查 `used`；`flow_unlink` 静默；注释“retry next tick”不准；`pref_owner` 布尔 | **部分闭环** | `flow_release` `:226` 已检查 `used`；`pref_owner` 改 flow+1；`:763/806` 同步 | `tick` 注释 `:1489`/`:1495` 仍写 “retry next tick”，实际靠 `delete_rule` 设 `exp=t+2` 由 TTL 分支 ~2s 重试；`flow_unlink` 仍静默 |

**小计**：已闭环 **11** 项（P1-1、P2-1、P2-2、P2-3、P2-4、P3-3、P3-4、P3-6、P3-7、P4-1、P4-7）；部分闭环 **10** 项（P2-5、P3-1、P3-2、P3-5、P4-2、P4-3、P4-5、P4-6、P4-8、P4-9）；未闭环 **1** 项（P4-4 纯优化）。**Round-1 的 P1/P2 主项均已闭环或仅剩“外部占用保留 pref 区间”类残留**。

## 4. ROUND-1 runtime 报告相关项闭环（`/tmp/m5audit_r1/runtime_report.md`；本轮不接触真机，仅代码/harness/musl 源分析）

| 编号 | 原问题 | 状态 | 证据/说明 |
|---|---|---|---|
| P2-1 | `rate-low` 后 300s 硬编码冷却导致长连接恢复后仍被压 CPU 5 分钟 | **已闭环（引入新状态机风险 N-P3-2）** | `cooldown_secs` 可配（默认 60，10..3600，`:1726`）；`unlock_check`（`:1413-1455`）按 CPU `f->bytes` 每秒速率，连续 `UNLOCK_SECS=2` s ≥`UNLOCK_MBPS=180` 则 `no_offload_until=0; next_try=t`，同 tick `offload_pass` 可重装；H1.4/H1.5（2s 解锁并重装）、H4（无恢复时 60s 保持）；CHANGELOG 记录真机“冷却自动解锁 3s 内重装回 941Mbps” | 解锁阈值 180 固定不可配；`cooldown_secs` 最小 10（不能 0）；周期循环/一次性见 **N-P3-2** |
| P3-1 | `diag=1` 无节流日志洪泛、`daemon.err` | **部分闭环** | 聚合为每 AP 一行 + syslog `daemon.info`；仍每秒全 AP `iw` + 每 AP 一行（2 AP≈2 行/s、~150B/s，128KiB ring 约 14min 写满一圈；配置注释已警告“持续开启会较快刷新 logread 环”）；`logmsg` 改用 syslog 后优先级正确（见 P3-3） | 建议保留短时排障定位；属可接受设计取舍 |
| P3-2 | `rate_check` 全 AP fork + `sh -c` 双层 exec | **已闭环** | H0.2/H0.4/H0.5；直接 `execv("/usr/sbin/iw")`（`:416-426`）；AP 选择仅单流 STA 所在 AP；无 sh 层 |
| P3-3 | 所有日志 `daemon.err` + 内嵌假 PID 标签 | **已闭环** | `logmsg`→`syslog(LOG_INFO,"%s",buf)`（`:143-152`）；`openlog("x3-offloadd", LOG_PID|LOG_NDELAY, LOG_DAEMON)`（`:1684`）；musl 1.2.6 `syslog.c:105-107` 用 `(log_opt & LOG_PID) ? getpid() : 0` 写真实 PID、priority=LOG_INFO|LOG_DAEMON → logd 应为 `daemon.info`；正文不再含 `x3-offloadd[monotonic]` 前缀 | 未在真机 `logread` 复核（边界限制），仅源码+musl 源层证明；syslog 阻塞风险见 **N-P4-2** |
| P4-1 | `aps=` 只在启动打印一次，2.4G 晚上线后日志误导 | **已闭环** | `log_aps_if_changed`（`:1459-1474`）每 10s 比较并打印变化；启动时与 `start ... aps=` 重复一行（P4 小项） |
| P4-2 | 负载 restart CLI 异步提前返回；cleanup 期间 `pidof` 见 pre-exec 临时子进程；端到端 ~3s | **部分改善** | tc 调用显著减少：空载启动 3 insmod+3 tc（旧 3+1+48）；48 规则 shutdown 51 次（旧 ~96+），空载 shutdown 约 3–5 次；`pidof` 仍可能在短暂 pre-exec 窗口命中子进程（run_capture fork 后 exec 前 comm 仍为 x3-offloadd），procd 仍异步等待；端到端预计缩短（未在真机测）；清理仍可超 10s（**N-P3-4**） |
| P4-3/P4-4 | 非守护项（odhcpd/HTTP/内核） | n/a | 非本轮守护复审范围 |


## 5. 新发现问题（本轮 NEW_ISSUES；按严重度）

> 计数：**P0=0，P1=0，P2=2，P3=5，P4=6，合计 13 条**。其中标注“残留/回归”的 4 条（N-P3-4 对应 P3-1、N-P3-5 对应 P2-5、N-P4-1 对应 P4-6、N-P4-6 对应 P4-2）是 v6.4 修复未闭环或修复引入的新边界，其余为 v6.4 新功能/新代码引入。每条均经代码路径推演 + harness/实测（纯推演的会注明）。

### [P2] N-P2-1 grace 携带的旧 AP/旧 STA 信号压过 fresh AP 数据 → `sta_ap`/`f->ap`/tc `redirect` 指向已从 `iw dev` 消失的 AP（最长 ~30–40s 错误转发/黑洞）
- **文件:行号**：`x3-offloadd.c:432-457`（`add_newsta` 去重：`if (s.sig > newsta[i].sig) newsta[i] = s;`）、`:548-596`（fresh AP 先入 merged，grace 旧 AP 后入并结转旧 `sta[]`）、`:638-644`（`sta_ap` 返回唯一 `sta[].ap`）、`:943-950`/`:1485-1498`（roam 用 `sta_ap`）、`:714-719`（`install_rule` redirect 用 `f->ap`）。
- **问题**：本轮新增“按 MAC 去重取最强信号”与“缺失 AP 3×10s 宽限结转旧 STA”两个特性叠加后，**grace 结转的旧 STA 记录仍带着旧 AP 的强信号**。`refresh_sta` 先把 fresh AP 的 STA 加入 `newsta`，再对 grace 旧 AP 逐条 `add_newsta` 结转；若旧 AP 之前信号更强（例如 STA 从 2.4G -40dBm 漫游到 5G -60dBm，恰好旧 AP 因 reload/关闭从 `iw dev` 消失），旧记录 `-40 > -60` 会在去重中**替换** fresh 新 AP 的记录 → `sta[M].ap = 已不在 iw dev 的旧 AP`。于是 `sta_ap()` 返回缺失 AP、`tick` 把已装流 roam 到缺失 AP（或保持），`install_rule` 的 `mirred redirect dev <旧AP>` 指向不存在的 AP；直到 grace 3 次刷新后旧 AP 被丢弃，下一次 `tick`/帧才 roam 回新 AP。若旧 AP 之后回来但 STA 仍在 fresh AP，则理由不成立但旧记录已过期、仍可能继续压过 fresh 直到信号变化/消失。
- **证据**：H1b.4→H1b.11（`harness_state_v64`，`hs_out.txt`）：
  - 初始 `M77` 在 phy0（sig -40），流已装、redirect phy0（H1b.4/5）；
  - phy0 从 `iw dev` 消失，fresh phy1 dump 报 `M77 sig -60`；
  - `tick(510)` 后：`nsta=1 sta_ap=phy0-ap0 sig=-40 ap_list=[phy1-ap0,phy0-ap0]`（H1b.6）；`inst=1 f.ap=phy0-ap0 redir=phy0-ap0`（H1b.7）——规则 redirect 到已不在 `iw dev` 的 phy0；
  - 第 2/3 次刷新仍 phy0（H1b.8/9）；第 4 次 grace 到期后 `sta_ap=phy1-ap0`、规则删除并 roam、重装 redirect phy1（H1b.10/11）。
  - 说明：纯净的 fresh-fresh 重复 MAC 去重（H1b.1/2）与守卫（H1b.3）工作正常，问题只在 grace 结转路径。
- **修复建议**：fresh 数据必须永远优先于 grace 结转数据。最小改法：给 `add_newsta()` 加 `bool fresh` 参数（或给结转项设 `sig = -1000`/专用标记），结转循环里若 `newsta` 已有同 MAC 项则**直接跳过**（不替换）；更稳妥的是先建 fresh 的 `newsta`，再只把“fresh 中不存在的 MAC”的旧 STA 追加（保持旧 `rx_bytes/rx_ts` 仅同 AP 继承）。加回归：上述场景应 `sta_ap == phy1`、规则 redirect phy1。

### [P2] N-P2-2 漫游 `del` 失败后 `handle_frame` 每帧重试 `delete_rule` → 每包一次 `tc` fork/wait 风暴（可拖死主循环）
- **文件:行号**：`x3-offloadd.c:937-951`（handle_frame 命中已有流：`if (strcmp(f->ap, ap)) { if (f->installed) { delete_rule(...); if (f->installed) return 1; } ... }`）、`:776-802`（`delete_rule` 失败仅置 `delfail=true; exp=t+2`，不阻止再次调用）、`:868-878`（每帧入口，仅 EtherType/STA 过滤）、`:1865-1884`（`recvfrom` 循环：除 `PACKET_OUTGOING` 外全部进 `handle_frame`）。
- **内核事实（决定严重度）**：目标内核 6.18.64（`m3-work/src/kernel-git`、`CONFIG_NET_XGRESS=y`）`net/core/dev.c:6006-6032` 在 `__netif_receive_skb_core` 中先收集 `ptype_all` taps（AF_PACKET 的 `ETH_P_ALL` 即在此），`:6025` 调 `sch_handle_ingress`；`:4458-4475` 在运行 ingress tc 之前执行 `deliver_skb(skb, *pt_prev, ...)` 把 skb 交给 AF_PACKET——**已安装 `skip_sw`/mirred 规则的流，其入向帧仍会送到守护的 AF_PACKET socket 并进入 `handle_frame`**（代码注释 `:1024-1026` “installed flows do not produce CPU frames” 与事实不符，行为本身无害，但使本问题成立）。纯 netns E2E 也证明入向帧进入学习逻辑（`netns/e2e_out.txt`）。
- **问题**：v6.4 为修 Round-1 P4-2，把 `handle_frame` 漫游分支改成“del 失败保留旧 `f->ap` 并 `return 1`”。但 `handle_frame` 对**每一个**后续入向帧都会再次因 `strcmp(f->ap, sta_ap)` 为真而调用 `delete_rule` → `run_tc` → `fork+exec+wait`。`delfail` 只抑制日志，不限制重试；`exp=t+2` 只被 `tick` 的 TTL 分支使用。若 `tc filter del` 持续返回**不在容忍列表**的错误（`No such file/Invalid argument/Cannot find/Parent Qdisc` 之外的如驱动 `EOPNOTSUPP/EBUSY/ENOMEM`、tc 二进制/文件系统异常），或每次 tc 超时 3s（RTNL 被占），则**每个数据帧都会阻塞主循环 `fork+exec/wait`**：400Mbps 单流 ~数万 pps 时循环基本卡在 tc 子进程；即使只持续短暂 RTNL 繁忙，也可能积压大量 `tc` 子进程/等待。
- **证据**：H2b.1（`hs_out.txt`）：STA 表已迁 phy1、旧规则仍装、`mock_del_fail` 持续返回 `rc=2 "RTNETLINK answers: Device or resource busy"` 时，喂入 **200 帧 → `tc_del_calls=200`**（每帧一次），`installed=1 delfail=1 exp=1103`；H2b.2 不变量仍一致。T3 证明每次 `run_capture` 至少一次 fork/exec + wait（正常 ~几 ms，超时 3s）。
- **修复建议**：在 `handle_frame` 漫游分支做与 TTL 一致的节流，例如：
  ```c
  if (strcmp(f->ap, ap)) {
      if (f->installed) {
          if (!f->delfail || t >= f->exp)   /* 仅首次/每 ~2s 重试，不在每帧重试 */
              delete_rule(f, t, "roamed");
          if (f->installed) return 1;       /* 保留旧 ap，等 TTL 重试 */
      }
      snprintf(f->ap, sizeof(f->ap), "%s", ap);
  }
  ```
  或者更简单：`if (f->installed && f->delfail) return 1;`（失败后把重试完全交给 tick/TTL 的 `exp=t+2`；10s roam 分支也会重试）。修复后 H2b 应 200 帧仅 1 次 del；同时把 `:1024-1026` 注释改准。

### [P3] N-P3-1 `tc qdisc show` 失败被当成 clsact 缺失；`qdisc add` 返回 `File exists` 又被当重建失败 → `reconcile` 清空全部 `installed`/`pref_owner`
- **文件:行号**：`:1224-1237`（`clsact_present` 只看 `run_tc_out()==0 && out` 且行含 clsact；命令失败/超时同样返回 false）、`:1241-1253`（`ensure_clsact`：`clsact_present()` false → `tc qdisc add`；失败返回 false）、`:1267-1290`（reconcile：`!ensure_clsact()` → 把所有 installed 流置 `installed=false/pref=-1/next_try=0/delfail=false/exp=0` 并清空全部 `pref_owner`）。
- **问题**：`clsact_present()` 无法区分“确实没有 clsact”与“`tc qdisc show` 执行失败/超时/输出不可解析”。在 clsact 与规则都真实存在、仅 `qdisc show` 失败（RTNL dump 被并发打断/`NLM_F_DUMP_INTR`/ENOBUFS/3s 超时）时：`ensure_clsact` 先判 false，再执行 `qdisc add` → 因 clsact 已存在返回 `File exists`（或同样超时）→ 返回 false；`reconcile` 误走“clsact 丢失且重建失败”分支，**清空全部已装流状态与 owner 表**（内核规则仍在）。下一 tick 重装：对同 pref 同 key 撞 `File exists` → `ensure_clsact` 再失败 → `del protocol+pref`（删掉内核旧规则）→ `add` 成功；每条流多一次 del+add；若 `tc` 故障持续（add 连续 3 次失败）→ `FULL_RETRY_AFTER=300s` 退避（约 5 分钟不卸载）。注意 `ensure_clsact` 在每次 `reconcile` 都先跑 `qdisc show`，因此每个 60s 周期都可能触发。
- **证据**：H3.17（`hs_out.txt`）：`mock_qdisc_show_fail=1` + 真实存在 clsact/规则 → `reconcile` 后 `clsact=1 inst=0 pref=-1 own=0 db=1 qadd_attempts=1`；H3.18：下一 tick 重装自愈 `inst=1 pref=200 own=1 db=1`（但发生一次无谓 del+add）。对照 H3.13–H3.15（真正 clsact 丢失时该分支行为正确）。
- **修复建议**：`clsact_present` 改三态（`present/absent/unknown`）：`run_tc_out` 返回非 0 或 `trunc` 时返回 `unknown`；`reconcile` 遇到 `unknown` 直接记录并返回（保留状态，下一周期再查），只有 `absent` 且 `qdisc add` 成功/明确失败才走清空分支；同时 `ensure_clsact` 中若 `qdisc add` 的 stderr 含 `File exists`（目标 tc 文本）应视为存在返回 true（不必再清状态）。加回归：qdisc show 失败期间不得清 `installed/pref_owner`。

### [P3] N-P3-2 unlock 后 `rate_peak` 归零 + 首样本跨冷却空档：守卫“一次性失效”或 `collapse_mbps>180` 时形成 ~7–8s 反复装卸（不逐秒）
- **文件:行号**：`:1207-1210`（rate-low 触发清 `rate_peak/low` 并设 `no_offload_until=t+guard_cooldown`）、`:1413-1455`（unlock 条件：CPU `f->bytes` 速率连续 2s ≥180，置 `no_offload_until=0; next_try=t`）、`:756-758`（install 成功清 `rate_peak/low_since/low_prev/kb`）、`:1161-1168`（rate 采样 `dt=t-sta[].rx_ts`；冷却期 `tcp_cnt==0` 时 `rate_check` 在 `:1074-1079` 直接 return，不做 iw 采样）、`:1184-1211`（守卫：只有 `rate_peak>=GUARD_PEAK_MBPS(280)` 且 `low_since` 持续 `guard_secs` 才触发）。
- **问题（回答 lead 的振荡疑问）**：
  1. **不会每秒反复装卸**：触发需 `rate_peak>=280` 且 `t-low_since>=guard_secs`（默认 3，首低样本置 `low_since` 后还需 3 个间隔），加上 unlock 需 2 个连续 ≥180Mbps 秒；实测最短循环 ~7s（H2：7s；H3：8s）。
  2. **守卫在 unlock 重装后变成“一次性”**：`install_rule` 把 `rate_peak` 清 0；重装后首个 iw 样本的 `dt` 跨越整个冷却期（触发后冷却期不采样，约 2s CPU + 1s 已装 = 3s），`mbps` 是 3 秒平均。若卸载后速率直接偏低（典型“卸载导致坍缩”），`peak` 永远达不到 280 → **不再 eject，规则以低速留在硬件**（H1.6：重装后 8 Mbps 持续 5s，`peak=136`，保持 installed）。这与守卫“单流坍缩回退 CPU”的初衷相反。
  3. **若重装后速率仍先高后低**：eject→CPU 恢复 2s→unlock→同 tick 重装→高样本→低 3s→再 eject，形成 **~7–8s 周期**（H2：35s 内 5 eject/4 reinstall，重装间隔 7s；默认 `collapse_mbps=120/UNLOCK=180` 在“卸载导致坍缩、CPU 恢复 300Mbps”模式即可出现）。60s 冷却被 unlock 在 2s 内解除，**cooldown 不再限制循环周期**。
  4. **配置交互**：`collapse_mbps` 可配 10..279，而 `UNLOCK_MBPS` 固定 180。当 `collapse_mbps=250` 时，200 Mbps 的流被守卫判“低速”，但 CPU 上 200≥180 满足 unlock → 重装；若重装后仍有 ≥280 的瞬时峰值则循环（H3：eject 3006/3014/3022/3030，reinstall 3008/3016/3024，~8s 周期）；若没有峰值则守卫失效、规则留硬件。
- **证据**：`hr_out.txt` H1.5/H1.6/H2.1/H2.2/H3.1；`hs_out.txt` H1b.3（无 unlock 时守卫正常）。均为确定性模拟（iw 速率与 CPU 帧按模型注入）。
- **修复建议**：
  - (a) 把“卸载导致坍缩”的恢复判据与“暂停后恢复”区分：unlock 时把 `rate_peak` 预置为 `GUARD_PEAK_MBPS`（或保留触发前峰值），并在重装时重置 `sta[si].rx_ts=0/rx_bytes=0` 避免跨冷却平均；这样重装后若仍低速会在 3s 后再次 eject（受冷却约束）。
  - (b) 防循环：unlock 重装后设最短再触发间隔（如 `no_offload_until` 不清零而只允许一次提前重装，或 `unlock` 也要求连续 2s ≥`max(UNLOCK_MBPS, guard_mbps)`；或 unlock 后 10–15s 内不再触发 rate-low）。
  - (c) 配置一致性：校验 `collapse_mbps <= UNLOCK_MBPS`，或将 `UNLOCK_MBPS` 暴露为配置并要求 ≥`collapse_mbps`；当前 180..279 区间语义矛盾。
  - (d) 若产品目标仅“暂停恢复”，可把 unlock 判据改为 STA 速率恢复（iw）而非仅 CPU 字节率（或要求两者同时满足），避免“卸载导致低速、CPU 才好”的场景被 unlock 反复拉回硬件。
  - 注：本项不影响默认“暂停后恢复”主路径（真机 3s 解锁符合预期），属于守卫重武装/配置边界问题，故定 P3。

### [P3] N-P3-3 `--version` 在守护运行（锁被占）时不可用：`rc=1` 且 stdout 为空
- **文件:行号**：`:1684-1691`（`openlog`；`open("/var/run/x3-offloadd.lock")` + `flock(LOCK_EX|LOCK_NB)`，失败 `logmsg` + `return 1`）先于 `:1731-1747`（argv 解析；`:1734-1736` `--version` 打印 `x3-offloadd 6.4` 并 `return 0`）。
- **问题**：v6.4 新增的 `--version` 被放在 flock 之后。设备上 daemon 由 procd 常驻，锁一直被占，因此运维/脚本执行 `x3-offloadd --version` 会得到退出码 1、**没有任何 stdout**（只有一条 syslog“another instance holds lock”），看起来像命令损坏/版本未知。另 `--version` 也会 `O_CREAT` 锁文件。
- **证据**：C2（`cli_out.txt`）：持锁时 `rc=1 out=''`；C1/C8（无锁）：`rc=0 out='x3-offloadd 6.4'`；C9：`--version` 后锁文件存在；C3：无参数时持锁 `rc=1 tc=0 iw=0 insmod=0`（单实例守卫本身正确）。
- **修复建议**：先解析 `argv`（至少先处理 `--version`）再建锁/读配置；或 flock 失败分支内若检测到 `--version` 则打印版本并返回 0（仍保持单实例语义：只有真正启动守护才拿锁）。`--version` 可不 `O_CREAT` 锁文件。同时可在无锁失败时把提示同时写 stderr（手工运行可见）。

### [P3] N-P3-4 关机清理最坏仍 ~150s（48×3s 超时），无全局 deadline / 已在 stopping 时不短路；慢 tc 250ms 已 12.3s > procd 10s（P3-1 修复不完整）
- **文件:行号**：`:74`（`CMD_TIMEOUT_MS 3000`）、`:298-341`（run_capture 截止时间循环；`stopping` 仅在 `poll` EINTR 分支 `:306-310` 检查，进入时 `stopping=1` 不短路）、`:1545-1583`（`sweep_prefs`：listing 失败/trunc 回退 48 次串行 `tc filter del`）、`:1632-1646`（`cleanup` 无 deadline/无 `stopping` 检查；`:1636` 先 sweep、`:1639` clsact_present、`:1639-1642` qdisc del）、`:1753-1761`（信号处理只置 `stopping`，重复 SIGTERM 不会退出/加快）。
- **问题**：v6.4 给每个子进程加了 3s 超时，但 `cleanup` 仍按串行最多 1+48+... 次子进程执行：若 `tc filter show` 失败/超时进入 fallback，48 次 del 每次都可能耗满 3s；若 tc 仅慢（如 RTNL 竞争 250ms/次），48 次 del 也达 12s+。procd `term_timeout 10` 到点 SIGKILL → 清理中断，**残留 tc flower 规则（已绑 FOE）留在内核继续把匹配流 redirect 到旧 AP**，正是 Round-1 P3-1 的后果。且若 SIGTERM 在进入 cleanup 前已送达（`stopping=1`），`run_capture` 不会因旧信号 EINTR 提前退出，仍等满 3s。
- **证据**：2.8/`slowbin/`：
  - 慢 tc 250ms：`cleanup elapsed=12265 ms`，51 次 tc（>10s）；按 10s SIGKILL 估算约 8–9 条规则未删。
  - 挂起 tc：12s 内只完成 4 次调用（1 show+3 del），其余 ~45 次未发起；推算 48×3s≈147s；`out_hang.log`/`calls.log`。
  - T3g：`stopping=1` 进入 `run_capture` → 仍等满 3s；T3d：仅新信号 EINTR 才能 1s 内中止。
- **修复建议**：
  1. `run_capture` 入口 `if (stopping) return -1;`，并在 `waitpid`/deadline 循环中也检查 `stopping`（如 `if (stopping) { kill(pid, SIGKILL); ... }`）；`cleanup` 每次循环前检查 `stopping`。
  2. `cleanup`/`sweep_prefs` 接收总预算（如 `deadline=now_ms()+3000` 或按 `stopping` 时 2s），超预算立即停止后续子进程；宁可少删几条（启动 sweep 会补）也不要被 SIGKILL 中途打断。
  3. `sweep_prefs` 的 listing 失败/超时 fallback 不要无条件跑 48 次：tc 已不可用时 48 次几乎必然全失败；可限制为 2–3 次/或直接跳过并记录；正常 listing 成功才按 present 删。
  4. 更彻底：`tc -batch`（单进程批量删除）或进程内 netlink `RTM_DELTFILTER` 批量发送；或 startup/shutdown 用 `pref_owner`+present 列表只删必要集合。
  5. 第二次 SIGTERM/SIGINT 在 cleanup 阶段可恢复 `SIG_DFL` 立即退出（避免重复等待）。

### [P3] N-P3-5（Round-1 P2-5 残留）删除无 `handle`：同 pref 外部同协议规则仍被连带删除；`reconcile` 只按 pref 不校验 key/redirect；`sweep`/stray 仍裸 pref
- **文件:行号**：`:712-735`（install 无 `handle`；失败重试 del 只 `protocol+pref`）、`:776-785`（`delete_rule` del 只 `protocol+pref`）、`:1329-1334`（reconcile stray `filter del ... pref` 裸 pref）、`:1545-1582`（sweep 裸 pref）、`:1348-1371`（reconcile 仅核 `seen[p]` protocol 位，不核 key/handle）。
- **问题**：v6.4 用 `protocol` 限定和 `pref_owner=flow+1` 消除了“跨流误删/假 installed”的主风险（4,000 步 stress 已证），但内核允许**同一 pref、同一 protocol 下多个不同 key 的 flower handle 并存**。本守护每 pref 只放一条自己的规则，因此：
  - 若外部工具/用户在守护已占用的 pref（200–247）放同协议规则，`delete_rule`/失败重试 `del` 按 `protocol ip pref N` 会把**外部规则一并删除**（H3.5：`db201` 2→0）；而 TTL/roam/失败重试均会走到；
  - `reconcile` 看到 pref 存在 + protocol 位匹配就认为“自己的规则还在”，不校验 key/redirect（H3.4：外部同 pref 规则存在时 reconcile 无动作）；若自己的规则被替换成同 pref 外部 ip 规则，流仍被当 installed，直到 TTL 删除时连带删外部规则；
  - `sweep_prefs`/`reconcile stray` 用裸 pref 删除：200–247 内的**任意协议**外部规则都会被删（H4.2：pref205 外部 ip 被删；H4.5：qdisc del 删范围外）。
  - 若外部 ipv6 规则占 200 而本守护 ip 流想用 200：add 报 `Protocol mismatch` → 失败重试 `del ip pref 200` 不删 ipv6 → add 再失败；3 次后 300s 退避；要等下一次 reconcile（60s 后）才把外部 ipv6 当 stray 删（H3.7-H3.10；最坏 300s 无卸载）。
- **影响/定级**：仅当有人占用 200–247（源码注释与启动 sweep 视其为守护专用区间；配置文档未向用户声明该区间，建议文档明确）。默认部署无外部规则时无影响；不构成跨流误删或内存安全问题。相对 Round-1 P2 降为 P3（残留）。
- **修复建议**：安装时指定固定 `handle`（如 `handle <pref>` 或 `0x100+idx`；目标 `tc` 带 handle 删除需带 `flower`，Round-1 已验证），删除 `protocol+pref+handle+flower`；reconcile 解析 flower 行中的 handle/key（`dst_mac/src_mac/src_ip/dst_ip/src_port/dst_port/ip_proto`）或至少 `handle` 与 flow 对照；sweep/stray 按 listing 的 protocol 分别 `del protocol X pref N`；文档注明 200–247 保留。

### [P4] N-P4-1 `run_capture` 在父进程 0/1/2 同时缺 ≥2 个时仍会冲掉管道写端（输出静默空、rc=0）；附：超时返回 137 与注释 -1 不符、`POLLNVAL` 未处理
- **文件:行号**：`:273-286`（子进程重定向顺序：`dup2(dn,0); dup2(dn, target==1?2:1); dup2(pfd[1], target);` 之后才 `if (pfd[0]>2) close; if (pfd[1]>2 && pfd[1]!=target) close;`）；`:250-251` 注释“-1 on spawn/timeout/wait failure” vs `:368-369` 返回 `128+sig`（超时=137）；`:315` 只看 `POLLIN|POLLHUP|POLLERR`，未看 `POLLNVAL`。
- **问题**：`pipe(pfd)` 取最低空闲 fd，可能落进 0/1/2。若 `pfd[1]` 恰好等于 `dup2(dn, target==1?2:1)` 的目标 fd（“另一条流”），该 `dup2` 会先把写端覆盖成 `/dev/null`；随后 `dup2(pfd[1], target)` 再也拿不到 write end → 子进程被捕获的 stdout/stderr 写向 `/dev/null`，父进程读 EOF：`out=""`、`rc=0`、`trunc=0`。Round-1 P4-6 的“仅 close(2)”已被新代码修好；但**同时缺 ≥2 个标准 fd 的 4 种组合仍坏**。
- **证据**：T4（`rc_out.txt`，8 掩码×2 目标）：失败组合 `mask=0x3`（关 fd0+fd1）target=stderr、`0x5`（关 0+2）target=stdout、`0x6`（关 1+2）target=stdout、`0x7`（全关）target=stderr，均 `rc=0 len=0 out=''`（期望 OUT/ERR）；其余 12 组合 PASS。T3g：`stopping=1` 进入仍等 3s；T3a 超时 `rc=137`（非 -1）。正常 procd 下 0/1/2 全开（Round-1 真机实测 `0->/dev/null,1->pipe,2->pipe`），**默认部署不触发**；自定义 `... 2>&- 1>&- &` 启动才中，后果是 `run_tc_out/run_iw_out` 空输出 rc=0：`reconcile` 误判全部 vanished 触发 del/add 抖动、`ensure_clsact` 误判（同 N-P3-1 路径）、`refresh_sta` 保留旧表（安全）、`rate_check` 不更新守卫（安全）。
- **修复建议**：`pipe2(pfd, O_CLOEXEC)`；子进程先把写端搬到高位 fd（`fcntl(pfd[1], F_DUPFD_CLOEXEC, 3)`）或先做 `dup2(pfd[1], target)` 再做其余重定向且不覆盖 `pfd[1]`；处理 `dn<0`（此时另一条流仍继承父 fd）与 `POLLNVAL`；把超时返回值与注释对齐（要么 `return -1`，要么注释写 137/128+sig）。

### [P4] N-P4-2 `syslog(LOG_INFO)`（musl 静态）在 `/dev/log` 不可用/不消费时的行为：无 fd 泄漏、可重连；但 `send` 为阻塞调用，logd 卡死/队列满时可能阻塞主循环
- **文件:行号**：`:143-152`（`logmsg`→`syslog`）、`:1684`（`openlog("x3-offloadd", LOG_PID|LOG_NDELAY, LOG_DAEMON)`）；musl 1.2.6 `src/misc/syslog.c:52-56`（`socket(AF_UNIX, SOCK_DGRAM|SOCK_CLOEXEC, 0)`，**无 SOCK_NONBLOCK**；`connect` 返回值忽略、失败不关闭 fd、log_fd 保留）、`:80-83`（lost conn: ECONNREFUSED/ECONNRESET/ENOTCONN/EPIPE）、`:97-112`（`log_fd<0` 才重新 open；`send` 失败且 lost conn → 重新 `connect`+重发；否则若 `LOG_CONS` 才写 console）。
- **分析**：
  - `/dev/log` 启动时不存在（boot 早期 logd 未起）：`openlog(LOG_NDELAY)` 的 connect 失败，`log_fd>=0` 保留；之后每次 `syslog` 先 `send` 返回 ENOTCONN → `is_lost_conn` 为真 → `connect` 重试 → 若 logd 已起则连接成功并发送；**自动恢复、无 fd 泄漏、无反复 socket 创建**（仅多一次 connect 系统调用/条）。`SOCK_CLOEXEC` 保证子进程（tc/iw/insmod）不继承该 fd。
  - `/dev/log` 存在但 logd 不读/队列满：`send` 在阻塞 dgram socket 上可能阻塞（持 musl 内部锁）。SIGTERM 可 EINTR 打断（EINTR 非 lost conn → 直接返回），但若在 cleanup 阶段阻塞且无新信号则可能卡在日志写入；这与旧方案写 procd stderr 管道（procd 不读也会满）属同类风险，非新开一类。正常 logd 消费时无影响。
  - 另：msg 内换行由 musl 补；`LOG_INFO`+`daemon` → `daemon.info`；`LOG_PID` 真实 PID；无 `LOG_CONS`，logd 不可用时消息丢弃（不阻塞 console）。
- **证据**：musl 1.2.6 源码（`/tmp/audit3_daemon_work/musl-1.2.6/src/misc/syslog.c`）；`logmsg` 调用点均为普通上下文（`on_sig` 只置标志，无异步信号安全 issue）；未在目标 musl/真机 logd 上实测（无 ARM 运行环境）。
- **修复建议/结论**：可接受；若需更强健壮性可改为非阻塞 `/dev/log` 发送（`SOCK_DGRAM|SOCK_NONBLOCK`）或启动一个小的日志队列/限速；至少在文档注明依赖 logd 消费。**不改也不影响正常部署**（风险仅在 logd 自身异常时）。

### [P4] N-P4-3 `cleanup` 在 `clsact_owned=0` 且 clsact 为空时仍会删除预存的 clsact（`clsact_empty` 分支）；owned=0 + 48 规则时 53 次 tc
- **文件:行号**：`:1639-1642`（`if (clsact_present() && (clsact_owned || clsact_empty())) qdisc del`）、`:1585-1607`（`clsact_empty` 查 ingress+egress 均无 `filter ` 行才 true；命令失败/trunc 保守 false）、`:1545-1583`（sweep 先删 200–247）。
- **问题**：v6.4 新增 `clsact_empty()` 分支用于清理“SIGKILL 残留的孤儿 clsact”，但若 clsact 是**其他脚本/服务预先创建且当前为空**（或只有我们刚删完的规则），`owned=0` 也会被 `qdisc del` 删除；`clsact_empty` 与 `qdisc del` 之间还存在外部刚加 filter 就被连带删的竞态。另 owned=0 且 48 规则：sweep 删完后再跑 2 次 filter show 判空 + qdisc del，共 53 次 tc（vs owned=1 51 次）。
- **证据**：H4.6（预存空 clsact → `clsact=0 del_calls=1`）；H4.9（owned=0、48 规则、清空后 clsact 被判空删除，53 次调用）；H4.3/H4.4（有外部 ingress/egress filter 时保留，符合预期）；H4.5/H4.8b（owned=1 删外部 filter，属 P3-2 残留）。
- **影响**：外部依赖该 clsact 持久存在的工具在 daemon 退出后失去 qdisc（后续它加的 filter 会因 “Parent Qdisc doesn't exists” 失败）；无外部依赖时是清理残留的增益。属设计取舍，定 P4。
- **修复建议**：只在“本次启动时检测到 clsact 已存在但无 owner（疑似孤儿）且确实看到了本守护 pref 残留”或启动时记录 `clsact_orphan` 标志时才在退出删；否则 owned=0 一律保留 qdisc（空 qdisc 开销极小）。文档注明。

### [P4] N-P4-4 CLI 小边界：空位置参数 `""` 被当成 `min_tcp=0`（意外禁用 TCP 卸载）；未知 `-x` 静默忽略
- **文件:行号**：`:1737-1746`（`strtol(argv[i], &end, 10)`；空串时 `end==argv[i]`、`*end==0`、`v=0`，满足 `v>=0 && v<=PREF_COUNT` → `min_tcp=0`）；`:1732-1736`（未知 `-` 选项无 else 分支）；`:1748-1751` clamp。
- **问题**：`x3-offloadd ""`（例如脚本变量未展开/空参数）会把 TCP 卸载禁用（且仅在下次 TTL 后已有规则才失效）；`abc`、`49` 等则被忽略并打 syslog 警告（行为不一致，空串无警告）。
- **证据**：C7（`cli_out.txt`）：`arg '' → min_tcp=0`；`abc`/`49`/ERANGE → 保持 1。
- **修复建议**：数值参数改为 `if (end == argv[i] || *end != 0 || errno == ERANGE || v < 0 || v > PREF_COUNT)` 拒绝空串并打日志；未知 `-` 选项打一行 warning（`--version` 移前见 N-P3-3）。

### [P4] N-P4-5 8 AP 上限与 grace 的交互：新扫描 8 个 fresh AP 时，旧/grace AP 因 `merged_n < 8` 直接丢失、无 30s 宽限
- **文件:行号**：`:107-110`（`ap_list[8]`/`ap_miss[8]`/`n_aps`）、`:551-569`（`:552` `for j<new_naps && merged_n<8` 先占满 fresh；`:557` 旧 AP 仅在 `merged_n<8` 才可能进入 grace）、`:470-476`/`:503-509`（`build_aps` 上限 8）、`:571-596`（非 fresh AP 才结转旧 STA）。
- **问题**：若环境有 8 个 AP，某一旧 AP 瞬时缺失而新一轮扫描另有 8 个 fresh AP（例如 8 个 AP 全在但顺序/名称变化，或旧 AP 被新 AP 替换），`merged_n` 已被 fresh 占满 → 旧 AP 及其 STA 不在 grace，`nsta` 立即丢失 → `tick` 删除其规则并释放流；Round-1 P2-1 想避免的“瞬态缺失批删”在满 8 AP 边界仍会发生。当前固件配置 ≤4 AP（2 主 + guest），正常不触发。`MAX_STA=256` 截断同 P4-5 旧项。
- **证据**：代码路径推演（`hs_out.txt` H6 覆盖非满 8 场景；未单测 9 AP 因上限写死 8）。`warn_ap_cap` 会记录 >8 但不会保护旧 AP。
- **修复建议**：把 fresh AP 上限设为 `8 - grace_count`（给在宽限期的旧 AP 预留槽位）；或当旧 AP 仍在 `ap_miss < 3` 时优先保留旧 AP（新 AP 超出上限才丢弃并告警）；或把上限提到 16。

### [P4] N-P4-6 漫游 del 失败经 TTL 重试成功后，`offload_pass` 可能先按旧 `f->ap` 重装（真实内核下下一帧即修正；损失 1 个包 + ~200ms）
- **文件:行号**：`:937-951`（handle_frame 失败保留旧 ap）、`:999-1037`（`offload_pass` 仅按 `sta_index_by_mac` 计数/安装，不核对 `f->ap`）、`:1482-1499`（roam 更新只在 10s 块或帧路径）、`:714-719`（redirect 用 `f->ap`）。
- **问题**：H2.4：t=1010 roam del 失败 → 保留 `f.ap=phy0`；t=1012 TTL 重试成功 → uninstalled；t=1013 `offload_pass` 以 `f.ap=phy0` 重装（此时 `sta_ap=phy1`）→ redirect phy0；直到下一帧 `handle_frame`（AF_PACKET 在 ingress tc 之前收到该帧）发现 `strcmp(f->ap, sta_ap)` 再删+更新 `f.ap=phy1`，下一 tick（~200ms）才 redirect phy1。真实损失是“恢复后的首个包被 redirect 到错误 AP + 200ms 空窗 + 一次额外 del/add”；若流 active 但 20s 内无新帧，则首个恢复帧才触发（此时才有流量）。H2 中“7s 窗口”是 harness 未喂帧的产物，真实内核下不成立（重要澄清）。
- **证据**：H2.4/H2.6（`hs_out.txt`）；内核 tap 顺序见 N-P2-2；`netns/e2e_out.txt` 入向帧确实进入学习。
- **修复建议**：`install_rule` 的 redirect 目标改为 `sta_ap(f->dmac)`（若不再表内回退 `f->ap`），或在 `offload_pass` 安装前把 `f->ap` 同步为 `sta_ap(f->dmac)`；这样重装永远用当前 AP。


## 6. 任务书重点问题逐项回答（证据均见前文）

### 6.1 `run_capture` 超时/kill/reap、argv、fd 继承与关闭、管道死锁、`stopping`、`setup`
- **僵尸/阻塞**：`waitpid` 路径完整：正常 EOF→`waitpid(WNOHANG)` 最多 1.5s→仍无则 `SIGKILL`+阻塞 waitpid；超时分支 `SIGKILL`+`waitpid`；T3a/T3b/T3c 实测 3.0s 返回、`waitpid(-1,WNOHANG)==-1 ECHILD`、无僵尸；T3f 子进程提前关输出流后仍能 wait 到退出。**未发现僵尸或 reaped 漏项**。唯一理论边界：若 `waitpid(pid,&st,0)` 在强制 kill 分支返回非 EINTR 错误（ECHILD 等），代码仍置 `wr=pid`，可能把 `st`（初值 0）当成功；当前无 SIGCHLD handler/SA_NOCLDWAIT，不可达（P4 附注）。
- **超时后管道**：父进程在循环结束后 `close(pfd[0])`，子进程 SIGKILL 后其 write 端随进程关闭；无死锁（T3）。`out==NULL` 仍持续 read 排空至 EOF（T2c/T2d 300KB rc=0）；截断后继续 drain，子进程不 SIGPIPE（T2 300000 → rc=0, child exit 0）。**没有**“超时后不关管道”的问题。
- **argv 容量**：`run_tc`/`run_tc_out`/`run_iw_out` 均 `char *argv[48]`，循环上限 `n<47`，静默截断；当前 `install_rule` 最长 33 参数 + argv0=34，`iw`/`tc out` ≤6，**不会触顶**；属 P4 防御项（P4-6 残留）。
- **fd 继承与关闭**：AF_PACKET `SOCK_CLOEXEC`（`:1654`）、锁文件 `O_CLOEXEC`（`:1687`）、syslog socket `SOCK_CLOEXEC`（musl `:54`）→ exec 后子进程不继承；`pipe()` 非 CLOEXEC 但在 child exec 前显式关闭/dup；子进程未关闭无关 fd 的只有 0/1/2（正常）；`dn<0` 时另一条流不会被重定向到 /dev/null（继承父 fd，罕见）。**`pfd` 落 0/1/2 的边界见 N-P4-1**（≥2 个标准 fd 关闭时仍有别名；单关 fd2 的 Round-1 场景已修）。`fd<0`（pipe/fork 失败）路径正确关 fd 返回 -1。
- **`stopping` 行为**：poll EINTR 且 stopping → 立即 kill 子进程并返回（T3d: 1005ms；T3e: 未置 stopping 时继续等自然退出 610ms）；**进入时已 stopping 不短路**（T3g: 等满 3s）；主循环退出时不等待 run_capture 之外的东西；cleanup 的批量子进程见 N-P3-4。
- **`setup()` insmod/clsact 失败**：insmod 3 次结果全部忽略且不打印（静默；若模块缺失仅能通过后续 qdisc add 错误/`clsact not present` 间接看出）；`tc qdisc add clsact` 失败除 `File exists` 外会打 `setup: qdisc add clsact failed`；`sweep_prefs` 后 `clsact_present` 失败打 WARNING；daemon 仍继续启动（socket 失败则 cleanup 退出）。**不会重试 insmod**（只有 ensure_clsact 在 reconcile/install 时重试 qdisc add）；若模块后来被其他进程加载，ensure_clsact 可恢复（H6.1/6.2 验证 qdisc add 失败→后续 reconcile 重建成功）。`setup` 里 `insmod` 用 `run_capture(out=NULL)` 会排空子进程输出、无死锁（T2c 同类）。

### 6.2 `refresh_sta` 初始态/宽限期丢弃/STA 指针与悬垂/overlap
- **初始 `new_naps==0 && n_aps==0`**：`refresh_sta` 不会提前 return，走完 `merged_n=0`、`n_aps=0`、`nsta=0`；`memcpy(sta, newsta, sizeof*0)` 合法；后续 `build_aps` 报 0 AP 时因 `n_aps==0` 不会误保留旧；等 AP 出现后正常填充（H1.0/H1.2/H1.3 覆盖空/零 AP/恢复）。
- **宽限后丢弃 STA 的清理路径完整**：H1.4–H1.7：`ap_miss` 到 3 后第 4 次刷新把旧 AP 从 `ap_list` 移除、其 STA 不再结转 → `sta_ap(f->dmac)==NULL` → `tick` 10s 块 `delete_rule("station gone")` → 成功则清 `installed/pref/pref_owner` 并 `flow_release`（`flow_count` 减 1、哈希 unlink、memset）；H1.7 实测 `m1used=0 inst=1 owner0=0 db200=0`，不变量通过。若 del 失败则 `continue` 保留流，`exp=t+2` 由 TTL 重试，不会在 installed 时误 release。
- **`sta` 是静态全局**（`static struct sta sta[MAX_STA]` `:82`）；`refresh_sta` 的 `newsta` 是栈上局部数组，循环结束后 `memcpy` 到全局 `sta`，没有“`sta` 指向局部数组”的问题。`handle_frame` 中 `const char *ap = sta_ap(b)` 指向全局 `sta[i].ap`，随后 `snprintf(f->ap, ..., "%s", ap)` 把内容复制到 `flows[]` 的 `f->ap`；`sta[]` 与 `flows[]` 是两个独立静态数组，**无 overlap**。`delete_rule()`/`run_tc()` 只 fork 子进程、不改父进程内存；`ap` 在 `snprintf` 前保持有效。`tick` 的 `const char *ap = sta_ap(f->dmac)` 同理。**无悬垂/自覆盖**。
- **新发现**：grace 结转项参与去重并可用旧强信号覆盖 fresh（N-P2-1）；8 AP 满时旧 AP 无宽限（N-P4-5）。

### 6.3 `pref_owner`（flow 索引+1）一致性与所有修改点
- **全部写入点**（逐一核对）：
  1. 初始化 `:1682`：全 0（free）。
  2. `install_rule` 成功 `:763`：`pref_owner[pref-200] = (f - flows) + 1`；同一时刻设 `f->pref=pref; f->installed=true`（`:754-755`）。`pref` 来自 `alloc_pref()`（只选 `pref_owner==0`，`:236-242`）。
  3. `delete_rule` 成功/容忍已删 `:804-806`：`installed=false`；若 `f->pref` 在范围则 `pref_owner[f->pref-200]=0`；`f->pref=-1`；失败路径（`:789-801`）不改任何状态（installed/pref/owner 均保留）。
  4. `reconcile` clsact 丢失+重建失败 `:1273-1288`：所有 installed 流清 `installed/pref/next_try/delfail/exp`，`any` 为真时全清 `pref_owner`。
  5. `reconcile` `!seen && own` `:1335-1347`：先 `pref_owner[p]=0`，再按 `f->used && f->installed && f->pref==pref` 清对应流（不盲信索引）。
  6. `reconcile` `seen && own` 但索引失效/流不符 `:1352-1355`：清 owner 为 0（不改流；下轮按 stray 删 filter）。
  7. `reconcile` `seen && own` 协议位不匹配 `:1358-1370`：清 owner、流 `installed=false/pref=-1/next_try=0/delfail=false/exp=0`。
  8. `flow_release`/`flow_evict_one`/`handle_frame` 新流/`tick` GC：**不直接清 owner**。
- **flow_release 所有调用点均只在 `!installed` 流**：`flow_evict_one` `:856`（跳过 installed）、`handle_frame` 满表 `:956`（同上）、`tick` station-gone `:1486-1491`（先 delete，仍 installed 则 continue）、`tick` GC `:1516`（仅 `else` 即 !installed）。因此释放前 owner 必为 0（删除成功已清；reconcile 各分支已清），不会出现“owner 指向已释放/被复用槽”的现存路径。**4,000 步随机压测 + H1–H6 全部路径**严格断言通过：对每个 owner p，`flows[owner-1]` 必为 `used && installed && pref==p`；对每个 installed 流，`pref_owner[pref-200]==i+1`；DB 中每个 installed 流恰 1 条匹配 filter，无 stray。
- **潜在薄弱点（非现存 bug）**：`delete_rule` 清 `pref_owner` 时**未校验 `pref_owner[p]==i+1`**；`flow_release` 不防御性清 owner。若未来出现新调用点违反“仅释放未安装流/1:1 pref”约定，stale owner 的可恢复路径是：reconcile `seen && own` 发现流不匹配 → 清 owner → 下一轮 `seen && !own` 当 stray 删 filter（≤120s 自愈）；期间对应流可能仍 `installed=true` 但无 owner/或 owner 指向错流，最长 60s 误判。当前所有路径无此问题；建议把 `delete_rule` 清 owner 改为 `if (pref_owner[...] == (int)(f-flows)+1) pref_owner[...]=0;` 并在 `flow_release` 开头断言/清对应 owner（零成本防御）。

### 6.4 `sweep_prefs`/`cleanup` 与外部同 pref 规则、协议 scoped 删除可靠性
- **`delete_rule`（运行期）**：`tc filter del dev eth0 ingress protocol ip|ipv6 pref N`。按目标内核/tc 语义（Round-1 实测）：同 pref 下**该 protocol 的所有 handle** 被删，其他 protocol 不受影响；chain 0 only。对守护自己的规则（每 pref 最多 1 handle、protocol=流 af）**可靠删除**；但无法只删自己的 handle，故外部同 pref 同协议规则会被连带删（H3.5；N-P3-5）。
- **`install_rule` 失败重试**：对任何 add 失败都会 `del protocol X pref P` 后重试；P 来自 `alloc_pref()`（owner=0），正常情况下 DB 无本守护规则；但若外部在同 pref 放了同协议规则 → 这次 del 会删掉外部规则（即使 add 失败原因是 ENOSPC 等）。若外部放的是**不同协议**规则：add 报 Protocol mismatch → del 本协议（可能无）→ 再失败 → 退避；reconcile 之后把外部当 stray（裸 pref）删掉（H3.7-H3.9）。
- **`reconcile` stray**：`seen[p] && !own` 用**裸 pref** 删 → 该 pref 下**所有协议**（ip/ipv6/其他）都被删；这是“200–247 保留区间”的设计后果（H4.2 中 205 外部 ip 被删）。`seen[p] && own` 协议不匹配时**不删**外部规则（好），但若同时存在本协议与外部其他协议（内核是否允许 `protocol all` 与 `ip` 同 pref 取决于 tc；本轮未在真机验证），mask 含 want 位时不动作。
- **`sweep_prefs`（setup/cleanup）**：先 `filter show`；成功时只对 listing 中出现的 200–247 pref 发**裸 pref del**（跨协议、跨 handle 全删；H4.2：范围内外部 205 被删）；listing 失败/trunc 时无条件 48 次裸 pref del（`:1553-1563`）；范围外 pref（50/60）不会被 sweep 触碰。**`clsact_owned=1` 的 `cleanup` 还会 `qdisc del`**，把该 qdisc 上**所有** filter（含范围外用户 ingress/e…、H4.5/H4.8b）一起删。`clsact_owned=0` 时只要 clsact 空（`clsact_empty` 为真）也会 `qdisc del`（H4.6/H4.9，N-P4-3）；有外部 filter 则保留（H4.3/H4.4）。
- **结论**：协议 scoped 删除对“守护自身规则”可靠，但**不能隔离外部同 pref 同协议规则**；`sweep`/`reconcile stray`/`qdisc del` 仍按 pref 范围/qdisc 整体清理外部规则。200–247 属保留区（源码注释/启动 sweep 体现；配置文档未明示，建议文档化）；若用户把外部规则放在范围外，运行期 `delete_rule` 不碰、sweep 不碰，仅 owned=1 或空 clsact 的 qdisc del 会连带。残留风险计入 N-P3-5 / N-P4-3。

### 6.5 `unlock_check`/`offload_pass`/`rate_check` 状态转换与“每秒反复装卸”
- **不会每秒反复**：详见 N-P3-2。最短循环 ~7s（H2 实测 7s；H3 8s），由 4 个低样本（首低样本置 `low_since`，需再 3s）+ 2s unlock + 采样对齐决定。
- **但**：unlock 后 `rate_peak=0` 且首样本跨冷却空档平均 → 若卸载后直接低速，守卫一次性失效，规则留在硬件低速（H1.6）；若仍先高后低，则 7–8s 周期；`collapse_mbps>180` 时 180..collapse 区间也会循环；60s cooldown 被 unlock 绕过不再限周期。H4 证明无 CPU 恢复时 60s 保持，H5 证明 del 失败时 TTL 重试仍收敛。建议按 N-P3-2 修。

### 6.6 `syslog` 静态 musl 在 `/dev/log` 不可用/断开时的行为
- 见 N-P4-2：`openlog(LOG_NDELAY)` 一次性 `socket(AF_UNIX,SOCK_DGRAM|SOCK_CLOEXEC)`（阻塞）并 `connect`，失败**不关闭**、log_fd 保留；`syslog` 时 `send` 失败且为 lost-conn（ECONNREFUSED/ECONNRESET/ENOTCONN/EPIPE）则重新 `connect` 再 `send`；`/dev/log` 启动缺失→connect 失败→log_fd 保留→每次 syslog 重试 connect（logd 起来后自动恢复）；**无 fd 泄漏/无重复 socket**（`log_fd<0` 才 open）。`SOCK_CLOEXEC` 不泄漏给子进程。风险：`send` 阻塞（无 NONBLOCK/超时），logd 停读/队列满时 `syslog` 持锁阻塞调用线程；SIGTERM EINTR 可打断普通 `send`（EINTR 非 lost conn→直接返回），但 cleanup 阶段无新信号时可能阻塞。旧 stderr 写 procd 管道在 procd 不读时同样会阻塞，风险同类；正常部署无影响。`LOG_CONS` 未设，logd 不可用时消息丢弃而非写 console。`logmsg` 不在信号 handler 内调用（`on_sig` 只置 `volatile sig_atomic_t`），无异步信号安全 issue。

### 6.7 编译告警与 fuzz
- 严格告警：`-O2 -static` 与 `-Os` 均通过；仅 8 处 `-Wsign-conversion`（良性）+ `delete_rule` 的 `prefs[8]` `-Wformat-truncation=2`（P4-6 残留；运行期 pref 200–247 不会截断）；无 `-Wshadow`、无未初始化、无格式串/越界告警。`-Wconversion` 下 `run_capture`/新代码无新告警。
- Fuzz：2,000,000 帧 ASan+UBSan，`logic_mismatches=0`、`hash_invariants=OK`、无 LSan 报告；随机状态 4,000 步不变量全过（见 2.6）。**未发现 v6.4 新代码的 OOB/UAF/UB/内存泄漏**。

## 7. 已核对无问题/可接受项与备注

1. **`handle_frame` 解析/边界**：IPv4 `ihl/tot/frag/l4+8`、IPv6 `plen/tot/扩展头(≤5)/14+tot 边界`、VLAN/PPPoE 跳过、EtherType 先于 `sta_ap`、`n<42`/`n<62` 防护——2M 帧 fuzz 与参考解析器 0 偏差；`b[12..13]` 后 `l4` 读端口均在 `14+tot` 内。IPv4 `l4+8 > 14+tot` 在 `tot>=ihl*4+8` 下冗余但无害（与 Round-1 结论一致）。Jumbo/2048 截断仍保守拒绝（E2E 未测 jumbo）。
2. **哈希链表/flow 槽**：key 字段入链后不改；`flow_release` 只 memset 不移动数组，遍历删除安全；`flow_evict_one` 只淘汰 !installed；`flow_count` 与 used 一致（fuzz/stress 断言）。
3. **`pref_owner`/`installed`/DB 同步**：见 6.3；stress 4000 步 0 失败。
4. **`run_capture` 正常/超时/截断/`out=NULL`/stopping EINTR**：T1/T2/T3 见 2.2；无僵尸、无 fd 泄漏、无 SIGPIPE、无管道死锁。
5. **AF_PACKET/poll/P1-1**：netns E2E 0 jiffies（down/del/recreate）；`POLLNVAL` 退出、ifindex 变化重建、SO_ERROR 清除、错误日志限频（前 3 次+每 200 次）合理。
6. **PACKET_OUTGOING**：netns E2E 出向流 50002 未学习；入向正常。
7. **`refresh_sta` 空/零 AP/dump 失败/截断**：H1.2–H1.11；grace 计数/顺序/`ap_miss` 映射正确；`add_newsta` 仅同 MAC+AP 继承 rx 计数（H1b/fuzz 无跨计数器）。
8. **`rate_check` AP 选择/预计算/样本连续性**：H0；`t-low_prev>2` 断档重置、`mbps<0` 重置、`rate_peak` 仅在 `tcp_cnt==1` 更新；`diag` 聚合行不越界（`dn < sizeof-48`）。
9. **`refresh_ipv6_param`**：H5；只清 v6、v4 保留；10s 节流；缺失/非法内容保持现值；重新启用后旧 v6 流（仍 active）可重装。
10. **配置/CLI**：C4–C7；`cooldown_secs` 10..3600、`collapse_mbps` 10..279、`collapse_secs` 1..30、`min_tcp/min_udp` 0..48、`single/diag` 0/1、ERANGE/INT；`--single` 与位置参数顺序行为已知；`0` 禁用新装（已有规则 TTL 到期后回退 CPU）。
11. **cleanup 调用数**：H4.8 51 次（owned=1，48 规则）vs 旧 96+；H4.9 53 次（owned=0）；H6 setup 3 insmod+3 tc vs 旧 ~52；空载 shutdown ~3–5 次。
12. **`clsact_empty` 逻辑**：H4.3/H4.4 有外部 ingress/egress filter 时保留；H4.5/H4.8b owned=1 仍删外部（P3-2 残留）；H4.6/H4.9 空时删（N-P4-3）。
13. **日志/可观测性备注**：`kdrop` 为 `PACKET_STATISTICS` 返回并清零的 ~120s 区间丢包（非累计；`af_packet.c:4153-4168` 内核语义）；`PACKET_STATISTICS` 读取会清空 tp_packets/tp_drops，不影响收包；`state` 日志含 `kdrop` 便于排障但字段名未标区间；`aps:` 启动时与 `start ... aps=` 重复一行；`n_full` 仍混用 pref 满/流表满；`install_rule` 第 3 次失败仍打 `backoff`+`failed` 两行；`pkts` 仍 uint32；`rate-low` 日志有 `ap=%s` 但无端口/STA MAC。
14. **`setup` insmod 静默**：模块缺失时无直接日志（只有 qdisc add 失败/`clsact not present` WARNING）；不重试 insmod；功能上由后续 ensure_clsact 兜底（若模块后可加载/被他人加载）；可观测性小改进。
15. **`min_tcp=0`**：只禁止新装；已装流到 TTL（≤60s）删除后不再装；`min_udp` 同理。`offload_pass` `need>0` 门控正确（H0/code）。
16. **`flow_release` 不防御性清 `pref_owner`**：见 6.3 潜在薄弱点（非现存 bug；建议顺手改）。
17. **`reconcile` 周期 60s**：Round-1 建议缩短未采纳；规则被外部删除后最长 60s 才发现（TTL/roam 等仍按 exp 处理）；可接受但实时性有限。
18. **单实例锁的失败开口**：`lfd = open("/var/run/x3-offloadd.lock", O_CREAT|O_RDWR|O_CLOEXEC, 0600)` 失败（如 `/var/run` 不存在/只读）时 `lfd<0`，`if (lfd >= 0 && flock(...) < 0)` 直接跳过保护且**无任何日志**；此时可启动第二个实例并互相 sweep/del 对方规则（`sweep_prefs` 启动即删 200–247）。OpenWrt 正常 `/var/run` 可写，属异常环境边界；建议 `lfd<0` 时打一行 warning（或直接拒绝启动），与 N-P3-3 一并处理。
19. **`install_rule` 失败重试 del 的无条件性**：对非 EEXIST 错误也 `del protocol+pref`（见 6.4）；在 pref 范围保留前提下主要影响外部同 pref 规则；建议仅在 err 含 `File exists` 时 del（Round-1 建议）或至少先核对。
20. **`offload_pass` 注释“installed flows do not produce CPU frames”与内核 tap 顺序不符**（见 N-P2-2 内核依据）：行为上 `f->bytes/f->pkts/f->last` 对已装流持续更新（`last` 不会 stale；`active` 恒真；无功能错误；`flow_evict_one` 只对 !installed；`install_rule` 日志 bytes 含已装流量）。建议改注释，避免后续按错误假设做优化。
21. **无法验证项（边界声明）**：未在目标 ARM 32 位 musl 上编译/运行（无交叉编译器/qemu-arm）；未连接真机（不 ssh/adb），因此 32 位 `long`/`int` 行为、目标 `tc`/`iw` 文本、真实 `tc flower`/PPE/驱动错误码、真机 logread 的 `daemon.info` 外观均仅按源码/目标语义/Round-1 实测资料推断；`tc` 返回值文本以 Round-1 真机/反编译实测为准。目标二进制构建未复现（`build-m6.log` 的 sha 仅作对照）。

## 8. 证据索引（全部在 `/tmp/audit3_daemon_work/`，报告在 `/tmp/m6audit_r2/daemon.md`）

- 源码副本与哈希：`x3-offloadd_v64.c`（sha `d965bbe4…`，与 `/tmp/m3k/x3-offloadd.c` 一致）；`state_copy_v64.c`（仅 `run_capture` 定义改名+sysfs 路径替换测试用）；`state_cli.c`（另替换 lock/conf 路径）；`slow_copy.c`（仅替换 TC/IW 路径）；`netns/e2e_daemon.c`（替换路径+stderr 日志）。
- 编译告警：`warn_strict.txt`、`warn_os.txt`。
- `test_run_capture.c` / `test_run_capture` / `rc_out.txt` / `rc_err.txt` / `rc_time.txt`（T1–T5；T4 4 个 FAIL 即 N-P4-1；T3g）。
- `fuzz_parser_v64.c` / `fuzz_parser_v64` / `fuzz_out.txt` / `fuzz_err.txt`（2M 帧）。
- `harness_state_v64.c` / `harness_state_v64` / `hs_out.txt` / `hs_err.txt`（H1、H1b、H2、H2b、H3、H4、H5、H6）。
- `harness_rate_v64.c` / `harness_rate_v64` / `hr_out.txt` / `hr_err.txt`（H0–H5）。
- `harness_stress_v64.c` / `harness_stress_v64` / `hs_stress_out.txt` / `hs_stress_err.txt`（4000 步随机不变量）。
- `test_cli_lock.c` / `test_cli_lock` / `cli_out.txt` / `cli_err.txt`（C1–C9；C2 即 N-P3-3）。
- `netns/run_netns.sh`、`inject.py`、`fake_tc`、`fake_iw`、`e2e_out.txt`（P1-1/P3-6 E2E；含 tc.log/daemon.err）。
- `slowbin/tc_slow.sh`、`tc_hang.sh`、`hw`、`out_slow.log`、`out_hang.log`、`calls.log`（N-P3-4 量化）。
- musl 源：`musl-1.2.6/src/misc/syslog.c`（从 `x3-owrt/openwrt/dl/musl-1.2.6.tar.gz` 解包）；内核源码只读引用 `<workspace>/m3-work/src/kernel-git/net/core/dev.c`（6.18.64）、`net/packet/af_packet.c`。
- 只读参考：`/tmp/m5audit_r1/daemon_report.md`、`/tmp/m5audit_r1/runtime_report.md`、`x3-owrt/out/build/build-m6.log`、`x3-owrt/reports/CHANGELOG.md`、`x3-owrt/out/build/x3-offloadd.conf`、`x3-owrt/out/build/x3-offloadd.init`。
- 只读边界复核：`/tmp/m3k/x3-offloadd.c` 与 `x3-owrt/out/build/x3-offloadd.c` 现仍为 `d965bbe4…`；`/tmp/m3k/x3-offloadd.strip.v64` 仍为 `15df2f81…`；未修改任何被审文件；未 ssh/adb。

## 9. 最终结论

**总体判断**：v6.4 是一次质量较高的修复：Round-1 的 P1-1 与全部 P2 主项（P2-1…P2-5 的核心）已闭环或仅剩“外部占用保留 pref/无 handle”的边界残留；5 个 Round-1 P3 中 4 个已闭环/部分闭环；2M 帧 fuzz + 4,000 步随机状态 + netns 真内核 E2E 未发现内存安全、哈希/流生命周期或 `pref_owner` 同步错误；`run_capture` 的超时/reap/drain/SIGPIPE、`POLLERR`/ifindex 重建、`PACKET_OUTGOING`、grace/去重、clsact 自愈、配置解析、syslog 真实 PID/级别等均经实测验证。**没有 P0/P1**。
**但**新代码引入 2 个需在发布前或紧随其后修复的 P2 条件缺陷（grace 旧信号覆盖 fresh → 指向缺失 AP 30s；roam del 失败每帧重试 → fork 风暴），以及 5 个 P3（reconcile 误清/退避、unlock 守卫一次性/7–8s 循环与配置语义、`--version` 锁冲突、关机 48×3s 预算、无 handle 残留）。这些均需特定条件（单 AP reload/漫游+信号差；持久非容忍 tc 错误+漫游；tc 慢/挂；用户占用 200–247 或 `collapse_mbps>180`；守护运行中查版本），默认稳态路径不受影响。
**建议修复顺序**：1) N-P2-1（grace 去重 fresh 优先，改动 1 处 `add_newsta`/结转逻辑）；2) N-P2-2（handle_frame roam 重试节流 + 注释）；3) N-P3-4（cleanup 总预算/stopping 短路/fallback 限制）；4) N-P3-1（clsact 三态/File exists 视为存在）；5) N-P3-2（守卫重武装与 `collapse_mbps<=UNLOCK_MBPS` 校验）；6) N-P3-3（`--version` 提前解析）；7) N-P3-5（handle 或 key 校验）；P4 择机。若发布窗口极紧，至少先修 N-P2-1/N-P2-2 与 N-P3-4，其余可列入 M6.1；在此前提下结论为 GO-with-fixes（不建议为这些条件边界推迟当前刷机；但 N-P2-1/N-P2-2 不应带入下一个正式版）。

VERDICT: GO-with-fixes
ROUND1_CLOSURE: 已闭环 11/22（P1-1、P2-1、P2-2、P2-3、P2-4、P3-3、P3-4、P3-6、P3-7、P4-1、P4-7）；部分闭环 10/22（P2-5、P3-1、P3-2、P3-5、P4-2、P4-3、P4-5、P4-6、P4-8、P4-9）；未闭环 1/22（P4-4 纯优化）。Round-1 的 P1=1 与 P2=5 主项：P1-1/P2-1/P2-2/P2-3/P2-4 已闭环，P2-5 部分闭环（仅剩外部占用 200–247 的同 pref 同协议无 handle 连带删除）。runtime：P2-1 闭环（新 unlock 语义风险 N-P3-2）、P3-2/P3-3 闭环、P3-1/P4-2 部分改善、P4-1 闭环。
NEW_ISSUES: P0=0 P1=0 P2=2 P3=5 P4=6

### 新问题汇总清单（13 条）
| 编号 | 级别 | 标题 | 关键证据 |
|---|---|---|---|
| N-P2-1 | P2 | grace 旧 AP/旧强信号覆盖 fresh 数据 → `sta_ap`/`f.ap`/redirect 指向已不在 `iw dev` 的 AP，最长 ~30–40s 错误转发 | H1b.6/H1b.7（`sta_ap=phy0`, `redir=phy0`, `ap_list=[phy1,phy0]`） |
| N-P2-2 | P2 | roam `del` 失败后 `handle_frame` 每帧重试 `delete_rule` → 每包一次 tc fork/wait 风暴（AF_PACKET tap 先于 ingress tc，已装流帧仍进 handle_frame） | H2b.1：200 帧 → 200 次 tc del；内核 `dev.c:6006-6032,4458-4475` |
| N-P3-1 | P3 | `tc qdisc show` 失败被当 clsact 缺失 + `qdisc add` File exists 被当失败 → reconcile 清空全部 installed/pref_owner、无谓 del+add、持续故障下 300s 退避 | H3.17/H3.18 |
| N-P3-2 | P3 | unlock 后 `rate_peak=0`+首样本跨冷却空档：守卫一次性失效（低速留硬件）或 ~7–8s eject/unlock/reinstall 循环；`collapse_mbps>180` 语义矛盾 | H1.6（peak 136 不触发）；H2（7s 周期，35s 5 eject）；H3（collapse=250 时 8s 周期） |
| N-P3-3 | P3 | `--version` 在守护运行（锁被占）时 rc=1 且无输出（flock 先于参数解析）；同时 O_CREAT 锁文件 | C2/C9；`:1687-1691` vs `:1731-1747` |
| N-P3-4 | P3 | 关机清理最坏 48×3s≈150s、无全局 deadline、stopping 已在进入时不短路；慢 tc 250ms 即 12.3s > procd 10s（P3-1 修复不完整） | slowbin：12,265ms/51 次；挂起 12s 仅 4 次；T3g 等满 3s |
| N-P3-5 | P3 | P2-5 残留：无 handle，同 pref 外部同协议规则被 del 连带删；reconcile 只按 pref 不校验 key/redirect；sweep/stray 裸 pref；外部 ipv6 占 pref 可致 20s/300s 退避 | H3.5（db201 2→0）、H3.4、H3.7–H3.10、H4.2 |
| N-P4-1 | P4 | `run_capture` 在 0/1/2 同时缺 ≥2 个时管道写端被 `dup2` 覆盖 → 空输出 rc=0（4 组合）；附 timeout 返回 137 与注释 -1 不符、未处理 POLLNVAL | T4 masks 0x3/0x5/0x6/0x7；T3a/T3g |
| N-P4-2 | P4 | syslog（musl 静态、阻塞 SOCK_DGRAM）在 logd 不消费时可阻塞 `send`；无 fd 泄漏、可重连、启动缺失可恢复 | musl `syslog.c:52-56,80-112`；`:143-152,1684` |
| N-P4-3 | P4 | `clsact_owned=0` 且 clsact 空时仍会 `qdisc del` 删预存 clsact；与外部加 filter 存在竞态；owned=0+48 规则 53 次 tc | H4.6/H4.9（`clsact=0 del_calls=1`）；H4.8 |
| N-P4-4 | P4 | 空位置参数 `""` 被当 `min_tcp=0`（无警告）；未知 `-x` 静默忽略 | C7（`arg '' → min_tcp=0`） |
| N-P4-5 | P4 | 8 AP 满时 fresh 占满 `merged_n`，旧/grace AP 立即丢失无 30s 宽限（满 8 AP 边界重现 P2-1 局部） | `:551-569` 代码路径 |
| N-P4-6 | P4 | roam del 失败经 TTL 重试成功后，重装可能先用旧 `f.ap`；真实内核下一帧即修正，仅 1 包误 redirect + ~200ms 空窗 | H2.4/H2.6；H2b 内核 tap 依据 |

**备注**：N-P3-4/N-P3-5/N-P4-1/N-P4-6 分别为 Round-1 P3-1/P2-5/P4-6/P4-2 的残留或修复引入边界，已在 `ROUND1_CLOSURE` 标为“部分闭环”；如按“严格新引入”口径只计其余 9 条，则 NEW_ISSUES 为 P0=0 P1=0 P2=2 P3=3 P4=4。
