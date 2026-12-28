#ifndef TB371FC_MMIO_H
#define TB371FC_MMIO_H
#include <stdint.h>

static inline uint32_t read32(uint32_t address)
{
    __asm__ volatile("dsb sy" ::: "memory");
    return *(volatile uint32_t *)(uintptr_t)address;
}

static inline void write32(uint32_t address, uint32_t value)
{
    *(volatile uint32_t *)(uintptr_t)address = value;
    __asm__ volatile("dsb sy" ::: "memory");
}

#endif
