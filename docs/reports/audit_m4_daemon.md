# M4 独立对抗性审核：x3-offloadd（M4/v5 IPv6 版）与配套脚本

审核角色：独立代码审计 subagent（`daemon-audit`）　审核方式：**只读审核**（未修改任何源码/仓库/rootfs/设备文件；测试仅在主机 `/tmp` 下做临时副本编译与模拟执行）。
审核时间：2027-01-01 23:40 – 2027-01-02 00:2x (+08:00)。

---

## 0. 审计范围、工件核验与方法

### 0.1 源文件与二进制一致性（已交叉核对）
- 被审源码：`/tmp/m3k/x3-offloadd.c`（1060 行，31885B，SHA-256 `ad80a3edef375cd08008e61e90a53702b8fe70f82d4d727fb961f4cdb6cf70ff`）。
  - 与 `x3-owrt/out/build/x3-offloadd.c` **逐字节相同**（同 sha256）。
  - `m3-work/m4/x3-offloadd.c`（审核开始时尚未放入、23:43 由集成方补入）与 `m3-work/m4/x3-offloadd`（stripped）经 sha256 核对分别为 `ad80a3ed…` 与 `2bb1a62d…`，与 `/tmp/m3k/` 及 `m4-rootfs` 完全一致。`m3-work/m3r-rootfs/usr/sbin/x3-offloadd` 也是同一二进制。
- 基线源码：`/tmp/m3k/x3-offloadd.c.bak_v4`（975 行）。M4 本轮 diff 集中在 `struct flow` 增加 `af`/`s6[16]`/`d6[16]`、`flow_hash`/`flow_key_eq`、`flow_ips`、`install_rule` 的 `protocol ipv6` 与日志、`delete_rule` 日志、`ipv6_l4_offset` + `handle_frame` 双栈解析及新槽位字段初始化。
- 二进制可复现性与 rootfs 一致性：
  - 使用指定交叉工具链 `arm-openwrt-linux-muslgnueabi-gcc`（`__SIZEOF_LONG__=4`，`__SIZEOF_POINTER__=4`）`-Os -static -Wall -Wextra`（以及额外 `-Wpedantic`）编译：**退出码 0，零警告**。
  - 编译产物经 `arm-openwrt-linux-muslgnueabi-strip` 后 SHA-256 = **`2bb1a62df58d8969982e0f4aed8c4d049945632b887409f255aa3157ee77211d`**，大小 **82728B**，与 `/tmp/m3k/x3-offloadd.strip`、`m4-rootfs/usr/sbin/x3-offloadd`、`x3-owrt/out/build/x3-offloadd` **完全一致**。即 rootfs/发布里的守护二进制确实由被审源码编译产生。
- Rootfs 脚本与构建副本一致性：`m4-rootfs` 的 `usr/sbin/x3-ipv6`、`etc/init.d/x3-ipv6`、`etc/init.d/x3-offloadd`、`etc/x3-offloadd.conf` 与 `x3-owrt/out/build/` 对应副本 sha256 一致（`x3-ipv6`=`e4a6c939…`，init=`ec56f446…`）。`usr/sbin/x3-mode`、`etc/init.d/x3-mode`、`etc/init.d/x3-wifi24` 本轮未变（与 `m3l-rootfs` diff 为空）。
- `sh -n` 检查：对 `usr/sbin/x3-ipv6`、`usr/sbin/x3-mode`、`etc/init.d/x3-ipv6`、`etc/init.d/x3-offloadd`、`etc/init.d/x3-mode`、`etc/init.d/x3-wifi24` 全部通过。

### 0.2 方法与外部证据
- 静态逐行审查 daemon 全部 1060 行与上述脚本，并交叉核对本机构建树中的**实际运行内核 6.18 源码**（`cls_api.c`、`cls_flower.c`、`flow_dissector.c`、`airoha_ppe.c`）、**rootfs 中实际 `tc` 二进制反汇编**（`rtnl_talk` / 错误输出路径 / 格式串）以及 **procd 2026.11.03~fb611687 源码**（`instance.c`/`service.c`）、**busybox 1.38.0 源码**（`procps/ps.c`）与 `/etc/rc.common`、`/lib/functions/procd.sh`。
- 主机侧测试（仅在 `/tmp` 的临时副本上给 `run_tc`、`run_cmd_capture`、`now_ms` 注入 mock，不改原文件）：
  - **ASan + UBSan**（`-fsanitize=address,undefined -fno-sanitize-recover=all`）测试：
    - 结构化+随机模糊测试 **30 轮 × 30,000 帧（90 万帧）**（含 IPv4/IPv6、随机 ihl、分片头、截断帧、0–63B 超短帧、随机扩展头），期间穿插 `offload_pass`/`tick`/`install`/`delete`/GC/释放复用，校验哈希链表连通性、`flow_count == used 数`、`installed` 与 `pref_owner` 一致性。**ASan/UBSan 零内存错误/UB 报告，全部结构不变量成立**。
    - 针对 M4 新代码与历史机制的定点复现用例（下文标 `verified` 者均附复现或源码级证明）。
  - 真实 `run_tc`（原样复制源码）在主机 `fork/execv` 假 `tc` 脚本上实测管道/stderr 行为。
  - 按真实 `main` 100ms 循环节奏、`now_s()` 整数秒、模拟每次 `iw` 进程创建耗时 5/20/60ms 的时间模型运行原代码 `tick()`/`refresh_sta()`/`rate_check()` 25–70s，复现 `single=1` 守卫误报。
  - 反汇编 rootfs `usr/sbin/tc` 确认其 `rtnl_talk` 对 `ENOENT` 的输出字符串；核对 `m4_breakthrough.txt`（机上已测结果）确认 M4 IPv6 卸载主路径已在设备验证（`protocol ipv6 in_hw=1`、PPE `BND` IPv6 5T、8 流公网 IPv6 ~1010 Mbps）。
- **限制**：当前会话 `adb devices` 为空（无已连接设备），按只读要求也未对设备做任何修改或注入；因此未在设备实时跑 `stop`/`restart`、>24.8 天 uptime 或 IPv6 分片过机。相关项已区分标注源码级 `verified` 与运行表现 `speculation`。注意 `raw/m4_breakthrough.txt` §7 自己列出设备侧尚未补测的项目包括：**`single` 守卫回归、UDP offload、IPv6 单流门控、STA 掉线清理**——本次审核的 P2-4（`single` 守卫误回退）正落在这一未测盲区中。

---

## 1. 结论摘要（Verdict）

**Verdict：GO-with-fixes（有条件通过；不建议以当前二进制长期无人值守运行 >24 天或开启 `single=1`，建议尽快修复 P2 项并重出维护版）**

- **默认路径安全可用**：默认配置 `min_tcp=2, single=0, diag=0` 的 AP 桥接模式下，IPv6/IPv4 TCP/UDP 主卸载路径**未发现内存越界读写、未发现命令注入、未发现流表哈希/相等性不一致、未发现 pref 数组越界**。IPv6 解析的所有内存边界检查均正确（ASan 90 万帧零告警）；`tc` 用 `execv` 不经 shell；门控按 STA 对 TCP（含 v6）生效（默认单条 IPv6 TCP 流不卸载）；机器上 M4 IPv6 多流卸载已实测 ~1010 Mbps。
- **不能给出无条件 GO 的原因**：存在 **5 个 P2**（虽多为 M3l 沿袭或既有机制缺陷，但在 M4 上同样是实打实的可靠性问题）：
  1. ARM32 `long` 32 位溢出使守护在**开机 24.85 天**后时钟回跳 49.7 天，STA 刷新、reconcile、TTL/GC 大面积停摆；
  2. 每 1 个首包就建流且非 bulk 保活 60s，`flow_count` 被约 **34 个新五元组/秒** 的低速流即可填满，且表满后硬丢弃新流，整机新流学习停摆；
  3. `tc` 装规则连续/累计失败 3 次后 `dead=1` **永久拉黑活跃流**，`wifi reload`/短暂 PPE 拒绝恢复后长期活跃流再也上不了硬件；
  4. `single=1` 坍缩守卫每 10s 因 `refresh_sta` 改写 `rx_bytes` 保留 `rx_ts` 产生假性低速样本，**在稳定 400 Mbps 链路上误删规则并冷却 300s**（且与 `conf` 注释“非 0 才回退”不符）；
  5. init `stop_service` 的 `grep` 自匹配导致每次都睡满 6s，且在通知 procd 停止前手工 `kill -TERM`，触发 **procd 在停机过程中 5s 后重新拉起守护**，造成 `restart` 时新旧清理/扫规则/`clsact` 删除风暴（虽然 procd 进程串行化保证最终 `restart` 后最后一个实例能干净起来）。
- RA 脚本修复方向正确（AP 模式关闭与上游竞争的 odhcpd RA、`dhcpv4=server` 不动、幂等、模式文件正常路径保留 `prefer4`），但有路由模式切换后本机 RA 不再恢复、`relay` 被强改为 `disabled`、保留旧 overlay 升级时 S35→S95 短暂发 RA 窗口等 P3 边界问题。

### 严重度统计
| 严重度 | 数量（主条目） | 说明 |
|---|---:|---|
| P0 | 0 | 无 |
| P1 | 0 | 无 |
| P2 | 5 | P2-1 … P2-5 |
| P3 | 6 | P3-1 … P3-6 |
| P4 | 10（合并条目，含约 25 处子项小瑕疵） | P4-1 … P4-10 |

---

## 2. 详细发现（按严重度排序）

### P2-1 ARM32 上 `now_ms()` 的 32 位 `long` 乘法溢出：24.85 天后守护时间回跳 49.7 天，STA 刷新/reconcile/TTL 大面积冻结
- **位置**：`/tmp/m3k/x3-offloadd.c:93`（`static long last_tick_ms`）、`:98-108`（`now_ms`/`now_s`）、`:1038`、`:1051-1055`（主循环 `t`/`tms`）。
- **描述**：
  ```c
  static long now_ms(void) { ... return (long)ts.tv_sec * 1000 + ts.tv_nsec / 1000000; }
  static int now_s(void) { return (int)(now_ms() / 1000); }
  ```
  目标平台为 32 位 ARM EABI（交叉编译宏实测 `__SIZEOF_LONG__=4`；musl `time_t` 为 64 位，但强转 `(long)` 后乘法在 **32 位有符号 `long`** 下计算）。当 `ts.tv_sec` 达到 `2,147,483` 秒（`INT32_MAX/1000`，即 **24 天 20h 31m 23s**）时，`ts.tv_sec*1000` 溢出 32 位 `int`/`long`（C 语言有符号溢出 UB，ARM `mul` 指令实测按 2^32 回绕）。
  - `now_ms()` 从 `+2147483647` 附近跳到 `-2147483648`；`now_s()` 相应从 `+2147483` 秒跳到 `-2147483` 秒（`C` 除法向零取整）。
  - 即内部秒时钟 `t` **向后回跳 4,294,966 秒（49.71 天）**。此后 `t` 从 `-2147483` 每秒加 1，需要再过 **49.71 天** 才能重新爬回 +2147483。
- **影响**（在回绕后的约 49.7 天内）：
  - 全局 `sta_ts`、`rec_ts`、`log_ts` 保持回绕前的正值（~+2.147e6），`t` 为负值，故 `t - sta_ts >= STA_INTERVAL`、`t - rec_ts >= 60`、`t - log_ts >= LOG_INTERVAL` **全部长期为假**：
    - `tick:844-861` 的 `refresh_sta()` **约 49.7 天不再执行** → STA 掉线/漫游检测完全停摆；已离开 STA 的 installed 规则无法走 `"station gone"` 分支清理；新 STA/新 AP 不进入 `sta` 表，新流不被学习。
    - `reconcile()` **约 49.7 天不执行** → 游离 pref 200–247 规则不清理，外部消失的规则不标 uninstalled。
    - 周期 `state` 日志停摆约 49.7 天。
  - 回绕前已安装且 `exp` 为正（~+2.147e6）的规则，`t >= f->exp`（`offload_pass:682`、`tick:875`）在 `t` 爬回正值前为假；同时这些规则若在 CPU 上收不到帧（PPE 转发时），`f->last` 也是回绕前正值，`t - f->last` 为负 → `offload_pass:664` 的 `active = (t - f->last) <= 20` 因“负数 ≤ 20”反而**恒真**，gate 的 `"below min flows"` 也不会删它们 → **陈旧规则 TTL 失效、长期挂在 eth0 与 PPE 表项中**（最长至流表/外部条件变化或重启守护）。
  - 回绕前设置的 `next_try` / `no_offload_until`（正值）同样导致 `t >= next_try` / `t >= no_offload_until` 为假 ~49.7 天，老流重试与冷却判断异常（新装规则的 `exp/next_try` 用负 `t` 计算则可暂时自洽）。
  - `main:1052` 的 `tms - last_tick_ms` 在回绕那一拍也发生 32 位有符号减法回绕（最多跳过一次 tick，影响小，主害是上述秒时钟 `t` 的大回跳）。
- **修复**：
  ```c
  static int64_t now_ms(void) { struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts); return (int64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000; }
  static long long last_tick_ms;   /* 或 int64_t */
  /* now_s 最好也避免经 32-bit long 中转：*/
  static int now_s(void) { struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts); return (int)ts.tv_sec; }
  ```
- **标签**：**verified**（交叉工具链 `__SIZEOF_LONG__=4` 宏核验 + 32 位补码回绕精确数值计算 + 各比较分支逐步推演；未让真机跑满 24.8 天实测）。
- **备注**：非 M4 新增（`bak_v4` 同有），属整体守护正确性问题。

---

