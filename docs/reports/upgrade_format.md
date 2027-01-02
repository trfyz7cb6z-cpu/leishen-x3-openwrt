# 雷神 X3（FiberHome SR3101FA_R1A / EcoNet EN7523·EN7562CT）用户态升级与双镜像启动标志（A/B 槽）逆向报告

> 范围：只读离线分析（`x4-re/x3_dump/` 的 mtd0..mtd11 备份、`x3_rootfsA/B` 解包）＋设备（192.168.1.13，stock 7.3.267.0_v000）只读查询。
> 未对设备做任何写 flash / 改文件 / 重启操作。
> 证据格式：`函数@地址`（未特别说明时地址为该 ELF 文件内的虚拟地址/文件偏移；libblapi 用 Ghidra 加载地址时 +0x10000，如 `0x2aec` = Ghidra `0x12aec`）。
> 标记：**【已验证】**=反汇编/数据/只读实测直接证明；**【推断】**=由多处证据合理推出但未动态验证；**【未知】**=尚未查明。

---

## 0. 结论先行（TL;DR）

1. **X3 的 A/B 槽由 U-Boot 的两个 16 字节 flag 分区决定**：`mtd1=flagA`、`mtd2=flagB`。结构为
   `byte0=kernel 标志(0=主/A，非0=第二/B)`、`byte1=rootfs 标志(0=主/A，非0=第二/B)`、`byte2..byte11=0`、`byte12..15=CRC32(前 12 字节)`（**CRC-32/反射多项式 0xEDB88320，init 0xFFFFFFFF，无 final xor，按大端存放**）。当前两分区均为 `00×12 + 84 2a 39 90`（CRC=0x842a3990，已用公式复算吻合）。**【已验证】**
2. **用户态 `libblapi_system.so` 的 bootflag 实现是 EcoNet 通用 SDK 遗留代码，在本机 X3 固件上不可用**：
   - `get/set_boot_flag` 通过 `/userfs/bin/mtd readflash|writeflash /tmp/dual_image_boot_flag 1 2097152 reservearea` 读写 **`reservearea` 分区偏移 0x200000 的 1 个 ASCII 字节 '0'/'1'**；但 X3 的 `/proc/mtd` 没有 `reservearea`，`mtd` 实测 `Could not open mtd device: reservearea`。
   - `checkimageCrc` 用 `tclinux`/`tclinux_slave` 名字 `mtd_open`，X3 也没有这两个分区；且其“CRC”函数是空读桩（`blapi_system_calculate_crc32` 只读不校验，仅检查 `hdr[3]==0`，与 KernelA 的 `hdr[3]=0x6b4cf402` 不符）。**【已验证】**
   - `tcci sys bootflag read/swap/checksum` 只是直接调用上述 libblapi 函数，因此同样静默失败。**【已验证】**
3. **内核 `mtdchar_open` 被打补丁：普通 `/dev/mtdX` 的 O_RDWR 打开被拒绝（EACCES，root 也一样）**；实测 `/dev/mtd0/1/2/3/11` 全部 `Permission denied`，而 `/dev/mtdblockN` O_RDWR 可以打开。因此 `mtd` 工具、`flash_erase`、`nandwrite`、`tcci` 等所有走字符设备写 flash 的路径在 stock 下都不可用；**唯一可用的用户态写 flash 入口是 `/dev/mtdblockN`**（或内核/驱动内部的写接口）。**【已验证】**
4. **真正的原厂升级引擎在 `/fhrom/lib/libLedState.so`**（`upgrade_init`/`send_to_buffer`/`await_writer_to_end`/`write_img_to_flash_handler`/`open_image`/`write_image`/`close_image`/`decrypt_file_write`/`check_image_head_handle`/`check_sw|dt|ot|hw` 等）。它通过 **`libfhdrv_kdrv_board.so` 的 `fhdrv_kdrv_open_partition/write_partition/close_partition/set_startflag`** 写 flash：先 `fhdrv_kdrv_flash_set(0,0)` → `ioctl(/dev/fhdrv_kdrv_board, 0x40085318, {0,0})` → 内核 `fhdrv_kdrv_get_partition/fhdrv_kdrv_flash_partition` 解锁，再 `open("/dev/mtdN", O_RDWR)` 写。**【已验证（反汇编+内核符号/代码）】**
5. **`libfhdrv_kdrv_board.so` 的 `fhdrv_kdrv_set_startflag(flagmask, cmd)` 就是 FiberHome 用户态写 U-Boot flag 分区的实现**：它构造 16 字节 `s_buff`（`s_buff[0..3]` 按位更新 kernel/rootfs/app 等标志，`s_buff[4]=当前系统`，前 12 字节算 CRC 后 `ntohl` 放 `s_buff[12..15]`），**分别写入 flagA（分区类型 3 → `/dev/mtd1`）和 flagB（类型 4 → `/dev/mtd2`）各 16 字节**。写出的布局与 U-Boot 的 flag 结构一致（byte0/byte1=kernel/rootfs，12..15=CRC 大端）。**【已验证（反汇编）】**
6. **从 stock Linux 安全切到 B 槽的可行方案**（不依赖串口）：
   - 用 `/dev/mtdblock1`、`/dev/mtdblock2` 各写 512 字节扇区：前 16 字节为 `01 01 00×10 de 01 aa 3f`（CRC=0xDE01AA3F），后 496 字节 0xFF；**先写 flagA，`sync` 并读回校验，再写 flagB，再读回校验**；最后 `reboot`。
   - 回 A：同样写 `00×12 84 2a 39 90`。
   - 更稳妥（有串口时）：U-Boot 命令行 `fhbootflag set 1`（写二进制 0/1 到 byte0/byte1 并重算 CRC）→ `reset`；回 A 用 `fhbootflag set 0`。**【已验证（CRC/布局/字节）＋推断（U-Boot 行为据 lead）】**
   - **不要**用 `libblapi`/`tcci`/`mtd writeflash`/`flash_erase`/`nandwrite`（均因 char 设备 EACCES 或分区名不存在而失败）；也不要把 ASCII '0'/'1' 当 flag 写入（U-Boot 按二进制 0/非0 判定，'0'=0x30 会被当非0=second！）。
7. **官方升级包不是随便的自定义镜像**：`libLedState.so` 明确支持加密（`IS_ENC_IMAGE`、`EVP_aes_128_cbc`、`decrypt_file_write`）和数字签名（`IS_DIGITAL_SIGNATURE_IAMGE`、`openssl dgst ... -verify /var/rsa.pub -signature /var/sha246_nohex.sign /var/firmware.bin`），并做软件/硬件/运营商/版本检查（`check_sw`/`check_dt`/`check_ot`/`check_hw`、`head_sw_version` 比较）。**结论：自定义未签名/未加密镜像不能走官方升级路径**；即使包格式对，私钥在厂商手里。要刷自定义系统应走 mtdblock 直写 B 槽分区（或 OpenWrt 自己的刷写方案），不走官方升级。**【已验证（字符串/导入）+推断（流程）】**
8. **B 槽是较旧但可用的原厂系统**：rootfsA 构建 2024-04-30，rootfsB 构建 2023-06-30；两者版本串均为 `7.3.267.0_v000`；KernelA/KernelB 的 HDR2 头 CRC 均自洽（`0x6b4cf402` / `0xd9abebc1`），rootfsA/B 均为 28MB squashfs 且能解包；B 缺少 A 的 `fhbak` 等少量文件，`libblapi_system.so`、`mtd`、`mount-fs.sh`、`nginx.conf` 完全同哈希，`ajax`/`libLedState.so`/`libfhdrv_kdrv_board.so` 有差异（B 更旧）。**【已验证】**
9. **`/proc/driver/fhdrv_kdrv/bootflag` 不是从 flagA/B 直接读的**：内核 `fhdrv_kdrv_get_env_from_boot`（0xc03712fc）从 U-Boot 传来的 boot env 结构填充全局（kernel=env[0], rootfs=env[2], app=env[4]），proc show（0xc0371294）打印这三个字节；当前 `kernel 0 / rootfs 0 / app 0` 与 cmdline `bootflag=0`、flagA=全 0 一致。`mount-fs.sh` 只读它写 `/var/fhdrv_kdrv/active_flag`（`active_app N`），不写 flag 分区；`fhdrv_kdrv_board.ko` 不碰 flag 分区（只做 GPIO/hwcfg/MAC/SN）。**【已验证】**

---

## 1. 证据来源与方法

