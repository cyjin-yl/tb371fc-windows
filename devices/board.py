#!/usr/bin/env python3
"""TB371FC qtest components. Windows acceptance is a separate guest run."""
import argparse
import contextlib
import ctypes as ct
import hashlib
import json
import os
from pathlib import Path
import shlex
import struct
import subprocess
import sys
import tempfile

if not __debug__:
    raise SystemExit("Assertions required")

USB = 0x0a600000
HERE = Path(__file__).resolve().parent
U32 = ct.c_uint32
Read = ct.CFUNCTYPE(U32, U32)
Write = ct.CFUNCTYPE(None, U32, U32)
Delay = ct.CFUNCTYPE(None, U32)


class IO(ct.Structure):
    _fields_ = [('read', Read), ('write', Write), ('delay', Delay)]


def build_init(out):
    lib = out / 'host.so'
    subprocess.run([*shlex.split(os.getenv('CC', 'cc')), '-std=c11', '-fPIC',
                    '-Wall', '-Wextra', '-Werror', '-shared', str(HERE / 'usb_host.c'),
                    '-o', str(lib)], check=True)
    driver = ct.CDLL(str(lib))
    start = driver.tb_usb_host_init
    start.usb2_port = driver.tb_usb2_port
    start.usb2_port.argtypes = [ct.POINTER(IO)]
    start.usb2_port.restype = U32
    start.argtypes = [ct.POINTER(IO)]
    start.restype = ct.c_int
    return start


def start_host(r, start):
    # ctypes discards callback exceptions. Preserve the first transport error.
    errors = []

    def guard(fn):
        def call(*args):
            if not errors:
                try:
                    return fn(*args)
                except Exception as exc:
                    errors.append(exc)
            return 0
        return call

    io = IO(Read(guard(r.get)), Write(guard(r.put)), Delay(guard(lambda us: r.step(us * 1000))))
    status = start(ct.byref(io))
    if status == 0:
        r.usb2_port = start.usb2_port(ct.byref(io))
    if errors:
        raise errors[0]
    if status == 0 and not r.usb2_port:
        raise RuntimeError('No single USB2 root port in the supported protocol chain')
    return status


def usb_rig(args, path, device=None):
    from test_usb_reference import USBRig
    devices = ['-device', device + ',id=probe,bus=usb-bus.0,port=1'] if device else []
    return USBRig(argparse.Namespace(qemu=args.qemu, machine=(
        'tb371fc,ufs-enabled=off,gcc-boot-configured=off,'
        'spmi-profile=reference,usb-reference=on'), extra_qemu_args=devices,
        qom_path='/machine/usb0', base=USB, ee=0), path)


def check_usb(args, out):
    from test_usb_reference import GCTL, GSTS
    start = build_init(out)
    with contextlib.closing(usb_rig(args, out / 'primary')) as r:
        r.clock_hz('/machine/usb0/core-clk', 0)
        assert start_host(r, start) == 0
        assert r.gr(0xf004) & (1 << 31)
        for clk in ('core-clk', 'aux-clk'):
            r.clock_hz('/machine/usb0/' + clk, 19_200_000)
        assert r.ur(GCTL) & 0x3000 == 0x1000
        assert r.ur(0xc120) == 0x5533300a and r.ur(0) & 255 == 0x40
        # Host role alone must not expose xHCI while USB30_PRIM_BCR is held.
        r.command('set_irq_in /machine/usb0 reset 0 1')
        assert r.ur(0) & 255 != 0x40
        r.command('set_irq_in /machine/usb0 reset 0 0')
        r.uw(GCTL, 2 << 12)
        assert r.ur(0) & 255 != 0x40
        assert start_host(r, start) == 0
        x = Xhci(r)
        x.command(23)  # No-op command completion, via the real event ring.
        r.irq_level(True)
        r.memwrite(x.EVENT, bytes(256))
        r.uw(0x40, 5 | (1 << 10))  # Arm microframe wrap before gating.
        r.gw(0xf010, 0)
        r.step(2_048_000_001)
        assert r.memread(x.EVENT, 256) == bytes(256)
        r.gw(0xf010, 1)
        assert r.ur(0x44) & (1 << 12) and r.ur(GSTS) & (1 << 4)
        r.gw(0xf004, 1)
        r.step(3000)
        assert not r.gr(0xf004) & (1 << 31) and r.ur(0) & 255 != 0x40
        return {'core_hz': 19_200_000, 'completion_irq': True, 'gated_dma_fault': True}


