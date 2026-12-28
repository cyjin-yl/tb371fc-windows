#!/bin/bash
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Launch only. Neither a QEMU exit code nor the probe proves a Windows boot.
set -euo pipefail
work=${1:?usage: bash firmware/run.sh WORK probe | WORK sd IMAGE | WORK ufs IMAGE}
machine=tb371fc,firmware-framebuffer=on
case ${2:-} in
    probe) [[ $# == 2 ]] || exit 2
        machine+=,sdcc2-reference=on
        media=(-initrd "$work/out/probe.fat") ;;
    sd|ufs) [[ $# == 3 && -f $3 && $3 != *,* ]] || exit 2
        media=(-blockdev "driver=raw,node-name=media,read-only=on,file.driver=file,file.read-only=on,file.filename=$3")
        if [[ $2 == ufs ]]; then
            machine+=,ufs-enabled=on
            media+=(-device ufs-lu,bus=ufs0,drive=media,lun=0)
        else
            machine+=,sdcc2-reference=on
            media+=(-device sd-card,bus=sd-bus,drive=media)
        fi ;;
    *) exit 2 ;;
esac
exec "${QEMU:?set QEMU to the qemu-tb371fc binary}" \
    -M "$machine" -m 8192 -smp 8 \
    -accel tcg -display none -monitor none -serial stdio -no-reboot \
    -kernel "$work/out/uefi.kernel" "${media[@]}"
