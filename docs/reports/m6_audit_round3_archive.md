# 私有归档 / 维修包 / ZIP 复审报告（Round-3 复验；M6 #4 冻结态）

- 状态：**COMPLETE**
- 结论：**GO-with-fixes（不能给 GO；仍有未闭环项：P0=0、P1=3、P2=4、P3=2、P4=2）**
- 审计员：`audit3-archive`（只读复验；**未修改**任何归档目录、维修包、zip 或工作区文件；未 SSH/adb；解压/测试均在自建 `/tmp/audit3_archive_work_r3/`，结束已 `rm -rf` 清理）
- 复验对象：`<archive>`（A）、`A/02-逆向与移植资料（报告+工具+镜像）`（B）、`A/03-给维修师傅的X3救砖说明`、`<archive-repair>`（R）、两个 zip；X4 未触碰。
- 冻结态核对：主 zip 739,671,007 B sha256 `d3396efd…aa5dd9` ✓；维修 zip 66,671,655 B sha256 `0529dc11…242eae` ✓（与 lead 提供一致）；X4 目录/zip 时间戳仍 2026-12-30 17:35/17:40 ✓。
- 清单计数：A `SHA256SUMS.txt` **4153 行**、`SYMLINKS.txt` **997 行**；R 与 A/03 各 **121 行 / 0 行** ✓。

---

## 0. 执行摘要

**结构与自校验（全部真通过，Round-1/2 的 P0-2、P1-1 数据面、P2-2、P3 等已闭环）**：
- A 磁盘 `sha256sum -c` **4153/4153 OK**；`verify_archive.py` **OK（4153 files / 997 links / 0 errors）**；R 与 A/03 各 **121/121 OK + verify OK**；`R/10` 内层 **7/7 OK**。
- 反向覆盖：A 磁盘 4154 常规文件 = 清单 4153 + `SHA256SUMS.txt` 自身；**0 漏、0 多、0 缺失**；清单含 `verify_archive.py`、`SYMLINKS.txt`、`03/SHA256SUMS.txt`、`03/SYMLINKS.txt`（不含自身）；`SYMLINKS.txt` 997 条 = 磁盘 997 链接，逐条 `readlink` **0 不一致**（901 有效 + 96 断链）；R/A03 122 常规文件 = 121 + 自身。
- 两个 zip `unzip -t` 0 错；主 zip **5449 项 = 298 dir + 4154 file + 997 symlink**；维修 zip **125 项 = 3 dir + 122 file**；顶层全部正确、无 `../`/绝对路径；无 `.DS_Store`/`__MACOSX`/`.zip.new`/`__pycache__`/`*.pyc`；仅原厂 rootfs 自带的 `.ipv6rd_start.sh.swp`×2；zip 内 `.pad` 32 个 = 磁盘 32 个；zip mode（仅 0644/0755）与磁盘 **0 不一致**。
- 系统 `unzip` 全新解压：主归档 997 个 symlink；与磁盘逐条 `relpath→readlink` 对比 **缺 0/多 0/target 不一致 0/被展开 0**；`SYMLINKS.txt` 字典 == 磁盘 == 解压树；`diff -rq` 解压主树 vs A **0 差异**、解压 R vs R **0 差异**、解压 A/03 vs 解压 R **0 差异**；解压后 A/A03/R 三处 verify + `sha256sum -c --quiet` 全过；`R/10` 解压后 7/7。
- 内部清单：`out` 6/6、`out/build` 48/48、`release/M3l/M4/M5/M6` 各 4/4、`out-m5` 6/6+42/42、历史 `out-m2…m4` 全部 0 失败；`maofan` 11 项缺文件仍为预期（README 在）；`x3_verify_release.py` **OK - 0 issues**。
- M6 #4 产物（独立解包 `root.squashfs` + 读 `out/verify.log`）：five **`0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2`**；946 文件；`x3-offloadd` 103,560 B `b935efefe2b8768b…`（v6.5）；`x3-ipv6` 8,423 B `f10dd9165f836ca5…`；`x3-mode` 16,868 B `81b551a00f7279d9…`；conf `c8f141602dce203b…`（7 项）；`/etc/config/dhcp` 2,020 B `10867228…`；`x3-ipv6.init` `db382c3f…`（START=34，rc.d 为 `S34x3-ipv6`、`K10x3-ipv6`）；`x3-offloadd.init` `a55ef025…`（START=96/STOP=10，`S96`/`K10` 在）；`x3-mode.init` `905c26ef…`；`KernelB.bin` 4,544,896 `edf472c3…`/pad `d9b52573…`；`RootfsB.bin` 6,113,830 `02936916…`/pad `a0c22916…`；`root.squashfs` 6,112,946 `4fccb879…`；`Image` 14,778,880 `9f4194fe…`；`m6-kernel.patch` 80,455 `7fb70d50…`。

**但仍不能给 GO**：Round-2 的 **P1-1 只修了 `A/00` 顶部**，主归档/维修包里的“当前状态段”仍有多处 **M6 #3 / M5 / v6.4 / “路由模式不支持”** 残留；此外 `M3_acceptance §28.3/28.4`、`TESTING`、`UPGRADE`、`BACKUP §1` 有旧值/错标；`R/11` 缺少 `R/00` 声称的 `RE_X3`；还有“Round-3 全部 GO / `m6_audit_round3_*.md`”先行写入但文件与 §28.6 尚未落盘（本轮复验本身也尚未全 GO）。

---

## 1. 磁盘 / 软链接 / 反向覆盖（独立重跑）

