"""Test procedures (Qt-free): free response, step input, sine, stepped-sine sweep.

Each experiment is driven by two calls from its owner (the UI timer, or a
test loop):

    exp.on_message(msg)   for every non-telemetry message from the link
    exp.poll()            periodically (~20 Hz); reads telemetry from the buffer

and exposes `status` (text for the operator), `done`, `error`, `result` and
`run` (the recorded telemetry, for plotting and CSV export).
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from enum import Enum, auto

import numpy as np

from . import protocol as P
from .analysis import (
    OscillatorModel,
    SineResult,
    SteadyStateDetector,
    analyze_free_response,
    analyze_sine,
    analyze_chirp,
    analyze_step_response,
    moving_average,
)
from .chirp import ChirpProfile
from .buffer import Run
from .link import DeviceLink


class Experiment:
    kind = "experiment"

    def __init__(self, link: DeviceLink):
        self.link = link
        self.buffer = link.buffer
        self.cfg = link.config
        self.status = "idle"
        self.done = False
        self.error: str | None = None
        self.result = None
        self.run: Run | None = None
        self.params: dict = {}
        self.notes: list[str] = []
        self._i0 = self.buffer.total
        # Moving-average length applied to x before analysis (1 = off). Set by
        # the UI ("use smoothing for analysis"); centred, so no phase shift.
        self.smooth_samples = 1

    # -- to override --------------------------------------------------
    def start(self) -> None: ...

    def cancel(self) -> None:
        if not self.done:
            self._fail("cancelled")

    def on_message(self, msg) -> None: ...

    def poll(self) -> None: ...

    # -- helpers -------------------------------------------------------
    def _send(self, line: str) -> None:
        self.link.send(line)

    def _fail(self, why: str) -> None:
        self.error = why
        self.status = f"stopped: {why}"
        self.done = True

    def _latest_state(self) -> int | None:
        row = self.buffer.last()
        return None if row is None else int(row[5])

    def _latest_t(self) -> float | None:
        row = self.buffer.last()
        return None if row is None else float(row[1])

    def _smooth(self, x):
        return moving_average(x, self.smooth_samples) if self.smooth_samples > 1 else x

    def _window(self, seconds: float) -> Run:
        w = self.buffer.latest_seconds(seconds)
        if self.smooth_samples > 1 and len(w):
            w.x = self._smooth(w.x)
        return w

    def _record(self, t_from: float | None = None) -> Run:
        run = self.buffer.range(self._i0)
        if t_from is not None and len(run):
            run = run.between(t_from, run.t[-1])
        if self.smooth_samples > 1 and len(run):
            run.x = self._smooth(run.x)
            self.params["smoothing_samples"] = self.smooth_samples
        return run


# ======================================================================
#  Free response (UI-6, UI-7; analysis Sec. 6.2)
# ======================================================================
class FreePhase(Enum):
    WAIT_DISPLACE = auto()
    HELD = auto()
    DECAYING = auto()
    DONE = auto()


class FreeResponseExperiment(Experiment):
    kind = "free"

    def __init__(
        self,
        link: DeviceLink,
        mass_kg: float | None,
        threshold_mm: float = 0.2,
        displace_mm: float = 1.0,
        max_record_s: float = 60.0,
    ):
        super().__init__(link)
        self.mass_kg = mass_kg
        self.threshold_mm = threshold_mm
        self.displace_mm = max(displace_mm, 3 * threshold_mm)
        self.max_record_s = max_record_s
        self.phase = FreePhase.WAIT_DISPLACE
        self.x_rest = 0.0
        self.sign = 1.0
        self.t_cross: float | None = None
        self.params = {"mass_kg": mass_kg, "threshold_mm": threshold_mm}

    def start(self) -> None:
        recent = self.buffer.latest_seconds(0.5)
        if len(recent) == 0:
            self._fail("no telemetry")
            return
        self.x_rest = float(np.mean(recent.x))
        self._i0 = self.buffer.total - len(recent)
        self.status = "Armed: displace the cart by hand, hold it, then release."

    def finish_now(self) -> None:
        """Operator pressed 'Stop & analyse'."""
        if not self.done:
            self._analyse()

    def poll(self) -> None:
        if self.done:
            return
        w = self.buffer.latest_seconds(1.0)
        if len(w) < 10:
            return
        x_now = float(w.x[-1])
        if self.buffer.lost_before(self._i0):
            self._fail("record exceeded the buffer")
            return
        if self.phase == FreePhase.WAIT_DISPLACE:
            if abs(x_now - self.x_rest) > self.displace_mm:
                self.sign = math.copysign(1.0, x_now - self.x_rest)
                self.phase = FreePhase.HELD
                self.status = "Cart displaced. Release it when ready."
        elif self.phase == FreePhase.HELD:
            if self.sign * (x_now - self.x_rest) < 0:  # crossed the rest position: released
                self.t_cross = float(w.t[-1])
                self.phase = FreePhase.DECAYING
                self.status = "Released. Recording the decay..."
        elif self.phase == FreePhase.DECAYING:
            elapsed = float(w.t[-1]) - (self.t_cross or w.t[-1])
            settled = np.ptp(w.x) < 2 * self.threshold_mm
            if (settled and elapsed > 2.0) or elapsed > self.max_record_s:
                if not settled:
                    self.notes.append("Stopped at the maximum record length before the motion decayed.")
                self._analyse()

    def _analyse(self) -> None:
        self.run = self._record()
        self.phase = FreePhase.DONE
        try:
            self.result = analyze_free_response(self.run.t, self.run.x, self.mass_kg, self.threshold_mm)
            self.result.warnings.extend(self.notes)
            self.status = "Done."
        except ValueError as exc:
            self.error = str(exc)
            self.status = f"Analysis failed: {exc}"
        self.done = True


# ======================================================================
#  Step input (UI-8 .. UI-10; FW-6; analysis Sec. 6.3)
# ======================================================================
class StepPhase(Enum):
    MOVING_TO_A = auto()
    ARMED = auto()
    STEPPING = auto()
    RINGING = auto()
    DONE = auto()


class StepExperiment(Experiment):
    kind = "step"

    def __init__(
        self,
        link: DeviceLink,
        a_mm: float,
        b_mm: float,
        mass_kg: float | None,
        threshold_mm: float = 0.05,
        max_record_s: float = 30.0,
        min_record_s: float = 3.0,
        speed_mm_s: float | None = None,
        accel_mm_s2: float | None = None,
    ):
        super().__init__(link)
        self.a = a_mm
        self.b = b_mm
        # step speed / acceleration (None = the firmware's MAX_SPEED / MAX_ACCEL);
        # the firmware clamps them to STEP_MAX_SPEED_MM_S / STEP_MAX_ACCEL_MM_S2
        self.speed = speed_mm_s
        self.accel = accel_mm_s2
        # damping method for the analysis: 'decrement' | 'friction' | 'po', and the
        # number of ringing peaks used (None = all); changeable afterwards (reanalyse)
        self.damping = "decrement"
        self.decrement_peaks: int | None = None
        self.mass_kg = mass_kg
        self.threshold_mm = threshold_mm
        self.max_record_s = max_record_s
        self.min_record_s = min_record_s
        self.phase = StepPhase.MOVING_TO_A
        self.t_done: float | None = None
        self.t_start_evt: float | None = None
        self.params = {"A_mm": a_mm, "B_mm": b_mm, "mass_kg": mass_kg}

    def start(self) -> None:
        self.status = "Moving the wall to A..."
        self._send(P.cmd_step(self.a, self.b))

    @property
    def armed(self) -> bool:
        return self.phase == StepPhase.ARMED

    def fire(self) -> None:
        """Operator pressed 'Start' (UI-8)."""
        if self.phase != StepPhase.ARMED:
            return
        self._i0 = max(0, self.buffer.total - 1000)  # keep ~1 s before the step for x0
        self.phase = StepPhase.STEPPING
        self.status = "Stepping to B..."
        cfg = self.link.config
        if cfg is not None and cfg.protocol_version >= 5:
            self._send(P.cmd_start(self.speed, self.accel))
        else:  # older firmware: START takes no arguments (MAX_SPEED / MAX_ACCEL)
            self._send(P.CMD_START)

    def finish_now(self) -> None:
        if self.phase in (StepPhase.STEPPING, StepPhase.RINGING):
            self._analyse()

    def on_message(self, msg) -> None:
        if self.done:
            return
        if isinstance(msg, P.Reply):
            if msg.command == "STEP":
                if msg.ok:
                    self.a = float(msg.fields.get("a", self.a))
                    self.b = float(msg.fields.get("b", self.b))
                    self.params.update({"A_mm": self.a, "B_mm": self.b})
                else:
                    self._fail(f"firmware refused STEP: {msg.reason or msg.raw}")
            elif msg.command == "START" and not msg.ok:
                self._fail(f"firmware refused START: {msg.reason or msg.raw}")
        elif isinstance(msg, P.Event):
            if msg.name == "STEP_ARMED":
                self.phase = StepPhase.ARMED
                self.status = f"Armed at A = {self.a:.3f} mm. Press Start to step to B = {self.b:.3f} mm."
            elif msg.name == "STEP_START":
                t = msg.get_int("t_us")
                self.t_start_evt = t * 1e-6 if t is not None else None
                # what the firmware actually used (after any clamp)
                for key, name in (("speed", "speed_mm_s"), ("accel", "accel_mm_s2")):
                    if key in msg.fields:
                        self.params[name] = float(msg.fields[key])
            elif msg.name == "STEP_DONE":
                t = msg.get_int("t_us")
                self.t_done = t * 1e-6 if t is not None else self._latest_t()
                self.phase = StepPhase.RINGING
                self.status = "Step done. Recording the response..."
            elif msg.name == "STEP_CANCELLED" and self.phase in (StepPhase.MOVING_TO_A, StepPhase.ARMED):
                self._fail("step cancelled")
            elif msg.name == "DRIVER" and msg.fields.get("enabled") == "0":
                self._fail("driver disabled")

    def poll(self) -> None:
        if self.done or self.phase != StepPhase.RINGING or self.t_done is None:
            return
        w = self.buffer.latest_seconds(1.0)
        if len(w) < 10:
            return
        elapsed = float(w.t[-1]) - self.t_done
        settled = np.ptp(w.x) < 2 * self.threshold_mm
        if (settled and elapsed >= self.min_record_s) or elapsed >= self.max_record_s:
            if not settled:
                self.notes.append("Stopped at the maximum record length before the ringing decayed.")
            self._analyse()

    def _analyse(self) -> None:
        self.run = self._record()
        self.phase = StepPhase.DONE
        self.reanalyse()
        self.done = True

    def reanalyse(self, damping: str | None = None, decrement_peaks: int | None | str = "keep") -> None:
        """(Re)run the analysis on the recorded run, e.g. with another damping method."""
        if damping is not None:
            self.damping = damping
        if decrement_peaks != "keep":
            self.decrement_peaks = decrement_peaks
        if self.run is None:
            return
        self.params.update({"damping": self.damping, "decrement_peaks": self.decrement_peaks or "all"})
        try:
            self.result = analyze_step_response(
                self.run.t,
                self.run.x,
                self.run.xcmd,
                self.a,
                self.b,
                self.mass_kg,
                peak_threshold_mm=self.threshold_mm,
                damping=self.damping,
                decrement_peaks=self.decrement_peaks,
            )
            self.result.warnings.extend(self.notes)
            self.error = None
            self.status = "Done."
        except ValueError as exc:
            self.result = None
            self.error = str(exc)
            self.status = f"Analysis failed: {exc}"


# ======================================================================
#  Sinusoidal input (UI-11 .. UI-14; FW-7/8; analysis Sec. 6.4)
# ======================================================================
class SinePhase(Enum):
    STARTING = auto()
    RAMPING = auto()
    SETTLING = auto()
    MEASURING = auto()
    STOPPING = auto()
    DONE = auto()


class SineExperiment(Experiment):
    """One frequency, three ways to end it:
      * automatic (default): stops itself once a steady-state measurement over
        `measure_cycles` cycles is complete;
      * run_s: runs for a fixed time at full amplitude - the firmware runs exactly
        round(run_s * f) full cycles (SINE ... cycles), then ramps down by itself;
        the result is measured over the last full-amplitude cycles;
      * manual=True: runs until the operator stops it (UI-12).
    `live` is updated continuously once the response is steady."""

    kind = "sine"

    def __init__(
        self,
        link: DeviceLink,
        amp_mm: float,
        f_hz: float,
        manual: bool = False,
        measure_cycles: int | None = None,
        settle_timeout_s: float = 15.0,
        model: OscillatorModel | None = None,
        run_s: float | None = None,
    ):
        super().__init__(link)
        self.run_s = run_s if (run_s and run_s > 0 and not manual) else None
        # full-amplitude cycles the firmware runs for a fixed run time (at least one)
        self.cycles = max(1, int(round(self.run_s * f_hz))) if self.run_s else 0
        self.amp_req = amp_mm
        self.amp = amp_mm
        self.f = f_hz
        self.manual = manual
        # whole cycles spanning >= 2 s (at least 3): enough to average mouse steps
        self.measure_cycles = measure_cycles or max(3, int(math.ceil(2.0 * f_hz)))
        self.settle_timeout_s = settle_timeout_s
        self.model = model
        self.detector = SteadyStateDetector(f_hz)
        self.phase = SinePhase.STARTING
        self.live: SineResult | None = None
        self._t_steady: float | None = None
        self._t_measure_start: float | None = None
        self._last_check = 0.0
        # segment times for the sweep table (OMTP-TWIN-REQ TW-D4), ESP32 clock [s]
        self.t_start: float | None = None  # SINE_START (ramp-up begins)
        self.t_settled: float | None = None  # steady state confirmed (or the time-out)
        self.settled: bool | None = None  # False: time-out / run time over without steady state
        self.params = {"amp_mm": amp_mm, "f_hz": f_hz, "manual": manual}
        if self.run_s:
            self.params.update({"run_s": self.run_s, "cycles": self.cycles})

    @property
    def continuous(self) -> bool:
        """True when this experiment must not stop the sine itself."""
        return self.manual or self.run_s is not None

    @property
    def phase_delay_s(self) -> float:
        # PHASE_DELAY_S (mouse on the ESP32) or PC_MOUSE_PHASE_DELAY_S (mouse on the PC)
        return self.link.phase_delay_s

    def start(self) -> None:
        self._i0 = self.buffer.total
        self.status = f"Starting sine {self.amp:.3f} mm at {self.f:.3f} Hz..."
        self._send(P.cmd_sine(self.amp, self.f, self.cycles or None))

    def stop(self) -> None:
        """Operator stop (manual mode) or end of the automatic measurement."""
        if self.phase not in (SinePhase.STOPPING, SinePhase.DONE):
            self.phase = SinePhase.STOPPING
            self._send(P.CMD_STOP)
            self.status = "Ramping down..."

    def on_message(self, msg) -> None:
        if self.done:
            return
        if isinstance(msg, P.Reply) and msg.command == "SINE":
            if msg.ok:
                self.amp = float(msg.fields.get("amp", self.amp))
                self.params["amp_mm"] = self.amp
            else:
                self._fail(f"firmware refused SINE: {msg.reason or msg.raw}")
        elif isinstance(msg, P.Event):
            if msg.name == "SINE_START":
                t = msg.get_int("t_us")
                self.t_start = t * 1e-6 if t is not None else self._latest_t()
                self.phase = SinePhase.RAMPING
                self.status = f"Ramping up ({self.amp:.3f} mm at {self.f:.3f} Hz)..."
            elif msg.name == "SINE_STEADY" and self.phase == SinePhase.RAMPING:
                self.phase = SinePhase.SETTLING
                self._t_steady = self._latest_t()
                self.status = "Full amplitude. Waiting for the response to reach steady state..."
            elif msg.name == "SINE_RAMP_DOWN" and self.run_s and self.phase in (SinePhase.SETTLING, SinePhase.MEASURING):
                # fixed run time is over: measure the last full-amplitude cycles now
                if self.phase == SinePhase.SETTLING and not self.detector.is_steady:
                    self.notes.append("Steady state was not confirmed within the run time; the result may include transient. Run longer.")
                if self.settled is None:
                    self.settled = bool(self.detector.is_steady)
                    self.t_settled = self._latest_t()
                self._measure(final=True)
                self.result = self.live
                self.phase = SinePhase.STOPPING
                self.status = "Run time over. Ramping down..."
            elif msg.name == "SINE_DONE":
                self._finish()
            elif msg.name == "DRIVER" and msg.fields.get("enabled") == "0":
                self._fail("driver disabled")
            elif msg.name == "HOST_TIMEOUT":
                self.notes.append("Host watchdog stopped the sine.")

    def poll(self) -> None:
        if self.done or self.phase not in (SinePhase.SETTLING, SinePhase.MEASURING):
            return
        now = self._latest_t()
        if now is None or now - self._last_check < 0.5:
            return
        self._last_check = now
        w = self._window(self.detector.window_s + 0.05)
        steady = self.detector.update(w.t, w.xcmd, w.x, self.phase_delay_s)
        if self.phase == SinePhase.SETTLING:
            timed_out = self._t_steady is not None and now - self._t_steady > self.settle_timeout_s
            if steady or timed_out:
                if timed_out and not steady:
                    self.notes.append("Steady state not confirmed within the time-out; result may include transient.")
                self.settled = bool(steady)
                self.t_settled = now
                self.phase = SinePhase.MEASURING
                self._t_measure_start = now
                self.status = f"Steady state. Measuring over {self.measure_cycles} cycles..."
        if self.phase == SinePhase.MEASURING:
            span = self.measure_cycles / self.f
            if now - (self._t_measure_start or now) >= span or self.continuous:
                self._measure()
                if not self.continuous and now - (self._t_measure_start or now) >= span:
                    self.result = self.live
                    self.stop()
        if self.run_s and self._t_steady is not None:
            left = self.run_s - (now - self._t_steady)
            if left > 0 and self.live is not None:
                self.status = (
                    f"X/Xin = {self.live.ratio:.3f}, phase = {self.live.phase_deg:.1f} deg - {left:.0f} s left"
                )
            elif left > 0:
                self.status = f"Full amplitude - {left:.0f} s left (waiting for steady state)"

    def _measure(self, final: bool = False) -> None:
        span = self.measure_cycles / self.f
        if final and self._t_steady is not None:
            # never reach back into the ramp-up: use full-amplitude data only
            now = self._latest_t() or self._t_steady
            span = min(span, max(now - self._t_steady, 0.0))
        w = self._window(span + 0.05)
        if len(w) < 10:
            return
        try:
            n = int(min(self.measure_cycles, math.floor((w.t[-1] - w.t[0]) * self.f)))
            self.live = analyze_sine(w.t, w.xcmd, w.x, self.f, self.phase_delay_s, n_cycles=max(1, n), model=self.model)
            if self.manual:
                self.status = (
                    f"Steady: X/Xin = {self.live.ratio:.3f}, phase = {self.live.phase_deg:.1f} deg "
                    "(running until stopped)"
                )
        except ValueError:
            pass

    def _finish(self) -> None:
        self.run = self._record()
        if self.result is None:
            self.result = self.live
        if self.result is None and not self.error:
            self.error = "no steady-state measurement was taken"
            self.status = "Stopped before a steady-state measurement."
        else:
            self.status = "Done."
        self.phase = SinePhase.DONE
        self.done = True


# ======================================================================
#  Stepped-sine sweep (Sec. 9 recommended addition)
# ======================================================================
@dataclass
class SweepPoint:
    f: float
    amp: float
    result: SineResult | None = None
    error: str | None = None
    t_start: float | None = None  # segment times (TW-D4), ESP32 clock [s]
    t_settled: float | None = None
    settled: bool | None = None


SWEEP_TABLE_HEADER = [
    "f_hz", "amp_mm", "ratio", "ratio_db", "phase_raw_deg", "phase_corrected_deg", "phase_model_deg",
    "t_start_s", "t_settled_s", "t_meas_start_s", "t_meas_end_s", "settled", "n_cycles", "fit_resid_pct",
]


def sweep_table(points: list[SweepPoint]) -> list[list]:
    """Rows of the sweep (Bode) table with each point's segment in the continuous
    recording (OMTP-TWIN-REQ TW-D4); measured points only."""
    rows = []
    for pt in points:
        r = pt.result
        if r is None:
            continue
        rows.append([
            pt.f, pt.amp, r.ratio, r.ratio_db, r.phase_raw_deg, r.phase_deg, r.phase_model_deg,
            pt.t_start, pt.t_settled, r.t0, r.t1, None if pt.settled is None else int(pt.settled),
            r.n_cycles, 100.0 * r.distortion,
        ])
    return rows


def sweep_frequencies(f_start: float, f_stop: float, n: int, log: bool = True) -> list[float]:
    if n <= 1:
        return [f_start]
    if log:
        return list(np.geomspace(f_start, f_stop, n))
    return list(np.linspace(f_start, f_stop, n))


class SweepExperiment(Experiment):
    kind = "sweep"

    def __init__(
        self,
        link: DeviceLink,
        freqs: list[float],
        amp_mm: float,
        cart_amp_limit_mm: float | None = None,
        model: OscillatorModel | None = None,
        settle_timeout_s: float = 10.0,
    ):
        super().__init__(link)
        self.points = [SweepPoint(f=f, amp=amp_mm) for f in freqs]
        self.amp_req = amp_mm
        self.cart_limit = cart_amp_limit_mm
        self.model = model
        self.settle_timeout_s = settle_timeout_s
        self.index = -1
        self.current: SineExperiment | None = None
        self._wait_idle_since: float | None = None
        self.params = {
            "amp_mm": amp_mm,
            "f_list": ",".join(f"{f:.4g}" for f in freqs),
            "cart_amp_limit_mm": cart_amp_limit_mm,
        }

    def amplitude_for(self, f: float) -> float:
        """Amplitude schedule: user amplitude, FW-8 limit, and (if a model is
        known) a cart-amplitude limit near resonance (Concept 5.1)."""
        a = self.amp_req
        if self.cfg is not None:
            # floor to the 4 decimals sent on the wire so the firmware never has to clamp
            a = min(a, math.floor(self.cfg.max_sine_amplitude(f)[0] * 1e4) / 1e4)
        if self.cart_limit and self.model is not None:
            mag, _ = self.model.frequency_response(f)
            if mag > 0:
                a = min(a, self.cart_limit / float(mag))
        return a

    def start(self) -> None:
        self._i0 = self.buffer.total
        self._next()

    def _next(self) -> None:
        self.index += 1
        if self.index >= len(self.points):
            self.done = True
            self.status = "Sweep complete."
            self.result = self.points
            self.run = self._record()
            return
        pt = self.points[self.index]
        pt.amp = self.amplitude_for(pt.f)
        self.current = SineExperiment(
            self.link, pt.amp, pt.f, manual=False, settle_timeout_s=self.settle_timeout_s, model=self.model
        )
        self._wait_idle_since = None
        self.current.smooth_samples = self.smooth_samples
        self.current.start()
        self.status = f"Point {self.index + 1}/{len(self.points)}: {pt.f:.3f} Hz, {pt.amp:.3f} mm"

    def cancel(self) -> None:
        if self.current and not self.current.done:
            self.current.stop()
        super().cancel()
        self.result = self.points

    def on_message(self, msg) -> None:
        if self.current and not self.done:
            self.current.on_message(msg)

    def poll(self) -> None:
        if self.done or self.current is None:
            return
        cur = self.current
        cur.poll()
        if cur.status and not cur.done:
            self.status = f"Point {self.index + 1}/{len(self.points)} ({cur.f:.3f} Hz): {cur.status}"
        if cur.done:
            pt = self.points[self.index]
            pt.result = cur.result
            pt.amp = cur.amp
            pt.error = cur.error
            pt.t_start, pt.t_settled, pt.settled = cur.t_start, cur.t_settled, cur.settled
            # wait until the wall is idle before the next point
            st = self._latest_state()
            if st == P.MotionState.IDLE:
                self._next()
            elif st == P.MotionState.DISABLED:
                self._fail("driver disabled")
                self.result = self.points


# ======================================================================
#  Calibration helper: back-and-forth at the limits (Req. Sec. 7)
# ======================================================================
class ShuttleExperiment(Experiment):
    """Repeated STEP/START moves between -d and +d at MAX_SPEED / MAX_ACCEL,
    then back to motor zero. Used to look for lost steps before raising the
    limits (compare the wall/cart against a mark afterwards)."""

    kind = "shuttle"

    def __init__(self, link: DeviceLink, distance_mm: float, cycles: int):
        super().__init__(link)
        self.d = abs(distance_mm)
        self.cycles = max(1, int(cycles))
        self.moves_done = 0
        self.a, self.b = -self.d, self.d
        self.returning = False
        self._return_moving = False
        self.params = {"distance_mm": self.d, "cycles": self.cycles}

    def start(self) -> None:
        self._i0 = self.buffer.total
        self.status = "Moving to the start position..."
        self._send(P.cmd_step(self.a, self.b))

    def cancel(self) -> None:
        if not self.done:
            self._send(P.CMD_STOP)
        super().cancel()

    def on_message(self, msg) -> None:
        if self.done:
            return
        if isinstance(msg, P.Reply) and not msg.ok and msg.command in ("STEP", "START", "GOTO"):
            self._fail(f"firmware refused {msg.command}: {msg.reason or msg.raw}")
        elif isinstance(msg, P.Event):
            if msg.name == "STEP_ARMED":
                self._send(P.CMD_START)
            elif msg.name == "STEP_DONE":
                self.moves_done += 1
                self.status = f"Move {self.moves_done}/{2 * self.cycles} done"
                if self.moves_done < 2 * self.cycles:
                    self.a, self.b = self.b, self.a
                    self._send(P.cmd_step(self.a, self.b))
                else:
                    self.returning = True
                    self._send(P.cmd_goto(0.0))
            elif msg.name == "STATE" and self.returning and msg.fields.get("name") == "MOVING":
                self._return_moving = True
            elif msg.name == "STATE" and self._return_moving and msg.fields.get("name") == "IDLE":
                self.run = self._record()
                self.status = "Done: wall back at motor zero. Check it against your mark."
                self.done = True
            elif msg.name == "DRIVER" and msg.fields.get("enabled") == "0":
                self._fail("driver disabled")



# ======================================================================
#  Continuous frequency ramp (chirp): frequency response along a sweep
# ======================================================================
class ChirpExperiment(Experiment):
    """CHIRP amp f0 f1 rate: the firmware ramps the frequency continuously from
    f0 to f1 at `rate` Hz/s (amplitude reduced per frequency to stay inside the
    limits). The amplitude ratio and phase are computed along the sweep
    (analysis.chirp_response) - updated every few seconds while it runs
    (`partial`) and once more at the end (`result`)."""

    kind = "chirp"
    UPDATE_S = 2.0

    def __init__(self, link: DeviceLink, amp_mm: float, f0_hz: float, f1_hz: float, rate_hz_s: float,
                 model: OscillatorModel | None = None):
        super().__init__(link)
        self.amp_req, self.f0, self.f1, self.rate = amp_mm, f0_hz, f1_hz, rate_hz_s
        self.model = model
        self.profile = ChirpProfile.from_config(self.cfg, amp_mm, f0_hz, f1_hz, rate_hz_s) if self.cfg else None
        self.partial = None
        self._t_start: float | None = None
        self._last_update = 0.0
        self.sweeping = False
        self.params = {"amp_mm": amp_mm, "f0_hz": f0_hz, "f1_hz": f1_hz, "rate_hz_s": rate_hz_s}

    def start(self) -> None:
        self._i0 = self.buffer.total
        self.status = f"Starting frequency ramp {self.f0:g} -> {self.f1:g} Hz at {self.rate:g} Hz/s..."
        self._send(P.cmd_chirp(self.amp_req, self.f0, self.f1, self.rate))

    def stop(self) -> None:
        if not self.done:
            self._send(P.CMD_STOP)
            self.status = "Stopping: ramping down..."

    def on_message(self, msg) -> None:
        if self.done:
            return
        if isinstance(msg, P.Reply) and msg.command == "CHIRP":
            if msg.ok:
                self.params.update({k: msg.fields[k] for k in ("amp_f0", "amp_f1", "duration_s") if k in msg.fields})
            else:
                self._fail(f"firmware refused CHIRP: {msg.reason or msg.raw}")
        elif isinstance(msg, P.Event):
            if msg.name == "CHIRP_START":
                self._t_start = self._latest_t()
                self.status = "Ramping up the amplitude..."
            elif msg.name == "SINE_STEADY":
                self.sweeping = True
            elif msg.name == "SINE_RAMP_DOWN":
                self.sweeping = False
                if msg.fields.get("reason") not in (None, "SWEEP_DONE"):
                    self.notes.append(f"Stopped before the end of the sweep ({msg.fields.get('reason')}).")
            elif msg.name == "SINE_DONE":
                self._finish()
            elif msg.name == "DRIVER" and msg.fields.get("enabled") == "0":
                self._fail("driver disabled")

    def current_frequency(self) -> float | None:
        now = self._latest_t()
        if self.profile is None or self._t_start is None or now is None:
            return None
        return self.profile.freq_phase(max(0.0, now - self._t_start))[0]

    def poll(self) -> None:
        if self.done or self._t_start is None:
            return
        now = self._latest_t() or 0.0
        f = self.current_frequency()
        if self.profile is not None and f is not None:
            frac = min(1.0, (now - self._t_start) / self.profile.duration_s)
            self.status = f"Frequency {f:.3f} Hz ({frac * 100:.0f} % of {self.profile.duration_s:.0f} s)"
        if self.sweeping and now - self._last_update >= self.UPDATE_S:
            self._last_update = now
            run = self._record()
            try:
                self.partial = analyze_chirp(run.t, run.xcmd, run.x, run.state, self.link.phase_delay_s,
                                             model=self.model)
            except ValueError:
                pass

    def _finish(self) -> None:
        self.run = self._record()
        try:
            self.result = analyze_chirp(self.run.t, self.run.xcmd, self.run.x, self.run.state,
                                        self.link.phase_delay_s, model=self.model)
            self.result.notes.extend(self.notes)
            self.status = "Done."
        except ValueError as exc:
            self.error = str(exc)
            self.status = f"Analysis failed: {exc}"
        self.done = True
