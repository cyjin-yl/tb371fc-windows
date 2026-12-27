#!/usr/bin/env python3
"""Prepare private boot media from a licensed Windows 11 26H2 ARM64 ISO.

Use the Microsoft download page and its per-language SHA-256 table. This tool
never signs, patches or redistributes EFI images. A download does not confer
Windows VM use rights. Keep all inputs and outputs outside the repository.

ramdisk: 120 MiB FAT32, EFI loader and boot files only. No WinPE WIM fits.
ufs: 4Kn FAT32 volume including sources/boot.wim. Requires UFS-capable UEFI.
sd-snapshot: GPT SDCC2 with FAT32 ESP and boot.wim, disposable guest writes.
No volume contains install.wim or constitutes an installed system disk.
"""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile

from capture import digest, pinned


# Windows 11 26H2, https://www.microsoft.com/en-us/software-download/windows11arm64
ISO = {
    'en-US': '8992f2d2cfd2fa647e579e9eb31fc21f34da8333c29b6170fde17d2ed6623e9c',
    'zh-CN': 'cd573df724862300895d0f5d0836e663756d22cc4e964c752efdc05b4fc09e8b',
}
MIB = 1024 * 1024


def build(iso, locale, transport, output):
    pinned(iso, ISO[locale])
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp)
        files = work / 'files'
        members = ['efi', 'boot', 'bootmgr.efi']
        required = ['efi/boot/bootaa64.efi', 'efi/microsoft/boot/bcd', 'boot/boot.sdi']
        if transport != 'ramdisk':
            members.append('sources/boot.wim')
            required.append('sources/boot.wim')
        subprocess.run(['7z', 'x', '-ssc-', '-o' + str(files), str(iso.resolve()), *members],
                       check=True)
        pack(files, required, transport, work, output)
    print(digest(output), output)


def pack(files, required, transport, work, output):
    ufs = transport == 'ufs'
    sd = transport == 'sd-snapshot'
    paths = {p.relative_to(files).as_posix().lower(): p for p in files.rglob('*') if p.is_file()}
    for name in required:
        if name not in paths or not paths[name].stat().st_size:
            raise ValueError(f'missing ISO member: {name}')
    size = sum(p.stat().st_size for p in paths.values())
    if transport == 'ramdisk' and size > 110 * MIB:
        raise ValueError('boot files exceed the small TB371FC ramdisk budget')
    image = work / 'boot.fat'
    capacity = 120 if transport == 'ramdisk' else max(512, (size + MIB - 1) // MIB + 64)
    with image.open('xb') as stream:
        stream.truncate(capacity * MIB)
    subprocess.run(['mkfs.fat', '--invariant', '-F', '32', '-s', '1', '-S',
                     '4096' if ufs else '512', '-h', '2048' if sd else '0', str(image)], check=True)
    subprocess.run(['mcopy', '-s', '-i', str(image), *sorted(files.iterdir()), '::/'], check=True)
    for name in required:
        copy = work / 'readback'
        subprocess.run(['mcopy', '-i', str(image), '::/' + name, str(copy)], check=True)
        if digest(copy) != digest(paths[name]):
            raise ValueError(f'FAT readback mismatch: {name}')
        copy.unlink()
    if sd:
        card = work / 'sd.raw'
        with card.open('xb') as stream:
            stream.truncate((1 << (capacity + 1).bit_length()) * MIB)
        subprocess.run(['sgdisk', '-o', '-n', f'1:2048:+{capacity}M', '-t', '1:ef00', str(card)],
                       check=True)
        subprocess.run(['dd', 'if=' + str(image), 'of=' + str(card), 'bs=1M', 'seek=1',
                        'conv=sparse,notrunc', 'status=none'], check=True)
        image = card
    image.chmod(0o400)
    os.link(image, output)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument('iso', type=Path)
    cli.add_argument('--locale', choices=ISO, required=True)
    cli.add_argument('--transport', choices=('ramdisk', 'ufs', 'sd-snapshot'), required=True)
    cli.add_argument('--out', type=Path, required=True)
    args = cli.parse_args()
    os.umask(0o077)
    build(args.iso, args.locale, args.transport, args.out)
