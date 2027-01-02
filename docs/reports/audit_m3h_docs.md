# M3h 阶段文档 / 归档 / 公开仓库一致性审计（audit_m3h_docs）

- **审计对象**：`ai/x3-owrt/`（`out/`、`reports/`、`RE_X3.md`、`patches-m3d/`、`m3-work/`）、归档 `雷神X3-逆向与移植/`（+ 两个 zip）、公开仓库本地副本 `ai/leishen-x3-openwrt/`（`origin/main` d68bbb6 = 已推送；本地 main 9efda36 = 未推送）。
- **审计时间**：2027-01-01 03:54–04:35 CST（`2026-12-31 19:54–20:35 UTC`）。**只读**：未刷写、未改 `out/`/归档/仓库/设备配置；设备侧仅 SSH `cat/read`、`ip`、`sysctl`、`sha256sum`、`logread`、`tc show`、`ls`，**未读 `ppe/entries|bind|raw`**；唯一 `ppe/*` 读取是 `20:09:01 UTC` 的 `head -5 /sys/kernel/debug/ppe/flows`（两次重启之后，设备保持 uptime 10 min 未重启）。本报告是唯一新增文件。
- **方法**：逐条复算（`sha256sum`/`cmp`/`od`/`x3_verify_out.py`/`x3_image_pack.py`）、解包核对（zip 逐成员 vs 目录）、跨文件引用扫描、git 全历史 grep、只读读取设备 `/usr/share/maofan/stun.uc`、`/tmp/maofan-nat.json`、`/etc/sysctl.d/80-x3-ipv6.conf`、`ip -6`、`tc`、`/tmp/dhcp.leases`、主题文件等。未复跑 iperf。
- **结论**：**0 个纯文档 P0；6 个 P1（含 1 个跨团队 P0 级“安全警告/文档口径”问题，见 P0-D1，代码缺陷本身由 code/runtime 审计负责）；8 个 P2；6 个 P3。** 产物哈希/尺寸/five 复算、归档 `SHA256SUMS` 与两个 zip 完整性、公开仓库口令/SSID/密钥脱敏、900 原始 iperf 证据均通过（详见 §5/§6）。

> **重要：审计期间发生了两件会改变审计结论的事**
> 1. **设备两次重启**：`19:56:26 UTC`（03:56:26 CST，`audit-m3h-gaps` 的 `head -c 800 /sys/kernel/debug/ppe/bind` 触发）与 `19:58:40 UTC`（03:58:40 CST，`audit-m3h-runtime` 的 `head -20 /sys/kernel/debug/ppe/entries` 触发；两次均经 runtime 与 gaps 对账确认，非本审计/非 code/image）。重启后设备**仍是 M3h 且状态完整**（`bootflag=1`、B five `0x5cf64a`、GUA、`accept_ra=2`、`socket.so 13f93bd8…`、NAT 自动重建 `full-cone/203.0.113.103/57249`、`/root` 空、无 tc 规则）。这构成 M3h **真实二次重启后持久**的额外实测（文档未记录，见 P2-03），也两次独立复现了 P0-D1（读 ppe debugfs → panic → 重启）。
> 2. **工作区内核树在 04:19 CST 被改**（非本审计）：`m3-work/src/kernel-git` 的 `airoha_ppe.c`（04:19:04）与 `airoha_ppe_debugfs.c`（04:19:13）新增 `i==0x7fff || 0x200..0x3fff` 跳过 + `PPE_ENTRY_SIZE=80 / PPE_ENTRY_SIZE_SOC(7523→64)` 重构；`git diff` 现为 `e9531f87…`（4 文件 291+/67−），**≠ `m3f-kernel.patch` `9bebf783…`**；运行中的 Image `b8786a1b` 早于它。见 P0-D1 / P2-07 / P3-02。

---

## 1. 发现总表

