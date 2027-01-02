# audit_5 增补 4（M2 终审 + addendum3 B1–B6 关闭复核 + 重刷前 go/no-go）

> 审核员：audit-5（独立，不参与实现）。时间：2026-12-30 21:56–23:10（Asia/Shanghai）。
> 范围：M2 镜像（`out/` 21:40；`out/build/` build8；rootfs 5,126,738 B `30b0a1c9…`）、DTS `rootfs_data`、`99_x3_setup`（M2）、`/etc/hotplug.d/net/30-x3-flowtable`、`wireless`（noscan）、`tools/x3_flash.py`（postcheck 13 项 / auto）、`tools/x3_image_pack.py`（0x3000000 断言）、`x3_verify_out.py`、`fstools`/`mount_root`/`overlay`/`mtd` 源码、内核 6.18.54（`mtdpart`/`jffs2`/`nf_flow_table`/`nft_flow_offload`/`airoha_eth`/`airoha_ppe`/`net/dsa`/`mac80211`）、`fw4`（`fw4.uc`/`ruleset.uc`/`/sbin/fw4`）、`rpcd`/`procd`/`luci` rpcd-ucode、`rootfs5`（audit-4 解包 `/tmp/audit4/rootfs5`，我核对 == 构建 staging）、`reports/{README,flash_plan,port_build,flash_exec_log,M2_M3_plan,benchmark}.md`、`RE_X3.md`、`out/说明.txt`、`/tmp/x3_build8.log`、设备只读实测。
> 约束：**未写设备、未 reboot、未改配置、未上传/下载镜像、未用 REA MCP、未改任何既有文件**（仅新增本文件）。设备侧：只读 `preflight`（stock A；会经后门开 telnet，RAM 态，未改配置）、`postcheck --mode auto`（stock；只读+后门）、`RootShell` 只读命令；主机侧：shas/结构/本地 mock（模拟 LuCI 403/200/302/cookie）。**注意：preflight 后 A 槽 telnet 处于开启（后门 RAM 态）**，可 `enable=0` 关闭或等重启；不影响任何配置。
> 交叉核对：`audit_4_addendum5.md` 于 22:03 落盘，本报告 22:05 后已读取并交叉核对（§0.4）；两报告在产物/overlay/admin/noscan/N1 上一致；**在 flow offload 硬件路径的机制判断上存在分歧（P2-1，见 §0.4/§4.1）**，两者都同意「AP/桥接模式无效果、实际 offload 须路由模式实测」。`benchmark.md` M2/M3 数据待补；`m3_port_notes.md` 不在本轮范围。

---

## 0. 结论先行

### 0.1 判定表

| 项 | 判定 | 摘要 |
|---|---|---|
| **M2 产物（镜像/结构/包/rootfs）** | **PASS**（独立复核） | shas 全对、`x3_verify_out.py` PASS、`check_local_images` OK、`sha256sum -c` 6/6+7/7、rootfs5 解包 == staging、rootfs4→5 仅 9 项预期/版本戳变化、DTS/rootfs_data 正确、`RootfsB.pad` 尾部 FF、`x3_image_pack` 断言有效（§1）。**但文档/lead 摘要里的 `tclinux_info`/HDR2/FIT/kernel@1 数值是旧的（N1，P1）**——真实值为 `[0x39f1fc, 0x1f4c, 0x39cf3b, 0xcc, 0x4e3a52]`、HDR2 total `0x39f2fc`、CRC `0xecc1eb5f`、FIT total `0x39f1fc`、kernel@1 data@`0x1f4c`、`KernelB.bin` 3,797,756 B。 |
| **addendum3 B1–B6 关闭** | **B1/B2/B3/B4 关闭（静态+mock；实机待刷后验）；B5 部分关闭（P1 残留）；B6 接受（建议参数化）** | B1 403 处理/`/` 200 ✓；B2 本机 GET `/` ✓；B3 `p==22` ✓（stock A 实测 23/80→stock）；B4 `admin/change-me-wifi`+root 保留（hash/musl/ACL/LuCI 链路 ✓；实机待验）；B5 `wait_any(80,30)` 已加，但**无 HTTP/login 重试、未等 JFFS2 切换完成**（首启 S95done 竞态）；B6 root/admin 口令硬编码（验收脚本可接受；建议环境变量/常量+文档）。 |
| **M2-1 持久 overlay（首启/回退/重叠）** | **PASS（静态闭合；实机待验）** | DTS `rootfs_data` 0x3000000+0x1500000 与 mtd9/mtd10（只读）重叠：mtdpart 允许、对齐无 WARN；fstools 驱动序（fit/partname/ubi 均不匹配→mtd priority 10 > rootdisk 0）→ `/dev/mtdblock11`；首启 tmpfs → S95done `jffs2_switch`（JFFS2 mount + `cp -a /tmp/root/* /rom/overlay` + pivot → `overlayfs:/overlay`）；首启改动（root hash/admin/network/flow offload/whiteouts）随 tmpfs upper 拷入 JFFS2 → 持久；二启 `mount_overlay`→`overlayfs:/overlay`；失败回退 ramoverlay（可用但不持久，每启重跑 99）；`RootfsB.pad` 重刷会覆盖 rootfs_data（0x3000000..0x4500000→FF）→ 清 overlay 重新首启（**需写进文档** N4）。 |
| **M2-2 flow offload（PPE）/hotplug** | **能力成立；AP/桥接模式无效果；文档/验收表述需修正（N5）；hotplug 有 P2 首启竞态** | 内核有真 PPE offload：`CONFIG_NET_AIROHA=y`、`NET_AIROHA_NPU=y`、`airoha_ppe.c` flow_rule/FOE、`airoha_eth.c .ndo_setup_tc`/`TC_SETUP_FT`；DSA user `ndo_setup_tc(TC_SETUP_FT)` 转发到 conduit `eth0`→airoha block；`nft_register_flowtable_ops` 对 `-EOPNOTSUPP` 容忍（AP netdev 无 `net_setup_tc` 不阻塞）；`nft -c` 预期通过→`flags offload` flowtable 应**存在**（devices=lan1..4[+phy*-ap*]）。**但当前拓扑为 AP/桥接，无 L3 forward 流量 → 无 flow/无 PPE 绑定；仅路由/NAT 模式生效**。`30-x3-flowtable` 15s reload 在首启可能与 S95done JFFS2 pivot 重叠+双触发+`fw4.state` 缺失静默失败（P2；后果有限；建议加固）。 |
| **M2-3 noscan** | **改动正确；效果待实测；有 2.4G 干扰风险（已文档化）** | `radio0.noscan='1'`+ch9/HE40；hostapd 语义=禁用 OBSS/40MHz 共存扫描 → 不再自动回退 20MHz；CN 允许 ch9+13（中心 ch11）；风险=邻频干扰/客户端兼容；实测 `iw dev phy0-ap0 info` 40MHz 与客户端速率；回退 `uci set wireless.radio0.noscan='0'`（overlay 持久）。 |
| **刷写/回退/门禁** | **GO** | 当前实测：**stock A 在线**；`preflight` = **16 PASS + 2 预期 FAIL（18 项）**（FAIL=KernelB/RootfsB==stock B，B 为旧 custom `568b3ece…`/`300133fd…`）；`postcheck --mode auto` → `port 23 open -> stock`→`POSTCHECK stock: A slot (原厂 2024)` exit 0；`flash` 本地校验 OK；A 槽保护/尺寸/尾部/strings 通过；B custom 允许覆盖；根 A 回退路径不变。 |
| **"M2 终审 = 无 bug / GO"** | **条件 GO（镜像本身无重建阻塞项）** | 刷前/刷时必须处理：**N1（文档 tclinux_info/HDR2 旧值，P1）**、**N2（`out/说明` "已上机 8/8" 与 M2 未刷矛盾，P2）**、**N4（`flash_plan §8` 仍写"tmpfs overlay 重启不保留" + 重刷清 overlay/勿用 LuCI 刷写页，P2）**、**B5 残留（postcheck 加重试/等 JFFS2，或 runbook 明确"等≥90s+瞬时失败重跑"，P1 建议修）**、**N5（flowtable 预期/AP 模式无效果/热插拔限制写清）**；N6（M2-4 iperf3 / M2-5 thermal 不在 build8，需明确范围）。上述均**不需要重编镜像**（除可选的 hotplug 加固；若为此重建则 shas 变、需重验）。**修完文档 + postcheck 重试后：M2 镜像 GO for flash。** |

### 0.2 关键新发现（需 lead 立即知悉）

1. **N1（P1，文档/摘要数值错误，影响刷后验收比对）**：M2 的 **dtb 由 7,576→7,648 B**（+0x48，增 `rootfs_data` 节点），使 FIT 内 `fdt@1` 变大 → `kernel@1 data` 后移 0x48、FIT/HDR2 total 与 CRC 全变。真实值（`x3_verify_out.py` 实测输出）：
   - `B tclinux_info five: ['0x39f1fc', '0x1f4c', '0x39cf3b', '0xcc', '0x4e3a52']`
   - `KernelB: HDR2 total=0x39f2fc crc=0xecc1eb5f fit_total=0x39f1fc koff=0x1f4c klen=0x39cf3b image=12634080`
   - `KernelB.bin` 3,797,756 B（原 3,797,684）；`KernelB.pad` 5,242,880 `45b80f88…`；`dtb` 7,648 B `53e5131e…`；`Image` 12,634,080 `a7814940…` 未变。
   - 现文档/摘要（`out/说明.txt:13`、`README.md:26,31`、`RE_X3.md:140`、`flash_plan.md:100`、lead 消息）写的 `[0x39f1b4, 0x1f04, …]`、`HDR2 0x39f2b4`、`CRC 0x0213d7d9`、`FIT 0x39f1b4`、`kernel@1 0x1f04` 是 **M1/旧镜像值**（当前 stock A 的 cmdline 恰好打印旧的 B 五元组 `…0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4607d6`，就是旧 B 镜像的；M2 刷后 U-Boot cmdline 应变成 `…,0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52`）。**刷后验收比对 `tclinux_info` 时若按旧文档会误判"异常"**；请同步修文档（§6）并告知 audit-4。
2. **N2（P2）**：`out/说明.txt:16` 仍写"【已上机】20:43 重刷本目录最终镜像 postcheck 8/8…"——**M2 本目录尚未刷**（20:43 是旧 WiFi 镜像），应改"上一版已上机；本 M2 包待刷（刷后补记）"。
3. **N5（P2）**：flow offload 在**当前 AP/桥接拓扑下不产生任何 offload 流量**（无可 offload 的 forward 流）；**flowtable 条目预期是存在的**（devices=lan1..4，AP 加入后含 phy*-ap*；`flags offload`），`flash_plan §7.6 ⑤` "AP/bridge 模式下可能无 flowtable 条目" 表述不准确；"生效"只能在**路由/NAT 模式**验证（`M2_M3_plan §4` 已列）；PPE 硬件 offload 属**有线/路由路径**（WiFi 无 WED/NPU，M3）。
4. **N6（P2，范围）**：M2 计划里的 **M2-4（iperf3 进 rootfs + `x3_bench.py`/`benchmark.md`）与 M2-5（thermal/cpufreq）不在 build8**：manifest 无 `iperf3`；`CONFIG_AIROHA_THERMAL is not set`；`benchmark.md` 标"进行中；M2/M3 待测"。若"用户要求 M2 全部做好"包含 M2-4/5，则**尚未完成**（要么补进镜像/重刷，要么在计划与汇报里明确延后到 M3/可选）。当前 M2 镜像实际交付 = M2-1/2/3 + LuCI/admin + postcheck 13 项。
5. **B5 残留（P1 建议）**：`postcheck` 已 `wait_any([80],30)`，但 `_http` 单发、登录 POST 单发、无 JFFS2 切换等待；首启 JFFS2 切换在 **S95done**（晚于 S50uhttpd）→ 若在切换窗口附近发 HTTP/登录，偶发 403/500/连接重置 → 13/13 偶发 FAIL（重跑即过）。runbook 等 ~90s 可规避；建议再加 ~12 行重试/等待（§3.3）。
6. **`luci-base` 版本戳变化（非功能）**：rootfs4→5 仅 `version.uc`/`header.ut` 由 `0.261230.47579`→`0.261230.49150`（+apk `installed` V、`manifest`/`openwrt-sha256sums` 随之变；`openwrt.config` 未变；其他 LuCI 文件逐字节同）——系 build8 重建 luci-base 生成版本戳，无行为变化；audit-4/文档别当异常（§1.3）。

### 0.3 Go / No-Go

