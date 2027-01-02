# 文档索引（INDEX）

> 本文件说明仓库目录与内部工作区目录的对应关系，以及主要文档分组。当前版本为 **M6 #5**（见根 `README.md` 与 `docs/reports/M3_acceptance.md §28.6`；Round-3 复验与冻结记录见 §28.7）。

## 1. 目录映射（内部工作区 ↔ 本仓库）

| 内部工作区（`<workspace>`） | 本仓库路径 | 说明 |
|---|---|---|
| `x3-owrt/`（代码/打包产物） | 根目录对应子集（`tools/`、`patches/` 等） | `out/`、`release/*/*.pad` 等二进制不进公开仓 |
| `x3-owrt/RE_X3.md` | `docs/RE_X3.md` | 逆向总档案（整文件从工作区脱敏导出） |
| `x3-owrt/reports/*.md` | `docs/reports/*.md` | 报告正文（同名单篇整文件脱敏导出；私有专属文件除外，见下） |
| `x3-owrt/reports/CHANGELOG.md` | `CHANGELOG.md` | 变更日志 |
| `x3-owrt/reports/BACKUP.md` | `docs/BACKUP.md` | 备份/恢复/重建（含双 mtd 编号视图说明） |
| `x3-owrt/reports/TESTING.md` | `docs/TESTING.md` | 回归测试清单 |
| `x3-owrt/reports/UPGRADE.md` | `docs/UPGRADE.md` | 换基线升级指南 |
| `x3-owrt/reports/README.md` | `docs/reports/README.md` | 报告目录索引与私有清单 |
| `patches-m3d/` | `patches/kernel/` | 内核补丁与说明；`m6-kernel.patch` 为当前全量补丁（81,656B，1084+/254-） |
| `m3-work/m6-rootfs` 的自定义文件 | `patches/rootfs/` | 现行 rootfs 自定义脚本/配置与映射 `README.md` |
| `patches-m3d/experiments/` | `patches/experiments/` | 900M 追因实验脚本与实验补丁 |
| `x3-owrt/tools/` | `tools/` | 公开版工具（去硬编码口令、动态 MAC/宿主机 IP 探测；详见 `docs/SANITIZATION.md`） |

## 2. 当前文档与报告分组

- **当前版本（M6 #5）**：
  - `docs/reports/M3_acceptance.md`（§28.6 = M6 #5 整改与实测；§28.7 = Round-3 复验与最终冻结记录；§28.5 = M6 #4 历史；§28.1–28.4 = M6 #1–#3 历史；§27/§26/§25 = M5/M4 等）
  - `CHANGELOG.md`、`docs/TESTING.md`、`docs/BACKUP.md`、`docs/UPGRADE.md`
  - `docs/reports/flash_exec_log.md`（M6 #5 节；M6 #4 已标历史）、`docs/RE_X3.md`（§24 M6 #5；§22/§23 历史）
- **M6 审核报告**：
  - Round‑1：`docs/reports/m6_audit_round1_{kernel,daemon,scripts,runtime}.md`；`m6_audit_round1_docs.md` **仅私有归档，未导出**（正文引用门禁样例串/含元描述）。
  - Round‑2：`docs/reports/m6_audit_round2_{kernel,daemon,scripts,repo,archive}.md`（5 份）。
  - Round‑3 复验（共 **12 份**，`m6_audit_round3_` 前缀）：`m6_audit_round3_kernel.md`、`m6_audit_round3_kernel_recheck.md`、`m6_audit_round3_daemon.md`、`m6_audit_round3_daemon_recheck.md`、`m6_audit_round3_daemon_final_recheck.md`、`m6_audit_round3_scripts.md`、`m6_audit_round3_scripts_recheck.md`、`m6_audit_round3_scripts_final_recheck.md`、`m6_audit_round3_repo.md`、`m6_audit_round3_repo_final_recheck.md`、`m6_audit_round3_archive.md`、`m6_audit_round3_archive_final_recheck.md`。各文件结论以文件内 `VERDICT` 为准。
- **仅入私有归档、未导出的报告（共 3 份）**：`audit_m4_round2_docs.md`、`audit_m4_round3.md`、`m6_audit_round1_docs.md` —— 正文引用脱敏门禁样例串或元描述，二次脱敏会破坏原文语境；其余报告均已导出。相关引用在公开文档中标注“仅私有归档，未导出”。
- **M5 审核**：`docs/reports/m5_audit_code_round1.md`、`m5_audit_code_round1_recheck.md`、`m5_audit_docs_round1.md`。
- **M4 及更早审核**：`docs/reports/audit_*.md`（含 `audit_m3h_*`、`audit_m3i_r2_*`、`audit_m3i_r3_docs.md`、`audit_m3j_round1.md` 等，均为历史时点快照）。
- **逆向/性能/PPE 专题**：`docs/reports/whnat_vendor_analysis.md`、`wed_tx_analysis.md`、`ppe_hash_re.md`、`ap_cpu_profile.md`、`perf_optimization_notes.md`、`stock_table_slots_re.md` 等；按文件名与 `docs/reports/README.md` 查找。

## 3. 版本与产物

- 当前：**M6 #5**（five `0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742`；历史 M6 #4 = `0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2`）；历史：M5（`0x456890,0x6d5c,0x44f7bf,0xcc,0x5ce1ee`）、M4（`0x456f04,0x6d5c,0x44fe32,0xcc,0x5ce232`）、M3l（`0x454560,0x6d5c,0x44d48f,0xcc,0x5cd836`）。
- 公开仓只保留 `release/*/README.md` 与 `SHA256SUMS.txt`；`.pad`/`flag-*.bin` 二进制仅在私有归档/工作区 `out/`。