| ID | 级别 | 文件 + 位置 | 问题（一句话） | 证据 | 建议修复 |
|---|---|---|---|---|---|
| **P0-D1** | **P0（文档/安全口径，跨团队）** | `x3-owrt/reports/M3_acceptance.md` §19 L212/L235、§18 L193；`patches-m3d/README.md` §8 L85；`M3_acceptance.md` L212 vs L162；M3f/M3h 用户文档（`out/README-M3.txt`、`out/说明.txt`、`00-…md`、`RE_X3.md` §13）均无警告 | 文档只警告“**实验内核**上 `cat ppe/bind` 会挂死重启、仅实验用勿发布”，并称 M3f “实验旋钮/打印均已剥离（干净）”；但**已发布的 M3f/M3h 内核**（b8786a1b = `m3f-kernel.patch` 9bebf783，**无** 0x7fff 跳过）读 `ppe/entries` 也会 panic→重启（runtime 19:58:40 已确证）；且 `x3l2dbg` 打印仍在 Image 中（M3e 遗留、§16 自己写过“仅 1 条限速打印”）。用户文档没有“勿读 ppe/{entries,bind,raw}”的警告 | `m3f-kernel.patch` 无 `0x7fff`；`strings out/build/Image` 有 `x3l2dbg: subflow commit sw=%u`；`git diff`（04:19 前）= `9bebf783…`；04:19 树才加入 skip；runtime/code 审计现场确认 | ① 立即在 `out/README-M3.txt`/`说明.txt`/`00`/`M3_acceptance §19/§20`/`RE_X3 §13/§14` 加粗警告：**M3f/M3h 上不要读 `ppe/{entries,bind,raw}`（会重启）；`flows/regs/whnat` 安全**；② 把 04:19 的修复构建成新 Image、刷机验证、重算 M3f/M3h 产物与 five/哈希，再更新全部文档/out/归档；③ 修掉 §19 L212“打印均已剥离”错误（或说明保留 1 条 x3l2dbg）；④ 重新审计（本报告不覆盖新内核） |
| **P1-01** | P1 | `leishen-x3-openwrt/README.md` L5–8/L31/L51；`docs/reports/M3f_900.md` L3/L25；`docs/reports/M3_acceptance.md` L168/L175/L189/L194（止于 §18）；`docs/RE_X3.md` L171/L186/L193–198（止于 §12.10）；`docs/INDEX.md` L12/L21；`docs/reports/README.md` L4；`patches/README.md` L6–7；`patches/kernel/README.md`（85 行，无 §9） | **本地未推送提交 9efda36 的公开仓库自相矛盾**：README/M3f_900 说“900 已达成/M3f 已上机”，但仓库的 `M3_acceptance.md` 末句仍是“900 **仍未达成**/设备已恢复 M3e”，`RE_X3.md` 末节同样“900 仍未达成”；`M3f_900` 的“内部工作区对应 §19/§13”在仓库里不存在；INDEX/阅读顺序仍只到 M3e；README §2/§4 与 `patches/README.md` 仍写“最终内核改动 = `m3e-kernel.patch`”；仓库 `patches/kernel/README.md` 是 85 行旧版（无 M3f §9，且 §8 重复） | 见 §5.1；`git show --stat 9efda36` 只改 README、M3f_900、m3f-kernel.patch 三文件；`origin/main`=d68bbb6（M3e 自洽）；`git branch -vv`：`main` ahead 1 | 推送前必须：在仓库 `M3_acceptance.md` 加“本文为 M3e 快照；M3f 见 M3f_900”顶栏或同步 §19/§20；`RE_X3.md` 同步 §13/§14；更新 INDEX、`reports/README.md`、`patches/README.md`、`patches/kernel/README.md`（补 M3f §9、去重复 §8）；最终内核改指 `m3f-kernel.patch`；否则保持 origin=d68bbb6 勿推 |
| **P1-02** | P1 | `leishen-x3-openwrt/patches/experiments/fewrite.sh` L5、`fewtest.sh` L4；`docs/reports/ap_l2_offload_design.md` L86；`docs/reports/offload_experiments_m3f_m3g.md` L42/L88；`docs/reports/wed_tx_analysis.md` L83；`docs/reports/audit_m3c_wifi.md` L126/L237；`docs/reports/audit_4.md` L49；`patches/kernel/README.md` L56；各处 LAN IP | **公开仓库（已推送 d68bbb6）脱敏不完整：真实 MAC 可还原**。`fewrite/fewtest.sh` 含 `02aabbcc ddee1122 33445566`、`11223344 5566`；`ap_l2_offload_design.md:86` 含 `hv1=0x33445566 hv2=0xddee1122 hv3=0x02aabbcc` → 主机 `02:11:22:33:44:55`、平板 `02:aa:bb:cc:dd:ee`（与设备 `ip neigh` 实测一致）。另残留真实 2–3 字节前缀：`02:33`（光猫）、`02:6c`（NAS）、`02:55`（iPhone）、`02:66/02:88/7e:a4/02:99`、`f0:11…:30`/`f0:11…:51/52/53`；LAN IP `192.168.1.15`（82 处）/`.143`（9 处）/`.63/.114/.70/.246`、`192.168.2.168` 未脱敏（SANITIZATION 未声明 IP）。`SANITIZATION.md` 写“**所有设备 MAC** 都已替换”不成立 | §5.2 的 grep 结果；`git grep … origin/main` 同样命中（d68bbb6 已公开） | ① 若要真脱敏：`git filter-repo` 重写历史 + force-push（或删库重建）；至少新增 scrub commit 并改 SANITIZATION 措辞为“完整 MAC 已替换；截断前缀/哈希派生值/LAN IP 保留”；② 同步清理 prefix 与 `hv*` 常量；③ 加 pre-push grep 门禁（`([0-9a-f]{2}:){2,}` 非占位、`02aabbcc|ddee1122|33445566`、真实 IP）；④ 说明：口令/SSID/密钥/序列号/哈希均干净（见 §5.2） |
| **P1-03** | P1 | `x3-owrt/out/README-M3.txt` L1/L3/L13/L15/L17/L19；`x3-owrt/out/说明.txt` L1/L3/L11/L13/L26–27（归档/zip 内同一份） | **`out/` 用户文档出现三个“当前运行”**：L1 M3h（当前）、L3 M3f（“当前运行”）、L13 “当前运行 = M3e”（且 L15“上一版 = M3d”）；L17 仍是“M3 X3 fork build（M3d …）”、L19 “本目录 = M3d 产物”；`说明.txt` 同样有 L11/L13 的当前/上一版冲突，且 L26/L27 又写“上一版 M3c/上一版 M3b”。版本链应为：M3h 当前 → M3f 上一版 → M3e/M3d/M3c/M3b 历史 | 文件行号；`out/SHA256SUMS.txt` 校验通过说明是归档当前内容 | 统一：顶部唯一“**当前运行 = M3h**”；M3f/M3e/M3d 改为“历史（快照/未归档）”；删/改 L17–L19 的 M3d 头与“本目录 = M3d”；L26/L27 标历史；重生成归档 `SHA256SUMS.txt`+zip |
| **P1-04** | P1 | 归档 `00-先看这里（X3大白话导航）.md` L1/L3/L7/L9/L20/L24/L43–L46 | 归档第一入口正文严重滞后：L7 标题“2026-12-31 14:15 终版”；L9“当前运行 = M3e（最新）”；L20“当前运行 = M3d（最终版）”；L24“X3 现在跑 **M3c（最终版）**”；L43“`out/` = **M3c**”+M3c 哈希；L44 报告只列到 M3c；L46 审核历史只到 M3c。而顶部 L1 是 M3h、L3 又写“900 达成！当前运行 = **M3f**” → 同一文件 4 个“当前” | 文件行号；`00` 与 zip 内逐字节一致（sha `fdf98bdc…`） | 重写正文为 M3h：一句话、out/=M3h（20c224bb/503a8c70/five 0x5cf64a）、out-m3e 快照、M3f/M3g 历史、审核历史补 M3d/M3e/M3f/M3h（注明 M3f/M3h 无独立审核→本审计）；顶部只保留一个“当前运行 = M3h” |
| **P1-05** | P1 | `x3-owrt/out/build/SHA256SUMS.txt`（归档/zip 同一份）；`x3-owrt/out/verify.log`；`out/pack.log`；`out/build.log` | **`out/build/` 校验清单失效**：清单仍是 M3e 时代（Image `953fb6db…`、root.squashfs `44cde55b…`、m3e-kernel.patch），实际 `out/build/Image=b8786a1b…`、`root.squashfs=bce7bde0…`；`sha256sum -c` → **Image FAILED、root.squashfs FAILED**；未列 `m3f-kernel.patch`、`socket.so`。`out/verify.log` 是 M3f 值（`KernelB.pad 60b25c2d…`/`RootfsB.pad fcadef48…`/`0x5ca72e`/`bytes 6071226`），与 M3h（`dae3ec30…`/`91739697…`/`0x5cf9be`/`6092362`）不符。`pack.log` 止于 M3e、`build.log` 止于 M3f | 实际执行：`cd out/build && sha256sum -c SHA256SUMS.txt` → 2 FAILED；`cat out/verify.log`；`sha256sum` 实际值；`x3_verify_out.py` PASS / `out/SHA256SUMS.txt` 6/6 仍正确 | 重新生成 `out/build/SHA256SUMS.txt`（覆盖当前 Image/dtb/root.squashfs/socket.so/m3e+m3f patch/config/logs）与 `out/verify.log`（重跑 `x3_verify_out.py` 保存输出）；`pack.log` 追加 M3f/M3h 或标“历史至 M3e”；同步归档/zip |
| **P1-06** | P1 | `M3_acceptance.md` §19 L227；`patches-m3d/README.md` §9 L96；`reports/offload_experiments_m3f_m3g.md` §13 L133；`00-…md` L3 | **“`out/` = M3f”已失真，且 M3f 包未归档**：4 处写 `out/`=M3f / `out/`（=M3f）并列 `KernelB f19a0d13…`、`60b25c2d…`、`c6818b02…`、`fcadef48…`、five `0x5ca3ba`；实际 `out/`=M3h（20c224bb/dae3ec30/503a8c70/91739697/0x5cf64a）。M3f 包仅存工作区 `m3-work/m3f-900/pack`（未进归档，无 `out-m3f-*` 快照）→ 归档读者无法核验/取得 900 版 M3f 镜像 | `sha256sum`/`x3_verify_out`：m3f-900 pack 值确为 f19a…/5ca3ba；`out/SHA256SUMS` 为 20c2…/5cf64a；归档无 out-m3f；`diff` 确认 m3f pack 不在归档 | ① 归档增加 `out-m3f-20270101/`（m3f-900 pack 7 文件），或在 §19 明写“M3f 包仅工作区 m3-work/m3f-900/pack，未归档；out/ 已是 M3h”；② 4 处改为“当时 out=M3f（现=M3h）”；③ `out-m3e` 已快照，保持 |
| **P2-01** | P2 | `M3_acceptance.md` L199/L217–221；`flash_exec_log.md` L139/L141；`README.md`（out）L3；`00` L3；`RE_X3.md` L205；`benchmark.md` §11；`offload_experiments` §13 L132；`M3f_900.md` | **900 稳态数字表述不统一/部分不符 raw**：① §19 L199“3 次：**941/942/941** 稳态”与同节表/raw 不符；② `flash §12` L139“m3f 稳态 **941/942/941**”与 L141“3 轮稳态 **942/941/942**”自相矛盾；③ README/00/RE_X3/offload“3 轮 942/941/942”实为**第 1 轮的 3 个 2s 窗**；三轮末 3 窗为 `942/941/942`、`941/940/941`、`942/942/938`，末窗 `942/941/938`；④“稳态 940–942”忽略第 3 轮 `938`；⑤“M3e 404–640”把 M3d 的 640 算到 M3e（M3e 实测 404–570）；⑥ `flash §12` L139 m3z“首次命中 934/935/930” vs raw `m3z_verify_run.txt` 末 3 窗 `936/934/930`、`m3z_first_hit_run` 末值 906 | `reports/raw/_m3f_acc1..3.txt`：均值 809/854/836、窗口见上；`benchmark §10`/`M3_acceptance §16` M3e 404–570；`raw/m3z_*.txt` | 统一口径：“3 轮末 3 窗 942/941/942、941/940/941、942/942/938；全程均值 809/854/836；稳态 938–942（≈940）；tc 规则触发；仅下行”；修 L199、L139、m3z 数字；M3e 基线写“M3d/M3e 404–640（M3e 自身 404–570）” |
| **P2-02** | P2 | `M3_acceptance.md` L243/L257；`RE_X3.md` L209；README/00 M3h 块；`reports/raw/`（无 m3h 文件）；`reports/raw/README.md` | **M3h 证据链缺口 + `public_port=57676` 不可复现**：`57676` 只见于文档，全归档/`/tmp` 无任何原始记录；设备当前 `/tmp/maofan-nat.json` 两次只读快照分别为 `56839`（03:41:53，NAT 文件 time 1798746113）与 `57249`（03:59:35，重启后自动重建）——`public_port` 每次探测/重启变，`full-cone/public_ip 203.0.113.103/method ucode-stun` 稳定。`postcheck 41/41`、`ip -6`、nat.json、`snapshot ipv6` 均无归档原始输出（只 `flash_exec_log §13`/`§20` 叙述）；`/tmp/_m3h_run.txt`（`adb: device 'TABLET-SERIAL' not found`，支持“未复跑 900”）仅在 /tmp。`reports/raw/README.md` 仍只写“M3c 证据”，未列 m3d/m3f/hitcond；M3f raw 只有 iperf3/m3z/five，无 postcheck/flows/irq 原始日志；原厂 897/932 亦无 raw | 设备只读实测（两次 nat.json）；`grep -r 57676`（除文档外 0 命中）；`ls reports/raw`；`cat /tmp/_m3h_run.txt` | ① 归档补 `reports/raw/m3h_{postcheck,nat,ipv6,reboot}.txt`（含带 time 的 nat.json 原文）；② 文档把端口写成“当次实测 57676（每次探测/重启会变；后测 56839/57249）”；③ 更新 `reports/raw/README.md`；④ 补 M3f 的 postcheck/flows/irq 原始输出或降级为“会话记录、未归档” |
| **P2-03** | P2 | `out/README-M3.txt` L3；`out/说明.txt` L3；`00` L3；`leishen-x3-openwrt/README.md` L5；`M3_acceptance.md` §19 L214–235；`flash_exec_log.md` §12 L138–142 | **M3f 的“二次重启 41/41、自动回退验证通过”无记录**：§19 验收/§12/raw 只有一次 clean 首启 postcheck；`自动回退` 仅 M3e 测过（`flash §11` L135）；M3f rootfs=M3e（`RootfsB c6818b02…`）故可继承，但未复测；M3h 文档未声称二次重启（审计期间 03:58:40 的重启后 M3h 状态完整，可用于补写） | §19 L215/L224；§12；`flash §11` L135；设备重启后只读状态 | 二选一：补做并记录 M3f 二次重启/自动回退；或改为“M3e 已验证；M3f rootfs 同 M3e 未复测”。M3h 补一行“03:58:40 重启后：bootflag=1、five 0x5cf64a、GUA、accept_ra=2、socket 13f93bd8、NAT full-cone/203.0.113.103/57249、/root 空、无 tc 规则” |
| **P2-04** | P2 | 归档 `03-给维修师傅的X3救砖说明/`；`<archive-repair>/`（+zip）；归档 `00` L45 | **给师傅救砖包过期且两份分叉**：`00-先看这里（给维修师傅）` L8/L18 仍“M3d（最终版）… 33/33”、并写“**STA 模式不可用（AP-only 镜像）**”（M3e 起已可用：wpa_supplicant 双实例 + STA 2.4G 实测）；`05` L21“M3d 的 wpad 只起 hostapd、无 wpa_supplicant 属正常”；`08` L3/L6“当前 M3d/33/33”；`09` L13“M3d 附加确认”；`11-参考资料`（23:27）的 `说明.txt` 头“当前运行=M3e”、`M3_acceptance` 止于 §18“900 仍未达成”。独立 repair 包 zip（23:29，111 文件）与其目录一致、SHA 通过，但内容停在 23:27；归档 `03/` 更旧且与 repair 目录不同（缺 `stock_foe_dump_analysis.md`、m3o patch、SHA256SUMS；`11-参考资料/说明.txt` 21:14 版 21,876B vs 23:27 版 22,821B；M3_acceptance 也不同）。`00` L45“给师傅救砖包…同步”不成立 | `diff -rq`；zip 逐成员 0 mismatch；`sha256sum -c` repair 108/108；grep 行号 | 从当前文档重生成 03（与独立 repair 目录二选一，避免两份）；`00/05/08/09` 更新为 M3h（至少去掉“M3d 最终”“AP-only/STA 不可用”，改 41/41）；`11-参考资料` 更新到当前或明确标注“M3e 历史快照”；重建 repair zip + 主归档/zip |
| **P2-05** | P2 | 归档 `02-…/【说明】这是啥.txt` L1/L4/L7–8；`02-…/flash_exec_log.md`（35,815B 版缺 §13）；`reports/README.md` L4；`reports/flash_plan.md` L3/L111/L116/L125；`reports/M2_M3_plan.md` L7/L63；`M3_acceptance.md` L3 标题/状态栏 | **归档内旧副本/索引/runbook 滞后**：`02/【说明】这是啥.txt`（23:27）仍“最终状态 M3e / out=M3e / 900 第三轮未成”；`02/flash_exec_log.md` 是 `reports/flash_exec_log.md` 去掉 §13 的旧副本（`diff` 142a143–146），却与正式版同处归档+zip；`reports/README.md` L4“当前设备 = M3b”、清单止于 M3b；`flash_plan.md` L3“M3c”、L111“当前 M3b 在 B”、L116“out/=M3c”；`M2_M3_plan.md` L7 M3b、L63 out=M3c；`M3_acceptance.md` L3“当前 M3b”、标题仍 M3c | `diff`、行号；`grep` | 更新 `02/【说明】` 为 M3h；删除（或改名 `flash_exec_log-pre-m3h` + 标注）旧副本；`reports/README.md`/`flash_plan.md`/`M2_M3_plan.md` 加“历史文档，当前见 M3_acceptance §20 / flash_exec_log §13”并更新 `out/` 指针；`M3_acceptance` 顶栏改“状态：当前 M3h（§20）；本文为 M3c–M3h 累积验收” |
| **P2-06** | P2 | `M3_acceptance.md` §20 L262 | **“与 M3f 同一 Image b8786a1b，仅 FIT 时间戳不同”是错的**：M3f `KernelB.bin`（f19a0d13）与 M3h（20c224bb）`cmp` 只差 **2 字节**：文件偏移 `0x54–0x55`，`BA A3 → 4A F6`，即 `hdr2_rlen` `0x5ca3ba → 0x5cf64a`（rootfs 长度字段；`x3_image_pack.py` L45/L174）；FIT/Image 完全相同，无任何时间戳差异 | `cmp -l m3-work/m3f-900/pack/KernelB.bin out/KernelB.bin` → 2 行；`od -j 0x50`；`klen 0x44c9de` 不变 | 改为“与 M3f 同一 Image；KernelB 仅 HDR2 `rlen` 2 字节不同（0x5ca3ba→0x5cf64a），FIT/内核相同”；`KernelB.pad` 同理仅 2 字节 |
| **P2-07** | P2 | `reports/`（无 `audit_m3f*`/`audit_m3h*`）；`M3_acceptance.md` L235；`00` L46；`reports/raw/` | **M3f/M3h 无独立审核**：审核链止于 `audit_m3e_final_r6.md`；§19 L235 自认“未做新一轮独立审核（时间）”；00 审核历史止于 M3c；900 的唯一原始证据是 `_m3f_acc*.txt`+m3z；`flows/irq` 只有叙述。**本报告是首份 M3f/M3h 文档审计（且未复跑 iperf）**；代码/运行/镜像/缺口由 4 个并行 M3h 审计（`audit_m3h_{image,code,runtime,gaps}`）覆盖 | `ls reports/audit_*`；§19 L235；`raw` 清单 | 把本报告 + `audit_m3h_{code,runtime,image,gaps}.md` 收进归档/zip；00/§19 更新“已审（范围/结论）”并注明 900 未复测；若 lead 要求“独立审核 GO”，需等 runtime 复测 iperf |
| **P2-08** | P2 | `leishen-x3-openwrt/`：`README.md` L5、L51；`patches/experiments/`；`patches/kernel/README.md`（85 行）；`docs/INDEX.md` L12；无任何 push/behind 说明 | **仓库落后 1 个提交且 M3h 缺失/未说明**：`origin/main=d68bbb6`、`main=9efda36`（ahead 1）；仓库不含 M3h（IPv6/NAT 两文件修复）；README L5“当前状态（2027-01-01）：M3f 已上机”与设备实际 M3h 不符；全工作区/归档 grep 不到任何“仓库未推送/落后/地址”说明；`patches/experiments` 缺 `x3-offload-experiments-{m3t,m3y,m3z}.patch`（归档有；归档 `patches-m3d/README.md` §9 L95 引用它们；仓库 README 无 §9），`patches/README.md` 实验清单只列 m3g/m3h/m3i/m3o | `git branch -vv`、`git log`、`git show --stat 9efda36`；`diff` 两份 kernel README；`ls patches/experiments`；grep | 修完 P1-01 后 push；追加 M3h 提交（或 README 明写“仓库快照=M3f；M3h 控制台修复见内部归档/后续提交”）；同步 kernel README §9 + m3t/m3y/m3z 或去掉引用；`patches/README.md` 补 m3f/m3t/m3y/m3z；在 `00`/README 明示仓库状态与推送状态 |
| **P3-01** | P3 | `M3_acceptance.md` 目录；`patches-m3d/README.md` L68/L82；`leishen-x3-openwrt/patches/kernel/README.md` L68/L82 | 章节编号缺陷：`M3_acceptance` 有 §6/§7/§8 → L74 `## 6.1` → L80 `## 10`，**缺 §9**、6.1 错位；两份 kernel README 均有两个 `## 8`；引用“§18”等仍可解析但目录易混 | `grep '^#'` | 重编号或加“原 §8/§9（历史编号）”说明；不改历史引用时加索引表 |
| **P3-02** | P3 | `patches-m3d/README.md` §8 L79；`m3-work/m3h/pack`；`m3-work/openwrt/.../.config`；`m3-work/src/kernel-git`（04:19 后） | **命名冲突 + 工作区状态**：`m3f/m3g/m3h` 同时指实验内核（12-31 §17）与里程碑（M3f/M3g/M3h）；`m3-work/m3h/pack` 仍是 12-31 20:02 的实验 m3h 包（KernelB 4,536,296），而同目录 `root.squashfs` 已是当前 M3h（6,092,362）；`m3-work/m3f/pack`（4,548,048）≠ `m3f-900/pack`；构建树 `m3-work/openwrt/.../.config` 仍是 `CONFIG_VFP=y/VFPv3/NEON=y`、`Image 2e3b1dfe`（M3g），而归档 `out/build/kernel.config`（7aa8edd… = `/tmp/kernel.config.m3f`，`# CONFIG_VFP is not set`）+ `Image b8786a1b`；“内核回退 M3f”只对 out/设备成立，构建树未回退；源树 `m3-work/src/kernel-git` 在 04:19 前 == `m3f-kernel.patch`，04:19 后为 WIP `e9531f87`（见 P0-D1） | `sha256sum` 树 Image；grep `.config`；`git diff` 两次哈希；`ls -l m3-work/m3h/pack` | ① 给 `m3-work/m3h/pack` 改名（如 `m3h-old-exp`）；② 文档注明“回退=out/设备；构建树 .config/Image 为 M3g 状态，重建请用 `out/build/kernel.config`+`m3f-kernel.patch`”；③ 04:19 的 WIP 要么构建+归档成新 patch/Image+新文档，要么回退树到 `m3f-kernel.patch` |
| **P3-03** | P3 | `out/README-M3.txt` L1/L3；`out/说明.txt` L1/L3 | 相对路径小错：`out/` 内的 README 顶部 M3h/M3f 块写“详见 `reports/M3_acceptance.md §20`、`flash_exec_log.md §13`、`RE_X3.md §14`”，旧块用 `../reports/...`；在 `out/` 下按前者找不到。00 文档按归档根写 `reports/...` 是对的 | 对比 L13 旧块写法 | out/ 内统一 `../reports/...`、`../RE_X3.md` |
| **P3-04** | P3 | `out/pack.log`（16:48，止于 M3e）；`out/build.log`（02:43 M3f）；`m3-work/m3h-ipv6nat/` | M3f/M3h 重打包未写入 `pack.log`（其最后条目是 M3e）；`out/build.log` 只是 M3f 内核编译日志（正常但没标 M3h 复用）；M3h 无 `mksquashfs-m3h.log`；`out/build/root.squashfs` 与 `m3h/root.squashfs` 一致（bce7bde0…）可交叉验证 | `tail pack.log/build.log`；`sha256sum` | 追加 M3f/M3h 打包记录（或标 `pack.log` 为“历史至 M3e”）；保存 `mksquashfs-m3h.log` 到 `out/build/` |
| **P3-05** | P3 | `M3_acceptance.md` L243/L257；`RE_X3.md` L209；00/README M3h 块 | **NAT 结论成立但缺限定**：`stun.uc` 的 `probe_via_ucode` 确实做 RFC5780 映射（主/备地址映射一致）+ 过滤测试（新 socket B；X3 fw4 临时 accept 仅探测端口；`CHANGE-REQUEST` 6 要求换 IP+端口，仅当回包来自不同 IP+端口才判 `full-cone`）→ 不是“仅映射一致”。限定：单次探测、单服务器 `stun6.gou.fan`（1.15.12.228）、测的是**上游光猫 NAT 对 X3 br-lan 192.168.1.13**（X3 旁路），非 LAN 客户端端到端/TCP；端口易变；主题回退的 NAT2（restricted）分支逻辑上几乎不可达（`match_mode 2`），但文档未声称能分 NAT2 | 读 `/usr/share/maofan/stun.uc`（647 行，L428 `probe_via_ucode`、L452–480 判型）；当前 nat.json `method=ucode-stun` | 文档加一句限定：“单次 RFC5780 风格探测（映射+过滤）；对象=上游 NAT；端口易变；未测 TCP/端到端”；不必改结论 |
| **P3-06** | P3 | 归档 `02-…/out/build/`；`m3-work/m3h-rootfs`、`m3-work/m3h-ipv6nat/pack`；`x3-owrt/openwrt/dl/ucode-2026.12.13~fda347dd.tar.zst` | 少量可复现性缺口：`socket.so` 二进制已归档（13f93bd8…）但 ucode 源码 tarball（720,956B，工作区 dl/）未归档；`m3h-rootfs` 树（`m3e-rootfs`+2 文件，m3h 937 个普通文件）与 `mksquashfs-m3h.log` 未归档（`out/build/root.squashfs` 已是 M3h 成品，可反解）；M3h 可由 `out-m3e` 快照 + `80-x3-ipv6.conf`（内容 3 行）+ `socket.so` 重建 | `diff -rq m3e-rootfs m3h-rootfs`（仅 +2 文件）；`find … -type f | wc -l`（937） | 归档加 `m3h/` 说明 + ucode tarball（或下载 URL+sha）+ mksquashfs 日志；在 §20 注明重建配方 |