class Xhci:
    """One slot, primary USB2 port and short, non-wrapping qtest rings."""
    CMD, EVENT, ERST = 0x80050000, 0x80051000, 0x80052000
    DCBAA, INPUT, OUTPUT = 0x80053000, 0x80054000, 0x80055000
    EP0, DATA = 0x80056000, 0x80057000

    def __init__(self, r):
        self.r = r
        self.portsc = 0x440 + 16 * (r.usb2_port - 1)
        self.cmd = self.CMD
        self.event = self.EVENT
        r.uw(0x40, 2)
        assert not r.ur(0x40) & 2
        r.memwrite(self.ERST, struct.pack('<QII', self.EVENT, 16, 0))
        r.put(USB + 0x58, self.CMD | 1, 8)
        r.put(USB + 0x70, self.DCBAA, 8)
        r.uw(0x78, 1)
        r.uw(0x1028, 1)
        r.put(USB + 0x1030, self.ERST, 8)
        r.put(USB + 0x1038, self.EVENT, 8)
        r.uw(0x1020, 2)
        r.uw(0x40, 5)

    def completion(self, kind, trb):
        self.r.step(1000)
        ptr, status, flags = struct.unpack('<QII', self.r.memread(self.event, 16))
        assert flags & 1 and (flags >> 10) & 63 == kind, (ptr, status, flags)
        assert status >> 24 == 1 and ptr == trb, (ptr, status, flags)
        self.event += 16
        return flags >> 24

    def command(self, kind, pointer=0, slot=0):
        flags = slot << 24 | kind << 10 | 1
        self.r.memwrite(self.cmd, struct.pack('<QII', pointer, 0, flags))
        self.r.uw(0x2000, 0)
        result = self.completion(33, self.cmd)
        self.cmd += 16
        return result

    def hid_protocol(self):
        r = self.r
        port = r.ur(self.portsc)
        assert port & 1, hex(port)
        r.uw(self.portsc, 0x210)  # power and port reset
        r.step(1000000)
        port = r.ur(self.portsc)
        assert port & 3 == 3, hex(port)
        # Port reset raises a port status change event for the USB2 logical root port.
        self.completion(34, r.usb2_port << 24)
        assert self.command(9) == 1
        r.memwrite(self.DCBAA + 8, struct.pack('<Q', self.OUTPUT))
        r.memwrite(self.INPUT, struct.pack('<II', 0, 3))
        speed = (port >> 10) & 15
        r.memwrite(self.INPUT + 32, struct.pack('<II', 1 << 27 | speed << 20, r.usb2_port << 16))
        r.memwrite(self.INPUT + 64, struct.pack('<IIQI', 0, 64 << 16 | 4 << 3 | 6,
                                               self.EP0 | 1, 8))
        assert self.command(11, self.INPUT, 1) == 1
        # Standard GET_DESCRIPTOR(CONFIGURATION), through the interface descriptor.
        setup = struct.pack('<BBHHHII', 0x80, 6, 0x0200, 0, 18, 8, 0x30841)
        data = struct.pack('<QII', self.DATA, 18, 0x10c01)
        status = struct.pack('<QII', 0, 0, 0x1021)
        r.memwrite(self.EP0, setup + data + status)
        r.uw(0x2004, 1)
        assert self.completion(32, self.EP0 + 32) == 1
        desc = r.memread(self.DATA, 18)
        assert desc[:2] == b'\x09\x02' and desc[9:11] == b'\x09\x04', desc
        assert desc[14:16] == b'\x03\x01', desc
        return desc[16]

    def exercise_input(self, keyboard):
        r = self.r
        # SET_CONFIGURATION(1) on EP0, followed by Configure Endpoint (DCI 3).
        ring = self.EP0 + 48
        setup = struct.pack('<BBHHHII', 0, 9, 1, 0, 0, 8, 0x841)
        r.memwrite(ring, setup + struct.pack('<QII', 0, 0, 0x11021))
        r.uw(0x2004, 1)
        assert self.completion(32, ring + 16) == 1
        ep1 = 0x80058000
        size = 8 if keyboard else 4
        r.memwrite(self.INPUT, struct.pack('<II', 0, 9))
        r.memwrite(self.INPUT + 32, struct.pack('<I', 3 << 27))
        r.memwrite(self.INPUT + 128, struct.pack('<IIQII', 6 << 16, size << 16 | 7 << 3 | 6,
                                                ep1 | 1, size | size << 16, 0))
        assert self.command(12, self.INPUT, 1) == 1
        reports = []
        for down in (True, False):
            # Prime IN before the event. A stale payload cannot satisfy the release.
            r.memwrite(self.DATA, b'\xcc' * size)
            r.memwrite(ep1, struct.pack('<QII', self.DATA, size, 0x421))
            r.uw(0x2004, 3)
            r.step(10_000_000)
            if keyboard:
                event = {'type': 'key', 'data': {'down': down, 'key': {'type': 'qcode', 'data': 'f8'}}}
            else:
                event = {'type': 'btn', 'data': {'down': down, 'button': 'left'}}
            r.monitor('input-send-event', {'events': [event]})
            r.step(10_000_000)
            assert self.completion(32, ep1) == 1
            reports.append(r.memread(self.DATA, size))
            ep1 += 16
        expected = bytes.fromhex('00 00 41 00 00 00 00 00' if keyboard else '01 00 00 00')
        assert reports == [expected, bytes(size)], reports
        return [data.hex() for data in reports]


