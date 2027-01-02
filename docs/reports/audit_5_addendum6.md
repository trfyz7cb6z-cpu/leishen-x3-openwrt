# audit_5 增补 6（M3 刷写/门禁/验收/基准/回退独立审核）

> 审核员：audit-5（独立，不参与实现）。时间：2026-12-31 00:26–01:35（Asia/Shanghai）。
> 范围：`x3-owrt/out/`（M3，00:15–00:16 打包；`out/build/` 10 项；M2 备份 `out-m2-20261230/`）、`out/说明.txt`、`out/README-M3.txt`、`out/{build,verify,pack}.log`、`out/npu-firmware-source.txt`、`tools/x3_flash.py`（M3 支持：`--tclinux`/`X3_TCLINUX` + 条件 M3 12 项 = 28；00:2x 版：PPE 收紧/NPU fw 回退已采纳）、`tools/x3_bench.py`、`tools/x3_image_pack.py`、`reports/{M3_acceptance,flash_plan §7.7/§8,m3_port_notes,audit_m3_kernel,M2_M3_plan,benchmark,flash_exec_log,README}.md`、`RE_X3.md`、`patches-m3/`、`m3-work/{src,out}`、M3 rootfs（`/tmp/audit_m3_r2/rootfs`、`rootfs2`、`m3.files`）、`/tmp/audit_m3_fs`；内核/mt76/OpenNPU 源码（M3W）；设备只读（当前 M2 在 B 槽：`postcheck --mode auto`/`--mode openwrt`、SSH 只读采样）、主机只读（`curl` 9010/9011、`sha256sum`、mock/合成）。
> 约束：**未写设备/未刷机/未改配置/未上传下载镜像到设备/未用 REA MCP/未改任何既有文件**（仅新增本文件）。设备侧：只读 `postcheck --mode auto`（M2：16/16）与 `postcheck --mode openwrt --tclinux 0x436f58,...`（M2：故意 15/16 验证参数接线；**只读**：HTTP GET/POST 登录、`/etc/_wtest` 即删、SSH 只读、ubus login 会话）与 SSH 只读采样；未 reboot、未写 mtd。
> 依赖/未落盘：`audit_4_addendum7`（audit-4 的 M3 审核）截至 01:30 **不存在**（`reports/` 仅 audit_4_addendum6 = M2 收尾，22:14）；`audit_m3_kernel.md` 第二轮+§12 已于 **00:30** 落盘（**静态 PASS → GO**，残差 P2-a 两条收紧建议——其中 `PPE ... successfully` 已由 lead 采纳；但见 §3.1 **本审新增 P1-A**）；`flash_exec_log §7`、`benchmark.md` M3、`README/RE_X3` M3 记录、`00 导航`/救援包/归档、`out/rootfs`+`out/verify_rootfs.log`（README-M3 引用了但目录中不存在）待补。

---

## 0. 结论先行

### 0.1 判定表

| 项 | 判定 | 摘要 |
|---|---|---|
| **M3 产物/镜像/rootfs（`out/`）** | **PASS**（独立复核；与 audit-m3 §11/§12 一致） | `x3_verify_out.py` PASS：`B tclinux_info ['0x436f58','0x6d5c','0x42fe87','0xcc','0x536d82']`、HDR2 total `0x437058`/CRC `0x6c74e113`/FIT `0x436f58`/koff `0x6d5c`/klen `0x42fe87`、rootfs total `0x5370f6`/off_strings `0x536ef4`/data@`0xcc` len `0x536d82`；`sha256sum -c` out 6/6 + build 10/10 OK；`check_local_images` OK（`kern_fit 4419416, kern_len 4390535, rootfs_len 5467522, rootfs_total 5468406`）；`KernelB.bin` 0x437058（4,419,672）<0x4E0000 余 692,136B（<0x500000 余 823,208B）；rootfs 5,467,522 ≤0x6fff34 余 1,873,330B；rootfs end 0x2e36e4e < 0x3000000 余 1,872,306B；tail FF；dict/rootfs 149 包、平台脚本 74/1、`modules.conf`、NPU/MT7916 固件、iperf3+libiperf、hostapd+wpa、LuCI/中文、`99_x3_setup`/`90-x3-wed`/`30-x3-flowtable`/`wireless` 均核（§1）；M2 备份 intact（`45b80f88…`/`4eb1af15…`）。 |
| **刷写/回退/门禁路径** | **GO** | `rollback` **不读本地 `out`**（仅 `--port` HTTP 下载 `flag-A.bin` + 常量 250e；9010 现服务 `out/`=M3，`flag-A.bin` 仍 250e ✓）；`flash --outdir out` 本地校验 M3 ✓；9010 实测服务 M3 pads（`KernelB.pad 98701b86…`、`RootfsB.pad 331f86fa…`）✓；A 槽 stock 校验/写 mtd7+mtd10/读回/flag/A 复核逻辑未变；M3 镜像尺寸/尾块/rootfs_data 区（RootfsB.pad 尾 0xFF 覆盖 0x3000000..0x4500000）均安全；M2→rollback→A→flash M3 流程成立；回退 `rollback --reboot` 成立；**M2 重刷需把 9010 指向 `out-m2-20261230`（或另起 9012 端口服务该目录）**——当前文档未写，P2-C（§5）。 |
| **postcheck 16+12=28 项（M3 门禁）** | **当前 NO-GO → 必须修 P1-A** | 16 基础项：M2 实测 16/16（`auto` `port 22 -> openwrt`；M3 `--tclinux` 值→仅 tclinux FAIL 15/16，证明 `--tclinux`/`X3_TCLINUX` 接线与 fail-safe ✓）；M3 12 项字符串/路径与源码/rootfs 对齐：`NPU fw version`（OpenNPU v8 **确实实现** `WLAN_FUNC_GET_WAIT_NPU_VERSION`→v8.0.0，`airoha_npu.c:1708-1719`+`OpenNPU/src/core/globals.c:109`/`platform/en7523/control.c:141` ✓）、`NPU RX`（`mt7915/npu.c:558`）、`registered WED`（`airoha_wed.c:1801`）、`wed_enable`（`module_param(bool)`→`Y`，`mmio.c:16-17`）、NPU/WED debugfs 名（`airoha_npu/{status,counters,...}`、`wed%d`）、thermal（`en7523_thermal_probe` 有默认校准/PDID 兜底，zone0 存在；值 4–6 位大概率 ✓，标定精度不保证）、cpufreq（`airoha-cpufreq`+`cpufreq-dt`；`scaling_governor` 存在；eFuse 档位未实测）、iperf3（`/usr/bin/iperf3` 4,095B 薄 launcher+`libiperf.so.0` 164,935B ✓）。**但 `M3 PPE offload setup (not CPU-direct)` 断言在默认 AP/桥接模式下必 FAIL（健康 M3 → 27/28）**，见 P1-A。 |
| **P1-A（本审新增，阻塞门禁）** | **P1** | `M3 PPE offload setup (not CPU-direct)` 现断言 `'PPE offload setup completed successfully' in o3b`。**源码链证明该消息只在"首个被 offload 的转发流"（CLSFLOWER）时打印，AP/桥接模式无 forward 流 → 永不打印**（`airoha_ppe_offload_setup` 唯一调用点 `airoha_ppe_setup_tc_block_cb`（`ppe.c:4429-4431`）← 仅 `TC_SETUP_CLSFLOWER` 回调（`eth.c:7895-7896`、`ppe.c:6230-6234`）← netfilter 每条 flow offload（`nf_flow_offload_tuple`/`nft_flow_offload_eval`）；FT bind（`eth.c:7904`、`ppe.c:6242`）不调用；X3=`AIROHA_FOE_V2|AIROHA_FOE_NPU`（`eth.c:9377`）→ `v1=false` 不走 probe/arm 路径；`eth->npu` 仅由 `airoha_ppe_offload_setup` 赋值（`ppe.c:4401`）；probe 只打印 `PPE Initialization completed successfully, FoE table at …`（`ppe.c:6535`），不含 "PPE offload setup"）。→ **健康 M3（AP/桥接）postcheck 输出 27/28、exit 1**；且 `flash_plan §7.7:112`/`audit_m3 §12.3` 把 `PPE offload setup completed successfully` 列为启动期 dmesg 期望 → 会引导误判。修法（host 脚本，不重刷）：见 §3.1。 |
| **P2-B（门禁覆盖缺口）** | **P2（建议同批修）** | 28 项**不校验** fw4 是否回退软件：`m3cmd` 只 `print nft list flowtables`（未断言 `flags offload`），dmesg grep 模式不含 `Hardware flow offloading`、也不查 `logread`。若 WED active 但 `mtk_wed_device_setup_tc` 出错致 `nft -c` 失败 → fw4 回退软件（无 `flags offload`）而 NPU/WED/PPE(AP 不触发) 其它项仍可过 → **假绿**。建议加：`'flags offload' in (nft list flowtables)` 且 `'Hardware flow offloading' not in dmesg/logread`（或明确把该 2 项列为**强制手工**，28/28 不等于 hw offload 已启用）。注：M2 实测 `nft list flowtables` 输出含 `flags offload`（`table inet fw4 { flowtable ft { hook ingress priority filter; devices = { "lan1",…,"phy1-ap0" }; flags offload; counter } }`），WED 不 active 时 `mt76_wed_net_setup_tc` 返回 `-EOPNOTSUPP`（`mt76/wed.c:223-224`）被 `nft_register_flowtable_ops` 容忍 → flags 仍在（M2 即如此），故 `flags offload` 只能证 fw4 未回退，不能证 AP 口 hw（WED 由 `registered WED`/`WEDDBG` 覆盖）。 |
| **验收/基准计划** | **需修 P2（文档/工具）** | ① `benchmark.md`/`x3_bench.py`：**`x3_bench.py` iperf3 分支在 X3 上调用 `python3 -c` 解析 JSON，而 M3 rootfs 无 python3**（已核：无 `/usr/bin/python*`、manifest 无 python）→ `IPF` 行永不出、JSON 被 `rm` 丢弃，`R['iperf3_*']` 只剩 raw T/C/D → **iperf3 无 Mbps/retransmits/CPU 数据**；须改为把 `/tmp/ipf.json` `cat` 回主机解析（或解析非 `-J` 文本；CPU 由 T/C/D 行在主机算，已有 `cpu_busy` 可复用）→ P2 工具 bug；② 路由/NAT 测试恢复写错：**"重启恢复默认 AP 模式"不成立**（M3 overlay 持久，重启保留路由配置）→ 恢复=备份/还原 `/etc/config`、`jffs2reset`/`firstboot`、或 `rollback→A→flash`（清 overlay）；且未写**恢复通道/客户端/管理面**（见 §4.2）；③ `benchmark.md` 多处过时（M2 "待审/待刷"、M3 "待构建"、iperf3"M2/M3 内置"（M2 无）、"首启 ~35s"无依据）；④ `M3_acceptance` 仍是"草稿"、含 pre-implementation 表述（`M2_TCLINUX 扩展`→实际 `--tclinux`；"以实际输出为准"→给值；补 M2→M3 流程/`--tclinux`/28 项/PPE AP 不触发/route 恢复/iperf3 修法）；⑤ 路由测试需用户配合与恢复设计（§4.2）；⑥ `x3_bench` M2 同工具对照建议（拷 M3 iperf3+libiperf 到 M2 `/tmp`+`LD_LIBRARY_PATH`）。 |
| **文档/runbook 一致性** | **P2/P3（不阻塞镜像，刷前/刷后清单见 §5）** | `flash_plan §7.7:112` PPE 期望错（AP 不触发）；`§7.7:110/113` M2 重刷缺"切 HTTP 服务"；`§7.7:111` "28 项…PPE offload setup completed" 表述需随 P1-A 改；`§8` **无 M3 知情项**（M3 flash、NPU 硬前提/无 WiFi 风险、路由测试维护窗口+恢复、30min、M2 回退、LuCI 刷写被拒 74/1）；`out/说明` "原厂 Web 口令"（与同文件 M2 说明"原厂实为 admin/hg2x0334450"矛盾）、"自动格式化 JFFS2"、"待审/待刷"、缺"PPE AP 不触发/28 项需 `--tclinux`"；`out/README-M3.txt` 引用不存在的 `out/rootfs/`+`out/verify_rootfs.log`、说"未触碰 x3-owrt/out"（已切）；`M2_M3_plan:7`/`README:4`/`RE_X3:150` 仍"M3 构建中/待建"（00:15 已构建、00:30 audit-m3 GO）；`RE_X3:145` 缺 audit_m3_kernel/audit-5 addendum6/audit-4 M3；`M2_M3_plan §3 没做清单` 1–4 已做；`port_build` 仅 M2（M3 见 `m3_port_notes`，可加一句）；`flash_exec_log §7`/`benchmark` M3/`00 导航`/救援包/归档待补；`audit-4 M3` 报告待落盘/豁免；`m3_port_notes §8` 两处文案（audit-m3 P2-c）。 |
| **最终 M3 GO/NO-GO** | **条件 GO** | **镜像/产物/刷写/回退 = GO**（无镜像阻塞）；**postcheck 门禁 = 修 P1-A（+建议 P2-B）后可 GO**（host-only，~15–25 行，无需重编/重验 M3 镜像）；**文档/验收 P2 项**（PPE 措辞、`§8` M3 知情、M3_acceptance 定稿、M2 回退 HTTP、benchmark/x3_bench）建议刷前改完；**audit-4 M3 报告**按 `flash_plan §7.7:110` 是刷前项（audit-m3 §11.5 已独立核 rootfs/镜像；lead 决定补 audit-4 还是豁免并记录）；`flash_exec_log §7`/`README/RE_X3`/归档刷后补。**即：修 P1-A（+P2-B）→ 用户确认 §8（含 M3 项）→ `rollback`→`flash`→`postcheck --mode openwrt --tclinux …` 期望 28/28 → 验收（§4）→ 二次重启 → 基准 → 记录。** |

