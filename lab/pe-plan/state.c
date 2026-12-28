// SPDX-License-Identifier: BSD-2-Clause-Patent
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

struct frame {
    uint64_t x[31], sp, q[32][2], fpsr, fpcr, nzcv, pad, redzone[16];
};
_Static_assert(sizeof(struct frame) == 928 && offsetof(struct frame, q) == 256 &&
               offsetof(struct frame, fpsr) == 768 && offsetof(struct frame, redzone) == 800,
               "guest.S frame layout");

typedef void payload(const struct frame *, struct frame *);
#define OP(i, word, bit) extern payload native_##i, translated_##i;
#include "cases.inc"
#undef OP
#define OP(i, word, bit) { native_##i, translated_##i, word, bit },
static const struct {
    payload *native, *translated;
    uint32_t word, bit;
} ops[] = {
#include "cases.inc"
};

static uint64_t next_bits(void) {
    static uint64_t seed = 0xfedcba9876543210ULL;
    seed ^= seed << 13;
    seed ^= seed >> 7;
    seed ^= seed << 17;
    return seed;
}

static void inputs(struct frame *in, unsigned trial) {
    // Finite fractions, signed zero, NaNs, infinities, subnormals and integer limits.
    static const uint64_t edge[16] = {
        0x3e003c003800b800, 0x3f000000bf000000, 0x4004000000000000, 0x8000000000000000,
        0x7e007c007c01fc00, 0x7f800001ff800000, 0x7ff0000000000001, 0xfff0000000000000,
        0x0000000100000001, 0x7c017d01fe00ffff, 0x7fc12345ff800234, 0xfff8123412345678,
        0x4f000000cf000000, 0x41e0000000000000, 0xc3e0000000000000, 0x43e0000000000000,
    };
    for (unsigned i = 0; i < 31; ++i) in->x[i] = next_bits();
    for (unsigned r = 0; r < 32; ++r)
        for (unsigned h = 0; h < 2; ++h)
            in->q[r][h] = trial < 64 ? next_bits() : edge[(trial + 3 * r + h) % 16];
    // Rounding mode, DN, FZ and FZ16. Alternate sticky flags on entry.
    in->fpcr = ((trial & 3) << 22) | ((trial & 4) << 23) |
               ((trial & 8) << 21) | ((trial & 16) << 15);
    in->fpsr = trial & 1 ? 0x08000002 : 0;
    in->nzcv = (uint64_t)(trial & 15) << 28;
}

int main(int argc, char **argv) {
    if (argc != 2 || (strcmp(argv[1], "native") && strcmp(argv[1], "translated"))) return 1;
    int native = !strcmp(argv[1], "native");
    unsigned count[2] = {0};
    for (size_t i = 0; i < sizeof ops / sizeof *ops; ++i) {
        for (unsigned trial = 0; trial < 96; ++trial) {
            struct frame in = {0}, got, expected;
            inputs(&in, trial);
            uint64_t sp;
            __asm__ volatile("mov %0, sp" : "=r"(sp));
            (native ? ops[i].native : ops[i].translated)(&in, &got);
            // Process addresses can differ. The frame must use the same stack depth.
            got.sp = sp - got.sp;
            if (got.sp != 256 + sizeof got) return 1;
            if (native) {
                if (fwrite(&got, sizeof got, 1, stdout) != 1) return 1;
            } else if (fread(&expected, sizeof expected, 1, stdin) != 1 ||
                       memcmp(&expected, &got, sizeof got)) {
                fprintf(stderr, "state mismatch at %08x trial %u\n", ops[i].word, trial);
                return 1;
            }
            count[ops[i].bit - 6]++;
        }
    }
    fprintf(stderr, "%s FRINTTS %u FCMA %u\n", argv[1], count[0], count[1]);
    return count[0] != 5760 || count[1] != 60768 ||
           (native ? fflush(stdout) : (getchar() != EOF || ferror(stdin)));
}