- 离线：`x4-re/x3_dump/mtd0..mtd11.bin`、`x3_dump/x3_rootfsA`、`x3_dump/x3_rootfsB`（由 `rootfsA.sqfs`/`rootfsB.sqfs` 解包）；`arm-linux-gnueabi-objdump`、`readelf`、`strings`、自写 capstone 扫描脚本。
- 设备只读查询：`x4-re/x3_shell_lib.py` 的 `RootShell`（telnet→root），仅 `cat/ls/head/od/strings/readelf` 类命令及 `mtd readflash`（只读 flash，输出到 `/tmp`，已确认失败）；未写 flash/未改系统文件/未重启。
- 关键系统信息（只读实测）：
  - `/proc/mtd`：`mtd0 boot(2M) mtd1 flagA(512K) mtd2 flagB(512K) mtd3 KernelA(5M) mtd4 RootfsA_Header(0xcc) mtd5 RootfsA_Data(0x1bfff34) mtd6 RootfsA(28M) mtd7 KernelB(5M) mtd8 RootfsB_Header(0xcc) mtd9 RootfsB_Data mtd10 RootfsB(28M) mtd11 config(43M) mtd12 userdata(UBI) mtd13 factory(UBI) mtd14 reserved(UBI)`；**无 `reservearea`、`tclinux`、`tclinux_slave`**。
  - `/proc/cmdline`：`... root=/dev/mtdblock5 ro rootfstype=squashfs ... bootflag=0 ... tclinux_info=0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a,0x438dac,0x209c,0x43699b,0xcc,0x19bec73`
  - `/proc/driver/fhdrv_kdrv/bootflag`：`kernel 0 / rootfs 0 / app 0`；`/proc/driver/fhdrv_kdrv/activeflag` 同值；`/var/fhdrv_kdrv/active_flag`=`active_app 0`；`/tmp/dual_image_boot_flag` 不存在。
  - `/proc/version`：`Linux version 4.4.115 (root@chgao-virtual-machine) ... #1 SMP Tue Apr 30 18:20:41 CST 2024`；`/proc/kallsyms` 可读（`kptr_restrict=0`），用于定位内核函数。
  - `head -c 16 /dev/mtd1` 可读；`sh -c 'exec 3<>/dev/mtd1'` → `Permission denied`；`/dev/mtdblock1` O_RDWR 打开成功。

---

## 2. `libblapi_system.so` 逆向（32 位 ARM，stripped，动态符号可用）

文件：`x3_rootfsA/lib/libblapi_system.so`（28788 B，MD5 与 rootfsB 完全相同 `3109267f66...`）。动态符号表关键函数：

| 函数 | 地址(文件 vaddr) | 大小 | 作用 |
|---|---|---|---|
| `blapi_system_get_current_boot_flag` | 0x2aec | 248 | 读当前 boot flag |
| `blapi_system_set_boot_flag` | 0x2ce4 | 368 | 写 flag（tclinux/tclinux_slave） |
| `blapi_system_set_boot_flag_swap` | 0x2be4 | 256 | 翻转 flag |
| `blapi_system_check_crcflag` | 0x2e54 | 100 | 校验“另一个镜像”的 CRC |
| `blapi_system_checkimageCrc` | 0x29c8 | 292 | 校验 tclinux/tclinux_slave 分区 HDR2 |
| `blapi_system_calculate_crc32` | 0x2968 | 96 | **空读桩**（只读丢弃，恒返 0） |
| `blapi_system_secure_upgrade` / `secure_trx` | 0x283c / 0x27c0 | 124/124 | **空壳**（仅调试打印后 return 0） |
| `blapi_system_get_mtdsize` | 0x2eb8 | 152 | `mtd_open(name, O_RDONLY)` + ioctl `0x80204d01`(MEMGETINFO) |
| `blapi_system_doRomReset` | 0x2ff4 | 68 | `system("/userfs/bin/mtd -r write /userfs/romfile.cfg romfile")` / `system("reboot")` |
| `blapi_system_write_bob_to_flash` | 0x2320 | 320 | `mtd -f writeflash /tmp/gpon_bob.conf 1280 %d reservearea` |
| `blapi_system_get_bob` | 0x3dc4 | 392 | `mtd readflash /tmp/7570_bob.conf ... reservearea` |
| `do_blapi_system_set_boot_flag` | 0x51d0 | 132 | CLI 分发（`blapi_cmd system set_boot_flag`） |
| `do_blapi_system_cmd` | 0x52e4 | 32 | 命令表入口（`blapi_cmd`） |

### 2.1 `get_current_boot_flag`
反汇编（0x2aec–0x2bd4）：
- 构造命令 `snprintf(buf,256,"/userfs/bin/mtd readflash %s %lu %lu %s", "/tmp/dual_image_boot_flag", 1, 0x200000, "reservearea")`；`system(buf)`。字符串证据：`0x57f7 "/tmp/dual_image_boot_flag"`、`0x5573 "reservearea"`、`0x57cf "/userfs/bin/mtd readflash %s %lu %lu %s"`（rodata）。
- 随后 `fopen("/tmp/dual_image_boot_flag","r")`、`fread(buf,1,1,fp)`、`fclose`、`unlink`；读到的字符 `c`：`c-'0'`，若 `<=1` 则 `*out=c-'0'`，否则 `*out=0`；返回 0。文件/读失败返回 -1（`mvn r0,#0`）。
- **含义**：从 `reservearea` 分区偏移 `0x200000` 读 1 字节 ASCII '0'/'1'。**【已验证】**
- X3 上 `reservearea` 不在 `/proc/mtd`，`mtd` 工具实测 `Could not open mtd device: reservearea` → 该函数返回 -1。**【已验证】**

### 2.2 `set_boot_flag` / `set_boot_flag_swap`
- `set_boot_flag(char *name)`（0x2ce4）：
  - `name==NULL` → `printf("%s: invalid parameter.\n", __func__)` 返回 -1；
  - `strcmp(name,"tclinux_slave")==0` → 写字节 `'1'`（0x31）；`strcmp(name,"tclinux")==0` → 写 `'0'`（0x30）；否则 `printf("%s: invalid mtd:%s\n", ...)` 返回 -1。字符串 `0x56f5 "tclinux_slave"`、`0x56ed "tclinux"`。**【已验证】**
  - `fopen("/tmp/dual_image_boot_flag","w")`、`fwrite(&c,1,1,fp)`、`fclose`；然后 `system("/userfs/bin/mtd writeflash /tmp/dual_image_boot_flag 1 2097152 reservearea")`；**忽略 system() 返回值**，返回 0。字符串 `0x5813 "/userfs/bin/mtd writeflash %s %lu %lu %s"`、`0x5811 "w"`。**【已验证】**
  - 语义：`blapi_cmd system set_boot_flag tclinux` → 写 '0'（主/A），`tclinux_slave` → 写 '1'（从/B）。`do_blapi_system_set_boot_flag` 的用法串：`0x6551 "blapi_cmd system set_boot_flag tclinux_slave/tclinux"`。
- `set_boot_flag_swap()`（0x2be4）：调用 `get_current_boot_flag(&flag)`；`flag==0` 写 `'1'`，否则写 `'0'`；同样 `mtd writeflash ... reservearea`；返回 0。**【已验证】**
- 注意：写的是 ASCII '0'/'1'（0x30/0x31），**不是**二进制 0/1；与 U-Boot `fhbootflag` 的二进制语义不兼容。若真的写进 flag 分区 byte0，0x30/0x31 都是“非 0” → U-Boot 会当 second 镜像；且 CRC 失配。**【推断，基于 lead 提供的 U-Boot 语义】**

### 2.3 `check_crcflag` / `checkimageCrc` / `calculate_crc32`
- `check_crcflag`（0x2e54）：
  ```
  flag = -1; get_current_boot_flag(&flag);
  local = (flag == 0) ? 1 : 0;       // clz(flag)>>5：仅当 flag==0 时为 1
  ret = checkimageCrc(local, &crc);
  if (ret == 0) printf("\nimage[%d] checksum=[%x] is ok\n", local, crc);
  return (ret==0) ? -1 : 0;          // 反汇编：成功返回 -1，失败返回 0
  ```
  即 **flag==0（当前 A）时检查 image[1]（tclinux_slave/B）；flag==1 时检查 image[0]（tclinux/A）**——检查的是“另一个槽”。**【已验证（反汇编）】**
- `checkimageCrc(int image, u32 *out)`（0x29c8）：
  - `image==0` → 设备名 `"tclinux"`（0x56ed）；否则 `"tclinux_slave"`（0x56f5）；
  - `fd = mtd_open(name, 0x101000)`（0x101000 = O_SYNC，只读；`mtd_open` 来自 `libapi_lib_utility.so` 0x1180：读 `/proc/mtd` 按 `strstr(line,name)` 匹配 → `open("/dev/mtd%d")`，无匹配则 `open(name)` 兜底）；
  - `lseek(fd,0,SEEK_SET)`、`read(fd,hdr,256)`；`read<=255` → `"\nerror: Could not get image header, file too small (%lu bytes), image[%d]"`；
  - 要求 `hdr[0]==0x32524448`（"HDR2"）且 `hdr[2] > 0xff`（`0x2a50..0x2a6c`），否则 `"\nerror: Bad trx header, image[%d]"`；
  - 调 `blapi_system_calculate_crc32(fd, hdr[2]-0x100, 0)`；**但该函数（0x2968）只 malloc 4KB、分块 read 丢弃、恒返回 0，未做任何 CRC 计算**；
  - 然后 `ldr r4,[sp,#12]`（`hdr[3]`），`cmp r4,#0`：**仅当 `hdr[3]==0` 才“成功”**，否则 `"\nerror: crc32 check fail, checksum error image[%d]"`；成功时 `*out=0`、返回 0。
  - 结论：此函数与真实 KernelA 的 `hdr[3]=0x6b4cf402` 矛盾 → **在 X3 上即使分区名匹配也必然失败**；且 `tclinux`/`tclinux_slave` 在 `/proc/mtd` 不存在，`mtd_open` 会直接失败。**【已验证】**
- HDR2 实际格式（由 `mtd3.bin`/`mtd7.bin` 验证，见 §4）与上面的空读桩无关：`hdr[3]` 是数据区 CRC32，非 0。

### 2.4 `secure_upgrade` / `secure_trx`
- `0x283c`、`0x27c0` 仅做 `get_blapi_dbg_switch(8,2)` 判断与 `ecnt_blapi_printf` 调试输出，然后 `return 0`。**没有实际升级逻辑**。**【已验证】**

