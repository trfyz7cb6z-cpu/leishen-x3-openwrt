# 私有归档 / 维修包 / ZIP 复审报告（M6 终版 #3，Round-2）

- 状态：**COMPLETE**
- 结论：**GO-with-fixes**（归档/zip/维修包结构与自校验全部为真通过；但仍有 3 项 P1 文档/偏移错误 + 3 项 P2，建议修完重算清单并重打两个 zip 后交付；无 P0）
- 审计员：`audit3-archive`（独立只读复审；**未修改**任何被审归档目录、维修包、zip 或工作区文件；未 SSH/adb 连接设备；所有解压/测试均在自建 `/tmp/audit3_archive_work/`，结束已 `rm -rf` 清理）
- 审计时间：2027-01-02 13:34–13:5x（Asia/Shanghai）
- 被审对象：
  - `A` = `<archive>`
  - `B` = `A/02-逆向与移植资料（报告+工具+镜像）`
  - `R` = `<archive-repair>`
  - `Z1` = `<archive>.zip`（739,303,984 B）
  - `Z2` = `<archive-repair>.zip`（66,514,156 B）
  - 工作区：`<workspace>/x3-owrt/`、`.../ai/patches-m3d/`
  - 未触碰 X4 的目录/zip。

---

## 0. 执行摘要（关键计数）

| 项 | 结果 |
|---|---|
| `A` 磁盘 `sha256sum -c` | rc=0，**OK=4143 / FAILED=0**；`--quiet` rc=0 |
| `A` 磁盘 `python3 verify_archive.py` | **OK**，files=4143 / symlinks=997 / errors=0，rc=0 |
| `R` 磁盘 / `A/03` 磁盘 | 各 **OK=117 / FAILED=0**；verify rc=0（117 files, 0 links, 0 errors） |
| 反向覆盖（A） | 磁盘常规文件 4144 = 清单 4143 + `SHA256SUMS.txt` 自身；**0 未列入、0 缺失**；清单内 0 个软链接 |
| `SYMLINKS.txt`（A） | 997 行 = 磁盘 997 个软链接；**0 缺、0 多、0 target 不一致**；901 有效目标 + 96 历史断链 + 1 个目录型链接 |
| 两个 zip `unzip -t` | 均 rc=0，No errors |
| 主 zip 成员结构 | 5440 项 = 299 目录 + 4144 常规文件 + **997 软链接**；顶层全为 `雷神X3-逆向与移植/`；无 `../`、绝对路径、反斜杠 |
| 维修 zip 成员结构 | 121 项 = 3 目录 + 118 文件；顶层全为 `给维修师傅-雷神X3救砖/` |
| 系统 `unzip -q` 解压主 zip | `find -type l` = **997**；与磁盘 A 逐条 `relpath → readlink` 对比：**缺 0 / 多 0 / target 不一致 0 / 被展开成常规文件或目录 0**；`diff -rq` 解压树 vs 磁盘 A = **0 差异**；目录 298 对 298，权限 0 差异 |
| 解压后自检 | 主归档根 verify **OK 4143/997/0**；`A/03` verify OK 117/0；维修包 verify OK 117/0、`sha256sum -c` 117/117 OK；`R/10` 内层 7/7 OK |
| 假通过对抗（broken_sim） | 模拟 900 展开成实体文件 + 1 变目录 + 96 丢失：`sha256sum -c` 仍 **rc=0 / 4143 OK（假通过）**；`verify_archive.py` **rc=1 / errors=997**（全部报 `symlink lost`）→ P0-2 类型可被拦截 |
| 工作区 vs `B` | `out` / `release` / `reports` / `tools` / `patches-m3d` / `scripts` 六组 `diff -rq` **全部 rc=0** |
| `R` vs `A/03` | `diff -rq` **rc=0**；两边 `SHA256SUMS.txt` sha 同为 `7cddfd20…`；`verify_archive.py` 同为 `c625d954…` |
| 内部 SHA 清单 | `out` 6/6、`out/build` 48/48、`release/M3l/M4/M5/M6` 各 4/4、`out-m5` 6/6 与 build 42/42、历史 `out-m2…m5`（含 build）**全部 0 失败**；`maofan` 11 项缺文件属预期（有 README 说明）；`03` 与 `R` 117/117 |
| `x3_verify_release.py`（归档内运行） | `OK - 0 issues`，rc=0；`out/verify.log` = `RESULT: PASS`，five = `0x4573d0,0x6d5c,0x4502ff,0xcc,0x5d3a0a` |
| M6 rootfs 直接核对（unsquashfs） | 946 文件；`x3-offloadd` 99,312 B `15df2f81…`；`x3-ipv6` 7,362 B `6e549f68…`；`conf` `2bd1ac2c…` 7 项；`K10/S96` 链接齐；`/etc/config` 644 除 `wireless`/`rpcd` 600 |
| 新问题 | **P0=0，P1=3，P2=3，P3=2，P4=3** |

**结论要点**：Round-1 的 P0-2（997 软链接被展开/丢失）与 P1-1（A/03 清单过期/不同步）已用系统 `unzip` 与逐条对比证明彻底闭环；两个 zip 可安全交付结构层面。仍不能直接 GO 的原因：① 归档/维修包共用的 `00-先看这里（X3大白话导航）.md` 在 M6 顶部之后仍保留 M5 时代“现在跑 M5 / `out/` = M5（当前）/ 现在怎么用（postcheck 用 M5 five，照抄会 40/41；还写“路由模式不支持”）”等**“当前”错标**；② `R/08` 把 `mtd11 rootfs_data` 的偏移写成 `0x4500000`（实际 `0x3000000`），与 `R/00/R/07/R/10` 的 `mtd11=config`（原厂视图）互相打架；③ `R/02` 原厂 A 槽成功判据仍写 `192.168.1.13`（应为 `.14` 默认、`.13` 备用，Round-1 P1-10 漏改）；另有 `tools/` 缺 `x3_shell_lib.py`、`reports/README.md` 引用尚未存在的 `§28.5` 等。

---

## 1. 磁盘目录校验（实测）

### 1.1 三处 `sha256sum -c` / `verify_archive.py`

| 目录 | `sha256sum -c` | `--quiet` | `verify_archive.py` |
|---|---|---|---|
| `A` | rc=0，OK=4143，FAILED=0，行数 4143 | rc=0 | `verify_archive: OK - files checked=4143, symlinks checked=997, errors=0`，rc=0 |
| `R` | rc=0，OK=117，FAILED=0，行数 117 | rc=0 | `verify_archive: OK - files checked=117, symlinks checked=0, errors=0`，rc=0 |
| `A/03-给维修师傅的X3救砖说明` | rc=0，OK=117，FAILED=0，行数 117 | rc=0 | `verify_archive: OK - files checked=117, symlinks checked=0, errors=0`，rc=0 |

- 抽样 `grep -v ': OK$'` 无输出；无 `No such file`、无 `WARNING`。
- `R/10-备用-原厂分区备份（编程器恢复用）/` 内层 `SHA256SUMS.txt`（7 行，mtd0/1/2/3/6/7/10）单独 `cd` 进去 `sha256sum -c`：**7/7 OK**（`r10_rc=0`）；解压后的维修 zip 再测同样 7/7 OK。
- 顶层 `A/SHA256SUMS.txt` 4143 条**包含** `03-…/SHA256SUMS.txt`、`03-…/SYMLINKS.txt`、`03-…/verify_archive.py`、根 `SYMLINKS.txt`、根 `verify_archive.py`（`grep`/反向覆盖均确认），因此内层清单/验证器被改动会被根清单抓到。
- 顶层清单**不含** `SHA256SUMS.txt` 自身（与 `verify_archive.py` 说明一致，符合预期）。

### 1.2 反向覆盖（清单 vs 实际目录）

用一个 Python 遍历 `os.walk(followlinks=False)` 与两份清单对比：

- `A`：清单 4143 条（0 重复）；磁盘 4144 个常规文件 + 997 软链接；**未列入的常规文件仅 `SHA256SUMS.txt` 自身 1 个**；清单中缺失于磁盘 0；清单里 0 个软链接（即没有拿软链接目标去顶普通文件哈希）。
- `SYMLINKS.txt`：997 行；磁盘 997 个软链接；`links - SYMLINKS` = 0，`SYMLINKS - links` = 0；逐条 `os.readlink` 比对 **0 mismatch**；其中 901 个目标存在、96 个断链、1 个指向目录（`x3_rootfsA/fhbak`）。与 Round-1 的 997=901+96 结构完全一致。
- `R`：清单 117 条；磁盘 118 个常规文件（未列入仅 `SHA256SUMS.txt` 自身）、0 软链接、0 缺失；`SYMLINKS.txt` 为 0 字节（无软链接，合法）。
- `A/03`：与 `R` 相同（117 条 / 118 文件 / 未列入仅自身 / 0 软链接）。

### 1.3 权限（明细见 §7 / P4-1）

