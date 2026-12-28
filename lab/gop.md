# TB371FC firmware display checks

These checks cover the GOP part of [G01](../docs/acceptance.md#display-graphics-and-acceleration)
before Windows starts. The test uses the 2944 × 1840 BGRX framebuffer. Keep
all binaries, test keys, media and captures in a private directory outside the
checkout. Use only the [TB371FC model](https://github.com/cyjin-yl/qemu-tb371fc/tree/094cd1b4cdd1a1a6856893e2b184d4af211f45b4)
with TCG and an isolated cloud CPU.

## Build with the shared GOP changes

In a fresh copy of the [source firmware profile](https://github.com/cyjin-yl/tb371fc-windows/tree/fd8780dc3510a771e661c0a513ea78865a0fdf7e/firmware)
replace the `source_tree cyjin-yl/tb371fc-mainline` entry in `build.sh` with
the following pinned input. This picks up both [mainline patches](https://github.com/cyjin-yl/tb371fc-mainline/tree/38e74765b54b77fa194106b216e3dbd84199f01d/uefi)
under BSD-2-Clause-Patent. Keep EDK2 and edk2-msm at the profile revisions.

```sh
source_tree cyjin-yl/tb371fc-mainline 38e74765b54b77fa194106b216e3dbd84199f01d \
    b532c0d17a28780fadd81c9545fa145907cf0ac7cc58b488476db906f5f09eff mainline
```

Set `profile` to that firmware directory, `QEMU` to the model binary and
`private` to a fresh private output directory. Use absolute paths. Run from
the root of the Windows checkout. In addition to the profile prerequisites,
the board test uses Clang, LLD, sbsigntool and Python 3.11 or later.

```sh
umask 077
export WORK="$private/work"
keys="$private/test-keys"
bash "$profile/build.sh" "$WORK"
builder="$WORK/mainline/uefi/build.sh"
bash "$builder" keys "$keys"
bash "$builder" build --qemu --keys "$keys"
cp "$WORK/out/uefi.kernel" "$private/gop.kernel"
bash lab/board-test.sh "$QEMU" "$private/gop.kernel" "$WORK/edk2" "$keys" "$private/board" --gop
```

The signed probe saves a 10 × 21 region, writes a pattern, moves the inner
8 × 19 region down and up in separate trials and reads back the entire region
including its border. It restores the saved pixels even on a comparison failure.
An incorrect move returns `EFI_DEVICE_ERROR`. The usual signature rejection,
read-only media and frame checks still apply. Omit `--gop` for the original test.

## Time small writes independently

For the same profile copy `lab/gop-bench.h` next to the **staged** `Probe.c`
in `$WORK/msm/Platform/Lenovo/sm8250/tb371fc-min/Probe`. Include
`#include "gop-bench.h"` after the GraphicsOutput include. Immediately before
the ACPI/SMBIOS3/GOP success message in `UefiMain`, add the following check.

```c
CHECK (!EFI_ERROR (BenchmarkGop (Gop)));
```

Rebuild the probe, sign it with the same test keys and reuse that exact FAT
image for each firmware revision. Keep the serial output private.

```sh
bash "$builder" build --qemu --keys "$keys"
bash "$builder" disk "$WORK/Build/tb371fc-min/DEBUG_GCC5/AARCH64/TbHandoff.efi" \
    "$private/bench.fat" "$keys"
timeout 90s "$QEMU" -M tb371fc,boot-el=1,firmware-framebuffer=on,ufs-enabled=on \
    -m 8192M -smp 8 -accel tcg -display none -monitor none -nodefaults -nic none \
    -no-reboot -serial stdio -kernel "$private/gop.kernel" -initrd "$private/bench.fat"
```

For a control, build the original profile in a second fresh work directory
using the same keys. Alternate the two kernels for at least three pairs of
boots. Require five `TB-GOP` samples per boot, successful readback and the
`ExitBootServices runtime variables verified` marker. Each sample is 16 calls
to `EfiBltBufferToVideo` at (16, 72) after one warm-up batch. Divide the
median tick count by the reported frequency and by 16 for seconds per call.
Readback and serial output are outside the interval.

The virtual timer reflects host load and TCG's implementation of cache
operations. It cannot predict physical SM8250 timings, panel refresh rates
or Windows desktop performance. No Windows acceptance row passes here.