- **M2 镜像（产物/结构/包/rootfs）**：**PASS**。
- **重刷/回退/门禁路径**：**GO**（stock A 在线；preflight 16+2 预期；flash 校验/容量/A 槽保护通过；无 stockB/write-test）。
- **M2 = 可刷（GO）** 条件：
  1. **修 N1 + N2 + N4 + N5/N6 文档**（不重编镜像；`out/说明.txt`、`README.md`、`RE_X3.md`、`flash_plan.md` §7.6/§8、`M2_M3_plan` 相应句）；
  2. **B5：给 postcheck 加 HTTP/login 重试 + JFFS2 就绪等待（or runbook 明确 90s+重跑）**；建议直接加（host 脚本，无重编）；
  3. 用户同意项（§8）按 N4/N5/N6 更新后确认；
  4. （可选，不阻塞）hotplug 加固（需重建 → 若重建则 shas 变、重验）；N6 的 M2-4/5 范围确认。
- 若坚持"无任何 P2 才可刷"：hotplug 加固（N5）+ `wireless` 权限 0600（N8）需重编镜像 → 会改变 `RootfsB`/`KernelB` shas → 重新打包/复核；我认为**非必要**（N5 hotplug 竞态后果有限且可文档化为已知限制；wireless 0700 仅 root 可读、无实际风险）。
- 刷后仍需实机闭环：13/13、Web 登录（admin/change-me-wifi 与 root/f1ber）、双口令改密行为、JFFS2 持久（改设置/重启保留）、overlay/`/proc/mtd`、`iw` 40MHz、flowtable/PPE 路由模式验证（或记录限制）、二次重启、A 槽未动；之后 audit-4 addendum5 + 本报告关闭项复核 + 更新"已上机"文档。

### 0.4 与 audit-4 addendum5（22:03）的交叉核对
| 项 | audit-4 | 本报告（audit-5） | 一致性 |
|---|---|---|---|
| 产物/镜像/打包（shas、HDR2/FIT/rootfs、U-Boot 读窗、78/78） | PASS | PASS（verify_out/check_local_images/rootfs5 解包/`sha256sum -c`） | 一致 |
| **N1 tclinux_info/HDR2/FIT/kernel@1 数值** | **P1-1：实为 `[0x39f1fc,0x1f4c,…]`，文档/lead 值错** | **同（独立用 `x3_verify_out.py`+stock A cmdline 佐证）** | 一致（两审独立发现） |
| `CONFIG_JFFS2_FS=y`/`OVERLAY_FS=y` | 已核 =y | 已核 =y（§3.2） | 一致 |
| rootfs diff / admin 方案 / 登录预填 root / 改密只改 root | PASS + P2-2（预填 root） | PASS + 本报告补 N12（预填 root） | 一致 |
| overlay 首启/二启/回退/重刷清 overlay | PASS；要求写「重刷清 overlay」 | PASS（§3）；N4 要求写入 | 一致 |
| postcheck 13 项 | 基本 PASS；P2-3 缺 overlay/rootfs_data 断言、标签过时、死 except、口令硬编码 | B1/B2/B3 关闭；B5 部分关闭（缺重试/缺 overlay 断言）；B6 接受；同列 N7 | 一致（合并处理） |
| noscan | PASS 静态；真机验证 | 同 | 一致 |
| **flow offload 硬件/PPE 是否生效** | **P2-1：不生效**——理由「flowtable 设备=lan1..4(DSA slave)+phy*-ap*，无 `ndo_setup_tc`、无 indr → `-EOPNOTSUPP`；airoha 的 TC_SETUP_FT 只对自身 GDM netdev，设备里无 eth0；无硬件回调注册」 | **机制判断不同**（§4.1）：DSA 用户口**有** `.ndo_setup_tc = dsa_user_setup_tc`（`net/dsa/user.c:2603`），`TC_SETUP_FT` → `dsa_user_setup_ft_block` → **conduit eth0**（`net/dsa/user.c:1715-1730`）→ `eth0` 的 `ndo_setup_tc = airoha_dev_tc_setup`（`airoha_eth.c:5094`；`AIROHA_HW_FEATURES` 含 `NETIF_F_HW_TC`，`airoha_eth.h:77`）→ `airoha_dev_setup_tc_block` bind 成功；`nf_flow_table_block_setup` 把 `bo->cb_list` splice 进 `flowtable->flow_block.cb_list` → `flow_offload_tuple_add` 会调 `airoha_ppe_setup_tc_block_cb`→`airoha_ppe_flow_offload_replace`（所需 META/CONTROL/BASIC/PORTS/IPv4 键与 nft `nf_flow_offload_rule_alloc` 相容）；→ **PPE 硬件 offload 静态上可在路由/NAT 流上绑定/写 FOE**（`tc_can_offload(eth0)` 亦满足） | **不一致（P2-1 分歧）**：audit-4 的「不生效」结论/前提有误；但**两者一致：AP/桥接模式无 L3 forward → 无 flow/无效果；hw 是否真生效只能路由/NAT 实机验证**（`/sys/kernel/debug/ppe/bind`、`conntrack [OFFLOAD]`、`nft -s`/dmesg、CPU）；文档在实测前只能写「已启用/flowtable+flags 就绪；AP 无效果；PPE 待路由模式验证」，不得写「已生效」，也不宜写死「不生效」 |
| 其他 P2/P3（port_build 旧文、M2_M3_plan:7、flash_plan:3、pack 边界、x3_image_pack 断言余量） | P2-4/P3-1 | 采纳进 §6 N15/N14 | 一致（补入清单） |

> 结论：两审独立得出同一刷前清单（**P1-1 文档数值** + `out/说明` 已上机 + §8 旧 tmpfs/重刷清 overlay + 登录 prefill + postcheck overlay 断言/重试 + flow offload 口径）；**唯一实质分歧是 P2-1 的机制**，建议：① 文档/汇报按「未实测前不声称 hw 生效」处理（AP 模式无效果是硬结论）；② 若要做路由/NAT 实测，按 §4.1/§5.4 F 验证并记录 `nft -s`/`/sys/kernel/debug/ppe/bind`/conntrack/dmesg——**结果出来后再定「PPE 生效」或「仅软件」**；③ 无论哪种，M2 的 AP 用户场景均无性能影响，故**不阻塞刷机**。

---

## 1. M2 产物独立复核

### 1.1 主机实测（22:00–22:20）
| 文件 | 尺寸 | sha256 | 核对 |
|---|---|---|---|
| `out/KernelB.bin` | **3,797,756** (0x39f2fc) | `546c2832a7a47163fa4db916fad996341d0346fc059b3a020e499801c993e613` | ✓ 与 lead 值一致；`[0x39f2fc:]` 为空（bin 到 HDR2 total 止） |
| `out/KernelB.pad` | 5,242,880 | `45b80f8803519701e4423d6674461749cf29e95ce5db5a4609aeca98c4f6c1a0` | ✓；`[0x39f2fc:]` 全 FF ✓ |
| `out/RootfsB.bin` | 5,127,622 (0x4e3dc6) | `e227dd4e367cfa11bef40a6b67603062d5fbd4c5179054f3f4ea13735e60ae57` | ✓ == `RootfsB.pad[:len]`；squashfs 段 sha `30b0a1c9…` |
| `out/RootfsB.pad` | 29,360,128 | `4eb1af1553e9e61b437698b7c17b3a447086406044c233dc21cff870b52aa02c` | ✓；`[0x4e3dc6:]` 全 FF ✓ |
| `out/build/root.squashfs` | 5,126,738 | `30b0a1c91a608ce08903f68fd9b9590364e27ee9a759f8a15fa6477ac8314dda` | ✓；== `KDIR/root.squashfs`；== `RootfsB.bin[0xcc:0xcc+0x4e3a52]` |
| `out/build/Image` | 12,634,080 | `a7814940…` | **未变**；== KDIR/Image |
| `out/build/en7523-sr3101fa.dtb` | **7,648** | `53e5131e1d95e786b4a2333ed98b23e70eafa0cd73ff4820cba1192f29bd05d8` | ✓（M1 7,576 `8bf2d220…`）；`strings` 含 `rootfs_data`/`config`/`KernelB`/`RootfsB*` ✓ |
| `out/flag-A.bin` / `flag-B.bin` | 512/512 | `250e4347…` / `c5f38437…` | 未变（整分区 28c9 / 40e5） |
| `out/SHA256SUMS.txt` | 466 | — | `sha256sum -c` **6/6 OK** |
| `out/build/SHA256SUMS.txt` | 7 项 | — | `sha256sum -c` **7/7 OK**（`manifest 1945a19b…`、`openwrt.config d6c7c832…` 不变、`openwrt-sha256sums 956e0a7b…`、`wireless.x3.conf 43a02a3c…`） |

- `x3_verify_out.py --outdir out --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb` → **RESULT: PASS**；输出见 §0.2 N1（`B tclinux_info five: ['0x39f1fc','0x1f4c','0x39cf3b','0xcc','0x4e3a52']`；`HDR2 total=0x39f2fc crc=0xecc1eb5f fit_total=0x39f1fc koff=0x1f4c klen=0x39cf3b image=12634080`；`RootfsB: total=0x4e3dc6 off_strings=0x4e3bc4 data_off=0xcc data_len=0x4e3a52 bytes_used=5126738`）。
- `check_local_images('out')` 实跑：`{'kern_fit': 3797500, 'kern_len': 3788603, 'rootfs_len': 5126738, 'rootfs_total': 5127622}`；exp `{kernel: 45b80f88…, rootfs: 4eb1af15…}`；HDR2/FIT/CRC/`fit_tail_pad==0x1b4`、Image lzma 解压、load/entry=0x80088000、squashfs xz/256K/bytes_used==len、HDR2 rlen==data_len、`RootfsB` data@0xcc 全过 ✓。
- build8：`/tmp/x3_build8.log` `BUILD8_RC=0`；build8 时间 21:39–21:40；`out/` 21:40；`out/build/wireless.x3.conf`（43a02a3c）== staging == `rootfs5/etc/config/wireless` ✓ 含 `noscan '1'`。
- **rootfs5 解包复核**：`/tmp/audit4/rootfs5`（audit-4 21:45 从 `out/build/root.squashfs` 解包）与构建 staging `root-airoha` `diff -rq --no-dereference` **0 差异** ✓。
- **rootfs4（LuCI 版）→ rootfs5（M2）差异**：仅 9 项：
  1. `etc/config/wireless`：+`option noscan '1'`（rad0）✓；
  2. `etc/hotplug.d/net/30-x3-flowtable` 新增（333 B，**0755**，`sh -n` OK，sha `167e2eade…`）✓；
  3. `etc/uci-defaults/99_x3_setup`（1,605 B，0755；内容 §2.4）✓；
  4. `lib/apk/db/installed`、`lib/apk/db/scripts.tar.gz`、`lib/apk/packages/base-files.{list,conffiles_static}`（base-files 内容变化 + luci-base 版本戳；`base-files.list` 仅 +`/etc/hotplug.d/net/30-x3-flowtable`）✓；
  5. `usr/share/ucode/luci/version.uc`（`0.261230.47579`→`0.261230.49150`）与 `usr/share/ucode/luci/template/header.ut`（`luci.js?v=` 版本串）——仅版本戳，其他 LuCI 文件逐字节同；`manifest`（`luci-base - 0.261230.49150`）/`openwrt-sha256sums.txt` 随之变；`openwrt.config` 未变 ✓（§0.2-6）。
  - **无删除**；`rootfs5` 大小 5,126,738 = 旧 5,126,222 + 516 B（hotplug 333 + 99 增量 + wireless/版本戳/紧凑差异）；inodes/包 141 不变（未加 iperf3）。
- **X3 镜像层**：`RootfsB total 0x4e3dc6`、`data@0xcc len 0x4e3a52`（squashfs 数据止于 `0x2900000+0xcc+0x4e3a52 = 0x2d83b1e`；strings `0x2900000+0x4e3bc4 = 0x2d83bc4`；total 止于 `0x2de3dc6`）——均 **< 0x3000000**（rootfs_data 起点），余量 `0x3000000-0x2de3dc6 = 0x21c23a`（≈2.21 MB）；`x3_image_pack.py:259` 断言 `0xcc+len(sq) <= 0x700000`（squashfs ≤0x6fff34）：现 `0x4e3b1e` ✓（余 0x21c4e2）。
- **U-Boot 侧**：rootfs `filesystem@1`=(0xcc,0x4e3a52)、strings/trailer 全部 <0x3000000；`tclinux_info` B 新值见 N1；`Image` 未变；KernelB HDR2 total 0x39f2fc ≤ 0x500000（mtd7 5MiB）✓；FIT total 0x39f1fc；`dtb` 增长 72B 已反映到 FIT/HDR2/CRC。

