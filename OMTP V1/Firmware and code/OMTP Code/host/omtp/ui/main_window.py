"""OMTP main window."""

from __future__ import annotations

import html
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from .. import __version__
from .. import protocol as P
from ..analysis import analyze_free_response, analyze_sine, analyze_step_response
from ..buffer import TelemetryBuffer
from ..experiments import (
    ChirpExperiment,
    Experiment,
    FreePhase,
    FreeResponseExperiment,
    ShuttleExperiment,
    SineExperiment,
    StepExperiment,
    StepPhase,
    SweepExperiment,
)
from ..export import default_filename, load_run_csv, save_run_csv, save_table_csv
from ..link import Connected, DeviceLink, LinkLost, Sent
from ..pcmouse import VK_ESCAPE, VK_SPACE, PcMouseSource, freeze_cursor, key_down, list_mice, release_cursor
from ..transport import MOUSE_ONLY_PORT, SIM_PORT, list_ports
from .panels import (
    CalibrationPanel,
    ChirpPanel,
    FreePanel,
    MachinePanel,
    RunTagsPanel,
    SimulatorPanel,
    SinePanel,
    StepPanel,
    SweepPanel,
)
from .plots import BodePlot, LivePlots, RunPlot
from .widgets import StatusChip, hline

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = PROJECT_ROOT / "data" / "runs"

LOG_COLORS = {
    "sent": "#666666",
    "ok": "#2e7d32",
    "err": "#c62828",
    "clamp": "#b26a00",
    "evt": "#1565c0",
    "info": "#191919",
    "warn": "#b26a00",
    "fw": "#555555",
}

