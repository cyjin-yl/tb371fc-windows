# TB371FC Windows firmware lab

Build on an authorized Linux CPU devbox. Use a new work directory outside the
checkout. The build pins source archives by revision and SHA-256, applies
[the mainline board patches](https://github.com/cyjin-yl/tb371fc-mainline/tree/38e74765b54b77fa194106b216e3dbd84199f01d/uefi),
then builds the small AArch64 EDK II image with UART diagnostics. No vendor
DXE package, firmware dump, private key or Windows image is needed to build it.

Ubuntu 24.04 packages include build-essential, gcc-aarch64-linux-gnu, uuid-dev,
acpica-tools, python3, git, curl, ca-certificates, patch, dosfstools, mtools
and gdisk. Set CACHE to reuse verified source downloads across builds.

```sh
export QEMU=/absolute/path/to/qemu-system-aarch64
work=/absolute/path/to/new-work
JOBS=4 bash firmware/build.sh "$work" --ufs
timeout 90s bash firmware/run.sh "$work" probe
```

Use [qemu-tb371fc #287](https://github.com/cyjin-yl/qemu-tb371fc/tree/8f96bfd7e64366bd8f39b229b3b5332bbd3aa1ca)
with Pixman, eight CPUs, 8192 MiB RAM, default SMC PSCI and default timer PPIs.
The shim consumes the board DTB at entry. BootLoaderDataDxe extracts the FAT
ramdisk before the boot manager removes the DT configuration table. The OS
sees ACPI 6.4 (hardware-reduced FADT, CPU-only DSDT, GICv3 MADT and GTDT),
SMBIOS 3.6 and a single BGRX GOP at 0x9c000000, 2944 by 1840, stride 11776.
The ACPI CPU UIDs correspond to MPIDRs 0x000 through 0x700 in steps of 0x100.
USB is absent. See the [same-board WinPE notes](https://github.com/stepheneasyshot/TB37FC_Win11/blob/29d0e77eb8aebaea8a542e8df305035b197e3e98/docs/stage4-winpe-usb-2026-12-19.md)
for why an uninitialized USB controller can block startup.

## Handing the image to the lab

Use `$work/out/uefi.kernel` as the QEMU kernel. The probe FAT contains an
independent EFI application and is never linked into that firmware. Require
both lines from the probe's serial output in order, with no failure messages.

```text
TB-PROBE ACPI SMBIOS3 GOP verified
TB-PROBE ExitBootServices runtime variables verified
```

SD boots require a board DT that describes the enabled SDCC2 host at
`/soc/sdhci@8804000` (`qcom,sdhci-msm-v5`, `reg = <0 0x08804000 0 0x1000>`).
The driver checks the DT before enabling clocks or accessing the host.
An empty slot still permits controller discovery. With a missing or disabled
node the driver skips SD and leaves UFS and RAM boot available. Older QEMU
builds including `8c3f2173` omit this node even with `sdcc2-reference=on`.

For a private raw power-of-two SD image containing a GPT FAT32 ESP, use the
following invocation. The boot manager loads `\EFI\BOOT\BOOTAA64.EFI`.
Include the actual ARM64 boot manager, BCD and all referenced files in the
image. Both the raw and file nodes are read-only. Keep media and captures private.
The board's SdDxe patch samples the slot's SDHCI write-protect pin during
card discovery and combines it with temporary and permanent CSD protection.
Block I/O and Block I/O 2 share this value before GPT children are created.
Use fresh card insertion to change the switch state.

```sh
timeout 300s bash firmware/run.sh "$work" sd /private/boot.img
```

For guest display captures, the lab can launch the same kernel and SD device
with its own QMP socket and use screendump. The launcher only starts QEMU.
Process exit, GOP output, the EFI probe and third-party reports cannot certify
Windows. Require independent Windows guest evidence on this machine.

## Conditional TPM 2.0 handoff

The boot manager includes the [companion patch from QEMU #315](https://github.com/cyjin-yl/qemu-tb371fc/blob/6f4599e5885a8275e4ce132b258fdeb43a9e2554/tb371fc/patches/tpm-windows.patch)
alongside the PCIe0 handoff. Build once with `--ufs`. Do not apply the patch
again. Use only the trusted, board-generated DT. The SSDT contains executable
AML and its checksum cannot establish provenance.

With `tpm-reference=on`, the boot manager checks `/soc/tpm@6b000000`,
the TIS range (`0x6b000000` through `0x6b004fff`) and the two ACPI payloads.
It installs the TPM2 revision 4 table (FIFO start method 6) and `TB37TPM0`
SSDT before it removes the DT. A missing node leaves both tables absent.
An invalid handoff stops boot. If SSDT installation fails, firmware requests
removal of the TPM2 table. The [reference TPM](https://github.com/cyjin-yl/qemu-tb371fc/blob/6f4599e5885a8275e4ce132b258fdeb43a9e2554/tb371fc/docs/tpm-reference.md)
uses in-process libtpms. This path provides no EFI TCG2 protocol, TPM startup,
event log, measured boot or persistent keys across QEMU processes.

For the combined EFI probe on the dedicated cloud builder, set `QEMU_SRC`
to that QEMU revision and `QEMU` to its dedicated binary built with
`libtpms-dev`. Use the same kernel without the final three machine properties
as an absence control. Check the probe lines above in both runs and the UART
line `TB371FC installed TPM2 FIFO and TB37TPM0 SSDT` only in the enabled run.

```sh
machine=tb371fc,boot-el=1,firmware-framebuffer=on,ufs-enabled=on,sdcc2-reference=on
machine+=,pcie-reference=on,qca6390=on,tpm-reference=on
timeout 90s python3 -B "$QEMU_SRC/tb371fc/scripts/model_only.py" "$QEMU" \
    -M "$machine" -accel tcg -m 8192M -smp 8 -display none -monitor none \
    -serial stdio -no-reboot -global qcom-adreno-a650.sp-backend=cpu \
    -kernel "$work/out/uefi.kernel" -initrd "$work/out/probe.fat"
```

## Conditional PCIe0 handoff

The same firmware build supports the [QCA6390 profile](../wifi/README.md).
Older QEMU builds omit the dedicated RC0 ECAM node. Firmware skips PCIe0
MMIO and both PCI tables when the node is absent. With the node present,
firmware checks the resource map, configures GCC, PERST#, the QMP PHY,
LTSSM and outbound CFG0 and MEM windows, then verifies the endpoint and BAR0.
Failed initialization stops handoff. Only a successful probe installs MCFG
and the SSDT containing `\_SB.PCI0.RP00.WLAN`. Bus mastering stays disabled.

The PHY sequence comes from the [pinned RC0 register inventory](https://github.com/cyjin-yl/qemu-tb371fc/blob/a89a64fc1294ae3e8a9723d952e22567f0203a65/tb371fc/data/pcie-sm8250-phy.json)
derived from Lenovo `kona-pcie.dtsi` at `9d8abebf`. The [reference test](https://github.com/cyjin-yl/qemu-tb371fc/blob/a89a64fc1294ae3e8a9723d952e22567f0203a65/tb371fc/tests/test_pcie_sm8250.py)
documents the model's clock and reset sequence. The ECAM alias is specific to
QEMU. These settings are unsuitable for physical hardware.

## Conditional UFS handoff

With the default `ufs-enabled=on`, the firmware checks the board DT, enables
GCC power and clocks, programs the QMP PHY and waits for DME_LINKSTARTUP.
The PHY values come from the [public register inventory](https://github.com/cyjin-yl/qemu-tb371fc/blob/8f96bfd7e64366bd8f39b229b3b5332bbd3aa1ca/tb371fc/docs/ufs-qmp-registers.json)
using the first listed value per required offset as in the [model test](https://github.com/cyjin-yl/qemu-tb371fc/blob/8f96bfd7e64366bd8f39b229b3b5332bbd3aa1ca/tb371fc/tests/test_ufs_migration.py).
These are functional model inputs, with no claim of physical calibration.
Only a ready controller gets a UFS0 SSDT. Its presence implies the default
ACPI device status. With `ufs-enabled=off` the DT lacks the host and firmware
skips UFS MMIO and the SSDT. An incompatible host or link setup failure
stops the handoff. Use the default HCI profile with ICE disabled.

The same-board notes identify QCOM24A5. The [Kona reference](https://github.com/Project-Silicium/Silicium-ACPI/blob/5c65aab91a82952b5556adc38733096f120ac35e/Platforms/Xiaomi/pipa/Decompiled/DSDT.dsl)
also uses that ID and GSI 297 but spans 0x14000 bytes. This SSDT gives the
OS only the [modeled HCI](https://github.com/cyjin-yl/qemu-tb371fc/blob/8f96bfd7e64366bd8f39b229b3b5332bbd3aa1ca/tb371fc/docs/ufs-sm8250.md) at 0x01d84000
(length 0x3000) and SPI 265 (GSI 297, level high). The adjacent 0x1000-byte
PHY is initialized by firmware. No PEP, ICE or vendor DXE is included.
Pass `--ufs` to `firmware/build.sh` as shown above to boot from UFS.
This profile applies the four driver and platform changes from the
[storage patch](../storage/ufs-boot.patch) and keeps the general handoff
probe. The single-argument build initializes the link and publishes the
SSDT without enumerating LUNs. The [storage test](../storage/ufs-boot.sh)
uses that build as its negative control before adding its own write probe.

After link startup the firmware registers the standard 4 KiB HCI page with
the EDK II non-discoverable MMIO adapter. UfsPciHcDxe, UfsPassThruDxe,
ScsiBusDxe and ScsiDiskDxe expose Block I/O to the partition and FAT drivers.
UFS adds no PCI bus. At ExitBootServices the firmware stops
both request lists and clears their addresses before the OS takes over DMA.
The SMMU reset policy is unchanged.

To boot without an SD card or initrd, supply a private raw LUN 0 with a
4Kn GPT and a FAT ESP containing `\EFI\BOOT\BOOTAA64.EFI` and its boot files.
The launcher opens both block layers read-only. Use disposable writable
storage for installation or write tests.

```sh
timeout 300s bash firmware/run.sh "$work" ufs /private/lun0.raw
```

The base build has no enrolled keys. For MicrosoftOnly, run
`bash lab/microsoft.sh "$work" "$archive"` on the fresh build with the
[Microsoft AArch64 Secure Boot archive](https://github.com/microsoft/secureboot_objects/releases/tag/v1.7.2)
specified by that script. Use its rebuilt `out/uefi.kernel` with the same
launcher or `lab/capture.py --transport ufs`. Keep test keys in a separate
build. Check Secure Boot, the UFS device and GPT partition path, and entry
into the signed image separately from Windows driver binding and disk I/O.
See [storage](../storage/README.md) for the six-LUN layout.

The source-only SDCC2 driver stops at ExitBootServices. Continued access from
Windows needs an OS storage path or a fully loaded RAM disk. The in-memory
EDK II variable store supports runtime access but loses even NV data on reset.
The probe exercises physical-mode runtime services before SetVirtualAddressMap.
The default profile has no TPM, enrolled Secure Boot key, native display driver
or hardware validation. Do not flash this lab image.
