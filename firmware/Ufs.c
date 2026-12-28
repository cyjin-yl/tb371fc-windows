// SPDX-License-Identifier: BSD-2-Clause-Patent
// Only for the generated qemu,tb371fc DT. UfsPassThruDxe owns DMA.
#include <PiDxe.h>
#include <Library/NonDiscoverableDeviceRegistrationLib.h>
#include <Library/UefiBootServicesTableLib.h>
#include <Guid/EventGroup.h>
#include <Guid/Fdt.h>
#include <Library/BaseMemoryLib.h>
#include <Library/DebugLib.h>
#include <Library/IoLib.h>
#include <Library/TimerLib.h>
#include <Library/UefiLib.h>
#include <Protocol/AcpiTable.h>
#include <libfdt.h>

#define GCC   0x00100000
#define HOST  0x01d84000
#define PHY   0x01d87000
#define IS    (HOST + 0x20)
#define HCS   (HOST + 0x30)
#define HCE   (HOST + 0x34)

STATIC UINT8 UfsSsdt[] = {
#include "Ufs.inc"
};

STATIC CONST struct {
  UINT16 Offset;
  UINT8  Value;
} PhyInit[] = {
#include "Qmp.inc"
};

STATIC
BOOLEAN
WaitBits (UINTN Reg, UINT32 Mask, UINT32 Value)
{
  for (UINTN Retry = 0; Retry < 1000; Retry++) {
    if ((MmioRead32 (Reg) & Mask) == Value) {
      return TRUE;
    }
    MicroSecondDelay (1);
  }
  DEBUG ((DEBUG_ERROR, "UFS0 timeout at 0x%lx\n", Reg));
  return FALSE;
}

STATIC
BOOLEAN
EnableClocks (CONST UINT32 *Offsets, UINTN Count)
{
  for (UINTN Index = 0; Index < Count; Index++) {
    MmioWrite32 (GCC + Offsets[Index], BIT0);
    if (!WaitBits (GCC + Offsets[Index], BIT31, 0)) {
      return FALSE;
    }
  }
  return TRUE;
}

STATIC
EFI_STATUS
StartLink (VOID)
{
  // AHB, AXI, aggregate AXI, UniPro, PHY auxiliary, reference, then TX/RX.
  STATIC CONST UINT32 Clocks[] = { 0x77018, 0x77010, 0x770cc, 0x7705c, 0x7709c, 0x8c000 };
  STATIC CONST UINT32 Lanes[] = { 0x7701c, 0x77020, 0x770b8 };

  MmioWrite32 (GCC + 0x77004, 0);  // release GDSC collapse
  if (!WaitBits (GCC + 0x77004, BIT31, BIT31) ||
      !WaitBits (GCC + 0x77000, BIT0, 0) ||
      !EnableClocks (Clocks, ARRAY_SIZE (Clocks))) {
    return EFI_TIMEOUT;
  }

  MmioWrite32 (HCE, 1);
  if (!WaitBits (HCS, BIT3, BIT3)) {
    return EFI_TIMEOUT;
  }
  for (UINTN Index = 0; Index < ARRAY_SIZE (PhyInit); Index++) {
    MmioWrite32 (PHY + PhyInit[Index].Offset, PhyInit[Index].Value);
  }
  MmioWrite32 (PHY + 0xc04, 1);  // PCS power
  MmioWrite32 (PHY + 0xc08, 0);  // release software reset
  MmioWrite32 (PHY + 0xc00, 1);  // start SERDES
  if (!WaitBits (PHY + 0xd80, BIT0, BIT0) || !EnableClocks (Lanes, ARRAY_SIZE (Lanes))) {
    return EFI_TIMEOUT;
  }

  // Poll DME_LINKSTARTUP. Leave IRQs masked, with no transfer lists owned by firmware.
  MmioWrite32 (HOST + 0x24, 0);
  MmioWrite32 (IS, BIT10);
  MmioWrite32 (HOST + 0x94, 0);
  MmioWrite32 (HOST + 0x98, 0);
  MmioWrite32 (HOST + 0x9c, 0);
  MmioWrite32 (HOST + 0x90, 0x16);
  if (!WaitBits (IS, BIT10, BIT10)) {
    return EFI_TIMEOUT;
  }
  MmioWrite32 (IS, BIT10);
  if (((MmioRead32 (HOST + 0x98) & 0xff) != 0) || ((MmioRead32 (HCS) & 0xf) != 0xf)) {
    return EFI_DEVICE_ERROR;
  }
  DEBUG ((DEBUG_INFO, "UFS0: PHY ready, link active, HCS=0x%x\n", MmioRead32 (HCS)));
  return EFI_SUCCESS;
}