### P2-2 流表可被 ~34 个新五元组/秒的微流量永久填满（首包即占坑 + 非 bulk 60s GC + 满表直接丢弃新流）
- **位置**：`x3-offloadd.c:47`（`SHORT_GC 60`）、`:53`（`MAX_FLOWS 2048`）、`:611-614`（满表返回、`flow_alloc`）、`:876`（GC 条件）。
- **描述**：
  - `handle_frame` 对目的 MAC 属于已知 STA 的任何 TCP/UDP 帧（排除非首分片后），**收到第 1 个包就分配 `flows[]` 槽位**（无最小包数/字节预过滤），`pkts=1, bytes=iplen`。
  - 未达到 `THRESHOLD`（256 KiB）的非 bulk 流保留时间为 `SHORT_GC = 60` 秒（`t - f->last > 60` 才释放）。
  - 当 `flow_count >= MAX_FLOWS (2048)` 时，`handle_frame:611` 直接 `return 0`：**既不淘汰老的小流，也不记日志/计数**，所有新流（包括真正的 bulk TCP/UDP 流）一律无法进入学习表。已存在的 installed 流到期删除后若因新流挤不进槽位，恢复也受影响（新流进不来）。
  - 维持满表所需速率：`2048 / 60s = 34.1` 个新五元组/秒（每包仅 60B 时仅约 **16–20 kbps** 带宽）。
- **影响**：
  - 保护 offload 学习的流表对极低速随机源端口流量（LAN/WAN 侧 UDP 扫描、针对已做端口转发/UPnP 映射到 STA 的 P2P 端口流量、BT/PT 下载时的高频对端 churn）极其脆弱。满表期间**所有 STA 的新流都无法被硬件卸载**，吞吐回落到纯 CPU 水平（桥接转发本身不断网、不丢包，属可用性功能丧失而非崩溃）。
- **复现（verified）**：在 mock 守护测试（`harness2`）中向 STA MAC 发送 2100 个互不相同的单包 UDP 流（60B/个）：
  - `added=2048, flow_count=2048`（满表）；随后发一个正常 1400B TCP bulk 流，`handle_frame` 返回 **0**（被拒绝学习）。
  - 不再发新流时，这些 1 包流在 `last+59s` 仍有 **2048** 个存活，到 `last+61s` 才全部 GC；若攻击/P2P churn 持续以 ≥35 个新五元组/秒进入，表持续满载。
- **修复**（任选或组合）：
  1. 缩短非 bulk 候选流的驻留（`SHORT_GC` 改为 3–5s，60s 只用于已装过规则/曾达 bulk 的流）；
  2. 满表时**淘汰最旧/最小 `bytes` 的未安装非 bulk 流**腾出槽位（LRU/最小计数淘汰），而不是硬丢新流；
  3. 或为每个源/每 STA 设候选上限、对新五元组先在小容量短窗口（如 2s）预统计表累计到数 KB 再晋升进 `flows[]`；
  4. 增加满表丢弃计数并在 `state` 日志输出 `drop_flow_full=N`，避免静默失效。
- **标签**：**verified**（代码路径与主机 mock 实测复现槽位耗尽与新流拒绝；真实网络中 P2P/扫描触发频率分析为合理推断）。

---

### P2-3 3 次 `install_rule` 失败后 `dead=true` 永久拉黑该流：条件恢复后，只要流量不断就永远不再上硬件
- **位置**：`x3-offloadd.c:54-55`（`MAX_TRIES 3`、`RETRY_AFTER 20`）、`:460-466`（失败置 `dead`）、`:663`、`:674`（`offload_pass` 跳过 `f->dead`）、`:876`（只有非 installed 且超过 `FLOW_GC=300s` 无包才释放）、`:603`（任何匹配帧刷新 `f->last`）。
- **描述**：
  - `install_rule` 连续重试逻辑：失败时 `f->tries++`、`f->next_try = t + 20`，`if (f->tries >= MAX_TRIES) f->dead = true;`。
  - `f->tries` **只在安装成功时清零**（`:471`），不会随时间衰减——所以并不要求“连续”失败，在流的整个生命周期内累计 3 次失败（即使三次相隔数天）都会置 `dead`。
  - `dead` 一旦置位**没有任何地方清除**，`offload_pass` 第一、第二循环都跳过它；流槽也不会被 GC，只要流还有任何流量（哪怕低速保活包每 <300s 到一次，`f->last` 一直刷新），这个五元组就**终生不再尝试硬件卸载**，且没有任何一条日志明确说明“该流已被永久放弃”。
- **影响**（真实场景）：
  - `wifi reload` / AP 接口重建 / 驱动短暂 `-ENOSPC`（PPE 哈希桶满）/ 瞬时 netlink 抖动持续 40 秒左右：三次重试窗口恰好覆盖故障期，期间 CPU 转发正常、守护照常嗅探到帧并刷新 `f->last` → 这批正在跑的 TCP/UDP 流全部进入 `dead`。
  - 故障恢复后（几十秒后），这些**长连接大流量流继续在 CPU 上跑几十分钟甚至几天，却再也不会被卸载**；只有该五元组完全静默超过 `FLOW_GC=300s` 被释放后，未来重新出现的新包才会新建流重新学习。对长时下载、长连接游戏/QUIC、持续多流业务等于卸载功能永久性局部失效（直到重启守护）。
- **复现（verified）**：`harness2` 测试中构造 2 条同 STA 的 bulk TCP 流，令 mock `tc` 在 t=1000–1050 返回失败（流量每秒到达保持 `active`）：t=1050 时 `dead flows = 2 (n_fail=6)`。随后令 mock `tc` 恢复正常、流量持续不间断跑到 t=2010（960 秒后）：`still_dead=2, installed=0, new_rules_added_since_recovery=0`。
- **修复**：
  - 把“永久 `dead`”改为**有上限的长退避**：例如失败 3 次后不设永久标记（或设 `f->dead` 但在 `t >= f->next_try` 后允许重试），令 `f->next_try = t + 300`（或指数退避封顶 10 分钟），到期重试前将 `f->tries` 清零重新计数；
  - 或者让 `f->tries` 随无失败时间衰减（`last_fail` 距今 >60s 则 `tries` 清零），保证只有短窗口内的连续失败才累计；
  - 进入长退避时打一条日志（`backoff flow for 300s after 3 add failures`）以便运维可见。
- **标签**：**verified**（主机 mock 实测复现与代码全路径核验）。

---

### P2-4 `single=1` 坍缩守卫误报：`refresh_sta` 覆盖 `rx_bytes` 却保留 `rx_ts` 导致每 10s 一个假性低速样本，稳定高速链路也会误删规则并冷却 300s；且 `mbps==0`/`rate_peak` 逻辑与注释和上一轮审核记录不符
- **位置**：
  - `x3-offloadd.c:356-374`（`refresh_sta` 计数/时间戳结转；关键行 **`:371`** `newsta[cur_new].rx_bytes = v;`）
  - `x3-offloadd.c:844-845,866-868`（`tick` 同一拍先 `refresh_sta` 后 `rate_check`；`STA_INTERVAL=10` 在 `:51`）
  - `x3-offloadd.c:750-758,772-781`（`rate_check` 计算 `dt`/`mbps` 与坍缩判定）
  - `m4-rootfs/etc/x3-offloadd.conf:11`（注释明确写 `峰值 >=280Mbps 后掉到 <120Mbps（且非 0，排除流正常结束）`）
  - 参考历史记录：`x3-owrt/reports/audit_m3l_round1.md` 表中 P2-1（声称已改为 `mbps<=0` 仅清 `rate_peak`）与 P2-2（声称已修保留 `rx_ts`）。
- **描述**：
  1. `refresh_sta` 先把 `rx_bytes` 和 `rx_ts` 从旧 `sta` 结转过来（`:361-362`），随后解析 `tx bytes:` 时又执行 `newsta[cur_new].rx_bytes = v`（`:371`）把计数器更新成**本次 `iw` 命令时刻的最新值**，却**不改 `rx_ts`**（注释 `:372-373` 特意“保留 carry-over `rx_ts`”）。
  2. 在 `tick` 中 `refresh_sta(t)` 与 `rate_check(t)` 在同一轮调用内背靠背执行。`rate_check` 对每个 AP 再 `popen` 一次 `iw`（耗时数 ms 到数十 ms），读到新的 `rx` 后：
     - `dt = t - sta[si].rx_ts` ≈ **1 秒**（沿用上一秒时间戳）；
     - 但 `rx - sta[si].rx_bytes` 只是**两次 `iw` 进程间隔几 ms~几十 ms 内传输的字节数**（分母却按 1s 算）→ 算出的 `mbps` 被缩小了约 `间隔ms/1000` 倍！
     - 例如间隔 20ms、链路恒定 400 Mbps：间隔内传输约 1,000,000B，`mbps = (1e6*8)/(1*1e6) = 8` Mbps；间隔 5ms 时算出约 2 Mbps；间隔内传输 0 字节时 `rx > rx_bytes` 不成立 → `mbps=-1` 跳过（不打印 diag，也不坍缩）；间隔内传了少量字节但整除得 0 时 **`mbps == 0` 也进入守卫分支**。
  3. 守卫条件 `if (single_guard && f->rate_peak >= GUARD_PEAK_MBPS && mbps < GUARD_MIN_MBPS)`（`:773-774`）**没有 `mbps > 0` 判断**，`mbps == 0` 会触发 collapse；且外层 `if (mbps >= 0)`（`:758`）导致 `mbps == -1`（流量暂停/为 0 增量）时**不清除 `rate_peak`**——与 `conf` 注释的“且非 0，排除流正常结束”和 `audit_m3l_round1.md` P2-1 声称的修复均不一致。也就是说上一轮审核记录里写的守卫修补代码**不在当前发布的 C 源码中**（`m3l-rootfs` 终版二进制未逐字节反编译，但当前 M4 源码与 `m4-rootfs` 二进制已确认一致，确定 M4 发布版无此逻辑）。
- **影响**：
  - **`single=1` 时**（`single=1` 强制 `min_tcp=1`）：只要 WiFi 下行峰值达到过 ≥280 Mbps（常见，5G WiFi 单流峰值可达 300–800 Mbps），每 10s 一次的伪低速样本都会误判为“硬件坍缩”→ **删掉正常工作的规则并冷却 `GUARD_COOLDOWN=300` 秒**。冷却 300s 结束后重装、峰值再次冲上 280，下一个 10s 刷新点又误删 → 在其实没有坍缩的高带宽单流上制造周期性的“卸载几秒 → CPU 冷却 5 分钟”锯齿。真实硬件坍缩时的守卫功能本身也因采样被污染而不可靠。
  - **`diag=1` 时**（即使 `single=0`）：每 10s 打出一条远低于真实速率的 `diag: sta=... tx_rate=N Mbps` 异常值（N≈1–25 或为 0 增量跳过一拍），干扰性能定位。
  - 默认配置 `single=0, diag=0` **不受影响**（`rate_check:705` 直接返回，不跑 `iw` 也不读这些计数器）。
- **复现（verified）**：在主机按原代码真实 `tick()` + `mock_now_ms()` 模拟（`iw tx bytes` 严格按恒定 400 Mbps 单调递增，每次 `iw` 调用模拟消耗 5/20/60ms 真实墙钟时间，完整跑 `main` 的 100ms 循环、`now_s()` 秒粒度与 `tick` 200ms 节流）：
  - 5ms spawn：`collapse: ... rate dropped to 2 Mbps (peak 467) -> fallback to CPU`，全程 6 个 <120Mbps 的伪低速 diag 采样；
  - 20ms spawn：`collapse: ... rate dropped to 8 Mbps (peak 436)`，6 个低速采样；
  - 60ms spawn：`collapse: ... rate dropped to 24 Mbps (peak 450)`，7 个低速采样；
  - 首拍误坍缩均发生在 **t=110s**（第一次 `refresh_sta` 10s 周期点）。
- **修复**：
  1. `refresh_sta` **不要写 `rx_bytes`/`rx_ts`**（删除或改掉 `:371` 的赋值；采样计数与采样时间只由 `rate_check` 一处更新；新出现的 STA 用 `rx_bytes=0, rx_ts=0` 初始化，结转旧 STA 时原样保留 `rx_bytes` 与 `rx_ts` 两个字段）。这样下一个 `rate_check` 的 `rx` 增量就是完整 ~1s 的真实字节增量。
  2. `rate_check` 按注释语义显式处理 `0`：
     - 区分“字节零增量（流暂停/结束）”与低速：当 `dt>0` 时计算速率 `mbps`，若 `rx == prev_rx`（字节完全没动，且能排除计数器重置）则清 `f->rate_peak = 0` 且**不**触发 collapse（或明确只在 `mbps > 0` 时判坍缩）；
     - 坍缩条件改为 `mbps > 0 && mbps < GUARD_MIN_MBPS`（与 `conf` 和 round1 审核声明一致），并确认非 `time` 跳变引起的负 `dt`；
     - 给 `rate_check` 补充 `cmd_out_truncated(slen)` 保护（与 `refresh_sta` 一致，小项）。
- **标签**：**verified**（代码算术与源码控制流 + 主机时间模型下运行未改逻辑的原函数复现；具体误报 mbps 数值取决于真机两次 `iw` 进程间隔时长）。

---

### P2-5 `/etc/init.d/x3-offloadd` 的 `stop_service`：`ps|grep` 自匹配导致每次必睡满 6s；且在通知 procd 停止前手工 `SIGTERM` 守护 → procd 5s 后中途重生守护，引发双份清理与扫 pref/`clsact` 删除风暴
- **位置**：
  - `m4-rootfs/etc/init.d/x3-offloadd:32-49`（`stop_service`；自匹配行 **`:40`** `ps | grep -q '^ *[0-9]* root .* /usr/sbin/x3-offloadd'`；手工 kill `:34-36`；扫规则与删 qdisc `:45-48`；`respawn` 参数 `:26`）
  - `m4-rootfs/etc/x3-offloadd.conf:2`（用户文档指定改配置后执行 `/etc/init.d/x3-offloadd restart`）
  - `m4-rootfs/etc/rc.common`（`stop()`：先 `stop_service "$@"` 再 `procd_kill ...`）、`m4-rootfs/lib/functions/procd.sh:581-589`（`_procd_kill` → ubus `service.delete`）
  - 本地源码核对：procd `2026.11.03~fb611687` `service/instance.c`（`:2106-2125` 旧式 `respawn` 数组解析 `vals={3600,5,5}`，`in->respawn_timeout=vals[1]=5`、`in->respawn_max=vals[1]`、`respawn_on_failure` 保持 false；`instance_exit_done:1425-1442` 在 `!in->halt` 且 `in->respawn` 时调 `instance_respawn_exit` → `instance_respawn_schedule`；`instance_timeout:1289-1320` 到点执行 `instance_start`；`instance_stop:1548-1561` 才设 `in->halt=true, in->respawn=false`），busybox `1.38.0` `procps/ps.c:728,789-799`（默认输出列 `  PID USER       VSZ STAT COMMAND`，行格式 `printf("%5u %-8.8s %s %s  ", ...)` 后接 `/proc/pid/cmdline`）。
