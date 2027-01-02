# M6 #5 scripts 定点复验报告（R3 整改项 R3-1 ~ R3-5 核销）

- **复验对象**：`<workspace>/m3-work/m6-rootfs`（Round-3 后 lead 整改的新版本，下称 M6 #5 scripts）
- **前序报告**：`/tmp/m6audit_r3/scripts.md`（R3-1～R3-5）
- **参考日志**：lead 提供的 `x3-owrt/reports/raw/m6_5_scripts_r3_verify.txt`（只读核对）
- **约束遵守**：只读审计，未改动 `m6-rootfs` 任何文件（结束时 sha256 复核全部一致），未连接真机；所有测试均在 `/tmp/audit3_scripts_work/r4/` 下的隔离沙箱执行。

---

## 0. 总结论

**`VERDICT: NO-GO`**

**5 个 R3 整改项的主目标均已实现，其中 R3-3、R3-4、R3-5 以及 `restore_from_backup` 的逐文件原子替换与 `boot_id` per-boot 去重的正常场景全部实测通过。**

但是在完整 overlay 故障注入与边界测试中，发现**两处整改实现中残留的逻辑漏洞**，都能在非标准场景下让“用户已确认/已取消的配置被再次改回/恢复”或“锁失效后写默认 AP 覆盖备份”的后果重新出现，故尚不能给出全部 P0–P4 闭环的 `GO`：

| 编号 | 关联项 | 建议级别 | 一句话结论 | 文件:行 |
|---|---|---|---|---|
| **V5-1** | R3-2 收尾缺陷 | **P2** | `bootcheck` 拿锁前只在 `:448` 检查过一次 `[ -e "$PENDING" ]`，在 `mkdir` 锁等待（最长 5s）结束后**没有重新检查 PENDING 是否仍存在**（`:462-475`）。若用户在 bootcheck 等锁期间执行 `confirm`（成功删掉 PENDING 并打印“已确认”），bootcheck 拿到锁后会读到空 `_seen`/`_nonce`、把 PENDING **重新创建成空 nonce 的新 PENDING** 并重新武装 timer；由于新 timer `_nonce=""`，循环里 `[ -n "$_nonce" ]` 永远为 false（无法提前退出），300s 后到达 `:513` `[ -z "$_nonce" ]` 分支**照样回退 AP 并重启**，等于 `confirm` 被取消后被悄悄撤销。同锁本身也会被 `confirm` 绕过 | `usr/sbin/x3-mode:448`、`:455-478`、`:506`、`:513` |
| **V5-2** | R3-1 收尾缺陷 | **P4**（并发误回退风险） | `restore_from_backup` 的 `mkdir /tmp/x3restore.lock` 等待 10 次（约 9s）后 **break 时没有检查是否持有锁**，继续不带锁执行恢复，且结束时 `:153` 无条件 `rmdir "$_lock"`（**删掉别人持有的锁**）以及 `:151` `rm -f /etc/config/.x3new.*`（通配符删掉别人刚暂存的所有 `.x3new.$other.*` 文件）。实测慢速 restore A（锁持有者）与后起 restore B（等锁超时闯入）并发时，B 把 A 的暂存文件全部删光，导致 A 的 restore 失败并回退到 `write_default_ap`，把备份原有的定制配置（如 `lan.dns='9.9.9.9'`）覆盖成默认 `192.168.1.1` | `usr/sbin/x3-mode:115-119`、`:151`、`:153` |
| **V5-3** | 边界自愈缺口（遗留极端） | **P4**（最后一道防线缺 1 行） | `_write_default_ap_raw` 在 `:187-189` 直接用 `>` 写 `/etc/config/network` 等种子文件，**缺少 `mkdir -p /etc/config`**。当处于最极端的“`/etc/config` 目录本身被 whiteout 抹掉（M6 #4 断电留下的状态）**且没有可用备份**（或备份也损坏）”时，写种子文件报 `can't create /etc/config/network: nonexistent directory` 失败。有备份时 `restore_from_backup` 的 `:120` 有 `mkdir -p` 能完全恢复（已验证）；只差无备份兜底这一条路 | `usr/sbin/x3-mode:183-189`（对比 `:120` 已有 `mkdir -p`） |

另外两个**非阻断的健壮性小注记（不计为未闭环，建议顺手修）**：
1. **`x3-ipv6` 复合双故障报错仍写“已回滚”**：`usr/sbin/x3-ipv6:206,210` 当 `apply prefer4` 失败、同时 `rollback_ra_to` 的 `commit dhcp` 也失败时，`:207` 仍会按 `_had_save=0` 删除 `RA_SAVE`，stderr 仍写“已回滚本次 RA 改动”，下次开机 S34 `x3-ipv6 on` 因 `RA_SAVE` 不在无法恢复本机 RA（停留在 `ra=disabled`）。这属于“恢复操作本身又遭遇存储写故障”的双故障极端，建议改为“只有 `rollback_ra_to` 成功才删 `RA_SAVE` 并宣称已回滚；若失败则保留 `RA_SAVE`、打印‘回滚失败，已保留 `RA_SAVE`’并提醒重启后再执行 `x3-ipv6 on` 前检查”，或在 `on` 流程对 `prefer4` 模式且缺 `RA_SAVE` 给出明确提示。同理 `on` 流程在 `leave` 成功删 `RA_SAVE` 后若 `apply on`（nft）失败，也会处于 `mode=prefer4` 但本机 `ra=server`（重启 S34 会自愈为 `prefer4` 并重新关本机 RA，影响可忽略，仅作记录）。
2. **`bootcheck` 锁的 5 秒超时后也是 `exit 0`（安全方向，正确）**：对比 V5-1，注意 bootcheck 在 `mkdir` 锁等满 5s 后走的是 `[ "$_lw" -ge 5 ] && exit 0`（放弃本次），这与 `restore_from_backup` 的 break 后“继续无锁执行”正好相反——`bootcheck` 的方向是安全的（大不了漏跑一个 timer，下次调用再补），只有 `:462` 读到不存在 PENDING 的问题需要补一行检查。

