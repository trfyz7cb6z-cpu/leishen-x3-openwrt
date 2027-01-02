# M3i 第二轮文档 / 归档 / 公开仓库一致性审核（audit_m3i_r2_docs）

- 审核员：audit-m3i-docs-r2（独立子代理）；**主机只读**：未接触路由器、未刷写、未改任何交付物（`out/`、`reports/`、归档、zip、仓库均未动）；**只写本报告**。
- 审核时间：2027-01-01 05:13–05:36（Asia/Shanghai）。对象：`ai/x3-owrt/`（`out/`、`reports/`、`RE_X3.md`、`patches-m3d/`、`m3-work/`）、归档 `<archive>/`（+两个 zip）、维修包 `<archive-repair>/`（+zip）、公开仓库本地副本 `ai/leishen-x3-openwrt/`（`main=2fd6bb8`，`origin/main=d68bbb6`，ahead 2）。
- 方法：逐项 `sha256sum`/`stat`/`cmp`/`objdump` 式校验、`sha256sum -c`、`x3_verify_out.py`、`zipfile` 逐成员比对、`unsquashfs4 -ll/-cat`、raw iperf 重新解析、跨文件 grep/引用/数字对账、`git show 9efda36/2fd6bb8` 对比脱敏前后、`git diff` 与补丁对账。
- **结论：NO-GO-with-fixes（文档/归档/公开仓库）**。M3i 镜像本体、哈希/尺寸/五元组、900 raw 数字、归档完整性、zip 完整性 **GO**；但交付文档仍有 5 项 P1（含归档 00 仍写 `out/=M3c`、维修包仍写“当前 M3d”、公开仓库 2fd6bb8 **脱敏回退**把真实序列号/真实 telnet 口令/真实客户端 MAC 重新带回当前树、公开仓库 docs 未完全同步），以及 8 项 P2、12 项 P3。**不涉及改镜像/重刷**，全是文本与打包/提交层面的修复。

> **状态快照（重要；审核期间发生了并发修改）**：本审核第一遍读的是 05:09–05:12 的交付（out/归档/zip/仓库 2fd6bb8）。**05:31:54 lead 在工作区 `x3-owrt/` 做了一批第二轮（镜像/代码向）修订**：`M3_acceptance.md`（“640 行”→“647 行”；平板“回 2.4G”→“在 5G（测试用）”；新增“第二轮独立审核”小节，写入 NPU 80B/ht0-shadow 遗留与 P3 记录）、`out/README-M3.txt`/`out/说明.txt`（647）、`out/pack.log`（M3e 行 4,539,244→4,539,500）、`out/build.log`（换成 M3i 构建日志；新增 `build/build-m3i.log`、`build/build-m3f.log`）、`patches-m3d/README.md`（647）、`RE_X3.md`（内容同归档，仅 touch）、新增 `reports/audit_m3i_r2_image_code.md`。**截至 05:36，归档/两个 zip/维修包/仓库尚未重建**：归档 `sha256sum -c` 仍 3787/3787 通过，但仍是 05:09/05:12 的旧版（仍含 640 行、pack.log 4,539,244、M3f build.log、无第二轮审核报告）；仓库仍 `2fd6bb8`（仍含 640、脱敏回退）。本报告对每条发现分别注明 **工作区当前状态** 与 **归档/仓库待传播状态**；`NO-GO-with-fixes` 是按 05:36 实际交付物判定，若把 05:31 工作区修改重建进归档/zip/仓库并完成 §3，可收敛为 GO-with-notes。

## 0. 分项判定

| 领域 | 判定 | 说明 |
|---|---|---|
| 产物与核心数字（M3i sha/尺寸/五元组/rootfs/补丁；M3f/M3h/M3e 快照；900 raw） | **GO** | 全部复算一致（§1）。M3i 6 个 out 文件 sha+尺寸、five、Image、root.squashfs 937 文件、socket.so、m3i-kernel.patch==`git diff` 均对上；run3/run4 与 §21 逐窗一致；M3f 三轮与 raw 一致。 |
| 文档数字/口径一致性 | **NO-GO-with-fixes**（P2） | “末 3 窗 941/930/944→941” 错（5 处+2 仓库副本）；“640 行”实际 647 行（工作区 05:31 已改；归档/仓库仍 640）；“404–640/~400–640” 残留且与 404–570 自相矛盾；`_m3h_run.txt` 不存在；`postcheck 41/41` 缺 `--tclinux` 前提；README 的“二次重启 41/41、自动回退验证通过”无 M3i 记录。 |
| 归档（内容） | **NO-GO-with-fixes**（P1×3） | 完整性 **GO**（3787/3787、zip 逐成员同）；但 `00` 下半部仍为 M3c/M3d 口径（“关键产物 `out/`=M3c”）、维修包 03 仍写“当前 M3d/33-33/STA 不可用”、runbook `flash_plan` 仍“当前=M3c”；且归档仍是 05:09/05:12 版，未含 05:31 工作区修订（647/pack.log/build 日志/第二轮报告）。 |
| 归档（完整性/同步） | **GO（自洽）；与 05:31 工作区修订待同步** | `sha256sum -c` 3787/3787（exit 0，05:14 与当时工作区一致）；两个 zip `testzip()=None`、抽查 12 个关键成员逐字节相同、非 `01-` 成员尺寸全同；维修包 111 文件与 zip 全同、顶层 SHA 108/108、`10-备用` SHA 7/7。**05:31 后**工作区 5 个文档+2 个 build 日志+2 个新审核报告尚未入归档/zip（§1.4b）。 |
| 公开仓库（2fd6bb8） | **NO-GO-with-fixes**（P1×2 + P2×2） | 提交干净（`git status` 空）、M3i 文档/补丁在库里；但 **2fd6bb8 的“脱敏”相对 9efda36 是回退**：RE_X3 真实序列号 `X3SN000000000000`、真实 telnet 口令 `hg2x0334450`，flash_exec_log 真实客户端 MAC `02:66:77:88:99:aa`/`02:77:88:99:aa:bb`/`02:ab:cd:ef:01:23`（9efda36 里是 `X3SN000000000000`/`hg2x0334450`/`02:00:00:00:00:11..16`）；`docs/reports/README.md` 仍“当前=M3b”；`patches/kernel/README.md` 仍是 85 行旧版；`docs/INDEX.md`/`M3f_900.md`/README §2/§3/§4 仍 M3e/M3f 口径；`f211:22ff` 仍在（1 处）；真实 GUA IID/残缺占位、主机路径 `<vol1>/...` 仍在。**05:35 仓库尚未更新**（仍 `2fd6bb8`）。 |
| 诚实性（claims supported） | **GO-with-notes** | 关键边界/限制/事故/更正均有声明（路由模式未实测、AP 桥接结构性不可行、IPv6/3T/L2 走 CPU、NAT full-cone 为 ucode RFC5780、设备名手动、04:39 离线事故、04:19 改树 note、802.11k 更正、轮 1 五报告计数）。note：M3i 非-iperf 验收全为叙述（无 raw）；irq36 数值无 raw 且 runtime 报告口径有误；802.11k 更正无 raw conf；postcheck 限制仅在 audit summary；NPU 80B 已于 05:31 写入 §21“第二轮独立审核”小节（out README/00/02 仍未提）。 |
| 残余过时 | **NO-GO-with-fixes**（P1×2 + P2×2） | 见 R2-01/02/05/12；另有 `flash_exec_log §8`/`mt7915_whnat_tx_design` 的“当前”字样（P3）。 |

