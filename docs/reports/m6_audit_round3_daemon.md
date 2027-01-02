# M6 `x3-offloadd` v6.5 独立守护进程 C 复审（Round-3 复验）

状态: COMPLETE | 复审员: audit3-daemon（独立守护 C 复审 Round-3，只读复验 v6.5） | **VERDICT: NO-GO**（阻塞：1×P1 + 2×P2；其余为 P3/P4 残留，见文末）
**NEW_ISSUES（本轮，含修复回归/残留）: P0=0 P1=1 P2=2 P3=0 P4=5**；**R1/R2 已登记仍成立的残留: P3=3、P4=5**（详见 §7 汇总）。
**R2 13 项复核: 10 项完全闭环、2 项部分闭环（N-P2-1 残留 R3-P2-2；N-P4-5 引入 R3-P1-1 回归）、1 项按双方接受不改（N-P4-2 syslog）**。

> 一句话：v6.5 把 R2 的 P2/P3/P4 修复基本落到了代码，实测其主路径均有效（grace fresh 优先、roam 每帧重试风暴消失、clsact 三态、12s 守卫驻留/预置 peak、`--version` 锁前、关机 3s 预算/二次信号、handle 精确删、fd 16 组合、argv 溢出、空参数/未知选项、8+8 grace 等全部按设计工作）；但 **N-P4-5 的 `MAX_APS` 改造漏改 `ap_miss[8]`/`merged_miss[8]`，在 ≥9 个合并 AP（9 个 AP 接口，或 8 个 AP 中一个被替换/重命名、旧 AP 仍在 grace）时触发栈/全局越界写（ASan/UBSan 实测）→ 1×P1**；另有 **handle 方案对“旧版本无 handle 残留/外部占用 200–247”没有清理与 pref 跳过机制，可永久阻塞新流卸载 → 1×P2**；N-P2-1 的 grace 路径已修，但 **dump 失败结转仍用 `from_grace=false`，旧 AP 强信号仍可覆盖 fresh 数据 → 1×P2 残留**。修掉 P1（2 行）与 P2（小改）后可转 GO。

## 0. 基线核验与只读边界

- 被审源码：`/tmp/m3k/x3-offloadd.c`，实测 **2,083 行 / 63,316 B / SHA-256 `0cf627013414ffe1b0e674d332c807e870d4ae3dc2275e620f544499bdd7748e`**（与任务书及 `<workspace>/x3-owrt/out/build/x3-offloadd.c`、`/tmp/m6plan/x3-offloadd.c.v65` 一致）。
- 二进制（只读对照）：`m3-work/m6-rootfs/usr/sbin/x3-offloadd` 实测 `b935efefe2b8768b94b4c8e2d27c694c0a9e7410206cff4b7edfcae9688dbeb3`（与任务书一致；本机无 ARM/qemu，不复跑二进制，仅源码+宿主 harness+只读真机证据）。
- 配置：`out/build/x3-offloadd.conf` / `m6-rootfs/etc/x3-offloadd.conf` 均 `c8f141602dce203b356ebcc295d9b8c4d9c066c8fe7d786380fd5f94b40caf2c`；7 项值不变，`collapse_mbps` 注释/校验改为 10..179（源码 `:1903` `iv >= 10 && iv < UNLOCK_MBPS`，注释行一致）。
- 真机只读证据：`x3-owrt/reports/raw/m6_4_verify.txt`（2027-01-02 15:14 起）：安装二进制 sha `b935…`、`x3-offloadd --version`=`x3-offloadd 6.5`、`tc filter show` 实抓 `filter protocol ip pref 200 flower chain 0 handle 0x100 … in_hw … action mirred egress redirect dev phy1-ap0 …`、`rate-low: 192.168.1.15->192.168.1.143 ap=phy1-ap0 rate 0 Mbps (< 120 Mbps for 3 s, peak 1111) -> del rule` + `del pref=200 (rate-low guard)`、`fw4 reload` 前后 `tc_rule=1` 保持、`aps: phy1-ap0`→`phy1-ap0,phy0-ap0`、daemon.info 真 PID/`start v6.5`、`state … kdrop=…`。**注意**：该文件末尾 `POSTCHECK FAIL (39/41)`（非守护范围，留给 lead/对应审计员核对；不影响本轮守护结论）。
- 只读边界：未修改 `/tmp/m3k/`、`<vol1>/…`；未 ssh/adb 真机。所有副本、mock、harness、E2E 均在 `/tmp/audit3_daemon_work/v65/`；报告写入 `/tmp/m6audit_r3/daemon.md`。v6.4 的 harness/证据（`/tmp/audit3_daemon_work/` 根目录）保留未动。

## 1. 复审方法与本轮产物（均在 `/tmp/audit3_daemon_work/v65/`）

1. 逐行审读 v6.5 全源码（2,083 行）+ 对照 v6.4 diff（`v64_to_v65.diff`，1,083 行）；对每项整改核对实现与副作用。
2. 宿主 gcc `-O2 -static -Wall -Wextra -Wshadow -Wconversion -Wformat-truncation=2` 与 `-Os` 编译：仅既有 8 处 `-Wsign-conversion` + `delete_rule` `prefs[8]` 的 `-Wformat-truncation`（`warn_strict.txt`/`warn_os.txt`）；**编译器不会报告 `ap_miss`/`merged_miss` 的数组尺寸不匹配**（见 P1）。
3. 复用/改造 v6.4 harness（均带 ASan+UBSan+LSan）：`test_run_capture_v65.c`（T1–T6：真实 fork/exec/超时/清理预算/二次信号/fd 16 组合/argv 溢出）、`harness_state_v65.c`（H1–H6 + H1b/H1c/H2b：AP 宽限、grace/dump-fail 去重、roam、handle/外部规则、reconcile 三态、cleanup/sweep、ipv6、setup）、`harness_rate_v65.c`（H0–H5：rate-low/12s 驻留/unlock/配置交互/del 失败）、`harness_stress_v65.c`（4,000 步随机 + 外部无 handle 规则 + 故障注入）、`test_cli_lock_v65.c`（C1–C9：版本/锁/配置/CLI/`--help`）、`fuzz_parser_v65.c`（2,000,000 帧）、`netns/`（真内核 veth + fake tc/iw E2E）、`slowbin/`（慢/挂 tc 下 cleanup 预算实测）、`harness_aps_v65.c` / `harness_aps8_v65.c`（**P1 复现**）、`harness_aps_fixed.c` / `harness_aps_fixed2.c`（2 行修复验证）。
4. 真实内核 tc 语义实验（`tc_exp.sh` / `tc_exp_out.txt`，`unshare -Urn` + 真 `tc` 6.1 + 内核 6.18.18）：验证 handle/key/protocol 冲突与按 handle 精确删除语义（宿主 tc 文本与目标 libnl-tiny 不同，只取内核头/行为结论；目标文本按 R1 真机/反编译资料）。

## 2. R2 13 项 + R1 部分项逐项复核

### 2.1 R2 的 13 项 NEW