- **描述**：
  1. **`grep` 自匹配（`:40`）**：管道中 `grep` 进程自身的命令行就是 `grep -q ^ *[0-9]* root .* /usr/sbin/x3-offloadd`，它本身完全匹配正则 `^ *[0-9]* root .* /usr/sbin/x3-offloadd`（`root ` 后到末尾的 `/usr/sbin/x3-offloadd` 可被 `.*` 覆盖）。`ps` 先扫 `/proc` 再写管道，而 `grep` 在读取前一直阻塞在管道上，因此 `ps` 扫描时 `grep` 进程必定存在且其 cmdline 已含该字符串；该匹配位置在 `cmdline` 前 ~60 字符内，即便 `terminal_width` 默认 80 截断也完整保留。因此 `grep -q` **每次都匹配成功**，`|| break` 永不触发，`while` 循环**每次都睡满全部 6 秒**（外加 6 次 fork `ps`+`grep` 的时间，在 Cortex-A7 上约 6.2–6.6s）。
  2. **手工 `kill -TERM` 触发 procd 停机途中重生**：
     - `rc.common` 在 `USE_PROCD=1` 下的 `stop()` 顺序是：先调用本脚本自定义的 `stop_service()`，结束后才调 `procd_kill`（ubus `service.delete`）。
     - `stop_service` 在 `:34-36` 直接对守护进程发 SIGTERM 时，procd 内部的 `in->halt` 仍为 `false`、`in->respawn` 仍为 `true`。
     - 守护收到 SIGTERM 后很快（通常 0.5–2s）执行完 `cleanup()` 并以 **exit 0** 退出。按 procd `instance_exit_done` / `instance_respawn_exit`（旧式 `respawn` 数组 `respawn_on_failure=false`，exit code 0 也走重生调度），procd 为 `in->timeout` 挂上 **5000ms（5s）** 的重生定时器，5 秒后 `instance_timeout` 直接 `instance_start(in)` **重新拉起 `/usr/sbin/x3-offloadd`**。
     - 此时 `stop_service` 还在睡它那必睡的 6s（或刚开始跑 `for p in $(seq 200 247): tc filter del` 的 48 次 `tc` 与 `tc qdisc del clsact`）。于是出现：**新重生的守护正在 `setup()`/`sweep_prefs()`，而旧 `stop_service` 正在并发删除 pref 200..247 和 `clsact`**；紧接着 `rc.common` 才执行 `procd_kill` 把这个刚重生的守护又停掉（它又跑一次 `cleanup()` 扫 48 个 pref 和删 `clsact`）。
- **影响**：
  - 每次 `/etc/init.d/x3-offloadd stop` 或 `restart`（用户改配置的标准操作）耗时从约 1–2s 拉长到约 **8–10s**，并在过程中产生**数百次冗余 `tc` 进程 fork/exec**（守护 `cleanup` 的 `delete_rule`+48 sweep + `stop_service` 的 48 sweep + 中途重生守护的 `setup` 48 sweep + 该重生守护再次 `cleanup` 等），造成规则、`clsact` qdisc 反复增删、CPU 瞬时冲高、syslog 交错刷屏。
  - 诚实说明边界（避免夸大）：procd 的 `instance_exit_done`/`instance_update` 有串行化保护——procd 停止旧实例（`in->halt=true`）后若收到新 `start` 且 `in->proc.pending` 为真，只置 `in->restart=true`，**等新进程完全退出回收后才启动下一份进程**。因此在 `restart` 路径上，由 procd 最后拉起的那个实例的 `setup()` 会在所有旧实例清理结束之后运行，**不会永久留下没有 `clsact` 的孤儿守护**（最终能自恢复）。这主要是一个确定的运维慢、进程风暴与短时规则抖动问题，而非不可恢复的损坏。
  - 另注（非自匹配问题）：`:34` 的 `awk '$5 == ... || $6 == ...'` 对本机 busybox `ps` 默认 5 列格式（`PID USER VSZ STAT COMMAND`）在无额外参数时 `$5` 恰好等于 `/usr/sbin/x3-offloadd`，**当前能杀对进程**；但若给守护加参数并改变列位置，脆弱性仍在。守护自身的 `cleanup()` 已经包含 `sweep_prefs()`（`:943`），`stop_service` 再扫一遍完全冗余。
- **修复**：
  - **首选：直接删除整个自定义 `stop_service()`**，并在 `start_service()` 里加 `procd_set_param term_timeout 10`。
    - 原理：不定义 `stop_service` 时，`rc.common` 的默认 `stop_service` 为空操作，`stop()` 直接执行 `procd_kill` → ubus `service.delete` → procd `instance_stop(in, true)` **先设置 `in->halt=true, in->respawn=false`** 再发 SIGTERM。守护收到 SIGTERM 后由 `on_sig` 置 `stopping` 安静退出并自行跑 `cleanup()`（删自己的规则与 `clsact`），procd 回收进程，**不会重生**；超过 `term_timeout`（设 10s 足够跑完约 100 次 `tc` 删除）才由 procd 兜底 SIGKILL。无需手工 `ps`、无需 6s 盲睡、无需脚本重复扫 pref。
  - 如果坚持保留自定义 `stop_service`，必须先调 `procd_kill`（或先 ubus 通知 procd 停止实例）再等待特定 PID（用 `/proc/$pid/cmdline` 或 pidfile 判断，不要用会匹配自身命令行的 `ps | grep`）。
- **标签**：**verified（源码级确定性与自匹配本地复现）**——正则自匹配已在本机实测成立，procd 状态机与超时数值来自本机实际构建的 procd 源码逐行核对；精确到毫秒的墙上时间交错未在无连接设备上实跑（标 `speculation` 的部分仅限于真机 `restart` 总耗时落在哪个具体秒数，逻辑上的“6s 必睡 + 停机中 5s 重生定时器已武装”是源码确定的）。

---

### P3-1 `tot_len` / `plen` 从不与实际捕获长度 `n` 及 L4 偏移位置核对：可从以太网填充字节读端口、可伪造长度绕过 256KB 阈值提前装规则
- **位置**：`x3-offloadd.c:559-596`（IPv4 `:570-577`、IPv6 `:583-592`）、`:601`（`f->bytes += iplen`）、`:43`（`THRESHOLD`）。
- **描述**：
  - 内存边界只用 `n`（`recv` 实收字节数，因 `buf[2048]` 且未用 `MSG_TRUNC` 故 `0 <= n <= 2048`）检查：`if (n < l4 + 4) return 0;`——所以**不会越界读内存**。
  - 但**从不检查 IP 头声明的长度本身是否自洽**：既没有要求 `tot_len >= (l4 - 14) + 4`（IPv4）/ `plen >= (l4 - 54) + 4`（IPv6，保证端口字节落在声明的 IP 载荷内），也没有要求 `iplen <= n - 14`（声明长度不超过实际帧长）。
  - 因此：
    - **从以太网填充/padding 字节读取“端口”**：IPv4 设 `tot_len = 20`（纯 IP 头，零 L4 载荷），线上帧按以太网最小长度填充到 60B，`n=60 >= l4+4(=38)`，代码照样把 `b[34..37]`（属于以太网填充区，不属于 IP 包）当成源/目端口建流。IPv6 同理：`plen=2`（载荷仅 2B，IP 载荷在偏移 56 结束）但以太网帧 60B 时，`b[54..57]` 中的 `dport` 两个字节（`b[56..57]`）已在声明的 IPv6 载荷之外。
    - **伪造大长度字段绕过 256 KiB 字节阈值**：`f->bytes += iplen` 直接累加头里的 `tot_len`/`plen+40`。LAN 侧任何能向某 STA MAC 发帧的主机（或上游被控网关/畸形帧源）只需发 **60B 小帧但把 `tot_len` 填成 `65535`**，每条流只要 **5 个这样的小帧（线上真实流量共 300B）** 就被记为 `bytes = 327,675 >= 262,144`。若该 STA 另有 ≥1 条 bulk TCP 满足 `min_tcp=2`（UDP 只需自身 `MIN_UDP=1` 即可），`offload_pass` 就会为这些“小流量/畸形流”安装 `skip_sw` 硬件卸载规则。而这些声明长度大于实际帧长的包在真正的 CPU IP 协议栈路径（`ip_rcv`/`ip6_rcv` 的长度检查）本会被直接丢弃，守护却在栈前 `ptype_all` 提前学习并给它们装规则。
  - 正常流量（真实包头 `tot_len`/`plen` 与帧长一致）计数准确，不受影响；此问题属于**畸形/敌意帧下的学习与计费完整性缺陷**（不造成内存破坏，规则也只 redirect 到该目的 MAC 所属 STA 的 AP，不会把流量引到第三方主机）。
- **复现（verified，ASan 测试环境）**：
  - `tot_len=20`、`n=60` 的 IPv4 帧 → `handle_frame` 返回 1，学到 `sport=4660 (0x1234), dport=443`，端口值来自放置在填充区的测试字节。
  - `plen=2`、`n=60` 的 IPv6 帧 → `handle_frame` 返回 1，学到 `dport=50000`，该端口位于声明载荷末尾（偏移 56）之外。
  - IPv4 两条不同流各发 5 个 60B 帧（`tot_len=65535`）→ `f->bytes` 各为 `327675`，调用一次 `offload_pass(100)` 后**两条流均 `installed=true`**；IPv6 两条流各 5 个 60B 帧（`plen=65400`，不触发下条的 uint16 回绕）→ 同样双双安装成功。
- **修复**：
  - IPv4：读 `tot_len` 后要求 `ihl*4 + 8 <= tot_len`（至少装得下 UDP 头 8B；TCP 可进一步要求 `ihl*4 + 20 <= tot_len` 并按 TCP data offset 核对，最少也要保证 `l4 + 4 <= 14 + tot_len`）且 `tot_len <= (uint32_t)(n - 14)`；不满足直接 `return 0`（交 CPU 栈自行丢弃/处理）。
  - IPv6：计算后用 32 位保存总长度 `uint32_t tot = (uint32_t)plen + 40`，要求 `tot <= (uint32_t)(n - 14)`（标准 1500 MTU 下 IP 包 ≤1500B 完全容纳在 `n` 内；如链路上真有 >2034B 的 jumbo MTU 也可放宽为 `l4 + 4 <= 14 + tot` 仅校验端口在声明载荷内，同时字节计费取 `min(tot, (uint32_t)(n-14))`），并要求 `plen >= (uint32_t)(l4 - 54) + 4`（端口四字节必须在声明载荷内）再读 `b[l4..l4+3]`。
- **标签**：**verified**（主机测试实测复现端口取自填充区、阈值绕过装规则与内存安全边界）。

---

### P3-2 IPv6 `iplen = (uint16_t)(plen + 40)` 16 位回绕：超大合法载荷包字节被算成几十字节；IPv6 Jumbogram（`plen=0`）被按 40B 计数
- **位置**：`x3-offloadd.c:584-585`（`uint16_t plen = ...; iplen = (uint16_t)(plen + 40);`，`iplen` 声明在 `:559` 为 `uint16_t`）。
- **描述**：
  - C 整数提升使 `plen + 40` 在 `int` 下计算（最大 `65535 + 40 = 65575`，本身不溢出 `int`），随后**强转回 `uint16_t` 模 65536 截断**。
  - 当 `plen >= 65496`（`65536 - 40`）时发生回绕：例如 `plen = 65535` 时 `iplen` 变成 **39**；`plen = 65496` 时 `iplen` 变成 **0**。不带 jumbo 选项的标准 IPv6 头里 `plen` 最大可达 65535，因此在支持 ~64KB 大包的环境（某些 jumbo/特殊接口）下，这类最大包几乎不被计入流字节数，导致永远达不到 256KB 阈值。
  - 此外 IPv6 **Jumbogram**（RFC 2675）固定头 `plen == 0`、真实长度放在 Hop-by-Hop 扩展头的 `Jumbo Payload` 选项（type `0xC2`）里。`ipv6_l4_offset` 会把 `nh==0` 当普通 HBH 头跳过（能解析到后面的 TCP/UDP），但 `handle_frame` 仍按 `iplen = 0 + 40 = 40` 累加，64KB/更大的 jumbo 包每包只记 40 字节，低估三个数量级。
- **复现（verified）**：构造 `plen=65535` 的 IPv6 TCP 帧调用 `handle_frame` 一次，实测 `flows[0].bytes == 39`（而非 65575）。
- **修复**：`uint32_t iplen`（`f->bytes` 本来就是 `uint64_t`，累加无需截断）改为 `iplen = (uint32_t)plen + 40`；若 `plen == 0`（jumbogram），要么在 HBH 里解析 `Jumbo Payload` 选项取 32 位真实长度，要么直接 `return 0` 不卸载 jumbogram（简单安全）。
- **标签**：**verified**（复现数值精确匹配）。

---

