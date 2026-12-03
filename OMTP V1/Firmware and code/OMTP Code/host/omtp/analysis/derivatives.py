"""Section 6.1: velocity and acceleration by Savitzky-Golay differentiation."""

from __future__ import annotations

import numpy as np
from scipy.signal import savgol_filter

from .common import as_arrays, odd_window, uniform_resample

DEFAULT_WINDOW = 21  # Req. 6.1: about 15-31 samples at 1 kHz, adjustable in the UI
DEFAULT_POLYORDER = 3


def savgol_derivatives(
    t, x, window: int = DEFAULT_WINDOW, polyorder: int = DEFAULT_POLYORDER
) -> tuple[np.ndarray, np.ndarray]:
    """Return v(t) [mm/s] and a(t) [mm/s^2] of x(t) [mm].

    A Savitzky-Golay filter fits a moving polynomial and differentiates it,
    which avoids the noise amplification of raw differences. The derivative is
    computed on a uniform grid and mapped back onto the original timestamps.
    These traces are for display; the analyses use x(t) directly.
    """
    t, x = as_arrays(t, x)
    n = len(x)
    if n < polyorder + 2:
        z = np.zeros(n)
        return z, z.copy()
    tu, (xu,) = uniform_resample(t, x)
    dt = tu[1] - tu[0] if len(tu) > 1 else 1e-3
    w = odd_window(window, len(xu), polyorder)
    po = min(polyorder, w - 1)
    if po < 2 or w <= po:
        vu = np.gradient(xu, dt)
        au = np.gradient(vu, dt)
    else:
        vu = savgol_filter(xu, w, po, deriv=1, delta=dt)
        au = savgol_filter(xu, w, po, deriv=2, delta=dt)
    if len(tu) == n and np.allclose(tu, t, atol=1e-7):
        return vu, au
    return np.interp(t, tu, vu), np.interp(t, tu, au)