| 项 | 实测 |
|---|---|
| A `sha256sum -c` | rc=0，**OK=4153 / FAILED=0**（行数 4153）；`--quiet` rc=0 |
| A `verify_archive.py` | `OK - files checked=4153, symlinks checked=997, errors=0`，rc=0 |
| R / A/03 | 各 **OK=121 / FAILED=0**；verify `121 files / 0 links / 0 errors`，rc=0 |
| R/10 内层 | `mtd0/1/2/3/6/7/10` **7/7 OK** |
| A 反向覆盖 | 清单 4153（0 重复）；磁盘 4154 常规 + 997 链接；未列入仅 `SHA256SUMS.txt`；清单内 0 软链接；`verify_archive.py`/`SYMLINKS.txt`/`03/SHA256SUMS.txt`/`03/SYMLINKS.txt` 均在清单 |
| A 软链接 | `SYMLINKS.txt` 997 == 磁盘 997；缺 0/多 0；`os.readlink` 0 不一致；901 有效 + 96 断链 + 1 目录链接 |
| R/A03 反向覆盖 | 清单 121；常规 122；未列入仅自身；0 缺失/0 多余 |
| R = A/03 | `diff -rq` **rc=0（0 差异）**；`SHA256SUMS.txt` 同 sha `85e7dcf6…`；`SYMLINKS.txt` 均 0 B（sha `e3b0c442…`）；`verify_archive.py` 同 `c625d954…`；文件/目录 mode 逐项 0 差异 |

**权限（Round-2 P4-1 已闭环）**：A 全树目录 **755**；文件仅 **644 或 755**（无 0600/0700/0711/0775）；`02/` 内 648 个文件 755（脚本/二进制/raw 日志等，均可读）+ 68 个 644；`03` 121 个 644 + 1 个 755（`SYMLINKS.txt`）；A 根 `00/SHA256SUMS/SYMLINKS/verify_archive.py` 均 644；R 全树目录 755、文件 644（`SYMLINKS.txt` 755，0 B）。**A/R 均 0 个 `__pycache__`/`.pyc`/`.pyo`**。

---

## 2. ZIP 与全新解压（独立重跑）

### 2.1 完整性 / 条目 / 卫生

- `unzip -t` 两 zip 均 rc=0（`No errors detected…`）。
- 主 zip 5449 项：**298 dir + 4154 file + 997 symlink**；顶层全为 `雷神X3-逆向与移植/`。维修 zip 125 项：**3 dir + 122 file**；顶层全为 `给维修师傅-雷神X3救砖/`。
- 无 `../`、无绝对路径、无反斜杠、无 `__MACOSX`、无 `.DS_Store`、无 `.zip.new`、无 `*.pyc`/`__pycache__`（`unzip -Z1 | grep` 均 0 命中）。
- 仅 2 个 `.swp`：`01-…/x3_rootfsA|B/usr/script/.ipv6rd_start.sh.swp`（原厂 rootfs 自带，512 KiB 分区备份的固有内容，非宿主临时文件）。
- `.pad`：zip 32 个 = 磁盘 32 个（`out`、`release/M3l/M4/M5/M6`、`out-m2/m3b/m3c/m3d/m3e/m3f/m3h/m3i/m3l/m4/m5` 各 2）；无缺失/多余（解压树与磁盘 `diff -rq` 0 覆盖）。
- zip 内权限（十进制/八进制均核对）：主 zip `0644:193, 0755:5256`（755 含 298 目录 + 3961 文件 + 997 软链接；644=193 个文件）；维修 zip `0644:121, 0755:4`（3 目录 + `SYMLINKS.txt`）；与磁盘 **mode mismatch 0、missing 0**（zip mode == 磁盘 mode，逐条比较）。

### 2.2 解压后软链接 / 内容 / 自检

- 主解压 `find -type l | wc -l` = **997**；维修解压 = 0。
- 软链接逐条比对（磁盘 A vs 解压主树）：`missing=0, extra=0, mismatch=0, not-symlink=0`；断链 96、有效 901；`SYMLINKS.txt` 解析字典与磁盘、解压树均完全相等。
- `diff -rq --no-dereference`：解压主树 vs A = **rc=0**；解压维修 vs R = **rc=0**；解压 A/03 vs 解压 R = **rc=0**。
- 解压后：主根 verify `4153/997/0` rc=0 + `sha256sum -c --quiet` rc=0；A/03 verify `121/0/0` rc=0 + quiet rc=0；R verify `121/0/0` rc=0 + quiet rc=0；`R/10` 7/7 OK。

### 2.3 解压树中的 00 导航差异（见 P1-2）

- 主 zip 解压：`A/00-…导航.md` sha `65d8b1ab…`（M6 #4）；`A/03/00-…导航.md` sha `9e362d69…`（**旧 M6 #3**）；维修 zip `R/00-…导航.md` 同 `9e362d69…`。
- 即：**A 根导航已更新，A/03 与 R 的导航副本没有同步**；两者都在各自 zip 内。

---

## 3. 一致性与内部清单

### 3.1 B ↔ 工作区

`diff -rq --no-dereference` 逐目录：`out`、`out-m2…out-m5`（11 个快照全部）、`release`、`reports`、`tools`、`patches-m3`、`patches-m3d`、`scripts`、`x3dts` 全部 **rc=0**；`RE_X3.md`、`flash_exec_log.md` 与工作区同 sha；`B/tools/x3_shell_lib.py` 已存在且与工作区同。

**实际差异清单（需精确于 lead 的“只剩 bench 有意差异”）**：
1. `bench/`：B = `benchmark.md` + 6 个 `bench_*.json`；工作区 = 6 个 json + `bench256.bin`(256 MiB) + `bench64.bin`(64 MiB) + `_tc` + `_coaltest.ko`，**工作区 bench 无 `benchmark.md`**（`B/bench/benchmark.md` 与 `WS/reports/benchmark.md` sha 相同 `ddd41100…`）。= 已知有意差异 ✓。
2. **`B/x3-owrt-port.patch`**（498,916 B，mtime 2026-12-30 22:29）：工作区 `x3-owrt/` **无对应文件**（`find ai -name x3-owrt-port.patch` 0 命中）；B 根独有。内容为早期移植全量 diff（63 个文件：mt76/omci/pciedbg/ringwatch/platform 等），**不含** `x3-offloadd`/`x3-ipv6`/`x3-mode`/`x3-wifi24`/`m5-kernel`/`m6-kernel` 任一（grep 各 0 命中；`99_x3_setup` 仅 2 处）。仍被 `B/【说明】:22` 与 `RE_X3:137` 描述为“全部改动”。→ **P3-2**。
3. `【说明】这是啥.txt` / `A/00` / `A/01` / `A/03` 为归档侧文件，无工作区对应，属预期。

