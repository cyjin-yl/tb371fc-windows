#!/bin/bash
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Opt-in UFS DXE stack on a fresh, pinned firmware lab build.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
WORK=$(realpath -m "${1:?usage: bash storage/ufs-boot.sh NEW_WORK_DIRECTORY}")
export WORK
bash "$here/../firmware/build.sh" "$WORK"
cp "$WORK/out/uefi.kernel" "$WORK/out/link-only.kernel"
mv "$WORK/out/probe.fat" "$WORK/out/link-only.fat"
patch --batch --fuzz=0 -d "$WORK/msm/Platform/Lenovo/sm8250" -p1 < "$here/ufs-boot.patch"
bash "$WORK/mainline/uefi/build.sh" build --qemu
sha256sum "$WORK/out/uefi.kernel"