### 1.2 DTS（实测 `target/linux/airoha/dts/en7523-sr3101fa.dts` 构建树）
```dts
partition@29000cc { label = "RootfsB_Data"; reg = <0x29000cc 0x1bfff34>; read-only; };
rootfsB { label = "RootfsB"; reg = <0x2900000 0x1c00000>; read-only; };
/* M2: ... rootfs_data ... */
partition@3000000 { label = "rootfs_data"; reg = <0x3000000 0x1500000>; };
partition@4500000 { label = "config"; reg = <0x4500000 0x2b00000>; read-only; };
```
- 0x3000000..0x4500000（21 MiB，168×128K 擦除块，对齐）；其余 mtd0..mtd10 与 A 槽定义与 M1 相同；`config` 0x4500000+0x2b00000 只读（不 attach UBI → 不碰 `/fhconf`/`/fhdata`；A 槽回退后 stock 视图不变）。
- 与 mtd9（0x29000cc..0x4500000，只读）、mtd10（0x2900000..0x4500000，只读）**重叠**：`drivers/mtd/mtdpart.c` 无重叠拒绝逻辑；仅当 `MTD_WRITEABLE` 且起/止非擦除块对齐时强制只读+WARN（mtdpart.c:190-213）；rootfs_data 对齐且可写 → 不触发；mtd9/mtd10 显式 `read-only` → `MTD_WRITEABLE` 清零 → 不 WARN。**与 audit-3 A13 结论一致**。
- 重叠安全：squashfs 读取仅到 bytes_used（0x2d83b1e）；U-Boot 读窗口 ≤0x2de3dc6；rootfs_data 从 0x3000000 起，间隔 2.21 MB；JFFS2 写不会触及 squashfs/字符串/trailer ✓。

### 1.3 结论
**M2 产物 PASS**；唯一"产物相关"的问题是 **N1 文档/摘要数值**（非镜像错误，`x3_verify_out` 已 PASS）。

---

## 2. addendum3 B1–B6 关闭复核

### 2.1 B1（403 处理）——**CLOSED**（静态 + 本地 mock）
- 现码（`x3_flash.py:409-420`）：`_http` 捕获 `urllib.error.HTTPError` 返回 `(e.code, headers_lower, e.read())`；`idx_ok = st1==200 and 'luci' in b1.lower()`；`login_ok = st2==403 and h2.get('x-luci-login-required')=='yes' and ('luci' in b2.lower() or 'luci_username' in b2)`；`c('HTTP 80 LuCI page', idx_ok and login_ok, ...)`。
- 本地 mock（真 HTTP 服务器：`/`→200 含 `LuCI - Lua Configuration Interface`；`/cgi-bin/luci/`→403+`X-LuCI-Login-Required: yes`+含 `luci_username` 的登录页）：`HTTP page check: True | st1 200 st2 403 hdr yes idx_luci True` ✓；且 403 分支下 `_http` 正常读出 body（mock 2000+ 字节）✓。
- 与 LuCI 实际行为一致（上轮源码结论：`dispatcher.uc:1017-1018` 403+header，`http.uc:484,544`，uhttpd `proc.c:209`）✓。
- 残留：**无重试**（见 B5）。

### 2.2 B2（本机 GET `/`）——**CLOSED**
- 现码（`x3_flash.py:423-439`）：`logincmd` 中 `wget -q -O /tmp/_luci_pc.html http://127.0.0.1/ 2>/dev/null; grep -oi luci /tmp/_luci_pc.html 2>/dev/null | head -1; rm -f /tmp/_luci_pc.html`；`c('uhttpd local GET / (index)', 'luci' in o2.lower())`。
- `/` → uhttpd 默认索引 `index.html`（`main.c:205 uh_index_add("index.html")`）→ 200、664B、含 `LuCI - Lua Configuration Interface`；uclient-fetch 对 200 写文件；`grep -oi` 输出 `luci` → `o2` 含 `luci` ✓。mock 逻辑等价验证通过（`grep -oi luci` 对 index 内容命中）✓。
- 清理 `rm -f` ✓；`o2` 中 stderr 的 SSH warning 不含 `luci` ✓。
- 残留：与本机 wget 同在首启竞态窗口（见 B5）。

### 2.3 B3（auto 判定）——**CLOSED**
- 现码（`x3_flash.py:368-378`）：`p = wait_any([22,23,80], 90)`；`if p == 22: mode='openwrt' else: mode='stock'`。
- **设备实测（stock A，22:3x）**：`auto-detect: port 23 open -> stock` → `POSTCHECK stock: A slot (原厂 2024)` → exit 0 ✓（当时 23 因 preflight 后门开启；若 23 关、80 开 → p=80 → stock；stock 无 22）。
- M2 OpenWrt：22 开（S19 dropbear→S20 网络后可达）、80 开（S50 uhttpd）、23 关 → `wait_any` 顺序 22→23→80，p=22 → **openwrt** ✓。`--mode auto` 在 M2 上预期可用；`--mode stock` 在 OpenWrt 上仍不适用（会误走 telnet；文档已要求显式）。
- 无 22 误判风险：stock A/B 均无 22 ✓。

### 2.4 B4（`admin/change-me-wifi` + root 保留）——**CLOSED（静态）；实机待验**
- **`99_x3_setup`（rootfs5 1,605B）**：先设 LAN/dhcp/system/firewall（`flow_offloading='1'`、`flow_offloading_hw='1'`，`uci commit firewall`）；然后：
  ```sh
  if [ -f /etc/config/rpcd ] && ! grep -q "username 'admin'" /etc/config/rpcd 2>/dev/null; then
      cat >> /etc/config/rpcd <<'EOF'
  config login
      option username 'admin'
      option password '$1$x3admin$0eZtEkenXfACKQVtXWgfq1'
      list read '*'
      list write '*'
  EOF
  fi
  ```
  幂等（`grep` 守卫）；root hash 仍 `$1$x3salt$TPw89o9hG3WUDpaSGla/50`、`chmod 600`；rootfs 内 `/etc/config/rpcd` 仍只有 root 段（admin 首启追加）✓。
- **hash 核对**：`crypt('change-me-wifi','$1$x3admin$') == '$1$x3admin$0eZtEkenXfACKQVtXWgfq1'` ✓（host crypt 实算）；`crypt('f1ber@dm!n334450','$1$x3salt$') == '$1$x3salt$TPw89o9hG3WUDpaSGla/50'` ✓。
- **rpcd 登录逻辑（`session.c:820-855, 856-930`）**：`rpc_login_test_password(hash,password)`：非 `$p$` → `crypt_hash = crypt(password, hash)` → 相等 → true；`$p$root` → `getspnam("root")` → 递归 `sp_pwdp`（`$1$…`）→ crypt 比对 ✓。`rpc_login_test_login` 遍历所有 `config login` 段，匹配 `username`；root 段不匹配 admin（继续）→ admin 段匹配 → 返回 admin 段 ✓。故 `ubus call session login '{"username":"admin","password":"change-me-wifi"}'` 应成功 ✓；`root/f1ber` 仍成功 ✓。
- **musl crypt `$1$`**：上轮已核 `crypt_r.c` 支持 md5/sha256/sha512/blowfish；`rpcd` 链接 `-lcrypt`（musl 空 stub，实际 libc）✓。
- **ACL**：admin 段 `read '*'`/`write '*'` → `rpc_login_setup_acls` 对所有 ACL 组 fnmatch `*` 匹配 → 全 `access-group`/scope；`cgi-io` 每次 `session_access(sid, scope, obj, func)` 按 session 授权 → admin 可 upload/download/exec/backup（`luci-base`/`luci-mod-*`/`cgi-io` ACL 均被 `*` 覆盖）✓（静态；实机浏览器/cgi 操作待验）。
- **LuCI 无 passwd 依赖**：`session_retrieve` 直接接受 `username='admin'`（`allowed_users` 空）；`luci` 用 `authuser='admin'` 仅展示/`L.env`；`cgi-io` 走 session ACL；`password.js` `callSetPassword('root', pw)` → rpcd-ucode `luci.setPassword` 执行 `(echo pw; sleep 1; echo pw) | /bin/busybox passwd root`（**只改 root 的 shadow**，与登录者无关；admin 的 `$1$` 不变）✓；`reboot.js` `system.reboot` → procd `system.c`（`system` 对象由 procd 提供，`reboot` 方法 ✓）；`rc` 对象由 rpcd `rc.c` 提供（`rc.list/init`）✓；`luci` 的 `getVersion/getFeatures/getUnixtime/...` 在 `/usr/share/rpcd/ucode/luci`（`rpcd-mod-ucode` 已装，`ucode.so` 加载；`/usr/share/rpcd/ucode/luci` 存在 ✓）。
- **root 保留**：`$p$root`→shadow；`root/f1ber` 登录 LuCI ✓（静态）；改 root 口令（LuCI）→ shadow 更新 → `$p$root` 跟随 → root 新口令、admin 仍 change-me-wifi ✓；**改 root 口令后 `postcheck #10`（硬编码 f1ber）会 FAIL**（见 B6/§6）。
- **文档/安全**：`flash_plan §8` 已写（HTTP 80 明文、admin/change-me-wifi=原厂 Web 口令、root/f1ber 也可、change-me-wifi=WiFi 口令、可停用 admin、LuCI 改 root 只影响 root）✓；`out/说明` Web 登录 admin/change-me-wifi、root/f1ber ✓；README/RE_X3 提 admin ✓。**需补**（§6）：admin 口令怎么改/停用（LuCI 无入口；`uci set rpcd.@login[1]...` 或删段，overlay 持久；或重建镜像）；改 root 后 postcheck 注意；admin 虚拟账户（不在 passwd、不能 SSH）。
- **实机待验**（刷后）：`ubus call session login` admin/change-me-wifi 与 root/f1ber；浏览器 admin/change-me-wifi、root/f1ber 登录；登出；admin 下改 root 口令（`busybox passwd root`）→ root 新口令可登、admin 不变；LuCI 各页（状态/网络/无线/防火墙/系统/包管理/启动项）无 RPC 缺失报错（`rc`/`system`/`luci`/`cgi-*`）；`cgi-exec`/upload/download（包管理/备份）可用。

### 2.5 B5（等 80 + 重试/竞态）——**部分关闭（P1 残留）**
- 已做：`wait_any([80],30)`（`x3_flash.py:411`）→ 解决"uhttpd 未起即请求"；`_http` 捕获 403。
- 未做/风险：
  1. **首启 JFFS2 切换在 S95done**（晚于 S50uhttpd、S80ucitrack）：`preinit` tmpfs overlay 一直用到 S95done；`jffs2_switch` 过程：`mount jffs2 /rom/overlay`→`remount / ro`→`cp -a /tmp/root/* /rom/overlay`→`pivot("/rom","/mnt")`→`fopivot("/overlay","/rom")`→`cp -a /tmp/root/upper/* /`。期间短暂 root 切换/只读窗口；若 `_http`/登录 POST/`#11` 落在该窗口 → 偶发 500/403(非预期)/连接重置/登录失败 → 13/13 偶发 FAIL；`#6` "etc writable" 与 `mount` 输出在此之前为 `overlayfs:/tmp/root`（仍 PASS/可读，但人员核对会困惑）。
  2. **无重试**：`_http` 单发、`#13` `op.open` 单发；失败直接记 FAIL 并 exit 1（无重试/无等待 JFFS2 就绪）。
  3. 首启 JFFS2 挂载/格式化耗时未实测（空 21MB JFFS2 scan + cp；预计 1–5s，可能更久）；S95done 时点估计 boot+4~10s；`postcheck` 若在 "SSH 22 一开" 立即跑（~boot+2–4s）则 HTTP/登录落在窗口内概率不低；**runbook 约 90s 后跑**则已过窗口（安全）。
- 建议（不重编镜像；~12 行）：
  ```python
  # 1) SSH 后等 JFFS2 overlay 就绪（首启 S95done 才切；最多 40s）
  for _ in range(40):
      r = subprocess.run([..., 'root@192.168.1.13', 'grep -q "overlayfs:/overlay" /proc/mounts && echo JFFS2_OK || echo WAIT'], ...)
      if 'JFFS2_OK' in (r.stdout or ''): break
      time.sleep(1)
  # 2) _http 加重试（10 次/1s，捕获 URLError/连接错误）
  # 3) #13 表单登录加重试（3 次；HTTPError 403 不重试=真失败；5xx/timeout 重试）
  ```
  或最低限度：runbook 明确"`flash --reboot` 后等 ≥90s 再 `postcheck`；若 Web/登录项偶发 FAIL 且 `mount` 显示 `/tmp/root`，等 10s 重跑"；并把 `#6` 标签改 "etc writable (overlay)"。
