# 雷神 X3（SR3101FA_R1A / EN7523）U-Boot 引导、槽位、镜像格式与打包配方

> 范围：只读/离线分析（`x4-re/x3_dump/` 备份、`mtd0` 解压出的 U-Boot、`/tmp/x3boot/` 解压内核）+ 设备只读查询；未写设备。
> 方法：`arm-linux-gnueabi-objdump` + 自建 U-Boot ELF 符号封装后用 REA/Ghidra 反编译（`/tmp/x3uboot.elf`，U-Boot 解压后 272,508 B，链接基址 `0x81e00000`，SHA-256 `4c0f9ba7…`（解压后））；`tools/x3_image_pack.py` 解析/重打包自检；原厂镜像字段用脚本交叉验证。
> 标记：**【已验证】**=反汇编/脚本复算/自检直接证明；**【推断】**=合理推断未动态验证；**【未知】**。

## 0. 结论速览（给刷机/审核用）

| 问题 | 结论 | 证据 |
|---|---|---|
| 启动链 | 上电 → `mtd0` 内 ATF/BL2 + BL31 + EcoNet 定制 U-Boot（`tcboot`，`U-Boot 2019.07`）→ U-Boot 执行 `flash imgread …;bootm` → `bootm` 引导 FIT | `mtd0` 解压/字符串；U-Boot `flash_cmd` 反编译 |
| 槽位 | `flagA`@0x200000 / `flagB`@0x280000 各 16B；U-Boot 读 flagA（CRC 有效则用 A，否则 flagB）；**两 flag 都坏 → 全 0（打印 "Boot from reserved partition"）→ bootflag=0 → 仍从 A 槽启动（不是砖）**；`bootflag = flag[0]`（**只用 byte0** 同时决定 kernel 与 root）；0=主镜像（KernelA/RootfsA，root=/dev/mtdblock5），非 0=第二镜像（KernelB/RootfsB，root=/dev/mtdblock9）；byte1 只上报内核（`/proc/.../bootflag` 的 rootfs），不独立选 rootfs | `flag_read_info`/`flag_crc_check`/`flash_cmd` 反编译；`mtd1/2.bin` 实测 |
| flag 布局 | `{u8 kernel; u8 rootfs; u8 app; u8 resv3; u8 cur_system; u8 pad[7]; u32 crc_be}`；CRC=反射 CRC32(poly 0xEDB88320, init 0xFFFFFFFF, xorout 0) 对前 12B，**大端**存 12..15 | `fhbootflag_cmd` 反编译 + 复算：A 槽 `00×12 84 2a 39 90`；B 槽 `01 01 00×10 de 01 aa 3f` **【已验证】** |
| U-Boot 写 flag | `fhbootflag set 0/1`：`strtoul(argv[2],0,16)` 低字节 → `flag[0]=flag[1]=值`（**二进制 0/1**）→ 重算 CRC → 擦 0x20000 写 16 B（0x10 字节）到 0x200000 与 0x280000 | `fhbootflag_cmd` 反编译 |
| 用户态 bootflag | `libblapi` 那套是遗留/不可用（写 ASCII '0'/'1' 到不存在的 `reservearea`）；**不可用于切槽**；`tcci sys bootflag` 同样不可用 | `reports/upgrade_format.md` §2、§6 |
| 镜像-内核 | `KernelX` = `HDR2`(0x100) + FIT（`kernel@1` lzma + `fdt@1` dtb + sha1；load=entry=**0x80088000**）；FIT 尾固定 0x1b4 字节 0 填充 | `mtd3/mtd7.bin` 解析 + 公式复算 **【已验证】** |
| 镜像-rootfs | `RootfsX` = FIT 头（FDT 0x38 起；`images/filesystem@1` 的 `data` 内嵌 squashfs，**data 偏移固定 0xcc**；sha1；尾部 0x1b4 零填充）+ squashfs；U-Boot 只校验 FDT magic/节点/偏移，不校验 squashfs/hash | `mtd6/mtd10.bin` 解析 + 自检 **【已验证】** |
| tclinux_info | `tclinux_info = A 的[FIT总长, kernel偏移, kernel长度, rootfs数据偏移, rootfs数据长度], B 的同五项`；当前 A=`0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a`，B=`0x438dac,0x209c,0x43699b,0xcc,0x19bec73` | `flash_cmd`+`build_bootargs` 反编译；`mtd3/mtd6/mtd7/mtd10` 实测逐项吻合 **【已验证】** |
| 加载方式 | `imgread` 把选中槽的 FIT 读入 RAM **0x81800000**（并解析另一槽）；随后 `bootm` 引导 0x81800000 处 FIT；FIT 的 `load/entry=0x80088000` 决定内核落点；内核 lzma 解压后 ARM32 Image 14.6MB（A）/14.5MB（B） | `flash_cmd`/`load_image` 反编译；`/tmp/x3boot/ImageA|B` |
| 失败回退 | **无 U-Boot 自动回退（反汇编已确认）**：`imgread` 对选中镜像解析失败只返回 -1，无切槽/重试/回退分支；bootcmd 的 `;bootm` 仍会执行（0x81800000 数据无效）→ bootm 失败 → 交回 U-Boot 命令行（无串口即卡住）；选中 FIT 有效但内核挂/panic 也不会切槽。原厂内核的 `fhdrv_kdrv_rootfs_roll_back` 不适用于主线 OpenWrt。 | `flash_cmd`/`load_image` 反汇编 **【已验证】**；bootm 失败后停命令行 **【推断】**；**刷 B 槽最大风险，见 §7** |
| 打包自检 | `tools/x3_image_pack.py`：用原厂模板重打包 **RootfsA/RootfsB 与原厂逐字节完全一致**；Kernel 重打包后 HDR2 total/CRC、FIT total/off_strings/size_struct、sha1、lzma 解压均自检通过 | 本次运行结果 |

