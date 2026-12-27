# TB371FC Windows firmware lab

Build on an authorized Linux CPU devbox. Use a new work directory outside the
checkout. The build pins source archives by revision and SHA-256, applies
[the mainline board patches](https://github.com/cyjin-yl/tb371fc-mainline/tree/2dac663e9ed930393b50d8deaba7b7cccbe33936/uefi),
then builds the small AArch64 EDK II image with UART diagnostics. No vendor
DXE package, firmware dump, private key or Windows image is needed to build it.

Ubuntu 24.04 packages include build-essential, gcc-aarch64-linux-gnu, uuid-dev,
acpica-tools, python3, git, curl, ca-certificates, patch, dosfstools, mtools
and gdisk. Set CACHE to reuse verified source downloads across builds.

```sh
export QEMU=/absolute/path/to/qemu-system-aarch64
work=/absolute/path/to/new-work
JOBS=4 bash firmware/build.sh "$work"
timeout 90s bash firmware/run.sh "$work" probe
```

Use [qemu-tb371fc](https://github.com/cyjin-yl/qemu-tb371fc/tree/8fc90e42a9366b22e41158d32cb032a38bfdd7b4)
with Pixman, eight CPUs, 8192 MiB RAM, default SMC PSCI and default timer PPIs.
The shim consumes the board DTB at entry. BootLoaderDataDxe extracts the FAT
ramdisk before the boot manager removes the DT configuration table. The OS
sees ACPI 6.4 (hardware-reduced FADT, CPU-only DSDT, GICv3 MADT and GTDT),
SMBIOS 3.6 and a single BGRX GOP at 0x9c000000, 2944 by 1840, stride 11776.
The ACPI CPU UIDs correspond to MPIDRs 0x000 through 0x700 in steps of 0x100.
USB and UFS are deliberately absent. See the [same-board WinPE notes](https://github.com/stepheneasyshot/TB37FC_Win11/blob/main/docs/stage4-winpe-usb-2026-12-19.md)
for why an uninitialized USB controller can block startup.

## Handing the image to the lab

Use `$work/out/uefi.kernel` as the QEMU kernel. The probe FAT contains an
independent EFI application and is never linked into that firmware. Require
both lines from the probe's serial output in order, with no failure messages.

```text
TB-PROBE ACPI SMBIOS3 GOP verified
TB-PROBE ExitBootServices runtime variables verified
```

For a private raw power-of-two SD image containing a GPT FAT32 ESP, use the
following invocation. The boot manager loads `\EFI\BOOT\BOOTAA64.EFI`.
Include the actual ARM64 boot manager, BCD and all referenced files in the
image. Snapshot mode discards guest writes. Keep media and captures private.

```sh
timeout 300s bash firmware/run.sh "$work" sd /private/boot.img
```

For guest display captures, the lab can launch the same kernel and SD device
with its own QMP socket and use screendump. The launcher only starts QEMU.
Process exit, GOP output, the EFI probe and third-party reports cannot certify
Windows. Require independent Windows guest evidence on this machine.

The source-only SDCC2 driver stops at ExitBootServices. Continued access from
Windows needs an OS storage path or a fully loaded RAM disk. The in-memory
EDK II variable store supports runtime access but loses even NV data on reset.
The probe exercises physical-mode runtime services before SetVirtualAddressMap.
There is no TPM, enrolled Secure Boot key, native display driver or hardware
validation in this profile. Do not flash this lab image.
