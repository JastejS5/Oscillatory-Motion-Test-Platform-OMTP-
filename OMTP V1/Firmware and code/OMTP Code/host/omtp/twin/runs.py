"""Reading what the twin needs from a recorded run: configuration (cfg.*,
TW-G4), sensor mode, host bias correction, initial state (TW-F1) and the
sweep segments (TW-D4; reconstructed from the state column for older runs).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..config import FirmwareConfig
from ..export import LoadedRun, load_table_csv
from ..protocol import MotionState

STATE_STEADY = int(MotionState.SINE_STEADY)


def config_of(lr: LoadedRun) -> FirmwareConfig:
    """The firmware configuration recorded in the run (cfg.* lines), else config.h."""
    return lr.config if lr.config is not None else FirmwareConfig.defaults()


def sensor_mode_of(lr: LoadedRun, override: str | None = None) -> tuple[str, str | None]:
    """('esp' | 'pc' | 'tof', warning or None)."""
    if override:
        return override, None
    m = lr.params.get("sensor_mode") or lr.tags.get("sensor_mode")
    if m in ("esp", "pc", "tof"):
        return m, None
    return "esp", "the run does not record its sensor mode: assuming the mouse on the ESP32 (give --sensor-mode)"


def host_bias_of(lr: LoadedRun) -> float:
    v = lr.params.get("mouse_bias")
    if v not in (None, ""):
        try:
            return float(v)
        except ValueError:
            pass
    for n in lr.notes:
        m = re.search(r"beta = ([+-]?[\d.]+) %", n)
        if m:
            return float(m.group(1)) / 100.0
    return 0.0


def move_start_index(xcmd: np.ndarray, tol_mm: float = 1e-3) -> int:
    moved = np.nonzero(np.abs(xcmd - xcmd[0]) > tol_mm)[0]
    return int(moved[0]) if len(moved) else len(xcmd)


def initial_state(t, x, xcmd, pre_s: float = 0.5) -> tuple[float, float, tuple[float, float]]:
    """x0 = mean of x in the pre-trigger window (before the wall first moves, at most
    pre_s long), v0 = 0 (TW-F1). Returns (x0_mm, v0_mm_s, window)."""
    i = move_start_index(np.asarray(xcmd))
    if i <= 1:
        return float(x[0]), 0.0, (float(t[0]), float(t[0]))
    j0 = int(np.searchsorted(t, t[i - 1] - pre_s))
    seg = x[j0:i]
    return float(np.mean(seg)), 0.0, (float(t[j0]), float(t[i - 1]))


def pre_window_motion(t, x, window) -> float:
    """Peak-to-peak of x in the pre-trigger window [mm] (the cart should be at rest)."""
    m = (np.asarray(t) >= window[0]) & (np.asarray(t) <= window[1])
    return float(np.ptp(np.asarray(x)[m])) if m.sum() > 1 else 0.0


@dataclass
class Segment:
    f_hz: float
    amp_mm: float | None
    t_meas_start: float
    t_meas_end: float
    t_start: float | None = None
    t_settled: float | None = None
    settled: bool | None = None
    n_cycles: int | None = None
    measured: dict | None = None  # the table's own measurement, if any


def find_table(run_path: str | Path, kind: str = "sweep") -> Path | None:
    """The table CSV whose run_csv names this run (same folder)."""
    run_path = Path(run_path)
    for p in sorted(run_path.parent.glob(f"omtp_{kind}_table_*.csv")):
        try:
            meta, _ = load_table_csv(p)
        except (OSError, ValueError):
            continue
        ref = meta.get("run_csv", "")
        if ref and Path(ref).name == run_path.name:
            return p
    return None


def sweep_segments(lr: LoadedRun, table_path: str | Path | None = None) -> tuple[list[Segment], str]:
    """Each sweep point's measurement window. From the segment table (TW-D4) when
    available, otherwise reconstructed from the state column: the last
    max(3, ceil(2 f)) cycles of each SINE_STEADY stretch (settled unknown)."""
    table_path = table_path or (find_table(lr.path) if lr.path else None)
    if table_path:
        _, rows = load_table_csv(table_path)
        segs = []
        for r in rows:
            if r.get("t_meas_start_s") is None:
                continue
            segs.append(Segment(
                f_hz=float(r["f_hz"]), amp_mm=r.get("amp_mm"),
                t_meas_start=float(r["t_meas_start_s"]), t_meas_end=float(r["t_meas_end_s"]),
                t_start=r.get("t_start_s"), t_settled=r.get("t_settled_s"),
                settled=None if r.get("settled") is None else bool(int(r["settled"])),
                n_cycles=int(r["n_cycles"]) if r.get("n_cycles") is not None else None,
                measured={k: r.get(k) for k in ("ratio", "ratio_db", "phase_raw_deg", "phase_corrected_deg")},
            ))
        if segs:
            return segs, f"segment table {Path(table_path).name}"
    run = lr.run
    f_list = [float(f) for f in str(lr.params.get("f_list", "")).split(",") if f.strip()]
    if not f_list and lr.params.get("f_hz"):
        f_list = [float(lr.params["f_hz"])]
    steady = run.state == STATE_STEADY
    edges = np.flatnonzero(np.diff(np.concatenate(([0], steady.astype(int), [0]))))
    stretches = list(zip(edges[::2], edges[1::2]))
    segs = []
    for (i0, i1), f in zip(stretches, f_list):
        t0, t1 = float(run.t[i0]), float(run.t[i1 - 1])
        n = max(3, math.ceil(2.0 * f))
        avail = int(math.floor((t1 - t0) * f))
        n = max(1, min(n, avail))
        segs.append(Segment(f_hz=f, amp_mm=None, t_meas_start=t1 - n / f, t_meas_end=t1, n_cycles=n))
    note = "reconstructed from the state column (no segment table: settled unknown)"
    if len(stretches) != len(f_list):
        note += f"; {len(stretches)} steady stretches for {len(f_list)} frequencies"
    return segs, note