### 2.5 用户态 CLI 调用链
- `tcci`（`/usr/bin/tcci`，stripped）导入 `blapi_system_get_current_boot_flag`、`blapi_system_check_crcflag`、`blapi_system_set_boot_flag_swap`（PLT：0x8a94/0x8ae8/0x8b84）。
- `tcci` 的 `sys bootflag` 子命令（0x9d08–0x9e6c）：`read` → `get_current_boot_flag` → `printf("current boot_flag = %d\n")`；`swap` → `set_boot_flag_swap()` → `get_current_boot_flag`；`checksum` → `check_crcflag()`（返回 -1 才继续打印）；其他 → `Usage: read/swap bootflag: sys bootflag read/swap/checksum`（字符串 `0x2993`/`0x29ca`）。**【已验证】**
- `blapi_cmd` 是另一个 CLI 前端（`blapi_cmd system set_boot_flag ...`，命令表见 `0x6551` 等）。

### 2.6 结论：厂商用户态 bootflag/镜像升级路径在本固件上是否可用
**不可用**（三重原因，均已验证）：
1. 目标分区名 `reservearea`、`tclinux`、`tclinux_slave` 不在 X3 的 `/proc/mtd`；`mtd`/`mtd_open` 找不到。
2. 即使能找到，`mtd` 工具和 `mtd_open(name, 0x101002)` 都要 `O_RDWR` 打开 `/dev/mtdX`，被内核 `mtdchar_open` 拒绝（EACCES）。
3. 数据语义也不对：用户态写 ASCII '0'/'1'，U-Boot 要二进制 0/非 0；`checkimageCrc` 的“CRC”是空桩且要求 `hdr[3]==0`。
→ X3 的 A/B 切换实际由 U-Boot `fhbootflag`（或 FiberHome 的 `libfhdrv_kdrv_board`/`libLedState` 升级框架）完成，不是 libblapi 这套。

---

## 3. `mtd` 工具与内核 mtd 写保护

### 3.1 `/userfs/bin/mtd`（MD5 `c68e30e6a3...`，A/B 相同）
- 用法（strings 0x465c 起）：`writeflash <imagefile> <n> <offset> <device>`、`readflash <imagefile> <n> <offset> <device>`；`n`/`offset` 用 `atoi()` 解析（十进制）。
- 设备名解析（`0x91e0` 辅助函数）：`fopen("/proc/mtd","r")`，逐行 `sscanf(line,"mtd%d:",&num)` + `strstr(line,name)`；匹配则 `snprintf("/dev/mtd%d")` 并 `open(...,0x101002=O_RDWR|O_SYNC)`；无匹配则 `open(name,flags)` 兜底。
- 所以 `mtd ... reservearea`/`tclinux` 在 X3 上匹配不到 → `open("reservearea")` 失败 → `Could not open mtd device: <name>`（实测）。
- 实测（只读 `readflash`）：
  - `mtd readflash /tmp/x 1 2097152 reservearea` → `mtd[readflash]:device=reservearea tclen=1 tcoffset=2097152` → `Unlocking reservearea ...` → `Could not open mtd device: reservearea`，RC=1。
  - `boot`/`mtd0`/`flagA`/`config` 同样 `Could not open mtd device`（不是名字问题，是 **O_RDWR 被内核拒绝**）。

### 3.2 内核 `mtdchar_open` 的写保护（KernelA 反汇编，0xc036f2bc）
内核符号：`mtdchar_open`@0xc036f2bc（`/proc/kallsyms`；内核 Image 基址 0xc0088000，KernelA HDR2 的 FIT 中 kernel 解压后 14,610,432 B）。
反汇编要点：
```
c036f2c0: ldr r3,[r0,#48]      ; inode->i_rdev
c036f2c4: ldr r2,[r1,#36]      ; file->f_flags
c036f2c8: ubfx r3,r3,#0,#20    ; minor
c036f2cc: tst r2,#2            ; O_RDWR ?
c036f2d4: beq 2e0
c036f2d8: tst r3,#1            ; 奇数 minor = *ro 节点
c036f2dc: bne 3c4              ; -> return -EACCES (-13)
...
c036f30c: ldrb r3,[mtd]        ; mtd->type
c036f310: cmp r3,#0; beq 364   ; MTD_ABSENT -> -ENODEV (-19)
c036f318: ldr r3,[file,#36]; tst r3,#2; beq 380   ; 非 O_RDWR 直接放行
c036f324: ldr r3,[mtd,#4]; tst r3,#0x400; beq 344 ; 需 MTD_WRITEABLE(0x400)
c036f330: ldr r2,[mtd,#16]; cmp r2,#0x1e91a4ad; beq 36c  ; 否则 EACCES
c036f36c: ldr r2,[mtd,#20]; cmp r2,#0xb4852b7a; bne 344  ; 否则 EACCES
c036f344: mvn r5,#12           ; -13 = EACCES
```
即：**O_RDWR 打开 `/dev/mtdX`（偶数 minor）必须同时满足 `mtd->flags & 0x400` 且 `mtd->erasesize == 0x1e91a4ad`、`mtd->writesize == 0xb4852b7a`**（两个“写令牌”魔数），否则 `-EACCES`。普通分区的 erasesize=0x20000、writesize=0x800 → 全部被拒。**【已验证（反汇编+实测 EACCES）】**
- 实测：`/dev/mtd0/1/2/3/11` O_RDWR 全部 `Permission denied`；`/dev/mtdblock1/2/3/11` O_RDWR 成功。读（O_RDONLY）`/dev/mtd1` 正常。
- 因此：`mtd`、`flash_erase`、`nandwrite`（busybox 符号链接）、`tcci`、以及任何 `open("/dev/mtdN", O_RDWR)` 的用户态工具在 stock 下都写不了 flash。
- 相关内核写接口（供官方升级解锁用）：
  - `fhdrv_kdrv_flash_partition`@0xc036b5f8（exported T）：`get_mtd_device(NULL, idx)` 后，当第二参数非 0 时写 `[mtd+16]=0x56`、`[mtd+20]=0x56`；参数为 0 时走 0xc036b638 分支（未完全厘清）。**【已验证（部分）】**
  - `fhdrv_kdrv_get_partition`@0xc03819ac（exported T）：按 `r0` 选分区集合（r0==0 时对 4 个 mtd 索引逐个调 `fhdrv_kdrv_flash_partition(idx, r1)`；r0==3 时对另一组 4 个索引；r0==255 时对表内所有）；表在 0xc0f02708（.bss 运行时初始化，静态不可读）。**【已验证（反汇编）】**
  - 用户态入口：`fhdrv_kdrv_flash_set(arg0,arg1)`（`libfhdrv_kdrv_board.so` 0x190ac / `libfhdrv_kdrv_board_impl.so` 同地址）→ 向 `/dev/fhdrv_kdrv_board` 发 ioctl；内核模块 `fhdrv_kdrv_board.ko` 的 `fhdrv_kdrv_flash_set_handle`@0x2638 校验 cmd==`0x40085318` 后调用 hook；`fhdrv_kdrv_board_impl2.ko` 的 `flash_set` 直接 `fhdrv_kdrv_get_partition(r0,r1)`。**【已验证】**
  - `libfhdrv_kdrv_board.so` 的 `fhdrv_kdrv_open_partition`（0x7f7c）在打开 `/dev/mtd1`（flagA，0x7ac0）前先调用 `fhdrv_kdrv_flash_set(0,0)`；`fhdrv_kdrv_close_partition`（0x873c）结束前调用 `fhdrv_kdrv_flash_set(fd,1)`。**【已验证】**
  - 推断：官方升级/切槽工具正是靠这套 `flash_set` 解锁让 `open("/dev/mtdN", O_RDWR)` 通过（`mtdchar_open` 的两个魔数应由解锁路径写入，但 `fhdrv_kdrv_flash_partition` 写 0x56 的分支与魔数关系尚未完全对上，见 §9）。**【推断/未知】**

### 3.3 内核自身的 rootfs 回滚
`fhdrv_kdrv_rootfs_roll_back`@0xc008a3b4：字符串 `/dev/mtdblock9`（B rootfs）、`/dev/mtdblock5`（A rootfs）、`"rootfs trying roll back %s.\n"`、`"rootfs mount roll back %d.\n"`；根据参数选 A/B rootfs 尝试挂载回滚，并调用 `fhdrv_kdrv_set_rootfs_bootstate`@0xc03711b8（只写全局 `[0xc0e92284+1]`，不是直接写 flag 分区）。说明内核对 rootfs 挂载失败有回滚逻辑，但未见其直接改写 flagA/flagB。**【已验证（反汇编）】**

---

## 4. flag 分区结构、HDR2 与 NAND 上的镜像格式

### 4.1 flagA / flagB（U-Boot 双镜像启动标志）
- 分区：`mtd1 flagA`（NAND 偏移 0x200000，512KB）、`mtd2 flagB`（0x280000，512KB）；只用了各自起始 16 字节。
- 当前 dump（`x3_dump/mtd1.bin`、`mtd2.bin`）：偏移 0..15 = `00 00 00 00 00 00 00 00 00 00 00 00 84 2a 39 90`，其余全 0xFF。**【已验证】**
- 结构（综合 U-Boot 分析（lead）与 `libfhdrv_kdrv_board.so` 的 `set_startflag` 反汇编）：
  ```
  struct fh_flag {           // 16 bytes
    u8 kernel;               // +0  0=主镜像(A)，非0=第二镜像(B)
    u8 rootfs;               // +1  0=主 rootfs(A)，非0=第二 rootfs(B)
    u8 app;                  // +2  0/1（app/其他分区标志；当前 0）
    u8 resv3;                // +3
    u8 cur_system;           // +4  当前系统号（FiberHome 用户态写；当前 0）
    u8 pad[7];               // +5..+11 = 0
    u32 crc_be;              // +12..+15  CRC32(前 12 字节)，大端
  };
  ```
