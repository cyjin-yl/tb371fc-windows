#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Run the EL0 rounding scan on the TCG-only TB371FC model."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import socket
from statistics import median
import struct
import subprocess as sp
import sys
import time

HERE = Path(__file__).resolve().parent


def islands(cli):
    lines = []
    for name, reg, width, word in (("scalar", "d0", 8, "0x1e684000"),
                                    ("packed", "q0", 16, "0x4e21e800")):
        result = json.loads(sp.check_output(
            [cli, "lower", "--target", "sm8250-kryo585", "--site-va", "0x1004",
             "--pool-va", "0x1018", "--pool-bytes", "4096"], input=word + "\n", text=True))
        plan = result["island"]
        words = plan["words"]
        if (result["word"] != word or plan["site_word"] != "0x14000005"
                or plan["island_va"] != "0x1018" or words[:-1] != result["lowering"]["words"]
                or not all(re.fullmatch("0x[0-9a-f]{8}", w) for w in words)
                or int(words[-1], 16) != 0x18000000 - (len(words) + 3)):
            raise ValueError(f"unexpected island layout for {word}")
        lines.append(f"scan {name}_aot, {reg}, {width}, {plan['site_word']}")
        lines.extend(f".inst {w}" for w in words)
    return "\n".join(lines) + "\n"


def build(args):
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    root = args.sosetta.resolve()
    git = ["git", "-C", root]
    revision = sp.check_output(git + ["rev-parse", "HEAD"], text=True).strip()
    if revision != "d9c8ac858798dca680e093fd08c8d81630021a0f" or sp.check_output(
            git + ["status", "--porcelain", "--untracked-files=no"]):
        raise ValueError("expected a clean Sosetta checkout at the documented revision")
    inc = root / "crates/sosetta-rt/include"
    (out / "islands.inc").write_text(islands(root / "target/release/sosetta"))
    cc = ["aarch64-linux-gnu-gcc", "-O2", "-ffreestanding", "-fno-pie", "-fno-stack-protector",
          "-Wall", "-Wextra", "-Werror", "-I", inc, "-I", out]
    sp.run(cc + ["-mgeneral-regs-only", "-c", HERE / "handler.c", "-o", out / "handler.o"], check=True)
    elf = out / "guest.elf"
    sp.run(cc + ["-nostdlib", "-static", "-no-pie", "-Wl,--build-id=none", "-Wl,-T",
                 args.board / "tb371fc/tests/mmio-timer/link.ld",
                 HERE / "guest.S", HERE / "scan.c", out / "handler.o", "-o", elf], check=True)
    return elf


def observe(args, elf, counted=False):
    from boot_smoke_gdb import GDB
    from model_only import validate_command

    nm = sp.check_output(["aarch64-linux-gnu-nm", "-n", elf], text=True)
    names = {p[2]: int(p[0], 16) for p in map(str.split, nm.splitlines()) if len(p) == 3}
    # TCG single-steps an entire guest code page containing a breakpoint.
    # Reject link layouts that would instrument either timed path.
    stops = {names[key] >> 12 for key in ("done", "failed")}
    timed = ("scalar_raw", "packed_raw", "scalar_aot", "packed_aot",
             "vectors", "sync_el0", "measure", "emulate")
    if len(stops) != 1 or any(names[key] >> 12 in stops for key in timed):
        raise ValueError("breakpoint page overlaps timed code")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    cmd = [str(args.qemu.resolve()), "-M", "tb371fc,ufs-enabled=off,counter-exact=on",
           "-accel", "tcg,thread=single", "-m", "128M", "-display", "none", "-serial", "none",
           "-monitor", "none", "-kernel", str(elf), "-no-reboot", "-S", "-gdb",
           f"tcp:127.0.0.1:{port},server=on,wait=off"]
    if counted:
        cmd.extend(["-icount", "shift=0,align=off,sleep=off"])
    validate_command(cmd)
    proc = sp.Popen(cmd, stdin=sp.DEVNULL)
    try:
        deadline = time.monotonic() + 15
        while proc.poll() is None and time.monotonic() < deadline:
            try:
                sock = socket.create_connection(("127.0.0.1", port), timeout=1)
                break
            except ConnectionRefusedError:
                time.sleep(0.025)
        else:
            raise RuntimeError("QEMU did not start")
        with sock:
            gdb = GDB(sock)
            gdb.request("qSupported:multiprocess+")
            for label in ("done", "failed"):
                if gdb.request(f"Z0,{names[label]:x},4") != "OK":
                    raise RuntimeError("TCG breakpoint unavailable")
            gdb.send("c")
            stop = gdb.receive(time.monotonic() + 45)
            thread = re.search("thread:([^;]+)", stop)
            if thread and gdb.request("Hg" + thread[1]) != "OK":
                raise RuntimeError("cannot select stopped CPU")

            def reg(n):
                return int.from_bytes(bytes.fromhex(gdb.request(f"p{n:x}")), "little")

            if not stop.startswith(("T05", "S05")) or reg(32) != names["done"] or reg(33) & 15:
                raise RuntimeError(f"EL0 scan failed at {reg(32):#x} pstate={reg(33):#x} x0={reg(0):#x}")

            def read(name, count):
                raw = gdb.request(f"m{names[name]:x},{8 * count:x}")
                return struct.unpack(f"<{count}Q", bytes.fromhex(raw))

            ticks = read("ticks", 28)
            if read("hz", 1) != (19200000,) or not all(ticks):
                raise RuntimeError("invalid board counter data")
            return [ticks[i:i+4] for i in range(0, len(ticks), 4)]
    finally:
        proc.terminate()
        try:
            proc.wait(5)
        except sp.TimeoutExpired:
            proc.kill()
            proc.wait()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("board", "qemu", "sosetta", "out"):
        p.add_argument("--" + name, type=Path, required=True)
    args = p.parse_args()
    sys.path.insert(0, str(args.board.resolve() / "tb371fc/scripts"))
    elf = build(args)
    rows = [pair for _ in range(3) for pair in observe(args, elf)]
    fixed = observe(args, elf, counted=True)
    columns = list(map(median, zip(*rows)))
    report = dict(hz=19200000, icount_ticks=fixed, ticks=rows, median=columns, scalar=columns[0] / columns[1],
                  packed=columns[2] / columns[3],
                  sha256={f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in (elf, args.qemu)})
    (args.out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(columns, report["scalar"], report["packed"])


if __name__ == "__main__":
    main()
