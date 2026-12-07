"""Parameter sets (OMTP-TWIN-REQ §7.1): load, save, validate, derive totals,
provenance and uncertainty.

A parameter set lives in host/params/<name>.json:

    {"name": ..., "schema": "omtp.twin.params/1", "created": ...,
     "configs": {"nominal": {"added_mass_g": 0}, "damper_on": {"damper": "1+1"}},
     "params": {
        "m_cart_kg":   {"value": 0.600, "sigma": 0.001, "source": "scale"},
        "m_hidden_kg": {"value": 0.021, "sigma": 0.004, "source": "identified",
                        "method": "mass_scaling", "runs": [...], "bench": 0.015},
        "k1_N_m": ..., "k2_N_m": ..., "c_N_s_m": ..., "Fc_N": ...,
        "Fs_over_Fc": ..., "k3_N_m3": ..., "cart_travel_limit_mm": ...,
        "damper":   {"off": {"c_N_s_m": 0, "mass_g": 0}, "1+1": {...}},
        "sensor":   {"delay_s": "from_run_cfg", "cpi": "from_run_cfg", "mouse_bias": 0.0, "poll_s": 0.001},
        "actuator": {"m_wall_kg": 0.25, "pullout_torque_Nm_vs_rpm": [[0, 3.0], [300, 2.6]]}},
     "notes": ...}

Every scalar parameter carries a `source` (scale, bench, datasheet, identified,
assumed, manual); identified ones name their `method` and `runs`. An optional
`bench` value is what the M0 level uses ("bench values only"); M1+ use `value`.
"""

from __future__ import annotations

import copy
import datetime as _dt
import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path

SCHEMA = "omtp.twin.params/1"
PARAMS_DIR = Path(__file__).resolve().parents[2] / "params"
SOURCES = ("scale", "bench", "datasheet", "identified", "assumed", "manual", "emulator")

# scalar parameters: key -> (default or None if required, must be > 0)
SCALARS = {
    "m_cart_kg": (None, True),
    "m_hidden_kg": (0.0, False),
    "k1_N_m": (None, True),
    "k2_N_m": (None, False),
    "c_N_s_m": (0.0, False),
    "Fc_N": (0.0, False),
    "Fs_over_Fc": (1.0, False),
    "k3_N_m3": (0.0, False),
    "cart_travel_limit_mm": (0.0, False),  # 0: use the firmware's TRAVEL_LIMIT_MM
}
DAMPERS_DEFAULT = {"off": {"c_N_s_m": 0.0, "mass_g": 0.0}}
SENSOR_DEFAULT = {"delay_s": "from_run_cfg", "cpi": "from_run_cfg", "mouse_bias": 0.0, "poll_s": 0.001}
ACTUATOR_DEFAULT = {"m_wall_kg": 0.0, "pullout_torque_Nm_vs_rpm": []}


class ParamError(ValueError):
    pass


@dataclass
class Plant:
    """Resolved SI parameters of one configuration (what the solvers use)."""

    m_total: float  # kg
    k1: float  # N/m
    k2: float
    c: float  # N s/m (incl. damper)
    Fc: float  # N
    Fs: float  # N (static friction limit)
    k3: float  # N/m^3
    m_parts: dict  # kg: cart, added, damper, hidden
    damper: str = "off"

    @property
    def k(self) -> float:
        return self.k1 + self.k2

    @property
    def wn(self) -> float:
        return math.sqrt(self.k / self.m_total)

    @property
    def zeta(self) -> float:
        return self.c / (2.0 * math.sqrt(self.k * self.m_total))

    @property
    def G0(self) -> float:
        return self.k1 / self.k

    def derived(self) -> dict:
        wn, z = self.wn, self.zeta
        out = {
            "m_total_kg": self.m_total,
            "k_N_m": self.k,
            "G0": self.G0,
            "wn_rad_s": wn,
            "fn_Hz": wn / (2 * math.pi),
            "zeta": z,
            "c_cr_N_s_m": 2.0 * math.sqrt(self.k * self.m_total),
            "wd_rad_s": wn * math.sqrt(1 - z * z) if z < 1 else None,
            "Fc_N": self.Fc,
            "dead_band_mm": 1e3 * self.Fs / self.k if self.k > 0 else None,
        }
        out.update({f"m_{k}_kg": v for k, v in self.m_parts.items()})
        return out

    def model(self):
        """The existing analysis.model.OscillatorModel with these values (Fs = Fc)."""
        from ..analysis.model import OscillatorModel

        return OscillatorModel(self.m_total, self.k1, self.k2, self.c, self.Fc)


