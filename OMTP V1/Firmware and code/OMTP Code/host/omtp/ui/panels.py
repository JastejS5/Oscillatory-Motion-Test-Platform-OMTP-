"""Control panels: machine controls (UI-3), the test modes and calibration."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from PySide6 import QtCore, QtGui, QtWidgets

from .. import protocol as P
from ..analysis import OscillatorModel
from ..analysis.chirp_response import recommended_max_rate
from ..analysis.sine_response import phase_delay_from_resonance
from ..chirp import ChirpProfile
from ..mousecorr import estimate_direction_bias
from ..experiments import (
    ChirpExperiment,
    FreeResponseExperiment,
    ShuttleExperiment,
    SineExperiment,
    StepExperiment,
    SweepExperiment,
    sweep_frequencies,
    SWEEP_TABLE_HEADER,
    sweep_table,
)
from .widgets import LimitedSpin, ResultsTable, fmt_value, hline, note_label

if TYPE_CHECKING:
    from .main_window import MainWindow


def _btn(text: str, tip: str = "", slot=None, style: str = "") -> QtWidgets.QPushButton:
    b = QtWidgets.QPushButton(text)
    if tip:
        b.setToolTip(tip)
    if slot is not None:
        b.clicked.connect(slot)
    if style:
        b.setStyleSheet(style)
    return b


STOP_STYLE = "QPushButton { background:#c62828; color:white; font-weight:bold; padding:6px; }"
GO_STYLE = "QPushButton { background:#2e7d32; color:white; font-weight:bold; padding:5px; }"


class BasePanel(QtWidgets.QWidget):
    def __init__(self, ctx: "MainWindow"):
        super().__init__()
        self.ctx = ctx

    def on_connected(self, cfg) -> None: ...

    def on_disconnected(self) -> None: ...

    def on_experiment_status(self, exp) -> None: ...

    def on_experiment_done(self, exp) -> None: ...

    def refresh(self) -> None: ...


# ======================================================================
#  Run tags (OMTP-TWIN-REQ TW-D1): written into every exported run
# ======================================================================
class RunTagsPanel(BasePanel):
    """config, added mass, damper, session, role, note -> '# tag.*' lines in every export
    (remembered between sessions). The digital twin picks the configuration from them."""

    FIELDS = (
        ("config", "Configuration", "e.g. nominal_nodamper"),
        ("added_mass_g", "Added mass [g]", "0"),
        ("damper", "Damper", None),
        ("damper_mass_g", "Damper mass [g]", "(from the parameter set)"),
        ("spring_set", "Spring set", "e.g. A"),
        ("session", "Session", "e.g. S1"),
        ("role", "Role", None),
        ("note", "Note", ""),
    )

    def __init__(self, ctx):
        super().__init__(ctx)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        box = QtWidgets.QGroupBox("Run tags (written into every export)")
        box.setCheckable(False)
        f = QtWidgets.QFormLayout(box)
        st = self.ctx._settings
        self.widgets = {}
        for key, label, hint in self.FIELDS:
            if key == "damper":
                w = QtWidgets.QComboBox()
                w.addItems(["", "off", "1+1", "2+2"])
                w.setCurrentText(st.value(f"tags/{key}", "", type=str))
                w.currentTextChanged.connect(lambda v, k=key: st.setValue(f"tags/{k}", v))
            elif key == "role":
                w = QtWidgets.QComboBox()
                w.addItems(["", "test", "bookend_start", "bookend_end"])
                w.setCurrentText(st.value(f"tags/{key}", "", type=str))
                w.currentTextChanged.connect(lambda v, k=key: st.setValue(f"tags/{k}", v))
            else:
                w = QtWidgets.QLineEdit(st.value(f"tags/{key}", "", type=str))
                w.setPlaceholderText(hint or "")
                w.textChanged.connect(lambda v, k=key: st.setValue(f"tags/{k}", v.strip()))
            self.widgets[key] = w
            f.addRow(label, w)
        f.addRow(note_label("Bookends: a repeatable free response (or fast step) at the start and end of a "
                            "session, to check nothing drifted (omtp_twin.py bookend)."))
        lay.addWidget(box)


# ======================================================================
#  Machine controls - visible in every mode (UI-3)
# ======================================================================
class MachinePanel(BasePanel):
    def __init__(self, ctx):
        super().__init__(ctx)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)

        box = QtWidgets.QGroupBox("Machine")
        g = QtWidgets.QGridLayout(box)
        self.b_enable = QtWidgets.QPushButton("Driver: OFF  (click to enable)")
        self.b_enable.setCheckable(True)
        self.b_enable.setToolTip("Enable / disable the TB6600 (FW-5). Disabling invalidates the motor zero.")
        self.b_enable.clicked.connect(self._toggle_enable)
        g.addWidget(self.b_enable, 0, 0, 1, 2)
        self.b_zero_motor = _btn(
            "Set motor zero",
            "Jog the wall to the centre of travel first, then set zero (FW-2).",
            lambda: self.ctx.send(P.CMD_ZERO_MOTOR),
        )
        self.b_zero_sensor = _btn("Zero sensor", "Current cart position becomes x = 0 (FW-13).", lambda: self.ctx.zero_sensor())
        g.addWidget(self.b_zero_motor, 1, 0)
        g.addWidget(self.b_zero_sensor, 1, 1)
        self.b_jog_l = QtWidgets.QPushButton("◀  Jog −")
        self.b_jog_r = QtWidgets.QPushButton("Jog +  ▶")
        for b, d in ((self.b_jog_l, -1), (self.b_jog_r, +1)):
            b.setAutoRepeat(False)
            b.setToolTip("Hold to move the wall at JOG_SPEED; release to stop and hold (FW-4).")
            b.pressed.connect(lambda d=d: self.ctx.send(P.cmd_jog(d)))
            b.released.connect(lambda: self.ctx.send(P.cmd_jog(0)))
            b.setMinimumHeight(34)
        g.addWidget(self.b_jog_l, 2, 0)
        g.addWidget(self.b_jog_r, 2, 1)
        self.jog_info = QtWidgets.QLabel("")
        self.jog_info.setStyleSheet("color:#666;")
        g.addWidget(self.jog_info, 3, 0, 1, 2)
        self.b_stop = _btn("STOP", "Controlled stop within the acceleration limit (FW-9).", self._stop, STOP_STYLE)
        self.b_estop = _btn(
            "E-STOP (driver off)",
            "Immediate stop and driver disabled. The motor zero must be set again.",
            self._estop,
            "QPushButton { background:#7f0000; color:white; font-weight:bold; padding:6px; }",
        )
        g.addWidget(self.b_stop, 4, 0)
        g.addWidget(self.b_estop, 4, 1)
        self.b_clear = _btn("Clear latched faults", "", lambda: self.ctx.send(P.CMD_CLEAR_FAULTS))
        g.addWidget(self.b_clear, 5, 0, 1, 2)
        lay.addWidget(box)

        mbox = QtWidgets.QGroupBox("Cart && model")
        f = QtWidgets.QFormLayout(mbox)
        self.m = self._spin(0.001, 50, 4, 0.5, " kg")
        self.k1 = self._spin(0, 1e5, 2, 0.0, " N/m")
        self.k2 = self._spin(0, 1e5, 2, 0.0, " N/m")
        self.c = self._spin(0, 1e4, 4, 0.0, " N·s/m")
        f.addRow("Moving mass m", self.m)
        f.addRow("k1 (wall side)", self.k1)
        f.addRow("k2 (fixed side)", self.k2)
        f.addRow("Damping c", self.c)
        st = getattr(self.ctx, "_settings", None)
        if st is not None:  # remembered between sessions; scripted runs (omtp/rig.py) read them too
            for key, spin in (("m", self.m), ("k1", self.k1), ("k2", self.k2), ("c", self.c)):
                spin.setValue(st.value(f"model/{key}", spin.value(), type=float))
                spin.valueChanged.connect(lambda v, key=key: st.setValue(f"model/{key}", float(v)))
        f.addRow(_btn("Fill from last step result", "k1, k2 and c from the last step analysis", self._from_step))
        f.addRow(_btn("Fill from last free result", "k1+k2 and c from the last free response (split by G if known)", self._from_free))
        lay.addWidget(mbox)
        self._controls = [self.b_enable, self.b_zero_motor, self.b_zero_sensor, self.b_jog_l, self.b_jog_r, self.b_stop, self.b_estop, self.b_clear]
        self.on_disconnected()

    @staticmethod
    def _spin(lo, hi, dec, val, suffix):
        s = QtWidgets.QDoubleSpinBox()
        s.setRange(lo, hi)
        s.setDecimals(dec)
        s.setValue(val)
        s.setSuffix(suffix)
        s.setKeyboardTracking(False)
        return s

    def mass(self) -> float | None:
        v = self.m.value()
        return v if v > 0 else None

    def model(self) -> OscillatorModel | None:
        m, k1, k2 = self.m.value(), self.k1.value(), self.k2.value()
        if m <= 0 or k1 + k2 <= 0 or k1 <= 0:
            return None
        return OscillatorModel(m, k1, k2, self.c.value())

    def _from_step(self):
        r = self.ctx.last_step
        if r is None or r.k1 is None:
            self.ctx.log("No step result with k1/k2 yet (enter the mass before the test).", "warn")
            return
        self.k1.setValue(r.k1)
        self.k2.setValue(r.k2)
        if r.c is not None and not math.isnan(r.c):
            self.c.setValue(r.c)

    def _from_free(self):
        r = self.ctx.last_free
        if r is None or r.k_eff is None:
            self.ctx.log("No free-response result with k_eff yet (enter the mass before the test).", "warn")
            return
        G = self.ctx.last_step.G if self.ctx.last_step is not None else None
        if G is None or not (0 < G < 1):
            G = self.k1.value() / (self.k1.value() + self.k2.value()) if self.k1.value() + self.k2.value() > 0 else 0.5
            self.ctx.log("Free response cannot separate k1 and k2; split using the current ratio (or 50/50).", "info")
        self.k1.setValue(G * r.k_eff)
        self.k2.setValue((1 - G) * r.k_eff)
        self.c.setValue(r.c)

    def _toggle_enable(self, checked: bool):
        self.ctx.send(P.cmd_enable(checked))

    def _stop(self):
        self.ctx.stop_test()

    def _estop(self):
        self.ctx.send(P.CMD_ESTOP)
        self.ctx.end_test("E-STOP")

    def on_connected(self, cfg):
        for w in self._controls:
            w.setEnabled(True)
        self.jog_info.setText(f"Jog speed {cfg.jog_speed_mm_s:g} mm/s · travel limit ±{cfg.travel_limit_mm:g} mm")

    def on_disconnected(self):
        for w in self._controls:
            w.setEnabled(False)
        self.jog_info.setText("Not connected.")

    def update_driver(self, enabled: bool):
        self.b_enable.blockSignals(True)
        self.b_enable.setChecked(enabled)
        self.b_enable.blockSignals(False)
        if enabled:
            self.b_enable.setText("Driver: ON  (click to disable)")
            self.b_enable.setStyleSheet("QPushButton { background:#2e7d32; color:white; font-weight:bold; padding:5px; }")
        else:
            self.b_enable.setText("Driver: OFF  (click to enable)")
            self.b_enable.setStyleSheet("QPushButton { padding:5px; }")


# ======================================================================
#  Common parts for the experiment tabs
# ======================================================================
class ExperimentPanel(BasePanel):
    title = ""

    def __init__(self, ctx):
        super().__init__(ctx)
        self.lay = QtWidgets.QVBoxLayout(self)
        self.exp = None
        self.status = QtWidgets.QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("QLabel { background:#eef3fb; border:1px solid #c5d5ee; padding:5px; }")
        self.table = ResultsTable()
        self.warn = QtWidgets.QLabel("")
        self.warn.setWordWrap(True)
        self.warn.setStyleSheet("color:#b26a00;")
        self.b_export = _btn("Export run to CSV…", "Recorded data + configuration + results (Req. Sec. 9)", self._export)
        self.b_export.setEnabled(False)
        self.run_buttons: list[QtWidgets.QWidget] = []

    def finish_layout(self):
        self.lay.addWidget(self.status)
        self.lay.addWidget(self.table, 1)
        self.lay.addWidget(self.warn)
        self.lay.addWidget(self.b_export)

    def _export(self):
        if self.exp is not None:
            self.ctx.export_run(self.exp)

    def set_status(self, text: str):
        self.status.setText(text)

    def on_connected(self, cfg):
        for b in self.run_buttons:
            b.setEnabled(True)

    def on_disconnected(self):
        for b in self.run_buttons:
            b.setEnabled(False)

    def on_experiment_status(self, exp):
        if exp is self.exp:
            self.set_status(exp.status)

    def show_warnings(self, warnings: list[str]):
        self.warn.setText("\n".join(f"⚠ {w}" for w in warnings))


# ======================================================================
#  Free response (UI-6, UI-7)
# ======================================================================
class FreePanel(ExperimentPanel):
    title = "Free"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.lay.addWidget(
            note_label(
                "Arm, then displace the cart by hand, hold it still, and release. The decay is detected "
                "automatically and analysed by logarithmic decrement (Sec. 6.2). Enter the cart mass on the "
                "left for k_eff and c."
            )
        )
        form = QtWidgets.QFormLayout()
        self.thr = QtWidgets.QDoubleSpinBox()
        self.thr.setRange(0.02, 5.0)
        self.thr.setDecimals(3)
        self.thr.setValue(0.2)
        self.thr.setSuffix(" mm")
        self.thr.setToolTip("Peaks smaller than this (relative to x_eq) are ignored as noise.")
        form.addRow("Peak noise threshold", self.thr)
        self.lay.addLayout(form)
        hb = QtWidgets.QHBoxLayout()
        self.b_arm = _btn("Arm && record", "", self._arm, GO_STYLE)
        self.b_stop = _btn("Stop && analyse now", "", self._finish)
        hb.addWidget(self.b_arm)
        hb.addWidget(self.b_stop)
        self.lay.addLayout(hb)
        self.run_buttons = [self.b_arm, self.b_stop]
        self.finish_layout()
        self.on_disconnected()

    def _arm(self):
        exp = FreeResponseExperiment(self.ctx.link, self.ctx.mass_kg(), self.thr.value())
        if self.ctx.start_experiment(exp, self):
            self.exp = exp
            self.table.set_rows({})
            self.warn.setText("")
            self.b_export.setEnabled(False)

    def _finish(self):
        if isinstance(self.exp, FreeResponseExperiment) and not self.exp.done:
            self.exp.finish_now()

    def on_experiment_done(self, exp):
        if exp is not self.exp:
            return
        self.set_status(exp.status if not exp.error else f"⚠ {exp.error}")
        self.b_export.setEnabled(exp.run is not None)
        r = exp.result
        if r is not None:
            self.ctx.last_free = r
            # UI-7: Td, wd, delta, zeta, wn and k_eff
            self.table.set_rows(r.summary(), highlight={"Td [s]", "wd [rad/s]", "delta", "zeta", "wn [rad/s]", "k_eff [N/m]"})
            self.show_warnings(r.warnings)
        if exp.run is not None:
            self.ctx.show_analysis("free", exp.run, r)


# ======================================================================
#  Step input (UI-8 .. UI-10)
# ======================================================================
class StepPanel(ExperimentPanel):
    title = "Step"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.lay.addWidget(
            note_label(
                "Enter start A and end B. 'Move to A' positions the wall; 'Start step' then steps to B at the "
                "speed and acceleration below and records the response (Sec. 6.3). Above the normal MAX_ limits "
                "(up to STEP_MAX_ in config.h) the motor may lose steps: check the wall still returns to its mark."
            )
        )
        form = QtWidgets.QFormLayout()
        self.a = LimitedSpin(decimals=3, suffix="mm", step=0.5)
        self.b = LimitedSpin(decimals=3, suffix="mm", step=0.5)
        self.b.setValue(5.0)
        form.addRow("Start position A", self.a)
        form.addRow("End position B", self.b)
        self.v = LimitedSpin(decimals=0, suffix="mm/s", step=25)
        self.v.setToolTip("Step speed. Default: MAX_SPEED_MM_S; up to STEP_MAX_SPEED_MM_S (firmware clamps above).")
        self.acc = LimitedSpin(decimals=0, suffix="mm/s²", step=500)
        self.acc.setToolTip("Step acceleration. Default: MAX_ACCEL_MM_S2; up to STEP_MAX_ACCEL_MM_S2.")
        form.addRow("Step speed", self.v)
        form.addRow("Step acceleration", self.acc)
        self.speed = QtWidgets.QLabel("-")
        self.speed.setWordWrap(True)
        form.addRow("", self.speed)
        # damping ratio: method and how many ringing peaks (changes re-analyse the last step)
        self.damp_method = QtWidgets.QComboBox()
        self.damp_method.addItem("Log decrement", "decrement")
        self.damp_method.addItem("Viscous + friction fit", "friction")
        self.damp_method.addItem("Percent overshoot (PO)", "po")
        self.damp_method.setToolTip(
            "Log decrement: δ = ln(X0/Xn)/n over the ringing peaks after the wall stopped.\n"
            "Viscous + friction fit: fits X(i+1) = r·X(i) − 4Fc/k, separating viscous damping from "
            "Coulomb friction (better when the peaks fall linearly; needs 3+ peaks).\n"
            "PO: from the first overshoot (Sec. 6.3); wrong when the wall move is slow (PO can exceed 100 %)."
        )
        self.damp_peaks = QtWidgets.QComboBox()
        self.damp_peaks.addItem("All ringing peaks", None)
        for n in range(2, 11):
            self.damp_peaks.addItem(f"First {n} peaks ({n - 1} cycle{'s' if n > 2 else ''})", n)
        self.damp_peaks.setToolTip("How many peaks, from the first one after the wall stopped, the decrement / fit spans")
        st = getattr(self.ctx, "_settings", None)
        if st is not None:
            i = self.damp_method.findData(st.value("step/damping", "decrement"))
            self.damp_method.setCurrentIndex(max(i, 0))
            self.damp_peaks.setCurrentIndex(max(0, min(st.value("step/decrement_peaks_index", 0, type=int), self.damp_peaks.count() - 1)))
        self.damp_method.currentIndexChanged.connect(self._on_damping)
        self.damp_peaks.currentIndexChanged.connect(self._on_damping)
        form.addRow("Damping ζ from", self.damp_method)
        form.addRow("Peaks used", self.damp_peaks)
        self.lay.addLayout(form)
        for w in (self.v, self.acc, self.a, self.b):
            w.valueChanged.connect(self._show_profile)
        hb = QtWidgets.QHBoxLayout()
        self.b_arm = _btn("1. Move to A", "", self._arm)
        self.b_fire = _btn("2. Start step", "", self._fire, GO_STYLE)
        self.b_now = _btn("Stop && analyse now", "", self._finish)
        hb.addWidget(self.b_arm)
        hb.addWidget(self.b_fire)
        hb.addWidget(self.b_now)
        self.lay.addLayout(hb)
        self.run_buttons = [self.b_arm, self.b_now]
        self.finish_layout()
        self.on_disconnected()

    def on_connected(self, cfg):
        super().on_connected(cfg)
        lim = cfg.travel_limit_mm
        for s in (self.a, self.b):
            s.setRange(-lim, lim, f"limit ±{lim:g} mm")
        # UI-9: speed / acceleration up to the firmware's step ceilings (protocol v5)
        v5 = cfg.protocol_version >= 5
        vmax = cfg.step_max_speed_mm_s if v5 else cfg.max_speed_mm_s
        amax = cfg.step_max_accel_mm_s2 if v5 else cfg.max_accel_mm_s2
        self.v.setRange(1.0, vmax, f"max {vmax:g} (normal {cfg.max_speed_mm_s:g})")
        self.acc.setRange(10.0, amax, f"max {amax:g} (normal {cfg.max_accel_mm_s2:g})")
        st = getattr(self.ctx, "_settings", None)
        v = st.value("step/speed_mm_s", cfg.max_speed_mm_s, type=float) if st is not None else cfg.max_speed_mm_s
        a = st.value("step/accel_mm_s2", cfg.max_accel_mm_s2, type=float) if st is not None else cfg.max_accel_mm_s2
        self.v.setValue(min(v, vmax))
        self.acc.setValue(min(a, amax))
        for w in (self.v, self.acc):
            w.setEnabled(v5)
        if not v5:
            self.speed.setToolTip("This firmware (protocol < 5) always steps at MAX_SPEED / MAX_ACCEL: reflash to choose.")
        self._show_profile()
        self.b_fire.setEnabled(False)

    def _show_profile(self, *_):
        """Motor RPM at the chosen speed, and the peak speed the step can actually reach
        (a short step is a triangle profile: v_peak = sqrt(accel x distance))."""
        cfg = self.ctx.config
        if cfg is None:
            return
        v, a = self.v.value(), self.acc.value()
        clamp_note = ""
        if self.b.value() < self.a.value() and a > cfg.step_max_accel_neg_mm_s2:
            # v7: toward -x the motor works against the spring; the firmware uses the lower ceiling
            a = cfg.step_max_accel_neg_mm_s2
            clamp_note = (f" <span style='color:#b26a00'>Toward −x (against the spring) the acceleration is "
                          f"limited to {a:g} mm/s².</span>")
        d = abs(self.b.value() - self.a.value())
        v_peak = min(v, math.sqrt(a * d)) if d > 0 else 0.0
        t_move = (d / v + v / a) if v_peak >= v else 2 * math.sqrt(d / a) if a > 0 else 0.0
        above = v > cfg.max_speed_mm_s or a > cfg.max_accel_mm_s2
        text = (
            f"<b>{v:g} mm/s</b> = {cfg.motor_rpm(v):.0f} RPM ({cfg.step_rate_hz(v) / 1000:.1f} k steps/s). "
            f"Over {d:g} mm the wall peaks at <b>{v_peak:.0f} mm/s</b>"
            + (" (too short to reach the set speed)" if 0 < v_peak < v else "")
            + f", move time {t_move * 1000:.0f} ms."
        )
        if above:
            text += " <span style='color:#b26a00'>Above the normal limits: watch for lost steps.</span>"
        text += clamp_note
        if cfg.protocol_version < 5:
            text = f"Firmware protocol {cfg.protocol_version}: fixed at MAX_SPEED / MAX_ACCEL. " + text
        self.speed.setText(text)

    def on_disconnected(self):
        super().on_disconnected()
        self.b_fire.setEnabled(False)

    def _arm(self):
        exp = StepExperiment(
            self.ctx.link, self.a.value(), self.b.value(), self.ctx.mass_kg(),
            speed_mm_s=self.v.value(), accel_mm_s2=self.acc.value(),
        )
        exp.damping, exp.decrement_peaks = self.damp_method.currentData(), self.damp_peaks.currentData()
        st = getattr(self.ctx, "_settings", None)
        if st is not None:  # remembered for the next session (trial and error)
            st.setValue("step/speed_mm_s", self.v.value())
            st.setValue("step/accel_mm_s2", self.acc.value())
        if self.ctx.start_experiment(exp, self):
            self.exp = exp
            self.table.set_rows({})
            self.warn.setText("")
            self.b_export.setEnabled(False)

    def _fire(self):
        if isinstance(self.exp, StepExperiment) and self.exp.armed:
            # the values shown now (they may have been changed after 'Move to A')
            self.exp.speed, self.exp.accel = self.v.value(), self.acc.value()
            self.exp.fire()
            self.b_fire.setEnabled(False)

    def _finish(self):
        if isinstance(self.exp, StepExperiment) and not self.exp.done:
            self.exp.finish_now()

    def _on_damping(self, *_):
        method, peaks = self.damp_method.currentData(), self.damp_peaks.currentData()
        st = getattr(self.ctx, "_settings", None)
        if st is not None:
            st.setValue("step/damping", method)
            st.setValue("step/decrement_peaks_index", self.damp_peaks.currentIndex())
        exp = self.exp
        if not isinstance(exp, StepExperiment):
            return
        if not exp.done:  # a step still running: use the choice when it finishes
            exp.damping, exp.decrement_peaks = method, peaks
            return
        if exp.run is not None:
            exp.reanalyse(method, peaks)  # the last step, analysed again
            self.on_experiment_done(exp)

    def on_experiment_status(self, exp):
        super().on_experiment_status(exp)
        if exp is self.exp:
            self.b_fire.setEnabled(exp.armed)

    def on_experiment_done(self, exp):
        if exp is not self.exp:
            return
        self.b_fire.setEnabled(False)
        self.set_status(exp.status if not exp.error else f"⚠ {exp.error}")
        self.b_export.setEnabled(exp.run is not None)
        r = exp.result
        if r is not None:
            self.ctx.last_step = r
            self.table.set_rows(r.summary(), highlight={"zeta (used)", "wn [rad/s]", "k_eff [N/m]", "k1 [N/m]", "k2 [N/m]"})
            self.show_warnings(r.warnings)
        if exp.run is not None:
            self.ctx.show_analysis("step", exp.run, r)


# ======================================================================
#  Sinusoidal input (UI-11 .. UI-14)
# ======================================================================
class SinePanel(ExperimentPanel):
    title = "Sine"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.lay.addWidget(
            note_label(
                "Enter f and A; A is limited to the largest amplitude the firmware permits at that frequency "
                "(FW-8). Run mode: automatic stops after a steady-state measurement; fixed run time runs "
                "for the time you set at full amplitude; manual runs until Stop and keeps updating the "
                "result (UI-12)."
            )
        )
        form = QtWidgets.QFormLayout()
        self.f = LimitedSpin(decimals=3, suffix="Hz", step=0.1)
        self.f.setRange(0.05, 20.0)
        self.f.setValue(2.0)
        self.a = LimitedSpin(decimals=3, suffix="mm", step=0.5)
        self.a.setRange(0.0, 50.0)
        self.a.setValue(5.0)
        form.addRow("Frequency f", self.f)
        form.addRow("Amplitude A", self.a)
        self.mode = QtWidgets.QComboBox()
        self.mode.addItem("Automatic (stop after a steady-state measurement)", "auto")
        self.mode.addItem("Fixed run time", "timed")
        self.mode.addItem("Manual test: run until stopped (explore e.g. resonance)", "manual")
        form.addRow("Run mode", self.mode)
        self.run_s = LimitedSpin(decimals=1, suffix="s", step=5.0)
        self.run_s.setRange(1.0, 3600.0)
        self.run_s.setValue(30.0)
        self.run_s.spin.setToolTip(
            "Time at full amplitude. The ESP32 runs the nearest whole number of cycles, "
            "plus the start and stop ramps."
        )
        form.addRow("Run time", self.run_s)
        self.mode.currentIndexChanged.connect(self._update_run_time)
        self.run_s.valueChanged.connect(self._update_run_time)
        self.f.valueChanged.connect(self._update_run_time)
        self._update_run_time()
        self.lay.addLayout(form)
        hb = QtWidgets.QHBoxLayout()
        self.b_start = _btn("Start sine", "", self._start, GO_STYLE)
        self.b_stop = _btn("Stop (ramp down)", "", self._stop)
        hb.addWidget(self.b_start)
        hb.addWidget(self.b_stop)
        self.lay.addLayout(hb)
        self.run_buttons = [self.b_start, self.b_stop]
        self.f.valueChanged.connect(self._update_amp_limit)
        self.finish_layout()
        self.on_disconnected()

    def on_connected(self, cfg):
        super().on_connected(cfg)
        self.f.setRange(0.05, cfg.sine_max_freq_hz, f"max {cfg.sine_max_freq_hz:g} Hz")
        self._update_amp_limit()

    def _update_amp_limit(self, *_):
        cfg = self.ctx.config
        if cfg is None:
            return
        amax, why = cfg.max_sine_amplitude(self.f.value())  # UI-11
        reason = {"TRAVEL_LIMIT": "travel limit", "MAX_SPEED": "speed limit", "MAX_ACCEL": "accel limit"}[why]
        self.a.setRange(0.0, round(amax - 5e-4, 3) if amax > 1e-3 else amax)
        self.a.setLimitText(f"max {amax:.3f} mm at {self.f.value():.3f} Hz ({reason})", warn=why != "TRAVEL_LIMIT")

    def _start(self):
        if self.a.value() <= 0:
            self.ctx.log("Amplitude must be > 0.", "warn")
            return
        mode = self.mode.currentData()
        exp = SineExperiment(
            self.ctx.link,
            self.a.value(),
            self.f.value(),
            manual=(mode == "manual"),
            model=self.ctx.model(),
            run_s=self.run_s.value() if mode == "timed" else None,
        )
        if self.ctx.start_experiment(exp, self):
            self.exp = exp
            self.table.set_rows({})
            self.warn.setText("")
            self.b_export.setEnabled(False)

    @property
    def manual(self):  # kept for scripts: a checkbox-like view of the run mode
        panel = self

        class _Manual:
            def isChecked(self):
                return panel.mode.currentData() == "manual"

            def setChecked(self, on):
                panel.mode.setCurrentIndex(panel.mode.findData("manual" if on else "auto"))

        return _Manual()

    def _update_run_time(self, *_):
        timed = self.mode.currentData() == "timed"
        self.run_s.setEnabled(timed)
        f = self.f.value()
        if timed and f > 0:
            n = max(1, round(self.run_s.value() * f))
            rc = self.ctx.config.sine_ramp_cycles if self.ctx.config else 2
            ramps = 2 * rc / f  # SINE_RAMP_CYCLES up + the same down
            self.run_s.setLimitText(f"{n} full cycles at {f:g} Hz, + {ramps:.1f} s of ramps")
        else:
            self.run_s.setLimitText("")

    def _stop(self):
        if isinstance(self.exp, SineExperiment) and not self.exp.done:
            self.exp.stop()
        else:
            self.ctx.send(P.CMD_STOP)

    def refresh(self):
        exp = self.exp
        if isinstance(exp, SineExperiment) and not exp.done and exp.live is not None:
            self._show(exp.live)

    def _show(self, r):
        rows = r.summary()
        self.table.set_rows(rows, highlight={"X/Xin", "phase raw [deg]", "phase corrected [deg]", "phase model [deg]"})

    def on_experiment_done(self, exp):
        if exp is not self.exp:
            return
        self.set_status(exp.status if not exp.error else f"⚠ {exp.error}")
        self.b_export.setEnabled(exp.run is not None)
        if exp.result is not None:
            self.ctx.last_sine = exp.result
            self._show(exp.result)
            self.show_warnings(exp.notes)
            run = exp.run.between(exp.result.t0 - 2.0 / exp.f, exp.result.t1 + 0.5) if exp.run is not None else None
            if run is not None and len(run):
                self.ctx.show_analysis("sine", run, exp.result)


# ======================================================================
#  Stepped-sine sweep (Sec. 9)
# ======================================================================
class SweepPanel(ExperimentPanel):
    title = "Sweep"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.lay.addWidget(
            note_label(
                "Automated stepped-sine sweep: at each frequency the response is brought to steady state, "
                "fitted, and added to the Bode plot (tab 'Bode'). Amplitudes are limited per frequency (FW-8) "
                "and, if a model is entered, near resonance so the cart stays within the limit below."
            )
        )
        form = QtWidgets.QFormLayout()
        self.f0 = self._dspin(0.05, 20, 3, 0.5, " Hz")
        self.f1 = self._dspin(0.05, 20, 3, 8.0, " Hz")
        self.n = QtWidgets.QSpinBox()
        self.n.setRange(2, 200)
        self.n.setValue(15)
        self.logsp = QtWidgets.QCheckBox("Logarithmic spacing")
        self.logsp.setChecked(True)
        self.amp = self._dspin(0.025, 50, 3, 5.0, " mm")
        self.cart_lim = self._dspin(0, 70, 1, 30.0, " mm")
        self.cart_lim.setToolTip("Cart amplitude limit near resonance (needs the model on the left); 0 = off")
        form.addRow("Start frequency", self.f0)
        form.addRow("Stop frequency", self.f1)
        form.addRow("Points", self.n)
        form.addRow(self.logsp)
        form.addRow("Input amplitude (max)", self.amp)
        form.addRow("Cart amplitude limit", self.cart_lim)
        self.settle = self._dspin(2, 120, 0, 10, " s")
        self.settle.setToolTip(
            "Longest wait per frequency for the response to settle before it is measured anyway "
            "(it moves on sooner as soon as the response is steady)"
        )
        form.addRow("Max settle time per point", self.settle)
        self.lay.addLayout(form)
        hb = QtWidgets.QHBoxLayout()
        self.b_start = _btn("Start sweep", "", self._start, GO_STYLE)
        self.b_cancel = _btn("Cancel", "", self._cancel)
        hb.addWidget(self.b_start)
        hb.addWidget(self.b_cancel)
        self.lay.addLayout(hb)
        self.run_buttons = [self.b_start, self.b_cancel]
        self.finish_layout()
        self.table.setColumnCount(7)
        self.table.setHorizontalHeaderLabels(["f [Hz]", "A [mm]", "X/Xin", "dB", "φ raw", "φ corr", "φ model"])
        for i in range(7):
            self.table.horizontalHeader().setSectionResizeMode(i, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.b_table = _btn("Export Bode table…", "", self._export_table)
        self.b_table.setEnabled(False)
        self.lay.addWidget(self.b_table)
        self.on_disconnected()

    @staticmethod
    def _dspin(lo, hi, dec, val, suffix):
        s = QtWidgets.QDoubleSpinBox()
        s.setRange(lo, hi)
        s.setDecimals(dec)
        s.setValue(val)
        s.setSuffix(suffix)
        return s

    def on_connected(self, cfg):
        super().on_connected(cfg)
        self.f0.setMaximum(cfg.sine_max_freq_hz)
        self.f1.setMaximum(cfg.sine_max_freq_hz)
        self.amp.setMaximum(cfg.travel_limit_mm)

    def _start(self):
        freqs = sweep_frequencies(self.f0.value(), self.f1.value(), self.n.value(), self.logsp.isChecked())
        exp = SweepExperiment(
            self.ctx.link,
            freqs,
            self.amp.value(),
            cart_amp_limit_mm=self.cart_lim.value() or None,
            model=self.ctx.model(),
            settle_timeout_s=self.settle.value(),
        )
        if self.ctx.start_experiment(exp, self):
            self.exp = exp
            self.b_export.setEnabled(False)
            self.b_table.setEnabled(False)
            self.ctx.bode.set_points([], [], [], [])
            self.ctx.bode.set_model(self.ctx.model(), min(freqs) * 0.8, max(freqs) * 1.2)
            self.ctx.show_tab("bode")

    def _cancel(self):
        if isinstance(self.exp, SweepExperiment) and not self.exp.done:
            self.exp.cancel()

    def _rows(self):
        rows = []
        if not isinstance(self.exp, SweepExperiment):
            return rows
        for pt in self.exp.points:
            r = pt.result
            if r is None:
                continue
            rows.append([pt.f, pt.amp, r.ratio, r.ratio_db, r.phase_raw_deg, r.phase_deg, r.phase_model_deg])
        return rows

    def refresh(self):
        if isinstance(self.exp, SweepExperiment):
            rows = self._rows()
            if self.table.rowCount() != len(rows):
                self._fill(rows)

    def _fill(self, rows):
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, v in enumerate(row):
                it = QtWidgets.QTableWidgetItem(fmt_value(v))
                it.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(i, j, it)
        if rows:
            f = [r[0] for r in rows]
            self.ctx.bode.set_points(f, [r[2] for r in rows], [r[5] for r in rows], [r[4] for r in rows])

    def on_experiment_done(self, exp):
        if exp is not self.exp:
            return
        self.set_status(exp.status if not exp.error else f"⚠ {exp.error}")
        self._fill(self._rows())
        self.b_export.setEnabled(exp.run is not None)
        self.b_table.setEnabled(bool(self._rows()))
        errs = [f"{pt.f:.3g} Hz: {pt.error}" for pt in exp.points if pt.error]
        self.show_warnings(errs)

    def _export_table(self):
        if not isinstance(self.exp, SweepExperiment):
            return
        meta = dict(self.exp.params)
        if getattr(self.exp, "saved_path", None):
            meta["run_csv"] = self.exp.saved_path  # the continuous recording the segments refer to
        # every point with its segment in the recording (OMTP-TWIN-REQ TW-D4)
        self.ctx.export_table("sweep", SWEEP_TABLE_HEADER, sweep_table(self.exp.points), meta)


# ======================================================================
#  Continuous frequency ramp (chirp)
# ======================================================================
class ChirpPanel(ExperimentPanel):
    title = "Ramp"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.lay.addWidget(
            note_label(
                "Continuous frequency ramp: the wall frequency rises (or falls) steadily from the start to the "
                "stop frequency at the rate you set, so the whole range can be watched in one run. The amplitude "
                "is reduced automatically as the frequency rises to stay inside the speed/acceleration limits. "
                "Gain and phase curves build up on the Bode tab. Slow ramps give near steady-state curves."
            )
        )
        form = QtWidgets.QFormLayout()
        self.f0 = LimitedSpin(decimals=3, suffix="Hz", step=0.1)
        self.f1 = LimitedSpin(decimals=3, suffix="Hz", step=0.5)
        self.rate = LimitedSpin(decimals=3, suffix="Hz/s", step=0.01)
        self.amp = LimitedSpin(decimals=3, suffix="mm", step=0.5)
        for w, lo, hi, v in ((self.f0, 0.1, 20, 0.5), (self.f1, 0.1, 20, 8.0), (self.rate, 0.001, 5, 0.05),
                             (self.amp, 0.05, 70, 10.0)):
            w.setRange(lo, hi)
            w.setValue(v)
        form.addRow("Start frequency", self.f0)
        form.addRow("Stop frequency", self.f1)
        form.addRow("Ramp rate", self.rate)
        form.addRow("Amplitude (max)", self.amp)
        self.info = QtWidgets.QLabel("-")
        self.info.setWordWrap(True)
        form.addRow("This run", self.info)
        self.lay.addLayout(form)
        hb = QtWidgets.QHBoxLayout()
        self.b_start = _btn("Start ramp", "", self._start, GO_STYLE)
        self.b_stop = _btn("Stop (ramp down)", "", self._stop)
        hb.addWidget(self.b_start)
        hb.addWidget(self.b_stop)
        self.lay.addLayout(hb)
        self.run_buttons = [self.b_start, self.b_stop]
        self.finish_layout()
        self.b_table = _btn("Export curve table…", "", self._export_table)
        self.b_table.setEnabled(False)
        self.lay.addWidget(self.b_table)
        for w in (self.f0, self.f1, self.rate, self.amp):
            w.valueChanged.connect(self._update_info)
        self.on_disconnected()

    def on_connected(self, cfg):
        super().on_connected(cfg)
        self.f0.setRange(0.05, cfg.sine_max_freq_hz, f"max {cfg.sine_max_freq_hz:g} Hz")
        self.f1.setRange(0.05, cfg.sine_max_freq_hz, f"max {cfg.sine_max_freq_hz:g} Hz")
        self.rate.setRange(0.001, cfg.chirp_max_rate_hz_s, f"max {cfg.chirp_max_rate_hz_s:g} Hz/s")
        self.amp.setRange(0.05, cfg.travel_limit_mm, f"limit {cfg.travel_limit_mm:g} mm")
        self._update_info()

    def _recommended(self) -> float | None:
        m = self.ctx.model()
        if m is not None and m.c > 0:
            return recommended_max_rate(m.zeta, m.fn)
        r = self.ctx.last_free
        if r is not None and r.zeta > 0:
            return recommended_max_rate(r.zeta, r.fn)
        return None

    def _update_info(self, *_):
        cfg = self.ctx.config
        if cfg is None:
            self.info.setText("Connect to see the amplitude and duration.")
            return
        f0, f1, rate = self.f0.value(), self.f1.value(), self.rate.value()
        if abs(f1 - f0) < 0.01:
            self.info.setText("Start and stop frequency must differ (use the Sine tab for one frequency).")
            return
        prof = ChirpProfile.from_config(cfg, self.amp.value(), f0, f1, rate)
        text = (
            f"amplitude {prof.amp(f0):.2f} mm at {f0:g} Hz → {prof.amp(f1):.2f} mm at {f1:g} Hz; "
            f"duration {prof.duration_s:.0f} s ({prof.duration_s / 60:.1f} min)"
        )
        rec = self._recommended()
        warn = False
        if rec is not None:
            text += f"<br>For near steady-state curves near resonance keep the rate ≲ {rec:.3g} Hz/s"
            if rate > rec:
                text += " - <b>this rate is faster</b> (peak will read low and late)"
                warn = True
        self.info.setText(text)
        self.info.setStyleSheet("color:#b26a00;" if warn else "")

    def _start(self):
        exp = ChirpExperiment(self.ctx.link, self.amp.value(), self.f0.value(), self.f1.value(), self.rate.value(),
                              model=self.ctx.model())
        if self.ctx.start_experiment(exp, self):
            self.exp = exp
            self.table.set_rows({})
            self.warn.setText("")
            self.b_export.setEnabled(False)
            self.b_table.setEnabled(False)
            self.ctx.bode.set_ramp([], [], [])
            lo, hi = sorted((self.f0.value(), self.f1.value()))
            self.ctx.bode.set_model(self.ctx.model(), lo * 0.8, hi * 1.2)

    def _stop(self):
        if isinstance(self.exp, ChirpExperiment) and not self.exp.done:
            self.exp.stop()
        else:
            self.ctx.send(P.CMD_STOP)

    def refresh(self):
        exp = self.exp
        if isinstance(exp, ChirpExperiment) and not exp.done and exp.partial is not None:
            r = exp.partial
            self.ctx.bode.set_ramp(r.f, r.ratio, r.phase_deg)

    def on_experiment_done(self, exp):
        if exp is not self.exp:
            return
        self.set_status(exp.status if not exp.error else f"⚠ {exp.error}")
        self.b_export.setEnabled(exp.run is not None)
        r = exp.result
        if r is not None:
            self.table.set_rows(r.summary(), highlight={"peak X/Xin", "f at peak [Hz]", "f at -90 deg phase [Hz]"})
            self.show_warnings(r.notes)
            self.ctx.bode.set_ramp(r.f, r.ratio, r.phase_deg)
            self.ctx.show_tab("bode")
            self.b_table.setEnabled(True)

    def _export_table(self):
        r = self.exp.result if isinstance(self.exp, ChirpExperiment) else None
        if r is None:
            return
        meta = dict(self.exp.params)
        if getattr(self.exp, "saved_path", None):
            meta["run_csv"] = self.exp.saved_path
        self.ctx.export_table("ramp", r.HEADER, r.rows(), meta)


# ======================================================================
#  Calibration helpers (Requirements Section 7)
# ======================================================================
class CalibrationPanel(BasePanel):
    title = "Calibration"

    def __init__(self, ctx):
        super().__init__(ctx)
        outer = QtWidgets.QVBoxLayout(self)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        inner = QtWidgets.QWidget()
        scroll.setWidget(inner)
        lay = QtWidgets.QVBoxLayout(inner)
        lay.addWidget(
            note_label(
                "Each helper computes a corrected constant. Copy the line into "
                "firmware/OMTP_Firmware/config.h and re-upload - the firmware is the only source of truth."
            )
        )
        self.exp = None

        # 1. motor travel
        g1 = QtWidgets.QGroupBox("1. Motor travel → MOTOR_MM_PER_REV")
        f1 = QtWidgets.QFormLayout(g1)
        self.mt_d = QtWidgets.QDoubleSpinBox()
        self.mt_d.setRange(5, 150)
        self.mt_d.setValue(80)
        self.mt_d.setSuffix(" mm")
        f1.addRow("Commanded move D", self.mt_d)
        hb = QtWidgets.QHBoxLayout()
        hb.addWidget(_btn("a) Go to −D/2", "", lambda: self.ctx.send(P.cmd_goto(-self.mt_d.value() / 2))))
        hb.addWidget(_btn("b) Move to +D/2", "", lambda: self.ctx.send(P.cmd_goto(self.mt_d.value() / 2))))
        f1.addRow(hb)
        self.mt_meas = QtWidgets.QDoubleSpinBox()
        self.mt_meas.setRange(0, 200)
        self.mt_meas.setDecimals(3)
        self.mt_meas.setSuffix(" mm")
        f1.addRow("Measured wall travel", self.mt_meas)
        self.mt_out = QtWidgets.QLabel("-")
        f1.addRow("New value", self.mt_out)
        self.mt_meas.valueChanged.connect(self._calc)
        self.mt_d.valueChanged.connect(self._calc)
        lay.addWidget(g1)

        # 2. sensor travel
        g2 = QtWidgets.QGroupBox("2. Sensor travel → MOUSE_CPI (mouse) / TOF_GAIN (ToF)")
        f2 = QtWidgets.QFormLayout(g2)
        f2.addRow(note_label(
            "Zero the sensor, move the cart a known distance against a reference (e.g. 100 mm). "
            "The same MOUSE_CPI is used whether the mouse is on the ESP32 or on the PC."))
        f2.addRow(_btn("a) Zero sensor", "", lambda: self.ctx.zero_sensor()))
        self.st_rep = QtWidgets.QLabel("-")
        f2.addRow("Reported x", self.st_rep)
        self.st_true = QtWidgets.QDoubleSpinBox()
        self.st_true.setRange(0, 300)
        self.st_true.setDecimals(3)
        self.st_true.setSuffix(" mm")
        f2.addRow("b) Actual distance moved", self.st_true)
        self.st_out = QtWidgets.QLabel("-")
        f2.addRow("New value", self.st_out)
        self.st_true.valueChanged.connect(self._calc)
        lay.addWidget(g2)

        # 3. phase delay
        g3 = QtWidgets.QGroupBox("3. Phase delay → PHASE_DELAY_S / TOF_PHASE_DELAY_S / PC_MOUSE_PHASE_DELAY_S")
        f3 = QtWidgets.QFormLayout(g3)
        f3.addRow(note_label("Measure fn with a free response, then run a sine at fn: the model phase there is exactly −90°."))
        self.pd_fn = QtWidgets.QDoubleSpinBox()
        self.pd_fn.setRange(0.05, 20)
        self.pd_fn.setDecimals(4)
        self.pd_fn.setSuffix(" Hz")
        self.pd_fn.setValue(3.0)
        self.pd_amp = QtWidgets.QDoubleSpinBox()
        self.pd_amp.setRange(0.05, 20)
        self.pd_amp.setDecimals(3)
        self.pd_amp.setValue(1.0)
        self.pd_amp.setSuffix(" mm")
        f3.addRow("Natural frequency fn", self.pd_fn)
        f3.addRow(_btn("Use fn from the last free response", "", self._fn_from_free))
        f3.addRow("Input amplitude (small!)", self.pd_amp)
        f3.addRow(_btn("Run sine at fn and measure", "", self._run_phase, GO_STYLE))
        self.pd_out = QtWidgets.QLabel("-")
        f3.addRow("Result", self.pd_out)
        lay.addWidget(g3)

        # 4. speed / accel limits
        g4 = QtWidgets.QGroupBox("4. Speed and acceleration limits")
        f4 = QtWidgets.QFormLayout(g4)
        f4.addRow(
            note_label(
                "Mark the wall/belt, run repeated moves at MAX_SPEED / MAX_ACCEL, and check the wall returns to "
                "the mark. Raise the limits in config.h in steps; set the final limits 20-30 % below the first "
                "value at which steps are lost."
            )
        )
        self.sh_d = QtWidgets.QDoubleSpinBox()
        self.sh_d.setRange(1, 75)
        self.sh_d.setValue(30)
        self.sh_d.setSuffix(" mm")
        self.sh_n = QtWidgets.QSpinBox()
        self.sh_n.setRange(1, 200)
        self.sh_n.setValue(10)
        f4.addRow("Move between ±", self.sh_d)
        f4.addRow("Cycles", self.sh_n)
        f4.addRow(_btn("Run back-and-forth test", "", self._run_shuttle, GO_STYLE))
        self.sh_out = QtWidgets.QLabel("-")
        f4.addRow("Status", self.sh_out)
        lay.addWidget(g4)

        # 5. slip check
        g5 = QtWidgets.QGroupBox("5. Sensor slip check")
        f5 = QtWidgets.QFormLayout(g5)
        f5.addRow(note_label("Mark a cart position, run several large free responses, return the cart to the mark and compare."))
        hb5 = QtWidgets.QHBoxLayout()
        hb5.addWidget(_btn("Store reading at mark", "", self._mark))
        hb5.addWidget(_btn("Compare", "", self._compare))
        f5.addRow(hb5)
        self.sl_out = QtWidgets.QLabel("-")
        f5.addRow("Drift", self.sl_out)
        lay.addWidget(g5)
        self._mark_x: float | None = None

        # 6. mouse direction bias (x creeps away during oscillation)
        g7 = QtWidgets.QGroupBox("6. Mouse direction bias (x creeps during oscillation)")
        f7 = QtWidgets.QFormLayout(g7)
        f7.addRow(note_label(
            "If the mouse reads one direction slightly short, x slides away a little every cycle. The "
            "correction adds β × (distance travelled since the sensor zero) to x, i.e. moves in +x count "
            "(1 + β), moves in −x count (1 − β). To measure it: keep the wall centred, run a sine (a few mm, "
            "near resonance is fine) for 15 s or more, then press Measure; repeat once to refine. Do this "
            "before step 2 (MOUSE_CPI). Both mouse modes; stored on this PC."))
        self.mb_beta = QtWidgets.QDoubleSpinBox()
        self.mb_beta.setRange(-20.0, 20.0)
        self.mb_beta.setDecimals(3)
        self.mb_beta.setSingleStep(0.1)
        self.mb_beta.setSuffix(" %")
        self.mb_beta.setToolTip("0 = no correction. Positive: the mouse reads +x moves short, so x creeps negative.")
        self.mb_beta.setValue(self.ctx.link.mouse_bias * 100.0)
        self.mb_beta.valueChanged.connect(lambda v: self.ctx.set_mouse_bias(v / 100.0))
        f7.addRow("Correction β", self.mb_beta)
        self.mb_window = QtWidgets.QSpinBox()
        self.mb_window.setRange(5, 290)
        self.mb_window.setValue(20)
        self.mb_window.setSuffix(" s")
        f7.addRow("Use the last", self.mb_window)
        hb7 = QtWidgets.QHBoxLayout()
        hb7.addWidget(_btn("Measure and apply", "Estimate β from the last seconds of live data and add it to the correction", self._measure_bias, GO_STYLE))
        hb7.addWidget(_btn("Reset to 0", "", lambda: self.mb_beta.setValue(0.0)))
        f7.addRow(hb7)
        self.mb_out = QtWidgets.QLabel("-")
        self.mb_out.setWordWrap(True)
        f7.addRow("Result", self.mb_out)
        lay.addWidget(g7)

        g6 = QtWidgets.QGroupBox("config.h lines")
        v6 = QtWidgets.QVBoxLayout(g6)
        self.out = QtWidgets.QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setMaximumHeight(110)
        f = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont)
        self.out.setFont(f)
        v6.addWidget(self.out)
        v6.addWidget(_btn("Copy to clipboard", "", lambda: QtWidgets.QApplication.clipboard().setText(self.out.toPlainText())))
        lay.addWidget(g6)
        lay.addStretch(1)
        self._lines: dict[str, str] = {}

    def _set_line(self, key: str, line: str):
        self._lines[key] = line
        self.out.setPlainText("\n".join(self._lines.values()))

    def _calc(self, *_):
        cfg = self.ctx.config
        if cfg is None:
            return
        D, meas = self.mt_d.value(), self.mt_meas.value()
        if meas > 0:
            new = cfg.motor_mm_per_rev * meas / D
            self.mt_out.setText(f"<b>{new:.4f}</b> mm/rev (was {cfg.motor_mm_per_rev:.4f})")
            self._set_line("motor", f"constexpr float MOTOR_MM_PER_REV = {new:.4f}f;")
        row = self.ctx.latest_row()
        true = self.st_true.value()
        if row is not None and true > 0 and abs(row[3]) > 1e-3 and self.ctx.sensor_mode == "tof":
            new = cfg.tof_gain * true / abs(row[3])  # reported = gain * distance change
            self.st_out.setText(f"<b>{new:.4f}</b> (was {cfg.tof_gain:g})")
            self._set_line("sensor", f"constexpr float TOF_GAIN = {new:.4f}f;")
        elif row is not None and true > 0 and abs(row[3]) > 1e-3:
            # reported = counts * 25.4 / CPI  ->  true CPI = CPI * reported / actual
            new = cfg.mouse_cpi * abs(row[3]) / true
            self.st_out.setText(f"<b>{new:.1f}</b> counts/inch (was {cfg.mouse_cpi:g})")
            self._set_line("sensor", f"constexpr float MOUSE_CPI = {new:.1f}f;")

    def refresh(self):
        row = self.ctx.latest_row()
        if row is not None:
            self.st_rep.setText(f"{row[3]:.4f} mm")
            if self.st_true.value() > 0:
                self._calc()

    def _fn_from_free(self):
        r = self.ctx.last_free
        if r is None:
            self.ctx.log("Run a free response first.", "warn")
            return
        self.pd_fn.setValue(r.fn)

    def _run_phase(self):
        exp = SineExperiment(self.ctx.link, self.pd_amp.value(), self.pd_fn.value(), manual=False)
        if self.ctx.start_experiment(exp, self):
            self.exp = exp
            self.pd_out.setText("running…")

    def _run_shuttle(self):
        exp = ShuttleExperiment(self.ctx.link, self.sh_d.value(), self.sh_n.value())
        if self.ctx.start_experiment(exp, self):
            self.exp = exp
            self.sh_out.setText("running…")

    def _measure_bias(self):
        if self.ctx.sensor_mode not in ("esp", "pc"):
            self.mb_out.setText("Only for the mouse sensor modes.")
            return
        if not self.ctx.connected:
            self.mb_out.setText("Connect first.")
            return
        run = self.ctx.buffer.latest_seconds(self.mb_window.value())
        try:
            est = estimate_direction_bias(run.t, run.x)
        except ValueError as exc:
            self.mb_out.setText(f"⚠ {exc}")
            return
        old = self.ctx.link.mouse_bias
        self.mb_beta.setValue((old + est.beta_delta) * 100.0)  # applies it (valueChanged)
        self.mb_out.setText(
            f"x crept <b>{est.drift_mm:+.2f} mm</b> over {est.travel_mm / 1000:.2f} m of travel in "
            f"{est.duration_s:.0f} s ({est.drift_per_m:+.2f} mm/m) → β {old * 100:+.3f} % → "
            f"<b>{(old + est.beta_delta) * 100:+.3f} %</b>"
        )

    def _mark(self):
        row = self.ctx.latest_row()
        if row is not None:
            self._mark_x = float(row[3])
            self.sl_out.setText(f"mark stored at x = {self._mark_x:.4f} mm")

    def _compare(self):
        row = self.ctx.latest_row()
        if row is None or self._mark_x is None:
            return
        d = float(row[3]) - self._mark_x
        ok = abs(d) < 0.1
        self.sl_out.setText(f"<b>{d:+.4f} mm</b> " + ("(OK, < 0.1 mm)" if ok else "(<span style='color:#c62828'>> 0.1 mm: slipping?</span>)"))

    def on_experiment_status(self, exp):
        if exp is self.exp:
            if isinstance(exp, ShuttleExperiment):
                self.sh_out.setText(exp.status)
            else:
                self.pd_out.setText(exp.status)

    def on_experiment_done(self, exp):
        if exp is not self.exp:
            return
        if isinstance(exp, ShuttleExperiment):
            self.sh_out.setText(exp.status if not exp.error else f"⚠ {exp.error}")
            return
        r = exp.result
        if r is None:
            self.pd_out.setText(f"⚠ {exp.error or 'no result'}")
            return
        new = phase_delay_from_resonance(r.phase_raw_deg, exp.f)
        name = {"pc": "PC_MOUSE_PHASE_DELAY_S", "tof": "TOF_PHASE_DELAY_S"}.get(self.ctx.sensor_mode, "PHASE_DELAY_S")
        self.pd_out.setText(f"φ_raw = {r.phase_raw_deg:.2f}° at {exp.f:.4f} Hz → <b>{name} = {new:.6f} s</b>")
        self._set_line("phase_" + name, f"constexpr float {name} = {new:.6f}f;")


# ======================================================================
#  Simulator controls (only when connected to the simulator)
# ======================================================================
class SimulatorPanel(BasePanel):
    def __init__(self, ctx):
        super().__init__(ctx)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        box = QtWidgets.QGroupBox("Simulator (no hardware)")
        f = QtWidgets.QFormLayout(box)
        self.pluck = QtWidgets.QDoubleSpinBox()
        self.pluck.setRange(-40, 40)
        self.pluck.setValue(10)
        self.pluck.setSuffix(" mm")
        f.addRow("Hand displacement", self.pluck)
        f.addRow(_btn("Displace && release cart", "A simulated hand pulls the cart, holds 1 s, releases.", self._pluck))
        self.vals = {}
        grid = QtWidgets.QGridLayout()
        specs = (("m", 0.6, "kg"), ("k1", 90.0, "N/m"), ("k2", 90.0, "N/m"), ("c", 0.7, "N·s/m"), ("Fc", 0.01, "N"))
        for i, (name, val, suf) in enumerate(specs):
            s = QtWidgets.QDoubleSpinBox()
            s.setRange(0, 1e4)
            s.setDecimals(3)
            s.setValue(val)
            s.setSuffix(f" {suf}")
            self.vals[name] = s
            grid.addWidget(QtWidgets.QLabel(name), i // 2, 2 * (i % 2))
            grid.addWidget(s, i // 2, 2 * (i % 2) + 1)
        f.addRow(grid)
        f.addRow(_btn("Apply physics", "", self._apply))
        lay.addWidget(box)

    def _pluck(self):
        self.ctx.send(f"SIM_PLUCK {self.pluck.value():.3f} 1.0")

    def _apply(self):
        v = {k: s.value() for k, s in self.vals.items()}
        if v["m"] <= 0 or v["k1"] + v["k2"] <= 0:
            self.ctx.log("m and k1 + k2 must be > 0", "warn")
            return
        self.ctx.send(f"SIM_SET {v['m']} {v['k1']} {v['k2']} {v['c']} {v['Fc']}")
