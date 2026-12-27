"""Drive unmodified AML through ACPICA with the real QTest MMIO bus."""
import os
import re
import socket
import subprocess
import tempfile
import unittest

from test_board import board


def run_aml(r, commands):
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


class BatteryTable(unittest.TestCase):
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
                self.assertEqual(info[:6], [0, 0, 38500, 30800, 1, 3850])
                self.assertEqual(info[10], 27)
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