- `A` 顶层 `00`、`SHA256SUMS.txt`、`SYMLINKS.txt`、`verify_archive.py` 均为 **0644**；`03` 全树 0644/0755；`01` 为 0755/0644（原厂 rootfs 自带）。
- `R` 全树：文件 0644，目录 0755，仅 `SYMLINKS.txt` 为 0755（0 字节）；`verify_archive.py` 为 0644（材料用 `python3 verify_archive.py` 调用，无碍）。
- `B`：34 个目录 0700、493 个文件 0700、43 个文件 0600、3 个 0711、6 个 0775；`RE_X3.md`、`flash_exec_log.md` 也是 0700。详见 P4-1。

---

## 2. ZIP 与解压验证（P0-2 关键闭环）

### 2.1 `unzip -t` 与条目卫生

- `unzip -t Z1` rc=0（`No errors detected…`）；`unzip -t Z2` rc=0。
- 顶层：`Z1` 5440 项全部以 `雷神X3-逆向与移植/` 开头；`Z2` 121 项全部以 `给维修师傅-雷神X3救砖/` 开头。
- 路径穿越扫描（`unzip -Z1` + Python）：无 `../`、无绝对路径、无反斜杠、无 `__MACOSX`、无 `.DS_Store`、无 `.zip.new`、无 `*~`/`.bak`/`.orig`。
- `Z1` 成员分类（Python `zipfile` 读 `external_attr`）：**299 dir + 4144 file + 997 symlink = 5440**；软链接 `ftype=0o120000` 的成员正好 997；全部 `readlink` 目标文本与磁盘一致（见 2.2）。
- `Z2` 分类：3 dir + 118 file，0 symlink；顶层根 + `10-…/` + `11-参考资料/` 三个目录项。
- zip 内权限与磁盘逐项比对：**`Z1` 0 处不一致，`Z2` 0 处不一致**（mode mismatches=0、missing on disk=0）。即 `Z1` 存的正是磁盘的 0700/0600/0644/0755 等；`Z2` 是 `644:117 + 755:4`（3 个目录 + `SYMLINKS.txt`）。
- zip 内 mode 分布（`Z1`）：`600:43, 644:139, 700:527, 711:3, 755:4722, 775:6`；`Z2`：`644:117, 755:4`。

### 2.2 系统 `unzip -q` 解压与软链接逐条对比

命令：`unzip -q Z1 -d /tmp/audit3_archive_work/main`（**系统 Info-ZIP unzip，不是 Python `zipfile.extractall`**；后者 3.11 不恢复 symlink，Round-1 已实测）。

- 解压 rc=0；`find main -type l | wc -l` = **997**。
- Python 逐条对比磁盘 `A` 与解压树的软链接字典：
  - 磁盘 A links=997，解压 links=997；
  - `missing in extracted = 0`、`extra in extracted = 0`；
  - `target mismatches = 0`（`os.readlink` 字符串逐字节相同，含 96 个断链字符串与 1 个目录链接）；
  - `not-symlink-in-extracted = 0`（即 0 个被展开成常规文件/目录/丢失）；
  - 解压树断链仍为 96（与磁盘一致）。
- `diff -rq --no-dereference main/雷神X3-逆向与移植 A`：**rc=0，无任何差异**（覆盖 `B/reports`、`B/tools`、`B/out/build`、`B/release`、`B/out-m*`、`01` rootfs 树全部内容）。
- 目录权限：磁盘 298 个目录 vs 解压 298 个，mode diff = 0。
- 解压后自检：
  - `main/…/python3 verify_archive.py` → `OK - files checked=4143, symlinks checked=997, errors=0`，rc=0；
  - `main/…/03-…/python3 verify_archive.py` → OK 117/0，rc=0；其 `sha256sum -c --quiet` rc=0；
  - `main/…/03-…` 与 `A/03` 内容一致（由整体 diff rc=0 覆盖）。
- 维修 zip：`unzip -q Z2 -d /tmp/audit3_archive_work/repair` rc=0；`verify_archive.py` OK 117/0；`sha256sum -c` OK=117 FAILED=0；`diff -rq` 解压树 vs `R` **rc=0**；`R/10` 内层 7/7 OK（解压后复测）。

### 2.3 意外文件检查

- 唯一“host 临时类”成员：`B/reports/raw/hitcond/__pycache__/emu2.cpython-311.pyc`（24,337 B；同目录有 `emu2.py` 等分析脚本；工作区 `reports/raw/hitcond/` 同样存在；已列入根 SHA 与 zip）→ **P4-2**（无害，建议排除）。
- `01-…/x3_rootfsA/usr/script/.ipv6rd_start.sh.swp` 与 `x3_rootfsB/usr/script/.ipv6rd_start.sh.swp`（各 12,288 B）：**不是打包混入**。它们是原厂 rootfs 自带（`x3_rootfsA` 内 mtime 2024-04-30、`x3_rootfsB` 2023-06-30；二者 sha 相同 `73b9bd4c…`；同时出现在 `01/…/x3_rootfsA|B` 与 `01` 的 rootfs 解包树、根 SHA 中；`x3_rootfsA` 的 `rootfsA.sqfs` 即 mtd6 解包）。保留属于忠实备份，**不算问题**。
- 其他无：`find A` 隐藏项仅 `.ipv6rd_start.sh.swp`×2（外加 `A` 自身）；无 `*.tmp/.new/.bak/.orig/~`、无 `m5audit/m6audit/audit3` 命中。

---

## 3. “假通过”对抗测试（broken_sim）

在 `/tmp/audit3_archive_work/broken_sim` 复制已解压的完整主归档（1.3 GB），按 P0-2 场景逐条改造 997 个软链接：

- 900 个有目标的链接 → 删除链接、把目标内容 `shutil.copy2` 成**常规文件**；
- 1 个指向目录的链接（`x3_rootfsA/fhbak`）→ 替换成空目录；
- 96 个断链 → 直接删除（模拟丢失）。
- 结果：`remaining symlinks in broken_sim: 0`；结构与 Round-1 报告的坏 zip 解压结果同构（900 regfile / 1 dir / 96 lost）。
- 在该“坏环境”运行：
  - `sha256sum -c SHA256SUMS.txt` → **rc=0，OK=4143，FAILED=0**（因为 997 个链接路径本来不在清单里，展开副本哈希又恰好等于目标）——**假通过依旧存在**；
  - `python3 verify_archive.py` → **rc=1**，输出 `verify_archive: FAIL - files checked=4143, symlinks checked=997, errors=997`，前 30 条均为 `FAIL symlink lost (became regular file/dir or missing): 01-…/x3_rootfsA/bin/ash` 等。
- 结论：`verify_archive.py` 确实能拦截 P0-2 类型；配合 `SYMLINKS.txt` 被根清单覆盖（修改/删除清单会被 `sha256sum -c` 抓到），该防线有效。
  - 注意使用方式：只看 `sha256sum -c` 仍会假通过；`A/00` 与 `R/00` 已同时提示 `verify_archive.py`（`A` 根、`R` 根、`A/03` 根各一份），验收应以 `verify_archive.py` 为准（或解压后 `find -type l | wc -l`）。
  - 小边界：若 `SYMLINKS.txt` 被删除，`verify_archive.py` 会跳过软链接检查并报 OK；但 `A/SHA256SUMS.txt` 列了 `SYMLINKS.txt`，`sha256sum -c` 会 FAIL；且 `R` 的 0 字节清单本身也无链接可查。可接受。

---

## 4. 一致性与内部清单 / 历史快照

### 4.1 工作区 ↔ 归档 `B`

`diff -rq --no-dereference`（需要时）：

| 工作区 | 归档 | 结果 |
|---|---|---|
| `x3-owrt/out` | `B/out` | rc=0，0 差异 |
| `x3-owrt/release` | `B/release` | rc=0 |
| `x3-owrt/reports` | `B/reports` | rc=0 |
| `x3-owrt/tools` | `B/tools` | rc=0 |
| `patches-m3d` | `B/patches-m3d` | rc=0 |
| `x3-owrt/scripts` | `B/scripts` | rc=0 |

`B` 与工作区当前内容逐字节一致（包含 `RE_X3.md`、`flash_exec_log.md`、`【说明】这是啥.txt`、`x3dts`、`bench`、`patches-m3` 等也一致；`diff` 只针对上述六组，`RE_X3`/`flash_exec_log` 与工作区 `x3-owrt` 头部同名文件亦相同——`B/RE_X3.md` = `x3-owrt/RE_X3.md`，`B/flash_exec_log.md` 位于根而 `x3-owrt/reports/flash_exec_log.md` 是 R/11 同步源）。

### 4.2 内部 `SHA256SUMS.txt` 全量结果（`A` 内 30 个，除根与 03 外逐目录）

