# M6 #5 scripts 最终放行复验报告（V5 收尾项复核）

- **复验对象**：`<workspace>/m3-work/m6-rootfs`（M6 #5 scripts 最终 V5 收尾版）
- **前序报告**：`/tmp/m6audit_r3/scripts.md`（R3）、`/tmp/m6audit_r3/scripts_v5_recheck.md`（V5 首轮定点复验）
- **参考日志**：`x3-owrt/reports/raw/m6_5_scripts_r3_verify.txt`（只读核对，含 lead 追加的 V5 验证记录）
- **约束遵守**：全程只读，未修改 `m6-rootfs` 任何文件（开始与结束两次 sha256 复核全部一致），未连接真机；所有测试均在 `/tmp/audit3_scripts_work/r4/` 隔离沙箱（`/etc` 真实 overlayfs + 默认 `redirect_dir=nofollow` + `userxattr` 对应真机可用 xattr + 独立 `unshare` 重启命名空间 + `fake_boot_id` 绑定挂载区分启动）完成。

---

## 0. 最终结论

# `VERDICT: GO`

**全部 P0–P4 已闭环。**

V5-1（P2）、V5-2（P4）、V5-3（P4）与 `x3-ipv6` 双故障保留 `RA_SAVE` 备注项全部按设计修复并在独立最小复现与完整回归矩阵中通过；未发现新的回归或未闭环项。已具备冻结 M6 #5 并刷机实测的条件。

---

## 1. 复验文件指纹（sha256）

| 文件（相对 `m6-rootfs`） | sha256 | 大小 (B) | 核对 |
|---|---|---|---|
| `usr/sbin/x3-mode` | `e2cbfd3e4ed082cf444f28cd97238ec71cbcc14d7dcf9fb1c0f2667211473fbf` | 23045 | 与 lead 一致，`busybox ash -n` rc=0 |
| `usr/sbin/x3-ipv6` | `502ef7c57e8c945843a1fd109ccbc8008383edaa4358ee661a9baab56a419841` | 10720 | 与 lead 一致，`busybox ash -n` rc=0 |
| `etc/init.d/x3-ipv6` | `db382c3ffb33a8325d70e01da2c29c627aebcb431f92915b05d0c08813f03669` | — | 未变（START=34、stop/shutdown 不改 mode） |
| `etc/init.d/x3-wifi24` | `115240a030d448df78282f7dc9a591e75d91a5a783e04040fc7aa2dc19931708` | — | 未变 |
| `etc/hotplug.d/net/30-x3-flowtable` | `80d6a291bd44fa75c692e52bb3e3eb8727e725748e529e2b80d38425c71d7594` | — | 未变 |
| `etc/config/dhcp` | `10867228fbc71bbeeb11c780f203e2cd644ad2608eb3c3cab24d86954e46d6df` | 2020 | 未变 |

与 lead 的 `m6_5_scripts_r3_verify.txt` 末尾记录的三个最小场景 + `x3-ipv6` 双故障记录交叉核对：**描述与实际代码一致**。

---

## 2. V5-1 ~ V5-3 与 `x3-ipv6` 双故障最小场景独立复现结果

最小场景实测完整输出保存在 `/tmp/audit3_scripts_work/r4/results_final_minimal.log`（下面为独立沙箱、未改脚本一字的复现结果）：

