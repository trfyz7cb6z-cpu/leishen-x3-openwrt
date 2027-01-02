# M3l 第二轮独立审核（文档/证据/归档/发布/仓库/设备）与修复（2027-01-01 18:0x–18:3x）

审核：独立只读 subagent（`audit-m3l-docs`）。**结论 GO-with-fixes（发布态 NO-GO）**：设备/`out/`/v3 守卫逻辑/9 项文档结构通过；`release/M3l` 错版（= P0-1）、归档/zip/仓库未同步、00 导航 3 处错、门禁未 0 命中、数字归属若干。以下均已修并重新同步发布：

| 编号 | 发现 | 处置 |
|---|---|---|
| P0-1 | release/M3l = M3k pad（错版，扩散到归档/zip/仓库） | 已重生成 release（= out 终版），重新同步归档/zip/仓库；verify 工具加交叉断言 |
| P1-2 | 归档/zip/仓库 与工作区 17:58 后修改不同步 | 已全部重同步（`diff -rq` 0 差异；zip 重建；仓库单提交重建） |
| P1-3 | `RootfsB.bin` 6,084,730（错） | 已统一为终版实际 6,085,546（工作区/仓库/归档/00） |
| P1-4 | 00 导航：`0x5c6a3a`（M3i five）、"2.4G 45–55s"、"上一版 M3j" | 已改：`0x5cd836`；"5G ~60–115s / 2.4G +90s ≈120s"；"上一版 = M3k"；M3l 段置顶 |
| P1-5 | verify 工具盲区 | 已修（交叉断言 + RootfsB.bin 尺寸 + build-m3l.log 入 SHA） |
| P1-6 | 仓库门禁未 0：`TABLET-SERIAL`（10 文件）、`<vol1>`、`<workspace>` | 已脱敏：`<serial>` / `<workspace>`（scripts、experiments、docs）；门禁 0 命中 |
| P2-7 | §24.2 坍缩时间线（"2s 内"）与"单流 297–341"口径 | 已改：守卫在坍缩后 ≤1–2s 回退；M3l 单流 289（逐秒 33–585）、M3k 297–389 历史；另次 274–342 未留 raw |
| P2-8 | 56 流后 0/0 缺 raw | 已补 IDLE-VERIFY（rules=0 bnd=0） |
| P2-9 | 历史数字未标历史（605/13%、174–180、279/130、400–500、380） | 已在 §24 标注版本归属；M3l IPv6 361（逐秒 217–468 均 ~386）；上行本次 182 |
| P2-10 | ipv6_wifi24 raw 为摘要 | 已标注摘要（开机 logread 已回卷；dmesg 佐证 phy1 ~60s / phy0 ~123s） |
| P2-11 | 引用 `audit_m3l_*.md` 但未产出 | 已产出 `audit_m3l_round1.md`/`round2.md` 并入归档/仓库 |
| P2-12 | flash_exec_log §14–16/§21 标题仍"当前运行" | 已改历史化，仅 §17=当前 |
| P2-13 | CHANGELOG "≥600M 9–12%" | 已改 "600M 8.8% → 800M 12%" |
| P3 | KernelB 哈希变化未说明（FIT 头时间戳）；release README 6,082,342；wifi24 stop；ipv6 mode；README IPv6 306–338；TESTING VmRSS | 已改：§24.10 说明 Image 未变；release README 值；wifi24 pid；ipv6 mode-after-apply；README 改 361；TESTING ≤400kB |

## 状态
- 终版：设备 B 槽（five `0x5cd836`，postcheck 41/41）；`out/` = `release/M3l/` = 仓库 = 归档（pad 同 sha）；归档 SHA 全过；两 zip 重建并 `unzip -t` 通过；仓库单提交快照、门禁 0 命中。