- **CRC 公式（已验证）**：反射 CRC-32（poly `0xEDB88320`，init `0xFFFFFFFF`，无 final xor；等价 zlib.crc32 结果再 xor 0xFFFFFFFF），对前 12 字节计算，结果按**大端**写入 +12..+15。
  - 12×0 → CRC = `0x842a3990` → 存 `84 2a 39 90`，与 mtd1/mtd2 dump 完全一致。**【已验证】**
  - `01 01` + 10×0 → CRC = `0xde01aa3f` → 16 字节 = `01 01 00 00 00 00 00 00 00 00 00 00 de 01 aa 3f`。**【已验证（公式计算）】**
- 两个 flag 互为备份：U-Boot 读 flagA，CRC 坏则读 flagB；都坏则走 “Boot from reserved partition”（lead 已确认）。`libfhdrv_kdrv_board` 的 `fhdrv_kdrv_flag_protect`/`flag_repair` 也印证：flagA/flagB 不等时修复、两者都坏时报错（字符串 0x1c03c..0x1c154）。**【已验证（字符串/反汇编）＋lead 结论】**
- 内核 `/proc/driver/fhdrv_kdrv/bootflag` 显示 `kernel 0 / rootfs 0 / app 0`：由 `fhdrv_kdrv_get_env_from_boot`@0xc03712fc 从 boot env（0x80001000/0x1a0，推测为 U-Boot 传递的 boot env 结构）取 `[0]→kernel, [2]→rootfs, [4]→app` 填全局；`fhdrv_kdrv_bootflag_proc_show`@0xc0371294 打印全局 +20/+21/+22。不是直接读 mtd1/2。**【已验证（反汇编）】**
- `/proc/cmdline` 的 `bootflag=0` 与当前 A 槽一致；`root=/dev/mtdblock5` 为 A rootfs。**【已验证】**

### 4.2 NAND 上 KernelA/KernelB 的 HDR2 + FIT
- `mtd3.bin`（KernelA）与 `mtd7.bin`（KernelB）起始 256 字节为 **HDR2**：
  | 偏移 | 值（A） | 值（B） | 说明 |
  |---|---|---|---|
  | +0x00 | `48 44 52 32` ("HDR2") | 同 | magic `0x32524448` |
  | +0x04 | `0x00000100` | 同 | 头长度 256 |
  | +0x08 | `0x0043e624` | `0x00438eac` | 总长（含 256 头） |
  | +0x0c | `0x6b4cf402` | `0xd9abebc1` | 数据区 CRC32（LE 存放） |
  | +0x10 | `"7.3.267.0_v000\n"` | 同 | 版本串（16 字节） |
  | +0x20.. | 0（含 0x0a 等） | | 其余保留 |
- **CRC 验证（已验证）**：对 `[0x100, total_len)` 计算反射 CRC-32（poly 0xEDB88320，init 0xFFFFFFFF，无 final xor），A=`0x6b4cf402`、B=`0xd9abebc1`，与 +0x0c 完全吻合。注意这里存的是**小端**（与 flag 的大端不同）。
- HDR2 之后（+0x100）是 **FIT（FDT）镜像**：`d0 0d fe ed`，totalsize = `total_len - 0x100`（A 0x43e524、B **0x438dac**；0x438eac 是 HDR2 total）；FIT 内含 `images/fdt@1`（ECONET FDT，arm）与 `kernel@1`（type=kernel, arch=arm, os=linux, compression=lzma, load/entry=0x80088000, sha1 hash）。`kernel@1` 的 lzma 数据在 FIT+0x209c（=HDR2 文件偏移 0x219c），解压得 14,610,432 B ARM32 内核（`Linux version 4.4.115`）。**【已验证】**
- `/proc/cmdline` 的 `tclinux_info=0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a,0x438dac,0x209c,0x43699b,0xcc,0x19bec73` 与 A/B 的 HDR2/FIT 大小对应：第一项=HDR2 总长−0x100（A 0x43e524，B 0x438dac）、第二项=0x209c（FIT 内 kernel 数据偏移）、第三项=0x43c112（kernel@1 lzma 数据长度）、第四项 0xcc=RootfsX_Header 大小、第五项=rootfs 数据长度。**【已完全验证；见 boot_format §4.3，旧"未完全解"作废】**
- `mtd4.bin`（RootfsA_Header，0xcc=204 B）是 FDT：`d0 0d fe ed`、`rootfs image`，images/filesystem@1 `ECONET Root File System`；`mtd5/mtd9` 是对应 squashfs 数据（分区/data 区长度均 29,359,924 B=0x1bfff34；squashfs 实际长度 A 28,805,770 / B 26,995,827；解包得 `rootfsA.sqfs`/`rootfsB.sqfs`）。

---

## 5. FiberHome 升级框架与 A/B 槽控制

### 5.1 `libfhdrv_kdrv_board.so`（`/fhrom/lib/`，负责分区打开/写与 startflag）
导出符号（文件 vaddr）：
- `fhdrv_kdrv_get_startflag`@0x691c：**不读 flag 分区**；调 `fhdrv_kdrv_get_image_state(&state,0)`，state 来自 `/proc/driver/fhdrv_kdrv/activeflag`（kernel/rootfs）与 `/var/fhdrv_kdrv/active_flag`（app）（`get_image_state`@0x886c 的反汇编：循环 0..2，读文件并取 key 值；`0x1c888 "/proc/driver/fhdrv_kdrv/activeflag"`、`0x1c8ac "/var/fhdrv_kdrv/active_flag"`、key 表 `0x26914 → "kernel","rootfs","app"`）；返回位掩码（bit1=kernel、bit2=rootfs、bit3=app；bit4 因 state[3] 恒 0 而清）。
- `fhdrv_kdrv_set_startflag(int flagmask, int cmd)`@0x5fdc：
  - 参数：`cmd`（r1）必须 0/1，`flagmask`（r0）≥0；日志 `"... flag=%d, cmd=%d."`（0x1c198）。
  - 调 `get_image_state`；调 `flag_protect`（0x5a0c，见下）；按 bit 更新 4 字节标志：
    - bit1（0x2）→ `s_buff[0]`（kernel）；bit2（0x4）→ `s_buff[1]`（rootfs）；bit3（0x8）→ `s_buff[2]`（app）；bit4（0x10）→ `s_buff[3]`；未置位的字节保持原值。
    - 以 bit1 为例（0x62d4–0x6330）：若 `s_cur_system == s_nex_system` 且 `state.kernel==1` 则置 0，否则置 1（bit2/bit3 类似，分别比较 globals 并看 `state[1]`/`state[2]`；bit4 仅看 `state[3]`）。
  - `s_buff[4] = (u8)s_cur_system`（日志 `s_buff[4]=%d, s_nex_system=%d`，0x1c240）；对 `s_buff[0..11]` 调 CRC 函数（0x8d20，即 `update_crc`/crc32），`ntohl` 后写 `s_buff[12..15]`。
  - 写盘：`open_partition(3, 16, 0)` → `write_partition(s_buff, 16, 0, 3)` → `close_partition(3, 0)`；再 `open_partition(4, 16, 0)` → `write_partition(s_buff, 16, 0, 4)` → `close_partition(4, 0)`；返回 0。
  - 分区类型映射（`open_partition`@0x7f7c 的跳表 + 各 helper）：
    - type 1 = kernel（按 state.kernel 选 `/dev/mtd3`(A) 或 `/dev/mtd7`(B)；helper 0x6c0c，字符串 0x1c400/0x1c48c）
    - type 2 = rootfs（按 state.rootfs 选 `/dev/mtd6`(A) 或 `/dev/mtd10`(B)；helper 0x71e0，0x1c4e4/0x1c54c）
    - type 3 = flagA → **`/dev/mtd1`**（helper 0x7ac0：先 `fhdrv_kdrv_flash_set(0,0)`，再 `open("/dev/mtd1", 2)` = O_RDWR）
    - type 4 = flagB → **`/dev/mtd2`**（helper 0x7ce0）
    - type 5 = app（helper 0x77b4，`/dev/mtdx`/0x1c580）
    - type 10 = userct（helper 0x7f00；"don't have userct partition!" 0x1c690）
  - 辅助函数：`fhdrv_kdrv_flag_read`（0x571c 区，读 /dev/mtd1|2 16 字节）、`flag_verify`（CRC 校验，0x56a8 区，`"crc verify failed!"` 0x1bfcc）、`flag_repair`（0x5478 区，写回 16 字节）、`flag_protect`（0x5a0c 区：比较 flagA/flagB，不一致则修复；`"flaga&b is not equal."` 0x1c10c、`"flagb and flaga both fail!"` 0x1c12c、`"protect flaga&b succ."` 0x1c154）、`fhdrv_kdrv_switch_system`（0x5198 区：get/set startflag 切换）。
- **意义**：FiberHome 用户态把 flagA/flagB 当作 U-Boot flag 分区写（16 字节、CRC 大端），byte0/byte1 就是 kernel/rootfs 启动槽标志；并额外把当前系统号写入 byte4（U-Boot 是否使用 byte4 未知）。`set_startflag` 只在官方升级/切换系统时调用（`libLedState` 的 active/commit 流程），不是普通启动路径。**【已验证（反汇编）】**
- 写 flag 时先 `fhdrv_kdrv_flash_set(0,0)` 解锁，然后 O_RDWR 打开 `/dev/mtd1`、`/dev/mtd2`；关闭时 `fhdrv_kdrv_flash_set(fd,1)` 重新上锁。**【已验证】**