---

## 2. P0-D1 详述（ppe debugfs 崩溃：文档警告范围错误 + 发布内核受影响）

**事实链（交叉验证）**

1. `patches-m3d/m3f-kernel.patch`（9bebf783…，M3f 全量补丁）**没有** `i == 0x7fff`/`0x200–0x3fff` 跳过；`git show HEAD:…/airoha_ppe_debugfs.c` 也没有；`grep '0x7fff' m3f-kernel.patch` 只命中 TB_BASE 注释（L80）。
2. M3f/M3h 运行内核 = `out/build/Image b8786a1b…`，由 02:43 的树（= `m3f-kernel.patch`，04:10 复核 `git diff` 哈希 `9bebf783…` 完全一致）构建；`out/build/kernel.config` = `/tmp/kernel.config.m3f`（`# CONFIG_VFP is not set`）。
3. 04:19 CST 有人（lead/修复者）改树：`airoha_ppe.c`（04:19:04）、`airoha_ppe_debugfs.c`（04:19:13）；`git diff` 变 `e9531f87…`（4 文件 291+/67−），新增 `PPE_ENTRY_SIZE=80` + `PPE_ENTRY_SIZE_SOC(7523→64)`、`hw_init` 重排、以及 `entries/bind/raw` 的 `i==0x7fff || 0x200..0x3fff` 跳过（`/tmp/audit_kgit2.diff` L580–604）。**未构建、未刷机、未归档、未进 `m3f-kernel.patch`**，运行内核不含它。
4. 现场两次复现（经 runtime 与 gaps 对账）：`19:55:55–19:56:05 UTC` `audit-m3h-gaps` 的 `head -c 800 /sys/kernel/debug/ppe/bind` → `19:56:26` 重启；`19:58:40 UTC` `audit-m3h-runtime` 的 `head -20 /sys/kernel/debug/ppe/entries` → 重启。本审计未读 `ppe/{entries,bind,raw}`（当时只读 `80-x3-ipv6.conf`、`socket.so` sha、`/tmp/maofan-nat.json`、`ip -6`、`stun.uc`；唯一 `ppe/*` 是 20:09:01 UTC 的 `head -5 ppe/flows`，之后设备未重启）。runtime 的 P0 证据为构建产物 vmlinux DWARF（entry=80 vs PPE_ENTRY_SIZE=64）+ 两次 live 复现（`audit_m3h_runtime.md` P0-1）。
5. 文档侧问题：
   - `patches-m3d/README.md` §8 L85：“这些**实验内核**上 `cat /sys/kernel/debug/ppe/bind` … 会挂死重启；仅实验用，勿发布” → 现在发布内核（M3f/M3h）同样会；`M3_acceptance.md` §18 L193 同类“实验内核上…未修、未发布”。
   - `M3_acceptance.md` §19 L212：“实验旋钮/打印均已剥离（干净的 m3f）”；但 `m3f-kernel.patch` L209 仍保留 `pr_info_ratelimited("x3l2dbg: subflow commit sw=%u\n", sw_idx);`，`strings out/build/Image` 可见 `x3l2dbg: subflow commit sw=%u`；§16/00 L10 也自述 M3e 保留 1 条限速打印，M3f=M3e+增量 → “均已剥离”不实。
   - `out/README-M3.txt`、`out/说明.txt`、`00`、`RE_X3.md` §13/§14 的 M3f/M3h 段**没有**任何 ppe debugfs 警告。
