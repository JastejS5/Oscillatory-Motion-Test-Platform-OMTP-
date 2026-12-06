"""Twin outputs (OMTP-TWIN-REQ §7.2, §8.1): job folders, manifest, twin CSV,
JSON result envelopes, run selection (globs and tag filters, TW-A4).
"""

from __future__ import annotations

import csv
import datetime as _dt
import glob
import hashlib
import json
import math
import platform
import re
from pathlib import Path

import numpy as np

from .. import __version__
from ..export import LoadedRun, load_run_csv
from ..provenance import git_info, sha256_file

SCHEMA = "omtp.twin/1"
HOST_DIR = Path(__file__).resolve().parents[2]
RUNS_DIR = HOST_DIR.parent / "data" / "runs"
TWIN_DIR = HOST_DIR.parent / "data" / "twin"

# exit codes (TW-A3)
EXIT_OK, EXIT_USAGE, EXIT_INPUT, EXIT_NUMERIC, EXIT_PREFLIGHT, EXIT_RIG = 0, 1, 2, 3, 4, 5


class TwinError(Exception):
    """An error with a code for the JSON envelope (TW-A2) and an exit code (TW-A3)."""

    def __init__(self, code: str, message: str, hint: str = "", exit_code: int = EXIT_INPUT):
        super().__init__(message)
        self.code, self.message, self.hint, self.exit_code = code, message, hint, exit_code


