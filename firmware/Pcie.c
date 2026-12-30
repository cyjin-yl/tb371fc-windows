// SPDX-License-Identifier: BSD-2-Clause-Patent
// RC0 only, gated by the QEMU-specific two-bus ECAM contract.
#include <PiDxe.h>
#include <Guid/Fdt.h>
#include <Library/BaseMemoryLib.h>
#include <Library/DebugLib.h>
#include <Library/IoLib.h>
#include <Library/TimerLib.h>
#include <Library/UefiLib.h>
#include <Protocol/AcpiTable.h>
#include <libfdt.h>

#define GCC     0x00100000
#define PARF    0x01c00000
#define PHY     0x01c06000
#define GPIO79  0x0f94f000
#define DBI     0x60000000
#define IATU    0x60001000
#define CONF    0x60100000
#define MEM     0x60400000
#define ECAM    0x68000000
#define WLAN    (ECAM + SIZE_1MB)

STATIC UINT8 Mcfg[] = {
#include "Mcfg.inc"
};
STATIC UINT8 PcieSsdt[] = {
#include "Pcie.inc"
};
STATIC CONST struct {
  UINT16 Offset;
  UINT8  Value;
} Sequence[] = {
#include "PciePhy.inc"
};

STATIC
BOOLEAN
WaitBits (UINTN Reg, UINT32 Mask, UINT32 Value)
{
  for (UINTN Retry = 0; Retry < 10000; Retry++) {
    if ((MmioRead32 (Reg) & Mask) == Value) {
      return TRUE;
    }
    MicroSecondDelay (1);
  }
  DEBUG ((DEBUG_ERROR, "PCIe0 timeout at 0x%lx\n", Reg));
  return FALSE;
}

STATIC
BOOLEAN
Outbound (UINTN Base, UINT32 Type, UINT32 Start, UINT32 Size, UINT32 Target)
{
  MmioWrite32 (Base + 4, 0);
  MmioWrite32 (Base, Type);
  MmioWrite32 (Base + 8, Start);
  MmioWrite32 (Base + 12, 0);
  MmioWrite32 (Base + 16, Start + Size - 1);
  MmioWrite32 (Base + 20, Target);
  MmioWrite32 (Base + 24, 0);
  MmioWrite32 (Base + 4, BIT31);
  return WaitBits (Base + 4, BIT31, BIT31);
}

STATIC
EFI_STATUS
StartRootPort (VOID)
{
  STATIC CONST UINT32 Sources[] = { 0x6b038, 0x6f014 };
  STATIC CONST UINT32 Resets[] = { 0x6b000, 0x6c01c };

  MmioWrite32 (GPIO79 + 4, 0);
  MmioWrite32 (GPIO79, BIT9);
  MmioWrite32 (GCC + 0x6b004, 0);
  if (!WaitBits (GCC + 0x6b004, BIT31, BIT31)) {
    return EFI_TIMEOUT;
  }
  for (UINTN Index = 0; Index < ARRAY_SIZE (Sources); Index++) {
    MmioWrite32 (GCC + Sources[Index] + 4, 1);
    MmioWrite32 (GCC + Sources[Index], 1);
    if (!WaitBits (GCC + Sources[Index], BIT0, 0)) {
      return EFI_TIMEOUT;
    }
  }
  MmioOr32 (GCC + 0x52008, 0x2f);
  MmioWrite32 (GCC + 0x8c004, 1);
  MmioWrite32 (GCC + 0x6f02c, 1);
  if (!WaitBits (GCC + 0x6b024, BIT31, 0)) {
    return EFI_TIMEOUT;
  }
  for (UINTN Index = 0; Index < ARRAY_SIZE (Resets); Index++) {
    MmioWrite32 (GCC + Resets[Index], 1);
    MicroSecondDelay (1000);
    MmioWrite32 (GCC + Resets[Index], 0);
    MicroSecondDelay (1000);
  }
  MmioWrite32 (PARF + 0x1000, 4);
  MmioWrite32 (PARF + 0x40, 0);
  MmioWrite32 (PARF + 0x350, 0);
  MmioWrite32 (PARF, 0x365e);
  MmioWrite32 (PARF + 0x174, BIT4);
  MmioWrite32 (PARF + 0x358, SIZE_64MB);
  MmioWrite32 (PARF + 0x1a8, BIT31);
  for (UINTN Index = 0; Index < ARRAY_SIZE (Sequence); Index++) {
    MmioWrite32 (PHY + Sequence[Index].Offset, Sequence[Index].Value);
  }
  MmioOr32 (GCC + 0x52008, BIT4);
  if (!WaitBits (PHY + 0x814, BIT6, 0)) {
    return EFI_TIMEOUT;
  }
  MmioWrite32 (GPIO79 + 4, BIT1);
  MmioWrite32 (PARF + 0x1b0, BIT8);
  if (!WaitBits (PARF + 0x1b0, 0x3f, 0x11) || !WaitBits (DBI + 0x80, BIT29, BIT29)) {
    return EFI_TIMEOUT;
  }
  MmioWrite32 (DBI + 0x18, 0x00010100);
  if (!Outbound (IATU, 4, CONF, SIZE_4KB, BIT24) ||
      !Outbound (IATU + 0x200, 0, MEM, SIZE_2MB, MEM)) {
    return EFI_TIMEOUT;
  }
  if ((MmioRead32 (ECAM) != 0x010817cb) || (MmioRead32 (WLAN) != 0x110117cb) ||
      (MmioRead32 (WLAN + 0x2c) != 0x010817cb)) {
    return EFI_DEVICE_ERROR;
  }
  // Type 1 memory window and 64-bit BAR0. Leave bus mastering disabled.
  MmioWrite32 (ECAM + 0x20, 0x60506040);
  MmioWrite32 (WLAN + 0x14, 0);
  MmioWrite32 (WLAN + 0x10, MEM);
  MmioWrite16 (ECAM + 4, BIT1);
  MmioWrite16 (WLAN + 4, BIT1);
  if ((MmioRead32 (WLAN + 0x10) != (MEM | BIT2)) || (MmioRead32 (MEM + 0x10) & 0xff) != 128) {
    return EFI_DEVICE_ERROR;
  }
  return EFI_SUCCESS;
}

