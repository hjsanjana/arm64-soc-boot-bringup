#!/usr/bin/env python3
"""Run the fault-injection suite and/or the boot-timing matrix.

  harness/run.py scenarios [--only NAME ...]   # exit 1 if any verdict is wrong
  harness/run.py matrix --reps 3
"""
import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bootmon                      # noqa: E402
from scenarios import SCENARIOS, Scenario, prepare, ROOT   # noqa: E402

ART = os.environ.get("OUT", os.path.join(ROOT, "out"))
RES = os.path.join(ROOT, "results")


def qemu_version():
    out = subprocess.run(["qemu-system-aarch64", "--version"], capture_output=True,
                         text=True).stdout
    return out.splitlines()[0]


def boot(sc, work, log, cpu="cortex-a57"):
    disk = prepare(sc, ART, work)
    cmd = bootmon.qemu_cmd(ART, disk, cpu=cpu, smp=sc.smp, mem=sc.mem,
                           net=sc.net, blk=sc.blk)
    res = bootmon.run(cmd, log, timeout=sc.timeout, silence=sc.silence)
    res["bootargs"] = sc.bootargs_used
    return res


def cmd_scenarios(args):
    logdir = os.path.join(RES, "logs")
    os.makedirs(logdir, exist_ok=True)
    rows, bad = [], 0
    todo = [s for s in SCENARIOS if not args.only or s.name in args.only]
    with tempfile.TemporaryDirectory() as tmp:
        for sc in todo:
            log = os.path.join(logdir, sc.name + ".log")
            r = boot(sc, os.path.join(tmp, sc.name), log)
            ok = r["cls"] == sc.expect
            bad += not ok
            r.update(name=sc.name, fault=sc.fault, expect=sc.expect, ok=ok)
            rows.append(r)
            print(f"{'ok  ' if ok else 'FAIL'} {sc.name:22s} expect {sc.expect:24s} "
                  f"got {r['cls']:24s} ({r['end']}, {r['wall']:.1f}s) | {r['evidence']}",
                  flush=True)
    json.dump(rows, open(os.path.join(RES, "scenarios.json"), "w"), indent=1)
    write_scenarios_md(rows)
    print(f"{len(rows) - bad}/{len(rows)} scenarios classified as expected")
    return 1 if bad else 0


def write_scenarios_md(rows):
    L = [f"Fault-injection suite on {qemu_version()}, QEMU virt, cortex-a57, "
         "2 CPUs, 1 GiB. Time = host seconds from QEMU start to the line that "
         "decided the verdict.", "",
         "| scenario | injected fault | expected | detected | stage | time (s) | evidence |",
         "|---|---|---|---|---|---:|---|"]
    for r in rows:
        mark = "" if r["ok"] else " **(MISMATCH)**"
        ev = r["evidence"].replace("|", "\\|")
        if len(ev) > 90:
            ev = ev[:87] + "..."
        t = f"{r['t_detect']:.1f}" if r["t_detect"] is not None else f"{r['wall']:.1f}*"
        L.append(f"| `{r['name']}` | {r['fault']} | {r['expect']} | {r['cls']}{mark} "
                 f"| {r['stage']} | {t} | `{ev}` |")
    L += ["", "\\* no deciding line: the verdict comes from the console going "
          "silent or the board stopping; time is the total run time."]
    open(os.path.join(RES, "scenarios.md"), "w").write("\n".join(L) + "\n")


PHASES = [("firmware", "QEMU start → U-Boot banner", None, "firmware"),
          ("load", "U-Boot → kernel handoff (script, load 2 files)", "firmware", "handoff"),
          ("kernel", "handoff → /init running", "handoff", "init"),
          ("checks", "/init → verdict (10 checks)", "init", "result"),
          ("total", "QEMU start → verdict", None, "result")]


def cmd_matrix(args):
    cpus = args.cpus.split(",")
    smps = [int(x) for x in args.smp.split(",")]
    runs = []
    with tempfile.TemporaryDirectory() as tmp:
        for cpu in cpus:
            for smp in smps:
                for rep in range(args.reps):
                    sc = Scenario("matrix", "none", "PASS", smp=smp)
                    log = os.path.join(tmp, f"{cpu}-{smp}-{rep}.log")
                    r = boot(sc, os.path.join(tmp, "w"), log, cpu=cpu)
                    guest = None
                    for line in open(log, errors="replace"):
                        if "BRINGUP: init started uptime=" in line:
                            guest = float(line.split("uptime=")[1].rstrip("s\r\n"))
                    r.update(cpu=cpu, smp=smp, rep=rep, guest_init_uptime=guest)
                    runs.append(r)
                    print(f"{cpu:12s} smp={smp} rep={rep} {r['cls']:10s} "
                          f"total={r['stage_t'].get('result', float('nan')):.2f}s "
                          f"guest_uptime@init={guest}", flush=True)
                    if r["cls"] != "PASS":
                        shutil.copy(log, os.path.join(RES, f"matrix-fail-{cpu}-{smp}-{rep}.log"))
    json.dump(runs, open(os.path.join(RES, "boot_timing.json"), "w"), indent=1)
    write_timing_md(runs, cpus, smps, args.reps)
    fails = sum(r["cls"] != "PASS" for r in runs)
    print(f"{len(runs) - fails}/{len(runs)} matrix boots passed all checks")
    return 1 if fails else 0


def phase(r, a, b):
    t = r["stage_t"]
    if b not in t or (a and a not in t):
        return None
    return t[b] - (t[a] if a else 0.0)


def write_timing_md(runs, cpus, smps, reps):
    med = lambda xs: statistics.median(xs) if xs else float("nan")
    L = [f"Boot timing on {qemu_version()} (TCG, i.e. emulated on the x86 CI "
         f"runner: these are emulation times, not silicon times). Median of "
         f"{reps} boots per row, host seconds.", "",
         "| CPU model | CPUs | passed | " + " | ".join(p[0] for p in PHASES) +
         " | kernel uptime at /init |",
         "|---|---:|---:|" + "---:|" * len(PHASES) + "---:|"]
    for cpu in cpus:
        for smp in smps:
            rs = [r for r in runs if r["cpu"] == cpu and r["smp"] == smp]
            ok = [r for r in rs if r["cls"] == "PASS"]
            cells = []
            for name, _, a, b in PHASES:
                xs = [v for v in (phase(r, a, b) for r in ok) if v is not None]
                cells.append(f"{med(xs):.2f}")
            gu = [r["guest_init_uptime"] for r in ok if r["guest_init_uptime"]]
            L.append(f"| {cpu} | {smp} | {len(ok)}/{len(rs)} | " + " | ".join(cells) +
                     f" | {med(gu):.2f} |")
    L += ["", "Phases: " + "; ".join(f"**{n}** = {d}" for n, d, _, _ in PHASES) + "."]
    open(os.path.join(RES, "boot_timing.md"), "w").write("\n".join(L) + "\n")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scenarios")
    s.add_argument("--only", nargs="*")
    m = sub.add_parser("matrix")
    m.add_argument("--cpus", default="cortex-a53,cortex-a57,cortex-a72,neoverse-n1,max")
    m.add_argument("--smp", default="1,4")
    m.add_argument("--reps", type=int, default=3)
    a = ap.parse_args()
    os.makedirs(RES, exist_ok=True)
    sys.exit(cmd_scenarios(a) if a.cmd == "scenarios" else cmd_matrix(a))


if __name__ == "__main__":
    main()
