# TB371FC WinPE input capture

Use an isolated cloud CPU and private storage. The only machine here is
`-M tb371fc`. This profile programs fixed QEMU registers and cannot be
used on a tablet. Do not connect host input, a host disk or a network.

## Firmware and media

Use [the firmware build](../firmware/README.md), [devices at dd94ad42](https://github.com/cyjin-yl/tb371fc-windows/tree/dd94ad429986da3eb5599f4c9d450cc0d5d81d17/devices)
and [the synthetic storage builder](https://github.com/cyjin-yl/tb371fc-windows/tree/0795a6628d544323219680cd5d60b6f75c64eb4a/storage).
Build [qemu-tb371fc](https://github.com/cyjin-yl/qemu-tb371fc/tree/5ebbbb0a0a89fa816c265db0914a465973f775e0)
with the tb371fc device profile, Pixman, TCG and FDT. Check that
`-device help` includes usb-hub, usb-kbd and usb-mouse.

The dedicated firmware incorporates the devices USB2 initialization and
XHC0 table directly. Do not chain UsbLoader.efi or install a second SSDT.
Keep a separate firmware build without the USB profile for the control run.
Use the uncompressed `out/uefi.kernel`. The profile marks the shim padding
so the launcher can reject a missing `--usb-hid` option before PHY access.
Older or compressed images lack this guard. Do not run this profile directly
without the three machine options listed in `usb-profile.sh`.
USB clocks also expose the SD host to firmware probes. The launcher enables
SDCC2 for every USB transport, even without an attached card.
Use a fresh directory for each build and each disk set. Obtain the AArch64
archive from [Microsoft secureboot_objects v1.7.2](https://github.com/microsoft/secureboot_objects/releases/tag/v1.7.2).

~~~sh
umask 077
bash firmware/build.sh "$work"
bash lab/usb-profile.sh "$work" "$devices"
bash lab/microsoft.sh "$work" "$archive"
python3 lab/verify.py "$iso" --locale zh-CN --cert "$work/microsoft-only/db.cer" --out "$verified"
~~~

Use only authorized media. For a baseline, pass the verified winpe directory
directly to storage/media.py with no WIM updates. Run the non-USB firmware
without either input option. Check the 2023 CA, dbx, Secure Boot, SD read-only
report, actual EFI handoff and a Windows Setup frame. The model does not
verify the firmware itself. Keep all binaries, keys, logs and captures private.

## UFS with the TBPOWER table

Use `--power` with firmware that publishes the TBPOWER SSDT. It selects
MM8013, the SPMI reference profile and USB reference clocks. It adds no USB
input devices. Both `--power` and `--usb-hid` require `sdcc2-reference=on`,
even with no SD card. With USB clocks running SdhciMsmDxe reads HOST_VERSION
at 0x088040fe. Omitting the host causes a synchronous external abort.
The launcher checks these board properties through QMP before continuing.

Use the [power profile](../power/TbPower.asl) and the UFS DXE stack in the
same firmware. Keep the regular USB input profile separate unless the
firmware also publishes XHC0. Enabling board options does not install AML.

To include both TBPOWER and XHC0 in the same UFS build, use a fresh
directory and the current checkout's `devices` sources. The combined shim
requires both `--power` and `--usb-hid` in `lab/capture.py`.

~~~sh
bash power/firmware.sh firmware "$work" --ufs
bash lab/usb-profile.sh "$work" devices
bash lab/microsoft.sh "$work" "$archive"
~~~

With `--transport ufs` pin a read-only LUN 0 image. With
`--transport synthetic-ufs` pin the initial writable lun0.raw from the
six-disk builder and set PYTHONPATH to its checkout. In both cases keep
the SD host empty. Require only the expected UFS nodes in QMP, no SD
backend and no initrd. Check the GPT boot path and the Windows driver
inventory separately. These checks do not establish battery or charging
behavior in Windows.

## Foreground diagnostic

The small user-mode program needs Clang, lld-link and mingw-w64 headers.
Run it on a **copy** of the verified PE tree. The following example assumes
absolute paths without spaces for the wimlib update commands. It changes
index 2 only, and does not patch any Microsoft executable or install a driver.

~~~sh
bash lab/pe-hid.sh "$headers" "$bin"
mkdir "$pe"
cp -a "$verified/winpe/." "$pe/"
printf '%s\r\n' '[LaunchApps]' '%SYSTEMROOT%\System32\wpeinit.exe' 'X:\pe-hid.exe' > "$bin/winpeshl.ini"
printf '%s\n' "add $bin/pe-hid.exe /pe-hid.exe" "add $bin/winpeshl.ini /Windows/System32/winpeshl.ini" |
    wimlib-imagex update "$pe/sources/boot.wim" 2
python3 "$storage/storage/media.py" "$disks" --winpe "$pe" > "$bin/drives.json"
sha256sum "$work/out/uefi.kernel" "$disks/sd.raw"
~~~

Record the two digests as FW_SHA and SD_SHA. First observe startup without
`--hid-cycle-at`. Pick an elapsed time when the guest window is visible
and stable. Allow at least 73 more seconds. Use a new disk set for a new
independent run. Keep the paths and hashes paired.

~~~sh
PYTHONPATH="$storage" python3 lab/capture.py --qemu "$qemu" \
  --firmware "$work/out/uefi.kernel" --firmware-sha256 "$FW_SHA" \
  --transport synthetic --media "$disks/sd.raw" --media-sha256 "$SD_SHA" \
  --file-ram --usb-hid --hid-cycle-at 720 --seconds 810 --out "$out"
~~~

Check uart.log for a halted USB2 port 2 and successful SSDT publication.
Compare the guest window at offsets relative to the requested second.

| Seconds | Evidence |
| --- | --- |
| −1, +5, +13 | Initial counters, Tab make, positive relative X |
| +16, +21, +22 | Unplug both HID devices, require QMP rejection for each absent handler and check unchanged guest input counters |
| +26, +59 | Reconnect both devices and check guest arrival counters |
| +65, +73 | A second Tab make and negative relative X |

The guest must remain in the foreground. Confirm the device tree and drivers
in WinPE separately. QMP acceptance, a changed screen, or a completed capture
alone cannot establish input. The cycle never clicks, submits a dialog or
accepts terms. A host quit at the time limit is not a guest shutdown. These
checks cover only emulated USB input in PE. They do not establish touch,
keyboard-cover, installed boot or desktop support.
