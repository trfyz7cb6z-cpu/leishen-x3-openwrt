# M3h 第一轮全面审核（2027-01-01 03:5x–04:4x）—— 汇总与修复闭环

五份独立审核（子代理；只读设备/主机，未改写交付物）：
| 报告 | 范围 | 计数 |
|---|---|---|
| `audit_m3h_image.md` | 镜像/产物/打包/快照（主机） | P0=0；P1=5；P2=11；P3=13（镜像本体 GO；文档/记录需修） |
| `audit_m3h_code.md` | m3f/m3h 内核补丁、rootfs、主题、工具 | P0=1；P1=4；P2=9；P3=7 |
| `audit_m3h_docs.md` | 文档/归档/公开仓库口径与脱敏 | P0=0（纯文档；跨团队的读 debugfs 风险记 P0）；P1=6；P2=8；P3=6 |
| `audit_m3h_runtime.md` | 设备实机状态与功能（含 900 复测、NAT/IPv6、device_save） | P0=1（实机复现 2 次重启）；P1=1；P2/P3 若干 |
| `audit_m3h_gaps.md` | 未完善/功能缺口（900 可用性、flowtable、IPv6 offload…） | P0=1；P1=6；P2=10；P3=8 |

## P0（唯一根因，已修）
`cat /sys/kernel/debug/ppe/{bind,entries,raw}` 在 M3f/M3h 上 **100% panic 重启**：
- `sizeof(struct airoha_foe_entry)=80`（union 含 76B `airoha_foe_ipv6`）而 M3f 令 `PPE_ENTRY_SIZE=64`；`airoha_ppe_foe_read_entry_locked()` 按 `sizeof(*entry)` 从 64B 槽 `memcpy(80)`；debugfs 三个文件遍历 `i=0..0x7fff`，末槽 `0x83ffffc0..0x84000010` 越过 2MB shadow 末尾 0x84000000 进入 `npu-binary@84000000`（nomap 未映射）→ 持 `spin_lock_bh` 的 data abort → `panic_on_oops=1`、`panic=3` → 3s 重启；无 pstore。M3e 安全（80=80）；m3k–m3o 实验内核同因。
- 审核中两次误触（**非自发重启**，无其它 panic 路径）：**19:56:26 UTC** = `audit-m3h-gaps` 的 `head -c 800 /sys/kernel/debug/ppe/bind`；**19:58:40 UTC** = `audit-m3h-runtime` 的 `head -20 /sys/kernel/debug/ppe/entries`。`head`/`wc` 不能规避（seq_read 首次填充即执行完整 show 循环）。`flows`/`regs`/`whnat` 安全。
- **修复（M3i）**：`read_entry_locked` → `memset(entry,0,sizeof(*entry)); memcpy(entry, hwe, PPE_ENTRY_SIZE_SOC(eth));`；debugfs 跳过 `0x7fff` 与 `0x200..0x3fff`。**实测**：三文件各读多次不重启、uptime 稳定、dmesg 无 oops ✓。

