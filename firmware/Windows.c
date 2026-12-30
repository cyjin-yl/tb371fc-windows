// SPDX-License-Identifier: BSD-2-Clause-Patent
// Board data for the eight-core, 8 GiB qemu-tb371fc machine with SMC PSCI.
#include <PiDxe.h>
#include <Guid/Fdt.h>
#include <IndustryStandard/Acpi64.h>
#include <IndustryStandard/SmBios.h>
#include <Library/BaseMemoryLib.h>
#include <Library/UefiBootServicesTableLib.h>
#include <Protocol/AcpiTable.h>
#include <Protocol/Smbios.h>

EFI_STATUS InstallUfs (EFI_ACPI_TABLE_PROTOCOL *Acpi);
EFI_STATUS InstallPcie (EFI_ACPI_TABLE_PROTOCOL *Acpi);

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
  Status = InstallSmbios (Smbios);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  // BootLoaderDataDxe already consumed /chosen. Give the OS just ACPI.
  return gBS->InstallConfigurationTable (&gFdtTableGuid, NULL);
}
