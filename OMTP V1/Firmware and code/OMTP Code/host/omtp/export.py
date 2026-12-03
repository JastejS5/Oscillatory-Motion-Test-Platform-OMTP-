"""CSV export/import of recorded runs (Requirements Sec. 9).

File layout (plain CSV, opens in Excel / pandas / MATLAB):

    # OMTP run export
    # created=2026-11-27T14:03:00
    # kind=step
    # param.A_mm=0.0
    # cfg.MOTOR_MM_PER_REV=40.0          <- configuration in effect (FW-16 values)
    # result.zeta=0.0512                 <- analysis summary (if any)
    t_s,t_rel_s,xcmd_mm,x_mm,enabled,state,flags,seq
    ...

Lines starting with '#' are metadata; `load_run_csv` reads both back.
"""

from __future__ import annotations

import csv
import datetime as _dt
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .buffer import Run
from .config import FirmwareConfig

HEADER = ["t_s", "t_rel_s", "xcmd_mm", "x_mm", "enabled", "state", "flags", "seq"]


def _fmt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        if math.isnan(v):
            return "nan"
        return f"{v:.8g}"
    return str(v).replace("\n", " ")


def default_filename(kind: str, directory: Path) -> Path:
    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    return directory / f"omtp_{kind}_{stamp}.csv"


def save_run_csv(
    path: str | Path,
    run: Run,
    kind: str,
    config: FirmwareConfig | None,
    params: dict | None = None,
    results: dict | None = None,
    notes: list[str] | None = None,
) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        fh.write("# OMTP run export\n")
        fh.write(f"# created={_dt.datetime.now().isoformat(timespec='seconds')}\n")
        fh.write(f"# kind={kind}\n")
        for k, v in (params or {}).items():
            fh.write(f"# param.{k}={_fmt(v)}\n")
        if config is not None:
            for k, v in config.as_items().items():
                fh.write(f"# cfg.{k}={v}\n")
        for k, v in (results or {}).items():
            fh.write(f"# result.{k}={_fmt(v)}\n")
        for n in notes or []:
            fh.write(f"# note={_fmt(n)}\n")
        w = csv.writer(fh)
        w.writerow(HEADER)
        t0 = run.t[0] if len(run) else 0.0
        for i in range(len(run)):
            w.writerow(
                [
                    f"{run.t[i]:.6f}",
                    f"{run.t[i] - t0:.6f}",
                    f"{run.xcmd[i]:.4f}",
                    f"{run.x[i]:.4f}",
                    int(run.en[i]),
                    int(run.state[i]),
                    int(run.flags[i]),
                    int(run.seq[i]),
                ]
            )
    return path


def save_table_csv(path: str | Path, header: list[str], rows: list[list], meta: dict | None = None) -> Path:
    """Generic table (e.g. sweep / Bode results) with '#' metadata lines."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        fh.write("# OMTP table export\n")
        for k, v in (meta or {}).items():
            fh.write(f"# {k}={_fmt(v)}\n")
        w = csv.writer(fh)
        w.writerow(header)
        for r in rows:
            w.writerow([_fmt(v) for v in r])
    return path


@dataclass
class LoadedRun:
    run: Run
    kind: str = ""
    params: dict[str, str] = field(default_factory=dict)
    config: FirmwareConfig | None = None
    results: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def load_run_csv(path: str | Path) -> LoadedRun:
    path = Path(path)
    meta_cfg: dict[str, str] = {}
    out = LoadedRun(run=Run.empty())
    rows: list[list[float]] = []
    with path.open("r", encoding="utf-8") as fh:
        header = None
        for line in fh:
            line = line.rstrip("\n")
            if line.startswith("#"):
                body = line[1:].strip()
                if "=" not in body:
                    continue
                k, v = body.split("=", 1)
                if k == "kind":
                    out.kind = v
                elif k.startswith("param."):
                    out.params[k[6:]] = v
                elif k.startswith("cfg."):
                    meta_cfg[k[4:]] = v
                elif k.startswith("result."):
                    out.results[k[7:]] = v
                elif k == "note":
                    out.notes.append(v)
                continue
            if header is None:
                header = next(csv.reader([line]))
                continue
            if line.strip():
                rows.append([float(v) for v in next(csv.reader([line]))])
    if header is None:
        raise ValueError(f"{path} is not an OMTP run export")
    idx = {name: i for i, name in enumerate(header)}
    arr = np.asarray(rows, dtype=float).reshape(-1, len(header))
    col = lambda name: arr[:, idx[name]] if name in idx else np.zeros(len(arr))  # noqa: E731
    out.run = Run(
        seq=col("seq").astype(np.int64),
        t=col("t_s"),
        xcmd=col("xcmd_mm"),
        x=col("x_mm"),
        en=col("enabled").astype(np.int8),
        state=col("state").astype(np.int8),
        flags=col("flags").astype(np.int64),
    )
    if meta_cfg:
        out.config = FirmwareConfig.from_items(meta_cfg)
    return out
