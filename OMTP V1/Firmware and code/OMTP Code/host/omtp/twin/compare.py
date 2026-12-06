"""Model-vs-rig metrics (OMTP-TWIN-REQ §6.4).

Measured and simulated signals go through the same omtp/analysis functions
(TW-G3), so any difference in a result comes from the signal.

  time_metrics       RMS / max residual, NRMSE (% of measured range), R^2 (TW-F14)
  response_metrics   errors in fd, zeta, PO, tp and final value for step / free runs
  frf_points         per sweep point: measured and model gain and phase (TW-F15)
  frf_metrics        per-point and RMS gain (dB) / phase (deg) errors, settled points
                     only by default; peak frequency and height errors
Phase convention (TW-M13): the sensor delay's phase (-360 f tau) is reported
separately. Model levels without the delay block are compared with the
measured phase corrected for that delay; levels with it with the raw phase.
"""

from __future__ import annotations

import math

import numpy as np

from ..analysis import analyze_free_response, analyze_sine, analyze_step_response
from .runs import Segment

NOT_IDENTIFIABLE = "not_identifiable"


def time_metrics(t, meas, sim, window: tuple[float, float] | None = None) -> dict:
    t = np.asarray(t)
    m = np.ones(len(t), dtype=bool) if window is None else (t >= window[0]) & (t <= window[1])
    if m.sum() < 2:
        return {"status": NOT_IDENTIFIABLE, "reason": "fewer than two samples in the window"}
    y, ys = np.asarray(meas)[m], np.asarray(sim)[m]
    r = ys - y
    rng = float(np.ptp(y))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    rms = float(np.sqrt(np.mean(r**2)))
    return {
        "window_s": [float(t[m][0]), float(t[m][-1])],
        "n_samples": int(m.sum()),
        "rms_residual_mm": rms,
        "max_residual_mm": float(np.max(np.abs(r))),
        "mean_residual_mm": float(np.mean(r)),
        "nrmse_pct": 100.0 * rms / rng if rng > 0 else None,
        "r2": 1.0 - float(np.sum(r**2)) / ss_tot if ss_tot > 0 else None,
    }


def _step_summary(t, x, xcmd, A, B, mass):
    r = analyze_step_response(t, x, xcmd, A, B, mass, damping="decrement")
    fd = 1.0 / r.Td_peaks if r.Td_peaks else None
    return {"fd_Hz": fd, "zeta": r.zeta_dec if r.zeta_dec is not None else None, "PO_pct": r.PO,
            "tp_s": r.tp, "final_value_mm": r.xf, "G": r.G, "zeta_viscous": r.zeta_viscous}


def _free_summary(t, x, mass, threshold):
    r = analyze_free_response(t, x, mass, threshold)
    return {"fd_Hz": 1.0 / r.Td, "zeta": r.zeta, "final_value_mm": r.x_eq, "peaks": r.n + 1}


def response_metrics(kind: str, t, xcmd, meas, sim, params: dict, mass=None) -> dict:
    """Same analysis on both signals; errors model - measured."""
    try:
        if kind == "step":
            A, B = float(params.get("A_mm", 0.0)), float(params.get("B_mm", 0.0))
            mm, ms = _step_summary(t, meas, xcmd, A, B, mass), _step_summary(t, sim, xcmd, A, B, mass)
        elif kind == "free":
            thr = float(params.get("threshold_mm", 0.2) or 0.2)
            mm, ms = _free_summary(t, meas, mass, thr), _free_summary(t, sim, mass, thr)
        else:
            return {}
    except ValueError as exc:
        return {"status": NOT_IDENTIFIABLE, "reason": str(exc)}
    err = {}
    for k, v in mm.items():
        w = ms.get(k)
        if isinstance(v, (int, float)) and isinstance(w, (int, float)) and v is not None and w is not None:
            err[f"{k}_error"] = w - v
            if k in ("fd_Hz", "zeta") and v:
                err[f"{k}_error_pct"] = 100.0 * (w - v) / v
    return {"measured": mm, "model": ms, "errors": err}


