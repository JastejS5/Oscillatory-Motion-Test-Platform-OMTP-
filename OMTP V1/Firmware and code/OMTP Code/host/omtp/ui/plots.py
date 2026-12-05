"""pyqtgraph plot widgets: live x/v/a, recorded-run analysis view, Bode plot.

Colour follows the entity (dataviz reference palette, fixed slot order):
  cart  (measured x and its derivatives v, a)  slot 1 blue   #257de0
  wall  (commanded x_cmd)                       slot 2 orange #f47230
  model / fitted curves                         slot 2 orange (dashed) where no wall is shown
  peaks / secondary series                      slot 3 aqua   #00b894
"""

from __future__ import annotations

import math

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets

from ..analysis import MA_MAX, MA_MIN, OscillatorModel, moving_average, savgol_derivatives
from ..buffer import Run
from .navigation import HELP_TEXT, NavViewBox, YRangeBar
from .widgets import FlowLayout, labelled

pg.setConfigOptions(antialias=True, background="#ffffff", foreground="#191919")

BLUE = "#257de0"
ORANGE = "#f47230"
AQUA = "#00b894"
VIOLET = "#6a4ce2"
GRAY = "#666666"

PEN_CART = pg.mkPen(BLUE, width=2)
PEN_WALL = pg.mkPen(ORANGE, width=2)
PEN_MODEL = pg.mkPen(ORANGE, width=2, style=QtCore.Qt.PenStyle.DashLine)
PEN_REF = pg.mkPen(GRAY, width=1, style=QtCore.Qt.PenStyle.DotLine)


def _style_plot(p: pg.PlotItem, ylabel: str, units: str | None = None) -> None:
    p.showGrid(x=True, y=True, alpha=0.15)
    p.setLabel("left", ylabel, units=units)
    for ax in ("left", "bottom"):
        a = p.getAxis(ax)
        a.setTextPen(GRAY)
        a.setPen(pg.mkPen("#bdbdbd"))
    p.setClipToView(True)
    p.setDownsampling(auto=True, mode="peak")


