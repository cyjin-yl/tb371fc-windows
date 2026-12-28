"""QTest only. Requires the tb371fc test modules from the sibling QEMU tree."""
from geni_i2c_test_contract import (M_CLK, M_CLEAR, M_CMD, M_STATUS, RX_FIFO,
                                    RX_LEN, RX_STATUS, SCL, TX_FIFO, TX_LEN,
                                    cold_operations, command_value)
from test_usb_reference import ADCL, BATIF, CHGR, DCDC, TYPEC, USBIN, adc_start
from policy import Charger, Gauge, Policy

SE3 = 0x98c000
VOTE = 0x152008


def initialize(r):
    r.put(VOTE, r.get(VOTE) | 0x20c0)
    for op in cold_operations():
        if op.direction == "write":
            r.put(SE3 + op.offset, op.value)
    r.put(SE3 + M_CLK, 0x21)
    r.put(SE3 + SCL, 0x702818)


def read_word(r, reg):
    r.put(SE3 + M_CLEAR, 0xffffffff)
    r.put(SE3 + TX_LEN, 1)
    r.put(SE3 + RX_LEN, 2)
    r.put(SE3 + M_CMD, command_value(3, 0x55))
    r.put(SE3 + TX_FIFO, reg)
    for _ in range(12):
        r.step(100_000)
        status = r.get(SE3 + M_STATUS)
        if status & 0x43e:
            raise OSError(f"MM8013 {reg:#x} failed with {status:#x}")
        if status & 1:
            if r.get(SE3 + RX_STATUS) & 0xffff != 1:
                raise OSError("no complete MM8013 word")
            return r.get(SE3 + RX_FIFO) & 0xffff
    raise TimeoutError(f"MM8013 {reg:#x}")


def read_gauge(r):
    temp, mv, flags, remaining, full, raw, cycles, soc, design = (
        read_word(r, reg) for reg in (6, 8, 10, 12, 14, 20, 42, 44, 60))
    return Gauge(temp - 2731, mv, flags, remaining, full,
                 raw - 65536 if raw >= 32768 else raw, cycles, soc, design)


def read_charger(r):
    adc_start(r, 0x4f, ADCL)
    r.step(100_000)
    code = r.rb(ADCL, 0x50, 2)
    if r.rb(ADCL, 8) != 1 or not 0 < code < 0x70e4:
        raise OSError("missing charger skin ADC5 sample")
    # A connected Type-C source, observed VBUS, and vSafe5V are all required.
    plugged = (r.rb(USBIN, 0x10) & 0x10 and r.rb(TYPEC, 6) == 8 and
               r.rb(TYPEC, 0x0a) & 0x20)
    return Charger(bool(plugged), not r.rb(BATIF, 0x10) & 0x30,
                   r.rb(CHGR, 6) & 7, bool(r.rb(CHGR, 7) & 2),
                   bool(r.rb(CHGR, 13) & 15), code * 1875 // 0x70e4)


def write_checked(r, apid, reg, value, mask=0xff):
    if mask != 0xff:
        value |= r.rb(apid, reg) & ~mask
    r.wb(apid, reg, value)
    if r.rb(apid, reg) != value:
        raise OSError(f"SPMI readback mismatch at {apid}:{reg:#x}")


def apply_limits(r, limits):
    enable = bool(limits.fcc_ma)
    write_checked(r, CHGR, 0x42, 0, 1)
    if enable:
        write_checked(r, CHGR, 0x70, 80)  # 3600 + 80 * 10 mV
        write_checked(r, CHGR, 0x61, limits.fcc_ma // 50)
    if not limits.suspend:
        write_checked(r, USBIN, 0x70, limits.icl_ma // 50)
    write_checked(r, USBIN, 0x40, int(limits.suspend), 1)
    if enable:
        if r.rb(DCDC, 0x0b) & 0x11 != 0x11:
            raise OSError("USB power path not valid")
        write_checked(r, CHGR, 0x42, 1, 1)


class Controller:
    def __init__(self, rig):
        self.r = rig
        self.policy = Policy()
        self.enabled = False
        initialize(rig)

    def sample(self, contract_mv, contract_ma):
        r = self.r
        try:
            gauge = read_gauge(r)
            charger = read_charger(r)
            now = r.last_clock / 1e9
            # Losing VBUS alone leaves CHGR_EN set on this model. A watchdog
            # bite clears it even if we first sample after the cable came out.
            if self.enabled and charger.status == 7:
                limits = self.policy.fault(now, "unexpected charger shutdown")
            else:
                limits = self.policy.update(now, gauge, charger, contract_mv, contract_ma)
            apply_limits(r, limits)
            self.enabled = bool(limits.fcc_ma)
            return gauge, limits
        except (OSError, AssertionError, RuntimeError) as error:
            self.enabled = False
            self.policy.fault(r.last_clock / 1e9, "bus error")
            # Attempt both interlocks even if one cannot be confirmed.
            failures = []
            for apid, reg, bit in ((CHGR, 0x42, 0), (USBIN, 0x40, 1)):
                try:
                    write_checked(r, apid, reg, bit, 1)
                except (OSError, AssertionError, RuntimeError) as failure:
                    failures.append(str(failure))
            if failures:
                raise OSError(f"cutoff unconfirmed: {failures}") from error
            raise
