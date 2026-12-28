#!/usr/bin/env python3
"""Check XHC0 publication and ownership transfer on the TB371FC TCG board."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def check_sd(monitor, card):
    active = [b['inserted'] for b in monitor.command('query-block') if 'inserted' in b]
    nodes = monitor.command('query-named-block-nodes')
    if (len(active) != 1 or active[0]['node-name'] != 'sd' or
            sorted(n['drv'] for n in nodes) != ['file', 'raw'] or
            any(n['ro'] is not True or n['file'] != str(card) for n in nodes + active)):
        raise RuntimeError('Expected one protected SD card without overlays')


def check_path(lines, rejected):
    # Tie the verification result to the child on the same GPT partition.
    entry = r'\EFI\BOOT\BOOTAA64.EFI'
    paths = [s.removeprefix('Trying ') for s in lines if s.startswith('Trying ')
             and '/SD(0x0)/HD(1,GPT,' in s and s.endswith(entry)]
    if len(paths) != 1 or not any(s.startswith('Secure Boot: on') for s in lines):
        raise RuntimeError('Expected a Secure Boot firmware and one SD boot path')
    child = paths[0].removesuffix(entry) + r'\EFI\TB371FC\NEXT.EFI'
    if not any(s.startswith('[Security] ') and s.endswith(child + '.') for s in lines):
        raise RuntimeError('Missing same-volume NEXT.EFI verification')
    if rejected and ("The image doesn't pass verification: " + child not in lines or
                     not any('Image is not signed' in s for s in lines)):
        raise RuntimeError('Missing explicit rejection of unsigned NEXT.EFI')


def run(fat, device, expected, *, record=None, rejected=False):
    machine = ('tb371fc,boot-el=1,firmware-framebuffer=on,ufs-enabled=on,'
               'sdcc2-reference=on,spmi-profile=reference,usb-reference=on')
    if record is None:
        media = ['-initrd', str(fat)]
        serial = out / 'serial'
    else:
        record.mkdir(mode=0o700)
        serial = record / 'uart.log'
        machine += ',sdcc2-drive=sd'
        disk = {'driver': 'raw', 'node-name': 'sd', 'read-only': True,
                'file': {'driver': 'file', 'filename': str(fat), 'read-only': True}}
        media = ['-blockdev', json.dumps(disk)]
    sock = out / 'qmp'
    command = [str(qemu), '-M', machine,
               '-smp', '8', '-m', '8192', '-accel', 'tcg', '-display', 'none',
               '-monitor', 'none', '-serial', 'stdio', '-no-reboot', '-S',
               '-kernel', str(work / 'out/uefi.kernel'), *media,
               '-qmp', f'unix:{sock},server=on,wait=off']
    validate_command(command)
    if record is not None:
        (record / 'argv.json').write_text(json.dumps(command))
    with serial.open('wb') as stream, subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT) as proc:
        try:
            deadline = time.monotonic() + 90
            with connect(sock, proc, deadline) as peer:
                monitor = QMP(peer)
                monitor.command('qmp_capabilities')
                if record is not None:
                    check_sd(monitor, fat)
                if device:
                    args = dict(driver=device, id='peripheral', bus='usb-bus.0', port='1')
                    validate_qmp('device_add', args)
                    monitor.command('device_add', args)
                monitor.command('cont')
                try:
                    while not has_guest_shutdown(monitor.messages):
                        if time.monotonic() >= deadline or monitor.receive(0.5) is None:
                            raise RuntimeError('No guest shutdown')
                finally:
                    if record is not None:
                        (record / 'qmp.json').write_text(json.dumps(monitor.messages))
                if proc.wait(timeout=10):
                    raise RuntimeError('QEMU exited unsuccessfully')
        except BaseException:
            if proc.poll() is None:
                proc.kill()
            print(serial.read_bytes()[-1600:].decode(errors='replace'), file=sys.stderr)
            raise
    lines = serial.read_text(errors='replace').splitlines()
    if record is not None:
        check_path(lines, rejected)
    markers = [line for line in lines if line.startswith('TB-USB ')]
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


def signed_sd(keys, results):
    results.mkdir(mode=0o700)
    apps = out / 'apps'
    for name in ('UsbLoader.efi', 'UsbProbe.efi'):
        subprocess.run(['sbsign', '--key', keys / 'db.key', '--cert', keys / 'db.crt',
                        '--output', out / name, apps / name], check=True)
        subprocess.run(['sbverify', '--cert', keys / 'db.crt', out / name], check=True)

    for rejected in (False, True):
        card = out.resolve() / ('unsigned-child.raw' if rejected else 'signed.raw')
        subprocess.run(['bash', work / 'mainline/uefi/build.sh', 'sdcard',
                        out / 'UsbLoader.efi', card], check=True)
        # The firmware sdcard builder starts its single ESP at LBA 2048.
        esp = str(card) + '@@1048576'
        child = (apps if rejected else out) / 'UsbProbe.efi'
        subprocess.run(['mmd', '-i', esp, '::/EFI/TB371FC'], check=True)
        subprocess.run(['mcopy', '-i', esp, child, '::/EFI/TB371FC/NEXT.EFI'], check=True)
        card.chmod(0o400)
        for path, image in [('BOOT/BOOTAA64.EFI', out / 'UsbLoader.efi'),
                            ('TB371FC/NEXT.EFI', child)]:
            if subprocess.check_output(['mtype', '-i', esp, '::/EFI/' + path]) != image.read_bytes():
                raise RuntimeError('SD readback mismatch: ' + path)
        before = digest(card)
        print(before, card.name, flush=True)
        if rejected:
            run(card, None, [published, 'next image failed or returned'],
                record=results / 'unsigned-child', rejected=True)
        else:
            for name, device in [('empty', None), ('keyboard', 'usb-kbd'),
                                 ('mouse', 'usb-mouse'), ('cold', None)]:
                state = 'connected' if device else 'empty'
                run(card, device, [published, 'halted before exit', state + ' after exit'],
                    record=results / name)
        if digest(card) != before:
            raise RuntimeError('SD contents changed: ' + card.name)


if __name__ == '__main__':
    qemu, work, source, out = map(Path, sys.argv[1:5])
    sys.path.insert(0, str(source / 'tb371fc/scripts'))
    from boot_qmp import QMP, connect, has_guest_shutdown
    from model_only import validate_command
    from usb_hid_model_only import validate_qmp

    published = 'XHC0 published'
    if sys.argv[5:]:
        signed_sd(*map(Path, sys.argv[5:]))
        sys.exit(0)
    chain = volume('handoff', 'UsbLoader.efi', 'UsbProbe.efi')
    for device in (None, 'usb-kbd', 'usb-mouse'):
        state = 'connected' if device else 'empty'
        run(chain, device, [published, 'halted before exit', state + ' after exit'])
    run(volume('direct', 'UsbProbe.efi'), None, ['missing or invalid XHC0'])
    run(volume('missing', 'UsbLoader.efi'), None, [published, 'next image failed or returned'])
    run(volume('duplicate', 'UsbLoader.efi', 'UsbLoader.efi'), None,
        [published, 'publication failed'])
