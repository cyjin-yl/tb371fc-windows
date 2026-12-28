"""Create new private TB371FC disks. Never accepts an existing disk as output."""
import argparse
import errno
import json
import os
from pathlib import Path
import stat
import struct
import subprocess
import tempfile
import uuid
from zlib import crc32

MiB = 1 << 20
GiB = 1 << 30
BLOCKS = (30693376, 2048, 2048, 8192, 524288, 8192)
ESP = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
MSR = "e3c9e316-0b5c-4db8-817d-f92df00215ae"
DATA = "ebd0a0a2-b9e5-4433-87c0-68b6b72699c7"
HEADER = struct.Struct("<8sIIIIQQQQ16sQIII")
FAT_MAX = (1 << 32) - 1
PE_FILES = ("EFI/BOOT/BOOTAA64.EFI", "EFI/Microsoft/Boot/BCD", "Boot/boot.sdi",
            "sources/boot.wim")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def run(*args):
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL)


def write_gpt(disk, block, count, parts, disk_id):
    table = bytearray(128 * 128)
    n = len(table) // block
    last = count - 1
    previous = 1 + n
    for i, (kind, start, size, name) in enumerate(parts):
        end = start + size - 1
        require(previous < start <= end < last - n, "invalid GPT extent")
        struct.pack_into("<16s16sQQQ72s", table, i * 128, uuid.UUID(kind).bytes_le,
                         uuid.uuid4().bytes_le, start, end, 0, name.encode("utf-16le"))
        previous = end
    disk.truncate(count * block)
    disk.seek(446)
    disk.write(struct.pack("<B3sB3sII", 0, b"\0\2\0", 0xee, b"\xff" * 3, 1, last))
    disk.seek(510)
    disk.write(b"\x55\xaa")
    for here, other, entries in ((1, last, 2), (last, 1, last - n)):
        header = bytearray(HEADER.pack(b"EFI PART", 0x10000, HEADER.size, 0, 0,
                                      here, other, 2 + n, last - n - 1,
                                      disk_id.bytes_le, entries, 128, 128, crc32(table)))
        struct.pack_into("<I", header, 16, crc32(header))
        disk.seek(here * block)
        disk.write(header)
        disk.seek(entries * block)
        disk.write(table)


def check_disk(path, block, count, parts, disk_id):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and
            info.st_size == count * block, "expected isolated regular disk")
    with path.open("rb") as disk:
        mbr = disk.read(512)
        require(mbr[510:] == b"\x55\xaa" and mbr[450] == 0xee and
                struct.unpack_from("<II", mbr, 454) == (1, count - 1), "bad PMBR")
        last = count - 1
        n = 16384 // block
        tables = []
        for here, other, entries in ((1, last, 2), (last, 1, last - n)):
            disk.seek(here * block)
            raw = bytearray(disk.read(HEADER.size))
            h = HEADER.unpack(raw)
            struct.pack_into("<I", raw, 16, 0)
            require(h[:3] == (b"EFI PART", 65536, 92) and crc32(raw) == h[3] and
                    h[4:13] == (0, here, other, 2 + n, last - n - 1,
                                uuid.UUID(disk_id).bytes_le, entries, 128, 128), "bad GPT header")
            disk.seek(entries * block)
            tables.append(disk.read(16384))
            require(crc32(tables[-1]) == h[-1], "bad GPT table CRC")
        require(tables[0] == tables[1] and not any(tables[0][len(parts)*128:]),
                "unexpected GPT entries")
        for i, (kind, start, size, name) in enumerate(parts):
            row = struct.unpack_from("<16s16sQQQ72s", tables[0], i * 128)
            require(row[0] == uuid.UUID(kind).bytes_le and any(row[1]) and
                    row[2:5] == (start, start + size - 1, 0) and
                    row[5].decode("utf-16le").rstrip("\0") == name, "bad partition")
            if kind == MSR:
                continue
            disk.seek(start * block)
            bpb = disk.read(block)
            require(struct.unpack_from("<H", bpb, 11)[0] == block and
                    struct.unpack_from("<I", bpb, 28)[0] == start and
                    bpb[510:512] == b"\x55\xaa", "wrong filesystem sector geometry")
            if kind == ESP:
                require(bpb[82:90] == b"FAT32   " and
                        struct.unpack_from("<I", bpb, 32)[0] == size, "bad ESP")
            else:
                require(bpb[3:11] == b"NTFS    " and bpb[13] == 1 and
                        struct.unpack_from("<Q", bpb, 40)[0] == size - 1, "bad 4Kn NTFS")


