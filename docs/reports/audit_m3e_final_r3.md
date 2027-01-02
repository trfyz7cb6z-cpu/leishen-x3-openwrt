# M3e 最终独立审核（round 3）——900 第二轮实验回退后的状态/文档/归档一致性

> task-15；审核人 `audit-final-r3`；时间 2026-12-31 17:5x（Asia/Shanghai）。
> 原则：只读复核（设备仅 SSH 只读命令 + 只读 `postcheck`；未改设备/归档/仓库），仅写本报告文件。
> 审核对象：设备（应=M3e）、发布产物 `x3-owrt/out`、内核源码/构建树、`patches-m3d/experiments`、`reports/offload_experiments_m3f_m3g.md` 等文档、两份归档与 zip。

## 0. 结论：**GO-with-notes**

- **设备、发布镜像（out=M3e）、内核源码树、归档完整性 全部 PASS**：设备已干净恢复 M3e（postcheck **41/41**、无 tc 规则、`/root` 空、`/tmp` 无实验件、`x3l2dbg/x3dbg/x3rx`=0、无 `ppe/x3test`、2 AP、5G ch36 160MHz、x3-mode ap、guest disabled、无 STA、ubus hostapd+wpa_supplicant）；`out/`=M3e（KernelB.pad `71409a4f…`、RootfsB.pad `fcadef48…`、five `0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba`）；`kernel-git` diff **逐字节等于** `patches-m3d/m3e-kernel.patch`（70 行），build_dir 源码同步；归档 3662 项 SHA 全 OK、zip `unzip -t` 无错、无 `x3_ssh_key`/`id_*`。
- 但"实验记录/构建树"有 **2 个 Medium + 4 个 Low** 打包类缺陷（均不涉及设备/已发布镜像/刷写，可在收尾修正后转 **GO**）：
  - **D1（Med）** `patches-m3d/experiments/x3-offload-experiments.patch` **缺失**（只在 `m3-work/patches-m3d/experiments/`；仓库 `patches-m3d/`、归档 `02/.../patches-m3d/`、`03/.../11-参考资料/patches-m3d/`、zip 与给师傅归档都没有）——而 3 处文档明确引用它；
  - **D2（Med）** `openwrt/build_dir/.../linux-*/arch/arm/boot/Image`（及 `vmlinux`）仍是 **m3g 实验内核**（`0c222f54…`，14,779,072B，含 `x3rx/x3dbg/x3test`），源码已恢复 M3e → 若按惯例用 build_dir 的 Image 重打包会**静默打包成 m3g**。
  - D3–D6（Low）见 §5：patch 基线口径、`out/build/SHA256SUMS.txt` 格式/覆盖面、`l2b2.sh` 缺 1 个取值、文案 nits；D7 为 `ppe_hash_re.md` 内部措辞张力（推断 vs 已证），D8 为 scratch 目录提示。

---

## 1. 方法与证据来源

- 设备：`ssh -i /tmp/x3_ssh_key -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@192.168.1.13 '<只读命令>'`；`python3 x3-owrt/tools/x3_flash.py postcheck --mode openwrt --tclinux 0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba`。
- 产物：`x3-owrt/tools/x3_verify_out.py --outdir x3-owrt/out --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb`；`sha256sum -c`；用 `x3_image_pack.parse_kernel` + `x3_verify_out.uboot_kernel_check` + `lzma` 从 m3f/m3g `KernelB.bin` 里解出 Image 复核 sha。
- 内核树：`git -C m3-work/src/kernel-git diff` 与 `patches-m3d/m3e-kernel.patch` 对比；`git apply --check`（不落盘）；`diff` 源码与 build_dir 副本。
- 归档：`<archive>`、`<archive-repair>`、两 zip（`unzip -t` / `unzip -l` 抽查）。

## 2. 设备审计（应=M3e 恢复态）——全部 PASS

