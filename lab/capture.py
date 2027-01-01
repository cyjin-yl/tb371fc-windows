#!/usr/bin/env python3
"""Capture a TB371FC boot attempt. Never infer Windows progress from host events."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time


MACHINE = 'tb371fc,boot-el=1,firmware-framebuffer=on,ufs-enabled=on'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def pinned(path, expected):
    if not path.is_file() or not path.stat().st_size:
        raise ValueError(f'expected a nonempty regular file: {path}')
    if digest(path) != expected.lower():
        raise ValueError(f'SHA-256 mismatch: {path}')


class Monitor:
    def __init__(self, sock, trace):
        self.sock = sock
        self.trace = trace
        self.reader = sock.makefile('rb')
        self.seq = 0

    def receive(self, deadline):
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError('QMP deadline exceeded')
        self.sock.settimeout(left)
        line = self.reader.readline()
        if not line:
            raise EOFError('QEMU closed QMP, see qemu.log')
        self.trace.write(line)
        return json.loads(line)

    def call(self, name, *, absent=None, **kwargs):
        self.seq += 1
        command = {'execute': name, 'arguments': kwargs, 'id': self.seq}
        line = json.dumps(command).encode() + b'\n'
        self.trace.write(line)
        self.sock.sendall(line)
        deadline = time.monotonic() + 15
        while True:
            reply = self.receive(deadline)
            if 'event' in reply:
                continue
            if absent and reply.get('id') == self.seq:
                error = reply.get('error', {})
                if error.get('desc') == f'Input handler not found for event type {absent}':
                    return
                raise ValueError(f'expected disconnected {absent} input: {reply}')
            if reply.get('id') != self.seq or 'return' not in reply:
                raise ValueError(f'QMP {name}: {reply}')
            return reply['return']


# The board has one primary connector. Both HID devices share its USB 1.1 hub.
HID = (('usb-kbd', 'labkbd', '1.1'), ('usb-mouse', 'labmouse', '1.2'))


def hid_step(mon, offset):
    # Do not send a click, Enter or any other confirmation to Setup.
    if offset == 16:
        for _, name, _ in HID:
            mon.call('device_del', id=name)
    elif offset == 26:
        for driver, name, port in HID:
            mon.call('device_add', driver=driver, id=name, port=port,
                     bus='usb-bus.0', usb_version=1)
    elif offset in (0, 21, 60):
        events = [{'type': 'key', 'data': {'down': down, 'key': {'type': 'qcode', 'data': 'tab'}}}
                  for down in (True, False)]
        mon.call('input-send-event', events=events, absent='key' if offset == 21 else None)
    elif offset in (8, 22, 68):
        events = [{'type': 'rel', 'data': {'axis': 'x', 'value': -96 if offset == 68 else 96}}]
        mon.call('input-send-event', events=events, absent='rel' if offset == 22 else None)


def observe(mon, out, seconds, transport, media, cycle, usb_reference, power):
    if 'QMP' not in mon.receive(time.monotonic() + 30):
        raise ValueError('missing QMP greeting')
    mon.call('qmp_capabilities')
    objects = mon.call('qom-list', path='/')
    if not any(obj['name'] == 'machine' and obj['type'] == 'child<tb371fc-machine>'
               for obj in objects):
        raise ValueError('wrong QOM machine')
    if usb_reference:
        # Check the realized board before firmware probes the SD host.
        for prop in ('usb-reference', 'sdcc2-reference'):
            if mon.call('qom-get', path='/machine', property=prop) is not True:
                raise ValueError(f'missing board profile: {prop}')
    if power and mon.call('qom-get', path='/machine', property='mm8013-reference') is not True:
        raise ValueError('missing board profile: mm8013-reference')
    if transport != 'ramdisk':
        # Check both the active device and its underlying file. A writable
        # snapshot over a read-only image must not satisfy this contract.
        active = [d['inserted'] for d in mon.call('query-block') if 'inserted' in d]
        nodes = mon.call('query-named-block-nodes')
        expected = {'media': media}
        if transport in ('synthetic', 'synthetic-ufs'):
            expected = {f'lun{i}': media.with_name(f'lun{i}.raw') for i in range(6)}
            if transport == 'synthetic':
                expected['sd'] = media
        if len(nodes) != 2 * len(expected) or len(active) != len(expected):
            raise ValueError('unexpected block graph, refusing extra disks or overlays')
        for name, path in expected.items():
            ro = name != 'lun0'
            if not any(d.get('node-name') == name and d['drv'] == 'raw' and d['ro'] is ro
                       and d['file'] == str(path.resolve()) for d in active):
                raise ValueError(f'wrong active disk or permissions: {name}')
            if not any(n['drv'] == 'file' and n['file'] == str(path.resolve())
                       and n['ro'] is ro for n in nodes):
                raise ValueError(f'wrong file permissions: {name}')
    mon.call('cont')
    start = time.monotonic()
    marks = {1, min(seconds, 5), seconds}
    marks.update(t for t in (45, 180, 240, 270, 300, 360, 420, 480, 540) if t < seconds)
    if cycle is not None:
        # Observe each control before and after input, disconnect, and recovery.
        marks.update(cycle + t for t in (-1, 0, 5, 8, 13, 16, 21, 22, 26, 59, 60, 65, 68, 73))
    for mark in sorted(marks):
        time.sleep(max(0, start + mark - time.monotonic()))
        status = mon.call('query-status')['status']
        if status not in ('running', 'shutdown'):
            raise ValueError(f'unexpected guest state: {status}')
        if cycle is not None:
            if status == 'shutdown' or time.monotonic() - start > mark + 3:
                raise ValueError('guest stopped or missed HID capture deadline')
            hid_step(mon, mark - cycle)
        mon.call('query-cpus-fast')
        path = out / f'frame-{mark}.ppm'
        mon.call('screendump', filename=str(path))
        with path.open('rb') as frame:
            if frame.readline().strip() != b'P6' or frame.readline().split() != [b'2944', b'1840']:
                raise ValueError('unexpected TB371FC frame format')
            if frame.readline().strip() != b'255' or path.stat().st_size - frame.tell() != 2944 * 1840 * 3:
                raise ValueError('incomplete TB371FC frame')
        if transport != 'ramdisk' and (mark >= 45 or mark == seconds or status == 'shutdown'):
            mon.call('query-blockstats')
        if status == 'shutdown':
            break
    mon.call('quit')


def capture(args, report):
    out = args.out.resolve()
    ufs = args.transport in ('ufs', 'synthetic-ufs')
    for path, sha in ((args.firmware, args.firmware_sha256), (args.media, args.media_sha256)):
        pinned(path, sha)
    if args.transport == 'ramdisk' and args.media.stat().st_size > 120 * 1024 * 1024:
        raise ValueError('ramdisk exceeds the tb371fc-min loader window with DTB space reserved')
    if args.media.stat().st_size % (4096 if ufs else 512):
        raise ValueError('media size must be a whole number of sectors')
    # usb-profile.sh tags the first page of the pinned, uncompressed shim.
    if not args.usb_hid or not args.power:
        with args.firmware.open('rb') as firmware:
            firmware.seek(512)
            if firmware.read(12) == b'TB371FC-XHC0':
                if not args.usb_hid:
                    raise ValueError('XHC0 firmware requires --usb-hid')
                if firmware.read(8) == b'+TBPOWER' and not args.power:
                    raise ValueError('XHC0 + TBPOWER firmware requires --power')
    machine = MACHINE
    # Enabling the USB clocks also makes the firmware probe SDCC2, even
    # when booting without an SD card. Map the host on every USB launch.
    usb_reference = args.usb_hid or args.power
    if usb_reference or args.transport in ('sd', 'synthetic'):
        machine += ',sdcc2-reference=on'
    if usb_reference:
        machine += ',spmi-profile=reference,usb-reference=on'
    if args.power:
        machine += ',mm8013-reference=on'
    cmd = [str(args.qemu.resolve())]
    if args.file_ram:
        # QEMU creates and unlinks its temporary RAM file inside the private run directory.
        ram = out / 'guest-ram'
        ram.mkdir(mode=0o700)
        cmd += ['-object', json.dumps({'qom-type': 'memory-backend-file', 'id': 'labram',
                                       'size': 8192 * 1024 * 1024, 'mem-path': str(ram),
                                       'share': True, 'discard-data': True})]
        machine += ',memory-backend=labram'
    cmd += ['-M', machine, '-accel', 'tcg', '-m', '8192M', '-smp', '8',
           '-nodefaults', '-display', 'none', '-monitor', 'none', '-nic', 'none', '-no-reboot', '-no-shutdown',
           '-serial', 'file:uart.log', '-serial', 'file:uart-hs.log', '-qmp', 'stdio', '-S',
           '-kernel', str(args.firmware.resolve())]
    if args.usb_hid:
        cmd += ['-device', 'usb-hub,bus=usb-bus.0,port=1,id=labhub']
        for driver, name, port in HID:
            cmd += ['-device', f'{driver},bus=usb-bus.0,port={port},id={name},usb_version=1']
    if args.transport in ('synthetic', 'synthetic-ufs'):
        # Use the sibling storage builder's validated GPTs and policy, never
        # an arbitrary JSON argv file. Only the fresh synthetic LUN 0 is writable.
        try:
            from storage.media import devices
        except ModuleNotFoundError as exc:
            raise ValueError('set PYTHONPATH to the checkout containing storage/media.py') from exc
        name = 'lun0.raw' if ufs else 'sd.raw'
        if args.media.name != name:
            raise ValueError(f'synthetic storage requires the generated {name}')
        root = args.media.parent.resolve()
        if ufs:
            # As in storage/ufs_boot.py, board_sd omits the card. Drop its
            # block node as well. Check the six remaining LUNs before cont.
            cmd += devices(root, board_sd=True)[2:]
        else:
            cmd += devices(root)
    elif args.transport in ('ufs', 'sd'):
        backend = {'driver': 'raw', 'read-only': True, 'node-name': 'media',
                   'file': {'driver': 'file', 'read-only': True, 'filename': str(args.media.resolve())}}
        device = 'ufs-lu,bus=ufs0,drive=media,lun=0' if ufs else 'sd-card,bus=sd-bus,drive=media'
        cmd += ['-blockdev', json.dumps(backend), '-device', device]
    else:
        cmd += ['-initrd', str(args.media.resolve())]
    report.update(command=cmd, qemu_sha256=digest(args.qemu), transport=args.transport,
                  firmware_sha256=args.firmware_sha256, media_sha256=args.media_sha256)
    with (out / 'qemu.log').open('wb') as log, (out / 'qmp.jsonl').open('wb') as trace:
        host, guest = socket.socketpair()
        with host, guest, subprocess.Popen(cmd, stdin=guest, stdout=guest, stderr=log, cwd=out) as proc:
            guest.close()
            mon = Monitor(host, trace)
            try:
                observe(mon, out, args.seconds, args.transport, args.media, args.hid_cycle_at,
                        usb_reference, args.power)
                if proc.wait(timeout=10):
                    raise ValueError('QEMU exited unsuccessfully')
            finally:
                mon.reader.close()
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                report['exit_code'] = proc.returncode
                report['media_after_sha256'] = digest(args.media)
    # synthetic-ufs pins the initial writable system disk. Preserve both
    # hashes so guest writes are visible without treating them as SD writes.
    if args.transport != 'synthetic-ufs' and report['media_after_sha256'] != args.media_sha256.lower():
        raise ValueError('media changed during capture')
    report['capture_complete'] = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('qemu', 'firmware', 'media', 'out'):
        parser.add_argument('--' + key, type=Path, required=True)
    parser.add_argument('--firmware-sha256', required=True)
    parser.add_argument('--media-sha256', required=True)
    parser.add_argument('--transport', choices=('ramdisk', 'ufs', 'sd', 'synthetic', 'synthetic-ufs'), required=True,
                        help='read-only initrd, UFS or SD, or six generated LUNs (LUN 0 writable). '
                             'Pin sd.raw for synthetic, lun0.raw for synthetic-ufs without SD.')
    parser.add_argument('--file-ram', action='store_true',
                        help='use a temporary 8 GiB RAM file on private storage under --out')
    parser.add_argument('--seconds', type=int, default=10,
                        help='wall-clock observation interval, 1 to 3600 (default 10)')
    parser.add_argument('--power', action='store_true',
                        help='enable the TBPOWER firmware profile dependencies without adding HID devices')
    parser.add_argument('--usb-hid', action='store_true',
                        help='attach a USB hub, keyboard and mouse to the XHC0 firmware profile')
    parser.add_argument('--hid-cycle-at', type=int, metavar='SECOND',
                        help='send Tab and pointer motion, unplug both devices and repeat after reconnect')
    args = parser.parse_args()
    if args.hid_cycle_at is not None and (not args.usb_hid or not 2 <= args.hid_cycle_at <= args.seconds - 73):
        parser.error('HID cycle needs --usb-hid, a preceding frame and 73 seconds of capture')
    if not 1 <= args.seconds <= 3600:
        parser.error('seconds must be in [1, 3600]')
    os.umask(0o077)
    args.out.mkdir(mode=0o700)
    report = {'capture_complete': False, 'windows_stage': 'unverified', 'started': time.time()}
    try:
        capture(args, report)
    except (OSError, ValueError, EOFError, subprocess.TimeoutExpired) as exc:
        report['error'] = str(exc)
        print(exc, file=sys.stderr)
        return 1
    finally:
        report['artifacts'] = {p.name: digest(p) for p in args.out.iterdir() if p.is_file()}
        (args.out / 'capture.json').write_text(json.dumps(report, indent=2) + '\n')
    print('Capture complete. Windows stage unverified.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