| 目录 | 结果 |
|---|---|
| `out` | 6/6 OK |
| `out/build` | 48/48 OK（含 `./README.txt`） |
| `release/M3l` `M4` `M5` `M6` | 各 4/4 OK |
| `out-m5-20270102` / `.../build` | 6/6 OK / 42/42 OK（归档与工作区均复跑） |
| `out-m2-20261230`（+build 7）、`out-m3b`（6+11）、`out-m3c`（6+11）、`out-m3d`（6+11）、`out-m3e`（6+14）、`out-m3f`（6）、`out-m3h`（6）、`out-m3i`（36+19）、`out-m3l`（6+33）、`out-m4-20270102`（6+39） | **全部 rc=0、FAILED=0**；即“历史 out-m3* 内部 SHA 不一致”的假设未复现（0 项失败） |
| `patches-m3d/maofan` | rc=1，11 项 `FAILED open or read`（**预期**：只有 `SHA256SUMS.txt`+`README.txt`，ipk 不随包分发；README 已说明） |
| `A/03` 与 `R` | 各 117/117 OK |
| 历史快照标注 | `A/00` 顶部与 `B/【说明】` 明确 `out-m*`/`release/M5|M4` 为历史快照；`out-m5` 内 README 以 M5 终版表述；`out`/`release/M6` 为当前。历史快照本身不再要求修改；“历史**勿用于刷机**”已在 `A/00` M6 块、`B/【说明】`、`release/README` 写明。 |

### 4.3 `R` ↔ `A/03`

- `diff -rq R A/03`：**rc=0（0 差异）**；
- 两边 `SHA256SUMS.txt` sha 相同：`7cddfd20…`（117 行；这同时说明 A/03 与 R 的 00 导航、04/05/08/09、10、11 全部一致）；
- `verify_archive.py` 两边同为 `c625d954…`；`R` 的 `00` 导航与 `A/00`、`A/03/00` 同为 `9e362d69…`；
- 唯一元数据差异：`SYMLINKS.txt` 在 `R` 为 0755、在 `A/03` 为 0644（内容都是 0 字节；P4-1 附注）。

### 4.4 `A/01` 与 `R/10` 的备份一致性

- `R/10` 的 `mtd0/mtd10` sha 与 `A/01` 同名文件分别相同（`57230a53…` / `4709c3f2…`）；`R/10` 7 个 bin 大小：mtd0 2,097,152；mtd1/2 524,288；mtd3/7 5,242,880；mtd6/mtd10 29,360,128；`R/10` 内层 7/7 OK；`A/01` 另有 mtd11（45,088,768 B=43 MiB，config）等，`A/01/【说明】` 的 stock 分区表与 R/06/R/10 的“原厂视图”一致。

---

## 5. 维修包文档准确性（逐文件核对）

### 5.1 `R/00-先看这里（给维修师傅）.txt`

| 检查点 | 实测 | 结论 |
|---|---|---|
| 当前版本 M6 #3 | `:9` 写 `OpenWrt M6 终版（当前版 #3，2027-01-02 13:1x 起…five 0x4573d0,0x6d5c,0x4502ff,0xcc,0x5d3a0a）`，`postcheck 41/41` | ✅ 与 `A/00`、`release/M6/README.md`、`raw/m6_reboot_final.txt` 一致 |
| 无“OpenWrt（M4）”当当前版 | `:19` 为 `OpenWrt（M6/M5/M4）`；无 `OpenWrt（M4）` 单独标当前 | ✅ |
| 原厂 Web | `:17` 默认 `192.168.1.14`（不通试 `.13`），`admin / hg2x0334450`；明确 `change-me-wifi` 是 Wi-Fi 口令兼 OpenWrt Web admin，**不是**原厂 Web 口令 | ✅ 与 `04/08/09` 一致 |
| STA 描述 | `:19` 写“AP 桥接为主用模式…无线 STA 中继可通过 `x3-mode wwan` 配置为三层 dhcp 接口 wwan，但不是透明桥，日常保持关闭”；无“STA 模式不可用（AP-only 镜像）” | ✅ 与 `out/build/x3-mode`（含 30 处 `wwan`）及 M3e 记录一致 |
| 11-参考资料 | `:2`/`:33` 写“当前 M6 及历史 M5/M4…仅 .md” | ✅ 实测 95 个 md |
| **残留问题** | `:9` 的起始时间仍写 `（2027-01-02 03:4x 起）`（M5 时间；M6 #3 为 13:1x） | P4-3（措辞小项） |
| **残留问题** | `:16` 写 `不要擦 … mtd11(config/fhconf)`，但当前 OpenWrt M6 的 `/proc/mtd` 是 `mtd11 rootfs_data`、`mtd12 config`（仅原厂 A 槽/编程器视图才是 mtd11=config） | **P2-1** |
| 导航副本 | `R/00-先看这里（X3大白话导航）.md` = `A/00`，其中含 M5 残留“现在”块 | **P1-1** |

### 5.2 `R/04-方法A-串口进U-Boot回原厂A（首选）.txt`

- `:14`：`原厂起来后 Web：默认 http://192.168.1.14/（不通再试 http://192.168.1.13/），admin / hg2x0334450（注意 change-me-wifi 是 OpenWrt LuCI/WiFi 口令，不是原厂 Web 口令）；telnet…` → **Round-1 P1-9 已闭环**。
- `:14` 的 telnet 后门 URL 用 `<原厂IP>` 泛指，与 00/05/08/09 一致。无 M4/M3d 残留。
- `fhbootflag set 0`/`reset`/flag 字节等描述与 `05/06` 一致；无采集到错误（未上机，仅文档一致性）。

### 5.3 `R/05-方法B-有网络时回退A（OpenWrt或原厂）.txt`

- 无 M3d/wpad 过时段落；`:20` 原厂 IP 默认 `.14`、不通试 `.13`；`:18` 管理员口令 `hg2x0334450`；`:21` 当前 B 槽为 OpenWrt M6；与 `04/08/09` 一致 → **Round-1 P3-6（05 混入 M3d）已闭环**。
- `:21` 称 `x3_flash.py` 可用 `--host` 或 `X3_HOST` 指定 IP、默认自动探测 `.13/.14`：**源码核对为真**：`tools/x3_flash.py:589-598`（`--host`、`X3_HOST`、`for cand in ('192.168.1.13','192.168.1.14')`），`enable_telnet(host)` 也接收 host。
- **但** `:18` 的“SSH 不通则 telnet+su 原厂，自动开后门”依赖 `x3_shell_lib.py`，该文件不在归档/工作区 `tools/`，见 **P2-2**（`x3_flash.py` 仅在本机因硬编码 `<vol1>/.../x4-re` 存在而能 import）。

### 5.4 `R/08-设备信息卡.txt`

固定事实核对（`five`/`sha`/`守护`/`内核`）：

- `:3` `five 0x4573d0,0x6d5c,0x4502ff,0xcc,0x5d3a0a`、`postcheck 41/41`、`v6.4 15df2f81…`、`m6-kernel.patch 0aad7803…` → 与 `out/verify.log`/`out/build`/rootfs 一致 ✅。
- `:8` flagA/B 16B 值与整分区 sha `28c910a5…`/`40e51ca7…` → 与 `x3_flash.py` 常量、`R/09`、`A/00` 一致 ✅。
- `:9` 分区表逐项与 M6 DTB 对照（直接解析 `B/out/build/en7523-sr3101fa.dtb` 的 `/spi@1fa10000/flash@0/partitions`）：

| mtd | 名称 | DTB reg | R/08 写法 | 结论 |
|---|---|---|---|---|
| 0 | boot | 0x0 + 0x200000 | 0x0+2M | ✅ |
| 1 | flagA | 0x200000 + 0x80000 | 0x200000 | ✅ |
| 2 | flagB | 0x280000 + 0x80000 | 0x280000 | ✅ |
| 3 | KernelA | 0x300000 + 0x500000 | 0x300000+5M | ✅ |
| 4/5 | RootfsA_Header/Data | 0x800000+0xcc / 0x8000cc+0x1bfff34 | 头/数据 | ✅ |
| 6 | RootfsA | 0x800000 + 0x1c00000 | 0x800000+28M | ✅ |
| 7 | KernelB | 0x2400000 + 0x500000 | 0x2400000+5M | ✅（0x800000+28M=0x2400000；+5M=0x2900000） |
| 8/9 | RootfsB_Header/Data | 0x2900000+0xcc / 0x29000cc+0x1bfff34 | 头/数据 | ✅ |
| 10 | RootfsB | 0x2900000 + 0x1c00000 | 0x2900000+28M | ✅（+28M=0x4500000） |
| **11** | **rootfs_data** | **0x3000000 + 0x1500000（21M）** | **0x4500000+21M** | ❌ **偏移错**（应 0x3000000；结束 0x4500000） |
| **12** | **config** | **0x4500000 + 0x2b00000（43M）** | `+43M`（未写起点） | ⚠️ 应写 `0x4500000+43M`（结束 0x7000000） |
| — | 尾部 | 0x7000000..0x8000000（16M 未分区） | 00/06/10 写对 | ✅ |

