"""Sensor blocks and virtual instruments (OMTP-TWIN-REQ §5.4, §5.5).

Mouse model (applied to the true cart position, in this order):
  delay   pure delay tau = PHASE_DELAY_S (mouse on the ESP32) or
          PC_MOUSE_PHASE_DELAY_S (mouse on the PC), from the run's configuration
  bias    direction bias beta: moves in +x read (1 - beta), in -x (1 + beta)
          (the rule of mousecorr.py and RigPhysics.mouse_bias)
  poll    sample and hold at the mouse report interval
  quant   quantisation to q = 25.4 / MOUSE_CPI mm (counts)
The host's own bias correction (the run's mouse_bias) is applied afterwards when
the twin compares against the corrected x (TW-M15).

ToF (TW-M16): sample and hold every TOF_PERIOD_MS, published one period late,
TOF_RANGE_SCALING mm steps, Gaussian noise with an explicit seed (TW-G5).

Virtual instruments: true acceleration (from the plant), measured acceleration
by double differentiation (TW-M18) with its noise floor, a virtual accelerometer
z'' + 2 za wa z' + wa^2 z = -a_true, a_hat = -wa^2 z (TW-M19), and an RC filter
stage (TW-M20, omtp/filters.py).
"""

from __future__ import annotations

import math

import numpy as np

from .. import filters
from ..mousecorr import DirectionalCorrector


def mouse_delay_s(cfg, sensor_mode: str) -> float:
    if cfg is None:
        return 0.0
    if sensor_mode == "pc":
        return float(cfg.pc_mouse_phase_delay_s)
    if sensor_mode == "tof":
        return float(cfg.tof_phase_delay_s)
    return float(cfg.phase_delay_s)


def delay(t, x, tau: float) -> np.ndarray:
    if tau <= 0:
        return np.asarray(x, dtype=float).copy()
    return np.interp(np.asarray(t) - tau, t, x)  # holds the first value before t0 + tau


def direction_bias(x, beta: float) -> np.ndarray:
    x = np.asarray(x, dtype=float)
    if beta == 0 or len(x) < 2:
        return x.copy()
    d = np.diff(x)
    return x[0] + np.concatenate(([0.0], np.cumsum(d - beta * np.abs(d))))


def poll(t, x, period_s: float) -> np.ndarray:
    """Sample and hold at reports every period_s (identity if <= the sample period)."""
    t = np.asarray(t, dtype=float)
    dt = float(np.median(np.diff(t))) if len(t) > 1 else period_s
    if period_s <= dt * 1.0001:
        return np.asarray(x, dtype=float).copy()
    k = np.floor((t - t[0]) / period_s + 1e-9).astype(int)
    first = np.searchsorted(k, np.arange(k[-1] + 1))  # first sample of each report interval
    return np.asarray(x, dtype=float)[first[k]]


def quantise(x, q_mm: float) -> np.ndarray:
    if q_mm <= 0:
        return np.asarray(x, dtype=float).copy()
    return np.round(np.asarray(x, dtype=float) / q_mm) * q_mm


def mouse(t, x_true_mm, spec, cfg, sensor_mode: str, sensor_params: dict, host_bias: float = 0.0,
          compare: str = "corrected") -> tuple[np.ndarray, dict]:
    """The measured x the mouse (and the host) would report. Returns (x, info)."""
    info = {}
    x = np.asarray(x_true_mm, dtype=float)
    if spec.has("delay"):
        tau = sensor_params.get("delay_s", "from_run_cfg")
        tau = mouse_delay_s(cfg, sensor_mode) if tau == "from_run_cfg" else float(tau)
        x = delay(t, x, tau)
        info["delay_s"] = tau
    if spec.has("bias"):
        beta = float(sensor_params.get("mouse_bias", 0.0) or 0.0)
        x = direction_bias(x, beta)
        info["mouse_bias"] = beta
    if spec.has("poll"):
        p = float(sensor_params.get("poll_s", 0.001) or 0.001)
        x = poll(t, x, p)
        info["poll_s"] = p
    if spec.has("quant"):
        cpi = sensor_params.get("cpi", "from_run_cfg")
        cpi = float(cfg.mouse_cpi) if cpi == "from_run_cfg" and cfg is not None else float(cpi)
        q = 25.4 / cpi
        x = quantise(x, q)
        info["quantum_mm"] = q
    if compare == "corrected" and host_bias and spec.has("bias"):
        x = DirectionalCorrector(host_bias).apply(x)  # what the host did to the measured x
        info["host_bias_correction"] = host_bias
    return x, info


def tof(t, x_true_mm, cfg, seed: int = 1, noise_mm: float = 0.8) -> tuple[np.ndarray, dict]:
    """VL6180X stand-in (as the emulator): period, one-period latency, mm steps, noise."""
    t = np.asarray(t, dtype=float)
    period = (cfg.tof_period_ms if cfg is not None else 20) * 1e-3
    scale = (cfg.tof_range_scaling if cfg is not None else 2) or 1
    rng = np.random.default_rng(seed)
    k = np.floor((t - t[0]) / period + 1e-9).astype(int)
    x = np.asarray(x_true_mm, dtype=float)
    starts = np.searchsorted(k, np.arange(k[-1] + 1))
    meas = x[starts] + rng.normal(0.0, noise_mm, len(starts))
    meas = np.round(meas / scale) * scale
    pub = np.concatenate(([meas[0]], meas[:-1]))  # published one period later
    out = pub[k]
    gain = float(cfg.tof_gain) if cfg is not None else 1.0
    return (out - out[0]) * gain + x[0], {"period_s": period, "step_mm": scale, "noise_mm": noise_mm, "seed": seed}


# ----------------------------------------------------------------------
#  Virtual instruments
# ----------------------------------------------------------------------
def measured_accel(t, x_mm, method: str = "savgol", window: int = 21, polyorder: int = 3) -> np.ndarray:
    """Acceleration from the (mouse) position by double differentiation (TW-M18)."""
    dt = float(np.median(np.diff(t)))
    return filters.differentiate(x_mm, dt, method, deriv=2, window=window, polyorder=polyorder)


def accel_noise_floor_mm_s2(cfg, t) -> float:
    q = 25.4 / float(cfg.mouse_cpi) if cfg is not None else 0.03175
    return filters.accel_noise_floor(q, float(np.median(np.diff(t))))


def virtual_accelerometer(t, a_true, fa_hz: float = 100.0, zeta_a: float = 0.7, solver: str = "exact",
                          substeps: int = 4) -> np.ndarray:
    """z'' + 2 za wa z' + wa^2 z = -a_true, output a_hat = -wa^2 z (unity static gain)."""
    t = np.asarray(t, dtype=float)
    a = np.asarray(a_true, dtype=float)
    wa = 2 * math.pi * fa_hz
    n = len(t)
    if solver == "exact":
        from .solvers import exact

        # same exact ZOH machinery: m=1, k=wa^2, c=2 za wa, input "k1 u" = -a -> u = -a / wa^2
        z, _, _ = exact(t, -a / wa**2, 1.0, wa**2, wa**2, 2 * zeta_a * wa, 0.0, 0.0, 0.0, 0.0, substeps)
    else:
        from .solvers import rk4

        z, _, _ = rk4(t, -a / wa**2, 1.0, wa**2, wa**2, 2 * zeta_a * wa, 0.0, 0.0, 0.0, "none", 1.0, 0.0, 0.0,
                      substeps)
    assert len(z) == n
    return -wa**2 * z