> 已知且本轮**不**算新问题的（已声明/可接受）：GitHub push 缺凭据（本地 ahead 2，README 已写“快照未推 M3f/M3h/M3i”）；已推送 `d68bbb6` 历史含真实 MAC（README/SANITIZATION 已声明）；路由模式自动 offload 未实测；AP 桥接自动 900 结构性不可行；IPv6/3T 未实现；访客同子网同 PSK、无 11r/EasyMesh、WDS 未测、路由模式无 IPv6 WAN；`postcheck` 仍 41 项；NPU 80B init 未改；M3i 刷机时 04:39 rollback 后离线。以上在 §21/README/summary 中均有记录（个别只在 summary，见 R2-25）。

## 1. 复算通过项（证据）

### 1.1 M3i 产物（`x3-owrt/out/`）

```
f97b31e9…  KernelB.bin   4,540,000      14b90cc3…  KernelB.pad  5,242,880
2e763327…  RootfsB.bin   6,057,390      c4d38880…  RootfsB.pad 29,360,128
c5f38437…  flag-B.bin 512               250e4347…  flag-A.bin   512
ad0e5264…  build/Image  14,778,880      d8cb525f…  build/root.squashfs 6,056,506
f3ec0efc…  build/socket.so 61,128       59a7cff7…  build/m3i-kernel.patch 647 行
```
- `sha256sum -c out/SHA256SUMS.txt` → **6/6 OK**；`cd out/build && sha256sum -c SHA256SUMS.txt` → **19/19 OK**（`build/` 现 22 个文件：19 个在清单 + SHA 自身 + 05:31 新增的 `build-m3f.log`/`build-m3i.log` 未入清单）；`python3 tools/x3_verify_out.py` → `five ['0x454560','0x6d5c','0x44d48f','0xcc','0x5c6a3a'] … RESULT: PASS`；`out/verify.log` 即 M3i 值 PASS。
- `out/build/root.squashfs`：`unsquashfs4 -ll` = **937 文件**；无 `usr/libexec/maofan-stun`；含 `etc/hotplug.d/iface/90-x3-ipv6`、`etc/hotplug.d/net/00-sysctl`、`etc/sysctl.d/80-x3-ipv6.conf`；`usr/lib/ucode/socket.so` 61,128B sha `f3ec0efc…`（= `-cat` 复算）。
- `m3h-rootfs`→`m3i-rootfs` 差集（`diff -rq` 过滤断链）：`-usr/libexec/maofan-stun`、`socket.so 13f93bd8…→f3ec0efc…`、`+etc/hotplug.d/iface/90-x3-ipv6`，`80-x3-ipv6.conf` 不变；M3h/M3i squashfs 均 937 文件；与文档“M3i rootfs = M3h + 3 处”一致。
- `m3-work/src/kernel-git diff` 与 `patches-m3d/m3i-kernel.patch` **逐字节相同**（sha `59a7cff7…`，647 行）；`out/build`、`patches-m3d`、归档 `patches-m3d`、仓库 `patches/kernel` 四处 `m3i-kernel.patch` 同 sha；`m3e/m3f` 补丁四处同 sha（`edb14c7f`/`9bebf783`）。
- 最终 Image 内含 M3i 特征（`strings Image`：`x3l2dbg` = **0**、`ETBL` = 8、`L2B_ETYPE` = 1）；`RootfsB.bin@0xcc` 内嵌 squashfs sha = `d8cb525f…`。
- 补丁包含所宣称修复（grep 复核）：`PPE_ENTRY_SIZE_SOC`×21、`PPE_ENTRY_SIZE_EN7523`、`find_bound_flow`、`-ENOSPC`、`i == 0x7fff || (i >= 0x200 && i < 0x4000)`（debugfs 两处）、`PPE_PKT_TYPE_IPV4_HNAPT` 护栏、`AIROHA_FOE_IB1_BIND_TTL`、BIND 状态恢复、`npu_foe_commit` 条件、`GLO_CFG` 0x38742→EN 最后置、L2B_ETYPE/ETBL regs。

### 1.2 快照与历史数字

- `out-m3f/KernelB.bin f19a0d13… 4,537,264`、`RootfsB.bin c6818b02… 6,072,110`（=M3e rootfs）；`out-m3h/KernelB.bin 20c224bb… 4,537,264`、`RootfsB.bin 503a8c70… 6,093,246`；`out-m3e/KernelB.bin 970cf0e2… 4,539,500`、`RootfsB.bin c6818b02…`。
- `cmp -l out-m3f/KernelB.bin out-m3h/KernelB.bin` = **仅文件偏移 0x54/0x55 两字节**（`BA A3 → 4A F6`，即 HDR2 rootfs_len `0x5ca3ba→0x5cf64a`），FIT/Image 相同 → §20 的“仅 HDR2 rootfs_len 2 字节”**成立**（“仅 FIT 时间戳”已删，只在审核报告引用/否定句中出现）。
- `m3h/root.squashfs bce7bde0…`（937 文件）；快照 README（`out-m3f`/`out-m3h`）含正确哈希与 P0 禁读提示。

### 1.3 900 raw（重新解析 `reports/raw/_m3f_acc*.txt`、`_m3i_run*.txt`）

| 文件 | 窗数 | 末 3 窗 | 均值（窗均值；iperf 汇总） |
|---|---|---|---|
| `_m3f_acc1` | 15 | **942 / 941 / 942** | 808.9（汇总 sender 810） |
| `_m3f_acc2` | 12 | **941 / 940 / 941** | 853.3（855） |
| `_m3f_acc3` | 12 | **942 / 942 / 938** | 836.2（837） |
| `_m3i_run1` | 7 | 838 / 884 / **911** | 721.4（sender 723） |
| `_m3i_run3` | 15 | **930 / 944 / 941** | 802.1（sender 803） |
| `_m3i_run4` | 12 | **941 / 941 / 941** | 932.2（sender/receiver 933） |

- `M3_acceptance §19` 三轮表、`§21` run3/run4 **逐窗**、`benchmark §11` 三轮表/爬坡、`out/README-M3.txt` L10、`out/说明.txt` L10 的“末 3 窗 930/944/941”“24s 均值 933（稳态 932–942）”**均与 raw 一致**；`RE_X3 §13` 938–942 一致。
- M3h 补测（`audit_m3h_runtime.md` §3）：不加规则 414 Mbps；加规则 2s 窗 351→…→942/941、20 s 均值 787 → 与 §20 L258 数字一致（但出处见 R2-08）。
- M3f 的“M3e 404–570”与 `benchmark §10` 的 404/502/570/459 一致（另有 390/398，见 R2-11）；M3d 的 M2/M3b/M3c 数字未逐条重算（不属本轮 M3i 范围）。