### 0.2 关键发现（给 lead 的直接结论）

1. **P1-A（必须修，否则 M3 首启验收必误报）**：`M3 PPE offload setup` 在 AP/桥接模式**永不打印**。证据链（均为 M3W `kernel-git` 源码，已逐行核）：
   - `airoha_ppe_offload_setup()` 定义 `airoha_ppe.c:4353`；**唯一调用点** `airoha_ppe_setup_tc_block_cb()` 内 `:4429-4431`（`if (!eth->npu && !ppe->offload_setup_done) { dev_info("NPU not attached, setting up offload"); err = airoha_ppe_offload_setup(eth); }`）。
   - `airoha_ppe_setup_tc_block_cb()` 仅在 **`TC_SETUP_CLSFLOWER`** 路径被调：`airoha_dev_setup_tc_block_cb()`（`airoha_eth.c:7895-7896`）与 `airoha_ppe_tc_block_cb()`（V2；`airoha_ppe.c:6230-6234`）；二者是 flow block 的 per-flow 回调（netfilter `nf_flow_offload_tuple()` 以 `FLOW_CLS_REPLACE` 调用、`nft_flow_offload_eval()` 在 **`chain forward`** 上为每条被 offload 的转发流触发）。
   - **FT bind 路径不调用**：`airoha_dev_setup_tc_block()`（`eth.c:7904-7940`，只 `flow_block_cb_alloc/add`）；`airoha_ppe_setup_tc_block()`（`ppe.c:6242-6305`，X3=V2 无 `v1_engine_arm`，只 alloc/add）。
   - X3 `airoha_en7523_soc_data.ppe_version = AIROHA_FOE_V2 | AIROHA_FOE_NPU`（`eth.c:9364-9382`）→ `v1=false`；probe 不调 `offload_setup`（`ppe.c:6505-6540`；`v1` 分支才 `hw_init/arm`；7552 才置 `offload_setup_done`）；probe 只打印 `PPE Initialization completed successfully, FoE table at …`（`ppe.c:6535`，**字符串不同**）。
   - `eth->npu` 仅在 `airoha_ppe_offload_setup` 内赋值（`ppe.c:4401`）；AP/bridge 无 flow → `eth->npu` 保持 NULL、`offload_setup_done` 保持 false、**"PPE offload setup completed (successfully|no NPU, CPU-direct)" 均不会出现**；**"PPE offload setup completed successfully" 只在路由/NAT 有转发流后**出现（若首流时 NPU 已 started → successfully；若 NPU 未就绪 → `(no NPU, CPU-direct)` 且不再重试）。
   - AP/bridge **正常启动期应期 dmesg**：`NPU fw version: v8.0.0`（OpenNPU v8 支持；`npu.c:1708-1719` + OpenNPU `core/globals.c:109`/`platform/en7523/control.c:141`）、`NPU RX: model 3, port 0, open-network PPE ingress`（`mt7915/npu.c:558`）、`registered WED0`/`WED1`（`airoha_wed.c:1801`）、`PPE Initialization completed successfully, FoE table at …`；**不**出现 "PPE offload setup completed…" 与 "Hardware flow offloading"（fw4 未回退时）。
   - **现 postcheck**：`x3_flash.py:504` `c('M3 PPE offload setup (not CPU-direct)', ('PPE offload setup completed successfully' in o3b), 'CPU-direct-fallback' if 'CPU-direct' in o3b else '')` → 健康 M3 AP 模式 → **FAIL → 27/28，exit 1**。
   - **建议改法**（保持"CPU-direct 必 FAIL"，"successfully 必 PASS"，"未触发（AP/桥接）"记 PASS+说明；0 假绿 0 假红）：
     ```python
     ppe_ok = 'PPE offload setup completed successfully' in o3b
     ppe_cd = ('CPU-direct' in o3b) or ('PPE offload setup completed (no NPU' in o3b)
     c('M3 PPE offload setup (not CPU-direct)',
       (ppe_ok or not ppe_cd),
       'success' if ppe_ok else ('not-triggered (AP/bridge: no forward flow; PPE setup runs on first offloaded flow — verify in routed/NAT test)' if not ppe_cd else 'CPU-direct fallback'))
     ```
     （若想更严格：加 `--require-ppe`/`--routed` 参数，路由测试时要求 `successfully`；默认 AP 接受 not-triggered。）
   - **文档同步**：`flash_plan §7.7:112` 把 `PPE offload setup completed successfully` 从"启动 dmesg 必见"改为"**AP/桥接默认不出现（首次转发流才触发）；路由/NAT 测试时应出现 `successfully`；任何模式出现 `CPU-direct` = 降级**"；`audit_m3 §12.3 item 3` 同；`M3_acceptance` 同；`out/说明` 加一句。
