# M3e 最终独立审核（round 5）——第三轮 900 追因记录 + 恢复状态复核

> task-18；审核人 `audit-final-r5`；时间 2026-12-31 20:18–20:3x（Asia/Shanghai）。
> 原则：只读复核（设备仅 SSH 只读 + 只读 `postcheck`；未改设备/仓库/归档/内核树），仅写本报告 `reports/audit_m3e_final_r5.md`。
> 前置：`reports/audit_m3e_final_r4.md`（GO）、`reports/offload_experiments_m3f_m3g.md §9`、`reports/ppe_hash_re.md §3`、`reports/vendor_fe_init_re.md`。

## 0. 结论：**GO-with-notes**（发布面/设备/归档/树 全 PASS；仅 **2 Low + 4 Info** 文档类缺陷，均不阻塞发布，建议顺手修 D1/D2）

**900 仍未达成**，报告口径如实；第三轮的两条假设（原厂 `FoeHashFun` L2 槽、上报槽±1）均被实测否决并记录在案；`out/` 与设备始终是 M3e。

## 1. 设备（只读 SSH，20:19–20:22）

| 项 | 实测 | 判定 |
|---|---|---|
| uname | `6.18.64`（uptime 419.84s） | PASS |
| `/root` | 空（`ls -A` 无输出） | PASS |
| tc | `tc filter show dev eth0 ingress` 0 行；qdisc = `mq 0: root`（默认，无 clsact） | PASS |
| 调试内核痕迹 | `dmesg \| grep -cE 'x3dbg\|x3rx\|x3l2dbg'` = **0** | PASS |
| ppe debugfs | `bind entries flows raw regs whnat`（**无 x3off** → M3e 内核，非 m3h） | PASS |
| `/tmp` | 仅 OpenWrt 常规项（TZ/dhcp.leases/etc/lib/run/state… + maofan*.json）；无 `x3reg.ko`/`x3poke.ko`/`rw.sh`/`fefill*` | PASS |
| 模块 | `lsmod` 无 `x3reg`/`x3poke`/`cls_flower`/`act_mirred`/`sch_ingress`（0） | PASS |
| 无线 | 2 个 AP 接口（`iw dev` Interface ×2）；`iwinfo phy1-ap0`：**Channel 36 (5.180 GHz) HE160**；2.4G phy0-ap0 在；guest=`11`（关） | PASS |
| 模式 | `x3-mode status`：`ap (pending=no)`、br-lan 192.168.1.13 | PASS |
| cmdline | `0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba` | PASS |
| **postcheck** | `x3_flash.py postcheck --mode openwrt --tclinux 0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba` → **POSTCHECK PASS (41/41)** | PASS |

## 2. 发布产物 `x3-owrt/out/` = M3e（20:19 复核）

| 项 | 实测 | 判定 |
|---|---|---|
| KernelB.pad / RootfsB.pad | `71409a4f…` / `fcadef48…`（SHA256SUMS 6/6 `sha256sum -c` OK） | PASS |
| Image | `out/build/Image` = `953fb6db…`；从 `out/KernelB.bin` 解 FIT→lzma 解出 Image sha=`953fb6db…`（14,778,880B） | PASS |
| root.squashfs | `44cde55b…` | PASS |
| five / verify | `0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba`；`x3_verify_out.py` → **RESULT: PASS** | PASS |
| m3h/m3f/m3g 是否混入 out/ | 否：out/ 无任何 `x3off`/`x3test`/`x3rx` 痕迹；m3h 包在 `m3-work/m3h/pack/`（scratch，KernelB.bin `f78f50ab…`；解出 Image **`ac97b63c…`**，与报告一致） | PASS |

## 3. 内核树（20:20 复核）

- `git -C m3-work/src/kernel-git diff`（70 行）与 `m3-work/patches-m3d/m3e-kernel.patch` **逐字节相同**（`diff -q` → IDENTICAL）。
- `build_dir/.../linux-*/arch/arm/boot/Image` = **`953fb6db…`**（== out/build/Image）；strings：`x3rx=0 x3off=0 x3test=0`（M3e 内核）。
- build_dir `airoha_{eth,ppe,ppe_debugfs}.c` 与 kernel-git 三文件 `cmp` → **SYNC**。
- `m3h` 补丁= `M3e + x3off`：114 行、8 hunk、含 `x3off`、不含 `x3test`；对 HEAD 抽出三文件 `patch -p1 --dry-run` **干净通过**（`x3-offload-experiments.patch` 170 行同样对 HEAD 通过）。

