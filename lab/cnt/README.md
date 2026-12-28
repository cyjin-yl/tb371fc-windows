# Scalar CNT on the TB371FC board model

Compare two executions of the same population-count loop in a signed EL1 EFI
application. The control takes a synchronous exception at each `CNT X3, X3`
and calls Sosetta's integer emulator. The other loop branches into code from
`sosetta lower` for `sm8250-kryo585`. The application compares the 13 body
words against the C runtime plan before timing. It installs the exception
handler only for this test and unregisters it before the normal handoff.

## Reproduce

Use an isolated cloud CPU with the [QEMU board fork](https://github.com/cyjin-yl/qemu-tb371fc/tree/094cd1b4cdd1a1a6856893e2b184d4af211f45b4).
Follow [the firmware build](../gop.md#build-with-the-shared-gop-changes)
through the private copy of `gop.kernel`, with the unmodified
[fd8780dc handoff source](https://github.com/cyjin-yl/tb371fc-windows/tree/fd8780dc3510a771e661c0a513ea78865a0fdf7e/firmware).
Use a fresh disposable work tree for each invocation. The runner applies
`probe.patch` in that tree, rebuilds and signs the test application with the
same lab keys and places media and logs under a new private output directory.
It does not change the firmware source checkout. Keep all outputs private.

Set `sosetta` to a clean checkout of [0092f63f](https://github.com/cyjin-yl/sosetta/tree/0092f63fd456960c23ac78a9f3fbda224ac77e2e).
The [licensing notice](https://github.com/cyjin-yl/sosetta/blob/0092f63fd456960c23ac78a9f3fbda224ac77e2e/NOTICE.md)
covers the separate AGPL-3.0-only CLI and the BSD-2-Clause-Patent runtime
headers in `crates/sosetta-rt/include`. From the Windows repository root run

```sh
(cd "$sosetta" && cargo build --locked --release -p sosetta-cli)
python3 lab/cnt/run.py --sosetta "$sosetta" --work "$WORK" --keys "$keys" \
    --qemu "$QEMU" --firmware "$private/gop.kernel" --out "$private/cnt"
```

Each of three boots warms up one pair and times five pairs in alternating
order. Each sample scans 4,096 deterministic 64-bit words four times.
Both paths must sum to 524,448. The control must take 16,384 exceptions
and the translated loop must take zero. The result divides the median
control tick count by the median translated tick count over 15 pairs.

This is a steady-state TCG comparison. It excludes image translation, code
publication and first-use costs. The firmware handler saves only the Sosetta
inputs needed for this instruction. Host scheduling and QEMU exception costs
affect the ratio. It does not measure an OS, an application workload or
physical SM8250 performance. [B02 and B03](../../docs/acceptance.md#platform-and-boot)
still require an installed Windows guest.
