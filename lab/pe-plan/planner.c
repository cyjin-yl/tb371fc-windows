// SPDX-License-Identifier: BSD-2-Clause-Patent
#include "sosetta_rt_jit.h"

__declspec(dllexport) int win_plan(uint32_t word, uint32_t policy, struct sosetta_jit_plan *plan) {
    return sosetta_jit_build_plan(word, policy, plan);
}