- **（与 audit-4 P2-3 相同）** postcheck 13 项**没有** `rootfs_data`/`jffs2`/`overlayfs:/overlay` 断言：若 `jffs2_switch` 失败留在 tmpfs，13/13 仍全绿 → "持久 overlay"未被验收；建议把"等 `overlayfs:/overlay`"做成断言（`/proc/mtd` 含 rootfs_data、`/proc/mounts` 含 `jffs2`+`overlayfs:/overlay`、无 `/tmp/root`）而非仅等待；至少验收时人工核 `mount`/`df -h /overlay`/`logread`。
- 结论：**B5 = 部分关闭**；若严格"无 bug"则把上述重试+overlay 断言加上（推荐；不改变镜像）；audit-4 P2-3 同此。

### 2.6 B6（口令硬编码）——**接受（验收脚本）；建议参数化 + 文档**
- 现码硬编码 `root/f1ber@dm!n334450`（#10）与 `admin/change-me-wifi`（#12/#13）；作为刷后验收脚本**可接受**（默认口令即验收对象；不落盘明文到设备；SSH 命令含口令会出现在主机进程表/历史——已知，可接受）。
- 建议：`ROOT_PW = os.environ.get('X3_ROOT_PW', 'f1ber@dm!n334450')`、`ADMIN_PW = os.environ.get('X3_ADMIN_PW', 'change-me-wifi')`；`#13` 用 `urlencode` 组 data；注释写明"改口令后需同步/或跳过对应项"；文档：**改 root 口令会使 #10 FAIL（admin 项仍过）→ 验收应在改口令前完成，或改后以 admin 项为准**。
- 小项：`x3_flash.py:452-453` 有**重复 `except Exception`**（后者不可达、引用旧名）→ 删；openwrt 分支 `subprocess.run(timeout=60)` 的 `TimeoutExpired` 未捕获（traceback 退出 1，非假通过）→ 可选捕获；`#6` 标签 "tmpfs overlay" 过时（应 "overlay"）；`#11` 依赖 SSH warning 不含 "luci"（OK）。

### 2.7 13 项逐一核对（静态 + mock）

| # | 检查 | 逻辑 | 静态/本地验证 | 预期（正常 M2） |
|---|---|---|---|---|
| 1 | SSH reachable | `r.returncode==0` | ✓（dropbear/key/authorized_keys 未变） | PASS |
| 2 | cmdline root=mtdblock9 & bootflag=1 | 字符串 | ✓（DTS/U-Boot 未改 root；flag B 写 40e5） | PASS |
| 3 | kernel 6.18 | 字符串 | ✓ | PASS |
| 4 | mtd9 RootfsB_Data present | `/proc/mtd` | ✓（DTS 仍有） | PASS |
| 5 | br-lan 192.168.1.13 | `ip addr`/ifconfig | ✓（99_x3_setup 同前；JFFS2 后同） | PASS |
| 6 | etc writable (label "tmpfs overlay") | `touch /etc/_wtest && rm` | 首启切前 tmpfs✓/切后 JFFS2✓；**标签过时**（P3） | PASS |
| 7 | mtd1ro/mtd2ro = 40e51c… | `out.count(SHA_B)==2` | ✓（flags B；flash 写后） | PASS |
| 8 | mac lan1/gdm = f0:11:22:33:44:50 | `/sys/class/net/*/address` | ✓（与旧镜像同） | PASS |
| 9 | HTTP 80 LuCI page | `/` 200+luci；`/cgi-bin/luci/` 403+header+body | **mock 通过**；源码一致 | PASS（需非 JFFS2 竞态） |
| 10 | LuCI login (ubus root) | `ubus call session login root/f1ber \| grep -o ubus_rpc_session` | 静态✓（$p$root/shadow/$1$/musl）；**若 root 口令被改则 FAIL** | PASS |
| 11 | uhttpd local GET / (index) | wget `http://127.0.0.1/` + grep `-oi luci` | 静态✓（200 index 含 LuCI；-O 写文件）+ mock | PASS |
| 12 | LuCI login (ubus admin/change-me-wifi) | `ubus call session login admin/change-me-wifi` | 静态✓（admin 段 `$1$`→crypt；ACL*；99 追加） | PASS（首启 99 已跑） |
| 13 | LuCI HTTP form login (admin/change-me-wifi) | CookieJar+opener POST `luci_username=admin&luci_password=change-me-wifi`；跟随 302→200；`len>1000` 且 `luci`/`admin` in body | **mock 通过**（POST→302+Set-Cookie→GET 200 len 1710 cookies=1）；错误口令→HTTPError 403→FAIL ✓；`Set-Cookie` path `/cgi-bin/luci/`、IP host cookie 正常发送 ✓；LuCI 登录无 CSRF 要求 ✓ | PASS（需非 JFFS2 竞态） |

- 计数：8 + 1 + 1 + 1 + 1 + 1 = **13** ✓；`ok=all`→`sys.exit(0/1)` ✓；失败分支均为 `c(..., False)` 或异常捕获为 False（不会假通过）✓。
- 13/13 可达条件：M2 正常首启 + 99_x3_setup 已执行（admin 追加/root hash）+ uhttpd/rpcd 起来 + **不在 JFFS2 切换窗口**（B5）。**未见逻辑性必错**（对比上轮 B1/B2 已修）✓。

---

## 3. M2-1 持久 overlay（首启/回退/重叠）——静态闭合

### 3.1 fstools 路径（源码核对）
- `mount_root start`（preinit）：`dataname="rootfs_data"`；`volume_find("rootfs_data")` 按驱动优先级：`fit(30)`→`fit_volume_find("rootfs_data")` 用 `/dev/fitrw`（不存在→NULL）；`partname(25)`→glob `/sys/class/block/<rootdevname("mtdblock9")>/*/uevent`（`rootdevname("/dev/mtdblock9")`→`"mtdblock"` → `/sys/class/block/mtdblock/*` 不存在→NULL）；`ubi(20)`→无 UBI→NULL；**`mtd(10)`→`mtd_find_index("rootfs_data")` 在 `/proc/mtd` 精确匹配 `"rootfs_data"` → mtd11 → `/dev/mtdblock11`** ✓（`rootdisk(0)` 最后，不会抢走；否则 rootdisk 会按 squashfs bytes_used 对齐算到 0x2de4000 的错位置——已排除）；`volume_identify(mtd11)`：首启全 FF→`mtd_volume_identify` 读 4B=0xFFFFFFFF→读 OOB→非 magic→`FS_NONE` → `ramoverlay()`（tmpfs，同旧行为）✓。
- `done()`（**`/etc/init.d/done` START=95，S95done**）：`mount_root done` → `volume_identify` 仍 FS_NONE → `jffs2_switch(v)`：
  - 仅当 `/proc/mounts` 为 `overlayfs:/tmp/root` 时继续（`find_overlay_mount` 返回 0）✓；
  - `type=volume_identify` FS_NONE → `switch2jffs`：`mount(v->blk, "/rom/overlay", "jffs2")`（`/rom`=squashfs 旧根；`/rom/overlay` 为其 /overlay 目录；**`CONFIG_JFFS2_FS=y` 内建已实测确认，见 §3.2**）
  - `cp -a /tmp/root/* /rom/overlay`（JFFS2 支持 mknod/whiteout：`fs/jffs2/dir.c:jffs2_mknod`/`jffs2_whiteout`；overlayfs whiteout=char 0/0 → `cp -a` 可复制；`/tmp/root` 内 `upper/`、`work/`，即首启 tmpfs 上全部改动：`/etc/config/*`、`/etc/shadow`、`/etc/config/rpcd`（admin）、`/etc/uci-defaults` whiteouts 等）✓；
  - `pivot("/rom","/mnt")`（切回 squashfs 根，`/rom/overlay`→`/overlay` JFFS2；`/tmp` 等随移）；`mount_move("/mnt","/tmp/root","")`（旧 overlay 根移到 `/tmp/root`）；`fopivot("/overlay","/rom")` → 最终 `/`=overlayfs:/overlay（upper=/overlay/upper JFFS2，lower=squashfs）、`/overlay`=JFFS2、`/rom`=squashfs；
  - 回到 `jffs2_switch`：`umount2("/tmp/root", MNT_DETACH)`；`handle_whiteout`；`cp -a /tmp/root/upper/* /`（再同步一遍）；`fs_state_set("/overlay", READY)` → 首启完成后即持久 overlay，**首启改动已随 cp 进入 JFFS2** ✓。
- 二次启动：`mount_root start`：`mtd_find_index`→mtd11；`mtd_volume_identify` 读首 4B（JFFS2 cleanmarker/node magic 0x1985）→ `FS_JFFS2` → `mount_overlay`：`mount(mtdblock11,"/tmp/overlay","jffs2")`；`fs_state_get`=READY（`.fs_state` 符号链在 JFFS2 根）；`mount_move("/tmp","","/overlay")`+`fopivot("/overlay","/rom")` → `/`=overlayfs:/overlay ✓；`done()` FS_JFFS2 → `fs_state_set READY`，不再 switch ✓。
- **首启状态**：`/etc/uci-defaults/99_x3_setup` 在 S10boot 被 `uci_apply_defaults` 执行并从 tmpfs upper 删除（whiteout）→ 随 upper 拷入 JFFS2 → 二启 `/etc/uci-defaults` 不含 99 → **不再重复执行**；root hash/admin/network/dhcp/system/flow_offload 持久 ✓。`10_migrate-shadow` 等同样只在首启。
- **失败回退**：若 `jffs2_switch` 失败（JFFS2 mount 失败/`cp` 失败等）→ 返回 -1；系统继续运行在 tmpfs overlay（`overlayfs:/tmp/root`）：首启功能正常（root/admin/network 在 tmpfs、admin 由 99 追加）；重启后 mtd11 仍空 → 仍 ramoverlay → 99 重新执行（squashfs 原始 rpcd + guard）→ 每次可用但不持久；`mount` 见 `/tmp/root`、`/overlay` 非 jffs2、`logread` 有 `failed - mount -t jffs2` 等错误 → 可诊断。**此回退不会导致无网络**（首启仍 tmpfs）。
- **首启断电/半格式化**：若 mtd11 首 4B 为 JFFS2 magic → 二启 `FS_JFFS2` → `mount_overlay`：`fs_state_get` 非 READY（无 `.fs_state`）→ `FS_STATE_UNKNOWN`→`set PENDING` → `overlay_delete(overlay_mp,true)` 清空 → 挂空 JFFS2 overlay → `/etc` 仅 squashfs → 99 重跑 → 配置重建（可自愈）；若首 4B 仍 FF → FS_NONE → ramoverlay → `done()` 再 `jffs2_switch`（`cp` 覆盖）→ 可自愈；若首 4B 是其他/半写 → `FS_NONE`/`DEADCODE` 类似；极端情况（JFFS2 mount 失败）→ 回退 ramoverlay（可用）。**结论：首启断电大概率自愈；最坏=临时 tmpfs/需重刷** ✓。
- `rootfs_data` 与只读分区重叠：见 §1.2；JFFS2 写范围 0x3000000..0x4500000 不碰 squashfs/strings/trailer（余 2.21MB）✓；不碰旧 `config`（0x4500000+）/UBI 卷 ✓；不碰 A 槽 ✓。
- mtd 编号变化：OpenWrt 视图 mtd0..10 同前 + mtd11 rootfs_data + mtd12 config；**flag 写 mtdblock1/2、KernelB mtd7、RootfsB mtd10、A 槽 mtd3/4/5/6 全部不变** → `x3_flash.py`（flag/mtd7/mtd10/readback mtd1ro/2ro/mtd3ro/6ro/7ro/10ro）、`rollback`、`preflight`、`stockB`、`write-test` 的 mtd 引用**不受影响** ✓；`rollback` 的 `sha256sum /dev/mtd1ro /dev/mtd2ro` ✓；`postcheck` 的 `/proc/mtd`/`mtd9 RootfsB_Data`/`mtd1ro` ✓。
- **回退/救援**：`rollback --reboot`（SSH：wget flag-A 250e→写 mtd1/2→28c9→reboot）不依赖 rootfs_data/JFFS2；`fhbootflag set 0` 串口同理；`stockB`/`write-test` 对 custom B 拒绝（M2 亦 custom）✓；**重刷 M2 后 A 槽/回退路径不变**；若 M2 起不来/无网络 → 只能串口/编程器（同旧，§8 已告知）——**但注意**：与 M1 相比，M2 新增"首启 JFFS2 失败→回退 ramoverlay 仍可用"与"断电自愈"，**未新增无法启动路径**（DTS 只加分区，不影响 root=/mtdblock9/前 10 个 mtd/flag）✓。
- **重刷清 overlay**：`flash` 写 `RootfsB.pad` 0x1c00000 字节到 mtd10（0x2900000..0x4500000），覆盖 rootfs_data 0x3000000..0x4500000 为 0xFF → **旧 JFFS2/用户配置/root 口令/admin 全部清空，重新首启**（99 重跑：root 回 f1ber、admin 重追加、network/flow 重设）。刷前如需保留：备份 `/overlay`/`/etc/config` 或记录（LuCI Backup 未适配/未测）；**文档必须写明**（N4）。
- 待核（列入 §7）：`CONFIG_JFFS2_FS` 是否 `=y`（我下一步 grep；若 m 需 `kmod-fs-jffs2` 且首启前不会自动加载 → M2-1 失效）；`CONFIG_OVERLAY_FS=y`。**先在此补查结果**（见下方"补查"）。