class LivePlots(QtWidgets.QWidget):
    """x(t) with x_cmd(t), v(t), a(t) on a common, linked time axis (UI-2).

    Two modes:
      * follow - the last `window` seconds, updated live;
      * browse - a frozen snapshot of the last HISTORY_S seconds that can be
        zoomed / panned / scrolled like mouse_y_sensor.py. Any time zoom or pan
        (or Pause) switches to browse; double-click, R or "Follow live" returns.
    A centred moving average (1-10 samples) refines x, v and a.
    """

    HISTORY_S = 300.0
    WINDOWS = (1, 2, 5, 10, 20, 30, 60)
    SCALING = ("Auto (visible window)", "Auto (whole record)")
    smoothingChanged = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)

        # -- controls ---------------------------------------------------
        bar = QtWidgets.QWidget()
        row = FlowLayout(bar, hspacing=12)
        self.b_follow = QtWidgets.QPushButton("⏸ Pause")
        self.b_follow.setMinimumWidth(120)
        self.b_follow.setToolTip("Pause to browse the last 5 minutes; 'Follow live' (or double-click / R) to resume")
        self.b_follow.clicked.connect(self._toggle_follow)
        row.addWidget(self.b_follow)
        self.win_combo = QtWidgets.QComboBox()
        for s_ in self.WINDOWS:
            self.win_combo.addItem(f"{s_} s", s_)
        self.win_combo.setCurrentIndex(3)
        self.win_combo.currentIndexChanged.connect(self._on_window)
        row.addWidget(labelled("Window", self.win_combo))
        self.scale_combo = QtWidgets.QComboBox()
        self.scale_combo.addItems(self.SCALING)
        self.scale_combo.currentIndexChanged.connect(self._apply_scaling)
        row.addWidget(labelled("Vertical scaling", self.scale_combo))
        self.ma_spin = QtWidgets.QSpinBox()
        self.ma_spin.setRange(MA_MIN, MA_MAX)
        self.ma_spin.setValue(1)
        self.ma_spin.setSuffix(" samples")
        self.ma_spin.setToolTip(
            "Centred moving average over 1-10 samples applied to position, velocity and acceleration "
            "(1 = off). Centred, so it does not shift the curves in time."
        )
        self.ma_spin.valueChanged.connect(self._on_smoothing)
        self.ma_analysis = QtWidgets.QCheckBox("also for analysis")
        self.ma_analysis.setToolTip("Apply the same moving average to x before the free/step/sine analyses")
        self.ma_analysis.toggled.connect(lambda _=None: self.smoothingChanged.emit())
        ma = labelled("Moving average", self.ma_spin)
        ma.layout().addWidget(self.ma_analysis)
        row.addWidget(ma)
        self.sg_spin = QtWidgets.QSpinBox()
        self.sg_spin.setRange(5, 101)
        self.sg_spin.setSingleStep(2)
        self.sg_spin.setValue(21)
        self.sg_spin.setSuffix(" samples")
        self.sg_spin.setToolTip("Req. 6.1: about 15-31 samples at 1 kHz. Display only.")
        self.sg_spin.valueChanged.connect(self._on_smoothing)
        row.addWidget(labelled("Savitzky–Golay (v, a)", self.sg_spin))
        lay.addWidget(bar)

        # -- graphs -----------------------------------------------------
        self.glw = pg.GraphicsLayoutWidget()
        lay.addWidget(self.glw, 1)
        self.vbs = [NavViewBox() for _ in range(3)]
        self.px = self.glw.addPlot(row=0, col=0, viewBox=self.vbs[0])
        self.pv = self.glw.addPlot(row=1, col=0, viewBox=self.vbs[1])
        self.pa = self.glw.addPlot(row=2, col=0, viewBox=self.vbs[2])
        _style_plot(self.px, "position", "mm")
        _style_plot(self.pv, "v (cart)", "mm/s")
        _style_plot(self.pa, "a (cart)", "mm/s²")
        self.pa.setLabel("bottom", "time", units="s")
        self.pv.setXLink(self.px)
        self.pa.setXLink(self.px)
        self.px.addLegend(offset=(10, 5), labelTextColor="#191919", brush=pg.mkBrush(255, 255, 255, 215), pen=pg.mkPen("#dddddd"))
        self.c_xcmd = self.px.plot(pen=PEN_WALL, name="x_cmd  wall (commanded)")
        self.c_x = self.px.plot(pen=PEN_CART, name="x  cart (measured)")
        self.c_v = self.pv.plot(pen=PEN_CART)
        self.c_a = self.pa.plot(pen=PEN_CART)
        self.glw.ci.layout.setRowStretchFactor(0, 2)
        for vb in self.vbs:
            vb.disableAutoRange(axis=pg.ViewBox.XAxis)
            vb.sigUserView.connect(self._on_user_view)
            vb.sigReset.connect(lambda _vb: self.follow_live())
        self.px.sigXRangeChanged.connect(lambda *_: self._sync_slider())

        self.yrange = YRangeBar([("Position", self.vbs[0], "mm"), ("Velocity", self.vbs[1], "mm/s"), ("Accel.", self.vbs[2], "mm/s²")])
        lay.addWidget(self.yrange)
        srow = QtWidgets.QHBoxLayout()
        srow.addWidget(QtWidgets.QLabel("Scroll time:"))
        self.slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.slider.setEnabled(False)
        self.slider.valueChanged.connect(self._on_slider)
        srow.addWidget(self.slider, 1)
        self.slider_label = QtWidgets.QLabel("following live data")
        self.slider_label.setMinimumWidth(150)
        srow.addWidget(self.slider_label)
        lay.addLayout(srow)
        help_ = QtWidgets.QLabel(HELP_TEXT)
        help_.setWordWrap(True)
        help_.setStyleSheet("color:#666; font-size:8pt;")
        lay.addWidget(help_)

        self.mode = "follow"
        self.t0: float | None = None
        self._snap = None  # (t, xcmd, x, v, a) arrays relative to t0
        self._setting_slider = False
        self._apply_scaling()

    # -- public ---------------------------------------------------------
    @property
    def window_s(self) -> float:
        return float(self.win_combo.currentData())

    @property
    def ma_samples(self) -> int:
        return self.ma_spin.value()

    @property
    def analysis_smoothing(self) -> int:
        return self.ma_spin.value() if self.ma_analysis.isChecked() else 1

    def reset(self) -> None:
        self.t0 = None
        self._snap = None
        for c in (self.c_x, self.c_xcmd, self.c_v, self.c_a):
            c.setData([], [])
        self.follow_live()

    def follow_live(self) -> None:
        self.mode = "follow"
        self._snap = None
        self.b_follow.setText("⏸ Pause")
        self.slider.setEnabled(False)
        self.slider_label.setText("following live data")
        self._apply_scaling()

    def browse(self) -> None:
        if self.mode != "browse":
            self.mode = "browse"
            self._snap = None
            self.b_follow.setText("▶ Follow live")

    def refresh(self, buffer, rate_hz: float) -> None:
        """Called by the main window timer."""
        if self.mode == "follow":
            run = buffer.latest_seconds(self.window_s + 0.5, rate_hz or 1000.0)
            if len(run) < 2:
                return
            if self.t0 is None:
                self.t0 = float(run.t[0])
            data = self._compute(run)
            self._set(data)
            t_end = data[0][-1]
            self.px.setXRange(t_end - self.window_s, t_end, padding=0)
        elif self._snap is None:
            run = buffer.latest_seconds(self.HISTORY_S, rate_hz or 1000.0)
            if len(run) < 2:
                return
            if self.t0 is None:
                self.t0 = float(run.t[0])
            self._snap = (run, self._compute(run))
            self._set(self._snap[1])
            self.slider.setEnabled(True)
            self._sync_slider()

    # -- internals ------------------------------------------------------
    def _compute(self, run):
        t = run.t - (self.t0 or 0.0)
        n = self.ma_samples
        x = moving_average(run.x, n)
        v, a = savgol_derivatives(run.t, x, window=self.sg_spin.value() | 1)  # Sec. 6.1
        return t, run.xcmd, x, moving_average(v, n), moving_average(a, n)

    def _set(self, data) -> None:
        t, xcmd, x, v, a = data
        self.c_xcmd.setData(t, xcmd)
        self.c_x.setData(t, x)
        self.c_v.setData(t, v)
        self.c_a.setData(t, a)

    def _on_smoothing(self, *_):
        if self.mode == "browse" and self._snap is not None:
            run = self._snap[0]
            self._snap = (run, self._compute(run))
            self._set(self._snap[1])
        self.smoothingChanged.emit()

    def _toggle_follow(self):
        if self.mode == "follow":
            self.browse()
        else:
            self.follow_live()

    def _on_user_view(self, vb, x_changed, y_changed):
        if x_changed and self.mode == "follow":
            self.browse()

    def _on_window(self, *_):
        if self.mode == "browse":
            x0, x1 = self.px.viewRange()[0]
            self.px.setXRange(x1 - self.window_s, x1, padding=0)

    def _apply_scaling(self, *_):
        visible = self.scale_combo.currentIndex() == 0
        for vb in self.vbs:
            vb.setAutoVisible(y=visible)
            vb.enableAutoRange(axis=pg.ViewBox.YAxis)

    def _sync_slider(self):
        if self.mode != "browse" or self._snap is None:
            return
        t = self._snap[1][0]
        x0, x1 = self.px.viewRange()[0]
        width = x1 - x0
        lo, hi = float(t[0]), max(float(t[0]), float(t[-1]) - width)
        self._setting_slider = True
        self.slider.setRange(int(lo * 1000), int(hi * 1000))
        self.slider.setValue(int(min(max(x0, lo), hi) * 1000))
        self._setting_slider = False
        if width < 1:
            self.slider_label.setText(f"{x0:.3f} – {x1:.3f} s  ({width * 1000:.1f} ms wide)")
        else:
            self.slider_label.setText(f"{x0:.2f} – {x1:.2f} s")

    def _on_slider(self, value):
        if self._setting_slider or self.mode != "browse":
            return
        x0, x1 = self.px.viewRange()[0]
        v = value / 1000.0
        self.px.setXRange(v, v + (x1 - x0), padding=0)


