#!/usr/bin/env python3
"""Check XHC0 publication and ownership transfer on the diskless TCG board."""
from pathlib import Path
import subprocess
import sys
import time


def run(fat, device, expected):
    serial = out / 'serial'
    sock = out / 'qmp'
    command = [str(qemu), '-M', 'tb371fc,boot-el=1,firmware-framebuffer=on,ufs-enabled=on,'
               'sdcc2-reference=on,spmi-profile=reference,usb-reference=on',
               '-smp', '8', '-m', '8192', '-accel', 'tcg', '-display', 'none',
               '-monitor', 'none', '-serial', 'stdio', '-no-reboot', '-S',
               '-kernel', str(work / 'out/uefi.kernel'), '-initrd', str(fat),
               '-qmp', f'unix:{sock},server=on,wait=off']
    validate_command(command)
    with serial.open('wb') as stream, subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT) as proc:
        try:
            deadline = time.monotonic() + 90
            with connect(sock, proc, deadline) as peer:
                monitor = QMP(peer)
                monitor.command('qmp_capabilities')
                if device:
                    args = dict(driver=device, id='peripheral', bus='usb-bus.0', port='1')
                    validate_qmp('device_add', args)
                    monitor.command('device_add', args)
                monitor.command('cont')
                while not has_guest_shutdown(monitor.messages):
                    if time.monotonic() >= deadline or monitor.receive(0.5) is None:
                        raise RuntimeError('No guest shutdown')
                if proc.wait(timeout=10):
                    raise RuntimeError('QEMU exited unsuccessfully')
        except BaseException:
            if proc.poll() is None:
                proc.kill()
            print(serial.read_bytes()[-1600:].decode(errors='replace'), file=sys.stderr)
            raise
    markers = [line for line in serial.read_text(errors='replace').splitlines()
               if line.startswith('TB-USB ')]
    if markers != ['TB-USB ' + line for line in expected]:
        raise RuntimeError((device, expected, markers))
    print(fat.stem, device or 'empty', *markers, sep=' | ', flush=True)


def volume(name, entry, child=None):
    fat = out / (name + '.fat')
    subprocess.run(['bash', work / 'mainline/uefi/build.sh', 'disk', out / 'apps' / entry, fat],
                   check=True)
    if child:
        subprocess.run(['mmd', '-i', fat, '::/EFI/TB371FC'], check=True)
        subprocess.run(['mcopy', '-i', fat, out / 'apps' / child, '::/EFI/TB371FC/NEXT.EFI'],
                       check=True)
    return fat


if __name__ == '__main__':
    qemu, work, source, out = map(Path, sys.argv[1:])
    sys.path.insert(0, str(source / 'tb371fc/scripts'))
    from boot_qmp import QMP, connect, has_guest_shutdown
    from model_only import validate_command
    from usb_hid_model_only import validate_qmp

    published = 'XHC0 published'
    chain = volume('handoff', 'UsbLoader.efi', 'UsbProbe.efi')
    for device in (None, 'usb-kbd', 'usb-mouse'):
        state = 'connected' if device else 'empty'
        run(chain, device, [published, 'halted before exit', state + ' after exit'])
    run(volume('direct', 'UsbProbe.efi'), None, ['missing or invalid XHC0'])
    run(volume('missing', 'UsbLoader.efi'), None, [published, 'next image failed or returned'])
    run(volume('duplicate', 'UsbLoader.efi', 'UsbLoader.efi'), None,
        [published, 'publication failed'])