| R2 编号 | 问题 | v6.5 状态 | v6.5 实现/证据 |
|---|---|---|---|
| N-P2-1 [P2] | grace 旧 AP 强信号压过 fresh | **部分闭环**（grace 已修；dump-fail 路径仍复现 → R3-P2-2） | `:517-548` `add_newsta(..., from_grace)`；`:670` 缺失 AP 结转 true；`:683` dump 失败结转 **false**；`:698`/`:721` fresh false。H1b.6/H1b.7 实测：`phy0(-40)` 消失、fresh `phy1(-60)` → `sta_ap=phy1`、`f.ap=phy1`、`redir=phy1`、`owner=1`、不变量通过；后续 grace 周期稳定 phy1（H1b.8–11）。**但 H1c.1/H1c.2**：phy0 的 `station dump` 失败（AP 仍在 `iw dev`）时，旧 phy0(-40) 以 `from_grace=false` 结转，压过 fresh phy1(-60) → `sta_ap=phy0`、`redir=phy0` 持续复现（见 R3-P2-2） |
| N-P2-2 [P2] | roam del 失败每帧重试 → tc fork 风暴 | **已闭环** | `:1045-1055`：`if (!f->delfail || t >= f->exp) delete_rule(...); if (f->installed) return 1;`；`:1024-1026` 注释已改。H2b.1：200 帧@t=1101 → **1 次** tc del（旧 200）；H2b.2：t=1102（<exp）200 帧 → 0；H2b.3：t=1103（==exp）200 帧 → **1 次** 重试、exp→1105；不变量保持；TTL 共用 `exp=t+2` 无冲突（H2.3 重试成功后正常清 owner/DB；tick 的 `t>=exp` TTL 删除只多一次等价重试，见 §4①） |
| N-P3-1 [P3] | qdisc show 失败误清状态 | **已闭环** | `:1334-1350` `clsact_present` 三态（1/0/-1）；`:1355-1374` `ensure_clsact`（File exists→1；p<0→-1；成功重建 owned=1）；`:1386-1390` reconcile `ec<0` 直接 return；H3.20：show 失败 → 状态完全不变（`inst=1 pref=200 own=1 ours=1 qadd=0`）；H3.22：show 报 absent + add `File exists` → `ensure=1`、状态不变（旧版此场景会清空）；H3.17/18 真正 clsact 丢失路径仍正确清空并重建装回；H3.21 下一轮 reconcile 无 churn |
| N-P3-2 [P3] | unlock 后守卫一次性/7–8s 循环/配置倒挂 | **已闭环**（残留为设计内驻留周期，见 §4②） | `:851-863` `was_guard` 重装分支：`guard_rearm_until=t+12`、`rate_peak=280`、`no_offload_until=0`、`was_guard=false`、重置 `sta[si].rx_ts/rx_bytes`；`:1304-1307` 触发条件加 `t >= guard_rearm_until`；`:1313-1318` 触发置 `was_guard=true`；`:1903` `collapse_mbps` 10..179；conf 注释 10..179。H1.5/H1.6：重装 seed 280/rearm=1020，8Mbps 低速到 t=1019 不 eject；H1.7：t=1020 仍低速 → eject（**不再低速留硬件**）；H2：循环从 7s 变 **14s**（12s 驻留+2s unlock，3 eject/3 reinstall，间隔 min=max=14s）；H3（collapse=170、150Mbps<180 不解锁）：60s 冷却+12s 驻留=**72s** 周期（eject 3006/3078，reinstall 3066/3138）；H4：无恢复 60s 保持、到期后 `was_guard` 重装再驻留 12s；H5：del 失败经 TTL 清理后再解锁重装仍走 `was_guard`（rearm=5023） |
| N-P3-3 [P3] | `--version` 锁被占时不可用 | **已闭环** | `:1855-1860` 在 openlog/lock/配置前扫描 argv `--version` → printf + return 0；`:1865-1870` 锁失败 stderr 提示；C1：无锁 rc=0/`x3-offloadd 6.5`/无锁文件、无 tc/insmod；C2：**持锁时 rc=0 + 版本输出**（旧 rc=1 空输出）；C8 `5 --version` 正常；C9：`--version` 不创建锁文件（stat 不存在）；真机证据 `x3-offloadd 6.5`（m6_4_verify.txt:23） |
| N-P3-4 [P3] | 关机 48×3s≈150s / stopping 进入不短路 | **已闭环**（边界取舍见 R3-P4-1） | `:120-122` `sig_count`/`in_cleanup`/`cmd_timeout_ms`；`:278-279` `stopping && !in_cleanup` 入口返回 -1；`:337-376` 清理 deadline/sig_count>=2/POLLNVAL；`:408-420` waitpid ≤500ms；`:1787-1810` cleanup：3s 总预算、`cmd_timeout=800`、`in_cleanup=1`、sweep(deadline)、仅 owned 时 qdisc del；`:1812-1817` `on_sig` `sig_count++`。T3g：stopping=1 入口立即 -1（0ms）；T6a：cleanup deadline 300ms → 302ms；T6b：cmd_timeout 800ms → 804ms；T6c：sig_count=2 → 3ms；T6d：sig_count=1 短命令仍成功；slowbin：慢 250ms tc → cleanup **3002ms**（旧 12265ms/12s 后未完）、12/48 del；挂起 tc → **3002ms**（旧 ~147s 推算）/4 次调用；F 无 owner 挂起 → 803ms；C sig_count=2 → 3ms/0 调用。**均 < procd 10s，无 SIGKILL 残留风险**（但慢 tc 下只删 12/48 → R3-P4-1） |
| N-P3-5 [P3] | 无 handle 外部同 pref 连带删 | **已闭环**（外部不误删；但引入 R3-P2-1） | `:113` `handle_for_pref`；`:807-815` add 带 `handle 0x100+(pref-200)`；`:886-888` del 带 protocol+pref+handle+flower；`:825-828` 失败重试只删自有 handle；`:1427-1453` reconcile 仅统计 `handle==hfp(pref)` 行；`:1459-1482` orphan 只删自有 handle；`:1687-1763` sweep 只删自有 handle；H3.3：外部无 handle 规则@230 reconcile 后保留（旧版会删）；H3.5：同 pref 201 外部 ip 规则在 TTL 删除后**保留**（`db201=1`，旧版会一起删）；H6.5：setup sweep 删自有 201/207、保留外部 205；H4.1/H4.6/H4.10：sweep/cleanup 只删自有 handle；真机证据 `handle 0x100` + lead loopback `pref 99` 外部保留/`del pref 99 handle 0x65 flower` 只删自有；内核实验 `tc_exp_out.txt` E7/E8/E12 证实按 handle 精确删。**但**：旧版本无 handle 残留（0x1…）既不被清除也不被跳过 → R3-P2-1 |
| N-P4-1 [P4] | fd 0/1/2 缺 ≥2 个仍丢输出 | **已闭环** | `:281` `pipe2(O_CLOEXEC)`；`:288-314` 子进程先 `F_DUPFD_CLOEXEC≥10` 搬 wp/dn、关原 pipe fds、再 dup2；`:372-375` POLLNVAL；`:429-430` `timed_out/io_err` → -1。T4 8 掩码×2 目标 **16/16 PASS**；T6f 全关时 stdin=/dev/null（read EOF）+ stdout 捕获正常；T2/T3 全部边界不变；无 fd 泄漏/僵尸；T3a timeout 返回 **-1**（与注释一致） |
| N-P4-2 [P4] | syslog 阻塞 | **按双方接受不改**（复核结论不变） | `:143-152`/`:1862` 保持 musl syslog（LOG_PID|LOG_NDELAY）；复核 musl 1.2.6 源：无 fd 泄漏、可重连、LOG_CONS 未设；仅 logd 停读时阻塞 send。按 R2 “可接受”结论，本轮不计缺陷（若 lead 需非阻塞可另改） |
| N-P4-3 [P4] | owned=0 空 clsact 被删 | **已闭环** | `:1800-1803` `if (clsact_owned && now<dl && sig<2)` qdisc del；`:1777-1778` owned 只在 setup `rc==0` 置 1（File exists 不置）；`:1366-1372` ensure 重建才置 owned=1；H4.3：owned=0 空 clsact 保留；H4.2/H4.4 外部 filter 保留；H4.6 owned=0 48 规则 cleanup 49 次 tc、clsact 保留；真机 fw4 reload 规则保留（非此路径） |
| N-P4-4 [P4] | 空位置参数→min_tcp=0；未知 -x 静默 | **已闭环** | `:1920-1929` `end != argv[i]` 拒绝空串并 warning+stderr；`:1916-1918` 未知 `-x` 记日志+stderr；`:1913-1915` `--help`；C7：`''`→min_tcp=1、`-x`→1、`--help`（无锁）rc=0 输出 Usage；C5 ERANGE/49/abc 仍忽略 |
| N-P4-5 [P4] | 8 AP 满时 grace 被挤掉 | **部分闭环（引入 P1 回归）** | `:72` `MAX_APS 16`、`:114` `ap_list[MAX_APS]`、`:617-619` `new_aps/merged[MAX_APS]`、`:643/648` 合并上限 16、`:551` build_aps 16；**但 `:115 ap_miss[8]` 与 `:620 merged_miss[8]` 未改** → ≥9 合并 AP 时栈/全局越界 → **R3-P1-1**；用 2 行修复的测试副本验证 8 fresh+8 grace = 16/16、ap_miss[8..15]=1、grace 正常到期（`harness_aps_fixed2`，ASan 干净） |
| N-P4-6 [P4] | 重装先用旧 ap | **已闭环** | `:792-796` `install_rule` 开头 `cur_ap=sta_ap(f->dmac); if(cur_ap) snprintf(f->ap,...)`；H2.4：roam del 失败 TTL 重试成功后 t=1013 重装即 redirect **phy1**、`f.ap=phy1`（旧版 redirect phy0）；H2.6 无 churn；不变量通过 |

### 2.2 R1 22 项与 runtime 残留（R2 已记“部分/未闭环”者）

| R1 项 | R2 状态 | v6.5 残留核对 |
|---|---|---|
| P2-5 [P2] | 部分（无 handle 连带删） | **已闭环**（外部 handleless 规则保留、按 handle 精确删；见 N-P3-5 行）；残留转为 **R3-P2-1**（旧版本残留/冲突 pref 不跳过） |
| P3-1 [P3] | 部分（关机预算） | **已闭环**（3s 预算+二次信号；慢 tc 下截断见 R3-P4-1） |
| P3-2 [P3] | 部分（owned=1 qdisc del 删用户 filter；cleanup 次数） | **仍部分成立**：cleanup 次数已优（48 规则 owned=0：49 次 tc；owned=1：50 次；旧 96+；setup 3 tc）；**owned=1 时 `qdisc del` 仍连带删除用户后加的 pref 50 ingress / egress 60 等外部 filter**（H4.4：`db50=0 db60=0`）——R1 P3-2 的该子项未改，仍为 P3 残留（注明是“本守护创建的 clsact”语义） |
| P3-5 [P3] | 部分（TTL 同批；重复 TTL 检查） | **部分**：双处 TTL 检查已在 v6.4 去重；v6.5 抖动从 `idx&3`（0..3s）改为 `(idx-flow)%7`（0..6s，7 桶，`:865`），同批 48 流仍约 7 条/秒集中 del+add（未 in-place 续期）；仍为 P3 残留（改善但未消除） |
| P4-3 [P4] | 部分（diag 洪泛/上下文） | **部分**：diag 仍聚合为每 AP 一行 + `ap=`；`rate-low` 行仍只有 `sip->dip ap=… rate…`，**仍缺端口/STA MAC**（`:1310-1312`）；diag=1 仍每 AP 每秒 iw；P4 残留 |
| P4-4 [P4] | 未闭环（纯优化） | **未闭环**：`flow_evict_one`/`flow_alloc` O(2048)、`sta_ap`/`sta_index_by_mac` O(nsta) 未变；rate_check 预计算仍在。纯优化项，无功能影响 |
| P4-5 [P4] | 部分（MAX_STA/AP 上限） | **部分**：`MAX_STA=256` 未变；`ap_list` 上限提到 16 但漏改 `ap_miss/merged_miss`（R3-P1-1）；`MAX_STA` 截断告警保留 |
| P4-6 [P4] | 部分（fd 别名/prefs[8]/argv） | **部分**：fd 别名已完全修复（T4 16/16）、argv 溢出改返回 -1（T6e）、`run_tc` 不再静默截断；**`delete_rule` 的 `char prefs[8]` 仍触发 `-Wformat-truncation`**（`:883-884`）；`run_tc(nargs>=47)` 提前返回未清 `err`（T6e `err='UNINIT'`，当前调用最大 36 参数，不可达）；`argv` 静默截断风险消除 |
| P4-8 [P4] | 部分（日志/计数） | **部分**：启动仍先 `aps: …` 再 `start … aps=…` 双行；`n_full` 仍混用 pref 满/流表满；`install_rule` 第 3 次失败仍 `backoff`+`failed` 双行（`:838-843`）；`pkts` 仍 uint32；state 日志 kdrop 仍为 120s 区间值（PACKET_STATISTICS 清零语义） |
| P4-9 [P4] | 部分 | **基本闭环**：`flow_release` 查 used；`flow_unlink` 命中后 `chain=-1`（`:224-232`，`:229`）；tick 注释改为 “retry on next STA refresh”（`:1634/1640`）；`flow_unlink` 未命中仍静默（防御性小项） |
| P4-1/P4-2/P4-7/P3-3/P3-4/P3-6/P3-7/P4-1.. 其余 | 已闭环 | 复核无回归：`delfail` 各清点保持；roam 保留旧 ap 逻辑在（失败期间一致，成功后由 cur_ap/帧路径纠正）；TTL/GC/预计算/ipv6 参数/syslog 真 PID/`kdrop`/EtherType 顺序等均保持；P4-2 的“删除失败时 f.ap 与内核一致”仍成立（H2.1） |
| runtime P2-1 [P2] | 闭环（cooldown 300s 锁死） | **已闭环**：`cooldown_secs` 60 + unlock + 12s rearm；H1/H2/H3/H4/H5；真机 rate-low/unlock 路径真机证据见 m6_4_verify（rate-low del）；低速驻留/循环边界见 §4②，属设计行为 |
| runtime P3-1 [P3] | 部分（diag 全 AP fork/日志） | **部分**（未再改）：diag=1 仍每秒全 AP `iw` + 每 AP 一行 `diag: ap=…`（2 AP≈2 行/s）；换 `daemon.info` 已降级；配置注释有警告。可接受调试开关，P3 残留 |
| runtime P3-2/P3-3 [P3] | 闭环 | 保持闭环（AP 选择/直 execv；syslog `daemon.info`/真 PID）；复核 `:1180-1204`、`:416-426` 未变 |
| runtime P4-1 [P4] | 闭环 | `log_aps_if_changed` 仍在（`:1604-1619`）；启动重复一行（P4-8） |
| runtime P4-2 [P4] | 部分改善 | cleanup 子进程大幅减少（48 规则 49/50 次 vs 旧 96+；setup 3 次 vs 旧 52）；procd restart 异步/`pidof` pre-exec 窗口本质仍在；**注意**：owned=1 慢 tc 下 qdisc del 可能被预算跳过（R3-P4-1） |


