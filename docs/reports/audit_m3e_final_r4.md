# M3e 最终独立审核（round 4）——round-3 缺陷 D1–D8 修复复核

> task-16；审核人 `audit-final-r4`；时间 2026-12-31 17:58–18:0x（Asia/Shanghai）。
> 原则：只读复核（设备仅 SSH 只读 + 只读 `postcheck`；未改设备/仓库/归档），仅写本报告文件。
> 前置：`reports/audit_m3e_final_r3.md`（GO-with-notes，D1–D8）。

## 0. 结论：**GO**（D1–D8 全部关闭；仅 2 条 Info 级文案 nits，不阻塞发布）

## 1. D1–D8 逐项复核

| ID | r3 缺陷 | 实测证据（2026-12-31 17:5x–18:0x） | 判定 |
|---|---|---|---|
| D1 | `patches-m3d/experiments/x3-offload-experiments.patch` 缺失（3 处文档引用悬空） | 仓库 `patches-m3d/experiments/x3-offload-experiments.patch` 存在：6293B、170 行、sha `ee36639033ea0e10…`；`m3-work/patches-m3d/experiments/` 同名文件同 sha；归档 `02-…/patches-m3d/experiments/`、`03-给维修师傅的X3救砖说明/11-参考资料/patches-m3d/experiments/`、`给维修师傅-雷神X3救砖/11-参考资料/patches-m3d/experiments/` 均存在且 sha 相同；两 zip 内条目大小均 6293（主 zip 2 条、救援 zip 1 条）；`02/patches-m3d` 与仓库 `diff -rq` 0 差异 | **PASS** |
| D2 | build_dir Image/vmlinux 仍是 m3g 实验内核（含 x3rx/x3dbg/x3test） | `build_dir/…/arch/arm/boot/Image`：14,778,880B、17:56 重建、sha **`953fb6dbd81f47c472b4f458328ca26839bf22cec382127f6d0db56a1a45508f`** == `out/build/Image`；strings 计数：`x3rx=0 / x3dbg=0 / x3test=0 / x3l2dbg=1`（与 out/build/Image 完全一致）；`vmlinux` 17:55、`x3rx=0`；`airoha_ppe.c`/`airoha_eth.c` 两树 sha 相同（SYNC）；`git -C kernel-git diff`（70 行）与 `patches-m3d/m3e-kernel.patch` `cmp` 逐字节一致 | **PASS** |
| D3 | patch 基线口径（README §8 / 报告 header 称 "m3g 相对 M3e"） | `patches-m3d/README.md §8`："**m3g 树 vs 内核基线(HEAD) 的完整 diff（170 行，含 `m3e-kernel.patch` 全部 hunk + 实验改动；对 HEAD `patch -p1` 可干净应用；对已套 M3e 的树请只取实验…**"；`reports/offload_experiments_m3f_m3g.md` 行 5："`x3-offload-experiments.patch` = m3g 树 vs 基线 的完整 diff 170 行，含 M3e 补丁全部 hunk + 实验 hunk" | **PASS**（残留 nits 见 §3） |
| D4 | `out/build/SHA256SUMS.txt` 5 项且带路径前缀、漏文件 | `out/build/SHA256SUMS.txt` **14 项**、全部相对文件名（Image/config.buildinfo/en7523-sr3101fa.dtb/feeds.buildinfo/kernel.config/m3e-kernel.patch/mksquashfs-m3d.log/mksquashfs-m3e.log/openwrt-…manifest/openwrt-sha256sums.txt/openwrt.config/root.squashfs/version.buildinfo/wireless.x3.conf）；在 `out/build/` 内 `sha256sum -c` → **14/14 OK**；归档 `02/…/out/build/SHA256SUMS.txt` sha 与仓库相同（`9bd277c6…`）、在归档 out/build 内 `sha256sum -c` 全 OK | **PASS** |
| D5 | 报告 C 行 L2B 取值矩阵 10 个 vs `l2b2.sh` 9 个 | 报告 §4-C 行改为"`l2b2.sh` 实际生效的 9 个值：0x1d077f / 0x1d075f / 0x1d071f / 0x1d070f / 0x19075f / 0x1d0707 / 0xf7f / 0x703 / 0x70f"，与 `patches-m3d/experiments/l2b2.sh` `for v in` 9 值逐项一致；表下注："`l2b.sh`（第一次 L2B 矩阵…）在 m3g 刷机后运行，当时 `/tmp/rw.sh` 已被清空 → poke 实际未生效，其结果作废；上表以 `l2b2.sh`（`/tmp/rw.sh` 有效）为准" | **PASS** |
| D6 | M3_acceptance §17 文案（"devmem/devmem"、"`pe/`"、"2 行补丁"） | §17 现文："系统无 devmem、无 /dev/mem"（无重复）；无 "`pe/`" 字样；"**8 行 hunk 补丁**在 `patches-m3d/experiments/x3-offload-experiments.patch`" | **PASS** |
| D7 | `ppe_hash_re.md` §2 措辞张力（HIR=10 推断、FB 窗口"从不"、C 段肯定语气） | §2 Addendum 含"**阅读提示（与 §1/§6 的关系）**：本节为后续更新，结论优先；§1/§6 中'GET_HIR 是 10 还是 12 未定'已在本节确定（EN7523=HIR=10）…"，结论按"已证实/推断"标注；FB 窗口句改为"**在 `hw_nat.ko` 内未见到把条目直接 memcpy 到 `TB_BASE` 指向的 DMA 内存的路径**"（"从不"→"未见到"）；新增"**§2 后续实测回填**"（清 GLO_CFG bit6 后 hash 仍 20885 → 推论未获证实；FE 窗口写条目被接受但仍不命中；`hash=512 reason=0x1e` 提示 RX 掩码仍待 `eth.ko/qdma_lan` 确认） | **PASS** |
| D8 | scratch 目录缺说明 | `m3-work/SCRATCH-only.txt` 存在（521B，17:56）：列 m3d2/m3d3（15:00–15:20 追因测试内核）、m3f/m3g（16:56–17:47 第二轮）、并注明 m3e=已发布（=out 来源）、m3d=上一版；"未归档、未发布"，发布口径以 `x3-owrt/out` 为准 | **PASS** |

