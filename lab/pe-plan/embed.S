// SPDX-License-Identifier: BSD-2-Clause-Patent
// The DLL has one self-contained section. Retain its page alignment for ADRP.
.section .peplan,"ax",%progbits
.p2align 12
.global win_plan
.type win_plan,%function
win_plan:
.incbin "pe-text.bin"
.size win_plan, .-win_plan
.section .note.GNU-stack,"",%progbits
