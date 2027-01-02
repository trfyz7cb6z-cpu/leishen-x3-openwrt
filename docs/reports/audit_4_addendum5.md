# audit_4 增补 5（M2 镜像终审：LuCI+持久 overlay+flow offload+WiFi noscan+admin 登录）

> 审核员：audit-4（独立，不参与实现）。时间：2026-12-30 21:43–22:05（Asia/Shanghai）；快照 21:59（21:41 后仅 `M2_M3_plan.md`/`x3_bench.py`/`m3_port_notes.md`/`benchmark.md` 变化，与本镜像无关；本报告除外）。
> 范围：`out/`（21:40 打包）、`out/build/`（21:40）、`target/linux/airoha/{dts/en7523-sr3101fa.dts, en7523/base-files}`、`/tmp/x3-ref`（luci/packages/feeds、hostapd、fw4、fstools、kernel 6.18.54 源）、`tools/x3_flash.py`（21:37，postcheck 13 项）、`tools/x3_image_pack.py`（21:37）、`out/说明.txt`、`reports/{README,flash_plan,port_build,M2_M3_plan,flash_exec_log}.md`、`RE_X3.md`、`/tmp/x3_build{7,8}.log`、设备只读状态。
> 约束：**未写设备、未重刷、未改配置**；设备侧仅只读：端口探测、`postcheck --mode auto`（stock A：23 已开→不触发 `enable_telnet`；`X3()` 仅 telnet 登录 `admin`→`su` 执行 `cat`/`sha256sum`）、拉取设备 B 槽旧镜像读它（`mtd7ro`/`mtd10ro` 只读）。未用 REA MCP；未改任何既有文件。
> 设备快照（21:45–21:56 只读实测）：**原厂 A 槽在线**（22 关、23/80/443 开；`root=/dev/mtdblock5`、`bootflag=0`、4.4.115 2024-04；flagA/B=`28c910a5…`；**B 槽 = 旧 WiFi 持久化版** `mtd7ro=568b3ece…`/`mtd10ro=300133fd…`、`tclinux_info` B=`0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4607d6`（**不是 LuCI 草案**）；A=stock；`mtd11=config`/`mtd12=userdata`/`mtd13=factory`/`mtd14=reserved`（stock 视图）；`postcheck --mode auto` → `auto-detect: port 23 open -> stock`、`POSTCHECK stock: A slot (原厂 2024)`、rc=0。

---

## 0. 结论先行

| 项 | 结论 |
|---|---|
| **① DTS/DTB/overlay 方案** | **PASS（静态闭合）**。`rootfs_data` 0x3000000+0x1500000(21MiB,rw) 位于 RootfsB/RootfsB_Data 尾部空白内，不与 squashfs/FIT 冲突（镜像 end 0x2de3dc6，距 0x3000000 有 2.11MiB 余量），不与 `config`(0x4500000) 等冲突；旧 DTB 已有 `config`(mtd11)，新 DTB **仅 +1 节点** `partition@3000000`（`config` 顺延 mtd12，且 OpenWrt 一直未映射 stock 的 userdata/factory/reserved）；6.18 `mtdpart.c` 无 overlap 拒绝、旧镜像已带 rootfsA/B 重叠分区正常启动；`mtdsplit` 只对名为 `rootfs`/`linux,rootfs` 或 `firmware` 的分区动作 → 本 DTS 全部不触发。`fstools 2026.07.25`：`mount_root` 按 `/proc/mtd` 名字找到 `rootfs_data`(mtd11)→首启 `FS_NONE`→`ramoverlay`（tmpfs），`S95done`→`jffs2_switch`→挂 JFFS2(空 flash 可挂：`readinode.c` 无根节点特例)、拷 tmpfs upper、pivot；次启 `FS_JFFS2`→`mount_overlay` 直接持久 overlay。`rootfs_data` 缺失/切换失败均回退 `ramoverlay`（不砖）。内核 `JFFS2_FS=y`/`MTD_BLOCK=y` 已有；`rootfs_data` 0x3000000/0x1500000 均 0x20000 对齐。**真机首启/二次重启待刷后验证**。 |
| **② rootfs diff & admin/root** | **PASS**。vs LuCI 草案(`bbd998f2`)：**+1 文件** `/etc/hotplug.d/net/30-x3-flowtable`(755)；改 `etc/config/wireless`(+`noscan '1'`, 925B, sha `43a02a3c…`)、`etc/uci-defaults/99_x3_setup`(1,605B)、apk 元数据（`base-files.list`/`conffiles_static`/`installed`/`scripts.tar.gz`）；**另发现 luci-base 版本串变化**（`0.261230.47579`→`0.261230.49150`，仅 `version.uc`/`header.ut` 的 revision/`?v=` 不同，无功能差异；build7/8 重编所致）。`etc/config/rpcd` **未改**（SAME；不在 base-files）；`authorized_keys`/`02_network`/`shadow`/`passwd`/`config/{dhcp,dropbear,firewall,uhttpd,luci}`/wireless radio1 等全部未变。squashfs 5,126,738 B=xz/256K/bytes_used=len/inodes 1171(+1)/frags 35；manifest 141 包不变。**admin 方案正确**：`$1$x3admin$0eZtEkenXfACKQVtXWgfq1` == `openssl passwd -1 -salt x3admin change-me-wifi`（且 host `crypt('change-me-wifi',hash)` 相符；`$1$` 标准 MD5-crypt，musl libc 含 `$1$` 向量；rpcd `-DHAVE_SHADOW`、`$p$root`→`getspnam`→`crypt()`）；追加段 `config login`(匿名)+`option username 'admin'`+`password`+`read '*'`+`write '*'`+`! grep -q "username 'admin'"` 幂等；`rpcd` `fnmatch("*",group)` → admin 得全部 ACL 组；`admin` 不在 `/etc/passwd` 不影响 login/ACL/页面/登出（改密见 P2-2）。`99_x3_setup` 由 `S10boot` `uci_apply_defaults` 执行后 `rm -f`（whiteout 随 tmpfs→JFFS2 迁移）→ **仅首启执行一次**：admin 段只追加一次、root hash 只首启写入、之后 Web 改 root 口令**持久**（与 `flash_plan:104` 一致）。 |
| **③ 镜像/打包** | **PASS（独立校验器 78/78）**。`KernelB.pad 45b80f88…`/`KernelB.bin 546c2832…`（3,797,756=0x39f2fc）；`RootfsB.pad 4eb1af15…`/`RootfsB.bin e227dd4e…`(0x4e3dc6)；rootfs 5,126,738 `30b0a1c9…`；dtb 7,648 `53e5131e…`（仅 +rootfs_data 节点）；Image 未变 `a7814940…`；flag 未变。**⚠ 关键更正**：dtb +72B 使 FIT/kernel 偏移整体 +0x48 → **HDR2 total `0x39f2fc`、CRC `0xecc1eb5f`、FIT total `0x39f1fc`、kernel@1 data@`0x1f4c`（非 0x1f04）**，故 **B tclinux_info 实为 `[0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52]`**（`x3_verify_out.py` 也打印此值），**不是 lead 消息/文档写的 `[0x39f1b4,0x1f04,…,0x4e3a52]`** → 见 P1-1（镜像正确，文档/验收值错）。U-Boot 读窗口模拟（fdt_end 0x1ed4、sl 0x26d4、kernel_end 0x39ee87、trailer [0x39ee87,0x39f687)）PASS；`sysupgrade` 9,175,327 内嵌新 squashfs+新 dtb；`out` 6/6、`build` 7/7、`bin` 7/7、`x3_verify_out.py` PASS。 |
| **④ postcheck 13 项** | **基本 PASS；M2 持久 overlay 未被 postcheck 断言**（P2-3）。13 项=8 基础+HTTP 页(`/`200+`/cgi-bin/luci/`403+`X-LuCI-Login-Required: yes`)+本机 GET `/`+ubus root+ubus admin+HTTP 表单登录（cookie jar，POST→302→GET 200，body luci/admin，len>1000）。`auto` 已在 stock A 实测 `port 23 open -> stock` ✓；新镜像 22 开→openwrt ✓；`wait_any([80],30)` ✓；P1-A/B/C 已修。遗留：`etc writable (tmpfs overlay)` 标签过时（M2 为 JFFS2）；无 `rootfs_data`/`jffs2`/`overlayfs:/overlay` 断言；451-452 行有不可达的重复 `except`；`postcheck` 硬编码 root 口令（Web 改 root 口令持久后 #10 会假 FAIL）；建议加 `tclinux_info` 断言。 |
| **⑤ flow offload / noscan / hotplug** | **noscan PASS（静态：`noscan=1` 传入 hostapd，跳过 OBSS 扫描/20-40 共存/40MHz-intolerant → 期望 2.4G 保持 HE40；仍受 `allowed_ht40_channel_pair` 约束，ch9+13 在 CN 合法；真机 `iw dev phy0-ap0 info` 验证）**；**hotplug 语法/权限/触发链 PASS**（`/sbin/hotplug-call net` 由 procd 按 `/etc/hotplug.json` `%SUBSYSTEM%` 执行；内核 net uevent `ACTION=add`+`INTERFACE=phy*-ap*`；脚本 755、`sh -n` 通过、后台 sleep 15 后 `firewall reload`；两 AP 各触发一次→约 2 次相邻 reload，无害）。**flow offload：配置/内核/包齐备（`kmod-nft-offload`、`kmod-nf-flow`、`NF_FLOW_TABLE=m`、`NFT_FLOW_OFFLOAD=m`；fw4 认 `flow_offloading`/`flow_offloading_hw`；`20-firewall` ifup/ifupdate 触发 `fw4 reload`）**，但**M2-2 的"PPE/硬件 flow offload 生效"不成立（P2-1）**：flowtable 设备 = `br-lan` lower（`lan1..lan4` DSA slave + `phy*-ap*`），无 `ndo_setup_tc`、无 indr 驱动 → `nf_flow_table_offload_setup` 返回 `-EOPNOTSUPP`，而 `nft_register_flowtable_ops` **忽略 `-EOPNOTSUPP`** → `nft -c` 探测通过 → fw4 保留 `flow_offloading_hw=true` 并输出 `flowtable ft { flags offload; }`；但无硬件回调注册（`airoha_eth` 的 `TC_SETUP_FT` 仅对其自身 GDM netdev，且 flowtable 设备里没有 `eth0`；无 `flow_indr_dev_register`）→ **硬件/PPE offload 不生效**；软件 flowtable 条目（rhashtable）在路由 forward 时仍可工作。**当前仅 LAN/AP 桥接 → 无 L3 forward/NAT → 无 flow 记录**（flowtable/flow add 规则存在但空闲）→ 仅"配置已就绪"，对 M2 实际 AP 场景**无性能效果**；`M2_M3_plan:14`、`flash_plan:3`/`§7.6④` 的"hw flowtable/PPE/证 hw offload"口径需改为实际（软件就绪、桥接无流、hw 未启用；hw/PPE 留 M3 或需把 `eth0`/GDM 纳入 flowtable + 路由模式）。 |
| **⑥ 文档** | **P1-1（值错，刷前须改）**：`tclinux_info`/HDR2/FIT 值在 README:26/31、RE_X3:140、flash_plan:100、`out/说明.txt`:13 全为旧值 `0x39f2b4/0x0213d7d9/0x39f1b4/0x1f04` → 实际见 ③。**P2-2**：Web 登录页默认用户名预填 `root`（`duser:'root'`）→ `change-me-wifi` 必须配合用户名 `admin`；"Router Password" 永远 `setPassword('root')`（只改 root，不改 admin；root 改密现在持久，admin 恒 change-me-wifi）→ 说明/§7.6 应显式写"用户名 admin、口令 change-me-wifi；root/f1ber 亦可；改密页只改 root"。**P2-4**：`M2_M3_plan:7` 说 B 槽=LuCI 草案（实际 B=旧 WiFi 版 `568b3ece/300133fd`）；`flash_plan:3` 说"当前 X3=OpenWrt 在 B"（实际 stock A，与 §7.6/README:4 矛盾）；`port_build:26/27/37/57` 仍 12 分区/mtd11=config/tmpfs/方案 C 旧文；`说明` 的"已上机 20:43 8/8"未更新为 M2 待刷；`flash_exec_log` 无 M2；§7.6 缺"重刷清空 overlay"提示（RootfsB.pad 0xFF 覆盖 0x3000000..0x4500000）。 |
| **⑦ 判定** | **M2 镜像 PASS、可刷（产物/overlay 方案/rootfs/admin/noscan/热插拔/校验全部通过；无镜像或刷写阻塞）**。刷前建议：**修 P1-1 文档数值**（否则刷后按文档核对 `tclinux_info` 会误判）；建议同时修 P2-2（登录提示/改密说明）、P2-3（postcheck 加 overlay 断言/清理死 except/口令常量）、P2-4（文档状态）；P2-1 为口径/验收修正（非阻塞）。 |

