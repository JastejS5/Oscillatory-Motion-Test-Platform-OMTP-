"""Replay (OMTP-TWIN-REQ TW-F1, TW-M2): recorded runs -> the same x_cmd through
one or more model levels -> one output folder with all levels side by side,
the metrics and the ablation table.

    data/twin/<job_id>/manifest.json, <run>__twin.csv, metrics.json, frf.csv, figures/
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from .. import filters
from . import compare, io, sensors
from .blocks import ModelSpec
from .params import ParamSet
from .plant import simulate, torque_check
from .runs import config_of, host_bias_of, initial_state, pre_window_motion, sensor_mode_of, sweep_segments


def simulate_run(lr, params: ParamSet, spec: ModelSpec, solver="auto", substeps=None, compare_to="corrected",
                 x0_mode="pre", config=None, sensor_mode=None, seed: int = 1, fc_override: float | None = None) -> dict:
    """One run through one level. Returns arrays and info (no files).
    fc_override: Coulomb friction [N] instead of the set's Fc_N (the UI's friction slider)."""
    run = lr.run
    t, xcmd = run.t, run.xcmd
    cfg = config_of(lr)
    mode, warn = sensor_mode_of(lr, sensor_mode)
    plant_cfg = params.config_from_tags(lr.tags) if config is None else (
        params.data["configs"][config] if isinstance(config, str) else config)
    plant = params.plant(plant_cfg, basis=spec.basis, hidden_mass=spec.has("hidden_mass"),
                         cubic=spec.has("cubic"))
    if fc_override is not None:
        from dataclasses import replace as _replace

        ratio = plant.Fs / plant.Fc if plant.Fc > 0 else params.get("Fs_over_Fc")
        plant = _replace(plant, Fc=float(fc_override), Fs=float(fc_override) * ratio)
    meas = run.x if compare_to == "corrected" or not lr.has_raw else run.x_raw
    if x0_mode == "pre":
        x0, v0, pre = initial_state(t, meas, xcmd)
    elif x0_mode == "equilibrium":
        x0, v0, pre = plant.G0 * float(xcmd[0]), 0.0, (float(t[0]), float(t[0]))
    else:
        x0, v0, pre = float(x0_mode), 0.0, (float(t[0]), float(t[0]))
    f_extra = 0.0
    res = simulate(t, xcmd, plant, spec, x0, v0, solver=solver, substeps=substeps, f_extra_hz=f_extra)
    x_out, sinfo = res.x_mm, {}
    if spec.has("tof"):
        x_out, sinfo = sensors.tof(t, res.x_mm, cfg, seed=seed)
    elif spec.sensor_on:
        x_out, sinfo = sensors.mouse(t, res.x_mm, spec, cfg, mode, params.sensor(), host_bias_of(lr),
                                     compare=compare_to)
    out = {"plant": plant, "result": res, "x": x_out, "sensor": sinfo, "sensor_mode": mode,
           "x0_mm": x0, "pre_window_s": pre, "warnings": [warn] if warn else []}
    moving = pre_window_motion(t, meas, pre) if x0_mode == "pre" else 0.0
    if moving > max(0.1, 3 * 25.4 / cfg.mouse_cpi):
        out["warnings"].append(f"the cart was moving before the wall started (peak-to-peak {moving:.2f} mm in the "
                               "pre-trigger window): the model starts at rest, so the start of the residual "
                               "includes that motion")
    if spec.has("torque"):
        out["torque"] = torque_check(t, xcmd, res.x_mm, plant, params.actuator(), cfg.motor_mm_per_rev)
    return out


def replay(
    run_paths: list,
    params: ParamSet,
    levels: list[ModelSpec],
    out_dir: str | Path | None = None,
    solver: str = "auto",
    substeps: int | None = None,
    compare_to: str = "corrected",
    x0_mode: str = "pre",
    config: str | None = None,
    sensor_mode: str | None = None,
    window: tuple[float, float] | None = None,
    instruments: dict | None = None,
    include_unsettled: bool = False,
    figures: bool = False,
    progress=None,
) -> dict:
    """Returns an envelope-ready dict (summary, outputs, warnings, provenance, job_id)."""
    progress = progress or (lambda *_: None)
    run_paths = [Path(p) for p in run_paths]
    job_id, folder = io.new_job("replay", out_dir, ",".join(p.name for p in run_paths))
    warnings: list[str] = []
    per_run = []
    frf_rows_all = []
    used_solver, used_sub = set(), set()
    for k, path in enumerate(run_paths):
        progress(f"replay {k + 1}/{len(run_paths)}: {path.name}")
        lr = io.load_run(path)
        run = lr.run
        if len(run) < 10:
            warnings.append(f"{path.name}: too short, skipped")
            continue
        t, xcmd = run.t, run.xcmd
        meas = run.x if compare_to == "corrected" or not lr.has_raw else run.x_raw
        if compare_to == "raw" and not lr.has_raw:
            warnings.append(f"{path.name}: no x_raw_mm column; compared with x_mm")
        cols = {"t_s": t, "xcmd_mm": xcmd, "x_meas_mm": run.x}
        if lr.has_raw:
            cols["x_raw_mm"] = run.x_raw
        entry = {"run": path.name, "path": str(path), "kind": lr.kind, "tags": lr.tags, "levels": {}}
        sims, delay_levels = {}, set()
        delay_s = None
        mass = None
        for spec in levels:
            try:
                s = simulate_run(lr, params, spec, solver, substeps, compare_to, x0_mode, config, sensor_mode)
            except (ValueError, KeyError) as exc:
                raise io.TwinError("MODEL_ERROR", f"{path.name} / {spec.name}: {exc}", exit_code=io.EXIT_NUMERIC)
            for w in s["warnings"]:
                if w not in warnings:
                    warnings.append(f"{path.name}: {w}")
            res, lab = s["result"], spec.label
            used_solver.add(res.solver)
            used_sub.add(res.substeps)
            mass = s["plant"].m_total
            delay_s = sensors.mouse_delay_s(config_of(lr), s["sensor_mode"])
            sims[lab] = s["x"]
            if spec.has("delay"):
                delay_levels.add(lab)
            cols[f"x_{lab}_mm"] = s["x"]
            cols[f"res_{lab}_mm"] = s["x"] - meas
            cols[f"v_{lab}_mm_s"] = res.v_mm_s
            cols[f"a_true_{lab}_mm_s2"] = res.a_mm_s2
            if spec.friction_mode != "none":
                cols[f"stuck_{lab}"] = res.stuck
            m = {
                "level": spec.name,
                "blocks": spec.switches(),
                "solver": res.solver,
                "substeps": res.substeps,
                "x0_mm": s["x0_mm"],
                "pre_window_s": list(s["pre_window_s"]),
                "derived": s["plant"].derived(),
                "sensor": s["sensor"],
                "time": compare.time_metrics(t, meas, s["x"], window),
                "response": compare.response_metrics(lr.kind, t, xcmd, meas, s["x"], lr.params, mass),
            }
            if "torque" in s:
                tq = dict(s["torque"])
                margin = tq.pop("margin", None)
                if margin is not None:
                    cols["torque_margin"] = np.minimum(margin, 1e3)
                m["torque"] = tq
            entry["levels"][lab] = m
        if lr.kind in ("sweep", "sine"):
            segs, note = sweep_segments(lr)
            entry["segments"] = note
            pts = compare.frf_points(t, xcmd, meas, sims, segs, delay_s or 0.0, delay_levels)
            entry["frf_metrics"] = compare.frf_metrics(pts, list(sims), include_unsettled)
            for p in pts:
                frf_rows_all.append({"run": path.name, **p})
        if instruments:
            dt = float(np.median(np.diff(t)))
            best = list(entry["levels"])[-1]
            a_true = cols[f"a_true_{best}_mm_s2"]
            cols["a_meas_fd_mm_s2"] = sensors.measured_accel(t, run.x, instruments.get("diff", "savgol"),
                                                             int(instruments.get("window", 21)))
            av = sensors.virtual_accelerometer(t, a_true, float(instruments.get("fa_hz", 100.0)),
                                               float(instruments.get("zeta_a", 0.7)),
                                               "exact" if solver != "rk4" else "rk4")
            cols["a_virtual_mm_s2"] = av
            spec_f = instruments.get("filter")
            if spec_f:
                y, fmeta = filters.apply(av, 1.0 / dt, spec_f)
                cols["a_filtered_mm_s2"] = y
                entry["filter"] = fmeta
            entry["accel_noise_floor_mm_s2"] = sensors.accel_noise_floor_mm_s2(config_of(lr), t)
        meta = {"twin.schema": io.SCHEMA, "twin.job_id": job_id, "twin.params": params.name,
                "twin.params_sha256": params.hash(), "twin.levels": ",".join(s.name for s in levels),
                "twin.compare": compare_to, "twin.x0_mode": x0_mode, "run.path": str(path), "run.kind": lr.kind}
        meta.update({f"tag.{k}": v for k, v in lr.tags.items()})
        meta.update({f"cfg.{k}": v for k, v in config_of(lr).as_items().items()})
        csv_path = io.write_twin_csv(folder / f"{path.stem}__twin.csv", cols, meta)
        entry["twin_csv"] = str(csv_path)
        per_run.append(entry)
    table = compare.ablation_rows(per_run)
    metrics = {"runs": per_run, "ablation": table}
    outputs = {"folder": str(folder), "metrics": str(io.write_json(folder / "metrics.json", metrics))}
    if frf_rows_all:
        outputs["frf"] = str(_write_rows(folder / "frf.csv", frf_rows_all))
    prov = io.provenance([str(p) for p in run_paths], params, levels, ",".join(sorted(used_solver)),
                         max(used_sub) if used_sub else None, command="replay")
    io.write_json(folder / "manifest.json", {"job_id": job_id, **prov, "options": {
        "compare": compare_to, "x0_mode": x0_mode, "config": config, "window_s": window,
        "instruments": instruments, "include_unsettled": include_unsettled}})
    outputs["manifest"] = str(folder / "manifest.json")
    if figures:
        from . import figures as figs

        outputs["figures"] = figs.replay_figures(folder, per_run, frf_rows_all)
    summary = {"runs": len(per_run), "levels": [s.name for s in levels], "ablation": table}
    return {"job_id": job_id, "summary": summary, "outputs": outputs, "warnings": warnings, "provenance": prov}


def _write_rows(path: Path, rows: list[dict]) -> Path:
    import csv

    keys: list[str] = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if v is None or (isinstance(v, float) and math.isnan(v)) else v)
                        for k, v in r.items()})
    return path