### 1.4 归档 / zip / 维修包

- 归档 `sha256sum -c SHA256SUMS.txt`：**3787/3787 OK，exit 0**；盘上非-SHA 普通文件恰好 3787 个，**全部被清单覆盖**（`comm` 空）；清单含 `out-m3f/out-m3h`、`_m3i_run*`、`audit_m3h_*`、`m3i-kernel.patch`、`mksquashfs-m3i.log`、`build-socket-so.sh`、`03/00`。
- 归档 02 与工作区（**05:14 首轮**）：`diff -rq reports` 空、`diff -rq out` 空、`diff -rq patches-m3d` 空；`02/flash_exec_log.md` 与 `02/reports/flash_exec_log.md` 相同；`02/RE_X3.md` 同。**05:31 后**二者出现差异（§1.4b），归档尚未重建。
- `雷神X3-逆向与移植.zip` 560,302,396B / 05:12:16；`testzip()=None`；5089 成员（含目录）；抽查 12 项（00、02/out/SHA256SUMS、02/reports/M3_acceptance、02/reports/flash_exec_log、02/patches-m3d/m3i-kernel.patch、02/reports/raw/_m3i_run3、02/out-m3f/KernelB.bin、02/out-m3h/RootfsB.bin、02/out/build/m3i-kernel.patch、03/00、round1_summary、02/【说明】）**逐字节同盘**；`01-` 之外全部成员尺寸同盘（`01-` 内为符号链接目标串，属既有打包语义）。
- `给维修师傅-雷神X3救砖.zip` 65,844,699B / 05:11:51；111 个文件成员**全部与 `给维修师傅-雷神X3救砖/` 逐字节相同**；该目录顶层 SHA **108/108 OK**、`10-备用/SHA256SUMS.txt` **7/7 OK**。
- 归档 00 与 02/【说明】、03/00 的顶部 M3i 块确实已写入并在归档 SHA 内。

### 1.4b 05:31 工作区修订 vs 归档/仓库（待传播清单）

05:31:54 lead 改动的文件（`find -newermt` + `cmp`）与归档/仓库差异：

| 文件 | 05:31 工作区 | 归档（05:09/05:12 版） | 仓库 2fd6bb8 |
|---|---|---|---|
| `reports/M3_acceptance.md` | 647；平板“在 5G”；新增“第二轮独立审核”小节（NPU 80B/ht0-shadow/P3） | 旧版（640；平板回 2.4G；无新小节） | 旧版（640） |
| `out/README-M3.txt`、`out/说明.txt` | 647 | 640 | — |
| `out/pack.log` | M3e 4,539,500 | 4,539,244 | — |
| `out/build.log` | M3i 构建日志（04:38:25） | M3f（02:43:52） | — |
| `out/build/build-m3i.log`、`build-m3f.log` | 新增 | 无 | — |
| `patches-m3d/README.md` | 647 | 640 | `patches/kernel/README.md` 仍是 85 行旧版 |
| `reports/audit_m3i_r2_image_code.md`、`audit_m3i_r2_docs.md`（本文件） | 新增 | 无 | 无 |
| `RE_X3.md` | 内容同归档（mtime 变化） | 同 | 同 |

→ **归档/zip/仓库必须至少把这批工作区修改传播过去**（R2-07/20/23/25 的“工作区已修”部分即指此），否则“工作区/归档两套数字”会继续并存。归档 `sha256sum -c` 目前仍 3787/3787，只证明“旧版自洽”。

### 1.5 公开仓库（2fd6bb8）

- `git status --porcelain` 空；`main 2fd6bb8 [origin/main: ahead 2]`；`origin/main=d68bbb6`；commit 内容 = README/RE_X3/SANITIZATION/M3_acceptance/benchmark/flash_exec_log/audit_m3h_*×6/round1_summary/hit_condition/stock_table/patches README/experiments 两脚本/m3i-kernel.patch；`patches/kernel/m3i-kernel.patch` sha `59a7cff7…` = 工作区；`docs/reports/M3_acceptance.md` 含 §21、`RE_X3.md` 含 §15、`round1_summary` 在库、`SANITIZATION.md` 有历史泄露说明。
- 任务指定真实值 grep（当前树）：`02:11:22`=0、`02:aa:bb`=0、`f0:11:22`=0、`f0:11:22`=0、`203.0.113`=0、`2001:db8:1`=0、`f1ber@dm!n335590`=0、`change-me-wifi`=0、`X3`=0、`02aabbcc`=0、`11223344`=0、`ddee`=0；`5566`=3（均 sha256 十六进制或审核报告对 `02112233 5566` 的引述，非 MAC）。占位值齐备：`02:11:22:33:44:55` 9、`02:aa:bb:cc:dd:ee` 16、`f0:11:22:33:44:5x` 多数、`203.0.113.10` 20、`change-me-wifi`、`f1ber@dm!n334450` 82、`X3`/`X3_5G`、`hg2x0334450` 14、`F01122334450`。
- 仓库内 `README.md` L5/L7/L11 已写 M3i/900/边界/历史泄露；`patches/README.md` 列了 `m3i-kernel.patch`；`docs/reports/audit_m3h_*` 已脱敏（`203.0.113`→`203.0.113.10`、`X3`→`X3`、`02:aa:bb`→`02:aa:bb:cc:dd:ee` 等）。
- **但**：见 R2-04（脱敏回退）、R2-05（docs 未同步）。

### 1.6 诚实性核对（逐条）

| 项 | 核对结果 |
|---|---|
| 900 边界（IPv4 下行/手工 tc/必须含 MAC/60s 重绑/重启失效/root SSH/AP 桥接不自动） | **成立**：`benchmark §11` L112–125 完整命令+边界；`M3_acceptance §21` L278；`RE_X3 §15` L217；README L7/L9；out README L12；归档 00/02 L2。M3i 重绑已修并实测（run4）✓。 |
| 路由模式 IPv4 NAT 自动 offload“可能、未实测” | **如实**：§19 L232、§21 L308、README L7、out README L12、00 L2、02/【说明】L2；并注明 M3d 负面结论在 M3f 前。 |
| IPv6/3T/L2/DSLITE 走 CPU | **如实**：§21 L276/L310、benchmark §11 边界①、README、out README、00/02。 |
| NAT full-cone（ucode RFC5780） | **基本成立**：`stun.uc` 做 mapping+过滤+CHANGE-REQUEST（audit_m3h_docs P3-05 代码核对、gaps §“已核实”）；端口 57676 在 §20 L257 注明易变（56839/57249/57351）；但 RE_X3 §14 未写易变（R2-15），且“单次/单服务器/上游光猫 NAT/非端到端”限定未进文档（P3 提醒）。 |
| 设备名手动/旁路由无 DHCP 租约 | **如实**：§20 L247、§21 L311、README L9、out README L12。 |
| 04:39 rollback 后离线事故 | **已记录且未过度归因**：§21 L301（~20 分钟、未定位、未复现、断电可恢复、教训）、flash §14 L153/L156；未在 README/00 重复，可接受。 |
| 04:19 内核树被改（WIP `e9531f87`，未构建/未刷机） | **记录在 audit_m3h_code §9 + audit_m3h_docs 提示 2**；`m3f-kernel.patch` 仍 `9bebf783…`；M3i 时间线 04:19–04:27 与之一致；未发现“被当已发布”的表述。 |
| 轮 1 五报告计数 | **与报告头部一致**：image P0=0/P1=5/P2=11/P3=13；code P0=1/P1=4/P2=9/P3=7；docs 纯文档 P0=0 + P0-D1/P1=6/P2=8/P3=6；gaps P0=1/P1=6/P2=10/P3=8；runtime P0=1/P1=1/P2=4/P3=6（summary 写“P2/P3 若干”，R2-22）。 |
| 802.11k “审核更正” | **记录存在**：summary L39、§21 L287、RE_X3 L218 均写“gaps 的 802.11k 未下发不成立（hostapd conf 含 rrm_neighbor_report/rrm_beacon_report + bss_transition）”。host 侧支持：`m3i-rootfs/etc/config/wireless` L21–22/L52–53 有 `ieee80211k '1'`+`bss_transition '1'`；`ap.uc:413–414` 与 `hostapd.sh:897–909` 均映射到 `rrm_*`；`hostapd` 二进制含两字符串。但 gaps 报告本身未加更正注、亦无 `/var/run/hostapd-phy*.conf` raw 快照（R2-14）。 |
| 鉴权/凭据规则 | 归档/维修包含真实口令属设计（已注明“勿外传”）；**公开仓库**见 R2-04（含真实序列号、telnet 口令回退）。 |

