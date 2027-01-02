# 审核报告：M3d 无线/性能与 MaoFan 功能（2026-12-31 14:0x–14:12）
- 对象：M3d 实机（B 槽，AP 桥接，`wed=1,npu_rx=0`，5G ch36 HE160，2.4G ch9 HE40）、`reports/benchmark.md §9`、`reports/M3_acceptance.md §15`、MaoFan 页面/采集器、L2 offload 试验记录。
- 方法：平板 iperf3（3.22.2，musl loader）经主机；X3 本机 iperf3；HTTP/ubus 探测；CPU/IRQ/PPE debugfs 采样；A/B（collector 开/关；tc 规则有/无；路由模式 flow_offloading_hw 1/0）。原始输出见 `reports/raw/m3d_*.log`（本轮）、`m3c_*.log`（历史）。
- **结论：GO-with-notes（无 P0；P1 为"900 未达成"的诚实口径；其余 P2）**。

## 1. 实测数据（M3d 最终态）
| 场景 | 下行 Mbps | 上行 Mbps | 备注 |
|---|---|---|---|
| AP 桥接 5G160（iperf3，经主机） | **499–637（典型 500–550）** | **485–596** | 多轮；collector 开/关无系统差异 |
| AP 桥接 2.4G HE40（573Mbps 链路） | **241** | **287** | 平板 iperf3 一轮 |
| X3 本机（WiFi TX/RX only） | 599–612（X3→平板） | 664–705（平板→X3，波动 375–705） | 同内核基线（M3c 测值） |
| 路由模式（临时，已还原） | 510–533 | 581–590 | `flow_offloading_hw` 1/0 相同；CPU 仍 ~90% |
| tc flower L2 规则（试验） | 393–512 | — | vs 基线 441–580；无增益；已移除 |

- 浏览器测速口径问题：`bench` 页面（256/48MB）上传 345–381 vs iperf3 581–590 → 文档已改以 iperf3 为准，M3c 旧值标注为浏览器口径。
- 无 oops；thermal 43.0–43.7°C；load ~0.3–1.3；`npu_rx` debugfs started 0（AP 模式正常）。

## 2. MaoFan 验证
- HTTP：`GET /` 200（LuCI）、`/luci-static/maofan/cascade.css` 200/47,630B；`ubus call maofan snapshot` 返回完整 JSON（含 wan/设备/速率字段）；collector 进程运行、`interval=5`。
- CPU：collector 空闲 +5–8%（8s A/B）；吞吐 A/B 无系统差异；`interval` 3→5s。
- 未验证：仪表盘视觉/交互（本机无图形浏览器；请用户浏览器确认）；`maofan-stun` NAT 检测（需公网 WAN 口，当前 AP 模式 `wan=lan` 会走 bypass；未实测）；升级检查（需外网，未实测）。

## 3. 问题与处置
- **P1-1（900 未达成，口径）**：AP 模式下行仍 ~500–640，未达原厂 ~900。根因：开源 mt76 的 AP 发送走 CPU（单核瓶颈）；原厂靠闭源 `mt_whnat` L2 桥接 offload。本轮验证：路由模式（510–533，flowtable hw 无增益）、tc flower L2 offload（规则 `in_hw`、FOE `L2B` 存在但实测无增益）→ 两条替代路径都不成立；文档/答复必须如实写"未达成"，不得把浏览器口径当 iperf3 口径，不得引用未实测数字（EX530v/路由模式 800–1000 等）。→ 已在 `benchmark.md §9`、`M3_acceptance.md §15`、`说明.txt` 写明。
- **P2-1（`tc` 功能未随镜像启用）**：模块 `act_mirred/cls_flower/sch_ingress` 与 `tc` 仅在手动加载/下发时生效；镜像启动不加载（L2 守护未发布）。已记录手工实验方法。
- **P2-2（2.4G 证据量）**：2.4G 仅平板 iperf3 一轮（241/287）；建议用户设备复测。
- **P2-3（iPhone/App 未复测）**：延续 M3c 口径，请用户复测。
- **P2-4（`x3_flash.py` 文案）**：见 `audit_m3d_flash.md` P2-1。
- 无 P0。

## 4. 与 M3c 对比（口径已统一为 iperf3）
- M3c（浏览器口径）：下行 572.9–597.0 / 上行 258.6–321.7；M3d（iperf3 口径）：下行 499–637 / 上行 485–596。两者非同一测量法，不可直接相减；iperf3 显示上行远高于浏览器所报（浏览器低估上传）。
- 修复项（`npu_rx=0`、EEPROM 3 链、160MHz）在 M3d 继续生效；MaoFan 与 tc 为新增。