### P3-3 IPv6 Fragment 扩展头：`M=1` 的“首个分片”被当作完整流学习并生成 5T 规则；且所有带 Fragment 头的报文在 Linux tc-flower 软件分流中都不会匹配非零 `src_port`/`dst_port`
- **位置**：`x3-offloadd.c:535-539`（`ipv6_l4_offset` 的 `else if (nh == 44)` 分支，`:537` `& 0xfff8`）；对照 IPv4 路径 `:568`（`& 0x3fff` 同时丢弃 MF=1 与 offset!=0）。
- **描述**：
  - Fragment 头 16 位偏移/标志字段布局：高 13 位是 Fragment Offset（对应掩码 `0xfff8`），bit 1–2 为保留位，bit 0 为 **M（More Fragments）标志**。
  - 代码 `v & 0xfff8` 只拒绝“偏移非 0 的后续分片”，**允许偏移 0、M=1 的首个分片通过**。M=1 表示后面还有更多分片——这是一个**不完整的 TCP/UDP 数据报首段**（不是完整报文），守护却从其前 4 字节取出端口建五元组、只按首片 `plen+40` 计字节，并最终安装带 `src_port`/`dst_port`/`ip_proto` 的整条流规则。非首片（offset!=0）则因返回 0 完全不进 `handle_frame` 统计（首片刷新 `last`，后续分片既不刷新也不计数）。
  - 对比 IPv4：`v & 0x3fff` 中 `0x2000` 是 MF 位、`0x1fff` 是 offset，MF=1 或 offset≠0 一律丢弃，仅放行 MF=0 且 offset=0 的完整未分片报文。两者策略不一致。
  - **与内核 tc-flower 匹配语义交叉核对（内核 6.18 源码）**：
    - `net/core/flow_dissector.c:1576-1603`：遇到 `NEXTHDR_FRAGMENT` 时，**一律** `key_control->flags |= FLOW_DIS_IS_FRAGMENT;`，只有设置了 `FLOW_DISSECTOR_F_PARSE_1ST_FRAG` 才继续解析首个分片的 L4 头。
    - 同文件 **`:1672-1674`**：`if (!(key_control->flags & FLOW_DIS_IS_FRAGMENT)) __skb_flow_dissect_ports(...);` ——只要出现 Fragment 头（**包括 offset=0 的原子分片和首分片**），`ports` 键都不填充。
    - `net/sched/cls_flower.c:350-351`（`fl_classify`）：调用 `skb_flow_dissect(..., FLOW_DISSECTOR_F_STOP_BEFORE_ENCAP)`，**没有传 `FLOW_DISSECTOR_F_PARSE_1ST_FRAG`**。
    - 结论：带 Fragment 头的包在 flower 匹配时 `ports` 为 0，无法命中守护安装的带非零 `src_port`/`dst_port` 的 flower 规则。若原子分片（M=0, offset=0）倒是完整报文，也一样在 flower 端口匹配上落空。
  - 原子分片（`M=0, offset=0`）本身包含完整 TCP/UDP 段，业务层面可转发，但因上述内核端口匹配语义同样无法命中本守护的端口规则。
- **影响**：
  - IPv6 发生分片时（如上游发超大 UDP 且 PMTUD/DF 异常触发分片），守护会学习首片、计入首片字节、消耗 `flows[]` 槽位，并在达到门控后安装占用 pref（最多 48 个宝贵槽位）和潜在 PPE 表项的规则，而这些规则**在 tc 软件分类下匹配不到这些分片包**，成为 60s TTL 内占位的“空转规则”，并打出误导性的 `add ... v6 tcp` 日志。
  - 若 PPE 硬件对带 Fragment 头（固定 IPv6 头 `Next Header = 44`）的报文有不同匹配行为（例如硬件不做端口匹配而按其它字段命中，或只命中首片转发而其余分片走 CPU 桥），可能出现同一条流的流量被拆到两条路径；此项属于对硬件行为的推测，真机未实测（无设备连接）。
- **修复**：
  - **推荐最简方案**：在 `ipv6_l4_offset` 中直接**不支持 `nh == 44`**（删除 `else if (nh == 44)` 分支，让 Fragment 头落入 `else return 0`）——所有带 IPv6 Fragment 头的包一律走 CPU 路径，不学习、不占 pref、不装规则。这与内核 flower 端口分流能力严格一致，也与 IPv4 拒绝分片的保守意图一致。
  - 若仅想最小改动消除“不完整首片被卸载”风险，最低限度把掩码从 `0xfff8` 改成 **`0xfff9`**（`0xfff8 | 0x0001`，同时拒绝 M=1），但即便如此，原子分片规则仍无法匹配 flower 端口，故仍推荐前一种整体跳过 `nh==44` 的做法。
- **标签**：**verified**（守护解析与装规则行为经 harness 实测：M=1 首片 `handle_frame` 返回 1 可进 `install_rule`、offset!=0 返回 0；内核 flower 端口分流不匹配由 `flow_dissector.c` 与 `cls_flower.c` 源码直接证明）。**speculation**（PPE 硬件是否会对 Fragment 头报文命中该 5T FoE 条目/部分路径转发，未在连接中的设备上实测）。

---

### P3-4 与 `x3-mode` 路由模式的联动缺陷：AP 模式 `bridge-ra` 把 `ra/dhcpv6=disabled` 持久写盘后，切到 `x3-mode router` 不会恢复本机 RA/DHCPv6
- **位置**：
  - `m4-rootfs/usr/sbin/x3-ipv6:19-23`（AP 模式提交 `dhcp.lan.ra=disabled`、`dhcp.lan.dhcpv6=disabled` 到 flash）
  - `m4-rootfs/usr/sbin/x3-mode:48-85`（`do_router`：`:51` `tar -C / -cf "$BACKUP" etc/config` 拍快照，`:59-65` 建 `network.wan` IPv4 静态口，`:66` `uci set dhcp.lan.ignore='0'` 打开 LAN DHCP；**全程不设置 `dhcp.lan.ra` / `dhcp.lan.dhcpv6`**，`:82` `uci commit` 落盘）
  - `m4-rootfs/usr/sbin/x3-mode:103-108`（`do_ap` 无备份兜底时 `delete network.wan`、`dhcp.lan.ignore='1'` 等，也不设 `ra`）
  - `m4-rootfs/etc/config/dhcp:36-38`（M4 rootfs 默认 `ra disabled`、`dhcpv4 server`、`dhcpv6 disabled`）；对照 `m3l-rootfs/etc/config/dhcp` 原为 `ra server`、`dhcpv6 server`。
- **描述**：
  - 设备在 M4 AP 模式启动过一次后，`S95x3-ipv6` 的 `bridge-ra` 已经把磁盘上的 `/etc/config/dhcp` 里的 `ra` 和 `dhcpv6` 都改成了 `disabled`（持久化）。
  - 之后用户执行 `x3-mode router`：`do_router` 先把当前（`ra` 已是 `disabled` 的）`/etc/config` 打进 `/root/x3-mode-backup.tar`；然后把 `dhcp.lan.ignore` 改为 `'0'`（启用 `lan` 的 DHCP 服务）并重启。
  - 进入路由模式后，`network.wan` 存在，`ensure_bridge_ra` 第 19 行 `return 0` 不再干预——这本身符合“只在 AP 模式强制关 RA”的意图；**但因为 `x3-mode` 从不主动打开 `ra`/`dhcpv6`，磁盘上它们仍是 `disabled`**。路由模式下 `ignore` 已从 1/无 变成 0，`ra=server` 却变成了 `ra=disabled`。
  - 对比 M3l/M3h 行为：M3l 的 `dhcp` 配置里 `ra server` / `dhcpv6 server`，`x3-mode router` 设 `ignore='0'` 后，odhcpd 在路由模式下会在 LAN 上按 `server` 提供 RA/DHCPv6（至少可通告 ULA 前缀；若像 M3h IPv6 GUA/NAT66 手工实验那样在 `br-lan` 配置 GUA/委派前缀并依赖 odhcpd RA 通告给客户端，正是靠 `ra server`）。
  - 补充背景：`x3-mode do_router` 给 WAN 配的本身只是 IPv4 `static`（`192.168.1.13`，无 `network.wan6`、无 IPv6 默认路由/PD 配置；sysctl `80-x3-ipv6.conf` 只对 `br-lan` 设 `accept_ra=2`），因此路由模式 WAN 侧 IPv6 自动连通本来就没被 `x3-mode` 配好；但本次 M4 新引入的具体回退是：**把原本随 `ignore=0` 一起生效的 `ra=server`/`dhcpv6=server` 悄悄留成了 `disabled`**，而且之后运行 `x3-ipv6 on` 也不会把它改回来（`ensure_bridge_ra` 只会关不会开）。路由模式文档定位为备用拓扑（验收主要测 IPv4 DHCP/NAT），故评 P3 而非 P2。
  - `x3-mode bootcheck` 的 5 分钟未 confirm 自动回退（`:193-199`）恢复 tar 备份（其中 `ra=disabled`）并删掉 `PENDING` 后重启，回 AP 模式后 `ra=disabled` 与 `network.wan` 不存在的状态一致，**无回退死循环**。
- **修复**：
  - 让 RA 配置显式跟随模式，而不是依赖一份全局被改过的 `/etc/config/dhcp` 碰运气：
    - `do_router` 中显式设置路由模式的 RA 策略（例如若希望本机提供 IPv6 RA/DHCP 则 `uci set dhcp.lan.ra='server'`、`uci set dhcp.lan.dhcpv6='server'`，或者保存并恢复用户原始配置值），并为路由模式 WAN 明确配置 `network.wan6`（或 `wan` 的 IPv6 `accept_ra=2`）与 odhcpd 前缀源；
    - `do_ap` 恢复 AP 时确保 AP 策略（`ra/dhcpv6 disabled`）一致；
    - 或在 `ensure_bridge_ra` 中仅在内存/临时配置或运行时 odhcpd 配置中关闭 RA，避免污染跨模式共享的 `/etc/config/dhcp` 持久语义（OpenWrt 上直接 commit 也可接受，但必须由 `x3-mode` 在模式切换时对称恢复）。
- **标签**：**verified**（脚本与配置文件逐行核对 + 与 `m3l-rootfs`/`m3h-rootfs` 基线 diff；M3h 具体现场 NAT66 手工配置未在 rootfs 静态脚本中找到，属于运行时测试痕迹）。

---

### P3-5 `ensure_bridge_ra` 会把 `ra=relay` 等中继模式强改为 `disabled`，且幂等早退只看 `ra` 不看 `dhcpv6`（可留下 `ra=disabled, dhcpv6=server` 不一致状态）
- **位置**：`m4-rootfs/usr/sbin/x3-ipv6:18-24`（尤其 `:19` `network.wan` 判断、`:20` 早退条件、`:21-22` 强制写 `disabled`）。
- **描述**：
  1. **覆盖 `relay` 模式**：脚本第 16–17 行注释给出的理由是“本机 odhcpd 的 RA **与上游竞争**、`ra_flags` 带 `managed-config`”。但 `dhcp.lan.ra=relay`（或 IPv6 relay 模式）本身**不主动编造竞争 RA**，而是转发上游光猫的 RA/DHCPv6；某些 AP/桥接用户或运维习惯会特意配 `ra=relay`。当前代码只放过 `disabled`，`relay`（或其它非 `disabled` 值）一到 S95 开机就会被强改为 `disabled` 并落盘，破坏 relay 桥接拓扑（而且文档只说了默认改 `server`，没写不支持 relay）。另外它修改 `ra`/`dhcpv6` 时不改 `ra_flags`，由于 `ra` 已 disabled 而残留 `ra_flags=managed-config` 等无害配置项，仅配置整洁度问题。
  2. **早退条件只查 `ra` 不查 `dhcpv6`**：`:20` 只要 `dhcp.lan.ra == "disabled"` 就直接返回。若某台机器被用户/脚本设成了 `ra=disabled` 但 `dhcpv6=server`（或 `ra` 被单独设过），`ensure_bridge_ra` 认为“已完成”，永远不把 `dhcpv6` 改成 `disabled`，函数目标（“同时关闭本机 RA 与 DHCPv6”）只完成一半。
  3. **`network.wan` 判路由口径与 `x3-mode` 的 `cur_mode` 不完全一致**：`x3-mode` 的 `cur_mode`（`x3-mode:28-36`）除 `network.wan` 外还把 `network.lan.ipaddr == 192.168.2.1` 视为路由模式；`ensure_bridge_ra` 只看 `network.wan` 是否存在。常规 `do_router` 两者同时满足没问题；但若有人只删了 `network.wan` 而保留 `lan.ipaddr=192.168.2.1`（或仅用 `wwan` 做 WAN 而网段改为 192.168.2.1），两套判据结论相反。优先级低，附在此一并提示。
- **影响**：特定 IPv6 relay 桥接配置被静默破坏（客户端失去上游 RA 转发）；`dhcpv6` 单独残留 `server` 时可能发出 DHCPv6 响应；触发条件需非默认人工配置，故 P3。
- **修复**：
  - 只针对会发竞争 RA 的模式动手（例如只把 `ra` 为 `server`（或未设但 odhcpd 默认可发 RA）的情况置为 `disabled`，保留 `relay` 与 `disabled`；或者明确在帮助/文档中写明“本固件 AP 模式不支持 odhcpd relay 模式，会强制关闭”）；
  - 幂等条件改为同时检查两项：
    ```sh
    [ "$(uci -q get dhcp.lan.ra 2>/dev/null)" = "disabled" ] && \
    [ "$(uci -q get dhcp.lan.dhcpv6 2>/dev/null)" = "disabled" ] && return 0
    ```
  - 路由判断如要与 `x3-mode` 完全一致，可复用/对齐 `cur_mode` 逻辑（同时检查 `network.wan` 与 `network.lan.ipaddr`）。
- **标签**：**verified**（脚本分支逻辑直接可证）。

---

