// Fixed host on qemu-tb371fc only. Install after the USB2 PHY is ready.
DefinitionBlock ("", "SSDT", 2, "LENOVO", "TB37XHC0", 1)
{
    Scope (\_SB)
    {
        Device (XHC0)
        {
            Name (_HID, EisaId ("PNP0D10"))
            Name (_UID, Zero)
            Name (_CCA, Zero)
            Name (_CRS, ResourceTemplate ()
            {
                Memory32Fixed (ReadWrite, 0x0A600000, 0x4000)
                Interrupt (ResourceConsumer, Level, ActiveHigh, Exclusive) { 165 }
            })
            Device (RHUB)
            {
                Name (_ADR, Zero)
                Device (SS01)
                {
                    // The firmware does not bring up the SuperSpeed PHY.
                    Name (_ADR, One)
                    Name (_UPC, Package () { Zero, 0xFF, Zero, Zero })
                    Name (_PLD, Package () { ToPLD (
                        PLD_Revision = 2, PLD_IgnoreColor = 1,
                        PLD_Panel = "UNKNOWN", PLD_UserVisible = 0) })
                }
                Device (HS01)
                {
                    // USB2-only Type-C connector in this model profile.
                    Name (_ADR, 2)
                    Name (_UPC, Package () { 0xFF, 0x08, Zero, Zero })
                    Name (_PLD, Package () { ToPLD (
                        PLD_Revision = 2, PLD_IgnoreColor = 1,
                        PLD_Panel = "UNKNOWN", PLD_UserVisible = 1) })
                }
            }
        }
    }
}