## 1. U-Boot 解包与定位

- `mtd0.bin`：0x0.. 起为 BL2/ATF 代码；**0x21000** 处 LZMA-alone（解压约 28,800 B，AArch64，BL31；`0x21010` 是旧的误记）；**0x24400** 处 LZMA-alone（解压 272,508 B，ARM32，U-Boot，链接基址 **0x81e00000**，`sha256=4c0f9ba7…`）。其余 0x40000 后为 0 / 0xFF（空白）。
- U-Boot 字符串/命令表在 blob 内 VA 0x81e33xxx/0x81e3bbxx；命令表项（name,maxargs,repeatable,func）：`flash`（func 0x81e0d154，子命令 init/erase/read/write/imgread/imgwrite/upgrade）、`bootflag`(0x81e0d7ec)、`fh_upg`(0x81e0d864)、`fhbootflag`(0x81e0dbc4)、`fhhwcfg`、`fhuart` 等。
- 为便于 Ghidra 反编译，将 blob 封装为带符号的 ELF：`/tmp/x3uboot.elf`（`.text` 映射 0x81e00000；符号：`flash_cmd=0x81e0d154`、`bootflag_cmd=0x81e0d7ec`、`fh_upg_cmd=0x81e0d864`、`fhbootflag_cmd=0x81e0dbc4`、`hwcfg_read=0x81e0d970`、`uart_read=0x81e0dac8`、`flag_crc_check=0x81e0df3c`、`flag_read_info=0x81e0df78`、`fdt_get_subnode=0x81e1ca58`、`load_image=0x81e1cb2c`、`build_bootargs=0x81e1c688`、`prepare_images=0x81e1e118`、`get_kernelA_base=0x81e1df50`、`get_kernelB_base=0x81e1df7c`、`get_rootfsA_base=0x81e1dfa8`、`get_rootfsB_base=0x81e1dfd4`、`flash_erase/read/write=0x81e1458c/0x81e145d8/0x81e14648` 等）。

## 2. `flash imgread` 全程（`flash_cmd`@0x81e0d154 反编译，【已验证】）