6. 后果：任何用户/复核者按旧习惯 `cat /sys/kernel/debug/ppe/entries`（或 `bind`/`raw`、`head`/`wc`）都会让 M3h 重启；本次审计现场已被两次重启（一次确认、一次未归因）。

**建议**（与 runtime/code 审计协同）：立即在用户文档加警告；把 04:19 修复纳入正式流程（新 Image → 刷机 → postcheck/iperf/持久性 → 新 SHA/five → M3f/M3h 文档/out/归档/zip → 新审计）；否则 M3f/M3h 的“已剥离/干净”与“仅实验内核有 bug”必须撤回。**在修复镜像发布前，不要给用户“M3h 最终”的无警告文档。**

**WIP 对照（引自 `audit_m3h_code.md` §9，经我核对树状态）**：04:19 的 WIP（`e9531f87…`，未构建/未入 build_dir/未打包）在代码上修掉了 code 审计的 P0-1（`read_entry` 按 `PPE_ENTRY_SIZE_SOC`=64 读、debugfs 跳过 `0x7fff`/`0x200–0x3fff`）、P1-4（`PPE_ENTRY_SIZE` 回 80 + `SOC` 宏、`npu_foe_commit` 仅 80B）、P1-2、P2-1、P2-4、P2-6、P2-9（`x3l2dbg` 打印在 WIP 树中已删）、P3-1/P3-2；**但发布 Image b8786a1b 仍含 1 处 `x3l2dbg`**，故 §19 L212“打印均已剥离”只有在“重建+刷入 WIP 后”才成立。WIP 仍未覆盖：IPv6/3T 规则进 `pending_flows` 永不出队（应 `-EOPNOTSUPP`）、`hw_to_sw_idx` 仍接受 `0x200..0x3fff/0x7fff`、`struct` 仍 80B 无 static_assert、`en7523` IPv6 `commit_subflow_entry` 分支成死代码；以及 sysctl 实际由 hotplug 应用（L246）、`maofan-stun` 遗留、NPU 80B/NPU not attached、`postcheck` 默认 M2 tclinux（无 M3f/M3h 检查）——详见 code 报告 §1/§2/§9。**不得把 WIP 修复记到运行中的 Image b8786a1b 名下。**