2. **P2-B（门禁缺口）**：`28/28` 不覆盖 fw4 软件回退；`m3cmd` 的 `nft list flowtables` 仅打印；dmesg grep 无 `Hardware flow offloading`、无 `logread`。建议加 1 项：`c('M3 flowtable hw (flags offload, no sw fallback)', ('flags offload' in flowtbl) and ('Hardware flow offloading' not in dmesg_log))`，或把"手工核 dmesg `Hardware flow offloading` 为空 + `nft list flowtables` 含 `flags offload`"标为**强制**（28/28 不等于 hw offload 已生效）。
3. **P1-A 的另一面（正面）**：M2 已实证 AP/bridge 0 flow、flowtable 含 `flags offload`（当前设备实测输出见 §1.3）；M3 在 AP 模式下 `PPE offload`/NPU-PPE **未触发属设计**，因此 **M3 的"NPU/WED/PPE 生效"只能靠路由/NAT 实测**（`M3_acceptance §3`/`benchmark §5` 已写）——28/28 的 M3 项验证的是"固件加载/NPU 启动/WED 注册/温度/调频/iperf3 可用/flowtable 配置"，**不是** WED/NPU/PPE 转发性能；验收表述不要越界（见 §4.3）。
4. **基准工具 bug（P2）**：`x3_bench.py:53` 在 X3 上 `python3 -c` 解析 iperf3 `-J`；M3 无 python3（`ls /usr/bin/python*` 不存在；manifest 无 python）→ `IPF` 丢失、`iperf3_*` 只有 raw；须改主机侧解析（`cat /tmp/ipf.json` 回主机或解析非-J 输出；CPU 用 T/C/D 在主机算）。
5. **M2 回退操作注意（P2-C）**：`flash --outdir out-m2-20261230` 只换**本地期望 sha**；下载 URL 仍 `http://192.168.1.15:9010/...`，而 9010 现服务 `out/`=M3 → sha 不匹配 ABORT（安全但不成功）。重刷 M2 需：`python3 -m http.server 9012 --bind 0.0.0.0 --directory out-m2-20261230 &` 然后 `flash --outdir out-m2-20261230 --port 9012 --reboot`（或临时切 9010 目录）；写进 `flash_plan §7.7/§8`、`M3_acceptance`、`out/说明`。
6. **audit-4 M3 报告缺失**（`flash_plan §7.7:110` 把它列为刷前项；audit_m3 §11.5 已覆盖 rootfs/镜像独立复核；请补 `audit_4_addendum7` 或明确豁免并在 `§7.7`/`flash_exec_log` 记录）。

---

## 1. M3 产物独立复核

### 1.1 主机实测（00:3x–00:5x）
| 文件 | 尺寸 | sha256 | 核对 |
|---|---|---|---|
| `out/KernelB.bin` | 4,419,672 (0x437058) | `1674a57a074eaa3fc679aeb7b0fec414d101d217c2362e9620b49aeeafa9eee7` | ✓ 与 lead/README-M3 一致；`<0x4E0000`（余 692,136）/`<0x500000`（余 823,208）→ **write-test 尾块 39 不重叠**（本次不跑 write-test） |
| `out/KernelB.pad` | 5,242,880 | `98701b869f7d0b03454be950f863fb7c5296468269f70b5298cdbdd738e06903` | ✓；`[0x437058:]` 全 FF ✓ |
| `out/RootfsB.bin` | 5,468,406 (0x5370f6) | `fd4b1884f2293783a3986c5109562bec08cd408c637031d2a64628f644e0495e` | ✓；== pad 前缀；squashfs 段 sha `4bd178a0…` |
| `out/RootfsB.pad` | 29,360,128 | `331f86fabe6e2c8427461f4382206fbd4ceed27ef973f852e9b1b9febfe72923` | ✓；`[0x5370f6:]` 全 FF ✓（覆盖 rootfs_data 0x3000000..0x4500000 → 首启干净） |
| `out/build/root.squashfs` | 5,467,522 | `4bd178a071dbd3e79dd6ac1138146bc23b8a9db8c33443dae068c190974a53f2` | ✓；xz/256K/bytes_used=len（verify_out） |
| `out/build/Image` | 14,778,816 | `529970933a2225337f1e9c2545098ab5594a8c0e5b490b7531b2efbaab1a5360` | ✓ raw ARM32（Entry/_text 0xc0088000 由 audit-m3 §11.4 核；FIT load/entry 0x80088000 by verify_out） |
| `out/build/en7523-sr3101fa.dtb` | 27,631 | `6640028f91f9c28af769fa8b7533b85d834869a9a5f9425624ade4ddfccd2a06` | ✓（与 audit-m3 独立 `-@` 编译逐字节一致） |
| `out/flag-A/B.bin` | 512 | `250e4347…` / `c5f38437…` | 未变 ✓ |
| `out/SHA256SUMS.txt` / `out/build/SHA256SUMS.txt` | 6 / 10 项 | — | `sha256sum -c` **6/6、10/10 OK**（build 含 kernel.config/config.buildinfo/feeds/version 等） |

- `x3_verify_out.py --outdir out --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb` → **RESULT: PASS**：`B tclinux_info five: ['0x436f58','0x6d5c','0x42fe87','0xcc','0x536d82']`；`KernelB: HDR2 total=0x437058 crc=0x6c74e113 fit_total=0x436f58 koff=0x6d5c klen=0x42fe87 image=14778816`；`RootfsB: total=0x5370f6 off_strings=0x536ef4 data_off=0xcc data_len=0x536d82 bytes_used=5467522`。
- `check_local_images('out')` 实跑 OK：`{'kern_fit': 4419416, 'kern_len': 4390535, 'rootfs_len': 5467522, 'rootfs_total': 5468406}`；exp `{kernel: 98701b86…, rootfs: 331f86fa…}`；`fit_tail_pad==0x1b4`、HDR2/FIT/CRC、lzma→Image 14,778,816、load/entry 0x80088000、squashfs xz/256K/bytes_used==len、RootfsB data@0xcc、flag 文件 512 全过 ✓ → **`flash`/`preflight` 本地校验对 M3 成立**。
- 容量/边界（实算）：`KernelB.bin 0x437058`（<0x4E0000 余 0xa8fa8=692,136；<0x500000 余 0xc8fa8=823,208）；`squashfs 0x536d82` ≤ `0x6fff34` 余 `0x1c91b2`=1,873,330；rootfs data end `0x2900000+0xcc+0x536d82 = 0x2e36e4e`；距 `rootfs_data@0x3000000` 余 `0x1c91b2`=1,872,306；`RootfsB total 0x5370f6` <0x700000（余 0x1c8f0a=1,870,602）；无越界。
- M2 备份：`out-m2-20261230/{KernelB.pad 45b80f88…, RootfsB.pad 4eb1af15…, KernelB.bin 546c2832…, RootfsB.bin e227dd4e…}` intact ✓。
- audit-m3 §11 与我的独立复核一致（M3W/out == x3-owrt/out 同哈希；独立 pack 6 文件逐字节一致；rootfs 解包 888 文件+219 链接+131 目录；manifest 149；`platform.sh` 74/1；`modules.conf`；NPU/MT7916 固件；`/tmp/audit_m3_r2/rootfs` 与 `rootfs2` 关键文件 hash 一致）。

### 1.2 M3 rootfs 关键内容（`/tmp/audit_m3_r2/rootfs` 实查，配合 audit-m3 §11.5）
- `etc/modules.conf` = 注释 + `options mt7915e wed_enable=1`（**未被 ubox 覆盖**；P2-2 关闭）；`etc/modules.d/mt7915e`=`mt7915e`；`90-x3-wed` 兜底幂等；`etc/config/wireless` 同 M2（sha `43a02a3c…`，radio0 ch9/HE40/noscan、radio1 ch153/HE80、MAC :30/:38、X3/X3_5G/change-me-wifi）。
- `lib/upgrade/platform.sh`：`platform_do_upgrade` `leishen,sr3101fa` → 打印拒绝+`return 1`（:103-110）；`platform_check_image` → 打印拒绝+`return 74`（:145-149）；`leishen` 不在 fit 列表；`sh -n` OK。+ audit-m3 §6.6/§11.5：74 → `notify_firmware_broken` → `VALID=0/FORCEABLE=0`（LuCI 不显示 Force）；`-F` 也在 validate 被拒；即使绕过 `platform_do_upgrade` 返回 1 不调 `nand_do_upgrade` → **不写 flash**。→ **sysupgrade 安全（不会砖；LuCI 刷写页/`-F` 均不写）**；保留"勿用 LuCI 刷写页"文档。
- `etc/uci-defaults/{99_x3_setup,90-x3-wed,...}`；`99` 与 M2 行为同（flow offload=1/1、admin 追加 `$1$x3admin$…`、root `$1$x3salt$…`、LAN 192.168.1.13、dhcp.lan.ignore、hostname x3、chmod）；`99` 的 heredoc 定界符 `EOF2`（无冲突）；`10-fstab/11_network-migrate-bridges/…` fork 默认；`99` 最后执行 ✓。
- `etc/hotplug.d/net/30-x3-flowtable` 同 M2（333B，`sh -n` OK）；`usr/bin/iperf3` 4,095B 薄 launcher（NEEDED libiperf.so.0）+ `usr/lib/libiperf.so.0.0.0` 164,935B；`usr/sbin/hostapd` 1,053,473 + `wpa_supplicant` 1,348,157（无 wpad 二进制；`/etc/init.d/wpad` 标准脚本）；`lib/firmware/airoha/en7523_kite_npu_{rv32,data}.bin`（37,080/104B；sha `9f1dc9cb…`/`5f60d8c4…` == EX530v 提取 == `patches-m3/prebuilt`；strings `OpenNPU v8.0.0_KITE_7d2e33b7…`）；`lib/firmware/mediatek/mt7916_*` 4 个与 M2 相同；无 mt7915_* 固件；`rpcd` 默认仅 root（admin 由 99 追加）；shadow 默认空/无 x3salt（99 首启写）；3 个 zh-cn `.lmo`；`/etc/config/rpcd` 默认无 admin。
- `patches-m3/`（7 项：README、fork-changes patch 30,314B、kernel-git TEXT_OFFSET patch、config seed、`m3-x3.config`==`out/build/openwrt.config`、prebuilt 2 固件）✓（audit-m3 §11.9）。

