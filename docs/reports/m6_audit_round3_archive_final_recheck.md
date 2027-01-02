# M6 #5 最终冻结只读复验（archive_final2_recheck）

审计员：`audit3-archive`。全程只读核对，未改任何归档、维修包、zip 或工作区文件；未 SSH/adb。所有 Python 调用均带 `-B` 与 `PYTHONDONTWRITEBYTECODE=1`；`tools` 脚本验证只在临时解压副本中执行。临时目录已删除。

## 1. 结论与放行方式

- 数据、结构、哈希、软链接、zip 与外部旁挂 `.sha256` 校验**全部独立实测通过**。上一轮我列出的 P1、P2、P3、P4 主体项均已闭环。
- 复核中还发现 **3 处极短纯文字笔误**（各只有几个字符，位于文档，不涉及任何代码、脚本或二进制），见 §3 末尾“待顺手清理 3 项”。
- 结论：**`VERDICT: GO`**（按 lead 已公开的收尾约定执行）：在 lead 已计划的“用签署 GO 报告替换两个同名 `*_final_recheck.md` → refreeze”这一步骤中，**把 §3 的 3 处纯文字替换一并做掉**（只改那几个字符，不动任何代码/工具/其它结论），随后正常重打 zip 并最后生成外部 `.zip.sha256`。
- 封口阶段我只做**哈希与结构一致性确认**（新 zip 大小/sha 与外部 `.sha256` 匹配、`sha256sum -c` 通过、`unzip -t` 通过、解压 `verify_archive` 通过、差异仅限那 3 处文字与 2 份报告替换），不再重开内容审查。

## 2. 独立实测通过项

- 主 zip：740111093 B，sha256 `bb85eecfe889ee7a29c03ef6054e3ac52310478abef4312eda2470806ac9de7b`，与指定完全一致。
- 维修 zip：66912330 B，sha256 `f19aa78c19d6d8702066e42ef8ad0dd2f164fd8c29af4da6f36150e5f5e78a13`，与指定完全一致。
- 外部旁挂：`雷神X3-逆向与移植.zip.sha256` 与 `给维修师傅-雷神X3救砖.zip.sha256` 均已在 `<archive>/` 与 zip 同目录存在；在该目录执行 `sha256sum -c` 两个文件均 `OK`（rc=0），内容即上述 zip sha 加文件名。§28.7 包内文字已改为哈希只写外部旁挂与最终汇报，不再指向包内 `flash_exec_log`。
- X4 两个目录与两个 zip 时间戳仍为 2026-12-30，未触碰。
- 磁盘三层：A `sha256sum -c` **OK=4180 / FAILED=0**（`--quiet` rc=0），`verify_archive.py` 输出 `files checked=4180, symlinks checked=997, errors=0`（rc=0）；R 与 A/03 各 **OK=134 / FAILED=0**，verify 各 **134/0/0**；`R/10` 内层通过。
- 反向覆盖：`A` 4180 项对应磁盘 4181 个常规文件（未列入仅 `SHA256SUMS.txt` 自身）；R/A03 134 项对应 135 个（仅自身未列）。`SYMLINKS.txt` 997 项与磁盘 997 链接逐一 `readlink` 完全一致（0 不一致）。目录全 0755、文件全 0644，0 个 `__pycache__`/`.pyc`。
- `R` 与 `A/03` `diff -rq` 为 0；A 根、R、A/03 三份导航 sha 完全相同。
- zip：`unzip -t` 均 rc=0。系统 `unzip` 全新解压后，997 软链接全恢复（与磁盘逐条缺 0、多 0、target 不一致 0）；解压主树与磁盘 A、解压维修与 R、解压 A/03 与 R 的 `diff -rq` **全 0**；解压后三处 `verify_archive.py`（4180/997/0、134/0/0、134/0/0）与 `sha256sum -c --quiet` 全部 rc=0。
- 内部清单全过（`out` 6/6、`out/build` 48/48、`release` 各 4/4、`out-m*` 全 0 失败；`maofan` 11 项为 README 所述预期）。
- 在临时解压副本中运行 `x3_verify_release.py` 输出 `OK - 0 issues`；`x3_verify_out.py` 输出 `RESULT: PASS`，five 为 `0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742`。

## 3. 上轮各项闭环核对

