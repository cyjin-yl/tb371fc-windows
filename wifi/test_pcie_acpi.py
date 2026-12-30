#!/usr/bin/env python3
"""Compile and dump the actual RC0 tables with ACPICA, without a guest."""
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import unittest

FIRMWARE = Path(__file__).resolve().parents[1] / "firmware"


class PcieTables(unittest.TestCase):
    def dump(self, name, signature):
        with tempfile.TemporaryDirectory() as directory:
            prefix = Path(directory) / name
            subprocess.run(["iasl", "-we", "-p", prefix, FIRMWARE / f"{name}.asl"],
                           check=True, cwd=directory)
            aml = prefix.with_suffix(".aml")
            data = aml.read_bytes()
            self.assertEqual(data[:4], signature)
            self.assertEqual(struct.unpack_from("<I", data, 4)[0], len(data))
            self.assertEqual(sum(data) % 256, 0)
            self.assertEqual(data[10:24], b"LENOVOTB37PCI0")
            subprocess.run(["iasl", "-d", aml], check=True, cwd=directory)
            return data, prefix.with_suffix(".dsl").read_text()

    def test_mcfg_segment_and_bus_range(self):
        data, dump = self.dump("Mcfg", b"MCFG")
        self.assertEqual(data[8], 1)
        self.assertEqual(struct.unpack("<QQHBBI", data[36:]),
                         (0, 0x68000000, 0, 0, 1, 0))
        self.assertRegex(dump, r"Base Address\s*:\s*0000000068000000")

    def test_root_port_and_wlan(self):
        data, dump = self.dump("Pcie", b"SSDT")
        # iasl annotates known EISA IDs with inline C-style bus names.
        code = re.sub(r"//[^\n]*|[ \t]*/\*.*?\*/", "", dump, flags=re.S)
        text = re.sub(r"\s+", " ", code)
        self.assertIn(r"Scope (\_SB", text)
        root = text.split("Device (PCI0) {")[1].split("Device (ECAM)")[0]
        self.assertIn('Name (_HID, EisaId ("PNP0A08"))', root)
        self.assertIn('Name (_CID, EisaId ("PNP0A03"))', root)
        for field in ("_SEG", "_BBN", "_CCA"):
            self.assertIn(f"Name ({field}, Zero)", root)
        self.assertIn("Device (RP00) { Name (_ADR, Zero) Device (WLAN) "
                      "{ Name (_ADR, Zero) } }", root)
        # ACPI Word Address Space (bus), DWord Address Space (memory),
        # Fixed Memory32 (ECAM). Producer windows must exclude ECAM.
        self.assertIn(struct.pack("<BHBBB5H", 0x88, 13, 2, 12, 0, 0, 0, 1, 0, 2), data)
        self.assertIn(struct.pack("<BHBBB5I", 0x87, 23, 0, 12, 1, 0, 0x60400000,
                                  0x605fffff, 0, 0x200000), data)
        self.assertIn(struct.pack("<BHBII", 0x86, 9, 1, 0x68000000, 0x200000), data)


if __name__ == "__main__":
    unittest.main()