---

## 1. 复验文件指纹（会话开始与结束两次 sha256 一致）

| 文件（相对 `m6-rootfs`） | sha256 | 大小 (B) | 核对 |
|---|---|---|---|
| `usr/sbin/x3-mode` | `af2590ec8f59918500fff8d4fe59f8bed37693adf867d5e94dca6baa12064b7f` | 22108 | 与 lead 提供一致，`ash -n` rc=0 |
| `usr/sbin/x3-ipv6` | `3048c116fa03c1e2c71bbbb7aa2ebfd122902e7f9471683756837d838f0d258d` | 9836 | 与 lead 提供一致，`ash -n` rc=0 |
| `etc/init.d/x3-ipv6` | `db382c3ffb33a8325d70e01da2c29c627aebcb431f92915b05d0c08813f03669` | 672B 等价 | 未变（与 M6 #4 同 sha） |
| `etc/init.d/x3-wifi24` | `115240a030d448df78282f7dc9a591e75d91a5a783e04040fc7aa2dc19931708` | — | 未变 |
| `etc/hotplug.d/net/30-x3-flowtable` | `80d6a291bd44fa75c692e52bb3e3eb8727e725748e529e2b80d38425c71d7594` | — | 未变 |
| `etc/config/dhcp` / `15_odhcpd` / `90-x3-wed` / `99_x3_setup` | 均与 R3 完全相同 | — | 未改，无回归 |

**测试环境**：沿用我 R3 的 `/tmp/audit3_scripts_work/r3/ovlx_lib.sh`（`/etc` 挂真实 overlayfs、`userxattr` 模拟真机 JFFS2 可用 xattr、`redirect_dir` 默认 `nofollow`、每次“重启”新 `unshare -rmpf` 重新挂载并清 `/tmp`、`/var -> tmp`），仅额外加上与 lead `/tmp/m6plan/ovlx_lib_r4.sh` 相同的 `fake_boot_id` bind-mount（挂到 `/proc/sys/kernel/random/boot_id`，用于在同一宿主内核上区分不同“模拟启动”），已验证 bind 成功且无 `FAKE_BOOT_ID_BIND_FAILED`。被测 `x3-mode`/`x3-ipv6` 逐字节复制自 `m6-rootfs`（sha 如上，未改一字）。

---

## 2. R3 整改项逐项核销结果

| R3 项 | 原级别 | 本次复验结论 | 说明与证据 |
|---|---|---|---|
| **R3-1** overlayfs 原子恢复与缺目录自愈 | P1 | **主体闭环，残留 V5-2（P4 并发锁闯入）** | 见第 3 节详述。正常往返、逐文件替换中途硬断电、暂存期硬断电、`do_router` 恢复中途硬断电、cp/mv 故障回退、旧 M6 #4 遗留状态（2 行 PENDING、遗留 `.config.old/.new`、目录缺失）均**完美收敛**；缺备份但有 PENDING 时白化目录也能通过 `bootcheck` 触发恢复。**仅在并发抢锁超时的畸形场景（V5-2）以及无备份且目录本身缺失的极端兜底（V5-3）存在残留小问题。** |
| **R3-2** timer/confirm/bootcheck | P2 | **主场景全部闭环，残留 V5-1（P2 confirm 等锁竞态）** | C（`seen>=2` 5s 内 `confirm` 取消）、D（同 boot 重复/并发 `bootcheck` 不多计、下一次新 `boot_id` 才计为第二次启动并回退）、E（切换当次 boot `bootcheck` 不计数，回答你的①：符合预期）、F（PENDING 写回失败仍起 timer）、G（旧 2 行 PENDING 升级兼容）、H（`boot_id` 为空回退 `btime`）全部实测通过。仅 V5-1 的 `confirm` 与等锁 `bootcheck` 竞态未闭环。 |
| **R3-3** `x3-ipv6` 回滚准确性 | P4 | **原 R3-3 三个问题全部闭环** | 独立 fresh sandbox 逐项实测 A、B、C、C2、I、J、J2 全部符合预期（见第 5 节）。仅剩“nft 失败且回滚 commit 本身也失败”的**双故障**场景 stderr 文案与删 `RA_SAVE` 不彻底（非阻断注记，建议顺手改 3 行）。 |
| **R3-4** usage 含 `bootcheck` | P4 | **已闭环** | 改用 awk 输出首个非注释行之前的注释，实测 `--help` 完整输出 16 行注释（含 `x3-mode bootcheck ...`），不含 `set -e`，不依赖固定行号，rc=1。 |
| **R3-5** 失败分支清 UCI delta | P4 | **已闭环** | 实测两组失败路径：① `do_router` uci set 中途失败 + `restore` cp 失败 → `rc=1`、PENDING 保留、`reboot=NO`、`uci changes network/dhcp/firewall` **全部为空**，合并 UCI 读取 `192.168.1.13` 与 flash 完全一致；② `do_ap` restore 失败 + `write_default_ap` commit 失败 → `/tmp/.uci` 下残留 delta 文件大小均为 **0 字节**，`uci changes` 为 0 条，`uci get` 与 flash 一致（`results_r3_3_and_5.log` R3-5-A/B）。`do_router` 常规 7 组故障回归（`results_dorouter_matrix.log`）也全部 `net_ok=Y dhcp_ok=Y uci_changes=0 x3new=0`。 |

---

## 3. R3-1 详细复验（你的问题②与③）

### 3.1 通过的场景（核心修复已生效）