class RunPlot(QtWidgets.QWidget):
    """A recorded run with the analysis features marked (peaks, x_eq, t_start, fits)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.title = QtWidgets.QLabel("No analysed run yet.")
        self.title.setStyleSheet("color:#191919; font-weight:bold; padding:2px;")
        lay.addWidget(self.title)
        self.vb = NavViewBox()
        self.pw = pg.PlotWidget(viewBox=self.vb)
        lay.addWidget(self.pw, 1)
        self.p = self.pw.getPlotItem()
        self.vb.sigReset.connect(lambda _vb: self.p.autoRange())
        _style_plot(self.p, "position", "mm")
        self.p.setLabel("bottom", "time from start of record", units="s")
        self.legend = self.p.addLegend(offset=(10, 5), labelTextColor="#191919", brush=pg.mkBrush(255, 255, 255, 215), pen=pg.mkPen("#dddddd"))
        self.readout = QtWidgets.QLabel(" ")
        self.readout.setStyleSheet("color:#666; padding:2px;")
        lay.addWidget(self.readout)
        lay.addWidget(YRangeBar([("Position", self.vb, "mm")]))
        self._vline = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen("#9e9e9e", width=1))
        self._run: Run | None = None
        self._t0 = 0.0
        self.p.addItem(self._vline, ignoreBounds=True)
        self.pw.scene().sigMouseMoved.connect(self._on_mouse)

    def clear(self, title: str = "") -> None:
        self.p.clear()
        self.legend.clear()
        self.p.addItem(self._vline, ignoreBounds=True)
        self.title.setText(title or "No analysed run yet.")
        self._run = None

    def _base(self, run: Run, title: str, show_wall: bool = True) -> np.ndarray:
        self.clear(title)
        self._run = run
        self._t0 = float(run.t[0]) if len(run) else 0.0
        t = run.t - self._t0
        if show_wall:
            self.p.plot(t, run.xcmd, pen=PEN_WALL, name="x_cmd  wall (commanded)")
        self.p.plot(t, run.x, pen=PEN_CART, name="x  cart (measured)")
        return t

    def _hline(self, y: float, label: str) -> None:
        line = pg.InfiniteLine(pos=y, angle=0, pen=PEN_REF, label=label, labelOpts={"color": GRAY, "position": 0.95})
        self.p.addItem(line)

    def _vmark(self, x: float, label: str) -> None:
        line = pg.InfiniteLine(pos=x, angle=90, pen=PEN_REF, label=label, labelOpts={"color": GRAY, "position": 0.9})
        self.p.addItem(line)

    def _peaks(self, tp: np.ndarray, yp: np.ndarray, name: str) -> None:
        if len(tp):
            self.p.plot(
                tp - self._t0,
                yp,
                pen=None,
                symbol="o",
                symbolSize=9,
                symbolBrush=AQUA,
                symbolPen=pg.mkPen("#ffffff", width=2),
                name=name,
            )

    def show_free(self, run: Run, res) -> None:
        self._base(run, "Free response: logarithmic decrement (Sec. 6.2)", show_wall=False)
        if res is None:
            return
        self._hline(res.x_eq, "x_eq")
        self._vmark(res.t_release - self._t0, "release")
        self._peaks(res.peak_times, res.peak_values + res.x_eq, f"peaks X0..X{res.n}")

    def show_step(self, run: Run, res) -> None:
        title = "Step response (Sec. 6.3)"
        if res is not None:
            title += f": ζ from {res.zeta_source}"
        self._base(run, title)
        if res is None:
            return
        self._hline(res.x0, "x0")
        self._hline(res.xf, "xf")
        self._vmark(res.t_start - self._t0, "move start")
        self._peaks(np.array([res.t_peak]), np.array([res.x_max]), "first peak (x_max)")
        if len(res.ringing_peak_times) > 1:
            self.p.plot(
                res.ringing_peak_times - self._t0,
                res.ringing_peak_values,
                pen=None,
                symbol="t",
                symbolSize=9,
                symbolBrush=VIOLET,
                symbolPen=pg.mkPen("#ffffff", width=2),
                name="ringing peaks (Td)",
            )
        if res.delta is not None and len(res.dec_peak_times) >= 2:
            self.p.plot(
                res.dec_peak_times - self._t0,
                res.dec_peak_values,
                pen=None,
                symbol="o",
                symbolSize=15,
                symbolBrush=None,
                symbolPen=pg.mkPen(AQUA, width=2),
                name=f"peaks used for ζ ({res.dec_n + 1})",
            )

    def show_sine(self, run: Run, res) -> None:
        self._base(run, "Sinusoidal response: least-squares fit over whole cycles (Sec. 6.4)")
        if res is None:
            return
        self._vmark(res.t0 - self._t0, "fit start")
        self._vmark(res.t1 - self._t0, "fit end")
        tt = np.linspace(res.t0, res.t1, 2000)
        w = 2 * math.pi * res.f
        t_mid = 0.5 * (res.t0 + res.t1)
        fit = (
            res.x_offset
            + res.x_drift_mm_s * (tt - t_mid)
            + res.x_amp * np.sin(w * (tt - res.t0) + math.radians(res.x_phase_deg))
        )
        self.p.plot(tt - self._t0, fit, pen=pg.mkPen(AQUA, width=2, style=QtCore.Qt.PenStyle.DashLine), name="fit of x")

    def _on_mouse(self, pos) -> None:
        if self._run is None or len(self._run) == 0:
            return
        vb = self.p.vb
        if not self.p.sceneBoundingRect().contains(pos):
            return
        pt = vb.mapSceneToView(pos)
        t = self._run.t - self._t0
        i = int(np.clip(np.searchsorted(t, pt.x()), 0, len(t) - 1))
        self._vline.setPos(t[i])
        self.readout.setText(f"t = {t[i]:.3f} s    x = {self._run.x[i]:.4f} mm    x_cmd = {self._run.xcmd[i]:.4f} mm")


class BodePlot(QtWidgets.QWidget):
    """Magnitude and phase vs frequency (stepped-sine sweep, Sec. 9)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.glw = pg.GraphicsLayoutWidget()
        lay.addWidget(self.glw)
        self.vbm, self.vbp = NavViewBox(), NavViewBox()
        self.pm = self.glw.addPlot(row=0, col=0, viewBox=self.vbm)
        self.pp = self.glw.addPlot(row=1, col=0, viewBox=self.vbp)
        for vb, p in ((self.vbm, self.pm), (self.vbp, self.pp)):
            vb.sigReset.connect(lambda _vb, p=p: p.autoRange())
        _style_plot(self.pm, "|X/Xin|", "dB")
        _style_plot(self.pp, "phase", "deg")
        for p in (self.pm, self.pp):
            p.setLogMode(x=True, y=False)
            p.setDownsampling(auto=False)
        self.pp.setLabel("bottom", "frequency", units="Hz")
        self.pp.setXLink(self.pm)
        self.pm.addLegend(offset=(10, 5), labelTextColor="#191919", brush=pg.mkBrush(255, 255, 255, 215), pen=pg.mkPen("#dddddd"))
        self.pp.addLegend(offset=(10, 5), labelTextColor="#191919", brush=pg.mkBrush(255, 255, 255, 215), pen=pg.mkPen("#dddddd"))
        sym = dict(symbolSize=9, symbolPen=pg.mkPen("#ffffff", width=2))
        self.m_meas = self.pm.plot(pen=pg.mkPen(BLUE, width=1), symbol="o", symbolBrush=BLUE, name="measured", **sym)
        self.m_model = self.pm.plot(pen=PEN_MODEL, name="model")
        self.p_corr = self.pp.plot(
            pen=pg.mkPen(BLUE, width=1), symbol="o", symbolBrush=BLUE, name="measured (corrected)", **sym
        )
        self.p_raw = self.pp.plot(pen=None, symbol="t", symbolBrush=AQUA, name="measured (raw)", **sym)
        self.p_model = self.pp.plot(pen=PEN_MODEL, name="model")
        # continuous frequency ramp: measured as lines (same entity as the points, different mark)
        self.m_ramp = self.pm.plot(pen=pg.mkPen(BLUE, width=2), name="measured (ramp)")
        self.p_ramp = self.pp.plot(pen=pg.mkPen(BLUE, width=2), name="measured (ramp, corrected)")
        self.pp.addItem(pg.InfiniteLine(pos=-90, angle=0, pen=PEN_REF))

    def set_ramp(self, f, ratio, phase_corr) -> None:
        f = np.asarray(f, dtype=float)
        if len(f) == 0:
            self.m_ramp.setData([], [])
            self.p_ramp.setData([], [])
            return
        self.m_ramp.setData(f, 20 * np.log10(np.maximum(np.asarray(ratio, dtype=float), 1e-9)))
        self.p_ramp.setData(f, phase_corr)

    def set_points(self, f, ratio, phase_corr, phase_raw) -> None:
        f = np.asarray(f, dtype=float)
        if len(f) == 0:
            for c in (self.m_meas, self.p_corr, self.p_raw):
                c.setData([], [])
            return
        db = 20 * np.log10(np.maximum(np.asarray(ratio, dtype=float), 1e-9))
        self.m_meas.setData(f, db)
        self.p_corr.setData(f, phase_corr)
        self.p_raw.setData(f, phase_raw)

    def set_model(self, model: OscillatorModel | None, fmin: float, fmax: float) -> None:
        if model is None or fmin <= 0 or fmax <= fmin:
            self.m_model.setData([], [])
            self.p_model.setData([], [])
            return
        f = np.geomspace(fmin, fmax, 400)
        mag, ph = model.frequency_response(f)
        self.m_model.setData(f, 20 * np.log10(mag))
        self.p_model.setData(f, ph)
