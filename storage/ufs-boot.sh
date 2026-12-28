#!/bin/bash
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Build a UFS ESP probe and a link-only control in a fresh firmware lab.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
WORK=$(realpath -m "${1:?usage: bash storage/ufs-boot.sh NEW_WORK_DIRECTORY}")
export WORK
bash "$here/../firmware/build.sh" "$WORK"
platform=$WORK/msm/Platform/Lenovo/sm8250
min=$platform/tb371fc-min
fdf=$min.fdf
build=$WORK/mainline/uefi/build.sh

# Check the generated platform, including both compilation and FV inclusion.
# A partially integrated stack is neither a valid control nor a boot image.
native=0
if grep -qw NonDiscoverableDeviceTypeUfs "$min/BootManagerLib/Ufs.c"; then
    native=1
fi
omit=()
for driver in UfsPciHcDxe UfsPassThruDxe ScsiBusDxe ScsiDiskDxe; do
    path="/$driver/$driver[.]inf[[:space:]]*$"
    omit+=(-e "\\|^[[:space:]]*INF[[:space:]].*$path|d")
    for manifest in "$min.dsc" "$fdf"; do
        count=$(awk -v path="$path" '$1 !~ /^[#;]/ && $0 ~ path { n++ } END { print n + 0 }' "$manifest")
        if (( count != native )); then
            echo "Inconsistent UFS stack: $driver in $manifest (count=$count, registration=$native)" >&2
            exit 1
        fi
    done
done

include=()
if (( native )); then
    # Keep the real link setup but omit the four drivers from the control FV.
    (
        cp "$fdf" "$fdf.saved"
        trap 'mv "$fdf.saved" "$fdf"' EXIT
        sed "${omit[@]}" "$fdf.saved" > "$fdf"
        bash "$build" build --qemu
    )
    include=(--include=tb371fc-min/Probe/Probe.c --include=tb371fc-min/Probe/Probe.inf)
fi
cp "$WORK/out/uefi.kernel" "$WORK/out/link-only.kernel"
mv "$WORK/out/probe.fat" "$WORK/out/link-only.fat"
GIT_CEILING_DIRECTORIES="$WORK/msm" git -C "$platform" apply "${include[@]}" "$here/ufs-boot.patch"
bash "$build" build --qemu
sha256sum "$WORK/out/uefi.kernel"
