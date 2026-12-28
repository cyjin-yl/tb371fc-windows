// SPDX-License-Identifier: BSD-2-Clause-Patent
.text
.p2align 4
.macro payload name, words:vararg
.global \name
.type \name,%function
\name:
    adr x2, 1f
    b setup
1:  mov x30, #30
    .inst \words
    b capture
.endm
#include "payloads.inc"

.macro host_regs op
    .irp i,19,20,21,22,23,24,25,26,27,28,29,30
        \op x\i, [sp, #(\i-19)*8]
    .endr
    .irp i,8,9,10,11,12,13,14,15
        \op q\i, [sp, #96+(\i-8)*16]
    .endr
.endm

.macro guest_regs op, base
    .irp i,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
        \op q\i, [\base, #256+\i*16]
    .endr
    // X17 holds the input pointer during setup. Transfer it last.
    .irp i,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,18,19,20,21,22,23,24,25,26,27,28,29,17
        \op x\i, [\base, #\i*8]
    .endr
.endm

// X0 is the input frame, X1 the result, X2 the selected straight-line code.
// Save the AAPCS64 callee state separately above the entire guest frame.
setup:
    sub sp, sp, #256
    host_regs str
    mrs x3, fpcr
    mrs x4, fpsr
    stp x3, x4, [sp, #224]
    stp x1, x18, [sp, #240]
    sub sp, sp, #928
    mov x17, x0
    mov x30, x2
    movi v0.16b, #0x6d
    .irp offset, -128,-96,-64,-32
        stp q0, q0, [sp, #\offset]
    .endr
    ldr x3, [x17, #768]
    msr fpsr, x3
    ldr x3, [x17, #776]
    msr fpcr, x3
    ldr x3, [x17, #784]
    msr nzcv, x3
    guest_regs ldr, x17
    br x30

capture:
    guest_regs str, sp
    mov x1, sp
    stp x30, x1, [sp, #240]
    mrs x3, fpsr
    str x3, [sp, #768]
    mrs x3, fpcr
    str x3, [sp, #776]
    mrs x3, nzcv
    str x3, [sp, #784]
    str xzr, [sp, #792]
    .irp offset, -128,-96,-64,-32
        ldp q0, q1, [sp, #\offset]
        stp q0, q1, [sp, #928+\offset]
    .endr

    // Copy the 928-byte frame to the caller, then restore host state.
    ldr x0, [sp, #1168]
    mov x2, #29
1:  ldp q0, q1, [x1], #32
    stp q0, q1, [x0], #32
    subs x2, x2, #1
    b.ne 1b
    add sp, sp, #928
    ldp x3, x4, [sp, #224]
    msr fpcr, x3
    msr fpsr, x4
    ldr x18, [sp, #248]
    host_regs ldr
    add sp, sp, #256
    ret
.section .note.GNU-stack,"",%progbits