### 3.2 内部 SHA / 发布校验

- 逐目录：`out` 6/6；`out/build` 48/48；`release/M3l/M4/M5/M6` 各 4/4；`out-m5` 6/6 + build 42/42；`out-m2` 6+7、`out-m3b` 6+11、`out-m3c` 6+11、`out-m3d` 6+11、`out-m3e` 6+14、`out-m3f` 6、`out-m3h` 6、`out-m3i` 36+19、`out-m3l` 6+33、`out-m4` 6+39 —— **全部 rc=0/FAILED=0**；`patches-m3d/maofan` 11 项缺文件（README 已说明，预期）。
- 归档内 `python3 tools/x3_verify_release.py` → **OK - 0 issues**；`out/verify.log` `RESULT: PASS`，five `0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2`；`KernelB.pad` `d9b52573…`、`RootfsB.pad` `a0c22916…`、`KernelB.bin` `edf472c3…`、`RootfsB.bin` `02936916…` 全部与文档一致。
- M6 #4 rootfs 解包核对：946 文件；`x3-offloadd` 103,560 `b935efef…`（源码 `#define DAEMON_VERSION "6.5"`，`--version` 在锁前；`raw/m6_4_verify.txt` 输出 `x3-offloadd 6.5`）；`x3-ipv6` 8,423 `f10dd916…`；`x3-mode` 16,868 `81b551a0…`；`conf` 1,279 B `c8f14160…` 7 项（`min_tcp=1 min_udp=1 single=1 collapse_mbps=120 collapse_secs=3 cooldown_secs=60 diag=0`）；`dhcp` 2,020 `10867228…`（含 `piodir/hostsdir`）；`firewall` `82ee08ad…`；`x3-ipv6.init` 672 `db382c3f…` START=34；rc.d：`S34x3-ipv6`、`K10x3-ipv6`、`S96x3-offloadd`、`K10x3-offloadd`、`S34x3-bridge-ra`、`S10x3-wifi24` 等均在；`/etc/config/{wireless,rpcd}` 0600、其余 config 0644，运行文件 0755/0644，与 `out/说明` 一致。
- `raw/m6_4_verify.txt` 核对：`POSTCHECK PASS (41/41)`（:547；此前 :338 的 39/41 是首次未等 2.4G 的前一阶段）、`mode=on rules=0 topo=ap`（:20）、`-P1 923/921`（:69-70）、`-P4 948/940`（:75-76）、UDP 停流 `GONE`（:143）、`prefer4` 跨重启 `mode=prefer4 rules=4`（:216-229）、`S34x3-ipv6`（:242）、`2.4G radio0 enabled after 90s delay`（:34）、`start v6.5 … min_tcp=1 min_udp=1 single_guard=1 … cooldown=60 diag=0 ipv6=1`（:32）。**注意**：`raw/m6_4_verify.txt` 未记录 `ubus call rc list` 与 wireless sha 的实测行（R/09:18,28 的这两条只能由 rootfs init/链接与 `flash_exec_log:242` 佐证；非错误，但建议补进 raw 以便核对；见 P4-1）。

### 3.3 R/11 与 B/reports

- `B/reports`：99 个 `.md` + 3 个 `.py`（`audit_1_verify.py`、`foe_bucket.py`、`x3_image_parse.py`）+ 1 个 `.csv`（`stock_foe_entries.csv`）+ `raw/`（83 项，含 `raw/m6_4_verify.txt`）+ `m5_aux/` + 5 份 `m6_audit_round2_*.md`；与工作区 `reports/` `diff -rq` **rc=0**。
- `R/11-参考资料`：**99 个 `.md`**（= 工作区 99 份 reports md 全量，逐文件 sha 一致），0 个 `.py/.csv`/子目录，目录 755/文件 644；含 5 份 `m6_audit_round2_*` 与 `M3_acceptance.md`；**不含 `RE_X3.md`**（与 Round-2 时 95=94+RE_X3 不同；本次改为 99=99 reports-only）→ 与 `R/00:34` 冲突（P3-1）。
- **`m6_audit_round3_*.md` 在 `B/reports` 与 `R/11` 中均不存在**；`M3_acceptance §28.6` 仍为“进行中 → 完成后更新”占位。但 A/00、B/【说明】、reports/README、out 文档、CHANGELOG、§28.5 已写“Round-3 全部 GO、0 未闭环”/列出 5 份 round3 文件（P2-4；且本轮确有未闭环项）。

---

## 4. Round-2 整改逐项闭环核对

