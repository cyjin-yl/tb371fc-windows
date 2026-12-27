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

    def call(self, name, **kwargs):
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
            if reply.get('id') != self.seq or 'return' not in reply:
                raise ValueError(f'QMP {name}: {reply}')
            return reply['return']


def observe(mon, out, seconds, transport, media):
    if 'QMP' not in mon.receive(time.monotonic() + 30):
        raise ValueError('missing QMP greeting')
    mon.call('qmp_capabilities')
    objects = mon.call('qom-list', path='/')
    if not any(obj['name'] == 'machine' and obj['type'] == 'child<tb371fc-machine>'
               for obj in objects):
        raise ValueError('wrong QOM machine')
    if transport == 'sd-snapshot':
        nodes = mon.call('query-named-block-nodes')
        if not any(node['drv'] == 'file' and node['file'] == str(media.resolve())
                   and node['ro'] is True for node in nodes):
            raise ValueError('SD source is not read-only')
    elif transport == 'ufs':
        blocks = mon.call('query-block')
        if not any(dev.get('inserted', {}).get('node-name') == 'media'
                   and dev['inserted']['ro'] is True for dev in blocks):
            raise ValueError('read-only UFS media not attached')
    mon.call('cont')
    start = time.monotonic()
    for mark in sorted({1, min(seconds, 5), seconds}):
        time.sleep(max(0, start + mark - time.monotonic()))
        status = mon.call('query-status')['status']
        if status not in ('running', 'shutdown'):
            raise ValueError(f'unexpected guest state: {status}')
        mon.call('query-cpus-fast')
        path = out / f'frame-{mark}.ppm'
        mon.call('screendump', filename=str(path))
        with path.open('rb') as frame:
            if frame.readline().strip() != b'P6' or frame.readline().split() != [b'2944', b'1840']:
                raise ValueError('unexpected TB371FC frame format')
            if frame.readline().strip() != b'255' or path.stat().st_size - frame.tell() != 2944 * 1840 * 3:
                raise ValueError('incomplete TB371FC frame')
        if status == 'shutdown':
            break
    if transport != 'ramdisk':
        mon.call('query-blockstats')
    mon.call('quit')


def capture(args, report):
    out = args.out.resolve()
    ufs = args.transport == 'ufs'
    for path, sha in ((args.firmware, args.firmware_sha256), (args.media, args.media_sha256)):
        pinned(path, sha)
    if args.transport == 'ramdisk' and args.media.stat().st_size > 120 * 1024 * 1024:
        raise ValueError('ramdisk exceeds the tb371fc-min loader window with DTB space reserved')
    if args.media.stat().st_size % (4096 if ufs else 512):
        raise ValueError('media size must be a whole number of sectors')
    machine = MACHINE + (',sdcc2-reference=on' if args.transport == 'sd-snapshot' else '')
    cmd = [str(args.qemu.resolve()), '-M', machine, '-accel', 'tcg', '-m', '8192M', '-smp', '8',
           '-nodefaults', '-display', 'none', '-monitor', 'none', '-nic', 'none', '-no-reboot', '-no-shutdown',
           '-serial', 'file:uart.log', '-serial', 'file:uart-hs.log', '-qmp', 'stdio', '-S',
           '-kernel', str(args.firmware.resolve())]
    if ufs:
        backend = {'driver': 'raw', 'read-only': True, 'node-name': 'media',
                   'file': {'driver': 'file', 'read-only': True, 'filename': str(args.media.resolve())}}
        cmd += ['-blockdev', json.dumps(backend), '-device', 'ufs-lu,bus=ufs0,drive=media,lun=0']
    elif args.transport == 'sd-snapshot':
        # sd-card requires write permission. QEMU discards the writable overlay on exit.
        source = str(args.media.resolve()).replace(',', ',,')
        cmd += ['-drive', f'if=none,id=sd0,format=raw,file={source},snapshot=on',
                '-device', 'sd-card,drive=sd0']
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
                observe(mon, out, args.seconds, args.transport, args.media)
                if proc.wait(timeout=10):
                    raise ValueError('QEMU exited unsuccessfully')
            finally:
                mon.reader.close()
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                report['exit_code'] = proc.returncode
                report['media_after_sha256'] = digest(args.media)
    if report['media_after_sha256'] != args.media_sha256.lower():
        raise ValueError('media changed during capture')
    report['capture_complete'] = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('qemu', 'firmware', 'media', 'out'):
        parser.add_argument('--' + key, type=Path, required=True)
    parser.add_argument('--firmware-sha256', required=True)
    parser.add_argument('--media-sha256', required=True)
    parser.add_argument('--transport', choices=('ramdisk', 'ufs', 'sd-snapshot'), required=True,
                        help='read-only FAT initrd, read-only 4Kn UFS LUN0, or SD with disposable writable overlay')
    parser.add_argument('--seconds', type=int, default=10,
                        help='wall-clock observation interval, 1 to 3600 (default 10)')
    args = parser.parse_args()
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
