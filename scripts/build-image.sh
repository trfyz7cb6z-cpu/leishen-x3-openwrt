#!/bin/bash
# build-image.sh — 一键：rootfs 目录 → root.squashfs → KernelB/RootfsB (.bin/.pad) → 校验
# 用法: build-image.sh --rootfs-dir <dir> --image <Image> --dtb <dtb> --tpl-kernel <mtd7.bin> --tpl-rootfs <mtd10.bin> --outdir <dir> [--mksquashfs4 <bin>]
# 依赖: mksquashfs4 (OpenWrt host bin), tools/x3_image_pack.py, tools/x3_verify_out.py
set -eo pipefail
W="$(cd "$(dirname "$0")/.." && pwd)"
ROOTFS=""; IMAGE=""; DTB=""; TPLK=""; TPLR=""; OUT=""; MK="mksquashfs4"
while [ $# -gt 0 ]; do case "$1" in
  --rootfs-dir) ROOTFS=$2; shift 2;; --image) IMAGE=$2; shift 2;; --dtb) DTB=$2; shift 2;;
  --tpl-kernel) TPLK=$2; shift 2;; --tpl-rootfs) TPLR=$2; shift 2;; --outdir) OUT=$2; shift 2;;
  --mksquashfs4) MK=$2; shift 2;; *) echo "unknown arg $1"; exit 2;; esac; done
[ -n "$ROOTFS" ] && [ -n "$IMAGE" ] && [ -n "$DTB" ] && [ -n "$TPLK" ] && [ -n "$TPLR" ] && [ -n "$OUT" ] || { echo "缺参数（见脚本头注释）"; exit 2; }
mkdir -p "$OUT"
SQ="$OUT/root.squashfs"
"$MK" "$ROOTFS" "$SQ" -nopad -noappend -root-owned -comp xz -Xpreset 9 -Xe -Xlc 0 -Xlp 2 -Xpb 2 -Xbcj arm -b 256k \
  -p '/dev d 755 0 0' -p '/dev/console c 600 0 0 5 1' -no-xattrs -block-readers 4 -small-readers 4 | tail -1
python3 "$W/tools/x3_image_pack.py" pack --image "$IMAGE" --dtb "$DTB" --squashfs "$SQ" \
  --tpl-kernel "$TPLK" --tpl-rootfs "$TPLR" --outdir "$OUT" | tail -4
python3 "$W/tools/x3_verify_out.py" --outdir "$OUT" --image "$IMAGE" --dtb "$DTB" | grep -E "five|RESULT"
echo "产物在 $OUT（KernelB.bin/.pad、RootfsB.bin/.pad、flag-*.bin、tclinux_info five 见上行）"
