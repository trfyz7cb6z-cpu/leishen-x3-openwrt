状态: COMPLETE | 总结论: NO-GO（需先修 P1-1 及关键 P2-1/P2-2/P2-3/P2-4 后转 GO） | 各级计数: P0=0 P1=1 P2=5 P3=7 P4=9（主清单合计 22 条；另附交叉印证残留已知项 3 条与 lead 自查修正 3 条）

> 报告状态：`COMPLETE`；最终结论：`NO-GO`（附明确转 `GO` 条件）。报告与各 harness、编译产物、测试输出均已落盘在 `/tmp/m5audit_r1/daemon_report.md` 与 `/tmp/m5audit_r1/daemon/`。


## 1. 审计范围、哈希核验与边界声明

- **被审源码**：`/tmp/m3k/x3-offloadd.c`（M5 v6.3 正式版），实测 SHA-256 **`a6b4c89dbdb110c2f50228aac894ce0d7b3fe19abf1498692978fa23860ef2fd`**（39,051 B，1,223 行），与任务给定 `a6b4c89d…` 完全一致。
- **已安装二进制一致性**：`/tmp/m3k/x3-offloadd.strip.final` 与 `.strip.v63` 实测 SHA-256 均为 **`70c73e95c4c6fc72e00b382cd8274d27ba07fc23dcae1dca7425fb59f145cf2c`**（82,748 B），与任务给定 `70c73e95…` 一致。
- **严格只读边界**：全程未修改 `/tmp/m3k/`、`<vol1>/` 下任何文件，未 ssh 连接真机（真机侧运行时实测由 `audit2-runtime` 独立完成；本报告仅只读引用其落盘的 `/tmp/m5audit_r1/runtime_report.md` 公开测量数据并明确标注出处）。所有自建的副本、mock 脚本、harness、编译产物均在 `/tmp/m5audit_r1/daemon/`。
- **基线取舍**：已审过的设计基线（64 位 `now_ms`/`last_tick_ms`、SHORT_GC=5、`flow_evict_one` 流表淘汰、300s 失败长退避替代永久 `dead`、pref 满不淘汰已装规则、已装规则保留到 60s TTL、IPv4/IPv6 长度/Fragment/8B L4 载荷校验、`strtol` 严格配置解析、`run_tc` stderr 排空+EINTR、接口名白名单、`SIGPIPE` 忽略、`single=1` 抗抖动守卫 `low_since/low_prev` 断档重置、`clsact_owned`、`ipv6_enabled` 跟随参数）只检查其边界实现细节；明确是设计取舍的项目不重复报为缺陷，对其实现边界的改进建议以 **P3/P4 优化项**形式给出。
- **计数口径**：主清单共 **22 条**（P0=0、P1=1、P2=5、P3=7、P4=9），每条都是当前源码中真实存在、经代码路径推演并由 harness/隔离 netns 实测验证的问题或优化项。已在更早 M4/M5 审核中明确登记且仍存在的少数残留项，单列在第 7 节“交叉印证的残留已知项”中（给出最新复核证据与代码位置，不重复计入主清单计数）。

## 2. 总结论与各级计数

- **各级计数**：**P0 = 0，P1 = 1，P2 = 5，P3 = 7，P4 = 9**（合计 22 条）；另附交叉印证残留已知项 3 条（含子项）与对 lead 自查线索的 3 条修正核验结论。
- **总体结论：NO-GO（需先修 P1-1 及关键 P2 后转 GO）**。
  - **为什么不是 P0/内存安全 NO-GO**：协议解析（IPv4/IPv6/扩展头/Fragment/VLAN）、哈希链表、流槽生命周期、`pref_owner` 在正常路径下经得起高强度验证——200 万帧精确尺寸堆缓冲 ASan+UBSan fuzz（0 OOB、0 UB、0 与严格参考解析器偏差）、LeakSanitizer 在 `refresh_sta`/`rate_check`/正常回收路径 0 泄漏（`reconcile` 非零返回分支有一处泄漏，见 `P3-7`）、模型内核 tc DB 压力模拟约 10 小时（3 模式 ASan/UBSan 全程 `pref_owner`↔`installed`、hash 链、`flow_count` 零失配）、普通路径下也不存在“`reconcile` 删 stray 误删本守护 installed 流 pref”的越界或失步。在**完全无人为动 `eth0` 链路与 qdisc 的稳态 AP 运行**中，守护基本功能与收敛是正确的。
  - **为什么给 NO-GO 而非直接放行**：
    1. **P1-1 是硬性 livelock 缺陷**：只处理 `POLLIN` 而完全忽略 `POLLERR` 等，使 `eth0` link-down 期间守护 100% 占满一个 CPU 核（实测 99.8%），接口注销重建后**永久 100% CPU 空转并永久失去抓包学习能力**直到进程重启。修复只需约 15 行 `POLLERR`/`POLLNVAL` 处理与必要的重绑逻辑，收益极高。
    2. **一组高优 P2 集中在“外部瞬态事件下的错误自愈”**（`P2-1` 无线接口/AP 快照瞬态缺失直接删光在线 STA 规则与流；`P2-2` 漫游重叠期重复 MAC 把 redirect 指错 AP 且静默关闭坍缩守卫；`P2-3` `clsact` 丢失后守护永不重建导致分钟级卸载中断与长退避；`P2-4` `run_cmd_capture` 非容量提前 break 把半截输出当完整结果；`P2-5` 裸 `pref` 删除与内核多 handle 语义在状态漂移时误删并残留假 `installed`）。这些都是可明确写出小补丁消除的状态机/边界漏洞。
  - **转 GO 条件（建议）**：修复 `P1-1`（`poll` 错误处理）与 `P2-1`、`P2-2`、`P2-3`、`P2-4`（均为小改动、局部函数内可完成），并对 P3 中的子进程超时（`P3-1`）至少加上 `stopping` 中断/超时 kill 保护，跑通回归（`reboot`、`wifi reload`、`eth0 down/up`、外部 `tc qdisc` 增删、混合流 60s+ TTL 测试）后即可转 **GO**。P4 可择机整理。

## 3. 审计方法与实证规模（全部可复现）

1. **全源码逐行审读 + 严格编译告警**：源 sha256 核对；宿主 `gcc -std=gnu11 -O2 -Wall -Wextra -Wshadow -Wconversion ...` 语法与告警检查（仅 7 处无害整数符号/宽度转换警告 + `-Wformat-truncation` 对 `char prefs[8]` 的保守提示，无严重告警）。
2. **2,000,000 帧 ASan + UBSan fuzz（`fuzz_parser.c`）**：每帧 `malloc(n)` 精确尺寸（ASan 红区紧贴 `b[n]`，1 字节越界都会立即报告），混合纯随机、IPv4 IHL/options/frag/tot 畸形、IPv6 扩展头链/plen/填充、VLAN tag、随机截断帧；期间周期性满表（2048）驱逐、随机 `flow_release` 打洞和 4000 新五元组突发冲击哈希表，并内置独立严格参考解析器（严格以 `14+tot` 为界）交叉比对 `handle_frame` 学习结果与 5 元组/字节计数。
3. **200,000 帧 IPv6 填充伪造对抗测试（`test_pad_spoof.c`）**：构造 IPv6 声明包长截在扩展头中间、尾部填充区伪造 `nh=17`/端口/长度的攻击帧，验证 `l4` 越界填充字节绝不会导致错误学习。
4. **隔离 netns 真实内核 `tc` 与真实守护二进制端到端测试**（`unshare -Urn`，本机 `iproute2-6.1.0` + 内核 6.18）：`measure_tc.sh`、`pkt_inject.c`、`run_e2e.py`、`run_e2e2.py`、`run_eth0_test.py`、`test_down_up_clean.py`、`test_del_recreate.py` 等，实测 daemon 真实 AF_PACKET socket 行为、CPU jiffies（`/proc/<pid>/stat`）、真 `tc flower` 增删查与 pref/handle/chain 语义、原始 `NETLINK_ROUTE` `RTM_DELTFILTER` 返回的内核 `nlmsgerr` errno 整数（`nl_del_test.py`）。**差异说明**：本机宿主 `tc` 用 libmnl（输出 `Error: ...` 长描述），目标机 `tc` 用 libnl-tiny（输出 `RTNETLINK answers: %s`），故涉及 `"No such file"` 判断的结论均额外通过目标二进制反编译与真机只读实测核对，不直接拿宿主文本套目标。
5. **目标 `/usr/sbin/tc` 二进制静态反编译核验**（REA/Ghidra，只读副本 `/tmp/sqcheck_m4/usr/sbin/tc`）：确认 `do_filter` 不带 `handle` 时 `tcm_handle=0`、不带 `protocol` 时 protocol=0，`rtnl_talk < 0` 时 stderr 写 `We have an error talking to the kernel` 并返回退出码 2，错误文本来自 `RTNETLINK answers: %s` + musl `strerror`。
6. **确定性状态机 harness（ASan+UBSan+LSan）**：`harness_state.c`（H1–H5：多 AP、`iw dev` 零 AP 快照、重复 MAC 守卫、漫游计数器结转、`reconcile`、clsact 失败退避）、`test_partial_ap.c`、`harness_misc.c`（M1–M4：`rate_check` AP 采样次数、`diag` 日志量、48 规则 `cleanup` 调用次数、残留 `delfail`）、`test_minudp.c`（`min_udp` 候选语义）、`test_misc2.c`（`ipv6_l4_offset` 直接边界与 TTL 同批到期模拟）、`test_v6ext_count.c` / `test_v4_minl4.c`（扩展头数量与 IPv4 最小 L4 长度）。
7. **内核 tc 语义模型压力模拟（`harness_stress.c`）**：在 harness 内实现忠实于实测内核语义的 `krule` DB（同 pref 多 handle、协议互斥、完全相同键 `EEXIST`、按 pref 删除全部 handle、随机注入 `add/del` 失败、`iw` 失败、`tc filter show` 部分输出等），驱动真实 `tick`/`handle_frame`/`offload_pass`/`reconcile`/`rate_check` 跑随机 STA 上下线/增删、流突发与 TTL，共 3 种故障模式 × 60,000 tick（ASan/UBSan）+ 3 种 × 150,000 tick（优化版长跑，约 25 小时模拟时长），每 tick/每秒断言内部哈希/计数/`pref_owner` 不变量。

---

## 4. 主清单速查表（22 条：P0=0 / P1=1 / P2=5 / P3=7 / P4=9）

| 编号 | 级别 | 文件:行号 | 问题一句话概述 | 验证/复现证据 |
|---|---|---|---|---|
| P1-1 | P1 | `x3-offloadd.c:1204-1219` | AF_PACKET `poll` 忽略 `POLLERR` 等：`eth0` down 时 100% CPU 自旋，接口注销重建后永久 100% 自旋且永久停抓包 | 已实测复现（netns 真 daemon：down 99.8% CPU；重建后 100% CPU 且不学习） |
| P2-1 | P2 | `x3-offloadd.c:318-415, 978-989` | `iw dev` 非空但 0 个 `type AP` 块或部分 AP 暂缺时清空对应 STA，`tick` 按 `station gone` 批删规则并释放流 | harness 实测（`iw dev` 0 AP 块 → rules 归 0；缺 1 AP → 该 AP 流全释放） |
| P2-2 | P2 | `x3-offloadd.c:384-424, 842-869` | 同 STA MAC 同现两个 AP `station dump`：规则 `redirect` 指错 AP + 坍缩守卫 `low_since` 每秒被清永不触发 | harness 实测（指错 AP、8s 低速不触发；对照组正常触发） |
| P2-3 | P2 | `x3-offloadd.c:935-971, 1065-1068, 501-522` | `clsact` 丢失后守护永不重建 qdisc：最长 60s 假 `installed` 盲信 → 清状态重装失败 → 300s 长退避；无 qdisc 时 `del` 报 `EINVAL` 被误判 `delfail` | 真 netns 内核 errno（无 clsact 返回 `-EINVAL`）+ 端到端/E2E harness 实测 |
| P2-4 | P2 | `x3-offloadd.c:278-309` | `run_cmd_capture` 在 `realloc` 失败等非 EOF 提前 break 时返回 `rc=pclose`（可为 0）且 `cmd_out_truncated=false` → 半截 `tc`/`iw` 输出被当完整结果 | 故障注入实测（`rc=0, olen=16383, trunc=0` 实际输出更长） |
| P2-5 | P2 | `x3-offloadd.c:491-506, 547, 943-972, 1030-1038` | 规则不带 `handle` 安装、按裸 `pref` 删除与布尔 `pref_owner`：内核允许同 pref 多 handle，漂移时跨流误删且残留假 `installed` 不自愈 | 真 `tc` netns 证实同 pref 多 handle 成功、按 pref 全删；正常路径不变量经压测成立 |
| P3-1 | P3 | `x3-offloadd.c:254-272, 282-302, 1072-1088` | `run_tc`/`popen` 无超时且 EINTR 死循环无视 `stopping`：子进程卡死则守护/关机卡死，procd 10s SIGKILL 遗留已绑 PPE 规则；信号注册晚于 `setup` | 原样 `run_tc` 实测（发 SIGTERM 2s 后仍不退出） |
| P3-2 | P3 | `x3-offloadd.c:1030-1088` | `cleanup()` 逐流 `delete_rule` + `sweep_prefs` 重复删除最多 97 次 `tc`；`clsact_owned=1` 停机 `qdisc del` 连带删用户后加的任意 pref filter | harness 计数 48 规则 96 次 `tc del`；真 netns 实测 pref 50 用户 u32 规则被 qdisc del 连带删掉 |
| P3-3 | P3 | `x3-offloadd.c:52, 69, 1120-1144, 759-784` | `min_udp`/`min_tcp` 均无法通过配 0 关闭卸载；`min_tcp` 无上限；`strtol` 缺 `ERANGE`/`INT_MAX` 检查，超大输入 32/64 位结果相反且可意外变 `min_tcp=1` | 真实 `main` 启动参数实测（`min_udp=0`→1，CLI 超大数→`min_tcp=1`） |
| P3-4 | P3 | `x3-offloadd.c:800-924` | `rate_check` 只需部分 AP 采样却对所有 AP 每秒 `popen("sh -c iw")` 及 `O(STA×MAX_FLOWS)` 内层扫描 | harness 实测 3 AP 全查；交叉引用真机实测子进程 CPU ~20–25ms/s（~2–2.5% 单核） |
| P3-5 | P3 | `x3-offloadd.c:527, 776-777, 1004-1009` | 60s TTL 同批流齐刷刷到期 `del`+`add`：全体同时回退 CPU、PPE FOE 重绑与子进程 CPU 尖峰（含双处冗余 TTL 检查） | harness 模拟 + 真机 38 流交叉印证（+60..62s 内 38 del+38 add，子进程 CPU 跳增 0.44s） |
| P3-6 | P3 | `x3-offloadd.c:1160-1213, 630-632` | 未过滤 `PACKET_OUTGOING`（发出的帧也进 `handle_frame`）、未读 `PACKET_STATISTICS` 内核丢包、无 BPF 过滤且先 `sta_ap` 再判 EtherType | netns `trace_af` 实测收到 `sll_pkttype=4 (PACKET_OUTGOING)`；E2E `sendto` 帧被当作下行流学到 |
| P3-7 | P3 | `x3-offloadd.c:935-936`（对比 `:303`） | `reconcile` 在 `run_cmd_capture` 返回非零时漏 `free(out)`：每次 `tc filter show` 失败泄漏 16 KiB（至 256 KiB）堆内存，长期失败下 RSS 无上限增长 | LSan 实测（真实 `run_cmd_capture` 跑 10 次失败 `reconcile` 报 `163840 byte(s) leaked in 10`） |
| P4-1 | P4 | `x3-offloadd.c:524-529, 961-971` | `reconcile` vanished 分支与 `install_rule` 成功块不清 `delfail`，残留 true 会静默吞掉下一次 `del` 失败的首条告警 | harness 实测（重装后 `delfail=1` 残留） |
| P4-2 | P4 | `x3-offloadd.c:695-699, 985-993` | 漫游 `delete_rule` 失败时仍先更新 `f->ap` 为新 AP，与内核仍指向旧 AP 的规则短暂不一致（与 station-gone 处理不一致） | 代码路径推演（靠 `exp=t+2` 约 2s 兜底收敛） |
| P4-3 | P4 | `x3-offloadd.c:855-857, 906-916` | `diag=1` 每秒全 STA 日志洪泛（60 STA 推算 ~518 万行/天、~332MB/天，几十秒冲掉 logread 环）且 `diag`/`rate-low` 缺 AP 名/端口上下文 | harness 捕获 stderr 实测（60 STA 单次 60 行 3,840B） |
| P4-4 | P4 | `x3-offloadd.c:183-189, 418-424, 608-624, 740-770` | 满表每进一新流 `flow_evict_one`+`flow_alloc` 重复线性扫 O(2048)；`sta_ap`/`sta_index_by_mac` O(nsta) 线性 MAC 查找 | 代码复杂度分析与满表 fuzz 覆盖 |
| P4-5 | P4 | `x3-offloadd.c:60, 96, 333, 362, 377, 389` | `MAX_STA=256` 全 AP 共享截断与 `n_aps<=8` 静默上限：超容时 STA 被截掉，枚举顺序变化时边界 STA 可能反复进出引发拆装 | 代码边界核对（家庭规模 <256 不易触发） |
| P4-6 | P4 | `x3-offloadd.c:228-272, 487, 1047-1062` | `run_tc` fd 2 关闭时 `pfd[0]==2` 别名致 stderr 丢失（`err` 空）、`waitpid` 非 EINTR 失败误判 0、`argv` 超参静默截断、`prefs[8]` 警告 | 原样 `run_tc` 实测 `close(2)` 后 `err` 为空 |
| P4-7 | P4 | `x3-offloadd.c:583-604, 672-675` | `ipv6_l4_offset` 以捕获长 `n` 而非 `14+tot` 为界：扩展头 `next/hdrlen` 可读进填充区（但端口绝不越界、零误学，建议 P4 修正） | 直接调用证实读填充字节；20 万对抗填充 + 200 万 fuzz 证实 0 误学、0 OOB |
| P4-8 | P4 | `x3-offloadd.c:124-136, 1014-1024, 1190-1199` | 日志格式与可观测性：内层 `[monotonic秒]` 像 PID；`aps=` 只启动打印一次（2.4G 晚上线后日志误导）；空闲无心跳；失败打双行；`n_full` 混用 | 真机 logread 交叉印证（`x3-offloadd[2655]: x3-offloadd[3000]: ...`） |
| P4-9 | P4 | `x3-offloadd.c:198-215, 987` | 防御性编码小项：`flow_release` 不查 `used`（未来误调会使 `flow_count` 失真）、`flow_unlink` 找不到静默忽略、注释“retry next tick”与实际 2s 不符 | 200 万 fuzz + 压测确认当前所有调用点配对正确、无越界/断链 |

## 5. 关键基础核验结论（补充事实）

