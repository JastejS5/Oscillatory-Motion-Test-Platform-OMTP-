"""Shared filters and differentiators (OMTP-TWIN-REQ TW-M21 to TW-M24).

Used by the UI's host-side filters (moving average, Savitzky-Golay derivatives
via analysis/) and by the digital twin (omtp/twin/). numpy + scipy only.

Filters
  lowpass1 / highpass1   first-order RC form, alpha = Ts / (RC + Ts), given by fc
                         (RC = 1 / (2 pi fc)) or by R and C. discretization="tustin"
                         gives the bilinear (pre-warped) version, exact at fc.
  bandpass1              high-pass then low-pass
  butter2                second-order Butterworth (low / high / band)
Every filter runs causal (real time: adds phase lag, as an RC circuit would) or
zero_phase (forward-backward: no phase shift, magnitude applied twice, for phase
measurement in analysis). `apply` returns the output and `filter.*` metadata
(TW-M23): raw data are never overwritten.

Differentiators
  central_difference, savgol_derivative, moving_average
"""

from __future__ import annotations

import math

import numpy as np
from scipy.signal import butter, lfilter, savgol_filter, sosfilt, sosfiltfilt

MODES = ("causal", "zero_phase")


def _rc(fc_hz: float | None, R: float | None, C: float | None) -> float:
    if R is not None and C is not None:
        return float(R) * float(C)
    if fc_hz is None or fc_hz <= 0:
        raise ValueError("give fc_hz > 0, or R and C")
    return 1.0 / (2.0 * math.pi * float(fc_hz))


def _first_order_ba(kind: str, Ts: float, RC: float, discretization: str):
    if discretization == "rc":
        if kind == "low":  # y[n] = y[n-1] + a (x[n] - y[n-1]),  a = Ts / (RC + Ts)
            a = Ts / (RC + Ts)
            return np.array([a]), np.array([1.0, -(1.0 - a)])
        a = RC / (RC + Ts)  # y[n] = a (y[n-1] + x[n] - x[n-1])
        return np.array([a, -a]), np.array([1.0, -a])
    if discretization == "tustin":  # pre-warped bilinear transform: exact -3.01 dB / -45 deg at fc
        wc = 1.0 / RC
        K = wc / math.tan(wc * Ts / 2.0) if wc * Ts < math.pi else 2.0 / Ts
        if kind == "low":
            b = np.array([wc, wc]) / (K + wc)
        else:
            b = np.array([K, -K]) / (K + wc)
        return b, np.array([1.0, (wc - K) / (K + wc)])
    raise ValueError("discretization must be 'rc' or 'tustin'")


def _run(b, a, x, mode: str) -> np.ndarray:
    x = np.asarray(x, dtype=float)
    if mode == "causal":
        # start from rest at the first sample's value (no switch-on transient for a low-pass)
        zi = _steady_zi(b, a) * x[0] if len(x) else None
        return lfilter(b, a, x, zi=zi)[0] if zi is not None else x.copy()
    if mode == "zero_phase":
        y = _run(b, a, x, "causal")
        return _run(b, a, y[::-1], "causal")[::-1]
    raise ValueError(f"mode must be one of {MODES}")


def _steady_zi(b, a) -> np.ndarray:
    from scipy.signal import lfilter_zi

    return lfilter_zi(b, a)


def lowpass1(x, fs_hz: float, fc_hz: float | None = None, R: float | None = None, C: float | None = None,
             mode: str = "causal", discretization: str = "rc") -> np.ndarray:
    b, a = _first_order_ba("low", 1.0 / fs_hz, _rc(fc_hz, R, C), discretization)
    return _run(b, a, x, mode)


def highpass1(x, fs_hz: float, fc_hz: float | None = None, R: float | None = None, C: float | None = None,
              mode: str = "causal", discretization: str = "rc") -> np.ndarray:
    b, a = _first_order_ba("high", 1.0 / fs_hz, _rc(fc_hz, R, C), discretization)
    x = np.asarray(x, dtype=float)
    if mode == "causal":  # a high-pass starts from zero output
        return lfilter(b, a, x - x[0]) if len(x) else x.copy()
    y = lfilter(b, a, x - x[0])
    return lfilter(b, a, (y - y[-1])[::-1])[::-1]


def bandpass1(x, fs_hz: float, f_low_hz: float, f_high_hz: float, mode: str = "causal",
              discretization: str = "rc") -> np.ndarray:
    """First-order band-pass: high-pass at f_low, then low-pass at f_high."""
    return lowpass1(highpass1(x, fs_hz, f_low_hz, mode=mode, discretization=discretization),
                    fs_hz, f_high_hz, mode=mode, discretization=discretization)


def butter2(x, fs_hz: float, fc_hz, btype: str = "low", mode: str = "causal") -> np.ndarray:
    """Second-order Butterworth ('low', 'high': fc_hz; 'band': (f_low, f_high))."""
    sos = butter(2, fc_hz, btype=btype if btype != "band" else "bandpass", fs=fs_hz, output="sos")
    x = np.asarray(x, dtype=float)
    if mode == "causal":
        return sosfilt(sos, x)
    if mode == "zero_phase":
        return sosfiltfilt(sos, x)
    raise ValueError(f"mode must be one of {MODES}")


