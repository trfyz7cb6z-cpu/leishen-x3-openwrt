# 雷神 X3（SR3101FA / EN7523）OpenWrt — M4 预编译镜像

> **公开仓库 vs 私有归档**：公开仓库的 `release/` 目录里**只有本 README 与 `SHA256SUMS.txt`**（无 `.pad`/`flag` 二进制），在公开仓目录里直接执行 `sha256sum -c` 或 `flash` 会因缺二进制失败；含 pad/flag 的完整版本仅随私有归档提供（或自行构建）。


> 版本 **M4 终版**（2027-01-01 15:1x 首刷；**2027-01-02 01:5x 审核复核修复后重建重刷**；`postcheck` 41/41（等 2.4G +90s 延迟）；five `[0x456f04,0x6d5c,0x44fe32,0xcc,0x5ce232]`）。
> 适用：雷神 X3（FiberHome SR3101FA_R1A，EN7523 + 2× MT7916）。**先在原厂固件上备份全部 mtd（见 `docs/BACKUP.md`）**。

## 文件
| 文件 | 用途 |
|---|---|
| `KernelB.pad` | 写入 B 槽 mtd7（5,242,880B；= M4 内核 Image 14,778,880B + HDR2/FIT 封装） |
| `RootfsB.pad` | 写入 B 槽 mtd10（29,360,128B；= root.squashfs 6,087,218B + 封装/0x1b4 尾） |
| `flag-A.bin` / `flag-B.bin` | 升级槽位标志（512B 扇区；原厂/本项目写 flag 用） |
| `SHA256SUMS.txt` | 校验 |

> 公开仓库（`leishen-x3-openwrt`）不随仓分发二进制 pad（含设备默认口令/MAC 校准）；仓库 `release/M4/` 仅保留 README + SHA256SUMS 元数据，见仓库 `release/README.md`。

## 刷写
与项目 `tools/x3_flash.py` 配套（在 B 槽 OpenWrt 上运行 `flash`；或先 `rollback` 回原厂再用原厂 telnet 后门）：
```
python3 tools/x3_flash.py flash --outdir release/M4 --port 9010 --reboot
# 刷后（~150s）：
python3 tools/x3_flash.py postcheck --mode openwrt --tclinux 0x456f04,0x6d5c,0x44fe32,0xcc,0x5ce232   # 41/41
```
刷写前请读 `docs/BACKUP.md`（备份/回滚/救砖）与 `CHANGELOG.md`。

## M4 审核修复（终版，相对 15:1x 首刷）
- 内核：组播哈希 `V^0xc0`；同键比较含 UDP/VLAN/PPPoE 位；keepalive 副本（0x13/0x14/0x15）丢弃前刷新 FoE 时间戳（76s 长流实测 entries 保持 BND/ts 刷新）；7523 L2 bridge 规则拒绝；`flush_sram` 步长、原子计数、`MODULE_PARM_DESC`/范围校验、debugfs `smac_id/pppoe`、`x3_ipv6_offload=0` 同时拒绝 IPv6 规则与 LRO。
- 守护 v5（`e823b767…` 82,732B）：64 位时间（不再 24.85 天回拨）；非 bulk 驻留 5s + 满表淘汰（`full/evict` 计数）；3 次失败后 300s 长退避（不永久拉黑）；守卫采样修正（不再 10s 假低速；真坍缩 96/peak 490 → 2s 回退，稳定 930Mbps 无误触）；`run_tc` stderr 排空；长度/分片/载荷校验；dmac 入流 key；init 交 procd（restart 0s、无重生风暴、clsact 仅删自有）；SIGPIPE 忽略。
- 脚本：新增 `/etc/init.d/x3-bridge-ra`（S34，早于 odhcpd）修旧 overlay 升级窗口；修 `x3-ipv6`/`x3-bridge-ra` 的 `USE_PROCD=0` 误用（开机不执行 P1）；`x3-ipv6 prefer4` 跨重启生效；`x3-mode router` 恢复 `ra/dhcpv6=server`；mode 文件原子写、空/非法按 on。
- 审核：`audit_m4_kernel.md`（P0 0/P1 0/P2 4/P3 8/P4 6）、`audit_m4_daemon.md`（P0 0/P1 0/P2 5/P3 6/P4 10），全部修复并复测；详见 `M3_acceptance.md §25.10`。

## M4 变更（相对 M3l）
- **IPv6 硬件 offload（突破）**：修复 EN7523 64B `IPv6_5T` 布局/哈希/绑定，硬件 5T 转发支持 IPv6；`x3-offloadd` 自动学习 IPv6 TCP/UDP 下行并装 `protocol ipv6` tc-flower 规则；公网 IPv6 8 流实测 **逐秒均值 936 / 稳态 ~1006 Mbps**（CPU 逐秒均值 725 → HW 936，+29%；历史 IPv6 仅 306–338）。
- **keepalive 副本丢弃**：EN7523 RX 现代路径对 reason 0x13/0x14/0x15 的 keepalive 副本直接释放（对齐原厂 hw_nat `PpeRxHandler` 返回 1），不再二次注入协议栈（参数 `x3_drop_ka=1`）。
- **IPv6 客户端 RA 竞争修复**：AP 桥接模式（无 `network.wan`）下由 `/etc/x3-ipv6 bridge-ra`（开机 S95 调用）关闭本机 odhcpd 的 RA/DHCPv6（`dhcp.lan.ra/dhcpv6=disabled`），客户端默认路由回到上游光猫 `fe80::1`，IPv6 直通稳定。
- 其余：模块参数 `x3_ipv6_offload`（默认 1，0=关闭 IPv6 offload）、`x3_ipv6_smac_id`（默认 0x10）；调试打印清理。
- 回归：首刷 IPv4 8 流 888 均（稳态 ~1005–1025）/4 流 748/本地 -P4 894/-P1 380；终版 8 流 IPv4 ~1000、IPv6 ~1000（逐秒 948–1019）；重启×2、单流守卫、UDP、STA churn、76s 长流老化、IPv6 门控、`x3_ipv6_offload=0`、init restart 0s 全部通过（`§25.10`）。

## 说明
- 含 **GPL 源码构建**的内核（6.18.64 fork + 本项目补丁，源码与补丁在 `patches/`）与 OpenWrt rootfs（含 `x3-offloadd` C 守护、`x3-ipv6`/`x3-wifi24`/`x3-mode` 等本项目脚本）；升级封装头（HDR2/FIT/`tclinux_info`）按本机原厂格式（仅兼容升级协议），**不含原厂内核/rootfs 代码**。
- **WiFi 校准**：rootfs 内 `/lib/firmware/mediatek/mt7916_eeprom.bin` 为本机原厂 4K（注意：当前驱动启动时 `eeprom load fail, use default bin` 回退默认 bin，WiFi 正常起 AP）；如需用自己机器的校准见 `docs/BACKUP.md §3.4`。
- A 槽原厂保留（刷写只写 B 槽）；`rollback` 可回原厂。
- 已知限制见 `../../docs/reports/M3_acceptance.md §25.9`、`CHANGELOG.md` M4 节。