## 2. 发现表

> 位置缩写：`A/` = `<archive>/`；`R/` = `leishen-x3-openwrt/`；`W/` = `x3-owrt/`。  
> 级别：P1=交付自相矛盾/安全或脱敏错误，应在 GO 前修；P2=事实性数字/证据/口径错误，应修；P3=小的一致性/可复现性项。

| ID | 级别 | 位置 | 问题 | 证据 | 修复 |
|---|---|---|---|---|---|
| **R2-01** | **P1** | `A/00-先看这里（X3大白话导航）.md` L10、L27、L28–35、L36–43、L45–46 | **归档第一入口下半部仍为 M3c/M3d 口径，与顶部 M3i 块直接矛盾**：L10 标题“2026-12-31 14:15 终版”；L27“一句话”说 M3i 却接“经独立审核(image/flash/wifi 轮2 全GO)后于 2026-12-31 11:09 刷入 B 槽：clean 首启 33/33、二次重启 33/33”；L28–35“现在怎么用”无 900/tc/路由/访客/STA 说明；L36“M3c 修了什么”未标历史；**L46 “`out/` = **M3c**”+ M3c 哈希**；L43 仍“STA/mesh/adhoc 不可用（AP-only）”；L6/L15 “M3e 404–640 / ~400–640” | 逐行读文件；顶部 L1 写 M3i；SHA 清单 `00` 项 OK；zip 内 `00` 与盘同字节 | 把 L28 起标“历史（M3c/M3d 时期）”，或重写：`现在怎么用` 增 900-tc 用法/路由/访客/STA；`关键产物` 改 `out/`=M3i（f97b31e9/2e763327/14b90cc3/c4d38880/five 0x454560…）；标题去掉“14:15 终版”；一句话落款改 M3i（2027-01-01 05:0x，41/41，两次刷入）；统一 M3e 口径；重算归档 SHA + 两个 zip |
| **R2-02** | **P1** | `A/03-给维修师傅的X3救砖说明/`（`00` L9/L19、`08` L3/L6、`09` L13、`05` L21）；`<archive-repair>/` 同；两个 03 目录 | **维修包仍 M3d/33-33/STA 不可用**：`08-设备信息卡` L3 “当前状态（2026-12-31 14:0x 起）：B 槽 = **OpenWrt M3d（最终版…）**”；`00` L9 “M3i … 首启/二次重启 **33/33**”（M3i 为 41/41，且无二次重启记录）；`00` L19 “OpenWrt（**M3d**）… **STA 模式不可用**（AP-only 镜像）”（M3e 起 STA 可用：wpa_supplicant 双实例 + 2.4G STA 实测）；`09` “【M3d 附加确认】”；`05` L21 “M3d 的 wpad 只起 hostapd…（AP-only）”；版本说明只覆盖 `11-参考资料`，未覆盖 08/09 | 逐行读；`diff -rq` 两目录；`08` 全文；00 L9/L19；M3e §16/§21 | 03/08 改“当前 = M3i（41/41；900 下行 ~941 with tc 规则；IPv6/NAT）”；00 L9 改 41/41（或写“两次刷入均 41/41”）、L19 改“OpenWrt（M3i）”并删“STA 不可用”（改“STA 2.4G 可；5G 弱信号未通”）；09/05 的 M3d 字样改“历史”或当前；重算 03 两份 SHA + 维修 zip |
| **R2-03** | **P1** | `W/reports/flash_plan.md` L3、L99、L101、L111、L116（归档 `02/reports`、仓库 `docs/reports` 同） | **runbook 仍“当前设备 = M3c；out/=M3c”**：L3 “…11:09 已刷入 B 槽；clean 启 33/33、二次重启 33/33；**当前设备 = M3c 在 B 槽运行**；A 槽原厂保留”；L101 “当前 M2 产物（out/）…”；L111 “当前 M3b 在 B”；L116 “产物（out/=M3c）”；无 M3i/M3f/M3h 章节；而 README §5 写“务必先读 flash_plan.md” | 逐行读；`grep '^#'` 确认只到 §7.8 M3c | 顶部加 M3i 状态块（当前=M3i；out=M3i；flash 流程见 `flash_exec_log §14`）；§6/§7 的“当前”改“当时”；§7.8 标历史；或在 §0 前加“本文 M3c 为止为历史；M3i 见 `M3_acceptance §21`/`flash_exec_log §14`”。重算归档 SHA/zip/仓库 |
| **R2-04** | **P1** | `R/docs/RE_X3.md` L10、L25、L83–84；`R/docs/reports/flash_exec_log.md` L52/53/59/64；`R/docs/reports/audit_m3h_runtime.md` L15/L48/L76/L102；`R/docs/reports/audit_m3h_gaps.md` L158；`R/docs/RE_X3.md` L210、`M3_acceptance` L245/246/256、`audit_m3h_code` L183、`audit_m3h_runtime` L72/75/76；`R/docs/SANITIZATION.md` L3；`R/README.md` L66 | **2fd6bb8 脱敏相对 9efda36 是回退 + 声明不实**：RE_X3 L10 真实序列号 `X3SN000000000000`（9efda36 为 `X3SN000000000000`）；L25 真实 telnet 口令 `hg2x0334450`（9efda36 为 `hg2x0334450`；且与同句占位 MAC `f0:11:22:33:44:50` 推导的 `hg2x0334450` 自相矛盾）；flash L52/53/59/64 真实客户端 MAC `02:66:77:88:99:aa`×4、`02:77:88:99:aa:bb`×2、`02:ab:cd:ef:01:23`×1（9efda36 为 `02:00:00:00:00:11..16`）；audit_m3h_runtime 新增真实 `02:02:02:fe:ef:f2`×2 及真实 GUA IID（`2001:db8:feef:f273`、`2001:db8:49d0:20f6`、`2001:db8:ded1:572e`、`2001:db8:d153:d5d9`）；`f211:22ff` 1 处（gaps L158 的 grep 指令本身）；占位 GUA 非法/残缺 `2001:db8:1:2::1`、`2001:db8:1:2::1`（保留真实尾 `4450`；RE_X3 L210、M3_acceptance L245/246/256、audit* 多处）；主机路径 `<workspace>/...` 仍在 RE_X3 L83–84 与 3 份 audit；`SANITIZATION` 称“当前树已全部替换为占位值/主机路径已替换”不成立 | `git show 9efda36:docs/RE_X3.md \| sed -n '10p;25p'` vs 当前；`git show 9efda36:docs/reports/flash_exec_log.md \| sed -n '52p;59p;64p'`；当前 grep 计数；`git show 9efda36:docs/reports/M3f_900.md` 无（新文件）；`grep -rn '<vol1>' R` | 从 9efda36 取回占位串：serial→`X3SN000000000000`、telnet→`hg2x0334450`；客户端 MAC→`02:00:00:00:00:xx`；GUA→合法占位（如 `2001:db8:1:2::4450` 或 `2001:db8:1:2::1`，勿保留 `::::`/`4450` 尾巴）；`02:fe…`→`02:aa:bb:cc:dd:0x`；GUA IID 全换占位；`f211:22ff` 改成“`f211`…（见上）”或拆写；`<vol1>/...`→`<workspace>/...`；更新 SANITIZATION 措辞（“完整主机/平板/设备 MAC、序列号、telnet 口令、公网 IP/GUA 前缀已替换；随机客户端 MAC/截断前缀/内网 IP 保留”）；**push 前必做**（当前 origin 仍是 d68bbb6，2fd6bb8 未推） |
| **R2-05** | **P1** | `R/docs/reports/README.md` L4；`R/patches/kernel/README.md`（85 行）；`R/docs/INDEX.md` L21、L30–34；`R/docs/reports/M3f_900.md` L15/L45；`R/README.md` L33、L44、L53 | **公开仓库 docs 未完全同步（与 README“M3i 当前”自相矛盾）**：`docs/reports/README.md` L4 仍“**当前设备 = M3b** 在 B 槽运行（01:41 刷入…33/33…）”（工作区/归档同名文件已 M3i 头）；`patches/kernel/README.md` 仍是 85 行旧 `patches-m3d` README（无 §9 M3f、无 §10 M3i、无“当前交付=m3i”、仍“M3e 内核改动/实验”口径）；`docs/INDEX.md` 只列 `M3_acceptance §14–§18`、审核列表无 `audit_m3h_*`；`M3f_900.md` 仍“M3e 404–640/~400–640”，无“M3f 有 P0 禁读/M3i 已修”提示（README L8 却链它作 900 详情）；README §2 L33/§4 L53 仍“m3e-kernel.patch = 最终内核改动”，§3 L44 仍“§16 M3e、§18 900 第四轮” | 逐文件读；`grep -n '^## ' R/patches/kernel/README.md` 到 §8；`wc -l`=85；`diff -u W/patches-m3d/README.md <(git show HEAD:patches/kernel/README.md)` | 仓库补一个 commit：同步 `docs/reports/README.md`（M3i 头 + 把 §2–§4 标 M2/M3b 历史或改 §2 为 M3i）、`patches/kernel/README.md`（取 `patches-m3d/README.md` 109 行版并脱敏）、`docs/INDEX.md`（§19–§21、audit_m3h_*、m3i）、`M3f_900.md`（标“M3f 首版/历史；P0 见 §21；M3e 404–570”）、README §2/§3/§4 的“最终内核改动 = m3i-kernel.patch”；补 `experiments/x3-offload-experiments-m3{t,y,z}.patch`（或说明未导出） |
| **R2-06** | **P2** | `W/reports/flash_exec_log.md` L155；`W/reports/audit_m3h_round1_summary.md` L50；`W/patches-m3d/README.md` L108；`A/00…` L1；`A/02…/【说明】这是啥.txt` L1；仓库同文件 | **M3i run3 “末 3 窗 941/930/944→941” 与 raw 不符**：raw `_m3i_run3.txt` 末 3 窗 = **930 / 944 / 941**（22–24=941、24–26=930、26–28=944、28–30=941；15 窗，均值 802）。正确写法已在 `out/README-M3.txt` L10、`out/说明.txt` L10（“末 3 窗 930/944/941”）与 `M3_acceptance §21` L297（全窗） | `python3` 重新解析 raw；`grep -rn '941/930/944'` 5 文件 + 仓库 2 文件；`grep -rn '930/944/941'` 4 文件 | 5 处（+仓库 2 处）统一改“末 3 窗 930/944/941”（或直接写末 4 窗“941/930/944/941”）；rebuild 归档 SHA/zip；仓库 commit |
| **R2-07** | **P2** | **归档/仓库**：`A/02…/【说明】` L7、`A/02…/…`（`M3_acceptance`/`out/README-M3`/`out/说明`/`patches-m3d/README` 的 05:09 版）、`R/docs/reports/M3_acceptance.md` L304、`R/patches/README.md` L6；**工作区 05:31 已修**：`W/reports/M3_acceptance.md` L304、`W/out/README-M3.txt` L1/L11、`W/out/说明.txt` L1/L11、`W/patches-m3d/README.md` L99 已改 **647 行** | **“640 行”与实物不符**：`m3i-kernel.patch` 实为 **647 行**（`wc -l`；= `m3-work/src/kernel-git diff` 逐字节，sha `59a7cff7…`）。05:31 工作区已改 647；**归档（05:09/05:12）与仓库 2fd6bb8 仍是 640**（归档 SHA 内 `02/…/【说明】` L7“全量 640 行”、`02/out/README-M3` L1 等） | `wc -l`、`cmp`、`sha256sum`；`grep -rn '640 行'` 05:33 时仅归档+仓库命中（工作区 0）；`diff -u 归档 out/README-M3.txt` 显示 640→647 | **重建归档 + 两个 zip + 仓库 commit** 以传播 05:31 的 647；rebuild 后 `grep -rn '640 行'` 应为 0 |
| **R2-08** | **P2** | `W/reports/M3_acceptance.md` L258、L305 | **M3h 900 复测的出处写错 + 句子损坏**：L305 把 `_m3h_run.txt` 列为 `reports/raw/` 原始日志，但 `reports/raw/`（及归档）**无此文件**（旧 `/tmp/_m3h_run.txt` 内容是 `adb: device 'TABLET-SERIAL' not found`，不是 iperf）；复测数字（414；351→…→942/941；787）实际只在 `audit_m3h_runtime.md` §3（无 raw iperf 文件）；L258 括号/句读损坏：“…（**后补**：…；M3i 复测见 §21）942 ✓，`benchmark.md §11`）。 | `ls reports/raw \| grep m3h` 空；`grep -rn '_m3h_run' reports` 仅 L305；`grep -n '414\|787\|351' audit_m3h_runtime.md`；读 L258 原文 | L305 改为“M3h 复测：`audit_m3h_runtime.md §3`（现场会话；未单独归档 iperf raw）”；L258 重写为通顺句（删悬挂的“942 ✓，`benchmark.md §11`）”）；归档 SHA/zip；仓库 commit |
| **R2-09** | **P2** | `W/tools/x3_flash.py` L36/L425–426/L582；`W/reports/M3_acceptance.md` L293（41/41）；`W/reports/flash_exec_log.md` L154；`W/out/README-M3.txt` L10；`A/00` L1；`A/02…/【说明】` L7；`A/03…/00` L9；`R/tools/x3_flash.py` | **“postcheck 41/41”不可按默认命令复现**：`M2_TCLINUX` 仍 M2 值 `0x39f1fc,…`；不传 `--tclinux 0x454560,0x6d5c,0x44d48f,0xcc,0x5c6a3a`（或 `X3_TCLINUX`）时 `cmdline tclinux_info B` 一项必 FAIL → 40/41。用户文档只写“postcheck 41/41”，未给命令；只有 `audit_m3h_round1_summary` L31 记“默认 five 旧、postcheck 仍 41 项” | `grep -n M2_TCLINUX tools/x3_flash.py`；`sed -n '425,426p'`；全文 grep “--tclinux” 在 M3i 段无 | 二选一：① 把 `M2_TCLINUX` 默认改为 M3i five（或从 `out/` 读取）；② 在所有“41/41”处写明“`--tclinux 0x454560,0x6d5c,0x44d48f,0xcc,0x5c6a3a`”；并在 §21“仍未做/限制”写“postcheck 41 项不含 M3f/M3h/M3i 新特性” |
| **R2-10** | **P2** | `R/README.md` L5 | **README 对 M3i 的验证状态 over-claim**：“（B 槽跑 OpenWrt，A 槽原厂完整保留；`postcheck` 41/41、**二次重启 41/41、自动回退验证通过**）”；M3i 记录只有“两次刷入 41/41”（§21 L293）、**无**二次重启 postcheck、**无** M3i 自动回退复测（“自动回退验证通过”是 M3e §16 的结论）；同句“P0/P1/P2/P3 修复已并入”与 summary 中 P2-5（NPU）、P2-7/8（postcheck）未改不符 | `sed -n '5p' R/README.md`；`grep -n '二次重启\|自动回退'` 在 M3i 段无；summary L29/L31 | README L5 改为“postcheck 41/41（两次刷入）；二次重启/自动回退沿用 M3e 结论（M3i 未重跑）；P0/P1 与 P2/P3 已修项见 §21，未改项（NPU 80B、postcheck 41 项）见 summary”；仓库 commit |
| **R2-11** | **P2** | `A/00` L6/L15；`W/reports/hit_condition_re.md` L353；`W/reports/benchmark.md` L109/L135；`W/reports/M3_acceptance.md` L162；`W/out/README-M3.txt` L16；`W/out/说明.txt` L16；仓库同 | **M3e “404–640 / ~400–640” 残留，与更正的 404–570 自相矛盾**：`00` M3f 块“M3e 404–640”、M3e 限制“~400–640”；hit_condition L353“M3e 404–640”；benchmark §10 L109“AP 下行仍 ~400–640”（本节实测 404/502/570/459）；§11 L135“不加规则 ~400–640”（同节表写 404–570）；§16 L162“~400–640”；out README/说明 M3f 块“限制 ~400–640”；另 M3f“稳态 940–942”（benchmark §11 标题、00 L6）与 raw 938–942（§19/README/out README）不统一 | `grep -rn '404–640\|400–640'`；`4,539,500`/raw 表；M3f raw 末 3 窗含 938/939 | 统一为“M3e ~400–570（4 主轮 404–570；另 390/398）”；benchmark §10/§11/§16、hit_condition、00、out README/说明同步；M3f 稳态统一“938–942（典型 941）”；归档 SHA/zip/仓库 commit |
| **R2-12** | **P2** | `W/reports/README.md` L4、L6、L25–40；`A/02…/reports/README.md` 同 | **reports/README 仅换了 M3i 头，正文仍是 M2 时代**：L4 写“当前=M3i”，但 §2 L25 “**最终产物（`../out/`）**”列 M2 的 `45b80f88…/4eb1af15…/30b0a1c9…`（与 out/=M3i 矛盾）；§3 “审核闭环（截至 20:20）”只到 M2；§4 M2 重建；L6 表仍把 flash_exec_log 描述成 “8/8”；缺 M3e/M3f/M3h/M3i 条目与 audit_m3h_* | 读文件；`grep -n '^## '`；对比 out/=M3i | 把 §2–§4 标“历史（M2/M3b 时期）”，§2 改为“M3i 产物见 `../out/说明.txt`/`M3_acceptance §21`”，§1 表补 M3f/M3h/M3i 与 audit_m3h_*；归档 SHA/zip；仓库 commit |
| **R2-13** | **P2** | `W/reports/raw/README.md`（仅 M3c）；`W/reports/raw/`；`W/reports/M3_acceptance.md` L273/L277/L289–305；`W/m3-work/SCRATCH-only.txt`；`W/m3-work/m3i/pack`、`m3f/pack`、`m3g/pack`、`m3h/pack`；`W/reports/flash_exec_log.md` L151–153 | **M3i 证据链/工作区：** ① `raw/` 只有 iperf（`_m3i_run1/3/4`）；M3i 的 postcheck 41/41、debugfs 三文件、regs=stock、`entries 00018 BND`、M3i#1 第二跑 404、uptime 165.63→165.70、04:39 时间线**均无 raw**（与 M3c/M3d 有 postcheck raw 不同；image/code 第二轮审核也记“M3i#1 产物无存证”）；`raw/README.md` 未列 m3d/m3f/m3i/hitcond；② M3i#1 中间产物（Image `4cfef489…`、pack KernelB `b7927784…`、five `0x453558…`）**未保留**；flash §14 L151 “`m3i/root.squashfs … → pack`”易被读成 `m3-work/m3i/pack`，但该目录是 12-31 20:48 的 **M3e+流哈希旧实验包**（KernelB `62feb4c8…`、RootfsB `c6818b02…`=M3e）——`m3f/pack`（`cba8655e…`）、`m3g/pack`、`m3h/pack`（`f78f50ab…`）同为旧实验包（正式包在 `m3f-900/`、`m3h-ipv6nat/`、`m3i-fix/`）；③ `SCRATCH-only.txt` 仍“发布口径以 x3-owrt/out（= **M3e**）为准”，未列 m3f/m3h/m3i 发布包 | `ls reports/raw`；`grep -n 'uptime\|165.63\|00018\|41/41' §21`；`sha256sum m3i/pack/*`；`ls -la m3-work/m3i*/`；`cat SCRATCH-only.txt`；`audit_m3i_r2_image_code.md` P3 节 | 归档补 `raw/m3i_{postcheck,debugfs,regs,flows,entries,dmesg}.txt`（或 doc 注明“会话记录、未归档”）；更新 `raw/README.md`；`m3i/pack` 改名 `m3i-exp-20261231`、`m3f/pack`→`m3f-exp`、`m3h/pack`→`m3h-exp`（或加 README 说明）；SCRATCH-only 更新为 M3i；flash §14 写明中间 pack 未保留、最终 pack=`m3i-fix/pack` |
| **R2-14** | P3 | `W/reports/audit_m3h_gaps.md` L19/G9、L124；`R/docs/reports/audit_m3h_gaps.md` 同 | **802.11k 更正未回写进 gaps 报告**：gaps 仍写“802.11k 实际未下发（真缺口）”，无内联更正；summary/§21/RE_X3 已更正 ✓；host 侧映射代码/配置/字符串支持更正，但**无设备 `/var/run/hostapd-phy*.conf` raw 快照**，更正本身缺原始证据（gaps 声称读过 conf） | `sed -n '124p' audit_m3h_gaps.md`；`grep -rn 'rrm_neighbor' M3_acceptance.md`=仅 §21；rootfs wireless/ap.uc/hostapd.sh/hostapd strings 复核 | 在 G9 行与 §表格行加“【已更正 05:1x：M3i 复核 hostapd conf 含 rrm_*；本条的‘未下发’不成立；见 summary/§21】”；并把 `/var/run/hostapd-phy0.conf` 相关行存 `raw/m3i_hostapd_conf.txt` |
| **R2-15** | P3 | `W/RE_X3.md` L210 | §14 写 `public_port=57676` 未注“易变/后测 56839/57249/57351”（§20 L257 已注；57676 无 raw） | `sed -n '210p'` vs `sed -n '257p' M3_acceptance.md` | 改为“当次 57676（每次探测/重启变；后测 56839/57249/57351）” |
| **R2-16** | P3 | `W/reports/audit_m3h_runtime.md` L155；`W/RE_X3.md` L205；`W/reports/benchmark.md` L133；`W/reports/M3_acceptance.md` L199/L224；`W/out/README-M3.txt` L6 | **irq36 口径**：runtime L155 称“WLAN 中断是 42 … **不是** M3e/M3f 报告里写的 irq36（编号随构建/内核变）”；但 raw `m3c_wifi_cpu_sample.txt` L5：`36 airoha_eth.0`、`42 mt7915e`——M3e/M3f 的 irq36 是 **eth** 中断，不是 WLAN；两处并不矛盾，runtime 括注有误导；M3f 的 `irq36 1400–2282/s` 无 raw（只 §19/benchmark/offload §13/RE_X3/README 叙述） | `grep -n 'irq36\|GICv3' raw/m3c_wifi_cpu_sample.txt audit_m3h_runtime.md`；raw 无 irq 采样 | runtime 括注改为“irq36=airoha_eth、irq42=mt7915e；本轮未采 eth irq，故不作 irq 对比”；M3f irq36 数值标“会话记录、未归档” |
| **R2-17** | P3 | `A/03…/00` L9；`W/out/README-M3.txt` L30；`W/reports/README.md` L4；`W/reports/audit_m3h_round1_summary.md` L22（933 稳态 941×3） | **M3i 900 区间口径**：03/00 与 out README L30 写“900 下行 932–942”；M3i run3 稳态含 930/944（930–944），932–942 只匹配 run4；建议“run3 930–944 / run4 932–942（典型 ~941）”；93× 等等同 | raw run3/run4 表 | 统一“稳态 ~941（run3 930–944、run4 932–942）”；或删区间只写“~941” |
| **R2-18** | P3 | `W/out/README-M3.txt` vs `W/out/说明.txt` | **两份 out 说明分叉**：README 多“补充 23:45（第四轮）”块；README L34 “M3c = …” 无“历史”前缀（说明 L39 为“【历史：M3c…】”）；README L12/说明 L12 用 `reports/...`（out/ 下应 `../reports/...`）；三块“补充”未标历史 | `diff README-M3.txt 说明.txt`；`grep -n '【历史'` | 同步两份（建议都保留第四轮块并标“历史”）；M3c 块统一加“历史”；相对路径统一 `../reports/...` |
| **R2-19** | P3 | `A/03…/` vs `<archive-repair>/`；`A/03…/00` L32–33 | **两份“03”差 4 文件**：仅维修目录有 `10-备用/SHA256SUMS.txt`、`11-参考资料/stock_foe_dump_analysis.md`、`11-参考资料/patches-m3d/experiments/x3-offload-experiments-m3o.patch`、顶层 `SHA256SUMS.txt`；03/00 L32 称 10-备用含 SHA256SUMS，但归档 03 副本没有；L33 称 11-参考资料只有 3 文件，实际 64 | `diff -rq`；`ls 11-参考资料 \| wc -l`；`ls A/03…/10-备用` | 把 4 文件补进归档 03（或改 00 文案）；归档 SHA/两个 zip 同步 |
| **R2-20** | P3 | `A/out/pack.log`（05:09 旧版）；`W/out/pack.log` 05:31 已修 | M3e 行 “`KernelB.bin 4,539,244B`” 实际是 FIT total（`0x45436c`）；真实文件 **4,539,500B**（HDR2 `0x45446c`）。05:31 工作区已改 `KernelB.bin 4,539,500B …`（L19/L22 均 4,539,500）；**归档/zip 仍是 05:09 旧版 4,539,244**（待重建）；与 out-m3e、§16、RE_X3、out README 的 4,539,500 一致 | `stat -c %s out-m3e-*/KernelB.bin`=4539500；`grep -n '4,539' 归档/out/pack.log`=4,539,244 vs `W/out/pack.log`=4,539,500 | 重建归档/zip 传播 05:31 的 pack.log；rebuild 后 `grep '4,539,244'` 应为 0 |
| **R2-21** | P3 | `W/reports/mt7915_whnat_tx_design.md` L4；`W/reports/flash_exec_log.md` L95 | 历史文档仍写“设备当前 = M3e…~400–640”（设计文档，Dec 31 17:04）；flash §8（M3b 历史节）“产物（out/ 当前 = M3b）” | `sed -n '4p'`；`sed -n '95p'` | 改“当时”；或标题加“历史（M3e 时期）”；不影响当前口径 |
| **R2-22** | P3 | `W/reports/audit_m3h_round1_summary.md` L8–10、L14–15 | 计数细节：runtime 行“P2/P3 若干”（报告为 P2=4、P3=6）；“19:58:40” vs runtime 头部“19:58:41”；docs 行“P0=0（…跨团队…记 P0）”与 docs 报告“0 纯文档 P0 + P0-D1”表述略绕 | 五报告头部；summary 表 | 可选：runtime 补“P0=1/P1=1/P2=4/P3=6”；统一 19:58:40/41；docs 行写“纯文档 P0=0；跨团队风险记 P0-D1” |
| **R2-23** | P3 | `W/out/build/build-socket-so.sh`；`W/out/build.log`（05:31 已换 M3i）；`W/m3-work/m3i-rootfs`；归档（05:09 旧版仍 M3f build.log） | 复现性：`build-socket-so.sh` 依赖 `ucode-2026.12.13~fda347dd.tar.zst`（工作区 `x3-owrt/openwrt/dl/` 有 720,956B，**归档未含**）；`m3i-rootfs` 树未归档（只归档 `mksquashfs-m3i.log`）；**05:31 工作区已把 `out/build.log` 换成 M3i 构建日志（`EXIT=0 2027-01-01T04:38:25`），并新增 `out/build/build-m3i.log`（同 5,353B）、`build-m3f.log`（6,512B）**；但归档/zip 仍无这两个新日志（`out/build.log` 仍 M3f），且 `build/SHA256SUMS.txt`（19 项）不含新日志 | `ls -la out/build/build-*.log out/build.log`；`tail -1 build-m3i.log`；`grep -c ': OK'`=19；`ls 归档/…/out/build` | 重建归档/zip 传播 05:31 的 build 日志；可选把 `build-m3f.log`/`build-m3i.log` 加入 `build/SHA256SUMS.txt`；归档补 `ucode-*.tar.zst`（或写下载方式+sha） |
| **R2-24** | P3 | `W/reports/M3_acceptance.md` L305 | “`_m3i_run1.txt`（14s 绑定跑 911）”：实际 14s 末窗 911、**均值 723（sender）/721（窗）**；易误读为 14s 均值 911 | raw run1：481…911，汇总 723/722 | 改“14s（绑定测试；末窗 911、均值 723，非 900）” |
| **R2-25** | P3 | `W/reports/M3_acceptance.md` L307–312 + 05:31 新增“第二轮独立审核”小节；`W/out/README-M3.txt` L12；`W/out/说明.txt` L12；`A/00` L1；`A/02…/【说明】` L7 | **已知剩余项声明不完整**：① `NPU 80B init` 未改 → 05:31 已写入 §21 新“第二轮独立审核”小节（“NPU 仍按 80B 做 HWNAT_INIT…当前无实害；声明在此”）✓，但 `out/README-M3.txt`/`说明.txt`/`00`/`02` 的“限制”仍无此条；② `postcheck` 41 项不含 M3f/M3h/M3i 新增项、且默认 five 仍是 M2（R2-09）→ 仍只在 `audit_m3h_round1_summary` L31，§21/out README/00/02 未写；③ `hw_to_sw_idx`/80B 旧注释等已由 05:31 §21 P3 记录 ✓ | 05:31 后 §21 新节；summary L29/L31；out README/说明 L12 无 NPU/postcheck；03/00、00 L1 无 | 在 out README/说明/00/02 的“限制”各加：NPU 80B（记录）、postcheck 41 项+默认 five（R2-09）；重建归档/zip/仓库 commit |

