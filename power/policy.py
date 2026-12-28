"""TB371FC 5 V reference controller. All time is monotonic virtual time."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Gauge:
    temp_dc: int
    mv: int
    flags: int
    remaining_mah: int
    full_mah: int
    ma: int
    cycles: int
    soc: int
    design_mah: int

    def valid(self):
        return (0 < self.mv < 6000 and -500 <= self.temp_dc <= 1000 and
                0 <= self.soc <= 100 and self.full_mah > 0 and
                0 <= self.remaining_mah <= self.full_mah and self.design_mah > 0)


@dataclass(frozen=True)
class Charger:
    plugged: bool
    battery: bool
    status: int
    overvoltage: bool
    hard_temp: bool
    skin_mv: int


@dataclass(frozen=True)
class Limits:
    reason: str
    fcc_ma: int = 0
    icl_ma: int = 0
    suspend: bool = True


class Policy:
    def __init__(self):
        self.hot = self.cold = self.creep = self.terminated = False
        self.hold_until = self.next_step = self.steps = 0

    def fault(self, now, reason):
        self.hold_until = now + 60
        return Limits(reason)

    def update(self, now, gauge, charger, contract_mv, contract_ma):
        if not charger.plugged:
            # Only a cool skin reading can clear the existing derating.
            return Limits("detached")
        if not charger.battery or not gauge.valid() or not 0 < charger.skin_mv < 1875:
            return self.fault(now, "invalid sensor or absent pack")
        # PM8150L ADC5 AMUX_THM3_100K_PU. The Linux 1.875 V table gives
        # 630 mV at 40 C and 544 mV at 45 C. Interpolate 42 C (595.6 mV).
        if charger.skin_mv * 10 <= 5956:
            if not self.steps or now >= self.next_step:
                self.steps = min(5, self.steps + 1)
                self.next_step = now + 10
        elif charger.skin_mv >= 630:
            self.steps = 0

        self.hot = gauge.temp_dc > (430 if self.hot else 450)
        self.cold = gauge.temp_dc < (20 if self.cold else 0)
        if gauge.mv < 4400:
            self.creep = False
            self.terminated = False
        self.terminated |= charger.status == 5
        if gauge.mv > 4450 or (self.terminated and gauge.mv > 4410):
            self.creep = True
        if gauge.mv > 4450 or charger.overvoltage:
            return self.fault(now, "overvoltage")
        if self.cold or self.hot or charger.hard_temp:
            return self.fault(now, "temperature")
        # OTC/OTD/BATHI, charge inhibit, overcurrent, over/undertemperature.
        if gauge.flags & 0xe878 or charger.status == 6:
            return self.fault(now, "inhibited")
        if now < self.hold_until:
            return Limits("holdoff")
        if self.creep:
            return Limits("full voltage creep")
        if contract_mv != 5000 or contract_ma < 50:
            return Limits("no qualified 5 V input")
        icl_ma = min(3000, contract_ma // 50 * 50)
        if self.terminated or gauge.flags & 0x200 or gauge.soc == 100:
            return Limits("full", icl_ma=icl_ma, suspend=False)
        return Limits("charging allowed", 3000 - 500 * self.steps, icl_ma, False)