---

## 3. 诚实性核查（按用户关心的点逐项）

| 项 | 结论 | 依据 / 限定 |
|---|---|---|
| **900 达成** | **基本成立，但须按 P2-01 统一数字** | raw `_m3f_acc1..3.txt`：30s/24s/24s；末 3 窗 942/941/942、941/940/941、942/942/938；均值 809/854/836；m3z 首命中 18s 637、验证 26s 775。**稳态 938–942（约 940）** 支持“900 达成”；**30s 均值 809 < 900**，文档在 §19 L233、benchmark §11、M3f_900、README 已披露；tc 规则依赖、仅下行、上行/2.4G/路由未复测均写明。原厂 897/932 为现场读数（无归档 raw）。无独立审核（P2-07）。 |
| **NAT=full-cone** | **成立（不是“仅映射一致”）** | 读设备 `/usr/share/maofan/stun.uc`：`probe_via_ucode()` 做映射一致性测试（主/OTHER-ADDRESS）+ 过滤测试（新 socket B；`CHANGE-REQUEST` 换 IP+端口，仅接受来自不同 IP+端口的回包才 `full-cone`）；`method=ucode-stun`。设备 `/tmp/maofan-nat.json` 两次快照均 `full-cone / public_ip 203.0.113.103 / port 56839→57249`。限定见 P3-05（单次、上游光猫 NAT、非端到端/TCP、端口易变）。文档“NAT1·全锥形/允许任意外部主机主动回连”是主题标准定义，未过度声称 X3 自身 NAT。 |
| **IPv6 未获取地址 → GUA** | **成立** | 根因：`openwrt/package/base-files/files/etc/init.d/sysctl` 的 `apply_defaults()` 显式 `accept_ra=0`，`10-default.conf` `forwarding=1`；加 `80-x3-ipv6.conf` `accept_ra=2` 后 `sysctl` 读回 2；`ip -6 addr show br-lan` 两次（重启前后）均有 `2001:db8:1:2:f211:22ff:fe33:4450/64`；重启后仍生效。`ip neigh` 可见客户端 GUA（`2001:db8:…:20f6`）。文档“S11 应用”不完整：实际 br-lan 出现晚于 S11 时靠 `/etc/hotplug.d/net/00-sysctl` 对 `$DEVICENAME` 重放 `80-*.conf`；建议写“S11 + hotplug 00-sysctl”（代码审计同点，见 audit_m3h_code）。 |
| **设备名** | **成立** | `/tmp/dhcp.leases` 为空（DHCP 在光猫）；`ip neigh br-lan` 仅 MAC；主题存在 `编辑名称、接入方式与图标`（`overlays.js:2033`）、`rpcd maofan` 有 `device_save`（`/usr/libexec/rpcd/maofan:3/8`，`device_save.uc`）→ “编辑按钮可设名称/接入方式/图标”可验证；“路由模式自动有名字”未单独实测（合理推断）。 |
| **M3g VFP 死路** | **成立** | 内核源码 `arch/arm/vfp/vfpmodule.c`：`vfp_detect()` 捕获 `fmrx(FPSID)` undef 并置 `VFP_arch=UINT_MAX`；`vfp_init()` 在 `VFP_arch` 非 0 时打印 `VFP support v0.3: not present` 并 return → 文档“fmrx 触发 undef；VFP_arch 非 0 打印 not present”**正确**。M3g Image `2e3b1dfe…` 14,780,032B 仍在构建树（`m3-work/openwrt/.../arch/arm/boot/Image`）；构建树 `.config` 仍 `CONFIG_VFP=y/VFPv3/NEON=y`（未回退，P3-02）；out/设备已回 M3f（`kernel.config` `# CONFIG_VFP is not set`，Image b8786a1b）。`socket.so` 在设备上运行成功（NAT full-cone）反证软浮点可行。 |
| **M3h 900 回归** | **如实** | §20 L258“adb 平板不在线 → 未重跑 900”；`/tmp/_m3h_run.txt` = `adb: device 'TABLET-SERIAL' not found` 佐证；内核与 M3f 同 Image（仅 HDR2 rlen 2 字节差异，P2-06），rootfs 仅 +2 文件（diff 验证）；无 tc 规则（`tc qdisc` 无 clsact、`tc filter` 空，重boot后复测）、`/root` 空。 |
| **“仅下行/需 tc 规则”** | 已写明（§19 L232/L234、benchmark §11、M3f_900、README）；建议 headline 也带“稳态/均值/规则”三件套（P2-01）。 |
| **wtf/auto offload** | 文档口径“fw4/nf_flow_table 自动卸载未验证”是**诚实**的（未声称可用）；code 审计认为 LAN→WiFi ingress 架构上到不了驱动、IPv6/3T/L2 offload 不工作——若证实，建议把“未验证”改成“本轮未实现/不工作（实测/代码依据）”，避免读者以为只是没测。 |
| **“900 超过原厂 897–932”** | 稳态 938–942 > 932，成立；但原厂是两次 devmem 现场读数（897/932），非同一 3 轮；文档已列对照值。 |

