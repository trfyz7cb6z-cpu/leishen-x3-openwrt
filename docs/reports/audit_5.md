# 雷神 X3 刷写方案/门禁 · 终审（第三轮，audit_5）

> 审核人：audit-5（独立审核员，不参与 X3 实现）。时间：2026-12-30 19:36–19:55（Asia/Shanghai）。
> 范围：`tools/x3_flash.py` 逐行审 + 干跑（只读）、`reports/flash_plan.md`、`port_build.md`、`RE_X3.md`、`audit_2.md`/`audit_3.md` P0 关闭核对、`out/` 产物、`x4-re/x3_dump/`、`reports/raw/`、构建树 `/tmp/x3-ref/openwrt`（只读，用于核 OpenWrt 内 dropbear/fstools/mtdblock/busybox 行为）。
> 约束遵守：**未对 192.168.1.13 做任何写/重启/改配置**；仅用 RootShell 做 `cat/ls/sha256sum/ps/iptables -L` 等只读查询；运行了 `preflight`（其唯一设备侧写入是 `wget -O /tmp/_t` 的 18B 测试文件并 `rm`，无 flash 写入）；未上传/下载镜像到设备；未 reboot；未用 REA MCP；未改动任何既有文件（仅新增本报告）。
> 局限：`stockB` 实机切换、OpenWrt 首启、`rollback` SSH 写 flag 均**不能**在只读约束下实测，相关结论为静态核对 + 证据推理，已在文中标"未实测"；`postcheck` 的 ICMP 行为在本审核环境实测（见 F2）。

---

## 0. 结论先行

### 0.1 是否满足"可上机执行 stockB 演练 / 可 flash"？

- **stockB 演练：暂不可直接执行（差 3 个必须修的脚本/runbook 项，修完即可）。**
  - **F1（P0，脚本 bug）**：`preflight` 的 bootflag 断言写死 `'kernel 0'`，而设备实际输出 `kernel    0`（多空格）→ **正常原厂 A 上 preflight 必 FAIL**（实测）。门禁第一步就红，必须修。
  - **F2（P0，脚本 bug）**：`postcheck` 用主机 ICMP `ping` 作为第一道门；本机（192.168.1.15，uid 987）`/usr/bin/ping` 无 setuid/cap，`ping -c1 -W2 192.168.1.13` 返回 `Operation not permitted`，`ping_group_range=1 0` → `postcheck` 会空等 90s 后 `FAIL` 退出，即使 X3 正常在线。必须改为 TCP 探测（22/23/80）或至少 fallback。
  - **F3（P0，runbook 缺口）**：**重启后原厂系统不会自动开 telnet**。现网 telnetd 是 web 后门启动的（`ps`：`/fhrom/bin/telnetd -L 23 -P /var/tel_passwd`，无 `-D`；`/fhdata/factorymodeflag` 不存在；`iptables CHAIN_SERVICE` 的 `dpt:23 ACCEPT` 也是后门在内存里插的）。**任何一次 reboot（stage1-flag / stockB / rollback）之后，`postcheck --mode stock`（走 RootShell telnet）与 `rollback` 的 telnet 分支都会连接失败**；必须先访问 web 后门 `http://192.168.1.13/telnet?enable=1&key=F01122334450` 重新开 telnet（key=br0 MAC 大写无冒号，来自 `/fhdata/factory_conf.brmac=f0:11:22:33:44:50`，切槽不变）。runbook 完全没写这一步。
- **flash（覆盖 B 槽）：不可执行**（在 stockB 演练通过 + 上述修复 + 用户书面同意之前）。理由：
  - 仍缺 audit-3 P0-C 的"首启验收/知情同意"落地：runbook 的 overlay 验收判据有事实错误（F4），`postcheck` 未采集 `dmesg`/`/etc` 可写性/mtd1/2 映射（F5），用户书面同意栏未成文（F6）。
  - **`rollback` 的 OpenWrt SSH 分支有 bug（F7，audit-3 P0-B 未真正关闭）**：命令末尾用了 `od -An -tx1 -N16`，而 **OpenWrt rootfs 没有 `od`**（busybox `# CONFIG_OD is not set`，只有 `hexdump`）→ ssh 退出码 127 → 脚本判 SSH 回退失败 → 掉进 telnet 分支 → `X3()` 连 OpenWrt:23 抛 `ConnectionRefusedError` **未捕获、直接 traceback**；`--reboot` 不执行。实际 flagA/flagB 已被写回 A，但脚本报错、不重启（"回退可用"的验收链不成立）。
  - **F8（P1，健壮性）**：`rollback` 只检查 `SHA_A_FLAG_FULL in out`（命中任意一条即算过，mtd2ro 失败也会误判成功）；`postcheck --mode auto` 在 OpenWrt SSH 失败时会误判为 stock 再撞 telnet 异常；`flash`/`rollback` 都强依赖 HTTP:9010 已起或 SSH key 已生效。
  - `stockB` 本身**不是零风险**：flagA=B 后 U-Boot 只选 B、无自动回退；B 起不来/无网络同样只能拆机 TTL/编程器——必须计入用户同意（runbook §7 已提一句，但 §5 签字项没写）。
- **"两轮独立审核通过 + 用户授权后即可上机"是否成立？** **不成立（当前）**。audit-2 P0#1/#2/#5 已关闭；audit-2 P0#3/#4、audit-3 P0-A/P0-C **部分关闭**；audit-3 P0-B **未关闭（实现有 bug）**；本轮新增 F1/F2/F3。**修复 F1–F7（F1/F2/F7 为代码级小改；F3/F4/F5/F6 为 runbook/验收项文本改）后，可执行 stockB 演练；stockB 通过 + 用户书面同意后方可 flash。**
- 设备当前状态（只读实测）：原厂 A 槽在线、`bootflag=0`、flagA=flagB=A（`28c910a5…`）、KernelA/RootfsA stock（`e4df7f7d…`/`f9891045…`）、KernelB/RootfsB stock（`c3aa8d8f…`/`4709c3f2…`，write-test 已恢复）、`out/` 与 `SHA256SUMS.txt` 一致、`x3_verify_out.py` PASS。

### 0.2 阻塞项清单（修完才能上机）

