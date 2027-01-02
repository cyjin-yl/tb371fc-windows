#!/usr/bin/env python3
"""run599 acceptance launch: new A650 binary + fw599 firmware.

Modes:
  media     - 10 GiB installer.img on sdcc2 (ro) + UFS lun0-5 + USB HID; WinPE boot.
  installed - lun0 (rw, spliced Windows) + lun1-5 (ro) + USB HID; no sd.

Mirrors launch.py's proven argv (pe-boot for media, installed2 for installed) with
binary/kernel/paths swapped. Owns qmp.sock for the snapshot loop; qmpcli599.py
attaches to input.sock for key injection. Frames: sha256-deduped PPMs, capped.
"""
import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path("/tmp/win599-5c12bfa5")
QEMU = ROOT / "qemu/build-tb371fc/qemu-system-aarch64"
FW = ROOT / "fw2/out/uefi.kernel"
RUN = ROOT / "run599-oldbin"
MODE = sys.argv[1]
LIMIT = int(sys.argv[2]) if len(sys.argv) > 2 else 3600
assert MODE in ("media", "installed"), MODE
os.umask(0o077)
assert socket.gethostname() == "sg-jincy26-261230-54d06-default0-0", socket.gethostname()
FR = RUN / "frames"
FR.mkdir(mode=0o700, parents=True, exist_ok=True)
MAX_FRAMES = 250
COUNTERS = ["raster-draws", "raster-fragments", "raster-instructions", "raster-faults"]

board = ("tb371fc,boot-el=1,firmware-framebuffer=on,ufs-enabled=on,sdcc2-reference=on,"
         "spmi-profile=reference,usb-reference=on,mm8013-reference=on,"
         "tpm-reference=on,pcie-reference=on,qca6390=on" + (",sdcc2-drive=sd" if MODE == "media" else ""))

argv = [str(QEMU), "-no-user-config", "-nodefaults", "-M", board,
        "-accel", "tcg", "-m", "8192M", "-smp", "8",
        "-global", "qcom-adreno-a650.sp-backend=cpu",
        "-display", "none", "-monitor", "none", "-no-reboot", "-no-shutdown",
        "-serial", f"file:{RUN}/uart.log", "-serial", f"file:{RUN}/hs.log",
        "-kernel", str(FW),
        "-qmp", f"unix:{RUN}/qmp.sock,server=on,wait=on", "-S",
        "-qmp", f"unix:{RUN}/input.sock,server=on,wait=off"]

if MODE == "media":
    sd = RUN / "media/installer.img"
    argv += ["-blockdev", json.dumps({"driver": "raw", "node-name": "sd", "read-only": True,
             "file": {"driver": "file", "filename": str(sd), "read-only": True}}),
             "-device", "sd-card,bus=sd-bus,drive=sd"]
for lun in range(6):
    p = ROOT / f"disks/lun{lun}.raw"
    ro = lun != 0
    argv += ["-blockdev", json.dumps({"driver": "raw", "node-name": f"lun{lun}",
             "read-only": ro, "file": {"driver": "file", "filename": str(p),
             "read-only": ro}}),
             "-device", f"ufs-lu,bus=ufs0,lun={lun},drive=lun{lun}"]
argv += ["-device", "usb-hub,bus=usb-bus.0,port=1,id=labhub",
         "-device", "usb-kbd,bus=usb-bus.0,port=1.1,id=labkbd,usb_version=1",
         "-device", "usb-mouse,bus=usb-bus.0,port=1.2,id=labmouse,usb_version=1"]

(RUN / "argv.json").write_text(json.dumps(argv, indent=2) + "\n")

for stale in (RUN / "qmp.sock", RUN / "input.sock"):
    stale.unlink(missing_ok=True)

proc = subprocess.Popen(argv)


