# TB371FC device probes

These tools target Lenovo TB371FC on [qemu-tb371fc at 034817a7](https://github.com/cyjin-yl/qemu-tb371fc/tree/034817a73e16878646c3b8346f6de70f37e25369). Only observations from installed Windows on this machine, paired with the host run record, count toward the [acceptance matrix](../docs/acceptance.md). Keep raw output and licensed media private. No tablet, host USB passthrough, vendor payload or guest disk is needed for the component checks.

## Reproduce on an isolated cloud CPU instance

Use a trusted checkout of the pinned QEMU tree with its documented build dependencies. Set QSRC to its absolute path. The dedicated minimal build includes USB_HID and USB_HUB after [QEMU #289](https://github.com/cyjin-yl/qemu-tb371fc/pull/289).

~~~sh
set -eu
BUILD_DIR="$QSRC/build-tb371fc" JOBS=4 sh "$QSRC/tb371fc/scripts/build.sh"
QEMU="$QSRC/build-tb371fc/qemu-system-aarch64"
python3 -B "$QSRC/tb371fc/tests/test_model_only.py" --qemu "$QEMU"
python3 -B "$QSRC/tb371fc/tests/test_usb_hid.py" --qemu "$QEMU"
"$QEMU" -M tb371fc -device help | grep -E 'usb-(kbd|mouse|hub)'
sha256sum "$QEMU"
sh devices/el1.sh "$QEMU" "$QSRC"
timeout 90s python3 -B devices/board.py --source "$QSRC" --qemu "$QEMU" --case all
~~~

Use Clang and LLD 18 (set CLANG if versioned), Python 3.11+ and a host C11 compiler. The runner imports Python fixtures from the supplied trusted QEMU source tree. The EL1 script runs only locally compiled test images with native semihosting. Never use semihosting with an OS image or untrusted code. Both paths fail on a missing dependency or check. Run individual qtest cases by replacing all with pep, usb, hid or touch. Retain the exit status even when a preceding case printed a result.

* **B02/P01**. The fork's [boot-el.S](https://github.com/cyjin-yl/qemu-tb371fc/blob/034817a73e16878646c3b8346f6de70f37e25369/tb371fc/tests/boot-el.S) starts all eight CPUs and checks the EL1 virtual and physical timer pending bits. The independent timer-irq.S probe then takes real EL1 IRQ exceptions on each CPU. It repeats four physical/virtual pairs per core, checks the IAR interrupt ID and active bit, issues EOI and verifies deactivation. The negative control leaves CPU 4's virtual PPI disabled in its redistributor and requires a pending INTID 27 without delivery for one guest second. This demonstrates how a pending-only check can miss an interrupt delivery failure. It does not diagnose qcpep. The pep case checks that the default EPSS profile rejects unsupported accesses. With explicit synthetic tables it changes domain 1 (CPUs 4–6), observes all eight cycle deltas and checks independent GIC INTIDs 62/63/51. These counters do not measure execution speed.
* **C02**. The same cold-start C code runs through real AArch64 MMIO at EL1 and through qtest callbacks. Supply ordered 32-bit accesses and a microsecond delay. Call only on the cold reference machine before handing the controller to another driver. The function returns the first failed stage, leaves partially programmed hardware for diagnosis and requires a fresh instance after failure. It enables the shared XO gate, primary domain, BCR releases, master/AUX clocks and HS PHY, then checks DWC3 ID, role and xHCI. This implements a USB2 model path. VBUS sourcing, Type-C negotiation and SuperSpeed remain separate. The qtest controls exercise reset, role, event DMA/IRQ, stopped-clock DMA and power loss. Each HID gets the one shared root connector in a separate instance. The test addresses slot 1, reads the boot interface over EP0, sets configuration 1, queues interrupt IN, drives F8 or left click via QMP, checks press/release bytes, then checks unplug and reattach at PORTSC.
* **I01**. The independent [NT36532 endpoint](https://github.com/cyjin-yl/qemu-tb371fc/blob/034817a73e16878646c3b8346f6de70f37e25369/tb371fc/docs/nt36532-reference.md) uses SE14 CS0 and GPIO68. GPIO56 resets it. A short read must preserve the pending packet. The 108-byte DMA payload goes to the fork's decoder and the freestanding single-contact decoder in nt36532.h. Corrupt checksums, missing pressure and truncation must preserve the previous contact. No controller firmware, pen or simultaneous contacts are exercised.

## USB across ExitBootServices

Use the [firmware lab profile](https://github.com/cyjin-yl/tb371fc-windows/tree/e8aba54a7a857670f47a216fcad5efd1bb0328a4/firmware) in a separate checkout with its documented prerequisites. Use iasl, Clang 18 and lld-link 18 (override IASL, CLANG and LLD_LINK if versioned). The build requires a fresh output directory and uses the EDK II headers from that profile.

~~~sh
work=/absolute/path/to/new-work
JOBS=4 bash "$FIRMWARE_CHECKOUT/firmware/build.sh" "$work"
sh devices/build-efi.sh "$work" "$work/usb-apps"
sh devices/handoff.sh "$QEMU" "$work" "$QSRC"
~~~

The test builds a fresh pair of ARM64 applications and synthetic FAT volumes. It uses the pinned model_only launch checks and USB hotplug policy with TCG, 8 CPUs, 8192 MiB RAM, default firmware clocks and `-M tb371fc,boot-el=1,firmware-framebuffer=on,ufs-enabled=on,sdcc2-reference=on,spmi-profile=reference,usb-reference=on`. Keep SDCC2 enabled even without a card. The USB profile gates clocks that can otherwise lead SdhciMsmDxe to probe an unmapped HOST_VERSION register.

* Place **UsbLoader.efi** at `\EFI\BOOT\BOOTAA64.EFI`. It checks the lab SMBIOS identity, cold-starts the primary USB2 host, leaves xHCI halted and installs exactly one TB37XHC0 SSDT. XHC0 uses PNP0D10, MMIO 0x0a600000–0x0a603fff and level-high GSI 165. Only HS01 is connectable. This fixed-host profile must not be combined with a second description of the same controller.
* Place **UsbProbe.efi** at `\EFI\TB371FC\NEXT.EFI` on the same volume. The loader uses firmware LoadImage and StartImage. The probe checks the compiled SSDT byte for byte in the live XSDT and verifies port power, halt and connection state across ExitBootServices. Expect ordered UART markers and guest shutdown for the empty, keyboard and mouse cases. The direct probe, missing NEXT.EFI and nested loader must each fail at the expected stage.
* For separate WinPE integration on disposable private media, use the authorized ARM64 boot manager at NEXT.EFI instead of the probe. Keep the BCD and its referenced files, and meet firmware signature policy for both stages. The generated applications are unsigned. The automated test does not load Windows. Never deploy these applications to hardware.

This lab path does not test the QCOM2597 role switch. The installed Windows Usb, Keyboard and Mouse checks below require the URS path and do not accept this fixed-host configuration as URS evidence.

### Signed SD handoff

This optional test exercises both EFI images on a protected synthetic SDCC2 card. Use the
[SD-capable QEMU tree](https://github.com/cyjin-yl/qemu-tb371fc/tree/5ebbbb0a0a89fa816c265db0914a465973f775e0)
from [#287](https://github.com/cyjin-yl/qemu-tb371fc/pull/287), built as above. It includes
the [sdcc2-drive machine property](https://github.com/cyjin-yl/qemu-tb371fc/blob/5ebbbb0a0a89fa816c265db0914a465973f775e0/tb371fc/docs/sdcc2-empty-reference.md).
Use a fresh private firmware work directory. The [board build script](https://github.com/cyjin-yl/tb371fc-mainline/blob/2dac663e9ed930393b50d8deaba7b7cccbe33936/uefi/build.sh)
(BSD-2-Clause-Patent) creates disposable test keys and the GPT card. Install sbsigntool
and gdisk alongside the firmware dependencies. Keep the keys, images and logs private.

~~~sh
set -eu
umask 077
work=/absolute/path/to/new-sd-work
JOBS=4 bash firmware/build.sh "$work"
builder="$work/mainline/uefi/build.sh"
bash "$builder" keys "$work/test-keys"
WORK="$work" JOBS=4 bash "$builder" build --qemu --keys "$work/test-keys"
sh devices/handoff.sh "$QEMU" "$work" "$QSRC" --signed-sd "$work/test-keys" "$work/new-run"
~~~

The runner signs only its freshly built apps. It checks both FAT files, both read-only
block nodes, the same SD GPT path for both images, XHC0 and guest shutdown. It repeats
the empty boot after testing each HID, then requires an explicit firmware verification
failure for an unsigned child on a second card. Card digests must stay unchanged.
The new run directory retains per-boot command lines, UART output and QMP replies.
This tests lab key enforcement only. Use separate firmware for Microsoft-only WinPE
testing. Never chain this loader on a firmware profile that already publishes XHC0.

## Installed Windows ARM64

Use an authorized private overlay and a separate host record for each boot. Require QMP confirmation of the tb371fc machine, firmware and QEMU hashes, boot volume, ACPI revision and matching run ID. The guest's LENOVO/TB371FC GTDT and interrupt checks are consistency checks. They cannot authenticate the emulator. The minimal CPU-only DSDT needs additional devices and working drivers before the corresponding probes can succeed.

Run from an elevated native PowerShell process in the signed-in desktop. Keep the three files guest.ps1, input.cs and audio.cs together. Use a fresh process per invocation. Pass the launcher's GUID and retain the NDJSON privately. Failure of a probe exits 1 after the remaining requested cases. Missing prerequisites stop startup. A completed probe describes only its recorded observation.

~~~powershell
$run = [guid]::NewGuid() # use the same value in the private host record
.\devices\guest.ps1 -RunId $run -Case Pep,Usb,Keyboard -Seconds 30
~~~

* **Pep** records the most recent Kernel-Power event 41 with decimal BugcheckCode 257, when available. It separately requires a healthy QCOM2519 node, running qcpep and interrupt count progress on CPUs 0–7. An idle processor can give an inconclusive sample. [Bug check 0x101](https://learn.microsoft.com/en-us/windows-hardware/drivers/debugger/bug-check-0x101---clock-watchdog-timeout) parameter 4 identifies the unresponsive processor. The [same-board v13 report](https://github.com/stepheneasyshot/TB37FC_Win11/blob/29d0e77eb8aebaea8a542e8df305035b197e3e98/docs/stage5b-v13-pep-debug-2026-12-21.md) implicates CPU 4 but cannot establish the faulting instruction. Compare otherwise identical boots with and without the driver. Preserve per-CPU timer state and a matching-symbol dump privately. No probe changes registry start modes.
* **Usb, Keyboard, Mouse** require spmi-profile=reference,usb-reference=on and an initialized primary host. The [Kona INF identifiers](https://github.com/WOA-Project/windows_silicon_qcom_kona/tree/22221a09e02cb7054792427af60299b1c34d3c3e/Drivers/USBHost) and [v14 observations](https://github.com/stepheneasyshot/TB37FC_Win11/blob/29d0e77eb8aebaea8a542e8df305035b197e3e98/docs/stage5b-v14-usb-nopep-2026-12-23.md) motivate checking the URS host child independently of its parent. Match the primary core, power, SS, DM and DP GSIs 0xA5/0xA2/0x211/0x20F/0x20E. Attach usb-kbd or usb-mouse to usb-bus.0 port 1 and send F8 or a left click while its probe window is active. Repeat after unplug and reconnect. The guest checks the raw device's actual USB ancestry.
* **Touch** uses geni-spi-reference=on,nt36532-reference=on without a USB pointer. Send an absolute tap. The window [checks its client hit test](https://learn.microsoft.com/en-us/windows/win32/controls/about-static-controls#static-control-default-message-processing) and requires a matching PT_TOUCH pair and a non-USB NT36532 ancestor. The names NT36532 and NVT36532 are candidate bindings only. Correlate with SPI and GPIO traces. A real Windows touch transport driver remains necessary.
* **Display (G01)** checks panel dimensions and two GDI pixel values across compositor flushes. Confirm independent host scanout. **Wlan (C06)** samples traffic on a connected physical qcwlan adapter during separate isolated peer traffic. A signed ARM64 `qcwlan` package matching `17CB:1101` is available privately, but the pinned PCIe model has no QCA6390 endpoint/MHI/QMI model and the firmware has no PCIe root/WLAN ACPI; see [wifi/README.md](../wifi/README.md) and the [driver-path checks](../wifi/qca6390.py). **Audio (M01)** submits half a second of silent stereo PCM and checks the default render clock and buffer completion. **Battery (P02)** reports a capacity sample. **Bluetooth (C07)** checks bus enumeration only. These observations cannot establish DPU modesetting, Wi-Fi recovery, Bluetooth pairing, battery calibration or four-channel amplifier output. The pinned [PCIe model](https://github.com/cyjin-yl/qemu-tb371fc/blob/034817a73e16878646c3b8346f6de70f37e25369/tb371fc/docs/pcie-sm8250.md) has no Wi-Fi endpoint and the [TFA9894 model](https://github.com/cyjin-yl/qemu-tb371fc/blob/034817a73e16878646c3b8346f6de70f37e25369/tb371fc/docs/tfa9894-reference.md) has no PCM or DSP execution.

Use the linked projects under their own terms. The QEMU fixtures retain their file-specific GPL notices in the external tree. Vendor packages and third-party reports are references only. No redistribution rights for them are assumed.