| Round-2 项 | 状态 | 实测 |
|---|---|---|
| **P1-1** A/00 + R/A03 nav + B/【说明】残留旧“当前”/旧能力 | **未闭环** | ① `A/00` 顶部（:1,:3,:7,:10）已是 M6 #4，但 :17 与 :19 **重复 M5 标题两遍**；:83 `一句话：X3 现在跑 OpenWrt M6 终版 #3`；:86 仍“默认门控 TCP≥2 流…**路由模式不支持**”；:87 postcheck 仍带 M6 #3 five `0x4573d0,…`（M6 #4 实际 `0x455880,…`，照抄会 40/41）；:104 `out/ = M6 终版 #3（当前；five 0x4573d0…）`；:105 “postcheck 33 项”旧描述。② `R/00-…导航.md` = `A/03/00-…导航.md` 仍是 **旧 M6 #3 文件** `9e362d69…`（39,915 B，mtime 13:30），内含 :1 `M6 终版 #3`、:3 `M6 #3 当前运行`、:7 v6.4 `15df2f81`、:9 five `0x4573d0`、:77 `现在跑 M5 终版`、:79 `## 现在怎么用`、:81 postcheck M5 five `0x456890,…`、:86/:80 `路由模式不支持`、:98 `out/ = M5（当前）`；与 A/00 新文件 `65d8b1ab…` 不一致。③ `B/【说明】:18` 仍“路由模式不支持；3T/L2/DSLITE 走 CPU”；`:22` `【这是啥】… out/、release/M6 为当前 M6 #3 终版`（且 audit 列表仍 `audit_1..5`，未提 M6 两个 round）。→ **拆为 P1-1/P1-2/P1-3**。 |
| **P1-2** R/08 mtd11 偏移 | **CLOSED** | `R/08:9-13` 已按 DTB/`/proc/mtd` 精确改写：rootfs_data=OpenWrt mtd11 `@0x3000000` 21 MiB（与 RootfsB 尾部重叠）；config `0x4500000..0x7000000` 43 MiB = 原厂 mtd11 / OpenWrt mtd12；flagA mtd1 `0x200000`、flagB mtd2 `0x280000`；其余 mtd0/3/6/7/10 算术全部正确（与 DTB `/spi@1fa10000/flash@0/partitions` 解析一致）。 |
| **P1-3** R/02 原厂 IP `.13` | **CLOSED** | `R/02:4-6,11-12` 已分系统：OpenWrt `192.168.1.13`；原厂默认 `192.168.1.14`（`.13` 也可能）；方法 A 成功判据改“打开 `http://192.168.1.14/`（不通试 `.13`）并 `admin/hg2x0334450` 登录”；与 00/04/05/08/09 一致；`R/02:8` 标 M6 #4 + five。 |
| **P2-1** mtd11/12 编号视图 | **PARTIAL** | R/00:17、R/02:15、R/06:12、R/07:3、R/08:9-13、R/10:2、BACKUP §0 均已双编号/物理偏移精确；**但 `BACKUP.md:32` 在“原厂 A 槽/尚未刷机时”小节仍写 `mtd12（config）`**（原厂视图 config=mtd11；mtd12=userdata 8.1 MiB），`:33` 写“全量原厂备份 `mtd0..mtd12`”与 A/01 实际（`mtd0..mtd11` 子集）不符 → **P2-3**。 |
| **P2-2** tools 缺 `x3_shell_lib.py` / 绝对路径 | **CLOSED** | `B/tools/` 现含 `x3_shell_lib.py`（3,516 B，环境变量可覆盖口令/自动探测 IP）；`tools/x3_flash.py` 无 `<vol1>`/`x4-re` 硬编码（仅 `sys.path.insert(0, HERE)`，`RootShell(host=HOST)`）；`x3_bench.py` 同目录 import；`R/05:21` 增补配套说明；在**解压后的归档副本**实测 `python3 tools/x3_flash.py --help` rc=0、`x3_regression.sh -h` rc=0、`import x3_shell_lib` 成功。 |
| **P2-3** `reports/README` 悬空 §28.5 / round2 | **CLOSED** | `M3_acceptance.md` 现含 `## 28.5`（:784）与 `## 28.6`（:804 占位）；5 份 `m6_audit_round2_{kernel,daemon,scripts,repo,archive}.md` 均在 `B/reports` 与 `R/11`；`reports/README:10-15,27,42-43` 已更新（§28.1–28.4=M6 #1–#3；§28.5/§28.6=M6 #4）。新的 §28.6/round3 占位见 P2-4。 |
| **P3-1** R/09 4 处小错 | **CLOSED** | :2 改“下面的【M6 #4…】段”；:12 改“按本自检清单（本文件 09）逐项核对…反馈机主”；:50 M3j 改“勿按此核对 M6/M5/M4”；路由模式仅 :25 一段（3 项），无空重复标题；历史分段 :30“以下均为历史版本参考段（切勿用来核对当前 M6）”；M6 #4 段 :15-23 数值已核对全部正确。 |
| **P3-2** M6 时间/构建号 | **CLOSED** | `out/README-M3.txt:1`/`out/说明.txt:1` = “M6（2027-01-02 15:1x 终版（构建 #4）；#1–#3 为自测迭代历史）”；`:6` M6 #4 产物；`release/README:7` M6 = 15:1x；`release/M6/README:3` = 构建 #4 15:1x；`out/build/README` = M6 终版 #4；与 A/00、R/08、R/09 一致。 |
| **P4-1** B 权限 0700/0600 | **CLOSED** | A 全树目录 755、文件 644/755（无 0600/0700/0711/0775）；B/reports、B/out、B/release、B/tools、raw 等全部可读；zip 只存 0644/0755；R/A03 干净。附注：02/ 下 648 个非脚本文件为 755（raw 日志、二进制等），整洁度建议见 P4-2。 |
| **P4-2** `raw/hitcond/__pycache__` | **CLOSED** | A/R 全树 `__pycache__`/`*.pyc`/`*.pyo` 0 个；两个 zip 内 0 个；`reports/raw/hitcond/` 只余 `.py` 源文件。 |
| **P4-3** RE_X3 标题 / §21 / R/00 时间 / B/【说明】:22 / :19 | **PARTIAL** | `RE_X3:1` 已无“进行中”；`M3_acceptance:266` 改“历史版本（已被 M6 #4 取代）”；`R/00:9` 已无“03:4x”；`B/【说明】:25` 性能核查已标历史日期并更正路由结论；**但 `B/【说明】:22` 仍“当前 M6 #3 终版”且 reports 列表无 M6 审核**（→ P1-3/P4-1）。 |

---

## 5. 仍成立 / 新发现问题（按 P0–P4）

> 格式：`[级别] 标题 | 位置 | 问题 | 证据 | 修复建议`。Total: **P0=0，P1=3，P2=4，P3=2，P4=2**。

### P0（0 项）
无。归档/zip/维修包**结构、软链接、哈希、解压自检、M6 #4 产物**全部独立复验通过；Round-1 的 P0-2 保持闭环。

### P1（3 项）

