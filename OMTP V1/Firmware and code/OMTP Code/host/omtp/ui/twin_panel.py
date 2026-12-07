"""Twin tab (OMTP-TWIN-REQ §9, TW-U1 to TW-U8).

A thin UI over omtp/twin (TW-G1: no calculation lives only here):
  parameters with source and uncertainty, derived wn, fn, zeta, c_cr, G0 (TW-U1)
  model level, block switches, friction on/off and an Fc slider, predicted runs (TW-U2)
  time view: measured vs simulated with the residual and readouts (TW-U3)
  frequency view: model Bode, measured points (settled filled, unsettled hollow),
      click for the pointwise readout (TW-U4)
  s-plane (TW-U5), virtual sensors (TW-U6), two-cart animation (TW-U7),
  figure (report style) and data export from every view (TW-U8)
"""

from __future__ import annotations

import datetime as _dt
import math
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets

from .. import filters
from ..twin import compare, frf, io, sensors
from ..twin.blocks import LEVELS, parse_level
from ..twin.params import SCALARS, ParamError, ParamSet, list_sets
from .plots import AQUA, BLUE, GRAY, ORANGE, VIOLET
from .widgets import FlowLayout, labelled

DATA_RUNS = io.RUNS_DIR
EXPORT_DIR = io.TWIN_DIR
UI_BLOCKS = ("friction", "smooth", "hidden_mass", "cubic", "delay", "quant", "poll", "bias", "accel")
LEVEL_COLOURS = [BLUE, ORANGE, AQUA, VIOLET]
INPUTS = {
    "free": "free x0=5 duration=6",
    "step": "step 0 20 speed=1000 accel=15000 record=5",
    "sine": "sine 5 1 time=6",
    "sweep": "sweep 4 8 9 1.1 lin=1 settle=10",
    "ramp": "ramp 1.1 4 8 0.2",
}


def _btn(text, slot, tip=""):
    b = QtWidgets.QPushButton(text)
    b.clicked.connect(slot)
    if tip:
        b.setToolTip(tip)
    return b