| # | 级别 | 位置 | 问题（一句话） | 修复 |
|---|---|---|---|---|
| F1 | **P0 阻塞** | `tools/x3_flash.py:123-124` | `preflight` bootflag 断言 `'kernel 0' in bf` 对 `kernel    0` 恒假 → 健康原厂 A 上必 FAIL（已实测） | 改 `re.search(r'kernel\s+0\b', bf)`（或 `' '.join(bf.split())` 后匹配 `kernel 0`）；`rootfs\s+0`/`app\s+0` 一并规范化 |
| F2 | **P0 阻塞** | `tools/x3_flash.py:321-329` `postcheck.ping()` | 主机 ICMP 不可用（无 cap/setuid，`ping_group_range=1 0`）→ 必 90s 后 FAIL；本环境无法执行 postcheck | 用 TCP connect 代替：`socket.create_connection(('192.168.1.13', 80), 2)`（stock）或 22/23/80 任一成功；保留 ping 仅作可选日志；循环缩短为 60–90s 总预算 |
| F3 | **P0 阻塞** | `reports/flash_plan.md` §2.0/§3/§7 | 重启后 telnet 关闭（后门规则/进程在 RAM）；`postcheck --mode stock`、`rollback` telnet 分支、`stockB` 后回 A 都需先经 web 后门重开 telnet，runbook 未写 | runbook 在每次 reboot 后的验收/rollback 步骤前加：`curl -s 'http://192.168.1.13/telnet?enable=1&key=F01122334450'`（或浏览器打开），等 2s 再 `postcheck --mode stock`/`rollback`；并写明"若 web 也打不开 = 无远程手段 → 串口/编程器" |
| F4 | **P0 阻塞** | `flash_plan.md` §2.1 步 8、§7 | overlay 验收判据错误：ramoverlay 是 `tmpfs@/tmp/root` + `overlayfs on /`（`/rom`=squashfs），**`/overlay` 不是 tmpfs 挂载点**；照 runbook 查 `/overlay` 会误判首启失败 | 改为：`mount` 应见 `overlayfs:... on / type overlay`（upperdir=/tmp/root/upper）、`tmpfs on /tmp`、`tmpfs on /tmp/root`、`... on /rom type squashfs`；`dmesg | grep 'tmpfs overlay'` 应见 `mount_root: no usable overlay filesystem found, using tmpfs overlay`；`touch /etc/_w && rm /etc/_w` 验证 `/etc` 可写（`/etc` 在 overlay upper） |
| F5 | **P1（首启验收前）** | `x3_flash.py` postcheck | `postcheck --mode openwrt` 只打印 cmdline/uname/version/mtd/ip/bootflag/mount head -8，未采集 `dmesg`、`/etc` 可写、`/overlay`/`/tmp/root`、`/dev/mtd1ro/2ro` 存在与 sha、`/dev/mtdblock1/2`、`ip -br a` 的 lan MAC；`--mode auto` 有误判（F8） | 首启时显式 `--mode openwrt`；补一条只读验收命令（见 §4 首启验收）；`auto` 失败时打印明确提示而非掉 telnet |
| F6 | **P0 门禁** | `flash_plan.md` §5/§7 | 无"用户书面同意"签字栏/固定措辞；未把"stockB 失败=拆机"与"tmpfs overlay 首启单点"并列为签字项 | 加 §5.1 用户确认清单（措辞见 §5），执行前由用户逐条确认/书面回复；未确认不得跑 `stage1-flag --reboot`/`stockB`/`flash --reboot` |
| F7 | **P0 阻塞** | `x3_flash.py:251-290` `rollback` | SSH 分支用 `od`（OpenWrt 无此 applet）→ rc=127 判失败；随后 telnet 分支 `X3()` 未捕获异常 → traceback、不 reboot（实际 flag 已写回 A）；且只验一条 sha 命中 | ① 把 `od` 换成 `hexdump -C` 或删掉（busybox `hexdump` 存在；`od` 在 stock 有、OpenWrt 无）；② 判据改为分别检查 mtd1ro 与 mtd2ro **两条** sha 行都 == `28c910a5…`，且不依赖 rc（或命令尾 `; true`）；③ telnet 分支包 `try/except` 给出"SSH 失败且 telnet 不可达；flag 可能已写，请手动 reboot 或查 web 后门"；④ 建议改用完整 512B 写入（`wget -O /tmp/flag-A.bin http://192.168.1.15:9010/flag-A.bin; dd ... bs=512 count=1 conv=notrunc`）替代 16B printf（16B 经 RMW 分析可行，见 §3.3，但 512B 更不依赖"其余全 FF"假设） |
| F8 | P1 | 同上 + `postcheck` | 健壮性：`auto` 误判、telnet 异常未捕获、HTTP/SSH 依赖无 preflight 检查 | 见 F7；`flash`/`stockB`/`stage1-flag` 前增加"HTTP:9010 + out/ 文件可达"检查（preflight 已查 test.txt，但未查 3 个镜像/flag 的 HTTP 200）；`rollback` 在 OpenWrt 分支不依赖 HTTP（16B）则免 HTTP |

> 说明：F1/F2/F7 是代码级小改（各 <10 行）；F3/F4/F5/F6 是 runbook/门禁文本 + postcheck 采集项。**本审核未改任何现有文件**，以上为精确修复项。

---

## 1. 脚本逐行审 + 干跑结果

### 1.1 只读实测（2026-12-30 19:40–19:50）

**A. `python3 tools/x3_flash.py preflight --outdir out`（实际运行）**
```
local images OK: {'kern_fit': 3797428, 'kern_len': 3788603, 'rootfs_len': 4203398, 'rootfs_total': 4204282}
PASS stock A slot (root=/dev/mtdblock5, bootflag=0)
PASS mtd has "KernelB"/"RootfsB"/"RootfsB_Data"/"flagA"/"flagB"
PASS mtdblock + mtdXro devices   (mtdblock1/2/7/10 + mtd1ro/2ro/3ro/6ro/7ro/10ro 均存在)
PASS flagA full == stock A  28c910a5…   PASS flagB full == stock A  28c910a5…
PASS KernelA == stock       e4df7f7d…   PASS RootfsA == stock  f9891045…
PASS KernelB == stock B     c3aa8d8f…   PASS RootfsB == stock  f989…→4709c3f2…
FAIL bootflag proc = kernel 0   cat /proc/driver/fhdrv_kdrv/bootflag | tr "\n" " "
                                 kernel    0 rootfs    0 app       0
PASS MemFree >= 150 MB (need ~35MB in /tmp)   MemFree: 227040
PASS X3 can reach host 192.168.1.15
PASS http download from host :9010 works
PREFLIGHT FAIL   (EXIT=1)
```
→ 除 bootflag 外全 PASS；**F1 确认**：`cat .../bootflag` 是列对齐多空格，`tr "\n" " "` 不压缩空格，`'kernel 0' in bf` 恒假。`stockB`/`postcheck` 没有同样的 `'kernel 0'` 断言（`stockB` 只查 cmdline 的 `bootflag=0`），故 F1 只在 preflight。

**B. sha 常量对照（主机独立复算）**
- `x3_dump/mtd1.bin`=`28c910a5…`、`mtd2.bin`=`28c910a5…`、`mtd3.bin`=`e4df7f7d…`、`mtd6.bin`=`f9891045…`、`mtd7.bin`=`c3aa8d8f…`、`mtd10.bin`=`4709c3f2…`，与脚本 6 个常量**逐一一致**。
- `out/flag-A.bin`=512B（16B `000000000000000000000000842a3990` + 496×FF）→ `+FF*(0x80000-512)` sha=`28c910a5…` ✓；`out/flag-B.bin`（`010100000000000000000000de01aa3f`+496×FF）→ `40e51ca7…` ✓；`x3_dump/mtd1.bin`/`mtd2.bin` 其余 128K 块**全 FF**（`d[16:]==b'\xff'*...` True）✓。
- 设备 `/proc/partitions`：mtdblock1=512K、mtdblock2=512K、mtdblock7=5120K、mtdblock10=28672K，与脚本 `FLAG_PART/KERNEL_PART/ROOTFS_PART` 常量一致；`/dev/mtdXro` 为 char 90,x（ro minor=index*2+1），mtdblock 为 31,x；设备上 **mtdblock0/3/4/5/6/8/9/11/12/13/14 也存在**（脚本不碰它们）。
- `out/` 实测：`KernelB.pad`=3b8ee0e3…（5,242,880B）、`RootfsB.pad`=a4ab6f2a…（29,360,128B）、`flag-A/B` 如上；`SHA256SUMS.txt` 6 行（KernelB.bin/RootfsB.bin/KernelB.pad/RootfsB.pad/flag-B/flag-A）全部与实际 sha 一致；`test.txt`/`ffblock.bin`/`zeroblock.bin` 不在 SUMS 内，`check_local_images` 只读 KernelB.pad/RootfsB.pad/flag-A/flag-B，**无关**。
- `x3_verify_out.py`：`RESULT: PASS`（KernelB HDR2 total=0x39f2b4/crc ok/FIT total=0x39f1b4/klen=0x39cf3b/Image=12,634,080；RootfsB total=0x4026fa/off_strings=0x4024f8/data@0xcc/data_len=0x402386/bytes_used=4203398；load=entry=0x80088000；A/B 五元组齐全）。
- 补充核对（构建产物）：`out/build/Image`=12,634,080B（≥4MB ✓）、`root.squashfs`=4,203,398B、squashfs superblock `block_size=0x40000`、`compression=4(xz)`、`bytes_used=4,203,398`（=data_len ✓）；`out/build/en7523-sr3101fa.dtb`=7576B。
- **缺口**：`check_local_images` 只断言 `hsqs`+sha1+`hdr2_rlen==data_len`；**未断言 squashfs compression==4 / block_size==0x40000 / bytes_used==data_len**（`x3_verify_out` 只断言 bytes_used）。当前实际值正确，属审计-3 P1 未完全关闭（低风险，建议补 3 行断言）。
- HTTP 服务：`:9010` 仍由 `python3 -m http.server` 监听，`curl -sI` 对 test.txt/KernelB.pad/RootfsB.pad/flag-A.bin 均 200；`localhost:9010/test.txt`=`hello-x3-transfer` ✓。

