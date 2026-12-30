#!/bin/bash
# SPDX-License-Identifier: BSD-2-Clause-Patent
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
if [[ -z ${1:-} || $1 == --ufs || $# -gt 2 || ( $# == 2 && $2 != --ufs ) ]]; then
    echo "usage: bash firmware/build.sh NEW_WORK_DIRECTORY [--ufs]" >&2
    exit 2
fi
work=$(realpath -m "$1")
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
source_tree cyjin-yl/tb371fc-mainline 38e74765b54b77fa194106b216e3dbd84199f01d \
    b532c0d17a28780fadd81c9545fa145907cf0ac7cc58b488476db906f5f09eff mainline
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
for patch in "$uefi"/edk2-patches/*.patch "$here/sdcc2.patch"; do
    patch --batch --fuzz=0 -d "$work/edk2" -p1 < "$patch"
done
for patch in "$uefi"/*.patch "$here/windows.patch"; do
    patch --batch --fuzz=0 -d "$work/msm" -p1 < "$patch"
done
touch "$work/edk2/.patched" "$work/msm/.patched"
mkdir "$min/Probe"
cp "$here/Probe.c" "$here/Probe.inf" "$min/Probe/"
cp "$here/Windows.c" "$here/Ufs.c" "$here/Pcie.c" "$min/BootManagerLib/"
if [[ ${2:-} == --ufs ]]; then
    # Keep the storage write probe out of the general handoff image.
    # The single-argument build is also its link-only negative control.
    GIT_CEILING_DIRECTORIES="$work/msm" git -C "$min/.." apply \
        --include=tb371fc-min/BootManagerLib/Ufs.c \
        --include=tb371fc-min/BootManagerLib/BootManagerLib.inf \
        --include=tb371fc-min.dsc --include=tb371fc-min.fdf \
        "$here/../storage/ufs-boot.patch"
fi
for table in Dsdt Ufs Mcfg Pcie; do
    iasl -we -p "$work/$table" "$here/$table.asl"
    od -An -v -tu1 "$work/$table.aml" | awk '{for(i=1;i<=NF;i++) printf "%s,", $i; print ""}' > "$min/BootManagerLib/$table.inc"
done

# The public RC0 sequence has no inter-write delays. Reject a changed contract.
pcie_rev=a89a64fc1294ae3e8a9723d952e22567f0203a65
phy=$cache/pcie-phy-$pcie_rev.json
if [[ ! -f $phy ]]; then
    curl -fsSL --retry 2 "https://raw.githubusercontent.com/cyjin-yl/qemu-tb371fc/$pcie_rev/tb371fc/data/pcie-sm8250-phy.json" -o "$work/pcie-phy.json"
    mv "$work/pcie-phy.json" "$phy"
fi
echo "92f414741a39ac16a9b0ed717fdcaa9459bbeb22c40ead365406b62c2b1133f2  $phy" | sha256sum -c -
python3 -c '
import json, sys
with open(sys.argv[1]) as source:
    for reg in json.load(source)["sequence"]:
        if reg["delay_us"]:
            raise ValueError("unexpected PCIe PHY delay")
        print("  { %#x, %#x }," % (reg["offset"], reg["value"]))
' "$phy" > "$min/BootManagerLib/PciePhy.inc"

# Extract only the documented base programming values for the pinned QMP model.
# This JSON is a public register inventory, not a firmware blob or a dump.
qrev=8f96bfd7e64366bd8f39b229b3b5332bbd3aa1ca
regs=$cache/ufs-qmp-$qrev.json
if [[ ! -f $regs ]]; then
    curl -fsSL --retry 2 "https://raw.githubusercontent.com/cyjin-yl/qemu-tb371fc/$qrev/tb371fc/docs/ufs-qmp-registers.json" -o "$work/ufs-qmp.json"
    mv "$work/ufs-qmp.json" "$regs"
fi
echo "274142ee69586bd1ffa07c2a7dc24e4a378db9871886c508423484bfdb045939  $regs" | sha256sum -c -
python3 -c '
import json, sys
with open(sys.argv[1]) as source:
    for reg in json.load(source)["registers"]:
        if reg["required"]:
            print("  { %#x, %#x }," % (reg["offset"], reg["documented_driver_values"][0]))
' "$regs" > "$min/BootManagerLib/Qmp.inc"
export WORK=$work
bash "$uefi/build.sh" build --qemu
bash "$uefi/build.sh" disk "$work/Build/tb371fc-min/DEBUG_GCC5/AARCH64/TbHandoff.efi" "$work/out/probe.fat"
sha256sum "$work/out/uefi.kernel" "$work/out/probe.fat"
