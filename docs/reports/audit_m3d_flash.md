# 审核报告：M3d 刷写与验收（2026-12-31 13:5x–14:12）
- 对象：`reports/flash_exec_log.md §10`、`reports/raw/`（本轮执行输出）、设备当前态（B 槽 M3d）。
- 方法：核对刷写前后 SHA 读回、A 槽不变性、两次 postcheck 33/33、持久化项、残留清理、回退路径；结合实机复核（SSH）。
- **结论：GO（无 P0/P1；P2 记录如下）**。

## 1. 刷写链路
| 步骤 | 证据 | 结果 |
|---|---|---|
| 回退到原厂 A | `rollback --outdir out --port 9010 --reboot`：flag-A.bin sha 250e4347…；mtd1ro/mtd2ro 均 28c910a5…；`postcheck --mode auto` → `stock A 2024-04` | PASS |
| 刷 M3d | `flash --outdir m3-work/m3d/pack --port 9010 --reboot`：KernelB.pad sha 8ed42ddb…（mtd7ro 读回一致）；RootfsB.pad sha 99ae87f2…（mtd10ro 读回一致）；flagB/flagA 40e51ca7…；`ALL WRITES VERIFIED`；A 槽 mtd3/mtd6 未动 | PASS |
| 等待/启动 | 等 165s（5G ch36 HE160 DFS CAC 60s） | PASS |
| clean 首启 postcheck | `postcheck --mode openwrt --tclinux 0x43cb68,0x6d5c,0x435a97,0xcc,0x5c9672` → **33/33 PASS** | PASS |
| 二次重启 postcheck | 写 `/etc/_m3dmarker` + `uci description=M3d-persist` → 重启 → **33/33 PASS** | PASS |
| 持久化 | marker/desc、mediaurlbase=/luci-static/maofan、themes.Maofan、maofan interval=5、tc、collector 运行、ko `acf62b82…`、eeprom `606fa754…`、`npu_rx=N/wed=Y`、5G ch36 160MHz/2.4G ch9 40MHz、overlay+jffs2 | PASS |
| 残留清理 | `/root` 空（rm_*/rm_backup 已随重刷清除）；`/www/_tab`、`/tmp/coaltest.ko`、`/tmp/x3-l2offload.*` 不存在；`/usr/sbin/x3-l2offload` 不存在；`/etc/rc.d` 仅 `S95maofan-collector` 新增 | PASS |
| marker 清除 | `/etc/_m3dmarker` 删除、`system.@system[0].description` 清空 | PASS |

## 2. 问题与处置
- **P2-1（脚本提示文案）**：`x3_flash.py` 的 flash 成功提示仍写"M3c… tclinux 0x436f58…"，本轮为 M3d 新值（0x43cb68…），以 `postcheck --tclinux` 显式参数为准；文档已写清新五元组。→ 记录；脚本未改（属通用工具，避免影响历史命令）。
- **P2-2（overlay 语义）**：重刷 RootfsB 后 overlay 为全新（本轮 `/root/rm_*.sh` 等测试文件消失、`_m3dmarker` 首启不存在），与"M3d 重刷清 overlay"一致；运行态 `mtd10ro` ≠ pad（overlay 重叠）不用于校验，已沿用 M3c 口径。
- **P2-3（回退演练范围）**：本轮实测了 A 槽 `rollback` 与 M3d 重刷；未实际回退 M3c/M3b/M2（镜像备份 `out-m3c-20261231/`、`out-m3b-20261231/`、`out-m2-20261230/` 均已验证可解析；M3c 备份 verify PASS）。
- 无 P0/P1。

## 3. 未复测
- iPhone/联通 App（需用户设备）；MaoFan 仪表盘人眼观感；router-mode 已还原；`wed=0` 组合。
