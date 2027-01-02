# M3 X3 port — patch set / provenance (m3-port, 2026-12-31 00:20)

This directory is the auditable record of everything changed for the **M3 X3 fork build**
(`sirherobrine23/openwrt` `airoha` @ `ae8dff00c5` + `sirherobrine23/airoha_kernel` `airoha_all` @ `41736f19c6`,
Linux 6.18.64; mt76 `7e8c58b5`; OpenNPU v8.0.0 KITE firmware from the EX530v release).

| file | content |
|---|---|
| `m3-x3-fork-changes.patch` | `diff -ruN` of the fork openwrt tree vs pristine tarball: `target/linux/airoha/**` (DTS, config, image, boards, platform.sh, patch 100 doc), new `package/firmware/airoha-en7523-kite-npu-firmware-prebuilt/`, `package/boot/arm-trusted-firmware-airoha/Makefile` (ATF defaults disabled), `package/base-files/.m3-port`, top-level `files/etc/modules.conf`, `feeds.conf`, `version`. 18 file entries. |
| `kernel-git-90c10c1bc-TEXT_OFFSET-0x88000.patch` | `git show 90c10c1bc` of `m3-work/src/kernel-git` (the ONE kernel change needed for X3 boot: `arch/arm/Makefile` `textofs-$(CONFIG_ARCH_AIROHA) := 0x00088000`). |
| `m3-x3.config` | final `.config` after `make defconfig` (157 `CONFIG_PACKAGE_*` entries (149 installed packages; 3 ATF packages disabled)). |
| `m3-x3-config-seed` | the `.config` written by m3-port before `make defconfig`. |
| `prebuilt/en7523_kite_npu_{rv32,data}.bin` | the two OpenNPU v8.0.0 KITE binaries installed by the prebuilt package (37080 B / 104 B; sha256 in `out/npu-firmware-source.txt`). |
| `wifi-ap-only/` | WiFi AP+STA 双启修复：`etc-init.d-wpad`（hostapd + wpa_supplicant 双实例，root-in-ujail；M3e 起）与 `lib-netifd-wireless-mac80211.sh`（`supplicant.setup` 守卫）。**rootfs 必须包含这两个覆盖文件**（否则丢失 wpa_supplicant / STA）。 |
| `wifi-cal/` | **M3c WiFi performance fix**: X3 stock MT7916 EEPROM（**二进制不在本公开仓分发**，哈希与来源说明见 README）+ `mt76-npu-rx-module-param.patch` (`npu_rx` param, default 0; fixes AP-mode upload 26-31 → 340-460 Mbps) + README. |

## P0-2 (critical build-system finding): `patches-6.18/*` are NOT applied in the fork's git-kernel mode
- `include/kernel-defaults.mk:25-35`: when `CONFIG_KERNEL_GIT_CLONE_URI` is set, `Kernel/Prepare/Default`
  only untars the git archive; `$(Kernel/Patch)` is called **only** in the non-git branch (`:27-30`).
  There is no other `$(Kernel/Patch)` invocation (`grep -rn 'Kernel/Patch' include/` → only `kernel-defaults.mk:29`).
- The fork's kernel repo `airoha_all` **already contains** the changes of the 165 files in
  `target/linux/airoha/patches-6.18/` (checked: `8250_en7523.c` + `OF_EARLYCON_DECLARE`, thermal,
  `airoha_bmt.c`, `/net/dsa/user.c` `dsa_user_setup_ft_block`, `airoha_whnat_*`, `airoha_npu.c`
  `WLAN_FUNC_SET_WAIT_HWNAT_INIT`/`enum airoha_npu_wlan_chip`/`AIROHA_PPE_RX_GEM_NONE`, etc.);
  applying them again would conflict, so the correct model is: **kernel-git is the source of truth,
  patches-6.18 is unused in git-clone builds**.
- Consequence for X3: the new `TEXT_OFFSET=0x88000` change cannot be delivered via
  `patches-6.18/100-ARM-airoha-set-TEXT_OFFSET-0x88000.patch`; it is committed directly to the local
  kernel repo (`src/kernel-git`, branch `airoha_all`, commit `90c10c1bc`) and the build fetches that
  repo through `CONFIG_KERNEL_GIT_CLONE_URI="file:///…/m3-work/src/kernel-git"`.
  The `patches-6.18/100-…patch` file is kept as equivalent documentation for a tarball (non-git) build.
