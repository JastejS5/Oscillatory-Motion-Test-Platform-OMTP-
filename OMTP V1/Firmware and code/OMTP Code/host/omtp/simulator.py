"""Software stand-in for the OMTP ESP32 firmware and the rig's physics.

Select the port "SIMULATOR" in the UI to use it. It speaks the same protocol
(docs/PROTOCOL.md), enforces the same limits (FW-3, FW-8) with the same
envelope maths (FW-7), and simulates the cart:

    m x'' + c x' + Fc sgn(x') + (k1 + k2) x = k1 x_wall

plus the AS5600 (quantization, fixed delay). Simulator-only commands:

    SIM_PLUCK <mm> [hold_s]           a "hand" displaces the cart, holds, releases
    SIM_SET <m> <k1> <k2> <c> [fc]    change the physical parameters
    SIM_INFO                          report them

It exists so the UI and the analyses can be exercised and tested without
hardware. It mirrors firmware/OMTP_Firmware/motion.cpp; keep them in step.
"""

from __future__ import annotations

import collections
import math
import threading
import time
from dataclasses import dataclass

from .chirp import ChirpProfile
from .config import FirmwareConfig
from .protocol import Flag, MotionState

PI = math.pi


@dataclass
class RigPhysics:
    m: float = 0.6  # kg
    k1: float = 90.0  # N/m
    k2: float = 90.0  # N/m
    c: float = 0.7  # N s/m
    fc: float = 0.01  # N (Coulomb, wheels + sensor loop)
    sensor_delay_s: float = 0.0004  # AS5600 filter + I2C read
    # mouse direction bias: moves in +x read (1 - b), moves in -x read (1 + b),
    # so x creeps by -b per mm travelled (see mousecorr.py). 0 = ideal mouse.
    mouse_bias: float = 0.0
    # with the driver disabled the spring pulls the wall onto its end stop at
    # +HOME_OFFSET_MM (config.h) with this time constant (0 = wall stays put)
    wall_release_tau_s: float = 0.6

    @property
    def wn(self) -> float:
        return math.sqrt((self.k1 + self.k2) / self.m)

    @property
    def zeta(self) -> float:
        return self.c / (2 * math.sqrt((self.k1 + self.k2) * self.m))