| 检查项 | 实测 | 判定 |
|---|---|---|
| uname | `6.18.64` | PASS |
| cmdline tclinux_info B 五元组 | `0x45436c,0x6d5c,0x44d299,0xcc,0x5ca3ba` | PASS |
| postcheck（只读） | **POSTCHECK PASS (41/41)**（含 8 项 M3e 组网检查） | PASS |
| `/root` | 空（`[]`） | PASS |
| tc 规则/qdisc | `tc filter show dev eth0 ingress` → 0 行；`tc qdisc show dev eth0` 仅默认 `mq`+`fq_codel`（无 clsact） | PASS |
| `/tmp` 实验残留 | 无 `x3reg*`/`rw.sh`/`ab.sh`/`l2*`/`fewrite*`/`*.ko`（`tmp_x3=[]`） | PASS |
| x3reg 模块 | `lsmod` 无；`/tmp/x3reg.ko` 不存在 | PASS |
| 调试打印 | `dmesg`：`x3l2dbg=0`、`x3dbg=0`、`x3rx=0` | PASS |
| `ppe/x3test` | `/sys/kernel/debug/ppe` = `bind entries flows raw regs whnat`（无 `x3test`） | PASS |
| AP 接口 | `phy0-ap0`（ch9 40MHz）+ `phy1-ap0`（**ch36 160MHz**）；无 `sta*` 接口（`sta_ifaces=0`） | PASS |
| x3-mode | `模式: ap (pending=no)`；br-lan 192.168.1.13/24；无 wan/wwan | PASS |
| guest | `X3-Guest(disabled=1)`、`X3_5G-Guest(disabled=1)`；`guest=11` | PASS |
| ubus | `hostapd`、`wpa_supplicant` 均在 | PASS |
| 模块参数 | `wed_enable=Y`、`npu_rx=N` | PASS |
| 存储/槽位 | cmdline `root=/dev/mtdblock9`、`bootflag=1`；`mtd11=rootfs_data`、`RootfsB_Data` 在 | PASS |
| 设备 uptime | ~400s（重刷后已二次启动，状态稳定） | PASS |

## 3. 发布产物 / 内核树 / 构建树

| 检查项 | 实测 | 判定 |
|---|---|---|
| `out/` = M3e（非 m3f/m3g） | KernelB.bin `970cf0e2…` / pad `71409a4f…`；RootfsB.bin `c6818b02…` / pad `fcadef48…`；`out/SHA256SUMS.txt` 6/6 OK | PASS |
| `out/build/Image` | `953fb6db…`（14,778,880B；strings 仅 `x3l2dbg=1`，`x3rx=0/x3dbg=0`） | PASS |
| `out/build/root.squashfs` / `m3e-kernel.patch` | `44cde55b…` / `edb14c7f…` | PASS |
| `x3_verify_out.py` | `B tclinux_info five: ['0x45436c','0x6d5c','0x44d299','0xcc','0x5ca3ba']`；**RESULT: PASS** | PASS |
| `out-m3d-20261231/` 快照 | KernelB.pad `8ed42ddb…`、RootfsB.pad `99ae87f2…`（= M3d 值） | PASS |
| m3e/m3f/m3g 包 | m3e/pack KernelB.pad `71409a4f…`=out；m3f Image 解出 `48831409…`（14,779,008B，pack pad `d98f94dd…`）；m3g Image 解出 `0c222f54…`（14,779,072B，pack pad `363a2254…`）；两者 RootfsB.bin `c6818b02…`=M3e（"rootfs = m3e" 属实） | PASS |
| `kernel-git` | 仅 `airoha_ppe.c`、`airoha_eth.c` 两文件修改；`git diff` 70 行 **与 `patches-m3d/m3e-kernel.patch` 逐字节相同**；无未跟踪残留 | PASS |
| build_dir 源码 | `airoha_ppe.c`/`airoha_eth.c` 与 kernel-git **hash 相同（SYNC）** | PASS |
| **build_dir Image/vmlinux** | **Image `0c222f54…`（14,779,072B，17:16，m3g；strings `x3rx=1/x3dbg=4/x3test=1`）、`vmlinux` 17:16 同含 `x3rx`** → 源码已恢复但**构建产物未重建** | **FAIL（D2）** |
| `m3e-rootfs` 残留 | 无 `x3reg*`/`rw.sh`/`ab.sh`/`*.ko` 新增；`m3e-rootfs` 无新于 squashfs 的文件 | PASS |
| `x3reg.ko` | vermagic `6.18.64 SMP mod_unload ARMv7 p2v8`（与 M3e 内核匹配）；`x3reg.c` 用 `base=0x1fb50000, span=0x2600` | PASS |

## 4. 文档 / 口径一致性

