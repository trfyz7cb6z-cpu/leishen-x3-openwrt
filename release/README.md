# 预编译发布物（release/）

> **公开仓库只保留各版本 README + SHA256SUMS.txt 元数据；二进制 pad / flag 不随公开仓分发**（rootfs 内含本机默认 WiFi SSID/口令与 root 口令哈希；私有归档/本机 `out/` 有完整 pad）。见 `docs/SANITIZATION.md`。

| 版本 | 日期 | five | 说明 | 目录 |
|---|---|---|---|---|
| **M6 #5**（当前） | 2027-01-02 19:2x | `0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742` | Round-3 复验剩余项全量整改（内核 R3 3 项；守护 v6.6 两遍合并/冲突跳过/help 锁前/cleanup 快清；脚本逐文件原子恢复/boot_id 计时器/恢复锁/V5；深度脱敏；互联网多流 986/972 Mbps） | `M6/` |
| M6 #4（历史） | 2027-01-02 15:1x | `0x455880,0x6d5c,0x44e7af,0xcc,0x5d46b2` | Round-2 五路复审全量整改（内核 flowtable 超时/owner 隔离/VLAN 拒绝；守护 v6.5；脚本原子恢复/prefer4 持久） | 无独立目录（历史） |
| M5 终版 | 2027-01-02 03:4x | `0x456890,0x6d5c,0x44f7bf,0xcc,0x5ce1ee` | 单流 TCP 默认硬件卸载 + 抗抖动守卫；单流/UDP“限制”根因纠正；内核同 M4 #4 | `M5/` |
| M4 终版 | 2027-01-02 01:5x | `0x456f04,0x6d5c,0x44fe32,0xcc,0x5ce232` | IPv6 硬件 offload 突破 + keepalive 刷新 + RA 修复 + 两轮审核修复 | `M4/` |
| M3l | 2027-01-01 18:1x | `0x454560,0x6d5c,0x44d48f,0xcc,0x5cd836` | 单流安全 offload/坍缩守卫/diag/56 并发 | `M3l/` |

- **私有归档 / 本机工作区**：每个版本目录含 `README.md`、`SHA256SUMS.txt`、`KernelB.pad`、`RootfsB.pad`、`flag-A.bin`、`flag-B.bin`；在版本目录内 `sha256sum -c SHA256SUMS.txt` 可全过。
- **公开仓库**：仅含 `README.md` + `SHA256SUMS.txt`（无 `.pad`/`flag` 二进制）。因此公开仓内执行 `sha256sum -c` 会报缺文件属预期，不要据此执行 `flash`；`x3_verify_release.py` 默认检查 `out/` + `release/M6/`（带 pad 的本机/私有归档环境），默认预期 `OK - 0 issues`。
