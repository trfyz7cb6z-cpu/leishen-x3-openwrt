# M3l 第一轮独立审核（代码/运行时）与修复（2027-01-01 18:0x）

审核：独立只读 subagent（`audit-m3l-code`）逐行读守护 v3（`out/build/x3-offloadd.c` 29,128B、`75c008af…`）、`x3-ipv6`、`x3-wifi24`、脚本，并只读核对设备与证据。**结论 GO-with-fixes**（代码无内存/越界/迭代器错误；设备运行正常）。以下均已在**终版（18:1x 重建重刷）**处置：

| 编号 | 发现 | 处置 |
|---|---|---|
| P0-1 | `release/M3l/` 两个 pad 是 **M3k** 镜像（7df3dd00/715edec1），README/§24 标 M3l；照它刷机会回退 M3k（无 v3/`x3-ipv6`/`x3-wifi24`） | **已修**：从 `out/` 重新生成 `release/M3l/`（`048e7809`/`9dfe03bb`，= out 同 sha）；README 值更新；`x3_verify_release.py` 加 **release↔out 交叉断言** + `RootfsB.bin` 尺寸（6,085,546）→ 旧错版会 FAIL |
| P1-1 | `diag=1`/`--diag` 在默认 `single=0, min_tcp=2` 下不打印（`rate_check` 的 `need` 门控） | **已修**：`if (!single_guard && !diag) return;`；终版实测 `diag: sta=… tx_rate=280/97 Mbps` 14 行 |
| P1-2 | `x3_regression.sh` 的启动日志判据在 logread 环缓冲冲掉 start 行时必 FAIL | **已修**：判据容错（有 start 行 **或** pid 存活且 `state fail=0`）；`ADB` 必填（去内置序列号） |
| P2-1 | 守卫把「流正常结束（tx→0）」误判 collapse 并冷却 300s | **已修**：`mbps<=0` 仅清 `rate_peak`（不记 collapse/不冷却）；`0<mbps<120 && peak≥280` 才回退。终版实测：`rate dropped to 1 Mbps (peak 850) -> fallback to CPU`；流结束不再误报 |
| P2-2 | `refresh_sta` 每 10s 重置 `rx_ts` → 丢一个采样 | **已修**：保留 carry-over `rx_ts` |
| P2-3 | EEPROM 口径：dmesg `eeprom load fail, use default bin`（4K 在 rootfs 但驱动回退默认） | **文档已改**：release README / BACKUP / §24.10 注明 |
| P2-4 | `TESTING.md` 把 `min_tcp=1` 与 `single=1` 并列称有守卫 | **已改**：`single=1`（+守卫）vs `min_tcp=1`（仅放宽门控） |
| P2-5 | `x3_verify_release.py` 抓不出 release/out 不一致；缺 `RootfsB.bin` 尺寸；`build-m3l.log` 未入 build SHA | **已修**（见 P0-1）；`build-m3l.log` 重写并入 SHA |
| P2-6 | `RootfsB.bin` 字节数 6,084,730（错） | **已统一**为实际值（终版 6,085,546） |
| P2-7 | 56 流「结束 rules=0/BND=0」缺 raw 一拍 | **已补**：`raw/m3l_tests.txt` 追加 `IDLE-VERIFY`（`rules=0 bnd=0`，18:2x 空闲快照）+ 表述改「结束瞬时 48/48；空闲后 0/0」 |
| P2-8 | 归档 00 导航顶部不是 M3l（仍是 M3i/M3h 历史块） | **已修**：M3l 段提到最前；并把旧 five `0x5c6a3a`→`0x5cd836`、2.4G 时间线（5G ~60–115s / 2.4G +90s ≈120s）、「上一版 = M3k」 |
| P3-1 | `type AP` 过滤实际无效（`strncmp(…,8)` vs 7 字面量） | **已修**：`strstr(line,"type ")` → 开机 `aps=phy1-ap0`（2.4G 延迟起后 `phy1-ap0,phy0-ap0`） |
| P3-2 | `min_tcp=1`+`single=0` 时仍每秒 popen | **已修**：`rate_check` 早期返回 |
| P3-3 | 字段名 `rx_bytes` 实为 `tx bytes`；注释误写 rx | **已修**注释/头注（字段名保留） |
| P3-4 | `x3-wifi24` stop 不杀后台 sleep | **已修**：pid 文件 + stop/kill |
| P3-5 | `x3-ipv6` 应用失败仍写 mode；未注明仅 AP 桥接 | **已修**：成功后写 mode、失败 exit 1；帮助注明仅 AP 桥接 |
| P3-6 | `build-image.sh` 缺 `pipefail` | **已修**：`set -eo pipefail` |
| P3-7/8 | 注释/conf 尾空格/`1307 项` 等 | 已修（注释 v4、conf trim）；项数按 rootfs 目录 1307 计 |

## 复测（终版，`raw/m3l_m3m_tests.txt`）
postcheck 41/41（five `0x5cd836`）；4 流 `rules=4 bnd=4`；diag 14 行；single=1 坍缩→回退（`peak 850 → 1 Mbps`，curl 均 426）；恢复 `min_tcp=2 single=0 diag=0`；空闲 `rules=0/BND=0`。

## 未验证/残余（诚实）
路由模式 offload（仅文档：无）；互联网 QUIC 端到端；>48 并发时非 offload 部分的 CPU 路径表现；2.4G-only 设备 90s 等待；`unsquashfs` 在本机不可用（项数为 `find` 计数）。