## 3. 建议的修复顺序（最小闭环）

0. **先传播 05:31 工作区修订**（本报告 05:36 快照时尚未传播）：`M3_acceptance.md`、`out/README-M3.txt`、`out/说明.txt`、`out/pack.log`、`out/build.log`、`out/build/build-m3i.log`、`out/build/build-m3f.log`、`patches-m3d/README.md`（及两份第二轮审核报告是否入归档由 lead 定）→ 重生成归档 `SHA256SUMS.txt` + 重建两个 zip；否则本轮文本修复会与这批次再冲突、`/tmp` 对账会出现“工作区 647/归档 640”的假差异。
1. **改文本**（不动镜像/设备）：
   - 归档 `00` 下半部（R2-01）→ 03/08/09/05/00（R2-02）→ `flash_plan`（R2-03）→ `reports/README`（R2-12）→ `raw/README` + `SCRATCH-only` + m3-work 命名（R2-13）→ 数字类 R2-06/07/08/11/20/24。
   - 全局对账（归档 + 仓库）：`grep -rnE '941/930/944|640 行|404–640|400–640|_m3h_run|当前设备 = M3c|out/` = \*\*M3c|当前.*M3d|M3b 在 B|M3e 404|33/33'`，目标 0 命中（历史块内“M3e 404–640”等按 R2-11 统一改写）。