**C. 设备只读现场核对**
- `cat /proc/cmdline`：`root=/dev/mtdblock5 ro rootfstype=squashfs ... bootflag=0 ...`（原厂 A）。
- `bootflag`：`kernel    0 / rootfs    0 / app       0`；`uname`：`4.4.115 #1 SMP Tue Apr 30 18:20:41 CST 2024`。
- `ls -l /dev/mtd1ro …`：`mtd1ro/2ro/3ro/6ro/7ro/10ro` 存在；`mtdblock1/2/7/10` 存在；`/dev/loop*` 不存在（OpenWrt 未开 BLK_DEV_LOOP，见 §3.4）。
- `/fhdata` = `ubi2:factory`（ro），`/fhconf` = `ubi2:userdata`（rw）；`/fhdata` 下**无 `factorymodeflag`**；`/var/tel_passwd`=`admin:$6$fh$...`（实测匹配 `hg2x0334450`）、`/var/telsu`=`root:$6$fh$...`（实测匹配 `f1ber@dm!n334450`）；`ps` 见 `/fhrom/bin/telnetd -L 23 -P /var/tel_passwd`（web 后门启动形态，**非** `fhdata_init.sh` 的 `-L 23 -W 23 -P ... -D`）；`iptables -S` 见 `-A CHAIN_SERVICE -i br0 -p tcp --dport 23 -j ACCEPT`（后门插入，内存态）。
- 结论：**当前仍原厂 A、flag 仍 A、B 槽 stock、write-test 已恢复**（preflight 6 项 sha 全 PASS）。

### 1.2 各子命令逐项审查表

| 子命令/行 | 核对结果 | 结论 |
|---|---|---|
| 常量/`flag_full_sha` | 6 常量与 dump/raw/out 一致；`flag_sector` 生成的 16B 与 out/flag 一致；整分区 sha 复算一致 | ✅ |
| `check_local_images` (61-88) | KernelB/RootfsB 尺寸精确；HDR2/CRC、FIT tail pad 0x1b4、lzma 解压 Image≥4MB、load/entry=0x80088000；rootfs magic/tail/data_off=0xcc/hsqs/sha1/`hdr2_rlen==data_len`；flag 文件 512B；实测与 out 一致 | ✅ 过；⚠ 缺 squashfs 压缩/块大小/bytes_used 断言（低） |
| `read_shas` (90-98) | `sha256sum` 输出正则匹配；实跑 6 设备全解析正确 | ✅ |
| `preflight` (100-133) | cmdline/`/proc/mtd`/设备节点/6 路 sha/MemFree/ping/wget 均 PASS；**bootflag 断言恒假** | ❌ **F1** |
| `download_to_x3` (135-140) | `LD_LIBRARY_PATH=/fhrom/lib /fhrom/bin/wget -q -O /tmp/%s` + `sha256sum`；取第一段作 got；实跑 `test.txt` 成功；PASS 时带 `-q` 失败不打印但 got 空→调用方检查；镜像/flag 均检查 got（Kernel/Rootfs 与 host 比对、flag 仅非空） | ✅（flag 未比 host sha，但写后整分区 sha 兜底） |
| `write_partition` (142-145) | `dd if=src of=dev bs=131072 conv=notrunc 2>&1; sync; echo WRC=$?`；**`blocks` 参数未用于 `count`**（Kernel/Rootfs 文件恰为 40/224×128K，等价；flag 512B 短块写 512B 走 RMW）；不检查 WRC/记录数，全靠后续整分区 sha 读回 | ✅ 功能等价；⚠ 文档/实现参数不一致（低） |
| `check_ro` (147-151) | `sha256sum /dev/mtdXro` 首段比对；mtd block 缓存不影响 char ro 读 | ✅ |
| `stage1_flag` (153-177) | 查 cmdline 原厂 A→下载 flag-B→复核 flagA/flagB 均 stock A→写 mtdblock2→mtd2ro==B→mtd1ro==A；重启后应仍 A（U-Boot 先 flagA）✓；中止点：下载失败/前置 sha 不符/读回不符均不写 flagA → 仍 A ✓；`--reboot` 文案称 "postcheck --mode stock" 但未提 telnet 重开（F3） | ✅ 逻辑正确；⚠ F3 |
| `flash` (179-222) | 顺序：cmdline 原厂 A→A 槽 sha 复核→下载 Kernel/Rootfs（比 host sha）+flag→备份 flag 到 /tmp→写 KernelB(mtdblock7)→mtd7ro 读回→写 RootfsB(mtdblock10)→mtd10ro 读回→写 flagB→mtd2ro→写 flagA→mtd1ro→复核 A 槽 mtd3ro/mtd6ro→reboot。**任何镜像/读回失败都发生在写 flag 之前 → flag 未动/仍 A** ✓；flagB 写失败 → flagA 仍 A ✓；flagA 写失败：可能旧 A（仍 A）或损坏（U-Boot 回退 flagB=B，镜像已验证 → 起 B，**不是**文案 "still A if flagA old valid" 的全部事实；建议文案补"若 flagA 写坏则 U-Boot 回退 flagB=B，镜像已验证可起 B"）；A 槽只读复核两次（写前/写后）✓；不写 mtdblock0/3/4/5/6/8/11/12+ ✓ | ✅ 顺序/中止点/危险面正确；⚠ 文案（低） |
| `write_test` (224-249) | 只写 mtdblock7 块 39、mtdblock10 块 223（新镜像 total 0x39f2b4/0x4026fa 均 < 0x4E0000/0x1BE0000，尾部块确实未用）；写前校验 stock sha；写 0x00→sha 变→恢复 0xFF→sha 回 stock；**若在"写 0x00 后、恢复前"中断：B 尾部非 FF，且下次 write-test 会因"not stock"拒绝**，需手工 `wget ffblock.bin + dd seek=39/223` 恢复（runbook 未写；当前已恢复，preflight 证实） | ✅ 已实测通过；⚠ 恢复步骤未文档化（低） |
| `stockB` (292-317) | 查原厂 A→A 槽 stock→**B 槽 mtd7ro/mtd10ro 必须 == stock B 才允许**（防误覆盖后演练）→下载 flag-B→写 flagB→读回→写 flagA→读回→reboot；**不写任何镜像** ✓；`--reboot` 后进原厂 B（root=mtdblock9/bootflag=1/4.4.115 2023）；**未检查 A 槽在写 flag 后是否仍 stock**（只写 flag，风险低）；文案未提"先用 web 后门开 telnet 再做 postcheck/rollback"（F3） | ✅ 逻辑/保护正确；⚠ F3 |
| `rollback` (251-290) | 期望 A 字节 16B `00×12 84 2a 39 90`；先写 mtdblock1（提交）再 mtdblock2；`sync`；读回 mtd1ro/mtd2ro 整分区 sha=`28c910a5…`；`--reboot`。SSH 分支：`ssh -i /tmp/x3_ssh_key … root@192.168.1.13` + `printf '<16B>' | dd …`；**`od` 在 OpenWrt 不存在 → rc=127**；`SHA_A_FLAG_FULL in out` 单条命中即过；SSH 失败→telnet `X3()` 未捕获异常（OpenWrt 无 telnet）→traceback、不 reboot；telnet 分支（原厂 A/B）有 `od`，逻辑可用，但同样只查一条 sha；`--reboot` 在 telnet 分支重复 `X3()` 新连接，若刚写完 flag 就断网会抛异常（低） | ❌ **F7**（SSH 分支）；telnet 分支基本可用（需先开 telnet，F3） |
| `postcheck` (319-345) | 先主机 ping（**F2 在本环境恒失败**）→ auto 试 SSH→失败判 stock→RootShell；openwrt 分支打印 cmdline/uname/version/mtd/ip/bootflag/mount head -8（SSH rc 未判、stderr 混入）；stock 分支 RootShell 打印 cmdline/version/bootflag/mtd/ip（telnet 未开时 `X3()` 异常未捕获）；**无 dmesg、无 /etc 可写、无 mtd1ro/2ro、无 MAC、无 overlay 专项断言** | ❌ F2；⚠ F5/F8 |
| 文档字符串/`--help` (1-12, 347-355) | 顶部 docstring 列 preflight/stage1-flag/flash/rollback/postcheck，**漏 `write-test`、`stockB`**；`rollback` 帮助未提"自动 SSH→telnet"（无 `--via` 参数）；`stockB` 无 `--via`；参数表与实现一致（preflight 无 `--reboot`；其余有 `--outdir/--port/--reboot`） | ⚠ 文档滞后（低） |

