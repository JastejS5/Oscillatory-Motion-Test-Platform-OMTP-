"""Moving-average smoothing for noisy (e.g. mouse) position data.

The average is centred, so it does not shift the signal in time (no phase
error): for an odd length N the window is symmetric; for an even N the
result is re-centred by averaging neighbouring outputs, which is the
symmetric kernel [1/2, 1, ..., 1, 1/2] / N. Edges use the samples available.
"""

from __future__ import annotations

from ..filters import moving_average  # noqa: F401  (shared implementation, omtp/filters.py)

MA_MIN, MA_MAX = 1, 10