---

## 4. 数值 / 产物一致性复算（Clean 项）

所有下列值均已与文件实际 `sha256`/`size`/`x3_verify_out` 复算一致（除 §1 已列问题）：

| 产物 | 文档值 | 实测 | 结果 |
|---|---|---|---|
| **M3h out** | KernelB 4,537,264 `20c224bb…`；pad `dae3ec30…`；RootfsB 6,093,246 `503a8c70…`；pad `91739697…`；five `0x453ab0,0x6d5c,0x44c9de,0xcc,0x5cf64a` | 同；`out/SHA256SUMS.txt` 6/6；`x3_verify_out.py` PASS；`root.squashfs` 6,092,362 `bce7bde0…`；937 普通文件；`socket.so` 71,456 `13f93bd8…`；Image `b8786a1b…` 14,778,880；dtb `6640028f…` | ✅ |
| **M3f pack**（m3-work/m3f-900） | KernelB 4,537,264 `f19a0d13…`；pad `60b25c2d…`；RootfsB 6,072,110 `c6818b02…`；pad `fcadef48…`；five `…,0x5ca3ba` | `x3_verify_out` PASS；五元组/pad 全同；KernelB↔M3h 仅 2 字节 rlen | ✅（但未归档，P1-06） |
| **M3e snapshot** | KernelB 4,539,500 `970cf0e2…`；pad `71409a4f…`；RootfsB 6,072,110 `c6818b02…`；pad `fcadef48…`；rootfs 6,071,226 `44cde55b…`；five `…0x45436c,…,0x5ca3ba` | 全同；verify PASS | ✅ |
| **M3d/M3c/M3b/M2** | 4,443,240 `526a1638…`/`8ed42ddb…`；4,419,672 `278cc2f7…`/`8a50f533…`；4,419,672 `9230446a…`/`68cdc9fe…`；M2 pad `45b80f88…`/`4eb1af15…`、rootfs `30b0a1c9…` 5,126,738 | 快照 `SHA256SUMS` + verify 全部吻合（five：`0x43cb68…0x5c9672`、`0x436f58…0x5766ca`、`0x436f58…0x536d66`、`0x39f1fc…0x4e3a52`） | ✅ |
| **M3f 内核补丁** | `m3f-kernel.patch` 9bebf783… = 内核源树 `git diff`（04:10 时） | 两处 sha 完全相同；`m3e-kernel.patch` edb14c7f… 三处一致 | ✅（04:19 后树变，P0-D1/P3-02） |
| **M3g** | Image `2e3b1dfe…` 14,780,032B | 构建树 Image sha/size 完全一致 | ✅（未归档） |
| **maofan** | README §3 4 个 hash（a78a/c606/010d/b204）；`maofan-stun` 70,180B b204… | `patches-m3d/maofan/SHA256SUMS.txt` 11 项与 4 项一致；设备 `/usr/libexec/maofan-stun` sha `b204634f…` | ✅ |

