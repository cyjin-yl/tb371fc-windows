#!/bin/bash
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Opt in only for the tb371fc QEMU power profile, never physical firmware.
# bash power/firmware.sh firmware NEW_WORK_DIRECTORY [--ufs]
set -euo pipefail
umask 077
if [[ $# -lt 2 || $# -gt 3 || $2 == --ufs || ( $# == 3 && $3 != --ufs ) ]]; then
    echo "usage: bash power/firmware.sh FIRMWARE_DIRECTORY NEW_WORK_DIRECTORY [--ufs]" >&2
    exit 2
fi
here=$(cd "$(dirname "$0")" && pwd)
source_dir=$(realpath "${1:?firmware source directory required}")
work=$(realpath -m "${2:?new private output directory required}")
shift 2
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
mkdir "$stage/firmware"
cd "$stage/firmware"
cp "$source_dir"/{build.sh,Probe.c,Probe.inf,Windows.c,Ufs.c,Ufs.asl,Dsdt.asl,sdcc2.patch,windows.patch} .
cp "$here/TbPower.asl" .
# Pin the entire script before patching its table loop. The --ufs branch
# immediately above that loop is absent from the original link-only build.
case $(sha256sum build.sh) in
    "d3d4ee53b14d93aa0fb0368d97cd8cd108fa0ed7910796c1b8dbd650b9ed0d01  build.sh")
        if (( $# )); then
            echo "this firmware build does not support --ufs" >&2
            exit 2
        fi ;;
    "036fbf66ddc6c5d929a8b7ddf71ab9f9a1f2ecd087f96b5ca81dc47e22481a93  build.sh"|\
    "b689c55ef3ea136ef036ea4323bbd8905ebd0604cb8b3164bcf2d5ba5dc17b0a  build.sh")
        if (( $# )); then
            mkdir ../storage
            cp "$source_dir/../storage/ufs-boot.patch" ../storage/
            echo "82f57bd8c04e696fc5608d0977647e1adb88b399047afb6d474ab85ade8582d5  ../storage/ufs-boot.patch" | sha256sum -c -
        fi ;;
    *) echo "unrecognized firmware/build.sh digest" >&2; exit 1 ;;
esac
sha256sum -c <<DIGESTS
c401ba749e61c93671b78ea8cf6cd24c4308cafe024cb3f400ba9fca71b103fd  Windows.c
82473efd21f3d14d53b3e9412152fc15a9b332de85ae3056ecd94eb64e75fdea  Probe.c
DIGESTS
patch -p0 --batch --fuzz=0 < "$here/firmware.patch"
bash build.sh "$work" "$@"
sha256sum "$work/TbPower.aml"
