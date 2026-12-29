#!/usr/bin/env python3
"""QCA6390 Wi-Fi driver-path checks for Lenovo TB371FC.

The signed Windows ARM64 qcwlan package and the Windows image are private
inputs and are never stored in this repository. This module only reads them
when given a path. It also inspects the pinned qemu-tb371fc board for an
attached PCIe/QCA6390 endpoint and the board firmware for PCIe ACPI.

A passing package check does not create a Wi-Fi interface. C06 still needs
the modeled endpoint, firmware handoff, driver staging and isolated RF peer.
"""
import argparse
import codecs
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys

PCI_IDS = (
    "PCI\\VEN_17CB&DEV_1101&SUBSYS_010817CB&REV_00",
    "PCI\\VEN_17CB&DEV_1101&SUBSYS_010817CB&REV_01",
)
REQUIRED_FILES = (
    "qcwlan6800sc8180.inf",
    "qcwlan6800sc81.sys",
    "qcwlan6800sc81.cat",
    "wlanfw20.mbn",
    "m3.bin",
    "bdwlan.elf",
    "bdwlan.e11",
)
FIRMWARE_MACHINES = {
    "wlanfw20.mbn": 40,  # EM_ARM
    "bdwlan.elf": 40,    # EM_ARM
    "bdwlan.e11": 40,    # EM_ARM
    "m3.bin": 3,         # EM_386 (M3 control processor image)
}


def _sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_inf_text(path):
    raw = path.read_bytes()
    if raw.startswith(codecs.BOM_UTF16_LE) or raw.startswith(codecs.BOM_UTF16_BE):
        return raw.decode("utf-16")
    if raw.startswith(codecs.BOM_UTF8):
        return raw.decode("utf-8-sig")
    if b"\x00" in raw[:64]:
        raise ValueError("INF has no UTF-16 BOM but contains NUL bytes")
    return raw.decode("utf-8")


def parse_inf(text):
    lowered = text.lower()
    missing = [pci_id for pci_id in PCI_IDS if pci_id.lower() not in lowered]
    if missing:
        raise ValueError("INF missing hardware ID(s): " + ", ".join(missing))
    if not re.search(r"(?im)^\s*Class\s*=\s*Net\s*$", text):
        raise ValueError("INF Class is not Net")
    if not re.search(r"(?im)^\s*\*?PhysicalMediaType\s*=\s*9\b", text):
        raise ValueError("INF PhysicalMediaType is not 9 (Native 802.11)")
    if not re.search(r"(?im)^\s*AddService\s*=\s*qcwlan\s*,", text):
        raise ValueError("INF does not install service qcwlan")
    catalog = re.search(r"(?im)^\s*CatalogFile\s*=\s*(\S+)\s*$", text)
    if not catalog:
        raise ValueError("INF has no CatalogFile")
    driver_ver = re.search(r"(?im)^\s*DriverVer\s*=\s*([^,\r\n]+)\s*,\s*(\S+)", text)
    if not driver_ver:
        raise ValueError("INF has no DriverVer")
    service_binary = re.search(
        r"(?im)^\s*ServiceBinary\s*=\s*(?:%12%\\)?(\S+)\s*$", text
    )
    if not service_binary:
        raise ValueError("INF has no ServiceBinary")
    service_file = Path(service_binary.group(1).replace("\\", "/")).name
    return {
        "catalog": catalog.group(1),
        "driver_version": driver_ver.group(2),
        "driver_date": driver_ver.group(1).strip(),
        "service_binary": service_file,
        "hardware_ids": list(PCI_IDS),
    }


def _check_pe_arm64(path):
    data = path.read_bytes()
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise ValueError(f"{path.name} is not a PE image")
    pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
    if pe_offset + 24 > len(data) or data[pe_offset:pe_offset + 4] != b"PE\0\0":
        raise ValueError(f"{path.name} has no PE signature")
    machine = struct.unpack_from("<H", data, pe_offset + 4)[0]
    if machine != 0xAA64:
        raise ValueError(f"{path.name} PE machine is 0x{machine:04x}, expected 0xaa64")
    optional_magic = struct.unpack_from("<H", data, pe_offset + 24)[0]
    if optional_magic != 0x20B:
        raise ValueError(f"{path.name} is not PE32+ (0x{optional_magic:04x})")