## 3. 本轮新发现问题（R3，按严重度；文件行号指 `/tmp/m3k/x3-offloadd.c` v6.5）

### [P1] R3-P1-1 `MAX_APS` 扩到 16 但 `ap_miss[8]`/`merged_miss[8]` 未同步 → ≥9 个合并 AP 时栈缓冲溢出 + 全局越界写（新引入回归）
- **文件:行号**：`:72`（`#define MAX_APS 16`）、`:114`（`ap_list[MAX_APS]`）、**`:115`（`static int ap_miss[8];`）**、`:617-619`（`new_aps/merged[MAX_APS]`）、**`:620`（`int merged_miss[8];`）**、`:643-647`（fresh 循环 `merged_miss[merged_n] = 0`，`merged_n` 可到 15）、`:648-657`（旧/grace 循环 `ap_miss[i]` 读 i 可到 15、`merged_miss[merged_n] = ap_miss[i] + 1` 写可到 15）、`:658-660`（`memcpy(ap_miss, merged_miss, sizeof(int)*merged_n)`，merged_n 可达 16 → 向 8 元素全局数组写 64 字节）。
- **问题**：N-P4-5 把 AP 数组从 8 扩到 `MAX_APS 16`（8 fresh + 8 grace），但 `ap_miss`（全局）与 `merged_miss`（`refresh_sta` 栈）仍为 8。只要 **fresh + grace 合并数 ≥ 9** 就发生：
  1. `merged_miss[8..15]` 的**栈越界写**（覆盖 `refresh_sta` 栈帧内相邻对象；`-Os` 下无 ASan 时为静默内存破坏，可能破坏 `merged`/`newsta`/保存寄存器 → 崩溃或 AP/STA 表异常）；
  2. `memcpy(ap_miss, merged_miss, 4*merged_n)` 的**全局越界写**（越过 `ap_miss[8]` 写 `warn_ap_cap/warn_sta_cap/n_aps/sta_ts/log_ts/rec_ts/rate_ts/last_tick_ms` 等；随后 `n_aps=merged_n` 只恢复 `n_aps`，`sta_ts/log_ts/rec_ts/rate_ts/last_tick_ms` 被 AP miss 计数污染 → 定时器异常）；
  3. 后续刷新 `ap_miss[i]`（i 到 15）**越界读**相邻全局（如把 `n_aps/sta_ts` 当 miss 计数）。
- **触发条件（均非“9 个 AP 同时在线”才触发）**：
  - **8 个 AP 配置 + 1 个 AP 被替换/重命名**：旧 8 个 AP 中 1 个从 `iw dev` 消失（进入 grace）而新扫描出现 8 个 fresh（7 个旧的 + 1 个新名字）→ fresh 8 + grace 1 = merged_n=9 → 在旧/grace 循环第一次写 `merged_miss[8]` 时溢出（`harness_aps8_v65` 实测，见证据）。
  - **9 个及以上 AP 接口**（`build_aps` 现支持到 16）：fresh 循环 `j=8` 写 `merged_miss[8]`（`harness_aps_v65 9` 实测）。
  - 8 个 AP 且其中 1 个暂缺（fresh 7 + grace 1 = 8）安全；16 个 AP 全 fresh 在未修复版同样溢出（`merged_miss[8..15]`）。
  - 真机当前只开 2 个 AP（guest SSID disabled；`m6_4_verify.txt` `aps: phy1-ap0,phy0-ap0`），**现网配置不触发**；但 `MAX_APS=16` 是本轮为“8 fresh + 8 grace”专门新增的能力，9 即越界，属于新功能的直接缺陷。
- **证据（ASan+UBSan）**：
  - `harness_aps_v65 9`（9 fresh AP）：`state_copy_v65.c:647`（对应源 `:645`）`runtime error: index 8 out of bounds for type 'int [8]'` + `AddressSanitizer: stack-buffer-overflow WRITE of size 4`（`aps9_err.txt`）。
  - `harness_aps_v65 grace`（8 fresh + 1 grace）：`state_copy_v65.c:657`（源 `:655`）`runtime error: index 8 out of bounds` + `stack-buffer-overflow`（`aps_grace_err.txt`）。
  - `harness_aps8_v65`（**8 AP、ap7 被 newap7 替换**）：同一 `:657` stack-buffer-overflow（`aps8rep_err.txt`）。
  - 对照：`harness_aps_v65 8`（8 fresh）无错误；`harness_aps_fixed2`（**仅把 `ap_miss`/`merged_miss` 改成 `MAX_APS` 的测试副本**）在 8 fresh+8 grace（16/16 STA）、多轮刷新、安装流+`rate_check`+`tick` 下 ASan/UBSan 全干净（`aps_fixed2_out.txt`/`aps_fixed2_err.txt` 空）。
- **修复建议（2 行）**：`:115` → `static int ap_miss[MAX_APS];`；`:620` → `int merged_miss[MAX_APS];`。可选防御：`merged_n` 已有 `< MAX_APS` 约束；再加 `_Static_assert` 或把 `ap_miss` 定义为 `[MAX_APS]` 并用 `sizeof(ap_miss)/sizeof(ap_miss[0])` 做界限。修完用 9 fresh / 8+1 grace / 16 AP 场景 ASan 或真机 ≥8 AP 验证。

### [P2] R3-P2-1 handle 方案下的“脏状态/外部占用 200–247”：旧版无 handle 残留永不被清理；被占/冲突的 pref 不会被 `alloc_pref` 跳过 → 流在最低空闲 pref 上永久重试（20s→300s 退避），其余 47 个 pref 闲置
- **文件:行号**：`:246-252`（`alloc_pref` 始终从 200 起取最低空闲）、`:807-844`（`install_rule` 固定用 `alloc_pref` 的 pref；失败后只删 `handle_for_pref(pref)` 再重试，失败 3 次后 `FULL_RETRY_AFTER=300`）、`:1427-1516`（`reconcile` 只识别 `handle==hfp(pref)` 的“自有”规则；外部/旧版 handle 一律忽略；`own` 存在时不会换 pref）、`:1692-1763`（`sweep_prefs` 同理；`:1727-1738` listing 失败时只按 `pref_owner` 删，启动时 `pref_owner` 为空 → 不删任何规则）、`:1765-1785`（setup 调用 `sweep_prefs(now+10s)`）。
- **问题（分三点，均由 handle/“不动外部”新策略产生）**：
  1. **旧版本无 handle 残留不被清理**：v6.4/M5 的规则安装**不带 handle**，内核自动分配 `0x1,0x2…`（真实内核实验 E1：无 handle 规则显示 `handle 0x1`）。v6.5 的 `sweep_prefs`/`reconcile`/`delete_rule` 只认 `0x100..0x12f`，因此升级/异常后遗留的旧版规则既不被删，也不被识别为“自有”。正常 `init stop`/重启/刷机会清掉（v6.4 cleanup 裸 pref / reboot 清 qdisc），但以下“脏状态”会留下：旧进程 SIGKILL/OOM/崩溃、手动换二进制后 `kill -9`、旧 cleanup 被中断/超时、或从 v6.4 之前版本遗留在 200–247 的规则。它们会：占住 pref；若同 5 元组则新规则 add 得 `EEXIST`（实验 E3/E4：同 key 即使换 handle 也 `File exists`）→ 新流永远装不上（每 300s 重试）；若不同协议则新流在该 pref 永远 `Protocol mismatch`（E10）；不同 key 同协议则可共存（E2）但旧规则可能先匹配（同 pref 下旧规则仍在，若其 5 元组命中会继续 redirect 到旧 AP）。
  2. **被占 pref 永不跳过 → 仅是“一个”外部/遗留规则即可阻塞“全部”新流**：`alloc_pref` 每次返回最低空闲 pref（通常 200）。若 pref 200 上存在**外部/遗留的 ipv6 规则**（实验 E10：`Protocol mismatch`）、**`protocol all` 的 u32**（`tc_exp2`：`Protocol mismatch`）或**同 `protocol ip` 的 u32**（`tc_exp3`：`Specified filter kind does not match existing one`）等，任何 IPv4 新流 add 都失败，`install_rule` 重试后仍失败；`pref_owner[0]` 始终 0，下一流仍选 200 → **全部 IPv4 卸载停摆**，而 201..247 全空闲（H3.8–H3.11：`tries=1→2→3→reset 0, next=+300`，`201..247 unused`）。`reconcile` 不再把外部规则当 stray 删（这是 N-P3-5 的修复目标），但也没有“跳过被占 pref”的机制 → 永久阻塞。外部 ipv6 规则只需放在 pref 200（最低）；外部 ip 规则若与新流**同 key**（H3.12–3.14）则只阻塞该 5 元组（同样 300s 循环）；不同 key 的外部 ip 规则可共存（H3.4/3.5，正常）。
  3. **启动 listing 失败时的兜底弱化**：v6.4 在 `tc filter show` 失败时无条件删 48 个 pref（能清旧版/任意残留）；v6.5 fallback 只删 `pref_owner` 标记的自有 pref，而 setup 时 `pref_owner` 全 0 → **listing 失败时启动 sweep 一条也不删**（H4.11：stale 自有 handle 203 保留；H4.12 下一轮 reconcile 成功 listing 才删；旧版 handleless 则永远不删）。若启动时 listing 只是瞬态失败（如 RTNL 忙），后续 reconcile（≤60s）能清掉自有 handle 的残留；但旧版无 handle 残留不会。
- **证据**：
  - 真实内核（`tc_exp_out.txt` + `tc_exp2_out.txt`/`tc_exp3_out.txt`，kernel 6.18.18 + tc 6.1）：E1 无 handle→`handle 0x1`；E2 同 pref/协议不同 key + `handle 0x100` 可共存；E3/E4 同 key 不同 handle → `File exists`；E5/E6 同 pref 混协议 → `Protocol mismatch`；E7 按 `protocol ip pref 200 handle 0x100 flower` 只删 0x100；E10 pref 220 有 ipv6 时 ip 规则 add 失败；E11 同 handle 不同 key → `Filter already exists`；E12 按 handle 只删自有，外部 0x1 保留；`tc_exp2`：`protocol all` u32@230 使 ip flower add 报 `Protocol mismatch`；`tc_exp3`：`protocol ip` u32@232 使 ip flower add 报 `Specified filter kind does not match existing one`。
  - `harness_state_v65`：H3.7（外部 ipv6@200 时本流被 reconcile 标 vanished、外部保留）；H3.8/H3.9/H3.10/H3.11（每流固定选 200 → 20s、20s、300s 退避循环，`fails=4`，`k_our_count()==0`，201+ 未用）；H3.12–H3.14（外部同 key ip@200 → 同 5 元组永久 EEXIST/退避，外部保留）；H6.4（预存 clsact + 旧版无 handle 201/207 → setup 后 `db201=1 db207=1`，不清理）；H4.11/H4.12（listing 失败时启动 sweep 不删自有 stale 203，reconcile 后可删）。
  - 真机 `m6_4_verify.txt` 只验证了外部规则放在 **pref 99（范围外）** 时保留，未覆盖外部/旧版规则落在 200–247 的情况。