def check_hid(args, out):
    start = build_init(out)
    result = {}
    for name, protocol in [('usb-kbd', 1), ('usb-mouse', 2)]:
        with contextlib.closing(usb_rig(args, out / name, name)) as r:
            assert start_host(r, start) == 0
            host = Xhci(r)
            actual = host.hid_protocol()
            assert actual == protocol, (name, actual)
            result[name] = host.exercise_input(name == 'usb-kbd')
            r.monitor('device_del', {'id': 'probe'})
            r.step(1_000_000)
            assert not r.ur(host.portsc) & 1
            r.monitor('device_add', {'driver': name, 'id': 'replug', 'bus': 'usb-bus.0', 'port': '1'})
            r.step(1_000_000)
            assert r.ur(host.portsc) & 1
    return result


def check_pep(args, out):
    import test_cpufreq_hw as hw
    profile = argparse.Namespace(qemu=args.qemu, machine=(
        'tb371fc,gcc-boot-configured=off,ufs-enabled=off,'
        'rpmh-profile=off,rpmh-boot-configured=off'))
    hw.default_unknown_profile_rejects_every_modeled_word_and_host_limit_stimulus(profile, out)
    with contextlib.closing(hw.CpuFreqRig(profile, out / 'cpu4', irq_domain=None)) as r:
        assert hw.CPU_FIRST == (0, 4, 7) and hw.BASES[1] == 0x18592000
        hw.cold_reference_exposes_the_explicit_xo_table_with_a_zero_initial_counter(r)
        # Switch only the cluster containing CPU 4. Read every per-core counter.
        r.write(1, hw.PERF_STATE, 1)
        before = [v for d in range(3) for v in hw.actual_counters(r, d)]
        r.step(10000)
        after = [v for d in range(3) for v in hw.actual_counters(r, d)]
        delta = [a - b for a, b in zip(after, before)]
        assert delta == [3072] * 4 + [6144] * 3 + [3072], delta
    hw.all_three_domains_drive_the_actual_dt_gic_routes_without_irq_interception(profile, out)
    return {'reference_cycle_delta': delta, 'epss_intids': [62, 63, 51]}