### 5.2 `libLedState.so`（`/fhrom/lib/`，真正的升级引擎；文件名有误导性）
`libLedState.so` 同时包含 LED 与升级代码；`ajax`/`libatos_port` 的 `upgrade_init`、`send_to_buffer`、`await_writer_to_end`、`release_soucre` 都由它导出（`readelf -sW`：`upgrade_init`@0xec18、`send_to_buffer`@0xb700、`await_writer_to_end`@0x11198、`release_soucre`@0xe8a4）。
字符串/函数清单（rodata 0x13000–0x14800 区）：
- 升级流程：`upgrade_init`、`mem_upgrade`、`write_fill_data`、`decrypt_file_write`、`write_frk_type`、`open_signature`、`open_image`、`write_signature`、`bsp_write_handler`、`write_image`、`close_image`、`file_write_handler`、`write_file`、`run_upgrade_shell`、`create_upgrade_status_info`、`upgrade_status_notinit`、`get_upgrade_status`、`get_upgrade_start_flag`、`set_upgrade_start_flag`、`set_upgrade_timeout`（`fh_set_upgrade_timeout`）、`get_hardware_version`、`write_img_to_flash_handler`、`file_verify`、`check_crc`、`check_image_head_handle`、`handler_head`、`image_buffer_init`、`get_upgrade_status`。
- 加密/签名：`IS_ENC_IMAGE`（0x1a70/0x134…）、`EVP_aes_128_cbc`（0x19af）、`encode_Algo:%d--aes128`（0x13558）、`decrypt_file_write`、`IS_DIGITAL_SIGNATURE_IAMGE`（0x1ab9）、`signature_buf`、`signature_flag`、`g_public_key`、`g_table_public_key`、`open_signature`/`write_signature`/`close_signature`；`/var/rsa.pub`（0x13afc）、`/var/firmware.bin`（0x13b34）、`/var/sha246_nohex.sign`（0x13b84）、`openssl dgst %s -verify %s -signature %s %s`（0x13b9c）、`signature fail`/`signature verify complete`、`dig_signature.bin`。
- 头部/版本/兼容性检查：`g_head_info`、`g_head_info_outside`、`head_buf`、`handler_head`、`check_sw`、`check_dt`、`check_ot`、`check_hw`（0x1e03/0x1e3d/0x1e60/0x1e86）、`g_fw_version_flag`、`head_sw_version is %s`、`cur_sw_version is %s`、`the result of softversion compare is %d`、`The image's software version is lower than current's !`、`head_device_type is null`、`framework version is lower, do nothing`。
- active/commit 语义：`std_get_active_softwareimage`、`set_active_softwareimage`、`std_get_commit_softwareimage`、`std_valid_softwareimage`、`std_version_softwareimage`、`std_get_softwareimage_version`、`std_get_softwareimage_state`、`set_update_all_active_flag`、`std_active_softwareimage`、`std_commit_softwareimage`、`set_part_version`、`omci_set_commit_flag`、`omci_device_reboot`、`st_ocmi_upgrade_recover_section`、`standard_omci_upgrade_temp_switch_section`、`fhdrv_kdrv_set_startflag`。
- 写 flash：`bsp_write_handler` → `fhdrv_kdrv_write_partition`；`open_image` → `fhdrv_kdrv_open_partition(type,len,cmd)`；`close_image` → `fhdrv_kdrv_close_partition`（导入符号见 `readelf -sW` UND：`fhdrv_kdrv_open_partition`、`fhdrv_kdrv_write_partition`、`fhdrv_kdrv_close_partition`、`fhdrv_kdrv_set_startflag`、`fhdrv_kdrv_set_rootfs_bootstate` 等）。
- `upgrade_init` 调用形态（反汇编 `libatos_port.so` 与 `ajax`）：`upgrade_init(0x1e00000 或 0x6400000, mode, 0)`（30MB/100MB 缓冲上限；mode=2 用于 HTTP 上传流，mode=3 用于本地文件/下载流）；随后 512B 块循环 `send_to_buffer`，最后 `await_writer_to_end`；失败 `release_soucre`。
- **`upgrade_init` 流程（据字符串+调用点，推断）**：读入镜像头（`g_head_info`，`handler_head`/`check_image_head_handle`）→ 校验头部 magic/长度/CRC → 若 `IS_ENC_IMAGE` 用 AES-128-CBC 解密（`decrypt_file_write`，`encode_Algo`）→ 若 `IS_DIGITAL_SIGNATURE_IAMGE` 用 `/var/rsa.pub` + `openssl dgst` 验签 → `check_sw`/`check_dt`/`check_ot`/`check_hw`/版本比较 → 按 image 内分段调 `open_image`/`write_image`/`close_image` → `fhdrv_kdrv_open_partition(type,...)` 写 kernel/rootfs/app 分区 → 结束时 `set_startflag`/`std_active_softwareimage`/`std_commit_softwareimage`/`set_part_version` 切换 active/commit → `await_writer_to_end` → 上层重启。
- 头部字段（lead 用 REA 补充）：`g_head_info` 偏移 0x49=hw ability，0x80=onu type `"MTK_EN7562CT"`，0xa4=flags（`IS_ENC_IMAGE`/`IS_DIGITAL_SIGNATURE_IAMGE`）；本报告未独立复核这些偏移，标注为 **lead 证据（待合并）**。
- **active/commit 与 flagA/flagB 的关系（当前结论）**：`libLedState` 的 `std_active_softwareimage`/`std_commit_softwareimage`/`set_update_all_active_flag` 是 FiberHome 的“软件镜像 active/commit”抽象，最终通过 `fhdrv_kdrv_set_startflag` 写 flagA/flagB（byte0/byte1，及 byte4=当前系统号），并可能配合 `/var/fhdrv_kdrv/active_flag` 与 UBI/reserved 分区里的版本/状态文件（`set_part_version`、`/var/fhdrv_kdrv/active_flag`）。**未发现它写 U-Boot env 或 `reservearea`**。`/proc/tc3162/gpon_bootflag`、`gpon_commitflag`（eth.ko 字符串 0x278f0/0x27908）是另一个（GPON/OMCI）bootflag 机制，与 U-Boot flagA/B 的关系未验证（lead 提到读它会 segfault）。**【部分已验证/部分未知】**

### 5.3 `libatos_port.so`（TR-069/自动升级，`/fhrom/lib/`）
- `devapi_update_image`@0x7fc8：`access("/var/Image")` → `open("/var/Image")` → `upgrade_init(0x1e00000,3,0)` → 512B 块 `send_to_buffer` → `await_writer_to_end`；成功 `devapi_reboot_no_pthread(1)`；失败 `devapi_safe_system("rm -rf /var/Image")`。字符串 `0x2d604 "/var/Image"`、`0x2d658 "rm -rf /var/Image"`、`0x2d69c "upgrade status ok"`。
- `devapi_update_image_for_delay`@0x8190：同上，带状态机（`g_upgrade_status_flag`：0→4→5/6）与互斥锁。
- `devapi_flash_update_image`@0x8404：调 `download_upgrade`（UND，实际由 libLedState/其他实现）后设状态 5/6。
- `hg_download_upgradefile`@0x76c0 等：下载 `.img` 到 `/var/%s`、校验升级类型。
- 结论：TR-069/自动升级也是“下载到 `/var/Image` → `upgrade_init/send_to_buffer` 流式写 flash → reboot”。

### 5.4 网页升级流程（`/www/cgi-bin/ajax` + `version_up.js` + nginx）
- 前端 `www/js/version_up.js`：
  - 本地升级：表单 `enctype=multipart/form-data`，`action="../nginx_upgradecgi?method=upload&action=upgradeimage"`（第 282 行）；成功后显示 `UPLOADSUCCESS`，再 `XHR.post("web_reboot")` 重启（第 364–380 行）。
  - 在线升级：`POST ../cgi-bin/ajax?method=upload&action=automatic_upgrade`（带 sessionid，第 232 行），成功后 `web_reboot`。
  - 仅允许 `.img` 扩展名（第 306–310 行）。
