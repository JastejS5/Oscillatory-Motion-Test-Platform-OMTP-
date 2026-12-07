"""Parameter identification (OMTP-TWIN-REQ §6.2).

  free    TW-F5  log decrement per cycle and over N cycles; a fit of the half-cycle
                 peak sequence A(j+1) = r A(j) - d with d = 2 Fc / k and
                 r = exp(-zeta wn Td / 2), giving viscous c and Fc separately; a
                 straightness test (log-linear vs linear) naming the dominant
                 mechanism. Fewer than 4 usable peaks: not_identifiable.
                 Free runs, or the decay after a fast wall step ("step tail", TW-F3).
  step    TW-F6  static gain -> k1/(k1+k2), PO, tp, ts, the friction dead band
                 (|x_final - x_ss| <= Fc/k), zeta from PO only for a fast step that
                 overshoots (< 100 %). Wraps analyze_step_response.
  frf     TW-F7  complex least squares of G0 wn^2 e^(-j w tau) / (wn^2 - w^2 + 2j zeta wn w)
                 to stepped-sine points (settled only by default), optional delay,
                 95 % confidence intervals from the Jacobian.
  mass    TW-F8  1/wn^2 = (m_known + m_hidden)/k against m_known from >= 3 masses:
                 slope -> k, intercept -> m_hidden, with confidence intervals.
  oe      TW-F9  output-error fit of chosen parameters to the replay residual.
Every result names the runs used (cross-validation, TW-F16) and returns
"not_identifiable" with a reason when the method's assumptions are not met (TW-G8).
"""

from __future__ import annotations

import copy
import math
from pathlib import Path

import numpy as np

from ..analysis import analyze_free_response, analyze_step_response
from ..analysis.common import successive_peaks
from ..export import load_table_csv
from . import io
from .params import ParamSet

NOT_IDENTIFIABLE = "not_identifiable"


def _ni(reason: str, **extra) -> dict:
    return {"status": NOT_IDENTIFIABLE, "reason": reason, **extra}


