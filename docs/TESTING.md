# 回归测试清单（M6 #5）—— 每次改内核/rootfs/守护后跑一遍

> 当前固件 = **M6 #5**（five `0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742`；`x3-offloadd` v6.6 `1898d5b1…`，conf `748f17fe…`：`min_tcp=1 min_udp=1 single=1 collapse_mbps=120 collapse_secs=3 cooldown_secs=60 diag=0`）。
### 自动化脚本 `tools/x3_regression.sh` 覆盖范围（自动子集，勿夸大）
| 类别 | 内容 | 是否脚本内 |
|---|---|---|
| 基础状态 | 单实例、`start v6` 日志（或人工佐证）、`rc list` `enabled=true/running=true`、`/root` 空、`ra=disabled`、最新 `state` 行 `fail=0`、`x3_ipv6_offload=1`、`x3_drop_ka=1`、`x3-ipv6` `mode=on` | **脚本内**（§1/§2） |
| 单流规则 + 本地吞吐 | 平板有 `/data/local/tmp/iperf3`（含 musl loader）时：本地 `iperf3 -R -P1` 过程中**该 STA 的 `dst_mac` 规则数 ≥1**（硬判据，计数按 `^filter` + 该 MAC，不再错用 `handle 0x1` 或全机规则数）并打印 `-R -P1` 结果；停流 30s 内规则收敛（收敛期允许冷却解锁再装，非 0 记 INFO） | **脚本内（有 iperf3 则硬判据）** |
| 无 iperf3 回退 | 若平板无 iperf3 但 `--skip-inet` 未给：公网 `URL` `curl` 参考（5s 未装记 INFO，不因公网源慢判 FAIL） | **参考（INFO）** |
| 其余手动项 | 公网干净源对比、IPv6/UDP 丢包曲线、冷却自动解锁长跑、多流 48 槽、路由模式切换、重启后检查、归档 `verify_archive.py` | **手动**（见下面各节） |
> 用法：`S=`、`KEY=`、`ADB=`、`NAS=`、`URL=` 环境变量可覆盖；`--no-adb` 只跑设备侧检查；`--fast` 跳过所有流量；`ADB` 不设时自动取第一台在线 adb（如需指定用 ADB=<序列号>） 设备，公开仓与工作区都**不内置任何序列号**。

## M6 变更要点（2027-01-02，全面体检修复后）
- 内核修复：路由模式 `flow_offload_stats` 下溢提前过期、keepalive 刷新风暴改为限频+属主校验、槽归属一致性、`foe_check_time` 非 5T hash 节流、LRO 禁用、IPv6 端口 mangle 回填等。
- 守护 v6.6：`POLLERR/ifindex` 自愈；AP 缺失 3×10s 宽限与 MAC 去重；`run_capture` 超时+截断标志+排空；`clsact` 自动重建；单实例 `flock`；`min_tcp/min_udp=0` 可分别禁用对应协议（范围 0..48）；`cooldown_secs` 默认 60 且 **CPU 恢复 ≥180 Mbps 连续 2s 自动解锁重装**；日志走 syslog `daemon.info`；启动行含 `v6.6` 与 `cooldown=`。v6.6 新：`ap_miss/merged_miss[MAX_APS]`、grace/dump-fail 两遍合并（fresh 优先，与 `iw` 顺序无关）、pref 冲突识别含 `File exists`/`mismatch`/`does not match`/`Invalid argument`（无 qdisc 除外）、全占退避 10s、`--help` 锁前、`prefs[16]`、cleanup 先 qdisc del、规则 handle 0x100..0x12f 只删自有。
- rootfs：`dhcp`/`firewall` 默认对齐；`x3-mode` 原子恢复/时间戳 deadline；`x3-ipv6` 原子 nft/router prefer4；`x3-wifi24` stop 不持久关 2.4G；init 头精简（`rc list` enabled=true）；K 链补齐。

