// SPDX-License-Identifier: BSD-2-Clause-Patent
// Bus zero contains RC0. Only 01:00.0 exists downstream.
DefinitionBlock ("", "SSDT", 2, "LENOVO", "TB37PCI0", 1)
{
    Scope (\_SB)
    {
        Device (PCI0)
        {
            Name (_HID, EisaId ("PNP0A08"))
            Name (_CID, EisaId ("PNP0A03"))
            Name (_UID, Zero)
            Name (_SEG, Zero)
            Name (_BBN, Zero)
            Name (_CCA, Zero)
            Name (_CRS, ResourceTemplate ()
            {
                WordBusNumber (ResourceProducer, MinFixed, MaxFixed, PosDecode,
                    0, 0, 1, 0, 2)
                DWordMemory (ResourceProducer, PosDecode, MinFixed, MaxFixed,
                    NonCacheable, ReadWrite, 0, 0x60400000, 0x605FFFFF, 0, 0x200000)
            })
            Device (RP00)
            {
                Name (_ADR, Zero)
                Device (WLAN)
                {
                    Name (_ADR, Zero)
                }
            }
        }
        Device (ECAM)
        {
            Name (_HID, EisaId ("PNP0C02"))
            Name (_CRS, ResourceTemplate ()
            {
                Memory32Fixed (ReadWrite, 0x68000000, 0x200000)
            })
        }
    }
}
