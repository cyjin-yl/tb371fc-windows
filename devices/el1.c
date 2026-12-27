/* TB371FC-only TCG probe. The Arm64 Image header selects the raw EL1 loader. */
#include "usb_host.h"

__asm__(".section .text.start,\"ax\"\n"
        ".global _start\n"
        "_start: b 1f\n"
        ".long 0\n"
        ".quad 0x80000, 0x10000, 0xa, 0, 0, 0\n"
        ".long 0x644d5241, 0\n"
        "1: mov x0, #0x80100000\n"
        "mov sp, x0\n"
        "bl run\n"
        "2: wfi\n"
        "b 2b\n"
        ".previous\n");

static uint32_t read32(uint32_t address)
{
    __asm__ volatile("dsb sy" ::: "memory");
    return *(volatile uint32_t *)(uintptr_t)address;
}

static void write32(uint32_t address, uint32_t value)
{
    *(volatile uint32_t *)(uintptr_t)address = value;
    __asm__ volatile("dsb sy" ::: "memory");
}

static uint64_t counter(void)
{
    uint64_t value;
    __asm__ volatile("isb; mrs %0, cntpct_el0" : "=r"(value));
    return value;
}

static void delay_us(uint32_t us)
{
    uint64_t hz;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(hz));
    uint64_t start = counter();
    uint64_t ticks = (hz * us + 999999) / 1000000;
    while (counter() - start < ticks)
        __asm__ volatile("yield");
}

static void semihost(uint64_t op, const void *data)
{
    register uint64_t x0 __asm__("x0") = op;
    register const void *x1 __asm__("x1") = data;
    __asm__ volatile("hlt #0xf000" : "+r"(x0) : "r"(x1) : "memory");
}

void run(void)
{
    const struct tb_usb_io io = { read32, write32, delay_us };
    uint64_t level;
    __asm__ volatile("mrs %0, CurrentEL" : "=r"(level));
    uint64_t result[2] = { 0x20026, level == 4 ? tb_usb_host_init(&io) : 8 };
    semihost(4, result[1] ? "TB371FC EL1 USB failed\n" : "TB371FC EL1 xHCI ready\n");
    semihost(0x20, result);
}