## 0. 刷后必过（POST）
| 项 | 命令/方法 | M6 预期 |
|---|---|---|
| five 与镜像 | `python3 tools/x3_flash.py postcheck --mode openwrt --tclinux 0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742` | `POSTCHECK PASS (41/41)`（2.4G 约开机 90s+ 后全量就绪） |
| 守护版本与参数 | `logread \| grep -i offloadd \| grep "start v"` | `start v6.6 ... min_tcp=1 min_udp=1 single_guard=1 ... cooldown=60 diag=0 ipv6=1`；优先级为 `daemon.info`；`x3-offloadd --version` 输 `x3-offloadd 6.6`（rc=0）；`--help` 在守护持锁运行时也 rc=0 |
| 单实例 | `pidof x3-offloadd`（间隔 2s 采两次） | 两次均为 1 个 PID；手工再执行 `/usr/sbin/x3-offloadd` 应退出码 1 并记 `another x3-offloadd instance` |
| `rc list` | `ubus call rc list` 查 `x3-offloadd` | `enabled: true, running: true, start: 96, stop: 10` |
| 默认配置 | `uci -q get dhcp.lan.ignore`、`dhcp.lan.ra`、`cat /etc/x3-ipv6.mode`、`ls -A /root` | `1` / `disabled` / `on` / 空；`/etc/config/dhcp` 里有 `config odhcpd 'odhcpd'` |

## 1. 吞吐（平板侧；`raw/` 留档）
- **本地单流（默认 `min_tcp=1` 已卸载）**：平板 `iperf3 -R -P1 -t 14`（对 `192.168.1.15`）：**预期 HW 单流 ~750–940 Mbps（逐秒末段 ≥850）**；期间 `tc filter` 有 1 条 TCP `mirred redirect` 且 `in_hw in_hw_count` ≥1，`/sys/kernel/debug/ppe/entries` 出现对应 `BND IPv4 5T`。
- **本地 8 流 / 4 流**：`-P4` 本地约 870–940 Mbps；IPv4 公网 8 流（SJTU 直链或 USTC）在源不限流时 ~950–1010；IPv6 8 流（`ipv6=1`）~900–1010。
- **公网单流**：干净源（USTC/SJTU 直链）HW 显著高于纯 CPU（参考 M5 基线：USTC 663 vs 464、511 vs 335；SJTU 393 vs 322）。**不要**把 BFSU/TUNA 拥塞源当作 offload 判据（源拥塞时 HW 与 CPU 一样抖）。
- **UDP**：需给平板足够 socket 缓冲（临时 `rmem_max=33554432`、iperf3 `-w 8M`，测后恢复）：IPv4 950M 预期 ~900–940 Mbps / 丢包 ≤1–2%，IPv6 900M ~880–900 / ≤1%。

## 2. offload 行为（与默认门控一致）
- 单流 TCP 达到 256KiB bulk 后即上装（`min_tcp=1`），不再等“第 2 条流”。
- **已安装规则保留到 60s TTL**（`exp = t + 60 + (0..3s 抖动)`），不要因为 CPU 帧暂停而在 20s 内拆装（禁止“自残抖动”）；到 TTL 后删掉，流若仍在跑会在随后 CPU 帧时重新装上。
- **单流抗抖动守卫（`single=1`）**：仅在“该 STA 只有 1 条已安装 TCP 流、曾达 ≥280 Mbps、且连续 ≥`collapse_secs`（默认 3）秒低于 `collapse_mbps`（默认 120）且相邻样本间隔 ≤2s”时执行 `rate-low ... -> del rule / fallback to CPU`。
- **守卫冷却与自动解锁（M6 新行为）**：被守卫拆掉的 5 元组进入 `cooldown_secs`（默认 60s）冷却；冷却期内若该流在 CPU 上连续 2s 达到 ≥180 Mbps，打印 `rate-low unlock: ... -> re-install allowed` 并在当秒内重新 `add` 同一 5 元组（实测暂停 5s 恢复后 ~3s 重新装上、吞吐回到 941 Mbps）。**测试验收：不再出现“恢复后几十秒仍是 350 Mbps 锁死”。**
- **pref 满（48 槽）**：候选流退避（`next_try = t+5`、`full` 计数增加），**绝不淘汰已安装的健康流**；停流后按 TTL 收敛到 0。