`imgread` 分支逻辑（按代码顺序）：
1. `get_kernelA_base()`、`get_kernelB_base()`：查分区表得 KernelA/KernelB 分区基址（`get_part_base("KernelA"/"KernelB")` = 分区偏移 + 全局基址；`get_kernelA_base` 返回基址，`+0x100` 即 FIT 起点）。`get_rootfsA_base()/get_rootfsB_base()` 同理（`RootfsA/RootfsB`）。
2. 目标内存 `puVar8` = `argv[4]`（若 argc==5）否则 **硬编码 `0x81800000`**（`&DAT_81800000`，不是 env；`bootcmd` 里 `bootm` 默认也用 `loadaddr=0x81800000`）。`bootcmd` 为 `flash imgread 0xC0000 2048;bootm`（`0xC0000`/`2048` 在 imgread 里未被使用，仅 `strtoul` 丢弃）。
3. `flag_read_info(flag_out)`：读 flagA(0x200000,16B)、flagB(0x280000,16B)，打印 "flag A/B kernel/rootfs/crc"；CRC 校验见 §3；结果 `flag_out[0]=kernel 标志`（=bootflag）、`[2]=rootfs 标志`、`[4]=app` 等。
4. `memcpy(0x80001000, flag_out, 0x1a0)`：把 0x1a0 字节 boot env 结构放到 0x80001000（内核 `fhdrv_kdrv_get_env_from_boot` 即读 0x80001000 的 [0]/[2]/[4] → `/proc/driver/fhdrv_kdrv/bootflag`）。
5. `prepare_images(dst, bootflag)`：bootflag==0 时取 KernelA/RootfsA 基址；否则 KernelB/RootfsB（本函数只做取址/预置，返回 0；非 0 才打印 "Verify image fail"）。
6. **bootflag==0（主镜像）**：
   - `setenv("root","/dev/mtdblock5 ro")`、`setenv("rootfstype","squashfs")`，打印 `bootflag==0 --> booting from Main Image`。
   - `load_image(KernelB_base+0x100, infoB, 0, dst)`：解析**非选中**的 B（仅解析，不加载内核）——失败只打印 `Parse second image fail.` 继续。
   - `load_image(KernelA_base+0x100, infoA, 1, dst)`：解析并加载**选中** A；失败 → `Parse main image fail.` + 返回 -1。
   - 成功 → `Kernel A check success!!!`；`build_bootargs(infoA, infoB, 0)`。
7. **bootflag!=0（第二镜像）**：同上，root=**/dev/mtdblock9 ro**；先解析 A（`load_image(KernelA.., infoA, 0, dst)`，失败打印 `Parse main image fail.` 但继续），再加载 B（`load_image(KernelB.., infoB, 1, dst)`，失败 → `Parse second image fail.` + 返回 -1）；成功 → `Kernel B check success!!!`；`build_bootargs(infoA, infoB, bootflag)`。
8. `build_bootargs`：生成 `tclinux_info=<A 五项>,<B 五项>` 并 `setenv("tclinux_info",...)`；`setenv("bootflag","0"|"1")`；把 env 表（root/rootfstype/console/...）拼成 `bootargs` 并 `setenv("bootargs",...)`。
   - 五项 = `[FIT totalsize, kernel data offset, kernel data length, rootfs data offset, rootfs data length]`（见 §5 验证）。注意 `tclinux_info` 是**十个数**：A 五项 + 逗号 + B 五项（中间无空格）。

