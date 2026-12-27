#!/bin/bash
# Exercise both trust domains against identical private, test-signed media.
# Use the output of handoff-test.sh and a separate microsoft.sh build.
set -euo pipefail
umask 077
if [[ $# != 5 ]]; then
    echo 'usage: bash policy-test.sh QEMU TEST_WORK MICROSOFT_WORK HANDOFF_DIR NEW_OUTPUT' >&2
    exit 2
fi
lab=$(cd "$(dirname "$0")" && pwd)
qemu=$(realpath "$1")
test_fw=$(realpath "$2/out/uefi.kernel")
ms_fw=$(realpath "$3/out/uefi.kernel")
probe=$(realpath "$4/signed.efi")
mkdir -m 700 "$5"
cd "$5"
PYTHONPATH="$lab" python3 -c '
import shutil
import sys
from pathlib import Path
from prepare import pack
entry = "efi/boot/bootaa64.efi"
tree = Path("files")
(tree / entry).parent.mkdir(parents=True)
shutil.copyfile(sys.argv[1], tree / entry)
pack(tree, [entry], "sd", Path("."), Path("probe.raw"))
' "$probe"
sha() { sha256sum "$1" | cut -d' ' -f1; }
media_sha=$(sha probe.raw)
run() {
    python3 "$lab/capture.py" --qemu "$qemu" --firmware "$1" --firmware-sha256 "$(sha "$1")" \
        --media probe.raw --media-sha256 "$media_sha" --transport sd --seconds 5 --out "$2"
    grep -Fq 'Secure Boot: on' "$2/uart.log"
    grep -Eq 'SDCC2: .* ReadOnly=1' "$2/uart.log"
}
run "$test_fw" test
# The lab probe returns Access Denied if Block IO does not reflect write protection.
grep -Fq 'Starting BOOTAA64.EFI' test/uart.log
grep -Fq 'BOOTAA64.EFI came back: Success' test/uart.log
run "$ms_fw" microsoft
grep -Fq 'Microsoft ARM64 dbx verified: 1276 bytes' microsoft/uart.log
grep -Fq 'Refused: BOOTAA64.EFI is not signed' microsoft/uart.log
if grep -Fq 'Starting BOOTAA64.EFI' microsoft/uart.log; then exit 1; fi
echo 'SD write-protection report and test-key isolation passed. No Microsoft executable tested.'
