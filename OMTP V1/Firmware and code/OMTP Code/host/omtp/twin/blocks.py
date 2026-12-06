"""Switchable model blocks and the model ladder M0-M3 (OMTP-TWIN-REQ §5.1, TW-M1).

A level is a named preset of block switches; any block can be added or removed
individually for ablation:  "M1+delay", "M2-friction", "M3+cubic", "M1+quant+delay".

Blocks
  plant      friction      Coulomb friction with stiction (TW-M4 'coulomb')
             smooth        Fc tanh(v / vs) instead (TW-M4 'smooth', solver comparison)
             hidden_mass   include m_hidden (TW-M5)
             cubic         cubic spring k3 x^3 (TW-M6)
  actuator   torque        wall force / torque-margin check (TW-M9)
  sensor     delay         sensor delay PHASE_DELAY_S / PC_MOUSE_PHASE_DELAY_S (TW-M13)
             quant         quantisation to 25.4 / MOUSE_CPI (TW-M14)
             poll          mouse polling, sample and hold (TW-M14)
             bias          mouse direction bias (TW-M15)
             tof           VL6180X time-of-flight sensor instead of the mouse (TW-M16)
  instrument accel         virtual accelerometer (TW-M19)

Parameters: M0 uses each parameter's `bench` value (bench values only), M1+ the
identified `value` (see params.py).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

BLOCKS = ("friction", "smooth", "hidden_mass", "cubic", "torque", "delay", "quant", "poll", "bias", "tof", "accel")
SENSOR_BLOCKS = ("delay", "quant", "poll", "bias", "tof")

LEVELS = {
    "M0": {"basis": "bench", "on": {"hidden_mass"}},
    "M1": {"basis": "value", "on": {"hidden_mass"}},
    "M2": {"basis": "value", "on": {"hidden_mass", "friction"}},
    "M3": {"basis": "value", "on": {"hidden_mass", "friction", "delay", "quant", "poll", "bias", "torque"}},
}


@dataclass(frozen=True)
class ModelSpec:
    name: str
    basis: str = "value"
    on: frozenset = field(default_factory=frozenset)

    def has(self, block: str) -> bool:
        return block in self.on

    @property
    def friction_mode(self) -> str:
        if self.has("smooth"):
            return "smooth"
        return "coulomb" if self.has("friction") else "none"

    @property
    def sensor_on(self) -> bool:
        return any(self.has(b) for b in SENSOR_BLOCKS)

    @property
    def label(self) -> str:
        """Column-safe name, e.g. M1+delay -> M1_delay."""
        return re.sub(r"[^A-Za-z0-9]+", "_", self.name).strip("_")

    def switches(self) -> dict:
        return {"level": self.name, "parameter_basis": self.basis, **{b: self.has(b) for b in BLOCKS}}


def parse_level(spec: str) -> ModelSpec:
    """'M2', 'M1+delay', 'M3-bias+cubic' -> ModelSpec."""
    s = spec.strip()
    m = re.match(r"^(M[0-3])((?:[+-][a-z_]+)*)$", s)
    if not m:
        raise ValueError(f"model level {spec!r}: expected M0..M3 optionally followed by +block/-block "
                         f"(blocks: {', '.join(BLOCKS)})")
    base = LEVELS[m.group(1)]
    on = set(base["on"])
    for sign, block in re.findall(r"([+-])([a-z_]+)", m.group(2)):
        if block not in BLOCKS:
            raise ValueError(f"unknown block {block!r} (blocks: {', '.join(BLOCKS)})")
        (on.add if sign == "+" else on.discard)(block)
        if block == "smooth" and sign == "+":
            on.discard("friction")
    return ModelSpec(name=s, basis=base["basis"], on=frozenset(on))


def parse_levels(text: str) -> list[ModelSpec]:
    return [parse_level(t) for t in text.split(",") if t.strip()]


def with_blocks(spec: ModelSpec, add=(), remove=()) -> ModelSpec:
    on = (set(spec.on) | set(add)) - set(remove)
    name = spec.name + "".join(f"+{b}" for b in add) + "".join(f"-{b}" for b in remove)
    return replace(spec, name=name, on=frozenset(on))