- nginx（`/fhrom/fhconf/nginx.conf` 等）：`location = /nginx_upgradecgi` 仅允许 POST 且 query 含 `method=upload&action=`，`proxy_pass http://127.0.0.1:8840/cgi-bin/ajax?$query_string`；`/cgi-bin/` 也反代到 127.0.0.1:8840（即 ajax 由后端 8840 服务处理）。**【已验证】**
- `ajax`（`/www/cgi-bin/ajax`，ARM32）关键字符串与代码：
  - `0x4b034 "/var/WEBImage"`、`0x4b250 "/var/Image"`、`0x4b240 "upgradeimage"`、`0x4b25c "commonfile"`、`0x4b268 "path"`、`0x4b2b0 "%s/%s"`、`0x4b2f0 "UPLOADSUCCESS"`、`0x4b37c "UPLOADFAIL"`、`0x4b3d4` 等。
  - `0x4bb0c "/var/Image"`、`0x4bb18 "ready to upgrade"`、`0x4bb2c "/rom/fhbin/upgrade"`、`0x4bb40 "/var/upgrade_fail1"`、`0x4bb54 "upgrade_result"`、`0x4bb64 "ready to do preconfig upgrade"`、`0x4bb84 "/rom/fhbin/upgrade web_M"`。
  - **上传/升级处理**（反汇编 0x1ee54–0x1f20c）：解析 action；`upgradeimage` → 目标路径 `/var/Image`；`commonfile` → 取 `path` 字段校验 `access(path,0)`、`access(path,2)` 后 `sprintf(dest,"%s/%s",...)`；调 `UPLOADCGI_UploadFIle(dest, 4, 0x6400000)`（函数 0x1f76c）。该函数：`getenv("CONTENT_LENGTH")` → 大小检查（`file size is too small/big`）→ **`upgrade_init(0x6400000, 2, 0)`** → 读 multipart 体 → `send_to_buffer` → `await_writer_to_end` → `release_soucre`；返回 `UPLOADSUCCESS`/`UPLOADFAIL`（`0x4b574 " %d upgrade init failed, status = %d "`）。
  - **自动升级处理**（0x1e8xx）：`wget -O /var/WEBImage <url>`（`0x4b010 "wget -O %s %s"`、`0x4b020 "download %s failed"`）→ `upgrade_init(0x6400000, 3, 0)`（0x1e8d0）→ 读 `/var/WEBImage` → `send_to_buffer` → `await_writer_to_end`；失败 `update image failed`（0x4b16c）。
  - **legacy `/rom/fhbin/upgrade` 路径**（0x21290、0x21358）：`access("/var/Image",0)==0` 时 `system("/rom/fhbin/upgrade")` / `system("/rom/fhbin/upgrade web_M")`，并检查 `/var/upgrade_fail1`；但设备上 **`/rom` 不存在**（`ls: /rom: No such file or directory`），且 `ajax` 的本地升级主路径（0x1ee54/0x1f76c）并不经过它 → 判定为旧平台/遗留代码（对 X3 实际不生效）。**【已验证】**
  - `ajax` 依赖 `libLedState.so`（NEEDED 列表含 `libLedState.so`、`libfhdrv_kdrv_board.so`、`libfhdrv_kdrv_board_impl.so`、`libapi_lib_utility.so`、`libblapi_system.so` 等），PLT 导入 `upgrade_init`、`send_to_buffer`、`await_writer_to_end`、`release_soucre`。**【已验证】**
- **完整链路（本地网页升级，已验证到函数级）**：
  `version_up.js` → POST `nginx_upgradecgi?method=upload&action=upgradeimage` → nginx 反代 `127.0.0.1:8840/cgi-bin/ajax` → `ajax` 上传处理 `UPLOADCGI_UploadFIle` → `upgrade_init(100MB, mode=2, 0)` + `send_to_buffer`（同时落盘 `/var/Image`？代码中 dest 参数为 `/var/Image`）→ `await_writer_to_end` → libLedState 校验/解密/验签/写 flash（`fhdrv_kdrv_open_partition/write_partition`）→ `fhdrv_kdrv_set_startflag`（写 flagA/flagB）→ 返回 `UPLOADSUCCESS` → JS 调 `web_reboot` → 重启切槽。在线升级类似，只是先 `wget -O /var/WEBImage` 再 `upgrade_init(mode=3)`。
- 未直接看到 `ajax` 写 `/tmp/dual_image_boot_flag` 或调用 `libblapi_system` 的 bootflag 函数；`/tmp/dual_image_boot_flag` 只在 `libblapi_system.so` 出现。**【已验证（全 rootfs grep）】**

---

## 6. 从 stock Linux 安全切换启动槽到 B（及回 A）

### 6.1 目标状态
- 切到 B：flagA 与 flagB 都应为
  `01 01 00 00 00 00 00 00 00 00 00 00 de 01 aa 3f`
  （kernel=1、rootfs=1、app=0、byte4=0、CRC=0xde01aa3f 大端）。
- 回 A：flagA 与 flagB 都为
  `00 00 00 00 00 00 00 00 00 00 00 00 84 2a 39 90`（当前值）。
- 依据：U-Boot 读 flag：byte0=kernel（0=主 KernelA，非 0=KernelB），byte1=rootfs（0=RootfsA/mtdblock5，非 0=RootfsB/mtdblock9）；CRC 必须匹配，否则回退另一分区；两 flag 均坏则 reserved。切 B 后预期 cmdline `bootflag=1`、`root=/dev/mtdblock9`、加载 mtd7 KernelB。**【布局/CRC 已验证；U-Boot 选择逻辑据 lead】**

### 6.2 方案 A（推荐，最稳）：U-Boot 控制台
- 串口进 U-Boot：`fhbootflag set 1`（写二进制 0/1 到两 flag 的 byte0/byte1 并重算 CRC）→ `reset`。
- 回 A：`fhbootflag set 0` → `reset`。
- 优点：不依赖内核/用户态写保护，原子性由 U-Boot 实现（先写 A 再写 B 或反之由 U-Boot 决定）。**【推断：据 lead 对 U-Boot 的分析】**

### 6.3 方案 B（无需串口，从 stock Linux）：经 `/dev/mtdblock1`、`/dev/mtdblock2`
约束与理由：
- `/dev/mtdN` char 的 O_RDWR 被 `mtdchar_open` 拒绝（EACCES），`mtd`/`flash_erase`/`nandwrite`/`tcci` 全部不可用；`/dev/mtdblockN` O_RDWR 可用（实测），写入经块层→`mtdblock`→`mtd_write`，绕开 mtdchar 检查。
- 写 16 字节会触发 mtdblock 对 NAND 擦除块（0x20000）的读-改-写；flag 分区其余内容全 0xFF，因此块 0 被擦除后重写为“前 16 字节新 flag + 其余 0xFF”，不会破坏其他数据（flag 分区只用前 16 字节）。
- 先写 flagA、读回校验成功后再写 flagB；任意时刻至少一个 flag 有效（写 A 时 B 仍为旧值；写 B 时 A 已是新值）。

步骤（示例；实际执行前请确认允许写设备）：
```sh
# 1) 备份两个 flag 分区前 512B（只读）
dd if=/dev/mtdblock1 of=/tmp/flagA.bak bs=512 count=1
dd if=/dev/mtdblock2 of=/tmp/flagB.bak bs=512 count=1
# 2) 构造 B 槽 flag（16B + 496×0xFF 的 512B 扇区）
printf '\x01\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\xde\x01\xaa\x3f' > /tmp/flagB.hdr
head -c 496 /dev/zero | tr '\0' '\377' > /tmp/flagB.pad
cat /tmp/flagB.hdr /tmp/flagB.pad > /tmp/flagB.sector   # 512B
# 3) 写 flagA，sync，读回校验
dd if=/tmp/flagB.sector of=/dev/mtdblock1 bs=512 count=1 conv=notrunc
sync
dd if=/dev/mtdblock1 of=/tmp/flagA.new bs=16 count=1
od -An -tx1 /tmp/flagA.new        # 应为 01 01 00*10 de 01 aa 3f
# 4) 校验通过后写 flagB，sync，读回校验
dd if=/tmp/flagB.sector of=/dev/mtdblock2 bs=512 count=1 conv=notrunc
sync
dd if=/dev/mtdblock2 of=/tmp/flagB.new bs=16 count=1
od -An -tx1 /tmp/flagB.new        # 同上
# 5) （可选）再用只读 char 设备确认：dd if=/dev/mtd1 bs=16 count=1 | od -An -tx1
# 6) 重启（需用户/lead 明确批准）：reboot
```
- 回 A：把 `/tmp/flagA.bak` 的前 16 字节（`00×12 84 2a 39 90`）按同样方式写入 mtdblock1、mtdblock2（先 A 后 B，读回校验）→ `reboot`；或 U-Boot `fhbootflag set 0`。
- 校验 CRC（可在设备上用 `od`+手工，或主机 Python）：
  ```python
  def crc_lsb(d, init=0xffffffff, poly=0xEDB88320):
      c=init
      for b in d:
          c^=b
          for _ in range(8): c=(c>>1)^(poly if c&1 else 0)
      return c
  # A: crc_lsb(b'\0'*12)=0x842a3990 -> 84 2a 39 90
  # B: crc_lsb(b'\x01\x01'+b'\0'*10)=0xde01aa3f -> de 01 aa 3f
  ```
- 注意：
  - `dd` 必须用 `conv=notrunc`，`bs=512 count=1`；**不要**用 `bs=16` 以外的方式写到非 0 偏移。
  - 写完后 `sync` 很重要（mtdblock 缓存刷写）；若断电发生在擦除块 0 的擦除/写回期间，该 flag 分区 CRC 失效，U-Boot 会回退到另一分区；由于先写 A 后写 B，最坏情况是 A 坏/B 旧值 → 仍按旧槽启动；若在写 B 时断电且 A 已新值 → A 有效（新槽）→ 仍可启动。
  - 若 B 槽启动失败：串口进 U-Boot 用 `fhbootflag set 0` 或直接写回 A flag；内核侧 rootfs 挂载失败时 `fhdrv_kdrv_rootfs_roll_back` 可能尝试 `/dev/mtdblock5`（A rootfs）回滚（推断），但 U-Boot kernel 标志需恢复。
  - **不要**用 libblapi `set_boot_flag`（写 `reservearea` 不存在 + ASCII '0'/'1' 语义错 + CRC 错）；不要用 `tcci sys bootflag`；不要用 `mtd writeflash`/`flash_erase`/`nandwrite`（char O_RDWR EACCES）。
  - 若希望完全走“官方方式”写 flag：可用 `libfhdrv_kdrv_board.so` 的 `fhdrv_kdrv_set_startflag`（会先 `fhdrv_kdrv_flash_set(0,0)` 解锁再写 `/dev/mtd1`/`/dev/mtd2`），但需要写一个调用该库的小程序（或经 `libLedState` 的 active/commit 接口），并且 `s_cur_system`/`s_nex_system` 全局初值、`flag_protect` 修复逻辑等未完全动态验证，风险高于 mtdblock 直写；仅作为备选/研究项。

