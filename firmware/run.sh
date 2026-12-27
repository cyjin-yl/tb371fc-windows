#!/bin/bash
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Launch only. Neither a QEMU exit code nor the probe proves a Windows boot.
set -euo pipefail
work=${1:?usage: bash firmware/run.sh WORK probe | WORK sd IMAGE}
case ${2:-} in
    probe) [[ $# == 2 ]] || exit 2
        media=(-initrd "$work/out/probe.fat") ;;
    sd) [[ $# == 3 && -f $3 && $3 != *,* ]] || exit 2
        media=(-drive "if=none,id=sd0,format=raw,file=$3,snapshot=on" -device sd-card,drive=sd0) ;;
    *) exit 2 ;;
esac
exec "${QEMU:?set QEMU to the qemu-tb371fc binary}" \
    -M tb371fc,sdcc2-reference=on,firmware-framebuffer=on -m 8192 -smp 8 \
    -accel tcg -display none -monitor none -serial stdio -no-reboot \
    -kernel "$work/out/uefi.kernel" "${media[@]}"
