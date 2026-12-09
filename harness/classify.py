"""Boot-log classifier.

Turns a serial console log into (verdict, failure class, stage, evidence).
It only reads the log text plus how the run ended ("exit", "timeout",
"stopped"), so it works on live runs and on saved logs alike.
"""
import re

# Progress markers, in boot order.
STAGES = [
    ("firmware",  re.compile(r"^U-Boot \d{4}\.\d{2}")),
    ("bootscript", re.compile(r"BRINGUP: u-boot script start")),
    ("handoff",   re.compile(r"Starting kernel \.\.\.")),
    ("kernel",    re.compile(r"Booting Linux on physical CPU")),
    ("init_exec", re.compile(r"Run /init as init process")),
    ("init",      re.compile(r"BRINGUP: init started")),
    ("result",    re.compile(r"BRINGUP: RESULT ")),
]
STAGE_INDEX = {name: i for i, (name, _) in enumerate(STAGES)}

# Fault signatures: the first one that matches in the log decides the class.
# Order matters only within one line.
FAULTS = [
    ("KERNEL_NOT_FOUND",     "bootloader", re.compile(r"BRINGUP: ERROR failed to load kernel Image")),
    ("INITRD_NOT_FOUND",     "bootloader", re.compile(r"BRINGUP: ERROR failed to load uInitrd")),
    ("KERNEL_IMAGE_INVALID", "bootloader", re.compile(r"Bad Linux ARM64 Image magic")),
    ("INITRD_CORRUPT",       "bootloader", re.compile(r"Bad Data CRC|Ramdisk image is corrupt")),
    ("DTB_INVALID",          "bootloader", re.compile(r"Did not find a cmdline Flattened Device Tree|Could not find a valid device tree")),
    ("INIT_EXEC_FAILED",     "kernel",     re.compile(r"Failed to execute /init|No working init found")),
    ("ROOTFS_MOUNT_FAILED",  "kernel",     re.compile(r"Kernel panic - not syncing: VFS: Unable to mount root")),
    ("KERNEL_OOPS",          "kernel",     re.compile(r"Internal error: Oops|Unable to handle kernel")),
    ("KERNEL_PANIC",         "kernel",     re.compile(r"Kernel panic - not syncing")),
    ("CHECK_FAILED",         "userspace",  re.compile(r"BRINGUP: CHECK (\S+) FAIL")),
]
PASS_RE = re.compile(r"BRINGUP: RESULT PASS")
UBOOT_PROMPT = "=> "

# What it means when the log just stops after a given stage.
STALL = {
    None:         ("NO_CONSOLE_OUTPUT", "firmware"),
    "firmware":   ("BOOT_MEDIA_NOT_FOUND", "bootloader"),
    "bootscript": ("BOOTLOADER_HANG", "bootloader"),
    "handoff":    ("SILENT_AFTER_HANDOFF", "kernel"),
    "kernel":     ("KERNEL_HANG", "kernel"),
    "init_exec":  ("INIT_HANG", "userspace"),
    "init":       ("USERSPACE_HANG", "userspace"),
    "result":     ("NO_POWEROFF", "userspace"),
}


def first_fault(line):
    """Return (class, stage, detail) if this line is a fault signature."""
    for cls, stage, rx in FAULTS:
        m = rx.search(line)
        if m:
            detail = m.group(1) if m.groups() else None
            return (f"{cls}:{detail}" if detail else cls), stage
    return None


def stage_of(line):
    for name, rx in STAGES:
        if rx.search(line):
            return name
    return None


def classify(lines, end):
    """lines: console lines in order. end: 'exit' | 'timeout' | 'stopped' | 'prompt'.

    Returns dict(verdict, cls, stage, last_stage, evidence)."""
    last = None
    for line in lines:
        s = stage_of(line.strip())
        if s and (last is None or STAGE_INDEX[s] >= STAGE_INDEX[last]):
            last = s
        f = first_fault(line)
        if f:
            return dict(verdict="FAIL", cls=f[0], stage=f[1], last_stage=last,
                        evidence=line.strip())
        if PASS_RE.search(line):
            return dict(verdict="PASS", cls="PASS", stage="-", last_stage="result",
                        evidence=line.strip())
    cls, stage = STALL[last]
    how = {"exit": "board powered off", "timeout": "console went silent",
           "prompt": "dropped to U-Boot prompt", "stopped": "run stopped"}[end]
    return dict(verdict="FAIL", cls=cls, stage=stage, last_stage=last,
                evidence=f"{how} after stage '{last or 'none'}'")