## 4. 第三轮记录（报告/补丁/工具）

| 项 | 实测 | 判定 |
|---|---|---|
| `offload_experiments_m3f_m3g.md §9` | 存在（19:45–20:35 第三轮）：V 候选 0x4f56/0x54d4/0x4f28/0x54aa/0x5944/0x457a/0x741e 换算 sw（4438/5844/4392/5802/6980/1914/13854，逐一复核 ✓）；FE 窗口 7 候选（20310/3926/4438/21716/22852/20264/21674）全不命中；`x3off` 0/−1/+1/−2 → 01395、00385→01394/01396/01393 全不命中；`x3poke` ioremap RAM 告警不可用；明确"**仍未命中**"+"两条假设否决"+剩余未知 | PASS |
| `M3_acceptance.md §17` | 追加「19:45–20:35，第三轮…仍未命中」；含 m3h Image `ac97b63c…`、postcheck 41/41、设备回 M3e | PASS |
| `RE_X3.md §12.8` | 存在，内容一致 | PASS |
| `ppe_hash_re.md §3` | unicorn 仿真 `FoeHashFun`（HIR=12）：htype→mode、shift=0、ror(seed,24)=0x34567812、w=w1^w2^w3、V=0x4000+((r4p^r3)<<1)（必偶）；L2 V=0x4f56/0x54d4、IPv4 5T 0x457a/0x741e 等 → 报告 §9 引用一致 | PASS |
| `patches-m3d/experiments/` | `x3-offload-experiments-m3h.patch`(114 行, sha `0fa9c1b5…`)、`x3poke.c`/`x3poke.ko`(vermagic 6.18.64)、`Makefile.x3poke`、`fefill.sh`、`fewtest.sh`、`offtest.sh` 均在（repo 与归档一致） | PASS |
| `patches-m3d/README.md §8` | 已列出新文件；**但见 D1（结构错位/标题未改）** | D1 |
| 诚实性 | §9/M3_acceptance/RE_X3 均写"900 未达成/假设否决"；全库 grep 无"900 已达成/已攻克"类表述；"FE 窗口读回成功"与证据一致（先污染窗口→读命令 0x4f56→0xf20 回 0x2500138b，说明写入了窗口；报告同时保留"表/写入口未定"的限定） | PASS |

## 5. 归档 / 发布面（20:24–20:27）

| 项 | 实测 | 判定 |
|---|---|---|
| 主归档 SHA | `雷神X3-逆向与移植/SHA256SUMS.txt` **3685 行 → 3685/3685 OK**；文件覆盖完整（`all=3698` = 3685 + 13 个嵌套 `SHA256SUMS.txt`，后者按名不列入顶层清单，与 r3/r4 口径一致） | PASS |
| 主归档同步 | `02/…/patches-m3d` == repo（`diff -rq` 0）；`02/…/out` == repo `out/`（0）；`02/…/reports` == repo `reports/`（0）；`out` build 内 14 项 SHA OK | PASS |
| 救援归档 SHA | `给维修师傅-雷神X3救砖/SHA256SUMS.txt` **98 行 → 98/98 OK**；`11-参考资料` == `03-给维修师傅的X3救砖说明/11-参考资料`（diff 0）；均含 `patches-m3d/experiments/` 全部 16 文件 | PASS |
| zip | `雷神X3-逆向与移植.zip` 483,985,634 B（≈483.99MB）、`给维修师傅-雷神X3救砖.zip` 65,815,144 B（≈65.82MB）；`unzip -t` 两包均 **No errors**；zip 内含 m3h patch（主 2 条、救援 1 条）与 experiments 全部文件（主 34 条、救援 17 条） | PASS |
| 私钥 | 主归档 `find \( x3_ssh_key* \| id_rsa* \| id_ed25519* \)` → **0** | PASS |

## 6. 缺陷（均文档/工作区，不阻塞发布）

