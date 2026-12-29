// QEMU TB371FC only. Exclusive SE3, SPMI APIDs 9-11 and PDC pin 1.
DefinitionBlock ("", "SSDT", 2, "LENOVO", "TBPOWER ", 2)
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
                0, 0, 0, 0, 1, 3850, 0, 0,
                // Cycle count, accuracy, sampling and averaging times,
                // then both capacity granularities in mWh (ACPI 10.2.2.3).
                0xFFFFFFFF, 100000,
                0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF,
                4, 4,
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
                        TRIP = Zero
                        INFO [2] = Zero
                        INFO [3] = Zero
                        INFO [6] = Zero
                        INFO [7] = Zero
                        INFO [8] = 0xFFFFFFFF
                        // Match the in-place sample update below. Replacing STAT
                        // here prevents WinPE from rechecking _STA on removal.
                        STAT [0] = Zero
                        STAT [1] = 0xFFFFFFFF
                        STAT [2] = 0xFFFFFFFF
                        STAT [3] = 0xFFFFFFFF
                        // The bay stays present. Device Check can rescan unrelated disks.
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
                Local7 = (!GOOD || DerefOf (INFO [2]) != Local0 ||
                          DerefOf (INFO [3]) != Local1 || DerefOf (INFO [8]) != Arg5)
                If (Local7)
                {
                    INFO [2] = Local0
                    INFO [3] = Local1
                    INFO [6] = Local0 / 10
                    INFO [7] = Local0 / 25
                    INFO [8] = Arg5
                }
                If (Local2 <= DerefOf (INFO [7])) { Local3 |= 4 }
                Local5 = DerefOf (STAT [2])
                Local6 = (GOOD && TRIP && ((Local5 < TRIP && Local2 >= TRIP) ||
                                           (Local5 > TRIP && Local2 <= TRIP)))
                Local6 = (!GOOD || Local6 || Local5 != Local2 || DerefOf (STAT [0]) != Local3 ||
                          DerefOf (STAT [1]) != Local4 || DerefOf (STAT [3]) != Arg0)
                If (Local6)
                {
                    STAT [0] = Local3
                    STAT [1] = Local4
                    STAT [2] = Local2
                    STAT [3] = Arg0
                }
                // Publish the complete sample before Windows can query the slot.
                WHEN = Timer
                GOOD = One
                If (Local7) { Notify (BAT0, 0x81) }
                If (Local6) { Notify (BAT0, 0x80) }
                Return (One)
            }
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
                \_SB.GED0.ARMQ ()
                POLL ()
            }
        }

        // SPMI aggregate -> PDC input 1 -> GIC SPI 481 (GSIV 513).
        // This reference profile has no other SPMI interrupt consumer.
        Device (GED0)
        {
            Name (_HID, "ACPI0013")
            Name (_UID, Zero)
            Name (_CRS, ResourceTemplate () {
                Interrupt (ResourceConsumer, Level, ActiveHigh, Exclusive) {513}
            })
            OperationRegion (PDC0, SystemMemory, 0x0B220010, 0x108)
            Field (PDC0, DWordAcc, NoLock, Preserve)
            {
                ENAB, 32, Offset (0x104), PIN1, 32
            }
            OperationRegion (BATI, SystemMemory, 0x0C6A0000, 0x10C)
            Field (BATI, DWordAcc, NoLock, WriteAsZeros)
            {
                BCM0, 32, Offset (8), BST0, 32, Offset (0x10), BWD0, 32,
                Offset (0x100), BEN0, 32, BIRQ, 32, BCLR, 32
            }
            OperationRegion (USBI, SystemMemory, 0x0C6B0000, 0x10C)
            Field (USBI, DWordAcc, NoLock, WriteAsZeros)
            {
                UCM0, 32, Offset (8), UST0, 32, Offset (0x10), UWD0, 32,
                Offset (0x100), UEN0, 32, UIRQ, 32, UCLR, 32
            }
            // Write an IRQ register group on BATIF (0) or USBIN (1).
            Method (WRIT, 3, Serialized)
            {
                If (Arg0) { UWD0 = Arg2; UCM0 = Arg1 }
                Else { BWD0 = Arg2; BCM0 = Arg1 }
                Local0 = 100
                While (Local0)
                {
                    Local0--
                    Stall (10)
                    If (Arg0) { Local1 = UST0 }
                    Else { Local1 = BST0 }
                    If (Local1) { Return (Local1 == One) }
                }
                Return (Zero)
            }
            Method (ARMQ, 0, Serialized)
            {
                BEN0 = Zero
                UEN0 = Zero
                PIN1 = 4
                // Type, polarity high/low at 0x11..13. Latch clear and
                // enable at 0x14..15. Only enable successfully armed APIDs.
                BCLR = 0x30
                UCLR = 0x10
                If (WRIT (Zero, 0x112, 0x303030))
                {
                    If (WRIT (Zero, 0x141, 0x3030)) { BEN0 = One }
                }
                If (WRIT (One, 0x112, 0x101010))
                {
                    If (WRIT (One, 0x141, 0x1010)) { UEN0 = One }
                }
                ENAB |= 2
            }
            Method (_EVT, 1, Serialized)
            {
                If (Arg0 != 513) { Return () }
                Local0 = BIRQ & 0x30
                Local1 = UIRQ & 0x10
                // Clear arbiter before peripheral. Mask a failed source
                // instead of repeatedly taking a level interrupt.
                If (Local0)
                {
                    BCLR = Local0
                    If (!WRIT (Zero, 0x140, Local0)) { BEN0 = Zero }
                }
                If (Local1)
                {
                    UCLR = Local1
                    If (!WRIT (One, 0x140, Local1)) { UEN0 = Zero }
                }
                If (Local0 || Local1) { \_SB.BAT0.POLL () }
            }
        }
    }
}
