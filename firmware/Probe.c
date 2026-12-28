// SPDX-License-Identifier: BSD-2-Clause-Patent
// Separate BOOTAA64.EFI. Exercise the installed interfaces as an OS loader.
#include <Uefi.h>
#include <Guid/Acpi.h>
#include <Guid/Fdt.h>
#include <Guid/SmBios.h>
#include <IndustryStandard/Acpi64.h>
#include <IndustryStandard/SmBios.h>
#include <Library/BaseLib.h>
#include <Library/BaseMemoryLib.h>
#include <Library/DebugLib.h>
#include <Library/MemoryAllocationLib.h>
#include <Library/SerialPortLib.h>
#include <Library/UefiBootServicesTableLib.h>
#include <Library/UefiLib.h>
#include <Library/UefiRuntimeServicesTableLib.h>
#include <Protocol/GraphicsOutput.h>

#define CHECK(Test) do { if (!(Test)) { \
  DEBUG ((DEBUG_ERROR, "TB-PROBE failed at line %d\n", __LINE__)); \
  return EFI_COMPROMISED_DATA; } } while (FALSE)

STATIC
BOOLEAN
Valid (EFI_ACPI_DESCRIPTION_HEADER *Table)
{
  return (Table != NULL) && (Table->Length >= sizeof (*Table)) &&
         (Table->Length <= SIZE_64KB) && (CalculateSum8 ((UINT8 *)Table, Table->Length) == 0);
}

STATIC
EFI_STATUS
CheckAcpi (VOID)
{
  EFI_ACPI_6_4_ROOT_SYSTEM_DESCRIPTION_POINTER *Root;
  EFI_ACPI_DESCRIPTION_HEADER *Xsdt, *Table, *Dsdt;
  EFI_ACPI_6_4_FIXED_ACPI_DESCRIPTION_TABLE *Fadt;
  EFI_ACPI_6_4_GENERIC_TIMER_DESCRIPTION_TABLE *Timer;
  EFI_ACPI_6_4_GIC_STRUCTURE *Cpu;
  EFI_ACPI_6_4_GIC_DISTRIBUTOR_STRUCTURE *Dist;
  EFI_ACPI_6_4_GICR_STRUCTURE *Redist;
  UINTN Offset, Index;
  UINT8 Found = 0;
  VOID  *Fdt;

  CHECK (EfiGetSystemConfigurationTable (&gFdtTableGuid, &Fdt) == EFI_NOT_FOUND);
  CHECK (!EFI_ERROR (EfiGetSystemConfigurationTable (&gEfiAcpiTableGuid, (VOID **)&Root)));
  CHECK ((Root->Signature == SIGNATURE_64 ('R','S','D',' ','P','T','R',' ')) &&
         (Root->Length == sizeof (*Root)) && (CalculateSum8 ((UINT8 *)Root, 20) == 0) &&
         (CalculateSum8 ((UINT8 *)Root, Root->Length) == 0));
  Xsdt = (VOID *)(UINTN)Root->XsdtAddress;
  CHECK (Valid (Xsdt) && (Xsdt->Signature == SIGNATURE_32 ('X','S','D','T')));
  for (Offset = sizeof (*Xsdt); Offset + 8 <= Xsdt->Length; Offset += 8) {
    Table = (VOID *)(UINTN)ReadUnaligned64 ((UINT64 *)((UINT8 *)Xsdt + Offset));
    CHECK (Valid (Table));
    switch (Table->Signature) {
      case SIGNATURE_32 ('S','S','D','T'):
        if (CompareMem (&Table->OemTableId, "TB37UFS0", 8) == 0) {
          DEBUG ((DEBUG_ERROR, "TB-PROBE UFS0 SSDT checksum verified\n"));
        }
        break;
      case SIGNATURE_32 ('F','A','C','P'):
        Fadt = (VOID *)Table;
        CHECK ((Table->Length == sizeof (*Fadt)) && (Fadt->Flags & BIT20) && (Fadt->ArmBootArch == 1));
        Dsdt = (VOID *)(UINTN)Fadt->XDsdt;
        CHECK (Valid (Dsdt) && (Dsdt->Signature == SIGNATURE_32 ('D','S','D','T')));
        Found |= BIT0;
        break;
      case SIGNATURE_32 ('G','T','D','T'):
        Timer = (VOID *)Table;
        CHECK ((Table->Length == sizeof (*Timer)) && (Timer->NonSecurePL1TimerGSIV == 30) &&
               (Timer->VirtualTimerGSIV == 27) && (Timer->NonSecurePL2TimerGSIV == 28));
        Found |= BIT1;
        break;
      case SIGNATURE_32 ('A','P','I','C'):
        CHECK (Table->Length == sizeof (EFI_ACPI_6_4_MULTIPLE_APIC_DESCRIPTION_TABLE_HEADER) +
               8 * sizeof (*Cpu) + sizeof (*Dist) + sizeof (*Redist));
        Cpu = (VOID *)((EFI_ACPI_6_4_MULTIPLE_APIC_DESCRIPTION_TABLE_HEADER *)Table + 1);
        for (Index = 0; Index < 8; ++Index) {
          CHECK ((Cpu[Index].Type == EFI_ACPI_6_4_GIC) && (Cpu[Index].Length == sizeof (*Cpu)) &&
                 (Cpu[Index].Flags & BIT0) && (Cpu[Index].AcpiProcessorUid == Index) &&
                 (Cpu[Index].MPIDR == (Index << 8)));
        }
        Dist = (VOID *)(Cpu + 8);
        Redist = (VOID *)(Dist + 1);
        CHECK ((Dist->Type == EFI_ACPI_6_4_GICD) && (Dist->GicVersion == 3) &&
               (Dist->PhysicalBaseAddress == 0x17a00000) && (Redist->Type == EFI_ACPI_6_4_GICR) &&
               (Redist->DiscoveryRangeBaseAddress == 0x17a60000) && (Redist->DiscoveryRangeLength == SIZE_1MB));
        Found |= BIT2;
        break;
    }
  }
  CHECK ((Found == 7) && (Offset == Xsdt->Length));
  return EFI_SUCCESS;
}