### 6.4 切槽后的验证点
- 重启后：`cat /proc/cmdline` 应含 `bootflag=1`、`root=/dev/mtdblock9`；`cat /proc/driver/fhdrv_kdrv/bootflag` 应显示 `kernel 1 / rootfs 1 / app 0`；`cat /proc/version` 应显示 KernelB 构建时间（2023-06-30 左右）与版本 7.3.267.0_v000；`cat /proc/mtd` 不变。
- 若启动进入 B 后想回 A：按 §6.3 写回 A flag 或 U-Boot `fhbootflag set 0`。

---

## 7. 升级镜像格式总结 & 用官方升级机制刷自定义镜像的条件

### 7.1 两种“镜像格式”
1. **NAND 分区镜像**（U-Boot/内核直接消费）：
   - KernelA/B：`HDR2`（256B，magic `HDR2`、hdr_len=0x100、total_len、data CRC32 LE、版本串）+ FIT（FDT：fdt@1 + kernel@1 lzma，load/entry 0x80088000，sha1）。
   - RootfsA/B：`RootfsX_Header`（204B FIT，描述 `ECONET Root File System`）+ `RootfsX_Data`（squashfs；数据区 29,359,924 B；实际 squashfs A 28,805,770 / B 26,995,827）。
   - flagA/flagB：16B `{kernel,rootfs,app,resv3,cur_system,pad[7],crc_be}`（见 §4.1）。
2. **FiberHome 升级包（.img，给 libLedState 的 upgrade_init/send_to_buffer 流式解析）**：
   - 不是简单 HDR2/FIT；`libLedState` 有自己的头部（`g_head_info`，字段偏移 0x49 hw ability、0x80 onu type "MTK_EN7562CT"、0xa4 flags：`IS_ENC_IMAGE`/`IS_DIGITAL_SIGNATURE_IAMGE`，据 lead 的 REA 结果），含软件版本、设备类型、硬件/运营商匹配字段、CRC、签名区、加密段等。
   - 可能加密：`IS_ENC_IMAGE` → AES-128-CBC（`EVP_aes_128_cbc`、`encode_Algo:%d--aes128`、`decrypt_file_write`）。
   - 可能签名：`IS_DIGITAL_SIGNATURE_IAMGE` → 提取 `dig_signature.bin`/`signature_buf`，用 `/var/rsa.pub`（或内置 `g_public_key`/`g_table_public_key`）执行 `openssl dgst %s -verify /var/rsa.pub -signature /var/sha246_nohex.sign /var/firmware.bin`；失败 `signature fail`，成功 `signature verify complete`。
   - 校验：`check_image_head_handle`/`check_crc`/`handler_head`、`check_sw`（软件版本，`head_sw_version` vs `cur_sw_version`，低于当前版本会拒绝：`The image's software version is lower than current's !`）、`check_dt`（设备类型）、`check_ot`（运营商/onu type）、`check_hw`（硬件能力/版本）。
   - 写入：按镜像内分段（kernel/rootfs/app/userct 等）调 `open_image`/`write_image`/`close_image` → `fhdrv_kdrv_open_partition(type,len,cmd)` / `fhdrv_kdrv_write_partition`；`type` 映射同 §5.1（1=kernelA/B、2=rootfsA/B、3/4=flagA/B、5=app、10=userct）。
   - 切换：`std_active_softwareimage`/`std_commit_softwareimage`/`set_update_all_active_flag`/`set_part_version`/`fhdrv_kdrv_set_startflag`；`omci_set_commit_flag`/`omci_device_reboot` 是 OMCI 升级路径。
   - **未完全逆出**：升级包头部完整布局/魔数、签名覆盖范围、AES key/IV 来源（`g_table_public_key`/`/var/rsa.pub` 与设备密钥）、`active/commit` 的具体文件/分区落点。**【未知/待续】**

### 7.2 用官方升级机制刷自定义镜像需要满足什么
- 必须产出符合 FiberHome `.img` 升级包格式（`g_head_info` 等）的镜像，并通过 `check_image_head_handle`/`check_crc`。
- 若原厂包是加密/签名的（从字符串看支持且很可能启用），需要：
  - 有效 RSA 签名（私钥在厂商手里；公钥 `/var/rsa.pub` 或内置 `g_public_key`）；
  - 若 `IS_ENC_IMAGE`，需对应 AES-128-CBC 密钥/IV（未找到明文 key；可能由公钥/设备密钥派生或硬编码，待查）。
- 通过 `check_sw`（版本不得低于当前）、`check_dt`（设备类型）、`check_ot`（运营商/ONU 类型）、`check_hw`（硬件能力）等匹配。
- 还要依赖内核 `fhdrv_kdrv_flash_set` 解锁路径（官方库自动调用）。
- **结论：自定义未签名/未加密镜像不能走官方 web/TR-069 升级路径**（会被签名/头部/版本/加密检查拒绝；且没有厂商私钥）。即使伪造未签名包，`signature_flag`/`IS_DIGITAL_SIGNATURE_IAMGE` 与 `/var/rsa.pub` 校验也会失败（除非该版本固件默认不要求签名——当前 `/var/rsa.pub` 是否存在/是否强制未动态验证，但 `check_*` 与验签代码路径存在）。要刷自定义系统，应走 **mtdblock 直写 B 槽（KernelB/RootfsB）或 OpenWrt 自己的刷写流程**，并正确维护 flagA/flagB（切 B 启动）。
- 另：`/rom/fhbin/upgrade` 在 X3 上不存在，`/var/WEBImage`→`/var/Image`→`/rom/fhbin/upgrade` 是旧路径；当前实际路径是 `ajax` 直接调 `libLedState` 的 `upgrade_init/send_to_buffer`。

---

## 8. rootfsA 与 rootfsB 对比

| 项 | rootfsA（当前运行，mtd6/mtd5） | rootfsB（mtd10/mtd9） |
|---|---|---|
| 构建时间（文件 mtime） | 2024-04-30 | 2023-06-30 |
| Kernel HDR2 版本串 | `7.3.267.0_v000`（KernelA total 0x43e624, CRC 0x6b4cf402） | `7.3.267.0_v000`（KernelB total 0x438eac, CRC 0xd9abebc1） |
| rootfs 数据大小 | 数据区 29,359,924 B（0x1bfff34）；squashfs 28,805,770 | 数据区 29,359,924 B；squashfs 26,995,827 |
| 文件数 | 1685 | 1606 |
| `lib/libblapi_system.so` | MD5 `3109267f66...` | 相同 |
| `userfs/bin/mtd` | `c68e30e6a3...` | 相同 |
| `etc/init.d/mount-fs.sh`、`nginx.conf` | 相同 | 相同 |
| `www/cgi-bin/ajax` | `ab91b3cfd8...` | `7c0f87d002...`（不同） |
| `fhrom/lib/libLedState.so` | `e9276be10b...` | `10cf56de98...`（不同） |
| `fhrom/lib/libfhdrv_kdrv_board.so` | `0f99e18237...` | `9d14c2d1d6...`（不同） |
| 顶层差异 | 多 `fhbak` 等 | 缺 `fhbak` |

结论：**B 槽是较旧但完整可用的原厂系统**（版本号相同、内核/rootfs 分区镜像自洽、squashfs 可解包、关键 mtd/bootflag 库与 A 相同；升级框架/网页有版本差异但机制一致）。适合作为切槽验证目标；切换后若 B 的旧版升级/网页有差异，属预期。**【已验证】**

---

## 9. 未解问题清单

1. **mtdchar_open 写令牌**：`0x1e91a4ad`/`0xb4852b7a` 由谁写入 `mtd->erasesize`/`mtd->writesize`？`fhdrv_kdrv_flash_partition(idx,1)` 写 0x56 的分支与 0xc036b638 分支的确切语义、以及 `fhdrv_kdrv_flash_set(0,0)` 解锁后是否真能让 O_RDWR 打开成功——需动态/串口或读内核模块+表（0xc0f02708 为运行时 .bss，静态不可见）确认。
2. **libLedState 升级包头部**：`g_head_info` 完整结构/魔数/长度/CRC 覆盖范围、`signature` 段布局、`dig_signature.bin` 作用、`g_table_public_key`/`g_public_key` 与 `/var/rsa.pub` 的加载顺序；AES key/IV 来源；`IS_ENC_IMAGE` 与 `IS_DIGITAL_SIGNATURE_IAMGE` 在 X3 固件上是否默认启用（决定“官方升级是否强制签名”）。
3. **active/commit 语义**：`std_active_softwareimage`/`std_commit_softwareimage`/`set_update_all_active_flag`/`set_part_version` 写到哪里（flagA/flagB？UBI `reserved`/`config` 分区？`/var/fhdrv_kdrv/active_flag`？）；`fhdrv_kdrv_set_startflag` 的 `s_cur_system`/`s_nex_system` 初值与更新时机；byte4 `cur_system` 对 U-Boot 是否有影响；`/proc/tc3162/gpon_bootflag`、`gpon_commitflag`（eth.ko）与 flagA/B 的关系。
4. **U-Boot 细节**：flag byte2（app）、byte3、byte4 是否被 U-Boot 使用；U-Boot 是否校验 Kernel HDR2 CRC / FIT hash；`fhbootflag set` 的具体写入顺序与 CRC 计算（lead 已确认二进制 0/1 + 重算 CRC，但字节序/是否写 byte2 未在本报告独立复核）。
5. **rootfs 回滚**：`fhdrv_kdrv_rootfs_roll_back` 只调 `fhdrv_kdrv_set_rootfs_bootstate`（写全局），flagA/B 是否在回滚后被 U-Boot 更新、或由用户态/内核其他路径写 flag；`/dev/mtdblock9`→`/dev/mtdblock5` 回滚的实际触发条件。
6. **`/var/WEBImage`→`/var/Image` 与 `/rom/fhbin/upgrade`**：ajax 的本地升级 `UPLOADCGI_UploadFIle` 传入 dest=`/var/Image` 后是否真的落盘（还是仅流式写 flash）；`/rom/fhbin/upgrade` 的调用函数（0x21290/0x21358）由谁触发（web_reboot？preconfig？）；对 X3 是否 dead code。
7. **mtdblock 直写验证**：lead 已实测 mtdblock1 rewrite flagA 后 sha 不变（未写新值）；方案 B 实际写 flagB 并重启的效果、以及写中断电的恢复行为需在允许写入/有串口保障时验证。
8. `libblapi_system_get_current_boot_flag` 读 `reservearea` 偏移 0x200000 的原始设计意图（EcoNet 原厂分区表的 `reservearea` 分区大小/位置）与 X3 上 `config`(mtd11) 的关系（X3 的 `config` 是 43MB UBI，不用于该 flag）。