### P3-6 保留旧 overlay 升级（`RootfsB_Data` 不清空）时，`S35odhcpd` 先于 `S95x3-ipv6` 启动，存在开机短暂发出错误本机 RA 的窗口
- **位置**：
  - `m4-rootfs/etc/rc.d/S35odhcpd -> ../init.d/odhcpd`（`m4-rootfs/etc/init.d/odhcpd:4` `START=35`）
  - `m4-rootfs/etc/rc.d/S95x3-ipv6 -> ../init.d/x3-ipv6`（`m4-rootfs/etc/init.d/x3-ipv6:3` `START=95`、`:7` 调用 `bridge-ra`）
  - `m4-rootfs/etc/uci-defaults/15_odhcpd:130-138`（首启若 `dhcp.odhcpd` 不存在时默认 `set dhcp.lan.ra=$V6MODE`（`server`）、`ra_flags=managed-config/other-config`）
  - 刷机脚本 `x3-owrt/tools/x3_flash.py:246`（`write_partition(x, '/dev/mtdblock10', ...)` 只写 mtd10 `RootfsB`；`:418-421` 验证持久 overlay `RootfsB_Data`/mtd `rootfs_data` 独立存在、不被 `flash` 擦除）
- **描述**：
  - 新刷/全新 overlay 的 M4 rootfs 自带 `/etc/config/dhcp` 已经是 `ra=disabled`（`:36`），S35 odhcpd 启动时就不会发本机 RA，**全新刷机无此问题**。
  - 但从 M3l 等旧版本通过 `x3_flash.py flash`（写 mtd10 新 rootfs，**保留原 mtd `rootfs_data` / `RootfsB_Data` jffs2 overlay**）升级时，overlay 里的 `/etc/config/dhcp` 覆盖 `/rom/etc/config/dhcp`——它仍是旧的 **`option ra server`、`option dhcpv6 server`**（这正是 `M3_acceptance.md:580` 明言要靠开机脚本纠正旧 overlay 的场景）。
  - 启动顺序上：`S10boot` 跑 uci-defaults（已执行过的 `15_odhcpd` 不会重跑，也不会把 `ra` 改回 `server`）、`S19wpad`/`S20network` 拉起无线与网络，**`S35odhcpd` 以 `ra=server` 启动 odhcpd 并开始发 RA / 响应 RS**；直到 `S95x3-ipv6`（中间隔着 `S50cron`、`S50uhttpd`、`S80ucitrack`、`S94gpio_switch` 等脚本，视耗时约数秒到十几秒）执行 `bridge-ra` 才把 `ra`/`dhcpv6` 改为 `disabled` 并重启 odhcpd。
  - 在这几到十几秒的窗口里，已经连上 5G WiFi 的客户端或刚好重连/重发 RS 的客户端一旦收到 X3 发的 RA（带 ULA 前缀与 `managed-config` 标志、默认路由指向 X3 的 link-local），**即便 S95 已经把 RA 停了，客户端学到的错误默认路由也不会立刻消失**——按脚本注释自己的说明（`usr/sbin/x3-ipv6:10-11`），要等 RA 生命周期到期（≤30 分钟）或客户端重连 Wi-Fi 才会恢复，而 M4 这次修复想解决的正是客户端默认路由指向 X3 导致 IPv6 断/抖动的问题。
- **影响**：仅影响“保留旧 overlay 且 overlay `/etc/config/dhcp` 仍是 `ra=server`”的升级开机路径；窗口较短但客户端一旦中招可能体验最长约 30 分钟 IPv6 异常（实际是否选 X3 为默认路由取决于客户端 RA 选择策略与上游 RA 到达时序，部分为运行时推测）。另外注意：`odhcpd` 若因故未重启成功（见 P4-6 的 uci/返回码处理），`ra` 已 commit 为 `disabled` 后 `ensure_bridge_ra` 后续早退也不会再触发 restart（不过 odhcpd 已重启过一次/读 delta 配置，风险低）。
- **修复**：
  - 在 odhcpd 启动前完成 RA 关闭：把 `bridge-ra` 提前到 S35 之前的启动脚本（例如新建 `START=25` 的小 init 脚本或把 `bridge-ra` 放进一个 `S10`–`S30` 间的 early init `start()`，而非依赖 S95），保证 odhcpd 首次拉起时读到的配置已经是 `ra=disabled`；
  - 或者更稳妥地在 `odhcpd` 启动前用 init 脚本（`odhcpd` 包不管的自有 early script）检查“无 `network.wan` 且非 router 模式”时先执行 `ensure_bridge_ra`；
  - 文档中注明“保留配置升级后第一次开机可能需客户端重连 Wi-Fi 以清理窗口期 RA”。
- **标签**：**verified（启动顺序、rc.d 链接、flash 脚本分区写入与 overlay 保留事实）**；**speculation（窗口具体秒数与客户端是否在该窗口选中 X3 默认路由）**。

---

### P4（低危/边界/风格/文档合并条目）

#### P4-1 `single=1` 守卫对 IPv6 流打印坍缩日志时 IP 恒为 `0.0.0.0->0.0.0.0`
- **位置**：`x3-offloadd.c:775-778`：`char sip[32], dip[32]; ip_str(f->sip, sip); ip_str(f->dip, dip);`（其它日志点均已改用 `flow_ips` 与 `sip[48], dip[48]`，唯独这里漏改）。IPv6 流 `f->sip` 为 0，`ip_str` 强制按 `AF_INET` 格式化输出 `"0.0.0.0"`。
- **影响**：仅 `single=1` 坍缩回退时日志里的五元组 IP 错误，误导排障（速率与规则删除本身正确执行）。
- **修复**：改为 `char sip[48], dip[48]; flow_ips(f, sip, dip);`（与 `install_rule` 一致）。
- **标签**：**verified**（harness 实测输出 `collapse: 0.0.0.0->0.0.0.0 rate dropped to 50 Mbps (peak 400)`）。

#### P4-2 日志中 IPv6 地址与端口之间用 `:` 直接拼接且无方括号，可读性有歧义
- **位置**：`x3-offloadd.c:478-480`（`add` 日志 `"%s:%s -> %s:%s"`）、`:499`、`:514`（`del` 日志）。
- **描述**：IPv6 输出形如 `2001:db8::1:8080`（无法一眼区分地址末尾的 `:1` 还是端口的 `:8080`；压缩后末尾若是十六进制还像合法 IPv6 段）。
- **修复**：日志格式按 `f->af == 6 ? "%s" : "%s"` 加方括号（`[%s]:%s`），或统一用 `[src]->[dst]` 形式。
- **标签**：**verified**。

#### P4-3 `ipv6_l4_offset` 循环次数 off-by-one：写 `i < 4` 实际只支持最多 3 个扩展头，4 个扩展头链路解析失败（安全回退 CPU）
- **位置**：`x3-offloadd.c:527-545`（`for (int i = 0; i < 4; i++)`）。
- **描述**：每次循环先处理一个扩展头推进 `off` 和 `nh`，**下一轮循环顶部**才判断 `nh == 6 || nh == 17` 返回 `off`。因此第 4 个扩展头在 `i=3` 被跳过后循环即结束（`i` 变 4 退出），没机会检查第 4 个头后面的 `nh` 是否为 TCP/UDP，最后 `:545 return 0` 返回失败。注释/直觉以为 4 个，实测只覆盖 3 个。
- **影响**：IPv6 报文携带 4 个常见扩展头（例如 HBH + 多段 Destination Options/Routing 组合 + 等）时不被卸载、走 CPU；属**保守安全失败**，无内存风险。
- **修复**：若意图支持 4 个扩展头，改为在跳过每个扩展头后或循环条件允许时多检查一次终止协议（例如 `for (int i = 0; i < 8; i++)` 循环内先查 `if (nh == 6 || nh == 17) { ... return off; }` 再跳过扩展头——当前代码已经是先查 L4 再跳头，只要把上限放大到 `i < 5` 或改成按字节预算 while 循环即可支持 4 个，同时保持 `off <= l3+40+128` 预算限制）。建议保持小预算并修正注释说明“最多 3 个扩展头”。
- **标签**：**verified**（harness 实测 ext 链长度 1/2/3 → `learned=1`，长度 4/5 → `learned=0`）。

#### P4-4 流键不含 `dmac` 且命中后不刷新 `f->dmac`，但 `f->dmac` 又用于 `dst_mac` 规则匹配和 STA 归属判断
- **位置**：`x3-offloadd.c:146-154`（`flow_key_eq` 不含 `dmac`）、`:604-608`（`flow_find` 命中后只按新包查到的 `ap` 比较/更新 `f->ap`，不更新 `f->dmac`）、`:447`（`dst_mac` 用 `f->dmac`）、`:668,675` 与 `:849`（`sta_index_by_mac(f->dmac)` / `sta_ap(f->dmac)`）。
- **描述**：如果出现“五元组+源 MAC 相同、但目的 MAC 不同”的两帧（例如 STA 改了随机 MAC 后上游 ARP/邻居表短暂混用、或同五元组发往不同 L2 目的 MAC），第二帧通过 `sta_ap(b)` 查到的是**新 `dmac` 所属 AP**，而 `flow_find` 命中了旧 `f`（其 `f->dmac` 仍是旧 STA 的 MAC）：
  - `:604` 发现 `f->ap`（旧 AP）与新包 `ap`（新 AP）不同 → 删规则并把 `f->ap` 改成新 AP；
  - 之后重装的规则却是 `dst_mac = f->dmac`（**旧 STA 的 MAC**）但 `redirect dev f->ap`（**新 STA 的 AP**）；
  - 同时 `tick:849` 又按旧 `f->dmac` 查 `sta_ap(f->dmac)` 得到旧 AP，`strcmp(ap, f->ap)` 不同再次触发 `"roamed"` 改回旧 AP → **在 10s 周期 tick 与流量到达之间反复改 `f->ap`/删装规则抖动**。
- **影响**：触发条件罕见（要求同 5 元组同 `smac` 但目的 MAC 改变），后果为特定流规则抖动或指向不匹配 AP（规则 `dst_mac` 限制住后一般匹配不到流量，主要浪费 pref/tc 操作）。
- **修复**：把 `dmac` 纳入 `flow_hash` 和 `flow_key_eq`（6 字节成本极小，与 `smac` 对称），或者在 `flow_find` 命中分支若 `memcmp(f->dmac, b, 6)` 不同则视为不同流/更新 `f->dmac` 并删除旧规则。推荐直接把 `dmac` 加入键。
- **标签**：**verified**（代码字段读写路径推演确定；触发场景概率低）。

#### P4-5 UDP 安装条件 `(f->proto == 17 || active)` 可给非活跃的陈旧 UDP 流装上规则；`install_rule` pref 不足直接返回时不设 `next_try` 退避
- **位置**：`x3-offloadd.c:665-667`（`bulk_udp` 统计 `active || installed`）、`:686-690`（`int n = ... nu; ... if (n >= need && (f->proto == 17 || active) ...)`）、`:876`（达 bulk 的流 GC 为 `FLOW_GC=300` 秒）、`:422-433`（`alloc_pref` 失败且找不到 quiet ≥10s 的 victim 时 `return -1`，未设 `f->next_try`）。
- **描述**：
  - 对 UDP 流 `f` 自身，安装条件把 `active` 短路掉了（只看 `n = nu >= MIN_UDP=1`），而 `f` 自己是否活跃并未要求：只要 `nu` 由**另一条**活跃或已安装（可能也已不活跃）的 UDP 流 `g` 贡献 ≥1，`f` 即使最近 20 秒一个包都没有（`last` 在 20–300s 前）也会被装上 60s TTL 的规则。
  - `install_rule` 在 48 个 pref 全被占用且没有 quiet ≥10s 可驱逐流时返回 `-1` 且**不修改 `f->next_try`**（调用处只判断了函数返回前的条件，未在外部补退避），导致满足门控的未安装流在每次 `offload_pass`（每 200ms 一次）都调一次 `install_rule` 做空转查找 victim（不 fork `tc`，仅 CPU 扫 2048 槽，开销小但完全无效重试）。
- **影响**：少量浪费 PPE/pref 占位与日志，TTL 60s 自清；不影响正确性，属策略毛边。
- **修复**：UDP 安装条件改为要求候选流自身也满足 `active`（或 `f->last` 较新，如 `(t - f->last) <= ACTIVE_WINDOW`），`nu` 的统计口径与候选资格一致；`install_rule` 因 pref 不足返回失败时也设置 `f->next_try = t + 5`（或 10）避免每 200ms 空扫。
- **标签**：**verified**（代码条件直接可证）。

