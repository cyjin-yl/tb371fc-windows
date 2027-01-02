# Windows guest acceptance matrix

This test plan derives from the
[board inventory and public sources](../README.md#sources-and-scope).
A listed part may lack a usable QEMU model, Windows driver or both.

Only an installed Arm64 Windows guest on [cyjin-yl/qemu-tb371fc](https://github.com/cyjin-yl/qemu-tb371fc)
with `-M tb371fc` can pass a device row. Record [run evidence](CONTRIBUTING.md)
for the precise configuration and function tested. Boot stages are tracked
[separately](../README.md#what-counts-as-progress). Generic `virt`, Linux,
WinPE, static ACPI checks, hard-coded success replies and third-party results
cannot pass a row. Neither a host exit code nor a screenshot alone suffices.

Use **Untested** for no qualifying run, **Blocked** for a named missing
prerequisite, **Failed** for a run that misses the criterion and **Passed**
for a reproducible observation with a linked sanitized report. Split mixed
results into narrower rows before claiming a pass. Record active model options
and any fallback. Do not infer physical performance, charging safety, optical
quality or hardware support from emulation.

## Warm restart coverage for S02

For the SDCC2 driver, repeat cold insertion, firmware → Windows and
Windows → firmware warm restart with a disposable card. Record card
detect, last successful command, bus mode, clock, CRC status and the
digest of a flushed scratch file. During shutdown, drain outstanding
writes before gating SDCLK and releasing bus power. Include the
redriver enable (GPIO 75) and separate card and I/O supplies in the
hardware description. Test the 1.8 V switch with SDR50 as well as any
higher modes the driver advertises.

The [TB371FC SR256 case](https://github.com/cyjin-yl/tb371fc-index/blob/4488e88/docs/pitfalls.md#missing-microsd-after-a-warm-restart)
is a Linux reference for a card detected but lost during CMD49. Linux
device-tree masks only affect consumers of that tree. S02 still needs
an installed Windows driver and an independent file round-trip.

## WinPE handoff

Deployment run `win599-29ada024` used Arm64 WinPE `10.0.26100.9457`, the
[board build at 6f4599e5](https://github.com/cyjin-yl/qemu-tb371fc/commit/6f4599e5885a8275e4ce132b258fdeb43a9e2554)
and [firmware](../firmware/README.md) combining the TPM patch with
[PCIe0 publication](https://github.com/cyjin-yl/tb371fc-windows/pull/25).
Use the model-only launcher, generated DT, TCG, eight CPUs, 8192 MiB RAM,
CPU A650 backend and `-M tb371fc,boot-el=1,firmware-framebuffer=on,ufs-enabled=on,sdcc2-reference=on,sdcc2-drive=sd,tpm-reference=on`.
The private PE loader used `truncatememory=0x160000000` to limit memory
use. Each boot used fresh [media](../storage/media.py) with the fallback
EFI loader present only on the read-only SD card.

| Profile | Observation |
| --- | --- |
| PCIe disabled | Firmware loaded `BOOTAA64.EFI` and `boot.wim` through SDCC2. PE ran from `X:\windows`, saved a fresh inventory on `C:` (TBWIN) and requested shutdown. No MCFG or PCI endpoint appeared. |
| Add `pcie-reference=on,qca6390=on` | Firmware configured BAR0. The merged QEMU build aborted in `pci_change_irq_level` on `bus->map_irq` before a Windows inventory. Toggling `PCI_COMMAND_INTX_DISABLE` with all pins low reproduced the abort in QTest. |
| Same options, private diagnostic QEMU build | Skipping calls for zero interrupt level changes in `pci_update_irq_disabled` allowed PE to complete and shut down. Windows listed MCFG, `ACPI\PNP0A08` and the `17CB:0108` bridge with `pci.inf` started. The [QCA6390 endpoint](../wifi/README.md#winpe-enumeration) had Code 28. Recheck on a merged QEMU fix. |

Both completed PE boots gave the following results. Neither qualifies an
installed Windows device row.

- **B06** — Firmware installed the TPM2 FIFO table and `TB37TPM0` SSDT.
  Windows listed TPM2 and identified `ACPI\MSFT0101\1` as Trusted Platform
  Module 2.0 with `FirmwareIdentified=1`. `tpm.inf` selected service `TPM`,
  which failed to start with Code 10 (`0xC0000186`). The TBS query returned
  `0x8028400F`. Readiness and a capability query remain open.
- **S01** — `storufs` started on `ACPI\QCOM24A5`. The native disk probe
  matched all six GPT identities, capacities and 4096-byte logical and
  physical sectors to UFS LUNs 0–5. Only LUN 0 accepted writes. LUNs 1–5
  reported write protection (error 19). Inventory files survived shutdown.
- **S02** — Firmware detected the card and used the SD device path.
  DiskPart saw only the six UFS disks in PE. Windows SDCC2 enumeration,
  media changes and file I/O remain unverified.

## Platform and boot

| ID | Function | Required observation | Status |
| --- | --- | --- | --- |
| B01 | UEFI and ACPI | Correlate firmware handoff with tables consumed by Windows. Check FADT, MADT, GTDT and DSDT/SSDT resources against the model and inspect enumeration errors. | Untested |
| B02 | CPU and memory | Show eight usable processors, per-core work and usable memory consistent with the configured RAM and reservations. | Untested |
| B03 | GIC and timers | Deliver timed wakeups and device interrupts, correlate completions with guest progress and check for missing or repeated interrupts. | Untested |
| B04 | SMMU and DMA | Match translated transfers to guest buffers and confirm a rejected out-of-range transfer leaves unrelated buffers intact. | Untested |
| B05 | Secure Boot | Check policy state from Windows and trace the accepted boot chain. Record a separate firmware rejection control for an untrusted test image. | Untested |
| B06 | TPM 2.0 | Record the guest-reported version and readiness and complete a non-destructive capability query. Keep identity material private. | Untested in installed Windows. [WinPE detected the TPM but reported Code 10](#winpe-handoff). |
| B07 | Installed boot | Remove deployment media, cold-boot the target disk and obtain fresh build, Arm64 and system-volume evidence from the installed OS. | Untested |
| B08 | Desktop | In a signed-in session, use guest input to open and manipulate a window. Match changing content to model scanout across successive frames. | Untested |
| B09 | Restart and shutdown | Request both from Windows. Verify a fresh boot after reset and a guest-initiated power-off without host intervention. | Untested |

## Storage and system buses

| ID | Function | Required observation | Status |
| --- | --- | --- | --- |
| S01 | UFS | Match controller, configured logical units, sector sizes, GPT and volume to the [emulated UFS path](https://github.com/cyjin-yl/qemu-tb371fc/blob/094cd1b4cdd1a1a6856893e2b184d4af211f45b4/tb371fc/docs/ufs-sm8250.md). Read back a flushed scratch file after restart with matching digest. | Untested in installed Windows. [WinPE saw six 4Kn LUNs](#winpe-handoff). |
| S02 | SDCC2 microSD | Detect card absence, insert a disposable card, verify file round-trip, safely eject and reinsert. Distinguish the card from UFS. | Blocked. [SD boot](#winpe-handoff) uses firmware Block I/O. Windows still needs a host driver and device description. |
| S03 | GENI I2C, SPI and UART | For each used controller, trace a guest request through its correct endpoint and interrupt. Report timeout handling and recovery per bus. | Untested |
| S04 | TLMM GPIO and SPMI | Follow a GPIO edge and PMIC transaction through their respective interrupt routes to the expected Windows consumers. | Untested |
| S05 | PCIe | Establish the board link, match endpoint resources and observe traffic and recovery through the bound driver. | Blocked by the [INTx assertion](#winpe-handoff) on the tested QEMU revision. |

## Display, graphics and acceleration

| ID | Function | Required observation | Status |
| --- | --- | --- | --- |
| G01 | Basic display | Track firmware framebuffer handoff to Windows display updates with the active adapter and mode identified. | Untested |
| G02 | DPU, dual DSI and DSC | Trace Windows modesetting through both links to complete 2944 × 1840 frames. Record NT36532 panel variant and tested rates separately for 30, 60, 120 and 144 Hz. | Untested |
| G03 | Dual KTZ8866 backlight | Change brightness in Windows, observe both controllers and restore the setting after screen-off. | Untested |
| G04 | Adreno 650 | Identify the active WDDM adapter and Direct3D feature level. Correlate a known render and readback with GPU submissions and fences. Exclude WARP and software fallback. | Untested |
| G05 | Venus video | Decode and encode known clips through the accelerator, verify output and identify hardware queue activity separately for each codec and direction. | Untested |
| G06 | NPU230 | Execute a known workload on the named accelerator, compare output with a reference and rule out CPU or GPU fallback. | Untested |

## Input and sensors

| ID | Function | Required observation | Status |
| --- | --- | --- | --- |
| I01 | NT36532 SPI touch | Track simultaneous contacts, edge coordinates, rotation and releases without stuck contacts. | Untested |
| I02 | AP500U pen | Observe proximity, pressure, stroke and release independently of touch. Test palm rejection and identify the panel rate. | Untested |
| I03 | CTN730 pen charging | Dock and remove the modeled pen. Correlate reported charging transitions with controller events. | Untested |
| I04 | I2C HID keyboard cover | Attach, type, release modifiers and detach. Verify tablet-mode changes independently of the lid switch. | Untested |
| I05 | Cover touchpad | Exercise pointer travel, clicks and gestures, then reconnect without stale input. | Untested |
| I06 | Power and volume keys | Observe individual down and up events and the corresponding Windows actions. | Untested |
| I07 | PM8150B haptics | Trigger and stop a bounded effect and verify actuator state returns to idle. | Untested |
| I08 | Goodix fingerprint | Require an authorized modeled biometric path with synthetic input, successful enrollment and distinct match and non-match outcomes. Keep real biometrics out of testing. | Untested |
| I09 | SLPI motion | Trace accelerometer and gyro samples through the sensor stack and verify rotation under a known orientation sequence. | Untested |
| I10 | Magnetometer | Apply distinct modeled vectors and observe corresponding heading changes. | Untested |
| I11 | Ambient light | Vary light input and observe sensor readings and automatic brightness response. | Untested |
| I12 | Hall and lid | Close and open the lid independently of cover attachment and verify reported state and configured wake behavior. | Untested |

## USB, external display and networking

| ID | Function | Required observation | Status |
| --- | --- | --- | --- |
| C01 | Type-C and PD | Trace attach, orientation, power and data role changes, negotiated contract, VBUS state and detach through PM8150B. | Untested |
| C02 | DWC3 / xHCI host | Enumerate a modeled USB HID device, receive input, unplug and reconnect. Check the actual downstream device even if the role driver started. | Untested |
| C03 | USB 3 and PS5169 | Record negotiated SuperSpeed and verify a bulk transfer digest in both orientations. Log USB 2 fallback separately. | Untested |
| C04 | USB device role | Expose a guest function to a modeled peer, exchange data and return to idle on disconnect. | Untested |
| C05 | DisplayPort Alt Mode | Negotiate DP, read sink modes, extend the Windows desktop and verify distinct external frames and hot-unplug recovery. | Untested |
| C06 | QCA6390 Wi-Fi | Scan and associate with an isolated modeled network, exchange traffic in both directions and reconnect after loss. | Blocked. [Diagnostic PE enumeration](../wifi/README.md#winpe-enumeration) reached Code 28. Driver staging, transport and RF remain open. |
| C07 | QCA6390 Bluetooth | Discover and pair a modeled peripheral through the UART transport, exercise a profile and reconnect. | Untested |

## Audio and imaging

| ID | Function | Required observation | Status |
| --- | --- | --- | --- |
| M01 | Four TFA9894 speakers | Route distinct guest signals through the audio DSP and TDM path to each amplifier. Verify channel assignment, mute and stop. | Untested |
| M02 | Dual internal microphones | Capture distinguishable modeled inputs through each channel and verify recorded samples and mute. | Untested |
| M03 | FSA4480 analog audio | Detect an analog accessory, exercise routing and restore speaker output on removal. | Untested |
| M04 | DP audio | Select the external audio endpoint and verify samples at the modeled sink, then return to internal audio. | Untested |
| M05 | RTC6226 FM | Tune the modeled receiver, report station and no-signal cases and verify the audio route. | Untested |
| M06 | Rear S5K4H7 camera | Capture changing frames through the Windows camera stack and verify format, orientation and stream restart. | Untested |
| M07 | GT9772 autofocus | Correlate a focus request with lens position changes and a focus result on known modeled imagery. | Untested |
| M08 | Front HI1339 camera | Select the front sensor independently, capture changing frames and switch back without stale frames. | Untested |

## Power and recovery

| ID | Function | Required observation | Status |
| --- | --- | --- | --- |
| P01 | Platform power and clocks | Trace Windows resource requests through clocks, regulators and power domains. Exercise idle and load on both CPU clusters and check for timeouts. | Untested |
| P02 | MM8013 battery gauge | Compare capacity, voltage, current direction and state changes with known modeled values. Report missing data explicitly. | Untested |
| P03 | PM8150B charger | Change supply presence and charging limits. Verify guest charging state and modeled current limit, including unplug. | Untested |
| P04 | Thermal and battery limits | Vary modeled temperature and current across thresholds and verify throttling and recovery. | Untested |
| P05 | RTC and alarms | Verify advancing guest time, persistence over restart without network sync and scheduled wake. | Untested |
| P06 | Sleep and resume | Record supported Windows sleep states and the state entered. Wake, check clocks and repeat storage, display, input and network operations. Screen blanking alone is insufficient. | Untested |
| P07 | Watchdog and reset | Correlate normal servicing and a separate bounded expiry test with reset cause and successful guest re-entry on a disposable image. | Untested |

For each row, include an independent failure or removal control where applicable.
Keep missing dependencies visible. A model that always returns ready or skips
the driver transaction invalidates the observation.
