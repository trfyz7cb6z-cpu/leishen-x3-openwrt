# 备份 / 恢复 / 重建 说明（BACKUP）—— 当前 M6 #5

> 适用对象：雷神 X3（SR3101FA / EN7523）。A 槽（slot A）保留原厂，B 槽跑 OpenWrt。**写任何 flash 前先完整备份原厂分区**。
> 当前固件：B 槽 **OpenWrt M6 #5**（2027-01-02 19:2x 刷入验证；`postcheck` 41/41；five `0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742`）。历史 M6 #4 参数见 `flash_exec_log.md`/`pack.log`；M5 保留在 `out-m5-20270102/`、`release/M5/`，更早 M4 在 `out-m4-20270102/`、`release/M4/`。

## 0. 分区表（**OpenWrt 系统内 `/proc/mtd` 视图**；分区号必须与下表一致，勿张冠李戴）

> **编号视图说明（重要）**：本表为 **OpenWrt 固件内 `/proc/mtd` 的编号**（`mtd11=rootfs_data` 物理偏移 `0x3000000` 大小 21 MiB、`mtd12=config` 物理偏移 `0x4500000` 大小 43 MiB）。
> **在原厂固件（A 槽/stock）里没有 OpenWrt 的独立 `rootfs_data`**，因此编号不同：**原厂 `mtd11` 就是 `config`**（物理偏移同为 `0x4500000`、大小 0x2b00000），其后依次是 `mtd12=userdata(8.1MiB)`、`mtd13=factory(3.0MiB)`、`mtd14=reserved(28MiB)`；原厂 `mtd0..mtd10` 与本表相同。
> 因此：**看物理偏移最稳**（`boot=0x0`、`flagA=0x200000`、`flagB=0x280000`、`KernelA=0x300000`、`RootfsA=0x800000`、`KernelB=0x2400000`、`RootfsB=0x2900000`、`rootfs_data=0x3000000`、`config=0x4500000`），不要用原厂编号套 OpenWrt 表。
| mtd | 大小 | 名称 | 说明 |
|---|---|---|---|
| mtd0 | 2 MiB | boot | U-Boot（**严禁擦写**） |
| **mtd1** | 512 KiB | **flagA** | **A 槽 flag**（回退原厂写 512B `flag-A.bin` 到 mtd1；读回 `/dev/mtd1ro` 全分区 sha `28c910a5…`） |
| **mtd2** | 512 KiB | **flagB** | **B 槽 flag**（512B `flag-B.bin`；`x3_flash.py` 先写 flagB 后写 flagA） |
| mtd3 | 5 MiB | KernelA | **原厂 A 内核**（只读核对；镜像包内 `KernelB.bin` 是 **B** 槽用） |
| mtd4 / mtd5 | 204B（`0xcc`）/ 0x1bfff34B（约 28MiB） | RootfsA_Header / RootfsA_Data | 原厂 A 根文件系统（头 0xcc B + 数据；`RootfsA` 合成只读视图在 mtd6） |
| mtd6 | 28 MiB | RootfsA（合成） | 原厂 A rootfs 合并视图（原厂内核 cmdline `root=/dev/mtdblock5` 指向数据区） |
| **mtd7** | 5 MiB | **KernelB** | **B 槽内核**（写入 `KernelB.pad`） |
| mtd8 / mtd9 | 204B（`0xcc`）/ 0x1bfff34B（约 28MiB） | RootfsB_Header / RootfsB_Data | B 槽根文件系统（头 + 数据） |
| **mtd10** | 28 MiB | **RootfsB** | **B 槽 rootfs 合成视图**（写入 `RootfsB.pad`） |
| mtd11 | 21 MiB | rootfs_data | overlay（`/overlay`） |
| mtd12 | 43 MiB | config | 校准/配置分区（**含原厂无线校准，严禁擦写**） |

> 注意：`mtd5/mtd6` 是 **A 槽 Rootfs**（不是 flag）！flag 只在 **mtd1/mtd2**。`x3_flash.py` 里写 flag 用的是 `mtd1/2`（flagB 到 mtd2，flagA 到 mtd1）。

## 1. 强烈建议先做：整机分区备份（原厂 A 槽/尚未刷机时）
- 在有 telnet 的原厂系统（或本机 root 下）把全部 `mtd*`/`mtdblock*` 读出来备份到 NAS。最小安全集（**回原厂恢复最低要求**）：
  - **`mtd7`（KernelB，仅备份对照）+ `mtd10`（RootfsB）**：如果你要保留原厂 B 槽，需备份它们；若只用于回退 A 槽原厂，重点是 flagA/flagB。
  - **`mtd1`（flagA）、`mtd2`（flagB）**：回原厂最关键是写回 `flag-A.bin`（可由 `x3_image_pack.py flag --slot A` 生成或 `dd` 读 `/dev/mtd1ro` 首 512B）。
  - **`mtd3`（KernelA）、`mtd6`（RootfsA 合成）**：确认 A 槽镜像与原厂一致的哈希基准（`x3_flash.py` 硬编码核对）。
  - **备份/恢复只按物理偏移与分区名判断，切勿跨固件套编号**：在 **OpenWrt** 下 `mtd12` 是 `config`，在**原厂固件**下 `mtd12` 是 `userdata`（config 是 **mtd11**）。写回任何分区前用 `/sys/class/mtd/<dev>/offset` 核对物理偏移（config 物理偏移 `0x4500000`、大小 `0x2b00000`）。