def _check_elf(path, expected_machine):
    data = path.read_bytes()
    if len(data) < 20 or data[:4] != b"\x7fELF":
        raise ValueError(f"{path.name} is not an ELF file")
    if data[4] != 1 or data[5] != 1:
        raise ValueError(f"{path.name} is not ELF32 little-endian")
    machine = struct.unpack_from("<H", data, 18)[0]
    if machine != expected_machine:
        raise ValueError(
            f"{path.name} ELF machine is {machine}, expected {expected_machine}"
        )


def inspect_package(root):
    """Validate an extracted qcwlan6800sc8180 package without executing it."""
    root = Path(root)
    if not root.is_dir():
        return {"ok": False, "error": f"package directory not found: {root}"}
    try:
        inf_path = root / "qcwlan6800sc8180.inf"
        if not inf_path.is_file():
            raise ValueError("missing qcwlan6800sc8180.inf")
        inf = parse_inf(read_inf_text(inf_path))
        for name in REQUIRED_FILES:
            if not (root / name).is_file():
                raise ValueError(f"missing {name}")
        catalog_path = root / inf["catalog"]
        if not catalog_path.is_file():
            raise ValueError(f"missing catalog {inf['catalog']}")
        catalog = catalog_path.read_bytes()
        if not catalog or catalog[0] != 0x30:
            raise ValueError(f"{catalog_path.name} is not a DER catalog")
        sys_path = root / inf["service_binary"]
        if not sys_path.is_file():
            raise ValueError(f"missing service binary {sys_path.name}")
        _check_pe_arm64(sys_path)
        for name, machine in FIRMWARE_MACHINES.items():
            _check_elf(root / name, machine)
    except (OSError, ValueError) as exc:
        return {"ok": False, "error": str(exc)}
    files = {
        name: {"bytes": (root / name).stat().st_size, "sha256": _sha256(root / name)}
        for name in REQUIRED_FILES
    }
    return {
        "ok": True,
        "root": str(root),
        "inf": inf,
        "files": files,
        "signature": (
            "Catalog presence and PE/ELF formats checked here; run "
            "osslsigncode verify -catalog <cat> -in <sys> for the chain"
        ),
    }


def inspect_firmware(root):
    """Check whether the board firmware source publishes PCIe/QCA ACPI."""
    root = Path(root)
    sources = [
        root / "Dsdt.asl",
        root / "Ufs.asl",
        root / "Windows.c",
        root / "Ufs.c",
        root / "Probe.c",
    ]
    present = [p for p in sources if p.is_file()]
    if not present:
        return {"ok": False, "error": f"no firmware sources under {root}"}
    code = "\n".join(p.read_text(errors="replace") for p in present)
    pcie_root_acpi = bool(
        re.search(r"\bMCFG\b", code)
        or re.search(r"Device\s*\(\s*PCI0\s*\)", code)
    )
    wlan_acpi = bool(re.search(r"\b(?:WLAN0|QCA6390|qcwlan)\b", code, re.I))
    return {
        "ok": True,
        "sources": [p.name for p in present],
        "pcie_root_acpi": pcie_root_acpi,
        "wlan_acpi": wlan_acpi,
    }