- 辅助验证：`raw/m6_reboot_final.txt:22-23` `mtd11: 01500000 00020000 "rootfs_data"` / `mtd12: 02b00000 00020000 "config"`；`raw/mtd.txt`（原厂）`mtd11: 02b00000 "config"`；`A/00:85` 写 `rootfs_data @0x3000000`；`reports/M2_M3_plan.md:13`、`reports/audit_4_addendum5.md:27` 写 `rootfs_data 0x3000000+0x1500000`、`config 0x4500000+0x2b00000`。
- **风险**：若按 `R/08` 的 `mtd11=0x4500000+21M` 去清/擦 overlay，会落到 `0x4500000..0x5a00000`——落在 config（0x4500000..0x7000000）内，可能破坏 `/fhconf`/校准；同时与同包 `00:16`/`07:3`/`10:2` 的 `mtd11=config` 直接冲突。→ **P1-2**（08 偏移）+ **P2-1**（编号视图混用）。
- **关于“权限”**：`R/08` 本身为 0644 可读；文中未对 M6 rootfs 文件权限作断言。独立核对 M6 `root.squashfs`（`unsquashfs4` 到临时目录）：`x3-offloadd` 0755、`x3-ipv6` 0755、`x3-mode` 0755、`x3-offloadd.conf` 0644、`/etc/init.d/x3-offloadd` 0755；`/etc/config/*` 除 `wireless`、`rpcd` 为 0600 外均为 0644；`/etc/rc.d/K10x3-offloadd -> ../init.d/x3-offloadd`、`S96x3-offloadd`、`K10x3-ipv6`、`S95x3-ipv6`、`S34x3-bridge-ra`、`S10x3-wifi24` 均在；与 `out/说明.txt`“权限统一（/etc/config 644，wireless/rpcd 600）”一致。`R/09` 的 `rc list enabled/running`、`start:96/stop:10`、`K10` 链接与 `raw/m6_reboot_final.txt:214`、`m6_evidence.txt:236-251` 吻合。✅

### 5.5 `R/09-修好后怎么确认（自检清单）.txt`

- `:2` 顶部：当前 B 槽 M6（构建 #3），提示看 M6 段、历史段参数不同 → ✅ 精神到位（“最下面”措辞见 P3-1）。
- `:30-38` M6 段数值逐项核对：`15df2f81938933cc…`（99,312 B）✅、`x3-ipv6 6e549f68aaecfb5a…` ✅、conf `2bd1ac2c4cce7ac0…` 且 7 项 `min_tcp=1 min_udp=1 single=1 collapse_mbps=120 collapse_secs=3 cooldown_secs=60 diag=0` ✅（`out/build/x3-offloadd.conf` 实测）；`ubus call rc list` enabled/running、`start 96 stop 10`、`K10x3-offloadd` ✅（rootfs + raw）；postcheck `--tclinux 0x4573d0,…` 41/41 ✅；`ra=disabled`/`ignore=1`/`/root` 空 ✅（rootfs `dhcp.config` + raw `ra=disabled ignore=1 v6mode=on`）。
- `:18` M4 段标题已改为“仅历史参考，已被 M6/M5 取代，勿用本段参数核对当前系统”；`:41` M5 段“已被 M6 取代，仅核对 M5 快照时用” → **Round-1 P2-17 主体闭环**。
- 残留（**P3-1**）：`:12` `按 09→机主反馈` 自指笔误（当前文件即 09；应“连同 08-设备信息卡”）；`:15` M3j 标题仍 `（非当前版，勿按此核对 M4）`（应“勿按此核对当前系统”）；`:40` 多出一个**空**的 `【路由模式附加确认（…）】` 标题（下面无条目，紧接着 `:41` M5 段），与 `:48` 真正带条目的同名标题重复；`:2` 说“最下面的【M6…】段”，但 M6 段（:30）后还有 M5 段（:41）与路由模式段（:48）。

### 5.6 `R/10-备用-原厂分区备份（编程器恢复用）/` 与 `R/06`

- `R/10` 内层 `SHA256SUMS.txt` 7/7 OK（见 §1.1）；备份内容与 `A/01` 同名文件 sha 相同。
- `R/06` 的偏移算术逐个核对：`0x800000+0x1c00000=0x2400000`、`0x2400000+0x500000=0x2900000`、`0x2900000+0x1c00000=0x4500000`、`0x4500000+0x2b00000=0x7000000`、尾部 16 MiB 保留，均与 DTB/`/proc/mtd` 一致；`mtd4/5` 在 `mtd6` 内、`mtd8/9` 在 `mtd10` 内正确。
- `R/10/【说明】:2` 与 `R/06:12` 的 `mtd11（config/fhconf）` 是**原厂/编程器视图**（原厂 `/proc/mtd` mtd11=config@0x4500000）；对备份/编程器恢复正确，但与“当前 M6 OpenWrt 的 mtd12=config”编号不同，需加视图限定 → **P2-1**（同一物理区 `0x4500000..0x7000000`，编号随槽/OS 变）。

### 5.7 `R/11-参考资料/`

- 文件数 **95**，全部 `.md`：工作区 `reports/*.md` **94 个全部在内且逐文件 sha 相同**，外加 `RE_X3.md`（与 `x3-owrt/RE_X3.md` 同 sha）；**0 个 `.py`/`.csv`/子目录**。Round-1 混入的 `audit_1_verify.py`、`x3_image_parse.py` 已移出 → **P3-8 闭环**。
- 权限：目录 0755，文件全部 0644（`find -maxdepth 1 ! -perm 644` 无输出）→ **P3-8 权限闭环**。
- 包含 M6 Round-1 五份 `m6_audit_round1_*.md`；**不含** Round-2 报告（见 P2-3）。
- `11-参考资料/README.md:18,43` 引用 `M3_acceptance.md §28.5` 与 `m6_audit_round2_*.md`，但 `M3_acceptance.md` 只到 §28.4、目录内无 round2 报告 → **P2-3**（悬空引用）。

### 5.8 `B/patches-m3d/maofan/README.txt`

- 存在（394 B，mtime 12:14），内容说明“只有 SHA256SUMS（上游 MaoFan ipk/STUN 的 sha 清单），有意不随目录分发 ipk/stun 二进制；直接 `sha256sum -c` 报缺文件属预期，非清单损坏；放入上游文件后校验通过”。实测 `sha256sum -c` 11 项 `FAILED open or read`，与 README 一致；workspace `patches-m3d/maofan/` 同样有 README（`diff` patches-m3d rc=0）→ **Round-1 P3-10 闭环**。

### 5.9 `B/【说明】这是啥.txt`、`A/00`

- `B/【说明】:1` 为 M6 #3 当前，`:19` 【这是啥】已改为“`out/`、`release/M6` 为当前 M6 #3 终版；`out-m5-20270102`/`release/M5` 与 `out-m4…` 为历史快照，勿当当前版本刷机” → **Round-1 P2-16 主体闭环**。
- 但 `B/【说明】` 仍有旧“当前”/错误表述：
  - `:15` “900 使用（M3j 起…）…**路由模式不支持**；3T/L2/DSLITE 走 CPU” → 与 M5/M6“路由模式 NAT 硬件 offload 已实测可用”矛盾（且同文件 `:12` 自己写了路由模式可用）。
  - `:20` “【历史状态（已被上方 **M5** 取代）】B 槽 OpenWrt M4 终版…” → 当前 M6；M4 之后已被 M5→M6 连续取代，应写“已被 M6/M5 取代”或“历史 M4”。
  - `:19` 列 `tools/…x3_shell_lib.py` → 归档/工作区 `tools/` **没有**该文件（见 P2-2）；`:19` 列 reports 时只提 `audit_1..5`，未提 M6 五份 round1 审核报告（不完整，非致命）。
  - `:22` “性能核查（21:40）”无日期，实际是 M3e 时期（2026-12-31 21:40）结论；建议标历史（P4-3 附）。
- `A/00`：
  - `:1` 顶部正确：`当前版本 = M6 终版 #3；M5/M4/M3l 及更早段落均为历史快照`；`:3` M6 block 完整（five、产物哈希、实测）。
  - **残留“当前”错标（P1-1）**：`:77` “**一句话**：X3 现在跑 **M5 终版**…five `0x456890…`”；`:79` `## 现在怎么用`；`:80` “AP 桥接…默认门控 TCP≥2 流…**路由模式不支持**”；`:81` `postcheck … --tclinux 0x456890,0x6d5c,0x44f7bf,0xcc,0x5ce1ee`（M6 实际 `0x4573d0…`；`x3_flash.py:430-431` 会判 `FAIL cmdline tclinux_info B`，照抄实得 40/41 而非 41/41）；`:97-98` `## 关键产物` → “`out/` = **M5**（当前…five 0x456890…）”；`:99-102` 工具/审核结论仍是 M3c/M3k 时代（tools 写“postcheck 33 项”等）。这些与 `:1`/`:3`/`:9`（M6、`out`=`release/M6`）直接矛盾。
  - 该文件同时是 `R/00-先看这里（X3大白话导航）.md`、`A/03/00-…md`，并被打进两个 zip，修一处需同步三处（内容相同）+ 重算两次清单 + 重打两 zip。