2. **重算**：`cd A && sha256sum -c SHA256SUMS.txt` 重生成（3787 行）→ 重建两个 zip（`unzip -t` + 抽查）→ 重算 03 两份 SHA（若同步 4 文件）→ 仓库 commit（R2-04/05/10 一并）。
3. **仓库 2fd6bb8 修正**：从 9efda36 取回占位（serial/telnet/客户端 MAC），修 GUA 占位与 `<vol1>` 路径，改 SANITIZATION 措辞；同步 4 份旧文档；**push 前**用 `grep -nE 'X3SN00|hg2x0334450|334450|02:11:22|02:aa:bb|f0:11:22|58\.16\.111|2001:db8:1|f211:22ff|<vol1>|02:02:fe'` 归零；带凭据处理 d68bbb6 历史（已知）。
4. 改完后重跑本清单的 §1 复算项（尤其 `sha256sum -c`、zip 逐成员、raw 对账）；并注意 `out/build/SHA256SUMS.txt` 目前 19 项不含 05:31 新增的两个 build 日志（可不加，但要在 README 说明“build-*.log 未入清单”）。

**若只做 P1（可把“文档/归档/仓库”判为 GO-with-notes 的下限）**：R2-01、R2-02、R2-03、R2-04、R2-05（外加 §3 第 0 步的归档/zip/仓库传播）。但 R2-06/07/08/09/10 是用户可直接看到的事实错误/过度声明，建议一并修。

