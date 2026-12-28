#!/bin/bash
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Opt in only for the tb371fc QEMU power profile, never physical firmware.
# First argument is the firmware/ directory from Windows PR 1, fd8780dc.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
source_dir=$(realpath "${1:?firmware source directory required}")
work=$(realpath -m "${2:?new private output directory required}")
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
cp "$source_dir"/{build.sh,Probe.c,Probe.inf,Windows.c,Ufs.c,Ufs.asl,Dsdt.asl,sdcc2.patch,windows.patch} "$stage/"
cp "$here/TbPower.asl" "$stage/"
cd "$stage"
sha256sum -c <<DIGESTS
d3d4ee53b14d93aa0fb0368d97cd8cd108fa0ed7910796c1b8dbd650b9ed0d01  build.sh
c401ba749e61c93671b78ea8cf6cd24c4308cafe024cb3f400ba9fca71b103fd  Windows.c
82473efd21f3d14d53b3e9412152fc15a9b332de85ae3056ecd94eb64e75fdea  Probe.c
DIGESTS
patch -p0 --batch --fuzz=0 < "$here/firmware.patch"
bash build.sh "$work"
sha256sum "$work/TbPower.aml"
