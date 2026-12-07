"""Firmware configuration as reported by GET_CONFIG (FW-16).

The UI never keeps its own copies of these constants (Req. 3.2): it builds a
FirmwareConfig from the CFG lines at connection time and checks every input
against it (UI-4).

`FirmwareConfig.defaults()` is used only where no firmware is talking (the
simulator, the "PC mouse only" device, offline CSV analysis). It reads
firmware/OMTP_Firmware/config.h directly, so even then config.h stays the single
source; `FIRMWARE_DEFAULTS` is only a fallback if that file cannot be found.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, fields
from pathlib import Path

from .analysis.sine_response import max_sine_amplitude

CONFIG_H = Path(__file__).resolve().parents[2] / "firmware" / "OMTP_Firmware" / "config.h"

# Fallback mirror of config.h (used ONLY if config.h cannot be read).
FIRMWARE_DEFAULTS: dict[str, str] = {
    "FW_NAME": "OMTP",
    "FW_VERSION": "2.5.0",
    "PROTOCOL_VERSION": "7",
    "SENSOR_TYPE": "USB_MOUSE,VL6180X",
    "TOF_RANGE_SCALING": "2",
    "TOF_PERIOD_MS": "20",
    "TOF_MAX_CONVERGENCE_MS": "10",
    "TOF_DIRECTION": "1",
    "TOF_GAIN": "1.0",
    "TOF_PHASE_DELAY_S": "0.012",
    "MOTOR_STEPS_PER_REV": "200",
    "MICROSTEPS": "16",
    "MOTOR_MM_PER_REV": "40.0",
    "MOUSE_CPI": "800.0",
    "MOUSE_AXIS": "1",
    "SENSOR_DIRECTION": "1",
    "TRAVEL_LIMIT_MM": "35.0",
    "MAX_SPEED_MM_S": "450.0",
    "MAX_ACCEL_MM_S2": "8000.0",
    "STEP_MAX_SPEED_MM_S": "1000.0",
    "STEP_MAX_ACCEL_MM_S2": "15000.0",
    "STEP_MAX_ACCEL_NEG_MM_S2": "10000.0",
    "HOME_OFFSET_MM": "40.0",
    "JOG_SPEED_MM_S": "20.0",
    "SAMPLE_RATE_HZ": "1000",
    "ENABLE_ACTIVE_LEVEL": "LOW",
    "PHASE_DELAY_S": "0.0015",
    "PC_MOUSE_PHASE_DELAY_S": "0.003",
    "MOTOR_DIRECTION": "1",
    "MOVE_SPEED_MM_S": "50.0",
    "MOVE_ACCEL_MM_S2": "500.0",
    "SINE_RAMP_CYCLES": "2",
    "SINE_LIMIT_MARGIN": "0.96",
    "SINE_MAX_FREQ_HZ": "20.0",
    "CHIRP_MAX_RATE_HZ_S": "5.0",
    "HOST_TIMEOUT_MS": "1000",
    "SERIAL_BAUD": "921600",
}

_CONSTEXPR = re.compile(r"^\s*constexpr\s+[\w:]+\s+([A-Z][A-Z0-9_]*)\s*=\s*([^;]+);", re.M)


def read_config_h(path: Path = CONFIG_H) -> dict[str, str]:
    """Constants from the firmware's config.h, as CFG-style strings."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    text = re.sub(r"//[^\n]*", "", text)
    out: dict[str, str] = {}
    for name, raw in _CONSTEXPR.findall(text):
        v = raw.strip()
        if re.fullmatch(r"[+-]?\d+(\.\d*)?([eE][+-]?\d+)?[fF]?", v):
            v = v.rstrip("fF").lstrip("+")
        out[name] = v
    return out