**[P1-1] `A/00` 顶部虽为 M6 #4，但“现在/当前/关键产物”段仍为 M6 #3（含错误 postcheck five 与“路由模式不支持”），且 M5 历史块重复两遍 | 位置：`A/00-先看这里（X3大白话导航）.md:17,19,83,86,87,104,105` | 问题：:83 “一句话：X3 现在跑 **OpenWrt M6 终版 #3**（five `0x4573d0…`）”；:85 `## 现在怎么用（当前 M6）` 下 :86 仍“默认门控 TCP≥2 流…**路由模式不支持**…未达门控的流走 CPU”；:87 postcheck 仍 `--tclinux 0x4573d0,0x6d5c,0x4502ff,0xcc,0x5d3a0a` 并称“当前 M6 必须显式带上面这个 five”（M6 #4 实际 `0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2`；`x3_flash.py:430-431` 会判 `FAIL cmdline tclinux_info B`，照抄得 40/41）；:104 `out/ = M6 终版 #3（当前；five 0x4573d0…，KernelB 4,551,888，RootfsB 6,110,590）` 与 :3/:10 的 M6 #4 冲突；:105 “tools `x3_flash.py` postcheck 33 项”。另 :17 与 :19 为**完全相同**的 M5 历史标题（重复段）。 | 证据：本报告 §0/§3.2 M6 #4 实测 five/产物；`raw/m6_4_verify.txt:547` `POSTCHECK PASS (41/41)`；`x3_flash.py:430-431` `exp_tcl in out`；`A/00:3,10` 与 `:83,87,104` 并列矛盾；`grep -n 'M5 终版' A/00` 命中 :17/:19 同一行文本。 | 修复建议：:83 改 M6 #4（five `0x455880…`、15:1x）；:86 删“默认门控 TCP≥2 流/路由模式不支持/未达门控”，改“默认 `min_tcp=1` 单流即卸；路由模式 NAT 硬件 offload 已实测（§27），不需守护”；:87 five 改 `0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2`；:104 改 `out/` = M6 #4 产物（KernelB 4,544,896 `edf472c3…`、RootfsB 6,113,830 `02936916…`）；:105 按 M6 #4 更新/标历史；删除 :17 或 :19 之一；:43 的旧“900 使用…路由模式不支持”段加“历史（M3i/M3j 期）”或删除。

**[P1-2] `R` 与 `A/03` 的 `00-先看这里（X3大白话导航）.md` 仍是旧 M6 #3 版本（含旧 M5 残留块），未随 `A/00` 更新；维修包内文档自相矛盾且有错误 postcheck | 位置：`R/00-先看这里（X3大白话导航）.md`（=`A/03-给维修师傅的X3救砖说明/00-…md`，sha `9e362d69…`，39,915 B，mtime 13:30）:1,3,7,9,13,17,37,77,79,80,81,98 | 问题：该文件是 Round-2 的旧 `A/00`（M6 #3），未更新为当前 `A/00`（`65d8b1ab…`，43,268 B，16:22）。顶部写 `当前版本 = M6 终版 #3`、five `0x4573d0…`、守护 v6.4 `15df2f81`；:77 “X3 现在跑 M5 终版”；:79 `## 现在怎么用`；:81 postcheck 用 M5 five `0x456890,…`；:80 写“路由模式不支持”；:98 `out/ = M5（当前）`。而 `R/00-先看这里（给维修师傅）.txt`（M6 #4，15:1x、five `0x455880…`）与 `A/00` 都是 M6 #4 → 同一维修包/同一归档内“当前版本”互相矛盾；师傅打开导航会看到 M6 #3/M5。两个 zip 均包含该旧文件（主 zip 的 A/03 与维修 zip 的 R）。 | 证据：`sha256sum` A/00 `65d8b1ab…` vs R/A03 nav `9e362d69…`；`diff` 非 0；解压树同上（§2.3）；`R/00` 文本 :10 M6 #4；R nav :1 M6 #3；`A/00:9` 声称“R→A/03 逐字节同步”只覆盖 R 与 A/03（二者确实相同），未覆盖 A/00 → R nav 未更新。 | 修复建议：用新 `A/00`（修完 P1-1 后）同步覆盖 `R/00-先看这里（X3大白话导航）.md` 与 `A/03/…`，重算 `R/SHA256SUMS.txt`（与 A/03 同）、重算根 `A/SHA256SUMS.txt`、重打两个 zip；或（若维修包有意不放大导航）删掉 R 内该导航文件、同步删 A/03 的同名文件并更新 R 清单/R/00 文件清单。

**[P1-3] `B/【说明】这是啥.txt` 当前说明段仍含旧结论/旧版本：:18 “路由模式不支持”、:22 “当前 M6 #3 终版” | 位置：`B/【说明】这是啥.txt:18,22` | 问题：:18（“900 使用（M3j 起…）”段，未标历史）写“AP 桥接由 x3-offloadd 自动 offload（IPv4/IPv6 TCP/UDP）；**路由模式不支持**；3T/L2/DSLITE 走 CPU”，与同文件 :1/:4/:15 及 `M3_acceptance §27` 矛盾；:22 `【这是啥】… out/、release/M6 为当前 M6 #3 终版`，应为 M6 #4；且 :22 的 audit 列表仅 `audit_1..5`，未提 `m6_audit_round1/2/3`。 | 证据：grep `路由模式不支持` 命中 ;; `B/【说明】:1` “M6 #4”；:4 “flow block owner per-block…”；`A/00:3`/`release/M6/README` M6 #4；M6 #4 实测路由 NAT 923/940（`raw/m6_4_verify.txt:69-76`）。 | 修复建议：:18 删除“路由模式不支持”，改“路由模式由 fw4 nft flowtable 自动卸载（§27；M6 #4 实测 923/940）”并给整段标“历史手工 tc 用法（M3j 期）”；:22 改“**当前 M6 #4 终版**”并补“reports 含 M6 round1/2/3 审核”；同时按 P2-4 更新 round3 表述。

### P2（4 项）

