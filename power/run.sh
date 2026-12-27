#!/bin/bash
# QEMU b11a1b657bb4ec3f34523fa13d782c419a1fe37e (or matching successor)
# and a dedicated ACPICA 8a54b2a8c4bc2a60d1ddaba4a1ffebe38c2a0062 tree.
# Usage: bash power/run.sh /path/to/qemu-tb371fc /path/to/qemu-system-aarch64 /path/to/acpica
set -eu -o pipefail
: "${1:?QEMU source tree required}" "${2:?QEMU binary required}" "${3:?ACPICA source tree required}"
qemu=$(realpath "$1")
QEMU_BIN=$(realpath "$2")
acpi=$(realpath "$3")
export QEMU_BIN PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$qemu/tb371fc/tests${PYTHONPATH:+:$PYTHONPATH}"
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export ACPI_QTEST="$work/acpi-qtest" POWER_AML="$work/TbPower.aml"
# Build a separate interpreter linked to the QTest transport. Leave the
# upstream executable, its source and its normal region handler untouched.
mkdir -p "$acpi/generate/unix/bin" "$acpi/generate/unix/acpiexec/obj"
make -C "$acpi/generate/unix/acpiexec" -j"${JOBS:-2}" ACPI_HOST=_LINUX
read -r -a compiler < <(printf "%s\n" "${CC:-cc}")
"${compiler[@]}" -D_LINUX -D_GNU_SOURCE -DACPI_EXEC_APP \
    -I"$acpi/source/include" -I"$acpi/source/tools/acpiexec" \
    acpi_bus.c "$acpi"/generate/unix/acpiexec/obj/*.o \
    -Wl,--wrap=AeRegionHandler -lpthread -lrt -o "$ACPI_QTEST"
iasl -tc -p "$work/TbPower" TbPower.asl
sha256sum "$QEMU_BIN" "$POWER_AML"
python3 -m unittest discover -s . -p "test_*.py" -v
