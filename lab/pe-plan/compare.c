// SPDX-License-Identifier: BSD-2-Clause-Patent
#include <stdio.h>
#include <string.h>
#include "sosetta_rt_jit.h"

extern int win_plan(uint32_t, uint32_t, struct sosetta_jit_plan *);

// Select distinct registers, aliases, scratch collisions and every high indexed H source.
static int sample(uint32_t w, unsigned bit) {
    unsigned rd = w & 31, rn = (w >> 5) & 31, rm = (w >> 16) & 31;
    return w == 0x6f707800u ||
           (rd == 0 && rn == 1 && rm >= 16 && (w & 0xbfc09400u) == 0x2f401000u) ||
           (rd == 0 && rn == 1 && (bit == 6 || rm == 2)) ||
           (rd == 31 && rn == 30 && (bit == 6 || rm == 29 || rm == 15)) ||
           (rd == 5 && rn == 5 && (bit == 6 || rm == 5));
}

int main(void) {
    uint32_t header[2], want[SOSETTA_JIT_MAX_BODY];
    unsigned checks[2] = {0}, accepted[2] = {0}, samples = 0;
    for (unsigned i = 0; i < 24576 + 5767168; ++i) {
        if (fread(header, sizeof header, 1, stdin) != 1) return 1;
        unsigned w = header[0], len = header[1] & 255, bit = header[1] >> 8;
        if (len > SOSETTA_JIT_MAX_BODY || (bit != 6 && bit != 7) ||
            fread(want, sizeof *want, len, stdin) != len) return 1;
        struct sosetta_jit_plan p;
        unsigned feature = 1u << bit;
        if (win_plan(w, SOSETTA_RT_FEAT_ALL & ~feature, &p) ||
            p.kind || p.can_share || p.share_off || p.share_len || p.body_len) {
            fprintf(stderr, "disabled feature accepted for %08x\n", w);
            return 1;
        }
        checks[bit - 6]++;
        int ok = win_plan(w, feature, &p);
        if (ok != (len != 0) || p.kind != (len ? 2 : 0) || p.can_share || p.share_off ||
            p.share_len || p.body_len != len || memcmp(p.body, want, len * sizeof *want)) {
            fprintf(stderr, "plan mismatch for %08x\n", w);
            return 1;
        }
        if (!len) continue;
        accepted[bit - 6]++;
        if (sample(w, bit)) {
            if (fwrite(header, sizeof header, 1, stdout) != 1 ||
                fwrite(p.body, sizeof *want, len, stdout) != len) return 1;
            samples++;
        }
    }
    fprintf(stderr, "FRINTTS %u/%u FCMA %u/%u selected %u\n",
            accepted[0], checks[0], accepted[1], checks[1], samples);
    return getchar() != EOF || ferror(stdin) || fflush(stdout) ||
           checks[0] != 24576 || checks[1] != 5767168 ||
           accepted[0] != 20480 || accepted[1] != 2031616 || samples != 693;
}