### 1.3 危险面专项（"是否有任何路径误写 A 槽"）

| 风险 | 结论/证据 |
|---|---|
| 写 A 槽（mtdblock0/3/4/5/6/8/11/12+） | **脚本无任何路径**：`write_partition` 调用点仅 `mtdblock1/2/7/10`（`grep` 核对：`/dev/mtdblock7`、`/dev/mtdblock10`、`/dev/mtdblock2`、`/dev/mtdblock1`）；`write-test` 只写 mtdblock7/10 的 seek=39/223；无 `mtdblock0/3/4/5/6/8/11` 写入；`mtdblock8` 0 扇区、mtd11 之后不碰 ✓（A 槽只读且写前/写后 sha 复核） |
| `dd` 写 mtdblock10 全 28MB | `bs=131072`，`RootfsB.pad` 恰 224×128K=29,360,128=0x1c00000 = mtd10 整分区；**不越界**；mtd10 与 mtd8/9 重叠是设计（B 槽整段重写 squashfs@0x29000cc，覆盖 mtd8 头 0xcc + mtd9 数据区）；不碰 mtd11（0x4500000）及之后 ✓ |
| `--reboot` 时机 | `stage1-flag`：flagB 写并读回后；`flash`：全部镜像+flag 读回+A 槽复核后；`stockB`：flagB/flagA 读回后；`rollback`：两 flag 读回后。均无"写一半就重启"；但 `x.run('sync; reboot', 10)` 不确认 reboot 是否真正执行（telnet/ssh 断开即返回），文案"reboot issued"属实；需人工看设备/等 60–90s ✓ |
| `/tmp` ramfs 容量 | procd `early_mounts` 挂 `/tmp` tmpfs（无 size= → 默认 50% RAM≈226MB）；`/tmp/root` 另挂 tmpfs（overlay upper，随使用增长）；需 ~33MB（5+28MB+flags）+备份，MemFree 227MB 足够；preflight 门槛 150MB ✓；`/tmp` 重启丢失 → 备份以主机 `x3_dump` 为准 ✓ |
| 网络中断/HTTP 服务未起 | `flash` 在下载阶段失败→未写镜像/flag；写镜像中途 HTTP 无关（已下完到 /tmp）；`flash` 未先验证 9010 上 3 个文件均 200（preflight 只测 test.txt）→ F8 建议加 |
| `write-test` 残留 | 已恢复；若中途断电需手工恢复（见上） |

---

## 2. runbook/门禁审查（`reports/flash_plan.md`）

### 2.1 已有内容核对

| 项 | 状态 | 说明 |
|---|---|---|
| 用户书面同意（无串口/无自动回退/失败=拆机 TTL/编程器）为执行前门禁 | **部分** | §5 写了风险与"是否执行由用户明确授权"；§7 写"须用户明确授权后才能执行 stockB/flash 的 --reboot"；但**没有可签字的确认栏/固定措辞**，也未把"stockB 失败同样拆机"与"tmpfs overlay 首启失败=无网络"列成逐条签字项（F6） |
| 建议顺序 preflight→write-test→stage1-flag→stockB→rollback→flash→postcheck | ✅ | §7 已列；顺序合理；**但每个 reboot 后缺"web 后门重开 telnet"步骤**（F3） |
| 首启验收：dmesg overlay/tmpfs、mount、br-lan 192.168.1.13、mtd9、lan MAC、Wi-Fi probe | **部分/有错** | dmesg 项写在 §7 但 `postcheck` 不采集（F5）；**mount 判据错误**（F4：`/overlay` 非 tmpfs、`/` 是 overlay 非 squashfs）；br-lan/mtd9/MAC/WiFi 项在 §7 文字有，postcheck 只打印 `ip -br a`/`/proc/mtd`/`mount head -8`，MAC 与 WiFi 需人工命令 |
| 失败处理/回退 | ✅（需补） | §4 表齐全；补：重启后 telnet 关闭时的处理（web 后门）；"写 flagA 后无网络"→先查是否只是慢/网口灯/ARP/Web 后门，再串口；`rollback` 的 OpenWrt 异常行为（F7） |
| `/tmp` 丢失 | ✅ | §5 数据时效；主机 x3_dump 兜底 |
| mtd11 备份过期 | ✅ | §5 |
| 不写尾部 16MB | ✅ | §5；脚本确实不碰 mtd11+ |
| A 槽保护 | ✅ | §5 + flash 每步 mtd3ro/mtd6ro；`stockB` 写 flag 后未复核 A 槽（低，flags-only） |
| stockB 演练后如何确认回 A 并恢复 flagA/flagB 都为 A | **缺** | 只写"验证通过后 rollback --reboot 回 A，再 postcheck --mode stock 确认回 A"；未写：**回 A 后必须确认 mtd1ro=mtd2ro=`28c910a5…`**（rollback 自身会打印/校验，但 postcheck 不显示 mtd1ro/2ro）；未写"回 A 后 telnet 需 web 后门重开"；未写"若 rollback 因 F7/网络失败时人工兜底" |
| flag-B.bin sha 混淆 | ✅ | §0 已写整分区 sha B=`40e51ca7…`/A=`28c910a5…` |
| tmpfs overlay 首启单点/无网络即无法回退提示 | **部分** | §5 有"无串口、无自动回退"；§7 有 tmpfs overlay 首启单点；但**未明确**"首启若 ramoverlay/网络失败→无网络→连 rollback/SSH 都不可用→只能串口/编程器"，需在 §5 单列（F6） |
| 用户授权措辞 | **缺** | 见 §5 建议措辞 |

