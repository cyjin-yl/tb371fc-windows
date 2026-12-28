#!/bin/sh
# Run only with trusted, locally compiled probes. Semihosting accesses the host.
set -eu
qemu=${1:?provide qemu-system-aarch64}
source=${2:?provide qemu-tb371fc source tree}
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
cc=${CLANG:-clang}
compile() {
    "$cc" --target=aarch64-none-elf -nostdlib -ffreestanding -fno-stack-protector \
        -mgeneral-regs-only -Os -Wall -Wextra -Werror -Wl,--oformat=binary "$@"
}
run() {
    timeout 30s "$qemu" -M tb371fc,boot-el=1,ufs-enabled=off,gcc-boot-configured=off,spmi-profile=reference,usb-reference=on \
        -m 128M -smp 8 -accel tcg,thread=single -display none -serial none -monitor none \
        -no-reboot -semihosting-config enable=on,target=native -kernel "$1"
}
compile -DEXPECT_EL=1 -Wl,-Ttext=0 "$source/tb371fc/tests/boot-el.S" -o "$out/timers"
run "$out/timers"
echo 'TB371FC EL1 eight CPU timer probe exited 0'
compile -Wl,-Ttext=0 "$here/timer-irq.S" -o "$out/irq"
run "$out/irq" > "$out/irq.log" 2>&1 || { status=$?; cat "$out/irq.log" >&2; exit "$status"; }
grep -Fx 'TB371FC EL1 timer IRQ 8 CPUs x 4 physical and virtual pairs' "$out/irq.log"
compile -Wl,-Ttext=0 -DMASK_CPU4_VIRTUAL "$here/timer-irq.S" -o "$out/masked"
status=0
run "$out/masked" > "$out/masked.log" 2>&1 || status=$?
if [ "$status" -ne 2 ]; then
    cat "$out/masked.log" >&2
    echo "Unexpected CPU 4 negative control status $status" >&2
    exit 1
fi
grep -Fx 'TB371FC CPU 4 INTID 27 pending without delivery' "$out/masked.log"
printf '%s\n' 'ENTRY(_start)' 'SECTIONS { . = 0x80080000; .text : { *(.text.start) *(.text*) } .rodata : { *(.rodata*) } }' > "$out/link.ld"
compile -Wl,-T,"$out/link.ld" "$here/el1.c" "$here/usb_host.c" -o "$out/usb"
run "$out/usb" > "$out/output" 2>&1 || { status=$?; cat "$out/output" >&2; exit "$status"; }
grep -Fx 'TB371FC EL1 xHCI ready' "$out/output"