- **影响/定级**：默认干净环境（无外部规则、正常 stop/重启升级）无影响；一旦出现（a）旧版规则脏残留，或（b）外部/第三方在 200–247 放规则（尤其不同协议在低 pref，或同 key），可导致**该 pref 起的所有新流永久无法卸载（仅剩 20s/300s 重试日志）**，且旧规则可能继续错误 redirect。属 N-P3-5 修复方式的直接副作用，定 **P2**（若产品明确“200–247 禁止任何外部规则且升级必干净重启”，可降为 P3；但旧版残留路径仍建议加保护）。
- **修复建议**：
  1. **pref 跳过/拉黑**：`install_rule` 失败时区分原因（`Protocol mismatch`/`Invalid argument`、`File exists` 且我们 handle 不在 listing、`File exists` 且同 handle/同 key）：对 pref 级不可用（协议冲突/外部 handle 占用）设 `pref_bad_until[p] = t + N`（如 60s）；`alloc_pref` 返回下一个非 `pref_bad_until` 且 `pref_owner==0` 的 pref；这样 H3.8 会改试 201 成功。对 `EEXIST` 同 key 冲突也换 pref 尝试（可选），并打印明确日志“pref=200 conflicts with foreign handle 0x1/key; trying next”，不要只重复同 pref。
  2. **旧版残留处理**：启动时（或一次性迁移）对 200–247 内 `handle != hfp(pref)` 的规则：若按旧版特征（无 handle/自动 0x1..；或所有规则都来自旧版）可删除（例如提供 `legacy_cleanup=1` 配置默认开，或检测到“存在 handle==0x1.. 且不存在 0x100.. 的规则”时执行一次裸 pref 清理并记日志）；若坚持“绝不动外部”，至少在**启动日志/reconcile 日志**中明确列出 200–247 内非自有 handle 的 pref（当前完全静默）并文档要求升级前 `stop` 旧守护/重启，同时配合 (1) 跳过。
  3. **启动 listing 失败兜底**：`sweep_prefs` 在 listing 不可用且 `pref_owner` 为空时，可按确定性句柄 `0x100..0x12f` × 48 pref × {ip,ipv6} 删除（只会命中故意占用我们保留 handle 的外部规则；风险极低），或在 setup 失败后短时间内强制 reconcile 重试；至少不要让旧版/自有残留无期限停留。
  4. 文档：明确 200–247 为守护保留、升级建议走 stop/restart（或 reboot）。

### [P2] R3-P2-2（R2 N-P2-1 残留）`station dump` 失败结转用 `from_grace=false`：旧 AP 的强信号仍可压过 fresh AP 数据 → 规则继续指向旧 AP
- **文件:行号**：`:680-684`（`rc != 0 || !sbuf || trunc` 时 `add_newsta(newsta, &nnew, &sta[k], false)`）、`:530-540`（仅 `from_grace==true` 时“已存在同 MAC 直接 return”；false 时按 `s.sig > newsta[i].sig` 替换）。
- **问题**：N-P2-1 的 grace 路径已改为 fresh 优先（H1b.6/7 通过）；但**当旧 AP 仍在 `iw dev` 而它的 `station dump` 失败/截断**时，它沿用上一轮旧 STA 表（带旧 AP 强信号）且 `from_grace=false`。若 STA 实际已漫游到另一个 fresh AP（fresh dump 信号较弱），旧 AP 的 stale 记录仍会以 `sig>` 覆盖 fresh 记录 → `sta_ap`/`f.ap`/redirect 仍指向旧 AP。与 N-P2-1 症状相同；且 dump 失败可能持续（某 AP `iw` 连续失败/超时/截断），窗口不限于 grace 的 30s（可一直持续到信号反转或 dump 恢复）。
- **证据**：H1c（`harness_state_v65`，`hs_out.txt`）：
  - H1c.0：M77 在 phy0（-40），流已装 redirect phy0。
  - 令 phy0 dump 失败（`mock_sta_fail_mask`），fresh phy1 报 M77（-60）；
  - H1c.1：`nsta=1 sta_ap=phy0-ap0 sig=-40 inst=1 redir=phy0-ap0`（stale 压过 fresh）；H1c.2 下一次刷新仍 phy0；不变量正常。
  - 对照 H1.9（仅 phy0 报 M1、phy1 无）：旧 STA 保留、规则保留——行为正确，说明修复应只让 fresh 已报告的 MAC 优先，而非取消结转。
- **修复建议**：`:683` 的 dump 失败结转传 `true`（与 grace 路径一致：若 fresh 已有同 MAC 则让位；若没有则照旧保留旧 STA/规则）。或者新增 `from_stale` 语义：仅在 `newsta` 中不存在该 MAC 时添加。fresh-fresh 的“最强信号”比较不受影响（H1b.1/2 仍成立）。

### [P4] R3-P4-1 cleanup 3s 预算在慢 tc 下会主动截断 48 条删除；`owned=1` 时先逐条 sweep 再 `qdisc del`，预算耗尽后 qdisc del 被跳过 → 明明一次 qdisc del 可清完却留下 36 条
- **文件:行号**：`:1787-1810`（`dl=now+3000`；`sweep_prefs(dl)`；随后 `if (clsact_owned && now_ms() < dl && sig_count < 2) qdisc del`）、`:1739-1762`（sweep 每条 del 前检查 `now>=deadline`）、`:1692-1762`（sweep 先 `filter show` 再逐条 del）。
- **证据（`slowbin/`，假 tc 每条非 show 命令 250ms，`filter show` 即时列出 48 个自有 handle）**：
  - A（owned=0）：`cleanup elapsed=3003 ms calls=13 del=12 qdiscdel=0` → 48 条只删 12，剩 36 条在 clsact；退出 3.0s（不再 12s/147s，不会有 SIGKILL）。
  - B（owned=1）：`elapsed=3002 ms del=12 qdiscdel=0` → 预算在 sweep 用尽，`now_ms() < dl` 为假 → **qdisc del 未执行**；剩 36 条 + qdisc 留着（本可 1 次 qdisc del 清空全部，包括那 12 条）。
  - C（sig_count=2）：`elapsed=3 ms calls=0`（立即中止，正确）。
  - D/E（挂起 tc，`pref_owner` 3 项）：`elapsed=3002 ms calls=4 del=3 qdiscdel=0`；F（无 owner）：`elapsed=803 ms calls=1`（listing 800ms 超时后无 del）。
  - 正常目标 tc（R1 真机实测 ~18–24ms/次；48 次 ≈1.0s；即使 50ms ≈2.4s）在 3s 内可删完；250ms 属 RTNL 严重竞争/慢盘场景。启动 sweep 预算 10s：48×250ms=12s 也会截断（约 40 条），但随后 reconcile（自有 handle）可在 ≤60s 内补齐删除。
- **影响**：慢 tc 下停止守护后残留规则数量比 v6.4“硬撑到 SIGKILL”更多（v6.4 12.3s 时约删 39 条，v6.5 删 12 条）；但 v6.5 能按时退出、不依赖 SIGKILL，且 owned=0 无法用 qdisc del；owned=1 明明可 1 次清空却因顺序未做。定 P4（有界退出的取舍 + 顺序可优化）。
- **修复建议**：`cleanup` 若 `clsact_owned` → **先 `qdisc del`**（一次调用即清除本 qdisc 上全部规则，含自有与外部；语义与现状一致），成功则无需 sweep；若失败/未 owned 再走 sweep。或至少给 qdisc del 预留预算（例如 sweep deadline = dl-1000，留 1s 执行 qdisc del）。sweep 的 `filter show` 失败时 `pbits=3` 会对每个 owned pref 发 ip/ipv6 两次 del（可只按 flow af 发一次，减少一半调用；fallback 路径 `:1735-1736/1747-1761`）。另建议启动 `setup` 的 sweep 预算与 cleanup 共用可配置常量并考虑 48×实际 tc 延迟余量。

### [P4] R3-P4-2 `--help` 仍在 flock 之后：守护运行中 `x3-offloadd --help` 返回 rc=1、stdout 空；无锁运行时还会创建锁文件
- **文件:行号**：`:1855-1860`（`--version` 在 openlog/lock 前扫描）、`:1865-1870`（flock）、`:1913-1915`（`--help` 在锁之后、配置之后处理并返回 0）。
- **证据**：C7（`cli_out.txt`）：`--help`（无锁）→ `rc=0 out='Usage: x3-offloadd [--single] [--diag] ...'`；`--help`（锁被占）→ **`rc=1 out=''`** + stderr `x3-offloadd: another instance is running`。这是 N-P3-3 的同类边界，但 `--help` 是 v6.5 新加选项且未提前处理。
- **修复建议**：把 `--help`（以及可选 `-h`）与 `--version` 一起放在最前面的 argv 扫描里（不碰锁/配置、不创建文件）；或至少在 flock 失败分支前识别 `--help` 打印 usage 返回 0。

### [P4] R3-P4-3 `run_tc(nargs >= 47)` 早退时未清 `err`（调用者可能读到未初始化栈）；当前调用方最大 36 参数，不可达
- **文件:行号**：`:446-447`（`if (nargs >= 47) return -1;`）在 `:453-454` `err[0]=0` 之前。
- **证据**：T6e（`rc_out.txt`）：`run_tc(47, ..., err)` 前把 `err` 填 `"UNINIT"`，返回 -1 后 `err` 仍为 `"UNINIT"`；`run_tc_out`/`run_iw_out` 47 参数路径已正确设置 `*out=NULL/trunc=true` 返回 -1（同测 PASS）。
- **修复建议**：`run_tc` 入口先 `if (err && errlen) err[0]=0;` 再判 nargs；当前 `install_rule` 35 参数、`delete_rule` 12、reconcile/sweep 12，不会触发。

### [P4] R3-P4-4 `sig_count` 为普通 `int` 且在信号处理函数中 `++`（`in_cleanup` 已用 `volatile sig_atomic_t`），形式上非异步信号安全
- **文件:行号**：`:120`（`static int sig_count;`）、`:1812-1817`（`on_sig`：`sig_count++; stopping=1;`）；读取处 `:337`、`:359`、`:1731`、`:1742`、`:1751`、`:1800` 等（`run_capture`/`sweep` 循环）。
- **说明**：C 标准只保证 `volatile sig_atomic_t` 在信号处理中的读写；当前 `sig_count` 仅 handler 写、主线程只读、目标 ARM 32 位对齐 int 的读/写在实践中原子，且无 LTO/全程序优化；`run_capture` 循环内有外部函数调用，编译器实际不会把读取提出循环。目标静态 `-Os` 构建工作正常（T6c sig_count=2 → 3ms 生效已实测）。但规范化应改为 `static volatile sig_atomic_t sig_count;`（`on_sig` 仍只做 `sig_count++`/`stopping=1`，异步信号安全）。P4 防御项。

