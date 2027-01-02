# 雷神 X3（SR3101FA / EN7523）OpenWrt — M3l 预编译镜像

> **公开仓库 vs 私有归档**：公开仓库的 `release/` 目录里**只有本 README 与 `SHA256SUMS.txt`**（无 `.pad`/`flag` 二进制），在公开仓目录里直接执行 `sha256sum -c` 或 `flash` 会因缺二进制失败；含 pad/flag 的完整版本仅随私有归档提供（或自行构建）。


> 版本 **M3l**（2027-01-01 17:2x 刷入验证；`postcheck` 41/41；five `[0x454560,0x6d5c,0x44d48f,0xcc,0x5cd836]`）。
> 适用：雷神 X3（FiberHome SR3101FA_R1A，EN7523 + 2× MT7916）。**先在原厂固件上备份全部 mtd（见 `docs/BACKUP.md`）**。

## 文件
| 文件 | 用途 |
|---|---|
| `KernelB.pad` | 写入 B 槽 mtd7（5,242,880B；= M3i 内核 Image 14,778,880B + HDR2/FIT 封装） |
| `RootfsB.pad` | 写入 B 槽 mtd10（29,360,128B；= root.squashfs 6,084,662B + 封装/0x1b4 尾） |
| `flag-A.bin` / `flag-B.bin` | 升级槽位标志（512B 扇区；原厂/本项目写 flag 用） |
| `SHA256SUMS.txt` | 校验 |

## 刷写
与项目 `tools/x3_flash.py` 配套（在 B 槽 OpenWrt 上运行 `flash`；或先 `rollback` 回原厂再用原厂 telnet 后门）：
```
python3 tools/x3_flash.py flash --outdir release/M3l --port 9010 --reboot
# 刷后（~150s）：
python3 tools/x3_flash.py postcheck --mode openwrt --tclinux 0x454560,0x6d5c,0x44d48f,0xcc,0x5cd836   # 41/41
```
刷写前请读 `docs/BACKUP.md`（备份/回滚/救砖）与 `CHANGELOG.md`。

## 说明
- 含 **GPL 源码构建**的内核（6.18.64 fork + 本项目补丁，源码与补丁在 `patches/`）与 OpenWrt rootfs（含 `x3-offloadd` C 守护、`x3-ipv6`/`x3-wifi24`/`x3-mode` 等本项目脚本）；升级封装头（HDR2/FIT/`tclinux_info`）按本机原厂格式（仅兼容升级协议），**不含原厂内核/rootfs 代码**。
- **WiFi 校准**：rootfs 内 `/lib/firmware/mediatek/mt7916_eeprom.bin` 为本机原厂 4K（注意：当前驱动启动时 `eeprom load fail, use default bin` 回退默认 bin，WiFi 正常起 AP）；如需用自己机器的校准见 `docs/BACKUP.md §3.4`。
- A 槽原厂保留（刷写只写 B 槽）；`rollback` 可回原厂。
- 已知限制见 `../../docs/reports/M3_acceptance.md §24.9`、`CHANGELOG.md` 末节。
