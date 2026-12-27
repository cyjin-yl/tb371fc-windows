// SPDX-License-Identifier: BSD-2-Clause-Patent
// Installed only after the model reports a successful DME_LINKSTARTUP.
DefinitionBlock ("", "SSDT", 2, "LENOVO", "TB37UFS0", 1)
{
    Scope (\_SB)
    {
        Device (UFS0)
        {
            Name (_HID, "QCOM24A5")
            Name (_UID, Zero)
            Name (_CCA, Zero)
            Name (_CRS, ResourceTemplate ()
            {
                Memory32Fixed (ReadWrite, 0x01D84000, 0x3000)
                Interrupt (ResourceConsumer, Level, ActiveHigh, Exclusive) { 297 }
            })
        }
    }
}
