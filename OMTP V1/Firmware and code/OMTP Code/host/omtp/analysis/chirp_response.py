"""Continuous frequency ramp (chirp): frequency response along the sweep.

The wall position x_cmd and the cart position x are turned into analytic
signals (Hilbert transform). Their complex ratio H(t) = X(t) / Xin(t) carries
the amplitude ratio |H| and the phase arg H of the cart relative to the wall at
the instantaneous frequency f(t), which comes from the phase of x_cmd itself
(no clock assumptions). H and f are averaged over `smooth_cycles` cycles of the
local frequency (this also averages out the mouse's count steps), and the
result is sampled at `n_points` frequencies.

Only the full-amplitude part of the record is used (motion state SINE_STEADY).
The curves approach the steady-state frequency response when the ramp is slow
compared with the system: near resonance roughly rate << 2*pi*zeta^2*fn^2.
Phase is corrected for the sensor delay like the single-frequency test (6.4).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy.signal import detrend, hilbert

from .common import as_arrays, uniform_resample
from .model import OscillatorModel

STATE_SINE_STEADY = 7


@dataclass
class ChirpResult:
    f: np.ndarray  # [Hz], ascending
    ratio: np.ndarray  # X / Xin
    ratio_db: np.ndarray
    phase_raw_deg: np.ndarray
    phase_deg: np.ndarray  # corrected for the delay
    phase_delay_s: float
    f_peak: float  # frequency of the largest ratio
    ratio_peak: float
    f_minus90: float | None  # where the corrected phase crosses -90 deg
    model_ratio: np.ndarray | None = None
    model_phase_deg: np.ndarray | None = None
    notes: list[str] = field(default_factory=list)
    t: np.ndarray | None = None  # time of each point on the ESP32 clock [s] (TW-D5)

    HEADER = ["f_hz", "ratio", "ratio_db", "phase_raw_deg", "phase_corrected_deg", "model_ratio",
              "model_phase_deg", "t_s"]

    def summary(self) -> dict:
        return {
            "frequency range [Hz]": f"{self.f[0]:.3f} - {self.f[-1]:.3f}",
            "points": len(self.f),
            "peak X/Xin": self.ratio_peak,
            "peak X/Xin [dB]": 20 * math.log10(self.ratio_peak) if self.ratio_peak > 0 else float("nan"),
            "f at peak [Hz]": self.f_peak,
            "f at -90 deg phase [Hz]": self.f_minus90,
            "phase delay corrected [s]": self.phase_delay_s,
        }

    def rows(self) -> list[list[float]]:
        out = []
        for i in range(len(self.f)):
            out.append(
                [
                    float(self.f[i]),
                    float(self.ratio[i]),
                    float(self.ratio_db[i]),
                    float(self.phase_raw_deg[i]),
                    float(self.phase_deg[i]),
                    None if self.model_ratio is None else float(self.model_ratio[i]),
                    None if self.model_phase_deg is None else float(self.model_phase_deg[i]),
                    None if self.t is None else float(self.t[i]),
                ]
            )
        return out


def _longest_run(mask: np.ndarray) -> tuple[int, int]:
    """[start, end) of the longest run of True."""
    best = (0, 0)
    start = None
    for i, m in enumerate(np.append(mask, False)):
        if m and start is None:
            start = i
        elif not m and start is not None:
            if i - start > best[1] - best[0]:
                best = (start, i)
            start = None
    return best


def _variable_mean(z: np.ndarray, half: np.ndarray) -> np.ndarray:
    """Mean of z over [i - half_i, i + half_i] (clipped at the ends), via cumulative sums."""
    n = len(z)
    c = np.concatenate([[0], np.cumsum(z)])
    lo = np.clip(np.arange(n) - half, 0, n)
    hi = np.clip(np.arange(n) + half + 1, 0, n)
    return (c[hi] - c[lo]) / np.maximum(hi - lo, 1)


def analyze_chirp(
    t,
    xcmd,
    x,
    state=None,
    phase_delay_s: float = 0.0,
    n_points: int = 300,
    smooth_cycles: float = 2.0,
    model: OscillatorModel | None = None,
) -> ChirpResult:
    t, xcmd, x = as_arrays(t, xcmd, x)
    notes: list[str] = []
    if state is not None:
        st = np.asarray(state)
        i0, i1 = _longest_run(st == STATE_SINE_STEADY)
        if i1 - i0 < 50:
            raise ValueError("no full-amplitude part of the frequency ramp in this record")
        t, xcmd, x = t[i0:i1], xcmd[i0:i1], x[i0:i1]
    if len(t) < 200:
        raise ValueError("record too short for a frequency-ramp analysis")
    tu, (xc, xx) = uniform_resample(t, xcmd, x)
    dt = tu[1] - tu[0]
    fs = 1.0 / dt
    # linear detrend (not just the mean): slow sensor creep must not enter the Hilbert transform
    zc = hilbert(detrend(xc))
    zx = hilbert(detrend(xx))
    # instantaneous frequency of the input from its own phase
    ph = np.unwrap(np.angle(zc))
    f_inst = np.gradient(ph, dt) / (2 * math.pi)
    f_med = np.clip(np.abs(f_inst), 0.05, None)
    half = np.clip((0.5 * smooth_cycles * fs / f_med).astype(int), 1, None)
    # smooth twice: first f (for the window), then the complex ratio
    f_s = _variable_mean(f_inst, half)
    half = np.clip((0.5 * smooth_cycles * fs / np.clip(np.abs(f_s), 0.05, None)).astype(int), 1, None)
    den = np.where(np.abs(zc) > 1e-9, zc, 1e-9)
    H = _variable_mean(zx / den, half)
    f_s = _variable_mean(f_inst, half)
    # drop the Hilbert / averaging edges (a couple of cycles at each end)
    edge = int(min(len(tu) // 4, 2 * fs / max(abs(f_s[0]), abs(f_s[-1]), 0.05)))
    sl = slice(edge, len(tu) - edge)
    H, f_s = H[sl], f_s[sl]
    t_pts = tu[sl]
    if len(H) < 20:
        raise ValueError("the frequency ramp was too short to analyse")
    idx = np.unique(np.linspace(0, len(H) - 1, min(n_points, len(H))).astype(int))
    H, f_s, t_pts = H[idx], np.abs(f_s[idx]), t_pts[idx]
    order = np.argsort(f_s)
    H, f_s, t_pts = H[order], f_s[order], t_pts[order]
    ratio = np.abs(H)
    # Each point is wrapped into (-270, 90] on its own (a 2nd-order lag is 0..-180 deg).
    # No unwrapping across the record: if the ramp is too fast, free ringing at the
    # natural frequency beats against the forced motion and an unwrap would pile up
    # hundreds of degrees.
    raw = -270.0 + np.mod(np.degrees(np.angle(H)) + 270.0, 360.0)
    corrected = -270.0 + np.mod(raw + 360.0 * f_s * phase_delay_s + 270.0, 360.0)
    k_pk = int(np.argmax(ratio))
    f90 = None
    cross = np.nonzero(np.diff(np.sign(corrected + 90.0)))[0]
    if len(cross):
        j = int(cross[0])
        a, b = corrected[j] + 90.0, corrected[j + 1] + 90.0
        f90 = float(f_s[j] + (f_s[j + 1] - f_s[j]) * a / (a - b)) if a != b else float(f_s[j])
    res = ChirpResult(
        f=f_s,
        ratio=ratio,
        ratio_db=20 * np.log10(np.maximum(ratio, 1e-9)),
        phase_raw_deg=raw,
        phase_deg=corrected,
        phase_delay_s=phase_delay_s,
        f_peak=float(f_s[k_pk]),
        ratio_peak=float(ratio[k_pk]),
        f_minus90=f90,
        notes=notes,
        t=t_pts,
    )
    if model is not None:
        mag, phm = model.frequency_response(f_s)
        res.model_ratio, res.model_phase_deg = mag, phm
    return res


def recommended_max_rate(zeta: float, fn: float) -> float:
    """A ramp rate that keeps the response close to steady state near resonance:
    half of 2*pi*zeta^2*fn^2 (the half-power bandwidth swept in one decay time)."""
    return 0.5 * 2 * math.pi * zeta * zeta * fn * fn
