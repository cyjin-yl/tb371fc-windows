# QCA6390 Wi-Fi driver path

C06 requires a Windows-visible Wi-Fi interface backed by the board QCA6390
(`PCI\VEN_17CB&DEV_1101`) on PCIe0, followed by scan, association,
bidirectional traffic and reconnect against an isolated modeled peer. The
current stack cannot create that interface, and a fake PCI ID, virtio-net or
a hard-coded success response would not satisfy the board contract.

## Current blockers

| Layer | Observed state |
| --- | --- |
| QEMU | The pinned `qemu-tb371fc` binary has no QCA6390 PCIe endpoint, MHI/BHI/QMI transport or Wi-Fi firmware/RF model. `pcie-reference=on` exposes only `qcom-sm8250-pcie`; `info qtree` has no child endpoint and the controller never leaves Detect. |
| Board firmware | `firmware/Windows.c` and `firmware/Dsdt.asl` publish FADT, MADT, GTDT and a CPU-only DSDT. There is no PCIe0 clock/GDSC/PHY/PERST initialization, MCFG, PCI0 or WLAN ACPI node. |
| Windows image | The 26300.9457 deployment image has no `qcwlan` driver and enumerates no `17CB:1101` device. It shows only KDNIC and loopback. |
| Runtime | No isolated QCA6390 radio/network peer exists for scan/association/data/reconnect. |

The signed ARM64 driver package is obtainable and matches this board, but it
is a private input and is not stored in this repository. It still needs a
corresponding enumerated device and firmware handoff before Windows can bind
it and create a network interface.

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

It reported the signed catalog digest match and the Microsoft Windows
Hardware Compatibility Publisher signer chain. That verifies package
identity/format only; it does not stage the driver or create an interface.

## Offline checks

`qca6390.py` validates a private extracted package (INF IDs, ARM64 PE,
firmware ELF architectures), checks the board firmware sources for
MCFG/PCI0/WLAN ACPI, and queries a pinned QEMU binary's device list and
`info qtree` for a QCA6390 endpoint. `test_qca6390.py` uses generated
fixtures plus an optional pinned-stack integration check.

Run on an isolated Crater CPU devbox (verify `hostname` first):

```sh
QCA6390_PACKAGE=/private/qcwlan-extracted \
QCA6390_QEMU=/private/qemu-system-aarch64 \
python3 -I -B wifi/test_qca6390.py

python3 -I -B wifi/qca6390.py \
  --package /private/qcwlan-extracted \
  --qemu /private/qemu-system-aarch64 \
  --firmware firmware
```

The CLI intentionally exits `1` while any prerequisite is missing and lists
the named blockers. See [test_qca6390.py](test_qca6390.py) for the unit and
pinned-stack assertions.

## Required next work

1. Model QCA6390 PCIe function/BARs, link-up and DMA in QEMU, then MHI/BHI
   firmware download and QMI services with real state transitions. Do not
   report WLAN completion from a fake PCI ID or a ready bit.
2. Add UEFI PCIe0 initialization and publish MCFG/PCI0/WLAN ACPI only after
   the model reports a real link.
3. Stage the signed driver package privately in the Windows image and confirm
   PnP binding, a physical `qcwlan` NetAdapter and non-zero traffic.
4. Add the isolated modeled RF/network peer and repeat reconnect/recovery.