- `A/00:85` “持久化：`/overlay` JFFS2（`rootfs_data` @0x3000000）”正确，可作为 `R/08` 的对照（进一步证明 08 的 `0x4500000` 错）。

### 5.10 `reports/README.md` 与 Round-2

- `reports/README.md:3` 已写“更新到 M6”；`:9-10` §0 M6 当前；`:20-22` §0.1 M5 历史；`:36-40` 当前产物 M6；旧版“当前=M4/out=M4”已消除 → Round-1 P2-3 主体闭环。
- **新问题 P2-3**：`:18` “Round-2 复审与复验结论：见 `M3_acceptance.md §28.5`（文末）与 `m6_audit_round2_*.md`（如有）”；`:43` 再次引用 `§28.5`/`m6_audit_round2_*`。实测 `M3_acceptance.md` 全文**无 §28.5**（`grep '28\.5'` 0 命中；§28.4 后即结束），`reports/` 只有 5 份 `m6_audit_round1_*.md`、无 round2；`R/11/README.md` 同文（逐字节同步）。归档于 13:30 打包时 Round-2 尚未完成；若最终交付要收录 Round-2 结果，需补 `§28.5` 与 `m6_audit_round2_*.md`，然后同步 `R/11`、重算 `R`/`A/03`/`A` 清单并**重打两个 zip**；否则改文案为“Round-2 报告另附”。

---

## 6. 问题清单（P0–P4）

> 说明：以下为本次 Round-2 **新发现**（Round-1 项闭环见 §7）。格式：`[级别] 标题 | 位置 | 问题 | 证据（命令/计数） | 修复建议`。

### P0（0 项）

无。归档/维修包/zip 的结构、自校验、软链接、备份内容均无不可逆破坏；P0-2 已闭环。

### P1（3 项）

**[P1-1] 归档/维修包共用的 00 导航在 M6 顶部之后仍残留 M5 时代“现在/当前”内容，且“现在怎么用”的 postcheck 命令在 M6 上会失败（40/41）、能力描述与 M6 相反 | 位置：`A/00-先看这里（X3大白话导航）.md:77,79-81,97-99,101-102`（= `R/00-先看这里（X3大白话导航）.md` = `A/03/00-…md`；两 zip 同）；`B/【说明】这是啥.txt:15,20` | 问题：顶部（:1,:3,:9）说 M6 #3 当前，但后文 :77 “X3 现在跑 M5 终版”、:79 “## 现在怎么用”、:81 postcheck 用 M5 five `0x456890,0x6d5c,0x44f7bf,0xcc,0x5ce1ee`、:98 “`out/` = M5（当前…）”，且 :80 写“默认门控 TCP≥2 流/路由模式不支持”；`B/【说明】:15` 也写“路由模式不支持”、:20 写“已被上方 M5 取代”。这既是“当前”错标在 M5/M4 上，也会误导：按 :81 在当前 M6 上执行 `postcheck --tclinux 0x456890,…` 会命中 `x3_flash.py:430-431` 的 `cmdline tclinux_info B` 校验失败（M6 实际 `0x4573d0,…`），得到 40/41；按 :80/:15 会误以为路由模式不支持。 | 证据：源码 `tools/x3_flash.py:430-431` `exp_tcl` 与 `c('cmdline tclinux_info B', exp_tcl in out, …)`；`raw/m6_reboot_final.txt:6` 实测 `tclinux_info=…0x4573d0,0x6d5c,0x4502ff,0xcc,0x5d3a0a`（M6），而 M5 为 `0x456890…`（`A/00:13` 历史块自己写明）；`A/00:1` 声明 M5/M4 历史但 :77/:79/:97 未标历史；`B/【说明】:12` 与 :15 自相矛盾；`A/00:98` 与 :9/:98 的 M6 产物矛盾。 | 修复建议：把 :77 整段改为 M6 一句话（five `0x4573d0…`、`out`=M6、路由模式已可用、默认 `min_tcp=1/single=1/cooldown=60s`）；重新生成 `## 现在怎么用`（postcheck 用 `0x4573d0,0x6d5c,0x4502ff,0xcc,0x5d3a0a`；删除“默认门控 TCP≥2 流/路由模式不支持”；回退/验收指引按 M6；回 M3b/M2 段落标“仅历史”）；`## 关键产物` :98 改为 `out/`=`release/M6/`=M6（five 0x4573d0…，KernelB.bin 4,551,888 `0b7153cd…`、RootfsB.bin 6,110,590 `a6b4f048…`），M5/M4 标历史快照；:99-102 更新 M6 工具/审核或标历史。同步 `B/【说明】:15` 改“M5 起路由模式 NAT 硬件 offload 已实测可用（M6 保持）；默认单流即卸 + 守卫冷却 60s”、:20 改“已被 M6/M5 取代”。同步 `R/00` 导航、`A/03`、重算 `R`/`A/03`/`A` 清单并重打两个 zip。

**[P1-2] `R/08` 把 `mtd11 rootfs_data` 的偏移写成 `0x4500000`（实际 `0x3000000+21M`），并与 `mtd12 config` 起点缺失/重叠风险；与 `00/07/10` 的 `mtd11=config` 冲突 | 位置：`R/08-设备信息卡.txt:9`（=`A/03/08`；两 zip 同） | 问题：原文“mtd11 rootfs_data 0x4500000+21M；mtd12 config +43M”。M6 DTB/`/proc/mtd` 真实布局为 `rootfs_data 0x3000000+0x1500000（21M，0x3000000..0x4500000）`、`config 0x4500000+0x2b00000（43M，0x4500000..0x7000000）`。08 的写法会让 `rootfs_data` 落在 `0x4500000..0x5a00000`，正好压进 config 的前 21M；`mtd12 config` 又没写起点，读者无法还原。且同包 `R/00:16`、`R/07:3` 说“不要擦 mtd11(config/fhconf)”，`R/08` 却说 mtd11=rootfs_data；三个说法互相打架。 | 证据：直接解析 `B/out/build/en7523-sr3101fa.dtb`：`partition@3000000 label=rootfs_data reg=0x3000000+0x1500000`、`partition@4500000 label=config reg=0x4500000+0x2b00000`；`raw/m6_reboot_final.txt:22-23` `mtd11: 01500000 "rootfs_data"`、`mtd12: 02b00000 "config"`；`raw/mtd.txt` 原厂 `mtd11: 02b00000 "config"`；`A/00:85` `rootfs_data @0x3000000`；`reports/M2_M3_plan.md:13`、`reports/audit_4_addendum5.md:27` 同；算术：`0x3000000+0x1500000=0x4500000`、`0x4500000+0x2b00000=0x7000000`、尾部 `0x7000000..0x8000000` 16M；08 的 `0x4500000+21M` 会得到 `0x5a00000`，与 config 区间重叠。 | 修复建议：`R/08:9` 改为：“mtd11 rootfs_data **0x3000000+21M（0x3000000..0x4500000，与 RootfsB 尾部重叠）**；mtd12 config **0x4500000+43M（0x4500000..0x7000000，含校准配置，勿擦）**”；并加一句“原厂 A 槽/编程器视图中 config 编号为 mtd11（同一物理区 0x4500000..0x7000000）；OpenWrt B 槽为 mtd12；操作前以 `/proc/mtd`+槽位为准”。同步 `A/03`、重算清单、重打两 zip。

**[P1-3] `R/02` 原厂 A 槽 IP 仍是 `.13`（Round-1 P1-10 漏改）：方法 A 成功判据写“Web 192.168.1.13 能开就成功” | 位置：`R/02-故障说明与维修目标（给师傅看）.txt:3,8`（=`A/03/02`；两 zip 同；文件 mtime 仍为 2026-12-30 20:53，而 00/04/05/08/09 已于 13:30 更新） | 问题：`:3` “管理地址 192.168.1.13”；`:8` 方法 A（回原厂 A）写“Web 192.168.1.13 能开就成功”。但回原厂 A 后默认地址为 `192.168.1.14`（`00:17`、`04:14`、`05:20`、`08:4-5`、`09:7` 均为 `.14` 默认/`.13` 备用；`reports/BACKUP.md` 与实测 `flash_exec_log` 也写 `.14`）。师傅按 02 判据在 `.13` 打不开 Web 可能误判救砖失败，或去错误地址排障。 | 证据：`R/02:3,8` 原文；`R/00:17`、`R/04:14`、`R/05:20`、`R/08:4-5`、`R/09:7` 全部写原厂 `.14`（不通试 `.13`）；`R/02` mtime 为 `Dec 30 20:53`（其余 13:30 更新）；`ls -la` 显示 02 未改；`reports/BACKUP.md:35`（R/11 同）写“原厂 A 槽起来后默认 `http://192.168.1.14/`（部分设备 `.13`）”。 | 修复建议：`R/02:3` 改“当前 OpenWrt B 槽管理地址 192.168.1.13；回原厂 A 槽后为 192.168.1.14（不通再试 .13）”；`:8` 改“原厂 Web `http://192.168.1.14/`（不通试 `192.168.1.13`）能开、`admin / hg2x0334450` 能登即成功”。同步 `A/03`、重算 `R`/`A/03`/`A` 清单并重打两 zip。