### 3.2 补查（内核配置）——**已确认，P0 消除**
`KERNEL/.config` 实测：**`CONFIG_JFFS2_FS=y`**（内建；`System.map` 有 `jffs2_compress` 等符号）、`CONFIG_JFFS2_FS_WRITEBUFFER=y`（NAND 必需）、`CONFIG_JFFS2_FS_XATTR/POSIX_ACL/SECURITY=y`、**`CONFIG_OVERLAY_FS=y`**、`CONFIG_MTD_BLOCK=y`、`CONFIG_MTD_UBI=y`（未 attach UBI，无影响）；无 `fs/jffs2/*.ko`、无模块依赖 → **首启无需 modprobe，`mount -t jffs2` 直接可用** ✓。M2-1 内核侧成立。

### 3.3 待文档化（N4）
1. `flash_plan §8:109` "方案 A 的 rootfs 为只读 squashfs + tmpfs overlay（重启后配置不保留）" → 改为："M2 起 `/etc` 为 JFFS2 持久 overlay（`rootfs_data`，`overlayfs:/overlay`）；若首启 JFFS2 失败则回退 tmpfs（不持久，`mount` 见 `/tmp/root`）；重刷 `RootfsB.pad` 会覆盖 `rootfs_data`（清空配置/root 口令/admin，重新首启）"。
2. 增加："LuCI 改 root 口令只影响 root（admin 仍 change-me-wifi）；admin 的口令/停用不在 LuCI 入口（需改 `/etc/config/rpcd`，overlay 持久）；改 root 口令后 `postcheck` #10 会 FAIL（验收在改口令前做，或改后以 admin 为准）"。
3. 增加："**不要用 LuCI 的『刷写固件』页**：X3 不走 sysupgrade（`platform_check_image` 仅接受 `econet,vgp-42x6v1` → `sysupgrade --test` 拒绝、不会写；`system.validate_firmware_image`/`/sbin/sysupgrade` 存在但 X3 无 `tclinux_slave`/`firmware` 分区）→ 固件刷写只用 `x3_flash.py`；LuCI Backup/Restore 未适配/未验证（恢复可能因 board 检查/布局不适用；重要配置以文本备份）"。
4. 首启等待/自愈：`mount` 首次检查若见 `/tmp/root` → 等 10–30s（S95done）后再看；`logread | grep -iE 'jffs2|overlay|mount_root'`；`/overlay` 为 jffs2；`df -h /overlay`；二启 `logread` 应见 `switching to jffs2 overlay`（M2_M3_plan "见 switch2jffs 一次"措辞修正）。
5. `rootfs_data` 21MB（168×128K）；JFFS2 可用空间 `df` 记入验收；配置很小，足够。
6. `reports/M2_M3_plan` M2-1 验收句 "logread 见 switch2jffs 一次" → 改为 "首启见 `no jffs2 marker found`/`performing overlay whiteout`/`synchronizing overlay`（或 mount_root 相关）；二启见 `switching to jffs2 overlay`"。

---

## 4. M2-2 flow offload / hotplug / M2-3 noscan

### 4.1 机制核对（源码）
- **fw4**（`/usr/share/ucode/fw4.uc`）：`flow_offloading=1` → `resolve_offload_devices`；`flow_offloading_hw=1` → `resolve_hw_offload_devices`：`ubus network.device status` → 对每个 zone 的 `related_physdevs`（= `network.interface` 的 `ifc.device`，lan=`br-lan`）`resolve_lower_devices`（bridge→lower 递归）= **lan1..lan4 + phy0-ap0 + phy1-ap0**（AP 入桥后）→ `nft_try_hw_offload(devices)`：`nft -c 'add table inet fw4-hw-offload-test; add flowtable inet ... {hook ingress priority 0; devices={...}; flags offload;}'`；失败→warn "Hardware flow offloading unavailable, falling back to software offloading" 并 `flow_offloading_hw=false`（软件）；成功→保留 hw。
- **ruleset**（`templates/ruleset.uc:16-31,137-139`）：`flowtable ft { hook ingress priority 0; devices = {...}; counter; [flags offload]; }`；`chain forward { ... meta l4proto { tcp, udp } flow offload @ft; ... }`（规则名是 `flow offload @ft`，**不是** "flow add @ft"；M2_M3_plan 措辞小误）。
- **内核**：`CONFIG_NF_TABLES_INET=y`、`CONFIG_NF_FLOW_TABLE=m`、`CONFIG_NF_FLOW_TABLE_INET=m`、`CONFIG_NFT_FLOW_OFFLOAD=m`、`CONFIG_NFT_FLOW_OFFLOAD` 模块（`kmod-nft-offload`、`kmod-nf-flow` 已装）；`nf_tables_newflowtable` 对 `NFT_FLOWTABLE_HW_OFFLOAD` 无硬件能力检查（`nf_tables_api.c:9085-9160`，仅 mask 检查）；`nft_register_flowtable_ops`（`:8893-8912`）**对 `-EOPNOTSUPP` 容忍**（继续 `nf_register_net_hook`）；`nf_flow_table_offload_setup`（`nf_flow_table_offload.c:1255-1277`）：有 `ndo_setup_tc` → 调它；否则 indr（无 provider→`-EOPNOTSUPP`）。
- **DSA/airoha**：`lan1..lan4`=`net/dsa/user.c` 用户口，`.ndo_setup_tc = dsa_user_setup_tc`；`TC_SETUP_FT` → `dsa_user_setup_ft_block` → **conduit `eth0` 的 `ndo_setup_tc(TC_SETUP_FT)`** → `airoha_dev_tc_setup`（`airoha_eth.c:5076,5094`）→ `airoha_dev_setup_tc_block`（`:4839-4875`）→ FLOW_BLOCK_BIND 挂 block_cb；`CLSFLOWER` 回调 → `airoha_ppe_setup_tc_block_cb`（`airoha_ppe.c:2053`）→ `airoha_ppe_flow_offload_replace`（FOE 写硬件）；`CONFIG_NET_AIROHA=y`、`CONFIG_NET_AIROHA_NPU=y`、`airoha_ppe.c` 编入 ✓。
- **phy0-ap0/phy1-ap0**：mac80211 `.ndo_setup_tc = ieee80211_netdev_setup_tc` → `drv_net_setup_tc`（`driver-ops.h:1696-1713`）→ mt7915/mt76 未设 `net_setup_tc` → **-EOPNOTSUPP** → 被 `nft_register_flowtable_ops` 容忍；软件 ingress hook 仍注册（`nf_register_net_hook`）。
- **结论**：`flow_offloading_hw=1` 时 `nft -c` 预期**通过**（lan1..4 绑到 eth0 block；AP 口容忍）；flowtable 带 `flags offload`，devices=lan1..4(+AP)；**有线/路由转发流可 PPE 硬件 offload**（PPE FOE）；WiFi 流无 WED/NPU（M3）→ 仅可能软件 fastpath；**AP/桥接模式无 forward 流 → 无任何 flow/FOE**。
- **无法在 AP 模式下"证明生效"**：`nft list flowtables` 应显示 `ft`（devices 含 lan1..4，AP 入桥后含 phy*-ap0/1；`flags offload` 若 hw 分支通过）；`chain forward` 含 `flow offload @ft`；但 `conntrack`/flow 计数=0、`/sys/kernel/debug/ppe/bind` 空（无流量）。**验证"生效"需路由/NAT 路径**：临时路由器模式（LAN4 上联改 WAN 角色/PPPoE/或加一个路由子网 + `masq`）→ 客户端穿 X3 转发 → `nft list flowtables`/`nft list ruleset` 计数增长、`/sys/kernel/debug/ppe/bind` 出现条目、`conntrack` 标 `[OFFLOAD]`/IPS_HW_OFFLOAD、CPU 降；或按 `M2_M3_plan §4`。**M2 验收不得声称"AP 模式下 flow offload 已生效"**；可写"已启用/flowtable 已建；实际 offload 仅路由/NAT；AP 模式无效果（设计使然）；PPE 绑定验证见 §4/`M2_M3_plan §4`"。
- 若现场 `logread` 见 "Hardware flow offloading unavailable, falling back to software offloading"：说明 `nft -c` 未过（与静态推断相反）→ 查 `nft -c` 报错/内核 config/模块；此时 flowtable 为软件（无 flags）——仍可接受但需修正文档"hw 不可用"。
- `/sys/kernel/debug`：`/etc/init.d/boot:41` 已挂 debugfs（`CONFIG_DEBUG_FS=y`、`airoha_ppe_debugfs.c`）→ `/sys/kernel/debug/ppe/...` 可用（若 debugfs 挂载成功）✓。

### 4.2 hotplug `30-x3-flowtable` 评审
```sh
[ "$ACTION" = add ] || exit 0
case "$INTERFACE" in phy*-ap*) ;; *) exit 0 ;; esac
( sleep 15; /etc/init.d/firewall reload ) >/dev/null 2>&1 &
exit 0
```
- 语法 `sh -n` ✓；权限 0755 ✓；`/etc/hotplug.d/net/` 于 `net` 子系统事件触发（AP netdev `phy0-ap0`/`phy1-ap0` add ✓）；与 EX530v 同模式（参考实现）✓。
- `/etc/init.d/firewall reload` → `fw4 reload`：`/sbin/fw4` `reload`：`[ ! -f /var/run/fw4.state ] && die`；`rm -f state`；`utpl -S /usr/share/firewall4/main.uc | nft -f`；`flock /var/run/fw4.lock` 串行化；`nft -f` 单事务（`table inet fw4; flush table...`）→ 原子替换规则集，已建连接 conntrack 保留；**无 `/sbin/firewall`**（该命令不存在；脚本用的是 `/etc/init.d/firewall reload` ✓ 正确路径）；`20-firewall`（iface up）也调 `fw4 -q reload`（lan ifup 时）。
- **风险/问题**：
  1. **首启竞态（P2）**：`30-x3-flowtable` 在 AP add（~S19+1s）+15s ≈ boot+16s 触发 `firewall reload`；首启 `S95done` JFFS2 切换可能在 boot+4~12s（若 JFFS2 mount 慢更晚）→ 可能重叠；`fw4 reload` 若在 pivot 窗口失败：state 已被删 → 旧规则集仍在（`nft -f` 事务失败=不变；若失败在 rm state 后 → **后续 `fw4 reload` 全部 die**（state 缺失），直到重启或 `fw4 start/restart`——20-firewall 的 reload 也会 die！）→ **flowtable 停留在 20-firewall 时（AP 尚未入桥/或已入）的版本；若 20-firewall reload 本身也在首启早期失败，则 firewall 停留在 S19 启动的无 flowtable 版本**（S19 时无网络→无 devices→无 flowtable）。后果：**路由模式下无 offload/flowtable 缺 AP 口；AP 模式下无感**；不影响基本联网（LAN input/forward 规则仍在 S19/20 版本；无 WAN 接口；LAN 仍通）；重启可恢复（前提首启已完成，二启无 JFFS2 切换 → 无竞态）。
  2. **双触发**：`phy0-ap0`、`phy1-ap0` 各一个 add → 2 个 `sleep 15` → 2 次 `fw4 reload`（flock 串行；第二次 `[ ! -f state ]` 在第一次完成后 state 已回 → OK）；再加 `20-firewall`（lan ifup）→ 3 次；每次 reload ~0.2–1s（nft 重建）；可接受但浪费；若第一次失败删 state → 第二次 die。
  3. **`fw4 reload` 依赖 state 存在**；若 S19 `fw4 start` 失败（如配置错误）→ 全部 reload 静默失败（输出被丢弃）。
  4. 若 AP 在 15s 内瞬时 add 多次（`wifi reload`/LuCI 保存）→ 多次 reload；无明显危害。
- **建议（可选加固；需重建 rootfs 才生效；不重建则以已知限制+runbook 记录）**：
  ```sh
  [ "$ACTION" = add ] || exit 0
  case "$INTERFACE" in phy*-ap*) ;; *) exit 0 ;; esac
  (
    # 首启等 JFFS2 overlay 就绪（S95done 切完），避免与 pivot 竞态
    for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30; do
      grep -q 'overlayfs:/overlay' /proc/mounts && break; sleep 1
    done
    [ -e /tmp/.x3-ft-reload ] && exit 0; touch /tmp/.x3-ft-reload
    sleep 15
    if [ -f /var/run/fw4.state ]; then /etc/init.d/firewall reload
    else /etc/init.d/firewall restart; fi
    rm -f /tmp/.x3-ft-reload
  ) >/dev/null 2>&1 &
  exit 0
  ```
  （或更简单：`sleep 20` + 单飞 + state/restart 回退；`/etc/init.d/firewall restart` 会先 `print|nft -c` 检查再 stop/start，可恢复 state 缺失。）
