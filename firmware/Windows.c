// SPDX-License-Identifier: BSD-2-Clause-Patent
// Board data for the eight-core, 8 GiB qemu-tb371fc machine with SMC PSCI.
#include <PiDxe.h>
#include <Guid/Fdt.h>
#include <IndustryStandard/Acpi64.h>
#include <IndustryStandard/SmBios.h>
#include <Library/BaseLib.h>
#include <Library/BaseMemoryLib.h>
#include <Library/DebugLib.h>
#include <Library/UefiBootServicesTableLib.h>
#include <Library/UefiLib.h>
#include <Protocol/AcpiTable.h>
#include <Protocol/Smbios.h>
#include <libfdt.h>

EFI_STATUS InstallUfs (EFI_ACPI_TABLE_PROTOCOL *Acpi);
EFI_STATUS InstallPcie (EFI_ACPI_TABLE_PROTOCOL *Acpi);

// Only the generated board FDT is a trusted source of executable AML.
STATIC
EFI_STATUS
InstallTpm (EFI_ACPI_TABLE_PROTOCOL *Acpi)
{
  VOID          *Fdt;
  INT32         Node, Len, SsdtLen, TpmLen;
  CONST fdt32_t *Reg;
  CONST UINT8   *Ssdt, *Tpm;
  UINTN         TpmKey, Key;
  EFI_STATUS    Status;

  Status = EfiGetSystemConfigurationTable (&gFdtTableGuid, &Fdt);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  Node = fdt_path_offset (Fdt, "/soc/tpm@6b000000");
  if (Node == -FDT_ERR_NOTFOUND) {
    return EFI_SUCCESS;
  }
  if ((Node < 0) || (fdt_node_check_compatible (Fdt, 0, "qemu,tb371fc") != 0) ||
      (fdt_node_check_compatible (Fdt, Node, "tcg,tpm-tis-mmio") != 0)) {
    return EFI_UNSUPPORTED;
  }
  Reg = fdt_getprop (Fdt, Node, "reg", &Len);
  if ((Reg == NULL) || (Len != 16) || (Reg[0] != 0) || (fdt32_to_cpu (Reg[1]) != 0x6b000000) ||
      (Reg[2] != 0) || (fdt32_to_cpu (Reg[3]) != 0x5000)) {
    return EFI_UNSUPPORTED;
  }
  // Validate both before publishing either. FDT properties are only 4-byte aligned.
  Ssdt = fdt_getprop (Fdt, Node, "qemu,acpi-ssdt", &SsdtLen);
  Tpm  = fdt_getprop (Fdt, Node, "qemu,acpi-tpm2", &TpmLen);
  if ((Ssdt == NULL) || (SsdtLen <= 36) || (SsdtLen > 4096) ||
      (CompareMem (Ssdt, "SSDT", 4) != 0) || (CompareMem (Ssdt + 16, "TB37TPM0", 8) != 0) ||
      (ReadUnaligned32 ((CONST UINT32 *)(Ssdt + 4)) != (UINT32)SsdtLen) ||
      (CalculateSum8 (Ssdt, SsdtLen) != 0) ||
      (Tpm == NULL) || (TpmLen != 64) || (CompareMem (Tpm, "TPM2", 4) != 0) ||
      (CompareMem (Tpm + 16, "TB37TPM2", 8) != 0) ||
      (ReadUnaligned32 ((CONST UINT32 *)(Tpm + 4)) != 64) || (Tpm[8] != 4) ||
      (ReadUnaligned32 ((CONST UINT32 *)(Tpm + 48)) != 6) || (CalculateSum8 (Tpm, TpmLen) != 0)) {
    return EFI_COMPROMISED_DATA;
  }
  Status = Acpi->InstallAcpiTable (Acpi, (VOID *)Tpm, TpmLen, &TpmKey);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  Status = Acpi->InstallAcpiTable (Acpi, (VOID *)Ssdt, SsdtLen, &Key);
  if (EFI_ERROR (Status)) {
    Acpi->UninstallAcpiTable (Acpi, TpmKey);
  } else {
    DEBUG ((DEBUG_ERROR, "TB371FC installed TPM2 FIFO and TB37TPM0 SSDT\n"));
  }
  return Status;
}

STATIC UINT8 Dsdt[] = {
#include "Dsdt.inc"
};

#pragma pack(1)
typedef struct {
  EFI_ACPI_6_4_MULTIPLE_APIC_DESCRIPTION_TABLE_HEADER  Madt;
  EFI_ACPI_6_4_GIC_STRUCTURE                           Cpu[8];
  EFI_ACPI_6_4_GIC_DISTRIBUTOR_STRUCTURE               Distributor;
  EFI_ACPI_6_4_GICR_STRUCTURE                          Redistributors;
} BOARD_MADT;
#pragma pack()