1. **`reconcile` 抓 `tc filter show` 输出量与 48 条规则字节数（实测/真机格式核算）**：
   - 真机 `tc filter show dev eth0 ingress` 实抓（`/tmp/m5audit_r1/runtime_raw/t7_inventory.txt`，iproute2-6.1.0）：每条规则 2 行 header（`filter protocol ip pref 200 flower chain 0` 与 `... handle 0x1`）+ `indev/dst_mac/src_mac/eth_type/ip_proto/dst_ip/src_ip/dst_port/src_port/skip_sw/in_hw` + `mirred` action 行 + `index` 行 + 空行，IPv4 单条约 **366 B**，含完整 IPv6 地址单条约 **430–440 B**。
   - 本机隔离 `unshare -Urn` netns（dummy `eth0` + `clsact` + 真实 `tc filter add` flower 5 元组+MAC 规则，同守护参数）实测：48 条 IPv4 = **18,069 B**（720 行），48 条 IPv6 = **20,469 B**，48 条混合 = **19,269 B**（`measure_tc.sh`，输出存 `tc_v4_48.txt` / `tc_v6_48.txt` / `tc_mix_48.txt`）。
   - 结论：正常 48 条规则输出约 **19–21 KB**，仅为 `CMD_OUT_MAX`（262,144 B）的 **~8%**，不会触发 256 KiB 截断；要超过 256 KiB 需要 eth0 ingress 上有 ~600 条以上过滤器（外部工具大量注入）。因此“48 条规则超过 256 KiB”本身不成立，但 `run_cmd_capture` 在 **非 256 KiB 处提前 break（尤其 `realloc` 失败或 `fread` 出错/EINTR）时的返回码与 `cmd_out_truncated` 契约**确有缺陷（见下文专项条目与 harness）。

2. **目标机 `tc filter del` 的 ENOENT 文本与 `strstr(err, "No such file")` 匹配性（已核实 OK）**：
   - 目标机 `/usr/sbin/tc`（309,700 B，sha256 对应 squashfs 提取副本 `/tmp/sqcheck_m4/usr/sbin/tc` 实测 sha256 `a2fc99a1483a674dc395842b375d6b39e028117abe692a29374167d8ba7cfd28`）静态含 libnl-tiny，走 `RTNETLINK answers: %s` 分支；真机只读实测删除空闲 pref 240 输出 `RTNETLINK answers: No such file or directory` + `We have an error talking to the kernel`，`rc=2`（audit2-runtime 协助确认；REA/Ghidra 反编译目标 `do_filter` 确认 `rtnl_talk < 0` 时 stderr 写该串并返回 2）。
   - 原始 netlink `RTM_DELTFILTER` 实测（本机 6.18 内核 netns）：`clsact` 存在但 pref 不存在（无论 chain 0 是否为空）内核返回 `nlmsgerr = -2`（`-ENOENT`）→ musl `strerror` 为 `"No such file or directory"` → **`strstr(err, "No such file")` 在目标机上能匹配**。
   - **注意例外（详见下文 `delete_rule` 条目）**：当 **`clsact` qdisc 本身不存在**时，内核 `RTM_DELTFILTER` 返回 **`nlmsgerr = -22`（`-EINVAL`）**，stderr 为 `RTNETLINK answers: Invalid argument`（不含 `No such file`），导致 `delete_rule` 把“规则本来就不存在”误判为 `delfail`！这不是理论问题，与 `clsact` 丢失场景直接叠加（见下文）。

3. **`nsta` 多 AP 累加（已核实无“只保留最后 AP”问题）**：`refresh_sta` 在 `:368-369` 于 AP 循环之外声明 `newsta[MAX_STA]; int nnew = 0;`，循环内各 AP 用 `iw dev %s station dump` 追加到同一 `newsta[nnew]`，`:414-415` 循环结束后一次性 `memcpy` 并 `nsta = nnew`。因此 **2.4G + 5G 两个 AP 的 STA 都会保留**，不存在每 AP 清零 `nsta` 的 bug。真正的多 AP/STA 边界问题在 `n_aps == 0`、部分 AP 暂时消失、接口名解析、重复 MAC 和 `MAX_STA` 截断（见下文）。

4. **目标 `tc` pref 语义实测（本机 netns + 内核源码行为一致）**：
   - `tc filter add ... pref N` 不带 `handle` 时，若同 `pref` 已有同 protocol 的其他 flower 规则（不同五元组），**内核允许成功并自动分配新 handle（如 `0x1`、`0x2`）**；只有完全相同 match key 才报 `File exists`（`rc=2`）。
   - 同 `pref` 不允许混合不同 `protocol`（如 `protocol ip` 已存在，再加 `protocol ipv6` 同 `pref` 报 `Protocol mismatch for filter with specified priority`，`rc=2`）。
   - `tc filter del dev eth0 ingress pref N`（不带 `protocol`、`handle`、`chain`）会删除 **chain 0 下该 `pref` 的全部 handle/filter（跨 protocol）**；对 `chain != 0` 的 filter 不删除。

---


---

## 6. 详细发现（按严重度排序）

---

**— P1 级：严重缺陷 / livelock（1 项）—**
严重缺陷 / livelock（1 项）

### P1-1 AF_PACKET 收包循环忽略 `POLLERR`/`POLLHUP`/`POLLNVAL`：`eth0` 链路 down 时 `poll` 立即持续返回 `POLLERR` 而守护不调用 `recv`/`SO_ERROR` 清除错误 → 整个 link-down 期间死循环 100% 占满单核 CPU；若接口被注销（`NETDEV_UNREGISTER`）则守护永久失去收包并永久 100% 空转

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`x3-offloadd.c:1204-1219`（主循环 `while (!stopping) { int pr = poll(&pfd, 1, 100); ... if (pr > 0 && (pfd.revents & POLLIN)) { for (i<1024) recv... } ... }`）。
- **原因分析**：
  - 内核 `net/packet/af_packet.c` 的 `packet_notifier` 在收到 `NETDEV_DOWN` / `NETDEV_UNREGISTER` 通知时，会给绑定在该接口上的 AF_PACKET socket 挂错误（`sk->sk_err = ENETDOWN` 并入队错误 skb / `sk_error_report`）。对设置了 `sk_err` 的 socket，Linux `poll` 只要 `sk_err` 非零就**立即返回 `EPOLLERR`（0x8）**，不再阻塞等待 100ms 超时。
  - 清除该错误状态的方式是调用 `getsockopt(SO_ERROR)`（它会原子读走并清零 `sk_err`）或 `recv` 返回一次负 errno（`packet_recvmsg` 首句 `err = sock_error(sk)` 清掉 `sk_err`）。
  - 守护主循环只在 `pfd.revents & POLLIN` 置位时才调用 `recv`，`POLLERR` 单独出现（无数据包残留时就是 `0x8`）时**什么都不做**，于是 `sk_err` 永远清不掉，下一轮 `poll` 又立刻返回 `POLLERR` → 外层 `while (!stopping)` 紧密自旋。
  - 如果 `eth0` 被注销删除（`ip link del eth0`、驱动卸载重载、接口移入别的 netns），绑定旧 ifindex 的 socket 还会持续报告错误/无绑定状态；即便之后新建同名 `eth0`（ifindex 已变），旧 socket 也不会重新绑定到新接口。
- **触发条件/复现证据（在本机隔离 `unshare -Urn` netns 里直接运行原源码编译的完整守护 `e2e_daemon_opt`，假 `iw`、真 `tc`、真实 AF_PACKET socket 与内核 notifier）**：
  - 场景 1（`test_down_up_clean.py`）：启动守护 → 注入 250 帧让流正常装上规则（`before down rules: [200]`）→ 执行 `ip link set eth0 down` 保持 5 秒，通过 `/proc/<pid>/stat` 的 `utime+stime` 精确测 CPU：
    - **`eth0 down 5s: CPU usage = 99.8% of one core`**（正常空闲基线实测为 0.0–1.0%）。持续全程拉满一个核！
    - 随后 `ip link set eth0 up`（ifindex 不变）：CPU 立刻回落到 `0.0%`，新注入流重新能装上（`rules = [200, 201]`）。说明只要 `eth0` 因任何原因 down（netifd 重启、`ifdown`、链路管理动作等），期间守护就会烧满一个 CPU 核；若真机 CPU 持续高负载或软中断也挤在同一核，会影响转发与 WiFi 处理并增加耗电发热。
  - 场景 2（`test_del_recreate.py`）：`ip link del eth0` 后重新 `ip link add eth0` 并 `up` → 守护 `after del+recreate idle: CPU=100.3%`，随后向新 `eth0` 注入 250 帧 1460B 下行业务流（dport 42000）→ `rules after inject on recreated eth0: []`（**完全不再学习，永久失效**），空转持续到 SIGTERM 为止。
  - 辅助验证（`trace_af.c`）：链路 down 后 `poll` 返回 `revents=0x9`（`POLLERR|POLLIN`）或 `0x8`（纯 `POLLERR`），此时 `recvfrom` 返回 `errno=100 (Network is down)` 后错误标志被清除、`poll` 恢复正常阻塞；不做 `SO_ERROR`/`recv` 时 `poll` 一直立即返回 `0x8`。
- **严重度**：P1（`eth0` 链路 down 期间即可 100% 吃满单核；一旦接口被注销重建（ifindex 改变）则退化为**不可自愈的永久 100% CPU 死循环 + 永久停止收包学习**，只能重启进程恢复。属于明确的 livelock/错误处理缺陷，必须优先修）。
- **具体修复建议**：
  ```c
  int pr = poll(&pfd, 1, 100);
  if (pr < 0) {
      if (errno == EINTR) continue;
      logmsg("poll failed: %s", strerror(errno));
      usleep(100000);
      continue;
  }
  if (pr > 0) {
      if (pfd.revents & (POLLERR | POLLHUP | POLLNVAL)) {
          int so_err = 0; socklen_t sl = sizeof(so_err);
          getsockopt(fd, SOL_SOCKET, SO_ERROR, &so_err, &sl); /* clears sk_err */
          logmsg("packet socket event revents=0x%x err=%d (%s)",
                 pfd.revents, so_err, so_err ? strerror(so_err) : "-");
          if (pfd.revents & POLLNVAL) { stopping = 1; break; }
      }
      if (pfd.revents & POLLIN) {
          for (int i = 0; i < 1024; i++) {
              ssize_t n = recv(fd, buf, sizeof(buf), MSG_DONTWAIT);
              if (n < 0 && errno == EINTR) continue;
              if (n <= 0) break;
              handle_frame(buf, (int)n, t);
          }
      }
  }
  ```
  同时处理 `POLLERR` 时检查 `if_nametoindex(IFACE)`：若守护绑定的 ifindex 与当前 `eth0` ifindex 不一致（接口被重建），关闭旧 socket 重新 `socket`+`bind` 并重新设置缓冲/忽略出站选项（或在更新心跳确认连续失败后退出让 procd respawn，避免永久空转）。

---

**— P2 级：功能逻辑与状态自愈缺陷（5 项）—**

### P2-1 `iw dev` 输出非空但无 `type AP` 块时（如 `wifi reload`/hostapd 重启窗口、`phy#` 头行仍在或仅剩 `managed`/`wwan` 接口），`refresh_sta` 清空 `nsta` → `tick` 立即按 `station gone` 删除全部已装规则并释放全部流

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`x3-offloadd.c:318-321`（只在 `rc != 0 || !buf || !blen` 时保留旧表）、`:324-366`（`n_aps = 0` 重新解析 `type AP` 块）、`:368-369`、`:414-415`（循环后无条件 `nsta = nnew`），触发删除处在 `:978-989`。
- **原因分析**：作者已经为 `iw dev` 失败/空输出设计了保护（保留旧 `sta` 表），但判据用的是字节长度 `blen == 0`，而非“解析出的 AP 数是否为 0”。iw 的 `dev` 输出**始终带 `phy#N` 行**；在 `wifi reload` / hostapd 重启 / 无线接口重建过程中，只要 phy 节点还在而 AP netdev 暂时未创建（或尚未切到 `type AP`），`iw dev` 就以 `rc=0` 返回非空文本（如 `"phy#0\nphy#1\n"`，或只列出一个 `type managed` 的 `wwan` STA 接口——设备 `x3-mode wwan` 功能会创建该类型接口），`blen > 0` 从而绕过保护。解析结果 `n_aps = 0`，AP 循环不执行，`nnew = 0`，最终 `nsta = 0`。
- **后果**：`refresh_sta` 在 `tick` 内返回后紧接着进入同一个 `tick` 的 station-gone 循环（`:980-993`），对所有 `flows[i]` 调 `sta_ap(f->dmac)` 都得 `NULL` → 对每个 `installed` 流调用 `delete_rule(f, t, "station gone")` 删掉内核 tc flower 规则，随后 `flow_release(i)` 把 `bytes` 等全部清零释放。整机所有 AP 的已卸载流量瞬间被打回 CPU，恢复后还要各自重新在 CPU 上累计 256 KiB 才能重装。设备固件明确开启 `ieee80211k`/`bss_transition` 支持并带 `x3-wifi24`（2.4G 延迟 90s 启动）与 `x3-mode wwan` 功能，无线重配置期间部分/全部 AP 块缺失是现实场景而非臆测。
- **触发条件/复现证据（harness `harness_state.c` H1，ASan+UBSan 编译运行）**：
  - 2 个 AP（`phy0-ap0`、`phy1-ap0`）各有 STA、流已 `installed=1` 后：
    - 令 `iw dev` 返回空字符串（`blen=0`）调 `tick(110)`：`nsta=2 n_aps=2 rules_before=1 rules_after=1`（保护生效，不变）。
    - 令 `iw dev` 返回非空但无 `type AP` 块（`Interface wwan0 ... type managed`）调 `tick(120)`：`nsta=0 n_aps=0 rules_after=0 flow_count=0`（规则全删、流全释放）。输出原文见 `hs_out.txt`。
- **补充实测：部分 AP 接口暂时从 `iw dev` 消失同样触发（与 lead 自查 #10 交叉印证）**：本机 C harness `test_partial_ap.c`（ASan+UBSan）模拟 2 个 AP 各 1 条已装流（初始 `nsta=2 n_aps=2 installed=2 flow_count=2`），让 `iw dev` 返回 `"phy#0\nphy#1\n\tInterface phy1-ap0...type AP"`（`phy0-ap0` 暂时不在 `iw dev` 中，但 `phy0-ap0` 的 `station dump` 里 STA 依然在线）：一次 `tick(110)` 后结果为 **`nsta=1 n_aps=1 installed=1 flow_count=1`** —— `phy0-ap0` 那条仍在用的流被删规则并 `flow_release`！原因是 `:377`“保留旧 STA”只遍历当前 `ap_list` 里的 AP，完全没遍历上一次 `sta[]` 里有、本轮 `ap_list` 里没有的旧 AP。
- **严重度（校准为 P2）**：P2（偏高）。若整机 `wifi reload` 把所有 AP 拆掉，无线客户端本来也会断连，因此“全 0 AP”场景的大部分规则删除与真实断连重叠；真正误伤的是“部分 AP 接口/解析块瞬态缺失而 STA 其实仍在线”或“管理接口与 AP 共存、无线配置局部重载”的窗口，会造成整 AP 规则被批删 + 串行 `tc` fork 风暴 + 重新累计 256 KiB 回退。需修保护判据，但不需按进程崩溃级 P0/P1 定级。
- **具体修复建议**：
  1. 把“AP 列表有效”判据从 `blen > 0` 改为解析到至少 1 个合法 AP 接口（若历史上 `n_aps_old > 0` 而本轮解析 `n_aps == 0`，视为异常快照，保留旧 `n_aps`/`ap_list` 与旧 `sta` 表直接 `return`）。
  2. 进一步在 `tick` 的 `refresh_sta` 前记录 `old_nsta = nsta`；若刷新后 `nsta` 比旧值骤降（例如从 >0 掉到 0，或有旧 AP 本轮不在 `ap_list` 中），对“缺失的旧 AP”先逐个用 `if_nametoindex(old_ap)` 与 `iw dev <old_ap> station dump` 单独复核（或本轮跳过对该缺失 AP 旧 STA 的删除清理，加 20–30s 宽限期确认 STA 真离线再 `station gone`）。推荐最小补丁：
     ```c
     int old_n_aps = n_aps;
     // ... parse ap_list into local new_ap_list/new_n_aps instead of writing n_aps/ap_list directly ...
     if (new_n_aps == 0 && old_n_aps > 0) {
         /* iw dev hiccup / transient no-AP window: keep previous AP & STA tables */
         free(buf);
         return;
     }
     ```
     （把 `n_aps`/`ap_list` 改为先写入局部变量 `new_aps`/`new_n_aps` 验证非空后再提交到全局，避免半提交状态；同时为 `station gone` 增加连续 2 轮（≥20s）确认或 `if_nametoindex(ap)==0` 双确认。）

---

### P2-2 同一 STA MAC 同时出现在两个 AP 的 `station dump`（漫游重叠窗口）时：`sta` 表产生重复 MAC 项导致规则指错 AP + 坍缩守卫 `low_since` 每秒被清零而永久失效

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`refresh_sta` 写入 `sta` 未按 MAC 去重（`x3-offloadd.c:384-402`）；`sta_ap` 返回首个匹配项（`:418-424`）；`rate_check` 按 `cmac` 更新所有匹配 `si` 的 `rx_bytes/rx_ts`（`:842-854`）并在 `mbps < 0` 时重置所有匹配流 `low_since`（`:858-869`）。
- **原因分析**：
  1. `refresh_sta` 对每个 AP 的 `Station` 行直接 `newsta[nnew++]` 追加，不检查该 MAC 是否已被前一个 AP 加入。漫游（尤其 802.11k/v 引导换频，设备 `wireless` 配置 `ieee80211k=1`、`bss_transition=1`）过渡期内，旧 AP 的 mac80211 `sta` 表项尚未超时删除，新 AP 已建立关联 → 两份 `station dump` 同时含同一 MAC。
  2. `sta_ap(b)` 遍历 `sta[]` 返回第一个匹配 MAC 的 `.ap`。于是只要重复存在，流量一律被归属到 `ap_list` 顺序靠前的那个 AP（例如 2.4G `phy0-ap0` 在前，而 STA 实际已漫游到 5G `phy1-ap0`）→ `handle_frame`/`tick` 认为 `f->ap` 应是靠前的旧 AP（或保持错误 AP），下发 `mirred redirect dev phy0-ap0` 把下行流量重定向到 STA 已经离开的 AP → 黑洞/丢包，直到重复项消失后下一次 `tick` 才纠正。
  3. `rate_check` 对 `a=0`（AP0）dump 遇到 MAC M 时，内层 `for (int si = 0; si < nsta; si++)` 把所有 `sta[si].mac == M` 的项（含属于 AP1 的那个重复项）都执行 `sta[si].rx_bytes = rx_AP0; sta[si].rx_ts = t;`；随后 `a=1`（AP1）dump 也遇到 MAC M 时，再匹配这些 `si` 项，此时 `sta[si].rx_ts` 已经被本轮上一趟刷成 `t` → **`dt = t - sta[si].rx_ts == 0`** → `if (sta[si].rx_ts && dt > 0)` 不成立 → `mbps = -1` → 进入 `:858-869` 分支把该 STA 所有 installed TCP 流的 `low_since = 0; low_prev = 0`！同时 `sta[si].rx_bytes` 又被覆盖为 AP1 的计数器 `rx_AP1`。
  4. 于是下一秒 `a=0` 用 AP0 的 `rx_AP0` 去减上一秒末尾留下的 **AP1 计数器** `rx_AP1`（两个独立无线网卡的独立计数器相减！），产生无意义的跨计数器差值 `mbps`（可能伪造超高 `mbps` 把 `rate_peak` 推高，或负值/超大值），而 `a=1` 又固定把 `low_since` 清 0。