class RigSimulator:
    """Implements the Transport interface (read/write/close) of a serial port."""

    MAX_OUT_BYTES = 8 * 1024 * 1024

    def __init__(
        self,
        config: FirmwareConfig | None = None,
        physics: RigPhysics | None = None,
        realtime: bool = True,
        time_scale: float = 1.0,
        motor_present: bool = True,
    ):
        # motor_present=False impersonates "no ESP32 at all": used by the
        # "PC MOUSE ONLY" port, where only the PC mouse provides x.
        self.motor_present = motor_present
        self.name = "SIMULATOR" if motor_present else "PC MOUSE ONLY"
        self.cfg = config or FirmwareConfig.defaults()
        self.cfg.stepper_driver = "SIMULATED" if motor_present else "NONE"
        self.phys = physics or RigPhysics()
        self.time_scale = time_scale
        self._lock = threading.RLock()
        self._cv = threading.Condition(self._lock)
        self._out = bytearray()
        self._inbuf = bytearray()
        self._closed = False

        c = self.cfg
        self.dt = 1.0 / c.sample_rate_hz
        self.t_us = 0
        self.seq = 0
        # comms
        self.streaming = False
        self.div = 1
        self.wd_ms = c.host_timeout_ms
        self.last_rx_real: float | None = None
        self.wd_tripped = False
        # motion
        self.enabled = False
        self.zero_valid = False
        self.state = MotionState.DISABLED
        self.flags = int(Flag.MOTOR_ZERO_INVALID)
        self.m_pos = 0.0  # wall position [mm] (continuous)
        self.m_vel = 0.0  # [mm/s]
        self.m_steps = 0  # steps issued
        self.step_offset = 0  # ZERO_MOTOR offset (steps)
        self.ramp_target: float | None = None
        self.ramp_vmax = c.move_speed_mm_s
        self.ramp_amax = c.move_accel_mm_s2
        self.pending: str | None = None
        self.stopping_from_jog = False
        self.step_a = 0.0
        self.step_b = 0.0
        self.sine: dict | None = None
        # physics (SI units)
        self.cart_x = 0.0  # m, relative to equilibrium with the wall at 0
        self._wall_free = 0.0  # fractional steps of a free (driver off) wall slide
        # the wall starts centred (friendlier in the UI); after an explicit EN 0 / ESTOP the
        # spring pulls a free wall onto its end stop, as on the rig
        self._wall_released = False
        self.cart_v = 0.0
        self.sensor_zero_counts = 0
        # VL6180X stand-in: samples every TOF_PERIOD_MS, whole mm x scaling, ~1 mm noise,
        # mounted 90 mm from the cart's equilibrium
        self.sensor_source = "MOUSE"
        self.tof_present = motor_present
        self.tof_mm = 90
        self.tof_zero_mm = 90
        self._tof_next_us = 0
        self._tof_pending: int | None = None
        import random as _random

        self._rng = _random.Random(1)
        self.empty_reads = 0  # reads that found no output (sync point, see advance_synced)
        self.hand: dict | None = None
        nd = max(1, int(round(self.phys.sensor_delay_s / (self.dt / 4))))
        self._hist = collections.deque([0.0] * (nd + 1), maxlen=nd + 1)
        self._mouse_prev = 0.0  # delayed cart position at the last tick [m]
        self._mouse_acc = 0.0  # what the mouse has counted (with its direction bias) [m]

        self._boot_messages()
        self._thread = None
        if realtime:
            self._thread = threading.Thread(target=self._run, name="omtp-sim", daemon=True)
            self._thread.start()

    # ------------------------------------------------------------------
    #  Transport interface
    # ------------------------------------------------------------------
    def read(self, max_bytes: int) -> bytes:
        with self._cv:
            if not self._out and not self._closed:
                # the reader has processed everything written so far (a sync point
                # for advance_synced: deterministic fast simulation)
                self.empty_reads += 1
                self._cv.notify_all()
                self._cv.wait(0.05)
            n = min(len(self._out), max_bytes)
            data = bytes(self._out[:n])
            del self._out[:n]
            return data

    def write(self, data: bytes) -> None:
        with self._lock:
            self.last_rx_real = time.monotonic()
            self.wd_tripped = False
            self._inbuf.extend(data)
            while True:
                idx = -1
                for sep in (b"\n", b"\r"):
                    j = self._inbuf.find(sep)
                    if j >= 0 and (idx < 0 or j < idx):
                        idx = j
                if idx < 0:
                    break
                line = self._inbuf[:idx].decode("ascii", "replace").strip()
                del self._inbuf[: idx + 1]
                if line:
                    self._handle_line(line)
            self._cv.notify_all()

    def close(self) -> None:
        with self._cv:
            self._closed = True
            self._cv.notify_all()
        if self._thread is not None:
            self._thread.join(timeout=1.0)

    # ------------------------------------------------------------------
    #  Time
    # ------------------------------------------------------------------
    def output_pending(self) -> int:
        """Bytes written by the simulator that the host has not read yet."""
        with self._lock:
            return len(self._out)

    def advance_synced(self, seconds: float, timeout: float = 5.0) -> None:
        """advance(), then wait until the host's reader thread has read and
        processed all output (it comes back for more and finds nothing)."""
        with self._cv:
            n0 = self.empty_reads
        self.advance(seconds)
        with self._cv:
            self._cv.wait_for(lambda: self.empty_reads > n0 or self._closed, timeout)

    def advance(self, seconds: float) -> None:
        """Advance simulated time (used directly by tests with realtime=False)."""
        n = int(round(seconds / self.dt))
        with self._cv:
            for _ in range(n):
                self._tick()
            self._cv.notify_all()

    def _run(self) -> None:
        last = time.perf_counter()
        acc = 0.0
        while not self._closed:
            time.sleep(0.002)
            now = time.perf_counter()
            acc += (now - last) * self.time_scale
            last = now
            n = int(acc / self.dt)
            if n <= 0:
                continue
            n = min(n, 500)  # if the PC stalls, do not try to catch up forever
            acc -= n * self.dt
            acc = min(acc, self.dt)
            with self._cv:
                for _ in range(n):
                    self._tick()
                self._check_watchdog()
                self._cv.notify_all()

    # ------------------------------------------------------------------
    #  Output helpers
    # ------------------------------------------------------------------
    def _emit(self, line: str) -> None:
        self._out.extend(line.encode("ascii") + b"\n")
        if len(self._out) > self.MAX_OUT_BYTES:
            del self._out[: len(self._out) - self.MAX_OUT_BYTES]

    def _now_us(self) -> int:
        return self.t_us

    def _boot_messages(self) -> None:
        self._emit("")
        what = "SIMULATOR" if self.motor_present else "NO ESP32 - PC mouse only, no motor"
        self._emit(f"# OMTP firmware 2.2.0 (protocol 4) [{what}]. Type HELP for commands.")
        self._print_config()
        self._emit("READY OMTP 2.2.0 4")
        if self.motor_present:
            self._emit(
                "EVT SENSOR status=CONNECTED vid=0x0000 pid=0x0000 speed=FULL interval_ms=1 protocol=REPORT "
                "bits=16 axis=Y"
            )
        else:
            self.flags |= int(Flag.SENSOR_NOT_CONNECTED)
            self._emit("EVT SENSOR status=DISCONNECTED")
        if self.motor_present:
            self._emit("EVT TOF status=FOUND scaling=2 period_ms=20 max_range_mm=510")
        else:
            self._emit("EVT TOF status=NOT_FOUND sda=8 scl=9")

    def _print_config(self) -> None:
        c = self.cfg
        self._emit("CFG_BEGIN")
        for k, v in c.as_items().items():
            self._emit(f"CFG {k} {v}")
        self._emit("CFG_END")

    # ------------------------------------------------------------------
    #  Units
    # ------------------------------------------------------------------
    def _steps(self, mm: float) -> int:
        return int(round(mm * self.cfg.steps_per_mm))

    def _mm(self, steps: int) -> float:
        return steps * self.cfg.mm_per_step

    def _xcmd_mm(self) -> float:
        return self._mm(self.m_steps - self.step_offset)

    def _set_state(self, ns: MotionState) -> None:
        if ns != self.state:
            old = self.state
            self.state = ns
            self._emit(f"EVT STATE from={int(old)} to={int(ns)} name={ns.name}")

    def _set_zero_valid(self, v: bool) -> None:
        self.zero_valid = v
        if v:
            self.flags &= ~int(Flag.MOTOR_ZERO_INVALID)
        else:
            self.flags |= int(Flag.MOTOR_ZERO_INVALID)

    # ------------------------------------------------------------------
    #  Command handling (mirrors comms.cpp + motion.cpp)
    # ------------------------------------------------------------------
    def _handle_line(self, line: str) -> None:
        toks = line.replace(",", " ").split()
        if not toks or toks[0].startswith("#"):
            return
        cmd = toks[0].upper()
        if cmd == "SENSOR":
            word = toks[1].upper() if len(toks) > 1 else ""
            if word == "":
                self._emit(f"OK SENSOR source={self.sensor_source}")
            elif word == "MOUSE":
                self.sensor_source = "MOUSE"
                self._emit("OK SENSOR source=MOUSE")
            elif word == "TOF":
                if not self.tof_present:
                    self._emit("ERR SENSOR TOF_NOT_FOUND sda=8 scl=9")
                else:
                    self.sensor_source = "TOF"
                    self._emit("OK SENSOR source=TOF")
            else:
                self._emit("ERR SENSOR BAD_ARGS expected=MOUSE|TOF")
            return
        args: list[float] = []
        bad = False
        for t in toks[1:]:
            try:
                v = float(t)
                if not math.isfinite(v):
                    raise ValueError
                args.append(v)
            except ValueError:
                bad = True
        if cmd == "PING":
            return
        if cmd in ("HELP", "?"):
            self._emit("# OMTP simulator: see docs/PROTOCOL.md (plus SIM_PLUCK, SIM_SET, SIM_INFO)")
            return
        if bad or len(args) > 5:  # CHIRP has 4, SIM_SET up to 5
            self._emit(f"ERR {cmd} BAD_ARGS")
            return
        handler = getattr(self, f"_cmd_{cmd.lower()}", None)
        if handler is None:
            self._emit(f"ERR {cmd} UNKNOWN_COMMAND")
            return
        handler(args)

    def _cmd_get_config(self, a):
        self._print_config()

    def _cmd_version(self, a):
        self._emit("OK VERSION fw=2.2.0 protocol=4")

    def _cmd_status(self, a):
        sensor = "CONNECTED" if self.motor_present else "DISCONNECTED"
        self._emit(
            f"STATUS state={int(self.state)} state_name={self.state.name} enabled={int(self.enabled)} "
            f"zero_valid={int(self.zero_valid)} x_cmd={self._xcmd_mm():.4f} x={self._sensor_mm():.4f} "
            f"flags={self.flags} sensor={sensor} vid=0x0000 pid=0x0000 interval_ms=1 reports={self.seq} "
            f"usb_errors=0 telemetry_drops=0 "
            f"event_drops=0 streaming={int(self.streaming)} div={self.div} wd_ms={self.wd_ms} "
            f"uptime_ms={self.t_us // 1000}"
        )

    def _cmd_stream(self, a):
        if not a:
            self._emit("ERR STREAM BAD_ARGS")
            return
        self.streaming = a[0] != 0
        self.div = int(min(a[1], 10000)) if len(a) > 1 and a[1] >= 1 else 1
        self._emit(f"OK STREAM on={int(self.streaming)} div={self.div}")

    def _cmd_wd(self, a):
        if not a or a[0] < 0:
            self._emit("ERR WD BAD_ARGS")
            return
        self.wd_ms = 0 if a[0] == 0 else int(min(max(round(a[0]), 100), 600000))
        self._emit(f"OK WD ms={self.wd_ms}")

    def _cmd_sensor(self, a):
        pass  # handled in _handle_line (takes a word, not a number)

    def _cmd_zero_sensor(self, a):
        self.tof_zero_mm = self.tof_mm
        self.sensor_zero_counts = self._sensor_counts_raw()
        self._emit("OK ZERO_SENSOR")
        self._emit("EVT ZERO_SENSOR")

    def _cmd_clear_faults(self, a):
        latched = int(Flag.SENSOR_SATURATED | Flag.HOST_TIMEOUT | Flag.TELEMETRY_OVERFLOW | Flag.TRAJ_UNDERRUN)
        self.flags &= ~latched
        self._emit("OK CLEAR_FAULTS")

    # --- motion ---------------------------------------------------------
    def _require(self, name: str, zero: bool) -> bool:
        if not self.enabled:
            self._emit(f"ERR {name} DRIVER_DISABLED")
            return False
        if zero and not self.zero_valid:
            self._emit(f"ERR {name} ZERO_INVALID")
            return False
        return True

    def _busy(self, name: str) -> None:
        self._emit(f"ERR {name} BUSY state={self.state.name}")

    def _clamp_pos(self, param: str, mm: float) -> float:
        lim = self.cfg.travel_limit_mm
        if abs(mm) > lim:
            applied = math.copysign(lim, mm)
            self._emit(f"EVT CLAMP param={param} requested={mm:.4f} applied={applied:.4f} reason=TRAVEL_LIMIT")
            return applied
        return mm

    def _halt(self) -> None:
        self.ramp_target = None
        self.m_vel = 0.0
        self.sine = None
        self.pending = None

    def _start_move(self, target_mm: float, v: float, a: float, vmax: float | None = None, amax: float | None = None) -> None:
        lim = self.cfg.travel_limit_mm
        self.ramp_target = max(-lim, min(lim, target_mm)) if math.isfinite(target_mm) else target_mm
        self.ramp_vmax = min(v, self.cfg.max_speed_mm_s if vmax is None else vmax)
        self.ramp_amax = min(a, self.cfg.max_accel_mm_s2 if amax is None else amax)

    def _cmd_en(self, a):
        if len(a) != 1:
            self._emit("ERR EN BAD_ARGS")
            return
        if not self.motor_present:
            self._emit("ERR EN NO_MOTOR detail=no_ESP32_connected_PC_mouse_only")
            return
        if a[0] != 0:
            if not self.enabled:
                self._halt()
                self.step_offset = self.m_steps  # firmware: setCurrentPosition(0)
                self.m_pos = 0.0
                self.enabled = True
                self._set_zero_valid(False)
                self._set_state(MotionState.IDLE)
            self._emit(f"EVT DRIVER enabled=1 zero_valid={int(self.zero_valid)}")
            self._emit("OK EN enabled=1")
        else:
            active = self.state not in (MotionState.DISABLED, MotionState.IDLE)
            self._halt()
            self.enabled = False
            self._wall_released = True
            self._set_zero_valid(False)
            if active:
                self._emit("EVT STOPPING reason=DISABLE")
            self._set_state(MotionState.DISABLED)
            self._emit("EVT DRIVER enabled=0 zero_valid=0")
            self._emit("OK EN enabled=0")

    def _cmd_zero_motor(self, a):
        if not self._require("ZERO_MOTOR", False):
            return
        if self.state != MotionState.IDLE:
            self._busy("ZERO_MOTOR")
            return
        self.step_offset = self.m_steps
        self.m_pos = 0.0
        self._set_zero_valid(True)
        self._emit("EVT ZERO_MOTOR")
        self._emit("OK ZERO_MOTOR")

    def _cmd_jog(self, a):
        if len(a) != 1:
            self._emit("ERR JOG BAD_ARGS")
            return
        d = 1 if a[0] > 0.5 else (-1 if a[0] < -0.5 else 0)
        if d == 0:
            if self.state == MotionState.JOG:
                self._stop_ramp()
                self.stopping_from_jog = True
                self._set_state(MotionState.STOPPING)
            self._emit("OK JOG dir=0")
            return
        if not self._require("JOG", False):
            return
        if self.state == MotionState.STEP_ARMED:
            self.pending = None
            self._emit("EVT STEP_CANCELLED")
            self._set_state(MotionState.IDLE)
        if not (
            self.state in (MotionState.IDLE, MotionState.JOG)
            or (self.state == MotionState.STOPPING and self.stopping_from_jog)
        ):
            self._busy("JOG")
            return
        c = self.cfg
        if self.zero_valid:
            target = d * c.travel_limit_mm
            if (d > 0 and self._xcmd_mm() >= target - 1e-9) or (d < 0 and self._xcmd_mm() <= target + 1e-9):
                if self.state == MotionState.JOG:
                    self._stop_ramp()
                    self.stopping_from_jog = True
                    self._set_state(MotionState.STOPPING)
                self._emit(f"EVT LIMIT x_cmd={self._xcmd_mm():.4f}")
                self._emit(f"OK JOG dir={d} at_limit=1")
                return
            self._start_move(target, c.jog_speed_mm_s, c.move_accel_mm_s2)
        else:
            self._start_move(d * math.inf, c.jog_speed_mm_s, c.move_accel_mm_s2)
            self._emit("EVT JOG_UNLIMITED")
        self.stopping_from_jog = False
        self._set_state(MotionState.JOG)
        self._emit(f"OK JOG dir={d}")

    def _cmd_goto(self, a):
        if not self._require("GOTO", True):
            return
        if self.state != MotionState.IDLE:
            self._busy("GOTO")
            return
        if not 1 <= len(a) <= 2:
            self._emit("ERR GOTO BAD_ARGS")
            return
        x = self._clamp_pos("x", a[0])
        v = self.cfg.move_speed_mm_s
        if len(a) == 2:
            if a[1] <= 0:
                self._emit("ERR GOTO BAD_ARGS detail=SPEED_MUST_BE_POSITIVE")
                return
            v = a[1]
            if v > self.cfg.max_speed_mm_s:
                self._emit(
                    f"EVT CLAMP param=speed requested={v:.4f} applied={self.cfg.max_speed_mm_s:.4f} reason=MAX_SPEED"
                )
                v = self.cfg.max_speed_mm_s
        xq = self._mm(self._steps(x))
        self._start_move(xq, v, self.cfg.move_accel_mm_s2)
        self.pending = None
        self._set_state(MotionState.MOVING)
        self._emit(f"OK GOTO x={xq:.4f} speed={v:.4f}")

    def _cmd_step(self, a):
        if not self._require("STEP", True):
            return
        if self.state not in (MotionState.IDLE, MotionState.STEP_ARMED):
            self._busy("STEP")
            return
        if len(a) != 2:
            self._emit("ERR STEP BAD_ARGS")
            return
        A = self._mm(self._steps(self._clamp_pos("a", a[0])))
        B = self._mm(self._steps(self._clamp_pos("b", a[1])))
        if self._steps(A) == self._steps(B):
            self._emit("ERR STEP BAD_ARGS detail=A_EQUALS_B")
            return
        self.step_a, self.step_b = A, B
        self._emit(f"OK STEP a={A:.4f} b={B:.4f}")
        if self._steps(self._xcmd_mm()) == self._steps(A):
            self.pending = None
            self._arm_step()
        else:
            self._start_move(A, self.cfg.move_speed_mm_s, self.cfg.move_accel_mm_s2)
            self.pending = "ARM_STEP"
            self._set_state(MotionState.MOVING)

    def _arm_step(self):
        self._set_state(MotionState.STEP_ARMED)
        self._emit(f"EVT STEP_ARMED a={self.step_a:.4f} b={self.step_b:.4f}")

    def _cmd_start(self, a):
        if self.state != MotionState.STEP_ARMED:
            self._emit(f"ERR START NOT_ARMED state={self.state.name}")
            return
        c = self.cfg
        if len(a) > 2:
            self._emit(f"ERR START BAD_ARGS expected=0..2 got={len(a)}")
            return
        v = a[0] if len(a) >= 1 else c.max_speed_mm_s
        acc = a[1] if len(a) >= 2 else c.max_accel_mm_s2
        if not (v > 0 and acc > 0):
            self._emit("ERR START BAD_ARGS detail=SPEED_AND_ACCEL_MUST_BE_POSITIVE")
            return
        if v > c.step_max_speed_mm_s:
            self._emit(f"EVT CLAMP param=speed requested={v:.4f} applied={c.step_max_speed_mm_s:.4f} reason=STEP_MAX_SPEED")
            v = c.step_max_speed_mm_s
        negative = self.step_b < self.step_a  # v7: against the spring
        a_max = c.step_max_accel_neg_mm_s2 if negative else c.step_max_accel_mm_s2
        if acc > a_max:
            reason = "STEP_MAX_ACCEL_NEG" if negative else "STEP_MAX_ACCEL"
            self._emit(f"EVT CLAMP param=accel requested={acc:.4f} applied={a_max:.4f} reason={reason}")
            acc = a_max
        self._start_move(self.step_b, v, acc, c.step_max_speed_mm_s, a_max)
        self._set_state(MotionState.STEP_MOVING)
        self._emit(
            f"EVT STEP_START t_us={self.t_us} a={self.step_a:.4f} b={self.step_b:.4f} "
            f"speed={v:.4f} accel={acc:.4f}"
        )
        self._emit("OK START")

    def _cmd_sine(self, a):
        if not self._require("SINE", True):
            return
        if self.state != MotionState.IDLE:
            self._busy("SINE")
            return
        if not 2 <= len(a) <= 3:
            self._emit("ERR SINE BAD_ARGS")
            return
        amp, f = a[0], a[1]
        c = self.cfg
        if not (f > 0) or f > c.sine_max_freq_hz:
            self._emit(f"ERR SINE OUT_OF_RANGE param=f min=0 max={c.sine_max_freq_hz:.4f}")
            return
        if not amp > 0:
            self._emit("ERR SINE BAD_ARGS detail=AMPLITUDE_MUST_BE_POSITIVE")
            return
        cycles = 0
        if len(a) == 3:
            if a[2] < 0 or a[2] > 1e6:
                self._emit("ERR SINE BAD_ARGS detail=CYCLES_OUT_OF_RANGE")
                return
            cycles = int(round(a[2]))
            if cycles == 0 and a[2] > 0:
                cycles = 1
        amax, reason = c.max_sine_amplitude(f)
        if amp > amax:
            self._emit(f"EVT CLAMP param=amp requested={amp:.4f} applied={amax:.4f} reason={reason}")
            amp = amax
        if amp < c.mm_per_step:
            self._emit(f"ERR SINE OUT_OF_RANGE param=amp detail=BELOW_ONE_STEP max={amax:.4f}")
            return
        ramp = c.sine_ramp_cycles / f
        self.sine = {
            "amp": amp,
            "f": f,
            "w": 2 * PI * f,
            "cycles": cycles,
            "ramp": ramp,
            "steady_end": ramp + cycles / f,
            "t": 0.0,
            "down": None,
        }
        self._emit(f"OK SINE amp={amp:.4f} f={f:.4f} cycles={cycles}")
        if self._steps(self._xcmd_mm()) != 0:
            self._start_move(0.0, c.move_speed_mm_s, c.move_accel_mm_s2)
            self.pending = "START_SINE"
            self._set_state(MotionState.MOVING)
        else:
            self._begin_sine()

    def _begin_sine(self):
        self.ramp_target = None
        self.m_vel = 0.0
        self._set_state(MotionState.SINE_RAMP_UP)
        s = self.sine
        ch = s.get("chirp")
        if ch is not None:
            self._emit(
                f"EVT CHIRP_START t_us={self.t_us} f0={ch.f0:.4f} f1={ch.f1:.4f} rate={ch.rate:.4f} "
                f"amp_f0={ch.amp(ch.f0):.4f} amp_f1={ch.amp(ch.f1):.4f} ramp_s={ch.ramp_s:.4f} sweep_s={ch.sweep_s:.4f}"
            )
        else:
            self._emit(f"EVT SINE_START t_us={self.t_us} amp={s['amp']:.4f} f={s['f']:.4f} cycles={s['cycles']}")

    def _cmd_chirp(self, a):
        if not self._require("CHIRP", True):
            return
        if self.state != MotionState.IDLE:
            self._busy("CHIRP")
            return
        if len(a) != 4:
            self._emit("ERR CHIRP BAD_ARGS expected=amp_mm,f0_hz,f1_hz,rate_hz_per_s")
            return
        amp, f0, f1, rate = a
        c = self.cfg
        if not (f0 > 0 and f1 > 0) or f0 > c.sine_max_freq_hz or f1 > c.sine_max_freq_hz:
            self._emit(f"ERR CHIRP OUT_OF_RANGE param=f min=0 max={c.sine_max_freq_hz:.4f}")
            return
        if abs(f1 - f0) < 0.01:
            self._emit("ERR CHIRP BAD_ARGS detail=F0_EQUALS_F1_use_SINE")
            return
        if not (rate > 0) or rate > c.chirp_max_rate_hz_s:
            self._emit(f"ERR CHIRP OUT_OF_RANGE param=rate min=0 max={c.chirp_max_rate_hz_s:.4f}")
            return
        if not amp > 0:
            self._emit("ERR CHIRP BAD_ARGS detail=AMPLITUDE_MUST_BE_POSITIVE")
            return
        ch = ChirpProfile.from_config(c, amp, f0, f1, rate)
        a0, a1 = ch.amp(f0), ch.amp(f1)
        a_min = min(a0, a1)
        if a_min < 2 * c.mm_per_step:
            self._emit(f"ERR CHIRP OUT_OF_RANGE param=amp detail=AMPLITUDE_BELOW_TWO_STEPS_AT_TOP_FREQUENCY amp_min={a_min:.4f}")
            return
        if amp > a_min * 1.0001:
            self._emit(
                f"EVT CLAMP param=amp requested={amp:.4f} applied={a_min:.4f} reason=FREQUENCY_LIMIT "
                f"amp_f0={a0:.4f} amp_f1={a1:.4f}"
            )
        self.sine = {"amp": a0, "f": f0, "w": 2 * PI * f0, "cycles": 0, "ramp": ch.ramp_s,
                     "steady_end": 0.0, "t": 0.0, "down": None, "chirp": ch}
        self._emit(
            f"OK CHIRP amp_f0={a0:.4f} amp_f1={a1:.4f} f0={f0:.4f} f1={f1:.4f} rate={rate:.4f} "
            f"duration_s={ch.duration_s:.3f}"
        )
        if self._steps(self._xcmd_mm()) != 0:
            self._start_move(0.0, c.move_speed_mm_s, c.move_accel_mm_s2)
            self.pending = "START_SINE"
            self._set_state(MotionState.MOVING)
        else:
            self._begin_sine()

    def _envelope(self, t: float) -> tuple[float, float]:
        s = self.sine
        T = s["ramp"]
        if s["down"] is not None:
            t0, e0, de0 = s["down"]
            T = s.get("down_T", T)
            u = (t - t0) / T
            if u >= 1:
                return 0.0, 0.0
            u = max(u, 0.0)
            h00 = 2 * u**3 - 3 * u**2 + 1
            h10 = u**3 - 2 * u**2 + u
            dh00 = (6 * u**2 - 6 * u) / T
            dh10 = (3 * u**2 - 4 * u + 1) / T
            return h00 * e0 + h10 * T * de0, dh00 * e0 + dh10 * T * de0
        if t < T:
            v = PI * t / T
            return 0.5 * (1 - math.cos(v)), 0.5 * PI / T * math.sin(v)
        return 1.0, 0.0

    def _begin_ramp_down(self, t_d: float, reason: str) -> None:
        s = self.sine
        if s["down"] is not None:
            return
        e0, de0 = self._envelope(t_d)
        s["down"] = (t_d, e0, de0)
        s["down_T"] = s["ramp"]
        if s.get("chirp") is not None:
            f, _ = s["chirp"].freq_phase(t_d)
            s["down_T"] = self.cfg.sine_ramp_cycles / f  # the sweep keeps running while ramping down
        self._set_state(MotionState.SINE_RAMP_DOWN)
        self._emit(f"EVT SINE_RAMP_DOWN t_us={self.t_us} reason={reason}")

    def _stop_ramp(self) -> None:
        """Ramp-generator stop: brake to standstill with the move's acceleration."""
        if self.ramp_target is None:
            return
        v = self.m_vel
        d = v * v / (2 * self.ramp_amax) if self.ramp_amax > 0 else 0.0
        self.ramp_target = self.m_pos + math.copysign(d, v) if v != 0 else self.m_pos

    def _cmd_stop(self, a, reason: str = "STOP"):
        st = self.state
        if st in (MotionState.JOG, MotionState.MOVING, MotionState.STEP_MOVING):
            self.stopping_from_jog = st == MotionState.JOG
            self._stop_ramp()
            self.pending = None
            self._set_state(MotionState.STOPPING)
            self._emit(f"EVT STOPPING reason={reason}")
        elif st == MotionState.STEP_ARMED:
            self.pending = None
            self._set_state(MotionState.IDLE)
            self._emit("EVT STEP_CANCELLED")
        elif st in (MotionState.SINE_RAMP_UP, MotionState.SINE_STEADY):
            self._begin_ramp_down(self.sine["t"], reason)
            self._emit(f"EVT STOPPING reason={reason}")
        if reason == "STOP":
            self._emit("OK STOP")

    def _cmd_estop(self, a):
        active = self.state not in (MotionState.DISABLED, MotionState.IDLE)
        self._halt()
        self.enabled = False
        self._wall_released = True
        self._set_zero_valid(False)
        if active:
            self._emit("EVT STOPPING reason=ESTOP")
        self._set_state(MotionState.DISABLED)
        self._emit("EVT DRIVER enabled=0 zero_valid=0")
        self._emit("OK ESTOP")

    # --- simulator-only ---------------------------------------------------
    def _cmd_sim_pluck(self, a):
        if not a:
            self._emit("ERR SIM_PLUCK BAD_ARGS")
            return
        d = a[0] * 1e-3
        hold = a[1] if len(a) > 1 else 1.0
        self.hand = {"t": 0.0, "x0": self.cart_x, "x1": self.cart_x + d, "move": 0.4, "hold": hold}
        self._emit(f"OK SIM_PLUCK mm={a[0]:.3f} hold_s={hold:.2f}")

    def _cmd_sim_set(self, a):
        if len(a) < 4:
            self._emit("ERR SIM_SET BAD_ARGS")
            return
        p = self.phys
        p.m, p.k1, p.k2, p.c = a[0], a[1], a[2], a[3]
        if len(a) > 4:
            p.fc = a[4]
        self._emit(f"OK SIM_SET m={p.m} k1={p.k1} k2={p.k2} c={p.c} fc={p.fc}")

    def _cmd_sim_info(self, a):
        p = self.phys
        self._emit(
            f"OK SIM_INFO m={p.m} k1={p.k1} k2={p.k2} c={p.c} fc={p.fc} wn={p.wn:.4f} "
            f"zeta={p.zeta:.5f} delay_s={p.sensor_delay_s}"
        )

    # ------------------------------------------------------------------
    #  One sample period
    # ------------------------------------------------------------------
    def _check_watchdog(self) -> None:
        if self.wd_ms <= 0 or self.last_rx_real is None or self.wd_tripped:
            return
        silence = (time.monotonic() - self.last_rx_real) * 1000.0
        if silence <= self.wd_ms:
            return
        if self.state not in (
            MotionState.JOG,
            MotionState.MOVING,
            MotionState.STEP_MOVING,
            MotionState.SINE_RAMP_UP,
            MotionState.SINE_STEADY,
        ):
            return
        self.wd_tripped = True
        self.flags |= int(Flag.HOST_TIMEOUT)
        self._emit(f"EVT HOST_TIMEOUT silence_ms={int(silence)}")
        self._cmd_stop([], reason="HOST_TIMEOUT")

    def _ramp_step(self, dt: float) -> bool:
        """Advance the ramp move; True when it has finished."""
        if self.ramp_target is None:
            return True
        pos, vel, vmax, amax = self.m_pos, self.m_vel, self.ramp_vmax, self.ramp_amax
        target = self.ramp_target
        d = target - pos
        if abs(d) < 1e-9 and abs(vel) < 1e-9:
            self.ramp_target = None
            return True
        direction = math.copysign(1.0, d)
        stop_dist = vel * vel / (2 * amax)
        if vel * direction < 0:
            vel += direction * amax * dt
        elif math.isfinite(d) and abs(d) <= stop_dist + abs(vel) * dt:
            a_req = vel * vel / (2 * max(abs(d), 1e-9))
            vel -= direction * min(a_req, amax * 1.05) * dt
            if vel * direction < 0:
                vel = 0.0
        else:
            vel += direction * amax * dt
            vel = max(-vmax, min(vmax, vel))
        new = pos + vel * dt
        if math.isfinite(target) and ((target - new) * direction <= 0 or (abs(target - new) < 1e-6 and abs(vel) < amax * dt)):
            new, vel = target, 0.0
            self.m_pos, self.m_vel = new, vel
            self.ramp_target = None
            return True
        self.m_pos, self.m_vel = new, vel
        return False

    def _motion_update(self) -> None:
        dt = self.dt
        st = self.state
        if st in (MotionState.JOG, MotionState.MOVING, MotionState.STEP_MOVING, MotionState.STOPPING):
            done = self._ramp_step(dt)
            lim = self.cfg.travel_limit_mm
            if self.zero_valid and abs(self.m_pos) > lim:  # never past the limit
                self.m_pos = math.copysign(lim, self.m_pos)
            if done:
                if st == MotionState.JOG:
                    if self.zero_valid and abs(self._xcmd_mm()) >= self.cfg.travel_limit_mm - 1e-9:
                        self._emit(f"EVT LIMIT x_cmd={self._xcmd_mm():.4f}")
                    self._set_state(MotionState.IDLE)
                elif st == MotionState.MOVING:
                    p, self.pending = self.pending, None
                    if p == "ARM_STEP":
                        self._arm_step()
                    elif p == "START_SINE":
                        self._begin_sine()
                    else:
                        self._set_state(MotionState.IDLE)
                elif st == MotionState.STEP_MOVING:
                    self._emit(f"EVT STEP_DONE t_us={self.t_us} x_cmd={self._xcmd_mm():.4f}")
                    self._set_state(MotionState.IDLE)
                else:
                    self.stopping_from_jog = False
                    self._set_state(MotionState.IDLE)
        elif st in (MotionState.SINE_RAMP_UP, MotionState.SINE_STEADY, MotionState.SINE_RAMP_DOWN):
            s = self.sine
            s["t"] += dt
            t = s["t"]
            if s["down"] is None:
                if st == MotionState.SINE_RAMP_UP and t >= s["ramp"]:
                    self._set_state(MotionState.SINE_STEADY)
                    self._emit(f"EVT SINE_STEADY t_us={self.t_us}")
                if s["cycles"] > 0 and t >= s["steady_end"]:
                    self._begin_ramp_down(s["steady_end"], "CYCLES_DONE")
                ch = s.get("chirp")
                if ch is not None and t >= ch.ramp_s + ch.sweep_s:
                    self._begin_ramp_down(ch.ramp_s + ch.sweep_s, "SWEEP_DONE")
            e, _ = self._envelope(t)
            ch = s.get("chirp")
            if ch is not None:
                f, cyc = ch.freq_phase(t)
                self.m_pos = ch.amp(f) * e * math.sin(2 * PI * (cyc - math.floor(cyc)))
            else:
                self.m_pos = s["amp"] * e * math.sin(s["w"] * t)
            if s["down"] is not None and t >= s["down"][0] + s.get("down_T", s["ramp"]):
                self.m_pos = 0.0
                self.sine = None
                self._set_state(MotionState.IDLE)
                self.m_steps = self.step_offset
                self._emit(f"EVT SINE_DONE t_us={self.t_us} x_cmd=0.0000")
        if self.enabled:
            # m_pos is relative to the motor zero; m_steps is the absolute step count.
            self.m_steps = self.step_offset + self._steps(self.m_pos)
        elif self._wall_released and self.phys.wall_release_tau_s > 0 and self.cfg.home_offset_mm > 0:
            # driver off: the spring pulls the wall onto its end stop (as on the rig). The
            # firmware's step counter does not see this, so x_cmd (m_steps - step_offset) is frozen.
            stop = self._steps(self.cfg.home_offset_mm)
            self._wall_free += (stop - self.m_steps) * (1.0 - math.exp(-dt / self.phys.wall_release_tau_s))
            move = int(self._wall_free)
            self._wall_free -= move
            if abs(stop - self.m_steps - move) <= self._steps(0.5):  # contact: the stop holds it there
                move, self._wall_free = stop - self.m_steps, 0.0
            self.m_steps += move
            self.step_offset += move
        at_lim = self.zero_valid and abs(self._xcmd_mm()) >= self.cfg.travel_limit_mm - 1e-9
        if at_lim:
            self.flags |= int(Flag.AT_TRAVEL_LIMIT)
        else:
            self.flags &= ~int(Flag.AT_TRAVEL_LIMIT)

    def _wall_m(self) -> float:
        """Physical wall displacement [m] about the cart's equilibrium position."""
        return self.m_steps * self.cfg.mm_per_step * 1e-3

    def _stepper(self, h: float):
        p = self.phys
        key = (p.m, p.k1, p.k2, p.c, p.fc, h)
        if getattr(self, "_stepper_key", None) != key:
            from .analysis.model import ExactStepper, OscillatorModel

            self._stepper_obj = ExactStepper(OscillatorModel(p.m, p.k1, p.k2, p.c, p.fc), h)
            self._stepper_key = key
        return self._stepper_obj

    def _physics(self, wall0: float, wall1: float) -> None:
        sub = 4
        h = self.dt / sub
        stepper = self._stepper(h)
        for i in range(sub):
            if self.hand is not None:
                hd = self.hand
                hd["t"] += h
                if hd["t"] < hd["move"]:
                    u = hd["t"] / hd["move"]
                    x = hd["x0"] + (hd["x1"] - hd["x0"]) * 0.5 * (1 - math.cos(PI * u))
                    self.cart_v = (x - self.cart_x) / h
                    self.cart_x = x
                elif hd["t"] < hd["move"] + hd["hold"]:
                    self.cart_x, self.cart_v = hd["x1"], 0.0
                else:
                    self.hand = None
                    self.cart_v = 0.0
                    self._emit(f"EVT SIM_RELEASED t_us={self.t_us}")
                self._hist.append(self.cart_x)
                continue
            u_mid = wall0 + (wall1 - wall0) * (i + 0.5) / sub
            self.cart_x, self.cart_v = stepper.step(self.cart_x, self.cart_v, u_mid)
            self._hist.append(self.cart_x)

    def _mouse_update(self) -> None:
        delayed = self._hist[0]  # oldest entry = sensor_delay_s ago
        d = delayed - self._mouse_prev
        self._mouse_prev = delayed
        self._mouse_acc += d - self.phys.mouse_bias * abs(d)

    def _sensor_counts_raw(self) -> int:
        return int(round(self._mouse_acc * 1e3 / self.cfg.mm_per_count))

    def _sensor_mm(self) -> float:
        if self.sensor_source == "TOF":
            c = self.cfg
            return (self.tof_mm - self.tof_zero_mm) * c.tof_direction * c.tof_gain
        return (self._sensor_counts_raw() - self.sensor_zero_counts) * self.cfg.mm_per_count

    def _tof_update(self) -> None:
        """A measurement starts each period and is published one period later."""
        if self.t_us < self._tof_next_us:
            return
        c = self.cfg
        self._tof_next_us = self.t_us + c.tof_period_ms * 1000
        if self._tof_pending is not None:
            self.tof_mm = self._tof_pending
        d = 90.0 + self.cart_x * 1e3 + self._rng.gauss(0.0, 0.8)
        self._tof_pending = int(round(d / c.tof_range_scaling)) * c.tof_range_scaling

    def _tick(self) -> None:
        self.t_us += int(round(self.dt * 1e6))
        wall0 = self._wall_m()
        self._motion_update()
        wall1 = self._wall_m()
        self._physics(wall0, wall1)
        self._mouse_update()
        if self.tof_present:
            self._tof_update()
        if self.streaming and self.seq % self.div == 0:
            self._emit(
                f"D,{self.seq},{self.t_us},{self._xcmd_mm():.4f},{self._sensor_mm():.4f},"
                f"{int(self.enabled)},{int(self.state)},{self.flags}"
            )
        self.seq += 1