**[P2-1] `M3_acceptance.md` §28.3/§28.4 标题仍为 “M6 #3 历史”，但内容已被替换为 M6 #4 数值；`dhcp` 又保留 M6 #3 的 `b2ff528a…`；§28 与 flash_log §20 标题仍标“当前运行” | 位置：`B/reports/M3_acceptance.md:736,763-767,770-771,779-780,800`；`B/flash_exec_log.md:212,229`（R/11 同步） | 问题：:736 `## 28. M6…（当前运行）` 实为 M6 #1–#3 历史（§28.5 才是当前）；:763 `M6 #3 参数（历史构建，现行为 M6 #4，见 §28.5）` 下 :764-767 实为 **M6 #4** 值（five `0x455880…`、`KernelB 4,544,896 edf472c3`、`root.squashfs 6,112,946 4fccb879`、`Image 9f4194fe`、`m6-kernel 80,455 7fb70d50`、`x3-offloadd 103,560 b935efef`、`x3-ipv6 8,423 f10dd916`、`x3-mode 16,868 81b551a0`），仅 `dhcp b2ff528a…` 为 M6 #3（M6 #4 实际 `10867228…`，见 rootfs/`raw/m6_4_verify.txt:8`、`flash_exec_log:231`、`B/【说明】:5`）；:770 `### 28.4 M6 #3 上机实测（…历史构建；已被 M6 #4 取代）` 下 :771 `守护 sha b935efef… conf c8f14160…`、:780 `x3-ipv6 f10dd916…` 均 M6 #4 值；:779 “M6 #1 守护 v6.4 同二进制验证”。而 `A/00:13`、`reports/README:27` 明确指向 `§28.1–28.4` 作 M6 #1–#3 历史 → 读者取到被覆盖的 M6 #4 值/混血 dhcp。另 `flash_exec_log:212` `## 20. M6…—— 当前运行（终版 #3）` 仍标当前（:229 才是 M6 #4 当前）。 | 证据：`raw/m6_4_verify.txt:8` `/etc/config/dhcp 10867228…`；`m6_audit_round2_repo.md:72` 记 M6 #3 dhcp `b2ff528a…`；`A/00:15` M6 #3 five `0x4573d0`/KernelB 4,551,888/RootfsB 6,110,590；`M3_acceptance:763-780` 原文；`M3_acceptance:736` 与 :784 “当前运行”并存。 | 修复建议：在 §28.3/§28.4 恢复 M6 #3 真值（five `0x4573d0,0x6d5c,0x4502ff,0xcc,0x5d3a0a`；KernelB 4,551,888 `0b7153cd`/pad `37006e46`；RootfsB 6,110,590 `a6b4f048`/pad `628aeab7`；root 6,109,706 `abaa68b6`；Image 14,778,880 `1155c988`；m6-kernel 66,894 `0aad7803`；x3-offloadd 99,312 `15df2f81`；conf `2bd1ac2c`；x3-ipv6 7,362 `6e549f68`；x3-mode 12,967 `32853d46`；dhcp 1,954 `b2ff528a`），或把 §28.3/§28.4 标题/正文改标 M6 #4 并调整 `A/00:13`、`reports/README:27` 的“历史”引用；`M3_acceptance:736` 改“历史（M6 #1–#3，现行为 #4）”；`flash_exec_log:212` 改“历史（已被 M6 #4 取代）”。

**[P2-2] `TESTING.md` 与 `UPGRADE.md` 的当前态仍写守护 v6.4 / `start v6.4` / `x3-ipv6 +S95`，未更新到 M6 #4（v6.5 / S34） | 位置：`B/reports/TESTING.md:3,15,22,42,43`；`B/reports/UPGRADE.md:13`（R/11 同步） | 问题：TESTING:3 “当前固件 = M6（five 0x455880…；`x3-offloadd` **v6.4** `b935efef…`）”——`b935efef` 实为 v6.5；:15 “守护 v6.4…”；:22 期望 `start v6.4`；:42/:43 “v6.4 实测/宽限”；且 M6 变更要点只覆盖 M6 #1–#3（v6.4），无 v6.5 handle 0x100、`--version`、fd 重定向、守卫重武装、`collapse_mbps` 10..179、`S34x3-ipv6`、prefer4 持久等 M6 #4 项。UPGRADE:13 “`x3-offloadd` 当前 **v6.4**…、`x3-ipv6`（+S95）”——M6 #4 为 v6.5、`S34x3-ipv6`。 | 证据：`raw/m6_4_verify.txt:32` `start v6.5…`、:242 `S34x3-ipv6`；rootfs 中 `DAEMON_VERSION "6.5"`、`x3-ipv6.init START=34`；`x3-offloadd` sha `b935efef…`；`reports/README:29-30` 已写 M6 #4。 | 修复建议：TESTING 当前态改 `x3-offloadd` **v6.5**、`start v6.5`、v6.4→v6.5，并补 M6 #4 手动项（handle 0x100、`--version` 6.5、prefer4 跨重启、`S34x3-ipv6`、`fw4 reload`/`clsact` 隔离、VLAN 拒绝、`collapse_mbps<180`）；UPGRADE 改 v6.5、`S34x3-ipv6`（+S34 先于 odhcpd S35），补 M6 #4 rootfs/内核变更摘要。

**[P2-3] `BACKUP.md` §1 仍在“原厂 A 槽/尚未刷机”语境使用 OpenWrt 编号（`mtd12` config），且“全量备份 mtd0..mtd12”与 `A/01` 实际文件不符 | 位置：`B/reports/BACKUP.md:32,33`；`A/01-原厂分区备份（X3-NAND+rootfs解包）/【说明】这是啥.txt:4` | 问题：§0（:8-10）已正确说明“原厂 mtd11=config、OpenWrt mtd12=config”；但 §1（标题“原厂 A 槽/尚未刷机时”）:32 写“`mtd0`（boot）与 **`mtd12`（config）**：仅归档…”——原厂视图 config 为 mtd11，mtd12 是 userdata 8.1 MiB；:33 写“本机全量原厂备份已放在私有归档 01-…（**`mtd0..mtd12`** …）”，而 `A/01` 实际仅 `mtd0,1,2,3,4,6,7,10,11`（+对应 gz；`mtd5/8/9` 为 mtd6/mtd10 子区间未单列；`mtd12..14` 是 mtd11 上 UBI 卷，`A/01/【说明】:2` 明说未单独 dump）。另 `A/01/【说明】:4` 写“`boot/*` 为原厂内核/rootfs 解包与 uboot 等中间文件”，但 `A/01` 下**无 `boot/` 目录**（只有 `x3_rootfsA/B`、`rootfsA/B.sqfs` 等）。 | 证据：`raw/mtd.txt` 原厂 `mtd11: 02b00000 "config"`、`mtd12: 0081d000 "userdata"`；`A/01` `ls` 无 mtd5/8/9/12/13/14、无 `boot/`；`A/01/【说明】:1-2` 自述 mtd0..mtd11、mtd12..14 未 dump。 | 修复建议：`BACKUP:32` 改“`mtd0`（boot）与 config（**原厂 mtd11 / OpenWrt mtd12**，物理 `0x4500000`）”；:33 改“`mtd0..mtd11` 子集（`mtd0/1/2/3/4/6/7/10/11`；`mtd5/8/9` 含于 6/10；`mtd12..14` UBI 未单独 dump）”；`A/01:4` 改“`x3_rootfsA/B` 为 rootfs 解包、`rootfsA/B.sqfs`、`mtd*.bin(.gz)` 为分区 dump”或补建/删除 `boot/` 说明。