### 1.3 当前设备（M2）只读基线（供 M3 对照；00:4x 实测）
- `postcheck --mode auto`：`auto-detect: port 22 open -> openwrt` → `overlay ready: YES` → **POSTCHECK PASS (16/16)**（HTTP `/`=200、`/cgi-bin/luci/`=403+hdr、ubus root/admin、本机 GET、表单登录 `status=200 len=4141 cookies=1`）✓ **M2 回归保持**；`postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x536d82`（在 M2 上故意传 M3 值）→ **15/16**，仅 `FAIL cmdline tclinux_info B expect 0x436f58,…`，其余全 PASS、M3 项未触发 → `--tclinux` 接线正确、M2/M3 判定互斥 ✓。
- 设备：M2 在 B（`/proc/version` 6.18.54；`/proc/mtd` mtd0..12：mtd11 rootfs_data 0x1500000、mtd12 config 0x2b00000；`mount`：`/dev/root /rom squashfs`、`/dev/mtdblock11 /overlay jffs2`、`overlayfs:/overlay /`（无 `/tmp/root`）；`/sys/kernel/debug/` 已挂 debugfs，`/sys/kernel/debug/ppe/{bind,entries,entries.json}` 存在）；`nft list flowtables` 实测：`table inet fw4 { flowtable ft { hook ingress priority filter; devices = { "lan1","lan2","lan3","lan4","phy0-ap0","phy1-ap0" }; flags offload; counter } }` → **M2 确认 flags offload + AP 设备 + 无软件回退**；`dmesg` 无 "Hardware flow offloading"；`THERM:`/`CPUF:`/`IPERF:`/`PY:` 全空、无 `/etc/modules.conf`（M2 基线，M3 应补齐）；`MemFree 303,684 kB`、`/overlay 20.2M 可用`、uptime 7689s。
- 端口 22/80 开、23/443 关；9010 服务 `out/`=M3（`KernelB.pad` sha=98701b86…、`RootfsB.pad`=331f86fa…、`flag-A.bin`=250e ✓）；9011 服务 `bench/`（bench256.bin 256MB ✓）；host `iperf3 3.12` 在 5201 监听 ✓。

---

## 2. 刷写/回退/门禁（逐项）

| 项 | 核对结果 |
|---|---|
| `rollback --outdir out --port 9010 --reboot`（当前 M2） | **不依赖本地 `out` 内容**（`x3_flash.py:293-335`：`base=http://192.168.1.15:<port>`；下载 `/tmp/flag-A.bin` 校验常量 `SHA_FLAG_A_SECTOR`（250e…）；`dd` mtdblock1/2；`sha256sum /dev/mtd1ro /dev/mtd2ro` 双 `SHA_A_FLAG_FULL`（28c9…）；`--reboot` SSH `sync; reboot`）。9010 现服务 M3 `out/`，`flag-A.bin` 仍 `250e4347…`（实测 `curl`）→ **回退不受 out 切 M3 影响** ✓；M2 实测过 SSH 回退分支（`flash_exec_log §6` 流程）✓。回 A 后 `postcheck --mode auto`/`stock` 正常（`auto`：22 关→p=23/80→stock；stock 分支未改 ✓）。 |
| `postcheck --mode stock` | 未改；原厂 cmdline 无 tclinux；`auto` 在 stock A：22 关、23 关/开→p=80/23→stock ✓（M2 前实测 `23 open -> stock`）。 |
| `postcheck --mode auto`（M3 上） | 22 开 → openwrt ✓（80/23 不影响）；M3 无 telnetd ✓。 |
| `flash --outdir out --port 9010 --reboot`（stock A→M3） | `check_local_images('out')` M3 OK（§1.1）→ `X3()`（telnet 后门/直连）→ 校验 `cmdline root=/dev/mtdblock5 bootflag=0` + A 槽 `mtd3ro/mtd6ro`=stock → 下载 `KernelB.pad`（本地 exp `98701b86…`）与 `RootfsB.pad`（`331f86fa…`）并比对 sha（服务器 9010 实测服务 M3 ✓）→ 备份 flag → 写 mtdblock7（`KERNEL_PART//BLK`=40 块×128K=5MiB）→ 读 `mtd7ro`=`98701b86…` → 写 mtdblock10（224 块=28MiB）→ 读 `mtd10ro`=`331f86fa…` → flagB/flagA（`c5f38437…`/整区 40e5…）→ 复核 A 槽未变 → reboot。**M3 尺寸/尾块/rootfs_data 区均安全**（KernelB 0x437058<0x4E0000；RootfsB 0x5370f6<0x1BE0000；pad 尾 0xFF 覆盖 0x3000000..0x4500000 → 首启干净 JFFS2）✓。 |
| `preflight`/`write-test`/`stockB` | 本次**不跑**（M2 在 B → `preflight` 16 PASS+2 预期 FAIL：KernelB/RootfsB≠stock B；`write-test` 因 B 非 stock 会 ABORT（设计）；`stockB` 拒绝）。`preflight` 的 `check_local_images('out')` 对 M3 OK；`preflight` 未改（P2-b，audit-m3 已注）。`flash_plan §7.7:111` 已写"不要跑" ✓。 |
| A 槽保护 | 同 M2：`flash` 写前后校验 mtd3ro/mtd6ro=stock；不写 mtd0/3/4/5/6；写前不碰 flag；KernelB/RootfsB 读回失败即 ABORT 不动 flag；`rollback` 只写 mtd1/2。M3 不写 A 槽 ✓（audit-m3 §12.1/§12.3）。 |
| 首启等待/时序 | `postcheck`：`wait_any([22],90)` → 轮询 `overlayfs:/overlay`+`jffs2`（38×~2.4s≈85–95s）→ 16 项 → web（`wait_any([80],30)`+重试）→ `m3cmd`（`sh(...,40)`；debugfs 兜底 mount；`nft list flowtables`）。M3 首启：kernel 14.78MB（解压较 M2 大）+ NPU fw（built-in，`request_firmware_direct` 失败→`-EPROBE_DEFER`+1s 重试；rootfs 在 probe 后才挂载→首探必 ENOENT，1s 后成功）+ mt7915e/wpa/hostapd；`wait_any([22],90)` 返回后 overlay 轮询可覆盖首启慢；**若首启 >90s 才开 22 → `wait_any([22],90)` 放弃 → exit 1（“port 22: CLOSED”）**；runbook"等 90–120s"→ 届时 22 已开；若首次运行过早，重跑即可（不假绿）。**建议 runbook 明确"若 postcheck 报 port 22 CLOSED 且主机 ping 不通，再等 30–60s 重跑；连续 3 次（~5min）无 22 → 按失败树处理"**（P3）。 |
| M2 回退重刷 | `flash --outdir out-m2-20261230` 会因 9010 服务 M3 而 **sha mismatch ABORT**（安全）；需 `http.server 9012 --directory out-m2-20261230` + `--port 9012`（或切 9010 目录）；文档补（P2-C）。 |

---

## 3. `postcheck` 16+12=28 项逐项 + M3 门禁

### 3.1 16 基础项（M2 实测 16/16；M3 预期不变）
SSH reachable / cmdline root=mtdblock9 & bootflag=1 / kernel 6.18 / mtd9 RootfsB_Data / mtd rootfs_data / br-lan 192.168.1.13 / persistent overlay（`overlayfs:/overlay`+`jffs2`）/ etc writable / mtd1ro+2ro=40e51ca7… / mac `f0:11:22:33:44:50`（M3 DTS gdm1/lan1 同）/ cmdline tclinux_info B（`--tclinux`/`X3_TCLINUX`/默认 M2）/ HTTP 80 LuCI page（`/`=200、`/cgi-bin/luci/`=403+header+loginpage）/ ubus root（`X3_ROOT_PW`）/ 本机 GET `/` / ubus admin（`X3_ADMIN_PW`）/ HTTP 表单登录（POST→302+cookie→200）；M3 上 `postcheck` 会先做 overlay 等待、web 重试；`--tclinux` 默认 M2：**M3 忘记传参 → 27/28**（detail 明确提示 "M2 default; M3 pass --tclinux"）→ 不会假绿；`X3_TCLINUX` env 亦可；优先级 arg>env>default ✓（`x3_flash.py:425-426`）。M2 实测：默认 16/16；传 M3 值 15/16（仅 tclinux FAIL）✓。