- **触发条件/复现证据（`harness_state.c` H2，ASan+UBSan）**：
  - 两个 AP 都报告同一 MAC `02:02:22:78:9f:1f`：`nsta=2`，`sta_ap` 返回 `'phy0-ap0'`（首项 AP）。即使 STA 实际在 `phy1-ap0`，`f.ap` 被设为 `'phy0-ap0'`，规则 `redirect dev phy0-ap0` 指错 AP。
  - 给该流 `rate_peak=400`，让 AP1 侧 STA 速率持续只有约 16 Mbps 跑 8 秒 `rate_check`：每秒 `low_since=0 low_prev=0 installed=1`，**8 秒内 `guard_dels=0`（守卫完全没触发）**；作为对照，同一速率去掉重复 MAC（仅 AP1 报告该 MAC）后，同样 400 Mbps 峰值 + 16 Mbps 低速**立即触发守卫删除（`control guard triggered? 1`）**。
- **严重度**：P2（特定窗口下规则转发到错误 AP 造成短时黑洞，同时抗坍缩保护静默失效；不会造成进程崩溃或内存破坏）。
- **具体修复建议**：
  1. `refresh_sta` 在 `newsta` 中按 MAC 去重：加入新 STA 前先在 `newsta[0..nnew-1]` 中查找同 MAC 项；若已存在，跳过重复（或若业务上需要精确 AP，保留有更新关联时间的 AP；简单做法：保留第一个并在后续 AP 中跳过）。若为了避免 `station dump` 顺序抖动把同一 MAC 在两个 AP 间来回切换，可用“非本 AP 当前安装流才接受”规则或保留第一个 AP 不变。
  2. `rate_check` 更新 `sta[si]` 计数器时同时限定 AP：`if (memcmp(sta[si].mac, cmac, 6) || strcmp(sta[si].ap, ap_list[a])) continue;`，避免跨 AP 覆盖时间戳与计数器。
  3. `refresh_sta` 结转 `rx_bytes/rx_ts` 时也限定同 AP（`:397` 目前只比 `mac` 不比 `ap`）：`if (!memcmp(sta[k].mac, newsta[nnew].mac, 6) && !strcmp(sta[k].ap, ap_list[i]))`，避免漫游到新 AP 继承旧 AP 的无线计数器（跨 AP 计数器不可比；不同 AP 计数器大小不同，虽 `rx < prev` 会走 reset 分支，但同 MAC 重新关联若计数器碰巧更大就会算出一次虚假的速率尖峰）。

---

### P2-3 `clsact` qdisc 丢失/未建立后守护永不重建：流量已回 CPU 但守护仍自认 `installed=true` 白等最长 60s；`reconcile` 拿到 rc=0 空列表后清状态触发连续失败，随后进入 300s 长退避（`clsact` 恢复后也长达 5 分钟不上硬件）

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`setup` `:1065-1068`（仅启动时尝试一次 `tc qdisc add clsact`）；`reconcile` `:935`、`:961-971`；`install_rule` `:501-522`；`tick` `:976-1013`（无任何 clsact 自检/重建逻辑）。
- **原因分析**：
  1. `clsact` 只会因外部原因消失或被替换，例如管理员或其他 QoS/带宽管理脚本执行 `tc qdisc del dev eth0 clsact` / `tc qdisc replace dev eth0 root ...`，或网卡/网络服务重配清空 qdisc。注意 **`clsact` 删除时挂在它上面的全部 flower filter 被内核一并删除**（同时 PPE 绑定也会被解绑）。
  2. 丢失瞬间到最长 60s 窗口内：守护 `flows[i].installed` 仍为 `true`、`pref_owner` 仍为 `1`、状态日志照常打印 `rules=N`（假阳性“已卸载”），期间流量实际已走 CPU，`offload_pass` 因 `f->installed` 分支只查 TTL（`t >= f->exp`，60s 到期）而不补装，`reconcile` 也要等满 60s 周期（`t - rec_ts >= 60`）才对账。
  3. `reconcile` 执行 `tc filter show dev eth0 ingress 2>/dev/null` 时，**本机内核实测在 `clsact` 不存在的情况下返回退出码 `0` 且 stdout 为空**（不是报错！已验证：`--- tc filter show before clsact exists --- rc=0`）。于是 `seen[]` 全 false，走 `!seen[p] && pref_owner[p] >= 0` 分支，把所有已装流置为 `installed=false, pref=-1` 并打印 `reconcile: pref=... vanished (will re-install)`。
  4. 随后守护在 `clsact` 不存在时调 `tc filter add dev eth0 ingress ...`（**本机实测返回 `rc=2`，stderr 为 `Error: Parent Qdisc doesn't exists. / We have an error talking to the kernel`；原始 netlink errno 对应 `-ENOENT`/`-EINVAL`**，且此时守护 `tc_wrap` 测试中目标语义下 `tc filter del pref` 也会失败）。`install_rule` 每次失败还会白白多跑一次 `del pref` 再重试一次 `add`（每次 `install_rule` 实际产生 **3 次子进程 exec：add→del→add**）；`f->tries` 很快达到 `MAX_TRIES=3`，触发 `FULL_RETRY_AFTER`（**300 秒**）长退避。
  5. 守护**从未在 `tick`/`reconcile`/`install_rule` 里重新执行 `tc qdisc add dev eth0 clsact`**（只在 `setup()` 里加一次）。所以即使管理员后来把 `clsact` 加回来，被长退避的流也要等满 `next_try`（最坏 300s）才能重新安装；若流量在退避期断断续续，`f->tries` 与 `next_try` 状态还会拉长恢复时间。
- **触发条件/复现证据**：
  - 原始 netlink `RTM_DELTFILTER` 测试（`nl_del_test.py`）：
    - `1) clsact empty, del pref 200 -> kernel nlmsgerr = -2`（ENOENT，`No such file or directory`）
    - `5) clsact ABSENT, del pref 200 -> kernel nlmsgerr = -22`（**EINVAL**，`Invalid argument`——**不含 `"No such file"`**！）
  - 目标 OpenWrt `tc` 使用 libnl-tiny `strerror` 分支：`-EINVAL` 输出 `RTNETLINK answers: Invalid argument`，因此当 `clsact` 丢失而某 flow `f->installed` 仍为 true 时（reconcile 前、或 `clsact` 刚丢的 60s 内 STA 离线/漫游/TTL 到期触发 `delete_rule`），`delete_rule` 的 `rc != 0 && !strstr(err, "No such file")` 判断会把 ENOENT/不存在的规则误判为 `delfail`：
    - 后果：`f->delfail = true; f->exp = t + 2;` 保持 `f->installed = true`、`pref_owner` 不释放；在 station-gone 路径（`:985-988`）`if (f->installed) continue;` 导致该流**连 `flow_release` 都跳过**，随后每 2s 由 `tick` 的 TTL 重试 `delete_rule`（直到 60s 后 `reconcile` 纠正 `installed`）。如果 `tc filter show` 又连续失败，`delfail` 永远循环下去。
  - 真机二进制 netns E2E（`run_e2e.py` / `run_e2e2.py`）：外部 `tc qdisc del dev eth0 clsact` 后，日志出现 `reconcile: pref=200 vanished (will re-install)`，关机日志 `del=0`（因为 reconcile 已把 `installed` 清掉，而 `sweep_prefs` 在缺失 clsact 上全部删失败）。用确定性 mock harness（`harness_state.c` H5）模拟 `tc add` 在 clsact 缺失持续返回 rc=2：`offload_pass` 在 `next_try` 退避（20s/300s）期间反复空转尝试，长退避期间 `clsact` 已恢复也不重装。
- **严重度**：P2（一次外部 qdisc 操作或配置脚本引起 `eth0` clsact 丢失，就会导致最长分钟级的卸载失效/恢复迟滞，期间守护还误报已装规则；且 `clsact` 不在时删除不存在规则被误判 `delfail`，白耗大量子进程）。
- **具体修复建议**：
  1. 让 `reconcile` 先确认 `clsact` 是否存在：检查 `tc qdisc show dev eth0 clsact`（或直接查看 `tc filter show` 输出/返回值与 `clsact_owned`），若 `clsact` 缺失则调用 `tc qdisc add dev eth0 clsact` 重建（成功则按所有权语义更新 `clsact_owned` 状态），不要在无 qdisc 时盲目把已装流标记 vanished 再让它们撞 `add` 失败。
  2. `reconcile` 周期（60s）过长导致外部删规则后盲信 `installed` 窗口最长 60s；可在 `offload_pass`/`tick` 加一个轻量校验或把 `reconcile` 间隔缩短（例如 15–20s），并在安装 `install_rule` 首次 `add` 失败时**只在 `strstr(err, "File exists")`（EEXIST）时才执行 `del pref` 重试**，其他错误（ENOSPC/EINVAL/Parent Qdisc doesn't exists）不做徒劳的 `del`（避免误删别人同 pref 的规则，并把失败 fork 数从每次 3 次降到 1 次，见 P2-3 第 2 点）。

---

### P2-4 `run_cmd_capture` 在 `realloc` 失败等“非 EOF、非达到 256 KiB”提前 `break` 时返回 `rc = pclose`（常为 0），`cmd_out_truncated` 判据只看 `len+1 >= 262144` → 半截输出被当作完整结果使用

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`x3-offloadd.c:278-306`（`if (!nb) break;` `:293`、循环顶部 `if (cap >= CMD_OUT_MAX) break;` `:289`、`:302-305` 返回 `pclose(p)`）、`:309`（`static bool cmd_out_truncated(size_t len) { return len + 1 >= CMD_OUT_MAX; }`），消费方 `refresh_sta` `:375`、`rate_check` `:822-823`、`reconcile` `:935-951`。
- **原因分析**：
  - 退出循环有 4 条路径：EOF/`r==0`、达容量 break（`len` 此时通常 = `262143`）、`realloc` 失败 `break`（`len` 可以是 16383、32767、65535、131071 等任意已读字节数）、以及 `fread` 内部 `read` 出错（如未设 `SA_RESTART` 的信号打断）导致 `r == 0` 但 `ferror(p)` 已置位（`run_cmd_capture` 从不检查 `ferror(p)`！）。
  - `if (!nb) break;` 之后 `run_cmd_capture` **照常调用 `pclose(p)` 并把 `rc` 原样返回**。如果子进程输出总长度 ≤（已读字节数 + 管道容量 64 KiB），子进程剩余输出能全部塞进管道并正常 `exit(0)`，因此 `pclose` 返回 **0**；同时 `len` 远小于 262143，`cmd_out_truncated(len)` 返回 **false**。
  - 对循环顶部 `cap >= CMD_OUT_MAX` break：当总输出落在 `[258048, 262143]` 区间且 `fread` 提前短读（非 EOF 的 read 错误）停在 `len < 262143` 时，`cmd_out_truncated(len)` 也为 **false**（即便正常 EOF 落在这个区间时恰好数据是完整的，判据碰巧没误报）。
- **后果**：
  - `reconcile`：48 条 IPv4+IPv6 flower 规则的 `tc filter show` 实测约 **19–21 KB（>16383 B）**。若在第一次 `realloc`（16 KB→32 KB，请求 32768 B）失败时输出已写完，`reconcile` 拿到 `rc=0`、`olen=16383` 的前 16 KB 文本——末尾若干条已安装 pref 不在其中 → `:961-970` 判定它们 `vanished`，执行 `pref_owner[p] = -1; f->installed = false; f->pref = -1; next_try = 0`，而**内核里的 tc 规则仍然存在**！下一 tick `offload_pass` 立即给这些流重装规则（`install_rule` 首次 `add` 撞 `EEXIST` → 走 `del pref` + 再 `add` 的重试路径），引发无谓的 `del+add` 抖动；若 `alloc_pref` 挑到的 pref 与旧残留 filter 不同 handle 还能叠加出同 pref 多 handle（见 P2-5）。
  - `refresh_sta`：单个 AP 若有约 14–20 个 STA，`iw station dump` 文本即超过 16 KB（每 STA 块含 Station/bytes/bitrate/signal/expected throughput/packets/connected time 等几十行，约 1–1.5 KB/STA；256 STA 时单 AP 输出可达 300 KB 量级）。`realloc` 失败得到前 16 KB 完整行 → `sta` 表只含前半截 STA → `tick` 紧跟着把后半截在线 STA 判为 `station gone` 删规则并 `flow_release`！
  - `rate_check`：同样拿到截断的 station dump 但 `cmd_out_truncated` 为 false → 未读到的 STA 本轮无采样（影响相对小）。
- **触发条件/复现证据（`test_proc.c` Test 2/3，直接调用原文件原样 `run_cmd_capture`，仅在编译期把 `realloc` 宏映射到可控失败包装函数，子进程设默认 `SIGPIPE`）**：
  - `realloc` 在 `>16384` 失败（模拟第一次扩容失败）：
    - 子进程输出 `N=17000`：`rc=0 olen=16383 trunc=0 partial_returned_as_success=1`
    - `N=20000`：`rc=0 olen=16383 trunc=0 partial_returned_as_success=1`
    - `N=40000`：`rc=0 olen=16383 trunc=0 partial_returned_as_success=1`
  - `realloc` 在 `>32768` 失败：`N=40000` → `rc=0 olen=32767 trunc=0 partial_returned_as_success=1`。
  - 子进程输出 ≥70 KB 时，因超出 64 KiB 管道容量子进程继续写收到 `SIGPIPE`，`pclose` 才返回非 0（`rc=36096` = exit 141，python 捕获了 SIGPIPE 后退出 141；纯 C 的 `iw`/`tc` 默认 SIGPIPE 直接被杀，`pclose` 状态为 13，同样 `!= 0`）。
  - 这也补充了 `CMD_OUT_MAX` 附近判据的现象：`N=262143` 时 `olen=262143 trunc=1`（完整数据反被判 truncated，无害只是本轮跳过）；`N=262144/300000` 时 `olen=262143 trunc=1`（正确判截断）。
- **严重度**：P2（触发需要内存分配失败/读错误，概率不高但后果是静默部分数据误当完整数据，直接误删在线 STA 规则/误判 filter vanished；且修复成本极低）。
- **具体修复建议**（可直接替换要点）：
  - 用显式 `bool *truncated`（或三态返回：0=完整成功、2=截断、-1=失败）表达截断，截断后先读完/丢弃剩余管道输出直到 EOF 再 `pclose`，既保证子进程不吃 `SIGPIPE` 正常退出，又不阻塞 `pclose`；`ferror(p)` 非零按失败处理：
    ```c
    static int run_cmd_capture(const char *cmd, char **out, size_t *outlen, bool *truncated)
    {
        if (out) *out = NULL;
        if (outlen) *outlen = 0;
        if (truncated) *truncated = false;
        FILE *p = popen(cmd, "r");
        if (!p) return -1;
        size_t cap = 16384, len = 0;
        char *buf = malloc(cap);
        if (!buf) { while (fgetc(p) != EOF) {} pclose(p); return -1; }
        for (;;) {
            if (len + 4096 + 1 > cap) {
                if (cap >= CMD_OUT_MAX) { if (truncated) *truncated = true; break; }
                size_t ncap = cap * 2 > CMD_OUT_MAX ? CMD_OUT_MAX : cap * 2;
                char *nb = realloc(buf, ncap);
                if (!nb) { if (truncated) *truncated = true; break; }
                buf = nb; cap = ncap;
            }
            size_t r = fread(buf + len, 1, cap - len - 1, p);
            len += r;
            if (r == 0) break;
        }
        int ferr = ferror(p);
        /* Always drain the rest so the child never blocks on a full pipe and pclose can reap it cleanly. */
        char sink[4096];
        while (fread(sink, 1, sizeof(sink), p) > 0) { /* discard */ }
        buf[len] = 0;
        int rc = pclose(p);
        *out = buf;
        if (outlen) *outlen = len;
        if (ferr) { free(buf); *out = NULL; if (outlen) *outlen = 0; return -1; }
        return rc;
    }
    ```
    调用方改为检查 `rc != 0 || !out || truncated`（`reconcile`/`refresh_sta` 遇 `truncated` 跳过本轮解析）。同理，旧签名若保留，`cmd_out_truncated` 不能再仅靠 `len` 判断。

---

### P2-5 `install_rule` 不带 `handle` 安装、`delete_rule`/`sweep_prefs`/`reconcile`/`install_rule` 失败重试均按裸 `pref` 删除（不带 `protocol`/`handle`/`chain`）——内核允许同 pref 多 handle 并存，一旦状态漂移会连锁误删与 `f->installed` 假阳性

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`install_rule` `:491-506`（`add` 参数无 `handle`，失败重试 `del` 仅带 `pref`）、`delete_rule` `:547`（`del` 仅带 `pref`）、`sweep_prefs` `:1032-1036`、`reconcile` `:943-951`（`seen[]` 只按 `pref` 布尔标记）与 `:958`、`:529`（`pref_owner[p] = 1` 布尔值而非 flow 索引）。
- **内核事实（本机 netns 真实 `tc` 6.1.0 与内核实测，脚本见 `measure_tc.sh`）**：
  1. `tc filter add dev eth0 ingress protocol ip pref 201 flower <5元组A>` 和 `<不同五元组B>` 在同 pref 下**可以并存**：第一次自动分配 `handle 0x1`，第二次自动分配 `handle 0x2`，两次均 `rc=0`。只有完全相同的五元组+参数才报 `File exists`。
  2. `tc filter del dev eth0 ingress pref 201`（不带 protocol/handle）会把该 pref 下 **所有 handle（`0x1` 和 `0x2`）一起删掉**，且不限 protocol（但仅 chain 0；实测 chain 1 的 filter 不受影响）。
  3. 同一 pref 不能混两种 protocol（已有 `protocol ip pref 200`，再加 `protocol ipv6 pref 200` 会失败：`Protocol mismatch for filter with specified priority`）。
- **原因分析（正常路径 vs 漂移路径）**：
  - 在严格单线程、所有 `tc` 操作都按预期执行的正常路径下，`alloc_pref()`（只挑 `pref_owner < 0`）+ `install_rule` 成功后置 `pref_owner=1` + `delete_rule` 成功后同时清 `installed=false`/`pref_owner=-1` 保持了 1 对 1 映射。**因此回答提示中的直接疑问：正常情况下 `reconcile` 删 stray pref（要求 `pref_owner[p] < 0`）不会删到 `flows[]` 里某个 `installed` 流的 pref**（因为 `installed` 为 true 时 `pref_owner` 必为 1），这条不变量本身成立（已用不变量断言在百万次随机流程中验证）。
  - 但是存在把内核状态与 `pref_owner`/`installed` 推入不一致的真实路径：
    - `reconcile` 只认 `pref` 存在（`seen[p]`），**不核对 pref `p` 上的 filter 五元组/action 是不是本流**（也没有匹配 handle/protocol）。若外部脚本/用户/其他工具在 pref 200–247 放了规则，或某条流 `f` 的规则被外部替换成了同 pref 的另一条规则：
      - 若 `pref_owner[p] >= 0` 且 `seen[p]` true → `reconcile` 什么都不做，守护一直以为 `f` 已卸载（假阳性，直到 TTL 60s 后 `delete_rule` 把**别人的规则**一并删掉）；
      - 若 `pref_owner[p] < 0` 且 `seen[p]` true → `reconcile` 按 `pref` 把**所有**该 pref 规则（包括用户手工在同一 pref 的合法规则）当 stray 删掉。同理启动 `sweep_prefs` 与关机 `sweep_prefs` 也会无差别删掉用户手放在 200–247 的非本守护规则（这点已知 pref 区间独占设计，但 `delete_rule` 在漂移状态下还会误删同 pref 的另一条守护规则）。
    - 一旦由于外部 `tc` 改动或上述部分输出误判（P2-4）导致某流被错误标记 `installed=false` 而内核旧 filter 仍在：下次 `install_rule` 若 `alloc_pref` 分到另一个空闲 pref，会对同一五元组装第二条规则（`pref` 不同或同 pref 不同 handle 均可能成功）；守护只追踪 `f->pref` 新值，旧 pref 只能等 60s 后的 `reconcile` 当 stray 清理。若 `delete_rule` 按 `pref` 删除，会把同 pref 下不属于这条流的所有 handle 一起删掉，而其它仍指向该 pref 的 `flows[]` 项不会同步置 `installed=false`（`delete_rule` 只清传入的 `f`），`pref_owner` 也被置 `-1` 使后续 `reconcile` 的 `else if (!seen[p] && pref_owner[p] >= 0)` 分支不再触发，**残留的 `installed=true` 流成了无人认领的假阳性，直到 60s TTL 才能解脱**。