@dataclass
class FirmwareConfig:
    fw_name: str = "OMTP"
    fw_version: str = "?"
    protocol_version: int = 7
    sensor_type: str = "USB_MOUSE,VL6180X"
    motor_steps_per_rev: int = 200
    microsteps: int = 8
    motor_mm_per_rev: float = 40.0
    mouse_cpi: float = 800.0
    mouse_axis: int = 1  # 0 = X, 1 = Y
    sensor_direction: int = 1
    travel_limit_mm: float = 50.0
    max_speed_mm_s: float = 300.0
    max_accel_mm_s2: float = 2000.0
    # step-only ceilings (v5); 0 = not reported (older firmware): same as the MAX_ limits
    step_max_speed_mm_s: float = 0.0
    step_max_accel_mm_s2: float = 0.0
    step_max_accel_neg_mm_s2: float = 0.0  # v7: step toward -x (against the spring); 0 = as step_max_accel
    # homing reference (v6): end stop -> true centre distance in -x; 0 = not reported
    home_offset_mm: float = 0.0
    jog_speed_mm_s: float = 20.0
    sample_rate_hz: int = 1000
    enable_active_level: str = "LOW"
    phase_delay_s: float = 0.0015
    pc_mouse_phase_delay_s: float = 0.003
    tof_range_scaling: int = 2
    tof_period_ms: int = 20
    tof_max_convergence_ms: int = 10
    tof_direction: int = 1
    tof_gain: float = 1.0
    tof_phase_delay_s: float = 0.012
    motor_direction: int = 1
    move_speed_mm_s: float = 50.0
    move_accel_mm_s2: float = 500.0
    sine_ramp_cycles: int = 2
    sine_limit_margin: float = 0.95
    sine_max_freq_hz: float = 20.0
    chirp_max_rate_hz_s: float = 5.0
    host_timeout_ms: int = 1000
    serial_baud: int = 921600
    stepper_driver: str = "?"
    # derived values as reported by the firmware (recomputed if absent)
    steps_per_mm: float = 0.0
    mm_per_step: float = 0.0
    mm_per_count: float = 0.0
    max_motor_rpm: float = 0.0
    extra: dict[str, str] = field(default_factory=dict)

    # ------------------------------------------------------------------
    @classmethod
    def from_items(cls, items: dict[str, str]) -> "FirmwareConfig":
        cfg = cls()
        names = {f.name: f for f in fields(cls) if f.name != "extra"}
        for key, raw in items.items():
            name = key.lower()
            if name in names:
                typ = names[name].type
                try:
                    if typ in ("int", int):
                        val = int(float(raw))
                    elif typ in ("float", float):
                        val = float(raw)
                    else:
                        val = raw
                except ValueError:
                    cfg.extra[key] = raw
                    continue
                setattr(cfg, name, val)
            else:
                cfg.extra[key] = raw
        cfg._derive()
        return cfg

    @classmethod
    def defaults(cls) -> "FirmwareConfig":
        """Configuration as written in config.h (fallback: the built-in mirror)."""
        items = dict(FIRMWARE_DEFAULTS)
        items.update(read_config_h())
        return cls.from_items(items)

    def _derive(self) -> None:
        if not self.steps_per_mm:
            self.steps_per_mm = self.motor_steps_per_rev * self.microsteps / self.motor_mm_per_rev
        if not self.mm_per_step:
            self.mm_per_step = 1.0 / self.steps_per_mm
        if not self.mm_per_count:
            self.mm_per_count = 25.4 / self.mouse_cpi
        if not self.step_max_speed_mm_s:
            self.step_max_speed_mm_s = self.max_speed_mm_s
        if not self.step_max_accel_mm_s2:
            self.step_max_accel_mm_s2 = self.max_accel_mm_s2
        if not self.step_max_accel_neg_mm_s2:
            self.step_max_accel_neg_mm_s2 = self.step_max_accel_mm_s2
        if not self.max_motor_rpm:
            self.max_motor_rpm = self.max_speed_mm_s / self.motor_mm_per_rev * 60.0

    def as_items(self) -> dict[str, str]:
        out = {}
        for f in fields(self):
            if f.name == "extra":
                continue
            out[f.name.upper()] = str(getattr(self, f.name))
        out.update(self.extra)
        return out

    # ------------------------------------------------------------------
    #  Limits used by the UI to clamp inputs as they are entered (UI-4)
    # ------------------------------------------------------------------
    def clamp_position(self, x_mm: float) -> float:
        return max(-self.travel_limit_mm, min(self.travel_limit_mm, x_mm))

    def max_sine_amplitude(self, f_hz: float) -> tuple[float, str]:
        """FW-8 amplitude limit at f (identical formula to the firmware)."""
        return max_sine_amplitude(
            f_hz, self.travel_limit_mm, self.max_speed_mm_s, self.max_accel_mm_s2, self.sine_limit_margin
        )

    def motor_rpm(self, speed_mm_s: float) -> float:
        return speed_mm_s / self.motor_mm_per_rev * 60.0

    def step_rate_hz(self, speed_mm_s: float) -> float:
        return speed_mm_s * self.steps_per_mm

    def quantize_position(self, x_mm: float) -> float:
        return round(x_mm * self.steps_per_mm) / self.steps_per_mm

    def min_sine_amplitude(self) -> float:
        return self.mm_per_step

    def sine_frequency_for_max_amplitude(self) -> float:
        """Frequency above which the accel limit, not the speed limit, binds."""
        return self.max_accel_mm_s2 / (2 * math.pi * self.max_speed_mm_s)
