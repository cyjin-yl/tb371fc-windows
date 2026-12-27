// QEMU TB371FC only. Exclusive firmware ownership of SE3 and these APIDs.
DefinitionBlock ("", "SSDT", 2, "LENOVO", "TBPOWER ", 1)
{
    Scope (\_SB)
    {
        // APID 9 DCDC, observer EE0, one byte at POWER_PATH_STATUS.
        OperationRegion (DCDC, SystemMemory, 0x0E600480, 0x20)
        Field (DCDC, DWordAcc, NoLock, WriteAsZeros)
        {
            DCMD, 32, Offset (8), DSTS, 32, Offset (0x18), DDAT, 32
        }
        OperationRegion (BATT, SystemMemory, 0x0E600500, 0x20)
        Field (BATT, DWordAcc, NoLock, WriteAsZeros)
        {
            BCMD, 32, Offset (8), BSTS, 32, Offset (0x18), BDAT, 32
        }
        Device (AC0)
        {
            Name (_HID, "ACPI0003")
            Name (LAST, Ones)
            Method (_PSR, 0, Serialized)
            {
                DCMD = 0x080000B0
                Local0 = 100
                While (Local0)
                {
                    Local0--
                    Stall (10)
                    If (DSTS == One)
                    {
                        If ((DDAT & 0x11) == 0x11) { Return (One) }
                        Return (Zero)
                    }
                }
                Return (Zero)
            }
            Method (POLL, 0, Serialized)
            {
                Local0 = _PSR ()
                If (LAST != Local0)
                {
                    LAST = Local0
                    Notify (AC0, 0x80)
                }
            }
        }

        OperationRegion (GCCV, SystemMemory, 0x00152008, 4)
        Field (GCCV, DWordAcc, NoLock, Preserve) { VOTE, 32 }
        OperationRegion (GENI, SystemMemory, 0x0098C000, 0x1000)
        Field (GENI, DWordAcc, NoLock, WriteAsZeros)
        {
            Offset (0x20), DFLT, 32, OUTC, 32, CGCG, 32,
            Offset (0x48), MCLK, 32,
            Offset (0x258), DMOD, 32, Offset (0x260), TXP0, 32, TXP1, 32,
            Offset (0x26C), TXLN, 32, RXLN, 32, Offset (0x278), SCLK, 32,
            Offset (0x284), RXP0, 32, RXP1, 32,
            Offset (0x600), MCMD, 32, Offset (0x610), MINT, 32,
            Offset (0x618), MCLR, 32,
            Offset (0x700), TXFF, 32, Offset (0x780), RXFF, 32,
            Offset (0x804), RXST, 32, Offset (0x810), RXWM, 32, RXRF, 32,
            Offset (0xE30), DMAG, 32
        }
        // Combined write/read to the MM8013C06 at 0x55. NACK is not zero.
        Method (GWRD, 1, Serialized)
        {
            MCLR = 0xFFFFFFFF
            TXLN = One
            RXLN = 2
            MCMD = 0x1800AA00
            TXFF = Arg0
            Local0 = 100
            While (Local0)
            {
                Local0--
                Stall (10)
                Local1 = MINT
                If (Local1 & 0x043E) { Return (Ones) }
                If (Local1 & One)
                {
                    If ((RXST & 0xFFFF) != One) { Return (Ones) }
                    Return (RXFF & 0xFFFF)
                }
            }
            Return (Ones)
        }

        Device (BAT0)
        {
            Name (_HID, EisaId ("PNP0C0A"))
            Name (GOOD, Zero)
            Name (WHEN, Zero)
            Name (TRIP, Zero)
            // Fixed nominal voltage for the synthetic pack, never its live mV.
            Name (NOMV, 3850)
            Name (INFO, Package (20) {
                0, 0, 0, 0, 1, 3850, 0, 0, 4, 4, 0, 100000,
                0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF,
                "MM8013C06", "QEMU-TB371FC", "LION", "QEMU"
            })
            Name (STAT, Package (4) {0, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF})
            Method (_BTP, 1, Serialized) { TRIP = Arg0 }
            Method (_BIX, 0, Serialized) { Return (INFO) }
            Method (_BST, 0, Serialized)
            {
                If (!GOOD || (Timer - WHEN) >= 10000000) { POLL () }
                Return (STAT)
            }
            Method (_STA, 0, Serialized)
            {
                If (GOOD) { Return (0x1F) }
                Return (0x0F)
            }
            // mV, signed current word, remaining/full/design mAh, cycles.
            Method (UPDT, 6, Serialized)
            {
                If (!Arg0 || Arg0 >= 6000 || Arg1 > 0xFFFF || Arg2 > Arg3 ||
                    !Arg3 || Arg3 >= 0xFFFF || !Arg4 || Arg4 >= 0xFFFF || Arg5 >= 0xFFFF)
                {
                    If (GOOD)
                    {
                        GOOD = Zero
                        STAT = Package (4) {0, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF}
                        Notify (BAT0, 0x81)
                        Notify (BAT0, 0x80)
                    }
                    Return (Zero)
                }
                Local0 = (Arg4 * NOMV) / 1000
                Local1 = (Arg3 * NOMV) / 1000
                // Freeze the last full capacity while discharging.
                If (GOOD && (Arg1 & 0x8000))
                {
                    Local1 = DerefOf (INFO [3])
                }
                Local2 = (Arg2 * NOMV) / 1000
                Local3 = Zero
                If (Arg1 & 0x8000)
                {
                    Local3 = One
                    Arg1 = 0x10000 - Arg1
                }
                ElseIf (Arg1) { Local3 = 2 }
                Local4 = (Arg1 * Arg0) / 1000
                If (!GOOD || DerefOf (INFO [2]) != Local0 ||
                    DerefOf (INFO [3]) != Local1 || DerefOf (INFO [10]) != Arg5)
                {
                    INFO [2] = Local0
                    INFO [3] = Local1
                    INFO [6] = Local0 / 10
                    INFO [7] = Local0 / 25
                    INFO [10] = Arg5
                    Notify (BAT0, 0x81)
                }
                If (Local2 <= DerefOf (INFO [7])) { Local3 |= 4 }
                Local5 = DerefOf (STAT [2])
                Local6 = (GOOD && TRIP && ((Local5 < TRIP && Local2 >= TRIP) ||
                                           (Local5 > TRIP && Local2 <= TRIP)))
                If (!GOOD || Local6 || Local5 != Local2 || DerefOf (STAT [0]) != Local3 ||
                    DerefOf (STAT [1]) != Local4 || DerefOf (STAT [3]) != Arg0)
                {
                    STAT [0] = Local3
                    STAT [1] = Local4
                    STAT [2] = Local2
                    STAT [3] = Arg0
                    Notify (BAT0, 0x80)
                }
                GOOD = One
                WHEN = Timer
                Return (One)
            }
            // The platform event handler must also invoke POLL on changes.
            Method (POLL, 0, Serialized)
            {
                \_SB.AC0.POLL ()
                // APID 10 BATIF interrupt status, bits 4/5 indicate removal.
                BCMD = 0x08000100
                Local0 = 100
                While (Local0)
                {
                    Local0--
                    Stall (10)
                    If (BSTS == One)
                    {
                        If (BDAT & 0x30) { Break }
                        Return (UPDT (GWRD (8), GWRD (0x14), GWRD (0x0C),
                                      GWRD (0x0E), GWRD (0x3C), GWRD (0x2A)))
                    }
                }
                Return (UPDT (Zero, Zero, Zero, Zero, Zero, Zero))
            }
            Method (_INI, 0, Serialized)
            {
                VOTE |= 0x20C0
                CGCG = 0x7F
                DMAG = 0x0F
                OUTC = 0x7F
                DFLT = One
                DMOD = Zero
                RXWM = 15
                RXRF = 16
                TXP0 = 0x0007F8FE
                TXP1 = 0x000FFEFE
                RXP0 = 0x0007F8FE
                RXP1 = 0x000FFEFE
                MCLK = 0x21
                SCLK = 0x702818
                POLL ()
            }
        }
    }
}