| 场景 | 复现手法与结果 | 判定 |
|---|---|---|
| **V5-1A**：`confirm` 在 `bootcheck` 锁等待期间（原 bug 必现场景原样重跑） | 外部先 `mkdir /tmp/x3-bootcheck.lock` 持锁，后台启动 `x3-mode bootcheck` 进入等锁；0.4s 时执行 `x3-mode confirm`（输出“已确认（取消自动回退）”，PENDING 变为 NO）；随后 `rmdir` 释放锁，并继续观察（含缩放 300s 窗口）<br>**结果**：bootcheck 拿到锁后在 `:479` 重查发现 PENDING 不存在，直接释放自己的锁并退出（`rc=0`），**PENDING 保持 NO 不被重建、timer_procs=0、锁目录无残留；lan 保持 `192.168.2.1`（router 原配置）、`reboot=NO`**。 | **闭环** |
| **V5-1B**：其他空读/损坏边界（你的问题①） | ① 人为构造第 1 行为空的损坏 PENDING（`\n1\noldbid`）：`bootcheck` `rc=0`、**不起 timer**（timer spawned=0）、不篡改原 PENDING。<br>② 单行无换行但有合法 nonce 的旧 PENDING（`legacynonceY`）：`bootcheck` `rc=0`，`_nonce` 正确保留 `legacynonceY`，补全 `seen=1` 与 `boot_id`。<br>代码层面复核：进入锁后重查 PENDING（`:479-482`）+ 非空 nonce 守卫（`:486-489`），保证任何路径进入 timer 时 `_nonce` 必非空；即便 `confirm` 恰好落在 bootcheck 已写完 PENDING 但 timer 尚未第一次 `sleep 5` 结束的窗口内，`confirm` 删掉 PENDING 后，timer 在 `:517`/`:529` 每次醒来第一步就检查 `[ -e "$PENDING" ] || exit 0`，立即退出不会回退（timer 不再写 PENDING）。 | **闭环（无其它重建窗口）** |
| **V5-2A**：恢复锁被他人占用时 `ap --force`（锁不裸奔、不删他人锁） | 预置 `mkdir /tmp/x3restore.lock` + 他人暂存文件 `/etc/config/.x3new.999.otherfile`，运行 `x3-mode ap --force`：<br>`elapsed=20s`（20 次循环 `sleep 1`），restore 的 `_got_lock` 保持 0，走 `:126-128` `return 1`（不执行文件替换、不删锁）；随后 `do_ap` 按自身既定设计回退 `write_default_ap` 成功（`rc=0`、`lan=192.168.1.13`、`ports=lan1..4`、13 文件完整、删除 PENDING）。<br>**关键断言**：他人的 `/tmp/x3restore.lock` **仍为 YES 存在**，他人的 `.x3new.999.otherfile` **仍为 YES 保留**，完全没有发生上一版的锁/暂存误删或互相踩踏。 | **闭环** |
| **V5-2B**：真实慢 A 持锁超 20s + 后起 B 超时回退的并发场景（锁等待上限验收，你的问题②） | A 在首个关键文件 `mv` 前 sleep 23s 模拟慢盘（实际持有锁约 23s 并正常完成备份恢复）；B 晚 1s 启动，等锁 20 次超时后回退 `write_default_ap`。<br>**结果**：A `rc=0` 输出“已从备份恢复 AP 桥接配置”，B `rc=0` 输出“已写回默认 AP 桥接配置”；最终持久层 `dir=YES`、13 个配置文件完整、`network/dhcp/firewall/wireless` 全非空、`lan=192.168.1.13`、`ports=lan1..4`、`ignore=1`、`ra=disabled`、`PENDING=NO`、`x3new=0`、`uci changes` 全为 0；且 A 的备份内容（`lan.dns=9.9.9.9`）完整落盘未被 B 破坏。 | **通过（20s 上限可接受，见下）** |
| **V5-3**：`/etc/config` 目录白化缺失 + 无备份时默认 AP 兜底 | `rm -rf /etc/config`（在 overlay 上生成目录 whiteout）、删除 `/root/x3-mode-backup.tar`：运行 `x3-mode ap --force` → `mkdir -p /etc/config`（`:200`）先生成目录再写种子 → **`rc=0`、输出“已写回默认 AP 桥接配置”**，`config_dir=YES`、`network=YES`、`lan=192.168.1.13`、`device=br-lan`、`br_lan_name=br-lan`、`ports=lan1..4`、`dhcp.ignore=1`、`ra=disabled`、`firewall=YES`、`reboot=YES`。<br>同样场景由下次开机 `bootcheck` 自动触发（PENDING `seen=1`，无备份）：`reboot=YES`、`PENDING` 删除、`dir=YES`、`lan=192.168.1.13`、`ignore=1`。 | **闭环** |
| **`x3-ipv6` 双故障保 `RA_SAVE`（nft 失败 + 回滚 uci set 失败）** | 注入 `nft` batch 失败 + 回滚 `uci set dhcp.lan.ra=server` 失败（enter 阶段成功）<br>**结果**：`rc=1`、`mode=on` 不变、`nft=absent`、**`RA_SAVE` 保留 `ra=server/v6=server`（YES）**、stderr 如实输出“prefer4 的 nft 规则应用失败，且 RA 回滚提交也失败（已保留 /etc/x3-ipv6.ra.save；请检查存储后执行 x3-ipv6 on 重试；mode 仍为 on）”，logger `daemon.err` 同步记录。<br>**自愈闭环**：清除故障后按提示执行 `x3-ipv6 on` → `rc=0`、`mode=on`、`ra=server/v6=server` 恢复、`RA_SAVE` 删除、nft absent。 | **闭环** |
| **`x3-ipv6` 第二处双故障（`write_mode` 失败 + 回滚 uci set 失败）** | 注入 `mv /etc/x3-ipv6.mode.tmp` 失败 + 回滚 `set` 失败 | **结果**：`rc=1`、`mode=on` 不变、nft 已清（absent）、**`RA_SAVE` KEPT（内容 `ra=server/v6=server`）**、stderr 如实提示保留 `RA_SAVE` 并建议重试 `x3-ipv6 on`（`:222-240` 分支同样生效）。 | **闭环** |

---