已确认闭环的项：
- `P1-1`：`A/00` :84 `--tclinux` 已为 M6 #5 five `0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742`；:101 已为 `` `out/` = M6 #5 终版 ``（4,541,008 / 6,118,070）；:102 已写“当前 M6 #5”；:40 指针已为“顶部 M6 #5 段”。R 与 A/03 导航与 A/00 完全同步。
- `P2-1`：§28.7 列出固定 **12 个**精确文件名（5 初轮 + 7 复验补充），12 个文件全部在 `B/reports` 和 `R/11` 中存在（缺失 0）。kernel `*_recheck`、daemon `*_final_recheck`、scripts `*_final_recheck` 文件内都有签署的 `VERDICT: GO`。文中写明“结论以各报告内签署 `VERDICT` 为准”，无预写 GO。按约定，`archive_final_recheck` 与 `repo_final_recheck` 两份在收本 GO 后替换为签署全文。
- `P2-2`：外部两个 `.zip.sha256` 已生成且 `sha256sum -c` 通过；§28.7 文字已同步（见 §2）。
- `P2-3` 主体：§16 已写 66,894B / `0aad7803`、守护 v6.4 `99,312B` `15df2f81` / 源 56,903B `d965bbe4`；§17 已标“历史”且 :174/:180 改“当时（M6 #4）”；:181 已无“全部 GO”。
- `P3-1`：`:763` 已指“现行 M6 #5 见 §28.6”；`:794/:795` 已指 `§28.7`；`:799` 已注明历史时点并指向 `§28.7`；`README` 审核闭环已列 `M6 #5（当前）` 与 `M6 #4（历史）`；`flash_exec_log` 的 M6 #4 标题已改历史。
- `P3-2` 主体：A/00、B/【说明】、M3_acceptance、R/09、RE_X3 均已为 `614–666`；`raw/m6_5_verify.txt` 末尾新增了 App 补充取证小节（含 `m3j_app_runs.txt` 历史区间与截图读数）。
- 上轮 P4 项均已落地：`RE_X3` §22/§23 加历史、“当时守护/当时产物”、无 `。。`、`port.patch` 早期快照限定；`TESTING:105` 改“该节记录时固件（历史）”；`R/02` 时间 `19:2x`；`R/09` 新增 M6 #4 历史段；`B/【说明】` 第 17 行加历史前缀；`release/README` M6 #4 行改“无独立目录（历史）”。

### 待在你本轮已计划的 refreeze 中顺手改掉的 3 处纯文字笔误（见开头放行说明）

1. **conf 字节数写错**：`patches-m3d/README.md:168`（工作区与 B 同步）写 `conf 1,954B sha 2bd1ac2c…`。原始证据 `B/reports/raw/m6_evidence.txt:231` 显示该 sha（:219 `2bd1ac2c4cce7ac0…`）的文件大小是 **1160 B**（1,954B 是 `dhcp` 的大小）。
   - 改成：`conf 1,160B`（工作区 `patches-m3d/README.md` 和 `B/patches-m3d/README.md` 同步改）。
2. **App 区间漏改一处**：`reports/README.md:15`（M6 #5 实测段，及 R 与 A/03 的 `11-参考资料/README.md` 对应行）仍写 App `630–666 Mbps`，其余文档已统一为 `614–666`。
   - 改成：`614–666`（改工作区 `x3-owrt/reports/README.md:15`，再同步 B 与 R/A03 的 `README.md`）。
3. **`A/01` 说明引用了不存在的文件**：`A/01` 下 `【说明】这是啥.txt` 的【先看】行写了 `` `verify_boot_files.py`/`README*` ``，但实测 `A/01` 下**既没有 `verify_boot_files.py` 也没有 `README*`**；且把 `rootfsA.sqfs` 称为“解包出的…文件系统”（`.sqfs` 是压缩镜像，解包目录是 `x3_rootfsA/B`）。
   - 改成：该行改为“本目录包含 `mtd*.bin(.gz)`（分区 dump）、`rootfsA.sqfs`/`rootfsB.sqfs`（squashfs 镜像）与解包目录 `x3_rootfsA/`、`x3_rootfsB/`，见 `SHA256SUMS.txt`”（只改 `A/01` 这一处，不影响 R）。

注：`raw/m6_5_verify.txt` 末尾小节标题里的字面量 `$(date '+%F %T')` 属原始记录外观瑕疵，**保持不动**即可，不改原始证据。

## 4. 封口步骤

1. 替换两份 `*_final_recheck.md` 为签署 GO 报告（本文件或我附带的纯签署文本路径发你）。
2. 同批改上面 3 处纯文字（不改代码/工具）。
3. 跑 refreeze、同步公开仓与单根提交、重打 zip，最后生成外部 `.zip.sha256`。
4. 把最终 commit sha 与新 zip 大小/sha 发我；我做快速哈希一致性确认后回执封口。

VERDICT: GO（按 §1 约定在下一轮已计划的“替换 2 份报告 + §3 的 3 处纯文字 → refreeze”中一并完成，随后仅做哈希与结构一致性确认后封口）