`load_image(image_fit_addr, info, selected, dst)`（0x81e1cb2c，【已验证】）：
- 从 `FIT 起点` 读 0x800 B 到 `dst`；检查首 word（BE）== `0xd00dfeed`（FDT）；uImage 魔数 `0x27051956` → 打印并失败。
- `info[4]=FIT totalsize`（FDT header 的 totalsize，BE）；`fdt_path_offset("/images")`。
- **读字符串表（修正）**：`flash_read(FIT + off_dt_strings, size_dt_strings, &len, dst + off_dt_strings)`——U-Boot 读的是 FDT header 的 `off_dt_strings`（0x0c）与 `size_dt_strings`（0x20），把 strings 表读进 RAM；`fdt_get_subnode` 内部是 `fdt_subnode_offset` + `fdt_getprop("data")`，**fdt_getprop 必须依赖 strings 表**（`FUN_81e28150` 用 `nameoff → fdt_get_string` 与 "data" 比较），所以 strings 表必须在 flash 上可读且位置正确。
- 然后读 fdt@1 数据（`flash_read(FIT+0x800, 0x2023, …, dst+0x800)`，即补齐到 fdt 数据末尾），`fdt_get_subnode(images,"fdt@1")` 取 data 指针/长度；`fdt_get_subnode(images,"kernel@1")` → `info[0]=kernel data 偏移（相对 FIT）`、`info[1]=kernel data 长度`；若 `selected==1`：打印 `Reading kernel...` 并从 flash 补齐 kernel 数据（直到 `info[0]+info[1]`）。最终 RAM `dst` 含 FIT[0..kernel_end] + 已读的 strings 表；**选中槽的整个 FIT 在 0x81800000**。
- 接着读 rootfs：`info[4]`（FIT总长）→ rootfs 头读到 `dst + FIT_total + 0x100`（从选中槽对应的 RootfsX 分区基址读 **0x800 B**）；检查首 word == `0xd00dfeed`（否则 `rootfs FDT_MAGIC or IH_MAGIC check fail.` → 失败；**这是"覆盖 0x2900000 FIT 头必失败"的原因**）。
- **读 rootfs 字符串表**：`flash_read(rootfs_base + off_dt_strings, size_dt_strings, &len, r8 + off_dt_strings)`（从 **RootfsX 基址 + 0x0c 字段** 指向的偏移读 `size_dt_strings=0x4e` 字节）。因此 rootfs FIT 头的 `off_strings` 必须指向 flash 上真实存在的 strings 表（原厂在 rootfs 尾部；本工具重建时保留在镜像里）。
- `fdt_path_offset(r8,"/images")` → `fdt_get_subnode(r8, images, "filesystem@1")` → 取 `data` 属性 → `info[2]=data 偏移（=0xcc）`、`info[3]=data 长度`。
- **重要（audit-1 修正）**：若 selected==1，最后还有一次 `flash_read(kernelFIT_base + kernel_off + kernel_len, 0x800, …, dst + kernel_off + kernel_len)`——把 **kernel FIT 的 trailer（type/arch/os/load/entry + hash@1 + configurations/conf@1 + strings 前半）** 读进 RAM；`bootm` 解析配置与校验 `hash@1`(sha1) 就靠这 0x800 字节。**不是"无关键作用"**；本工具生成的 FIT 保留该 trailer（hash 已按新 lzma 重算），故 bootm 可校验通过。
- **不读 rootfs 的 squashfs 数据**、不校验 squashfs/哈希；也不校验 kernel hash（hash 只在 `bootm` 校验）。
- **不校验** kernel/rootfs 的 sha1（hash 只在 `bootm` 校验 FIT kernel/fdt hash）；**不校验** squashfs magic（那是内核挂载时的事）。
- `get_part_base`/`0x81e1e140` 的绝对地址映射细节未完全展开，但不影响本机分区偏移（KernelA=0x300000、KernelB=0x2400000、RootfsA=0x800000、RootfsB=0x2900000、FIT 在 KernelX+0x100、rootfs 头在 RootfsX、数据在 +0xcc）。

## 3. flag 分区与 bootflag（【已验证】）

- `flagA` @ flash 0x200000（mtd1），`flagB` @ 0x280000（mtd2）；各只用前 16 B：
  ```
  +0 kernel（0=主/A，非0=第二/B）
  +1 rootfs（0=主/A，非0=第二/B）
  +2 app（0/1）
  +3 resv3
  +4 cur_system（FiberHome 用户态写；当前 0）
  +5..+11 pad（0）
  +12..+15 CRC32_be(前12字节)
  ```
- CRC：**反射 CRC-32**（poly 0xEDB88320、init 0xFFFFFFFF、xorout 0），等价 `~zlib.crc32(data)`；**大端**写入 +12..+15。
  - A 槽：`00 00 00 00 00 00 00 00 00 00 00 00 84 2a 39 90`（CRC=0x842a3990，与 mtd1/mtd2 当前值一致）。
  - B 槽：`01 01 00 00 00 00 00 00 00 00 00 00 de 01 aa 3f`（CRC=0xde01aa3f）。
- `flag_crc_check`：对前 12B 算 CRC 与 +12 的 BE 值比较；`flag_read_info`：flagA 有效→用它；否则 flagB 有效→用它；都无效→全 0（打印 `Boot from reserved partition`）。
- `fhbootflag get`：读两 flag 并打印 kernel/rootfs/crc；`fhbootflag set N`：`N=strtoul(argv[2],0,16)` 低 8 位 → `flag[0]=flag[1]=N`（**二进制**；`set 1` → 0x01，不是 ASCII '1'）→ 算 CRC → `flash_erase(0x200000,0x20000)`+`flash_write(0x200000,0x10)`；同样写 0x280000；打印 `bootflag is N`/`FlagA and FlagB set Success`。
- 与用户态：`libblapi` 期望 ASCII '0'/'1' 且写 `reservearea`（不存在）→ 在 X3 上不可用；`libfhdrv_kdrv_board` 的 `set_startflag` 写的是正确的 16B/CRC 格式（但需解锁 ioctl、未动态验证）。**切槽用 U-Boot 语义：flag[0]=0/1（二进制）+ CRC**（用 mtdblock 写，见 `reports/upgrade_format.md` §6.3）。