def _r2(y, yhat) -> float:
    ss_res = float(np.sum((y - yhat) ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    return 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0


def _mass_for(lr, params: ParamSet | None, mass_kg: float | None):
    if mass_kg:
        return float(mass_kg), "given"
    if params is not None:
        return params.plant(params.config_from_tags(lr.tags)).m_total, f"parameter set {params.name} + run tags"
    m = lr.params.get("mass_kg")
    if m not in (None, ""):
        return float(m), "run param.mass_kg"
    return None, None


# ----------------------------------------------------------------------
#  Free response
# ----------------------------------------------------------------------
def free_decay(t, x, mass_kg: float | None = None, threshold_mm: float = 0.2, t_release: float | None = None,
               n_cycles: int | None = None) -> dict:
    """TW-F5 on one decay record."""
    try:
        base = analyze_free_response(t, x, mass_kg, threshold_mm, t_release=t_release)
    except ValueError as exc:
        return _ni(str(exc))
    pv, pt = base.peak_values, base.peak_times
    # the negative peaks too (half cycles); each sign is fitted on its own, one full
    # cycle apart, so a constant offset of the centre line (friction dead band,
    # mouse bias) cancels instead of alternating
    sel = t >= base.t_release
    ts, ys = t[sel], x[sel] - base.x_eq
    period = base.Td
    nt, nv = successive_peaks(ts, -ys, period, threshold_mm, t_from=base.t_release + 0.25 * period)
    if len(pv) < 4:
        return _ni(f"only {len(pv)} usable positive peaks (need 4)", peaks=len(pv))
    N = len(pv) - 1 if n_cycles is None else min(int(n_cycles), len(pv) - 1)
    per_cycle = [math.log(pv[i] / pv[i + 1]) for i in range(len(pv) - 1)]
    delta_N = math.log(pv[0] / pv[N]) / N
    zeta_N = delta_N / math.sqrt(4 * math.pi**2 + delta_N**2)
    wd = 2 * math.pi / base.Td
    wn = wd / math.sqrt(1 - zeta_N**2)
    out = {
        "status": "ok",
        "Td_s": base.Td,
        "fd_Hz": 1.0 / base.Td,
        "wd_rad_s": wd,
        "peaks": len(pv),
        "negative_peaks": len(nv),
        "x_eq_mm": base.x_eq,
        "t_release_s": base.t_release,
        "delta_per_cycle": per_cycle,
        "delta_over_N": delta_N,
        "N_cycles": N,
        "zeta_logdec": zeta_N,
        "wn_rad_s_logdec": wn,
        "fn_Hz_logdec": wn / (2 * math.pi),
    }
    # (c) straightness: log-linear (viscous) vs linear (Coulomb) envelope
    i = np.arange(len(pv), dtype=float)
    pe = np.polyfit(i, np.log(pv), 1)
    pl = np.polyfit(i, pv, 1)
    r2e = _r2(pv, np.exp(np.polyval(pe, i)))
    r2l = _r2(pv, np.polyval(pl, i))
    out.update({"r2_exponential": r2e, "r2_linear": r2l,
                "dominant": "Coulomb friction (peaks fall linearly)" if r2l > r2e + 0.01
                else ("viscous (peaks fall exponentially)" if r2e > r2l + 0.01 else "mixed / undecided")})
    # (b) A(i+1) = r A(i) - d over full cycles, positive and negative sequences:
    # r = exp(-zeta wn Td) (viscous), d = 4 Fc / k per cycle (2 Fc / k per half cycle)
    fits = []
    bounded = False
    for seq in (np.asarray(pv), np.asarray(nv)):
        if len(seq) >= 3:
            r_, c_ = np.polyfit(seq[:-1], seq[1:], 1)
            r_, d_ = float(r_), float(-c_)
            if r_ > 1.0:  # viscous part below resolution: constrain r <= 1 (pure Coulomb drop)
                r_, d_ = 1.0, float(np.mean(seq[:-1] - seq[1:]))
                bounded = True
            fits.append((r_, d_, len(seq) - 1))
    if fits:
        wsum = sum(n for *_, n in fits)
        r = sum(r_ * n for r_, _, n in fits) / wsum
        d = sum(d_ * n for _, d_, n in fits) / wsum
        if 0 < r <= 1:
            delta_v = -math.log(r)  # per full cycle
            zeta_v = delta_v / math.sqrt(4 * math.pi**2 + delta_v**2)
            wn_v = wd / math.sqrt(1 - zeta_v**2)
            out.update({"r_per_cycle": r, "drop_per_cycle_mm": d, "drop_half_cycle_mm": d / 2,
                        "zeta_viscous": zeta_v, "wn_rad_s": wn_v, "fn_Hz": wn_v / (2 * math.pi),
                        "zeta_viscous_note": ("at the bound r <= 1: viscous damping below resolution "
                                              "against the friction" if bounded else None),
                        "fit_sequences": [{"r": r_, "drop_mm": d_, "pairs": n} for r_, d_, n in fits]})
            if mass_kg:
                k = mass_kg * wn_v**2
                out.update({"mass_kg": mass_kg, "k_N_m": k, "c_N_s_m": 2 * zeta_v * mass_kg * wn_v,
                            "Fc_N": max(d, 0.0) * 1e-3 * k / 4.0})
        else:
            out["fit"] = _ni("the peaks do not shrink steadily (r outside (0, 1])")
    else:
        out["fit"] = _ni("fewer than 3 peaks of either sign for the viscous + Coulomb fit")
    out.setdefault("wn_rad_s", wn)
    out.setdefault("fn_Hz", wn / (2 * math.pi))
    if mass_kg and "k_N_m" not in out:
        out.update({"mass_kg": mass_kg, "k_N_m": mass_kg * wn**2, "c_N_s_m": 2 * zeta_N * mass_kg * wn})
    return out


def step_tail(lr) -> tuple[np.ndarray, np.ndarray, float]:
    """The decay after the wall stops in a step run: (t, x, t_release)."""
    run = lr.run
    moved = np.nonzero(np.abs(run.xcmd - run.xcmd[-1]) > 1e-3)[0]
    i0 = int(moved[-1]) + 1 if len(moved) else 0
    return run.t[i0:], run.x[i0:], float(run.t[i0])


def identify_free(run_paths, params: ParamSet | None = None, mass_kg: float | None = None,
                  threshold_mm: float = 0.2, use_step_tail: bool = True, n_cycles: int | None = None) -> dict:
    per_run = []
    for p in run_paths:
        lr = io.load_run(p)
        m, msrc = _mass_for(lr, params, mass_kg)
        if lr.kind == "free":
            res = free_decay(lr.run.t, lr.run.x, m, float(lr.params.get("threshold_mm", threshold_mm) or threshold_mm),
                             n_cycles=n_cycles)
            src = "free response"
        elif lr.kind == "step" and use_step_tail:
            t, x, t0 = step_tail(lr)
            res = free_decay(t, x, m, threshold_mm, t_release=t0, n_cycles=n_cycles)
            src = "step tail"
        else:
            res = _ni(f"run kind {lr.kind!r} has no free decay")
            src = lr.kind
        per_run.append({"run": Path(p).name, "source": src, "mass_kg": m, "mass_from": msrc,
                        "tags": lr.tags, **res})
    ok = [r for r in per_run if r.get("status") == "ok"]
    summary = {"runs": [r["run"] for r in per_run], "identified_from": len(ok)}
    if ok:
        for key in ("fn_Hz", "zeta_viscous", "zeta_logdec", "c_N_s_m", "Fc_N", "k_N_m", "Td_s"):
            vals = [r[key] for r in ok if isinstance(r.get(key), (int, float))]
            if vals:
                summary[key] = float(np.mean(vals))
                summary[f"{key}_sigma"] = float(np.std(vals, ddof=1)) if len(vals) > 1 else None
        summary["dominant"] = sorted({r["dominant"] for r in ok})
    else:
        summary["status"] = NOT_IDENTIFIABLE
        summary["reason"] = "no run gave 4 usable peaks"
    return {"method": "free_decay", "per_run": per_run, "summary": summary}


# ----------------------------------------------------------------------
#  Step
# ----------------------------------------------------------------------
def identify_step(run_paths, params: ParamSet | None = None, mass_kg: float | None = None,
                  threshold_mm: float = 0.05) -> dict:
    per_run = []
    for p in run_paths:
        lr = io.load_run(p)
        if lr.kind != "step":
            per_run.append({"run": Path(p).name, **_ni(f"run kind {lr.kind!r} is not a step")})
            continue
        m, msrc = _mass_for(lr, params, mass_kg)
        A, B = float(lr.params.get("A_mm", 0)), float(lr.params.get("B_mm", 0))
        try:
            r = analyze_step_response(lr.run.t, lr.run.x, lr.run.xcmd, A, B, m, peak_threshold_mm=threshold_mm,
                                      damping="friction")
        except ValueError as exc:
            per_run.append({"run": Path(p).name, **_ni(str(exc))})
            continue
        out = {"run": Path(p).name, "status": "ok", "tags": lr.tags, "mass_kg": m, "mass_from": msrc,
               "G0": r.G, "PO_pct": r.PO, "tp_s": r.tp, "ts_2pct_s": r.settling_time,
               "rise_time_s": r.rise_time, "Td_s": r.Td_peaks, "wall_move_s": r.move_time,
               "ideal_step": r.ideal_step, "x0_mm": r.x0, "xf_mm": r.xf,
               "zeta_logdec": r.zeta_dec, "zeta_viscous": r.zeta_viscous, "Fc_drop_mm_per_cycle": r.fc_drop_mm}
        if r.ideal_step and 0 < r.PO < 100 and not math.isnan(r.zeta_po):
            out["zeta_PO"] = r.zeta_po
        else:
            out["zeta_PO"] = _ni("the wall move is slow compared with the period (PO is not a step response)"
                                 if r.ideal_step is False else "no overshoot below 100 %")
        if r.wn and not math.isnan(r.wn):
            out["wn_rad_s"] = r.wn
            out["fn_Hz"] = r.wn / (2 * math.pi)
        if m:
            k = m * r.wn**2
            out.update({"k_N_m": k, "k1_N_m": r.G * k, "k2_N_m": (1 - r.G) * k})
            if r.fc_drop_mm is not None:
                Fc = max(r.fc_drop_mm, 0.0) * 1e-3 * k / 4.0
                out["Fc_N"] = Fc
                db = Fc / k * 1e3  # mm
                out["dead_band_mm"] = db
                dxw = abs(B - A)
                out["G0_uncertainty_from_friction"] = db / dxw if dxw else None
            if r.zeta_viscous is not None:
                out["c_N_s_m"] = 2 * r.zeta_viscous * m * r.wn
        per_run.append(out)
    ok = [r for r in per_run if r.get("status") == "ok"]
    summary = {"runs": [r["run"] for r in per_run], "identified_from": len(ok)}
    for key in ("G0", "fn_Hz", "zeta_viscous", "k1_N_m", "k2_N_m", "c_N_s_m", "Fc_N", "dead_band_mm"):
        vals = [r[key] for r in ok if isinstance(r.get(key), (int, float))]
        if vals:
            summary[key] = float(np.mean(vals))
            summary[f"{key}_sigma"] = float(np.std(vals, ddof=1)) if len(vals) > 1 else None
    return {"method": "step", "per_run": per_run, "summary": summary}


# ----------------------------------------------------------------------
#  FRF fit
# ----------------------------------------------------------------------
def frf_points_from(paths, include_unsettled: bool = False) -> tuple[list[dict], list[str]]:
    pts, used = [], []
    for p in paths:
        p = Path(p)
        with p.open("r", encoding="utf-8") as fh:
            is_run = fh.readline().startswith("# OMTP run export")
        if not is_run:
            meta, rows = load_table_csv(p)
        else:
            from .runs import find_table

            tp = find_table(p, "sweep")
            if tp is None:
                raise io.TwinError("INPUT_NOT_FOUND", f"{p.name}: no sweep table found",
                                   "pass the omtp_sweep_table_*.csv file") from None
            meta, rows = load_table_csv(tp)
            p = tp
        used.append(p.name)
        for r in rows:
            if r.get("ratio") is None:
                continue
            settled = r.get("settled")
            if settled is not None and int(settled) == 0 and not include_unsettled:
                continue
            pts.append({"f": float(r["f_hz"]), "ratio": float(r["ratio"]),
                        "phase_raw": float(r["phase_raw_deg"]), "phase_corr": float(r["phase_corrected_deg"]),
                        "settled": settled, "table": p.name})
    return pts, used


def identify_frf(paths, fit_delay: bool = False, weighting: str = "relative", include_unsettled: bool = False,
                 mass_kg: float | None = None) -> dict:
    from scipy.optimize import least_squares

    pts, used = frf_points_from(paths, include_unsettled)
    if len(pts) < 4:
        return {"method": "frf_fit", "tables": used, "summary": _ni(f"only {len(pts)} usable points (need 4)")}
    f = np.array([p["f"] for p in pts])
    ph = np.radians(np.array([p["phase_raw" if fit_delay else "phase_corr"] for p in pts]))
    Hm = np.array([p["ratio"] for p in pts]) * np.exp(1j * ph)
    w = 2 * np.pi * f
    k_pk = int(np.argmax(np.abs(Hm)))
    G0_0 = float(np.abs(Hm[np.argmin(f)]))
    fn0 = float(f[k_pk])
    z0 = max(min(G0_0 / (2 * float(np.abs(Hm[k_pk]))), 0.5), 1e-3)
    wts = 1.0 / np.maximum(np.abs(Hm), 1e-9) if weighting == "relative" else np.ones_like(f)

    def model(p):
        G0, fn, z = p[0], p[1], p[2]
        tau = p[3] if fit_delay else 0.0
        wn = 2 * np.pi * fn
        return G0 * wn**2 * np.exp(-1j * w * tau) / (wn**2 - w**2 + 2j * z * wn * w)

    def resid(p):
        d = (model(p) - Hm) * wts
        return np.concatenate([d.real, d.imag])

    x0 = [G0_0, fn0, z0] + ([0.0] if fit_delay else [])
    lb = [0.0, 0.1 * fn0, 1e-5] + ([-0.05] if fit_delay else [])
    ub = [10.0, 10 * fn0, 2.0] + ([0.05] if fit_delay else [])
    sol = least_squares(resid, x0, bounds=(lb, ub))
    J = sol.jac
    dof = max(1, 2 * len(f) - len(x0))
    s2 = float(np.sum(sol.fun**2)) / dof
    try:
        cov = np.linalg.inv(J.T @ J) * s2
        sig = np.sqrt(np.diag(cov))
    except np.linalg.LinAlgError:
        sig = np.full(len(x0), np.nan)
    names = ["G0", "fn_Hz", "zeta"] + (["delay_s"] if fit_delay else [])
    est = dict(zip(names, map(float, sol.x)))
    ci = {n: [float(v - 1.96 * s), float(v + 1.96 * s)] for n, v, s in zip(names, sol.x, sig)}
    Hf = model(sol.x)
    summary = {"status": "ok" if sol.success else NOT_IDENTIFIABLE, **est, "ci95": ci,
               "points_used": len(f), "weighting": weighting, "delay_fitted": fit_delay,
               "rms_gain_err_dB": float(np.sqrt(np.mean((20 * np.log10(np.abs(Hf) / np.abs(Hm))) ** 2))),
               "rms_phase_err_deg": float(np.sqrt(np.mean(np.degrees(np.angle(Hf / Hm)) ** 2))),
               "measured_peak_ratio": float(np.abs(Hm[k_pk])), "measured_peak_f_Hz": float(f[k_pk])}
    wn = 2 * math.pi * est["fn_Hz"]
    summary["wn_rad_s"] = wn
    if mass_kg:
        k = mass_kg * wn**2
        summary.update({"mass_kg": mass_kg, "k_N_m": k, "k1_N_m": est["G0"] * k, "k2_N_m": (1 - est["G0"]) * k,
                        "c_N_s_m": 2 * est["zeta"] * mass_kg * wn,
                        "note": "zeta from an FRF fit includes friction as equivalent viscous damping"})
    return {"method": "frf_fit", "tables": used, "points": pts, "summary": summary}


# ----------------------------------------------------------------------
#  Mass scaling
# ----------------------------------------------------------------------
def identify_mass(run_paths, params: ParamSet | None, masses_g: list[float] | None = None,
                  use_step_tail: bool = True) -> dict:
    """1/wn^2 = (m_known + m_hidden)/k against m_known (cart + added + damper mass)."""
    from scipy import stats

    rows = []
    for i, p in enumerate(run_paths):
        lr = io.load_run(p)
        if lr.kind == "free":
            res = free_decay(lr.run.t, lr.run.x)
        elif lr.kind == "step" and use_step_tail:
            t, x, t0 = step_tail(lr)
            res = free_decay(t, x, t_release=t0)
        else:
            res = _ni(f"kind {lr.kind}")
        if res.get("status") != "ok":
            rows.append({"run": Path(p).name, **res})
            continue
        if masses_g is not None:
            added = float(masses_g[i])
            m_known = (params.get("m_cart_kg") if params else 0.0) + added * 1e-3
        elif params is not None:
            pl = params.plant(params.config_from_tags(lr.tags), hidden_mass=False)
            m_known = pl.m_total
            added = pl.m_parts["added"] * 1e3
        else:
            raise io.TwinError("MISSING_INPUT", "mass scaling needs the known masses: a parameter set and "
                               "added_mass_g tags, or --masses", exit_code=io.EXIT_USAGE)
        rows.append({"run": Path(p).name, "status": "ok", "added_mass_g": added, "m_known_kg": m_known,
                     "wn_rad_s": res["wn_rad_s"], "inv_wn2_s2": 1.0 / res["wn_rad_s"] ** 2})
    ok = [r for r in rows if r.get("status") == "ok"]
    distinct = {round(r["m_known_kg"], 6) for r in ok}
    if len(distinct) < 3:
        return {"method": "mass_scaling", "per_run": rows,
                "summary": _ni(f"need runs at >= 3 different masses (have {len(distinct)})")}
    xk = np.array([r["m_known_kg"] for r in ok])
    yk = np.array([r["inv_wn2_s2"] for r in ok])
    lr_ = stats.linregress(xk, yk)
    k = 1.0 / lr_.slope
    m_h = lr_.intercept * k
    tcrit = stats.t.ppf(0.975, len(xk) - 2) if len(xk) > 2 else float("nan")
    sk = lr_.stderr / lr_.slope**2  # d(1/s) = ds / s^2
    smh = math.hypot(lr_.intercept_stderr * k, lr_.intercept * sk)
    summary = {"status": "ok", "k_N_m": k, "m_hidden_kg": m_h, "slope_s2_per_kg": lr_.slope,
               "intercept_s2": lr_.intercept, "r2": lr_.rvalue**2, "points": len(xk),
               "k_N_m_ci95": [k - tcrit * sk, k + tcrit * sk], "m_hidden_kg_ci95": [m_h - tcrit * smh, m_h + tcrit * smh],
               "k_N_m_sigma": sk, "m_hidden_kg_sigma": smh}
    return {"method": "mass_scaling", "per_run": rows, "summary": summary,
            "regression": {"m_known_kg": xk.tolist(), "inv_wn2_s2": yk.tolist()}}


# ----------------------------------------------------------------------
#  Output-error fit (extension)
# ----------------------------------------------------------------------
def identify_oe(run_paths, params: ParamSet, names: list[str], level: str = "M2", decimate: int = 5,
                max_nfev: int = 60) -> dict:
    """Adjust `names` (e.g. m_hidden_kg, c_N_s_m, Fc_N) to minimise the replay residual."""
    from scipy.optimize import least_squares

    from .blocks import parse_level
    from .replay import simulate_run

    spec = parse_level(level)
    lrs = [io.load_run(p) for p in run_paths]
    work = ParamSet(copy.deepcopy(params.data), params.path)
    x0 = [work.get(n) for n in names]
    scale = [abs(v) if v else 1e-3 for v in x0]

    def resid(z):
        for n, v, s in zip(names, z, scale):
            work.params[n] = {**work.params.get(n, {}), "value": max(float(v * s), 0.0)}
        out = []
        for lr in lrs:
            s_ = simulate_run(lr, work, spec)
            out.append((s_["x"] - lr.run.x)[::decimate])
        return np.concatenate(out)

    sol = least_squares(resid, [1.0] * len(names), max_nfev=max_nfev)
    est = {n: float(v * s) for n, v, s in zip(names, sol.x, scale)}
    rms = float(np.sqrt(np.mean(sol.fun**2)))
    return {"method": "output_error", "fit_set": [Path(p).name for p in run_paths], "level": level,
            "summary": {"status": "ok" if sol.success else NOT_IDENTIFIABLE, **est, "rms_residual_mm": rms,
                        "nfev": sol.nfev}}


# ----------------------------------------------------------------------
def save_identified(params: ParamSet, result: dict, keys: list[str], runs: list[str]) -> list[str]:
    """Write identified values into the parameter set (source identified, method, runs, sigma)."""
    s = result["summary"]
    method = result["method"]
    written = []
    for key in keys:
        v = s.get(key)
        if isinstance(v, (int, float)) and not math.isnan(v):
            params.set(key, v, source="identified", sigma=s.get(f"{key}_sigma"), method=method, runs=runs)
            written.append(key)
    if method == "frf_fit" and "measured_peak_ratio" in s:
        params.data.setdefault("evidence", {})["measured_peak_ratio"] = s["measured_peak_ratio"]
        params.data["evidence"]["measured_peak_f_Hz"] = s["measured_peak_f_Hz"]
    return written

