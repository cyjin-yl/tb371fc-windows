# EL0 coordinate scans on the TB371FC model

This lab compares the same 32 KiB input before and after offline translation
for SM8250. It runs a standalone AArch64 ELF. It uses no operating system,
disk, firmware, graphics forwarding or physical device. Windows acceptance
rows [B02 and B03](../../docs/acceptance.md#platform-and-boot) remain open.

Use an isolated cloud CPU, Python 3, GNU AArch64 cross tools and these sources.

* [TB371FC model](https://github.com/cyjin-yl/qemu-tb371fc/tree/094cd1b4cdd1a1a6856893e2b184d4af211f45b4)
  provides the TCG binary, the linker layout in `tb371fc/tests/mmio-timer/link.ld`,
  the launch guard and GDB reader in `tb371fc/scripts`. These stay external
  under their upstream licenses. The boot core and clock come from that
  revision's `tb371fc/docs/hardware-gap-2026-12-22.md`, row 15.
* [Sosetta](https://github.com/cyjin-yl/sosetta/tree/d9c8ac858798dca680e093fd08c8d81630021a0f)
  provides the AGPL-3.0-only CLI and the BSD-2-Clause-Patent integer emulator
  in `crates/sosetta-rt/include/sosetta_rt_emulate.h`. Start with a clean
  checkout at that commit. The runner checks the checkout and uses the CLI
  for placement of both islands.

From the Windows development repository root run

```sh
(cd "$sosetta" && cargo build --locked --release -p sosetta-cli)
python3 -B lab/round/run.py --board "$board" --qemu "$qemu" \
    --sosetta "$sosetta" --out "$private/round"
```

Use a new private output directory. The guest enters EL0 from EL2, enables
FP access and reads the 19.2 MHz virtual counter. Only the two known raw
instructions are handled at EL1. The handler saves V0, passes FPCR and FPSR
to Sosetta and preserves the integer registers used by C. It implements
only the state transfer needed here. The translated scan has the same
load/store and loop, with a branch to the generated island at the round site.

Three boots each execute a warmup pair followed by seven alternating pairs.
Each timed region scans eight times. The scalar case requires 32,768
exceptions and the packed case 16,384, both dropping to zero after translation.
Every batch must match all expected bits including signed zero and set only
the inexact flag. The probe records four tick counts per row in the order
scalar raw, scalar translated, packed raw, packed translated. Ratios use
column medians. Translation, verification and cold publication are excluded.

A fourth boot records `icount_ticks` separately with one virtual nanosecond
per guest instruction. These counts characterize instruction volume. TCG
wall time depends on host scheduling, and neither measurement predicts
physical SM8250 throughput or Windows application performance.

## Breakpoint placement

TCG reduces translation blocks on a guest page with a breakpoint to one
instruction and disables direct block chaining. See
[the model's CPU execution loop](https://github.com/cyjin-yl/qemu-tb371fc/blob/094cd1b4cdd1a1a6856893e2b184d4af211f45b4/accel/tcg/cpu-exec.c#L345-L358).
The two stop labels occupy a dedicated page with alignment on both sides.
The runner checks addresses from the linked ELF before launch. Keep both
the EL0 loops and the EL1 handler off that page.

The first version in PR #9 placed stop labels next to the scans. Its
functional checks remain useful. Discard those wall-clock ratios and
rerun with the isolated labels for timing comparisons.
