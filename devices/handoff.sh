#!/bin/sh
# Standalone TB371FC QEMU EFI handoff with the public reference firmware.
set -eu
umask 077
qemu=${1:?provide qemu-system-aarch64}
work=${2:?provide absolute firmware work directory}
source=${3:-${QSRC:?provide matching qemu-tb371fc source tree}}
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
sh "$here/build-efi.sh" "$work" "$out/apps"
sha256sum "$qemu" "$work/out/uefi.kernel"
python3 -B "$here/handoff.py" "$qemu" "$work" "$source" "$out"