class ParamSet:
    def __init__(self, data: dict, path: Path | None = None):
        self.data = data
        self.path = path
        self.data.setdefault("schema", SCHEMA)
        self.data.setdefault("configs", {})
        self.data.setdefault("params", {})
        p = self.data["params"]
        p.setdefault("damper", copy.deepcopy(DAMPERS_DEFAULT))
        p.setdefault("sensor", copy.deepcopy(SENSOR_DEFAULT))
        p.setdefault("actuator", copy.deepcopy(ACTUATOR_DEFAULT))

    # ------------------------------------------------------------------
    @property
    def name(self) -> str:
        return self.data.get("name", "")

    @property
    def params(self) -> dict:
        return self.data["params"]

    @staticmethod
    def resolve_path(name_or_path: str | Path) -> Path:
        p = Path(name_or_path)
        if p.suffix == ".json" and p.exists():
            return p
        cand = PARAMS_DIR / f"{name_or_path}.json"
        if cand.exists():
            return cand
        if p.exists():
            return p
        raise ParamError(f"parameter set '{name_or_path}' not found (looked in {PARAMS_DIR})")

    @classmethod
    def load(cls, name_or_path: str | Path) -> "ParamSet":
        path = cls.resolve_path(name_or_path)
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        if data.get("schema", SCHEMA) != SCHEMA:
            raise ParamError(f"{path}: schema {data.get('schema')!r} is not {SCHEMA}")
        ps = cls(data, path)
        errs = ps.validate()
        if errs:
            raise ParamError(f"{path}: " + "; ".join(errs))
        return ps

    @classmethod
    def template(cls, name: str) -> "ParamSet":
        """A new set with placeholder values marked 'assumed' (fill them in)."""
        return cls({
            "name": name,
            "schema": SCHEMA,
            "created": _now(),
            "configs": {"nominal": {"added_mass_g": 0, "damper": "off"}},
            "params": {
                "m_cart_kg": {"value": 0.5, "source": "assumed"},
                "m_hidden_kg": {"value": 0.0, "source": "assumed"},
                "k1_N_m": {"value": 320.0, "source": "assumed"},
                "k2_N_m": {"value": 300.0, "source": "assumed"},
                "c_N_s_m": {"value": 0.0, "source": "assumed"},
                "Fc_N": {"value": 0.0, "source": "assumed"},
                "Fs_over_Fc": {"value": 1.0, "source": "assumed"},
                "k3_N_m3": {"value": 0.0, "source": "assumed"},
            },
            "notes": "Template: replace the assumed values (params set ... --source ...).",
        })

    @classmethod
    def from_emulator(cls, phys, name: str = "emulator") -> "ParamSet":
        """The device emulator's physics as a parameter set (tests, dry runs)."""
        src = {"source": "emulator"}
        return cls({
            "name": name,
            "schema": SCHEMA,
            "created": _now(),
            "configs": {"nominal": {"added_mass_g": 0, "damper": "off"}},
            "params": {
                "m_cart_kg": {"value": phys.m, **src},
                "m_hidden_kg": {"value": 0.0, **src},
                "k1_N_m": {"value": phys.k1, **src},
                "k2_N_m": {"value": phys.k2, **src},
                "c_N_s_m": {"value": phys.c, **src},
                "Fc_N": {"value": phys.fc, **src},
                "Fs_over_Fc": {"value": 1.0, **src},
                "k3_N_m3": {"value": 0.0, **src},
                "sensor": {"delay_s": phys.sensor_delay_s, "cpi": "from_run_cfg",
                           "mouse_bias": getattr(phys, "mouse_bias", 0.0), "poll_s": 0.001},
            },
            "notes": "Copied from the device emulator (omtp/simulator.py RigPhysics).",
        })

    def save(self, path: str | Path | None = None) -> Path:
        path = Path(path) if path else (self.path or PARAMS_DIR / f"{self.name}.json")
        errs = self.validate()
        if errs:
            raise ParamError("; ".join(errs))
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as fh:
            json.dump(self.data, fh, indent=2)
            fh.write("\n")
        self.path = path
        return path

    # ------------------------------------------------------------------
    def validate(self) -> list[str]:
        errs = []
        if not self.name:
            errs.append("missing name")
        p = self.params
        for key, (default, positive) in SCALARS.items():
            e = p.get(key)
            if e is None:
                if default is None:
                    errs.append(f"missing {key}")
                continue
            if not isinstance(e, dict) or "value" not in e:
                errs.append(f"{key} must be an object with a 'value'")
                continue
            try:
                v = float(e["value"])
            except (TypeError, ValueError):
                errs.append(f"{key}: value is not a number")
                continue
            if math.isnan(v) or (positive and v <= 0) or (not positive and v < 0 and key != "k3_N_m3"):
                errs.append(f"{key}: {v} out of range")
            if e.get("source", "assumed") not in SOURCES:
                errs.append(f"{key}: unknown source {e.get('source')!r} ({', '.join(SOURCES)})")
        for cname, cfg in self.data.get("configs", {}).items():
            d = cfg.get("damper", "off")
            if d not in p["damper"]:
                errs.append(f"config {cname}: damper {d!r} not defined in params.damper")
        return errs

    def hash(self) -> str:
        """SHA-256 of the configs and parameters (not the name or dates)."""
        body = json.dumps({"configs": self.data.get("configs"), "params": self.params}, sort_keys=True)
        return hashlib.sha256(body.encode("utf-8")).hexdigest()

    def get(self, key: str, basis: str = "value") -> float:
        e = self.params.get(key)
        if e is None:
            default = SCALARS.get(key, (None,))[0]
            if default is None:
                raise ParamError(f"parameter {key} missing")
            return float(default)
        if basis == "bench" and e.get("bench") is not None:
            return float(e["bench"])
        return float(e["value"])

    def entry(self, key: str) -> dict:
        return dict(self.params.get(key, {"value": SCALARS.get(key, (None,))[0], "source": "default"}))

    def set(self, key: str, value: float, source: str = "manual", sigma: float | None = None,
            method: str | None = None, runs: list[str] | None = None, bench: float | None = None) -> None:
        if key not in SCALARS:
            raise ParamError(f"unknown parameter {key} ({', '.join(SCALARS)})")
        if source not in SOURCES:
            raise ParamError(f"unknown source {source!r} ({', '.join(SOURCES)})")
        e = {"value": float(value), "source": source}
        old = self.params.get(key, {})
        if bench is not None:
            e["bench"] = float(bench)
        elif "bench" in old:
            e["bench"] = old["bench"]
        if sigma is not None:
            e["sigma"] = float(sigma)
        if method:
            e["method"] = method
        if runs:
            e["runs"] = [Path(r).name for r in runs]
        self.params[key] = e
        self.data["modified"] = _now()

    # ------------------------------------------------------------------
    def config_from_tags(self, tags: dict | None) -> dict:
        """{added_mass_g, damper} from run tags (or a named config in the tags)."""
        tags = tags or {}
        cfg = dict(self.data.get("configs", {}).get(tags.get("config", ""), {}))
        if tags.get("added_mass_g") not in (None, ""):
            cfg["added_mass_g"] = float(tags["added_mass_g"])
        if tags.get("damper") not in (None, ""):
            cfg["damper"] = tags["damper"]
        if tags.get("damper_mass_g") not in (None, ""):
            cfg["damper_mass_g"] = float(tags["damper_mass_g"])
        return cfg

    def plant(self, config: str | dict | None = None, basis: str = "value", hidden_mass: bool = True,
              friction: bool = True, cubic: bool = True) -> Plant:
        if isinstance(config, str):
            if config not in self.data.get("configs", {}):
                raise ParamError(f"configuration {config!r} not in the parameter set "
                                 f"({', '.join(self.data.get('configs', {})) or 'none defined'})")
            config = self.data["configs"][config]
        config = config or {}
        damper = config.get("damper", "off") or "off"
        dampers = self.params["damper"]
        if damper not in dampers:
            raise ParamError(f"damper {damper!r} not defined (known: {', '.join(dampers)})")
        dpar = dampers[damper]
        damper_mass = float(config.get("damper_mass_g", dpar.get("mass_g", 0.0))) * 1e-3
        parts = {
            "cart": self.get("m_cart_kg", basis),
            "added": float(config.get("added_mass_g", 0.0)) * 1e-3,
            "damper": damper_mass,
            "hidden": self.get("m_hidden_kg", basis) if hidden_mass else 0.0,
        }
        m = sum(parts.values())
        if m <= 0:
            raise ParamError("total moving mass is not positive")
        Fc = self.get("Fc_N", basis) if friction else 0.0
        return Plant(
            m_total=m,
            k1=self.get("k1_N_m", basis),
            k2=self.get("k2_N_m", basis),
            c=self.get("c_N_s_m", basis) + float(dpar.get("c_N_s_m", 0.0)),
            Fc=Fc,
            Fs=Fc * self.get("Fs_over_Fc", basis),
            k3=self.get("k3_N_m3", basis) if cubic else 0.0,
            m_parts=parts,
            damper=damper,
        )

    def sensor(self) -> dict:
        return dict(self.params.get("sensor", SENSOR_DEFAULT))

    def actuator(self) -> dict:
        return dict(self.params.get("actuator", ACTUATOR_DEFAULT))

    def to_physics(self, config=None):
        """A RigPhysics for the device emulator (sim_load, predict)."""
        from ..simulator import RigPhysics

        from ..config import FirmwareConfig

        pl = self.plant(config)
        s = self.sensor()
        delay = s.get("delay_s")
        if not isinstance(delay, (int, float)):  # 'from_run_cfg': the configured mouse delay (config.h)
            delay = FirmwareConfig.defaults().phase_delay_s
        return RigPhysics(m=pl.m_total, k1=pl.k1, k2=pl.k2, c=pl.c, fc=pl.Fc, sensor_delay_s=float(delay),
                          mouse_bias=0.0)

    def show(self) -> dict:
        out = {"name": self.name, "schema": SCHEMA, "hash_sha256": self.hash(),
               "path": str(self.path) if self.path else None, "created": self.data.get("created"),
               "configs": self.data.get("configs", {}), "params": self.params, "notes": self.data.get("notes")}
        derived = {}
        for cname in list(self.data.get("configs", {})) or [None]:
            try:
                derived[cname or "default"] = self.plant(cname).derived()
            except ParamError as exc:
                derived[cname or "default"] = {"error": str(exc)}
        out["derived"] = derived
        return out


def list_sets() -> list[str]:
    return sorted(p.stem for p in PARAMS_DIR.glob("*.json"))


def _now() -> str:
    return _dt.datetime.now().isoformat(timespec="seconds")