def jsonable(v):
    """JSON-safe values: numpy scalars/arrays, NaN/inf -> None, Paths -> str."""
    if isinstance(v, dict):
        return {str(k): jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    if isinstance(v, np.ndarray):
        return jsonable(v.tolist())
    if isinstance(v, (np.floating, np.integer, np.bool_)):
        v = v.item()
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if isinstance(v, Path):
        return str(v)
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    return str(v)


def provenance(inputs: list[str] | None = None, params=None, levels=None, solver: str | None = None,
               substeps: int | None = None, seed: int | None = None, command: str = "") -> dict:
    """TW-G6: inputs with SHA-256, parameter set name and hash, model blocks, solver
    and step, versions, git commit, time created, seed."""
    import scipy

    g = git_info()
    out = {
        "schema": SCHEMA,
        "command": command,
        "created": _dt.datetime.now().isoformat(timespec="seconds"),
        "host_version": __version__,
        "git_commit": g["git_commit"],
        "git_dirty": g["git_dirty"],
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "inputs": [{"path": str(p), "sha256": sha256_file(p)} for p in (inputs or [])],
    }
    if params is not None:
        out["params"] = {"name": params.name, "sha256": params.hash(),
                         "path": str(params.path) if params.path else None}
    if levels is not None:
        out["levels"] = {s.name: s.switches() for s in levels}
    if solver is not None:
        out["solver"] = solver
    if substeps is not None:
        out["substeps_per_sample"] = substeps
    if seed is not None:
        out["seed"] = seed
    return out


def envelope(command: str, summary=None, outputs=None, warnings=None, prov=None, job_id=None) -> dict:
    return jsonable({
        "ok": True,
        "schema": SCHEMA,
        "command": command,
        "version": __version__,
        "job_id": job_id,
        "outputs": outputs or {},
        "summary": summary or {},
        "warnings": warnings or [],
        "provenance": prov or {},
    })


def error_envelope(command: str, err: TwinError) -> dict:
    return {"ok": False, "schema": SCHEMA, "command": command, "version": __version__,
            "error": {"code": err.code, "message": err.message, "hint": err.hint}}


def new_job(command: str, base: Path | None = None, key: str = "") -> tuple[str, Path]:
    """data/twin/<command>_<time>_<hash>/ (a fresh folder)."""
    base = Path(base) if base else TWIN_DIR
    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    h = hashlib.sha256(f"{command}|{key}|{stamp}".encode()).hexdigest()[:6]
    job_id = f"{command}_{stamp}_{h}"
    folder = base / job_id
    i = 2
    while folder.exists():
        folder = base / f"{job_id}_{i}"
        i += 1
    folder.mkdir(parents=True)
    return folder.name, folder


def write_json(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(jsonable(data), fh, indent=1)
        fh.write("\n")
    return path


def write_twin_csv(path: Path, columns: dict[str, np.ndarray], meta: dict) -> Path:
    """'#' metadata lines (as run CSVs), then the columns in the given order."""
    path.parent.mkdir(parents=True, exist_ok=True)
    names = list(columns)
    n = len(next(iter(columns.values())))
    with path.open("w", newline="", encoding="utf-8") as fh:
        fh.write("# OMTP twin output\n")
        for k, v in meta.items():
            fh.write(f"# {k}={'' if v is None else str(v).replace(chr(10), ' ')}\n")
        w = csv.writer(fh)
        w.writerow(names)
        cols = [np.asarray(columns[k]) for k in names]
        for i in range(n):
            row = []
            for c in cols:
                v = c[i]
                if c.dtype == bool:
                    row.append(int(v))
                elif isinstance(v, (float, np.floating)):
                    row.append("" if math.isnan(v) else f"{v:.6g}")
                else:
                    row.append(v)
            w.writerow(row)
    return path


# ----------------------------------------------------------------------
#  Run selection (TW-A4)
# ----------------------------------------------------------------------
def _tag_match(lr: LoadedRun, filters: dict) -> bool:
    for k, v in filters.items():
        have = lr.tags.get(k, lr.params.get(k))
        if have is None or str(have) != str(v):
            return False
    return True


def split_selectors(text: str) -> list[str]:
    """'sweep:*,step:session=S1,config=x' -> ['sweep:*', 'step:session=S1,config=x']: a comma
    starts a new selector when the next part begins with 'kind:'; otherwise it continues
    the previous selector's tag filter. ';' always separates."""
    import re

    out: list[str] = []
    for chunk in text.split(";"):
        for part in chunk.split(","):
            part = part.strip()
            if not part:
                continue
            if out and not re.match(r"^[A-Za-z_*]+:", part) and "=" in part and ":" in out[-1]:
                out[-1] += "," + part
            else:
                out.append(part)
    return out


def select_runs(specs: list[str], runs_dir: Path | None = None, kinds: tuple[str, ...] | None = None) -> list[Path]:
    """Resolve file paths, globs and selectors 'kind:key=val,key=val' ('kind:*' = all of a
    kind; kind may be '*') against data/runs/. Duplicates removed, order kept."""
    runs_dir = Path(runs_dir) if runs_dir else RUNS_DIR
    out: list[Path] = []
    for spec in specs:
        spec = spec.strip()
        if not spec:
            continue
        m = None
        sm = re.match(r"^([A-Za-z_]{2,}|\*):(.*)$", spec)  # 'kind:filters' (not a drive letter 'C:')
        if sm and not Path(spec).exists():
            m = (sm.group(1), sm.group(2))
        if m:
            kind, flt = m
            filters = {}
            if flt and flt != "*":
                for part in flt.split(","):
                    if "=" not in part:
                        raise TwinError("BAD_SELECTOR", f"selector {spec!r}: expected key=value pairs",
                                        "e.g. free:session=S1,config=nominal_nodamper", 1)
                    k, v = part.split("=", 1)
                    filters[k.strip()] = v.strip()
            found = []
            for p in sorted(runs_dir.glob("omtp_*.csv")):
                if "_table_" in p.name:
                    continue
                try:
                    lr = load_run_csv(p)
                except (ValueError, OSError):
                    continue
                if (kind == "*" or lr.kind == kind) and _tag_match(lr, filters):
                    found.append(p)
            if not found:
                raise TwinError("INPUT_NOT_FOUND", f"no run matches {spec!r} in {runs_dir}",
                                "check the tags with: omtp_twin.py runs")
            out.extend(found)
            continue
        matches = [Path(p) for p in sorted(glob.glob(spec))]
        if not matches and not any(ch in spec for ch in "*?["):
            cand = runs_dir / spec
            matches = [cand] if cand.exists() else []
        if not matches:
            raise TwinError("INPUT_NOT_FOUND", f"no file matches {spec!r}",
                            f"give a path, a glob, or a selector kind:key=value (runs are in {runs_dir})")
        out.extend(matches)
    seen, uniq = set(), []
    for p in out:
        r = p.resolve()
        if r not in seen:
            seen.add(r)
            uniq.append(p)
    if kinds:
        uniq = [p for p in uniq if load_run(p).kind in kinds]
        if not uniq:
            raise TwinError("INPUT_NOT_FOUND", f"none of the selected runs is of kind {', '.join(kinds)}")
    return uniq


def load_run(path) -> LoadedRun:
    try:
        return load_run_csv(path)
    except (OSError, ValueError) as exc:
        raise TwinError("INPUT_NOT_FOUND", f"cannot read {path}: {exc}") from exc