- **严重度**：P2（单看正常路径概率低，但与 P2-4 部分输出、外部 `tc` 操作、多 handle 语义叠加时会产生难以自愈的跨流误删和规则/状态脱钩；内核语义已通过真 `tc` 实测证实）。
- **具体修复建议**：
  1. 给每个 pref 使用**固定 handle**（例如 `handle 1` 或 `handle = pref` 的 hex，flower 会自动带 handle）安装规则：在 `args` 中 `"pref", prefs` 后加 `"handle", prefs_h`（或用固定 `handle 0x100` 前缀派生）；删除时精确按 `protocol` + `pref` + `handle` + `flower` 删：
     `tc filter del dev eth0 ingress protocol <ip|ipv6> pref <N> handle <H> flower`
     （注意目标 `tc` 实测/反编译：带 `handle` 删除时必须同时给出 filter kind `flower`，否则报 `Must specify filter type when using "handle"`；若不传 `handle` 至少加 `protocol` 和 `flower` 限定，避免跨协议误删）。
  2. `pref_owner[p]` 存 **flow 槽索引 + 1**（0 表示空闲）而不是布尔 `1`，这样 `reconcile`/`delete_rule` 可以直接找到唯一拥有者；`delete_rule` 成功后除清 `f` 外同时校验 `pref_owner` 是否仍指向 `f` 才清，避免误清共享 pref。
  3. `install_rule` 的失败重试 `del` 只在 stderr 含 `"File exists"` 时执行，并限定 `protocol`（见 P2-3 第 2 点），防止非 EEXIST 错误下乱删 pref。

---

**— P3 级：可靠性/性能/开销与优化（7 项）—**

### P3-1 `run_tc` 与子进程无超时 + EINTR 重试无视 `stopping`：`tc`/`iw` 卡住时守护主循环与关机清理全部卡死，procd `term_timeout=10` 超时 SIGKILL 会留下已绑定硬件的残留 flower 规则

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`run_tc` `:254-272`（`read` 对 EINTR 无条件 `continue`、`while (waitpid(pid, &st, 0) < 0 && errno == EINTR) {}`）；`run_cmd_capture` `:282-302`（`popen`+`fread`+`pclose` 无超时）；`cleanup` `:1072-1088`、`sweep_prefs` `:1030-1038`。
- **原因分析**：
  - 所有子进程调用（`run_tc` 的 `tc filter add/del`、`popen` 的 `iw station dump` 和 `tc filter show`）都是同步阻塞执行，没有任何超时机制（无 `alarm`、无 `poll` 限时、无 `waitpid(WNOHANG)` 循环+定时 `kill`）。
  - 内核 RTNL 锁被其他进程长期占用（例如其他脚本在持锁操作网络、WiFi 驱动 `ndo_setup_tc` 卡在硬件寄存器/FoE 锁、驱动死锁）、或 `iw` 在 nl80211 dump 等待固件响应卡死时，`read`/`waitpid`/`fread`/`pclose` 一直阻塞。
  - 信号处理函数（`:1182-1185` 的 `sigaction` 未设置 `SA_RESTART`）收到 `SIGTERM`/`SIGINT` 后虽然把 `stopping = 1`，但 `run_tc` 的 `read` 遇到 `EINTR` 直接 `continue`、`waitpid` 遇到 `EINTR` 直接循环——**完全忽略 `stopping`**，继续死等子进程结束；`run_cmd_capture` 的 `pclose`（musl/glibc 内部对 `waitpid` 的 EINTR 重试）同理死等。**另外，在 `cleanup()` 执行期间重复发送 `SIGINT`/`SIGTERM` 也无法加速打断清理**：`on_sig` 只把已经是 `1` 的 `stopping` 再次置为 `1`，不会把信号恢复为默认终止动作，而 `cleanup` 的循环既不检查 `stopping` 也会在其调用的 `run_tc` 里遇 `EINTR` 继续等待。
  - 关机时 `cleanup()` 先对最多 48 条 installed 流逐条 `delete_rule`（48 次 `run_tc`），再调 `sweep_prefs()` 跑 48 次 `run_tc` 删除 pref 200–247，若 `clsact_owned` 再 1 次 `qdisc del`，**最坏串行 fork/exec `tc` 达 97 次**（若 add 重试失败后 cleanup 中状态混乱，更多）。本机 x86_64 高性能 CPU 上隔离 netns 实测（`e2e_daemon_opt` + 两层 wrapper 的偏重场景）2 条规则 shutdown 也要 472–615 ms（发起 50 次 wrapper 调用）；不带 wrapper 的 48 次纯 `/usr/sbin/tc filter del` 循环在 x86 上实测 `real 0m0.074s`（本机很快），但**目标 ARM Cortex-A53/A7 级 CPE CPU 上动态链接 `tc`（309 KB + musl loader + libnl）单次 exec 实测要十几到几十毫秒**——48–97 次顺序 exec 在目标机上轻松达到 **1–3 秒**。
  - OpenWrt procd 配置（目标 `/etc/init.d/x3-offloadd`）：`procd_set_param term_timeout 10`、`procd_set_param respawn 3600 5 5`。一旦某个 `tc`/`iw` 子进程卡住（或 `clsact` 异常导致 97 次 `run_tc` 内若干次慢调用）超过 10 秒，procd 会发 `SIGKILL`：
    - `cleanup()` 还没跑到 `sweep_prefs()` 就被杀 → 内核里**残留的 tc flower 规则（带 `skip_sw`，已绑 FOE 硬件转发）不会被清理**；
    - 这些残留规则继续把匹配五元组的流量在 PPE 硬件里 `mirred redirect` 到旧的 `phyX-apY`，而守护进程已死，不再执行 TTL/漫游/离线清理/坍缩保护！若 STA 已离线或漫游走，流量被错误重定向到没有该 STA 的 AP 上黑洞转发；`sweep_prefs` 只有下次守护启动时才跑。若管理员当时是执行 `/etc/init.d/x3-offloadd stop` 想关停卸载，结果规则留在硬件里继续跑——属于**静默失控状态**。
- **具体修复建议**：
  1. 用自建的 `spawn_wait_capture`（`pipe2(O_CLOEXEC)` + `fork` + `execv` 直接执行 `tc`/`iw`，不经过 `/bin/sh`）替代 `popen` 和裸 `run_tc` 等待：父进程用 `poll(pipe_read, ..., 剩余预算)` 收数据，配合 `waitpid(pid, &st, WNOHANG)` 循环与单调时钟超时（例如 `tc` 500ms–1500ms、`iw` 1000ms 超时，超时后 `kill(pid, SIGKILL)` 并回收）；收到 `SIGTERM`（`stopping`）时立即 `kill(pid, SIGKILL)` 跳出，保证关机在极短时间内完成。
  2. `cleanup()` 去掉逐流 `delete_rule` 与 `sweep_prefs` 的重复删除：既然随后 `sweep_prefs` 已经把 pref 200–247 全删一遍，逐流 `delete_rule` 纯属重复（最多省掉 48 次 fork/exec）。直接调用一次精简的 `sweep_prefs`（只针对当前 `pref_owner` 标记在用的 pref，通常 0–48 次；或对 pref 批量通过 netlink 一次发送 `RTM_DELTFILTER` 消息，0 子进程）即可把正常关机压到毫秒级。
  3. 在 `setup()`/`main()` 开头（`setup()` 之前！）就安装 `SIGTERM`/`SIGINT` 处理函数：当前在 `:1159` 先跑 `setup()`（3 次 insmod + 1 次 qdisc add + 48 次 sweep_prefs `tc` fork），`:1184` 才注册信号。启动阶段若收到 SIGTERM（例如刚启动就被 procd 停掉），默认动作直接终止进程且不执行 `cleanup()`。

---

### P3-2 `cleanup()` 与 `sweep_prefs` 停机清理会产生最多 97 次串行 `tc` 子进程，并且注释声称“不拆他人过滤器”与 `clsact` 实际行为不符（`clsact_owned=1` 时 `qdisc del` 连同用户后加的 pref 50 等外部 filter 一起删掉）

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`cleanup` `:1072-1088`、`sweep_prefs` `:1030-1038`、`setup` `:1065-1069`。
- **原因分析与事实核查（直接回答“stop 后 `sweep_prefs` 是精确删 pref 200–247 还是粗暴 flush”）**：
  - `sweep_prefs` 源码 `:1032` 循环 `for (int p = PREF_FIRST; p <= PREF_LAST; p++)`，逐个执行 `tc filter del dev eth0 ingress pref <p>` —— 是 **48 个固定 pref 的循环删除**，**不是** `tc filter flush dev eth0 ingress` 那种清空所有 pref 的粗暴 flush；chain != 0 或 pref <200 / >247 的规则不会被 `sweep_prefs` 直接点名删。
  - 但在该 pref 范围内，`tc filter del ... pref N` 不带 `protocol`/`handle`/`flower`，**会把这个 pref 下所有 protocol、所有 handle 的 filter 一起删掉**（本机 netns 实测验证），即用户在 chain 0 手工配的 `u32`/`flower`/`bpf` 规则只要用了 200–247 就会被启动/停止/`reconcile` 无差别清掉（pref 200–247 区间独占为已知设计约定，需文档明确“勿手工占用 200–247”）。
  - **超出 200–247 的用户规则也会被停机删掉**：`cleanup()` 的注释（`:1079-1080`）写 *"Only remove clsact when this daemon created it, so a user qdisc or another tool's filters on eth0 are not torn down on stop/restart"*。这只在“用户 qdisc 是守护启动前就存在的 clsact（此时 `qdisc add` 失败 `clsact_owned=0`）”时成立。如果 `clsact` 是守护启动时创建的（`clsact_owned=1`），运行期间用户往同一个 `clsact` ingress 上加了任何手工 filter（哪怕在 pref 50，不在 200–247），守护退出时 `:1081-1083` 执行 `tc qdisc del dev eth0 clsact` 会把**整个 qdisc 连同用户后加的 filter 全部删除**。
- **停机子进程数量放大**：`cleanup` 先对 `flows[]` 里每个 `installed` 流调用 `delete_rule`（最多 48 次 `run_tc` = 48 个 `tc` 进程），紧接着又调 `sweep_prefs()` 把 200–247 **全部 48 个 pref 再删一遍**（无论该 pref 是否有规则、是否刚删过，每个不存在的 pref 还会产生一次失败 netlink 往返），最后若 `clsact_owned` 再删 qdisc → **总共最多 `48 + 48 + 1 = 97` 次串行 fork/exec `tc`**！其中 48 次逐流 `delete_rule` 与后面的 `sweep_prefs` 完全重复（`sweep_prefs` 已经覆盖了全部已装流的 pref）。
- **复现证据**：
  1. `harness_misc.c` M3（统计 `run_tc` mock 调用）：48 条 installed 流调用一次 `cleanup()` → `tc filter del calls=96`，`tc add=0`（若有 `clsact_owned=1` 再加 1 次 `qdisc del` → 97 次 `tc`）。
  2. 真实 `tc` netns 验证（命令序列记录于审计终端）：守护视角 `qdisc add clsact`（`clsact_owned=1`）→ 用户手工添加 `pref 50 u32` 与 `pref 201 flower` 两条规则（`tc filter show` 可见 2 条）→ 执行守护 `cleanup` 等效序列（`sweep_prefs` + `qdisc del clsact`）→ `tc filter show dev eth0 ingress` **输出为空，pref 50 的用户 u32 规则也被连带删除**；pref 201 规则被 `sweep_prefs` 删除（无需 qdisc del 也会丢）。
  3. 启动路径同样浪费：`setup()` 每次启动都跑 48 次 `tc filter del`（`sweep_prefs`），哪怕系统中一条守护规则都没有（全新开机常态），48 个 `tc` 进程里 47–48 个都只是在删不存在的 pref 并返回 ENOENT（本机 x86 循环 48 次已需 ~74 ms，目标 ARM 上约 0.5–1.5s 启动阻塞）。
- **具体修复建议**：
  - 停机清理只调一次 `sweep_prefs()`（删掉 `cleanup` 开头的逐流 `delete_rule` 循环），或更好：先 `tc filter show` 一次（或直接查 `pref_owner` 数组），**只对 `pref_owner[p] >= 0` 的 pref 发删除**；能一次 `tc -batch -`（通过 stdin 批量输入多条 `filter del ...` 命令，仅 1 次 fork/exec）或进程内 netlink 批量发送 `RTM_DELTFILTER` 把 48 次调用压成 **1 次或 0 次子进程**。这样关机耗时从秒级降到毫秒级，远离 procd `term_timeout=10` 的 SIGKILL 线。
  - 启动 `sweep_prefs()` 同理：先 `tc filter show dev eth0 ingress` 拿到现存 pref 集合，只删实际存在且在 200–247 内的 pref（开机 0 残留时 0 次删除调用）。
  - `cleanup()` 注释修正为准确描述（`clsact_owned=1` 时删 qdisc 会移除其上所有 filter）；若希望不波及后加的用户 filter，可只删除自己的规则（按 `protocol`/`flower`/handle 精确删）而不删整个 `clsact`（保留空 qdisc 开销极小且更安全），或文档明确 `clsact` 为守护专用。

---

### P3-3 `min_udp` 配置 1..64 拒绝 0，用户无法关闭 UDP offload（`min_udp=64` 也不是关闭，凑齐 64 条活跃 bulk UDP 流仍会卸满 48 条）；`min_tcp` 无上限、配置/CLI `strtol` 缺 `ERANGE` 与 `INT_MAX` 检查，异常数值在 32 位目标与 64 位主机上表现相反

- **位置**（`/tmp/m3k/x3-offloadd.c`）：宏 `MIN_UDP` `:52`、变量 `min_udp` `:69`（`MIN_UDP` 全文件仅 `:52`、`:69` 两处出现，之后统一使用运行时变量 `min_udp`）；配置解析 `:1120-1125`、CLI `:1137-1144`；门控 `offload_pass` `:764`、`:779-784`；头部注释 `:10`。
- **实测与语义分析**（均经真实 `main` 函数在隔离 netns 运行验证，脚本 `run_cli_tests.py`；以及 `test_minudp.c` harness）：
  1. **关闭 UDP offload 的办法：没有配置项可彻底关闭 UDP offload。**
     - `min_udp=0` 因 `iv >= 1` 被拒绝，忽略后 `min_udp` 保持默认 1（实测 `min_udp=0` 启动日志 `min_udp=1`）；`min_udp=65` 被拒绝（实测仍 `min_udp=1`）；`min_udp` 合法区间被硬编码为 `1..64`。
     - 即便用户把 `min_udp` 配成最大值 `64` 试图“变相关闭”，也**关不掉**：`offload_pass` 的 `bulk_udp[si]` 统计的是“该 STA 所有 `bytes >= THRESHOLD` 且 `active`（20s 内有 CPU 帧）的 UDP 流”（`:759-764`，不区分是否已安装、也不要求候选已安装），同一个 STA 若有 64 条并发活跃 bulk UDP 流，`nu >= min_udp` 即成立，就会开始装规则。
     - 源码头部注释 `:10` 只写 `UDP：任一 bulk UDP 流即可卸载（min_udp=1）`，配置文件/文档未说明 `min_udp` 的可配范围或如何停用 UDP offload。建议明确支持 `min_udp=0` 表示**禁用 UDP 卸载**并在 `offload_pass` 对 UDP 加 `if (min_udp == 0) continue;`（或单独 `udp=0/1` 开关），同时文档写明区间与含义。
  2. **纠正一条流传的说法（避免 lead 自查误导）**：lead 自查线索 5 里写“`min_udp` 允许 64 > 48 个 pref，导致 `min_udp=49` 永远不可能满足”。**这个说法不准确**——`min_udp` 比较的是同 STA **候选活跃 bulk UDP 流数 `nu`**，不是已安装规则数！`harness` 实测：单 STA 同时有 60 条 `bytes >= THRESHOLD` 且 `active` 的 UDP 流，设 `min_udp=50` → 成功安装 **48 条规则**（受 pref 48 上限截断，其余候选流 `next_try = t+5` 退避）。所以 `min_udp=49..64` 是能触发的（只是最高同时装 48 条）。`min_tcp` 同理。
  3. **`min_tcp` 无上限**（`:1124` 只有 `iv >= 1`，CLI `:1140` 只有 `v >= 1`）：实测 `min_tcp=999999` 原样接受（启动日志 `min_tcp=999999`），导致 TCP offload 事实上永不触发；若用户本意是关闭 TCP 卸载，应当显式支持 `min_tcp=0` 表示关闭 TCP（当前 `min_tcp=0` 也被忽略，无法关 TCP 卸载！），或给一个合理上限并在超限时打告警日志而不是静默接受。配置文件顶部注释也没有说明 `min_tcp=0` 被拒。
  4. **`strtol` 溢出/ERANGE 边界**：
     - 配置解析 `:1120-1122` 检查了 `lv < INT_MIN || lv > INT_MAX`，但**没把 `errno` 置 0 并检查 `errno == ERANGE`**。在 32 位 ARM 目标（ILP32，`long` 与 `int` 同为 32 位）上，`min_tcp=99999999999999999999` 使 `strtol` 饱和返回 `LONG_MAX == INT_MAX (2147483647)`，`lv > INT_MAX` 为 false → 通过检查，`min_tcp` 被设成 `2147483647`；而在 64 位主机上 `lv = LONG_MAX > INT_MAX` 被拒绝（本机实测 `min_tcp` 保持 1）——同一配置在 32 位与 64 位行为不一致。
     - CLI 位置参数 `:1139-1141` 只检查 `end && *end == 0 && v >= 1` 后直接 `min_tcp = (int)v`：**未检查 `v <= INT_MAX` 与 `errno != ERANGE`**。本机 64 位实测传参 `99999999999999999999`：`strtol` 返回 `LONG_MAX`（64 位 `0x7fffffffffffffff`），`(int)v` 截断为 `-1`，随后 `:1144` `if (min_tcp < 1) min_tcp = 1;` 把它兜底成 **`min_tcp=1`（开启单流即卸载！）**；而在 32 位目标上会饱和为 `INT_MAX`（完全不开卸载）。超大无意义数字反而可能触发单流卸载，存在安全风险边际。
     - 附带实测：位置参数与 `--single` 有从左到右的顺序依赖（`5 --single` → `min_tcp=1`；`--single 5` → `min_tcp=5`；`--diag 5` 把 `5` 当作位置参数把 `min_tcp` 改为 5）。`--single` 覆盖 `min_tcp` 属前审已知行为，仅提醒 `init.d` 若以后加参数需注意顺序。