### 3.2 M3 12 项（`x3_flash.py:484-512`；`is_m3 = '6.18.64' in o3b or 'en7523_kite_npu' in o3b`；M2 实测不触发 ✓）
| # | 检查（行） | 断言 | 源码/rootfs 对齐 | 结论 |
|---|---|---|---|---|
| 1 | M3 kernel 6.18.64（498） | `'6.18.64' in o3b`（`cat /proc/version`） | M3 Image strings `Linux version 6.18.64`；audit-m3 §11.4 ✓ | PASS 预期 |
| 2 | NPU firmware in rootfs（499） | `en7523_kite_npu_rv32.bin` 且 `_data.bin` in o3b（`ls /lib/firmware/airoha`） | rootfs 实有 ✓ | PASS 预期 |
| 3 | wed_enable=1（500） | `WEDPARAM:Y` 或 `:1`（`cat /sys/module/mt7915e/parameters/wed_enable`） | `mt7915/mmio.c:16-17` `bool`+`0644` → `Y`/`N`；rootfs `modules.conf` 置 1 ✓ | PASS 预期（`Y`） |
| 4 | NPU fw version / NPU active（501） | `'NPU fw version'` 或 `firmware:\s*v\d` 或（`NPU RX`+`registered WED`+`PPE ... successfully`） | `airoha_npu.c:1708-1719`（`WLAN_FUNC_GET_WAIT_NPU_VERSION`→`NPU fw version: v8.0.0`）；**OpenNPU v8 实现该命令**（`OpenNPU/src/core/globals.c:109`→`platform/en7523/control.c:141` 返回 `NPU_VERSION_CODE(8,0,0)`）；status `firmware: v8.0.0`（`npu.c:890-897`）→ 主断言应命中；回退项在 AP 模式因 PPE msg 不出现而无效（但主断言命中，故 PASS） | PASS 预期（v8.0.0）；回退建议去掉 PPE 依赖（P3） |
| 5 | NPU RX active（502） | `'NPU RX' in o3b` | `mt7915/npu.c:558` `dev_info "NPU RX: model %u, port %u, open-network PPE ingress"`（MT7916 model 3） | PASS 预期（若 NPU 失败则 mt7915e probe 失败→无 WiFi，本项 FAIL，符合） |
| 6 | WED registered（503） | `'registered WED' in o3b` | `airoha_wed.c:1801` `dev_info "registered WED%d, irq %d, WDMA %pa"`（WED0/WED1） | PASS 预期（WED attach 失败→FAIL，符合） |
| 7 | **PPE offload setup（504）** | `'PPE offload setup completed successfully' in o3b` | **P1-A**：仅首条转发流（CLSFLOWER）触发；AP/桥接无 forward → **不打印** → **FAIL** | **P1-A 必 FAIL（健康 AP 模式）→ 27/28**；修法见 §0.2-1 |
| 8 | NPU debugfs（506） | `NPUDBG` 含 `status` 且 `counters` | `airoha_npu.c:1443-1468` 8 文件；debugfs 已挂（M2 实测 mounted；m3cmd 兜底 mount） | PASS 预期 |
| 9 | WED debugfs（508） | `WEDDBG` 含 `wed` | `airoha_wed.c:1781`/`debugfs.c:150` `wed0`/`wed1` | PASS 预期 |
| 10 | thermal（509） | `THERM:(\d{4,6})` | `en7523_thermal_probe`（PDID/efuse/默认 slope/offset 兜底；`thermal_zone0/temp` m°C）；M2 无（THERM 空）；M3 预期有值（如 3–7 万 mC）；**标定精度未保证/X3 eFuse 未实测**（audit-m3 §4.6）；若 probe 失败/值非 4–6 位 → FAIL（见 §4.4 处置） | PASS 预期（记录值；异常按 §4.4） |
| 11 | cpufreq（511） | `CPUF` 含 `scaling_governor` | `airoha-cpufreq`+`cpufreq-dt`/`CPUFREQ_DT`；`/sys/devices/system/cpu/cpu0/cpufreq/`；X3 eFuse 档位未实测（audit-m3 §4.6：可能默认档/某档）；目录存在即 PASS | PASS 预期（记录档位/cur_freq） |
| 12 | iperf3（512） | `IPERF:(\S*iperf3)`（`which iperf3`） | `/usr/bin/iperf3`（4,095B launcher）+`libiperf.so.0` ✓；`which` → `/usr/bin/iperf3` | PASS 预期 |

- 计数：16+12=**28** ✓；`ok=all`→exit 0/1 ✓；M3 块在 16 项+Web 之后执行（`m3cmd` 独立 SSH `sh(...,40)`）；`is_m3` 判据在 M2 上为 False（实测 ✓）。
- **修 P1-A 后**：健康 M3（AP/桥接）预期 **28/28**；若 `CPU-direct` 出现（首流时 NPU 未就绪）→ 该项 FAIL 且 detail 注明（保留告警）；若进了路由/NAT 测试（有转发流）→ 应见 `successfully`（若仍无 → 查 `NPU not attached`/时序）。
- **P2-B**：加 flowtable hw 断言（`flags offload` + 无 `Hardware flow offloading`）或强制人工核（§0.2-2）。
- **P3**：`sh()`/`_ubus()` timeout 未捕获（`sh(m3cmd,40)` 若超时 → traceback 非假绿）；`--tclinux` 含空格/引号无需；env 口令特殊字符；`M3 PPE` 之外 `m3cmd` 的 `nft list flowtables` 在 AP 加入 br-lan 后需 ≥15s hotplug reload 才含 AP 设备（postcheck 早跑时 flowtables 可能只有 lan1..4；仅打印不影响断言；人工核时等 ≥30s/二查）；`hardware offload` 断言同理需在 reload 后。

---

## 4. 验收/基准/路由/NAT 计划审查

### 4.1 M3_acceptance 覆盖度（23:34/00:19 版）——基本完整，需修 4 处
已覆盖：启动/内核/NPU/WED/PPE、Web/账号、flowtable、WiFi 40/80、热/调频、iperf3、二次重启、回退、稳定性；**待修**：
1. **PPE offload setup 期望**：不能在 AP/桥接启动期要求 `successfully`；改为"AP 默认不出现（正常）；路由/NAT 测试时须出现 `successfully`；出现 `CPU-direct` = 降级"。
2. **路由/NAT 测试恢复**：原文（`benchmark §5`）"或按最终镜像默认 AP 模式重启恢复" **错误**（持久 overlay → 重启保留路由配置）。恢复方案（按可靠性）：
   - 备选 A（最可靠）：`rollback --reboot` → stock A → `flash --outdir out --port 9010 --reboot` 重刷 M3（清 overlay → 99 重跑 → 默认 AP 192.168.1.13）——需能 SSH（若路由配置把管理面弄丢，见下"恢复通道"）。
   - 备选 B：`jffs2reset -y`（rootfs 有 `/sbin/factoryreset`→`jffs2reset/jffs2mark`）→ 清 overlay → 重启 → 99 重跑默认 AP（需 SSH 可达）。
   - 备选 C：提前备份 `/etc/config`（`tar czf` 经 SSH `cat` 回主机，或 `sysupgrade -b`/LuCI backup）→ 还原 `network/dhcp/firewall` 后 `reboot`。
   - **恢复通道设计**：路由模式下管理面从 WAN 侧（host 192.168.1.15）**不可达**（firewall WAN input REJECT、LAN 变 192.168.2.1）；必须让**笔记本接 lan1..3 或连 WiFi `X3`/`X3_5G`**（DHCP 192.168.2.x）→ SSH `192.168.2.1`/Web `http://192.168.2.1`；**保持至少一个有线 LAN 口可接**；WiFi 若因 NPU/WED 异常不可用，也必须有有线笔记本在 LAN 侧！**建议：路由测试前先把笔记本接 lan1 并确认可 SSH 192.168.2.1，再让客户端（同一笔记本或另一设备）跑流量；不要把管理通道只押在 WiFi 上。**
   - **客户端**：`iperf3` 客户端最好用**笔记本**（Windows/macOS/Linux 均可装 iperf3；手机通常不能跑 iperf3）；手机只能浏览器访问 `http://192.168.1.15:9011/bench256.bin` 做**下行**吞吐（经 X3 NAT：WAN 侧 host 9011 → X3 → 客户端），可作降级；无法测上行/iperf3 retransmits。
   - **WAN=LAN4 配置**：X3 `02_network`：`lan1..4` 入 `br-lan`；临时路由模式需 `uci`：`network.lan`（br-lan 去掉 lan4: `device`/`ports` 需按 DSA 名 `lan1 lan2 lan3` + `phy0-ap0`/`phy1-ap0` 由 wifi 加入）、`network.wan`（`device=lan4`、proto dhcp）、`network.lan.ipaddr=192.168.2.1/24`、`dhcp.lan.ignore=0`（起 DHCP）、`firewall`（lan/wan zones、forward lan→wan、wan masq、wan input REJECT 保持；`flow_offloading=1/1`）；重启/`/etc/init.d/network restart` + `firewall reload`；**具体 uci 命令应在维护窗口前写死/演练**（`M3_acceptance` 只有一句"WAN=LAN4 + LAN=lan1..3+WiFi 192.168.2.1/24 + DHCP"，建议补完整 uci 脚本草稿到 `M3_acceptance`/`benchmark`，并先在**非工作时段**用 `uci show`/`uci changes` 备份）。
   - **测试项**：路由后 (a) 笔记本接 lan1：`iperf3 -c 192.168.1.15 -t 20`（上行→X3 有线 PPE）/`-R`（下行）；`nft list flowtables`/`/sys/kernel/debug/ppe/bind`；`dmesg` 见 `PPE offload setup completed successfully`（首流后）；`conntrack`/PPE 统计；CPU；(b) 笔记本连 WiFi（5G/2.4G）：同法（→ WED/NPU RX/TX；`NPU RX` 已在 probe、`/sys/kernel/debug/airoha_npu/counters`、`wed1/txinfo`、`en7523_wifi_fp_*`）；(c) A/B：`firewall.@defaults[0].flow_offloading_hw=0`+reload（软件） vs `1`（硬件）对比（需重新触发 forward 流；`offload_setup_done` 已置 true，`hw=0` 时 flowtable 无 flags → `nf_flow_table_offload_setup` 走 xdp/软件 → 无 PPE；`hw=1` 时 PPE；注意切回 `hw=1` 后需 `firewall reload` 重建 flowtable；`PPE offload setup` 不会重打（`offload_setup_done` 仍 true），`eth->npu` 保留 → 正常）；(d) 测完恢复 AP：按上恢复方案；**先恢复默认 AP 配置并确认 192.168.1.13/16/16 正常，再跑二次重启/基准**。
   - **不配合**：如实写"未做路由/NAT 实测；仅验证：AP 模式 flowtable 含 lan1..4+AP+`flags offload`、无 fw4 软件回退；NPU fw/RX、WED registered、NPU/WED debugfs 正常；AP 模式 0 flow；PPE/WED/NPU 转发性能未测（EX530v 数字仅同 SoC 参考，不是 X3 实测）"。
