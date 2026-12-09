#!/usr/bin/env bash
# Build the boot chain for QEMU "virt" (aarch64): U-Boot, Linux Image and a
# static BusyBox. Outputs go to out/. Safe to re-run: finished parts are skipped.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
source "$ROOT/versions.env"
OUT=${OUT:-$ROOT/out}
SRC=${SRC:-$ROOT/src}
JOBS=${JOBS:-$(nproc 2>/dev/null || echo 2)}
CROSS=${CROSS_COMPILE:-aarch64-linux-gnu-}
mkdir -p "$OUT" "$SRC/dl"

fetch() { # name url sha256 -> unpacked dir in $SRC/<name>
  local name=$1 url=$2 sha=$3
  local file="$SRC/dl/${url##*/}"
  [ -d "$SRC/$name" ] && return 0
  [ -f "$file" ] || curl -fL --retry 3 -o "$file" "$url"
  echo "$sha  $file" | sha256sum -c -
  mkdir -p "$SRC/$name.tmp" && tar xf "$file" -C "$SRC/$name.tmp" --strip-components=1
  mv "$SRC/$name.tmp" "$SRC/$name"
}

# ---- U-Boot ---------------------------------------------------------------
if [ ! -f "$OUT/u-boot.bin" ]; then
  fetch u-boot "$UBOOT_URL" "$UBOOT_SHA256"
  make -C "$SRC/u-boot" CROSS_COMPILE="$CROSS" qemu_arm64_defconfig
  make -C "$SRC/u-boot" CROSS_COMPILE="$CROSS" -j"$JOBS"
  cp "$SRC/u-boot/u-boot.bin" "$OUT/"
fi

# ---- Linux ----------------------------------------------------------------
if [ ! -f "$OUT/Image" ]; then
  fetch linux "$LINUX_URL" "$LINUX_SHA256"
  K="make -C $SRC/linux ARCH=arm64 CROSS_COMPILE=$CROSS"
  $K defconfig
  (cd "$SRC/linux" && ./scripts/kconfig/merge_config.sh -m .config "$ROOT/build/kernel.fragment")
  $K olddefconfig
  # every fragment option must have survived olddefconfig
  while IFS= read -r line; do
    case "$line" in CONFIG_*) grep -qx "$line" "$SRC/linux/.config" || { echo "kernel config lost: $line"; exit 1; } ;; esac
  done < "$ROOT/build/kernel.fragment"
  $K -j"$JOBS" Image
  cp "$SRC/linux/arch/arm64/boot/Image" "$OUT/"
  cp "$SRC/linux/.config" "$OUT/kernel.config"
  cc -O2 -o "$OUT/gen_init_cpio" "$SRC/linux/usr/gen_init_cpio.c"
fi

# ---- BusyBox (static) -----------------------------------------------------
if [ ! -d "$OUT/busybox-root" ]; then
  fetch busybox "$BUSYBOX_URL" "$BUSYBOX_SHA256"
  B="make -C $SRC/busybox CROSS_COMPILE=$CROSS"
  $B defconfig
  # static binary; tc does not build against current kernel headers (CBQ removed)
  sed -i -e 's/^# CONFIG_STATIC is not set/CONFIG_STATIC=y/' \
         -e 's/^CONFIG_TC=y/# CONFIG_TC is not set/' \
         -e 's/^CONFIG_FEATURE_TC_INGRESS=y/# CONFIG_FEATURE_TC_INGRESS is not set/' \
         "$SRC/busybox/.config"
  $B oldconfig < <(yes "") >/dev/null
  $B -j"$JOBS"
  $B CONFIG_PREFIX="$OUT/busybox-root" install >/dev/null
fi

file "$OUT/u-boot.bin" "$OUT/Image" "$OUT/busybox-root/bin/busybox"
ls -l "$OUT/u-boot.bin" "$OUT/Image" "$OUT/busybox-root/bin/busybox"
