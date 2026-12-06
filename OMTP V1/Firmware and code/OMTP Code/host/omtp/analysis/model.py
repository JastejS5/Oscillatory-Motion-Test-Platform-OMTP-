"""Governing model (Concept Overview Rev 3, Section 3).

    m*x'' + c*x' + Fc*sgn(x') + (k1 + k2)*x = k1*x_in(t)

x is the cart displacement from equilibrium and x_in the moving-wall
displacement. Positions in mm (the model is linear in position, so any
consistent length unit works); m in kg, k in N/m, c in N*s/m, Fc in N.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass
class OscillatorModel:
    m: float  # cart moving mass [kg]
    k1: float  # spring between moving wall and cart [N/m]
    k2: float  # spring between cart and fixed wall [N/m]
    c: float = 0.0  # viscous (eddy-current) damping [N*s/m]
    fc: float = 0.0  # Coulomb friction [N]

    @property
    def k_eff(self) -> float:
        return self.k1 + self.k2

    @property
    def wn(self) -> float:
        return math.sqrt(self.k_eff / self.m)

    @property
    def fn(self) -> float:
        return self.wn / (2 * math.pi)

    @property
    def zeta(self) -> float:
        return self.c / (2 * math.sqrt(self.k_eff * self.m))

    @property
    def static_gain(self) -> float:
        return self.k1 / self.k_eff

    def frequency_response(self, f) -> tuple[np.ndarray, np.ndarray]:
        """|X/Xin| and phase [deg] of X(s)/Xin(s) = k1 / (m s^2 + c s + k1 + k2)."""
        w = 2 * np.pi * np.asarray(f, dtype=float)
        re = self.k_eff - self.m * w**2
        im = self.c * w
        mag = self.k1 / np.hypot(re, im)
        phase = -np.degrees(np.arctan2(im, re))  # Req. 6.4: -atan2(c w, k1+k2 - m w^2)
        return mag, phase

    def stepper(self, h: float) -> "ExactStepper":
        return ExactStepper(self, h)

    def simulate(self, t, x_in, x0: float = 0.0, v0: float = 0.0, substeps: int = 4) -> np.ndarray:
        """Cart response x(t) [mm] to a wall trajectory x_in(t) [mm] (piecewise linear).

        Exact discretization of the linear part (matrix exponential) with the
        input taken at each sub-step midpoint, so phase is accurate even at
        resonance; Coulomb friction with stiction.
        """
        t = np.asarray(t, dtype=float)
        x_in = np.asarray(x_in, dtype=float) * 1e-3  # work in metres
        out = np.empty_like(t)
        x = x0 * 1e-3
        v = v0 * 1e-3
        out[0] = x0
        stepper: ExactStepper | None = None
        for i in range(1, len(t)):
            h = (t[i] - t[i - 1]) / substeps
            if stepper is None or abs(stepper.h - h) > 1e-12:
                stepper = ExactStepper(self, h)
            u0, u1 = x_in[i - 1], x_in[i]
            for s in range(substeps):
                u_mid = u0 + (u1 - u0) * (s + 0.5) / substeps
                x, v = stepper.step(x, v, u_mid)
            out[i] = x * 1e3
        return out


class ExactStepper:
    """Advance (x, v) [m, m/s] of the oscillator by h seconds.

    The linear part m x'' + c x' + k_eff x = k1 u - F is integrated exactly
    for constant u and F over the step (zero-order hold):
        s(h) = Phi s(0) + Gamma * (k1 u - F) / m,  Phi = expm(A h)
    F is the Coulomb force (constant while the sign of v does not change).
    """

    def __init__(self, model: OscillatorModel, h: float):
        from scipy.linalg import expm

        self.model = model
        self.h = h
        m, c, keff = model.m, model.c, model.k_eff
        A = np.array([[0.0, 1.0], [-keff / m, -c / m]])
        phi = expm(A * h)
        gam = np.linalg.solve(A, phi - np.eye(2)) @ np.array([0.0, 1.0])
        self.p00, self.p01, self.p10, self.p11 = phi[0, 0], phi[0, 1], phi[1, 0], phi[1, 1]
        self.g0, self.g1 = gam[0], gam[1]

    def step(self, x: float, v: float, u: float) -> tuple[float, float]:
        mdl = self.model
        fc = mdl.fc
        friction = 0.0
        if fc > 0.0:
            f_spring = mdl.k1 * u - mdl.k_eff * x
            if abs(v) < 1e-7:
                if abs(f_spring) <= fc:
                    return x, 0.0  # static friction holds the cart
                friction = math.copysign(fc, f_spring)
            else:
                friction = math.copysign(fc, v)
        w = (mdl.k1 * u - friction) / mdl.m
        xn = self.p00 * x + self.p01 * v + self.g0 * w
        vn = self.p10 * x + self.p11 * v + self.g1 * w
        if fc > 0.0 and v != 0.0 and vn * v < 0.0:
            # friction cannot reverse the motion: the cart stops where v reaches 0
            # (located inside the step), then static friction holds it or it moves
            # off the other way for the rest of the step
            tau = v / (v - vn)
            xt, _ = self._advance(x, v, w, tau * self.h)
            f_spring = mdl.k1 * u - mdl.k_eff * xt
            if abs(f_spring) <= fc:
                return xt, 0.0
            w2 = (mdl.k1 * u - math.copysign(fc, f_spring)) / mdl.m
            xn, vn = self._advance(xt, 0.0, w2, (1.0 - tau) * self.h)
            if vn * f_spring < 0.0:
                vn = 0.0
        return xn, vn

    def _advance(self, x: float, v: float, w: float, h: float) -> tuple[float, float]:
        """Exact step of arbitrary length h with constant input w (used at stops)."""
        if h <= 0.0:
            return x, v
        from scipy.linalg import expm

        m, c, keff = self.model.m, self.model.c, self.model.k_eff
        A = np.array([[0.0, 1.0], [-keff / m, -c / m]])
        phi = expm(A * h)
        gam = np.linalg.solve(A, phi - np.eye(2)) @ np.array([0.0, 1.0])
        return (phi[0, 0] * x + phi[0, 1] * v + gam[0] * w, phi[1, 0] * x + phi[1, 1] * v + gam[1] * w)