#### P4-6 `ensure_bridge_ra` / `x3-ipv6` 的错误处理、返回码、原子性与模式文件边界
- **位置**：`m4-rootfs/usr/sbin/x3-ipv6:21-24,38-49,52`；`m4-rootfs/etc/init.d/x3-ipv6:7-9`。
- **子项与影响**：
  1. **先改 RA 再 `apply`，失败时提示误导**（`:42-47`）：`on|prefer4` 先调 `ensure_bridge_ra`（已可能 commit `ra/dhcpv6=disabled` 并重启 odhcpd），再 `apply "$1"`；若 `nft` 失败，`apply` 返回 1，脚本打印 `"应用失败（nft 不可用？模式未改…）"` 并 `exit 1`——**模式文件确实没改，但 DHCP/RA 与 odhcpd 运行状态已经改了**，提示未说明这一点。
  2. **`ensure_bridge_ra` 返回值受 odhcpd 是否存在影响**（`:24`）：函数最后一句是 `[ -x /etc/init.d/odhcpd ] && /etc/init.d/odhcpd restart ...`。若 odhcpd 未安装或不可执行，`[` 返回 1 → 整个函数返回 1 → `bridge-ra` 子命令（`:38-40`）虽然已成功关闭并 commit `ra=disabled`，却以 **exit 1** 退出（调用方 `init` 忽略了返回码所以开机无碍，但单独调用 `/usr/sbin/x3-ipv6 bridge-ra` 会误报失败）。
  3. **`uci set` / `uci commit` 失败被 `-q` 静默吞掉且不检查返回码**（`:21-23`）：若 `/etc/config/dhcp` 损坏或 overlay 写满导致 `commit` 失败，`uci set` 的 delta 在 `/tmp/.uci` 中仍能被 `uci get` 读到，使后续调用误以为配置已提交；运行时 odhcpd 重启读到 delta 也能工作，但重启后 delta 丢失、重新走一遍流程。失败时也不应照常重启 odhcpd（应检查 set/commit 成功后再 restart，失败打印告警）。
  4. **模式文件非原子写入 & 空文件被当成 `status` 命令**：
     - `:44` `echo "$1" > $MODE_FILE` 直接覆盖写，异常断电可能留下 0 字节文件；
     - `init.d/x3-ipv6:8` `M=$(cat /etc/x3-ipv6.mode 2>/dev/null || echo on)`：若文件存在但为空，`cat` 成功返回 0，`|| echo on` **不执行**，`M=""`；`:9` 调 `x3-ipv6 ""` 命中脚本 `:51` 的 `status|""` 分支 → **只打印状态而不 apply nft 表也不报错**（`status` 里的 `M=$(cat ...)` 同样得到空字符串，`echo "mode=$M rules=$N"` 输出 `mode= rules=0`）。即 mode 文件意外为空时，若原模式是 `prefer4`，开机会静默变成不拦截（相当于 `on`）。
  5. **`apply()` 多条 `nft` 命令非原子**（`:27-35`）：若建表/建链成功而后面某条 drop 规则失败，留下部分规则表，而 `status`（`:53` `grep -c 'drop'`）按 drop 行数计数，运维可能看到 `rules=2/3` 的非预期半套表。建议用 `nft -f - <<EOF ... EOF` 单批原子提交（或先在一个临时表名构建再 swap）。
  6. **`uci commit dhcp` 会重写 `/etc/config/dhcp` 并丢失 `#` 注释**（包括本仓库刚加的 `:34-35` 中文注释）：这是 OpenWrt UCI 的标准行为，**可以接受**；而且一旦 `ra/dhcpv6` 已为 `disabled` 进入幂等早退，之后每次开机不会再 commit，不会反复重写闪存。
- **修复**：检查 `uci set`/`uci commit` 返回值，全部成功后执行 odhcpd restart（若存在且可执行），函数末尾显式 `return 0`；`apply` 成功后再或独立地处理 RA（至少在失败提示中说明 RA 处理结果）；mode 文件用 `printf '%s\n' "$1" > "$MODE_FILE.tmp" && mv "$MODE_FILE.tmp" "$MODE_FILE"` 原子替换；读模式时校验值：`case "$M" in on|prefer4) ;; *) M=on;; esac`。
- **标签**：**verified**（脚本控制流与 shell 退出码语义确定）。

#### P4-7 `run_tc` / `run_cmd_capture` / fd 与 qdisc 生命周期健壮性小项
- **位置**：`x3-offloadd.c:210-241`（`run_tc`）、`:246-274`（`run_cmd_capture`）、`:332,728`（`popen` 命令拼接 `ap_list[i]`）、`:1000-1013`（`setup()` 后 socket/bind 失败直接 return）、`:937-947`（`cleanup()` 无条件 `qdisc del clsact`）。
- **子项与证据**：
  1. **stderr 只 `read` 一次就 `close`（`:233-235`）**：已在本机用原样 `run_tc` 实测：
     - 假 `tc` 输出 5KB stderr 再 `exit 2`：单次 `read` 只拿到先到的 23 字节就返回，父进程立即 `close(pfd[0])` 导致子进程后续写 stderr 收到 **SIGPIPE** 被信号杀死 → `run_tc` 返回 **`rc=1`**（真实退出码本为 2，子进程被信号杀死时走 `:240` 的 `1`），且 `err` 只剩 **23 字节残缺片段**（丢失后面的错误原因）。输出 5MB stderr 时同样只留 255B 且 `rc` 在 1/2 间不稳定。
     - 影响：`install_rule` 的 `add failed rc=%d: %.160s` 错误日志可能被截断得只剩一小段或错误码变成无意义的 1；`delete_rule` 的 `strstr(err, "No such file")` 理论上也依赖这段 stderr 没被截丢（ENOENT 消息本身只有 38 字符、通常一次写完，实测未出问题，见“已核查正常”节）。不会死锁：因为父进程 `close` 了读端，子进程写满管道也不会阻塞而会拿 EPIPE/SIGPIPE 退出。
  2. **`/dev/null` fd 未设 `O_CLOEXEC` 且子进程 `dup2` 后未关多余 fd / 管道未用 `O_CLOEXEC`**（`:220,224-227`）：子进程 `open("/dev/null", O_RDWR)` 得到的 `dn`（`:224`）在 `dup2(dn, 0); dup2(dn, 1);` 后没有 `close(dn)`，若 `dn > 2`，exec 后子进程会多继承一个指向 `/dev/null` 的 fd 直到进程退出；`pipe(pfd)` 也未用 `pipe2(..., O_CLOEXEC)`（子进程虽然 close 了 `pfd[0]`/`pfd[1]` 两个原 fd，但如果将来子进程在 `dup2` 和 `close` 之间 `exec` 或在其它 fork 路径复用未加 `CLOEXEC` 的 fd，容易泄漏）。给 `pipe2(pfd, O_CLOEXEC)` 并在 `dup2` 后加 `if (dn > 2) close(dn);` 即可干净解决。另外父进程在 `run_tc(..., NULL, 0)` 的 drain 分支（`:234`）依赖管道写端全部关闭才 EOF：若子进程派生不关闭 fd 2 的常驻孙进程会拖住 `run_tc`（`tc` 不派生孙进程，实际无碍）。
  3. **子进程执行无超时、信号期间不可中断**（`:233`、`:238`、`:250-273`）：`run_tc` 的 `while (waitpid(...) < 0 && errno == EINTR)` 在收到 SIGTERM 时无视 `stopping` 继续死等 `tc`；若 `tc` 因 RTNL 锁长期被占或文件系统卡死而不退出，守护永远卡死，只能靠 procd SIGKILL。`run_cmd_capture` 的 `popen`/`fread`/`pclose` 同理无超时（`iw` 卡死会阻塞主循环）。可用 `alarm`/单调时钟超时 + `kill(pid, SIGKILL)` 兜底。
  4. **`popen` 拼接接口名（`:332,728`）**：`snprintf(cmd, ..., IW_PATH " dev %s station dump 2>/dev/null", ap_list[i])` 把从 `iw dev` 解析出的接口名放进 `/bin/sh -c`。`ap_list[i]` 限长 15 字节且不含空白，正常为 `phy1-ap0`/`phy0-ap0`；理论上 Linux 接口名可含 shell 元字符（如 `;`、`$`），但创建 AP 类型无线接口本身需要 root/CAP_NET_ADMIN 且在对应物理 phy 上操作，**不可被普通无特权用户用来提权**（不构成现实提权漏洞）。纵深防御建议解析接口名时白名单字符 `[A-Za-z0-9_.-]`，或像 `run_tc` 一样用 `fork`+`execv(IW_PATH, ...)` 不经 shell。`buf`/`cmd[320]` 长度足够无截断溢出。
  5. **守护未忽略 `SIGPIPE`**：日志 `write(2, ...)`（`:121`）若 procd 日志读取端异常关闭，默认 `SIGPIPE` 会终止守护（procd 会 5s 后 respawn，能自愈但会重启一次）。建议启动时 `signal(SIGPIPE, SIG_IGN);`。
  6. **`main` 在 `setup()` 之后 socket/bind 失败直接退出不调 `cleanup()`**（`:1000-1005,1011-1014`）：会在 eth0 留下 `clsact`（当时还没装任何守护规则，下次 `start` 的 `qdisc add clsact` 失败 EEXIST 也无害）。
  7. **`cleanup()` / `stop_service` 无条件 `tc qdisc del dev eth0 clsact`（`:945-946`，`init.d:48`）**：若用户自行在 eth0 上配置了其它基于 clsact 的 qdisc/filter（如自定义 QoS/SQM），守护退出会把别人的也一起删掉。已核查 **M4 默认 rootfs 没有任何其它脚本在 eth0 建 tc qdisc/clsact**（其它硬件 offload 走 `nft flowtable`，不占 clsact），所以默认固件无实际影响；建议 `setup` 记录 `clsact` 是否由自己新增，只删除自己拥有的规则或仅在自己新建 qdisc 时才删 `clsact`。
- **标签**：第 1 项（截断与 `rc` 变化）为 **verified**（原样 `run_tc` 主机实测）；其余 fd/超时/信号/qdisc 项为代码审查 **verified（逻辑确定）**，实际被外部卡死/外部 qdisc 影响概率低。

#### P4-8 容量与共享 pref 段说明：`MAX_STA=64` 为全机所有 AP 共享上限；`200..247` pref 段完全视为本守护独占
- **位置**：`x3-offloadd.c:56`（`MAX_STA 64`）、`:351`（`if (nnew >= MAX_STA) { cur_new = -1; break; }`）、`:896-904`（`sweep_prefs`）、`:821-826`（`reconcile` 删 stray）、`:455-457`（安装失败重试前先 `filter del pref`）。
- **描述**：
  - `MAX_STA 64` 是所有 AP 累加的 STA 数上限（`newsta` 跨所有 `ap_list` 累积到 64 后，后续 AP 或超出部分的新 `Station` 行不再加入 `sta` 表，见 `:351` 每次 AP 循环在首个 Station 行都会 `break`）。超过 64 个并发 STA 的高密场景下，排在后面的 STA **完全不学习、不卸载**（安全回退 CPU），且 `sta_ap`/`sta_index_by_mac` 返回找不到。家庭 AP 一般 <64，校园/高密度场景需注意。
  - pref `200..247`（48 个）被视为守护私有领地：启动 `sweep_prefs`、退出 `sweep_prefs`、`reconcile` 发现未登记 pref 以及 `install_rule` 失败重试前，都会按 `pref` 删除过滤规则，不区分是否是本守护建的 flower 规则（协议也不限）。文档和日志已声明使用 200–247，故**若该范围约定为保留段则可接受**；只需提醒管理员不要在该范围手工放别的 `tc` 规则。
  - `install_rule` 驱逐策略只驱逐 `last` 最老且安静 ≥10s（`t - last >= 10`）的已装规则（`:431`），超过 48 条持续活跃 bulk 流时最多 48 条上硬件（M3l 已按 48 上限测试），属预期容量限制；未上硬件流正常 CPU 转发。
- **修复**：如需支持更多 STA 可将 `MAX_STA` 调至与内存预算匹配（每个 `struct sta` 约 40B，调到 256 仅多 ~8KB BSS）；在文档中明确 pref 200–247 为保留段勿混用。
- **标签**：**verified**。

#### P4-9 C 代码轻微死代码/可维护性/配置解析小毛边
- **位置与说明**（均不影响当前正确性与内存安全）：
  - `x3-offloadd.c:563` `if (n < 34) return 0;` 是死代码（`:550` 已 `if (n < 42) return 0`）；`:582-583` 连续 `if (!l4) return 0;` 与 `if (!l4 || n < l4 + 4) return 0;` 重复判断 `!l4`。清理即可。
  - `x3-offloadd.c:616-638` 新槽位没有 `memset(f, 0, sizeof(*f))` 而是逐字段手工初始化：**本次已逐一对照 `struct flow` 全部 27 个字段，确认当前一个不漏**（`used/installed/dead/delfail`、`smac/dmac/proto/af/sip/dip/s6/d6/sport/dport/ap/bytes/pkts/first/last/pref/exp/tries/next_try/rate_peak/no_offload_until/chain` 全部显式赋值，IPv4 流的 `s6/d6` 也从已清零的 `k` 拷贝为全 0），因此**当前没有脏字段复用 bug**；只是未来给 `struct flow` 加字段时容易漏初始化，建议改成 `memset(f, 0, sizeof(*f));` 再赋值（或 `struct flow tmp = k;` 整体赋值后补计数/标志），更不易腐化。
  - `x3-offloadd.c:311-314,321-323` `cur[16]` 只初始化到字符串 NUL 为止，`memcpy(ap_list[n_aps], cur, sizeof(...))` 会把 `cur` 尾部未初始化栈字节一并拷进 `ap_list`（之后全部按 NUL 终止字符串使用，不影响功能与 `strcmp`/`snprintf`，但 Valgrind/MSan 会报未初始化字节拷贝）。可在解析前 `memset(cur, 0, sizeof(cur))`。
  - `x3-offloadd.c:978` 配置行右端空白裁剪未含 `'\n'`（只去了空格/制表/`\r`）：因所有值都用 `atoi(v)` 解析，结尾 `\n` 不影响数字解析，无实际 bug；顺手把 `'\n'` 加进判断更整洁。`:981-982` `single=-1`/`diag=-1` 因 `iv` 非零也会被判为开启（配置为整数语义建议要求 `iv == 1` 或 `iv > 0`）。`atoi` 输入超长数字溢出时只可能把 `min_tcp` 变成大数（抬高门控）或被 `:998` 的 `<1` 兜底回 1，无安全风险。命令行 `strtol` 在 32 位目标 `long` 与 `int` 同宽且限制 `v >= 1`（`:992-995`），不会截断溢出。
  - `x3-offloadd.c:359` `refresh_sta` 跨 AP 结转 `rx_bytes`/`rx_ts` 时只比 `mac` 不比 `ap`（注释 `:356` 写“(same AP)”）：STA 漫游跨 AP 时延续计数器本身无害（甚至有利于速率连续性），仅注释与代码不完全对应；配合 P2-4 修复后此项无碍。
- **标签**：**verified**（逐字段核对与代码阅读）。