STATIC
EFI_STATUS
CheckSmbios (VOID)
{
  SMBIOS_TABLE_3_0_ENTRY_POINT *Entry;
  SMBIOS_STRUCTURE *Header;
  UINT8 *Ptr, *End;
  UINT32 Found = 0;

  CHECK (!EFI_ERROR (EfiGetSystemConfigurationTable (&gEfiSmbios3TableGuid, (VOID **)&Entry)));
  CHECK ((CompareMem (Entry->AnchorString, "_SM3_", 5) == 0) &&
         (Entry->EntryPointLength == sizeof (*Entry)) && (CalculateSum8 ((UINT8 *)Entry, sizeof (*Entry)) == 0));
  Ptr = (UINT8 *)(UINTN)Entry->TableAddress;
  End = Ptr + Entry->TableMaximumSize;
  while (End - Ptr >= (INTN)sizeof (*Header)) {
    Header = (VOID *)Ptr;
    CHECK ((Header->Length >= sizeof (*Header)) && (Header->Length <= End - Ptr));
    Ptr += Header->Length;
    if (Header->Type == 127) {
      CHECK ((Found & (BIT0 | BIT1 | BIT4 | BIT16 | BIT17)) == (BIT0 | BIT1 | BIT4 | BIT16 | BIT17));
      return EFI_SUCCESS;
    }
    if (Header->Type < 32) {
      Found |= 1U << Header->Type;
    }
    if (Header->Type == 0) {
      STATIC CONST CHAR8 Strings[] = "EDK II\0" "tb371fc-min\0" "12/27/2026\0";
      SMBIOS_TABLE_TYPE0 *Bios = (VOID *)Header;

      CHECK ((Header->Length >= sizeof (*Bios)) && (Bios->Vendor == 1) &&
             (Bios->BiosVersion == 2) && (Bios->BiosReleaseDate == 3));
      // Include both trailing NULs. A numeric date must not extend an escape.
      CHECK ((End - Ptr >= (INTN)sizeof (Strings)) && (CompareMem (Ptr, Strings, sizeof (Strings)) == 0));
    }
    if (Header->Type == 1) {
      CHECK ((End - Ptr >= 15) && (CompareMem (Ptr, "Lenovo\0TB371FC\0", 15) == 0));
    }
    while ((End - Ptr >= 2) && ((Ptr[0] != 0) || (Ptr[1] != 0))) {
      Ptr++;
    }
    CHECK (End - Ptr >= 2);
    Ptr += 2;
  }
  return EFI_COMPROMISED_DATA;
}

