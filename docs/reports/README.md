# 雷神 X3（SR3101FA / EN7523）逆向与 OpenWrt 移植 —— 文档索引 & 审核状态

> 本文件为**文档索引与当前审核状态**（更新到 **M6 #5**，2027-01-02）。工作区路径 `x3-owrt/reports/`；发布产物在 `x3-owrt/out/` 与 `x3-owrt/release/`；公开仓对应 `docs/reports/`、`release/`（见 `docs/SANITIZATION.md`）。

## 未导出与私有文件说明
- **工作区 / 私有归档**：包含完整 `out/`（含 `KernelB.pad`/`RootfsB.pad`/`flag-*.bin`）、`release/{M3l,M4,M5,M6}/`、`out-m5-20270102/`、`out-m4-20270102/` 等快照、`raw/` 原始 dump、`m5_aux/`、以及含敏感/门禁样例的内部报告。
- **公开仓库**：只含源码、补丁、脚本、文档与 `release/{M3l,M4,M5,M6}/{README.md,SHA256SUMS.txt}`，**不含 `.pad`/`flag` 二进制、`raw/` 原始数据、SSH 私钥**。
- **仅私有归档、不随公开仓分发的报告（共 3 份）**：`audit_m4_round2_docs.md`、`audit_m4_round3.md`、`m6_audit_round1_docs.md`——正文引用脱敏门禁样例串/含元描述，二次脱敏会破坏其原文语境，故保留在私有归档；公开仓中其他文档引用它们处已注明“仅私有归档/未导出”。其余报告（含 `audit_m3h_*`、`audit_m3i_r2_*`、`audit_m3i_r3_docs`、`audit_m3j_round1`、`m6_audit_round2_*`、`m6_audit_round3_*`）均随公开仓 `docs/reports/` 导出（经新脱敏器与门禁验证）。

