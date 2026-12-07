"""Report figures in one style (OMTP-TWIN-REQ TW-F19): PNG at 300 dpi and SVG.

matplotlib (Agg backend) is imported only here, so `import omtp.twin` keeps
working with numpy and scipy alone (TW-G2).

  overlay_residual   measured and model displacement, residual below (time)
  bode               model curves with measured points (settled filled, unsettled hollow)
  ablation_bars      RMS residual (and FRF errors) per model level
  mass_regression    1/wn^2 against the known mass, with the fit
  splane             pole locations
  virtual_sensors    true, differentiated, accelerometer and filtered acceleration
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np

# colours: measured = ink, model levels in a fixed order (colour-blind safe)
INK = "#1f1f1f"
LEVEL_COLOURS = ["#257de0", "#f47230", "#00a37a", "#8a4fd8", "#c23b6e", "#7a7a00"]
GRID = "#d9d9d9"


def _plt():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 9, "axes.titlesize": 10, "axes.labelsize": 9,
        "legend.fontsize": 8, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
        "axes.spines.top": False, "axes.spines.right": False, "lines.linewidth": 1.3,
        "savefig.bbox": "tight", "figure.dpi": 100,
    })
    return plt


def _save(fig, folder: Path, name: str) -> list[str]:
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for ext, kw in (("png", {"dpi": 300}), ("svg", {})):
        p = folder / f"{name}.{ext}"
        fig.savefig(p, **kw)
        out.append(str(p))
    import matplotlib.pyplot as plt

    plt.close(fig)
    return out


def overlay_residual(t, meas, sims: dict, folder: Path, name: str, title: str = "") -> list[str]:
    plt = _plt()
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.0, 4.6), sharex=True, gridspec_kw={"height_ratios": [2.2, 1]})
    a1.plot(t, meas, color=INK, lw=1.0, label="measured")
    for i, (lab, x) in enumerate(sims.items()):
        c = LEVEL_COLOURS[i % len(LEVEL_COLOURS)]
        a1.plot(t, x, color=c, lw=1.0, ls="--", label=lab)
        a2.plot(t, np.asarray(x) - np.asarray(meas), color=c, lw=0.9, label=lab)
    a1.set_ylabel("cart x [mm]")
    a2.set_ylabel("model - measured [mm]")
    a2.set_xlabel("time from the start of the record [s]")
    a1.legend(ncol=min(len(sims) + 1, 5), loc="upper right", frameon=False)
    if title:
        a1.set_title(title)
    return _save(fig, folder, name)


def bode(points: list[dict], folder: Path, name: str, model_curves: dict | None = None, labels: list[str] | None = None,
         title: str = "") -> list[str]:
    """points: frf rows (f_Hz, meas_gain_dB, meas_phase_corrected_deg, settled, <lab>_gain_dB, ...)."""
    plt = _plt()
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(6.4, 5.0), sharex=True)
    f = np.array([p["f_Hz"] for p in points])
    settled = np.array([p.get("settled") is not False for p in points])
    g = np.array([p["meas_gain_dB"] for p in points])
    ph = np.array([p["meas_phase_corrected_deg"] for p in points])
    for ax, y in ((a1, g), (a2, ph)):
        ax.plot(f[settled], y[settled], "o", color=INK, ms=4, label="measured (settled)")
        if (~settled).any():
            ax.plot(f[~settled], y[~settled], "o", mfc="none", color=INK, ms=4, label="measured (unsettled)")
    for i, (lab, cur) in enumerate((model_curves or {}).items()):
        c = LEVEL_COLOURS[i % len(LEVEL_COLOURS)]
        a1.plot(cur["f_Hz"], cur["gain_dB"], color=c, label=lab)
        a2.plot(cur["f_Hz"], cur["phase_deg"], color=c, label=lab)
    for i, lab in enumerate(labels or []):
        c = LEVEL_COLOURS[(i + len(model_curves or {})) % len(LEVEL_COLOURS)]
        gl = [p.get(f"{lab}_gain_dB") for p in points]
        pl = [p.get(f"{lab}_phase_deg") for p in points]
        a1.plot(f, gl, "s", color=c, ms=3, mfc="none", label=f"{lab} (simulated points)")
        a2.plot(f, pl, "s", color=c, ms=3, mfc="none")
    a1.set_ylabel("|X/Xw| [dB]")
    a2.set_ylabel("phase [deg]")
    a2.set_xlabel("frequency [Hz]")
    a1.legend(loc="best", frameon=False)
    if title:
        a1.set_title(title)
    return _save(fig, folder, name)


def ablation_bars(rows: list[dict], folder: Path, name: str = "ablation") -> list[str]:
    plt = _plt()
    levels = list(dict.fromkeys(r["level"] for r in rows))
    runs = list(dict.fromkeys(r["run"] for r in rows))
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    w = 0.8 / max(len(runs), 1)
    for j, run in enumerate(runs):
        vals = [next((r["rms_residual_mm"] for r in rows if r["run"] == run and r["level"] == L), np.nan) for L in levels]
        ax.bar(np.arange(len(levels)) + j * w - 0.4 + w / 2, vals, w, label=run[-28:],
               color=LEVEL_COLOURS[j % len(LEVEL_COLOURS)])
    ax.set_xticks(np.arange(len(levels)), levels)
    ax.set_ylabel("RMS residual [mm]")
    ax.set_title("Model ladder: what each block explains")
    if len(runs) <= 6:
        ax.legend(frameon=False, fontsize=7)
    return _save(fig, folder, name)


def mass_regression(result: dict, folder: Path, name: str = "mass_scaling") -> list[str]:
    plt = _plt()
    reg, s = result["regression"], result["summary"]
    x, y = np.array(reg["m_known_kg"]), np.array(reg["inv_wn2_s2"])
    fig, ax = plt.subplots(figsize=(5.0, 3.4))
    ax.plot(x, y, "o", color=INK, label="runs")
    xx = np.linspace(min(x.min(), -s["m_hidden_kg"]) * 1.05 if s["m_hidden_kg"] > 0 else x.min() * 0.95, x.max() * 1.05, 50)
    ax.plot(xx, s["intercept_s2"] + s["slope_s2_per_kg"] * xx, color=LEVEL_COLOURS[0],
            label=f"k = {s['k_N_m']:.1f} N/m, m_hidden = {1e3 * s['m_hidden_kg']:.1f} g")
    ax.set_xlabel("known moving mass [kg]")
    ax.set_ylabel("1/wn^2 [s^2]")
    ax.legend(frameon=False)
    return _save(fig, folder, name)


def splane(poles_by_label: dict, folder: Path, name: str = "s_plane") -> list[str]:
    plt = _plt()
    fig, ax = plt.subplots(figsize=(4.2, 4.0))
    for i, (lab, poles) in enumerate(poles_by_label.items()):
        re = [p["re_rad_s"] for p in poles]
        im = [p["im_rad_s"] for p in poles]
        ax.plot(re, im, "x", ms=8, mew=2, color=LEVEL_COLOURS[i % len(LEVEL_COLOURS)], label=lab)
    ax.axvline(0, color=INK, lw=0.8)
    ax.axhline(0, color=INK, lw=0.8)
    ax.set_xlabel("Re(s) [rad/s]")
    ax.set_ylabel("Im(s) [rad/s]")
    ax.legend(frameon=False)
    return _save(fig, folder, name)


def virtual_sensors(t, series: dict, folder: Path, name: str = "virtual_sensors") -> list[str]:
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.0, 3.2))
    for i, (lab, y) in enumerate(series.items()):
        ax.plot(t, y, lw=0.9, color=INK if i == 0 else LEVEL_COLOURS[(i - 1) % len(LEVEL_COLOURS)], label=lab)
    ax.set_xlabel("time [s]")
    ax.set_ylabel("acceleration [mm/s^2]")
    ax.legend(frameon=False, ncol=2)
    return _save(fig, folder, name)


# ----------------------------------------------------------------------
def _read_twin_csv(path: Path) -> dict:
    cols: dict[str, list] = {}
    with path.open("r", encoding="utf-8") as fh:
        rows = (line for line in fh if not line.startswith("#"))
        rd = csv.reader(rows)
        header = next(rd)
        for h in header:
            cols[h] = []
        for r in rd:
            for h, v in zip(header, r):
                cols[h].append(float(v) if v not in ("",) else np.nan)
    return {k: np.array(v) for k, v in cols.items()}


def replay_figures(folder: Path, per_run: list[dict], frf_rows: list[dict]) -> list[str]:
    folder = Path(folder)
    figs = folder / "figures"
    out = []
    for run in per_run:
        data = _read_twin_csv(Path(run["twin_csv"]))
        sims = {run["levels"][lab]["level"]: data[f"x_{lab}_mm"] for lab in run["levels"]}
        stem = Path(run["run"]).stem
        trel = data["t_s"] - data["t_s"][0]
        out += overlay_residual(trel, data["x_meas_mm"], sims, figs, f"{stem}__overlay", run["run"])
        if "a_virtual_mm_s2" in data:
            ser = {"measured (differentiated)": data["a_meas_fd_mm_s2"]}
            best = list(run["levels"])[-1]
            ser["true (model)"] = data[f"a_true_{best}_mm_s2"]
            ser["virtual accelerometer"] = data["a_virtual_mm_s2"]
            if "a_filtered_mm_s2" in data:
                ser["filtered"] = data["a_filtered_mm_s2"]
            out += virtual_sensors(trel, ser, figs, f"{stem}__accel")
    if frf_rows:
        for run in {r["run"] for r in frf_rows}:
            pts = [r for r in frf_rows if r["run"] == run]
            labels = [k[: -len("_gain_dB")] for k in pts[0] if k.endswith("_gain_dB") and not k.startswith("meas")]
            out += bode(pts, figs, f"{Path(run).stem}__bode", labels=labels, title=run)
    abl = json.loads((folder / "metrics.json").read_text(encoding="utf-8"))["ablation"]
    if abl:
        out += ablation_bars(abl, figs)
    return out


def figures_for_job(folder: str | Path) -> list[str]:
    """Regenerate the figures of a replay job folder from its files."""
    folder = Path(folder)
    metrics = json.loads((folder / "metrics.json").read_text(encoding="utf-8"))
    frf_rows = []
    frf = folder / "frf.csv"
    if frf.exists():
        with frf.open("r", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                row = {}
                for k, v in r.items():
                    if k == "run":
                        row[k] = v
                    elif k == "settled":
                        row[k] = None if v == "" else v == "True"
                    else:
                        try:
                            row[k] = float(v)
                        except ValueError:
                            row[k] = v
                frf_rows.append(row)
    return replay_figures(folder, metrics["runs"], frf_rows)
