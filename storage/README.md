# Synthetic TB371FC storage

Run in a private Linux workspace. Keep inputs, generated media, guest logs and
QEMU arguments outside the repository. Use Python 3.10+, dosfstools, mtools,
ntfs-3g, wimtools and a sparse-file filesystem supporting SEEK_DATA/SEEK_HOLE.
No mounts, loop devices, block-device inputs or tablet access are needed.

```sh
python3 storage/media.py /work/private/fresh > /work/private/drives.json
```

The destination must be new. A failed build can leave an incomplete directory.
Use another new destination. The default creates **filesystem fixtures only**.
To prepare boot media, supply `--winpe /work/private/arm64-pe` pointing to a
prepared, self-contained ARM64 WinPE tree with `EFI/BOOT/BOOTAA64.EFI`,
`EFI/Microsoft/Boot/BCD`, `Boot/boot.sdi`, `sources/boot.wim` and any supporting
boot files. Use a BCD targeting the boot device, with no fixed disk identity.
The builder checks the EFI machine type and WIM readability. The private
provider must supply the intended boot index, BCD and drivers. Their behavior
can only be validated by booting. Do not put installation files in this tree.

The command emits a JSON argv array for **qemu-tb371fc**. Pass the arguments
as individual strings to the board launcher. If it already supplies `-M`, merge
`sdcc2-reference=on,sdcc2-drive=sd,ufs-enabled=on` into its `tb371fc` machine argument and
append the array from index 2. Retain explicit `read-only` on both nodes of the
SD card and LUNs 1–5. The required QEMU tree provides
`tb371fc/tests/storage_rig.py`. An older build rejecting read-only SD
cannot run this profile. Do not substitute a writable overlay. Use the same
private files for a cold reboot test, and generate a new set per independent run.

For the lab integration set `PYTHONPATH` to the Windows repository root and
use `lab/capture.py --transport synthetic --media /work/private/fresh/sd.raw`
with the lab firmware, hash and output arguments. This mode calls `devices()`
directly. The single-volume `sd` and `ufs` transports stay read-only. Never
pass a standalone FAT volume from `lab/prepare.py` as a synthetic disk set.

* SDCC2 gets a 2 GiB SDSC card with 512-byte sectors and a FAT32 ESP. Select
  its removable-media path explicitly to test SD boot.
