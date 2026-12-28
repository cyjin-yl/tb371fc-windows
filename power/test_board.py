"""Run with QEMU_BIN set and qemu-tb371fc/tb371fc/tests on PYTHONPATH."""
import os
import unittest
from argparse import Namespace
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from test_usb_reference import CHGR, CORE, DCDC, PMIC, USBIN, USBRig
from board import Controller


@contextmanager
def board(mv=4000, ma=1250, temp=2981, skin=0x3860, omit=None, rig=USBRig):
    words = {6: temp, 8: mv, 10: 0, 12: 4000, 14: 8000, 20: ma & 0xffff,
             42: 27, 44: 50, 60: 10000}
    raw = ";".join(f"{k:02x}={v:04x}" for k, v in words.items() if k != omit)
    extra = ["-global", "qcom-pm8150-usb.test-pins=on",
             "-global", "mm8013-reference.raw-samples=" + raw]
    if skin is not None:
        extra += ["-global", f"qcom-pm8150-usb.adc-samples=4:4f:{skin:x}"]
    args = Namespace(qemu=os.environ["QEMU_BIN"], base=CORE, ee=0,
                     machine="tb371fc,ufs-enabled=off,gcc-boot-configured=off,"
                             "spmi-profile=reference,usb-reference=on,mm8013-reference=on",
                     qom_path="/machine/spmi", extra_qemu_args=extra)
    with TemporaryDirectory() as tmp, closing(rig(args, Path(tmp))) as r:
        for pin in (4, 2, 1, 0):
            r.pin(pin, True)
        yield r, Controller(r)


class BoardTest(unittest.TestCase):
    def assert_cut(self, r):
        self.assertEqual(r.rb(CHGR, 0x42) & 1, 0)
        self.assertEqual(r.rb(USBIN, 0x40) & 1, 1)
        self.assertEqual(r.rb(DCDC, 0x0b), 0x40)

    def test_5v_and_hotplug(self):
        with board(ma=-600) as (r, controller):
            gauge, limits = controller.sample(5000, 1500)
            self.assertEqual((gauge.mv, gauge.ma, gauge.soc, gauge.temp_dc), (4000, -600, 50, 250))
            self.assertEqual((gauge.remaining_mah, gauge.full_mah, gauge.design_mah, gauge.cycles),
                             (4000, 8000, 10000, 27))
            self.assertEqual((r.rb(CHGR, 0x61), r.rb(CHGR, 0x70), r.rb(USBIN, 0x70)), (60, 80, 30))
            self.assertEqual(r.rb(CHGR, 0x42), 1)
            self.assertEqual(r.rb(CHGR, 6), 0)  # No automatic current integration.
            r.pin(0, False)
            self.assertEqual(controller.sample(5000, 1500)[1].reason, "detached")
            self.assert_cut(r)
            r.pin(0, True)
            controller.sample(5000, 3000)
            self.assertEqual((r.rb(CHGR, 0x42), r.rb(USBIN, 0x70)), (1, 60))
            controller.sample(9000, 3000)
            self.assert_cut(r)

    def test_termination_input_suspend(self):
        for mv, suspend in ((4410, 0), (4411, 1)):
            with self.subTest(mv=mv), board(mv=mv) as (r, controller):
                controller.sample(5000, 3000)
                r.command(f"set_irq_in {PMIC} charge-terminated 0 1")
                self.assertEqual(r.rb(CHGR, 6), 5)
                for contract in (1500, 1499):
                    controller.sample(5000, contract)
                    self.assertEqual(r.rb(CHGR, 0x42), 0)
                    self.assertEqual(r.rb(USBIN, 0x40), suspend)
                    if not suspend:
                        self.assertEqual(r.rb(USBIN, 0x70), contract // 50)

    def test_thermal_steps(self):
        with board(skin=9000) as (r, controller):
            for expected in (50, 40, 30, 20, 10, 10):
                gauge, _ = controller.sample(5000, 3000)
                self.assertEqual(gauge.ma, 1250)
                self.assertEqual(r.rb(CHGR, 0x61), expected)
                r.step(10_000_000_000)
            r.pin(0, False)
            controller.sample(5000, 3000)
            self.assert_cut(r)
            r.pin(0, True)
            self.assertEqual(controller.sample(5000, 3000)[1].fcc_ma, 500)
            self.assertEqual(r.rb(CHGR, 0x61), 10)

    def test_fault_interlocks(self):
        for case in (dict(temp=3182), dict(temp=2730), dict(mv=4451)):
            with self.subTest(case=case), board(**case) as (r, controller):
                r.wb(CHGR, 0x42, 1)
                controller.sample(5000, 3000)
                self.assert_cut(r)
        for case in (dict(omit=8), dict(skin=None)):
            with self.subTest(case=case), board(**case) as (r, controller):
                r.wb(CHGR, 0x42, 1)
                with self.assertRaises(OSError):
                    controller.sample(5000, 3000)
                self.assert_cut(r)
