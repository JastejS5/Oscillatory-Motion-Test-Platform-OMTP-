"""Section 6.4: sinusoidal response and phase.

Over an integer number of steady-state cycles, x_cmd(t) and x(t) are each
least-squares fitted to a*sin(wt) + b*cos(wt) + offset + slope*t at the known w.
The slope term takes up any slow sensor drift (e.g. what is left of a mouse
direction bias, see mousecorr.py) so it cannot leak into amplitude and phase.
The amplitude ratio gives X/Xin; the difference of the fitted phases gives the
raw phase of the cart relative to the commanded wall motion. The UI corrects
the dominant, predictable sensor delay:

    phi = phi_raw + 360 deg * f * PHASE_DELAY_S

and compares with the model  phi_model = -atan2(c w, (k1 + k2) - m w^2).
Calibration: at w = wn the model phase is exactly -90 deg, so
PHASE_DELAY_S = (-90 - phi_raw) / (360 * fn).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .common import as_arrays
from .model import OscillatorModel


def max_sine_amplitude(
    f: float, travel_limit_mm: float, max_speed_mm_s: float, max_accel_mm_s2: float, margin: float
) -> tuple[float, str]:
    """Largest permitted sine amplitude at f (FW-8, same formula as the firmware)."""
    if f <= 0:
        return travel_limit_mm, "TRAVEL_LIMIT"
    w = 2 * math.pi * f
    candidates = [
        (travel_limit_mm, "TRAVEL_LIMIT"),
        (margin * max_speed_mm_s / w, "MAX_SPEED"),
        (margin * max_accel_mm_s2 / w**2, "MAX_ACCEL"),
    ]
    best = candidates[0]
    for c in candidates[1:]:
        if c[0] < best[0]:
            best = c
    return best


def wrap_phase(deg: float, lower: float = -270.0) -> float:
    """Wrap a phase into (lower, lower + 360]. Default keeps lags up to -270 deg continuous."""
    return float(lower + ((deg - lower) % 360.0 or 360.0))


@dataclass
class SineFit:
    amplitude: float
    phase_deg: float  # y = A sin(w t + phase)
    offset: float  # value at the middle of the fitted span
    a: float
    b: float
    rms_residual: float
    slope: float = 0.0  # drift per unit time
    t_mid: float = 0.0


def fit_sinusoid(t, y, f: float) -> SineFit:
    """Least-squares fit of y(t) = a sin(wt) + b cos(wt) + c + d (t - t_mid) at the known frequency."""
    t, y = as_arrays(t, y)
    w = 2 * math.pi * f
    t_mid = 0.5 * (float(t[0]) + float(t[-1]))
    M = np.column_stack([np.sin(w * t), np.cos(w * t), np.ones_like(t), t - t_mid])
    coef, *_ = np.linalg.lstsq(M, y, rcond=None)
    a, b, c, d = (float(v) for v in coef)
    resid = y - M @ coef
    return SineFit(
        amplitude=math.hypot(a, b),
        phase_deg=math.degrees(math.atan2(b, a)),
        offset=c,
        a=a,
        b=b,
        rms_residual=float(np.sqrt(np.mean(resid**2))),
        slope=d,
        t_mid=t_mid,
    )


def last_integer_cycles(t, f: float, n_cycles: int | None = None) -> tuple[np.ndarray, int]:
    """Boolean mask selecting the last whole number of cycles in t (and that number)."""
    t = np.asarray(t, dtype=float)
    period = 1.0 / f
    available = int(math.floor((t[-1] - t[0]) / period + 1e-9))
    if available < 1:
        raise ValueError("less than one full cycle of data")
    n = available if n_cycles is None else max(1, min(int(n_cycles), available))
    t0 = t[-1] - n * period
    return t >= t0 - 1e-9, n


@dataclass
class SineResult:
    f: float
    n_cycles: int
    t0: float
    t1: float
    xin_amp: float  # fitted x_cmd amplitude [mm]
    x_amp: float  # fitted x amplitude [mm]
    ratio: float  # X / Xin
    ratio_db: float
    phase_raw_deg: float
    phase_deg: float  # corrected for PHASE_DELAY_S
    phase_delay_s: float
    ratio_model: float | None = None
    phase_model_deg: float | None = None
    x_offset: float = 0.0
    xcmd_offset: float = 0.0
    x_rms_residual: float = 0.0
    xcmd_rms_residual: float = 0.0
    x_phase_deg: float = 0.0  # fitted phases, relative to t0 (x = X sin(w (t - t0) + phase) + offset + drift (t - t_mid))
    xcmd_phase_deg: float = 0.0
    x_drift_mm_s: float = 0.0  # slow drift of x over the fit (sensor creep)

    @property
    def distortion(self) -> float:
        """RMS residual of the cart fit relative to its amplitude (non-sinusoidal content)."""
        return self.x_rms_residual / self.x_amp if self.x_amp > 0 else float("nan")

    def summary(self) -> dict[str, float | str | None]:
        return {
            "f [Hz]": self.f,
            "cycles fitted": self.n_cycles,
            "Xin [mm]": self.xin_amp,
            "X [mm]": self.x_amp,
            "X/Xin": self.ratio,
            "X/Xin [dB]": self.ratio_db,
            "phase raw [deg]": self.phase_raw_deg,
            "phase corrected [deg]": self.phase_deg,
            "phase model [deg]": self.phase_model_deg,
            "X/Xin model": self.ratio_model,
            "fit residual / X": self.distortion,
            "x drift [mm/s]": self.x_drift_mm_s,
        }


def analyze_sine(
    t,
    xcmd,
    x,
    f: float,
    phase_delay_s: float = 0.0,
    n_cycles: int | None = None,
    model: OscillatorModel | None = None,
) -> SineResult:
    """Amplitude ratio and phase of x relative to x_cmd over whole cycles (Req. 6.4)."""
    t, xcmd, x = as_arrays(t, xcmd, x)
    mask, n = last_integer_cycles(t, f, n_cycles)
    ts = t[mask]
    # Use a local time origin for numerical conditioning; phases are relative.
    tl = ts - ts[0]
    fc = fit_sinusoid(tl, xcmd[mask], f)
    fx = fit_sinusoid(tl, x[mask], f)
    if fc.amplitude <= 0:
        raise ValueError("commanded amplitude is zero")
    ratio = fx.amplitude / fc.amplitude
    raw = wrap_phase(fx.phase_deg - fc.phase_deg)
    corrected = wrap_phase(raw + 360.0 * f * phase_delay_s)
    res = SineResult(
        f=f,
        n_cycles=n,
        t0=float(ts[0]),
        t1=float(ts[-1]),
        xin_amp=fc.amplitude,
        x_amp=fx.amplitude,
        ratio=ratio,
        ratio_db=20 * math.log10(ratio) if ratio > 0 else float("-inf"),
        phase_raw_deg=raw,
        phase_deg=corrected,
        phase_delay_s=phase_delay_s,
        x_offset=fx.offset,
        xcmd_offset=fc.offset,
        x_rms_residual=fx.rms_residual,
        xcmd_rms_residual=fc.rms_residual,
        x_phase_deg=fx.phase_deg,
        xcmd_phase_deg=fc.phase_deg,
        x_drift_mm_s=fx.slope,
    )
    if model is not None:
        mag, ph = model.frequency_response(f)
        res.ratio_model = float(mag)
        res.phase_model_deg = float(ph)
    return res


def phase_delay_from_resonance(phase_raw_deg: float, fn_hz: float) -> float:
    """PHASE_DELAY_S from a sine run at the natural frequency (Req. 6.4 / 7)."""
    return (-90.0 - phase_raw_deg) / (360.0 * fn_hz)


class SteadyStateDetector:
    """Decides when a forced response has reached steady state (UI-13).

    Fit the last `window_cycles` cycles every time `update()` is called (the
    caller throttles it, e.g. every 0.5 s). Steady once the amplitude ratio
    and phase change by less than the tolerances for `needed` consecutive
    updates.
    """

    def __init__(
        self,
        f: float,
        window_cycles: int | None = None,
        tol_ratio: float = 0.03,
        tol_phase_deg: float = 3.0,
        needed: int = 3,
        tol_amp_mm: float = 0.05,
    ):
        self.f = f
        # at least 2 cycles and about 1 s of data per window
        self.window_cycles = window_cycles or max(2, int(math.ceil(1.0 * f)))
        self.tol_ratio = tol_ratio
        self.tol_amp = tol_amp_mm  # absolute amplitude tolerance (noisy / tiny responses)
        self.tol_phase = tol_phase_deg
        self.needed = needed
        self._last: SineResult | None = None
        self._stable = 0
        self.latest: SineResult | None = None

    @property
    def window_s(self) -> float:
        return self.window_cycles / self.f

    def reset(self) -> None:
        self._last = None
        self._stable = 0
        self.latest = None

    def update(self, t, xcmd, x, phase_delay_s: float = 0.0) -> bool:
        t = np.asarray(t, dtype=float)
        if len(t) < 10 or (t[-1] - t[0]) < self.window_s * 0.999:
            return False
        try:
            r = analyze_sine(t, xcmd, x, self.f, phase_delay_s, n_cycles=self.window_cycles)
        except ValueError:
            return False
        self.latest = r
        if self._last is not None:
            d_ratio = abs(r.ratio - self._last.ratio) / max(r.ratio, 1e-9)
            d_amp = abs(r.x_amp - self._last.x_amp)
            d_phase = abs(wrap_phase(r.phase_raw_deg - self._last.phase_raw_deg, -180.0))
            amp_ok = d_ratio < self.tol_ratio or d_amp < self.tol_amp
            # the phase of a response smaller than the noise is meaningless: do not wait for it
            phase_ok = d_phase < self.tol_phase or r.x_amp < 5 * self.tol_amp
            if amp_ok and phase_ok:
                self._stable += 1
            else:
                self._stable = 0
        self._last = r
        return self._stable >= self.needed

    @property
    def is_steady(self) -> bool:
        return self._stable >= self.needed