- `CONFIG_PHYS_OFFSET=0x80000000` is delivered via `target/linux/airoha/en7523/config-6.18` (target
  configs ARE honoured: `Kernel/Configure/Default` builds `.config.target` from them; verified in
  the built kernel `.config`). `loadaddr-en7523 := 0x80088000` is in `image/Makefile`.
- Result: `vmlinux` Entry/`_text`/`stext` = `0xc0088000`, `_stext` = `0xc0100000`; Image 14,778,816 B
  raw ARM32; `x3_verify_out.py` sees FIT load/entry = `0x80088000`.

## Other build-system workarounds (not X3 functionality, recorded for reproducibility)
- **`@` in the workspace path**: fork's generated `bin/autom4te` embeds the build path in a Perl
  double-quoted string; `<vol1>/workspace/...` makes Perl interpolate `workspace` and `autom4te` fails
  (`tools/autoconf`). Build is run in a private mount namespace with the tree bind-mounted at
  `/tmp/m3/openwrt` (`m3-work/build-ns.sh`); data still lives on <vol1>.
- **tar in user namespace**: `unshare -rm` maps us to uid 0; GNU tar restoring tarball owner uid 1000
  fails (`Cannot change ownership to uid 1000`). `build-ns.sh` passes
  `TAR="/usr/bin/tar --no-same-owner"` (`rules.mk` has `TAR:=tar`).
- **no `.git` in the tarball**: `scripts/getver.sh`/`rules.mk commitcount` fell back to a date-based
  `PKG_RELEASE` (`261230.41932`), which `apk mkpkg` rejects (`package/base-files` failed). Fix:
  `openwrt/version` = `ae8dff00` + a one-commit local git repo tracking only `version` and
  `package/base-files/.m3-port` → `REVISION=ae8dff00`, `base-files` version `1~ae8dff00` (valid;
  `/etc/openwrt_release` DISTRIB_REVISION=`ae8dff00`).
- **apk host race**: `package/base-files/compile` ran before `staging_dir/host/bin/apk` existed in the
  first failing pass; after apk/host was built it succeeds (no code issue).
- **ATF host build**: `arm-trusted-firmware-airoha` (DEFAULT:=y for en7523 bl1/bl2/bl31) is slow
  (git submodule dtc from git.kernel.org ~1-3 KB/s) and only writes `STAGING_DIR_IMAGE`; X3 keeps the
  vendor ATF/tcboot and never flashes ATF. The three `DEFAULT:=y` lines for `en7523-bl1/bl2/bl31` are
  commented out in `package/boot/arm-trusted-firmware-airoha/Makefile` (restore for other EN7523
  boards). Only `.config`/config.buildinfo differ; rootfs/manifest are unaffected.
- **`/etc/modules.conf`**: `ubox` owns this file (apk refuses a base-files overwrite:
  `ERROR: base-files-1~ae8dff00: trying to overwrite etc/modules.conf owned by ubox`). The X3
  `options mt7915e wed_enable=1` is therefore shipped via the top-level `files/` overlay
  (`openwrt/files/etc/modules.conf`), which `prepare_rootfs(…, $(TOPDIR)/files)` copies after apk
  install; `90-x3-wed` re-appends it on old overlays as a fallback. Rootfs check: `/etc/modules.conf`
  has `options mt7915e wed_enable=1`.
- **sysupgrade safety (P1-1)**: fork's `target/linux/airoha/en7523/base-files/lib/upgrade/platform.sh`
  had `leishen,sr3101fa` falling into the default `nand_do_upgrade`/`return 0`; patched so
  `platform_check_image()` returns **74** (broken, non-forceable → LuCI hides "Force upgrade") and
  `platform_do_upgrade()` returns 1 after printing a pointer to `x3_flash.py`. `leishen,sr3101fa` is
  not in the `fit_check_image`/`fit_do_upgrade` lists. Verified in the built rootfs
  (`/lib/upgrade/platform.sh`).
- **DTB `-@`**: fork target has `FEATURES` incl. `dt-overlay`, so `include/image.mk` passes `-@` to
  dtc; built `image-en7523-sr3101fa.dtb` is 27,631 B (with `__symbols__`; harmless, `CONFIG_OF_OVERLAY`
  not set). `x3_image_pack.py` computes `tclinux_info` from the actual DTB (27,631 B), not from the
  21,147 B no-`-@` test compile.
- **`iperf3` path**: OpenWrt's iperf3 installs `/usr/bin/iperf3` (not `/usr/sbin/iperf3`).
- **`/etc/config/network`**: not in rootfs; generated on first boot by `board.d`/`config_generate`
  (same as M2); `99_x3_setup` then sets 192.168.1.13/24 etc.
