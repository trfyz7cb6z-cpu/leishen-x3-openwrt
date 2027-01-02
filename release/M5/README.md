# 雷神 X3（SR3101FA / EN7523）OpenWrt — M5 预编译镜像

> **公开仓库 vs 私有归档**：公开仓库的 `release/` 目录里**只有本 README 与 `SHA256SUMS.txt`**（无 `.pad`/`flag` 二进制），在公开仓目录里直接执行 `sha256sum -c` 或 `flash` 会因缺二进制失败；含 pad/flag 的完整版本仅随私有归档提供（或自行构建）。


> 版本 **M5 终版**（2027-01-02 03:4x 刷入验证；`postcheck` 41/41；five `[0x456890,0x6d5c,0x44f7bf,0xcc,0x5ce1ee]`）。首刷/上一版 = M4 终版（`release/M4/`）。
> 适用：雷神 X3（FiberHome SR3101FA_R1A，EN7523 + 2× MT7916）。**先在原厂固件上备份全部 mtd（见 `docs/BACKUP.md`）**。

## 文件
| 文件 | 用途 |
|---|---|
| `KernelB.pad` | 写入 B 槽 mtd7（5,242,880B；= M4 #4 内核 Image 14,778,880B `9a11bb64…` + HDR2/FIT 封装；内核补丁与 M4 相同） |
| `RootfsB.pad` | 写入 B 槽 mtd10（29,360,128B；= root.squashfs 6,087,150B `e78d8589…` + 封装/0x1b4 尾） |
| `flag-A.bin` / `flag-B.bin` | 升级槽位标志（512B 扇区；原厂/本项目写 flag 用） |
| `SHA256SUMS.txt` | 校验（KernelB.bin 4,549,008 `51d6fcdb…` / pad `5c148009…`；RootfsB.bin 6,088,034 `430cb7cf…` / pad `199f419e…`） |


## 刷写
与项目 `tools/x3_flash.py` 配套（在 B 槽 OpenWrt 上运行 `flash`；或先 `rollback` 回原厂再用原厂 telnet 后门）：
```sh
python3 tools/x3_flash.py rollback --outdir release/M5 --port 9010 --reboot      # 回原厂（A 槽）
# 原厂下开启 telnet 后门后：
python3 x3_flash.py flash --outdir <pack-dir> --port 9010 --reboot               # 刷 B 槽
python3 tools/x3_flash.py postcheck --mode openwrt --tclinux 0x456890,0x6d5c,0x44f7bf,0xcc,0x5ce1ee
```
**注意**：本镜像 rootfs 快照里含本机默认 WiFi SSID/口令与 root 口令哈希（`/etc/config/wireless`、`/etc/shadow`）；第三方设备请自行修改或使用归档源码重建（公开仓不含二进制）。先备份原厂全部分区（`docs/BACKUP.md`）。

## M5 相对 M4 #4 的变更（仅 rootfs 的 offload 守护与配置；内核零改动）
- `x3-offloadd` v6.3（82,748B `70c73e95…`）：默认 `min_tcp=1`（单流 TCP 也硬件卸载）；`single=1` 抗抖动守卫（峰值≥280 且连续 ≥3 秒低于 120 Mbps、样本间隔≤2s 才删规则回退 CPU 并冷却该 5 元组 300s）；`min_udp` 可配；已安装规则保留至 60s TTL（不再 20s 拆装）；pref 满改为退避不淘汰健康流；`strtol` 严格配置解析；`collapse_mbps` 10..279。
- `etc/x3-offloadd.conf` 默认：`min_tcp=1 min_udp=1 single=1 collapse_mbps=120 collapse_secs=3 diag=0`。
- 实测（`../../docs/reports/raw/m5_single_udp_evidence.txt`）：本地单流 HW 均 802 vs CPU 461 Mbps（+74%）；公网单流 USTC 663/464、511/335，SJTU 393/322；8 流 IPv4 ~990 / IPv6 ~1010；UDP v4 950M HW 940/1% vs CPU 840/11%，IPv6 900M HW 893/0.7% vs CPU 692/23%；重启×2、STA churn、`postcheck 41/41`。
- 审核：`docs/reports/m5_audit_code_round1.md`（GO-with-fixes）→ 修复 → `m5_audit_code_round1_recheck.md` **GO**；文档/归档/仓库 `m5_audit_docs_round1.md`。
- 边界：路由模式 offload **已实测可用**（`x3-mode router` 下 fw4 nft flowtable `flags offload` 自动 HNAPT 卸载：单流 930 Mbps / 4 流 940 vs 软件 flowtable 358/367；见 `M3_acceptance §27`、`raw/m5_route_mode_evidence.txt`）；>48 活跃 TCP 退避等 TTL；源自身拥塞时 HW 也随源波动；UDP 压测需客户端足够 socket 缓冲。