## 3. 稳定性/故障（改守护或 init 后）
- `/etc/init.d/x3-offloadd restart`：CLI 很快返回（约 0.1–0.5s），但 procd 串行化——旧进程 `cleanup`（~0.2s）退出后新进程才启动，负载下端到端 ~2–3s 恢复；脚本断言应轮询等待（`pidof` 避免同时扫到 pre-exec `tc` 子进程造成的瞬时 2）。
- **断电/断链恢复**：`eth0` 被 down 再 up（或 netns 模拟 down/重建）时守护 CPU 保持低位（v6.5/v6.6 实测 0 jiffies/3s；旧版 99.8% 单核），恢复后继续学习。
- **WiFi reload / AP 重枚举**：`wifi reload` 后 AP 短暂消失不会把在线 STA 规则全清（v6.5+ 宽限 3×10s + 无 AP 快照保留）。
- 长跑：10 分钟高流转（数十条流 + 微流）后 RSS 稳定在 ~440–460kB，`fail=0`、`evict=0`、fd 数量不增长。

## 4. 开关/功能
- `x3-ipv6 status` → `mode=on rules=0 topo=ap`；`x3-ipv6 prefer4` → `mode=prefer4 rules=4`（`nft list table bridge x3ipv6` 4 条 drop，单批 `destroy+table` 原子生效）；`x3-ipv6 on` → 表删除、`mode=on`（AP 下幂等）。路由模式下 prefer4 还会临时关闭本机 `ra/dhcpv6` 并保存原值到 `/etc/x3-ipv6.ra.save`，切回 `on` 恢复。
- 内核参数 `x3_ipv6_offload=0`（`echo 0 > /sys/module/airoha_eth/parameters/x3_ipv6_offload`）后 ≤10s 守护自动 `ipv6_enabled -> 0` 并删除已装 IPv6 规则；恢复 `1` 后重新学习。
- 配置禁用：`/etc/x3-offloadd.conf` 里 `min_udp=0`（重启服务后）关闭 UDP 自动卸载（不删已有 TCP 规则，UDP 流不上装）；测后恢复默认 conf（sha `748f17fe…`）。
- `x3-mode router --wan-admin` → 5 分钟内 `x3-mode confirm` 可稳住；不 confirm 时开机 bootcheck 在 300s 内（或到点立即）自动回退 AP。测试后务必 `x3-mode ap --force` 恢复并删除 `/root/x3-mode-backup.tar`（`x3-mode ap` 用备份，残留备份文件不影响功能但 `/root` 不为空）。
- `x3-wifi24`：`/etc/init.d/x3-wifi24 stop` 只取消延迟并运行时关掉 radio0，**不写** `wireless.radio0.disabled`（UCI 保持 `0`）。

## 5. 路由模式（NAT）offload 测试（`x3-mode router --wan-admin` 下）
- 平板拿 `192.168.2.x`、网关 `192.168.2.1`；本地 NAT iperf3 `-R -P1/-P4` 预期 HW **~930/940 Mbps**；`/proc/net/nf_conntrack` 有 `[HW_OFFLOAD]`；`/sys/kernel/debug/ppe/entries` 有 `orig=...->192.168.1.13:<p> new=...->192.168.2.x:<p>` 的 `BND IPv4 5T` NAT 条目。
- **长时间路由流稳定性（M6 内核修复回归）**：跑 ≥60s 持续/单向 UDP 流，确认 `[HW_OFFLOAD]` 的流**不会每 ~3s 被错误过期**（修复了 `flow_offload_stats` 下溢）；连接结束后 `[HW_OFFLOAD]` 条目在超时窗口内正常清理（不会永久驻留）。
- 关 `flow_offloading_hw=0` + `firewall restart` 后同测应回落 ~350–370 Mbps（软件 flowtable）；测完恢复 `1` 并 `x3-mode ap --force` 切回 AP（`postcheck 41/41`）。