---

## 1. ① DTS/DTB/overlay 方案（逐项）

### 1.1 DTS/DTB
- 新 DTS `target/linux/airoha/dts/en7523-sr3101fa.dts`：`partition@3000000 { label="rootfs_data"; reg=<0x3000000 0x1500000>; }`（无 `read-only`）；`partition@4500000 { label="config"; reg=<0x4500000 0x2b00000>; read-only; }` 为**旧 DTS 已有**。
- 从旧 `KernelB.pad` 的 FIT `fdt@1` 取旧 dtb（7,576B，sha `8bf2d220…`）与取新 dtb（7,648B，sha `53e5131e1d95e786b4a2333ed98b23e70eafa0cd73ff4820cba1192f29bd05d8`）对比：
  - 新 dtb 节点较旧 dtb **仅多 `/spi@1fa10000/nand@0/partitions/partition@3000000`**（label=`rootfs_data`、reg=`0x3000000 0x1500000`、无 read-only）；其余节点/属性（`config`、RootfsB、RootfsB_Data、KernelB、flagA/B…）逐值相同；`partition@3000000` 的 `reg` 由 DTS 源与 dtb 双向核对一致。
  - 旧 OpenWrt 分区视图（旧 DTB）：mtd0..mtd10 + **mtd11=config**（12 个）；新视图：mtd0..mtd10 不变，**mtd11=rootfs_data、mtd12=config**（13 个）。
  - 实测 stock A `/proc/mtd`：mtd0..mtd10 同上，**mtd11=config(0x2b00000)、mtd12=userdata(0x81d000)、mtd13=factory(0x307000)、mtd14=reserved(0x1c18000)**；OpenWrt（旧/新）均不映射 `userdata/factory/reserved`，`config` 在 OpenWrt 视图由 mtd11→mtd12 顺延 —— **stock 自身视图未被我们改动**（stock A 内核/DTB 独立）；`config`/`userdata/factory/reserved` 无 OpenWrt 消费者。
  - 脚本/文档依赖的编号：`mtd1/2=flagA/B`、`mtd7=KernelB`、`mtd10=RootfsB`、`mtd9=RootfsB_Data` 全部**不变** ✓；`postcheck` 的 `mtd9 RootfsB_Data`、`mtd1ro/2ro`、`x3_flash.py` 的 `mtdblock1/2/7/10` 不受影响；`mtd11` 由 config→rootfs_data、`mtd12=config`（`flash_plan §7.6`、`README:47` 已记；`port_build` 仍写旧值，见 P2-4）。
