import unittest
from dataclasses import replace

from policy import Charger, Gauge, Policy


class PolicyTest(unittest.TestCase):
    def setUp(self):
        self.p = Policy()
        self.g = Gauge(250, 4000, 0, 4000, 8000, 1000, 27, 50, 10000)
        self.c = Charger(True, True, 0, False, False, 937)

    def tick(self, now, mv=5000, ma=3000):
        return self.p.update(now, self.g, self.c, mv, ma)

    def test_contract(self):
        for mv, ma in ((9000, 3000), (4999, 3000), (5000, 0), (5000, 49)):
            self.assertTrue(self.tick(0, mv, ma).suspend)
        self.assertEqual(self.tick(1, ma=1499).icl_ma, 1450)
        self.assertEqual(self.tick(2, ma=5000).icl_ma, 3000)

    def test_skin_is_separate_from_cell(self):
        for t, skin, fcc in ((0, 596, 3000), (1, 595, 2500), (10, 594, 2500),
                             (11, 594, 2000), (21, 590, 1500), (31, 588, 1000),
                             (41, 580, 500), (51, 580, 500), (61, 629, 500),
                             (62, 630, 3000)):
            self.c = replace(self.c, skin_mv=skin)
            self.assertEqual(self.tick(t).fcc_ma, fcc)

    def test_cell_hysteresis_and_renewed_holdoff(self):
        for boundary, fault, held, clear in ((0, -1, 19, 20), (450, 451, 431, 430)):
            self.p = Policy()
            for t, dc, reason in ((0, boundary, "charging allowed"),
                                  (1, fault, "temperature"), (61, held, "temperature"),
                                  (120, clear, "holdoff"), (121, clear, "charging allowed")):
                self.g = replace(self.g, temp_dc=dc)
                self.assertEqual(self.tick(t).reason, reason)

    def test_termination_persists_after_disable(self):
        self.c = replace(self.c, status=5)
        self.g = replace(self.g, mv=4410)
        full = self.tick(0)
        self.assertEqual((full.fcc_ma, full.suspend), (0, False))
        self.c = replace(self.c, status=7)
        for t, mv, suspended in ((1, 4411, True), (2, 4400, True), (3, 4399, False)):
            self.g = replace(self.g, mv=mv)
            self.assertEqual(self.tick(t).suspend, suspended)
        self.assertEqual(self.tick(4).fcc_ma, 3000)

    def test_overvoltage_without_termination(self):
        for t, mv, reason in ((0, 4450, "charging allowed"), (1, 4451, "overvoltage"),
                              (61, 4400, "full voltage creep"), (62, 4399, "charging allowed")):
            self.g = replace(self.g, mv=mv)
            self.assertEqual(self.tick(t).reason, reason)

    def test_faults_and_full_indicators(self):
        for fields in (dict(soc=101), dict(remaining_mah=8001), dict(full_mah=0),
                       dict(design_mah=0), dict(flags=0x800), dict(flags=0x40)):
            self.assertTrue(Policy().update(0, replace(self.g, **fields), self.c, 5000, 3000).suspend)
        for fields in (dict(overvoltage=True), dict(hard_temp=True), dict(status=6),
                       dict(battery=False), dict(skin_mv=0)):
            self.assertTrue(Policy().update(0, self.g, replace(self.c, **fields), 5000, 3000).suspend)
        for fields in (dict(flags=0x200), dict(soc=100)):
            full = Policy().update(0, replace(self.g, **fields), self.c, 5000, 1499)
            self.assertEqual((full.fcc_ma, full.icl_ma, full.suspend), (0, 1450, False))
