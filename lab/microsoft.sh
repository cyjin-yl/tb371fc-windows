#!/bin/bash
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Run once in a fresh, private firmware/build.sh WORK from fd8780dc.
# Use edk2-aarch64-secureboot-binaries.tar.gz from
# https://github.com/microsoft/secureboot_objects/releases/tag/v1.7.2
# MicrosoftOnly uses Windows UEFI CA 2023 and the shared lab PK. This is
# volatile QEMU provisioning, not persistent or production device enrollment.
set -euo pipefail
umask 077
if [[ $# != 2 ]]; then
    echo 'usage: bash microsoft.sh WORK AARCH64_SECUREBOOT_ARCHIVE' >&2
    exit 2
fi
work=$(realpath "$1")
archive=$(realpath "$2")
here=$(cd "$(dirname "$0")" && pwd)
keys=$work/microsoft-only
boot=$work/msm/Platform/Lenovo/sm8250/tb371fc-min/BootManagerLib
cd "$boot"
echo '3346306069f0e9370085dc416a3c5ff3527b2643a0e1d2aa9df8265b3272c9cb  BootManagerLib.c' | sha256sum -c -
echo "0c4dadd40932f02cb6cd416b10bd6fb50148a68c903d07d1e29fe83271e65a74  $archive" | sha256sum -c -
mkdir "$keys"
# The three X.509 lists in this pinned archive each have a single DER
# certificate after the 28-byte ESL header and 16-byte signature owner.
# dbx contains revocations, not a certificate. Preserve its entire ESL.
extract() { tar -xOzf "$archive" "./MicrosoftOnly/Firmware/Default$1.bin"; }
for name in Pk Kek Db; do
    case $name in
        Pk) cert=PK ;;
        Kek) cert=KEK ;;
        Db) cert=db ;;
    esac
    extract "$name" | tail -c +45 > "$keys/$cert.cer"
    openssl x509 -inform DER -in "$keys/$cert.cer" -noout -subject -fingerprint -sha256
done
extract Dbx | od -An -v -tu1 | awk '{for(i=1;i<=NF;i++) printf "%s,", $i; print ""}' > MicrosoftDbx.inc
patch -p0 --batch --fuzz=0 < "$here/dbx.patch"
cd "$work"
WORK="$work" bash mainline/uefi/build.sh build --qemu --keys "$keys"
sha256sum out/uefi.kernel