### 2.2 audit-2 P0#1–#5 / audit-3 P0-A/B/C 逐项关闭判定

| 编号 | 内容 | 判定 | 依据 |
|---|---|---|---|
| audit-2 P0#1 | 分区/overlay 方案定稿（方案 A） | **已关闭** | DTS mtd1..11 与 stock 同序同址；RootfsB 头@0x2900000+data@0xcc+squashfs；`out/build` 实测；verify_out PASS |
| audit-2 P0#2 | 端到端 runbook | **已关闭（含 F3/F4/F6 需修订）** | flash_plan §0–§7 齐备；校验点/A 槽/失败处理/回退/同意均有；上述缺口为修订项 |
| audit-2 P0#3 | 用户知情同意/门禁 | **部分关闭** | 风险文字在 §5/§7；缺签字栏/逐条确认（F6） |
| audit-2 P0#4 | 先做"仅切原厂 B 槽"验证 | **部分关闭** | `stockB` 子命令 + §7 步 4 已落地；**但重启后 telnet 关闭，postcheck/rollback 按现 runbook 会失败**（F3）；`postcheck` ping 在本环境失败（F2）；需补 web 后门步骤后可执行 |
| audit-2 P0#5 | OpenWrt DTS/镜像/回退能力 | **已关闭（回退实现有 F7 bug）** | DTS mtd1/2 可写（已核 DTS 源）；mtdchar `mtdXro` 由 mtdcore 自动创建（6.18 `drivers/mtd/mtdcore.c:831` `device_create(... "mtd%dro")`；`mtdchar.o` 编入 `mtd-y`，无需额外 CONFIG）；MTD_BLOCK=y；devtmpfs=y；`mtdblock1/2`、`mtd1ro/2ro` 在 OpenWrt 应存在（未实测）；`rollback` SSH 分支已加但 F7 |
| audit-3 P0-A | 缺 stock B 演练 | **部分关闭** | 同 audit-2 P0#4；`stockB` 保护（B 必须 stock）✓；F3 补齐后关闭 |
| audit-3 P0-B | `rollback` 不支持 OpenWrt | **未关闭** | 已加 SSH 分支（251-267），但 `od` 不存在→rc=127；telnet 回退未捕获异常；不 reboot；单 sha 命中。需按 F7 修 |
| audit-3 P0-C | 无串口/无自动回退 + tmpfs overlay 首启单点 | **部分关闭** | §5/§7 有风险文字；缺签字栏（F6）；首启验收判据有错（F4）/采集不全（F5） |

**总判定：不满足"两轮独立审核通过 + 用户授权后即可上机"。** 需 F1/F2/F3/F4/F6/F7 关闭（代码 3 项 + runbook 3 项），F5/F8 建议同批；之后 stockB 可执行；flash 另需 stockB 结果 + 用户同意。

---

## 3. 关键机制独立核对（供 F3/F4/F7 修复依据）

### 3.1 重启后 telnet 是否关闭（F3 的证据）
- 当前 telnetd：`/fhrom/bin/telnetd -L 23 -P /var/tel_passwd`（web 后门 `www/telnet` 里同一条命令；`fhdata_init.sh` 的启动形态带 `-W 23 -D` 且仅当 `/fhdata/factorymodeflag` 存在）。
- `/fhdata/factorymodeflag` **不存在**（只读 `ls /fhdata`）；`/fhconf`/`/fhdata` 中无开机自动开 telnet 的配置；`rcS2:52` 的 `telnetd` 已注释；`fhdata_init.sh` 的条件分支不会命中。→ 开机不会自动起 telnetd。
- 端口 23 的放行规则 `-A CHAIN_SERVICE -i br0 -p tcp --dport 23 -j ACCEPT` 由 `www/telnet` 后门用 `iptables -I` 插入（内存规则）；同时存在 `INPUT_FIREWALL -i br+ -p tcp --dports 21,22,23,26 -j DROP`。→ 重启后规则丢失，即使 telnetd 在也未必通。
- 结论：**每次 reboot 后必须先 `http://192.168.1.13/telnet?enable=1&key=F01122334450`**（`www/telnet` 用 `fh_sys_mgr_get_brmac` 取 br0 MAC；当前 br0 MAC=f0:11:22:33:44:50 → key `F01122334450`；后门返回 "Open telnet success!" 并启动 telnetd）。
- **stock B 上后门可用性的静态证据（高置信，未实测）**：B rootfs 有 `/www/telnet`（与 A 同字符串/同命令：`fh_sys_mgr_get_brmac`、`iptables … --dport 23 …`、`/fhrom/bin/telnetd -L 23 -P /var/tel_passwd`）；`/fhrom/bin/telnetd` 与 A **sha 完全相同**（`95092644…`）；`/etc/passwd.conf` 与 A **逐字节相同**（root/admin 哈希一致）；`brmac` 来自 `/fhdata/factory_conf`（mtd12 共享，不随切槽变）→ key 不变；B 的 `serviceMgr`/`busybox` 含相同的 `brmac`/`tel_passwd`/`telsu` 生成路径（`/var/tel_passwd`、`/var/telsu` 实测由 brmac 派生：admin=`hg2x0334450`、root=`f1ber@dm!n334450`，`$6$fh$` salt）。**但 B 2023 版 `serviceMgr`/`busybox`/`www/telnet` 与 A 非同一二进制**，且 B 启动脚本/防火墙行为未实测 → 仍需 `stockB` 演练实测确认。
- 若 B 上 telnet 不通：先试 Web UI `http://192.168.1.13/` 能否打开、后门 URL 是否返回 "Open telnet success!"；若 Web 也不通 → 无远程回 A 手段 → 串口/编程器（这就是 stockB 的残余风险，须用户同意）。
- **`rollback` 在 stock B 上执行前**需先开 telnet（`rollback` 自动先试 SSH：stock B 无 22 → 失败→telnet；telnet 未开则 `X3()` 异常）→ runbook 必须写"回 A 前先 web 后门开 telnet"。

### 3.2 stock B 下 `/proc/driver/fhdrv_kdrv/bootflag` 预期
- 原厂 A：`kernel 0 / rootfs 0 / app 0`（实测）。按 audit-2 结论，stock B 应显示 `kernel 1 / rootfs 1 / app 0`。`postcheck --mode stock` 只打印不判定；验收时应人工核对 `kernel    1` 与 `rootfs    1`（注意列对齐多空格，勿用 `'kernel 1'` 精确子串——同 F1 的坑；用 `tr -s ' '` 或 `grep -E 'kernel +1'`）。