def frf_points(t, xcmd, meas, sims: dict, segments: list[Segment], delay_s: float, delay_levels: set) -> list[dict]:
    """Per segment: measured raw/corrected and each level's gain and phase."""
    out = []
    for seg in segments:
        m = (t >= seg.t_meas_start - 1e-9) & (t <= seg.t_meas_end + 1e-9)
        if m.sum() < 20:
            continue
        n = seg.n_cycles
        try:
            rm = analyze_sine(t[m], xcmd[m], meas[m], seg.f_hz, delay_s, n_cycles=n)
        except ValueError:
            continue
        row = {
            "f_Hz": seg.f_hz,
            "settled": seg.settled,
            "t_meas_start_s": seg.t_meas_start,
            "t_meas_end_s": seg.t_meas_end,
            "xin_amp_mm": rm.xin_amp,
            "meas_ratio": rm.ratio,
            "meas_gain_dB": rm.ratio_db,
            "meas_phase_raw_deg": rm.phase_raw_deg,
            "meas_phase_corrected_deg": rm.phase_deg,
            "delay_phase_deg": -360.0 * seg.f_hz * delay_s,
            "fit_resid_pct": 100.0 * rm.distortion,
        }
        for label, x in sims.items():
            try:
                rs = analyze_sine(t[m], xcmd[m], x[m], seg.f_hz, 0.0, n_cycles=n)
            except ValueError:
                continue
            ref_phase = rm.phase_raw_deg if label in delay_levels else rm.phase_deg
            dphi = (rs.phase_raw_deg - ref_phase + 180.0) % 360.0 - 180.0
            row.update({
                f"{label}_ratio": rs.ratio,
                f"{label}_gain_dB": rs.ratio_db,
                f"{label}_phase_deg": rs.phase_raw_deg,
                f"{label}_gain_err_dB": rs.ratio_db - rm.ratio_db,
                f"{label}_phase_err_deg": dphi,
            })
        out.append(row)
    return out


def frf_metrics(points: list[dict], labels: list[str], include_unsettled: bool = False) -> dict:
    out = {}
    use = [p for p in points if include_unsettled or p.get("settled") is not False]
    excluded = len(points) - len(use)
    if not use:
        return {"status": NOT_IDENTIFIABLE, "reason": "no settled sweep points"}
    f = np.array([p["f_Hz"] for p in use])
    gm = np.array([p["meas_gain_dB"] for p in use])
    k_meas = int(np.argmax(gm))
    for lab in labels:
        ge = np.array([p.get(f"{lab}_gain_err_dB", np.nan) for p in use], dtype=float)
        pe = np.array([p.get(f"{lab}_phase_err_deg", np.nan) for p in use], dtype=float)
        gs = np.array([p.get(f"{lab}_gain_dB", np.nan) for p in use], dtype=float)
        ok = ~np.isnan(ge)
        if not ok.any():
            out[lab] = {"status": NOT_IDENTIFIABLE, "reason": "model not evaluated"}
            continue
        k_mod = int(np.nanargmax(gs))
        out[lab] = {
            "points": int(ok.sum()),
            "gain_err_rms_dB": float(np.sqrt(np.nanmean(ge**2))),
            "gain_err_max_dB": float(np.nanmax(np.abs(ge))),
            "phase_err_rms_deg": float(np.sqrt(np.nanmean(pe**2))),
            "phase_err_max_deg": float(np.nanmax(np.abs(pe))),
            "peak_f_err_Hz": float(f[k_mod] - f[k_meas]),
            "peak_height_err_dB": float(gs[k_mod] - gm[k_meas]),
        }
    out["excluded_unsettled_points"] = excluded
    return out


def ablation_rows(per_run: list[dict]) -> list[dict]:
    """One row per run and level: the model-ladder table that anchors the report (TW-M2)."""
    rows = []
    for run in per_run:
        for lab, m in run["levels"].items():
            tm = m.get("time", {})
            fm = run.get("frf_metrics", {}).get(lab, {}) if run.get("frf_metrics") else {}
            rows.append({
                "run": run["run"],
                "kind": run["kind"],
                "level": m["level"],
                "rms_residual_mm": tm.get("rms_residual_mm"),
                "max_residual_mm": tm.get("max_residual_mm"),
                "nrmse_pct": tm.get("nrmse_pct"),
                "r2": tm.get("r2"),
                "gain_err_rms_dB": fm.get("gain_err_rms_dB"),
                "phase_err_rms_deg": fm.get("phase_err_rms_deg"),
                "fd_error_pct": m.get("response", {}).get("errors", {}).get("fd_Hz_error_pct"),
                "zeta_error_pct": m.get("response", {}).get("errors", {}).get("zeta_error_pct"),
            })
    return rows


def wrap180(deg: float) -> float:
    return (deg + 180.0) % 360.0 - 180.0


def finite(v) -> bool:
    return isinstance(v, (int, float)) and not (isinstance(v, float) and math.isnan(v))
