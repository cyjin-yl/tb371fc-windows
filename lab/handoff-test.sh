#!/bin/bash
# For a clean, trusted firmware/build.sh build of d3e7780fe58e498c196919a43b07b39af9fb8e6e.
# First rebuild with WORK=$work bash "$work/mainline/uefi/build.sh" build --qemu --keys "$keys".
set -euo pipefail
umask 077
if [[ $# != 4 && ( $# != 5 || $5 != --synthetic ) ]]; then
    echo 'usage: bash handoff-test.sh QEMU WORK TEST_KEYS NEW_OUTPUT [--synthetic]' >&2
    exit 2
fi
lab=$(cd "$(dirname "$0")" && pwd)
qemu=$(realpath "$1")
work=$(realpath "$2")
keys=$(realpath "$3")
fw=$work/out/uefi.kernel
bash "$lab/board-test.sh" "$qemu" "$fw" "$work/edk2" "$keys" "$4"
cd "$4"
sbsign --key "$keys/db.key" --cert "$keys/db.crt" --output handoff.efi \
    "$work/Build/tb371fc-min/DEBUG_GCC5/AARCH64/TbHandoff.efi"
sbverify --cert "$keys/db.crt" handoff.efi
PYTHONPATH="$lab" python3 -c '
from pathlib import Path
from prepare import pack
import shutil
import tempfile
import sys
for name, app, transport in (("ram", "handoff.efi", "ramdisk"),
                             ("card", "handoff.efi", "sd"),
                             ("untrusted", "probe.efi", "sd")):
    if name == "card" and "--synthetic" in sys.argv:
        continue
    with tempfile.TemporaryDirectory(dir=".") as directory:
        work = Path(directory)
        tree = work / "files"
        entry = "efi/boot/bootaa64.efi"
        (tree / entry).parent.mkdir(parents=True)
        shutil.copyfile(app, tree / entry)
        pack(tree, [entry], transport, work, Path(name + ".raw"))
' "${@:5}"
sha() { sha256sum "$1" | cut -d' ' -f1; }
if [[ $# == 5 ]]; then
    # Populate the newly generated SD ESP before handing the protected
    # file to QEMU. No WinPE tree or operating system is supplied here.
    python3 -c 'from pathlib import Path; from storage.media import create; create(Path("disks"))'
    chmod 600 disks/sd.raw
    trap 'chmod 400 disks/sd.raw' EXIT
    mmd -i disks/sd.raw@@1048576 ::/EFI ::/EFI/BOOT
    mcopy -i disks/sd.raw@@1048576 handoff.efi ::/EFI/BOOT/BOOTAA64.EFI
    chmod 400 disks/sd.raw
    trap - EXIT
fi
for name in ram card untrusted; do
    transport=sd
    if [[ $name == ram ]]; then transport=ramdisk; fi
    media=$name.raw
    if [[ $name == card && $# == 5 ]]; then
        media=disks/sd.raw
        transport=synthetic
    fi
    python3 "$lab/capture.py" --qemu "$qemu" --firmware "$fw" --firmware-sha256 "$(sha "$fw")" \
        --media "$media" --media-sha256 "$(sha "$media")" --transport "$transport" \
        --seconds 5 --out "$name"
    grep -Fq 'Secure Boot: on' "$name/uart.log"
done
grep -Fq 'Refused: BOOTAA64.EFI is not signed' untrusted/uart.log
if grep -Fq 'Starting BOOTAA64.EFI' untrusted/uart.log; then exit 1; fi
grep -Fq '/SD(0x0)/HD(1,GPT,' card/uart.log
for name in ram card; do
    grep -Fq 'TB-PROBE ACPI SMBIOS3 GOP verified' "$name/uart.log"
    grep -Fq 'TB-PROBE ExitBootServices runtime variables verified' "$name/uart.log"
    grep -Fq '"guest-shutdown"' "$name/qmp.jsonl"
done
echo 'Firmware handoff controls passed. Windows and OS storage unverified.'
