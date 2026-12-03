"""Moving-average smoothing for noisy (e.g. mouse) position data.

The average is centred, so it does not shift the signal in time (no phase
error): for an odd length N the window is symmetric; for an even N the
result is re-centred by averaging neighbouring outputs, which is the
symmetric kernel [1/2, 1, ..., 1, 1/2] / N. Edges use the samples available.
"""

from __future__ import annotations

import numpy as np

MA_MIN, MA_MAX = 1, 10


def moving_average(x, n: int) -> np.ndarray:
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