**900 原始数字**：`_m3f_acc1..3` 均值 809/854/836、末 3 窗如上；`benchmark §11`/`M3f_900` 表与 raw 一致；`M3_acceptance §19` 表一致，仅结论句“3 次 941/942/941”及 flash L139/L141 不一致（P2-01）。

---

## 5. 归档 / zip 完整性（Clean 项 + 说明）

1. **`SHA256SUMS.txt`**：`sha256sum -c SHA256SUMS.txt --quiet` → **EXIT=0（3760 项全过）**。未列出的 1011 个文件 = `01-…/x3_rootfsA|B` 解包树 996 个 + 各 `out*/SHA256SUMS.txt`/`build/SHA256SUMS.txt`/patches maofan SHA 等 13 个 + 归档自身；关键产物、报告、RE_X3、00、out、patches、03 均被覆盖。
2. **主 zip**（`雷神X3-逆向与移植.zip`，03:45，517,785,850B）：5058 项；抽取 19 个关键成员与目录逐字节一致（00、SHA256SUMS、RE_X3、reports/M3_acceptance、flash_exec_log、benchmark、patches-m3d/README、out/README-M3、out/说明、out/SHA、out/build/m3f-kernel.patch、socket.so、03/00、03/11-参考资料/说明、M3_acceptance 等）；zip 内 `SHA256SUMS.txt` == 当前目录版；最后修改 03:44，zip 03:45 → **zip 与目录同步**。注意：这只能证明“zip=目录”，目录里的陈旧副本（P2-04/P2-05）也被原样带入。
3. **给师傅 zip**（23:29）：111 文件，逐成员与 `给维修师傅-雷神X3救砖/` 0 mismatch；其 `SHA256SUMS.txt`（108 项）校验 EXIT=0；但内容停在 23:27（P2-04）。
4. `diff -rq`：归档 `02/{out,out-m*,reports,bench,tools,patches-m3,patches-m3d,x3dts}` 与工作区一致（reports/raw 一致）；`02/RE_X3.md` = 工作区；`00` = 工作区。**归档缺失**：`out-m3f`（P1-06）、`m3-work`（按设计不归档，但 §20 引用 m3-work 路径）、M3f/M3h 审计报告（P2-07）、本报告（待 lead 收编）。
5. 归档/zip 中陈旧内容：`02/flash_exec_log.md`（缺 §13 的旧副本）、`02/【说明】这是啥.txt`（M3e）、`03/`（M3d/M3e）、`out/build/SHA256SUMS.txt`+`out/verify.log`；`00` 正文（P1-04）等。

---

## 6. 公开仓库（leishen-x3-openwrt）核查

### 6.1 git 状态
- `origin = https://github.com/trfyz7cb6z-cpu/leishen-x3-openwrt.git`（无凭据）；`origin/main = d68bbb6`（M3e，已推送、自洽）；`main = 9efda36`（M3f，**ahead 1，未推送**）；工作区 clean；`.git/FETCH_HEAD`=d68bbb6。
- `9efda36` 只改 3 文件：README.md（9 行）、docs/reports/M3f_900.md（+47）、patches/kernel/m3f-kernel.patch（+309）——**没有**同步 M3_acceptance/RE_X3/INDEX/patches README；因此 9efda36 本身不完整（P1-01）。
- 没有任何文档/README 提到仓库地址、已推送/未推送/落后状态（grep 无）；**“M3h 不在仓库、仓库落后 1 提交”无说明**（P2-08）。

### 6.2 脱敏（口令/SSID/密钥 = 干净；MAC/IP = 有漏）
- **干净**：`change-me-wifi` 0、`f1ber@dm!n334450` 0、`X3` 0、`X3_5G` 占位 72、`change-me-wifi` 163、`f1ber@dm!n334450` 79、`hg2x0334450` 14、X4 占位 `f1ber@dm!n335590` 9；SSH pubkey 为 `AAAA…<REDACTED>`；serial `X3SN000000000000`；`$1$` 只有 `x3salt`/`x3admin` 占位；`git grep` 全历史无真实口令/SSID/key；`f0:11:22`（完整/后缀）未出现；`192.168.1.13` 是设备地址（保留合理）。
- **泄漏（已推送 d68bbb6）**：见 P1-02——真实 MAC 可还原（`fewrite.sh`/`fewtest.sh`/`ap_l2_offload_design.md:86`）；真实 2–3 字节前缀多处；LAN IP（`192.168.1.15` 82、`.143` 9 等）保留且 SANITIZATION 未声明。`audit_m3c_wifi.md:125` 一处把 192.168.1.143 映射到占位 MAC `02:aa:…`，而其它行用真实前缀 `02:aa` → 自相矛盾。
- 另：`patches/experiments/ab.sh`/`fewrite.sh` 本身用占位 `02:11:…/02:aa:…`，但 `fewrite/fewtest` 的 L2 条目 hex 字是真实 MAC 派生 → 说明脱敏是“文本替换完整 MAC”而非“语义清理”。