- **验收（刷后）**：
  - `uci show firewall | grep flow_offload` → `flow_offloading='1'`、`flow_offloading_hw='1'`；
  - `nft list flowtables`（或 `nft list ruleset | sed -n '/flowtable ft/,/}/p'`）→ `flowtable ft { hook ingress priority 0; devices = { "lan1", "lan2", "lan3", "lan4", "phy0-ap0", "phy1-ap0" }; counter; flags offload; }`（预期；`flags offload` 视 hw 测试；devices 顺序/内容以实际为准）；
  - `nft list ruleset | grep -n 'flow offload @ft'` → `meta l4proto { tcp, udp } flow offload @ft;`；
  - `logread | grep -iE 'flow|offload|firewall|fw4'` → 无 "Hardware flow offloading unavailable"（若有一见 §4.1 末）；`logread | grep -c 'Reloading firewall'`（期望 1–3 次/首启后稳定）；
  - `/sys/kernel/debug/ppe/bind`（AP 模式应空/无 flow；路由模式验证时出现条目；`ls /sys/kernel/debug/ppe/` 确认 debugfs 节点）；
  - 路由/NAT 验证（M2_M3_plan §4 维护窗口）：临时 WAN/路由 → 客户端跑流量 → `nft list flowtables`/`conntrack -L`（`conntrack` 工具未装的话 `cat /proc/net/nf_conntrack | grep OFFLOAD`）/`/sys/kernel/debug/ppe/bind` 计数/CPU 对比；**若未做此验证，文档必须写"仅启用并验证 flowtable 建立；实际 offload 生效未在 AP 模式验证；需路由模式（M2_M3_plan §4）"**。
- **文档修正（N5）**：`flash_plan §7.6 ⑤`、`M2_M3_plan M2-2 验收`（"nft 见 flowtable + `flow offload @ft`"；"AP 模式无转发→无 flow 条目；路由模式验证"；"logread switch2jffs" 见 §3.3-6）；`README/RE_X3` 里"flow offload 默认开"补"仅路由/NAT 生效；AP 桥接无效果"。

### 4.3 noscan（M2-3）
- `radio0`：ch9、`htmode HE40`、`noscan '1'`、country CN；5G 不变（ch153/HE80）。
- hostapd `noscan=1`：禁用 OBSS scan/40MHz 共存机制（`ieee80211n`/`ht40` 相关）→ 不再因邻频自动降到 20MHz；`HE40` 2.4G 在 ch9 → 主 ch9+次 ch13（中心 ch11）；CN 2.4G 1–13 允许（ch13 合法；无 DFS）；此前 M1 实测 2.4G 因 OBSS 回退 20MHz（`flash_exec_log` 20:43 记录 `ch9 20MHz`）→ 本次预期 40MHz。
- 风险：① **2.4G 干扰**：40MHz 占 5–13（40MHz 带宽 ~ ch5..13），与邻居 ch6/11 重叠，可能互相干扰；家中 2.4G 设备多时吞吐未必更好/可能更差；② 客户端兼容：老设备/部分 IoT 对 40MHz 2.4G 兼容性一般（通常可连，可能降速/不稳定）；③ 监管：CN 允许；④ 带机量/稳定性：需实测。
- 验证：`iw dev phy0-ap0 info`（期望 `channel 9 (2452 MHz), width: 40 MHz, center1: 2452?` 实际 40MHz center 2462? 以输出为准）或 `iwconfig`/`iw list`；客户端 `iw dev phy0-ap0 station dump` 速率（HE/HT MCS）；客户端上网/测速；若异常回退 `uci set wireless.radio0.noscan='0'; uci commit wireless; wifi reload`（overlay 持久；或设 `htmode=HE20`）；**LuCI 保存无线设置后确认 `uci get wireless.radio0.noscan` 仍为 1**（若 LuCI 丢弃未知选项则需注意/用 SSH 改）。
- 文档：`README/RE_X3/说明/flash_plan` 已写 noscan；补"风险/回退命令/`iw` 验收"；`out/说明` 已含 noscan/HE40 ✓。

---

## 5. 刷写/回退/门禁与验收（②）

### 5.1 设备现状实测（22:2x–22:4x，只读+后门）
- **stock A 在线**：`cmdline root=/dev/mtdblock5 bootflag=0`；`kernel 4.4.115 2024-04-30`；`bootflag proc = kernel 0 / rootfs 0 / app 0`。
- `preflight --outdir out`（本地新 M2 镜像）→ 本地 `check_local_images` OK：`{'kern_fit': 3797500, 'kern_len': 3788603, 'rootfs_len': 5126738, 'rootfs_total': 5127622}`；`KernelB.pad 45b80f88…`、`RootfsB.pad 4eb1af15…`；**16 PASS + 2 FAIL**：FAIL = `KernelB == stock B`（实为旧 custom `568b3ece…`）、`RootfsB == stock B`（`300133fd…`）；其余（stock A、mtd 名、设备节点、flagA/B=28c9、KernelA/RootfsA stock、bootflag 0/0/0、MemFree 184,476KB ≥150MB、ping host、HTTP 9010）PASS；`PREFLIGHT FAIL`（预期）。**与 flash_plan §7.6 "16 PASS + 2 预期 FAIL（18 项）" 一致**；`flash_plan:94` 旧记录"15 PASS + 2"为历史值（M1 时 preflight 少一项/计数不同），可在文档里注明"当前 18 项 → 16+2"。
- `postcheck --mode auto`（stock A）→ `auto-detect: port 23 open -> stock`（telnet 由 preflight 后门打开）→ `POSTCHECK stock: A slot (原厂 2024)` exit 0 ✓；若 23 关：`wait_any([23,80])`→80 → stock ✓。
- `/proc/cmdline` tclinux_info（stock A）：`…,0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a,0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4607d6`（A 五元组 stock + **旧 B 镜像**五元组）→ 佐证 N1：M2 刷后应为 `…,0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52`（A 五元组不变）。
- 设备未被改写；仅 A 槽 telnet 后门现处于开启（RAM；`enable=0` 或重启关闭）。

### 5.2 flash 可行性（静态+本地）
- `check_local_images` OK（§1.1）；`flash` 只要求 stock A（`cmdline root=/dev/mtdblock5` + A 槽 sha `e4df7f7d/f9891045`）→ 满足；B custom 允许覆盖；下载 `KernelB.pad` 5,242,880 + `RootfsB.pad` 29,360,128（HTTP 9010 服务新文件；`/tmp` 33MB < MemFree 184MB）；写 mtdblock7（5MiB，40 块×128K）/mtdblock10（28MiB，224 块）；读回 mtd7ro/mtd10ro == `45b80f88…`/`4eb1af15…`；flagB→flagA；A 槽复核；reboot。
- **rootfs_data 被覆盖**：`RootfsB.pad` 写入 mtd10 全 28MiB（含 0x3000000..0x4500000 区间 FF）→ 旧 rootfs_data 不存在（旧 B 无该分区，本来也是 RootfsB 尾）→ 新盘首次挂载全 FF → 首启 ramoverlay→JFFS2 ✓。
- 容量/越界：KernelB total 0x39f2fc ≤ 0x500000；RootfsB total 0x4e3dc6 ≤ 0x1c00000；dtb 7,648 在 FIT 内；`write-test` 尾部块（39/223）本次不涉及（且 `write-test` 会因 B custom 拒绝）。
- **flash 失败点/回退**：与之前相同（A 槽全程校验；写后读回比对；失败即 abort 不写 flag；flag 提交点）；若断电：A 槽完好（flag 仍 A 或 B 指向 B，若 B 不完整→ U-Boot 可能进 B 失败；`flagA=B` 提交后 B 半写 → 失败需串口/编程器；风险已在 §8）；重刷可重复（`flash` 幂等：先 ablate? 直接覆写）。
- `rollback`（M2 OpenWrt 上→A）：SSH 分支两阶段（wget 250e 校验→写 mtd1/2→双 28c9→reboot）；M2 与旧镜像同（SSH key/uclient-fetch/mtd1ro/2ro 不变）；A 槽未写 ✓；`--mode auto` 在 stock A：22 关、23 关（重启后）、80 开 → p=80 → stock ✓；若 telnet 已被后门开 → 23 → stock ✓。
- `stockB`/`write-test` 不适用；`preflight` 在回 A 后 16+2（KernelB/RootfsB 旧 custom→仍 2 FAIL；M2 刷后 B=新 custom，同样 2 FAIL）；**不要**在 B 运行中跑 preflight（6 FAIL）。

### 5.3 首启等待与 `postcheck` 13/13
- 预计首启：boot → S10boot(99_x3_setup: root hash/admin/flow/network) → S12rpcd → S19(wpad/dropbear/firewall) → S20network(IP) → S50uhttpd（80）→ S80ucitrack → **S95done（JFFS2 切换）**；主机 `wait_any([22])` 在 S20 后即返回；`wait_any([80],30)` 在 S50 后返回；**JFFS2 切换在 S95done（更晚）** → 见 B5。
- **建议验收时序**：`flash --reboot` → 等 **≥90s**（boot+JFFS2+jffs2_scan/cp）→ `postcheck --mode openwrt`（或 auto）→ 13/13；若 Web/登录项偶发 FAIL：等 10s 重跑，并看 `mount`（应 `overlayfs:/overlay`）/`logread`；若仍失败按 §5.4 排查。**先做 postcheck 再改任何口令**（root/f1ber、admin/change-me-wifi 为默认验收凭据）。
- 若加 B5 重试（建议）：自动等 JFFS2 就绪+重试 → 等 60s 即可；仍建议等 90s 看 `mount` 确认持久 overlay。

