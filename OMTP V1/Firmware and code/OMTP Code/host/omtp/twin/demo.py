"""Damping demonstration (OMTP-TWIN-REQ TW-F4): underdamped, critically damped and
overdamped free and step responses by scaling c around c_cr = 2 sqrt(k m_tot)
(brief §5). Friction off, ideal sensor, ideal (instant) wall step.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from . import io
from .blocks import parse_level
from .params import ParamSet
from .plant import simulate


def damping_demo(params: ParamSet, factors=(0.1, 1.0, 3.0), x0_mm: float = 10.0, step_mm: float = 10.0,
                 duration_s: float = 3.0, out_dir=None, figures: bool = True) -> dict:
    base = params.plant()
    c_cr = 2.0 * (base.k * base.m_total) ** 0.5
    t = np.arange(0.0, duration_s, 1e-3)
    step = np.where(t > 0.05, step_mm, 0.0)
    spec = parse_level("M1")
    cases = []
    cols = {"t_s": t, "xw_step_mm": step}
    for f in factors:
        pl = replace(base, c=f * c_cr, Fc=0.0, Fs=0.0, k3=0.0)
        label = "underdamped" if f < 1 else ("critically damped" if f == 1 else "overdamped")
        free = simulate(t, np.zeros_like(t), pl, spec, x0_mm, 0.0)
        stp = simulate(t, step, pl, spec, 0.0, 0.0)
        key = f"c{f:g}ccr"
        cols[f"free_{key}_mm"] = free.x_mm
        cols[f"step_{key}_mm"] = stp.x_mm
        final = pl.G0 * step_mm
        cases.append({"factor_of_c_cr": f, "case": label, "c_N_s_m": pl.c, "zeta": pl.zeta,
                      "step_overshoot_pct": max(0.0, 100.0 * (stp.x_mm.max() - final) / final),
                      "free_min_mm": float(free.x_mm.min())})
    job_id, folder = io.new_job("damping", out_dir, params.hash())
    csv_path = io.write_twin_csv(folder / "damping_demo.csv", cols,
                                 {"twin.params": params.name, "twin.c_cr_N_s_m": c_cr, "twin.k_N_m": base.k,
                                  "twin.m_total_kg": base.m_total})
    outputs = {"folder": str(folder), "csv": str(csv_path)}
    if figures:
        from . import figures as figs

        outputs["figures"] = (
            figs.overlay_residual(t, np.zeros_like(t), {c["case"]: cols[f"free_c{c['factor_of_c_cr']:g}ccr_mm"]
                                                        for c in cases}, folder / "figures", "free_cases",
                                  "Free response: c = 0.1, 1 and 3 x c_cr")
            + figs.overlay_residual(t, step * base.G0, {c["case"]: cols[f"step_c{c['factor_of_c_cr']:g}ccr_mm"]
                                                        for c in cases}, folder / "figures", "step_cases",
                                    "Step response (reference: final value)")
        )
    prov = io.provenance([], params, [spec], "exact", command="damping")
    io.write_json(folder / "manifest.json", {"job_id": job_id, **prov})
    return {"job_id": job_id, "summary": {"c_cr_N_s_m": c_cr, "cases": cases}, "outputs": outputs,
            "warnings": [], "provenance": prov}

