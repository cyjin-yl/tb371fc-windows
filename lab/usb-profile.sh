#!/bin/bash
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Dedicated QEMU-only build. Run after firmware/build.sh, before microsoft.sh.
# This board's DT omits USB. Only launch with sdcc2-reference=on,
# spmi-profile=reference,usb-reference=on. Never deploy on a tablet.
set -euo pipefail
umask 077
work=$(realpath "${1:?provide a fresh firmware workspace}")
devices=$(realpath "${2:?provide the devices directory from dd94ad429986da3eb5599f4c9d450cc0d5d81d17}")
lab=$(cd "$(dirname "$0")" && pwd)
cd "$work/msm/Platform/Lenovo/sm8250/tb371fc-min/BootManagerLib"
profile=TB371FC-XHC0
case $(sha256sum Windows.c) in
    "c401ba749e61c93671b78ea8cf6cd24c4308cafe024cb3f400ba9fca71b103fd  Windows.c"|\
    "0e121a0e295d6678a1b3bded1424746e673bd7515ced09601e3d209748d888dc  Windows.c"|\
    "96c3502deea5160cc7c72036811ef9510feb675121662574dda4cf573f069f26  Windows.c") ;;
    # The TPM/PCIe build after power/firmware.sh applies firmware.patch.
    "3feba4ee63e36ccd93c599153a50fac9b6eaad4c8f41906fee966b7503a107f5  Windows.c")
        profile+=+TBPOWER ;;
    *) echo "unrecognized Windows.c digest" >&2; exit 1 ;;
esac
echo '9ce119d656158fcd73638dcf60dfbd0a6dd7a785a8c440694b9304c300dc0b95  ../shim.S' | sha256sum -c -
cp "$devices/usb_host.c" "$devices/usb_host.h" "$devices/Xhc0.asl" .
echo 'abea2d276d789b9b1985919212b1bbf4ec99341d9a71b9e79c344acf8b030cad  usb_host.c' | sha256sum -c -
echo '11a0974fc8ad51a784c4adde1051596e528c08f494cda0c2705e8380a7d5c0a0  usb_host.h' | sha256sum -c -
# EDK II supplies Base.h types and builds without the host's libc headers.
sed -i 's/^#include <stdint.h>$/typedef UINT32 uint32_t;/' usb_host.h
cp "$lab/Xhci.c" .
# Share the device profile's USB2 connector and root port numbering.
echo '606d739f4d6f680830ada768fc3029929a62cdb62dfb000a7427804e692ca259  Xhc0.asl' | sha256sum -c -
iasl -we -p Xhci Xhc0.asl
od -An -v -tu1 Xhci.aml | awk '{for(i=1;i<=NF;i++) printf "%s,", $i; print ""}' > Xhci.inc
# Reserve a profile tag in the existing padding between the shim's literal
# pool and its 4 KiB payload boundary. The launcher can reject a missing
# USB machine option before the firmware would touch an unmapped PHY.
sed -i '/^[[:space:]]*\.ltorg$/a\    .org 512\n    .ascii "'"$profile"'"' ../shim.S
sed -i '/^EFI_STATUS InstallUfs/i #include "Xhci.c"' Windows.c
sed -i '/^  Status = InstallSmbios (Smbios);/i\  Status = InstallLabXhci (Acpi);\n  if (EFI_ERROR (Status)) {\n    return Status;\n  }' Windows.c
