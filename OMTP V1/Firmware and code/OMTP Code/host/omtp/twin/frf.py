"""Frequency domain (OMTP-TWIN-REQ §6.3).

  theoretical     X/Xw = k1 / (m s^2 + c s + k1 + k2): magnitude, phase, poles,
                  wn, zeta, wd, resonance frequency and peak when zeta < 0.707 (TW-F10)
  pointwise       zeta and wn at one frequency from a measured point (TW-F11)
  order_note      likely order from the phase trend and magnitude slope (TW-F12)
  df_response     describing-function FRF with Coulomb friction (TW-F13):
                  c_eq = c + 4 Fc / (pi w X). For a given input amplitude the
                  response amplitude solves
                  [(k - m w^2) X]^2 + [c w X + 4 Fc / pi]^2 = (k1 Xin)^2,
                  a quadratic in X (no iteration); stuck when 4 Fc / pi >= k1 Xin.
  fc_from_phase   invert a measured off-resonance phase lag to Fc
"""

from __future__ import annotations

import math

import numpy as np

from .params import Plant

VALIDITY = "valid only for the ideal normalised second-order model"
NOT_IDENTIFIABLE = "not_identifiable"


def theoretical(plant: Plant, f_hz) -> dict:
    f = np.atleast_1d(np.asarray(f_hz, dtype=float))
    w = 2 * np.pi * f
    H = plant.k1 / (plant.k - plant.m_total * w**2 + 1j * plant.c * w)
    wn, z = plant.wn, plant.zeta
    poles = np.roots([plant.m_total, plant.c, plant.k])
    out = {
        "f_Hz": f,
        "ratio": np.abs(H),
        "gain_dB": 20 * np.log10(np.abs(H)),
        "phase_deg": np.degrees(np.angle(H)),
        "poles": [{"re_rad_s": float(p.real), "im_rad_s": float(p.imag)} for p in poles],
        "wn_rad_s": wn,
        "fn_Hz": wn / (2 * math.pi),
        "zeta": z,
        "wd_rad_s": wn * math.sqrt(1 - z * z) if z < 1 else None,
        "G0": plant.G0,
    }
    if z < 1 / math.sqrt(2):
        wr = wn * math.sqrt(1 - 2 * z * z)
        out["f_resonance_Hz"] = wr / (2 * math.pi)
        out["peak_ratio"] = plant.G0 / (2 * z * math.sqrt(1 - z * z)) if z > 0 else float("inf")
    else:
        out["f_resonance_Hz"] = None
        out["peak_ratio"] = None
    return out


def pointwise(f_hz: float, ratio: float, phase_deg: float, G0: float, delay_s: float = 0.0) -> dict:
    """zeta and wn from one point (brief §7.3): M = |H| / G0, phi = phase with the
    sensor delay removed, a = cos(phi) / M, r^2 = 1 - a, wn = w / r, zeta = -sin(phi) / (2 M r)."""
    w = 2 * math.pi * f_hz
    phi = math.radians(phase_deg + 360.0 * f_hz * delay_s)
    M = ratio / G0
    out = {"f_Hz": f_hz, "w_rad_s": w, "M_normalised": M, "phase_deg_corrected": math.degrees(phi),
           "validity": VALIDITY}
    if M <= 0:
        return {**out, "status": NOT_IDENTIFIABLE, "reason": "zero magnitude"}
    a = math.cos(phi) / M
    if 1 - a <= 0:
        return {**out, "status": NOT_IDENTIFIABLE, "reason": "1 - a <= 0 (cos(phi)/M >= 1): no real r"}
    r = math.sqrt(1 - a)
    zeta = -math.sin(phi) / (2 * M * r)
    return {**out, "a": a, "r": r, "wn_rad_s": w / r, "fn_Hz": w / r / (2 * math.pi), "zeta": zeta,
            "status": "ok"}


