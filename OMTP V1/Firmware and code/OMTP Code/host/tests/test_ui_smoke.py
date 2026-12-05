"""Smoke test: the real main window against the real-time simulator (offscreen)."""

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")


def test_main_window_with_simulator(tmp_path):
    from PySide6 import QtCore, QtWidgets

    from omtp.transport import SIM_PORT
    from omtp.ui.main_window import MainWindow

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    # keep the test away from the user's saved preferences
    QtCore.QSettings.setPath(QtCore.QSettings.Format.IniFormat, QtCore.QSettings.Scope.UserScope, str(tmp_path))
    win = MainWindow()
    win.show()

    def pump(seconds, pred=None):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            if pred is not None and pred():
                return True
            time.sleep(0.01)
        return pred is None

    try:
        win.port_combo.setCurrentIndex(win.port_combo.findData(SIM_PORT))
        win.b_connect.click()
        assert pump(10, lambda: win.link.connected and win.buffer.total > 300), "did not connect"
        assert "SIMULATOR" in win.chip_conn.text()

        # UI-3 / UI-5: enable + set motor zero, reflected in the status chips
        win.machine.b_enable.click()
        assert pump(2, lambda: "ENABLED" in win.chip_driver.text())
        assert "NOT SET" in win.chip_zero.text()
        win.machine.b_zero_motor.click()
        assert pump(2, lambda: "NOT SET" not in win.chip_zero.text())
        assert "mouse OK" in win.chip_magnet.text()

        # UI-11: the amplitude limit follows the frequency (FW-8)
        win.sine_panel.f.setValue(10.0)
        app.processEvents()
        amax, _ = win.link.config.max_sine_amplitude(10.0)
        assert win.sine_panel.a.spin.maximum() <= amax
        # UI-9: step speed fixed at MAX_SPEED with RPM shown
        assert "RPM" in win.step_panel.speed.text()
        # step speed / acceleration selectable up to the step ceilings (protocol v5)
        cfg = win.link.config
        assert win.step_panel.v.spin.maximum() == pytest.approx(cfg.step_max_speed_mm_s)
        assert win.step_panel.acc.spin.maximum() == pytest.approx(cfg.step_max_accel_mm_s2)
        assert win.step_panel.v.value() == pytest.approx(cfg.max_speed_mm_s)  # default: the normal limit
        # UI-4: position inputs limited to the travel limit
        assert win.step_panel.b.spin.maximum() == pytest.approx(win.link.config.travel_limit_mm)

        # jog via the UI buttons moves the wall and holds on release (FW-4)
        win.machine.b_jog_r.pressed.emit()
        pump(0.5)
        win.machine.b_jog_r.released.emit()
        pump(0.6)
        x1 = win.buffer.last()[2]
        pump(0.3)
        assert x1 > 2.0 and win.buffer.last()[2] == x1
        assert win.buffer.seq_gaps == 0

        # graph navigation (mouse_y_sensor.py style): a time zoom freezes into browse mode,
        # reset (double-click / R / Follow live) returns to live following
        win.show_tab("live")
        pump(0.3)
        win.live.vbs[0].zoom_x(0.5)
        pump(0.3)
        assert win.live.mode == "browse" and win.live.slider.isEnabled()
        win.live.vbs[1].zoom_y(0.5)  # vertical zoom of one graph
        win.live.vbs[0].sigReset.emit(win.live.vbs[0])
        pump(0.2)
        assert win.live.mode == "follow"

        # moving average 1..10 samples, optionally used for the analyses
        win.live.ma_spin.setValue(5)
        assert win.live.analysis_smoothing == 1
        win.live.ma_analysis.setChecked(True)
        assert win.live.analysis_smoothing == 5
        pump(0.2)

        # pressing Start for a new test ends the running one (no "test still running")
        win.free_panel._arm()  # free response armed, waiting for a hand
        pump(0.2)
        assert win.experiment is not None and win.experiment.kind == "free"
        win.sine_panel.f.setValue(2.0)
        win.sine_panel.a.setValue(3.0)
        win.sine_panel._start()
        assert pump(3, lambda: win.experiment is not None and win.experiment.kind == "sine")
        assert win.free_panel.exp.done
        assert pump(4, lambda: int(win.buffer.last()[5]) in (6, 7))  # sine running
        assert win.plot_tabs.currentIndex() == 0 and win.live.mode == "follow"  # live data shown
        win.step_panel.a.setValue(0.0)
        win.step_panel.b.setValue(2.0)
        win.step_panel._arm()  # sine still running: it is stopped, the step starts once the wall is idle
        assert pump(8, lambda: win.experiment is not None and win.experiment.kind == "step" and win.experiment.armed)
        win.machine._stop()  # STOP ends a step that is only armed
        pump(0.3)
        assert win.experiment is None and win.step_panel.exp.done

        # reverse mouse direction: a toolbar switch, remembered between sessions
        assert not win.reverse_mouse.isChecked() and win._reverse_action.isVisible()
        win.reverse_mouse.setChecked(True)
        assert win.link.reverse_mouse
        assert win._settings.value("sensor/reverse_mouse", False, type=bool)
        win.reverse_mouse.setChecked(False)
        assert not win.link.reverse_mouse

        # mouse direction-bias correction (Calibration tab), stored on this PC
        win.cal_panel.mb_beta.setValue(1.5)
        assert win.link.mouse_bias == pytest.approx(0.015)
        assert win._settings.value("sensor/mouse_bias", 0.0, type=float) == pytest.approx(0.015)
        win.cal_panel._measure_bias()  # the wall has hardly moved: refused with a message
        assert "travelled only" in win.cal_panel.mb_out.text()
        win.cal_panel.mb_beta.setValue(0.0)

        # third sensor mode: VL6180X time-of-flight on the ESP32
        win.sensor_combo.setCurrentIndex(win.sensor_combo.findData("tof"))
        assert pump(2, lambda: "ToF" in win.chip_magnet.text())
        assert win.link.sensor_mode == "tof"
        assert not win._reverse_action.isVisible()  # the ToF sensor has its own direction
        win.sensor_combo.setCurrentIndex(win.sensor_combo.findData("esp"))
        assert pump(2, lambda: "ESP32 mouse" in win.chip_magnet.text())

        # switch the cart sensor to a (fake) mouse on the PC
        from omtp.pcmouse import PcMouseSource

        class Fake:
            error = None

            def start(self):
                pass

            def stop(self):
                pass

            def read(self):
                from omtp.pcmouse import now

                return [(now(), [])]

        win.pc_mouse = PcMouseSource(Fake())
        win.sensor_combo.setCurrentIndex(win.sensor_combo.findData("pc"))
        pump(0.2)
        assert win.link.sensor_mode == "pc"
        assert "select mouse" in win.chip_magnet.text()
        win.mouse_combo.addItem("fake sensor mouse", 0x123)
        win.mouse_combo.setCurrentIndex(win.mouse_combo.count() - 1)
        n0 = win.buffer.total
        assert pump(2, lambda: "PC mouse" in win.chip_magnet.text() and win.buffer.total > n0 + 200)
        win.sensor_combo.setCurrentIndex(win.sensor_combo.findData("esp"))
        pump(0.2)
        assert win.link.sensor_mode == "esp"
    finally:
        win.close()
        app.processEvents()