| 检查项 | 实测 | 判定 |
|---|---|---|
| 实验报告核心数字 | Image `48831409…`/`0c222f54…`（§3 已解出复核）；寄存器 `0xee403fbc`/`0x31003001`/`0x001d077f`/`0x83e0a000`/`0x12345678`/`0x00038743`/`0x0002070f`/`0x06bbf3c0`/`0x000f000f`；`hash` 20885(=0x4000+4501 → sw 512+4501=5013 ✓)/16773(→sw 901 ✓)；`swh=589/11178/870`；A–H 矩阵、全不命中结论 | PASS（内部自洽；`swh=11178/870` 见 §4-F） |
| tc IPv4 `-EINVAL` 缺陷 | `airoha_ppe.c:3929-3936` 在 `data.eth` 非法时报 `Invalid ether addr on flow replace`；M3e 非 v1 分支（L3793–3821）确实未填 `data.eth`（只有 `case 0` L3826-3839 为 L2 填）；实验 patch 在非 v1 分支（`FLOW_DISSECTOR_KEY_IP` 之后）加了 ETH_ADDRS→`data.eth`（8 行块）→ 说法成立 | PASS |
| "2 行补丁" | 实际 patch hunk 为 8 行（2 条 memcpy + 结构） | 文案 nit（D6） |
| 设备恢复声明（41/41、无残留、内核树==m3e-kernel.patch） | 全部实测一致（§2/§3） | PASS |
| 引用 `patches-m3d/experiments/x3-offload-experiments.patch` | README:73、M3_acceptance:169、offload 报告:5/:10/:72 均引用；**该文件在 `patches-m3d/experiments/` 不存在**（只在 `m3-work/patches-m3d/experiments/`，6293B/170 行） | **FAIL（D1）** |
| patch 基线描述 | README:73 / 报告:5 称"m3g **相对 M3e** 的全部内核改动（170 行）"；实测 patch 首 hunk 为 M3e 的 `7523` RX 合并、且含 M3e 的 `memcpy(&hwe,&e->data)`→ 是 **m3g 树相对 HEAD（= m3e-kernel.patch + 实验追加）**；`git apply --check` 对 M3e 树失败；`patch -p1 --dry-run` 对 **HEAD 基线**（`git show HEAD:` 三个文件到 /tmp/headcheck）干净通过（3/3 checking 无 fail）；报告:10 又把同一 patch 文件标在 m3f 条目下 | 口径不准（D3） |
| M3_acceptance §17 / RE_X3 §12.7 / out/说明/README 顶部 / 00-先看这里 L7 / 02/【说明】 L4 | m3f/m3g 未发布、设备=M3e 41/41、900 未达成、"顺带缺陷"、下一步——与事实一致；00 与 02 均已更新（含 experiments 指引） | PASS |
| `l2b2.sh` 取值矩阵 | 脚本 `for v in` 9 个值（0x1d077f/0x1d075f/0x1d071f/0x1d070f/0x19075f/0x1d0707/0xf7f/0x703/0x70f）；报告 §4-C 列 10 个（多 `0xf5f`） | 轻微不一致（D5） |
| `ppe_hash_re.md §2` | 已标注"已证实/推断"；`bit6 PSE_HASH_OFS` 在 offload 报告中标"推测…清 bit6 实测 hash 未变（未证实）"、M3_acceptance 写"不敏感"——一致；但 §1/§6 说 `GET_HIR` 在 X3 取值未定（10/12），§2 却直接以"HIR=10（EN7523）"推导最终索引；"vendor 从不把条目 memcpy 到 TB_BASE 的 DMA 内存"为部分反汇编下的强否定；C 中"该字段就是硬件查表用的槽索引…不是垃圾"语气偏肯定（同段又留"奇数/偶数… hmm 未完"） | 措辞张力（D7） |

## 5. 缺陷清单（severity / 位置 / 修复）