- 地址/余量：
  - RootfsB 分区 0x2900000..0x4500000（0x1c00000）；本次镜像 squashfs `0x2900000+0xcc+0x4e3a52 = 0x2de3b1e`；RootfsB.bin 总 `0x2de3dc6`；**距 rootfs_data 起点 0x3000000 余 0x21c23a（2,212,410 B ≈ 2.11 MiB；squashfs 数据余 0x21c4e2）**；rootfs_data 0x3000000..0x4500000（21 MiB=168×128KiB erasesize，起止均 0x20000 对齐）；其后 config 0x4500000..0x7000000；无重叠 config/userdata/factory/reserved。
  - rootfs_data **落在** RootfsB（0x2900000..0x4500000）与 RootfsB_Data（0x29000cc..0x4500000）范围内（设计如此）：除首轮 `RootfsB.pad` 写入外，JFFS2 只会写 0x3000000..0x4500000，处于镜像 end(0x2de3dc6) 之后 → 不会碰到 squashfs/FIT；`read-only` 仅约束 `/dev/mtd10`/`/dev/mtd9` 的写，不阻止 `/dev/mtd11` 写入同一 NAND 区域（无硬件写保护）。
  - 内核 `mtdpart.c`（6.18.54）：`allocate_partition`/`add_mtd_partitions` **无 overlap 拒绝**逻辑；旧镜像已带重叠 rootfsA/B ↔ Header/Data 正常启动（实机 /proc/mtd 旧 12 分区）→ 新增 rootfs_data 重叠同样被接受（**真机 `/proc/mtd` 待验**）。
- `mtdsplit`：`CONFIG_MTD_SPLIT=y`、`CONFIG_MTD_SPLIT_SQUASHFS_ROOT=y`、`CONFIG_MTD_SPLIT_FIT_FW=y`、`CONFIG_MTD_SPLIT_FIRMWARE=y`（name "firmware"）；但 `mtd_partition_split()`：ROOTFS 类解析器仅在 `of_property(linux,rootfs)` 或 `part->name=="rootfs"` 时运行，FIRMWARE 类仅在 `name=="firmware"` 且无 `compatible` 时运行；`mtdsplit_fit` of_match=`denx,fit`。本 DTS 无 `rootfs`/`firmware`/`denx,fit` → **mtdsplit 不产生任何子分区**，不会与显式 `rootfs_data` 冲突；`rootfs_found` 保持 0。`CONFIG_MTD_ROOTFS_ROOT_DEV=y` 与 `root=/dev/mtdblock9` 无冲突（旧镜像已工作）。

### 1.2 fstools / JFFS2 / 首启与回退（源码级）
- 版本：`fstools-2026.07.25~2aa16407`；`/sbin/mount_root` 为 ELF 包装（`start/ram/stop/done`）；`/lib/preinit/80_mount_root` 调 `mount_root start`；`/etc/init.d/done`（S95）调 `mount_root done`。
- 找分区：`mount_root start`→`volume_find("rootfs_data")`→`mtd_find_index("rootfs_data")`（`/proc/mtd` 行内 `strstr(name)` 且后一字符为 `"`；`rootfs_data` 唯一匹配）→ mtd11 → `/dev/mtdblock11`（块）/`/dev/mtd11`（char）；`mtd_volume_load`：`MEMGETINFO`→size=0x1500000、erasesize=0x20000、type=NAND；`MEMUNLOCK`。
- 识别：`mtd_volume_identify`：读前 4B；若 `0xFFFFFFFF` 再 `MEMREADOOB`；`0x1985`（数据或 OOB cleanmarker）→ `FS_JFFS2`；`0xdeadc0de`→`FS_DEADCODE`；`0x4f575254`→snapshot；其余→`FS_NONE`。
  - **首启**（rootfs_data 被 `RootfsB.pad` 写成全 0xFF）：`FS_NONE` → `start` 输出 `no usable overlay filesystem found, using tmpfs overlay` → `ramoverlay()`（tmpfs `/tmp/root` + `fopivot("/tmp/root","/rom")`）→ 系统先以 tmpfs overlay 启动（与 M1 相同；S10boot 的 uci-defaults 在此 overlay 上执行）。
  - `S95done` → `mount_root done` → `FS_NONE` → `jffs2_switch(v)`：`find_overlay_mount("overlayfs:/tmp/root")==0`（ramoverlay 在 → 继续；否则返回 -1）；`switch2jffs`：`mount(/dev/mtdblock11, /rom/overlay, "jffs2")`（**JFFS2 可直接挂全 0xFF 空 MTD**：`fs/jffs2/readinode.c` “no root inode on medium” 特例 + `scan.c` “Block … is empty (erased)”；无 mkfs 步骤、首启不擦全片，仅按需写/GC）→ 拷 `/tmp/root/*`→`/rom/overlay`（含 upper/whiteouts）→ `pivot("/rom","/mnt")`、`mount_move`、`fopivot("/overlay","/rom")`、`cp -a /tmp/root/upper/* /`、`fs_state_set("/overlay", READY)`。
  - **次启**：`volume_identify`→`FS_JFFS2`（JFFS2 cleanmarker/节点）→ `mount_overlay`：`mount jffs2 /dev/mtdblock11 → /tmp/overlay`；`fs_state` READY → `mount_move("/tmp","","/overlay")` + `fopivot("/overlay","/rom")` → 持久 overlay；不重格式化。
  - **失败回退**：`jffs2_switch`/`mount_overlay` 失败 → 返回错误/`ramoverlay()`（原 `overlayfs:/tmp/root` 继续用；`done` 仅返回 -1、不阻断启动）；若 `rootfs_data` 分区不存在（旧镜像/旧 DTB）→ `data=NULL`→ `volume_*` 对 NULL 安全返回 -1/FS_NONE → `ramoverlay`（=旧行为）。**不会变砖**；但 `done` 后若仍 ramoverlay，重启丢配置（`dmesg` 会留 `failed - mount -t jffs2…`/`switch2jfs` 日志）。
  - 权限/持久：`/etc` 在 overlay → 首启 99_x3_setup 的改动、`/etc/config/rpcd` 追加、`/etc/uci-defaults/*` 的 `rm -f` whiteout 都随 `switch2jffs` 进 JFFS2 → 持久。
- 内核配置核对：`CONFIG_JFFS2_FS=y`（内建）、`JFFS2_FS_WRITEBUFFER=y`、`JFFS2_SUMMARY=y`；`CONFIG_MTD_BLOCK=y`、`CONFIG_MTD_UBI=y`（未用）、`CONFIG_MTD_PARTITIONED_MASTER` 否；`devtmpfs` 自动建 `/dev/mtdblock11`。与 `CONFIG_MTD_SPLIT_SQUASHFS_ROOT` 无冲突（§1.1）。
- **重刷影响（须写入文档）**：`flash` 写 `RootfsB.pad`（0x2900000..0x4500000，尾部 0xFF）会**覆盖 rootfs_data 区域** → overlay 清空，首启重新走 `ramoverlay→jffs2_switch`；`rollback` 只写 flag，不动 B 区 → overlay 保留。当前 `flash_plan`/`README`/说明未提"重刷清空 overlay"（P2-4）。

---

## 2. ② rootfs diff（vs LuCI 草案 `bbd998f2`）与 admin/root

### 2.1 diff（`diff -rq rootfs4 rootfs5` 全量，仅 8 项）
| 文件 | 变化 |
|---|---|
| `etc/hotplug.d/net/30-x3-flowtable` | **新增**（333B，`-rwxr-xr-x`，owner root；base-files.list 已收） |
| `etc/config/wireless` | 906→925B；仅 radio0 加 `option noscan '1'`；sha `5740da7b…`→**`43a02a3c71b63bc1aadc66db12d6ccad6d079895153e76503cbb45ad54ce9f60`**（==`out/build/wireless.x3.conf`） |
| `etc/uci-defaults/99_x3_setup` | 1,605B；`firewall.@defaults[0].flow_offloading='1'`/`flow_offloading_hw='1'`；admin 追加段；root hash 行/`chmod 600` 保留（`$1$x3salt$…` 未变） |
| `lib/apk/packages/base-files.list` | +`/etc/hotplug.d/net/30-x3-flowtable` |
| `lib/apk/packages/base-files.conffiles_static` | wireless sha → `43a02a3c…` |
| `lib/apk/db/installed`、`lib/apk/db/scripts.tar.gz` | base-files 包文件/摘要更新 |
| `usr/share/ucode/luci/version.uc`、`…/template/header.ut` | **luci-base 版本串** `0.261230.47579`→`0.261230.49150`（仅 revision / `luci.js?v=`；build7/8 重编 luci-base；无功能差异；manifest 因此行变化 `223cb2c4…`→`1945a19b…`；`openwrt.config` 未变） |
- 其余全部未变：`etc/config/rpcd`（**SAME**；rpcd 包文件，不在 base-files）、`etc/config/{uhttpd,luci,luci_plugins,firewall,dhcp,dropbear,network,system}`、`authorized_keys`、`02_network`、`shadow`、`passwd`、`preinit`、`wpad`、`www/*`、`/usr/share/rpcd/acl.d/*`、luci 其它文件、内核模块/固件。
- `unsquashfs -s`：xz、256K、5,126,738B、bytes_used=len、inodes **1171**、frags 35；解包 126 目录/210 符号链；rc=2 仅 `/dev/console`。文件清单 1043→1044（+hotplug）。manifest 141 包（无新增/移除）；squashfs 文件均归属明确。