STATIC
EFI_STATUS
InstallTable (
  EFI_ACPI_TABLE_PROTOCOL      *Acpi,
  EFI_ACPI_DESCRIPTION_HEADER  *Header,
  UINT32                       Signature,
  UINT8                        Revision,
  UINT32                       Length
  )
{
  UINTN  Key;

  Header->Signature = Signature;
  Header->Revision  = Revision;
  Header->Length    = Length;
  CopyMem (Header->OemId, "LENOVO", 6);
  CopyMem (&Header->OemTableId, "TB371FC ", 8);
  Header->OemRevision     = 1;
  Header->CreatorId       = SIGNATURE_32 ('T','B','F','W');
  Header->CreatorRevision = 1;
  // AcpiTableDxe owns the copies, checksums and FADT to DSDT relocation.
  return Acpi->InstallAcpiTable (Acpi, Header, Length, &Key);
}

STATIC
EFI_STATUS
InstallAcpi (EFI_ACPI_TABLE_PROTOCOL *Acpi)
{
  EFI_ACPI_6_4_FIXED_ACPI_DESCRIPTION_TABLE    Fadt = { 0 };
  EFI_ACPI_6_4_GENERIC_TIMER_DESCRIPTION_TABLE Gtdt = { 0 };
  BOARD_MADT                                   Map = { 0 };
  EFI_STATUS                                   Status;
  UINTN                                        Key;
  UINT32                                       Index;

  Status = Acpi->InstallAcpiTable (Acpi, Dsdt, sizeof (Dsdt), &Key);
  if (EFI_ERROR (Status)) {
    return Status;
  }

  Fadt.Flags       = EFI_ACPI_6_4_HW_REDUCED_ACPI;
  Fadt.ArmBootArch = EFI_ACPI_6_4_ARM_PSCI_COMPLIANT;
  Fadt.MinorVersion = EFI_ACPI_6_4_FIXED_ACPI_DESCRIPTION_TABLE_MINOR_REVISION;
  Status = InstallTable (Acpi, &Fadt.Header, SIGNATURE_32 ('F','A','C','P'),
                         EFI_ACPI_6_4_FIXED_ACPI_DESCRIPTION_TABLE_REVISION, sizeof (Fadt));
  if (EFI_ERROR (Status)) {
    return Status;
  }

  // hw/arm/lenovo-tb371fc.c uses Aff1 for the CPU number, Aff0 always zero.
  for (Index = 0; Index < ARRAY_SIZE (Map.Cpu); ++Index) {
    Map.Cpu[Index].Type                     = EFI_ACPI_6_4_GIC;
    Map.Cpu[Index].Length                   = sizeof (Map.Cpu[0]);
    Map.Cpu[Index].AcpiProcessorUid         = Index;
    Map.Cpu[Index].Flags                    = EFI_ACPI_6_4_GIC_ENABLED;
    Map.Cpu[Index].VGICMaintenanceInterrupt = 25;
    Map.Cpu[Index].MPIDR                    = Index << 8;
    Map.Cpu[Index].ProcessorPowerEfficiencyClass = (Index >= 4);
  }

  Map.Distributor.Type                       = EFI_ACPI_6_4_GICD;
  Map.Distributor.Length                     = sizeof (Map.Distributor);
  Map.Distributor.PhysicalBaseAddress        = 0x17a00000;
  Map.Distributor.GicVersion                 = EFI_ACPI_6_4_GIC_V3;
  Map.Redistributors.Type                    = EFI_ACPI_6_4_GICR;
  Map.Redistributors.Length                  = sizeof (Map.Redistributors);
  Map.Redistributors.DiscoveryRangeBaseAddress = 0x17a60000;
  Map.Redistributors.DiscoveryRangeLength      = 0x100000;
  Status = InstallTable (Acpi, &Map.Madt.Header, SIGNATURE_32 ('A','P','I','C'),
                         EFI_ACPI_6_4_MULTIPLE_APIC_DESCRIPTION_TABLE_REVISION, sizeof (Map));
  if (EFI_ERROR (Status)) {
    return Status;
  }

  // System registers only. Low level PPIs 13, 14, 11 and 12 offset by 16.
  Gtdt.CntControlBasePhysicalAddress = MAX_UINT64;
  Gtdt.CntReadBasePhysicalAddress    = MAX_UINT64;
  Gtdt.SecurePL1TimerGSIV            = 29;
  Gtdt.NonSecurePL1TimerGSIV         = 30;
  Gtdt.VirtualTimerGSIV              = 27;
  Gtdt.NonSecurePL2TimerGSIV         = 28;
  Gtdt.SecurePL1TimerFlags    = EFI_ACPI_6_4_GTDT_TIMER_FLAG_TIMER_INTERRUPT_POLARITY;
  Gtdt.NonSecurePL1TimerFlags = Gtdt.SecurePL1TimerFlags;
  Gtdt.VirtualTimerFlags      = Gtdt.SecurePL1TimerFlags;
  Gtdt.NonSecurePL2TimerFlags = Gtdt.SecurePL1TimerFlags;
  return InstallTable (Acpi, &Gtdt.Header, SIGNATURE_32 ('G','T','D','T'),
                       EFI_ACPI_6_4_GENERIC_TIMER_DESCRIPTION_TABLE_REVISION, sizeof (Gtdt));
}

