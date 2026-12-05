"""Direction-bias correction for the mouse sensor.

A mouse that reads one direction of motion slightly short (or long) does not
just scale x: every back-and-forth cycle leaves a small net error, so during
an oscillation x creeps away by a fixed fraction of the distance travelled.
That is the "sliding" seen in long sine runs.

Model (S = path length travelled since the sensor zero, the sum of |dx|):

    x_measured = x_true - beta * S

so the correction is

    x = x_measured + beta * S

which is the same as scaling moves in +x by (1 + beta) and moves in -x by
(1 - beta). beta = 0.01 removes a creep of -1 mm per metre travelled.

Unlike subtracting a smoothed "centre line", this keeps real slow motion (a
step's final value, a free response settling off-centre) intact, so every
analysis can use the corrected x.

beta is measured from data in which the cart oscillates about a fixed centre,
e.g. a sine run with the wall's mid-position unchanged: the springs keep the
true mean position constant, so any trend of x against S is the bias
(`estimate_direction_bias`). The correction is applied in the host, in both
mouse modes, after the 'reverse mouse direction' switch.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# A change this large between two telemetry samples is not cart motion (a
# sensor zero, a sensor switch): the path restarts there instead.
JUMP_MM = 10.0


class DirectionalCorrector:
    """Streaming x -> x + beta * S. Used by the link's reader thread."""

    def __init__(self, beta: float = 0.0):
        self.beta = float(beta)
        self.path_mm = 0.0  # S since the last reset
        self._last: float | None = None
        self._reset = True

    def reset(self) -> None:
        """Restart the path at the next sample (sensor zero, mode change).
        Safe to call from another thread: it only sets a flag."""
        self._reset = True

    def apply(self, x: np.ndarray) -> np.ndarray:
        x = np.asarray(x, dtype=float)
        if len(x) == 0:
            return x
        if self._reset or self._last is None:
            self._reset = False
            self._last = float(x[0])
            self.path_mm = 0.0
        path = path_length(x, self._last, self.path_mm)
        self._last = float(x[-1])
        self.path_mm = float(path[-1])
        if self.beta == 0.0:
            return x
        return x + self.beta * path


def path_length(x: np.ndarray, x_before: float | None = None, start: float = 0.0) -> np.ndarray:
    """Cumulative path length at each sample (restarting at 0 after a jump)."""
    x = np.asarray(x, dtype=float)
    prev = np.concatenate(([x[0] if x_before is None else x_before], x[:-1]))
    d = np.abs(x - prev)
    jumps = d > JUMP_MM
    d[jumps] = 0.0
    cs = start + np.cumsum(d)
    if jumps.any():
        # from each jump on, count from 0 (cs is non-decreasing, so the running
        # maximum is cs at the latest jump; before the first jump it is 0)
        cs = cs - np.maximum.accumulate(np.where(jumps, cs, 0.0))
    return cs


@dataclass
class BiasEstimate:
    beta_delta: float  # add this to the current beta
    travel_mm: float  # path length used
    drift_mm: float  # creep over that path that the new beta removes
    duration_s: float
    residual_mm: float  # RMS of x about the fitted line (the oscillation itself)

    @property
    def drift_per_m(self) -> float:
        return self.drift_mm / self.travel_mm * 1000.0 if self.travel_mm > 0 else 0.0


def estimate_direction_bias(t, x, min_travel_mm: float = 200.0) -> BiasEstimate:
    """Remaining direction bias in x (already corrected with the current beta).

    Least squares of x against [1, S]: with the cart oscillating about a fixed
    centre the oscillation is uncorrelated with S over many cycles, so the
    slope is -beta. Only data after the last jump (sensor zero) is used.
    """
    t = np.asarray(t, dtype=float)
    x = np.asarray(x, dtype=float)
    if len(x) < 100:
        raise ValueError("not enough data")
    jumps = np.nonzero(np.abs(np.diff(x)) > JUMP_MM)[0]
    if len(jumps):
        t, x = t[jumps[-1] + 1 :], x[jumps[-1] + 1 :]
        if len(x) < 100:
            raise ValueError("not enough data since the last sensor zero")
    S = path_length(x)
    travel = float(S[-1])
    if travel < min_travel_mm:
        raise ValueError(
            f"the cart travelled only {travel:.0f} mm; run a sine (or several plucks) for at least "
            f"{min_travel_mm:.0f} mm of travel first"
        )
    A = np.column_stack([np.ones_like(S), S])
    coef, *_ = np.linalg.lstsq(A, x, rcond=None)
    slope = float(coef[1])
    resid = x - A @ coef
    return BiasEstimate(
        beta_delta=-slope,
        travel_mm=travel,
        drift_mm=slope * travel,
        duration_s=float(t[-1] - t[0]),
        residual_mm=float(np.sqrt(np.mean(resid**2))),
    )
