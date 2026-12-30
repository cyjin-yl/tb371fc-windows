# QCA6390 Wi-Fi driver path

C06 requires a Windows-visible Wi-Fi interface backed by the board QCA6390
(`PCI\VEN_17CB&DEV_1101`) on PCIe0, followed by scan, association,
bidirectional traffic and reconnect against an isolated modeled peer. The
current stack cannot create that interface. PCI discovery alone leaves C06 blocked.

## Current blockers

| Layer | Observed state |
| --- | --- |
| QEMU | `pcie-reference=on,qca6390=on` adds PCI configuration and reset-state MHI/BHI registers. The tested revision aborts during Windows PCI initialization. |
| Board firmware | The generated `qemu,tb371fc-rc0-ecam` node opts into [PCIe0 initialization](../firmware/README.md#conditional-pcie0-handoff). The diagnostic PE boot saw the bridge and endpoint. |
| Windows image | The 26300.9457 deployment image lacks `qcwlan`. The separate 26100.9457 PE inventory below also lacks a matching driver. |
| Runtime | No isolated QCA6390 radio/network peer exists for scan/association/data/reconnect. |

## WinPE enumeration

Only the [private diagnostic build](../docs/acceptance.md#winpe-handoff)
reached Windows PCI inventory in `win599-29ada024`. The PCI registry placed
`PCI\VEN_17CB&DEV_1101&SUBSYS_010817CB&REV_00` at `01:00.0` behind `00:00.0`.
`pnputil /enum-devices /bus PCI /connected /resources /stack` reported
`0x60400000–0x605fffff`, matching the 64-bit BAR0 (low `0x60400004`, high
zero) read through ECAM. The endpoint reported Code 28 (`0xC0000490`).
`pnputil /enum-drivers` listed no third-party package, the PE DriverStore
had no `qcwl*` entry and the only connected Net device was KDNIC.
The private INF matches the ID. No `qcwlan` package was staged or bound.

## Verified driver package

Public source used for inspection (no redistribution assumed):

- Repository: `WOA-Project/Qualcomm-Reference-Drivers`, branch `master`
- Path: `8180_CLS/200.0.107.0/qcwlan6800sc8180.cab`
- CAB SHA-256: `959f9f37dc24d4658bf4e5b8ee9cb6bc43d35f3014d34498fcee8f324bc29ecb`

Extracted into a separate empty private directory with `7z x`, its INF is
UTF-16 and matches:

- `PCI\VEN_17CB&DEV_1101&SUBSYS_010817CB&REV_00` and `REV_01`
- `Class = Net`, `*PhysicalMediaType = 9` (Native 802.11), service `qcwlan`
- `qcwlan6800sc81.sys` (PE32+ ARM64), `qcwlan6800sc81.cat`,
  `wlanfw20.mbn`, `m3.bin`, `bdwlan.elf`, `bdwlan.e11`

The catalog was checked on the Crater CPU instance with:

```sh
osslsigncode verify -catalog qcwlan6800sc81.cat -in qcwlan6800sc81.sys
```

The SYS digest matched the catalog for version `1.0.2080.0000`. The signer
was Microsoft Windows Hardware Compatibility Publisher. The independent
chain check reported an expired certificate and no usable timestamp.
Windows package trust remains unverified. Keep the package private and
check Windows signing policy and SetupAPI logs during staging.

## Offline checks

`test_pcie_acpi.py` compiles and disassembles the MCFG and SSDT with
ACPICA `iasl`. It checks checksums, segment 0 buses 0–1 at 0x68000000,
the non-prefetchable 2 MiB BAR window at 0x60400000, the root bridge and
the `_ADR` path through 00:00.0 to 01:00.0. `qca6390.py` checks source
presence and a guarded, paused QEMU `info qtree` separately. It also validates
the package's INF IDs, ARM64 PE and firmware ELF architectures. The package
tests use generated fixtures when no private directory is provided.

Run on an isolated Crater CPU devbox (verify `hostname` first):

```sh
python3 -I -B wifi/test_pcie_acpi.py
export QCA6390_QEMU_SOURCE=/path/to/matching/qemu-tb371fc
export QCA6390_QEMU="$QCA6390_QEMU_SOURCE/build-tb371fc/qemu-system-aarch64"
python3 -I -B wifi/test_qca6390.py

python3 -I -B wifi/qca6390.py \
  --package /private/qcwlan-extracted \
  --qemu "$QCA6390_QEMU" \
  --firmware firmware
```

The CLI intentionally exits `1` while any prerequisite is missing and lists
the named blockers. See [test_qca6390.py](test_qca6390.py) for the unit and
pinned-stack assertions.

## Required next work

1. Resolve the INTx abort in QEMU. Confirm MCFG, PCI0, RP00 and WLAN in a
   guest ACPI dump and repeat the endpoint and BAR checks in installed Windows.
2. Implement DMA, interrupts, MHI/BHI firmware download and QMI services.
3. Stage the signed driver package privately in the Windows image and confirm
   PnP binding, a physical `qcwlan` NetAdapter and non-zero traffic.
4. Add the isolated modeled RF/network peer and repeat reconnect/recovery.