class Q:
    def __init__(self, path):
        for _ in range(600):
            try:
                self.s = socket.socket(socket.AF_UNIX)
                self.s.connect(str(path))
                break
            except (ConnectionRefusedError, ConnectionResetError, FileNotFoundError):
                self.s.close()
                time.sleep(0.5)
        else:
            raise SystemExit(f"cannot connect to {path}")
        self.f = self.s.makefile("rb")
        self.hello = json.loads(self.f.readline())
        self.n = 0
        self.ev = open(RUN / "events.jsonl", "a")
        self.cmd("qmp_capabilities")

    def cmd(self, name, **args):
        self.n += 1
        mid = self.n
        self.s.sendall(json.dumps({"execute": name, "arguments": args,
                                   "id": mid}).encode() + b"\n")
        while True:
            line = self.f.readline()
            if not line:
                raise SystemExit(f"qmp closed during {name}")
            msg = json.loads(line)
            if msg.get("id") == mid:
                return msg
            self.ev.write(json.dumps(msg) + "\n")


q = Q(RUN / "qmp.sock")
root = q.cmd("qom-list", path="/")["return"]
machine = q.cmd("qom-list", path="/machine")["return"]
(RUN / "qom-root.json").write_text(json.dumps([root, machine], indent=2) + "\n")
assert any("tb371fc" in str(e.get("name", "")) for e in root + machine), "tb371fc machine missing"

a650_path = None
for e in machine:
    if "adreno" in e["name"]:
        a650_path = "/machine/" + e["name"]
props = {}
if a650_path:
    for e in q.cmd("qom-list", path=a650_path)["return"]:
        n = e["name"]
        r = q.cmd("qom-get", path=a650_path, property=n)
        props[n] = r.get("return", r.get("error"))
(RUN / "a650-props.json").write_text(
    json.dumps({"path": a650_path, "props": props}, indent=2) + "\n")
print("a650:", a650_path, json.dumps(props), flush=True)
q.cmd("cont")

t0 = time.time()
last_sha = None
seq = 0
kept = []


def snapshot():
    global last_sha, seq
    tmp = RUN / "frames/tmp.ppm"
    r = q.cmd("screendump", filename=str(tmp))
    if "error" in r:
        return
    data = tmp.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    rec = {"t": round(time.time() - t0, 1), "sha": sha}
    if sha != last_sha:
        last_sha = sha
        seq += 1
        p = FR / f"{seq:04d}.ppm"
        tmp.rename(p)
        (FR / "last.ppm").write_bytes(data)
        kept.append(p)
        if len(kept) > MAX_FRAMES:
            kept.pop(0).unlink(missing_ok=True)
        rec["frame"] = p.name
    with open(RUN / "frames.jsonl", "a") as f:
        f.write(json.dumps(rec) + "\n")


i = 0
while time.time() - t0 < LIMIT:
    time.sleep(30)
    i += 1
    snapshot()
    if i % 4 == 0:
        bs = q.cmd("query-blockstats")
        with open(RUN / "blockstats.jsonl", "a") as f:
            f.write(json.dumps({"t": round(time.time() - t0, 1),
                                "blockstats": bs.get("return", bs.get("error"))}) + "\n")
    if i % 10 == 0:
        st = q.cmd("query-status")
        with open(RUN / "status.jsonl", "a") as f:
            f.write(json.dumps({"t": round(time.time() - t0, 1),
                                "status": st.get("return", st.get("error"))}) + "\n")
        if a650_path:
            c = {}
            for name in COUNTERS:
                r = q.cmd("qom-get", path=a650_path, property=name)
                c[name] = r.get("return", r.get("error"))
            with open(RUN / "a650-counters.jsonl", "a") as f:
                f.write(json.dumps({"t": round(time.time() - t0, 1), **c}) + "\n")

end = q.cmd("query-status")
(RUN / "end.json").write_text(json.dumps({"t": round(time.time() - t0, 1),
                                          "status": end.get("return"), "limit": LIMIT}) + "\n")
q.cmd("quit")
print("LAUNCH-DONE", flush=True)