3. **iperf3 基准**：`x3_bench.py` 修 bug（§0.2-4）：iperf3 在 X3 上 `-J > /tmp/ipf.json`；`cat /tmp/ipf.json` 回主机后 `json.loads` 解析（`end.sum_received.bits_per_second`/`end.sum_sent.bits_per_second`/`sum_sent.retransmits`；方向：`-c host` 无 `-R` = X3→host（X3 TX）；`-R` = host→X3（X3 RX））；CPU 由 `T/C/D` 行在主机 `cpu_busy` 计算（现有函数可复用）；`raw` 保留 T/C/D。**注意 LAN endpoint 流量起/止于 X3 本身 → 不经 forward/PPE/WED/NPU**（仅测 X3 CPU/网络栈/TSO/LRO 等）；PPE/WED/NPU 只能路由/NAT 测。方法：`iperf3 -c 192.168.1.15 -t 20 -P 1` 与 `-R` 各 3 次（或 30s×3；`M2_M3_plan` 写 30s，`M3_acceptance` 写 20s——统一），记录 Mbps/retransmits/CPU；host 3.12 vs X3 3.22.2（TCP 兼容；注明版本）；**M2 同工具对照**：M2 无 iperf3，可把 M3 `/usr/bin/iperf3`+`/usr/lib/libiperf.so.0.0.0` 拷到 M2 `/tmp`（`LD_LIBRARY_PATH=/tmp`）跑同 20s，或在 benchmark 明写"M2=uclient-fetch HTTP/get 与 M3=iperf3 工具不同，不可直接比；M2 对照仅 HTTP 同工具（uclient-fetch 256MB）"；建议两者都做（M2 iperf3 /tmp 拷贝可选）。
4. **M3 专属额外项**：`NPU fw version: v8.0.0`（预期）与 status `firmware: v8.0.0`；`retry_times`（NPU defer 次数，预期 0–1+；若持续增长=固件加载问题）；`dmesg` 无 `Call trace|BUG:|Oops|WARNING:|soft lockup|QDMA.*timeout`；`30min` 负载（iperf3 循环/客户端视频）+ 温度/调频记录（`thermal_zone0/temp`、`cpufreq/scaling_cur_freq`、`scaling_governor=ondemand`）；`A` 槽 sha；`mtd1ro/2ro`=40e5…；`tclinux_info`=M3 五元组；`overlay` 二启无 `/tmp/root`；`grep -c admin`=1；`iperf3` 版本；`/etc/config/rpcd` 不重复。

### 4.2 benchmark.md 逐项（00:26 版）
- §1 表：M2 "待审/待刷" → "已上机 22:16；16/16×2"；M3 "待构建/审/刷" → "已构建 00:15/audit-m3 00:30 GO/待刷"。
- §2 M3 行：待测方法写清：`iperf3 -c 192.168.1.15 -t 20`（上行 X3→host 20s×3）+ `-R`（下行 host→X3 20s×3）+ uclient-fetch 256MB×3；记录 Mbps/retransmits/CPU（来自修好的 `x3_bench.py`）；标注 LAN endpoint **不经 forward/PPE/WED/NPU**；工具差异（M2 无 iperf3；M3 有；host 3.12 vs 3.22.2）。
- §3 WiFi M3 行：待测（`iw dev` 40/80；client 连接；若用户配合 5G/2.4G 测速；NPU/WED 计数）。
- §4/§5：**修"重启恢复默认 AP"**（改为 §4.1-2 恢复方案）；补路由 uci 草稿/恢复通道/客户端（笔记本优先；手机仅下行 HTTP）/A-B hw=0/1。
- §6：启动时间（M3 待测；M2 "首启 ~35s" 无时间戳依据 → 标"估计，待用时间戳实测"；M3 首启含 NPU 1s 重试/JFFS2；建议记录 flash→22/80/overlay/Web 时间戳）；空闲内存/负载 M3 待测；包集合 149 ✓；热/调频 M3 待测。
- §7 结论待补；benchmark 中所有"X3 实测"与"EX530v 参考"严格分开（现有 §3/§5 已注意 ✓）。
- `x3_bench.py`：修 iperf3 解析；加 `--iperf3-dir`/`--iperf3` 选项或 PATH 处理（可选）；`--size 256` HTTP 用 uclient-fetch ✓；`iperf3 -c` 目标 host 192.168.1.15（WAN 侧）✓；`-P 1`；`-J`；建议 `--time 20`（脚本固定 20s；`M2_M3_plan` 30s 统一为 20s 或改参数）。

---

## 5. 文档/runbook 待改清单（P2 刷前；P3 随手）