1. **正常多次恢复（T1，`b_norm`）**：`router` → `ap` → `ap --force`：两次 `ap` 均 `rc=0` 输出“已从备份恢复 AP 桥接配置”，13 个配置文件 sha 与基线完全一致，`x3new=0`、`.config.old/.config.new` 残留=0、重启次数符合预期。
2. **逐文件替换中途硬断电（宿主机 `SIGKILL` 整个命名空间）**（T2 重测，`b_cut_install_ok`）：
   - Boot1 `x3-mode router` 建立基线 AP 备份与 PENDING（`seen=0`）。
   - Boot2（新 `boot_id`）先 `/etc/rc.d/S99x3-mode boot`（`seen` 0→1），再 `x3-mode ap`；用 `mv` 包装器在关键文件 `firewall` 原子 rename **完成后** sleep，宿主机见标记立即 `SIGKILL`。
   - 断电后持久层检查：
     - `upper_etc/config` 仍为**真实目录（`is_dir=True`，绝不是 char 0:0 whiteout）**；
     - 已替换的 `network/dhcp/firewall` 均为备份的完整 AP 版（`lan` 段已是 AP 内容）；
     - 留下 10 个未安装的隐藏暂存文件 `.x3new.41.*`（放在 `/etc/config` 内对 UCI 配置读取无干扰——uci 只按包名打开 `/etc/config/<name>`，`uci show network` 等也只看对应文件，`network` 在 `x3-mode:234` 的 `br_dev` 等正常读取中未受干扰）；
     - 持久 `/root/x3-mode-pending` 保持 `nonce/1/B2_boot_id`。
   - Boot3（新 `boot_id`）`S99x3-mode boot`：`seen` 1→2，5s 后自动回退：`PENDING` 删除、`reboot` 被调用、`.x3new` 清零、13 个文件 sha 与基线完全一致（`SAME`）、`lan=192.168.1.13`、`ra=disabled`、`ignore=1`、files=13、无异常报错 logger。
3. **暂存阶段（cp 期间，尚未开始 rename）硬断电**（T3，`results_r3_1_tests.log` T3）：
   - 断电后持久层仅留有 3 个 `.x3new.11.*` 暂存文件，正式 `/etc/config/*` **13 个文件 sha 与原 router 配置 100% 一致**（完全没被触碰）。
   - 下次启动 `bootcheck`：`seen` 0→1，进入正常 300s 窗口（7s 后未重启、`lan=192.168.2.1` 仍为 router，符合“首次重启后仍给 300s 确认窗口”的设计）。
4. **`do_router` 失败恢复途中硬断电 + 计时到期收敛**（`results_dorouter_midrestore_cut.log`）：
   - 模拟 partial commit（network 已写入 router）+ `restore` 中 `network` 已恢复后断电：`/etc/config` 目录仍在、13 个文件都在、留下 12 个 `.x3new.*`。
   - 下次启动 `bootcheck` `seen` 0→1（给 300s 窗口），模拟 300s 计时到期后自动 `revert_to_ap_and_reboot`：`reboot=YES`、`PENDING=NO`、`x3new=0`、备份所有文件齐全、`lan=192.168.1.13`、`ra=disabled`。
   - 结论：**满足“部分文件已替换后断电，下次 bootcheck 重跑能收敛到完整备份”的验收标准**。
5. **故障注入回退（cp 失败、mv 第 2 个关键文件失败）**：
   - 注入 `cp` 写入 `.x3new.network` 失败：restore 返回 1（清理 `.x3new.*`），回退 `write_default_ap` 成功（`rc=0`、`lan=192.168.1.13`、4 个 `lan1..4` ports、`ignore=1`、`ra=disabled`、`x3new=0`、13 文件齐全并 `reboot`）。
   - 注入 `mv` 将 `dhcp` 重命名为 `/etc/config/dhcp` 时失败一次：同样干净回退到默认 AP 成功，`rc=0`、`wan` 已删、`ports=lan1 lan2 lan3 lan4`、`ignore=1`、`ra=disabled`、`x3new=0`、`PENDING` 已删并 `reboot`（这一次完全基于备份恢复路径失败后的正确兜底）。
6. **普通 AP 场景下 `write_default_ap` 无副作用（你的问题③）**（T7，`results_r3_1_tests.log`）：
   - 正常配置（已有 `network.loopback` 和无名 `config device` 桥 `br-lan`，无备份）跑 `x3-mode ap --force`：`devices` 数量保持 **1**，**不会**新建 `network.br_lan`（`br_lan_exists=NO`），`loopback` 保留，`ports` 写成 `lan1 lan2 lan3 lan4`（合并视图检查正确），13 个配置文件数量不变，`rc=0` 正常重启。
   - **极端缺文件场景**：把 `/etc/config/network`、`dhcp`、`firewall` 三个文件全删掉且无备份 → `write_default_ap` 通过种子文件 + `network.br_lan` 成功重建，`rc=0`、`network/dhcp/firewall` 均重建非空、`lan.ipaddr=192.168.1.13`、`lan.device='br-lan'`、`br_lan.name='br-lan'`、`br_lan.type='bridge'`、`ports=lan1..4`、`dhcp.lan.ignore=1`、`ra=disabled`、`reboot` 正常调用。
   - **跨版本老 M6 #4 遗留状态恢复**：用原版 `81b551a0` 的 `x3-mode` 跑 router 生成真实 2 行 PENDING 与 26,112B 备份 tar，然后删掉 `/etc/config` 并造 `.config.old.123/.config.new.123` 目录 → 换新 `x3-mode` 下次启动 `bootcheck`：300s（缩放模拟）后自动恢复成功，13 个文件全回来、`lan=192.168.1.13`、`PENDING` 删除、`reboot` 调用，**旧 `.config.old/.new` 也一并清成 0 个**（`results_whiteout_crossver.log`）。
   - 普通无备份兜底（非目录白化）本身完全没问题；**唯一边界**是 V5-3：当 `/etc/config` **目录本身**也缺失（上一轮 M6 #4 遗留白化目录）且**备份也不存在**时，`write_default_ap` 少了 `mkdir -p /etc/config` 导致最后兜底失败（P4）。补上这一行后，即使真机是从旧版 M6 #4 变砖状态恢复且备份已丢，也能完整自救。

