"""Solvers (OMTP-TWIN-REQ §5.7) for

    m x'' + c x' + Ff + (k1 + k2) x + k3 x^3 = k1 u(t)

on a wall trajectory u(t) that is piecewise linear between samples. SI units.

  rk4    own fixed-step 4th-order Runge-Kutta (TW-M25), the default for
         nonlinear blocks (cubic spring, smooth friction).
  exact  zero-order-hold exact discretisation with the matrix exponential, as
         analysis.model.ExactStepper (TW-M26): the reference for the linear and
         Coulomb plant (input held at each sub-step midpoint).

Stick-slip (TW-M28), identical in both (and in analysis.model.ExactStepper, the
emulator's stepper): Coulomb friction is constant over a sub-step with the sign
of v (or of the net spring force when v = 0). When v changes sign within a
sub-step the cart stops at the instant v reaches 0 (located by linear
interpolation of v inside the sub-step); there static friction holds it while
|k1 u - k x - k3 x^3| <= Fs, otherwise it moves off the other way for the rest
of the sub-step. A stopped cart stays put while that holds (u at the sub-step
midpoint).
"""

from __future__ import annotations

import math

import numpy as np

V_EPS = 1e-7  # m/s: "not moving" (as ExactStepper)
FRICTION_CODES = {"none": 0, "coulomb": 1, "smooth": 2}


def substeps_for(dt: float, f_max_hz: float, default: int = 4) -> int:
    """TW-M27: default 4 sub-steps per sample, never larger than 1 / (50 f_max)."""
    need = math.ceil(dt * 50.0 * f_max_hz) if f_max_hz > 0 else 1
    return max(default, need)


def rk4(t, u, m, k1, k, c, Fc, Fs, k3, friction, vs, x0, v0, nsub):
    """Returns (x, v, stuck) at the sample times."""
    fr = FRICTION_CODES[friction]
    n = len(t)
    X = np.empty(n)
    V = np.empty(n)
    S = np.zeros(n, dtype=bool)
    x, v = float(x0), float(v0)
    X[0], V[0] = x, v
    im = 1.0 / m
    tanh = math.tanh
    for i in range(1, n):
        u0 = u[i - 1]
        du = (u[i] - u0) / nsub
        h = (t[i] - t[i - 1]) / nsub
        h2 = 0.5 * h
        stuck = False
        for s in range(nsub):
            ua = u0 + du * s
            um = ua + 0.5 * du
            ub = ua + du
            if fr == 1:
                if -V_EPS < v < V_EPS:
                    fs = k1 * um - k * x - k3 * x * x * x
                    if -Fs <= fs <= Fs:
                        v = 0.0
                        stuck = True
                        continue
                    ff = Fc if fs > 0 else -Fc
                else:
                    ff = Fc if v > 0 else -Fc
                stuck = False
                xn, vn = _rk4_const(x, v, ua, ub, h, ff, m, k1, k, c, k3)
                if v != 0.0 and vn * v < 0.0:
                    # the cart stops where v reaches 0; then held, or off the other way
                    tau = v / (v - vn)
                    ut = ua + (ub - ua) * tau
                    xt, _ = _rk4_const(x, v, ua, ut, tau * h, ff, m, k1, k, c, k3)
                    fs = k1 * ut - k * xt - k3 * xt * xt * xt
                    if -Fs <= fs <= Fs:
                        x, v = xt, 0.0
                        stuck = True
                        continue
                    ff2 = Fc if fs > 0 else -Fc
                    xn, vn = _rk4_const(xt, 0.0, ut, ub, (1.0 - tau) * h, ff2, m, k1, k, c, k3)
                    if vn * fs < 0.0:
                        vn = 0.0
                x, v = xn, vn
            else:
                if fr == 2:
                    f1 = Fc * tanh(v / vs)
                else:
                    f1 = 0.0
                a1 = (k1 * ua - k * x - k3 * x * x * x - c * v - f1) * im
                xb = x + h2 * v
                vb = v + h2 * a1
                f2 = Fc * tanh(vb / vs) if fr == 2 else 0.0
                a2 = (k1 * um - k * xb - k3 * xb * xb * xb - c * vb - f2) * im
                xc = x + h2 * vb
                vc = v + h2 * a2
                f3 = Fc * tanh(vc / vs) if fr == 2 else 0.0
                a3 = (k1 * um - k * xc - k3 * xc * xc * xc - c * vc - f3) * im
                xd = x + h * vc
                vd = v + h * a3
                f4 = Fc * tanh(vd / vs) if fr == 2 else 0.0
                a4 = (k1 * ub - k * xd - k3 * xd * xd * xd - c * vd - f4) * im
                x = x + h / 6.0 * (v + 2 * vb + 2 * vc + vd)
                v = v + h / 6.0 * (a1 + 2 * a2 + 2 * a3 + a4)
        X[i], V[i], S[i] = x, v, stuck
    return X, V, S


