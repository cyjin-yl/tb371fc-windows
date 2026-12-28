// SPDX-License-Identifier: BSD-2-Clause-Patent
.arch armv8-a
.section .text.boot, "ax"
.global _start
_start:
    msr daifset, #15
    adr x0, vectors
    msr vbar_el2, x0
    msr vbar_el1, x0
    mov x0, #0x80000000
    msr hcr_el2, x0
    msr cptr_el2, xzr
    mov x0, #0x300000
    msr cpacr_el1, x0
    mov x0, #3
    msr cnthctl_el2, x0
    msr cntkctl_el1, x0
    msr cntvoff_el2, xzr
    ldr x0, =priv_top
    msr sp_el1, x0
    ldr x0, =user_top
    msr sp_el0, x0
    mrs x0, sctlr_el1
    bic x0, x0, #1
    msr sctlr_el1, x0
    mov x0, #0x3c0
    msr spsr_el2, x0
    adr x0, enter
    msr elr_el2, x0
    isb
    eret
enter:
    msr fpcr, xzr
    msr fpsr, xzr
    bl measure
    cbnz w0, failed
    b done

// One post-indexed load, one replaceable site and one store per iteration.
// The only two foreign sites are at function +4, with the island at +24.
.macro scan label, reg, width, opcode
.global \label
\label:
    ldr \reg, [x0], #\width
    .inst \opcode
    str \reg, [x1], #\width
    subs x2, x2, #1
    b.ne \label
    ret
.endm
scan scalar_raw, d0, 8, 0x1e684000
scan packed_raw, q0, 16, 0x4e21e800
#include "islands.inc"

.balign 2048
vectors:
    .rept 8
    b failed
    .balign 128
    .endr
    b sync_el0
    .balign 128
    .rept 7
    b failed
    .balign 128
    .endr
sync_el0:
    // Only v0 and FPSR are read or updated by the two trapped operations.
    // The C helper is built with -mgeneral-regs-only. Preserve its entire
    // caller-clobbered integer register set and the interrupted LR.
    sub sp, sp, #176
    stp x0, x1, [sp]
    stp x2, x3, [sp, #16]
    stp x4, x5, [sp, #32]
    stp x6, x7, [sp, #48]
    stp x8, x9, [sp, #64]
    stp x10, x11, [sp, #80]
    stp x12, x13, [sp, #96]
    stp x14, x15, [sp, #112]
    stp x16, x17, [sp, #128]
    stp x18, x30, [sp, #144]
    str q0, [sp, #160]
    mrs x0, esr_el1
    lsr x0, x0, #26
    cbnz x0, failed
    mrs x0, elr_el1
    add x1, sp, #160
    mrs x2, fpsr
    mrs x3, fpcr
    bl emulate
    tbnz x0, #63, failed
    msr fpsr, x0
    mrs x1, elr_el1
    add x1, x1, #4
    msr elr_el1, x1
    ldr q0, [sp, #160]
    ldp x18, x30, [sp, #144]
    ldp x16, x17, [sp, #128]
    ldp x14, x15, [sp, #112]
    ldp x12, x13, [sp, #96]
    ldp x10, x11, [sp, #80]
    ldp x8, x9, [sp, #64]
    ldp x6, x7, [sp, #48]
    ldp x4, x5, [sp, #32]
    ldp x2, x3, [sp, #16]
    ldp x0, x1, [sp]
    add sp, sp, #176
    eret

// Keep TCG stop breakpoints on a page separate from all timed code.
.pushsection .text.stop, "ax"
.balign 4096
done:
    b done
failed:
    b failed
.balign 4096
.popsection

.bss
.balign 65536
.balign 16
.skip 16384
priv_top:
.skip 16384
user_top:
