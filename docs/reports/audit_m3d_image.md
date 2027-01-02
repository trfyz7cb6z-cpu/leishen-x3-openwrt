# 审核报告：M3d 镜像（M3c + MaoFan + tc/内核 tc 模块）
- 审核对象：`x3-owrt/out/`（= `m3-work/m3d/pack/`，`m3d-rootfs`、`build/Image`、`build/en7523-sr3101fa.dtb`、`build/root.squashfs`）、`m3-work/m3d/`、`m3-work/m3d-rootfs`、`m3-work/openwrt/target/linux/airoha/config-6.18` 追加项。
- 方法：逐项复核（非只读文档）：`out/SHA256SUMS.txt` 校验、`x3_verify_out.py` 复跑、FIT/HDR2 字段核对、rootfs 权限/残留扫描、模块 vermagic、tc 版本/哈希、MaoFan 文件清单与配置、M3c 备份可验证性。原始输出：`reports/raw/m3d_audit_checks.txt`（14:11:21）。
- **结论：GO（无 P0/P1；P2 记录如下）**。

## 1. 通过项
| 项 | 证据 | 结果 |
|---|---|---|
| out 6 产物 SHA | `sha256sum -c SHA256SUMS.txt` → 6/6 OK（KernelB.bin 526a1638…、RootfsB.bin 8dea8529…、KernelB.pad 8ed42ddb…、RootfsB.pad 99ae87f2…、flag-B c5f38437…、flag-A 250e4347…） | PASS |
| 镜像结构/自检 | `x3_verify_out.py --outdir out --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb` → `B tclinux_info five: ['0x43cb68','0x6d5c','0x435a97','0xcc','0x5c9672']`；HDR2 total 0x43cc68/crc 0x45309bad/fit_total 0x43cb68/koff 0x6d5c/klen 0x435a97；RootfsB total 0x5c99e6/off_strings 0x5c97e4/data@0xcc len 0x5c9672/bytes_used 6,067,826；`RESULT: PASS` | PASS |
| 容量 | KernelB.bin 4,443,240 < 0x500000（余 799,640）；< 0x4E0000 余 668,568；rootfs 6,067,826 ≤ 0x6fff34（余 1,273,026）；rootfs 末尾 0x5c9672 对应绝对 0x2e8c672 < 0x3000000 | PASS |
| 内核与 M3c 的关系 | `Image 14,778,880B sha 31bd3ec6…`（M3c 为 14,778,816B 52997093…，+64B，来自追加 4 个 tc 配置项）；`dtb` 未变 6640028f…；M3c 备份 `out-m3c-20261231/` `x3_verify_out.py` 仍 PASS（KernelB.pad 8a50f533…/RootfsB.pad cf281bfd…） | PASS |
| rootfs 权限 | 1,289 项：1286×755、2×644（modules.conf、mt7916_eeprom.bin）、1×600（authorized_keys）；无其它 mode（fnOS `<vol1>` cp 丢权限 P0 未复发） | PASS |
| rootfs 残留 | 无 `x3-l2offload`/`rm_on`/`coaltest`/`_m3dmarker`/`_wifitest`/`_tab/`/`_keep_router`（L2 试验守护未进镜像） | PASS |
| 新内核模块 | `act_mirred.ko 14,184B`、`cls_flower.ko 54,140B`、`sch_ingress.ko 11,776B`；vermagic 均 `6.18.64 SMP mod_unload ARMv7 p2v8`（与内核一致）；已 strip | PASS |
| tc | `/usr/sbin/tc` 309,700B sha `a2fc99a1483a…`；实机 `tc -V` → `tc utility, iproute2-6.1.0`；`tc qdisc add dev eth0 clsact` + `flower … action mirred egress redirect` 实机 rc=0（见 `audit_m3d_wifi.md`） | PASS |
| MaoFan | 41 个 maofan 文件（三件套 + stun）；`/etc/rc.d/S95maofan-collector` 存在；`/etc/config/luci` mediaurlbase=/luci-static/maofan、themes.Maofan；`/etc/config/maofan` interval=5；实机 `ubus call maofan snapshot` 返回 JSON、`/luci-static/maofan/cascade.css` 200/47,630B（`audit_m3d_wifi.md`） | PASS |
| 内核配置来源 | `target/linux/airoha/config-6.18` 追加 `CONFIG_NET_CLS_ACT=y`、`NET_SCH_INGRESS=m`、`NET_CLS_FLOWER=m`、`NET_ACT_MIRRED=m`；`logs/build10-tc.log` `BUILD_RC=0`（13:04–13:19） | PASS |

## 2. 问题与处置
- **P2-1（文档）**：`out/说明.txt`/`README-M3.txt` 为 M3c 文案，已在本轮追加 M3d 段（顶部）并保留 M3c 历史值。→ 已处理。
- **P2-2（可复现性）**：tc 为手工交叉编译（iproute2 6.1.0，无 ematch/ipt，`libbpf` 用 1 行 stub 返回 NULL），构建步骤记录在 `patches-m3d/README.md`；未纳入 OpenWrt 包体系（本镜像 rootfs-only 重打包流程）。→ 已记录；可复现（源码/命令在文档）。
- **P2-3（MaoFan 采集器 CPU）**：collector 空闲 +5–8% CPU（8s A/B）；`interval` 已从默认 3s 调为 5s；吞吐 A/B 无系统差异（方差主导）。→ 已调参并记录；不再降频（仪表盘实时性依赖 5s）。
- **P2-4（L2 offload 未发布）**：`x3-l2offload` 守护未进镜像；`patches-m3d/` 保留源码与试验记录，避免"半成品功能"上线。→ 已处理。
- 无 P0（无法启动/砖/安全边界破坏）、无 P1（核心功能不可用/数据错误/文档误导性结论）。

## 3. 与 M3c 审核的关系
- M3c 轮2 的 P0（rootfs 0700）在本轮重建中复核为 0（上表）；M3c 轮2 P1（iPhone 证据口径）在 M3d 文档中保持"未复测"口径。
- 本轮未改变无线/安全边界（hostapd root-in-jail、admin/change-me-wifi、root 口令、authorized_keys 1 行新 key 均延续 M3c）。