## 4. 镜像格式（字段表，全部实测）

### 4.1 Kernel 分区（mtd3 KernelA @0x300000；mtd7 KernelB @0x2400000；各 5MB）
```
偏移 0x000  HDR2 header (0x100 B)
  0x00 "HDR2" (LE 0x32524448)
  0x04 0x00000100 (u32 LE)         # 头长度 256
  0x08 total_len (u32 LE)          # = 0x100 + FIT totalsize（A 0x43e624；B 0x438eac）
  0x0c crc32 (u32 LE)              # = ~zlib.crc32(FIT[0 : total-0x100])；A 0x6b4cf402；B 0xd9abebc1
  0x10 version 串 "7.3.267.0_v000\n\0"（16B；A/B 相同；模板保留）
  0x30 0x0a + 保留
  0x50 kernel 数据长度 (u32 LE)    # lzma 字节数：A 0x43c112；B 0x43699b
  0x54 rootfs 数据长度 (u32 LE)    # = 对应 RootfsX 的 squashfs 字节数：A 0x1b78a8a；B 0x19bec73
  0x5c "3 6035 122 0\n\0" + 保留
  0x7c..0x7f 保留常量（模板复制；不含 0x80）
  其余 0
偏移 0x100  FIT（FDT；A totalsize 0x43e524；B 0x438dac）
```
FIT 结构（模板实测）：
- `magic 0xd00dfeed`；`totalsize`；`off_dt_struct=0x38`；`off_dt_strings`；`off_mem_rsvmap=0x28`(16B 0)；`version=17/last_comp=16`；`size_dt_strings=0x6c`；`size_dt_struct = off_strings - 0x38`。
- 根节点：`timestamp`(BE 0x6630ef85 A / 0x649dd2a4 B)、`description="Kernel image with single Linux kernel and FDT blob"`、`#address-cells=1`。
- `/images/fdt@1`：`description="ECONET Flattened Device Tree blob"`、`data=<dtb 7983 B @FIT+0xf4>`、`type="flat_dt"`、`arch="arm"`、`compression="none"`。
- `/images/kernel@1`：`description="ECONET Linux kernel"`、`data=<lzma @FIT+0x209c，长度见下>`、`type="kernel"`、`arch="arm"`、`os="linux"`、`compression="lzma"`、`load=0x80088000`、`entry=0x80088000`；子节点 `hash@1 { value=sha1(kernel lzma 字节) , algo="sha1" }`。
- `/configurations`：`default="conf@1"`；`/conf@1 {description="Boot Linux kernel with FDT blob", fdt="fdt@1", kernel="kernel@1"}`。
- 布局：`[header 0x38][struct: 根/节点/属性… fdt@1 data(@0xf4) … kernel@1 data(@0x209c) … hash@1/END] [strings @off_strings] [0x1b4 字节 0 填充]`；`totalsize = off_strings + 0x6c + 0x1b4`。
- kernel lzma：LZMA-alone 头 13B：`5d 00 00 80 00`（props/dict=8MB）+ **未压缩长度 u64 LE**（A 0xdef000=14,610,432；解压后即 `/tmp/x3boot/ImageA`，ARM32 Image 14,610,432 B）；数据从 +13 起。用 Python `lzma FORMAT_ALONE` 压缩后把 [5:13] 改为实际长度即可与原厂同格式（自检：解压==ImageA）。
- A/B 差异：total/crc/kernel 长度/rootfs 长度/时间戳/sha1/内核内容不同；其余结构相同。当前 A 内核构建 2024-04-30、B 2023-06。