#### P4-10 注释/帮助文本过时（M4 已支持 IPv6 硬件卸载，脚本头注释仍写“IPv6 不能硬件转发”）
- **位置**：
  - `m4-rootfs/usr/sbin/x3-ipv6:7-8`：注释仍写 `"EN7523 的 FoE 条目 64B 装不下 IPv6 5T（~80B），IPv6 不能硬件转发、只能走 CPU（实测 IPv6 8 流 ~280Mbps、单流 ~130Mbps...）"` ——这与 M4 内核紧凑 64B `IPv6_5T` 布局修复和本守护 IPv6 硬件卸载已实测 ~1010 Mbps 的事实直接矛盾（`prefer4` 的动机描述现在也不准确，易误导用户以为开 `prefer4` 是为了避免 IPv6 硬件坍缩）。
  - `m4-rootfs/usr/sbin/x3-ipv6:9-10,13`：注释只说 X3 自身已发出的本地 RA 不受 nft 表影响，未提示新增的 `ensure_bridge_ra` 会**主动关闭本机后续 RA/DHCPv6**；帮助用法（`:56`）已含 `bridge-ra`（好），但顶部逐条命令说明未列 `bridge-ra`。
  - `x3-offloadd.c:1-3` 文件头注释仍写 `（C 版，M3l）`、`识别 IPv4 TCP/UDP 下行流`；`:9` 未提 IPv6；`m4-rootfs/etc/init.d/x3-offloadd:2,7` 注释仍写 `automatic IPv4 TCP/UDP 5T flow offload` / `learns IPv4`；`etc/x3-offloadd.conf` 本轮已更新为双栈说明（`etc/x3-offloadd.conf:4-8` 清楚写明 IPv4/IPv6 与 TCP/UDP 门控，是准确的）。
- **影响**：纯文档误导，可能导致用户误判 `prefer4` 的意义或误判守护卸载范围。
- **修复**：同步更新上述注释与脚本头部说明（`prefer4` 的当前定位是“IPv4 优先 / 某些场景下减少客户端 IPv6 使用”，并注明 M4 IPv6 HW offload 已可用、AP 模式默认关闭 X3 自身 odhcpd RA/DHCPv6）。
- **标签**：**verified**。

---

## 3. “已核查正常 / Checked clean”清单（明确排查过且未发现问题的点）

以下各项均经过源码、内核源码/二进制或测试验证，**确认干净或符合设计**（含易误判点的排除依据）：

1. **IPv6 解析的内存安全性与所有指针/偏移边界（零越界读写）**
   - `handle_frame:550` 先保证 `n >= 42`，在 IPv6 分支调用 `ipv6_l4_offset(b, n, 14, &proto)`；该函数 `:524` 要求 `n >= l3 + 40 = 54` 才继续。只有它返回非 0 `l4` 后，`handle_frame` 才读取 `plen`（`b[18..19]`）、`s6`（`b[22..37]`）、`d6`（`b[38..53]`）——**这些字节全部严格小于 54 ≤ n**，完全在界内。
   - 读扩展头前均先查 `n < off + 2`（`:530`）后才读 `b[off+1]`，Fragment 头先查 `n < off + 8`（`:536`）后才读 `b[off+2..3]` 和 `b[off]`；扩展头步长 `step = (b[off+1]+1)*8`（最大 2048，不会 `int` 溢出），每次跳完立刻检查 `off <= l3+40+128`（≤182）和 `off <= n`（`:543`），因此下一轮访问安全，无死循环（固定 4 次循环上限）。
   - L4 端口读取前 `l4` 被限制为非 0 且 `l4 <= 182`，并检查 `n >= l4 + 4`（`:571,583`）后才读 `b[l4..l4+3]`。未发现 `b[off+1]` 在 `off` 接近 `n` 时越界。
   - 实收长度 `n` 由 `main:1046` 的 `recv(fd, buf, sizeof(buf)=2048, MSG_DONTWAIT)` 给出，不带 `MSG_TRUNC`，故 `n` 最大 2048，传 `(int)n` 与 `l4+4` 算术绝无溢出。
   - **ASan+UBSan 90 万帧（含大量 0–63B 截断帧、随机扩展头、分片头、超长偏移字段）零内存错误、零 UB**，哈希链与计数不变量全过。

2. **扩展头类型跳过公式的正确性与未支持协议的回退**
   - Hop-by-Hop（0）、Routing（43）、Destination Options（60）长度均为 `(Hdr Ext Len + 1) * 8`（`:532`），与 RFC 8200 及本内核 `flow_dissector.c:1568`（`(opthdr[1] + 1) << 3`）完全一致。内核 `flow_dissector.c:1555-1567` 对 Routing 头同样按 `(opthdr[1]+1)*8` 直接跳过，守护与之行为一致（对普通 routing 头一致；复杂 SRH `segments_left` 场景内核也不在此处特殊处理）。
   - ESP（50）、AH（51）、Mobility、No-Next-Header（59）、ICMPv6（58）以及其它未列出的 `nh` 都落入 `else return 0` → **不学习、不装规则，安全走 CPU 转发**。不卸载 ICMPv6（邻居发现 RA/NS/NA/RS）是正确的，避免硬件劫持 ND；AH 因守护跳过它而不卸载，虽比内核 flower 保守但完全安全。
   - VLAN 标签帧（EtherType `0x8100`/`0x88a8`）在 `:562/579/594` 不匹配 `0x0800`/`0x86dd` 直接返回 0，走 CPU；这与本守护 flower 规则 `protocol ip`/`protocol ipv6`（非 vlan 协议）的匹配范围一致，不会出现“守护学了但规则不匹配”的新偏差。
   - 非 STA 目的 MAC 的帧在 `handle_frame:551-552` 通过 `sta_ap(b)` 直接丢弃，多播/广播目的 MAC 不会误匹配普通 STA。

3. **流键哈希、相等性、`af` 使用与槽位复用**
   - `flow_hash`（`:125-144`）与 `flow_key_eq`（`:146-154`）哈希/比较字段集合**完全一致**：`smac(6)`、`af`、`af==6` 时的 `s6(16)`+`d6(16)`（否则 `sip`+`dip`）、`sport`、`dport`、`proto`。`flow_find` 栈上键 `k` 在 `:555` 做了 `memset(&k, 0, sizeof(k))`，未使用字段全 0，无栈脏数据进哈希。`flow_hash` 返回 `uint32_t` 按 `HBUCKETS-1`（8192-1，2 的幂）取桶正确。
   - `af` 参与哈希与相等性判断：IPv4 与 IPv6 即使地址数值相似（含 **IPv4-mapped IPv6 `::ffff:a.b.c.d`**）也绝不会混为同一条流（`af` 不等直接返回 false）；规则生成对 `af==6` 用 `flow_ips` 走 `s6/d6` + `AF_INET6`，对 `af==4` 走 `sip/dip` + `AF_INET`，不会错拿字段。
   - `f->proto` 在 IPv4 和 IPv6 下**都是传输层协议号 6 或 17**：IPv6 的 `proto_out` 由 `ipv6_l4_offset` 在跳过扩展头后赋值为最终的 `nh`（6 或 17），不是固定头第 6 字节的下一头编号（例如带 HBH 时固定头 `nh=0` 也不会污染 `f->proto`）。因此 `offload_pass` 里 `f->proto == 17 ? udp : tcp`、`ip_proto tcp|udp`、门控和 `rate_check` 中的 TCP 判断在两族下语义一致，未发现 `af` 误用。
   - `flow_alloc`（`:167-173`）只在 `flow_count < MAX_FLOWS`（`:611`）时分配并做双重上限保护；`flow_link`/`flow_unlink`/`flow_release`（`:175-199`）按槽位索引维护链表，哈希冲突时链表查找/摘除安全；`flow_release` 先摘链再 `memset` 归零并恢复 `pref=-1, chain=-1`、递减 `flow_count`，`flow_count` 恒等于 `used` 槽数（90 万帧 fuzz 校验成立）。
   - 所有 `flow_release` 调用点都不会释放仍 `installed` 的流：GC 分支在 `else if`（非 installed）里（`:876`），STA 掉线分支在 `installed` 且 `delete_rule` 未成功时 `continue` 跳过释放（`:851-855`）。因此**不会出现规则还在内核但流槽被回收、pref 泄漏或野指针**。

4. **IPv6 tc-flower 规则参数、缓冲区大小、`execv` 无 shell 注入**
   - `install_rule`（`:444-453`）的 `args[]` 共 **33** 个字符串参数，构造出的完整命令经测试抓取为：
     `filter add dev eth0 ingress protocol ipv6 pref <200..247> flower indev eth0 skip_sw src_mac <smac> dst_mac <dmac> ip_proto tcp|udp src_ip <IPv6文本> dst_ip <IPv6文本> src_port <0..65535> dst_port <0..65535> action mirred egress redirect dev <ap>`。
   - 参数语法对 iproute2 6.1 flower 正确：`protocol ipv6` 在 `flower` 之前作为 `tc filter` 顶层选项传入；`src_ip`/`dst_ip` 是 IPv6 字面量（不含 `/` 前缀，flower 默认全 1 掩码精确匹配，满足 PPE `airoha_ppe.c:4225-4232` 对 IPv6 地址掩码全 `0xff` 的要求）；`ip_proto` 传 `tcp`/`udp` 名字与 family 无关；`skip_sw` 让规则只下发硬件卸载。
   - 与真机证据一致：`raw/m4_breakthrough.txt` §4 记录 M4 守护自动下发的 IPv6 规则 `protocol ipv6 in_hw=1`，PPE `ppe/entries` 出现对应桶位的 `BND IPv6 5T` 条目，公网 IPv6 8 流 HW ~992 Mbps（稳态 ~1010）——证明规则构造在本机驱动与 `tc` 上端到端可用。
   - 缓冲区尺寸核对：`sip/dip[48]`（`INET6_ADDRSTRLEN` 为 46，足够），`smac/dmac[20]`（MAC 文本 17+NUL=18，`sprintf` 安全），`sport/dport[8]`（`uint16_t` 最大 65535 五位+NUL=6，安全），`prefs[8]`（200–247，安全），`f->ap[IFNAMSIZ=16]`（`snprintf` 写入 ≤15 字符+NUL）。
   - `run_tc` 用 `fork` + `execv(TC_PATH, argv)`（绝对路径 `/usr/sbin/tc`），**不经过 shell**；`src_mac/dst_mac/src_ip/dst_ip/port/ap` 参数即使含特殊字符也只会被当成独立 argv 元素，无命令注入。`f->ap` 来源于 `iw` 枚举的 AP 接口名（≤15 字符），安全。
   - `argv` 容量检查：`run_tc` 的 `char *argv[48]` 限制 `n < 47` 从参数列表拷贝，最多写入 `argv[0..46]` 后 `argv[47]=NULL`（`n` 最大 47 时写 `argv[47]` 是数组最后一个合法元素），无 `argv` 越界。`setup()` 中 `insmod` 也使用绝对路径 `/sbin/insmod` 加固定模块名并直接 `execv`。

5. **`tc` 的 pref 唯一性、删除匹配与 `reconcile` 行为（与内核 6.18 源码核对）**
   - **pref 跨协议不会重复占用**：内核 `cls_api.c:2036-2052` 的 `tcf_chain_tp_find` 遍历 chain 的 `tcf_proto` 列表时遇到 `tp->prio == prio` 就停，若 `tp->protocol != protocol && protocol` 非零则返回 `-EINVAL`（`"Protocol mismatch for filter with specified priority"`）。即**同一 chain 中 `priority(pref)` 全局唯一、不能同时存在 pref 200 的 `protocol ip` 和 pref 200 的 `protocol ipv6`**。所以守护用一维 `pref_owner[48]` 按整数 pref 记账是**正确**的，不会出现 v4/v6 抢同一个整数 pref 而互相误判。
   - **按 pref 删除不限定 protocol 能删到守护的规则**：`tc_del_tfilter`（`cls_api.c:2518` 取 `protocol = TC_H_MIN(t->tcm_info)`）在未指定 `protocol` 时 `protocol = 0`，传入 `tcf_chain_tp_find` 后 `:2046` 条件 `tp->protocol != protocol && protocol` 中 `protocol` 为 0 → **匹配任意 protocol**。因此 `delete_rule`（`x3-offloadd.c:490`）、`sweep_prefs`（`:901`）、`reconcile`（`:824`）执行 `tc filter del dev eth0 ingress pref N` 能同时正确删除 IPv4 或 IPv6 的该 pref 规则；且 daemon 每次 `tc filter add` 不带 `handle`（内核自动分配 handle），同一 pref 下只有一个 flower filter，按 `pref` 删除正好删除这一个 filter，无误删同 pref 其它条目的可能。删除路径的链（chain 0）、qdisc（clsact ingress）、`dev eth0` 与安装完全一致。
   - **`pref_owner` 下标越界**：只在 `f->installed == true` 时通过 `pref_owner[f->pref - PREF_FIRST]` 访问（`delete_rule:487` 先判 `if (!f->installed) return`）；`f->pref` 只在 `install_rule` 成功时由 `alloc_pref()` 的 `200..247` 赋值，失败或删除后恒为 `-1` 且 `installed=false`。`alloc_pref` 返回区间严格在 `PREF_FIRST..PREF_LAST`。`pref_owner` 与 `f->pref` 在成功/失败/驱逐/对账各分支下保持同步（`delfail` 失败时保留 `pref_owner` 与 `installed` 并在 `exp=t+2` 后重试，不会提前释放 pref 造成新流抢正在删的旧 pref）。
   - **`reconcile` 解析与幂等**：实测用形如 `filter protocol ip pref 200 flower chain 0` / `filter protocol ipv6 pref 205 flower chain 0` 的 `tc filter show` 输出跑原代码 `reconcile()`：
     - 未登记（`pref_owner<0`）的 pref 205、230 被正确 `filter del` 删除并记 `reconcile: removed stray pref=...`；已登记且存在的 pref 200 未被误删；范围外的 300 未动；
     - 模拟已登记 pref 200 从内核消失（`!seen[p] && pref_owner[p] >= 0`）时，`pref_owner` 被清回 `-1`、对应 `flow` 置 `installed=false, pref=-1, next_try=0` 以便下次立即重装。
     - `cmd_out_truncated`（`len + 1 >= CMD_OUT_MAX`）在 `tc filter show` 输出达 256KiB 截断时跳过对账（`:803-808`），不会把未列出的已装规则误判为“消失”。`run_cmd_capture` 在 `realloc` 失败或超上限时保留安全缓冲并调用 `pclose`（子进程收到 SIGPIPE 退出，`rc!=0` 或截断标记令调用方放弃更新），缓冲区 `buf[len]=0` 始终位于已分配范围内。