### 2.2 admin 追加 / root 保留
- `99_x3_setup` 追加（`cat >> /etc/config/rpcd`，前导空行；`! grep -q "username 'admin'"` 幂等）：
  ```
  config login
      option username 'admin'
      option password '$1$x3admin$0eZtEkenXfACKQVtXWgfq1'
      list read '*'
      list write '*'
  ```
  `$1$x3admin$0eZtEkenXfACKQVtXWgfq1` 实算 = `openssl passwd -1 -salt x3admin change-me-wifi`（host `crypt()` 亦匹配；`$1$` 为标准 MD5-crypt，musl libc 内置 `$1$` 向量/实现；rpcd `-DHAVE_SHADOW`、`rpc_login_test_password` 对 `$p$root`→`getspnam("root")`→shadow `$1$x3salt$…`→`crypt("f1ber@dm!n334450")` ✓；对 admin hash 非 `$p$` → 直接 `crypt("change-me-wifi", hash)` ✓）。`root` 段（`$p$root`）保留 → `root`/`f1ber` 仍可登录、`su`/SSH/应急不变。
- 登录/ACL：`rpc_login_test_login` 遍历 `login` 段按 username 匹配；`rpc_login_setup_acls` 用 `fnmatch("*", group)` → admin 获全部 ACL 组（含所有 ubus/file/cgi-io/luci 权限）；`rpc_session_set(ses,"admin")`→`session.data.username='admin'`；LuCI `authuser=admin`；无 `/etc/passwd` 条目**不影响** login/session/菜单/页面/登出（`rpcd session destroy` 无 ACL 限制、仅拒绝默认 session；logout 调 `session.destroy` 自己的 SID ✓）。
- 首启执行一次：`/etc/init.d/boot::uci_apply_defaults` source `/etc/uci-defaults/*`（`99_x3_setup` 以 `exit 0` 退出 subshell → 计入 applied）→ `uci commit` → `rm -f`（whiteout）；`switch2jffs` 把 tmpfs upper（含 whiteout/改动；`handle_whiteout` 处理 `(overlay-whiteout)` 符号链）迁入 JFFS2 → 次启 `/etc/uci-defaults` 已空（99 不再执行）→ **admin 段只一份、root hash 只首启写、用户后来改 root 口令/其它 uci 持久**；`grep` guard 防重跑（overlay 重置/恢复时仍安全）。`00_uhttpd_ubus` 的未 commit delta 由 `uci commit` 落盘 `/etc/config/uhttpd`（overlay），次启无需 delta。
- **改密（重要限制，见 P2-2）**：LuCI `系统→管理→Router Password`（`system/password.js`）调用 `rpc.declare(object:'luci', method:'setPassword', params:['username','password'])` → `callSetPassword('root', pw)` → `/usr/share/rpcd/ucode/luci::setPassword` 执行 `(echo pw;sleep 1;echo pw) | /bin/busybox passwd root` → **只改 `/etc/shadow` 的 root**（不改 admin；admin 恒 change-me-wifi）；因 99 只首启运行，root 新口令**持久**（重启不回 f1ber）；但改的是 root 而不是 admin：以 admin 登录后改密，admin 口令仍 change-me-wifi（新口令只对用户名 root 生效）。`flash_plan §8` 已有一句"LuCI 改 root 口令只影响 root（admin 仍 change-me-wifi）"；`说明`/§7.6 未写。
- **登录页预填**：`dispatcher.uc` 未登录分支 `scope.duser='root'`，`sysauth.ut` `<input name="luci_username" value="{{ duser }}">` → 登录页用户名预填 **root**；`admin/change-me-wifi` 需把用户名改为 `admin`。文档"`admin` / `change-me-wifi`"应写成"**用户名 admin**、口令 change-me-wifi（或 root/f1ber）"，否则用户直接输 change-me-wifi（配预填 root）会失败（P2-2）。

---

## 3. ③ 镜像/打包（独立校验器 `final_check5.py`：**78 PASS / 0 FAIL**）

| 文件 | 大小 | sha256 |
|---|---|---|
| `out/build/root.squashfs` | 5,126,738 (`0x4e3a52`) | `30b0a1c91a608ce08903f68fd9b9590364e27ee9a759f8a15fa6477ac8314dda` |
| `out/build/en7523-sr3101fa.dtb` | 7,648 | `53e5131e1d95e786b4a2333ed98b23e70eafa0cd73ff4820cba1192f29bd05d8` |
| `out/build/Image` | 12,634,080 | `a7814940…c2c212`（未变） |
| `out/KernelB.bin` | 3,797,756 (`0x39f2fc`) | `546c2832a7a47163fa4db916fad996341d0346fc059b3a020e499801c993e613` |
| `out/KernelB.pad` | 5,242,880 | **`45b80f8803519701e4423d6674461749cf29e95ce5db5a4609aeca98c4f6c1a0`** |
| `out/RootfsB.bin` | 5,127,622 (`0x4e3dc6`) | `e227dd4e367cfa11bef40a6b67603062d5fbd4c5179054f3f4ea13735e60ae57` |
| `out/RootfsB.pad` | 29,360,128 | **`4eb1af1553e9e61b437698b7c17b3a447086406044c233dc21cff870b52aa02c`** |
| `out/flag-A.bin`/`flag-B.bin` | 512/512 | `250e4347…`/`c5f38437…`（未变；整分区 sha `28c910a5…`/`40e51ca7…`） |
| `out/SHA256SUMS.txt` | 466 | `feeee81f…`（6 项） |
| `out/build/SHA256SUMS.txt` | 605 | `cde51e4f…`（7 项，含 wireless.x3.conf `43a02a3c…`） |
| `out/build/{manifest,config,openwrt-sha256sums}` | 4,534/192,556/698 | `1945a19b…`(141 行)/`d6c7c832…`(未变)/`956e0a7b…` |