def _rk4_const(x, v, ua, ub, h, ff, m, k1, k, c, k3):
    """One RK4 step of length h with constant friction ff, input linear ua -> ub."""
    im = 1.0 / m
    um = 0.5 * (ua + ub)
    h2 = 0.5 * h
    a1 = (k1 * ua - k * x - k3 * x * x * x - c * v - ff) * im
    xb = x + h2 * v
    vb = v + h2 * a1
    a2 = (k1 * um - k * xb - k3 * xb * xb * xb - c * vb - ff) * im
    xc = x + h2 * vb
    vc = v + h2 * a2
    a3 = (k1 * um - k * xc - k3 * xc * xc * xc - c * vc - ff) * im
    xd = x + h * vc
    vd = v + h * a3
    a4 = (k1 * ub - k * xd - k3 * xd * xd * xd - c * vd - ff) * im
    return x + h / 6.0 * (v + 2 * vb + 2 * vc + vd), v + h / 6.0 * (a1 + 2 * a2 + 2 * a3 + a4)


def _zoh_matrices(m, c, k, h):
    from scipy.linalg import expm

    A = np.array([[0.0, 1.0], [-k / m, -c / m]])
    phi = expm(A * h)
    gam = np.linalg.solve(A, phi - np.eye(2)) @ np.array([0.0, 1.0])
    return phi, gam


def _zoh_step(m, c, k, x, v, w, h):
    if h <= 0.0:
        return x, v
    phi, gam = _zoh_matrices(m, c, k, h)
    return phi[0, 0] * x + phi[0, 1] * v + gam[0] * w, phi[1, 0] * x + phi[1, 1] * v + gam[1] * w


def exact(t, u, m, k1, k, c, Fc, Fs, x0, v0, nsub):
    """Exact ZOH stepping (linear + Coulomb with stiction); returns (x, v, stuck)."""
    n = len(t)
    X = np.empty(n)
    V = np.empty(n)
    S = np.zeros(n, dtype=bool)
    x, v = float(x0), float(v0)
    X[0], V[0] = x, v
    im = 1.0 / m
    cache: dict[float, tuple] = {}
    coul = Fc > 0.0
    for i in range(1, n):
        h = (t[i] - t[i - 1]) / nsub
        key = round(h, 12)
        mats = cache.get(key)
        if mats is None:
            phi, gam = _zoh_matrices(m, c, k, h)
            mats = (phi[0, 0], phi[0, 1], phi[1, 0], phi[1, 1], gam[0], gam[1])
            cache[key] = mats
        p00, p01, p10, p11, g0, g1 = mats
        u0 = u[i - 1]
        du = (u[i] - u0) / nsub
        stuck = False
        for s in range(nsub):
            um = u0 + du * (s + 0.5)
            ff = 0.0
            if coul:
                if -V_EPS < v < V_EPS:
                    fs = k1 * um - k * x
                    if -Fs <= fs <= Fs:
                        v = 0.0
                        stuck = True
                        continue
                    ff = Fc if fs > 0 else -Fc
                else:
                    ff = Fc if v > 0 else -Fc
            stuck = False
            w = (k1 * um - ff) * im
            xn = p00 * x + p01 * v + g0 * w
            vn = p10 * x + p11 * v + g1 * w
            if coul and v != 0.0 and vn * v < 0.0:
                # the cart stops where v reaches 0; then held, or off the other way
                tau = v / (v - vn)
                xt, _ = _zoh_step(m, c, k, x, v, w, tau * h)
                fs = k1 * um - k * xt
                if -Fs <= fs <= Fs:
                    x, v = xt, 0.0
                    stuck = True
                    continue
                w2 = (k1 * um - (Fc if fs > 0 else -Fc)) * im
                xn, vn = _zoh_step(m, c, k, xt, 0.0, w2, (1.0 - tau) * h)
                if vn * fs < 0.0:
                    vn = 0.0
            x, v = xn, vn
        X[i], V[i], S[i] = x, v, stuck
    return X, V, S


def free_response_analytic(t, m, k, c, x0, v0):
    """Exact linear free response x(t) (underdamped, critically or overdamped)."""
    t = np.asarray(t, dtype=float) - t[0]
    wn = math.sqrt(k / m)
    z = c / (2 * math.sqrt(k * m))
    if z < 1.0:
        wd = wn * math.sqrt(1 - z * z)
        A = x0
        B = (v0 + z * wn * x0) / wd
        return np.exp(-z * wn * t) * (A * np.cos(wd * t) + B * np.sin(wd * t))
    if z == 1.0:
        return np.exp(-wn * t) * (x0 + (v0 + wn * x0) * t)
    r = math.sqrt(z * z - 1)
    s1, s2 = -wn * (z - r), -wn * (z + r)
    C1 = (v0 - s2 * x0) / (s1 - s2)
    C2 = x0 - C1
    return C1 * np.exp(s1 * t) + C2 * np.exp(s2 * t)
