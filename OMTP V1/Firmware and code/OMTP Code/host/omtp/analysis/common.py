"""Small numerical helpers shared by the analysis modules."""

from __future__ import annotations

import numpy as np
from scipy.signal import find_peaks, savgol_filter


def as_arrays(*arrays) -> list[np.ndarray]:
    out = [np.asarray(a, dtype=float) for a in arrays]
    n = len(out[0])
    for a in out[1:]:
        if len(a) != n:
            raise ValueError("arrays must have equal length")
    return out


def sample_period(t: np.ndarray) -> float:
    """Median sample period (robust against occasional gaps)."""
    if len(t) < 2:
        raise ValueError("need at least two samples")
    return float(np.median(np.diff(t)))


def uniform_resample(t: np.ndarray, *ys: np.ndarray) -> tuple[np.ndarray, list[np.ndarray]]:
    """Return a uniform time grid (median period) and the signals interpolated onto it.

    Telemetry is nominally uniform at 1 kHz, but a dropped sample would bias
    filters that assume a fixed step, so filters run on this grid.
    """
    dt = sample_period(t)
    n = int(round((t[-1] - t[0]) / dt)) + 1
    tu = t[0] + dt * np.arange(n)
    return tu, [np.interp(tu, t, y) for y in ys]


def odd_window(window: int, n: int, polyorder: int) -> int:
    """Clamp a Savitzky-Golay window to an odd length that fits the data."""
    window = int(window)
    if window % 2 == 0:
        window += 1
    window = max(window, polyorder + 2 + (polyorder % 2 == 0))
    if window % 2 == 0:
        window += 1
    max_w = n if n % 2 == 1 else n - 1
    return min(window, max_w)


def smooth(y: np.ndarray, window: int = 11, polyorder: int = 3) -> np.ndarray:
    """Light Savitzky-Golay smoothing (zero-phase) used only to locate features."""
    if len(y) < polyorder + 3:
        return y.copy()
    w = odd_window(window, len(y), polyorder)
    if w <= polyorder:
        return y.copy()
    return savgol_filter(y, w, polyorder)


def estimate_period(t: np.ndarray, y: np.ndarray) -> float | None:
    """Oscillation period from upward zero crossings of y (y has ~zero mean)."""
    s = np.signbit(y)
    idx = np.nonzero(s[:-1] & ~s[1:])[0]  # negative -> positive
    if len(idx) < 2:
        return None
    # linear interpolation of the crossing instants
    tc = t[idx] - y[idx] * (t[idx + 1] - t[idx]) / (y[idx + 1] - y[idx])
    d = np.diff(tc)
    if len(d) == 0:
        return None
    return float(np.median(d))


def refine_peak(t: np.ndarray, y: np.ndarray, i: int, half_width: int) -> tuple[float, float]:
    """Sub-sample peak time/value by a quadratic least-squares fit around index i.

    The AS5600 resolution (~11 um) makes raw maxima flat-topped; a local
    quadratic fit gives a much better peak time and height.
    """
    lo = max(0, i - half_width)
    hi = min(len(y), i + half_width + 1)
    if hi - lo < 3:
        return float(t[i]), float(y[i])
    tt = t[lo:hi] - t[i]
    p = np.polyfit(tt, y[lo:hi], 2)
    a, b, c = p
    if a >= 0:  # not a maximum: keep the sample
        return float(t[i]), float(y[i])
    tv = -b / (2 * a)
    if abs(tv) > (tt[-1] - tt[0]) / 2:
        return float(t[i]), float(y[i])
    return float(t[i] + tv), float(c - b * b / (4 * a))


def successive_peaks(
    t: np.ndarray,
    y: np.ndarray,
    period_hint: float | None,
    threshold: float,
    t_from: float | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Successive positive peaks of y above `threshold`, one per period.

    Returns refined (times, values). Peaks stop at the first one below the
    threshold or when the spacing breaks (missing cycle).
    """
    dt = sample_period(t)
    ys = smooth(y, window=max(5, int(0.02 / dt) | 1))
    distance = None
    if period_hint:
        distance = max(1, int(0.6 * period_hint / dt))
    idx, _ = find_peaks(ys, height=threshold, distance=distance)
    if t_from is not None:
        idx = idx[t[idx] >= t_from]
    if len(idx) == 0:
        return np.array([]), np.array([])
    hw = 3
    if period_hint:
        hw = max(3, int(period_hint / dt / 25))
    times, vals = [], []
    for i in idx:
        tp, vp = refine_peak(t, y, int(i), hw)
        times.append(tp)
        vals.append(vp)
    times = np.array(times)
    vals = np.array(vals)
    # keep the run of successive peaks (no missing cycles)
    if len(times) >= 3:
        d = np.diff(times)
        ref = np.median(d)
        keep = 1
        for k, dk in enumerate(d):
            if 0.7 * ref <= dk <= 1.3 * ref:
                keep = k + 2
            else:
                break
        times, vals = times[:keep], vals[:keep]
    return times, vals