**[P2-4] Round-3 “全部 GO、0 未闭环”与 5 份 `m6_audit_round3_*.md` 已被多份当前文档写成既成事实，但报告未落盘、§28.6 仍为占位；且本轮复验实际存在未闭环项 | 位置：`A/00:4,12,107`；`B/【说明】:3,8`；`B/reports/README.md:8,12,15,43`；`B/reports/M3_acceptance.md:800,804-808`；`B/out/README-M3.txt:2,9`；`B/out/说明.txt:2,9`；`B/reports/CHANGELOG.md:28`；`R/11/README.md` 同 reports/README | 问题：`B/reports/` 与 `R/11` 中**无 `m6_audit_round3_*.md`**（仅有 round1×5 + round2×5）；`M3_acceptance §28.6` 明写“进行中 → 完成后更新”；但 A/00 写“Round-3 原复审员逐项复验全部 GO、0 未闭环”并引用 `m6_audit_round3_*.md（全部 GO、0 未闭环）`；B/【说明】、reports/README、out 文档、CHANGELOG 同；§28.5:800 同。当前 5 位复验尚在进行且本报告发现未闭环项，故这些断言当前不成立；解压后的 zip 同样带这些文本。 | 证据：`ls B/reports | grep m6_audit_round3` 0；`ls R/11 | grep round3` 0；`M3_acceptance:804-808` 原文“进行中”；`A/00:4`/`B/【说明】:3`/`reports/README:12,15`/`out/README-M3:9`/`CHANGELOG:28` 原文“全部 GO、0 未闭环”；本报告 §5 仍列 P1/P2。 | 修复建议：Round-3 全部复验完成后，再：① 将 5 份 `m6_audit_round3_*.md` 写入 `B/reports/` 并同步 `R/11`；② 用实际结论填 `M3_acceptance §28.6`（含最终冻结记录、三处 verify/解压统计）；③ 按实际结果改写上述“全部 GO、0 未闭环”句子（若仍有 P1/P2 未修，先修完再写 GO）；④ 重算 `A`/`R`/`A/03` 清单与 `SYMLINKS` 状态、重打两个 zip 并做全新解压复验。

### P3（2 项）

**[P3-1] `R/11-参考资料` 不含 `RE_X3.md`，但 `R/00:34` 文件清单声称含 `RE_X3`；`R/11/README.md:33` 的 `../RE_X3.md` 在维修包内也无对应文件 | 位置：`R/00-先看这里（给维修师傅）.txt:34`；`R/11-参考资料/README.md:33`；`R/11-参考资料/`（99 个 md = 99 reports，无 RE_X3） | 问题：R/11 本次改为“reports md 全量 99 份”（与工作区 99 份一致），但 `R/00:34` 仍写“含 M3_acceptance/CHANGELOG/BACKUP/TESTING/**RE_X3**/审核报告”；维修包内无 `RE_X3.md`，师傅按清单找不到。归档 `B` 有 `RE_X3.md`（根）且与工作区相同。 | 证据：`ls R/11-参考资料/RE_X3.md` 不存在；`R/11` 99 个文件全部为 `reports/*.md` 同名（逐 sha 一致）；`B/RE_X3.md` 存在（66,145 B）；R/00:34 原文。 | 修复建议：二选一——把 `RE_X3.md` 加入 `R/11`（则 100 md；同步 `A/03`；重算 `R`/`A/03`/`A` 清单并重打两 zip）；或改 `R/00:34` 去掉 `RE_X3` 并注明“RE_X3 在完整归档根目录”，同时 `R/11/README.md:33` 标“`../RE_X3.md` 仅完整归档/工作区有”。

**[P3-2] `B/x3-owrt-port.patch` 是 M3b 前早期移植快照（不含 M5/M6 内容、工作区无对应），但 `B/【说明】:22` 与 `RE_X3:137` 仍称“全部改动” | 位置：`B/x3-owrt-port.patch`（498,916 B，mtime 2026-12-30 22:29）；`B/【说明】:22`；`B/RE_X3.md:137` | 问题：该 patch 63 个 `diff --git` 文件（mt76/omci/pciedbg/ringwatch/platform 等），grep `x3-offloadd`/`x3-ipv6`/`x3-mode`/`x3-wifi24`/`m5-kernel`/`m6-kernel` 均 **0 命中**；无工作区 `x3-owrt/` 对应文件；`B/【说明】:22` 仍描述“相对 OpenWrt 固定提交 9b95be91 的全部改动”；`RE_X3:137` 写“全部改动已导出 x3-owrt-port.patch”。对 M6 #4 这不成立，易被当成当前完整移植补丁。 | 证据：`grep -c` 各标记 0；`diff`/`find` 无工作区对应；`RE_X3:137` 位于 §12 附近（M3c 期），但 `B/【说明】:22` 无历史限定；`UPGRADE:6` 明确当前内核补丁为 `m6-kernel.patch`。 | 修复建议：把 `B/x3-owrt-port.patch` 标为“早期（M3b 前）全量移植快照，仅历史参考；当前内核/rootfs 改动分别见 `patches-m3d/` 与 `patches/rootfs/`”，在 `B/【说明】:22` 与 `RE_X3:137` 改成“早期全部改动”；或移入历史目录/移除引用。若保留，补一行说明其不覆盖 M6。

### P4（2 项）