- **具体修复建议**：
  - 统一配置与 CLI 的正数范围检查：`errno = 0; long lv = strtol(...); if (end == v || *end != '\0' || errno == ERANGE || lv < 0 || lv > INT_MAX) continue/ignore;`。
  - 允许 `min_udp = 0` 与 `min_tcp = 0` 表示关闭对应协议卸载（在 `offload_pass` 门控加 `if (f->proto == 17 ? min_udp == 0 : min_tcp == 0) continue;`，或在读配置时把 0 转成 `INT_MAX` 并打一行明确日志“UDP offload disabled”），非零值限定合理上限（如 `1..MAX_FLOWS` 或 `1..1024`）并在文档中写明。
  - 在 `main` 启动日志前若配置了超界值导致未生效，输出一行 `config: ignoring invalid ...` 到 stderr，避免“改了配置但启动日志才发现没生效”。

---

### P3-4 `rate_check` 一旦任一 STA 需要守卫就对所有 AP 每秒 `popen("sh -c iw ...")`（含无流量的多余 AP），叠加 `O(STA×MAX_FLOWS)` 内层重复扫描，24/7 长期消耗子进程 CPU

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`rate_check` `:795-824`（`need` 判断 `:800-815` 与 `for (int a = 0; a < n_aps; a++)` 全 AP 循环 `:816`），`run_cmd_capture` `popen` `:282`；`refresh_sta` `:370-382`；`tick` 调用周期 `:1000-1003`。
- **原因分析与实测确认的频率/触发条件**：
  1. `tick` 由 `:1215` `tms - last_tick_ms >= TICK_MS`（200 ms）驱动；`rate_check` 由 `tick` 里 `if (t != rate_ts) { rate_ts = t; rate_check(t); }` 调用 —— **约每 1 秒一次（1 Hz），不是每 200 ms 一次**（这点实现正确）。
  2. **“什么条件下会 fork `iw`”**：`single_guard=0 && diag=0` → 立即 `return`（0 子进程）；`single_guard=1 && diag=0`（M5 默认）→ 扫 `flows[]` 算 `need`，仅当存在“恰好 1 条 installed TCP 流”的 STA 时 `need=true` 才去采样；**但一旦 `need=true`（哪怕只有 5G `phy1-ap0` 上 1 个 STA 装了 1 条 TCP 流），`for (int a = 0; a < n_aps; a++)` 对所有 `n_aps` 个 AP 无差别执行 `popen("... iw dev <ap> station dump 2>/dev/null")`**，完全不检查该 AP 是否有 installed TCP 流、是否有单流需求，甚至没有 STA。`diag=1` 时即便 `single_guard=0`、整机 `rules=0` 也对所有 AP 每秒 `iw`。
  3. **AP 选择错误的直接实证**：
     - `harness_misc.c` M1：3 个 AP 中只有 `phy1-ap0` 有 1 条单流 TCP，跑一次 `rate_check` 产生 **3 次 `iw station dump` popen**（`queried APs: phy0-ap0, phy1-ap0, phy2-ap0`，其中 2 个多余）。
     - 真机交叉印证（`audit2-runtime` `runtime_report.md` §1，`cgroup.procs` 高频轮询捕获子进程 PID 与 CPU）：
       - 默认 2 AP 机器上只要有任一 STA 满足单流守卫，`rate_check` 每秒固定 fork `phy0-ap0` 与 `phy1-ap0` 各 1 次 `iw`（捕获记录每次 ~30 次/30s，两 AP 对称执行）。
       - 每次 `popen` 的实测进程链为：守护 `fork()` → 子进程初始 `comm=sh`（`sh -c /usr/sbin/iw dev ... station dump 2>/dev/null`）→ `execve /usr/sbin/iw`：**1 次 `fork` + 2 次 `execve`**。2 AP 每秒就是 **2 次 fork + 4 次 `execve`/秒**，24/7 下仅 `rate_check` 即约 **34.5 万次 `execve`/天**（外加 `refresh_sta` 每 10s 的 `1+n_aps` 次 `popen` 与 `reconcile` 每 60s 的 1 次 `popen`，合计另增约 8 万次/天）。
       - 真机实测子进程 CPU：`sh -c iw` 平均 **~7 ms CPU / ~9.5 ms 墙钟** 每次（直接 `iw` 为 ~5.5 ms CPU / 6.5 ms 墙钟，即**去掉 `/bin/sh` 层每次能省 ~1.5 ms CPU 与 1 次 `execve`**）；2 AP 每秒 `iw` 使 `rate_check` 带来 **~20–25 ms CPU/秒 ≈ 2–2.5% 单核持续占用**。若未来 `n_aps` 达上限 8 个，光 `rate_check` 就要吃掉约 8% 单核。
  4. **`rate_check` 内部扫描复杂度**（不是灾难级 O(2048²) 全跑满，但仍可降为线性）：
     - `need` 计算 `:802-813`：外层最多扫 2048，内层 `j` 循环对 installed TCP 流扫 2048；最多只有 `PREF_COUNT=48` 条 installed TCP 流，所以内层最多执行 48×2048 ≈ **98k 次**简单判断/秒，且一旦找到任一 `n==1` 的 STA 就提前 break（轻负载下几百次就退出）。
     - 每 STA 处理循环 `:861-868`（`mbps<0`）和 `:872-918`：对 `station dump` 里出现的每个 STA 都扫一遍 `MAX_FLOWS`（2048）找它的第一条 installed TCP 流；找到后内层 `k` 再扫 2048 计数 `n` 然后 `break`（`n!=1` 直接 break、处理完单流也在 `:917` break，所以**内层 `k` 循环每个 STA 最多跑一次**，不会嵌套跑满 2048²）。真实最坏开销约为 `O(STA总数 × MAX_FLOWS)` ≈ 256×2048 ≈ **52 万次判断/秒**（含大量无 installed 流 STA 的空扫）——每次几毫秒级，可轻松降到 `O(MAX_FLOWS + STA)`。
  5. 每次 `popen` 在 `run_cmd_capture` 里还会 `malloc`/`free` 16 KB–32 KB 堆缓冲（5 STA 的 `iw` 输出约 15–25 KB 会触发一次 `realloc` 到 32 KB），高频调用加剧堆碎片与软页表操作。
- **严重度**：P3（明确的 24/7 资源浪费/性能优化项，非功能正确性错误；默认配置下只要长期挂着单流 TCP 卸载就会持续发生）。
- **具体优化建议**：
  1. `need` 预扫描改为一次 `O(MAX_FLOWS)` 遍历：用临时数组（按 `sta_index_by_mac` 或 MAC 小哈希映射到 `0..nsta-1`）统计每个 STA 的 installed TCP 流数 `cnt[si]` 与该 STA 的单流代表槽 `last_idx[si]`，同时标记“该 STA 所在 AP 是否需要 `iw`”（`need_ap[]`）。只为 `need_ap[i]` 为真的 AP 调 `iw`（3 AP 例从 3 次降到 1 次，2 AP 单 5G 流从 2 次降到 1 次）；采样内层直接用 `cnt[si]` 判断 `n==1`，消除所有嵌套扫描。
  2. 用 `fork` + `execv(IW_PATH, argv_iw)` 直接接管道读取 stdout（复用 `run_tc` 的无 shell exec 结构）替代 `popen("... 2>/dev/null")`，省掉 `/bin/sh` 这一层 exec（真机实测每次可省 ~1.5 ms CPU 与 1 次 execve），并顺带支持超时 kill（见 P3-1）。更进一步可直接通过 nl80211 socket 发 `NL80211_CMD_GET_STATION` dump，彻底 0 fork（改动较大，作为长期优化备选）。
  3. `diag=1` 即便无流也要跑 `iw` 是设计用途（调试看全量 STA），但建议启动日志打印一行提示 `diag=1 enabled: will fork iw every second for all APs` 提醒别忘关。

---

### P3-5 60s TTL 到期时同批安装的流全部同时 `del` + `re-add`：周期性全体回退 CPU、PPE FOE 反复解绑/重绑与子进程爆发（错峰抖动与 `reconcile` 自愈可替代盲刷）

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`install_rule` `:527`（`f->exp = t + RULE_TTL`，同批同秒安装的流得到完全相同的 `exp`）、`offload_pass` `:776-777`、`tick` `:1004` 与 `:1008-1009`（两处重复 TTL 检查）。
- **原因分析与边界实现说明**：`已安装规则保留到 60s TTL` 属 M5 已明确的设计取舍，**本条不重报该设计本身，只针对其实现边界的“齐刷刷同批到期 + 双处冗余 TTL 判断”提优化**。同一批并行连接（如 `iperf3 -P 8/16/38`、测速多线程）几乎在同一秒达到 256 KiB 并在同一 `tick` 装上规则，得到相同的 `f->exp`；60s 后它们在同一 `tick` 全部到期被删除，直到下一拍重新装上。
- **证据**：
  1. 本审计 harness（`test_misc2.c` 修复 `filter show` mock 后）：16 条流在 `t=100` 同批装上 → `t=100: tc add=16, installed=16`；`t=160: tc del=16, installed=0`（**同一 tick 内 16/16 全部变未安装**）；`t=161: tc add=16, installed=16`。`tick` 内同步 `fork/exec tc` 的耗时本身（每条几~几十 ms）就额外拉长了回退窗口。
  2. **真机实测交叉印证（`audit2-runtime` 38 并发 TCP 流测试，`runtime_report.md` §3，只读引用）**：38 条流 `+60s/+61s/+62s` 内集中出现 **38 次 `del (ttl)` + 38 次 `add`**（**2.5 秒窗口内 38/38 全体删除并重装**）；包含 TTL 波的 12.5s 切片子进程 CPU（`cutime+cstime`）跳增 **+44 jiffies（0.44s）**，而普通 12s 切片只增 ~3–5 jiffies；主线程 `ut_st` 增 124 jiffies（平时 ~55）。流量回落到 CPU 再装期间，约 1 Gbps 业务短暂改走 Linux bridge/CPU 转发并重新绑定 PPE FOE。
  3. 代码冗余：`offload_pass` `:776` 已做 `if (t >= f->exp) delete_rule(f, t, "ttl")`，`tick` `:1009` 对剩余未删的又做一遍同样的 `if (t >= f->exp) delete_rule(f, t, "ttl")`；两处只相差中间一个 `offload_pass` 分支，维护时容易出现改一处漏一处的漂移。
- **严重度**：P3（规律性性能/抖动开销与 PPE  churn，不是状态机错误；38/38 在 ≤2.5s 内能装回，属于明确可量化的效率优化项）。
- **优化建议**：
  - **首选（真正不拆规则）**：`reconcile` 已经每 60s 用 `tc filter show` 核对内核规则是否还在（规则消失会自动标 `installed=false` 重装）。既然已有 `reconcile` 自愈兜底，健康且仍有流量的规则没必要每 60s 主动删一次重装——可只对 `reconcile` 发现的消失规则重装，把 TTL 作为“超长时间无内核确认/异常兜底”的更长上限，或仅在确认规则已失效/驱动需要周期探活时才刷新。
  - **次选（保留 TTL 但错峰）**：安装时给 `exp` 加确定性错峰偏移，例如 `f->exp = t + RULE_TTL + (int)(flow_hash(f) % 13);`（散到 60..72s，同批不再撞同一秒），并删掉 `offload_pass` 里重复的 TTL 分支（统一只由 `tick` 一处负责 TTL 过期删除，逻辑单一）。

---

### P3-6 抓包未过滤 `PACKET_OUTGOING` 也未挂 BPF：守护会把 `eth0` 上“发出的帧”也喂进 `handle_frame` 计数；未读取 `PACKET_STATISTICS` 内核丢包计数不可见

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`main` socket/poll/recv `:1160-1213`（`socket(AF_PACKET, SOCK_RAW | SOCK_CLOEXEC, htons(ETH_P_ALL))` 绑定 `eth0`，`recv(fd, buf, sizeof(buf), MSG_DONTWAIT)` 不带 `sockaddr_ll`，直接 `handle_frame(buf, (int)n, t)`）；`handle_frame` `:630-632`。
- **分析与证据**：
  - AF_PACKET 绑定到 `eth0` 的 `ptype_all` tap **同时投递 `PACKET_HOST`（收）与 `PACKET_OUTGOING`（发，`dev_queue_xmit_nit`）帧**（见 Linux `net/core/dev.c` `dev_queue_xmit_nit` 源码与 `__netif_receive_skb_core` tap 投递顺序）。
  - `trace_af.c` 在本机 netns 对 `dummy eth0` 用与守护完全相同的 `socket`/`bind` 实测：`sendto` 发出的 5 帧被同一 socket `recvfrom` 收到，**5 帧全部 `sll_pkttype = 4`（`PACKET_OUTGOING`）**。
  - 守护用 `recv` 丢弃了 `sll_pkttype`，`handle_frame` 只看目的 MAC 是否在 `sta[]` 里（`:631 sta_ap(b)`）。在 AP 桥接下大多数流量不会从 `eth0` 发往 STA MAC，因此平时不会重复计数；但凡是**从 X3 本机或经 `eth0` 发出的目的 MAC 恰好是某个 STA 的帧**（如本机测试脚本发包、桥接/代理场景从 `eth0` 发出的报文、特殊组网回流），都会被当成“来自上游的下行流”累计 `bytes` 并触发卸载安装（我们的 netns E2E `S2`/`S2b` 用 `sendto` 在 `eth0` 发包之所以能被守护学到并装规则，正是因为守护消费了 `PACKET_OUTGOING`）。即便不造成误卸载，**所有 `eth0` 出站帧（若有）也会白白触发软中断→socket 克隆→拷贝→唤醒守护**，增加 CPU 开销。
  - **缺内核丢包可观测性**：高吞吐或主线程被 `tick` 里的 `tc`/`iw` 子进程阻塞（数百 ms~2.5s）期间，AF_PACKET socket 缓冲（`SO_RCVBUFFORCE` 8 MiB）溢出丢包时，内核 `tpacket` 统计的 `tp_drops` 不断增加，但守护从不调用 `getsockopt(SOL_PACKET, PACKET_STATISTICS)`，主循环日志里完全没有抓包丢包计数。丢包的影响方向是保守的（少计 `bytes` → 达阈值变慢或漏 `active`，不会把慢流伪造成快流），但排障时无法区分“流本身速率低”和“守护抓包在丢包”。
  - `recv` 未用 `MSG_TRUNC` 且缓冲为 `buf[2048]`：若 `eth0` MTU 被调大（Jumbo frame，如 9000），超过 2048 B 的帧被静默截断为 2048 B，`tot > n - 14` 校验（`:654`）使其安全跳过（不学习、不会误计），但也意味着 Jumbo MTU 业务完全不会被卸载；普通 1500 MTU 无影响。
- **修复建议**：
  - 设置 `PACKET_IGNORE_OUTGOING`（Linux ≥4.20 支持，本机内核 6.18 `setsockopt` 实测 `rc=0`；`setsockopt` 失败忽略即可兼容老内核），或用 `recvfrom` 检查 `from.sll_pkttype != PACKET_OUTGOING` 双重保险：
    ```c
    int one = 1;
    if (setsockopt(fd, SOL_PACKET, PACKET_IGNORE_OUTGOING, &one, sizeof(one)) < 0) { /* optional fallback */ }
    ```
  - 在 `main` 启动时用 `SO_ATTACH_FILTER` 挂一段精简 classic BPF（`bpf_jit_enable=1` 在目标 sysctl 已开启）：过滤非 IP/IPv6、非 TCP/UDP、以太帧长 <42，甚至按 STA MAC 表定期更新 filter（若嫌复杂，只做 EtherType + 最小长度过滤即可挡掉全部 ARP/IPv6 ND 广播风暴进入用户态）。同时在 `handle_frame` 里把 `if (n < 42 || !((b[12]==0x08 && b[13]==0) || (b[12]==0x86 && b[13]==0xdd))) return 0;` 放到 `sta_ap(b)` **之前**（当前 `:631` 先对所有 ≥42B 非 IP 帧做 O(nsta) 的 `sta_ap` 线性扫描再判 EtherType）。
  - 在 `LOG_INTERVAL`（120s）状态日志里用 `getsockopt(fd, SOL_PACKET, PACKET_STATISTICS, &ps, &len)` 读取（注意该调用按内核 API 语义返回并清零区间计数，适合增量统计）并打印区间 `pk_drops`，超阈值时打告警；如果希望支持 Jumbo MTU 可配合 `MSG_TRUNC` 与更大缓冲评估。

---

### P3-7 `reconcile` 在 `run_cmd_capture` 返回非零时未 `free(out)`：每次 `tc filter show` 失败泄漏 16 KiB（至 256 KiB）堆内存，长期故障下 RSS 无上限增长

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`reconcile` `:933-936`（对比 `:937-941` 截断分支与 `:952` 正常分支都有 `free(out)`，唯独第一处错误返回漏了 `free`）；`run_cmd_capture` `:280-305`（**无论命令最终成功还是失败，只要 `malloc` 成功就会执行 `*out = buf` 把缓冲交给调用者**，返回的是 `pclose(p)` 的原始状态 `rc`）。
- **原因分析**：
  - `run_cmd_capture` 的契约是：只要 `popen` 与首次 `malloc` 成功，就分配一块堆缓冲（初始 16,384 B，若读到数据还会 `realloc` 放大），并在 `:303` **无条件 `*out = buf`**，然后返回 `pclose` 状态；若命令退出码非 0，`rc` 为非零。
  - `reconcile` 第一行检查写成了：
    ```c
    char *out = NULL;
    if (run_cmd_capture(TC_PATH " filter show dev " IFACE " ingress 2>/dev/null", &out, &olen) != 0 || !out)
        return;
    ```
    由于 C 的 `||` 短路求值，当 `run_cmd_capture(...) != 0` 为真时直接 `return` —— 此时 `out` 已经是 `run_cmd_capture` 分配好的一块 **16 KB 堆内存**，但没有任何地方 `free` 它！对比同文件 `refresh_sta`（`:319` `free(buf)`）和 `rate_check`（`:824` `free(sbuf)`）在失败分支都正确调用了 `free`，只有 `reconcile` 漏了。
  - `reconcile` 每 **60 秒** 执行一次（`:996-998`）。只要 `tc filter show dev eth0 ingress` 持续返回非零退出码，守护就会每分钟泄漏 16 KiB（若失败前已输出一部分数据则更多）→ **约 0.94 MiB/小时、约 22.5 MiB/天**，且守护自身从不退出，泄漏块永远不会被回收，RSS 持续增长。
  - 现实触发场景：`tc filter show` 在 netlink dump 被并发 `tc` 修改打断（`NLM_F_DUMP_INTR`，iproute2 打印 `Dump terminated` 并退出码 1）、netlink socket `ENOBUFS`/`EAGAIN`、`eth0` 暂时消失/异常导致 `Cannot find device`（返回非零）等。每次失败都会发生。设备 `MemTotal` 约 445 MB（本地只读资料 `final_checks2.txt` 记录 `MemTotal 445484 kB / available 299404 kB`），连续故障几小时至一两天不会立即 OOM，因此定为 **P3**（真正的堆泄漏而非 fd 泄漏，慢速无上限增长，长时间运行/反复故障累积下侵占可用内存并加剧内存碎片）。
