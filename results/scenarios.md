Fault-injection suite on QEMU emulator version 8.2.2 (Debian 1:8.2.2+ds-0ubuntu1.20), QEMU virt, cortex-a57, 2 CPUs, 1 GiB. Time = host seconds from QEMU start to the line that decided the verdict.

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

\* no deciding line: the verdict comes from the console going silent or the board stopping; time is the total run time.