## 4. 未复核 / 限制

- **设备侧全部结论未独立复跑**（按题目要求主机只读）：M3i 两次刷写与 postcheck 41/41、debugfs 三文件读取、regs=stock、`entries 00018 BND`/`flows hash=0018`、重绑（run4 的第二跑）、IPv6 GUA、NAT full-cone、`/root`/tc/rmmod/dmesg、04:39 离线时间线与断电恢复——本审核只核到“文档/raw/报告”层面；raw 只有 iperf（R2-13）。其中 run3/run4 的 iperf 数字与 raw 一致；其余为会话记录。
- **M3f/M3h 的 Image 哈希**（`b8786a1b…`）未从无到有重算（out 只保留最终 Image `ad0e5264…`；M3f/M3h KernelB 的 FIT 相同性由 `cmp` 仅 2 字节差间接支持）；M3f/M3h 的 `irq36`、postcheck、flows 无 raw。
- **GitHub 远端状态**：本地 `origin/main=d68bbb6`、`main` ahead 2（2fd6bb8），未联网验证远端；push 阻塞按已知处理。
- **未改动任何交付物**：本报告不进入归档 SHA/zip，也不进入仓库；上述修复需 lead 执行后重跑校验。
- **并发修改**：05:31:54 工作区 `x3-owrt/` 的修订由 lead 完成（非本审核）；本审核在 05:33–05:35 对修改后的工作区逐项复核并更新了本报告（647/pack.log/build 日志/NPU 声明/平板 5G 均已核）；归档/zip/仓库截至 05:36 仍是 05:09–05:12/2fd6bb8 旧版，故 R2-01/02/03/04/05/06/07/08/09/10/11/12 等“待传播”结论以后续重建为准。
