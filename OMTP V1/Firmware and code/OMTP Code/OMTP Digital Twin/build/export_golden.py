"""Run the Python twin (host/omtp/twin, the reference) and write golden test vectors for
the web twin (OMTP-WEBTWIN-REQ W-G6, W-T1, W-T3, W-T4):

    py -3.14 build/export_golden.py      # -> tests/golden/golden.json and golden.js

Cases (SI): linear free response, Coulomb free response, a trapezoidal step (linear and
Coulomb), a sine steady state; FRF values of the cart (Python frf.theoretical) and of the
motor, accelerometer and RC filter (numpy, same transfer functions); pointwise zeta/wn
(Python frf.pointwise). golden.js wraps the JSON for tests.html (file:// cannot fetch).
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HOST = ROOT.parent / "host"
sys.path.insert(0, str(HOST))

from omtp.twin import frf as pyfrf  # noqa: E402
from omtp.twin.params import ParamSet  # noqa: E402
from omtp.twin.solvers import rk4  # noqa: E402

OUT = ROOT / "tests" / "golden"
VS = 1e-3  # smooth-friction velocity scale (plant.SMOOTH_VS_M_S)


def trapezoid(A, B, v, a, t0, t):
    """Firmware ramp A -> B [m]: |accel| a, speed <= v (same formula as actuator_stepper.js)."""
    d, s = abs(B - A), (1 if B >= A else -1)
    if d * a < v * v:
        ta, tc = math.sqrt(d / a), 0.0
        v = a * ta
    else:
        ta, tc = v / a, (d - v * v / a) / v
    T = 2 * ta + tc
    out = np.empty_like(t)
    for i, tt in enumerate(t):
        tm = min(max(tt - t0, 0.0), T)
        if tm < ta:
            p = 0.5 * a * tm * tm
        elif tm < ta + tc:
            p = 0.5 * a * ta * ta + v * (tm - ta)
        else:
            p = d - 0.5 * a * (T - tm) ** 2
        out[i] = A + s * p
    return out


def case(name, t, u, plant, friction, x0, v0, nsub=4, Fc=None):
    Fc = plant.Fc if Fc is None else Fc
    Fs = Fc * (plant.Fs / plant.Fc if plant.Fc > 0 else 1.0)
    X, V, S = rk4(t, u, plant.m_total, plant.k1, plant.k, plant.c, Fc if friction != "none" else 0.0,
                  Fs if friction == "coulomb" else 0.0, 0.0, friction, VS, x0, v0, nsub)
    return {"name": name, "dt": float(t[1] - t[0]), "n": len(t), "u": [float(v) for v in u], "x": [float(v) for v in X],
            "v": [float(v) for v in V], "stuck": [int(s) for s in S], "friction": friction, "x0": x0, "v0": v0, "nsub": nsub,
            "params": {"m": plant.m_total, "k1": plant.k1, "k": plant.k, "c": plant.c, "Fc": Fc, "Fs": Fs}}


def main() -> int:
    ps = ParamSet.load("omtp_nominal")
    plant = ps.plant("nominal")
    dt, T = 1e-3, 5.0
    t = np.arange(int(round(T / dt)) + 1) * dt
    zero = np.zeros_like(t)
    cases = [
        case("linear_free", t, zero, plant, "none", 0.010, 0.0),
        case("coulomb_free", t, zero, plant, "coulomb", 0.010, 0.0),
        case("linear_step_trapezoid", t, trapezoid(0.0, 0.030, 1.0, 15.0, 0.5, t), plant, "none", 0.0, 0.0),
        case("coulomb_step_trapezoid", t, trapezoid(0.0, 0.030, 1.0, 15.0, 0.5, t), plant, "coulomb", 0.0, 0.0),
        case("linear_sine_5p5Hz", t, 1.1e-3 * np.sin(2 * math.pi * 5.5 * t), plant, "none", 0.0, 0.0),
        case("smooth_step_trapezoid", t, trapezoid(0.0, 0.030, 1.0, 15.0, 0.5, t), plant, "smooth", 0.0, 0.0),
    ]
    # FRFs (W-T3)
    f = np.logspace(-1, 3, 41)
    th = pyfrf.theoretical(plant, f)
    w = 2 * np.pi * f
    motor = {"R": 2.0, "L": 0.5e-3, "Kt": 0.05, "Kb": 0.05, "J": 2.0e-5, "B": 1.0e-5}
    den = motor["R"] * motor["B"] + motor["Kt"] * motor["Kb"]
    Km, tau = motor["Kt"] / den, motor["R"] * motor["J"] / den
    fa, za, R, C = 100.0, 0.7, 10e3, 1e-6
    wa, tf = 2 * np.pi * fa, R * C
    s = 1j * w
    H = {
        "cart": th["ratio"] * np.exp(1j * np.radians(th["phase_deg"])),
        "motorSpeed": Km / (tau * s + 1),
        "motorAngle": Km / (s * (tau * s + 1)),
        "accel": wa**2 / (s**2 + 2 * za * wa * s + wa**2),
        "rc": 1 / (tf * s + 1),
    }
    frf = {"f": f.tolist(), "motor": motor, "sens": {"fa": fa, "zetaA": za, "R": R, "C": C}, "Km": Km, "tau": tau,
           "H": {k: {"re": v.real.tolist(), "im": v.imag.tolist(), "mag": np.abs(v).tolist()} for k, v in H.items()},
           "cart_poles": th["poles"], "cart_wn": th["wn_rad_s"], "cart_zeta": th["zeta"]}
    # pointwise on the ideal model (W-T4)
    fp = [1.0, 3.0, 5.0, 5.5, 6.0, 8.0, 12.0, 20.0]
    thp = pyfrf.theoretical(plant, fp)
    pw = [pyfrf.pointwise(fp[i], float(thp["ratio"][i]), float(thp["phase_deg"][i]), plant.G0) for i in range(len(fp))]
    golden = {
        "schema": "omtp.webtwin.golden/1", "source": "host/omtp/twin (solvers.rk4, frf.theoretical, frf.pointwise)",
        "param_set": "host/params/omtp_nominal.json (config nominal)",
        "plant": {"m": plant.m_total, "k1": plant.k1, "k2": plant.k2, "k": plant.k, "c": plant.c, "Fc": plant.Fc, "Fs": plant.Fs, "G0": plant.G0},
        "cases": cases, "frf": frf, "pointwise": [{k: (v if not isinstance(v, float) or math.isfinite(v) else None) for k, v in p.items()} for p in pw],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    text = json.dumps(golden, separators=(",", ":"))
    (OUT / "golden.json").write_text(text, encoding="utf-8")
    (OUT / "golden.js").write_text("/* generated by build/export_golden.py - do not edit */\nwindow.OMTP_GOLDEN = " + text + ";\n", encoding="utf-8")
    print(f"wrote {OUT / 'golden.json'} ({len(text) / 1e6:.2f} MB, {len(cases)} time cases, {len(f)} FRF points)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
