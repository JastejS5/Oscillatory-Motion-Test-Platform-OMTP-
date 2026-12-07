"""Predict (OMTP-TWIN-REQ TW-F2, TW-F3): an omtp_cli action string -> the
firmware-identical wall trajectory from the device emulator (run in fast,
simulated time with the parameter set's physics) -> the chosen model level
-> a simulated run CSV in the real run format, tagged source=twin, re-analysed
with the same analysis functions as a real run (TW-G3).

Free responses (TW-F3):
  free x0=MM [v0=MM_S] [duration=10]           initial-condition free response
  free method=step_tail a=0 b=20 speed= accel= the decay after a fast wall step,
                                               cut where the wall stops
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from ..analysis import analyze_chirp, analyze_free_response, analyze_sine, analyze_step_response
from ..buffer import Run
from ..config import FirmwareConfig
from ..experiments import SWEEP_TABLE_HEADER
from ..export import save_run_csv, save_table_csv
from ..plan import parse_plan, run_action
from ..protocol import MotionState
from . import io, sensors
from .blocks import ModelSpec
from .params import ParamSet
from .plant import simulate
from .runs import initial_state


def _model_x(t, xcmd, plant, spec, params, cfg, sensor_mode, seed, x0=None, v0=0.0):
    if x0 is None:
        x0, v0, _ = initial_state(t, np.zeros_like(t), xcmd)  # the emulator starts at rest at 0
    res = simulate(t, xcmd, plant, spec, x0, v0)
    x = res.x_mm
    if spec.has("tof"):
        x, _ = sensors.tof(t, x, cfg, seed=seed)
    elif spec.sensor_on:
        x, _ = sensors.mouse(t, x, spec, cfg, sensor_mode, params.sensor(), 0.0, compare="raw")
    return x, res


def _make_run(t, xcmd, x, state=None, en=None) -> Run:
    n = len(t)
    return Run(seq=np.arange(n, dtype=np.int64), t=np.asarray(t, float), xcmd=np.asarray(xcmd, float),
               x=np.asarray(x, float), en=np.ones(n, np.int8) if en is None else en,
               state=np.full(n, int(MotionState.IDLE), np.int8) if state is None else state,
               flags=np.zeros(n, np.int64))


def _analyse(kind, run: Run, params: dict, emu_rec, mass, delay_s):
    """(summary, warnings, table_rows) on the simulated signal."""
    t, xcmd, x = run.t, run.xcmd, run.x
    if kind == "step":
        r = analyze_step_response(t, x, xcmd, float(params["A_mm"]), float(params["B_mm"]), mass,
                                  damping=params.get("damping", "decrement") or "decrement")
        return r.summary(), list(r.warnings), None
    if kind == "sine":
        er = emu_rec.result
        m = (t >= er.t0 - 1e-9) & (t <= er.t1 + 1e-9)
        r = analyze_sine(t[m], xcmd[m], x[m], er.f, delay_s, n_cycles=er.n_cycles)
        return r.summary(), [], None
    if kind == "sweep":
        rows = []
        for row in emu_rec.table or []:
            m = (t >= row["t_meas_start_s"] - 1e-9) & (t <= row["t_meas_end_s"] + 1e-9)
            r = analyze_sine(t[m], xcmd[m], x[m], row["f_hz"], delay_s, n_cycles=int(row["n_cycles"]))
            rows.append([row["f_hz"], row["amp_mm"], r.ratio, r.ratio_db, r.phase_raw_deg, r.phase_deg, None,
                         row["t_start_s"], row["t_settled_s"], r.t0, r.t1, row["settled"], r.n_cycles,
                         100.0 * r.distortion])
        summary = {"points measured": len(rows)}
        if rows:
            best = max(rows, key=lambda r: r[2])
            summary.update({"peak X/Xin": best[2], "peak X/Xin [dB]": best[3], "f at peak [Hz]": best[0]})
        return summary, [], (SWEEP_TABLE_HEADER, rows)
    if kind == "ramp":
        r = analyze_chirp(t, xcmd, x, run.state, delay_s)
        return r.summary(), list(r.notes), (r.HEADER, r.rows())
    if kind == "free":
        r = analyze_free_response(t, x, mass, float(params.get("threshold_mm", 0.2) or 0.2))
        return r.summary(), list(r.warnings), None
    return {}, [], None


def predict(
    action: str,
    params: ParamSet,
    spec: ModelSpec,
    tags: dict | None = None,
    config: str | None = None,
    out_dir: str | Path | None = None,
    sensor_mode: str = "esp",
    seed: int = 1,
    save: bool = True,
    progress=None,
) -> dict:
    progress = progress or (lambda *_: None)
    tags = dict(tags or {})
    plant_cfg = config if config is not None else params.config_from_tags(tags)
    plant = params.plant(plant_cfg, basis=spec.basis, hidden_mass=spec.has("hidden_mass"), cubic=spec.has("cubic"))
    job_id, folder = io.new_job("predict", out_dir, f"{action}|{params.hash()}|{spec.name}") if save else (None, None)
    cfg = FirmwareConfig.defaults()
    delay_s = sensors.mouse_delay_s(cfg, sensor_mode) if spec.has("delay") else 0.0
    plan = parse_plan(action)
    produced = []
    warnings: list[str] = []
    meta_params = {"twin_params": params.name, "twin_params_sha256": params.hash(), "twin_level": spec.name,
                   "twin_action": action, "sensor_mode": sensor_mode}
    tags_out = {**tags, "source": "twin"}

    def emit(kind, run, params_rec, emu_rec=None):
        try:
            summary, warns, table = _analyse(kind, run, params_rec, emu_rec, plant.m_total, delay_s)
        except ValueError as exc:  # the run is still written; its analysis is not possible (TW-G8)
            summary, warns, table = {"status": "not_identifiable", "reason": str(exc)}, [str(exc)], None
        rec = {"kind": kind, "summary": summary, "warnings": warns, "samples": len(run)}
        if save:
            stamp = f"{len(produced) + 1:02d}"
            path = folder / f"omtp_{kind}_twin_{job_id}_{stamp}.csv"
            save_run_csv(path, run, kind, cfg, {**params_rec, **meta_params}, summary,
                         [f"Predicted by the digital twin: parameter set {params.name}, level {spec.name}."] + warns,
                         tags_out)
            rec["path"] = str(path)
            if table is not None:
                header, rows = table
                tpath = folder / f"omtp_{kind}_table_twin_{job_id}_{stamp}.csv"
                meta = {**params_rec, **meta_params, "run_csv": str(path)}
                meta.update({f"tag.{k}": v for k, v in tags_out.items()})
                save_table_csv(tpath, header, rows, meta)
                rec["table_path"] = str(tpath)
        produced.append(rec)

    emu_actions = []
    for name, pos, kw, text in plan:
        if name == "free" and ("x0" in kw or "v0" in kw or kw.get("method") != "step_tail"):
            x0 = float(kw.get("x0", kw.get("pluck", 5.0)))
            v0 = float(kw.get("v0", 0.0))
            dur = float(kw.get("duration", 10.0))
            t = np.arange(0.0, dur, 1.0 / cfg.sample_rate_hz)
            xcmd = np.zeros_like(t)
            x, _ = _model_x(t, xcmd, plant, spec, params, cfg, sensor_mode, seed, x0=x0, v0=v0)
            emit("free", _make_run(t, xcmd, x), {"x0_mm": x0, "v0_mm_s": v0, "mass_kg": plant.m_total,
                                                 "threshold_mm": kw.get("threshold", 0.2), "method": "initial_condition"})
        else:
            emu_actions.append((name, pos, kw, text))
    if emu_actions:
        from ..rig import Rig, RigError

        rig = Rig("SIMULATOR", sensor="esp", save=False, log=None, use_settings=False,
                  sim_physics=params.to_physics(plant_cfg), tags=tags)
        try:
            rig.connect()
            rig.enable(True)
            rig.zero_motor()
            rig.zero_sensor()
            for name, pos, kw, text in emu_actions:
                progress(f"emulating: {text}")
                step_tail = name == "free" and kw.get("method") == "step_tail"
                n0 = len(rig.records)
                if step_tail:
                    a, b = float(kw.get("a", 0.0)), float(kw.get("b", 20.0))
                    rig.step(a, b, kw.get("speed"), kw.get("accel"), float(kw.get("record", 7.0)))
                elif name in ("tag",):
                    run_action(rig, name, pos, kw, lambda *_: None)
                    tags_out.update({k: v for k, v in rig.tags.items()})
                    continue
                else:
                    run_action(rig, name, pos, kw, lambda *_: None)
                for er in rig.records[n0:]:
                    run = er.run
                    if run is None or not len(run):
                        continue
                    x, _ = _model_x(run.t, run.xcmd, plant, spec, params, cfg, sensor_mode, seed)
                    sim_run = Run(seq=run.seq, t=run.t, xcmd=run.xcmd, x=x, en=run.en, state=run.state,
                                  flags=run.flags)
                    p = dict(er.params)
                    if step_tail:
                        moved = np.nonzero(np.abs(run.xcmd - run.xcmd[-1]) > 1e-3)[0]
                        i0 = int(moved[-1]) + 1 if len(moved) else 0
                        sim_run = Run(*(getattr(sim_run, c)[i0:] for c in
                                        ("seq", "t", "xcmd", "x", "en", "state", "flags")))
                        p = {**p, "method": "step_tail", "threshold_mm": kw.get("threshold", 0.2),
                             "mass_kg": plant.m_total}
                        emit("free", sim_run, p)
                    else:
                        emit(er.kind, sim_run, p, er)
        except RigError as exc:
            raise io.TwinError("EMULATOR_REFUSED", f"the emulator refused '{action}': {exc}",
                               "check the action string (omtp_cli.py --help)", io.EXIT_INPUT) from exc
        finally:
            rig.close()
    prov = io.provenance([], params, [spec], "auto", None, seed, command="predict")
    outputs = {}
    if save:
        outputs = {"folder": str(folder), "runs": [r.get("path") for r in produced],
                   "tables": [r["table_path"] for r in produced if r.get("table_path")]}
        io.write_json(folder / "manifest.json", {"job_id": job_id, **prov, "action": action, "tags": tags_out,
                                                  "config": plant_cfg, "sensor_mode": sensor_mode})
        outputs["manifest"] = str(folder / "manifest.json")
    summary = {"action": action, "level": spec.name, "params": params.name,
               "derived": plant.derived(), "records": produced}
    return {"job_id": job_id, "summary": summary, "outputs": outputs, "warnings": warnings, "provenance": prov}