## 3. 既有全套回归矩阵结果（在新 sha 上全量重跑，均通过）

1. **`run_timer_tests.py`**（完整输出 `/tmp/audit3_scripts_work/r4/final_run_timer_tests.log`）：
   - **C**（`seen>=2` 5s 内 `confirm`）：`pidfile=38` 在 `/proc` 存活；`confirm` 后 `/proc/38` 消失；t=7.3s 时 `lan=192.168.2.1`、`reboot.log=NONE`、`PENDING=NO`。通过。
   - **D**（同 boot 重复两次 `bootcheck`）：`seen` 保持 `1`（不变 2）、timer 仅 1 个、6.5s 后 `reboot=NONE`；换下一个新 `boot_id` 重启后 `seen` 1→2，7s 后回退 `192.168.1.13` 并删 PENDING、写 `reboot.log`。通过。
   - **D2**（同 boot 并发两个 `bootcheck`）：均 `rc=0`，最终 `seen=1`、timer 仅 1 个、无回退。通过。
   - **E**（切换当次 boot 内跑 `bootcheck`）：`seen` 保持 `0`、不起 timer；下一次新 `boot_id` 才 `seen` 0→1 并起 1 个 timer。通过。
   - **F**（PENDING 写回 `mv` 失败）：`bootcheck` `rc=0`、logger 记录 warning、timer 仍正常启动（timer procs=1）。通过。
   - **G**（旧 2 行 PENDING `seen=1` 升级）：在新 boot 上补第 3 行 `boot_id`、`seen` 变 2，6.5s 后正常回退并重启。通过。
   - **H**（`boot_id` 为空 fallback `btime`）：PENDING 第 3 行正确写入数值 `1798656244`。通过。
   - **usage**：包含 `x3-mode bootcheck` 行（count=1），不泄露 `set -e`。通过。
2. **`run_dorouter_matrix.py`**（`final_run_dorouter_matrix.log`）：
   - 7 组 fresh sandbox 故障（`network.wan.proto`/`network.lan.ipaddr`/`dhcp.lan.ignore` set 失败、partial commit 失败、network commit 成功 dhcp commit 失败、无 wan zone 两种）：**7/7 全部 `rc=1 reboot=NO PENDING=NO net_ok=Y dhcp_ok=Y lan=192.168.1.13 x3new=0 uci_changes=0`**。
   - `ash -n usr/sbin/x3-mode` 与 `ash -n usr/sbin/x3-ipv6` 均 `rc=0`。
3. **`run_r3_3_and_5.py`**（`final_run_r3_3_and_5.log`）：
   - R3-3 A/B/C/C2/I/J/J2 全部保持全绿。
   - R3-5-A / R3-5-B（恢复失败/双失败路径）：`uci changes network/dhcp/firewall` 均为 0 条，merged UCI 读取值与 flash 完全一致。
   - 其中脚本末尾旧的“手动预置 `/tmp/x3restore.lock`”小测试原本预期“闯入”，本次新行为正确输出 `elapsed=20s` 回退 `write_default_ap`、`lock dir STILL PRESENT after run? YES`（与 V5-2A 一致，证明修复已生效）。
4. **R3-1 恢复/断电/故障全套**（`run_r3_1_tests.py` + `run_final_cut_and_xver.py`，日志 `final_run_r3_1_tests.log`、`results_final_cut_and_xver.log`）：
   - 正常 `router→ap→ap --force` 13 文件 sha 与基线完全一致、无残留；并发 2 个 `ap --force` 完成后 sha 匹配、无 `.x3new`、锁已清。
   - **修正 wrapper 后的精确硬断电测试**（在 `mv -f` 包装器中正确定位 `$1/-f` 参数，于 `firewall` 替换完成后立即由宿主机 `SIGKILL` 整个 PID namespace）：持久层 `upper_etc/config` 为真目录（`is_dir=True`）、PENDING 仍在；下次启动 `S99 bootcheck` → **13/13 sha 与基线完全一致（`sha_matches_baseline=YES`）**、`PENDING` 删除、`x3new=0`、`lan=192.168.1.13`、`reboot=YES`。
   - 暂存阶段断电：router 原配置 sha 不变，下次开机给完整 `seen=0→1` 窗口不立即回退。
   - 真实原版 M6 #4（sha `81b551a0`）遗留状态（旧 2 行 PENDING、`/etc/config` 被删、`.config.old/.new` 残留目录）→ 本版 `bootcheck` 恢复成功：`dir=YES`、`files=13`、`lan=192.168.1.13`、`ra=disabled`、`PENDING=NO`、历史 `.config.*` 残留清零、`reboot=YES`。

---

## 4. Lead 四个重点复核问题明确回答

