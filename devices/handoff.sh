#!/bin/sh
# Standalone TB371FC QEMU EFI probe. Use a trusted firmware/build.sh workspace.
set -eu
umask 077
qemu=${1:?provide qemu-system-aarch64}
work=${2:?provide absolute firmware work directory}
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
includes="$work/edk2/MdePkg/Include"
for name in handoff usb_host; do
    "${CLANG:-clang}" --target=aarch64-pc-windows-msvc -ffreestanding -fno-stack-protector         -mgeneral-regs-only -O2 -Wall -Wextra -Werror -isystem "$includes" -isystem "$includes/AArch64"         -c "$here/$name.c" -o "$out/$name.obj"
done
"${LLD_LINK:-lld-link}" /timestamp:0 /nodefaultlib /subsystem:efi_application /entry:UefiMain /machine:arm64     /out:"$out/usb.efi" "$out/handoff.obj" "$out/usb_host.obj"
bash "$work/mainline/uefi/build.sh" disk "$out/usb.efi" "$out/usb.fat"
sha256sum "$qemu" "$work/out/uefi.kernel" "$out/usb.efi"

run() {
    expected=$1
    shift
    timeout 90s "$qemu" -M tb371fc,boot-el=1,firmware-framebuffer=on,ufs-enabled=on,sdcc2-reference=on,spmi-profile=reference,usb-reference=on         -smp 8 -m 8192 -accel tcg -display none -monitor none -serial stdio -no-reboot         -kernel "$work/out/uefi.kernel" -initrd "$out/usb.fat" "$@" > "$out/serial" 2>&1 || {
            status=$?; tail -20 "$out/serial" >&2; exit "$status"
        }
    tr -d '\r' < "$out/serial" > "$out/lines"
    actual=$(grep '^TB-USB ' "$out/lines" || true)
    if [ "$actual" != "TB-USB halted before exit
TB-USB $expected after exit" ]; then
        tail -20 "$out/lines" >&2
        exit 1
    fi
    printf '%s\n' "$actual"
}
run empty
run connected -device usb-kbd,bus=usb-bus.0,port=1
