# M5 文档 / 产物 / 归档 / 公开仓库 一致性审核（Round 1）

> **时点声明**：本文为 2027-01-02 04:1x–10:0x 时点的审核记录快照，其中记录的远端提交号（`ff667ec…`）、文件数（153/154）与 SHA 计数只对应那一时点；此后 M5 文档与公开仓又有多轮更新（M5 终版最后一次提交为 `34e9fe9`），之后又在 2027-01-02 10:26 起进行了新一轮全面体检与 M6 重建。本文仅作历史审核过程记录，不作为 M6/当前状态的校验结论。

- 范围：M5 终版（构建 #2，2027-01-02 03:4x 刷入 B 槽）发布后的全部文档与交付物一致性核对。
- 说明：本报告文字不含任何门禁样例敏感串，可同时归档与导出到公开仓库。

## 结论（初版核查 → 已修项全部闭环）
初核发现 **5 项一致性问题（均非 P0 代码/镜像问题）**，逐项修复后 **GO**。代码侧独立审核已另见 `m5_audit_code_round1.md`（GO-with-fixes）与 `m5_audit_code_round1_recheck.md`（GO，P0–P3 无）。

### 已修复项（闭环记录）
1. **归档/镜像与 5.7h 长稳追加不同步**（P1，时点差）：
   - 09:36 向工作区 `M3_acceptance.md`（§26.5 后）与 `raw/m5_single_udp_evidence.txt` 追加了 5.7 小时连续运行记录（03:47 刷入后未重启；守护 `70c73e95` 单实例、conf `262eb4ed`、累计 `add=2690 del=2688 fail=0 full=1 evict=0`、dmesg 0 panic/oops/BUG），晚于 04:15 的归档与 zip 构建。
   - 另发现 `diff -rq` 显示除这两份追加文件外，工作区与归档的 `out/`、`release/`、`tools/` 完全一致，其余无漂移。
   - **修复**：收尾时重新同步归档/镜像目录并重建两个根 `SHA256SUMS.txt` 与两个 `.zip`（见文末复核数据）。
2. **`M3_acceptance §26.5` 一处双反引号格式错误**（P4）：产物列表里 `` `build/x3-offloadd 82,748 `70c73e95…`` `` 写成多余反引号 → 已重写该行，§26 全文扫描“奇数反引号行”= **0**。
3. **归档 `02/【说明】这是啥.txt` 与 `00` 导航存在旧“M4 当前”残留表述**（P2）：
   - `【说明】` 有 `【【` 双括号、插入块切断了上一行首括号导致出现无开头的 `审核复核终版 2027-01-02 01:5x】…` 残行，且下方一行仍以 `【最终状态】B 槽 OpenWrt M4 终版 运行中…` 开头（读者会误读为当前）。
   - 修复：`【【` 改 `【`，残行补上完整 `【历史：M4 审核复核终版 …】` 头，`【最终状态】` 改为 `【历史状态（已被上方 M5 取代）】B 槽 OpenWrt M4 终版 当时运行`；导航里历史 M4 块的 `- 产物：out/=M4：` 改为 `- 当时产物（历史 M4 终版，out-m4-20270102/）：` 消除歧义。
4. **维修包 `00-先看这里（给维修师傅）.txt` 的“现在机器情况”仍是 M4，且编辑时误带入了占位口令后缀**（P2 文档，仅私有文件）：
   - 首次替换因字符串不匹配未生效（仍是 `M4`/`01:0x`）；二次手写替换时不慎把真实口令后缀写成脱敏占位 `334450`。
   - 修复：重写该行为 M5 终版（`03:4x`、five `0x456890,0x6d5c,0x44f7bf,0xcc,0x5ce1ee`、M4 快照路径），核对 `08-设备信息卡.txt` 后确保私有文件无任何 `334450` 占位串，并去掉凭记忆写的“见第 4 节”字样（改为自含信息）；`08` 的 `OpenWrt（M4）` 标签改为 `OpenWrt（M5/M4）`。
5. **公开仓库文档引用了私有归档才有的路径而未说明**（P3，读者会误以为仓库缺文件）：
   - 涉及：`raw/m5_single_udp_evidence.txt`、`raw/m4_fix_verify.txt`、`raw/m4_final_state.txt`、`m5_aux/`（以及 `audit_m4_round2_docs.md（仅私有归档，未导出）` / `audit_m4_round3.md（仅私有归档，未导出）` 这类因含门禁样例串仅存私有归档的报告；本文件 `m5_audit_docs_round1.md` 不含敏感样例串，随公开仓分发）。
   - 修复：在 `docs/reports/README.md` 顶部加“公开仓未导出内容说明”，明确 `raw/`、`m5_aux/` 及两份门禁样例报告仅随私有归档分发；关键复测结论均已直接写在 `M3_acceptance.md §25/§26` 与 `CHANGELOG.md` 中，不依赖外部文件即可核查。