### 3.3 `rollback` 的 16B printf 写入分析（F7 相关）
- 展开后的命令（已核对）：`printf '\x00...\x90' | dd of=/dev/mtdblock1 bs=512 count=1 conv=notrunc 2>/dev/null; sync; printf ... mtdblock2 ...; sync; sha256sum /dev/mtd1ro /dev/mtd2ro; od -An -tx1 -N16 /dev/mtd1ro; od -An -tx1 -N16 /dev/mtd2ro`。
- `printf`：busybox 1.38 ash 内置 `printf`（`CONFIG_ASH_PRINTF=y`）→ `printf_main`；格式串中的 `\xHH` 由 `bb_process_escape_sequence` 处理（`WANT_HEX_ESCAPES 1`，最多 2 位十六进制）→ 输出原始 16 字节（含 NUL），**可用**。
- mtdblock 行为（6.18 `drivers/mtd/mtdblock.c`）：块设备写经页缓存 → `mtdblock_writesect`（512B）→ `do_cached_write`：16B 写只改扇区 0 的前 16B；因 `size(512) != 128K`，**先把当前 128K 擦除块从 flash 读入 `cache_data`**，再 `memcpy(cache+0, 16B)`，在 `mtdblock_release`/`flush` 时 `erase_write` 整 128K（擦+写）。→ **同一 128K 块内其余字节 = 写前 flash 内容**。
- 当前 flash：flag 分区 = 16B flag + 全 FF（`x3_dump/mtd1.bin`、`mtd2.bin` 实测 `d[16:]==0xFF*...`；`out/flag-B.bin` 496B 尾全 FF；flash 写 flag 是 512B 短块写，其 RMW 其余 = 原 FF）。→ 16B 写 A 后整分区 = `A16 + 0xFF×(0x80000-16)` → sha=`28c910a5…`，**结论：16B 写法在当前状态下可行、不会留下 B 的旧字节**（B 的 16B 被覆盖；496B 尾原本就是 FF；块内其余 FF）。
- 但该写法**依赖"块内其余全 FF"**；若将来 flag 文件/分区有非 FF 残留则不成立。建议改完整 512B：`wget -O /tmp/flag-A.bin http://192.168.1.15:9010/flag-A.bin`（OpenWrt 有 `wget`→uclient-fetch；X3→host 9010 可达性在 OpenWrt 首启需确认；或 `printf '<16B>'; dd if=/dev/zero bs=496 count=1 | tr '\0' '\377'` 拼 512B）→ `dd if=/tmp/flag-A.bin of=/dev/mtdblock1 bs=512 count=1 conv=notrunc`；至少保留 16B 时须在 runbook 注明前提。**当前 F7 的直接 bug 是 `od` 不存在导致 rc=127**，不是 16B 数据错误。
- 顺序分析：先 flagA（提交）→ 断电：若 flagA 块擦写中损坏 → U-Boot 读 flagA 无效回退 flagB（仍 B）；若 flagA 写完 → A，flagB 仍旧 B 但 U-Boot 用 A；再写 flagB 断电 → 仍 A。**顺序正确、fail-safe 到 A** ✓（与 flash 相反；两处均正确）。

### 3.4 OpenWrt 首启关键字链路（独立复核，供 F4/F5 验收）
- **init 链**：`/sbin/init`（procd `initd/init.c`）→ `early()`（`early_mounts`：挂 `/dev` tmpfs 512K、`/tmp` tmpfs mode=01777、proc/sys/cgroup）→ kmodloader → `preinit()` fork `/etc/preinit` → preinit hooks：`80_mount_root`（`mount_root start`）→ `82_config_generate`（board_detect + `/bin/config_generate`）→ `run_init`；`/etc/preinit` 退出后 `exec /sbin/procd`；rcS → S10boot `/etc/init.d/boot`（`uci_apply_defaults` 执行 `/etc/uci-defaults/*`，含 `99_x3_setup`）→ S20network/dropbear 等。
- **overlay（ramoverlay）**：`mount_root.c` 的 `start()`：`data=volume_find("rootfs_data")`。X3 无 `rootfs_data` 分区，但 **rootdisk 驱动**（`libfstools/rootdisk.c`）会在根块设备（`/dev/mtdblock9`）上找 squashfs superblock，取 `bytes_used=4,203,398` → 对齐 64K → `offset=0x404000`，返回一个 `rootfs_data` 卷；`volume_identify(data)` 在偏移 0x404000 处读到 0xFF → `FS_NONE` → `mount_root.c:76` 打印 **`no usable overlay filesystem found, using tmpfs overlay`**（ulog 默认走 `/dev/kmsg`，ident=`mount_root` → **进入 dmesg**）→ `ramoverlay()`：`mkdir /tmp/root; mount tmpfs /tmp/root; fopivot("/tmp/root","/rom")` → overlayfs（lowerdir=/, upperdir=/tmp/root/upper, workdir=/tmp/root/work）挂 `/mnt`，`pivot_root("/mnt","/mnt/rom")`，`mount_move` 移 `/dev /tmp /sys /overlay`。
  - 结果：**`/`=overlayfs**（可写）；**`/rom`=原 squashfs**；`/tmp`=tmpfs（procd 的）；`/tmp/root`=tmpfs（overlay upper）；**`/overlay` 只是 squashfs 里的空目录（不是 tmpfs 挂载点）**。→ runbook §2.1/§7 的"`/overlay` 为 tmpfs；`/` 为 squashfs 只读"**错误**（F4）。
  - 依赖：`/dev/mtdblock9` 必须在 preinit 时存在（devtmpfs + mtdblock）；`get_rootdev("/")` 扫描 `/dev` 找同 rdev 的块设备；若找不到 → `data=NULL` → `volume_identify(NULL)=-1` 不落入 `FS_NONE(0)` → **不会 ramoverlay** → `/etc` 只读 → config_generate 失败 → 无网络（首启单点，风险项）。当前内核 `CONFIG_DEVTMPFS=y/DEVTMPFS_MOUNT=y`、`CONFIG_MTD_BLOCK=y`，`/dev/mtdblock9` 存在条件成立。
  - `/etc` 可写：config_generate 写 `/etc/board.json`、`/etc/config/network`、`/etc/config/system`（`config_generate:516/537` 确有生成）→ 说明 overlay 已生效；`99_x3_setup` 的 `[ -f /etc/config/network ]` 成立。
- **99_x3_setup 会执行**：`/etc/uci-defaults/99_x3_setup` 在 rootfs（squashfs）中；S10boot 的 `uci_apply_defaults` 按文件名排序执行 `( . ./file )`；`99_x3_setup` 在 50-* 之后；`exit 0` 在子 shell 中只退出子 shell → 被视为成功并 `rm -f`（overlay 白名单删除）；设置 lan 192.168.1.13/24、gw/dns 192.168.1.1、dhcp.lan.ignore=1、hostname=x3、root shadow hash（`$1$x3salt$TPw89o9hG3WUDpaSGla/50`；**实测是 `f1ber@dm!n334450` 的 md5-crypt** ✓）、`chmod 600 authorized_keys`。`[ -f /etc/config/network ]` 由 `config_generate` 保证存在（若不存在则跳过并继续，不会挂）。
- **dropbear/SSH 首启**：`/etc/config/dropbear`：`enable=1, PasswordAuth=on, RootPasswordAuth=on, Port=22`；`init.d/dropbear`：`PasswordAuth=1`→不传 `-s`、`RootPasswordAuth=1`→不传 `-g`；host key 在 `/etc/dropbear`（`hk_generate_as_needed` 生成 ed25519/rsa/ecdsa，`file_verify` 要求 root 0600；`/etc` overlay 可写）；`file_verify /etc/dropbear/authorized_keys config` 会把 0644 修成 0600；**OpenWrt dropbear 补丁 `100-pubkey_path.patch`：uid==0 且默认 `-D` 时读 `/etc/dropbear/authorized_keys`**（`global_authkeys_dir="/etc/dropbear"`；`checkpubkeyperms` 只检查 `/etc/dropbear` 目录权限=root 755 ✓）；`DROPBEAR_ED25519=1`；`/etc/dropbear/authorized_keys` 内容与主机 `/tmp/x3_ssh_key` 公钥**一致**（ssh-keygen -y 比对：`ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAA<REDACTED> <your-key-comment> <host>@nas`）。→ **key 登录首启应可用**（未实测）；空密码：root shadow 在 99_x3_setup 后为 `$1$...`（非空），且即使 99 未跑，dropbear key 登录不依赖密码；50-root-passwd/50-dropbear 因 board.json 无 credentials 且 authorized_keys 非空而提前/无操作，不会关 PasswordAuth。
- **`mtdXro` 在 OpenWrt 存在**：6.18 `drivers/mtd/mtdcore.c:831` 为每个 mtd 创建 `mtd%dro`（mtdchar minor=MTD_DEVT(i)+1）；`mtdchar.o` 属 `mtd-y`（`drivers/mtd/Makefile:8`），`CONFIG_MTD=y`；devtmpfs → `/dev/mtd1ro`/`mtd2ro` 应出现（**未实测**，首启验收项）。`/dev/mtdblock1/2` 由 CONFIG_MTD_BLOCK+devtmpfs 出现；DTS 未标 `read-only` → 可写（`mtdblock` 写→erase_write）。`/dev/mtd1ro` sha 在 OpenWrt 首启应为 `40e51ca7…`（B flag）。
- **Wi-Fi/网络/MAC**：DTS 固定 `mac-address`；`02_network`→lan1..4；`postcheck` 可查 `ip -br a`、`cat /sys/class/net/*/address`；Wi-Fi 用默认 EEPROM，probe 看 `dmesg`/`/sys/class/ieee80211`（未核，留 M1 验收）。