def frequency_response(kind: str, fs_hz: float, f_hz, fc_hz=None, mode: str = "causal",
                       discretization: str = "rc"):
    """Complex response of a filter at f_hz (for tests and the UI)."""
    from scipy.signal import freqz, sosfreqz

    f = np.atleast_1d(np.asarray(f_hz, dtype=float))
    if kind in ("lowpass1", "highpass1"):
        b, a = _first_order_ba("low" if kind == "lowpass1" else "high", 1.0 / fs_hz, _rc(fc_hz, None, None),
                               discretization)
        _, h = freqz(b, a, worN=f, fs=fs_hz)
    elif kind == "butter2":
        sos = butter(2, fc_hz, fs=fs_hz, output="sos")
        _, h = sosfreqz(sos, worN=f, fs=fs_hz)
    else:
        raise ValueError(kind)
    return np.abs(h) ** 2 if mode == "zero_phase" else h


def apply(x, fs_hz: float, spec: dict | None) -> tuple[np.ndarray, dict]:
    """Apply a filter given as a dict, e.g. {"type": "lowpass1", "fc_hz": 20, "mode": "causal"}.
    Types: none, lowpass1, highpass1, bandpass1 (f_low_hz, f_high_hz), butter2 (fc_hz,
    btype), moving_average (n). Returns (y, metadata with filter.* keys)."""
    x = np.asarray(x, dtype=float)
    if not spec or spec.get("type", "none") == "none":
        return x.copy(), {"filter.type": "none"}
    t = spec["type"]
    mode = spec.get("mode", "causal")
    disc = spec.get("discretization", "rc")
    meta = {"filter.type": t, "filter.mode": mode}
    if t == "lowpass1":
        y = lowpass1(x, fs_hz, spec.get("fc_hz"), spec.get("R_ohm"), spec.get("C_F"), mode, disc)
        meta.update({"filter.order": 1, "filter.fc_hz": spec.get("fc_hz"), "filter.discretization": disc})
    elif t == "highpass1":
        y = highpass1(x, fs_hz, spec.get("fc_hz"), spec.get("R_ohm"), spec.get("C_F"), mode, disc)
        meta.update({"filter.order": 1, "filter.fc_hz": spec.get("fc_hz"), "filter.discretization": disc})
    elif t == "bandpass1":
        y = bandpass1(x, fs_hz, spec["f_low_hz"], spec["f_high_hz"], mode, disc)
        meta.update({"filter.order": 1, "filter.f_low_hz": spec["f_low_hz"], "filter.f_high_hz": spec["f_high_hz"]})
    elif t == "butter2":
        btype = spec.get("btype", "low")
        fc = (spec["f_low_hz"], spec["f_high_hz"]) if btype == "band" else spec["fc_hz"]
        y = butter2(x, fs_hz, fc, btype, mode)
        meta.update({"filter.order": 2, "filter.btype": btype, "filter.fc_hz": fc})
    elif t == "moving_average":
        y = moving_average(x, int(spec.get("n", 1)))
        meta.update({"filter.n": int(spec.get("n", 1)), "filter.mode": "zero_phase"})
    else:
        raise ValueError(f"unknown filter type {t!r}")
    return y, meta


# ----------------------------------------------------------------------
#  Smoothing and differentiation
# ----------------------------------------------------------------------
def moving_average(x, n: int) -> np.ndarray:
    """Centred moving average (no phase shift); even n is re-centred."""
    x = np.asarray(x, dtype=float)
    n = int(n)
    if n <= 1 or len(x) < 2:
        return x.copy()
    n = min(n, len(x))
    k = np.ones(n)
    y = np.convolve(x, k, mode="same") / np.convolve(np.ones_like(x), k, mode="same")
    if n % 2 == 0:  # 'same' centres an even window half a sample early: re-centre
        y = np.concatenate([0.5 * (y[:-1] + y[1:]), y[-1:]])
    return y


def central_difference(x, dt: float, deriv: int = 1) -> np.ndarray:
    """Central difference (second order accurate); one-sided at the ends."""
    x = np.asarray(x, dtype=float)
    if len(x) < 3:
        return np.zeros_like(x)
    if deriv == 1:
        return np.gradient(x, dt)
    if deriv == 2:
        a = np.empty_like(x)
        a[1:-1] = (x[2:] - 2 * x[1:-1] + x[:-2]) / dt**2
        a[0], a[-1] = a[1], a[-2]
        return a
    raise ValueError("deriv must be 1 or 2")


def odd_window(window: int, n: int, polyorder: int) -> int:
    window = int(window) | 1
    window = max(window, polyorder + 2 + (polyorder % 2 == 0))
    window |= 1
    return min(window, n if n % 2 == 1 else n - 1)


def savgol_derivative(x, dt: float, window: int = 21, polyorder: int = 3, deriv: int = 1) -> np.ndarray:
    """Savitzky-Golay derivative (moving polynomial fit), zero phase."""
    x = np.asarray(x, dtype=float)
    w = odd_window(window, len(x), polyorder)
    po = min(polyorder, w - 1)
    if po < deriv or w <= po:
        return central_difference(x, dt, deriv)
    return savgol_filter(x, w, po, deriv=deriv, delta=dt)


def differentiate(x, dt: float, method: str = "savgol", deriv: int = 1, window: int = 21,
                  polyorder: int = 3) -> np.ndarray:
    if method == "central":
        return central_difference(x, dt, deriv)
    if method == "savgol":
        return savgol_derivative(x, dt, window, polyorder, deriv)
    raise ValueError("method must be 'central' or 'savgol'")


def accel_noise_floor(q_mm: float, Ts: float) -> float:
    """sigma_a = sqrt(6) * (q / sqrt(12)) / Ts^2 [mm/s^2] for double central
    differencing of a signal quantised to q (TW-M18)."""
    return math.sqrt(6.0) * (q_mm / math.sqrt(12.0)) / Ts**2