## 0. M6 #5（2027-01-02 19:2x 刷入验证 — 当前运行）
- 当前固件 = **M6 #5 终版**（Round-3 五路复审剩余问题全量整改）：five `0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742`；`postcheck 41/41`；`x3-offloadd` **v6.6** `1898d5b1376f6def37c54e42e99223d2fe0b53ce60655e1fde4633786f63fe74`（103,560B；源 `621b4030…` 66,401B；conf `748f17fe…`）；`x3-ipv6` `502ef7c5…`（10,720B）；`x3-mode` `e2cbfd3e…`（23,045B）；`Image` 14,778,880B `9f9e6e66…`（6.18.64 `#50`）；`root.squashfs` 6,117,186B `f9b6b5f7…`（946 文件）；`m6-kernel.patch` 81,656B `b5c323da…`（1084+/254-）；`KernelB.bin` 4,541,008B `f7f4a29f…`/pad `0db99339…`；`RootfsB.bin` 6,118,070B `07f35d73…`/pad `b8449de3…`。
- **本轮整改（Round-3 剩余项）**：内核 R3-1 stats 非 7523 计数条件（`hash != 0xffff`）+ idle 与 hash/state 同锁内快照；R3-2 7523 `insert_entry` 单次解析 tuple + 前置 candidate 过滤（`find_pending_flow_by_tuple`/`find_bound_flow(&tuple)`，`neg_scan` 注释改准 50/s）；R3-3 `flush_owner` OOM 走非分配循环兜底（不提前 return），删除死包装函数；守护 v6.6：`ap_miss/merged_miss[MAX_APS]`、grace/dump-fail 两遍合并（fresh 永远优先，与 `iw` 顺序无关）、pref 冲突识别含目标 tc 的 `Invalid argument`/`does not match`（排除无 qdisc）并跳过 20s/全占退避 10s、`--help` 锁前、`prefs[16]`、cleanup 先 qdisc del、写盘失败仍起 timer 等；脚本 R3-1 逐文件同目录原子恢复（不再 `mv /etc/config` 目录，避免 overlayfs EXDEV 白化）、R3-2 timer `$!` pidfile + `boot_id` per-boot 去重 + 拿锁后复查 PENDING/nonce + `seen>=2` 守卫、R3-3 prefer4 按本次前值回滚 RA 且双故障保留 RA_SAVE、R3-4 awk usage、R3-5 失败清 uci delta、恢复锁超时不裸奔/白化目录重建；公开仓深度脱敏与工具修复；归档/文档一致。
- **质量流程**：Round-1 五路深审（121 项）→ 全修 M6 #1–#3 → **Round-2 五位新独立复审员**（kernel/daemon/scripts/repo/archive）→ 全量整改 M6 #4 → **Round-3 原复审员逐项复验**：kernel（GO）、daemon（v6.6 GO）、scripts（R3 两轮整改后 GO）、repo/archive（整改后复验，最终结论见 §28.7）；M6 #5 上机实测见 `raw/m6_5_verify.txt`、`flash_exec_log.md`（M6 #5 节）、`M3_acceptance §28.6`。
- **Round-3 报告**（共 **12 份**，全部随公开仓导出）：`m6_audit_round3_kernel.md`、`m6_audit_round3_kernel_recheck.md`、`m6_audit_round3_daemon.md`、`m6_audit_round3_daemon_recheck.md`、`m6_audit_round3_daemon_final_recheck.md`、`m6_audit_round3_scripts.md`、`m6_audit_round3_scripts_recheck.md`、`m6_audit_round3_scripts_final_recheck.md`、`m6_audit_round3_repo.md`、`m6_audit_round3_repo_final_recheck.md`、`m6_audit_round3_archive.md`、`m6_audit_round3_archive_final_recheck.md`。各文件结论以其内签署的 `VERDICT` 为准（kernel/daemon/scripts 已有签署 GO 的复验报告）。
- **上机实测（M6 #5）**：`postcheck 41/41`；`x3-offloadd 6.6`（`--help` 在守护持锁运行时也可输出，rc=0）；AP 下载流 daemon tc `handle 0x100+`（含 IPv6），`fw4 reload` 后规则保持；路由模式 NAT `-R -P1` 923/922、`-P4` 933/925 Mbps 0 retr，PPE `BND IPv4 5T` 双向 8 条 5201 流；UDP 单向 300M 0.0037% loss，停流后 conntrack timeout→0→GONE 自动回收；`x3-ipv6 prefer4`→reboot 后 `mode=prefer4 rules=4 topo=router`、`x3-ipv6 on` 恢复 `ra/dhcpv6=server` 并清 RA_SAVE；`x3-mode router --wan-admin`→PENDING 3 行(nonce/seen/boot_id)+timer pidfile 存活→`confirm` 清除；`x3-mode ap --force` 逐文件原子恢复成功（无 `.x3new`/旧残留、wireless flash sha 不变、`/root` 清空）；**真实互联网 IPv4 多流（curl -4，8 流，mirrors.bfsu.edu.cn）：AP 模式 per-sec 均 986 / 稳态 980 Mbps，路由模式 939 / 972 Mbps（逐秒峰值 1010–1045）**；全球网测 App 经 X3 为 614–666 Mbps（光猫 WiFi 直连用户实测 1200），已定位为 X3 `lan4=1000M` 物理上行上限 + App 8 条窗口受限 TCP 流在 X3 WiFi6 多一跳 RTT（约 +8ms）下的特性，非服务器/非 offload 故障（详见 §28.6 与 `raw/m6_5_verify.txt`）。

## 0.1 M5（历史，2027-01-02 03:4x 终版，已被 M6 取代）
- five `0x456890,0x6d5c,0x44f7bf,0xcc,0x5ce1ee`；单流 TCP 默认硬件卸载 + 抗抖动守卫；单流/UDP“限制”根因纠正；内核同 M4 #4。快照：`out-m5-20270102/`、`release/M5/`。
- 关键结论：`§26`（M5 验收）、`§27`（路由模式 NAT offload 实测可用，纠正旧“不支持”结论）；审核 `m5_audit_code_round1.md` → `m5_audit_code_round1_recheck.md`（GO）。

## 0.2 M4 / M3 系列（历史快照）
- M4：five `0x456f04,0x6d5c,0x44fe32,0xcc,0x5ce232`（IPv6 硬件 offload 突破 + keepalive/RA 修复）；M3l：five `0x454560,0x6d5c,0x44d48f,0xcc,0x5cd836`。详见 `M3_acceptance.md §24/§25`、`release/M4/`、`release/M3l/`。