6. **门控（Gate）、阈值与冷却逻辑核对**
   - **IPv6 TCP 默认不被单流卸载（已实测确认）**：`offload_pass` 的 `bulk_tcp` 按 `proto == 6` 累加（不区分 `af`），门控 `need = min_tcp`（默认 2）。测试验证：单条 IPv6 TCP bulk 流（220 包 × 1240B = 272,800B > 256KiB）在 `min_tcp=2` 下 `installed=false`；设 `min_tcp=1` 后成功安装。IPv4 单流 TCP 同理不装。UDP `MIN_UDP=1` 单流达到阈值即可安装（符合说明）。
   - **per-STA TCP 计数混合 IPv4+IPv6（确认符合本轮设计）**：同一 STA（按 `dmac` 查 `sta_index_by_mac`）下 1 条 IPv4 bulk TCP + 1 条 IPv6 bulk TCP 会一起计入 `bulk_tcp[si]` 达到 `min_tcp=2` 而把两条都卸载——与任务书“`min_tcp` per STA counting TCP bulk flows across both families”的预期一致。并且 `rate_check` 的单流坍缩守卫在数“同一 STA 已装 TCP 流数”时同样按 `proto == 6` 跨两族统计（`:711-718,766-771`），**门控和守卫对“几条 TCP 流”的口径一致**（不会出现门控认为 2 条流放行了而守卫却认为只有 1 条 installed TCP 流去套坍缩逻辑的情况）。
   - `bulk_tcp`/`bulk_udp` 静态数组大小 `MAX_STA`（64），每轮按 `nsta` 清零，`si = sta_index_by_mac` 返回值先判 `< 0` 跳过，且 `nsta <= 64`（`refresh_sta` 强制），无越界。
   - `bytes` 为 `uint64_t` 累加（`THRESHOLD 262144ULL`），正常网络流量下无溢出；`pkts` 为 `uint32_t` 虽会在 42.9 亿包后回绕，但仅用于 `add` 日志展示，不参与门控/GC。`no_offload_until` 冷却与 `next_try` 重试间隔均在安装条件中被检查（除 P4-5 所述 pref 不足小项外有效）。
   - TCP `installed` 流在 20s 无 CPU 帧后掉出 `active` 并触发 `"below min flows"`/TTL 60s 删规则的**自循环（self-arming cycle）是代码注释明确声明的设计**（`:656-660`：已卸载流被 PPE 硬件接走后 CPU 不再见原包，因此主动周期性回 CPU 再重装），不是本次新引入的 bug，列在此处说明以免误读为缺陷。

7. **格式化与日志缓冲区安全**
   - `logmsg` 使用 `char buf[640]`（**不是 128 字节**）：即使两个完整最长 IPv6 地址（≤45 字符）+ 端口 + `f->ap`（≤15 字符）+ 最大 64 位 `bytes`/32 位 `pkts` 十进制串（~40 字符）+ `pref`/协议/时间戳前缀，总长也在 ~220 字节内，远小于 640。
   - `vsnprintf` 返回值 `m` 可能大于剩余缓冲区（表示理论长度），但 `:119` `if (n > (int)sizeof(buf) - 2) n = sizeof(buf) - 2;` 先把 `n` 钳到 638，再写 `buf[638]='\n'`、`n++` 得 639，`write(2, buf, 639)` 写入范围 `[0..638]` **严格在 `buf[640]` 内，无 1 字节越界**。
   - `flow_ips` 对 IPv6 先 `memcpy` 进局部 `struct in6_addr` 再 `inet_ntop(AF_INET6, ..., 48)`，避免对齐/别名问题；IPv4 `ip_str` 传 size 32 与调用处 `32` 或 `48` 的数组均匹配。
   - `sta` 表 `sscanf(line+8, "%x:%x:%x:%x:%x:%x", &m[0]..&m[5])` 6 个转换说明符对应 6 个 `unsigned` 指针（`m[6]`），个数匹配、无栈破坏；MAC 字符串写入 `newsta` 前 `memset(ap,0)` 并 `strncpy(..., sizeof-1)` 有 NUL 保证。

8. **STA 离线、漫游、退出清理与崩溃恢复（源码逻辑正确部分）**
   - STA 掉线（`sta_ap(f->dmac)` 为 NULL）时：`tick:850-855` 先 `delete_rule("station gone")`，若 `tc del` 失败导致 `f->installed` 仍为真则 `continue`（下拍 200ms/下个循环继续重试，直到删掉才 `flow_release`）——不会因删除失败丢记账状态而漏规则。
   - STA 漫游换 AP：在 `handle_frame:604-607`（收包路径）与 `tick:856-859`（10s 刷新路径）都会检测 AP 变化、删旧规则、更新 `f->ap`，后续重装在新的 `f->ap` 上。规则最多在 STA 刷新间隔（≤10s）内短暂指向旧 AP，随后由 tick 纠正（轮询 `iw` 机制的固有延迟，非状态机错误）。
   - 收到 SIGTERM/SIGINT 时：`on_sig` 只写 `volatile sig_atomic_t stopping = 1`（异步信号安全），`sigaction` 未设 `SA_RESTART` 使 `poll` 被 `EINTR` 唤醒，主循环退出后 `cleanup()`（`:937-949`）逐条删 installed 规则、再 `sweep_prefs` 扫 200–247、删 `clsact`。配置开机/重启时 `setup()` 里的 `sweep_prefs()` 也能清理上次 `kill -9` 遗留的规则——这一点与 `raw/m4_breakthrough.txt` §6 机上测试（`kill -9` 后 procd 9s 内拉起新 pid、手工注入 stray `pref=230` 后 65s 内被 `reconcile` 删除并记录日志）相吻合。

9. **脚本幂等性、无重启/反馈循环、`prefer4` 正常模式保留（确认正常项）**
   - **幂等与无 odhcpd 重启循环**：`ensure_bridge_ra` 收敛后（`dhcp.lan.ra` 已为 `disabled` 且常规配置 `dhcpv6` 也是 `disabled`）每次调用都在 `:20` 早退，**不再执行 `uci set`/`uci commit`/`odhcpd restart`**。S95 `init.d/x3-ipv6 start()` 虽然先调 `bridge-ra`、紧接着调 `x3-ipv6 "$M"`（内部又调一次 `ensure_bridge_ra`），第一次若执行了关闭和 restart，第二次立即早退 → **单次开机最多重启一次 odhcpd，不会重启两次，更不会循环重启或触发 reboot**。
   - **无 procd 触发器反馈回路**：`odhcpd` 的 `service_triggers()` 配置了 `"dhcp"`/`"network"` reload 触发器，但 OpenWrt procd 的 config reload 触发需要经由 `reload_config`（`/sbin/reload_config`）扫描 delta 后发 ubus 事件才会触发；`ensure_bridge_ra` 只直接调用 `uci commit dhcp` 和 `/etc/init.d/odhcpd restart`，不调用 `reload_config`，因此不会叠加触发一次额外 reload。重启 odhcpd 后它读取的是已提交的 `ra=disabled` 配置，不会自己又改回 `server`。
   - **全 rootfs 无其它脚本争抢 `dhcp.lan.ra`**：grep 整个 `m4-rootfs` 的 `/etc`、`/lib`、`/usr`、`/sbin`，只有首启 `uci-defaults/15_odhcpd`（只在没有 `dhcp.odhcpd` 段时设置一次，完成后段已存在）和 `usr/sbin/x3-ipv6` 会写 `dhcp.lan.ra`/`dhcpv6`；`x3-mode` 不写它们，`dnsmasq` init 不会把 `ra` 改回 `server`（且本固件安装的是 `dnsmasq-nodhcpv6` 变体，DHCPv6/RA 归 odhcpd 负责，故无需重启 dnsmasq）。也没有 `hotplug` 脚本改 `dhcp.lan.ra`。
   - **LAN IPv4 与默认 AP 拓扑不受影响**：`etc/config/dhcp:37` 保留 `option dhcpv4 server`，`ensure_bridge_ra` 只动 `ra` 和 `dhcpv6`，不动 `dhcpv4` 或 `lan` 的 IPv4 地址。`etc/board.d/02_network` 对 `leishen,sr3101fa` 只配置 `lan`（含 lan4 留桥）而不建 `network.wan`，因此全新 AP 模式 `network.wan` 确实不存在，`network.wan` 判据在标准 AP 模式下成立。
   - **`prefer4` 模式文件正常路径保留**：镜像 `/etc/x3-ipv6.mode` 内容为 `on\n`。`x3-ipv6 on` 或 `prefer4` 成功 `apply` 后把同名模式写回文件；开机 `init` 读取 `/etc/x3-ipv6.mode`（`$(...)` 自动去掉末尾换行）传给 `x3-ipv6`，若保存的是 `prefer4` 就会应用 `prefer4` 并保留 `prefer4`，不会被 `bridge-ra` 改成 `on`（`bridge-ra` 分支完全不碰 mode 文件和 nft 表）。`apply` 失败时不写 mode 文件（保留原模式）且退出码为 1——这一条沿用了 M3l round1 P3-5 的修复，是好的。
   - **`prefer4` nft 表自身行为未变且仅作用桥转发**：`bridge` family `forward` hook 只拦截二层桥转发的帧，X3 本机自己产生的 RA 走本机 `output` 路径不会被该 `forward` 链丢弃；`icmpv6` 匹配条件自动带有 IPv6 协议依赖，`apply("on")` 先删表再直接返回（放开转发拦截），逻辑与 M3l 一致（未引入新的语法问题）。
   - **`x3-mode` 的 5 分钟未确认自动回滚无重启环**：`bootcheck` 仅在存在 `/root/x3-mode-pending` 时启动，300s 后若 pending 仍在则恢复 tar 备份、删除 `PENDING` 再 `reboot`——重启后 `PENDING` 已不存在，不会再触发第二次回滚。

10. **共享 clsact / 模块 / 编译脚本卫生**
    - `setup()` 的 `insmod` 子进程关闭两侧 pipe fd（`:924-925`），不会把未关管道留给模块加载器；`clsact` 添加允许 EEXIST（忽略返回码），模块已在或不存在由后续 `tc filter add` 成败反映。
    - 交叉编译 `-Os -static -Wall -Wextra`（含加测 `-Wpedantic`）**0 警告**；`sh -n` 全部 6 个相关脚本通过。
    - 默认 M4 rootfs 没有其它基于 `eth0 clsact` 的 tc 使用者（硬件 flowtable offload 是 nft flowtable，不占 `clsact`），所以守护 `setup` 添加 `clsact`、`cleanup` 删除 `clsact` 在默认系统上不会误删其它 tc 规则。

---

## 4. 建议修复优先级（给集成/lead 的落手顺序）

1. **立即/下一轮构建前修的 5 个 P2**（改动都很小、收益高）：
   - `now_ms`/`last_tick_ms` 改 64 位（或 `now_s` 直接取 `ts.tv_sec`）——解决 24.85 天停摆（P2-1）。
   - `handle_frame` 对非 bulk 候选流用更短 `SHORT_GC`（或满表 LRU 淘汰非 bulk 流而非直接丢新流），并加 `flow_full` 计数日志——解决低速流占满流表（P2-2）。
   - `install_rule` 的 `dead` 改为长退避（例如 300s 后清零 `tries` 重试），不要永久封禁——解决 `wifi reload`/短暂故障后流终生不走硬件（P2-3）。
   - 删除 `refresh_sta:371` 对 `rx_bytes` 的覆写（采样字段只让 `rate_check` 维护），并把坍缩判断补成 `mbps > 0 && mbps < GUARD_MIN_MBPS`（字节零增量清 `rate_peak` 不回退）——修复 `single` 守卫误回退，同时补做一次真机 `single=1` 回归（正是 `m4_breakthrough.txt` §7 没测上的项）（P2-4）。
   - 删除 `init.d/x3-offloadd` 的整个 `stop_service`（让 procd 原生 `stop`/`procd_kill` 发 SIGTERM），在 `start_service` 加 `procd_set_param term_timeout 10`——消除 grep 自匹配 6s 假等和停机中途重生风暴（P2-5）。
2. **顺手一起修的 P3（本机守护侧）**：`handle_frame` 补 `tot_len`/`plen` 与 `l4`/`n` 一致性校验并把 `iplen` 改 `uint32_t`（P3-1、P3-2，同改几行）；`ipv6_l4_offset` 去掉 `nh==44` 分支直接让分片走 CPU（P3-3，删几行即消除与 flower 端口分流的错配）；`ipv6_l4_offset` 扩展头计数循环修正为确实支持意图中的个数（P4-3，顺手改 `i < 5` 或调整循环结构）；`rate_check` 日志改用 `flow_ips`（P4-1，一行）。
3. **RA / 脚本收尾**：`x3-mode do_router` 显式恢复/设定路由模式的 `dhcp.lan.ra`/`dhcpv6`（P3-4）；`ensure_bridge_ra` 保留 `relay` 或写明不支持、幂等同时检查 `ra` 与 `dhcpv6`、检查 `uci` 返回码并 `return 0`（P3-5、P4-6）；把 `bridge-ra` 提前到 `S35 odhcpd` 之前消除保留 overlay 升级窗口（P3-6）；mode 文件原子写 + 非 `on|prefer4` 值兜底为 `on`（P4-6）；更新过时注释（P4-10）。

---

（报告完。所有测试临时文件均位于 `/tmp` 下，未改动任何被审源码、rootfs、仓库文件或设备。）