## 6. 归档/仓库/发布
- `python3 tools/x3_verify_release.py` → `OK - 0 issues`（**仅私有/含 pad 环境**：默认检查 `out/` 与 `release/M6/`；公开仓无 pad，不宜跑此项）。
- 私有归档根目录：`python3 verify_archive.py`（同时校验 `SHA256SUMS.txt` 普通文件哈希和 `SYMLINKS.txt` 全部软链接的目标，含断链链接本身）；维修包同样通过。
- 公开仓：单无父提交、只有 `main`、`git ls-files` 无 `.pad`/`flag`；20+ 条脱敏门禁 0 命中；工具脚本 `SHA_A_FLAG_FULL` 等 hex 常量与工作区一致。

---

## M6 #5 专项确认项（当前运行版本；2027-01-02 19:2x 刷入验证）

> 当前固件 = **M6 #5**（five `0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742`；`x3-offloadd` **v6.6** `1898d5b1…`；`x3-ipv6` `502ef7c5…`；`x3-mode` `e2cbfd3e…`；`Image` `9f9e6e66…`，6.18.64 `#50`）。完整记录 `raw/m6_5_verify.txt`、`flash_exec_log.md` M6 #5 节、`M3_acceptance.md §28.6`。

**A. 内核 R3（`m6-kernel.patch` 81,656B，1084+/254-，`Image` `9f9e6e66…`，0 warning；`m6_audit_round3_kernel*.md` GO）**
- [x] R3-1 `flow_offload_stats`：`hash != 0xffff` 才计数（非 7523 SoC 的 `sw_idx>=0x200` 不再漏计）；`idle` 与 `hash/state` 同一 `ppe_lock` 快照计算（`get_stats` 自带边界检查）；`hash == 0xffff` 早退不更新 lastused。
- [x] R3-2 7523 `insert_entry` 单次解析 tuple + 前置 candidate 过滤（非 TCP/UDP/多播不进 pending/桶扫描）；`hlist_empty(pending_flows)` O(1) 短路；bound 重学复用同一 tuple；`neg_scan` 节流注释改 50/s（`HZ/50`=20ms）。
- [x] R3-3 `flush_owner` OOM 不再提前 `mutex_unlock` 返回，走统一非分配循环删除，确保 owner 释放后无悬空 `e->owner`。
- [x] TTL 文档化：硬件卸载路由流不递减 TTL → `traceroute` 少一跳、`TTL=1` 防环对硬件流不生效（CPU 路径正常），已在 §28.6/RE_X3 §24 说明。

**B. 守护 v6.6（`m6_audit_round3_daemon_final_recheck.md` GO；0 未闭环）**
- [x] `--version` = `x3-offloadd 6.6`（rc=0）；守护运行时执行 `--help` → 打印 `Usage: x3-offloadd ...` rc=0（不碰锁、不建锁文件）。
- [x] AP 下载/多流时 `tc filter show dev eth0 ingress`：`pref 200..` + `handle 0x100+`（含 `protocol ipv6` 规则，实测 `handle 0x102` IPv6 存在），`in_hw`/`redirect phy1-ap0`。
- [x] `fw4 reload` 期间现有规则保持（M6 #5 实测：reload 前/后 1s/4s 规则数 6→6→6，iperf 继续）。
- [x] 冲突 pref 跳过：目标 tc 仅打 `RTNETLINK answers: Invalid argument` 时也识别为 pref 冲突 → 20s 跳过该 pref + 1s 后换其它空闲 pref（h3.8t–11t；`--help`/fd/`prefs[16]` 全过）。真机无外部同 pref 规则场景不做破坏性注入。
- [x] cleanup：自建 clsact 先 `qdisc del`（owned=1 慢盘 252ms 收敛）；仅删自有 handle 0x100..0x12f 规则；外部同 pref 规则保留。
- [x] 规则/配置：`/etc/x3-offloadd.conf` 7 项值不变，注释补 handle/旧版规则策略（升级先 stop 或重启）与 clsact 所有权；`/etc/x3-offloadd.conf` sha `748f17fe…`，/rom 与 /etc 一致。

