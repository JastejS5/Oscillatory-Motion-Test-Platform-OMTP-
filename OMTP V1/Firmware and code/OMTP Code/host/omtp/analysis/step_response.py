"""Section 6.3: step response, percent overshoot and logarithmic decrement.

  PO   = (x_max - x_f) / (x_f - x_0) * 100 %
  zeta = -ln(PO/100) / sqrt(pi^2 + ln^2(PO/100))          (PO method)
  delta = (1/n) ln(X_0 / X_n),  zeta = delta / sqrt(4 pi^2 + delta^2)
         X_i = ringing peaks about x_f after the wall has stopped (log decrement)
  t_p  = pi / wd   ->  wd = pi / t_p,  Td = 2 pi / wd
  wn   = wd / sqrt(1 - zeta^2), k_eff = m wn^2, c = 2 zeta m wn
  G    = (x_f - x_0) / (B - A),  k1 = G k_eff,  k2 = (1 - G) k_eff

x_0: cart position before the step; x_f: mean of x over the last second;
x_max: first peak. t_p is measured from the start of the commanded move.
The damping ratio used for wn, c, k1, k2 comes from the log decrement by
default (it needs only the free ringing once the wall stands still, so a slow
wall move does not bias it; PO does, and exceeds 100 % when the move pumps the
cart); the number of peaks it spans is selectable. With fewer than two usable
peaks, or on request, PO is used. As in the free response, a linear peak
envelope (Coulomb friction) is diagnosed and Fc estimated.

Viscous + friction fit ('friction'): Coulomb friction takes a fixed 4 Fc / k
off every cycle's peak, viscous damping a fixed fraction, so successive peaks
follow X_(i+1) = r X_i - d. A straight-line fit of X_(i+1) against X_i gives
r = exp(-delta_viscous) and d = 4 Fc / k: the viscous zeta without the friction
that inflates a plain log decrement on a rig with rolling/sliding friction.
Td is also taken from the interval between successive ringing peaks, which is
the preferred value (Req. 6.3). The result is flagged when the wall's move
time exceeds one tenth of the natural period (not an ideal step).
Extra (Sec. 9): 10-90 % rise time and 2 % settling time.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy.signal import find_peaks

from .common import as_arrays, estimate_period, refine_peak, sample_period, smooth, successive_peaks


@dataclass
class StepResponseResult:
    A: float
    B: float
    t_start: float  # start of the commanded move [s]
    x0: float
    xf: float
    x_max: float
    t_peak: float
    PO: float  # percent overshoot [%]
    zeta: float  # damping ratio used for wn, c, k1, k2 (see zeta_source)
    tp: float  # peak time from the start of the move [s]
    wd_tp: float
    Td_tp: float
    Td_peaks: float | None  # from successive ringing peaks (preferred)
    Td: float  # value used (peaks if available)
    wd: float
    wn: float
    fn: float
    G: float  # static gain (x_f - x_0) / (B - A)
    move_time: float | None  # wall move duration [s]
    ideal_step: bool | None  # move_time <= Tn / 10
    rise_time: float | None  # 10-90 % [s]
    settling_time: float | None  # 2 % [s]
    mass_kg: float | None = None
    k_eff: float | None = None
    c: float | None = None
    k1: float | None = None
    k2: float | None = None
    ringing_peak_times: np.ndarray = field(default_factory=lambda: np.array([]))
    ringing_peak_values: np.ndarray = field(default_factory=lambda: np.array([]))
    warnings: list[str] = field(default_factory=list)
    # damping: both methods, and which one was used
    zeta_po: float = float("nan")
    zeta_dec: float | None = None
    delta: float | None = None  # log decrement over the peaks used
    dec_n: int = 0  # intervals (cycles) spanned = peaks used - 1
    dec_peak_times: np.ndarray = field(default_factory=lambda: np.array([]))
    dec_peak_values: np.ndarray = field(default_factory=lambda: np.array([]))  # absolute x [mm]
    delta_fit: float | None = None  # least-squares slope of ln(X_i) over the peaks used
    r2_exponential: float | None = None
    r2_linear: float | None = None
    drop_per_cycle_mm: float | None = None
    fc_N: float | None = None
    zeta_viscous: float | None = None  # viscous + friction fit
    fc_fit_N: float | None = None  # Coulomb friction from the same fit (needs mass)
    fc_drop_mm: float | None = None  # d = 4 Fc / k per cycle from the fit
    zeta_source: str = "PO"

    def summary(self) -> dict[str, float | str | None]:
        return {
            "zeta (used)": self.zeta,
            "damping from": self.zeta_source,
            "zeta (log decrement)": self.zeta_dec,
            "delta (log decrement)": self.delta,
            "peaks used for delta": self.dec_n + 1 if self.delta is not None else None,
            "delta (fit of ln peaks)": self.delta_fit,
            "zeta (viscous, friction fitted)": self.zeta_viscous,
            "Fc (viscous + friction fit) [N]": self.fc_fit_N,
            "PO [%]": self.PO,
            "zeta (from PO)": self.zeta_po,
            "tp [s]": self.tp,
            "Td from tp [s]": self.Td_tp,
            "Td from peaks [s] (preferred)": self.Td_peaks,
            "wd [rad/s]": self.wd,
            "wn [rad/s]": self.wn,
            "fn [Hz]": self.fn,
            "k_eff [N/m]": self.k_eff,
            "c [N s/m]": self.c,
            "static gain G": self.G,
            "k1 [N/m]": self.k1,
            "k2 [N/m]": self.k2,
            "rise time 10-90% [s]": self.rise_time,
            "settling time 2% [s]": self.settling_time,
            "wall move time [s]": self.move_time,
            "ideal step (move < Tn/10)": None if self.ideal_step is None else ("yes" if self.ideal_step else "NO"),
            "R2 exp / linear envelope": (
                f"{self.r2_exponential:.4f} / {self.r2_linear:.4f}"
                if self.r2_exponential is not None and self.r2_linear is not None
                else None
            ),
            "Fc (linear envelope) [N]": self.fc_N,
        }


def detect_move_start(t, xcmd, tolerance_mm: float = 1e-3) -> float | None:
    """First instant x_cmd leaves its initial value (midpoint between samples)."""
    t, xcmd = as_arrays(t, xcmd)
    moved = np.nonzero(np.abs(xcmd - xcmd[0]) > tolerance_mm)[0]
    if len(moved) == 0:
        return None
    i = int(moved[0])
    return float(t[i]) if i == 0 else float(0.5 * (t[i - 1] + t[i]))


def analyze_step_response(
    t,
    x,
    xcmd,
    A: float,
    B: float,
    mass_kg: float | None = None,
    t_start: float | None = None,
    pre_window_s: float = 0.2,
    final_window_s: float = 1.0,
    peak_threshold_mm: float = 0.05,
    damping: str = "decrement",
    decrement_peaks: int | None = None,
) -> StepResponseResult:
    """damping: 'decrement' (log decrement, default), 'friction' (viscous + Coulomb
    fit of the peaks) or 'po'.
    decrement_peaks: how many ringing peaks the decrement spans, from the first
    one after the wall has stopped (None = all of them)."""
    t, x, xcmd = as_arrays(t, x, xcmd)
    if len(t) < 50:
        raise ValueError("record too short for a step-response analysis")
    if B == A:
        raise ValueError("A and B must differ")
    warnings: list[str] = []

    if t_start is None:
        t_start = detect_move_start(t, xcmd)
        if t_start is None:
            raise ValueError("the commanded wall position never moved")

    pre = (t >= t_start - pre_window_s) & (t < t_start)
    if not np.any(pre):
        pre = t < t_start
    if not np.any(pre):
        raise ValueError("no data before the step")
    x0 = float(np.mean(x[pre]))
    tail = t >= t[-1] - final_window_s
    xf = float(np.mean(x[tail]))
    span = xf - x0
    if abs(span) < 5 * peak_threshold_mm:
        raise ValueError("the cart barely moved; check the springs/sensor or use a larger step")
    s = math.copysign(1.0, span)
    if t[-1] - t_start < 2 * final_window_s:
        warnings.append("Record is short after the step; x_f may still contain motion.")

    after = t >= t_start
    ta, xa = t[after], x[after]
    dt = sample_period(ta)
    ya = s * (xa - xf)  # > 0 means beyond the final value in the step direction
    period = estimate_period(ta, smooth(ya))

    # First peak: first local maximum of the response in the step direction.
    yd = smooth(s * xa, window=max(5, int(0.02 / dt) | 1))
    idx, _ = find_peaks(yd, prominence=peak_threshold_mm)
    if len(idx) == 0:
        i_pk = int(np.argmax(yd))
        warnings.append("No overshoot peak found (over-damped or friction-limited response).")
    else:
        i_pk = int(idx[0])
    hw = max(3, int((period or 0.3) / dt / 25))
    t_peak, v_peak = refine_peak(ta, s * xa, i_pk, hw)
    x_max = s * v_peak

    PO = (x_max - xf) / (xf - x0) * 100.0
    if 0.05 < PO < 100.0:
        L = math.log(PO / 100.0)
        zeta_po = -L / math.sqrt(math.pi**2 + L**2)
    elif PO >= 100.0:
        zeta_po = float("nan")
        warnings.append(
            f"PO = {PO:.0f} % >= 100 %: the wall's move pumped the cart (not an ideal step), so zeta from PO is "
            "meaningless; use the log decrement."
        )
    else:
        zeta_po = float("nan")
        warnings.append("Overshoot too small to estimate zeta from PO.")
    tp = t_peak - t_start
    wd_tp = math.pi / tp if tp > 0 else float("nan")
    Td_tp = 2 * math.pi / wd_tp if tp > 0 else float("nan")

    # Ringing peaks about x_f: successive maxima of ya (preferred Td).
    pt, pv = successive_peaks(ta, ya, period, peak_threshold_mm, t_from=t_peak - 0.5 * dt)
    Td_peaks = float(np.mean(np.diff(pt))) if len(pt) >= 2 else None
    if Td_peaks is None:
        warnings.append("Fewer than two ringing peaks: Td taken from the peak time (less reliable).")
    Td = Td_peaks if Td_peaks is not None else Td_tp
    wd = 2 * math.pi / Td if Td and Td > 0 else float("nan")

    # Static gain from the wall displacement actually commanded (x_cmd is the
    # steps issued, FW-19), which includes any quantization or limit clamping.
    wall_start = float(np.mean(xcmd[pre]))
    wall_end = float(xcmd[-1])
    wall_disp = wall_end - wall_start
    if abs(wall_disp - (B - A)) > 0.05:
        warnings.append(
            f"Measured wall move {wall_disp:.3f} mm differs from B - A = {B - A:.3f} mm; using the measured value."
        )
    if abs(wall_disp) < 1e-6:
        wall_disp = B - A
    G = (xf - x0) / wall_disp

    # Wall move time from the commanded trajectory (FW-19 x_cmd).
    move_time = None
    reached = np.nonzero((t >= t_start) & (np.abs(xcmd - wall_end) < 1e-3))[0]
    if len(reached):
        move_time = float(t[reached[0]] - t_start)
    # Log decrement over the free ringing: peaks after the wall has stopped.
    t_wall_stop = t_start + (move_time or 0.0)
    keep = pt >= t_wall_stop
    dpt, dpv = pt[keep], pv[keep]
    if len(pt) and not keep.all():
        warnings.append(f"{int((~keep).sum())} ringing peak(s) before the wall stopped left out of the decrement.")
    if decrement_peaks is not None and len(dpt) > max(2, int(decrement_peaks)):
        dpt, dpv = dpt[: max(2, int(decrement_peaks))], dpv[: max(2, int(decrement_peaks))]
    delta = zeta_dec = delta_fit = r2e = r2l = drop = None
    if len(dpt) >= 2 and np.all(dpv > 0):
        dec_n = len(dpt) - 1
        delta = math.log(dpv[0] / dpv[-1]) / dec_n
        zeta_dec = delta / math.sqrt(4 * math.pi**2 + delta**2)
        if len(dpv) >= 3:
            i = np.arange(len(dpv), dtype=float)
            pe = np.polyfit(i, np.log(dpv), 1)
            delta_fit = float(-pe[0])
            r2e = _r2(dpv, np.exp(np.polyval(pe, i)))
            pl = np.polyfit(i, dpv, 1)
            r2l = _r2(dpv, np.polyval(pl, i))
            drop = float(-pl[0])
            if r2l > r2e + 0.01 and drop > 0:
                warnings.append(
                    f"The peaks fall about linearly ({drop:.2f} mm per cycle; R² linear {r2l:.3f} > exponential "
                    f"{r2e:.3f}): Coulomb friction dominates, so the log decrement depends on which peaks are used."
                )
    else:
        dec_n = 0
        warnings.append("Fewer than two ringing peaks after the wall stopped: no log decrement.")

    # Viscous + Coulomb: X_(i+1) = r X_i - d over the same peaks.
    zeta_visc = d_fric = None
    if len(dpv) >= 3:
        r_fit, c_fit = np.polyfit(dpv[:-1], dpv[1:], 1)
        if 0.0 < r_fit <= 1.0:
            dv = -math.log(r_fit)
            zeta_visc = dv / math.sqrt(4 * math.pi**2 + dv**2)
            d_fric = float(-c_fit)
            if d_fric < 0:
                warnings.append("Viscous + friction fit found no friction (negative drop): treat Fc as 0.")
        else:
            warnings.append("Viscous + friction fit failed (peaks do not shrink steadily).")

    if damping == "decrement" and zeta_dec is not None:
        zeta, source = zeta_dec, f"log decrement ({dec_n + 1} peaks)"
    elif damping == "friction" and zeta_visc is not None:
        zeta, source = zeta_visc, f"viscous + friction fit ({dec_n + 1} peaks)"
    elif damping == "friction" and zeta_dec is not None:
        zeta, source = zeta_dec, "log decrement (friction fit needs 3+ peaks)"
    else:
        zeta, source = zeta_po, "PO"
        if damping != "po":
            source = "PO (no ringing peaks to use)"
    wn = wd / math.sqrt(1 - zeta**2) if (not math.isnan(zeta) and 0 <= zeta < 1) else float("nan")

    ideal = None
    if move_time is not None and not math.isnan(wn):
        Tn = 2 * math.pi / wn
        ideal = move_time <= Tn / 10.0
        if not ideal:
            warnings.append(
                f"Wall move took {move_time * 1e3:.0f} ms > Tn/10 = {Tn * 100:.0f} ms: not an ideal step, "
                "PO and tp are approximate (Req. 6.3); the log decrement is not affected."
            )

    # Rise time 10-90 % and 2 % settling time.
    frac = s * (xa - x0) / abs(span)
    rise = None
    i10 = np.nonzero(frac >= 0.1)[0]
    i90 = np.nonzero(frac >= 0.9)[0]
    if len(i10) and len(i90):
        rise = float(ta[i90[0]] - ta[i10[0]])
    settle = None
    outside = np.nonzero(np.abs(xa - xf) > 0.02 * abs(span))[0]
    if len(outside):
        last = int(outside[-1])
        if last < len(ta) - 1:
            settle = float(ta[last + 1] - t_start)
        else:
            warnings.append("Response never settled within 2 % in this record.")
    else:
        settle = 0.0

    res = StepResponseResult(
        A=A,
        B=B,
        t_start=float(t_start),
        x0=x0,
        xf=xf,
        x_max=x_max,
        t_peak=t_peak,
        PO=PO,
        zeta=zeta,
        tp=tp,
        wd_tp=wd_tp,
        Td_tp=Td_tp,
        Td_peaks=Td_peaks,
        Td=Td,
        wd=wd,
        wn=wn,
        fn=wn / (2 * math.pi) if not math.isnan(wn) else float("nan"),
        G=G,
        move_time=move_time,
        ideal_step=ideal,
        rise_time=rise,
        settling_time=settle,
        ringing_peak_times=pt,
        ringing_peak_values=s * pv + xf if len(pv) else pv,
        warnings=warnings,
        zeta_po=zeta_po,
        zeta_dec=zeta_dec,
        delta=delta,
        dec_n=dec_n,
        dec_peak_times=dpt,
        dec_peak_values=s * dpv + xf if len(dpv) else dpv,
        delta_fit=delta_fit,
        r2_exponential=r2e,
        r2_linear=r2l,
        drop_per_cycle_mm=drop,
        zeta_viscous=zeta_visc,
        fc_drop_mm=d_fric,
        zeta_source=source,
    )
    if mass_kg is not None and mass_kg > 0 and not math.isnan(wn):
        res.mass_kg = mass_kg
        res.k_eff = mass_kg * wn**2
        res.c = 2 * zeta * mass_kg * wn
        res.k1 = G * res.k_eff
        res.k2 = (1 - G) * res.k_eff
        if drop is not None and drop > 0:
            res.fc_N = res.k_eff * drop * 1e-3 / 4.0  # Coulomb friction alone: 4 Fc / k per cycle
        if d_fric is not None:
            res.fc_fit_N = res.k_eff * max(d_fric, 0.0) * 1e-3 / 4.0
    return res


def _r2(y: np.ndarray, yhat: np.ndarray) -> float:
    ss_res = float(np.sum((y - yhat) ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    return 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0
