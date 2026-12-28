"""Exercise the generated media with qemu-tb371fc QTest. No guest verdict."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import struct
import sys
import tempfile

from media import BLOCKS, MiB, create, devices


def sdcc(qemu, root, args):
    from storage_rig import StorageRig
    from test_sdcc2_media import select_card, read_sector

    with closing(StorageRig(qemu, root, extra_args=args)) as r:
        cmd = select_card(r)
        assert not r.h(0x24) & (1 << 19)
        with (root / "sd.raw").open("rb") as f:
            for offset in (0, 512, MiB):
                f.seek(offset)
                assert read_sector(r, cmd, offset) == f.read(512), offset
        assert cmd(24, MiB) & (1 << 26)
        assert read_sector(r, cmd, MiB)[82:90] == b"FAT32   "


def ufs(qemu, root, args):
    from storage_rig import StorageRig
    from test_ufs_migration import setup, io, flush, host_block

    def request(lun, cdb, size):
        status, rsp, buf = r.scsi(cdb, lun=lun, buffer_size=size)
        assert status == 0 and rsp[7] == 0, (lun, status, rsp[:52].hex())
        return buf

    # Use exactly the storage graph consumed by lab/capture.py --transport synthetic.
    with closing(StorageRig(qemu, root, extra_args=args, ufs=True)) as r:
        expected = {"sd": True, **{f"lun{i}": i != 0 for i in range(6)}}
        active = [d["inserted"] for d in r.monitor("query-block") if "inserted" in d]
        nodes = r.monitor("query-named-block-nodes")
        assert len(active) == len(expected) and len(nodes) == 2 * len(expected)
        for name, ro in expected.items():
            path = str((root / f"{name}.raw").resolve())
            assert any(d["node-name"] == name and d["drv"] == "raw" and d["ro"] is ro
                       and d["file"] == path for d in active), name
            assert any(n["drv"] == "file" and n["file"] == path and n["ro"] is ro for n in nodes), name
        setup(r)
        report = request(0, [0xa0, 0, 0, 0, 0, 0, 0, 0, 0, 64, 0, 0], 64)
        assert report[:4] == struct.pack(">I", 48) and report[9:56:8] == bytes(range(6))
        for lun, count in enumerate(BLOCKS):
            status, rsp, _ = r.scsi([0] * 6, lun=lun)
            if status == 0 and rsp[7] == 2:
                request(lun, [3, 0, 0, 0, 18, 0], 18)
            request(lun, [0] * 6, 0)
            cap = request(lun, [0x25] + [0] * 9, 8)
            assert struct.unpack(">II", cap) == (count - 1, 4096), (lun, cap.hex())
            for lba in (1, count - 1):
                data = request(lun, [0x28, 0, *struct.pack(">I", lba), 0, 0, 1, 0], 4096)
                assert data[:8] == b"EFI PART" and data == host_block(root / f"lun{lun}.raw", lba)
        assert io(r, MiB // 4096)[82:90] == b"FAT32   "
        # The unpartitioned gap on a fresh synthetic disk belongs to this test.
        pattern = bytes(range(256)) * 16
        io(r, 8, pattern)
        flush(r)
        assert io(r, 8) == pattern and host_block(root / "lun0.raw", 8) == pattern
        for lun in range(1, 6):
            # A rejected short PRDT or an unrelated SCSI failure must not pass.
            status, rsp, _ = r.scsi([0x2a, 0, 0, 0, 0, 8, 0, 0, 1, 0], lun=lun, write=pattern)
            assert status == 0 and rsp[7] == 2 and rsp[36] == 7 and rsp[46:48] == b"\x27\x00", (
                lun, status, rsp[:52].hex())
            assert request(lun, [0x28, 0, 0, 0, 0, 8, 0, 0, 1, 0], 4096) == bytes(4096)
            assert host_block(root / f"lun{lun}.raw", 8) == bytes(4096)
        assert io(r, 8) == pattern


def main():
    if not __debug__:
        raise SystemExit("Assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qemu", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True, help="corresponding QEMU source tree")
    options = parser.parse_args()
    sys.path.insert(0, str(options.source.resolve() / "tb371fc/tests"))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "media"
        create(root)
        args = devices(root, board_sd=True)
        try:
            sdcc(options.qemu.resolve(), root, args[:2])
            ufs(options.qemu.resolve(), root, args)
        finally:
            if (root / "qemu.stderr").exists():
                print((root / "qemu.stderr").read_text(), file=sys.stderr, end="")
    print(json.dumps({"machine": "tb371fc", "qtest": "passed", "windows_guest": "unverified"}))


if __name__ == "__main__":
    main()