#define UART(Text) SerialPortWrite ((UINT8 *)(Text), sizeof (Text) - 1)

EFI_STATUS
EFIAPI
UefiMain (EFI_HANDLE Image, EFI_SYSTEM_TABLE *SystemTable)
{
  EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop;
  EFI_GRAPHICS_OUTPUT_MODE_INFORMATION *Info;
  EFI_MEMORY_DESCRIPTOR *Map;
  EFI_STATUS Status;
  EFI_GUID Guid = { 0xd054bddb, 0x8405, 0x4bca, { 0x83,0x56,0xa2,0xa8,0x63,0x44,0x96,0xb2 } };
  UINT32 Attributes = EFI_VARIABLE_NON_VOLATILE | EFI_VARIABLE_BOOTSERVICE_ACCESS | EFI_VARIABLE_RUNTIME_ACCESS;
  UINT32 Value = 0x371fc, Version, Flags;
  UINTN Key, DescSize, Size, Capacity;

  CHECK (!EFI_ERROR (CheckAcpi ()));
  CHECK (!EFI_ERROR (CheckSmbios ()));
  UART ("TB-PROBE SMBIOS type 0: EDK II / tb371fc-min / 12/27/2026 verified\r\n");
  CHECK (!EFI_ERROR (gBS->LocateProtocol (&gEfiGraphicsOutputProtocolGuid, NULL, (VOID **)&Gop)));
  Info = Gop->Mode->Info;
  CHECK ((Info->HorizontalResolution == 2944) && (Info->VerticalResolution == 1840) &&
         (Info->PixelsPerScanLine == 2944) && (Info->PixelFormat == PixelBlueGreenRedReserved8BitPerColor) &&
         (Gop->Mode->FrameBufferBase == 0x9c000000) && (Gop->Mode->FrameBufferSize == 11776 * 1840));
  CHECK (!EFI_ERROR (gRT->SetVariable (L"TbProbe", &Guid, Attributes, sizeof (Value), &Value)));
  UART ("TB-PROBE ACPI SMBIOS3 GOP verified\r\n");
  Size = 0;
  CHECK (gBS->GetMemoryMap (&Size, NULL, &Key, &DescSize, &Version) == EFI_BUFFER_TOO_SMALL);
  Capacity = Size + 16 * DescSize;
  Map = AllocatePool (Capacity);
  CHECK (Map != NULL);
  do {
    Size = Capacity;
    Status = gBS->GetMemoryMap (&Size, Map, &Key, &DescSize, &Version);
    if (EFI_ERROR (Status)) {
      UART ("TB-PROBE memory map failed\r\n");
      CpuDeadLoop ();
    }
    Status = gBS->ExitBootServices (Image, Key);
  } while (Status == EFI_INVALID_PARAMETER);

  if (!EFI_ERROR (Status)) {
    Value = 0;
    Size = sizeof (Value);
    Status = gRT->GetVariable (L"TbProbe", &Guid, &Flags, &Size, &Value);
    if (!EFI_ERROR (Status) && (Flags == Attributes) && (Size == sizeof (Value)) && (Value == 0x371fc) &&
        !EFI_ERROR (gRT->SetVariable (L"TbProbe", &Guid, Attributes, 0, NULL)) &&
        (gRT->GetVariable (L"TbProbe", &Guid, NULL, &Size, &Value) == EFI_NOT_FOUND)) {
      UART ("TB-PROBE ExitBootServices runtime variables verified\r\n");
      gRT->ResetSystem (EfiResetShutdown, EFI_SUCCESS, 0, NULL);
    }
  }
  UART ("TB-PROBE exit or runtime service failed\r\n");
  CpuDeadLoop ();
  return EFI_DEVICE_ERROR;
}