---

## 附：关键文件与地址速查
- `libblapi_system.so`：`get_current_boot_flag` 0x2aec、`set_boot_flag` 0x2ce4、`set_boot_flag_swap` 0x2be4、`check_crcflag` 0x2e54、`checkimageCrc` 0x29c8、`calculate_crc32` 0x2968、`secure_upgrade` 0x283c（空壳）、`do_blapi_system_set_boot_flag` 0x51d0。
- 字符串：`0x56ed "tclinux"`、`0x56f5 "tclinux_slave"`、`0x57f7 "/tmp/dual_image_boot_flag"`、`0x5573 "reservearea"`、`0x57cf "mtd readflash %s %lu %lu %s"`、`0x5813 "mtd writeflash %s %lu %lu %s"`、`0x6551 "blapi_cmd system set_boot_flag tclinux_slave/tclinux"`。
- `userfs/bin/mtd`：`/proc/mtd` 匹配 + `open("/dev/mtd%d", O_RDWR|O_SYNC)`；`writeflash <file> <n> <offset> <device>`。
- 内核：`mtdchar_open`@0xc036f2bc（EACCES 写保护）、`fhdrv_kdrv_flash_partition`@0xc036b5f8、`fhdrv_kdrv_get_partition`@0xc03819ac、`fhdrv_kdrv_rootfs_roll_back`@0xc008a3b4、`fhdrv_kdrv_get_env_from_boot`@0xc03712fc、`fhdrv_kdrv_bootflag_proc_show`@0xc0371294。
- `libfhdrv_kdrv_board.so`：`set_startflag`@0x5fdc、`get_startflag`@0x691c、`open_partition`@0x7f7c、`write_partition`@0x84ac、`close_partition`@0x873c、`get_image_state`@0x886c；flag 分区 `/dev/mtd1`(0x1c024)、`/dev/mtd2`(0x1c030)。
- `libLedState.so`：`upgrade_init`@0xec18、`send_to_buffer`@0xb700、`await_writer_to_end`@0x11198、`release_soucre`@0xe8a4；`g_head_info` 0x1a18、`IS_ENC_IMAGE` 0x1a70、`IS_DIGITAL_SIGNATURE_IAMGE` 0x1ab9、`EVP_aes_128_cbc` 0x19af、`/var/rsa.pub` 0x13afc、`/var/sha246_nohex.sign` 0x13b84。
- `ajax`：`/var/WEBImage` 0x4b034、`/var/Image` 0x4b250、`upgradeimage` 0x4b240、`UPLOADSUCCESS` 0x4b2f0、`/rom/fhbin/upgrade` 0x4bb2c；`upgrade_init` 调用点 0x1e8d0（mode 3，自动升级）、0x1f8a4（mode 2，上传）。
- flag 值：A=`00×12 84 2a 39 90`；B=`01 01 00×10 de 01 aa 3f`。
- HDR2：A total=0x43e624 crc=0x6b4cf402；B total=0x438eac crc=0xd9abebc1；CRC=CRC32(reflected 0xEDB88320, init 0xffffffff, xorout 0) over `[0x100,total)`，LE 存于 +0x0c。

*报告完。分析过程中使用的临时反汇编/脚本在 `/tmp/upg/`（未写入项目目录）；设备只读探测产生的 `/tmp/upg_*` 临时文件未清理（未改动任何系统文件/flash）。*

---

## 更正注记（2026-12-30 18:30，由 boot_format.md + 独立审核 audit-2 修正）
- **§4.2**：B 槽 FIT totalsize = **0x438dac**（0x438eac 是 HDR2 total = 0x100+0x438dac，笔误）；rootfs A/B 的 `29,359,924 B` 是 **分区/data 区长度**，squashfs 实际长度 = A 28,805,770 / B 26,995,827；BL31 在 **0x21000**（非 0x21010）。
- **tclinux_info**：已完全解出（`boot_format.md` §2/§4.3）：= A 的 [FIT总长, kernel偏移, kernel长度, rootfs数据偏移, rootfs数据长度] + B 的五项；实测与 `/proc/cmdline` 逐项一致；§9 的"未完全解"项已关闭。
- **§6.3 回退描述**：对**主线 OpenWrt 不成立**——`fhdrv_kdrv_rootfs_roll_back` 是 vendor 4.4 内核逻辑，主线没有；内核 panic/挂死时无用户态可写回 flag；`upgrade_format` 的"挂载失败会回滚"仅适用于原厂内核，不能作为主线失败兜底。**无自动回退已由反汇编确认**（见 `boot_format.md` §7）。
- **rootfs 镜像方案**：§6.1 的"方案 B（直接覆盖 0x2900000）"作废（U-Boot 在 RootfsX 基址校验 FDT magic，且读 `rootfs_base+off_strings` 字符串表）；采用方案 A（保留/重建 0x2900000 合法 FIT 头 + squashfs@0x29000cc；mtd9 只读、tmpfs overlay）或方案 C（mtd9@0x2920000 对齐 + mtdsplit；M2）。**本实现=方案 A**。
- **读回校验**：用 `/dev/mtdXro`（char 只读）sha256；不要只依赖 `/dev/mtdblockN` 读回（页缓存）。
- **flag 写顺序**：先写 flagB（不生效）→读回→重启验证仍 A（dry-run）；再写 flagA（提交）→读回→重启。回 A：先写 flagA=A（提交），再 flagB=A。A 槽整分区 sha256 = `28c910a51f2cc015ff8816aba399580a45566b48531cbcc1971b59a441480eb0`；B 槽 flag 整分区 sha256 = `40e51ca74cb2c3795c1ab69e74b3b45d1d4d0acdcc65483bcf4042c1adccdf10`。
- **mtd11 备份时效**：活动 UBI（/fhconf 等）已变，`x3_dump/mtd11.bin`（sha `5c56e953…`）与当前设备 `mtd11ro`（`1ff73511…`）不同；不要依赖它做恢复。
- **mtdblock8=0 扇区**、`mtdblock9` stock 非对齐（57343 扇区）；写 rootfs 只走 mtdblock10（整段 0x1c00000）。
- **staging dry-run**：`tools/x3_flash.py stage1-flag` 只写 flagB（不生效）→ 重启验证仍 A；`flash` 写镜像+flagB+flagA（提交）；`rollback` 回 A。

## 补充（audit-1 M5/M6/M7，2026-12-30）
- **byte 语义**：U-Boot `imgread` **只取 flag[0]（byte0）** 同时决定 kernel 槽与 `root=`（mtdblock5/9）；`flag[1]`（byte1）只写入 boot env 0x80001000 供内核 `/proc/driver/fhdrv_kdrv/bootflag` 显示，不参与选槽。两字节仍应同值（否则内核里 rootfs 标志与 root= 不一致）。
- **两 flag 都坏**：`flag_read_info` 清空输出 → `bootflag=0` → **仍从 A 槽启动**（打印 `Boot from reserved partition`）；因此只改 B 时 flag 写坏通常回 A（前提 A 槽镜像完好）。但**内核 panic/挂死**仍不会自动切槽（见 boot_format §7）。
- **切 B 后验证点**：`/proc/cmdline`（root=/dev/mtdblock9、bootflag=1、tclinux_info 随新镜像变化）；`/proc/driver/fhdrv_kdrv/bootflag` 预期 `kernel 1/rootfs 1/app 0`；`/var/fhdrv_kdrv/active_flag`（若存在）由 mount-fs.sh 写，依槽内脚本行为观察；`/proc/version`（B 原厂为 4.4.115 2023-06-30；OpenWrt 为 6.18.x）；`/proc/mtd` 不变。
- **写 flag 顺序**：先 flagB（不生效）→ 读回 → 重启验证仍 A（dry-run）；再 flagA（提交）。回 A：先 flagA=A（提交），再 flagB=A。
- **mtdblock 可写证据**（2026-12-30 18:4x 实测 `x3_flash.py write-test`）：B 槽尾部块写 0x00 → mtd7ro/mtd10ro sha 变化 → 写回 0xFF → sha 恢复 stock；证明 mtdblock7/10 O_RDWR 写入生效、mtdXro 可读回（见 flash_plan.md §6）。