### [P4] R3-P4-5 16 AP 时 `log_aps_if_changed` 的 200 字节缓冲会截断 AP 列表（`aps:` 日志不完整）；启动 `aps:` 与 `start … aps=` 仍重复一行
- **文件:行号**：`:1604-1619`（`static char last[200]; char cur[200]`，16 个 15 字符名 + 15 逗号最多 255 字符）；`:1966-1978`（`refresh_sta`+`log_aps_if_changed` 后 `start … aps=...`，`aps[512]` 可容纳 16 个名字）。
- **说明**：仅日志截断（strncat 有界，无溢出）；典型名字（`phy0-ap0` 等 8–9 字符 ×16+15≈143–159）可容纳；长 AP 名（15 字符）时 `aps:` 行被截到 199 字节，`start` 行仍完整。建议 `last/cur` 提到 `MAX_APS*(IFNAMSIZ-1)+MAX_APS`（≈256）或 512；启动只保留 `log_aps_if_changed` 的 `aps:` 一行（`start` 行的 `aps=` 可保留或去重）。P4 观测性小项。


## 4. 任务书“请重点复核”①–⑥ 逐项回答

### ① N-P2-2 节流后 `handle_frame` 行为、`f->exp` 与 tick TTL 共用
- **与 H2b 预期一致**：`handle_frame` 漫游分支 `:1049` `if (!f->delfail || t >= f->exp) delete_rule(...)`；失败后 `delete_rule` 置 `delfail=true; exp=t+2`（`:901-902`），后续帧在 `t<exp` 时跳过；`t>=exp` 时下一帧重试（每次失败再把 exp 推后 2s）；`tick` 10s 块的 roam/station-gone 路径仍无条件重试一次/10s（`:1633`/`:1639`）；`tick` TTL 循环 `:1656-1660` 也会在 `t>=exp` 调 `delete_rule("ttl")`（即同一个 2s 重试节奏的另一个触发点）。
- **实测**（H2b，`hs_out.txt`）：t=1101 的 200 帧 → **1 次** del；t=1102（<exp=1103）200 帧 → **0 次**；t=1103（==exp）200 帧 → **1 次** 重试、exp→1105；全程 `installed=1`、owner/DB/规则保留、不变量通过。
- **与 TTL 共用 `exp` 的相互影响**：无功能冲突。roam-fail 期间 `exp=t+2` 仅用于“下次重试”；若 TTL 循环先跑（t 到 exp）则 `delete_rule("ttl")` 成功 → `installed=false/pref=-1/owner=0`；随后若同一秒还有帧到，`strcmp(f->ap, ap)` 为真但 `f->installed==0` → 直接更新 `f->ap=ap`；下一 tick `offload_pass` 用 `cur_ap=sta_ap()` 重装（H2.3/H2.4）。若帧先到且重试成功 → 更新 `f->ap`；TTL 分支 `installed==false` 不再动。若一直失败 → `exp` 每次 +2s，TTL 每 2s 重试一次、帧每 2s 至多一次（同秒最多 2 次 del：帧 + TTL；H2b 只在帧路径，未触发同秒双 del；即使同秒双 del 也是 2 次/2s，不是每帧）。`exp` 在 roam-fail 期间覆盖原 TTL（原本 60s）属预期：失败时优先重试删除，成功后 `install_rule` 重新设 `t+60+(idx%7)`。
- 一个非缺陷备注：TTL 重试成功的瞬间 `f->exp` 仍留旧值（H2.3 → H2.4 重装后更新），未安装流不读 `exp`；`f->ap` 此时仍旧 AP，但 `install_rule` 的 `cur_ap` 已修正（H2.4）。
- **结论：N-P2-2 已闭环，H2b 期望达成；无新回归。**

### ② N-P3-2 的 12s 驻留 / 预置 peak / rx_ts 复位：是否低速留硬件或新循环
- **低速留硬件：已消除**。rate-low 触发 → `was_guard=true`；下一次 `install_rule` 成功时（无论是 unlock 还是冷却到期后）走 `:851-863`：`guard_rearm_until=t+12`、`rate_peak=280`、`was_guard=false`、`no_offload_until=0`，并把该 STA 的 `rx_ts/rx_bytes` 清 0；`rate_check` 触发条件含 `t >= guard_rearm_until`（`:1306`）。reinstall 后 12s 内不会 eject；第 12s 若仍低速（`low_since` 已持续 ≥guard_secs）立即 eject。
  - H1（`hr_out.txt`）：t=1008 解锁重装（`peak=280, rearm=1020, was=0`）；t=1009–1019 低速 8Mbps → 不 eject（H1.6）；**t=1020 仍低速 → eject**（H1.7：`was_guard=1, until=1080, ours=0, own=0`）——不再停留低速硬件。
- **是否形成新循环（回答“每秒反复装卸”）**：**不会每秒**。最短周期 = 12s 最小硬件驻留 + 2s unlock（H2 实测 min=max=**14s**，42s 内 3 eject/3 reinstall）。分场景：
  - **硬件路径测得低速而 CPU ≥180**（如卸载导致坍缩/测量不一致）：eject → CPU 恢复 2s unlock → 重装 → 12s 驻留 → 若仍低速再 eject → **14s 周期**。注意：R1/M5 根因结论已指出“单流坍缩”实际来自 WAN 拥塞/源侧而非卸载本身；正常情况下 iw `tx bytes`（含 802.11 开销）≥ 实际流速率，若 CPU 能到 ≥180Mbps，iw 速率通常同样高，不会触发低速；因此 14s 周期主要在 **iw 低报/采样异常** 或“卸载确实导致低速”时出现（后者是守卫原目标，此时 12s 后 eject 属预期“给硬件机会再回退”）。**若 CPU <180 且硬件低速**：eject 后 60s cooldown 内不解锁（H3：150Mbps<180），到期重装 → 12s 驻留 → 仍低速再 eject → **72s 周期**（H3 实测：eject 3006/3078，reinstall 3066/3138，间隔 72s），即 60s CPU + 12s 硬件；这是“低速单流周期性给硬件 12s 机会”的设计行为。
  - H2 的 14s 与 H3 的 72s 都远大于“每秒装卸”；60s cooldown 不再约束 14s 情形，但 12s 驻留把频率从 v6.4 的 7s 降了一半；对 72s 情形 cooldown 仍生效。
  - H4：无 CPU 恢复 → cooldown 60s 保持；到期无活跃帧不重装，下一帧重装后走 `was_guard` 路径（rearm=until+13, peak=280）；低速 12s 后 eject（H4.5）。
  - H5：rate-low 时 del 失败 → 保持 installed/delfail/exp=t+2，`was_guard=true`；TTL 重试成功 → uninstalled，冷却仍到 5066；CPU 恢复 2s（5009 基线、5010 kb1、5011 kb2）→ unlock 重装并走 `was_guard`（rearm=5023, peak=280）；不变量通过。
- **配置**：`collapse_mbps` 现校验 10..179（`:1903`），与 `UNLOCK_MBPS=180` 不再倒挂；C4/C5/C6 实测 170 生效、180/250 被忽略保持默认 120、179 生效；conf 注释 10..179 一致。原 H3“collapse=250、200Mbps 循环”场景不再可配置。
- **结论：低速留硬件已修；仍有 14s（硬件低/CPU≥180）与 72s（CPU<180）两种“有界周期”，属 12s 驻留/冷却语义的设计结果，非逐秒抖装。** 备注：`rate_peak=280` 为预置值，eject 日志 `peak 280` 不代表实测峰值（观感小项）。

### ③ handle 方案在外部同 pref / 协议不同 / 脏状态下的 reconcile/sweep
- **应删的自有规则：可靠删除**。
  - 正常：`delete_rule` 用 `protocol + pref + handle_for_pref(pref) + flower`（`:886-888`）；H2.3/H3.2/H3.5/H4.1/H4.6/H4.8/H5.1 全部只删自有 handle、清 `pref_owner`、DB 中外部/其它 handle 保留。
  - 孤儿自有 handle：`reconcile` 只看 `handle==hfp(pref)` 行（`:1427-1453`）；`our_seen && !own` 按协议位逐条删自有 handle（`:1459-1482`）；H3.24（ipv6 孤儿 0x100 被删）、H4.12（stale 203 被删）、H6.5（setup sweep 删自有 201/207）均正确。
  - 脏状态（自有 handle）：同 pref 既有自有旧规则（旧 key/handle 冲突）时，`install_rule` 首次 add 得 `File exists` → `ensure_clsact`（不匹配 err 时不重建）→ 删自有 handle → 重加成功（H3.2：false-missing 自愈后 1 条规则、owner 正确）；崩溃残留自有 handle 在首次安装同 pref 时自愈或由 reconcile 当 orphan 清理；协议漂移（自有 handle 出现在另一协议）→ mismatch 分支清 flow、`next_try=t+10`，下一轮 reconcile 当 orphan 删（H3.23/24）。
  - **应删而未删（旧版脏状态）**：无 handle 的 v6.4/M5 遗留规则（自动 handle 0x1…）既非 `hfp(pref)`，不在 `our_seen`/`sweep`，**永不被清理**（H6.4：201/207 仍 1）；`reconcile`/sweep 也不看其 key/协议 → 若同 key 则新流 EEXIST 永久退避（H3.12–3.14），若不同协议在低 pref 则新流被协议冲突永久挡住（H3.7–3.11）→ **R3-P2-1**。
- **不应删的外部规则：默认保留**。
  - 外部无 handle（自动 0x1…）或不同 handle：`reconcile` 忽略（H3.3 外部 230 保留；H3.4 同 pref 201 外部保留）；`sweep` 只删自有 handle（H4.1 外部 205/50/60 保留；H6.5 外部 205 保留）；`delete_rule`/TTL 只删自有 handle（H3.5 外部 201 保留）；4,000 步 stress 中 4 条外部规则始终保留（`foreign=4` 每步断言）；真实内核 E12 证实按 handle 只删 0x10a、外部 0x1 保留。
  - **例外/边界**：外部规则若**故意使用与守护相同的 handle**（pref P 上 `handle=0x100+(P-200)`），会被认作“自有”：`reconcile` 可视为 orphan 删除，或 `delete_rule` 连带删除（H3.23/24 的思路）；这是 handle 归属方案的固有假设（合理，但文档应写明“200–247 的 handle 0x100..0x12f 属于守护，外部请勿占用”）。
  - **协议不同**：内核同一 pref 不允许混合协议（实验 E5/E6/E10），因此外部 ipv6 占 pref 时自有 ip 规则无法安装；`reconcile` 不会删外部（正确），但也没有跳过 pref → 阻塞（R3-P2-1）。外部 ip 与自有 ip 同 pref 可共存（E2，不同 key）；自有删除不影响外部（H3.5）。
  - **owned=1 的 `cleanup`**：`qdisc del` 会删掉外部 filter（H4.4；R1 P3-2 残留，非本轮新增）；owned=0 时外部规则/qdisc 均保留（H4.2/H4.3/H4.6/6.5；N-P4-3 修复有效）。
