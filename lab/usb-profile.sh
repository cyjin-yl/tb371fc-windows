#!/bin/bash
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Dedicated QEMU-only build. Run after firmware/build.sh, before microsoft.sh.
# This board's DT omits USB. Only launch with sdcc2-reference=on,
# spmi-profile=reference,usb-reference=on. Never deploy on a tablet.
set -euo pipefail
umask 077
work=$(realpath "${1:?provide a fresh firmware workspace}")
devices=$(realpath "${2:?provide the devices directory from Windows PR 6}")
lab=$(cd "$(dirname "$0")" && pwd)
cd "$work/msm/Platform/Lenovo/sm8250/tb371fc-min/BootManagerLib"
echo 'c401ba749e61c93671b78ea8cf6cd24c4308cafe024cb3f400ba9fca71b103fd  Windows.c' | sha256sum -c -
cp "$devices/usb_host.c" "$devices/usb_host.h" .
echo '0c9aaeb78fb1c9c0beba7b91a3460c8e749c492a06a22c4355e15e1d22d65ad8  usb_host.c' | sha256sum -c -
echo '11a0974fc8ad51a784c4adde1051596e528c08f494cda0c2705e8380a7d5c0a0  usb_host.h' | sha256sum -c -
# EDK II supplies Base.h types and builds without the host's libc headers.
sed -i 's/^#include <stdint.h>$/typedef UINT32 uint32_t;/' usb_host.h
cp "$lab/Xhci.c" .
iasl -we -p Xhci "$lab/Xhci.asl"
od -An -v -tu1 Xhci.aml | awk '{for(i=1;i<=NF;i++) printf "%s,", $i; print ""}' > Xhci.inc
sed -i '/^EFI_STATUS InstallUfs/i #include "Xhci.c"' Windows.c
sed -i '/^  Status = InstallSmbios (Smbios);/i\  Status = InstallLabXhci (Acpi);\n  if (EFI_ERROR (Status)) {\n    return Status;\n  }' Windows.c
