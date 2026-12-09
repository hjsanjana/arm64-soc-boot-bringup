"""Fault-injection scenarios. Each one breaks exactly one thing in an
otherwise good boot and states which failure class the monitor must report."""
import os
import shutil
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

BOOTARGS = ("console=ttyAMA0 earlycon=pl011,0x9000000 rdinit=/init panic=0 "
            "bringup.cpus={smp} bringup.mem={mem}")
FDT_OK = "${fdtcontroladdr}"
FDT_BAD = "0x60000000"          # zero-filled RAM, not a device tree
ARM64_MAGIC_OFF = 0x38          # "ARM\x64" in the Image header


class Scenario:
    def __init__(self, name, fault, expect, smp=2, mem=1024, net=True, blk=True,
                 bootargs_extra="", bootargs=None, fdt=FDT_OK, files=None,
                 init_mode="755", init_shebang=None, timeout=240.0, silence=45.0):
        self.__dict__.update(locals())
        del self.__dict__["self"]


def _bad_magic(src, dst):
    shutil.copy(src, dst)
    with open(dst, "r+b") as f:
        f.seek(ARM64_MAGIC_OFF)
        f.write(b"\0\0\0\0")


def _flip_payload(src, dst):
    shutil.copy(src, dst)
    with open(dst, "r+b") as f:          # 64-byte legacy header, then data
        f.seek(64 + 4096)
        b = f.read(1)
        f.seek(64 + 4096)
        f.write(bytes([b[0] ^ 0xFF]))


SCENARIOS = [
    Scenario("baseline", "none", "PASS"),
    Scenario("kernel_missing", "Image left off the boot partition",
             "KERNEL_NOT_FOUND", files={"Image": None}),
    Scenario("kernel_bad_magic", "Image header magic zeroed",
             "KERNEL_IMAGE_INVALID", files={"Image": _bad_magic}),
    Scenario("initrd_corrupt", "one byte flipped inside uInitrd payload",
             "INITRD_CORRUPT", files={"uInitrd": _flip_payload}),
    Scenario("dtb_invalid", "booti pointed at RAM with no device tree",
             "DTB_INVALID", fdt=FDT_BAD),
    Scenario("init_not_executable", "/init packed with mode 0644",
             "INIT_EXEC_FAILED", init_mode="644"),
    Scenario("init_bad_interpreter", "/init starts with #!/bin/bash (not in the image)",
             "INIT_EXEC_FAILED", init_shebang="#!/bin/bash"),
    Scenario("wrong_console", "console=ttyAMA1 (no such UART), no earlycon",
             "SILENT_AFTER_HANDOFF",
             bootargs="console=ttyAMA1 rdinit=/init panic=0 bringup.cpus=2 bringup.mem=1024"),
    Scenario("kernel_panic", "init triggers a crash through sysrq",
             "KERNEL_PANIC", bootargs_extra="bringup.fault=panic"),
    Scenario("userspace_hang", "init blocks forever before its checks",
             "USERSPACE_HANG", bootargs_extra="bringup.fault=hang", silence=20.0),
    Scenario("cpu_bringup", "maxcpus=1 on a 2-CPU board (secondary never started)",
             "CHECK_FAILED:cpu_count", bootargs_extra="maxcpus=1"),
    Scenario("no_network", "virtio-net device removed",
             "CHECK_FAILED:virtio_net", net=False),
    Scenario("no_boot_disk", "virtio-blk device removed",
             "BOOT_MEDIA_NOT_FOUND", blk=False, timeout=150.0),
]


def sh(*cmd, **kw):
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, **kw)


def make_bootscr(work, bootargs, fdt):
    tmpl = open(os.path.join(ROOT, "boot", "boot.cmd.in")).read()
    cmd = os.path.join(work, "boot.cmd")
    open(cmd, "w").write(tmpl.replace("@BOOTARGS@", bootargs).replace("@FDT@", fdt))
    sh("mkimage", "-A", "arm64", "-O", "linux", "-T", "script", "-C", "none",
       "-n", "bringup", "-d", cmd, os.path.join(work, "boot.scr"))


def make_disk(work, files):
    """MBR disk, one FAT32 partition at 1 MiB holding the boot files."""
    fat, disk = os.path.join(work, "fat.img"), os.path.join(work, "disk.img")
    size_mib = 96
    for p in (fat, disk):
        if os.path.exists(p):
            os.remove(p)
    sh("mkfs.vfat", "-F", "32", "-n", "BOOT", "-C", fat, str(size_mib * 1024))
    for name, path in files.items():
        sh("mcopy", "-i", fat, path, "::" + name)
    with open(disk, "wb") as f:
        f.truncate((size_mib + 2) * 1024 * 1024)
    subprocess.run(["sfdisk", "-q", disk], input=b"label: dos\nstart=2048, type=c\n",
                   check=True, stdout=subprocess.DEVNULL)
    sh("dd", f"if={fat}", f"of={disk}", "bs=1M", "seek=1", "conv=notrunc",
       stderr=subprocess.DEVNULL)
    os.remove(fat)
    return disk


def prepare(sc, art, work):
    """Build the boot disk for one scenario. Returns the disk image path."""
    os.makedirs(work, exist_ok=True)
    if sc.bootargs is not None:
        bootargs = sc.bootargs
    else:
        bootargs = BOOTARGS.format(smp=sc.smp, mem=sc.mem)
        if sc.bootargs_extra:
            bootargs += " " + sc.bootargs_extra
    sc.bootargs_used = bootargs
    make_bootscr(work, bootargs, sc.fdt)
    initrd = os.path.join(art, "uInitrd")
    if sc.init_mode != "755" or sc.init_shebang:
        env = dict(os.environ, OUT=art, DEST=work, INIT_MODE=sc.init_mode)
        if sc.init_shebang:
            body = open(os.path.join(ROOT, "rootfs", "init")).read().split("\n", 1)[1]
            src = os.path.join(work, "init")
            open(src, "w").write(sc.init_shebang + "\n" + body)
            env["INIT_SRC"] = src
        sh(os.path.join(ROOT, "build", "mkinitramfs.sh"), env=env)
        initrd = os.path.join(work, "uInitrd")
    files = {"boot.scr": os.path.join(work, "boot.scr"),
             "Image": os.path.join(art, "Image"), "uInitrd": initrd}
    for name, how in (sc.files or {}).items():
        if how is None:
            del files[name]
        else:
            dst = os.path.join(work, name + ".faulty")
            how(files[name], dst)
            files[name] = dst
    return make_disk(work, files)