- **D1（Low）`patches-m3d/README.md §8` 文案错位**：① 标题仍写「第二轮 900 追因实验（m3f/m3g，未发布）」，但已含第三轮 m3h 文件；② `x3-offload-experiments.patch` 那条（第 73 行）以「：」结尾，其 ①②③ 子项被挤到第 75 行 `x3poke…` 那条的句尾（因为新条目插在了中间）。**修法**：标题改「第二轮/第三轮 900 追因实验（m3f/m3g/m3h，未发布）」；把 73 行的 ①②③ 移回该条冒号后（或单独成子项），m3h/x3poke 各自成条。涉及同步：repo `patches-m3d/README.md` → 主归档 `02/patches-m3d/` 与救援 `11-参考资料/patches-m3d/`、`03/11`。
- **D2（Low）`m3-work/SCRATCH-only.txt` 未提 m3h**（grep `m3h` = 0；任务要求提及）。**修法**：加一行 `m3h/ 19:45–20:35 第三轮 900 追因测试内核（x3off 旋钮；rootfs=M3e；pack 在 m3-work/m3h/pack）`。仅工作区，不入归档。
- **D3（Info）`x3-offload-experiments-m3h.patch` 无 `m3-work` 副本**（仅 repo `patches-m3d/experiments/` + 归档；sha `0fa9c1b5…`）。任务口径为"if any"，不构成缺陷；如需与 170 行 patch 对齐可 `cp` 一份到 `m3-work/patches-m3d/experiments/`。
- **D4（Info）第三轮未写入"导读面"**：`00-先看这里…md`、`02/…/【说明】这是啥.txt`、`out/说明.txt`、`README-M3.txt` 只有 17:47「第二轮追因（未成）」note，无 19:45–20:35 第三轮 note。**不构成错误**（"900 未达成"的结论仍真），但建议补一句（如「第三轮：原厂 FoeHashFun 槽 + 上报槽±1 均不命中，900 仍未达成；见 §9」）；补后需重算两 SHA（3686/99）并重打 zip。
- **D5（Info，M3e 遗留口径）**：发布文档里的「`KernelB.bin 4,539,244`」实际是 `tclinux_info[0]`/FIT total（0x45436c）；`KernelB.bin` 文件实际 **4,539,500**（=0x100+0x45436c；从 `out/KernelB.bin` 解析得 `hdr2_total=0x45446c` ✓）。同处 `pack.log` 的「(<0x4E0000 by 572,308)」用的是文件大小 4,539,500（正确）；M3d 的 4,443,240 恰为文件大小。属既有文档小瑕（r3/r4 未列），不影响 SHA/verify/刷写（均按实际文件）。
- **D6（Info，流程）**：本报告写入 `x3-owrt/reports/` 后，归档与 repo 会差这 1 个文件。**lead 需**：`rsync reports → 02/reports` + `rsync reports --exclude raw → R2/11-参考资料` + `R2 → 03/11` → 重算两 SHA（预期主 **3686**、救援 **99**）→ 重打两 zip → `unzip -t`。
- 既有 Info nits（r4 N2/N3）仍在：`ppe_hash_re.md §2-C` 肯定语气句、`m3-work` 与 repo 同 sha 的 patch 副本共存（SCRATCH 已说明）。不阻塞。

## 7. 复核的数值自查（抽查）

- 0x4f56=20310→sw 20310−16384+512=4438 ✓；0x54d4=21716→5844 ✓；0x4f28=20264→4392 ✓；0x54aa=21674→5802 ✓；0x5944=22852→6980 ✓；0x457a=17786→1914 ✓；0x741e=29726→13854 ✓；htype0 0x9c8<0x4000 ✓。
- `x3off`：off=0→01395/00385（5013/901）；−1→01394、+1→01396、−2→01393 ✓（与 m3h 语义「提交槽=上报槽+offset」一致）。
- m3h Image `ac97b63c…` 由 `m3-work/m3h/pack/KernelB.bin` 解出复算 ✓；M3e Image `953fb6db…` 由 `out/KernelB.bin` 解出复算 ✓。

## 8. 判定明细

- 设备/发布产物/树/归档/zip/私钥/诚实性：**PASS**。
- 缺陷：D1 Low、D2 Low（均为文档/工作区文案，不影响 M3e 发布面与设备）；D3–D6 Info。
- **结论：GO-with-notes**（修 D1/D2 并完成 D6 的归档同步后即闭卷；无需改 `out/`、无需重刷设备）。