### 5.4 验收清单（刷后逐项；建议脚本/记录）
**A. `postcheck --mode auto`（或 openwrt）→ 13/13 PASS、exit 0**；记录输出。
**B. `cmdline` 新值**：`tclinux_info=…,0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52`（A 五元组仍 `0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a`）；HDR2/FIT 与 verify_out 一致。
**C. overlay/持久（M2-1）**：
- `/proc/mtd`：`mtd11: … "rootfs_data"`、`mtd12: … "config"`（0x4500000+0x2b00000）——mtd0..10 同前；
- `mount | grep -E 'overlay|/rom|/overlay'`：`overlayfs:/overlay on / type overlay ...`、`/dev/mtdblock11 on /overlay type jffs2`、`/dev/root on /rom type squashfs`、**不应有 `/tmp/root`**；
- `df -h /overlay`（jffs2，总 ~21M，可用按实际记）；`logread | grep -iE 'jffs2|overlay|mount_root'`（首启 marker/overlay 信息；二启 `switching to jffs2 overlay`）；
- `touch /etc/_p; sync; reboot` → 重启后 `/etc/_p` 仍在；`uci set system.@system[0].hostname=x3t; uci commit system` → 重启后 hostname 保留；LuCI 改一个设置（如系统→主机名/无线 SSID）保存 → 重启保留；root 口令（LuCI 改）→ 重启后新口令仍有效、admin 仍 change-me-wifi（**注意 postcheck #10 之后会 FAIL root 项**，改前先记录 postcheck 13/13；或改后用 admin 验收）；
- `grep -c "username 'admin'" /etc/config/rpcd` == **1**（不重复）；`uci show rpcd | grep -c '=login'` == 2；`/etc/uci-defaults/` 不含 99_x3_setup（`ls /etc/uci-defaults` 应空或仅新文件）；`/etc/shadow` root=`$1$x3salt$…`（未改时）；`/etc/config/wireless` 来自 squashfs（sha `43a02a3c…`，若未改）；`/etc/config/firewall` 含 `flow_offloading='1'`/`flow_offloading_hw='1'`。
**D. Web（B4/B1/B2）**：
- `curl -sI http://192.168.1.13/` → 200；`curl -sI http://192.168.1.13/cgi-bin/luci/` → **403 + `X-LuCI-Login-Required: yes`**（正常）；
- 浏览器 `http://192.168.1.13/` → 登录页（中文；若英文检查 Accept-Language）；`admin`/`change-me-wifi` 登录 → 200 管理页（概览/状态/网络/无线/防火墙/系统/包管理/启动项）；登出；`root`/`f1ber@dm!n334450` 登录 → 200；错误口令 → 回登录页（提示）；
- `curl -c /tmp/c -o /dev/null -w '%{http_code} %{redirect_url}\n' --data 'luci_username=admin&luci_password=change-me-wifi' http://192.168.1.13/cgi-bin/luci/` → `302 .../cgi-bin/luci/`；`curl -b /tmp/c -o /tmp/ov.html -w '%{http_code}\n' http://192.168.1.13/cgi-bin/luci/` → 200；`grep -o 'LuCI\|admin' /tmp/ov.html | head`；
- `ubus call session login '{"username":"admin","password":"change-me-wifi"}'`、`…root/f1ber…` → 均含 `ubus_rpc_session`；
- LuCI 改 root 口令（系统→管理权/Router Password）→ `passwd root` 生效（`ubus` root 新口令；admin 仍 change-me-wifi）；记入已知（postcheck root 项）。
- **不要**在 LuCI 点"刷写固件"（应被拒：upload 后 `The uploaded image file does not contain a supported format`/校验失败——记实际输出；确认未写 flash：`mtd7ro/mtd10ro` 不变）；Backup 可试（记录），Restore 非验收项。
**E. WiFi（M2-3）**：`iw dev` 两个 AP 起、SSID/MAC 同前；`iw dev phy0-ap0 info` → ch9/HE40、**width 40 MHz**（记录实际；若 20MHz 记录并按 §4.3 回退/排查）；5G ch153/HE80、80MHz；客户端连接/上网/`station dump` 速率记录；`br-lan` 端口含 lan1..4+phy0-ap0+phy1-ap0；重启后 AP 自动起、客户端自动重连。
**F. flow offload（M2-2）**：`uci show firewall | grep flow_offload` = 1/1；`nft list flowtables`/`nft list ruleset` 记录 `flowtable ft`（devices、`flags offload`、counter 0）；`flow offload @ft` 规则；`logread | grep -iE 'flow|offload|Hardware'`；`ls /sys/kernel/debug/ppe/`、`cat /sys/kernel/debug/ppe/bind`（AP 模式预期空/无 flow）；**记录"AP 模式无转发流量→无 offload；PPE 生效待路由模式验证（M2_M3_plan §4）"**；路由模式可选维护窗口（明确风险/用户同意）：验证 `conntrack OFFLOAD`/FOE/CPU。
**G. 回退/A 槽**：`sha256sum /dev/mtd3ro /dev/mtd6ro` = `e4df7f7d…`/`f9891045…`；`mtd1ro/2ro`=40e5…；`mtd7ro/mtd10ro`=`45b80f88…`/`4eb1af15…`；`rollback` 可在需要时（SSH）回 A；回 A 后 `postcheck --mode auto`→stock A；`preflight` 16+2（M2 B 自定义→2 FAIL 预期）；若最终留在 B（用户要 OpenWrt）→ 回 B 用 `flash --reboot` 重刷 M2（**会清 overlay**；若已改配置/口令先备份）。
**H. 二次重启**：`sync; reboot` → 等 90s → `postcheck --mode auto`=13/13；Web 登录（admin/change-me-wifi 仍有效；若改过 root 则用新 root 或仅验 admin）；WiFi/SSID/客户端；`/etc/_p` 等持久标记；`mount` overlay；`tclinux_info` 仍新五元组；`logread` 二启 `switching to jffs2 overlay`、无重复 99；A 槽 sha 不变；`df /overlay`。
**I. 记录**：`flash_exec_log.md` 补 M2 执行记录（时间/命令/输出/实际值/异常）；`audit_4_addendum5` + 本报告关闭项复核；更新 `out/说明.txt` "已上机"、README/RE_X3 状态、"M2 已完成/待 M3"。

### 5.5 失败/回退表（补充）
| 现象 | 判断 | 处理 |
|---|---|---|
| `postcheck` 的 Web/登录偶发 FAIL；`mount` 显示 `/tmp/root` 或未 `overlayfs:/overlay` | 首启 JFFS2 切换未完成/失败 | 等 10s 重跑；`logread` 看 `failed - mount -t jffs2`/`cmdline`；若持续（二启仍 `/tmp/root`）→ JFFS2 未生效（查 `CONFIG_JFFS2_FS`/`rootfs_data` 识别）；可重刷（清 overlay 重来） |
| 二启后配置/口令丢、`/etc/uci-defaults/99_x3_setup` 又出现、`grep -c admin` 仍 1 但设置回默认 | 二启走了 ramoverlay（JFFS2 未挂）或首启未切 | `mount`/`logread`；重刷；若 `CONFIG_JFFS2_FS=m `→ 需修内核（P0，见 §7 补查） |
| `logread` "Hardware flow offloading unavailable, falling back to software offloading" | `nft -c` 未过（与静态预期相反） | 记录；软件 flowtable 仍工作（路由模式）；查 `nft -c` 报错；文档改"软件 offload，PPE 未启用" |
| `nft list flowtables` 无 `ft` | devices 为空/fw4 reload 失败/state 缺失 | `ls /var/run/fw4.state`、`logread`、`fw4 -q print | head`；`/etc/init.d/firewall restart`；重刷/重启后再看；AP 模式无影响 |
| 2.4G 仍 20MHz 或客户端不稳 | noscan 未生效/LuCI 保存丢选项/客户端兼容 | `iw dev phy0-ap0 info`、`uci get wireless.radio0.noscan`；回退 `noscan=0` 或 `HE20`；`wifi reload` |
| 登录 403/密码错（默认口令） | 99 未跑/overlay 旧/口令被改/admin 追加失败 | `grep admin /etc/config/rpcd`；`/etc/shadow` root hash；重刷或 SSH（key 仍可 login！`ssh -i /tmp/x3_ssh_key` 不依赖口令）修复/改口令 |
| SSH key 仍可登（不依赖 root 口令/密码） | dropbear + authorized_keys（squashfs/overlay 保留） | 密钥登录始终可用（只要网络起）；改坏 root 口令也能 SSH 修复 |
| M2 起不来/无网络 | 同旧风险 | 串口/编程器；A 槽未动，可改 flag 回 A（`fhbootflag set 0`）/重刷；无自动回退（§8 已告知） |

---

## 6. 文档/一致性修正清单（N1–N10，精确项）

| # | 级别 | 文件:行 | 现状 | 改为 |
|---|---|---|---|---|
| N1 | **P1** | `out/说明.txt:13`；`README.md:26,31`；`RE_X3.md:140`；`flash_plan.md:100` | `tclinux_info [0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4e3a52]`；`HDR2 total 0x39f2b4`、`CRC 0x0213d7d9`、`FIT total 0x39f1b4`、`kernel@1 data@0x1f04` | **`tclinux_info [0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52]`**；**`HDR2 total 0x39f2fc`、`CRC 0xecc1eb5f`、`FIT total 0x39f1fc`、`kernel@1 data@0x1f4c`**；`KernelB.bin` 3,797,756 B；注明"原因：dtb 7,576→7,648B（+0x48）使 fdt@1 增大、kernel@1 后移 0x48"；刷后 cmdline 期望新五元组（A 五元组不变）；lead 摘要/audit-4 同步 |
| N2 | P2 | `out/说明.txt:16` | "【已上机】20:43 重刷本目录最终镜像 postcheck 8/8…" | "【已上机】**上一版 WiFi 镜像**（20:43；`568b3ece…`/`300133fd…`）；**本 M2 包（`45b80f88…`/`4eb1af15…`）尚未刷入**；刷后补记（13/13、持久/Web/WiFi 实测）" |
| N3 | P2 | `RE_X3.md:145` | 称 `audit_4_addendum5`、`audit_5_addendum4` 已有 | 两文件现已落盘（`audit_4_addendum5.md` 22:03；`audit_5_addendum4.md` 本文件）；`RE_X3:145` 保持即可；audit-4 的 P2-1 与本报告 §0.4 分歧按「实机裁决」写；其余 audit-4 P2 项并入 N12–N15 |
| N4 | P2 | `flash_plan.md:109`（§8） | "方案 A 的 rootfs 为只读 squashfs + tmpfs overlay（重启后配置不保留）" | 改为 M2 持久 JFFS2（`rootfs_data`/`overlayfs:/overlay`）；失败回退 ramoverlay（不持久、`mount` 见 `/tmp/root`）；**重刷 `RootfsB.pad` 覆盖 0x3000000..0x4500000 → 清空 overlay/root 回 f1ber/admin 重追加/用户配置丢（刷前备份）**；首启等 90s/`mount` 核验；`rootfs_data` 21MB |
| N5 | P2 | `flash_plan.md:103`（§7.6 ⑤）；`M2_M3_plan` M2-2 验收；README/RE_X3 "flow offload 默认开" | "AP/bridge 模式下可能无 flowtable 条目"；"nft 见 flowtable + flow add @ft" | 预期 **`flowtable ft` 存在**（devices lan1..4[+phy*-ap*]、`flags offload`、counter 0）、`chain forward` 有 `meta l4proto { tcp, udp } flow offload @ft`；**AP/桥接无转发→无 flow/无 PPE 绑定→无效果**；PPE 硬件 offload 仅路由/NAT（`M2_M3_plan §4` 验证）；**不得声称 AP 模式已生效**；hotplug 首启竞态/`fw4.state` 回退/双 reload 记为已知限制（若加固见 §4.2）；`/sys/kernel/debug/ppe/bind` 验收；M2_M3_plan "logread 见 switch2jffs 一次" → 实际消息（§3.3-6） |
| N6 | P2（范围） | `M2_M3_plan.md` §1 M2-4/M2-5；`benchmark.md`；README M2 行 | M2-4（iperf3 进镜像+bench）、M2-5（thermal/cpufreq）列在 M2；manifest 无 iperf3、`CONFIG_AIROHA_THERMAL is not set`；benchmark "进行中；M2 待测" | 明确：**build8 仅含 M2-1/2/3（+LuCI/admin/postcheck）**；M2-4 的 iperf3 未入镜像（benchmark 需 /tmp 拷贝或 M3 内置）、M2-5 thermal/cpufreq 未启/未评估；要么本轮补做（需重建+重刷 → 新 shas），要么在计划/汇报中标注"延后/可选/M3"并告知用户（"M2 全部做好"是否含 M2-4/5 需用户/lead 定） |
| N7 | P3 | `x3_flash.py:409,448,452-453` | `#6` 标签 "tmpfs overlay"；`operator` 空 `except`；SSH `timeout=60` 未捕获；`#10` 用 `o2` 同时装 root token 与 local GET | 标签 "etc writable (overlay)"/或加 `overlay_type`；删重复 except；捕获 TimeoutExpired；口令常量化/`urlencode`；小改不影响 13 项 |
| N8 | P3 | rootfs5 `etc/config/wireless` mode `-rwx------`；`99_x3_setup` 注释 "OpenWrt M1" | 0700；注释旧 | 0600（与其它 config 一致；重建时改）；注释 "M2"（低） |
| N9 | P2（安全/用户） | `flash_plan §8`、`out/说明`、README/RE_X3 | 未提 LuCI 固件刷写页/备份恢复限制 | 加："**不要用 LuCI『刷写固件』**（X3 无 `tclinux_slave`/不走 sysupgrade；`platform_check_image` 仅 `econet,vgp-42x6v1` → 拒绝；不会写 flash；固件刷写只用 `x3_flash.py`）；LuCI Backup/Restore 未适配/未验证；『Router Password』只改 **root** 口令（admin change-me-wifi 不变）；改 admin 口令/停用需 SSH 编辑 `/etc/config/rpcd`（overlay 持久）或重建；改 root 后 postcheck #10 会 FAIL（验收在改口令前做）" |
| N10 | P2 | `flash_plan.md:94`；`RE_X3.md:149`；`README.md` §5/§6 状态 | "preflight 重刷前 15 PASS+2"（旧）；"当前 X3 = OpenWrt 在 B 槽运行"（旧）；"已上机 8/8/11/11" | 当前：**设备 = 原厂 A 槽**；M2 未刷；`preflight` = 16 PASS+2 FAIL（18 项；M2 已实测）；历史 15+2 注为旧版；刷后更新状态/执行记录（`flash_exec_log` 追加 M2：build8、rollback 21:33、flash、postcheck 13/13、Web、持久、WiFi、二次重启、实际值/异常） |
| N11 | P3 | `x3_flash.py` 顶部 docstring；`write_test` docstring | 未列 13 项/新增检查；`write_test` 旧 total 0x438eac/0x19befe6 | 补 postcheck 说明/auto 规则；低 |
| N12 | **P2（UX）** | `out/说明.txt:14`、`flash_plan §7.6`、`README/RE_X3` 的 Web 登录说明；`sysauth.ut`/`dispatcher.uc` | 登录页**用户名预填 `root`**（`scope.duser='root'`，`<input name="luci_username" value="{{ duser }}">`）；写「`admin`/change-me-wifi」若用户只输口令 change-me-wifi 会以 `root` 登录失败 | 文档/§7.6 明确写：**用户名 `admin`、口令 `change-me-wifi`（先把预填的 root 改成 admin）**；或 `root`+`f1ber@dm!n334450`；「Router Password」页只改 root（不改 admin）；admin 口令/停用需 SSH 改 `/etc/config/rpcd`（`uci del rpcd.@login[1]` 或改 password；overlay 持久）；改 root 口令后 postcheck #10 会 FAIL（验收在改前做） |
| N13 | **P2** | `x3_flash.py` postcheck | 无 `rootfs_data`/`jffs2`/`overlayfs:/overlay` 断言 → 若首启 `jffs2_switch` 失败留在 tmpfs，13/13 仍可全绿（「持久 overlay」未被验收） | B5 建议的「等 `overlayfs:/overlay`」同时作为断言：`/proc/mtd` 含 `rootfs_data`、`/proc/mounts` 含 `overlayfs:/overlay` 与 `jffs2`、无 `/tmp/root`（可加为第 14/15 项或并入 #6）；至少加等待+在输出里打印 `mount`/`/proc/mtd` 并要求人工核（audit-4 P2-3 同） |
| N14 | P3 | `x3_image_pack.py` 边界（audit-4 P3-1） | 断言仅限 `0xcc+len(sq) ≤ 0x700000`；而 RootfsB 总长 = `align4(0xcc+len)+0x2a6`，极端时 total 可越入 rootfs_data ≤0x2a6 B | 收紧为 `align4(0xcc+len) ≤ 0x6ffd5a`（等价 `len(sq) ≤ 0x6ffc8c`）；当前余量 2.1MB 远未触及（低） |
| N15 | P2（文档） | `port_build.md:26/27/37/57`（仍 12 分区/mtd11=config/tmpfs/方案 C 旧文）；`M2_M3_plan.md:7`（称 B 槽=LuCI 草案，实际=旧 WiFi 版 `568b3ece/300133fd`）；`flash_plan.md:3`（「当前 X3=OpenWrt 在 B 槽运行」与 §7.6/README:4「stock A」矛盾）；`flash_exec_log.md` 无 M2 | 按现状改写：当前设备=**stock A**；B 槽=旧 WiFi 版；M2 待刷；`port_build` 更新 M2 分区（mtd11=rootfs_data、mtd12=config、JFFS2 持久、141 包/无 iperf3/thermal 未启）；`M2_M3_plan` 加 M2 进度注（M2-1/2/3 已入 build8；M2-4/5 未做） |

