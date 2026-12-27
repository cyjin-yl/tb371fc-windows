#!/bin/bash
# SPDX-License-Identifier: BSD-2-Clause-Patent
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
work=$(realpath -m "${1:?usage: bash firmware/build.sh NEW_WORK_DIRECTORY}")
mkdir -p "$(dirname "$work")"
mkdir "$work"  # Fresh tree so that stale AML or an old FD cannot be reused.
cache=${CACHE:-$work/downloads}
mkdir -p "$cache"

source_tree() {
    local repo=$1 rev=$2 digest=$3 dest=$4 archive="$cache/$2.tgz"
    if [[ ! -f $archive ]]; then
        curl --fail --location --show-error --retry 2 --silent \
            "https://codeload.github.com/$repo/tar.gz/$rev" -o "$work/download.tgz"
        echo "$digest  $work/download.tgz" | sha256sum -c -
        mv "$work/download.tgz" "$archive"
    fi
    echo "$digest  $archive" | sha256sum -c -
    mkdir -p "$work/$dest"
    tar -xf "$archive" -C "$work/$dest" --strip-components=1
}

# Revisions from tb371fc-mainline/uefi/build.sh and edk2's gitlinks.
source_tree cyjin-yl/tb371fc-mainline 2dac663e9ed930393b50d8deaba7b7cccbe33936 \
    d1e3b58dc5e55b28a8c7fcf6f4ded4575fddc700572fe2504db3dfe24921a623 mainline
source_tree edk2-porting/edk2-msm e1952621f419f8db60ed28271264e1b5184c571d \
    d14a2633425e5ad2155578626e6c0c5bd32712f77d9e33f2b6fe794cb8689d61 msm
source_tree tianocore/edk2 e7aac7fc137e247edad22f7ee53b9a1fba227397 \
    76b3a5f5875c6c8461dcef42376c1c5c87e584d531958be2d2b98eca3e6dd8b6 edk2
for lib in BaseTools/Source/C/BrotliCompress MdeModulePkg/Library/BrotliCustomDecompressLib; do
    source_tree google/brotli f4153a09f87cbb9c826d8fc12c74642bb2d879ea \
        6d6cacce05086b7debe75127415ff9c3661849f564fe2f5f3b0383d48aa4ed77 "edk2/$lib/brotli"
done
source_tree kkos/oniguruma abfc8ff81df4067f309032467785e06975678f0d \
    eea977380ebb1871d5de38c4f7f15442ee690c90bdf790590d930a6bbf347f28 edk2/MdeModulePkg/Universal/RegularExpressionDxe/oniguruma
source_tree openssl/openssl 129058165d195e43a0ad10111b0c2e29bdf65980 \
    6f9c8a88b7dee169d3f9b3bf723604b19f1fc667c8aca493d23ccf1888d22b72 edk2/CryptoPkg/Library/OpensslLib/openssl

uefi=$work/mainline/uefi
min=$work/msm/Platform/Lenovo/sm8250/tb371fc-min
# Apply patches outside any enclosing checkout, then use the upstream build cache convention.
for patch in "$uefi"/edk2-patches/*.patch; do
    patch --batch --fuzz=0 -d "$work/edk2" -p1 < "$patch"
done
for patch in "$uefi"/*.patch "$here/windows.patch"; do
    patch --batch --fuzz=0 -d "$work/msm" -p1 < "$patch"
done
touch "$work/edk2/.patched" "$work/msm/.patched"
mkdir "$min/Probe"
cp "$here/Probe.c" "$here/Probe.inf" "$min/Probe/"
cp "$here/Windows.c" "$min/BootManagerLib/"
iasl -we -p "$work/Dsdt" "$here/Dsdt.asl"
od -An -v -tu1 "$work/Dsdt.aml" | awk '{for(i=1;i<=NF;i++) printf "%s,", $i; print ""}' > "$min/BootManagerLib/Dsdt.inc"
export WORK=$work
bash "$uefi/build.sh" build --qemu
bash "$uefi/build.sh" disk "$work/Build/tb371fc-min/DEBUG_GCC5/AARCH64/TbHandoff.efi" "$work/out/probe.fat"
sha256sum "$work/out/uefi.kernel" "$work/out/probe.fat"