### 3.2 V5-2 详情：`restore_from_backup` 锁超时后“裸奔”并清掉别人的锁与暂存文件

**位置**（`usr/sbin/x3-mode`）：
- `:113-119`：
  ```sh
  while ! mkdir "$_lock" 2>/dev/null; do
      _lw=$((_lw + 1))
      [ "$_lw" -ge 10 ] && break
      sleep 1
  done
  ```
  注意：循环以 `[ "$_lw" -ge 10 ] && break` 退出时**根本不知道有没有成功 `mkdir`**（没有 `_got_lock` 标志）。循环正常靠 `! mkdir` 失败结束（表示拿到了锁），而 `break` 退出表示**没拿到锁，超时放弃了**。
- `:151` `rm -f /etc/config/.x3new.* 2>/dev/null || true`：**通配符**匹配所有进程的 `.x3new.<pid>.*`。
- `:153` `rmdir "$_lock" 2>/dev/null || true`：即使锁不是自己创建的也删（普通目录不是自己的也能 rmdir）。

**实测复现**（`results_lock_race_and_bargein.log` 第一部分）：
- 场景：切到 router 后，`/root/x3-mode-backup.tar` 中 `lan.dns` 为定制的 `9.9.9.9`（而 `write_default_ap` 默认写的是 `192.168.1.1`——两者明确可区分）。
- 启动恢复进程 A（wrapper 让 A 在第一个关键文件 `mv` 前 sleep 13s，模拟慢速 flash IO），1s 后启动恢复进程 B。
- B 在 `:115` 等 `mkdir` 锁：第 1..9 次失败后第 10 次 `_lw` 达到 10 → `break` 跳出（约 t=10s 时 A 还在 sleep），B **在没有持有锁的情况下**继续执行：先 staged 自己的 `.x3new.<B>.*` 并 mv 替换，随后在 `:151` 执行 `rm -f /etc/config/.x3new.*` **把 A 刚 staged 好的所有 `.x3new.<A>.*` 文件删光**，并在 `:153` 删掉 A 的锁目录。
- A 在 t≈13s 醒来，继续 mv 自己已被删掉的 `.x3new.<A>.network` 失败 → `_rb_ok=0` → `restore_from_backup` 返回 1 → `do_ap` 走 `write_default_ap` 兜底。
- 实测最终输出：
  ```
  A rc=0 out=备份损坏或不可用，已写回默认 AP 桥接配置
  B rc=0 out=已从备份恢复 AP 桥接配置
  FINAL lan.ipaddr=192.168.1.13, lan.dns=192.168.1.1   <-- 备份里的 9.9.9.9 被兜底覆盖丢失!
  ```
  两个进程还各自调用了一次 `reboot`（A 返回 0 也 reboot）。
- 这是完全由整改代码自身的“锁超时仍执行”引入的逻辑缺陷（我在 R3 提建议时也只写了 `mkdir` 锁没有写超时策略，你补超时本是为了避免死锁，但超时分支的处理方式不正确）。一旦发生，B 抢在 A 前面完成并不意味着 A 应该失败去写默认配置。

**修复建议（二选一或组合，改动很小）**：
1. **超时拿不到锁就 `return 1`（与 `bootcheck` 的 5s 超时 `exit 0` 一致的安全方向）**，由调用方决定回退/报错，**绝不无锁修改 `/etc/config`**：
   - 用显式 `_got=0` 记录拿到锁：`mkdir "$_lock" 2>/dev/null && _got=1`（放在循环条件 `until mkdir ...; do` 后判断，或直接 `[ -d /proc/... ]` 不需要，最干净的是 POSIX 循环写法）：
     ```sh
     _got=0
     _lw=0
     while [ "$_lw" -lt 10 ]; do
         if mkdir "$_lock" 2>/dev/null; then _got=1; break; fi
         _lw=$((_lw + 1))
         sleep 1
     done
     if [ "$_got" = "0" ]; then
         rm -rf "$_tmp"
         return 1
     fi
     ```
   - 清理锁只在确实 `_got=1` 的分支执行（已保证上面提前 return，后续所有 `rmdir "$_lock"` 自然只属于持锁者）。
2. **清理暂存文件只清自己 PID 的**（顺手把通配改窄，安全卫生）：
   - 把 `:151` 和失败分支的 `rm -f /etc/config/.x3new.*` 改为 `rm -f "/etc/config/.x3new.$$."*`（只删 `$$` 自己的；若还想清理上次崩溃留下的孤儿暂存文件，只在**持有锁**的时候清理，或者按 `mv` 替换时直接忽略其他隐藏文件即可——`.x3new.` 以 `.` 开头，不会干扰 UCI）。注意：仅在持锁期间清理其他残留 `.x3new.*` 才是安全的。
3. 如果担心 `/tmp/x3restore.lock` 因上次 `kill -9` 残留：因为锁目录在 `/tmp`（tmpfs）中，**正常重启会自动清空**；单次启动内进程死亡若怕残留，可在 `bootcheck` 锁中一并把锁放在 `/tmp`，并选择“超时返回失败让下一次 `bootcheck`/人工重试”而不是闯入。这样既不互踩，也不会死锁。

---

## 4. R3-2 详细复验（你的问题①、④，以及 V5-1）

### 4.1 通过的场景（实测证据，`results_timer_tests.log`）