---

## 7. 未核/残余风险 + 补查

### 7.1 补查（P0 风险）：`CONFIG_JFFS2_FS` / `CONFIG_OVERLAY_FS` —— **已确认 =y，P0 消除**
> 实测 `KERNEL/.config`：`CONFIG_JFFS2_FS=y`（内建）、`CONFIG_JFFS2_FS_WRITEBUFFER=y`（NAND）、`CONFIG_OVERLAY_FS=y`、`CONFIG_MTD_BLOCK=y`；`System.map` 有 jffs2 符号；无 jffs2/overlayfs 模块、rootfs 无 `kmod-fs-jffs2` 依赖 → 首启 `mount -t jffs2` 可用，M2-1 不依赖 modprobe。**（若将来改内核配置为 `=m` 且未装模块，则 M2-1 会静默退化为 tmpfs——加此回归注意。）**

### 7.2 未核/须刷后实测
1. 新镜像真机首启（uhttpd/LuCI/rpcd/ubus/admin/root hash/network）、13/13 实跑、首启 JFFS2 耗时与 `mount`/`logread` 实际输出、二启行为。
2. `admin/change-me-wifi` 全链路：ubus、HTTP 表单、浏览器各页、logout、改 root 口令（`busybox passwd`）、`cgi-exec`/upload/download/backup、`rc`/`system`/`luci` RPC。
3. 持久性：`touch`/`uci`/LuCI 改设置重启保留；`/etc/config/rpcd` 不重复；`/etc/uci-defaults` 不再执行；overlay 可用空间；断电/半格式化自愈（不作常规验收）。
4. flow offload：`nft list flowtables` 实际（含 `flags offload`？）、`logread` 是否 "Hardware flow offloading unavailable"、`/sys/kernel/debug/ppe/*`；**路由/NAT 模式下 PPE 实际生效/CPU/吞吐**（M2_M3_plan §4 维护窗口；未做则只能写"已启用/未在 AP 模式验证"）。
5. noscan：`iw dev` 40MHz 实际、客户端速率/稳定性/兼容；LuCI 保存无线后 `noscan` 是否保留。
6. LuCI"刷写固件"页拒绝行为（确认不写 flash）；Backup/Restore 实际。
7. 回退：`rollback` 从 M2 OpenWrt（SSH）→A；A→再 flash（会清 overlay）路径；M2 异常时恢复。
8. audit-4 M2 审核已落盘（`audit_4_addendum5.md` 22:03）；两审交叉见 §0.4；**P2-1 flow offload 机制分歧**待路由/NAT 实测或后续源码复核裁决（AP 模式无效果双方一致）；audit-4 的 `final_check5.py`（78/78）未由我运行（独立校验已做：verify_out/check_local_images/rootfs5 解包/sha256sum/pack 断言）；`m3_port_notes.md` 不在本轮。
9. `x3_verify_out.py`/`check_local_images` 与 `tclinux_info` 的对应：`tclinux_info` 第一项=FIT total（0x39f1fc）、第二项=kernel@1 data offset（0x1f4c）、第三项=lzma len、第四项=rootfs off（0xcc）、第五项=rootfs len；`HDR2 total=FIT total+0x100`；与 M1/stock 规律一致（stock：0x438dac/0x209c→HDR2 0x438eac；M1：0x39f1b4/0x1f04→HDR2 0x39f2b4）✓。
10. 我未运行 `preflight`/`postcheck` 之外的设备写；`enable_telnet` 后门已开（RAM）；未关闭（可 `enable=0` 或重启；stock A 重启后默认关）。
11. `audit_4_addendum4` 是 LuCI 版审核（21:28）；M2 的独立审核 = `audit_4_addendum5`（待落盘）+ 本文件；两者的交集/差异以落盘为准。
12. `benchmark.md`/`m3_port_notes.md` 未审（不属 M2 镜像交付；仅记录）。
13. `rootfs5` 我已核 == staging；`rootfs4`（LuCI）与 `rootfs5` 差异已列；`audit-4` 的 `final_check5.py` 未由我运行（等 audit-4 落盘后比对）。
14. `postcheck` 的 `#1` SSH 命令内 `sha256sum /dev/mtd1ro/2ro` 等对 M2 同旧 ✓；`#2` cmdline `bootflag=1` ✓；`#6` 标签；`#8` MAC（lan1? `f0:11:22:33:44:50`）与旧镜像相同（M1 已过）——但注意 M1 的 `mac lan1/gdm` 在 M2 上仍成立（MAC 硬编码/phy 相同）✓。
15. 我未验证 `rootfs_data` 的 JFFS2 实际擦除/写入（只读设备为 A 槽；M2 未刷）；依赖源码+标准 OpenWrt 机制。

---

## 8. 结论/建议（给 lead）

1. **M2 镜像本身（产物/结构/分区/overlay 静态/flowtable/noscan/admin）**：独立复核 **PASS**；没有发现需要重编镜像的功能性阻塞项（`CONFIG_JFFS2_FS=y`/`OVERLAY_FS=y` 已实测确认，§3.2/§7.1）。
2. **B1–B4 关闭**；**B5 部分关闭**（建议加 ~12 行重试/等 JFFS2）；**B6 接受**（建议参数化）；B1/B2/B3 的实机验证在刷后 13/13 中闭环。
3. **刷前必修（文档，不重编）**：**N1**（tclinux_info/HDR2/FIT/kernel@1 真值——务必改，否则刷后 cmdline 对不上文档）、**N2**（说明"已上机"）、**N4**（§8 tmpfs 旧句 + 重刷清 overlay + LuCI 刷写页/改密说明）、**N5**（flowtable/AP 模式/路由验证/热插拔限制）、**N6**（M2-4/5 范围）；`RE_X3:145` 待 audit-4 addendum5 落盘后修。
4. **B5 建议**：`postcheck` 加"等 `overlayfs:/overlay`（≤40s）+ `_http` 重试 + 登录 3 次重试"；runbook 写明"等 ≥90s；Web 项偶发 FAIL 先看 `mount`/重跑"。
5. **hotplug 加固**：P2 已知限制可接受（AP 模式无影响；路由模式若首启 reload 失败则需重启/手动 reload 才有完整 AP flowtable）；若本轮不重建，请把"首启后 `nft list flowtables` 若缺 phy*-ap* → `fw4 reload`/重启"写进验收/已知限制；若重建，一并加固并重验 shas（则 N1 等文档需再更新）。
6. **推荐执行序**（在修 §6 文档 + B5 可选重试后）：
   - 用户确认 §8（含 N4/N5/N6 新知情项）→ `flash --reboot`（当前 stock A，直接 `flash`；**勿** preflight 全 PASS/stockB/write-test）→ 等 ≥90s → `postcheck --mode openwrt`（或 auto）**13/13** → 按 §5.4 验收（A–I）→ 记录 `flash_exec_log` → audit-4 addendum5/本报告复核 → 更新"已上机"与状态文档 → 之后 M3。
   - 若最终还要回 A：`rollback --reboot`（SSH；250e→28c9）→ stock A；`preflight` 16+2 预期；再刷 M2 用 `flash --reboot`（清 overlay）。
7. **N6 需 lead 明确**：M2-4（iperf3+bench）/M2-5（thermal/cpufreq）不在 build8；若用户"全部做好"含它们，则当前 M2 尚未完整——需补做（重建+重刷）或明确延后至 M3（并在 plan/汇报中标注）。
8. **与 audit-4 addendum5 的合并处理**：两审刷前清单一致项（P1-1 数值、说明已上机、§8 旧 tmpfs/重刷清 overlay、登录 prefill root、postcheck overlay 断言/重试、flow offload 口径、port_build/M2_M3_plan 旧文）按 §6 N1/N2/N4/N5/N12/N13/N15 一次改完；**唯一分歧 P2-1（PPE 硬件路径是否生效）** 不作为刷机阻塞：文档/汇报先写「已启用/flowtable+flags 就绪；AP 模式无效果；PPE 是否生效待路由/NAT 实测」（不声称已生效、不写死失效），并在路由/NAT 维护窗口实测后由双审裁决（我的静态判断：DSA FT→conduit eth0→airoha block→`airoha_ppe_flow_offload_replace` 链路成立，倾向「可能生效」；audit-4 判「不生效」——以实机为准）。

---

### 状态声明
- 本轮只读：设备（stock A）仅 `preflight`（会开 telnet 后门 + `touch /etc/_wtest` 即删，无持久改动）、`postcheck --mode auto`（`enable_telnet` 已开→telnet 根 shell 只读命令）、RootShell 只读查询；**未写 flash/flag/mtdblock、未 reboot、未改配置、未上传/下载镜像、未用 REA MCP、未改任何既有文件**（仅新增本文件）。主机侧 mock 仅本地临时 server。
- 设备最终状态：**原厂 A 槽在线**（`root=/dev/mtdblock5 bootflag=0`；kernel 4.4.115 2024-04-30）；flagA/flagB=`28c9…`（双 A）；mtd3ro/mtd6ro=`e4df7f7d…`/`f9891045…`（stock）；mtd7ro/mtd10ro=`568b3ece…`/`300133fd…`（旧 B custom）；B 槽未被本次触碰；**A 槽 telnet 后门当前开启（RAM；`enable=0` 或重启关闭）**。
- 主机：未改 `out/`、`out/build/`、`/tmp/audit4`、构建树；未运行 `final_check5.py`（audit-4 所有）；未改 `/tmp/x3-ref`。

**附：补查结果（22:55 实测 `KERNEL/.config` / `System.map`）**：
- `CONFIG_JFFS2_FS=y`（内建；`System.map` 有 `jffs2_selected_compress`/`jffs2_compress`/`jffs2_decompress` 等；无 `fs/jffs2/*.ko`）
- `CONFIG_JFFS2_FS_WRITEBUFFER=y`（NAND writebuffer 必需）、`CONFIG_JFFS2_FS_XATTR=y`、`CONFIG_JFFS2_FS_POSIX_ACL=y`、`CONFIG_JFFS2_FS_SECURITY=y`、`CONFIG_JFFS2_FS_DEBUG=0`
- `CONFIG_OVERLAY_FS=y`；`CONFIG_MTD_BLOCK=y`；`CONFIG_MTD_UBI=y`（未 attach UBI；不影响）
- 结论：**M2-1 内核侧成立（P0 消除）**；回归注意：若日后 `JFFS2_FS` 改 `=m` 且未装模块，M2-1 会静默退化 ramoverlay。