---

## 4. 建议执行顺序（修复 F1–F8 后）

1. **改脚本**（F1/F2/F7，另建议 F8 + squashfs 断言）；**改 runbook**（F3/F4/F5/F6）。
2. `preflight` → 必须全 PASS（修 F1 后）。
3. `write-test`（可选再跑；只动 B 尾部块并恢复；当前已 PASS）。
4. `stage1-flag --reboot` → 等 60–90s → **先 web 后门开 telnet**（`curl -s 'http://192.168.1.13/telnet?enable=1&key=F01122334450'`）→ `postcheck --mode stock`（修 F2 后）→ 应仍 A（`root=/dev/mtdblock5`、`bootflag=0`、2024-04 内核；`kernel    0`）。
   - 确认 flagA=A、flagB=B：`sha256sum /dev/mtd1ro`=`28c910a5…`、`/dev/mtd2ro`=`40e51ca7…`。
   - 如想恢复双 A：`rollback`（此时 telnet 已开，原厂 A 有 `od`，可走 telnet 分支）——**注意 `rollback` 的 telnet 分支修改后须确认两条 sha**。
5. `stockB --reboot` → 等 60–90s → **web 后门开 telnet**（key 同）→ `postcheck --mode stock` 应见 `root=/dev/mtdblock9`、`bootflag=1`、`kernel    1 / rootfs    1`、`/proc/version` 含 `4.4.115 ... 2023`、Web 可开（并实测 web 后门返回 "Open telnet success!"）。
6. **`rollback --reboot`**（telnet 已开）→ 等 60–90s → **web 后门开 telnet** → `postcheck --mode stock` 确认回 A（`root=/dev/mtdblock5`、`bootflag=0`、2024-04 内核）；**并 `sha256sum /dev/mtd1ro /dev/mtd2ro` 均=`28c910a5…`**；此时 flagA=flagB=A、B 镜像仍 stock（`mtd7ro/mtd10ro`=`c3aa8d8f…`/`4709c3f2…`）。→ stockB 演练闭环。
7. 用户书面同意（§5）→ `flash --reboot` → 等 60–90s → `postcheck --mode openwrt`（**显式 openwrt**）→ 首启验收：
   - `cat /proc/cmdline`：`root=/dev/mtdblock9`、`bootflag=1`；`uname -a`/`/proc/version`：6.18.x；
   - `dmesg | grep -E 'tmpfs overlay|overlay|squashfs|mtd|nand'`：应见 `mount_root: no usable overlay filesystem found, using tmpfs overlay`，无致命错；
   - `mount`：`/` 为 `overlayfs`、`/tmp/root` tmpfs、`/tmp` tmpfs、`/rom` squashfs；`touch /etc/_w && rm /etc/_w` 成功（`/etc` 可写）；
   - `ip -br a`：br-lan 192.168.1.13；`cat /sys/class/net/*/address`：lan MAC（f0:11:22:33:44:50 / …51/52/53 视 DTS 而定）；
   - `cat /proc/mtd`：mtd9=RootfsB_Data（12 个 mtd）；`/dev/mtdblock1/2`、`/dev/mtd1ro/2ro` 存在；`sha256sum /dev/mtd1ro /dev/mtd2ro`=`40e51ca7…`；
   - `dmesg | grep -iE 'mt7530|eth|pcie|mt7915|nand'`、`ls /sys/class/ieee80211`（WiFi 为次优先）；
   - 远程回 A 只读预检：`dd if=/dev/mtd1ro bs=16 count=1 | hexdump -C` 应为 `0000…842a3990`（**hexdump，不是 od**）。
8. 如需回 A：`rollback`（SSH 分支，修 F7 后）或 OpenWrt 内手工 `wget flag-A.bin` + `dd` 两次 + `sync; reboot`；回 A 后再确认 mtd1ro/mtd2ro=`28c910a5…`。

---

## 5. 用户同意门禁措辞（建议写入 `flash_plan.md` §5.1，执行前由用户逐条书面确认）

> **上机操作知情同意（执行前必须取得用户明确书面确认；未确认不得执行 `stage1-flag --reboot` / `stockB --reboot` / `flash --reboot`）**
> 1. 本机 X3 **无串口**（未确认 UART 焊盘）、**无自动回退**（U-Boot 只按 flagA 选槽、不因启动失败切槽）、无 kexec/initramfs 预验证；新内核/根文件系统首次只能从 flash 启动。
> 2. **原厂 B 槽演练（stockB）同样有风险**：把 flagA 置 B 后，若原厂 B 起不来或网络/telnet/Web 不可用，设备将无法远程回 A，只能拆机 TTL 串口或 SPI-NAND 编程器（写回 `x3_dump/mtd7.bin`/`mtd10.bin` 等）。演练完成后立即 `rollback` 回 A。
> 3. **覆盖 B 槽（flash）后首启单点**：OpenWrt 方案 A 依赖首启 `tmpfs overlay`（fstools ramoverlay）；若该链路失败或网络未起（br-lan 192.168.1.13 不通/SSH 不可用），则**无网络→无法远程 rollback**，同样只能拆机 TTL/编程器/维修店。
> 4. 原厂 A 槽全程不写入（脚本每步以 mtd3ro/mtd6ro 复核 `e4df7f7d…`/`f9891045…`）；已备份 `x3_dump/`（`mtd7.bin`/`mtd10.bin` 等）为最终兜底；`x3_dump/mtd11.bin` 已过期不作恢复依据；不写 mtd11 之后/尾部 16MB。
> 5. 接受的操作范围：`__stockB_only__`（仅原厂 B 槽演练，做完即回 A） / `__flash__`（覆盖 B 槽刷 OpenWrt 6.18 M1）；确认时间窗口、供电稳定、无并发升级。
> 6. 已知限制：tmpfs overlay **重启不保留配置**；Wi-Fi 为 M1 次优先；M1 不含 WED/NPU/PPE offload。
> 用户确认：________________（姓名/时间） 范围：□ 仅 stockB 演练  □ flash 覆盖 B 槽