### 4.2 Rootfs 分区（mtd6 RootfsA @0x800000；mtd10 RootfsB @0x2900000；各 0x1c00000=29,360,128 B）
- 布局：`[FIT 头/结构 0x00..0xcc)[squashfs data @0xcc][尾部结构 hash@1/END][strings][0x1b4 字节 0 填充]`。
- FDT header：`magic 0xd00dfeed`；`totalsize` = 整段长度（A 0x1b78dfe；B 0x19befe6）；`off_dt_struct=0x38`；`off_dt_strings` = END 之后（A 0x1b78bfc；B 0x19bede4）；`off_mem_rsvmap=0x28`；`version=17/last_comp=16`；`size_dt_strings=0x4e`；`size_dt_struct = off_strings - 0x38`（**包含 data 区**，不是常规小 FDT 结构块）。
- 根节点：`timestamp`(A 0x6630ef85 / B 0x649dd2a4)、`description="rootfs image"`、`#address-cells=1`。
- `/images/filesystem@1`：`description="ECONET Root File System"`、`data=<squashfs，data 值从 **0xcc** 起，长度 = squashfs 字节数>`、`type="filesystem"`、`arch="arm"`、`os="linux"`、`compression="none"`；子节点 `hash@1 { value=sha1(squashfs 字节), algo="sha1" }`。
- END 在 `off_strings` 处；`strings`（78 B）；尾部 0x1b4 零填充；`totalsize = off_strings + 0x4e + 0x1b4`。
- **data 偏移必须 0xcc**：因为 `mtd9 RootfsB_Data` 从 flash 0x29000cc 开始、`mtd5 RootfsA_Data` 从 0x8000cc 开始；内核 `root=/dev/mtdblock9|5` 直接挂 squashfs。U-Boot `/images/filesystem@1` 的 `data` 偏移就是给 `tclinux_info` 用的（0xcc）。
- 原厂数据：A 28,805,770 B；B 26,995,827 B；squashfs v4 lzma，block 128K，可正常解包（`x3_rootfsA/B`）。分区剩余空间为填充（0/0xFF）。**容量硬上限**：`0xcc(头) + data + pad4 + 0xa4(trailer) + 0x4e(strings) + 0x1b4(pad) ≤ 0x1c00000`；考虑 data 结尾 4 字节对齐，`data ≤ 0x1bffc8c`（29,359,244 B；audit-2 值；audit-1 的 0x1bffc8e 未计对齐，取小者）。mtd9=0x1bfff34 含尾部 0x2a6，故**不是**可用 data 上限。工具以 `len(rootfs_img) ≤ 0x1c00000` + `data ≤ 0x1bffc8c` 双重校验；**建议 squashfs ≤ 26MB**。

### 4.3 tclinux_info 验证（【已验证】）
| 槽 | FIT 总长 | kernel 偏移 | kernel 长度 | rootfs data 偏移 | rootfs 长度 |
|---|---|---|---|---|---|
| A | 0x43e524 | 0x209c | 0x43c112 | 0xcc | 0x1b78a8a |
| B | 0x438dac | 0x209c | 0x43699b | 0xcc | 0x19bec73 |
与 `/proc/cmdline` 的 `tclinux_info=0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a,0x438dac,0x209c,0x43699b,0xcc,0x19bec73` 逐项一致。

## 5. 打包/解析工具与自检（`tools/x3_image_pack.py`）

用法：
```bash
# 解析原厂/自定义镜像
python3 tools/x3_image_pack.py parse --kernel x3_dump/mtd3.bin --rootfs x3_dump/mtd6.bin --flag x3_dump/mtd1.bin
# 打包 B 槽（模板取原厂 KernelB/RootfsB，保留版本串/布局/字符串表；自动改总长/CRC/sha1/长度字段/flag）
python3 tools/x3_image_pack.py pack --image <ARM32 Image> --dtb <x3.dtb> --squashfs <rootfs.squashfs> \
    --tpl-kernel x3_dump/mtd7.bin --tpl-rootfs x3_dump/mtd10.bin --outdir out_B --version 7.3.267.0_v000
# 写 flag 扇区（512B：16B flag + 496×0xFF）
python3 tools/x3_image_pack.py flag --slot B --out flagB.sector --sector
```
实现要点：Kernel 用原厂模板（`mtd7.bin` for B / `mtd3.bin` for A）——保留 `prefix 0..0xf4`、`middle 0x2024..0x209c`、`trailer(hash@1..END)`、`strings`、尾 0x1b4；替换 `fdt@1` 数据/长度、`kernel@1` lzma 数据/长度、`hash@1` sha1；改 FIT `totalsize/off_strings/size_dt_struct`；改 HDR2 `total/CRC/kernel_len/rootfs_len`。Rootfs 用原厂模板（`mtd10.bin`/`mtd6.bin`）——替换 `data`、hash、长度；改 `totalsize/off_strings/size_dt_struct`。
自检结果（本次运行）：
- **RootfsA/RootfsB 重打包 === 原厂逐字节完全一致**（`repack identical to stock: True`）→ Rootfs 配方与字段完全正确。
- KernelA/KernelB 重打包：FIT total/off_strings/size_struct 自洽、HDR2 total/CRC 校验通过、sha1 与 lzma 解压均通过（`hash_ok True decode_ok True pad 436`）；仅压缩流字节与 zlib/lzma 参数略有差异：KernelA 重打包小 1,292 B、KernelB 小 2,856 B（audit-1 复算），不影响格式。
- 模板的 `kernel@1 load/entry=0x80088000`、fdt 数据 0x1f2f 等均保留；换 DTB 大小或 kernel 大小时偏移自动重算（`tclinux_info` 由 U-Boot 按新偏移生成）。

