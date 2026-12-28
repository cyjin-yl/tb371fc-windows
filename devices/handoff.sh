#!/bin/sh
# Standalone TB371FC QEMU EFI handoff with the public reference firmware.
set -eu
umask 077
case $# in
    2|3) ;;
    6) [ "$4" = --signed-sd ] || exit 2 ;;
    *) echo 'usage: sh handoff.sh QEMU WORK [QSRC [--signed-sd TEST_KEYS NEW_RUN]]' >&2; exit 2 ;;
esac
qemu=${1:?provide qemu-system-aarch64}
work=${2:?provide absolute firmware work directory}
source=${3:-${QSRC:?provide matching qemu-tb371fc source tree}}
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
sh "$here/build-efi.sh" "$work" "$out/apps"
sha256sum "$qemu" "$work/out/uefi.kernel"
if [ "$#" = 6 ]; then
    set -- "$5" "$6"
else
    set --
fi
python3 -B "$here/handoff.py" "$qemu" "$work" "$source" "$out" "$@"