- **HDR2**：total **`0x39f2fc`**（=0x100+0x39f1fc）；CRC **`0xecc1eb5f`** == `~crc32(FIT)`；`0x50` klen `0x39cf3b`（未变）；**`0x54` rlen `0x4e3a52`**；version/`0x5c..0x7f` 保留；与 stock 仅差 `0x08..0x0f,0x50..0x57`。
- **FIT**：total **`0x39f1fc`**；`off_struct=0x38`、`off_rsv=0x28`、v17/last16；`off_strings=0x39efdc`、`size_struct=0x39efa4`、strings 0x6c==stock；`fdt@1 (0xf4,7648)`==新 dtb；**`kernel@1 (0x1f4c,0x39cf3b)`**（旧 0x1f04，因 dtb +0x48 整体后移）；`load=entry=0x80088000`；`hash@1`==sha1(lzma)；lzma 头 `5d 00008000`+u64 12,634,080 → 解压==Image；`conf@1`/tail 0x1b4。
- **U-Boot 读窗口模拟**：`fdt_end=0x1ed4`、`sl=0x800+0x1ed4=0x26d4`、`kernel_end=0x1f4c+0x39cf3b=0x39ee87`、trailer 读窗 `[0x39ee87,0x39f687)`；仅用 U-Boot 读入区（0x800 头、strings、`[0x800,0x26d4)`、`[0x26d4,0x39ee87)`、`[0x39ee87,0x39f687)`）遍历 struct → 取到 `fdt@1=(0xf4,7648)`、`kernel@1=(0x1f4c,0x39cf3b)` ✓；strings `0x39efdc..0x39f048` 在窗内。
- **RootfsB**：total `0x4e3dc6`；`off_strings=0x4e3bc4`、`size_struct=0x4e3b8c`、strings 0x4e；END `0x4e3bc4`；tail 0x1b4；`filesystem@1 (0xcc,0x4e3a52)`==root.squashfs；`hash@1`==sha1；0x00..0xcc 仅 total/off_strings/size_struct/data_len 变；布局 `0xcc+0x4e3a52=0x4e3b1e→align 0x4e3b20+0xa4→0x4e3bc4+0x4e+0x1b4=0x4e3dc6` ✓；U-Boot 读窗模拟（首 0x800+strings）→ `(0xcc,0x4e3a52)` ✓。
- **tclinux_info**：**B 五元组实算 = `[0x39f1fc, 0x1f4c, 0x39cf3b, 0x4e3a52]`**（`0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52`）；A 仍 `[0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a]`。`x3_verify_out.py` 输出 `B tclinux_info five: ['0x39f1fc','0x1f4c','0x39cf3b','0xcc','0x4e3a52']`。**与 lead 消息/文档的 `[0x39f1b4,0x1f04,…]` 不同** → 见 P1-1。
- **容量**：`0xcc+len(sq)=0x4e3b1e ≤ 0x700000`（余 `0x21c4e2`=2,213,090 B）；total `0x4e3dc6 ≤ 0x700000`（余 `0x21c23a`=2,212,410 B）；kernel `0x39f2fc ≤ 0x500000`；squashfs ≤ 0x1bffc8c ✓。
- **`x3_image_pack.py` 断言**（已核）：`0xcc+len(sq) > 0x700000` 拒绝（消息写"squashfs max 0x6fff34；M2 JFFS2 overlay needs 0x3000000..0x4500000"）；另 `len(sq) > 0x1bffc8c` 拒绝；`len(kern)>0x500000`/`len(rootfs)>0x1c00000` 拒绝；round-trip 自检（HDR2/CRC/FIT/hash/lzma/rootfs）保留。**边界小项（P3-1）**：RootfsB 总长 = `align4(0xcc+len)+0x2a6`（trailer 0xa4+strings 0x4e+tail 0x1b4），故 `0xcc+len` 允许到 0x700000 时 total 可达 0x7002a6（越入 rootfs_data ≤0x2a6 B）；精确上限 `align4(0xcc+len) ≤ 0x6ffd5a`（len ≤ 0x6ffc8c）；当前余量 2.1MiB 远未触及，建议收紧断言。
- **复制/一致性**：KDIR root.squashfs/Image/dtb == out/build；`bin/` 7 项 `sha256sum` 与 `out/build/openwrt-sha256sums.txt` 一致、后者==`bin/sha256sums`；manifest==bin manifest；`sysupgrade.bin` 9,175,327B = 新 `kernel.bin`(Image+新 dtb, FIT) + 0x00 到 0x3a0000 + 新 squashfs(0x4e3a52) + pad + metadata（内嵌校验通过）；`initramfs` 8,543,260B；`x3_verify_out.py` **PASS**；`out/SHA256SUMS` 6/6、`out/build/SHA256SUMS` 7/7、`bin/sha256sums` 7/7 全部实算通过。

---

## 4. ④ postcheck 13 项（`x3_flash.py` 21:37，31,443B）