- **结论**：自有 handle 的“应删”路径完整、外部（非同名 handle）的“不应删”路径完整；**脏状态（旧版无 handle）与协议冲突的 pref 跳过是缺口 → R3-P2-1**。

### ④ `run_capture` 新 dup2 顺序（0/1/2 全关+exec）、POLLNVAL/超时/二次信号路径
- **dup2 顺序**：`:297-313` 子进程先把 `pfd[1]` 用 `F_DUPFD_CLOEXEC` 搬到 ≥10 得 `wp`；`dn=open("/dev/null",O_RDWR|O_CLOEXEC)`，`<10` 时再搬到 ≥10；**先 `close(pfd[0]); close(pfd[1])`**，再 `dup2(dn,0)`、`dup2(wp,target)`、`dup2(dn,other)`，最后关 `wp/dn`。`wp/dn` 都 ≥10 且互不相同，不会与 target(1/2)/other(1/2)/0 或原始 pfd 冲突；`wp` 是 CLOEXEC，`dup2` 到 target 后 CLOEXEC 被清除，exec 后保留；`dn` 复制到 0/target/other/other 后关闭，exec 时只保留 0/1/2。`pipe2(O_CLOEXEC)` 避免 pipe fd 泄漏到 exec。
  - T4：8 种 0/1/2 关闭掩码 × 2 捕获目标 **16/16 PASS**（含 mask 0x3/0x5/0x6/0x7，旧版 4 个失败组合全好）；T6f：0/1/2 全关时子进程 stdin 为 `/dev/null`（`read` 得 EOF）、stdout 捕获到 `GOT:\n`。exec 为真实 `/bin/sh`/python；T1e exec 失败 rc=127。
  - 边界：`F_DUPFD_CLOEXEC` 失败（EMFILE/ENFILE）时 `wp=-1`/`dn=-1`：wp=-1 则 target 保持继承/已关闭（close pfd 后 target 可能为闭），属资源耗尽下退化；无崩溃；正常部署 fd 充足。
- **POLLNVAL**：`:372-375` 置 `io_err=true`、kill 子进程、break；返回 `-1`（`:429`）。未在 harness 中构造（需父进程在调用中关闭 pfd[0]，正常单线程不可达）；代码路径正确。
- **超时/IO 错误**：`:337-368` deadline/sig_count/cleanup deadline 任一满足 → kill + `timed_out`，`:429` 返回 -1；T3a/T3b/T3c（sleep30/半截输出/忽略 SIGTERM）实测 `rc=-1`、~3000ms、无僵尸；与注释一致（旧版 137 已改）。read 错误 `io_err` → break（不立刻 kill，随后 waitpid≤500ms 再 kill 回收）；无泄漏/僵尸（T6a–c `child_gone`）。
- **二次信号**：`sig_count>=2` 在 `run_capture` 循环入口（`:337`）、poll EINTR（`:359`）、`sweep_prefs` 循环（`:1731/1742/1751`）、`cleanup` qdisc del 条件（`:1800`）均检查；T6c：cleanup 中 `sig_count=2` → **3ms** 返回、0 子进程调用；T6a/b：deadline 300ms → 302ms、cmd_timeout 800ms → 804ms、`sig_count=1` 短命令仍成功（T6d）。C：sig_count=2 时 cleanup 3ms/0 调用。
  - 小边界：`run_capture` 入口未检查 `sig_count>=2`，cleanup 内第一个 `sweep_prefs` 仍会 fork 一个 `tc`（`filter show`）后立刻在循环里 kill，约 3ms；无实质影响。
  - `sig_count` 非 `volatile sig_atomic_t`：R3-P4-4。
- **结论：N-P4-1 已闭环；无新 fd/信号路径漏洞**（除 R3-P4-4 形式项与 R3-P4-3 早退 err）。

### ⑤ `clsact_owned` 语义变化（File exists 不再 owned）与孤儿 clsact
- **语义**：`setup` 只有 `tc qdisc add` 返回 0 才 `clsact_owned=1`（`:1776-1778`）；`File exists` 不置（`:1779` 仅非 File exists 才记日志）。`ensure_clsact`：`clsact_present()==1` → 直接 1（不改 owned）；`p==0` 时 `qdisc add` 成功 → `owned=1` 并记 “recreated missing clsact”；`File exists` → 返回 1（不改 owned）；`p<0` → -1。`cleanup` 仅 `clsact_owned && now<dl && sig<2` 时 `qdisc del`（`:1800-1803`）。
- **验证**：H6.1/H6.2（setup qdisc add 失败→owned=0；后 reconcile 重建→owned=1）；H6.3（成功→owned=1）；H6.4（预存 clsact→owned=0，旧版 residue 不删）；H6.5（预存 clsact→owned=0，sweep 只删自有 handle）；H4.2/H4.3（owned=0 cleanup 不删 clsact/外部 filter，预存空 clsact 保留——N-P4-3 修复）；H4.4（owned=1 + 外部 filter → qdisc del 连带删，R1 P3-2 残留）；H3.22（show 报 absent + add File exists → ensure=1，不清状态）。
- **新边界/取舍**：
  1. **孤儿 clsact 不再被清理**：v6.4 用 `clsact_empty()` 在 owned=0 且空时删 qdisc（H4.6 旧行为）；v6.5 改为仅 owned 才删 → 若上一实例由 v6.5 自己创建 clsact 后被 SIGKILL，新实例 setup `qdisc add` 得 `File exists` → owned=0 → 该 orphan clsact 在退出时保留（空 qdisc 开销可忽略，且外部可能已加 filter → 保留更安全）。属有意取舍（N-P4-3 修复），可接受。
  2. **owned=1 仍删外部 filter**（R1 P3-2 残留，H4.4）；若产品要求“绝不动外部”，需改成只按自有 handle 删、保留 qdisc（但会失去 owned=1 一次清空的速度优势；见 R3-P4-1）。
  3. **`qdisc add` 失败（非 File exists）但 clsact 实际存在**（如 add 报 EPERM/超时）：owned 保持 0；`clsact_present` 下次 reconcile 为 1 → 正常；若一直失败但 clsact 在，功能仍可用（reconcile 不依赖 owned）。反之 `File exists` 但 clsact 实际不存在（极端竞态）→ ensure 返回 1，随后 listing 失败/空 → 可能把流标 vanished；下一轮恢复。边界极低。
- **结论：`clsact_owned` 新语义自洽；孤儿 clsact 不再清、owned=0 保留、owned=1 仍连带外部——均在预期/已登记取舍内**。

### ⑥ R1 部分闭环/未闭环项残留
见 §2.2 表。摘要：仍成立的有 **P3-2 子项（owned=1 qdisc del 删外部 filter）**、**P3-5（TTL 抖动 0..6s，仍非原地续期）**、**P4-3（rate-low 日志上下文）**、**P4-4（O(n) 优化未做）**、**P4-5（MAX_STA=256；AP 上限见 P1）**、**P4-6（prefs[8] 告警；run_tc 早退 err）**、**P4-8（aps 重复/n_full/双行日志/pkts）**、runtime **P3-1（diag 仍每 AP 每秒 iw + 行）**；其余 R1 项已闭环或已改善（P2-5、P3-1、P4-1/2/7/9、P4-5 的 8+8 语义在 2 行修复后成立）。**无新增的 P3 级功能缺陷**（除上文 P2/P1）。


## 5. 已核对无问题 / 通过项与备注

### 5.1 编译与 harness 结果（全在本机 ASan+UBSan+LSan）
- **编译**：`gcc -std=gnu11 -O2 -static -Wall -Wextra -Wshadow -Wconversion -Wformat-truncation=2` 与 `-Os` 均 rc=0；仅 8 处良性 `-Wsign-conversion` + `delete_rule` `prefs[8]` 的 `-Wformat-truncation`（`warn_strict.txt`/`warn_os.txt`）；无新告警（数组尺寸 bug 编译器无法发现，见 P1）。
- **`test_run_capture_v65`**：T1 基本捕获/退出码/信号/exec 失败；T2 截断边界（262142/262143 trunc=0；262144/262145/300000 len=262143 trunc=1，子进程 exit 0 无 SIGPIPE；out=NULL 排空）；T3 超时 rc=-1 ~3003ms、半截输出、忽略 SIGTERM 子进程被 SIGKILL、EINTR+stopping 1.0s、EINTR 无 stopping 继续、stopping 入口 0ms；**T4 fd 16/16**；T6 cleanup deadline 302ms / cmd_timeout 804ms / sig2 3ms / sig1 短命令 OK / argv 47 三函数 -1 / 全关 fd stdin EOF；T5 无 fd 泄漏、无僵尸。**ALL PASS（fails=0）**。
- **`harness_state_v65`**：H1（空/零 AP/3 次 grace/第 4 次清理/不变量）、H1b（fresh 去重、重复 MAC 守卫、**N-P2-1 grace 修正**、grace 到期）、H1c（**dump 失败残留复现**）、H2（roam 失败保留旧 ap/TTL 重试/`cur_ap` 重装修正）、H2b（**每帧重试节流**）、H3（false-vanish 自愈、外部保留、同 pref 外部保留、**旧版/外部冲突 pref 阻塞**、listing 失败/trunc、clsact 丢失重建、qdisc show 失败不清状态、File exists 视为存在、协议漂移/孤儿清理）、H4（sweep 只删自有、cleanup owned=0/1/外部/空 clsact、48 规则 49/50 次 tc、listing 失败 fallback、启动 listing 失败遗留）、H5（ipv6 参数）、H6（setup/owned/旧版残留 vs 自有残留）— **ALL PASS（fails=0）**，含刻意标 BUG 的残留断言（H1c、H3.8–3.14、H4.4、H4.11、H6.4 均以“复现/预期”形式 PASS）。
- **`harness_rate_v65`**：H0 AP 选择；H1 触发/unlock/重装/12s 驻留/1020 eject；H2 14s 周期；H3 collapse=170/150Mbps 72s 周期；H4 cooldown 到期/`was_guard`；H5 del 失败→TTL 清理→unlock→重装 rearm — **ALL PASS（fails=0）**。
- **`harness_stress_v65`**：4,000 步；`frames=57391 n_add=1088 n_del=653 n_fail=154 foreign=4`；每 tick 断言 pref_owner↔installed↔handle↔key/redirect、`k_our_count`、哈希链、flow_count，且外部 handleless 规则数始终=4（`qdisc` 丢失时清零）；`bad=0`，ASan/UBSan/LSan 干净。
- **`fuzz_parser_v65`**：2,000,000 帧；`accepted=113333 max_flow_count=2048 logic_mismatches=0 hash_invariants=OK`；ASan/UBSan 无报告。
- **`test_cli_lock_v65`**：C1–C9 **ALL PASS**（含 C2 `--version` 持锁成功、C4–C6 配置、C7 空参/未知项/`--help`、C9 不创建锁文件）；`--help` 持锁 rc=1 为已记录 R3-P4-2。C5：`collapse_mbps=180`/`250` 被忽略 → 默认 120。
- **`netns/` 真内核 E2E**（veth + fake tc/iw，`e2e_out.txt`）：空闲/`down 3s`/`del 2s`/`recreate 2s` CPU=0/0/1/0 jiffies（1 jiffy 为噪声）；`packet socket error` → `ifindex 3->0 rebuilding` → `re-opened (ifindex=5)`；入向 flow 50001 安装 `pref 200 handle 0x100`；出向 flow 50002 未学习（0）；flow 50003/50004 正常学习安装；SIGTERM 退出 0。
- **`slowbin/`**：见 R3-P4-1 与 N-P3-4 行（A 3003ms/12 del；B 3002ms/12 del/qdiscdel=0；C 3ms；D/E 3002ms/4 calls；F 803ms/1 call）。
- **`harness_aps*`**：`aps9`（9 fresh）、`aps_grace`（8 fresh+1 grace）、`aps8rep`（8 AP 替换 1 个）均 ASan/UBSan 报 `merged_miss`/`ap_miss` 越界；`aps8`（8 fresh）安全；`aps_fixed`/`aps_fixed2`（仅 2 行修复副本）在 16 fresh、8 fresh+8 grace、多轮 refresh/tick/安装/rate_check 下干净（`aps_fixed2_out.txt`：16/16、ap_miss[8..15]=1、grace 正常到期）。