> 若用户只授权"原厂 B 槽演练"：做完 `stockB` 验证后必须立刻 `rollback` 回 A 并完成 §4 第 6 步；不得进入 `flash`。

---

## 6. 文档矛盾/过时清单（D）

| # | 位置 | 问题 | 建议 |
|---|---|---|---|
| D1 | `flash_plan.md` §2.1 步 8 / §7 | "`/overlay` 为 tmpfs；`/` 为 squashfs 只读"与 fstools 实际（`/`=overlay、`/overlay` 非挂载、tmpfs 在 `/tmp/root` 与 `/tmp`）不符 | 按 F4 改写 |
| D2 | `flash_plan.md` §2.0/§3/§7 | 重启后 telnet 关闭未写 | 按 F3 补 web 后门命令与"打不开 web=只能串口"分支 |
| D3 | `flash_plan.md` §6 | "镜像 total 0x438eac < 0x4E0000" 是旧/stock 值；新 `out/KernelB.pad` total=0x39f2b4、`out/RootfsB.pad` total=0x4026fa（仍 < 0x4E0000/0x1BE0000，结论不变） | 改成新值或注明"stock 实测时值；新镜像 total 更小" |
| D4 | `flash_plan.md` §2.1 步 5/6 | 写 flag 写的是 `dd bs=512 count=1`；脚本实际 `dd bs=131072`（无 count，短块 512B，效果相同）；`write_partition` 的 `blocks` 参数未用于 count | 统一文档/实现；或脚本加 `count` |
| D5 | `x3_flash.py` docstring | 漏 `write-test`、`stockB`；`rollback` 未说明"SSH 优先、失败回 telnet"；无 `--via` 参数（audit-3 建议项未采用，改为自动探测） | 更新 docstring/help |
| D6 | `flash_plan.md` §3/§7 | "OpenWrt 内回退 A" 未写"SSH 分支当前因 od 缺失失败/需用 hexdump；或改完整 512B 文件"；"华 SSH 不通"笔误 | 修 F7 后同步；改笔误 |
| D7 | `flash_plan.md` §5/§7 | 用户同意无签字栏；stockB 风险未进签字项 | 按 §5 措辞 |
| D8 | `boot_format.md:156/165` | "B 槽 telnet 后门/回写 flag 未知，需验证"——本轮静态证据已大幅增强（telnetd 同 sha、www/telnet 同命令、passwd.conf 同哈希、brmac 共享） | 更新为"静态高置信；待 stockB 实测"；仅 B 上 `serviceMgr`/`busybox`/`www/telnet` 二进制不同 |
| D9 | `RE_X3.md` §10 下一步 | 未核（时间限制）；按 audit-3 P1-10 应已过时（现以 flash_plan 为准） | 核后改为指向 flash_plan §7 |
| D10 | `port_build.md` §2.3/§4 | root 口令已注 `f1ber@dm!n334450` ✓；"mtd9 ... 只读；无 rootfs_data → tmpfs overlay" ✓；构建状态"待验证"等可能过时（构建已完成、out 已产） | 更新构建状态/产物说明（低） |
| D11 | `audit_3.md` P1-6 | `check_local_images` 未加 squashfs 压缩/块/bytes_used（当前值实测正确） | 补断言 |
| D12 | `flash_plan.md` §7 首启验收 | 缺"web 后门重开 telnet""回 A 后 mtd1ro/2ro 双 sha""/etc 可写""/dev/mtd1ro/2ro 存在" | 按 §4 补 |

---

## 7. 未核 / 无法在只读约束下验证项

1. **stock B 实机启动**：B 内核 4.4.115 2023 是否能起、B 的 br0/Web/后门/telnet 是否实际可用、B 下 `bootflag`/cmdline 实际输出、B 下 `rollback` telnet 分支实际执行（需上机；本轮仅静态高置信推断）。
2. **OpenWrt 首启**：ramoverlay 实际生效、dmesg 行、`/etc` 可写、br-lan/MAC/SSH key/`mtdXro`/`mtdblock1/2` 写、Wi-Fi probe、`mtd9` 等（需上机）。
3. **`flash` 整 5MiB/28MiB mtdblock 连续写** 的耗时/失败模式/断电/坏块（write-test 只验证 128K 尾部块）。
4. **`rollback` SSH 写入 OpenWrt mtdblock1/2**：mtdblock 的 RMW 行为从 6.18 源码分析成立；但 OpenWrt 下 `mtdblock1/2` 的页缓存/`/dev/mtd1ro` 实际读回未实测。
5. `postcheck --mode openwrt` 的 SSH 实际连通（stock A 上 22 端口关闭，无法预验）。
6. `RE_X3.md` §10、`boot_format.md:14/157` 等旧文档细节未逐一重核（按 audit-3 P1-10 已列过；本轮时间有限）。
7. `port_build.md` 之外的其他旧文档（如 `upgrade_format.md` 正文旧数字）未重核——它们已由 `flash_plan.md` 取代，执行以 `flash_plan.md`+本报告为准。

---

## 8. 附：本轮对 `x3_flash.py` 的最小修复参考（不代改，供实现者）

```python
# F1 preflight bootflag
chk('bootflag proc = kernel 0', bool(re.search(r'kernel\s+0\b', bf)) and bool(re.search(r'rootfs\s+0\b', bf)) and bool(re.search(r'app\s+0\b', bf)), ' '.join(bf.split()))

# F2 postcheck reachability（无 ICMP 权限也可用）
def ping():
    for port in (80, 23, 22):
        try:
            s = socket.create_connection(('192.168.1.13', port), timeout=2); s.close(); return True
        except OSError: pass
    return False

# F7 rollback SSH 读回：不用 od；两行都校验
sh_cmd = ("printf '<16B>' | dd of=/dev/mtdblock1 bs=512 count=1 conv=notrunc 2>/dev/null; sync; "
          "printf '<16B>' | dd of=/dev/mtdblock2 bs=512 count=1 conv=notrunc 2>/dev/null; sync; "
          "sha256sum /dev/mtd1ro /dev/mtd2ro; dd if=/dev/mtd1ro bs=16 count=1 2>/dev/null | hexdump -C; dd if=/dev/mtd2ro bs=16 count=1 2>/dev/null | hexdump -C; true")
# 校验：out 中 mtd1ro 行 sha == A 且 mtd2ro 行 sha == A（两条都要）
lines = {l.split()[1]: l.split()[0] for l in out.splitlines() if re.match(r'^[0-9a-f]{64}\s+/dev/mtd[12]ro$', l.strip())}
ok = lines.get('/dev/mtd1ro') == SHA_A_FLAG_FULL and lines.get('/dev/mtd2ro') == SHA_A_FLAG_FULL
```
（更稳的 512B 写法：`wget -q -O /tmp/flag-A.bin http://192.168.1.15:9010/flag-A.bin && dd if=/tmp/flag-A.bin of=/dev/mtdblock1 bs=512 count=1 conv=notrunc`，再 mtdblock2。）

---

**最终结论**：设备当前安全（原厂 A、flag 双 A、B stock）；`out/` 镜像与校验工具自洽；**但 stockB 演练/ flash 均需先关闭 F1（preflight 恒 FAIL）、F2（postcheck ping 恒 FAIL）、F7（OpenWrt rollback 的 od/异常/单 sha）、F3（重启后 telnet 需 web 后门重开）、F4（/overlay 判据错误）、F6（用户签字栏）**；F5/F8/D1–D12 建议同批处理。修复后：**stockB 可上机**；**flash 须 stockB 通过 + 用户书面同意（§5 措辞）**。