1. **C 场景（`seen>=2` 5s 内 `confirm` 取消）**（跨 3 个不同 `fake_boot_id` 的独立 boot 命名空间、走真 `/etc/rc.d/S99x3-mode boot`）：
   - Boot2 后 PENDING `[nonce/1/bid2]`。
   - Boot3 `S99x3-mode boot` → `seen` 变 2，`/var/run/x3-mode-timer.pid` = **38**，实测 **`/proc/38` 存在（`YES`）**，`cmdline=/bin/sh /usr/sbin/x3-mode bootcheck`（`$$` 问题已修好，`seen=1` 分支同样实测 pidfile 对应存活 PID）。
   - `t=1s` 执行 `x3-mode confirm`：输出“已确认（取消自动回退）”，`rc=0`，**timer 进程 `/proc/38` 被立即杀掉（confirm 后 `/proc/38` 为 `NO`）**，pidfile 删除，PENDING 删除。
   - `t=7.3s` 观察：`lan=192.168.2.1`（仍是 router）、`reboot.log` 为空（`NONE`）、`PENDING` 不存在。
   - 回答你的④：`kill_pending_timer` 现在的 `[ -d /proc/$pid ] && cmdline grep x3-mode` + `kill` **足够用**（pidfile 写的已经是正确的 `$!` 子 shell PID，且 timer 不再自行 `rm` pidfile，避免误删新 timer 的 pidfile）。补充一点非阻断说明：`kill` 后 timer 子进程里的 `sleep 5` 可能会成为孤儿 sleep 再睡几秒（实测确认时有 1 个 `sleep 5` 短暂残留至到期），但**父 timer 子 shell 已被杀掉，醒来后没有任何进程会调 `revert`**，所以安全、无需额外 `pkill` 或长时间等待。
2. **D 场景（同一启动内重复 `bootcheck` 不多计）**：
   - Boot2（新 `boot_id`）第 1 次 `bootcheck` → `PENDING` 变为 `[nonce/1/bid2]`；0.3s 后第 2 次 `bootcheck` → `PENDING` **仍为 `[nonce/1/bid2]`（`seen` 没变 2）**，timer 只有 **1** 个；6.5s 后 `lan` 仍为 `192.168.2.1`、`reboot=NONE`。
   - 并发同时启动 2 个 `bootcheck`（`b_D2_concurrent`）：两个都 `rc=0`，最终 `PENDING` 也是 `[nonce/1/boot_id]`、`timer procs=1`，6.5s 后无回退。
   - **下一次真正启动（新 `boot_id`）**：`bootcheck` 把 `seen` 1→2，`PENDING` 写入新 `boot_id`，5s 后准时回退 AP（`lan=192.168.1.13`）、删 PENDING、执行 `reboot`，logger 正确记录 `another reboot while mode unconfirmed; reverting immediately`。
3. **E 场景（切换当次 boot 调用 `bootcheck`）**（回答你的①：`make_pending` 写入当前 `boot_id` 的语义**完全符合预期，我认可**）：
   - `x3-mode router` 刚写完 `PENDING=[nonce/0/boot_id_of_switch]` 后（比如管理员切换脚本未退出前手工先跑一次 `bootcheck`），调用 `bootcheck`：`rc=0`，`seen` 保持 **0**，**不起 timer**；真机重启（新 `boot_id`）后第一次 `bootcheck` 才把 `seen` 变为 **1** 并启动 300s timer。
   - 这正是我们期望的“按内核启动次数计数”：切换当次启动是“发起切换的那次启动”，不应算作“重启后第 1 次未确认启动”；真机每次内核启动 `/proc/sys/kernel/random/boot_id` 都不同（内核 `/proc/sys/kernel/random/boot_id` 每次启动由随机 UUID 生成）。
   - 同理 fallback `btime`（内核 `timekeeping.c` 的 `offs_real - offs_boot` 在时钟跳变 `__timekeeping_inject_offset` 时同步平移，所以 `/proc/stat btime` 对 NTP 校时也不敏感）也安全；而且只是 `boot_id` 读不到的兜底。
4. **F 场景（PENDING 写回失败不吞 timer，R3 的 `:384 set -e` 中止问题）**：
   - 注入 `mv` 到 `$PENDING` 失败：`bootcheck` **rc=0**（正常完成，不再被 `set -e` 中断），logger 写入 `warning: could not persist PENDING seen/boot_id; timer still armed (seen=1)`，**timer 子 shell 正常启动（1 个）**。
5. **G 场景（从 M6 #4 升级的 2 行旧 PENDING）**：
   - 旧格式 `nonce\n1\n`（无第 3 行 `boot_id`）：`_sbid` 为空 → 不触发同 boot 去重 → 首次在新代码开机时 `seen` 1→2 并补上第 3 行当前 `boot_id` → 5s 后回退（若旧文件 `seen` 是 0 则给满 300s，合理）。
6. **首启 300 轮窗口到期回退（`seen=0→1`）**：此前 R3 已验证 60 轮循环结束时自动回退；本次断电重入测试（T3 前段 + `results_dorouter_midrestore_cut.log` 后段）再次验证到期收敛正常。

### 4.2 V5-1 详情：`confirm` 发生在 `bootcheck` 等待 `mkdir` 锁期间时，PENDING 被重新创建并最终仍回退