### 5.2 已确认保持/修复正确的点
1. `handle_frame`/`ipv6_l4_offset`/哈希/流生命周期：2M fuzz 与 4,000 步压力无回归；`EtherType` 先于 `sta_ap`、`PACKET_OUTGOING` 过滤、`PACKET_STATISTICS` kdrop 保持。
2. `refresh_sta` 空/零 AP/缺失 AP 宽限/单 AP dump 失败保留/16 AP 合并逻辑（除 P1 数组外）正确；`add_newsta` fresh-fresh 强信号与 rx 结转正确；grace 路径 fresh 优先（H1b）；STA 全局表/指针安全同 R2。
3. `install_rule` `cur_ap` 同步、`was_guard` 重装分支、`exp` jitter（0..6s）、`pref_owner` 同步；`delete_rule` 按 handle 精确删；`reconcile` 三态/孤儿/vanished/mismatch；`sweep_prefs` 只删自有 handle、deadline；`cleanup` 预算/二次信号/owned 语义；`on_sig` 异步信号安全（除 R3-P4-4 形式项）。
4. `run_capture` 新 fd 顺序、POLLNVAL、timeout=-1、cleanup deadline/cmd_timeout/sig2、argv 溢出、`--version` 锁前、空参/未知选项、`-h` 未定义（未知选项按未知处理）。
5. `pref_owner`/`installed`/DB 同步：全部修改点（install :867、delete :907-908、reconcile :1406-1407/:1484/:1502/:1508/:1364 等价）在 H1–H6 + stress 中不变量成立；`flow_release` 仍只用于 !installed；`flow_unlink` 命中清 `chain=-1`。
6. 真机证据与代码一致：handle 0x100 规则格式、rate-low del、`aps` 变化、daemon.info 真 PID、`x3-offloadd 6.5`、`fw4 reload` 后规则保留；真实内核 handle/协议/key 语义实验（E1–E12）与 mock/报告一致。

### 5.3 备注（非缺陷/边界/观察）
1. **`m6_4_verify.txt` 末尾 `POSTCHECK FAIL (39/41)`**：非守护范围（可能是测试后状态或其它服务项），提醒 lead/对应审计员确认；不影响本报告守护结论。
2. **目标 `tc` 删除不存在 handle 的错误文本**：宿主 iproute2 为 `Specified filter handle not found.`；目标 libnl-tiny 预期 ENOENT→`RTNETLINK answers: No such file or directory`（R1 已验证 libnl-tiny 文本规则）→ `delete_rule` 的 `strstr(err,"No such file")` 可容忍。若目标实际文本不同（未在真机实测“删不存在 handle”的 stderr），`delete_rule` 会把已消失的 handle 误判 `delfail` 每 2s 重试（直到 TTL/其它）；建议真机补一条 `tc filter del … pref 200 handle 0x165 flower` 的 stderr 证据确认（成本极低）。`File exists`（qdisc add / add）文本已由 R1/真机证据确认。
3. **外部规则故意使用 `handle=0x100+(pref-200)`** 会被视作自有（见 §4③）；建议文档写明 200–247 及 handle 0x100–0x12f 归守护。
4. **`lfd<0` 静默跳过单实例保护**（R2 备注项，未改）：`/var/run` 不可写时无 flock 且无日志；建议 `lfd<0` 打 warning（P4 小项，未计入 NEW）。
5. **`--version` 在 `signal(SIGPIPE,SIG_IGN)`（`:1937`）之前执行**：若 stdout 是已关闭管道，`printf` 可能 SIGPIPE 退出 141；正常终端/管道无影响（`--help` 在锁后同样在 SIGPIPE 之前？不，`:1937` 在 argv 解析之后、`--help` 在 `:1910-1931` 循环内返回 → 也在 SIGPIPE 前；极小边界）。
6. **`rate_peak=280` 预置**：eject 日志 `peak 280` 可能非实测峰值（观感）；`was_guard` 重装分支 `no_offload_until=0` 覆盖冷却（预期）。
7. **`sweep_prefs` fallback `pbits=3`**：每个 owned pref 发 ip+ipv6 两次 del（错协议那次 ENOENT 忽略），多一倍调用；可按 flow af 仅发一次（P4 优化）。
8. **启动 sweep 预算 10s**：慢 tc 下 48 条可能截断（约 40 条），随后 reconcile 可清自有 handle 孤儿（≤60s）；旧版 handleless 不清（P2-1）。
9. **`ensure_clsact` 不再 `clsact_empty` 清孤儿**：owned=0 的 orphan clsact 保留（有意，N-P4-3）；若希望清理 SIGKILL 残留的空 clsact，可另加“启动时检测为空且无外部引用才删”的保守逻辑（非必需）。
10. **`refresh_sta` 16 AP 的日志截断**（R3-P4-5）；`MAX_STA=256` 仍不变（R1 P4-5）。
11. **无法验证项**：无 ARM 交叉编译器/qemu-arm，未运行目标二进制/目标 musl 的 `tc`/`iw` 真实文本；未 ssh/adb 真机，真机证据只读引用 `m6_4_verify.txt`。32 位 `long`/`int`/`sig_atomic_t` 按 ARM EABI 推断；P1 在 32/64 位均成立（数组下标与指针宽度无关）。

## 6. 证据索引（均在 `/tmp/audit3_daemon_work/v65/`；报告 `/tmp/m6audit_r3/daemon.md`）

- 源码副本/哈希：`x3-offloadd_v65.c`（sha `0cf62701…`）；`state_copy_v65.c`（`run_capture` 定义改名 + sysfs 路径替换）；`state_cli_v65.c`（另替换 lock/conf）；`slowbin/slow_copy_v65.c`；`fix_copy_v65.c`、`state_copy_fixed_v65.c`（仅 `ap_miss[MAX_APS]`/`merged_miss[MAX_APS]` 两行，供修复验证，不改被审文件）；`netns/e2e_daemon.c`。
- 编译：`warn_strict.txt`、`warn_os.txt`；v6.4→v6.5 diff：`v64_to_v65.diff`。
- P1 复现/修复验证：`harness_aps_v65.c`、`harness_aps8_v65.c`、`harness_aps_fixed.c`、`harness_aps_fixed2.c` 及 `aps9_out/err.txt`、`aps_grace_out/err.txt`、`aps8rep_out/err.txt`、`aps8_out.txt`、`aps_fixed_out.txt`、`aps_fixed2_out.txt`。
- `test_run_capture_v65.c` / `test_run_capture_v65` / `rc_out.txt` / `rc_err.txt`。
- `harness_state_v65.c` / `harness_state_v65` / `hs_out.txt` / `hs_err.txt`。
- `harness_rate_v65.c` / `harness_rate_v65` / `hr_out.txt` / `hr_err.txt`。
- `harness_stress_v65.c` / `harness_stress_v65` / `stress_out.txt` / `stress_err.txt`。
- `test_cli_lock_v65.c` / `test_cli_lock_v65` / `cli_out.txt` / `cli_err.txt`。
- `fuzz_parser_v65.c` / `fuzz_parser_v65` / `fuzz_out.txt` / `fuzz_err.txt` / `fuzz_rc.txt`。
- `tc_exp.sh` / `tc_exp_out.txt`（真实内核 handle/key/protocol 12 组实验）；`tc_exp2.sh` / `tc_exp2_out.txt`（u32 `protocol all` vs flower）、`tc_exp3.sh` / `tc_exp3_out.txt`（u32 `protocol ip` vs flower kind 冲突）。
- `netns/`：`run_netns.sh`、`inject.py`、`fake_tc`、`fake_iw`、`e2e_out.txt`、`tc.log`、`daemon.err`。
- `slowbin/`：`tc_slow.sh`、`tc_hang.sh`、`h_cleanup_v65`、`h_slow_cleanup_v65.c`、`last_out.txt`、`calls.log`。
- 只读参考：`<workspace>/x3-owrt/reports/raw/m6_4_verify.txt`、`out/build/x3-offloadd.conf`、`m6-rootfs/etc/x3-offloadd.conf`、`/tmp/m6plan/x3-offloadd.c.v65`、`/tmp/m6plan/v65_test/`（lead 自测目录仅查看）；内核 `m3-work/src/kernel-git/net/core/dev.c`（6.18.64）、`net/packet/af_packet.c`；musl 1.2.6 `src/misc/syslog.c`（R2 分析沿用）。
- 边界复核：`/tmp/m3k/x3-offloadd.c` 与 `<vol1>/…/out/build/x3-offloadd.c` 仍为 `0cf62701…`；`m6-rootfs/usr/sbin/x3-offloadd` 仍为 `b935efef…`；未修改任何被审文件；未 ssh/adb。

## 7. 最终结论

