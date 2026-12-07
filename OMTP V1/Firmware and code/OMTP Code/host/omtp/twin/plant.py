"""Assemble the enabled plant blocks and run them on a wall trajectory.

Units: inputs and outputs in the run-CSV convention (t in s, positions in mm),
SI inside the solvers (TW-G7). The wall is the ideal prescribed displacement
x_w(t) = x_cmd(t), piecewise linear between samples (TW-M8).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .. import filters
from .blocks import ModelSpec
from .params import Plant
from .solvers import FRICTION_CODES, exact, rk4, substeps_for

SMOOTH_VS_M_S = 1e-3  # tanh friction velocity scale (TW-M4 'smooth')


@dataclass
class PlantResult:
    t: np.ndarray
    x_mm: np.ndarray
    v_mm_s: np.ndarray
    a_mm_s2: np.ndarray  # true acceleration from the model states (TW-M17)
    stuck: np.ndarray  # cart held by static friction
    solver: str
    substeps: int
    info: dict = field(default_factory=dict)


def choose_solver(spec: ModelSpec, plant: Plant, solver: str = "auto") -> str:
    if solver == "auto":
        nonlinear = spec.has("cubic") and plant.k3 != 0 or spec.friction_mode == "smooth"
        return "rk4" if nonlinear else "exact"
    if solver == "exact" and (spec.friction_mode == "smooth" or (spec.has("cubic") and plant.k3 != 0)):
        raise ValueError("the exact (ZOH) solver handles the linear and Coulomb plant only; use rk4")
    if solver not in ("rk4", "exact"):
        raise ValueError("solver must be auto, rk4 or exact")
    return solver


def simulate(
    t,
    xw_mm,
    plant: Plant,
    spec: ModelSpec,
    x0_mm: float = 0.0,
    v0_mm_s: float = 0.0,
    solver: str = "auto",
    substeps: int | None = None,
    f_extra_hz: float = 0.0,
) -> PlantResult:
    t = np.asarray(t, dtype=float)
    u = np.asarray(xw_mm, dtype=float) * 1e-3
    if len(t) < 2:
        raise ValueError("need at least two samples")
    dt = float(np.median(np.diff(t)))
    friction = spec.friction_mode
    Fc = plant.Fc if friction != "none" else 0.0
    Fs = plant.Fs if friction == "coulomb" else 0.0
    k3 = plant.k3 if spec.has("cubic") else 0.0
    f_max = max(plant.wn / (2 * math.pi), f_extra_hz)
    nsub = substeps or substeps_for(dt, f_max)
    solver = choose_solver(spec, plant, solver)
    x0, v0 = x0_mm * 1e-3, v0_mm_s * 1e-3
    if solver == "rk4":
        X, V, S = rk4(t, u, plant.m_total, plant.k1, plant.k, plant.c, Fc, Fs, k3, friction,
                      SMOOTH_VS_M_S, x0, v0, nsub)
    else:
        X, V, S = exact(t, u, plant.m_total, plant.k1, plant.k, plant.c, Fc, Fs, x0, v0, nsub)
    # true acceleration at the samples from the states
    fs = plant.k1 * u - plant.k * X - k3 * X**3
    if friction == "coulomb":
        ff = np.where(V > 0, Fc, np.where(V < 0, -Fc, np.sign(fs) * Fc))
    elif friction == "smooth":
        ff = Fc * np.tanh(V / SMOOTH_VS_M_S)
    else:
        ff = np.zeros_like(V)
    a = (fs - plant.c * V - ff) / plant.m_total
    a[S] = 0.0
    return PlantResult(t=t, x_mm=X * 1e3, v_mm_s=V * 1e3, a_mm_s2=a * 1e3, stuck=S, solver=solver,
                       substeps=nsub, info={"friction": friction, "dt_s": dt, "f_max_Hz": f_max})


def torque_check(t, xw_mm, x_mm, plant: Plant, actuator: dict, motor_mm_per_rev: float) -> dict:
    """Wall force and stepper torque margin (TW-M9).

    F_w = k1 (x_w - x) + m_wall x_w''  [N];  T = F_w r_p, r_p = MOTOR_MM_PER_REV / (2 pi);
    margin = T_pullout(rpm) / |T| against the pull-out table in the parameter set.
    """
    t = np.asarray(t, dtype=float)
    dt = float(np.median(np.diff(t)))
    xw = np.asarray(xw_mm, dtype=float) * 1e-3
    x = np.asarray(x_mm, dtype=float) * 1e-3
    vw = filters.savgol_derivative(xw, dt, 21, 3, deriv=1)
    aw = filters.savgol_derivative(xw, dt, 21, 3, deriv=2)
    m_wall = float(actuator.get("m_wall_kg", 0.0) or 0.0)
    F = plant.k1 * (xw - x) + m_wall * aw
    r_p = motor_mm_per_rev * 1e-3 / (2 * math.pi)
    T = F * r_p
    rpm = np.abs(vw) / (motor_mm_per_rev * 1e-3) * 60.0
    out = {
        "F_wall_max_N": float(np.max(np.abs(F))),
        "torque_max_Nm": float(np.max(np.abs(T))),
        "wall_speed_max_mm_s": float(np.max(np.abs(vw)) * 1e3),
        "wall_accel_max_mm_s2": float(np.max(np.abs(aw)) * 1e3),
        "rpm_max": float(np.max(rpm)),
        "r_pulley_m": r_p,
    }
    table = actuator.get("pullout_torque_Nm_vs_rpm") or []
    if len(table) >= 2:
        tab = np.asarray(sorted(table), dtype=float)
        avail = np.interp(rpm, tab[:, 0], tab[:, 1])
        with np.errstate(divide="ignore"):
            margin = np.where(np.abs(T) > 1e-12, avail / np.abs(T), np.inf)
        k = int(np.argmin(margin))
        out.update({
            "torque_margin_min": float(margin[k]),
            "torque_margin_at_t_s": float(t[k]),
            "missed_step_samples": int(np.sum(margin < 1.0)),
            "margin": margin,
        })
    else:
        out["torque_margin_min"] = None
        out["note"] = "no pull-out torque table in the parameter set (params.actuator.pullout_torque_Nm_vs_rpm)"
    return out
