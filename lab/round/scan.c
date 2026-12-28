// SPDX-License-Identifier: BSD-2-Clause-Patent
#include <stdint.h>

typedef void scan(void *, void *, uint64_t);
extern scan scalar_raw, packed_raw, scalar_aot, packed_aot;
extern volatile uint64_t traps;
volatile uint64_t ticks[7][2][2], hz;

typedef union {
    double d[4096];
    float s[8192];
    uint64_t bits[4096];
} buffer;
static buffer input, expected, output;

static uint64_t counter(void)
{
    uint64_t value;
    __asm__ volatile("isb; mrs %0, cntvct_el0" : "=r"(value) :: "memory");
    return value;
}

int measure(void)
{
    scan *const paths[2][2] = {{scalar_raw, scalar_aot}, {packed_raw, packed_aot}};
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(hz));
    for (int packed = 0; packed < 2; ++packed) {
        const unsigned count = packed ? 2048 : 4096;
        for (int i = 0; i < (packed ? 8192 : 4096); ++i) {
            int k = i - (packed ? 4096 : 2048);
            int magnitude = (k < 0 ? -k : k) / 8;
            if (packed) {
                input.s[i] = (float)k / 8;
                expected.s[i] = k < 0 ? -(float)magnitude : (float)magnitude;
            } else {
                input.d[i] = (double)k / 8;
                expected.d[i] = k < 0 ? -(double)magnitude : (double)magnitude;
            }
        }
        for (int round = 0; round < 8; ++round) {
            for (int order = 0; order < 2; ++order) {
                int aot = order ^ (round & 1);
                for (int i = 0; i < 4096; ++i)
                    output.bits[i] = UINT64_MAX;
                traps = 0;
                __asm__ volatile("msr fpsr, xzr" ::: "memory");
                uint64_t start = counter();
                for (int repeat = 0; repeat < 8; ++repeat)
                    paths[packed][aot](&input, &output, count);
                uint64_t stop = counter(), status;
                __asm__ volatile("mrs %0, fpsr" : "=r"(status));
                if (stop <= start || status != 16 || traps != (aot ? 0 : count * 8))
                    return 1;
                for (int i = 0; i < 4096; ++i)
                    if (expected.bits[i] != output.bits[i])
                        return 2;
                if (round)
                    ticks[round - 1][packed][aot] = stop - start;
            }
        }
    }
    return 0;
}
