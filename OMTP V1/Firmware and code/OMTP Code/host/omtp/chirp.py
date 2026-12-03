"""Continuous frequency ramp (CHIRP) profile - Python mirror of motion.cpp.

Used by the simulator (to impersonate the firmware) and by the UI (to show the
amplitude and duration before starting). The firmware's own computation is
authoritative (FW-18); keep both in step.

After a ramp-up of SINE_RAMP_CYCLES cycles at f0, the frequency moves linearly
from f0 to f1 at `rate` Hz/s; the rate eases in/out over `blend_s` (smoothstep)
at both ends. The amplitude at each frequency is the largest that keeps speed
and acceleration inside the limits including the sweep's own extra terms
(u = 2*pi*rate / w^2):  v <= A w (1 + 2u),  a <= A w^2 (1 + 5.5u + 6u^2),
combined with a smooth minimum (p = 6) so A(f) has no kinks.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class ChirpProfile:
    amp_req: float
    f0: float
    f1: float
    rate: float
    travel_mm: float
    max_speed: float
    max_accel: float
    margin: float
    ramp_cycles: int = 2

    def __post_init__(self):
        self.k = self.rate if self.f1 > self.f0 else -self.rate
        df = abs(self.f1 - self.f0)
        self.blend_s = min(self.ramp_cycles / min(self.f0, self.f1), df / self.rate)
        self.sweep_s = df / self.rate + self.blend_s
        self.ramp_s = self.ramp_cycles / self.f0

    @classmethod
    def from_config(cls, cfg, amp_req: float, f0: float, f1: float, rate: float) -> "ChirpProfile":
        return cls(amp_req, f0, f1, rate, cfg.travel_limit_mm, cfg.max_speed_mm_s, cfg.max_accel_mm_s2,
                   cfg.sine_limit_margin, cfg.sine_ramp_cycles)

    @property
    def duration_s(self) -> float:
        """Total time: ramp-up + sweep + ramp-down at f1."""
        return self.ramp_s + self.sweep_s + self.ramp_cycles / self.f1

    def amp(self, f: float) -> float:
        w = 2 * math.pi * f
        u = 2 * math.pi * self.rate / (w * w)
        a_v = self.margin * self.max_speed / (w * (1 + 2 * u))
        a_a = self.margin * self.max_accel / (w * w * (1 + 5.5 * u + 6 * u * u))
        s = self.amp_req**-6 + self.travel_mm**-6 + a_v**-6 + a_a**-6
        return s ** (-1 / 6)

    def freq_phase(self, t: float) -> tuple[float, float]:
        """Frequency [Hz] and phase [cycles] at time t from the start."""
        f0, f1, k, tb, Ts, Tr = self.f0, self.f1, self.k, self.blend_s, self.sweep_s, self.ramp_s
        if t < Tr:
            return f0, f0 * t
        c0 = f0 * Tr
        tau = t - Tr
        if tau >= Ts:
            return f1, c0 + 0.5 * (f0 + f1) * Ts + f1 * (tau - Ts)
        if tau < tb:
            u = tau / tb
            return f0 + k * tb * (u**3 - u**4 / 2), c0 + f0 * tau + k * tb * tb * (u**4 / 4 - u**5 / 10)
        if tau <= Ts - tb:
            return (
                f0 + k * tb / 2 + k * (tau - tb),
                c0 + f0 * tau + 0.15 * k * tb * tb + k * tb / 2 * (tau - tb) + k * (tau - tb) ** 2 / 2,
            )
        r = Ts - tau
        v = r / tb
        return f1 - k * tb * (v**3 - v**4 / 2), c0 + 0.5 * (f0 + f1) * Ts - (f1 * r - k * tb * tb * (v**4 / 4 - v**5 / 10))