- **触发条件/复现证据（用**原始未改一字节的 `run_cmd_capture` + 真实 `popen`/`pclose` + 原样 `reconcile`**在 LeakSanitizer 下实测）**：
  - harness `test_reconcile_real_leak.c`（源码副本仅把 `TC_PATH` 指向假 `tc` 脚本 `tc_fail.sh`：向 stdout 写一行 `filter protocol ip pref 200 flower chain 0 `、stderr 写 `Dump terminated`、`exit 1`，模拟真实 `tc` 非零退出）：连续调用 10 次 `reconcile`。
  - **LeakSanitizer 输出**（进程退出码 1，报告见 `rr_stderr.txt`）：
    ```
    ==...==ERROR: LeakSanitizer: detected memory leaks
    Direct leak of 163840 byte(s) in 10 object(s) allocated from:
        #0 ... __interceptor_malloc ...
        #1 ... in run_cmd_capture .../src_tctest.c:288
    SUMMARY: AddressSanitizer: 163840 byte(s) leaked in 10 allocation(s).
    ```
    `163,840 B = 10 × 16,384 B` —— **10 次失败 `reconcile` 恰好泄漏 10 个 16 KiB 缓冲**，与源码推演一字不差。
  - 对照测试（`test_iw_leak.c`）：同样用真实 `run_cmd_capture` + 失败退出的假 `iw` 调用 `refresh_sta` 与 `rate_check` 各 10 次，LeakSanitizer **0 泄漏**——确认 `reconcile` 是全文件唯一漏 `free` 的地方。
- **具体修复建议**（1 行修复）：
  ```c
  if (run_cmd_capture(TC_PATH " filter show dev " IFACE " ingress 2>/dev/null", &out, &olen) != 0 || !out) {
      free(out);   /* run_cmd_capture 在命令非零退出时也会 *out = buf，必须释放 */
      return;
  }
  ```
  若采纳 P2-4 的重写版 `run_cmd_capture`（非零返回时也释放或返回 `*out`），同样要保持“谁分配谁释放/调用者必释放”的一致约定，并为新 `truncated` 分支确保 `free` 配对。建议修完后把本 harness `test_reconcile_real_leak.c` 作为回归测试跑 LSan 验证 0 泄漏。

---
---

**— P4 级：低危边界、可维护性与防御性编码（9 项）—**

### P4-1 `reconcile` 清空 `installed=false` 与 `install_rule` 成功路径均不清 `delfail`，残留 `delfail=true` 会静默吞掉下一次 `delete_rule` 失败的首条告警日志

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`reconcile` `:961-971`（清 `installed`/`pref`/`next_try`，漏清 `delfail`）、`install_rule` 成功块 `:524-529`（重置了 `rate_peak/low_since/low_prev/exp/tries`，漏重置 `delfail`）、`delete_rule` `:550-561`（`if (!f->delfail) logmsg(...)` 依赖该标志抑制重复日志）。
- **原因与影响**：流在 `delfail=true` 期间被 `reconcile` 判定 vanished（规则实际已不在内核）→ `installed=false` 但 `delfail` 仍为 `true` → 重装成功时 `install_rule` 也不清 `delfail` → 之后某次正常删除规则若 `tc` 真的失败，`delete_rule` 因 `f->delfail` 已是 true 而**完全不打印 `del pref=... failed` 错误日志**，直接静默进入重试；只有等某次删除最终成功时 `f->delfail=false`（`:562`）才恢复。排障时最关键的第一次失败原因被吞掉。
- **复现证据**：`harness_misc.c` M4 实测：`reconcile` vanished 后 `installed=0 delfail=1`；调用 `install_rule` 成功后 `installed=1 delfail=1`（残留为 1）。
- **修复建议**：在 `install_rule` 成功块（`:524` 附近）加一行 `f->delfail = false;`，并在 `reconcile` 将 `f->installed = false` 的分支（`:966`）也加 `f->delfail = false;`（既然规则已不在内核，旧的删除失败状态应随之作废）。

---

### P4-2 漫游删规则失败时仍先更新 `f->ap`，导致守护记录的目标 AP 与内核现存规则 `redirect dev` 不一致（与 `station gone` 路径处理不一致）

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`x3-offloadd.c:695-699`（`handle_frame` 漫游分支）与 `:990-993`（`tick` 漫游分支），对照 `:985-988`（`station gone` 分支有 `if (f->installed) continue;` 保护）。
- **原因分析**：漫游分支写的是 `if (f->installed) delete_rule(f, t, "roamed"); snprintf(f->ap, ..., "%s", ap);` —— 不检查 `delete_rule` 是否成功。若 `tc filter del` 返回非零失败（非 `"No such file"`），`f->installed` 仍为 true、内核规则仍指向旧 AP 的 `dev` 做重定向，但 `f->ap` 已被改成新 AP，后续同一帧/下一 tick 的 `strcmp(f->ap, ap)` 判等失败不再触发漫游删除，只能依赖 `delete_rule` 失败时改写的 `f->exp = t+2` 由 2s TTL 分支重试删除；删除成功前若发生跨 AP 归属判断或重装，状态解释会出现短暂错位。`station gone` 路径专门做了删除成功确认再 `flow_release`，漫游路径缺同样保护，逻辑不对称。
- **触发条件/复现证据**：`test_roam_delfail.c`（原样 `state_copy.c` 逻辑，mock `tc filter del` 返回 `rc=2` + `Device or resource busy`）实测：
  - 构造流初始 `f.ap='phy0-ap0' installed=1 exp=1100`，`sta_ap` 指向新 AP `phy1-ap0`，在 `t=1050` 喂入一帧匹配五元组触发 `handle_frame` 漫游分支：
  - 输出：`before: f.ap='phy0-ap0' installed=1 exp=1100` → **`after: f.ap='phy1-ap0' f.installed=1 f.exp=1052 delfail=1`** —— 记录的目标 AP 已变成新 AP，而内核规则（假定真实设备上未删成功）仍重定向到 `phy0-ap0`，持续至 2s 后重试成功。窗口时长取决于 `tc` 重试失败持续时间（若 `tc` 持续失败则窗口持续）。
- **修复建议**：漫游分支与 `station gone` 对称处理：若 `f->installed` 时先调 `delete_rule(f, t, "roamed")`，仅当 `!f->installed`（删除成功或本就不在装）才 `snprintf(f->ap, ...)` 更新 AP；删除失败时直接 `continue`/`return 1` 保留旧 `f->ap`，让后续删除重试按统一节奏收敛（或另用独立 `pending_ap` 字段记录目标 AP，不让 `f->ap` 与现存规则解耦）。
### P4-3 `diag=1` 每秒无节流打印所有 STA 速率（日志洪泛几十秒冲掉 logread 环形缓冲区）且 `diag`/`rate-low` 日志上下文不全（缺 AP 名 / 端口 / STA MAC）

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`rate_check` `diag` 日志 `:855-857`、`rate-low` 日志 `:906-916`；`main` `diag` 参数解析 `:1127`、`:1136`。
- **原因与实测证据**：
  - `diag=1` 时每轮到 `mbps >= 0` 的 STA 都打一行 `logmsg("diag: sta=... tx_rate=...")`，无时间间隔节流、不按是否有已装流过滤（`diag` 开启本身就强制 `rate_check` 对所有 AP 每秒 `iw`）。
  - `harness_misc.c` M2 实测：60 个 STA 时一次 `rate_check` 向 stderr 写 **60 行、`3,840` 字节**（平均 64 B/行），推算 24/7 开启 `diag=1` 为 **5,184,000 行/天、~332 MB/天**写入 procd 的 syslog 管道（OpenWrt `logd` 内存环形缓冲区默认只有几十 KB 到 256 KB），**每十几到几十秒就会把整个日志环形缓冲区完整覆盖一遍**，把内核/hostapd/其他服务的关键报错冲掉，同时拉高 `logd` 解析与内存写 CPU。`diag` 字段本质是定位采样速率 bug 的开关，但现在的实现把“看速率”变成了“冲垮 syslog”。
  - 日志上下文不足：`diag` 行格式 `diag: sta=%02x:... tx_rate=%d Mbps`（`:856`）**没有打印 AP 名**（双频同名/漫游时不知道这个 STA 当前挂在哪个射频；`ap_list[a]` 就在作用域内）；`rate-low` 行（`:908`）只打 `sip->dip` 与速率，缺源/目的端口、STA MAC 与 AP 名（虽然触发时该 STA 只有 1 条 installed TCP 流，但 NAT/IPv4 与 IPv6 同地址对不易直观看清是哪个五元组被冷却）。另外 `diag` 格式串里 `%d` 对应 `int mbps`，显示 `0 Mbps` 时无法区分“真 0”与“小于 1 Mbps 的向下取整”（子每 1s 精度内正常，非 bug，仅说明）。
- **修复建议**：
  - `diag` 输出按 AP/按秒合并成一行或按需降频（例如只对当前有 installed TCP 流的 STA 每秒打印，无流 STA 每 10s 抽样一行或仅统计变化 >20% 时打印）；同时在文档中注明 `diag=1` 会产生大量 syslog、定位完应立即恢复 `diag=0`。
  - `diag` 行加 `ap=%s`（`ap_list[a]`）；`rate-low` 行改为带端口括号格式与 STA/AP 标识，例如：
    `logmsg("rate-low: sta=%02x:%02x:%02x:%02x:%02x:%02x ap=%s %s->%s ...")`（或 `[%s]:%u->[%s]:%u`，IPv4 加方括号也无歧义）。

---

### P4-4 新流/满表驱逐在 `MAX_FLOWS` 上做 O(2048) 线性扫（`flow_alloc`/`flow_evict_one`），`sta_ap`/`sta_index_by_mac` 对每条包/每条 bulk 流做 O(nsta) MAC 线性查找；`offload_pass`/`tick` 每 200ms 多趟全表扫描

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`flow_alloc` `:183-189`、`flow_evict_one` `:608-624`、`handle_frame` 满表分支 `:702-711`；`sta_ap` `:418-424`、`sta_index_by_mac` `:740-746`、`offload_pass` `:757-770`；`tick` 多处 `for (i=0; i<MAX_FLOWS; i++)` `:980, 1005, 1017`。
- **分析**：
  - 满表（`flow_count == 2048`）且不断有新五元组到来时（微流/扫描风暴），**每一个新五元组**都要执行：`flow_evict_one` pass 0 最多扫 2048（若无非 bulk 再 pass 1 再扫 2048）+ `flow_release` + `flow_alloc` 又从 `0` 线性扫到刚释放的那个槽位（平均再扫 ~1024–2048 次）——总计每进一个新流约 **4,000–6,000 次循环迭代**。突发 10k 新流/s 时可产生数千万次循环/秒。
  - `flow_evict_one` 已经知道刚释放的确切槽位索引 `best`（`flow_release` 返回 `void` 但 `best` 就在手里），随后却调用 `flow_alloc()` 重新找空槽（本例 `flow_count==MAX_FLOWS` 时恰好只有 `best` 空闲，直接返回 `best` 即可省去 `flow_alloc` 的扫描）。
  - `sta_ap(b)` 在每个 `n>=42` 的帧上按顺序线性 `memcmp` 最多 `nsta`（256）个 MAC；`offload_pass` 两轮循环对 bulk 流各调一次 `sta_index_by_mac(f->dmac)`（同样线性扫 `sta[]`）。家庭 AP 下 `nsta` 几个~几十个开销很小，但高密度多 STA 下可以优化（例如给 `flow` 缓存其 `sta_idx` 在 `refresh_sta` 时重映射，或建 512 槽开放寻址 MAC→`sta_idx` 小哈希）。
  - 200ms 一趟的 `tick`/`offload_pass` 空表扫描（每次几千次 `if (!f->used) continue;`）在现代 ARM 上总耗时极短（真机 30s 主线程 CPU 实测 `diag=0` 空闲约 1% 上下——见 `runtime_report.md` §1.1），属“顺手清理”级优化，不值得为此增加复杂数据结构 bug 风险。
- **严重度**：P4（性能优化项：仅流表满 + 微流高 pps 风暴时有可测 CPU 开销，正常负载极轻）。
- **修复建议（优化方案，最小改动、低风险）**：
  - `handle_frame` 满表路径直接用 `flow_evict_one()` 返回的已释放槽位 `best` 初始化（把 `flow_evict_one` 改为直接返回可立即使用的已释放索引，省去随后的 `flow_alloc` 二次线性扫描）；`flow_evict_one` 内 pass 0/pass 1 可合并为一次遍历分别记录 `best_nonbulk` 与 `best_any`（一次 2048 遍历代替两次）。
  - `handle_frame` 开头先判 EtherType 与 `n` 再调 `sta_ap`（见 P3-6 建议），并加一行 `last_dmac`→`last_ap` 单项缓存（同一 STA 连续多包命中率极高）。

---

### P4-5 `MAX_STA=256`（全机所有 AP 共享）与 `ap_list` 上限 8 的静默截断边界：`station dump` 顺序变化时靠近第 256 名边界的 STA 可能反复进出 `sta[]` 导致周期拆装的理论风险

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`MAX_STA` `:60`（256）、`ap_list[8]` 与 `n_aps < 8` `:96`、`:333`、`:362`、`refresh_sta` `:377`、`:389`（`if (nnew >= MAX_STA) break;` 只跳出当前 AP 的 `strtok_r` 内层循环）、`tick` `:983-989`。
- **原因分析与边界核对证据（代码路径推演）**：
  - `nsta` 是所有 AP 的总和上限（`:377` fallback 拷贝与 `:389` 新增都以全局 `nnew` 计数），不是单 AP 上限。
  - 当在线 STA 总数 > 256 时，排在 `ap_list` 顺序后面 AP 的 STA 或每个 AP `station dump` 顺序靠后的 STA 会被直接截断丢弃 → `sta_ap` 查不到 → 这些 STA 的流量不学习、不卸载（安全走 CPU）。
  - 若已有规则且该 STA 本轮恰在 256 名之内、下轮因 `station dump` 枚举顺序变化掉到 257 名之外，`tick` 会把它当 `station gone` 删规则并 `flow_release`，下轮再进前 256 又重新学习 256 KiB 重装。家用/普通 AP 很少 >256 STA（8 个 AP 接口上限对家庭多 SSID 足够；当前设备无线配置只开 2 个主 AP、guest AP 默认 `disabled=1`，即便开启 guest 也只有 4 个），故定 **P4** 容量边界记录。
  - 另外 `MAX_STA` 满时 `break` 后仍继续外层 AP 循环（下个 AP 第一条 `Station` 行立即 `break`）无害但多走空循环，可加 `if (nnew >= MAX_STA) break;` 到外层 `for (i...)` 循环条件里。
- **修复建议**：若需面向高密度场景，可把 `MAX_STA` 调到 512/1024（每项 `struct sta` 40 B，静态 BSS 增加仅几十 KB），并在 `nnew` 达到上限时打一条一次性/限频告警日志；`station dump` 失败保留旧 STA 的 fallback 分支（`:377-379`）拷贝时也受 `nnew < MAX_STA` 限制，注意若前序 AP 新增了 STA 挤占名额，fallback AP 的旧 STA 可能被截掉（截断告警即可提示）。

---

### P4-6 `run_tc` 细节毛边：fd 0/1/2 被外部关闭时 `pipe` 分到 2 会与子进程 `dup2`/`close` 冲突导致 stderr 丢失（`err` 为空）；`waitpid` 非 EINTR 失败时把 `st=0` 当成功返回 0；`argv[48]` 参数超限时静默截断；`sweep_prefs`/`reconcile` `char prefs[8]` 触发宿主 `-O2 -Wformat-truncation` 编译警告

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`run_tc` `:228-272`，`setup` `:1047-1062`，`prefs[8]` 处 `:487`、`:545`、`:956`、`:1033`。
- **逐项验证**：
  1. **`pfd[0] == 2`（父进程 stderr 事先被关闭）时的 fd 别名 bug**：子进程 `:242-246` 顺序为 `open("/dev/null")` → `dup2(dn,0); dup2(dn,1)` → `dup2(pfd[1],2)` → `close(pfd[0]); close(pfd[1])`。如果父进程 fd 2 关闭，`pipe(pfd)` 分得 `pfd[0]=2, pfd[1]=3`，则 `dup2(3, 2)` 刚把管道写端放到 fd 2，紧接着 `close(pfd[0])` 即 `close(2)` **把刚放好的 stderr 管道又关掉了**！随后 `execv` 的子进程 fd 2 已关闭 → 父进程 `read` 立即 EOF、`err` 为空字符串。
     - 实测复现（原样 `run_tc` 提取编译，`test_tc_closed closed_err`）：调用前 `close(2)`，运行 `tc filter del dev nonexistent0 ingress pref 200`（真 `tc` 返回非零且本应打印 `Cannot find device "nonexistent0"`）→ 结果 **`rc=1 err_len=0 err=''`**（stderr 内容完全丢失）！在 `delete_rule` 中 `err` 为空则 `strstr(err, "No such file")` 必然 false → 把 ENOENT 类失败误判为 `delfail`。
     - 真机 procd 下 fd 0/1/2 始终打开（`runtime_report.md` 实测 `0->/dev/null, 1->pipe, 2->pipe`），所以真机默认部署不会触发，属代码健壮性边界 **P4**。
  2. **`waitpid` 非 EINTR 错误误判成功**（`:270-272`）：`int st = 0; while (waitpid(pid, &st, 0) < 0 && errno == EINTR) {}`，若 `waitpid` 因非 EINTR 原因失败（如 `ECHILD`），循环退出后 `st` 仍是 0，`WIFEXITED(0)` 为真 → `return 0`（成功）。当前无 SIGCHLD 处理或 `SA_NOCLDWAIT`，正常不会发生，建议改为检查 `waitpid` 最终返回值 `if (waitpid(...) < 0) return -1;` 防呆。
  3. **`argv[48]` 静默截断**（`:231` `for (int i = 0; i < nargs && n < 47; i++)`）：若未来 `nargs > 46` 会无声丢掉尾部参数（包括 `action mirred ...`），建议入口 `if (nargs < 0 || nargs > 46) return -1;`。当前 `install_rule` 传 33 个参数（含 `argv[0]` 共 34，远小于 48），当前安全。
  4. **`pipe` 未加 `O_CLOEXEC`**（`:236`、`:1047`）：子进程 exec 前都显式 `close` 了 pipe 两端，且守护单线程同步调用 `run_tc`，期间不会 fork 其他子进程，因此当前没有实际 fd 泄漏（已核对全部返回路径无泄漏）。建议顺手改 `pipe2(pfd, O_CLOEXEC)` 更规范。`setup()` 里为 `insmod` 创建的 `pipe(pfd)`（`:1047`）完全没用途（父子都没用管道通信，子进程 stdin/stdout/stderr 已重定向 `/dev/null`），可以直接删掉这个 pipe；`setup` `fork() < 0` 时也会走到 `waitpid(pid=-1, ...)`（此时通常无子进程立即 ECHILD 返回，但应加 `if (pid > 0)` 包裹 `waitpid`）。
  5. **`char prefs[8]` 编译警告**：宿主 gcc `-O2` 编译报 `warning: '%d' directive output may be truncated`（GCC 推不出 `pref` 只在 200..247 内的区间，报 `[...] into a region of size 8`）。改成 `char prefs[16]` 零运行时成本消除警告（`sport[8]`/`dport[8]` 最大 5 位数字同样可保持或放 16）。


- **修复建议（汇总）**：`run_tc` 子进程关闭 pipe 端改为先关原 fd 再做 `dup2`（或在 `dup2` 后 `close` 前判断 `fd != 0 && fd != 1 && fd != 2`，并优先用 `pipe2(pfd, O_CLOEXEC)` 消除别名隐患）；`waitpid` 检查非零返回值，`if (waitpid(...) < 0) return -1;`；入口限制 `0 <= nargs <= 46`；删掉 `setup` 中无用的 `pipe` 并给 `waitpid` 加 `if (pid > 0)`；把各处 `char prefs[8]` 统一改成 `char prefs[16]` 消除 `-Wformat-truncation` 警告。