# events that are too chatty for the log
QUIET_EVENTS = {"STATE"}


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"OMTP - Oscillatory Motion Test Platform  (host {__version__})")
        self._fit_to_screen()
        # user preferences (an .ini file in the user's AppData; tests redirect it with QSettings.setPath)
        S = QtCore.QSettings
        self._settings = S(S.Format.IniFormat, S.Scope.UserScope, "OMTP", "OMTP host")
        self.buffer = TelemetryBuffer()
        self.link = DeviceLink(self.buffer)
        self.experiment: Experiment | None = None
        self.exp_panel = None
        self._exp_status = ""
        self.last_free = None
        self.last_step = None
        self.last_sine = None
        self.t0: float | None = None
        self.sensor_detail = ""
        self.tof_detail = "no VL6180X report yet"
        self.pc_mouse: PcMouseSource | None = None
        self._cursor_locked = False
        self._detecting = False
        self._pending = None  # (experiment, panel, t_requested): waits for the wall to stop
        self._executor = ThreadPoolExecutor(max_workers=1)
        self._connect_future: Future | None = None
        self._rate_total = 0
        self._rate_time = time.monotonic()
        self.sample_rate = 0.0

        self._build_ui()
        self._refresh_ports()
        self._set_connected_ui(False)

        self.t_fast = QtCore.QTimer(self, interval=50, timeout=self._on_fast)
        self.t_plot = QtCore.QTimer(self, interval=40, timeout=self._on_plot)
        self.t_slow = QtCore.QTimer(self, interval=1000, timeout=self._on_slow)
        for t in (self.t_fast, self.t_plot, self.t_slow):
            t.start()

    # ------------------------------------------------------------------
    #  UI construction
    # ------------------------------------------------------------------
    def _fit_to_screen(self) -> None:
        """1700 x 960 where it fits; otherwise the usable area of the screen
        (16:10 laptops with 125-150 % scaling have only ~1280-1536 px)."""
        screen = QtGui.QGuiApplication.primaryScreen()
        if screen is None:
            self.resize(1700, 960)
            return
        avail = screen.availableGeometry()
        frame = 40  # title bar and borders
        self.resize(min(1700, avail.width()), min(960, avail.height() - frame))
        if avail.width() < 1700 or avail.height() - frame < 960:
            self.setWindowState(QtCore.Qt.WindowState.WindowMaximized)  # takes effect on show()

    def _build_ui(self):
        # --- toolbar: connection
        tb = self.addToolBar("Connection")
        tb.setMovable(False)
        tb.addWidget(QtWidgets.QLabel(" Port: "))
        self.port_combo = QtWidgets.QComboBox()
        self.port_combo.setMinimumWidth(260)
        tb.addWidget(self.port_combo)
        act_refresh = QtGui.QAction("⟳ Refresh", self, triggered=self._refresh_ports)
        tb.addAction(act_refresh)
        self.b_connect = QtWidgets.QPushButton("Connect")
        self.b_connect.setMinimumWidth(110)
        self.b_connect.clicked.connect(self._toggle_connect)
        tb.addWidget(self.b_connect)
        tb.addSeparator()
        self.readout = QtWidgets.QLabel("")
        self.readout.setStyleSheet("font-family: Consolas, monospace; padding-left:8px;")
        tb.addWidget(self.readout)

        # --- second toolbar row: cart sensor (mouse on the ESP32 or on the PC)
        self.addToolBarBreak()
        tb = self.addToolBar("Sensor")
        tb.setMovable(False)
        tb.addWidget(QtWidgets.QLabel(" Cart sensor: "))
        self.sensor_combo = QtWidgets.QComboBox()
        self.sensor_combo.addItem("Mouse on ESP32 (USB host)", "esp")
        self.sensor_combo.addItem("ToF on ESP32 (VL6180X, no contact)", "tof")
        self.sensor_combo.addItem("Mouse on PC (direct)", "pc")
        self.sensor_combo.setToolTip(
            "Which sensor measures the cart. 'Mouse on ESP32': USB mouse on GPIO19/20 (best). 'ToF on ESP32': "
            "VL6180X on GPIO8/9 - no contact, ~1-2 mm steps, ~50 Hz. 'Mouse on PC': the ESP32 only drives the "
            "stepper and the PC reads the mouse (Raw Input), merged onto the ESP32 clock."
        )
        self.sensor_combo.currentIndexChanged.connect(self._on_sensor_mode)
        tb.addWidget(self.sensor_combo)
        self.reverse_mouse = QtWidgets.QCheckBox("Reverse mouse direction")
        self.reverse_mouse.setToolTip(
            "Flip the sign of the mouse reading (both mouse modes), e.g. when the mouse is mounted the other "
            "way round. Applied on top of SENSOR_DIRECTION in config.h; remembered between sessions."
        )
        self.reverse_mouse.setChecked(self._settings.value("sensor/reverse_mouse", False, type=bool))
        self.link.reverse_mouse = self.reverse_mouse.isChecked()
        self.link.mouse_bias = self._settings.value("sensor/mouse_bias", 0.0, type=float)
        self.reverse_mouse.toggled.connect(self._on_reverse_mouse)
        self._reverse_action = tb.addWidget(self.reverse_mouse)
        self.mouse_combo = QtWidgets.QComboBox()
        self.mouse_combo.setMinimumWidth(230)
        self.mouse_combo.setToolTip("The mouse that reads the cart (not the one you use to click!)")
        self.mouse_combo.currentIndexChanged.connect(self._on_mouse_device)
        self._pc_actions = [tb.addWidget(self.mouse_combo)]
        self.b_detect = QtWidgets.QPushButton("Detect")
        self.b_detect.setToolTip("Click, then move the SENSOR mouse for 3 s: it is selected automatically")
        self.b_detect.clicked.connect(self._detect_mouse)
        self._pc_actions.append(tb.addWidget(self.b_detect))
        self.b_mice = QtWidgets.QToolButton()
        self.b_mice.setText("⟳")
        self.b_mice.setToolTip("Refresh the mouse list")
        self.b_mice.clicked.connect(self._refresh_mice)
        self._pc_actions.append(tb.addWidget(self.b_mice))
        self.lock_cursor = QtWidgets.QCheckBox("Lock cursor during tests")
        self.lock_cursor.setToolTip(
            "The sensor mouse also moves the Windows pointer. While a test runs the pointer is frozen; "
            "SPACE (or Esc) releases it."
        )
        self._pc_actions.append(tb.addWidget(self.lock_cursor))
        self._set_sensor_widgets()

        # --- menu
        m_file = self.menuBar().addMenu("&File")
        m_file.addAction(QtGui.QAction("Open run CSV and re-analyse…", self, triggered=self._open_csv))
        m_file.addAction(QtGui.QAction("Open data folder", self, triggered=self._open_data_dir))
        m_file.addSeparator()
        m_file.addAction(QtGui.QAction("Quit", self, triggered=self.close))
        m_dev = self.menuBar().addMenu("&Device")
        m_dev.addAction(QtGui.QAction("Show firmware configuration", self, triggered=self._show_config))
        m_dev.addAction(QtGui.QAction("Request status", self, triggered=lambda: self.send(P.CMD_STATUS)))
        m_help = self.menuBar().addMenu("&Help")
        m_help.addAction(QtGui.QAction("About", self, triggered=self._about))
        QtGui.QShortcut(QtGui.QKeySequence("Esc"), self, activated=lambda: self.machine._stop())

        # --- status chips (UI-5)
        chips = QtWidgets.QWidget()
        hl = QtWidgets.QHBoxLayout(chips)
        hl.setContentsMargins(6, 4, 6, 4)
        self.chip_conn = StatusChip("Connection")
        self.chip_driver = StatusChip("Driver")
        self.chip_zero = StatusChip("Motor zero")
        self.chip_magnet = StatusChip("Sensor")
        self.chip_state = StatusChip("State")
        self.chip_faults = StatusChip("Faults")
        for c in (self.chip_conn, self.chip_driver, self.chip_zero, self.chip_magnet, self.chip_state, self.chip_faults):
            hl.addWidget(c)
        hl.addStretch(1)

        # --- column 1: machine controls (always visible, UI-3) + simulator
        left = QtWidgets.QWidget()
        ll = QtWidgets.QVBoxLayout(left)
        ll.setContentsMargins(4, 4, 4, 4)
        self.machine = MachinePanel(self)
        ll.addWidget(self.machine)
        self.tags_panel = RunTagsPanel(self)
        ll.addWidget(self.tags_panel)
        self.sim_panel = SimulatorPanel(self)
        ll.addWidget(self.sim_panel)
        self.sim_panel.setVisible(False)
        ll.addStretch(1)
        left_scroll = QtWidgets.QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        left_scroll.setWidget(left)
        left_scroll.setMinimumWidth(300)

        # --- column 2: test modes
        self.modes = QtWidgets.QTabWidget()
        self.free_panel = FreePanel(self)
        self.step_panel = StepPanel(self)
        self.sine_panel = SinePanel(self)
        self.sweep_panel = SweepPanel(self)
        self.chirp_panel = ChirpPanel(self)
        self.cal_panel = CalibrationPanel(self)
        self.panels = [self.machine, self.sim_panel, self.free_panel, self.step_panel, self.sine_panel, self.sweep_panel, self.chirp_panel, self.cal_panel]
        for p in (self.free_panel, self.step_panel, self.sine_panel, self.sweep_panel, self.chirp_panel):
            sa = QtWidgets.QScrollArea()
            sa.setWidgetResizable(True)
            sa.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            sa.setWidget(p)
            self.modes.addTab(sa, p.title)
        self.modes.addTab(self.cal_panel, self.cal_panel.title)  # has its own scroll area
        # wide enough for the widest panel plus its scroll bar (they never scroll sideways)
        widest = max(p.minimumSizeHint().width() for p in (self.free_panel, self.step_panel, self.sine_panel, self.sweep_panel, self.chirp_panel))
        self.modes.setMinimumWidth(max(420, widest + 40))

        # --- right column: plots
        right = QtWidgets.QWidget()
        rl = QtWidgets.QVBoxLayout(right)
        rl.setContentsMargins(4, 4, 4, 4)
        self.plot_tabs = QtWidgets.QTabWidget()
        self.live = LivePlots()
        self.runplot = RunPlot()
        self.bode = BodePlot()
        self.plot_tabs.addTab(self.live, "Live")
        self.plot_tabs.addTab(self.runplot, "Run analysis")
        self.plot_tabs.addTab(self.bode, "Bode")
        from .twin_panel import TwinPanel

        self.twin = TwinPanel(self)  # digital twin (OMTP-TWIN-REQ §9)
        self.plot_tabs.addTab(self.twin, "Twin")
        rl.addWidget(self.plot_tabs, 1)

        split = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        split.addWidget(left_scroll)
        split.addWidget(self.modes)
        split.addWidget(right)
        split.setStretchFactor(2, 1)
        split.setChildrenCollapsible(False)
        w = max(self.width(), 1200)
        mid = max(int(w * 0.27), self.modes.minimumWidth())
        split.setSizes([int(w * 0.19), mid, w - int(w * 0.19) - mid])  # 320 / 470 / 910 at 1700 px

        central = QtWidgets.QWidget()
        cl = QtWidgets.QVBoxLayout(central)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.addWidget(chips)
        cl.addWidget(hline())
        cl.addWidget(split, 1)
        self.setCentralWidget(central)

        # --- log dock (UI-4: clamps and rejections are displayed here)
        self.logview = QtWidgets.QTextEdit()
        self.logview.setReadOnly(True)
        self.logview.document().setMaximumBlockCount(3000)
        self.logview.setStyleSheet("font-family: Consolas, monospace; font-size: 9pt;")
        dock = QtWidgets.QDockWidget("Messages (commands, replies, clamps, rejections)", self)
        dock.setWidget(self.logview)
        dock.setFeatures(QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetMovable)
        self.addDockWidget(QtCore.Qt.DockWidgetArea.BottomDockWidgetArea, dock)
        self.resizeDocks([dock], [170], QtCore.Qt.Orientation.Vertical)
        self.statusBar().showMessage("Select a port (or SIMULATOR) and press Connect.")

    # ------------------------------------------------------------------
    #  Context API used by the panels
    # ------------------------------------------------------------------
    @property
    def config(self):
        return self.link.config if self.link.connected else None

    @property
    def connected(self) -> bool:
        return self.link.connected

    def mass_kg(self):
        return self.machine.mass()

    def model(self):
        return self.machine.model()

    def latest_row(self):
        return self.buffer.last() if self.link.connected else None

    @property
    def sensor_mode(self) -> str:
        return self.link.sensor_mode

    def zero_sensor(self) -> None:
        if not self.link.connected:
            self.log("Not connected.", "warn")
            return
        try:
            self.link.zero_sensor()
        except ConnectionError as exc:
            self.log(f"Send failed: {exc}", "err")

    def send(self, line: str) -> None:
        if not self.link.connected:
            self.log("Not connected.", "warn")
            return
        try:
            self.link.send(line)
        except ConnectionError as exc:
            self.log(f"Send failed: {exc}", "err")

    def log(self, text: str, level: str = "info") -> None:
        color = LOG_COLORS.get(level, "#191919")
        stamp = time.strftime("%H:%M:%S")
        weight = "bold" if level in ("err", "clamp") else "normal"
        self.logview.append(
            f'<span style="color:#9e9e9e">{stamp}</span> '
            f'<span style="color:{color}; font-weight:{weight}">{html.escape(text)}</span>'
        )

    def start_experiment(self, exp: Experiment, panel, replace_armed: bool = False) -> bool:
        """Start a test. A test that is still running is ended first (and the
        new one waits until the wall has stopped), so Start always works."""
        if not self.link.connected:
            self.log("Connect first.", "warn")
            return False
        row = self.buffer.last()
        enabled = row is not None and int(row[4]) == 1
        zero_ok = row is not None and not (int(row[6]) & int(P.Flag.MOTOR_ZERO_INVALID))
        if isinstance(exp, FreeResponseExperiment):
            if not enabled:
                self.log("Note: the driver is disabled, so the moving wall is not held in place.", "warn")
        else:
            # UI-4: catch invalid conditions at entry (the firmware would refuse them too)
            if not enabled:
                self.log("Enable the driver first.", "warn")
                return False
            if not zero_ok:
                self.log("Set the motor zero first: jog the wall to the centre and press 'Set motor zero'.", "warn")
                return False
        if self.link.sensor_mode == "pc" and (self.pc_mouse is None or self.pc_mouse.device is None):
            self.log("Select the sensor mouse first (toolbar row 2, or press Detect and move it).", "warn")
            return False
        exp.smooth_samples = self.live.analysis_smoothing

        cur = self.experiment
        if cur is not None and not cur.done:
            self.log(f"Ending the running {cur.kind} test to start the {exp.kind} test.", "info")
            self.end_test("replaced by a new test", stop_motion=True)
        self._pending = None
        if not isinstance(exp, FreeResponseExperiment) and self._wall_busy():
            # e.g. a sine still ramping down or a step still armed: stop and wait for IDLE
            self.send(P.CMD_STOP)
            self._pending = (exp, panel, time.monotonic())
            if hasattr(panel, "set_status"):
                panel.set_status("Stopping the previous motion, then starting…")
            return True
        return self._launch(exp, panel)

    def _wall_busy(self) -> bool:
        row = self.buffer.last()
        return row is not None and int(row[5]) not in (P.MotionState.IDLE, P.MotionState.DISABLED)

    def _launch(self, exp: Experiment, panel) -> bool:
        try:
            exp.start()
        except ConnectionError as exc:
            self.log(f"Could not start: {exc}", "err")
            return False
        self.experiment = exp
        self.exp_panel = panel
        self._exp_status = ""
        # show the data live while the test runs (a sweep shows its Bode plot instead)
        if not isinstance(exp, SweepExperiment):
            self.show_tab("live")
        self.live.follow_live()
        if self.link.sensor_mode == "pc" and self.lock_cursor.isChecked():
            self._lock_cursor()
        return True

    def end_test(self, why: str, stop_motion: bool = False) -> None:
        """End the running test now (no analysis) and reset its panel."""
        self._pending = None
        exp = self.experiment
        if exp is None or exp.done:
            return
        if stop_motion and not isinstance(exp, FreeResponseExperiment):
            try:
                self.link.send(P.CMD_STOP, log=False)
            except ConnectionError:
                pass
        exp.cancel()
        exp.status = f"Ended: {why}."
        self.experiment = None
        self._unlock_cursor()
        if self.exp_panel is not None:
            self.exp_panel.on_experiment_status(exp)
            self.exp_panel.on_experiment_done(exp)

    def stop_test(self) -> None:
        """STOP button / Esc: stop the wall. A sine ramps down and keeps its
        measurement; a test still waiting (armed step, armed free response,
        sweep, shuttle) is ended; a recording step/free response finishes."""
        self._pending = None
        exp = self.experiment
        if exp is not None and not exp.done:
            if isinstance(exp, (SineExperiment, ChirpExperiment)):
                exp.stop()  # ramps down and keeps what was measured
                return
            waiting = (
                isinstance(exp, (SweepExperiment, ShuttleExperiment))
                or (isinstance(exp, StepExperiment) and exp.phase in (StepPhase.MOVING_TO_A, StepPhase.ARMED))
                or (isinstance(exp, FreeResponseExperiment) and exp.phase in (FreePhase.WAIT_DISPLACE, FreePhase.HELD))
            )
            if waiting:
                self.end_test("stopped by the operator", stop_motion=True)
                return
        self.send(P.CMD_STOP)

    def show_analysis(self, kind: str, run, result) -> None:
        if kind == "free":
            self.runplot.show_free(run, result)
        elif kind == "step":
            self.runplot.show_step(run, result)
        elif kind == "sine":
            self.runplot.show_sine(run, result)
        self.show_tab("run")

    def show_mode(self, panel) -> None:
        for i in range(self.modes.count()):
            w = self.modes.widget(i)
            if w is panel or (isinstance(w, QtWidgets.QScrollArea) and w.widget() is panel):
                self.modes.setCurrentIndex(i)
                return

    def show_tab(self, name: str) -> None:
        self.plot_tabs.setCurrentIndex({"live": 0, "run": 1, "bode": 2}[name])

    def export_run(self, exp: Experiment) -> None:
        if exp.run is None or len(exp.run) == 0:
            self.log("Nothing recorded to export.", "warn")
            return
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        default = str(default_filename(exp.kind, DATA_DIR))
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export run", default, "CSV files (*.csv)")
        if not path:
            return
        results = exp.result.summary() if hasattr(exp.result, "summary") else {}
        notes = list(getattr(exp.result, "warnings", []) or []) + list(exp.notes)
        if self.link.reverse_mouse and self.link.sensor_mode in ("esp", "pc"):
            notes.append("Mouse direction reversed on the host (x sign flipped relative to SENSOR_DIRECTION).")
        if self.link.mouse_bias and self.link.sensor_mode in ("esp", "pc"):
            notes.append(f"Mouse direction-bias correction beta = {self.link.mouse_bias * 100:+.3f} % applied on the host.")
        params = dict(exp.params)
        params.setdefault("sensor_mode", self.link.sensor_mode)
        params.setdefault("mouse_bias", self.link.mouse_bias)
        tags = self.run_tags()
        tags.setdefault("source", "emulator" if self.link.is_simulator else "rig")
        save_run_csv(path, exp.run, exp.kind, self.link.config, params, results, notes, tags)
        exp.saved_path = path  # a sweep / ramp table refers to it
        self.log(f"Saved {path}", "ok")

    TAG_KEYS = ("config", "added_mass_g", "damper", "damper_mass_g", "spring_set", "session", "role", "note")

    def run_tags(self) -> dict:
        """Run tags from the Run tags box (OMTP-TWIN-REQ TW-D1), written into every export."""
        out = {}
        for k in self.TAG_KEYS:
            v = self._settings.value(f"tags/{k}", "", type=str)
            if v:
                out[k] = v
        return out

    def export_table(self, kind: str, header, rows, meta) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        default = str(default_filename(kind + "_table", DATA_DIR))
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export table", default, "CSV files (*.csv)")
        if not path:
            return
        meta = dict(meta)
        if self.link.config is not None:
            meta.update({f"cfg.{k}": v for k, v in self.link.config.as_items().items()})
        save_table_csv(path, header, rows, meta)
        self.log(f"Saved {path}", "ok")

    # ------------------------------------------------------------------
    #  Connection
    # ------------------------------------------------------------------
    def _refresh_ports(self):
        current = self.port_combo.currentData()
        self.port_combo.clear()
        for dev, desc in list_ports():
            self.port_combo.addItem(f"{dev}  —  {desc}", dev)
        self.port_combo.addItem("SIMULATOR  —  built-in rig simulator (no hardware)", SIM_PORT)
        self.port_combo.addItem("PC MOUSE ONLY  —  no ESP32: PC mouse sensor, no motor", MOUSE_ONLY_PORT)
        if current is not None:
            i = self.port_combo.findData(current)
            if i >= 0:
                self.port_combo.setCurrentIndex(i)

    def _toggle_connect(self):
        if self.link.connected:
            self._disconnect()
            return
        if self._connect_future is not None:
            return
        port = self.port_combo.currentData()
        if not port:
            return
        self.b_connect.setEnabled(False)
        self.b_connect.setText("Connecting…")
        self.chip_conn.set("connecting", "warn")
        self.log(f"Connecting to {port}…", "info")
        self._connect_future = self._executor.submit(self.link.connect, port)

    def _check_connect(self):
        fut = self._connect_future
        if fut is None or not fut.done():
            return
        self._connect_future = None
        self.b_connect.setEnabled(True)
        try:
            cfg = fut.result()
        except Exception as exc:  # noqa: BLE001 - show any failure to the operator
            self.log(f"Connection failed: {exc}", "err")
            self._set_connected_ui(False)
            QtWidgets.QMessageBox.warning(self, "OMTP", f"Connection failed:\n{exc}")
            return
        self.t0 = None
        self.live.reset()
        if self.link.is_mouse_only:
            self.sensor_combo.setCurrentIndex(self.sensor_combo.findData("pc"))
        self._apply_sensor_mode()
        self._set_connected_ui(True)
        for p in self.panels:
            p.on_connected(cfg)
        self.sim_panel.setVisible(self.link.is_simulator)
        self.log(
            f"Connected to {self.link.port}: {cfg.fw_name} firmware {cfg.fw_version}, protocol {cfg.protocol_version}, "
            f"pulse driver {cfg.stepper_driver}. Limits: ±{cfg.travel_limit_mm:g} mm, {cfg.max_speed_mm_s:g} mm/s, "
            f"{cfg.max_accel_mm_s2:g} mm/s², {cfg.sample_rate_hz} Hz.",
            "ok",
        )
        self.statusBar().showMessage(
            f"Connected to {self.link.port}. Next: enable the driver, jog the wall to the centre, Set motor zero."
        )

    def _disconnect(self):
        self.end_test("disconnected")
        self.link.disconnect()
        self._on_disconnected("disconnected")

    def _on_disconnected(self, reason: str):
        self._set_connected_ui(False)
        for p in self.panels:
            p.on_disconnected()
        self.sim_panel.setVisible(False)
        self.log(f"Disconnected ({reason}).", "warn")
        self.statusBar().showMessage(f"Disconnected ({reason}).")

    def _set_connected_ui(self, connected: bool):
        self.b_connect.setText("Disconnect" if connected else "Connect")
        self.port_combo.setEnabled(not connected)
        if connected:
            self.chip_conn.set(self.link.port, "ok")
        else:
            self.chip_conn.set("offline", "off")
            for c in (self.chip_driver, self.chip_zero, self.chip_magnet, self.chip_state, self.chip_faults):
                c.set("-", "off")
            self.readout.setText("")

    # ------------------------------------------------------------------
    #  Timers
    # ------------------------------------------------------------------
    def _on_fast(self):
        self._check_connect()
        if self._pending is not None:
            exp, panel, t0 = self._pending
            if not self.link.connected:
                self._pending = None
            elif not self._wall_busy():
                self._pending = None
                self._launch(exp, panel)
            elif time.monotonic() - t0 > 30.0:
                self._pending = None
                self.log("The wall did not stop within 30 s; the new test was not started.", "err")
        for msg in self.link.poll_messages(2000):
            self._handle_message(msg)
            exp = self.experiment
            if exp is not None and not exp.done:
                exp.on_message(msg)
        exp = self.experiment
        if exp is not None:
            if not exp.done:
                exp.poll()
            if exp.status != self._exp_status:
                self._exp_status = exp.status
                if self.exp_panel is not None:
                    self.exp_panel.on_experiment_status(exp)
            if exp.done:
                self.experiment = None
                self._unlock_cursor()
                if exp.error:
                    self.log(f"{exp.kind} test: {exp.error}", "warn")
                if self.exp_panel is not None:
                    self.exp_panel.on_experiment_done(exp)
        src = self.pc_mouse
        if src is not None and src.started and (not self.link.connected or self.link.sensor_mode != "pc"):
            src.drain()  # keep the capture pipe empty when no merge is reading it (no stale backlog)
        if self._cursor_locked and (key_down(VK_SPACE) or key_down(VK_ESCAPE)):
            self._unlock_cursor()
            self.log("Cursor released (SPACE/Esc). The test keeps running.", "info")
        self._update_status()
        for p in (self.sine_panel, self.sweep_panel, self.chirp_panel, self.cal_panel):
            p.refresh()

    def _on_plot(self):
        if not self.link.connected or self.plot_tabs.currentIndex() != 0:
            return
        self.live.refresh(self.buffer, self.sample_rate or 1000.0)

    def _on_slow(self):
        now = time.monotonic()
        total = self.buffer.total
        dt = now - self._rate_time
        if dt > 0:
            self.sample_rate = (total - self._rate_total) / dt
        self._rate_total, self._rate_time = total, now

    # ------------------------------------------------------------------
    #  Messages and status
    # ------------------------------------------------------------------
    def _handle_message(self, msg):
        if isinstance(msg, Sent):
            self.log(f"> {msg.line}", "sent")
        elif isinstance(msg, P.Reply):
            if msg.command == "SENSOR" and not msg.ok and self.link.sensor_mode == "tof":
                # no VL6180X answered: fall back to the mouse on the ESP32
                self.log("No VL6180X found on GPIO8 (SDA) / GPIO9 (SCL) - check wiring and 3.3 V. "
                         "Switched back to the mouse.", "err")
                self.sensor_combo.blockSignals(True)
                self.sensor_combo.setCurrentIndex(self.sensor_combo.findData("esp"))
                self.sensor_combo.blockSignals(False)
                self._set_sensor_widgets()
                self.link.set_sensor_mode("esp")
            if msg.ok:
                self.log(msg.raw, "ok")
            else:
                self.log(f"REJECTED: {msg.raw}", "err")  # UI-4
                self.statusBar().showMessage(f"Firmware rejected {msg.command}: {msg.reason}", 8000)
        elif isinstance(msg, P.Event):
            if msg.name == "CLAMP":  # UI-4
                f = msg.fields
                text = (
                    f"CLAMPED by firmware: {f.get('param')} {f.get('requested')} → {f.get('applied')} "
                    f"({f.get('reason')})"
                )
                self.log(text, "clamp")
                self.statusBar().showMessage(text, 10000)
            elif msg.name == "TOF":
                f = msg.fields
                self.tof_detail = (
                    f"VL6180X {f.get('status')}: scaling {f.get('scaling', '?')}, period {f.get('period_ms', '?')} ms, "
                    f"max range {f.get('max_range_mm', '?')} mm"
                )
                self.log(msg.raw, "evt" if f.get("status") == "FOUND" else "warn")
            elif msg.name == "SENSOR":
                f = msg.fields
                if f.get("status") == "CONNECTED":
                    self.sensor_detail = (
                        f"ESP32 mouse VID {f.get('vid')} PID {f.get('pid')}, {f.get('speed')} speed, "
                        f"{f.get('interval_ms')} ms poll, {f.get('protocol')} protocol, {f.get('bits')}-bit"
                    )
                else:
                    self.sensor_detail = f"ESP32 mouse: {f.get('status')} {f.get('reason', '')}"
                lvl = "evt" if f.get("status") == "CONNECTED" else "warn"
                self.log(msg.raw, lvl)
            elif msg.name in ("HOST_TIMEOUT", "FAULT", "TELEMETRY_DROPPED"):
                self.log(msg.raw, "err")
            elif msg.name not in QUIET_EVENTS:
                self.log(msg.raw, "evt")
        elif isinstance(msg, P.Log):
            self.log(f"# {msg.text}", "fw")
        elif isinstance(msg, P.Status):
            self.log(msg.raw, "fw")
        elif isinstance(msg, P.Ready):
            self.log(f"Device (re)booted: {msg.name} {msg.fw_version}", "warn")
        elif isinstance(msg, LinkLost):
            self._on_disconnected(msg.reason)
            self.link.disconnect()
        elif isinstance(msg, Connected):
            pass
        elif isinstance(msg, P.Unknown) and msg.raw:
            self.log(msg.raw, "fw")

    def _update_status(self):
        """UI-5: driver state, motor-zero validity, sensor status, connection - at all times."""
        if not self.link.connected:
            return
        row = self.buffer.last()
        if row is None:
            self.chip_state.set("no data", "warn")
            return
        en, st, flags = int(row[4]), int(row[5]), int(row[6])
        self.machine.update_driver(bool(en))
        self.chip_driver.set("ENABLED" if en else "DISABLED", "ok" if en else "off")
        zero_ok = not (flags & int(P.Flag.MOTOR_ZERO_INVALID))
        self.chip_zero.set("SET" if zero_ok else "NOT SET", "ok" if zero_ok else "warn",
                           "" if zero_ok else "Jog the wall to the centre of travel and press 'Set motor zero'.")
        self._update_sensor_chip(flags)
        name = P.MotionState.name_of(st)
        self.chip_state.set(name, "info" if st not in (P.MotionState.DISABLED,) else "off")
        faults = P.describe_flags(flags)
        if flags & int(P.Flag.AT_TRAVEL_LIMIT):
            faults.append("at travel limit")
        if faults:
            self.chip_faults.set(f"{len(faults)}", "bad", "\n".join(faults))
        else:
            self.chip_faults.set("none", "ok")
        self.readout.setText(
            f"x_cmd {row[2]:+9.3f} mm   x {row[3]:+9.3f} mm   {self.sample_rate:6.0f} Hz   "
            f"dropped {self.buffer.seq_gaps}"
        )

    # ------------------------------------------------------------------
    #  Menus
    # ------------------------------------------------------------------
    def _show_config(self):
        cfg = self.link.config
        if cfg is None:
            QtWidgets.QMessageBox.information(self, "OMTP", "Not connected.")
            return
        text = "\n".join(f"{k} = {v}" for k, v in cfg.as_items().items())
        QtWidgets.QMessageBox.information(self, "Firmware configuration (from GET_CONFIG)", text)

    def _open_data_dir(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(DATA_DIR)))

    def _open_csv(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open run", str(DATA_DIR), "CSV files (*.csv)")
        if not path:
            return
        try:
            lr = load_run_csv(path)
            run = lr.run
            mass = self.mass_kg()
            if lr.kind == "free":
                thr = float(lr.params.get("threshold_mm", 0.2) or 0.2)
                res = analyze_free_response(run.t, run.x, mass, thr)
                self.last_free = res
            elif lr.kind == "step":
                res = analyze_step_response(
                    run.t, run.x, run.xcmd, float(lr.params["A_mm"]), float(lr.params["B_mm"]), mass,
                    damping=self.step_panel.damp_method.currentData(),
                    decrement_peaks=self.step_panel.damp_peaks.currentData(),
                )
                self.last_step = res
            elif lr.kind == "sine":
                pd = lr.config.phase_delay_s if lr.config else 0.0
                res = analyze_sine(run.t, run.xcmd, run.x, float(lr.params["f_hz"]), pd, model=self.model())
            else:
                self.runplot.clear(f"{Path(path).name} ({lr.kind or 'unknown'}): raw data")
                self.runplot._base(run, f"{Path(path).name}: raw data")
                self.show_tab("run")
                return
        except Exception as exc:  # noqa: BLE001
            QtWidgets.QMessageBox.warning(self, "OMTP", f"Could not analyse {path}:\n{exc}")
            return
        if lr.kind == "sine":
            m = (run.t >= res.t0 - 1.0) & (run.t <= res.t1)
            run = run.between(res.t0 - 1.0, res.t1)
        self.show_analysis(lr.kind, run, res)
        lines = [f"{k}: {v}" for k, v in res.summary().items()]
        self.log(f"Re-analysed {Path(path).name}: " + "; ".join(lines), "ok")
        QtWidgets.QMessageBox.information(self, f"Re-analysis: {Path(path).name}", "\n".join(lines))

    def _about(self):
        QtWidgets.QMessageBox.about(
            self,
            "About OMTP",
            f"<b>OMTP host</b> {__version__}<br>Oscillatory Motion Test Platform.<br>"
            "Firmware/UI requirements Rev 1.1. Protocol: docs/PROTOCOL.md.<br>"
            "Select the port <i>SIMULATOR</i> to try everything without hardware.",
        )

    # ------------------------------------------------------------------
    #  Cart sensor: mouse on the ESP32 or on the PC
    # ------------------------------------------------------------------
    def _set_sensor_widgets(self):
        pc = self.sensor_combo.currentData() == "pc"
        for act in self._pc_actions:  # widgets in a QToolBar are shown/hidden via their actions
            act.setVisible(pc)
        self._reverse_action.setVisible(self.sensor_combo.currentData() in ("esp", "pc"))

    def set_mouse_bias(self, beta: float) -> None:
        """Direction-bias correction (Calibration tab, mousecorr.py); stored on this PC."""
        self.link.mouse_bias = beta
        self._settings.setValue("sensor/mouse_bias", float(beta))
        self.log(f"Mouse direction-bias correction β = {beta * 100:+.3f} %.", "info")

    def _on_reverse_mouse(self, on: bool) -> None:
        if self.experiment is not None and not self.experiment.done:
            # never mix two directions inside one recorded run
            self.log("Finish or stop the running test before reversing the mouse direction.", "warn")
            self.reverse_mouse.blockSignals(True)
            self.reverse_mouse.setChecked(not on)
            self.reverse_mouse.blockSignals(False)
            return
        self.link.reverse_mouse = on
        self._settings.setValue("sensor/reverse_mouse", on)
        self.log(f"Mouse direction {'reversed' if on else 'normal'} (x sign flipped on the PC). Zero the sensor again if needed.", "info")

    def _ensure_pc_mouse(self) -> bool:
        if self.pc_mouse is None:
            self.pc_mouse = PcMouseSource()
        if not self.pc_mouse.started and not self.pc_mouse.start():
            self.log(f"PC mouse sensor unavailable: {self.pc_mouse.error}", "err")
            return False
        return True

    def _refresh_mice(self):
        current = self.mouse_combo.currentData()
        self.mouse_combo.blockSignals(True)
        self.mouse_combo.clear()
        self.mouse_combo.addItem("— select the sensor mouse —", None)
        mice = list_mice()
        for h, name in mice:
            self.mouse_combo.addItem(f"{name}  [{h:#x}]", h)
        i = self.mouse_combo.findData(current) if current is not None else 0
        if current is None:  # the sensor mouse saved last time (by name)
            saved = self._settings.value("sensor/pc_mouse_name", "", type=str)
            i = next((j + 1 for j, (_h, name) in enumerate(mice) if saved and name == saved), 0)
        self.mouse_combo.setCurrentIndex(max(i, 0))
        self.mouse_combo.blockSignals(False)
        if current is None and i > 0:
            self._on_mouse_device()

    def _on_sensor_mode(self, *_):
        if self.experiment is not None and not self.experiment.done:
            # never mix two sensors inside one recorded run
            self.log("Finish or stop the running test before changing the cart sensor.", "warn")
            self.sensor_combo.blockSignals(True)
            self.sensor_combo.setCurrentIndex(self.sensor_combo.findData(self.link.sensor_mode))
            self.sensor_combo.blockSignals(False)
            return
        self._set_sensor_widgets()
        if self.sensor_combo.currentData() == "pc" and self.mouse_combo.count() == 0:
            self._refresh_mice()
        if self.link.connected:
            self._apply_sensor_mode()

    def _apply_sensor_mode(self):
        mode = self.sensor_combo.currentData()
        if self.link.is_mouse_only and mode != "pc":
            self.log("'PC MOUSE ONLY' has no ESP32: the sensor must be the PC mouse.", "warn")
            self.sensor_combo.setCurrentIndex(self.sensor_combo.findData("pc"))
            return
        if mode == "pc":
            if self.mouse_combo.count() == 0:
                self._refresh_mice()
            if not self._ensure_pc_mouse():
                self.sensor_combo.setCurrentIndex(self.sensor_combo.findData("esp"))
                return
            self.pc_mouse.set_device(self.mouse_combo.currentData())
            self.link.set_sensor_mode("pc", self.pc_mouse)
            cfg = self.link.config
            self.log(
                f"Sensor: mouse on the PC ({cfg.mouse_cpi:g} CPI, axis {'XY'[cfg.mouse_axis]}, direction "
                f"{cfg.sensor_direction:+d}, phase delay {cfg.pc_mouse_phase_delay_s * 1e3:.1f} ms from config.h). "
                "The ESP32 only drives the stepper.",
                "info",
            )
            if self.pc_mouse.device is None:
                self.log("Select the sensor mouse in the toolbar (or press Detect and move it).", "warn")
        elif mode == "tof":
            self.link.set_sensor_mode("tof")
            cfg = self.link.config
            self.log(
                f"Sensor: VL6180X time-of-flight on the ESP32 (no contact; {cfg.tof_range_scaling} mm steps, "
                f"{1000 / cfg.tof_period_ms:.0f} Hz, phase delay {cfg.tof_phase_delay_s * 1e3:.1f} ms). "
                "Use the moving average to smooth it.",
                "info",
            )
        else:
            self.link.set_sensor_mode("esp")
            self.log("Sensor: mouse on the ESP32 USB host port.", "info")
        self.live.reset()

    def _on_mouse_device(self, *_):
        h = self.mouse_combo.currentData()
        if h is not None:  # remembered by name (handles change between sessions); omtp/rig.py uses it too
            name = dict(list_mice()).get(h)
            if name:
                self._settings.setValue("sensor/pc_mouse_name", name)
        if self.pc_mouse is not None:
            self.pc_mouse.set_device(h)
            if h is not None:
                self.log(f"Sensor mouse: {self.mouse_combo.currentText()}", "info")

    def _detect_mouse(self):
        if self._detecting or not self._ensure_pc_mouse():
            return
        if self.mouse_combo.count() == 0:
            self._refresh_mice()
        if not self.link.connected or self.link.sensor_mode != "pc":
            self.pc_mouse.drain()  # nobody else drains it while not merging
        self.pc_mouse.take_activity()
        self._detecting = True
        self.b_detect.setText("Move it…")
        self.log("Detecting: move the SENSOR mouse (only that one) for 3 seconds…", "info")
        QtCore.QTimer.singleShot(3000, self._finish_detect)

    def _finish_detect(self):
        self._detecting = False
        self.b_detect.setText("Detect")
        if not self.link.connected or self.link.sensor_mode != "pc":
            self.pc_mouse.drain()
        act = self.pc_mouse.take_activity()
        if not act or max(act.values()) == 0:
            self.log("No mouse movement seen. Try again.", "warn")
            return
        handle = max(act, key=act.get)
        i = self.mouse_combo.findData(handle)
        if i < 0:
            self._refresh_mice()
            i = self.mouse_combo.findData(handle)
        if i < 0:
            self.mouse_combo.addItem(f"Unlisted mouse  [{handle:#x}]", handle)
            i = self.mouse_combo.count() - 1
        self.mouse_combo.setCurrentIndex(i)

    def _lock_cursor(self):
        c = self.geometry().center()
        freeze_cursor(c.x(), c.y())
        self._cursor_locked = True
        self.statusBar().showMessage("Cursor locked for the test - press SPACE (or Esc) to release it.", 8000)

    def _unlock_cursor(self):
        if self._cursor_locked:
            release_cursor()
            self._cursor_locked = False

    def _update_sensor_chip(self, flags: int) -> None:
        if self.link.sensor_mode == "pc":
            src = self.pc_mouse
            if src is None or src.error:
                self.chip_magnet.set("PC MOUSE ERROR", "bad", (src.error if src else "") or "")
            elif src.device is None:
                self.chip_magnet.set("PC: select mouse", "warn", "Choose the sensor mouse in the toolbar")
            else:
                self.chip_magnet.set(
                    f"PC mouse {src.report_rate_hz:.0f} Hz",
                    "ok",
                    f"{self.mouse_combo.currentText()} - reports in the last second (0 while it is still)",
                )
        elif self.link.sensor_mode == "tof":
            if flags & int(P.Flag.SENSOR_NOT_CONNECTED):
                self.chip_magnet.set("NO ToF", "bad", "No VL6180X on GPIO8 (SDA) / GPIO9 (SCL)")
            elif flags & int(P.Flag.SENSOR_ERROR):
                self.chip_magnet.set("ToF: no target", "warn",
                                     "Last measurement invalid (cart out of range or too dark). " + self.tof_detail)
            else:
                self.chip_magnet.set("ToF OK", "ok", self.tof_detail)
        elif flags & int(P.Flag.SENSOR_NOT_CONNECTED):
            self.chip_magnet.set("NO MOUSE", "bad", "No mouse on the ESP32 USB host port (GPIO19/20)")
        elif flags & int(P.Flag.SENSOR_ERROR):
            self.chip_magnet.set("USB ERROR", "warn", self.sensor_detail)
        else:
            self.chip_magnet.set("ESP32 mouse OK", "ok", self.sensor_detail)

    def closeEvent(self, ev):
        try:
            self._unlock_cursor()
            if self.link.connected:
                self.link.disconnect()
            if self.pc_mouse is not None:
                self.pc_mouse.stop()
        finally:
            self._executor.shutdown(wait=False)
            self.twin.shutdown()
        super().closeEvent(ev)
