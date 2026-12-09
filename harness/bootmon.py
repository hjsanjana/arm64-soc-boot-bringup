"""Run one QEMU boot and watch the serial console.

Every console line is time-stamped on the host as it arrives. The run stops
when the board powers off, when a fatal fault signature appears (after a short
grace period to capture context), when U-Boot drops to its prompt, when the
console stays silent too long, or at the overall timeout.
"""
import os
import selectors
import subprocess
import time

from classify import STAGES, STAGE_INDEX, UBOOT_PROMPT, classify, first_fault, stage_of


def qemu_cmd(art, disk, cpu="cortex-a57", smp=2, mem=1024, net=True, blk=True,
             extra=()):
    cmd = ["qemu-system-aarch64", "-M", "virt", "-cpu", cpu, "-smp", str(smp),
           "-m", str(mem), "-display", "none", "-monitor", "none",
           "-serial", "stdio", "-no-reboot",
           "-bios", os.path.join(art, "u-boot.bin")]
    if blk:
        cmd += ["-drive", f"if=none,file={disk},format=raw,id=hd0",
                "-device", "virtio-blk-device,drive=hd0"]
    if net:
        cmd += ["-netdev", "user,id=n0", "-device", "virtio-net-device,netdev=n0"]
    else:
        cmd += ["-nic", "none"]
    return cmd + list(extra)


def run(cmd, log_path, timeout=240.0, silence=45.0, grace=1.5):
    t0 = time.monotonic()
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT)
    sel = selectors.DefaultSelector()
    sel.register(p.stdout, selectors.EVENT_READ)
    buf = b""
    lines, stamps = [], []          # console lines and host time of each
    stage_t = {}                    # first time each stage marker was seen
    last_rx = t0
    stop_at = None
    end = None
    raw = open(log_path, "wb")

    def take(line_bytes, now):
        line = line_bytes.decode("utf-8", "replace").rstrip("\r\n")
        lines.append(line)
        stamps.append(now - t0)
        s = stage_of(line.strip())
        if s and s not in stage_t:
            stage_t[s] = now - t0
        return line

    while True:
        now = time.monotonic()
        if stop_at and now >= stop_at:
            end = "stopped"; break
        if now - t0 > timeout:
            end = "timeout"; break
        if now - last_rx > silence:
            end = "timeout"; break
        events = sel.select(timeout=0.2)
        if not events:
            if p.poll() is not None:
                end = "exit"; break
            continue
        chunk = os.read(p.stdout.fileno(), 65536)
        now = time.monotonic()
        if not chunk:
            p.wait(); end = "exit"; break
        raw.write(chunk); raw.flush()
        last_rx = now
        buf += chunk
        while b"\n" in buf:
            ln, buf = buf.split(b"\n", 1)
            line = take(ln, now)
            f = first_fault(line)
            if f and not f[0].startswith("CHECK_FAILED") and stop_at is None:
                stop_at = now + grace
        if buf.endswith(UBOOT_PROMPT.encode()) and "firmware" in stage_t:
            take(buf, now); buf = b""
            end = "prompt"; break

    if buf:
        take(buf, time.monotonic())
    if p.poll() is None:
        p.kill()
        p.wait()
    raw.close()
    res = classify(lines, end)
    res.update(end=end, wall=round(time.monotonic() - t0, 3),
               stage_t={k: round(v, 3) for k, v in stage_t.items()},
               exit_code=p.returncode)
    # host time at which the deciding line arrived (time-to-detect)
    res["t_detect"] = None
    for line, t in zip(lines, stamps):
        if line.strip() == res["evidence"]:
            res["t_detect"] = round(t, 3)
            break
    return res
