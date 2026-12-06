"""OMTP serial line protocol (docs/PROTOCOL.md), host side.

Keep in sync with firmware/OMTP_Firmware/protocol_defs.h and comms.cpp.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum, IntFlag

PROTOCOL_VERSION = 7  # v2: USB mouse sensor (ESP32-S3); v3: CHIRP frequency ramp; v4: SENSOR MOUSE|TOF;
#                       v5: START [speed] [accel] up to STEP_MAX_SPEED_MM_S / STEP_MAX_ACCEL_MM_S2;
#                       v6: config key HOME_OFFSET_MM (homing reference, used by omtp/rig.py);
#                       v7: STEP_MAX_ACCEL_NEG_MM_S2 (step ceiling toward -x, against the spring)


class MotionState(IntEnum):
    DISABLED = 0
    IDLE = 1
    JOG = 2
    MOVING = 3
    STEP_ARMED = 4
    STEP_MOVING = 5
    SINE_RAMP_UP = 6
    SINE_STEADY = 7
    SINE_RAMP_DOWN = 8
    STOPPING = 9

    @classmethod
    def name_of(cls, value: int) -> str:
        try:
            return cls(value).name
        except ValueError:
            return f"STATE_{value}"


SINE_STATES = {MotionState.SINE_RAMP_UP, MotionState.SINE_STEADY, MotionState.SINE_RAMP_DOWN}
MOVING_STATES = {
    MotionState.JOG,
    MotionState.MOVING,
    MotionState.STEP_MOVING,
    MotionState.SINE_RAMP_UP,
    MotionState.SINE_STEADY,
    MotionState.SINE_RAMP_DOWN,
    MotionState.STOPPING,
}


class Flag(IntFlag):
    SENSOR_NOT_CONNECTED = 1 << 0  # no mouse on the ESP32's USB host port
    SENSOR_SATURATED = 1 << 1  # latched: a mouse report hit its max value (counts may be lost)
    SENSOR_ERROR = 1 << 3  # last USB transfer failed
    MOTOR_ZERO_INVALID = 1 << 5
    AT_TRAVEL_LIMIT = 1 << 6
    HOST_TIMEOUT = 1 << 7
    TELEMETRY_OVERFLOW = 1 << 8
    TRAJ_UNDERRUN = 1 << 9


LATCHED_FLAGS = Flag.SENSOR_SATURATED | Flag.HOST_TIMEOUT | Flag.TELEMETRY_OVERFLOW | Flag.TRAJ_UNDERRUN
# Flags that describe the ESP32's own sensor; meaningless when the mouse is on the PC.
ESP_SENSOR_FLAGS = Flag.SENSOR_NOT_CONNECTED | Flag.SENSOR_SATURATED | Flag.SENSOR_ERROR

FLAG_TEXT = {
    Flag.SENSOR_NOT_CONNECTED: "active ESP32 sensor not connected (mouse / ToF)",
    Flag.SENSOR_SATURATED: "mouse report saturated (move slower or lower CPI)",
    Flag.SENSOR_ERROR: "sensor error (mouse USB transfer / ToF no target or out of range)",
    Flag.MOTOR_ZERO_INVALID: "motor zero not set",
    Flag.AT_TRAVEL_LIMIT: "wall at travel limit",
    Flag.HOST_TIMEOUT: "host timeout stopped motion",
    Flag.TELEMETRY_OVERFLOW: "telemetry samples dropped",
    Flag.TRAJ_UNDERRUN: "trajectory under-run",
}

# Flags worth showing as faults (MOTOR_ZERO_INVALID / AT_TRAVEL_LIMIT are shown separately)
FAULT_FLAGS = (
    Flag.SENSOR_SATURATED
    | Flag.SENSOR_ERROR
    | Flag.HOST_TIMEOUT
    | Flag.TELEMETRY_OVERFLOW
    | Flag.TRAJ_UNDERRUN
)


def describe_flags(flags: int, mask: int = int(FAULT_FLAGS)) -> list[str]:
    return [text for bit, text in FLAG_TEXT.items() if flags & mask & int(bit)]


# --------------------------------------------------------------------------
#  Parsed messages
# --------------------------------------------------------------------------
@dataclass
class Telemetry:
    seq: int
    t_us: int
    xcmd: float
    x: float
    enabled: int
    state: int
    flags: int


@dataclass
class Reply:
    ok: bool
    command: str
    reason: str = ""
    fields: dict[str, str] = field(default_factory=dict)
    raw: str = ""


@dataclass
class Event:
    name: str
    fields: dict[str, str] = field(default_factory=dict)
    raw: str = ""

    def get_float(self, key: str, default: float | None = None) -> float | None:
        try:
            return float(self.fields[key])
        except (KeyError, ValueError):
            return default

    def get_int(self, key: str, default: int | None = None) -> int | None:
        try:
            return int(self.fields[key])
        except (KeyError, ValueError):
            return default


@dataclass
class ConfigBegin:
    pass


@dataclass
class ConfigItem:
    key: str
    value: str


@dataclass
class ConfigEnd:
    pass


@dataclass
class Status:
    fields: dict[str, str]
    raw: str = ""


@dataclass
class Ready:
    name: str
    fw_version: str
    protocol: int


@dataclass
class Log:
    text: str


@dataclass
class Unknown:
    raw: str


Message = Telemetry | Reply | Event | ConfigBegin | ConfigItem | ConfigEnd | Status | Ready | Log | Unknown


def parse_kv(tokens: list[str]) -> tuple[dict[str, str], list[str]]:
    """Split tokens into key=value pairs and bare words."""
    kv: dict[str, str] = {}
    words: list[str] = []
    for tok in tokens:
        if "=" in tok:
            k, v = tok.split("=", 1)
            kv[k] = v
        else:
            words.append(tok)
    return kv, words


def parse_telemetry(line: str) -> tuple[int, int, float, float, int, int, int] | None:
    """Fast path for 'D,seq,t_us,xcmd,x,en,state,flags'. Returns a tuple or None."""
    parts = line.split(",")
    if len(parts) != 8 or parts[0] != "D":
        return None
    try:
        return (
            int(parts[1]),
            int(parts[2]),
            float(parts[3]),
            float(parts[4]),
            int(parts[5]),
            int(parts[6]),
            int(parts[7]),
        )
    except ValueError:
        return None


def parse_line(line: str) -> Message:
    line = line.strip()
    if not line:
        return Unknown(raw=line)
    if line.startswith("D,"):
        tup = parse_telemetry(line)
        return Telemetry(*tup) if tup else Unknown(raw=line)
    if line.startswith("#"):
        return Log(text=line[1:].strip())
    tokens = line.split()
    head = tokens[0]
    if head == "OK" and len(tokens) >= 2:
        kv, _ = parse_kv(tokens[2:])
        return Reply(ok=True, command=tokens[1], fields=kv, raw=line)
    if head == "ERR" and len(tokens) >= 2:
        reason = tokens[2] if len(tokens) >= 3 and "=" not in tokens[2] else ""
        kv, _ = parse_kv(tokens[2:])
        return Reply(ok=False, command=tokens[1], reason=reason, fields=kv, raw=line)
    if head == "EVT" and len(tokens) >= 2:
        kv, _ = parse_kv(tokens[2:])
        return Event(name=tokens[1], fields=kv, raw=line)
    if head == "CFG_BEGIN":
        return ConfigBegin()
    if head == "CFG_END":
        return ConfigEnd()
    if head == "CFG" and len(tokens) >= 3:
        return ConfigItem(key=tokens[1], value=" ".join(tokens[2:]))
    if head == "STATUS":
        kv, _ = parse_kv(tokens[1:])
        return Status(fields=kv, raw=line)
    if head == "READY" and len(tokens) >= 4:
        try:
            proto = int(tokens[3])
        except ValueError:
            proto = -1
        return Ready(name=tokens[1], fw_version=tokens[2], protocol=proto)
    return Unknown(raw=line)


# --------------------------------------------------------------------------
#  Command builders (host -> firmware)
# --------------------------------------------------------------------------
def _num(v: float) -> str:
    return f"{v:.4f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)


def cmd_enable(on: bool) -> str:
    return f"EN {1 if on else 0}"


def cmd_jog(direction: int) -> str:
    d = 1 if direction > 0 else (-1 if direction < 0 else 0)
    return f"JOG {d:+d}" if d else "JOG 0"


def cmd_goto(x_mm: float, speed_mm_s: float | None = None) -> str:
    return f"GOTO {_num(x_mm)}" + (f" {_num(speed_mm_s)}" if speed_mm_s else "")


def cmd_step(a_mm: float, b_mm: float) -> str:
    return f"STEP {_num(a_mm)} {_num(b_mm)}"


def cmd_start(speed_mm_s: float | None = None, accel_mm_s2: float | None = None) -> str:
    """Execute the armed step (v5: optional speed and acceleration, default MAX_SPEED / MAX_ACCEL)."""
    s = "START"
    if speed_mm_s:
        s += f" {_num(speed_mm_s)}"
        if accel_mm_s2:
            s += f" {_num(accel_mm_s2)}"
    return s


def cmd_sine(amp_mm: float, f_hz: float, cycles: int | None = None) -> str:
    s = f"SINE {_num(amp_mm)} {_num(f_hz)}"
    if cycles:
        s += f" {int(cycles)}"
    return s


def cmd_chirp(amp_mm: float, f0_hz: float, f1_hz: float, rate_hz_s: float) -> str:
    return f"CHIRP {_num(amp_mm)} {_num(f0_hz)} {_num(f1_hz)} {_num(rate_hz_s)}"


def cmd_sensor(source: str) -> str:
    """'MOUSE' or 'TOF': which ESP32 sensor feeds x."""
    return f"SENSOR {source.upper()}"


def cmd_stream(on: bool, div: int = 1) -> str:
    return f"STREAM {1 if on else 0}" + (f" {div}" if on and div > 1 else "")


CMD_ZERO_SENSOR = "ZERO_SENSOR"
CMD_ZERO_MOTOR = "ZERO_MOTOR"
CMD_START = "START"
CMD_STOP = "STOP"
CMD_ESTOP = "ESTOP"
CMD_GET_CONFIG = "GET_CONFIG"
CMD_STATUS = "STATUS"
CMD_PING = "PING"
CMD_CLEAR_FAULTS = "CLEAR_FAULTS"
