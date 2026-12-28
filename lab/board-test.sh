#!/bin/bash
# Run against a private tb371fc-min --qemu --keys build and its TEST keys.
set -euo pipefail
umask 077
if [[ $# != 5 && ( $# != 6 || $6 != --gop ) ]]; then
    echo 'usage: bash board-test.sh QEMU FIRMWARE EDK2 TEST_KEYS NEW_OUTPUT [--gop]' >&2
    exit 2
fi
lab=$(cd "$(dirname "$0")" && pwd)
qemu=$(realpath "$1")
firmware=$(realpath "$2")
inc=$(realpath "$3/MdePkg/Include")
keys=$(realpath "$4")
mkdir -m 700 "$5"
cd "$5"
cc=(clang --target=aarch64-windows-msvc -std=c2x -ffreestanding -fshort-wchar -Wall -Werror
    -I"$inc" -I"$inc/AArch64" -c)
objects=(probe.obj)
if [[ ${6:-} == --gop ]]; then
    "${cc[@]}" "$lab/gop.c" -o gop.obj
    objects+=(gop.obj)
    cc+=(-DTB_CHECK_GOP)
fi
"${cc[@]}" "$lab/probe.c" -o probe.obj
lld-link /nodefaultlib /machine:arm64 /subsystem:efi_application /entry:Entry \
    /out:probe.efi "${objects[@]}"
sbsign --key "$keys/db.key" --cert "$keys/db.crt" --output signed.efi probe.efi
sbverify --cert "$keys/db.crt" signed.efi

PYTHONPATH="$lab" python3 -c '
from pathlib import Path
from prepare import pack
import shutil
for name, app, transport in (("signed", "signed.efi", "ramdisk"), ("unsigned", "probe.efi", "ramdisk"),
                       ("ufs", "signed.efi", "ufs")):
    work = Path(name + "-volume")
    tree = work / "files"
    entry = "efi/boot/bootaa64.efi"
    (tree / entry).parent.mkdir(parents=True)
    shutil.copyfile(app, tree / entry)
    pack(tree, [entry], transport, work, Path(name + ".fat"))
'
sha() { sha256sum "$1" | cut -d' ' -f1; }
fwsha=$(sha "$firmware")
run_capture() {
    python3 "$lab/capture.py" --qemu "$qemu" --firmware "$firmware" --firmware-sha256 "$fwsha" \
        --media "$1.fat" --media-sha256 "$2" --out "$3" --transport "$4" --seconds 5
}
if run_capture unsigned "$(sha signed.fat)" bad-digest ramdisk; then exit 1; fi
grep -q 'SHA-256 mismatch' bad-digest/capture.json
test ! -e bad-digest/qmp.jsonl
if python3 "$lab/prepare.py" signed.fat --locale en-US --transport ramdisk --out invalid.fat 2>bad-iso.log; then exit 1; fi
grep -q 'SHA-256 mismatch' bad-iso.log
test ! -e invalid.fat
if run_capture ufs "$(sha ufs.fat)" oversized ramdisk; then exit 1; fi
grep -q 'loader window' oversized/capture.json
run_capture signed "$(sha signed.fat)" accepted ramdisk
run_capture unsigned "$(sha unsigned.fat)" refused ramdisk
run_capture ufs "$(sha ufs.fat)" attached ufs
for log in accepted/uart.log refused/uart.log; do
    grep -Fq 'Secure Boot: on' "$log"
done
grep -Fq 'Starting BOOTAA64.EFI' accepted/uart.log
grep -Fq 'BOOTAA64.EFI came back: Success' accepted/uart.log
grep -Fq 'Refused: BOOTAA64.EFI is not signed' refused/uart.log
if grep -Fq 'Starting BOOTAA64.EFI' refused/uart.log; then exit 1; fi
if [[ $(sha accepted/frame-5.ppm) == $(sha refused/frame-5.ppm) ]]; then
    echo 'No visible difference between the two boots' >&2
    exit 1
fi
echo 'Board controls passed. No Windows guest tested.'
