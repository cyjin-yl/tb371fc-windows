// SPDX-License-Identifier: BSD-2-Clause-Patent
// QEMU fixed host role only. This is the xHCI window, not the full DWC3.
DefinitionBlock ("", "SSDT", 2, "LENOVO", "TB37XHCI", 1)
{
    Scope (\_SB)
    {
        Device (XHC0)
        {
            Name (_HID, "PNP0D10")
            Name (_UID, Zero)
            Name (_CCA, Zero)
            Name (_CRS, ResourceTemplate ()
            {
                Memory32Fixed (ReadWrite, 0x0A600000, 0x4000)
                Interrupt (ResourceConsumer, Level, ActiveHigh, Exclusive) { 165 }
            })
        }
    }
}