| ID | 严重度 | 位置与证据 | 修复 |
|---|---|---|---|
| **D1** | **Med** | `patches-m3d/experiments/` 只有 `Makefile ab.sh fewrite.sh l2b2.sh l2meas.sh rw.sh x3reg.c x3reg.ko`（8 项）；`x3-offload-experiments.patch` 仅在 `m3-work/patches-m3d/experiments/`（6293B、170 行）。归档 `02/.../patches-m3d/experiments`、`03/.../11-参考资料/patches-m3d/experiments`、`给维修师傅.../11-参考资料/patches-m3d/experiments` 及两 zip 均缺。3 处文档引用悬空。 | `cp m3-work/patches-m3d/experiments/x3-offload-experiments.patch patches-m3d/experiments/` → rsync 到归档 02 与两处 11-参考资料（并删 `m3-work` 重复或保留）→ 重算两归档 `SHA256SUMS.txt`（主包 3662→3663 项）→ 重打两 zip → `unzip -t`。 |
| **D2** | **Med** | `m3-work/openwrt/build_dir/target-arm_cortex-a7_musl_eabi/linux-airoha_en7523/linux-file____.../arch/arm/boot/Image` = `0c222f54…`（m3g，17:16，含 `x3rx/x3dbg/x3test`）、`vmlinux` 同（17:16）。源码已=M3e。若按既有命令 `--image "$L/arch/arm/boot/Image"` 重打包会静默产出 m3g；`out/` 本身正确（`953fb6db…`）。 | 重跑增量内核构建（`/tmp/kbuild.sh`，存在、721B）→ 校验 `sha256sum` 回到 `953fb6dbd81f47c472b4f458328ca26839bf22cec382127f6d0db56a1a45508f` 且 `strings | grep -c x3rx == 0`；若字节不一致（不可复现）则须改 out 并重新走审核/刷写（预期一致，M3e 构建参数固定 `KBUILD_BUILD_TIMESTAMP="Wed Dec 30 16:00:57 2026"`）。 |
| **D3** | Low | README:73 + 报告:5 称 patch 为"m3g 相对 M3e"；实测为 m3g 树 vs HEAD（含 m3e-kernel.patch 全部 hunk）；报告:10 把同一 patch 标在 m3f 下。 | 改口径："`x3-offload-experiments.patch` = m3g 树相对 HEAD 的完整内核 diff（= `m3e-kernel.patch` + m3f/m3g 实验追加，170 行，apply 基线为 HEAD，不是 M3e）"；或补一份 M3e→m3g 的 delta。 |
| **D4** | Low | `out/build/SHA256SUMS.txt`：5 项、路径带前缀 `x3-owrt/out/build/...` → 在 `out/build/` 或 `out/` 下 `sha256sum -c` 失败（只能从仓库根跑）；且遗漏 `openwrt-...manifest / openwrt.config / kernel.config / openwrt-sha256sums.txt / config.buildinfo / feeds.buildinfo / version.buildinfo / mksquashfs-m3e.log`（M3d 快照为 11 项 **相对路径**）。 | 在 `out/build` 内重生成相对路径 SHA（13 项：M3d 11 项 + `mksquashfs-m3e.log` + `m3e-kernel.patch`；或 12 项 + 保留 mksquashfs-m3d.log）→ 同步归档 → SHA/zip。 |
| **D5** | Low | 报告 §4-C 的 L2B 矩阵含 `0xf5f`；`l2b2.sh` 循环 9 值缺 `0x00000f5f`。 | 把 `0x00000f5f` 加进 `l2b2.sh`（或报告注明该项为手工 `rw.sh` 单测）。 |
| **D6** | Low | M3_acceptance:166 "无 devmem/devmem 可用"（重复）；:170 "`pe/` 内核源码树"（应为"内核源码树/`kernel-git`"）；"2 行补丁"实为 8 行 hunk。 | 文案修正。 |
| **D7** | Low | `ppe_hash_re.md` §1/§6 称 `GET_HIR` 未知、`bit16` 推断；§2 addendum 直接以 "HIR=10（EN7523）" 推出最终索引；"vendor 从不…memcpy 到 DMA" 过强；C 段落语气偏肯定又留 "hmm 未完"。 | §2 注明"HIR=10 为工作假设（或说明如何定到 10）"；把"从不"改"在已转录的 hw_nat 路径中未见"；C 段把"就是…不是垃圾"改为"最可能/与 … 一致（仍待验证）"。结论（未命中、900 未达成）不受影响。 |
| **D8** | Info | `m3-work/m3f/`、`m3-work/m3g/`（各仅 `pack/`，含实验内核；未进归档）、以及早前 `m3d2`/`m3d3` 仍在。 | 保留作 scratch 即可（不归档、不用于刷写）；建议各放一行 `SCRATCH-only.txt` 说明。 |

## 6. 归档审计

