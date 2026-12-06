"""Cross-validation, validation table and bookend drift check
(OMTP-TWIN-REQ TW-F16, TW-F17, TW-F18).
"""

from __future__ import annotations

import copy
import csv
import math
from pathlib import Path

import numpy as np

from . import identify, io
from .blocks import ModelSpec
from .params import ParamSet

NI = "not reliably identifiable"


def crossval(fit_paths, predict_paths, params: ParamSet, levels: list[ModelSpec], mass_kg: float | None = None,
             out_dir=None, update_k: bool = False) -> dict:
    """Identify on one run set, predict another (TW-F16). The output names both sets."""
    from .replay import replay

    fit_paths = [Path(p) for p in fit_paths]
    work = ParamSet(copy.deepcopy(params.data), None)
    work.data["name"] = f"{params.name}__cv"
    kinds = {io.load_run(p).kind for p in fit_paths if not p.name.startswith("omtp_sweep_table")}
    tables = [p for p in fit_paths if "_table_" in p.name or io.load_run(p).kind == "sweep"]
    identified = {}
    runs = [p.name for p in fit_paths]
    decay = [p for p in fit_paths if p not in tables]
    if decay and kinds & {"free", "step"}:
        r = identify.identify_free(decay, params, mass_kg)
        identified["free_decay"] = r["summary"]
        identify.save_identified(work, r, ["c_N_s_m", "Fc_N"], runs)
        steps = [p for p in decay if io.load_run(p).kind == "step"]
        if steps and update_k:
            rs = identify.identify_step(steps, params, mass_kg)
            identified["step"] = rs["summary"]
            identify.save_identified(work, rs, ["k1_N_m", "k2_N_m"], runs)
    if tables:
        m = mass_kg or params.plant().m_total
        r = identify.identify_frf(tables, mass_kg=m)
        identified["frf_fit"] = r["summary"]
        if update_k:
            identify.save_identified(work, r, ["k1_N_m", "k2_N_m"], runs)
    if not identified:
        raise io.TwinError("NOTHING_TO_FIT", "the fit set has no free, step or sweep runs")
    rep = replay(predict_paths, work, levels, out_dir=out_dir)
    return {"job_id": rep["job_id"], "outputs": rep["outputs"], "warnings": rep["warnings"],
            "provenance": rep["provenance"],
            "summary": {"fit_set": runs, "predict_set": [Path(p).name for p in predict_paths],
                        "identified": identified,
                        "params_used": {k: work.entry(k) for k in ("c_N_s_m", "Fc_N", "k1_N_m", "k2_N_m")},
                        "ablation": rep["summary"]["ablation"]}}


