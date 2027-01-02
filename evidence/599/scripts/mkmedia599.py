#!/usr/bin/env python3
"""Build the run599 full-payload installer media: WinPE tree + split install SWM
on a fresh 10 GiB SD image.

Geometry mirrors storage/media.create() for the sd (block=512):
  PMBR@LBA0, GPT headers LBA 1/last, entries LBA 2/last-32, ESP starts at LBA 2048.
mkfs.fat rounds the image up to whole tracks and writes the ROUNDED total into
BPB[32] (and hidden=2048 into BPB[28]); check_disk enforces BPB[32] == partition
sectors and BPB[28] == partition start, so the ESP partition is sized to the
mkfs output measured after creation, not to the requested size.
"""
import hashlib
import json
import os
import socket
import struct
import subprocess
import sys
import uuid
from pathlib import Path

ROOT = Path("/tmp/win599-5c12bfa5")
os.environ["PATH"] = f"{ROOT}/bin:" + os.environ["PATH"]
sys.path.insert(0, str(ROOT / "win599-windows"))
from storage.media import (BLOCKS, ESP, FAT_MAX, MiB, PE_FILES,  # noqa: E402
                           check_disk, copy_sparse, write_gpt)

STAGE = ROOT / "stage"
MEDIA = ROOT / "run599" / "media"
OUT = MEDIA / "installer.img"
BLOCK = 512
CAP = 10 << 30                       # 10 GiB usable
ESP_REQUEST_KIB = (CAP - 2 * MiB) // 1024
COUNT = CAP // BLOCK + 4096          # 2 MiB zero tail after ESP, mirrors create()

os.umask(0o077)
assert socket.gethostname() == "sg-jincy26-261230-54d06-default0-0", socket.gethostname()
MEDIA.mkdir(mode=0o700, parents=True, exist_ok=True)
OUT.unlink(missing_ok=True)
(MEDIA / "media.json").unlink(missing_ok=True)

# --- payload: WinPE tree from stage/, split install SWM pieces ---
files, extra = {}, {}
for item in sorted(STAGE.rglob("*")):
    assert not item.is_symlink(), f"symlink in WinPE tree: {item}"
    if item.is_dir():
        continue
    assert item.is_file() and item.stat().st_size <= FAT_MAX, f"oversize or non-file: {item}"
    key = item.relative_to(STAGE).as_posix().lower()
    assert key not in files and key not in extra, f"duplicate name: {key}"
    (extra if key.startswith("sources/install") else files)[key] = item
for name in PE_FILES:
    assert name.lower() in files and files[name.lower()].stat().st_size, "missing " + name
for reserved in ("tbdisks.txt", "storufs.ps1"):
    assert reserved not in files, "reserved file"
with files[PE_FILES[0].lower()].open("rb") as f:
    assert f.read(2) == b"MZ", "bad EFI executable"
    f.seek(60)
    f.seek(struct.unpack("<I", f.read(4))[0])
    assert f.read(6) == b"PE\0\0\x64\xaa", "expected ARM64 EFI"
assert set(extra) == {"sources/install.swm", "sources/install2.swm"}, sorted(extra)
print(f"payload: {len(files)} winpe files + {len(extra)} install pieces", flush=True)
subprocess.run(["wimlib-imagex", "verify", files["sources/boot.wim"]],
               check=True, stdout=subprocess.DEVNULL)
print("boot.wim verify OK", flush=True)

# --- FAT32 ESP at mkfs's actual (track-rounded) size ---
fat = MEDIA / "fat512"
fat.unlink(missing_ok=True)
subprocess.run(["mkfs.fat", "-C", "-F", "32", "-g", "255/32", "-S", str(BLOCK),
                "-h", str(MiB // BLOCK), "-n", "TBSD", str(fat), str(ESP_REQUEST_KIB)],
               check=True, stdout=subprocess.DEVNULL)
esp_bytes = fat.stat().st_size
assert esp_bytes % BLOCK == 0, "mkfs output not sector aligned"
esp_sectors = esp_bytes // BLOCK
print(f"mkfs actual: {esp_bytes} bytes = {esp_sectors} sectors "
      f"(requested {ESP_REQUEST_KIB * 2})", flush=True)

payload = files | extra
dirs = set()
for name, src in payload.items():
    for parent in reversed(Path(name).parents):
        if parent != Path(".") and parent not in dirs:
            subprocess.run(["mmd", "-i", str(fat), "::/" + str(parent)],
                           check=True, stdout=subprocess.DEVNULL)
            dirs.add(parent)
    subprocess.run(["mcopy", "-i", str(fat), str(src), "::/" + name],
                   check=True, stdout=subprocess.DEVNULL)
    print("copied", name, flush=True)
subprocess.run(["fsck.fat", "-n", str(fat)], check=True)
print("fsck OK", flush=True)

# --- GPT disk + sparse copy of the ESP image at MiB ---
parts = [(ESP, MiB // BLOCK, esp_sectors, "ESP")]
disk_id = uuid.uuid4()
with OUT.open("xb") as disk:
    write_gpt(disk, BLOCK, COUNT, parts, disk_id)
    copy_sparse(fat, disk, MiB)
check_disk(OUT, BLOCK, COUNT, parts, str(disk_id))
print("check_disk OK", flush=True)

# --- mdir round-trip of every payload file ---
for name in payload:
    subprocess.run(["mdir", "-i", f"{OUT}@@{MiB}", "::/" + name],
                   check=True, stdout=subprocess.DEVNULL)
print("mdir round-trip OK", flush=True)

OUT.chmod(0o400)
size = OUT.stat().st_size
(MEDIA / "media.json").write_text(json.dumps({
    "guid": str(disk_id), "sectors": COUNT, "block": BLOCK,
    "partitions": [[k, s, n, name] for k, s, n, name in parts],
    "files": sorted(payload), "size": size,
}, indent=2) + "\n")
print(f"MEDIA-OK {OUT} {size} bytes sha256={hashlib.sha256(OUT.read_bytes()).hexdigest()}",
      flush=True)