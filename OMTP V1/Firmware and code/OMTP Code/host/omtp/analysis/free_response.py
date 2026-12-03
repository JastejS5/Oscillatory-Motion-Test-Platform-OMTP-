"""Section 6.2: free response, logarithmic decrement.

Procedure (Requirements Rev 1.1, 6.2):
  * x_eq = mean of x over the last second of the record; peaks are measured
    relative to it (removes the offset left when friction stops the cart short).
  * successive positive peaks X0..Xn above a noise threshold
  * delta = (1/n) ln(X0/Xn), zeta = delta / sqrt(4 pi^2 + delta^2)
  * Td = mean interval between successive peaks, wd = 2 pi / Td
  * wn = wd / sqrt(1 - zeta^2), k_eff = m wn^2, c = 2 zeta m wn
k_eff is k1 + k2; one free response cannot separate the springs.

Extra (Concept Overview Sec. 4, friction-only test): a linear fit of the peak
envelope gives the Coulomb friction estimate Fc = k_eff * (drop per cycle) / 4.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .common import as_arrays, estimate_period, sample_period, smooth, successive_peaks


@dataclass
class FreeResponseResult:
    t_release: float  # [s]
    x_eq: float  # [mm]
    peak_times: np.ndarray  # [s]
    peak_values: np.ndarray  # [mm] relative to x_eq
    n: int  # number of intervals used (peaks - 1)
    delta: float
    zeta: float
    Td: float  # [s]
    wd: float  # [rad/s]
    wn: float  # [rad/s]
    fn: float  # [Hz]
    mass_kg: float | None = None
    k_eff: float | None = None  # [N/m]
    c: float | None = None  # [N s/m]
    # envelope diagnostics
    delta_fit: float | None = None  # least-squares slope of ln(X_i), all peaks
    drop_per_cycle_mm: float | None = None  # linear-envelope slope (Coulomb)
    fc_N: float | None = None  # Coulomb friction estimate (needs mass)
    r2_exponential: float | None = None
    r2_linear: float | None = None
    warnings: list[str] = field(default_factory=list)

    def summary(self) -> dict[str, float | str | None]:
        return {
            "Td [s]": self.Td,
            "wd [rad/s]": self.wd,
            "delta": self.delta,
            "zeta": self.zeta,
            "wn [rad/s]": self.wn,
            "fn [Hz]": self.fn,
            "k_eff [N/m]": self.k_eff,
            "c [N s/m]": self.c,
            "peaks used": self.n + 1,
            "x_eq [mm]": self.x_eq,
            "Fc (linear envelope) [N]": self.fc_N,
            "R2 exp / linear": (
                f"{self.r2_exponential:.4f} / {self.r2_linear:.4f}"
                if self.r2_exponential is not None and self.r2_linear is not None
                else None
            ),
        }


def detect_release(t, x, min_displacement_mm: float = 0.5, eq_window_s: float = 1.0) -> float | None:
    """Time at which the operator released the cart.

    The cart is pulled away from equilibrium, held, and let go. The release is
    the end of the hold: the last sample near the largest displacement before
    the cart first crosses equilibrium.
    """
    t, x = as_arrays(t, x)
    if len(t) < 10:
        return None
    dt = sample_period(t)
    tail = t >= t[-1] - eq_window_s
    x_eq = float(np.mean(x[tail]))
    y = smooth(x - x_eq, window=max(5, int(0.02 / dt) | 1))
    i_max = int(np.argmax(np.abs(y)))
    peak = y[i_max]
    if abs(peak) < min_displacement_mm:
        return None
    sign = np.sign(peak)
    # first crossing of equilibrium after the maximum
    after = np.nonzero(sign * y[i_max:] <= 0)[0]
    i_zc = i_max + int(after[0]) if len(after) else len(y) - 1
    seg = sign * y[i_max:i_zc]
    near = np.nonzero(seg >= 0.98 * abs(peak))[0]
    i_rel = i_max + int(near[-1]) if len(near) else i_max
    return float(t[i_rel])


def _r2(y: np.ndarray, yhat: np.ndarray) -> float:
    ss_res = float(np.sum((y - yhat) ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    return 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0


def analyze_free_response(
    t,
    x,
    mass_kg: float | None = None,
    threshold_mm: float = 0.2,
    t_release: float | None = None,
    eq_window_s: float = 1.0,
    max_peaks: int | None = None,
) -> FreeResponseResult:
    """Logarithmic-decrement analysis of a recorded free response.

    t [s], x [mm]: the recorded run (release + decay, ending at rest ideally).
    mass_kg: the cart's moving mass, required for k_eff and c (UI-7).
    threshold_mm: peaks below this (relative to x_eq) are ignored (noise).
    """
    t, x = as_arrays(t, x)
    if len(t) < 50:
        raise ValueError("record too short for a free-response analysis")
    warnings: list[str] = []

    if t_release is None:
        t_release = detect_release(t, x, eq_window_s=eq_window_s)
        if t_release is None:
            t_release = float(t[0])
            warnings.append("No clear release found; analysing the whole record.")

    tail = t >= t[-1] - eq_window_s
    x_eq = float(np.mean(x[tail]))
    y = x - x_eq
    if t[-1] - t_release < 2 * eq_window_s:
        warnings.append("Record is short after the release; x_eq may still contain motion.")
    if np.ptp(y[tail]) > 4 * threshold_mm:
        warnings.append("Cart was still moving in the last second: x_eq is approximate. Record longer.")

    sel = t >= t_release
    ts, ys = t[sel], y[sel]
    period = estimate_period(ts, smooth(ys))
    t_from = t_release + (0.25 * period if period else 0.0)
    pt, pv = successive_peaks(ts, ys, period, threshold_mm, t_from=t_from)
    if max_peaks is not None and len(pt) > max_peaks:
        pt, pv = pt[:max_peaks], pv[:max_peaks]
    if len(pt) < 2:
        raise ValueError(
            "fewer than two positive peaks above the threshold; displace the cart further "
            "or lower the noise threshold"
        )

    n = len(pt) - 1
    delta = math.log(pv[0] / pv[-1]) / n
    zeta = delta / math.sqrt(4 * math.pi**2 + delta**2)
    Td = float(np.mean(np.diff(pt)))
    wd = 2 * math.pi / Td
    wn = wd / math.sqrt(1 - zeta**2) if zeta < 1 else float("nan")

    res = FreeResponseResult(
        t_release=float(t_release),
        x_eq=x_eq,
        peak_times=pt,
        peak_values=pv,
        n=n,
        delta=delta,
        zeta=zeta,
        Td=Td,
        wd=wd,
        wn=wn,
        fn=wn / (2 * math.pi),
        warnings=warnings,
    )
    if mass_kg is not None and mass_kg > 0:
        res.mass_kg = mass_kg
        res.k_eff = mass_kg * wn**2
        res.c = 2 * zeta * mass_kg * wn

    # Envelope diagnostics: exponential (viscous) vs linear (Coulomb) decay.
    i = np.arange(len(pv), dtype=float)
    if len(pv) >= 3:
        p_exp = np.polyfit(i, np.log(pv), 1)
        res.delta_fit = float(-p_exp[0])
        res.r2_exponential = _r2(pv, np.exp(np.polyval(p_exp, i)))
        p_lin = np.polyfit(i, pv, 1)
        res.r2_linear = _r2(pv, np.polyval(p_lin, i))
        res.drop_per_cycle_mm = float(-p_lin[0])
        if res.k_eff is not None and res.drop_per_cycle_mm > 0:
            # Coulomb friction alone shrinks each cycle by 4 Fc / k.
            res.fc_N = res.k_eff * res.drop_per_cycle_mm * 1e-3 / 4.0
    if n < 3:
        warnings.append("Only a few peaks were found; the decrement is less certain.")
    return res