## 1. 文档（按阅读顺序）
| 文档 | 内容 |
|---|---|
| `M3_acceptance.md` | **验收总表**：§28.6=M6 #5（Round-3 剩余整改与实测）、§28.7=Round-3 复验与最终冻结记录，§28.5=M6 #4 历史、§28.1–28.4=Round-1 整改与 M6 #1–#3 历史，§27/§26=M5，§25=M4，§24=M3l，更早为历史 |
| `../BACKUP.md` | **备份/恢复/重建**：OpenWrt 与原厂两种 mtd 编号视图、精确物理偏移、回退原厂、占位口令说明、从源码重建与打包 |
| `../TESTING.md` | **回归测试清单**：默认门控/守卫/冷却自动解锁、clsact/flock/ipv6 开关、路由模式、M6 #5 手动项（含互联网多流测速与 lan4 1G 上限说明） |
| `CHANGELOG.md` | 版本顺序表（M2…M5→M6 #1–#5，five 与主题）与各版本说明 |
| `../UPGRADE.md` | 换 OpenWrt 基线时补丁/rootfs 文件面与重合并步骤 |
| `flash_exec_log.md` | 上机刷写日志（M6 #5 / M6 #4 / M6 #3 / M5 / M4…） |
| `../RE_X3.md`（公开仓 `docs/RE_X3.md`） | 逆向档案（§24=M6 #5 补遗，§23=M6 #4，§22=M6，§21/§20=M5/M4） |
| `flash_plan.md` | 刷写 runbook（历史方案，参数以当前 `../BACKUP.md` 与脚本为准） |

## 2. 当前产物（工作区 `x3-owrt/out/` = **M6 #5**，2027-01-02 19:2x 刷入验证）
- `KernelB.bin` 4,541,008B sha `f7f4a29f…` / `KernelB.pad` sha `0db99339…`（5,242,880B）；`RootfsB.bin` 6,118,070B sha `07f35d73…` / `RootfsB.pad` sha `b8449de3…`（29,360,128B）；`flag-A.bin`/`flag-B.bin` 512B；`verify.log`（`RESULT: PASS`）。
- `out/build/`：`root.squashfs` 6,117,186B `f9b6b5f7…`（946 文件）、`Image` 14,778,880B `9f9e6e66…`、`m6-kernel.patch` 81,656B `b5c323da…`、当前 rootfs 自定义脚本快照（x3-offloadd v6.6/源/conf、x3-ipv6、x3-mode、x3-ipv6.init、x3-wifi24.init、x3-bridge-ra.init、x3-mode.init、x3-offloadd.init、dhcp.config、firewall.config、30-x3-flowtable.hotplug）、`build-m6.log`、`mksquashfs-m6.log`、`SHA256SUMS.txt`。
- 发布镜像：私有 `release/M6/`（pad/flag/README/SHA256SUMS）；`tools/x3_verify_release.py` **OK - 0 issues**（默认检查 `out/` 与 `release/M6/`，默认 five = 0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742）。
- 快照保留：`out-m5-20270102/`、`out-m4-20270102/`、`release/M5/`、`release/M4/`、`release/M3l/`。归档内还提供 `SYMLINKS.txt` 与 `verify_archive.py`（保留并校验 997 个软链接）。

## 3. 审核闭环
- **M6 #5（当前）**：Round-3 原 5 位复审员对 M6 #4 复验 → 剩余问题（内核 R3、守护 v6.6、脚本 R3/V5、公开仓深度脱敏/工具、归档一致性）全量整改为 M6 #5 并上机实测（`raw/m6_5_verify.txt`）；各域 Round-3 及复验报告为 `m6_audit_round3_*.md`（kernel/daemon/scripts 已有签署 GO 的复验文件；archive/repo 最终结论以各自报告文件内签署 `VERDICT` 为准），详见 `§28.6/§28.7`。
- **M6 #4（历史）**：Round-2 五路新复审（kernel NO-GO P1×2；daemon GO-with-fixes P2×2；scripts NO-GO P1×4；repo NO-GO P0×2；archive GO-with-fixes P1×3）→ 全量整改 M6 #4（five `0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2`，守护 v6.5），已被 M6 #5 取代（详见 `flash_exec_log.md` M6 #4 节与 `§28.5`）。
- **M5（历史）**：`m5_audit_code_round1.md`（GO-with-fixes）→ `m5_audit_code_round1_recheck.md`（GO）；`m5_audit_docs_round1.md`（文档一致性，历史快照）。
- **M4 / 早期（历史快照）**：`audit_m4_*`、`audit_m3*`、`audit_1..5*.md` 记录当时审核发现与闭环，不代表当前状态。

## 4. 历史构建记录（说明性质，非当前步骤）
早期为让 WiFi AP 可用曾在 rootfs 中加入 `wpad-basic-mbedtls`（hostapd/wpa_supplicant）并固化进 `DEVICE_PACKAGES`；M2 起 LuCI（Maofan 主题）/中文 i18n/无…（历史细节见 `flash_exec_log.md` 与 `M3_acceptance.md` 早期小节）。M3e 起 `x3-offloadd` 由 ucode 版演进为 C 版（v6.0→v6.5）；M4 起 IPv6_5T 硬件 offload；M5 起单流 TCP 默认卸载 + 抗抖动守卫；M6 #4 完成 Round-2 内核/守护/脚本/公开仓/归档全量整改。