def inspect_qemu(qemu):
    """Check the pinned QEMU binary for a QCA6390 PCIe endpoint/MHI model."""
    qemu = Path(qemu)
    if not qemu.is_file():
        return {"ok": False, "error": f"QEMU binary not found: {qemu}"}
    try:
        sha = _sha256(qemu)
        help_run = subprocess.run(
            [str(qemu), "-device", "help"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        help_hits = [
            line.strip()
            for line in (help_run.stdout + help_run.stderr).splitlines()
            if re.search(r"(?i)\b(qca|mhi|wlan|wifi)\b", line)
        ]
        cmd = [
            str(qemu), "-M", "tb371fc,pcie-reference=on", "-accel", "tcg",
            "-m", "8192", "-smp", "8", "-nodefaults", "-display", "none",
            "-serial", "none", "-S", "-monitor", "stdio",
        ]
        tree_run = subprocess.run(
            cmd, input="info qtree\nquit\n", capture_output=True, text=True,
            timeout=60, check=False,
        )
        output = tree_run.stdout + "\n" + tree_run.stderr
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": str(exc)}
    lines = output.splitlines()
    rc_indices = [i for i, line in enumerate(lines)
                  if re.match(r"^\s*dev:\s*qcom-sm8250-pcie\b", line)]
    if len(rc_indices) != 1:
        return {
            "ok": False,
            "binary_sha256": sha,
            "error": f"expected one qcom-sm8250-pcie device, found {len(rc_indices)}",
        }
    start = rc_indices[0]
    base_indent = len(lines[start]) - len(lines[start].lstrip())
    child_devices = []
    for line in lines[start + 1:]:
        indent = len(line) - len(line.lstrip())
        if line.strip() and indent <= base_indent:
            break
        if indent > base_indent and re.match(r"^\s*dev:\s", line):
            child_devices.append(line.strip())
    tree_hits = [
        line.strip()
        for line in lines
        if re.search(r"(?i)\b(qca|17cb|1101|mhi|wlan|wifi)\b", line)
    ]
    endpoint = bool(child_devices or help_hits or tree_hits)
    return {
        "ok": True,
        "binary_sha256": sha,
        "qtree_pcie_rc_present": True,
        "qtree_child_devices": child_devices,
        "device_help_hits": help_hits,
        "qtree_other_hits": tree_hits,
        "qca6390_endpoint": endpoint,
    }


def evaluate_path(package=None, qemu=None, firmware=None, image_driver_staged=False):
    """Return the explicit C06 prerequisite report and blockers."""
    checks = {}
    blockers = []
    if package is None:
        checks["package"] = {"ok": False, "error": "not supplied"}
        blockers.append("Windows driver package: signed qcwlan6800sc8180 package not supplied")
    else:
        checks["package"] = inspect_package(package)
        if not checks["package"]["ok"]:
            blockers.append(
                "Windows driver package: " + checks["package"].get("error", "invalid")
            )
    if qemu is None:
        checks["qemu"] = {"ok": False, "error": "not supplied"}
        blockers.append("QEMU: pinned binary not supplied for endpoint check")
    else:
        checks["qemu"] = inspect_qemu(qemu)
        if not checks["qemu"].get("ok"):
            blockers.append(
                "QEMU: " + checks["qemu"].get("error", "probe failed")
            )
        elif not checks["qemu"].get("qca6390_endpoint"):
            blockers.append(
                "QEMU: pcie-reference model has no attached QCA6390 endpoint, "
                "MHI/BHI/QMI transport or firmware service model"
            )
    if firmware is None:
        checks["firmware"] = {"ok": False, "error": "not supplied"}
        blockers.append("Firmware: board firmware tree not supplied")
    else:
        checks["firmware"] = inspect_firmware(firmware)
        if not checks["firmware"].get("ok"):
            blockers.append(
                "Firmware: " + checks["firmware"].get("error", "invalid")
            )
        else:
            if not checks["firmware"].get("pcie_root_acpi"):
                blockers.append(
                    "Firmware: no PCIe root-complex initialization, MCFG or "
                    "PCI0/WLAN ACPI description"
                )
            elif not checks["firmware"].get("wlan_acpi"):
                blockers.append("Firmware: no QCA6390/WLAN ACPI child description")
    if not image_driver_staged:
        blockers.append(
            "Windows image: signed ARM64 qcwlan package not staged/selected; "
            "no PCI\\VEN_17CB&DEV_1101 device is enumerated"
        )
    if not (checks["qemu"].get("ok") and checks["qemu"].get("qca6390_endpoint")):
        blockers.append(
            "Network/RF: no isolated modeled QCA6390 radio or peer; no scan, "
            "association or bidirectional traffic path"
        )
    return {"ready": not blockers, "blockers": blockers, "checks": checks}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, help="extracted private qcwlan directory")
    parser.add_argument("--qemu", type=Path, help="qemu-system-aarch64 binary")
    parser.add_argument(
        "--firmware", type=Path,
        default=Path(__file__).resolve().parent.parent / "firmware",
    )
    parser.add_argument(
        "--image-driver-staged", action="store_true",
        help="the Windows image was independently confirmed to contain qcwlan",
    )
    parser.add_argument(
        "--self-test", action="store_true",
        help="check the private package identified by QCA6390_PACKAGE",
    )
    args = parser.parse_args(argv)
    package = args.package
    qemu = args.qemu
    if args.self_test:
        package = Path(os.environ["QCA6390_PACKAGE"])
        qemu = Path(os.environ["QCA6390_QEMU"])
    report = evaluate_path(
        package=package,
        qemu=qemu,
        firmware=args.firmware,
        image_driver_staged=args.image_driver_staged,
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ready"] else 1


if __name__ == "__main__":
    sys.exit(main())
