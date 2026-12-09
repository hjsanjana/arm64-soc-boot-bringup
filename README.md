# arm64-soc-boot-bringup

[![ci](https://github.com/hjsanjana/arm64-soc-boot-bringup/actions/workflows/ci.yml/badge.svg)](https://github.com/hjsanjana/arm64-soc-boot-bringup/actions/workflows/ci.yml)

Automated ARM64 boot bring-up validation. CI builds a complete boot chain from
source (**U-Boot 2024.10 → Linux 6.6.63 → BusyBox initramfs**), boots it on
QEMU's `virt` AArch64 board, and runs 13 fault-injection scenarios. For each
one a console-log monitor has to say *what* failed and *where* in the boot, from
the serial output alone, the way a bring-up engineer reads a UART capture.

Everything here runs in GitHub Actions on Ubuntu 24.04. All numbers below come
from those runs (QEMU 8.2.2, GCC 13.3).

## What it shows

| | |
|---|---|
| **Boot chain** | U-Boot `qemu_arm64_defconfig`, Linux arm64 `defconfig` plus a small fragment (`build/kernel.fragment`), static BusyBox. All three tarballs are checked against pinned SHA-256 hashes before building. |
| **Platform checks** | PID 1 runs 10 checks and prints one `BRINGUP: CHECK <name> PASS/FAIL` line each: CPU count, PSCI, CPU offline/online through PSCI, memory, arch timer (and that it raises interrupts), GIC, PL031 RTC, virtio-blk (reads the MBR signature), virtio-net (DHCP lease) and a clean kernel log. |
| **Boot monitor** | `harness/bootmon.py` runs QEMU, time-stamps each console line, tracks the boot stage and stops on a fatal signature, a U-Boot prompt, silence or the overall timeout. |
| **Classifier** | `harness/classify.py` turns the log into a verdict, a failure class, the boot stage and the line that decided it. It is a pure function of the log text, so saved logs can be re-classified offline (`tests/`). |
| **Fault injection** | 13 scenarios, each breaking one thing and stating which class must be reported. CI fails if any verdict differs. |
| **Timing** | 5 CPU models × 1 and 4 CPUs × 3 boots, split into boot phases. |

## Boot flow

```mermaid
flowchart LR
    Q[QEMU virt<br/>-bios u-boot.bin] --> U[U-Boot<br/>flash @ 0x0]
    D[(virtio-blk<br/>MBR + FAT32<br/>boot.scr, Image, uInitrd)] --> U
    U -->|"boot.scr: load Image + uInitrd<br/>booti Image uInitrd dtb"| K[Linux 6.6.63<br/>arm64 defconfig]
    K -->|"rdinit=/init"| I["/init (BusyBox sh)<br/>10 checks"]
    I -->|"BRINGUP: RESULT"| P[poweroff -f<br/>PSCI SYSTEM_OFF]
    Q -.serial stdio.-> M[bootmon.py<br/>stage + timestamps]
    M --> C[classify.py<br/>verdict / class / stage]
```

U-Boot finds `boot.scr` on the virtio disk through its standard boot flow, loads
the kernel `Image` and a CRC-protected legacy ramdisk (`uInitrd`), and passes the
device tree that QEMU generated at the start of RAM (`${fdtcontroladdr}`). This
follows U-Boot's own [QEMU ARM documentation](https://docs.u-boot.org/en/v2024.10/board/emulation/qemu-arm.html).
The initramfs is packed with the kernel's `gen_init_cpio`, so it needs no root
access and `/dev/console` is created inside the archive.

Artifact sizes from the CI build: `Image` 41,802,240 bytes, `u-boot.bin`
1,099,824 bytes, BusyBox 2,171,544 bytes (static, aarch64), initramfs about
1.19 MB.

## Baseline boot (from `results/logs/baseline.log`)

```
U-Boot 2024.10 (Dec 09 2026 - 06:56:15 +0000)
Hit any key to stop autoboot:  2  1  0
BRINGUP: u-boot script start dev=virtio 0:1
Starting kernel ...
[    0.000000] Linux version 6.6.63 ... #1 SMP PREEMPT ...
[    0.588763] Run /init as init process
BRINGUP: init started uptime=0.63s
BRINGUP: CHECK cpu_count PASS online=2 expected=2
BRINGUP: CHECK psci PASS PSCIv1.1 detected
BRINGUP: CHECK cpu_hotplug PASS cpu1 off -> online=0, on -> online=0-1
BRINGUP: CHECK memory PASS MemTotal=907MiB of 1024MiB
BRINGUP: CHECK arch_timer PASS cp15 timer(s) running at 62.50MHz, irqs +36 in 1s
BRINGUP: CHECK gic PASS GIC-0 (GICv2m)
BRINGUP: CHECK rtc PASS rtc-pl031 9010000.pl031, date=2026-12-09T07:20:32Z
BRINGUP: CHECK virtio_blk PASS vda 98MiB, MBR signature 55aa
BRINGUP: CHECK virtio_net PASS eth0 52:54:00:12:34:56 dhcp=10.0.2.15/24
BRINGUP: CHECK kernel_log PASS no kernel warnings
BRINGUP: RESULT PASS passed=10 failed=0 uptime=2.22s
```

## Fault-injection results

13/13 scenarios were classified as expected.

| scenario | injected fault | expected | detected | stage | time (s) | evidence |
|---|---|---|---|---|---:|---|
| `baseline` | none | PASS | PASS | - | 4.8 | `BRINGUP: RESULT PASS passed=10 failed=0 uptime=2.22s` |
| `kernel_missing` | Image left off the boot partition | KERNEL_NOT_FOUND | KERNEL_NOT_FOUND | bootloader | 2.3 | `BRINGUP: ERROR failed to load kernel Image` |
| `kernel_bad_magic` | Image header magic zeroed | KERNEL_IMAGE_INVALID | KERNEL_IMAGE_INVALID | bootloader | 2.3 | `Bad Linux ARM64 Image magic!` |
| `initrd_corrupt` | one byte flipped inside uInitrd payload | INITRD_CORRUPT | INITRD_CORRUPT | bootloader | 2.3 | `Verifying Checksum ... Bad Data CRC` |
| `dtb_invalid` | booti pointed at RAM with no device tree | DTB_INVALID | DTB_INVALID | bootloader | 2.3 | `ERROR: Did not find a cmdline Flattened Device Tree` |
| `init_not_executable` | /init packed with mode 0644 | INIT_EXEC_FAILED | INIT_EXEC_FAILED | kernel | 3.1 | `[    0.576649] Failed to execute /init (error -13)` |
| `init_bad_interpreter` | /init starts with #!/bin/bash (not in the image) | INIT_EXEC_FAILED | INIT_EXEC_FAILED | kernel | 3.1 | `[    0.602177] Failed to execute /init (error -2)` |
| `wrong_console` | console=ttyAMA1 (no such UART), no earlycon | SILENT_AFTER_HANDOFF | SILENT_AFTER_HANDOFF | kernel | 4.7* | `board powered off after stage 'handoff'` |
| `kernel_panic` | init triggers a crash through sysrq | KERNEL_PANIC | KERNEL_PANIC | kernel | 3.2 | `[    0.689365] Kernel panic - not syncing: sysrq triggered crash` |
| `userspace_hang` | init blocks forever before its checks | USERSPACE_HANG | USERSPACE_HANG | userspace | 23.2* | `console went silent after stage 'init'` |
| `cpu_bringup` | maxcpus=1 on a 2-CPU board (secondary never started) | CHECK_FAILED:cpu_count | CHECK_FAILED:cpu_count | userspace | 3.2 | `BRINGUP: CHECK cpu_count FAIL online=1 expected=2` |
| `no_network` | virtio-net device removed | CHECK_FAILED:virtio_net | CHECK_FAILED:virtio_net | userspace | 4.5 | `BRINGUP: CHECK virtio_net FAIL no eth0` |
| `no_boot_disk` | virtio-blk device removed | BOOT_MEDIA_NOT_FOUND | BOOT_MEDIA_NOT_FOUND | bootloader | 2.3* | `dropped to U-Boot prompt after stage 'firmware'` |

`*` means there is no deciding line: the verdict comes from the console going
silent or the board stopping, and the time is the total run time.

The classifier is ordered: the **first** fault signature in the log decides.
That matters for `init_not_executable`: the kernel prints
`Failed to execute /init (error -13)` and then falls back to `/sbin/init`, so
the real fault is reported before the noise that follows.

## Boot timing

| CPU model | CPUs | passed | firmware | load | kernel | checks | total | kernel uptime at /init |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| cortex-a53 | 1 | 3/3 | 0.03 | 2.25 | 0.83 | 1.49 | 4.61 | 0.63 |
| cortex-a53 | 4 | 3/3 | 0.04 | 2.28 | 1.01 | 1.63 | 4.96 | 0.69 |
| cortex-a57 | 1 | 3/3 | 0.03 | 2.25 | 0.83 | 1.49 | 4.60 | 0.63 |
| cortex-a57 | 4 | 3/3 | 0.04 | 2.27 | 1.00 | 1.64 | 4.95 | 0.68 |
| cortex-a72 | 1 | 3/3 | 0.03 | 2.25 | 0.82 | 1.49 | 4.60 | 0.63 |
| cortex-a72 | 4 | 3/3 | 0.04 | 2.27 | 1.01 | 1.66 | 4.98 | 0.68 |
| neoverse-n1 | 1 | 3/3 | 0.03 | 2.26 | 0.89 | 1.47 | 4.64 | 0.68 |
| neoverse-n1 | 4 | 3/3 | 0.04 | 2.27 | 1.06 | 1.63 | 4.99 | 0.72 |
| max | 1 | 3/3 | 0.03 | 2.26 | 3.20 | 2.13 | 7.63 | 2.96 |
| max | 4 | 3/3 | 0.03 | 2.27 | 3.31 | 2.37 | 7.97 | 2.92 |

Phases: **firmware** = QEMU start → U-Boot banner; **load** = U-Boot → kernel
handoff (runs the script and loads both files); **kernel** = handoff → `/init`
running; **checks** = `/init` → verdict; **total** = QEMU start → verdict.

Read this table with care:

- These are **emulation** times (QEMU TCG on an x86 runner), not silicon times.
  They show relative behaviour and regressions, not how fast a real SoC boots.
- The **load** column is almost entirely U-Boot's 2-second autoboot countdown
  (`Hit any key to stop autoboot:  2  1  0`) plus reading the 41 MB kernel.
- Cortex-A53, A57, A72 and Neoverse-N1 time the same within noise: TCG emulates
  all of them at the same speed. Only `-cpu max` is slower (kernel phase about
  3.2-3.3 s against 0.8-1.1 s). I did not investigate why; it enables more
  architecture features than the named models.
- Four CPUs add roughly 0.2 s to the kernel phase and 0.15 s to the checks.

## Run it

Needs Ubuntu 24.04 (see the *Host packages* step in
[`ci.yml`](.github/workflows/ci.yml)): `gcc-aarch64-linux-gnu`,
`libc6-dev-arm64-cross`, `qemu-system-arm`, `u-boot-tools`, `mtools`,
`dosfstools`, `fdisk`, plus kernel/U-Boot build dependencies.

```bash
make build        # U-Boot, kernel, BusyBox -> out/   (~30 min on 4 cores, first time)
make scenarios    # 13 fault scenarios; exit 1 if any verdict is wrong
make matrix       # timing matrix
make test         # classifier unit tests (no QEMU needed)
```

`make test` runs anywhere with Python and pytest. It checks every fault
signature against the exact message text from the pinned U-Boot and Linux
sources, and re-classifies the 13 saved QEMU logs in `results/logs/`.

## CI

[`ci.yml`](.github/workflows/ci.yml): host packages → classifier tests → build
(cached; the cache is keyed on the pinned versions, build script and kernel
fragment) → pack initramfs → fault-injection suite → re-run the classifier on the
logs just captured → timing matrix → upload `results/` and the kernel config.

## Limits

- **Emulated board.** QEMU `virt` has no real clocks, regulators, DDR training
  or secure boot. This validates the *software* bring-up flow and the
  fault-detection method, not silicon.
- **Single GIC version.** The run used QEMU's default GICv2 (`GIC-0`, GICv2m).
  The check also accepts `GICv3`, but that was not run.
- **Log-only detection.** Classes come from message text. A kernel or U-Boot
  update that rewords a message needs the signatures updated, which is what the
  signature tests are for.
- **First failing check only.** When several checks fail, the verdict names the
  first one; the `BRINGUP: RESULT` line still carries the full failed count and
  the complete list is in the log.
- **U-Boot source hash.** The U-Boot tarball is GitHub's generated archive of tag
  `v2024.10`. GitHub does not promise those archives stay byte-identical forever,
  so a failing hash check there means "re-pin", not "tampered". The kernel hash is
  from kernel.org's `sha256sums.asc` and the BusyBox hash from busybox.net.
- **Timings vary.** Scenario verdicts are deterministic; timings are medians of
  3 boots on a shared runner and are not compared between runs.
- **Kernel config.** The full resolved config from the CI build is in
  [`results/kernel.config`](results/kernel.config).

## Layout

```
build/        build.sh (U-Boot, Linux, BusyBox), mkinitramfs.sh, kernel.fragment
boot/         boot.cmd.in, the U-Boot script template
rootfs/       init (the 10 checks) and the udhcpc hook
harness/      bootmon.py, classify.py, scenarios.py, run.py
tests/        classifier tests (signatures + saved real logs)
results/      scenarios.md, boot_timing.md, JSON, logs/, kernel.config
versions.env  pinned sources and SHA-256 hashes
```

## References

- U-Boot, [QEMU ARM board documentation](https://docs.u-boot.org/en/v2024.10/board/emulation/qemu-arm.html)
- Linux, [booting AArch64 Linux](https://docs.kernel.org/arch/arm64/booting.html) (Image header, `booti`)
- Arm, Power State Coordination Interface (PSCI) specification
- QEMU, [`virt` board](https://www.qemu.org/docs/master/system/arm/virt.html)

MIT licensed.