// Each formatted record is immediately followed by its double-NUL string set.
// No physical serial numbers, UUIDs, keys or firmware dumps are used.
#define RECORD(Name, Number, Strings, ...) \
  STATIC struct { SMBIOS_TABLE_TYPE##Number Data; CHAR8 Text[sizeof (Strings)]; } Name = { \
    { .Hdr = { Number, sizeof (SMBIOS_TABLE_TYPE##Number), 0 }, __VA_ARGS__ }, Strings \
  }

STATIC
EFI_STATUS
InstallSmbios (EFI_SMBIOS_PROTOCOL *Smbios)
{
  RECORD (Bios, 0, "EDK II\0" "tb371fc-min\0" "12/27/2026\0",
          .Vendor = 1, .BiosVersion = 2, .BiosReleaseDate = 3, .BiosSize = 111,
          .BIOSCharacteristicsExtensionBytes = { 0, BIT3 | BIT4 },
          .EmbeddedControllerFirmwareMajorRelease = 0xff,
          .EmbeddedControllerFirmwareMinorRelease = 0xff);
  RECORD (System, 1, "Lenovo\0TB371FC\0QEMU\0", .Manufacturer = 1, .ProductName = 2,
          .Version = 3, .WakeUpType = 2);
  RECORD (Cpu, 4, "SoC\0Qualcomm\0SM8250-AC (QEMU)\0", .Socket = 1,
          .ProcessorType = 3, .ProcessorFamily = 0xfe, .ProcessorFamily2 = 0x101,
          .ProcessorManufacturer = 2, .ProcessorVersion = 3, .Status = 0x41,
          .ProcessorUpgrade = 6, .L1CacheHandle = 0xffff, .L2CacheHandle = 0xffff,
          .L3CacheHandle = 0xffff, .CoreCount = 8, .EnabledCoreCount = 8, .ThreadCount = 8,
          .CoreCount2 = 8, .EnabledCoreCount2 = 8, .ThreadCount2 = 8, .ThreadEnabled = 8,
          .ProcessorCharacteristics = BIT2 | BIT3 | BIT9);
  RECORD (Array, 16, "\0", .Location = 3, .Use = 3, .MemoryErrorCorrection = 2,
          .MaximumCapacity = 8 * 1024 * 1024, .MemoryErrorInformationHandle = 0xfffe,
          .NumberOfMemoryDevices = 1);
  RECORD (Ram, 17, "Onboard\0", .MemoryErrorInformationHandle = 0xfffe,
          .TotalWidth = 0xffff, .DataWidth = 0xffff, .Size = 8192, .FormFactor = 5,
          .DeviceLocator = 1, .MemoryType = 2, .MemoryTechnology = 3,
          .VolatileSize = SIZE_8GB);
  EFI_SMBIOS_TABLE_HEADER *Records[] = {
    &Bios.Data.Hdr, &System.Data.Hdr, &Cpu.Data.Hdr, &Array.Data.Hdr, &Ram.Data.Hdr
  };
  EFI_SMBIOS_HANDLE Handle;
  EFI_STATUS        Status;
  UINTN             Index;

  for (Index = 0; Index < ARRAY_SIZE (Records); Index++) {
    Handle = SMBIOS_HANDLE_PI_RESERVED;
    Status = Smbios->Add (Smbios, NULL, &Handle, Records[Index]);
    if (EFI_ERROR (Status)) {
      return Status;
    }
    if (Records[Index] == &Array.Data.Hdr) {
      Ram.Data.MemoryArrayHandle = Handle;
    }
  }
  return EFI_SUCCESS;
}

EFI_STATUS
InstallWindowsTables (VOID)
{
  EFI_ACPI_TABLE_PROTOCOL *Acpi;
  EFI_SMBIOS_PROTOCOL     *Smbios;
  EFI_STATUS              Status;

  Status = gBS->LocateProtocol (&gEfiAcpiTableProtocolGuid, NULL, (VOID **)&Acpi);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  Status = gBS->LocateProtocol (&gEfiSmbiosProtocolGuid, NULL, (VOID **)&Smbios);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  Status = InstallAcpi (Acpi);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  Status = InstallUfs (Acpi);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  Status = InstallPcie (Acpi);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  Status = InstallTpm (Acpi);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  Status = InstallSmbios (Smbios);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  // BootLoaderDataDxe already consumed /chosen. Give the OS just ACPI.
  return gBS->InstallConfigurationTable (&gFdtTableGuid, NULL);
}
