# NOTICE — 第三方组件与参考

本仓库是**独立**的移植与逆向工程记录，不包含下列第三方二进制/源码（仅引用或给出获取方式）：

| 组件 | 许可 | 说明 |
|---|---|---|
| Linux kernel 6.18.x | GPL-2.0-only | 内核补丁（`patches/kernel/`）按 GPL-2.0-only 发布 |
| OpenWrt | GPL-2.0-only | 移植改动（`patches/openwrt/`）按 GPL-2.0-only 发布；基线 fork：`sirherobrine23/openwrt` airoha 分支 |
| mt76 / mac80211（无线驱动） | BSD-3-Clause / GPL-2.0（双许可） | 随 OpenWrt 构建；本仓库仅含 `mt76-npu-rx-module-param.patch` |
| OpenNPU（EN7523 NPU 固件 `en7523_kite_npu_*.bin`，v8.0.0 KITE） | 见上游 | **不随本仓库分发**；从上游 OpenNPU 项目获取 |
| `realldz/econet-42x6-openwrt` | 见上游 | 参考板级支持（EN7523 早期移植），本仓库不含其代码 |
| iproute2 6.1.0（`tc`） | GPL-2.0 | 仅作为工具构建（说明见 `patches/kernel/README.md`），不随本仓库分发二进制 |
| iperf3 3.22.2 | BSD-3-Clause | 测速工具，不随本仓库分发 |
| luci-theme-maofan v1.3.6（第三方 LuCI 主题/仪表盘） | 见上游 `huladabang/luci-theme-maofan` | **不随本仓库分发**；`patches/maofan/SHA256SUMS.txt` 仅记录当时使用的 ipk 哈希 |
| MediaTek MT7916 固件 / 原厂 WiFi EEPROM 校准 | MediaTek / 设备自有 | **不随本仓库分发**；从 OpenWrt 固件包或你自己的设备获取 |
| 原厂固件（KernelA/B、RootfsA/B、mtd 备份） | FiberHome/雷神 版权 | **不随本仓库分发**；`x3_image_pack.py` 需要你自己的设备 dump |

本仓库的文档/报告中引用的原厂模块名（`hw_nat`、`mt_whnat`、`eth` 等）与反汇编/内存分析结果属于**互操作性研究**记录，未包含原厂代码/二进制。

脱敏说明见 `docs/SANITIZATION.md`。