### 6.3 仓库文档与档案对应
- 仓库缺 `m3t/m3y/m3z` 实验补丁（归档有）；仓库 `patches/kernel/README.md` 85 行 ≠ 归档 96 行（缺 §9 M3f）；仓库 `docs/reports/README.md` 是 M3b 版；`INDEX` 只到 M3e；`patches/README.md` 只列 m3g/m3h/m3i/m3o。
- `patches/openwrt/wifi-cal/README.md` L7 提到 EEPROM 来源（原厂 `/fhdata/...`）— 二进制未随仓库（符合“不包含”声明）。

---

## 7. 审计期间环境 / 工作区变化（非文档缺陷，但影响结论时效）

- **设备重启**：`19:56:26 UTC`（audit-m3h-gaps 的 `head -c 800 ppe/bind`）与 `19:58:40 UTC`（audit-m3h-runtime 的 `head -20 ppe/entries`）；本审计无 ppe 读（除 20:09 的 `flows`）、无写操作。重启后状态见顶部；M3h 持久性得到额外验证；`/tmp/maofan-nat.json` 自动重建（port 57249）。
- **内核树 04:19 改动**：见 P0-D1/P3-02；`git diff` 由 9bebf783 → e9531f87；`out/`/归档/zip 仍 M3f/M3h（b8786a1b）；`m3f-kernel.patch` 未变；`m3-work/openwrt` 构建树 `.config` 仍 M3g（VFP=y）——如果现在从树重建，会得到 WIP 新内核或 M3g，而不是 M3f。`audit_m3h_code.md §9` 已 review 该 WIP（修复其 P0-1/P1-2/P1-4/P2-1/P2-4/P2-6/P2-9 等，未构建）；**不得把 WIP 修复记到运行中的 b8786a1b 名下**。
- **`/tmp` 有并行审计产物**（`x3_base*`、`x3_audit_repack`、`x3_m3*_sq*.txt` 等，04:00–04:03）；本报告未依赖它们。
- 设备当前（04:25 前后）：`uptime ~10–15 min`、bootflag=1、B five `0x5cf64a`、GUA、accept_ra=2、socket 13f93bd8、NAT full-cone/203.0.113.103/57249、`/root` 空、无 tc 规则。

---

## 8. 修复顺序建议（若目标是“发布 M3h”）

1. **先定 ppe debugfs 修复**（P0-D1）：若用 04:19 的树 → 构建新 Image、刷机、postcheck/iperf/持久性、生成新哈希/五元组 → 新 M3f′/M3h′ 文档；不想改内核则**必须在所有当前文档加警告**并把“干净 m3f/仅实验内核”撤回，且 out/ 仍可保留 b8786a1b（标明“读 ppe/entries 会重启”）。
2. **修 `out/` 与 00**（P1-03/P1-04）：唯一“当前=M3h”；版本链/历史；`out/build/SHA256SUMS.txt`+`verify.log`（P1-05）。
3. **修 M3f 指针/快照**（P1-06）：加 `out-m3f-20270101/` 或改 4 处；补 P2-01 数字口径；P2-06 rlen 解释；P2-02 M3h 证据与端口；P2-03 二次重启。
4. **修归档旧副本/救砖包**（P2-04/P2-05）：`02/【说明】`、`02/flash_exec_log.md`、`reports/README`、`flash_plan`、`M2_M3_plan`、`M3_acceptance` 顶栏；`03/` 与 repair 包统一、更新 M3h、重打 zip。
5. **公开仓库**（P1-01/P1-02/P2-08）：先修脱敏（filter-repo 或 scrub+SANITIZATION 改口），再补 M3_acceptance/RE_X3/INDEX/patches README/kernel README/§9 + m3t/m3y/m3z，最后 push；或保持 d68bbb6 并明示“仓库=M3e 快照，M3f/M3h 见内部归档”。
6. **收编审计**（P2-07）：把 `audit_m3h_docs.md` + code/runtime/image/gaps 报告放入归档；更新 00 审核历史/§19 L235；重算 `SHA256SUMS.txt`（3760→新增）并重建主 zip；`sha256sum -c` 复验。
7. 低优先：P3-01…P3-06（编号、命名/worktree、相对路径、日志、NAT 限定、ucode/m3h 归档）。

---

## 9. 复现命令（证据摘录）

```sh
# 产物
cd ai/x3-owrt
cat out/SHA256SUMS.txt; sha256sum -c out/SHA256SUMS.txt            # 6/6 OK
python3 tools/x3_verify_out.py --outdir out --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb  # PASS, five 0x453ab0,0x6d5c,0x44c9de,0xcc,0x5cf64a
(cd out/build && sha256sum -c SHA256SUMS.txt)                       # Image/root.squashfs FAILED (P1-05)
cat out/verify.log                                                  # M3f 值 (P1-05)

# M3f vs M3h KernelB / 解释 (P2-06)
cmp -l m3-work/m3f-900/pack/KernelB.bin out/KernelB.bin | wc -l     # 2
od -A x -t x1 -j 0x50 -N 12 m3-work/m3f-900/pack/KernelB.bin        # 44c9de 5ca3ba ...
od -A x -t x1 -j 0x50 -N 12 out/KernelB.bin                         # 44c9de 5cf64a ...
python3 tools/x3_verify_out.py --outdir m3-work/m3f-900/pack --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb  # PASS, 0x5ca3ba

# 900 raw (P2-01)
tail -4 reports/raw/_m3f_acc1.txt reports/raw/_m3f_acc2.txt reports/raw/_m3f_acc3.txt
cat reports/raw/m3z_verify_run.txt reports/raw/m3z_first_hit_run.txt

# 归档
cd '<archive>'; sha256sum -c SHA256SUMS.txt --quiet; echo $?   # 0
# zip vs 目录（python zipfile 逐成员；19 关键成员全同；5058 项）
# 给师傅: diff -rq; repair SHA EXIT=0; zip 111/0 mismatch

# 仓库
cd ai/leishen-x3-openwrt
git branch -vv; git log --format='%h %ci %s' -3; git show --stat 9efda36
git grep -I -E '02aabbcc|ddee1122|33445566' origin/main   # 3 文件
git grep -I -E 'change-me-wifi|f1ber@dm!n334450|X3|f0:11:22' origin/main  # 0

# 设备只读
ssh -i /tmp/x3_ssh_key root@192.168.1.13 'cat /usr/share/maofan/stun.uc; cat /tmp/maofan-nat.json; cat /etc/sysctl.d/80-x3-ipv6.conf; ip -6 addr show br-lan; sysctl net.ipv6.conf.br-lan.accept_ra; tc qdisc show dev eth0; tc filter show dev eth0 ingress; cat /proc/cmdline; cat /tmp/dhcp.leases; head -5 /sys/kernel/debug/ppe/flows'
```

> 注：`head -5 /sys/kernel/debug/ppe/flows` 仅用于确认 flows 为空（20:09:01 UTC，安全）；**任何情况下勿读 `ppe/{entries,bind,raw}`**（P0-D1）。
