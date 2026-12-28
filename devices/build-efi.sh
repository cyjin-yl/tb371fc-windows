#!/bin/sh
# Build only the two ARM64 applications for the TB371FC firmware lab.
set -eu
umask 077
[ "$#" = 2 ] || { echo 'usage: sh build-efi.sh FIRMWARE_WORK NEW_OUTPUT' >&2; exit 2; }
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
includes=$(realpath "$1/edk2/MdePkg/Include")
out=$(realpath -m "$2")
mkdir "$out"
cd "$out"
# Generate in this fresh directory. No cached AML or include from the checkout.
"${IASL:-iasl}" -we -p Xhc0 "$here/Xhc0.asl"
python3 -c '
from pathlib import Path

aml = Path("Xhc0.aml").read_bytes()
if (len(aml) <= 36 or aml[:4] != b"SSDT" or aml[16:24] != b"TB37XHC0" or
        int.from_bytes(aml[4:8], "little") != len(aml) or sum(aml) % 256):
    raise SystemExit("Invalid XHC0 SSDT")
Path("Xhc0.inc").write_text(",".join(map(str, aml)) + "\n", encoding="ascii")
'
for name in handoff usb_host; do
    "${CLANG:-clang}" --target=aarch64-pc-windows-msvc -ffreestanding -fno-stack-protector \
        -ffunction-sections -mgeneral-regs-only -O2 -Wall -Wextra -Werror \
        -I. -isystem "$includes" -isystem "$includes/AArch64" \
        -c "$here/$name.c" -o "$name.obj"
done
for entry in UsbLoader UsbProbe; do
    "${LLD_LINK:-lld-link}" /timestamp:0 /nodefaultlib /opt:ref /subsystem:efi_application \
        /entry:"$entry" /machine:arm64 /out:"$entry.efi" handoff.obj usb_host.obj
done
sha256sum Xhc0.aml UsbLoader.efi UsbProbe.efi
