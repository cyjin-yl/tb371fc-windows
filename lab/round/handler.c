// SPDX-License-Identifier: BSD-2-Clause-Patent
#define SOSETTA_RT_NO_HW_FP 1
#include "sosetta_rt_emulate.h"

extern void scalar_raw(void *, void *, uint64_t), packed_raw(void *, void *, uint64_t);
volatile uint64_t traps;
static struct sosetta_rt_state state;

uint64_t emulate(uintptr_t pc, uint8_t *v0, uint32_t fpsr, uint32_t fpcr)
{
    uint32_t word;
    if (pc == (uintptr_t)scalar_raw + 4)
        word = 0x1e684000u;
    else if (pc == (uintptr_t)packed_raw + 4)
        word = 0x4e21e800u;
    else
        return UINT64_MAX;
    if (*(const uint32_t *)pc != word)
        return UINT64_MAX;
    state.pc = pc;
    state.fpcr = fpcr;
    state.fpsr = fpsr;
    __builtin_memcpy(state.v[0], v0, 16);
    if (sosetta_rt_emul_frintts(&state, word) != SOSETTA_RT_HANDLED || state.pc != pc + 4)
        return UINT64_MAX;
    __builtin_memcpy(v0, state.v[0], 16);
    traps++;
    return state.fpsr;
}
