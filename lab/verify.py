#!/usr/bin/env python3
"""Verify private 26H2 Arm64 media and extract inputs for storage/media.py.

Pass the db.cer from microsoft.sh. The output must be a new private directory.
The winpe/ tree uses Microsoft-signed CA 2023 files from boot.wim index 1.
Use winpe/ and sources/install.wim only after successful completion.
Authenticode here checks the Windows CA. The firmware enforces db and dbx.
"""

import argparse
import os
from pathlib import Path
import shutil
import struct
import tempfile
import subprocess
import xml.etree.ElementTree as ET

from capture import digest, pinned
from prepare import ISO

WINDOWS_CA = '076f1fea90ac29155ebf77c17682f75f1fdd1be196da302dc8461e350a9ae330'


def arm64(path):
    with path.open('rb') as stream:
        if stream.read(2) != b'MZ':
            raise ValueError(f'not a PE image: {path}')
        stream.seek(60)
        stream.seek(struct.unpack('<I', stream.read(4))[0])
        if stream.read(6) != b'PE\0\0\x64\xaa':
            raise ValueError(f'not ARM64: {path}')


def efi(path, ca):
    arm64(path)
    # sbverify alone can accept the legacy Microsoft loader with an unrelated
    # --cert. Require the actual leaf to chain to the pinned 2023 CA as well.
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        sig = Path(tmp) / 'signature.p7'
        subprocess.run(['sbattach', '--detach', sig, path], check=True)
        certs = subprocess.check_output(['openssl', 'pkcs7', '-inform', 'DER',
                                         '-in', sig, '-print_certs'])
        subprocess.run(['openssl', 'verify', '-partial_chain', '-trusted', ca],
                       input=certs, check=True)
    subprocess.run(['sbverify', '--cert', ca, path], check=True)
    print(path.name, 'ARM64', digest(path), flush=True)


def wim(path):
    data = subprocess.check_output(['wimlib-imagex', 'info', path, '--xml'])
    images = ET.fromstring(data).findall('IMAGE')
    if not images or any(i.findtext('WINDOWS/ARCH') != '12' for i in images):
        raise ValueError(f'expected only ARM64 WIM images: {path}')
    subprocess.run(['wimlib-imagex', 'verify', path], stdout=subprocess.DEVNULL, check=True)
    print(path.name, len(images), 'ARM64 images verified', flush=True)


def stage(tree, ca):
    # ARM64 file mapping from Microsoft secureboot_objects v1.7.2,
    # scripts/windows/Make2023BootableMedia.ps1. Never re-sign or patch an EFI.
    loader = tree / 'efi/boot/bootaa64.efi'
    arm64(loader)
    print('Original BOOTAA64 SHA256', digest(loader), flush=True)
    boot = tree / 'sources/boot.wim'
    dest = tree / 'efi/microsoft/boot'
    with tempfile.TemporaryDirectory(dir=tree.parent) as tmp:
        root = Path(tmp)
        subprocess.run(['wimlib-imagex', 'extract', boot, '1', '--dest-dir=' + tmp,
                        'Windows/Boot/EFI_EX', 'Windows/Boot/Fonts_EX',
                        'Windows/Boot/DVD_EX/EFI/en-US/efisys_EX.bin',
                        'Windows/Boot/EFI/boot.stl'], check=True)
        manager = root / 'EFI_EX/bootmgfw_EX.efi'
        efi(manager, ca)
        shutil.copyfile(manager, loader)
        other = root / 'EFI_EX/bootmgr_EX.efi'
        if other.exists():
            shutil.copyfile(other, tree / 'bootmgr.efi')
        shutil.copyfile(root / 'efisys_EX.bin', dest / 'efisys_ex.bin')
        shutil.copyfile(root / 'boot.stl', dest / 'boot.stl')
        for font in (root / 'Fonts_EX').glob('*_EX.ttf'):
            shutil.copyfile(font, dest / 'fonts' / font.name.replace('_EX.ttf', '.ttf'))
        pinned(loader, digest(manager))


def verify(iso, locale, cert, out):
    pinned(iso, ISO[locale])
    pinned(cert, WINDOWS_CA)
    out.mkdir(mode=0o700)
    ca = out / 'windows.pem'
    subprocess.run(['openssl', 'x509', '-inform', 'DER', '-in', cert, '-out', ca], check=True)
    tree = out / 'winpe'
    subprocess.run(['7z', 'x', '-ssc-', '-o' + str(tree), iso.resolve(), 'efi', 'boot',
                    'bootmgr.efi', 'sources/boot.wim', 'sources/install.wim'], check=True)
    install = out / 'sources' / 'install.wim'
    install.parent.mkdir()
    (tree / 'sources/install.wim').rename(install)
    wim(tree / 'sources/boot.wim')
    wim(install)
    stage(tree, ca)
    print(locale, ISO[locale], 'verified')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('iso', type=Path)
    cli.add_argument('--locale', choices=ISO, required=True)
    cli.add_argument('--cert', type=Path, required=True)
    cli.add_argument('--out', type=Path, required=True)
    args = cli.parse_args()
    os.umask(0o077)
    verify(args.iso, args.locale, args.cert, args.out)
