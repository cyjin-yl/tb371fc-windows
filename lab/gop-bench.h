// SPDX-License-Identifier: BSD-2-Clause-Patent
// AArch64 EDK II handoff benchmark. Needs a BGRX GOP, a timer and DebugLib.
#include <Library/DebugLib.h>
#include <Protocol/GraphicsOutput.h>

STATIC UINT64
GopTicks (VOID)
{
  UINT64 Value;
  __asm__ volatile ("dsb sy; isb; mrs %0, cntvct_el0; isb" : "=r"(Value) :: "memory");
  return Value;
}

STATIC EFI_STATUS
BenchmarkGop (EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop)
{
  STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL Saved[19][8], Tile[19][8], Result[19][8];
  EFI_STATUS Status, Restore;
  UINT64 Frequency, Start, Elapsed;

  __asm__ volatile ("mrs %0, cntfrq_el0" : "=r"(Frequency));
  Status = Gop->Blt (Gop, &Saved[0][0], EfiBltVideoToBltBuffer, 16, 72, 0, 0, 8, 19, 0);
  if (EFI_ERROR (Status)) {
    return Status;
  }

  // One warm-up and five batches. Keep readback and UART output outside the interval.
  for (UINTN Batch = 0; Batch < 6; ++Batch) {
    Start = GopTicks ();
    for (UINTN Index = 0; Index < 16; ++Index) {
      Tile[0][0].Blue = (UINT8)(16 * Batch + Index + 1);
      Status = Gop->Blt (Gop, &Tile[0][0], EfiBltBufferToVideo, 0, 0, 16, 72, 8, 19, 0);
      if (EFI_ERROR (Status)) {
        goto Done;
      }
    }
    Elapsed = GopTicks () - Start;
    Status = Gop->Blt (Gop, &Result[0][0], EfiBltVideoToBltBuffer, 16, 72, 0, 0, 8, 19, 0);
    if (EFI_ERROR (Status)) {
      goto Done;
    }
    if (Result[0][0].Blue != Tile[0][0].Blue) {
      Status = EFI_DEVICE_ERROR;
      goto Done;
    }
    if (Batch > 0) {
      DEBUG ((DEBUG_ERROR, "TB-GOP 16x8x19 ticks=%Lu hz=%Lu\n", Elapsed, Frequency));
    }
  }
Done:
  Restore = Gop->Blt (Gop, &Saved[0][0], EfiBltBufferToVideo, 0, 0, 16, 72, 8, 19, 0);
  return EFI_ERROR (Status) ? Status : Restore;
}
