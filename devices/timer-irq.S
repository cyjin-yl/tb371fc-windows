/* TB371FC TCG, single security state. x19 = CPU, x20 = GICR SGI frame.
 * No stack. IRQ owns x10, x11 and the completion flag x22. */
.arch armv8-a
.global _start
_start:
    b primary
    .long 0
    .quad 0x80000, 0x10000, 0xa, 0, 0, 0
    .long 0x644d5241, 0

primary:
    mov x4, #0x17a00000
    mov w5, #2                      // GICD_CTLR.EnableGrp1
    str w5, [x4]
    dsb sy
    mov x19, #1
start_cpu:
    ldr x0, =0xc4000003             // PSCI CPU_ON, context = CPU number
    lsl x1, x19, #8
    adr x2, setup
    mov x3, x19
    smc #0
    cbnz x0, fail
    add x19, x19, #1
    cmp x19, #8
    b.lo start_cpu
    mov x0, #0
setup:
    msr daifset, #0xf
    msr spsel, #1
    adr x1, vectors
    msr vbar_el1, x1
    isb
    mov x19, x0
    mrs x1, CurrentEL
    cmp x1, #4
    b.ne fail
    mrs x1, mpidr_el1
    ubfx x1, x1, #0, #24
    cmp x1, x19, lsl #8
    b.ne fail

    mov x20, #0x17a60000
    add x20, x20, x19, lsl #17
    str wzr, [x20, #0x14]           // GICR_WAKER.ProcessorSleep = 0
wake:
    ldr w1, [x20, #0x14]
    tbnz w1, #2, wake
    add x20, x20, #0x10000
    mov w1, #0x48000000             // Level triggered PPIs 27 and 30
    str w1, [x20, #0x80]
    str wzr, [x20, #0xc04]
    mov w2, #0x80
    strb w2, [x20, #0x41b]
    strb w2, [x20, #0x41e]
#ifdef MASK_CPU4_VIRTUAL
    cmp x19, #4
    b.ne enable
    mov w1, #0x40000000
#endif
enable:
    str w1, [x20, #0x100]
    dsb sy
    mov x1, #7
    msr icc_sre_el1, x1
    isb
    msr icc_ctlr_el1, xzr           // EOI also deactivates the interrupt
    mov x1, #255
    msr icc_pmr_el1, x1
    mov x1, #1
    msr icc_igrpen1_el1, x1
    isb

    .macro tick reg, id
    mov x21, #\id
    mov x22, #0
    mov x1, #1000
    msr \reg\()_tval_el0, x1
    mov x1, #1
    msr \reg\()_ctl_el0, x1
    isb
    mrs x2, cntpct_el0
    mrs x3, cntfrq_el0
    msr daifclr, #2
1:  isb
    cbnz x22, 2f
    mrs x4, cntpct_el0
    sub x4, x4, x2
    cmp x4, x3                      // One second of guest counter time
    b.hs expired
    yield
    b 1b
2:  msr daifset, #2
    ldr w1, [x20, #0x300]
    tbnz w1, #\id, fail
    .endm

    mov x23, #4
cycle:
    tick cntp, 30
    tick cntv, 27
    subs x23, x23, #1
    b.ne cycle
    adr x1, finished
    mov w2, #1
    strb w2, [x1, x19]
    dsb sy
    cbnz x19, park
    mov x3, #0x0101010101010101
join:
    ldr x2, [x1]
    cmp x2, x3
    b.ne join
    adr x1, success
    mov x0, #4
    hlt #0xf000
    adr x1, exit_ok
    b exit

irq:
    mrs x10, icc_iar1_el1
    cmp x10, x21
    b.ne fail
    cbnz x22, fail
    ldr w11, [x20, #0x300]
    lsrv w11, w11, w10
    tbz w11, #0, fail
    msr cntv_ctl_el0, xzr
    msr cntp_ctl_el0, xzr
    isb
    msr icc_eoir1_el1, x10
    isb
    mov x22, #1
    eret

expired:
    cmp x19, #4
    b.ne fail
    cmp x21, #27
    b.ne fail
    ldr w1, [x20, #0x200]
    tbz w1, #27, fail
    adr x1, pending
    mov x0, #4
    hlt #0xf000
    adr x1, exit_timeout
    b exit
fail:
    adr x1, exit_fail
exit:
    mov x0, #0x20
    hlt #0xf000
park:
    wfi
    b park

    .ltorg
    .balign 8
finished:     .quad 0
exit_ok:      .quad 0x20026, 0
exit_fail:    .quad 0x20026, 1
exit_timeout: .quad 0x20026, 2
success:      .asciz "TB371FC EL1 timer IRQ 8 CPUs x 4 physical and virtual pairs\n"
pending:      .asciz "TB371FC CPU 4 INTID 27 pending without delivery\n"

    .balign 2048
vectors:
    .rept 5
    b fail
    .balign 128
    .endr
    b irq                            // Current EL, SPx, IRQ
    .balign 128
    .rept 10
    b fail
    .balign 128
    .endr