**根因**：
- `:448` 只在 `bootcheck` 函数入口检查一次 `[ -e "$PENDING" ] || exit 0`。
- `:455-461` 随后尝试获取 `mkdir /tmp/x3-bootcheck.lock` 锁，最多循环等待 5×`sleep 1`（约 4s）。
- `confirm`（`:529-533`）**没有参与这个锁**，直接 `kill_pending_timer` + `rm -f "$PENDING"`。
- 若时序如下：用户（或脚本）执行 `bootcheck`（如开机 S99 启动瞬间、后台脚本触发、或手动并发触发），而 `/tmp/x3-bootcheck.lock` 恰好已被**另一个正在执行中的 `bootcheck`** 持有（例如两个并发 `bootcheck`，第一个持锁写盘/启动 timer 只需几毫秒，锁很快就释放，**正常情况很难撞上**；但第二个 `bootcheck` 若在另一个持锁进程被慢 I/O 拖住——例如 overlay/闪存写慢导致 `:475` `mv` 卡住 1~4s——就会等锁）。这时用户在等待窗内执行 `confirm`：
  1. `confirm` 删掉了 PENDING（当前也没 timer pidfile 或杀掉 timer），打印“已确认”。
  2. 等锁的 `bootcheck` 拿到锁后**没有重查 PENDING 是否存在**，直接读 `sed -n '2p' "$PENDING"`（文件已没了，得到 `_seen=""`）、`_nonce=""`、`_sbid=""`。
  3. `_seen` 空被归一化为 0，随后 +1 变成 1，**把 PENDING 重新写入一个 `nonce` 为空行的新文件**（`\n1\n<当前boot_id>`）。
  4. 接着启动新 timer，`_nonce` 为 `""`。进入 `seen=1` 循环：每轮 `[ -e "$PENDING" ]` 都为真（因为第 3 步把它重建了），而 `if [ -n "$_nonce" ]` 因为 `_nonce` 为空恒为假，**永远跳不出循环**；60 轮跑完后到 `:513` `if [ -z "$_nonce" ]` 为真 → `logger "new mode not confirmed within 5 min; reverting"` → `revert_to_ap_and_reboot` → **回退 AP 并重启**。
  5. 即使 `seen` 原值非 0（例如原 `_seen` 非 0 不受影响，但此路 `_seen` 因 PENDING 被删已变空），这条“空 nonce”路径是**无条件不可取消**的：因为 `confirm` 已经执行过了，之后再次执行 `confirm` 删掉这个新 PENDING 才能让循环退出。

**实测复现**（日志文件：`/tmp/audit3_scripts_work/r4/results_confirm_lock_race_clean.log`，注意：在该测试目录中 `sleep 5` 通过包装器缩放到 `0.05s` 以快速模拟 300s 超时，真实逻辑原封未动）：
- 前置：真实 `x3-mode router` 切换进入 router 模式（`lan=192.168.2.1`），`PENDING` 为 `(raceNonceReal, 1, 上次boot_id)`（表示这是切到 router 后的下一次启动窗口）。
- 模拟锁被另一个进程持有：外部先 `mkdir /tmp/x3-bootcheck.lock`，启动本测试的 `bootcheck` 后台运行，确认它已进入 `sleep 1` 等待锁。
- `t=0.4s` 执行 `x3-mode confirm` → 打印“已确认（取消自动回退）”，PENDING 变为 `NO`、pidfile `NO`。
- `rmdir` 释放锁。`t=2.5s` 查看：
  - `PENDING exists? YES, content=[/1/nx0002-0000-0000-0000-000000000002/]`（第一行 nonce 为空！）
  - 新的 timer 子 shell（PID 51）正在运行。
- 计时器到期后（缩放后约 3s，真实时间 300s）：
  ```
  FINAL: lan=192.168.1.13, reboot=YES, PENDING=NO
  logger: logger -t x3-mode new mode not confirmed within 5 min; reverting
  ```
  用户在窗口内明确执行了 `confirm` 并得到成功提示，几分钟后配置仍被回滚并重启。

**修复建议（3 行即可同时堵住 V5-1 和空 nonce 隐患）**：
1. 在 `bootcheck` 拿到锁之后**立刻重新检查 PENDING 存在**（在 `:462` 读取 `_seen` 之前加一行）：
   ```sh
   [ -e "$PENDING" ] || { rmdir "$_lock" 2>/dev/null || true; exit 0; }
   ```
2. **拒绝空 nonce 启动或参与回退**：读取 `_nonce` 后加一行守卫：
   ```sh
   [ -n "$_nonce" ] || { rmdir "$_lock" 2>/dev/null || true; exit 0; }
   ```
   （合法 `make_pending` 永远写入非空 UUID nonce；空 nonce 只可能来自外部损坏或 PENDING 被并发删除后的误读，绝不应该为它启动一个“永不取消直到 300s 必回退”的 timer。）
3. 可选再加固 `confirm`（提升一致性）：`confirm` 中也在 `kill_pending_timer` 前后各执行一次 `rm -f "$PENDING"`，或在删 PENDING 前后检查并顺手 `rmdir /tmp/x3-bootcheck.lock` 不需要——只要上面第 1、2 行守卫加上，即使 `confirm` 在持锁者写回后再删 PENDING，循环里的 `[ -e "$PENDING" ]` 也会在下一次检查（≤5s）退出，不会回退。

---

## 5. R3-3 与 R3-5 逐项复验详情

### 5.1 `x3-ipv6`（R3-3）独立 fresh sandbox 结果（`results_r3_3_and_5.log`）

