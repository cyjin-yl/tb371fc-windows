"""Drive unmodified AML through ACPICA with the real QTest MMIO bus."""
import os
import re
import socket
import subprocess
import tempfile
import unittest

from test_board import board
from test_spmi_pdc_route import RouteRig
from test_usb_reference import USBRig


def run_aml(r, commands, pin_changes=()):
    changes = iter(pin_changes)
    with tempfile.TemporaryFile() as output:
        parent, child = socket.socketpair()
        with parent, child, parent.makefile("rb") as requests:
            parent.settimeout(10)
            fd = child.fileno()
            with subprocess.Popen([os.environ["ACPI_QTEST"], "-di", "-b", commands,
                                   os.environ["POWER_AML"]], stdout=output,
                                  stderr=subprocess.STDOUT, pass_fds=(fd,),
                                  env=dict(os.environ, TB_QTEST_FD=str(fd))) as process:
                child.close()
                try:
                    for line in requests:
                        if line == b"interrupt 513\n":
                            r.assert_route(False)
                            r.pin(*next(changes))
                            r.assert_route(True)
                            parent.sendall(b"\x01")
                            continue
                        write, address, value = map(int, line.split())
                        if write:
                            r.put(address, value)
                            result = 0
                        else:
                            r.step(10_000)
                            result = r.get(address)
                        parent.sendall(f"{result}\n".encode())
                    code = process.wait(timeout=10)
                finally:
                    if process.poll() is None:
                        process.kill()
        output.seek(0)
        text = output.read().decode()
        if code or "failed with status" in text or "ACPI Error" in text:
            raise RuntimeError(text)
        return text


def integers(text, method):
    block = text.split(f"Evaluation of \\_SB.{method} returned object", 1)[1]
    return [int(word, 16) for word in re.findall(r"\[Integer\] = ([0-9A-F]+)",
                                                block.split("Evaluating ", 1)[0])]


class EventRig(USBRig, RouteRig):
    """Use the board wiring. Never intercept the SPMI output."""


class BatteryTable(unittest.TestCase):
    def test_battery_and_vbus_events(self):
        with board(rig=EventRig) as (r, _):
            # Only the GIC distributor belongs to the simulated OS here.
            # The AML must configure PDC, APIDs, and both edge detectors.
            r.prepare_parent()
            r.put(0x0b220010, 0)
            r.put(0x0b220114, 0)
            events = [(0, False), (4, False), (4, True), (0, True)]
            query = (r";interrupt 513;execute \_SB.BAT0._STA;"
                     r"execute \_SB.AC0._PSR")
            text = run_aml(r, r"execute \_SB.BAT0._INI;execute \_SB.GED0._EVT 0x200"
                           + query * len(events), events)
            samples = text.split("Evaluate GED _EVT (GSIV=513)")[1:]
            self.assertEqual([integers(s, "BAT0._STA")[0] for s in samples], [31, 15, 31, 31])
            self.assertEqual([integers(s, "AC0._PSR")[0] for s in samples], [0, 0, 0, 1])
            self.assertEqual(len(re.findall(r"Notify on \[AC0_\].*Value 0x80", text)), 3)
            self.assertEqual(len(re.findall(r"Notify on \[BAT0\].*Value 0x81", text)), 3)
            self.assertEqual(r.get(0x0b220114), 4)
            self.assertTrue(r.get(0x0b220010) & 2)
            r.assert_route(False)

    def test_methods(self):
        for ma, state, rate in ((1250, 2, 5000), (-600, 1, 2400), (0, 0, 0)):
            with self.subTest(ma=ma), board(ma=ma) as (r, _):
                r.reset_board()
                text = run_aml(r, r"execute \_SB.BAT0._INI;execute \_SB.BAT0._STA;"
                               r"execute \_SB.BAT0._BTP 15000;execute \_SB.BAT0._BST;"
                               r"execute \_SB.AC0._PSR;execute \_SB.BAT0._BIX")
                self.assertEqual(integers(text, "BAT0._STA"), [31], text)
                self.assertEqual(integers(text, "BAT0._BST"), [state, rate, 15400, 4000])
                self.assertEqual(integers(text, "AC0._PSR"), [1])
                info = integers(text, "BAT0._BIX")
                self.assertEqual(info[:8], [0, 0, 38500, 30800, 1, 3850, 3850, 1540])
                cycles, accuracy, *timing, gran1, gran2 = info[8:]
                self.assertEqual((cycles, accuracy), (27, 100000))
                self.assertEqual(timing, [0xffffffff] * 4)
                self.assertEqual((gran1, gran2), (4, 4))
                for value in ("0x80", "0x81"):
                    self.assertRegex(text, rf"Notify on \[BAT0\].*Value {value}")

    def test_missing_pack_and_unplug(self):
        with board() as (r, _):
            r.pin(4, False)
            r.pin(0, False)
            text = run_aml(r, r"execute \_SB.BAT0._INI;execute \_SB.BAT0._STA;"
                           r"execute \_SB.AC0._PSR")
            self.assertEqual(integers(text, "BAT0._STA"), [15])
            self.assertEqual(integers(text, "AC0._PSR"), [0])