EFI_STATUS
InstallPcie (EFI_ACPI_TABLE_PROTOCOL *Acpi)
{
  STATIC CONST UINT32 Resources[] = {
    0, PARF, 0, 0x3000, 0, PHY, 0, 0x1000, 0, DBI, 0, 0x2000,
    0, CONF, 0, SIZE_1MB, 0, MEM, 0, SIZE_2MB, 0, ECAM, 0, SIZE_2MB
  };
  VOID          *Fdt;
  CONST fdt32_t *Reg;
  CONST CHAR8   *State;
  INT32         Node, Len;
  UINTN         McfgKey, Key;
  EFI_STATUS    Status;

  Status = EfiGetSystemConfigurationTable (&gFdtTableGuid, &Fdt);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  Node = fdt_path_offset (Fdt, "/soc/pcie@1c00000");
  if (Node == -FDT_ERR_NOTFOUND) {
    return EFI_SUCCESS;
  }
  if ((Node < 0) || (fdt_node_check_compatible (Fdt, 0, "qemu,tb371fc") != 0) ||
      (fdt_node_check_compatible (Fdt, Node, "qemu,tb371fc-rc0-ecam") != 0)) {
    return EFI_UNSUPPORTED;
  }
  State = fdt_getprop (Fdt, Node, "status", &Len);
  if ((State == NULL) || (Len != sizeof ("okay")) || (CompareMem (State, "okay", Len) != 0)) {
    return EFI_UNSUPPORTED;
  }
  Reg = fdt_getprop (Fdt, Node, "reg", &Len);
  if ((Reg == NULL) || (Len != sizeof (Resources))) {
    return EFI_UNSUPPORTED;
  }
  for (UINTN Index = 0; Index < ARRAY_SIZE (Resources); Index++) {
    if (fdt32_to_cpu (Reg[Index]) != Resources[Index]) {
      return EFI_UNSUPPORTED;
    }
  }
  Status = StartRootPort ();
  if (EFI_ERROR (Status)) {
    return Status;
  }
  Status = Acpi->InstallAcpiTable (Acpi, Mcfg, sizeof (Mcfg), &McfgKey);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  Status = Acpi->InstallAcpiTable (Acpi, PcieSsdt, sizeof (PcieSsdt), &Key);
  if (EFI_ERROR (Status)) {
    Acpi->UninstallAcpiTable (Acpi, McfgKey);
  }
  return Status;
}