def copy_sparse(source, disk, offset):
    with source.open("rb") as f:
        end = f.seek(0, os.SEEK_END)
        pos = 0
        while pos < end:
            try:
                start = f.seek(pos, os.SEEK_DATA)
            except OSError as exc:
                if exc.errno == errno.ENXIO:
                    break
                raise
            pos = f.seek(start, os.SEEK_HOLE)
            f.seek(start)
            disk.seek(offset + start)
            while f.tell() < pos:
                data = f.read(min(MiB, pos - f.tell()))
                require(data, "short filesystem read")
                disk.write(data)


def install_files(wim, tmp):
    require(wim.is_file() and wim.stat().st_size > 0, "invalid install.wim")
    if wim.stat().st_size <= FAT_MAX:
        run("wimlib-imagex", "verify", wim)
        return {"sources/install.wim": wim}
    run("wimlib-imagex", "split", wim, tmp / "install.swm", "3800", "--check")
    pieces = sorted(tmp.glob("install*.swm"))
    require(len(pieces) >= 2 and all(0 < p.stat().st_size <= FAT_MAX for p in pieces),
            "WIM resource exceeds FAT32 limit even after split")
    run("wimlib-imagex", "verify", tmp / "install.swm", f"--ref={tmp}/install?*.swm")
    return {"sources/" + p.name: p for p in pieces}


def boot_files(root):
    files = {}
    for item in root.rglob("*"):
        require(not item.is_symlink(), "symlink in WinPE tree")
        if item.is_dir():
            continue
        name = item.relative_to(root).as_posix()
        require(item.is_file() and item.stat().st_size <= FAT_MAX, "oversize or non-file in WinPE")
        key = name.lower()
        require(key not in files and not key.startswith("sources/install"),
                "duplicate name or install image in WinPE tree")
        files[key] = item
    for name in PE_FILES:
        require(name.lower() in files and files[name.lower()].stat().st_size, "missing " + name)
    with files[PE_FILES[0].lower()].open("rb") as f:
        require(f.read(2) == b"MZ", "bad EFI executable")
        f.seek(60)
        f.seek(struct.unpack("<I", f.read(4))[0])
        require(f.read(6) == b"PE\0\0\x64\xaa", "expected ARM64 EFI")
    run("wimlib-imagex", "verify", files["sources/boot.wim"])
    return files