1. **① V5-1 拿锁后重查是否彻底消除“confirm 在锁等待期间”竞态（以及是否引入别的空读/误重建窗口）？**
   - **彻底消除，未引入新窗口。** `:479-482` 在拿锁成功后、读取 `_seen/_sbid/_nonce` 之前重新检查 `[ -e "$PENDING" ]`，若 PENDING 在等锁期间已被 `confirm` 删除则立即 `rmdir` 自己的锁并 `exit 0`，绝不会进入写回 PENDING 逻辑。
   - 随后 `:486-489` 的非空 `_nonce` 守卫封死了“读到空第一行/损坏文件”时重建空 nonce PENDING 的剩余路径（我实测了故意构造空 nonce PENDING 与旧格式非空单行 PENDING，行为均正确）。
   - 对拿锁后 `printf ... && mv` 与 `confirm` 之间的残余交错：`confirm` 删 PENDING 后 timer 醒来后第一次循环检查 `[ -e "$PENDING" ] || exit 0`（`:517`、`:529`）就会退出，timer 自身永远不会重写 PENDING，因此不存在“confirm 后再触发回退”的路径。
2. **② V5-2 的 20s 等待上限/超时安全返回是否可接受？**
   - **可接受。** 单次正常恢复只是把约 13 个几 KB 的配置文件 `cp` 到 `/etc/config` 内再逐个 `rename`，在正常 JFFS2 上耗时远小于 1s（我们实测正常单次 restore 不到 0.5s）。等锁上限 20s 已为极端慢盘留出 40 倍余量。
   - 超时后 `_got_lock != 1` 直接清理自己的 `$_tmp` 并 `return 1`（不碰锁、不碰 `/etc/config`、不删别人 `.x3new.*`），行为安全。随后 `do_ap`/`revert_to_ap_and_reboot` 按现有架构回退到 `write_default_ap`（把 AP 最小可用配置写到 UCI 并 commit，保持路由器可接入而非砖死），或 `do_router` 保留 PENDING 待下次 `bootcheck` 再恢复——这两个方向都合理。
   - 并且我用真实慢 A（持锁 23s）+ 晚到 B（20s 超时回退）验证了两者并发后最终磁盘状态仍然完整一致、文件齐全、无残留 `.x3new`、无半配置损坏。
3. **③ 成功路径 `rm -f /etc/config/.x3new.*` 在持锁前提下是否安全？**
   - **安全。** 现在能走到 `:161` 的前提一定是 `_got_lock=1`（拿到了 `/tmp/x3restore.lock`），并且直到 `:163` `rmdir "$_lock"` 之前始终未释放锁；凡遵守该锁的其他 `restore_from_backup` 实例要么仍在等锁（不碰 `.x3new`），要么等锁超时提前 `return 1`（已实测确认超时路径既不删锁也不碰任何 `.x3new.*`）。
   - 失败的恢复路径（`:177`）只删自己的 `rm -f "/etc/config/.x3new.$$".*`，不会误删持锁者或其他进程的暂存文件。成功持锁时顺手把上次断电/崩溃遗留的其他 `.x3new.*` 清干净，正好保证了闪存卫生和 `ls /etc/config` 干净。
   - 非本锁参与者只有 `write_default_ap` 的 UCI 写入（按包名写 `network/dhcp/firewall`），它从不触碰以 `.` 开头的 `.x3new.*` 隐藏暂存文件。
4. **④ 是否还有任何未闭环 P0–P4？**
   - **没有了。** 从 R2 的 19 项（P1–P4）到 R3 的 5 项整改，再到本轮 V5-1/V5-2/V5-3 和 `x3-ipv6` 双故障备注项，全部逐项实测闭环，全套既有回归矩阵在新 sha 上全绿，`ash -n` 通过，被审文件未被修改。

---

## 5. 关键证据文件索引（均在 `/tmp/audit3_scripts_work/r4/`）

- `results_final_minimal.log`：V5-1A/V5-1B、V5-2A/V5-2B、V5-3（含无备份 bootcheck 自愈段）、`x3-ipv6` 两处双故障保 `RA_SAVE` 及清除故障后 `x3-ipv6 on` 恢复的完整实测输出。
- `final_run_timer_tests.log`：`run_timer_tests.py` 全量输出（C/D/D2/E/F/G/H/usage）。
- `final_run_dorouter_matrix.log`：7 组 `do_router` fresh 故障矩阵 + `ash -n`。
- `final_run_r3_3_and_5.log`：R3-3 A~J2 与 R3-5-A/B 复测。
- `results_final_cut_and_xver.log`：修正后的关键文件 rename 中途硬断电自动恢复（sha 100% 匹配）+ 真实 M6 #4 遗留状态跨版本恢复。
- `final_run_r3_1_tests.log`：正常往返、暂存断电、cp/mv 故障回退、双失败保留 PENDING、并发恢复全套测试。

`VERDICT: GO`