**C. rootfs 脚本 R3（`m6_audit_round3_scripts_final_recheck.md` GO；0 未闭环）**
- [x] **R3-1 恢复**：`x3-mode router --wan-admin` → 确认后 `x3-mode ap --force` → 真机“已从备份恢复 AP 桥接配置”，重启后 br-lan 回 192.168.1.13、无 `/etc/config/.x3new*`、无 `/etc/.config.old/new*`、`/etc/config/wireless` sha 与 /rom 一致（`f1d48382…`）。
- [x] **R3-2 计时器/确认**：router 切换后 `/root/x3-mode-pending` 为 3 行（nonce/seen/boot_id），`/var/run/x3-mode-timer.pid` 指向真实存活的 `{x3-mode} /bin/sh /usr/sbin/x3-mode bootcheck`；`x3-mode confirm` 后 PENDING/pidfile 清除、timer 进程消失、LAN 保持 192.168.2.1；远端 sandbox 覆盖：同 boot 重复/并发 bootcheck 不多计、seen>=2 5s 窗口内 confirm 取消成功、写盘失败仍起 timer、boot_id 缺失回退 btime、旧 2 行 PENDING 迁移。
- [x] **R3-3 x3-ipv6**：路由模式 `prefer4`→`mode=prefer4 rules=4 topo=router`、`ra/dhcpv6=disabled`、`RA_SAVE=ra=server,v6=server`；reboot 后仍 prefer4（S34 生效）；`x3-ipv6 on`→`mode=on rules=0`、`ra=server dhcpv6=server`、RA_SAVE 删除。沙箱：陈旧 RA_SAVE 下 nft/write_mode 失败回滚到本次前值；双故障保留 RA_SAVE。
- [x] **R3-4 usage**：`x3-mode --help` 含 `x3-mode bootcheck` 行（awk 动态输出，实测）。
- [x] **R3-5 uci delta**：失败路径 `uci changes network/dhcp` 为空（0 字节 delta 文件），`uci get` 与 flash 一致。
- [x] **V5-1/2/3**：锁等待期间 `confirm` 后 bootcheck 不重建 PENDING；恢复锁 20s 超时不裸奔/不删他人锁与 `.x3new`；`/etc/config` 目录白化且无备份时 `ap --force` 重建默认 AP（rc=0）。
- [x] 2.4G 延迟：`x3-wifi24: 2.4G radio0 enabled after 90s delay`；`/etc/config/wireless` flash sha 不变。

**D. 组网/互联网吞吐（用户要求：互联网测速也要到 900，而非只内网 iperf）**
- [x] **X3 `lan4`（WAN 上行）协商 = 1000 Mbps 全双工**（`/sys/class/net/lan4/speed=1000`；`eth0` 内部 10000）→ 经 X3 的互联网 IPv4 吞吐物理上限 ~940–990 Mbps；光猫 WiFi 直连不经 X3 的 1G 口，故可 1200。
- [x] **真实互联网 IPv4 多流（平板 5G→X3→光猫，curl -4 8 流，mirrors.bfsu.edu.cn）**：AP 模式 per-sec 均 **986 Mbps** / 稳态 **980**（逐秒 1011–1032）；路由 NAT 模式 per-sec 均 **939** / 稳态 **972**（30s：959/972；逐秒峰值 1010–1045）→ **900+ 达成**。
- [x] 路由 NAT iperf：`-R -P1` **923/922 Mbps 0 retr**；`-P4` **933/925 Mbps**；`/proc/net/nf_conntrack` 27 条 `[HW_OFFLOAD]`、PPE `BND IPv4 5T` 双向 5201 流。
- [x] UDP 单向 300 Mbps/20s：0.0037% loss；停流后 `timeout 149→…→0 → GONE`（19:41:10→19:44:14 自动回收），期间 PPE BND 正常。
- [x] **全球网测 App（com.cnspeedtest.globalspeed）经 X3：下行 614–666 Mbps、上行 187–195**（连光猫 WiFi 用户实测 1200）。排查：App 数据为 221.13.22.18:65499 的 8 条 TCP 流；daemon 为 8 条流装 tc 规则、PPE 8 条 `BND IPv4 5T` 与 curl 流同形（`ib2=00000261 data=007f3800 fp=3 fqos=1 ch=7`）；平板 wlan0 rx 650–740 Mbps 与 App 显示一致；无丢包/重传、链路 RSSI -15/2401 稳定；停 daemon 纯 CPU 桥接 493 → daemon offload +35% 到 ~650；PS off 仅改善 ping（27→11ms）吞吐 630→654。定位：App 8 条窗口受限 TCP 流在 X3 WiFi6 160MHz 跳增加 ~6–8ms RTT（平板→221.13.22.18 16ms vs X3→服务器 7.6ms）下吞吐 ∝1/RTT；非服务器/非 NAT/非 offload 故障（且 1G 上行物理封顶 <1200）。