### P2（3 项）

**[P2-1] 维修包内 `mtd11`/`mtd12` 编号混用原厂视图与 OpenWrt 视图，未标槽位/OS 上下文 | 位置：`R/00:16`、`R/07:3`（“不要擦 mtd11(config/fhconf)”）；`R/10/【说明】:2`、`R/06:12`（编程器/原厂视图 `mtd11=config`）；对照 `R/08:9`（OpenWrt 视图 `mtd11=rootfs_data`/`mtd12=config`） | 问题：同一物理 config 区 `0x4500000..0x7000000`，原厂 A 槽/编程器视图编号为 mtd11，OpenWrt B 槽视图编号为 mtd12；当前机器运行 M6（B 槽 OpenWrt），`00/07` 的禁令却在 OpenWrt 下指向 `mtd11=rootfs_data`（清 overlay），反而没点明 OpenWrt 下真正不能擦的是 **mtd12**。`06/10` 是原厂/编程器语境，写 mtd11 本身正确，但未标“原厂视图”，与 08 并读会误解。 | 证据：`raw/m6_reboot_final.txt:22-23`（OpenWrt：mtd11 rootfs_data / mtd12 config）；`raw/mtd.txt`（原厂：mtd11 config / mtd12 userdata）；DTB 两视图同一物理区：rootfs_data 0x3000000..0x4500000、config 0x4500000..0x7000000；`R/00:16`、`R/07:3` 原文；`R/06:12` 明确对应编程器镜像偏移 `0x4500000 0x2b00000 mtd11.bin`。 | 修复建议：在 `R/00:16`、`R/07:3` 改为：“不要擦 mtd0/mtd3/mtd6（A 槽）/config 分区（**原厂 A 槽编号 mtd11、OpenWrt B 槽编号 mtd12，物理区 0x4500000..0x7000000，含 /fhconf 与校准**）/尾部 0x7000000 以后”；`R/10/【说明】` 与 `R/06` 明确“以下为原厂/编程器视图编号；OpenWrt 下 config=mtd12、rootfs_data=mtd11@0x3000000”；`R/08` 同时按 P1-2 修正。同步 `A/03`、重算清单、重打两 zip。

**[P2-2] `tools/` 缺 `x3_shell_lib.py`，但 `B/【说明】` 声称它在 tools/；`x3_flash.py`/`x3_bench.py` 通过硬编码 `<vol1>/.../x4-re` 依赖它，归档脱离本机后 stock/telnet 路径不可用 | 位置：`B/【说明】这是啥.txt:19`；`B/tools/`（仅 6 文件，无 x3_shell_lib.py）；`tools/x3_flash.py:19,72,229,310`；`tools/x3_bench.py:8,24`；`R/05:18`（“SSH 不通则 telnet+su 原厂，自动开后门”） | 问题：`x3_flash.py` 顶部 `sys.path.insert(0, '<workspace>/x4-re')`，`X3.__init__` 才 `from x3_shell_lib import RootShell`；`preflight`/`flash`/`stockB`/`postcheck --mode stock` 直接 `X3()`，`rollback` 的 telnet 回退也走 `X3()`；`x3_bench.py` stock 模式同样 import。工作区/归档 `tools/` 均无 `x3_shell_lib.py`（全机仅 `ai/x4-re/x3_shell_lib.py` 与公开仓 `tools/x3_shell_lib.py`）。本机因绝对路径存在而“碰巧能跑”；把归档拷到别的机器/别的目录，stock 侧 `flash/preflight/rollback 兜底/x3_bench --mode stock` 会 `ModuleNotFoundError`。`B/【说明】:19` 明确列 `tools/（… x3_shell_lib.py 主机连 X3 助手）` 与事实不符。 | 证据：`ls B/tools` = `x3_bench.py x3_flash.py x3_image_pack.py x3_regression.sh x3_verify_out.py x3_verify_release.py`（6 个，无 x3_shell_lib）；`find A x3-owrt patches-m3d -name '*shell_lib*'` 0 命中；`x3_flash.py:19` 绝对路径、`:72` import、`:151/:203/:229/:274/:310/:345/:563` `X3()` 调用；`x3_bench.py:8` `sys.path.insert(0, os.path.join(os.path.dirname(__file__),'..','..','x4-re'))`；公开仓 `tools/x3_shell_lib.py` 存在（2,996 B，脱敏版）。`python3 B/tools/x3_flash.py --help` rc=0（懒 import，故静态检查不易发现）。 | 修复建议：方案 A（推荐）：把公开仓脱敏版 `x3_shell_lib.py` 放入 `B/tools/`（并同步工作区 `x3-owrt/tools/`），同时把 `x3_flash.py` 的绝对 `<vol1>/.../x4-re` 与 `x3_bench.py` 的 `../../x4-re` 改为可选（优先本目录 `x3_shell_lib`，回退旧路径）；资产清单/README 同步。方案 B（若有意不放）：改 `B/【说明】:19` 删除 `x3_shell_lib.py` 并注明“需 x4-re 工作区”；`R/05:18`/`release/M6/README` 注明 stock/telnet 路径依赖 x4-re；在 `x3_flash.py` 的 import 失败时给出清晰提示。改后重算清单、重打主 zip（R 若改 05 也需重算/重打）。

**[P2-3] `reports/README.md:18,43`（及 `R/11-参考资料/README.md`）引用尚不存在的 `M3_acceptance.md §28.5` 与 `m6_audit_round2_*.md` | 位置：`B/reports/README.md:18,43`；`R/11-参考资料/README.md:18,43`（=`A/03/11-…`） | 问题：README 写“Round-2 复审与复验结论：见 `M3_acceptance.md §28.5`（文末）与 `m6_audit_round2_*.md`（如有）”“…→ Round-2 复审与最终一致性复验（§28.5 及 `m6_audit_round2_*`）”。实测 `M3_acceptance.md` 无 §28.5（grep 0 命中，§28.4 后即结束），`reports/` 仅 5 份 `m6_audit_round1_*.md`，无 round2 报告；`B/【说明】:19` 的 reports 描述也只列 `audit_1..5`，未提 M6 审核。当前归档（13:30 打包）已把这些引用带入 `R/11` 与两个 zip。 | 证据：`grep -n '28\.5\|m6_audit_round2' B/reports/M3_acceptance.md` 无输出；`ls B/reports/m6_audit_*` = 5 个 round1；`grep -n '29\.5\|28\.5\|m6_audit_round2' B/reports/README.md` 命中 :18,:43；`diff` 证明 `R/11/README.md` 同文；Round-2 审计（本报告）在 13:34 之后才开始。 | 修复建议：若最终交付要收录 Round-2 结论：把 `m6_audit_round2_*.md` 写入 `B/reports/`（含本报告或其摘要），在 `M3_acceptance.md` 末尾补 `§28.5`（Round-2 复审与复验结论），同步 `R/11`，并重算 `R`/`A/03`/`A` 清单、重打两个 zip；若 Round-2 报告不随包：把 `:18` 改为“Round-2 复审另见随交付的 Round-2 报告（未纳入本包）”，`:43` 删除 `§28.5`/`m6_audit_round2_*` 引用。同时可在 `B/【说明】:19` 的 reports 描述补“M6 审核 `m6_audit_round1_*.md`”。

### P3（2 项）

**[P3-1] `R/09` 自检清单残留 4 处文字/结构小错（自指笔误、旧 M4 字样、空重复标题、“最下面”） | 位置：`R/09-修好后怎么确认（自检清单）.txt:2,12,15,40`（=`A/03/09`；两 zip 同） | 问题：`:12` “按 09→机主反馈”是自指笔误（本文件即 09，应指 08 或“连同 08-设备信息卡”）；`:15` M3j 段标题仍“（非当前版，勿按此核对 **M4**）”，现在当前是 M6；`:40` 在 M6 段后、M5 段前有一个**空**的 `【路由模式附加确认（可选；x3-mode router --wan-admin → 测完 x3-mode ap --force 恢复并清 /root/x3-mode-backup.tar）】` 标题，无任何勾选项，而真正带 3 项的路由模式段在 `:48`（标题少“并清…”）；`:2` 说“最下面”的 M6 段，但 M6 在 :30，后面还有 M5(:41) 与路由模式(:48)。 | 证据：`nl -ba R/09` 上述行号原文；`:40` 与 `:41` 相邻（中间无任何 `[ ]`）；`:48-51` 才是带条目段；`:15` 与 `:18`（M4 段已写“已被 M6/M5 取代”）不一致。 | 修复建议：`:12` 改“停手，拍照/复制串口日志…连同 `08-设备信息卡.txt` 一并反馈给机主”；`:15` 改“（非当前版，勿按此核对当前系统）”；删 `:40` 空标题（或把 `:48` 的 3 项上移并把 `:48` 标题补“并清 /root/x3-mode-backup.tar”，只留一段）；`:2` 改“请用下方【M6 终版附加确认】段”。同步 `A/03`、重算清单、重打两 zip。