**[P4-1] 零散陈旧小标注 | 位置：`R/03-怎么接串口…txt:11`（`Linux version 6.18.54`，当前 6.18.64）；`B/reports/CHANGELOG.md:5`（“此前 M6 #1–#3 为历史、M5 终版 03:4x、M4 终版 01-02 01:5x，快照见…”与后半句“此前 M5 终版 03:4x、M4 终版 01-02 01:5x，均已保留…”重复）；`R/05:22`（“当前 B 槽为 OpenWrt M6”，可写 M6 #4）；`A/00:43`（旧“900 使用…路由模式不支持”段无历史标签）；`A/00:105`（postcheck 33 项）；`M3_acceptance.md:808`（“A: 4152+1 文件”，实测 4153 清单项 / 4154 常规文件含自身）；`B/【说明】:22`（`out-m3d-20261231/（M3d 快照）` 只举一项）；`raw/m6_4_verify.txt` 未记录 `ubus call rc list`/wireless sha（R/09:18,28 只能由 rootfs/`flash_exec_log:242` 佐证） | 问题：均为文字/证据细节，不影响结构/校验；但 6.18.54 是旧内核版本示例、CHANGELOG 重复句、§28.6 计数与实测不符会被细审挑出。 | 证据：`R/03:11` 原文；`CHANGELOG:5` 原文；`M3_acceptance:808`；`A/00:43,105`；`grep rc list raw/m6_4_verify.txt` 0；`flash_exec_log:242` 有 wireless 未改。 | 修复建议：`R/03:11` 改 `Linux version 6.18.64`（或“6.18.6x”）；删 CHANGELOG 重复半句；R/05:22 补“#4”；A/00:43 标历史；A/00:105 改 41 项；§28.6 改“4153 清单项（含自身 4154 常规文件）/997 软链接”；`raw/m6_4_verify.txt` 若方便补 rc list 与 wireless sha 采样行。

**[P4-2] 权限已可读，仅整洁度：02/ 下 648 个文件为 0755（含 raw 日志、二进制、pad、markdown 等），非脚本也带执行位；`A/00` 根 `SYMLINKS.txt` 0644 vs R/A03 `SYMLINKS.txt` 0755（0 字节） | 位置：`A/02-…`（find -perm 755 计数 648）、`A/SYMLINKS.txt`（644）、`R/SYMLINKS.txt`/`A/03/SYMLINKS.txt`（755） | 问题：无 0600/0700；所有文件可读（P4-1 已闭环）；只是 755 对非脚本文件多余、两处 0 字节 SYMLINKS 模式不一致；无功能影响。 | 证据：A mode inventory：02 文件 `755:648, 644:68`；03 `644:121,755:1`（SYMLINKS）；根 `SYMLINKS 644`；R/A03 mode diff 0；R `SYMLINKS 755`。 | 修复建议：可保留；若整理，将 02 下非脚本（md/txt/json/log/patch/pad/bin）改 644、脚本保留 755；统一 `SYMLINKS.txt` 为 0644（root 与 R/A03 一致）。因改的是元数据，改后仍需重算清单/重打 zip 才在 zip 内生效。

---

## 6. 复验统计与清理

- A 全量 `sha256sum -c` 4153 项；解压主树 `diff -rq` 0；997 软链接逐条 readlink 0 不一致；三处 verify 全 OK；两个 zip `unzip -t` 0 错。
- 内部清单 30 个（除根与 03 外）全部 0 失败（maofan 11 项为预期缺文件）。
- 临时目录：`/tmp/audit3_archive_work_r3`（main 1.3 GB + repair 74 MB + m6root 解包 + 日志）已 `rm -rf` 清理并确认不存在；未修改任何被审文件；仅保留本报告 `/tmp/m6audit_r3/archive.md`。
- 未连接设备（按只读要求）；M6 #4 真机实测数字以 `raw/m6_4_verify.txt`、`flash_exec_log`、`M3_acceptance §28.5` 为准并做交叉核对（未重跑设备测试）。

---

VERDICT: GO-with-fixes（**不能给 GO**：0 未闭环不成立；P0=0、P1=3、P2=4、P3=2、P4=2；结构/软链接/哈希/M6 #4 产物本身全部通过）

ROUND2_CLOSURE: P1-1 **未闭环**（A/00 :17/:19/:83/:86/:87/:104/:105 仍 M6 #3/M5；R 与 A/03 的 `00-…导航.md` 仍是旧 M6 #3 `9e362d69…`；B/【说明】:18/:22 仍旧）；P1-2 **CLOSED**（R/08 已修正 0x3000000/0x4500000/双编号）；P1-3 **CLOSED**（R/02 已分系统 IP，方法 A 判据 .14）；P2-1 **PARTIAL**（R/00/02/05-10 与 BACKUP §0 已双编号；BACKUP:32-33 仍 mtd12 config/“mtd0..mtd12”）；P2-2 **CLOSED**（x3_shell_lib 入 tools、无 <vol1>、解压副本实测可用）；P2-3 **CLOSED**（§28.5 与 5 份 round2 报告已在 B/reports 与 R/11）；P3-1 **CLOSED**（R/09 4 处已改）；P3-2 **CLOSED**（M6 #4 15:1x/构建 #4 统一）；P4-1 **CLOSED**（A/R 权限 755/644，无 600/700）；P4-2 **CLOSED**（0 pycache/pyc，zip 内亦无）；P4-3 **PARTIAL**（RE_X3 标题/§21/R/00:9/perf 日期已改；B/【说明】:22 仍 M6 #3）。

OPEN_NEW: P0=0 P1=3 P2=4 P3=2 P4=2（详见 §5：P1 为 A/00 当前段仍 M6 #3 + 重复 M5 块；R/A03 导航副本旧 M6 #3；B/【说明】:18/:22；P2 为 M3_acceptance §28.3/28.4 错标+dhcp 混值、TESTING/UPGRADE 仍 v6.4/S95、BACKUP §1 编号、Round-3 结论先行/round3 报告与 §28.6 未落盘；P3 为 R/11 缺 RE_X3 与 R/00:34 矛盾、x3-owrt-port.patch 早期快照被称“全部改动”；P4 为零散旧标注与 755 整洁度）。