STATIC
BOOLEAN
MatchesNode (VOID *Fdt, INT32 Node, CONST CHAR8 *Compatible, UINT32 Base, UINT32 Size)
{
  CONST fdt32_t *Reg;
  CONST CHAR8   *State;
  INT32         Len;

  if ((Node < 0) || (fdt_node_check_compatible (Fdt, Node, Compatible) != 0)) {
    return FALSE;
  }
  State = fdt_getprop (Fdt, Node, "status", &Len);
  if ((State != NULL) && ((Len != sizeof ("okay")) || (CompareMem (State, "okay", sizeof ("okay")) != 0))) {
    return FALSE;
  }
  Reg = fdt_getprop (Fdt, Node, "reg", &Len);
  return (Reg != NULL) && (Len == 16) && (Reg[0] == 0) && (fdt32_to_cpu (Reg[1]) == Base) &&
         (Reg[2] == 0) && (fdt32_to_cpu (Reg[3]) == Size);
}

// Boot Services memory containing the DXE request lists will be reclaimed.
STATIC
VOID
EFIAPI
StopUfsDma (EFI_EVENT Event, VOID *Context)
{
  MmioWrite32 (HOST + 0x24, 0);
  MmioWrite32 (HOST + 0x60, 0);
  MmioWrite32 (HOST + 0x80, 0);
  if ((MmioRead32 (HOST + 0x58) != 0) || (MmioRead32 (HOST + 0x78) != 0)) {
    // Cancel outstanding requests before the OS can reuse their buffers.
    MmioWrite32 (HCE, 0);
  }
  MmioWrite32 (HOST + 0x50, 0);
  MmioWrite32 (HOST + 0x54, 0);
  MmioWrite32 (HOST + 0x70, 0);
  MmioWrite32 (HOST + 0x74, 0);
  MmioWrite32 (IS, MmioRead32 (IS));
}

EFI_STATUS
InstallUfs (EFI_ACPI_TABLE_PROTOCOL *Acpi)
{
  EFI_EVENT     Event;
  VOID          *Fdt;
  INT32         Host, Phy, Len;
  CONST fdt32_t *Irq;
  UINTN         Key;
  EFI_STATUS    Status;

  Status = EfiGetSystemConfigurationTable (&gFdtTableGuid, &Fdt);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  Host = fdt_path_offset (Fdt, "/soc/ufshc@1d84000");
  if (Host == -FDT_ERR_NOTFOUND) {
    DEBUG ((DEBUG_INFO, "UFS0: absent, no SSDT\n"));
    return EFI_SUCCESS;
  }
  Phy = fdt_path_offset (Fdt, "/soc/phy@1d87000");
  if ((fdt_node_check_compatible (Fdt, 0, "qemu,tb371fc") != 0) ||
      !MatchesNode (Fdt, Host, "qcom,sm8250-ufshc", HOST, 0x3000) ||
      !MatchesNode (Fdt, Phy, "qcom,sm8250-qmp-ufs-phy", PHY, 0x1000)) {
    return EFI_UNSUPPORTED;
  }
  Irq = fdt_getprop (Fdt, Host, "interrupts", &Len);
  if ((Irq == NULL) || (Len != 12) || (Irq[0] != 0) ||
      (fdt32_to_cpu (Irq[1]) != 265) || (fdt32_to_cpu (Irq[2]) != 4)) {
    return EFI_UNSUPPORTED;
  }
  Status = StartLink ();
  if (EFI_ERROR (Status)) {
    return Status;
  }
  Status = Acpi->InstallAcpiTable (Acpi, UfsSsdt, sizeof (UfsSsdt), &Key);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  Status = gBS->CreateEventEx (
                  EVT_NOTIFY_SIGNAL, TPL_NOTIFY, StopUfsDma, NULL,
                  &gEfiEventExitBootServicesGuid, &Event
                  );
  if (EFI_ERROR (Status)) {
    return Status;
  }
  // EDK II needs only the standard UFSHCI page, not the vendor registers.
  Status = RegisterNonDiscoverableMmioDevice (
             NonDiscoverableDeviceTypeUfs, NonDiscoverableDeviceDmaTypeNonCoherent,
             NULL, NULL, 1, (UINTN)HOST, (UINTN)0x1000
             );
  if (EFI_ERROR (Status)) {
    gBS->CloseEvent (Event);
  }
  return Status;
}