## 6. 自定义镜像落地约束（给 OpenWrt）

1. **内核 Image**：必须 ARM32 可启动 Image，链接/加载地址按 vendor 约定：**`TEXT_OFFSET=0x88000`**（入口/load=0x80088000）、内存 `0x80000000` 起 512MB、ATF 预留至少 `0x80000000..0x80040000`（vendor DTB 只预留 0x40000；主线建议 `/memreserve/ 0x80000000 0x88000` 或更保守——见 `reports/feasibility_mainline.md` §7）；console=ttyS0,115200n8。
2. **打包**：`x3_image_pack.py pack` 生成 `KernelB.bin`（≤ 5MB，mtd7）、`RootfsB.bin`（≤ 0x1c00000，mtd10）；`flagB.sector`（512B）。UBoot 不校验 HDR2 的 CRC/版本（只按 FIT 解析），但保留正确值以兼容原厂升级工具/检查。
3. **rootfs**：squashfs v4；`root=/dev/mtdblock9`；mtd9 起始 = 0x29000cc（= RootfsB 基址 +0xcc）。**本方案 = 方案 A**：保留/重建 `0x2900000` 处合法 FIT 头（`data` 偏移 0xcc、`off_strings` 指向镜像尾部 strings），squashfs 放 `0x29000cc`；mtd9 非对齐 → 只读；无 `rootfs_data` → OpenWrt 用 tmpfs overlay（配置重启不保留；持久 overlay 留待方案 C/mtd11）。squashfs 硬上限 0x1bffc8c；tools 已加容量校验。
4. **FIT 内 `kernel@1` 压缩**：lzma-alone（8MB dict, lc3 lp0 pb2, 头含未压缩长度）；FIT hash=sha1(lzma 字节)；U-Boot bootm 会校验。
5. **内核启动参数**：U-Boot 会设 `root=/dev/mtdblock9 ro rootfstype=squashfs`，并把 `bootargs` 设为 env 表拼接（含 `console=ttyS0,115200n8 earlycon`、`tclinux_info=…`、`bootflag=1` 等）；主线内核忽略未知参数；`earlycon` 无参数则依赖 DT stdout；建议 DTB chosen bootargs 可留空/或由 U-Boot 覆盖（U-Boot 用 `bootargs` env 覆盖 chosen bootargs）。
6. **槽 B 状态**：`flagA`/`flagB` 写 `01 01 00×10 de 01 aa 3f`（先写 flagA 读回校验，再写 flagB，再读回校验，`sync`，`reboot`）；回 A 写 `00×12 84 2a 39 90`。

## 7. 风险与回退分析（必须读）

- **无自动回退（关键）**：U-Boot `imgread` 选中槽失败只返回 -1，`bootcmd` 的 `;bootm` 仍执行；0x81800000 若是无效/半截 FIT → bootm 报错并返回 → U-Boot 停在命令行（无串口则卡住，表现如"砖"）。FIT 有效但内核 panic/挂死同样不会切槽；需要串口/物理手段才能回 U-Boot 改 flag。**【推断；强烈建议按此最坏情况设计】**
- 因此**刷 B 槽前**必须先确认可接受/可恢复：
  - 方案 1（最稳）：先拿到串口（或确认 X3 UART 焊盘可接），任何一步可回 U-Boot 改 flag。
  - 方案 2：先做"只切 flag 到 B（原厂 B 槽 2023 镜像不动）"验证：若 B 原厂能启动并联网，说明 flag/B 槽/硬件链路 OK；随后再覆盖 B。但覆盖后若新内核失败仍无自动回退。
  - 方案 3：串口/kexec/网络升级等预验证（见 `reports/feasibility_mainline.md` 与后续记录）；本次未做。