def validation_table(paths, params: ParamSet | None, mass_kg: float | None = None, out_dir=None) -> dict:
    """omega_n, zeta, evidence and limitations per configuration and method (brief §9)."""
    groups: dict[str, list[Path]] = {}
    for p in paths:
        lr = io.load_run(p)
        groups.setdefault(lr.tags.get("config", "untagged"), []).append(Path(p))
    rows = []
    for cfg, ps in groups.items():
        decay = [p for p in ps if io.load_run(p).kind in ("free", "step")]
        steps = [p for p in ps if io.load_run(p).kind == "step"]
        sweeps = [p for p in ps if io.load_run(p).kind == "sweep"]
        if decay:
            r = identify.identify_free(decay, params, mass_kg)["summary"]
            ok = r.get("identified_from", 0) > 0
            rows.append(_row(cfg, "free decay: log decrement (all peaks)", r.get("fn_Hz"), r.get("zeta_logdec"),
                             f"{r.get('identified_from', 0)} decay(s); dominant: {', '.join(r.get('dominant', [])) or '-'}",
                             "with Coulomb friction zeta depends on the peaks used" if ok else NI))
            rows.append(_row(cfg, "free decay: viscous + Coulomb fit", r.get("fn_Hz"), r.get("zeta_viscous"),
                             f"Fc = {_fmt(r.get('Fc_N'))} N; c = {_fmt(r.get('c_N_s_m'))} N s/m",
                             "needs the mass for c and Fc" if not r.get("Fc_N") else "-"))
        if steps:
            per = identify.identify_step(steps, params, mass_kg)["per_run"]
            zpo = [p["zeta_PO"] for p in per if isinstance(p.get("zeta_PO"), float)]
            G = [p["G0"] for p in per if isinstance(p.get("G0"), float)]
            rows.append(_row(cfg, "step: percent overshoot", None, float(np.mean(zpo)) if zpo else None,
                             f"{len(steps)} step(s); G0 = {_fmt(np.mean(G) if G else None)}",
                             "-" if zpo else f"{NI}: the wall move is slow against the period or PO >= 100 %"))
        if sweeps:
            try:
                fr = identify.identify_frf(sweeps, mass_kg=mass_kg)["summary"]
            except io.TwinError as exc:
                fr = {"status": "not_identifiable", "reason": exc.message}
            if fr.get("status") == "ok":
                ci = fr["ci95"]
                rows.append(_row(cfg, "stepped-sine FRF fit", fr["fn_Hz"], fr["zeta"],
                                 f"{fr['points_used']} settled points; fn 95% CI {_fmt(ci['fn_Hz'][0])}-{_fmt(ci['fn_Hz'][1])} Hz",
                                 "zeta includes friction as equivalent viscous damping (amplitude dependent)"))
            else:
                rows.append(_row(cfg, "stepped-sine FRF fit", None, None, "-", f"{NI}: {fr.get('reason')}"))
    job_id, folder = io.new_job("table", out_dir, ",".join(str(p) for p in paths))
    header = ["configuration", "method", "omega_n_rad_s", "fn_Hz", "zeta", "evidence", "limitations"]
    csv_path = folder / "validation.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=header)
        w.writeheader()
        for r in rows:
            w.writerow(r)
    md = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for r in rows:
        md.append("| " + " | ".join(_fmt(r[h]) for h in header) + " |")
    md_path = folder / "validation.md"
    md_path.write_text("\n".join(md) + "\n", encoding="utf-8")
    prov = io.provenance([str(p) for p in paths], params, command="table")
    io.write_json(folder / "manifest.json", {"job_id": job_id, **prov})
    return {"job_id": job_id, "summary": {"rows": rows}, "warnings": [],
            "outputs": {"folder": str(folder), "csv": str(csv_path), "markdown": str(md_path)}, "provenance": prov}


def bookend(paths, params: ParamSet | None = None, mass_kg: float | None = None, tol_fn_pct: float = 1.0,
            tol_zeta_pct: float = 20.0, tol_fc_pct: float = 20.0) -> dict:
    """Start vs end free responses of a session (TW-F18)."""
    start = [p for p in paths if io.load_run(p).tags.get("role") == "bookend_start"]
    end = [p for p in paths if io.load_run(p).tags.get("role") == "bookend_end"]
    if not start or not end:
        return {"summary": {"status": "not_identifiable",
                            "reason": "need runs tagged role=bookend_start and role=bookend_end"}}
    a = identify.identify_free(start, params, mass_kg)["summary"]
    b = identify.identify_free(end, params, mass_kg)["summary"]
    out = {"start_runs": [Path(p).name for p in start], "end_runs": [Path(p).name for p in end],
           "start": a, "end": b, "changes": {}, "flags": []}
    for key, tol in (("fn_Hz", tol_fn_pct), ("zeta_viscous", tol_zeta_pct), ("Fc_N", tol_fc_pct),
                     ("zeta_logdec", tol_zeta_pct)):
        va, vb = a.get(key), b.get(key)
        if isinstance(va, float) and isinstance(vb, float) and va:
            pct = 100.0 * (vb - va) / va
            out["changes"][f"{key}_change_pct"] = pct
            if abs(pct) > tol:
                out["flags"].append(f"{key} changed {pct:+.1f} % (tolerance {tol:g} %)")
    out["status"] = "drift" if out["flags"] else "ok"
    return {"summary": out}


def _row(cfg, method, fn, zeta, evidence, limitations) -> dict:
    return {"configuration": cfg, "method": method,
            "omega_n_rad_s": 2 * math.pi * fn if isinstance(fn, (int, float)) else (NI if fn is None and zeta is None else None),
            "fn_Hz": fn, "zeta": zeta if zeta is not None else NI, "evidence": evidence, "limitations": limitations}


def _fmt(v) -> str:
    if v is None:
        return "-"
    if isinstance(v, (float, np.floating)):
        return f"{v:.4g}"
    return str(v)