---

### P4-7 `ipv6_l4_offset` 以捕获长度 `n` 而非声明 IPv6 包长 `14+tot` 为解析边界：扩展头字段会读到以太网填充区（但**端口不会越界、也不会误学填充数据**，建议降为 P4 防御性修正）

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`ipv6_l4_offset` `:583-604`（`:591` 只判 `n < off + 2`、`:601` 只判 `off > l3 + 40 + 128 || n < off`），调用处 `handle_frame` `:668-675`（`:675` 有 `if ((uint32_t)l4 + 8 > 14 + tot) return 0;`）。
- **交叉核验结论（细化 lead 自查线索 2）**：
  - lead 自查写“端口可能读在 IP `tot` 范围之外”，**这一后果不会发生**。原因：
    1. `ipv6_l4_offset` 确实可能越过声明包尾 `14 + tot` 读取**扩展头自身的** `b[off]`（next header）或 `b[off+1]`（hdr ext len，包括跨在包尾上的第 2 个字节）：只要 `off + 2 <= n`（捕获长度）就通过检查。
    2. 但只要 `off` 前进到 ≥ `14 + tot`（或在包尾内 `off_prev + 2 > 14 + tot` 读了填充字节后执行 `off += step`），`step = (b[off+1] + 1) * 8` **恒 ≥ 8**（`b[off+1]` 是 `uint8_t`，最小 `step=(0+1)*8=8`），`off` 严格单调递增，不可能再退回 `< 14 + tot`；任何返回的 `l4` 若因越界头而 ≥ `14 + tot`，回到 `handle_frame` `:675` 检查 `l4 + 8 > 14 + tot` **必定成立并 `return 0` 拒绝**。
  - 因此：① 不存在内存 OOB（所有读取都在 `n` 内，ASan 2M 帧验证 0 越界）；② 不存在用填充字节伪造端口导致错误学习的可能。
- **实测证据**：
  - 直接调用 `ipv6_l4_offset`（`test_misc2.c`）：构造 `plen=1`（声明 `14+tot = 55`，合法 IP 字节最大下标为 `54`），`b[20]=0`（HBH）、`b[54]=17`、`b[55]=0` → `ipv6_l4_offset` **把下标 55（以太填充区首字节）当 `hdrlen` 读取**，返回 `l4=62, proto=17`；随后 `handle_frame` 因 `62 + 8 > 55` 拒绝学习。
  - 对抗填充测试（`test_pad_spoof.c`）：`plen` 遍历 1..60 的各种截断组合 + 20 种扩展头长度模式，声明包尾之后的填充区全部填入 `0x11`（UDP next header）和伪头部字节，共 **200,000 个构造帧**在 ASan 下运行 → **`learned = 0`**，没有任何一帧把填充区当合法 L4 学到。
  - 200 万帧随机/半结构化 fuzz（精确 `malloc(n)` 让红区紧贴 `b[n]`）+ 独立严格参考解析器（严格限制在 `14+tot` 内读端口）交叉对比：**`logic_mismatches = 0`，ASan/UBSan 0 报错**。
- **影响与修复**：仅多读了填充区的扩展头描述字节（无副作用但不够干净）。建议签名改为 `ipv6_l4_offset(const uint8_t *b, int end, int l3, uint8_t *proto_out)` 并在调用处传 `14 + tot` 作为 `end`（替代 `n` 做所有内部边界判断），语义最干净。`l4` 返回 0 作错误码不会与合法偏移混淆（IPv6 L4 合法偏移 ≥ `14+40 = 54`）。


- **修复建议**：把 `ipv6_l4_offset(const uint8_t *b, int n, int l3, uint8_t *proto_out)` 的 `n` 语义改为传入 `int end`（声明 IPv6 包结束偏移），所有内部边界判断（`n < l3+40`、`n < off+2`、`n < off`）改用 `end`；调用处改为 `ipv6_l4_offset(b, 14 + (int)tot, 14, &proto)`。改完保持 `:675` 的 `l4 + 8 <= 14 + tot` 检查不变作为双保险。


---

### P4-8 日志可观测性与格式小项：内层时间戳括号像 PID 易与 procd 外层 PID 混淆；`aps=` 只启动打印一次（2.4G 延迟启动后日志永远显示单 AP）；周期 `state` 无心跳/无丢包/无 AP 变化提示；失败日志双行重复、`n_full` 两种含义混用

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`logmsg` `:124-136`（`"x3-offloadd[%ld]: "` 中 `%ld` 传的是 `now_s()` 即 monotonic 秒）、启动 `aps` 日志 `:1190-1199`、周期 `state` 日志 `:1014-1024`、`install_rule` 失败日志 `:516-521`、计数器 `n_full` `:479` 与 `:706`。
- **原因分析与实证证据（具体表现）**：
  1. 真机 `logread` 实际输出形如（摘自 `runtime_raw`）：
     `Sat Jan  2 02:47:19 2027 daemon.err x3-offloadd[2655]: x3-offloadd[3000]: state flows=...`
     外层 `x3-offloadd[2655]` 是 procd 加的真实 **PID 2655**，内层 `x3-offloadd[3000]` 却长得像另一个 PID，实际是 `CLOCK_MONOTONIC` 秒（开机秒数）！排障时极易误认存在另一个 PID 3000 进程或把数值当 PID 去 `kill`/`ps`。建议内层格式改为明确语义的 `x3-offloadd: [t=%llds] `（或 `uptime=%ld`），避免与 PID 同形。
  2. `logmsg` 不使用 `openlog`/`closelog`/`syslog`（直接一次 `write(2, buf, n)`），**没有每次 openlog/closelog 的开销**；每次 `write` ≤639 B（< `PIPE_BUF`）原子写入 procd 管道，单次系统调用，这点实现是高效的。`logmsg` 也未在 signal handler 里被调用（`on_sig` 只写 `stopping`），不存在异步信号不安全重入。
  3. `aps=` 列表只在 `main` 启动时拼一次打印（`:1190-1195`），而 `refresh_sta` 每 10s 会更新 `n_aps`/`ap_list`。固件带 `x3-wifi24`（2.4G 延迟 ~90s 启动）：开机时 `S96` 启动守护时只有 5G，启动日志打 `aps=phy1-ap0`；~124s 后 2.4G 上线并已开始正常卸载（`runtime_report.md` §2 补充证实 2.4G 已被正常识别和学习），但 `logread` 里启动行永远写 `aps=phy1-ap0`，误导运维以为 2.4G 没被守护管理。建议 `refresh_sta` 比较新旧 `ap_list` 集合，变化时打一条 `aps changed: ...`（或把 `n_aps` 加进周期 `state` 日志）。
  4. 周期 `state` 只在 `if (inst || flow_count)` 非空时打印（`:1022`）——空闲无流时完全无心跳日志，难分辨“守护空闲正常”与“守护假死”。建议空闲时每 N 个周期打一次心跳（带 `pk_drops` 更佳）。
  5. `install_rule` 第 3 次连续失败（`:510-521`）先打一条 `add backoff pref=%d after 3 failures...` 随后又打一条 `add pref=%d failed rc=%d: ...`，同一次失败打两行重复错误信息；改成 `if/else` 打一行（把 `retry in` 合并进主失败行）更清爽。另 `n_full` 同时被 `alloc_pref()<0`（pref 满，`:479`）和 `flow_evict_one()<0`（流表满，`:706`）两处累加，建议拆成 `n_pref_full` / `n_flow_full` 两个计数便于区分。`struct flow.pkts` 为 `uint32_t`（`:85`），低速流不受影响，超高速小包流累计 4.29B 包会回绕（仅用于日志展示，不影响门控——门控用 `bytes` 与 `last`），可改 `uint64_t` 顺手消除。


- **修复建议**：内层前缀格式改为 `x3-offloadd: [t=%lds] `（或直接去掉内层括号串，让 procd 外层 `tag[pid]:` 承担 PID 标识）；在 `refresh_sta` 提交新 `ap_list` 前比较新旧 AP 集合，变化时 `logmsg("aps changed: ...")`；`LOG_INTERVAL` 状态日志在空闲时也以低频（如每 10min）打一行心跳；`install_rule` 的 `add backoff` 与 `add failed` 合并成一条日志；拆分 `n_full` 为 `n_pref_full` 和 `n_flow_full`；`pkts` 改为 `uint64_t` 并把日志格式符改为 `%llu`。


---

### P4-9 `flow_release` 不检查 `used`、`flow_unlink` 找不到静默返回、`pref_owner` 只存布尔值、`delfail` 重试期间 `f->exp` 语义及注释小问题（防御性编码建议）

- **位置**（`/tmp/m3k/x3-offloadd.c`）：`flow_unlink` `:198-206`、`flow_release` `:208-215`、`tick` 注释 `:987` 与 `:776-777`。
- **原因分析与核对结论**：
  - 当前所有调用 `flow_release` 的路径都先判断了 `f->used`（`flow_evict_one` `:614` 选 `f->used`；`tick` station-gone `:982` 先 `if (!f->used) continue;`；GC `:1007` 先 `if (!f->used) continue;`），且 `tick` 按下标 `i` 正向遍历静态数组 `flows[]`、`flow_release(i)` 只把 `flows[i].used` 清零而**不压缩移动数组元素**，因此**遍历中删除元素不会跳过下一个元素，也不会访问已复用槽位**（后续同一 `tick` 其他循环也都检查 `f->used`）。`flow_count` 增减在 200 万帧 fuzz 与模型压力测试中始终严格配对。
  - 不过 API 本身不防呆：若未来新增调用者在 `used=false` 上误调 `flow_release`，`flow_count--` 会减成不一致甚至负数。建议在 `flow_release` 开头加 `if (!flows[idx].used) return;` 一行零成本防御。
  - `tick` `:987` 注释写 `/* tc del failed: retry next tick */`，实际失败后 `delete_rule` 把 `f->exp` 设为 `t+2`，由 TTL 分支按 **~2s** 节奏重试（不是下一个 200ms tick，也不是下一次 10s STA 刷新——前审 M5 R1 第 7 项已核对该行为本身无误）；`f->exp` 在重试失败期间被持续覆写为 `t+2` 属有意的快重试语义，一旦重装 `install_rule` 会重设为 `t + RULE_TTL`，未安装流也不读 `exp`，无 TTL 语义错误，仅注释与实现不完全对应，可顺手改准注释。


- **修复建议**：在 `flow_release` 入口加 `if (!flows[idx].used) return;` 防御性判断；把 `:987` 注释更新为 `/* tc del failed: retry via exp (+2s) */` 使注释与 `delete_rule` 重试实现一致。

---

## 7. 交叉印证的残留已知项与对 lead 自查线索的修正核验（不计入主清单计数）

1. **`ipv6_enabled` 只在启动读一次 `/sys/module/airoha_eth/parameters/x3_ipv6_offload`**（`:1151-1158`，前审 M4 round-2 P4-6、lead 自查 4）：
   - 运行中改为 `0` 后守护仍学习 IPv6 并尝试安装；结合内核补丁（`airoha_ppe.c.diff` 中 `x3_ipv6_offload=0` 时 `flow_offload_replace` 返回 `-EOPNOTSUPP`），`tc filter add` 带 `skip_sw` 会失败，守护还会**每次失败多做一次 `del`+`add` 重试**、累计 3 次后每 300s 重试一次并打两条失败日志，直到重启守护。运行中由 `0` 改回 `1` 守护也不会恢复 IPv6 学习（直到重启）。
   - 建议随 `refresh_sta`（10s）顺手 `fopen`/`fscanf` 重读一次该文件（仅 1 次小 `open` 系统调用，零 fork；变化时更新 `ipv6_enabled`，若变 0 则清理已装 IPv6 规则或等 TTL）。若不改代码，文档须写明“改 `x3_ipv6_offload` 后需重启 `x3-offloadd`”（当前 `x3-ipv6` 脚本只改 nft，不改该模块参数；手工改参数用户须知）。
2. **配置/CLI 细节残留**（前审已记录未改的，核验后仍存在的）：
   - `--single` 同时强制 `min_tcp = 1` 且与位置参数顺序相关（`:1135`，前审 M5 R1 已验证属设计/已知）。
   - `SIGHUP` 被显式 `SIG_IGN`（`:1186`）：发 `kill -HUP` 不会重读配置，改 `/etc/x3-offloadd.conf` 必须 `/etc/init.d/x3-offloadd restart`。文档已写 restart，一致。
3. **lead 自查线索中三条需修正/定级下调的核验结论**（避免把不准确结论合入终版）：
   - **lead 自查 #3（IPv4 `l4+4` vs IPv6 `l4+8`）**：lead 称“IPv4 只校验 4B L4”。**实测不成立**：`:653` 已有 `if (tot < (uint32_t)ihl * 4 + 8) return 0;`，明确要求 IP 载荷 ≥ `ihl*4 + 8`（即 L4 ≥ 8 字节），`:655` 的 `l4 + 4 > 14 + tot` 只是永不触发的冗余判断。harness（`test_v4_minl4.c`）实测 IPv4 `tot=20..27`（L4 长度 0..7B）全部返回 0 拒绝，`tot=28`（L4 8B）起返回 1 接受。无需把 655 改成 8（改了也只是把冗余判断写对称，可纯整洁性统一）。
   - **lead 自查 #2（IPv6 `l4` 越出 `tot` 读端口，定 P3）**：越界读取只发生在扩展头的 `next/hdrlen` 字段（仍在捕获缓冲 `n` 内），端口读取前有 `:675` 的 `l4 + 8 <= 14 + tot` 拦截，且 `step>=8` 单调递增保证端口绝不可能落在 `14+tot` 之外（200,000 对抗填充帧 + 2,000,000 帧严格参考解析器交叉验证 0 误学）。因此建议定 **P4 防御性整洁修正**（见 P4-7），不是会被伪造包利用的 P3。
   - **lead 自查 #5（`min_udp=49` 永远不可能满足）**：不成立，`bulk_udp` 统计的是候选活跃 bulk UDP 流数而非已装规则数，实测 `min_udp=50` 配 60 条活跃 bulk UDP 流成功安装 48 条（受 pref 48 上限截断，详见 P3-3）。

---

## 8. 已检查确认无问题的点（逐项给出验证方式与结论）

1. **哈希链表与槽位生命周期（`flow_hash`/`flow_key_eq`/`flow_find`/`flow_alloc`/`flow_link`/`flow_unlink`/`flow_release`/`hash_head`/`f->chain`）**：
   - 初始化：`main` `:1094-1099` 把所有 `flows[i].pref=-1`、`chain=-1`、`hash_head[i]=-1`、`pref_owner[i]=-1` 正确初始化（`static` BSS 虽默认 0，但显式初始化避免了 0 被当有效链索引的陷阱——这点做对了，若不显式置 -1 就会全链串到 slot 0）。
   - 哈希一致性：`flow_hash`（`:139-159`）与 `flow_key_eq`（`:161-170`）比对的字段集合完全一致：`smac, dmac, af, sport, dport, proto` 加上 `af==6 ? (s6,d6) : (sip,dip)`；IPv6 流 `sip/dip` 初始化为 0 且不参与哈希，IPv4 流 `s6/d6` 为 0 且不参与哈希。`k` 在 `handle_frame` `:635` 做了 `memset(&k, 0, sizeof(k))`，无脏 padding 参与哈希。
   - 键字段在入链后不会被原地篡改：已链接流的 key 字段（MAC/IP/port/proto/af）在 `handle_frame` 命中分支只改 `bytes/pkts/last` 与可能改 `ap`（`ap` 不参与哈希），重装/删规则只改 `pref/installed/exp/...` 非 key 字段，因此 `flow_unlink` 用当前 key 算桶必与 `flow_link` 时同桶，不会出现“哈希键变了导致 unlink 找不到节点残留死链”。
   - 遍历时删除安全性：所有 `flows[]` 遍历均为固定下标 `0..MAX_FLOWS-1` 递增循环，`flow_release` 只做 `flow_unlink` + `memset`（清 `used`）不移动其它槽位 → **不会跳过下一个元素，也不会在遍历中用野指针/复用槽**；同一 `tick` 后续循环均先检查 `if (!f->used) continue;`。
   - `flow_evict_one`（`:608-624`）只选 `f->used && !f->installed` 的槽，绝不会淘汰掉内核还有规则的 `installed` 流；释放后返回的槽立即可被 `flow_alloc` 使用，`flow_count` 在 `flow_release`（-1）与 `handle_frame` 新建（+1）严格配对。
   - 实证：2,000,000 帧 ASan+UBSan fuzz 含周期性满表（2048）驱逐 + 随机 `flow_release` 打洞 + 4000 连续新五元组突发，周期性断言“`hash_head` 链集合 == `used` 槽集合、`chain` 无环无重复、无未用槽在链上、桶号 == `flow_hash` 桶号、`flow_count` == 实际 `used` 数”，**全部通过，0 异常**。另 3 个模式各 60,000 tick（ASan）模型压力测试同样全程不变量成立。

2. **`pref_owner` 与 `flows[].installed`/`pref` 同步（正常路径）与数组越界**：
   - `PREF_FIRST=200, PREF_LAST=247, PREF_COUNT=48` 三个常量自洽（`247-200+1=48`）。
   - `pref_owner` 置 `1` 只在 `install_rule` 成功（`:529`，同时 `f->pref=pref; f->installed=true`），置 `-1` 只在 `delete_rule` 成功/ENOENT（`:564`，同时 `installed=false` 并最终 `pref=-1`）与 `reconcile` 的 `!seen` 分支（`:962`，同时把匹配 `pref` 的所有 installed 流清为 `installed=false, pref=-1`）。
   - 单线程同步执行下，在 `install_rule` 调用之间不存在 `pref_owner` 未标记就被并发抢占分配的窗口（`alloc_pref` 到 `:529` 之间只有同步 `run_tc`，不会重入 `install_rule`/`reconcile`）。因此 `f->installed==true` 时 `f->pref` 必在 `[200,247]` 且 `pref_owner[f->pref-200] >= 0`，`delete_rule` `:564` 的 `pref_owner[f->pref - PREF_FIRST]` 不会越界；`reconcile` 删 stray（条件 `pref_owner[p] < 0`）按不变量不会命中当前 `installed` 流的 pref（漂移场景见 P2-5）。

3. **`reconcile` 对 `tc filter show` 输出解析（目标格式）与 48 条规则容量**：
   - 目标机 `tc filter show` 每条规则两行 header 均形如 `filter protocol ip pref 200 flower chain 0 ...`，`strstr(line, " pref ")` + `atoi(p + 6)` 能正确解析十进制 `200`；其他参数行（`indev/dst_mac/src_ip/action/index` 等）不含 `" pref "`，不会误命中。
   - `reconcile` 用局部 `strtok(out, "\n")`（非 `strtok_r`）时循环体内只调用 `strstr`/`atoi`（不用 `strtok`），后续 `run_tc`/`logmsg` 也不用 `strtok`，无重入破坏 `strtok` 内部状态。
   - `tc filter show` 返回非零退出码时（`pclose` raw status `!= 0`）`reconcile` 在 `:935` 直接 return，不改 `pref_owner` 与 `flows[]`（安全）。48 条规则输出仅 ~17–21 KB（真机实测 44 条规则 17,639 B，6.73% 缓冲），正常远达不到 256 KiB 截断；若真有 >650 条外部 filter 把输出撑过 262,144 B 且 `fread` 正常读到 cap，`olen` 停在 `262143` → `cmd_out_truncated` 为 true → 打日志跳过，不误判 vanished（非 OOM/读错误路径下判断有效）。残余漏洞仅在非 cap 的 `realloc` 失败/`ferror` 短读（见 P2-4）。