- 静态计数：`c('` 共 **13** 个（8 基础 + 5 Web）：SSH reachable / cmdline / kernel 6.18 / mtd9 RootfsB_Data / br-lan / etc writable / mtd1ro+2ro B-flag / mac；**HTTP 80 LuCI page**（`_http('http://192.168.1.13/')` 200+luci；`_http('/cgi-bin/luci/')` 403+`x-luci-login-required: yes`+body luci/`luci_username`）；**ubus root**（`session login root/f1ber` 含 `ubus_rpc_session`）；**本机 GET /**（`wget -O /tmp/_luci_pc.html http://127.0.0.1/`→grep `-oi luci`，已改 `/` index，P1-C 修复 ✓）；**ubus admin**（`admin/change-me-wifi`）；**HTTP 表单登录**（`CookieJar`+opener，POST `/cgi-bin/luci/` `luci_username=admin&luci_password=change-me-wifi`，跟随 302→`st==200 & len>1000 & ('luci' in body or 'admin' in body)`）。
- `auto`：`wait_any([22,23,80])` → `p==22→openwrt` 否则 `stock`（P1-A 修复 ✓）；`wait_any([80],30)` 在 HTTP 前（P2-A 修复 ✓）；`_http` 捕获 `HTTPError` 取 code/headers/body（P1-B 修复 ✓）。
- 实测（stock A，只读）：`auto-detect: port 23 open -> stock` → `port 23/80: OPEN` → `POSTCHECK stock: A slot (原厂 2024)` / `version: stock A 2024-04 kernel`；rc=0。**未在 stock A 上跑 `--mode openwrt`（会等 22 超时）**；stock 分支只执行 `cat`/`sha256sum`（23 已开→未调 `enable_telnet`，无设备状态变更）。
- 新镜像预期：13/13（ubus root/admin 静态闭合；HTTP 表单登录：cookie path=`/cgi-bin/luci/`、POST 302→`/cgi-bin/luci/`（或 admin 路径）带 cookie → overview 200；渲染 HTML 含 "LuCI"（theme header noscript/`<title>`/footer）→ `'luci' in body.lower()` 成立；`len>1000` 预期成立（header+menu+overview+footer），**真机确认**）。
- **问题（P2-3/P3）**：
  1. **未验证 M2-1**：无 `rootfs_data`/`jffs2`/`overlayfs:/overlay` 断言；`c('etc writable (tmpfs overlay)', ...)` 标签过时（M2 为 JFFS2 overlay）。建议 `cmd` 增 `cat /proc/mounts | grep -E 'overlay|jffs2|/rom'` 或 `mount`；加检查：`/proc/mtd` 含 `rootfs_data`、`/proc/mounts` 含 `jffs2` 且 `overlayfs:/overlay`、无 `/tmp/root` upper（或 `df -h /overlay`）；否则 `jffs2_switch` 失败（留在 tmpfs）时 postcheck 仍全绿。
  2. 451-452 行**不可达的重复 `except Exception`**（引用旧标签 `'uhttpd local GET /cgi-bin/luci/'`）；删。
  3. 硬编码 `root/f1ber`：M2 中 Web 改 root 口令**持久** → 之后 `postcheck` #root 登录会 FAIL；建议口令常量/环境变量（`X3_ROOT_PW`，缺失时尝试默认/跳过并提示）；admin 固定 change-me-wifi 无此问题。
  4. `etc/_wtest` 在 `/etc` 创建再删除 → 每次 postcheck 会写 JFFS2（无害，但会实际改动持久 overlay）。
  5. 可选：加 `tclinux_info` B 五元组断言（`0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52`）与 `mtd11 rootfs_data`；`/usr/bin/wget` 本机 GET `/` ✓。
  6. 每次 postcheck 用 `ubus session login` 建 session（root/admin 各 1，3600s 过期；无害）。

---

## 5. ⑤ flow offload / noscan / hotplug

### 5.1 flow offload（配置生效；性能路径/硬件结论见下）
- 包/内核：`kmod-nft-offload`、`kmod-nf-flow`、`kmod-nft-core/fib/nat` 在 manifest；内核 `CONFIG_NF_FLOW_TABLE=m`、`NF_FLOW_TABLE_INET=m`、`CONFIG_NFT_FLOW_OFFLOAD=m`；`nftables-json`、`firewall4 2025.03.17`。
- fw4：`parse_defaults` 认 `flow_offloading`/`flow_offloading_hw`（默认 0）；`resolve_offload_devices()`：若 `flow_loading` → `resolve_hw_offload_devices`（若 `flow_offloading_hw`）→ 遍历 `zone.related_physdevs`→`resolve_lower_devices`（`br-lan` 为 bridge → 递归 `/sys/class/net/br-lan/lower_*` → `lan1..lan4` + 已加入的 `phy0-ap0/phy1-ap0`）；先 `nft -c` 试 `add flowtable … { hook ingress priority 0; devices={…}; flags offload; }`；通过则保留 hw、否则 warn & `flow_offloading_hw=false`。`ruleset.uc`：`length(flowtable_devices)>0` 时生成 `flowtable ft { hook ingress priority 0; devices={…}; counter; [flags offload if hw] }` 与 `chain forward` 首条 `meta l4proto { tcp, udp } flow offload @ft;`。
- 预期实际（源码推导）：设备（DSA slaves `lan1..lan4`/`phy*-ap*`）无 `ndo_setup_tc`、无 indr 回调 → `nf_flow_table_offload_setup` 走 `nf_flow_table_indr_offload_cmd`→`flow_indr_dev_setup_offload`（无 indr → `-EOPNOTSUPP`）；`nft_register_flowtable_ops` 对 `-EOPNOTSUPP` **忽略并继续注册 hook** → `nft -c` **返回 0** → fw4 **保留 `flow_offloading_hw=true`**、flowtable 带 `flags offload`；但无 flow block 回调注册（`flowtable->flow_block.cb_list` 空）→ 硬件 offload 不生效；`flow_offload_add` 仍把 flow 插入 rhashtable（软件条目）、ingress `nf_flow_offload_ip_hook` 用 rhashtable 软件转发（不因 `NF_FLOW_HW` 跳过）→ **软件 flow offload 在路由 forward 时可用**；hw 不工作（`airoha_eth` 的 `TC_SETUP_FT` 仅服务自身 GDM netdev；flowtable 设备里不含 `eth0`；DSA slave/AP 无 setup_tc；无 `flow_indr_dev_register`；`/sys/kernel/debug/ppe/*` 不会见 flow 绑定）。fw4 是否打印 "Hardware flow offloading unavailable" 取决于 `nft -c`（按上推断**不打印**）；真机 `logread`/`nft -s`/`nft list ruleset` 记录实际（两者都不影响正确性）。
- **实际拓扑**：M2 仅 `lan`（br-lan，L2 桥接 AP+LAN），无 WAN/路由 forward → 桥接帧不过 `chain forward` → **不产生 flow 条目、无 offload 效果**（flowtable 规则空闲；`nft list ruleset` 预计**有** flowtable + flow add，而非 §7.6 ⑤ 写的"可能无 flowtable 条目"）。**M2-2 "PPE/硬件 flow offload 生效"不成立**；M2-2 实际 = "fw4 flowtable/flow add 配置就绪（软件）+ 路由模式未测；hw/PPE 未启用" → `M2_M3_plan:14`、`flash_plan:3`、`§7.6⑤` 口径改；hw 需 M3（把 `eth0`/GDM 纳入 flowtable 或驱动支持 indr/FT binder + 路由 WAN + PPE 使能）并实测 `nft -s`/`/sys/kernel/debug/ppe`。
- hotplug 脚本：333B、755、`sh -n` 通过；`[ "$ACTION" = add ]`；`case "$INTERFACE" in phy*-ap*)`；`( sleep 15; /etc/init.d/firewall reload ) >/dev/null 2>&1 &`。触发链：hostapd 创建 `phy0-ap0/phy1-ap0` → 内核 net uevent（`SUBSYSTEM=net`、`ACTION=add`、`INTERFACE=phy0-ap0`）→ procd 按 `/etc/hotplug.json` `exec /sbin/hotplug-call %SUBSYSTEM%` → `hotplug-call net` source `/etc/hotplug.d/net/*` → 命中；`firewall reload`=`fw4 reload`。两个 AP → 两次事件 → 约同时 2 次 reload（无害；`fw4 reload` 保留 conntrack）。
- `20-firewall`（fw4 自带 `/etc/hotplug.d/iface/20-firewall`）：`ifup/ifupdate` → `fw4 -q reload` → 在 lan ifup 后先刷新一次 flowtable 设备；我们的 net hotplug 在 AP 加入 br-lan 后再刷一次 → 覆盖 `phy*-ap*`。逻辑自洽（前提是"hw flowtable"实为软件/带 flags 的 flowtable，见上）。

### 5.2 noscan（2.4G）
- schema：`wireless.wifi-device.json` 有 `noscan`（boolean，默认 false；描述 "Do not scan for overlapping BSSs in HT40+/- mode."）→ radio0 `'1'` 合法（`validate` bool 转换 `'1'`→true；`hostapd.uc::append_vars(config,['noscan'])`；`append` 对 bool 输出 `noscan=1`）。
- hostapd（`wpad-basic-mbedtls`，2026.08.07 + OpenWrt `300-noscan.patch`）：`config_file.c` 解析 `noscan`→`conf->noscan`；`hw_features.c::ieee80211n_check_40mhz` 在 `noscan` 时**直接 return 0**（跳过 OBSS 扫描/`HAPD_IFACE_HT_SCAN`，不降 20MHz）；`ieee802_11_ht.c::hostapd_2040_coex_action` 与 `ht40_intolerant_add` 在 `noscan` 时 early-return（忽略 20/40 共存帧与 intolerant STA）；`hostapd_check_ht_capab` 仍执行 `ieee80211n_allowed_ht40_channel_pair`（driver/regulatory 是否允许 ch9+13 的 40MHz 对；旧镜像首启曾以 HE40 起 AP 后才因 OBSS 降 20MHz → 该对允许）。→ 预期 2.4G 固定 **HE40/40MHz**（ch9+13）；5G 仍 HE80（radio1 未动）。真机：`iw dev phy0-ap0 info` 看 width 40MHz；若仍 20MHz 记录并回退（§7.6 已写）。
- 注意：`noscan` 只影响 2.4G HT40 OBSS 共存（对 5G HE80 无影响）；若驱动/监管拒绝 pair 则 hostapd 启动失败（风险低；有旧镜像实测 HE40 可起）。

---

## 6. 问题清单（本轮）

| 编号 | 级别 | 问题 | 证据 | 修复 |
|---|---|---|---|---|
| **P1-1** | **P1（文档/验收值错；镜像本身正确；不阻塞刷写但会误判验收）** | **KernelB 的 HDR2/FIT/tclinux_info 值仍是旧值**：实际 `HDR2 total=0x39f2fc`、`CRC=0xecc1eb5f`、`FIT total=0x39f1fc`、`kernel@1 data@0x1f4c`、**B tclinux_info=`[0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52]`**；文档写 `0x39f2b4`/`0x0213d7d9`/`0x39f1b4`/`0x1f04`/`[0x39f1b4,0x1f04,0x39cf3b,0xcc,0x4e3a52]`。原因：dtb 7576→7648(+0x48) 使 FIT/struct 内 kernel@1 偏移与 FIT total 各 +0x48（`pack_kernel` 以 dtb 实际长度布局）；旧 `0x39f1b4/0x1f04` 只对 7576 dtb 成立。`x3_verify_out.py` 输出正确值。 | 独立解析+`x3_verify_out.py`：`HDR2 total=0x39f2fc crc=0xecc1eb5f fit_total=0x39f1fc koff=0x1f4c`；`KernelB.bin` 0x39f2fc；`README:26,31`、`RE_X3:140`、`flash_plan:100`、`out/说明.txt:13`；lead 消息同误。 | 文档全改：HDR2 total `0x39f2fc`、CRC `0xecc1eb5f`、FIT total `0x39f1fc`、kernel@1@`0x1f4c`、B tclinux_info `[0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52]`；`postcheck` 可加该五元组断言；刷后以 `/proc/cmdline` 实测为准（U-Boot 由实际 B 镜像算得，应为 `0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52`）。 |
| **P2-1** | P2（口径/验收；不影响启动/桥接） | **M2-2 "PPE/硬件 flow offload 生效"不成立**：flowtable 设备 = br-lan lower（DSA `lan1..4` + `phy*-ap*`），无 `ndo_setup_tc`/无 indr；`-EOPNOTSUPP` 被 `nft_register_flowtable_ops` 忽略 → `nft -c` 通过 → fw4 保留 `flags offload`，但无 hw 回调 → hw/PPE 不工作；`airoha_eth` 的 `TC_SETUP_FT` 只对 `eth0` 自身有效而 `eth0` 不在 flowtable 设备；软件 flowtable 在路由 forward 时可用；AP/桥接模式下**无 flow 记录/无效果**。 | `nf_tables_api.c:8893-8911`（`nft_register_flowtable_ops`；8901 忽略 `-EOPNOTSUPP`）；`nf_flow_table_offload.c:1255/1194-1208`；`flow_offload.c:605-634`；`airoha_eth.c:4819-4900/5094`（FT 仅自身 netdev）；`M2_M3_plan:14`、`flash_plan:3`、`§7.6⑤`。 | 口径改为"flowtable/flow add 配置就绪（软件）；AP/桥接无效果；hw/PPE offload 未启用（待 M3：把 eth0/GDM 纳入 flowtable 或驱动 indr + 路由 WAN + PPE）；`§7.6⑤` 改为记录实际（预期有 flowtable+flags offload+flow add、0 条 flow；`logread` 是否有 fallback）；不宣称 hw offload。 |
| **P2-2** | P2（UX/文档） | ① 登录页用户名预填 **root**（`duser:'root'`）；`change-me-wifi` 只对用户名 **admin** 生效（root 仍是 f1ber）→ 用户直接输 change-me-wifi 会失败；② "Router Password" 调 `setPassword('root',…)` → **只改 root、不改 admin**（admin 恒 change-me-wifi）；root 改密现持久（99 只首启），但改密页提示"管理员口令已改"易误解；改密后 `postcheck` root 登录（硬编码 f1ber）会 FAIL。 | `dispatcher.uc` scope `duser:'root'`；`sysauth.ut:31`；`password.js:44-49`；`rpcd/ucode/luci:464`；`postcheck` 硬编码。 | 文档（说明/§7.6/README）写明"用户名 **admin** + 口令 change-me-wifi；或用户名 root + f1ber；改密页只改 root，admin 不变；改 root 后 postcheck 的 root 口令检查会失败（用 env/参数）"；`postcheck` 口令提为常量/环境变量并说明；可选把 `duser` 改 admin（需改 luci-base 源，不必要）。 |
| **P2-3** | P2（postcheck 覆盖/清洁） | ① 13 项**未断言 M2-1**（rootfs_data/jffs2/overlayfs:/overlay）；`etc writable (tmpfs overlay)` 标签过时；② 451-452 不可达重复 `except`；③ 硬编码 root 口令；④ `etc/_wtest` 每次写 JFFS2（无害）；⑤ 可选加 tclinux_info/mtd11 断言；⑥ HTTP 表单登录 `len>1000`/`body luci` 待真机确认。 | `x3_flash.py:400-452`；`tools/x3_flash.py` 21:37。 | 增 `rootfs_data`+`jffs2`+`overlayfs:/overlay` 检查（并改标签）；删死 except；口令常量化；按需加 tclinux_info 检查。 |
| **P2-4** | P2（文档状态/一致性） | ① `M2_M3_plan:7` 说 B 槽=LuCI 草案(`bbd998f2/43433be2/49aaefc0`)——**实际 B=旧 WiFi 版** `568b3ece/300133fd`（rootfs `3b3888d4`，tclinux B 0x4607d6）；② `flash_plan:3` 说"当前 X3=OpenWrt 在 B"——实际 **stock A**（同文 §7.6/README:4 正确）；③ `port_build:26/27/37/57` 旧文（12 分区 mtd0..11、mtd11=config；"M1=方案 A tmpfs"；"M2 可改方案 C"）→ 应改 13 分区 mtd0..mtd12（mtd11=rootfs_data、mtd12=config；stock 另有 mtd12 userdata/mtd13 factory/mtd14 reserved 而 OpenWrt 不映射）；④ `out/说明.txt` "已上机 20:43…8/8" 未改（M2 待刷）；`flash_exec_log` 无 M2 节；⑤ 缺"重刷清空 overlay"提示；⑥ `M2_M3_plan:14` 的 M2-2 口径（见 P2-1）；⑦ §7.6⑤ flowtable 预期措辞。 | 只读实测（`/proc/mtd` stock A：mtd11=config/mtd12=userdata/mtd13=factory/mtd14=reserved；B `568b3ece/300133fd`）；文档行号。 | 逐项改；`说明`/§7.6 增"重刷 RootfsB.pad 0xFF 覆盖 rootfs_data → overlay 清空；先备份；`rollback` 不丢 overlay"；刷后补 `flash_exec_log §6`（含实测 tclinux_info、`/proc/mtd`、`mount`、admin POST、noscan、flowtable、二次重启）。 |
| **P3-1** | P3 | 打包器 rootfs_data 断言边界：`0xcc+len≤0x700000` 只保证数据区；RootfsB 总长 = `align4(0xcc+len)+0x2a6`，可越 0x700000 最多 0x2a6 B（更精确 `align4(0xcc+len)+0x2a6≤0x700000`，即 `0xcc+len≤0x6ffd58`）；当前余量 0x21c23a，无实际影响。 | `x3_image_pack.py:259,269`；`x3_verify_out.py`/布局计算。 | 收紧断言（可选）。 |
| **P3-2** | P3 | `/etc/hotplug.d/net/30-x3-flowtable` 注释写 "hw-offload flowtable"（实为软件/带 flags）；两 AP 事件产生 2 次 reload；`phy*-ap*` 匹配依赖 netdev 命名（已实测旧镜像为 `phy0-ap0`/`phy1-ap0` ✓）；`luci-base` 版本 bump 无功能差异；`wireless` 仍 700；`etc/_wtest` 写 JFFS2；`postcheck` 建 session。 | 文件/实测。 | 可选清理/注释更正。 |

---

## 7. 未核 / 限制

1. **未重刷/未写设备**：M2 rootfs 未在 X3 启动；overlay 首启/二次重启、admin 登录/POST/改密、noscan 40MHz、flowtable 实际、`tclinux_info` 实测均为源码/静态+旧镜像实测外推；真机验证在刷后（§8）。
2. 未在 ARM 上运行 rpcd/uhttpd/ucode/fstools/JFFS2；`crypt` 兼容由 host glibc `crypt`（标准 MD5-crypt）与 musl libc 内 `$1$` 向量佐证，未在目标 libc 上实跑；`admin` POST 登录的 body `len>1000` 为模板体积估算。
3. 未编译 DTS→dtb（以旧 dtb+节点 diff、DTS 源与 dtb 属性双向核对代替；`Image`/dtb 构建产物来自 build8）。
4. 未真机验证 JFFS2 `switch2jffs`、`mount_overlay`、`overlayfs:/overlay`、`/proc/mtd` 新视图、`iot`/坏块行为。
5. 未核 `x3_bench.py`/`m3_port_notes.md`/`benchmark.md`（21:50–21:53 新增，与本镜像无关）；未核 `M2_M3_plan` 的 M3 部分。
6. 快照 21:59；若此后改文档/postcheck/重刷，以新快照为准。

---

## 8. 建议刷写/验收顺序（当前 = stock A；B=旧 WiFi 版 `568b3ece/300133fd`）

1. 先改 P1-1 文档值（及建议 P2-2/3/4）；`python3 tools/x3_verify_out.py ...` 结果为 `B tclinux_info five: ['0x39f1fc','0x1f4c','0x39cf3b','0xcc','0x4e3a52']`。
2. 当前已是 stock A（`root=mtdblock5`、`bootflag=0`、flagA/B=`28c910a5…`）→ **直接** `python3 tools/x3_flash.py flash --outdir out --port 9010 --reboot`（**不要** `preflight` 全 PASS 门禁：B 旧自定义 → 2 项 B-stock 预期 FAIL；不要 `stockB`/`write-test`；主机 `:9010` 需重新起服务提供新 `out/`——21:59 时 9010 未监听；`flash` 会下载 `KernelB.pad 45b80f88…`/`RootfsB.pad 4eb1af15…`/flags 并逐文件 sha 比对）。
3. 等 ~75–90s；`postcheck --mode openwrt` → 期望 **13/13**；并手工核对：
   - `/proc/cmdline`：`root=/dev/mtdblock9`、`bootflag=1`、`tclinux_info=…,0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52`（**实际值**）；
   - `/proc/mtd`：`mtd9 RootfsB_Data`、**mtd11 `rootfs_data`**、**mtd12 `config`**（无 userdata/factory/reserved）；`ls /sys/class/block | grep mtd`；
   - overlay：`mount | grep -E 'overlay|jffs2'` → `overlayfs:/overlay on /`、`/dev/mtdblock11 on /overlay type jffs2`（首启 `dmesg | grep -iE 'mount_root|jffs2|switch|overlay'` 可见 ramoverlay→switch2jffs 一次；非 `/tmp/root`）；`df -h /overlay`；`touch /etc/_p; reboot` 后 `/etc/_p` 仍在、`/etc/uci-defaults` 为空（99 不再跑）；`grep -c "username 'admin'" /etc/config/rpcd` == 1；
   - `/etc/shadow` root 仍 `$1$x3salt$…`；`ubus call session login admin/change-me-wifi` 与 `root/f1ber` 均回 `ubus_rpc_session`；`curl /` 200、`curl /cgi-bin/luci/` 403+`X-LuCI-Login-Required: yes`；浏览器登录 **用户名 admin + change-me-wifi** → 中文管理页；改一个设置（如主机名/SSID）→ reboot → 保留；"Router Password" 只改 root（admin 仍 change-me-wifi）——记录；
   - WiFi：`iw dev phy0-ap0 info` → 2.4G **width 40MHz**（noscan；若 20MHz 记录/回退）；5G HE80；客户端连接；`/etc/config/wireless` sha `43a02a3c…`（若 Web 改过则 overlay 版本）；
   - flow：`nft list ruleset | grep -A5 'flowtable ft'`（预期有，含 `flags offload`；`logread | grep -i 'flow offloading'` 记录是否 fallback）；`cat /etc/config/firewall | grep flow_offload` = 1/1；AP 模式下无 flow 记录属正常；`/sys/kernel/debug/ppe`（若有）无绑定 → 记录"hw 未启用"；`cat /proc/net/nf_conntrack | grep -c OFFLOAD` 应为 0；
   - A 槽 `mtd3ro/mtd6ro` 仍 stock；`mtd1ro/mtd2ro`=`40e51ca7…`。
4. **二次重启**：`postcheck --mode openwrt` 13/13；`/etc/_p` 仍在；`/etc/config/rpcd` admin 段仍 1 份；root 改密后的口令保持（若测试）；overlay 未重格式化；AP 自动起、客户端自动重连；Web 登录仍可。
5. 失败处理：写失败在 flag 前中止→仍 A；若 B 起不来→`rollback`/串口；A 镜像全程未写。`flash_exec_log` 增 §6 记录实测（tclinux_info、mtd、mount、admin POST、noscan、flowtable、二次重启）。

---

## 9. 独立验证命令摘要（可复核）

```bash
# 设备只读（stock A；23 已开，无需后门）
python3 tools/x3_flash.py postcheck --mode auto     # auto-detect: port 23 open -> stock; POSTCHECK stock: A slot; rc=0
# telnet RootShell（admin+su）只读：cat /proc/mtd → mtd11=config/mtd12=userdata/mtd13=factory/mtd14=reserved
#   mtd1ro/2ro=28c910a5…；mtd7ro=568b3ece…；mtd10ro=300133fd…；cmdline tclinux B=…,0x4607d6（旧 WiFi 版）
# 拉旧 B 槽（只读）→ old_KernelB.pad/old_RootfsB.pad：FIT fdt@1 → 旧 dtb 7576B(8bf2d220…)；与 out/build dtb 7648B(53e5131e…) 对比

# 新 rootfs 提取/差异
unsquashfs -s out/build/root.squashfs   # 5,126,738; inodes 1171; frags 35
unsquashfs -d rootfs5 out/build/root.squashfs; diff -rq rootfs4 rootfs5   # 仅 8 项（§2.1）
python3 - <<'EOF' ... # dtb node diff：old dtb+partition@3000000 == new dtb；新 dtb 仅 +1 节点
openssl passwd -1 -salt x3admin change-me-wifi     # == $1$x3admin$0eZtEkenXfACKQVtXWgfq1
# crypt('change-me-wifi', hash) == hash；crypt('f1ber@dm!n334450', $1$x3salt$…) == hash（host glibc；musl 有 $1$ 实现）
sh -n rootfs5/etc/hotplug.d/net/30-x3-flowtable   # 语法 OK；755；base-files.list 收录

# 镜像独立校验（自写，不依赖实现工具）
python3 /tmp/audit4/final_check5.py          # RESULT: PASS (78 PASS / 0 FAIL)
#   关键：HDR2 total 0x39f2fc crc 0xecc1eb5f klen 0x39cf3b rlen 0x4e3a52
#         FIT total 0x39f1fc off_strings 0x39efdc size_struct 0x39efa4
#         fdt@1 (0xf4,7648) kernel@1 (0x1f4c,0x39cf3b) load/entry 0x80088000 hash@1 sha1
#         U-Boot sim: sl=0x26d4 kernel_end=0x39ee87 trailer [0x39ee87,0x39f687); fdt@1/kernel@1 命中
#         RootfsB total 0x4e3dc6 off_strings 0x4e3bc4 data (0xcc,0x4e3a52) inodes 1171
#         squashfs end abs 0x2de3b1e / RootfsB end 0x2de3dc6 < rootfs_data 0x3000000（余 0x21c23a）
#         B five = [0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52]; A five 不变
#         sysupgrade 内嵌新 squashfs; build kernel.bin fdt-1==new dtb, kernel-1==Image
python3 tools/x3_verify_out.py --outdir out --image out/build/Image --dtb out/build/en7523-sr3101fa.dtb   # PASS；B five=[0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52]
(cd out && sha256sum -c SHA256SUMS.txt)        # 6/6
(cd out/build && sha256sum -c SHA256SUMS.txt)  # 7/7（含 wireless.x3.conf 43a02a3c…）
(cd bin/targets/airoha/en7523 && sha256sum -c sha256sums)   # 7/7

# 静态核对（源码/配置）
# kernel .config: JFFS2_FS=y / MTD_BLOCK=y / NFT_FLOW_OFFLOAD=m / NF_FLOW_TABLE=m；mtdpart.c 无 overlap 拒绝
# mtdsplit: 仅 name=="rootfs"/linux,rootfs 或 "firmware" 触发；本 DTS 无 → 不动作
# fstools: mount_root start/volume_find/identify（FS_NONE→ramoverlay；FS_JFFS2→mount_overlay）；done→jffs2_switch→switch2jffs
# rpcd session.c: $p$ 解析/ crypt / HAVE_SHADOW；* fnmatch；unauthenticated login
# fw4: resolve_offload_devices/resolve_lower_devices/nft_try_hw_offload/ruleset.uc flowtable+flow add；20-firewall ifup→fw4 reload
# hotplug: procd /etc/hotplug.json exec hotplug-call %SUBSYSTEM%；net uevent ACTION=add INTERFACE=phy*-ap*
# hostapd: 300-noscan.patch；ieee80211n_check_40mhz noscan→return 0；2040_coex/intolerant early-return；wifi::append(bool)→"1"
# 99_x3_setup: boot uci_apply_defaults → rm -f whiteout；switch2jffs 拷 tmpfs upper；仅首启执行
```

**最终判定：M2 镜像 PASS、可刷。** 产物/overlay 方案/rootfs 增量/admin 登录/noscan/热插拔/镜像结构/一致性全部通过（独立 78/78）。刷前**必须**修正文档里的 KernelB 数值（P1-1：`HDR2 total 0x39f2fc`、`CRC 0xecc1eb5f`、`FIT total 0x39f1fc`、`kernel@1@0x1f4c`、**B tclinux_info `[0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52]`**），否则刷后按 §7.6/README 核对会误判；同时按 P2 修口径/登录提示/postcheck overlay 断言/文档状态。M2-2 硬件/PPE flow offload 实际不生效、AP 桥接无 flow（软件配置就绪），请按 P2-1 改口径或留 M3；其余（overlay 持久、noscan 40MHz、admin 登录、13 项 postcheck、二次重启）以刷后实测为准。