class TwinPanel(QtWidgets.QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.ps: ParamSet | None = None
        self.lr = None  # LoadedRun being compared
        self.sim: dict | None = None  # simulate_run output for the current spec
        self.points: list[dict] = []  # measured sweep points
        self._job: Future | None = None
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._anim_i = 0
        self._build()
        self.refresh_sets()

    # ------------------------------------------------------------------
    #  Layout
    # ------------------------------------------------------------------
    def _build(self):
        outer = QtWidgets.QHBoxLayout(self)
        outer.setContentsMargins(2, 2, 2, 2)
        split = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        outer.addWidget(split)

        ctl = QtWidgets.QWidget()
        cl = QtWidgets.QVBoxLayout(ctl)
        cl.setContentsMargins(2, 2, 2, 2)

        # --- parameter set (TW-U1)
        g = QtWidgets.QGroupBox("Parameter set")
        gl = QtWidgets.QVBoxLayout(g)
        row = QtWidgets.QHBoxLayout()
        self.set_combo = QtWidgets.QComboBox()
        self.set_combo.currentTextChanged.connect(self._load_set)
        row.addWidget(self.set_combo, 1)
        row.addWidget(_btn("⟳", self.refresh_sets, "Refresh the list (host/params/)"))
        gl.addLayout(row)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(_btn("Save", self._save_set))
        row.addWidget(_btn("Save as…", self._save_set_as))
        row.addWidget(_btn("New…", self._new_set))
        gl.addLayout(row)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("Configuration"))
        self.config_combo = QtWidgets.QComboBox()
        self.config_combo.setToolTip("Mass and damper configuration: sets m_tot and c (default: the run's tags)")
        self.config_combo.currentTextChanged.connect(lambda *_: self._params_changed())
        row.addWidget(self.config_combo, 1)
        gl.addLayout(row)
        self.table = QtWidgets.QTableWidget(len(SCALARS), 4)
        self.table.setHorizontalHeaderLabels(["parameter", "value", "sigma", "source"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.table.setMinimumHeight(220)
        self.table.itemChanged.connect(self._table_edited)
        gl.addWidget(self.table)
        self.derived = QtWidgets.QLabel("-")
        self.derived.setWordWrap(True)
        self.derived.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        self.derived.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        gl.addWidget(self.derived)
        cl.addWidget(g)

        # --- model (TW-U2)
        g = QtWidgets.QGroupBox("Model")
        gl = QtWidgets.QGridLayout(g)
        self.level = QtWidgets.QComboBox()
        self.level.addItems(list(LEVELS))
        self.level.setCurrentText("M2")
        self.level.currentTextChanged.connect(self._level_changed)
        gl.addWidget(QtWidgets.QLabel("Level"), 0, 0)
        gl.addWidget(self.level, 0, 1)
        self.solver = QtWidgets.QComboBox()
        self.solver.addItems(["auto", "rk4", "exact"])
        self.solver.currentTextChanged.connect(lambda *_: self.recompute())
        gl.addWidget(QtWidgets.QLabel("Solver"), 0, 2)
        gl.addWidget(self.solver, 0, 3)
        self.block_boxes = {}
        for i, b in enumerate(UI_BLOCKS):
            cb = QtWidgets.QCheckBox(b)
            cb.toggled.connect(lambda *_: self.recompute())
            self.block_boxes[b] = cb
            gl.addWidget(cb, 1 + i // 3, i % 3)
        r = 1 + (len(UI_BLOCKS) + 2) // 3
        self.fc_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.fc_slider.setRange(0, 500)
        self.fc_slider.setToolTip("Coulomb friction Fc [N] (0 - 0.5 N); a real-motion parameter")
        self.fc_slider.valueChanged.connect(self._fc_moved)
        self.fc_label = QtWidgets.QLabel("Fc -")
        gl.addWidget(QtWidgets.QLabel("Friction"), r, 0)
        gl.addWidget(self.fc_slider, r, 1, 1, 2)
        gl.addWidget(self.fc_label, r, 3)
        cl.addWidget(g)

        # --- input (recorded run or predicted)
        g = QtWidgets.QGroupBox("Input")
        gl = QtWidgets.QGridLayout(g)
        self.run_combo = QtWidgets.QComboBox()
        self.run_combo.setToolTip("Recorded runs in data/runs (newest first)")
        gl.addWidget(QtWidgets.QLabel("Recorded run"), 0, 0)
        gl.addWidget(self.run_combo, 0, 1, 1, 2)
        gl.addWidget(_btn("Replay", self._replay_selected, "Replay this run through the model"), 0, 3)
        gl.addWidget(_btn("Browse…", self._browse_run), 1, 3)
        gl.addWidget(_btn("⟳ list", self._refresh_runs), 1, 2)
        self.input_kind = QtWidgets.QComboBox()
        self.input_kind.addItems(list(INPUTS))
        self.input_kind.currentTextChanged.connect(lambda k: self.action.setText(INPUTS[k]))
        self.action = QtWidgets.QLineEdit(INPUTS["free"])
        self.action.setToolTip("An omtp_cli action: the wall trajectory comes from the device emulator")
        gl.addWidget(QtWidgets.QLabel("Predict"), 2, 0)
        gl.addWidget(self.input_kind, 2, 1)
        gl.addWidget(self.action, 3, 0, 1, 3)
        self.b_predict = _btn("Run", self._predict, "Predict this test with the model (simulated run, source=twin)")
        gl.addWidget(self.b_predict, 3, 3)
        self.status = QtWidgets.QLabel("Load a parameter set, then replay a run or predict a test.")
        self.status.setWordWrap(True)
        self.status.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        gl.addWidget(self.status, 4, 0, 1, 4)
        cl.addWidget(g)
        cl.addStretch(1)
        sc = QtWidgets.QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(ctl)
        sc.setMinimumWidth(250)
        split.addWidget(sc)

        # --- views
        self.views = QtWidgets.QTabWidget()
        split.addWidget(self.views)
        split.setStretchFactor(1, 1)
        self._build_time()
        self._build_freq()
        self._build_splane()
        self._build_sensors()
        self._build_anim()
        self._level_changed("M2")
        self._refresh_runs()

    def _view(self, title: str, exports: list[tuple[str, callable]]):
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        glw = pg.GraphicsLayoutWidget()
        v.addWidget(glw, 1)
        row = QtWidgets.QHBoxLayout()
        readout = QtWidgets.QLabel("")
        readout.setStyleSheet("font-family: Consolas, monospace;")
        readout.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        # long readouts wrap instead of widening the window (16:10 laptop screens)
        readout.setWordWrap(True)
        readout.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        row.addWidget(readout, 1)
        for text, slot in exports:
            row.addWidget(_btn(text, slot))
        v.addLayout(row)
        self.views.addTab(w, title)
        return glw, readout, v

    def _build_time(self):
        glw, self.t_readout, _ = self._view("Time", [("Export figure", self._export_time_fig),
                                                    ("Export data", self._export_time_data)])
        self.p_x = glw.addPlot(row=0, col=0)
        self.p_r = glw.addPlot(row=1, col=0)
        self.p_r.setXLink(self.p_x)
        for p, lab in ((self.p_x, "cart x [mm]"), (self.p_r, "model − measured [mm]")):
            p.showGrid(x=True, y=True, alpha=0.15)
            p.setLabel("left", lab)
        self.p_r.setLabel("bottom", "time from the start of the record [s]")
        glw.ci.layout.setRowStretchFactor(0, 3)
        self.p_x.addLegend(offset=(10, 5))
        self.p_x.scene().sigMouseMoved.connect(self._time_mouse)

    def _build_freq(self):
        glw, self.f_readout, _ = self._view("Frequency", [("Export figure", self._export_freq_fig),
                                                         ("Export data", self._export_freq_data)])
        self.p_g = glw.addPlot(row=0, col=0)
        self.p_ph = glw.addPlot(row=1, col=0)
        self.p_ph.setXLink(self.p_g)
        self.p_g.setLabel("left", "|X/Xw| [dB]")
        self.p_ph.setLabel("left", "phase [deg]")
        self.p_ph.setLabel("bottom", "frequency [Hz]")
        for p in (self.p_g, self.p_ph):
            p.showGrid(x=True, y=True, alpha=0.15)
        self.p_g.addLegend(offset=(10, 5))
        self.f_cursor = [pg.InfiniteLine(angle=90, pen=pg.mkPen(GRAY, style=QtCore.Qt.PenStyle.DashLine))
                         for _ in range(2)]
        self.p_g.addItem(self.f_cursor[0])
        self.p_ph.addItem(self.f_cursor[1])
        self.p_g.scene().sigMouseClicked.connect(self._freq_click)
        self.f_readout.setText("Click a frequency for the pointwise readout.")

    def _build_splane(self):
        glw, self.s_readout, _ = self._view("s-plane", [("Export figure", self._export_splane_fig)])
        self.p_s = glw.addPlot()
        self.p_s.showGrid(x=True, y=True, alpha=0.15)
        self.p_s.setLabel("bottom", "Re(s) [rad/s]")
        self.p_s.setLabel("left", "Im(s) [rad/s]")
        self.p_s.addLine(x=0, pen=pg.mkPen(GRAY))
        self.p_s.addLine(y=0, pen=pg.mkPen(GRAY))

    def _build_sensors(self):
        glw, self.v_readout, vbox = self._view("Virtual sensors", [("Export figure", self._export_sensor_fig),
                                                                  ("Export data", self._export_sensor_data)])
        bar = QtWidgets.QWidget()
        flow = FlowLayout(bar, hspacing=10)
        vbox.insertWidget(0, bar)
        self.fa = QtWidgets.QDoubleSpinBox()
        self.fa.setRange(1, 2000)
        self.fa.setValue(100)
        self.fa.setSuffix(" Hz")
        self.za = QtWidgets.QDoubleSpinBox()
        self.za.setRange(0.01, 2)
        self.za.setSingleStep(0.05)
        self.za.setValue(0.7)
        self.ftype = QtWidgets.QComboBox()
        self.ftype.addItems(["none", "lowpass1", "highpass1", "butter2"])
        self.ffc = QtWidgets.QDoubleSpinBox()
        self.ffc.setRange(0.1, 400)
        self.ffc.setValue(20)
        self.ffc.setSuffix(" Hz")
        self.fmode = QtWidgets.QComboBox()
        self.fmode.addItems(["causal", "zero_phase"])
        for w, lab in ((self.fa, "accelerometer fa"), (self.za, "ζa"), (self.ftype, "filter"), (self.ffc, "fc"),
                       (self.fmode, "mode")):
            flow.addWidget(labelled(lab, w))
            sig = w.valueChanged if hasattr(w, "valueChanged") else w.currentTextChanged
            sig.connect(lambda *_: self._draw_sensors())
        self.p_a = glw.addPlot(row=0, col=0)
        self.p_af = glw.addPlot(row=1, col=0)
        self.p_a.setLabel("left", "acceleration [mm/s²]")
        self.p_a.setLabel("bottom", "time [s]")
        self.p_af.setLabel("left", "amplitude spectrum [mm/s²]")
        self.p_af.setLabel("bottom", "frequency [Hz]")
        self.p_af.setLogMode(x=False, y=True)
        for p in (self.p_a, self.p_af):
            p.showGrid(x=True, y=True, alpha=0.15)
        self.p_a.addLegend(offset=(10, 5))

    def _build_anim(self):
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)
        self.p_anim = pg.PlotWidget()
        self.p_anim.setYRange(-0.6, 2.2)
        self.p_anim.hideAxis("left")
        self.p_anim.setLabel("bottom", "position [mm]")
        self.p_anim.setMouseEnabled(x=False, y=False)
        v.addWidget(self.p_anim, 1)
        self.anim_items = {
            "wall": pg.BarGraphItem(x=[0], height=[2.6], width=2.0, y0=-0.5, brush=GRAY),
            "meas": pg.BarGraphItem(x=[0], height=[0.6], width=12.0, y0=1.2, brush="#1f1f1f"),
            "twin": pg.BarGraphItem(x=[0], height=[0.6], width=12.0, y0=0.2, brush=BLUE),
        }
        for it in self.anim_items.values():
            self.p_anim.addItem(it)
        for text, y, col in (("measured cart", 1.95, "#1f1f1f"), ("twin cart", 0.95, BLUE)):
            ti = pg.TextItem(text, color=col, anchor=(0, 0.5))
            ti.setPos(-75, y)
            self.p_anim.addItem(ti)
        self.anim_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.anim_slider.valueChanged.connect(self._anim_seek)
        v.addWidget(self.anim_slider)
        bar = QtWidgets.QWidget()
        row = FlowLayout(bar, hspacing=10)
        self.b_play = _btn("▶ Play", self._anim_toggle)
        row.addWidget(self.b_play)
        self.anim_speed = QtWidgets.QComboBox()
        self.anim_speed.addItems(["0.1×", "0.25×", "0.5×", "1×"])
        self.anim_speed.setCurrentText("0.25×")
        row.addWidget(labelled("speed", self.anim_speed))
        self.anim_label = QtWidgets.QLabel("t = -")
        self.anim_label.setMinimumWidth(80)
        row.addWidget(self.anim_label)
        v.addWidget(bar)
        self.views.addTab(w, "Animation")
        self.anim_timer = QtCore.QTimer(self, interval=33, timeout=self._anim_tick)

    # ------------------------------------------------------------------
    #  Parameter set
    # ------------------------------------------------------------------
    def refresh_sets(self):
        cur = self.set_combo.currentText()
        self.set_combo.blockSignals(True)
        self.set_combo.clear()
        self.set_combo.addItems(list_sets())
        saved = self.ctx._settings.value("twin/params", "", type=str) if hasattr(self.ctx, "_settings") else ""
        want = cur or saved
        if want and self.set_combo.findText(want) >= 0:
            self.set_combo.setCurrentText(want)
        self.set_combo.blockSignals(False)
        if self.set_combo.currentText():
            self._load_set(self.set_combo.currentText())

    def set_params(self, ps: ParamSet):
        """Use this parameter set (also from code / tests)."""
        self.ps = ps
        self.config_combo.blockSignals(True)
        self.config_combo.clear()
        self.config_combo.addItem("(from the run's tags)")
        self.config_combo.addItems(list(ps.data.get("configs", {})))
        self.config_combo.blockSignals(False)
        self._fill_table()
        fc = ps.get("Fc_N")
        self.fc_slider.blockSignals(True)
        self.fc_slider.setValue(int(round(fc * 1000)))
        self.fc_slider.blockSignals(False)
        self.fc_label.setText(f"Fc {fc:.3f} N")
        self._params_changed()

    def _load_set(self, name: str):
        if not name:
            return
        try:
            self.set_params(ParamSet.load(name))
            if hasattr(self.ctx, "_settings"):
                self.ctx._settings.setValue("twin/params", name)
            self.status.setText(f"Parameter set {name} (sha256 {self.ps.hash()[:10]}…)")
        except ParamError as exc:
            self.status.setText(f"⚠ {exc}")

    def _fill_table(self):
        self.table.blockSignals(True)
        for i, key in enumerate(SCALARS):
            e = self.ps.entry(key)
            cells = [key, f"{float(e.get('value') or 0.0):.6g}",
                     "" if e.get("sigma") is None else f"{e['sigma']:.3g}",
                     e.get("source", "default") + (f" ({e['method']})" if e.get("method") else "")]
            for j, text in enumerate(cells):
                it = QtWidgets.QTableWidgetItem(text)
                if j != 1:
                    it.setFlags(it.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
                if j == 3 and e.get("runs"):
                    it.setToolTip("runs: " + ", ".join(e["runs"]))
                self.table.setItem(i, j, it)
        self.table.blockSignals(False)

    def _table_edited(self, item):
        if item.column() != 1 or self.ps is None:
            return
        key = self.table.item(item.row(), 0).text()
        try:
            v = float(item.text())
        except ValueError:
            self._fill_table()
            return
        old = self.ps.entry(key)
        try:
            self.ps.set(key, v, source="manual", sigma=old.get("sigma"))
        except ParamError as exc:
            self.status.setText(f"⚠ {exc}")
        self._fill_table()
        if key == "Fc_N":
            self.fc_slider.blockSignals(True)
            self.fc_slider.setValue(int(round(v * 1000)))
            self.fc_slider.blockSignals(False)
        self._params_changed()

    def _save_set(self):
        if self.ps is not None:
            try:
                p = self.ps.save()
                self.status.setText(f"Saved {p}")
            except ParamError as exc:
                self.status.setText(f"⚠ {exc}")

    def _save_set_as(self):
        if self.ps is None:
            return
        name, ok = QtWidgets.QInputDialog.getText(self, "Save parameter set as", "Name:")
        if ok and name:
            self.ps.data["name"] = name
            self.ps.path = None
            self._save_set()
            self.refresh_sets()
            self.set_combo.setCurrentText(name)

    def _new_set(self):
        name, ok = QtWidgets.QInputDialog.getText(self, "New parameter set", "Name (placeholder values to fill in):")
        if ok and name:
            ps = ParamSet.template(name)
            ps.save()
            self.refresh_sets()
            self.set_combo.setCurrentText(name)

    def _config(self):
        c = self.config_combo.currentText()
        if not c or c.startswith("("):
            return None if self.lr is None else self.ps.config_from_tags(self.lr.tags)
        return c

    def _params_changed(self):
        if self.ps is None:
            return
        try:
            d = self.ps.plant(self._config()).derived()
            self.derived.setText(
                f"m_tot {d['m_total_kg']:.4g} kg · k {d['k_N_m']:.4g} N/m · G0 {d['G0']:.4f}<br>"
                f"ωn {d['wn_rad_s']:.4g} rad/s · fn {d['fn_Hz']:.4g} Hz · ζ {d['zeta']:.4g} · "
                f"c_cr {d['c_cr_N_s_m']:.4g} N·s/m · dead band ±{d['dead_band_mm']:.3g} mm")
        except ParamError as exc:
            self.derived.setText(f"⚠ {exc}")
            return
        self.recompute()

    # ------------------------------------------------------------------
    #  Model spec
    # ------------------------------------------------------------------
    def _level_changed(self, level):
        on = LEVELS[level]["on"]
        for b, cb in self.block_boxes.items():
            cb.blockSignals(True)
            cb.setChecked(b in on)
            cb.blockSignals(False)
        self.recompute()

    def spec(self):
        level = self.level.currentText()
        base = LEVELS[level]["on"]
        name = level
        for b in UI_BLOCKS:
            want = self.block_boxes[b].isChecked()
            if want and b not in base:
                name += f"+{b}"
            elif not want and b in base:
                name += f"-{b}"
        return parse_level(name)

    def _fc_moved(self, v):
        self.fc_label.setText(f"Fc {v / 1000:.3f} N")
        self.recompute()

    # ------------------------------------------------------------------
    #  Runs
    # ------------------------------------------------------------------
    def _refresh_runs(self):
        self.run_combo.clear()
        files = sorted((p for p in DATA_RUNS.glob("omtp_*.csv") if "_table_" not in p.name),
                       key=lambda p: p.stat().st_mtime, reverse=True)
        for p in files:
            self.run_combo.addItem(p.name, str(p))

    def _browse_run(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Run to replay", str(DATA_RUNS), "CSV files (*.csv)")
        if path:
            self.load_run(path)

    def _replay_selected(self):
        p = self.run_combo.currentData()
        if p:
            self.load_run(p)

    def load_run(self, path):
        try:
            self.lr = io.load_run(path)
        except io.TwinError as exc:
            self.status.setText(f"⚠ {exc.message}")
            return
        self.points = []
        if self.lr.kind in ("sweep", "sine"):
            from ..twin.runs import config_of, sensor_mode_of, sweep_segments

            segs, note = sweep_segments(self.lr)
            run = self.lr.run
            mode, _ = sensor_mode_of(self.lr)
            delay = sensors.mouse_delay_s(config_of(self.lr), mode)
            self.points = compare.frf_points(run.t, run.xcmd, run.x, {}, segs, delay, set())
        self.status.setText(f"{Path(path).name}: {self.lr.kind}, {len(self.lr.run)} samples"
                            + (f", tags {self.lr.tags}" if self.lr.tags else ""))
        self._params_changed()

    def _predict(self):
        if self.ps is None:
            self.status.setText("Load a parameter set first.")
            return
        if self._job is not None and not self._job.done():
            return
        from ..twin.predict import predict

        action, spec, ps = self.action.text(), self.spec(), self.ps
        self.status.setText(f"Predicting '{action}' with {spec.name}…")
        self.b_predict.setEnabled(False)
        self._job = self._pool.submit(predict, action, ps, spec)
        QtCore.QTimer.singleShot(100, self._poll_job)

    def _poll_job(self):
        job = self._job
        if job is None:
            return
        if not job.done():
            QtCore.QTimer.singleShot(100, self._poll_job)
            return
        self.b_predict.setEnabled(True)
        try:
            res = job.result()
        except Exception as exc:  # shown, not raised: the UI keeps running
            self.status.setText(f"⚠ {getattr(exc, 'message', exc)}")
            return
        runs = [r for r in res["outputs"].get("runs", []) if r]
        if runs:
            self.load_run(runs[-1])
            self.status.setText(f"Predicted run written: {runs[-1]} (source=twin)")

    # ------------------------------------------------------------------
    #  Compute and draw
    # ------------------------------------------------------------------
    def recompute(self):
        if self.ps is None:
            return
        spec = self.spec()
        self._draw_freq(spec)
        self._draw_splane(spec)
        if self.lr is None:
            return
        from ..twin.replay import simulate_run

        fc = self.fc_slider.value() / 1000.0
        try:
            self.sim = simulate_run(self.lr, self.ps, spec, solver=self.solver.currentText(),
                                    config=self._config(), fc_override=fc)
        except (ValueError, ParamError) as exc:
            self.status.setText(f"⚠ {exc}")
            return
        self._draw_time(spec)
        self._draw_sensors()
        self._anim_reset()

    def _draw_time(self, spec):
        run, s = self.lr.run, self.sim
        t = run.t - run.t[0]
        self.p_x.clear()
        self.p_r.clear()
        self.p_x.plot(t, run.xcmd, pen=pg.mkPen(GRAY, width=1), name="wall x_cmd")
        self.p_x.plot(t, run.x, pen=pg.mkPen("#1f1f1f", width=1.5), name="measured")
        self.p_x.plot(t, s["x"], pen=pg.mkPen(BLUE, width=1.5, style=QtCore.Qt.PenStyle.DashLine), name=spec.name)
        self.p_r.plot(t, s["x"] - run.x, pen=pg.mkPen(BLUE, width=1))
        m = compare.time_metrics(run.t, run.x, s["x"])
        self.t_readout.setText(f"{spec.name}: RMS {m['rms_residual_mm']:.3f} mm, max {m['max_residual_mm']:.3f} mm, "
                               f"NRMSE {m['nrmse_pct']:.2f} %, R² {m['r2']:.4f}" if m.get("r2") is not None else "")
        self._time_metrics_text = self.t_readout.text()

    def _time_mouse(self, pos):
        if self.lr is None or self.sim is None or not self.p_x.sceneBoundingRect().contains(pos):
            return
        x = self.p_x.vb.mapSceneToView(pos).x()
        run = self.lr.run
        t = run.t - run.t[0]
        i = int(np.clip(np.searchsorted(t, x), 0, len(t) - 1))
        a = self.sim["result"].a_mm_s2[i]
        self.t_readout.setText(f"t {t[i]:.3f} s · x_meas {run.x[i]:.3f} mm · x_model {self.sim['x'][i]:.3f} mm · "
                               f"residual {self.sim['x'][i] - run.x[i]:+.3f} mm · a_true {a:.1f} mm/s²   |   "
                               + getattr(self, "_time_metrics_text", ""))

    def _plant(self, spec):
        from dataclasses import replace

        pl = self.ps.plant(self._config(), basis=spec.basis, hidden_mass=spec.has("hidden_mass"),
                           cubic=spec.has("cubic"))
        fc = self.fc_slider.value() / 1000.0
        ratio = pl.Fs / pl.Fc if pl.Fc > 0 else self.ps.get("Fs_over_Fc")
        return replace(pl, Fc=fc if spec.friction_mode != "none" else 0.0, Fs=fc * ratio)

    def _draw_freq(self, spec):
        pl = self._plant(spec)
        fn = pl.wn / (2 * math.pi)
        lo = min([p["f_Hz"] for p in self.points] + [0.3 * fn])
        hi = max([p["f_Hz"] for p in self.points] + [2.0 * fn])
        f = np.linspace(max(lo * 0.9, 0.05), hi * 1.1, 600)
        self._freq_f = f
        th = frf.theoretical(pl, f)
        self.p_g.clear()
        self.p_ph.clear()
        self.p_g.addItem(self.f_cursor[0])
        self.p_ph.addItem(self.f_cursor[1])
        self.p_g.plot(f, th["gain_dB"], pen=pg.mkPen(BLUE, width=2), name="linear model")
        self.p_ph.plot(f, th["phase_deg"], pen=pg.mkPen(BLUE, width=2))
        self._freq_curves = {"linear model": th}
        if pl.Fc > 0 and spec.friction_mode != "none":
            xin = float(np.median([p["xin_amp_mm"] for p in self.points])) if self.points else 1.0
            df = frf.df_frf(pl, f, xin_mm=xin)["points"]
            g = np.array([20 * math.log10(p["ratio"]) if p["ratio"] > 0 else np.nan for p in df])
            ph = np.array([p["phase_deg"] if p["phase_deg"] is not None else np.nan for p in df])
            self.p_g.plot(f, g, pen=pg.mkPen(ORANGE, width=2), name=f"with friction (Xin {xin:.2g} mm)")
            self.p_ph.plot(f, ph, pen=pg.mkPen(ORANGE, width=2))
            self._freq_curves["describing function"] = {"f_Hz": f, "gain_dB": g, "phase_deg": ph}
        if self.points:
            fp = np.array([p["f_Hz"] for p in self.points])
            settled = np.array([p.get("settled") is not False for p in self.points])
            g = np.array([p["meas_gain_dB"] for p in self.points])
            ph = np.array([p["meas_phase_corrected_deg"] for p in self.points])
            for mask, filled, name in ((settled, True, "measured (settled)"), (~settled, False, "measured (unsettled)")):
                if mask.any():
                    kw = dict(pen=None, symbol="o", symbolSize=7, symbolPen=pg.mkPen("#1f1f1f"),
                              symbolBrush="#1f1f1f" if filled else None)
                    self.p_g.plot(fp[mask], g[mask], name=name, **kw)
                    self.p_ph.plot(fp[mask], ph[mask], **kw)

    def _freq_click(self, ev):
        if self.ps is None or not self.p_g.sceneBoundingRect().contains(ev.scenePos()) and \
                not self.p_ph.sceneBoundingRect().contains(ev.scenePos()):
            return
        f = self.p_g.vb.mapSceneToView(ev.scenePos()).x()
        if f <= 0:
            return
        self.select_frequency(f)

    def select_frequency(self, f: float) -> dict:
        """TW-U4 readout at f: model value, pointwise zeta / wn, and the nearest measured point."""
        spec = self.spec()
        pl = self._plant(spec)
        for c in self.f_cursor:
            c.setValue(f)
        th = frf.theoretical(pl, [f])
        r, ph = float(th["ratio"][0]), float(th["phase_deg"][0])
        pw = frf.pointwise(f, r, ph, pl.G0)
        text = (f"f {f:.3f} Hz = {2 * math.pi * f:.2f} rad/s · model |H|/G0 {r / pl.G0:.3f}, phase {ph:.1f}° · "
                f"pointwise ζ {pw.get('zeta', float('nan')):.4g}, ωn {pw.get('wn_rad_s', float('nan')):.4g} rad/s")
        out = {"model": pw}
        if self.points:
            p = min(self.points, key=lambda q: abs(q["f_Hz"] - f))
            pm = frf.pointwise(p["f_Hz"], p["meas_ratio"], p["meas_phase_corrected_deg"], pl.G0)
            out["measured"] = pm
            text += (f"  |  measured {p['f_Hz']:.3f} Hz: |H|/G0 {p['meas_ratio'] / pl.G0:.3f}, phase "
                     f"{p['meas_phase_corrected_deg']:.1f}° → ζ {pm.get('zeta', float('nan')):.4g}, "
                     f"ωn {pm.get('wn_rad_s', float('nan')):.4g}" if pm["status"] == "ok"
                     else f"  |  measured {p['f_Hz']:.3f} Hz: not identifiable ({pm['reason']})")
        self.f_readout.setText(text + f"   ({frf.VALIDITY})")
        return out

    def _draw_splane(self, spec):
        pl = self._plant(spec)
        th = frf.theoretical(pl, [1.0])
        self.p_s.clear()
        self.p_s.addLine(x=0, pen=pg.mkPen(GRAY))
        self.p_s.addLine(y=0, pen=pg.mkPen(GRAY))
        re = [p["re_rad_s"] for p in th["poles"]]
        im = [p["im_rad_s"] for p in th["poles"]]
        self.p_s.plot(re, im, pen=None, symbol="x", symbolSize=14, symbolPen=pg.mkPen(BLUE, width=3))
        self._poles = {"plant": th["poles"]}
        txt = f"plant poles: {', '.join(f'{a:.3g}{b:+.4g}j' for a, b in zip(re, im))} rad/s"
        if spec.has("accel"):
            wa, za = 2 * math.pi * self.fa.value(), self.za.value()
            pa = np.roots([1.0, 2 * za * wa, wa * wa])
            self.p_s.plot(pa.real, pa.imag, pen=None, symbol="x", symbolSize=14, symbolPen=pg.mkPen(ORANGE, width=3))
            self._poles["accelerometer"] = [{"re_rad_s": float(p.real), "im_rad_s": float(p.imag)} for p in pa]
            txt += f" · accelerometer: {', '.join(f'{p.real:.4g}{p.imag:+.4g}j' for p in pa)}"
        self.s_readout.setText(txt)

    def _sensor_series(self) -> dict:
        if self.lr is None or self.sim is None:
            return {}
        run = self.lr.run
        t = run.t
        a_true = self.sim["result"].a_mm_s2
        out = {"true (model)": a_true,
               "measured, differentiated": sensors.measured_accel(t, run.x),
               "virtual accelerometer": sensors.virtual_accelerometer(t, a_true, self.fa.value(), self.za.value())}
        ft = self.ftype.currentText()
        if ft != "none":
            fs = 1.0 / float(np.median(np.diff(t)))
            y, meta = filters.apply(out["virtual accelerometer"], fs, {"type": ft, "fc_hz": self.ffc.value(),
                                                                       "mode": self.fmode.currentText()})
            out[f"filtered ({ft} {self.ffc.value():g} Hz, {self.fmode.currentText()})"] = y
            self._filter_meta = meta
        return out

    def _draw_sensors(self):
        ser = self._sensor_series()
        self.p_a.clear()
        self.p_af.clear()
        if not ser:
            return
        run = self.lr.run
        t = run.t - run.t[0]
        cols = ["#1f1f1f", GRAY, BLUE, ORANGE]
        dt = float(np.median(np.diff(run.t)))
        for (lab, y), c in zip(ser.items(), cols):
            self.p_a.plot(t, y, pen=pg.mkPen(c, width=1), name=lab)
            Y = np.abs(np.fft.rfft(y - np.mean(y))) * 2 / len(y)
            fr = np.fft.rfftfreq(len(y), dt)
            k = fr <= 60
            self.p_af.plot(fr[k], np.maximum(Y[k], 1e-6), pen=pg.mkPen(c, width=1))
        sig = sensors.accel_noise_floor_mm_s2(self.lr.config, run.t)
        self.v_readout.setText(f"predicted noise floor of the differentiated mouse signal σa ≈ {sig:.0f} mm/s² "
                               "(√6·(q/√12)/Ts²) · ωa, ζa and the filter change only the reported signal; "
                               "friction changes the real motion")

    # ------------------------------------------------------------------
    #  Animation (TW-U7)
    # ------------------------------------------------------------------
    def _anim_reset(self):
        if self.lr is None or self.sim is None:
            return
        n = len(self.lr.run)
        self.anim_slider.blockSignals(True)
        self.anim_slider.setRange(0, n - 1)
        self.anim_slider.setValue(0)
        self.anim_slider.blockSignals(False)
        lo = min(self.lr.run.xcmd.min(), self.lr.run.x.min(), self.sim["x"].min()) - 15
        hi = max(self.lr.run.xcmd.max(), self.lr.run.x.max(), self.sim["x"].max()) + 15
        self.p_anim.setXRange(min(lo, -80), max(hi, 40))
        self._anim_i = 0
        self._anim_draw()

    def _anim_draw(self):
        if self.lr is None or self.sim is None:
            return
        i = int(np.clip(self._anim_i, 0, len(self.lr.run) - 1))
        run = self.lr.run
        self.anim_items["wall"].setOpts(x=[run.xcmd[i] - 30])
        self.anim_items["meas"].setOpts(x=[run.x[i]])
        self.anim_items["twin"].setOpts(x=[self.sim["x"][i]])
        self.anim_label.setText(f"t = {run.t[i] - run.t[0]:.2f} s")

    def _anim_toggle(self):
        if self.anim_timer.isActive():
            self.anim_timer.stop()
            self.b_play.setText("▶ Play")
        elif self.lr is not None and self.sim is not None:
            self.anim_timer.start()
            self.b_play.setText("⏸ Pause")

    def _anim_tick(self):
        speed = float(self.anim_speed.currentText().rstrip("×"))
        dt = float(np.median(np.diff(self.lr.run.t)))
        self._anim_i += max(1, int(round(0.033 * speed / dt)))
        if self._anim_i >= len(self.lr.run):
            self._anim_i = 0
        self.anim_slider.blockSignals(True)
        self.anim_slider.setValue(self._anim_i)
        self.anim_slider.blockSignals(False)
        self._anim_draw()

    def _anim_seek(self, v):
        self._anim_i = v
        self._anim_draw()

    # ------------------------------------------------------------------
    #  Export (TW-U8): report-style figures and CSV data
    # ------------------------------------------------------------------
    def _export_folder(self) -> Path:
        stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        p = EXPORT_DIR / f"ui_{stamp}"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _done(self, files):
        self.status.setText("Exported: " + (files[0] if files else "-") + (f" (+{len(files) - 1})" if len(files) > 1 else ""))
        if hasattr(self.ctx, "log"):
            for f in files:
                self.ctx.log(f"Twin export: {f}", "ok")

    def _export_time_fig(self):
        if self.lr is None or self.sim is None:
            return
        from ..twin import figures

        run = self.lr.run
        files = figures.overlay_residual(run.t - run.t[0], run.x, {self.spec().name: self.sim["x"]},
                                         self._export_folder(), "time_overlay", Path(self.lr.path).name)
        self._done(files)

    def _export_time_data(self):
        if self.lr is None or self.sim is None:
            return
        run = self.lr.run
        p = io.write_twin_csv(self._export_folder() / "time.csv", {
            "t_s": run.t, "xcmd_mm": run.xcmd, "x_meas_mm": run.x, "x_model_mm": self.sim["x"],
            "res_mm": self.sim["x"] - run.x, "a_true_mm_s2": self.sim["result"].a_mm_s2},
            {"twin.level": self.spec().name, "twin.params": self.ps.name, "twin.params_sha256": self.ps.hash(),
             "run.path": self.lr.path})
        self._done([str(p)])

    def _export_freq_fig(self):
        if self.ps is None:
            return
        from ..twin import figures

        files = figures.bode(self.points or [{"f_Hz": float(self._freq_f[0]), "meas_gain_dB": np.nan,
                                              "meas_phase_corrected_deg": np.nan}],
                             self._export_folder(), "bode", model_curves=self._freq_curves, title=self.ps.name)
        self._done(files)

    def _export_freq_data(self):
        if self.ps is None:
            return
        cols = {"f_Hz": self._freq_f}
        for lab, c in self._freq_curves.items():
            key = lab.replace(" ", "_")
            cols[f"{key}_gain_dB"] = np.asarray(c["gain_dB"], dtype=float)
            cols[f"{key}_phase_deg"] = np.asarray(c["phase_deg"], dtype=float)
        p = io.write_twin_csv(self._export_folder() / "frf_model.csv", cols,
                              {"twin.params": self.ps.name, "twin.level": self.spec().name})
        files = [str(p)]
        if self.points:
            from ..twin.replay import _write_rows

            files.append(str(_write_rows(Path(p).with_name("frf_measured.csv"), self.points)))
        self._done(files)

    def _export_splane_fig(self):
        if self.ps is None:
            return
        from ..twin import figures

        self._done(figures.splane(self._poles, self._export_folder()))

    def _export_sensor_fig(self):
        ser = self._sensor_series()
        if not ser:
            return
        from ..twin import figures

        run = self.lr.run
        self._done(figures.virtual_sensors(run.t - run.t[0], ser, self._export_folder()))

    def _export_sensor_data(self):
        ser = self._sensor_series()
        if not ser:
            return
        cols = {"t_s": self.lr.run.t}
        for lab, y in ser.items():
            cols[lab.split(" (")[0].replace(" ", "_").replace(",", "") + "_mm_s2"] = y
        meta = {"twin.fa_Hz": self.fa.value(), "twin.zeta_a": self.za.value()}
        meta.update(getattr(self, "_filter_meta", {}))
        self._done([str(io.write_twin_csv(self._export_folder() / "virtual_sensors.csv", cols, meta))])

    def shutdown(self):
        self.anim_timer.stop()
        self._pool.shutdown(wait=False)