4. **`refresh_sta` 多 AP 累加与部分 `iw` 失败保护（正常路径）**：
   - `nsta` 不是每个 AP 清零，而是跨 `n_aps` 个 AP 累加后一次提交（`:368-369`、`:414-415`），2.4G+5G STA 都在 `sta[]` 中。harness H1 与真机运行时（`runtime_report`）均验证 2 个 AP 的 STA 同时保留、都能学习卸载。
   - 单 AP 的 `station dump` 失败/非零返回/达 cap 截断（`:375`）时，代码把上一版 `sta[]` 中属于该 AP 的 STA 原样拷回 `newsta`（保留其 `rx_bytes/rx_ts` 不破坏 `rate_check` 采样连续性），只影响该 AP 本轮新增 STA 的发现（10s 后下轮重试），不会误删该 AP 已有 STA 的规则（AP 本身从 `iw dev` 列表消失除外，见 P2-1）。`nsta == 0` 时 `sta_ap` 返回 `NULL`、`sta_index_by_mac` 返回 `-1`，`handle_frame`/`offload_pass`/`rate_check` 均安全跳过空 `sta`（harness 验证）。
   - AP 名解析做了长度限制（`< IFNAMSIZ`）与字符白名单 `[A-Za-z0-9_.-]`（`:343-355`），`strncpy` 前 `memset` 清零，`snprintf` 构造 `iw` 命令到 `cmd[320]` 长度绰绰有余，不存在 shell 注入或 `cmd` 溢出。

5. **`rate_check` 数值、周期与多流/低样本边界（非重复 MAC 正常单 AP 场景）**：
   - 调用周期：由 `tick` 内 `if (t != rate_ts)` 保证 **约 1 Hz**（每秒一次），不是每 200 ms；`rate_check` 内部以 `dt = t - sta[si].rx_ts` 为实际时间差做分母，即使某轮 `iw` 失败跳过一次导致下轮 `dt=2`，计算的 `mbps` 也是按真实经过秒数平均的速率，公式时间基准正确（`sta[si].rx_ts` 只在采样处更新，`refresh_sta` 不再覆盖它——M4 P2-4 的假低速 bug 已修好）。
   - 速率算术溢出：分子 `(rx - prev) * 8` 在 `unsigned long long` 下运算（物理链路 delta 字节数远小于 2^61，不溢出）；分母 `(unsigned long long)dt * 1000000ULL` 不溢出；结果单位是 **Mbps**（不是 bps），赋值给 32 位 `int mbps` 需要超过 **2.15 Tbps** 才会溢出，物理上不可能（千兆链路 ~1,200 Mbps，远低于 `INT_MAX`）。`rx < prev`（计数器回退/重置）走 `mbps = -1` 分支不计算负速率，不会误触。
   - **`mbps < 0` 时循环清 `low_since`/`low_prev` 没有限制 `n == 1`（`:861-868`）是否有害：无害**。守卫触发处本身在 `n == 1` 分支内且还有 `if (single_guard && ...)` 双重把关（`:903`）；对于拥有多流（`n != 1`）的 STA，清掉其 `low_since` 本就不会触发任何删除；若以后该 STA 只剩 1 条 installed TCP 流，以 `low_since=0` 重新计时反而更保守安全。
   - `single_guard=0` 且 `diag=0` 时 `rate_check` 立即返回不 fork；`single_guard=1` 但没有“恰好 1 条 installed TCP 流”的 STA 时 `need=false` 也直接返回不 fork（真机 `runtime_report` 实测确认）。
   - `rate_check` 中 `n != 1` 时 `break`（`:883`）与处理完单流后的 `break`（`:917`）逻辑正确：同一 STA 只处理其首条匹配流且只有全局 `n==1` 时才更新 `rate_peak`/守卫，多流 STA 的流互不干扰（harness 与模型压力测试确认）。
   - 抗抖动窗口 `t - f->low_prev > 2`（`:896`）保证低样本间隔 >2s 时重启窗口；`mbps >= guard_mbps` 的正常样本立即清 `low_since/low_prev`（`:900-901`），`mbps<0` 也清（`:865-866`）。小边界说明：若每隔一秒恰好缺 1 个样本（即相邻有效低样本间隔恰好 =2s，如 t=101 低、t=102 缺、t=103 低、t=104 缺、t=105 低），`:896` 判 `t - low_prev > 2`（`103-101=2` 不大于 2）不会重启窗口，可能把“每 2s 一次低样本”累计成 `t - low_since >= guard_secs`。这与注释“Require low samples <=2s apart”字面意图相符（作者明确允许 ≤2s 间隔），若想严格“每秒连续”改为 `t - f->low_prev > 1` 或在缺样本时清该 AP 的 `low_since` 即可（属 P4 策略松紧微调，不单列 bug）。

6. **报文解析与内存边界（IPv4 / IPv6 / VLAN / Fragment / 端口长度）**：
   - **VLAN（`0x8100`/`0x88a8`/`0x9100`）与 PPPoE**：`handle_frame` 只匹配 `b[12..13]` 为 `0x0800` 或 `0x86dd` 的帧，其余 ethertype 在 `:685-687` 安全 `return 0` **直接跳过**——不会把 VLAN tag 或 PPPoE 头误当 IP 头解析，无越界、无误判；代价是带 VLAN tag 的帧不学习/不卸载（当前 `eth0` 桥接普通 untagged 业务不受影响，且守护 flower 规则本身也没写 VLAN match，安全跳过与规则能力一致）。
   - **`sta_ap(b)` 匹配方式**：只看以太帧目的 MAC `b[0..5]`（`:631` + `:418-424`），不看源 MAC；`sta[]` 来源是 `iw station dump` 的关联 STA 单播 MAC，广播/组播 MAC 不会出现在 `station dump` 中，故 ARP/组播/mDNS 等广播组播帧不会误匹配为 STA 流。
   - **IPv4 边界**：`n >= 42`（`:630`）保证最小 IPv4 头字段（含 `b[23]` proto、`b[26..33]` IP 地址）可读；`ihl < 5` 拒绝（`ihl` 由 `b[14]&15` 最大 15，`l4` 最大 74）；fragment 检查 `((b[20]<<8)|b[21]) & 0x3fff` 同时拦截 MF=1 与 offset≠0（不拦 DF `0x4000`，正确）；`tot < ihl*4 + 8`（`:653`）保证 **L4 载荷 ≥8 字节**（上面 `test_v4_minl4` 实测确认），`tot <= n - 14`（`:654`）保证声明 IP 长度不超过捕获长度且以太填充不计入 `bytes`，从而 `:661-662` 读 `b[l4..l4+3]` 100% 在 `14+tot` 与 `n` 之内。
   - **IPv6 边界与 `ipv6_l4_offset`**：`plen==0`（Jumbogram）跳过（`:669`），`tot` 用 `uint32_t`（`plen+40` 无 16 位回绕），`tot <= n - 14` 且 `n >= 62`；支持 `nh` 为 `0 (Hop-by-Hop) / 43 (Routing) / 60 (Dest Options)` 三种头，长度单位 `(hdr_ext_len + 1) * 8` **完全正确**（RFC 8200）；`51 (AH)` 若将来要支持需用 `(n+2)*4`，当前代码注释已说明 AH 不跳过直接 `return 0`（保守不学习 AH 流，安全）；`44 (Fragment)`、`50 (ESP)`、`58 (ICMPv6)`、`59 (No Next Header)` 及其他类型一律返回 0 安全跳过；每步 `if (n < off + 2) return 0` 在 `b[off]`/`b[off+1]` 读之前检查，`off` 每步至少 +8 且受 `off > l3+40+128`（168B 头预算外）和 `n < off` 双重检查，**绝无 `hdrlen==0` 死循环、绝无越界读、迭代上限 6 次严格 O(1)**。扩展头数量实测（`test_v6ext_count`）：**0..5 个扩展头正常解析返回正确 `l4`，6 个及以上返回 0**，与函数注释 “At most 5 extension headers ... are skipped” **完全一致**（前审 M4 P4-3 的注释/数量不符已修正）。L4 返回 0 作错误码不会与合法 `l4`（≥54）混淆；`:675` `l4 + 8 <= 14 + tot` 保证 IPv6 至少 8B L4 载荷且端口在声明包内。

7. **fd、子进程回收、`popen`/`pclose` 配对、SIGPIPE 与信号 handler 安全**：
   - `AF_PACKET` socket 创建带 `SOCK_CLOEXEC`（`:1160`）——`fork`+`exec` 的 `tc`/`iw`/`insmod` 子进程在 exec 后**不会继承原始抓包 socket**（真机 `fds=4` 与 10 分钟浸泡观察均证实 fd 数稳定无泄漏）。
   - `run_tc` 全部退出路径无 fd 泄漏：`pipe` 失败直接 `return -1`（尚未持有 fd）；`fork` 失败关闭 `pfd[0]`、`pfd[1]`；正常父进程关闭 `pfd[1]` 并持续读到 EOF（缓冲满后读进 `sink` 丢弃继续排空，不会提前关读端让 `tc` 吃 SIGPIPE）后关闭 `pfd[0]`。子进程 `dn` 在 `dup2` 后 `if (dn > 2) close(dn)`（已修掉 M4 的 `/dev/null` fd 泄漏），exec 前只保留 0/1（`/dev/null`）与 2（stderr pipe）。`popen` 在 `run_cmd_capture` 所有路径均配对 `pclose`（含 `!buf` 分支 `:286` 也先 `pclose(p)` 再返回）。所有子进程均通过 `waitpid`/`pclose` 回收，**不产生僵尸进程**（真机进程表检查无 `Z` 状态）。
   - `run_tc` 参数数组容量 `argv[48]` 对当前最大 33 参数的 `install_rule` 足够。
   - 信号：`SIGPIPE` 启动早期已 `signal(SIGPIPE, SIG_IGN)`（`:1146`）；`on_sig` 只做 `stopping = 1`（`stopping` 为 `volatile sig_atomic_t`），不调 `logmsg`/`malloc`/`syslog`/`popen`，**完全异步信号安全**。`logmsg` 直接 `write(2, ...)`（无 `syslog`/`openlog` 开销），缓冲区 640 B 截断与写长度逻辑经逐步推演安全（最长写到 `buf[638]='
'`、写 639 字节，不越界、不夹带未初始化字节）。

8. **时间基准与 32 位回绕（当前基线）：**`now_s()`（`:117-122`）与 `tick` 参数 `(int)(tms / 1000)`（`:1217`，`tms` 来自 `now_ms()` 的 `CLOCK_MONOTONIC`）同为 monotonic 秒，与 `handle_frame` 用的 `t = now_s()` 基准一致，不存在墙钟跳变影响；`last_tick_ms` 为 `int64_t`（`:99`）不会 24.85 天回绕。秒数用 `int` 存储需连续运行 **约 68 年**（`2^31` 秒）才会溢出（`:108` 注释提到的 24.85 天是 32 位**毫秒**回绕周期，当前秒字段不受其影响）。`low_since == 0` 作为“未开始”哨兵在开机第 0 秒理论可能重叠，但守护 S96 启动远晚于 boot 第 1 秒，无实际影响。

9. **配置解析其它方面**：`min_udp` 限定 `1..64`、`single`/`diag` 限定严格 `0` 或 `1`（不会 `atoi` 把 `abc` 当 0 关守卫——M5 前审 P3-1 已修复）、`collapse_mbps` 限定 `10..279`（严格 `< GUARD_PEAK_MBPS=280`，不会阈值高于峰值门控反转——M5 前审 P3-2 已修复）、`collapse_secs` 限定 `1..30`；`#` 注释剥离、行内键/值首尾空白裁剪、未知键忽略均工作正常（harness/代码核对）。

10. **启动清理与退出资源回收（在无外部干扰的默认固件下）**：`setup` 的 `insmod` 子进程正确 `waitpid`（忽略已加载错误），`clsact_owned` 在已有 `clsact` 时为 0（不会误删系统预先存在的 clsact qdisc 本身；其上后加 filter 的影响已在 P3-2 说明）；启动 `sweep_prefs` 能把上次异常崩溃残留的 200–247 规则清掉；`socket` 或 `bind` 失败路径都会调用 `cleanup()` 并 `close(fd)`（`:1163, 1173-1174`，M4 旧版不 `close`/`cleanup` 已修好）。


11. **AF_PACKET 收包循环的批处理上限、`recv` 非阻塞语义、`SO_RCVBUFFORCE` 与 `PACKET_STATISTICS` 边界核对（补全 `poll` 主循环各项）**：
   - 套接字类型为 `AF_PACKET` / `SOCK_RAW`（含以太网头）并 `bind` 到 `eth0`（`:1160-1176`）；一次 `poll` 超时为 **100 ms**（`:1205`），一次唤醒后的内层读取循环上限为 **最多 1024 个包**（`:1208` `for (int i = 0; i < 1024; i++)`），每个 `recv` 都带 `MSG_DONTWAIT`（`:1209`）。因此**单纯收包循环本身不会把 200 ms tick 无限推迟**：最多处理 1024 帧就会回到外层检查 `tms - last_tick_ms >= TICK_MS`（`:1215`）。真正推迟 `tick`/`rate_check`/`reconcile`/TTL 的是 `tick` 内部同步阻塞执行的 `tc`/`iw` 子进程调用（P3-1 / P3-5 已量化），不是这 1024 帧上限本身。
   - 接收错误处理：内层收到 `n <= 0`（包括 `EAGAIN` 队列已空、`EIO`、`ENOBUFS`、以及信号打断的 `EINTR`）一律 `break` 退出内层循环（`:1210`），**不会在 `recv` 错误码上原地死循环**；唯一的漏洞是不处理 `poll` 的 `POLLERR`（已单列 `P1-1`）。小优化：`n < 0 && errno == EINTR` 可用 `continue` 代替 `break` 以减少信号打断时的无谓批次中断（非 bug）。
   - 缓冲设置（`:1177-1180`）：以 root（procd 默认用户，真机已确认）调用 `SO_RCVBUFFORCE` 8 MiB 成功（内核内部将 `sk_rcvbuf` 记录为 2 倍），可绕过 `net.core.rmem_max`。若未来改非 root 或剥夺 `CAP_NET_ADMIN`，回退 `SO_RCVBUF` 会受 `net.core.rmem_max` 限制（目标 `sysctl.d` 未覆写该项），且**守护未调用 `getsockopt(SO_RCVBUF)` 打印实际授予缓冲大小、也未在回退时打日志**——建议启动时 `getsockopt` 读出实际值打进 `start` 日志，缓冲被截小或设置失败时打一条警告（纯观测性增强，P4 建议项）。
   - `PACKET_STATISTICS` 未读取属观测缺口（已在 `P3-6` 列出建议），不影响内存/功能安全；读取该统计接口注意其内核语义为“返回并清零区间计数”。

---

## 9. 工作目录中的测试工件与复现索引（均在 `/tmp/m5audit_r1/daemon/`）

- `fuzz_parser.c` / `fuzz_parser`：200 万帧 ASan+UBSan fuzz + 哈希不变量与严格参考解析器交叉核对（`fuzz_out.txt` 记录 `FINAL: total=2000000 ... logic_mismatches=0 hash_invariants=OK`）。
- `test_pad_spoof.c` / `test_pad_spoof`：20 万 IPv6 声明尾/填充对抗帧测试（结果 0 误学）。
- `harness_state.c`（依赖 `state_copy.c`，由 `gen_state_copy.py` 从原源码仅重命名两个 helper 定义生成）/ `harness_state`：H1–H5 状态机确定性测试（`hs_out.txt`、`hs_stderr.txt`）。
- `test_partial_ap.c` / `test_partial_ap`：部分 AP 接口在 `iw dev` 中暂缺 10s 导致在线 AP0 STA 规则/流被释放的实测。
- `harness_misc.c` / `harness_misc`：M1–M4（`rate_check` AP 采样次数、`diag` 日志洪泛量、48 规则 `cleanup` 96 次 `tc del`、残留 `delfail`），输出 `hm_out.txt` 与 `diag_log_sample.txt`。
- `test_reconcile_real_leak.c`、`test_reconcile_leak.c`、`test_iw_leak.c`：LeakSanitizer 验证 `reconcile` 非零返回漏 `free(out)`（10 次漏 163,840 B）而 `refresh_sta`/`rate_check` 失败分支 0 泄漏（`rr_stderr.txt`）。
- `test_minudp.c` / `test_minudp`：`min_udp=50` 配 60 活跃 bulk UDP 流实际可装 48 条（纠正“`min_udp=49` 永不满足”）。
- `test_misc2.c` / `test_misc2`：直接 `ipv6_l4_offset` 读填充字节 offset 演示 + 16 流 TTL 同批到期模拟。
- `test_v6ext_count.c`、`test_v4_minl4.c`：IPv6 扩展头精确支持数量（0–5 支持、6+ 安全拒绝）与 IPv4 L4 8B 最小长度已由 `:653` 保证的验证。
- `test_proc.c` / `test_proc`：原样 `run_cmd_capture` 在普通尺寸、`realloc` 失败（`>16384` / `>32768` 注入）下的 `rc`/`olen`/`cmd_out_truncated` 实测（`test_proc_out.txt`）。
- `measure_tc.sh`、`tc_v4_48.txt`、`tc_v6_48.txt`、`tc_mix_48.txt`：netns 真 `tc` 48 规则输出字节数实测（18,069 / 20,469 / 19,269 B）与删除语义验证。
- `nl_del_test.py`：原始 netlink `RTM_DELTFILTER` 在各状态下返回的内核 errno（空 clsact 返回 `-2` ENOENT；无 clsact 返回 `-22` EINVAL）。
- `run_e2e.py`、`run_e2e2.py`（`s2_clsact_out.txt`、`s2b_out.txt`）：完整守护二进制在隔离 netns 中 `clsact` 外部丢失/恢复的端到端测试。
- `run_eth0_test.py`、`test_down_up_clean.py`、`test_del_recreate.py`、`trace_af.c`、`poll_seq.py`：AF_PACKET 在 `eth0` down / del / down→up 下的 `poll`/`recv`/`revents`/CPU jiffies 实测（证实 99.8% 单核自旋、重建后不恢复）。
- `run_tctest_hang.c`、`run_tctest.c`、`src_tctest.c`、`slow_tc_c.c`：原样 `run_tc` 的关闭 stderr fd 别名测试（`closed_err_res.txt`）与 SIGTERM 不中断阻塞子进程的测试。
- `run_cli_tests.py`：真实 `main` 函数对 10 组配置/CLI 输入的实际启动日志参数核验。
- `harness_stress.c`：内核 tc DB 模型压力模拟（随机 STA 增删、`tc` 故障、`reconcile` 部分输出），ASan/UBSan 版本长跑无内存错误与不变量破坏。
- `daemon_report_backup_before_reorder.md`：按时间顺序增量落盘的原稿备份（供对照，最终结构化版本即 `/tmp/m5audit_r1/daemon_report.md`）。

> **再次确认**：所有操作严格只读审计源码与项目工件；未修改 `/tmp/m3k/` 与 `<vol1>/` 下任何文件；未对真机发起 ssh 或变更任何配置/服务状态。