| # | 级别 | 位置 | 问题 | 修改 |
|---|---|---|---|---|
| D1 | **P1（随 P1-A）** | `flash_plan §7.7:112`、`audit_m3_kernel §12.3 item 3`、`M3_acceptance`、`out/说明` | 把 `PPE offload setup completed successfully` 当启动期必见 dmesg | 改：AP/桥接默认**不出现**（首次转发流才触发；`PPE offload setup`/`NPU not attached` 消息在路由/NAT 有流后出现）；路由测试时须见 `successfully`；任何模式见 `CPU-direct` = 降级；`M3_acceptance` 路由测试步骤加"首流后 dmesg 应出现 `PPE offload setup completed successfully`" |
| D2 | P2 | `flash_plan §7.7:110/113`、`M3_acceptance` 头/回退、`out/说明`、`benchmark §5` | "M2 可 `--outdir out-m2-20261230` 重刷"未提 HTTP 服务切目录（9010 现服务 M3 → sha mismatch ABORT） | 加：`python3 -m http.server 9012 --bind 0.0.0.0 --directory out-m2-20261230 &`（或临时切 9010 目录）→ `python3 tools/x3_flash.py rollback --outdir out-m2-20261230 --port 9010 --reboot`（rollback 不读 out，`--port` 任意指向 flag-A 即可；若 9012 也行）→ `flash --outdir out-m2-20261230 --port 9012 --reboot`；当前 9010 服务 M3 已验证 |
| D3 | P2 | `flash_plan §8`（授权项） | 无 M3 知情/授权项；授权行仍"直接 flash M2" | 增：**□ 直接 flash M3**（当前 M2 在 B → `rollback --reboot`→A→`flash --outdir out --reboot`；不跑 preflight/stockB/write-test）；M3 风险：fork 6.18.64 + NPU/WED 为社区/同 SoC 参考（EX530v）验证，X3 首次实机；**NPU 是 mt7915e probe 硬前提**——NPU/OpenNPU 失败 → 无 WiFi（LAN/SSH/Web 应仍可用 → 可 `rollback`）；`airoha_qdma_wr` 魔数静态不解码 → 极端可能 LAN 异常（无 SSH 时需串口/编程器；A 槽未动）；首启含 NPU 1s 重试/JFFS2；路由/NAT 测试需用户配合+维护窗口+恢复（管理面在 LAN/WiFi 192.168.2.x；重启不恢复；`rollback→flash`/`jffs2reset`/备份还原）；30min 稳定性；M2 回退（D2）；LuCI 刷写页已拒绝（74/1，勿用）；A 槽不动；失败=串口/编程器（同前） |
| D4 | P2 | `M3_acceptance.md` | 头部"23:10 草稿"；`M2_TCLINUX 扩展为…` 旧表述；未给 `--tclinux` 值/28 项/M2→M3 流程；无路由恢复/iPerf 修法/PPE 触发说明；"M3 的 B tclinux_info 以实际输出为准" | 定稿：删"草稿"；写 `--tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x536d82`（或 `X3_TCLINUX`）；28 项清单+期望（含 PPE not-triggered/CPU-direct 语义）；M2→M3 流程与 M2 回退（D2）；路由/NAT 测试 uci 草稿+恢复+客户端+管理通道；iperf3 方法（主机解析）；thermal/cpufreq 异常处置（§4.4）；M3 验收记录表 |
| D5 | P2 | `benchmark.md` | M2/M3 状态过时；"iperf3 M2/M3 内置"（M2 无）；"重启恢复默认 AP"错；"首启 ~35s"无依据；M3 行缺方法细节 | 按 §4.2 改 |
| D6 | P2 | `tools/x3_bench.py:50-54` | iperf3 解析在 X3 上 `python3 -c`（X3 无 python3）→ 无 IPF/无 Mbps/无 retransmits；`R['iperf3_*']` 仅 raw | 改为 `cat /tmp/ipf.json` 回主机解析（或非 `-J` 文本解析）；CPU 用 T/C/D 主机算；保留 raw；可选 `--iperf3-time`；M2 `/tmp` 拷贝 iperf3 对照脚本/说明 |
| D7 | P2 | `out/说明.txt:14,17`；`out/README-M3.txt` | ① `:14` "原厂 Web 口令"（与同文件【M2 说明】"原厂实为 admin/hg2x0334450"矛盾）；② "自动格式化 JFFS2"（实为挂载/按需写）；③ "M3 待审后刷入" → 已审（audit-m3 00:30 GO + 本报告）；④ 缺"28 项需 `--tclinux`；PPE AP 不触发；`M2→rollback→flash` 流程；M2 回退切 HTTP"；⑤ 缺"NPU 硬前提/无 WiFi 回退"已有一句 ✓；`README-M3` 引用 `out/rootfs/`、`out/verify_rootfs.log`（**不存在**）；"未触碰 x3-owrt/out"（已切）；"补丁 m3-work/patches/"（= `patches-m3/`） | 逐条改；`out/README-M3.txt` 去掉不存在的引用/改"由 m3-port 提供，未放入 out/"或补文件；"本目录= `x3-owrt/out`（M3 暂存）"；`out/说明` 增加 `--tclinux`/PPE/流程 |
| D8 | P2 | `M2_M3_plan.md:7,14,30-37`；`README.md:4`；`RE_X3.md:150,145`；`port_build` | "M3 构建中/待建"（00:15 已构建、00:30 audit-m3 静态 GO）；`M2-4/5` 已并入 M3 ✓；`没做清单` 1–4 已完成；`M2_M3_plan:14` 仍"`flow add @ft`/证 hw offload"；`README:4` M2 状态 ✓ 但 M3 "正在构建"；`RE_X3:145` 缺 audit_m3_kernel/audit-5 addendum6/audit-4 M3；`RE_X3:150` 待更新 M3 状态；`port_build` 无 M3 一句 | 更新状态：M3 已构建/审（audit-m3 GO；audit-5 条件 GO）/待刷；M2-4/5 在 M3；`flow offload @ft`；audit 列表；`RE_X3 §12` 加 M3 记录（0x…）；`port_build` 加"M3 见 m3_port_notes" |
| D9 | P2 | `audit-4 M3` 报告 | `flash_plan §7.7:110` 要"audit-4（rootfs/镜像）"；`reports/` 无 `audit_4_addendum7`（audit-m3 §11.5 已独立核 rootfs/镜像） | 补 audit-4 M3 报告或 lead 明确豁免并记录（`flash_exec_log §7` 注"audit-4 M3 由 audit-m3-kernel §11 覆盖/豁免"） |
| D10 | P3 | `x3_flash.py`：`sh()`/`_ubus()` 超时；`M3 NPU fw` 回退项依赖 PPE msg；`m3cmd` 40s；docstring 未提 28 项；`X3_ROOT_PW` 特殊字符 | 可选加固；在 `39`/`45` 等 buffer 下 40s 足够；M3 顶部 docstring/`--help` 补 M3 说明；doc 注 env 限制 |
| D11 | P3 | `m3_port_notes §8`（kernel 时间串 11:38:52 vs 16:00:57；"1238 文件"口径）；`out/build/` 内 `openwrt-sha256sums.txt` 等（已有）；`patches-m3` README | audit-m3 P2-c 已列 | 顺手改 |
| D12 | P3（待补） | `flash_exec_log §7`；`README §4` M3 构建记录；`RE_X3 §12` M3 上机；`00 导航`；救援包；归档/SHA256/zip | 待上机后补（lead 已列） | 刷后补；注意 `00 导航`/救援包/归档**当前不存在**（`find` 无 `00*`/rescue/救援）——用户"全部做好"应包含 |

---

## 6. 风险 / NO-GO 触发 / 失败决策树

### 6.1 已知风险（M3 特有）
1. **NPU 硬前提（最高，实机未知）**：`mt7915_dma_init` 无条件调 `mt7915_npu_init`；NPU 未 started/`airoha_ppe_get_dev` 失败 → `mt7915e` probe 失败 → **无 WiFi**（phy0/phy1/AP 不出现）。LAN/SSH/Web 应正常（`br-lan` lan1..4；192.168.1.13）→ **可 SSH 诊断并 `rollback --reboot`**。缓解：OpenNPU v8 与 EX530v 同源同 SoC（audit-m3 §3.4/§11.6）；固件哈希/加载时序已核；备选重编 mt76 去 NPU（`m3_port_notes §9.2`）。
2. **`airoha_qdma_wr` 魔数（LAN TX，静态不可解码）**：fork EN7523 新增 qdma0 写入（audit-m3 §3.3/§12.3 item 5）；同 SoC EX530v 在用 → 风险低但 X3 未实测；若 LAN 全断且 WiFi 也受影响 → 无 SSH → 串口/编程器（无串口 → 编程器）；**A 槽始终未写**（修砖需编程器/拆机，无法远程回 A——因 U-Boot 无自动回退且 flagB 有效会一直试 B）。**决策**：与 M1/M2 同级残余风险（已入 §8）；不阻塞 GO（audit-m3 静态 PASS、A 槽保留、已有 M1/M2 成功经验同内核基线）；第一时间验 LAN（ping/SSH/`ethtool -S`/iperf3）。
3. **首启 JFFS2 + NPU 时序**：NPU probe 于 rootfs 挂载前 → 固件 ENOENT → `-EPROBE_DEFER` + 1s 重试（`npu.c` `NPU_FIRMWARE_RETRY_MS=1000`）→ rootfs 挂载后 1s 内加载；若 1s 重试与 fw4/首次流撞上（AP 无流；路由测试时首流若在 NPU 就绪前 → CPU-direct 降级）→ 正常启动等待后无问题；`retry_times` 可查。
4. **WED attach 失败**：`mt7915_mmio_wed_init` 返回 0 → 普通 DMA；`mt76_wed_net_setup_tc` 返回 `-EOPNOTSUPP` → 被容忍 → flowtable 仍 `flags offload`（无软件回退）；`registered WED`/`WEDDBG` 缺 → postcheck 6/9 FAIL（明确）；WiFi 仍工作（无 WED TX offload）。→ 记录/决定重编/回 M2。
5. **fw4 回退软件**：仅当 `nft -c` 失败（如 WED active 但 `mtk_wed_device_setup_tc` 返回非 EOPNOTSUPP 错误 / PPE 驱动报错）→ `dmesg | grep -i 'Hardware flow offloading'` 出现、flowtable 无 `flags offload`；**28/28 可能仍绿（P2-B）** → 必须手工/新增断言核；出现后：功能降级（软件 flowtable 仍工作，WiFi/LAN 正常）；记录并决定修/回 M2。
6. **thermal/cpufreq 未知**：X3 eFuse/温度标定未实测；若 `thermal_zone0` 缺失或值异常（非 4–6 位）或 `cpufreq` 目录缺失 → postcheck 对应项 FAIL（26–27/28）；**处置**：先看 `dmesg`/`/sys/devices/system/cpu/cpu0/cpufreq`/`scaling_available_frequencies`；若属 X3 无标定/不支持 → 记 P2 已知限制（M3 "thermal/cpufreq"口径改为"X3 未标定/不可用"或禁用该功能），**不应仅因此回退**（非网络/启动问题）；但若温度 >100°C/panic → 立即回 M2。
7. **UART 未实测**：`8250_en7523` 20MHz 自算 115200（audit-m3 §4.5）；X3 无外露串口；不影响启动；仅救援能力（与 M1/M2 同：实际靠 A 槽/编程器）。
8. **sysupgrade 安全**：`platform_check_image` 74 → LuCI 不显示 Force、`-F` 亦被拒；`platform_do_upgrade` 1 → 不写 flash；**勿用 LuCI 刷写页**（即使误点也不会写 flash，但可能断网/重启）；保持文档。
9. **M3 首启慢**：kernel 大 + NPU 1s + JFFS2；`postcheck` 等 22(90s)+overlay(≈85–95s)；runbook 等 90–120s；若 22 超时 → 重跑（见 §2）。
10. **M3 基准/验证声明**：不得把 EX530v 数字当 X3 实测；不得在 AP 模式声称 PPE/WED/NPU 转发生效（仅"固件/NPU/WED 注册/flowtable 配置"）；路由/NAT 未做则如实写限制。