| 用例 | 前置状态 | 注入故障 | 实测结果 | 判定 |
|---|---|---|---|---|
| **A**（原 Case A） | router `mode=on`、`ra=server/v6=server`、无 `RA_SAVE` | `nft` batch 失败 | `rc=1`、`mode=on`、`ra=server`、`v6=server`、`RA_SAVE` 已删除（gone）、nft 表 absent | 通过 |
| **B**（原 Case B 陈旧 `RA_SAVE`） | router `mode=on`、当前 `ra=server/v6=server`，预置陈旧 `RA_SAVE=ra=relay/v6=server` | `nft` batch 失败 | `rc=1`、`mode=on`、当前 `ra` **恢复为 `server`**（不再错误回滚成 relay！）、`RA_SAVE` 原样保留内容仍为 `ra=relay/v6=server`、nft 表 absent | 通过 |
| **C**（`write_mode` 失败） | router `mode=on`、`ra=server/v6=server`、无 `RA_SAVE` | `mv` 写 `/etc/x3-ipv6.mode.tmp` 失败 | `rc=1`、`mode=on`、`ra=server`、`v6=server`、`RA_SAVE` gone、nft 表 **absent**（`apply on` 清理了 `destroy table`）、stderr 明确写“写 /etc/x3-ipv6.mode 失败（已回滚本次 nft/RA 改动；mode 仍为 on）” | 通过 |
| **C2**（`write_mode` 失败 + 陈旧 `RA_SAVE`） | 同 C，但预置陈旧 `RA_SAVE` | `mv` 写 `.mode.tmp` 失败 | `rc=1`、`ra=server/v6=server` 正确恢复为本次进入前值、陈旧 `RA_SAVE` 原样保留、nft absent | 通过 |
| **I**（正常周期） | router `mode=on` | 无 | `prefer4`：`rc=0`、`mode=prefer4`、`ra=disabled`、写入 `RA_SAVE`、`nft PRESENT`；随后 `on`：`rc=0`、`mode=on`、`ra=server` 恢复、`RA_SAVE` 删除、`nft absent` | 通过 |
| **J**（`enter` commit 失败，无原 `RA_SAVE`） | router `mode=on`、无 `RA_SAVE` | `uci commit` 全部失败 | `rc=1`、`mode=on`、`ra=server` 未变、新建的 `RA_SAVE` 已被清理（gone）、nft 未创建 | 通过 |
| **J2**（`enter` commit 失败，有原 `RA_SAVE`） | router `mode=on`、预置 `RA_SAVE` | `uci commit` 失败 | `rc=1`、`ra=server` 未变、原 `RA_SAVE` 内容保持 `ra=relay/v6=server` 未被删 | 通过 |

仅剩上述“**nft 失败 + 回滚 commit 本身也失败**”的**双重连续故障**下，`rollback_ra_to || true` 失败仍删 `RA_SAVE` 且 stderr 报“已回滚”的小注记（非阻断，见第 0 节注记 1）。

### 5.2 `do_router` 7 组常规回归矩阵（新代码，`results_dorouter_matrix.log`）

在 7 个全新独立沙箱分别运行未修改的 `x3-mode router`（注入 `network.wan.proto` set 失败、`network.lan.ipaddr` set 失败、`dhcp.lan.ignore` set 失败、network partial commit 失败、network commit 成功但 dhcp commit 失败、无 wan zone、无 wan zone 且原 firewall input 为 ACCEPT 但需精确比对）：
- 结果 **7/7 完全一致**：`rc=1`、`reboot=NO`、`PENDING` 已正确清除（apply 失败已回滚成功）、`network` 与 `dhcp` 文件 sha **与切换前逐字节一致（`net_ok=Y dhcp_ok=Y`）**、`lan=192.168.1.13`、`x3new=0` 残留、`uci_changes=0`。
- `ash -n`：`usr/sbin/x3-mode` 与 `usr/sbin/x3-ipv6` 均 `rc=0`。

---

## 6. Lead 五个问题明确回答汇总

1. **① `boot_id` 去重语义是否符合“按真实内核启动计数”期望（尤其 `make_pending` 写入当前 `boot_id` 使切换当次 boot 内 `bootcheck` 不计数）？**
   - **符合，我认可这一设计。** 切换当次 boot 是发起变更的那次启动，确实还没“重启过”；重启后 `boot_id` 必然变化，`seen` 0→1 给完整 300s 窗口；第二次重启 `seen` 1→2 立即回退。我实测了同 boot 串行重复、同 boot 并发重复、切换当次 boot 调用、下一启动计数，均完全正确。`btime` fallback 经内核源码确认（`offs_real - offs_boot` 同步偏移）不受 NTP 校时跳变影响。旧的 2 行 PENDING 升级路径也验证通过。
   - 唯一的洞不在 `boot_id` 语义，而在 V5-1 的**拿锁后不重查 PENDING 是否存在**导致 `confirm` 删除后被重建空 nonce PENDING。
2. **② `restore_from_backup` 逐文件 rename + 中途失败/断电重入是否满足 R3-1 验收（部分文件已替换后断电，下次 `bootcheck` 重跑能收敛到完整备份）？**
   - **核心机制满足验收。** 我在关键文件替换中途做硬断电，持久层 `/etc/config` 目录完好（无 whiteout）、部分文件新部分文件旧、剩余 `.x3new.*` 不影响目录存在性；下次启动 `bootcheck` 自动重跑后收敛到备份 13/13 sha 完全一致，并清理旧 `.config.old/.new` 历史残留。
   - 但整改代码在**并发锁超时分支**存在 V5-2（等锁超时后裸奔执行 + 删他人锁 + 通配删他人 `.x3new.*`），实测会把并发恢复的一方逼到 fallback 默认 AP 而丢失定制配置，属于整改实现自己引入的小 bug，改掉超时分支“返回 1 不裸奔”即可彻底闭环（锁本身在 `/tmp` tmpfs，重启自清，不会永久死锁）。
3. **③ `write_default_ap` 缺 network 种子文件 + `br_lan` 创建是否在非极端场景引入副作用？**
   - **非极端场景无副作用（已实测）。** 正常配置下 `_dev` 非空，走的是 `:131-132` 或 `br_dev` 分支，**不会**新建 `network.br_lan`（实测设备段仍为 1 个），`loopback` 与无名 device 段原样保留。种子文件也只有 `[ -s ... ] ||` 为假（文件存在且非空）时才不写，不会碰已有配置。
   - 建议补 1 行 `mkdir -p /etc/config 2>/dev/null || return 1`（放在 `:187` 之前）堵住 V5-3（旧 M6 #4 断电已把 `/etc/config` 目录白化掉 + 无备份时兜底写文件报 `nonexistent directory`）。