- 本机原厂分区备份在私有归档 `01-原厂分区备份（X3-NAND+rootfs解包）/`：包含整分区/块级 dump（如 `mtd0`、`mtd1`/`mtd2`、`mtd3`、`mtd4`、`mtd6`、`mtd7`、`mtd10`、`mtd11(config)` 等 `.bin`/`.gz`，以及 rootfs 解包目录与 `x3_rootfsA/B`）；**并非逐个 mtd 编号 0..14 全 dump**（例如 `mtd5/mtd8/mtd9` 等未单列、`mtd12..14` UBI 卷未单独 dump、config 为 12-30 旧备份），具体清单见该目录 `【说明】这是啥.txt` 与 `ls` 实测。

## 2. 回滚到原厂（A 槽原厂保留时，最简单）
- **从 B 槽 OpenWrt（有 SSH）**：主机把当前镜像目录（如 `release/M6/`）通过 `python3 -m http.server 9010 --bind 0.0.0.0 --directory release/M6` 提供下载，然后执行：
  `python3 tools/x3_flash.py rollback --outdir release/M6 --port 9010 --reboot`
  （脚本会自动探测 `192.168.1.13`/`192.168.1.14` 上的 SSH/telnet；也可设 `X3_HOST` 指定。）
  写完 flags 后 `sha256sum` 读回均为 `28c910a5…` 再重启。原厂 A 槽起来后管理地址默认 **`http://192.168.1.14/`**（部分设备/配置改过 IP 时为 `192.168.1.13`；两者 `x3_flash.py` 会自动尝试）。原厂 Web 口令：`admin / <你设备的原厂 Web 口令>`（规则为 `hg2x0` + br0 MAC 后 6 位；本仓公开版示例 `hg2x0334450` 是**占位值**，勿直接当真实口令使用；`change-me-wifi` 是 OpenWrt LuCI 的 admin 占位口令，不是原厂 Web 口令；WiFi 口令另算）。
- **原厂起来后 telnet 后门**：`GET http://<原厂IP>/telnet?enable=1&key=<br0 MAC 大写去冒号>`（本机 br0 MAC 如 `f0:11:22:33:44:50` → key `F01122334450`；公开版占位写法：`f0:11:22:33:44:50` → `F01122334450`）。重启后 telnet 默认关，需重新开一次。

## 3. 重建镜像需要什么（若不用预编译镜像）
- **内核**：OpenWrt 6.18.64 airoha fork（commit `90c10c1bc` 基线）+ 当前内核补丁 **`out/build/m6-kernel.patch`**（81,656B；1084+/254-；`m5-kernel.patch`/`m4-kernel.patch` 是历史版本保留）与 DTS `en7523-sr3101fa.dts`（`out/build/en7523-sr3101fa.dtb`）。编出的 Image（`14,778,880B`，`sha256 9f9e6e66…`，6.18.64 `#50`）与 build_dir 产物一致。
- **rootfs**：`m6-rootfs`（946 个常规文件；M6 相对 M5 的修改清单见 `out/build/build-m6.log`），打包命令见 `out/build/mksquashfs-m6.log`（xz `-Xpreset 9`、256k block、`-nopad`；结果 `root.squashfs` 6,117,186B `sha256 f9b6b5f7…`）。`x3-offloadd` 源码 `out/build/x3-offloadd.c`（v6.6，66,401B）用 `arm-openwrt-linux-muslgnueabi-gcc -Os -static -Wall -Wextra` 静态编译后 `strip`（103,560B）。
- **封装**：`python3 tools/x3_image_pack.py pack --image .../Image --dtb .../image-en7523-sr3101fa.dtb --squashfs .../root.squashfs --tpl-kernel <原厂 mtd7> --tpl-rootfs <原厂 mtd10> --outdir out`，再 `python3 tools/x3_verify_out.py --outdir out`（应 `RESULT: PASS` 并给出 `B tclinux_info five`）。
- **私有 `release/M6/`** 含 `KernelB.pad`/`RootfsB.pad`/`flag-A`/`flag-B`/`SHA256SUMS.txt`；**公开仓 `release/` 只有 README 与 SHA256SUMS**（不含二进制 pad/flag）。公开仓用户不要指望在公开仓目录直接 `sha256sum -c` 或 `flash`。

## 4. 救砖（B 槽坏了但 A 槽原厂在 / U-Boot 还在）
- 原则：U-Boot 只要 flag 有效，A/B 槽任一个能启动就能用上述方法切回 A 槽；串口进 U-Boot 时用 `fhbootflag set 0`（只改 flag，不写镜像）回原厂。
- 私有完整步骤与接线见私有归档根目录/维修包 `00-…`~`06-…`（维修包另附 `verify_archive.py` 与 `SYMLINKS.txt`）。