**E. 状态/收尾**
- [x] `/root` 空、无 `.x3new`/`.config.old` 残留、wireless sha 与 /rom 一致、`x3-ipv6 mode=on rules=0 topo=ap`、`x3-mode ap pending=no`、守护单实例 v6.6；终态 `POSTCHECK PASS (41/41)`。
- [x] `x3_verify_release.py` **OK - 0 issues**、`x3_verify_out.py` PASS、`sha256sum -c out/SHA256SUMS.txt` 全 OK、`unzip -t` 两 zip、公开仓单无父提交/删库重建清旧 blob、fresh clone 门禁 0 命中、归档全新解压复验（详见 `M3_acceptance §28.7`）。

## M6 #4 专项确认项（历史；2027-01-02）

> 该节记录时固件 = **M6 #4**（历史；构建 #4；2027-01-02 15:1x 刷入验证；five `0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2`）；守护 = **x3-offloadd v6.5**（103,560B `b935efef…`；源 63,316B `0cf62701…`；conf `c8f14160…`）。若使用公开版工具，需设 `X3_ROOT_PW`/`X3_ADMIN_PW` 才跑满 41 项；未设时 3 项 SKIP → **38/38**。

- [ ] 版本/规则句柄：`x3-offloadd --version` = `x3-offloadd 6.5`；AP 下载流下 `tc filter show dev eth0 ingress` 含 `handle 0x100`（及 `handle 0x10x`）、`in_hw`、`used_hw_stats delayed`、`mirred ... redirect ... dev phy1-ap0`。
- [ ] 守护只动自有 handle：外部 `tc filter add dev eth0 ingress protocol ip pref 200 flower ip_proto tcp src_ip 192.0.2.99 ...`（无显式 handle）后，守护 TTL/清理/对账**不会**删除外部规则；`reconcile` 只删自身 handle 0x100..0x12f 内的孤儿。
- [ ] `x3-ipv6` 开机顺序与持久化：`ls /etc/rc.d/S34x3-ipv6` 存在（`S95x3-ipv6` 不存在）；`stop`/`shutdown` 不改 `/etc/x3-ipv6.mode`；`x3-ipv6 prefer4` → `reboot` → `x3-ipv6 status` 仍 `mode=prefer4 rules=4` → `x3-ipv6 on` 恢复 `mode=on rules=0`（AP 下 `ra=disabled`）。测试完恢复 `on`。
- [ ] 守卫参数范围：`/etc/x3-offloadd.conf` `collapse_mbps=120`（合法范围 **10..179**，须 < 解锁阈值 180；配 200 会被忽略保持 120）；解锁重装后 12s 最小硬件驻留。
- [ ] 原子恢复/切模式：`x3-mode router --wan-admin` → 确认 → `x3-mode ap --force` 从备份原子恢复（日志“已从备份恢复 AP 桥接配置”）；清理 `/root/x3-mode-backup.tar` 后 `/root` 为空；`postcheck` 通过。
- [ ] `x3-wifi24` RAM 延迟：`logread | grep x3-wifi24` 有 `2.4G radio0 enabled after 90s delay`，且 `/etc/config/wireless` 与 `/rom/etc/config/wireless` sha256 一致（`f1d48382…`）；`30-x3-flowtable` 对 `.sta*` 接口不触发 fw4 reload。
