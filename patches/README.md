# patches/ — 补丁与脚本

| 目录 | 内容 |
|---|---|
| `openwrt/` | X3 移植的 OpenWrt 改动：`m3-x3-fork-changes.patch`（相对 `sirherobrine23/openwrt` airoha 分支 `ae8dff00c5…`；含 X3 板级 DTS、`02_network`、首启 `99_x3_setup`、`wireless`、`image/en7523.mk`、`config-6.18`、`platform.sh` 等；默认口令/MAC/公钥已占位）、`m3-x3.config`（`.config`）、`m3-x3-config-seed`、`kernel-git-90c10c1bc-TEXT_OFFSET-0x88000.patch`、`wifi-cal/`（`npu_rx` 补丁与说明，不含 EEPROM 二进制）、`wifi-ap-only/`（wpad/mac80211 修复） |
| `kernel/` | 内核补丁：当前全量 **`m6-kernel.patch`**（单独应用，勿叠加 `airoha_ppe-l2-bind.patch`）；`m5-kernel.patch`（= `m4-kernel.patch`）与 `m3*-kernel.patch` 为历史里程碑；`airoha_ppe-l2-bind.patch` 仅作 M3d 历史参考。说明见 `kernel/README.md` |
| `rootfs/` | 当前 rootfs 自定义文件全集与路径映射：`README.md` 给出每个文件对应的设备内路径（含守护源码 `x3-offloadd.c` v6.4、`x3-ipv6`、`x3-mode`、init、默认 `dhcp`/`firewall`、sysctl、hotplug 等） |
| `experiments/` | 900Mbps 追因用的历史实验脚本与补丁：`x3reg.c`、`x3poke.c`、`x3-offload-experiments*.patch`（含 m3t/m3y/m3z 等）、各类测量 `.sh`（参数已改为环境变量 `ADB_SERIAL`/`SRC_MAC`/`DST_MAC`）。说明见 `experiments/README.md` |
| `maofan/` | 第三方 MaoFan 包的上游 SHA256 清单与 `README.md`（**安装包本身不随仓库分发**） |

说明：
- 补丁生成时的目录基准不一（部分相对 OpenWrt 根，部分 `a/drivers/…`），应用前先看补丁头的 `---`/`+++` 路径选择合适的 `-p` 参数。`airoha_ppe-l2-bind.patch` 与 `mt76-npu-rx-module-param.patch` 的补丁头已统一规范为 `a/…`、`b/…` 形式。
- 实验补丁仅用于研究记录，**不属于可发布镜像**（且其中 m3j–m3o 实验内核存在 `cat /sys/kernel/debug/ppe/bind` 挂死等已知问题，见 `docs/reports/stock_foe_dump_analysis.md`）。
