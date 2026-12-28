// SPDX-License-Identifier: BSD-2-Clause-Patent
// Included by the lab's dedicated usb-reference firmware profile only.
#include <Library/DebugLib.h>
#include <Library/IoLib.h>
#include <Library/TimerLib.h>
#include <Library/UefiLib.h>
#include <libfdt.h>
// usb_host.c supplies its own unsigned bit mask instead of EDK II's BIT31.
#undef BIT31
#include "usb_host.c"

STATIC UINT8 XhciSsdt[] = {
#include "Xhci.inc"
};

STATIC UINT32 UsbRead (UINT32 Address) { return MmioRead32 (Address); }
STATIC VOID UsbWrite (UINT32 Address, UINT32 Value) { MmioWrite32 (Address, Value); }
STATIC VOID UsbDelay (UINT32 Us) { MicroSecondDelay (Us); }

STATIC
EFI_STATUS
InstallLabXhci (EFI_ACPI_TABLE_PROTOCOL *Acpi)
{
  CONST struct tb_usb_io Io = { UsbRead, UsbWrite, UsbDelay };
  VOID                  *Fdt;
  UINTN                 Key;
  EFI_STATUS            Status;
  enum tb_usb_result    Result;

  Status = EfiGetSystemConfigurationTable (&gFdtTableGuid, &Fdt);
  if (EFI_ERROR (Status) || (fdt_node_check_compatible (Fdt, 0, "qemu,tb371fc") != 0)) {
    return EFI_UNSUPPORTED;
  }

  Result = tb_usb_host_init (&Io);
  if ((Result != TB_USB_READY) || (tb_usb2_port (&Io) != 2) ||
      ((UsbRead (USB + 0x40) & 3) != 0) || ((UsbRead (USB + 0x44) & 0x1805) != 1) ||
      ((UsbRead (USB + 0x450) & BIT9) == 0)) {
    DEBUG ((DEBUG_ERROR, "XHC0: USB host handoff failed, stage %u\n", (UINT32)Result));
    return EFI_DEVICE_ERROR;
  }
  Status = Acpi->InstallAcpiTable (Acpi, XhciSsdt, sizeof (XhciSsdt), &Key);
  DEBUG ((DEBUG_INFO, "XHC0: halted USB2 port %u, SSDT %r\n", tb_usb2_port (&Io), Status));
  return Status;
}