## 已核验通过项（带实测数值）
- **工作区产物自洽**：
  - `x3_verify_release.py` → `OK - 0 issues`（rc=0）。
  - `sha256sum -c`：`out/` **6/6 OK**、`out/build/` **42/42 OK**（FAILED=0）、`release/M5/` **4/4 OK**、`release/M4/` **4/4 OK**。
  - `out/` 与 `release/M5/` 对应 pad/flag 一致；`out-m4-20270102/` 与 `release/M4/` 保持 M4 #4 值（`KernelB` 4,550,660 `b6340fb2…` / pad `a4b21d97…`；`RootfsB` 6,088,102 `d6ab8ac5…` / pad `97ac35d0…`）。
  - `out/build/x3-offloadd` = 82,748B `70c73e95…`；`x3-offloadd.c` = 39,051B `a6b4c89d…`；`x3-offloadd.conf` = 812B `262eb4ed…`；`x3-offloadd.init` = 1,663B `864ef791…`；`m5-kernel.patch` = 45,826B `dcec428b…`（== `m4-kernel.patch`）；`Image` = 14,778,880B `9a11bb64…`；`root.squashfs` = 6,087,150B `e78d8589…`。`out/verify.log` `RESULT: PASS`、five `0x5ce1ee`。
  - 交叉编译守护源码（`-Os -static -Wall -Wextra` + `strip`）→ 0 警告且二进制 sha256 完全等于 `70c73e95…`（源码↔二进制↔rootfs 同一）。
- **归档与维修包（04:15 重建时点）校验**：归档根 `sha256sum -c` **4,052/4,052 OK（0 FAILED）**，维修包 **110/110 OK**；归档 `B/out/build` 内部 SHA 也全 OK。归档 zip 经 `unzip -t` 无错误（收尾重建后再次验证）。
- **导航/维修文档**：归档 `00` 导航顶部、底部“一句话”、postcheck `--tclinux` 参数（`0x5ce1ee`）与 `out/` 当前指向均为 M5；旧 M4 块显式标为历史；维修 `09` 有 M5 专属附加确认（`70c73e95`/`262eb4ed`/参数/本地单流 750–900），M3j/M3i/M4 段均标历史。
- **数值口径自洽**：本地 HW 892/758/757 均值 802.3→802，相对 CPU 461 为 +73.6%→+74%；663/464=+42.9%（+43%）、511/335=+52.5%（+53%）、393/322=+22.1%（+22%），与 §26/CHANGELOG/导航一致。
- **公开仓库（远端）**：`git ls-remote` 仅 `HEAD` 与 `refs/heads/main` = `ff667ec5cf975f8f3384181fbd26c536076e97a5`；API commit 父数 **0**；树 **153 blobs**，无 `.pad`/`flag-*.bin`，`release/` 仅 README 与 SHA256SUMS；本地 153 个文件的 git blob SHA-1 与 GitHub API 树 **0 不一致**。20 条敏感门禁正则（序列号/各 MAC/SSID/口令/后门 key/公网 IPv6 前缀/工作目录）**0 命中**。仓库内 `release/M5/SHA256SUMS.txt` 与 `m5-kernel.patch`、根fs 文件哈希与 `out/build` 一致。

## 收尾后最终核对（实测记录）

- 归档与工作区目录一致性：`diff -rq` `x3-owrt/out` ↔ 归档 `02/…/out`、`release` ↔ `release`、`reports` ↔ `reports` 在收尾时**完全一致（rc=0，0 差异文件）**。
- `sha256sum -c` 收尾结果：归档根 **4,055/4,055 OK（0 FAILED，rc=0；含 §27 追加后新增的 `raw/m5_route_mode_evidence.txt`）**，维修包根 **111/111 OK（0 FAILED，rc=0）**（根 SHA256SUMS 不含自身、含本报告；更新报告后重算根 SHA 并同步 zip 复核），归档 `out/build` 内部 **42/42 OK**。
- 两个 zip（`雷神X3-逆向与移植.zip`、`给维修师傅-雷神X3救砖.zip`）经 `unzip -t` 均无错误；zip 内的 `M3_acceptance.md`、`m5_audit_docs_round1.md` 与工作区/归档目录文件逐字节一致。
- 5.7 小时长稳记录已同步进工作区、归档、维修参考资料以及公开仓库 `M3_acceptance.md §26`、`CHANGELOG.md`、`README.md`。

## 追加（2027-01-02 10:0x）：路由模式（NAT）硬件 offload 实测后的文档更正

- 新发现：`x3-mode router` 下路由/NAT 流量由 fw4 nft flowtable `flags offload` 自动 HNAPT 硬件卸载（conntrack `[HW_OFFLOAD]`、PPE `BND IPv4 5T` NAT 条目；iperf3 -R：HW `-P1` 930–931 / `-P4` 940 Mbps vs 软件 flowtable 358/367 vs 纯 CPU 路由 339；互联网 NAT 单流 342（源限速）/8 流 701–831）。路由模式不依赖 `x3-offloadd`。
- 旧文档“路由模式 offload 不支持/未走通”的表述已在 `M3_acceptance.md §27`（含 §25 历史段更正注记）、`RE_X3.md §21`、`CHANGELOG.md`（M5 追加段）、`flash_exec_log.md §19.1`、`TESTING.md`、`UPGRADE.md`、`out/README-M3.txt`/`说明.txt`、`release/M5/README.md`、`patches-m3d/README.md`、归档导航/`【说明】`/维修文档与公开仓对应文档更正。
- 测后设备已 `x3-mode ap --force` 恢复 AP 桥接：`mode=ap`、`192.168.1.13`、`/root` 清空、双 AP 在线、`postcheck 41/41`；`flow_offloading*=1` 保持。证据：`raw/m5_route_mode_evidence.txt`。
- 本轮追加涉及的归档/zip/仓库同步在收尾统一重建并复核（`sha256sum -c`、`unzip -t`、远端 0 blob 差异、敏感门禁 0 命中）。