**[P3-2] M6 时间/构建标注不一致（`13:1x` 终版 vs `11:5x`/“构建 #1”残留） | 位置：`out/README-M3.txt:1,6`、`out/说明.txt:1,6`；`release/README.md:7` | 问题：`out/README-M3.txt:1` 与 `out/说明.txt:1` 写 `【当前运行 = M6（2027-01-02 13:1x 终版（构建 #3）；构建 #1）】`（“构建 #3；构建 #1”语义矛盾/残留）；`:6` 写 `postcheck 41/41（11:5x 刷入）`；`release/README.md:7` 表格 M6 日期仍 `2027-01-02 11:5x`。而 M6 #3 终版为 13:1x 刷入（`A/00:3,9`、`R/00:9`、`R/08:3`、`release/M6/README.md:3`、`M3_acceptance.md §28.4`、`raw/m6_reboot_final.txt`），11:5x 是首轮 #1。三份文档均为归档/维修包内容。 | 证据：`grep -n '当前运行' B/out/README-M3.txt`（:1）；`:6` 原文；`release/README.md:7`；对照 `release/M6/README.md:3`、`A/00:3`；`reports/M3_acceptance.md:758` 明确 #1 five `0x453634…` 11:5x、#3 `0x4573d0…` 13:1x。 | 修复建议：`out/README-M3.txt:1`/`说明.txt:1` 改 `【当前运行 = M6 #3（2027-01-02 13:1x 终版）】`；`:6` 改 `postcheck 41/41（13:1x 刷入验证）`（11:5x 可注明“首轮 #1”）；`release/README.md:7` M6 日期改 `2027-01-02 13:1x`（或 `13:1x（#3）`）。这些文件同步在 `R/11`（README-M3/说明 不在 R/11，但 release/README 不在 R/11；`README.md` 在 R/11 的是 reports README）与 `B` 内，改 `out/README-M3`/`说明` 只需重算根 `A` 清单（不在 out/SHA 6 项内），改 `release/README` 同理；重打主 zip。

### P4（3 项）

**[P4-1] 主归档 `B` 下 34 目录 0700 / 493 文件 0700 / 43 文件 0600，zip 原样保留；属主解压可读，非属主/跨用户（含 NAS 其他账号或 root 解压后给普通用户）不便；维修包 `R` 与 `A/03` 无此问题 | 位置：`B/reports/`（目录 0700；43 个 0600：`audit_1..5*`、`audit_m3*/m4*`、`feasibility_mainline.md`、`upgrade_format.md`、`wed_tx_analysis.md`、`hit_condition_re.md`、`stock_table_slots_re.md` 等）；`B/out`、`B/release`、`B/tools`、`B/patches-m3d`、`B/out-m3c/e/f/h/i/l/m5*`、`B/x3dts`、`B/scripts`（0700 目录）；`B/RE_X3.md`、`B/flash_exec_log.md`（0700）；`Z1` 存 `600:43/700:527`；另 `R/SYMLINKS.txt` 0755 vs `A/03/SYMLINKS.txt` 0644 | 问题：磁盘上 `A` 属主为 `<user>`(987)，而父目录 `<archive>` 属主为 `猪猪`(1000)；`A` 顶层/`01`/`03` 是 755/644，但 `B` 的 `out/release/reports/tools` 等目录 700、43 份报告 600，非属主账号（含人类用户 `猪猪` 若以自身身份直接浏览 NAS 目录、或 root 解压 zip 后再给普通用户看）**无法进入/读取**。zip 解压本身只要由读取者本人执行则文件归其所有（0700/0600 可读），故维修师傅侧 `R`（全 644/755）无影响；`11-参考资料` 的 0700 问题已在 Round-1 修复（实测 755/644）。 | 证据：`stat -c '%a %U %G'`：`B/out` 700、`B/reports` 700、`B/release/M6` 700、`B/reports/README.md` 700、`B/tools/x3_flash.py` 700、`B/out/说明.txt` 700、`B/RE_X3.md` 700；`find B -type d ! -perm 755` 34 个；`find B -type f -perm 600` 43 个；`Z1` mode 分布 `600:43,700:527`；`R/11` 目录 755/文件 644；`R/SYMLINKS.txt` 0755（0 B）。 | 修复建议：若不要求非属主读取，可保留（P4）；若要交付/浏览方便，打包前统一 `find B -type d -exec chmod 755 {} +`、`find B -type f -exec chmod u+rw,go+r {} +`（脚本保留 755；`authorized_keys` 若在包里则仍 600——归档内没有该文件），或至少 `chmod 755 B/{out,release,reports,tools,patches-m3d,x3dts,scripts}` + 报告 644；改后重算 `A` 清单并重打主 zip（zip 会存新权限）。`R`/`A03` 无需改；顺带把 `R/SYMLINKS.txt` 改 0644、`A/03/SYMLINKS.txt` 与 `R` 对齐（0 字节，纯卫生）。

**[P4-2] `reports/raw/hitcond/__pycache__/emu2.cpython-311.pyc` 为宿主 Python 缓存，混入归档/zip（与工作区同步） | 位置：`B/reports/raw/hitcond/__pycache__/emu2.cpython-311.pyc`（24,337 B，目录/文件 0700；`Z1` 同路径；`raw/hitcond/emu2.py` 在旁） | 问题：宿主运行分析脚本产生的 `__pycache__`，不是分析证据/资料；虽已列入根 SHA（不会造成校验失败），但属卫生残留；同类排查未发现 `.DS_Store`/`__MACOSX`/`.zip.new`。 | 证据：`find B/reports/raw/hitcond -printf '%m %s %p'` 有 `__pycache__/emu2.cpython-311.pyc`；`grep` 根 SHA 第 3931 行命中；工作区同路径存在；Round-1 未列（新发现）。 | 修复建议：从 `B/reports/raw/hitcond/` 与工作区删除 `__pycache__/`（或打包时排除 `*/__pycache__/*`），重算根 `A` 清单并重打主 zip。PKL 无害，不改也不影响通过。

**[P4-3] 其余陈旧小标注（非阻塞）：`RE_X3.md` 标题“（进行中）”、`M3_acceptance.md §21` 仍写“——当前运行”、`R/00:9` 时间“03:4x 起”、`B/【说明】:22` 性能核查无日期/M3e 旧结论、`B/【说明】:19` 只列 `audit_1..5` 未列 M6 审核 | 位置：`B/RE_X3.md:1`（=R/11）；`B/reports/M3_acceptance.md:266`（=R/11）；`R/00:9`；`B/【说明】:22`；`B/【说明】:19` | 问题：RE_X3 首行仍“（进行中）”，正文已写“当前设备…OpenWrt M6，见 §22”；`M3_acceptance.md:266` `## 21. M3i …——当前运行` 是历史 M3i 标题，后文已到 §28 M6；`R/00:9` “现在机器情况（2027-01-02 03:4x 起）”沿用了 M5 起始时间（M6 #3 为 13:1x）；`B/【说明】:22` “性能核查（21:40）”实为 2026-12-31 21:40（M3e 期）结果未标日期；`:19` reports 描述未提 `m6_audit_round1_*.md`。 | 证据：`head -1 B/RE_X3.md`；`grep -n '^## .*当前运行' B/reports/M3_acceptance.md` 仅 :266（§21 历史 M3i）；`R/00:9` 原文；`B/【说明】:22` 原文与 `reports/perf_optimization_notes.md` M3e 时间；`ls B/reports/m6_audit_*` 5 个。 | 修复建议：`RE_X3.md` 标题改“（M6 阶段总结）”；`M3_acceptance.md:266` 改“——历史（已被后续取代）”；`R/00:9` 改“（M5 于 03:4x 起运行，M6 #3 于 13:1x 起）”；`B/【说明】:22` 加日期“2026-12-31 21:40（M3e 时期）”；`:19` 补“`m6_audit_round1_*.md`”。改 `M3_acceptance`/RE_X3 需同步 R/11 并重算 `R`/`A/03`/`A` 清单、重打两个 zip；其余只影响主 zip。

---

## 7. ROUND1_CLOSURE（归档/zip/维修包相关 Round-1 项）

