# Windows on Arm for Lenovo TB371FC

Experimental Windows 11 Arm64 port for the 2023 Xiaoxin Pad Pro 12.7
(Snapdragon 870 / SM8250-AC, Adreno 650). [Arm64 Windows PE reached its
deployment shell from SDCC2](docs/acceptance.md#winpe-handoff). Installed
desktop and device acceptance remain open. There is no installable image.

The only acceptance environment is the [TB371FC QEMU fork](https://github.com/cyjin-yl/qemu-tb371fc)
with **`-M tb371fc`**. This project does not authorize tablet access or flashing.

## What counts as progress

| Stage | What to demonstrate on the board model | Status |
| --- | --- | --- |
| 0. Preparation | Identify board resources, inputs, dependencies and evidence requirements. | In progress |
| 1. Firmware | Observe the board UEFI handoff, ACPI tables and Windows Boot Manager entry. | Observed with TPM and SDCC2, PCIe disabled. See [WinPE handoff](docs/acceptance.md#winpe-handoff). |
| 2. Deployment | Deploy licensed Arm64 media to a disposable emulated disk. If using Windows PE, record which target disk it sees. | WinPE saw all six UFS LUNs. Installation remains open. |
| 3. Installed OS | Start the installed Windows kernel, reach an interactive desktop and repeat the boot without deployment media. | Untested |
| 4. Devices | Exercise each board function and its recovery path in that Windows guest. | Untested |

Start with the [device acceptance matrix](docs/acceptance.md) and
[contribution and evidence guide](docs/CONTRIBUTING.md). A firmware screen,
`virt` run, static check, simulated success response or third-party report
cannot pass a Windows guest test. A desktop proves only its own milestone.

## Project map

The work is divided by scope. A directory may arrive with its first implementation.

| Area | Responsibility |
| --- | --- |
| `firmware/` | Board UEFI, ACPI and OS handoff |
| `lab/` | Reproducible launches and run evidence |
| `storage/` | Emulated storage, deployment and boot volume |
| `power/` | Platform resources, power states, thermal control and resume |
| `devices/` | Peripheral drivers and functional checks |
| `wifi/` | QCA6390 driver-path prerequisites, package validation and C06 checks |
| `docs/` | Cross-component acceptance criteria, sources and contribution rules |

## Sources and scope

- The [hardware inventory](https://github.com/cyjin-yl/tb371fc-index/blob/52dc69f12d5baea1edd9b1e0a9586bf5cc992a2e/docs/hardware.md) and [Linux status](https://github.com/cyjin-yl/tb371fc-mainline/blob/2dac663e9ed930393b50d8deaba7b7cccbe33936/README.md) identify parts and wiring. The [QEMU hardware contract](https://github.com/cyjin-yl/qemu-tb371fc/blob/094cd1b4cdd1a1a6856893e2b184d4af211f45b4/tb371fc/docs/cross-project-hardware-contract.md) describes modeling limits.
- The independent same-board project [stepheneasyshot/TB37FC_Win11](https://github.com/stepheneasyshot/TB37FC_Win11/tree/29d0e77eb8aebaea8a542e8df305035b197e3e98) reports [WinPE deployment](https://github.com/stepheneasyshot/TB37FC_Win11/blob/29d0e77eb8aebaea8a542e8df305035b197e3e98/docs/stage4-winpe-usb-2026-12-19.md), [desktop entry](https://github.com/stepheneasyshot/TB37FC_Win11/blob/29d0e77eb8aebaea8a542e8df305035b197e3e98/docs/stage5a-win11-desktop-2026-12-20.md) and a [USB host failure despite started drivers](https://github.com/stepheneasyshot/TB37FC_Win11/blob/29d0e77eb8aebaea8a542e8df305035b197e3e98/docs/stage5b-v14-v15-usb-wrapup-2026-12-25.md). These are leads for test design. No results or binaries carry over.
- Consult [Windows 11 requirements](https://learn.microsoft.com/en-us/windows/whats-new/windows-11-requirements) and the [Qualcomm processor list](https://learn.microsoft.com/en-us/windows-hardware/design/minimum/supported/windows-11-supported-qualcomm-processors). This experiment makes no claim of Microsoft certification or vendor support.

## Licensing

No repository-wide license has been selected. Check each component for explicit
terms and retain upstream notices. A reference grants no redistribution rights.
Keep firmware, driver binaries, Windows media, device data and private evidence
out of the repository and public discussions.
