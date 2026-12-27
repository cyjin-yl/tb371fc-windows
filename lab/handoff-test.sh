#!/bin/bash
# For a clean, trusted firmware/build.sh build of d3e7780fe58e498c196919a43b07b39af9fb8e6e.
# First rebuild with WORK=$work bash "$work/mainline/uefi/build.sh" build --qemu --keys "$keys".
set -euo pipefail
umask 077
if [[ $# != 4 ]]; then
    echo 'usage: bash handoff-test.sh QEMU WORK TEST_KEYS NEW_OUTPUT' >&2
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
for name, app, transport in (("ram", "handoff.efi", "ramdisk"),
                             ("card", "handoff.efi", "sd-snapshot"),
                             ("untrusted", "probe.efi", "sd-snapshot")):
    with tempfile.TemporaryDirectory(dir=".") as directory:
        work = Path(directory)
        tree = work / "files"
        entry = "efi/boot/bootaa64.efi"
        (tree / entry).parent.mkdir(parents=True)
        shutil.copyfile(app, tree / entry)
        pack(tree, [entry], transport, work, Path(name + ".raw"))
'
sha() { sha256sum "$1" | cut -d' ' -f1; }
for name in ram card untrusted; do
    transport=sd-snapshot
    if [[ $name == ram ]]; then transport=ramdisk; fi
    python3 "$lab/capture.py" --qemu "$qemu" --firmware "$fw" --firmware-sha256 "$(sha "$fw")" \
        --media "$name.raw" --media-sha256 "$(sha "$name.raw")" --transport "$transport" \
        --seconds 5 --out "$name"
    grep -Fq 'Secure Boot: on' "$name/uart.log"
done
grep -Fq 'Refused: BOOTAA64.EFI is not signed' untrusted/uart.log
if grep -Fq 'Starting BOOTAA64.EFI' untrusted/uart.log; then exit 1; fi
for name in ram card; do
    grep -Fq 'TB-PROBE ACPI SMBIOS3 GOP verified' "$name/uart.log"
    grep -Fq 'TB-PROBE ExitBootServices runtime variables verified' "$name/uart.log"
    grep -Fq '"guest-shutdown"' "$name/qmp.jsonl"
done
echo 'Firmware handoff controls passed. Windows and OS storage unverified.'