| 检查项 | 实测 | 判定 |
|---|---|---|
| 主归档 SHA | `SHA256SUMS.txt` 3662 行；`sha256sum -c` **3662/3662 OK**、0 失败 | PASS |
| `02/.../out` vs `x3-owrt/out` | `diff -rq` 无差异（含 6 个 pack 文件、build、说明/README、pack/verify.log） | PASS |
| `out-m3d-20261231/` | 存在；KernelB.pad `8ed42ddb…`、RootfsB.pad `99ae87f2…` | PASS |
| reports / patches-m3d / tools 同步 | `diff -rq` 均无差异（含 6 份 `audit_m3e_*`、4 份新分析、`offload_experiments_m3f_m3g.md`、`ppe_hash_re.md`、`ap_l2_offload_design.md`、`mt7915_whnat_tx_design.md`） | PASS（除 D1 缺文件） |
| 00-先看这里 / 02/【说明】 | 均含"第二轮 900 追因（未成，已回退）"更新（00 L7；02 L4） | PASS |
| 私钥 | 未发现 `x3_ssh_key*`/`id_rsa*`/`id_ed25519*`；仅原厂 rootfs 自带 `fhrom/fhconf/{cacert,privkey}.key`（属 01 原厂备份，说明已标"含密钥材料勿外传"） | PASS |
| 主 zip | `雷神X3-逆向与移植.zip` 483,873,150B（17:48）；`unzip -t` 无错；`unzip -l` 无 `x3_ssh_key`；experiments 18 条（=02 + 03/11 两份，**无 patch**，随 D1 修） | PASS（D1 同步修） |
| 给师傅归档 | `SHA256SUMS.txt` 86 项 **86/86 OK**；`11-参考资料` 含 4 份新报告 + `patches-m3d`（含 experiments，无 patch）；`03-给维修师傅的X3救砖说明/11-参考资料` 与之 `diff -rq` 一致；`给维修师傅-雷神X3救砖.zip` 65,755,946B（17:48），`unzip -t` 无错 | PASS（D1 同步修） |

## 7. 建议收尾（仅 lead 执行；本审核未改动任何文件）

```bash
cd <workspace>
# D1
cp m3-work/patches-m3d/experiments/x3-offload-experiments.patch patches-m3d/experiments/
# D2（期望 Image 回到 953fb6db…，x3rx 计数 0）
/tmp/kbuild.sh >/tmp/kbuild_restore.log 2>&1; tail -3 /tmp/kbuild_restore.log
L=$(ls -d m3-work/openwrt/build_dir/target-arm_cortex-a7_musl_eabi/linux-airoha_en7523/linux-*|head -1)
sha256sum "$L/arch/arm/boot/Image"; strings "$L/arch/arm/boot/Image" | grep -c x3rx
# D4
(cd x3-owrt/out/build && sha256sum Image root.squashfs en7523-sr3101fa.dtb \
   openwrt-airoha-en7523-leishen_sr3101fa.manifest openwrt.config kernel.config \
   openwrt-sha256sums.txt wireless.x3.conf config.buildinfo feeds.buildinfo version.buildinfo \
   mksquashfs-m3e.log m3e-kernel.patch > SHA256SUMS.txt && sha256sum -c SHA256SUMS.txt | tail -2)
# D3/D5/D6/D7：按 §5 改文本/脚本（不动设备/镜像）
# 同步 + SHA + zip（D1 后主归档 3663 项、给师傅 87 项）
A=<archive>; R=<archive-repair>
rsync -a --delete patches-m3d/ "$A/02-逆向与移植资料（报告+工具+镜像）/patches-m3d/"
rsync -a --delete x3-owrt/reports/ "$A/02-逆向与移植资料（报告+工具+镜像）/reports/"
rsync -a --delete x3-owrt/out/ "$A/02-逆向与移植资料（报告+工具+镜像）/out/"
rsync -a --delete --exclude raw x3-owrt/reports/ "$R/11-参考资料/"; rsync -a --delete patches-m3d/ "$R/11-参考资料/patches-m3d/"
rsync -a --delete "$R/11-参考资料/" "$A/03-给维修师傅的X3救砖说明/11-参考资料/"
cp x3-owrt/README-updates... # 按既有流程重算两归档 SHA256SUMS.txt → 重打两 zip → unzip -t
```
（如只修 D1：必须至少完成"补 patch + 同步归档两处 + 重算 SHA + 重打 zip"；D2 强烈建议一起做，否则下次重打包有打错内核的风险。）

## 8. 总体评价

- **发布状态（设备 + out + 归档完整性）无缺陷**：M3e 恢复彻底、干净，41/41 通过；`out/` 与归档逐字节一致；内核源码树与 `m3e-kernel.patch` 一致。第二轮 900 追因的结论（未命中、900 未达成、设备已回退）在设备与文档中相互印证，实验数据（Image sha、寄存器值、hash/swh、矩阵）可复核且自洽。
- **待办集中在"实验资料打包"**：D1（缺 patch 文件，3 处引用悬空）与 D2（build_dir 留 m3g Image，重打包隐患）应修；D3–D7 为措辞/格式小项。
- 修完 D1/D2（及随手的 D4）并重建归档后，本审核项可由 **GO-with-notes** 转为 **GO**。
