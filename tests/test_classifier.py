"""Classifier tests.

1. Each fault signature is matched on the exact message text from the pinned
   U-Boot 2024.10 / Linux 6.6 sources.
2. Every saved scenario log in results/logs/ (real QEMU runs) is re-classified
   offline and must give the class the scenario expects.
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "harness"))
from classify import classify   # noqa: E402

UB = ["U-Boot 2024.10 (Jan 01 2026 - 00:00:00 +0000)", "",
      "BRINGUP: u-boot script start dev=virtio 0:1"]
HANDOFF = UB + ["## Flattened Device Tree blob at 7ee7c4c0", "", "Starting kernel ...", ""]
KERNEL = HANDOFF + ["[    0.000000] Booting Linux on physical CPU 0x0000000000 [0x411fd070]"]
INIT = KERNEL + ["[    1.234567] Run /init as init process", "BRINGUP: init started uptime=1.30s"]

CASES = [
    (UB + ["BRINGUP: ERROR failed to load kernel Image"], "stopped", "KERNEL_NOT_FOUND"),
    (UB + ["Bad Linux ARM64 Image magic!"], "stopped", "KERNEL_IMAGE_INVALID"),
    (UB + ["## Loading init Ramdisk from Legacy Image at 48000000 ...",
           "   Verifying Checksum ... Bad Data CRC", "Ramdisk image is corrupt or invalid"],
     "stopped", "INITRD_CORRUPT"),
    (UB + ["ERROR: Did not find a cmdline Flattened Device Tree",
           "Could not find a valid device tree"], "stopped", "DTB_INVALID"),
    (KERNEL + ["[    1.2] Failed to execute /init (error -2)"], "stopped", "INIT_EXEC_FAILED"),
    (KERNEL + ["[    1.2] Kernel panic - not syncing: VFS: Unable to mount root fs on "
               "unknown-block(0,0)"], "stopped", "ROOTFS_MOUNT_FAILED"),
    (INIT + ["[    2.0] Kernel panic - not syncing: sysrq triggered crash"], "stopped",
     "KERNEL_PANIC"),
    (INIT + ["[    2.0] Unable to handle kernel NULL pointer dereference at virtual "
             "address 0000000000000000"], "stopped", "KERNEL_OOPS"),
    (INIT + ["BRINGUP: CHECK cpu_count PASS online=2 expected=2",
             "BRINGUP: CHECK virtio_net FAIL no eth0",
             "BRINGUP: RESULT FAIL passed=9 failed=1 uptime=3.0s"], "exit",
     "CHECK_FAILED:virtio_net"),
    (INIT + ["BRINGUP: CHECK cpu_count PASS online=2 expected=2",
             "BRINGUP: RESULT PASS passed=10 failed=0 uptime=3.0s"], "exit", "PASS"),
    ([], "timeout", "NO_CONSOLE_OUTPUT"),
    (UB[:1] + ["scanning bus for devices...", "=> "], "prompt", "BOOT_MEDIA_NOT_FOUND"),
    (HANDOFF, "exit", "SILENT_AFTER_HANDOFF"),
    (KERNEL, "timeout", "KERNEL_HANG"),
    (INIT, "timeout", "USERSPACE_HANG"),
]


@pytest.mark.parametrize("lines,end,expect", CASES,
                         ids=[c[2] + "-" + str(i) for i, c in enumerate(CASES)])
def test_signature(lines, end, expect):
    assert classify(lines, end)["cls"] == expect


def test_first_fault_wins():
    # a failed /init exec is reported even though a VFS panic follows it
    lines = KERNEL + ["Failed to execute /init (error -13)",
                      "Kernel panic - not syncing: VFS: Unable to mount root fs"]
    assert classify(lines, "stopped")["cls"] == "INIT_EXEC_FAILED"


def test_stage_never_goes_backwards():
    # U-Boot banner text inside a later kernel line must not reset the stage
    r = classify(INIT + ["echo U-Boot 2024.10 lookalike"], "timeout")
    assert r["last_stage"] == "init"


RUNS = os.path.join(ROOT, "results", "scenarios.json")


def saved_runs():
    if not os.path.exists(RUNS):
        return []
    return json.load(open(RUNS))


_RUNS = saved_runs()


@pytest.mark.parametrize("run", _RUNS, ids=[r["name"] for r in _RUNS])
def test_saved_qemu_logs(run):
    log = os.path.join(ROOT, "results", "logs", run["name"] + ".log")
    lines = open(log, errors="replace").read().replace("\r", "").split("\n")
    assert classify(lines, run["end"])["cls"] == run["expect"]