## 2. 归档 / 发布面 / 设备

| 检查项 | 实测 | 判定 |
|---|---|---|
| 主归档 SHA | `<archive>/SHA256SUMS.txt` **3665 行 → 3665/3665 OK** | PASS |
| 给师傅归档 SHA | `给维修师傅-雷神X3救砖/SHA256SUMS.txt` **87 行 → 87/87 OK** | PASS |
| 两 zip | `雷神X3-逆向与移植.zip` 483,886,241B（17:57）、`给维修师傅-雷神X3救砖.zip` 65,756,727B（17:57）；`unzip -t` 两者均 "No errors detected" | PASS |
| 私钥 | 主归档 find `x3_ssh_key*`/`id_rsa*`/`id_ed25519*` → 0 项 | PASS |
| 归档 out = M3e | `02/…/out/KernelB.pad` sha `71409a4f…`、`RootfsB.pad` `fcadef48…`；`out/SHA256SUMS.txt` 6/6 OK；`x3_verify_out.py` → five `0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba`、**RESULT: PASS** | PASS |
| 归档同步 | `x3-owrt/out` / `x3-owrt/reports` / `patches-m3d` / `x3-owrt/tools` 与归档 02 对应目录 `diff -rq` 均 **0 差异**；`03/…/11-参考资料` 与救援 `11-参考资料` `diff -rq` 0 差异；归档 reports 含 `audit_m3e_final_r3.md`、`offload_experiments_m3f_m3g.md`、`ppe_hash_re.md`；00-先看这里 与 02/【说明】 均含 experiments 指引 | PASS |
| 设备（只读 SSH） | `uname -r`=**6.18.64**；`/root` 空；`tc filter show dev eth0 ingress` 0 行、无 clsact qdisc；dmesg `x3dbg=0 x3rx=0 x3l2dbg=0 x3test=0`；`/sys/kernel/debug/ppe`=`bind entries flows raw regs whnat`（无 x3test）；AP=`phy0-ap0`+`phy1-ap0`（5G ch36 160MHz）、`sta=0`；`x3-mode mode`=ap、（无 pending/backup）；`/tmp` 无实验残留；`lsmod` 无 x3reg；uptime 975s | PASS |
| postcheck | `python3 x3-owrt/tools/x3_flash.py postcheck --mode openwrt --tclinux 0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba` → **POSTCHECK PASS (41/41)**（8 项 M3e 检查全 PASS：WPAS=1、WPAPROC=2、X3MODE=ap、X3PEND=no、X3RCD=2、GUEST=X3-Guest/1,X3_5G-Guest/1、KV=1/1,1/1、STAIF=0） | PASS |

## 3. 残留 nits（Info 级，不阻塞发布，无需再改）

- **N1（Info）**：`reports/offload_experiments_m3f_m3g.md` 行 74 仍写 tc 补丁"（2 行）"（同一 hunk 在 `M3_acceptance.md §17` 已改口径为"8 行 hunk"）；行 10 的 m3f 条目括号里仍带 `x3-offload-experiments.patch` 文件名（行 5 已明确该 patch = m3g 树 vs 基线、含 M3e+实验全部 hunk）。属表述残留，不影响数据/结论。
- **N2（Info）**：`reports/ppe_hash_re.md` §2-C 仍保留"该字段就是…不是垃圾"措辞（紧随其后已有"待 x3test=1 换 dport 验证"/"RX 掩码仍待 `eth.ko` 确认"等限定，且 §2 回填已给出反例 `hash=512 reason=0x1e`）。
- **N3（Info）**：`m3-work/patches-m3d/experiments/x3-offload-experiments.patch` 与仓库 `patches-m3d/experiments/` 副本同 sha 共存（scratch 重复，已由 `SCRATCH-only.txt` 说明，无归档影响）。

## 4. 总体评价

- r3 的两个 Med（D1 缺实验 patch、D2 build_dir 留 m3g 内核）与四个 Low（D3–D6）及 D7/D8 均已实际修复并以命令输出复核；修复未触动设备与已发布 `out/`（`x3_verify_out.py` 仍 PASS、6/6、41/41）。
- 归档两侧 SHA 全 OK（3665/3665、87/87）、zip 重建且 `unzip -t` 无错、无私钥；设备保持干净 M3e 状态（无 tc/无实验打印/无 ppe x3test/无 STA/无残留）。
- **判定：GO**（可发布/可交付；仅 §3 的 Info 级文案 nits 可选后续顺手修）。