## P1/P2/P3 → M3i 修复状态
| 项 | 状态 |
|---|---|
| P1-1 IPv6/3T/DSLITE 不可 offload 且未声明 | ✅ 代码护栏（仅 IPv4_HNAPT 提交）+ 文档声明（IPv6/3T/L2/DSLITE 走 CPU） |
| P1-2 7523 绑定流老化（60s）后不重绑 → 永久 CPU | ✅ 修复（`find_bound_flow` + 恢复 BIND + 重提交）；实测重绑 24s 均值 933、稳态 941×3 |
| P1-3 900 边界（需 MAC 匹配的逐连接 tc 规则；AP 桥接不走 nft flowtable；路由模式未实测） | ✅ 文档补全（benchmark §11 完整命令 + 边界；M3_acceptance §19/§21）；路由模式实测=未做（如实） |
| P1-4 `PPE_ENTRY_SIZE` 全局 64 破坏同树其它 SoC | ✅ `PPE_ENTRY_SIZE_SOC(eth)` 运行时（7523=64，其余=80；WORDS 恢复 20） |
| P2-1 ht0 满桶覆盖/UNBIND 不复用/不比较 key | ✅ 同流复用 → 空闲 → UNBIND → 满桶 `-ENOSPC`；TTL 用宏 |
| P2-2 sysctl 实际由 hotplug `00-sysctl` 应用（非 S11） | ✅ 文档更正 + `iface/90-x3-ipv6` 兜底 |
| P2-3 maofan-stun 残留（每次 NAT 探测 2×SIGILL + nft 规则） | ✅ rootfs 删除（`has_bin=false` → 直接 ucode-stun） |
| P2-4 regs 无 L2B/ETYPE/表 → 无法回读 900 修复 | ✅ 加 `L2B/L2B_ETYPE/ETBL0..7`；设备实测 = stock 值 ✓ |
| P2-5 NPU 80B init 与 64B PPE 语义不一致 | ⚠️ 未改（当前未观察到 NPU 侧改写；风险记录）；`SRAM mismatch` 噪声已消 |
| P2-6 TB_BASE 注释 / “FIT 时间戳”说法 / verify.log / pack.log / build-SHA | ✅ 全修（注释、文档、重跑 verify、追加 pack、重算 build SHA） |
| P2-7/8 postcheck 默认 five 旧、无 M3f/M3h 检查 | ⚠️ 未改工具（postcheck 仍 41 项);验收改用报告 + 本次手工检查（如实） |
| P2-9 x3l2dbg 仍打印 | ✅ 删除 |
| P2-10 README-M3/说明 三个“当前运行”、out/=M3f 失真、M3f/M3h 无快照 | ✅ README 重写头部（唯一“当前=M3i”）、`out-m3f-20270101/`、`out-m3h-20270101/` |
| P3-1 GLO_CFG 使能顺序 | ✅ EN 最后置（0x38742→0x38743） |
| P3-2 80B TB_CFG rmw 噪声 | ✅ 7523 跳过（dmesg 干净 ✓） |
| P3-5 socket.so 未 strip/无构建脚本 | ✅ strip（61,128B）+ `build/build-socket-so.sh` |
| 文档：归档 00/02/03 旧“当前=M3c/M3e/M3d” | ✅ 更新 |
| 文档：仓库 9efda36 与仓库内 M3_acceptance/RE_X3 矛盾；脱敏可还原真实 MAC/公网 IP/GUA | ✅ 本地仓库同步 + scrub（push 仍缺凭据；已推 d68bbb6 历史含可还原 MAC 字符串，需带凭据 force-push） |
| 审核更正：gaps 的“802.11k 未下发” | ❌ 不成立：设备 hostapd conf 含 `rrm_neighbor_report=1`/`rrm_beacon_report=1` + `bss_transition=1` ✓ |
| 审核更正：code 的“DSA slave 无 ndo_setup_tc” | 已由其自行更正（nft flowtable 经 DSA→conduit eth0→驱动可达；但 AP 桥接流量不进 flowtable） |

## 仍未做（如实，非本轮必须）
1. **路由模式 IPv4 NAT 自动 offload 实测**（15 分钟，需切 `x3-mode router` 并改主机网络）；文档表述为“可能自动、未实测”。
2. **AP 桥接自动 900**：结构性不可行（bridge 不进 nft flowtable；NF_CONNTRACK_BRIDGE 未设）→ 需内核自动学习（下一里程碑）。
3. **IPv6 5T/3T offload**：需 RE IPv6 哈希 + 64B IPv6 条目布局（下一里程碑）。
4. 设备名自动获取（旁路由 DHCP 在光猫 → 手动命名即可）；访客隔离同子网/同 PSK；无 11r/EasyMesh；WDS 未测；路由模式无 IPv6 WAN。
5. GitHub push（缺凭据）。

## M3i 终验（2027-01-01 05:0x–05:20，设备 B 槽）
postcheck **41/41**；debugfs 安全 ✓；regs=stock ✓；ht0 绑定（`hash=0018 BND`）✓；30s 900（均值 802，末 3 窗 930/944/941）✓；老化后重绑（24s 均值 933，稳态 941×3，`entries 00018 BND`）✓；IPv6 GUA ✓；NAT full-cone/公网 IP ✓；`/root` 空、tc 清理、模块 rmmod、dmesg 干净 ✓。
