"""Scripted control of the OMTP rig (or the simulator), for automated test series.

The same code paths as the UI: DeviceLink, the experiments in experiments.py,
the analyses, the CSV export, and the UI's saved preferences (mouse direction,
direction-bias correction, sensor mouse, cart & model values, step damping).
Command-line front end: host/omtp_cli.py.

    from omtp.rig import Rig
    with Rig("COM6") as rig:                  # "auto": the USB-serial port; "SIMULATOR": fast simulation
        rig.home()                             # true motor zero from the end stop (HOME_OFFSET_MM)
        rec = rig.step(0, 20, speed=1000, accel=15000)
        print(rec.summary["zeta (used)"], rec.path)

Only one program can hold the serial port: press Disconnect in the UI first.
The firmware keeps its motor zero, sensor zero and driver state across
connections (the host watchdog only stops motion).

Sensor "auto": the ESP32's mouse if one is plugged in, otherwise the PC mouse.
In PC-mouse mode the sensor mouse is the one the UI (or an earlier run) saved;
otherwise it is identified from its activity while the wall moves (during
`home`, or a 2 mm nudge at positioning speed when the motor zero is valid). The
PC counts start at the connection, so x is zeroed there.

Homing (`home`): driver off -> the spring pulls the wall onto its end stop ->
driver on, zero there -> move HOME_OFFSET_MM (config.h) in -x, in moves inside
the travel limit with a re-zero after each (ZERO_MOTOR is exact in steps) ->
that is the true centre: zero, let the cart settle, zero the sensor.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import protocol as P
from .analysis import OscillatorModel
from .buffer import Run
from .config import FirmwareConfig
from .experiments import (
    ChirpExperiment,
    Experiment,
    FreeResponseExperiment,
    SineExperiment,
    StepExperiment,
    SWEEP_TABLE_HEADER,
    SweepExperiment,
    sweep_frequencies,
    sweep_table,
)
from .export import default_filename, save_run_csv, save_table_csv
from .link import DeviceLink, LinkLost
from .transport import SIM_PORT, list_ports

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "runs"
SERIAL_KEYWORDS = ("CH343", "CH340", "CH910", "CP210", "USB-SERIAL", "USB SERIAL", "UART")
IDLE_STATES = (P.MotionState.IDLE, P.MotionState.DISABLED)


class RigError(RuntimeError):
    """An action was refused or failed; the plan stops there."""


@dataclass
class TestRecord:
    kind: str
    params: dict
    summary: dict
    warnings: list[str] = field(default_factory=list)
    path: str | None = None  # run CSV
    table_path: str | None = None  # sweep / ramp table CSV
    table: list[dict] | None = None
    error: str | None = None
    result: object = None  # analysis result object (not serialised)
    run: Run | None = None

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "params": self.params,
            "summary": self.summary,
            "warnings": self.warnings,
            "path": self.path,
            "table_path": self.table_path,
            "table": self.table,
            "error": self.error,
        }


def find_port() -> str:
    """The first USB-serial adapter (the ESP32 DevKit's UART bridge)."""
    for dev, desc in list_ports():
        if any(k in (desc or "").upper() for k in SERIAL_KEYWORDS):
            return dev
    raise RigError("no USB-serial port found (is the ESP32 plugged in?)")


def ui_settings():
    """The UI's preferences file (QSettings .ini; tests redirect it with QSettings.setPath)."""
    from PySide6 import QtCore

    S = QtCore.QSettings
    return S(S.Format.IniFormat, S.Scope.UserScope, "OMTP", "OMTP host")


class Rig:
    TICK_S = 0.01  # real hardware: message / experiment polling period
    FAST_TICK_S = 0.05  # fast simulator: simulated time per tick

    def __init__(
        self,
        port: str = "auto",
        sensor: str = "auto",
        out_dir: str | Path | None = None,
        mass_kg: float | None = None,
        use_settings: bool | None = None,
        save: bool = True,
        log=print,
        realtime_sim: bool = False,
        sim_physics=None,
        tags: dict | None = None,
    ):
        self.port_req = port
        self.sensor_req = sensor
        self.out_dir = Path(out_dir) if out_dir else DATA_DIR
        self.mass_req = mass_kg
        self.use_settings = use_settings  # None: the UI's settings on real hardware, not in the simulator
        self.save = save
        self.log = log or (lambda *_a, **_k: None)
        self.realtime_sim = realtime_sim
        self.sim_physics = sim_physics
        self.tags: dict = dict(tags or {})  # run tags written into every run (OMTP-TWIN-REQ TW-D1)
        self.link = DeviceLink()
        self.config: FirmwareConfig | None = None
        self.port = ""
        self.sim = None
        self._fast = False
        self._sim_t = 0.0
        self._exp: Experiment | None = None
        self._replies: list[P.Reply] = []
        self.settings = None
        self.pc_mouse = None
        self.records: list[TestRecord] = []

    # ------------------------------------------------------------------
    #  Connection
    # ------------------------------------------------------------------
    def __enter__(self) -> "Rig":
        return self.connect()

    def __exit__(self, *exc) -> None:
        self.close()

    @property
    def is_sim(self) -> bool:
        return self.port == SIM_PORT

    def connect(self) -> "Rig":
        port = self.port_req
        if port.upper() in ("SIM", "SIMULATOR"):
            port = SIM_PORT
        elif port.lower() == "auto":
            port = find_port()
        self.port = port
        if self.use_settings is None:
            self.use_settings = not self.is_sim
        if self.use_settings:
            self.settings = ui_settings()
        transport = None
        if self.is_sim:
            from .simulator import RigSimulator

            self.sim = RigSimulator(physics=self.sim_physics, realtime=self.realtime_sim)
            transport = self.sim
            self._fast = not self.realtime_sim
        try:
            self.config = self.link.connect(port, transport=transport, heartbeat=not self._fast)
        except Exception as exc:  # serial.SerialException, ConnectionError, PermissionError
            text = str(exc)
            if "denied" in text.lower() or "busy" in text.lower() or "PermissionError" in text:
                raise RigError(
                    f"{port} is in use: press Disconnect in the OMTP program first (one program per port)"
                ) from exc
            raise RigError(f"could not connect to {port}: {exc}") from exc
        if self._fast:
            self.link.send("WD 0", log=False)  # simulated time: no heartbeat
        if self.settings is not None:
            self.link.reverse_mouse = self.settings.value("sensor/reverse_mouse", False, type=bool)
            self.link.mouse_bias = self.settings.value("sensor/mouse_bias", 0.0, type=float)
        self.wait_until(lambda: self.row is not None, 3.0, "telemetry")
        self._setup_sensor()
        cfg = self.config
        extras = []
        if self.link.reverse_mouse:
            extras.append("mouse reversed")
        if self.link.mouse_bias:
            extras.append(f"bias {self.link.mouse_bias * 100:+.3f} %")
        self.log(
            f"connected {port}: firmware {cfg.fw_version}, protocol {cfg.protocol_version}, "
            f"sensor {self.link.sensor_mode}" + (f" ({', '.join(extras)})" if extras else "")
        )
        if cfg.protocol_version != P.PROTOCOL_VERSION:
            self.log(f"warning: firmware protocol {cfg.protocol_version} != host protocol {P.PROTOCOL_VERSION}")
        return self

    def close(self) -> None:
        if self._exp is not None and not self._exp.done:
            self._exp.cancel()
        self._exp = None
        try:
            self.link.disconnect()  # sends STOP: never leaves the wall moving
        finally:
            if self.pc_mouse is not None:
                self.pc_mouse.stop()
                self.pc_mouse = None

    # ------------------------------------------------------------------
    #  Sensor
    # ------------------------------------------------------------------
    def _setup_sensor(self) -> None:
        mode = self.sensor_req
        if mode == "auto":
            row = self.row
            no_esp_mouse = row is not None and int(row[6]) & int(P.Flag.SENSOR_NOT_CONNECTED)
            mode = "pc" if (no_esp_mouse and not self.is_sim) else "esp"
        if mode == "pc":
            self._setup_pc_mouse()
        elif mode in ("esp", "tof"):
            n0 = len(self._replies)
            self.link.set_sensor_mode(mode)
            self._await_reply("SENSOR", n0)
        else:
            raise RigError(f"unknown sensor mode {mode!r} (auto, esp, pc, tof)")

    def _setup_pc_mouse(self) -> None:
        from .pcmouse import PcMouseSource, list_mice

        if self.is_sim:
            raise RigError("the simulator has no PC mouse: use sensor 'esp'")
        src = PcMouseSource()
        if not src.start():
            raise RigError(f"PC mouse capture failed: {src.error}")
        self.pc_mouse = src
        n0 = len(self._replies)
        self.link.set_sensor_mode("pc", src)
        self._await_reply("SENSOR", n0)
        name = self.settings.value("sensor/pc_mouse_name", "", type=str) if self.settings is not None else ""
        matches = [h for h, n in list_mice() if name and n == name]
        if len(matches) == 1:
            src.set_device(matches[0])
            self.log(f"sensor mouse: {name} (saved)")
        else:
            self.log("sensor mouse not known yet: identified when the wall first moves (home, or a 2 mm nudge)")

    @property
    def sensor_mouse(self) -> str | None:
        if self.pc_mouse is None or self.pc_mouse.device is None:
            return None
        from .pcmouse import list_mice

        return dict(list_mice()).get(self.pc_mouse.device, hex(self.pc_mouse.device))

    @staticmethod
    def _pick_mouse(activity: dict) -> int | None:
        ranked = sorted(activity.items(), key=lambda kv: -kv[1])
        if ranked and ranked[0][1] >= 20 and (len(ranked) == 1 or ranked[0][1] >= 5 * ranked[1][1]):
            return ranked[0][0]
        return None

    def _adopt_mouse(self, handle: int) -> None:
        from .pcmouse import list_mice

        names = dict(list_mice())
        self.pc_mouse.set_device(handle)
        if self.settings is not None and handle in names:
            self.settings.setValue("sensor/pc_mouse_name", names[handle])  # the UI selects it too
        self.log(f"sensor mouse identified: {names.get(handle, hex(handle))}")

    def ensure_sensor(self) -> None:
        """PC-mouse mode: make sure the sensor mouse is known (nudging the wall 2 mm if needed)."""
        if self.link.sensor_mode != "pc" or self.pc_mouse is None or self.pc_mouse.device is not None:
            return
        if not self._motion_ready():
            raise RigError(
                "the PC sensor mouse is not known and the wall cannot be nudged to find it "
                "(driver off or motor zero not set): run 'home' first"
            )
        self.wait_idle()
        self.pc_mouse.take_activity()
        x0 = float(self.row[2])
        d = 2.0 if x0 <= 0 else -2.0
        self.log(f"identifying the sensor mouse: wall {d:+g} mm and back at positioning speed")
        for target in (x0 + d, x0):
            self.cmd(P.cmd_goto(target))
            self._wait_motion_done()
        self.wait(1.0)
        h = self._pick_mouse(self.pc_mouse.take_activity())
        if h is None:
            raise RigError("could not tell which mouse is on the cart (keep hands off the other mice), "
                           "or select it once in the UI")
        self._adopt_mouse(h)

    # ------------------------------------------------------------------
    #  Clock and message pump
    # ------------------------------------------------------------------
    def now(self) -> float:
        return self._sim_t if self._fast else time.monotonic()

    def tick(self) -> None:
        if self._fast:
            # simulated time; returns once the reader thread has processed all output
            self.sim.advance_synced(self.FAST_TICK_S)
            self._sim_t += self.FAST_TICK_S
        else:
            time.sleep(self.TICK_S)
        self._process(self.link.poll_messages())
        exp = self._exp
        if exp is not None and not exp.done:
            exp.poll()

    def _process(self, msgs) -> None:
        for m in msgs:
            if isinstance(m, LinkLost):
                raise RigError(f"connection lost: {m.reason}")
            if isinstance(m, P.Reply):
                self._replies.append(m)
                if not m.ok:
                    self.log(f"  firmware refused: {m.raw}")
            elif isinstance(m, P.Event):
                reason = m.fields.get("reason")
                if m.name in ("CLAMP", "FAULT", "HOST_TIMEOUT", "LIMIT") or (
                    m.name == "STOPPING" and reason not in (None, "STOP", "DISABLE")
                ):
                    self.log(f"  firmware: {m.raw}")
            exp = self._exp
            if exp is not None and not exp.done:
                exp.on_message(m)

    def wait(self, seconds: float) -> None:
        end = self.now() + seconds
        while self.now() < end:
            self.tick()

    def wait_until(self, pred, timeout: float, what: str, raise_: bool = True) -> bool:
        end = self.now() + timeout
        while True:
            if pred():
                return True
            if self.now() > end:
                if raise_:
                    raise RigError(f"timed out waiting for {what}")
                return False
            self.tick()

    def _await_reply(self, name: str, n0: int, timeout: float = 3.0) -> P.Reply:
        found: list[P.Reply] = []

        def got():
            for r in self._replies[n0:]:
                if r.command == name:
                    found.append(r)
                    return True
            return False

        self.wait_until(got, timeout, f"the reply to {name}")
        r = found[0]
        if not r.ok:
            raise RigError(f"{name} refused by the firmware: {r.reason or r.raw}")
        return r

    def cmd(self, line: str, timeout: float = 3.0) -> P.Reply:
        """Send a command and wait for its OK (RigError on ERR or no reply)."""
        n0 = len(self._replies)
        self.link.send(line)
        return self._await_reply(line.split()[0].upper(), n0, timeout)

    # ------------------------------------------------------------------
    #  State
    # ------------------------------------------------------------------
    @property
    def row(self):
        return self.link.buffer.last()

    @property
    def state(self) -> int:
        row = self.row
        return int(row[5]) if row is not None else int(P.MotionState.DISABLED)

    def _motion_ready(self) -> bool:
        row = self.row
        return row is not None and int(row[4]) == 1 and not (int(row[6]) & int(P.Flag.MOTOR_ZERO_INVALID))

    def _settings_float(self, key: str) -> float | None:
        if self.settings is None:
            return None
        v = self.settings.value(key, None)
        try:
            return float(v) if v is not None else None
        except (TypeError, ValueError):
            return None

    @property
    def mass_kg(self) -> float | None:
        if self.mass_req:
            return self.mass_req
        m = self._settings_float("model/m")
        return m if m and m > 0 else None

    @property
    def model(self) -> OscillatorModel | None:
        m, k1, k2, c = (self._settings_float(f"model/{k}") for k in ("m", "k1", "k2", "c"))
        m = self.mass_req or m
        if not m or not k1 or k1 <= 0 or k2 is None or k1 + k2 <= 0:
            return None
        return OscillatorModel(m, k1, k2, c or 0.0)

    def status(self) -> dict:
        row = self.row
        cfg = self.config
        flags = int(row[6]) if row is not None else 0
        return {
            "port": self.port,
            "firmware": cfg.fw_version,
            "protocol": cfg.protocol_version,
            "enabled": bool(row is not None and int(row[4])),
            "motor_zero_set": not (flags & int(P.Flag.MOTOR_ZERO_INVALID)),
            "state": P.MotionState(self.state).name,
            "x_cmd_mm": None if row is None else round(float(row[2]), 4),
            "x_mm": None if row is None else round(float(row[3]), 4),
            "flags": [f.name for f in P.Flag if f.value and flags & int(f)],
            "sensor": self.link.sensor_mode,
            "sensor_mouse": self.sensor_mouse,
            "reverse_mouse": self.link.reverse_mouse,
            "mouse_bias_pct": round(self.link.mouse_bias * 100, 4),
            "mass_kg": self.mass_kg,
            "travel_limit_mm": cfg.travel_limit_mm,
            "max_speed_mm_s": cfg.max_speed_mm_s,
            "max_accel_mm_s2": cfg.max_accel_mm_s2,
            "step_max_speed_mm_s": cfg.step_max_speed_mm_s,
            "step_max_accel_mm_s2": cfg.step_max_accel_mm_s2,
            "home_offset_mm": cfg.home_offset_mm,
            "microsteps": cfg.microsteps,
            "steps_per_mm": cfg.steps_per_mm,
        }

    def require_ready(self) -> None:
        """Refuse (before anything moves) unless the driver is on and the motor zero set."""
        row = self.row
        if row is None:
            raise RigError("no telemetry")
        if int(row[4]) != 1:
            raise RigError("the driver is disabled: run 'home' (or enable and set the motor zero in the UI)")
        if int(row[6]) & int(P.Flag.MOTOR_ZERO_INVALID):
            raise RigError("the motor zero is not set: run 'home' (or set it in the UI)")
        self.ensure_sensor()

    def _wait_motion_done(self, timeout: float = 30.0) -> None:
        self.wait(0.2)  # the new state reaches the telemetry
        self.wait_until(lambda: self.state in IDLE_STATES, timeout, "the wall to stop")

    def wait_idle(self, timeout: float = 30.0) -> None:
        if self.state not in IDLE_STATES:
            self.wait_until(lambda: self.state in IDLE_STATES, timeout, "the wall to stop")

    def _ensure_idle(self) -> None:
        if self.state not in IDLE_STATES:
            self.link.send(P.CMD_STOP)
            self.wait_until(lambda: self.state in IDLE_STATES, 30.0, "the previous motion to stop")

    def _still(self, window_s: float = 1.0, tol_mm: float = 0.3) -> bool:
        w = self.link.buffer.latest_seconds(window_s)
        return len(w) > 10 and float(np.ptp(w.x)) < tol_mm

    # ------------------------------------------------------------------
    #  Basic actions
    # ------------------------------------------------------------------
    def enable(self, on: bool = True) -> None:
        self.cmd(P.cmd_enable(on))
        self.wait(0.1)

    def zero_motor(self) -> None:
        self.wait_idle()
        self.cmd(P.CMD_ZERO_MOTOR)

    def zero_sensor(self) -> None:
        n0 = len(self._replies)
        self.link.zero_sensor()
        self._await_reply("ZERO_SENSOR", n0)
        self.wait(0.1)

    def clear_faults(self) -> None:
        self.cmd(P.CMD_CLEAR_FAULTS)

    def stop(self) -> None:
        self.cmd(P.CMD_STOP)
        self._wait_motion_done()

    def goto(self, x_mm: float, speed_mm_s: float | None = None) -> float:
        self.require_ready()
        self._ensure_idle()
        self.cmd(P.cmd_goto(x_mm, speed_mm_s))
        self._wait_motion_done(60.0)
        return float(self.row[2])

    def sim_load(self, params, config=None) -> dict:
        """Load a twin parameter set into the emulator (TW-A9): name, path or ParamSet."""
        if not self.is_sim:
            raise RigError("sim_load is for the simulator only")
        from .twin.params import ParamSet

        ps = params if isinstance(params, ParamSet) else ParamSet.load(params)
        cfg = config if config is not None else ps.config_from_tags(self.tags)
        phys = ps.to_physics(cfg)
        self.sim_set(phys.m, phys.k1, phys.k2, phys.c, phys.fc)
        self.sim.phys.sensor_delay_s = phys.sensor_delay_s
        self.sim_physics = self.sim.phys
        self.log(f"emulator physics from parameter set {ps.name}: m {phys.m:.4g} kg, k1 {phys.k1:.4g}, "
                 f"k2 {phys.k2:.4g} N/m, c {phys.c:.4g} N s/m, Fc {phys.fc:.4g} N")
        return {"params": ps.name, "m_kg": phys.m, "k1_N_m": phys.k1, "k2_N_m": phys.k2, "c_N_s_m": phys.c,
                "Fc_N": phys.fc}

    def sim_set(self, m: float, k1: float, k2: float, c: float, fc: float | None = None) -> None:
        if not self.is_sim:
            raise RigError("sim_set is for the simulator only")
        line = f"SIM_SET {m} {k1} {k2} {c}" + (f" {fc}" if fc is not None else "")
        self.cmd(line)

    def home(
        self,
        relax_s: float = 6.0,
        offset_mm: float | None = None,
        zero_sensor: bool = True,
        settle_s: float = 3.0,
    ) -> dict:
        """True motor zero from the end stop (see the module docstring)."""
        cfg = self.config
        offset = offset_mm if offset_mm is not None else cfg.home_offset_mm
        if not offset or offset <= 0:
            raise RigError(
                f"HOME_OFFSET_MM is not reported by firmware protocol {cfg.protocol_version} (needs 6): "
                "reflash, or give the offset explicitly"
            )
        spm = cfg.steps_per_mm
        total = int(round(offset * spm))
        n = max(1, math.ceil(offset / (0.9 * cfg.travel_limit_mm)))
        chunks = [total // n + (1 if i < total % n else 0) for i in range(n)]  # whole steps
        pc_unknown = self.link.sensor_mode == "pc" and self.pc_mouse is not None and self.pc_mouse.device is None
        self._ensure_idle()
        if self.pc_mouse is not None:
            self.pc_mouse.take_activity()
        x_start = float(self.row[3])
        self.log(f"homing: driver off, the spring pulls the wall onto its end stop ({relax_s:g} s)")
        self.cmd(P.cmd_enable(False))
        self.wait(relax_s)
        if not self.wait_until(self._still, 10.0, "the cart to come to rest", raise_=False):
            self.log("  note: the cart was still moving after the relax time")
        x_stop = float(self.row[3])
        self.cmd(P.cmd_enable(True))
        self.wait(0.3)
        self.cmd(P.CMD_ZERO_MOTOR)
        self.log(f"homing: wall at the end stop; moving {offset:g} mm in -x in {n} move(s)")
        for steps in chunks:
            self.cmd(P.cmd_goto(-steps / spm))
            self._wait_motion_done(60.0)
            self.cmd(P.CMD_ZERO_MOTOR)
        if pc_unknown:
            h = self._pick_mouse(self.pc_mouse.take_activity())
            if h is not None:
                self._adopt_mouse(h)
            else:
                self.log("  note: could not identify the sensor mouse during homing")
        self.wait(settle_s)
        if not self._still():
            self.wait_until(self._still, 10.0, "the cart to settle", raise_=False)
        x_end = float(self.row[3])
        info = {
            "offset_mm": total / spm,
            "moves": len(chunks),
            "cart_on_release_mm": round(x_stop - x_start, 3),
            "cart_on_return_mm": round(x_end - x_stop, 3),
        }
        if zero_sensor:
            self.zero_sensor()
        self.log(
            f"homed: motor zero set at the true centre; cart moved {info['cart_on_release_mm']:+.2f} mm on "
            f"release and {info['cart_on_return_mm']:+.2f} mm on the way back"
            + ("; sensor zeroed" if zero_sensor else "")
        )
        return info

    # ------------------------------------------------------------------
    #  Tests
    # ------------------------------------------------------------------
    def _run(self, exp: Experiment, timeout: float, what: str) -> None:
        self._exp = exp
        try:
            exp.start()
            if not self.wait_until(lambda: exp.done, timeout, what, raise_=False):
                exp.cancel()
                self.link.send(P.CMD_STOP)
                raise RigError(f"{what} timed out ({exp.status})")
        finally:
            self._exp = None

    def step(
        self,
        a_mm: float,
        b_mm: float,
        speed_mm_s: float | None = None,
        accel_mm_s2: float | None = None,
        record_s: float = 7.0,
        damping: str | None = None,
        peaks: int | None = None,
        threshold_mm: float = 0.05,
    ) -> TestRecord:
        """Step A -> B, recording `record_s` seconds after the wall stops (Sec. 6.3)."""
        self.require_ready()
        self._ensure_idle()
        if damping is None:
            damping = self.settings.value("step/damping", "decrement", type=str) if self.settings else "decrement"
        exp = StepExperiment(
            self.link, a_mm, b_mm, self.mass_kg, threshold_mm=threshold_mm,
            min_record_s=record_s, max_record_s=record_s, speed_mm_s=speed_mm_s, accel_mm_s2=accel_mm_s2,
        )
        exp.damping, exp.decrement_peaks = damping, peaks
        self._exp = exp
        try:
            exp.start()
            self.wait_until(lambda: exp.armed or exp.done, 60.0, "the wall to reach A")
            if exp.done:
                raise RigError(f"step refused: {exp.error or exp.status}")
            # the step keeps 1 s before it for x0: wait at A for that long and until the cart is still
            self.wait(1.2)
            self.wait_until(lambda: self._still(0.5, 0.2), 5.0, "the cart to settle at A", raise_=False)
            exp.fire()
            if not self.wait_until(lambda: exp.done, record_s + 30.0, "the step", raise_=False):
                exp.finish_now()
        finally:
            self._exp = None
        return self._record(exp)

    def sine(
        self,
        f_hz: float,
        amp_mm: float,
        run_s: float | None = None,
        settle_timeout_s: float = 15.0,
        measure_cycles: int | None = None,
    ) -> TestRecord:
        """Sine about the motor zero: automatic (steady state) or a fixed run time (Sec. 6.4)."""
        self.require_ready()
        self._ensure_idle()
        exp = SineExperiment(
            self.link, amp_mm, f_hz, manual=False, measure_cycles=measure_cycles,
            settle_timeout_s=settle_timeout_s, model=self.model, run_s=run_s,
        )
        self._run(exp, settle_timeout_s + (run_s or 0.0) + 60.0, f"the {f_hz:g} Hz sine")
        return self._record(exp)

    def sweep(
        self,
        f0_hz: float,
        f1_hz: float,
        n: int,
        amp_mm: float,
        log_spacing: bool = True,
        cart_limit_mm: float | None = None,
        settle_timeout_s: float = 10.0,
    ) -> TestRecord:
        """Stepped-sine sweep (Bode points)."""
        self.require_ready()
        self._ensure_idle()
        freqs = sweep_frequencies(f0_hz, f1_hz, int(n), log_spacing)
        exp = SweepExperiment(self.link, freqs, amp_mm, cart_limit_mm, self.model, settle_timeout_s)
        self._run(exp, len(freqs) * (settle_timeout_s + 25.0) + 60.0, "the sweep")
        rows = sweep_table(exp.points)  # with each point's segment (OMTP-TWIN-REQ TW-D4)
        summary = {"points measured": len(rows), "points requested": len(freqs),
                   "points settled": sum(1 for r in rows if r[11] == 1)}
        if rows:
            best = max(rows, key=lambda r: r[2])
            summary.update({"peak X/Xin": best[2], "peak X/Xin [dB]": best[3], "f at peak [Hz]": best[0]})
        rec = self._record(exp, summary=summary)
        for pt in exp.points:
            if pt.result is None and pt.error:
                rec.warnings.append(f"{pt.f:.4g} Hz: {pt.error}")
        rec.table = [dict(zip(SWEEP_TABLE_HEADER, row)) for row in rows]
        if self.save and rows:
            rec.table_path = str(self._save_table("sweep", SWEEP_TABLE_HEADER, rows, exp.params, rec.path))
        return rec

    def ramp(self, amp_mm: float, f0_hz: float, f1_hz: float, rate_hz_s: float) -> TestRecord:
        """Continuous frequency ramp (chirp)."""
        self.require_ready()
        self._ensure_idle()
        exp = ChirpExperiment(self.link, amp_mm, f0_hz, f1_hz, rate_hz_s, model=self.model)
        duration = exp.profile.duration_s if exp.profile is not None else 600.0
        self._run(exp, duration + 60.0, "the frequency ramp")
        rec = self._record(exp)
        r = exp.result
        if r is not None and self.save:
            rec.table_path = str(self._save_table("ramp", r.HEADER, r.rows(), exp.params, rec.path))
        return rec

    def free(self, threshold_mm: float = 0.2, displace_mm: float = 1.0, timeout_s: float = 60.0,
             pluck_mm: float = 5.0) -> TestRecord:
        """Free response: on the rig someone displaces and releases the cart; the simulator plucks it."""
        self.ensure_sensor()
        exp = FreeResponseExperiment(self.link, self.mass_kg, threshold_mm, displace_mm,
                                     max_record_s=min(timeout_s, 60.0))
        self._exp = exp
        try:
            exp.start()
            if self.is_sim:
                self.link.send(f"SIM_PLUCK {pluck_mm} 1.0")
            else:
                self.log("free response armed: displace the cart by hand, hold it still, release")
            if not self.wait_until(lambda: exp.done, timeout_s + 30.0, "the free response", raise_=False):
                exp.cancel()
                raise RigError("free response timed out (nobody displaced the cart?)")
        finally:
            self._exp = None
        return self._record(exp)

    # ------------------------------------------------------------------
    #  Records and files
    # ------------------------------------------------------------------
    def _record(self, exp: Experiment, summary: dict | None = None) -> TestRecord:
        res = exp.result
        if summary is None:
            summary = res.summary() if hasattr(res, "summary") else {}
        warnings = list(getattr(res, "warnings", None) or getattr(res, "notes", None) or [])
        warnings += [n for n in exp.notes if n not in warnings]
        params = dict(exp.params)
        params["run_by"] = "omtp/rig.py"
        params.setdefault("sensor_mode", self.link.sensor_mode)
        params.setdefault("mouse_bias", self.link.mouse_bias)
        exp.params = params
        rec = TestRecord(kind=exp.kind, params=params, summary=summary, warnings=warnings,
                         error=exp.error, result=res, run=exp.run)
        if self.save and exp.run is not None and len(exp.run):
            rec.path = str(self._save_run(exp, summary, warnings))
        self.records.append(rec)
        return rec

    def _unique(self, path: Path) -> Path:
        p, i = path, 2
        while p.exists():
            p = path.with_name(f"{path.stem}_{i}{path.suffix}")
            i += 1
        return p

    def _notes(self) -> list[str]:
        notes = []
        if self.link.sensor_mode in ("esp", "pc"):
            if self.link.reverse_mouse:
                notes.append("Mouse direction reversed on the host (x sign flipped relative to SENSOR_DIRECTION).")
            if self.link.mouse_bias:
                notes.append(f"Mouse direction-bias correction beta = {self.link.mouse_bias * 100:+.3f} % applied on the host.")
        return notes

    def _save_run(self, exp: Experiment, summary: dict, warnings: list[str]) -> Path:
        self.out_dir.mkdir(parents=True, exist_ok=True)
        path = self._unique(default_filename(exp.kind, self.out_dir))
        tags = {**self.tags}
        tags.setdefault("source", "emulator" if self.is_sim else "rig")
        save_run_csv(path, exp.run, exp.kind, self.config, exp.params, summary, warnings + self._notes(), tags)
        return path

    def _save_table(self, kind: str, header: list[str], rows: list[list], params: dict,
                    run_path: str | None = None) -> Path:
        self.out_dir.mkdir(parents=True, exist_ok=True)
        meta = dict(params)
        if run_path:
            meta["run_csv"] = run_path  # the recording the segments refer to (TW-D4)
        meta.update({f"tag.{k}": v for k, v in self.tags.items()})
        meta.update({f"cfg.{k}": v for k, v in self.config.as_items().items()})
        path = self._unique(default_filename(kind + "_table", self.out_dir))
        save_table_csv(path, header, rows, meta)
        return path