4. **④ `kill_pending_timer` 依赖 `$!` pidfile 是否还需额外校验/等待？**
   - **当前实现足够，不需要额外等待。** 实测 pidfile 对应 `/proc/<pid>` 存活且 cmdline 含 `x3-mode`；`kill` 后 timer 主循环 shell 立即死亡，`confirm` 同时删掉 PENDING 与 pidfile。被留下的 `sleep 5` 孤儿进程几秒后自己退出，没有任何后续动作。timer 内不再 `rm -f "$TIMER_PIDFILE"` 也避免了旧 timer 退出时误删新 timer pidfile，改动正确。
5. **⑤ 是否还有任何 P0–P4 未闭环？**
   - 有：**V5-1（P2，`bootcheck` 拿锁后未重查 PENDING + 空 nonce 重武装 timer，导致 `confirm` 后仍回退重启）**，以及两个 **P4 小问题（V5-2 恢复锁超时裸奔删他人锁/暂存文件；V5-3 `_write_default_ap_raw` 缺 `mkdir -p /etc/config`）**。
   - 其余全部 R3 问题（R3-3、R3-4、R3-5，以及 R3-1、R3-2 的核心验收目标）均已闭环。修掉以上 3 处（合计约 10 行改动）即可转 `VERDICT: GO`。

---

## 7. 建议的最小补丁清单（供 lead 直接参考，改完我可立即快速回归）

1. `usr/sbin/x3-mode` `bootcheck()`（`:455-465` 区域）：
   - 拿到锁 `rmdir "$_lock"` 之前，在读取 PENDING 前加：
     ```sh
     [ -e "$PENDING" ] || { rmdir "$_lock" 2>/dev/null || true; exit 0; }
     ```
   - 读完 `_nonce` 后（`:464` 之后）加：
     ```sh
     [ -n "$_nonce" ] || { rmdir "$_lock" 2>/dev/null || true; exit 0; }
     ```
2. `usr/sbin/x3-mode` `restore_from_backup()`（`:114-119`、`:151`）：
   - 把等锁循环改为显式成功标志 `_got=0`，`mkdir "$_lock"` 成功才 `_got=1` 并 `break`；10 次都没拿到则 `rm -rf "$_tmp"; return 1`（**不执行恢复，不删锁，不碰 `/etc/config`**）。
   - `:151` 的 `rm -f /etc/config/.x3new.*` 改为 `rm -f /etc/config/.x3new.$$.*`（只清自己 PID 的；若想清理其他历史孤儿 `.x3new`，只在确认持锁时清）。正常结束时保留 `rmdir "$_lock"`（因为已保证持锁）。
3. `usr/sbin/x3-mode` `_write_default_ap_raw()`（`:187` 前）：
   - 加一行：`mkdir -p /etc/config 2>/dev/null || return 1`。
4. （建议顺手，非阻断）`usr/sbin/x3-ipv6:205-211` 与 `:216-222`：
   - 只有 `rollback_ra_to` 返回 0 时才 `rm -f "$RA_SAVE"`（`_had_save=0` 条件下）并在 stderr 中写“已回滚”；若 `rollback_ra_to` 失败则保留本次新建的 `RA_SAVE`（这样 `on` 流程和后续手工 `x3-ipv6 on` 仍能用 `router_prefer4_leave` 恢复 RA），stderr/logger 如实写“回滚 RA 失败，已保留 `RA_SAVE`，可稍后执行 `x3-ipv6 on` 重试”。同理 `:239` `apply on` 失败发生在 `leave` 成功之后时，可在 stderr 提示“本机 RA 已恢复，nft 清理失败，重试 `x3-ipv6 on` 或重启即可”（可不强制改）。

**修复后的回归重点（无需真机破坏性注入）**：用我现成的沙箱脚本只需改参数即可 2 分钟内复跑：
- V5-1 复现脚本（确认等锁时 `confirm` 后 PENDING 不再被重建、timer 不再重启）：`/tmp/audit3_scripts_work/r4/b_race_nox_clean`。
- V5-2 复现脚本（并发慢 A + 快 B，A 不再被删暂存文件或回退到默认 AP）：`/tmp/audit3_scripts_work/r4/b_ev_barge`。
- V5-3 复现脚本（删掉 `/etc/config` 目录 + 无备份 `x3-mode ap --force` 成功 rc=0 并重建网络）：`results_whiteout_crossver.log` 第 2 段对应沙箱。
- 快速回归 `run_timer_tests.py`、`run_r3_3_and_5.py`、`run_dorouter_matrix.py` 全绿后即可放行。

---

## 8. 关键证据日志索引（`/tmp/audit3_scripts_work/r4/`）

- `results_timer_tests.log`：C/D/D2/E/F/G/H 与 usage 全量实测输出。
- `results_confirm_lock_race_clean.log`：**V5-1** 干净复现（无 `sh -x`、精确交错、PENDING 重建为 `/1/...` 并回退到 `192.168.1.13` 且 `reboot=YES`）。
- `results_r3_1_tests.log` + 重测修正记录（正确 `mv -f` wrapper 后的 `b_cut_install_ok`、`b_mv_fail2` 输出，关键结论已录入第 3 节）。
- `results_dorouter_midrestore_cut.log`：`do_router` 恢复中途断电后重入与计时到期收敛验证。
- `results_whiteout_crossver.log`：whiteout 目录有备份恢复成功、无备份 V5-3 失败、真实 M6 #4 旧状态跨版本恢复成功。
- `results_lock_race_and_bargein.log`：**V5-2** 并发慢 A 快 B 锁超时裸奔导致定制 `lan.dns` 被默认 AP 覆盖的实测输出。
- `results_r3_3_and_5.log`：`x3-ipv6` R3-3（A/B/C/C2/I/J/J2）与 R3-5-A/B 及锁超时验证。
- `results_dorouter_matrix.log`：7 组 fresh sandbox `do_router` 故障回归矩阵。

`VERDICT: NO-GO`
