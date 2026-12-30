#!/usr/bin/env python3
"""Offline checks for the QCA6390 Wi-Fi driver path.

The synthetic package tests use generated files only and need no vendor
binary. QCA6390_QEMU enables the guarded board check. QCA6390_PACKAGE
optionally selects a private extracted driver package for that check.
"""
import codecs
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qca6390  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
INF_TEMPLATE = r"""[version]
Signature = "$Windows NT$"
Class = Net
CatalogFile = qcwlan6800sc81.cat
DriverVer = 04/30/2024,1.0.2080.0000

[Manufacturer]
%QUALCOMM% = QUALCOMM, NTARM64.6.3

[QUALCOMM.NTARM64.6.3]
%QcWlan.DeviceDesc.6390% = QcWlan_LITHIUM.ndi, PCI\VEN_17CB&DEV_1101&SUBSYS_010817CB&REV_00
%QcWlan.DeviceDesc.6390% = QcWlan_LITHIUM.ndi, PCI\VEN_17CB&DEV_1101&SUBSYS_010817CB&REV_01

[QcWlan_LITHIUM.ndi.NTARM64]
*PhysicalMediaType = 9

[QcWlan_LITHIUM.ndi.NTARM64.Services]
AddService = qcwlan, 2, QcWlan.Service

[QcWlan.Service]
ServiceBinary = %12%\qcwlan6800sc81.sys
"""


def make_pe(machine=0xAA64):
    data = bytearray(0x100)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<H", data, 0x84, machine)
    struct.pack_into("<H", data, 0x98, 0x20B)
    return bytes(data)


def make_elf(machine):
    data = bytearray(64)
    data[:4] = b"\x7fELF"
    data[4] = 1
    data[5] = 1
    struct.pack_into("<H", data, 18, machine)
    return bytes(data)


def make_package(root, *, bad_id=False, machine=0xAA64, skip=None):
    inf = INF_TEMPLATE.replace("DEV_1101", "DEV_1103") if bad_id else INF_TEMPLATE
    (root / "qcwlan6800sc8180.inf").write_bytes(
        codecs.BOM_UTF16_LE + inf.encode("utf-16-le")
    )
    (root / "qcwlan6800sc81.sys").write_bytes(make_pe(machine))
    (root / "qcwlan6800sc81.cat").write_bytes(b"\x30\x82\x01\x00" + b"\0" * 16)
    for name, elf_machine in qca6390.FIRMWARE_MACHINES.items():
        if name != skip:
            (root / name).write_bytes(make_elf(elf_machine))


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def test_accepts_matching_arm64_package(self):
        make_package(self.root)
        info = qca6390.inspect_package(self.root)
        self.assertTrue(info["ok"], info)
        self.assertEqual(info["inf"]["catalog"], "qcwlan6800sc81.cat")
        self.assertEqual(info["inf"]["service_binary"], "qcwlan6800sc81.sys")
        self.assertEqual(len(info["files"]), len(qca6390.REQUIRED_FILES))
        for details in info["files"].values():
            self.assertEqual(len(details["sha256"]), 64)

    def test_rejects_wrong_pci_device(self):
        make_package(self.root, bad_id=True)
        info = qca6390.inspect_package(self.root)
        self.assertFalse(info["ok"])
        self.assertIn("hardware ID", info["error"])

    def test_rejects_wrong_pe_architecture(self):
        make_package(self.root, machine=0x8664)
        info = qca6390.inspect_package(self.root)
        self.assertFalse(info["ok"])
        self.assertIn("0x8664", info["error"])

    def test_rejects_missing_firmware_blob(self):
        make_package(self.root, skip="m3.bin")
        info = qca6390.inspect_package(self.root)
        self.assertFalse(info["ok"])
        self.assertIn("m3.bin", info["error"])

    def test_rejects_wrong_firmware_architecture(self):
        make_package(self.root)
        (self.root / "m3.bin").write_bytes(make_elf(0x3E))
        info = qca6390.inspect_package(self.root)
        self.assertFalse(info["ok"])
        self.assertIn("m3.bin", info["error"])


class BoardTests(unittest.TestCase):
    def test_published_firmware_satisfies_publication_prerequisites(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_package(root)
            report = qca6390.evaluate_path(
                package=root, qemu=None, firmware=REPO / "firmware"
            )
        self.assertTrue(report["checks"]["firmware"]["pcie_root_acpi"])
        self.assertTrue(report["checks"]["firmware"]["wlan_acpi"])
        blockers = "\n".join(report["blockers"])
        self.assertNotIn("no PCIe root-complex initialization", blockers)
        self.assertNotIn("no QCA6390/WLAN ACPI child", blockers)

    def test_missing_qemu_is_an_explicit_blocker(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_package(root)
            report = qca6390.evaluate_path(
                package=root, qemu=None, firmware=REPO / "firmware"
            )
        self.assertFalse(report["ready"])
        blockers = "\n".join(report["blockers"])
        self.assertIn("QEMU: pinned binary not supplied", blockers)
        self.assertNotIn("Firmware:", blockers)
        self.assertIn("qcwlan package not staged", blockers)
        self.assertIn("Network/RF", blockers)

    @unittest.skipUnless(os.environ.get("QCA6390_QEMU"), "set QCA6390_QEMU")
    def test_enumeration_alone_cannot_pass_c06(self):
        with tempfile.TemporaryDirectory() as temporary:
            package = os.environ.get("QCA6390_PACKAGE")
            if not package:
                package = Path(temporary)
                make_package(package)
            report = qca6390.evaluate_path(
                package=package, qemu=Path(os.environ["QCA6390_QEMU"]),
                firmware=REPO / "firmware", image_driver_staged=True,
            )
        self.assertTrue(report["checks"]["package"]["ok"], report["checks"]["package"])
        self.assertTrue(report["checks"]["qemu"]["ok"], report["checks"]["qemu"])
        self.assertTrue(report["checks"]["qemu"]["qca6390_endpoint"])
        self.assertTrue(report["checks"]["firmware"]["pcie_root_acpi"])
        self.assertFalse(report["ready"])
        blockers = "\n".join(report["blockers"])
        for text in (
            "no MHI/BHI firmware transfer",
            "Network/RF",
        ):
            self.assertIn(text, blockers)


if __name__ == "__main__":
    unittest.main()
