// SPDX-License-Identifier: BSD-2-Clause-Patent
// Optional EL1 benchmark for the source-built TB371FC EFI handoff application.
#include <Protocol/Cpu.h>
#include "sosetta_rt_jit.h"
#include "cnt-generated.h"

// The only difference in the eight-instruction scan loop is the site at +8.
// Sosetta's island immediately follows the return instruction at +32.
#define CNT_SCAN(Name, Site, Island)                                           \
  extern UINT64 Name (UINT64 *Data, UINT64 Size);                             \
  __asm__ (".pushsection .text." #Name ",\"ax\",%progbits\n"                 \
           ".balign 4\n.global " #Name "\n.type " #Name ", %function\n"      \
           #Name ":\nmov x2, xzr\n1: ldr x3, [x0], #8\n" Site                 \
           "add x2, x2, x3\nsubs x1, x1, #1\nb.ne 1b\nmov x0, x2\nret\n"   \
           Island ".size " #Name ", .-" #Name "\n.popsection\n")

CNT_SCAN (TrappedCount, ".inst 0xdac01c63\n", "");
CNT_SCAN (LoweredCount, CNT_SITE, CNT_ISLAND);
#undef CNT_SCAN

STATIC volatile UINT64 CountTraps;

STATIC VOID EFIAPI
HandleCount (EFI_EXCEPTION_TYPE Type, EFI_SYSTEM_CONTEXT Context)
{
  EFI_SYSTEM_CONTEXT_AARCH64 *Regs = Context.SystemContextAArch64;
  struct sosetta_rt_int_state State = {0};

  if (Type != EXCEPT_AARCH64_SYNCHRONOUS_EXCEPTIONS || (Regs->ESR >> 26) != 0 ||
      Regs->ELR != (UINTN)TrappedCount + 8 || *(CONST UINT32 *)(UINTN)Regs->ELR != 0xdac01c63u) {
    DEBUG ((DEBUG_ERROR, "TB-CNT unexpected exception\n"));
    CpuDeadLoop ();
  }
  // The benchmark instruction is CNT X3, X3. No other register is an input.
  State.x[3] = Regs->X3;
  State.pc = Regs->ELR;
  if (sosetta_rt_emulate_int_only (&State, 0xdac01c63u, NULL, SOSETTA_RT_FEAT_CSSC) != SOSETTA_RT_HANDLED) {
    CpuDeadLoop ();
  }
  Regs->X3 = State.x[3];
  Regs->ELR = State.pc;
  ++CountTraps;
}

STATIC UINT64
CountTicks (VOID)
{
  UINT64 Value;
  __asm__ volatile ("dsb sy; isb; mrs %0, cntvct_el0; isb" : "=r"(Value) :: "memory");
  return Value;
}

STATIC EFI_STATUS
BenchmarkCount (VOID)
{
  STATIC UINT64 Data[4096];
  EFI_GUID Guid = EFI_CPU_ARCH_PROTOCOL_GUID;
  EFI_CPU_ARCH_PROTOCOL *Cpu;
  EFI_STATUS Status, Cleanup;
  UINT64 Frequency, Level, Times[2], Result = 0;
  struct sosetta_jit_plan Plan;
  CONST UINT32 *Code = (CONST UINT32 *)(UINTN)LoweredCount;

  __asm__ volatile ("mrs %0, cntfrq_el0" : "=r"(Frequency));
  __asm__ volatile ("mrs %0, CurrentEL" : "=r"(Level));
  if ((Level >> 2) != 1 || Frequency == 0) {
    return EFI_UNSUPPORTED;
  }
  if (!sosetta_jit_build_plan (0xdac01c63u, SOSETTA_RT_FEAT_CSSC, &Plan) ||
      Plan.kind != 2 || Plan.body_len != 13 ||
      CompareMem (Code + 8, Plan.body, Plan.body_len * sizeof (UINT32)) != 0) {
    return EFI_DEVICE_ERROR;
  }
  for (UINTN I = 0; I < 4096; ++I) {
    Data[I] = (I * 0x9e3779b97f4a7c15ULL) ^ (I << 32);
  }

  Status = gBS->LocateProtocol (&Guid, NULL, (VOID **)&Cpu);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  Status = Cpu->RegisterInterruptHandler (Cpu, EXCEPT_AARCH64_SYNCHRONOUS_EXCEPTIONS, HandleCount);
  if (EFI_ERROR (Status)) {
    return Status;
  }

  // Warm up one pair, then alternate which implementation runs first.
  for (UINTN Batch = 0; Batch < 6; ++Batch) {
    for (UINTN Pass = 0; Pass < 2; ++Pass) {
      UINTN Kind = (Pass + Batch) & 1;
      UINT64 (*Scan)(UINT64 *, UINT64) = Kind ? LoweredCount : TrappedCount;
      UINT64 Start;
      Result = 0;
      CountTraps = 0;
      Start = CountTicks ();
      for (UINTN Repeat = 0; Repeat < 4; ++Repeat) {
        Result += Scan (Data, 4096);
      }
      Times[Kind] = CountTicks () - Start;
      if (Result != 524448 || CountTraps != (Kind ? 0 : 16384) || Times[Kind] == 0) {
        Status = EFI_DEVICE_ERROR;
        goto Done;
      }
    }
    if (Batch > 0) {
      DEBUG ((DEBUG_ERROR, "TB-CNT EL%Lu emulated=%Lu lowered=%Lu hz=%Lu sum=%Lu\n",
              Level >> 2, Times[0], Times[1], Frequency, Result));
    }
  }
Done:
  Cleanup = Cpu->RegisterInterruptHandler (Cpu, EXCEPT_AARCH64_SYNCHRONOUS_EXCEPTIONS, NULL);
  return EFI_ERROR (Status) ? Status : Cleanup;
}
