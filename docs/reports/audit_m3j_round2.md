# M3j 第二轮/第三轮独立审核汇总（2027-01-01 13:2x–14:1x）

## 第二轮（audit2：两路只读独立审核，针对 v5）
- **audit2-image**（镜像/rootfs/守护/设备运行态）：**GO-with-notes**（无 P0；镜像/哈希/设备自洽；审计时设备上 24 条规则/24 BND、fail=0；日志 34×ttl + 29×below-min）。
- **audit2-docs**（文档/归档/zip/仓库/数字）：**GO-with-fixes**（哈希/SHA/zip/门禁全过；归档 00/02/03-11 旧内容、raw 缺 v5 证据、"当前/历史"与时间线矛盾、§22.5/§22.6 数字与 raw 不符）。
- 发现处置（→ v6）：
  | 编号 | 级别 | 发现 | 处置 |
  |---|---|---|---|
  | P1-1 | 高 | `out/verify.log` 过期（曾 five 0x5c611a） | **已修**：按 v6 重跑（five 0x5c572a、pad a311ce09/3f5c1646、RESULT PASS） |
  | P1-2/P1-3 | 高 | 交付 README/说明/报告仍带 v2/v1 值（6,054,470、15,098B、`ACTIVE_WINDOW=10`、"270–400"） | **已修**：全部 v6 值/口径；`ACTIVE_WINDOW=20`；版本表 v1/v2/v3/v5/v6 |
  | P2-1 | 中 | `sta_raw` 仍用原始 MAC 做 ucode key（0x00 截断） | **已修（v6）**：3 处改 `hexenc(raw_mac(...))` |
  | P2-2 | 中 | `tick()` 每 ≤32 帧批次（高 pps 时 ~pps/32 次/s） | **已修（v6）**：1s 节流 + `recv(2048)` |
  | P2-3 | 中 | STA 离线 `tc del` 失败仍删流（pref 泄漏） | **已修（v6）**：保留并重试 |
  | P2-4 | 中 | 单流 2 filter 误归因 | **已改**：属另一台 STA 192.168.1.63；平板单流 0 规则 |
  | P2-5 | 中 | IPv4 数字与 raw 不符 | **已改**：按 acc_final（v6 111–384/262；8 流 214…958/797） |
  | P2-6 | 中 | "最终 rules=0" 不可复核 | **已改**：空闲 rules=0（m3j_state tc 段）；有流量自动装卸（审计 24/24） |
  | P3-1/2 | 低 | `now()` 兜底墙钟；`evict_one` 失败仍 true | **已修（v6）**：`last_now` 单调兜底；`return !victim.installed` |
  | P3-5/7 | 低 | pack.log 无 M3j；设备 /tmp 残留 | **已修**：pack.log 补 M3j；/tmp 清理 |
  | 归档 | — | 00/02/03-11 旧值 | **已修**：v6 值 + 03-11/维修包重同步 + 重算 SHA/重打包 |

## 第三轮（audit3-verify：逐条复核 + 新问题）
结论 **GO-with-fixes**：代码 v6 六项改动全部落地、逻辑自洽（`sta_raw` hex key 三处一致、tick 1s 节流、STA 离线重试、evict 上报、`now()` 单调兜底、recv 2048）；产物/校验/归档/zip/设备运行态 = GO；文档/仓库/归档副本仍有残留 → 已修：
- 公开仓库 README/INDEX 仍写 v5 → 改 v6（13:48 首启/13:58 重打包；§22.7）；
- `reports/README.md` 头部 v5 数字 + `15,098B 20e69464` 混搭 + "11:33 刷入" → 改 v6；
- `M3_acceptance §22` 内部矛盾（"10s 内有 CPU 帧"→20s；"每 250ms"→1s 节流；"~300–400"→v1/v6 数字；"产物（v5）"→v6；§22.6 8 流 777–1021 → 415–1021 稳态 777–1021；"acc_final 'after idle'" → m3j_state tc 段）；
- 归档 00（"最终版；11:33 刷入 …565/761/796"→v6；"ucode 守护 v5"→v6）、02（"out/=v5"→v6）、03-11/维修包 patches README（v5 旧文→v6）；
- 时间线统一为 **v6 13:48 首启 / 13:58 重打包校验**；flash_exec_log §15 补 v1→v6 六次刷写与验收；
- raw/m3j_ipv4_ipv6.txt 的 IPv4 对照数字更新（v1/v5/v6 三套）；"88–280 单流坍缩" 标"会话记录（sing3 序列见 §22.3）"；"24 规则/24 BND" 标"第二轮审核现场观察（未落盘）"。

## 复核（最终状态）
- 产物：`out` 6/6、`out/build` 25/25、`out-m3i-20270101` 36/36；`verify.log` PASS（five `0x5c572a`）；归档 SHA 3865/3865、维修包 125/125；两 zip `unzip -t` OK；工作区↔归档↔仓库（脱敏版）一致；仓库门禁 0 命中；HEAD `97f11e9`（+ 本轮 docs 提交）。
- 设备：M3j v6 在 B 槽（13:48 首启）；postcheck 41/41；daemon `20e69464…`（16,124B）自启；空闲 rules=0/BND=0；IPv6 GUA + NAT full-cone；/root 空；/tmp 无测试脚本；dmesg 2 行已知。
- **未解/未测（如实）**：单流坍缩根因（门控规避）；IPv6 不 offload（64B FoE 结构限制）；UDP 不 offload；pref 48 耗尽/evict（单 STA 实测到 24/48）；路由模式守护；模块缺失降级；add 失败注入；跨 AP 漫游；>~10 并发突发流只学到部分；`/proc/uptime` 持续不可读时 tick 冻结（极端故障，无实际路径）。
