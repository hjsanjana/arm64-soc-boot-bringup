Boot timing on QEMU emulator version 8.2.2 (Debian 1:8.2.2+ds-0ubuntu1.20) (TCG, i.e. emulated on the x86 CI runner: these are emulation times, not silicon times). Median of 3 boots per row, host seconds.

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

Phases: **firmware** = QEMU start → U-Boot banner; **load** = U-Boot → kernel handoff (script, load 2 files); **kernel** = handoff → /init running; **checks** = /init → verdict (10 checks); **total** = QEMU start → verdict.
