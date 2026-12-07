"""Pack the rig runs, the parameter set and the Python twin's results into
src/data/data.js for the web digital twin (OMTP-WEBTWIN-REQ W-B2, W-D1, W-D4, W-D5).

    py -3.14 build/pack_data.py                       # every rig run in data/runs
    py -3.14 build/pack_data.py --select session=S4   # only runs tagged session=S4 (repeatable)
    py -3.14 build/pack_data.py --runs-dir data/reference/2026-12-05_06_commissioning/runs   # another folder

Arrays are resampled onto a uniform time grid (1 kHz for step runs, which are used for
identification; 500 Hz for sweeps, display only) and stored as delta-encoded integers in
micrometres. Every run keeps its provenance (file, created time, kind, tags, sensor mode,
firmware version, CPI, phase delay). Presets come from host/params/<set>.json with their
sources; nothing identified is typed into the JavaScript by hand.

Team-side only: the grader never runs this.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
TWIN_WEB = HERE.parent  # OMTP Digital Twin/
CODE = TWIN_WEB.parent  # OMTP Code/
HOST = CODE / "host"
sys.path.insert(0, str(HOST))

from omtp.config import FirmwareConfig  # noqa: E402
from omtp.twin import compare, identify, io  # noqa: E402
from omtp.twin.blocks import parse_level  # noqa: E402
from omtp.twin.params import ParamSet  # noqa: E402
from omtp.twin.replay import simulate_run  # noqa: E402
from omtp.twin.runs import find_table, sensor_mode_of  # noqa: E402
from omtp.twin.sensors import mouse_delay_s  # noqa: E402
from omtp.twin.validate import validation_table  # noqa: E402

RUNS = CODE / "data" / "runs"
OUT = TWIN_WEB / "src" / "data" / "data.js"
LEVELS = ["M0", "M1", "M2", "M3"]
CFG_KEYS = ["FW_VERSION", "PROTOCOL_VERSION", "MICROSTEPS", "MOTOR_MM_PER_REV", "MOUSE_CPI", "SAMPLE_RATE_HZ",
            "PHASE_DELAY_S", "PC_MOUSE_PHASE_DELAY_S", "TRAVEL_LIMIT_MM", "STEP_MAX_ACCEL_MM_S2", "HOME_OFFSET_MM"]


def delta_um(x_mm: np.ndarray) -> list[int]:
    q = np.rint(np.asarray(x_mm, dtype=float) * 1000.0).astype(np.int64)
    return [int(q[0])] + np.diff(q).astype(int).tolist()


def jsonable(v):
    if isinstance(v, dict):
        return {str(k): jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    if isinstance(v, (np.floating, float)):
        f = float(v)
        return None if not math.isfinite(f) else round(f, 9)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, np.bool_):
        return bool(v)
    if isinstance(v, np.ndarray):
        return jsonable(v.tolist())
    return v


def select(paths: list[Path], filters: list[str]) -> list[Path]:
    if not filters:
        return paths
    out = []
    for p in paths:
        lr = io.load_run(p)
        for f in filters:
            k, _, v = f.partition("=")
            if lr.tags.get(k) == v:
                out.append(p)
                break
    return out


def session_of(lr, path: Path) -> str:
    s = lr.tags.get("session")
    if s:
        return s
    return "2026-12-05" if "_20261205_" in path.name else "untagged"


def pack_run(path: Path, params: ParamSet) -> tuple[dict, dict]:
    lr = io.load_run(path)
    run = lr.run
    t = np.asarray(run.t, dtype=float)
    t = t - t[0]
    fs = 1000.0 if lr.kind != "sweep" else 500.0
    n = int(math.floor(t[-1] * fs)) + 1
    tu = np.arange(n) / fs
    xcmd = np.interp(tu, t, run.xcmd)
    x = np.interp(tu, t, run.x)
    cfg = lr.config if lr.config is not None else FirmwareConfig.defaults()
    mode, _ = sensor_mode_of(lr)
    items = cfg.as_items()
    entry = {
        "id": path.stem,
        "file": path.name,
        "created": lr.results.get("created") or _created(path),
        "kind": lr.kind,
        "session": session_of(lr, path),
        "tags": lr.tags,
        "params": {k: v for k, v in lr.params.items() if k not in ("run_by",)},
        "sensor_mode": mode,
        "cfg": {k: items.get(k) for k in CFG_KEYS if k in items},
        "cpi": float(cfg.mouse_cpi),
        "phase_delay_s": mouse_delay_s(cfg, mode),
        "fs_hz": fs,
        "n": n,
        "units": "t [s] uniform from 0 at fs_hz; xcmd and x in micrometres, delta-encoded integers",
        "resampled_from": f"{len(t)} samples, median dt {np.median(np.diff(t)) * 1e3:.3f} ms",
        "notes": [n.replace("�", "²") for n in lr.notes],
        "xcmd": delta_um(xcmd),
        "x": delta_um(x),
    }
    if lr.kind == "sweep":
        tab = find_table(path)
        if tab is not None:
            from omtp.export import load_table_csv

            meta, rows = load_table_csv(tab)
            t0 = float(run.t[0])

            def fl(r, k):
                try:
                    return float(r[k])
                except (KeyError, TypeError, ValueError):
                    return None

            entry["table_file"] = tab.name
            entry["sweep_table"] = [{
                "f": fl(r, "f_hz"), "amp_mm": fl(r, "amp_mm"), "ratio": fl(r, "ratio"),
                "phase_raw_deg": fl(r, "phase_raw_deg"), "phase_corr_deg": fl(r, "phase_corrected_deg"),
                "settled": (fl(r, "settled") or 0) > 0.5 or str(r.get("settled", "")).strip() in ("True", "true"),
                "t_meas_start": (fl(r, "t_meas_start_s") or t0) - t0, "t_meas_end": (fl(r, "t_meas_end_s") or t0) - t0,
            } for r in rows]
    # Python twin results for the ladder (W-D4) and the replay R^2 reference (W-T6)
    py = {"levels": {}}
    for name in LEVELS:
        spec = parse_level(name)
        try:
            s = simulate_run(lr, params, spec)
        except Exception as exc:  # noqa: BLE001 - report, keep packing
            py["levels"][name] = {"status": "error", "reason": str(exc)}
            continue
        tm = compare.time_metrics(run.t, run.x, s["x"])
        rm = compare.response_metrics(lr.kind, run.t, run.xcmd, run.x, s["x"], lr.params, s["plant"].m_total)
        py["levels"][name] = {"time": tm, "response": rm, "x0_mm": s["x0_mm"], "solver": s["result"].solver,
                              "substeps": s["result"].substeps, "warnings": s["warnings"]}
    return entry, py


def _created(path: Path) -> str:
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("# created="):
                return line.split("=", 1)[1].strip()
            if not line.startswith("#"):
                break
    return ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--select", action="append", default=[], help="tag filter key=value (repeatable; any matches)")
    ap.add_argument("--params", default="omtp_nominal", help="parameter set in host/params (default omtp_nominal)")
    ap.add_argument("--runs-dir", default=str(RUNS), help="folder of run CSVs (default data/runs; relative paths are from OMTP Code/)")
    a = ap.parse_args(argv)

    params = ParamSet.load(a.params)
    runs_dir = Path(a.runs_dir)
    if not runs_dir.is_absolute():
        runs_dir = (CODE / runs_dir) if (CODE / runs_dir).exists() else runs_dir.resolve()
    paths = sorted(p for p in runs_dir.glob("omtp_*.csv") if "_table_" not in p.name)
    paths = select(paths, a.select)
    if not paths:
        print(f"no runs to pack in {runs_dir}" + (f" matching {a.select}" if a.select else "") +
              ": src/data/data.js left unchanged (older runs: data/reference/*/runs, use --runs-dir)", file=sys.stderr)
        return 2
    runs, python = [], {}
    for p in paths:
        print("packing", p.name, flush=True)
        e, py = pack_run(p, params)
        runs.append(e)
        python[e["id"]] = py

    # identification summaries and the validation table from the Python twin (W-D5, W-D8)
    steps = [p for p in paths if io.load_run(p).kind == "step"]
    s4 = [p for p in steps if io.load_run(p).tags.get("session") == "S4"] or steps
    sweeps = [p for p in paths if io.load_run(p).kind == "sweep"]
    ident = {"step_S4": identify.identify_step(s4, params), "free_S4": identify.identify_free(s4, params)}
    if sweeps:
        try:
            ident["frf"] = identify.identify_frf(sweeps, mass_kg=params.plant("nominal").m_total)
        except io.TwinError as exc:
            ident["frf"] = {"summary": {"status": "not_identifiable", "reason": exc.message}}
    tagged = [p for p in paths if io.load_run(p).tags.get("session")]
    with tempfile.TemporaryDirectory() as td:
        vt = validation_table(tagged, params, out_dir=Path(td))["summary"]["rows"]

    cfg = FirmwareConfig.defaults().as_items()
    pset_path = ParamSet.resolve_path(a.params)
    data = {
        "schema": "omtp.webtwin.data/1",
        "packed": dt.datetime.now().isoformat(timespec="seconds"),
        "packed_by": "build/pack_data.py",
        "runs_dir": str(runs_dir.relative_to(CODE)) if runs_dir.is_relative_to(CODE) else str(runs_dir),
        "firmware_config": cfg,
        "firmware_config_source": "firmware/OMTP_Firmware/config.h (via host/omtp/config.py FirmwareConfig.defaults())",
        "param_set": params.data,
        "param_set_file": "host/params/" + pset_path.name,
        "param_set_sha256": hashlib.sha256(pset_path.read_bytes()).hexdigest(),
        "runs": runs,
        "python": {"replay": python, "identify": ident, "validation_table": vt,
                   "note": "precomputed by the Python twin (host/omtp/twin) with the parameter set above; "
                           "replay metrics over the whole run, x0 = mean of the pre-trigger window"},
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(jsonable(data), separators=(",", ":"), ensure_ascii=False)
    OUT.write_text("/* generated by build/pack_data.py - do not edit */\n"
                   "window.OMTP = window.OMTP || {};\nwindow.OMTP.data = " + text + ";\n", encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size / 1e6:.2f} MB, {len(runs)} runs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