**总体判断**：v6.5 对 R2 的 13 项整改总体到位——10 项完全闭环，实测确认：grace 路径 fresh 优先（H1b）、roam 每帧重试风暴消失（H2b 200 帧→1 del）、clsact 三态不再误清（H3.20/22）、unlock 后 12s 驻留+预置 peak 不再低速留硬件（H1.6/7，14s/72s 有界周期）、`--version` 持锁可用（C2）、cleanup 3s 预算+二次信号 3ms（T6/C/slowbin）、handle 精确删+外部保留（H3.3/5、H4、stress foreign=4）、fd 16/16（T4）、argv 溢出（T6e）、空参/未知项（C7）、8+8 grace 逻辑（2 行修复后 16/16）。2M fuzz、4,000 步压力、netns E2E、真实内核 tc 语义实验均无回归；`pref_owner`/`installed`/DB/哈希/流生命周期不变量全程成立。
**但**：
1. **R3-P1-1 [P1]**：`MAX_APS=16` 改造漏改 `ap_miss[8]`/`merged_miss[8]`，≥9 个合并 AP（9 个 AP，或 **8 个 AP 中 1 个被替换/重命名且旧 AP 仍在 grace**）触发 ASan 实测栈越界写 + 全局数组越界（`memcpy` 64B 入 32B）。真机当前仅 2 AP 不触发，但这是本轮为 8+8 grace 新扩能力的直接回归；**修 2 行**（`:115`、`:620` → `MAX_APS`）即可，2 行修复副本在 16 AP/8+8 grace 下 ASan 干净。
2. **R3-P2-1 [P2]**：handle 归属策略缺“脏状态/占用 pref”处理——旧版无 handle 残留既不清也不跳过；被外部/遗留（尤其不同协议）占用的最低空闲 pref 不会被 `alloc_pref` 跳过，导致**所有新流在该 pref 上永久 20s→300s 重试**（201..247 空闲），同 key 外部规则永久阻塞该 5 元组；启动 listing 失败时 fallback 因 `pref_owner` 为空不删任何规则（旧版残留永久）。默认干净环境不受影响；升级脏状态/外部占用 200–247 或同 key 冲突时触发。
3. **R3-P2-2 [P2]**：N-P2-1 的 dump 失败结转仍用 `from_grace=false`（`:683`），旧 AP 强信号仍压过 fresh AP（H1c），与 grace 路径同为“规则指旧 AP”；建议改为 `true`/仅补缺失 MAC（一行）。
4. **R3-P4-1..5 [P4]**：cleanup 慢 tc 下 3s 预算截断（owned=1 时 qdisc del 被跳过、36/48 留规则；建议 owned=1 先 qdisc del）；`--help` 仍在锁后（持锁 rc=1）；`run_tc` 早退 err 未清（不可达）；`sig_count` 非 `volatile sig_atomic_t`；16 AP 时 `aps:` 日志 200B 截断。
5. **R1 残留**（非本轮引入）：P3-2（owned=1 qdisc del 删外部 filter）、P3-5（TTL 抖动 0..6s，仍非原地续期）、P4-3（rate-low 日志缺端口/STA MAC）、P4-4（O(n) 优化未做）、P4-5（MAX_STA=256）、P4-6（prefs[8] 告警；run_tc err）、P4-8（aps 重复/n_full/双行/pkts）、runtime P3-1（diag 仍每 AP 每秒 iw+日志）；其余 R1/runtime 项闭环或已改善。

**建议修复顺序**：1) **R3-P1-1**（2 行，必须）；2) **R3-P2-2**（1 行 `false→true`，配 H1c 回归）；3) **R3-P2-1**：`alloc_pref` 支持跳过被协议冲突/EEXIST 占用的 pref（如 `pref_bad_until[p]`），启动/日志明确旧版无 handle 残留并给出清理策略（一次性清理或文档要求升级前 stop），启动 listing 失败 fallback 可按确定性 handle 清理自有；4) R3-P4-1（owned=1 先 qdisc del；预算常量）；R3-P4-2（`--help` 提前）；R3-P4-3/4/5 顺手；5) R1 残留按产品取舍（P3-2 owned=1 是否需保护外部 filter；P3-5 原地续期；P4 优化/观测）。
**转 GO 条件**：修 R3-P1-1 + R3-P2-2 + R3-P2-1（至少 pref 跳过 + 旧版残留清理/文档 + 启动兜底），并在 9 AP / 8 AP 替换 / 外部 ipv6@200 / 旧版无 handle 残留四场景回归通过即可转 **GO**（其余 P3/P4 残留可作为已知项随版）；若仅修 P1/P2-2 而把 R3-P2-1 作为“200–247 绝对保留、升级必须 stop/重启”的文档化限制，则可由 lead 决定是否接受为 GO-with-known-risk。

VERDICT: NO-GO
ROUND1_CLOSURE: R1 22 项：已闭环 15（P1-1、P2-1、P2-2、P2-3、P2-4、P2-5、P3-1、P3-3、P3-4、P3-6、P3-7、P4-1、P4-2、P4-7、P4-9）；部分闭环 6（P3-2、P3-5、P4-3、P4-5、P4-6、P4-8）；未闭环 1（P4-4 纯优化）。runtime：P2-1 闭环、P3-2/P3-3 闭环、P3-1 仍部分、P4-1 闭环、P4-2 部分改善。
NEW_ISSUES: P0=0 P1=1 P2=2 P3=0 P4=5
R1_R2_REMAINING_RESIDUALS: P3=3（P3-2 owned=1 qdisc del 删外部；P3-5 TTL 抖动；runtime P3-1 diag） P4=5（P4-3、P4-4、P4-5、P4-6、P4-8）
TOTAL_OPEN: P0=0 P1=1 P2=2 P3=3 P4=10

### 仍成立项汇总清单（P0–P4 全算）
| 来源 | 级别 | 编号 | 标题 | 文件:行号 | 证据 |
|---|---|---|---|---|---|
| 本轮新 | **P1** | R3-P1-1 | `MAX_APS=16` 未同步 `ap_miss[8]`/`merged_miss[8]` → ≥9 合并 AP 栈/全局越界 | `x3-offloadd.c:115,620,643-660` | `aps9_err.txt`/`aps_grace_err.txt`/`aps8rep_err.txt`（ASan stack-buffer-overflow）；`harness_aps_fixed2` 验证 2 行修复 |
| 本轮新 | **P2** | R3-P2-1 | 旧版无 handle 残留不清 + 被占/冲突 pref 不跳过 → 流在最低空闲 pref 永久 20s/300s 重试；启动 listing 失败无兜底；同 key 外部永久阻塞 | `:246-252,807-844,1427-1516,1692-1763,1727-1738` | H3.7–H3.14、H6.4、H4.11；`tc_exp_out.txt` E1/E3/E4/E10 |
| 本轮新 | **P2** | R3-P2-2 | N-P2-1 残留：dump 失败结转 `from_grace=false`，旧 AP 强信号压过 fresh → 规则指旧 AP | `:680-684`（`:683`）、`:530-540` | H1c.1/H1c.2（`sta_ap=phy0, redir=phy0`）；H1b.6/7 为 grace 通过对照 |
| 本轮新 | **P4** | R3-P4-1 | cleanup 3s 预算慢 tc 下截断（250ms → 12/48）；owned=1 未先 qdisc del，qdiscdel 被跳过、36 条残留 | `:1787-1810,1739-1762` | `slowbin` A/B（3003/3002ms, del=12, qdiscdel=0）；D/E/F（3s/4 calls, 803ms） |
| 本轮新 | **P4** | R3-P4-2 | `--help` 仍在锁后：持锁 rc=1 空输出；无锁时创建锁文件 | `:1855-1860,1865-1870,1913-1915` | C7（持锁 rc=1 out=''） |
| 本轮新 | **P4** | R3-P4-3 | `run_tc(nargs>=47)` 早退未清 `err`（当前调用 ≤36 参数，不可达） | `:446-447,453-454` | T6e（`err='UNINIT'`） |
| 本轮新 | **P4** | R3-P4-4 | `sig_count` 非 `volatile sig_atomic_t` 在信号处理中 `++`（形式 UB；实测工作） | `:120,1812-1817` | 代码；T6c 3ms 生效 |
| 本轮新 | **P4** | R3-P4-5 | 16 AP 时 `log_aps_if_changed` 200B 截断；启动 `aps:`/`start aps=` 重复 | `:1604-1619,1966-1978` | 代码推演（16×15+15=255>199）；`aps_fixed2` 16 AP 通过 |
| R1 残留 | P3 | P3-2 | `cleanup` owned=1 时 `qdisc del` 仍删用户后加的 pref50 ingress/egress60 外部 filter（子项未改；调用数已优） | `:1800-1803` | H4.4（`db50=0 db60=0`）；H4.2/3 对照 |
| R1 残留 | P3 | P3-5 | TTL 抖动 0..6s（7 桶）仍使同批 48 流约 7/s 集中 del+add；无 in-place 续期 | `:865` | 代码（v6.4→v6.5 `%7`）；未重跑 38 流真机 |
| runtime 残留 | P3 | runtime P3-1 | `diag=1` 仍每秒全 AP iw + 每 AP 一行 `diag:`（已 daemon.info/聚合，配置有警告） | `:1187-1329`、`:1310` | 代码；R2 实测/定量推算 |
| R1 残留 | P4 | P4-3 | `rate-low` 日志仍缺端口/STA MAC | `:1308-1312` | 代码 |
| R1 残留 | P4 | P4-4 | `flow_evict_one`/`flow_alloc` O(2048)、`sta_ap`/`sta_index_by_mac` O(nsta) 未变 | `:952-970,209-215,729-735,1096-1102` | 代码 |
| R1 残留 | P4 | P4-5 | `MAX_STA=256` 截断未变；AP 上限 16 的 P1 见 R3-P1-1 | `:65,542-547` | 代码 |
| R1 残留 | P4 | P4-6 | `delete_rule` `prefs[8]` 仍 `-Wformat-truncation`；`run_tc` 早退 err（R3-P4-3）；fd/argv 已修 | `:883-884` | `warn_strict.txt`；T4/T6e |
| R1 残留 | P4 | P4-8 | 启动 `aps:` 重复；`n_full` 混用；第 3 次失败双行；`pkts` uint32 | `:838-843,789,1062,101,875`、`:1966-1978` | 代码 |

### 给 lead 的验证请求（可选、非阻塞）
1. 若接受 R3-P1-1 的 2 行修复：我可立即用 `harness_aps_v65`/`harness_aps8_v65`/`harness_aps_fixed2` 在修后源码上复跑 ASan（几秒）；另请在真机/CI 若条件允许用 ≥8 个 AP（或模拟 8 AP 替换）确认无异常。
2. 请补一条真机只读证据：在空闲 pref 上 `tc filter del dev eth0 ingress protocol ip pref 200 handle 0x165 flower` 的 stderr 文本（确认目标 libnl-tiny 对“handle 不存在”输出 `No such file`，以闭环 `delete_rule` 容忍逻辑的假设）。
3. 若决定做 R3-P2-1 的旧版迁移/清理，请说明策略（一次性删 200–247 无 handle 规则 / 仅跳过 pref+文档要求升级前 stop），我可在 mock 中复跑 H3.8–H3.14/H6.4 验证。