### 6.2 NO-GO 触发（刷后出现即停/回退）
- 连续 3 次（~5min）无 22/80/ping（且 LAN 灯/上游正常）→ M3 启动/LAN 异常 → **决策树 A**。
- SSH 可用但 WiFi 无（no phy/AP；`mt7915e` probe fail / NPU fail）→ **决策树 B**。
- kernel panic/oops/看门狗/温度 >100°C/持续 `QDMA timeout` → 立即 `rollback` 回 A（若 SSH 可用）或串口/编程器，保留 dmesg。
- postcheck 16 基础项失败（overlay 未就绪/`rootfs_data` 缺/`tclinux` 不符/Web 登录失败）→ 查 `mount`/`logread`/`dmesg`；`tclinux` 不符先确认是否传了 `--tclinux`；overlay 未就绪=JFFS2 失败（同 M2 回退 ramoverlay）→ 记录/重刷。
- 路由测试中管理面丢失 → 按 §4.1-2 恢复通道（有线笔记本/`jffs2reset`/重刷/rollback）。

### 6.3 失败决策树（简版）
```
M3 刷后（等 90–120s）:
├─ 无 ping/22/80（连续 ~5min，LAN 灯正常）:
│   ├─ 断电重启一次再等 90s → 仍无:
│   │    ├─ B 内核未起/LAN 死 → 无远程回退 → 串口(fhbootflag set 0)/编程器（A 槽未写）
│   │    └─ 若 U-Boot 回 A（flag 无效等）→ 原厂 A 可 telnet 后门/Web → 重刷
├─ SSH/Web OK:
│   ├─ postcheck 16 基础项 FAIL → 按项查（tclinux 参数？overlay/JFFS2？Web/rpcd？）→ 可改脚本或重刷
│   ├─ M3 项 FAIL：
│   │    ├─ NPU fw/RX、WED registered、NPU/WED debugfs 缺 → NPU/WED 异常：
│   │    │    ├─ WiFi 无（mt7915e probe fail）→ 诊断 dmesg；不可修 → rollback→A→重刷 M2（9012/切目录）或重编 mt76 去 NPU 再试
│   │    │    └─ WiFi 正常但 WED 未注册 → 记录；评估重编/回 M2
│   │    ├─ PPE offload setup FAIL 且 dmesg 有 CPU-direct → 降级（PPE 无 NPU）；评估/回 M2；无 forward 时本项应 not-triggered（P1-A 修后）
│   │    ├─ thermal/cpufreq FAIL → 记录/X3 不支持判定（非回退项，除非高温/panic）
│   │    └─ iperf3 FAIL → rootfs 缺包（不应；产物核过）→ 重刷/记录
│   ├─ 28/28（P1-A/P2-B 修后）→ 验收：Web/中文/持久/二启/WiFi 40/80/客户端/路由测试/基准/30min → 记录
│   └─ 需要回退：`rollback --reboot`（SSH）→ stock A（`postcheck --mode auto`）→ 重刷 M3 或 M2
```

---

## 7. 最终判定与建议执行序

### 7.1 GO/NO-GO
- **M3 镜像/产物**：**PASS**（独立复核 + audit-m3 §11/§12 一致）。
- **刷写/回退/门禁路径**：**GO**（rollback 不依赖 out；9010 服务 M3 已核；flash 校验/容量/尾块/rootfs_data/A 槽保护/回归均成立；M2 回退需切 HTTP 服务——文档补）。
- **M3 postcheck 门禁**：**当前 NO-GO → 修 P1-A 后 GO**（P1-A：`M3 PPE offload setup` 在 AP/桥接模式必 FAIL → 健康 M3 27/28；修脚本 ~10 行：`successfully` OR not-triggered；`CPU-direct` FAIL；**不重编镜像**）。**建议同批修 P2-B**（flowtable `flags offload` + 无 `Hardware flow offloading` 断言，或强制手工核）。
- **验收/基准**：**条件通过**——`M3_acceptance` 定稿、`benchmark`/`x3_bench.py` 修 iperf3 解析与路由恢复、路由测试 uci/恢复通道写清（P2；刷前或刷后立即）。
- **文档**：P2 清单（D1–D9）刷前改（纯文档/脚本）；P3（D10–D12）随手/刷后。
- **最终**：**条件 GO for M3 flash**：
  1. **必须（刷前，host-only）**：修 P1-A（+建议 P2-B）；D1 文档口径（PPE AP 不触发）；D3 `§8` M3 知情项；D2 M2 回退 HTTP；D4 `M3_acceptance` 定稿；D6 `x3_bench.py` 修；D5 benchmark 状态/恢复；D7 `out/说明`/`README-M3`；D8 状态；D9 audit-4 M3 豁免/补。
  2. **用户确认**：`§8` 更新版（M3 flash、NPU 硬前提/无 WiFi 风险、路由测试维护窗口+恢复、30min、M2 回退、勿用 LuCI 刷写页、A 槽不动、失败=串口/编程器）；路由测试是否做（用户配合/客户端/窗口）。
  3. **执行**：`rollback --outdir out --port 9010 --reboot`（当前 M2，SSH）→ 等 90s → `postcheck --mode auto`（stock A；`auto` p=80/23→stock）→ **直接** `flash --outdir out --port 9010 --reboot`（不跑 preflight 全量/stockB/write-test）→ 等 90–120s → `postcheck --mode openwrt --tclinux 0x436f58,0x6d5c,0x42fe87,0xcc,0x536d82` → 期望 **28/28**（修复后；AP 模式 PPE 项=not-triggered PASS）→ 验收（§4）→ 二次重启再 28/28 → 基准 → 路由/NAT 可选 → 记录 `flash_exec_log §7`、更新 README/RE_X3/说明/benchmark/00 导航/救援包/归档/audit 闭环。
  4. **若坚持"文档零 P2 才刷"**：按 D1–D9 全改（~30–45min，无重编）→ 再刷。
- **NO-GO 触发**：§6.2（启动/LAN 失败、NPU fail 且不可接受、panic/高温、16 基础项失败未解释、P1-A 未修却按 28/28 验收）。

### 7.2 直接给 lead 的 5 条行动项
1. **改 `x3_flash.py:504`（P1-A）**：`PPE offload setup` 接受 `successfully`（PASS）或未出现且无 `CPU-direct`（PASS+note "AP/bridge: not triggered; routed test only"）；`CPU-direct` 必 FAIL；同步 `flash_plan §7.7:112`/`audit_m3 §12.3`/`M3_acceptance` 表述（AP 默认不出现是正常）。
2. **加 P2-B 断言/强制手工**：`nft list flowtables` 含 `flags offload` + `dmesg`/`logread` 无 `Hardware flow offloading`（或明确 28/28 不覆盖 hw offload；路由测试时必查）。
3. **修 `x3_bench.py` iperf3 解析**（X3 无 python3 → JSON 拉回主机解析；CPU 用 T/C/D 主机算）；`benchmark` 方法/状态/恢复改（"重启恢复 AP"错）；M2 对照建议 `/tmp` 拷贝 iperf3 或注明工具差异。
4. **路由/NAT 测试计划写细**（`M3_acceptance`）：WAN=LAN4 DHCP / LAN=lan1..3+WiFi 192.168.2.1/24+DHCP / masq / forward；**恢复通道=有线笔记本接 lan1（192.168.2.x）→ SSH 192.168.2.1**；恢复=`jffs2reset -y`/备份还原/`rollback→flash`（**不是重启**）；客户端=笔记本 iperf3（手机仅下行 HTTP）；测完先恢复默认 AP 并确认 16/16 再继续；不做则如实写限制。
5. **文档**：`§8` 加 M3 知情/授权；M2 回退 HTTP 切服务；`M3_acceptance` 定稿（去"草稿"、`--tclinux` 值、28 项、PPE/CPU-direct、路由/恢复、iperf3）；`out/说明`（"原厂 Web 口令"、自动格式化、待审→已审、PPE/`--tclinux`）；`out/README-M3`（不存在引用/未触碰措辞）；`M2_M3_plan`/`README`/`RE_X3` M3 状态；audit-4 M3 补/豁免；刷后 `flash_exec_log §7`/`00 导航`/救援包/归档。

### 7.3 未核/声明
- 未核（须刷后/范围外）：M3 真机启动/NPU/WED/PPE/thermal/cpufreq/40-80MHz/iperf3/路由 NAT/30min；`M3 PPE` AP 行为为**源码级确定**（§0.2-1）但未实机日志；thermal/cpufreq X3 实值；`NPU fw version` 实机（OpenNPU v8 源码支持 ✓）；网卡 `mt7915e`/`hif` 绑定；UART；`audit-4` M3 报告；`00 导航`/救援包/归档；benchmark M3 数字。
- 状态声明：未写设备（只读 `postcheck auto`/`openwrt --tclinux`（M2 上 16/16 与 15/16 各一次）、SSH 只读采样、`curl` 9010/9011）；未 reboot；未改文件（仅新增本文件）；未用 REA MCP。当前设备仍 **M2 在 B 槽**（`/proc/version` 6.18.54；mtd7/10=M2；mtd1ro/2ro=40e5；A 槽 stock；overlay/flowtable 如上；`/etc/_wtest` 已删、ubus 测试会话自然过期）。
