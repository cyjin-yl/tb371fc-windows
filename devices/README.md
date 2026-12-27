# TB371FC device probes

These tools target Lenovo TB371FC on [qemu-tb371fc at 094cd1b4](https://github.com/cyjin-yl/qemu-tb371fc/tree/094cd1b4cdd1a1a6856893e2b184d4af211f45b4). Only observations from installed Windows on this machine, paired with the host run record, count toward the [acceptance matrix](../docs/acceptance.md). Keep raw output and licensed media private. No tablet, host USB passthrough, vendor payload or guest disk is needed for the component checks.

## Reproduce on an isolated cloud CPU instance

Use a disposable checkout of the pinned QEMU tree with its build dependencies and pinned subprojects available. Set QSRC to its absolute path. The stock minimal build omits the default HID devices. Create a separate configuration in that checkout, leaving the board implementation and tests intact.

~~~sh
set -eu
profile="$QSRC/configs/devices/aarch64-softmmu"
test ! -e "$profile/tb371fc-win.mak"
{ cat "$profile/tb371fc.mak"; echo CONFIG_USB_HID=y; echo CONFIG_USB_HUB=y; } > "$profile/tb371fc-win.mak"
mkdir "$QSRC/build-win"
(
  cd "$QSRC/build-win"
  ../configure --target-list=aarch64-softmmu --with-devices-aarch64=tb371fc-win \
    --without-default-devices --without-default-features --enable-system --enable-tcg \
    --enable-fdt --enable-gcrypt --enable-pixman --disable-docs --disable-tools \
    --disable-guest-agent --disable-debug-info --extra-cflags=-O0
  ninja -j2 qemu-system-aarch64
)
QEMU="$QSRC/build-win/qemu-system-aarch64"
"$QEMU" -M tb371fc -device help | grep -E 'usb-(kbd|mouse|hub)'
sha256sum "$QEMU"
sh devices/el1.sh "$QEMU" "$QSRC"
timeout 90s python3 -B devices/board.py --source "$QSRC" --qemu "$QEMU" --case all
~~~

Use Clang and LLD 18 (set CLANG if versioned), Python 3.11+ and a host C11 compiler. The runner imports Python fixtures from the supplied trusted QEMU source tree. The EL1 script runs only locally compiled test images with native semihosting. Never use semihosting with an OS image or untrusted code. Both paths fail on a missing dependency or check. Run individual qtest cases by replacing all with pep, usb, hid or touch. Retain the exit status even when a preceding case printed a result.

* **B02/P01**. The fork's [boot-el.S](https://github.com/cyjin-yl/qemu-tb371fc/blob/094cd1b4cdd1a1a6856893e2b184d4af211f45b4/tb371fc/tests/boot-el.S) starts all eight CPUs and checks the EL1 virtual and physical timer pending bits. The independent timer-irq.S probe then takes real EL1 IRQ exceptions on each CPU. It repeats four physical/virtual pairs per core, checks the IAR interrupt ID and active bit, issues EOI and verifies deactivation. The negative control leaves CPU 4's virtual PPI disabled in its redistributor and requires a pending INTID 27 without delivery for one guest second. This demonstrates how a pending-only check can miss an interrupt delivery failure. It does not diagnose qcpep. The pep case checks that the default EPSS profile rejects unsupported accesses. With explicit synthetic tables it changes domain 1 (CPUs 4–6), observes all eight cycle deltas and checks independent GIC INTIDs 62/63/51. These counters do not measure execution speed.
* **C02**. The same cold-start C code runs through real AArch64 MMIO at EL1 and through qtest callbacks. Supply ordered 32-bit accesses and a microsecond delay. Call only on the cold reference machine before handing the controller to another driver. The function returns the first failed stage, leaves partially programmed hardware for diagnosis and requires a fresh instance after failure. It enables the shared XO gate, primary domain, BCR releases, master/AUX clocks and HS PHY, then checks DWC3 ID, role and xHCI. This implements a USB2 model path. VBUS sourcing, Type-C negotiation and SuperSpeed remain separate. The qtest controls exercise reset, role, event DMA/IRQ, stopped-clock DMA and power loss. Each HID gets the one shared root connector in a separate instance. The test addresses slot 1, reads the boot interface over EP0, sets configuration 1, queues interrupt IN, drives F8 or left click via QMP, checks press/release bytes, then checks unplug and reattach at PORTSC.
* **I01**. The independent [NT36532 endpoint](https://github.com/cyjin-yl/qemu-tb371fc/blob/094cd1b4cdd1a1a6856893e2b184d4af211f45b4/tb371fc/docs/nt36532-reference.md) uses SE14 CS0 and GPIO68. GPIO56 resets it. A short read must preserve the pending packet. The 108-byte DMA payload goes to the fork's decoder and the freestanding single-contact decoder in nt36532.h. Corrupt checksums, missing pressure and truncation must preserve the previous contact. No controller firmware, pen or simultaneous contacts are exercised.

## USB across ExitBootServices

Use the [source-only firmware profile](https://github.com/cyjin-yl/tb371fc-windows/tree/d3e7780fe58e498c196919a43b07b39af9fb8e6e/firmware) in a separate checkout. Build it with its documented prerequisites. Set CLANG and LLD_LINK to the Clang and lld-link 18 executables when versioned. Keep 8192 MiB guest RAM and the default firmware clock setup for the UART. The USB keyboard needs the HID-enabled QEMU above.

~~~sh
work=/absolute/path/to/new-work
JOBS=2 bash "$FIRMWARE_CHECKOUT/firmware/build.sh" "$work"
sh devices/handoff.sh "$QEMU" "$work"
~~~

Use boot-el=1 for the lab handoff. Keep sdcc2-reference=on **even for a FAT ramdisk** with this firmware and usb-reference=on. The [board](https://github.com/cyjin-yl/qemu-tb371fc/blob/094cd1b4cdd1a1a6856893e2b184d4af211f45b4/hw/arm/lenovo-tb371fc.c#L2708-L2712) enables parentless clock gates for USB. The SDCC2 AHB gate can then indicate clock-on even without a mapped controller. The firmware's SdhciMsmDxe reads HOST_VERSION at 0x088040fe and takes a synchronous external abort before loading the application. No SD card image is needed.

The runner creates a temporary FAT image containing only the standalone ARM64 EFI application. It checks the lab SMBIOS Type 1 identity before MMIO, starts the primary controller and leaves the xHCI engine halted with no DMA rings. Both boots require a powered USB2 port and stable connection status across ExitBootServices, first empty and then with the keyboard attached. The runner checks ordered UART markers and QEMU shutdown. The probe never chains into an OS. It leaves the CPU-only ACPI profile unchanged and does not establish URS enumeration, HID driver binding or Windows startup. Never deploy this application to hardware.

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
* **Display (G01)** checks panel dimensions and two GDI pixel values across compositor flushes. Confirm independent host scanout. **Wlan (C06)** samples traffic on a connected physical qcwlan adapter during separate isolated peer traffic. **Audio (M01)** submits half a second of silent stereo PCM and checks the default render clock and buffer completion. **Battery (P02)** reports a capacity sample. **Bluetooth (C07)** checks bus enumeration only. These observations cannot establish DPU modesetting, Wi-Fi recovery, Bluetooth pairing, battery calibration or four-channel amplifier output. The pinned [PCIe model](https://github.com/cyjin-yl/qemu-tb371fc/blob/094cd1b4cdd1a1a6856893e2b184d4af211f45b4/tb371fc/docs/pcie-sm8250.md) has no Wi-Fi endpoint and the [TFA9894 model](https://github.com/cyjin-yl/qemu-tb371fc/blob/094cd1b4cdd1a1a6856893e2b184d4af211f45b4/tb371fc/docs/tfa9894-reference.md) has no PCM or DSP execution.

Use the linked projects under their own terms. The QEMU fixtures retain their file-specific GPL notices in the external tree. Vendor packages and third-party reports are references only. No redistribution rights for them are assumed.