* UFS gets six independent 4096-byte logical and physical sector disks with
  new GUIDs and primary/backup GPTs. LUN 0 has a FAT32 ESP, a 16 MiB MSR and
  an empty NTFS TBWIN partition. Select the UFS ESP explicitly for UFS boot.
  Both ESPs receive the same PE files. The five ancillary LUNs have empty
  GPTs and are read-only, including LUN 5 as an extra isolation measure.
  Only the [six capacities](https://github.com/stepheneasyshot/TB37FC_Win11/blob/29d0e77eb8aebaea8a542e8df305035b197e3e98/docs/data/edl-2026-12-19/lun-geometry.csv)
  are modeled here. No factory contents, boot-LU assignments, UFS provisioning
  or physical write-protection descriptors are reconstructed.
* Optional `--install-wim /work/private/install.wim` puts the installation
  image only on the UFS ESP, so deployment can proceed after firmware SD
  services disappear. The ESP grows with the payload. Above 4 GiB minus one
  byte, wimlib splits at 3800 MiB and verifies the set. Every piece must fit
  FAT32. Keep all pieces together for [DISM /Apply-Image with /SWMFile](https://learn.microsoft.com/en-us/windows-hardware/manufacture/desktop/split-a-windows-image--wim--file-to-span-across-multiple-dvds?view=windows-11).
  The PE boot WIM stays whole and must fit the SD ESP. This tool never applies
  Windows to a partition or creates an installed-system BCD.

## Boot an EFI application from UFS alone

Use the [firmware lab prerequisites](../firmware/README.md) and a fresh build
directory. The wrapper checks UFS registration and all four drivers in the
generated DSC and FDF. With built-in UFS it keeps the firmware implementation
and temporarily omits those drivers from the control firmware volume. On a
link-only baseline it saves the original kernel and adds the drivers in the
private build. A partial stack stops the build. With built-in drivers, Git
applies only the two probe files from `ufs-boot.patch`. Both paths keep the
ESP write test confined to the private test application.

The boot kernel registers the DT-checked UFS controller with EDK II after
link startup. Its non-discoverable MMIO adapter, UFS PassThru,
SCSI bus and disk drivers expose Block I/O to the existing partition and FAT
drivers. The controller stays on the board MMIO path. No PCI device is added
to QEMU. Firmware stops its request lists at ExitBootServices.

```sh
JOBS=4 bash storage/ufs-boot.sh /work/ufs-fw
python3 storage/ufs_boot.py --work /work/ufs-fw --out /work/ufs-result \
    --source /work/qemu --qemu /work/build/qemu-system-aarch64
```

The runner attaches only six fresh UFS LUNs. The link-only kernel must fail
to find a filesystem. The second run must discover all six LUNs and execute
`\\EFI\\BOOT\\BOOTAA64.EFI` on the LUN 0 GPT ESP. The test application changes
a preallocated random 4096-byte file on its own boot volume. The host checks
every byte after shutdown. The probe also checks ACPI, GOP, runtime variables
and release of both request lists. Logs stay in the new private output directory.

For a separate WinPE trial use `out/uefi.kernel` from this build and the
private boot disk with the lab UFS transport. The disposable probe requires
its own test file. It does not exercise Microsoft boot code or StorUFS.

## Verification boundaries

```sh
cd storage
LARGE_TEST_WIM=/work/private/large-synthetic.wim python3 -m unittest -v test_media
python3 qtest.py --source /work/qemu --qemu /work/build/qemu-system-aarch64
```

For the optional large case, capture more than 4 GiB of distinct files using
`wimlib-imagex capture` with `--compress=none`. The QTest uses disposable
fresh media, SDCC2 commands and UFS translated DMA, REPORT LUNS, READ CAPACITY,
primary and backup GPT reads, a LUN 0 gap write, flush and host readback, and
WRITE(10) with DATA PROTECT sense and unchanged sectors on LUNs 1–5. The
guarded TCG launcher checks the block graph with QMP before issuing I/O.
QTest does not execute firmware or Windows.

For **Windows evidence**, retain the QEMU revision, binary digest, exact
launcher arguments, disk GUIDs and uninterrupted boot log privately. Confirm
which EFI device supplied BOOTAA64.EFI. After ExitBootServices on the same
`-M tb371fc` run, mount the synthetic TBWIN volume and UFS ESP by their GPT
identities. Run `storufs.ps1` from the ESP in ARM64 Windows or WinPE with
PowerShell, WMI and StorageWMI. It binds a running `storufs.sys` to the
`ACPI\QCOM24A5` controller, checks six associated LUNs against `tbdisks.txt`,
then creates a unique file on TBWIN, flushes and reads it back. Save its JSON
with the guest console capture. After clean shutdown and a cold boot from the
same media, read that named file again and match the LUN 0 GUID. Missing CIM
providers, an unbound service, wrong disk identity or sector sizes, and lost
writes leave acceptance open. A WinPE result alone cannot establish an
installed Windows boot. No script output alone proves the machine of origin.

Check UFS0 enablement and dependencies, host `0x01d84000`, GIC SPI 265
(ACPI GSI 297), GCC/PHY/link state and SID `0xe0` DMA mappings when debugging.
The optional QEMU direct-kernel SMMU handoff profile does not prove a firmware
handoff. References include [the board model](https://github.com/cyjin-yl/qemu-tb371fc/blob/094cd1b4cdd1a1a6856893e2b184d4af211f45b4/tb371fc/docs/ufs-sm8250.md),
[the same-board report](https://github.com/stepheneasyshot/TB37FC_Win11/blob/29d0e77eb8aebaea8a542e8df305035b197e3e98/docs/stage4-winpe-usb-2026-12-19.md)
and [Microsoft StorUFS](https://learn.microsoft.com/en-us/windows-hardware/drivers/storage/storufs-feature-support).