- 原厂 B 槽（2023-06 构建）与原厂 A 槽（2024-04）同版本串 `7.3.267.0_v000`、HDR2/rootfs 自洽；B 缺 79 个文件（旧但可用）。离线证据（audit-2）：B 的 `etc/init.d/*`、`mount-fs.sh`、`fhdata_init.sh`、`etc/passwd.conf`、`fwver.conf`、`/www/telnet` CGI 同机制、共享 `/fhconf`/`/fhdata`/MAC → **B 大概率能起且能远程登录/回写 flag**（尚未实机验证；`stockB` 演练会实测）。
- 写 flash 只走 `/dev/mtdblockN`（mtd8 204B：`/dev/mtdblock8` 存在但 0 扇区（不可用），用 mtdblock10 写整段 RootfsB）；写前先 `dd` 备份原 mtdblock 对应区域（已有整分区备份 `x3_dump/`）；写后 `sync` + 用 `/dev/mtdXro` 读回比对 sha256。**不要** `flash_erase/nandwrite/mtd`（char O_RDWR EACCES）；不要写 mtd0/loader；不要动 0x7000000..0x8000000 未备份尾部（据 x3-feas）；不要碰 mtd11 config UBI（/fhconf 等）。
- 坏块：ubinfo 显示 ubi2 0 坏块；raw 分区坏块状态未知（`mtdblock` 写不做坏块重映射）；写后读回校验必须做；若写入失败/读回不一致 → 保持 flag 指向 A（不要切 B）。

## 8. 未解/待验证
- `get_part_base`/0x81e1e140 的绝对基址映射细节；`prepare_images` 是否可能在分区缺失时返回非 0。
- U-Boot `bootm` 对 FIT 的完整校验项（hash 必查；是否查 `configurations`/`fdt@1` hash 未知；模板保留配置）。
- U-Boot `fh_upg`（网络升级）/`StartMultiUpgrade`/`tclinux_allinone` 细节（不用于本次方案）。
- U-Boot 校验失败时是否真的停命令行（未动态验证；缺串口）。
- 切到原厂 B 槽后能否远程回写 flag（B 槽软件版本较旧；telnet 后门 key 是否一致需实测）。

## 9. 独立审核修正注记（audit-2，2026-12-30 18:20）
- **字符串表**：`load_image` 会从 `FIT/rootfs 基址 + off_dt_strings` 读 `size_dt_strings` 字节（`fdt_getprop("data")` 需要 strings）；本文 §2 已修正。原厂 rootfs 的 `off_strings` 在尾部（A 0x1b78bfc / B 0x19bede4），strings 在 flash 上可读；**重建 rootfs 头时必须保留/生成 strings 在镜像内**（`x3_image_pack.py pack_rootfs` 已做：strings 紧随 trailer，随镜像写出；自检重打包与原厂逐字节一致）。
- **方案 A vs 方案 C**：`feasibility_mainline.md §6.1` 的"方案 B（把 squashfs 直接写到 0x2900000、覆盖 rootfs FIT 头）"**作废**（audit-2 反汇编确认 `rootfs FDT_MAGIC or IH_MAGIC check fail.`）；本实现采用 **方案 A**（`0x2900000` 合法 FIT 头 + `0x29000cc` squashfs；mtd9 只读、无 rootfs_data → tmpfs overlay）。若需持久 overlay，后续可改方案 C（`mtd9=rootfs@0x2920000` 对齐 + mtdsplit；header strings 放 0x2900000..0x2920000 内），属于 M2 工作。
- **容量**：rootfs 数据硬上限 `0x1bffc8c`（原写 0x1bfff34 略大 680B）；已修正 §4.2/§6.3，`x3_image_pack.py` 已按 0x1bffc8c/0x1c00000/5MiB 强制校验（并含输入合法性、回读解析自检、squashfs bytes_used 裁剪）。
- **BL31 偏移**：`0x21000`（非 0x21010）。
- **读回校验**：应用 `/dev/mtdXro`（char 只读）做 sha256；`/dev/mtdblockN` 读回可能命中页缓存。
- **flag 写入顺序**（`flash_plan.md` 已按此更新）：先写 flagB（不生效）→ 读回 → 重启验证仍 A（零切换风险 dry-run）；再写 flagA（提交）→ 读回 → 重启。
- **无串口/无自动回退** 必须作为用户知情同意门禁（见 `flash_plan.md` §5 与 audit_2 §0/§1）。