def order_note(f_hz, ratio, phase_deg) -> dict:
    """Likely order from the measured phase trend and the high-frequency magnitude slope."""
    f = np.asarray(f_hz, dtype=float)
    r = np.asarray(ratio, dtype=float)
    ph = np.unwrap(np.radians(np.asarray(phase_deg, dtype=float)))
    ph = np.degrees(ph)
    o = np.argsort(f)
    f, r, ph = f[o], r[o], ph[o]
    span = float(ph[0] - ph[-1])
    slope = None
    hi = f > f[np.argmax(r)] * 1.5
    if hi.sum() >= 2:
        slope = float(np.polyfit(np.log10(f[hi]), 20 * np.log10(r[hi]), 1)[0])
    min_phase = float(ph.min())
    if min_phase < -200:
        note = "extra dynamics (phase beyond -180 deg)"
    elif span > 120 or (slope is not None and slope < -30):
        note = "consistent with 2nd order"
    elif span > 30:
        note = "consistent with 1st order"
    else:
        note = "phase change too small over this range to say"
    return {"note": note, "phase_change_deg": span, "min_phase_deg": min_phase,
            "hf_slope_dB_per_decade": slope,
            "warning": "phase alone does not fix the order: check the magnitude slope (-20 dB/dec per pole) "
                       "and the range covered (brief §7)"}


def df_response(plant: Plant, f_hz: float, xin_mm: float, friction: bool = True) -> dict:
    """Describing-function steady-state response to a wall sine of amplitude xin (TW-F13)."""
    w = 2 * math.pi * f_hz
    k, m, c, k1 = plant.k, plant.m_total, plant.c, plant.k1
    Fc = plant.Fc if friction else 0.0
    Xin = xin_mm * 1e-3
    D = 4.0 * Fc / math.pi
    re = k - m * w * w
    A = re * re + (c * w) ** 2
    B = 2.0 * c * w * D
    C = D * D - (k1 * Xin) ** 2
    if C >= 0:  # friction force at least the spring drive: the cart does not move
        return {"f_Hz": f_hz, "X_mm": 0.0, "ratio": 0.0, "phase_deg": None, "stuck": True, "c_eq_N_s_m": None}
    X = (-B + math.sqrt(B * B - 4 * A * C)) / (2 * A)
    ceq = c + D / (w * X) if X > 0 else float("inf")
    phase = -math.degrees(math.atan2(ceq * w, re))
    return {"f_Hz": f_hz, "X_mm": X * 1e3, "ratio": X / Xin, "phase_deg": phase, "stuck": False,
            "c_eq_N_s_m": ceq}


def df_frf(plant: Plant, f_hz, xin_mm: float | None = None, x_target_mm: float | None = None) -> dict:
    """Describing-function FRF over f: constant input amplitude (xin) or constant
    response amplitude (x_target; then c_eq is fixed and the input follows)."""
    f = np.atleast_1d(np.asarray(f_hz, dtype=float))
    rows = []
    for fi in f:
        if x_target_mm is not None:
            w = 2 * math.pi * fi
            X = x_target_mm * 1e-3
            ceq = plant.c + 4 * plant.Fc / (math.pi * w * X)
            H = plant.k1 / complex(plant.k - plant.m_total * w * w, ceq * w)
            rows.append({"f_Hz": fi, "X_mm": x_target_mm, "xin_mm": x_target_mm / abs(H), "ratio": abs(H),
                         "phase_deg": math.degrees(math.atan2(H.imag, H.real)), "c_eq_N_s_m": ceq, "stuck": False})
        else:
            rows.append(df_response(plant, fi, xin_mm))
    return {"mode": "constant_response" if x_target_mm is not None else "constant_input",
            "xin_mm": xin_mm, "x_target_mm": x_target_mm, "points": rows}


def fc_from_phase(plant: Plant, f_hz: float, phase_deg: float, x_mm: float, delay_s: float = 0.0) -> dict:
    """Fc from a measured off-resonance phase lag (with the sensor delay removed):
    tan(-phi) = w c_eq / (k - m w^2)  ->  c_eq,  Fc = (c_eq - c) pi w X / 4."""
    w = 2 * math.pi * f_hz
    phi = math.radians(phase_deg + 360.0 * f_hz * delay_s)
    re = plant.k - plant.m_total * w * w
    if abs(math.cos(phi)) < 1e-6 or re == 0:
        return {"status": NOT_IDENTIFIABLE, "reason": "at resonance the phase does not separate c_eq"}
    ceq = -re * math.tan(phi) / w
    Fc = (ceq - plant.c) * math.pi * w * x_mm * 1e-3 / 4.0
    if Fc < 0:
        return {"status": NOT_IDENTIFIABLE, "reason": "the phase lag is smaller than viscous damping alone gives",
                "c_eq_N_s_m": ceq}
    return {"status": "ok", "f_Hz": f_hz, "c_eq_N_s_m": ceq, "Fc_N": Fc, "X_mm": x_mm}
