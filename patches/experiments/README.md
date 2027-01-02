# patches/experiments/ — 900Mbps 追因历史实验脚本与补丁（仅供研究参考）

> 这些是 M3f–M3o 追因阶段的历史实验工具（**不是当前可用产品代码**）。部分实验脚本假设特定网卡拓扑/旧调试节点存在，直接运行可能失败或改 PPE 状态；只建议在理解脚本作用后使用。

## 环境变量（运行前按你的环境设置）
| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `ADB_SERIAL` | 空（`adb -s ""` 可能选唯一在线设备；如多台请显式设置） | 测试平板/终端 adb 序列号 |
| `X3_HOST` | `192.168.1.13` | X3 管理 IP（ssh 目标） |
| `X3_SSH_KEY` | `/tmp/x3_ssh_key` | 到 X3 的 SSH 私钥 |
| `SRC_MAC` | `02:11:22:33:44:55` | **仅 `ab.sh` 使用**：测试源 MAC 占位 |
| `DST_MAC` | `02:aa:bb:cc:dd:ee` | **仅 `ab.sh` 使用**：测试目的（STA）MAC 占位 |

说明：
- 多数脚本中的 iperf3 客户端固定连 `192.168.1.15`（原实验 NAS），按你的环境改；
- `l2offload-daemon.sh` 在工作区原位于 `patches-m3d/` 根目录（不是 `experiments/`），公开仓统一放到 `patches/experiments/` 便于查找；它**不使用** `SRC_MAC`/`DST_MAC`/`ADB_SERIAL`（仅 shell 工具，参数从 `/etc/x3-l2-sources` 等读取），本目录仅保留其脱敏副本；
- `fewrite.sh` / `fewtest.sh` 的 L2B 20 字表已恢复为合法 8-hex 占位词（`02aabbcc ddee1122 33445566 ...`；原实验真实 MAC 不在公开仓），用于复现实验流程时请按你的 MAC 重新计算词表（每词为 32 位值，`insmod x3reg.ko off=... val=0x<word>`）；脚本不依赖 `SRC_MAC`/`DST_MAC` 变量；
- `x3reg.ko`/`x3poke.ko` 需用 `Makefile`/`Makefile.x3poke` 在匹配你设备内核的源码树中自行编译（本目录不含 `.ko` 二进制）。

## 实验补丁说明
`x3-offload-experiments*.patch`（含 `m3t`/`m3y`/`m3z` 等）记录各轮 PPE/L2B/FOE 试验的驱动改动，仅用于对照报告里的实验过程；**不要**与当前 `patches/kernel/m6-kernel.patch` 叠加。
