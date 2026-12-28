# Check Sosetta's ARM64 PE planner offline

This lab checks complex arithmetic and rounding translation for the TB371FC
(SM8250) project. It builds a Windows ARM64 DLL and executes its planner
bytes under Linux user-mode QEMU. It uses no Windows loader, SDK, firmware,
disk or device. It measures neither application speed nor board performance.
[Windows acceptance B02](../../docs/acceptance.md#platform-and-boot) stays open.

## Reproduce

Check the hostname of an authorized isolated cloud CPU instance. Use a
fresh private output directory with 200 MiB free. From the repository root,
point `sosetta` at a clean checkout of
[Sosetta f8b9c4d](https://github.com/cyjin-yl/sosetta/tree/f8b9c4d4c13900286994e7a168d51501c75c21f4).
The lab uses its BSD-2-Clause-Patent C headers under
`crates/sosetta-rt/include` and the Rust library under `crates/sosetta-core/src`.
The runner checks the revision and performs no downloads.

```sh
python3 -B lab/pe-plan/run.py --sosetta "$sosetta" --out "$private/pe-plan"
```

The tested Linux host used Python 3.12, Git, rustc 1.100.1 and these external
tools on PATH. Keep outputs private. Each subprocess has a 180-second limit.

* [Clang and LLD 19.1.7](https://github.com/llvm/llvm-project/tree/llvmorg-19.1.7)
  supply `clang` and `lld-link` under Apache-2.0 with LLVM exceptions.
* [GNU GCC](https://gcc.gnu.org/) 14.2 and [binutils](https://www.gnu.org/software/binutils/)
  2.44 supply `aarch64-linux-gnu-gcc` and `aarch64-linux-gnu-objcopy`.
  These GPL tools need AArch64 Linux headers and static libc for the harness.
* [QEMU](https://gitlab.com/qemu-project/qemu/-/tree/v10.0.13/linux-user)
  10.0.13 supplies `qemu-aarch64` under the upstream GPL and file-specific terms.

## Checks

1. Build a single-section PE32+ DLL with one integer/pointer entry point,
   `win_plan`. Check its export, imports and relocations. Place the same
   page-aligned section in the ELF harness and compare every byte after
   linking. No generated instructions need writable executable memory.
2. On each of `max`, `cortex-a55` and `cortex-a76`, compare the PE planner
   with host Rust. With the feature disabled every case must be declined.
   With it enabled, compare rejection, plan kind, sharing fields and every
   body word. Expect 20,480 accepted FRINTTS encodings out of 24,576 and
   2,031,616 accepted FCMA encodings out of 5,767,168.
3. Assemble both the original instructions and 693 selected PE output
   bodies into a second ELF. Include aliases, scratch collisions, indexed
   FP16 sources V16–V31 and `0x6f707800`. Run 96 deterministic inputs per
   instruction. Compare the original on `max` with the translation on
   each CPU model, covering 5,760 FRINTTS and 60,768 FCMA executions per
   model. The 928-byte record covers X0–X30, relative stack depth, Q0–Q31,
   FPSR, FPCR, NZCV and 128 bytes below SP.

The models exercise instruction compatibility. They do not simulate a
physical Kryo core or the Windows exception, loader and memory APIs.