| Round-1 项 | 状态 | 本次实测 |
|---|---|---|
| **P0-2** 主 zip 软链接全破坏/假通过 | **CLOSED** | `zip -r -y` 重打；系统 `unzip` 解压 **997/997** 链接全部恢复（缺 0/多 0/target 不一致 0/展开 0）；`diff -rq` 解压树 vs 磁盘 0 差异；`verify_archive.py` 在 broken_sim 中 **rc=1/errors=997**，能拦截此类“假通过”。 |
| **P1-1** A/03 清单过期（11 FAIL）+ 与 R 不同步 | **CLOSED** | `A/03` `sha256sum -c` **117/117 OK**；`R` vs `A/03` `diff -rq` **0 差异**；两边清单 sha 同为 `7cddfd20…`；`A/00` 导航 = R/A03 同一份（`9e362d69…`）；根 A 清单 4143/4143 OK 且覆盖内层清单；解压主 zip 后 A/03 仍 117/117。 |
| **P1-9** R/04 原厂 Web 口令写 change-me-wifi | **CLOSED** | `R/04:14` 已为 `admin / hg2x0334450`，明确 `.14` 默认/`.13` 备用，并注明 change-me-wifi 非原厂；与 `00/08/09` 一致。 |
| **P1-10** 原厂 IP `.13/.14` 不一致 + 脚本不支持指定 host | **PARTIAL** | 已修：`x3_flash.py:589-598` 支持 `--host`、`X3_HOST`、自动探测 `.13/.14`；`00/04/05/08/09` 均写 `.14` 默认/`.13` 备用；`x3_flash.py` 的 `enable_telnet(host)` 接收 host。**未闭环**：`R/02:3,8` 仍写 `.13` 成功判据（→ **P1-3**）；`x3_shell_lib.py` 不在归档/工作区 tools、`x3_flash.py` 硬编码 `<vol1>/.../x4-re`、`B/【说明】:19` 仍称 tools 含它（→ **P2-2**）。 |
| **P2-3** `reports/README` 仍称当前 M4/out=M4 | **CLOSED（旧矛盾）** | 归档/R/11 的 `reports/README.md` 已更新到 M6（§0 M6 当前、§0.1 M5 历史、§2 当前产物 M6）。新悬空引用 `§28.5`/round2 → **P2-3**（新编号）。 |
| **P2-11** `out/build` 无 README、废弃 uc 与现行并列 | **CLOSED** | `B/out/build/README.txt` 存在且列入 `out/build/SHA256SUMS.txt`（48/48 OK），指明 M6 当前产物与历史项；`x3-offloadd.uc` 不在 `out/build`（仅在 `out-m3l/m4/m5*/build` 历史快照）；`out/build` 48/48 OK。 |
| **P2-14** postcheck 未提示必须带 `--tclinux` | **CLOSED（提示）/ 新错值** | 归档/R/09 的 postcheck 命令均带 `--tclinux`；R/09:34 为 M6 正确 five；但 `A/00:81` 带的仍是 M5 five，照抄 40/41（→ **P1-1**）。 |
| **P2-16** `B/【说明】` 【这是啥】仍写 M4/`release/M4`/`m4-kernel.patch` | **CLOSED（主体）** | `B/【说明】:1` M6 #3 当前；`:19` 【这是啥】已改“`out/`、`release/M6` 为当前 M6 #3；M5/M4 为历史快照”。新残：`:15` 路由模式不支持、`:20` “已被上方 M5 取代”（→ **P1-1**）。 |
| **P2-17** `R/09` M4 段标题“历史，M5 保留”误导 | **PARTIAL** | M4 段（:18）改为“仅历史参考，已被 M6/M5 取代，勿用本段参数核对当前系统”；M5 段（:41）标历史；M6 段（:30-38）已加且数值实测全对；`:12` 自指、`:15` “M4”、`:40` 空重复标题、`:2` “最下面”残留（→ **P3-1**）。 |
| **P3-5** `flash_exec_log` 历史小节仍带“当前运行” | **CLOSED（主体）** | 实测 `## 14..19` 均已标“历史（已被后续版本取代）”；`## 20` 为当前 M6；旧“当前状态（20:49/22:33/01:56）”是历史小节内的时点记录，非标题。残留 `M3_acceptance.md §21` 标题“——当前运行”→ **P4-3**。 |
| **P3-6** `R/00` OpenWrt(M4)/STA 不可用、`05` M3d、`00` 参考资料只有 M4 | **CLOSED** | `R/00:19` 为 `OpenWrt（M6/M5/M4）`，STA 改“`x3-mode wwan` 可配三层 dhcp，不是透明桥”；`:2` 写当前 M6；`R/05` 无 M3d/wpad 段；`R/04/05/08/09` 无 M3d 残留。 |
| **P3-8** `11-参考资料` 混入 py、目录 0700 进 zip | **CLOSED** | `R/11` 95 个 `.md`（94 reports + RE_X3），0 py/csv/子目录；目录 755、文件全 644；`A/03/11` 同；`Z2` 对应目录 mode 755、文件 644；`R/11` 与工作区 reports md 逐文件 sha 相同；主归档内 `B/reports` 仍为 0700/600（不同于 11-参考资料；→ P4-1）。 |
| **P3-9** release README 公开/私有提示与命令 | **N/A（公开仓文案不在本次范围）/ 部分** | 归档内 `release/README.md` 已有公开/私有说明；`release/M6/README.md` 已含私有/公开提示；M6 日期 11:5x 陈旧（→ P3-2）。公开仓侧由文档审核覆盖。 |
| **P3-10** `maofan/` 孤儿 SHA（11 缺失无说明） | **CLOSED** | `B/patches-m3d/maofan/README.txt` 已存在（394 B）并解释“只有清单、有意不分发 ipk/stun，直接 -c 报缺属预期”；workspace 同（diff patches-m3d rc=0）；`sha256sum -c` 11 项失败与说明一致；`A` 根清单含 README。 |
| **P4-4** 历史 out-m* 勿误刷提示 | **CLOSED** | `A/00` 顶部 M6 块、`B/【说明】:19`、`release/README` 均明示 `out-m*`/`release/M5|M4` 为历史快照；`out`=M6、`release/M6`=M6；`out-m5` 内部 6/6 与 build 42/42 OK。 |

> 说明：Round-1 其余条目（公开仓脱敏/CHANGELOG/TESTING/BACKUP/INDEX/SANITIZATION/x3_regression/rootfs 自定义文件等）不属本次“私有归档、维修包、两 zip”结构复审范围；其中 `B/reports` 内对应文件已与工作区 diff=0，内容层由文档/代码审核同事复核。

---

## 8. 未覆盖与限制

- 未连接设备（按任务禁止 SSH/adb）；文档中“真机实测”的运行时数字以归档内 `raw/`、`M3_acceptance.md` 记录为准，本轮只做静态核对 + M6 `root.squashfs` 解包核对 + `x3_verify_release.py` 复跑。
- 未在 Windows 上实测解压（本报告以 Linux Info-ZIP `unzip` 为准；Windows 解压可能不保留 symlink/权限，属平台差异，`A/00`/`【说明】` 已提示）。
- 未复核公开仓（GitHub）内容与本地 git 状态（非本轮对象）。
- 一切解压/模拟/unsquashfs 临时目录均在 `/tmp/audit3_archive_work/`，完成后已 `rm -rf`；仅保留本报告 `/tmp/m6audit_r2/archive.md`。被审目录/zip/工作区只读访问，未写。

---

VERDICT: GO-with-fixes

ROUND1_CLOSURE: P0-2 CLOSED（997 symlink 全部恢复 + 逐条 readlink 一致 + 解压树 diff 0 + broken_sim 验证 verify_archive 能 FAIL 997）；P1-1 CLOSED（A/03 117/117、R=A/03 diff 0、清单同 sha）；P1-9 CLOSED（04 已用 admin/hg2x0334450 + .14）；P1-10 PARTIAL（x3_flash --host/X3_HOST/自动探测与 00/04/05/08/09 已修；R/02 仍 .13 → P1-3；x3_shell_lib 缺失/硬编码 → P2-2）；P2-16 CLOSED（B/【说明】:1,:19 已 M6；新残 :15/:20 → P1-1）；P2-17 PARTIAL（M4/M5 段已历史化、M6 段数值正确；R/09 4 处小错 → P3-1）；P3-5 CLOSED（flash_exec_log 14..19 已标历史；M3_acceptance §21 残留 → P4-3）；P3-6 CLOSED；P3-8 CLOSED（95 md/0 py、755/644、R 与 A/03 同）；P3-10 CLOSED（maofan README 已在）；P2-11 CLOSED（out/build README+48/48）；P2-3 旧矛盾 CLOSED（reports README 已 M6；新悬空 §28.5 → P2-3）；P2-14 提示 CLOSED（新错值 → P1-1）；P3-9 公开仓侧 N/A，归档内提示在（M6 日期 → P3-2）；P4-4 CLOSED。

NEW_ISSUES: P0=0 P1=3 P2=3 P3=2 P4=3