- **WiFi userspace**: `hostapd-mbedtls` + `wpa-supplicant-mbedtls` (as in the EX530v release) instead
  of `wpad-basic-mbedtls`; `/usr/sbin/wpad` is therefore absent by design.

## 2026-12-31 01:10 M3b 增量：`wifi-ap-only/`（WiFi AP 修复；M3a 首启 WiFi 不可用）
- `wifi-ap-only/etc-init.d-wpad` → 覆盖 `/etc/init.d/wpad`（只启 hostapd；jail+caps+no_new_privs 内以 root；wpa_supplicant 不启动）
- `wifi-ap-only/lib-netifd-wireless-mac80211.sh` → 覆盖 `/lib/netifd/wireless/mac80211.sh`（`supplicant.setup` 加 `length(supplicant_data)>0` 守卫）
- 详见 `wifi-ap-only/README.md`；已进 `openwrt/files/`（top-level overlay）并重打包 M3b（rootfs 14ce0b10… 5,467,494B；Image/dtb 不变；tclinux `…0x536d66`）。
- 安全边界：hostapd/wpa_supplicant 以 uid0 + caps(NET_ADMIN|NET_RAW|NET_BIND_SERVICE) + no_new_privs 运行（比 network 用户放宽；家用 AP 场景可接受）；M3e 起 `etc/init.d/wpad` 已升级为 hostapd+wpa_supplicant 双实例（见 `wifi-ap-only/README.md`），支持 STA/wwan 模式。


## M6 #4 说明（2027-01-02）
- `m3-x3-fork-changes.patch`：`99_x3_setup` 注释修正（OpenWrt LuCI admin 口令与原厂 Web 口令不同）；其余入口不变。
- `patches/rootfs/`（现行 rootfs 自定义脚本/配置）与 `patches/kernel/m6-kernel.patch` 分别见各自 README；`wifi-ap-only/etc-init.d-wpad` 已于 M3e 升级为 AP+STA 双启版并在 M6 #4 继续沿用。

## M3c addendum (2026-12-31, rebuild #2 11:05)
- Rootfs-only delta over M3b (kernel/DTB/FIT-kernel unchanged; KernelB differs only in `rlen` 0x536d66→0x5766ca, 3 bytes at 0x54..0x56): stock 4K EEPROM, patched `mt7915e.ko` (`npu_rx` param default 0, **0444 load-time only**; 1,140,796 B sha `acf62b82…`, unstripped), `modules.conf`/`90-x3-wed` = `wed_enable=1 npu_rx=0`, 5G ch36 HE160, new `authorized_keys`. **Modes**: files/dirs/symlinks 755 (as M3b), modules.conf/eeprom 644, authorized_keys 600 — first M3c build had all files 0700 because `cp -a` on host <vol1> loses modes (would break procd→ubusd as uid 81: clean-boot soft brick); caught by audit-m3c-image P0, rebuilt from `root-airoha` with explicit chmod. `m3-work/m3c-rootfs` = authoritative tree.
- Repack: `mksquashfs4` (OpenWrt image.mk args + `SOURCE_DATE_EPOCH=1798686300`; changed files mtime 11:05) → `root.squashfs 5,727,946 e7a19493…`; `x3_image_pack.py pack` (tpl stock mtd7/mtd10; M3b repack = 6/6 SAME determinism) → `out/`: KernelB `278cc2f7…`/pad `8a50f533…`, RootfsB `5177983c…`/pad `cf281bfd…`, root.squashfs `e7a19493…`, tclinux `0x436f58,0x6d5c,0x42fe87,0xcc,0x5766ca`; RootfsB total 0x576a3e/off_strings 0x57683c/data 0x5766ca; abs data end 0x2e76796 / total end 0x2e76a3e.
- **Flashed 2026-12-31 11:09**: clean first boot 33/33, second boot 33/33; tablet host-path WiFi 572.9–597.0/258.6–321.7 Mbps (`flash_exec_log.md §9`).
- Audit: `reports/audit_m3c_image.md` (round 1 NO-GO P0 modes → fixed → round 2 addendum), `audit_m3c_flash.md` (GO-with-notes → docs/rollback fixes → round 2), `audit_m3c_wifi.md` (GO-with-notes → claims/docs fixes → round 2); measurements `benchmark.md §8` + `reports/raw/`; acceptance `M3_acceptance.md §14`.