def esp(tmp, block, size, files):
    image = tmp / f"fat{block}"
    # mkfs.fat rounds down to whole tracks. Both layouts align to 32 sectors.
    run("mkfs.fat", "-C", "-F", "32", "-g", "255/32", "-S", str(block), "-h", str(MiB // block),
        "-n", "TBSD" if block == 512 else "TBUFS", image, str(size // 1024))
    dirs = set()
    for name, src in files.items():
        for parent in reversed(Path(name).parents):
            if parent != Path(".") and parent not in dirs:
                run("mmd", "-i", image, "::/" + str(parent))
                dirs.add(parent)
        run("mcopy", "-i", image, src, "::/" + name)
    run("fsck.fat", "-n", image)
    return image


def layout(sd, esp_bytes):
    block = 512 if sd else 4096
    base = MiB // block
    parts = [(ESP, base, esp_bytes // block, "ESP")]
    if not sd:
        msr = base + esp_bytes // block
        win = msr + 16 * base
        parts.extend([(MSR, msr, 16 * base, "MSR"),
                      (DATA, win, BLOCKS[0] - base - win, "Windows")])
    return parts


def create(out, winpe=None, install=None):
    require(not install or winpe, "--install-wim requires --winpe")
    out.mkdir(mode=0o700)
    manifest = {"winpe_supplied": bool(winpe), "disks": {}}
    with tempfile.TemporaryDirectory(dir=out) as scratch:
        tmp = Path(scratch)
        files = boot_files(winpe) if winpe else {}
        ids = [uuid.uuid4() for _ in BLOCKS]
        marker = tmp / "tbdisks.txt"
        marker.write_text("\r\n".join(map(str, ids)) + "\r\n")
        require(not {"tbdisks.txt", "storufs.ps1"}.intersection(files), "reserved file")
        files.update({"tbdisks.txt": marker, "storufs.ps1": Path(__file__).with_name("storufs.ps1")})
        extra = install_files(install, tmp) if install else {}
        manifest["install_files"] = list(extra)
        for lun, count in enumerate((2 * GiB // 512, *BLOCKS), -1):
            sd = lun < 0
            name = "sd.raw" if sd else f"lun{lun}.raw"
            path = out / name
            block = 512 if sd else 4096
            payload = files if sd else files | extra
            needed = sum(f.stat().st_size for f in payload.values())
            capacity = max(GiB, ((needed + 256 * MiB + GiB - 1) // GiB) * GiB)
            if sd:
                capacity = 2 * GiB - 2 * MiB
            parts = layout(sd, capacity) if lun <= 0 else []
            disk_id = uuid.uuid4() if sd else ids[lun]
            with path.open("xb") as disk:
                write_gpt(disk, block, count, parts, disk_id)
                if parts:
                    copy_sparse(esp(tmp, block, capacity, payload), disk, MiB)
                if lun == 0:
                    _, start, sectors, _ = parts[-1]
                    ntfs = tmp / "win.ntfs"
                    with ntfs.open("xb") as f:
                        f.truncate(sectors * block)
                    run("mkntfs", "-F", "-f", "-s", "4096", "-c", "4096", "-p", str(start),
                        "-H", "255", "-S", "63", "-L", "TBWIN", ntfs)
                    run("ntfsfix", "-n", ntfs)
                    copy_sparse(ntfs, disk, start * block)
            path.chmod(0o600 if lun == 0 else 0o400)
            check_disk(path, block, count, parts, str(disk_id))
            if parts:
                for filename in payload:
                    run("mdir", "-i", f"{path}@@{MiB}", "::/" + filename)
            manifest["disks"][name] = {"guid": str(disk_id), "sectors": count, "block": block,
                                       "partitions": parts}
    (out / "media.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def devices(out, *, board_sd=False):
    """The lab attaches its own SD device. Guarded runs use sdcc2-drive=sd."""
    manifest = json.loads((out / "media.json").read_text())
    result = []
    ids = set()
    for lun, count in enumerate((2 * GiB // 512, *BLOCKS), -1):
        sd = lun < 0
        node = "sd" if sd else f"lun{lun}"
        path = out / (node + ".raw")
        entry = manifest["disks"][path.name]
        block = 512 if sd else 4096
        require((entry["block"], entry["sectors"]) == (block, count), "unexpected disk geometry")
        disk_id = uuid.UUID(entry["guid"])
        require(disk_id.int and disk_id not in ids, "missing or duplicate GPT disk identity")
        ids.add(disk_id)
        parts = []
        if sd:
            parts = layout(True, 2 * GiB - 2 * MiB)
        elif lun == 0:
            capacity = entry["partitions"][0][2] * block
            require(GiB <= capacity < (count * block - 18 * MiB) and capacity % GiB == 0,
                    "invalid UFS ESP size")
            parts = layout(False, capacity)
        require(entry["partitions"] == [list(part) for part in parts], "unexpected disk layout")
        check_disk(path, block, count, parts, entry["guid"])
        ro = lun != 0
        require(stat.S_IMODE(path.stat().st_mode) == (0o400 if ro else 0o600), "disk mode changed")
        drive = {"driver": "raw", "node-name": node, "read-only": ro,
                 "file": {"driver": "file", "filename": str(path.absolute()), "read-only": ro}}
        result.extend(["-blockdev", json.dumps(drive)])
        if not sd or not board_sd:
            dev = "sd-card,bus=sd-bus" if sd else f"ufs-lu,bus=ufs0,lun={lun}"
            result.extend(["-device", dev + ",drive=" + node])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--winpe", type=Path, help="private ARM64 WinPE tree without install files")
    parser.add_argument("--install-wim", type=Path, help="private installation image for UFS only")
    options = parser.parse_args()
    os.umask(0o077)
    create(options.out, options.winpe, options.install_wim)
    print(json.dumps(["-M", "tb371fc,sdcc2-reference=on,sdcc2-drive=sd,ufs-enabled=on",
                      *devices(options.out, board_sd=True)]))
