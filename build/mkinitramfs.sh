#!/usr/bin/env bash
# Pack busybox + rootfs/ into a gzip newc initramfs with the kernel's
# gen_init_cpio (root-owned entries and /dev/console without needing root),
# then wrap it as a U-Boot legacy ramdisk (uInitrd, CRC-checked by U-Boot).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=${OUT:-$ROOT/out}
DEST=${DEST:-$OUT}       # where to write (scenarios repack into their own dir)
INIT_MODE=${INIT_MODE:-755}
INIT_SRC=${INIT_SRC:-$ROOT/rootfs/init}
mkdir -p "$DEST"
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
cp -a "$OUT/busybox-root/." "$STAGE/"
cp -a "$ROOT/rootfs/." "$STAGE/"
cp "$INIT_SRC" "$STAGE/init"
chmod 755 "$STAGE/etc/udhcpc.script"
chmod "$INIT_MODE" "$STAGE/init"
{
  echo "dir /dev 0755 0 0"
  echo "nod /dev/console 0600 0 0 c 5 1"
  for d in proc sys tmp; do echo "dir /$d 0755 0 0"; done
  (cd "$STAGE" && find . -mindepth 1 | LC_ALL=C sort) | while read -r p; do
    p=${p#.}; f="$STAGE$p"
    if [ -L "$f" ]; then echo "slink $p $(readlink "$f") 0777 0 0"
    elif [ -d "$f" ]; then echo "dir $p $(stat -c %a "$f") 0 0"
    else echo "file $p $f $(stat -c %a "$f") 0 0"; fi
  done
} > "$DEST/initramfs.list"
"$OUT/gen_init_cpio" "$DEST/initramfs.list" | gzip -9n > "$DEST/initramfs.cpio.gz"
mkimage -A arm64 -O linux -T ramdisk -C none -n bringup-initramfs \
        -d "$DEST/initramfs.cpio.gz" "$DEST/uInitrd" >/dev/null
ls -l "$DEST/initramfs.cpio.gz" "$DEST/uInitrd"
