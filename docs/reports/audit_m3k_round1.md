# M3k 第一轮独立审核（C 守护代码）与修复（2027-01-01 15:5x–16:1x）

审核：独立只读 subagent（`audit-m3k-code`）逐行读 `out/build/x3-offloadd.c`（740 行）并对照 v6 ucode 语义、二进制/rootfs/设备状态。**结论 GO-with-fixes（无 P0；无内存安全缺陷）**。

## 发现与处置
| 编号 | 级别 | 发现 | 处置 |
|---|---|---|---|
| P1-1 | 高 | `iw dev <ap> station dump` 固定 16KB 缓冲截断：≈875B/STA → 单 AP ≥19 STA 时该 AP 的 STA 全丢 → 规则被 `station gone` 清、offload 静默失效 | **已修**：`run_cmd_capture()` 动态 realloc 读到 256KB 上限；截断/失败时**保留该 AP 旧 STA**（v6 语义） |
| P1-2 | 高 | C 源码/新 init 未入仓库；文档引用的 `patches/rootfs/x3-offloadd.c` 不存在；仓库 README 仍 M3j v6；`build-m3k.log` 缺失 | **已修**：`patches/rootfs/x3-offloadd.c`、`x3-offloadd.init` 入库；`build-m3k.log` 记录编译命令/工具链/哈希；README/INDEX → M3k；重新发布单提交快照 |
| P2-1 | 中 | `reconcile` 的 `tc filter show` 固定 16KB 截断（≈0.5KB/条 → ≈30 条）→ 尾部自有规则被误判 vanished → 重复 add/幽灵规则/日志抖动 | **已修**：动态读；**输出触顶时放弃本轮对账**（不把未看见当缺失）；`tc -j` 未用（unavailable）；48 条实例下 `tc filter show \| wc -c` 实测见 §23 |
| P2-2 | 中 | 单 AP `station dump` 失败即丢该 AP 全部 STA（v6 曾按 AP 保留旧表） | **已修**：失败/截断按 AP 复制旧表 |
| P2-3 | 中 | `iw dev` 成功但空输出 → 清空 STA 表 | **已修**：`!buf \|\| !len` 保留旧表 |
| P2-4 | 中 | AP 列表未按 `type AP` 过滤（v6 只收 AP） | **已修**：块内 `type AP` 判定（并修首个实现漏收最后一个块 → 只认出 phy1-ap0 的问题） |
| P2-5 | 中 | `raw/m3k_stability.txt`、`m3k_postcheck.txt` 缺失（文档已引用） | **已修**：补齐（soak 33 轮、故障注入、重启×3、postcheck） |
| P3-1 | 低 | UDP 帧 `n < 54` 过严（UDP 最小 42B） | **已修**：最低 42B |
| P3-2 | 低 | stray 删除忽略 rc，失败仍打印 removed | **已修**：判 rc |
| P3-3 | 低 | delfail 时每 200ms tick 重试（5 fork/s） | **已修**：失败后按 `exp=t+2` 退避 |
| P3-4/5/6/7 | 低 | 文档措辞（UDP installed 计数、iw 用 popen、20s 活性窗、日志双前缀）；无内存安全/死锁/链表问题 | **文本已修**（§23/§12）；行为保持 |
| P3-8 | 低 | 文档细节与代码不符 | **已改** |

## 修复后复测（v2 终版，16:07–16:10 重建 → 二进制 `5945c881…` 78,632B / 源码 `ad917a58…` 24,018B；复测数字见 `raw/m3k_stability.txt §6`）
- 单元：`aps=phy1-ap0,phy0-ap0` 两个 AP 都识别 ✓；单流 gated（0 规则）；8 流 offload（per-sec ~1000–1040、curl 均 875）；UDP 单流 → `add pref=… udp` ✓；本地 -P4 925；本地 -P1 341–433（v6 260）。
- 设备：rollback→flash→postcheck **41/41**（five `0x5cc9fa`）；daemon `5945c881…` 自启；`rules=0/BND=0`、`/root` 空。
- 复测后未再发现新增问题；残余未测项见 `M3_acceptance.md §23.4`。