class Contact(ct.Structure):
    _fields_ = [('x', ct.c_uint16), ('y', ct.c_uint16), ('down', ct.c_uint8)]


def build_decoder(out):
    lib = out / 'touch.so'
    wrapper = ('#include "nt36532.h"\n'
               'int decode(const uint8_t *p, size_t n, struct tb_contact *c) '
               '{ return tb_nt36532_decode(p, n, c); }\n')
    subprocess.run([*shlex.split(os.getenv('CC', 'cc')), '-std=c11', '-fPIC', '-Wall',
                    '-Wextra', '-Werror', '-I', str(HERE), '-shared', '-x', 'c', '-',
                    '-o', str(lib)], input=wrapper, text=True, check=True)
    fn = ct.CDLL(str(lib)).decode
    fn.argtypes = [ct.c_char_p, ct.c_size_t, ct.POINTER(Contact)]
    fn.restype = ct.c_int
    return fn

def check_touch(args, out):
    import test_nt36532_reference as nvt
    with contextlib.closing(nvt.TouchRig(args.qemu, out)) as r:
        nvt.clocks_on(r)
        nvt.smmu(r)
        assert r.nread(0x1fb104, 6) == bytes.fromhex('ffffff326503')
        assert not r.touch_prop('firmware-executed')
        r.w(nvt.IRQ + 8, 0x75)
        r.w(nvt.IRQ + 12, 0)
        r.pointer(32767, 32767, True)
        assert r.r(nvt.IRQ + 12) == 1 and r.r(nvt.IRQ + 4) & 1
        assert r.nread(nvt.EVENT, 6)[0] == 10 and r.touch_prop('report-pending')
        data = r.report()
        point = nvt.decode(data)
        decode = build_decoder(out)
        contact = Contact()
        assert decode(data, len(data), contact)
        assert (contact.down, contact.x, contact.y) == (1, 18400, 29440)
        for index in (64, 78, 98):
            damaged = bytearray(data)
            damaged[index] ^= 1
            assert not decode(bytes(damaged), len(data), contact)
        assert not decode(data, len(data) - 1, contact)
        assert (contact.down, contact.x, contact.y) == (1, 18400, 29440)
        assert (point['x'], point['y'], point['id'], point['state']) == (18400, 29440, 1, 2)
        assert not r.r(nvt.IRQ + 4) & 1 and not r.touch_prop('report-pending')
        r.w(nvt.IRQ + 12, 0)
        assert r.r(nvt.IRQ + 12) == 0
        r.pointer(0, 0, False)
        assert r.r(nvt.IRQ + 12) == 1
        release = r.report()
        assert release == nvt.RELEASE and decode(release, len(release), contact)
        assert not contact.down
        assert not r.touch_prop('report-pending') and not r.r(nvt.IRQ + 4) & 1
        return {'press': point, 'release': True, 'gpio': 68}


CASES = {'pep': check_pep, 'usb': check_usb, 'hid': check_hid, 'touch': check_touch}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True, help='trusted qemu-tb371fc tree')
    parser.add_argument('--qemu', type=Path, required=True)
    parser.add_argument('--case', choices=['all', *CASES], default='all')
    args = parser.parse_args()
    sys.path.insert(0, str(args.source.resolve() / 'tb371fc/tests'))
    with args.qemu.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    args.qemu = str(args.qemu.resolve())
    for name, test in CASES.items():
        if args.case in ('all', name):
            with tempfile.TemporaryDirectory(prefix='tbdev-') as directory:
                result = test(args, Path(directory))
                print(json.dumps({'machine': 'tb371fc', 'scope': 'qtest', 'case': name,
                                  'qemu_sha256': digest, 'observed': result}), flush=True)


if __name__ == '__main__':
    main()
